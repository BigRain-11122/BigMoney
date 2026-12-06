"""Residual veto, size split -- does a denser rebalance grid add evidence?

r2519 measured the residual-veto edge inside each size tercile at the published
20-trading-day grid (73 rebalances) and found the large tercile at
``+0.193pp/period, t = 1.96`` -- just under the frozen t>=2 bar.  The obvious
next move is "take more samples": rebalance every 10 days (146 observations) or
every 5 (292) and see whether the large-cap t finally clears 2.

That move is a trap, and this face prices the trap instead of taking it.  A
20-day forward return sampled every 10 days contains ten days of the *previous*
observation.  The observations are therefore autocorrelated by construction, the
naive standard error ``std(d)/sqrt(n)`` is too small, and the t-statistic grows
like ``sqrt(density)`` even when the underlying edge is unchanged.  Reporting
that number as "more evidence" is the same error as counting one day twice.

What this face reports for each density (stride 20 / 15 / 10 / 5):

  * ``periods``      -- how many rebalances the grid produces.
  * ``mean_pp``      -- mean per-rebalance gross difference B - A (the edge).
  * ``naive_t``      -- the textbook t, which assumes independence.
  * ``nw_t``         -- Newey-West t with lag = ceil(HOLD/stride) - 1, i.e. the
                        t that survives the overlap it was built from.
  * ``phase_min_t``  -- the *worst* non-overlapping phase: split the grid into
                        HOLD/stride interleaved sub-grids, each of which counts
                        every trading day at most once, and take the minimum t.
                        This is the most conservative honest reading of "how
                        much independent evidence is there".
  * ``effective_n``  -- ``periods * stride / HOLD``, the number of truly
                        independent 20-day bets the grid contains.

Judgement (frozen here, before any number is read):
  * SAMPLE_INFLATION_ONLY   -- dense naive_t >= 2 but nw_t < 2 and phase_min_t < 2:
                               the extra periods are re-counted days.
  * DENSITY_ADDS_EVIDENCE   -- nw_t >= 2 and phase_min_t >= 2 at the densest grid.
  * PHASE_LUCK              -- nw_t >= 2 but some non-overlapping phase is < 2.
  * DENSE_STILL_SHORT       -- even the naive t never reaches 2.

Everything about the score, the pool, the cost and the size split is imported
from ``astock_resid_veto_layer`` / ``astock_resid_veto_size_split`` so the three
faces cannot drift apart.  Only gross returns enter the audit statistic: a
20-day return on a 10-day rebalance is a double-counted book, and its net
return is not an annualisable quantity.  Cost is a level, not an inference.

Usage
-----
    python scripts/astock_resid_veto_size_dense.py run
    python scripts/astock_resid_veto_size_dense.py check
    python scripts/astock_resid_veto_size_dense.py selftest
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
    FIRST_DATE,
    HOLD,
    daily_returns,
    load_panel,
    market_return,
)
from astock_resid_veto_layer import (  # noqa: E402
    panel_frontier,
    score_slice,
)
from astock_resid_veto_size_split import (  # noqa: E402
    TERCILES,
    split_period,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_size_dense.json")
DENSITIES = (20, 15, 10, 5)   # trading days between rebalances
BASE = 5                      # the build grid: every row multiple of BASE
MIN_PERIODS = 12
FOCUS = "large"               # the tercile r2519 left at t = 1.96


def _nw_se(d: np.ndarray, lag: int) -> float:
    """Newey-West standard error of the sample mean, Bartlett kernel."""
    n = len(d)
    if n < 3:
        return float("nan")
    m = d.mean()
    dev = d - m
    # ddof=1 so that lag 0 reproduces the textbook standard error exactly
    gamma0 = float(np.dot(dev, dev)) / (n - 1)
    var = gamma0
    for l in range(1, min(lag, n - 1) + 1):
        c = float(np.dot(dev[l:], dev[:-l])) / n
        var += 2.0 * (1.0 - l / (lag + 1.0)) * c
    # an overlap-robust variance can come out negative on a short, noisy series;
    # clamp at the iid floor rather than reporting a complex t
    var = max(var, gamma0 * 1e-12)
    return math.sqrt(var / n)


def _tstat(d: np.ndarray):
    """Naive t with the r2475 zero-variance guard."""
    n = len(d)
    if n < 3:
        return None, None, None
    m = float(d.mean())
    se = float(d.std(ddof=1) / math.sqrt(n))
    zero_var = se <= 1e-12 * max(1.0, abs(m))
    return m, se, (m / se) if (se > 0 and not zero_var) else None


def build_series(dates, symbols, close, amount, shares, stride: int = BASE):
    """One pass over the panel at `stride`, returning per-rebalance gross diffs.

    Row ``i`` is ``{"date": ..., "small": gB-gA, "mid": ..., "large": ...}``.
    Only gross returns: see the module docstring for why net is not used here.
    """
    rets = daily_returns(close)
    mkt = market_return(rets)

    start = 0
    while start < len(dates) and dates[start] < FIRST_DATE:
        start += 1
    start = max(start, 200)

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
        if len(parts) < len(TERCILES):
            t += stride
            continue
        rows.append({"date": dates[t], **{k: parts[k]["gross_B"] - parts[k]["gross_A"]
                                          for k in TERCILES}})
        t += stride
    return rows


def _series_at(series, stride: int, offset: int = 0):
    """Sub-grid of the BASE series: every (stride/BASE)-th row from `offset`."""
    step = max(1, stride // BASE)
    return series[offset::step]


def _phase(series, stride: int, p: int):
    """Non-overlapping phase p of the stride grid.

    The stride grid sits at base indices 0, step, 2*step, ...  Taking every
    k-th element of it (k = HOLD/stride) leaves a grid that counts each
    trading day at most once; phase p starts at base index p*step.
    """
    step = max(1, stride // BASE)
    k = HOLD // stride if HOLD % stride == 0 else 1
    return series[p * step::step * k]


def density_stats(series, stride: int) -> dict:
    sub = _series_at(series, stride)
    d = np.array([r[FOCUS] for r in sub], dtype=np.float64)
    d = d[np.isfinite(d)]
    mean, se, naive_t = _tstat(d)
    lag = max(0, int(math.ceil(HOLD / float(stride))) - 1)
    nw = _nw_se(d, lag) if len(d) >= 3 else float("nan")
    nw_t = (mean / nw) if (mean is not None and np.isfinite(nw) and nw > 0) else None
    # non-overlapping phases: HOLD/stride sub-grids, each counting a day once
    k = HOLD // stride if HOLD % stride == 0 else 1
    phases = []
    for p in range(k):
        ph = np.array([r[FOCUS] for r in _phase(series, stride, p)], dtype=np.float64)
        ph = ph[np.isfinite(ph)]
        _, _, pt = _tstat(ph)
        phases.append({"phase": p, "periods": int(len(ph)), "t": pt})
    ts = [p["t"] for p in phases if p["t"] is not None]
    return {
        "stride": stride,
        "periods": int(len(d)),
        "effective_n": (len(d) * stride / float(HOLD)) if d.size else None,
        "mean_pp": (mean * 100.0) if mean is not None else None,
        "naive_se_pp": (se * 100.0) if se is not None else None,
        "naive_t": naive_t,
        "nw_lag": lag,
        "nw_se_pp": (nw * 100.0) if np.isfinite(nw) else None,
        "nw_t": nw_t,
        "phases": phases,
        "phase_min_t": (min(ts) if ts else None),
    }


def summarise(series) -> dict:
    out = {str(s): density_stats(series, s) for s in DENSITIES}
    return {"densities": out, "focus": FOCUS,
            "by_tercile_at_densest": {
                k: {
                    "mean_pp": {str(s): (float(np.nanmean([r[k] for r in _series_at(series, s)])) * 100.0)
                                for s in DENSITIES},
                } for k in TERCILES}}


def verdict(s: dict) -> tuple[str, dict]:
    base = s["densities"][str(DENSITIES[0])]
    dense = s["densities"][str(DENSITIES[-1])]
    detail = {
        "base_naive_t": base["naive_t"],
        "dense_naive_t": dense["naive_t"],
        "dense_nw_t": dense["nw_t"],
        "dense_phase_min_t": dense["phase_min_t"],
        "inflation": (dense["naive_t"] / base["naive_t"])
        if (base["naive_t"] and dense["naive_t"]) else None,
    }
    naive = dense["naive_t"]
    nw = dense["nw_t"]
    pmin = dense["phase_min_t"]
    if naive is None or naive < 2.0:
        return "DENSE_STILL_SHORT", detail
    if nw is not None and nw >= 2.0 and pmin is not None and pmin >= 2.0:
        return "DENSITY_ADDS_EVIDENCE", detail
    if nw is not None and nw >= 2.0:
        return "PHASE_LUCK", detail
    return "SAMPLE_INFLATION_ONLY", detail


def load_face():
    with open(OUT, "r", encoding="utf-8") as fh:
        return json.load(fh)


def cmd_check() -> int:
    face = load_face()
    frontier, _sampled, _share = panel_frontier()
    have = face.get("panel", {}).get("last")
    if frontier and have and frontier > have:
        print("STALE face cutoff %s behind panel frontier %s -- rerun `run`" % (have, frontier))
        return 3
    d = face.get("summary", {}).get("densities", {})
    base = d.get(str(DENSITIES[0]), {})
    dense = d.get(str(DENSITIES[-1]), {})
    print("CHECK_OK verdict=%s base_t=%s dense_naive_t=%s dense_nw_t=%s dense_phase_min_t=%s" % (
        face.get("verdict"),
        "%.2f" % base["naive_t"] if base.get("naive_t") is not None else "n/a",
        "%.2f" % dense["naive_t"] if dense.get("naive_t") is not None else "n/a",
        "%.2f" % dense["nw_t"] if dense.get("nw_t") is not None else "n/a",
        "%.2f" % dense["phase_min_t"] if dense.get("phase_min_t") is not None else "n/a"))
    return 0


def selftest() -> int:
    ok = 0
    total = 0
    rng = np.random.default_rng(11)

    def chk(cond, name):
        nonlocal ok, total
        total += 1
        print(("PASS " if cond else "FAIL ") + name)
        ok += int(bool(cond))

    # L1 -- a lag-0 Newey-West standard error IS the naive standard error
    d = rng.normal(0.01, 0.05, 400)
    naive = float(d.std(ddof=1) / math.sqrt(len(d)))
    chk(abs(_nw_se(d, 0) - naive) < 1e-12, "L1 lag-0 Newey-West equals the naive standard error")
    # an AR(1) with rho=0.5 has a positive long-run variance: the robust error
    # must be wider than the iid one, or the audit is blind to overlap
    ar = np.zeros(2000)
    for i in range(1, 2000):
        ar[i] = 0.5 * ar[i - 1] + rng.normal()
    ar_naive = float(ar.std(ddof=1) / math.sqrt(len(ar)))
    chk(_nw_se(ar, 5) > 1.3 * ar_naive, "L1b a positively autocorrelated series gets a wider robust error")

    # L2 -- overlapping windows: the honest error scales like sqrt(density)
    n = 4000
    steps = rng.normal(0, 1, n)
    # a 20-day return is the sum of 20 daily shocks; sampling every 10 days
    # overlaps by 10, so the induced correlation is 0.5
    win = np.convolve(steps, np.ones(20), mode="valid")
    dense = win[::10]
    sparse = win[::20]
    t_dense_naive = dense.mean() / (dense.std(ddof=1) / math.sqrt(len(dense)))
    t_sparse_naive = sparse.mean() / (sparse.std(ddof=1) / math.sqrt(len(sparse)))
    ratio = abs(t_dense_naive / t_sparse_naive)
    chk(1.15 < ratio < 1.80, "L2 doubling density inflates the naive t by roughly sqrt(2) (got %.2f)" % ratio)
    nw_dense = _nw_se(dense, 1)
    chk(abs(nw_dense / (dense.std(ddof=1) / math.sqrt(len(dense)))) > 1.15,
        "L2b the Newey-West error pays for the ten re-counted days")

    # L3 -- phase minimum is never above the naive t of the same grid
    series = [{"date": "2020-01-%02d" % (i % 28 + 1), FOCUS: v}
              for i, v in enumerate(rng.normal(0.002, 0.03, 300))]
    s10 = density_stats(series, 10)
    chk(s10["phase_min_t"] is None or s10["phase_min_t"] <= s10["naive_t"] + 1e-12,
        "L3 the worst non-overlapping phase never beats the pooled t")
    chk(len(s10["phases"]) == 2, "L3b a 10-day grid on a 20-day hold has exactly two phases")

    # L4 -- the phases are a partition of the grid, and the base grid is phase 0
    #       of itself (HOLD/stride == 1)
    chk([r["date"] for r in _phase(series, 5, 0)] == [r["date"] for r in series[0::4]],
        "L4 the base grid is phase 0 of a 5-day grid (every 20th row)")
    chk([r[FOCUS] for r in _phase(series, 10, 1)] == [r[FOCUS] for r in series[2::4]],
        "L4b phase 1 of a 10-day grid starts two base rows in")
    cover = sum(len(_phase(series, 5, p)) for p in range(4))
    chk(len(series) - 4 < cover <= len(series),
        "L4c the four 5-day phases cover every base row at most once")

    # L5 -- a flat series is not evidence (r2475 zero-variance guard)
    flat = [{"date": "2020-01-01", FOCUS: 0.0} for _ in range(60)]
    st = density_stats(flat, 20)
    chk(st["naive_t"] is None and st["nw_t"] is None, "L5 a constant difference has no t-statistic")

    # L6 -- verdict vocabulary matches the shapes it claims to describe
    def mk(base_t, dense_naive, dense_nw, dense_pmin):
        return {"densities": {str(DENSITIES[0]): {"naive_t": base_t},
                              str(DENSITIES[-1]): {"naive_t": dense_naive, "nw_t": dense_nw,
                                                   "phase_min_t": dense_pmin}}}
    chk(verdict(mk(1.9, 2.7, 1.95, 1.7))[0] == "SAMPLE_INFLATION_ONLY", "L6 inflation-only shape")
    chk(verdict(mk(1.9, 2.9, 2.4, 2.2))[0] == "DENSITY_ADDS_EVIDENCE", "L7 genuine-density shape")
    chk(verdict(mk(1.9, 2.9, 2.1, 1.6))[0] == "PHASE_LUCK", "L8 phase-luck shape")
    chk(verdict(mk(1.2, 1.8, 1.4, 1.0))[0] == "DENSE_STILL_SHORT", "L9 short-at-every-density shape")

    # L10 -- the audit must not manufacture significance: a small-cap-only signal
    #        leaves the large tercile flat at every density
    nst = 900
    logsize = rng.normal(0, 1, nst)
    resid = rng.normal(0, 1, nst)
    q = np.clip((np.argsort(np.argsort(resid)) * 5 / nst).astype(int), 0, 4)
    fwd = np.where(logsize < np.quantile(logsize, 1 / 3.0), 0.02, 0.0)
    parts = split_period(np.arange(nst), resid, q, fwd, logsize)
    chk(abs(parts["large"]["gross_B"] - parts["large"]["gross_A"]) < 1e-12,
        "L10 a small-cap-only signal leaves the large tercile exactly flat")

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
    series = build_series(dates, symbols, close, amount, shares, stride=BASE)
    if len(series) < MIN_PERIODS:
        print("no rebalances -- panel empty or gates too tight")
        return 2
    summary = summarise(series)
    v, detail = verdict(summary)
    frontier, sampled, share = panel_frontier()
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_size_dense",
        "spec": {"hold": HOLD, "densities": list(DENSITIES), "build_stride": BASE,
                 "focus": FOCUS, "statistic": "gross B-A per rebalance"},
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1],
                  "frontier": frontier, "frontier_sampled": sampled,
                  "frontier_share": share},
        "rebalances_at_build_stride": len(series),
        "summary": summary,
        "verdict": v,
        "verdict_detail": detail,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s  focus=%s  (gross B-A per rebalance)" % (v, FOCUS))
    print("  %-6s %-7s %-9s %-9s %-8s %-8s %s" % (
        "stride", "periods", "eff_n", "mean_pp", "naive_t", "nw_t", "phase_min_t"))
    for s in DENSITIES:
        d = summary["densities"][str(s)]
        print("  %-6d %-7d %-9s %-9s %-8s %-8s %s" % (
            s, d["periods"],
            "%.0f" % d["effective_n"] if d["effective_n"] else "n/a",
            "%.4f" % d["mean_pp"] if d["mean_pp"] is not None else "n/a",
            "%.2f" % d["naive_t"] if d["naive_t"] is not None else "n/a",
            "%.2f" % d["nw_t"] if d["nw_t"] is not None else "n/a",
            "%.2f" % d["phase_min_t"] if d["phase_min_t"] is not None else "n/a"))
    for k in TERCILES:
        m = summary["by_tercile_at_densest"][k]["mean_pp"]
        print("  %-5s " % k + "  ".join("%d:%+.4fpp" % (s, m[str(s)]) for s in DENSITIES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
