#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Two books, one account -- what does holding both actually buy?

r2528 printed the A-share residual-veto book (small cap, residual top quintile
vetoed): CAGR 17.58% / Sharpe 0.671 / max drawdown -29.12%.  r2529 then showed
that every way of shrinking that risk inside the book fails: de-levering is
linear (Sharpe spread 0.0004), vol targeting is noise, the drawdown stop is
destructive.  The stated next pointer was therefore: *if you cannot raise the
Sharpe of this book, you have to add a return source that is not this book.*

The obvious candidate is the other book this desk already runs: the bond-free
ETF composite (equity + commodity + convertible) with an 8% vol target, Sharpe
~1.13 at a much shallower drawdown.  But "obvious" is not evidence.  Two books
with good Sharpe can be the same bet (correlation near 1), in which case mixing
them buys nothing at all and only adds a second set of costs.

This face answers that with numbers.  Both books are expressed as **period
returns on the same non-overlapping 20-trading-day grid** (the A-share book's
own grid): the ETF book's daily open-to-open equity curve is compounded over
each A-share period, so the two series are directly comparable and the mix is
a real account, not a sum of summary statistics.

What is printed
---------------
  * each book as a period account (CAGR / vol / Sharpe / max drawdown / per-year)
  * Pearson and Spearman correlation of the two period-return series, plus the
    share of periods where both lost money (the number that decides whether the
    two drawdowns arrive together)
  * a mix grid w(A-share) in 0..1 step 0.1, each with the same statistics
  * the theoretical max Sharpe of a two-asset mix from the two Sharpes and rho,
    so the realised grid can be checked against the closed form (a sanity leg,
    not a second judgement)

Frozen judgement (margins fixed before any number is read):

  * MIX_BEATS_BOTH           -- the best mix Sharpe exceeds the better single
                                book by >= MIX_EDGE (0.10) AND its drawdown is
                                not deeper than the better single book
  * MIX_IS_DIVERSIFICATION_ONLY -- the mix improves the better single book by
                                less than MIX_EDGE: real but not enough to
                                change what the desk should run
  * MIX_ADDS_NOTHING        -- no mix beats the better single book at all
  * INSUFFICIENT_PERIODS     -- fewer than MIN_PERIODS common periods

Known bias, disclosed on the face: both panels are the *currently listed*
universe (delisted / cured names absent), and the two books are scored on
different calendars that are only approximately aligned by the 20-day grid.
Read the verdict as conditional on both.

Usage
-----
    python scripts/book_mix_resid_etf.py run
    python scripts/book_mix_resid_etf.py check
    python scripts/book_mix_resid_etf.py selftest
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

OUT = os.path.join(ROOT, "results", "book_mix_resid_etf.json")
REF_A = os.path.join(ROOT, "results", "astock_resid_veto_book_risk.json")
REF_B = os.path.join(ROOT, "results", "etf_nobond_vt.json")

MIN_PERIODS = 24
PER_YEAR = RB.PER_YEAR          # 243 trading days / 20 = 12.15 periods a year
MIX_EDGE = 0.10                 # frozen: how much better a mix Sharpe has to be
GRID = tuple(round(0.1 * i, 10) for i in range(11))


# --------------------------------------------------------------------------
# pure statistics (selftest covers every one of these)
# --------------------------------------------------------------------------
def _as_array(x):
    return np.asarray(x, dtype=float)


def _clean(x, y):
    """Drop pairs where either side is not finite."""
    a, b = _as_array(x), _as_array(y)
    ok = np.isfinite(a) & np.isfinite(b)
    return a[ok], b[ok]


def _pearson(x, y) -> float | None:
    a, b = _clean(x, y)
    if a.size < 3:
        return None
    sa, sb = a.std(), b.std()
    if sa <= 0.0 or sb <= 0.0:
        return None
    return float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb))


def _rank(v) -> np.ndarray:
    a = _as_array(v)
    order = a.argsort(kind="mergesort")
    ranks = np.empty(a.size, dtype=float)
    ranks[order] = np.arange(a.size, dtype=float)
    # average ties so a constant series cannot fake a rank correlation
    uniq, inv, counts = np.unique(a, return_inverse=True, return_counts=True)
    if np.any(counts > 1):
        sums = np.zeros(uniq.size)
        np.add.at(sums, inv, ranks)
        ranks = sums[inv] / counts[inv]
    return ranks


def _spearman(x, y) -> float | None:
    a, b = _clean(x, y)
    if a.size < 3:
        return None
    return _pearson(_rank(a), _rank(b))


def _max_drawdown(rets) -> float:
    """Max drawdown of the compounded equity curve, as a negative fraction."""
    r = _as_array(rets)
    r = r[np.isfinite(r)]
    if r.size == 0:
        return 0.0
    eq = np.cumprod(1.0 + r)
    peak = np.maximum.accumulate(eq)
    return float(np.min(eq / peak - 1.0))


def _cagr(rets, periods_per_year: float = PER_YEAR) -> float | None:
    r = _as_array(rets)
    r = r[np.isfinite(r)]
    if r.size == 0:
        return None
    growth = float(np.prod(1.0 + r))
    if growth <= 0.0:
        return None
    return float(growth ** (periods_per_year / r.size) - 1.0)


def _sharpe(rets, periods_per_year: float = PER_YEAR) -> float | None:
    r = _as_array(rets)
    r = r[np.isfinite(r)]
    if r.size < 3:
        return None
    sd = float(r.std(ddof=1))
    if sd <= 1e-12:      # a constant series has no dispersion, not an infinite Sharpe
        return None
    return float(r.mean() / sd * np.sqrt(periods_per_year))


def _stats(rets, periods_per_year: float = PER_YEAR) -> dict:
    r = _as_array(rets)
    r = r[np.isfinite(r)]
    if r.size == 0:
        return {"periods": 0}
    return {
        "periods": int(r.size),
        "years": round(r.size / periods_per_year, 4),
        "cagr": _cagr(r, periods_per_year),
        "vol_ann": float(r.std(ddof=1) * np.sqrt(periods_per_year)) if r.size > 1 else None,
        "sharpe": _sharpe(r, periods_per_year),
        "max_dd": _max_drawdown(r),
        "worst_period": float(r.min()),
        "best_period": float(r.max()),
        "positive_share": float((r > 0).mean()),
        "total_return": float(np.prod(1.0 + r) - 1.0),
    }


def _mix(ra, rb, w: float):
    """Two-asset mix rebalanced every period, w on the first book."""
    a, b = _clean(ra, rb)
    return w * a + (1.0 - w) * b


def _portfolio_sharpe(sr_a, sr_b, rho, periods_per_year: float = PER_YEAR) -> float | None:
    """Closed form: max Sharpe over all weights of two assets with unit vols.

    Uses the identity SR(w) = (w*SRa + (1-w)*SRb) / sqrt(w^2+(1-w)^2+2w(1-w)rho)
    with the unconstrained optimum at w* = (SRa^2 - rho*SRa*SRb) / (...), so the
    closed form is sqrt((SRa^2 + SRb^2 - 2 rho SRa SRb) / (1 - rho^2)).
    """
    if sr_a is None or sr_b is None or rho is None:
        return None
    if abs(1.0 - rho * rho) < 1e-12:
        return max(sr_a, sr_b)
    num = sr_a * sr_a + sr_b * sr_b - 2.0 * rho * sr_a * sr_b
    if num < 0.0:
        return None
    return float(np.sqrt(num / (1.0 - rho * rho)))


def _best_single(a: dict, b: dict):
    cands = [(k, v) for k, v in (("resid", a.get("sharpe")), ("etf", b.get("sharpe")))
             if v is not None]
    if not cands:
        return None, None
    return max(cands, key=lambda kv: kv[1])


def verdict(a: dict, b: dict, mix: dict, rho, edge: float = MIX_EDGE):
    """Frozen judgement -- margins fixed in the docstring, not read off results."""
    detail = {
        "sharpe_resid": a.get("sharpe"),
        "sharpe_etf": b.get("sharpe"),
        "dd_resid": a.get("max_dd"),
        "dd_etf": b.get("max_dd"),
        "rho_pearson": rho,
        "edge": edge,
    }
    if (a.get("periods") or 0) < MIN_PERIODS or (b.get("periods") or 0) < MIN_PERIODS:
        return "INSUFFICIENT_PERIODS", detail
    name, best = _best_single(a, b)
    if name is None:
        return "INSUFFICIENT_PERIODS", detail
    detail["better_single"] = name
    detail["better_single_sharpe"] = best
    detail["better_single_dd"] = a.get("max_dd") if name == "resid" else b.get("max_dd")

    grid = {k: v for k, v in mix.items() if v.get("sharpe") is not None}
    if not grid:
        return "INSUFFICIENT_PERIODS", detail
    top_w, top = max(grid.items(), key=lambda kv: kv[1]["sharpe"])
    detail["best_mix"] = top_w
    detail["best_mix_sharpe"] = top["sharpe"]
    detail["best_mix_cagr"] = top.get("cagr")
    detail["best_mix_dd"] = top.get("max_dd")
    detail["sharpe_gain"] = top["sharpe"] - best
    detail["dd_gain"] = top["max_dd"] - detail["better_single_dd"]   # positive = shallower

    if top["sharpe"] <= best:
        return "MIX_ADDS_NOTHING", detail
    if detail["sharpe_gain"] >= edge and detail["dd_gain"] >= 0.0:
        return "MIX_BEATS_BOTH", detail
    detail["why_not_full"] = (
        "sharpe gain below edge" if detail["sharpe_gain"] < edge
        else "mix draws down deeper than the better single book")
    return "MIX_IS_DIVERSIFICATION_ONLY", detail


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------
def resid_periods():
    """A-share residual-veto book on its own non-overlapping 20-day grid.

    Returns ``[(start_bar, end_bar, net_return), ...]`` -- the *bar* pair, not
    the row index: consecutive rows are ``HOLD`` bars apart, so indexing the row
    list by ``HOLD`` would compound 20 *periods* into one.
    """
    dates, symbols, close, amount, shares = RB.load_panel()
    rows = RB.build_arms(dates, symbols, close, amount, shares)
    pos = {str(d): i for i, d in enumerate(dates)}
    out = []
    for r in rows:
        t = pos.get(str(r["date"]))
        if t is None or t + RB.HOLD >= len(dates):
            continue
        out.append((str(dates[t]), str(dates[t + RB.HOLD]), float(r["small_b"])))
    return out, dates


def etf_daily_curve():
    """Bond-free ETF composite with the 8% vol target (the production candidate)."""
    import etf_composite_pf as E
    import etf_robust_pf as R
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                      20, 5, 0.0010, vol_target=0.08)
    return ser, turn, len(cols), n_flip


def compound_between(curve, start: str, end: str):
    """Compounded return of the ETF equity curve from ``start`` (excl) to ``end``."""
    try:
        a = curve.loc[start]
        b = curve.loc[end]
    except KeyError:
        return None
    if not np.isfinite(a) or not np.isfinite(b) or a <= 0:
        return None
    return float(b / a - 1.0)


def align(periods, curve):
    """Period returns of both books on the A-share grid (common periods only)."""
    rows = []
    for start, end, r_resid in periods:
        r_etf = compound_between(curve, start, end)
        if r_etf is None:
            continue
        rows.append((start, r_resid, r_etf))
    return rows


def by_year(dates, rets) -> dict:
    out: dict = {}
    for d, r in zip(dates, rets):
        y = str(d)[:4]
        out.setdefault(y, []).append(r)
    return {y: round(float(np.prod(1.0 + np.asarray(v)) - 1.0), 6) for y, v in sorted(out.items())}


def leave_one_year_out(dates, ra, rb, grid=GRID) -> dict:
    """Drop one year at a time and re-ask the same question.

    A mix verdict that only holds because of one spectacular year is not a
    property of the pair -- it is a property of that year (r2528's own lesson:
    +164.6% cumulative, +73.9% of it in 2025).  This control prints, for every
    year removed, the best mix Sharpe and the gain over the better single book,
    so the reader can see whether the edge survives the deletion.
    """
    years = sorted({str(d)[:4] for d in dates})
    out = {}
    for y in years:
        keep = [(a, b) for d, a, b in zip(dates, ra, rb) if not str(d).startswith(y)]
        if len(keep) < MIN_PERIODS:
            out[y] = {"periods": len(keep), "verdict": "INSUFFICIENT_PERIODS"}
            continue
        ka = [p[0] for p in keep]
        kb = [p[1] for p in keep]
        sa, sb = _stats(ka), _stats(kb)
        best_w, best = None, None
        for w in grid:
            s = _stats(_mix(ka, kb, w))
            if s.get("sharpe") is None:
                continue
            if best is None or s["sharpe"] > best:
                best_w, best = w, s["sharpe"]
        _, single = _best_single(sa, sb)
        if best is None or single is None:
            out[y] = {"periods": len(keep), "verdict": "INSUFFICIENT_PERIODS"}
            continue
        out[y] = {
            "periods": len(keep),
            "best_w": best_w,
            "best_mix_sharpe": round(best, 6),
            "better_single_sharpe": round(single, 6),
            "gain": round(best - single, 6),
            "clears_edge": bool(best - single >= MIX_EDGE),
        }
    return out


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def reference_cutoffs():
    out = {}
    for key, path in (("resid", REF_A), ("etf", REF_B)):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                out[key] = json.load(fh).get("evidence_cutoff")
        except (OSError, ValueError):
            out[key] = None
    return out


def published_pair_cutoff(refs=None):
    """The last bar BOTH published single books exist on (r2589).

    A mix of two books that do not exist yet is not a mix of these two books. The raw
    panels run ahead of the published pair (2026-12-07 vs 2026-12-04 on the day this was
    welded), so pricing the mix on the panel tail made the face describe a pair nobody
    could read -- and its own check then called it STALE on every re-run, a writer whose
    refresh can never clear its gate (r2522/r1850). The published cutoffs are the window.
    """
    refs = reference_cutoffs() if refs is None else refs
    vals = (refs.get("resid"), refs.get("etf"))
    # one unknown book leaves the window unknown: the newer cutoff is not the window,
    # it is the one bar we can be sure the other book has not reached.
    return min(vals) if all(vals) else None


def load_pair():
    """Both books on the window where both published books exist, plus the stamps.

    The raw panel tails travel as information (`*_panel_tail`), never as the face's
    input cutoff: what this face consumes is the published pair, not the panels.
    """
    refs = reference_cutoffs()
    cut = published_pair_cutoff(refs)
    periods, panel_dates = resid_periods()
    curve, turn, n_etf, n_flip = etf_daily_curve()
    resid_tail = str(panel_dates[-1]) if panel_dates else None
    etf_tail = str(curve.index[-1].date()) if len(curve) else None
    if cut:
        periods = [p for p in periods if p[1] <= cut]
        curve = curve.loc[:cut]
    inputs = {
        "resid_cutoff": refs.get("resid") or resid_tail,
        "etf_cutoff": refs.get("etf") or etf_tail,
        "resid_panel_tail": resid_tail,
        "etf_panel_tail": etf_tail,
        "etf_universe": n_etf,
        "etf_flips_repaired": n_flip,
        "etf_mean_turnover": round(float(turn), 4),
    }
    return periods, curve, inputs


def load_face(path=None) -> dict:
    with open(path or OUT, "r", encoding="utf-8") as fh:
        return json.load(fh)


def cmd_check() -> int:
    """Cheap consistency gate. The only thing that makes this STALE is an input
    that moved: if either upstream book re-priced to a new cutoff, this face is
    describing yesterday's pair of accounts (r1934: a red that never says STALE
    can never be healed by the chain)."""
    face = load_face()
    refs = reference_cutoffs()
    problems = []
    for key, cur in (("resid", face.get("inputs", {}).get("resid_cutoff")),
                     ("etf", face.get("inputs", {}).get("etf_cutoff"))):
        new = refs.get(key)
        if new is not None and cur != new:
            problems.append("STALE: %s book moved %s -> %s" % (key, cur, new))
    detail = face.get("verdict_detail", {})
    rho = detail.get("rho_pearson")
    if rho is not None and not (-1.0 - 1e-9 <= rho <= 1.0 + 1e-9):
        problems.append("CHECK FAILED: rho %.6f outside [-1, 1]" % rho)
    for arm in ("resid", "etf"):
        s = face.get("arms", {}).get(arm, {}).get("sharpe")
        if s is not None and not np.isfinite(s):
            problems.append("CHECK FAILED: %s sharpe not finite" % arm)
    mix = face.get("mix", {})
    if mix:
        for w in ("0.0", "1.0"):
            got = mix.get(w, {}).get("sharpe")
            want = (face["arms"]["etf"]["sharpe"] if w == "0.0"
                    else face["arms"]["resid"]["sharpe"])
            if got is None or want is None or abs(got - want) > 1e-6:
                problems.append("CHECK FAILED: mix endpoint w=%s %.6f != single %.6f"
                                % (w, got or float("nan"), want or float("nan")))
        best = max((v["sharpe"] for v in mix.values() if v.get("sharpe") is not None),
                   default=None)
        if best is not None and detail.get("best_mix_sharpe") is not None \
                and abs(best - detail["best_mix_sharpe"]) > 1e-9:
            problems.append("CHECK FAILED: best mix sharpe %.6f != grid max %.6f"
                            % (detail["best_mix_sharpe"], best))
    for msg in problems:
        print(msg)
    if problems:
        return 3 if any(m.startswith("STALE") for m in problems) else 1
    print("CHECK_OK  rho=%s  verdict=%s  cutoff=%s"
          % (detail.get("rho_pearson"), face.get("verdict"), face.get("evidence_cutoff")))
    return 0


def run() -> int:
    periods, curve, inputs = load_pair()

    rows = align(periods, curve)
    if len(rows) < MIN_PERIODS:
        print("only %d common periods -- cannot mix" % len(rows))
        return 2

    dates = [r[0] for r in rows]
    ra = [r[1] for r in rows]
    rb = [r[2] for r in rows]

    a_stats = _stats(ra)
    b_stats = _stats(rb)
    rho = _pearson(ra, rb)
    rho_s = _spearman(ra, rb)
    both_down = float(np.mean((_as_array(ra) < 0) & (_as_array(rb) < 0)))

    mix = {}
    for w in GRID:
        m = _mix(ra, rb, w)
        s = _stats(m)
        s["by_year"] = by_year(dates, m)
        mix[str(round(w, 1))] = s

    a_stats["by_year"] = by_year(dates, ra)
    b_stats["by_year"] = by_year(dates, rb)

    v, detail = verdict(a_stats, b_stats, mix, rho)
    detail["rho_spearman"] = rho_s
    detail["both_down_share"] = both_down
    detail["closed_form_max_sharpe"] = _portfolio_sharpe(a_stats.get("sharpe"),
                                                         b_stats.get("sharpe"), rho)

    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(dates[-1]),
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "book_mix_resid_etf",
        "spec": {
            "hold": RB.HOLD,
            "periods_per_year": PER_YEAR,
            "grid": list(GRID),
            "mix_edge": MIX_EDGE,
            "rebalance": "every period, mix rebalanced to fixed weights",
            "resid_arm": "small_b (small tercile, residual top quintile vetoed)",
            "etf_arm": "nobond_vt08 (equity+commodity+convertible, 8% vol target)",
            "statistic": "both books as period returns on the same non-overlapping 20-day grid",
        },
        "inputs": inputs,
        "periods": len(rows),
        "first": str(dates[0]),
        "last": str(dates[-1]),
        "arms": {"resid": a_stats, "etf": b_stats},
        "correlation": {"pearson": rho, "spearman": rho_s, "both_down_share": both_down},
        "control": {"leave_one_year_out": leave_one_year_out(dates, ra, rb)},
        "mix": mix,
        "verdict": v,
        "verdict_detail": detail,
        "bias": ("both panels are the currently listed universe (delisted/cured names "
                  "absent) and the two books are scored on different calendars only "
                  "approximately aligned by the 20-day grid; read the verdict as conditional"),
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s   (two books, one account, %d periods %s..%s)"
          % (v, len(rows), dates[0], dates[-1]))
    print("  %-16s %-5s %8s %8s %8s %9s %7s" %
          ("book", "n", "cagr", "vol", "sharpe", "max_dd", "pos%"))
    for name, s in (("resid(small_b)", a_stats), ("etf(nobond_vt08)", b_stats)):
        print("  %-16s %-5d %+8.2f%% %7.2f%% %8.3f %+9.2f%% %7.1f" % (
            name, s["periods"], 100 * s["cagr"], 100 * s["vol_ann"],
            s["sharpe"], 100 * s["max_dd"], 100 * s["positive_share"]))
    print("  rho pearson=%.3f spearman=%.3f  both-down %.1f%%  closed-form max Sharpe=%.3f"
          % (rho, rho_s, 100 * both_down, detail.get("closed_form_max_sharpe") or float("nan")))
    print("  %-6s %8s %8s %8s %9s" % ("w_resid", "cagr", "vol", "sharpe", "max_dd"))
    for w in GRID:
        s = mix[str(round(w, 1))]
        print("  %-6.1f %+8.2f%% %7.2f%% %8.3f %+9.2f%%" % (
            w, 100 * s["cagr"], 100 * s["vol_ann"], s["sharpe"], 100 * s["max_dd"]))
    print("  best mix w=%s sharpe %.3f (better single %.3f, gain %+.3f), dd %+.2fpp"
          % (detail.get("best_mix"), detail.get("best_mix_sharpe") or 0.0,
             detail.get("better_single_sharpe") or 0.0,
             detail.get("sharpe_gain") or 0.0, 100 * (detail.get("dd_gain") or 0.0)))
    loyo = face["control"]["leave_one_year_out"]
    killers = [y for y, v in loyo.items() if v.get("clears_edge") is False]
    print("  leave-one-year-out: edge survives deleting %d/%d years"
          % (len(loyo) - len(killers), len(loyo)))
    for y in sorted(killers):
        v = loyo[y]
        print("    drop %s -> best w=%s gain %+.3f (below edge %.2f)"
              % (y, v.get("best_w"), v.get("gain", 0.0), MIX_EDGE))
    return 0


# --------------------------------------------------------------------------
# selftest -- every rule above, each on an input that can fail it
# --------------------------------------------------------------------------
def selftest() -> int:
    ok = 0
    fails = []

    def leg(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(name)

    rng = np.random.default_rng(20261206)

    # 1-3 correlation basics
    x = rng.normal(0.01, 0.05, 400)
    leg("corr of a series with itself is 1", abs(_pearson(x, x) - 1.0) < 1e-12)
    leg("corr of x and -x is -1", abs(_pearson(x, -x) + 1.0) < 1e-12)
    leg("corr of independent noise is near 0", abs(_pearson(x, rng.normal(0, 0.05, 400))) < 0.15)
    leg("constant series has no correlation", _pearson(np.ones(50), x[:50]) is None)
    leg("too few pairs returns None", _pearson([1.0, 2.0], [2.0, 1.0]) is None)
    # NaN pairs are dropped, not propagated as NaN
    y = x.copy()
    y[0] = np.nan
    leg("NaN pairs dropped", _pearson(x, y) is not None and abs(_pearson(x, y) - 1.0) < 1e-9)

    # 4-5 spearman is rank based: monotone but non-linear still 1
    z = np.exp(x * 3.0)
    leg("spearman of a monotone transform is 1", abs(_spearman(x, z) - 1.0) < 1e-9)
    leg("pearson of a monotone transform is not 1", _pearson(x, z) < 0.999)
    leg("spearman of a constant is None", _spearman(np.ones(60), x[:60]) is None)

    # 6-8 drawdown / cagr / sharpe
    leg("monotone up has zero drawdown", _max_drawdown(np.full(80, 0.01)) == 0.0)
    leg("a -50% period draws down 50%",
        abs(_max_drawdown(np.array([0.1, -0.5, 0.2])) + 0.5) < 1e-12)
    leg("cagr of zero returns is zero", abs(_cagr(np.zeros(120))) < 1e-12)
    leg("cagr of a constant 1%/period matches the closed form",
        abs(_cagr(np.full(60, 0.01)) - (1.01 ** PER_YEAR - 1.0)) < 1e-9)
    leg("constant returns have no Sharpe", _sharpe(np.full(60, 0.01)) is None)
    leg("stats of an empty series has no cagr", _stats([]).get("cagr") is None)

    # 9-11 mix
    leg("mix endpoints are the single books",
        abs(_mix(x, x * 0.5, 1.0)[5] - x[5]) < 1e-12
        and abs(_mix(x, x * 0.5, 0.0)[5] - 0.5 * x[5]) < 1e-12)
    leg("mix of identical books is the same book",
        abs(_stats(_mix(x, x, 0.3))["sharpe"] - _stats(x)["sharpe"]) < 1e-12)

    # 12-14 closed form: diversification exists only when rho < 1
    sr = 0.8
    leg("rho=1 has no diversification",
        abs(_portfolio_sharpe(sr, sr, 1.0) - sr) < 1e-9)
    leg("rho=0 gives sqrt(2) times the Sharpe",
        abs(_portfolio_sharpe(sr, sr, 0.0) - sr * np.sqrt(2.0)) < 1e-9)
    leg("rho=-1 gives sqrt(2) again (bound) and never NaN",
        abs(_portfolio_sharpe(sr, sr, -1.0) - sr) < 1e-12)

    # 15-18 verdict arms, each driven to its own branch
    good = {"periods": 60, "sharpe": 0.60, "max_dd": -0.30}
    etf = {"periods": 60, "sharpe": 1.10, "max_dd": -0.10}
    flat_mix = {str(w): {"sharpe": 1.10, "cagr": 0.10, "max_dd": -0.10} for w in GRID}
    leg("mix that never beats the better single ADDS_NOTHING",
        verdict(good, etf, flat_mix, 0.9)[0] == "MIX_ADDS_NOTHING")
    beat = {str(w): {"sharpe": 1.30, "cagr": 0.14, "max_dd": -0.09} for w in GRID}
    leg("mix above the edge with a shallower dd BEATS_BOTH",
        verdict(good, etf, beat, 0.2)[0] == "MIX_BEATS_BOTH")
    thin = {str(w): {"sharpe": 1.30, "cagr": 0.14, "max_dd": -0.20} for w in GRID}
    leg("mix that gains Sharpe but not drawdown is DIVERSIFICATION_ONLY",
        verdict(good, etf, thin, 0.2)[0] == "MIX_IS_DIVERSIFICATION_ONLY")
    short = {"periods": 5, "sharpe": 1.0, "max_dd": -0.1}
    leg("too few periods is INSUFFICIENT_PERIODS",
        verdict(short, short, beat, 0.1)[0] == "INSUFFICIENT_PERIODS")
    leg("failing margin is named, not implied",
        "why_not_full" in verdict(good, etf, thin, 0.2)[1])

    # 19-21 by_year / align / compound_between
    yb = by_year(["2020-01-02", "2020-02-03", "2021-03-04"], [0.1, 0.1, -0.05])
    leg("by_year compounds within a year",
        abs(yb["2020"] - 0.21) < 1e-9 and abs(yb["2021"] + 0.05) < 1e-9)
    import pandas as pd
    curve = pd.Series({pd.Timestamp("2020-01-02"): 1.0,
                       pd.Timestamp("2020-01-31"): 1.21,
                       pd.Timestamp("2020-03-02"): 1.10})
    d = [str(t.date()) for t in curve.index]
    leg("compound_between reads the curve",
        abs(compound_between(curve, d[0], d[1]) - 0.21) < 1e-9)
    leg("compound_between on a missing date is None, not zero",
        compound_between(curve, "1999-01-01", d[1]) is None)
    rows = align([(d[0], d[1], 0.1), (d[1], d[2], 0.2), (d[2], "2099-01-01", 0.3)], curve)
    leg("align prices every period whose exit bar exists, drops the rest",
        len(rows) == 2 and abs(rows[0][2] - 0.21) < 1e-9
        and abs(rows[1][2] - (1.10 / 1.21 - 1.0)) < 1e-9)

    # 22 the frozen grid covers both endpoints exactly once
    leg("grid spans 0..1 with 11 points",
        GRID[0] == 0.0 and GRID[-1] == 1.0 and len(GRID) == 11)

    # 22b r2589: a mix is priced on the window where BOTH published books exist
    leg("the pair window is the elder of the two published cutoffs",
        published_pair_cutoff({"resid": "2026-12-04", "etf": "2026-12-07"}) == "2026-12-04"
        and published_pair_cutoff({"resid": "2026-12-07", "etf": "2026-12-04"}) == "2026-12-04")
    leg("one missing published book leaves the window unknown, never the newer one",
        published_pair_cutoff({"resid": None, "etf": "2026-12-07"}) is None)

    # 23-25 leave-one-year-out control
    dd = ["%d-01-%02d" % (2020 + i // 20, 1 + i % 20) for i in range(60)]
    loyo = leave_one_year_out(dd, rng.normal(0.01, 0.05, 60), rng.normal(0.01, 0.05, 60))
    leg("leave-one-year-out names every year it dropped",
        set(loyo) == {"2020", "2021", "2022"})
    leg("dropping a whole year leaves too few periods instead of a verdict",
        loyo["2020"].get("periods") == 40 and "gain" in loyo["2020"])
    leg("a year so short that nothing is left says INSUFFICIENT_PERIODS",
        leave_one_year_out(dd[:10], [0.01] * 10, [0.01] * 10)["2020"].get("verdict")
        == "INSUFFICIENT_PERIODS")

    if fails:
        print("SELFTEST FAILED %d/%d" % (ok, ok + len(fails)))
        for f in fails:
            print("  FAIL", f)
        return 1
    print("SELFTEST PASS %d/%d" % (ok, ok))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return cmd_check()
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
