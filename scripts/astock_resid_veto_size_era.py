"""Residual veto, size split -- is the small-cap edge one era or every era?

r2519 measured the residual-veto edge inside each size tercile and found it
living in small caps (mean +0.317pp/period, t = 5.09).  r2520 then killed the
"rebalance denser for more samples" road (PHASE_LUCK).  Both faces report a
pooled number over 2020-2026.  A pooled number cannot answer the question the
money actually asks: *did this edge exist in the years we would trade it, or is
it one regime that has already passed?*

This face splits the same non-overlapping 20-day grid by calendar year and by
window half, per size tercile, and says how concentrated the pooled edge is.

What it reports (per tercile):

  * ``years[YYYY]``  -- n, mean_pp, t for each calendar year of rebalance dates.
  * ``halves``       -- first vs second half of the period list.
  * ``positive_years`` / ``qualifying_years`` -- a year qualifies only with
                        ``n >= MIN_YEAR_PERIODS`` (thin years are reported but
                        never used to claim "every year").
  * ``top_year_share`` -- the largest single year's share of the *sum* of
                        per-period B-A.  Only defined when that sum is positive.
  * ``pooled``       -- mean_pp, t over all periods at this grid.

Judgement (frozen here, before any number is read), on the focus tercile:

  * EDGE_ELSEWHERE   -- pooled mean <= 0: there is no edge to date-stamp.
  * EDGE_EVERY_YEAR  -- every qualifying year has a positive mean and there are
                        at least three qualifying years.
  * EDGE_MOST_YEARS  -- positive in at least two thirds of qualifying years.
  * EDGE_IS_ONE_ERA  -- anything less: the pooled number is carried by a minority
                        of the years it claims to describe.

The grid is the published 20-day rebalance (stride == HOLD), so every period
counts its own 20 days once.  Gross returns only, same as the two faces this
one extends -- cost is a level, not an inference.

Everything about the score, the pool, the cost and the terciles is imported
from ``astock_resid_veto_layer`` / ``astock_resid_veto_size_split`` so the faces
cannot drift apart.

Usage
-----
    python scripts/astock_resid_veto_size_era.py run
    python scripts/astock_resid_veto_size_era.py check
    python scripts/astock_resid_veto_size_era.py selftest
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

OUT = os.path.join(ROOT, "results", "astock_resid_veto_size_era.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_layer.json")
MIN_PERIODS = 12
MIN_YEAR_PERIODS = 6
FOCUS = "small"          # the tercile r2519 located the edge in
STRIDE = HOLD            # non-overlapping: every period owns its 20 days


def _tstat(d: np.ndarray):
    """Mean, standard error and t with the r2475 zero-variance guard."""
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
    """One pass over the panel; one row per non-overlapping rebalance.

    Row ``i`` is ``{"date": ..., "small": gB-gA, "mid": ..., "large": ...}``.
    Identical construction to ``astock_resid_veto_size_dense.build_series``
    with stride == HOLD, kept here so this face owns its own row shape.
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


def era_stats(series, tercile: str) -> dict:
    """Per-year, per-half and pooled readings for one tercile."""
    vals = np.array([r[tercile] for r in series], dtype=np.float64)
    dates = [r["date"] for r in series]
    vals = vals[np.isfinite(vals)]
    keep = [d for d, r in zip(dates, series) if np.isfinite(r[tercile])]

    years = {}
    for d, v in zip(keep, vals):
        years.setdefault(_bucket(d), []).append(float(v))

    per_year = {}
    for y in sorted(years):
        arr = np.array(years[y], dtype=np.float64)
        m, _se, tt = _tstat(arr)
        per_year[y] = {
            "periods": int(len(arr)),
            "mean_pp": (m * 100.0) if m is not None else None,
            "t": tt,
            "sum_pp": float(arr.sum()) * 100.0,
        }

    half = len(vals) // 2
    halves = {}
    for name, arr in (("first", vals[:half]), ("second", vals[half:])):
        m, _se, tt = _tstat(arr)
        halves[name] = {
            "periods": int(len(arr)),
            "mean_pp": (m * 100.0) if m is not None else None,
            "t": tt,
        }

    m, _se, tt = _tstat(vals)
    total = float(vals.sum()) if len(vals) else 0.0
    qualifying = [y for y in per_year if per_year[y]["periods"] >= MIN_YEAR_PERIODS]
    positive = [y for y in qualifying if (per_year[y]["mean_pp"] or 0.0) > 0.0]
    top_share = None
    top_year = None
    if total > 0 and per_year:
        top_year = max(per_year, key=lambda y: per_year[y]["sum_pp"])
        top_share = per_year[top_year]["sum_pp"] / (total * 100.0)
    return {
        "periods": int(len(vals)),
        "pooled": {"mean_pp": (m * 100.0) if m is not None else None, "t": tt},
        "years": per_year,
        "halves": halves,
        "qualifying_years": sorted(qualifying),
        "positive_years": sorted(positive),
        "top_year": top_year,
        "top_year_share": top_share,
        "sum_pp": total * 100.0,
    }


def summarise(series) -> dict:
    return {"focus": FOCUS, "stride": STRIDE, "min_year_periods": MIN_YEAR_PERIODS,
            "terciles": {k: era_stats(series, k) for k in TERCILES}}


def verdict(s: dict) -> tuple[str, dict]:
    f = s["terciles"][FOCUS]
    pooled_mean = f["pooled"]["mean_pp"]
    pooled_t = f["pooled"]["t"]
    qual = f["qualifying_years"]
    pos = f["positive_years"]
    detail = {
        "focus": FOCUS,
        "pooled_mean_pp": pooled_mean,
        "pooled_t": pooled_t,
        "positive_years": pos,
        "qualifying_years": qual,
        "top_year": f["top_year"],
        "top_year_share": f["top_year_share"],
    }
    if pooled_mean is None or pooled_mean <= 0.0:
        return "EDGE_ELSEWHERE", detail
    if not qual:
        return "EDGE_IS_ONE_ERA", detail
    if len(qual) >= 3 and len(pos) == len(qual):
        return "EDGE_EVERY_YEAR", detail
    if len(pos) / len(qual) >= 2.0 / 3.0:
        return "EDGE_MOST_YEARS", detail
    return "EDGE_IS_ONE_ERA", detail


def reference_cutoff():
    """Cutoff of the upstream face this one extends (a JSON read, ~0s).

    Same rule as r2521: borrow freshness evidence from a card whose leg already
    paid the panel read, instead of rebuilding the panel inside check().  A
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
    f = s.get("terciles", {}).get(FOCUS, {})
    pooled = f.get("pooled", {})
    print("CHECK_OK verdict=%s focus=%s pooled=%spp t=%s years=%s/%s top=%s@%s" % (
        face.get("verdict"), FOCUS,
        "%.4f" % pooled["mean_pp"] if pooled.get("mean_pp") is not None else "n/a",
        "%.2f" % pooled["t"] if pooled.get("t") is not None else "n/a",
        len(f.get("positive_years") or []), len(f.get("qualifying_years") or []),
        f.get("top_year"),
        "%.2f" % f["top_year_share"] if f.get("top_year_share") is not None else "n/a"))
    return 0


def selftest() -> int:
    ok = 0
    total = 0

    def chk(cond, name):
        nonlocal ok, total
        total += 1
        print(("PASS " if cond else "FAIL ") + name)
        ok += int(bool(cond))

    def mk(vals_by_year):
        rows = []
        for y, vals in vals_by_year.items():
            for i, v in enumerate(vals):
                rows.append({"date": "%s-06-%02d" % (y, (i % 28) + 1), "small": v,
                             "mid": 0.0, "large": 0.0})
        return rows

    # L1 -- rows are bucketed by the calendar year of their own date
    st = era_stats(mk({"2021": [0.01] * 8, "2022": [0.01] * 8}), "small")
    chk(sorted(st["years"]) == ["2021", "2022"] and
        st["years"]["2021"]["periods"] == 8, "L1 years are the dates' own years")

    # L2 -- an edge present in every year is not one era
    every = mk({str(y): [0.003] * 8 for y in range(2020, 2025)})
    s_every = summarise(every)
    chk(verdict(s_every)[0] == "EDGE_EVERY_YEAR", "L2 a positive edge in every year reads EDGE_EVERY_YEAR")

    # L3 -- an edge carried by one year out of five is one era
    one = mk({"2020": [0.0] * 8, "2021": [0.03] * 8, "2022": [0.0] * 8,
              "2023": [0.0] * 8, "2024": [0.0] * 8})
    s_one = summarise(one)
    d_one = verdict(s_one)[1]
    chk(verdict(s_one)[0] == "EDGE_IS_ONE_ERA", "L3 an edge in one year of five reads EDGE_IS_ONE_ERA")
    chk(abs(d_one["top_year_share"] - 1.0) < 1e-9, "L3b the top year owns the whole positive sum")

    # L4 -- nothing to date-stamp
    neg = mk({str(y): [-0.002] * 8 for y in range(2020, 2024)})
    chk(verdict(summarise(neg))[0] == "EDGE_ELSEWHERE", "L4 a negative pooled mean reads EDGE_ELSEWHERE")

    # L5 -- a thin year is reported but never used to claim "every year"
    thin = mk({"2020": [0.004] * 8, "2021": [0.004] * 8, "2022": [0.004] * 8,
               "2023": [-0.010] * 2})
    st_thin = era_stats(thin, "small")
    chk("2023" in st_thin["years"] and "2023" not in st_thin["qualifying_years"],
        "L5 a two-period year is reported but does not qualify")
    chk(verdict(summarise(thin))[0] == "EDGE_EVERY_YEAR",
        "L5b a thin losing year does not by itself demote the verdict")

    # L6 -- a constant difference has no t (r2475 zero-variance guard)
    m6, _se6, t6 = _tstat(np.zeros(30))
    chk(t6 is None, "L6 a constant difference has no t-statistic")

    # L7 -- halves partition the period list without overlap
    rows = mk({str(y): [0.001 * i for i in range(6)] for y in range(2020, 2024)})
    st7 = era_stats(rows, "small")
    chk(st7["halves"]["first"]["periods"] + st7["halves"]["second"]["periods"] == st7["periods"],
        "L7 the two halves cover every period exactly once")

    # L8 -- flipping the sign of every reading flips the verdict's premise
    flipped = [{"date": r["date"], "small": -r["small"], "mid": 0.0, "large": 0.0} for r in every]
    chk(verdict(summarise(flipped))[0] == "EDGE_ELSEWHERE",
        "L8 sign-flipping the whole series moves the verdict to EDGE_ELSEWHERE")

    # L9 -- row shape: only the three terciles, and the focus key is present
    chk(set(rows[0]) == {"date", *TERCILES}, "L9 rows carry the date and the three terciles")

    # L10 -- a missing reference is unjudged, not green and not red
    global OUT, REF
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="era_")
    tmp = os.path.join(tmpdir, "face.json")
    face = {"panel": {"last": "2026-12-04"}, "summary": {"terciles": {FOCUS: {
        "pooled": {"mean_pp": 0.3, "t": 5.0}, "positive_years": ["2021"],
        "qualifying_years": ["2021"], "top_year": "2021", "top_year_share": 1.0}}},
        "verdict": "EDGE_IS_ONE_ERA"}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh)
    old_out, old_ref = OUT, REF
    try:
        OUT = tmp
        REF = os.path.join(tmpdir, "missing.json")
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_unjudged = cmd_check()
        chk(rc_unjudged == 0 and "unjudged" in buf.getvalue(),
            "L10 a missing reference is unjudged (rc0 with the word on the face)")

        # L11 -- a face older than its reference says STALE (r1850/r2475)
        newer_ref = os.path.join(tmpdir, "ref.json")
        with open(newer_ref, "w", encoding="utf-8") as fh:
            json.dump({"evidence_cutoff": "2026-12-05"}, fh)
        REF = newer_ref
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_stale = cmd_check()
        chk(rc_stale == 3 and "STALE" in buf.getvalue(),
            "L11 a face behind its reference prints STALE and returns 3")
    finally:
        OUT, REF = old_out, old_ref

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
    series = build_series(dates, symbols, close, amount, shares)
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
        "kind": "astock_resid_veto_size_era",
        "spec": {"hold": HOLD, "stride": STRIDE, "focus": FOCUS,
                 "min_year_periods": MIN_YEAR_PERIODS,
                 "statistic": "gross B-A per non-overlapping rebalance"},
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1],
                  "frontier": frontier, "frontier_sampled": sampled,
                  "frontier_share": share},
        "rebalances": len(series),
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

    print("verdict=%s  focus=%s  (gross B-A per rebalance, non-overlapping)" % (v, FOCUS))
    print("  %-6s %-7s %-9s %-6s %s" % ("tercile", "periods", "mean_pp", "t", "positive/qualifying years"))
    for k in TERCILES:
        e = summary["terciles"][k]
        print("  %-6s %-7d %-9s %-6s %d/%d" % (
            k, e["periods"],
            "%.4f" % e["pooled"]["mean_pp"] if e["pooled"]["mean_pp"] is not None else "n/a",
            "%.2f" % e["pooled"]["t"] if e["pooled"]["t"] is not None else "n/a",
            len(e["positive_years"]), len(e["qualifying_years"])))
    f = summary["terciles"][FOCUS]
    for y in sorted(f["years"]):
        r = f["years"][y]
        print("    %s n=%-3d mean=%+.4fpp t=%s" % (
            y, r["periods"],
            r["mean_pp"] if r["mean_pp"] is not None else float("nan"),
            "%.2f" % r["t"] if r["t"] is not None else "n/a"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
