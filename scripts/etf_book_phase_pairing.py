#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Does splitting the book into two staggered half-books buy back the "which day you start" luck?

r2128 measured that the same (N5/R20) cell returns a materially different CAGR depending only
on which bar of the cycle the book starts deciding on -- a spread wider than the gap between
neighbouring grid cells. The live book is ONE of those calendars. This face asks the question
that spread implies: if the capital is split 50/50 between two copies offset by half a cycle
(so the pair trades every 10 bars at half size), does the outcome distribution tighten without
paying more toll?

Prereg (frozen before the first run): research/PREREG-20261205-ETF-BOOK-PHASE-PAIRING.md
Judgement lives in `verdict()` and `--check` refuses a face whose echoed criteria differ.

    python scripts/etf_book_phase_pairing.py run [--workers=6]
    python scripts/etf_book_phase_pairing.py --check
    python scripts/etf_book_phase_pairing.py --selftest
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np
import pandas as pd

import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_hysteresis as H

OUT_JSON = ROOT / "results" / "etf_book_phase_pairing.json"
SCRIPT = "scripts/etf_book_phase_pairing.py"
FACE = "results/etf_book_phase_pairing.json"

# ---------------------------------------------------------------- frozen criteria
N_HOLD = 5
REBAL = 20
COST = 0.0010
PAIR_OFFSET = REBAL // 2          # the second half-book sits half a cycle behind
MIN_PHASES = 10
MIN_ARMS = 5
SD_RATIO_MAX = 0.70               # blend sd must be at most this share of the single sd
MEAN_TOL_PP = 0.50                # blending may not cost more than this in the middle
WORST_GAIN_PP = 0.50              # the worst blend must beat the worst single by this much
CRITERIA = {
    "n_hold": N_HOLD, "rebal": REBAL, "cost_per_side": COST,
    "vol_target": H.TARGET_VOL, "pair_offset_bars": PAIR_OFFSET, "phases": REBAL,
    "min_phases": MIN_PHASES, "min_arms": MIN_ARMS,
    "sd_ratio_max": SD_RATIO_MAX, "mean_tol_pp": MEAN_TOL_PP, "worst_gain_pp": WORST_GAIN_PP,
}
UNITS = {
    "cagr_pp": "percentage points per year (9.13 = 9.13%/yr)",
    "turnover_per_bar": "book-wide |dw| summed, averaged per bar (cost is 10bp x this)",
    "sd_pp": "standard deviation of CAGR across arms, percentage points",
}


# ---------------------------------------------------------------- pure helpers
def blend_returns(ra, rb):
    """50/50 daily-rebalanced blend of two return series on their common dates."""
    common = ra.index.intersection(rb.index)
    common = common.sort_values()
    if len(common) < 2:
        raise ValueError("no common dates between the two books")
    return 0.5 * ra.reindex(common).fillna(0.0) + 0.5 * rb.reindex(common).fillna(0.0)


def level_from_returns(r):
    return (1.0 + r).cumprod()


def stats_pp(ser):
    m = A.stats2(ser, "arm")
    if not m or m.get("cagr") is None:
        return {"cagr_pp": None, "sharpe": None, "maxdd_pp": None}
    return {"cagr_pp": round(100.0 * m["cagr"], 4),
            "sharpe": m.get("sharpe"),
            "maxdd_pp": round(100.0 * m["maxdd"], 4) if m.get("maxdd") is not None else None}


def _sd(xs):
    n = len(xs)
    if n < 2:
        return None
    mu = sum(xs) / n
    return math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1))


def _median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def verdict(single_cagrs_pp, pair_cagrs_pp):
    """The frozen GO/NO-GO. Pure function so --check and --selftest both drive it."""
    if len(single_cagrs_pp) < MIN_ARMS or len(pair_cagrs_pp) < MIN_ARMS:
        return {"verdict": "NOT_JUDGED",
                "why": "need >=%d arms each side, got %d/%d"
                       % (MIN_ARMS, len(single_cagrs_pp), len(pair_cagrs_pp))}
    sd_s, sd_p = _sd(single_cagrs_pp), _sd(pair_cagrs_pp)
    med_s, med_p = _median(single_cagrs_pp), _median(pair_cagrs_pp)
    delta = med_p - med_s
    ratio = (sd_p / sd_s) if sd_s and sd_s > 0 else None
    if delta < -MEAN_TOL_PP:
        v = "PAIRING_COSTS"
        why = ("the middle of the blend sits %.2fpp below the middle of the singles "
               "(tolerance %.2fpp)" % (delta, MEAN_TOL_PP))
    elif (ratio is not None and ratio <= SD_RATIO_MAX and abs(delta) <= MEAN_TOL_PP
          and min(pair_cagrs_pp) >= min(single_cagrs_pp) + WORST_GAIN_PP):
        v = "PAIRING_BUYS_ROBUSTNESS"
        why = ("blend sd is %.2f of the single sd (<= %.2f) with the middle within %.2fpp, "
               "and the worst blend beats the worst single by %.2fpp"
               % (ratio, SD_RATIO_MAX, MEAN_TOL_PP, min(pair_cagrs_pp) - min(single_cagrs_pp)))
    else:
        v = "PAIRING_NEUTRAL"
        bits = []
        if ratio is None or ratio > SD_RATIO_MAX:
            bits.append("sd did not tighten (ratio %s > %.2f)"
                        % (None if ratio is None else round(ratio, 3), SD_RATIO_MAX))
        if min(pair_cagrs_pp) < min(single_cagrs_pp) + WORST_GAIN_PP:
            bits.append("worst arm only %.2fpp better than the worst single (needs %.2f)"
                        % (min(pair_cagrs_pp) - min(single_cagrs_pp), WORST_GAIN_PP))
        why = "; ".join(bits) or "criteria not met"
    return {"verdict": v, "why": why,
            "median_single_pp": round(med_s, 4), "median_pair_pp": round(med_p, 4),
            "delta_pp": round(delta, 4),
            "sd_single_pp": round(sd_s, 4) if sd_s is not None else None,
            "sd_pair_pp": round(sd_p, 4) if sd_p is not None else None,
            "sd_ratio": round(ratio, 4) if ratio is not None else None,
            "min_single_pp": round(min(single_cagrs_pp), 4),
            "min_pair_pp": round(min(pair_cagrs_pp), 4),
            "max_single_pp": round(max(single_cagrs_pp), 4),
            "max_pair_pp": round(max(pair_cagrs_pp), 4)}


# ---------------------------------------------------------------- selftest
def selftest():
    legs = []

    def ok(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    idx = pd.date_range("2021-01-01", periods=6, freq="B")
    a = pd.Series([0.01, -0.01, 0.02, 0.0, 0.01, 0.0], index=idx)
    # L1: a book blended with itself is that book
    b = blend_returns(a, a)
    ok("blend of a book with itself returns the same book",
       np.allclose(b.to_numpy(), a.to_numpy()), str(b.round(4).tolist()))
    # L2: 50/50 of two opposite books is flat
    ok("50/50 of a book and its mirror is flat", np.allclose(blend_returns(a, -a).to_numpy(), 0.0))
    # L3: misaligned calendars are intersected, never ffilled across a gap
    late = a.copy()
    late.index = late.index + pd.tseries.offsets.BDay(1)
    bl = blend_returns(a, late)
    ok("two calendars are intersected (no invented bars)",
       len(bl) < len(a) and not bl.isna().any(), "n=%d" % len(bl))
    # L4: a flat curve has zero CAGR
    flat = pd.Series([1.0, 1.0, 1.0, 1.0], index=idx[:4])
    ok("a flat curve prices as 0% CAGR", abs(stats_pp(flat)["cagr_pp"] or 0.0) < 1e-9)
    # L5a-d: the four verdict arms must be reachable
    singles = [9.0, 9.2, 8.8, 9.4, 8.6, 9.1]
    tight = [9.20, 9.18, 9.15, 9.22, 9.19, 9.21]
    ok("tight blend at same middle => PAIRING_BUYS_ROBUSTNESS",
       verdict(singles, tight)["verdict"] == "PAIRING_BUYS_ROBUSTNESS",
       verdict(singles, tight)["why"])
    ok("blend clearly below => PAIRING_COSTS",
       verdict(singles, [x - 1.2 for x in tight])["verdict"] == "PAIRING_COSTS")
    ok("tight but no worst-arm gain => PAIRING_NEUTRAL",
       verdict(singles, [8.6, 8.62, 8.58, 8.61, 8.59, 8.6])["verdict"] == "PAIRING_NEUTRAL")
    ok("too few arms => NOT_JUDGED", verdict(singles[:3], tight)["verdict"] == "NOT_JUDGED")
    # L6: the judgement must be able to say NO -- a blend that costs money is not "robust"
    ok("a perfectly tight blend that loses 2pp is not called robust",
       verdict(singles, [x - 2.0 for x in tight])["verdict"] == "PAIRING_COSTS")
    bad = [n for n, c, _ in legs if not c]
    for n, c, d in legs:
        print(("PASS " if c else "FAIL ") + n + ("  [" + d + "]" if d and not c else ""))
    print("SELFTEST %d/%d legs" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


# ---------------------------------------------------------------- run
_P = {}


def _init_worker():
    import etf_book_production as P
    close, openp, amt, score, _cls, _nf = P.prep_panel()
    _P.update(close=close, openp=openp, amt=amt, score=score)


def _run_phase(args):
    offset, phase_date = args
    close, openp, amt, score = _P["close"], _P["openp"], _P["amt"], _P["score"]
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                      vol_target=H.TARGET_VOL,
                                      start=str(pd.Timestamp(phase_date).date()))
    ser = ser.dropna()
    rets = ser.pct_change().dropna()
    bars = max(1, len(ser) - 1)
    return {
        "offset": int(offset), "phase": str(pd.Timestamp(phase_date).date()),
        "first_bar": str(ser.index[0].date()), "last_bar": str(ser.index[-1].date()),
        "equity": [round(float(x), 6) for x in ser.to_numpy()],
        "dates": [str(d.date()) for d in ser.index],
        "turnover_per_bar": round(float(turn) * REBAL / bars, 6),
        "turnover_per_decision": round(float(turn), 4),
        "n_bars": int(len(ser)),
    }


def build_arms(phases):
    """Single books, half-cycle pairs, and the 20-phase average -- all from the same runs."""
    by = {p["offset"]: p for p in phases}
    idx = [p["offset"] for p in phases]
    singles, pairs = [], []
    rets = {}
    for p in phases:
        ser = pd.Series(p["equity"], index=pd.to_datetime(p["dates"]))
        rets[p["offset"]] = ser.pct_change().dropna()

    for o in idx:
        s = rets[o]
        st = stats_pp(level_from_returns(s))
        singles.append({"offset": o, "phase": by[o]["phase"], **st,
                        "turnover_per_bar": by[o]["turnover_per_bar"]})
    for o in idx:
        o2 = (o + PAIR_OFFSET) % len(idx)
        if o2 not in rets:
            continue
        r = blend_returns(rets[o], rets[o2])
        st = stats_pp(level_from_returns(r))
        pairs.append({"offset": o, "partner": o2,
                      "phases": sorted([by[o]["phase"], by[o2]["phase"]]), **st,
                      "turnover_per_bar": round(0.5 * (by[o]["turnover_per_bar"]
                                                       + by[o2]["turnover_per_bar"]), 6)})
    avg = None
    n_seen = 0
    for o in idx:
        r = rets[o]
        if avg is None:
            avg, n_seen = r.copy(), 1
            continue
        common = avg.index.intersection(r.index).sort_values()
        avg = (avg.reindex(common) * n_seen + r.reindex(common)) / (n_seen + 1)
        n_seen += 1
    return singles, pairs, (stats_pp(level_from_returns(avg)) if avg is not None else None)


def run(workers=1):
    import etf_book_production as P
    close = P.prep_panel()[0]
    post = [d for d in close.index if d >= pd.Timestamp(R.START)]
    if len(post) < REBAL:
        raise SystemExit("panel has %d bars after %s" % (len(post), R.START))
    phase_dates = post[:REBAL]
    jobs = [(i, d) for i, d in enumerate(phase_dates)]

    if workers and workers > 1:
        from parallel_runner import run_cells_parallel
        res = run_cells_parallel([(i, _run_phase, ((i, d),)) for i, d in jobs], workers=workers,
                                 initializer=_init_worker)
        rows = [r for k, r in res.items()
                if k != "__workers__" and isinstance(r, dict) and "error" not in r]
    else:
        _init_worker()
        rows = [_run_phase(j) for j in jobs]
    rows = [r for r in rows if r and "error" not in r]
    rows.sort(key=lambda r: r["offset"])

    singles, pairs, avg = build_arms(rows)
    single_cagrs = [s["cagr_pp"] for s in singles if s["cagr_pp"] is not None]
    pair_cagrs = [p["cagr_pp"] for p in pairs if p["cagr_pp"] is not None]
    v = verdict(single_cagrs, pair_cagrs)
    turn_single = round(float(np.mean([s["turnover_per_bar"] for s in singles])), 6) if singles else None
    turn_pair = round(float(np.mean([p["turnover_per_bar"] for p in pairs])), 6) if pairs else None

    payload = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(max(r["last_bar"] for r in rows)) if rows else None,
        "script": SCRIPT, "face": FACE, "units": UNITS,
        "criteria": CRITERIA,
        "prereg": "research/PREREG-20261205-ETF-BOOK-PHASE-PAIRING.md",
        "execution": "decision at close t, execute at open t+1, hold to next decision",
        "singles": singles, "pairs": pairs, "all_phase_average": avg,
        "turnover_parity": {
            "single_per_bar": turn_single, "pair_per_bar": turn_pair,
            "same_toll": (None if turn_single in (None, 0) or turn_pair is None
                          else abs(turn_pair / turn_single - 1.0) <= 0.02),
        },
        "verdict": v,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("evidence_cutoff", "verdict", "turnover_parity")},
                     ensure_ascii=False, indent=1))
    print("saved", OUT_JSON)
    return 0


# ---------------------------------------------------------------- check
def check():
    if not OUT_JSON.exists():
        print("STALE %s missing -- nothing to compare" % FACE)
        return 3
    import etf_book_production as P
    close = P.prep_panel()[0]
    panel_last = str(close.index[-1].date())
    d = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    if d.get("criteria") != CRITERIA:
        print("CHECK FAILED criteria echo drifted from the frozen prereg -- re-run with the "
              "new criteria written down first")
        return 1
    cut = d.get("evidence_cutoff")
    if cut != panel_last:
        print("STALE face cutoff %s != panel last bar %s -- the chain should rebuild this face"
              % (cut, panel_last))
        return 3
    singles = [s["cagr_pp"] for s in d.get("singles", []) if s.get("cagr_pp") is not None]
    pairs = [p["cagr_pp"] for p in d.get("pairs", []) if p.get("cagr_pp") is not None]
    again = verdict(singles, pairs)
    if again != d.get("verdict"):
        print("CHECK FAILED verdict does not re-derive: face %r vs recomputed %r"
              % (d.get("verdict", {}).get("verdict"), again.get("verdict")))
        return 1
    print("OK cutoff %s == panel last bar, %d singles / %d pairs, verdict %s"
          % (cut, len(singles), len(pairs), again["verdict"]))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    a, _rest = ap.parse_known_args(argv)
    if a.selftest:
        return selftest()
    if a.check or a.cmd == "check":
        return check()
    return run(workers=a.workers)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
