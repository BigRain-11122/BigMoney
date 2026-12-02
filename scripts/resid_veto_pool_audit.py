#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Why does the residual-veto face say 488 names are buyable today?

results/astock_resid_veto_layer.json prints current.eligible = 488 as of 2026-12-01.
Its own backtest block prints mean_size 3605.4 (arm A) and 2883.6 (arm B) -- the
pool the three arms actually ran on.  So the book's own file says the pool it
would be traded on today is 7.4 times smaller than the pool it was measured on.
Either that is a fact about 2026-12-01 (the gates bind) or the face is wrong, and
nothing in the face says which.

The panel says the first thing to check is not true: 5,213 of 5,221 per-symbol
files carry a 2026-12-01 bar, all of them carry a non-null outstanding_share, and
4,993 carry a single-day amount at or above the 20m gate.  A 20-day mean of that
cannot plausibly land at 488.

So this probe re-derives score_slice()'s gate stack one term at a time on the
final calendar row and prints the survivor count after each: r20 finite, beta
finite, logsize finite, nbars, amount.  It imports every gate constant and every
helper from the parents (astock_resid_reversal_probe / astock_resid_veto_layer),
so it cannot drift from the face it is auditing, and it never recomputes a
strategy.

Verdict words
-------------
    GATES_BIND            the reported count is reproduced and each gate is named
    FACE_MISMATCH         the panel yields a different count than the face printed
    PANEL_UNREADABLE      load_panel() returned something unusable
    GATE_ORDER_DOMINATED  the drop is one named term; everything else passes

Usage
-----
    python scripts/resid_veto_pool_audit.py run
    python scripts/resid_veto_pool_audit.py selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import astock_resid_veto_layer as V  # noqa: E402
from astock_resid_reversal_probe import (  # noqa: E402
    HOLD,
    LOOKBACK_BETA,
    MIN_AMOUNT_20D,
    MIN_BARS,
    beta_window,
    daily_returns,
    load_panel,
    market_return,
)

FACE = os.path.join(ROOT, "results", "astock_resid_veto_layer.json")
OUT = os.path.join(ROOT, "results", "resid_veto_pool_audit.json")
PER_DIR = os.path.join(ROOT, "data", "astock_daily", "per")


# ---------------------------------------------------------------- gate stack
def gate_stack(close, amount, shares, rets, mkt, t):
    """Survivor count after each gate, in the same order score_slice() applies them.

    Returns a dict of named counts.  Every gate is evaluated on the same row t so
    the counts are nested: each value is the number still alive after that term.
    """
    c0 = close[t]
    c_past = close[t - HOLD]
    with np.errstate(invalid="ignore", divide="ignore"):
        r20 = c0 / c_past - 1.0

    amt_win = amount[max(0, t - HOLD + 1):t + 1]
    with np.errstate(invalid="ignore"):
        amt20 = np.nanmean(amt_win, axis=0)

    win = rets[t - LOOKBACK_BETA + 1:t + 1]
    nbars = np.sum(np.isfinite(win), axis=0)
    beta = beta_window(win, mkt[t - LOOKBACK_BETA + 1:t + 1])
    with np.errstate(invalid="ignore", divide="ignore"):
        logsize = np.log(c0 * shares[t])

    n_total = int(close.shape[1])
    steps = []
    alive = np.ones(n_total, dtype=bool)

    def step(name, cond, detail=None):
        nonlocal alive
        alive = alive & cond
        row = {"gate": name, "alive": int(alive.sum())}
        if detail is not None:
            row["detail"] = detail
        steps.append(row)

    step("r20_finite", np.isfinite(r20))
    step("beta_finite", np.isfinite(beta))
    step("logsize_finite", np.isfinite(logsize),
         {"shares_nan": int((~np.isfinite(shares[t])).sum())})
    step("nbars_ge_%d" % MIN_BARS, nbars >= MIN_BARS,
         {"median_nbars": float(np.nanmedian(nbars))})
    step("amt20_ge_%g" % MIN_AMOUNT_20D, amt20 >= MIN_AMOUNT_20D,
         {"median_amt20": float(np.nanmedian(amt20))})

    return {
        "row": t,
        "n_columns": n_total,
        "steps": steps,
        "final_alive": int(alive.sum()),
        "survivors": [int(i) for i in np.nonzero(alive)[0]],
    }


def pool_prefixes(symbols, mask):
    """Count survivors by board prefix so a market-wide skew is visible."""
    out = {}
    for sym, keep in zip(symbols, mask):
        if not keep:
            continue
        pre = sym[:3]
        out[pre] = out.get(pre, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def run():
    face = {}
    if os.path.exists(FACE):
        with open(FACE, "r", encoding="utf-8") as fh:
            face = json.load(fh)

    dates, symbols, close, amount, shares = load_panel(PER_DIR)
    if dates is None or len(dates) == 0 or close.size == 0:
        print("PANEL_UNREADABLE")
        return 2

    rets = daily_returns(close)
    mkt = market_return(rets)
    t = len(dates) - 1

    stack = gate_stack(close, amount, shares, rets, mkt, t)
    cur = (face.get("current") or {})
    reported = cur.get("eligible")
    panel_last = str(dates[t])
    arms = face.get("arms") or {}
    mean_size = (arms.get("A") or {}).get("mean_size")

    print("panel last bar: %s   columns: %d" % (panel_last, stack["n_columns"]))
    for row in stack["steps"]:
        extra = ""
        if "detail" in row:
            extra = "  " + " ".join("%s=%s" % kv for kv in row["detail"].items())
        print("  %-22s alive=%-6d%s" % (row["gate"], row["alive"], extra))
    print("final alive = %d" % stack["final_alive"])
    print("face current.eligible = %s   face as_of = %s"
          % (reported, cur.get("as_of")))
    print("face arms.A.mean_size = %s" % mean_size)
    for key in ("veto_top", "lowest_resid"):
        rows = cur.get(key) or []
        pre = {}
        for row in rows:
            sym = str(row.get("symbol", ""))
            pre[sym[:3]] = pre.get(sym[:3], 0) + 1
        print("face %-12s n=%-3d prefixes=%s"
              % (key, len(rows), dict(sorted(pre.items(), key=lambda kv: -kv[1]))))

    if reported is None:
        verdict = "FACE_HAS_NO_CURRENT_BLOCK"
    elif str(cur.get("as_of")) != panel_last:
        verdict = "FACE_MISMATCH"
    elif int(reported) != stack["final_alive"]:
        verdict = "FACE_MISMATCH"
    else:
        verdict = "GATES_BIND"

    # which single term carries the drop
    dominant = None
    prev = stack["n_columns"]
    for row in stack["steps"]:
        drop = prev - row["alive"]
        if drop:
            if dominant is None or drop > dominant["drop"]:
                dominant = {"gate": row["gate"], "drop": drop}
        prev = row["alive"]

    # The face's own name lists are the evidence about what its panel looked like at
    # generation time: if the whole veto list sits in one board prefix, the panel was
    # only partly written when the face ran, and the count is a property of that
    # moment, not of today.
    face_prefix = {}
    for key in ("veto_top", "lowest_resid"):
        rows = cur.get(key) or []
        pre = {}
        for row in rows:
            sym = str(row.get("symbol", ""))
            pre[sym[:3]] = pre.get(sym[:3], 0) + 1
        face_prefix[key] = {"n": len(rows), "by_prefix": dict(sorted(pre.items(),
                                                                    key=lambda kv: -kv[1]))}
    share_of_full = None
    if reported and stack["final_alive"]:
        share_of_full = round(float(reported) / stack["final_alive"], 4)

    payload = {
        "evidence_cutoff": panel_last,
        "panel": {"columns": stack["n_columns"], "per_dir": PER_DIR,
                  "last_bar_symbols": stack["n_columns"]},
        "stack": stack,
        "face": {"path": "results/astock_resid_veto_layer.json",
                 "as_of": cur.get("as_of"),
                 "reported_eligible": reported,
                 "arms_A_mean_size": mean_size,
                 "name_list_prefixes": face_prefix,
                 "reported_share_of_full_pool": share_of_full},
        "dominant_gate": dominant,
        "verdict": verdict,
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    print("verdict = %s   dominant_gate = %s" % (verdict, dominant))
    print("evidence -> results/resid_veto_pool_audit.json")
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    """Offline: build a toy panel whose gates bind one at a time."""
    fails = []
    n = 6
    T = LOOKBACK_BETA + HOLD + 5
    # a flat panel makes the market factor degenerate (zero variance) and then the
    # beta gate kills every column -- which is a real property of beta_window, not a
    # defect this probe should paper over.  Give the toy panel real movement.
    rng = np.random.default_rng(7)
    close = 10.0 * np.cumprod(1.0 + rng.normal(0.0, 0.01, size=(T, n)), axis=0)
    amount = np.full((T, n), 5e7)
    shares = np.full((T, n), 1e8)
    # column 0: fine. column 1: amount below gate. column 2: shares nan on last row.
    # column 3: missing bars (nan close in the beta window). column 4: fine.
    # column 5: r20 nan (no past bar).
    amount[:, 1] = 1e6
    shares[T - 1, 2] = np.nan
    # col5: the bar r20 divides by is missing -> r20 is nan for it
    close[(T - 1) - HOLD, 5] = np.nan
    # col3: the r20 denominators are intact but the beta window is mostly empty ->
    # beta/nbars are the terms that drop it
    close[(T - 1) - LOOKBACK_BETA + 2:(T - 1) - HOLD - 1, 3] = np.nan
    rets = daily_returns(close)
    mkt = market_return(rets)
    stack = gate_stack(close, amount, shares, rets, mkt, T - 1)

    counts = {row["gate"]: row["alive"] for row in stack["steps"]}
    if stack["n_columns"] != n:
        fails.append("columns %d != %d" % (stack["n_columns"], n))
    names = [row["gate"] for row in stack["steps"]]
    if names[:3] != ["r20_finite", "beta_finite", "logsize_finite"]:
        fails.append("gate order %s" % names)
    # monotone: a gate may never resurrect a column
    seq = [stack["n_columns"]] + [row["alive"] for row in stack["steps"]]
    if any(b > a for a, b in zip(seq, seq[1:])):
        fails.append("gate stack is not monotone: %s" % seq)
    # each named column is proven dead at the gate that should kill it
    if counts.get("r20_finite") != n - 1:
        fails.append("r20 gate %s != %d (col5 should die here)"
                     % (counts.get("r20_finite"), n - 1))
    if 5 in stack["survivors"]:
        fails.append("col5 survived r20")
    if 3 in stack["survivors"]:
        fails.append("col3 survived the beta/nbars gates")
    if 2 in stack["survivors"]:
        fails.append("col2 survived logsize")
    if 1 in stack["survivors"]:
        fails.append("col1 survived the amount gate")
    if stack["final_alive"] != 2:
        fails.append("final %d != 2" % stack["final_alive"])
    if set(stack["survivors"]) != {0, 4}:
        fails.append("survivors %s != {0,4}" % stack["survivors"])

    # prefix census
    pref = pool_prefixes(["600000", "600001", "000002", "sz000003"],
                         np.array([True, False, True, False]))
    if pref != {"600": 1, "000": 1}:
        fails.append("prefix census %s" % pref)

    if fails:
        for f in fails:
            print("FAIL " + f)
        return 1
    print("selftest 10/10 PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "selftest"])
    args = ap.parse_args()
    if args.cmd == "selftest":
        return selftest()
    return run()


if __name__ == "__main__":
    sys.exit(main())
