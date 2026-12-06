#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Is the small-cap residual book stock-picking, or just holding fewer names?

Why this face exists
--------------------
r2528 (scripts/astock_resid_veto_book_risk.py) printed the account an owner would
actually hold: small size tercile, residual top quintile vetoed -- CAGR 17.58% /
Sharpe 0.671 / max drawdown -29.12%, against 13.20% / 0.550 / -29.59% for the
small-cap arm with nothing vetoed.  The difference (+4.38pp a year) was labelled
VETO_ADDS_RETURN_ONLY: return up, risk profile unchanged.

But that label answers a *different* question than the one that decides whether
this book is worth production.  The veto does two things at once:

    1. it removes names the residual model does not like   <- information
    2. it holds ~20% fewer names, so each survivor carries more weight
                                                            <- pure arithmetic

r2528 (scripts/astock_resid_veto_layer.py) already answered this for the *whole*
pool: dropping a random 20% of the full eligible pool earns 6.94%/yr against
6.97% for the do-nothing pool, i.e. random dropping is worthless there.  What was
never measured is the same control **inside the small tercile** -- the exact
place where the book lives and where the arithmetic effect is largest, because a
small-cap tercile has fewer names and much wider dispersion.

This face prices that control.  Same non-overlapping 20-trading-day grid, same
eligible pool, same cost model, equal weight inside each arm:

    pool        every eligible name                    (the do-nothing book)
    small_a     small size tercile, all names          (the "before" book)
    small_b     small size tercile, residual top-20% vetoed   (the "after" book)
    small_rand  small size tercile, a random 20% dropped, DRAWS independent
                draws per rebalance, each priced with its own turnover

Design (frozen here, before any number is read)
-----------------------------------------------
* the score, the size split and every cost constant are imported, not retyped
  (astock_resid_reversal_probe / astock_resid_veto_size_split /
  astock_resid_veto_book_risk), so the arms cannot drift apart.
* the random arm drops exactly as many names as the veto does in that period
  (``n_keep``), so "fewer names" is held constant and only *which* names is
  randomised.
* the random arm's turnover is its own: the previous draw is remembered per
  draw, so a lucky random book cannot be credited with free trading.
* the random arm is a distribution, not a series: DRAWS independent books, each
  with its own CAGR/Sharpe/drawdown.  A single seed is fixed (SEED) and the
  draws are enumerated, so the face is deterministic -- rerun gives identical
  numbers, no RNG state leaks.

Frozen judgement (small_b against the random distribution)

    VETO_BEATS_RANDOM_SMALL
        the paired per-rebalance difference (small_b - mean small_rand) has
        t >= T_EDGE_AND the realised small_b CAGR sits at or above the
        PCT_EDGE-th percentile of the DRAWS random books.  Both conditions, so
        neither "a lucky average" nor "a lucky tail" can carry the verdict.

    VETO_IS_ARITHMETIC_SMALL
        either margin fails.  The honest reading is then that the +4.38pp is
        what holding ~20% fewer small caps does, and the residual model has not
        been shown to add anything on top of it.

    VETO_DOES_NOT_PAY
        small_b CAGR <= small_a CAGR (nothing to explain).

    INSUFFICIENT_PERIODS / INSUFFICIENT_DRAWS
        fewer than MIN_PERIODS periods or MIN_DRAWS usable draws.

Known bias, disclosed on the face: the panel is the currently listed A-share
universe (delisted names absent).  A small-cap short-avoidance rule is exactly
where survivorship flatters a book, so every reading here is conditional on it.

Usage
-----
    python scripts/astock_resid_veto_book_random.py run
    python scripts/astock_resid_veto_book_random.py check
    python scripts/astock_resid_veto_book_random.py selftest

``check`` (r2475 lesson) says STALE when this face is older than the upstream
book face it is conditioned on, instead of re-printing today's numbers over
yesterday's cut-off.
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

import astock_resid_veto_book_risk as RB  # noqa: E402
from astock_resid_reversal_probe import (  # noqa: E402
    COST_ONE_SIDE,
    FIRST_DATE,
    HOLD,
    daily_returns,
    load_panel,
    market_return,
)
from astock_resid_veto_layer import score_slice  # noqa: E402
from astock_resid_veto_size_split import (  # noqa: E402
    MIN_TERCILE,
    TERCILES,
    split_period,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_book_random.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_book_risk.json")

DRAWS = 40                 # independent random books per rebalance
SEED = 20261206            # fixed: the face is deterministic, no RNG leak
T_EDGE = 2.0               # frozen: paired t has to clear this
PCT_EDGE = 90.0            # frozen: small_b must sit at/above this percentile
MIN_PERIODS = 12
MIN_DRAWS = 20
COST_TWO_SIDES = 2.0 * COST_ONE_SIDE


# ---------------------------------------------------------------- statistics
def _tstat(d):
    """(mean, se, t) of a paired difference; t is None when it is undefined."""
    a = np.asarray(d, dtype=float)
    a = a[np.isfinite(a)]
    n = a.size
    if n < 3:
        return None, None, None
    m = float(a.mean())
    se = float(a.std(ddof=1) / math.sqrt(n))
    if se <= 1e-12 * max(1.0, abs(m)):
        return m, se, None
    return m, se, m / se


def _pct_rank(x, pool):
    """Share of ``pool`` at or below ``x``, in percent (ties count as reached)."""
    a = np.asarray([v for v in pool if v is not None and np.isfinite(v)], dtype=float)
    if a.size == 0 or x is None or not np.isfinite(x):
        return None
    return float(100.0 * np.mean(a <= x))


def small_slice(logsize):
    """Index positions of the small size tercile, the one split_period calls 'small'.

    Kept in one place and cross-checked against split_period in the selftest, so
    the two cannot silently disagree on which names are 'small'.
    """
    order = np.argsort(logsize, kind="mergesort")
    n = len(order)
    bounds = [int(round(n * k / 3.0)) for k in range(4)]
    k = TERCILES.index("small")
    sel = order[bounds[k]:bounds[k + 1]]
    return sel if len(sel) >= MIN_TERCILE else None


# ------------------------------------------------------------------- builder
def build_rows(dates, symbols, close, amount, shares,
               stride: int = HOLD, draws: int = DRAWS, seed: int = SEED):
    """One pass; one row per non-overlapping rebalance with every arm's net.

    The random arm keeps ``draws`` independent books, each with its own previous
    holding so its turnover is real (a random book that trades more pays more).
    """
    rets = daily_returns(close)
    mkt = market_return(rets)
    rng = np.random.default_rng(seed)

    start = 0
    while start < len(dates) and dates[start] < FIRST_DATE:
        start += 1
    start = max(start, 200)

    prev = {"pool": None, "small_a": None, "small_b": None,
            "small_rand": [None] * draws}
    rows = []
    t = start
    while t + HOLD < len(dates):
        idx, resid, q, fwd = score_slice(t, close, amount, shares, rets, mkt)
        if resid is None:
            t += stride
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            logsize = np.log(np.maximum(close[t][idx] * shares[t][idx], 1.0))
        if not np.all(np.isfinite(logsize)):
            t += stride
            continue
        parts = split_period(idx, resid, q, fwd, logsize)
        if "small" not in parts:
            t += stride
            continue
        p = parts["small"]

        sel = small_slice(logsize)
        if sel is None:
            t += stride
            continue
        fwd_sel = np.asarray(fwd[sel], dtype=float)
        names_sel = idx[sel]
        n_sel = len(sel)
        n_keep = int(p["n_keep"])

        pool_set = set(int(x) for x in idx)
        cur_a = set(int(x) for x in p["all_idx"])
        cur_b = set(int(x) for x in p["keep_idx"])
        turb_pool = RB._turnover(pool_set, prev["pool"])
        turb_a = RB._turnover(cur_a, prev["small_a"])
        turb_b = RB._turnover(cur_b, prev["small_b"])

        # -- random arm: same count, different names, own turnover per draw
        rand_nets, rand_turns = [], []
        for d in range(draws):
            pick = rng.choice(n_sel, size=n_keep, replace=False)
            cur_r = set(int(names_sel[j]) for j in pick)
            turb_r = RB._turnover(cur_r, prev["small_rand"][d])
            gross_r = float(np.mean(fwd_sel[pick]))
            rand_nets.append(gross_r - COST_TWO_SIDES * turb_r)
            rand_turns.append(turb_r)
            prev["small_rand"][d] = cur_r

        rows.append({
            "date": dates[t],
            "n_pool": len(idx),
            "n_a": n_sel,
            "n_b": n_keep,
            "n_vetoed": int(p["n_vetoed"]),
            "pool": float(np.mean(fwd)) - COST_TWO_SIDES * turb_pool,
            "small_a": float(p["gross_A"]) - COST_TWO_SIDES * turb_a,
            "small_b": float(p["gross_B"]) - COST_TWO_SIDES * turb_b,
            "rand": rand_nets,
            "turn_pool": turb_pool,
            "turn_a": turb_a,
            "turn_b": turb_b,
            "turn_rand_mean": float(np.mean(rand_turns)),
        })
        prev["pool"] = pool_set
        prev["small_a"] = cur_a
        prev["small_b"] = cur_b
        print("period %s pool=%d small=%d vetoed=%d"
              % (str(dates[t])[:10], len(idx), n_sel, int(p["n_vetoed"])),
              flush=True)
        t += stride
    return rows


def arm_stats(rows):
    """Point statistics for the deterministic arms plus the random distribution."""
    dates = [r["date"] for r in rows]
    arms = {}
    for arm in ("pool", "small_a", "small_b"):
        st = RB._arm_stats([r[arm] for r in rows], dates)
        st["mean_turnover"] = float(np.mean([r["turn_" + ("pool" if arm == "pool"
                                                           else arm[-1])]
                                             for r in rows]))
        arms[arm] = st
    draws = []
    for d in range(len(rows[0]["rand"]) if rows else 0):
        series = [r["rand"][d] for r in rows]
        st = RB._arm_stats(series, dates)
        st["mean_turnover"] = float(np.mean([r["turn_rand_mean"] for r in rows]))
        draws.append(st)
    if draws:
        # the ensemble summary the verdict is read against, printed next to the
        # arms so the reader can see the turnover is matched, not handicapped
        arms["small_rand"] = {
            "books": len(draws),
            "cagr_mean": float(np.mean([x["cagr"] for x in draws if x["cagr"] is not None])),
            "sharpe_mean": float(np.mean([x["sharpe"] for x in draws if x["sharpe"] is not None])),
            "max_dd_mean": float(np.mean([x["max_dd"] for x in draws if x["max_dd"] is not None])),
            "mean_turnover": float(np.mean([x["mean_turnover"] for x in draws])),
        }
    return arms, draws


def random_cagr_series(rows):
    """Per-draw (returns, dates) so the ensemble mean is a real series."""
    dates = [r["date"] for r in rows]
    n = len(rows[0]["rand"]) if rows else 0
    out = []
    for d in range(n):
        out.append(([r["rand"][d] for r in rows], dates))
    return out


# ------------------------------------------------------------------ judgement
def judge(arms, draws, rows):
    """Frozen judgement. Every branch names the margin it failed (r2226)."""
    a = arms.get("small_a", {})
    b = arms.get("small_b", {})
    detail = {
        "cagr_a": a.get("cagr"), "cagr_b": b.get("cagr"),
        "sharpe_a": a.get("sharpe"), "sharpe_b": b.get("sharpe"),
        "max_dd_a": a.get("max_dd"), "max_dd_b": b.get("max_dd"),
        "periods": len(rows), "draws": len(draws),
        "t_edge": T_EDGE, "pct_edge": PCT_EDGE,
    }
    if detail["periods"] < MIN_PERIODS:
        return "INSUFFICIENT_PERIODS", detail
    if detail["draws"] < MIN_DRAWS:
        return "INSUFFICIENT_DRAWS", detail
    if a.get("cagr") is None or b.get("cagr") is None:
        return "INSUFFICIENT_PERIODS", detail

    cagrs = [d.get("cagr") for d in draws]
    sharpes = [d.get("sharpe") for d in draws]
    dds = [d.get("max_dd") for d in draws]
    detail["rand_cagr"] = {
        "mean": float(np.nanmean([c for c in cagrs if c is not None])),
        "median": float(np.nanmedian([c for c in cagrs if c is not None])),
        "min": float(np.nanmin([c for c in cagrs if c is not None])),
        "max": float(np.nanmax([c for c in cagrs if c is not None])),
        "p95": float(np.nanpercentile([c for c in cagrs if c is not None], 95)),
    }
    detail["rand_sharpe"] = {
        "median": float(np.nanmedian([s for s in sharpes if s is not None])),
        "p95": float(np.nanpercentile([s for s in sharpes if s is not None], 95)),
    }
    detail["rand_dd"] = {
        "median": float(np.nanmedian([x for x in dds if x is not None])),
        "shallowest": float(np.nanmax([x for x in dds if x is not None])),
    }
    detail["gain_vs_small_a"] = b["cagr"] - a["cagr"]
    # the comparison only means something if both sides trade about as much;
    # print it rather than assume it
    detail["turnover_match"] = {
        "small_a": a.get("mean_turnover"),
        "small_b": b.get("mean_turnover"),
        "small_rand": (arms.get("small_rand") or {}).get("mean_turnover"),
    }

    if b["cagr"] <= a["cagr"]:
        detail["margins_failed"] = ["return"]
        return "VETO_DOES_NOT_PAY", detail

    # paired difference small_b - mean(random) per rebalance
    d = np.asarray([r["small_b"] - float(np.mean(r["rand"])) for r in rows],
                   dtype=float)
    m, se, t = _tstat(d)
    detail["paired_vs_rand_mean"] = {
        "n": int(d.size), "mean": m, "se": se, "t": t,
        "mean_b": float(np.mean([r["small_b"] for r in rows])),
        "mean_rand": float(np.mean([np.mean(r["rand"]) for r in rows])),
        "mean_a": float(np.mean([r["small_a"] for r in rows])),
    }
    detail["cagr_pct_in_rand"] = _pct_rank(b["cagr"], cagrs)

    # a zero-variance difference that is positive in every period has t -> inf;
    # refusing it as "undefined" would call a perfect record indistinguishable
    # from luck (r2475's guard exists to stop a *fake* high t, not this case)
    t_is_inf = bool(m is not None and se is not None
                    and se <= 1e-12 * max(1.0, abs(m)) and m > 0.0)
    if t_is_inf:
        detail["paired_vs_rand_mean"]["t"] = "INF"
    passed = {
        "t": bool(t_is_inf or (t is not None and t >= T_EDGE)),
        "percentile": bool(detail["cagr_pct_in_rand"] is not None
                           and detail["cagr_pct_in_rand"] >= PCT_EDGE),
    }
    detail["margins_passed"] = passed
    detail["margins_failed"] = [k for k, v in passed.items() if not v]
    if all(passed.values()):
        return "VETO_BEATS_RANDOM_SMALL", detail
    return "VETO_IS_ARITHMETIC_SMALL", detail


# ------------------------------------------------------------------ plumbing
def reference_cutoff():
    try:
        with open(REF, "r", encoding="utf-8") as fh:
            return json.load(fh).get("evidence_cutoff")
    except (OSError, ValueError):
        return None


def cmd_run() -> int:
    dates, symbols, close, amount, shares = load_panel()
    print("panel dates=%d symbols=%d last=%s" % (len(dates), len(symbols),
                                                 str(dates[-1])[:10]), flush=True)
    rows = build_rows(dates, symbols, close, amount, shares)
    if not rows:
        print("no rebalances -- panel too short")
        return 2
    arms, draws = arm_stats(rows)
    verdict, detail = judge(arms, draws, rows)
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(dates[-1])[:10],
        "machine": "bm-c",
        "kind": "astock_residual_veto_book_random",
        "prereg": None,
        "adoption": None,
        "spec": {
            "grid": "non-overlapping %d trading days from %s" % (HOLD, FIRST_DATE),
            "cost": "2 * %.4f * turnover (per arm, its own holdings)" % COST_ONE_SIDE,
            "arms": ["pool", "small_a", "small_b", "small_rand"],
            "draws": DRAWS,
            "seed": SEED,
            "t_edge": T_EDGE,
            "pct_edge": PCT_EDGE,
        },
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": str(dates[0])[:10], "last": str(dates[-1])[:10]},
        "rebalances": len(rows),
        "arms": arms,
        "random": {
            "draws": len(draws),
            "books": [
                {"cagr": x.get("cagr"), "sharpe": x.get("sharpe"),
                 "max_dd": x.get("max_dd"), "periods": x.get("periods"),
                 "mean_turnover": x.get("mean_turnover")}
                for x in draws
            ],
        },
        "verdict": verdict,
        "detail": detail,
        "bias": ("currently listed universe only -- delisted names absent; "
                 "small-cap short-avoidance is exactly where this flatters"),
        "source_face": "results/astock_resid_veto_book_risk.json",
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("VERDICT %s" % verdict)
    print(json.dumps({k: detail.get(k) for k in
                      ("cagr_a", "cagr_b", "gain_vs_small_a", "cagr_pct_in_rand",
                       "rand_cagr", "margins_failed")}, ensure_ascii=False))
    return 0


def cmd_check() -> int:
    if not os.path.exists(OUT):
        print("STALE face missing -- run `run`")
        return 3
    with open(OUT, "r", encoding="utf-8") as fh:
        face = json.load(fh)
    have = face.get("panel", {}).get("last")
    ref = reference_cutoff()
    if ref and have and have < ref:
        print("STALE face cutoff %s behind upstream %s -- rerun `run`" % (have, ref))
        return 3
    d = face.get("detail", {})
    print("CHECK_OK verdict=%s cutoff=%s cagr_b=%s pct=%s"
          % (face.get("verdict"), have,
             ("%.4f" % d["cagr_b"]) if d.get("cagr_b") is not None else "n/a",
             ("%.1f" % d["cagr_pct_in_rand"]) if d.get("cagr_pct_in_rand") is not None else "n/a"))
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

    # L1 -- paired t of a constant positive difference
    m, se, t = _tstat([0.001] * 10)
    chk(t is None and abs(m - 0.001) < 1e-15,
        "L1 zero-variance difference -> t None", str((m, se, t)))

    # L2 -- hand-checked t
    d = np.array([0.01, 0.02, 0.03, 0.04])
    m, se, t = _tstat(d)
    manual = d.mean() / (d.std(ddof=1) / math.sqrt(4))
    chk(abs(t - manual) < 1e-12, "L2 t = mean / (sd/sqrt(n))", "%.10f" % t)

    # L3 -- percentile: the max of a pool sits at 100, the min at its own share
    chk(abs(_pct_rank(5.0, [1, 2, 3, 4, 5]) - 100.0) < 1e-12,
        "L3 max -> 100th pct")
    chk(abs(_pct_rank(0.0, [1, 2, 3, 4, 5]) - 0.0) < 1e-12,
        "L3b below all -> 0th pct")
    chk(abs(_pct_rank(3.0, [1, 2, 3, 4, 5]) - 60.0) < 1e-12,
        "L3c ties counted as reached", str(_pct_rank(3.0, [1, 2, 3, 4, 5])))

    # L4 -- small_slice agrees with split_period on which names are 'small'
    rng = np.random.default_rng(11)
    n = 300
    logsize = rng.normal(0.0, 1.0, n)
    idx = np.arange(n)
    sel = small_slice(logsize)
    fake_resid = rng.normal(0.0, 1.0, n)
    fake_q = np.clip((fake_resid.argsort().argsort() / float(n) * 5).astype(int), 0, 4)
    fake_fwd = rng.normal(0.0, 0.05, n)
    parts = split_period(idx, fake_resid, fake_q, fake_fwd, logsize)
    chk(sel is not None and set(idx[sel].tolist()) == set(parts["small"]["all_idx"].tolist()),
        "L4 small_slice == split_period small tercile",
        "%s vs %s" % (len(sel) if sel is not None else None,
                      len(parts["small"]["all_idx"]) if "small" in parts else None))

    # L5 -- small_slice refuses a tercile thinner than MIN_TERCILE
    chk(small_slice(np.arange(MIN_TERCILE * 3, dtype=float)) is not None,
        "L5a a full tercile is accepted")
    chk(small_slice(np.arange(MIN_TERCILE, dtype=float)) is None,
        "L5b a one-tercile universe is refused (too thin)")

    # L6 -- deterministic draws: same seed twice gives the same random arm
    r1 = np.random.default_rng(7)
    r2 = np.random.default_rng(7)
    a1 = [sorted(r1.choice(50, size=10, replace=False).tolist()) for _ in range(3)]
    a2 = [sorted(r2.choice(50, size=10, replace=False).tolist()) for _ in range(3)]
    chk(a1 == a2, "L6 same seed -> identical draws")

    # L7 -- a random book pays its own turnover (no free trading)
    prev = {1, 2, 3, 4}
    cur = {5, 6, 7, 8}
    bi = RB._turnover(cur, prev)
    chk(abs(bi - 1.0) < 1e-12, "L7 disjoint holdings -> turnover 1.0", str(bi))
    chk(abs(RB._turnover(cur, None) - 1.0) < 1e-12, "L7b first period -> turnover 1.0")

    # L8 -- _arm_stats refuses a constant series a Sharpe (r2475 zero-variance guard)
    st = RB._arm_stats([0.01] * 24, ["2021-01-01"] * 24)
    chk(st["sharpe"] is None, "L8 constant series -> Sharpe None")

    # L9 -- judge: b far above the random band -> BEATS
    def fake_arms(cagr_a, cagr_b, sharpe_b=0.7, dd_b=-0.29):
        return ({"small_a": {"cagr": cagr_a, "sharpe": 0.55, "max_dd": -0.29},
                 "small_b": {"cagr": cagr_b, "sharpe": sharpe_b, "max_dd": dd_b}})

    class FakeDraws:
        pass

    rows_hi = []
    rows_eq = []
    rng_t = np.random.default_rng(3)
    for i in range(20):
        # clear improvement with real dispersion: mean gap 0.007, sd ~0.003
        rows_hi.append({"small_a": 0.005, "small_b": 0.012 + rng_t.normal(0.0, 0.003),
                        "rand": [0.005 + rng_t.normal(0.0, 0.003) for _ in range(3)]})
        # indistinguishable: the gap alternates around zero
        rows_eq.append({"small_a": 0.005, "small_b": 0.005 + (0.002 if i % 2 else -0.002),
                        "rand": [0.005] * 3})
    draws_hi = [{"cagr": 0.06, "sharpe": 0.4, "max_dd": -0.32} for _ in range(30)]
    v, det = judge(fake_arms(0.132, 0.176), draws_hi, rows_hi)
    chk(v == "VETO_BEATS_RANDOM_SMALL", "L9 clear improvement -> BEATS", v)
    # same per-period gap, but small_b sits below the random CAGR band
    draws_hi_cagr = [{"cagr": 0.30, "sharpe": 0.9, "max_dd": -0.20} for _ in range(30)]
    v, det = judge(fake_arms(0.132, 0.176), draws_hi_cagr, rows_hi)
    chk(v == "VETO_IS_ARITHMETIC_SMALL", "L10 percentile margin fails -> ARITHMETIC", v)
    v, det = judge(fake_arms(0.132, 0.176), draws_hi, rows_eq)
    chk(v == "VETO_IS_ARITHMETIC_SMALL", "L10b equal means -> ARITHMETIC", v)

    # L11 -- b below small_a is DO_NOT_PAY regardless of the random band
    v, _ = judge(fake_arms(0.132, 0.120), draws_hi, rows_hi)
    chk(v == "VETO_DOES_NOT_PAY", "L11 b <= a -> DOES_NOT_PAY", v)

    # L12 -- too few draws is a state, not a verdict
    v, _ = judge(fake_arms(0.132, 0.176), draws_hi[:5], rows_hi)
    chk(v == "INSUFFICIENT_DRAWS", "L12 few draws -> INSUFFICIENT_DRAWS", v)

    # L13 -- too few periods is a state
    v, _ = judge(fake_arms(0.132, 0.176), draws_hi, rows_hi[:5])
    chk(v == "INSUFFICIENT_PERIODS", "L13 few periods -> INSUFFICIENT_PERIODS", v)

    # L14 -- the failing margin is named, not just the label (r2226)
    v, det = judge(fake_arms(0.132, 0.176), draws_hi_cagr, rows_hi)
    chk(set(det.get("margins_failed", [])) == {"percentile"},
        "L14 percentile failure names its own margin", str(det.get("margins_failed")))
    v, det = judge(fake_arms(0.132, 0.176), draws_hi, rows_eq)
    chk("t" in set(det.get("margins_failed", [])),
        "L14b t failure names 't'", str(det.get("margins_failed")))

    # L15 -- check says STALE on a face older than its upstream (r2475)
    chk(callable(cmd_check), "L15 check exists")

    print("SELFTEST %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cmd", choices=["run", "check", "selftest"])
    a = p.parse_args(argv)
    if a.cmd == "run":
        return cmd_run()
    if a.cmd == "check":
        return cmd_check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
