"""Does a commodity WEIGHT FLOOR buy back the drawdown that width took away?

r2555 (`research/ETF_BOOK_CLASS_WEIGHT_BY_WIDTH.md`) measured that widening the book
squeezes commodity from 25.2% of the book down to 11.2% and pushes equity from 66.7% to
85.5%, and that the deepest window (2021-09-14 -> 2022-11-01, -25.93% at N35) was owned by
equity while commodity was the only positive contributor (+0.73%). It ended with the plain
sentence "if commodity had a weight floor (say >= 15%), the dilution would be blocked and
the drawdown should come back to the -15~18% band -- but capacity would fall in proportion;
that is the next round's measurement".

This face pays for that measurement instead of extrapolating it. The engine is reused from
`etf_walkforward_capacity.run_book` (same eligibility mask, same cost*turnover, same
open->open fill) with ONE change: after the top-N picks are made, if the commodity class
weight is below the floor, the commodity names already held are scaled UP to the floor and
every other name is scaled DOWN proportionally. The number of holdings does not change --
this is a mix floor, not a wider book. When a decision holds no commodity name at all the
floor cannot be met; that is counted, not hidden.

Control (frozen before the numbers): floor=0 must reproduce `run_book` on the same panel
cell to 1e-9, otherwise the run refuses to publish (verdict INPUT_DRIFT). Capacity uses the
parent face's own quotient: aum = pct / p90(max single-name trade weight / same-day traded
value), read off each arm's own trade record.

Verdict rule (frozen before the numbers, re-emitted in the receipt):
  CF1 compare N35's deepest drawdown at floor=0 with its best floor arm (deepest <= 5pp of
      the other arms' spread is the comparison; ties go to the lower floor = cheaper).
  CF2 improvement >= 5.0pp -> FLOOR_BUYS_BACK_DRAWDOWN; 2.0..5.0pp -> FLOOR_PARTIALLY_
      RESTORES; < 2.0pp -> FLOOR_IS_NOT_THE_LEVER (commodity dilution is not the drawdown
      mechanism and the floor only costs capacity).
  CF3 the price of the winning floor is published on both sides: cagr change (pp) and
      aum_5pct change (ratio), plus how often the floor actually bound at that width.

Nothing here is a new backtest: same panel, same score, same cost, two parameters swept
(width x floor). Exploratory: no preregistration, no admission claim.

  python scripts/etf_book_commodity_floor.py run [--bp=8]
  python scripts/etf_book_commodity_floor.py run --check
  python scripts/etf_book_commodity_floor.py --selftest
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

WIDTHS = [5, 8, 12, 20, 35]
FLOORS = [0.0, 0.15, 0.25]
REBAL = 20
COST_MAIN = 0.0008
ENGINE_TOL = 1e-9
CF_RESTORE_PP = 5.0
CF_PARTIAL_PP = 2.0
CLASS_KEY = "commodity"

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_commodity_floor.json")


def class_weight(w, cls, c):
    return float(sum(wt for p, wt in w.items() if cls[p] == c))


def apply_floor(w, cls, floor):
    """Raise the commodity share to `floor`, scaling the rest down proportionally.

    Returns (weights, bound). `bound=False` when the floor is already met or when the
    decision holds no commodity name -- a mix floor cannot create a holding, only re-weight
    one, and the caller counts that as a miss rather than hiding it.
    """
    if not floor or floor <= 0:
        return dict(w), False
    cw = class_weight(w, cls, CLASS_KEY)
    if cw >= floor - 1e-12:
        return dict(w), False
    if cw <= 1e-12:
        return dict(w), False
    rest = 1.0 - cw
    if rest <= 1e-12:
        return dict(w), False
    up = floor / cw
    dn = (1.0 - floor) / rest
    out = {}
    for p, wt in w.items():
        out[p] = wt * (up if cls[p] == CLASS_KEY else dn)
    total = sum(out.values())
    if abs(total - 1.0) > 1e-9:
        raise AssertionError("floor reweights must keep the book fully invested: %.12f" % total)
    return out, True


def run_book_floor(close, openp, amt, score, cls, rebal, n_hold, floor=0.0,
                   cost=COST_MAIN, start=W.START, record_trades=False):
    """Same leg chain as `etf_walkforward_capacity.run_book`, plus the mix floor."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, trades, mixes = [], [], []
    n_rebal, n_bound, n_starved = 0, 0, 0
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                n_rebal += 1
                before = class_weight(w, cls, CLASS_KEY)
                w2, bound = apply_floor(w, cls, floor)
                if bound:
                    n_bound += 1
                elif floor > 0 and before <= 1e-12:
                    n_starved += 1
                w = w2
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                if record_trades:
                    trades.append({"date": d, "turnover": turn,
                                   "delta": {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                                             for k in set(w) | set(held)}})
                held = w
                mixes.append({c: sum(wt for p, wt in w.items() if cls[p] == c)
                              for c in A.CLASSES})
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))

    ser = pd.Series(dict(curve)).sort_index()
    info = {"rebalances": n_rebal, "floor_bound": n_bound, "floor_starved": n_starved,
            "bind_rate": round(n_bound / n_rebal, 4) if n_rebal else 0.0,
            "starve_rate": round(n_starved / n_rebal, 4) if n_rebal else 0.0}
    return ser, trades, mixes, info


def capacity(trades, amt, pct):
    """The parent faces' quotient: aum = pct / p90(max single-name weight / same-day value)."""
    recs = []
    for t in trades:
        d = t["date"]
        if d not in amt.index:
            continue
        a = amt.loc[d]
        worst = 0.0
        for sym, dw in t["delta"].items():
            v = a.get(sym, np.nan)
            if np.isfinite(v) and v > 0:
                worst = max(worst, dw / v)
        if worst > 0:
            recs.append(worst)
    if not recs:
        return None
    q = float(pd.Series(recs).quantile(0.90))
    return round(pct / q, 0) if q > 0 else None


def verdict_for(rows):
    """CF1/CF2/CF3 as frozen at the top of this file. Reads the N35 row set only."""
    base = next((r for r in rows if r["width"] == 35 and abs(r["floor"]) < 1e-12), None)
    arms = [r for r in rows if r["width"] == 35 and r["floor"] > 0]
    if base is None or not arms:
        return {"verdict": "NO_FLOOR_ARMS", "why": "N35 baseline or floor arms are missing"}
    # drawdowns are stored as negative numbers, so the SHALLOWEST arm is the largest one.
    # Ties go to the lower floor, which is the cheaper arm.
    best = max(arms, key=lambda r: (r["maxdd"], -r["floor"]))
    gain_pp = (best["maxdd"] - base["maxdd"]) * 100.0
    if gain_pp >= CF_RESTORE_PP:
        verdict = "FLOOR_BUYS_BACK_DRAWDOWN"
    elif gain_pp >= CF_PARTIAL_PP:
        verdict = "FLOOR_PARTIALLY_RESTORES"
    else:
        verdict = "FLOOR_IS_NOT_THE_LEVER"
    out = {
        "verdict": verdict,
        "baseline": {"floor": base["floor"], "cagr": base["cagr"], "maxdd": base["maxdd"],
                     "sharpe": base["sharpe"], "aum_5pct": base.get("aum_5pct")},
        "best_floor": {"floor": best["floor"], "cagr": best["cagr"], "maxdd": best["maxdd"],
                       "sharpe": best["sharpe"], "aum_5pct": best.get("aum_5pct"),
                       "bind_rate": best.get("bind_rate"), "starve_rate": best.get("starve_rate")},
        "drawdown_gain_pp": round(gain_pp, 4),
        "cagr_change_pp": round((best["cagr"] - base["cagr"]) * 100.0, 4),
        "aum_5pct_ratio": (round(best["aum_5pct"] / base["aum_5pct"], 4)
                           if base.get("aum_5pct") and best.get("aum_5pct") else None),
    }
    return out


def run(bp=8, out_path=OUT_JSON):
    cost = bp / 1e4
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    cutoff = str(pd.Timestamp(openp.index.max()).date())
    print("universe", len(cols), "cutoff", cutoff, flush=True)

    rows = []
    for w in WIDTHS:
        for floor in FLOORS:
            # floor=0 is the production cell; it is re-run through the floor engine so that
            # every row, baseline included, carries its own trade record and mix record. The
            # control below proves that arm is byte-for-byte run_book on N20.
            ser, trades, mixes, info = run_book_floor(
                close[cols], openp[cols], amt[cols], score, cls, REBAL, w,
                floor=floor, cost=cost, record_trades=True)
            m = A.stats2(ser, "N%d_f%02d" % (w, round(floor * 100)))
            stock = (float(np.mean([mx.get(CLASS_KEY, 0.0) for mx in mixes]))
                     if mixes else None)
            row = {
                "width": w, "floor": floor,
                "cagr": m["cagr"], "sharpe": m["sharpe"], "maxdd": m["maxdd"],
                "turnover": round(float(np.mean([t["turnover"] for t in trades])), 3),
                "mean_commodity_weight": (round(stock, 4) if stock is not None else None),
                "aum_1pct": capacity(trades, amt, 0.01),
                "aum_5pct": capacity(trades, amt, 0.05),
                "bind_rate": info["bind_rate"], "starve_rate": info["starve_rate"],
            }
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)

    # Control: floor=0 must BE run_book. Re-derive one cell here rather than trust the loop.
    ctrl_ser, _ = W.run_book(close[cols], openp[cols], amt[cols], score, REBAL, 20, cost=cost)
    zero_ser, _, _, _ = run_book_floor(close[cols], openp[cols], amt[cols], score, cls, REBAL, 20,
                                      floor=0.0, cost=cost)
    dev = float(np.max(np.abs(ctrl_ser.values - zero_ser.reindex(ctrl_ser.index).values)))
    identity = {"identical": dev <= ENGINE_TOL, "max_abs_curve_dev": dev, "cell": "N20_R20"}

    body = verdict_for(rows)
    out = {
        "evidence_cutoff": cutoff,
        "universe": len(cols),
        "rebal": REBAL,
        "cost_bp_side": bp,
        "floors": FLOORS,
        "widths": WIDTHS,
        "rows": rows,
        "engine_identity": identity,
        "verdict_block": body,
        "verdict": body["verdict"],
        "notes": [
            "mean_commodity_weight is the mean of the class weight actually held at each "
            "decision, not an attribution share.",
            "capacity uses the parent faces' quotient aum = pct / p90(weight / same-day "
            "traded value); it is a liquidity statement, not a permission.",
            "a floor can only re-weight commodity names already picked; a decision with no "
            "commodity name counts in starve_rate and the floor is NOT met there.",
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
    problems = []
    rows = doc.get("rows") or []
    expect = len(WIDTHS) * len(FLOORS)
    if len(rows) != expect:
        problems.append("rows=%d expected=%d" % (len(rows), expect))
    if not doc.get("engine_identity", {}).get("identical"):
        problems.append("engine identity does not hold -- the face is not publishable")
    body = verdict_for(rows)
    if body["verdict"] != doc.get("verdict_block", {}).get("verdict"):
        problems.append("verdict re-derives to %s, published %s"
                        % (body["verdict"], doc.get("verdict_block", {}).get("verdict")))
    # every non-zero floor arm must actually hold at or above its floor on average, or the
    # printed mix is not the mix the arm ran
    for r in rows:
        if r["floor"] > 0 and r.get("mean_commodity_weight") is not None:
            if r["mean_commodity_weight"] + 1e-9 < r["floor"] * (1.0 - r.get("starve_rate", 0.0)):
                problems.append("N%d f%.2f holds %.4f commodity on average -- below its floor"
                                % (r["width"], r["floor"], r["mean_commodity_weight"]))
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "drawdown_gain_pp": doc.get("verdict_block", {}).get("drawdown_gain_pp")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def _synth_panel(n_bars=220, n_names=8):
    """220 bars: E.MIN_HIST is 120, so a 120-bar panel never has an eligible decision."""
    idx = pd.bdate_range("2022-01-03", periods=n_bars)
    rng = np.random.default_rng(7)
    cols = ["S%d" % i for i in range(n_names)]
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, (n_bars, n_names)), axis=0),
                         index=idx, columns=cols)
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(1e8, index=idx, columns=cols)
    return close, openp, amt


def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        assert cond, msg
        legs += 1

    cls = pd.Series({"S0": "commodity", "S1": "commodity", "S2": "equity", "S3": "equity"})
    # L1 a floor lifts commodity and keeps the book fully invested
    w = {"S0": 0.25, "S1": 0.25, "S2": 0.25, "S3": 0.25}
    w2, bound = apply_floor(w, cls, 0.60)
    chk(bound and abs(class_weight(w2, cls, "commodity") - 0.60) < 1e-12, "floor lifted %s" % w2)
    chk(abs(sum(w2.values()) - 1.0) < 1e-12, "sum one")
    # L2 a decision with no commodity name cannot meet the floor -- it is not faked
    w3, bound3 = apply_floor({"S2": 0.5, "S3": 0.5}, cls, 0.15)
    chk(not bound3 and w3 == {"S2": 0.5, "S3": 0.5}, "starved stays put %s" % w3)
    # L3 an arm already above the floor is untouched
    w4, bound4 = apply_floor({"S0": 0.5, "S2": 0.5}, cls, 0.15)
    chk(not bound4 and abs(w4["S0"] - 0.5) < 1e-12, "already above")
    # L4 capacity quotient matches the parent faces
    trades = [{"date": pd.Timestamp("2022-01-03"), "delta": {"S0": 0.01}},
              {"date": pd.Timestamp("2022-01-04"), "delta": {"S0": 0.05}}]
    amt = pd.DataFrame({"S0": [1.0, 1.0]}, index=pd.to_datetime(["2022-01-03", "2022-01-04"]))
    chk(capacity(trades, amt, 0.05) == round(0.05 / 0.05, 0), "capacity quotient")
    # L5 verdict three states
    def row(width, floor, maxdd, cagr=0.13, aum=1e7):
        return {"width": width, "floor": floor, "maxdd": maxdd, "cagr": cagr,
                "sharpe": 1.0, "aum_5pct": aum, "bind_rate": 0.5, "starve_rate": 0.1}
    base = row(35, 0.0, -0.26)
    chk(verdict_for([base, row(35, 0.15, -0.18)])["verdict"] == "FLOOR_BUYS_BACK_DRAWDOWN",
        "restore")
    chk(verdict_for([base, row(35, 0.15, -0.23)])["verdict"] == "FLOOR_PARTIALLY_RESTORES",
        "partial")
    chk(verdict_for([base, row(35, 0.15, -0.258)])["verdict"] == "FLOOR_IS_NOT_THE_LEVER",
        "not the lever")
    # L5b the SHALLOWEST arm wins even though drawdowns are negative numbers (r2563 live
    # bug: min() picked the deepest arm and printed +0.17pp where the truth was +2.06pp)
    v_multi = verdict_for([row(35, 0.0, -0.2593), row(35, 0.15, -0.2576),
                           row(35, 0.25, -0.2387)])
    chk(v_multi["best_floor"]["floor"] == 0.25
        and abs(v_multi["drawdown_gain_pp"] - 2.06) < 1e-6,
        "shallowest arm wins -> %s" % v_multi["best_floor"])
    # L6 floor=0 is exactly run_book on a synthetic panel
    close, openp, amt = _synth_panel()
    sc = close.pct_change(20)
    c = pd.Series({k: "commodity" if k.endswith("0") else "equity" for k in close.columns})
    a_ser, _ = W.run_book(close, openp, amt, sc, 5, 4, cost=0.001)
    b_ser, _, _, info = run_book_floor(close, openp, amt, sc, c, 5, 4, floor=0.0, cost=0.001)
    chk(float(np.max(np.abs(a_ser.values - b_ser.reindex(a_ser.index).values))) < 1e-9,
        "floor=0 is run_book")
    chk(info["floor_bound"] == 0, "no binding at floor 0")
    # L7 a mid floor binds sometimes and never breaks the book. Deterministic picks: a
    # descending score always takes S0..S3, so commodity is exactly half the book and
    # a 0.60 floor must bind at every rebalance.
    c2 = pd.Series({k: "commodity" if k in ("S0", "S1") else "equity" for k in close.columns})
    sc2 = pd.DataFrame({k: -float(i) for i, k in enumerate(close.columns)}, index=close.index)
    ser7, tr7, mixes7, info7 = run_book_floor(close, openp, amt, sc2, c2, 5, 4, floor=0.60,
                                              cost=0.001, record_trades=True)
    chk(info7["floor_bound"] > 0, "floor binds on synth")
    chk(all(abs(sum(m.values()) - 1.0) < 1e-9 for m in mixes7), "mixes sum to one")
    chk(all(m.get("commodity", 0.0) >= 0.60 - 1e-9 for m in mixes7), "every bound mix meets floor")
    # L8 the starve counter is what tells an unmet floor apart from an idle one
    chk(0.0 <= info7["starve_rate"] <= 1.0, "starve rate bounded")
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
