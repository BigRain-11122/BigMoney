"""What does the capacity a bigger book needs actually cost in the price?

r2566 and r2567 priced *whether* a book fits a size: at the 2e8 floor the N35 book clears the
company's 20m gate on every rebalance and still earns 4.71% -- but every number on that face is
charged a flat 8bp/side and nothing else. "It fits" and "it is free" are different sentences, and
the gap between them is the market impact of the orders that fit.

This face prices that gap with the standard square-root law, and it does not re-implement the
engine: the per-name trade is read off `W.run_book(record_trades=True)`, converted into a
traded-value-weighted per-side bp number, and fed back into the same `W.run_book(cost=...)`.

    participation_i = size * |delta_i| / amt_i           (amt = 20d median close*volume, the same panel)
    impact_i        = k * sigma_i * sqrt(min(participation_i, P_CAP))     (price fraction)
    side_cost_bp    = 1e4 * (flat_cost + k * sum|delta_i| * sigma_i * sqrt(p_i) / sum|delta_i|)

Three caveats are structural, not cosmetic, and they are printed on the face:

  (1) k is NOT calibrated here. There is no micro-data on this machine for 1,545 ETFs, so k is
      read from the published range (0.3 / 0.5 / 1.0) and every verdict is required to hold
      across all three. A single k would be a made-up number wearing a percent sign.
  (2) sigma is the name's own 60-day trailing daily return std, taken strictly before the
      decision bar -- no full-sample sigma, no look-ahead.
  (3) the square-root law saturates; participation above P_CAP is clamped and *counted*, so a
      book that would trade 40% of a name's daily value is not quietly priced as if it could.

The question is not "is there an optimal size" -- impact only ever adds cost, so the answer to
that is trivially "as small as possible". The question is: at the sizes r2566 said fit, how much
of the printed return survives being charged for the fitting.

Exploratory: one panel, one cutoff, N5/N35, R20. No prereg, no adoption, not investment advice.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_walkforward_capacity as W
import etf_book_top5_pricing as P
import etf_book_capacity_floor_book as F

FLAT_COST = W.COST
REBAL = F.REBAL
START = W.START
BOOKS = [(5, "N5"), (35, "N35")]
# the sizes r2566/r2567 argued about, in CNY of book NAV
SIZES = [5e7, 1e8, 2e8, 4e8, 8e8]
KS = [0.3, 0.5, 1.0]
P_CAP = 0.25
SIG_WIN = 60
SIG_MIN = 30
OUT = os.path.join("results", "etf_book_capacity_impact_pricing.json")

PREREG = {
    "question": ("r2566/r2567 say which sizes a book fits, all charged a flat 8bp/side. What "
                 "remains of those returns once the orders that fit are charged the impact of "
                 "fitting them?"),
    "impact_form": "impact_i = k * sigma_i * sqrt(min(size*|delta_i|/amt_i, P_CAP))",
    "k_values": KS,
    "k_provenance": ("square-root-law coefficient read from the published range (0.3/0.5/1.0); "
                     "NOT calibrated here -- no micro-data for 1,545 ETFs on this machine"),
    "sigma": "name's own 60d trailing daily return std, min 30 obs, strictly before the bar",
    "participation_cap": P_CAP,
    "side_cost": ("flat 8bp/side + traded-value-weighted impact; the weighted number is fed back "
                  "into the same W.run_book(cost=...), so the engine and the picks are unchanged"),
    "verdicts": {
        "IMPACT_SECOND_ORDER_AT_THESE_SIZES": (
            "at k=1.0 the largest size keeps >=90% of the flat-cost CAGR for both books: the "
            "capacity debate is about fitting, not about paying"),
        "IMPACT_DOMINATES_AT_SIZE": (
            "at k=1.0 the largest size keeps <50% of the flat-cost CAGR for both books: the "
            "fitting cost is the story, not the fit"),
        "IMPACT_COSTS_SIZE_DEPENDENTLY": (
            "the two books disagree, or retention sits between 50% and 90%"),
    },
    "robustness_rule": ("a verdict is only printed as robust if all three k give the same family; "
                        "otherwise the face prints K_DEPENDENT and the three numbers"),
    "no_optimum_claim": ("impact only adds cost and the picks do not move with size, so net CAGR "
                         "is monotonically non-increasing in size by construction. This face does "
                         "NOT claim to find an optimal size; it prices the sizes already argued."),
    "disclosure": ("the flat-cost column is reproduced from the same engine call, so any gap vs "
                   "r2566/r2567 is a cost-caliber difference, not a book difference"),
}


def trailing_sigma(close, win=SIG_WIN, min_obs=SIG_MIN):
    ret = close.pct_change()
    return ret.rolling(win, min_periods=min_obs).std()


def book_trades(close, openp, amt, score, n_hold, floor=0.0):
    if floor and floor > 0:
        curve, trades = F.run_book_capped(close, openp, amt, score, REBAL, n_hold,
                                         floor_cny=float(floor), cost=FLAT_COST,
                                         start=START, record_trades=True)
        return curve, trades
    curve, trades = W.run_book(close, openp, amt, score, REBAL, n_hold,
                              cost=FLAT_COST, start=START, record_trades=True)
    return curve, trades


def rerun(close, openp, amt, score, n_hold, floor, side):
    if floor and floor > 0:
        c, _ = F.run_book_capped(close, openp, amt, score, REBAL, n_hold, floor_cny=float(floor),
                                 cost=side, start=START, record_trades=False)
        return c
    c, _ = W.run_book(close, openp, amt, score, REBAL, n_hold, cost=side, start=START,
                      record_trades=False)
    return c


def per_trade_impact(trade, amt, sigma, size, k, p_cap=P_CAP):
    """One rebalance: traded-value-weighted impact bp and its diagnostics."""
    dt = trade["date"]
    amt_row = amt.loc[dt] if dt in amt.index else None
    sig_row = sigma.loc[dt] if dt in sigma.index else None
    tot = 0.0
    traded = 0.0
    worst_bp = 0.0
    worst_name = None
    worst_p = 0.0
    parts = []
    n_sat = 0
    n_unpriced = 0
    for name, dl in trade["delta"].items():
        ad = float(abs(dl))
        if ad <= 0.0:
            continue
        a = float(amt_row.get(name, np.nan)) if amt_row is not None else np.nan
        if not np.isfinite(a) or a <= 0:
            # no traded-value reading -> the name cannot be a measured constraint;
            # same law as P.rebalance_capacity, but counted so it is not silent
            n_unpriced += 1
            continue
        p = size * ad / a
        parts.append(p)
        if p > p_cap:
            n_sat += 1
        s = float(sig_row.get(name, np.nan)) if sig_row is not None else np.nan
        if not np.isfinite(s) or s <= 0:
            s = 0.0
        bp = k * s * np.sqrt(min(p, p_cap)) * 1e4
        tot += ad * bp
        traded += ad
        if bp > worst_bp:
            worst_bp = bp
            worst_name = name
            worst_p = p
    avg = tot / traded if traded > 0 else 0.0
    return {
        "date": str(pd.Timestamp(dt).date()),
        "avg_impact_bp": avg,
        "worst_impact_bp": worst_bp,
        "worst_name": worst_name,
        "worst_participation": worst_p,
        "n_saturated": n_sat,
        "n_unpriced": n_unpriced,
        "participation_p50": float(np.median(parts)) if parts else None,
        "participation_p95": float(np.percentile(parts, 95)) if parts else None,
    }


def book_impact(trades, amt, sigma, size, k):
    rows = [per_trade_impact(t, amt, sigma, size, k) for t in trades]
    if not rows:
        return {"avg_impact_bp": 0.0, "worst_trade": None, "max_participation_p95": 0.0,
                "total_saturated": 0, "total_unpriced": 0, "n_trades": 0, "rows": []}
    w = np.array([1.0] * len(rows))
    avg = float(np.average([r["avg_impact_bp"] for r in rows], weights=w))
    return {
        "avg_impact_bp": avg,
        "worst_trade": max(rows, key=lambda r: r["worst_impact_bp"]),
        "max_participation_p95": max((r["participation_p95"] or 0.0) for r in rows),
        "total_saturated": int(sum(r["n_saturated"] for r in rows)),
        "total_unpriced": int(sum(r["n_unpriced"] for r in rows)),
        "n_trades": len(rows),
        "rows": rows,
    }


def cagr(curve):
    if curve is None or len(curve) < 2:
        return float("nan")
    yrs = (curve.index[-1] - curve.index[0]).days / 365.25
    if yrs <= 0:
        return float("nan")
    g = curve.iloc[-1] / curve.iloc[0]
    return float(g ** (1.0 / yrs) - 1.0)


def maxdd(curve):
    if curve is None or len(curve) < 2:
        return float("nan")
    peak = curve.cummax()
    return float((curve / peak - 1.0).min())


def run_face(close, openp, amt, score, sigma):
    out = {
        "flat_cost_side": FLAT_COST,
        "flat_cost_bp": FLAT_COST * 1e4,
        "sizes": SIZES,
        "k_values": KS,
        "participation_cap": P_CAP,
        "books": {},
    }
    for n_hold, label in BOOKS:
        curve0, trades = book_trades(close, openp, amt, score, n_hold)
        base_cagr = cagr(curve0)
        base_dd = maxdd(curve0)
        book = {
            "n_hold": n_hold,
            "n_trades": len(trades),
            "flat_cagr": base_cagr,
            "flat_maxdd": base_dd,
            "flat_final": float(curve0.iloc[-1]),
            "sizes": [],
        }
        for size in SIZES:
            row = {"size_cny": size}
            for k in KS:
                imp = book_impact(trades, amt, sigma, size, k)
                side = FLAT_COST + imp["avg_impact_bp"] / 1e4
                c = rerun(close, openp, amt, score, n_hold, 0.0, side)
                net = cagr(c)
                row["k_%g" % k] = {
                    "impact_bp_side": imp["avg_impact_bp"],
                    "side_cost_bp": side * 1e4,
                    "net_cagr": net,
                    "retention": (net / base_cagr) if base_cagr not in (0.0,) and np.isfinite(base_cagr) else None,
                    "net_maxdd": maxdd(c),
                    "worst_impact_bp": imp["worst_trade"]["worst_impact_bp"] if imp.get("worst_trade") else 0.0,
                    "worst_name": imp["worst_trade"]["worst_name"] if imp.get("worst_trade") else None,
                    "worst_participation": imp["worst_trade"]["worst_participation"] if imp.get("worst_trade") else 0.0,
                    "max_participation_p95": imp["max_participation_p95"],
                    "n_saturated": imp["total_saturated"],
                    "n_unpriced": imp["total_unpriced"],
                }
            book["sizes"].append(row)
        out["books"][label] = book
    # ---- the floor arm: does buying only fat names also buy cheaper trades? ----
    # r2567's floor arms were charged the same flat 8bp as the plain book, so nobody has asked
    # whether the floor buys lower participation on top. Priced at one common point: floor == size.
    fsize = 2e8
    fc = {"floor_cny": fsize, "size_cny": fsize, "books": {}}
    for n_hold, label in BOOKS:
        c0, tr0 = book_trades(close, openp, amt, score, n_hold)
        cf, trf = book_trades(close, openp, amt, score, n_hold, floor=fsize)
        arm = {
            "plain_flat_cagr": cagr(c0),
            "floor_flat_cagr": cagr(cf),
            "plain_flat_maxdd": maxdd(c0),
            "floor_flat_maxdd": maxdd(cf),
            "plain_n_trades": len(tr0),
            "floor_n_trades": len(trf),
            "floor_cash_w_mean": (float(np.mean([t.get("cash_w", 0.0) for t in trf]))
                                  if trf else None),
            "floor_turnover_mean": (float(np.mean([t.get("turnover", 0.0) for t in trf]))
                                    if trf else None),
            "plain_turnover_mean": (float(np.mean([t.get("turnover", 0.0) for t in tr0]))
                                    if tr0 else None),
            "k": {},
        }
        for k in KS:
            ip = book_impact(tr0, amt, sigma, fsize, k)
            ifl = book_impact(trf, amt, sigma, fsize, k)
            sp = FLAT_COST + ip["avg_impact_bp"] / 1e4
            sf = FLAT_COST + ifl["avg_impact_bp"] / 1e4
            cp = rerun(close, openp, amt, score, n_hold, 0.0, sp)
            cfl = rerun(close, openp, amt, score, n_hold, fsize, sf)
            base_p = arm["plain_flat_cagr"]
            base_f = arm["floor_flat_cagr"]
            arm["k"]["k_%g" % k] = {
                "plain_impact_bp": ip["avg_impact_bp"],
                "floor_impact_bp": ifl["avg_impact_bp"],
                "impact_delta_bp": ifl["avg_impact_bp"] - ip["avg_impact_bp"],
                "plain_net_cagr": cagr(cp),
                "floor_net_cagr": cagr(cfl),
                "plain_retention": (cagr(cp) / base_p) if base_p else None,
                "floor_retention": (cagr(cfl) / base_f) if base_f else None,
            }
        fc["books"][label] = arm
    out["floor_comparison"] = fc
    return out


def floor_verdict(out):
    fc = out.get("floor_comparison") or {}
    deltas = []
    for arm in fc.get("books", {}).values():
        for k in KS:
            cell = arm["k"].get("k_%g" % k)
            if cell:
                deltas.append(cell["impact_delta_bp"])
    if not deltas:
        return "UNDEFINED"
    if max(deltas) < 0.0:
        return "FLOOR_ALSO_BUYS_CHEAPER_TRADES"
    if min(deltas) > 0.0:
        return "FLOOR_TRADES_COST_MORE"
    return "FLOOR_COST_IS_MIXED"


def verdict_for(out):
    """Family per k, then the robustness check across k."""
    per_k = {}
    for k in KS:
        last = {}
        for label in out["books"]:
            b = out["books"][label]
            row = b["sizes"][-1]["k_%g" % k]
            last[label] = row["retention"]
        vals = [v for v in last.values() if v is not None]
        if not vals:
            per_k["k_%g" % k] = "UNDEFINED"
            continue
        lo = min(vals)
        if lo >= 0.90:
            per_k["k_%g" % k] = "IMPACT_SECOND_ORDER_AT_THESE_SIZES"
        elif lo < 0.50:
            per_k["k_%g" % k] = "IMPACT_DOMINATES_AT_SIZE"
        else:
            per_k["k_%g" % k] = "IMPACT_COSTS_SIZE_DEPENDENTLY"
    fams = set(per_k.values())
    if len(fams) == 1 and "UNDEFINED" not in fams:
        verdict = list(fams)[0]
        robust = True
    else:
        verdict = "K_DEPENDENT"
        robust = False
    return {"verdict": verdict, "robust_across_k": robust, "per_k": per_k}


def _synth(n_names=40, n_bars=400):
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    rng = np.random.default_rng(7)
    px = pd.DataFrame(100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, (n_bars, n_names)), axis=0),
                      index=idx, columns=[chr(ord("a") + i) for i in range(n_names)])
    op = px.shift(1).fillna(px.iloc[0])
    amt = pd.DataFrame(1e8, index=idx, columns=px.columns)
    score = pd.DataFrame(rng.normal(0, 1, (n_bars, n_names)), index=idx, columns=px.columns)
    return px, op, amt, score


def selftest():
    ok = 0
    total = 0

    def chk(cond, msg):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            raise AssertionError("L%d FAILED: %s" % (total, msg))

    px, op, amt, score = _synth()
    sig = trailing_sigma(px)

    # L1: k=0 -> the impact arm must reproduce the flat book exactly (cost conversion is a no-op)
    c_flat, tr = W.run_book(px, op, amt, score, REBAL, 3, cost=FLAT_COST, start=str(px.index[0].date()),
                            record_trades=True)
    imp0 = book_impact(tr, amt, sig, 1e8, 0.0)
    chk(abs(imp0["avg_impact_bp"]) < 1e-12, "k=0 produced non-zero impact")
    side0 = FLAT_COST + imp0["avg_impact_bp"] / 1e4
    c0, _ = W.run_book(px, op, amt, score, REBAL, 3, cost=side0, start=str(px.index[0].date()))
    chk(float(np.nanmax(np.abs(c0.values - c_flat.values))) < 1e-12, "k=0 cost arm drifted from flat")

    # L2: impact is monotone in size
    imp_small = book_impact(tr, amt, sig, 5e7, 1.0)["avg_impact_bp"]
    imp_big = book_impact(tr, amt, sig, 2e8, 1.0)["avg_impact_bp"]
    chk(imp_big > imp_small > 0, "impact not monotone in size (%.4g vs %.4g)" % (imp_small, imp_big))

    # L3: closed form on one trade -- sigma=0.01, p=0.01, k=1 -> 1e4*0.01*sqrt(0.01) = 10bp
    amt1 = pd.DataFrame(1e8, index=px.index[:2], columns=px.columns)
    sig1 = pd.DataFrame(0.01, index=px.index[:2], columns=px.columns)
    tr1 = [{"date": px.index[0], "turnover": 2.0, "delta": {"a": 1.0}}]
    r1 = per_trade_impact(tr1[0], amt1, sig1, 1e6, 1.0)
    chk(abs(r1["avg_impact_bp"] - 10.0) < 1e-9, "closed form wrong: %.6f" % r1["avg_impact_bp"])

    # L4: sigma is trailing only -- a 100x regime starting strictly AFTER the bar must not move it
    px2 = px.copy()
    cut = px.index[-20]
    px2.loc[px.index[-19]:, :] *= 100.0
    sig2 = trailing_sigma(px2)
    chk(abs(sig.loc[cut, "a"] - sig2.loc[cut, "a"]) < 1e-15,
        "sigma leaked the future: %.6g vs %.6g" % (sig.loc[cut, "a"], sig2.loc[cut, "a"]))

    # L5: participation above the cap is clamped AND counted
    amt_tiny = pd.DataFrame(1e3, index=px.index[:2], columns=px.columns)
    r5 = per_trade_impact({"date": px.index[0], "turnover": 2.0,
                           "delta": {"a": 1.0}}, amt_tiny, sig1, 1e9, 1.0)
    chk(r5["n_saturated"] == 1, "saturation not counted")
    chk(abs(r5["avg_impact_bp"] - 1e4 * 0.01 * np.sqrt(P_CAP)) < 1e-9, "clamp not applied")

    # L6: weighting is by traded value, not by name count
    sig3 = pd.DataFrame({"a": 0.01, "b": 0.02}, index=px.index[:2])
    amt3 = pd.DataFrame({"a": 1e8, "b": 1e8}, index=px.index[:2])
    # both legs at their OWN participation (a: 3x1e6/1e8=0.03, b: 1e6/1e8=0.01), weighted 3:1
    tr6 = [{"date": px.index[0], "turnover": 4.0, "delta": {"a": 3.0, "b": 1.0}}]
    r6 = per_trade_impact(tr6[0], amt3, sig3, 1e6, 1.0)
    expect6 = 1e4 * (3.0 * 0.01 * np.sqrt(0.03) + 1.0 * 0.02 * np.sqrt(0.01)) / 4.0
    chk(abs(r6["avg_impact_bp"] - expect6) < 1e-9,
        "value weighting wrong: %.6f vs %.6f" % (r6["avg_impact_bp"], expect6))

    # L7: a name with no amt reading cannot be a constraint, but it must be counted
    amt4 = pd.DataFrame({"a": 1e8, "b": np.nan}, index=px.index[:2])
    r7 = per_trade_impact({"date": px.index[0], "turnover": 2.0,
                           "delta": {"a": 1.0, "b": 1.0}}, amt4, sig3, 1e6, 1.0)
    chk(r7["n_unpriced"] == 1, "unpriced name not counted")
    chk(abs(r7["avg_impact_bp"] - 1e4 * 0.01 * np.sqrt(1e6 / 1e8)) < 1e-9,
        "unpriced name leaked into the average")

    # L8: empty trade list -> zero cost, no crash
    r8 = book_impact([], amt, sig, 1e8, 1.0)
    chk(r8["avg_impact_bp"] == 0.0 and r8["rows"] == [], "empty trades not zero")

    # L9: zero-turnover trade imposes no constraint
    r9 = per_trade_impact({"date": px.index[0], "turnover": 0.0, "delta": {}}, amt, sig, 1e8, 1.0)
    chk(r9["avg_impact_bp"] == 0.0, "zero turnover charged impact")

    # L10: verdict families are mutually exclusive on a synthetic out
    fake = {"books": {}}
    for label, ret in (("N5", 0.95), ("N35", 0.97)):
        fake["books"][label] = {"sizes": [{"k_%g" % k: {"retention": ret} for k in KS}]}
    v = verdict_for(fake)
    chk(v["verdict"] == "IMPACT_SECOND_ORDER_AT_THESE_SIZES" and v["robust_across_k"],
        "verdict family wrong on synthetic")
    fake2 = {"books": {l: {"sizes": [{"k_%g" % k: {"retention": 0.4} for k in KS}]} for l in ("N5", "N35")}}
    chk(verdict_for(fake2)["verdict"] == "IMPACT_DOMINATES_AT_SIZE", "low-retention family wrong")

    # L11: K_DEPENDENT when the three k disagree
    fake3 = {"books": {
        "N5": {"sizes": [{"k_0.3": {"retention": 0.98}, "k_0.5": {"retention": 0.98},
                          "k_1": {"retention": 0.40}}]},
        "N35": {"sizes": [{"k_0.3": {"retention": 0.98}, "k_0.5": {"retention": 0.98},
                           "k_1": {"retention": 0.40}}]},
    }}
    chk(verdict_for(fake3)["verdict"] == "K_DEPENDENT", "disagreement not flagged")

    # L12: net CAGR cannot exceed the flat CAGR (impact only adds cost)
    out = run_face(px, op, amt, score, sig)
    for label, b in out["books"].items():
        for row in b["sizes"]:
            for k in KS:
                cell = row["k_%g" % k]
                chk(cell["net_cagr"] <= b["flat_cagr"] + 1e-12,
                    "%s size=%g k=%g net>flat" % (label, row["size_cny"], k))

    print("selftest %d/%d PASS" % (ok, total))
    return ok == total


def check(path=OUT):
    if not os.path.exists(path):
        print("CHECK FAILED: %s missing" % path)
        return 1
    d = json.load(open(path, encoding="utf-8"))
    probs = []
    if not d.get("evidence_cutoff"):
        probs.append("no evidence_cutoff")
    v = d.get("verdict", {})
    if v.get("verdict") not in PREREG["verdicts"] and v.get("verdict") != "K_DEPENDENT":
        probs.append("unknown verdict %r" % v.get("verdict"))
    for label, b in d.get("books", {}).items():
        if not b.get("sizes"):
            probs.append("%s has no sizes" % label)
            continue
        for row in b["sizes"]:
            for k in KS:
                cell = row.get("k_%g" % k)
                if not cell:
                    probs.append("%s size=%s missing k=%g" % (label, row.get("size_cny"), k))
                    continue
                if cell["net_cagr"] > b["flat_cagr"] + 1e-9:
                    probs.append("%s size=%s k=%g net > flat" % (label, row["size_cny"], k))
    print(json.dumps({"ok": not probs, "problems": probs}, ensure_ascii=False))
    return 0 if not probs else 1


def main():
    close, openp, amt, score, n_flip = P.build_universe()
    sigma = trailing_sigma(close)
    out = run_face(close, openp, amt, score, sigma)
    out["evidence_cutoff"] = str(close.index[-1].date())
    out["panel"] = {
        "cutoff": str(close.index[-1].date()),
        "first_bar": str(close.index[0].date()),
        "n_bars": int(len(close)),
        "n_names": int(close.shape[1]),
        "flip_repairs": int(n_flip),
        "amt_caliber": "20d median close*volume (same panel as r2566/r2567)",
        "sigma_caliber": "%dd trailing daily return std, min %d obs" % (SIG_WIN, SIG_MIN),
    }
    out["verdict"] = verdict_for(out)
    out["floor_verdict"] = floor_verdict(out)
    out["prereg"] = PREREG
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    print("evidence_cutoff=%s names=%d trades(N5)=%d trades(N35)=%d"
          % (out["evidence_cutoff"], out["panel"]["n_names"],
             out["books"]["N5"]["n_trades"], out["books"]["N35"]["n_trades"]))
    for label in ("N5", "N35"):
        b = out["books"][label]
        print("\n%s flat CAGR=%.4f maxdd=%.4f" % (label, b["flat_cagr"], b["flat_maxdd"]))
        print("  %-12s %-9s %-9s %-9s %-9s %-9s"
              % ("size", "imp_bp@.5", "side@.5", "net@.5", "ret@.5", "worst"))
        for row in b["sizes"]:
            c5 = row["k_0.5"]
            print("  %-12.0f %-9.2f %-9.2f %-9.4f %-9.3f %-9.1f"
                  % (row["size_cny"], c5["impact_bp_side"], c5["side_cost_bp"],
                     c5["net_cagr"], c5["retention"] or float("nan"), c5["worst_impact_bp"]))
    print("\nverdict=%s robust=%s" % (out["verdict"]["verdict"], out["verdict"]["robust_across_k"]))
    print("per_k=%s" % json.dumps(out["verdict"]["per_k"], ensure_ascii=False))
    fc = out["floor_comparison"]
    print("\nfloor arm (floor=size=%.0f)  floor_verdict=%s" % (fc["floor_cny"], out["floor_verdict"]))
    for label, arm in fc["books"].items():
        print("  %-4s plain flat=%.4f floor flat=%.4f (maxdd %.4f/%.4f) cash_w=%.3f turn %.2f/%.2f"
              % (label, arm["plain_flat_cagr"], arm["floor_flat_cagr"],
                 arm["plain_flat_maxdd"], arm["floor_flat_maxdd"],
                 arm["floor_cash_w_mean"] or 0.0,
                 arm["plain_turnover_mean"] or 0.0, arm["floor_turnover_mean"] or 0.0))
        for k in KS:
            c = arm["k"]["k_%g" % k]
            print("    k=%-4.1f imp plain=%6.2f floor=%6.2f delta=%+6.2f bp | net %.4f/%.4f | ret %.3f/%.3f"
                  % (k, c["plain_impact_bp"], c["floor_impact_bp"], c["impact_delta_bp"],
                     c["plain_net_cagr"], c["floor_net_cagr"],
                     c["plain_retention"] or float("nan"), c["floor_retention"] or float("nan")))
    print("wrote %s" % OUT)
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(main())
    cmd = args[0]
    if cmd == "--selftest":
        sys.exit(0 if selftest() else 1)
    if cmd == "run":
        # `run --check` must NOT silently re-run the face: a check that rewrites the thing it
        # checks can never report on the old value (r1850 family).
        if len(args) > 1 and args[1] in ("--check", "check"):
            sys.exit(check(args[2] if len(args) > 2 else OUT))
        sys.exit(main())
    if cmd == "--check" or cmd == "check":
        sys.exit(check(args[1] if len(args) > 1 else OUT))
    print("unknown command %r" % cmd)
    sys.exit(2)
