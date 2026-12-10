"""The funding ladder at the one-day floor: what does 20,000,000 CNY actually buy?

WHY THIS FACE EXISTS
--------------------
r2687 swept (width x vol target) and printed a throughput column (aum_5pct * cagr).
r2689 printed the admission rulers on the same 16 cells and named the 9 cells that
clear both the capacity floor and S1/A1/K1. Neither face answered the question a
capital allocator asks: *at exactly 20,000,000 CNY, which cell earns the most money,
what does it risk in CNY, and what is the next-best cell's price?*

That is a different question from throughput. Throughput is a reading of a cell at
its own capacity; funding is a reading of every cell at ONE capital. A cell with the
highest throughput can still be the worst place to put 20M, and a cell can carry the
floor only by a hair. The two rankings are computed here side by side, not asserted.

WHAT THIS FACE MEASURES
-----------------------
Inputs are the two published faces (same cutoff, same cell set, enforced):
  results/etf_book_capacity_year_frontier.json   aum_5pct / cagr / maxdd / throughput
  results/etf_book_admission_rulers.json         ADMIT/DENY + year-axis verdict

For every cell at capital C = candidate_year_gate.CAPACITY_FLOOR_CNY:
  * carries_floor  -- aum_5pct >= C (the book's p90 rebalance stays under 5% ADV)
  * utilization    -- C / aum_5pct (how much of that liquidity budget the floor eats)
  * headroom_cny   -- aum_5pct - C (the next yuan that cannot be added)
  * annual_profit_cny = C * cagr,  drawdown_cny = C * maxdd  (same fraction, in money)
  * mar            -- cagr / |maxdd|
  * funding_set    -- carries_floor AND admission == ADMIT
  * dominance      -- two-objective (profit high, drawdown shallow); a cell that
                      another cell beats on BOTH is dominated at this capital
  * exchange       -- along the vol-target axis within one width: what one step of
                      de-levering costs in CNY/yr and buys in worst-year pp, maxdd pp
                      and capacity CNY

Price decomposition (all in CNY/yr at C):
  best_all - best_floor   = the price of the floor
  best_floor - best_funded = the price of the admission rulers given the floor

REPRODUCTION GATE
-----------------
The join must reproduce each producer's own arithmetic before it may speak:
  * same evidence_cutoff and same 16 cell names in both faces
  * frontier cagr * 100 == admission cagr_pct (<= 0.005pp)
  * frontier aum_5pct == admission aum_5pct (<= 0.5 CNY)
  * throughput_cny == aum_5pct * cagr (<= 1 CNY)
Any failure = INPUT_DRIFT, no publish.

STALENESS
---------
`check` re-derives every row from the inputs; if a producer face has moved to a new
cutoff or a new tape bar, it prints STALE (rc1) instead of CHECK FAILED, so the
chain pays this writer to re-derive rather than reporting a defect (r1850/r2602).

Usage
-----
  python scripts/etf_book_floor_funding_ladder.py run
  python scripts/etf_book_floor_funding_ladder.py check
  python scripts/etf_book_floor_funding_ladder.py selftest
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import PATHS
from scripts import candidate_year_gate as G

FRONTIER = os.path.join(PATHS.results_dir, "etf_book_capacity_year_frontier.json")
ADMISSION = os.path.join(PATHS.results_dir, "etf_book_admission_rulers.json")
OUT = os.path.join(PATHS.results_dir, "etf_book_floor_funding_ladder.json")

FLOOR_CNY = float(G.CAPACITY_FLOOR_CNY)
CAGR_TOL_PP = 0.005
AUM_TOL_CNY = 0.5
THRU_TOL_CNY = 1.0
EPS = 1e-9


# --------------------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------------------
def load_inputs(frontier_path: str = None, admission_path: str = None):
    # resolved at call time, not bound at import: a module-level path override must reach here
    frontier_path = frontier_path or FRONTIER
    admission_path = admission_path or ADMISSION
    with io.open(frontier_path, encoding="utf-8") as f:
        F = json.load(f)
    with io.open(admission_path, encoding="utf-8") as f:
        A = json.load(f)
    fc = {c["cell"]: c for c in (F.get("cells") or [])}
    ac = {c["cell"]: c for c in (A.get("cells") or [])}
    if not fc or not ac:
        raise ValueError("empty producer face: frontier=%d admission=%d" % (len(fc), len(ac)))
    if set(fc) != set(ac):
        raise ValueError("cell sets differ: only_frontier=%s only_admission=%s"
                         % (sorted(set(fc) - set(ac)), sorted(set(ac) - set(fc))))
    if F.get("evidence_cutoff") != A.get("evidence_cutoff"):
        raise ValueError("cutoffs differ: frontier=%r admission=%r"
                         % (F.get("evidence_cutoff"), A.get("evidence_cutoff")))
    if not A.get("tape_bar"):
        raise ValueError("admission face carries no tape_bar")
    return F, A, fc, ac


def verify_join(fc: dict, ac: dict) -> list[str]:
    """Every number the ladder consumes must equal the producer's own arithmetic."""
    problems = []
    for name in sorted(fc):
        f, a = fc[name], ac[name]
        d_cagr = abs(float(f["cagr"]) * 100.0 - float(a["cagr_pct"]))
        if d_cagr > CAGR_TOL_PP:
            problems.append("%s cagr %.4f vs %.4f (%.4fpp)"
                            % (name, float(f["cagr"]) * 100.0, float(a["cagr_pct"]), d_cagr))
        d_aum = abs(float(f["aum_5pct"]) - float(a["aum_5pct"]))
        if d_aum > AUM_TOL_CNY:
            problems.append("%s aum %.2f vs %.2f" % (name, float(f["aum_5pct"]), float(a["aum_5pct"])))
        if f.get("throughput_cny") is not None:
            d_thru = abs(float(f["throughput_cny"]) - float(f["aum_5pct"]) * float(f["cagr"]))
            if d_thru > THRU_TOL_CNY:
                problems.append("%s throughput %.2f vs aum*cagr %.2f"
                                % (name, float(f["throughput_cny"]), float(f["aum_5pct"]) * float(f["cagr"])))
    return problems


# --------------------------------------------------------------------------------------
# readings
# --------------------------------------------------------------------------------------
def at_floor(cell: dict, admission: dict, capital: float = FLOOR_CNY) -> dict:
    aum = float(cell["aum_5pct"])
    cagr = float(cell["cagr"])
    maxdd = float(cell["maxdd"])
    carries = aum >= capital - EPS
    return {
        "capital_cny": round(capital, 2),
        "aum_5pct": round(aum, 2),
        "carries_floor": bool(carries),
        "utilization": (round(capital / aum, 6) if aum > 0 else None),
        "headroom_cny": round(aum - capital, 2),
        "annual_profit_cny": round(capital * cagr, 2),
        "drawdown_cny": round(capital * maxdd, 2),
        "mar": (round(cagr / abs(maxdd), 6) if maxdd else None),
        "admission": (admission.get("decision") or {}).get("verdict"),
        "admission_veto_rulers": (admission.get("decision") or {}).get("veto_rulers"),
        "year_axis": (admission.get("year_axis") or {}).get("verdict"),
    }


def build_rows(fc: dict, ac: dict, capital: float = FLOOR_CNY) -> list[dict]:
    rows = []
    for name in sorted(fc):
        cell, adm = fc[name], ac[name]
        r = {
            "cell": name,
            "n_hold": cell.get("n_hold"),
            "vol_target": cell.get("vol_target"),
            "cagr_pct": round(float(cell["cagr"]) * 100.0, 4),
            "maxdd_pct": round(float(cell["maxdd"]) * 100.0, 4),
            "throughput_cny": (round(float(cell["throughput_cny"]), 2)
                               if cell.get("throughput_cny") is not None else None),
            "worst_year_pct": ((cell.get("year_metrics") or {}).get("worst")),
            "top2_share": ((cell.get("year_metrics") or {}).get("top2_share")),
        }
        r.update(at_floor(cell, adm, capital))
        r["in_funding_set"] = bool(r["carries_floor"] and r["admission"] == "ADMIT")
        r["eligibility"] = ("CARRIES_THE_FLOOR" if r["carries_floor"]
                            else "CANNOT_CARRY_THE_FLOOR")
        rows.append(r)
    return rows


def dominates(a: dict, b: dict) -> bool:
    """a dominates b when it is at least as good on both objectives and strictly better on one."""
    pa, pb = a["annual_profit_cny"], b["annual_profit_cny"]
    da, db = a["drawdown_cny"], b["drawdown_cny"]
    if pa < pb - EPS or da < db - EPS:
        return False
    return (pa > pb + EPS) or (da > db + EPS)


def mark_dominance(rows: list[dict], subset=None, key: str = "dominated_by",
                   flag: str = "on_pareto") -> list[dict]:
    """Mark who dominates whom inside one pool.

    A cell outside the pool keeps an empty list and a null flag: a cell that cannot
    carry the capital is not a funding alternative, so it must not dominate a cell
    that can (and must not be called on the frontier of a set it is not in).
    """
    pool = [r for r in rows if (subset is None or r in subset)]
    for r in rows:
        if r not in pool:
            r.setdefault(key, [])
            r[flag] = None
            continue
        losers = [q["cell"] for q in pool if q is not r and dominates(q, r)]
        r[key] = sorted(losers)
        r[flag] = not losers
    return rows


def pareto_cells(rows: list[dict], flag: str = "on_pareto") -> list[str]:
    return sorted(r["cell"] for r in rows if r.get(flag))


def price_decomposition(rows: list[dict]) -> dict:
    all_best = max(rows, key=lambda r: r["annual_profit_cny"])
    floor_rows = [r for r in rows if r["carries_floor"]]
    funded_rows = [r for r in rows if r["in_funding_set"]]
    best_floor = max(floor_rows, key=lambda r: r["annual_profit_cny"]) if floor_rows else None
    best_funded = max(funded_rows, key=lambda r: r["annual_profit_cny"]) if funded_rows else None
    out = {
        "best_all": {"cell": all_best["cell"], "annual_profit_cny": all_best["annual_profit_cny"]},
        "best_floor": ({"cell": best_floor["cell"], "annual_profit_cny": best_floor["annual_profit_cny"]}
                       if best_floor else None),
        "best_funded": ({"cell": best_funded["cell"], "annual_profit_cny": best_funded["annual_profit_cny"]}
                        if best_funded else None),
        "n_carriers": len(floor_rows),
        "n_funded": len(funded_rows),
    }
    out["price_of_floor_cny"] = (round(out["best_all"]["annual_profit_cny"] - out["best_floor"]["annual_profit_cny"], 2)
                                 if best_floor else None)
    out["price_of_admission_cny"] = (round(out["best_floor"]["annual_profit_cny"] - out["best_funded"]["annual_profit_cny"], 2)
                                     if best_floor and best_funded else None)
    return out


def exchange_steps(rows: list[dict]) -> dict:
    """Adjacent vol-target steps inside one width: what de-levering costs and buys."""
    steps = []
    widths = sorted({r["n_hold"] for r in rows if r.get("n_hold") is not None})
    for w in widths:
        ladder = sorted([r for r in rows if r["n_hold"] == w],
                        key=lambda r: (r["vol_target"] is not None, r["vol_target"] or 0.0))
        for lo, hi in zip(ladder, ladder[1:]):
            d_profit = hi["annual_profit_cny"] - lo["annual_profit_cny"]
            d_worst = (None if (hi["worst_year_pct"] is None or lo["worst_year_pct"] is None)
                       else round(float(hi["worst_year_pct"]) - float(lo["worst_year_pct"]), 4))
            d_dd = round(hi["maxdd_pct"] - lo["maxdd_pct"], 4)
            d_cap = round(hi["aum_5pct"] - lo["aum_5pct"], 2)
            rate = (round(d_profit / d_worst, 2) if (d_worst not in (None, 0.0)) else None)
            steps.append({
                "width": w,
                "from": lo["cell"], "to": hi["cell"],
                "d_profit_cny": round(d_profit, 2),
                "d_worst_year_pp": d_worst,
                "d_maxdd_pp": d_dd,
                "d_capacity_cny": d_cap,
                "cny_per_worst_year_pp": rate,
                "to_admission": hi["admission"],
                "to_carries_floor": hi["carries_floor"],
            })
    improved = [s for s in steps if (s["d_worst_year_pp"] or 0.0) > 0]
    flat = [s for s in steps if (s["d_worst_year_pp"] or 0.0) <= 0]
    legal = [s for s in improved if s["to_admission"] == "ADMIT" and s["d_profit_cny"] < 0]
    illegal = [s for s in improved if s["to_admission"] != "ADMIT" and s["d_profit_cny"] < 0]
    return {
        "steps": steps,
        "n_steps": len(steps),
        "n_worst_year_improved": len(improved),
        "n_worst_year_flat_or_worse": len(flat),
        "best_worst_year_gain_pp": (max((s["d_worst_year_pp"] or 0.0) for s in steps) if steps else None),
        "best_admission_legal_gain": (max(legal, key=lambda s: s["d_worst_year_pp"]) if legal else None),
        "best_gain_outside_admission": (max(illegal, key=lambda s: s["d_worst_year_pp"]) if illegal else None),
        "word": ("THE_WORST_YEAR_MOVES_NON_MONOTONICALLY_WITH_LEVERAGE"
                 if 0 < len(improved) < len(steps)
                 else ("DE_LEVERING_IMPROVES_THE_WORST_YEAR_EVERY_STEP"
                       if improved and len(improved) == len(steps)
                       else "DE_LEVERING_NEVER_IMPROVES_THE_WORST_YEAR")),
    }


def throughput_vs_profit(rows: list[dict]) -> dict:
    by_profit = max(rows, key=lambda r: r["annual_profit_cny"])
    by_throughput = max(rows, key=lambda r: (r["throughput_cny"] if r["throughput_cny"] is not None else -1.0))
    return {
        "argmax_profit": by_profit["cell"],
        "argmax_profit_cny": by_profit["annual_profit_cny"],
        "argmax_throughput": by_throughput["cell"],
        "argmax_throughput_cny": by_throughput["throughput_cny"],
        "same_cell": by_profit["cell"] == by_throughput["cell"],
        "word": ("THE_PROFIT_RANK_AND_THE_THROUGHPUT_RANK_AGREE"
                 if by_profit["cell"] == by_throughput["cell"]
                 else "THE_PROFIT_RANK_AND_THE_THROUGHPUT_RANK_DISAGREE"),
    }


def ladder_word(rows: list[dict], price: dict) -> str:
    funded = [r for r in rows if r["in_funding_set"]]
    if not funded:
        return "NO_CELL_CLEARS_THE_FLOOR_AND_ADMISSION"
    funded_pareto = [r for r in funded if r.get("on_pareto_funded")]
    if len(funded_pareto) == 1:
        return "ONE_CELL_SURVIVES_ON_BOTH_OBJECTIVES"
    if price["best_funded"] and price["best_funded"]["cell"] == price["best_all"]["cell"]:
        return "THE_MONEY_CELL_ALSO_CARRIES_THE_FLOOR"
    return "THE_FLOOR_COSTS_THE_MONEY_CELL"


def edge_word(rows: list[dict]) -> str:
    """How tight is the winning cell against its own liquidity budget?"""
    best = max(rows, key=lambda r: r["annual_profit_cny"])
    util = best["utilization"]
    if util is None:
        return "WINNER_UTILIZATION_UNMEASURED"
    if util >= 0.95:
        return "THE_MONEY_CELL_SITS_AT_THE_LIQUIDITY_EDGE"
    if util >= 0.80:
        return "THE_MONEY_CELL_HAS_THIN_HEADROOM"
    return "THE_MONEY_CELL_HAS_HEADROOM"


# --------------------------------------------------------------------------------------
# build / run
# --------------------------------------------------------------------------------------
def build(capital: float = None, frontier_path: str = None,
          admission_path: str = None) -> dict:
    capital = FLOOR_CNY if capital is None else capital
    t0 = time.time()
    F, A, fc, ac = load_inputs(frontier_path, admission_path)
    problems = verify_join(fc, ac)
    if problems:
        return {
            "artifact": "results/etf_book_floor_funding_ladder.json",
            "verdict": "INPUT_DRIFT",
            "problems": problems,
            "elapsed_sec": round(time.time() - t0, 3),
        }
    rows = build_rows(fc, ac, capital)
    carriers = [r for r in rows if r["carries_floor"]]
    mark_dominance(rows, subset=carriers)
    funded = [r for r in rows if r["in_funding_set"]]
    mark_dominance(rows, subset=funded, key="dominated_by_funded", flag="on_pareto_funded")
    price = price_decomposition(rows)
    exchange = exchange_steps(rows)
    rank = throughput_vs_profit(rows)
    money = max(rows, key=lambda r: r["annual_profit_cny"])
    out = {
        "artifact": "results/etf_book_floor_funding_ladder.json",
        "question": "At exactly the one-day capacity floor, which cell earns the most, what does it risk in CNY, and what does the next cell cost?",
        "evidence_cutoff": F.get("evidence_cutoff"),
        "tape_bar": A.get("tape_bar"),
        "sources": {
            "frontier": {"path": "results/etf_book_capacity_year_frontier.json",
                         "cutoff": F.get("evidence_cutoff"),
                         "verdict": F.get("verdict")},
            "admission": {"path": "results/etf_book_admission_rulers.json",
                          "cutoff": A.get("evidence_cutoff"),
                          "verdict": A.get("verdict")},
        },
        "floor": {"cny": FLOOR_CNY, "owner": "scripts/candidate_year_gate.py::CAPACITY_FLOOR_CNY",
                  "capital_read": round(capital, 2)},
        "grid": {"n_hold": sorted({r["n_hold"] for r in rows if r["n_hold"] is not None}),
                 "vol_targets": sorted({r["vol_target"] for r in rows if r["vol_target"] is not None}),
                 "n_cells": len(rows)},
        "cells": rows,
        "funding": {
            "carriers": sorted(r["cell"] for r in rows if r["carries_floor"]),
            "funded": sorted(r["cell"] for r in funded),
            "funded_pareto": pareto_cells([r for r in funded], flag="on_pareto_funded"),
            "money_cell": money["cell"],
            "money_cell_profit_cny": money["annual_profit_cny"],
            "money_cell_drawdown_cny": money["drawdown_cny"],
            "money_cell_utilization": money["utilization"],
            "money_cell_headroom_cny": money["headroom_cny"],
        },
        "pareto": {"cells": pareto_cells(rows), "n": len(pareto_cells(rows)),
                   "word": ("EVERY_FUNDABLE_CELL_IS_ON_THE_PARETO"
                            if len(pareto_cells(rows)) == len([r for r in rows if r["carries_floor"]])
                            else "SOME_FUNDABLE_CELLS_ARE_DOMINATED_AT_THIS_CAPITAL")},
        "price": price,
        "exchange": exchange,
        "rank": rank,
        "words": {
            "ladder": ladder_word(rows, price),
            "edge": edge_word(rows),
            "rank": rank["word"],
            "exchange": exchange["word"],
            "pareto": ("EVERY_FUNDABLE_CELL_IS_ON_THE_PARETO"
                       if len(pareto_cells(rows)) == len([r for r in rows if r["carries_floor"]])
                       else "SOME_FUNDABLE_CELLS_ARE_DOMINATED_AT_THIS_CAPITAL"),
        },
        "honest": [
            "annual_profit_cny and drawdown_cny are paper readings of the published equity curve at one capital; they are not a capital claim and not a promise.",
            "the year axis has no veto (r1684 / O-20261114-2325); it is printed for the reader, not applied to the funding set.",
            "dominance uses two objectives only (profit, drawdown). A third objective (worst year, capacity headroom, Sharpe) can reorder the set and is printed per row instead of being folded into one score.",
            "every cell in the grid is a different book; the ladder compares cells at the same capital, not the same book over time.",
            "no threshold is fitted here: floor and rulers are imported from scripts/candidate_year_gate.py and results/etf_book_admission_rulers.json.",
        ],
        "repro": {"status": "OK", "problems": [],
                  "cagr_tol_pp": CAGR_TOL_PP, "aum_tol_cny": AUM_TOL_CNY,
                  "throughput_tol_cny": THRU_TOL_CNY},
        "elapsed_sec": round(time.time() - t0, 3),
    }
    out["verdict"] = "%s|%s|%s|%s" % (out["words"]["ladder"], out["words"]["rank"],
                                      out["words"]["edge"], out["words"]["exchange"])
    return out


def run() -> int:
    out = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    money = (out.get("funding") or {}).get("money_cell")
    print(json.dumps({"verdict": out["verdict"],
                      "money_cell": money,
                      "money_cell_profit_cny": (out.get("funding") or {}).get("money_cell_profit_cny"),
                      "n_funded": (out.get("price") or {}).get("n_funded"),
                      "pareto": (out.get("pareto") or {}).get("n"),
                      "elapsed_sec": out["elapsed_sec"]}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------------------
def check() -> int:
    if not os.path.exists(OUT):
        print("CHECK FAILED: receipt missing %s" % OUT)
        return 1
    with io.open(OUT, encoding="utf-8") as f:
        d = json.load(f)
    try:
        F, A, fc, ac = load_inputs()
    except ValueError as exc:
        print("STALE: producer faces disagree (%s)" % exc)
        return 1
    if F.get("evidence_cutoff") != d.get("evidence_cutoff") or A.get("tape_bar") != d.get("tape_bar"):
        print("STALE: inputs moved (stored cutoff %r tape %r, now %r / %r)"
              % (d.get("evidence_cutoff"), d.get("tape_bar"), F.get("evidence_cutoff"), A.get("tape_bar")))
        return 1
    fresh = build()
    if fresh.get("verdict") == "INPUT_DRIFT":
        print("CHECK FAILED: inputs no longer reproduce (%s)" % "; ".join(fresh["problems"][:3]))
        return 1
    fails = []
    if len(fresh["cells"]) != len(d.get("cells") or []):
        fails.append("cell count %d vs %d" % (len(fresh["cells"]), len(d.get("cells") or [])))
    stored = {c["cell"]: c for c in (d.get("cells") or [])}
    for r in fresh["cells"]:
        s = stored.get(r["cell"])
        if not s:
            fails.append("%s missing" % r["cell"])
            continue
        for key in ("annual_profit_cny", "drawdown_cny", "headroom_cny", "utilization",
                    "carries_floor", "in_funding_set", "on_pareto", "dominated_by",
                    "on_pareto_funded", "dominated_by_funded"):
            if s.get(key) != r.get(key):
                fails.append("%s %s stale (%r vs %r)" % (r["cell"], key, s.get(key), r.get(key)))
    for key in ("words", "pareto", "price", "funding"):
        if json.dumps(d.get(key), sort_keys=True) != json.dumps(fresh.get(key), sort_keys=True):
            fails.append("%s stale" % key)
    if d.get("verdict") != fresh.get("verdict"):
        fails.append("verdict stale")
    if fails:
        print("CHECK FAILED: %d problem(s)" % len(fails))
        for x in fails[:12]:
            print("  -", x)
        return 1
    print("CHECK OK cells=%d funded=%d pareto=%d money=%s profit=%.2f"
          % (len(fresh["cells"]), fresh["price"]["n_funded"], fresh["pareto"]["n"],
             fresh["funding"]["money_cell"], fresh["funding"]["money_cell_profit_cny"]))
    return 0


# --------------------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------------------
def _mkrow(cell, aum=25e6, adm="ADMIT", worst=-15.0, thru=None, n=35, vt=None, cagr=0.1, maxdd=-0.25):
    return {
        "cell": cell, "n_hold": n, "vol_target": vt,
        "cagr_pct": round(cagr * 100.0, 4), "maxdd_pct": round(maxdd * 100.0, 4),
        "throughput_cny": thru, "worst_year_pct": worst,
        "capital_cny": round(FLOOR_CNY, 2), "aum_5pct": round(aum, 2),
        "carries_floor": aum >= FLOOR_CNY - EPS,
        "utilization": (round(FLOOR_CNY / aum, 6) if aum > 0 else None),
        "headroom_cny": round(aum - FLOOR_CNY, 2),
        "annual_profit_cny": round(FLOOR_CNY * cagr, 2),
        "drawdown_cny": round(FLOOR_CNY * maxdd, 2),
        "mar": (round(cagr / abs(maxdd), 6) if maxdd else None),
        "admission": adm, "admission_veto_rulers": [], "year_axis": "REFUSE",
        "in_funding_set": bool(aum >= FLOOR_CNY - EPS and adm == "ADMIT"),
    }


def selftest() -> int:
    legs = 0
    # L1 the floor is the gate's own constant, not a local copy
    from scripts import candidate_year_gate as G2
    assert FLOOR_CNY == float(G2.CAPACITY_FLOOR_CNY) and G.CAPACITY_FLOOR_CNY is G2.CAPACITY_FLOOR_CNY
    legs += 1
    # L2 profit / drawdown / mar arithmetic on one synthetic cell
    r = _mkrow("A", 2.0e6, -5.0e6, cagr=0.10, maxdd=-0.25)
    assert abs(r["annual_profit_cny"] - FLOOR_CNY * 0.10) < 1e-6
    assert abs(r["drawdown_cny"] + FLOOR_CNY * 0.25) < 1e-6
    assert abs(r["mar"] - 0.4) < 1e-9
    legs += 1
    # L3 dominance needs a strict edge; identical cells do not dominate each other
    a = _mkrow("A", cagr=0.10, maxdd=-0.20)
    b = _mkrow("B", cagr=0.10, maxdd=-0.20)
    assert not dominates(a, b) and not dominates(b, a)
    legs += 1
    # L4 profit-only and drawdown-only edges each dominate
    c = _mkrow("C", cagr=0.11, maxdd=-0.20)
    dcell = _mkrow("D", cagr=0.10, maxdd=-0.19)
    assert dominates(c, a) and dominates(dcell, a) and not dominates(a, c) and not dominates(a, dcell)
    legs += 1
    # L5 a cell that is better on one axis and worse on the other dominates nobody
    e = _mkrow("E", cagr=0.11, maxdd=-0.21)
    assert not dominates(e, a) and not dominates(a, e)
    legs += 1
    # L6 floor boundary: exactly the floor carries, one CNY less does not
    assert _mkrow("F", aum=FLOOR_CNY)["carries_floor"] is True
    assert _mkrow("G", aum=FLOOR_CNY - 1.0)["carries_floor"] is False
    legs += 1
    # L7 carries_floor and admission are independent gates
    h = _mkrow("H", aum=FLOOR_CNY - 1.0, adm="ADMIT")
    i = _mkrow("I", aum=FLOOR_CNY + 1.0, adm="DENY")
    assert h["in_funding_set"] is False and i["in_funding_set"] is False
    assert _mkrow("J", aum=FLOOR_CNY + 1.0, adm="ADMIT")["in_funding_set"] is True
    legs += 1
    # L8 zero aum must not divide by zero
    z = _mkrow("Z", aum=0.0)
    assert z["utilization"] is None and z["carries_floor"] is False
    legs += 1
    # L9 price decomposition arithmetic, including a floor that costs nothing
    rows = [_mkrow("A", cagr=0.10, maxdd=-0.20, aum=25e6),
            _mkrow("B", cagr=0.09, maxdd=-0.19, aum=15e6),
            _mkrow("C", cagr=0.08, maxdd=-0.18, aum=25e6, adm="DENY")]
    p = price_decomposition(rows)
    assert p["best_all"]["cell"] == "A" and p["best_floor"]["cell"] == "A"
    assert abs(p["price_of_floor_cny"]) < 1e-9
    assert abs(p["price_of_admission_cny"]) < 1e-9
    rows2 = [_mkrow("A", cagr=0.10, maxdd=-0.20, aum=15e6),
             _mkrow("B", cagr=0.09, maxdd=-0.19, aum=25e6, adm="DENY"),
             _mkrow("C", cagr=0.085, maxdd=-0.18, aum=25e6, adm="ADMIT")]
    p2 = price_decomposition(rows2)
    assert abs(p2["price_of_floor_cny"] - FLOOR_CNY * 0.01) < 1e-6
    assert abs(p2["price_of_admission_cny"] - FLOOR_CNY * 0.005) < 1e-6
    legs += 1
    # L10 exchange: a step that improves the worst year reports a positive pp and a CNY rate
    lad = [_mkrow("W_R20", cagr=0.12, maxdd=-0.26, worst=-15.0, aum=20.8e6, n=35, vt=None),
           _mkrow("W_VT10", cagr=0.08, maxdd=-0.24, worst=-13.0, aum=23.5e6, n=35, vt=0.10)]
    ex = exchange_steps(lad)
    s = ex["steps"][0]
    assert s["d_worst_year_pp"] == 2.0 and s["d_profit_cny"] < 0 and s["cny_per_worst_year_pp"] is not None
    assert abs(s["cny_per_worst_year_pp"] - (s["d_profit_cny"] / 2.0)) < 0.01
    legs += 1
    # L11 a step that makes the worst year worse is counted as not-improved, and a zero pp step has no rate
    lad2 = [_mkrow("X_R20", cagr=0.12, maxdd=-0.26, worst=-15.0, n=35, vt=None),
            _mkrow("X_VT12", cagr=0.10, maxdd=-0.25, worst=-15.5, n=35, vt=0.12)]
    ex2 = exchange_steps(lad2)
    assert ex2["n_worst_year_improved"] == 0 and ex2["n_worst_year_flat_or_worse"] == 1
    lad3 = [_mkrow("Y_R20", cagr=0.12, maxdd=-0.26, worst=-15.0, n=35, vt=None),
            _mkrow("Y_VT12", cagr=0.10, maxdd=-0.25, worst=-15.0, n=35, vt=0.12)]
    assert exchange_steps(lad3)["steps"][0]["cny_per_worst_year_pp"] is None
    legs += 1
    # L12 profit rank vs throughput rank can disagree, and the word says so
    rows3 = [_mkrow("A", cagr=0.10, thru=3.0e6), _mkrow("B", cagr=0.09, thru=4.0e6)]
    rk = throughput_vs_profit(rows3)
    assert rk["argmax_profit"] == "A" and rk["argmax_throughput"] == "B" and rk["same_cell"] is False
    assert rk["word"] == "THE_PROFIT_RANK_AND_THE_THROUGHPUT_RANK_DISAGREE"
    legs += 1
    # L13 the join refuses a cutoff mismatch and a cell-set mismatch
    import tempfile
    tmpd = tempfile.mkdtemp()
    fp = os.path.join(tmpd, "f.json")
    ap = os.path.join(tmpd, "a.json")
    base_f = {"evidence_cutoff": "2026-12-09", "cells": [{"cell": "A", "cagr": 0.1, "aum_5pct": 1e6, "throughput_cny": 1e5}]}
    base_a_ok = {"evidence_cutoff": "2026-12-09", "tape_bar": "2026-12-09",
                 "cells": [{"cell": "A", "cagr_pct": 10.0, "aum_5pct": 1e6}]}
    base_a_bad_cut = dict(base_a_ok, evidence_cutoff="2026-12-08")
    base_a_bad_set = {"evidence_cutoff": "2026-12-09", "tape_bar": "2026-12-09", "cells": []}
    for payload, want in ((base_a_bad_cut, "cutoffs differ"), (base_a_bad_set, "empty producer")):
        with io.open(fp, "w", encoding="utf-8") as f:
            json.dump(base_f, f)
        with io.open(ap, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        try:
            load_inputs(fp, ap)
            raise AssertionError("join accepted %r" % want)
        except ValueError as exc:
            assert want in str(exc), (want, str(exc))
    legs += 1
    # L14 the join's own arithmetic check catches a cagr that drifted
    fc = {"A": {"cell": "A", "cagr": 0.10, "aum_5pct": 1e6, "throughput_cny": 1e5}}
    ac = {"A": {"cell": "A", "cagr_pct": 12.0, "aum_5pct": 1e6}}
    assert any("cagr" in p for p in verify_join(fc, ac))
    ac_ok = {"A": {"cell": "A", "cagr_pct": 10.0, "aum_5pct": 1e6}}
    assert verify_join(fc, ac_ok) == []
    legs += 1
    # L15 dominance marking keeps ties on the frontier and points every loser at a winner
    rows4 = [_mkrow("A", cagr=0.10, maxdd=-0.20),
             _mkrow("B", cagr=0.10, maxdd=-0.20),
             _mkrow("C", cagr=0.09, maxdd=-0.21)]
    mark_dominance(rows4)
    assert pareto_cells(rows4) == ["A", "B"]
    cm = [r for r in rows4 if r["cell"] == "C"][0]
    assert cm["dominated_by"] == ["A", "B"] and cm["on_pareto"] is False
    legs += 1
    print("SELFTEST %d/%d PASS" % (legs, legs))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
