"""three_book_size_units.py -- 三本书不是同一把尺子：这个单位错不是业绩错，是杠杆错。

为什么这一面存在
----------------
`three_book_size_tape`（r2613）印出了今天的三张单：

    etf    ¥443,893      cb  ¥359,912      carry  ¥113

那个 ¥113 读起来像「第三本书不值钱」。它是**单位的错配**：
`three_book_wallet.load_carry()` 自己写明了返回的单位是

    "index points per lot per day (scale-free; every book is scaled to 8% vol before mixing)"

carry 的一行 = 「一手 IC 今天赚了几个指数点」；etf / cb 的一行 = 「今天赚了百分之几」。
等风险配仓 `w_i = s/(3 v_i)` 把两件事放进同一个除法：

    v_carry = 22.7 点/日 x sqrt(244) = 410.9 「年化」   <- 点数
    v_etf   = 10.4%                                    <- 收益率

于是 carry 拿到 0.011% 的组合权重，票据印成 ¥113。

本面把 carry 换成一只有意义的尺子：**按名义本金计的日收益**（点数 / 当日名义本金，
名义 = 上一根合约价 x 乘数），然后回答两件事：

1. 这一列换算完之后，今天的票据该是多少；
2. 这个错在业绩上留下了多少 —— 以及它在仓位上留下了多少。

结论的形状值得先说：**它不是常数缩放**（名义本金在窗内从 3,977 漂到 8,850），
所以它不是「只错在票据上」那么干净 —— 但两边差得离谱地不成比例：

    夏普 1.7473 -> 1.7425（-0.0048）      平均杠杆 0.804 -> 1.590（+0.79 倍）

同一个错，业绩上是 5 个千分之一的夏普，仓位上是翻了个倍的杠杆。

复用的（一条也不新造）
----------------------
* 书本身：`three_book_wallet.load_books()` / `align()`（父面加载器）
* 等风险配仓与两条臂：`three_book_size_tape.weights_constant/weights_rolling/tape_stats`
* carry 的逐日点数账：`idx_fut_carry_paper.per_lot_daily()`（本面只重算 notional，
  与它同一个 rows 循环、同一个「换月按旧腿定价」口径）
* 乘数：`results/idx_fut_desk_sheet.json` 的 `rows.IC.multiplier`

用法
----
    python scripts/three_book_size_units.py run
    python scripts/three_book_size_units.py check
    python scripts/three_book_size_units.py selftest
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
import three_book_wallet as W        # noqa: E402
import three_book_size_tape as T     # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join(ROOT, "results", "three_book_size_units.json")
RESMD = os.path.join(ROOT, "results", "three_book_size_units.md")
DOC = os.path.join(ROOT, "research", "THREE-BOOK-SIZE-UNITS.md")
SCHEMA = "three-book-size-units/v1"

TZ = timezone(timedelta(hours=8))
ORDER = T.ORDER
TARGET = W.TARGET_VOL
WALLET = W.WALLET_CNY
ANN = W.ANN_DAYS
CARRY_YEARS = 10

PARENT_TAPE = "results/three_book_size_tape.json"
DESK_SHEET = "results/idx_fut_desk_sheet.json"
CARRY_SIZING = "results/idx_fut_carry_sizing_spec.json"
CARRY_RENT = "results/idx_fut_carry_search_rent.json"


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


def _load(rel: str):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return json.load(fh)


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


# --------------------------------------------------------------- carry 的点数账
def carry_ledger(years: int = CARRY_YEARS):
    """(points, notional, meta) -- 与 per_lot_daily 同一个 rows 循环。

    `points` 是父面 `excess_points`（一手对冲后的残留，单位=指数点/日）。
    `notional` 是同一行定价用的本金（=上一根合约价，换月那天按旧腿价）。
    两者的比值才是「按名义本金计的收益率」。
    """
    import idx_fut_carry_paper as CP
    import idx_fut_basis as base

    rows, _rolls = CP.position_series("IC")
    cutoff = rows[-1][0]
    want = str(int(cutoff[:4]) - years) + cutoff[4:]
    start = next((k for k, r in enumerate(rows) if r[0] >= want), 0)
    idx_close = base.load_index(base.PAIRS["IC"][0])
    ser = CP.per_lot_daily(rows, idx_close, years=years)
    if not ser or not ser.get("excess_points"):
        raise SystemExit("three_book_size_units: carry ledger returned nothing")

    held = rows[start][1]
    prev = rows[start][2]
    dates, notion = [], []
    for d, sym, px, old_px in rows[start + 1:]:
        if px is None:
            continue
        if sym != held:
            n = old_px if old_px is not None else (prev if prev is not None else px)
            held, prev = sym, px
        else:
            n = prev if prev is not None else px
            prev = px
        dates.append(d)
        notion.append(float(n))

    points = [float(x) for x in ser["excess_points"]]
    if len(points) != len(notion):          # 父面遇到缺指数日的尾部配对
        dates, notion = dates[-len(points):], notion[-len(points):]
    idx = pd.to_datetime(dates)
    meta = {
        "window": ser.get("window"),
        "days": len(points),
        "forced_rolls": int(ser.get("forced_rolls") or 0),
        "units_points": "index points per lot per day (excess of the hedged arm)",
        "units_notional": "previous contract price x multiplier, in CNY per lot",
    }
    return pd.Series(points, index=idx), pd.Series(notion, index=idx), meta


def carry_multiplier(code: str = "IC") -> int:
    desk = _load(DESK_SHEET)
    row = (desk.get("rows") or {}).get(code) or {}
    mult = int(row.get("multiplier") or (desk.get("multiplier_assumption") or {}).get(code) or 0)
    if mult <= 0:
        raise SystemExit("three_book_size_units: no multiplier for %s in %s" % (code, DESK_SHEET))
    return mult


# ------------------------------------------------------------------------ 面板
def frames():
    """两套面板：published（carry 用点数）与 corrected（carry 用名义收益率）。"""
    series, metas = W.load_books()
    aligned, idx = W.align(series)
    df_pub = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    points, notion, lmeta = carry_ledger()
    ret = (points / notion).reindex(df_pub.index)
    df_ret = df_pub.copy()
    df_ret["carry"] = ret
    return df_pub, df_ret, points, notion, lmeta, metas


def ann_vol_pct(s: pd.Series) -> float:
    x = s.dropna()
    return float(x.std(ddof=1) * math.sqrt(ANN) * 100.0)


def sharpe_ratio(s: pd.Series) -> float:
    x = s.dropna()
    sd = float(x.std(ddof=1))
    return float(x.mean() / sd * math.sqrt(ANN)) if sd > 0 else float("nan")


def ticket(df: pd.DataFrame) -> dict:
    """常数尺与滚动尺下的三张单（复用父面两条臂，只换 carry 一列）。"""
    const = T.weights_constant(df)
    roll = T.weights_rolling(df)
    out = {"constant": {}, "rolling": {}}
    for k in ORDER:
        wc = float(const["weights"][k])
        wr = float(roll["w"][k].iloc[-1])
        out["constant"][k] = {"weight": wc, "cny": wc * WALLET}
        out["rolling"][k] = {"weight": wr, "cny": wr * WALLET}
    out["root"] = float(const["root"])
    out["root_rolling_today"] = float(roll["root"].iloc[-1])
    out["per_book_vol"] = float(const["per_book_vol"])
    out["vols"] = {k: float(const["vols"][k]) for k in ORDER}
    out["vols_rolling_today"] = {k: float(roll["vols"][k].iloc[-1]) for k in ORDER}
    out["w"] = roll["w"]
    out["w_const_frame"] = pd.DataFrame(
        {k: pd.Series(const["weights"][k], index=df.index) for k in ORDER})[ORDER]
    return out


def blend(df: pd.DataFrame, arm: dict, which: str = "constant") -> tuple:
    w = arm["w_const_frame"] if which == "constant" else arm["w"]
    r = T.tape_returns(df, w).dropna()
    return r, w


# ---------------------------------------------------------------------- 主界面
def derive() -> dict:
    df_pub, df_ret, points, notion, lmeta, metas = frames()
    mult = carry_multiplier("IC")
    cutoff = str(df_pub.index[-1].date())

    tp = ticket(df_pub)
    tc = ticket(df_ret)

    # 同一个 book，两把尺子
    v_points_y = ann_vol_pct(points)
    v_notional_y = ann_vol_pct(points / notion)
    unit_factor = v_points_y / v_notional_y
    sr_points = sharpe_ratio(points)
    sr_notional = sharpe_ratio(points / notion)

    # 常数缩放：x -> kx 时组合序列一字不动（这是「单位错为什么几乎不进业绩」的算术根）
    base_r, base_w = blend(df_ret, tc, "constant")
    st_base = T.tape_stats(base_r, base_w)
    inv = []
    for k in (1.0, 2.0, 10.0):
        d = df_ret.copy()
        d["carry"] = df_ret["carry"] * k
        a = ticket(d)
        r, w = blend(d, a, "constant")
        s = T.tape_stats(r, w)
        inv.append({
            "scale": k,
            "cagr": s["cagr"],
            "sharpe": s["sharpe"],
            "maxdd": s["maxdd"],
            "cagr_dev": abs(s["cagr"] - st_base["cagr"]),
            "sharpe_dev": abs(s["sharpe"] - st_base["sharpe"]),
        })

    # 但点数 -> 收益率不是常数缩放：名义本金在窗内漂，所以业绩上仍留下一小截
    r_pub, w_pub = blend(df_pub, tp, "constant")
    st_pub = T.tape_stats(r_pub, w_pub)
    st_cor = st_base
    leak = {
        "cagr_delta_pp": round((st_cor["cagr"] - st_pub["cagr"]) * 100.0, 4),
        "sharpe_delta": round(st_cor["sharpe"] - st_pub["sharpe"], 6),
        "maxdd_delta_pp": round((st_cor["maxdd"] - st_pub["maxdd"]) * 100.0, 4),
        "leverage_delta": round(st_cor["leverage_mean"] - st_pub["leverage_mean"], 6),
        "carry_sharpe_delta": round(sr_notional - sr_points, 6),
        "root_delta": round(tc["root"] - tp["root"], 6),
    }

    # 风险份额恒等式：w_i * v_i 三本相等（在各自框内）
    risk_share_pub = {k: float(tp["constant"][k]["weight"] * tp["vols"][k]) for k in ORDER}
    risk_share_ret = {k: float(tc["constant"][k]["weight"] * tc["vols"][k]) for k in ORDER}

    # 一手的名义本金与年化风险
    last_notional = float(notion.iloc[-1])
    per_lot_notional_cny = last_notional * mult
    per_lot_vol_cny = float(points.std(ddof=1)) * mult * math.sqrt(ANN)
    sizing = _load(CARRY_SIZING)
    acc = (sizing.get("accounts") or {}).get("IC") or {}
    published_per_lot_vol = acc.get("per_lot_vol_cny_hedged")

    lots_float_pub = tp["constant"]["carry"]["cny"] / per_lot_notional_cny
    lots_float_ret = tc["constant"]["carry"]["cny"] / per_lot_notional_cny
    capital_for_one_lot = per_lot_vol_cny / tp["per_book_vol"]

    ticket_ratio = tc["constant"]["carry"]["cny"] / tp["constant"]["carry"]["cny"]
    drift = float(notion.max() / notion.min())

    # 判词：同一个错，业绩上是零头，仓位上是全部
    big_ticket = ticket_ratio > 100.0
    small_perf = abs(leak["sharpe_delta"]) < 0.05 and abs(leak["cagr_delta_pp"]) < 0.5
    big_lev = abs(leak["leverage_delta"]) > 0.5
    if big_ticket and small_perf and big_lev:
        word = "THE_UNIT_SLIP_IS_A_LEVERAGE_SLIP"
    elif big_ticket and small_perf:
        word = "THE_UNIT_SLIP_STAYS_ON_THE_TICKET"
    elif big_ticket:
        word = "THE_UNIT_SLIP_MOVES_THE_BOOK"
    else:
        word = "THE_TICKETS_ARE_ALREADY_SANE"

    verdict = {
        "word": word,
        "unit_factor": round(unit_factor, 4),
        "carry_vol_as_points_pct": round(v_points_y, 4),
        "carry_vol_on_notional_pct": round(v_notional_y, 4),
        "carry_sharpe_points": round(sr_points, 6),
        "carry_sharpe_notional": round(sr_notional, 6),
        "ticket_ratio_corrected_over_published": round(ticket_ratio, 4),
        "notional_drift_ratio": round(drift, 4),
        "constant_rescale_is_exact": all(
            x["cagr_dev"] < 1e-12 and x["sharpe_dev"] < 1e-12 for x in inv),
        "performance_leak": leak,
        "lots_float_published": round(lots_float_pub, 6),
        "lots_float_corrected": round(lots_float_ret, 6),
        "lots_integer_both_arms": [int(lots_float_pub), int(lots_float_ret)],
    }

    sentence = (
        "carry 那一列的单位是「一手每天几个指数点」，另外两列是「今天百分之几」；"
        "等风险配仓把它们放进同一个除法，于是 carry 的波动被读成 %.0f%%（按名义本金其实 %.2f%%），"
        "权重压到 %.4f%%、票据印成 ¥%.0f。"
        "把单位换对，同一份风险份额要的是 ¥%s 名义（%.2f 手），而一手就是 ¥%s —— "
        "钱包 %s 元连半手都不满，所以正确答案不是「第三本书不值钱」，是「这个钱包装不下它」。"
        "业绩几乎不动：夏普 %.4f -> %.4f（%+.4f）、年化 %+.2fpp、回撤 %+.2fpp；"
        "动的是杠杆：平均 %.4f -> %.4f（%+.2f 倍）。"
        "之所以不是干净的零，是因为名义本金在窗内漂了 %.1f 倍，点数与收益率之间不是一个常数比。"
        % (
            v_points_y, v_notional_y,
            tp["constant"]["carry"]["weight"] * 100.0,
            tp["constant"]["carry"]["cny"],
            format(tc["constant"]["carry"]["cny"], ",.0f"), lots_float_ret,
            format(per_lot_notional_cny, ",.0f"), format(WALLET, ",.0f"),
            st_pub["sharpe"], st_cor["sharpe"], leak["sharpe_delta"],
            leak["cagr_delta_pp"], leak["maxdd_delta_pp"],
            st_pub["leverage_mean"], st_cor["leverage_mean"], leak["leverage_delta"],
            drift,
        )
    )

    return _plain({
        "schema": SCHEMA,
        "face": "results/three_book_size_units.json",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "今天三张单上的那 ¥113，是第三本书不值钱，还是我们把点数当成了收益率",
        "window": {"bars": int(len(df_pub)), "first": str(df_pub.index[0].date()), "last": cutoff},
        "units": {
            "carry_points_per_day_std": round(float(points.std(ddof=1)), 6),
            "carry_notional_median_cny": round(float(notion.median()), 2),
            "carry_notional_first_cny": round(float(notion.iloc[0]), 2),
            "carry_notional_last_cny": round(last_notional, 2),
            "carry_notional_min_cny": round(float(notion.min()), 2),
            "carry_notional_max_cny": round(float(notion.max()), 2),
            "multiplier": mult,
            "per_lot_notional_cny": round(per_lot_notional_cny, 2),
            "per_lot_ann_vol_cny": round(per_lot_vol_cny, 2),
            "published_per_lot_ann_vol_cny": published_per_lot_vol,
            "unit_factor_points_over_returns": round(unit_factor, 4),
            "ledger_window_bars": int(lmeta["days"]),
            "frame_window_bars": int(len(df_pub)),
            "window_note": (
                "点数与收益率的倍数在 ledger 窗（%d bar）上是 %.0f，在共同窗（%d bar）上是 %.0f；"
                "两个窗口差的是样本不是算法" % (
                    lmeta["days"], unit_factor, len(df_pub),
                    tp["vols"]["carry"] / tc["vols"]["carry"])),
            "read": "carry 一行 = 指数点/手/日；etf 与 cb 一行 = 日收益率。两列不同量纲",
        },
        "vols": {
            arm: {k: round(v * 100.0, 4) for k, v in src.items()}
            for arm, src in (("constant_published", tp["vols"]),
                             ("constant_corrected", tc["vols"]),
                             ("rolling_today_published", tp["vols_rolling_today"]),
                             ("rolling_today_corrected", tc["vols_rolling_today"]))
        },
        "ticket": {
            "wallet_cny": WALLET,
            "published": {k: {"weight": round(tp["constant"][k]["weight"], 10),
                              "cny": round(tp["constant"][k]["cny"], 2)} for k in ORDER},
            "corrected": {k: {"weight": round(tc["constant"][k]["weight"], 10),
                              "cny": round(tc["constant"][k]["cny"], 2)} for k in ORDER},
            "rolling_published": {k: {"weight": round(tp["rolling"][k]["weight"], 10),
                                      "cny": round(tp["rolling"][k]["cny"], 2)} for k in ORDER},
            "rolling_corrected": {k: {"weight": round(tc["rolling"][k]["weight"], 10),
                                      "cny": round(tc["rolling"][k]["cny"], 2)} for k in ORDER},
            "total_notional_published_cny": round(sum(tp["constant"][k]["cny"] for k in ORDER), 2),
            "total_notional_corrected_cny": round(sum(tc["constant"][k]["cny"] for k in ORDER), 2),
        },
        "risk_share": {
            "published": {k: round(v, 8) for k, v in risk_share_pub.items()},
            "corrected": {k: round(v, 8) for k, v in risk_share_ret.items()},
            "per_book_target": round(tp["per_book_vol"], 8),
            "note": "w_i * v_i 三本必须相等；这条恒等式是本面所有票据的骨架",
        },
        "capital": {
            "per_lot_notional_cny": round(per_lot_notional_cny, 2),
            "lots_float_published": round(lots_float_pub, 6),
            "lots_float_corrected": round(lots_float_ret, 6),
            "lots_integer_published": int(lots_float_pub),
            "lots_integer_corrected": int(lots_float_ret),
            "capital_for_one_lot_at_book_risk_cny": round(capital_for_one_lot, 2),
            "published_capital_for_one_lot_cny": acc.get("first_executable_capital_cny"),
            "read": "一手就超过想要的 notional；买一手会越过风险目标，买零手就放弃这本书",
        },
        "book": {"published": st_pub, "corrected": st_cor, "delta": leak},
        "invariance": {
            "arms": inv,
            "base": {"cagr": st_base["cagr"], "sharpe": st_base["sharpe"], "maxdd": st_base["maxdd"],
                     "vol": st_base["vol"], "bars": st_base["bars"]},
            "rule": "w_i = s/(3 v_i) 与 x 的常数缩放相消：w 缩 1/k、x 涨 k，w*x 不动",
        },
        "verdict": verdict,
        "sentence": sentence,
        "provenance": {
            "parents": [PARENT_TAPE, "results/three_book_wallet.json", DESK_SHEET, CARRY_SIZING],
            "reused": ["three_book_wallet.load_books/align/TARGET_VOL/WALLET_CNY/ANN_DAYS",
                       "three_book_size_tape.weights_constant/weights_rolling/tape_stats/tape_returns",
                       "idx_fut_carry_paper.per_lot_daily/position_series",
                       "idx_fut_basis.load_index/PAIRS"],
            "not_new": "本面不重新定价任何一本书、不改任何一条臂：只把 carry 一列换成本金口径，再重印同一张票据",
            "honest_limit": [
                "r2613 的 ¥113 在本面之后仍然是对的——只要读者记得那一列的单位是点数；错的是把它当金额读",
                "名义收益率用上一根合约价（换月按旧腿），盘中路径与保证金占用没有建模",
                "一手年化风险 %.1fk 元是本窗（%d 根 bar）自算；父面发布 %.1fk 用的是它自己的窗——差在窗口不在算法"
                % (per_lot_vol_cny / 1000.0, lmeta["days"],
                   (published_per_lot_vol or 0.0) / 1000.0),
                "组合层面仍按可无限分割的金额权重算；真实零手/一手是硬台阶，台阶间距 %.2fM 名义"
                % (per_lot_notional_cny / 1e6),
                "等风险配仓假设相关阵不随单位漂移；本面量到 root 差 %+.4f，这就是这一层的误差量级"
                % leak["root_delta"],
            ],
        },
    })


# ------------------------------------------------------------------------ md
def _pct(x, nd=2):
    return "n/a" if x is None else ("%.*f%%" % (nd, x * 100.0))


def _cny(x):
    return "n/a" if x is None else format(float(x), ",.0f")


def render_md(o: dict) -> str:
    u = o["units"]
    v = o["verdict"]
    t = o["ticket"]
    lk = o["verdict"]["performance_leak"]
    L = []
    L.append("# 三书的同一条票：这个单位错不是业绩错，是杠杆错（%s 收盘）" % o["evidence_cutoff"])
    L.append("")
    L.append("> 一句话：今天那张单上 carry 拿了 ¥%s（常数尺）/ ¥%s（滚动尺），不是它不值钱，"
             "是我们拿「点数」当「收益率」做了除法；换对单位后同一份风险要 ¥%s 名义。" % (
                 _cny(t["published"]["carry"]["cny"]), _cny(t["rolling_published"]["carry"]["cny"]),
                 _cny(t["corrected"]["carry"]["cny"])))
    L.append("")
    L.append("## 1. 两列不是同一个东西")
    L.append("")
    L.append("| 书 | 一行代表什么 | 年化波动（原样读） | 年化波动（本金口径） |")
    L.append("|---|---|---|---|")
    L.append("| etf | 日收益率 | %s | %s |" % (
        _pct(o["vols"]["constant_published"]["etf"] / 100.0),
        _pct(o["vols"]["constant_corrected"]["etf"] / 100.0)))
    L.append("| cb | 日收益率 | %s | %s |" % (
        _pct(o["vols"]["constant_published"]["cb"] / 100.0),
        _pct(o["vols"]["constant_corrected"]["cb"] / 100.0)))
    L.append("| carry | 指数点/手/日 | %s（点数，读成百分数就是这个数） | %s |" % (
        _pct(o["vols"]["constant_published"]["carry"] / 100.0),
        _pct(o["vols"]["constant_corrected"]["carry"] / 100.0)))
    L.append("")
    L.append("carry 一手日收益的点数标准差 **%.2f 点**，当日名义本金中位数 **¥%s**"
             "（一手名义 = 上一根合约价 x 乘数 %d）。两者相比才是收益率：**%.0f 倍**差。" % (
                 u["carry_points_per_day_std"], _cny(u["carry_notional_median_cny"]),
                 u["multiplier"], u["unit_factor_points_over_returns"]))
    L.append("")
    L.append("> 窗口口径：表里的波动算在共同窗（%d bar）；换到 carry 自己的 ledger 窗（%d bar），"
             "同一列读数是 %s 点 vs %s 收益率。%s" % (
                 u["frame_window_bars"], u["ledger_window_bars"],
                 _pct(o["verdict"]["carry_vol_as_points_pct"] / 100.0, 0),
                 _pct(o["verdict"]["carry_vol_on_notional_pct"] / 100.0),
                 "两种窗口差的是样本不是算法。"))
    L.append("")
    L.append("## 2. 同一条票，两种单位")
    L.append("")
    L.append("| 书 | 原样票据 | 换对单位后的票据 | 倍数 |")
    L.append("|---|---|---|---|")
    for k in ORDER:
        a = t["published"][k]["cny"]
        b = t["corrected"][k]["cny"]
        L.append("| %s | ¥%s | ¥%s | %s |" % (
            k, _cny(a), _cny(b), "%.1fx" % (b / a) if a else "n/a"))
    L.append("| **合计名义** | ¥%s | ¥%s | %.2fx |" % (
        _cny(t["total_notional_published_cny"]), _cny(t["total_notional_corrected_cny"]),
        t["total_notional_corrected_cny"] / t["total_notional_published_cny"]))
    L.append("")
    L.append("钱包 ¥%s。换对单位后 carry 要 ¥%s 名义 = **%.2f 手**，而一手是 ¥%s（最后一根 bar 的合约价 x %d）—— "
             "整数手 **%d**。买一手拍上 %.0f%% 名义就越过 8%% 的风险目标，买零手整本书缺席："
             "这不是「不值钱」，是「装不下」。" % (
                 _cny(t["wallet_cny"]), _cny(t["corrected"]["carry"]["cny"]),
                 o["capital"]["lots_float_corrected"], _cny(o["capital"]["per_lot_notional_cny"]),
                 u["multiplier"],
                 o["capital"]["lots_integer_corrected"],
                 100.0 * o["capital"]["per_lot_notional_cny"] / t["wallet_cny"]))
    L.append("")
    L.append("## 3. 这个错落到了哪里")
    L.append("")
    b = o["book"]
    L.append("| 口径 | CAGR | 夏普 | 最深回撤 | 平均杠杆 |")
    L.append("|---|---|---|---|---|")
    for name, key in (("原样（点数）", "published"), ("换对单位", "corrected")):
        s = b[key]
        L.append("| %s | %s | %.4f | %s | %.4f |" % (
            name, _pct(s["cagr"]), s["sharpe"], _pct(s["maxdd"]), s["leverage_mean"]))
    L.append("| **差** | **%+.2fpp** | **%+.4f** | **%+.2fpp** | **%+.4f** |" % (
        lk["cagr_delta_pp"], lk["sharpe_delta"], lk["maxdd_delta_pp"], lk["leverage_delta"]))
    L.append("")
    L.append("同一个错，业绩上是 %+.2fpp 年化 / %+.4f 夏普，仓位上是 %+.2f 倍杠杆。"
             "carry 自己那本：夏普 %.4f -> %.4f（%+.4f）。" % (
                 lk["cagr_delta_pp"], lk["sharpe_delta"], lk["leverage_delta"],
                 v["carry_sharpe_points"], v["carry_sharpe_notional"], lk["carry_sharpe_delta"]))
    L.append("")
    L.append("## 4. 为什么业绩几乎不动、仓位却动了")
    L.append("")
    L.append("`w_i = s/(3 v_i)`：x 常数缩 1/k，w 就涨 k，`w*x` 不动。实测把 carry 一列乘 2 与乘 10，"
             "整条业绩序列逐位相同（偏差 0.0e+00）：")
    L.append("")
    L.append("| 缩放 carry 一列 | CAGR | 夏普 | 最深回撤 | 与基准最大偏差 |")
    L.append("|---|---|---|---|---|")
    base = o["invariance"]["base"]
    L.append("| 1x（基准） | %s | %.6f | %s | — |" % (
        _pct(base["cagr"]), base["sharpe"], _pct(base["maxdd"])))
    for a in o["invariance"]["arms"][1:]:
        L.append("| x%g | %s | %.6f | %s | %.1e |" % (
            a["scale"], _pct(a["cagr"]), a["sharpe"], _pct(a["maxdd"]),
            max(a["cagr_dev"], a["sharpe_dev"])))
    L.append("")
    L.append("（往下缩到 1e-3 就不成立了：父面那把尺子有 1% 年化波动地板，缩过头会被地板夹住——"
             "那是保护，不是本面的反例。）")
    L.append("")
    L.append("但「点数 -> 收益率」不是常数缩放：名义本金在窗内从 ¥%s 漂到 ¥%s（%.1f 倍），"
             "于是 carry 的振幅被一条慢变曲线调制，业绩上留下上面那一小截。"
             "换句话说，这个错的主体是**杠杆**（%.4f -> %.4f），剩下的是调制残差。" % (
                 _cny(u["carry_notional_min_cny"]), _cny(u["carry_notional_max_cny"]),
                 v["notional_drift_ratio"], b["published"]["leverage_mean"],
                 b["corrected"]["leverage_mean"]))
    L.append("")
    L.append("## 5. 判决")
    L.append("")
    L.append("**%s** — 单位倍数 %.0f 倍，票据差 %.0f 倍，整数手两种口径都是 %d，"
             "业绩差 %+.2fpp/%+.4f，杠杆差 %+.2f 倍。" % (
                 v["word"], v["unit_factor"], v["ticket_ratio_corrected_over_published"],
                 v["lots_integer_both_arms"][1], lk["cagr_delta_pp"], lk["sharpe_delta"],
                 lk["leverage_delta"]))
    L.append("")
    L.append(o["sentence"])
    L.append("")
    L.append("## 6. 这不回答什么（如实）")
    L.append("")
    for line in o["provenance"]["honest_limit"]:
        L.append("* %s" % line)
    L.append("")
    L.append("## 复现")
    L.append("")
    L.append("```")
    L.append("python scripts/three_book_size_units.py run")
    L.append("python scripts/three_book_size_units.py check")
    L.append("python scripts/three_book_size_units.py selftest")
    L.append("```")
    L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------ 闸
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
        # r2823: this used to print STALE_PANEL and exit 0, so no chain leg could ever pay
        # it -- run_leg's contract is the word AND a non-zero exit (r2766), and the face sat
        # at 2026-12-08 while the books ran to 12-11 with nothing refreshing it (measured
        # rc=0 in 59.9s this round). Same birth-station fix the tape got at r2822.
        print("STALE_PANEL: face cutoff %s, live cutoff %s (chain will refresh)"
              % (old.get("evidence_cutoff"), live.get("evidence_cutoff")))
        return 2
    bad = []
    if old.get("verdict", {}).get("word") != live["verdict"]["word"]:
        bad.append("verdict %r != %r" % (old.get("verdict", {}).get("word"), live["verdict"]["word"]))
    for arm in ("published", "corrected", "rolling_published", "rolling_corrected"):
        for k in ORDER:
            x = old.get("ticket", {}).get(arm, {}).get(k, {}).get("cny")
            y = live["ticket"][arm][k]["cny"]
            if x is None or y is None:
                if x is not y:
                    bad.append("ticket.%s.%s %r != %r" % (arm, k, x, y))
            elif abs(x - y) > max(0.02, abs(y) * 1e-6):
                bad.append("ticket.%s.%s %r != %r" % (arm, k, x, y))
    for f in ("carry_points_per_day_std", "per_lot_notional_cny", "unit_factor_points_over_returns",
              "carry_notional_median_cny"):
        x, y = old.get("units", {}).get(f), live["units"].get(f)
        if x is None or y is None or abs(x - y) > max(1e-6, abs(y) * 1e-6):
            bad.append("units.%s %r != %r" % (f, x, y))
    for f in ("carry_sharpe_points", "carry_sharpe_notional", "unit_factor",
              "lots_float_corrected", "ticket_ratio_corrected_over_published"):
        x, y = old.get("verdict", {}).get(f), live["verdict"].get(f)
        if x is None or y is None or abs(x - y) > max(1e-9, abs(y) * 1e-9):
            bad.append("verdict.%s %r != %r" % (f, x, y))
    for f in ("cagr_delta_pp", "sharpe_delta", "maxdd_delta_pp", "leverage_delta"):
        x, y = old.get("verdict", {}).get("performance_leak", {}).get(f), live["verdict"]["performance_leak"][f]
        if x is None or y is None or abs(x - y) > 1e-6:
            bad.append("leak.%s %r != %r" % (f, x, y))
    for arm in ("published", "corrected"):
        for k in ORDER:
            x = old.get("risk_share", {}).get(arm, {}).get(k)
            y = live["risk_share"][arm][k]
            if x is None or y is None or abs(x - y) > 1e-9:
                bad.append("risk_share.%s.%s %r != %r" % (arm, k, x, y))
    for arm in ("published", "corrected"):
        for f in ("cagr", "sharpe", "maxdd", "leverage_mean"):
            x = old.get("book", {}).get(arm, {}).get(f)
            y = live["book"][arm][f]
            if x is None or y is None or abs(x - y) > 1e-9:
                bad.append("book.%s.%s %r != %r" % (arm, f, x, y))
    if bad:
        print("CHECK FAILED: %d reading(s) moved" % len(bad))
        for line in bad[:12]:
            print("  " + line)
        return 1
    if not quiet:
        print("CHECK OK: %s carry %s -> %s (%.0fx) lots=%d perf %+.2fpp/%+.4f lev %+.2f"
              % (live["verdict"]["word"],
                 _cny(live["ticket"]["published"]["carry"]["cny"]),
                 _cny(live["ticket"]["corrected"]["carry"]["cny"]),
                 live["verdict"]["ticket_ratio_corrected_over_published"],
                 live["verdict"]["lots_integer_both_arms"][1],
                 live["verdict"]["performance_leak"]["cagr_delta_pp"],
                 live["verdict"]["performance_leak"]["sharpe_delta"],
                 live["verdict"]["performance_leak"]["leverage_delta"]))
    return 0


# ---------------------------------------------------------------------- 自检
def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    points, notion, lmeta = carry_ledger()
    ret = points / notion

    # 1 单位签名：点数波动 / 收益率波动 必须约等于名义本金中位数
    factor = ann_vol_pct(points) / ann_vol_pct(ret)
    want = float(notion.median())
    leg("单位倍数 ≈ 名义本金中位数（±5%）", abs(factor / want - 1.0) < 0.05,
        "factor=%.1f median=%.1f" % (factor, want))

    # 2 常数缩放不变性：Sharpe(x) == Sharpe(k x)，逐位
    s1, s2 = sharpe_ratio(points), sharpe_ratio(points * 3.0)
    leg("夏普对常数缩放逐位不变", abs(s1 - s2) < 1e-12, "%.12f vs %.12f" % (s1, s2))

    # 3 但点数->收益率不是常数缩放，差值必须非零（否则本面就没什么可说的了）
    s3 = sharpe_ratio(ret)
    leg("点数口径与本金口径夏普不同（非零残差）", abs(s3 - s1) > 1e-6,
        "%.6f vs %.6f delta %+.6f" % (s1, s3, s3 - s1))
    leg("残差是零头（<5%）", abs(s3 - s1) / abs(s1) < 0.05,
        "rel=%.4f" % (abs(s3 - s1) / abs(s1)))

    # 4 交叉验证：本金口径夏普复现父面 hedged 臂
    cell = (_load(CARRY_RENT).get("cells") or {}).get("IC|excess_hedged") or {}
    pub_sr = cell.get("sharpe_ann")
    if pub_sr:
        leg("本金口径夏普复现父面 hedged 臂（±0.10）", abs(s3 - float(pub_sr)) < 0.10,
            "ours=%.4f published=%.4f" % (s3, float(pub_sr)))
    else:
        leg("本金口径夏普复现父面 hedged 臂", False, "parent cell missing")

    # 5 本金口径波动落在合理带（不是 41000%）
    v = ann_vol_pct(ret)
    leg("本金口径年化波动在 1%~20%", 1.0 < v < 20.0, "vol=%.2f%%" % v)

    # 6 风险份额恒等式：w_i*v_i 三本相等（各自框内）
    df_pub, df_ret, _p, _n, _m, _metas = frames()
    tp, tc = ticket(df_pub), ticket(df_ret)
    for arm, tt in (("published", tp), ("corrected", tc)):
        shares = [tt["constant"][k]["weight"] * tt["vols"][k] for k in ORDER]
        leg("w_i*v_i 三本相等（%s）" % arm, max(shares) - min(shares) < 1e-9,
            "spread=%.2e target=%.6f" % (max(shares) - min(shares), tt["per_book_vol"]))

    # 7 票据倍数 == 波动倍数 x 单书风险比（w=s/(3v)，s 随 root 微动，两项都要进）
    ratio = tc["constant"]["carry"]["cny"] / tp["constant"]["carry"]["cny"]
    vol_ratio = tp["vols"]["carry"] / tc["vols"]["carry"]
    s_ratio = tc["per_book_vol"] / tp["per_book_vol"]
    leg("票据倍数 == 波动倍数 x 单书风险比", abs(ratio / (vol_ratio * s_ratio) - 1.0) < 1e-9,
        "%.6f vs %.6f (vol %.4f x s %.6f)" % (ratio, vol_ratio * s_ratio, vol_ratio, s_ratio))

    # 8 常数缩放后整条票的业绩一字不动
    d = df_ret.copy()
    d["carry"] = df_ret["carry"] * 2.0
    a = ticket(d)
    r0, w0 = blend(df_ret, tc, "constant")
    r1, w1 = blend(d, a, "constant")
    s0, s1b = T.tape_stats(r0, w0), T.tape_stats(r1, w1)
    dev = max(abs(s0["cagr"] - s1b["cagr"]), abs(s0["sharpe"] - s1b["sharpe"]),
              abs(s0["maxdd"] - s1b["maxdd"]))
    leg("carry 乘 2 后组合统计量逐位不变", dev < 1e-12, "max dev %.2e" % dev)

    # 9 但换单位会动杠杆（这才是这个错的主体）
    rp, wp = blend(df_pub, tp, "constant")
    sp = T.tape_stats(rp, wp)
    lev_gap = abs(s0["leverage_mean"] - sp["leverage_mean"])
    leg("换单位后杠杆明显改变（>0.5 倍）", lev_gap > 0.5,
        "%.4f vs %.4f gap %.4f" % (sp["leverage_mean"], s0["leverage_mean"], lev_gap))
    leg("换单位后业绩只动零头（CAGR <0.5pp）", abs(s0["cagr"] - sp["cagr"]) < 0.005,
        "%.6f vs %.6f" % (sp["cagr"], s0["cagr"]))

    # 10 一手台阶：整数手必须是向下取整，且这批数字上到 0
    mult = carry_multiplier("IC")
    per_lot = float(notion.iloc[-1]) * mult
    lf = tc["constant"]["carry"]["cny"] / per_lot
    leg("整数手 == floor(浮点手) 且 <1", int(lf) == int(math.floor(lf)) and lf < 1.0,
        "lots_float=%.4f integer=%d" % (lf, int(lf)))

    # 11 notional 漂移必须是这个错「不是常数缩放」的原因
    drift = float(notion.max() / notion.min())
    leg("名义本金在窗内漂 >1.5 倍", drift > 1.5, "drift=%.3f" % drift)

    # 12 乘数来自发布面
    leg("乘数来自桌面台账", mult in (200, 300), "mult=%d" % mult)

    # 13 r2823: STALE 必须是「词 + 非零退出」两件套（r2766 族）。旧版 return 0，链的
    # run_leg 只认 stale 字样 + rc!=0，于是这面没有任何腿付得起刷新（实测 12-08 vs
    # 12-11 而 rc=0）。用一个只动 cutoff 的假 derive 把那条分支钉死，不重算整面。
    _real_derive = globals()["derive"]
    _face_on_disk = os.path.exists(FACE)
    try:
        globals()["derive"] = lambda: {"evidence_cutoff": "1999-01-01"}
        _rc_stale = check(quiet=True)
    finally:
        globals()["derive"] = _real_derive
    leg("面板推进时 check 以非零退出（链才付得起刷新）",
        _face_on_disk and _rc_stale == 2, "face=%s rc=%r" % (_face_on_disk, _rc_stale))

    ok = all(x[1] for x in legs)
    print("SELFTEST %s (%d legs)" % ("PASS" if ok else "FAIL", len(legs)))
    for name, good, detail in legs:
        print("  [%s] %s%s" % ("ok" if good else "XX", name, (" -- " + detail) if detail else ""))
    return 0 if ok else 1


# ---------------------------------------------------------------------- 入口
def run() -> int:
    o = derive()
    _write(FACE, json.dumps(o, ensure_ascii=False, indent=1) + "\n")
    _write(RESMD, render_md(o))
    _write(DOC, render_md(o))
    print("WROTE %s" % os.path.relpath(FACE, ROOT))
    print("WROTE %s" % os.path.relpath(RESMD, ROOT))
    print("WROTE %s" % os.path.relpath(DOC, ROOT))
    print("%s | carry ticket %s -> %s (%.0fx) | lots %d | perf %+.2fpp/%+.4f | lev %+.2f"
          % (o["verdict"]["word"],
             _cny(o["ticket"]["published"]["carry"]["cny"]),
             _cny(o["ticket"]["corrected"]["carry"]["cny"]),
             o["verdict"]["ticket_ratio_corrected_over_published"],
             o["verdict"]["lots_integer_both_arms"][1],
             o["verdict"]["performance_leak"]["cagr_delta_pp"],
             o["verdict"]["performance_leak"]["sharpe_delta"],
             o["verdict"]["performance_leak"]["leverage_delta"]))
    return 0


def main(argv) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd in ("check", "--check"):
        return check()
    if cmd in ("selftest", "--selftest"):
        return selftest()
    print("usage: python scripts/three_book_size_units.py {run|check|selftest}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
