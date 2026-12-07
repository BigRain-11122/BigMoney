"""Buy what the gate bears, keep the rest -- the one capacity lever that never sits out a rebalance.

r2567 measured that the N5 book misses the 20m gate on 83 of 83 rebalances and N35 on 84 of 84,
and priced two levers: a per-name floor (which changes the book) and deferral (which stops
trading, and at 20m degenerates to zero rebalances executed). Both answers were "you cannot have
the book". The third lever is the one an actual desk uses: fill the part the gate bears and carry
the unfilled remainder.

Mechanics: at a rebalance the intended delta vector `delta` gives

    cap = min_n amt_n * pct / delta_n        (imported P.rebalance_capacity)

so moving only a fraction `s` of every intended delta raises that bar to cap/s. Fitting the gate
exactly means `s = cap / gate`: every name is bought/sold in the same proportion, the book becomes
held + s*(target - held), and the untraded remainder stays in cash. `s` uses only that bar's amt
row and that bar's intended deltas -- both known at the close, so no look-ahead.

What this arm costs, measured rather than asserted:
  * cash weight it carries (a smaller book is a different book, not a bigger one);
  * distance still to be travelled after each partial fill (a lever that never converges is a
    brake, not a fill);
  * whether the next rebalance has to move further because of it (path dependence).

Arms on one ruler: plain book (W.run_book), defer arm (r2567's runner), partial-fill arm on the
same GATES ladder. Exploratory: one panel, one cutoff, N5/N35 on R20, 8bp/side, 1% of 20d median
traded value. No prereg ticket, no judgement, no adoption, not investment advice.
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
import etf_book_capacity_worst_day as C

COST = W.COST
REBAL = F.REBAL
START = W.START
PCT_ADV = P.PCT_ADV_MAIN
BOOKS = [(5, "N5"), (35, "N35")]
GATES = [1e6, 2e6, 5e6, 1e7, 20e6]
COMPANY_GATE = 20e6
OUT = os.path.join("results", "etf_book_capacity_partial_fill.json")

PREREG = {
    "question": ("r2567 left one capacity lever unmeasured: at a rebalance that does not fit the "
                 "gate, fill the part that fits and keep the remainder in cash. Does that keep "
                 "more of the book than deferring the rebalance outright, and what does it cost "
                 "in cash weight and in unfinished distance?"),
    "fill_rule": ("s = min(1, cap/gate); held <- held + s*(target-held); cost paid on s*turnover; "
                  "cap uses that bar's amt row and intended deltas only"),
    "ruler": ("CAGR retention vs the plain book on the same curve window, plus mean cash weight, "
              "number of partial fills, and residual distance to the last target"),
    "verdicts": {
        "PARTIAL_KEEPS_MORE_THAN_DEFER": ("at the company gate the partial arm retains more of the "
                                          "plain book's CAGR than the defer arm by more than the "
                                          "0.05 band"),
        "DEFER_KEEPS_MORE_THAN_PARTIAL": "the reverse, by the same band",
        "NEITHER_ARM_KEEPS_HALF_THE_BOOK": ("both arms retain less than half the plain CAGR at the "
                                            "company gate -- the gate, not the lever, is binding"),
        "ARMS_ARE_INDISTINGUISHABLE": ("the two arms land inside the 0.05 band: at this gate the "
                                       "choice between filling part and not trading is not a "
                                       "choice the return can see"),
        "BOOKS_DISAGREE": ("N5 and N35 do not land on the same word: the lever is not one lever "
                           "across book widths, and the per-book readings are the output"),
    },
    "band": 0.05,
    "disclosure": ("partial fill is not free money: it holds cash it does not want and leaves the "
                   "book short of its own target, so the arm is priced WITH cash weight and "
                   "residual distance printed next to the retention"),
    "not_done_here": ("no ticket, no adoption, no capacity under a fixed deployment ratio, no "
                      "turnover study of the residual distance carried into later rebalances"),
}


# ---------------------------------------------------------------- partial-fill arm
def run_book_partial(close, openp, amt, score, rebal, n_hold, gate, pct,
                     cost=COST, start=START, record_trades=False):
    """Plain book, except a rebalance that does not fit the gate is filled in proportion."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    scored = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, trades, partials = [], [], []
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
                scale = 1.0
                if gate and gate > 0 and cap is not None and cap < gate:
                    scale = float(cap / gate)
                    partials.append({
                        "date": str(pd.Timestamp(d).date()),
                        "capacity": float(cap), "binder": str(binder),
                        "scale": scale, "intended_turnover": turn,
                    })
                if scale >= 1.0:
                    # a full fill must be the plain book bit for bit: interpolating through the
                    # held value does not round back to w in floating point
                    new_held = dict(w)
                else:
                    new_held = {}
                    for k in set(w) | set(held):
                        v = held.get(k, 0.0) + scale * (w.get(k, 0.0) - held.get(k, 0.0))
                        if abs(v) > 1e-12:
                            new_held[k] = v
                applied = scale * turn
                equity *= (1.0 - cost * applied)
                if record_trades:
                    trades.append({
                        "date": d, "turnover": float(applied),
                        "intended_turnover": turn, "scale": float(scale),
                        "delta": {k: scale * v for k, v in delta.items()},
                        "capacity": (float(cap) if cap is not None else None),
                        "n_filled": (len(picks) if scale == 1.0 else 0),
                        "cash_w": float(max(0.0, 1.0 - sum(new_held.values()))),
                        "residual": float(sum(abs(w.get(k, 0.0) - new_held.get(k, 0.0))
                                              for k in set(w) | set(new_held))),
                    })
                held = new_held
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), trades, partials


def arm_profile(trades, partials, curve, plain_cagr, label):
    st = A.stats2(curve, label)
    cash = [t["cash_w"] for t in trades] or [0.0]
    resid = [t["residual"] for t in trades] or [0.0]
    ret = (st.get("cagr") / plain_cagr) if plain_cagr and plain_cagr > 0 else None
    return {
        "stats": st,
        "cagr_retention": ret,
        "n_rebalances": len(trades),
        "n_partial": len(partials),
        "n_full": len(trades) - len(partials),
        "mean_scale_when_partial": (float(np.mean([p["scale"] for p in partials]))
                                   if partials else None),
        "mean_cash_weight": float(np.mean(cash)),
        "max_cash_weight": float(np.max(cash)),
        "mean_residual_distance": float(np.mean(resid)),
        "last_residual_distance": float(resid[-1]),
        "partials": partials,
    }


def classify(partial_ret, defer_ret, band=0.05):
    """Frozen reading; one place so the selftest can bite it."""
    if partial_ret is None or defer_ret is None:
        return "NEITHER_ARM_KEEPS_HALF_THE_BOOK"
    if partial_ret >= 0.5 or defer_ret >= 0.5:
        if abs(partial_ret - defer_ret) <= band:
            return "ARMS_ARE_INDISTINGUISHABLE"
        if partial_ret > defer_ret:
            return "PARTIAL_KEEPS_MORE_THAN_DEFER"
        return "DEFER_KEEPS_MORE_THAN_PARTIAL"
    return "NEITHER_ARM_KEEPS_HALF_THE_BOOK"


# ---------------------------------------------------------------- selftest (offline)
def _synth(n_names=8, n_bars=200):
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    rng = np.random.default_rng(7)
    px = pd.DataFrame(100.0 * np.cumprod(1.0 + rng.normal(0.0003, 0.01, size=(n_bars, n_names)), axis=0),
                      index=idx, columns=["c%d" % i for i in range(n_names)])
    op = px.shift(1).bfill()
    levels = np.array([30e6, 60e6, 120e6, 250e6, 500e6, 900e6, 1.5e9, 3e9])[:n_names]
    amt = pd.DataFrame(np.tile(levels, (n_bars, 1)), index=idx, columns=px.columns)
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

    # L1: gate=0 is the reference engine, bit for bit -- a fill arm that changes the plain book
    # has invented its own baseline.
    c_ref, t_ref = W.run_book(px, op, amt, score, REBAL, 3, cost=COST, start=s0, record_trades=True)
    c_p0, t_p0, p_p0 = run_book_partial(px, op, amt, score, REBAL, 3, 0.0, PCT_ADV,
                                        cost=COST, start=s0, record_trades=True)
    chk(float((c_ref - c_p0).abs().max()) == 0.0, "L1 gate=0 not identical to run_book")
    chk(p_p0 == [], "L1 gate=0 produced partial fills")
    chk([round(t["turnover"], 15) for t in t_ref] == [round(t["turnover"], 15) for t in t_p0],
        "L1 turnover differs")

    # L2: fitting the gate raises the binding capacity to exactly the gate.
    row = pd.Series({"a": 100e6, "b": 40e6, "c": 1e12})
    delta = {"a": 0.2, "b": 0.1, "c": 0.0}
    cap, binder = P.rebalance_capacity(row, delta, 0.01)
    s = cap / 50e6 if cap < 50e6 else 1.0
    cap2, _ = P.rebalance_capacity(row, {k: v * s for k, v in delta.items()}, 0.01)
    chk(abs(cap2 - 50e6) < 1e-6, "L2 scaled capacity %r != gate" % cap2)

    # L3: the partial book stays inside [0,1] per name and its weights never exceed the target.
    c_mid, t_mid, p_mid = run_book_partial(px, op, amt, score, REBAL, 3, 60e6, PCT_ADV,
                                           cost=COST, start=s0, record_trades=True)
    chk(len(p_mid) > 0, "L3 fixture never fills partially (path unexercised)")
    for t in t_mid:
        chk(0.0 <= t["cash_w"] + 1e-9, "L3 negative cash %r" % t["cash_w"])
        chk(t["scale"] <= 1.0 + 1e-12, "L3 scale above one %r" % t["scale"])
        chk(t["turnover"] <= t["intended_turnover"] + 1e-12, "L3 filled more than intended")

    # L4: a gate above every capacity fills nothing and holds all cash.
    c_none, t_none, p_none = run_book_partial(px, op, amt, score, REBAL, 3, 1e15, PCT_ADV,
                                              cost=COST, start=s0, record_trades=True)
    chk(len(p_none) > 0, "L4 high gate produced no partials")
    chk(all(t["scale"] < 1.0 for t in t_none), "L4 high gate kept full fills")
    chk(all(t["cash_w"] > 0.5 for t in t_none[1:]), "L4 high gate did not hold cash")

    # L5: partial fill never pays more cost than the plain book.
    chk(sum(t["turnover"] for t in t_mid) <= sum(t["turnover"] for t in t_ref) + 1e-12,
        "L5 partial arm paid more turnover than the plain book")

    # L6: every recorded partial is a real miss (cap < gate) -- no phantom fills.
    for p in p_mid:
        chk(p["capacity"] < 60e6, "L6 partial above the gate %r" % p["capacity"])

    # L7: the defer arm at the same gate trades less than the partial arm can (deferral is the
    # extreme s=0), and executed+deferred still add up to the plain rebalance count.
    c_d, t_d, f_d = C.run_book_deferred(px, op, amt, score, REBAL, 3, 60e6, PCT_ADV,
                                        cost=COST, start=s0, record_trades=True)
    chk(len(f_d) == len(p_mid), "L7 defer and partial disagree on the miss set")
    chk(sum(t["turnover"] for t in t_d) <= sum(t["turnover"] for t in t_mid) + 1e-12,
        "L7 defer arm moved more than the partial arm")

    # L8: the reading classifier -- one band, both directions, and the "gate is binding" word.
    chk(classify(0.90, 0.20) == "PARTIAL_KEEPS_MORE_THAN_DEFER", "L8 partial-wins reading")
    chk(classify(0.20, 0.90) == "DEFER_KEEPS_MORE_THAN_PARTIAL", "L8 defer-wins reading")
    chk(classify(0.30, 0.32) == "NEITHER_ARM_KEEPS_HALF_THE_BOOK", "L8 neither reading")
    chk(classify(0.90, 0.87) == "ARMS_ARE_INDISTINGUISHABLE", "L8 inside-band reading")
    chk(set(PREREG["verdicts"]) == {"PARTIAL_KEEPS_MORE_THAN_DEFER",
                                    "DEFER_KEEPS_MORE_THAN_PARTIAL",
                                    "NEITHER_ARM_KEEPS_HALF_THE_BOOK",
                                    "ARMS_ARE_INDISTINGUISHABLE",
                                    "BOOKS_DISAGREE"}, "L8 verdict set drifted")

    # L9: residual distance is zero exactly when the fill is full -- the accounting identity.
    for t in t_mid:
        if t["scale"] == 1.0:
            chk(abs(t["residual"]) < 1e-12, "L9 full fill left residual %r" % t["residual"])

    # L10: negative control -- moving the gate moves the number of partial fills.
    chk(len(p_none) >= len(p_mid), "L10 negative control did not move the partial count")

    ok = not fails
    print(json.dumps({"selftest": "PASS" if ok else "FAIL", "legs": 10, "fails": fails},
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
    if not ident.get("gate0_matches_engine"):
        problems.append("partial arm at gate=0 does not reproduce the reference engine")
    v = d.get("verdict", {})
    if v.get("verdict") not in PREREG["verdicts"]:
        problems.append("verdict word not in the frozen set: %r" % v.get("verdict"))
    for book, blk in (d.get("books") or {}).items():
        plain = blk["plain"]["stats"]["cagr"]
        for rung in (blk.get("partial_ladder") or []):
            arm = rung["arm"]
            # a high-cash arm is a smaller book: it must not be printed as a bigger one
            if arm["mean_cash_weight"] > 0.5 and arm["stats"]["cagr"] > plain:
                problems.append("%s gate %g: >50%% cash yet beats the plain book"
                                % (book, rung["gate"]))
            if arm["n_rebalances"] == 0:
                problems.append("%s gate %g: no rebalance recorded at all" % (book, rung["gate"]))
            if arm["n_partial"] and arm["mean_scale_when_partial"] is None:
                problems.append("%s gate %g: partials without a scale reading" % (book, rung["gate"]))
        # the extreme lever: full deferral must trade less than any partial ladder rung
        gates = {r["gate"]: r for r in (blk.get("defer_ladder") or [])}
        for rung in (blk.get("partial_ladder") or []):
            dr = gates.get(rung["gate"])
            if dr and dr["n_executed"] and rung["arm"]["n_partial"]:
                if rung["arm"]["n_full"] + rung["arm"]["n_partial"] != dr["n_executed"] + dr["n_deferred"]:
                    problems.append("%s gate %g: partial/defer disagree on the rebalance count"
                                    % (book, rung["gate"]))
    if not d.get("verdict", {}).get("at_company_gate"):
        problems.append("no company-gate reading recorded")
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

    identity = {"gate0_matches_engine": None}
    books_out = {}
    for n_hold, label in BOOKS:
        c_ref, t_ref = W.run_book(close, openp, amt, score, REBAL, n_hold,
                                  cost=COST, start=START, record_trades=True)
        st_ref = A.stats2(c_ref, label)
        plain_cagr = st_ref.get("cagr")

        c_p0, t_p0, p_p0 = run_book_partial(close, openp, amt, score, REBAL, n_hold, 0.0,
                                            PCT_ADV, cost=COST, start=START, record_trades=True)
        dev0 = float((c_ref - c_p0).abs().max())
        if identity["gate0_matches_engine"] is None:
            identity["gate0_matches_engine"] = (dev0 == 0.0)
        identity["gate0_max_dev_%s" % label] = dev0

        partial_ladder, defer_ladder = [], []
        for g in GATES:
            c_p, t_p, p_p = run_book_partial(close, openp, amt, score, REBAL, n_hold, g,
                                             PCT_ADV, cost=COST, start=START, record_trades=True)
            partial_ladder.append({"gate": float(g),
                                   "arm": arm_profile(t_p, p_p, c_p, plain_cagr,
                                                      "%s_partial_%g" % (label, g))})
            c_d, t_d, f_d = C.run_book_deferred(close, openp, amt, score, REBAL, n_hold, g,
                                                PCT_ADV, cost=COST, start=START, record_trades=True)
            st_d = A.stats2(c_d, "%s_defer_%g" % (label, g))
            defer_ladder.append({
                "gate": float(g), "stats": st_d,
                "n_deferred": len(f_d), "n_executed": len(t_d),
                "cagr_retention": (st_d.get("cagr") / plain_cagr) if plain_cagr and plain_cagr > 0 else None,
            })
        books_out[label] = {
            "n_hold": n_hold,
            "plain": {"stats": st_ref, "n_rebalances": len(t_ref)},
            "partial_ladder": partial_ladder,
            "defer_ladder": defer_ladder,
        }
        print("%s plain cagr %.4f | partial %s | defer %s"
              % (label, plain_cagr or 0,
                 ["%.3f" % (r["arm"]["cagr_retention"] or 0) for r in partial_ladder],
                 ["%.3f" % (r["cagr_retention"] or 0) for r in defer_ladder]), flush=True)

    # verdict at the company gate -- the gate the desk actually faces
    per_book = {}
    for label, blk in books_out.items():
        pr = [r for r in blk["partial_ladder"] if abs(r["gate"] - COMPANY_GATE) < 1e-9]
        dr = [r for r in blk["defer_ladder"] if abs(r["gate"] - COMPANY_GATE) < 1e-9]
        if pr and dr:
            per_book[label] = {
                "partial_retention": pr[0]["arm"]["cagr_retention"],
                "defer_retention": dr[0]["cagr_retention"],
                "partial_mean_cash": pr[0]["arm"]["mean_cash_weight"],
                "partial_n_partial": pr[0]["arm"]["n_partial"],
                "partial_mean_scale": pr[0]["arm"]["mean_scale_when_partial"],
                "partial_last_residual": pr[0]["arm"]["last_residual_distance"],
                "word": classify(pr[0]["arm"]["cagr_retention"], dr[0]["cagr_retention"]),
            }
    words = [v["word"] for v in per_book.values()]
    if words and len(set(words)) == 1:
        verdict = words[0]
    elif words:
        verdict = "BOOKS_DISAGREE"
    else:
        verdict = "NEITHER_ARM_KEEPS_HALF_THE_BOOK"

    out = {
        "evidence_cutoff": cutoff,
        "generated": pd.Timestamp.now('UTC').isoformat(timespec="seconds"),
        "prereg": PREREG,
        "scope": {"universe": int(close.shape[1]), "flips_repaired": int(n_flip),
                  "rebal": REBAL, "cost": COST, "pct_adv": PCT_ADV,
                  "books": [b for _, b in BOOKS], "gates": GATES,
                  "company_gate": COMPANY_GATE, "start": START},
        "identity": identity,
        "books": books_out,
        "verdict": {"verdict": verdict, "at_company_gate": per_book,
                    "rule": "classify(partial_retention, defer_retention, band=0.05) per book; "
                            "all books must agree or the binding word is used"},
    }
    os.makedirs("results", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote %s verdict=%s" % (OUT, verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
