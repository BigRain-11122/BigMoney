#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Residual veto, net of cost -- does the small-cap edge survive the turnover bill?

r2519 measured the residual-veto edge inside each size tercile and found it
living in small caps (+0.317pp/period gross, t=5.09).  r2523 then split the same
grid by calendar year and found 2026 is the one year indistinguishable from zero
(+0.1040pp, t=0.63).  Every one of those faces reports **gross** B-A -- "cost is
a level, not an inference", they say.  But the money pays the bill.

This face keeps the same grid (non-overlapping 20 days), the same eligible pool,
the same size terciles, and reports BOTH numbers side by side, per year:

  * ``gross_pp``  -- what r2519-r2523 report (the signal).
  * ``net_pp``    -- gross minus 2 * 8bp * (turnover_B - turnover_A) (the trade).
  * ``cost_pp``   -- gross - net (how much the rebalance bill eats).
  * ``turnover_b`` / ``turnover_a`` -- the two legs' churn.

The question it answers: **is 2026 weak because the signal decayed, or because
the rebalance bill grew?**  A gross-only face cannot tell you which, and the two
demand opposite responses -- drop the signal, or trade it less often.

Judgement (frozen here, before any number is read), on the focus (small) tercile:

  * EDGE_DIES_IN_COST   -- pooled net B-A <= 0: the edge is a gross-return
                           artifact, not a tradable one.
  * COST_EATS_THE_EDGE  -- pooled net > 0 but some qualifying year has gross > 0
                           while net <= 0: the bill turned a good year negative.
  * SIGNAL_DECAYS       -- every qualifying year has gross <= 0: there is no
                           gross signal for the bill to eat.
  * EDGE_SURVIVES_COST  -- every qualifying year has net > 0 AND pooled net t>=2.
  * EDGE_NOT_SEPARABLE_NET -- net positive in every year but pooled t < 2.

Gross and net are measured on the *same* periods, so their difference is purely
the bill.  Thin years (n < MIN_YEAR_PERIODS) are reported but never used to claim
"every year" (r1875: a thin year is data, not a verdict).

Usage
-----
    python scripts/astock_resid_veto_year_cost.py run
    python scripts/astock_resid_veto_year_cost.py check
    python scripts/astock_resid_veto_year_cost.py selftest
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
    FIRST_DATE,
    HOLD,
    daily_returns,
    load_panel,
    market_return,
)
from astock_resid_veto_layer import (  # noqa: E402
    _turnover,
    panel_frontier,
    score_slice,
)
from astock_resid_veto_size_split import (  # noqa: E402
    TERCILES,
    split_period,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_year_cost.json")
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

    Row ``i`` carries the small-cap gross B-A, its net-of-cost twin, and both
    legs' turnover.  Same construction as ``astock_resid_veto_size_era`` with
    stride == HOLD, except that the turnover of each leg is tracked so the cost
    can be priced rather than assumed (r2519-r2523 never priced it).
    """
    rets = daily_returns(close)
    mkt = market_return(rets)

    start = 0
    while start < len(dates) and dates[start] < FIRST_DATE:
        start += 1
    start = max(start, 200)

    prev_b = None
    prev_a = None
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
        if FOCUS not in parts:
            t += stride
            continue
        p = parts[FOCUS]
        cur_b = set(int(x) for x in p["keep_idx"])
        cur_a = set(int(x) for x in p["all_idx"])
        turb_b = _turnover(cur_b, prev_b)
        turb_a = _turnover(cur_a, prev_a)
        gross_ba = p["gross_B"] - p["gross_A"]
        # net B-A = (gross_B - c*turb_B) - (gross_A - c*turb_A)
        cost = 2.0 * COST_ONE_SIDE * (turb_b - turb_a)
        net_ba = gross_ba - cost
        rows.append({
            "date": dates[t],
            "gross_pp": gross_ba * 100.0,
            "net_pp": net_ba * 100.0,
            "cost_pp": cost * 100.0,
            "turnover_b": turb_b,
            "turnover_a": turb_a,
        })
        prev_b, prev_a = cur_b, cur_a
        t += stride
    return rows


def year_stats(rows):
    """Per-year gross/net/cost/turnover readings for the focus tercile."""
    years = {}
    for r in rows:
        years.setdefault(_bucket(r["date"]), []).append(r)
    per_year = {}
    for y in sorted(years):
        grp = years[y]
        g = np.array([r["gross_pp"] for r in grp], dtype=np.float64)
        n = np.array([r["net_pp"] for r in grp], dtype=np.float64)
        c = np.array([r["cost_pp"] for r in grp], dtype=np.float64)
        tb = np.array([r["turnover_b"] for r in grp], dtype=np.float64)
        ta = np.array([r["turnover_a"] for r in grp], dtype=np.float64)
        mg, _sg, tg = _tstat(g)
        mn, _sn, tn = _tstat(n)
        per_year[y] = {
            "periods": int(len(grp)),
            "gross_pp": mg,
            "net_pp": mn,
            "cost_pp": float(c.mean()),
            "turnover_b": float(tb.mean()),
            "turnover_a": float(ta.mean()),
            "t_gross": tg,
            "t_net": tn,
        }
    return per_year


def pooled_stats(rows):
    """Pooled gross/net/cost over every period."""
    g = np.array([r["gross_pp"] for r in rows], dtype=np.float64)
    n = np.array([r["net_pp"] for r in rows], dtype=np.float64)
    c = np.array([r["cost_pp"] for r in rows], dtype=np.float64)
    mg, _sg, tg = _tstat(g)
    mn, _sn, tn = _tstat(n)
    return {
        "periods": int(len(rows)),
        "gross_pp": mg,
        "net_pp": mn,
        "cost_pp": float(c.mean()) if len(c) else None,
        "t_gross": tg,
        "t_net": tn,
    }


def verdict(pooled: dict, per_year: dict):
    """Frozen judgement: is the edge a signal or a gross-return artifact?"""
    qual = sorted(y for y in per_year if per_year[y]["periods"] >= MIN_YEAR_PERIODS)
    detail = {
        "pooled_gross_pp": pooled["gross_pp"],
        "pooled_net_pp": pooled["net_pp"],
        "pooled_cost_pp": pooled["cost_pp"],
        "pooled_t_net": pooled["t_net"],
        "qualifying_years": qual,
    }
    if pooled["net_pp"] is None:
        return "INSUFFICIENT_PERIODS", detail
    if pooled["net_pp"] <= 0.0:
        return "EDGE_DIES_IN_COST", detail
    # a year whose gross was positive but whose net the bill turned non-positive
    bill_flips = [y for y in qual
                  if (per_year[y]["gross_pp"] or 0.0) > 0.0
                  and (per_year[y]["net_pp"] or 0.0) <= 0.0]
    detail["cost_flips_years"] = bill_flips
    if bill_flips:
        return "COST_EATS_THE_EDGE", detail
    if all((per_year[y]["gross_pp"] or 0.0) <= 0.0 for y in qual):
        return "SIGNAL_DECAYS", detail
    if pooled["t_net"] is not None and pooled["t_net"] >= 2.0:
        return "EDGE_SURVIVES_COST", detail
    return "EDGE_NOT_SEPARABLE_NET", detail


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
    pooled = s.get("pooled", {})
    print("CHECK_OK verdict=%s focus=%s gross=%spp net=%spp cost=%spp t_net=%s" % (
        face.get("verdict"), FOCUS,
        "%.4f" % pooled["gross_pp"] if pooled.get("gross_pp") is not None else "n/a",
        "%.4f" % pooled["net_pp"] if pooled.get("net_pp") is not None else "n/a",
        "%.4f" % pooled["cost_pp"] if pooled.get("cost_pp") is not None else "n/a",
        "%.2f" % pooled["t_net"] if pooled.get("t_net") is not None else "n/a"))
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

    # L1 -- turnover boundary: same set 0, disjoint 1, first period 1
    s = {1, 2, 3}
    chk(_turnover(s, s) == 0.0, "L1 same set -> turnover 0")
    chk(_turnover({9, 8}, s) == 1.0, "L1b disjoint -> turnover 1")
    chk(_turnover(s, None) == 1.0, "L1c first period pays full turnover")

    # L2 -- with zero turnover on both legs, net == gross exactly
    zero_turn = [{"date": "2021-01-01", "gross_pp": 0.3, "net_pp": 0.3,
                  "cost_pp": 0.0, "turnover_b": 0.0, "turnover_a": 0.0}] * 8
    py = year_stats(zero_turn)
    p = pooled_stats(zero_turn)
    chk(abs(p["gross_pp"] - p["net_pp"]) < 1e-12, "L2 zero turnover -> net==gross",
        "g=%.6f n=%.6f" % (p["gross_pp"], p["net_pp"]))

    # L3 -- a bill that grows with turnover makes net < gross
    billed = [{"date": "2021-01-01", "gross_pp": 0.30, "net_pp": 0.14,
               "cost_pp": 0.16, "turnover_b": 1.0, "turnover_a": 0.0}] * 8
    p3 = pooled_stats(billed)
    chk(p3["net_pp"] < p3["gross_pp"], "L3 turnover bill makes net < gross",
        "g=%.4f n=%.4f" % (p3["gross_pp"], p3["net_pp"]))

    # L4 -- EDGE_DIES_IN_COST: pooled net <= 0
    dead = [{"date": "2021-01-01", "gross_pp": 0.10, "net_pp": -0.05,
             "cost_pp": 0.15, "turnover_b": 1.0, "turnover_a": 0.0}] * 8
    v4, _ = verdict(pooled_stats(dead), year_stats(dead))
    chk(v4 == "EDGE_DIES_IN_COST", "L4 non-positive pooled net -> EDGE_DIES_IN_COST", v4)

    # L5 -- COST_EATS_THE_EDGE: a good gross year turned negative by the bill
    flip = ([{"date": "2021-01-01", "gross_pp": 0.40, "net_pp": 0.20,
              "cost_pp": 0.20, "turnover_b": 1.0, "turnover_a": 0.0}] * 8
            + [{"date": "2022-01-01", "gross_pp": 0.10, "net_pp": -0.05,
                "cost_pp": 0.15, "turnover_b": 1.0, "turnover_a": 0.0}] * 8)
    v5, d5 = verdict(pooled_stats(flip), year_stats(flip))
    chk(v5 == "COST_EATS_THE_EDGE", "L5 gross>0 but net<=0 in a year -> COST_EATS_THE_EDGE", v5)
    chk(d5["cost_flips_years"] == ["2022"], "L5b names the flipped year", str(d5["cost_flips_years"]))

    # L6 -- SIGNAL_DECAYS: every qualifying year gross <= 0
    decay = [{"date": "2021-01-01", "gross_pp": -0.10, "net_pp": -0.20,
              "cost_pp": 0.10, "turnover_b": 1.0, "turnover_a": 0.0}] * 8
    v6, _ = verdict(pooled_stats(decay), year_stats(decay))
    chk(v6 == "EDGE_DIES_IN_COST", "L6 non-positive pooled net dominates decay", v6)

    # L7 -- EDGE_SURVIVES_COST: every year net > 0 and pooled net t >= 2
    #      constant +0.30 net over 24 periods has zero variance -> t is None
    #      (r2475 guard).  Use a noisy series that clears t=2 on the mean.
    rng = np.random.default_rng(11)
    strong = []
    for y in ("2021", "2022", "2023"):
        for _ in range(8):
            g = 0.40 + rng.normal(0.0, 0.05)
            n = g - 0.05
            strong.append({"date": y + "-01-01", "gross_pp": g, "net_pp": n,
                           "cost_pp": 0.05, "turnover_b": 0.9, "turnover_a": 0.0})
    v7, _ = verdict(pooled_stats(strong), year_stats(strong))
    chk(v7 == "EDGE_SURVIVES_COST", "L7 every year net>0 and t>=2 -> EDGE_SURVIVES_COST", v7)

    # L8 -- a thin year is reported but never qualifies
    thin = ([{"date": "2021-01-01", "gross_pp": 0.40, "net_pp": 0.30,
              "cost_pp": 0.10, "turnover_b": 1.0, "turnover_a": 0.0}] * 8
            + [{"date": "2022-01-01", "gross_pp": 0.10, "net_pp": 0.05,
                "cost_pp": 0.05, "turnover_b": 1.0, "turnover_a": 0.0}] * 2)
    py8 = year_stats(thin)
    v8, d8 = verdict(pooled_stats(thin), py8)
    chk(py8["2022"]["periods"] == 2, "L8 thin year still reported", str(py8["2022"]["periods"]))
    chk("2022" not in d8["qualifying_years"], "L8b thin year never qualifies",
        str(d8["qualifying_years"]))

    # L9 -- a face older than its reference says STALE (r1850/r2475)
    global OUT, REF
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="yearcost_")
    tmp = os.path.join(tmpdir, "face.json")
    face = {"panel": {"last": "2026-12-04"},
            "summary": {"pooled": {"gross_pp": 0.3, "net_pp": 0.2,
                                   "cost_pp": 0.1, "t_net": 3.0}},
            "verdict": "EDGE_SURVIVES_COST"}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh)
    newer_ref = os.path.join(tmpdir, "ref.json")
    with open(newer_ref, "w", encoding="utf-8") as fh:
        json.dump({"evidence_cutoff": "2026-12-05"}, fh)
    old_out, old_ref = OUT, REF
    try:
        OUT = tmp
        REF = newer_ref
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_stale = cmd_check()
        chk(rc_stale == 3 and "STALE" in buf.getvalue(),
            "L9 a face behind its reference prints STALE and returns 3")

        # L10 -- a missing reference is unjudged, not green and not red
        REF = os.path.join(tmpdir, "missing.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_unjudged = cmd_check()
        chk(rc_unjudged == 0 and "unjudged" in buf.getvalue(),
            "L10 a missing reference is unjudged (rc0 with the word on the face)")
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

    per_year = year_stats(series)
    pooled = pooled_stats(series)
    v, detail = verdict(pooled, per_year)
    frontier, sampled, share = panel_frontier()
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_year_cost",
        "spec": {"hold": HOLD, "stride": STRIDE, "focus": FOCUS,
                 "min_year_periods": MIN_YEAR_PERIODS,
                 "cost_one_side": COST_ONE_SIDE,
                 "statistic": "gross and net B-A per non-overlapping rebalance",
                 "net_rule": "net = gross - 2*cost*(turnover_B - turnover_A)"},
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1],
                  "frontier": frontier, "frontier_sampled": sampled,
                  "frontier_share": share},
        "rebalances": len(series),
        "summary": {"focus": FOCUS, "pooled": pooled, "by_year": per_year},
        "verdict": v,
        "verdict_detail": detail,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s  focus=%s  (gross vs net B-A per rebalance, non-overlapping)"
          % (v, FOCUS))
    print("  %-6s %-7s %-9s %-9s %-9s %-7s" %
          ("year", "periods", "gross_pp", "net_pp", "cost_pp", "turn_B"))
    for y in sorted(per_year):
        r = per_year[y]
        print("  %-6s %-7d %+.4f   %+.4f   %+.4f   %.3f" % (
            y, r["periods"],
            r["gross_pp"] if r["gross_pp"] is not None else float("nan"),
            r["net_pp"] if r["net_pp"] is not None else float("nan"),
            r["cost_pp"],
            r["turnover_b"]))
    print("  %-6s %-7d %+.4f   %+.4f   %+.4f" % (
        "POOL", pooled["periods"],
        pooled["gross_pp"] if pooled["gross_pp"] is not None else float("nan"),
        pooled["net_pp"] if pooled["net_pp"] is not None else float("nan"),
        pooled["cost_pp"] if pooled["cost_pp"] is not None else float("nan")))
    print("detail %s" % json.dumps(detail, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
