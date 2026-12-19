"""Is the beta veto's +4.43pp a better book, or just a smaller one?

r2558 (`research/ETF_BOOK_RESID_REPAIR.md`) measured two name-level repairs and found
`beta_veto` (a name is pickable only while its trailing 250-bar beta <= 1.0) shaves the
in-window drawdown from -25.93% to -21.49% (+4.43pp) for -6.98pp of full-window CAGR, and
ended with the sentence it could not yet pay for: "how much of that +4.43pp is the arm
picking better names, and how much is the arm simply holding less?" It also warned, in
RR4, that "a repair that mostly refuses to hold the book is a cash position in disguise
and must be named as one".

This face pays for that decomposition. Same panel, same score, same 20-bar clock, same
N35, same cost-per-turnover, same open->open fill. The ONLY thing that changes is what
happens on a decision bar with fewer than N35 eligible names.

  base                  always fully invested (control: must BE run_book to 1e-9)
  veto_hold             beta_veto, and on a skip HOLD the previous book untouched
                        (this is r2558's published arm -- reproduced, not re-derived)
  veto_cash             beta_veto, and on a skip LIQUIDATE to cash (paying turnover)
  base_same_skip_cash   base picks, but liquidate to cash on exactly the bars where
                        veto_hold would skip (the veto's skip CALENDAR, not its names)

The decomposition is then a statement about three numbers read on one ruler (each arm's
drawdown read inside 2021-09-14 -> 2022-11-01 from that window's own running peak):

  cash leg      = window_dd(base_same_skip_cash) - window_dd(base)
                  "how much of the repair you get by not being in the market on those bars"
  selection leg = window_dd(veto_cash)           - window_dd(base_same_skip_cash)
                  "how much you get from WHICH names the veto allows, once the calendar is held fixed"
  total         = selection leg + cash leg = window_dd(veto_cash) - window_dd(base)
  hold_through  = window_dd(veto_hold) - window_dd(veto_cash)
                  "how much of r2558's published number depends on the 'hold, do not sell'
                   assumption -- i.e. on never realising the skip"

Verdict rule (frozen before the numbers, re-emitted in the receipt):
  V1 reproduction: veto_hold must reproduce r2558's +4.43pp within 0.05pp, or the face
     refuses to publish (verdict INPUT_DRIFT) -- a decomposition of a number you cannot
     reproduce is a decomposition of nothing.
  V2 additivity: |selection_leg + cash_leg - total| < 1e-9, by construction.
  V3 attribution: of the total, whichever leg carries >= 75% names the verdict
     (THE_GAIN_IS_MOSTLY_CASH / _MOSTLY_SELECTION); otherwise THE_GAIN_IS_SPLIT.
  V4 the hold-through component is published as its own number; if |hold_through| >= 1.0pp
     the published r2558 figure is called out as depending on the no-sale assumption.
  V5 cost is published per arm: a leg that buys drawdown with more CAGR than the other
     leg is the worse trade, whatever the attribution says.

Exploratory: no preregistration, no admission claim, no new backtest.

  python scripts/etf_book_veto_decomposition.py run [--bp=8]
  python scripts/etf_book_veto_decomposition.py run --check
  python scripts/etf_book_veto_decomposition.py --selftest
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
import etf_book_resid_repair as RR
from config import PATHS


import face_input_gate as FIG                            # noqa: E402  bar + pin rulers (r2857)

# r2857: this face read etf_book_resid_repair (imported as RR) and the engines but its check() only re-added its own arithmetic --
# it could not see an input move (r1311). Same bar + pin rulers as r2855/r2856.
INPUTS = [
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
    "scripts/etf_book_resid_repair.py",
]

N_HOLD = 35
REBAL = 20
COST_MAIN = 0.0008
ENGINE_TOL = 1e-9
ARMS = ("base", "veto_hold", "veto_cash", "base_same_skip_cash")

DEEP_START = pd.Timestamp("2021-09-14")
DEEP_END = pd.Timestamp("2022-11-01")

# frozen before the numbers
PUBLISHED_GAIN_PP = 4.43      # r2558, ETF_BOOK_RESID_REPAIR.md
REPRO_TOL_PP = 0.05
MAJORITY_SHARE = 0.75
HOLD_THROUGH_PP = 1.0

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_veto_decomposition.json")


def eligible_score(close, amt, score, mask):
    """Score with the standard eligibility conjunct and one arm mask, nothing else."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    return score.where(elig & mask.reindex_like(score).fillna(False))


def skip_calendar(close, openp, amt, score, mask, rebal=REBAL, n_hold=N_HOLD,
                  start=W.START):
    """Decision dates on which this mask leaves fewer than n_hold pickable names."""
    sc = eligible_score(close, amt, score, mask)
    dates = [d for d in openp.index if d >= pd.Timestamp(start)]
    out = set()
    for i in range(len(dates) - 1):
        if i % rebal == 0:
            if len(sc.loc[dates[i]].dropna()) < n_hold:
                out.add(dates[i])
    return out


def run_book_masked(close, openp, amt, score, mask, rebal=REBAL, n_hold=N_HOLD,
                    cost=COST_MAIN, start=W.START, on_skip="hold",
                    forced_skips=None):
    """`etf_walkforward_capacity.run_book` with one changed thing: the skip treatment.

    on_skip="hold"  -> a skip leaves the previous book untouched (r2558's arm)
    on_skip="cash"  -> a skip liquidates to cash and pays the turnover for doing it
    forced_skips    -> a set of decision dates forced to skip (the calendar control);
                       used to hold the veto's skip CALENDAR fixed while swapping names
    """
    if on_skip not in ("hold", "cash"):
        raise ValueError("on_skip must be 'hold' or 'cash', got %r" % (on_skip,))
    sc = eligible_score(close, amt, score, mask)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, skips, n_rebal = [], 0, 0
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            forced = forced_skips is not None and d in forced_skips
            s = sc.loc[d].dropna()
            if (not forced) and len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                n_rebal += 1
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                held = w
            else:
                skips += 1
                if on_skip == "cash" and held:
                    turn = sum(abs(held.get(k, 0.0)) for k in held)
                    equity *= (1.0 - cost * turn)
                    held = {}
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
    """Drawdown inside one fixed window, from that window's own running peak."""
    w = ser[(ser.index >= start) & (ser.index <= end)]
    if len(w) < 3:
        return None
    return float((w / w.cummax() - 1.0).min())


def decompose(rows, skip_dates=None):
    """V1..V5 as frozen at the top of this file. Pure function of the published rows.

    `skip_dates` is optional and only annotates where the calendar sits; it never
    changes a leg.
    """
    by = {r["arm"]: r for r in rows}
    need = ("base", "veto_hold", "veto_cash", "base_same_skip_cash")
    if any(a not in by or by[a].get("window_dd") is None for a in need):
        return {"verdict": "NO_ARMS", "why": "one of %s has no window drawdown" % (need,)}
    base = by["base"]["window_dd"]
    vh = by["veto_hold"]["window_dd"]
    vc = by["veto_cash"]["window_dd"]
    bc = by["base_same_skip_cash"]["window_dd"]

    cash_pp = (bc - base) * 100.0
    select_pp = (vc - bc) * 100.0
    total_pp = (vc - base) * 100.0
    published_pp = (vh - base) * 100.0
    hold_through_pp = (vh - vc) * 100.0

    repro_ok = abs(published_pp - PUBLISHED_GAIN_PP) <= REPRO_TOL_PP
    add_ok = abs((select_pp + cash_pp) - total_pp) < 1e-9

    if not repro_ok:
        verdict = "INPUT_DRIFT"
        why = ("veto_hold re-derives to %+.2fpp, r2558 published %+.2fpp "
               "(tol %.2fpp) -- not the same panel/clock" %
               (published_pp, PUBLISHED_GAIN_PP, REPRO_TOL_PP))
    elif not add_ok:
        verdict = "ARITHMETIC_BROKEN"
        why = "selection + cash != total: %+.6f" % ((select_pp + cash_pp) - total_pp)
    elif abs(total_pp) < 1e-9:
        verdict = "NO_GAIN_TO_DECOMPOSE"
        why = "total gain is zero"
    elif abs(cash_pp) >= MAJORITY_SHARE * abs(total_pp):
        verdict = "THE_GAIN_IS_MOSTLY_CASH"
        why = ("%.0f%% of the %+.2fpp comes from being in cash on the skip bars" %
               (100.0 * cash_pp / total_pp, total_pp))
    elif abs(select_pp) >= MAJORITY_SHARE * abs(total_pp):
        verdict = "THE_GAIN_IS_MOSTLY_SELECTION"
        why = ("%.0f%% of the %+.2fpp comes from which names the veto allows" %
               (100.0 * select_pp / total_pp, total_pp))
    else:
        verdict = "THE_GAIN_IS_SPLIT"
        why = "cash %+.2fpp / selection %+.2fpp of %+.2fpp" % (cash_pp, select_pp, total_pp)

    return {
        "verdict": verdict, "why": why,
        "window": [str(DEEP_START.date()), str(DEEP_END.date())],
        "base_window_dd": round(base, 6),
        "selection_leg_pp": round(select_pp, 4),
        "cash_leg_pp": round(cash_pp, 4),
        "total_pp": round(total_pp, 4),
        "published_gain_pp": round(published_pp, 4),
        "hold_through_pp": round(hold_through_pp, 4),
        "published_depends_on_no_sale": bool(abs(hold_through_pp) >= HOLD_THROUGH_PP),
        "reproduction_ok": bool(repro_ok),
        "r2558_reference_pp": PUBLISHED_GAIN_PP,
        "legs": {
            "cagr_change_pp": {
                "veto_hold": round((by["veto_hold"]["cagr"] - by["base"]["cagr"]) * 100.0, 4),
                "veto_cash": round((by["veto_cash"]["cagr"] - by["base"]["cagr"]) * 100.0, 4),
                "base_same_skip_cash": round(
                    (by["base_same_skip_cash"]["cagr"] - by["base"]["cagr"]) * 100.0, 4),
            },
            "skips": {a: by[a].get("skips") for a in need},
        },
        # The drawdown decomposition above and the CAGR price below are two views of the
        # same three books; publishing only the first would let a leg that buys nothing
        # on the risk axis still look free.
        "cagr_legs_pp": {
            "cash_leg": round(
                (by["base_same_skip_cash"]["cagr"] - by["base"]["cagr"]) * 100.0, 4),
            "selection_leg": round(
                (by["veto_cash"]["cagr"] - by["base_same_skip_cash"]["cagr"]) * 100.0, 4),
            "total": round((by["veto_cash"]["cagr"] - by["base"]["cagr"]) * 100.0, 4),
        },
        "skip_dates": list(skip_dates) if skip_dates is not None else None,
    }


def run(bp=8, out_path=OUT_JSON):
    cost = bp / 1e4
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    beta = RR.beta_panel(close[cols])
    cutoff = str(pd.Timestamp(openp.index.max()).date())
    print("universe", len(cols), "cutoff", cutoff, flush=True)

    masks = {
        "base": RR.mask_for("base", close[cols], beta),
        "veto_hold": RR.mask_for("beta_veto", close[cols], beta),
    }
    cal = skip_calendar(close[cols], openp[cols], amt[cols], score, masks["veto_hold"])
    cal_sorted = sorted(str(pd.Timestamp(d).date()) for d in cal)
    in_window = [d for d in cal_sorted
                 if str(DEEP_START.date()) <= d <= str(DEEP_END.date())]
    print("skip calendar: %d decision bars (%d inside the drawdown window)"
          % (len(cal), len(in_window)), flush=True)

    plans = [
        ("base", masks["base"], "hold", None),
        ("veto_hold", masks["veto_hold"], "hold", None),
        ("veto_cash", masks["veto_hold"], "cash", None),
        ("base_same_skip_cash", masks["base"], "cash", cal),
    ]

    rows = []
    for arm, mask, on_skip, forced in plans:
        ser, info = run_book_masked(close[cols], openp[cols], amt[cols], score, mask,
                                    rebal=REBAL, n_hold=N_HOLD, cost=cost,
                                    on_skip=on_skip, forced_skips=forced)
        m = A.stats2(ser, arm)
        live = mask.loc[mask.index >= pd.Timestamp(W.START)]
        share = round(float(live.to_numpy(dtype=float).mean()), 4) if len(live) else None
        row = {
            "arm": arm, "on_skip": on_skip, "forced_calendar": forced is not None,
            "cagr": m["cagr"], "sharpe": m["sharpe"], "maxdd": m["maxdd"],
            "window_dd": window_dd(ser),
            "pickable_share": share,
            "skip_rate": info["skip_rate"], "rebalances": info["rebalances"],
            "skips": info["skips"],
        }
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

    # Control: the base arm must BE run_book. Re-derive rather than trust the loop.
    ctrl_ser, _ = W.run_book(close[cols], openp[cols], amt[cols], score, REBAL, N_HOLD,
                             cost=cost)
    base_ser, _ = run_book_masked(close[cols], openp[cols], amt[cols], score,
                                  masks["base"], rebal=REBAL, n_hold=N_HOLD, cost=cost)
    dev = float(np.max(np.abs(ctrl_ser.values - base_ser.reindex(ctrl_ser.index).values)))
    identity = {"identical": dev <= ENGINE_TOL, "max_abs_curve_dev": dev,
                "cell": "N%d_R%d" % (N_HOLD, REBAL)}

    body = decompose(rows, skip_dates=cal_sorted)
    out = {
        "evidence_cutoff": cutoff,
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "universe": len(cols),
        "n_hold": N_HOLD, "rebal": REBAL, "cost_bp_side": bp,
        "arms": list(ARMS),
        "skip_calendar_dates": len(cal),
        "skip_calendar_dates_in_window": len(in_window),
        "skip_calendar_first": cal_sorted[:5],
        "skip_calendar_last": cal_sorted[-5:],
        "rows": rows,
        "engine_identity": identity,
        "verdict_block": body,
        "verdict": body["verdict"],
        "notes": [
            "One ruler: every arm's drawdown is read inside 2021-09-14 -> 2022-11-01 from "
            "that window's own running peak (r2558 RR1), so no arm borrows a peak from "
            "outside the window.",
            "cash leg = base_same_skip_cash - base, i.e. the veto's skip CALENDAR applied "
            "to the base book; selection leg = veto_cash - base_same_skip_cash, i.e. the "
            "names, with the calendar held fixed. They sum to veto_cash - base exactly.",
            "hold_through_pp = veto_hold - veto_cash: the part of r2558's published number "
            "that exists only because 'hold the previous book' never realises the skip.",
            "veto_cash and base_same_skip_cash pay turnover for liquidating; veto_hold "
            "does not trade on a skip. That difference is the thing being measured, not "
            "an oversight.",
            "skip_rate counts decisions with fewer than N_HOLD eligible names; the "
            "calendar control reuses exactly those dates.",
            "skip_calendar_dates_in_window==0 means the cash leg is structurally zero: no "
            "skip bar lives inside 2021-09-14 -> 2022-11-01, so liquidating or holding on "
            "those bars cannot move a drawdown read inside that window. Read the zero as "
            "'the calendar never fired here', never as 'cash is free'.",
            "Exploratory: one book, one engine, one cutoff, N35/R20/8bp. Not a new "
            "backtest -- same panel, same score, same clock, only the skip treatment.",
        ],
    }
    if not identity["identical"]:
        out["verdict"] = "INPUT_DRIFT"
        out["verdict_block"] = dict(body, verdict="INPUT_DRIFT",
                                    why="base arm is not run_book: dev=%r" % dev)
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
    body = decompose(rows)
    if body["verdict"] != doc.get("verdict_block", {}).get("verdict"):
        problems.append("verdict re-derives to %s, published %s"
                        % (body["verdict"], doc.get("verdict_block", {}).get("verdict")))
    # the two cash arms must actually be distinguishable from their hold counterparts,
    # otherwise the decomposition is a null and must say so rather than print zeros
    if (doc.get("skip_calendar_dates") or 0) == 0:
        problems.append("skip calendar is empty -- there is nothing to decompose")
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "total_pp": doc.get("verdict_block", {}).get("total_pp"),
           "selection_leg_pp": doc.get("verdict_block", {}).get("selection_leg_pp"),
           "cash_leg_pp": doc.get("verdict_block", {}).get("cash_leg_pp")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def _synth_panel(n_bars=420, n_names=8):
    """Long enough for E.MIN_HIST and for decisions; a thin book is built on purpose."""
    idx = pd.bdate_range("2021-01-04", periods=n_bars)
    rng = np.random.default_rng(7)
    cols = ["S%02d" % i for i in range(n_names)]
    rets = rng.normal(0.0003, 0.011, (n_bars, n_names))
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
    alltrue = pd.DataFrame(True, index=close.index, columns=close.columns)
    sc = close.pct_change(20)

    # L1 base + hold is exactly run_book (the identity leg)
    st = close.index[E.MIN_HIST + 5]
    a_ser, _ = W.run_book(close, openp, amt, sc, 5, 4, cost=0.001, start=st)
    b_ser, info = run_book_masked(close, openp, amt, sc, alltrue, rebal=5, n_hold=4,
                                  cost=0.001, start=st)
    chk(float(np.max(np.abs(a_ser.values - b_ser.reindex(a_ser.index).values))) < 1e-9,
        "base+hold is run_book")
    chk(info["skips"] == 0, "an all-True mask cannot skip: %s" % info)
    # L2 an all-True mask with on_skip='cash' is still run_book (no skip, no liquidation)
    c_ser, c_info = run_book_masked(close, openp, amt, sc, alltrue, rebal=5, n_hold=4,
                                    cost=0.001, start=st, on_skip="cash")
    chk(float(np.max(np.abs(a_ser.values - c_ser.reindex(a_ser.index).values))) < 1e-9,
        "cash mode is a no-op when nothing is skipped")
    chk(c_info["skips"] == 0, "cash mode must not invent skips")
    # L3 a mask that thins out on alternating decision bars skips; cash mode must flatten
    # the book and pay for it. (An always-thin mask is a bad control: it never holds
    # anything, so both modes sit at 1.0 and the leg is a null for the wrong reason.)
    thin = pd.DataFrame(False, index=close.index, columns=close.columns)
    dates_all = [d for d in close.index if d >= st]
    for i in range(len(dates_all)):
        if i % 5 == 0 and (i // 5) % 2 == 0:
            thin.loc[dates_all[i]] = True
    cal = skip_calendar(close, openp, amt, sc, thin, rebal=5, n_hold=4, start=st)
    chk(len(cal) > 0, "thinning mask must produce a skip calendar")
    hold_ser, hi = run_book_masked(close, openp, amt, sc, thin, rebal=5, n_hold=4,
                                   cost=0.001, start=st, on_skip="hold")
    cash_ser, ci = run_book_masked(close, openp, amt, sc, thin, rebal=5, n_hold=4,
                                   cost=0.001, start=st, on_skip="cash")
    chk(hi["skips"] == ci["skips"] == len(cal), "both modes skip on the same calendar")
    chk(cash_ser.iloc[-1] != hold_ser.iloc[-1],
        "liquidating on a skip must change the curve, else the leg is a null")
    chk(cash_ser.iloc[-1] < hold_ser.iloc[-1],
        "paying turnover to sell must cost money when the skip is a no-trade bar")
    # L4 forced calendar on an all-True mask must BE cash mode on the thin mask: on every
    # non-skip bar the thin mask is all-True, so the two books pick the same names and
    # trade on the same calendar. A decomposition built on a calendar that does not
    # transfer between books would be measuring the calendar's bug, not the names.
    forced_ser, fi = run_book_masked(close, openp, amt, sc, alltrue, rebal=5, n_hold=4,
                                     cost=0.001, start=st, on_skip="cash", forced_skips=cal)
    chk(fi["skips"] == len(cal), "forced calendar must fire on every skipped bar")
    chk(float(np.max(np.abs(forced_ser.values - cash_ser.values))) < 1e-12,
        "forced calendar on the base book must equal the thin book's cash mode")
    # L5 window_dd reads inside the window from THAT window's own peak
    idx5 = pd.bdate_range("2021-09-01", periods=40)
    vals5 = np.concatenate([np.full(10, 2.0), np.linspace(1.2, 0.9, 20),
                            np.linspace(0.9, 1.3, 10)])
    ser5 = pd.Series(vals5, index=idx5)
    chk(abs(window_dd(ser5, idx5[10], idx5[29]) - (-0.25)) < 1e-9,
        "window dd must use the window's own peak")
    # L6 decompose arithmetic: legs sum to total, and attribution flips with the legs
    def row(arm, wdd, cagr=0.13, skips=0):
        return {"arm": arm, "window_dd": wdd, "cagr": cagr, "maxdd": -0.26,
                "sharpe": 1.0, "skip_rate": 0.0, "skips": skips}
    base = row("base", -0.2593)
    # cash-dominated: base_same_skip_cash carries most of the move
    d = decompose([base, row("veto_hold", -0.2149), row("veto_cash", -0.2149),
                   row("base_same_skip_cash", -0.2200)])
    chk(abs(d["selection_leg_pp"] + d["cash_leg_pp"] - d["total_pp"]) < 1e-9,
        "legs must sum to total")
    chk(d["verdict"] == "THE_GAIN_IS_MOSTLY_CASH", "cash-dominated -> %s" % d["verdict"])
    # selection-dominated
    d2 = decompose([base, row("veto_hold", -0.2149), row("veto_cash", -0.2149),
                    row("base_same_skip_cash", -0.2580)])
    chk(d2["verdict"] == "THE_GAIN_IS_MOSTLY_SELECTION",
        "selection-dominated -> %s" % d2["verdict"])
    # split
    d3 = decompose([base, row("veto_hold", -0.2149), row("veto_cash", -0.2149),
                    row("base_same_skip_cash", -0.2371)])
    chk(d3["verdict"] == "THE_GAIN_IS_SPLIT", "split -> %s" % d3["verdict"])
    # L6b reproduction gate: a published number that moved must not be decomposed
    d4 = decompose([row("base", -0.30), row("veto_hold", -0.10), row("veto_cash", -0.10),
                    row("base_same_skip_cash", -0.20)])
    chk(d4["verdict"] == "INPUT_DRIFT", "stale published number -> %s" % d4["verdict"])
    # L6c hold-through is published as its own number
    d5 = decompose([base, row("veto_hold", -0.2149), row("veto_cash", -0.1500),
                    row("base_same_skip_cash", -0.2371)])
    chk(abs(d5["hold_through_pp"] - (-6.49)) < 1e-9,
        "hold-through must be veto_hold - veto_cash: %s" % d5["hold_through_pp"])
    chk(d5["published_depends_on_no_sale"] is True, "6.49pp must trip the no-sale flag")
    # L6d the CAGR price decomposes on the same three books and must sum too -- a leg
    # that buys drawdown for free on paper is the one thing this face exists to catch
    d6 = decompose([row("base", -0.2593, cagr=0.1316), row("veto_hold", -0.2149, cagr=0.0618),
                    row("veto_cash", -0.2149, cagr=0.0618),
                    row("base_same_skip_cash", -0.2593, cagr=0.0752)])
    cl = d6["cagr_legs_pp"]
    chk(abs(cl["cash_leg"] - (-5.64)) < 1e-9 and abs(cl["selection_leg"] - (-1.34)) < 1e-9,
        "cagr legs must split -5.64/-1.34: %s" % cl)
    chk(abs(cl["cash_leg"] + cl["selection_leg"] - cl["total"]) < 1e-9,
        "cagr legs must sum to the total")
    # L6e skip_dates is an annotation: passing it must not move a single leg
    rows7 = [row("base", -0.2593, cagr=0.1316), row("veto_hold", -0.2149, cagr=0.0618),
             row("veto_cash", -0.2149, cagr=0.0618),
             row("base_same_skip_cash", -0.2593, cagr=0.0752)]
    d7 = decompose(rows7, skip_dates=["2021-01-01", "2021-02-01"])
    chk(d7["selection_leg_pp"] == d6["selection_leg_pp"]
        and d7["skip_dates"] == ["2021-01-01", "2021-02-01"],
        "skip_dates must annotate, not compute")
    # L7 the skip calendar is causal and mask-driven: a wider mask can only shrink it
    narrow = pd.DataFrame(False, index=close.index, columns=close.columns)
    narrow["S00"] = True
    wide = narrow.copy()
    wide[["S01", "S02"]] = True
    cal_n = skip_calendar(close, openp, amt, sc, narrow, rebal=5, n_hold=4, start=st)
    cal_w = skip_calendar(close, openp, amt, sc, wide, rebal=5, n_hold=4, start=st)
    chk(cal_n >= cal_w, "a superset mask cannot add skip bars")

    # L8 the face gate (r2857): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [],
        "a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "a face without a pin map says NO_INPUT_FINGERPRINT")
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    chk(any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)),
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
