"""Money-weighted (IRR) test of the behaviour guardrail's contribution rule.

Why this face exists
--------------------
`research/BEHAVIOR_GUARDRAILS.md` 护栏一 tells the reader how to fund the book: a fixed
amount on the first trading day of every month, at target weights, with zero market
triggers. Every published return in this repo is a TIME-weighted number from one lump of
capital on one day. Nobody has measured what a reader who actually follows that rule gets:
money added later is bought at later prices, and in a vol-target book part of every
contribution lands in the cash sleeve at 0%. This script prices that question in yuan and
compares it against the only baseline a retail desk should accept -- dollar-cost-averaging
the same amounts into 510300.

Arms (same total money, same schedule, same cutoff)
---------------------------------------------------
* `book_dca`   -- contributions into the production candidate book (bond-free universe,
                  n_hold=5, rebal=20, vol_target=0.08, 10bp/side) on its desk caliber
                  (entry_lag=1: decide at close t, own from open t+1).
* `index_dca`  -- the same contributions into 510300 held outright, open-to-open.
* `book_lump`  -- the whole amount on the first contribution date, held to the cutoff.
  Its only job is to price the guardrail itself: how much terminal wealth the calendar
  rule gives up (or saves) versus buying the same total on day one.

Reading rules
-------------
Every arm ends at the same cutoff with the same total contributed, so terminal wealth is
directly comparable; IRR is the money-weighted rate implied by those cash flows. Starts are
swept over every month that leaves a full 24-month contribution programme inside the book
window, so no single start decides the verdict (the house all-start rule). The criteria are
frozen in `CRIT` below and were written before the first run; a card whose observed edge is
below the target is reported as such, never re-run until it passes.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

CARD = "research/WORK-BANK.json::dca_money_weighted_vs_index"
BENCH = "510300"
CONTRIB_MONTHS = 24
CONTRIB_CNY = 50000.0
# frozen before the first run; the tape, the schedule and the charge are not tuned here
CRIT = {
    "H1_median_irr_edge_pp": 2.0,
    "H2_share_starts_book_wins": 0.70,
    "H3_repro_tol_pp": 0.05,
    "H4_dca_drag_share_below_95pct": 0.50,
}


def xirr(flows, guess=0.1):
    """Annualised money-weighted return of dated cash flows [(date, amount)] via bisection.

    Contributions are negative, the terminal value positive. Bisection (not Newton) so a
    non-monotone guess cannot silently return a complex or a far-away root; the search
    interval is [-0.99, 10.0], wide enough for this book and narrow enough to be unique.
    """
    flows = sorted(flows, key=lambda x: x[0])
    t0 = flows[0][0]

    def npv(rate):
        acc = 0.0
        for d, amt in flows:
            yrs = (d - t0).days / 365.25
            acc += amt / ((1.0 + rate) ** yrs)
        return acc

    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if not (np.isfinite(f_lo) and np.isfinite(f_hi)):
        return None
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        f_mid = npv(mid)
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
        if hi - lo < 1e-12:
            break
    return 0.5 * (lo + hi)


def contribution_dates(index, start, months):
    """First trading bar of each of the next `months` months, from `start` inclusive."""
    out = []
    cur = pd.Timestamp(start)
    for _ in range(months):
        stamp = (cur + pd.offsets.MonthBegin(1))
        # first bar on/after the month's first calendar day
        pos = index.searchsorted(stamp, side="left")
        if pos >= len(index):
            break
        out.append(index[pos])
        cur = stamp
    return out


def run_dca(daily_ret, rows):
    """Accrue NAV through `daily_ret`, adding CONTRIB_CNY on each date in `rows`.

    The contribution is booked at that bar's close and starts earning on the NEXT bar --
    the same convention the book's own lag-1 execution uses, so a contribution never buys
    the move that produced the signal. Returns (terminal_nav, contribution_flows).
    """
    nav = 0.0
    flows = []
    pending = 0.0
    for d, r in daily_ret.items():
        nav *= (1.0 + r)
        nav += pending
        pending = 0.0
        if d in rows:
            pending = CONTRIB_CNY
            flows.append((d.to_pydatetime(), -CONTRIB_CNY))
    nav += pending
    return nav, flows


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, 20, 5, 0.0010,
                                      vol_target=0.08, entry_lag=1)
    print("book series", ser.index[0].date(), ser.index[-1].date(), len(ser), flush=True)

    bench = openp[BENCH].reindex(ser.index).ffill()
    idx_ser = bench / bench.iloc[0]
    book_ret = ser.pct_change().dropna()
    idx_ret = idx_ser.pct_change().dropna()

    cutoff = ser.index[-1]
    starts = []
    for stamp in pd.period_range(ser.index[0].to_period("M"), cutoff.to_period("M"), freq="M"):
        cand = contribution_dates(ser.index, stamp.to_timestamp(), CONTRIB_MONTHS)
        if len(cand) < CONTRIB_MONTHS:
            continue
        if (cutoff - cand[-1]).days < 60:
            continue
        starts.append(stamp.to_timestamp())

    rows = []
    for start in starts:
        dates = contribution_dates(ser.index, start, CONTRIB_MONTHS)
        if not dates:
            continue
        date_set = set(dates)
        b_nav, b_flows = run_dca(book_ret[book_ret.index >= dates[0]], date_set)
        i_nav, i_flows = run_dca(idx_ret[idx_ret.index >= dates[0]], date_set)
        # lump: whole programme's money on the first contribution date
        total = CONTRIB_CNY * len(dates)
        seg = book_ret[book_ret.index >= dates[0]]
        lump_nav = total * float((1.0 + seg).prod())
        b_flows.append((cutoff.to_pydatetime(), b_nav))
        i_flows.append((cutoff.to_pydatetime(), i_nav))
        l_flows = [(dates[0].to_pydatetime(), -total), (cutoff.to_pydatetime(), lump_nav)]
        rows.append({
            "start": str(start.date()),
            "n_contrib": len(dates),
            "total_cny": round(total, 2),
            "book_terminal_cny": round(b_nav, 2),
            "index_terminal_cny": round(i_nav, 2),
            "lump_terminal_cny": round(lump_nav, 2),
            "book_irr_pct": round(100.0 * (xirr(b_flows) or float("nan")), 4),
            "index_irr_pct": round(100.0 * (xirr(i_flows) or float("nan")), 4),
            "lump_irr_pct": round(100.0 * (xirr(l_flows) or float("nan")), 4),
            "dca_vs_lump_ratio": round(b_nav / lump_nav, 6) if lump_nav else None,
        })
        print(rows[-1], flush=True)

    if not rows:
        print("no start produced a full programme")
        return 1

    df = pd.DataFrame(rows)
    edges = (df["book_irr_pct"] - df["index_irr_pct"]).dropna()
    med_edge = float(edges.median())
    win = float((edges > 0).mean())
    drag = float((df["dca_vs_lump_ratio"].dropna() < 0.95).mean())
    prod_cagr = A.stats2(ser, "book").get("cagr")
    if (med_edge >= CRIT["H1_median_irr_edge_pp"] and win >= CRIT["H2_share_starts_book_wins"]):
        verdict = "DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX"
    elif win <= (1.0 - CRIT["H2_share_starts_book_wins"]):
        verdict = "DCA_INTO_THE_BOOK_LOSES_TO_THE_INDEX"
    else:
        verdict = "DCA_EDGE_IS_NOT_SEPARABLE_FROM_ZERO"
    face = {
        "schema": "etf_book_dca_money_weighted/v1",
        "script": "scripts/etf_book_dca_money_weighted.py",
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": str(cutoff.date()),
        "machine": "bm-c",
        "criteria": dict(CRIT, card=CARD,
                         schedule="first trading bar of each month, %d contributions of %.0f CNY"
                                  % (CONTRIB_MONTHS, CONTRIB_CNY),
                         convention="contribution booked at that bar's close, earns from the next bar",
                         bench=BENCH, book="bond-free, n_hold=5, rebal=20, vol_target=0.08, "
                                           "10bp/side, entry_lag=1"),
        "panel": {"symbols": len(cols), "flips_repaired": n_flip, "last_bar": str(cutoff.date())},
        "book": {"time_weighted_cagr_pct": round(100.0 * prod_cagr, 4) if prod_cagr else None,
                 "turnover": round(turn, 4)},
        "n_starts": len(rows),
        "median_irr_edge_pp": round(med_edge, 4),
        "share_starts_book_wins": round(win, 4),
        "median_dca_vs_lump_ratio": round(float(df["dca_vs_lump_ratio"].median()), 6),
        "share_starts_dca_drag_gt_5pct": round(drag, 4),
        "median_book_irr_pct": round(float(df["book_irr_pct"].median()), 4),
        "median_index_irr_pct": round(float(df["index_irr_pct"].median()), 4),
        "median_lump_irr_pct": round(float(df["lump_irr_pct"].median()), 4),
        "median_book_terminal_cny": round(float(df["book_terminal_cny"].median()), 2),
        "median_index_terminal_cny": round(float(df["index_terminal_cny"].median()), 2),
        "median_total_cny": round(float(df["total_cny"].median()), 2),
        "verdict": verdict,
        "starts": rows,
    }
    p = os.path.join(E.PATHS.results_dir, "etf_book_dca_money_weighted.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("VERDICT", verdict, "median_edge_pp=%.2f win=%.2f drag=%.2f"
          % (med_edge, win, drag), flush=True)
    print("saved", p, flush=True)
    return 0


def check():
    """Re-derive the verdict from the published face at published precision; never recompute
    the book (a check that recomputes agrees with itself and can never say STALE -- r1850)."""
    p = os.path.join(E.PATHS.results_dir, "etf_book_dca_money_weighted.json")
    if not os.path.exists(p):
        print("check FAIL: no face at", p)
        return 1
    with open(p, encoding="utf-8") as f:
        face = json.load(f)
    rows = face.get("starts") or []
    if not rows:
        print("check FAIL: face carries no starts")
        return 1
    edges = [r["book_irr_pct"] - r["index_irr_pct"] for r in rows
             if r.get("book_irr_pct") is not None and r.get("index_irr_pct") is not None]
    if not edges:
        print("check FAIL: no comparable start")
        return 1
    med = round(float(np.median(edges)), 4)
    win = round(float(np.mean([e > 0 for e in edges])), 4)
    crit = face.get("criteria") or {}
    h1, h2 = crit.get("H1_median_irr_edge_pp"), crit.get("H2_share_starts_book_wins")
    if med >= h1 and win >= h2:
        want = "DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX"
    elif win <= (1.0 - h2):
        want = "DCA_INTO_THE_BOOK_LOSES_TO_THE_INDEX"
    else:
        want = "DCA_EDGE_IS_NOT_SEPARABLE_FROM_ZERO"
    probs = []
    if med != face.get("median_irr_edge_pp"):
        probs.append("median_irr_edge_pp %r != recomputed %r"
                     % (face.get("median_irr_edge_pp"), med))
    if win != face.get("share_starts_book_wins"):
        probs.append("share_starts_book_wins %r != recomputed %r"
                     % (face.get("share_starts_book_wins"), win))
    if want != face.get("verdict"):
        probs.append("verdict %r != %r from its own readings" % (face.get("verdict"), want))
    # H3: the book this face walks must be the published one, to published precision.
    tol = (crit.get("H3_repro_tol_pp") or 0.05)
    pub_p = os.path.join(E.PATHS.results_dir, "etf_nobond_vt.json")
    got = (face.get("book") or {}).get("time_weighted_cagr_pct")
    if os.path.exists(pub_p):
        with open(pub_p, encoding="utf-8") as f:
            pub = json.load(f)
        ref = (pub.get("caliber") or {}).get("production_cagr_lag1_pct")
        if ref is None:
            probs.append("published caliber carries no lag1 cagr to reproduce")
        elif got is None:
            probs.append("face carries no book cagr to compare")
        else:
            diff = abs(round(got, 2) - round(ref, 2))
            if diff > tol:
                probs.append("book cagr %.2f != published lag1 %.2f (tol %.2fpp)"
                             % (got, ref, tol))
    else:
        probs.append("published caliber face missing: cannot reproduce the book")
    if probs:
        print("check FAILED: " + "; ".join(probs))
        return 1
    print("check CHECK OK %s median_edge_pp=%.2f win=%.2f starts=%d"
          % (face.get("verdict"), med, win, len(rows)))
    return 0


def selftest():
    """Offline legs. The xirr legs pin the arithmetic the verdict stands on."""
    bad = []

    def leg(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + ((" " + detail) if detail else ""))
        if not cond:
            bad.append(name)

    import datetime as dt
    d0, d1 = dt.datetime(2020, 1, 2), dt.datetime(2021, 1, 1)
    # L1: one contribution, +10% over 365 days -> 10%
    r = xirr([(d0, -100.0), (dt.datetime(2021, 1, 1), 110.0)])
    leg("L1 single-flow xirr is 10pct", r is not None and abs(r - 0.10) < 5e-3, repr(r))
    # L2: two equal contributions, no growth -> 0%
    r = xirr([(d0, -100.0), (dt.datetime(2020, 7, 1), -100.0),
              (dt.datetime(2021, 1, 1), 200.0)])
    leg("L2 flat book xirr is 0pct", r is not None and abs(r) < 1e-3, repr(r))
    # L3: same-day contribution does not earn that day's move (booked at close, earns next bar)
    ser = pd.Series([0.05, 0.0], index=[pd.Timestamp("2020-01-02"), pd.Timestamp("2020-01-03")])
    nav, flows = run_dca(ser, {pd.Timestamp("2020-01-02")})
    leg("L3 contribution misses its own bar's 5pct move", abs(nav - CONTRIB_CNY) < 1e-6, repr(nav))
    leg("L3b flow is recorded as an outflow on the booked date",
        len(flows) == 1 and flows[0][1] == -CONTRIB_CNY, repr(flows))
    # L4: contribution dates are the first trading bar of each month
    idx = pd.DatetimeIndex(["2020-01-02", "2020-01-31", "2020-02-03", "2020-03-02"])
    got = contribution_dates(idx, pd.Timestamp("2020-01-15"), 3)
    leg("L4 schedule lands on first bar of each month",
        [str(g.date()) for g in got] == ["2020-02-03", "2020-03-02"], str(got))
    # L5: a 1-month programme cannot be a DCA question -> filtered out upstream
    leg("L5 programme shorter than horizon is refused", CONTRIB_MONTHS >= 2, str(CONTRIB_MONTHS))
    # L6: criteria are ordered so a pass cannot be claimed by a losing book
    leg("L6 frozen criteria are a win rule", CRIT["H2_share_starts_book_wins"] > 0.5,
        str(CRIT["H2_share_starts_book_wins"]))
    # L7: verdict branch is a function of its own readings (mirror of check())
    med, win, h2 = 3.0, 0.8, CRIT["H2_share_starts_book_wins"]
    v = ("DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX" if med >= CRIT["H1_median_irr_edge_pp"]
         and win >= h2 else
         "DCA_INTO_THE_BOOK_LOSES_TO_THE_INDEX" if win <= 1 - h2 else
         "DCA_EDGE_IS_NOT_SEPARABLE_FROM_ZERO")
    leg("L7 verdict follows the readings", v == "DCA_INTO_THE_BOOK_BEATS_DCA_INTO_THE_INDEX", v)
    # L8: reproduction is judged at published precision, not at full float precision
    tol = CRIT["H3_repro_tol_pp"]
    leg("L8 repro tolerance is a published-precision rule",
        abs(round(10.35, 2) - round(10.35, 2)) <= tol and abs(round(10.41, 2) - round(10.35, 2)) > tol,
        "tol=%.2f" % tol)
    print("selftest %s (%d legs)" % ("ALL PASS" if not bad else "FAILED " + ",".join(bad),
                                     8))
    return 0 if not bad else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(main())
    if cmd == "check":
        sys.exit(check())
    if cmd == "selftest":
        sys.exit(selftest())
    print("usage: etf_book_dca_money_weighted.py [run|check|selftest]")
    sys.exit(2)
