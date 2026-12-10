"""Does the published book depend on a rebalance nobody performs?

The engine (`etf_robust_pf.open_to_open_equity`) books each bar's return as
`sum(w_i * r_i)` with `w` held at the decision weights for every bar of the
holding period. A real book's weights drift with prices between rebalances:
the name that runs up becomes a bigger slice. So the published curve is a
**constant-weight** (implicitly daily-rebalanced) portfolio, and the difference
is the classic diversification / rebalancing return, harvested for free.

This face measures that difference on the production candidate (bond-free,
8% vol target, 5 names, 20-day rebalance, entry_lag=1) and prices it in CNY at
20M. It does not change the engine and does not re-implement selection: it
consumes the engine's own decision list (diag) and replays two accrual
conventions over the same decisions.

Pre-declared verdict rule (file head, never edited after the first run):
    bias_pp = cagr(constant weights) - cagr(drifting weights), gross of cost
    |bias_pp| < 0.10  -> CONVENTION_IS_IMMATERIAL      (< 20k CNY/yr at 20M)
    bias_pp >= 0.10  -> PUBLISHED_IS_OPTIMISTIC_BY_THE_REBALANCE_BONUS
    bias_pp <= -0.10 -> DRIFT_BEATS_THE_TARGET_BOOK

Self-check (the reason to trust the replay at all): the constant-weight replay
is asserted against the engine's own zero-cost curve, not against a comment.

usage:
    python scripts/etf_book_rebalance_convention_bias.py run
    python scripts/etf_book_rebalance_convention_bias.py check
    python scripts/etf_book_rebalance_convention_bias.py --selftest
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
                   "results", "etf_book_rebalance_convention_bias.json")
REBAL = 20
N_HOLD = 5
COST = 0.0010
VOL_TARGET = 0.08
CAPITAL = 20_000_000.0
THRESH_PP = 0.10

ARMS = {
    "constant_weight_published_convention": "target weights re-anchored every bar (what the engine books)",
    "drifting_weights_real_book": "weights drift with prices until the next 20-day decision",
}


def _dates(close):
    return [d for d in close.index if d >= pd.Timestamp("2020-01-01")]


def replay(decisions, dates, op, rebal=REBAL, drift=False):
    """Replay the engine's own decisions under one accrual convention.

    decisions: list of {"date": iso, "book": [...], "scale": float} in decision order.
    drift=False re-anchors to the target weights on every bar (engine behaviour).
    """
    di = 0
    equity = 1.0
    held = {}
    target = {}
    pending = None
    curve = []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            if di >= len(decisions):
                break
            row = decisions[di]
            if str(d.date()) != row["date"]:
                raise ValueError("decision list out of step at %s (row %s)" % (d.date(), row["date"]))
            di += 1
            book = list(row["book"])
            w = {p: float(row["scale"]) / len(book) for p in book}
            pending = w
        if held and not drift:
            held = dict(target)   # engine convention: back to the decision weights every bar
        if held:
            rets = {}
            for p, wt in held.items():
                a, b = op.at[d, p], op.at[nxt, p]
                if np.isfinite(a) and np.isfinite(b) and a > 0:
                    rets[p] = b / a - 1.0
            port = sum(held[p] * rets.get(p, 0.0) for p in held)
            equity *= (1.0 + port)
            if drift and abs(1.0 + port) > 1e-12:
                held = {p: held[p] * ((1.0 + rets.get(p, 0.0)) / (1.0 + port)) for p in held}
        if pending is not None:
            held = pending
            target = dict(pending)
            pending = None
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index()


def arm_stats(ser):
    return A.stats2(ser, "arm")


def verdict_of(bias_pp):
    if abs(bias_pp) < THRESH_PP:
        return "CONVENTION_IS_IMMATERIAL"
    if bias_pp > 0:
        return "PUBLISHED_IS_OPTIMISTIC_BY_THE_REBALANCE_BONUS"
    return "DRIFT_BEATS_THE_TARGET_BOOK"


def build_decisions(close, openp, amt, sc, diag):
    return [{"date": r["date"], "book": list(r["book"]), "scale": float(r["scale"])}
            for r in diag if r.get("book")]


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    diag = []
    gross_pub, _turn = R.open_to_open_equity(
        close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD, 0.0,
        vol_target=VOL_TARGET, entry_lag=1, diag=diag)
    net_pub, _t2 = R.open_to_open_equity(
        close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD, COST,
        vol_target=VOL_TARGET, entry_lag=1)
    decisions = build_decisions(close, openp, amt, sc, diag)
    dates = _dates(openp[cols])
    const = replay(decisions, dates, openp[cols], drift=False)
    drift = replay(decisions, dates, openp[cols], drift=True)

    # the replay must be the engine, not a lookalike
    common = const.index.intersection(gross_pub.index)
    if len(common) < 40:
        raise SystemExit("replay/engine overlap too short: %d bars" % len(common))
    rel = float(np.max(np.abs(const[common].values / gross_pub[common].values - 1.0)))

    a_const, a_drift, a_net = arm_stats(const), arm_stats(drift), arm_stats(net_pub)
    bias_pp = round((a_const["cagr"] - a_drift["cagr"]) * 100.0, 4)
    verdict = verdict_of(bias_pp)
    by_year = {}
    for y in sorted(set(const.index.year)):
        c = const[const.index.year == y]
        dr = drift[drift.index.year == y]
        if len(c) > 30 and len(dr) > 30:
            by_year[str(y)] = round((float(c.iloc[-1] / c.iloc[0] - 1.0)
                                     - float(dr.iloc[-1] / dr.iloc[0] - 1.0)) * 100.0, 4)
    face = {
        "schema": "etf-book-rebalance-convention-bias/v1",
        "evidence_cutoff": str(close.index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {"rebal": REBAL, "n_hold": N_HOLD, "vol_target": VOL_TARGET,
                   "entry_lag": 1, "cost": COST, "capital_cny": CAPITAL,
                   "members": len(cols), "flips_repaired": int(n_flip),
                   "decisions": len(decisions)},
        "arms": {"constant_weight": a_const, "drifting_weights": a_drift,
                 "published_net": a_net},
        "bias_pp_per_year": bias_pp,
        "bias_cny_per_year_at_capital": round(bias_pp / 100.0 * CAPITAL, 0),
        "bias_by_year_pp": by_year,
        "years_positive": int(sum(1 for v in by_year.values() if v > 0)),
        "years_measured": len(by_year),
        "verdict": verdict,
        "replay_engine_max_rel_gap": rel,
        "read": ("A constant-weight portfolio earns the diversification return for free; "
                 "a real book only collects it at the next rebalance. bias_pp is gross of cost, "
                 "so it is the size of the convention, not a claim about net money. "
                 "Cost turnover under drift is slightly different from the engine's "
                 "target-to-target turnover and is NOT repriced here."),
        "sources": ["scripts/etf_robust_pf.py::open_to_open_equity",
                    "scripts/etf_composite_pf.py::build_panel/build_score",
                    "scripts/etf_equity_alpha.py::stats2"],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=2)
    print(json.dumps({"verdict": verdict, "bias_pp": bias_pp,
                      "const_cagr": a_const.get("cagr"), "drift_cagr": a_drift.get("cagr"),
                      "net_cagr": a_net.get("cagr"), "replay_gap": rel,
                      "cny": face["bias_cny_per_year_at_capital"]}, ensure_ascii=False))
    if rel > 1e-9:
        raise SystemExit("REPLAY MISMATCH: constant-weight replay != engine (rel %.3e)" % rel)
    return 0


def check():
    if not os.path.exists(OUT):
        print("STALE: no published face")
        return 1
    face = json.load(open(OUT, encoding="utf-8"))
    a = face["arms"]["constant_weight"]
    d = face["arms"]["drifting_weights"]
    bias = round((a["cagr"] - d["cagr"]) * 100.0, 4)
    problems = []
    if abs(bias - face["bias_pp_per_year"]) > 1e-6:
        problems.append("CHECK FAILED: bias_pp %r != recomputed %r" % (face["bias_pp_per_year"], bias))
    if face["verdict"] != verdict_of(bias):
        problems.append("CHECK FAILED: verdict %r != rule %r" % (face["verdict"], verdict_of(bias)))
    if float(face.get("replay_engine_max_rel_gap", 1.0)) > 1e-9:
        problems.append("CHECK FAILED: replay never proved equal to the engine")
    if problems:
        for p in problems:
            print(p)
        return 1
    print("check OK: verdict=%s bias_pp=%.4f years_positive=%d/%d replay_gap=%.2e"
          % (face["verdict"], bias, face["years_positive"], face["years_measured"],
             face["replay_engine_max_rel_gap"]))
    return 0


def _synthetic(shape="ramp"):
    idx = pd.bdate_range("2021-01-01", periods=81)
    if shape == "ramp":
        a = np.linspace(1.0, 2.0, 81)          # one trend, one flat
    else:
        a = np.array([1.0 + 0.20 * (1 if i % 2 else -1) for i in range(81)])  # oscillation
    op = pd.DataFrame({"A": a, "B": np.full(81, 1.0)}, index=idx)
    dates = list(idx)
    decisions = []
    for i in range(0, 80, 20):
        decisions.append({"date": str(dates[i].date()), "book": ["A", "B"], "scale": 1.0})
    return decisions, dates, op


def selftest():
    ok = 0
    fail = []
    decisions, dates, op = _synthetic("ramp")
    const = replay(decisions, dates, op, drift=False)
    drift = replay(decisions, dates, op, drift=True)
    # L1: a re-anchored 50/50 book compounds 0.5*r each bar -- it is NOT half of the
    # final level, it is the product of the path. entry_lag=1: the decision is read on
    # bar 0's close, the book is owned from bar 1's open, so the first booked return is
    # the bar 1 -> bar 2 leg (r[2] in pct-change indexing).
    r = op["A"].pct_change().fillna(0.0).values
    want = float(np.prod(1.0 + 0.5 * r[2:]))
    final_const = float(const.iloc[-1] / const.iloc[0])
    if abs(final_const - want) < 1e-9:
        ok += 1
    else:
        fail.append("L1 re-anchored book %.9f != product of path %.9f" % (final_const, want))
    # L2a: on a monotone ramp the DRIFTED book must beat the re-anchored one -- the
    # winner's slice keeps compounding instead of being trimmed back to half.
    final_drift = float(drift.iloc[-1] / drift.iloc[0])
    if final_drift > final_const + 1e-9:
        ok += 1
    else:
        fail.append("L2a drifted book should lead on a ramp (%.9f vs %.9f)"
                    % (final_drift, final_const))
    # L2b: the reverse must hold on an oscillating leg -- trimming back to half each bar
    # harvests the swing, so the re-anchored book leads. This pins the sign both ways.
    osc = _synthetic("osc")
    c2 = replay(*osc, drift=False)
    d2 = replay(*osc, drift=True)
    if float(c2.iloc[-1] / c2.iloc[0]) > float(d2.iloc[-1] / d2.iloc[0]) + 1e-9:
        ok += 1
    else:
        fail.append("L2b re-anchored book should lead on an oscillator (%.9f vs %.9f)"
                    % (float(c2.iloc[-1] / c2.iloc[0]), float(d2.iloc[-1] / d2.iloc[0])))
    if verdict_of(0.05) == "CONVENTION_IS_IMMATERIAL":
        ok += 1
    else:
        fail.append("L3 threshold arm broken")
    if verdict_of(0.25) == "PUBLISHED_IS_OPTIMISTIC_BY_THE_REBALANCE_BONUS":
        ok += 1
    else:
        fail.append("L4 positive arm broken")
    if verdict_of(-0.25) == "DRIFT_BEATS_THE_TARGET_BOOK":
        ok += 1
    else:
        fail.append("L5 negative arm broken")
    # replay must raise when the decision list and the calendar disagree
    bad = [dict(decisions[0], date="1999-01-01")] + decisions[1:]
    try:
        replay(bad, dates, op)
        fail.append("L6 out-of-step decisions accepted silently")
    except ValueError:
        ok += 1
    # scale must shrink the book: half-size book ends between 1.0 and full-size
    half = [dict(x, scale=0.5) for x in decisions]
    h = replay(half, dates, op)
    if 1.0 < float(h.iloc[-1] / h.iloc[0]) < final_const:
        ok += 1
    else:
        fail.append("L7 half-size book not between flat and full")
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
