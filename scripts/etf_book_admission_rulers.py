#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Does the book get in, or is it merely described? The three veto rulers vs the year axis.

WHY THIS FACE EXISTS
--------------------
r2686 and r2687 printed REFUSE on all sixteen (width x vol-target) cells and a
reader could not tell whether the book had been *refused admission* or merely
*described*.  r1684/O-20261114-2325 already demoted the four year checks
(Y1..Y4) to DIAGNOSTICS with no veto, because this repo's own studies showed
those rulers cannot see the next year; the veto-bearing readings are

    S1  out-of-sample Sharpe from 2024-01-01  >= 0.70
    A1  CAGR after cost                       >= 6.0%
    K1  one day's own order at the 1M lens    <= 1% of the weakest slot's ADV

and nobody had run those three on the same sixteen cells.  r2688 left the exact
pointer: "run the live veto rulers S1/A1/K1 on the same 16 cells so both verdicts
appear side by side instead of the reader picking one."

WHAT THIS FACE IS
-----------------
One table, sixteen rows, each carrying BOTH verdicts computed by the frozen
functions themselves:

  * decision   -> scripts.candidate_year_gate.decision_block (S1/A1/K1; imported)
  * year_axis  -> scripts.candidate_year_gate.year_checks/verdict (imported)
                  priced on the same capacity reading r2687 published

It adds no threshold, changes no weight, gate, cost or capital claim.  The
engine paths are the frontier's own: base cells on etf_walkforward_capacity
.run_book (with recorded trades), de-levered cells on the same module's
`run_vt` (i.e. etf_robust_pf.open_to_open_equity with the vol_target overlay).

K1 DETAILS (the only reading this face has to construct itself)
---------------------------------------------------------------
* The veto reading is TODAY'S TAPE, exactly as
  etf_book_phase_admission.live_picks does it: the book's last score row, the
  last 20 bars of amount.  The tape bar is printed on every cell
  (`tape_bar`) so "today" is field-borne instead of implied (r2475).
* `k1_history` re-reads the SAME ruler at every rebalance date of the engine
  grid, using as-of 20-bar medians (a rolling median never sees a future bar).
  It is a DIAGNOSTIC: it says whether today's tape is a typical day, not
  whether K1 passes.  A day is "what would have been asked" on that date -- the
  book it asks about is today's, so it is a tape-quality reading, not a
  backtest.
* The 10M capital lens is printed beside the 1M veto lens by decision_block
  itself; the veto is the 1M lens (a gate that can never open is not a gate).

VERDICT RULES (frozen here, before the numbers were read; re-emitted in the receipt)
-----------------------------------------------------------------------------------
  per cell, ruler verdict      = decision_block(...)["verdict"]   ADMIT/DENY/INSUFFICIENT
  per cell, year verdict       = year_checks/verdict               (same as r2687)
  per cell, axes               = AGREE_PASS                 both ADMIT
                                 RULERS_ADMIT_YEAR_DOES_NOT  ruler ADMIT, year not
                                 YEAR_ADMITS_RULERS_DO_NOT   year ADMIT, ruler not
                                 AGREE_NOT_PASS              neither ADMIT
  grid ruler verdict           = ALL_CELLS_ADMIT_UNDER_THE_THREE_RULERS
                                 | NO_CELL_ADMITS_UNDER_THE_THREE_RULERS
                                 | RULERS_CANNOT_PRICE_THE_GRID   (all INSUFFICIENT)
                                 | THE_RULERS_SPLIT_THE_GRID
  grid axes word               = THE_YEAR_AXIS_IS_NOT_THE_ADMISSION_AXIS
                                 | THE_TWO_AXES_AGREE
                                 | THE_TWO_AXES_DISAGREE_ON_SOME_CELLS
  tape word                    = TODAYS_TAPE_IS_TYPICAL_OR_BETTER_ON_EVERY_CELL (all pctile >= .5)
                                 | TODAYS_TAPE_IS_A_LUCKY_DAY_ON_SOME_CELLS     (any pctile < .10)
                                 | TODAYS_TAPE_SITS_INSIDE_THE_HISTORICAL_RANGE
                                 | TAPE_PERCENTILE_UNMEASURED_ON_SOME_CELL
  INPUT_DRIFT overrides the grid verdict when the reproduction gate fails while the
  frontier receipt has the SAME evidence_cutoff (a moved panel is not drift: then
  the gate reports NOT_APPLICABLE_PANEL_MOVED and publishes).

Usage
-----
  python scripts/etf_book_admission_rulers.py run
  python scripts/etf_book_admission_rulers.py check
  python scripts/etf_book_admission_rulers.py selftest
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
from config import PATHS
from scripts import candidate_year_gate as G
from etf_book_capacity_year_frontier import (CELLS, REBAL, cap_from_books,
                                            cap_from_trades, cell_name, run_vt)
from etf_book_width_year_gate import year_rows

OUT = os.path.join(PATHS.results_dir, "etf_book_admission_rulers.json")
FRONTIER = os.path.join(PATHS.results_dir, "etf_book_capacity_year_frontier.json")

# the veto lens is the gate's own, imported rather than retyped
K1_CAPITAL_CNY = float(G.GATE_CAPITALS_CNY[0][0])
ADV_WINDOW = 20
REPRO_CAGR_TOL = 0.005     # same tolerance r2686/r2687 used for "the same book"
REPRO_CAP_TOL = 0.02


# ---------------------------------------------------------------------------------------
# K1 readings
# ---------------------------------------------------------------------------------------
def adv20_panel(amt: pd.DataFrame) -> pd.DataFrame:
    """20-bar trailing median turnover, computed once; a rolling median is as-of by construction."""
    return amt.rolling(ADV_WINDOW, min_periods=1).median()


def needs_cny(n_hold: int, capital: float = K1_CAPITAL_CNY) -> float:
    """Weakest slot's ADV a book must clear so 1M/n_hold stays inside 1% of it."""
    return float(capital) / float(n_hold) / float(G.GATE_IMPACT_MAX)


def tape_k1(score: pd.DataFrame, adv20: pd.DataFrame, n_hold: int) -> dict:
    """Today's tape: the names the book would buy now and the weakest slot's ADV."""
    last = score.index[-1]
    row = score.loc[last].dropna()
    need = needs_cny(n_hold)
    if len(row) < n_hold:
        return {"tape_bar": str(pd.Timestamp(last).date()), "picks": int(len(row)),
                "advs_n": 0, "weakest_name": None, "weakest_adv_cny": None,
                "k1_need_cny": round(need, 4), "k1_margin": None,
                "why": "not enough names on the tape row"}
    picks = list(row.nlargest(n_hold).index)
    advs = {}
    for sym in picks:
        if sym in adv20.columns:
            v = float(adv20.at[last, sym])
            if np.isfinite(v) and v > 0:
                advs[sym] = v
    weak = min(advs.values()) if advs else None
    return {"tape_bar": str(pd.Timestamp(last).date()), "picks": int(len(picks)),
            "advs_n": int(len(advs)),
            "weakest_name": (min(advs, key=advs.get) if advs else None),
            "weakest_adv_cny": None if weak is None else float(weak),
            "k1_need_cny": round(need, 4),
            "k1_margin": (None if (weak is None or need <= 0)
                          else round(float(weak) / need, 4))}


def k1_history(close: pd.DataFrame, openp: pd.DataFrame, amt: pd.DataFrame,
               score: pd.DataFrame, n_hold: int, adv20: pd.DataFrame) -> dict:
    """The same ruler asked at every engine rebalance date, with as-of medians.

    Diagnostic only: the book it asks about is TODAY'S book (today's score row),
    so this is a tape-quality reading -- "on that day, would today's book have
    needed more than the tape offered?" -- not a backtest of past books.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    masked = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(W.START)]
    need = needs_cny(n_hold)
    margins = []
    for i in range(0, max(len(dates) - 1, 0), REBAL):
        d = dates[i]
        s = masked.loc[d].dropna()
        if len(s) < n_hold:
            continue
        picks = list(s.nlargest(n_hold).index)
        advs = []
        for sym in picks:
            if sym in adv20.columns:
                v = float(adv20.at[d, sym])
                if np.isfinite(v) and v > 0:
                    advs.append(v)
        # a day where any held name has no readable turnover is not measurable:
        # skipping it is honest, filling it with the readable names is not
        if len(advs) < n_hold:
            continue
        margins.append(min(advs) / need)
    if not margins:
        return {"dates": 0, "p10": None, "p50": None, "min": None, "max": None,
                "binds_dates": None, "margins": [], "why": "no measurable rebalance date"}
    m = np.array(margins, dtype=float)
    return {"dates": int(len(m)),
            "p10": round(float(np.percentile(m, 10)), 4),
            "p50": round(float(np.percentile(m, 50)), 4),
            "min": round(float(m.min()), 4),
            "max": round(float(m.max()), 4),
            # a ruler that never binds is a ruler nobody has tested; count the days it did
            "binds_dates": int((m < 1.0).sum()),
            "margins": [float(x) for x in m]}


def percentile_of(value, arr) -> float | None:
    """Share of `arr` at or below `value` (ties counted in), or None if unmeasurable."""
    if value is None or arr is None or len(arr) == 0:
        return None
    a = np.sort(np.asarray(arr, dtype=float))
    if not np.isfinite(a).any():
        return None
    return round(float(np.searchsorted(a, float(value), side="right")) / float(len(a)), 4)


# ---------------------------------------------------------------------------------------
# frozen words
# ---------------------------------------------------------------------------------------
def axes_word(ruler_verdict: str, year_verdict: str) -> str:
    r_ok = ruler_verdict == "ADMIT"
    y_ok = year_verdict == "ADMIT"
    if r_ok and y_ok:
        return "AGREE_PASS"
    if r_ok and not y_ok:
        return "RULERS_ADMIT_YEAR_DOES_NOT"
    if (not r_ok) and y_ok:
        return "YEAR_ADMITS_RULERS_DO_NOT"
    return "AGREE_NOT_PASS"


def grid_verdict(rows: list[dict]) -> str:
    vs = [r["decision"]["verdict"] for r in rows]
    if not vs:
        return "RULERS_CANNOT_PRICE_THE_GRID"
    if all(v == "ADMIT" for v in vs):
        return "ALL_CELLS_ADMIT_UNDER_THE_THREE_RULERS"
    if all(v == "DENY" for v in vs):
        return "NO_CELL_ADMITS_UNDER_THE_THREE_RULERS"
    if all(v == "INSUFFICIENT" for v in vs):
        return "RULERS_CANNOT_PRICE_THE_GRID"
    return "THE_RULERS_SPLIT_THE_GRID"


def axes_grid_word(rows: list[dict]) -> str:
    ws = [r["axes"] for r in rows]
    if not ws:
        return "THE_TWO_AXES_DISAGREE_ON_SOME_CELLS"
    if all(w == "RULERS_ADMIT_YEAR_DOES_NOT" for w in ws):
        return "THE_YEAR_AXIS_IS_NOT_THE_ADMISSION_AXIS"
    if all(w in ("AGREE_PASS", "AGREE_NOT_PASS") for w in ws):
        return "THE_TWO_AXES_AGREE"
    return "THE_TWO_AXES_DISAGREE_ON_SOME_CELLS"


def floor_and_admission(rows: list[dict], floor: float | None = None) -> dict:
    """Which cells hold the frozen capacity floor AND the three rulers -- a reading, not a claim.

    The floor is r1414's (imported); the admission is decision_block's.  Both must already be
    on the row; nothing is recomputed here, so a disagreement means one of the two producers
    moved under this face.
    """
    fl = float(G.CAPACITY_FLOOR_CNY if floor is None else floor)
    cells = [r for r in rows
             if (r.get("aum_5pct") or 0.0) >= fl
             and r["decision"]["verdict"] == "ADMIT"]
    best = max(cells, key=lambda r: r["cagr_pct"]) if cells else None
    return {"floor_cny": fl,
            "cells": [r["cell"] for r in cells],
            "n_cells": len(cells),
            "best_cagr_cell": None if best is None else best["cell"],
            "best_cagr_pct": None if best is None else best["cagr_pct"],
            "note": ("cells that clear the frozen 20M one-day floor at 5% ADV and pass "
                     "S1/A1/K1 on today's tape; no capital claim is made by this face")}


def k1_binds_word(rows: list[dict]) -> str:
    """Did the 1M lens ever bind on this tape history? An untested gate is not a gate."""
    bs = [r["k1_history"].get("binds_dates") for r in rows]
    if not bs or any(b is None for b in bs):
        return "K1_BIND_HISTORY_UNMEASURED_ON_SOME_CELL"
    if all(b == 0 for b in bs):
        return "K1_NEVER_BINDS_ON_THIS_TAPE_HISTORY"
    return "K1_BINDS_ON_N_HISTORICAL_DATES"


def tape_word(rows: list[dict]) -> str:
    ps = [r["k1_history"].get("today_percentile") for r in rows]
    if not ps or any(p is None for p in ps):
        return "TAPE_PERCENTILE_UNMEASURED_ON_SOME_CELL"
    if all(p >= 0.5 for p in ps):
        return "TODAYS_TAPE_IS_TYPICAL_OR_BETTER_ON_EVERY_CELL"
    if any(p < 0.10 for p in ps):
        return "TODAYS_TAPE_IS_A_LUCKY_DAY_ON_SOME_CELLS"
    return "TODAYS_TAPE_SITS_INSIDE_THE_HISTORICAL_RANGE"


# ---------------------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------------------
def build() -> dict:
    t0 = time.time()
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    adv20 = adv20_panel(amt[cols])
    cutoff = str(close.index[-1].date())
    print("universe %d bars %d flips %d cutoff %s %.0fs"
          % (len(cols), len(close.index), n_flip, cutoff, time.time() - t0), flush=True)

    rows = []
    for (n, vt) in CELLS:
        cell = cell_name(n, vt)
        if vt is None:
            ser, trades = W.run_book(close[cols], openp[cols], amt[cols], score,
                                     REBAL, n, record_trades=True)
            aum5 = cap_from_trades(trades, amt[cols], 0.05)
        else:
            ser, _turn, books, _diag = run_vt(close[cols], openp[cols], amt[cols],
                                             score, n, vt)
            aum5 = cap_from_books(books, amt[cols], 0.05)

        m = A.stats2(ser, cell)
        cagr_pct = None if m.get("cagr") is None else round(float(m["cagr"]) * 100.0, 4)
        osr = G.oos_sharpe(ser)
        tape = tape_k1(score, adv20, n)
        dec = G.decision_block(osr, cagr_pct, tape["weakest_adv_cny"], n)
        yrs = year_rows(ser, last_year=int(ser.index[-1].year))
        y = G.year_checks(yrs, aum5)
        yv = G.verdict(y)
        khist = k1_history(close[cols], openp[cols], amt[cols], score, n, adv20)
        margins = khist.pop("margins")
        khist["today_percentile"] = percentile_of(tape["k1_margin"], margins)
        row = {
            "cell": cell,
            "n_hold": n,
            "vol_target": vt,
            "cagr_pct": cagr_pct,
            "oos_sharpe": osr,
            "aum_5pct": aum5,
            "tape": tape,
            "k1_history": khist,
            "decision": dec,
            "year_axis": {"verdict": yv, "checks": y["checks"],
                          "year_metrics": y["metrics"]},
            "axes": axes_word(dec["verdict"], yv),
        }
        rows.append(row)
        print(json.dumps({"cell": cell, "ruler": dec["verdict"],
                          "failed": dec["failed_checks"], "year": yv,
                          "axes": row["axes"], "k1_margin": tape["k1_margin"],
                          "k1_pctile": khist["today_percentile"]},
                         ensure_ascii=False), flush=True)

    # reproduction gate against the r2687 frontier receipt
    repro = {"frontier": os.path.basename(FRONTIER), "cells": {},
             "cagr_tol": REPRO_CAGR_TOL, "cap_tol": REPRO_CAP_TOL}
    ok, matched = True, None
    if os.path.exists(FRONTIER):
        with io.open(FRONTIER, encoding="utf-8") as f:
            pf = json.load(f)
        pub = {c["cell"]: c for c in pf.get("cells", [])}
        matched = pf.get("evidence_cutoff") == cutoff
        repro["cutoff_frontier"] = pf.get("evidence_cutoff")
        repro["cutoff_this_run"] = cutoff
        repro["cutoff_matched"] = matched
        for row in rows:
            p = pub.get(row["cell"]) or {}
            if not p:
                repro["cells"][row["cell"]] = {"reproduced": False, "why": "missing published row"}
                ok = False
                continue
            # the frontier publishes cagr as a DECIMAL; this receipt carries percent
            dc = abs((row["cagr_pct"] / 100.0) - float(p["cagr"])) / max(abs(float(p["cagr"])), 1e-9)
            da = abs(row["aum_5pct"] - p["aum_5pct"]) / max(p["aum_5pct"], 1e-9)
            dv = p.get("gate_verdict") == row["year_axis"]["verdict"]
            good = dc <= REPRO_CAGR_TOL and da <= REPRO_CAP_TOL and dv
            repro["cells"][row["cell"]] = {"cagr_rel_drift": round(dc, 6),
                                           "aum_rel_drift": round(da, 6),
                                           "year_verdict_matches": bool(dv),
                                           "reproduced": good}
            ok = ok and good
    else:
        repro["why"] = "frontier receipt absent; nothing to reproduce against"
        matched, ok = False, False

    if matched is True and not ok:
        status = "FAILED"
    elif matched is None:
        status = "ABSENT"
    elif matched:
        status = "PASSED"
    else:
        status = "NOT_APPLICABLE_PANEL_MOVED"
    repro["status"] = status
    repro["reproduced"] = ok

    out = {
        "artifact": "etf_book_admission_rulers",
        "question": ("r2686/r2687 printed REFUSE on the year axis for all 16 cells; "
                     "the live veto rulers (S1/A1/K1) were never asked on the same grid, "
                     "so a reader could not tell refused from described"),
        "evidence_cutoff": cutoff,
        "tape_bar": str(pd.Timestamp(score.index[-1]).date()),
        "rulers_imported": {
            "module": "scripts/candidate_year_gate.py",
            "oos_sharpe_min": G.GATE_OOS_SHARPE_MIN,
            "oos_start": G.GATE_OOS_START,
            "cagr_min_pct": G.GATE_CAGR_MIN_PCT,
            "impact_max_pct_of_adv": G.GATE_IMPACT_MAX * 100.0,
            "k1_veto_capital_cny": K1_CAPITAL_CNY,
            "disclosed_lenses": [t for _c, t in G.GATE_CAPITALS_CNY],
            "year_diagnostics_no_veto": ["Y1_positive_years_share", "Y2_median_positive",
                                         "Y3_worst_year", "Y4_top2_share"],
        },
        "grid": {"n_hold": sorted({n for n, _ in CELLS}),
                 "vol_targets": sorted({vt for _, vt in CELLS if vt is not None}),
                 "rebal": REBAL, "cells": len(CELLS)},
        "k1_recipe": ("today's tape = last score row + last 20 bars of amount, the same "
                      "recipe as etf_book_phase_admission.live_picks; history = the same "
                      "ruler asked at every engine rebalance date with as-of rolling medians"),
        "cells": rows,
        "repro": repro,
        "grid_verdict": grid_verdict(rows),
        "axes_grid_word": axes_grid_word(rows),
        "tape_word": tape_word(rows),
        "k1_binds_word": k1_binds_word(rows),
        "floor_and_admission": floor_and_admission(rows),
        "flips_repaired": n_flip,
        "honest": [
            "K1 is a reading of today's tape; the history column says where today sits in "
            "the tape distribution, it does not re-decide the gate",
            "the year axis is printed as a DIAGNOSTIC because r1684 demoted it; this face "
            "does not reinstate it and does not retire it",
            "no weight, gate line, cost or capital claim is changed; the 10M lens is "
            "disclosed by decision_block and is not a veto",
            "cagr here is on total capital (the engine's own equity), same caliber as r2687",
        ],
        "elapsed_sec": round(time.time() - t0, 1),
    }
    if repro["status"] == "FAILED":
        out["verdict"] = "INPUT_DRIFT"
        out["why"] = ("same evidence_cutoff as the frontier receipt but the cells do not "
                      "reproduce; nothing here can be read as the same book")
    else:
        out["verdict"] = out["grid_verdict"]
    return out


def run() -> int:
    out = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    print(json.dumps({"verdict": out["verdict"],
                      "axes_grid_word": out["axes_grid_word"],
                      "tape_word": out["tape_word"],
                      "k1_binds_word": out["k1_binds_word"],
                      "repro": out["repro"]["status"],
                      "elapsed_sec": out["elapsed_sec"]}, ensure_ascii=False))
    print("saved", OUT)
    return 0


# ---------------------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------------------
def check() -> int:
    if not os.path.exists(OUT):
        print("CHECK FAILED: receipt missing", OUT)
        return 1
    with io.open(OUT, encoding="utf-8") as f:
        d = json.load(f)
    rows = d.get("cells") or []
    fails = []
    if len(rows) != 16:
        fails.append("cells=%d not 16" % len(rows))
    # every stored word must be the one its own row set produces
    if grid_verdict(rows) != d.get("grid_verdict"):
        fails.append("grid_verdict stale")
    if axes_grid_word(rows) != d.get("axes_grid_word"):
        fails.append("axes_grid_word stale")
    if tape_word(rows) != d.get("tape_word"):
        fails.append("tape_word stale")
    if k1_binds_word(rows) != d.get("k1_binds_word"):
        fails.append("k1_binds_word stale")
    fa = floor_and_admission(rows)
    st = d.get("floor_and_admission") or {}
    if st.get("cells") != fa["cells"] or st.get("n_cells") != fa["n_cells"]:
        fails.append("floor_and_admission stale")
    if abs(float(st.get("floor_cny") or 0.0) - float(G.CAPACITY_FLOOR_CNY)) > 1e-9:
        fails.append("floor_and_admission floor moved")
    for r in rows:
        if axes_word(r["decision"]["verdict"], r["year_axis"]["verdict"]) != r["axes"]:
            fails.append("%s axes stale" % r["cell"])
        # K1 arithmetic must be the ruler's own
        need = needs_cny(r["n_hold"])
        if abs(r["tape"]["k1_need_cny"] - need) > 1e-3:
            fails.append("%s k1_need drift" % r["cell"])
        mt = r["tape"]["k1_margin"]
        wt = r["tape"]["weakest_adv_cny"]
        if mt is not None and wt is not None:
            if abs(mt - round(float(wt) / need, 4)) > 1e-4:
                fails.append("%s k1_margin arithmetic" % r["cell"])
        # the veto lens may not silently become the 10M lens
        ks = (r["decision"]["reads"]["capacity_by_capital"] or {}).get("1M") or {}
        if ks and ks.get("within_1pct") != r["decision"]["checks"]["K1_capacity_1pct_adv"]:
            fails.append("%s K1 lens mismatch" % r["cell"])
    # the gate's frozen constants must still be the ones priced into this receipt
    imp = d.get("rulers_imported") or {}
    if imp.get("oos_sharpe_min") != G.GATE_OOS_SHARPE_MIN:
        fails.append("GATE_OOS_SHARPE_MIN moved (%s vs %s)"
                     % (imp.get("oos_sharpe_min"), G.GATE_OOS_SHARPE_MIN))
    if imp.get("cagr_min_pct") != G.GATE_CAGR_MIN_PCT:
        fails.append("GATE_CAGR_MIN_PCT moved")
    if imp.get("impact_max_pct_of_adv") != G.GATE_IMPACT_MAX * 100.0:
        fails.append("GATE_IMPACT_MAX moved")
    if abs(float(imp.get("k1_veto_capital_cny") or 0) - K1_CAPITAL_CNY) > 1e-9:
        fails.append("k1 veto capital moved")
    if not d.get("evidence_cutoff"):
        fails.append("evidence_cutoff missing")
    if fails:
        print("CHECK FAILED:", "; ".join(fails))
        return 1
    print("CHECK OK cells=%d grid=%s axes=%s tape=%s k1=%s repro=%s"
          % (len(rows), d["grid_verdict"], d["axes_grid_word"], d["tape_word"],
             d["k1_binds_word"], d["repro"]["status"]))
    return 0


# ---------------------------------------------------------------------------------------
# selftest (synthetic, seconds; no panel, no engine)
# ---------------------------------------------------------------------------------------
def selftest() -> int:
    legs = 0
    # L1 the ruler block is the gate's own function object, not a local copy
    from scripts import candidate_year_gate as G2
    assert G.decision_block is G2.decision_block and G.year_checks is G2.year_checks
    legs += 1
    # L2 the engine paths and the cell names are the frontier's objects, not copies
    import etf_book_capacity_year_frontier as F2
    assert run_vt is F2.run_vt and cell_name is F2.cell_name and CELLS is F2.CELLS
    legs += 1
    # L3 need = capital / n / impact, arithmetic on the gate's own constants
    assert abs(needs_cny(20) - 1_000_000.0 / 20 / 0.01) < 1e-9
    assert abs(needs_cny(40) - 2_500_000.0) < 1e-9
    legs += 1
    # L4 tape_k1 on a synthetic tape: weakest slot decides, not the sum
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-09")])
    sc = pd.DataFrame({"A": [3.0], "B": [2.0], "C": [1.0]}, index=idx)
    adv = pd.DataFrame({"A": [9e6], "B": [4e6], "C": [12e6]}, index=idx)
    t = tape_k1(sc, adv, 2)
    assert t["picks"] == 2 and t["weakest_name"] == "B", t
    assert abs(t["k1_margin"] - 4e6 / 5e7) < 1e-9, t
    legs += 1
    # L5 a tape row too short to fill the book is unmeasured, not a pass
    t2 = tape_k1(sc, adv, 5)
    assert t2["k1_margin"] is None and t2["why"], t2
    legs += 1
    # L6 percentile_of counts ties in and survives a single observation
    assert percentile_of(5.0, [1, 2, 3, 4, 5]) == 1.0
    assert percentile_of(0.5, [1.0, 2.0]) == 0.0
    assert percentile_of(None, [1.0]) is None and percentile_of(1.0, []) is None
    legs += 1
    # L7 k1_history never reads a future bar: a later spike must not move an earlier day
    idx2 = pd.bdate_range("2020-01-01", periods=300)
    close2 = pd.DataFrame({"A": 10.0, "B": 10.0}, index=idx2)
    openp2 = close2.copy()
    amt2 = pd.DataFrame(5e7, index=idx2, columns=["A", "B"])   # clears E.MIN_AMT
    sc2 = pd.DataFrame({"A": 2.0, "B": 1.0}, index=idx2)        # picks A,B every day
    h1 = k1_history(close2, openp2, amt2, sc2, 2, adv20_panel(amt2))
    assert h1["dates"] > 6 and abs(h1["max"] - 1.0) < 1e-9, h1
    amt3 = amt2.copy()
    amt3.iloc[250, amt3.columns.get_loc("A")] = 1e12           # future spike
    h2 = k1_history(close2, openp2, amt3, sc2, 2, adv20_panel(amt3))
    # MIN_HIST=120 gates the first six rebalance dates; the spike at bar 250 can only enter
    # windows ending at bar >= 250, so the first seven margins must be byte-identical
    assert h1["margins"][:7] == h2["margins"][:7], (h1["margins"][:7], h2["margins"][:7])
    legs += 1
    # L8 axes words: all four branches
    assert axes_word("ADMIT", "ADMIT") == "AGREE_PASS"
    assert axes_word("ADMIT", "REFUSE") == "RULERS_ADMIT_YEAR_DOES_NOT"
    assert axes_word("DENY", "ADMIT") == "YEAR_ADMITS_RULERS_DO_NOT"
    assert axes_word("INSUFFICIENT", "REFUSE") == "AGREE_NOT_PASS"
    legs += 1
    # L9 grid words: all-admit / all-deny / split / all-insufficient
    def rr(v):
        return {"decision": {"verdict": v}, "axes": axes_word(v, "REFUSE")}
    assert grid_verdict([rr("ADMIT"), rr("ADMIT")]) == "ALL_CELLS_ADMIT_UNDER_THE_THREE_RULERS"
    assert grid_verdict([rr("DENY"), rr("DENY")]) == "NO_CELL_ADMITS_UNDER_THE_THREE_RULERS"
    assert grid_verdict([rr("ADMIT"), rr("DENY")]) == "THE_RULERS_SPLIT_THE_GRID"
    assert grid_verdict([rr("INSUFFICIENT")]) == "RULERS_CANNOT_PRICE_THE_GRID"
    assert grid_verdict([]) == "RULERS_CANNOT_PRICE_THE_GRID"
    legs += 1
    # L10 axes_grid_word: the "not the admission axis" word only when EVERY cell disagrees
    a = {"decision": {"verdict": "ADMIT"}, "axes": "RULERS_ADMIT_YEAR_DOES_NOT"}
    b = {"decision": {"verdict": "DENY"}, "axes": "AGREE_NOT_PASS"}
    assert axes_grid_word([a, a]) == "THE_YEAR_AXIS_IS_NOT_THE_ADMISSION_AXIS"
    assert axes_grid_word([a, b]) == "THE_TWO_AXES_DISAGREE_ON_SOME_CELLS"
    assert axes_grid_word([b, b]) == "THE_TWO_AXES_AGREE"
    legs += 1
    # L11 tape_word thresholds sit where the docstring says they sit
    def tr(p):
        return {"k1_history": {"today_percentile": p}}
    assert tape_word([tr(0.5), tr(1.0)]) == "TODAYS_TAPE_IS_TYPICAL_OR_BETTER_ON_EVERY_CELL"
    assert tape_word([tr(0.9), tr(0.05)]) == "TODAYS_TAPE_IS_A_LUCKY_DAY_ON_SOME_CELLS"
    assert tape_word([tr(0.6), tr(0.3)]) == "TODAYS_TAPE_SITS_INSIDE_THE_HISTORICAL_RANGE"
    assert tape_word([tr(None)]) == "TAPE_PERCENTILE_UNMEASURED_ON_SOME_CELL"
    legs += 1
    # L12 the year rulers are declared diagnostics by the gate itself (no silent veto)
    blk = G.decision_block(1.5, 9.0, 2e7, 20)
    assert blk["verdict"] == "ADMIT" and not blk["failed_checks"], blk
    assert set(blk["diagnostics_have_no_veto"]) == {
        "Y1_positive_years_share", "Y2_median_positive",
        "Y3_worst_year", "Y4_top2_share"}, blk
    # and a year REFUSE row must not change the ruler verdict
    assert blk["checks"] == {"S1_oos_sharpe": True, "A1_cagr_after_cost": True,
                             "K1_capacity_1pct_adv": True}, blk
    legs += 1
    # L13 the 10M lens is disclosed but cannot flip K1 (gate's own doc: a veto that never
    # opens is not a gate) -- synthetic tape that clears 1M and fails 10M
    t3 = tape_k1(sc, pd.DataFrame({"A": [6e7], "B": [6e7], "C": [6e7]}, index=idx), 2)
    d3 = G.decision_block(1.2, 8.0, t3["weakest_adv_cny"], 2)
    assert d3["checks"]["K1_capacity_1pct_adv"] is True, d3
    assert d3["reads"]["capacity_by_capital"]["10M"]["within_1pct"] is False, d3
    legs += 1
    # L14 the bind counter counts the days below 1.0 and never invents a pass
    assert k1_binds_word([{"k1_history": {"binds_dates": 0}},
                          {"k1_history": {"binds_dates": 0}}]) == \
        "K1_NEVER_BINDS_ON_THIS_TAPE_HISTORY"
    assert k1_binds_word([{"k1_history": {"binds_dates": 0}},
                          {"k1_history": {"binds_dates": 3}}]) == \
        "K1_BINDS_ON_N_HISTORICAL_DATES"
    assert k1_binds_word([{"k1_history": {"binds_dates": None}}]) == \
        "K1_BIND_HISTORY_UNMEASURED_ON_SOME_CELL"
    legs += 1
    # L15 floor_and_admission reads both producers and picks by cagr, never by hand
    rs = [{"cell": "A", "aum_5pct": 25e6, "cagr_pct": 9.0,
           "decision": {"verdict": "ADMIT"}},
          {"cell": "B", "aum_5pct": 25e6, "cagr_pct": 12.0,
           "decision": {"verdict": "DENY"}},
          {"cell": "C", "aum_5pct": 10e6, "cagr_pct": 20.0,
           "decision": {"verdict": "ADMIT"}},
          {"cell": "D", "aum_5pct": None, "cagr_pct": 30.0,
           "decision": {"verdict": "ADMIT"}}]
    fa2 = floor_and_admission(rs)
    assert fa2["cells"] == ["A"] and fa2["best_cagr_cell"] == "A", fa2
    assert floor_and_admission([])["n_cells"] == 0
    legs += 1
    # L16 an unmeasured CAGR is INSUFFICIENT, never a pass
    d4 = G.decision_block(1.2, None, 2e7, 20)
    assert d4["verdict"] == "INSUFFICIENT", d4
    legs += 1
    print("SELFTEST PASS %d/%d" % (legs, legs))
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
