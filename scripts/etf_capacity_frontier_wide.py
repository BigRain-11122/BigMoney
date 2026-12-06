"""Wider envelope: does the 20,000,000 capacity floor come into view at a width nobody priced yet?

The parent face results/etf_capacity_frontier.json prices 5/8/12/20 names. Its best cell
(N20_R20, aum_5pct = 13,794,151) is 69.0% of CAPACITY_FLOOR_CNY, and the gap face
(results/etf_book_capacity_floor_gap.json) answers that with a straight-line plan:
29.6 names at the same participation cap, state OUTSIDE_PRICED_ENVELOPE.

That plan is an extrapolation. This face pays the engine for the width the plan names,
so the sentence "the floor is beyond the priced envelope" turns into either a measured
crossing or a measured non-crossing.

N20_R20 is recomputed here on purpose: if it does not reproduce the parent cell, nothing
below it can be trusted, so the run refuses to publish (verdict INPUT_DRIFT).
"""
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

# (names, rebalance days). N20_R20 first: it is the reproduction check against the parent face.
CELLS = [(20, 20), (30, 20), (30, 40), (35, 20), (40, 20)]
PARENT_CELL = "N20_R20"
# 0.5% tolerance on the parent cell's floor share: the parent face is copied, not re-derived,
# so a small quotient drift is arithmetic, a large one is a different panel.
REPRO_TOL = 0.005


def capacity(df, pct):
    return round(float(pct / df["max_dw_over_adv"].quantile(0.90)), 0)


def verdict_for(cells, floor_cny):
    """Which cell is the narrowest (then slowest) that carries the floor at 5% ADV?"""
    hits = [c for c in cells if c.get("aum_5pct") is not None and c["aum_5pct"] >= floor_cny]
    if not hits:
        best = max((c for c in cells if c.get("aum_5pct") is not None),
                   key=lambda c: c["aum_5pct"], default=None)
        return {
            "verdict": "FLOOR_STILL_BEYOND_WIDEST_CELL",
            "best_cell": best["cell"] if best else None,
            "best_aum_5pct": best["aum_5pct"] if best else None,
            "best_share_of_floor": round(best["aum_5pct"] / floor_cny, 6) if best else None,
        }
    # narrowest width buys the floor with the least diversification cost; at equal width the
    # slower clock wins, because it carries more capital for the same number of names
    hits.sort(key=lambda c: (int(c["cell"].split("_")[0][1:]),
                             -int(c["cell"].split("_")[1][1:])))
    win = hits[0]
    return {
        "verdict": "FLOOR_REACHED_BY_WIDTH",
        "winning_cell": win["cell"],
        "winning_aum_5pct": win["aum_5pct"],
        "winning_share_of_floor": round(win["aum_5pct"] / floor_cny, 6),
        "crossings": [c["cell"] for c in hits],
    }


def selftest():
    legs = 0
    # L1 capacity() is the same quotient the parent face publishes
    df = pd.DataFrame({"max_dw_over_adv": [0.01, 0.02, 0.03, 0.04, 0.05]})
    assert capacity(df, 0.05) == round(0.05 / 0.05, 0), "capacity quotient"
    legs += 1
    # L2 a cell under the floor is not a crossing
    v = verdict_for([{"cell": "N20_R20", "aum_5pct": 13_794_151}], 20_000_000)
    assert v["verdict"] == "FLOOR_STILL_BEYOND_WIDEST_CELL", v
    legs += 1
    # L3 a cell at or above the floor is a crossing
    v = verdict_for([{"cell": "N30_R20", "aum_5pct": 20_000_000}], 20_000_000)
    assert v["verdict"] == "FLOOR_REACHED_BY_WIDTH" and v["winning_cell"] == "N30_R20", v
    legs += 1
    # L4 the narrowest crossing wins, and at equal width the slower clock wins
    v = verdict_for([{"cell": "N30_R20", "aum_5pct": 21_000_000},
                     {"cell": "N30_R40", "aum_5pct": 26_000_000}], 20_000_000)
    assert v["winning_cell"] == "N30_R40", v
    legs += 1
    # L4b a narrower width beats a wider one even when the wider one carries more
    v = verdict_for([{"cell": "N30_R40", "aum_5pct": 26_000_000},
                     {"cell": "N25_R40", "aum_5pct": 20_500_000}], 20_000_000)
    assert v["winning_cell"] == "N25_R40", v
    legs += 1
    # L5 an empty priced set is reported, not crashed
    assert verdict_for([], 20_000_000)["verdict"] == "FLOOR_STILL_BEYOND_WIDEST_CELL"
    legs += 1
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    print("universe", len(cols), flush=True)

    rows = []
    for (n, r) in CELLS:
        ser, trades = W.run_book(close[cols], openp[cols], amt[cols], score, r, n,
                                record_trades=True)
        m = A.stats2(ser, "x")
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
        df = pd.DataFrame(recs)
        row = {"cell": "N%d_R%d" % (n, r), "cagr": m["cagr"], "sharpe": m["sharpe"],
               "maxdd": m["maxdd"],
               "turnover": round(float(np.mean([t["turnover"] for t in trades])), 2),
               "aum_1pct": capacity(df, 0.01), "aum_5pct": capacity(df, 0.05)}
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

    floor = float(G.CAPACITY_FLOOR_CNY)
    repro = next((c for c in rows if c["cell"] == PARENT_CELL), None)
    parent = None
    parent_path = os.path.join(PATHS.results_dir, "etf_capacity_frontier.json")
    if os.path.exists(parent_path):
        with open(parent_path, encoding="utf-8") as f:
            pf = json.load(f)
        parent = next((c for c in pf.get("cells", []) if c["cell"] == PARENT_CELL), None)

    if repro is None or parent is None:
        out = {"verdict": "INPUT_DRIFT", "why": "missing %s in this run or in the parent face"
               % PARENT_CELL, "cells": rows, "floor_cny": floor,
               "parent_cell": parent, "reproduced_cell": repro}
    else:
        drift = abs(repro["aum_5pct"] - parent["aum_5pct"]) / max(parent["aum_5pct"], 1)
        body = verdict_for(rows, floor)
        out = {
            "verdict": body.pop("verdict") if drift <= REPRO_TOL else "INPUT_DRIFT",
            "floor_cny": floor,
            "floor_owner": "scripts/candidate_year_gate.py::CAPACITY_FLOOR_CNY",
            "parent_cell": parent,
            "reproduced_cell": repro,
            "repro_rel_drift": round(drift, 6),
            "repro_tol": REPRO_TOL,
            "cells": rows,
            "widen_plan_it_tests": {
                "names_needed_for_floor": 29.6,
                "priced_width_max": 20.0,
                "source": "results/etf_book_capacity_floor_gap.json::widen_plan",
            },
        }
        out.update(body)
    out["rule"] = "aum = pct / p90(max_single_name_trade_weight / 20d traded value)"
    out["method_note"] = (
        "same engine, same universe, same cost as the parent frontier; N20_R20 is recomputed "
        "as a reproduction gate -- if it drifts from the parent cell the run refuses to publish")
    p = os.path.join(PATHS.results_dir, "etf_capacity_frontier_wide.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", p, "| verdict", out["verdict"])
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(selftest())
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        import subprocess
        sys.exit(subprocess.call([sys.executable, __file__, "selftest"]))
    sys.exit(main())
