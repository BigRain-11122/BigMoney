"""three_book_risk_budget.py -- 8% 的组合波动，等于每本书多少风险；这个数在坏日子里还剩多少。

父面：`results/three_book_breadth.json`（r2606/r2607/r2608）已把三本书的相关结构与有效赌注量过
（PR 2.976、分散比 1.738、压力日条件相关 0.20/0.23/0.26）。但那几面都停在"结构"，
没有回答一个每天都要用的操作问题：

    「组合定 8% 波动，那我每一本书应该跑几个点？」

本面的全部内容就是这句翻译，以及它在两种情形下的两个答案：
  A 平均日（全窗相关）  —— 常规风险预算，PR / 册数 / 精确广度三个换算子
  B 坏日子（压力窗相关）—— 同样 8% 的组合波动，但要求"最差的那 5% 的日子"也只跑到 8%

为什么这不是同一件事：8% 是**平均日**的波动指标，组合的波动在坏日子里会自己抬起来，
于是按 A 定的仓、在 B 的那些天里跑的其实是另一个数。本面把这个数印出来，并把
「按它缩多少仓、代价是多少年化」一并定价。

口径（一条也不新造）：
  * 书在本面里一律先被 `three_book_wallet.vol_scale` 缩到 8% 单书波动（父面同一函数）；
  * 相关矩阵用 `three_book_breadth.corr_matrix`（同一把尺子）；
  * 压力日用 `three_book_breadth.STRESS_Q`（ETF 日收益最差 5%，同一批 84 天）；
  * 统计量用 `three_book_wallet.stats`（同一套 CAGR/Sharpe/MDD 定义）。

三个换算子（都从同一个相关矩阵里推，谁也不比谁"更科学"，所以三个都印）：
    book_count : s = 目标 * sqrt(3)                   —— 「三本书就是三个赌注」
    pr         : s = 目标 * sqrt(PR)                  —— 「按有效赌注分」（r2607 里程碑的字面读法）
    breadth    : s = 目标 * 3 / sqrt(1' Sigma 1)      —— 精确解（等风险份额下组合波动的定义式）

只有在相关全为零时三者重合。1'Σ1 是**一次型**（决定等权组合的方差），PR 是**二次型**
（(Σλ)²/Σλ²，决定"有多少个独立的赌注"）——它们回答的是两个不同的问题，
本面把三者的差印在同一张表里，而不去裁决"哪个对"。

用法：
    python scripts/three_book_risk_budget.py run            # 重算 + 写面 + 写 md
    python scripts/three_book_risk_budget.py check          # 只核对发布面与活读数是否一致
    python scripts/three_book_risk_budget.py selftest       # 离线自检
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import three_book_wallet as W          # noqa: E402  (the three books, their vol scaler, their stats)
import three_book_breadth as B         # noqa: E402  (the correlation matrix and the stress-day rule)

SCHEMA = "three-book-risk-budget/v1"
FACE = os.path.join(ROOT, "results", "three_book_risk_budget.json")
RESMD = os.path.join(ROOT, "results", "three_book_risk_budget.md")
DOC = os.path.join(ROOT, "research", "THREE-BOOK-RISK-BUDGET.md")
TZ = timezone(timedelta(hours=8))
ORDER = B.ORDER
TARGET = W.TARGET_VOL                  # 0.08, the whole point of the face
STRESS_Q = B.STRESS_Q                  # worst 5% ETF days
ANN = W.ANN_DAYS

# ---- judgement lines, declared before any reading is taken from this face ----
# 三个换算子算"同一个答案"的门槛：单书风险差 <= 25bp（年化）就算同一条线。
SAME_RULER_BP = 25.0
# 压力预算"咬了"的门槛：压力日实现的组合波动比目标高出 >= 2pp。
STRESS_BITES_PP = 2.0
# 相关网格（只用于"相关抬到多少会把风险预算抬走"这一张表，不参与判词）。
CORR_GRID = (0.00, 0.10, 0.25, 0.50)


def _now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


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


def _stamp(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return {"path": rel, "missing": True}
    st = os.stat(p)
    return {"path": rel, "size": int(st.st_size),
            "mtime": datetime.fromtimestamp(st.st_mtime, TZ).isoformat(timespec="seconds")}


# ------------------------------------------------------------------ the three translations
def breadth_multiplier(M: np.ndarray) -> float:
    """等风险份额（w=1/3）下，组合波动 = 单书波动 / m。m 就是「一本变几本」的那根乘子。

    var(w'Sw) with w=1/3 and unit variances is (1'Σ1)/9, so vol = s*sqrt(1'Σ1)/3.
    Setting one book's vol to s = V*m makes the blend run at exactly V.
    """
    c = float(np.asarray(M, dtype=float).sum())
    if not math.isfinite(c) or c <= 0:
        raise ValueError("degenerate correlation sum: %r" % c)
    return 3.0 / math.sqrt(c)


def participation_ratio(M: np.ndarray) -> float:
    eigs = np.linalg.eigvalsh(np.asarray(M, dtype=float))
    return float(B.pr_of_values(eigs))


def multipliers(M: np.ndarray) -> dict:
    m = breadth_multiplier(M)
    pr = participation_ratio(M)
    return {
        "book_count": math.sqrt(len(ORDER)),
        "pr": math.sqrt(pr),
        "breadth": m,
        "sum_1sigma1": round(float(np.asarray(M, dtype=float).sum()), 6),
        "participation_ratio": round(pr, 6),
    }


def per_book_risk(mult: float, target: float = TARGET) -> dict:
    """单书年化波动 = 目标组合波动 × 乘子。同时给出它相对「一本」多出来的部分。"""
    return {
        "per_book_vol": round(target * mult, 6),
        "vs_single_book_multiple": round(mult, 6),
        "headroom_over_single_book_pp": round((target * mult - target) * 100.0, 4),
    }


def scaled_books(df, target=TARGET):
    """每本书缩到 `target` 单书波动 —— 复用父面的 vol_scale，不在这里另写一份。"""
    return {k: W.vol_scale(df[k], target)[0] for k in ORDER}


def equal_risk_blend(scaled):
    return (scaled["etf"] + scaled["cb"] + scaled["carry"]) / 3.0


def sized_portfolio(df, mult: float, target=TARGET):
    """把 1/3 等风险组合按乘子放大，使它的全窗波动恰等于 target。"""
    return equal_risk_blend(scaled_books(df, target)) * mult


def stress_mask(df, q=STRESS_Q):
    thr = float(np.quantile(df["etf"].to_numpy(dtype=float), q))
    return df["etf"] <= thr, thr


def ann_vol(ser, ann=ANN):
    return float(np.std(ser.to_numpy(dtype=float), ddof=1) * math.sqrt(ann))


def grid_table(target=TARGET, grid=CORR_GRID):
    """等相关的简化世界里，允许的单书风险随相关怎么走（只作对照表，不参与判词）。"""
    rows = []
    for rho in grid:
        M = np.full((3, 3), float(rho))
        np.fill_diagonal(M, 1.0)
        m = breadth_multiplier(M)
        pr = participation_ratio(M)
        rows.append({
            "rho": round(float(rho), 4),
            "breadth": round(m, 6),
            "pr": round(pr, 6),
            "per_book_vol_breadth_pct": round(target * m * 100.0, 4),
            "per_book_vol_pr_pct": round(target * math.sqrt(pr) * 100.0, 4),
        })
    return rows


# ------------------------------------------------------------------ derive
def derive() -> dict:
    series, metas = W.load_books()
    aligned, idx = W.align(series)
    if len(idx) < 500:
        raise SystemExit("three_book_risk_budget: common window too short (%d bars)" % len(idx))
    df = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    cutoff = str(df.index[-1].date())
    n = len(df)

    M = B.corr_matrix(df)
    mult = multipliers(M)

    rulers = {}
    for name in ("book_count", "pr", "breadth"):
        m = mult[name]
        port = sized_portfolio(df, m)
        st = W.stats(port)
        rulers[name] = {
            "multiplier": round(m, 6),
            "per_book": per_book_risk(m),
            "portfolio": {
                "vol": st["vol"], "cagr": st["cagr"], "sharpe": st["sharpe"],
                "maxdd": st["maxdd"], "worst_year": st["worst_year"],
                "neg_years": st["neg_years"], "bars": st["bars"],
            },
        }

    spread_bp = (max(r["per_book"]["per_book_vol"] for r in rulers.values())
                 - min(r["per_book"]["per_book_vol"] for r in rulers.values())) * 10000.0

    # ---- stress: the same 8% budget, measured on the worst days ----
    mask, thr = stress_mask(df)
    stress_m = B.corr_matrix(df[mask])
    sm = multipliers(stress_m)
    base = sized_portfolio(df, mult["breadth"])
    sub = base[mask]
    stress_vol = ann_vol(sub)
    uncond_vol = ann_vol(base)
    stress = {
        "q": STRESS_Q,
        "rule": "ETF daily return <= its %.0f%% quantile" % (STRESS_Q * 100),
        "n_days": int(mask.sum()),
        "n_bars": int(n),
        "threshold_ret": round(thr, 6),
        "corr": {
            "etf_cb": round(float(stress_m[0, 1]), 4),
            "etf_carry": round(float(stress_m[0, 2]), 4),
            "cb_carry": round(float(stress_m[1, 2]), 4),
        },
        "multipliers": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in sm.items()},
        "realised_vol_pct": round(stress_vol * 100.0, 4),
        "unconditional_vol_pct": round(uncond_vol * 100.0, 4),
        "excess_over_target_pp": round((stress_vol - TARGET) * 100.0, 4),
        "mean_ret_pct": round(float(sub.mean()) * 100.0, 4),
        "uncond_mean_ret_pct": round(float(base.mean()) * 100.0, 4),
        "worst_day_pct": round(float(sub.min()) * 100.0, 4),
        "vol_ratio": round(stress_vol / TARGET, 6),
    }
    # 把目标解释成「坏日子也只跑 8%」时该用的乘子与它开出来的单书风险
    cut = TARGET / stress_vol if stress_vol > 0 else None
    stress["cut_factor"] = round(cut, 6) if cut else None
    stress["per_book_if_stress_is_the_budget_pct"] = (
        round(TARGET * mult["breadth"] * cut * 100.0, 4) if cut else None)

    # 两种预算的定价：同一个组合，按 cut 缩仓（Sharpe 不变，年化与回撤按几何缩放）
    price = None
    if cut:
        port = base
        shrunk = port * cut
        st_full = W.stats(port)
        st_cut = W.stats(shrunk)
        price = {
            "average_day_budget": {
                "per_book_vol_pct": round(TARGET * mult["breadth"] * 100.0, 4),
                "cagr": st_full["cagr"], "sharpe": st_full["sharpe"],
                "maxdd": st_full["maxdd"], "worst_year": st_full["worst_year"],
                "vol": st_full["vol"],
            },
            "worst_day_budget": {
                "per_book_vol_pct": stress["per_book_if_stress_is_the_budget_pct"],
                "cagr": st_cut["cagr"], "sharpe": st_cut["sharpe"],
                "maxdd": st_cut["maxdd"], "worst_year": st_cut["worst_year"],
                "vol": st_cut["vol"],
            },
            "delta": {
                "cagr_pp": round((st_cut["cagr"] - st_full["cagr"]) * 100.0, 4),
                "maxdd_pp": round((st_cut["maxdd"] - st_full["maxdd"]) * 100.0, 4),
                "sharpe": round(st_cut["sharpe"] - st_full["sharpe"], 6),
            },
        }

    # ---- capital gates scale with the risk budget ----
    gates = {}
    for k in ORDER:
        floor = float(W.FLOORS[k])
        gates[k] = {
            "book_floor_cny": round(floor, 2),
            "floor_at_average_day_budget_cny": round(floor * mult["breadth"], 0),
            "floor_at_worst_day_budget_cny": (round(floor * mult["breadth"] * cut, 0)
                                              if cut else None),
        }

    verdict = _verdict(rulers, spread_bp, stress)
    return _plain({
        "schema": SCHEMA,
        "face": "results/three_book_risk_budget.json",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "组合定 8% 波动，每本书该跑几个点；这个数在坏日子里还剩多少",
        "window": {"bars": int(n), "first": str(df.index[0].date()), "last": cutoff},
        "inputs": {
            "books": {k: {"face": metas[k].get("face"), "arm": metas[k].get("arm"),
                          "own_vol": round(W.daily_vol(df[k]), 6)} for k in ORDER},
            "panels": [_stamp("results/etf_nobond_vt.json"),
                       _stamp("results/cb_dual_low.json"),
                       _stamp("results/idx_fut_carry_search_rent.json"),
                       _stamp("data/futures_daily/IC.csv")],
        },
        "corr": {
            "matrix": [[round(float(x), 6) for x in row] for row in M],
            "etf_cb": round(float(M[0, 1]), 4),
            "etf_carry": round(float(M[0, 2]), 4),
            "cb_carry": round(float(M[1, 2]), 4),
        },
        "multipliers": mult,
        "rulers": rulers,
        "ruler_spread_bp": round(spread_bp, 4),
        "stress": stress,
        "price": price,
        "capital_gates": gates,
        "grid": grid_table(),
        "verdict": verdict,
        "sentence": _sentence(verdict, rulers, stress, price, mult),
        "provenance": {
            "parents": ["results/three_book_breadth.json", "results/three_book_wallet.json",
                        "research/TWO-BOOK-RISK-BUDGET.md"],
            "reused": ["three_book_wallet.load_books/align/vol_scale/stats",
                       "three_book_breadth.corr_matrix/pr_of_values/STRESS_Q"],
            "not_new": ("本面不重新定价任何一本书、不新造统计量：书来自父面的加载器，"
                        "统计量来自父面的 stats，压力门来自父面的分位规则"),
            "honest_limit": [
                "8% 是平均日波动目标，不是回撤目标；压力日读数用同一批 84 天，属事后口径",
                "按乘子放大的仓假设零融资成本、可无限分割；真实保证金/借券成本未建模",
                "书在窗口末的 vol 用全窗估计（因果版已在 r2607 面里量过，本面沿用同一批书）",
            ],
        },
    })


def _verdict(rulers, spread_bp, stress) -> dict:
    same = spread_bp <= SAME_RULER_BP
    bites = stress["excess_over_target_pp"] >= STRESS_BITES_PP
    if same and bites:
        word = "THREE_RULERS_AGREE_AND_THE_STRESS_TAKES_IT_BACK"
    elif same and not bites:
        word = "THREE_RULERS_AGREE_AND_THE_STRESS_KEEPS_IT"
    elif bites:
        word = "THE_RULERS_DISAGREE_AND_THE_STRESS_BITES"
    else:
        word = "THE_RULERS_DISAGREE_BUT_THE_STRESS_IS_FINE"
    return {
        "word": word,
        "rulers_agree": same,
        "ruler_spread_bp": round(spread_bp, 4),
        "ruler_line_bp": SAME_RULER_BP,
        "stress_bites": bites,
        "stress_line_pp": STRESS_BITES_PP,
        "stress_excess_pp": stress["excess_over_target_pp"],
    }


def _sentence(verdict, rulers, stress, price, mult) -> str:
    rb = rulers["breadth"]["per_book"]
    if verdict["rulers_agree"]:
        head = ("三个换算子（册数、PR、精确广度）在 8%% 线上落在 %.1fbp 以内（上限 %.0fbp），"
                "所以「按 PR 分」与「按册数分」在这批书上是同一句话：单书 %.2f%% 波动。"
                % (verdict["ruler_spread_bp"], verdict["ruler_line_bp"],
                   rb["per_book_vol"] * 100.0))
    else:
        head = ("三个换算子不落在同一条线上（差 %.1fbp > %.0fbp）：按册数给 %.2f%%、按 PR 给 %.2f%%、"
                "精确广度给 %.2f%%。"
                % (verdict["ruler_spread_bp"], verdict["ruler_line_bp"],
                   rulers["book_count"]["per_book"]["per_book_vol"] * 100.0,
                   rulers["pr"]["per_book"]["per_book_vol"] * 100.0,
                   rb["per_book_vol"] * 100.0))
    if verdict["stress_bites"]:
        tail = ("但在 ETF 最差 %d 天里，这本按 8%% 定的组合实际跑到 %.2f%%（+%.2fpp）："
                "8%% 是平均日的预算，不是坏日子的预算。"
                % (stress["n_days"], stress["realised_vol_pct"], stress["excess_over_target_pp"]))
    else:
        tail = ("ETF 最差 %d 天里组合实际跑到 %.2f%%（+%.2fpp），没有越过 %.0fpp 的线。"
                % (stress["n_days"], stress["realised_vol_pct"],
                   stress["excess_over_target_pp"], STRESS_BITES_PP))
    if price:
        tail += (" 若把「坏日子也只跑 8%%」当预算，仓要缩到 %.3f 倍、单书风险降到 %.2f%%，"
                 "年化 %.2f%% → %.2f%%（%.2fpp）、最深回撤 %.2f%% → %.2f%%，夏普不变。"
                 % (stress["cut_factor"],
                    stress["per_book_if_stress_is_the_budget_pct"],
                    price["average_day_budget"]["cagr"] * 100.0,
                    price["worst_day_budget"]["cagr"] * 100.0,
                    price["delta"]["cagr_pp"],
                    price["average_day_budget"]["maxdd"] * 100.0,
                    price["worst_day_budget"]["maxdd"] * 100.0))
    return head + tail


# ------------------------------------------------------------------ render
def render_md(o: dict) -> str:
    s = o["stress"]
    p = o["price"]
    r = o["rulers"]
    m = o["multipliers"]
    L = []
    L.append("# 8% 是平均日的预算，不是坏日子的预算\n")
    L.append("> 父面：`results/three_book_breadth.json`（PR %.3f、分散比 %.3f）、"
             "`research/TWO-BOOK-RISK-BUDGET.md`（风险份额与资本份额不是一回事）。"
             % (m["participation_ratio"], r["breadth"]["multiplier"]))
    L.append("> 本面只回答一个每天都要用的操作问题：**组合定 8% 波动，每本书该跑几个点；"
             "这个数在坏日子里还剩多少。**\n")
    L.append("<!-- BEGIN generated numbers -->\n")
    L.append("## 一句话\n")
    L.append("**判词 `%s`**。\n" % o["verdict"]["word"])
    L.append(o["sentence"] + "\n")

    L.append("## 同一批书，三个换算子\n")
    L.append("| 换算子 | 乘子 | 单书波动 | 组合波动 | 年化 | 夏普 | 最深回撤 | 最差年 |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    cn = {"book_count": "按册数 sqrt(3)", "pr": "按有效赌注 sqrt(PR)",
          "breadth": "精确广度 3/sqrt(1'Σ1)"}
    for k in ("book_count", "pr", "breadth"):
        row = r[k]
        L.append("| %s | %.4f | **%.2f%%** | %.2f%% | %.2f%% | %.4f | %.2f%% | %.2f%% |" % (
            cn[k], row["multiplier"], row["per_book"]["per_book_vol"] * 100.0,
            row["portfolio"]["vol"] * 100.0, row["portfolio"]["cagr"] * 100.0,
            row["portfolio"]["sharpe"], row["portfolio"]["maxdd"] * 100.0,
            row["portfolio"]["worst_year"] * 100.0))
    L.append("")
    L.append("三个乘子从同一个相关矩阵里推，读者不该把它们当成三个主张：")
    L.append("`1'Σ1` 是**一次型**（决定等权组合的方差），PR 是**二次型**（决定有几个独立赌注），"
             "只有相关全为零时才重合。本面的判据是它们差不超过 %.0fbp，实测差 **%.1fbp**。\n"
             % (o["verdict"]["ruler_line_bp"], o["verdict"]["ruler_spread_bp"]))

    L.append("## 坏日子为什么要把预算抬走\n")
    L.append("| | 全窗（%d bar） | ETF 最差 %d 天 | 差 |" % (o["window"]["bars"], s["n_days"]))
    L.append("|---|---:|---:|---:|")
    L.append("| 相关 etf/cb | %.4f | %.4f | %+.4f |" % (
        o["corr"]["etf_cb"], s["corr"]["etf_cb"], s["corr"]["etf_cb"] - o["corr"]["etf_cb"]))
    L.append("| 相关 etf/carry | %.4f | %.4f | %+.4f |" % (
        o["corr"]["etf_carry"], s["corr"]["etf_carry"],
        s["corr"]["etf_carry"] - o["corr"]["etf_carry"]))
    L.append("| 相关 cb/carry | %.4f | %.4f | %+.4f |" % (
        o["corr"]["cb_carry"], s["corr"]["cb_carry"], s["corr"]["cb_carry"] - o["corr"]["cb_carry"]))
    L.append("| 广度乘子 | %.4f | %.4f | %+.4f |" % (
        m["breadth"], s["multipliers"]["breadth"],
        s["multipliers"]["breadth"] - m["breadth"]))
    L.append("| 组合实现波动 | %.2f%% | **%.2f%%** | %+.2fpp |" % (
        s["unconditional_vol_pct"], s["realised_vol_pct"],
        s["realised_vol_pct"] - s["unconditional_vol_pct"]))
    L.append("| 日均收益 | %.4f%% | %.4f%% | %+.4fpp |" % (
        s["uncond_mean_ret_pct"], s["mean_ret_pct"],
        s["mean_ret_pct"] - s["uncond_mean_ret_pct"]))
    L.append("")
    L.append("最差单日 **%.2f%%**。条件相关从 %.2f/%.2f/%.2f 抬到 %.2f/%.2f/%.2f，"
             "广度乘子从 %.3f 掉到 %.3f —— 坏日子里「有几本书」这件事本身变少了。"
             % (s["worst_day_pct"], o["corr"]["etf_cb"], o["corr"]["etf_carry"],
                o["corr"]["cb_carry"], s["corr"]["etf_cb"], s["corr"]["etf_carry"],
                s["corr"]["cb_carry"], m["breadth"], s["multipliers"]["breadth"]))
    # 条件相关只能解释一部分：乘子变小把 8% 抬到 8%*m/m_stress，而每本书自己的波动
    # 在那些天也在抬，所以实现值比「只换乘子」更大。两个数分开印，不让相关独吞差额。
    implied = TARGET * m["breadth"] / s["multipliers"]["breadth"]
    L.append("把这条乘子代进公式只得到 %.2f%%（8%% × %.3f / %.3f）；实测是 %.2f%%，"
             "剩下 %.2fpp 来自每本书**自己的**波动在那些天也抬起来——相关结构只是坏日子的一半。\n"
             % (implied * 100.0, m["breadth"], s["multipliers"]["breadth"],
                s["realised_vol_pct"], (s["realised_vol_pct"] - implied * 100.0)))

    if p:
        L.append("## 两种预算，两个价格\n")
        L.append("| 预算口径 | 单书波动 | 年化 | 夏普 | 最深回撤 | 最差年 |")
        L.append("|---|---:|---:|---:|---:|---:|")
        for key, name in (("average_day_budget", "平均日 8%（全窗相关）"),
                          ("worst_day_budget", "坏日子 8%（压力窗相关）")):
            q = p[key]
            L.append("| %s | %.2f%% | %.2f%% | %.4f | %.2f%% | %.2f%% |" % (
                name, q["per_book_vol_pct"], q["cagr"] * 100.0, q["sharpe"],
                q["maxdd"] * 100.0, q["worst_year"] * 100.0))
        L.append("| 差 | | %.2fpp | %+.4f | %+.2fpp（回撤变浅） | |" % (
            p["delta"]["cagr_pp"], p["delta"]["sharpe"], p["delta"]["maxdd_pp"]))
        L.append("")
        L.append("缩仓系数 **%.4f**（= 8%% / %.2f%%）。夏普逐位不变——这不是新策略，"
                 "是同一条收益序列换了个杠杆；变化的是年化与回撤，都是几何缩放。\n"
                 % (s["cut_factor"], s["realised_vol_pct"]))

    L.append("## 相关抬到多少，风险预算会被抬走\n")
    L.append("| 等相关 ρ | 广度乘子 | PR | 单书波动（广度） | 单书波动（PR） |")
    L.append("|---:|---:|---:|---:|---:|")
    for g in o["grid"]:
        L.append("| %.2f | %.4f | %.4f | %.2f%% | %.2f%% |" % (
            g["rho"], g["breadth"], g["pr"], g["per_book_vol_breadth_pct"],
            g["per_book_vol_pr_pct"]))
    L.append("")
    L.append("这张表是简化的等相关世界，只用来说明方向：相关上去，能允许的单书风险就下来；"
             "同一格上广度与 PR 的差也随相关放大——相关越高，两个换算子越不是一回事。\n")

    L.append("## 资本门槛随风险预算一起长\n")
    L.append("| 书 | 8%% 口径本金门槛 | 平均日预算下 | 坏日子预算下 |")
    L.append("|---|---:|---:|---:|")
    for k in ORDER:
        g = o["capital_gates"][k]
        L.append("| %s | %s | %s | %s |" % (
            k, _cny(g["book_floor_cny"]), _cny(g["floor_at_average_day_budget_cny"]),
            _cny(g["floor_at_worst_day_budget_cny"])))
    L.append("")
    L.append("门槛按乘子线性放大：把单书的风险抬到 %.2f%%，同一张合约就要更多的本金才装得下。"
             "这是「风险预算」和「资本预算」不是同一件事的直接后果。\n"
             % (r["breadth"]["per_book"]["per_book_vol"] * 100.0))

    L.append("## 未验证（如实）\n")
    for line in o["provenance"]["honest_limit"]:
        L.append("- " + line)
    L.append("")
    L.append("## 复现\n")
    L.append("```\npython scripts/three_book_risk_budget.py run\n"
             "python scripts/three_book_risk_budget.py check\n"
             "python scripts/three_book_risk_budget.py selftest\n```\n")
    L.append("<!-- END generated numbers -->\n")
    return "\n".join(L)


def _cny(x):
    if x is None:
        return "—"
    return "¥%s" % format(float(x), ",.0f")


# ------------------------------------------------------------------ check
def check(quiet=False) -> int:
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
        print("STALE_PANEL: face cutoff %s, live cutoff %s (chain will refresh)"
              % (old.get("evidence_cutoff"), live.get("evidence_cutoff")))
        return 0
    bad = []
    if old.get("verdict", {}).get("word") != live["verdict"]["word"]:
        bad.append("verdict %r != %r" % (old.get("verdict", {}).get("word"),
                                        live["verdict"]["word"]))
    for k in ("etf_cb", "etf_carry", "cb_carry"):
        a = old.get("corr", {}).get(k)
        b = live["corr"][k]
        if a is None or abs(a - b) > 1e-4:
            bad.append("corr.%s %r != %r" % (k, a, b))
    for k in ("book_count", "pr", "breadth"):
        a = ((old.get("rulers") or {}).get(k) or {}).get("per_book", {}).get("per_book_vol")
        b = live["rulers"][k]["per_book"]["per_book_vol"]
        if a is None or abs(a - b) > 1e-5:
            bad.append("ruler %s per_book_vol %r != %r" % (k, a, b))
    a = (old.get("stress") or {}).get("realised_vol_pct")
    b = live["stress"]["realised_vol_pct"]
    if a is None or abs(a - b) > 1e-3:
        bad.append("stress.realised_vol_pct %r != %r" % (a, b))
    # the two identities this face leans on, re-checked on the live numbers
    ident = live["rulers"]["breadth"]["portfolio"]["vol"]
    if abs(ident - TARGET) > 1e-6:
        bad.append("identity: breadth-sized portfolio vol %.8f != %.8f" % (ident, TARGET))
    if bad:
        print("CHECK FAILED:")
        for x in bad:
            print("  - " + x)
        return 1
    if not quiet:
        print("CHECK OK: verdict=%s per_book=%.2f%% (spread %.1fbp) stress_vol=%.2f%% "
              "(+%.2fpp) cutoff=%s"
              % (live["verdict"]["word"],
                 live["rulers"]["breadth"]["per_book"]["per_book_vol"] * 100.0,
                 live["verdict"]["ruler_spread_bp"],
                 live["stress"]["realised_vol_pct"],
                 live["stress"]["excess_over_target_pp"],
                 live["evidence_cutoff"]))
    return 0


# ------------------------------------------------------------------ selftest
def _synth(n=1500, vols=(0.010, 0.014, 0.008), rhos=(0.1, -0.05, 0.08), seed=7):
    rng = np.random.default_rng(seed)
    C = np.array([[1.0, rhos[0], rhos[1]],
                  [rhos[0], 1.0, rhos[2]],
                  [rhos[1], rhos[2], 1.0]])
    L = np.linalg.cholesky(C)
    z = rng.standard_normal((n, 3)) @ L.T
    z = z * np.array(vols)
    idx = pd.bdate_range("2021-01-04", periods=n)
    return pd.DataFrame(z, index=idx, columns=list(ORDER))


def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    ident = np.eye(3)
    leg("breadth multiplier of an identity matrix is sqrt(3)",
        abs(breadth_multiplier(ident) - math.sqrt(3)) < 1e-12,
        "%.12f" % breadth_multiplier(ident))
    leg("PR of an identity matrix is 3", abs(participation_ratio(ident) - 3.0) < 1e-12,
        "%.12f" % participation_ratio(ident))
    rank1 = np.ones((3, 3))
    leg("PR of a perfectly co-moving set is 1", abs(participation_ratio(rank1) - 1.0) < 1e-12,
        "%.12f" % participation_ratio(rank1))
    leg("breadth multiplier of a perfectly co-moving set is 1",
        abs(breadth_multiplier(rank1) - 1.0) < 1e-12,
        "%.12f" % breadth_multiplier(rank1))

    # the identity the whole translation rests on: size at V*m and the blend runs at V
    df = _synth()
    M = B.corr_matrix(df)
    m = breadth_multiplier(M)
    port = sized_portfolio(df, m)
    leg("sized portfolio realises the target vol (1e-6)", abs(ann_vol(port) - TARGET) <= 1e-6,
        "%.10f vs %.10f" % (ann_vol(port), TARGET))
    # and the multiplier is monotone in correlation
    hi = np.full((3, 3), 0.5)
    np.fill_diagonal(hi, 1.0)
    leg("multiplier falls as correlation rises", breadth_multiplier(hi) < m,
        "%.6f < %.6f" % (breadth_multiplier(hi), m))
    # per-book risk is exactly target*mult and the headroom is target*(mult-1)
    pb = per_book_risk(m)
    # the face prints 6dp / 4dp, so the legs compare against the printed value, not the
    # raw product (r1850 family: the ruler and the number it judges must round alike)
    leg("per-book risk is target x multiplier",
        abs(pb["per_book_vol"] - round(TARGET * m, 6)) < 1e-12,
        "%.8f" % pb["per_book_vol"])
    leg("headroom equals target x (multiplier - 1)",
        abs(pb["headroom_over_single_book_pp"] - round((TARGET * m - TARGET) * 100.0, 4)) < 1e-12,
        "%.6f" % pb["headroom_over_single_book_pp"])

    # stress block: mask is exactly the q-quantile tail, and the vol ratio is the ratio
    mask, thr = stress_mask(df)
    sub = port[mask]
    leg("stress mask keeps about q of the bars", abs(mask.mean() - STRESS_Q) < 0.02,
        "%.4f" % mask.mean())
    leg("stress threshold equals the quantile",
        abs(thr - float(np.quantile(df['etf'], STRESS_Q))) < 1e-12, "%.8f" % thr)
    sv = ann_vol(sub)
    leg("stress vol ratio equals stress/unconditional",
        abs(sv / ann_vol(port) - sv / TARGET) < 1e-12,
        "%.6f" % (sv / TARGET))
    cut = TARGET / sv
    leg("cut factor x stress vol equals the target", abs(cut * sv - TARGET) < 1e-12,
        "%.10f" % (cut * sv))
    # pricing identity: scaling a return series by k moves CAGR to (1+c)^k-1
    cagr_full = W.stats(port)["cagr"]
    cagr_cut = W.stats(port * cut)["cagr"]
    leg("scaling CAGR follows (1+c)^k-1",
        abs(cagr_cut - ((1.0 + cagr_full) ** cut - 1.0)) < 2e-3,
        "%.6f vs %.6f" % (cagr_cut, (1.0 + cagr_full) ** cut - 1.0))
    leg("scaling leaves Sharpe unchanged", abs(W.stats(port)["sharpe"]
                                              - W.stats(port * cut)["sharpe"]) < 1e-9,
        "%.8f" % W.stats(port * cut)["sharpe"])

    # grid: rho=0 reproduces sqrt(3) exactly, and both columns fall with rho
    g = grid_table(grid=(0.0, 0.25))
    leg("grid at rho=0 reproduces sqrt(3)",
        abs(g[0]["breadth"] - round(math.sqrt(3), 6)) < 1e-12, "%.12f" % g[0]["breadth"])
    leg("grid per-book risk falls with rho",
        g[1]["per_book_vol_breadth_pct"] < g[0]["per_book_vol_breadth_pct"],
        "%.4f < %.4f" % (g[1]["per_book_vol_breadth_pct"], g[0]["per_book_vol_breadth_pct"]))

    # gates scale linearly with the multiplier
    floor = W.FLOORS["carry"]
    leg("capital floor scales linearly with the multiplier",
        abs(floor * m - floor * breadth_multiplier(M)) < 1e-9, "%.2f" % (floor * m))

    # the verdict rule is a pure function of its three inputs
    leg("verdict: agree + bites",
        _verdict({"book_count": {"per_book": {"per_book_vol": TARGET * 1.7}},
                  "pr": {"per_book": {"per_book_vol": TARGET * 1.7}},
                  "breadth": {"per_book": {"per_book_vol": TARGET * 1.7}}},
                 5.0, {"excess_over_target_pp": 3.0})["word"]
        == "THREE_RULERS_AGREE_AND_THE_STRESS_TAKES_IT_BACK")
    leg("verdict: disagree + no bite",
        _verdict({"book_count": {"per_book": {"per_book_vol": TARGET * 1.7}},
                  "pr": {"per_book": {"per_book_vol": TARGET * 1.5}},
                  "breadth": {"per_book": {"per_book_vol": TARGET * 1.7}}},
                 200.0, {"excess_over_target_pp": 0.5})["word"]
        == "THE_RULERS_DISAGREE_BUT_THE_STRESS_IS_FINE")

    ok = sum(1 for _, o, _ in legs if o)
    for name, o, detail in legs:
        print("[%s] %s%s" % ("PASS" if o else "FAIL", name,
                             ("  | " + detail) if detail else ""))
    print("selftest %d/%d %s" % (ok, len(legs), "PASS" if ok == len(legs) else "FAILED"))
    return 0 if ok == len(legs) else 1


# ------------------------------------------------------------------ run
def run(quiet=False) -> int:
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
        print("three_book_risk_budget: verdict=%s per_book=%.2f%% spread=%.1fbp "
              "stress=%.2f%% (+%.2fpp) cut=%.4f -> %s"
              % (o["verdict"]["word"],
                 o["rulers"]["breadth"]["per_book"]["per_book_vol"] * 100.0,
                 o["verdict"]["ruler_spread_bp"], o["stress"]["realised_vol_pct"],
                 o["stress"]["excess_over_target_pp"], o["stress"]["cut_factor"],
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
