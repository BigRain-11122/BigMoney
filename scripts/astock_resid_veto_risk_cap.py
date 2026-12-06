#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Can the small-cap book be made holdable -- a cap on exposure, not a better rank.

r2528 turned this family from a paired B-A difference into a book: ``small_b``
(small size tercile, residual top-quintile vetoed) earns CAGR 17.58% at Sharpe
0.671 -- and carries a **-29.12%** max drawdown.  The veto layer bought return,
not protection: it shallowed the drawdown by 0.47pp against a 1.00pp bar.  The
open question written on that face was:

    can an exposure cap (or a volatility target) pull the drawdown down
    without destroying the return?

This face answers that question on the same book, same non-overlapping 20-day
grid, same pool, same per-side cost.  It does not re-rank anything: the vetoed
small-cap sleeve stays exactly as r2528 built it.  What changes is **how much of
it the owner holds**, decided before the period starts:

  * ``raw``        -- w = 1 every period (the r2528 book, the baseline)
  * ``flat_<c>``   -- w = c every period (naive de-lever; the negative control:
                      if a rule cannot beat holding a constant fraction, the
                      "timing" part of it is worth nothing)
  * ``vt_<t>``     -- volatility target: w = clip(t / sigma_hat, W_MIN, 1.0),
                      where sigma_hat is the annualised std of the *raw* period
                      returns over the previous VOL_WINDOW periods.  Only causal
                      information: sigma_hat at period t uses periods < t.
  * ``dd_<x>``     -- drawdown stop on the arm's own equity: when the arm is
                      past X below its high-water mark, hold half; when it is
                      back within X/2, hold full again (hysteresis).

Cost of moving exposure = ``COST_ONE_SIDE * |w_t - w_{t-1}|`` on top of the
stock turnover already charged by the raw arms: selling part of the book to
raise cash is one side, not two.

Frozen judgement, written before any number is read:

  * ``CAP_DOES_NOT_PROTECT``   -- the best arm shallows the drawdown by less
                                  than DD_GAIN_MIN (5pp): the cap is not the lever
  * ``CAP_COSTS_TOO_MUCH``     -- drawdown improves by >= DD_GAIN_MIN but CAGR
                                  falls by more than CAGR_COST_MAX (2.0pp): the
                                  owner pays the protection out of the return
  * ``CAP_PAYS``               -- both margins clear

and, separately, ``VOL_TIMING_BEATS_FLAT`` / ``VOL_TIMING_ADDS_NOTHING``: each
vol-target arm is compared with a flat arm holding the *same average exposure*.
A volatility target that loses to the flat arm at its own average exposure is
just an expensive way of holding less.

Known bias, disclosed on the face: the panel is the currently listed A-share
universe (survivorship), and a small-cap sleeve is where that bias flatters most.

Usage
-----
    python scripts/astock_resid_veto_risk_cap.py run
    python scripts/astock_resid_veto_risk_cap.py check
    python scripts/astock_resid_veto_risk_cap.py selftest
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from astock_resid_reversal_probe import (  # noqa: E402
    COST_ONE_SIDE,
    HOLD,
    load_panel,
)
from astock_resid_veto_book_risk import (  # noqa: E402
    _arm_stats,
    build_arms,
    panel_frontier,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_risk_cap.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_book_risk.json")
MIN_PERIODS = 12
STRIDE = HOLD
TRADING_DAYS = 243.0
PER_YEAR = TRADING_DAYS / float(HOLD)

# --- frozen rule grid (declared here, before any number is read) -------------
VOL_WINDOW = 6                      # periods of history for sigma_hat (~120 bars)
W_MIN = 0.30                        # never scale below 30% invested
VOL_TARGETS = (0.20, 0.25, 0.30)    # annualised vol targets
FLAT_CAPS = (0.50, 0.70, 0.85)      # naive constant-exposure controls
DD_TRIGGER = 0.10                   # arm dd at -10% -> hold half
DD_RELEASE = 0.05                   # arm dd back within -5% -> hold full
DD_HALF = 0.50

# --- frozen verdict margins ------------------------------------------------
DD_GAIN_MIN = 0.05                  # protection must be at least 5pp shallower
CAGR_COST_MAX = 0.02                # and cost no more than 2.0pp of CAGR

# --- descriptive mechanism labels (added after the first run; they name *why*
# the frozen CAP_* verdict came out the way it did, and the face says so) -----
LINEAR_SPREAD_MAX = 0.02            # flat arms whose Sharpe spread is within
                                    # this are "the same book, scaled"
TIMING_NOISE_BAND = 0.05            # a Sharpe gain under this over 73 periods
                                    # is inside sampling noise, not an edge


def _max_drawdown(rets) -> float:
    eq = 1.0
    peak = 1.0
    worst = 0.0
    for r in rets:
        eq *= (1.0 + r)
        if eq > peak:
            peak = eq
        dd = eq / peak - 1.0
        if dd < worst:
            worst = dd
    return worst


def vol_target_weights(raw_rets, target: float, window: int = VOL_WINDOW,
                       w_min: float = W_MIN):
    """Causal exposure path: sigma_hat at period t uses only periods < t.

    Warm-up (fewer than ``window`` prior periods) has no estimate, and "no
    estimate" is treated as risk, not as calm: the arm starts at ``w_min``.
    A target above the realised volatility does not lever up -- w is capped at
    1.0, so this is a cap and never a multiplier.
    """
    ws = []
    for t in range(len(raw_rets)):
        hist = raw_rets[max(0, t - window):t]
        if len(hist) < 3:
            ws.append(float(w_min))
            continue
        sd = float(np.std(hist, ddof=1))
        sigma_ann = sd * math.sqrt(PER_YEAR)
        if not math.isfinite(sigma_ann):
            ws.append(float(w_min))
            continue
        if sigma_ann <= 0.0:
            # zero realised volatility meets every target -- hold the cap, and
            # do not read "no movement" as a reason to shrink the book
            ws.append(1.0)
            continue
        ws.append(float(min(1.0, max(w_min, target / sigma_ann))))
    return ws


def drawdown_stop_weights(raw_rets, trigger: float = DD_TRIGGER,
                          release: float = DD_RELEASE, half: float = DD_HALF):
    """Hysteresis on the arm's own equity: no look-ahead, only realised path."""
    ws = []
    eq = 1.0
    peak = 1.0
    w_prev = 1.0
    for t, r in enumerate(raw_rets):
        dd = eq / peak - 1.0
        if dd <= -trigger:
            w = half
        elif dd >= -release:
            w = 1.0
        else:
            w = w_prev
        ws.append(float(w))
        w_prev = w
        # the arm trades at the exposure it decided on for this period
        eq *= (1.0 + w * r)
        if eq > peak:
            peak = eq
    return ws


def apply_weights(raw_rets, weights, cost_one_side: float = COST_ONE_SIDE,
                  prev_start: float = 1.0):
    """Arm net: exposure applied to the raw period return, minus the cash move.

    ``raw_rets`` is already the *fully invested* book, net of its own stock
    turnover (including the first build).  So the exposure written here is a
    deviation from that book, and moving between two deviations costs the
    difference, one side only.  Starting at ``prev_start=1.0`` keeps the raw
    arm at zero extra cost instead of charging it a second build (r2386: the
    two readings have to sit in the same arithmetic).
    """
    out = []
    prev = float(prev_start)
    for r, w in zip(raw_rets, weights):
        turn = abs(float(w) - prev)
        out.append(float(w) * float(r) - cost_one_side * turn)
        prev = float(w)
    return out


def _mean_exposure(ws) -> float:
    return float(np.mean(ws)) if len(ws) else 0.0


def verdict(arms: dict, raw_key: str = "raw") -> dict:
    """Frozen margins on the arm that protects best, plus the timing control."""
    base = arms[raw_key]
    detail = {
        "base_cagr": base.get("cagr"),
        "base_max_dd": base.get("max_dd"),
        "dd_gain_min": DD_GAIN_MIN,
        "cagr_cost_max": CAGR_COST_MAX,
        "arms": {},
    }
    if base.get("cagr") is None or base.get("max_dd") is None:
        return {"verdict": "INSUFFICIENT_PERIODS", "detail": detail}

    best = None
    for k, s in arms.items():
        if k == raw_key or s.get("cagr") is None or s.get("max_dd") is None:
            continue
        dd_gain = float(s["max_dd"] - base["max_dd"])       # >0 = shallower
        cagr_cost = float(base["cagr"] - s["cagr"])          # >0 = gave up return
        row = {"dd_gain": dd_gain, "cagr_cost": cagr_cost,
               "mean_exposure": s.get("mean_exposure")}
        detail["arms"][k] = row
        if dd_gain < DD_GAIN_MIN:
            row["verdict"] = "CAP_DOES_NOT_PROTECT"
        elif cagr_cost > CAGR_COST_MAX:
            row["verdict"] = "CAP_COSTS_TOO_MUCH"
        else:
            row["verdict"] = "CAP_PAYS"
        if best is None or dd_gain > detail["arms"][best]["dd_gain"]:
            best = k
    if best is None:
        return {"verdict": "INSUFFICIENT_PERIODS", "detail": detail}

    detail["best_arm"] = best
    overall = detail["arms"][best]["verdict"]

    # --- the negative control: does timing beat holding the same average? ----
    timing = {}
    for k, s in arms.items():
        if not k.startswith("vt_"):
            continue
        avg = s.get("mean_exposure") or 0.0
        # the flat arm with the closest average exposure is the fair opponent
        cands = [f for f in arms if f.startswith("flat_") and f != k]
        if not cands:
            continue
        opp = min(cands, key=lambda f: abs((arms[f].get("mean_exposure") or 0.0) - avg))
        o = arms[opp]
        if s.get("sharpe") is None or o.get("sharpe") is None:
            continue
        timing[k] = {
            "flat_opponent": opp,
            "avg_exposure": avg,
            "flat_exposure": o.get("mean_exposure"),
            "sharpe_vt": s["sharpe"], "sharpe_flat": o["sharpe"],
            "sharpe_gain": float(s["sharpe"] - o["sharpe"]),
            "dd_vt": s.get("max_dd"), "dd_flat": o.get("max_dd"),
            "beats_flat": bool(s["sharpe"] >= o["sharpe"]),
        }
    detail["timing_vs_flat"] = timing
    if not timing:
        detail["timing_verdict"] = "NO_TIMING_ARM"
        detail["timing_gain_max"] = None
    else:
        detail["timing_gain_max"] = max(v["sharpe_gain"] for v in timing.values())
        if all(v["beats_flat"] for v in timing.values()) and \
                detail["timing_gain_max"] >= TIMING_NOISE_BAND:
            detail["timing_verdict"] = "VOL_TIMING_BEATS_FLAT"
        elif all(v["beats_flat"] for v in timing.values()):
            detail["timing_verdict"] = "VOL_TIMING_IS_NOISE"
        else:
            detail["timing_verdict"] = "VOL_TIMING_ADDS_NOTHING"

    # --- mechanism labels: is de-levering the same book at a smaller size? ---
    flats = {k: s for k, s in arms.items() if k.startswith("flat_")
             and s.get("sharpe") is not None}
    if len(flats) >= 2:
        sh = [v["sharpe"] for v in flats.values()]
        spread = float(max(sh) - min(sh))
        detail["linearity"] = {
            "flat_sharpes": {k: v["sharpe"] for k, v in flats.items()},
            "base_sharpe": base.get("sharpe"),
            "spread": spread,
            "spread_max": LINEAR_SPREAD_MAX,
            "verdict": ("DELEVER_IS_LINEAR" if spread <= LINEAR_SPREAD_MAX
                        else "DELEVER_IS_NOT_LINEAR"),
        }
    else:
        detail["linearity"] = None

    # --- mechanism label: does a drawdown stop actually stop the drawdown? ---
    dd_arms = {k: s for k, s in arms.items() if k.startswith("dd_")
               and s.get("sharpe") is not None}
    if dd_arms:
        rows = {}
        for k, s in dd_arms.items():
            rows[k] = {
                "sharpe": s["sharpe"],
                "sharpe_vs_raw": float(s["sharpe"] - base["sharpe"])
                if base.get("sharpe") is not None else None,
                "cagr_cost": float(base["cagr"] - s["cagr"]),
                "dd_gain": float(s["max_dd"] - base["max_dd"]),
            }
        detail["dd_stop"] = rows
        detail["dd_stop_verdict"] = (
            "DD_STOP_HURTS" if any(r["sharpe_vs_raw"] is not None
                                   and r["sharpe_vs_raw"] <= 0.0
                                   for r in rows.values())
            else "DD_STOP_HELPS")
    else:
        detail["dd_stop"] = None
    return {"verdict": overall, "detail": detail}


def reference_cutoff():
    try:
        with open(REF, "r", encoding="utf-8") as fh:
            return json.load(fh).get("evidence_cutoff")
    except (OSError, ValueError):
        return None


def load_face(path=None):
    with open(path or OUT, "r", encoding="utf-8") as fh:
        return json.load(fh)


def cmd_check() -> int:
    face = load_face()
    have = face.get("panel", {}).get("last")
    ref = reference_cutoff()
    if ref and have and have < ref:
        print("STALE face cutoff %s behind upstream book %s -- rerun `run`" % (have, ref))
        return 3
    if not ref:
        print("freshness unjudged: upstream book face missing")
    arms = face.get("arms", {})
    raw = arms.get("raw", {})
    print("CHECK_OK verdict=%s timing=%s raw_cagr=%.4f raw_dd=%.4f arms=%d" % (
        face.get("verdict"),
        face.get("verdict_detail", {}).get("timing_verdict"),
        raw.get("cagr") if raw.get("cagr") is not None else float("nan"),
        raw.get("max_dd") if raw.get("max_dd") is not None else float("nan"),
        len(arms)))
    return 0


# ---------------------------------------------------------------- selftest
def selftest() -> int:
    ok = 0
    total = 0

    def chk(cond, name, detail=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("FAIL %s %s" % (name, detail))

    # L1 -- a calm history yields w=1.0: a target is a cap, never a multiplier
    calm = [0.001] * 6
    ws = vol_target_weights(calm, 0.25)
    chk(abs(ws[-1] - 1.0) < 1e-12, "L1 calm history -> w capped at 1.0", str(ws))
    chk(max(ws) <= 1.0 + 1e-12, "L1b never levers above 1.0", str(max(ws)))

    # L2 -- a wild history scales below 1.0 and never below w_min
    wild = [0.20, -0.18, 0.22, -0.15, 0.19, -0.21]
    ws2 = vol_target_weights(wild, 0.20)
    chk(ws2[-1] < 1.0, "L2 wild history -> de-levered", "%.4f" % ws2[-1])
    chk(ws2[-1] >= W_MIN - 1e-12, "L2b bounded by w_min", "%.4f" % ws2[-1])

    # L3 -- warm-up has no estimate and is treated as risk, not calm
    chk(abs(ws2[0] - W_MIN) < 1e-12, "L3 warm-up starts at w_min", "%.4f" % ws2[0])

    # L4 -- sigma_hat only looks backwards: appending a period cannot change
    #       the weights already decided for earlier periods
    rng = np.random.default_rng(11)
    hist = list(rng.normal(0.0, 0.05, 12))
    w_a = vol_target_weights(hist, 0.25)
    w_b = vol_target_weights(hist + [0.35], 0.25)[:len(hist)]
    chk(w_a == w_b, "L4 weights are causal (no rewrite by a later shock)")

    # L5 -- exposure cost is one side per unit *deviated from the raw book*
    net = apply_weights([0.05, 0.05], [1.0, 0.5])
    chk(abs(net[0] - 0.05) < 1e-12,
        "L5 raw arm pays no second build (prev starts at the book)", str(net[0]))
    chk(abs(net[1] - (0.5 * 0.05 - COST_ONE_SIDE * 0.5)) < 1e-12,
        "L5b a cut pays only the difference", str(net[1]))

    # L6 -- drawdown stop flips to half at the trigger and holds through the
    #       middle band (hysteresis), releasing only at the release line
    drops = [-0.15, 0.02, 0.02, 0.02, 0.30]
    w6 = drawdown_stop_weights(drops)
    chk(abs(w6[0] - 1.0) < 1e-12, "L6 first period holds full before the drop", str(w6))
    chk(abs(w6[1] - DD_HALF) < 1e-12, "L6b trigger -> half", str(w6))
    chk(abs(w6[2] - DD_HALF) < 1e-12, "L6c stays half inside the band", str(w6))

    # L7 -- an arm that never draws down never de-levers
    ws7 = drawdown_stop_weights([0.01] * 8)
    chk(all(abs(x - 1.0) < 1e-12 for x in ws7), "L7 no drawdown -> full all through")

    # L8 -- CAP_DOES_NOT_PROTECT when the shallowest arm saves < 5pp
    def arm(cagr, dd, sharpe=0.6, expo=1.0):
        return {"cagr": cagr, "max_dd": dd, "sharpe": sharpe, "mean_exposure": expo}
    d8 = {"raw": arm(0.17, -0.29), "flat_0.70": arm(0.13, -0.27, expo=0.7)}
    v8 = verdict(d8)
    chk(v8["verdict"] == "CAP_DOES_NOT_PROTECT", "L8 2pp shallower -> does not protect",
        v8["verdict"])

    # L9 -- CAP_COSTS_TOO_MUCH when protection arrives but eats > 2pp of return
    d9 = {"raw": arm(0.17, -0.29), "flat_0.50": arm(0.10, -0.15, expo=0.5)}
    v9 = verdict(d9)
    chk(v9["verdict"] == "CAP_COSTS_TOO_MUCH", "L9 pays 7pp -> costs too much",
        v9["verdict"])

    # L10 -- CAP_PAYS when both margins clear
    d10 = {"raw": arm(0.17, -0.29), "flat_0.70": arm(0.16, -0.20, expo=0.7)}
    v10 = verdict(d10)
    chk(v10["verdict"] == "CAP_PAYS", "L10 9pp protection for 1pp -> pays", v10["verdict"])
    chk(abs(v10["detail"]["arms"]["flat_0.70"]["dd_gain"] - 0.09) < 1e-12,
        "L10b dd_gain is raw-minus-capped depth", str(v10["detail"]["arms"]["flat_0.70"]))

    # L11 -- the timing control compares against the flat arm at the same
    #        average exposure, and calls it useless when it loses on Sharpe
    d11 = {
        "raw": arm(0.17, -0.29),
        "flat_0.70": arm(0.16, -0.20, sharpe=0.75, expo=0.70),
        "vt_0.25": arm(0.16, -0.20, sharpe=0.70, expo=0.70),
    }
    v11 = verdict(d11)
    chk(v11["detail"]["timing_verdict"] == "VOL_TIMING_ADDS_NOTHING",
        "L11 vt losing to its flat twin -> adds nothing",
        v11["detail"]["timing_verdict"])
    d12 = {
        "raw": arm(0.17, -0.29),
        "flat_0.70": arm(0.15, -0.22, sharpe=0.70, expo=0.70),
        "vt_0.25": arm(0.17, -0.20, sharpe=0.82, expo=0.70),
    }
    v12 = verdict(d12)
    chk(v12["detail"]["timing_verdict"] == "VOL_TIMING_BEATS_FLAT",
        "L12 vt beating its flat twin -> beats flat", v12["detail"]["timing_verdict"])

    # L13 -- missing numbers are a state, not a verdict
    v13 = verdict({"raw": {"cagr": None, "max_dd": None}})
    chk(v13["verdict"] == "INSUFFICIENT_PERIODS", "L13 no baseline -> insufficient",
        v13["verdict"])

    # L14 -- a face older than its reference says STALE (r1850/r2475 contract)
    global OUT, REF
    import contextlib
    import io as _io
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="riskcap_")
    tmp = os.path.join(tmpdir, "face.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"panel": {"last": "2026-12-04"},
                   "arms": {"raw": {"cagr": 0.17, "max_dd": -0.29}},
                   "verdict": "CAP_PAYS"}, fh)
    newer = os.path.join(tmpdir, "ref.json")
    with open(newer, "w", encoding="utf-8") as fh:
        json.dump({"evidence_cutoff": "2026-12-05"}, fh)
    old_out, old_ref = OUT, REF
    try:
        OUT, REF = tmp, newer
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_stale = cmd_check()
        chk(rc_stale == 3 and "STALE" in buf.getvalue(),
            "L14 behind upstream -> STALE rc3")
        REF = os.path.join(tmpdir, "missing.json")
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_unj = cmd_check()
        chk(rc_unj == 0 and "unjudged" in buf.getvalue(),
            "L14b missing reference -> unjudged rc0")
    finally:
        OUT, REF = old_out, old_ref

    # L15 -- max drawdown reads the deepest trough, not the last point
    chk(abs(_max_drawdown([0.10, -0.20, 0.01]) - (-0.20)) < 1e-12,
        "L15 dd = deepest trough")

    # L16 -- flat arms with the same Sharpe are the same book at a smaller size
    d16 = {
        "raw": arm(0.1758, -0.2912, sharpe=0.6705),
        "flat_0.50": arm(0.0975, -0.1495, sharpe=0.6700, expo=0.5),
        "flat_0.85": arm(0.1546, -0.2495, sharpe=0.6702, expo=0.85),
    }
    v16 = verdict(d16)
    chk(v16["detail"]["linearity"]["verdict"] == "DELEVER_IS_LINEAR",
        "L16 same Sharpe across flat arms -> linear",
        str(v16["detail"]["linearity"]))
    d16b = {
        "raw": arm(0.1758, -0.2912, sharpe=0.6705),
        "flat_0.50": arm(0.0975, -0.1495, sharpe=0.55, expo=0.5),
        "flat_0.85": arm(0.1546, -0.2495, sharpe=0.70, expo=0.85),
    }
    chk(verdict(d16b)["detail"]["linearity"]["verdict"] == "DELEVER_IS_NOT_LINEAR",
        "L16b a real Sharpe spread is not linear")

    # L17 -- a drawdown stop that loses to the raw book is named, not hidden
    d17 = {"raw": arm(0.1758, -0.2912, sharpe=0.6705),
           "dd_0.10": arm(0.0297, -0.3032, sharpe=0.247, expo=0.67)}
    v17 = verdict(d17)
    chk(v17["detail"]["dd_stop_verdict"] == "DD_STOP_HURTS",
        "L17 dd stop below raw Sharpe -> hurts", v17["detail"]["dd_stop_verdict"])
    chk(v17["detail"]["dd_stop"]["dd_0.10"]["dd_gain"] < 0,
        "L17b deeper drawdown is a negative gain",
        str(v17["detail"]["dd_stop"]["dd_0.10"]))

    # L18 -- a timing gain inside the noise band is called noise, not an edge
    d18 = {
        "raw": arm(0.1758, -0.2912, sharpe=0.6705),
        "flat_0.70": arm(0.1314, -0.2071, sharpe=0.6703, expo=0.70),
        "vt_0.25": arm(0.1478, -0.2558, sharpe=0.6811, expo=0.8086),
    }
    v18 = verdict(d18)
    chk(v18["detail"]["timing_verdict"] == "VOL_TIMING_IS_NOISE",
        "L18 +0.011 Sharpe -> noise", v18["detail"]["timing_verdict"])

    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return cmd_check()

    dates, symbols, close, amount, shares = load_panel()
    rows = build_arms(dates, symbols, close, amount, shares)
    if len(rows) < MIN_PERIODS:
        print("no rebalances -- panel empty or gates too tight")
        return 2

    raw_rets = [float(r["small_b"]) for r in rows]
    rd = [r["date"] for r in rows]

    arms_rets = {"raw": raw_rets}
    weights = {"raw": [1.0] * len(raw_rets)}
    for c in FLAT_CAPS:
        k = "flat_%.2f" % c
        weights[k] = [float(c)] * len(raw_rets)
        arms_rets[k] = apply_weights(raw_rets, weights[k])
    for tgt in VOL_TARGETS:
        k = "vt_%.2f" % tgt
        weights[k] = vol_target_weights(raw_rets, tgt)
        arms_rets[k] = apply_weights(raw_rets, weights[k])
    kdd = "dd_%.2f" % DD_TRIGGER
    weights[kdd] = drawdown_stop_weights(raw_rets)
    arms_rets[kdd] = apply_weights(raw_rets, weights[kdd])

    arms = {}
    for k, rs in arms_rets.items():
        st = _arm_stats(rs, rd)
        st["mean_exposure"] = _mean_exposure(weights[k])
        st["turn_exposure"] = float(np.sum(np.abs(np.diff([0.0] + weights[k]))))
        arms[k] = st

    judged = verdict(arms)
    frontier, sampled, share = panel_frontier()
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_risk_cap",
        "spec": {
            "book": "small_b from astock_resid_veto_book_risk (small tercile, residual top-quintile vetoed)",
            "hold": HOLD, "stride": STRIDE, "cost_one_side": COST_ONE_SIDE,
            "exposure_cost": "COST_ONE_SIDE * |w_t - w_{t-1}|",
            "vol_window": VOL_WINDOW, "vol_targets": list(VOL_TARGETS),
            "w_min": W_MIN, "flat_caps": list(FLAT_CAPS),
            "dd_trigger": DD_TRIGGER, "dd_release": DD_RELEASE, "dd_half": DD_HALF,
            "dd_gain_min": DD_GAIN_MIN, "cagr_cost_max": CAGR_COST_MAX,
            "linear_spread_max": LINEAR_SPREAD_MAX,
            "timing_noise_band": TIMING_NOISE_BAND,
            "labels_note": ("the CAP_* verdict and its margins were frozen before "
                            "the first run; DELEVER_IS_LINEAR / DD_STOP_* / "
                            "VOL_TIMING_IS_NOISE are descriptive mechanism labels "
                            "added after it to name why, not new gates"),
            "periods_per_year": PER_YEAR,
        },
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1],
                  "frontier": frontier, "frontier_sampled": sampled,
                  "frontier_share": share},
        "rebalances": len(rows),
        "arms": arms,
        "verdict": judged["verdict"],
        "verdict_detail": judged["detail"],
        "bias": ("panel is the currently listed A-share universe -- delisted names "
                 "are absent; a small-cap sleeve is where that survivorship bias "
                 "flatters most, so read the verdict as conditional"),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s  timing=%s  lever=%s  ddstop=%s" % (
        judged["verdict"],
        judged["detail"].get("timing_verdict"),
        (judged["detail"].get("linearity") or {}).get("verdict"),
        judged["detail"].get("dd_stop_verdict")))
    print("  %-10s %-6s %-8s %-8s %-8s %-9s %-7s" %
          ("arm", "avg_w", "cagr", "vol", "sharpe", "max_dd", "pos%"))
    for k in ["raw"] + ["flat_%.2f" % c for c in FLAT_CAPS] + \
             ["vt_%.2f" % t for t in VOL_TARGETS] + [kdd]:
        s = arms[k]
        print("  %-10s %5.2f  %+7.2f%% %7.2f%% %8.3f %+8.2f%% %6.1f" % (
            k, s["mean_exposure"], s["cagr"] * 100.0, s["vol_ann"] * 100.0,
            s["sharpe"] if s["sharpe"] is not None else float("nan"),
            s["max_dd"] * 100.0, s["positive_share"] * 100.0))
    print("detail %s" % json.dumps(judged["detail"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
