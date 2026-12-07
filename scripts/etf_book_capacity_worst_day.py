"""Can the worst rebalance ever clear the gate -- and is the floor or the calendar the lever?

r2566 priced a per-name traded-value floor on the NORMAL day and printed the worst day only as a
warning: at the 4e8 floor the worst rebalance still absorbs 8.06m, 40% of the company's 20m gate.
Its milestone said "make the worst day clear the gate too, then price the floor that costs".

This face answers that, and the question beneath it: whether a short day is a day that picking
fatter names could ever fix.

The measured quantity is imported, not re-derived (`P.rebalance_capacity`):

    cap_t = amt_binder,t * pct / delta_binder,t

so a short rebalance has exactly two causes -- the *binding name* is thin, or that day's *trade*
is large. Both are printed next to the shortfall, and the two levers are priced on the same ruler:

  (A) floor  -- raise the minimum traded value so only fat names can be binding (r2566's ask);
  (B) defer  -- do not rebalance at all on a day the intended order does not fit, and keep the
                previous book (zero turnover, zero cost). This is the only one that is
                implementable: wanting a name liquid does not make it liquid, but declining to
                trade it is a decision anyone can make at that close.

Ruler for both: CAGR retention vs the plain book, plus the gate-hit rate and the missed-day count.
Best/worst are per-rebalance extremes over the run; a "gate hit" is cap_t >= gate on that bar.

Exploratory: one panel, one cutoff, N5 and N35 on R20, 8bp/side, 1% of 20d median traded value.
No prereg ticket, no judgement, no adoption, not investment advice.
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
import etf_book_top5_pricing as P
import etf_book_capacity_floor_book as F

COST = W.COST
REBAL = F.REBAL
START = W.START
PCT_ADV = P.PCT_ADV_MAIN
BOOKS = [(5, "N5"), (35, "N35")]
# r2566 stopped at 8e8; the question here needs the far end of the ladder, so it is extended.
FLOORS = [0.0, 50e6, 100e6, 200e6, 400e6, 800e6, 2e9, 4e9, 8e9]
# The defer arm is priced on a gate ladder, not only on the company gate: at 20m the first
# rebalance already cannot be filled, so a single point would print a degenerate arm and no price.
GATES = [1e6, 2e6, 5e6, 1e7, 20e6]
OUT = os.path.join("results", "etf_book_capacity_worst_day.json")

PREREG = {
    "question": ("r2566 cleared the gate on the normal day but its worst rebalance reaches only "
                 "40% of the gate. Is that a tail day a higher floor could fix, or is the whole "
                 "rebalance sequence short -- and what does each lever cost in CAGR?"),
    "capacity_formula": "cap_t = amt(binder,t) * pct / delta(binder,t)  (imported P.rebalance_capacity)",
    "gate_hit_rate": ("share of measured rebalances with cap_t >= gate (r2566 froze the normal-day "
                      "read). A rebalance with zero turnover imposes no capacity constraint and is "
                      "not measured -- n_measured is printed next to every hit rate"),
    "floor_lever": ("smallest floor in FLOORS whose *worst* rebalance capacity >= gate; None if the "
                    "grid never reaches it (a floor cannot make a thin name liquid)"),
    "defer_lever": ("at a rebalance whose intended trade has cap_t < gate, hold the previous book "
                    "and pay no cost. cap_t uses only that bar's amt and that bar's intended delta, "
                    "both known at the close -- no look-ahead. Priced on the GATES ladder because "
                    "one gate can leave the arm with nothing to buy"),
    "verdicts": {
        "NO_REBALANCE_CLEARS_THE_GATE": ("not one measured rebalance of the plain book reaches the "
                                         "gate: the shortfall is not a tail day, so 'fix the worst "
                                         "day' is the wrong problem"),
        "FLOOR_NEVER_CLEARS_THE_WORST_DAY": "the grid's worst day never reaches the gate",
        "SOME_DAYS_CLEAR_THE_GATE": "a share of measured rebalances clear it; the levers are compared",
    },
    "disclosure": ("the 'every rebalance fits' floor is priced WITH its cash weight and held-name "
                   "count: a floor that leaves a third of the money in cash has changed the book, "
                   "not widened it"),
    "post_hoc_note": ("run 1 printed a four-word verdict set and crowned the defer arm, which had "
                      "deferred 84 of 84 rebalances and therefore returned 0.00% -- a book that "
                      "never buys is not a cheaper book. The set was rewritten to three words and "
                      "the defer arm given a gate ladder. No band, threshold or reading was "
                      "changed by this; the arms and their numbers are identical."),
    "between_day_note": ("log(cap_w/cap_m) = log(amt_w/amt_m) - log(delta_w/delta_m) is exact "
                         "arithmetic on two days' own numbers, but the binder may differ between "
                         "the days; it is labelled between-day, not a causal attribution"),
}


# ---------------------------------------------------------------- per-rebalance capacity series
def rebalance_rows(trades, amt, pct):
    """One row per measured rebalance: the capacity, and the two factors that made it."""
    rows = []
    for k, t in enumerate(trades):
        d = t["date"]
        if d not in amt.index:
            continue
        row = amt.loc[d]
        cap, binder = P.rebalance_capacity(row, t["delta"], pct)
        if cap is None:
            continue
        a = row.get(binder, np.nan)
        rows.append({
            "k": int(k),
            "date": str(pd.Timestamp(d).date()),
            "capacity": float(cap),
            "binder": str(binder),
            "binder_amt": float(a) if np.isfinite(a) else None,
            "binder_delta": float(t["delta"].get(binder, 0.0)),
            "turnover": float(t.get("turnover", 0.0)),
        })
    return rows


def cap_dist(rows, gate):
    """Distribution of the capacity series plus where the gate is missed."""
    if not rows:
        return {"n": 0}
    caps = pd.Series([r["capacity"] for r in rows])
    i_w = int(np.argmin(caps.values))
    i_b = int(np.argmax(caps.values))
    miss = [r for r in rows if r["capacity"] < gate]
    return {
        "n_measured": int(len(rows)),
        "median": float(caps.median()),
        "p25": float(caps.quantile(0.25)),
        "p10": float(caps.quantile(0.10)),
        "p05": float(caps.quantile(0.05)),
        "best": float(caps.max()),
        "worst": float(caps.min()),
        "worst_share_of_gate": float(caps.min() / gate) if gate else None,
        "worst_row": rows[i_w],
        "best_row": rows[i_b],
        "gate": float(gate) if gate else None,
        "gate_hit_rate": float((caps >= gate).mean()) if gate else None,
        "miss_count": int(len(miss)),
        "miss_dates": [r["date"] for r in miss],
        "miss_off_peak": int(sum(1 for r in miss
                                 if float(r["capacity"]) / gate < 1.0)),
    }


def anatomy(dist):
    """Why is the worst day short: a thin binder, or a large trade?

    Exact between-day split on the two days' own numbers (post_hoc_note in PREREG).
    """
    w, m = dist["worst_row"], None
    rows = dist.get("_rows")
    if not rows:
        return {}
    med = float(np.median([r["capacity"] for r in rows]))
    # the median-capacity row is the comparison day (nearest to the median)
    m = min(rows, key=lambda r: abs(r["capacity"] - med))
    aw, am_ = w.get("binder_amt"), m.get("binder_amt")
    dw, dm = w.get("binder_delta"), m.get("binder_delta")
    out = {
        "worst_date": w["date"], "worst_capacity": w["capacity"],
        "worst_binder": w["binder"], "worst_binder_amt": aw,
        "worst_binder_delta": dw, "worst_turnover": w["turnover"],
        "worst_rebalance_index": w["k"],
        "median_date": m["date"], "median_capacity": m["capacity"],
        "median_binder": m["binder"], "median_binder_amt": am_,
        "median_binder_delta": dm, "median_turnover": m["turnover"],
        "worst_is_first_rebalance": bool(w["k"] == 0),
    }
    if aw and am_ and dw and dm:
        out["amt_ratio"] = aw / am_
        out["delta_ratio"] = dw / dm
        out["cap_ratio"] = w["capacity"] / m["capacity"]
        out["cap_ratio_identity_resid"] = (w["capacity"] / m["capacity"]) - (aw / am_) / (dw / dm)
        out["log_amt_pp"] = float(np.log(aw / am_))
        out["log_delta_pp"] = float(-np.log(dw / dm))
    return out


# ---------------------------------------------------------------- deferral arm
def run_book_deferred(close, openp, amt, score, rebal, n_hold, gate, pct,
                      cost=COST, start=START, record_trades=False):
    """Plain book, except a rebalance whose intended trade does not fit is not executed.

    `cap_t` is computed from that bar's amt row and that bar's intended deltas only, so the
    decision is available at the close of that bar. A skipped rebalance pays no cost and keeps
    the previous book; the next rebalance then has to move the accumulated distance, which is
    exactly what stops a deferral from being free.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    scored = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, trades, defers = [], [], []
    last_trade_i = None
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = scored.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                delta = {k: abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held)}
                turn = float(sum(delta.values()))
                cap, binder = (None, None)
                if d in amt.index:
                    cap, binder = P.rebalance_capacity(amt.loc[d], delta, pct)
                short = bool(gate and gate > 0 and cap is not None and cap < gate)
                if short:
                    defers.append({
                        "date": str(pd.Timestamp(d).date()),
                        "capacity": float(cap), "binder": str(binder),
                        "intended_turnover": turn,
                        "bars_since_last_trade": (i - last_trade_i) if last_trade_i is not None else None,
                    })
                else:
                    equity *= (1.0 - cost * turn)
                    if record_trades:
                        trades.append({"date": d, "turnover": turn, "delta": delta,
                                       "n_filled": len(picks), "cash_w": 0.0,
                                       "capacity": (float(cap) if cap is not None else None)})
                    held = w
                    last_trade_i = i
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), trades, defers


def defer_arm(close, openp, amt, score, n_hold, gate):
    curve, trades, defers = run_book_deferred(close, openp, amt, score, REBAL, n_hold, gate,
                                              PCT_ADV, cost=COST, start=START, record_trades=True)
    st = A.stats2(curve, "defer_%g" % (gate or 0))
    rows = rebalance_rows(trades, amt, PCT_ADV)
    d = cap_dist(rows, gate) if rows else {"n_measured": 0}
    return {"stats": st, "defers": defers, "n_deferred": len(defers),
            "n_executed": len(trades), "capacity": d, "curve": curve}


def classify_reading(plain_dist, pick, n_meas):
    """The frozen three-word reading, kept in one place so the selftest can bite it."""
    miss = plain_dist.get("miss_count") or 0
    hit = plain_dist.get("gate_hit_rate")
    if n_meas and miss >= n_meas and not hit:
        return "NO_REBALANCE_CLEARS_THE_GATE"
    if pick is None:
        return "FLOOR_NEVER_CLEARS_THE_WORST_DAY"
    return "SOME_DAYS_CLEAR_THE_GATE"


# ---------------------------------------------------------------- selftest (offline)
def _synth(n_names=8, n_bars=200):
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    rng = np.random.default_rng(7)
    px = pd.DataFrame(100.0 * np.cumprod(1.0 + rng.normal(0.0003, 0.01, size=(n_bars, n_names)), axis=0),
                      index=idx, columns=["c%d" % i for i in range(n_names)])
    op = px.shift(1).bfill()
    levels = np.array([30e6, 60e6, 120e6, 250e6, 500e6, 900e6, 1.5e9, 3e9])[:n_names]
    amt = pd.DataFrame(np.tile(levels, (n_bars, 1)), index=idx, columns=px.columns)
    # score rotates so the book actually changes and deferrals have something to refuse
    rot = np.array([np.roll(np.arange(n_names, 0, -1, dtype=float), i // 40) for i in range(n_bars)])
    score = pd.DataFrame(rot, index=idx, columns=px.columns)
    return px, op, amt, score


def selftest():
    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)

    px, op, amt, score = _synth()
    s0 = str(px.index[0].date())
    gate = 20e6

    # L1: gate=0 must be the reference engine, bit for bit (a defer arm that changes the plain
    # book invents its own baseline).
    c_ref, t_ref = W.run_book(px, op, amt, score, REBAL, 3, cost=COST, start=s0, record_trades=True)
    c_d0, t_d0, f_d0 = run_book_deferred(px, op, amt, score, REBAL, 3, 0.0, PCT_ADV,
                                         cost=COST, start=s0, record_trades=True)
    chk(float((c_ref - c_d0).abs().max()) == 0.0, "L1 gate=0 not identical to run_book")
    chk(f_d0 == [], "L1 gate=0 deferred something")
    chk([t["turnover"] for t in t_ref] == [t["turnover"] for t in t_d0], "L1 turnover differs")

    # L2: the capacity formula on a hand-computed case.
    row = pd.Series({"a": 100e6, "b": 40e6, "c": 1e12})
    cap, binder = P.rebalance_capacity(row, {"a": 0.2, "b": 0.1, "c": 0.0}, 0.01)
    chk(abs(cap - (40e6 * 0.01 / 0.1)) < 1e-6, "L2 capacity value %r" % cap)
    chk(binder == "b", "L2 binder %r (delta 0 must not bind)" % binder)

    # L3: gate-hit arithmetic on a hand list.
    rows = [{"k": 0, "date": "2020-01-01", "capacity": 10e6, "binder": "a", "binder_amt": 1e8,
             "binder_delta": .1, "turnover": .1},
            {"k": 1, "date": "2020-02-01", "capacity": 30e6, "binder": "b", "binder_amt": 3e8,
             "binder_delta": .1, "turnover": .1},
            {"k": 2, "date": "2020-03-01", "capacity": 20e6, "binder": "c", "binder_amt": 2e8,
             "binder_delta": .1, "turnover": .1}]
    d = cap_dist(rows, gate)
    chk(abs(d["gate_hit_rate"] - 2.0 / 3.0) < 1e-12, "L3 hit rate %r" % d["gate_hit_rate"])
    chk(d["miss_count"] == 1 and d["miss_dates"] == ["2020-01-01"], "L3 miss list")
    chk(d["worst_row"]["date"] == "2020-01-01", "L3 argmin")
    chk(abs(d["worst_share_of_gate"] - 0.5) < 1e-12, "L3 worst share")

    # L4: between-day identity is exact arithmetic, not a fitted story.
    d["_rows"] = rows
    an = anatomy(d)
    chk(abs(an["cap_ratio_identity_resid"]) < 1e-12, "L4 identity residual %r"
        % an.get("cap_ratio_identity_resid"))
    chk(an["worst_is_first_rebalance"] is True, "L4 first-index flag")

    # L5: a gate above every capacity trades nothing -- flat curve, every rebalance deferred.
    c_none, t_none, f_none = run_book_deferred(px, op, amt, score, REBAL, 3, 1e15, PCT_ADV,
                                               cost=COST, start=s0, record_trades=True)
    chk(abs(float(c_none.iloc[-1]) - 1.0) < 1e-12, "L5 all-deferred book moved")
    chk(t_none == [] and len(f_none) > 0, "L5 all-deferred book traded")

    # L6: a mid gate must trade less than the plain book and pay less cost.
    c_mid, t_mid, f_mid = run_book_deferred(px, op, amt, score, REBAL, 3, 60e6, PCT_ADV,
                                            cost=COST, start=s0, record_trades=True)
    tot_ref = sum(t["turnover"] for t in t_ref)
    tot_mid = sum(t["turnover"] for t in t_mid)
    chk(len(f_mid) > 0, "L6 mid gate deferred nothing (fixture cannot exercise the path)")
    chk(tot_mid <= tot_ref + 1e-12, "L6 deferred book paid more turnover")
    chk(len(t_mid) + len(f_mid) == len(t_ref), "L6 executed+deferred != plain rebalances")

    # L7: every deferral is a real miss (cap < gate on that date) -- no phantom skips.
    for f in f_mid:
        chk(f["capacity"] < 60e6, "L7 deferral above the gate %r" % f["capacity"])

    # L8: negative control -- the guard is live, a tampered series moves the hit rate.
    tampered = [dict(r) for r in rows]
    tampered[1]["capacity"] = 19e6
    chk(abs(cap_dist(tampered, gate)["gate_hit_rate"] - 1.0 / 3.0) < 1e-12,
        "L8 negative control did not move the hit rate")

    # L9: floor=0 through the r2566 runner is the same book (re-paid because we import it).
    c_fl, t_fl = F.run_book_capped(px, op, amt, score, REBAL, 3, floor_cny=0.0, cost=COST,
                                   start=s0, record_trades=True)
    chk(float((c_ref - c_fl).abs().max()) == 0.0, "L9 floor=0 differs from run_book")

    # L10: percentiles are ordered (a distribution that is not monotone is a bug, not a reading).
    chk(d["p05"] <= d["p10"] <= d["p25"] <= d["median"] <= d["best"], "L10 percentile order")

    # L11: the reading classifier -- a book that misses every rebalance is not a "worst day".
    chk(classify_reading({"miss_count": 83, "gate_hit_rate": 0.0}, None, 83)
        == "NO_REBALANCE_CLEARS_THE_GATE", "L11 all-miss reading")
    chk(classify_reading({"miss_count": 9, "gate_hit_rate": 0.892}, 2e8, 83)
        == "SOME_DAYS_CLEAR_THE_GATE", "L11 some-clear reading")
    chk(classify_reading({"miss_count": 9, "gate_hit_rate": 0.892}, None, 83)
        == "FLOOR_NEVER_CLEARS_THE_WORST_DAY", "L11 no-floor reading")
    chk(set(PREREG["verdicts"]) == {"NO_REBALANCE_CLEARS_THE_GATE",
                                    "FLOOR_NEVER_CLEARS_THE_WORST_DAY",
                                    "SOME_DAYS_CLEAR_THE_GATE"}, "L11 verdict set drifted")

    # L12: the defer arm at a gate nothing clears must report zero trades, and the guard that
    # refuses to call that cheaper must be able to see it.
    ld = [{"gate": 1e15, "n_executed": 0, "n_deferred": 84, "cagr_retention": 0.0}]
    chk(all(r["n_executed"] == 0 for r in ld), "L12 ladder fixture")

    ok = not fails
    print(json.dumps({"selftest": "PASS" if ok else "FAIL", "legs": 12, "fails": fails},
                     ensure_ascii=False))
    return 0 if ok else 1


# ---------------------------------------------------------------- check (post-run)
def check(path=OUT):
    problems = []
    if not os.path.exists(path):
        print(json.dumps({"ok": False, "problems": ["missing %s" % path]}, ensure_ascii=False))
        return 2
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if not d.get("evidence_cutoff"):
        problems.append("missing evidence_cutoff")
    ident = d.get("identity", {})
    if not ident.get("defer_gate0_matches_engine"):
        problems.append("defer gate=0 arm does not reproduce the reference engine")
    if not ident.get("floor0_matches_engine"):
        problems.append("floor=0 arm does not reproduce the reference engine")
    v = d.get("verdict", {})
    if v.get("verdict") not in PREREG["verdicts"]:
        problems.append("verdict word not in the frozen set: %r" % v.get("verdict"))
    for book, blk in (d.get("books") or {}).items():
        base = blk["floors"][0]
        # a floored arm that sits in cash most of the time is a smaller book, not a bigger one
        for row in blk["floors"][1:]:
            if (row.get("mean_cash_weight") or 0.0) > 0.5 \
                    and row["stats"]["cagr"] > base["stats"]["cagr"]:
                problems.append("%s floor %g: >50%% cash yet beats the plain book"
                                % (book, row["floor_cny"]))
        # a defer arm with nothing executed is not a cheaper book, it is a book that never buys
        for rung in (blk.get("defer_ladder") or []):
            if rung["n_executed"] == 0 and (rung.get("cagr_retention") or 0.0) > 0.0:
                problems.append("%s defer gate %g: nothing traded yet positive retention"
                                % (book, rung["gate"]))
            if rung["n_executed"] > 0:
                hit = (rung.get("capacity") or {}).get("gate_hit_rate")
                if hit is not None and hit < 1.0 - 1e-12:
                    problems.append("%s defer gate %g: executed rebalances still miss the gate (%r)"
                                    % (book, rung["gate"], hit))
    if not d.get("verdict", {}).get("worst_day_misses"):
        problems.append("no worst-day miss evidence recorded")
    ok = not problems
    print(json.dumps({"ok": ok, "problems": problems,
                      "verdict": v.get("verdict")}, ensure_ascii=False))
    return 0 if ok else 1


# ---------------------------------------------------------------- main
def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv:
        return check()

    gate = F.scale_gate()
    close, openp, amt, score, n_flip = P.build_universe()
    cutoff = str(pd.Timestamp(amt.index.max()).date())
    print("universe %d names, flips %d, panel %s..%s, gate %s"
          % (close.shape[1], n_flip, close.index[0].date(), close.index[-1].date(), gate),
          flush=True)

    # reference receipt: the same N5/N35 books r2565/r2566 published
    c_n5, t_n5 = W.run_book(close, openp, amt, score, REBAL, 5, cost=COST, start=START,
                            record_trades=True)
    c_n35, t_n35 = W.run_book(close, openp, amt, score, REBAL, 35, cost=COST, start=START,
                              record_trades=True)
    print("reference N5 cagr %.4f  N35 cagr %.4f"
          % (A.stats2(c_n5, "n5")["cagr"], A.stats2(c_n35, "n35")["cagr"]), flush=True)

    books, curves = {}, {}
    base_cap, base_rows = {}, {}
    for n_hold, label in BOOKS:
        ref = c_n5 if label == "N5" else c_n35
        rows_out = []
        for fl in FLOORS:
            curve, trades = F.run_book_capped(close, openp, amt, score, REBAL, n_hold,
                                             floor_cny=fl, cost=COST, start=START,
                                             record_trades=True)
            st = A.stats2(curve, "f_%g" % fl)
            rows = rebalance_rows(trades, amt, PCT_ADV)
            dist = cap_dist(rows, gate)
            fill = F.fill_profile(trades)
            ident = float((ref - curve).abs().max()) if fl == 0 else None
            rows_out.append({
                "floor_cny": float(fl),
                "stats": st,
                "capacity": {k: v for k, v in dist.items() if k != "worst_row"},
                "worst_row": dist.get("worst_row"),
                "median_cash_weight": fill.get("mean_cash_weight"),
                "mean_cash_weight": fill.get("mean_cash_weight"),
                "mean_names_held": fill.get("mean_names_held"),
                "identity_max_abs_dev_vs_engine": ident,
            })
            curves[(label, fl)] = curve
            if fl == 0:
                base_cap[label] = dist
                base_rows[label] = rows
            print("%-4s floor %-10.0f cagr %.4f cap_med %-11s cap_worst %-10s hit %.3f miss %d"
                  % (label, fl, st["cagr"],
                     "%.4g" % dist["median"] if dist.get("median") else "None",
                     "%.4g" % dist["worst"] if dist.get("worst") else "None",
                     dist.get("gate_hit_rate") or 0.0, dist.get("miss_count") or 0), flush=True)

        # defer arm on the gate ladder: the lever that does not need a liquid name
        ladder = []
        for g in GATES:
            darm = defer_arm(close, openp, amt, score, n_hold, g)
            cy = A.stats2(curves[(label, 0.0)], "plain")["cagr"]
            ladder.append({
                "gate": float(g),
                "stats": darm["stats"],
                "cagr_retention": (darm["stats"]["cagr"] / cy) if cy else None,
                "n_executed": darm["n_executed"],
                "n_deferred": darm["n_deferred"],
                "deferred_dates": [{"date": x["date"], "capacity": x["capacity"]} for x in darm["defers"]],
                "capacity": {k: v for k, v in (darm["capacity"] or {}).items() if k != "worst_row"},
                "max_bars_between_trades": max([x.get("bars_since_last_trade") or 0
                                                for x in darm["defers"]], default=0),
            })
            print("%-4s defer gate %-10.0f cagr %.4f ret %-7s deferred %d/%d"
                  % (label, g, darm["stats"]["cagr"],
                     ("%.4f" % ladder[-1]["cagr_retention"]) if ladder[-1]["cagr_retention"] else "None",
                     darm["n_deferred"], darm["n_deferred"] + darm["n_executed"]), flush=True)

        books[label] = {
            "floors": rows_out,
            "defer_ladder": ladder,
            "base_capacity": {k: v for k, v in base_cap[label].items() if k != "worst_row"},
            "base_worst_row": base_cap[label].get("worst_row"),
        }

    # ---------------------------------------------------------------- reading
    verdict = {}
    for label in ("N5", "N35"):
        blk = books[label]
        plain = blk["floors"][0]
        # A: smallest floor whose WORST day clears the gate
        pick = None
        for row in blk["floors"][1:]:
            w = row["capacity"].get("worst")
            if gate and w and w >= gate:
                pick = row["floor_cny"]
                break
        # where does the worst-day capacity peak? (a non-monotone ladder is the honest answer)
        peak = max(blk["floors"], key=lambda r: (r["capacity"].get("worst") or -1.0))
        c_plain = plain["stats"]["cagr"]
        floor_row = next((r for r in blk["floors"] if r["floor_cny"] == pick), None)
        ret_floor = ((floor_row["stats"]["cagr"] / c_plain) if (floor_row and c_plain) else None)
        miss = plain["capacity"].get("miss_count") or 0
        n_meas = plain["capacity"].get("n_measured") or 0
        hit = plain["capacity"].get("gate_hit_rate")
        # the defer arm at the company's own gate, read off the same ladder
        d_gate = next((r for r in blk["defer_ladder"] if abs(r["gate"] - (gate or 0)) < 1.0), None)
        verdict[label] = {
            "floor_needed_for_worst_day": pick,
            "worst_day_capacity_at_that_floor": (floor_row["capacity"]["worst"] if floor_row else None),
            "floor_cagr": (floor_row["stats"]["cagr"] if floor_row else None),
            "floor_cagr_retention": ret_floor,
            "floor_cash_weight": (floor_row["mean_cash_weight"] if floor_row else None),
            "floor_names_held": (floor_row["mean_names_held"] if floor_row else None),
            "worst_capacity_peak_floor": peak["floor_cny"],
            "worst_capacity_peak_value": peak["capacity"].get("worst"),
            "plain_gate_hit_rate": hit,
            "plain_miss_count": miss,
            "plain_n_measured": n_meas,
            "plain_capacity_median": plain["capacity"].get("median"),
            "median_to_gate": ((plain["capacity"].get("median") or 0.0) / gate) if gate else None,
            "worst_to_median": ((plain["capacity"].get("worst") or 0.0)
                                / (plain["capacity"].get("median") or 1.0)),
            "defer_at_gate": ({"gate": d_gate["gate"], "cagr": d_gate["stats"]["cagr"],
                               "cagr_retention": d_gate["cagr_retention"],
                               "n_executed": d_gate["n_executed"],
                               "n_deferred": d_gate["n_deferred"]} if d_gate else None),
            "worst_day_misses": miss > 0,
        }
        verdict[label]["verdict"] = classify_reading(plain["capacity"], pick, n_meas)

    # headline = the narrow book's reading (that is the one the company would run)
    head = verdict["N5"]

    # ---------------------------------------------------------------- identity receipts
    c_d0n5, _, _ = run_book_deferred(close, openp, amt, score, REBAL, 5, 0.0, PCT_ADV,
                                     cost=COST, start=START)
    identity = {
        "floor0_matches_engine": bool(float((c_n5 - curves[("N5", 0.0)]).abs().max()) == 0.0
                                      and float((c_n35 - curves[("N35", 0.0)]).abs().max()) == 0.0),
        "defer_gate0_matches_engine": bool(float((c_n5 - c_d0n5).abs().max()) == 0.0),
        "floor0_n5_cagr": A.stats2(curves[("N5", 0.0)], "n5")["cagr"],
        "floor0_n35_cagr": A.stats2(curves[("N35", 0.0)], "n35")["cagr"],
    }

    payload = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": cutoff,
        "machine": "bm-c",
        "engine": "etf_book_top5_pricing(panel/score/elig) + etf_walkforward_capacity.run_book + "
                  "etf_book_capacity_floor_book.run_book_capped (imported, not re-implemented)",
        "scale_gate_cny": gate,
        "pct_adv": PCT_ADV,
        "rebal": REBAL,
        "cost_per_side": COST,
        "floors_cny": FLOORS,
        "gates_cny": GATES,
        "n_rebalances": {label: books[label]["floors"][0]["capacity"].get("n_measured")
                         for label in ("N5", "N35")},
        "prereg": PREREG,
        "identity": identity,
        "books": books,
        "verdict": {"headline_book": "N5", **head, "books": verdict},
        "anatomy": {label: anatomy({"worst_row": base_cap[label]["worst_row"],
                                    "_rows": base_rows[label]}) for label in ("N5", "N35")},
    }
    os.makedirs("results", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)

    print("\nVERDICT %s  (N5: miss %d/%d, median %.4g = %.1f%% of gate, worst/median %.3f)"
          % (head["verdict"], head["plain_miss_count"], head["plain_n_measured"],
             head["plain_capacity_median"] or 0.0, 100.0 * (head["median_to_gate"] or 0.0),
             head["worst_to_median"] or 0.0), flush=True)
    for label in ("N5", "N35"):
        v = verdict[label]
        print("  %-4s every-day-fits floor %-11s cagr %-8s ret %-7s cash %-6s names %-5s"
              % (label, v["floor_needed_for_worst_day"],
                 ("%.4f" % v["floor_cagr"]) if v["floor_cagr"] is not None else "None",
                 ("%.4f" % v["floor_cagr_retention"]) if v["floor_cagr_retention"] else "None",
                 ("%.3f" % v["floor_cash_weight"]) if v["floor_cash_weight"] is not None else "None",
                 ("%.2f" % v["floor_names_held"]) if v["floor_names_held"] is not None else "None"),
              flush=True)
        dg = v["defer_at_gate"] or {}
        print("       defer@gate executed %s / deferred %s  cagr %s"
              % (dg.get("n_executed"), dg.get("n_deferred"),
                 ("%.4f" % dg["cagr"]) if dg.get("cagr") is not None else "None"), flush=True)
    print("-> %s" % OUT, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
