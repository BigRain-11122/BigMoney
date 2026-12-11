"""What does it cost to be the book the published curve describes?

`etf_book_rebalance_convention_bias` measured a 0.16pp/yr gap between the
published curve (weights re-anchored to the decision targets on every bar) and
a real book (weights drift until the next 20-day decision), gross of cost. Its
card said the quiet part out loud: *"cost under drift is not repriced here"*.

That is the gap this face closes. Three arms, one decision table, one cost rate
(10bp per side, the production candidate's own), and every arm pays for the
trades it actually needs:

  published_engine   constant weights, charged target-to-target at each decision
                     (this IS the engine; the replay is asserted against it)
  const_daily_anchor constant weights, charged every bar for the drift it undoes
                     -- i.e. what it would cost to really hold the published book
  real_book          drifting weights, charged at each decision for the drift it
                     undoes plus the change of target

The interesting number is not "which arm wins" but "how far is the published
net CAGR from what an account would experience". A constant-weight portfolio
requires a trade every single bar to stay constant; nobody performs that, so
the published curve is a mathematical object, and this face prices the distance.

Pre-declared verdict rule (file head, never edited after the first run):
    gap_pp = cagr(published_engine_net) - cagr(real_book_net)
    |gap_pp| < 0.10  -> COSTS_WASH_OUT_THE_CONVENTION     (< 20k CNY/yr at 20M)
    gap_pp >= 0.10   -> PUBLISHED_STILL_OPTIMISTIC_AFTER_COSTS
    gap_pp <= -0.10  -> REAL_BOOK_BEATS_PUBLISHED_NET

Self-checks that make the replay trustworthy:
  * cost=0 constant-weight replay == the engine's own zero-cost curve, pointwise
  * cost>0 constant-weight replay == the engine's own net curve, pointwise
    (two different charge sites -- if either drifts, the arm is a lookalike)
  * one-name book: drift-back turnover is exactly 0 (a 100% slice cannot drift)
  * two-name 50/50 with known prices: drift-back turnover equals the closed form
  * the daily-anchor turnover of a static book equals the drift it undid

usage:
    python scripts/etf_book_rebalance_cost_price.py run
    python scripts/etf_book_rebalance_cost_price.py check
    python scripts/etf_book_rebalance_cost_price.py --selftest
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

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "results", "etf_book_rebalance_cost_price.json")
REBAL = 20
N_HOLD = 5
COST = 0.0010
VOL_TARGET = 0.08
CAPITAL = 20_000_000.0
THRESH_PP = 0.10

ARMS = {
    "published_engine": "constant weights, charged target-to-target at each decision",
    "const_daily_anchor": "constant weights, charged every bar for the drift it undoes",
    "real_book": "drifting weights, charged for drift-back plus target change",
}


def _dates(openp):
    return [d for d in openp.index if d >= pd.Timestamp("2020-01-01")]


def replay(decisions, dates, op, cost=0.0, mode="engine", rebal=REBAL):
    """Replay the engine's decisions under one holding convention and cost site.

    mode "engine": weights re-anchored to target every bar, charged at decisions.
    mode "daily":  weights re-anchored to target every bar, charged every bar.
    mode "real":   weights drift with prices, charged at decisions.

    Fill timing mirrors the engine's entry_lag=1 path: the decision is read on bar
    i's close, the charge and the new book land after bar i is accrued, so the new
    book owns bar i+1's open-to-open leg.
    """
    di = 0
    equity = 1.0
    held = {}
    target = {}
    pending = None
    curve, turns = [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if mode == "daily" and target:
            drift_turn = sum(abs(target[p] - held.get(p, 0.0)) for p in set(target) | set(held))
            if cost and drift_turn:
                equity *= (1.0 - cost * drift_turn)
                turns.append(drift_turn)
            held = dict(target)
        if i % rebal == 0:
            if di >= len(decisions):
                break
            row = decisions[di]
            if str(d.date()) != row["date"]:
                raise ValueError("decision list out of step at %s (row %s)" % (d.date(), row["date"]))
            di += 1
            book = list(row["book"])
            if not book:
                raise ValueError("empty book at %s" % row["date"])
            w = {p: float(row["scale"]) / len(book) for p in book}
            turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
            pending = (w, turn)
        if held:
            rets = {}
            for p, wt in held.items():
                a, b = op.at[d, p], op.at[nxt, p]
                if np.isfinite(a) and np.isfinite(b) and a > 0:
                    rets[p] = b / a - 1.0
            port = sum(held[p] * rets.get(p, 0.0) for p in held)
            equity *= (1.0 + port)
            if mode in ("real", "daily") and abs(1.0 + port) > 1e-12:
                held = {p: held[p] * ((1.0 + rets.get(p, 0.0)) / (1.0 + port)) for p in held}
        if pending is not None:
            w2, turn2 = pending
            if cost and turn2:
                equity *= (1.0 - cost * turn2)
                turns.append(turn2)
            held = dict(w2)
            target = dict(w2)
            pending = None
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), turns


def build_decisions(diag):
    return [{"date": r["date"], "book": list(r["book"]), "scale": float(r["scale"])}
            for r in diag if r.get("book")]


def verdict_of(gap_pp):
    if abs(gap_pp) < THRESH_PP:
        return "COSTS_WASH_OUT_THE_CONVENTION"
    if gap_pp > 0:
        return "PUBLISHED_STILL_OPTIMISTIC_AFTER_COSTS"
    return "REAL_BOOK_BEATS_PUBLISHED_NET"


def _arm(gross, net, turns, years, rebal=REBAL):
    g, n = A.stats2(gross, "gross"), A.stats2(net, "net")
    n_dec = max(1, int(round(years * 252.0 / rebal)))
    total_turn = float(np.sum(turns)) if turns else 0.0
    return {
        "gross": g,
        "net": n,
        "cost_drag_pp_per_year": round((g["cagr"] - n["cagr"]) * 100.0, 4),
        "total_turnover": round(total_turn, 6),
        "mean_turnover_per_trade": round(total_turn / max(1, len(turns)), 6) if turns else 0.0,
        "trades": len(turns),
        "trades_per_year": round(len(turns) / years, 3) if years else None,
        "turnover_per_year": round(total_turn / years, 4) if years else None,
        "decisions": n_dec,
    }


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    diag = []
    gross_pub, _t = R.open_to_open_equity(
        close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD, 0.0,
        vol_target=VOL_TARGET, entry_lag=1, diag=diag)
    net_pub, _t2 = R.open_to_open_equity(
        close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD, COST,
        vol_target=VOL_TARGET, entry_lag=1)
    decisions = build_decisions(diag)
    dates = _dates(openp[cols])
    op = openp[cols]

    eng_gross, _turns_g = replay(decisions, dates, op, cost=0.0, mode="engine")
    eng_net, _turns_n = replay(decisions, dates, op, cost=COST, mode="engine")
    da_gross, _ = replay(decisions, dates, op, cost=0.0, mode="daily")
    da_net, da_turns = replay(decisions, dates, op, cost=COST, mode="daily")
    rb_gross, _ = replay(decisions, dates, op, cost=0.0, mode="real")
    rb_net, rb_turns = replay(decisions, dates, op, cost=COST, mode="real")
    # decision-level turnover for the constant-weight arm (target-to-target)
    _eng_net2, eng_turns = replay(decisions, dates, op, cost=COST, mode="engine")

    common = eng_gross.index.intersection(gross_pub.index)
    if len(common) < 40:
        raise SystemExit("replay/engine overlap too short: %d bars" % len(common))
    gap_gross = float(np.max(np.abs(eng_gross[common].values / gross_pub[common].values - 1.0)))
    common2 = eng_net.index.intersection(net_pub.index)
    if len(common2) < 40:
        raise SystemExit("net replay/engine overlap too short: %d bars" % len(common2))
    gap_net = float(np.max(np.abs(eng_net[common2].values / net_pub[common2].values - 1.0)))

    years = (eng_gross.index[-1] - eng_gross.index[0]).days / 365.25
    a_pub = _arm(eng_gross, eng_net, eng_turns, years)
    a_daily = _arm(da_gross, da_net, da_turns, years)
    a_real = _arm(rb_gross, rb_net, rb_turns, years)

    gap_pp = round((a_pub["net"]["cagr"] - a_real["net"]["cagr"]) * 100.0, 4)
    verdict = verdict_of(gap_pp)
    anchor_gap_pp = round((a_daily["net"]["cagr"] - a_pub["net"]["cagr"]) * 100.0, 4)
    # the one number that is a decision, not a correction: re-anchoring every bar costs
    # more than doing nothing but also collects the diversification return, so the two
    # effects have to be netted before anyone is told to change an operational habit.
    anchor_vs_real_pp = round((a_daily["net"]["cagr"] - a_real["net"]["cagr"]) * 100.0, 4)

    face = {
        "schema": "etf-book-rebalance-cost-price/v1",
        "evidence_cutoff": str(close.index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {"rebal": REBAL, "n_hold": N_HOLD, "vol_target": VOL_TARGET,
                   "entry_lag": 1, "cost_per_side": COST, "capital_cny": CAPITAL,
                   "members": len(cols), "flips_repaired": int(n_flip),
                   "decisions": len(decisions), "years": round(years, 3)},
        "arms": {"published_engine": a_pub, "const_daily_anchor": a_daily,
                 "real_book": a_real},
        "gap_published_minus_real_net_pp_per_year": gap_pp,
        "gap_cny_per_year_at_capital": round(gap_pp / 100.0 * CAPITAL, 0),
        "daily_anchor_penalty_pp_per_year": anchor_gap_pp,
        "daily_anchor_penalty_cny_per_year": round(anchor_gap_pp / 100.0 * CAPITAL, 0),
        "daily_anchor_vs_real_book_pp_per_year": anchor_vs_real_pp,
        "daily_anchor_vs_real_book_cny_per_year": round(anchor_vs_real_pp / 100.0 * CAPITAL, 0),
        "verdict": verdict,
        "replay_engine_max_rel_gap_gross": gap_gross,
        "replay_engine_max_rel_gap_net": gap_net,
        "read": ("All three arms trade the same decision table on the same open-to-open "
                 "channel at the same 10bp per side; they differ only in what they hold "
                 "between decisions and therefore in what they must trade. "
                 "const_daily_anchor is not a strategy -- it is the price of literally "
                 "holding the published book."),
        "sources": ["scripts/etf_robust_pf.py::open_to_open_equity",
                    "scripts/etf_composite_pf.py::build_panel/build_score",
                    "scripts/etf_equity_alpha.py::stats2",
                    "scripts/etf_book_rebalance_convention_bias.py (gross-only predecessor)"],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=2)
    print(json.dumps({"verdict": verdict, "gap_pp": gap_pp,
                      "pub_net_cagr": a_pub["net"]["cagr"],
                      "real_net_cagr": a_real["net"]["cagr"],
                      "daily_anchor_net_cagr": a_daily["net"]["cagr"],
                      "anchor_penalty_pp": anchor_gap_pp,
                      "pub_drag_pp": a_pub["cost_drag_pp_per_year"],
                      "real_drag_pp": a_real["cost_drag_pp_per_year"],
                      "daily_drag_pp": a_daily["cost_drag_pp_per_year"],
                      "gap_gross": gap_gross, "gap_net": gap_net,
                      "cny_per_year": face["gap_cny_per_year_at_capital"]},
                     ensure_ascii=False))
    if gap_gross > 1e-9 or gap_net > 1e-9:
        raise SystemExit("REPLAY MISMATCH: replay is not the engine "
                         "(gross %.3e net %.3e)" % (gap_gross, gap_net))
    return 0


def check():
    if not os.path.exists(OUT):
        print("STALE: no published face")
        return 1
    face = json.load(open(OUT, encoding="utf-8"))
    arms = face["arms"]
    problems = []
    gap = round((arms["published_engine"]["net"]["cagr"]
                 - arms["real_book"]["net"]["cagr"]) * 100.0, 4)
    if abs(gap - face["gap_published_minus_real_net_pp_per_year"]) > 1e-6:
        problems.append("CHECK FAILED: gap %r != stored %r"
                        % (gap, face["gap_published_minus_real_net_pp_per_year"]))
    if face["verdict"] != verdict_of(gap):
        problems.append("CHECK FAILED: verdict %r != rule %r" % (face["verdict"], verdict_of(gap)))
    for name, a in arms.items():
        if a["net"]["cagr"] > a["gross"]["cagr"] + 1e-9:
            problems.append("CHECK FAILED: %s net CAGR above its own gross" % name)
        if a["cost_drag_pp_per_year"] < 0:
            problems.append("CHECK FAILED: %s pays a negative cost" % name)
    if float(face.get("replay_engine_max_rel_gap_gross", 1.0)) > 1e-9:
        problems.append("CHECK FAILED: gross replay never proved equal to the engine")
    if float(face.get("replay_engine_max_rel_gap_net", 1.0)) > 1e-9:
        problems.append("CHECK FAILED: net replay never proved equal to the engine")
    if arms["real_book"]["turnover_per_year"] is None:
        problems.append("CHECK FAILED: real book carries no turnover reading")
    if problems:
        for p in problems:
            print(p)
        return 1
    print("check OK: verdict=%s gap_pp=%.4f anchor_penalty_pp=%.4f "
          "drag(pub/real/daily)=%.2f/%.2f/%.2f replay_gaps=%.1e/%.1e"
          % (face["verdict"], gap, face["daily_anchor_penalty_pp_per_year"],
             arms["published_engine"]["cost_drag_pp_per_year"],
             arms["real_book"]["cost_drag_pp_per_year"],
             arms["const_daily_anchor"]["cost_drag_pp_per_year"],
             face["replay_engine_max_rel_gap_gross"],
             face["replay_engine_max_rel_gap_net"]))
    return 0


def _synthetic(shape="ramp", names=("A", "B"), periods=81):
    idx = pd.bdate_range("2021-01-01", periods=periods)
    if shape == "ramp":
        a = np.linspace(1.0, 2.0, periods)
    elif shape == "osc":
        a = np.array([1.0 + 0.20 * (1 if i % 2 else -1) for i in range(periods)])
    else:  # flat
        a = np.full(periods, 1.0)
    cols = {"A": a}
    if len(names) > 1:
        cols["B"] = np.full(periods, 1.0)
    op = pd.DataFrame(cols, index=idx)[list(names)]
    dates = list(idx)
    decisions = []
    for i in range(0, periods - 1, 20):
        decisions.append({"date": str(dates[i].date()), "book": list(names), "scale": 1.0})
    return decisions, dates, op


def selftest():
    ok = 0
    fail = []

    # L1: a re-anchored 50/50 book compounds 0.5*r each bar (product of the path,
    # not half the final level). entry_lag=1: first booked leg is r[2] in pct indexing.
    decisions, dates, op = _synthetic("ramp")
    const, turns = replay(decisions, dates, op, cost=0.0, mode="engine")
    r = op["A"].pct_change().fillna(0.0).values
    want = float(np.prod(1.0 + 0.5 * r[2:]))
    got = float(const.iloc[-1] / const.iloc[0])
    if abs(got - want) < 1e-9:
        ok += 1
    else:
        fail.append("L1 re-anchored book %.9f != product of path %.9f" % (got, want))

    # L2: a one-name book has no slice to drift, so it is charged exactly once -- on
    # entry, 100% of the book -- and never again. Net must be gross * (1 - cost), not
    # merely "slightly less than gross".
    d1, dt1, op1 = _synthetic("ramp", names=("A",))
    g1, _ = replay(d1, dt1, op1, cost=0.0, mode="real")
    n1, t1 = replay(d1, dt1, op1, cost=COST, mode="real")
    ratio = float(n1.iloc[-1] / g1.iloc[-1])
    if len(t1) == 1 and abs(t1[0] - 1.0) < 1e-12 and abs(ratio - (1.0 - COST)) < 1e-12:
        ok += 1
    else:
        fail.append("L2 one-name book charged %d time(s) totalling %.6f, net/gross %.9f"
                    % (len(t1), sum(t1) if t1 else 0.0, ratio))

    # L3: two-name 50/50 where A doubles over one 20-bar block: drift-back turnover at
    # the next decision is 2*(w_A - 0.5) in closed form, w_A = 2*0.5/(2*0.5+0.5*1).
    d2, dt2, op2 = _synthetic("ramp")
    _g2, t2 = replay(d2, dt2, op2, cost=COST, mode="real")
    a0, a1 = op2["A"].iloc[1], op2["A"].iloc[20]
    w_a = 0.5 * (a1 / a0) / (0.5 * (a1 / a0) + 0.5)
    want_turn = 2.0 * (w_a - 0.5)
    got_turn = t2[1] if len(t2) > 1 else -1.0
    if abs(got_turn - want_turn) < 1e-9:
        ok += 1
    else:
        fail.append("L3 drift-back turnover %.9f != closed form %.9f" % (got_turn, want_turn))

    # L4: re-anchoring every bar must cost strictly more than undoing the drift once
    # per decision -- more charge sites on the same drift -- and must lower the net
    # below that arm's own gross. (Same drift, more often paid.)
    da_g, _ = replay(d2, dt2, op2, cost=0.0, mode="daily")
    da_n, da_t = replay(d2, dt2, op2, cost=COST, mode="daily")
    if sum(da_t) > sum(t2) and float(da_n.iloc[-1]) < float(da_g.iloc[-1]):
        ok += 1
    else:
        fail.append("L4 daily anchoring not strictly more expensive than one drift-back "
                    "(daily %.6f vs drift-back %.6f)" % (sum(da_t), sum(t2)))

    # L5: same drift-back closed form on the oscillator, sign-flipped name -- the
    # charge must be symmetric (no accidental directional bias in the arithmetic).
    d3, dt3, op3 = _synthetic("osc")
    _g3, t3 = replay(d3, dt3, op3, cost=COST, mode="real")
    b0, b1 = op3["A"].iloc[1], op3["A"].iloc[20]
    w_b = 0.5 * (b1 / b0) / (0.5 * (b1 / b0) + 0.5)
    if abs(t3[1] - 2.0 * abs(w_b - 0.5)) < 1e-9:
        ok += 1
    else:
        fail.append("L5 oscillator turnover %.9f != symmetric closed form %.9f"
                    % (t3[1], 2.0 * abs(w_b - 0.5)))

    # L6: cost must be monotone in the rate -- doubling the rate cannot raise net.
    n_a, _ = replay(d2, dt2, op2, cost=COST, mode="real")
    n_b, _ = replay(d2, dt2, op2, cost=2 * COST, mode="real")
    if float(n_b.iloc[-1]) < float(n_a.iloc[-1]):
        ok += 1
    else:
        fail.append("L6 doubling the cost rate did not lower the net")

    # L7: verdict arms, all three, including the boundary band.
    for val, want_v in ((0.05, "COSTS_WASH_OUT_THE_CONVENTION"),
                        (0.25, "PUBLISHED_STILL_OPTIMISTIC_AFTER_COSTS"),
                        (-0.25, "REAL_BOOK_BEATS_PUBLISHED_NET")):
        if verdict_of(val) == want_v:
            ok += 1
        else:
            fail.append("L7 verdict arm broken at %r" % (val,))

    # L8: a decision list out of step with the calendar must raise, not silently skip.
    bad = [dict(decisions[0], date="1999-01-01")] + decisions[1:]
    try:
        replay(bad, dates, op)
        fail.append("L8 out-of-step decisions accepted silently")
    except ValueError:
        ok += 1

    # L9: scale must be charged on entry -- a half-size book pays half the entry cost,
    # so it must end strictly between flat and full size.
    half = [dict(x, scale=0.5) for x in decisions]
    h_g, _ = replay(half, dates, op, cost=0.0, mode="engine")
    h_n, h_t = replay(half, dates, op, cost=COST, mode="engine")
    full_n, _ = replay(decisions, dates, op, cost=COST, mode="engine")
    if abs(h_t[0] - 0.5) < 1e-12 and 1.0 < float(h_n.iloc[-1] / h_n.iloc[0]) < float(full_n.iloc[-1] / full_n.iloc[0]):
        ok += 1
    else:
        fail.append("L9 half-size entry charged %.9f, expected 0.5" % (h_t[0] if h_t else -1))

    print("selftest %d/%d PASS" % (ok, ok + len(fail)))
    for f in fail:
        print("  FAIL:", f)
    return 0 if not fail else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "--selftest":
        raise SystemExit(selftest())
    if cmd == "run":
        raise SystemExit(run())
    if cmd == "check":
        raise SystemExit(check())
    print(__doc__)
    raise SystemExit(2)
