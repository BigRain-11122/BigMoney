#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""How many phase-staggered copies of the book does it take before "which day you start" stops
mattering?

r2128 measured that the same (N5/R20) cell returns a materially different CAGR depending only on
which bar of the cycle the book starts deciding on; r2484 blended exactly TWO copies half a cycle
apart and r2486 priced the cadence jitter. Both left the same question open: if two books buy
robustness, do four? ten? twenty? This face draws the whole curve over K in {1,2,4,5,10,20} from
one set of 20 phase runs, and prints what the split costs in risk budget used.

Prereg (frozen before the first run): research/PREREG-20261206-ETF-BOOK-PHASE-K-CURVE.md
Judgement lives in `verdict()` and `--check` refuses a face whose echoed criteria differ.

    python scripts/etf_book_phase_k_curve.py run [--workers=6]
    python scripts/etf_book_phase_k_curve.py --check
    python scripts/etf_book_phase_k_curve.py --selftest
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

OUT_JSON = ROOT / "results" / "etf_book_phase_k_curve.json"
SCRIPT = "scripts/etf_book_phase_k_curve.py"
FACE = "results/etf_book_phase_k_curve.json"

# ---------------------------------------------------------------- frozen criteria
N_HOLD = 5
REBAL = 20
COST = 0.0010
PHASES = 20
K_GRID = (1, 2, 4, 5, 10, 20)
MIN_K5_WORST_GAIN_PP = 3.00      # five books must lift the worst start by this much
MEAN_TOL_PP = 0.50               # ...while the middle may not fall by more than this
COSTS_DROP_PP = 1.00             # ...and falling this far is a paid-for nothing
TURNOVER_TOL = 0.02              # blend per-bar turnover must equal the member mean
CRITERIA = {
    "n_hold": N_HOLD, "rebal": REBAL, "cost_per_side": COST,
    "vol_target": H.TARGET_VOL, "phases": PHASES, "k_grid": list(K_GRID),
    "min_k5_worst_gain_pp": MIN_K5_WORST_GAIN_PP, "mean_tol_pp": MEAN_TOL_PP,
    "costs_drop_pp": COSTS_DROP_PP, "turnover_tol": TURNOVER_TOL,
}
UNITS = {
    "cagr_pp": "percentage points per year (9.13 = 9.13%/yr)",
    "sd_pp": "standard deviation of CAGR across the 20 starting offsets, percentage points",
    "maxdd_pp": "maximum drawdown, percentage points (negative)",
    "exposure_used": "blend annualised vol / vol target -- 1.00 means the full 8% budget is used",
    "turnover_per_bar": "book-wide |dw| summed, averaged per bar (cost is 10bp x this)",
}


# ---------------------------------------------------------------- pure helpers
def blend_k(series_list, weights=None):
    """Equal-weight (or given-weight) daily-rebalanced blend on the common dates."""
    if not series_list:
        raise ValueError("no books to blend")
    common = series_list[0].index
    for s in series_list[1:]:
        common = common.intersection(s.index)
    common = common.sort_values()
    if len(common) < 2:
        raise ValueError("no common dates between the books")
    w = list(weights) if weights is not None else [1.0 / len(series_list)] * len(series_list)
    if abs(sum(w) - 1.0) > 1e-9:
        raise ValueError("weights must sum to 1, got %r" % (sum(w),))
    out = None
    for wi, s in zip(w, series_list):
        part = s.reindex(common).fillna(0.0) * wi
        out = part if out is None else out + part
    return out


def level_from_returns(r):
    return (1.0 + r).cumprod()


def stats_pp(level):
    m = A.stats2(level, "arm")
    if not m or m.get("cagr") is None:
        return {"cagr_pp": None, "sharpe": None, "maxdd_pp": None}
    return {"cagr_pp": round(100.0 * m["cagr"], 4),
            "sharpe": m.get("sharpe"),
            "maxdd_pp": round(100.0 * m["maxdd"], 4) if m.get("maxdd") is not None else None}


def ann_vol(rets):
    rets = pd.Series(rets).dropna()
    if len(rets) < 20:
        return None
    return float(rets.std(ddof=1) * math.sqrt(252.0))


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


def k_spacing(k, phases):
    """A K-book lattice needs K to divide the phase count; otherwise the spacing is not even."""
    if k < 1 or phases % k:
        raise ValueError("K=%r does not divide the %d phases -- no even lattice" % (k, phases))
    return phases // k


def verdict(curves):
    """The frozen GO/NO-GO. Pure function so --check and --selftest both drive it."""
    by_k = {c["k"]: c for c in curves}
    if 1 not in by_k or 5 not in by_k:
        return {"verdict": "NOT_JUDGED", "why": "need both K=1 and K=5 curves present"}
    c1, c5 = by_k[1], by_k[5]
    need = (20 if c1.get("n_arms") is None else c1["n_arms"])
    if c1.get("n_arms", 0) < PHASES or c5.get("n_arms", 0) < 1:
        return {"verdict": "NOT_JUDGED",
                "why": "phase runs incomplete (%d/%d arms)" % (c1.get("n_arms", 0), PHASES)}
    if c1["min_cagr_pp"] is None or c5["min_cagr_pp"] is None or need < PHASES:
        return {"verdict": "NOT_JUDGED", "why": "a curve is missing its readings"}
    worst_gain = c5["min_cagr_pp"] - c1["min_cagr_pp"]
    mid_delta = c5["median_cagr_pp"] - c1["median_cagr_pp"]
    if mid_delta < -COSTS_DROP_PP:
        return {"verdict": "DIVERSIFICATION_COSTS",
                "why": "five books cut the middle by %.2fpp (floor -%.2fpp)"
                       % (-mid_delta, COSTS_DROP_PP),
                "worst_gain_pp": round(worst_gain, 4), "median_delta_pp": round(mid_delta, 4)}
    if worst_gain >= MIN_K5_WORST_GAIN_PP and mid_delta >= -MEAN_TOL_PP:
        return {"verdict": "DIVERSIFICATION_PAYS",
                "why": "five books lift the worst start by %.2fpp (>= %.2f) while the middle %s "
                       "%.2fpp" % (worst_gain, MIN_K5_WORST_GAIN_PP,
                                   "gains" if mid_delta >= 0 else "gives up", abs(mid_delta)),
                "worst_gain_pp": round(worst_gain, 4), "median_delta_pp": round(mid_delta, 4)}
    bits = []
    if worst_gain < MIN_K5_WORST_GAIN_PP:
        bits.append("worst start only %.2fpp better (needs %.2f)"
                    % (worst_gain, MIN_K5_WORST_GAIN_PP))
    if mid_delta < -MEAN_TOL_PP:
        bits.append("middle gives up %.2fpp (tolerance %.2f)" % (-mid_delta, MEAN_TOL_PP))
    return {"verdict": "DIVERSIFICATION_LIMITED", "why": "; ".join(bits) or "criteria not met",
            "worst_gain_pp": round(worst_gain, 4), "median_delta_pp": round(mid_delta, 4)}


# ---------------------------------------------------------------- selftest
def selftest():
    legs = []

    def ok(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    idx = pd.date_range("2021-01-01", periods=120, freq="B")
    rng = np.random.default_rng(7)
    a = pd.Series(rng.normal(0.0003, 0.008, len(idx)), index=idx)
    b = pd.Series(rng.normal(0.0002, 0.008, len(idx)), index=idx)

    # L1: a K=1 lattice is that book
    ok("K=1 blend returns the book itself", np.allclose(blend_k([a]).to_numpy(), a.to_numpy()))
    # L2: two opposite books blend flat
    ok("a book and its mirror blend flat",
       np.allclose(blend_k([a, -a]).to_numpy(), 0.0, atol=1e-15))
    # L3: misaligned calendars are intersected, never ffilled
    late = b.copy()
    late.index = late.index + pd.tseries.offsets.BDay(3)
    bl = blend_k([a, late])
    ok("misaligned calendars intersect (no invented bars)",
       len(bl) < len(a) and not bl.isna().any(), "n=%d" % len(bl))
    # L4: weights must be a partition
    try:
        blend_k([a, b], weights=[0.7, 0.7])
        raised = False
    except ValueError:
        raised = True
    ok("weights that do not sum to 1 are refused", raised)
    # L5: a flat curve prices at 0% CAGR
    flat = pd.Series([1.0] * 60, index=idx[:60])
    ok("a flat curve prices as 0% CAGR", abs(stats_pp(flat)["cagr_pp"] or 0.0) < 1e-9)
    # L6: K must divide the phase count
    ok("K=3 does not divide 20 phases and is refused", k_spacing(4, 20) == 5)
    try:
        k_spacing(3, 20)
        raised = False
    except ValueError:
        raised = True
    ok("a non-dividing K raises instead of guessing a spacing", raised)
    # L7: annualised vol of a zero series is zero, of a missing series is None
    ok("a flat series has zero annualised vol",
       abs(ann_vol(pd.Series([0.0] * 40)) or 0.0) < 1e-15)
    ok("a too-short series reports vol None, not zero", ann_vol(pd.Series([0.01] * 5)) is None)

    # L8: the four verdict arms must be reachable
    def curve(k, cagrs):
        return {"k": k, "n_arms": len(cagrs), "median_cagr_pp": _median(cagrs),
                "min_cagr_pp": min(cagrs), "max_cagr_pp": max(cagrs),
                "sd_pp": _sd(cagrs), "median_sharpe": 1.0, "median_maxdd_pp": -10.0,
                "median_exposure_used": 1.0, "median_turnover_per_bar": 0.0129}
    singles = [4.25, 5.0, 6.0, 7.0, 8.0, 8.87, 9.0, 9.5, 10.0, 10.5,
               11.0, 11.2, 11.5, 11.8, 12.0, 12.2, 12.4, 12.5, 12.6, 12.78]
    # centred on the singles' own middle (~10.75), so the middle leg is either met or not
    tight = [10.60 + 0.01 * i for i in range(20)]
    ok("five books lifting the floor => DIVERSIFICATION_PAYS",
       verdict([curve(1, singles), curve(5, tight)])["verdict"] == "DIVERSIFICATION_PAYS",
       verdict([curve(1, singles), curve(5, tight)])["why"])
    ok("five books at a much lower middle => DIVERSIFICATION_COSTS",
       verdict([curve(1, singles), curve(5, [x - 3.0 for x in tight])])["verdict"]
       == "DIVERSIFICATION_COSTS")
    ok("a little tighter but no floor gain => DIVERSIFICATION_LIMITED",
       verdict([curve(1, singles), curve(5, [7.00] + [10.60 + 0.01 * i for i in range(19)])])
       ["verdict"] == "DIVERSIFICATION_LIMITED",
       verdict([curve(1, singles), curve(5, [7.00] + [10.60 + 0.01 * i for i in range(19)])])
       ["why"])
    ok("incomplete phase set => NOT_JUDGED",
       verdict([curve(1, singles[:9]), curve(5, tight)])["verdict"] == "NOT_JUDGED")
    ok("a missing K=5 curve => NOT_JUDGED", verdict([curve(1, singles)])["verdict"] == "NOT_JUDGED")
    # L9: a blend that is tighter but loses money must never be called PAYS
    ok("a tighter blend that loses 2pp is not PAYS",
       verdict([curve(1, singles), curve(5, [6.6 + 0.001 * i for i in range(20)])])["verdict"]
       != "DIVERSIFICATION_PAYS")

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


def _run_phase(job):
    offset, phase_date = job
    close, openp, amt, score = _P["close"], _P["openp"], _P["amt"], _P["score"]
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                      vol_target=H.TARGET_VOL,
                                      start=str(pd.Timestamp(phase_date).date()))
    ser = ser.dropna()
    bars = max(1, len(ser) - 1)
    return {
        "offset": int(offset), "phase": str(pd.Timestamp(phase_date).date()),
        "first_bar": str(ser.index[0].date()), "last_bar": str(ser.index[-1].date()),
        "equity": [round(float(x), 6) for x in ser.to_numpy()],
        "dates": [str(d.date()) for d in ser.index],
        "turnover_per_bar": round(float(turn) * REBAL / bars, 6),
        "n_bars": int(len(ser)),
    }


def build_curves(rows, k_grid=K_GRID):
    """Every K-book lattice is drawn from the same 20 phase runs (no re-run per K)."""
    rows = sorted([r for r in rows if r and "error" not in r], key=lambda r: r["offset"])
    if not rows:
        return []
    n = len(rows)
    rets = {r["offset"]: pd.Series(r["equity"], index=pd.to_datetime(r["dates"])).pct_change()
            .dropna() for r in rows}
    turn_by = {r["offset"]: r["turnover_per_bar"] for r in rows}
    curves = []
    for k in k_grid:
        step = k_spacing(k, n)
        arms = []
        for o in range(n):
            members = [(o + j * step) % n for j in range(k)]
            blended = blend_k([rets[m] for m in members])
            st = stats_pp(level_from_returns(blended))
            arms.append({
                "offset": o, "members": members, **st,
                "exposure_used": (None if ann_vol(blended) is None
                                  else round(ann_vol(blended) / H.TARGET_VOL, 4)),
                "turnover_per_bar": round(sum(turn_by[m] for m in members) / k, 6),
            })
        cagrs = [a["cagr_pp"] for a in arms if a["cagr_pp"] is not None]
        sharpes = [a["sharpe"] for a in arms if a.get("sharpe") is not None]
        dds = [a["maxdd_pp"] for a in arms if a.get("maxdd_pp") is not None]
        exps = [a["exposure_used"] for a in arms if a.get("exposure_used") is not None]
        turns = [a["turnover_per_bar"] for a in arms if a.get("turnover_per_bar") is not None]
        curves.append({
            "k": k, "step_bars": step, "n_arms": len(cagrs),
            "median_cagr_pp": round(_median(cagrs), 4) if cagrs else None,
            "min_cagr_pp": round(min(cagrs), 4) if cagrs else None,
            "max_cagr_pp": round(max(cagrs), 4) if cagrs else None,
            "sd_pp": round(_sd(cagrs), 4) if _sd(cagrs) is not None else None,
            "median_sharpe": round(_median(sharpes), 4) if sharpes else None,
            "median_maxdd_pp": round(_median(dds), 4) if dds else None,
            "median_exposure_used": round(_median(exps), 4) if exps else None,
            "median_turnover_per_bar": round(_median(turns), 6) if turns else None,
            "arms": arms,
        })
    return curves


def turnover_parity(curves):
    """Splitting capital must not change how much the whole book trades per bar."""
    by_k = {c["k"]: c for c in curves}
    if 1 not in by_k:
        return {"ok": None, "why": "no K=1 curve"}
    base = by_k[1]["median_turnover_per_bar"]
    if not base:
        return {"ok": None, "why": "K=1 turnover is zero or missing"}
    worst = None
    for c in curves:
        t = c["median_turnover_per_bar"]
        if t is None:
            continue
        dev = abs(t / base - 1.0)
        if worst is None or dev > worst[1]:
            worst = (c["k"], dev)
    return {"ok": bool(worst and worst[1] <= TURNOVER_TOL),
            "worst_k": worst[0] if worst else None,
            "worst_rel_dev": round(worst[1], 6) if worst else None,
            "tol": TURNOVER_TOL}


def run(workers=1):
    import etf_book_production as P
    close = P.prep_panel()[0]
    post = [d for d in close.index if d >= pd.Timestamp(R.START)]
    if len(post) < PHASES:
        raise SystemExit("panel has %d bars after %s" % (len(post), R.START))
    jobs = [(i, d) for i, d in enumerate(post[:PHASES])]

    if workers and workers > 1:
        from parallel_runner import run_cells_parallel
        res = run_cells_parallel([(i, _run_phase, ((i, d),)) for i, d in jobs], workers=workers,
                                 initializer=_init_worker)
        rows = [r for key, r in res.items()
                if key != "__workers__" and isinstance(r, dict) and "error" not in r]
    else:
        _init_worker()
        rows = [_run_phase(j) for j in jobs]
    if not rows:
        raise SystemExit("no phase run completed -- refusing to publish an empty face")

    curves = build_curves(rows)
    v = verdict(curves)
    payload = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(max(r["last_bar"] for r in rows)),
        "script": SCRIPT, "face": FACE, "units": UNITS,
        "criteria": CRITERIA,
        "prereg": "research/PREREG-20261206-ETF-BOOK-PHASE-K-CURVE.md",
        "execution": "decision at close t, execute at open t+1, hold to next decision; "
                     "K books equal weight, each on its own 20-bar clock, daily rebalanced",
        "curves": curves,
        "turnover_parity": turnover_parity(curves),
        "verdict": v,
        "honest_limits": [
            "K>1 blends carry less than the 8% risk budget -- median_exposure_used prints how "
            "much of it each K actually uses, so a lower CAGR is not a free lunch lost, it is "
            "risk not taken",
            "no leverage top-up: production sizing is downgrade-only, so a blend is never "
            "scaled back to 8%",
            "starting offsets are the first 20 bars after 2020-01-01 (same set as r2484), not a "
            "distribution over arbitrary start dates",
            "the ETF pool is the surviving universe (same bias as r2484/r2486, not re-priced here)",
        ],
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"evidence_cutoff": payload["evidence_cutoff"],
                      "verdict": v,
                      "turnover_parity": payload["turnover_parity"],
                      "curves": [{k: c[k] for k in ("k", "median_cagr_pp", "min_cagr_pp",
                                                    "max_cagr_pp", "sd_pp",
                                                    "median_exposure_used")}
                                 for c in curves]}, ensure_ascii=False, indent=1))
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
        print("CHECK FAILED criteria echo drifted from the frozen prereg -- write the new "
              "criteria down first")
        return 1
    cut = d.get("evidence_cutoff")
    if cut != panel_last:
        print("STALE face cutoff %s != panel last bar %s -- the chain should rebuild this face"
              % (cut, panel_last))
        return 3
    curves = d.get("curves", [])
    if [c.get("k") for c in curves] != list(K_GRID):
        print("CHECK FAILED K curve set %r != frozen grid %r"
              % ([c.get("k") for c in curves], list(K_GRID)))
        return 1
    again = verdict(curves)
    if again != d.get("verdict"):
        print("CHECK FAILED verdict does not re-derive: face %r vs recomputed %r"
              % (d.get("verdict", {}).get("verdict"), again.get("verdict")))
        return 1
    par = turnover_parity(curves)
    if par != d.get("turnover_parity"):
        print("CHECK FAILED turnover parity does not re-derive: face %r vs recomputed %r"
              % (d.get("turnover_parity"), par))
        return 1
    print("OK cutoff %s == panel last bar, %d K curves (%s), verdict %s, turnover parity %s"
          % (cut, len(curves), "/".join(str(c["k"]) for c in curves), again["verdict"],
             "ok" if par.get("ok") else par))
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
