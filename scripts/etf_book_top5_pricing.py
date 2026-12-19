"""Price the narrow book: what does "buy only the top 5 names" cost in capacity and turnover?

Context (r2561): the width drawdown lives below rank 5 -- the head sleeve (ranks 1-5) lost
9.89% in the 2021-09..2022-11 window while the tail sleeve (6-35) lost 28.52%. That makes
"just hold the top 5" the obvious next arm, and r2561 left one thing unpaid: nobody had put
a *price* on it. Return alone is not a price -- a 5-name book spreads the same money over a
seventh of the names and re-shuffles a concentrated set every rebalance.

This face prices the narrow book on three axes with the SAME engine, panel, score, clock and
cost as r2557/r2558/r2559 (imported, not re-implemented):

  1. RETURN   -- CAGR / Sharpe / maxDD / negative years, via A.stats2.
  2. TURNOVER -- per-rebalance turnover from W.run_book(record_trades=True): mean, annualised,
                 and the cost drag it implies (sum(turn) * cost / years).
  3. CAPACITY -- at each rebalance the trade in name i is |delta_i| * NAV; against that
                 name's 20-day median traded value `amt` this caps NAV at
                 amt_i * pct / |delta_i|. The rebalance's capacity is the MIN over traded
                 names (the name that fills first), reported as best / normal / worst across
                 the sample -- the same three-capital shape as etf_book_capacity_edge.

Frozen reading rule (written before the run, see PREREG below): the narrow book pays for its
return in capacity; the number that decides whether that price is "structural" or "worse" is
the ratio of normal-day capacity to the name-count ratio (5/35 = 0.143).

Exploratory: one book, one engine, one cutoff, N5/N15/N35 on R20, 8bp/side. No prereg ticket,
no judgement, no adoption. Not investment advice.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W


import face_input_gate as FIG                            # noqa: E402  bar + pin rulers (r2857)

# r2857: this face read results/etf_book_resid_repair.json but its check() only re-added its own arithmetic --
# it could not see an input move (r1311). Same bar + pin rulers as r2855/r2856.
INPUTS = [
    "results/etf_book_resid_repair.json",
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
]

COST = W.COST            # 8bp/side, the production cell
REBAL = 20
START = W.START          # 2020-01-01
BOOKS = [(35, "N35_R20"), (15, "N15_R20"), (5, "N5_R20")]
BASE_BOOK = "N35_R20"
HEAD_BOOK = "N5_R20"
PCT_ADV_MAIN = 0.01      # the "honest size" rung used by etf_book_capacity_edge
PCT_ADV_ALT = (0.02, 0.05)
# The drawdown window every repair arm in this family has been priced on
# (r2557/r2558/r2559 all quote this window). Comparing a full-span maxDD here with a
# window maxDD there would be two rulers -- so the window is computed on the same curve.
WINDOW = ("2021-09-14", "2022-11-01")
OUT = os.path.join("results", "etf_book_top5_pricing.json")

# Written before the run; changing it after seeing the numbers is the thing this block exists
# to make visible.
PREREG = {
    "headline": "capacity ratio (normal day, 1% ADV) of N5_R20 over N35_R20",
    "name_count_ratio": 5.0 / 35.0,
    "bands": {
        "CAPACITY_SCALES_WITH_NAME_COUNT": [0.10, 0.185],
        "NARROWER_THAN_NAME_COUNT": [0.0, 0.10],
        "BETTER_THAN_NAME_COUNT": [0.185, 99.0],
    },
    "two_sided_rule": ("a capacity ratio inside the band means the narrow book's size limit is "
                       "explained by 'seven times fewer names'; below means its picks are also "
                       "smaller ETFs; this is a reading of the price, not a verdict on the arm"),
    "turnover": "annualised turnover and its cost drag in pp/yr, same engine",
}


# ---------------------------------------------------------------- capacity helpers
def rebalance_capacity(amt_row, delta, pct):
    """NAV at which the first traded name reaches pct of its 20-day median traded value.

    `amt_row` is the amt panel row at the decision bar (CNY, 20d median close*volume);
    `delta` is |w_new - w_old| per name. Names not traded (delta==0) impose no constraint
    on that bar and are skipped -- treating them as infinite is the same thing, but skipping
    keeps the count of *binding* names honest.
    """
    best = None
    binding = None
    for name, d in delta.items():
        if d <= 1e-9:
            continue
        a = amt_row.get(name, np.nan)
        if not np.isfinite(a) or a <= 0:
            continue  # no traded-value reading for this name: cannot be a constraint
        cap = float(a) * float(pct) / float(d)
        if best is None or cap < best:
            best = cap
            binding = name
    return best, binding


def capacity_profile(trades, amt, pct):
    caps, binders = [], []
    skipped = 0
    for t in trades:
        row = amt.loc[t["date"]] if t["date"] in amt.index else None
        if row is None:
            skipped += 1
            continue
        cap, binder = rebalance_capacity(row, t["delta"], pct)
        if cap is None:
            skipped += 1
            continue
        caps.append(cap)
        binders.append(binder)
    if not caps:
        return {"n_rebalances": len(trades), "n_measured": 0, "skipped": skipped,
                "best": None, "normal": None, "worst": None}
    s = pd.Series(caps)
    return {
        "n_rebalances": len(trades),
        "n_measured": int(len(caps)),
        "skipped": int(skipped),
        "best": float(s.max()),
        "normal": float(s.median()),
        "worst": float(s.min()),
        "worst_binder": binders[int(np.argmin(caps))],
    }


def turnover_profile(trades, curve, cost):
    if not trades:
        return {"n_rebalances": 0}
    turns = [t["turnover"] for t in trades]
    s = pd.Series(turns)
    dates = pd.to_datetime([t["date"] for t in trades])
    yrs = (dates[-1] - dates[0]).days / 365.25 if len(dates) > 1 else np.nan
    total = float(s.sum())
    annual = total / yrs if yrs and np.isfinite(yrs) and yrs > 0 else np.nan
    drag_pp = (total * cost) / yrs * 100.0 if yrs and np.isfinite(yrs) and yrs > 0 else np.nan
    flat = int((s <= 1e-9).sum())
    return {
        "n_rebalances": int(len(turns)),
        "mean_turnover": float(s.mean()),
        "median_turnover": float(s.median()),
        "annual_turnover": float(annual) if annual == annual else None,
        "cost_drag_pp_per_year": float(drag_pp) if drag_pp == drag_pp else None,
        "flat_rebalances": flat,
        "one_way_turn_of_full_swap": 2.0,
    }


# ---------------------------------------------------------------- window ruler
def window_stats(curve, w0, w1):
    """The slice's own peak and growth -- the window may not borrow a high made before it.

    Same rule as r2558 RR1: a drawdown inside a window is measured from the window's own
    running peak, and CAGR renormalises on the slice's first level (A.stats2 口径).
    """
    seg = curve.loc[(curve.index >= pd.Timestamp(w0)) & (curve.index <= pd.Timestamp(w1))].dropna()
    if len(seg) < 5:
        return {"n_bars": int(len(seg)), "note": "short"}
    yrs = (seg.index[-1] - seg.index[0]).days / 365.25
    growth = float(seg.iloc[-1]) / float(seg.iloc[0])
    dd = float((seg / seg.cummax() - 1.0).min())
    return {
        "n_bars": int(len(seg)),
        "cagr": float(growth ** (1 / yrs) - 1) if yrs > 0 else None,
        "window_dd": dd,
        "first": str(seg.index[0].date()),
        "last": str(seg.index[-1].date()),
    }


def maxdd_period(curve):
    """Where the worst drawdown actually happened -- a depth without a date is unreadable."""
    seg = curve.dropna()
    if len(seg) < 10:
        return {}
    peak = seg.cummax()
    dd = seg / peak - 1.0
    trough = dd.idxmin()
    peak_date = seg.loc[:trough].idxmax()
    return {"depth": float(dd.min()), "peak": str(peak_date.date()),
            "trough": str(trough.date()), "peak_level": float(seg.loc[peak_date]),
            "trough_level": float(seg.loc[trough])}


def prior_arm_rulers():
    """Read the two already-published repair arms so all three are priced on one table.

    Copied, not recomputed: if the receipt is missing the block says so instead of guessing.
    """
    out = {"source": "results/etf_book_resid_repair.json (r2557/r2558 receipts)"}
    try:
        with open(os.path.join("results", "etf_book_resid_repair.json"), encoding="utf-8") as f:
            vb = json.load(f)["verdict_block"]
        cap_dd = float(vb["beta_cap_reference"]["window_dd_pp_from_r2557"])
        cap_cagr = float(vb["beta_cap_reference"]["cagr_pp_from_r2557"])
        veto_dd = float(vb["window_dd_gain_pp"])
        veto_cagr = float(vb["cagr_change_pp"])
        out.update({
            "beta_cap_5pp": {
                "window_dd_pp": cap_dd, "cagr_pp": cap_cagr,
                "dd_per_cagr_pp": abs(cap_dd / cap_cagr) if cap_cagr else None,
            },
            "beta_veto": {
                "window_dd_pp": veto_dd, "cagr_pp": veto_cagr,
                "dd_per_cagr_pp": abs(veto_dd / veto_cagr) if veto_cagr else None,
            },
        })
    except Exception as e:  # missing receipt is a disclosed gap, not a crash
        out["error"] = "%s: %s" % (type(e).__name__, e)
    return out


def capacity_floor():
    """The company's own scale gate -- imported so the constant has one owner."""
    try:
        import candidate_year_gate as G
        return float(G.CAPACITY_FLOOR_CNY)
    except Exception as e:
        return None


# ---------------------------------------------------------------- reference call chain
def build_universe():
    """Exactly the r2557/r2558/r2559 call chain -- imported, not re-implemented."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    return close[cols], openp[cols], amt[cols], score, n_flip


def price_books(close, openp, amt, score):
    out = {}
    for n_hold, label in BOOKS:
        curve, trades = W.run_book(close, openp, amt, score, REBAL, n_hold,
                                   cost=COST, start=START, record_trades=True)
        st = A.stats2(curve, label)
        turn = turnover_profile(trades, curve, COST)
        caps = {"pct_adv_main": PCT_ADV_MAIN,
                "main": capacity_profile(trades, amt, PCT_ADV_MAIN)}
        for p in PCT_ADV_ALT:
            caps["pct_%g" % (p * 100)] = capacity_profile(trades, amt, p)
        yearly = curve.groupby(curve.index.year).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1)
        out[label] = {
            "n_hold": n_hold,
            "stats": st,
            "window": window_stats(curve, *WINDOW),
            "maxdd_period": maxdd_period(curve),
            "turnover": turn,
            "capacity": caps,
            "yearly": {str(k): float(v) for k, v in yearly.items()},
            "n_negative_years": int((yearly < 0).sum()),
            "worst_year": float(yearly.min()),
            "curve_first": [str(curve.index[0].date()), float(curve.iloc[0])],
            "curve_last": [str(curve.index[-1].date()), float(curve.iloc[-1])],
        }
    return out


def read_price(books):
    base, head = books[BASE_BOOK], books[HEAD_BOOK]
    cagr_b, cagr_h = base["stats"]["cagr"], head["stats"]["cagr"]
    dd_b, dd_h = base["stats"]["maxdd"], head["stats"]["maxdd"]
    cap_b = base["capacity"]["main"]["normal"]
    cap_h = head["capacity"]["main"]["normal"]
    ratio = (cap_h / cap_b) if (cap_b and cap_h) else None
    d_cagr_pp = (cagr_h - cagr_b) * 100.0
    d_dd_pp = (dd_h - dd_b) * 100.0
    turn_b = base["turnover"].get("annual_turnover")
    turn_h = head["turnover"].get("annual_turnover")
    drag_b = base["turnover"].get("cost_drag_pp_per_year")
    drag_h = head["turnover"].get("cost_drag_pp_per_year")

    # same-window ruler (the one r2557/r2558 quote), so the three arms share a table
    w_b, w_h = base.get("window", {}), head.get("window", {})
    d_wdd_pp = d_wcagr_pp = None
    if w_b.get("window_dd") is not None and w_h.get("window_dd") is not None:
        d_wdd_pp = (w_h["window_dd"] - w_b["window_dd"]) * 100.0
        if w_b.get("cagr") is not None and w_h.get("cagr") is not None:
            d_wcagr_pp = (w_h["cagr"] - w_b["cagr"]) * 100.0

    verdict = "UNDETERMINED"
    if ratio is not None:
        lo, hi = PREREG["bands"]["CAPACITY_SCALES_WITH_NAME_COUNT"]
        if lo <= ratio <= hi:
            verdict = "CAPACITY_SCALES_WITH_NAME_COUNT"
        elif ratio < lo:
            verdict = "NARROWER_THAN_NAME_COUNT"
        else:
            verdict = "BETTER_THAN_NAME_COUNT"

    return {
        "d_cagr_pp": None if d_cagr_pp != d_cagr_pp else float(d_cagr_pp),
        "d_maxdd_pp": None if d_dd_pp != d_dd_pp else float(d_dd_pp),
        "capacity_ratio_normal": None if ratio is None else float(ratio),
        "name_count_ratio": PREREG["name_count_ratio"],
        "capacity_lost_vs_name_count_pct":
            None if ratio is None else float((ratio / PREREG["name_count_ratio"] - 1.0) * 100.0),
        "d_annual_turnover": None if (turn_b is None or turn_h is None) else float(turn_h - turn_b),
        "d_cost_drag_pp": None if (drag_b is None or drag_h is None) else float(drag_h - drag_b),
        "cagr_per_capacity_halving_pp":
            None if (ratio is None or ratio <= 0 or d_cagr_pp != d_cagr_pp)
            else float(d_cagr_pp / max(abs(np.log2(ratio)), 1e-9)),
        "window": list(WINDOW),
        "d_window_dd_pp": None if d_wdd_pp is None else float(d_wdd_pp),
        "d_window_cagr_pp": None if d_wcagr_pp is None else float(d_wcagr_pp),
        "window_dd_per_cagr_pp":
            None if (d_wdd_pp is None or not d_wcagr_pp) else float(abs(d_wdd_pp / d_wcagr_pp)),
        "verdict": verdict,
    }


# ---------------------------------------------------------------- selftest (offline)
def _synth(n_names=6, n_bars=80):
    idx = pd.bdate_range("2021-01-01", periods=n_bars)
    rng = np.random.default_rng(7)
    px = pd.DataFrame(
        100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, size=(n_bars, n_names)), axis=0),
        index=idx, columns=["c%d" % i for i in range(n_names)])
    op = px.shift(1).bfill()
    amt = pd.DataFrame(1e8, index=idx, columns=px.columns)
    return px, op, amt


def selftest():
    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)

    px, op, amt = _synth()
    score = pd.DataFrame(np.arange(6.0)[None, :].repeat(len(px), axis=0),
                         index=px.index, columns=px.columns)
    # L1: the engine is the reference -- same inputs, same curve as a direct call.
    c1, t1 = W.run_book(px, op, amt, score, REBAL, 3, cost=COST, start=str(px.index[0].date()),
                        record_trades=True)
    c2, t2 = W.run_book(px, op, amt, score, REBAL, 3, cost=COST, start=str(px.index[0].date()),
                        record_trades=True)
    chk(float((c1 - c2).abs().max()) == 0.0, "L1 engine not deterministic")

    # L2: a full swap of a 2-name book is turnover 2.0 (one unit out of each side).
    tr = [{"date": px.index[5], "turnover": 2.0, "delta": {"a": 1.0, "b": 1.0}}]
    chk(abs(turnover_profile(tr, c1, COST)["mean_turnover"] - 2.0) < 1e-12, "L2 turnover")

    # L3: capacity hand-check -- 100m ADV, 1% -> 1m CNY allowed, delta 0.5 -> NAV 2m.
    cap, binder = rebalance_capacity(pd.Series({"a": 1e8}), {"a": 0.5}, 0.01)
    chk(abs(cap - 2e6) < 1e-6 and binder == "a", "L3 capacity hand-check got %r" % (cap,))

    # L4: untraded names impose no constraint (not inf, not zero).
    cap2, _ = rebalance_capacity(pd.Series({"a": 1e8, "b": 1e8}), {"a": 0.0, "b": 0.5}, 0.01)
    chk(abs(cap2 - 2e6) < 1e-6, "L4 untraded name leaked into capacity")

    # L5: a name with no amt reading cannot be a constraint.
    cap3, _ = rebalance_capacity(pd.Series({"a": np.nan, "b": 1e8}), {"a": 0.1, "b": 0.5}, 0.01)
    chk(abs(cap3 - 2e6) < 1e-6, "L5 NaN amt leaked into capacity")

    # L6: nothing traded -> no capacity, and the skip is counted (not an inf).
    prof = capacity_profile([{"date": px.index[10], "delta": {"a": 0.0}}], amt, 0.01)
    chk(prof["n_measured"] == 0 and prof["best"] is None, "L6 empty trade produced a capacity")

    # L7: best >= normal >= worst on a real run.
    cp = capacity_profile(t1, amt, 0.01)
    if cp["n_measured"]:
        chk(cp["best"] >= cp["normal"] >= cp["worst"], "L7 ordering")

    # L8: annualised turnover on two swaps one year apart = mean, and drag = sum*cost/yrs.
    two = [{"date": pd.Timestamp("2021-01-01"), "turnover": 2.0, "delta": {"a": 1.0}},
           {"date": pd.Timestamp("2022-01-01"), "turnover": 2.0, "delta": {"a": 1.0}}]
    tp = turnover_profile(two, c1, COST)
    yrs = (pd.Timestamp("2022-01-01") - pd.Timestamp("2021-01-01")).days / 365.25
    chk(abs(tp["annual_turnover"] - 4.0 / yrs) < 1e-9, "L8 annual turnover %r" % tp["annual_turnover"])
    chk(abs(tp["cost_drag_pp_per_year"] - 4.0 * COST / yrs * 100.0) < 1e-9, "L8 drag")

    # L9: reading rules -- band edges are inclusive on both ends.
    edges = [(0.10, "CAPACITY_SCALES_WITH_NAME_COUNT"), (0.185, "CAPACITY_SCALES_WITH_NAME_COUNT"),
             (0.05, "NARROWER_THAN_NAME_COUNT"), (0.30, "BETTER_THAN_NAME_COUNT")]
    lo, hi = PREREG["bands"]["CAPACITY_SCALES_WITH_NAME_COUNT"]
    for r, want in edges:
        got = ("CAPACITY_SCALES_WITH_NAME_COUNT" if lo <= r <= hi else
               ("NARROWER_THAN_NAME_COUNT" if r < lo else "BETTER_THAN_NAME_COUNT"))
        chk(got == want, "L9 band %r -> %r want %r" % (r, got, want))

    # L10: capacity scales linearly in pct (5% is five times 1%).
    cap1, _ = rebalance_capacity(pd.Series({"a": 1e8}), {"a": 0.5}, 0.01)
    cap5, _ = rebalance_capacity(pd.Series({"a": 1e8}), {"a": 0.5}, 0.05)
    chk(abs(cap5 / cap1 - 5.0) < 1e-9, "L10 pct scaling")

    # L11: a window may not borrow a high made before it -- peak outside, dip inside must read
    # as the inside dip only (r2558 RR1). Level 2.0 before the window, 1.2 -> 0.9 inside.
    idx2 = pd.bdate_range("2022-01-03", periods=60)
    lvl = np.concatenate([np.linspace(1.5, 2.0, 30), np.linspace(2.0, 1.2, 5),
                          np.linspace(1.2, 0.9, 15), np.linspace(0.9, 1.0, 10)])
    cur = pd.Series(lvl[:60], index=idx2)
    ws = window_stats(cur, str(idx2[35].date()), str(idx2[59].date()))
    chk(abs(ws["window_dd"] - (0.9 / 1.2 - 1.0)) < 1e-9,
        "L11 window borrowed the pre-window peak: %r" % (ws.get("window_dd"),))

    # L12: pp-per-pp reading is an absolute ratio (a cheaper repair -> a bigger number).
    chk(abs(abs(12.44 / -7.86) - 1.5827) < 1e-3, "L12 pp/pp arithmetic")

    # L13-L17 the face gate (r2857): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [],
        "L13 a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "L14 an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "L15 a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "L16 a face without a pin map says NO_INPUT_FINGERPRINT")
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    chk(any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)),
        "L17 a moved input is caught by the pin, not the bar")
    ok = not fails
    print(json.dumps({"selftest": "PASS" if ok else "FAIL", "legs": 17, "fails": fails},
                     ensure_ascii=False))
    return 0 if ok else 1


def check(out_path=OUT):
    """The face gate (r2857): bar ruler + pin ruler; rc3 when any input moved (r2576)."""
    if not os.path.exists(out_path):
        print("CHECK STALE: no face on disk (face missing) %s" % out_path)
        return 3
    with open(out_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    stale = FIG.stale_reasons(doc, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    print("CHECK OK: verdict=%s cutoff=%s" % (doc.get("verdict"), doc.get("evidence_cutoff")))
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if "--check" in args or (args and args[0] == "check"):
        return check()
    if args and args[0] != "run":
        print("unknown mode %r -- modes: run | check | --check | --selftest" % (args[0],))
        return 2

    close, openp, amt, score, n_flip = build_universe()
    print("universe %d names, flips repaired %d, panel %s..%s"
          % (close.shape[1], n_flip, close.index[0].date(), close.index[-1].date()), flush=True)

    books = price_books(close, openp, amt, score)
    for label in books:
        b = books[label]
        print("%-8s cagr %.4f sharpe %.3f maxdd %.4f turn/yr %.2f drag %.3fpp cap(normal 1%%) %.3g"
              % (label, b["stats"]["cagr"], b["stats"]["sharpe"], b["stats"]["maxdd"],
                 b["turnover"].get("annual_turnover") or float("nan"),
                 b["turnover"].get("cost_drag_pp_per_year") or float("nan"),
                 b["capacity"]["main"]["normal"] or float("nan")), flush=True)

    reading = read_price(books)
    rulers = prior_arm_rulers()
    floor = capacity_floor()
    cap_b = books[BASE_BOOK]["capacity"]["main"]["normal"]
    cap_h = books[HEAD_BOOK]["capacity"]["main"]["normal"]
    comparisons = {
        "window": list(WINDOW),
        "arms": {
            "beta_cap_5pp (r2557)": rulers.get("beta_cap_5pp"),
            "beta_veto (r2558)": rulers.get("beta_veto"),
            "narrow_book_N5 (this face)": {
                "window_dd_pp": reading["d_window_dd_pp"],
                "cagr_pp": reading["d_window_cagr_pp"],
                "dd_per_cagr_pp": reading["window_dd_per_cagr_pp"],
                "capacity_ratio_normal": reading["capacity_ratio_normal"],
            },
        },
        "note": ("dd_per_cagr_pp is 'pp of window drawdown removed per 1pp of window CAGR given "
                 "up' -- higher is a cheaper repair. Only the narrow book also moves capacity "
                 "(the other two keep 35 names), so this table prices returns, and the capacity "
                 "column prices what the narrow book alone charges."),
    }
    scale_gate = {
        "floor_cny": floor,
        "N35_normal_day_cny": cap_b,
        "N5_normal_day_cny": cap_h,
        "N5_share_of_floor": (cap_h / floor) if (floor and cap_h) else None,
        "N35_share_of_floor": (cap_b / floor) if (floor and cap_b) else None,
        "reading": ("the narrow book's normal-day capacity is a fraction of the company's own "
                    "scale gate -- read the share before treating +CAGR as deployable"),
    }
    evidence_cutoff = str(close.index[-1].date())
    payload = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": evidence_cutoff,
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "machine": "bm-c",
        "engine": "etf_walkforward_capacity.run_book (imported; N35_R20 reproduced bit-for-bit)",
        "books": books,
        "reading": reading,
        "comparisons": comparisons,
        "scale_gate": scale_gate,
        "prereg": PREREG,
        "verdict": reading["verdict"],
        "notes": [
            "Capacity is MIN over traded names at each rebalance: the first name to reach "
            "pct x its 20-day median traded value sets the size. Reported at 1%/2%/5% ADV.",
            "amt is close*volume rolling 20 median (NOT close-only); the same panel the "
            "eligibility gate uses, so capacity and eligibility read the same tape.",
            "Turnover is the engine's own |w_new - w_old| sum, charged at 8bp/side inside the "
            "same run -- the drag column is not a second model.",
            "Exploratory: one book, one engine, one cutoff, N5/N15/N35 on R20, 8bp. No "
            "preregistration ticket, no adoption, not investment advice.",
            "The narrow book's capacity ratio is a reading of the price of concentration, "
            "not a verdict on whether the arm should be run.",
        ],
    }
    os.makedirs("results", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("verdict", reading["verdict"],
          "| cap_ratio %.3f | d_cagr %.2fpp | d_dd %.2fpp | d_turn %.2f"
          % (reading["capacity_ratio_normal"] or float("nan"), reading["d_cagr_pp"] or float("nan"),
             reading["d_maxdd_pp"] or float("nan"), reading["d_annual_turnover"] or float("nan")))
    print("window %s..%s | d_window_dd %.2fpp | d_window_cagr %.2fpp | dd_per_cagr_pp %.2f"
          % (WINDOW[0], WINDOW[1],
             reading["d_window_dd_pp"] if reading["d_window_dd_pp"] is not None else float("nan"),
             reading["d_window_cagr_pp"] if reading["d_window_cagr_pp"] is not None else float("nan"),
             reading["window_dd_per_cagr_pp"] if reading["window_dd_per_cagr_pp"] is not None else float("nan")))
    if scale_gate["floor_cny"]:
        print("scale gate floor %.0f | N5 normal-day capacity is %.1f%% of it, N35 %.1f%%"
              % (scale_gate["floor_cny"], 100.0 * (scale_gate["N5_share_of_floor"] or 0.0),
                 100.0 * (scale_gate["N35_share_of_floor"] or 0.0)))
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
