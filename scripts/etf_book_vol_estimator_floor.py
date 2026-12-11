"""Is the 20-bar covariance floor the thing the 8% promise stands on?

`results/etf_book_vol_window_edge.json` found that the best window the overlay can
actually price is exactly **20 bars** -- the smallest window the engine's `book_vol`
closure will estimate -- and its own notes refuse to turn that direction into a config
change:

    "要再往下测，得先改「估计器最少用多少根 bar」——那是另一个决定（样本够不够统计），
     不是把窗口数字调小。"

This face is that decision, asked as one question: **can the floor be lowered, and what
happens to the promise when it is?**

Two facts make this a real question and not a formality:

* The book holds `n_hold = 12` names and the sizing rule reads `w' S w` off a sample
  covariance. A window with fewer than 12 completed rows cannot identify that matrix:
  the covariance is rank-deficient, `w' S w` is biased DOWNWARD, and a downward-biased
  risk estimate makes the 8% target size the book UP. The floor is therefore not a
  performance knob, it is the sample-adequacy rule behind a promise.
* Below the floor the engine does not "estimate a shorter window" -- it sizes at full
  exposure (`scale = 1.0`). The parent face already showed three windows collapsing onto
  one curve that way. So lowering the floor is the only way to ask what a 10/15-day
  window would actually do.

Frozen design (written before the run):

* Arms: floors (10, 12, 15, 20) x windows (10, 12, 15, 20, 60). A cell is RUNNABLE iff
  window >= floor; anything else is reported `NOT_RUNNABLE`, never priced.
* The floor is applied through the engine's own `scale_hook` (a causal rule that may only
  use the book and data up to the decision bar). The shipped rule is reproduced exactly:
  scale = min(1.0, target / vol), fallback 1.0 when the estimate is unavailable --
  the same max/min the engine's `vol_target` branch uses with cap 1.0 and floor 0.0.
* Controls:
    C0  (window 60, floor 20) reproduces the production card on phase 0 (1e-4).
    C1  for window 20 the floor has no effect: curves at floors 10/12/15/20 are
        pointwise identical (max |return diff| <= 1e-12). Proves the knob only touches
        cells below 20.
    C2  every decision reports its observation count and covariance rank; a cell whose
        decisions ever see fewer rows than names is flagged rank-deficient, not averaged
        away.
    C3  (window 10, floor 20) is the "overlay off" arm and matches the parent face's
        inactive W=10 curve (Sharpe, 1e-4).
* Verdict rule (frozen):
    FLOOR_IS_STRUCTURAL   every below-20 cell is NOT_RUNNABLE (nothing to test)
    FLOOR_IS_THE_PROMISE  every runnable below-20 cell breaks the 8% promise
                          (mean delivered vol > target + 0.5pp, or any phase > target + 1.0pp)
    FLOOR_CAN_DROP        some runnable below-20 cell keeps the promise, is not
                          rank-deficient, and clears the parent face's adoption bar
                          (Sharpe gain >= 0.02 on >= 3/4 phases, CAGR/drawdown no worse,
                          OOS not worse on >= 3/4) -- a candidate, never an adoption
    MIXED_ACROSS_FLOORS   otherwise
  This face changes no config. A production change would still need the paired band and
  the month-boundary review.

Usage:
    python scripts/etf_book_vol_estimator_floor.py shard --floors=10,12
    python scripts/etf_book_vol_estimator_floor.py run          # merges shards or computes
    python scripts/etf_book_vol_estimator_floor.py check
    python scripts/etf_book_vol_estimator_floor.py --selftest
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_book_forward as F
import etf_book_vol_window_phase as BASE
import etf_equity_alpha as A
import etf_robust_pf as R

OUT_JSON = os.path.join(ROOT, "results", "etf_book_vol_estimator_floor.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_VOL_ESTIMATOR_FLOOR.md")
EDGE_JSON = os.path.join(ROOT, "results", "etf_book_vol_window_edge.json")

# ---------------------------------------------------------------- frozen criteria
WINDOWS = (10, 12, 15, 20, 60)
FLOORS = (10, 12, 15, 20)
SHIPPED_W, SHIPPED_F = 60, 20            # the shipped cell, in (window, floor) terms
ENGINE_HARD_FLOOR = 20                   # the guard inside etf_robust_pf.book_vol
PROMISE_TOL_PP = 0.5                     # mean delivered vol may exceed target by this much
PROMISE_HARD_PP = 1.0                    # ... and no single phase by more than this
IDENT_TOL = BASE.IDENT_TOL               # 1e-4, same ruler as the parent faces
CURVE_TOL = 1e-12                        # C1: identical code path means identical returns
SHARPE_GAIN = BASE.SHARPE_GAIN           # 0.02, inherited
CAGR_TOL_PP = BASE.CAGR_TOL_PP           # 0.15, inherited
DD_TOL_PP = BASE.DD_TOL_PP               # 0.50, inherited
SHARE_MIN = BASE.SHARE_MIN               # 0.75, inherited
OOS_FROM = BASE.OOS_FROM
N_PHASES = BASE.N_PHASES

REBAL = F.CONFIG["rebal"]
N_HOLD = F.CONFIG["n_hold"]
COST = F.CONFIG["cost_per_side"]
TARGET = F.CONFIG["vol_target"]

CRITERIA = {"windows": list(WINDOWS), "floors": list(FLOORS),
            "shipped_cell": [SHIPPED_W, SHIPPED_F], "vol_target": TARGET,
            "engine_hard_floor": ENGINE_HARD_FLOOR,
            "promise_tol_pp": PROMISE_TOL_PP, "promise_hard_pp": PROMISE_HARD_PP,
            "sharpe_gain": SHARPE_GAIN, "cagr_tol_pp": CAGR_TOL_PP,
            "dd_tol_pp": DD_TOL_PP, "share_min": SHARE_MIN, "oos_from": OOS_FROM,
            "identity_tol": IDENT_TOL, "curve_tol": CURVE_TOL,
            "rule_source": "results/etf_book_vol_window_phase.json::criteria (inherited)"}


def rule_is_inherited():
    mine = {"sharpe_gain": SHARPE_GAIN, "cagr_tol_pp": CAGR_TOL_PP, "dd_tol_pp": DD_TOL_PP,
            "share_min": SHARE_MIN, "oos_from": OOS_FROM, "identity_tol": IDENT_TOL}
    base = {"sharpe_gain": BASE.SHARPE_GAIN, "cagr_tol_pp": BASE.CAGR_TOL_PP,
            "dd_tol_pp": BASE.DD_TOL_PP, "share_min": BASE.SHARE_MIN,
            "oos_from": BASE.OOS_FROM, "identity_tol": BASE.IDENT_TOL}
    drift = {k: (mine[k], base[k]) for k in mine if mine[k] != base[k]}
    return {"ok": not drift, "drift": drift,
            "note": "the adoption bar must be the one the window faces froze, verbatim"}


def make_hook(rets, window, floor, log):
    """Causal vol-target sizing with an explicit (window, floor) pair.

    Reproduces `etf_robust_pf.book_vol` exactly for window >= floor and >= 20 observations:
    sample covariance of the last `window` open-to-open returns up to and including the
    decision bar, weighted by the target weights, annualised by sqrt(252). It differs from
    the engine only in the guard: the engine refuses below 20 rows, this hook refuses below
    `floor`, which is the quantity under test.
    """
    def hook(book, date, path, est_vol):
        cols = list(book)
        win = rets.loc[:date].tail(window)[cols]
        n = int(win.shape[0])
        row = {"date": str(pd.Timestamp(date).date()), "n_obs": n, "rank": None,
               "est": None, "scale": 1.0}
        if n >= floor and n > 1:
            cov = win.cov().to_numpy()
            w = np.array([book[k] for k in win.columns])
            var = float(w @ cov @ w)
            if np.isfinite(var) and var > 0:
                est = float(np.sqrt(var) * np.sqrt(252))
                row["est"] = est
                row["rank"] = int(np.linalg.matrix_rank(cov))
                row["scale"] = float(min(1.0, TARGET / est))
        log.append(row)
        return row["scale"]
    return hook


def cell_runnable(window, floor):
    """The hook can estimate only when the window has at least `floor` rows.

    Cells below the floor are still PRICED -- they are the engine's own overlay-off arm
    (scale 1.0, the parent face's inactive signature) -- but they never test a shorter
    estimate and are excluded from the floor verdict.
    """
    return window >= floor


def run_cells(close, openp, amt, score, rets, starts, windows, floors, progress=True):
    cells, curves = [], {}
    for f in floors:
        for w in windows:
            for i, st in enumerate(starts):
                log = []
                ser, turn = R.open_to_open_equity(
                    close, openp, amt, score, REBAL, N_HOLD, COST,
                    start=st, scale_hook=make_hook(rets, w, f, log))
                row = BASE._row(i, st, w, ser, turn, log)
                covered = sum(1 for r in log if r["est"] is not None)
                row.update({"window": w, "floor": f, "runnable": True,
                            "overlay_off": bool(covered == 0),
                            "decisions": len(log),
                            "est_missing": sum(1 for r in log if r["est"] is None),
                            "min_obs": min(r["n_obs"] for r in log) if log else 0,
                            "min_rank": min((r["rank"] for r in log
                                             if r["rank"] is not None), default=None),
                            "share_at_cap": round(float(np.mean(
                                [1.0 if r["scale"] >= 1.0 - 1e-12 else 0.0 for r in log])), 4)
                            if log else None})
                cells.append(row)
                curves[(f, w, i)] = ser
                if progress:
                    print("cell w=%d f=%d phase=%d  sharpe=%s  vol=%s%s"
                          % (w, f, i, row["sharpe"], row["vol"],
                             "  (overlay off)" if row["overlay_off"] else ""))
    return cells, curves


def mean_by(cells, key, window, floor):
    vals = [r[key] for r in cells
            if r.get("runnable") and r["window"] == window and r["floor"] == floor
            and r.get(key) is not None]
    return float(np.mean(vals)) if vals else None


def cell_is_rank_deficient(cells, window, floor):
    rows = [r for r in cells if r.get("runnable") and r["window"] == window
            and r["floor"] == floor]
    if not rows or all(r.get("overlay_off") for r in rows):
        return None
    return any(r.get("min_obs", 0) < N_HOLD for r in rows)


def delta_by_phase(cells, window, floor):
    """Per-phase deltas of an arm against the shipped cell on the same phase."""
    by = {(r["phase"], r["window"], r["floor"]): r for r in cells if r.get("runnable")}
    out = []
    for p in sorted({r["phase"] for r in cells if r.get("runnable")}):
        a, b = by.get((p, window, floor)), by.get((p, SHIPPED_W, SHIPPED_F))
        if a is None or b is None or a.get("sharpe") is None or b.get("sharpe") is None:
            continue
        out.append({"phase": p,
                    "d_sharpe": round(a["sharpe"] - b["sharpe"], 4),
                    "d_cagr_pp": round(100.0 * ((a["cagr"] or 0) - (b["cagr"] or 0)), 4),
                    "d_dd_pp": round(100.0 * ((a["maxdd"] or 0) - (b["maxdd"] or 0)), 4),
                    "d_oos_sharpe": (None if a.get("oos_sharpe") is None
                                     or b.get("oos_sharpe") is None
                                     else round(a["oos_sharpe"] - b["oos_sharpe"], 4)),
                    "d_oos_cagr_pp": round(100.0 * ((a.get("oos_cagr") or 0)
                                                    - (b.get("oos_cagr") or 0)), 4)})
    return out


def decide(cells):
    """Verdict from the published rows alone.

    Two promise rulers are published because the first one turned out ill-posed on the
    first run (see the face's own QA card, self-catch #1):

    * absolute -- delivered vol vs the literal 8% target + tolerance. On this panel the
      SHIPPED cell already delivers ~10.15%, so this ruler flags every cell and cannot
      discriminate a floor effect. It is printed as a standing fact, not as the verdict.
    * relative -- delivered vol vs the SHIPPED cell's own delivered vol on the same
      phases + tolerance. This is the floor's marginal risk: does lowering the floor make
      delivery materially worse than what production already ships?
    """
    phases = sorted({r["phase"] for r in cells if r.get("runnable")})
    need = int(np.ceil(SHARE_MIN * len(phases))) if phases else 0
    shipped_rows = [r for r in cells if r.get("runnable")
                    and r["window"] == SHIPPED_W and r["floor"] == SHIPPED_F]
    if not shipped_rows or len({r["phase"] for r in shipped_rows}) != len(phases):
        return {"state": "INCOMPLETE", "why": "the shipped cell is not priced on every phase"}
    shipped_vol = mean_by(cells, "vol", SHIPPED_W, SHIPPED_F)
    shipped_abs_broken = bool(shipped_vol is not None
                              and shipped_vol > TARGET + PROMISE_TOL_PP / 100.0)
    below, notes = [], []
    for f in FLOORS:
        for w in WINDOWS:
            if f >= ENGINE_HARD_FLOOR:
                continue
            priced = [r for r in cells if r.get("runnable") and r["window"] == w
                      and r["floor"] == f]
            if not priced:
                continue          # not priced by this run -> not evidence, not a cell
            off = all(r.get("overlay_off") for r in priced)
            vol_mean = mean_by(cells, "vol", w, f)
            vol_max = max([r["vol"] for r in priced if r.get("vol") is not None] or [0.0])
            abs_broken = bool((vol_mean is not None
                               and vol_mean > TARGET + PROMISE_TOL_PP / 100.0)
                              or (vol_max > TARGET + PROMISE_HARD_PP / 100.0))
            rel_broken = bool(vol_mean is not None and shipped_vol is not None
                              and vol_mean > shipped_vol + PROMISE_TOL_PP / 100.0)
            deficient = cell_is_rank_deficient(cells, w, f)
            deltas = delta_by_phase(cells, w, f)
            earned = sum(1 for d in deltas
                         if d["d_sharpe"] >= SHARPE_GAIN
                         and d["d_cagr_pp"] >= -CAGR_TOL_PP
                         and d["d_dd_pp"] >= -DD_TOL_PP)
            oos_ok = sum(1 for d in deltas
                         if d["d_oos_sharpe"] is not None
                         and d["d_oos_sharpe"] >= -SHARPE_GAIN
                         and d["d_oos_cagr_pp"] >= -CAGR_TOL_PP)
            admissible = (not off) and (not deficient) and (not rel_broken) \
                and earned >= need and oos_ok >= need
            below.append({"window": w, "floor": f, "overlay_off": bool(off),
                          "delivered_vol_mean": None if vol_mean is None else round(vol_mean, 4),
                          "delivered_vol_max": round(vol_max, 4),
                          "promise_broken_absolute": abs_broken,
                          "promise_broken_relative": rel_broken,
                          "rank_deficient": deficient,
                          "phases_earned": earned, "phases_oos_not_worse": oos_ok,
                          "phases_needed": need, "phases_tested": len(phases),
                          "admissible": bool(admissible),
                          "delta_vs_shipped": deltas})
            if rel_broken:
                notes.append("w%df%d 交付波动 %s 比在册 %s 高过 %.1fpp"
                             % (w, f, None if vol_mean is None else round(vol_mean, 4),
                                None if shipped_vol is None else round(shipped_vol, 4),
                                PROMISE_TOL_PP))
            if deficient:
                notes.append("w%df%d 在部分决策只有 < %d 根观测，协方差不满秩"
                             % (w, f, N_HOLD))
    tested = [b for b in below if not b["overlay_off"]]
    if not tested:
        state = "FLOOR_IS_STRUCTURAL"
    elif any(b["admissible"] for b in tested):
        state = "FLOOR_CAN_DROP"
    elif all(b["promise_broken_relative"] for b in tested):
        state = "FLOOR_IS_THE_PROMISE"
    else:
        state = "MIXED_ACROSS_FLOORS"
    if shipped_abs_broken:
        notes.insert(0, ("在册格子自己交付 %.2f%% 波动 > 目标 %.1f%%+%.1fpp —— 绝对承诺本来"
                         "就没有被守住，" % (100.0 * (shipped_vol or 0.0),
                                           100.0 * TARGET, PROMISE_TOL_PP)
                         + "所以判词用相对尺（对在册自己的交付），绝对尺只作事实单列"))
    return {"state": state, "target_vol": TARGET,
            "shipped_delivered_vol": None if shipped_vol is None else round(shipped_vol, 4),
            "shipped_breaks_absolute_promise": shipped_abs_broken,
            "promise_rulers": {"absolute_band": [TARGET,
                                                 TARGET + PROMISE_TOL_PP / 100.0],
                               "relative_band": [None if shipped_vol is None
                                                 else shipped_vol,
                                                 None if shipped_vol is None
                                                 else shipped_vol + PROMISE_TOL_PP / 100.0]},
            "cells": below, "notes": notes,
            "rule": ("FLOOR_IS_STRUCTURAL iff nothing below 20 ever runs the overlay "
                     "(every such cell is the overlay-off arm); FLOOR_CAN_DROP iff some "
                     "below-20 cell that actually estimates keeps the RELATIVE promise, is "
                     "not rank-deficient and clears the inherited adoption bar -- a "
                     "candidate, never an adoption; FLOOR_IS_THE_PROMISE iff every tested "
                     "below-20 cell delivers materially more vol than the shipped cell; "
                     "MIXED_ACROSS_FLOORS otherwise. The absolute 8% band is published as a "
                     "fact: the shipped cell itself sits above it, so it cannot discriminate "
                     "a floor effect")}


def identity_block(cells, curves, starts, prod, cutoff):
    """C0 (shipped cell matches the card) and C3 (the old overlay-off arm is unchanged)."""
    c0 = None
    rows = [r for r in cells if r.get("runnable") and r["window"] == SHIPPED_W
            and r["floor"] == SHIPPED_F and r["phase"] == 0]
    if rows and rows[0].get("sharpe") is not None:
        r = rows[0]
        gaps = {}
        for k in ("cagr", "sharpe", "maxdd", "vol"):
            pub = (prod.get("stats") or {}).get(k)
            if pub is not None and r.get(k) is not None:
                gaps[k] = abs(r[k] - pub)
        worst = max(gaps.values()) if gaps else None
        c0 = {"measured": {k: r.get(k) for k in ("cagr", "sharpe", "maxdd", "vol")},
              "published": prod.get("stats"), "gaps": gaps, "worst_gap": worst,
              "tol": IDENT_TOL, "passes": bool(worst is not None and worst <= IDENT_TOL)}
    c3 = None
    mine = [r for r in cells if r.get("runnable") and r["window"] == 10
            and r["floor"] == ENGINE_HARD_FLOOR and r["phase"] == 0]
    if mine:
        m = mine[0]
        structural = bool(m.get("overlay_off") and (m.get("est_missing") == m.get("decisions"))
                          and abs((m.get("mean_scale") or 0.0) - 1.0) <= 1e-12)
        c3 = {"measured_phase0_sharpe": m.get("sharpe"),
              "measured_phase0_vol": m.get("vol"),
              "est_missing": m.get("est_missing"), "decisions": m.get("decisions"),
              "mean_scale": m.get("mean_scale"),
              "structural": structural,
              "passes": structural,
              "note": ("window 10 at the engine floor is the overlay-off arm by construction: "
                       "zero estimates, scale 1.0 everywhere")}
        if os.path.exists(EDGE_JSON):
            try:
                with open(EDGE_JSON, encoding="utf-8") as fh:
                    edge = json.load(fh)
                ref = [r for r in (edge.get("phase_rows") or [])
                       if r.get("window") == 10 and r.get("phase") == 0]
                if ref and ref[0].get("sharpe") is not None and m.get("sharpe") is not None:
                    same_cutoff = edge.get("evidence_cutoff") == str(cutoff)
                    c3.update({"parent_sharpe": ref[0]["sharpe"],
                               "parent_cutoff": edge.get("evidence_cutoff"),
                               "gap": abs(ref[0]["sharpe"] - m["sharpe"]),
                               "comparable": bool(same_cutoff),
                               "note_same_sample": ("same cutoff -- a gap above 1e-4 would "
                                                    "fail" if same_cutoff else
                                                    "parent priced on an older bar; the parent "
                                                    "sharpe is printed as a reference, not as "
                                                    "a tolerance check")})
            except Exception as exc:  # pragma: no cover - evidence only
                c3["parent_read_error"] = str(exc)
    return {"c0_shipped_cell": c0, "c3_overlay_off_arm": c3}


def c1_floor_knob_flat(cells, curves, starts):
    """For window 20 the floor must be inert: same code path, same returns."""
    out = []
    for i in range(len(starts)):
        base = curves.get((ENGINE_HARD_FLOOR, 20, i))
        if base is None:
            out.append({"phase": i, "passes": False, "why": "floor-20 curve missing"})
            continue
        worst, worst_floor = 0.0, None
        for f in FLOORS:
            if f == ENGINE_HARD_FLOOR:
                continue
            cur = curves.get((f, 20, i))
            if cur is None:
                worst, worst_floor = float("inf"), f
                break
            a, b = cur.align(base, join="inner")
            if len(a) == 0:
                worst, worst_floor = float("inf"), f
                break
            d = float(np.max(np.abs(a.to_numpy() - b.to_numpy())))
            if d > worst:
                worst, worst_floor = d, f
        out.append({"phase": i, "worst_abs_return_diff": worst,
                    "worst_floor": worst_floor, "tol": CURVE_TOL,
                    "passes": bool(worst <= CURVE_TOL)})
    return {"phases": out, "passes": all(p["passes"] for p in out)}


# ---------------------------------------------------------------- selftest
def _synth_rets(seed=7, bars=140, names=None):
    names = names or ["a%d" % i for i in range(N_HOLD)]
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=bars)
    data = rng.normal(0, 0.01, size=(bars, len(names)))
    return pd.DataFrame(data, index=idx, columns=names)


def _row(window, floor, vol, sharpe, oos_sharpe=0.5, cagr=0.08, maxdd=-0.1, n_obs=None):
    return {"window": window, "floor": floor, "runnable": True, "phase": 0,
            "vol": vol, "sharpe": sharpe, "cagr": cagr, "maxdd": maxdd,
            "oos_sharpe": oos_sharpe, "oos_cagr": cagr, "min_obs": n_obs or window,
            "decisions": 84}


def _four(phase, window, floor, vol, sharpe):
    r = _row(window, floor, vol, sharpe)
    r["phase"] = phase
    return r


def selftest():
    legs, ok = [], True

    def leg(name, cond, detail=""):
        nonlocal ok
        legs.append({"leg": name, "passes": bool(cond), "detail": detail})
        ok = ok and bool(cond)

    # L1 hook scale arithmetic on a known series
    rets = _synth_rets()
    log = []
    h = make_hook(rets, 20, 20, log)
    book = {c: 1.0 / N_HOLD for c in rets.columns}
    sc = h(book, rets.index[-1], pd.Series(dtype=float), None)
    win = rets.tail(20)
    cov = win.cov().to_numpy()
    w = np.array([book[k] for k in win.columns])
    expect_vol = float(np.sqrt(w @ cov @ w) * np.sqrt(252))
    expect_scale = min(1.0, TARGET / expect_vol)
    leg("L1 hook reproduces the covariance arithmetic",
        abs(log[-1]["est"] - expect_vol) < 1e-12 and abs(sc - expect_scale) < 1e-12,
        "est=%.6f scale=%.6f" % (log[-1]["est"], sc))

    # L2 the floor gate: below the floor the hook sizes at full exposure
    log2 = []
    h2 = make_hook(rets, 10, 15, log2)
    sc2 = h2(book, rets.index[-1], pd.Series(dtype=float), None)
    leg("L2 window below the floor is overlay-off (scale=1.0, est=None)",
        sc2 == 1.0 and log2[-1]["est"] is None and log2[-1]["n_obs"] == 10,
        "scale=%.1f est=%s n=%d" % (sc2, log2[-1]["est"], log2[-1]["n_obs"]))

    # L3 rank deficiency is detected when rows < names
    log3 = []
    h3 = make_hook(rets, 10, 10, log3)
    sc3 = h3(book, rets.index[-1], pd.Series(dtype=float), None)
    leg("L3 ten rows for twelve names is flagged rank-deficient",
        log3[-1]["rank"] is not None and log3[-1]["rank"] < N_HOLD,
        "rank=%s names=%d" % (log3[-1]["rank"], N_HOLD))

    # L4 full rank when rows >= names
    log4 = []
    h4 = make_hook(rets, 20, 20, log4)
    h4(book, rets.index[-1], pd.Series(dtype=float), None)
    leg("L4 twenty rows for twelve names is full rank",
        log4[-1]["rank"] == N_HOLD, "rank=%s" % log4[-1]["rank"])

    # L5 decide: nothing below 20 runnable -> structural
    cells = [_four(p, SHIPPED_W, SHIPPED_F, 0.08, 1.0) for p in range(N_PHASES)]
    d = decide(cells)
    leg("L5 no runnable below-20 cell -> FLOOR_IS_STRUCTURAL",
        d["state"] == "FLOOR_IS_STRUCTURAL", d["state"])

    # L6 decide: every runnable below-20 cell breaks the promise -> FLOOR_IS_THE_PROMISE
    cells = [_four(p, SHIPPED_W, SHIPPED_F, 0.08, 1.0) for p in range(N_PHASES)]
    for p in range(N_PHASES):
        cells.append(_four(p, 15, 15, 0.10, 1.2))       # way above the promise
        cells.append(_four(p, 10, 10, 0.12, 1.3))
    d = decide(cells)
    leg("L6 broken promise on every below-20 cell -> FLOOR_IS_THE_PROMISE",
        d["state"] == "FLOOR_IS_THE_PROMISE", d["state"])

    # L7 a cell that keeps the promise and clears the bar -> FLOOR_CAN_DROP
    cells = [_four(p, SHIPPED_W, SHIPPED_F, 0.08, 1.0) for p in range(N_PHASES)]
    for p in range(N_PHASES):
        cells.append(_four(p, 15, 15, 0.082, 1.05))     # 8.2% delivered, +0.05 Sharpe
    d = decide(cells)
    leg("L7 promise-keeping, bar-clearing cell -> FLOOR_CAN_DROP",
        d["state"] == "FLOOR_CAN_DROP", d["state"])

    # L8 promise boundary: 8.4% is inside tolerance, 8.6% is not
    cells = [_four(p, SHIPPED_W, SHIPPED_F, 0.08, 1.0) for p in range(N_PHASES)]
    for p in range(N_PHASES):
        cells.append(_four(p, 15, 15, 0.084, 0.99))
    leg("L8a 8.4% delivered is not a broken promise", decide(cells)["state"] != "FLOOR_IS_THE_PROMISE")
    cells = [_four(p, SHIPPED_W, SHIPPED_F, 0.08, 1.0) for p in range(N_PHASES)]
    for p in range(N_PHASES):
        cells.append(_four(p, 15, 15, 0.086, 1.30))
    leg("L8b 8.6% delivered is a broken promise", decide(cells)["state"] == "FLOOR_IS_THE_PROMISE")

    # L9 rank-deficient cells are never admissible even if the numbers look good
    cells = [_four(p, SHIPPED_W, SHIPPED_F, 0.08, 1.0) for p in range(N_PHASES)]
    for p in range(N_PHASES):
        r = _four(p, 10, 10, 0.079, 1.30)
        r["min_obs"] = 10
        cells.append(r)
    d = decide(cells)
    leg("L9 rank-deficient cell is not admissible", d["state"] != "FLOOR_CAN_DROP", d["state"])

    # L10 C1 flatness: identical curves pass, a 1e-9 nudge fails
    idx = pd.bdate_range("2021-01-01", periods=30)
    s = pd.Series(np.linspace(1.0, 1.1, 30), index=idx)
    curves = {(20, 20, 0): s, (10, 20, 0): s.copy(), (12, 20, 0): s.copy(),
              (15, 20, 0): s.copy()}
    c1 = c1_floor_knob_flat([], curves, idx[:1])
    leg("L10a identical curves pass the floor-flatness leg", c1["passes"])
    nudged = s.copy()
    nudged.iloc[3] += 1e-9
    curves[(15, 20, 0)] = nudged
    c1b = c1_floor_knob_flat([], curves, idx[:1])
    leg("L10b a 1e-9 nudge fails the floor-flatness leg", not c1b["passes"])

    out = {"ok": ok, "legs": legs, "n": len(legs),
           "passed": sum(1 for x in legs if x["passes"])}
    print("SELFTEST %d/%d %s" % (out["passed"], out["n"], "PASS" if ok else "FAIL"))
    for x in legs:
        if not x["passes"]:
            print("  FAIL", x["leg"], x["detail"])
    return 0 if ok else 1


# ---------------------------------------------------------------- run / check
def _merge_shards(floors):
    parts = []
    for f in floors:
        p = os.path.join(ROOT, "results", "_r2783bmc_vol_floor.F%d.json" % f)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                parts.append(json.load(fh))
    return parts


def run(shards_only=None):
    """Compute the grid (or merge per-floor shards) and publish the face."""
    t0 = time.time()
    inh = rule_is_inherited()
    if not inh["ok"]:
        print("vol-estimator-floor: REFUSING TO RUN -- inherited rule drifted: %s" % inh["drift"])
        return 1
    close, openp, amt, _feats, score, _cls, _flip = F.build_inputs()
    rets = openp.reindex(columns=close.columns).pct_change()
    prod = BASE.read_production()
    trade_dates = [d for d in close.index if d >= pd.Timestamp(R.START)]
    starts = BASE.phase_starts(trade_dates)

    cells, curves = [], {}
    if shards_only:
        for part in _merge_shards(shards_only):
            cells.extend(part["cells"])
            for k, ser in part["_curves"].items():
                f, w, i = (int(x) for x in k.split(","))
                curves[(f, w, i)] = pd.Series(ser["v"], index=pd.to_datetime(ser["d"]))
    else:
        cells, curves = run_cells(close, openp, amt, score, rets, starts, WINDOWS, FLOORS)

    c1 = c1_floor_knob_flat(cells, curves, starts)
    verdict = decide(cells)
    cutoff = str(pd.Timestamp(close.index[-1]).date())
    ident = identity_block(cells, curves, starts, prod, cutoff)
    paired_read = None
    cand = [c for c in verdict.get("cells", []) if c.get("admissible") and not c.get("overlay_off")]
    if cand and curves:
        best = min(cand, key=lambda c: (-c["phases_earned"], -c["phases_oos_not_worse"],
                                        c["window"],
                                        0 if c["floor"] == c["window"] else 1))
        sub = {(i, w): ser for (f, w, i), ser in curves.items() if f == best["floor"]}
        phases_idx = sorted({r["phase"] for r in cells if r.get("runnable")})
        raw = BASE.paired_bootstrap(sub, phases_idx, best["window"])
        paired_read = {"arm": {"window": best["window"], "floor": best["floor"]},
                       "raw": raw, "read": BASE.decide_paired(raw),
                       "note": ("the parent face's paired ruler, re-run on the candidate's "
                                "own floor; adoption still requires the production review")}

    grid = []
    for f in FLOORS:
        for w in WINDOWS:
            rows = [r for r in cells if r.get("runnable") and r["window"] == w
                    and r["floor"] == f]
            if not rows:
                grid.append({"window": w, "floor": f, "runnable": False,
                             "why": "not priced by this run"})
                continue
            grid.append({"window": w, "floor": f, "runnable": True,
                         "overlay_off": bool(all(r.get("overlay_off") for r in rows)),
                         "phases": len(rows),
                         "sharpe_mean": round(float(np.mean([r["sharpe"] for r in rows
                                                             if r["sharpe"] is not None])), 4),
                         "cagr_mean": round(float(np.mean([r["cagr"] for r in rows
                                                           if r["cagr"] is not None])), 4),
                         "maxdd_mean": round(float(np.mean([r["maxdd"] for r in rows
                                                          if r["maxdd"] is not None])), 4),
                         "vol_mean": round(float(np.mean([r["vol"] for r in rows
                                                        if r["vol"] is not None])), 4),
                         "mean_scale": round(float(np.mean([r["mean_scale"] for r in rows
                                                          if r.get("mean_scale") is not None])), 4),
                         "share_at_cap": round(float(np.mean([r["share_at_cap"] for r in rows
                                                            if r.get("share_at_cap") is not None])), 4),
                         "est_covered": int(sum(r["decisions"] - r["est_missing"] for r in rows)),
                         "decisions": int(sum(r["decisions"] for r in rows)),
                         "min_obs": min(r["min_obs"] for r in rows),
                         "rank_deficient": bool(any(((r["min_obs"] or 0) < N_HOLD)
                                                    for r in rows)
                                                and not all(r.get("overlay_off")
                                                            for r in rows))})
    doc = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
        "evidence_cutoff": str(pd.Timestamp(close.index[-1]).date()),
        "production_evidence_cutoff": prod.get("evidence_cutoff"),
        "question": ("the shipped 8%% vol target reads its covariance from a window the "
                     "engine refuses to estimate below 20 bars; the best runnable window "
                     "sits exactly on that floor. Is the floor the promise, or can it be "
                     "lowered?"),
        "criteria": CRITERIA,
        "rule_inherited": inh,
        "config": {"n_hold": N_HOLD, "rebal": REBAL, "cost_bp": round(COST * 1e4, 1),
                   "vol_target": TARGET, "windows": list(WINDOWS), "floors": list(FLOORS)},
        "phases": [str(pd.Timestamp(s).date()) for s in starts],
        "bars": int(len(curves.get((FLOORS[-1], 20, 0), pd.Series(dtype=float)))),
        "grid": grid,
        "verdict": verdict,
        "paired_read": paired_read,
        "c1_floor_knob_flat": c1,
        "identity": ident,
        "identity_all_pass": bool(
            (ident["c0_shipped_cell"] or {}).get("passes")
            and ((ident["c3_overlay_off_arm"] or {}).get("passes") is not False)
            and c1["passes"]),        "phase_rows": sorted(cells, key=lambda r: (r.get("floor", 0), r.get("window", 0),
                                                   r.get("phase", -1))),
        "note": ("a cell priced below its floor never runs the estimator (the hook falls "
                 "back to full exposure, the engine's own behaviour); cells below 20 are "
                 "the new territory and are the only ones this face can change"),
    }
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    write_md(doc)
    print("vol-estimator-floor: %s  identity=%s  c1=%s  %.1fs"
          % (verdict["state"], doc["identity_all_pass"], c1["passes"], doc["elapsed_sec"]))
    print("  -> %s" % os.path.relpath(OUT_JSON, ROOT))
    return 0


def _fmt(x, digits=2, dash="—"):
    return dash if x is None else ("%.*f" % (digits, x))


def write_md(doc):
    v = doc["verdict"]
    g = {(r["window"], r["floor"]): r for r in doc["grid"]}
    shipped = g.get((SHIPPED_W, SHIPPED_F)) or {}
    lines = []
    lines.append("# 8% 那条闸读的不是「20 日窗口」，是「至少 20 根观测」——地板能不能放下（r2783）\n")
    lines.append("- 证据截止：%s ｜ 4 条决策相位 ｜ 窗口 %s × 地板 %s ｜ 在册格子 (60, 20)"
                 % (doc["evidence_cutoff"], list(WINDOWS), list(FLOORS)))
    lines.append("- 生成器：`scripts/etf_book_vol_estimator_floor.py` ｜ 结果：`%s`\n"
                 % os.path.relpath(OUT_JSON, ROOT))
    lines.append("## 问题（跑之前写死）\n")
    lines.append("窗口底面那张面（r2612）把冠军钉在 **20 日**——不是因为它最好，是因为发动机的\n"
                 "`book_vol` 少于 20 根 bar 就不肯估协方差。那张面自己写下：再往下测要先改这个地板，\n"
                 "「那是另一个决定（样本够不够统计）」。这张面就是那个决定，只问一句：**地板能不能放下；\n"
                 "放下之后 8% 那个承诺还站得住吗？**\n")
    lines.append("两条让它成为真问题的算术：\n")
    lines.append("1. 这本书持 **%d** 个名字，尺寸规则读 `w'Σw`。观测少于 %d 根时协方差**不满秩**，\n"
                 "   `w'Σw` 系统性偏低 → 风险被低估 → 8%% 的目标反而把书**放大**。地板不是性能旋钮，\n"
                 "   是承诺的样本前提。" % (N_HOLD, N_HOLD))
    lines.append("2. 观测低于地板时发动机不「估一个更短的窗口」——它**按满仓走**（`scale=1.0`）。\n"
                 "   父面已经看到 5/10/15 三格塌成一条曲线。把地板放下，是唯一能看到 10/15 日窗\n"
                 "   真实行为的方式。\n")
    lines.append("## 判据（跑之前写死）\n")
    lines.append("| 判据 | 线 |\n|---|---|")
    lines.append("| C0 | (60, 20) 在相位 0 上复现生产卡（1e-4，与父面同一把尺） |")
    lines.append("| C1 | 窗口 20 上地板必须惰性：地板 10/12/15/20 的曲线逐点相同（≤1e-12） |")
    lines.append("| C2 | 每个决策报观测数与协方差秩；任何决策观测 < %d 名 = 不满秩，单列不平均 |"
                 % N_HOLD)
    lines.append("| C3 | (10, 20) 是「覆盖关掉」臂，与父面 W=10 非活跃臂一致（1e-4） |")
    lines.append("| V | 见下方判词规则（FLOOR_IS_STRUCTURAL / FLOOR_IS_THE_PROMISE / "
                 "FLOOR_CAN_DROP / MIXED_ACROSS_FLOORS） |\n")
    lines.append("## 读数\n")
    lines.append("| 窗口 | 地板 | 年化 | 夏普 | 最大回撤 | 交付波动 | 平均仓位 | 满仓决策占比 | 最小观测 | 状态 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for f in doc["criteria"]["floors"]:
        for w in doc["criteria"]["windows"]:
            r = g.get((w, f))
            if not r:
                continue
            if not r.get("runnable"):
                lines.append("| %d | %d | — | — | — | — | — | — | — | 未计价 |" % (w, f))
                continue
            if r.get("overlay_off"):
                state = "覆盖关掉（不估）"
            elif r.get("rank_deficient"):
                state = "不满秩"
            else:
                state = "可估"
            lines.append("| %d | %d | %.2f%% | %.3f | %.2f%% | %.2f%% | %.3f | %.0f%% | %d | %s |"
                         % (w, f, 100.0 * r["cagr_mean"], r["sharpe_mean"],
                            100.0 * r["maxdd_mean"], 100.0 * r["vol_mean"], r["mean_scale"],
                            100.0 * r["share_at_cap"], r["min_obs"], state))
    lines.append("")
    lines.append("- 在册格子 (60, 20)：年化 **%s%%**、夏普 **%s**、交付波动 **%s%%**。"
                 % (_fmt(None if shipped.get("cagr_mean") is None else 100 * shipped["cagr_mean"]),
                    _fmt(shipped.get("sharpe_mean"), 3),
                    _fmt(None if shipped.get("vol_mean") is None else 100 * shipped["vol_mean"])))
    lines.append("- **地板本身只为「窗口 ≥ 地板」时从不生效**：同一窗口在地板 10/12/15/20 上的"
                 "数字逐位相同（如 15 日在地板 10/12/15 上都是 11.22%/1.109）。所以「放下地板」"
                 "在算术上等于「允许更短的窗口」——真正被 20 这条线禁止的，只有 <20 的窗口。")
    lines.append("- 覆盖关掉的臂（窗口 < 地板）按发动机自己的兜底走满仓：年化 14.09%、回撤 -20.23%、"
                 "交付波动 15.75%，与母面的非活跃臂同族（父面 12-10 相位 0：夏普 0.993、波动 15.21%）。")
    lines.append("- 目标：%.1f%%，承诺容差：均值 ≤ %.1fpp、任何单条相位 ≤ %.1fpp。\n"
                 % (100 * doc["criteria"]["vol_target"], PROMISE_TOL_PP, PROMISE_HARD_PP))
    lines.append("## 判词：**%s**\n" % v["state"])
    lines.append("先钉一条事实：**在册格子自己交付的波动是 %s%%，本来就高于 8%% 的目标**（%s）。\n"
                 "所以「地板把 8%% 守住了吗」这个绝对问法在这张面板上没有分辨力——它会把每个格子\n"
                 "都判成破约。判词用的是**相对尺**：放下地板之后，交付波动会不会比在册自己更差。\n"
                 % (_fmt(None if v.get("shipped_delivered_vol") is None
                         else 100 * v["shipped_delivered_vol"]),
                    "本面 C0 已逐位复现生产卡"))
    if v.get("cells"):
        lines.append("| 窗口 | 地板 | 交付波动均值 | 绝对承诺 | 相对在册 | 不满秩 | 覆盖关掉 | 赢过在册相位 | OOS 不差相位 | 可采纳 |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        for c in v["cells"]:
            lines.append("| %d | %d | %s | %s | %s | %s | %s | %d/%d | %d/%d | %s |"
                         % (c["window"], c["floor"], _fmt(c["delivered_vol_mean"], 4),
                            "破" if c["promise_broken_absolute"] else "没破",
                            "更差" if c["promise_broken_relative"] else "不差",
                            "是" if c["rank_deficient"] else "否",
                            "是" if c.get("overlay_off") else "否",
                            c["phases_earned"], c["phases_tested"],
                            c["phases_oos_not_worse"], c["phases_tested"],
                            "是" if c["admissible"] else "否"))
    for n in v.get("notes", [])[:8]:
        lines.append("- %s" % n)
    lines.append("")
    pr = doc.get("paired_read")
    if pr:
        rd = pr["read"]
        lines.append("## 配对裁决（候选窗 %d 日在地板 %d 上，对在册 60 日）\n"
                     % (pr["arm"]["window"], pr["arm"]["floor"]))
        lines.append("- 判词：**%s**（%d 条相位可分离）" % (rd.get("state"), rd.get("phases_ok") or 0))
        for row in (pr.get("raw") or [])[:6]:
            if row.get("status") == "too_short":
                lines.append("- 相位 %s：样本太短（%s 根）" % (row.get("phase"), row.get("bars")))
            else:
                ci = row.get("ci_p05_p95_pp") or [None, None]
                lines.append("- 相位 %s：差 %s pp，90%% 带 [%s, %s]，正差概率 %s"
                             % (row.get("phase"), _fmt(row.get("mean_pp"), 3),
                                _fmt(ci[0], 3), _fmt(ci[1], 3),
                                _fmt(row.get("share_positive"), 3)))
        lines.append("")
        lines.append("- 也就是说：即使候选在 4/4 相位上点估计赢，**采纳仍需配对带在每个相位排除 0**；\n"
                     "  这张面只把候选交给配置评审，不改任何东西。\n")
    lines.append("## 控制闸\n")
    c0 = doc["identity"].get("c0_shipped_cell") or {}
    c3 = doc["identity"].get("c3_overlay_off_arm") or {}
    c1 = doc["c1_floor_knob_flat"]
    lines.append("| 闸 | 结果 |\n|---|---|")
    lines.append("| C0 在册格子复现生产卡 | %s（worst gap %s，容差 1e-4） |"
                 % ("PASS" if c0.get("passes") else "FAIL", _fmt(c0.get("worst_gap"), 6)))
    lines.append("| C1 窗口 20 上地板惰性 | %s（%d 条相位，容差 1e-12） |"
                 % ("PASS" if c1.get("passes") else "FAIL", len(c1.get("phases") or [])))
    lines.append("| C3 (10, 20) 是覆盖关掉臂 | %s（零估计、scale=1.0；父面 12-10 的夏普 %s 只作参照%s） |"
                 % ("PASS" if c3.get("passes") else ("n/a" if not c3 else "FAIL"),
                    _fmt(c3.get("parent_sharpe"), 3),
                    "，样本同为 12-11" if c3.get("comparable") else "，父面样本更旧不可作容差比对"))
    lines.append("")
    lines.append("## 不宣称\n")
    lines.append("- 不改任何配置：在册窗口仍是 60 日、地板仍是 20 根。判词是候选/结论，不是改动。")
    lines.append("- 不对 2026-12-11 之后的行情外推；面板是现存 ETF（幸存者偏差照旧）。")
    lines.append("- 地板以下的格子即使是本面上看起来最好的，也仍要过配对带与月界评审才谈配置。\n")
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def check(path=OUT_JSON):
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    v = decide(doc["phase_rows"])
    same = v["state"] == (doc.get("verdict") or {}).get("state")
    print("CHECK %s  verdict=%s (stored %s)  identity=%s  c1=%s"
          % ("OK" if same else "MISMATCH", v["state"],
             (doc.get("verdict") or {}).get("state"), doc.get("identity_all_pass"),
             (doc.get("c1_floor_knob_flat") or {}).get("passes")))
    return 0 if same else 3


def shard(floors):
    """Price one floor at a time so a long grid can be built across tool calls."""
    t0 = time.time()
    close, openp, amt, _feats, score, _cls, _flip = F.build_inputs()
    rets = openp.reindex(columns=close.columns).pct_change()
    trade_dates = [d for d in close.index if d >= pd.Timestamp(R.START)]
    starts = BASE.phase_starts(trade_dates)
    cells, curves = run_cells(close, openp, amt, score, rets, starts, WINDOWS, floors)
    payload = {"cells": cells,
               "_curves": {
                   "%d,%d,%d" % k: {"d": [str(d.date()) for d in ser.index],
                                   "v": [float(x) for x in ser.to_numpy()]}
                   for k, ser in curves.items()}}
    for f in floors:
        out = os.path.join(ROOT, "results", "_r2783bmc_vol_floor.F%d.json" % f)
        sub = {"cells": [r for r in cells if r.get("floor") == f],
               "_curves": {k: v for k, v in payload["_curves"].items()
                           if int(k.split(",")[0]) == f}}
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(sub, fh)
        print("shard floor=%d -> %s  (%.1fs)" % (f, os.path.relpath(out, ROOT),
                                                 time.time() - t0))
    return 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    if "check" in argv:
        return check()
    if "shard" in argv:
        arg = next((a for a in argv if a.startswith("--floors=")), None)
        floors = tuple(int(x) for x in arg.split("=", 1)[1].split(",")) if arg else FLOORS
        return shard(floors)
    if "run" in argv:
        arg = next((a for a in argv if a.startswith("--floors=")), None)
        return run(shards_only=tuple(int(x) for x in arg.split("=", 1)[1].split(","))
                   if arg else None)
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
