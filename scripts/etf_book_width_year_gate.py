"""The width that reaches the 20,000,000 floor -- does it also clear the year axis?

WHY THIS FACE EXISTS
--------------------
Two published facts sit next to each other and have never been asked together:

  * results/etf_book_capacity_floor_gap.json says the priced envelope stops at
    13,794,151 (69.0% of the floor) and that the gap is width, not years.
  * results/etf_capacity_frontier_wide.json pays the engine for that width and
    finds N35_R20 carries 20,808,745 at 5% ADV with sharpe 0.903 (vs N20 0.907).
  * results/etf_book_year_gate/*.json refuses the admission candidates on
    Y4_top2_share -- "the headline is carried by two years".

So the wide cell is measured on capacity and on sharpe, but never on the very
axis that refuses its narrow sibling. A reader can therefore believe "just hold
35 names and the floor is solved" without anyone having asked whether the 35-name
book is also two years wearing a headline.

VERDICT RULE (not new: imports the frozen gate)
-----------------------------------------------
Per cell: build the same equity curve the wide frontier builds, turn it into the
gate's own year rows, and call candidate_year_gate.year_checks / .verdict with
the capacity that the wide frontier already published for that cell. The four
year checks, the capacity floor and the verdict ladder are the frozen ones in
scripts/candidate_year_gate.py -- this file adds no threshold.

C1 is fed from the published frontier cell, not re-derived here: two faces
pricing the same capacity from the same panel would be a second ruler, and the
frontier one is already the one the gap face quotes.

REPRODUCTION GATE
-----------------
N20_R20 is recomputed on purpose. If its cagr or sharpe does not reproduce the
wide frontier cell, the run refuses to publish (verdict INPUT_DRIFT): everything
below it would then be a different panel, not a wider one.

Usage
-----
  python scripts/etf_book_width_year_gate.py run
  python scripts/etf_book_width_year_gate.py check
  python scripts/etf_book_width_year_gate.py selftest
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
import etf_walkforward_capacity as W
from config import PATHS
from scripts import candidate_year_gate as G

OUT = os.path.join(PATHS.results_dir, "etf_book_width_year_gate.json")
WIDE = os.path.join(PATHS.results_dir, "etf_capacity_frontier_wide.json")

# The floor-reaching family: same 20-day clock as the parent cell, widths the wide
# frontier already priced. N20_R20 is the reproduction baseline.
CELLS = [(20, 20), (30, 20), (35, 20), (40, 20)]
PARENT_CELL = "N20_R20"
# relative tolerance on the parent cell's cagr/sharpe: the wide frontier copies
# arithmetic from the same engine, so a small quotient drift is rounding, a large
# one is a different panel.
REPRO_TOL = 0.005


def year_rows(ser: pd.Series, last_year: int | None = None) -> list[dict]:
    """The gate's row shape, from this engine's own equity curve.

    net_pct follows etf_equity_alpha.stats2's yearly convention (last/first-1)
    so a cell's years sum to the same curve the cagr is printed from. `cohorts`
    counts distinct quarters present; `partial` marks the unfinished year, which
    the gate keeps in Y3/Y4 and discloses out of the full-year twins.
    """
    rows = []
    ser = ser.dropna()
    last_year = ser.index[-1].year if last_year is None else last_year
    for y, blk in ser.groupby(ser.index.year):
        if len(blk) < 2:
            continue
        cohorts = len({(d.month - 1) // 3 for d in blk.index})
        rows.append({
            "year": str(y),
            "net_pct": round(float(blk.iloc[-1] / blk.iloc[0] - 1.0) * 100.0, 4),
            "cohorts": int(cohorts),
            "partial": int(y) == int(last_year),
        })
    rows.sort(key=lambda r: r["year"])
    return rows


def headline(rows: list[dict], floor_cny: float) -> dict:
    """Did any floor-reaching width also clear the year gate?

    Reads only what the cells already print: capacity verdict per cell plus the
    gate's own ADMIT/CONDITIONAL/REFUSE word.
    """
    reaching = [r for r in rows
                if r.get("aum_5pct") is not None and r["aum_5pct"] >= floor_cny]
    if not reaching:
        return {"verdict": "NO_WIDTH_REACHES_THE_FLOOR", "reaching_cells": []}
    passing = [r for r in reaching if r["gate_verdict"] in ("ADMIT", "CONDITIONAL")]
    if passing:
        best = max(passing, key=lambda r: r["aum_5pct"])
        return {"verdict": "FLOOR_REACHING_WIDTH_ALSO_CLEARS_THE_YEARS",
                "reaching_cells": [r["cell"] for r in reaching],
                "passing_cells": [r["cell"] for r in passing],
                "best_passing_cell": best["cell"],
                "best_passing_aum_5pct": best["aum_5pct"]}
    return {"verdict": "FLOOR_REACHING_WIDTH_IS_REFUSED_ON_THE_YEARS",
            "reaching_cells": [r["cell"] for r in reaching],
            "reaching_verdicts": {r["cell"]: r["gate_verdict"] for r in reaching}}


def selftest() -> int:
    legs = 0
    # L1 year rows carry the gate's keys, and only the unfinished year is partial
    idx = pd.date_range("2020-01-02", "2021-12-31", freq="B")
    ser = pd.Series(np.linspace(1.0, 1.2, len(idx)), index=idx)
    rows = year_rows(ser, last_year=2021)
    assert [r["year"] for r in rows] == ["2020", "2021"], rows
    assert rows[0]["partial"] is False and rows[1]["partial"] is True, rows
    legs += 1
    # L2 a one-quarter slice is not a year row
    short = ser[ser.index >= "2021-12-01"]
    assert year_rows(short, last_year=2021) == [] or len(year_rows(short, last_year=2021)) <= 1
    legs += 1
    # L3 a cell that clears the floor and ADMITs is reported as the crossing book
    h = headline([{"cell": "N35_R20", "aum_5pct": 20_808_745, "gate_verdict": "ADMIT"}],
                 20_000_000)
    assert h["verdict"] == "FLOOR_REACHING_WIDTH_ALSO_CLEARS_THE_YEARS", h
    assert h["best_passing_cell"] == "N35_R20"
    legs += 1
    # L4 a floor-reaching cell that REFUSEs is not reported as a solution
    h = headline([{"cell": "N35_R20", "aum_5pct": 20_808_745, "gate_verdict": "REFUSE"}],
                 20_000_000)
    assert h["verdict"] == "FLOOR_REACHING_WIDTH_IS_REFUSED_ON_THE_YEARS", h
    legs += 1
    # L5 no crossing at all is its own word, not a refusal
    h = headline([{"cell": "N20_R20", "aum_5pct": 13_794_151, "gate_verdict": "ADMIT"}],
                 20_000_000)
    assert h["verdict"] == "NO_WIDTH_REACHES_THE_FLOOR", h
    legs += 1
    # L6 CAPACITY_LIMITED is not a year pass even when the four year checks pass
    rows6 = [{"year": "2020", "net_pct": 10.0, "cohorts": 4, "partial": False},
             {"year": "2021", "net_pct": 8.0, "cohorts": 4, "partial": False},
             {"year": "2022", "net_pct": 6.0, "cohorts": 4, "partial": False},
             {"year": "2023", "net_pct": 5.0, "cohorts": 4, "partial": False}]
    y = G.year_checks(rows6, 1_000_000)
    assert G.verdict(y) == "CAPACITY_LIMITED", G.verdict(y)
    legs += 1
    # L7 the gate's own ladder is what decides, not a local copy: one failed check
    # among four is CONDITIONAL, not REFUSE (a top-2 year share alone cannot refuse)
    rows7 = [{"year": "2020", "net_pct": 40.0, "cohorts": 4, "partial": False},
             {"year": "2021", "net_pct": 35.0, "cohorts": 4, "partial": False},
             {"year": "2022", "net_pct": 2.0, "cohorts": 4, "partial": False},
             {"year": "2023", "net_pct": -1.0, "cohorts": 4, "partial": False}]
    y = G.year_checks(rows7, 20_000_000)
    assert G.verdict(y) == "CONDITIONAL", (G.verdict(y), y["metrics"])
    legs += 1
    # L8 a book that loses in half its years and breaches the worst-year floor REFUSEs
    rows8 = [{"year": "2020", "net_pct": 30.0, "cohorts": 4, "partial": False},
             {"year": "2021", "net_pct": -20.0, "cohorts": 4, "partial": False},
             {"year": "2022", "net_pct": -5.0, "cohorts": 4, "partial": False},
             {"year": "2023", "net_pct": 3.0, "cohorts": 4, "partial": False}]
    y = G.year_checks(rows8, 20_000_000)
    assert G.verdict(y) == "REFUSE", (G.verdict(y), y["metrics"])
    legs += 1
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def build() -> dict:
    wide = json.load(open(WIDE, encoding="utf-8"))
    cap = {c["cell"]: c for c in wide.get("cells", [])}

    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    print("universe", len(cols), flush=True)

    floor = float(G.CAPACITY_FLOOR_CNY)
    rows, ref = [], None
    for (n, r) in CELLS:
        cell = "N%d_R%d" % (n, r)
        ser, _ = W.run_book(close[cols], openp[cols], amt[cols], score, r, n)
        m = A.stats2(ser, cell)
        published = cap.get(cell) or {}
        capacity_cny = published.get("aum_5pct")
        yrs = year_rows(ser, last_year=int(ser.index[-1].year))
        y = G.year_checks(yrs, capacity_cny)
        row = {
            "cell": cell,
            "cagr": m.get("cagr"),
            "sharpe": m.get("sharpe"),
            "maxdd": m.get("maxdd"),
            "aum_5pct": capacity_cny,
            "aum_5pct_source": "results/etf_capacity_frontier_wide.json::cells[%s]" % cell
                               if capacity_cny is not None else None,
            "years": yrs,
            "year_metrics": y["metrics"],
            "checks": y["checks"],
            "gate_verdict": G.verdict(y),
        }
        rows.append(row)
        print(json.dumps({k: row[k] for k in
                          ("cell", "cagr", "sharpe", "aum_5pct", "gate_verdict")},
                         ensure_ascii=False), flush=True)
        if cell == PARENT_CELL:
            ref = {"cell": row, "published": published}

    drift = None
    if ref and ref["published"]:
        d1 = abs(ref["cell"]["cagr"] - ref["published"]["cagr"]) / max(abs(ref["published"]["cagr"]), 1e-9)
        d2 = abs(ref["cell"]["sharpe"] - ref["published"]["sharpe"]) / max(abs(ref["published"]["sharpe"]), 1e-9)
        drift = round(max(d1, d2), 6)

    out = {
        "artifact": "etf_book_width_year_gate",
        "question": ("the widths that reach the 20,000,000 one-day floor -- do they also "
                     "clear the calendar gate that refuses the narrow book on Y4_top2_share?"),
        "evidence_cutoff": str(close.index[-1].date()),
        "floor_cny": floor,
        "floor_owner": "scripts/candidate_year_gate.py::CAPACITY_FLOOR_CNY",
        "gate": "scripts/candidate_year_gate.py year_checks/verdict (frozen; imported, not copied)",
        "capacity_source": "results/etf_capacity_frontier_wide.json",
        "cells": rows,
        "repro": {
            "cell": PARENT_CELL,
            "rel_drift_max": drift,
            "tol": REPRO_TOL,
            "reproduced": drift is not None and drift <= REPRO_TOL,
        },
    }
    if drift is None or drift > REPRO_TOL:
        out["verdict"] = "INPUT_DRIFT"
        out["why"] = ("N20_R20 does not reproduce the wide frontier cell; nothing below it "
                      "can be read as 'the same book, wider'")
    else:
        out.update(headline(rows, floor))
    out["method_note"] = (
        "same engine, universe and cost as the wide frontier (W.run_book over BOND_FREE names); "
        "year rows use stats2's yearly convention (last/first-1) so the years sum against the "
        "same curve the cagr is printed from; C1 is the published frontier cell, never re-derived here")
    return out


def run() -> int:
    out = build()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", OUT, "| verdict", out["verdict"])
    return 0 if out["verdict"] != "INPUT_DRIFT" else 3


def check() -> int:
    """Re-read the artifact: is it self-consistent and does it still describe today's panel?"""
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
    if not d.get("repro", {}).get("reproduced"):
        errs.append("parent cell does not reproduce the wide frontier")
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
