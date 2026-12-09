"""The (capacity, worst year) frontier: can de-levering buy both words at once?

WHY THIS FACE EXISTS
--------------------
r2686 measured that on the width axis the two words point opposite ways: the one
width that reaches the 20,000,000 one-day capacity floor (N35_R20, 20,808,745) is
also the one the calendar gate refuses hardest (worst year -15.46pp vs the -15.0
line, top-2 share 79.5% vs the 70% line). That round left one resolution untested
and only asserted it: de-levering by a volatility target shrinks every traded
weight, so it should move capacity and worst year in opposite directions -- but
nobody had put both numbers on the same grid.

WHAT THIS FACE MEASURES
-----------------------
The same engine, the same universe and the same gate, swept over
(width N) x (vol target), reporting for every cell:

  * aum_5pct / aum_1pct  -- capital at which the p90 rebalance stays under 5%/1% ADV,
                            measured on the SCALED book (the trades the book actually sends)
  * cagr / sharpe / maxdd -- from the engine's own equity curve
  * year rows -> the frozen gate's four year checks and its verdict
  * throughput_cny       -- aum_5pct * cagr: the annual profit the book can carry

No threshold is added. Capacity is `scripts/etf_capacity_frontier.capacity()` (the
same function the wide frontier used), the year gate is
`scripts/candidate_year_gate.year_checks/verdict` (the frozen one), and the year
rows are `scripts/etf_book_width_year_gate.year_rows` (the r2686 shape). Those are
imported, not copied: a second ruler would make every comparison here unreadable.

REPRODUCTION GATE
-----------------
The two base cells (N20_R20, N35_R20) must reproduce the capacity and cagr the wide
frontier already published, within CAP_TOL / CAGR_TOL. If they do not, the panel or
the engine moved and every de-levered cell below them would be a different book:
the run refuses to publish (verdict INPUT_DRIFT).

CALIBER CONTROL
---------------
The base cells are measured on `etf_walkforward_capacity.run_book` (the frontier's
own path). The de-levered cells are measured on `etf_robust_pf.open_to_open_equity`
with `vol_target`, whose weight hook is used only to read back the book it holds.
One base cell is run down BOTH paths and the two must agree (equity and capacity),
so a difference between cells is the overlay, not the harness.

Usage
-----
  python scripts/etf_book_capacity_year_frontier.py run
  python scripts/etf_book_capacity_year_frontier.py check
  python scripts/etf_book_capacity_year_frontier.py selftest
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_robust_pf as R
import etf_walkforward_capacity as W
from config import PATHS
from scripts import candidate_year_gate as G
from etf_capacity_frontier import capacity as capacity_ruler
from etf_book_width_year_gate import year_rows

OUT = os.path.join(PATHS.results_dir, "etf_book_capacity_year_frontier.json")
WIDE = os.path.join(PATHS.results_dir, "etf_capacity_frontier_wide.json")

REBAL = 20
CELLS = [(n, vt) for n in (20, 30, 35, 40) for vt in (None, 0.12, 0.10, 0.08)]
BASE_CELLS = ("N20_R20", "N35_R20")
CAP_TOL = 0.02      # relative capacity drift allowed on the two base cells
CAGR_TOL = 0.005    # relative cagr drift allowed on the two base cells (r2686 used 0.5%)
CONTROL_CELL = (20, None)
CONTROL_TOL = 1e-9  # two measuring paths on the same book must agree to floating point


def cell_name(n: int, vt: float | None) -> str:
    return "N%d_R%d%s" % (n, REBAL, "" if vt is None else "_VT%02d" % round(vt * 100))


def cap_from_trades(trades: list[dict], amt: pd.DataFrame, pct: float) -> float:
    """The frontier's own ruler, applied to a recorded trade list."""
    recs = []
    for t in trades:
        d = t["date"]
        if d not in amt.index:
            continue
        a = amt.loc[d]
        worst = 0.0
        for sym, dw in t["delta"].items():
            v = a.get(sym, np.nan)
            if np.isfinite(v) and v > 0:
                worst = max(worst, dw / v)
        if worst > 0:
            recs.append({"max_dw_over_adv": worst})
    if not recs:
        return None
    return capacity_ruler(pd.DataFrame(recs), pct)


def cap_from_books(books: list[tuple], amt: pd.DataFrame, pct: float) -> float:
    """Same ruler, applied to a held-book path (for arms that trade a scaled book).

    A book that holds cash trades smaller weights, so its capital-at-5%-ADV is larger;
    that is arithmetic, and printing it beside cagr is what the face is for.
    """
    recs, prev = [], {}
    for d, w in books:
        if d in amt.index:
            a = amt.loc[d]
            worst = 0.0
            for sym in set(w) | set(prev):
                dw = abs(w.get(sym, 0.0) - prev.get(sym, 0.0))
                v = a.get(sym, np.nan)
                if dw > 0 and np.isfinite(v) and v > 0:
                    worst = max(worst, dw / v)
            if worst > 0:
                recs.append({"max_dw_over_adv": worst})
        prev = w
    if not recs:
        return None
    return capacity_ruler(pd.DataFrame(recs), pct)


def scale_stats(diag: list[dict]) -> dict:
    rows = [r for r in diag if r.get("scale") is not None]
    if not rows:
        return {"rebalances": 0, "avg_scale": None, "binds_share": None}
    arr = np.array([float(r["scale"]) for r in rows])
    by_year: dict[str, float] = {}
    for r in rows:
        by_year.setdefault(str(r.get("date", ""))[:4], []).append(float(r["scale"]))
    return {
        "rebalances": int(len(arr)),
        "avg_scale": round(float(arr.mean()), 4),
        "min_scale": round(float(arr.min()), 4),
        "binds_share": round(float((arr < 0.999).mean()), 4),
        # the year axis is where this book's concentration lives: reading the scale by
        # year is what tells a reader whether the overlay touched the good or the bad year
        "by_year": {y: round(float(np.mean(v)), 4) for y, v in sorted(by_year.items())},
    }


def throughput(aum: float | None, cagr: float | None) -> float | None:
    if aum is None or cagr is None:
        return None
    return round(float(aum) * float(cagr), 2)


def pick_meeting(rows: list[dict], floor: float) -> dict:
    """Which cells hold both words, and which of them de-levers least?"""
    meeting = [r for r in rows
               if r.get("gate_verdict") == "ADMIT" and (r.get("aum_5pct") or 0.0) >= floor]
    if not meeting:
        return {"verdict": "NO_CELL_HOLDS_BOTH_WORDS", "meeting_cells": []}
    best = max(meeting, key=lambda r: (r.get("scale", {}).get("avg_scale") or 1.0))
    return {"verdict": "A_DE_LEVERED_WIDTH_HOLDS_BOTH_WORDS",
            "meeting_cells": [r["cell"] for r in meeting],
            "least_de_levered_cell": best["cell"],
            "least_de_levered_avg_scale": best.get("scale", {}).get("avg_scale"),
            "least_de_levered_cagr": best.get("cagr"),
            "least_de_levered_aum_5pct": best.get("aum_5pct")}


def throughput_word(meeting: dict, rows: list[dict], base_cell: str) -> dict:
    """Did de-levering also raise the money, or only the label? (sign test, no line)"""
    cell = meeting.get("least_de_levered_cell")
    if not cell:
        return {"verdict": "NO_MEETING_CELL"}
    row = next((r for r in rows if r["cell"] == cell), None)
    base = next((r for r in rows if r["cell"] == base_cell), None)
    if row is None or base is None:
        return {"verdict": "MISSING_COMPARISON_CELL"}
    tp, tb = row.get("throughput_cny"), base.get("throughput_cny")
    if tp is None or tb is None:
        return {"verdict": "THROUGHPUT_NOT_PRICED"}
    return {
        "meeting_cell": cell,
        "meeting_throughput_cny": tp,
        "base_cell": base_cell,
        "base_throughput_cny": tb,
        "delta_cny": round(float(tp) - float(tb), 2),
        "ratio": round(float(tp) / float(tb), 6) if tb else None,
        "verdict": ("SCALING_BUYS_THE_LABEL_NOT_MORE_MONEY" if tp < tb
                    else "SCALING_ALSO_RAISES_ANNUAL_PROFIT_CAPACITY"),
    }


def width_words(rows: list[dict]) -> dict:
    """Per width, walk the de-lever ladder. Three sign tests, no new thresholds.

    Every width has the same base book at VT=none, so the ladder is read within a width:
    what the overlay did to the money, to the year concentration, and to the worst year.
    """
    widths = sorted({r["n_hold"] for r in rows})
    money, conc, worst = [], [], []
    for n in widths:
        # ladder order: base first, then mildest de-lever -> deepest (0.12 before 0.08)
        sub = sorted([r for r in rows if r["n_hold"] == n], key=lambda r: (
            r["vol_target"] is not None, -(r["vol_target"] or 0.0)))
        base = sub[0]
        steps = [r for r in sub[1:]]
        money.append({
            "n_hold": n,
            "base_cell": base["cell"],
            "base_throughput_cny": base.get("throughput_cny"),
            "steps": [{"vol_target": r["vol_target"],
                       "throughput_cny": r.get("throughput_cny"),
                       "delta_cny": (round(float(r["throughput_cny"]) - float(base["throughput_cny"]), 2)
                                     if r.get("throughput_cny") is not None
                                     and base.get("throughput_cny") is not None else None)} for r in steps],
        })
        conc.append({
            "n_hold": n,
            "top2_by_step": [{"vol_target": r["vol_target"],
                              "top2_share": r["year_metrics"].get("top2_share")} for r in sub],
        })
        worst.append({
            "n_hold": n,
            "base_worst": base["year_metrics"].get("worst"),
            "first_step_worst": steps[0]["year_metrics"].get("worst") if steps else None,
            "first_step_delta_pp": (round(float(steps[0]["year_metrics"]["worst"])
                                          - float(base["year_metrics"]["worst"]), 4)
                                    if steps and steps[0]["year_metrics"].get("worst") is not None
                                    and base["year_metrics"].get("worst") is not None else None),
        })

    all_money_down = all(
        s["delta_cny"] is not None and s["delta_cny"] < 0
        for m in money for s in m["steps"])
    all_conc_up = all(
        len({round(p["top2_share"], 6) for p in c["top2_by_step"]}) == len(c["top2_by_step"])
        and all(c["top2_by_step"][i + 1]["top2_share"] > c["top2_by_step"][i]["top2_share"]
                for i in range(len(c["top2_by_step"]) - 1))
        for c in conc) if conc else False
    reaching = [r for r in rows if r["vol_target"] is None and r["checks"].get("C1_capacity")]
    first_steps = [w for w in worst if w["first_step_delta_pp"] is not None
                   and any(r["n_hold"] == w["n_hold"] for r in reaching)]
    all_first_worse = bool(first_steps) and all(w["first_step_delta_pp"] < 0 for w in first_steps)

    return {
        "money": money,
        "money_verdict": ("EVERY_DE_LEVER_STEP_LOSES_ANNUAL_PROFIT_CAPACITY" if all_money_down
                          else "SOME_DE_LEVER_STEP_KEEPS_OR_RAISES_IT"),
        "concentration": conc,
        "concentration_verdict": ("EVERY_DE_LEVER_STEP_CONCENTRATES_THE_YEARS" if all_conc_up
                                  else "CONCENTRATION_IS_NOT_MONOTONE_IN_THE_OVERLAY"),
        "worst_year": worst,
        "worst_year_verdict": ("FIRST_DE_LEVER_STEP_COSTS_A_WORSE_YEAR_ON_THE_FLOOR_REACHING_WIDTHS"
                               if all_first_worse else "FIRST_DE_LEVER_STEP_DOES_NOT_COST_A_YEAR"),
        "y4_fail_cells": sum(1 for r in rows if not r["checks"].get("Y4_top2_share")),
        "cells": len(rows),
    }


def selftest() -> int:
    legs = 0
    # L1 the ruler is the frontier's function object, not a local copy
    import etf_capacity_frontier as F2
    assert capacity_ruler is F2.capacity
    legs += 1
    # L2 the year-row shape is r2686's function object, not a local copy
    import etf_book_width_year_gate as WG
    assert year_rows is WG.year_rows
    legs += 1
    # L3 a single name traded from zero to half the capital, ADV 10,000,000 -> 5% => 1,000,000
    idx = pd.DatetimeIndex(["2020-01-02"])
    amt = pd.DataFrame({"A": [10_000_000.0]}, index=idx)
    aum = cap_from_books([(idx[0], {"A": 0.5})], amt, 0.05)
    assert abs(aum - 1_000_000) < 1e-6, aum
    legs += 1
    # L4 the same trade on the trade-list path agrees with the held-book path
    trades = [{"date": idx[0], "delta": {"A": 0.5}}]
    assert abs(cap_from_trades(trades, amt, 0.05) - aum) < 1e-6
    legs += 1
    # L5 a name with no traded value is skipped, not counted as infinite capacity
    amt2 = pd.DataFrame({"A": [0.0]}, index=idx)
    assert cap_from_trades(trades, amt2, 0.05) is None
    assert cap_from_books([(idx[0], {"A": 0.5})], amt2, 0.05) is None
    legs += 1
    # L6 halving every weight doubles capacity (the arithmetic the face is about)
    aum_half = cap_from_books([(idx[0], {"A": 0.25})], amt, 0.05)
    assert abs(aum_half - 2 * aum) < 1e-6, (aum, aum_half)
    legs += 1
    # L7 scale stats read the overlay, and a book that never de-levers reports so
    st = scale_stats([{"scale": 1.0}, {"scale": 1.0}])
    assert st["binds_share"] == 0.0 and st["avg_scale"] == 1.0, st
    st = scale_stats([{"scale": 0.5}, {"scale": 1.0}])
    assert st["binds_share"] == 0.5 and abs(st["avg_scale"] - 0.75) < 1e-9, st
    assert scale_stats([])["rebalances"] == 0
    legs += 1
    # L8 throughput is the product, and a missing leg is not zero
    assert throughput(20_000_000, 0.10) == 2_000_000.0
    assert throughput(None, 0.10) is None
    legs += 1
    # L9 a floor-reaching ADMIT is a meeting cell; CAPACITY_LIMITED never is
    rows = [{"cell": "A", "gate_verdict": "ADMIT", "aum_5pct": 21e6, "scale": {"avg_scale": 0.9}},
            {"cell": "B", "gate_verdict": "REFUSE", "aum_5pct": 25e6, "scale": {"avg_scale": 1.0}},
            {"cell": "C", "gate_verdict": "CAPACITY_LIMITED", "aum_5pct": 19e6,
             "scale": {"avg_scale": 1.0}}]
    m = pick_meeting(rows, 20e6)
    assert m["verdict"] == "A_DE_LEVERED_WIDTH_HOLDS_BOTH_WORDS" and m["meeting_cells"] == ["A"], m
    assert m["least_de_levered_cell"] == "A"
    legs += 1
    # L10 no meeting cell is its own word, not a refusal
    m2 = pick_meeting([{"cell": "B", "gate_verdict": "REFUSE", "aum_5pct": 25e6,
                        "scale": {"avg_scale": 1.0}}], 20e6)
    assert m2["verdict"] == "NO_CELL_HOLDS_BOTH_WORDS", m2
    legs += 1
    # L11 the least de-levered meeting cell is the one that holds the most exposure
    rows2 = [{"cell": "A", "gate_verdict": "ADMIT", "aum_5pct": 21e6, "scale": {"avg_scale": 0.9}},
             {"cell": "D", "gate_verdict": "ADMIT", "aum_5pct": 30e6, "scale": {"avg_scale": 0.7}}]
    assert pick_meeting(rows2, 20e6)["least_de_levered_cell"] == "A"
    legs += 1
    # L12 the throughput word is a sign test: below base = label only, above = more money
    rows3 = [{"cell": "M", "throughput_cny": 2.0e6}, {"cell": "B", "throughput_cny": 2.5e6}]
    w = throughput_word({"least_de_levered_cell": "M"}, rows3, "B")
    assert w["verdict"] == "SCALING_BUYS_THE_LABEL_NOT_MORE_MONEY", w
    rows4 = [{"cell": "M", "throughput_cny": 2.6e6}, {"cell": "B", "throughput_cny": 2.5e6}]
    w2 = throughput_word({"least_de_levered_cell": "M"}, rows4, "B")
    assert w2["verdict"] == "SCALING_ALSO_RAISES_ANNUAL_PROFIT_CAPACITY", w2
    legs += 1
    # L13 the ladder words are sign tests over a synthetic grid, not thresholds
    def row(n, vt, cell, tp, top2, worst, c1=True, y4=True):
        return {"n_hold": n, "vol_target": vt, "cell": cell, "throughput_cny": tp,
                "year_metrics": {"top2_share": top2, "worst": worst},
                "checks": {"C1_capacity": c1, "Y4_top2_share": y4}}
    grid = [row(35, None, "B", 2.0e6, 0.80, -15.5, c1=True, y4=False),
            row(35, 0.12, "M1", 1.9e6, 0.85, -15.6, c1=True, y4=False),
            row(35, 0.08, "M2", 1.5e6, 0.90, -13.0, c1=True, y4=False),
            row(20, None, "C", 1.0e6, 0.70, -11.0, c1=False, y4=False),
            row(20, 0.12, "C1", 0.9e6, 0.72, -11.1, c1=False, y4=False)]
    w = width_words(grid)
    assert w["money_verdict"] == "EVERY_DE_LEVER_STEP_LOSES_ANNUAL_PROFIT_CAPACITY", w["money_verdict"]
    legs += 1
    # L14 monotone concentration is its own word; a dip breaks it
    assert w["concentration_verdict"] == "EVERY_DE_LEVER_STEP_CONCENTRATES_THE_YEARS"
    grid2 = [row(35, None, "B", 2.0e6, 0.80, -15.5),
             row(35, 0.12, "M1", 1.9e6, 0.85, -15.6),
             row(35, 0.08, "M2", 1.5e6, 0.84, -13.0)]
    assert width_words(grid2)["concentration_verdict"] == "CONCENTRATION_IS_NOT_MONOTONE_IN_THE_OVERLAY"
    legs += 1
    # L15 the worst-year word is read only on widths whose base book reaches the floor
    assert w["worst_year_verdict"] == "FIRST_DE_LEVER_STEP_COSTS_A_WORSE_YEAR_ON_THE_FLOOR_REACHING_WIDTHS"
    grid3 = [row(35, None, "B", 2.0e6, 0.80, -15.5, c1=False),
             row(35, 0.12, "M1", 1.9e6, 0.82, -15.6, c1=False)]
    assert width_words(grid3)["worst_year_verdict"] == "FIRST_DE_LEVER_STEP_DOES_NOT_COST_A_YEAR"
    legs += 1
    # L16 the Y4 census counts the cells the frozen gate refuses on concentration
    assert w["y4_fail_cells"] == 5 and w["cells"] == 5
    legs += 1
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def run_vt(close, openp, amt, score, n: int, vt: float):
    """One de-levered cell, read back through the engine's own weight hook.

    The hook exists only to observe: it returns the plain 1/n book unchanged, and the
    engine's vol_target rule then scales it. diag carries the scale per rebalance.
    """
    picked, diag = [], []

    def weight_hook(picks, d):
        w = {p: 1.0 / n for p in picks}
        picked.append((d, w))
        return w

    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, n, W.COST,
                                      vol_target=vt, weight_hook=weight_hook, diag=diag)
    if len(picked) != len(diag):
        raise RuntimeError("hook/diag length mismatch %d vs %d" % (len(picked), len(diag)))
    books = []
    for (d, w), dg in zip(picked, diag):
        if str(d.date()) != dg["date"]:
            raise RuntimeError("hook/diag date mismatch %s vs %s" % (d.date(), dg["date"]))
        s = float(dg["scale"])
        books.append((d, {k: v * s for k, v in w.items()}))
    return ser, turn, books, diag


def build() -> dict:
    wide = json.load(open(WIDE, encoding="utf-8"))
    published = {c["cell"]: c for c in wide.get("cells", [])}

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    print("universe", len(cols), "flips", n_flip, flush=True)

    floor = float(G.CAPACITY_FLOOR_CNY)
    rows, control = [], None
    for (n, vt) in CELLS:
        cell = cell_name(n, vt)
        if vt is None:
            ser, trades = W.run_book(close[cols], openp[cols], amt[cols], score, REBAL, n,
                                     record_trades=True)
            aum5 = cap_from_trades(trades, amt[cols], 0.05)
            aum1 = cap_from_trades(trades, amt[cols], 0.01)
            scale = {"rebalances": len(trades), "avg_scale": 1.0, "min_scale": 1.0,
                     "binds_share": 0.0}
            if (n, vt) == CONTROL_CELL:
                ser2, _t2, books2, _d2 = run_vt(close[cols], openp[cols], amt[cols], score, n, 1e9)
                aum2 = cap_from_books(books2, amt[cols], 0.05)
                eq_drift = float(np.max(np.abs(ser2.reindex(ser.index).to_numpy() / ser.to_numpy() - 1.0)))
                control = {"cell": cell,
                           "equity_rel_drift_max": eq_drift,
                           "capacity_books": aum2,
                           "capacity_trades": aum5,
                           "capacity_rel_drift": abs(aum2 - aum5) / aum5,
                           "tol": CONTROL_TOL,
                           "agrees": eq_drift <= CONTROL_TOL and abs(aum2 - aum5) / aum5 <= CONTROL_TOL}
                print("control", json.dumps(control), flush=True)
        else:
            ser, turn, books, diag = run_vt(close[cols], openp[cols], amt[cols], score, n, vt)
            aum5 = cap_from_books(books, amt[cols], 0.05)
            aum1 = cap_from_books(books, amt[cols], 0.01)
            scale = scale_stats(diag)

        m = A.stats2(ser, cell)
        yrs = year_rows(ser, last_year=int(ser.index[-1].year))
        y = G.year_checks(yrs, aum5)
        row = {
            "cell": cell,
            "n_hold": n,
            "vol_target": vt,
            "cagr": m.get("cagr"),
            "sharpe": m.get("sharpe"),
            "vol": m.get("vol"),
            "maxdd": m.get("maxdd"),
            "aum_5pct": aum5,
            "aum_1pct": aum1,
            "throughput_cny": throughput(aum5, m.get("cagr")),
            "scale": scale,
            "years": yrs,
            "year_metrics": y["metrics"],
            "checks": y["checks"],
            "gate_verdict": G.verdict(y),
        }
        rows.append(row)
        print(json.dumps({k: row[k] for k in
                          ("cell", "cagr", "vol", "aum_5pct", "throughput_cny",
                           "gate_verdict")}, ensure_ascii=False),
              "avg_scale", scale.get("avg_scale"), flush=True)

    # reproduction gate: the two base cells against the wide frontier
    repro = {"cells": {}, "cap_tol": CAP_TOL, "cagr_tol": CAGR_TOL}
    ok = True
    for cell in BASE_CELLS:
        row = next((r for r in rows if r["cell"] == cell), None)
        pub = published.get(cell) or {}
        if row is None or not pub:
            repro["cells"][cell] = {"reproduced": False, "why": "missing cell or published row"}
            ok = False
            continue
        dc = abs(row["aum_5pct"] - pub["aum_5pct"]) / max(pub["aum_5pct"], 1e-9)
        dg = abs(row["cagr"] - pub["cagr"]) / max(abs(pub["cagr"]), 1e-9)
        good = dc <= CAP_TOL and dg <= CAGR_TOL
        repro["cells"][cell] = {"capacity_rel_drift": round(dc, 6),
                                "cagr_rel_drift": round(dg, 6),
                                "reproduced": good}
        ok = ok and good
    repro["reproduced"] = ok

    out = {
        "artifact": "etf_book_capacity_year_frontier",
        "question": ("the width axis hands capacity and the calendar opposite verdicts "
                     "(r2686); de-levering shrinks every traded weight -- put both readings "
                     "on one grid and price what the floor costs"),
        "evidence_cutoff": str(close.index[-1].date()),
        "floor_cny": floor,
        "floor_owner": "scripts/candidate_year_gate.py::CAPACITY_FLOOR_CNY",
        "gate": "scripts/candidate_year_gate.py year_checks/verdict (frozen; imported)",
        "capacity_ruler": "scripts/etf_capacity_frontier.py::capacity (imported; p90 max |dw|/ADV)",
        "year_rows": "scripts/etf_book_width_year_gate.py::year_rows (imported)",
        "grid": {"n_hold": sorted({n for n, _ in CELLS}),
                 "vol_targets": sorted({vt for _, vt in CELLS if vt is not None}),
                 "rebal": REBAL},
        "cells": rows,
        "repro": repro,
        "control": control,
        "flips_repaired": n_flip,
    }
    if not repro["reproduced"] or not (control or {}).get("agrees"):
        out["verdict"] = "INPUT_DRIFT"
        out["why"] = ("base cells or the two measuring paths do not agree; nothing below "
                      "them can be read as 'the same book, de-levered'")
    else:
        meeting = pick_meeting(rows, floor)
        out.update(meeting)
        out["throughput_word"] = throughput_word(meeting, rows, "N35_R20")
        out["width_words"] = width_words(rows)
        baseline = next((r for r in rows if r["cell"] == "N35_R20"), None)
        out["baseline"] = {"cell": "N35_R20",
                           "aum_5pct": baseline["aum_5pct"],
                           "cagr": baseline["cagr"],
                           "throughput_cny": baseline["throughput_cny"],
                           "gate_verdict": baseline["gate_verdict"]}
    out["method_note"] = (
        "base cells run on etf_walkforward_capacity.run_book (the frontier's own path) and are "
        "capacity-measured from its recorded trades; de-levered cells run on "
        "etf_robust_pf.open_to_open_equity(vol_target=...) and are capacity-measured from the "
        "scaled book the engine actually holds (weight hook observes only). Capacity is capital "
        "at the stated ADV participation, so a book that holds cash needs more capital for the "
        "same trade; cagr is on total capital. throughput_cny = aum_5pct * cagr is the annual "
        "profit the book can carry at 5% ADV -- a sign test, no threshold.")
    return out


def run() -> int:
    out = build()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", OUT, "| verdict", out["verdict"])
    if out.get("throughput_word"):
        print("throughput", json.dumps(out["throughput_word"], ensure_ascii=False))
    return 0 if out["verdict"] != "INPUT_DRIFT" else 3


def check() -> int:
    """Re-read the artifact against the frozen gate and its own arithmetic. No book rerun."""
    if not os.path.exists(OUT):
        print("CHECK FAILED: artifact missing", OUT)
        return 1
    d = json.load(open(OUT, encoding="utf-8"))
    errs = []
    for row in d.get("cells", []):
        y = G.year_checks(row["years"], row.get("aum_5pct"))
        if G.verdict(y) != row["gate_verdict"]:
            errs.append("%s: printed %s, gate re-reads %s"
                        % (row["cell"], row["gate_verdict"], G.verdict(y)))
        if y["metrics"] != row["year_metrics"]:
            errs.append("%s: year_metrics do not recompute" % row["cell"])
        tp = throughput(row.get("aum_5pct"), row.get("cagr"))
        if tp != row.get("throughput_cny"):
            errs.append("%s: throughput %r != aum*cagr %r"
                        % (row["cell"], row.get("throughput_cny"), tp))
    ww = d.get("width_words")
    if not ww:
        errs.append("width_words block missing")
    else:
        again = width_words(d.get("cells") or [])
        for k in ("money_verdict", "concentration_verdict", "worst_year_verdict",
                  "y4_fail_cells", "cells"):
            if again.get(k) != ww.get(k):
                errs.append("width_words.%s printed %r, re-reads %r"
                            % (k, ww.get(k), again.get(k)))
    if not d.get("repro", {}).get("reproduced"):
        errs.append("base cells do not reproduce the wide frontier")
    if not (d.get("control") or {}).get("agrees"):
        errs.append("the two measuring paths do not agree")
    if d.get("evidence_cutoff") is None:
        errs.append("evidence_cutoff missing")
    if errs:
        for e in errs:
            print("CHECK FAILED:", e)
        return 1
    print("CHECK OK:", d.get("verdict"), "| cells", len(d.get("cells", [])),
          "| cutoff", d.get("evidence_cutoff"))
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "check":
        sys.exit(check())
    if cmd == "run":
        sys.exit(run())
    print("unknown command", cmd, file=sys.stderr)
    sys.exit(2)
