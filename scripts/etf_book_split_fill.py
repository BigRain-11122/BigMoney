"""Does the 1%-of-ADV line cost anything when the ticket is split over days?

The bank's only open question (card 33, ``execution_line_1pct_vs_5pct``) is a question
about two rulers that are both hanging on the wall: the capacity frontier is built on
``CAP_BASE = 1%`` of ADV, while the delivery card and the bank's capacity card judge a
book at ``max_share_of_adv = 5%``.  On today's 2,471,448 order ticket the 1% line needs
1.61% of ADV on the worst legs, so a same-day fill would break the ruler.

This face answers it by replaying the production candidate (``nobond_vt08``, entry at the
next open, 5 names, 20-day rebalance, 10bp/side) three ways:

  * ``same_day_uncapped`` -- the published engine's own convention: the whole trade
    fills on the next open, participation ignored.  This arm must reproduce the
    published ``nobond_vt08`` lag-1 CAGR (the repro leg, tolerance 0.05pp);
  * ``split_Nd_at_cap`` -- the same decisions, but the order is equally sliced over N
    fills and every fill is capped at 1% of that name's trailing-20 mean turnover.
    A slice the cap cannot take rolls into the next day instead of over-trading.

What is measured: the annual net loss of the split arms against the same-day arm, the
number of days the worst leg needs to finish (the card's H2), and the k / cash path.
The face writes only its own files; it changes no position, rule or ledger.

  python scripts/etf_book_split_fill.py run
  python scripts/etf_book_split_fill.py check
  python scripts/etf_book_split_fill.py --selftest
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from scripts import etf_composite_pf as E
from scripts import etf_robust_pf as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_split_fill.json")
CARD = os.path.join(ROOT, "research", "cells", "execution_line_1pct_vs_5pct.json")
PUBLISHED = os.path.join(ROOT, "results", "etf_nobond_vt.json")

# fallbacks only: the bank card wins whenever it is on disk
CAPITAL = 2471448.0
N_HOLD = 5
REBAL = 20
COST = 0.0010
VOL_TARGET = 0.08
ADV_WINDOW = 20
CAP_SHARE = 0.01
SPLITS = (1, 2, 3)
ARMS = (("same_day_uncapped", 1, None),
        ("split_1d_at_cap", 1, CAP_SHARE),
        ("split_2d_at_cap", 2, CAP_SHARE),
        ("split_3d_at_cap", 3, CAP_SHARE))
TOL = 1e-9
MATERIAL = 1e-6  # a weight below this (about 2.5 CNY on the ticketed book) is float residue


def load_question(path=CARD):
    """Card 33's own parameters; the constants above are the documented fallback."""
    q = {"capital_cny": CAPITAL, "n_hold": N_HOLD, "rebal": REBAL,
         "cost_bp_side": COST * 1e4, "vol_target": VOL_TARGET,
         "adv_window": ADV_WINDOW, "max_share_of_adv": CAP_SHARE,
         "split_days": list(SPLITS), "source": "fallback"}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            card = json.load(fh)
        p = card.get("params") or {}
        for key, src in (("capital_cny", "capital_cny"), ("n_hold", "n_hold"),
                         ("rebal", "rebal"), ("vol_target", "vol_target"),
                         ("adv_window", "adv_window"),
                         ("max_share_of_adv", "max_share_of_adv")):
            if p.get(src) is not None:
                q[key] = p[src]
        if p.get("cost_bp_side") is not None:
            q["cost_bp_side"] = p["cost_bp_side"]
        if p.get("split_days"):
            q["split_days"] = list(p["split_days"])
        q["source"] = "research/cells/execution_line_1pct_vs_5pct.json"
        q["card_id"] = card.get("id")
        q["exit_axis"] = card.get("exit_axis")
    return q


def book_vol(op_rets, book, upto, window=60):
    """The published sizing rule's own estimate: vol of the equal-weight book."""
    if not book:
        return np.nan
    w = op_rets.loc[:upto].tail(window)[list(book)]
    if w.shape[0] < 20:
        return np.nan
    cov = w.cov().to_numpy()
    weights = np.full(len(book), 1.0 / len(book))
    return float(np.sqrt(weights @ cov @ weights) * np.sqrt(252))


def split_series(close, openp, amt, score, capital, rebal=REBAL, n_hold=N_HOLD,
                 cost=COST, vol_target=VOL_TARGET, split_days=1, cap_share=None,
                 adv_window=ADV_WINDOW, start=None, vol_window=60, diag=None):
    """The published engine (entry at next open) with an explicit fill schedule.

    ``split_days`` is the number of equal slices the order is cut into; ``cap_share``
    caps each day's fill at that fraction of the name's trailing turnover.  With
    ``split_days=1`` and ``cap_share=None`` this is bit-identical to
    ``etf_robust_pf.open_to_open_equity(..., entry_lag=1)``: the whole delta fills on
    the next open, no participation ruler.
    """
    start = start or R.START
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]
    op_rets = op.pct_change()
    adv = amt.reindex(columns=close.columns).rolling(adv_window, min_periods=10).mean()

    equity = 1.0
    held = {}
    daily = []
    order = None
    fills = []
    cash_path = []
    scale_path = []

    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                v = book_vol(op_rets, picks, d, window=vol_window)
                scale = 1.0
                if np.isfinite(v) and v > 0:
                    scale = float(max(0.0, min(1.0, vol_target / v)))
                target = {p: w[p] * scale for p in picks}
                total = {k: target.get(k, 0.0) - held.get(k, 0.0)
                         for k in set(target) | set(held)}
                order = {"total": total, "exec": {}, "days": 0, "start": d,
                         "target": target, "legs": {}, "daily": [],
                         "decision": str(d.date())}
                scale_path.append((d, scale))

        # 1) the bar between this decision and the fill is still the OLD book
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)

        # 2) fill at the open of nxt, with the turnover known by bar d
        if order is not None:
            order["days"] += 1
            k = min(order["days"], split_days)
            day_cost = 0.0
            for name in list(order["total"]):
                tot = order["total"][name]
                if tot == 0.0:
                    continue
                done = order["exec"].get(name, 0.0)
                if order["days"] <= split_days:
                    want = tot * (k / split_days) - done
                else:
                    want = tot - done
                if abs(want) <= TOL:
                    if abs(tot - done) <= TOL and name not in order["legs"] \
                            and abs(tot) > MATERIAL:
                        order["legs"][name] = order["days"]
                    continue
                take = abs(want)
                if cap_share is not None:
                    a = adv.at[d, name] if name in adv.columns else np.nan
                    if np.isfinite(a) and a > 0:
                        cap_w = cap_share * float(a) / (capital * equity)
                        take = min(take, cap_w)
                    else:
                        take = 0.0  # unmeasured turnover cannot be traded honestly
                take = math.copysign(min(take, abs(tot - done)), want)
                held[name] = held.get(name, 0.0) + take
                order["exec"][name] = done + take
                day_cost += abs(take)
                if abs(tot - order["exec"][name]) <= TOL and name not in order["legs"] \
                        and abs(tot) > MATERIAL:
                    order["legs"][name] = order["days"]
            equity *= (1.0 - cost * day_cost)
            order["daily"].append(day_cost)
            if all(abs(order["total"][n] - order["exec"].get(n, 0.0)) <= TOL
                   for n in order["total"]):
                fills.append({"decision": order["decision"], "days": order["days"],
                              "legs": dict(order["legs"]),
                              "max_day": round(max(order["daily"]), 8),
                              "daily": [round(x, 8) for x in order["daily"]],
                              "traded": round(sum(abs(v) for v in order["exec"].values()), 6)})
                order = None

        daily.append((nxt, equity))
        cash_path.append(1.0 - sum(held.values()))

    ser = pd.Series(dict(daily)).sort_index()
    stats = {"n_fills": len(fills), "fills": fills,
             "mean_cash": float(np.mean(cash_path)) if cash_path else None,
             "mean_scale": float(np.mean([s for _d, s in scale_path])) if scale_path else None}
    if order is not None:
        stats["unfinished_by_cutoff"] = True
    return ser, stats


def leg_days(fills):
    """Distribution of days-to-complete over every traded leg, not just the worst."""
    days = []
    for f in fills:
        for _name, n in f["legs"].items():
            days.append(int(n))
    if not days:
        return {"n": 0, "worst": None, "median": None, "p90": None, "over_3d": 0}
    arr = np.array(days, dtype=float)
    return {"n": int(len(arr)), "worst": int(arr.max()),
            "median": float(np.median(arr)), "p90": float(np.percentile(arr, 90)),
            "p99": float(np.percentile(arr, 99)),
            "over_3d": int((arr > 3).sum()),
            "over_3d_pct": round(100.0 * float((arr > 3).mean()), 3)}


def published_baseline(path=PUBLISHED):
    """The published nobond_vt08 lag-1 CAGR (the number this face must reproduce)."""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    for run in d.get("runs", []):
        if run.get("label") == "nobond_vt08":
            cal = run.get("caliber") or {}
            return cal.get("entry_lag1_cagr")
    return None


def run():
    q = load_question()
    capital = float(q["capital_cny"])
    cost = float(q["cost_bp_side"]) / 1e4
    close, openp, amt, feats = E.build_panel()
    from scripts import etf_equity_alpha as A
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)
    score = E.build_score(close[cols], amt[cols], feats)
    cutoff = str(close.index[-1].date())

    arms = []
    series = {}
    for label, split, cap in ARMS:
        ser, st = split_series(close[cols], openp[cols], amt[cols], score, capital,
                               rebal=int(q["rebal"]), n_hold=int(q["n_hold"]),
                               cost=cost, vol_target=float(q["vol_target"]),
                               split_days=split, cap_share=cap,
                               adv_window=int(q["adv_window"]))
        m = R.stats(ser, label)
        m.update({"split_days": split,
                  "cap_share": None if cap is None else cap,
                  "leg_days": leg_days(st["fills"]),
                  "mean_cash": None if st["mean_cash"] is None else round(st["mean_cash"], 4),
                  "mean_scale": None if st["mean_scale"] is None else round(st["mean_scale"], 4),
                  "unfinished_by_cutoff": bool(st.get("unfinished_by_cutoff", False))})
        arms.append(m)
        series[label] = ser
        print(label, m["cagr"], m["sharpe"], "legs", m["leg_days"], flush=True)

    base = arms[0]["cagr"]
    for m in arms:
        m["loss_pp"] = round((base - m["cagr"]) * 100.0, 4)
    pub = published_baseline()
    repro_gap = None if pub is None else round((base - float(pub)) * 100.0, 4)

    two = [m for m in arms if m["label"] == "split_2d_at_cap"][0]
    h1 = abs(two["loss_pp"]) <= 0.5
    h2 = (two["leg_days"]["worst"] is not None and two["leg_days"]["worst"] <= 3)
    h3 = repro_gap is not None and abs(repro_gap) <= 0.05
    if not h3:
        verdict = "BASELINE_DOES_NOT_REPRODUCE"
    elif not h1:
        verdict = "SPLIT_EATS_MORE_THAN_HALF_THE_EDGE"
    elif not h2:
        verdict = "WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS"
    else:
        verdict = "SPLIT_2D_KEEPS_THE_EDGE"

    out = {
        "evidence_cutoff": cutoff,
        "question": q,
        "universe": len(cols),
        "flips_repaired": n_flip,
        "arms": arms,
        "baseline_published_cagr": pub,
        "repro_gap_pp": repro_gap,
        "verdict": verdict,
        "crit": {"H1_loss_at_2d_pp_max": 0.5, "H2_worst_leg_days_max": 3,
                 "H3_repro_tol_pp": 0.05},
        "answers": {
            "a_execution_gate": (f"the 1% line needs a split; the 2-day arm loses "
                                 f"{two['loss_pp']:.2f}pp/yr and its worst leg needs "
                                 f"{two['leg_days']['worst']} day(s)"),
            "b_ticket_line": ("split over 2 fills, each capped at 1% of ADV; the same-day "
                              "uncapped arm is the published convention"),
            "c_live_page": (f"print the 2-day loss ({two['loss_pp']:.2f}pp/yr) and the "
                            f"worst-leg tail ({two['leg_days']['over_3d']} legs over 3d) "
                            f"beside the capacity line"),
        },
        "caliber": {
            "engine": "nobond_vt08 lag1 next-open, 5 names, rebal 20, 10bp/side, 8% vol target",
            "adv": "trailing-20 mean turnover read on the decision bar, known before the fill",
            "cost": "charged per fill day on the executed weight; no free slicing",
            "k": "the 8% sizing scale is unchanged across arms; actual cash is printed",
        },
    }
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print(json.dumps({k: out[k] for k in ("verdict", "repro_gap_pp", "evidence_cutoff")},
                     ensure_ascii=False), flush=True)
    return 0


def check():
    if not os.path.exists(OUT):
        print("CHECK NO FACE: run first")
        return 2
    with open(OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    arms = {a["label"]: a for a in d.get("arms", [])}
    if "same_day_uncapped" not in arms or "split_2d_at_cap" not in arms:
        print("CHECK FAILED: arms missing")
        return 2
    base = arms["same_day_uncapped"]["cagr"]
    two = arms["split_2d_at_cap"]
    loss = round((base - two["cagr"]) * 100.0, 4)
    if abs(loss - two["loss_pp"]) > 1e-6:
        print("CHECK FAILED: 2d loss %r != printed %r" % (loss, two["loss_pp"]))
        return 2
    pub = published_baseline()
    repro = None if pub is None else round((base - float(pub)) * 100.0, 4)
    if d.get("repro_gap_pp") is not None and repro is not None:
        if abs(d["repro_gap_pp"] - repro) > 1e-6:
            print("CHECK FAILED: repro gap moved %r -> %r" % (d["repro_gap_pp"], repro))
            return 2
    worst = two["leg_days"]["worst"]
    h1, h2 = abs(loss) <= 0.5, worst is not None and worst <= 3
    h3 = repro is not None and abs(repro) <= 0.05
    verdict = ("BASELINE_DOES_NOT_REPRODUCE" if not h3 else
               ("SPLIT_EATS_MORE_THAN_HALF_THE_EDGE" if not h1 else
                ("WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS" if not h2 else
                 "SPLIT_2D_KEEPS_THE_EDGE")))
    if verdict != d.get("verdict"):
        print("CHECK FAILED: verdict %r -> %r" % (d.get("verdict"), verdict))
        return 2
    print("CHECK OK verdict=%s loss_2d=%.2fpp worst_leg=%s repro=%.3fpp"
          % (verdict, loss, worst, -1.0 if repro is None else repro))
    return 0


# --------------------------------------------------------------------------- selftest
def _panel():
    """A deterministic toy panel: 8 names, 800 bars from 2018 (so 2020 decisions have ADV)."""
    n, m = 800, 8
    idx = pd.bdate_range("2018-01-01", periods=n)
    names = ["S%d" % i for i in range(m)]
    base = np.array([10.0 + i for i in range(m)])
    drift = np.array([0.0006 * (i + 1) for i in range(m)])
    phase = np.linspace(0, 3.0 * np.pi, n)
    close = pd.DataFrame(
        {names[i]: base[i] * np.exp(drift[i] * np.arange(n) + 0.06 * np.sin(phase + i))
         for i in range(m)}, index=idx)
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(1.0e8, index=idx, columns=names)
    score = pd.DataFrame(
        {names[i]: np.cos(0.02 * np.arange(n) + 0.7 * i) for i in range(m)}, index=idx)
    return close, openp, amt, score, names, idx


def selftest():
    ok = 0
    total = 0

    def leg(name, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
            print("PASS", name)
        else:
            print("FAIL", name)

    close, openp, amt, score, names, idx = _panel()

    # L1: split=1, no cap reproduces the published engine (entry_lag=1, vol target)
    ser_ref, _t = R.open_to_open_equity(close, openp, amt, score, 20, 5, 0.0010,
                                        vol_target=0.08, entry_lag=1)
    ser, st = split_series(close, openp, amt, score, 1.0e9, split_days=1,
                           cap_share=None)
    gap = float((ser - ser_ref).abs().max())
    leg("L1 split=1 uncapped == published engine (max gap %.2e)" % gap, gap < 1e-12)
    leg("L1b all orders complete by cutoff", not st.get("unfinished_by_cutoff", False))

    # L2/L3: a binding cap trades at most 1% ADV per leg per day and rolls over
    ser2, st2 = split_series(close, openp, amt, score, 5.0e7, split_days=1,
                             cap_share=0.01)
    cap_w = 0.01 * 1.0e8 / 5.0e7  # 0.02 weight units per leg per day
    first = st2["fills"][0]
    leg("L2 cap binds on the busiest fill day (%.4f <= 5 legs x cap %.2f)" %
        (first["max_day"], cap_w), first["max_day"] <= 5 * cap_w * 1.02
        and first["max_day"] > 0)
    leg("L3 rollover: worst leg > 1 day under the cap", max(first["legs"].values()) > 1)
    leg("L3b rollover finishes inside one rebalance window (<=20 days)",
        max(first["legs"].values()) <= 20)

    # L4: with a loose cap, a 2-day split fills exactly half per day
    ser3, st3 = split_series(close, openp, amt, score, 1.0e6, split_days=2,
                             cap_share=0.01)
    first3 = st3["fills"][0]
    leg("L4 2-day split needs 2 fill days", first3["days"] == 2)
    leg("L4b every traded leg finishes on day 2",
        all(v == 2 for v in first3["legs"].values()))

    # L5/L7: with a loose cap the split arms differ only by execution timing, and
    #        the same-day arm is not weaker
    ser4a, _ = split_series(close, openp, amt, score, 1.0e6, split_days=1, cap_share=None)
    ser4b, _ = split_series(close, openp, amt, score, 1.0e6, split_days=2, cap_share=None)
    leg("L5 split arms differ (execution timing is real)",
        abs(float(ser4a.iloc[-1]) - float(ser4b.iloc[-1])) > 0)
    leg("L7 uncapped same-day is not weaker than the 2-day split",
        float(ser4a.iloc[-1]) >= float(ser4b.iloc[-1]) - 1e-9)

    # L6: the fill bar's own turnover is never used -- ADV is read on the decision bar
    dates = [d for d in openp.index if d >= pd.Timestamp(R.START)]
    fill_bar = dates[1]
    amt6 = amt.copy()
    amt6.loc[fill_bar] = 1.0e12
    _s6, st6 = split_series(close, openp, amt6, score, 5.0e7, split_days=1, cap_share=0.01)
    leg("L6 the fill on the spike bar itself ignores that bar's turnover",
        st6["fills"][0]["daily"][0] == first["daily"][0])

    # L8: leg-day distribution helper counts every traded leg
    d = leg_days([{"legs": {"a": 1, "b": 3, "c": 3}}])
    leg("L8 leg_days median/p90/worst", d["n"] == 3 and d["worst"] == 3
        and d["median"] == 3.0 and d["over_3d"] == 0)

    print("%d/%d PASS" % (ok, total))
    return 0 if ok == total else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check"])
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.cmd == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
