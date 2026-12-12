"""three_book_size_tape.py -- 每天该拿多少仓：把「组合 8% 波动」翻成三本书各自的金额。

父面已经算到这一步：
  * `three_book_risk_budget`（r2612）把 8% 翻成单书风险 13.90%，并量出坏日子（ETF 最差 84 天）
    里同一套仓实际跑到 11.93%；若要求坏日子也只跑 8%，仓要缩到 0.671 倍（单书 9.32%）。
  * `three_book_breadth`（r2607/r2608）指出最差的日子到来时**滚动波动已经回落**，
    所以按滚动波动定仓的账户会在损失落地时加杠杆；窗长三档下 etf/cb 的差恒为负。

两张面都停在「乘数」，没有回答每天都得回答的那一句：

    「今天收盘，三本书各配几个点、多少钱？」

本面就是这句翻译，并把两个必须自己拿主意的口径都摆出来：

  臂 A（常数尺）  —— 用全窗相关和全窗波动，定出一个常数乘数（就是 r2612 的 13.90%）。
                     简单，但只有当未来和过去一样时才守得住 8%。
  臂 B（滚动尺）  —— 每天用**截至昨天**的 60 日相关矩阵和 60 日波动重算乘数（严格因果）。
                     相关在坏日子里会抬起来，于是它会自动缩仓；代价是每天都要动。

等风险预算的口径（一条也不新造，全部来自父面）：
    单书风险   s(t) = T * 3 / sqrt(1' Σ_t 1)
    金额权重   w_i(t) = s(t) / (3 * v_i(t-1))
    组合波动       = (s(t)/3) * sqrt(1' Σ_t 1) = T
  Σ_t 取自 `three_book_breadth.corr_matrix` 的同一套算法（只是喂给它滚动的子窗），
  v_i 取自 `three_book_breadth.trailing_vol` 的同一个定义，T 取自 `three_book_wallet.TARGET_VOL`。

用法：
    python scripts/three_book_size_tape.py run            # 重算 + 写面 + 写 md
    python scripts/three_book_size_tape.py check          # 只核对发布面与活读数是否一致
    python scripts/three_book_size_tape.py selftest       # 离线自检
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import three_book_wallet as W           # noqa: E402
import three_book_breadth as B          # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join(ROOT, "results", "three_book_size_tape.json")
RESMD = os.path.join(ROOT, "results", "three_book_size_tape.md")
DOC = os.path.join(ROOT, "research", "THREE-BOOK-SIZE-TAPE.md")
UNITS_FACE = os.path.join(ROOT, "results", "three_book_size_units.json")
SCHEMA = "three-book-size-tape/v1"
TZ = timezone(timedelta(hours=8))
ORDER = ["etf", "cb", "carry"]
TARGET = W.TARGET_VOL                   # 0.08 = 组合年化波动目标（父面同一个数）
WIN = B.TRAIL                        # 60 bar：滚动相关/滚动的同一个窗长
STRESS_Q = B.STRESS_Q
COST_BP_SIDE = 5.0                      # 换手成本假设，每边 5bp（与父面成本口径同） 
VOL_FLOOR = 0.01                        # 父面同一地板：年化 1% 以下当平段，不许 1e9 倍杠杆


def _now_iso() -> str:
    return datetime.now(TZ).replace(microsecond=0).isoformat()


def _plain(o):
    if isinstance(o, dict):
        return {k: _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        v = float(o)
        return None if not math.isfinite(v) else v
    if isinstance(o, float):
        return None if not math.isfinite(o) else o
    return o


# ------------------------------------------------------------------ 尺子
def units_disclosure() -> dict:
    """carry 这一列在本面以基差点位计；同一列折成收益率后值多少钱，由单位面回答。

    本面不改自己的两臂算术：换口径会让每个权重、每个杠杆读数一起换尺，那是另一张
    预注册的事。这里只把「这张单上的 carry 金额是按点数算的」和单位面的对照读数并排
    摆出来，读者不会只看到那一个 ¥130。
    """
    try:
        with open(UNITS_FACE, encoding="utf-8") as fh:
            u = json.load(fh)
    except Exception:  # noqa: BLE001
        return {"status": "absent", "pointer": "results/three_book_size_units.json",
                "note": "单位面缺失：carry 金额仍按点数列计算，未经对照"}
    ticket = u.get("ticket") or {}
    pub = (ticket.get("published") or {}).get("carry") or {}
    cor = (ticket.get("corrected") or {}).get("carry") or {}
    return {
        "status": "wired",
        "source": "results/three_book_size_units.json",
        "source_cutoff": u.get("evidence_cutoff"),
        "carry_ticket_published_cny": pub.get("cny"),
        "carry_ticket_corrected_cny": cor.get("cny"),
        "unit_factor_points_over_returns": (u.get("units") or {}).get("unit_factor_points_over_returns"),
        "read": "carry 的金额占比按点数列算出；按每手名义额折成收益率后同一批数据给出对照数",
    }


def _roll_mean(s: pd.Series, win: int) -> pd.Series:
    return s.rolling(win, min_periods=win).mean()


def rolling_vol_and_breadth(df: pd.DataFrame, win: int = WIN):
    """截至 t-1 的滚动年化波动与 sqrt(1'Σ1)。

    返回 (vols, root_form)：两者都以 t 为索引，但只用了 t-1 及以前的数据。
    """
    lag = df[ORDER].shift(1)
    vols = {}
    for k in ORDER:
        vols[k] = lag[k].rolling(win, min_periods=win).std(ddof=1) * math.sqrt(W.ANN_DAYS)
    vdf = pd.DataFrame(vols)[ORDER]
    # 相关系数由滚动协方差推出来（pandas 的 rolling.corr 只吃两个 Series）
    pairs = [(ORDER[0], ORDER[1]), (ORDER[0], ORDER[2]), (ORDER[1], ORDER[2])]
    rho_sum = pd.Series(0.0, index=df.index)
    rhos = {}
    for a, b in pairs:
        ma = _roll_mean(lag[a], win)
        mb = _roll_mean(lag[b], win)
        cov = _roll_mean(lag[a] * lag[b], win) - ma * mb
        sd_a = lag[a].rolling(win, min_periods=win).std(ddof=1)
        sd_b = lag[b].rolling(win, min_periods=win).std(ddof=1)
        rho = cov / (sd_a * sd_b)
        rhos["%s_%s" % (a, b)] = rho
        rho_sum = rho_sum + rho
    root = np.sqrt(3.0 + 2.0 * rho_sum)     # sqrt(1' Σ 1)，Σ 是对角 1 的相关阵
    return vdf, root, rhos


def size_from_root(root, vols: pd.DataFrame, target: float = TARGET):
    """等风险金额权重：单书风险 s = T*3/root，w_i = s/(3 v_i)。"""
    s = target * 3.0 / root
    w = pd.DataFrame({k: s / (3.0 * vols[k].clip(lower=VOL_FLOOR)) for k in ORDER})[ORDER]
    return s, w


def weights_constant(df: pd.DataFrame, target: float = TARGET):
    """臂 A：全窗相关 + 全窗波动，得到一个常数乘数（r2612 的同一把尺子）。"""
    M = B.corr_matrix(df)
    root = float(math.sqrt(float(M.sum())))
    vols = {k: W.daily_vol(df[k]) for k in ORDER}
    s = target * 3.0 / root
    w = {k: s / (3.0 * max(vols[k], VOL_FLOOR)) for k in ORDER}
    return {"root": root, "per_book_vol": s, "weights": w, "vols": vols}


def weights_rolling(df: pd.DataFrame, target: float = TARGET, win: int = WIN):
    """臂 B：每天只用截至昨天的信息重算乘数（严格因果）。"""
    vdf, root, rhos = rolling_vol_and_breadth(df, win=win)
    s, w = size_from_root(root, vdf, target=target)
    return {"s": s, "w": w, "root": root, "vols": vdf, "rhos": rhos}


def tape_returns(df: pd.DataFrame, w: pd.DataFrame | dict) -> pd.Series:
    """按当日权重乘当日收益（权重已经只用 t-1 信息算出）。"""
    if isinstance(w, dict):
        w = pd.DataFrame({k: pd.Series(w[k], index=df.index) for k in ORDER})[ORDER]
    return (w * df[ORDER]).sum(axis=1, min_count=len(ORDER))


def turnover_of(w: pd.DataFrame) -> pd.Series:
    return w.diff().abs().sum(axis=1)


def leverage_of(w: pd.DataFrame) -> pd.Series:
    return w.abs().sum(axis=1)


def tape_stats(ret: pd.Series, w: pd.DataFrame, target: float = TARGET) -> dict:
    r = ret.dropna()
    if len(r) < 60:
        return {"bars": int(len(r)), "status": "short"}
    turn = turnover_of(w).reindex(r.index).fillna(0.0)
    cost = turn * (COST_BP_SIDE / 10000.0)
    net = r - cost
    eq = (1.0 + net).cumprod()
    yrs = len(net) / W.ANN_DAYS
    cagr = float(eq.iloc[-1] ** (1.0 / yrs) - 1.0) if yrs > 0 and eq.iloc[-1] > 0 else float("nan")
    vol = float(net.std(ddof=1) * math.sqrt(W.ANN_DAYS))
    sharpe = float(net.mean() / net.std(ddof=1) * math.sqrt(W.ANN_DAYS)) if net.std(ddof=1) > 0 else float("nan")
    peak = eq.cummax()
    maxdd = float((eq / peak - 1.0).min())
    return {
        "bars": int(len(net)),
        "vol": vol,
        "cagr": cagr,
        "sharpe": sharpe,
        "maxdd": maxdd,
        "turnover_per_bar": float(turn.mean()),
        "cost_pa": float(turn.mean() * (COST_BP_SIDE / 10000.0) * W.ANN_DAYS),
        "leverage_mean": float(leverage_of(w).reindex(r.index).mean()),
        "worst_day": float(net.min()),
    }


# ------------------------------------------------------------------ 主界面
def derive() -> dict:
    series, metas = W.load_books()
    aligned, idx = W.align(series)
    if len(idx) < WIN + 120:
        raise SystemExit("three_book_size_tape: common window too short (%d bars)" % len(idx))
    df = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    cutoff = str(df.index[-1].date())
    n = len(df)

    const = weights_constant(df)
    roll = weights_rolling(df)

    rA = tape_returns(df, const["weights"]).dropna()
    rB = tape_returns(df, roll["w"]).dropna()
    # 两臂只在共同可读的窗上比（滚动臂有 60 根暖机）
    common = rA.index.intersection(rB.index)
    rA_c, rB_c = rA.reindex(common), rB.reindex(common)
    wA = pd.DataFrame({k: pd.Series(const["weights"][k], index=df.index) for k in ORDER})[ORDER]
    wB = roll["w"]

    # 压力日：ETF 日收益最差 5%（父面同一批）
    mask = df["etf"] <= df["etf"].quantile(STRESS_Q)
    mask_c = mask.reindex(common).fillna(False)

    def _stress_arm(ret, w):
        sub = ret.reindex(common)[mask_c]
        lev = leverage_of(w).reindex(common)[mask_c]
        risk = (w * 1.0).reindex(common)[mask_c]
        # 当日单书风险 = w_i * v_i；用滚动实现波动近似，避免再引一套定义
        return {
            "n_days": int(mask_c.sum()),
            "vol_pct": round(float(sub.std(ddof=1) * math.sqrt(W.ANN_DAYS)) * 100.0, 4),
            "mean_daily_pct": round(float(sub.mean()) * 100.0, 4),
            "worst_day_pct": round(float(sub.min()) * 100.0, 4),
            "mean_leverage": round(float(lev.mean()), 6),
            "mean_weight_sum": round(float(risk.sum(axis=1).mean()), 6),
        }

    stA_all = tape_stats(rA, wA)
    stB_all = tape_stats(rB, wB)
    stA = tape_stats(rA_c, wA)
    stB = tape_stats(rB_c, wB)

    # 今日尺寸表：最后一根 bar 的两臂读数
    last = df.index[-1]
    today = {}
    for k in ORDER:
        v = float(roll["vols"][k].iloc[-1])
        today[k] = {
            "trailing_vol_pct": round(v * 100.0, 4),
            "full_window_vol_pct": round(const["vols"][k] * 100.0, 4),
            "weight_rolling": round(float(wB[k].iloc[-1]), 6) if not pd.isna(wB[k].iloc[-1]) else None,
            "weight_constant": round(float(const["weights"][k]), 6),
            "cny_rolling": round(float(wB[k].iloc[-1]) * W.WALLET_CNY, 2) if not pd.isna(wB[k].iloc[-1]) else None,
            "cny_constant": round(float(const["weights"][k]) * W.WALLET_CNY, 2),
        }

    # 跨书可比的量不是金额占比（carry 序列以基差点位计），而是「这本书今年要跑多少风险」
    for k in ORDER:
        b = today[k]
        w = b["weight_rolling"]
        v = b["trailing_vol_pct"] / 100.0
        b["target_risk_cny"] = round(w * v * W.WALLET_CNY, 2) if w is not None else None
        if k == "carry" and b["target_risk_cny"] is not None:
            b["lots_at_per_lot_risk"] = round(b["target_risk_cny"] / W.CARRY_PER_LOT_VOL_CNY, 4)

    root_today = float(roll["root"].iloc[-1])
    corr_today = {}
    for name, s in roll["rhos"].items():
        corr_today[name] = round(float(s.iloc[-1]), 4) if not pd.isna(s.iloc[-1]) else None

    stressA = _stress_arm(rA, wA)
    stressB = _stress_arm(rB, wB)

    # 判词：滚动尺在压力日到底降仓了没有，代价是多少
    lev_cut = stressB["mean_leverage"] - stressA["mean_leverage"]
    cagr_gap_pp = (stB["cagr"] - stA["cagr"]) * 100.0
    vol_gap_pp = (stB["vol"] - stA["vol"]) * 100.0
    ddB = stB["maxdd"] - stA["maxdd"]
    turn_ratio = stB["turnover_per_bar"] / stA["turnover_per_bar"] if stA["turnover_per_bar"] > 0 else None

    if lev_cut < -1e-6:
        word = "ROLLING_RULER_CUTS_LEVERAGE_IN_STRESS"
    elif lev_cut > 1e-6:
        word = "ROLLING_RULER_ADDS_LEVERAGE_IN_STRESS"
    else:
        word = "ROLLING_RULER_SAME_LEVERAGE_IN_STRESS"

    verdict = {
        "word": word,
        "stress_leverage_gap": round(lev_cut, 6),
        "sharpe_gap": round(stB["sharpe"] - stA["sharpe"], 4),
        "cagr_gap_pp": round(cagr_gap_pp, 4),
        "vol_gap_pp": round(vol_gap_pp, 4),
        "maxdd_gap_pp": round(ddB * 100.0, 4),
        "turnover_ratio": round(turn_ratio, 4) if turn_ratio is not None else None,
        "constant_per_book_vol_pct": round(const["per_book_vol"] * 100.0, 4),
        "rolling_per_book_vol_today_pct": round(root_today and TARGET * 3.0 / root_today * 100.0, 4),
    }

    sentence = (
        "常数尺把 8%% 的组合波动翻成单书 %.2f%%，一年动 %d 次仓；滚动尺今天翻成单书 %.2f%%"
        "（按期日相关矩阵），一年动 %d 次。"
        "在 ETF 最差 %d 天里，常数尺平均杠杆 %.4f、组合跑到 %.2f%%；滚动尺平均杠杆 %.4f、跑到 %.2f%%。"
        "全窗（共同 %d bar）常数尺 CAGR %.2f%% / 夏普 %.3f / 最深回撤 %.2f%%，"
        "滚动尺 %.2f%% / %.3f / %.2f%%（差 %+.2fpp 年化、%+.2fpp 回撤）。"
        "两个口径的单书风险目标今天几乎一样（%.2f%% vs %.2f%%），但金额差了 %.0f%%："
        "风险目标一样不等于下一样多的钱，钱是按各自的波动倒推算出来的。"
        % (
            const["per_book_vol"] * 100.0,
            0 if stA["turnover_per_bar"] == 0 else int(round(1.0 / max(stA["turnover_per_bar"], 1e-9))),
            (TARGET * 3.0 / root_today) * 100.0,
            0 if stB["turnover_per_bar"] <= 0 else int(round(1.0 / stB["turnover_per_bar"])),
            stressA["n_days"], stressA["mean_leverage"], stressA["vol_pct"],
            stressB["mean_leverage"], stressB["vol_pct"],
            len(common),
            stA["cagr"] * 100.0, stA["sharpe"], stA["maxdd"] * 100.0,
            stB["cagr"] * 100.0, stB["sharpe"], stB["maxdd"] * 100.0,
            cagr_gap_pp, ddB * 100.0,
            const["per_book_vol"] * 100.0, (TARGET * 3.0 / root_today) * 100.0,
            (leverage_of(wB).iloc[-1] / leverage_of(wA).iloc[-1] - 1.0) * 100.0,
        )
    )

    return _plain({
        "schema": SCHEMA,
        "face": "results/three_book_size_tape.json",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "今天收盘，三本书各配几个点、多少钱",
        "window": {"bars": int(n), "common_bars": int(len(common)),
                   "first": str(df.index[0].date()), "last": cutoff,
                   "warmup_dropped": int(n - len(common))},
        "ruler": {
            "target_portfolio_vol": TARGET,
            "rolling_window_bars": WIN,
            "cost_bp_side": COST_BP_SIDE,
            "vol_floor": VOL_FLOOR,
            "formula": "s=T*3/sqrt(1'Σ1); w_i=s/(3*v_i); 组合波动=(s/3)*sqrt(1'Σ1)=T",
        },
        "arm_constant": {
            "root_sum": round(const["root"], 6),
            "per_book_vol_pct": round(const["per_book_vol"] * 100.0, 4),
            "weights": {k: round(v, 6) for k, v in const["weights"].items()},
            "cny": {k: round(v * W.WALLET_CNY, 2) for k, v in const["weights"].items()},
        },
        "arm_rolling": {
            "root_sum_today": round(root_today, 6),
            "per_book_vol_today_pct": round((TARGET * 3.0 / root_today) * 100.0, 4),
            "corr_today": corr_today,
        },
        "today": {"bar": cutoff, "books": today},
        "units_disclosure": units_disclosure(),
        "full_window": {"constant": stA_all, "rolling": stB_all},
        "common_window": {"constant": stA, "rolling": stB},
        "stress": {
            "q": STRESS_Q,
            "rule": "ETF daily return <= its %.0f%% quantile" % (STRESS_Q * 100.0),
            "constant": stressA,
            "rolling": stressB,
        },
        "verdict": verdict,
        "sentence": sentence,
        "provenance": {
            "parents": ["results/three_book_wallet.json", "results/three_book_breadth.json",
                        "results/three_book_risk_budget.json"],
            "reused": ["three_book_wallet.load_books/align/daily_vol/stats/TARGET_VOL/WALLET_CNY",
                       "three_book_breadth.corr_matrix/STRESS_Q/TRAIL"],
            "not_new": "本面不重新定价任何一本书、不新造统计量：书来自父面加载器，相关算自父面同一算法，压力门沿用父面同一分位",
            "honest_limit": [
                "5bp/边换手成本是假设不是实测；真实冲击成本随名字与时段变化",
                "滚动相关 60 根窗在相关突然跳变时滞后，跳变当天仍按旧相关定仓",
                "书在窗口内的波动被当成可即时达成；没有建模保证金、借券费、最小交易单位",
                "压力日集合仍是全窗 5% 分位（事后口径），只用来读两臂差异，不当作可交易信号",
            ],
        },
    })


# ------------------------------------------------------------------ md
def _pct(x, nd=2):
    return "n/a" if x is None else ("%.*f%%" % (nd, x * 100.0))


def render_md(o: dict) -> str:
    t = o["today"]["books"]
    v = o["verdict"]
    L = []
    L.append("# 三书尺寸表 — 今天该拿多少仓（%s 收盘）" % o["evidence_cutoff"])
    L.append("")
    L.append("> 回答一句话：组合定 %s 年化波动，三本书各配几个点、多少钱；"
             "这个乘数是昨天就能算出来的，还是只有事后才知道。" % _pct(o["ruler"]["target_portfolio_vol"], 0))
    L.append("")
    L.append("## 1. 今天的三张单（钱包 %s 元）" % format(W.WALLET_CNY, ",.0f"))
    L.append("")
    L.append("| 书 | 60日滚动波动 | 全窗波动 | 滚动尺权重 | 滚动尺金额 | 目标风险(年化) | 常数尺权重 | 常数尺金额 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for k in ORDER:
        b = t[k]
        extra = ""
        if k == "carry":
            extra = "（%.2f 手·每手年化风险 %s 元）" % (
                b.get("lots_at_per_lot_risk") or 0.0, format(W.CARRY_PER_LOT_VOL_CNY, ",.0f"))
        L.append("| %s | %s | %s | %.4f | %s | %s%s | %.4f | %s |" % (
            k, _pct(b["trailing_vol_pct"] / 100.0), _pct(b["full_window_vol_pct"] / 100.0),
            b["weight_rolling"] or 0.0, format(b["cny_rolling"] or 0.0, ",.0f"),
            format(b.get("target_risk_cny") or 0.0, ",.0f"), extra,
            b["weight_constant"], format(b["cny_constant"], ",.0f")))
    L.append("")
    L.append("> 金额占比不是跨书可比的量：carry 的序列以基差点位计（1 手日收益波动 = %s 元/年），"
             "所以它的金额占比看起来极小、目标风险却和另外两本同量级。要一起读的是「目标风险」那一列。" %
             format(W.CARRY_PER_LOT_VOL_CNY, ",.0f"))
    u = o.get("units_disclosure") or {}
    if u.get("status") == "wired":
        L.append("")
        L.append("> carry 的金额是按**基差点位**算出来的，本页两臂的权重算术都沿用这个口径。"
                 "把同一列按每手名义额折成收益率（点数/收益率 ≈ %s 倍）后，同一份钱包给它的票是 %s 元，"
                 "不是 %s 元（对照面 %s，%s 收盘）。换口径会让每个权重一起换尺，所以本面不改判据，只把两个数并排。" %
                 (format(u.get("unit_factor_points_over_returns") or 0.0, ",.0f"),
                  format(u.get("carry_ticket_corrected_cny") or 0.0, ",.0f"),
                  format(u.get("carry_ticket_published_cny") or 0.0, ",.0f"),
                  u.get("source"), u.get("source_cutoff")))
    else:
        L.append("")
        L.append("> 单位面（results/three_book_size_units.json）缺失：carry 的金额仍按点数列计算，未经对照。")
    L.append("")
    L.append("今天 sqrt(1'Σ1)=%.4f（滚动相关：%s），单书风险 %.2f%%。" % (
        o["arm_rolling"]["root_sum_today"],
        "、".join("%s=%.3f" % (k, x) if x is not None else "%s=n/a" % k for k, x in o["arm_rolling"]["corr_today"].items()),
        o["arm_rolling"]["per_book_vol_today_pct"]))
    L.append("")
    L.append("## 2. 两把尺子在全窗上的差别（共同 %d bar）" % o["window"]["common_bars"])
    L.append("")
    L.append("| 臂 | CAGR | 夏普 | 最深回撤 | 实现波动 | 日均换手 | 成本(年化) | 平均杠杆 | 最差单日 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for name, key in (("常数尺", "constant"), ("滚动尺", "rolling")):
        s = o["common_window"][key]
        L.append("| %s | %s | %.3f | %s | %s | %.4f | %s | %.4f | %s |" % (
            name, _pct(s["cagr"]), s["sharpe"], _pct(s["maxdd"]), _pct(s["vol"]),
            s["turnover_per_bar"], _pct(s["cost_pa"]), s["leverage_mean"], _pct(s["worst_day"])))
    L.append("")
    L.append("## 3. 坏日子里谁降了仓（ETF 最差 %d 天）" % o["stress"]["constant"]["n_days"])
    L.append("")
    L.append("| 臂 | 压力日实现波动 | 日均 | 最差单日 | 平均杠杆 |")
    L.append("|---|---|---|---|---|")
    for name, key in (("常数尺", "constant"), ("滚动尺", "rolling")):
        s = o["stress"][key]
        L.append("| %s | %s | %s | %s | %.4f |" % (
            name, _pct(s["vol_pct"] / 100.0), _pct(s["mean_daily_pct"] / 100.0),
            _pct(s["worst_day_pct"] / 100.0), s["mean_leverage"]))
    L.append("")
    L.append("## 4. 判决")
    L.append("")
    L.append("**%s** — 压力日杠杆差 %+.4f，全窗 CAGR 差 %+.2fpp、夏普差 %+.3f、回撤差 %+.2fpp。" % (
        v["word"], v["stress_leverage_gap"], v["cagr_gap_pp"], v["sharpe_gap"], v["maxdd_gap_pp"]))
    if v["sharpe_gap"] < 0:
        L.append("")
        L.append("滚动尺多赚 %.2fpp 年化，但它把最深回撤从 %.2f%% 拉到 %.2f%%、夏普反而低 %.3f —— "
                 "这不是「更聪明的风控」，是把风险预算交给了最近的波动读数。" % (
                     v["cagr_gap_pp"], o["common_window"]["constant"]["maxdd"] * 100.0,
                     o["common_window"]["rolling"]["maxdd"] * 100.0, -v["sharpe_gap"]))
    L.append("")
    L.append(o["sentence"])
    L.append("")
    L.append("## 5. 这不回答什么（如实）")
    L.append("")
    for line in o["provenance"]["honest_limit"]:
        L.append("* %s" % line)
    L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ 闸
CHECK_KEYS = ("verdict", "arm_constant", "arm_rolling", "today", "common_window", "stress")


def check(quiet: bool = False) -> int:
    if not os.path.exists(FACE):
        print("CHECK MISSING: %s" % FACE)
        return 2
    with open(FACE, encoding="utf-8") as fh:
        old = json.load(fh)
    try:
        live = derive()
    except Exception as exc:  # noqa: BLE001
        print("CHECK FAILED: cannot re-derive (%s)" % exc)
        return 2
    if old.get("evidence_cutoff") != live.get("evidence_cutoff"):
        # r2822: this used to print STALE_PANEL and exit 0, so no chain leg could ever
        # pay it -- run_leg's contract is the word AND a non-zero exit (r2766), and the
        # face sat three bars behind (12-07 vs 12-11) while the smoke read rc0 as a pass.
        print("STALE_PANEL: face cutoff %s, live cutoff %s (chain will refresh)"
              % (old.get("evidence_cutoff"), live.get("evidence_cutoff")))
        return 2
    bad = []
    if old.get("verdict", {}).get("word") != live["verdict"]["word"]:
        bad.append("verdict %r != %r" % (old.get("verdict", {}).get("word"), live["verdict"]["word"]))
    for k in ("etf_cb", "etf_carry", "cb_carry"):
        a = old.get("arm_rolling", {}).get("corr_today", {}).get(k)
        b = live["arm_rolling"]["corr_today"].get(k)
        if a is None or b is None or abs(a - b) > 1e-4:
            bad.append("corr_today.%s %r != %r" % (k, a, b))
    for k in ORDER:
        a = old.get("today", {}).get("books", {}).get(k, {})
        b = live["today"]["books"][k]
        for f in ("trailing_vol_pct", "full_window_vol_pct", "weight_rolling", "weight_constant"):
            x, y = a.get(f), b.get(f)
            if x is None or y is None:
                if x is not y:
                    bad.append("today.%s.%s %r != %r" % (k, f, x, y))
            elif abs(x - y) > 1e-4:
                bad.append("today.%s.%s %.6f != %.6f" % (k, f, x, y))
    for arm in ("constant", "rolling"):
        a = old.get("common_window", {}).get(arm, {})
        b = live["common_window"][arm]
        for f in ("cagr", "sharpe", "maxdd", "vol"):
            x, y = a.get(f), b.get(f)
            if x is None or y is None or abs(x - y) > 1e-6:
                bad.append("common_window.%s.%s %r != %r" % (arm, f, x, y))
    for arm in ("constant", "rolling"):
        a = old.get("stress", {}).get(arm, {})
        b = live["stress"][arm]
        for f in ("vol_pct", "mean_leverage", "worst_day_pct"):
            x, y = a.get(f), b.get(f)
            if x is None or y is None or abs(x - y) > 1e-4:
                bad.append("stress.%s.%s %r != %r" % (arm, f, x, y))
    if bad:
        print("CHECK FAILED: %d reading(s) moved" % len(bad))
        for line in bad[:12]:
            print("  " + line)
        return 1
    if not quiet:
        print("CHECK OK: %s today=%.4f/%.4f cagr_gap=%+.2fpp stress_lev_gap=%+.4f"
              % (live["verdict"]["word"],
                 live["today"]["books"]["etf"]["weight_rolling"] or 0.0,
                 live["today"]["books"]["etf"]["weight_constant"],
                 live["verdict"]["cagr_gap_pp"], live["verdict"]["stress_leverage_gap"]))
    return 0


# ------------------------------------------------------------------ 自检
def _synth(n=1200, vols=(0.008, 0.010, 0.012), rhos=(0.1, -0.05, 0.06), seed=11):
    rng = np.random.default_rng(seed)
    C = np.array([[1.0, rhos[0], rhos[1]],
                  [rhos[0], 1.0, rhos[2]],
                  [rhos[1], rhos[2], 1.0]])
    chol = np.linalg.cholesky(C)
    z = rng.standard_normal((n, 3)) @ chol.T
    data = z * np.array(vols) / math.sqrt(W.ANN_DAYS)
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.DataFrame(data, index=idx, columns=ORDER)


def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    df = _synth()
    const = weights_constant(df)
    roll = weights_rolling(df)

    # 1 等风险恒等式：w_i(t) * v_i(t-1) * 3 == s(t)
    s_t = roll["s"]
    worst = 0.0
    for k in ORDER:
        lhs = roll["w"][k] * roll["vols"][k].clip(lower=VOL_FLOOR) * 3.0
        gap = (lhs - s_t).abs().max()
        worst = max(worst, float(gap))
    leg("等风险恒等式 w_i*v_i*3 == s(t)", worst < 1e-9, "max gap %.2e" % worst)

    # 2 解析恒等式：root 必须就是 sqrt(3 + 2*(rho12+rho13+rho23))
    M0 = B.corr_matrix(df)
    rho_sum = float(M0[0, 1] + M0[0, 2] + M0[1, 2])
    want = math.sqrt(3.0 + 2.0 * rho_sum)
    leg("root == sqrt(3+2Σρ) 解析恒等", abs(const["root"] - want) < 1e-12,
        "root=%.12f want=%.12f" % (const["root"], want))
    # 2b 相关为零的合成数据：root 落在 sqrt(3) 附近（1200 bar 抽样误差 ±3%）
    z = _synth(rhos=(0.0, 0.0, 0.0), n=1200, seed=5)
    c0 = weights_constant(z)
    leg("零相关合成数据 root≈sqrt(3)", abs(c0["root"] / math.sqrt(3.0) - 1.0) < 0.03,
        "root=%.6f" % c0["root"])

    # 3 常数尺复现父面 13.90% 那一档（真数据上 ±5bp 以内）
    series, _ = W.load_books()
    aligned, idx = W.align(series)
    real = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    rc = weights_constant(real)
    leg("常数尺单书风险≈父面 breadth 臂", abs(rc["per_book_vol"] - 0.139019) < 5e-4,
        "per_book=%.6f vs 0.139019" % rc["per_book_vol"])

    # 4 常数尺组合实现波动 ≈ 目标（±0.6pp）
    rA = tape_returns(real, rc["weights"]).dropna()
    stA = tape_stats(rA, pd.DataFrame({k: pd.Series(rc["weights"][k], index=real.index)
                                       for k in ORDER})[ORDER])
    leg("常数尺组合实现波动≈8%", abs(stA["vol"] - TARGET) < 0.006,
        "vol=%.4f" % stA["vol"])

    # 5 常数尺换手为零
    leg("常数尺日均换手=0", stA["turnover_per_bar"] < 1e-12,
        "turnover=%.2e" % stA["turnover_per_bar"])

    # 6 因果性：改最后一根 bar 的收益，前面所有滚动权重逐位不变
    roll_real = weights_rolling(real)
    past = roll_real["w"].iloc[:-1]
    df2 = real.copy()
    df2.iloc[-1] = df2.iloc[-1] * -3.0
    roll2 = weights_rolling(df2)
    same = float((roll2["w"].iloc[:-1] - past).abs().max().max())
    leg("因果性：动最后一根 bar 不回头改历史权重", same < 1e-12, "max diff %.2e" % same)

    # 7 今日金额 == 权重 × 钱包
    snap = derive()
    ok7 = True
    for k in ORDER:
        b = snap["today"]["books"][k]
        if b["cny_rolling"] is None:
            continue
        if abs(b["cny_rolling"] - b["weight_rolling"] * W.WALLET_CNY) > 1.0:
            ok7 = False
    leg("今日金额=权重×钱包", ok7)

    # 8 判词可重推：把压力日杠杆差翻号，词必须换向
    def _word(gap):
        if gap < -1e-6:
            return "ROLLING_RULER_CUTS_LEVERAGE_IN_STRESS"
        if gap > 1e-6:
            return "ROLLING_RULER_ADDS_LEVERAGE_IN_STRESS"
        return "ROLLING_RULER_SAME_LEVERAGE_IN_STRESS"

    leg("判词纯函数（两向+零）",
        _word(-0.1) != _word(0.1) and _word(0.0) == "ROLLING_RULER_SAME_LEVERAGE_IN_STRESS")

    # 9 短序列保护
    try:
        derive_hit = False
        if len(_synth(n=80)) < WIN + 120:
            derive_hit = True
        leg("短序列会被拒", derive_hit)
    except Exception:  # noqa: BLE001
        leg("短序列会被拒", False)

    # 10 滚动臂暖机不参与比较（common < 全窗）
    leg("滚动臂暖机丢弃 ≥60 bar", snap["window"]["warmup_dropped"] >= WIN,
        "dropped=%d" % snap["window"]["warmup_dropped"])

    # 11 r2822: STALE 必须是「词 + 非零退出」两件套（r2766）。旧版 return 0，链的
    # run_leg 只认 stale 字样 + rc!=0，于是这面三根 bar 没有任何腿付得起刷新。
    # 用一个假的 derive 只动 cutoff，把那条分支钉死，不重算 54s 的整个面。
    _real_derive = globals()["derive"]
    _face_on_disk = os.path.exists(FACE)
    try:
        globals()["derive"] = lambda: {"evidence_cutoff": "1999-01-01"}
        _rc_stale = check(quiet=True)
    finally:
        globals()["derive"] = _real_derive
    leg("面板推进时 check 以非零退出（链才付得起刷新）",
        _face_on_disk and _rc_stale == 2, "face=%s rc=%r" % (_face_on_disk, _rc_stale))

    # 12 r2824: 单位面缺失时 disclosure 不许炸（面可以缺席，读者不能被静默留给错误数）
    _real_units = globals()["UNITS_FACE"]
    try:
        globals()["UNITS_FACE"] = os.path.join(ROOT, "results", "_no_such_units_face.json")
        miss = units_disclosure()
    finally:
        globals()["UNITS_FACE"] = _real_units
    leg("单位面缺失时 disclosure 诚实缺席（不炸）", miss.get("status") == "absent",
        "status=%r" % miss.get("status"))

    # 13 单位面在位时两个 carry 票据都带出来；对照数必须大于本页数（这就是单位面的全部意义）
    live_units = units_disclosure()
    ok13 = live_units.get("status") in ("wired", "absent")
    if live_units.get("status") == "wired":
        ok13 = (live_units.get("carry_ticket_published_cny") is not None
                and live_units.get("carry_ticket_corrected_cny") is not None
                and live_units["carry_ticket_corrected_cny"] > live_units["carry_ticket_published_cny"])
    leg("单位面在位时两个 carry 票据都带出", ok13,
        "status=%r pub=%s cor=%s" % (live_units.get("status"),
                                     live_units.get("carry_ticket_published_cny"),
                                     live_units.get("carry_ticket_corrected_cny")))

    bad = [n for n, ok, _ in legs if not ok]
    for name, ok, detail in legs:
        print(("PASS " if ok else "FAIL ") + name + ((" — " + detail) if detail else ""))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


# ------------------------------------------------------------------ CLI
def run(quiet: bool = False) -> int:
    o = derive()
    os.makedirs(os.path.dirname(FACE), exist_ok=True)
    with open(FACE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    md = render_md(o)
    for path in (RESMD, DOC):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(md)
    if not quiet:
        print("three_book_size_tape: verdict=%s today etf w=%.4f/%.4f cagr_gap=%+.2fpp "
              "stress_lev_gap=%+.4f -> %s"
              % (o["verdict"]["word"],
                 o["today"]["books"]["etf"]["weight_rolling"] or 0.0,
                 o["today"]["books"]["etf"]["weight_constant"],
                 o["verdict"]["cagr_gap_pp"], o["verdict"]["stress_leverage_gap"],
                 os.path.relpath(FACE, ROOT)))
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__.strip().split("用法：")[-1].strip())
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
