"""The book's money by ticker: exact per-name P&L attribution, then leave-one-name-out.

r2634 asked whether the book's 11.4% is one YEAR (`scripts/etf_book_year_leave_one_out.py`:
2025 carries 4.60pp, still 6.76% without it). This asks the sibling question: is it one
TICKER? Two different questions, and they need two different measurements:

  attribution -- arithmetic on the book that was actually held. Per bar the engine does
  E1 = E0*(1-cost*turn) then E2 = E1*(1+sum_p w_p*(b/a-1)), so
      cost_cny_p = -E0*cost*|dw_p|          (split across the names traded)
      name_cny_p =  E1*w_p*(b/a-1)
  and sum(name_cny) + sum(cost_cny) == E_last - E_first exactly. The curve is asserted
  equal to `etf_robust_pf.open_to_open_equity`, so the decomposition cannot drift onto a
  second strategy (E662 family: a face that agrees with itself proves nothing).

  leave-one-name-out -- a different counterfactual: the name is dropped from the UNIVERSE
  and the whole selection is re-run (score re-ranked on what remains). That answers "does
  the book need this ticker to exist", which attribution cannot answer: a name can carry
  half the P&L and still be replaceable by the sixth-best score.

Caliber: the production candidate `nobond_vt08` of `scripts/etf_nobond_vt.py` -- bond-free
universe (equity+commodity+convertible), rebal 20, n_hold 5, 10bp per side, 8% vol target,
entry_lag=0 (every printed number in the book has used it).

Verdict rule, fixed before the run and pinned by three selftest legs:
  ONE_NAME_CARRIES              top-1 name carries >= 25% of total P&L AND dropping it
                                from the universe costs >= 1.0pp of CAGR
  CONCENTRATED_BUT_REPLACEABLE  top-1 share >= 25% but the drop costs < 1.0pp
  BROAD_BASED                   top-1 share < 25%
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

START = "2020-01-01"
REBAL, N_HOLD, COST, VT = 20, 5, 0.0010, 0.08
TOP_SHARE = 0.25      # verdict thresholds (see module docstring)
DROP_PP = 1.0
LOO_K = 5
FACE = "etf_book_name_leave_one_out.json"


def _probe_file(symbol):
    """The panel column and the daily CSV do not always share a stem (159901.csv vs
    sz159998.csv); store the file that actually carries the bars so `check` can read the
    panel tail with one open instead of rebuilding 1725 files."""
    for stem in (symbol, "sh" + symbol, "sz" + symbol):
        p = os.path.join(E.PATHS.daily_dir, stem + ".csv")
        if os.path.exists(p):
            return p
    return None


def _last_bar(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().strip().splitlines()
        return lines[-1].split(",")[0]
    except Exception:
        return None


def attribution_run(close, openp, amt, score, rebal=REBAL, n_hold=N_HOLD, cost=COST,
                    vol_target=VT, start=START, vol_window=60, vol_cap=1.0):
    """Mirror of `etf_robust_pf.open_to_open_equity` that books every bar's P&L to the
    names held and every fill's charge to the names traded."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]
    rets = op.pct_change()

    def book_vol(book, upto):
        if not book:
            return np.nan
        window = rets.loc[:upto].tail(vol_window)[list(book)]
        if window.shape[0] < 20:
            return np.nan
        w = np.array([book[k] for k in window.columns])
        cov = window.cov().to_numpy()
        return float(np.sqrt(w @ cov @ w) * np.sqrt(252))

    equity, held = 1.0, {}
    per_name, per_cost, days = {}, {}, {}
    first_held, last_held = {}, {}
    curve, rows, cost_paid_total = [], [], 0.0
    for i in range(len(dates) - 1):
        d = dates[i]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                scale = 1.0
                if vol_target:
                    v = book_vol(w, d)
                    if np.isfinite(v) and v > 0:
                        scale = float(max(0.0, min(vol_cap, vol_target / v)))
                w = {k: v2 * scale for k, v2 in w.items()}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                for k in set(w) | set(held):
                    dw = abs(w.get(k, 0.0) - held.get(k, 0.0))
                    if dw:
                        per_cost[k] = per_cost.get(k, 0.0) - equity * dw * cost
                cost_paid_total += equity * cost * turn
                equity *= (1.0 - cost * turn)
                held = w
        nxt = dates[i + 1]
        e1 = equity
        r = 0.0
        for p, wt in held.items():
            first_held.setdefault(p, d)
            last_held[p] = nxt
            days[p] = days.get(p, 0) + 1
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                rp = wt * (b / a - 1.0)
                r += rp
                per_name[p] = per_name.get(p, 0.0) + e1 * rp
        equity *= (1.0 + r)
        curve.append((nxt, equity))
        rows.append({"date": str(nxt.date()), "equity": equity, "ret": r,
                     "equity_before": e1})
    ser = pd.Series(dict(curve)).sort_index()
    return {
        "series": ser,
        "per_name": per_name,
        "per_cost": per_cost,
        "cost_paid_total": cost_paid_total,
        "days": days,
        "first_held": first_held,
        "last_held": last_held,
        "rows": rows,
    }


def ranked_shares(total, per_name):
    return [{"symbol": sym, "pnl_cny": round(cny, 6),
             "share_of_total": round(cny / total, 6) if total else None}
            for sym, cny in sorted(per_name.items(), key=lambda kv: -kv[1])]


def verdict_of(top1_share, drop_pp):
    if top1_share is None:
        return "NOT_APPLICABLE"
    if top1_share >= TOP_SHARE:
        return "ONE_NAME_CARRIES" if drop_pp >= DROP_PP else "CONCENTRATED_BUT_REPLACEABLE"
    return "BROAD_BASED"


def build_inputs():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    return close, openp, amt, feats, cls, cols, n_flip


def loo_run(close, openp, amt, feats, cls, drop, start=START):
    """Drop `drop` names from the universe, re-rank the score on what remains, re-run."""
    want = ("equity", "commodity", "convertible")
    drop = set(drop)
    cols = [c for c in close.columns if cls[c] in want and c not in drop]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, _turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                       REBAL, N_HOLD, COST, vol_target=VT, start=start)
    return A.stats2(ser, "loo_" + "+".join(sorted(drop))), ser


def main():
    close, openp, amt, feats, cls, cols, n_flip = build_inputs()
    sc = E.build_score(close[cols], amt[cols], feats)
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)

    att = attribution_run(close[cols], openp[cols], amt[cols], sc)
    ser = att["series"]
    base = A.stats2(ser, "book")
    ref, _t = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                    REBAL, N_HOLD, COST, vol_target=VT, start=START)
    dev = float(np.nanmax(np.abs(ser.reindex(ref.index).to_numpy() - ref.to_numpy())))
    print("engine replay max|dev| = %.2e" % dev, flush=True)

    total_pnl = float(ser.iloc[-1]) - 1.0
    cost_cny = float(sum(att["per_cost"].values()))
    name_cny = float(sum(att["per_name"].values()))
    closure = abs(name_cny + cost_cny - total_pnl)
    print("total %.6f = names %.6f + costs %.6f (|res| %.2e)"
          % (total_pnl, name_cny, cost_cny, closure), flush=True)

    ranked = ranked_shares(total_pnl, att["per_name"])
    pos = [r["share_of_total"] for r in ranked if r["share_of_total"] and r["share_of_total"] > 0]
    hhi = float(sum(s * s for s in pos)) if pos else None
    top = [r["symbol"] for r in ranked[:LOO_K]]
    top_shares = [r["share_of_total"] for r in ranked[:LOO_K]]
    top1 = top_shares[0] if top_shares else None

    loo = []
    for sym in top:
        st, _s = loo_run(close, openp, amt, feats, cls, [sym])
        loo.append({"drop": sym,
                    "cagr": st.get("cagr"),
                    "sharpe": st.get("sharpe"),
                    "maxdd": st.get("maxdd"),
                    "cagr_delta_pp": round((base.get("cagr") or 0.0) * 100.0
                                           - (st.get("cagr") or 0.0) * 100.0, 4)})
        print("loo %s: cagr %.4f delta %.2fpp" % (sym, st.get("cagr") or 0.0,
                                                  loo[-1]["cagr_delta_pp"]), flush=True)
    all5, _s = loo_run(close, openp, amt, feats, cls, top)
    loo_all = {"drop": top, "cagr": all5.get("cagr"), "sharpe": all5.get("sharpe"),
               "maxdd": all5.get("maxdd"),
               "cagr_delta_pp": round((base.get("cagr") or 0.0) * 100.0
                                      - (all5.get("cagr") or 0.0) * 100.0, 4)}

    top1_drop = loo[0]["cagr_delta_pp"] if loo else 0.0
    verdict = verdict_of(top1, top1_drop)

    probe_sym = ranked[0]["symbol"] if ranked else cols[0]
    probe = _probe_file(probe_sym)
    face = {
        "evidence_cutoff": str(close.index[-1].date()),
        "book": {"arm": "nobond_vt08", "universe": len(cols), "rebal": REBAL,
                 "n_hold": N_HOLD, "cost_per_side_bp": COST * 1e4, "vol_target": VT,
                 "entry_lag": 0, "start": START, "flips_repaired": n_flip},
        "base": {"cagr": base.get("cagr"), "sharpe": base.get("sharpe"),
                 "maxdd": base.get("maxdd"), "total_pnl": total_pnl},
        "engine_replay_max_dev": dev,
        "closure": {"names_cny": name_cny, "cost_cny": cost_cny,
                    "cost_paid_total": att["cost_paid_total"],
                    "total_cny": total_pnl, "abs_residual": closure},
        "concentration": {
            "names_held": len(att["per_name"]),
            "top1_share": top1,
            "top3_share": float(sum(top_shares[:3])) if top_shares else None,
            "top5_share": float(sum(top_shares[:5])) if top_shares else None,
            "hhi_positive": hhi,
            "n_eff_positive": float(1.0 / hhi) if hhi else None,
            "note": "shares are of the book's total P&L; only positive names enter HHI",
        },
        "top_names": [dict(r, days_held=att["days"].get(r["symbol"]),
                           first_held=str(att["first_held"].get(r["symbol"]).date())
                           if att["first_held"].get(r["symbol"]) is not None else None,
                           last_held=str(att["last_held"].get(r["symbol"]).date())
                           if att["last_held"].get(r["symbol"]) is not None else None)
                      for r in ranked[:12]],
        "loo": {"k": LOO_K, "rows": loo, "all_top": loo_all},
        "verdict": verdict,
        "thresholds": {"top1_share": TOP_SHARE, "drop_pp": DROP_PP},
        "tail_probe": {"symbol": probe_sym,
                       "file": os.path.relpath(probe, E.PATHS.root) if probe else None,
                       "last_bar": _last_bar(probe) if probe else None},
    }
    p = os.path.join(E.PATHS.results_dir, FACE)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("verdict %s  top1 %s  drop %.2fpp" % (verdict, top1, top1_drop), flush=True)
    print("saved", p)


def check():
    p = os.path.join(E.PATHS.results_dir, FACE)
    if not os.path.exists(p):
        print("check FAIL: no face at", p)
        return 1
    with open(p, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    base, clo = face["base"], face["closure"]
    if abs(clo["names_cny"] + clo["cost_cny"] - clo["total_cny"]) > 1e-9 * max(1.0, abs(clo["total_cny"])):
        probs.append("closure: names %.9f + costs %.9f != total %.9f"
                     % (clo["names_cny"], clo["cost_cny"], clo["total_cny"]))
    if abs(base["total_pnl"] - clo["total_cny"]) > 1e-12:
        probs.append("base.total_pnl moved off the attribution total")
    if abs(clo["cost_paid_total"] - (-clo["cost_cny"])) > 1e-9 * max(1.0, abs(clo["cost_cny"])):
        probs.append("cost rows do not sum to the charge actually paid")
    if face["engine_replay_max_dev"] > 1e-12:
        probs.append("attribution curve is not the engine's curve (dev %.2e)"
                     % face["engine_replay_max_dev"])
    tot = clo["total_cny"]
    for row in face["top_names"]:
        want = row["pnl_cny"] / tot if tot else None
        if want is None or abs(row["share_of_total"] - want) > 5e-6:
            probs.append("%s share does not re-derive" % row["symbol"])
    th = face["thresholds"]
    t1 = face["concentration"]["top1_share"]
    dr = face["loo"]["rows"][0]["cagr_delta_pp"] if face["loo"]["rows"] else 0.0
    if t1 is None:
        want_v = "NOT_APPLICABLE"
    elif t1 >= th["top1_share"]:
        want_v = "ONE_NAME_CARRIES" if dr >= th["drop_pp"] else "CONCENTRATED_BUT_REPLACEABLE"
    else:
        want_v = "BROAD_BASED"
    if face["verdict"] != want_v:
        probs.append("verdict %s but its own numbers say %s" % (face["verdict"], want_v))
    if len(face["loo"]["rows"]) != face["loo"]["k"]:
        probs.append("loo rows %d != k %d" % (len(face["loo"]["rows"]), face["loo"]["k"]))
    tp = face.get("tail_probe") or {}
    if tp.get("file"):
        fp = os.path.join(E.PATHS.root, tp["file"])
        lb = _last_bar(fp) if os.path.exists(fp) else None
        if lb and lb > face["evidence_cutoff"]:
            print("STALE: face priced on %s, panel tail is %s -- run this writer"
                  % (face["evidence_cutoff"], lb))
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 1
    print("check OK: closure %.2e, verdict %s (top1 %s, drop %.2fpp), %d names held"
          % (clo["abs_residual"], face["verdict"], t1, dr,
             face["concentration"]["names_held"]))
    return 0


# ---------------------------------------------------------------- selftest
def _synth(n_bars=260, names=("A", "B", "C", "D", "E", "F"), seed=7):
    rs = np.random.RandomState(seed)
    idx = pd.bdate_range("2021-01-04", periods=n_bars)
    close = pd.DataFrame(100.0, index=idx, columns=list(names))
    for c in names:
        close[c] = 100.0 * np.cumprod(1.0 + rs.normal(0.0006, 0.012, n_bars))
    # A is the strongest name and the top score every bar; F never gets picked at n_hold=3
    close["A"] = 100.0 * np.cumprod(1.0 + np.full(n_bars, 0.0040))
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(1e9, index=idx, columns=list(names))
    score = pd.DataFrame({"A": 3.0, "B": 2.0, "C": 1.0, "D": 0.0, "E": -1.0, "F": -2.0},
                         index=idx)
    return close, openp, amt, score


def _engine_stats(close, openp, amt, score, start):
    ser, _t = R.open_to_open_equity(close, openp, amt, score, 20, 3, COST, vol_target=VT,
                                    start=start)
    return A.stats2(ser, "synth")


def selftest():
    legs, ok = [], True

    def leg(name, cond, extra=""):
        nonlocal ok
        legs.append((name, bool(cond), extra))
        ok = ok and bool(cond)

    close, openp, amt, score = _synth()
    att = attribution_run(close, openp, amt, score, rebal=20, n_hold=3, cost=COST,
                          vol_target=VT)
    ref, _t = R.open_to_open_equity(close, openp, amt, score, 20, 3, COST, vol_target=VT)
    dev = float(np.nanmax(np.abs(att["series"].reindex(ref.index).to_numpy() - ref.to_numpy())))
    leg("L1 curve == engine", dev <= 1e-15, "max|dev|=%.2e" % dev)

    tot = float(att["series"].iloc[-1]) - 1.0
    s_name = sum(att["per_name"].values())
    s_cost = sum(att["per_cost"].values())
    leg("L2 closure names+cost==total",
        abs(s_name + s_cost - tot) <= 1e-12 * max(1.0, abs(tot)),
        "res=%.2e" % (s_name + s_cost - tot))
    leg("L3 cost rows sum to the charge paid",
        abs(-s_cost - att["cost_paid_total"]) <= 1e-15 * max(1.0, att["cost_paid_total"]),
        "%.6f vs %.6f" % (-s_cost, att["cost_paid_total"]))
    leg("L4 only held names carry P&L", set(att["per_name"]) <= {"A", "B", "C"},
        str(sorted(att["per_name"])))
    leg("L5 unattractive name never appears", "F" not in att["per_name"])

    # LOO: A is irreplaceable in this synthetic world (huge drift + top score).
    st_drop_a = _engine_stats(close, openp, amt, score.drop(columns=["A"]), "2021-01-04")
    st_base = _engine_stats(close, openp, amt, score, "2021-01-04")
    leg("L6 dropping the best name cannot improve the synthetic book",
        (st_drop_a.get("cagr") or 0.0) <= (st_base.get("cagr") or 0.0) + 1e-12,
        "%.4f vs %.4f" % (st_drop_a.get("cagr") or 0.0, st_base.get("cagr") or 0.0))

    leg("L7 verdict ONE_NAME_CARRIES", verdict_of(0.30, 1.5) == "ONE_NAME_CARRIES")
    leg("L8 verdict CONCENTRATED_BUT_REPLACEABLE",
        verdict_of(0.30, 0.4) == "CONCENTRATED_BUT_REPLACEABLE")
    leg("L9 verdict BROAD_BASED", verdict_of(0.10, 3.0) == "BROAD_BASED")
    leg("L10 verdict NOT_APPLICABLE", verdict_of(None, 0.0) == "NOT_APPLICABLE")
    sh = ranked_shares(2.0, {"X": 1.0, "Y": 1.0})
    leg("L11 shares re-derive",
        sh[0]["share_of_total"] == 0.5 and sh[1]["share_of_total"] == 0.5, str(sh))

    face_p = os.path.join(E.PATHS.results_dir, FACE)
    backup = None
    if os.path.exists(face_p):
        with open(face_p, encoding="utf-8") as f:
            backup = f.read()
    good = {
        "evidence_cutoff": "2099-01-01",
        "base": {"total_pnl": 1.0},
        "closure": {"names_cny": 1.05, "cost_cny": -0.05, "cost_paid_total": 0.05,
                    "total_cny": 1.0, "abs_residual": 0.0},
        "engine_replay_max_dev": 0.0,
        "top_names": [{"symbol": "X", "pnl_cny": 1.05, "share_of_total": 1.05}],
        "concentration": {"top1_share": 1.05, "names_held": 1},
        "loo": {"k": 1, "rows": [{"drop": "X", "cagr_delta_pp": 0.5}], "all_top": {}},
        "verdict": "CONCENTRATED_BUT_REPLACEABLE",
        "thresholds": {"top1_share": TOP_SHARE, "drop_pp": DROP_PP},
        "tail_probe": {},
    }
    try:
        with open(face_p, "w", encoding="utf-8") as f:
            json.dump(good, f)
        leg("L12 check accepts a coherent face", check() == 0)
        bad = json.loads(json.dumps(good))
        bad["verdict"] = "ONE_NAME_CARRIES"
        with open(face_p, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        leg("L13 check refuses a typed verdict", check() == 1)
        bad2 = json.loads(json.dumps(good))
        bad2["closure"]["names_cny"] = 1.02
        with open(face_p, "w", encoding="utf-8") as f:
            json.dump(bad2, f)
        leg("L14 check refuses a broken closure", check() == 1)
        bad3 = json.loads(json.dumps(good))
        bad3["closure"]["cost_paid_total"] = 0.07
        with open(face_p, "w", encoding="utf-8") as f:
            json.dump(bad3, f)
        leg("L15 check refuses a cost row mismatch", check() == 1)
    finally:
        if backup is not None:
            with open(face_p, "w", encoding="utf-8") as f:
                f.write(backup)
        elif os.path.exists(face_p):
            os.remove(face_p)

    for name, cond, extra in legs:
        print("%s %s %s" % ("PASS" if cond else "FAIL", name, extra))
    print("%d/%d PASS" % (sum(1 for _n, c, _e in legs if c), len(legs)))
    return 0 if ok else 1


if __name__ == "__main__":
    arg = sys.argv[1].lstrip("-") if len(sys.argv) > 1 else ""
    if arg == "check":
        raise SystemExit(check())
    if arg == "selftest":
        raise SystemExit(selftest())
    main()
