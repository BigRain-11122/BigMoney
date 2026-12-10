"""Split the ETF book's capital across parameter cells -- and ask whether capacity adds.

Question (r2692): at 30M the single-cell quote left one cell and 1.68M/yr. The obvious
next move is "buy several cells instead of one". This face asks whether that move buys
capacity at all, and if not, what does.

Three readings, all off published faces (no new backtest, no new threshold):
  blind_stack   -- treat the 16 cells as independent sleeves, fill them by CAGR until the
                   wallet is spent (caps additive). This is the arithmetic upper bound the
                   split story sells; it is NOT investable as drawn.
  shared_pool   -- every cell of one book draws on the same name universe, and aum_5pct is
                   defined as the capital at which the *thinnest* name hits 5% ADV. Two
                   cells on the same names spend that budget twice, so the book's capacity
                   is the widest single cell, not the sum.
  book_count    -- what it actually takes to seat C: ceil(C / widest ADMIT cell). A second
                   book must be a different (low-correlation) book, not another parameter
                   cell of this one.

Inputs are consumed as published: results/etf_book_capacity_year_frontier.json (cagr,
aum_5pct, maxdd per cell) and results/etf_book_admission_rulers.json (S1/A1/K1 verdicts).
The join is checked cell-by-cell (cagr <= 0.005pp, aum <= 0.5 CNY); a mismatch is
INPUT_DRIFT and nothing is published.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTIER = os.path.join(ROOT, "results", "etf_book_capacity_year_frontier.json")
RULERS = os.path.join(ROOT, "results", "etf_book_admission_rulers.json")
OUT = os.path.join(ROOT, "results", "etf_book_split_capacity_alloc.json")

FLOOR_CNY = 20_000_000.0            # published floor (r2686/r2690), imported not re-derived
CAPITALS = [10_000_000, 20_000_000, 30_000_000, 50_000_000, 100_000_000]
CAGR_FLOORS = [12.0, 10.0, 8.0, 7.0]  # "how much can one book carry if I refuse to drop under X%"

CAGR_TOL_PP = 0.005   # CELL join tolerance on cagr, in percentage points
AUM_TOL_CNY = 0.5     # CELL join tolerance on aum_5pct, in CNY


def _load(path, encoding="utf-8"):
    with open(path, encoding=encoding) as fh:
        return json.load(fh)


def admitted_cells(frontier, rulers):
    """Join the two published faces on cell id; return (cells, drift) with ADMIT flag."""
    fr = {c["cell"]: c for c in frontier["cells"]}
    ru = {c["cell"]: c for c in rulers["cells"]}
    missing = sorted(set(fr) ^ set(ru))
    cells = []
    drift = []
    for name in sorted(fr):
        if name not in ru:
            continue
        f, r = fr[name], ru[name]
        cagr_pct = f["cagr"] * 100.0
        if abs(cagr_pct - r["cagr_pct"]) > CAGR_TOL_PP:
            drift.append({"cell": name, "field": "cagr_pct",
                          "frontier": round(cagr_pct, 6), "rulers": r["cagr_pct"]})
        if abs(f["aum_5pct"] - r["aum_5pct"]) > AUM_TOL_CNY:
            drift.append({"cell": name, "field": "aum_5pct",
                          "frontier": f["aum_5pct"], "rulers": r["aum_5pct"]})
        verdict = (r.get("decision") or {}).get("verdict")
        cells.append({
            "cell": name,
            "n_hold": f["n_hold"],
            "vol_target": f["vol_target"],
            "cagr_pct": cagr_pct,
            "sharpe": f["sharpe"],
            "maxdd_pct": f["maxdd"] * 100.0,
            "cap_5pct_cny": f["aum_5pct"],
            "cap_1pct_cny": f["aum_1pct"],
            "admit": verdict == "ADMIT",
            "decision": verdict,
            "veto_rulers": (r.get("decision") or {}).get("veto_rulers") or [],
            "year_verdict": r.get("year_axis"),
        })
    return cells, {"missing_in_one_face": missing, "drift": drift}


def greedy_fill(cells, capital):
    """Fill by CAGR descending. With a linear objective and one cap per sleeve this
    greedy order is the LP optimum (no coupling between sleeves in this reading)."""
    wallet = float(capital)
    picks = []
    for c in sorted(cells, key=lambda x: (-x["cagr_pct"], -x["cap_5pct_cny"], x["cell"])):
        if wallet <= 0:
            break
        take = min(wallet, c["cap_5pct_cny"])
        if take <= 0:
            continue
        picks.append({"cell": c["cell"], "cagr_pct": round(c["cagr_pct"], 4),
                      "money_cny": round(take, 2),
                      "cap_5pct_cny": round(c["cap_5pct_cny"], 2),
                      "fill_pct_of_cap": round(100.0 * take / c["cap_5pct_cny"], 4)})
        wallet -= take
    spent = sum(p["money_cny"] for p in picks)
    profit = sum(p["money_cny"] * p["cagr_pct"] / 100.0 for p in picks)
    return {"picks": picks, "n_cells": len(picks), "spent_cny": round(spent, 2),
            "cash_left_cny": round(capital - spent, 2),
            "annual_profit_cny": round(profit, 2),
            "weighted_cagr_pct": round(100.0 * profit / spent, 6) if spent else 0.0}


def widest(cells, cagr_floor_pct=None):
    pool = [c for c in cells if cagr_floor_pct is None or c["cagr_pct"] >= cagr_floor_pct]
    if not pool:
        return None
    return max(pool, key=lambda c: (c["cap_5pct_cny"], c["cagr_pct"]))


def seat_single(cells, capital, cagr_floor_pct=None):
    """One book, one cell.

    The single-cell answer to "seat this wallet in one sleeve" is: the fastest cell that
    actually holds the wallet; if no cell holds it, the widest cell (money past the cap
    cannot be deployed). The widest-cell question is a different one and lives in
    `widest()` -- it drives the book count, not this quote.
    """
    pool = [c for c in cells if cagr_floor_pct is None or c["cagr_pct"] >= cagr_floor_pct]
    if not pool:
        return None
    fit = [c for c in pool if c["cap_5pct_cny"] >= float(capital) - 0.5]
    if fit:
        cell = max(fit, key=lambda c: (c["cagr_pct"], c["cap_5pct_cny"], c["cell"]))
    else:
        cell = max(pool, key=lambda c: (c["cap_5pct_cny"], c["cagr_pct"]))
    deployable = min(float(capital), cell["cap_5pct_cny"])
    return {"cell": cell["cell"], "cagr_pct": round(cell["cagr_pct"], 4),
            "cap_5pct_cny": round(cell["cap_5pct_cny"], 2),
            "deployable_cny": round(deployable, 2),
            "cash_left_cny": round(capital - deployable, 2),
            "annual_profit_cny": round(deployable * cell["cagr_pct"] / 100.0, 2),
            "fits": deployable >= capital - 0.5}


def books_needed(capital, cap):
    if cap is None or cap <= 0:
        return None
    return int(math.ceil(float(capital) / cap - 1e-12))


def build(frontier=None, rulers=None, capitals=None, cagr_floors=None):
    frontier = frontier if frontier is not None else _load(FRONTIER)
    rulers = rulers if rulers is not None else _load(RULERS)
    capitals = capitals if capitals is not None else CAPITALS
    cagr_floors = cagr_floors if cagr_floors is not None else CAGR_FLOORS

    cells, join = admitted_cells(frontier, rulers)
    admit = [c for c in cells if c["admit"]]
    deny = [c for c in cells if not c["admit"]]

    if join["drift"] or join["missing_in_one_face"]:
        return {"artifact": "etf_book_split_capacity_alloc", "status": "INPUT_DRIFT",
                "join": join, "evidence_cutoff": frontier.get("evidence_cutoff"),
                "verdict": "NOTHING_PUBLISHED_INPUTS_DISAGREE"}

    widest_admit = widest(admit)
    widest_any = widest(cells)
    sum_admit = sum(c["cap_5pct_cny"] for c in admit)

    ladder = []
    for floor in cagr_floors:
        cell = widest(admit, floor)
        if cell is None:
            ladder.append({"cagr_floor_pct": floor, "cell": None,
                           "why": "no ADMIT cell meets this CAGR floor"})
            continue
        ladder.append({
            "cagr_floor_pct": floor,
            "cell": cell["cell"],
            "cagr_pct": round(cell["cagr_pct"], 4),
            "cap_5pct_cny": round(cell["cap_5pct_cny"], 2),
            "books_for_30m": books_needed(30_000_000, cell["cap_5pct_cny"]),
            "books_for_100m": books_needed(100_000_000, cell["cap_5pct_cny"]),
        })

    levels = []
    for cap in capitals:
        blind = greedy_fill(admit, cap)
        single = seat_single(admit, cap)
        levels.append({
            "capital_cny": float(cap),
            "blind_stack": blind,
            "single_best_admit_cell": single,
            "split_premium_cny": (None if single is None else
                                  round(blind["annual_profit_cny"] - single["annual_profit_cny"], 2)),
            "books_needed_at_admit_max": books_needed(cap, widest_admit["cap_5pct_cny"])
            if widest_admit else None,
            "fits_one_book_at_admit_max": (widest_admit is not None
                                           and cap <= widest_admit["cap_5pct_cny"] + 0.5),
            "fits_one_book_at_any_cell": (widest_any is not None
                                          and cap <= widest_any["cap_5pct_cny"] + 0.5),
        })

    if widest_admit is None:
        split_word = "NO_ADMISSIBLE_CELL"
    elif sum_admit > 1.5 * widest_admit["cap_5pct_cny"]:
        split_word = "SPLIT_CAPACITY_IS_BOOK_BOUND"
    else:
        split_word = "SPLIT_AND_SINGLE_AGREE"

    return {
        "artifact": "etf_book_split_capacity_alloc",
        "question": ("Split the money across parameter cells of the same book -- does capacity "
                     "add? If not, how many independent books does each wallet need?"),
        "evidence_cutoff": frontier.get("evidence_cutoff"),
        "tape_bar": rulers.get("tape_bar"),
        "floor_cny": FLOOR_CNY,
        "rules": {
            "admissible": "decision.verdict == 'ADMIT' (S1 oos_sharpe, A1 cagr after cost, K1 1% ADV)",
            "cap_ruler": "aum_5pct per cell = the capital at which the thinnest name reaches 5% ADV",
            "shared_pool": ("all cells of this book draw on the same name universe; the 5% ADV "
                            "budget is per name, so caps do not add"),
            "blind_stack": ("caps treated as additive, filled by CAGR descending -- an upper bound "
                            "that is NOT investable as drawn (reference only)"),
            "book_count": "ceil(wallet / widest admissible cell)",
        },
        "cells_seen": len(cells),
        "admit_cells": len(admit),
        "deny_cells": len(deny),
        "deny_examples": [{"cell": c["cell"], "cagr_pct": round(c["cagr_pct"], 4),
                           "cap_5pct_cny": round(c["cap_5pct_cny"], 2),
                           "veto_rulers": c["veto_rulers"]} for c in
                          sorted(deny, key=lambda c: -c["cap_5pct_cny"])[:6]],
        "capacity": {
            "widest_admit_cell": widest_admit["cell"] if widest_admit else None,
            "widest_admit_cagr_pct": round(widest_admit["cagr_pct"], 4) if widest_admit else None,
            "widest_admit_cap_cny": round(widest_admit["cap_5pct_cny"], 2) if widest_admit else None,
            "widest_any_cell": widest_any["cell"] if widest_any else None,
            "widest_any_cagr_pct": round(widest_any["cagr_pct"], 4) if widest_any else None,
            "widest_any_cap_cny": round(widest_any["cap_5pct_cny"], 2) if widest_any else None,
            "sum_admit_cap_cny": round(sum_admit, 2),
            "sum_over_widest_ratio": (round(sum_admit / widest_admit["cap_5pct_cny"], 4)
                                      if widest_admit else None),
        },
        "book_ladder": ladder,
        "levels": levels,
        "verdict": split_word,
        "honest": [
            "The blind stack is an arithmetic upper bound; its cells share names so the 5% ADV "
            "budget would be spent twice. It is printed to price the story, not to recommend it.",
            "Name-level overlap between cells is not measured here; the shared-pool reading is the "
            "conservative pole of the interval [widest cell, sum of cells]. Measuring the overlap "
            "needs each cell's holding list, which these published faces do not carry.",
            "aum_5pct is the 5% ADV ruler; the 1% ADV ruler (K1) is roughly 20x tighter and is "
            "reported per cell as cap_1pct_cny but not used for the wallet table.",
            "Readings are paper, not a capacity or return promise.",
        ],
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


# ---------------------------------------------------------------- selftest

def _synth(cell, cagr_pct, cap, admit=True, n=30):
    return {"cell": cell, "n_hold": n, "vol_target": 0.0, "cagr_pct": cagr_pct,
            "sharpe": 1.0, "maxdd_pct": -20.0, "cap_5pct_cny": cap, "cap_1pct_cny": cap / 5.0,
            "admit": admit, "decision": "ADMIT" if admit else "DENY",
            "veto_rulers": [] if admit else ["A1_cagr_after_cost"], "year_verdict": None}


def selftest():
    ok, fails = 0, []

    def check(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(f"{name} {detail}")

    # 1 greedy fills the thinner-but-faster sleeve first, then the rest
    cells = [_synth("A", 10.0, 10.0), _synth("B", 5.0, 20.0)]
    g = greedy_fill(cells, 15.0)
    check("L1_fill_order", [p["cell"] for p in g["picks"]] == ["A", "B"], g["picks"])
    check("L2_fill_amount", abs(g["picks"][1]["money_cny"] - 5.0) < 1e-9, g)
    check("L3_fill_profit", abs(g["annual_profit_cny"] - 1.25) < 1e-9, g)
    check("L4_fill_cash", abs(g["cash_left_cny"]) < 1e-9, g)

    # 2 wallet smaller than one cap -> single sleeve, no split
    g = greedy_fill(cells, 8.0)
    check("L5_single_when_small", g["n_cells"] == 1 and abs(g["spent_cny"] - 8.0) < 1e-9, g)

    # 3 wallet above every cap -> cash left reported, never negative
    g = greedy_fill(cells, 100.0)
    check("L6_cash_left", abs(g["cash_left_cny"] - 70.0) < 1e-9, g)
    check("L7_spent_cap_sum", abs(g["spent_cny"] - 30.0) < 1e-9, g)

    # 4 widest honours the CAGR floor
    cells = [_synth("wide_slow", 6.0, 40.0), _synth("narrow_fast", 12.0, 10.0)]
    check("L8_widest_any", widest(cells)["cell"] == "wide_slow")
    check("L9_widest_floor", widest(cells, 10.0)["cell"] == "narrow_fast")
    check("L10_floor_unreachable", widest(cells, 15.0) is None)

    # 5 deny cells never enter the stack
    cells = [_synth("ok", 8.0, 10.0), _synth("deny", 30.0, 50.0, admit=False)]
    g = greedy_fill([c for c in cells if c["admit"]], 60.0)
    check("L11_deny_excluded", [p["cell"] for p in g["picks"]] == ["ok"], g["picks"])

    # 6 books needed rounds up and never divides by zero
    check("L12_books_exact", books_needed(60.0, 20.0) == 3)
    check("L13_books_just_over", books_needed(20.0001, 20.0) == 2)
    check("L14_books_zero_cap", books_needed(10.0, 0.0) is None)

    # 7 seat_single reports the un-invested remainder honestly
    cells = [_synth("cap20", 10.0, 20.0)]
    s = seat_single(cells, 50.0)
    check("L15_seat_partial", abs(s["deployable_cny"] - 20.0) < 1e-9 and not s["fits"], s)
    check("L16_seat_cash", abs(s["cash_left_cny"] - 30.0) < 1e-9, s)
    check("L17_seat_profit", abs(s["annual_profit_cny"] - 2.0) < 1e-9, s)

    # 8 join drift is caught on both fields
    fr = {"evidence_cutoff": "2026-12-09", "cells": [
        {"cell": "X", "n_hold": 30, "vol_target": 0.0, "cagr": 0.10, "sharpe": 1.0,
         "maxdd": -0.2, "aum_5pct": 1_000_000.0, "aum_1pct": 200_000.0}]}
    ru = {"tape_bar": "2026-12-09", "cells": [
        {"cell": "X", "cagr_pct": 10.0, "aum_5pct": 1_000_000.0,
         "decision": {"verdict": "ADMIT", "veto_rulers": []}}]}
    cells, join = admitted_cells(fr, ru)
    check("L18_join_clean", not join["drift"] and cells[0]["admit"], join)
    ru_bad = json.loads(json.dumps(ru))
    ru_bad["cells"][0]["cagr_pct"] = 10.6
    _, join = admitted_cells(fr, ru_bad)
    check("L19_join_cagr_drift", any(d["field"] == "cagr_pct" for d in join["drift"]), join)
    ru_bad = json.loads(json.dumps(ru))
    ru_bad["cells"][0]["aum_5pct"] = 1_000_500.0
    _, join = admitted_cells(fr, ru_bad)
    check("L20_join_aum_drift", any(d["field"] == "aum_5pct" for d in join["drift"]), join)

    # 9 drift blocks publication
    res = build(frontier=fr, rulers=ru_bad)
    check("L21_drift_blocks", res.get("status") == "INPUT_DRIFT", res.get("status"))

    # 10 verdict flips with the ratio of sum-caps to widest cap
    fr = {"evidence_cutoff": "2026-12-09", "cells": [
        {"cell": "a", "n_hold": 30, "vol_target": 0.0, "cagr": 0.10, "sharpe": 1.0,
         "maxdd": -0.2, "aum_5pct": 10.0, "aum_1pct": 2.0},
        {"cell": "b", "n_hold": 40, "vol_target": 0.0, "cagr": 0.09, "sharpe": 1.0,
         "maxdd": -0.2, "aum_5pct": 10.0, "aum_1pct": 2.0}]}
    ru = {"tape_bar": "2026-12-09", "cells": [
        {"cell": "a", "cagr_pct": 10.0, "aum_5pct": 10.0,
         "decision": {"verdict": "ADMIT", "veto_rulers": []}},
        {"cell": "b", "cagr_pct": 9.0, "aum_5pct": 10.0,
         "decision": {"verdict": "ADMIT", "veto_rulers": []}}]}
    res = build(frontier=fr, rulers=ru, capitals=[15.0], cagr_floors=[8.0])
    check("L22_verdict_book_bound", res["verdict"] == "SPLIT_CAPACITY_IS_BOOK_BOUND", res["verdict"])
    check("L23_split_premium", abs(res["levels"][0]["split_premium_cny"] - 0.45) < 1e-9,
          res["levels"][0])
    check("L24_books_at_two_books", res["levels"][0]["books_needed_at_admit_max"] == 2,
          res["levels"][0])

    # 11 no ADMIT cell at all -> nothing to seat
    ru_none = json.loads(json.dumps(ru))
    for c in ru_none["cells"]:
        c["decision"]["verdict"] = "DENY"
    res = build(frontier=fr, rulers=ru_none, capitals=[15.0], cagr_floors=[8.0])
    check("L25_no_admit_cell", res.get("status") != "INPUT_DRIFT" and
          (res["levels"][0]["single_best_admit_cell"] is None
           or res["levels"][0]["single_best_admit_cell"] is None), res["levels"][0])
    check("L26_no_admit_ladder", res["book_ladder"][0]["cell"] is None, res["book_ladder"][0])

    # 12 weighted cagr of the stack equals profit/spent
    g = greedy_fill([_synth("p", 10.0, 10.0), _synth("q", 6.0, 10.0)], 20.0)
    check("L27_weighted_cagr", abs(g["weighted_cagr_pct"] - 8.0) < 1e-9, g)

    total = ok + len(fails)
    print(f"SELFTEST {ok}/{total}")
    for f in fails:
        print("  FAIL", f)
    return 0 if not fails else 1


# ---------------------------------------------------------------- check / run

def check(artifact=None, frontier=None, rulers=None):
    art = artifact if artifact is not None else _load(OUT)
    fr = frontier if frontier is not None else _load(FRONTIER)
    ru = rulers if rulers is not None else _load(RULERS)
    cells, join = admitted_cells(fr, ru)
    admit = [c for c in cells if c["admit"]]
    bad = []

    if join["drift"] or join["missing_in_one_face"]:
        bad.append({"why": "inputs disagree on join", "join": join})

    if art.get("evidence_cutoff") != fr.get("evidence_cutoff"):
        bad.append({"why": "STALE: cutoff moved",
                    "artifact": art.get("evidence_cutoff"), "input": fr.get("evidence_cutoff")})

    widest_admit = widest(admit)
    for lv in art.get("levels") or []:
        cap = lv["capital_cny"]
        blind = greedy_fill(admit, cap)
        if abs(blind["annual_profit_cny"] - lv["blind_stack"]["annual_profit_cny"]) > 1.0:
            bad.append({"why": "blind profit drift", "capital": cap,
                        "artifact": lv["blind_stack"]["annual_profit_cny"],
                        "recomputed": blind["annual_profit_cny"]})
        if abs(blind["spent_cny"] - lv["blind_stack"]["spent_cny"]) > 0.5:
            bad.append({"why": "blind spent drift", "capital": cap})
        if widest_admit is not None:
            s = seat_single(admit, cap)
            a = lv["single_best_admit_cell"]
            if s["cell"] != a["cell"]:
                bad.append({"why": "widest admit cell moved", "capital": cap,
                            "artifact": a["cell"], "recomputed": s["cell"]})
            if abs(s["annual_profit_cny"] - a["annual_profit_cny"]) > 0.5:
                bad.append({"why": "single profit drift", "capital": cap})

    if widest_admit is not None:
        capface = art.get("capacity") or {}
        if capface.get("widest_admit_cell") != widest_admit["cell"]:
            bad.append({"why": "capacity face widest moved"})

    if bad:
        print(json.dumps({"status": "CHECK_FAILED", "issues": bad[:8]}, ensure_ascii=False, indent=1))
        return 1
    print(f"CHECK OK cells={art.get('cells_seen')} admit={art.get('admit_cells')} "
          f"verdict={art.get('verdict')} widest_admit_cap="
          f"{(art.get('capacity') or {}).get('widest_admit_cap_cny')}")
    return 0


def run(frontier=None, rulers=None):
    t0 = time.time()
    res = build(frontier, rulers)
    if res.get("status") == "INPUT_DRIFT":
        print(json.dumps({"status": "INPUT_DRIFT", "join": res["join"]},
                         ensure_ascii=False, indent=1))
        return 1
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    cap = res["capacity"]
    print(f"WROTE {os.path.relpath(OUT, ROOT)} cells={res['cells_seen']} "
          f"admit={res['admit_cells']} verdict={res['verdict']}")
    print(f"  widest ADMIT cell={cap['widest_admit_cell']} "
          f"{cap['widest_admit_cap_cny']/1e4:.1f}万 @ {cap['widest_admit_cagr_pct']:.2f}%  "
          f"sum_admit={cap['sum_admit_cap_cny']/1e4:.1f}万 x{cap['sum_over_widest_ratio']:.2f}")
    for lv in res["levels"]:
        b, s = lv["blind_stack"], lv["single_best_admit_cell"]
        print(f"  {lv['capital_cny']/1e4:>7.0f}万  blind={b['annual_profit_cny']/1e4:>9.1f}万"
              f"({b['n_cells']}格)  single_best={s['annual_profit_cny']/1e4:>9.1f}万"
              f" [{s['cell']}]  split_premium={lv['split_premium_cny']/1e4:>8.1f}万"
              f"  books@ADMIT_max={lv['books_needed_at_admit_max']}")
    for row in res["book_ladder"]:
        if row.get("cell"):
            print(f"  CAGR>={row['cagr_floor_pct']:.0f}% -> {row['cell']} "
                  f"{row['cap_5pct_cny']/1e4:.1f}万 @ {row['cagr_pct']:.2f}%  "
                  f"books for 3000万={row['books_for_30m']}  1亿={row['books_for_100m']}")
    res["elapsed_sec"] = round(time.time() - t0, 2)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
