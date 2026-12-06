#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Residual veto as a *book*, not a differential -- what does the owner actually hold?

Every face in this family (r2519 size_split, r2523 size_era, r2524 year_cost,
r2526 ic_year, r2527 roll) reports the **paired B-A** reading: "drop the top
residual quintile and you earn +0.32pp more per 20-day rebalance".  That is a
diagnostic difference, not an account.  Nobody has printed what the account
looks like: equity curve, drawdown, Sharpe, worst year.

``astock_resid_veto_size_split`` already prints CAGR per tercile (small A
13.73% / B 18.29% net).  It does not print the path that got there -- and a
small-cap book that earns 18% with a 55% drawdown is not the same product as one
that earns 18% with 25%.  Drawdown is the number that decides whether the owner
can hold it, which is exactly the question the CEO law asks ("我要的是结果").

Three arms, same non-overlapping 20-day grid, same eligible pool, equal weight
inside each arm, cost = 2 * 8bp * turnover:

  * ``pool``     -- every eligible name (the whole tradable universe)
  * ``small_a``  -- small size tercile, all names (the "before" book)
  * ``small_b``  -- small size tercile, residual top quintile vetoed (the "after")

Per arm: CAGR, annualised vol, Sharpe (rf=0), max drawdown, worst/best period,
share of positive periods, per-year returns, per-year drawdown.

Frozen judgement (small_b vs small_a, on the book the owner would hold):

  * VETO_IMPROVES_RISK_ADJUSTED -- CAGR_b > CAGR_a AND Sharpe_b >= Sharpe_a +
                                    SHARPE_EDGE AND maxDD_b shallower by >= DD_EDGE
  * VETO_ADDS_RETURN_ONLY       -- CAGR_b > CAGR_a but the risk profile does not
                                    improve by both margins (the extra return was
                                    paid for in drawdown or volatility)
  * VETO_DOES_NOT_PAY           -- CAGR_b <= CAGR_a: the bill and the risk are
                                    not buying anything

The risk margins are frozen here, before any number is read.  Thin arms (fewer
than MIN_PERIODS) are INSUFFICIENT_PERIODS, not a verdict.

Known bias, disclosed on the face itself: the panel is the *currently listed*
A-share universe, so delisted names are absent (survivorship).  A small-cap
short-avoidance rule is exactly the place where that bias flatters the result;
the verdict is therefore conditional on it and says so.

Usage
-----
    python scripts/astock_resid_veto_book_risk.py run
    python scripts/astock_resid_veto_book_risk.py check
    python scripts/astock_resid_veto_book_risk.py selftest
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

OUT = os.path.join(ROOT, "results", "astock_resid_veto_book_risk.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_size_split.json")
MIN_PERIODS = 12
STRIDE = HOLD              # non-overlapping: every period owns its 20 days
FOCUS = "small"
SHARPE_EDGE = 0.10         # frozen: how much better a Sharpe has to be to count
DD_EDGE = 0.01             # frozen: 1pp shallower max-drawdown
TRADING_DAYS = 243.0
PER_YEAR = TRADING_DAYS / float(HOLD)


def _tstat(d: np.ndarray):
    n = len(d)
    if n < 3:
        return None, None, None
    m = float(d.mean())
    se = float(d.std(ddof=1) / math.sqrt(n))
    zero_var = se <= 1e-12 * max(1.0, abs(m))
    return m, se, (m / se) if (se > 0 and not zero_var) else None


def _max_drawdown(rets) -> float:
    """Deepest peak-to-trough of the compounded equity curve (negative number)."""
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


def _arm_stats(rets, dates):
    """Path statistics for one arm: the numbers an owner would ask for."""
    r = np.asarray(rets, dtype=np.float64)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 3:
        return {"periods": n, "cagr": None, "sharpe": None, "max_dd": None}
    total = float(np.prod(1.0 + r))
    years = n / PER_YEAR
    cagr = total ** (1.0 / years) - 1.0 if total > 0 else -1.0
    mean = float(r.mean())
    sd = float(r.std(ddof=1))
    zero_var = sd <= 1e-12 * max(1.0, abs(mean))
    sharpe = (mean / sd * math.sqrt(PER_YEAR)) if (sd > 0 and not zero_var) else None
    vol_ann = sd * math.sqrt(PER_YEAR)
    # per-year: compound the periods that fall inside each calendar year
    by_year = {}
    for d, x in zip(dates, r):
        by_year.setdefault(str(d)[:4], []).append(float(x))
    year_ret = {}
    year_dd = {}
    for y, xs in by_year.items():
        year_ret[y] = float(np.prod(1.0 + np.asarray(xs)) - 1.0)
        year_dd[y] = _max_drawdown(xs)
    return {
        "periods": int(n),
        "cagr": cagr,
        "vol_ann": vol_ann,
        "sharpe": sharpe,
        "max_dd": _max_drawdown(r),
        "worst_period": float(r.min()),
        "best_period": float(r.max()),
        "positive_share": float((r > 0).mean()),
        "total_return": total - 1.0,
        "years": years,
        "by_year": year_ret,
        "by_year_dd": year_dd,
    }


def build_arms(dates, symbols, close, amount, shares, stride: int = STRIDE):
    """One pass; one row per non-overlapping rebalance with all three arms' nets."""
    rets = daily_returns(close)
    mkt = market_return(rets)

    start = 0
    while start < len(dates) and dates[start] < FIRST_DATE:
        start += 1
    start = max(start, 200)

    prev = {"pool": None, ("small", "A"): None, ("small", "B"): None}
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

        pool_set = set(int(x) for x in idx)
        turb_pool = _turnover(pool_set, prev["pool"])
        # the pool arm holds every eligible name, so its gross is the pool mean;
        # ``fwd`` is the per-slice forward-return vector (aligned to ``idx``),
        # not a full-universe array -- split_period indexes it the same way
        gross_pool = float(np.mean(fwd))

        cur_a = set(int(x) for x in p["all_idx"])
        cur_b = set(int(x) for x in p["keep_idx"])
        turb_a = _turnover(cur_a, prev[("small", "A")])
        turb_b = _turnover(cur_b, prev[("small", "B")])

        rows.append({
            "date": dates[t],
            "n_pool": len(idx),
            "n_a": int(len(p["all_idx"])),
            "n_b": int(len(p["keep_idx"])),
            "pool": gross_pool - 2.0 * COST_ONE_SIDE * turb_pool,
            "small_a": p["gross_A"] - 2.0 * COST_ONE_SIDE * turb_a,
            "small_b": p["gross_B"] - 2.0 * COST_ONE_SIDE * turb_b,
            "turn_pool": turb_pool,
            "turn_a": turb_a,
            "turn_b": turb_b,
        })
        prev["pool"] = pool_set
        prev[("small", "A")] = cur_a
        prev[("small", "B")] = cur_b
        t += stride
    return rows


def arms_from_rows(rows):
    """{arm: (rets, dates)} -- the shape _arm_stats eats."""
    dates = [r["date"] for r in rows]
    return {arm: ([r[arm] for r in rows], dates)
            for arm in ("pool", "small_a", "small_b")}


def verdict(a: dict, b: dict):
    """Frozen judgement: does the veto improve the book the owner holds?"""
    detail = {
        "cagr_a": a.get("cagr"), "cagr_b": b.get("cagr"),
        "sharpe_a": a.get("sharpe"), "sharpe_b": b.get("sharpe"),
        "max_dd_a": a.get("max_dd"), "max_dd_b": b.get("max_dd"),
        "sharpe_edge": SHARPE_EDGE, "dd_edge": DD_EDGE,
    }
    if (a.get("cagr") is None or b.get("cagr") is None
            or a.get("sharpe") is None or b.get("sharpe") is None):
        return "INSUFFICIENT_PERIODS", detail
    detail["cagr_gain"] = b["cagr"] - a["cagr"]
    detail["sharpe_gain"] = b["sharpe"] - a["sharpe"]
    detail["dd_gain"] = b["max_dd"] - a["max_dd"]      # positive = shallower
    if b["cagr"] <= a["cagr"]:
        return "VETO_DOES_NOT_PAY", detail
    # say which margin the book actually cleared -- a verdict that only prints a
    # label makes the reader re-derive why (r2226: no unnamed failing clause)
    passed = {"sharpe": bool(detail["sharpe_gain"] >= SHARPE_EDGE),
              "drawdown": bool(detail["dd_gain"] >= DD_EDGE)}
    detail["margins_passed"] = passed
    detail["margins_failed"] = [k for k, v in passed.items() if not v]
    if all(passed.values()):
        return "VETO_IMPROVES_RISK_ADJUSTED", detail
    return "VETO_ADDS_RETURN_ONLY", detail


def reference_cutoff():
    """Borrow freshness from the upstream same-grid face (a JSON read, ~0s)."""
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
    s = face.get("arms", {})
    a = s.get("small_a", {})
    b = s.get("small_b", {})
    def g(d, k, fmt):
        v = d.get(k)
        return fmt % v if v is not None else "n/a"
    print("CHECK_OK verdict=%s cagr_a=%s cagr_b=%s sharpe_a=%s sharpe_b=%s dd_a=%s dd_b=%s" % (
        face.get("verdict"),
        g(a, "cagr", "%.4f"), g(b, "cagr", "%.4f"),
        g(a, "sharpe", "%.3f"), g(b, "sharpe", "%.3f"),
        g(a, "max_dd", "%.4f"), g(b, "max_dd", "%.4f")))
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

    # L1 -- drawdown of a monotone climb is zero
    chk(abs(_max_drawdown([0.01] * 8)) < 1e-12, "L1 monotone climb -> dd 0")

    # L2 -- drawdown reads the deepest peak-to-trough, not the last point
    chk(abs(_max_drawdown([0.10, -0.20, 0.01]) - (-0.20)) < 1e-12,
        "L2 dd = deepest trough", str(_max_drawdown([0.10, -0.20, 0.01])))

    # L3 -- recovery after the trough does not erase the drawdown
    dd = _max_drawdown([-0.30, 0.60])
    chk(dd < -0.29, "L3 later recovery keeps the historical dd", "%.4f" % dd)

    # L4 -- a constant series has no Sharpe (r2475 zero-variance guard)
    st = _arm_stats([0.01] * 24, ["2021-01-01"] * 24)
    chk(st["sharpe"] is None, "L4 constant series -> sharpe None", str(st["sharpe"]))
    chk(abs(st["max_dd"]) < 1e-12, "L4b constant series -> dd 0")

    # L5 -- CAGR compounds the periods at PER_YEAR per year
    rng = np.random.default_rng(7)
    xs = list(0.01 + rng.normal(0.0, 0.001, 24))
    st5 = _arm_stats(xs, ["2021-01-01"] * 24)
    manual = float(np.prod(1.0 + np.asarray(xs))) ** (PER_YEAR / 24.0) - 1.0
    chk(abs(st5["cagr"] - manual) < 1e-12, "L5 cagr uses periods-per-year",
        "%.8f vs %.8f" % (st5["cagr"], manual))

    # L6 -- per-year returns bucket by the rebalance date
    st6 = _arm_stats([0.01] * 12 + [0.02] * 12,
                     ["2021-06-01"] * 12 + ["2022-06-01"] * 12)
    chk(abs(st6["by_year"]["2021"] - (1.01 ** 12 - 1)) < 1e-9,
        "L6 per-year compounds only that year", str(st6["by_year"]["2021"]))
    chk(abs(st6["by_year"]["2022"] - (1.02 ** 12 - 1)) < 1e-9,
        "L6b second year separate", str(st6["by_year"]["2022"]))

    # L7 -- too few periods is a state, not a number
    st7 = _arm_stats([0.01, 0.02], ["2021-01-01"] * 2)
    chk(st7["cagr"] is None and st7["periods"] == 2,
        "L7 two periods -> no cagr", str(st7))

    # L8 -- VETO_DOES_NOT_PAY when after <= before
    a8 = {"cagr": 0.13, "sharpe": 0.80, "max_dd": -0.40}
    b8 = {"cagr": 0.12, "sharpe": 1.10, "max_dd": -0.20}
    v8, _ = verdict(a8, b8)
    chk(v8 == "VETO_DOES_NOT_PAY", "L8 lower cagr -> does not pay", v8)

    # L9 -- return up, risk flat -> ADDS_RETURN_ONLY
    b9 = {"cagr": 0.18, "sharpe": 0.85, "max_dd": -0.39}
    v9, d9 = verdict(a8, b9)
    chk(v9 == "VETO_ADDS_RETURN_ONLY", "L9 return only -> ADDS_RETURN_ONLY", v9)
    chk(abs(d9["sharpe_gain"] - 0.05) < 1e-12, "L9b sharpe_gain exposed",
        str(d9["sharpe_gain"]))

    # L10 -- return AND risk both improve -> IMPROVES_RISK_ADJUSTED
    b10 = {"cagr": 0.18, "sharpe": 0.95, "max_dd": -0.30}
    v10, d10 = verdict(a8, b10)
    chk(v10 == "VETO_IMPROVES_RISK_ADJUSTED", "L10 both margins -> improves", v10)
    chk(d10["dd_gain"] > 0, "L10b dd_gain positive means shallower", str(d10["dd_gain"]))

    # L11 -- a shallower dd alone is not enough if the Sharpe did not move
    b11 = {"cagr": 0.18, "sharpe": 0.85, "max_dd": -0.20}
    v11, d11 = verdict(a8, b11)
    chk(v11 == "VETO_ADDS_RETURN_ONLY", "L11 dd alone does not buy the verdict", v11)
    chk(d11["margins_failed"] == ["sharpe"], "L11b names the failed margin",
        str(d11["margins_failed"]))

    # L12 -- a face older than its reference says STALE (r1850/r2475)
    global OUT, REF
    import contextlib
    import io
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="bookrisk_")
    tmp = os.path.join(tmpdir, "face.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"panel": {"last": "2026-12-04"},
                   "arms": {"small_a": {"cagr": 0.13, "sharpe": 0.8, "max_dd": -0.4},
                            "small_b": {"cagr": 0.18, "sharpe": 0.95, "max_dd": -0.3}},
                   "verdict": "VETO_IMPROVES_RISK_ADJUSTED"}, fh)
    newer = os.path.join(tmpdir, "ref.json")
    with open(newer, "w", encoding="utf-8") as fh:
        json.dump({"evidence_cutoff": "2026-12-05"}, fh)
    old_out, old_ref = OUT, REF
    try:
        OUT = tmp
        REF = newer
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_stale = cmd_check()
        chk(rc_stale == 3 and "STALE" in buf.getvalue(),
            "L12 behind reference -> STALE rc3")

        # L13 -- missing reference is unjudged, neither green nor red
        REF = os.path.join(tmpdir, "missing.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_unjudged = cmd_check()
        chk(rc_unjudged == 0 and "unjudged" in buf.getvalue(),
            "L13 missing reference -> unjudged rc0")
    finally:
        OUT, REF = old_out, old_ref

    # L14 -- arms_from_rows keeps dates aligned with every arm
    rows14 = [{"date": "2021-01-0%d" % i, "pool": 0.01, "small_a": 0.02,
               "small_b": 0.03} for i in range(1, 4)]
    arms14 = arms_from_rows(rows14)
    chk(len(arms14["small_b"][0]) == 3 and arms14["small_b"][1][0] == "2021-01-01",
        "L14 arms_from_rows keeps dates", str(arms14["small_b"][1][:1]))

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

    arms_raw = arms_from_rows(rows)
    arms = {k: _arm_stats(*v) for k, v in arms_raw.items()}
    v, detail = verdict(arms["small_a"], arms["small_b"])
    frontier, sampled, share = panel_frontier()
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_book_risk",
        "spec": {"hold": HOLD, "stride": STRIDE, "focus": FOCUS,
                 "cost_one_side": COST_ONE_SIDE,
                 "sharpe_edge": SHARPE_EDGE, "dd_edge": DD_EDGE,
                 "periods_per_year": PER_YEAR,
                 "arms": "pool / small_a / small_b, equal weight, cost = 2*8bp*turnover",
                 "statistic": "equity path of the book, not the paired B-A difference"},
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1],
                  "frontier": frontier, "frontier_sampled": sampled,
                  "frontier_share": share},
        "rebalances": len(rows),
        "arms": arms,
        "verdict": v,
        "verdict_detail": detail,
        "bias": ("panel is the currently listed A-share universe -- delisted names "
                 "are absent, and a small-cap short-avoidance rule is exactly where "
                 "that survivorship bias flatters a result; read the verdict as conditional"),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s  (book path, equal weight, non-overlapping %dd)" % (v, HOLD))
    print("  %-9s %-7s %-9s %-8s %-8s %-9s %-8s" %
          ("arm", "periods", "cagr", "vol", "sharpe", "max_dd", "pos%"))
    for k in ("pool", "small_a", "small_b"):
        s = arms[k]
        print("  %-9s %-7d %+8.2f%% %7.2f%% %8.3f %+8.2f%% %7.1f" % (
            k, s["periods"], s["cagr"] * 100.0, s["vol_ann"] * 100.0,
            s["sharpe"] if s["sharpe"] is not None else float("nan"),
            s["max_dd"] * 100.0, s["positive_share"] * 100.0))
    print("  by-year small_a vs small_b:")
    ya, yb = arms["small_a"]["by_year"], arms["small_b"]["by_year"]
    for y in sorted(ya):
        print("    %-5s %+7.2f%%  %+7.2f%%   diff %+6.2fpp" % (
            y, ya[y] * 100.0, yb.get(y, float("nan")) * 100.0,
            (yb.get(y, float("nan")) - ya[y]) * 100.0))
    print("detail %s" % json.dumps(detail, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
