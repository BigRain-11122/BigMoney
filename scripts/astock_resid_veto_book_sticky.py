#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Does the 20-day reshuffle earn its keep, or is one pick enough?

Why this face exists
--------------------
r2528 printed the account an owner would hold (small size tercile, residual top
quintile vetoed): 17.58%/yr, Sharpe 0.671, max drawdown -29.12%.  r2534 then
showed that +4.38pp over the do-nothing small arm is real stock picking: 40
independent random small books, all re-drawn every 20 trading days, land at
12.22%-13.35%.

Both faces traded, so both paid the same kind of trading bill.  This book's
turnover is 0.337 per rebalance -- about 1pp of return a year at 2 x 8bp, spent
every period re-deciding which names to veto.  Whether that re-decision earned
anything was never measured, and that is the number that decides whether the
book can be run at low frequency.

The first cut of this face got it wrong, and the wrongness is worth keeping in
the docstring: it seeded ONE buy-once book at the first usable period and held
it for six years.  But the eligible universe grows over the sample, so that book
froze a 2020-vintage 156-name roster while the traded book re-picked from a
1,185-name roster in 2026.  A 10pp gap between them would have been read as "the
refresh is the edge" when most of it was "a 156-name book from 2020 is not the
same object as an 1,185-name book from 2026".  Same-ruler law (r2386): two
numbers are only comparable if the same thing was measured on both sides.

Design (frozen here, before any number is read)
-----------------------------------------------
Rolling seed.  Every usable period k seeds a fresh pair of books, and both arms
are then measured over the SAME following horizon:

    traded      the library arm: re-score and re-veto every 20 days (r2528)
    veto_once   put on period k's veto book once, then hold
    rand_once   DRAWS random books of the same size, drawn once from the same
                small tercile at period k, then held

Each horizon h (1..H_MAX periods) is measured on seeds k where the whole window
exists, so both arms always see the identical dates, the identical universe and
the identical forward returns.  The average over k is descriptive (windows
overlap by construction, so no t-statistic is claimed on it) -- what it answers
is "if you froze the book on an arbitrary day, how much of the traded book's
return would you have kept over the next h periods".

Accounting
----------
* equal weight inside every arm each period; every constant, the score slice
  and the size split are imported, never retyped.
* a held name that leaves the eligible pool (no forward return) is sold and
  never re-bought: sold = 1 - |live|/|held|, charged COST_ONE_SIDE; nothing is
  ever bought after the seed period, also charged one side.
* the traded arm keeps its own turnover accounting from r2528/r2534
  (2 x COST_ONE_SIDE x turnover).

Frozen judgement (read at h = H_MAIN periods)
---------------------------------------------
    ratio      mean(veto_once compound) / mean(traded compound)
    band       mean(rand_once compound) distribution over draws

    REFRESH_IS_THE_EDGE
        ratio < KEEP_EDGE.  A frozen book keeps less than KEEP_EDGE of the
        traded return: re-deciding is where the money is, and the trading bill
        is the price of it (a low-frequency version of this book is not on).

    HOLD_IS_ENOUGH
        ratio >= KEEP_EDGE AND the frozen veto book sits at/above PCT_EDGE-th
        percentile of the frozen random band: freezing costs little and the
        initial pick still says something a random pick would not.

    HOLD_MATCHES_TRADING_PICK_IS_NOISE
        ratio >= KEEP_EDGE but the frozen pick sits inside the random band: you
        can freeze the book, but the picking was never the edge.

    INSUFFICIENT_PERIODS / INSUFFICIENT_DRAWS
        fewer than MIN_SEEDS windows at H_MAIN, or fewer than MIN_DRAWS books.

Known bias, disclosed on the face: the panel is the currently listed A-share
universe (delisted names absent).  A buy-once book is where survivorship flatters
most, so every frozen number is conditional on it -- which is why the frozen
random band is printed beside the frozen veto book rather than a single point.

Usage
-----
    python scripts/astock_resid_veto_book_sticky.py run
    python scripts/astock_resid_veto_book_sticky.py check
    python scripts/astock_resid_veto_book_sticky.py selftest
"""

from __future__ import annotations

import argparse
import json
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
from astock_resid_veto_layer import _turnover, score_slice  # noqa: E402
from astock_resid_veto_size_split import (  # noqa: E402
    MIN_TERCILE,
    TERCILES,
    split_period,
)
from astock_resid_veto_book_random import _pct_rank  # noqa: E402

OUT = os.path.join(ROOT, "results", "astock_resid_veto_book_sticky.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_book_random.json")

DRAWS = 8                  # frozen random books, drawn once per seed period
SEED = 20261206            # fixed: the face is deterministic, no RNG leak
HORIZONS = (1, 2, 3, 6, 12)
H_MAIN = 12                # ~1 trading year at 20 days per period
KEEP_EDGE = 0.90           # frozen: a buy-once book must keep 90% of the return
PCT_EDGE = 90.0            # frozen: the pick must sit at/above this percentile
MIN_SEEDS = 12
MIN_DRAWS = 4


# ------------------------------------------------------------------- helpers
def small_slice(logsize):
    """Index positions of the small size tercile (same definition as r2534)."""
    order = np.argsort(logsize, kind="mergesort")
    n = len(order)
    bounds = [int(round(n * k / 3.0)) for k in range(4)]
    k = TERCILES.index("small")
    sel = order[bounds[k]:bounds[k + 1]]
    return sel if len(sel) >= MIN_TERCILE else None


def hold_step(mask, fwd_row):
    """One period of a buy-once book: (live mask, gross, sold share).

    ``mask`` is a boolean holding mask over the panel's symbol axis; a name with
    no forward return this period left the eligible pool and is sold for good.
    """
    finite = np.isfinite(fwd_row)
    live = mask & finite
    n_held = int(mask.sum())
    if n_held == 0:
        return live, 0.0, 0.0
    sold = 1.0 - int(live.sum()) / float(n_held)
    gross = float(fwd_row[live].mean()) if live.any() else 0.0
    return live, gross, sold


def hold_compound(mask, fwd_rows, k, h):
    """Compound a buy-once book seeded at period k over the next h periods."""
    v = 1.0
    for j in range(k + 1, k + h + 1):
        mask, gross, sold = hold_step(mask, fwd_rows[j])
        net = gross - COST_ONE_SIDE * sold
        v *= (1.0 + net)
        if not mask.any():
            break
    return v


# ------------------------------------------------------------------- builder
def collect_periods(dates, close, amount, shares, stride: int = HOLD):
    """One entry per non-overlapping rebalance, everything the two arms need."""
    rets = daily_returns(close)
    mkt = market_return(rets)
    nsym = close.shape[1]

    start = 0
    while start < len(dates) and dates[start] < FIRST_DATE:
        start += 1
    start = max(start, 200)

    prev_b = None
    periods = []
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

        fwd_row = np.full(nsym, np.nan)
        fwd_row[idx] = np.asarray(fwd, dtype=float)

        keep_mask = np.zeros(nsym, dtype=bool)
        keep_mask[np.asarray(p["keep_idx"], dtype=int)] = True
        small_mask = np.zeros(nsym, dtype=bool)
        small_mask[idx[sel]] = True

        cur_b = set(int(x) for x in p["keep_idx"])
        turb_b = _turnover(cur_b, prev_b)
        traded = float(p["gross_B"]) - 2.0 * COST_ONE_SIDE * turb_b

        periods.append({
            "date": str(dates[t])[:10],
            "fwd": fwd_row,
            "keep": keep_mask,
            "small": small_mask,
            "n_pool": int(len(idx)),
            "n_a": int(len(sel)),
            "n_keep": int(p["n_keep"]),
            "n_vetoed": int(p["n_vetoed"]),
            "traded_net": traded,
            "turn_b": turb_b,
        })
        prev_b = cur_b
        print("period %s small=%d kept=%d"
              % (str(dates[t])[:10], len(sel), int(p["n_keep"])), flush=True)
        t += stride
    return periods


def horizon_table(periods, draws: int = DRAWS, seed: int = SEED):
    """Average compound return over identical windows for every arm."""
    n = len(periods)
    rng = np.random.default_rng(seed)
    fwd_rows = [p["fwd"] for p in periods]
    out = {h: {"veto": [], "traded": [], "rand": [[] for _ in range(draws)],
               "seeds": 0} for h in HORIZONS}

    for k in range(n):
        veto_mask = periods[k]["keep"].copy()
        small_cols = np.flatnonzero(periods[k]["small"])
        n_keep = int(periods[k]["n_keep"])
        rand_masks = []
        for d in range(draws):
            pick = rng.choice(small_cols.size, size=min(n_keep, small_cols.size),
                              replace=False)
            m = np.zeros_like(periods[k]["small"])
            m[small_cols[pick]] = True
            rand_masks.append(m)

        for h in HORIZONS:
            if k + h > n - 1:
                break
            out[h]["seeds"] += 1
            out[h]["veto"].append(hold_compound(veto_mask, fwd_rows, k, h))
            traded = 1.0
            for j in range(k + 1, k + h + 1):
                traded *= (1.0 + periods[j]["traded_net"])
            out[h]["traded"].append(traded)
            for d in range(draws):
                out[h]["rand"][d].append(
                    hold_compound(rand_masks[d], fwd_rows, k, h))
    return out


# ----------------------------------------------------------------- judgement
def summarise(table, h):
    """Means for one horizon, plus the frozen band of the random books."""
    veto = np.asarray(table[h]["veto"], dtype=float)
    traded = np.asarray(table[h]["traded"], dtype=float)
    rand = np.asarray([[v for v in book] for book in table[h]["rand"]],
                      dtype=float)                     # (draws, seeds)
    out = {
        "seeds": int(table[h]["seeds"]),
        "veto_mean": float(veto.mean()) if veto.size else None,
        "traded_mean": float(traded.mean()) if traded.size else None,
        "rand_mean": float(rand.mean()) if rand.size else None,
        "rand_p95": float(np.nanpercentile(rand.mean(axis=1), 95))
        if rand.size else None,
        "rand_draw_means": [float(x) for x in rand.mean(axis=1)] if rand.size else [],
        "rand_seed_p95": float(np.nanpercentile(rand, 95)) if rand.size else None,
        # how often the traded book wins the window: a shape check, not a test
        "share_traded_ahead": float(np.mean(traded > veto))
        if traded.size and veto.size else None,
    }
    if out["veto_mean"] is not None and out["traded_mean"] not in (None, 0.0):
        out["ratio"] = out["veto_mean"] / out["traded_mean"]
    else:
        out["ratio"] = None
    return out


def judge(table):
    main = summarise(table, H_MAIN)
    detail = {"h_main": H_MAIN, "keep_edge": KEEP_EDGE, "pct_edge": PCT_EDGE,
              "main": main,
              "table": {str(h): summarise(table, h) for h in HORIZONS if h in table}}
    if main["seeds"] < MIN_SEEDS:
        return "INSUFFICIENT_PERIODS", detail
    if len(main["rand_draw_means"]) < MIN_DRAWS:
        return "INSUFFICIENT_DRAWS", detail
    if main["ratio"] is None:
        return "INSUFFICIENT_PERIODS", detail

    # where does a typical frozen veto book sit inside the frozen random books?
    pool = [x for draw in table[H_MAIN]["rand"] for x in draw]
    detail["veto_pct_in_rand"] = _pct_rank(main["veto_mean"], pool)
    passed = {
        "keep": bool(main["ratio"] >= KEEP_EDGE),
        "percentile": bool(detail["veto_pct_in_rand"] is not None
                           and detail["veto_pct_in_rand"] >= PCT_EDGE),
    }
    detail["margins_passed"] = passed
    detail["margins_failed"] = [k for k, ok in passed.items() if not ok]
    if not passed["keep"]:
        return "REFRESH_IS_THE_EDGE", detail
    if passed["percentile"]:
        return "HOLD_IS_ENOUGH", detail
    return "HOLD_MATCHES_TRADING_PICK_IS_NOISE", detail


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
    periods = collect_periods(dates, close, amount, shares)
    if not periods:
        print("no rebalances -- panel too short")
        return 2
    table = horizon_table(periods)
    verdict, detail = judge(table)
    arms = {
        "small_b_traded": {
            "periods": len(periods),
            "mean_turnover": float(np.mean([p["turn_b"] for p in periods])),
            "cagr_compound": float(np.prod([1.0 + p["traded_net"] for p in periods])
                                   ** (1.0 / (len(periods) / RB.PER_YEAR)) - 1.0),
        },
        "veto_once": {
            "h_main_mean_compound": detail["main"]["veto_mean"],
            "names_at_first_seed": int(periods[0]["n_keep"]),
        },
        "rand_once": {
            "draws": DRAWS,
            "h_main_mean_compound": detail["main"]["rand_mean"],
        },
    }
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(dates[-1])[:10],
        "machine": "bm-c",
        "kind": "astock_residual_veto_book_sticky",
        "prereg": None,
        "adoption": None,
        "spec": {
            "grid": "non-overlapping %d trading days from %s" % (HOLD, FIRST_DATE),
            "design": "rolling seed: every period seeds a frozen book, and both "
                      "arms are measured over the identical following window",
            "cost": "traded 2*%.5f*turnover; frozen %.5f*(sold+bought)"
                    % (COST_ONE_SIDE, COST_ONE_SIDE),
            "arms": ["small_b_traded", "veto_once", "rand_once"],
            "draws": DRAWS, "seed": SEED,
            "horizons": list(HORIZONS), "h_main": H_MAIN,
            "keep_edge": KEEP_EDGE, "pct_edge": PCT_EDGE,
            "frozen_note": ("a held name that leaves the eligible pool is sold "
                            "and never re-bought; survivors are equal-weighted"),
            "averaging_note": ("seeds overlap by construction -- these are "
                               "descriptive means, no t-statistic is claimed"),
        },
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": str(dates[0])[:10], "last": str(dates[-1])[:10]},
        "rebalances": len(periods),
        "arms": arms,
        "verdict": verdict,
        "detail": detail,
        "bias": ("currently listed universe only -- delisted names absent; a "
                 "buy-once book is exactly where this flatters most, which is "
                 "why the frozen random band is printed beside it"),
        "source_face": "results/astock_resid_veto_book_random.json",
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("VERDICT %s" % verdict)
    for h in HORIZONS:
        s = detail["table"][str(h)]
        print("h=%-2d seeds=%-3d veto=%.4f traded=%.4f ratio=%s rand_med=%.4f"
              % (h, s["seeds"], s["veto_mean"], s["traded_mean"],
                 ("%.3f" % s["ratio"]) if s["ratio"] is not None else "n/a",
                 s["rand_mean"]))
    print(json.dumps({"verdict": verdict, "main": detail["main"],
                      "veto_pct_in_rand": detail.get("veto_pct_in_rand"),
                      "margins_failed": detail.get("margins_failed")},
                     ensure_ascii=False))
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
    d = face.get("detail", {}).get("main") or {}
    print("CHECK_OK verdict=%s cutoff=%s ratio=%s pct=%s"
          % (face.get("verdict"), have,
             ("%.3f" % d["ratio"]) if d.get("ratio") is not None else "n/a",
             ("%.1f" % face["detail"]["veto_pct_in_rand"])
             if face["detail"].get("veto_pct_in_rand") is not None else "n/a"))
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

    # L1 -- survivors only; a name with no forward return is gone
    row = np.array([0.10, 0.00, -0.05, np.nan])
    mask = np.array([True, True, False, True])
    live, gross, sold = hold_step(mask, row)
    chk(live.tolist() == [True, True, False, False],
        "L1 the name without a forward return leaves", str(live))
    chk(abs(gross - 0.05) < 1e-12, "L1b equal weight over survivors", str(gross))
    chk(abs(sold - 1.0 / 3.0) < 1e-12, "L1c one of three sold", str(sold))

    # L2 -- nobody leaves: no sale, mean preserved
    live, gross, sold = hold_step(np.array([True, True]), np.array([0.02, 0.04]))
    chk(sold == 0.0 and abs(gross - 0.03) < 1e-12, "L2 no exits -> no sale")

    # L3 -- everybody leaves: explicit, not silent
    live, gross, sold = hold_step(np.array([True, True]),
                                  np.array([np.nan, np.nan]))
    chk(not live.any() and gross == 0.0 and sold == 1.0,
        "L3 wipe-out is explicit", str((live.any(), gross, sold)))

    # L4 -- a frozen book compounds its window and stops when it is empty
    fwd_rows = [np.array([np.nan]), np.array([0.10]), np.array([0.10]),
                np.array([np.nan])]
    chk(abs(hold_compound(np.array([True]), fwd_rows, 0, 2) - 1.21) < 1e-12,
        "L4 two clean periods compound",
        str(hold_compound(np.array([True]), fwd_rows, 0, 2)))
    # the name exits in period 3: it is sold once (0 cost of buying) and then
    # earns nothing more, but it is not credited with a phantom return
    v = hold_compound(np.array([True]), fwd_rows, 0, 3)
    chk(v < 1.21 and v > 1.0, "L4b exit is not a phantom return", str(v))

    # L5 -- equal-size books: the frozen bill equals the traded convention
    cur, prev = {5, 6, 7, 8}, {1, 2, 3, 4}
    sold = 1.0 - len(cur & prev) / float(len(prev))
    bought = 1.0 - len(cur & prev) / float(len(cur))
    chk(abs(COST_ONE_SIDE * (sold + bought)
            - 2.0 * COST_ONE_SIDE * _turnover(cur, prev)) < 1e-15,
        "L5 equal-size books pay the same bill on both accountings")

    # L6 -- small_slice still agrees with split_period on who is 'small'
    rng = np.random.default_rng(11)
    n = 300
    logsize = rng.normal(0.0, 1.0, n)
    idx = np.arange(n)
    sel = small_slice(logsize)
    fake_resid = rng.normal(0.0, 1.0, n)
    fake_q = np.clip((fake_resid.argsort().argsort() / float(n) * 5).astype(int), 0, 4)
    fake_fwd = rng.normal(0.0, 0.05, n)
    parts = split_period(idx, fake_resid, fake_q, fake_fwd, logsize)
    chk(sel is not None
        and set(idx[sel].tolist()) == set(parts["small"]["all_idx"].tolist()),
        "L6 small_slice == split_period small tercile")

    # L7 -- summarise: ratio is frozen-book return over traded return
    table = {H_MAIN: {"veto": [1.05, 1.10], "traded": [1.10, 1.10],
                      "rand": [[1.02, 1.03] for _ in range(5)], "seeds": 2}}
    s = summarise(table, H_MAIN)
    chk(abs(s["ratio"] - (1.075 / 1.10)) < 1e-12, "L7 ratio = veto / traded",
        str(s["ratio"]))
    chk(s["seeds"] == 2 and len(s["rand_draw_means"]) == 5,
        "L7b seeds and draws counted separately")

    # L8..L11 -- judge branches, each with enough seeds and draws
    def make_table(veto, traded):
        return {H_MAIN: {"veto": [veto] * 20, "traded": [traded] * 20,
                         "rand": [[0.5 * traded] * 20 for _ in range(6)],
                         "seeds": 20}}

    v, det = judge(make_table(0.60, 1.10))
    chk(v == "REFRESH_IS_THE_EDGE", "L8 frozen book keeps 55% -> REFRESH", v)
    chk(det["margins_failed"] == ["keep"],
        "L8b the failing margin is named", str(det["margins_failed"]))
    v, det = judge(make_table(1.08, 1.10))
    chk(v == "HOLD_IS_ENOUGH", "L9 frozen book keeps 98% and beats band", v)
    # same keep ratio, but the random band sits above the frozen book
    t = {H_MAIN: {"veto": [1.08] * 20, "traded": [1.10] * 20,
                  "rand": [[1.30] * 20 for _ in range(6)], "seeds": 20}}
    v, det = judge(t)
    chk(v == "HOLD_MATCHES_TRADING_PICK_IS_NOISE",
        "L10 pick inside random band -> NOISE", v)
    chk(det["margins_failed"] == ["percentile"],
        "L10b percentile named", str(det["margins_failed"]))
    v, _ = judge({H_MAIN: {"veto": [1.0] * 3, "traded": [1.0] * 3,
                           "rand": [[1.0] * 3 for _ in range(6)], "seeds": 3}})
    chk(v == "INSUFFICIENT_PERIODS", "L11 few seeds -> INSUFFICIENT_PERIODS", v)
    v, _ = judge({H_MAIN: {"veto": [1.0] * 20, "traded": [1.0] * 20,
                           "rand": [[1.0] * 20], "seeds": 20}})
    chk(v == "INSUFFICIENT_DRAWS", "L11b few draws -> INSUFFICIENT_DRAWS", v)

    # L12 -- determinism: same seed -> same drawn books
    r1 = np.random.default_rng(SEED)
    r2 = np.random.default_rng(SEED)
    a1 = [sorted(r1.choice(120, size=24, replace=False).tolist()) for _ in range(2)]
    a2 = [sorted(r2.choice(120, size=24, replace=False).tolist()) for _ in range(2)]
    chk(a1 == a2, "L12 same seed -> identical books")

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
