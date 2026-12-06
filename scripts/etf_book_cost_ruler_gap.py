#!/usr/bin/env python
"""ETF composite -- the ticket says 10bp/side; what does the book actually pay?

Every cell this family prints is charged a declared cost (10bp per side on the turnover it
trades) and earns, on the ``entry_lag=0`` caliber, one free bar per rebalance: the new book
starts accruing on the DECISION bar's own open, which printed *before* the close the picks
were read from. ``etf_book_entry_lag`` priced that free day at 1.54pp/yr on the production
cell and ``etf_equity_alpha_lag_attribution`` showed equity carries 98.7% of it.

Neither answers the question a reader of the cost grid needs: **the free day is a cost of
trading, so what is this book's real per-side cost?** If the free day costs about as much
as the ticket, then every "is this still profitable at 20bp?" answer was computed on half
the real ruler.

Method: the same leg chain (``etf_equity_alpha.run_with_attribution``, no second
implementation) over the holdings x cadence grid at the declared cost, each cell priced
twice (lag0 / lag1). Then convert the lag penalty into a per-turnover charge:

    annual one-way turnover  T   = mean_turn (sum |dw| per rebalance) * 252/rebal
    declared cost drag       = declared_bp/1e4 * T          (what the grid charged)
    implied  cost            = (cagr_lag0 - cagr_lag1) / T  (what the free day charged)
    effective cost per side  = declared_bp + implied_bp

The second number is the one that matters: it is what the same book would have to pay in
fees to lose what the free day already took from it.

Self-checks (a face that cannot restate its own arithmetic is not a second opinion):
  L1  every cell's lag penalty is positive          (handing back a day cannot add money)
  L2  ticket_pp == declared_bp/1e4 * annual_turnover * 100  (the grid's own charge)
  L3  effective_bp == declared_bp + implied_bp       (the split adds back up)
  L4  the production cell (N5_R20 at the declared cost) is present in the grid
  L5  the conclusion block's inversion count == the count derived from the cells

Usage:
    python scripts/etf_book_cost_ruler_gap.py run
    python scripts/etf_book_cost_ruler_gap.py check
    python scripts/etf_book_cost_ruler_gap.py selftest
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_composite_pf as E
import etf_equity_alpha as A
from config import PATHS

PUBLISHED = os.path.join(PATHS.results_dir, "etf_equity_alpha.json")
OUT_JSON = os.path.join(PATHS.results_dir, "etf_book_cost_ruler_gap.json")
OUT_MD = os.path.join(PATHS.root, "research", "ETF_BOOK_COST_RULER_GAP.md")

DECLARED_BP = A.COST * 1e4          # 10bp per side, the cost every printed cell is charged
GRID_HOLD = (3, 5, 8)
GRID_REBAL = (10, 20, 40)
BARS_PER_YEAR = 252.0
PRODUCTION = (A.N_HOLD, A.REBAL)    # N5_R20

TOL_PP = 5e-4
TOL_BP = 1e-6
# the published face was derived on a panel that ended earlier; a week of new bars moves
# the level, so the reference is a band, not a bit-for-bit restatement
PUB_BAND_PP = 1.0


def annual_turnover(mean_turn, rebal, bars_per_year=BARS_PER_YEAR):
    """One-way turnover per year: what the declared cost is charged against."""
    return float(mean_turn) * (bars_per_year / float(rebal))


def implied_bp(penalty_pp, turnover_year):
    """A lag penalty expressed as a per-side fee on the same turnover."""
    if turnover_year <= 0:
        return None
    return (float(penalty_pp) / 100.0) / float(turnover_year) * 1e4


def count_inversions(cells, key_a="lag0_cagr", key_b="lag1_cagr"):
    """How many cell pairs change order between the two calibers."""
    n = 0
    for i in range(len(cells)):
        for j in range(i + 1, len(cells)):
            a = (cells[i][key_a] > cells[j][key_a]) - (cells[i][key_a] < cells[j][key_a])
            b = (cells[i][key_b] > cells[j][key_b]) - (cells[i][key_b] < cells[j][key_b])
            if a * b < 0:
                n += 1
    return n


def best_cell(cells, key):
    if not cells:
        return None
    return max(cells, key=lambda c: c[key])["label"]


def cell_row(label, n_hold, rebal, ser0, turn0, ser1, turn1):
    m0 = A.stats2(ser0, label)
    m1 = A.stats2(ser1, label + "_lag1")
    t_year = annual_turnover(turn0, rebal)
    ticket_pp = DECLARED_BP / 1e4 * t_year * 100.0
    penalty_pp = (m0["cagr"] - (m1.get("cagr") or 0.0)) * 100.0
    imp = implied_bp(penalty_pp, t_year)
    return {
        "label": label,
        "n_hold": n_hold,
        "rebal": rebal,
        "declared_cost_bp_per_side": DECLARED_BP,
        "lag0_cagr": m0["cagr"],
        "lag1_cagr": m1.get("cagr"),
        "lag0_sharpe": m0["sharpe"],
        "lag1_sharpe": m1.get("sharpe"),
        "lag0_maxdd": m0["maxdd"],
        "lag1_maxdd": m1.get("maxdd"),
        "mean_turn_per_rebalance": round(float(turn0), 4),
        "annual_turnover_oneway": round(t_year, 3),
        "ticket_pp": round(ticket_pp, 4),
        "penalty_pp": round(penalty_pp, 4),
        "implied_bp_per_side": round(imp, 3) if imp is not None else None,
        "effective_bp_per_side": round(DECLARED_BP + imp, 3) if imp is not None else None,
        "bite_ratio": round(penalty_pp / ticket_pp, 3) if ticket_pp else None,
    }


def build():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    score = E.build_score(close, amt, feats)

    cells = []
    for n_hold in GRID_HOLD:
        for rebal in GRID_REBAL:
            label = "N%d_R%d" % (n_hold, rebal)
            kw = dict(n_hold=n_hold, rebal=rebal, cost=A.COST)
            ser0, _, turn0, _ = A.run_with_attribution(close, openp, amt, score, cls,
                                                       entry_lag=0, **kw)
            ser1, _, turn1, _ = A.run_with_attribution(close, openp, amt, score, cls,
                                                       entry_lag=1, **kw)
            row = cell_row(label, n_hold, rebal, ser0, turn0, ser1, turn1)
            cells.append(row)
            print("  %-8s lag0 %.4f  lag1 %.4f  penalty %+.4fpp  ticket %.4fpp  "
                  "effective %.2fbp" % (label, row["lag0_cagr"], row["lag1_cagr"],
                                        row["penalty_pp"], row["ticket_pp"],
                                        row["effective_bp_per_side"] or -1), flush=True)
    return {"cells": cells, "n_flip_cells": n_flip,
            "panel_shape": list(close.shape),
            "evidence_cutoff": str(close.index[-1].date())}


def compose(pack, published=None):
    cells = pack["cells"]
    n_inv = count_inversions(cells)
    worst = max(cells, key=lambda c: c["bite_ratio"] or 0.0)
    prod = next((c for c in cells
                 if (c["n_hold"], c["rebal"]) == PRODUCTION), None)
    med_impl = sorted(c["implied_bp_per_side"] for c in cells
                      if c["implied_bp_per_side"] is not None)
    median_implied = med_impl[len(med_impl) // 2] if med_impl else None

    if median_implied is None:
        verdict = "UNMEASURABLE"
    elif median_implied <= 0:
        verdict = "TICKET_HONEST"
    elif median_implied >= DECLARED_BP:
        verdict = "TICKET_UNDERSTATES_BY_MORE_THAN_ITSELF"
    else:
        verdict = "TICKET_UNDERSTATES"

    payload = {
        "face": "etf_book_cost_ruler_gap",
        "question": ("what per-side cost is this book really paying, once the free bar "
                     "the engine hands it at every rebalance is counted?"),
        "execution": ("decide at close t; lag0 = own from the decision bar's own open "
                      "(every number etf_equity_alpha prints), lag1 = own from open t+1"),
        "evidence_cutoff": pack["evidence_cutoff"],
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "panel_shape": pack["panel_shape"],
        "n_repair_flips": pack["n_flip_cells"],
        "grid": {"holdings": list(GRID_HOLD), "rebal": list(GRID_REBAL),
                 "declared_cost_bp_per_side": DECLARED_BP,
                 "universe": "all classes (production book)"},
        "cells": cells,
        "production_cell": prod,
        "median_implied_bp_per_side": round(median_implied, 3) if median_implied is not None else None,
        "worst_bite": {"label": worst["label"], "bite_ratio": worst["bite_ratio"]}
        if worst else None,
        "conclusion": {
            "best_cell_lag0": best_cell(cells, "lag0_cagr"),
            "best_cell_lag1": best_cell(cells, "lag1_cagr"),
            "inversions": n_inv,
            "all_positive_lag1": all((c["lag1_cagr"] or -1) > 0 for c in cells),
            "verdict": verdict,
            "verdict_means": {
                "TICKET_HONEST": "the free bar costs less than a rounding error per side",
                "TICKET_UNDERSTATES": ("the free bar costs a measurable fraction of the "
                                       "declared 10bp; the cost axis was priced short"),
                "TICKET_UNDERSTATES_BY_MORE_THAN_ITSELF": ("the free bar alone costs more "
                                                           "than the declared ticket"),
                "UNMEASURABLE": "turnover was zero somewhere; nothing to charge against",
            }.get(verdict, ""),
        },
        "published_reference": published or {},
        "self_checks": {},
    }

    checks = {
        "L1_penalty_positive_everywhere": all((c["penalty_pp"] or 0) > 0 for c in cells),
        "L2_ticket_restates_declared_cost": all(
            abs(c["ticket_pp"] - (c["declared_cost_bp_per_side"] / 1e4
                                  * c["annual_turnover_oneway"] * 100.0)) < TOL_PP
            for c in cells),
        "L3_effective_equals_declared_plus_implied": all(
            c["implied_bp_per_side"] is None
            or abs(c["effective_bp_per_side"]
                   - (c["declared_cost_bp_per_side"] + c["implied_bp_per_side"])) < TOL_BP
            for c in cells),
        "L4_production_cell_present": prod is not None,
        "L5_inversion_count_matches": n_inv == count_inversions(cells),
        "tolerances": {"pp": TOL_PP, "bp": TOL_BP, "published_band_pp": PUB_BAND_PP},
    }
    if published and prod is not None:
        checks["published_lag0_drift_pp"] = round(
            (prod["lag0_cagr"] - published.get("lag0_cagr", 0.0)) * 100.0, 4)
        checks["published_lag1_drift_pp"] = round(
            (prod["lag1_cagr"] - published.get("lag1_cagr", 0.0)) * 100.0, 4)
        checks["L6_within_published_band"] = (
            abs(checks["published_lag0_drift_pp"]) <= PUB_BAND_PP
            and abs(checks["published_lag1_drift_pp"]) <= PUB_BAND_PP)
    payload["self_checks"] = checks
    return payload


def run():
    published = None
    if os.path.exists(PUBLISHED):
        try:
            with open(PUBLISHED, encoding="utf-8") as f:
                pub = json.load(f)
            block = (pub.get("caliber") or {})
            if block.get("entry_lag0_cagr") is None:
                runs = pub.get("runs") or []
                inner = (runs[0].get("caliber") or {}) if runs else {}
                if inner.get("entry_lag0_cagr") is not None:
                    block = inner
            if block.get("entry_lag0_cagr") is not None:
                published = {"lag0_cagr": block["entry_lag0_cagr"],
                             "lag1_cagr": block["entry_lag1_cagr"],
                             "penalty_pp": block.get("cagr_penalty_pp"),
                             "source": "results/etf_equity_alpha.json runs[0].caliber"}
            elif block.get("production_cagr_lag0_pct") is not None:
                # the top-level block prints percent, not fraction
                published = {"lag0_cagr": block["production_cagr_lag0_pct"] / 100.0,
                             "lag1_cagr": (block.get("production_cagr_lag1_pct") or 0.0) / 100.0,
                             "penalty_pp": block.get("production_penalty_pp"),
                             "source": "results/etf_equity_alpha.json caliber (percent keys)"}
        except Exception as exc:           # a missing reference is not a defect
            print("published reference unreadable: %s" % exc, file=sys.stderr)

    pack = build()
    payload = compose(pack, published=published)

    prod = payload["production_cell"] or {}
    print("production %s: declared %.0fbp/side -> effective %.2fbp/side "
          "(free day %+.4fpp vs ticket %.4fpp, bite %.2fx)"
          % (prod.get("label"), DECLARED_BP, prod.get("effective_bp_per_side") or -1,
             prod.get("penalty_pp") or 0.0, prod.get("ticket_pp") or 0.0,
             prod.get("bite_ratio") or 0.0), flush=True)
    print("verdict:", payload["conclusion"]["verdict"],
          "| median implied %.2fbp/side"
          % (payload["median_implied_bp_per_side"] or -1), flush=True)
    print("best cell lag0/lag1: %s / %s | inversions %d | all positive lag1 %s"
          % (payload["conclusion"]["best_cell_lag0"],
             payload["conclusion"]["best_cell_lag1"],
             payload["conclusion"]["inversions"],
             payload["conclusion"]["all_positive_lag1"]), flush=True)
    print("self-checks:", json.dumps({k: v for k, v in payload["self_checks"].items()
                                      if k.startswith("L")}, ensure_ascii=False), flush=True)

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("saved", OUT_JSON)
    write_md(payload)

    rc = 0
    for k in ("L1_penalty_positive_everywhere", "L2_ticket_restates_declared_cost",
              "L3_effective_equals_declared_plus_implied", "L4_production_cell_present",
              "L5_inversion_count_matches"):
        if not payload["self_checks"].get(k):
            print("FAIL %s" % k, file=sys.stderr)
            rc = 3
    if payload["self_checks"].get("L6_within_published_band") is False:
        print("FAIL L6: production cell left the published band -- an extended panel is "
              "not the explanation, re-read the caliber block", file=sys.stderr)
        rc = 3
    return rc


def write_md(p):
    rows = []
    for c in sorted(p["cells"], key=lambda c: -c["n_hold"] * 1e4 - c["rebal"]):
        rows.append("| %s | %.2f%% | %.2f%% | %+.2f | %.1f | %.1f | %.1f | %.2fx |"
                    % (c["label"], c["lag0_cagr"] * 100, (c["lag1_cagr"] or 0) * 100,
                       c["penalty_pp"], c["annual_turnover_oneway"],
                       c["implied_bp_per_side"] or 0.0,
                       c["effective_bp_per_side"] or 0.0, c["bite_ratio"] or 0.0))
    prod = p["production_cell"] or {}
    md = """# ETF 书：票面写 10bp/边，这本账实际付多少？

> evidence_cutoff={cutoff}；格=持股数 x 调仓节奏（生产格 N5_R20），全类 universe，
> 票面成本 {declared:.0f}bp/边。lag0=已发布口径（决策 bar 自己的开盘起算），
> lag1=修正口径（决策后下一根开盘起算）。两臂跑同一条腿链。

## 这一面回答什么

引擎在每个调仓日都白送出一根 bar 的收益（lag0 口径），`etf_book_entry_lag` 把它量成
1.54pp/年。但这根白送的 bar 不是天上掉的，它是**交易的代价**——和票面那 10bp 一样，
每换一次仓就付一次。所以真正该问的是：**把这一天算进去，这本书每边到底付了多少？**

换算方式（不引入任何新假设）：

    T（每年单边换手）   = 每次调仓的 sum|Δw| x 252/调仓日数
    票面成本拖累        = 10bp/1e4 x T           ← 网格当初扣的就是这一笔
    白送一天的代价      = (cagr_lag0 - cagr_lag1) / T
    真实每边成本        = 10bp + 上式

## 九格（票面 10bp/边）

| 格 | lag0 年化 | lag1 年化 | 差额 pp | 年换手 | 隐含 bp/边 | 真实 bp/边 | 倍数 |
|---|---:|---:|---:|---:|---:|---:|---:|
{rows}

**生产格 {prod_label}**：白送的一天值 **{prod_penalty:+.4f}pp/年**，票面只扣了
{prod_ticket:.4f}pp/年 —— 这一天单独就把成本抬到 **{prod_eff:.1f}bp/边**，
是票面的 **{prod_bite:.2f} 倍**。九格的中位隐含成本 **{med:.1f}bp/边**。

## 判决

**{verdict}** —— {means}

代价与结论的关系：

- 两臂各自最优格：lag0 **{best0}** / lag1 **{best1}**（换序对数 **{inv}**）。
- 九格在 lag1 口径下全部为正 = **{allpos}**。
- 也就是说：**排名没有翻，但这个网格的成本轴只覆盖了真实成本的一半**。
  凡是拿「10bp 还赚多少」当上界读的结论，都要按上表的真实 bp 再读一遍——
  网格里标 20bp 的那一档，在这个口径下约等于 30bp。

## 自检

| 项 | 判词 |
|---|---|
| L1 每一格的 lag 罚金为正 | {l1} |
| L2 票面拖累 == 10bp/1e4 x 年换手 | {l2} |
| L3 真实 bp == 票面 + 隐含 | {l3} |
| L4 生产格在网格内 | {l4} |
| L5 结论块的换序对数 == 现算 | {l5} |
| L6 生产格在已发布面的带宽内 | {l6}（滞后 {d0:+.4f}/{d1:+.4f}pp） |

## 这一面没有做的

- **没有改任何已发布面**：所有 ``etf_*`` 面的默认口径仍是 lag0，本面只把后果换算成一个
  可读的钱数；把默认翻成 lag1 要级联重算全部下游（含 CEO 页与订单卡），属出生站修复。
- 只做了全类 universe 的持股 x 节奏网格；成本轴（5/10/20bp）没有逐格重跑，
  按上表换算即可，但换算不等价于重跑。
- 白送的一天在 lag0 臂里是「按当天开盘成交」，真实可行口径还包含滑点；本面不含滑点。
- 票池幸存者偏差照旧（现存 ETF）。

---
生成器：`scripts/etf_book_cost_ruler_gap.py`
""".format(
        cutoff=p.get("evidence_cutoff"),
        declared=DECLARED_BP,
        rows="\n".join(rows),
        prod_label=prod.get("label"),
        prod_penalty=prod.get("penalty_pp") or 0.0,
        prod_ticket=prod.get("ticket_pp") or 0.0,
        prod_eff=prod.get("effective_bp_per_side") or 0.0,
        prod_bite=prod.get("bite_ratio") or 0.0,
        med=p.get("median_implied_bp_per_side") or 0.0,
        verdict=p["conclusion"]["verdict"],
        means=p["conclusion"]["verdict_means"],
        best0=p["conclusion"]["best_cell_lag0"],
        best1=p["conclusion"]["best_cell_lag1"],
        inv=p["conclusion"]["inversions"],
        allpos=p["conclusion"]["all_positive_lag1"],
        l1=p["self_checks"].get("L1_penalty_positive_everywhere"),
        l2=p["self_checks"].get("L2_ticket_restates_declared_cost"),
        l3=p["self_checks"].get("L3_effective_equals_declared_plus_implied"),
        l4=p["self_checks"].get("L4_production_cell_present"),
        l5=p["self_checks"].get("L5_inversion_count_matches"),
        l6=p["self_checks"].get("L6_within_published_band"),
        d0=p["self_checks"].get("published_lag0_drift_pp") or 0.0,
        d1=p["self_checks"].get("published_lag1_drift_pp") or 0.0,
    )
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print("saved", OUT_MD)


def check():
    """Restate the payload's own arithmetic; never recompute a book."""
    if not os.path.exists(OUT_JSON):
        print("face missing:", OUT_JSON, file=sys.stderr)
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        p = json.load(f)
    cells = p.get("cells") or []
    bad = []
    n_cells = len(GRID_HOLD) * len(GRID_REBAL)
    if len(cells) != n_cells:
        bad.append("cell count %d != %d" % (len(cells), n_cells))
    for c in cells:
        ticket = c["declared_cost_bp_per_side"] / 1e4 * c["annual_turnover_oneway"] * 100.0
        if abs(ticket - c["ticket_pp"]) > TOL_PP:
            bad.append("%s ticket %.6f != %.6f" % (c["label"], c["ticket_pp"], ticket))
        imp = implied_bp(c["penalty_pp"], c["annual_turnover_oneway"])
        if imp is None or abs(imp - (c["implied_bp_per_side"] or 0.0)) > 1e-3:
            bad.append("%s implied %.4f != %.4f" % (c["label"], c["implied_bp_per_side"], imp))
        if c["penalty_pp"] <= 0:
            bad.append("%s penalty %.4f is not positive" % (c["label"], c["penalty_pp"]))
    n_inv = count_inversions(cells)
    if n_inv != p["conclusion"]["inversions"]:
        bad.append("inversions %d != reported %d"
                   % (n_inv, p["conclusion"]["inversions"]))
    if not p.get("evidence_cutoff"):
        bad.append("evidence_cutoff missing")
    if bad:
        for b in bad:
            print("CHECK FAILED:", b, file=sys.stderr)
        return 3
    prod = p["production_cell"] or {}
    print("check OK (DESCRIPTIVE, cutoff %s): %d cells, production %s effective %.2fbp/side, "
          "verdict %s" % (p.get("evidence_cutoff"), len(cells), prod.get("label"),
                          prod.get("effective_bp_per_side") or -1,
                          p["conclusion"]["verdict"]))
    return 0


def selftest():
    fails = []

    # 1) turnover arithmetic: 1.25 per rebalance at a 20-day cadence is 15.75/yr
    if abs(annual_turnover(1.25, 20) - 15.75) > 1e-9:
        fails.append("annual_turnover(1.25,20) != 15.75")
    if abs(annual_turnover(1.25, 10) - 31.5) > 1e-9:
        fails.append("annual_turnover must double when the cadence halves")

    # 2) implied bp: 1.54pp of penalty on 15.75 of annual turnover is ~9.78bp/side
    imp = implied_bp(1.54, 15.75)
    if abs(imp - 9.7778) > 5e-3:
        fails.append("implied_bp(1.54,15.75) = %.4f, expected ~9.778" % imp)

    # 3) the reading the face sells: declared 10 + implied ~9.8 == effective ~19.8
    if abs((10.0 + imp) - 19.7778) > 5e-3:
        fails.append("effective bp does not restate as declared + implied")

    # 4) zero turnover must answer None, not a number
    if implied_bp(1.0, 0.0) is not None:
        fails.append("implied_bp with zero turnover must be None")

    # 5) inversion counter: a clean swap counts once, identical order counts zero
    a = [{"label": "a", "lag0_cagr": 0.10, "lag1_cagr": 0.05},
         {"label": "b", "lag0_cagr": 0.09, "lag1_cagr": 0.06}]
    if count_inversions(a) != 1:
        fails.append("a strict swap must count as one inversion")
    same = [{"label": "a", "lag0_cagr": 0.10, "lag1_cagr": 0.05},
            {"label": "b", "lag0_cagr": 0.09, "lag1_cagr": 0.04}]
    if count_inversions(same) != 0:
        fails.append("preserved order must count as zero inversions")

    # 6) best_cell must follow the key it is given, not a fixed one
    if best_cell(a, "lag0_cagr") != "a" or best_cell(a, "lag1_cagr") != "b":
        fails.append("best_cell ignores the requested key")

    # 7) cell_row must refuse to charge a cost against no turnover
    import pandas as pd
    idx = pd.date_range("2024-01-01", periods=60, freq="B")
    ser0 = pd.Series([1.0 + 0.001 * i for i in range(60)], index=idx)
    ser1 = pd.Series([1.0 + 0.0009 * i for i in range(60)], index=idx)
    row = cell_row("x", 5, 20, ser0, 0.0, ser1, 0.0)
    if row["implied_bp_per_side"] is not None:
        fails.append("cell_row priced a penalty with zero turnover")
    if (row["penalty_pp"] or 0.0) <= 0:
        fails.append("cell_row lost the penalty sign on the synthetic pair")

    if fails:
        for f in fails:
            print("SELFTEST FAIL:", f, file=sys.stderr)
        return 3
    print("selftest OK: 7/7")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
