"""Can the rebal=10 lever carry money, or does the tape eat it?

`etf_book_lever_cost_truth` (r2726) closed the cost question: on the bond-free book the
rebal 20 -> 10 arm pays 5.29 bp/side on its own tape, its gate only flips at 16.33 bp,
and the frozen 20 bp stress was 3.78x the measured reading.  It then printed the one
question it could not answer:

    the arm trades turnover 91 -> 159 and names 124 -> 161.  At 20M CNY, what share of
    each name's daily turnover would a single order be?

That is a different axis from every capacity face on the shelf.  r1259 / r1291
(`etf_book_capacity`, `etf_book_capacity_rule`) move the *width* (n_hold) and the *cash
leg* (k) at a fixed 20-bar cadence; this face moves the *cadence* at a fixed width,
which is exactly what pushes turnover and name count.  Its bottleneck is not the same
name.

Design (frozen before the first run):

  * both arms are the same bond-free universe (equity + commodity + convertible),
    n_hold=5, vol_target=0.08, one engine: `etf_robust_pf.open_to_open_equity`;
  * control = rebal 20 at the flat measured 5.29 bp/side.  It must reproduce r2726's
    11.43% control to 0.05 pp, else no verdict is printed at all;
  * lever = rebal 10, priced per name through the engine's own `cost_fn` hook as
    `5.29 + 10 * sqrt(p / 1%)` bp, where `p = traded notional / ADV20` known one bar
    before the fill (`etf_book_capacity.adv_at(back=1)`);
  * the 5% / 3-day gate from the preregistration is answered two ways, both reported:
      - `fill_days = ceil(p / 5%)` per leg, and the NAV at which any leg would first
        need a fourth day (closed form: `nav_max = min(dw_share * 0.15 * adv)`);
      - a second curve where an order that cannot finish inside 3 days at 5% of ADV is
        clipped to `3 x 5% x ADV` and the unbuilt remainder simply never earns -- the
        realised weight path is what compounds, so the shortfall costs money.

Nothing is re-implemented.  The engine, the panel builder (`etf_composite_pf.build_panel`
/ `build_score`), the flip repair and class map (`etf_equity_alpha`), the ADV lookup and
the punitive 100 bp for a name with no ADV (`etf_book_capacity`) are all the published
ones; this script only supplies the cost hook and the report.

  python scripts/etf_book_rebal_capacity.py run [--capitals 20000000,50000000]
  python scripts/etf_book_rebal_capacity.py check
  python scripts/etf_book_rebal_capacity.py --selftest

Honest limits (printed in the face, not hidden):
  * K = 10 bp at 1% ADV is a *convention* borrowed from
    `etf_book_capacity.IMPACT_BP_PER_PCT`; it is NOT re-calibrated on this book, so the
    capacity tax is only as good as that convention;
  * ADV20 is the panel's own amount column, one bar behind the fill;
  * the clipped curve assumes the finished part fills at the 5% cap for exactly
    `max_days` days; the price drifting away while the order is worked is not modelled;
  * both arms share one engine, one window and one cost model; the only difference is
    the cadence;
  * exploratory: no preregistration row, no ledger booking.
"""
import argparse
import io
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as F
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_capacity as C

OUT_JSON = os.path.join(ROOT, "results", "etf_book_rebal_capacity.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_REBAL_CAPACITY.md")
SCHEMA = "etf_book_rebal_capacity/v1"

N_HOLD = 5
REBAL_CONTROL = 20
REBAL_LEVER = 10
# r2726 results/etf_book_lever_cost_truth.json -- all four readings, no retuning
VERIFY_COST_BP = 10.00          # the card's frozen 10 bp charge (COST_ASSUMED)
VERIFY_CAGR_PUBLISHED = 11.43   # control arm at 10 bp -- the reproduction gate
CONTROL_MEASURED_BP = 4.59      # tape_cost["20"].equivalent_cost_bp
LEVER_MEASURED_BP = 5.29        # tape_cost["10"].equivalent_cost_bp
LEVER_CAGR_PUBLISHED = 13.90    # at_measured_cost.cagr_pct (rebal=10 @ 5.29 bp)
CONTROL_CAGR_TOL_PP = 0.05
TARGET_VOL = 0.08
IMPACT_K_BP = C.IMPACT_BP_PER_PCT   # 10.0 bp at 1% ADV -- convention, not recalibrated
SHARE_CAP = 0.05
MAX_DAYS = 3
CAPITALS = (2.0e7, 5.0e7)
EPS = 1e-12
BARS_PER_YEAR = 250.0

CRITERIA = {
    "book": "bond-free (equity + commodity + convertible), n_hold=5, vol_target=0.08",
    "engine": "etf_robust_pf.open_to_open_equity (next-open fill, open-to-open return)",
    "control": "rebal=20 at flat %.2f bp/side, must reproduce r2726 to %.2f pp"
               % (CONTROL_MEASURED_BP, CONTROL_CAGR_TOL_PP),
    "lever": "rebal=10, per-name %.2f + %.1f*sqrt(p/1%%) bp" % (LEVER_MEASURED_BP, IMPACT_K_BP),
    "adv_convention": "20-day mean amount, one bar before the fill",
    "share_of_adv_max": SHARE_CAP,
    "fill_days_max": MAX_DAYS,
    "H1_cagr_vs_control_pp": 0.0,
    "H2_min_cagr_pct": 5.0,
    "H3_share_of_adv_max": SHARE_CAP,
    "H4_fill_days_max": MAX_DAYS,
    "H5_p": 0.05,
    "frozen": "written before the first run; the tape, the gate and the clip are not "
              "tuned here",
}


# --------------------------------------------------------------------------- panel
def load_book():
    """The same bond-free book `etf_book_lever_cost_truth.run` prices."""
    close, openp, amt, feats = F.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = F.build_score(close[cols], amt[cols], feats)
    return close[cols], openp[cols], amt[cols], sc, n_flip


# --------------------------------------------------------------------------- cost hook
class AdvCost(object):
    """Per-name participation charge, and the leg ledger the gate is read from.

    The engine charges `equity *= (1 - cost_fn(...))`, so returning
    `sum(dw * bp) / 1e4` is the same currency the scalar path uses (pinned by leg L5).
    """

    def __init__(self, amt, nav, k_bp, base_bp, share_cap=None, max_days=None):
        self.amt = amt
        self.nav = float(nav)
        self.k_bp = float(k_bp)
        self.base_bp = float(base_bp)
        self.share_cap = share_cap
        self.max_days = max_days
        self.legs = []
        self.clipped = 0
        self.clipped_cny = 0.0
        self.missing_adv = 0

    def __call__(self, prev, new, d):
        adv_row = C.adv_at(self.amt, d, back=1)
        tot = 0.0
        for s in sorted(set(prev) | set(new)):
            dw = abs(float(new.get(s, 0.0)) - float(prev.get(s, 0.0)))
            if dw <= EPS:
                continue
            adv = np.nan if adv_row is None else float(adv_row.get(s, np.nan))
            if not np.isfinite(adv) or adv <= 0:
                bp = float(C.PUNITIVE_BP)
                p = None
                days = 1
                self.missing_adv += 1
            else:
                notional = dw * self.nav
                p = notional / adv
                days = max(1, int(math.ceil(p / self.share_cap - 1e-12))) \
                    if self.share_cap else 1
                bp = self.base_bp + self.k_bp * math.sqrt(p / 0.01)
            tot += dw * bp / 1e4
            self.legs.append({"date": str(pd.Timestamp(d).date()), "sym": s, "dw": dw,
                              "adv": None if p is None else adv,
                              "participation": p, "bp": bp, "fill_days": days})
        return tot

    # ---- readings
    def summary(self):
        ps = [l["participation"] for l in self.legs if l["participation"] is not None]
        ds = [l["fill_days"] for l in self.legs]
        dws = [l["dw"] for l in self.legs]
        advs = [l["adv"] for l in self.legs if l["adv"]]
        out = {
            "legs": len(self.legs),
            "missing_adv_legs": self.missing_adv,
            "turnover_total": round(float(sum(dws)), 6),
            "equivalent_cost_bp": round(
                float(sum(l["dw"] * l["bp"] for l in self.legs) / max(sum(dws), EPS)), 4),
            "max_participation": None if not ps else round(float(max(ps)), 8),
            "participation_p50": None if not ps else round(float(np.percentile(ps, 50)), 8),
            "participation_p95": None if not ps else round(float(np.percentile(ps, 95)), 8),
            "participation_p99": None if not ps else round(float(np.percentile(ps, 99)), 8),
            "fill_days_max": None if not ds else int(max(ds)),
            "fill_days_p95": None if not ds else round(float(np.percentile(ds, 95)), 3),
            "legs_over_1_day": int(sum(1 for x in ds if x > 1)),
            "legs_over_cap": int(sum(1 for x in ds if x > (self.max_days or 1))),
        }
        # closed form: participation is linear in NAV, so the first leg to need a
        # fourth day pins the capacity ceiling without another engine run
        ceiling = None
        for l in self.legs:
            if l["adv"] is None or l["dw"] <= EPS:
                continue
            nav_at = (self.max_days or 1) * self.share_cap * l["adv"] / l["dw"]
            ceiling = nav_at if ceiling is None else min(ceiling, nav_at)
        out["capacity_ceiling_cny"] = None if ceiling is None else round(float(ceiling), 2)
        return out


def curve_clipped(diag, openp, amt, nav, k_bp=IMPACT_K_BP, base_bp=CONTROL_MEASURED_BP,
                  share_cap=SHARE_CAP, max_days=MAX_DAYS):
    """The lever with the 5% / 3-day gate enforced by clipping the traded weight.

    Returns (level series, stats).  The engine's own `diag` gives the picks and the
    sizing scale at every decision, so the realised weight path is replayed exactly;
    the unbuilt remainder never earns, which is the cost of the gate.
    """
    op = openp.ffill()
    dates = [pd.Timestamp(x["date"]) for x in diag]
    actual = {}
    equity = 1.0
    levels = [(dates[0], equity)] if dates else []
    st = {"legs": 0, "clipped_legs": 0, "clipped_cny": 0.0, "missing_adv_legs": 0}
    # map decision date -> engine bar index for the return leg
    pos_of = {d: i for i, d in enumerate(op.index)}
    for i, row in enumerate(diag):
        d = dates[i]
        picks = row["book"]
        scale = float(row["scale"])
        n = len(picks)
        want = {} if n == 0 else {p: scale / n for p in picks}
        adv_row = C.adv_at(amt, d, back=1)
        legs = []
        for s in sorted(set(actual) | set(want)):
            dw_want = float(want.get(s, 0.0)) - float(actual.get(s, 0.0))
            if abs(dw_want) <= EPS:
                continue
            sign = 1.0 if dw_want > 0 else -1.0
            adv = np.nan if adv_row is None else float(adv_row.get(s, np.nan))
            if not np.isfinite(adv) or adv <= 0:
                notional = abs(dw_want) * nav
                bp = float(C.PUNITIVE_BP)
                st["missing_adv_legs"] += 1
            else:
                want_notional = abs(dw_want) * nav
                cap_notional = max_days * share_cap * adv
                if want_notional <= cap_notional:
                    notional = want_notional
                else:
                    notional = cap_notional
                    st["clipped_legs"] += 1
                    st["clipped_cny"] += (want_notional - cap_notional)
                p = notional / adv
                bp = base_bp + k_bp * math.sqrt(p / 0.01)
            st["legs"] += 1
            legs.append((s, sign * notional / nav, bp))
        cost = sum(abs(dw) * bp for _s, dw, bp in legs) / 1e4
        for s, dw, _bp in legs:
            actual[s] = float(actual.get(s, 0.0)) + dw
        # open-to-open return of the realised book, next decision bar
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        r = 0.0
        if nxt is not None and d in pos_of and nxt in pos_of:
            a_row, b_row = op.loc[d], op.loc[nxt]
            for s, w in actual.items():
                if abs(w) <= EPS:
                    continue
                a, b = a_row.get(s, np.nan), b_row.get(s, np.nan)
                if np.isfinite(a) and np.isfinite(b) and a > 0:
                    r += w * (b / a - 1.0)
        equity *= (1.0 + r) * (1.0 - cost)
        if nxt is not None:
            levels.append((nxt, equity))
    ser = pd.Series(dict(levels))
    ps = []
    for row in diag:
        pass
    return ser, st


# --------------------------------------------------------------------------- metrics
def _cagr(ser):
    s = pd.Series(ser).dropna()
    if len(s) < 2 or s.iloc[0] <= 0:
        return float("nan")
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    if yrs <= 0:
        return float("nan")
    return (float(s.iloc[-1]) / float(s.iloc[0])) ** (1.0 / yrs) - 1.0


def _sharpe(ser):
    s = pd.Series(ser).dropna().pct_change().dropna()
    if len(s) < 2:
        return float("nan")
    sd = float(s.std(ddof=1))
    if sd <= 0:
        return float("nan")
    return float(s.mean()) / sd * math.sqrt(BARS_PER_YEAR)


def _mdd_pct(ser):
    s = pd.Series(ser).dropna()
    if len(s) < 3:
        return float("nan")
    return float((s / s.cummax() - 1.0).min() * 100.0)


def _yearly(ser):
    s = pd.Series(ser).dropna()
    out = {}
    for y, chunk in s.groupby(s.index.year):
        if len(chunk) < 2:
            continue
        out[int(y)] = round((float(chunk.iloc[-1]) / float(chunk.iloc[0]) - 1.0) * 100.0, 4)
    return out


def paired_t(a, b):
    ra = pd.Series(a).pct_change().dropna()
    rb = pd.Series(b).pct_change().dropna()
    idx = ra.index.intersection(rb.index)
    if len(idx) < 10:
        return float("nan")
    d = (ra.reindex(idx) - rb.reindex(idx)).values
    sd = float(np.std(d, ddof=1))
    if sd <= 0:
        return float("nan")
    return float(np.mean(d) / sd * math.sqrt(len(d)))


def _block(ser, summ=None):
    out = {
        "cagr_pct": round(_cagr(ser) * 100.0, 4),
        "sharpe": round(_sharpe(ser), 4),
        "mdd_pct": round(_mdd_pct(ser), 4),
        "years": _yearly(ser),
        "final_nav": round(float(pd.Series(ser).dropna().iloc[-1]), 6),
        "bars": int(len(pd.Series(ser).dropna())),
    }
    if summ:
        out["execution"] = summ
    return out


def judge(arm, control_cagr, tstat):
    h1 = float(arm["cagr_pct"]) - float(control_cagr)
    e = arm.get("execution", {})
    h3 = e.get("max_participation")
    h4 = e.get("fill_days_max")
    h5 = tstat
    return {
        "H1_cagr_vs_control_pp": round(h1, 4),
        "H1_pass": bool(h1 >= 0.0),
        "H2_cagr_pct": round(float(arm["cagr_pct"]), 4),
        "H2_pass": bool(float(arm["cagr_pct"]) >= 5.0),
        "H3_max_participation": h3,
        "H3_pass": bool(h3 is not None and float(h3) <= SHARE_CAP + 1e-9),
        "H4_fill_days_max": h4,
        "H4_pass": bool(h4 is None or int(h4) <= MAX_DAYS),
        "H5_t": None if (h5 is None or h5 != h5) else round(float(h5), 4),
        "H5_pass": bool(h5 is not None and h5 == h5 and abs(h5) >= 1.96),
    }


# --------------------------------------------------------------------------- run
def run(capitals=CAPITALS, k_bp=IMPACT_K_BP):
    t0 = time.time()
    cl, op, am, sc, n_flip = load_book()
    print("bond-free universe %d (flips repaired %d, bars %d)"
          % (cl.shape[1], n_flip, cl.shape[0]), flush=True)

    # ---- reproduction gate: r2726's control arm is the 10 bp card, not the tape
    ser_v, _tv = R.open_to_open_equity(cl, op, am, sc, REBAL_CONTROL, N_HOLD,
                                       VERIFY_COST_BP / 1e4, vol_target=TARGET_VOL)
    cagr_v = round(_cagr(ser_v) * 100.0, 4)
    print("verify rebal=%d @ %.2fbp cagr %.4f (published %.2f, tol %.2f)"
          % (REBAL_CONTROL, VERIFY_COST_BP, cagr_v, VERIFY_CAGR_PUBLISHED,
             CONTROL_CAGR_TOL_PP), flush=True)
    if abs(cagr_v - VERIFY_CAGR_PUBLISHED) > CONTROL_CAGR_TOL_PP:
        print("[ABORT] the engine does not reproduce r2726 at 10 bp (%.4f vs %.2f) -- "
              "no verdict printed" % (cagr_v, VERIFY_CAGR_PUBLISHED), flush=True)
        return 2

    # ---- control at its OWN measured tape cost: the fair comparison baseline
    ser_c, turn_c = R.open_to_open_equity(cl, op, am, sc, REBAL_CONTROL, N_HOLD,
                                          CONTROL_MEASURED_BP / 1e4,
                                          vol_target=TARGET_VOL)
    cagr_c = round(_cagr(ser_c) * 100.0, 4)
    print("control rebal=%d @ %.2fbp cagr %.4f sharpe %.3f mdd %.2f%%"
          % (REBAL_CONTROL, CONTROL_MEASURED_BP, cagr_c, _sharpe(ser_c),
             _mdd_pct(ser_c)), flush=True)

    # ---- lever at flat measured cost (no participation): r2726's 13.90% check
    ser_lf, _t = R.open_to_open_equity(cl, op, am, sc, REBAL_LEVER, N_HOLD,
                                       LEVER_MEASURED_BP / 1e4, vol_target=TARGET_VOL)
    cagr_lf = round(_cagr(ser_lf) * 100.0, 4)
    print("lever flat %.2fbp cagr %.4f (published %.2f, tol %.2f) sharpe %.3f mdd %.2f%%"
          % (LEVER_MEASURED_BP, cagr_lf, LEVER_CAGR_PUBLISHED, CONTROL_CAGR_TOL_PP,
             _sharpe(ser_lf), _mdd_pct(ser_lf)), flush=True)
    if abs(cagr_lf - LEVER_CAGR_PUBLISHED) > CONTROL_CAGR_TOL_PP:
        print("[ABORT] the lever at 5.29 bp does not reproduce r2726 (%.4f vs %.2f) -- "
              "no verdict printed" % (cagr_lf, LEVER_CAGR_PUBLISHED), flush=True)
        return 2

    # ---- lever with per-name participation, one pass per capital
    rungs = []
    for cap in capitals:
        cap = float(cap)
        hook = AdvCost(am, nav=cap, k_bp=k_bp, base_bp=LEVER_MEASURED_BP,
                       share_cap=SHARE_CAP, max_days=MAX_DAYS)
        diag = []
        ser_g, _t = R.open_to_open_equity(cl, op, am, sc, REBAL_LEVER, N_HOLD, 0.0,
                                          vol_target=TARGET_VOL, cost_fn=hook, diag=diag)
        summ = hook.summary()
        arm = _block(ser_g, summ)
        # the same gate, enforced by clipping
        ser_k, st_k = curve_clipped(diag, op, am, nav=cap, k_bp=k_bp,
                                    base_bp=LEVER_MEASURED_BP)
        t = paired_t(ser_g, ser_c)
        j = judge(arm, cagr_c, t)
        rung = {
            "capital_cny": cap,
            "lever_per_name": arm,
            "lever_clipped": {"cagr_pct": round(_cagr(ser_k) * 100.0, 4),
                              "sharpe": round(_sharpe(ser_k), 4),
                              "mdd_pct": round(_mdd_pct(ser_k), 4),
                              "clipped_legs": st_k["clipped_legs"],
                              "clipped_cny": round(st_k["clipped_cny"], 2),
                              "missing_adv_legs": st_k["missing_adv_legs"]},
            "control_cagr_pct": cagr_c,
            "judge": j,
            "passes": bool(j["H1_pass"] and j["H2_pass"] and j["H3_pass"] and j["H4_pass"]),
        }
        rungs.append(rung)
        print("  capital %5.0fM: per-name cagr %6.4f (clipped %6.4f) vs control %6.4f | "
              "eq cost %5.2fbp | p50 %6.4f%% p95 %6.4f%% max %6.4f%% | "
              "days p95 %s max %s | ceiling %s | H1 %s H2 %s H3 %s H4 %s"
              % (cap / 1e6, arm["cagr_pct"], rung["lever_clipped"]["cagr_pct"], cagr_c,
                 summ["equivalent_cost_bp"],
                 100.0 * (summ["participation_p50"] or 0.0),
                 100.0 * (summ["participation_p95"] or 0.0),
                 100.0 * (summ["max_participation"] or 0.0),
                 summ["fill_days_p95"], summ["fill_days_max"],
                 (None if summ["capacity_ceiling_cny"] is None
                  else "%.1fM" % (summ["capacity_ceiling_cny"] / 1e6)),
                 j["H1_pass"], j["H2_pass"], j["H3_pass"], j["H4_pass"]), flush=True)

    n_pass = sum(1 for r in rungs if r["passes"])
    if n_pass == len(rungs):
        verdict = "LEVER_HOLDS_AT_BOTH_CAPITALS"
    elif n_pass == 0:
        verdict = "CAPACITY_KILLS_THE_LEVER"
    else:
        lo = min(r["capital_cny"] for r in rungs if r["passes"])
        verdict = "LEVER_HOLDS_ONLY_AT_%dM" % int(round(lo / 1e6))

    out = {
        "schema": SCHEMA,
        "script": "scripts/etf_book_rebal_capacity.py",
        "face": "rebal10_capacity_at_capital",
        "evidence_cutoff": str(pd.Timestamp(ser_c.index[-1]).date()),
        "question": ("rebal=10 (bond-free, n_hold=5, vol_target=0.08, %.2f bp/side) "
                     "at 20M / 50M CNY under a 5%% of ADV20 single-order share and a "
                     "3-day fill, does it still beat rebal=20 and clear 5%%?"
                     % LEVER_MEASURED_BP),
        "criteria": CRITERIA,
        "panel": {
            "bars": int(len(ser_c)),
            "first": str(pd.Timestamp(ser_c.index[0]).date()),
            "last": str(pd.Timestamp(ser_c.index[-1]).date()),
            "names": int(cl.shape[1]),
            "n_hold": N_HOLD,
            "target_vol": TARGET_VOL,
            "flips_repaired": int(n_flip),
        },
        "verify": {"rebal": REBAL_CONTROL, "cost_bp": VERIFY_COST_BP,
                   "cagr_pct": cagr_v,
                   "published_cagr_pct": VERIFY_CAGR_PUBLISHED,
                   "reproduces_published": True},
        "control": {"rebal": REBAL_CONTROL, "cagr_pct": cagr_c,
                    "cost_bp": CONTROL_MEASURED_BP,
                    "sharpe": round(_sharpe(ser_c), 4),
                    "mdd_pct": round(_mdd_pct(ser_c), 4),
                    "turnover_total": round(float(turn_c), 4),
                    "years": _yearly(ser_c)},
        "lever_flat": {"rebal": REBAL_LEVER, "cost_bp": LEVER_MEASURED_BP,
                       "cagr_pct": cagr_lf,
                       "published_cagr_pct": LEVER_CAGR_PUBLISHED,
                       "reproduces_published": True,
                       "sharpe": round(_sharpe(ser_lf), 4),
                       "mdd_pct": round(_mdd_pct(ser_lf), 4),
                       "years": _yearly(ser_lf)},
        "rungs": rungs,
        "verdict": verdict,
        "honest": [
            "K=%.1f bp at 1%% ADV is a convention from etf_book_capacity, not "
            "recalibrated on this book" % IMPACT_K_BP,
            "ADV20 is the panel's own amount column, one bar behind the fill",
            "the clipped curve assumes the finished part fills at the 5%% cap for "
            "exactly max_days days; the price drifting away while the order is worked "
            "is not modelled",
            "both arms share one engine, one window and one cost model; the only "
            "difference is the cadence",
            "exploratory: no preregistration row, no ledger booking",
        ],
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    out["sentence"] = _sentence(out)
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    _write_md(out)
    print("\nverdict: %s" % verdict, flush=True)
    print(out["sentence"], flush=True)
    print("wrote %s (%.1fs)" % (OUT_JSON, out["elapsed_sec"]), flush=True)
    return 0


def _sentence(out):
    parts = []
    for r in out["rungs"]:
        e = r["lever_per_name"]["execution"]
        parts.append("%.0fM: %.2f%% vs control %.2f%% (eq cost %.2fbp, p95 %.3f%%, "
                     "%s days)"
                     % (r["capital_cny"] / 1e6, r["lever_per_name"]["cagr_pct"],
                        r["control_cagr_pct"], e["equivalent_cost_bp"],
                        100.0 * (e["participation_p95"] or 0.0), e["fill_days_max"]))
    tail = {
        "LEVER_HOLDS_AT_BOTH_CAPITALS": "the cadence still earns its keep at every rung",
        "CAPACITY_KILLS_THE_LEVER": "the cadence does not survive the tape at any rung",
    }.get(out["verdict"], "the cadence only survives at the smaller capital")
    return ("%s -- %s. The lever's cost is settled (r2726); what this face adds is that "
            "at %d%% of ADV and %d fill days, %s"
            % (out["verdict"], "; ".join(parts), int(SHARE_CAP * 100), MAX_DAYS, tail))


def _write_md(out):
    L = []
    L.append("# ETF book — rebal=10 capacity at capital (r2727)")
    L.append("")
    L.append("`%s` · cutoff **%s** · %d bars · %d names · n_hold=%d · vol_target=%.2f"
             % (out["schema"], out["evidence_cutoff"], out["panel"]["bars"],
                out["panel"]["names"], out["panel"]["n_hold"], out["panel"]["target_vol"]))
    L.append("")
    L.append("## Question")
    L.append("")
    L.append(out["question"])
    L.append("")
    L.append("## Verdict")
    L.append("")
    L.append("**%s**" % out["verdict"])
    L.append("")
    L.append(out["sentence"])
    L.append("")
    L.append("## Control & lever (flat cost, no participation)")
    L.append("")
    L.append("| arm | rebal | cost bp/side | CAGR | Sharpe | MaxDD |")
    L.append("|---|---|---|---|---|---|")
    L.append("| control | %d | %.2f | %.2f%% | %.3f | %.2f%% |"
             % (out["control"]["rebal"], out["control"]["cost_bp"],
                out["control"]["cagr_pct"],
                out["control"]["sharpe"], out["control"]["mdd_pct"]))
    L.append("| lever | %d | %.2f | %.2f%% | %.3f | %.2f%% |"
             % (out["lever_flat"]["rebal"], out["lever_flat"]["cost_bp"],
                out["lever_flat"]["cagr_pct"], out["lever_flat"]["sharpe"],
                out["lever_flat"]["mdd_pct"]))
    L.append("")
    L.append("## Capacity rungs (per-name impact, 5% of ADV20, 3-day fill)")
    L.append("")
    L.append("| capital | CAGR | clipped CAGR | eq cost bp | p50 %ADV | p95 %ADV | "
             "max %ADV | days p95 | days max | ceiling | H1 H2 H3 H4 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in out["rungs"]:
        e = r["lever_per_name"]["execution"]
        j = r["judge"]
        L.append("| %.0fM | %.2f%% | %.2f%% | %.2f | %.3f%% | %.3f%% | %.3f%% | %s | %s | "
                 "%s | %s %s %s %s |"
                 % (r["capital_cny"] / 1e6, r["lever_per_name"]["cagr_pct"],
                    r["lever_clipped"]["cagr_pct"], e["equivalent_cost_bp"],
                    100.0 * (e["participation_p50"] or 0.0),
                    100.0 * (e["participation_p95"] or 0.0),
                    100.0 * (e["max_participation"] or 0.0),
                    e["fill_days_p95"], e["fill_days_max"],
                    (None if e["capacity_ceiling_cny"] is None
                     else "%.1fM" % (e["capacity_ceiling_cny"] / 1e6)),
                    "Y" if j["H1_pass"] else "N",
                    "Y" if j["H2_pass"] else "N",
                    "Y" if j["H3_pass"] else "N",
                    "Y" if j["H4_pass"] else "N"))
    L.append("")
    L.append("## Yearly (flat cost)")
    L.append("")
    L.append("| year | control % | lever % |")
    L.append("|---|---|---|")
    cy = out["control"]["years"]
    ly = out["lever_flat"]["years"]
    for y in sorted(set(cy) | set(ly)):
        L.append("| %d | %s | %s |"
                 % (y, ("%.2f" % cy[y]) if y in cy else "—",
                    ("%.2f" % ly[y]) if y in ly else "—"))
    L.append("")
    L.append("## Honest limits")
    L.append("")
    for h in out["honest"]:
        L.append("- %s" % h)
    L.append("")
    L.append("_generated %s · %.1fs_" % (out["generated"], out["elapsed_sec"]))
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


# --------------------------------------------------------------------------- check
def check():
    if not os.path.exists(OUT_JSON):
        print("CHECK FAILED: %s missing" % OUT_JSON)
        return 1
    with io.open(OUT_JSON, encoding="utf-8") as f:
        d = json.load(f)
    probs = []
    last_panel = None
    try:
        close, _op, _amt, _f = F.build_panel()
        close, _op2, _n = A.repair_flips(close, _op)
        last_panel = str(pd.Timestamp(close.index[-1]).date())
    except Exception as exc:                      # noqa: BLE001
        probs.append("panel unreadable: %s" % exc)
    if last_panel and d.get("evidence_cutoff") != last_panel:
        probs.append("STALE: face priced %s, panel ends %s"
                     % (d.get("evidence_cutoff"), last_panel))
    if not d.get("verify", {}).get("reproduces_published"):
        probs.append("control does not reproduce r2726 at 10 bp")
    if not d.get("lever_flat", {}).get("reproduces_published"):
        probs.append("the lever at 5.29 bp does not reproduce r2726 (13.90%)")
    for r in d.get("rungs", []):
        e = r["lever_per_name"]["execution"]
        if e["max_participation"] is not None and e["max_participation"] > 1.0 + 1e-9:
            probs.append("capital %.0fM: participation %.6f above 1.0 -- a share of ADV "
                         "cannot exceed 100%%" % (r["capital_cny"] / 1e6,
                                                 e["max_participation"]))
        if r["lever_clipped"]["clipped_cny"] < -1e-9:
            probs.append("capital %.0fM: negative clipped notional %r -- a clipped "
                         "order cannot be paid to trade more"
                         % (r["capital_cny"] / 1e6, r["lever_clipped"]["clipped_cny"]))
    if probs:
        print("CHECK FAILED (%d)" % len(probs))
        for p in probs:
            print("  - %s" % p)
        return 1
    print("CHECK OK (cutoff %s, %d rungs, %s)"
          % (d["evidence_cutoff"], len(d["rungs"]), d["verdict"]))
    return 0


# --------------------------------------------------------------------------- selftest
def selftest():
    ok = [0]
    bad = []

    def ck(name, cond, detail=""):
        if cond:
            ok[0] += 1
            print("[PASS] %s%s" % (name, (" | " + detail) if detail else ""))
        else:
            bad.append(name)
            print("[FAIL] %s%s" % (name, (" | " + detail) if detail else ""))

    # ---- L1-L4: the gate arithmetic
    nav, adv = 2.0e7, 1.0e8
    want_notional = 0.10 * nav
    cap_notional = MAX_DAYS * SHARE_CAP * adv
    ck("L1 2M of a 100M-ADV name fits inside 3x5%",
       want_notional <= cap_notional,
       "want %.0f cap %.0f" % (want_notional, cap_notional))
    p = want_notional / adv
    ck("L2 participation is notional/ADV", abs(p - 0.02) < 1e-12, "p=%.4f" % p)
    ck("L3 fill days = ceil(p/5%)",
       max(1, int(math.ceil(p / SHARE_CAP - 1e-12))) == 1,
       "days=%d" % max(1, int(math.ceil(p / SHARE_CAP - 1e-12))))
    ck("L4 20% participation needs 4 days at 5%",
       max(1, int(math.ceil(0.20 / SHARE_CAP - 1e-12))) == 4,
       "days=%d" % max(1, int(math.ceil(0.20 / SHARE_CAP - 1e-12))))

    # ---- L5: the cost hook is the same currency as the scalar path
    #      adv_at reads the bar BEFORE the fill, so the synthetic panel needs two bars
    idx2 = pd.DatetimeIndex(["2021-01-04", "2021-01-05"])
    fill_d = pd.Timestamp("2021-01-05")
    amt_syn = pd.DataFrame(1.0e8, index=idx2, columns=["AAA", "BBB"])
    hook = AdvCost(amt_syn, nav=1e6, k_bp=0.0, base_bp=CONTROL_MEASURED_BP,
                   share_cap=SHARE_CAP, max_days=MAX_DAYS)
    prev, new = {}, {"AAA": 0.5, "BBB": 0.5}
    got = hook(prev, new, fill_d)
    turn = sum(abs(new.get(k, 0.0) - prev.get(k, 0.0)) for k in set(new) | set(prev))
    ck("L5 cost hook equals flat rate x turnover",
       abs(got - CONTROL_MEASURED_BP * turn / 1e4) < 1e-15,
       "hook=%.12f scalar=%.12f" % (got, CONTROL_MEASURED_BP * turn / 1e4))
    ck("L6 the hook records one leg per traded name", len(hook.legs) == 2,
       "legs=%d" % len(hook.legs))

    # ---- L7: impact is monotone and matches the closed form
    hook2 = AdvCost(amt_syn, nav=1e6, k_bp=IMPACT_K_BP, base_bp=CONTROL_MEASURED_BP,
                    share_cap=SHARE_CAP, max_days=MAX_DAYS)
    hook2({"AAA": 0.0}, {"AAA": 0.01}, fill_d)
    p1 = hook2.legs[-1]["participation"]
    bp1 = hook2.legs[-1]["bp"]
    hook2({"AAA": 0.0}, {"AAA": 0.05}, fill_d)
    p5 = hook2.legs[-1]["participation"]
    bp5 = hook2.legs[-1]["bp"]
    ck("L7 impact is base + K*sqrt(p/1%)",
       abs(bp1 - (CONTROL_MEASURED_BP + IMPACT_K_BP * math.sqrt(p1 / 0.01))) < 1e-12,
       "%.6f bp at p=%.6f" % (bp1, p1))
    ck("L8 impact is monotone in participation", bp1 < bp5 < bp1 * 10,
       "%.4f < %.4f" % (bp1, bp5))

    # ---- L9: capacity ceiling is the NAV where the first leg would need a 4th day
    hook3 = AdvCost(amt_syn, nav=2.0e7, k_bp=0.0, base_bp=CONTROL_MEASURED_BP,
                    share_cap=SHARE_CAP, max_days=MAX_DAYS)
    hook3({}, {"AAA": 0.10}, fill_d)
    s3 = hook3.summary()
    ck("L9 ceiling = 3*5%*ADV/dw_share",
       abs(s3["capacity_ceiling_cny"] - (MAX_DAYS * SHARE_CAP * 1e8 / 0.10)) < 1.0,
       "ceiling=%.0f" % s3["capacity_ceiling_cny"])
    ck("L10 at 20M the 10% leg is 2% of ADV (fits)", s3["fill_days_max"] == 1,
       "days=%s" % s3["fill_days_max"])

    # ---- L11: a name with no ADV is charged punitively, never the base rate
    amt_gap = pd.DataFrame(np.nan, index=idx2, columns=["AAA"])
    hook4 = AdvCost(amt_gap, nav=1e6, k_bp=0.0, base_bp=CONTROL_MEASURED_BP,
                    share_cap=SHARE_CAP, max_days=MAX_DAYS)
    hook4({}, {"AAA": 0.5}, fill_d)
    ck("L11 a name with no ADV is charged 100bp and counted",
       abs(hook4.legs[-1]["bp"] - C.PUNITIVE_BP) < 1e-12 and hook4.missing_adv == 1,
       "bp=%.1f missing=%d" % (hook4.legs[-1]["bp"], hook4.missing_adv))

    # ---- L12-L15: metrics
    idx = pd.date_range("2020-01-01", periods=500, freq="B")
    flat = pd.Series(1.0, index=idx)
    ck("L12 a flat curve has zero CAGR", abs(_cagr(flat)) < 1e-12, "%.6f" % _cagr(flat))
    doub = pd.Series(np.linspace(1.0, 2.0, 500), index=idx)
    yrs = (idx[-1] - idx[0]).days / 365.25
    ck("L13 a 2x curve matches the closed form",
       abs(_cagr(doub) - (2.0 ** (1.0 / yrs) - 1.0)) < 1e-12,
       "%.6f%%" % (_cagr(doub) * 100.0))
    ck("L14 max drawdown of a monotone curve is 0", abs(_mdd_pct(doub)) < 1e-12,
       "%.6f" % _mdd_pct(doub))
    dd = pd.Series([1.0, 1.2, 0.6, 0.9], index=idx[:4])
    ck("L15 a 50% drawdown reads -50", abs(_mdd_pct(dd) + 50.0) < 1e-9,
       "%.4f" % _mdd_pct(dd))

    # ---- L16-L17: paired t
    a = pd.Series(np.linspace(1.0, 1.5, 300), index=pd.date_range("2020-01-01", periods=300))
    b = pd.Series(np.linspace(1.0, 1.4, 300), index=a.index)
    ck("L16 a strictly better arm has a large positive t", paired_t(a, b) > 5.0,
       "t=%.3f" % paired_t(a, b))
    ck("L17 an arm against itself has no t", paired_t(a, a) != paired_t(a, a),
       "nan expected")

    # ---- L18-L21: the judge cannot be passed by a losing or over-cap arm
    j = judge({"cagr_pct": 4.0, "execution": {"max_participation": 0.05,
                                             "fill_days_max": 3}}, 11.43, 3.0)
    ck("L18 a 4% arm fails H1 (below control)", not j["H1_pass"],
       "H1=%.2f" % j["H1_cagr_vs_control_pp"])
    ck("L19 a 4% arm fails H2 (below 5%)", not j["H2_pass"], "H2=%.2f" % j["H2_cagr_pct"])
    ck("L20 participation one tick over the cap fails H3",
       not judge({"cagr_pct": 12.0, "execution": {"max_participation": 0.0500001,
                                                 "fill_days_max": 3}}, 11.43, 3.0)["H3_pass"])
    ck("L21 4 fill days fails H4",
       not judge({"cagr_pct": 12.0, "execution": {"max_participation": 0.05,
                                                 "fill_days_max": 4}}, 11.43, 3.0)["H4_pass"])

    # ---- L22-L23: clipping removes notional and never invents any
    face = _synthetic_diag()
    ser_k, st_k = curve_clipped(face["diag"], face["openp"], face["amt"], nav=1e9,
                                k_bp=0.0, share_cap=1e-6, max_days=1)
    ck("L22 a binding gate clips legs and the clipped notional is positive",
       st_k["clipped_legs"] > 0 and st_k["clipped_cny"] > 0.0,
       "clipped=%d cny=%.0f" % (st_k["clipped_legs"], st_k["clipped_cny"]))
    ser_n, st_n = curve_clipped(face["diag"], face["openp"], face["amt"], nav=1e9,
                                k_bp=0.0, share_cap=1e9, max_days=10 ** 6)
    # A clipped book holds less than the unclipped one at every bar.  Its RETURN can
    # still be higher in a falling market (less exposure to a loss), which is why the
    # assertion is on the traded notional, never on the compounded level (self-caught
    # r2727: the first version asserted `clipped <= unclipped` and went red on a
    # perfectly correct run).
    ck("L23 an unbinding gate clips nothing",
       st_n["clipped_legs"] == 0 and abs(st_n["clipped_cny"]) < 1e-9,
       "clipped=%d cny=%.2f" % (st_n["clipped_legs"], st_n["clipped_cny"]))

    print("\nselftest %d/%d" % (ok[0], ok[0] + len(bad)))
    if bad:
        for b in bad:
            print("  FAILED: %s" % b)
        return 1
    return 0


def _synthetic_diag(n_bars=60, n_names=3, step=10, seed=7):
    """A tiny deterministic book in the engine's own `diag` shape."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-01-04", periods=n_bars, freq="B")
    names = ["AAA", "BBB", "CCC"]
    steps = rng.normal(0.0005, 0.01, size=(n_bars, n_names))
    openp = pd.DataFrame(10.0 * np.exp(np.cumsum(steps, axis=0)), index=idx, columns=names)
    amt = pd.DataFrame(1.0e8, index=idx, columns=names)
    diag = []
    for i in range(0, n_bars - 1, step):
        picks = list(names[(i // step) % n_names:] + names[:(i // step) % n_names])[:2]
        diag.append({"date": str(idx[i].date()), "est_vol": 0.1, "scale": 1.0,
                     "ratio": 1.0, "book": picks, "rule": "none"})
    return {"openp": openp, "amt": amt, "diag": diag}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    ap.add_argument("--capitals", default=None,
                    help="comma-separated CNY capitals (default 20000000,50000000)")
    ap.add_argument("--k-bp", type=float, default=IMPACT_K_BP)
    ap.add_argument("--selftest", action="store_true", help="run the offline selftest")
    a = ap.parse_args(argv)
    if a.selftest or a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    caps = CAPITALS
    if a.capitals:
        caps = tuple(float(x) for x in str(a.capitals).split(",") if x.strip())
    return run(capitals=caps, k_bp=a.k_bp)


if __name__ == "__main__":
    sys.exit(main())
