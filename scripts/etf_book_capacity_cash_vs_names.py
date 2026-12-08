"""At the company gate, what is the 43.6% made of -- cash that never got in, or names that are not the book?

r2572 measured the third capacity lever (fill what the gate bears, carry the rest) and printed the
retention: at the 20m gate the N5 arm keeps 56.4% of the plain CAGR. It also said, in as many
words, that 56.4% is NOT the same book bought smaller -- but it never split the loss. This face
splits it, exactly, with no second engine and no fitted parameter.

Decomposition (per bar, exact algebra):

    r_plain = sum_i w_i^plain * ret_i                    the book, fully invested
    r_part  = sum_i w_i^part  * ret_i = (1-c) * r_norm   c = cash weight, r_norm = same names /(1-c)
    r_norm  = sum_i (w_i^part/(1-c)) * ret_i             same names, cash allowed to be invested

    (1+r_plain) - (1+r_part) = [ (1+r_norm) - (1+r_part) ]  <- cash drag
                             + [ (1+r_plain) - (1+r_norm) ]  <- name drift

The two brackets add to the gap identically (each bar, no approximation). Aggregated geometrically
over the run they are the two halves of the retention number. Nothing here changes the book: the
partial arm is byte-identical to `etf_book_capacity_partial_fill.run_book_partial` (asserted, not
assumed), and the plain arm is byte-identical to `W.run_book` (asserted).

Exploratory: one panel, one cutoff, N5/N35 on R20, engine cost 10bp/side (r2572 called the same
leg 8bp), 1% of 20d median traded value. No prereg ticket, no judgement, no adoption, not advice.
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
import etf_book_capacity_partial_fill as PF

COST = W.COST
REBAL = F.REBAL
START = W.START
PCT_ADV = P.PCT_ADV_MAIN
BOOKS = [(5, "N5"), (35, "N35")]
GATES = [1e6, 2e6, 5e6, 1e7, 20e6]
COMPANY_GATE = PF.COMPANY_GATE
OUT = os.path.join("results", "etf_book_capacity_cash_vs_names.json")

PREREG = {
    "question": ("At the company gate the partial-fill arm keeps a stated fraction of the plain "
                 "CAGR. Is that fraction lost to money sitting in cash, or to holding a different "
                 "set of names? The answer decides whether the lever to fix is execution size "
                 "(buy slower, smaller) or selection (the gated book is a lagged signal)."),
    "arms": "plain (W.run_book) / partial (r2572 run_book_partial) -- no new arm, only a split",
    "decomposition": ("per-bar exact: cash = (1+r_norm)-(1+r_part), names = (1+r_plain)-(1+r_norm), "
                      "and names split again into drift = (1+r_plain)-(1+r_fullfee) plus "
                      "fee_saved = (1+r_fullfee)-(1+r_norm), where fullfee is the same names fully "
                      "invested paying the plain leg's fee"),
    "decides": ("if cash dominates, the gate is an execution problem and partial sizing is the "
                "honest lever; if names dominate, partial sizing silently changes the strategy and "
                "no sizing rule fixes it"),
    "line_frozen_before_first_run": {
        "cash_share_of_gap_ge_0.60": "CASH_DOMINANT",
        "cash_share_of_gap_le_0.40": "NAMES_DOMINANT",
        "else": "BOTH_MATTER",
    },
    "evidence_cutoff": "panel max bar at run time",
    "status": "exploratory, no adoption",
}


def run_pair(close, openp, amt, score, rebal, n_hold, gate, pct,
             cost=COST, start=START):
    """One pass, two books on the same bars: plain and partial, plus the per-bar split.

    The plain and partial legs re-implement `W.run_book` / `PF.run_book_partial` line for line so
    the weight paths exist; callers assert both curves agree with the imported runners.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    scored = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    eq_p, eq_q, eq_n, eq_f = 1.0, 1.0, 1.0, 1.0
    held_p, held_q = {}, {}
    fees = {'plain': 0.0, 'partial': 0.0}
    curve_p, curve_q, curve_n, curve_f, bars = [], [], [], [], []
    n_partial = 0
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = scored.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                delta_p = {k: abs(w.get(k, 0.0) - held_p.get(k, 0.0))
                           for k in set(w) | set(held_p)}
                delta = {k: abs(w.get(k, 0.0) - held_q.get(k, 0.0)) for k in set(w) | set(held_q)}
                cap, _binder = (None, None)
                if d in amt.index:
                    cap, _binder = P.rebalance_capacity(amt.loc[d], delta, pct)
                scale = 1.0
                if gate and gate > 0 and cap is not None and cap < gate:
                    scale = float(cap / gate)
                    n_partial += 1
                # plain leg: always the full target (float path of W.run_book)
                held_p = dict(w)
                if scale >= 1.0:
                    held_q = dict(w)
                else:
                    new_q = {}
                    for k in set(w) | set(held_q):
                        v = held_q.get(k, 0.0) + scale * (w.get(k, 0.0) - held_q.get(k, 0.0))
                        if abs(v) > 1e-12:
                            new_q[k] = v
                    held_q = new_q
                fee_p = cost * sum(delta_p.values())
                fee_q = cost * (scale * sum(delta.values()))
                eq_p *= (1.0 - fee_p)
                eq_q *= (1.0 - fee_q)
                # the counterfactual pays the same fee as the arm it stands in for
                eq_n *= (1.0 - fee_q)
                # a second counterfactual: same names, same returns, but the plain leg's fee --
                # this isolates the drift from the fee the gated arm never paid
                eq_f *= (1.0 - fee_p)
                fees['plain'] += fee_p
                fees['partial'] += fee_q
        r_p = r_q = 0.0
        for p, wt in held_p.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r_p += wt * (b / a - 1.0)
        for p, wt in held_q.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r_q += wt * (b / a - 1.0)
        c = max(0.0, 1.0 - sum(held_q.values()))
        if c >= 1.0 - 1e-12:
            r_n = 0.0
        else:
            r_n = r_q / (1.0 - c)
        eq_p *= (1.0 + r_p)
        eq_q *= (1.0 + r_q)
        eq_n *= (1.0 + r_n)
        eq_f *= (1.0 + r_n)
        curve_p.append((nxt, eq_p))
        curve_q.append((nxt, eq_q))
        curve_n.append((nxt, eq_n))
        curve_f.append((nxt, eq_f))
        bars.append({
            "date": str(pd.Timestamp(nxt).date()),
            "r_plain": r_p, "r_part": r_q, "r_norm": r_n, "cash_w": c,
            "gap_total": (1.0 + r_p) - (1.0 + r_q),
            "gap_cash": (1.0 + r_n) - (1.0 + r_q),
            "gap_names": (1.0 + r_p) - (1.0 + r_n),
        })
    idx = [t for t, _ in curve_p]
    return (pd.Series(dict(curve_p)), pd.Series(dict(curve_q)), pd.Series(dict(curve_n)),
            pd.Series(dict(curve_f)), bars, n_partial, fees)


def _gap_split(bars):
    """Sum the exact per-bar gaps; the identity must close to machine epsilon."""
    tot = sum(b["gap_total"] for b in bars)
    cash = sum(b["gap_cash"] for b in bars)
    names = sum(b["gap_names"] for b in bars)
    return tot, cash, names, abs(tot - cash - names)


def split_profile(curve_plain, curve_part, curve_norm, curve_full, bars, n_partial, label, gate,
                  fees=None):
    gp = float(curve_plain.iloc[-1] ** (252.0 / len(curve_plain)) - 1.0)
    gq = float(curve_part.iloc[-1] ** (252.0 / len(curve_part)) - 1.0)
    gn = float(curve_norm.iloc[-1] ** (252.0 / len(curve_norm)) - 1.0)
    gf = float(curve_full.iloc[-1] ** (252.0 / len(curve_full)) - 1.0)
    tot, cash, names, resid = _gap_split(bars)
    cash_pp = (gn - gq) * 100.0
    names_pp = (gp - gn) * 100.0
    # the names leg is itself two mechanisms: the gated book holds the wrong names (drift)
    # but also pays the fee of what it actually traded (fee_saved, <= 0 by construction)
    drift_pp = (gp - gf) * 100.0
    fee_saved_pp = (gf - gn) * 100.0
    denom = cash_pp + names_pp
    return {
        "label": label, "gate": float(gate), "n_partial_rebalances": n_partial,
        "cagr_plain": gp, "cagr_partial": gq, "cagr_same_names_fully_invested": gn,
        "cagr_same_names_plain_fee": gf,
        "cagr_retention": (gq / gp) if gp else None,
        "gap_total_pp": (gp - gq) * 100.0,
        "gap_cash_pp": cash_pp, "gap_names_pp": names_pp,
        "gap_names_drift_pp": drift_pp, "gap_names_fee_saved_pp": fee_saved_pp,
        "name_decomp_residual_pp": abs(names_pp - drift_pp - fee_saved_pp),
        "drift_share_of_names": (drift_pp / names_pp) if abs(names_pp) > 1e-12 else None,
        "cash_share_of_gap": (cash_pp / denom) if denom else None,
        "log_gap_total": tot, "log_gap_cash": cash, "log_gap_names": names,
        "log_gap_residual": resid,
        "avg_cash_w": float(np.mean([b["cash_w"] for b in bars])),
        "avg_cash_w_when_gated": (float(np.mean([b["cash_w"] for b in bars if b["cash_w"] > 1e-9]))
                                  if any(b["cash_w"] > 1e-9 for b in bars) else 0.0),
        "fee_drag_plain": ((fees or {}).get("plain")),
        "fee_drag_partial": ((fees or {}).get("partial")),
    }


def verdict(profile):
    share = profile.get("cash_share_of_gap")
    if share is None:
        return "NO_GAP"
    if abs(profile.get("gap_total_pp") or 0.0) < 0.10:
        return "NO_GAP"
    if share >= 0.60:
        return "CASH_DOMINANT"
    if share <= 0.40:
        return "NAMES_DOMINANT"
    return "BOTH_MATTER"


def _synth(n_names=6, n_bars=300, seed=7):
    # MIN_HIST is 120 bars: the panel must be long enough that names become eligible and the arm
    # can actually trade, otherwise every selftest just measures an empty book.
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    cols = ["S%02d" % i for i in range(n_names)]
    ret = rng.normal(0.0004, 0.01, size=(n_bars, n_names))
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + ret, axis=0), idx, cols)
    openp = close.copy()
    amt = pd.DataFrame(1e8, idx, cols)
    score = pd.DataFrame(rng.normal(size=(n_bars, n_names)), idx, cols)
    return close, openp, amt, score


def selftest():
    ok, fails = 0, []

    def chk(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(name)

    close, openp, amt, score = _synth()
    # the first MIN_HIST bars are warm-up: nothing is eligible, so cash is 1.0 by construction
    warm = int(E.MIN_HIST)
    # L1 gate off -> partial leg is the plain leg, cash zero, both gaps zero
    cp0, cq0, cn0, cf0, b0, _, _f0 = run_pair(close, openp, amt, score, 5, 3, 0.0, 0.01)
    chk("L1 gate0 dev 0", float((cp0 - cq0).abs().max()) == 0.0)
    chk("L1 gate0 gap 0", abs(sum(b["gap_total"] for b in b0)) < 1e-15)
    chk("L1 gate0 no cash after warm-up", max(b["cash_w"] for b in b0[warm + 5:]) < 1e-12)
    # L1b gate off -> the plain-fee counterfactual is the plain book itself (same fee, same names)
    chk("L1b gate0 fullfee==plain", float((cp0 - cf0).abs().max()) <= 1e-15)
    # L2 a gate far below the arm's own capacity never binds -> still the plain book
    cp1, cq1, _cn1, _cf1, b1, _, _f1 = run_pair(close, openp, amt, score, 5, 3, 1e3, 0.01)
    chk("L2 loose gate dev 0", float((cp1 - cq1).abs().max()) == 0.0)
    # L3 tight gate -> arm departs from the book, cash appears, split closes exactly
    cp2, cq2, cn2, cf2, b2, n2, f2 = run_pair(close, openp, amt, score, 5, 3, 1e9, 0.01)
    chk("L3 tight gate differs", float((cp2 - cq2).abs().max()) > 1e-9)
    chk("L3 tight gate has cash", any(b["cash_w"] > 1e-9 for b in b2[warm + 5:]))
    tot, cash, names, resid = _gap_split(b2)
    chk("L3 split closes", resid < 1e-12)
    chk("L3 cash path nonzero", abs(cash) > 1e-12)
    # L4 when cash is zero on a bar, the two components coincide with their own definitions
    for b in b2:
        if b["cash_w"] < 1e-12:
            chk("L4 cash0/full", abs(b["r_part"] - b["r_norm"]) < 1e-15)
            break
    # L5 partial leg reproduces r2572's runner on the same synth panel
    ref, _t, _p = PF.run_book_partial(close, openp, amt, score, 5, 3, 1e9, 0.01,
                                      cost=COST, start=str(close.index[0].date()))
    dev = float((ref - cq2).abs().max())
    chk("L5 matches r2572 runner", dev <= 1e-12)
    # L6 plain leg reproduces W.run_book on the same synth panel
    refp, _tp = W.run_book(close, openp, amt, score, 5, 3, cost=COST,
                           start=str(close.index[0].date()), record_trades=True)
    chk("L6 matches W.run_book", float((refp - cp2).abs().max()) <= 1e-12)
    # L7 monotone: a tighter gate never leaves more of the book
    cp3, cq3, _cn3, _cf3, _b3, _, _f3 = run_pair(close, openp, amt, score, 5, 3, 1e10, 0.01)
    chk("L7 tighter gate not better", float(cq3.iloc[-1]) <= float(cq2.iloc[-1]) + 1e-9)
    # L9 names leg splits into drift + fee_saved and the split closes to rounding
    p2 = split_profile(cp2, cq2, cn2, cf2, b2, n2, "synth", 1e9, f2)
    chk("L9 name decomposition closes", p2["name_decomp_residual_pp"] <= 1e-12)
    # L10 the fee the gated arm never paid is a credit, not a cost: fee_saved <= 0 (and < 0 here,
    # because the tight gate trades almost nothing while the plain book churns)
    chk("L10 fee_saved is a credit", p2["gap_names_fee_saved_pp"] <= 1e-12)
    chk("L10 fee_saved nonzero here", p2["gap_names_fee_saved_pp"] < -1e-12)
    # L11 with the gate off every name component is zero (nothing moved)
    p0 = split_profile(cp0, cq0, cn0, cf0, b0, 0, "synth0", 0.0, _f0)
    chk("L11 gate0 drift 0", abs(p0["gap_names_drift_pp"]) < 1e-12)
    chk("L11 gate0 fee_saved 0", abs(p0["gap_names_fee_saved_pp"]) < 1e-12)
    # L12 the full-fee arm sits between the gated arm and the plain book on the equity path
    chk("L12 fullfee between", float(cq2.iloc[-1]) <= float(cf2.iloc[-1]) + 1e-12
        and float(cf2.iloc[-1]) <= float(cp2.iloc[-1]) + 1e-9)
    # L8 verdict line is a pure function of the printed share
    chk("L8 verdict 0.8", verdict({"cash_share_of_gap": 0.8, "gap_total_pp": 2.0}) == "CASH_DOMINANT")
    chk("L8 verdict 0.2", verdict({"cash_share_of_gap": 0.2, "gap_total_pp": 2.0}) == "NAMES_DOMINANT")
    chk("L8 verdict 0.5", verdict({"cash_share_of_gap": 0.5, "gap_total_pp": 2.0}) == "BOTH_MATTER")
    chk("L8 verdict none", verdict({"cash_share_of_gap": None}) == "NO_GAP")
    chk("L8 verdict tiny", verdict({"cash_share_of_gap": 0.9, "gap_total_pp": 0.02}) == "NO_GAP")

    print("selftest %d/%d %s" % (ok, ok + len(fails), "PASS" if not fails else "FAIL " + str(fails)))
    return 0 if not fails else 1


def check(path=OUT):
    if not os.path.exists(path):
        print("CHECK FAILED: %s missing" % path)
        return 1
    d = json.load(open(path, encoding="utf-8"))
    bad = []
    for book, blk in d.get("books", {}).items():
        for row in blk.get("split_ladder", []):
            if row.get("log_gap_residual", 1.0) > 1e-12:
                bad.append("%s gate %g residual %.3e"
                           % (book, row["gate"], row["log_gap_residual"]))
            if row.get("verdict") != verdict(row):
                bad.append("%s gate %g verdict not derived from its own share" % (book, row["gate"]))
            # r2642: the names leg must also close into drift + fee_saved
            if row.get("name_decomp_residual_pp", 1.0) > 1e-9:
                bad.append("%s gate %g name decomposition residual %.3e"
                           % (book, row["gate"], row["name_decomp_residual_pp"]))
            if (row.get("gap_names_fee_saved_pp") or 0.0) > 1e-12:
                bad.append("%s gate %g fee_saved reads as a cost" % (book, row["gate"]))
        if not blk.get("identity", {}).get("matches_r2572_runner", False):
            bad.append("%s does not reproduce the r2572 runner" % book)
    if bad:
        print("CHECK FAILED:\n  " + "\n  ".join(bad))
        return 1
    print("CHECK OK: every split closes, every names leg splits into drift + fee_saved, "
          "every verdict follows its own cash share, both books reproduce the r2572 runner")
    return 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv:
        return check()

    close, openp, amt, score, n_flip = P.build_universe()
    cutoff = str(pd.Timestamp(amt.index.max()).date())
    print("universe %d names, flips %d, panel %s..%s, company gate %s"
          % (close.shape[1], n_flip, close.index[0].date(), close.index[-1].date(), COMPANY_GATE),
          flush=True)

    books_out = {}
    for n_hold, label in BOOKS:
        c_ref, _t_ref = W.run_book(close, openp, amt, score, REBAL, n_hold,
                                   cost=COST, start=START, record_trades=True)
        plain_cagr = A.stats2(c_ref, label).get("cagr")
        identity = {"plain_cagr": plain_cagr}
        ladder = []
        for g in [0.0] + GATES:
            cp, cq, cn, cf, bars, n_part, fees = run_pair(close, openp, amt, score, REBAL, n_hold,
                                                          g, PCT_ADV)
            ref_part, _tp, _pp = PF.run_book_partial(close, openp, amt, score, REBAL, n_hold, g,
                                                     PCT_ADV, cost=COST, start=START,
                                                     record_trades=True)
            dev_plain = float((c_ref - cp).abs().max())
            dev_part = float((ref_part - cq).abs().max())
            identity["plain_dev_gate%g" % g] = dev_plain
            identity["partial_dev_gate%g" % g] = dev_part
            if g == 0.0:
                identity["gate0_matches_engine"] = (dev_plain == 0.0 and dev_part == 0.0)
                identity["gate0_fullfee_matches_plain"] = float((cf - cp).abs().max()) <= 1e-15
            prow = split_profile(cp, cq, cn, cf, bars, n_part, "%s_gate%g" % (label, g), g, fees)
            prow["matches_r2572_runner"] = (dev_part <= 1e-12)
            prow["verdict"] = verdict(prow)
            ladder.append(prow)
            print("%s gate %-10g retention %.3f | cash %+7.3fpp | names %+7.3fpp "
                  "(drift %+7.3f / fee %+6.3f) | cash share %s | %s"
                  % (label, g, prow["cagr_retention"] or 0, prow["gap_cash_pp"],
                     prow["gap_names_pp"], prow["gap_names_drift_pp"],
                     prow["gap_names_fee_saved_pp"],
                     "n/a" if prow["cash_share_of_gap"] is None
                     else "%.3f" % prow["cash_share_of_gap"], prow["verdict"]), flush=True)
        identity["matches_r2572_runner"] = all(r["matches_r2572_runner"] for r in ladder)
        identity["plain_matches_engine"] = all(v == 0.0 for k, v in identity.items()
                                               if k.startswith("plain_dev_gate"))
        books_out[label] = {"n_hold": n_hold, "identity": identity, "split_ladder": ladder}

    company = {}
    for book, blk in books_out.items():
        row = [r for r in blk["split_ladder"] if abs(r["gate"] - COMPANY_GATE) < 1e-6]
        company[book] = row[0] if row else None

    out = {
        "schema": "etf_book_capacity_cash_vs_names/2",
        "regime_guard": "shadow (research face, no behaviour change)",
        "evidence_cutoff": cutoff,
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "prereg": PREREG,
        "params": {
            "books": [{"n_hold": n, "label": l} for n, l in BOOKS],
            "gates": GATES, "company_gate": COMPANY_GATE,
            "rebal": REBAL, "cost_per_side": COST, "pct_adv": PCT_ADV,
            "start": str(pd.Timestamp(START).date()),
            "universe_names": int(close.shape[1]), "price_flips_fixed": int(n_flip),
        },
        "books": books_out,
        "company_gate_read": company,
        "limits": [
            "same names fully invested is a counterfactual rescale (no leverage rail, no cost change)",
            "panel is the same one r2572 used: survivors only, 1545 debt-free names, one cutoff",
            "the plain arm pays cost on the intended turnover; the gated arm pays on what it trades",
            "the drift/fee split is curve-level (annualized minus annualized), not a per-bar attribution; "
            "the per-bar log identity still closes on cash + names only (r2641 convention)",
            "fee_saved is priced at the plain leg's fee schedule; a real desk may not get that schedule "
            "on the smaller traded notional",
            "no ticket, no adoption, not investment advice",
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("wrote %s (cutoff %s)" % (OUT, cutoff))
    for book, row in company.items():
        if row:
            print("%s @ company gate: retention %.3f, cash %+0.2fpp, names %+0.2fpp "
                  "(drift %+0.2fpp / fee_saved %+0.2fpp) -> %s"
                  % (book, row["cagr_retention"] or 0, row["gap_cash_pp"],
                     row["gap_names_pp"], row["gap_names_drift_pp"],
                     row["gap_names_fee_saved_pp"], row["verdict"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
