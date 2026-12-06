#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Residual veto, by year -- is the ranking power behind the veto fading?

r2519-r2524 all report the *portfolio* face of the residual veto: arm B (drop the
top-residual quintile) minus arm A (the whole pool), gross, net of a 2x8bp bill,
inside size terciles, across calendar years.  r2524 showed the 2026 weakness is
in the signal, not the bill (+0.1040pp gross vs +0.0774pp net, turnover falling).

None of those faces asks the upstream question: **is the residual *ranking* itself
still predicting?**  A portfolio spread can stay positive while the underlying
information coefficient decays toward zero, and it can also be strong in the tails
while the middle goes noisy.  The IC is the cleanest read of "does the sort work",
and it is what a decaying alpha shows up in first.

This face keeps the same grid as ``astock_resid_reversal_probe`` (non-overlapping
20-day rebalances, same eligible pool, same cross-sectional residual on
[1, beta, logsize]) and reports the Spearman rank IC of residual against the
forward 20-day return, **per calendar year**, plus the two-halves split.

Sign convention: the residual is ``r20 - fitted`` -- a *high* residual is a name
that has outrun its beta/size, i.e. an overpriced one.  A working reversal factor
therefore shows a **negative** IC (high residual -> low forward return), which is
exactly why the veto (drop the top quintile) earns.  A negative IC is the
"signal", not an error; the verdict language below is written for that sign.

Judgement (frozen here, before any number is read):

  * IC_INSUFFICIENT -- fewer than MIN_PERIODS rebalances.
  * IC_BELOW_NOISE  -- |pooled t| < 2: the sort is not separable from zero.
  * IC_SIGN_FLIPPED -- pooled mean >= 0: the reversal direction itself is gone.
  * IC_ONE_ERA      -- some qualifying year has a non-negative mean: the power is
                       a property of an era, not of the panel.
  * IC_DECAYS       -- |last qualifying year| < DECAY_RATIO * |first half|: the
                       sort still works on average but is materially weaker now.
  * IC_HOLDS_STRONG -- none of the above: negative in every qualifying year and
                       the recent year keeps at least DECAY_RATIO of the first
                       half's magnitude.

Thin years (n < MIN_YEAR_PERIODS) are reported but never used to claim "every
year" (r1875: a thin year is data, not a verdict).

Usage
-----
    python scripts/astock_resid_veto_ic_year.py run
    python scripts/astock_resid_veto_ic_year.py check
    python scripts/astock_resid_veto_ic_year.py selftest
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from astock_resid_reversal_probe import (  # noqa: E402
    HOLD,
    load_panel,
    run as probe_run,
    summarise,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_ic_year.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_year_cost.json")
MIN_PERIODS = 12
MIN_YEAR_PERIODS = 6
DECAY_RATIO = 0.5
KEY = "ic_resid"
STRIDE = HOLD


def _tstat(vals):
    """Mean, standard error and t with the r2475 zero-variance guard."""
    d = np.asarray(vals, dtype=np.float64)
    n = len(d)
    if n < 3:
        return None, None, None
    m = float(d.mean())
    se = float(d.std(ddof=1) / math.sqrt(n))
    zero_var = se <= 1e-12 * max(1.0, abs(m))
    return m, se, (m / se) if (se > 0 and not zero_var) else None


def _bucket(date: str) -> str:
    """Calendar year of a rebalance date (the panel's dates are ISO strings)."""
    return str(date)[:4]


def build_series(dates, symbols, close, amount, shares, stride: int = STRIDE):
    """One row per non-overlapping rebalance, carrying only what this face needs.

    The IC itself is produced by ``astock_resid_reversal_probe.run`` -- this face
    does not re-implement the residual, the eligibility gate, or the forward
    window.  It separates the two questions: the probe owns *what the IC is*,
    this face owns *how it moves through time*.
    """
    rows = probe_run(dates, symbols, close, amount, shares, stride=stride)
    out = []
    for r in rows:
        v = r.get(KEY)
        if v is None or not np.isfinite(v):
            continue
        out.append({"date": r["date"], "ic": float(v), "n": int(r.get("n", 0))})
    return out


def year_stats(rows):
    """Per-year IC level, t, and the share of negative periods."""
    years = {}
    for r in rows:
        years.setdefault(_bucket(r["date"]), []).append(r)
    per_year = {}
    for y in sorted(years):
        grp = years[y]
        vals = [r["ic"] for r in grp]
        m, _se, t = _tstat(vals)
        per_year[y] = {
            "periods": int(len(grp)),
            "mean": m,
            "t": t,
            "negative_share": float(np.mean([v < 0 for v in vals])),
            "first_date": grp[0]["date"],
            "last_date": grp[-1]["date"],
        }
    return per_year


def halves(rows):
    """Split the rebalance list in two by time -- non-overlapping, covering all.

    r2523's two-halves rule, applied to the IC: each period belongs to exactly
    one half, and the split is by position (the grid is already time-ordered),
    so no period is counted twice and none is dropped.
    """
    mid = len(rows) // 2
    parts = [("first", rows[:mid]), ("second", rows[mid:])]
    out = {}
    for name, grp in parts:
        vals = [r["ic"] for r in grp]
        m, _se, t = _tstat(vals)
        out[name] = {
            "periods": int(len(grp)),
            "mean": m,
            "t": t,
            "first_date": grp[0]["date"] if grp else None,
            "last_date": grp[-1]["date"] if grp else None,
        }
    return out


def pooled_stats(rows):
    """Pooled IC over every rebalance (the number the probe reports as 'residual')."""
    vals = [r["ic"] for r in rows]
    m, _se, t = _tstat(vals)
    return {
        "periods": int(len(vals)),
        "mean": m,
        "t": t,
        "negative_share": float(np.mean([v < 0 for v in vals])) if vals else None,
    }


def verdict(pooled: dict, per_year: dict, two_halves: dict):
    """Frozen judgement: is the ranking power still a property of the panel?"""
    qual = sorted(y for y in per_year if per_year[y]["periods"] >= MIN_YEAR_PERIODS)
    detail = {
        "pooled_mean": pooled["mean"],
        "pooled_t": pooled["t"],
        "pooled_negative_share": pooled["negative_share"],
        "qualifying_years": qual,
    }
    if pooled["periods"] < MIN_PERIODS:
        return "IC_INSUFFICIENT", detail
    if pooled["t"] is None or abs(pooled["t"]) < 2.0:
        return "IC_BELOW_NOISE", detail
    if pooled["mean"] is None or pooled["mean"] >= 0.0:
        return "IC_SIGN_FLIPPED", detail

    pos_years = [y for y in qual if (per_year[y]["mean"] or 0.0) >= 0.0]
    detail["positive_years"] = pos_years
    detail["halves"] = two_halves
    if pos_years:
        return "IC_ONE_ERA", detail

    first_half = two_halves.get("first", {}).get("mean")
    last_year = qual[-1] if qual else None
    detail["last_qualifying_year"] = last_year
    detail["last_year_mean"] = per_year[last_year]["mean"] if last_year else None
    if first_half is not None and last_year is not None and abs(first_half) > 1e-12:
        ratio = abs(per_year[last_year]["mean"] or 0.0) / abs(first_half)
    else:
        ratio = None
    detail["decay_ratio"] = ratio
    if ratio is not None and ratio < DECAY_RATIO:
        return "IC_DECAYS", detail
    return "IC_HOLDS_STRONG", detail


def reference_cutoff():
    """Cutoff of the upstream portfolio face (a JSON read, ~0s).

    Same rule as r2521: borrow freshness evidence from a card whose leg already
    paid the panel read instead of rebuilding the panel inside check().  A
    missing reference is the third state -- unjudged, neither green nor red.
    """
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
        print("STALE face cutoff %s behind upstream reference %s -- rerun `run`" % (have, ref))
        return 3
    if not ref:
        print("freshness unjudged: upstream reference missing")
    s = face.get("summary", {})
    pooled = s.get("pooled", {})
    print("CHECK_OK verdict=%s pooled_ic=%s t=%s neg_share=%s" % (
        face.get("verdict"),
        "%.4f" % pooled["mean"] if pooled.get("mean") is not None else "n/a",
        "%.2f" % pooled["t"] if pooled.get("t") is not None else "n/a",
        "%.2f" % pooled["negative_share"] if pooled.get("negative_share") is not None else "n/a"))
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

    def rows_for(year, vals):
        return [{"date": "%s-01-%02d" % (year, i + 1), "ic": v, "n": 100}
                for i, v in enumerate(vals)]

    # L1 -- bucket is the calendar year
    chk(_bucket("2024-03-14") == "2024", "L1 bucket is the year", _bucket("2024-03-14"))

    # L2 -- year_stats buckets each period exactly once
    sample = rows_for("2021", [-0.05, -0.06, -0.04]) + rows_for("2022", [-0.03, -0.02, -0.01])
    py = year_stats(sample)
    chk(py["2021"]["periods"] == 3 and py["2022"]["periods"] == 3,
        "L2 periods split by year", str({k: v["periods"] for k, v in py.items()}))
    chk(abs(py["2021"]["mean"] - (-0.05)) < 1e-12, "L2b mean is the mean of its own year")

    # L3 -- a negative-in-every-year, strong, non-decaying series holds
    strong = []
    for y, base in (("2021", -0.08), ("2022", -0.075), ("2023", -0.07)):
        strong += rows_for(y, [base + 0.001 * i for i in range(8)])
    v3, d3 = verdict(pooled_stats(strong), year_stats(strong), halves(strong))
    chk(v3 == "IC_HOLDS_STRONG", "L3 negative every year, recent keeps magnitude -> IC_HOLDS_STRONG", v3)

    # L4 -- pooled |t| < 2 is below noise
    noisy = rows_for("2021", [-0.01, 0.02, -0.03, 0.01, -0.02, 0.00]) * 2
    v4, _ = verdict(pooled_stats(noisy), year_stats(noisy), halves(noisy))
    chk(v4 == "IC_BELOW_NOISE", "L4 |t|<2 -> IC_BELOW_NOISE", v4)

    # L5 -- a positive pooled mean flips the sign
    flipped = rows_for("2021", [0.05 + 0.001 * i for i in range(8)]) * 3
    v5, _ = verdict(pooled_stats(flipped), year_stats(flipped), halves(flipped))
    chk(v5 == "IC_SIGN_FLIPPED", "L5 positive pooled mean -> IC_SIGN_FLIPPED", v5)

    # L6 -- one non-negative year makes the power an era, and names it
    one_era = (rows_for("2021", [-0.08 + 0.001 * i for i in range(8)])
               + rows_for("2022", [-0.07 + 0.001 * i for i in range(8)])
               + rows_for("2023", [0.02 + 0.001 * i for i in range(8)]))
    v6, d6 = verdict(pooled_stats(one_era), year_stats(one_era), halves(one_era))
    chk(v6 == "IC_ONE_ERA", "L6 a non-negative year -> IC_ONE_ERA", v6)
    chk(d6["positive_years"] == ["2023"], "L6b names the non-negative year", str(d6["positive_years"]))

    # L7 -- the last year materially weaker than the first half decays
    rng = np.random.default_rng(7)
    decay = []
    for y in ("2021", "2022", "2023"):
        decay += rows_for(y, list(-0.10 + rng.normal(0.0, 0.005, 8)))
    decay += rows_for("2024", list(-0.02 + rng.normal(0.0, 0.005, 8)))
    v7, d7 = verdict(pooled_stats(decay), year_stats(decay), halves(decay))
    chk(v7 == "IC_DECAYS", "L7 last year < half of first half -> IC_DECAYS", v7)
    chk(d7["decay_ratio"] is not None and d7["decay_ratio"] < 0.5,
        "L7b decay_ratio is exposed", str(d7["decay_ratio"]))

    # L8 -- a thin year is reported but never qualifies
    thin = (rows_for("2021", [-0.08 + 0.001 * i for i in range(8)])
            + rows_for("2023", [-0.07 + 0.001 * i for i in range(8)])
            + rows_for("2022", [-0.001, 0.001]))
    py8 = year_stats(thin)
    v8, d8 = verdict(pooled_stats(thin), py8, halves(thin))
    chk(py8["2022"]["periods"] == 2, "L8 thin year still reported", str(py8["2022"]["periods"]))
    chk("2022" not in d8["qualifying_years"], "L8b thin year never qualifies",
        str(d8["qualifying_years"]))
    chk(v8 != "IC_ONE_ERA", "L8c a thin non-negative year cannot flip the verdict", v8)

    # L9 -- halves are non-overlapping and cover every period
    h9 = halves(sample)
    chk(h9["first"]["periods"] + h9["second"]["periods"] == len(sample),
        "L9 halves cover every period exactly once")

    # L10 -- constant series has zero variance -> t is None (r2475 guard)
    const = rows_for("2021", [-0.05] * 8)
    p10 = pooled_stats(const)
    chk(p10["t"] is None, "L10 zero-variance series reports t=None", str(p10["t"]))

    # L11 -- negative_share counts the sign the factor should have
    chk(abs(pooled_stats(sample)["negative_share"] - 1.0) < 1e-12,
        "L11 negative_share counts negative IC")

    # L12/L13 -- a face behind its reference says STALE; a missing reference is unjudged
    global OUT, REF
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="icyear_")
    tmp = os.path.join(tmpdir, "face.json")
    face = {"panel": {"last": "2026-12-04"},
            "summary": {"pooled": {"mean": -0.05, "t": -4.0, "negative_share": 0.9}},
            "verdict": "IC_HOLDS_STRONG"}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh)
    newer_ref = os.path.join(tmpdir, "ref.json")
    with open(newer_ref, "w", encoding="utf-8") as fh:
        json.dump({"evidence_cutoff": "2026-12-05"}, fh)
    old_out, old_ref = OUT, REF
    try:
        OUT = tmp
        REF = newer_ref
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_stale = cmd_check()
        chk(rc_stale == 3 and "STALE" in buf.getvalue(),
            "L12 a face behind its reference prints STALE and returns 3")

        REF = os.path.join(tmpdir, "missing.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_unjudged = cmd_check()
        chk(rc_unjudged == 0 and "unjudged" in buf.getvalue(),
            "L13 a missing reference is unjudged (rc0 with the word on the face)")
    finally:
        OUT, REF = old_out, old_ref

    # L14 -- build_series keeps only finite ICs and preserves the date
    class _Probe:
        @staticmethod
        def run(dates, symbols, close, amount, shares, stride=20):
            return [{"date": "2021-01-01", "ic_resid": 0.1, "n": 50},
                    {"date": "2021-01-21", "ic_resid": float("nan"), "n": 50},
                    {"date": "2021-02-10", "ic_resid": -0.2, "n": 50}]

    global probe_run
    old_probe = probe_run
    try:
        probe_run = _Probe.run
        series = build_series([], [], None, None, None)
    finally:
        probe_run = old_probe
    chk(len(series) == 2 and series[0]["date"] == "2021-01-01" and series[1]["date"] == "2021-02-10",
        "L14 build_series drops non-finite ICs and keeps dates", str(series))

    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--stride", type=int, default=STRIDE)
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return cmd_check()

    dates, symbols, close, amount, shares = load_panel()
    series = build_series(dates, symbols, close, amount, shares, stride=args.stride)
    if len(series) < MIN_PERIODS:
        print("no rebalances -- panel empty or gates too tight")
        return 2

    per_year = year_stats(series)
    two_halves = halves(series)
    pooled = pooled_stats(series)
    v, detail = verdict(pooled, per_year, two_halves)

    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_ic_year",
        "spec": {
            "hold": HOLD,
            "stride": args.stride,
            "statistic": "Spearman rank IC of residual vs forward 20d return",
            "sign": "high residual = overpriced; a working reversal factor has negative IC",
            "min_year_periods": MIN_YEAR_PERIODS,
            "decay_ratio": DECAY_RATIO,
            "engine": "astock_resid_reversal_probe.run (no re-implementation)",
        },
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1]},
        "rebalances": len(series),
        "summary": {"pooled": pooled, "by_year": per_year, "halves": two_halves},
        "verdict": v,
        "verdict_detail": detail,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s  (residual rank IC per non-overlapping rebalance)" % v)
    print("  %-6s %-8s %-10s %-8s %-9s" % ("year", "periods", "ic_mean", "t", "neg_share"))
    for y in sorted(per_year):
        r = per_year[y]
        print("  %-6s %-8d %+.4f    %-8s %.3f" % (
            y, r["periods"],
            r["mean"] if r["mean"] is not None else float("nan"),
            ("%+.2f" % r["t"]) if r["t"] is not None else "n/a",
            r["negative_share"]))
    print("  %-6s %-8d %+.4f    %-8s %.3f" % (
        "POOL", pooled["periods"],
        pooled["mean"] if pooled["mean"] is not None else float("nan"),
        ("%+.2f" % pooled["t"]) if pooled["t"] is not None else "n/a",
        pooled["negative_share"] if pooled["negative_share"] is not None else float("nan")))
    for name in ("first", "second"):
        h = two_halves[name]
        print("  %-6s %-8d %+.4f    %-8s" % (
            name.upper(), h["periods"],
            h["mean"] if h["mean"] is not None else float("nan"),
            ("%+.2f" % h["t"]) if h["t"] is not None else "n/a"))
    print("detail %s" % json.dumps(detail, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
