#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""is the year gate failing because of one year, or because of how it counts?

WHY THIS FACE EXISTS
--------------------
r2687 put 16 cells (width x vol target) on one grid: every single one fails the
calendar gate, and all 16 fail the same check -- `Y4_top2_share` (the two best
years' share of the annual sum, line 70%).  That round left the obvious next
question open, with an explicit warning that the rule had to be frozen BEFORE
the numbers were read: "2025 is +49% (base cells) and carries the headline --
drop 2025, rerun the same grid, and see whether the share comes back inside 70%".

This face answers that question without moving a line.

WHAT IS FROZEN (declared before the run; nothing below is chosen after reading)
------------------------------------------------------------------------------
  * The gate stays `scripts/candidate_year_gate.py::year_checks/verdict` -- same
    thresholds (Y1 70% positive years, Y2 median>0, Y3 worst>=-15pp, Y4 top-2
    share<=70%, C1 capacity>=20M), imported, not copied.
  * The year rows are the PUBLISHED rows of r2687's artifact (frozen inputs at
    its evidence_cutoff).  Removing a year removes one row; every other row and
    every threshold stays byte-identical.  n falls 7 -> 6 and the 2/n floor of
    the top-2 statistic moves 28.6% -> 33.3%; that is disclosed, not corrected.
  * Leave-one-year-out is run for EVERY year, not just 2025.  If dropping some
    other year helps as much as dropping 2025, then 2025 is not special and the
    statistic is length/denominator fragile (r2580 family) -- that is a word too.
  * A second ruler is printed BESIDE the gate, never instead of it: the same
    top-2 numerator over the sum of the POSITIVE years only ("share of gains").
    It is a diagnostic.  The gate's verdict above is computed on its own caliber.

THE WORDS (fixed here; each is a count over the 16 cells, no thresholds added)
------------------------------------------------------------------------------
  YEAR_SHAPE word, in this order:
    DROPPING_2025_FLIPS_Y4            >=1 cell passes Y4 with 2025 removed
    ANOTHER_SINGLE_YEAR_FLIPS_Y4      no 2025 flip, but some other year flips >=1
    NO_SINGLE_YEAR_REMOVAL_FLIPS_Y4   no single-year removal helps any cell
  CALIBER word (gate caliber vs the share-of-gains diagnostic, on the FULL rows):
    Y4_DENOMINATOR_CARRIES_THE_FAILURE   all cells: gate share > 70%, gains share <= 70%
    CALIBER_EXPLAINS_ONLY_PART           some, not all
    CONCENTRATION_IS_REAL_ON_BOTH_RULERS none
  MONEY word (existing frozen line `GATE_CAGR_MIN_PCT`, r1684 -- not a new one):
    EX_2025_STILL_CLEARS_THE_6PCT_LINE   every cell's ex-2025 CAGR still >= 6%/yr
    EX_2025_TAKES_CALIBERS_WITH_IT       no cell does
    EX_2025_TAKES_SOME_CELLS_WITH_IT     part

READING BOUNDARY
----------------
"ex-2025 CAGR" is the compound growth of the SAME book with the 2025 leg priced
at zero (the level series is joined across the gap).  It is counterfactual
arithmetic on a realized curve, not a book that traded without 2025: no
rebalance path is re-simulated, and no result here is a production proposal.

Usage
-----
  python scripts/etf_book_year_outlier_loo.py run
  python scripts/etf_book_year_outlier_loo.py check
  python scripts/etf_book_year_outlier_loo.py selftest
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
import numpy as np

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
from config import PATHS
from scripts import candidate_year_gate as G
from etf_book_capacity_year_frontier import (CELLS, REBAL, cell_name, cap_from_books,
                                             cap_from_trades, run_vt)

OUT = os.path.join(PATHS.results_dir, "etf_book_year_outlier_loo.json")
FRONTIER = os.path.join(PATHS.results_dir, "etf_book_capacity_year_frontier.json")

ROW_TOL_PP = 1e-6      # a rerun must reproduce the published year rows to floating point
Y4 = "Y4_top2_share"
CAGR_LINE_PCT = float(G.GATE_CAGR_MIN_PCT)   # r1684 frozen line, used as a ruler only


def shares(rows: list[dict]) -> dict:
    """Gate caliber (top2 / all years) beside the diagnostic caliber (top2 / gains)."""
    vals = [float(r["net_pct"]) for r in rows]
    if not vals:
        return {"years": 0, "top2_share": None, "gains_share": None, "sum": None,
                "pos_sum": None, "top2": None}
    total = sum(vals)
    pos = sum(v for v in vals if v > 0)
    top2 = sum(sorted(vals, reverse=True)[:2])
    return {
        "years": len(vals),
        "top2": round(top2, 4),
        "sum": round(total, 4),
        "pos_sum": round(pos, 4),
        "top2_share": round(top2 / total, 4) if total > 0 else None,
        "gains_share": round(top2 / pos, 4) if pos > 0 else None,
    }


def drop_year(rows: list[dict], year) -> list[dict]:
    """Remove exactly one year row. Missing year is an error, never a silent no-op."""
    y = str(year)
    kept = [r for r in rows if str(r["year"]) != y]
    if len(kept) != len(rows) - 1:
        raise KeyError("year %s not present exactly once in %s"
                       % (y, [str(r["year"]) for r in rows]))
    return kept


def gate_of(rows: list[dict], capacity_cny: float | None) -> dict:
    y = G.year_checks(rows, capacity_cny)
    return {"metrics": y["metrics"], "checks": y["checks"], "verdict": G.verdict(y)}


def loo(rows: list[dict], capacity_cny: float | None) -> dict:
    out = {}
    for r in rows:
        kept = drop_year(rows, r["year"])
        g = gate_of(kept, capacity_cny)
        s = shares(kept)
        out[str(r["year"])] = {
            "dropped_net_pct": r["net_pct"],
            "partial": bool(r.get("partial")),
            "years": s["years"],
            "top2_share": s["top2_share"],
            "gains_share": s["gains_share"],
            "y4_pass": bool(g["checks"][Y4]),
            "verdict": g["verdict"],
            "checks": g["checks"],
        }
    return out


def cagr_of(ser: pd.Series, flat_year: int | None = None, year_net_pct: float | None = None):
    """Compound growth of the level series.

    With `flat_year`, that calendar year is priced at ZERO: the total growth is divided
    by (1 + that year's return) and the elapsed window is left alone.  Dropping the
    year's ROWS from a level curve does NOT do this -- the later levels already carry
    the year's gain, so a row-drop silently returns the full CAGR (this face's first
    selftest leg pins that trap).
    """
    s = ser.dropna()
    if len(s) < 40:
        return None
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    if yrs <= 0:
        return None
    growth = float(s.iloc[-1]) / float(s.iloc[0])
    if flat_year is not None:
        if year_net_pct is None:
            raise ValueError("flat_year needs that year's return")
        growth /= (1.0 + float(year_net_pct) / 100.0)
        if growth <= 0:
            return None
    return round(growth ** (1.0 / yrs) - 1.0, 6)


def throughput(aum, cagr):
    if aum is None or cagr is None:
        return None
    return float(aum) * float(cagr)


def year_words(cells: list[dict]) -> dict:
    n = len(cells)
    fail_full = [c["cell"] for c in cells if not c["full"]["checks"][Y4]]
    pass_ex = [c["cell"] for c in cells if c["ex_2025"]["checks"][Y4]]
    per_year = {}
    for c in cells:
        for y, row in c["loo"].items():
            if row["y4_pass"]:
                per_year.setdefault(y, []).append(c["cell"])
    others = {y: v for y, v in per_year.items() if y != "2025"}

    if pass_ex:
        year_word = "DROPPING_2025_FLIPS_Y4"
    elif others:
        year_word = "ANOTHER_SINGLE_YEAR_FLIPS_Y4"
    else:
        year_word = "NO_SINGLE_YEAR_REMOVAL_FLIPS_Y4"

    both = [c["cell"] for c in cells
            if c["full"]["shares"]["top2_share"] is not None
            and c["full"]["shares"]["top2_share"] > G.TOP2_SHARE_MAX
            and c["full"]["shares"]["gains_share"] is not None
            and c["full"]["shares"]["gains_share"] <= G.TOP2_SHARE_MAX]
    if n and len(both) == n:
        caliber_word = "Y4_DENOMINATOR_CARRIES_THE_FAILURE"
    elif both:
        caliber_word = "CALIBER_EXPLAINS_ONLY_PART"
    else:
        caliber_word = "CONCENTRATION_IS_REAL_ON_BOTH_RULERS"

    clears = [c["cell"] for c in cells
              if c["cagr_ex_2025"] is not None and c["cagr_ex_2025"] * 100.0 >= CAGR_LINE_PCT]
    if n and len(clears) == n:
        money_word = "EX_2025_STILL_CLEARS_THE_6PCT_LINE"
    elif not clears:
        money_word = "EX_2025_TAKES_CALIBERS_WITH_IT"
    else:
        money_word = "EX_2025_TAKES_SOME_CELLS_WITH_IT"

    shares_line = [c["full"]["shares"]["top2_share"] for c in cells
                   if c["full"]["shares"]["top2_share"] is not None]
    return {
        "cells_count": n,
        "full_y4_fail_cells": len(fail_full),
        "ex_2025_y4_pass_cells": len(pass_ex),
        "ex_2025_y4_pass_list": pass_ex,
        "loo_y4_pass_by_year": {y: v for y, v in sorted(per_year.items())},
        "year_shape_word": year_word,
        "caliber_word": caliber_word,
        "caliber_explained_cells": len(both),
        "money_word": money_word,
        "money_clears_cells": len(clears),
        "cagr_line_pct": CAGR_LINE_PCT,
        "worst_full_share": round(max(shares_line), 4) if shares_line else None,
        "best_full_share": round(min(shares_line), 4) if shares_line else None,
        # r2579 headroom: the line has to rise this far before ANY verdict moves
        "line_must_reach_to_change_any_cell": (round(min(shares_line), 4)
                                               if shares_line else None),
    }


def selftest() -> int:
    legs = 0
    rows = [{"year": "2020", "net_pct": 22.0, "partial": False},
            {"year": "2021", "net_pct": 10.0, "partial": False},
            {"year": "2022", "net_pct": -11.0, "partial": False},
            {"year": "2023", "net_pct": 7.0, "partial": False},
            {"year": "2024", "net_pct": 16.0, "partial": False},
            {"year": "2025", "net_pct": 44.0, "partial": False},
            {"year": "2026", "net_pct": 4.0, "partial": True}]
    s = shares(rows)
    # L1 gate caliber is top2 / all years, exactly as the frozen gate counts it
    assert s["top2_share"] == round(s["top2"] / s["sum"], 4), s
    assert s["top2"] == 66.0 and s["sum"] == 92.0, s
    legs += 1
    # L2 the diagnostic caliber has a positive-only denominator
    assert s["gains_share"] == round(66.0 / 103.0, 4), s
    assert s["gains_share"] < s["top2_share"], s   # a losing year inflates the gate share
    legs += 1
    # L3 removing the best year makes the GATE share WORSE, not better (denominator effect)
    d = shares(drop_year(rows, 2025))
    assert d["top2_share"] > s["top2_share"], (d, s)
    legs += 1
    # L4 removing the worst year makes the share better
    d2 = shares(drop_year(rows, 2022))
    assert d2["top2_share"] < s["top2_share"], (d2, s)
    legs += 1
    # L5 drop_year refuses a year that is not there
    try:
        drop_year(rows, 1999)
    except KeyError:
        legs += 1
    else:
        raise AssertionError("drop_year accepted a missing year")
    # L6 the removed row's partial flag survives into the LOO row (2026 is partial)
    g = gate_of(rows, 25e6)
    lo = loo(rows, 25e6)
    assert set(lo) == {"2020", "2021", "2022", "2023", "2024", "2025", "2026"}, lo.keys()
    assert lo["2026"]["partial"] is True and lo["2025"]["partial"] is False
    assert lo["2020"]["years"] == 6
    legs += 1
    # L7 the gate is re-read, not re-implemented: verdict agrees with G.verdict
    assert lo["2025"]["y4_pass"] == bool(gate_of(drop_year(rows, 2025), 25e6)["checks"][Y4])
    legs += 1
    # L8 cell-level words: a cell that passes Y4 only when 2025 is gone
    def cell(name, full_rows, ex_rows, cands=(), cap=25e6):
        return {"cell": name, "full": gate_of(full_rows, cap) | {"shares": shares(full_rows)},
                "ex_2025": gate_of(ex_rows, cap) | {"shares": shares(ex_rows)},
                "loo": loo(full_rows, cap), "cagr_ex_2025": cands if isinstance(cands, float) else None}
    good = [{"year": "2020", "net_pct": 12.0, "partial": False},
            {"year": "2021", "net_pct": 18.0, "partial": False},
            {"year": "2022", "net_pct": 10.0, "partial": False},
            {"year": "2023", "net_pct": 14.0, "partial": False}]
    bad = good + [{"year": "2025", "net_pct": 90.0, "partial": False}]
    c1 = {"cell": "A", "full": gate_of(bad, 25e6) | {"shares": shares(bad)},
          "ex_2025": gate_of(drop_year(bad, 2025), 25e6) | {"shares": shares(drop_year(bad, 2025))},
          "loo": loo(bad, 25e6), "cagr_ex_2025": 0.10}
    w = year_words([c1])
    assert w["year_shape_word"] == "DROPPING_2025_FLIPS_Y4", w
    legs += 1
    # L9 no removal helps -> the "no single year" word
    c2 = {"cell": "A", "full": gate_of(bad, 25e6) | {"shares": shares(bad)},
          "ex_2025": {"metrics": {}, "checks": {Y4: False}, "verdict": "REFUSE"},
          "loo": {y: {"y4_pass": False} for y in ("2020", "2025")},
          "cagr_ex_2025": 0.05}
    w2 = year_words([c2])
    assert w2["year_shape_word"] == "NO_SINGLE_YEAR_REMOVAL_FLIPS_Y4", w2
    assert w2["money_word"] == "EX_2025_TAKES_CALIBERS_WITH_IT", w2
    legs += 1
    # L10 another year flipping is its own word, and not the 2025 word
    c3 = {"cell": "A", "full": gate_of(bad, 25e6) | {"shares": shares(bad)},
          "ex_2025": {"checks": {Y4: False}},
          "loo": {"2020": {"y4_pass": True}, "2025": {"y4_pass": False}},
          "cagr_ex_2025": 0.07}
    assert year_words([c3])["year_shape_word"] == "ANOTHER_SINGLE_YEAR_FLIPS_Y4"
    legs += 1
    # L11 caliber word needs every cell on both sides to say "denominator"
    c4 = {"cell": "A", "full": {"checks": {Y4: False},
                                "shares": {"top2_share": 0.80, "gains_share": 0.60}},
          "ex_2025": {"checks": {Y4: False}}, "loo": {}, "cagr_ex_2025": 0.08}
    assert year_words([c4])["caliber_word"] == "Y4_DENOMINATOR_CARRIES_THE_FAILURE"
    c5 = dict(c4)
    c5["full"] = {"checks": {Y4: False}, "shares": {"top2_share": 0.80, "gains_share": 0.75}}
    assert year_words([c4, c5])["caliber_word"] == "CALIBER_EXPLAINS_ONLY_PART"
    assert year_words([c5])["caliber_word"] == "CONCENTRATION_IS_REAL_ON_BOTH_RULERS"
    legs += 1
    # L12 headroom is the smallest failing share (the line must reach it to move anything)
    w3 = year_words([c4, c5])
    assert w3["line_must_reach_to_change_any_cell"] == 0.80, w3
    legs += 1
    # L13 the trap: dropping a year's ROWS from a level curve keeps its gain (later levels
    # already carry it), so "ex-year CAGR" must rescale the total growth, not filter rows
    idx = pd.date_range("2020-01-03", "2026-12-09", freq="B")
    lv = pd.Series(np.cumprod(np.r_[1.0, np.full(len(idx) - 1, 1.0005)]), index=idx)
    lv.loc[lv.index.year == 2025] = lv.loc[lv.index.year == 2025] * 1.44
    rows_dropped = lv[lv.index.year != 2025]
    same = cagr_of(lv) == cagr_of(rows_dropped)
    assert same, (cagr_of(lv), cagr_of(rows_dropped))
    flat = cagr_of(lv, flat_year=2025, year_net_pct=44.0)
    assert flat < cagr_of(lv), (flat, cagr_of(lv))
    legs += 1
    # L14 a flat year leaves the window alone: growth is divided, the span is not shortened
    span = (lv.index[-1] - lv.index[0]).days / 365.25
    g_flat = (1 + flat) ** span
    g_full = (1 + cagr_of(lv)) ** span
    assert abs(g_flat - g_full / 1.44) / g_full < 1e-4, (g_flat, g_full / 1.44)
    legs += 1
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def _book(close, openp, amt, score, n, vt):
    if vt is None:
        ser, trades = W.run_book(close, openp, amt, score, REBAL, n, record_trades=True)
        return ser, cap_from_trades(trades, amt, 0.05)
    ser, _turn, books, _diag = run_vt(close, openp, amt, score, n, vt)
    return ser, cap_from_books(books, amt, 0.05)


def build() -> dict:
    pub = json.load(open(FRONTIER, encoding="utf-8"))
    cutoff = pd.Timestamp(pub["evidence_cutoff"])
    published = {c["cell"]: c for c in pub["cells"]}

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    # freeze the inputs at the published cutoff so "the same book" is literal
    close = close.loc[:cutoff]
    openp = openp.loc[:cutoff]
    amt = amt.loc[:cutoff]
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    print("universe", len(cols), "flips", n_flip, "cutoff", cutoff.date(), flush=True)

    cells, repro = [], {"cells": {}, "row_tol_pp": ROW_TOL_PP, "ok": True}
    for (n, vt) in CELLS:
        cell = cell_name(n, vt)
        ser, aum5 = _book(close[cols], openp[cols], amt[cols], score, n, vt)
        rows = [{"year": str(r["year"]), "net_pct": r["net_pct"], "cohorts": r["cohorts"],
                 "partial": r["partial"]} for r in published[cell]["years"]]
        # reproduction: the rerun's own year rows must be the published ones
        from etf_book_width_year_gate import year_rows
        mine = year_rows(ser, last_year=int(ser.index[-1].year))
        worst = max(abs(float(a["net_pct"]) - float(b["net_pct"]))
                    for a, b in zip(mine, rows)) if len(mine) == len(rows) else 1e9
        cap_drift = abs(aum5 - float(published[cell]["aum_5pct"])) / max(
            float(published[cell]["aum_5pct"]), 1e-9)
        good = worst <= ROW_TOL_PP and cap_drift <= 1e-4
        repro["cells"][cell] = {"max_row_drift_pp": round(worst, 9),
                               "capacity_rel_drift": round(cap_drift, 9),
                               "reproduced": good}
        repro["ok"] = repro["ok"] and good

        full = gate_of(rows, aum5)
        ex_rows = drop_year(rows, 2025)
        ex = gate_of(ex_rows, aum5)
        r25 = next(float(r["net_pct"]) for r in rows if str(r["year"]) == "2025")
        cagr_full = cagr_of(ser)
        cagr_ex = cagr_of(ser, flat_year=2025, year_net_pct=r25)
        row = {
            "cell": cell,
            "n_hold": n,
            "vol_target": vt,
            "aum_5pct": aum5,
            "full": {"shares": shares(rows), "checks": full["checks"],
                     "verdict": full["verdict"], "cagr": cagr_full,
                     "throughput_cny": throughput(aum5, cagr_full)},
            "ex_2025": {"years": len(ex_rows), "shares": shares(ex_rows),
                        "checks": ex["checks"], "verdict": ex["verdict"],
                        "cagr": cagr_ex, "throughput_cny": throughput(aum5, cagr_ex)},
            "cagr_ex_2025": cagr_ex,
            "loo": loo(rows, aum5),
            "years": rows,
        }
        cells.append(row)
        print(json.dumps({"cell": cell,
                          "full_share": row["full"]["shares"]["top2_share"],
                          "gains_share": row["full"]["shares"]["gains_share"],
                          "ex2025_share": row["ex_2025"]["shares"]["top2_share"],
                          "cagr": cagr_full, "cagr_ex2025": cagr_ex,
                          "y4_full": full["checks"][Y4], "y4_ex": ex["checks"][Y4]},
                         ensure_ascii=False), flush=True)

    out = {
        "artifact": "etf_book_year_outlier_loo",
        "question": ("r2687: all 16 cells fail Y4_top2_share; is one year (2025) carrying "
                     "that failure?  remove each year in turn from the frozen gate's own "
                     "rows and re-read it, then price the remaining book"),
        "evidence_cutoff": str(cutoff.date()),
        "inputs": {"frontier": "results/etf_book_capacity_year_frontier.json",
                   "frontier_cutoff": pub["evidence_cutoff"],
                   "year_rows": "published rows of the frontier artifact (frozen)"},
        "rule": {
            "gate": "scripts/candidate_year_gate.py year_checks/verdict (imported)",
            "y4_line": G.TOP2_SHARE_MAX,
            "y3_line_pp": G.WORST_YEAR_FLOOR_PP,
            "c1_floor_cny": G.CAPACITY_FLOOR_CNY,
            "gate_caliber": "top2 share of the annual SUM (negative years included)",
            "diagnostic_caliber": "top2 share of the POSITIVE-year sum (printed, no verdict)",
            "n_change": "7 years -> 6; the 2/n floor of the statistic moves 28.6% -> 33.3%",
            "cagr_line_pct": CAGR_LINE_PCT,
        },
        "cells": cells,
        "repro": repro,
        "flips_repaired": n_flip,
    }
    if not repro["ok"]:
        out["verdict"] = "INPUT_DRIFT"
        out["why"] = ("the rerun's year rows and capacity do not reproduce the published "
                      "artifact; the ex-2025 numbers would belong to a different book")
    else:
        w = year_words(cells)
        out.update(w)
        out["verdict"] = {
            "DROPPING_2025_FLIPS_Y4": "Y4_IS_A_2025_OUTLIER_EFFECT",
            "ANOTHER_SINGLE_YEAR_FLIPS_Y4": "THE_LINE_REACTS_TO_A_LOSS_YEAR_NOT_TO_THE_BEST_YEAR",
        }.get(w["year_shape_word"], "Y4_FAILURE_SURVIVES_EVERY_SINGLE_YEAR_REMOVAL")
    out["method_note"] = (
        "ex-2025 CAGR prices the 2025 leg at zero on the realized level curve (the curve is "
        "joined across the gap); it is counterfactual arithmetic, not a re-simulated book. "
        "Year rows come from the published r2687 artifact, so the gate side is pure arithmetic "
        "on the same inputs the earlier verdict was issued on. The gains-share column exists to "
        "show how much of the Y4 failure is the denominator; it never issues a verdict.")
    return out


def run() -> int:
    out = build()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", OUT, "| verdict", out.get("verdict"))
    for k in ("year_shape_word", "caliber_word", "money_word"):
        if k in out:
            print(k, out[k])
    return 0 if out.get("verdict") != "INPUT_DRIFT" else 3


def check() -> int:
    """Re-read the artifact against the frozen gate and its own arithmetic. No book rerun."""
    if not os.path.exists(OUT):
        print("CHECK FAILED: artifact missing", OUT)
        return 1
    d = json.load(open(OUT, encoding="utf-8"))
    errs = []
    for c in d.get("cells", []):
        rows = c["years"]
        g = gate_of(rows, c["aum_5pct"])
        if g["verdict"] != c["full"]["verdict"]:
            errs.append("%s: printed %s, gate re-reads %s"
                        % (c["cell"], c["full"]["verdict"], g["verdict"]))
        if shares(rows) != c["full"]["shares"]:
            errs.append("%s: full shares do not recompute" % c["cell"])
        ex = gate_of(drop_year(rows, 2025), c["aum_5pct"])
        if ex["checks"][Y4] != c["ex_2025"]["checks"][Y4]:
            errs.append("%s: ex-2025 Y4 does not recompute" % c["cell"])
        lo = loo(rows, c["aum_5pct"])
        for y, row in c["loo"].items():
            if lo[y]["y4_pass"] != row["y4_pass"] or lo[y]["top2_share"] != row["top2_share"]:
                errs.append("%s: loo[%s] does not recompute" % (c["cell"], y))
        if len(lo) != len(rows):
            errs.append("%s: loo has %d years, rows have %d" % (c["cell"], len(lo), len(rows)))
    if not d.get("repro", {}).get("ok"):
        errs.append("rerun does not reproduce the published artifact")
    if "verdict" not in d:
        errs.append("verdict missing")
    if d.get("evidence_cutoff") is None:
        errs.append("evidence_cutoff missing")
    if errs:
        for e in errs:
            print("CHECK FAILED:", e)
        return 1
    w = year_words(d["cells"])
    for k in ("year_shape_word", "caliber_word", "money_word", "cells_count",
              "full_y4_fail_cells", "ex_2025_y4_pass_cells"):
        if w[k] != d.get(k):
            errs.append("%s printed %r, re-reads %r" % (k, d.get(k), w[k]))
    if errs:
        for e in errs:
            print("CHECK FAILED:", e)
        return 1
    print("CHECK OK cells=%d full_y4_fail=%d ex2025_pass=%d words=%s/%s/%s"
          % (len(d["cells"]), w["full_y4_fail_cells"], w["ex_2025_y4_pass_cells"],
             w["year_shape_word"], w["caliber_word"], w["money_word"]))
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "check":
        sys.exit(check())
    sys.exit(run())
