"""Can a NAME-LEVEL filter buy back the 8pp that the ranking gave away, without paying
what the position-level beta cap charged?

r2557 (`research/ETF_BOOK_DRAWDOWN_MECHANISM.md`) split the -25.93% of 2021-09-14 ->
2022-11-01 into a beta leg (-19.41pp) and a selection leg (-8.09pp) with two rulers that
agreed to 0.39pp, and showed the only lever it tried -- an ex-ante beta cap on the BOOK --
cuts the drawdown to -13.48% but charges 7.86pp of CAGR. It ended with the plain sentence
"the fix this points at is factor-side (residual momentum / stop-then-re-enter), not a
position cap; that head-to-head is the next round's measurement".

This face pays for that head-to-head. The engine is reused unchanged from
`etf_walkforward_capacity.run_book` (same eligibility mask, same cost*turnover, same
open->open fill, same N, same 20-bar clock); the ONLY thing swept is which names are
eligible to be picked. Two name-level repairs, each one parameter, each causal:

  own_trend  : a name is pickable only while its own close is above its own 120-bar mean
               (do not buy something that is still falling -- the re-entry half of
               "stop then re-enter")
  beta_veto  : a name is pickable only while its trailing 250-bar beta to the
               bond-free equal-weight universe is <= 1.0 (drop the names that carry more
               market than the book means to hold)

Both keep N35 names and the same score, so the number of holdings and the ranking
arithmetic are unchanged -- only the candidate set shrinks. A decision with fewer than N35
eligible names is skipped and counted, never padded (r2557 lesson: an arm that quietly
buys fewer names is not the same arm).

Control (frozen before the numbers): the `base` arm must reproduce `run_book` on the same
panel cell to 1e-9, or the run refuses to publish (verdict INPUT_DRIFT).

Verdict rule (frozen before the numbers, re-emitted in the receipt):
  RR1 the comparison window is the one r2557 named (2021-09-14 -> 2022-11-01); every arm's
      drawdown is read INSIDE that same window from its own running peak, so the arms are
      compared on one ruler, not on whichever window each one bottoms in.
  RR2 a repair "pays" only if it cuts the in-window drawdown by >= 5.0pp AND costs less
      than 1.5pp of full-window CAGR (the beta cap cost 7.86pp; anything at that price is
      the same trade under a new name).
  RR3 if the best arm cuts >= 5.0pp but charges >= 1.5pp -> REPAIR_COSTS_LIKE_BETA_CAP;
      if the best arm cuts < 2.0pp -> REPAIR_IS_NOT_THE_LEVER; 2.0..5.0pp -> PARTIAL.
  RR4 the skip rate is published per arm: a repair that mostly refuses to hold the book is
      a cash position in disguise and must be named as one.

Nothing here is a new backtest: same panel, same score, same cost, one eligibility mask.
Exploratory: no preregistration, no admission claim.

  python scripts/etf_book_resid_repair.py run [--bp=8]
  python scripts/etf_book_resid_repair.py run --check
  python scripts/etf_book_resid_repair.py --selftest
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
from config import PATHS

import face_input_gate as FIG                            # noqa: E402  bar + pin rulers

# r2856: r2854 re-ran this face on a moved panel and got DRIFT -- its check only re-added
# its own arithmetic and had no pin. Same two rulers r2855 put on the width face.
INPUTS = [
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
]

N_HOLD = 35
REBAL = 20
COST_MAIN = 0.0008
ENGINE_TOL = 1e-9
ARMS = ("base", "own_trend", "beta_veto")
DEEP_START = pd.Timestamp("2021-09-14")
DEEP_END = pd.Timestamp("2022-11-01")
RR_PAY_PP = 5.0
RR_NOT_LEVER_PP = 2.0
RR_CAGR_COST_PP = 1.5
TREND_WIN = 120
BETA_WIN = 250
BETA_MAX = 1.0

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_resid_repair.json")


def market_returns(close):
    """Bond-free equal-weight daily return of the ETF universe -- the market proxy.

    Equal weight rather than 510300 because the arms must be compared on the panel they
    trade, not on an index that is itself one of the candidates.
    """
    ret = close.pct_change()
    return ret.mean(axis=1)


def beta_panel(close):
    """Trailing 250-bar beta of each name to the equal-weight market, causal per bar."""
    ret = close.pct_change()
    mkt = ret.mean(axis=1)
    var = mkt.rolling(BETA_WIN, min_periods=BETA_WIN // 2).var()
    beta = pd.DataFrame(index=close.index, columns=close.columns, dtype=float)
    for c in close.columns:
        cov = ret[c].rolling(BETA_WIN, min_periods=BETA_WIN // 2).cov(mkt)
        beta[c] = cov / var
    return beta


def mask_for(arm, close, beta):
    """Boolean eligibility mask; True = pickable. Never raises, never widens the book."""
    if arm == "base":
        return pd.DataFrame(True, index=close.index, columns=close.columns)
    if arm == "own_trend":
        ma = close.rolling(TREND_WIN, min_periods=TREND_WIN).mean()
        return close > ma
    if arm == "beta_veto":
        return beta <= BETA_MAX
    raise ValueError("unknown arm %r" % (arm,))


def run_book_masked(close, openp, amt, score, mask, rebal=REBAL, n_hold=N_HOLD,
                    cost=COST_MAIN, start=W.START):
    """`etf_walkforward_capacity.run_book` with one added conjunct on the score's support."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig & mask.reindex_like(score).fillna(False))
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, skips, n_rebal = [], 0, 0
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                n_rebal += 1
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                held = w
            else:
                skips += 1
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))

    ser = pd.Series(dict(curve)).sort_index()
    info = {"rebalances": n_rebal, "skips": skips,
            "skip_rate": round(skips / (skips + n_rebal), 4) if (skips + n_rebal) else 0.0}
    return ser, info


def window_dd(ser, start=DEEP_START, end=DEEP_END):
    """Drawdown read inside one fixed window, from that window's own running peak."""
    w = ser[(ser.index >= start) & (ser.index <= end)]
    if len(w) < 3:
        return None
    return float((w / w.cummax() - 1.0).min())


def verdict_for(rows):
    """RR1/RR2/RR3/RR4 as frozen at the top of this file. Reads the repair arms only."""
    base = next((r for r in rows if r["arm"] == "base"), None)
    arms = [r for r in rows if r["arm"] != "base"]
    if base is None or not arms or base.get("window_dd") is None:
        return {"verdict": "NO_ARMS", "why": "base arm or its window drawdown is missing"}
    best = max(arms, key=lambda r: (r["window_dd"] if r["window_dd"] is not None else -9.9))
    if best.get("window_dd") is None:
        return {"verdict": "NO_ARMS", "why": "no repair arm produced a window drawdown"}
    gain_pp = (best["window_dd"] - base["window_dd"]) * 100.0
    cagr_pp = (best["cagr"] - base["cagr"]) * 100.0
    if gain_pp >= RR_PAY_PP and cagr_pp > -RR_CAGR_COST_PP:
        verdict = "REPAIR_PAYS"
    elif gain_pp >= RR_PAY_PP:
        verdict = "REPAIR_COSTS_LIKE_BETA_CAP"
    elif gain_pp >= RR_NOT_LEVER_PP:
        verdict = "REPAIR_PARTIAL"
    else:
        verdict = "REPAIR_IS_NOT_THE_LEVER"
    return {
        "verdict": verdict,
        "baseline": {k: base.get(k) for k in ("window_dd", "cagr", "maxdd", "sharpe",
                                             "skip_rate")},
        "best_arm": {k: best.get(k) for k in ("arm", "window_dd", "cagr", "maxdd", "sharpe",
                                              "skip_rate")},
        "window_dd_gain_pp": round(gain_pp, 4),
        "cagr_change_pp": round(cagr_pp, 4),
        "window": [str(DEEP_START.date()), str(DEEP_END.date())],
        "beta_cap_reference": {"verdict": "BETA_CAP_DOES_NOT_PAY_FOR_ITSELF",
                               "window_dd_pp_from_r2557": 12.44,
                               "cagr_pp_from_r2557": -7.86},
    }


def run(bp=8, out_path=OUT_JSON):
    cost = bp / 1e4
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    beta = beta_panel(close[cols])
    cutoff = str(pd.Timestamp(openp.index.max()).date())
    print("universe", len(cols), "cutoff", cutoff, flush=True)

    rows = []
    for arm in ARMS:
        mask = mask_for(arm, close[cols], beta)
        ser, info = run_book_masked(close[cols], openp[cols], amt[cols], score, mask,
                                    rebal=REBAL, n_hold=N_HOLD, cost=cost)
        m = A.stats2(ser, arm)
        live = mask.loc[mask.index >= pd.Timestamp(W.START)]
        share = round(float(live.to_numpy(dtype=float).mean()), 4) if len(live) else None
        row = {
            "arm": arm,
            "cagr": m["cagr"], "sharpe": m["sharpe"], "maxdd": m["maxdd"],
            "window_dd": window_dd(ser),
            "pickable_share": share,
            "skip_rate": info["skip_rate"], "rebalances": info["rebalances"],
            "skips": info["skips"],
        }
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

    # Control: the base arm must BE run_book. Re-derive rather than trust the loop.
    ctrl_ser, _ = W.run_book(close[cols], openp[cols], amt[cols], score, REBAL, N_HOLD, cost=cost)
    base_ser, _ = run_book_masked(close[cols], openp[cols], amt[cols], score,
                                  mask_for("base", close[cols], beta),
                                  rebal=REBAL, n_hold=N_HOLD, cost=cost)
    dev = float(np.max(np.abs(ctrl_ser.values - base_ser.reindex(ctrl_ser.index).values)))
    identity = {"identical": dev <= ENGINE_TOL, "max_abs_curve_dev": dev,
                "cell": "N%d_R%d" % (N_HOLD, REBAL)}

    body = verdict_for(rows)
    out = {
        "evidence_cutoff": cutoff,
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "universe": len(cols),
        "n_hold": N_HOLD, "rebal": REBAL, "cost_bp_side": bp,
        "arms": list(ARMS),
        "rows": rows,
        "engine_identity": identity,
        "verdict_block": body,
        "verdict": body["verdict"],
        "notes": [
            "window_dd is each arm's own drawdown INSIDE 2021-09-14 -> 2022-11-01, read from "
            "that window's running peak, so the arms share one ruler (RR1).",
            "pickable_share is the share of name-days the mask left eligible; a low share "
            "means the arm is mostly cash and must be read as one (RR4).",
            "skip_rate counts decisions with fewer than N_HOLD eligible names; those "
            "decisions hold the previous book unchanged, they are not padded.",
            "own_trend and beta_veto change WHICH names are pickable, not how much exposure "
            "the book takes -- the position-level beta cap r2557 priced stays priced.",
            "beta uses a trailing 250-bar window against the equal-weight bond-free "
            "universe; it is causal at each decision.",
        ],
    }
    if not identity["identical"]:
        out["verdict"] = "INPUT_DRIFT"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("verdict", "verdict_block", "engine_identity")},
                     ensure_ascii=False, indent=1))
    print("saved", out_path)
    return out


def check(out_path=OUT_JSON):
    """Re-derive the verdict from the published rows; refuse if the arithmetic moved."""
    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    stale = FIG.stale_reasons(doc, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    problems = []
    rows = doc.get("rows") or []
    if len(rows) != len(ARMS):
        problems.append("rows=%d expected=%d" % (len(rows), len(ARMS)))
    if not doc.get("engine_identity", {}).get("identical"):
        problems.append("engine identity does not hold -- the face is not publishable")
    body = verdict_for(rows)
    if body["verdict"] != doc.get("verdict_block", {}).get("verdict"):
        problems.append("verdict re-derives to %s, published %s"
                        % (body["verdict"], doc.get("verdict_block", {}).get("verdict")))
    # a repair arm that refuses most of its decisions is a cash book; the face must say so
    for r in rows:
        if r["arm"] != "base" and r.get("skip_rate", 0.0) > 0.5:
            problems.append("%s skips %.1f%% of its decisions -- read it as cash, not a filter"
                            % (r["arm"], r["skip_rate"] * 100.0))
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "window_dd_gain_pp": doc.get("verdict_block", {}).get("window_dd_gain_pp")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def _synth_panel(n_bars=420, n_names=10):
    """Long enough for TREND_WIN/BETA_WIN and for a decision (E.MIN_HIST = 120)."""
    idx = pd.bdate_range("2021-01-04", periods=n_bars)
    rng = np.random.default_rng(11)
    cols = ["S%02d" % i for i in range(n_names)]
    rets = rng.normal(0.0004, 0.012, (n_bars, n_names))
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + rets, axis=0), index=idx, columns=cols)
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(1e8, index=idx, columns=cols)
    return close, openp, amt


def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        assert cond, msg
        legs += 1

    close, openp, amt = _synth_panel()
    beta = beta_panel(close)
    # L1 base mask is all-True and every other arm only ever subtracts
    mb = mask_for("base", close, beta)
    chk(bool(mb.to_numpy().all()), "base mask must not filter anything")
    for arm in ("own_trend", "beta_veto"):
        m = mask_for(arm, close, beta)
        chk(bool((m.to_numpy() <= mb.to_numpy()).all()), "%s must be a conjunct" % arm)
    # L2 the base arm is exactly run_book. Start after E.MIN_HIST bars, otherwise the first
    # decisions are skipped for lack of history and the identity leg means nothing.
    sc = close.pct_change(20)
    st = close.index[E.MIN_HIST + 5]
    a_ser, _ = W.run_book(close, openp, amt, sc, 5, 4, cost=0.001, start=st)
    b_ser, info = run_book_masked(close, openp, amt, sc, mask_for("base", close, beta),
                                  rebal=5, n_hold=4, cost=0.001, start=st)
    chk(float(np.max(np.abs(a_ser.values - b_ser.reindex(a_ser.index).values))) < 1e-9,
        "base is run_book")
    chk(info["skips"] == 0, "an all-True mask cannot skip: %s" % info)
    # L3 a mask that admits too few names skips instead of padding the book
    thin = pd.DataFrame(False, index=close.index, columns=close.columns)
    thin[["S00", "S01"]] = True
    _, info_thin = run_book_masked(close, openp, amt, sc, thin, rebal=5, n_hold=4, cost=0.001,
                                   start=st)
    chk(info_thin["skips"] > 0 and info_thin["rebalances"] == 0,
        "thin mask must skip, not pad: %s" % info_thin)
    # L4 window_dd reads inside the window from THAT window's own peak: a higher peak
    # sitting outside the window must not be borrowed (that would print -0.55 instead of
    # -0.25 and make every arm look worse than it is).
    idx4 = pd.bdate_range("2021-09-01", periods=40)
    vals4 = np.concatenate([np.full(10, 2.0), np.linspace(1.2, 0.9, 20), np.linspace(0.9, 1.3, 10)])
    ser4 = pd.Series(vals4, index=idx4)
    dd = window_dd(ser4, idx4[10], idx4[29])
    chk(dd is not None and abs(dd - (-0.25)) < 1e-9,
        "window dd must use the window's own peak: %s" % dd)
    # L5 four verdict states, and the drawdowns are negative so 'best' is the largest
    def row(arm, wdd, cagr=0.13, skip=0.0):
        return {"arm": arm, "window_dd": wdd, "cagr": cagr, "maxdd": -0.26,
                "sharpe": 1.0, "skip_rate": skip}
    base = row("base", -0.259)
    chk(verdict_for([base, row("own_trend", -0.19)])["verdict"] == "REPAIR_PAYS", "pays")
    chk(verdict_for([base, row("own_trend", -0.19, cagr=0.10)])["verdict"]
        == "REPAIR_COSTS_LIKE_BETA_CAP", "costs like beta cap")
    chk(verdict_for([base, row("own_trend", -0.23)])["verdict"] == "REPAIR_PARTIAL", "partial")
    chk(verdict_for([base, row("own_trend", -0.25)])["verdict"]
        == "REPAIR_IS_NOT_THE_LEVER", "not the lever")
    # L5b the shallowest arm wins across three arms (the r2563 min()-on-negatives bug)
    v = verdict_for([base, row("own_trend", -0.2562), row("beta_veto", -0.1888)])
    chk(v["best_arm"]["arm"] == "beta_veto" and abs(v["window_dd_gain_pp"] - 7.02) < 1e-6,
        "shallowest wins -> %s" % v["best_arm"])
    # L6 beta_panel is trailing-only: perturbing the future must not move a past beta
    b_far = float(beta["S00"].iloc[300])
    close2 = close.copy()
    close2.iloc[301:] = close2.iloc[301:] * 1.5
    beta2 = beta_panel(close2)
    chk(abs(b_far - float(beta2["S00"].iloc[300])) < 1e-12,
        "beta at bar 300 must not see bar 301+")
    # L7 own_trend mask really is close > 120-bar mean
    ma = close.rolling(TREND_WIN, min_periods=TREND_WIN).mean()
    m = mask_for("own_trend", close, beta)
    probe = m.index[-1]
    chk(bool(m.loc[probe].equals(close.loc[probe] > ma.loc[probe])), "own_trend is close>ma")
    # L8 the face gate (r2856): the two rulers r2855 put on the width face -- bar + pin.
    pb = "2026-12-11"
    cur = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(cur, INPUTS, script=__file__, panel=pb) == [],
        "a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(cur, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(cur, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "a face without a pin map says NO_INPUT_FINGERPRINT")
    _moved = dict(cur, inputs_digest=dict(cur[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16}))
    chk(any("moved" in x for x in FIG.stale_reasons(
        _moved, INPUTS, script=__file__, panel=pb)),
        "a moved input is caught by the pin, not the bar")
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if not args or args[0] != "run":
        print(__doc__)
        return 2
    bp = 8
    out_path = OUT_JSON
    for a in args[1:]:
        if a.startswith("--bp="):
            bp = int(float(a.split("=", 1)[1]))
        elif a.startswith("--out="):
            out_path = a.split("=", 1)[1]
    if "--check" in args:
        return check(out_path)
    run(bp=bp, out_path=out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
