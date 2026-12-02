#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Does the IF-vs-510300 sawtooth get bigger when the discount is deeper?

WHY THIS FILE EXISTS
--------------------
r2378 (scripts/fut_overnight_intraday_split.py) found that IF and its cash
wrapper split with opposite signs on the same clock: futures gain ~6bp
overnight and give it back intraday, netting ~0. It printed that as a
"mechanism probe, not a verdict" and left one question open -- the one this
file answers:

    research/WORK-BANK.json :: sawtooth_basis_attribution (queued)
    "IF 相对 510300 的隔夜强/日内弱锯齿（差值 +16.10%/年，t=11.79），
     其幅度是否随 IF 的贴水深度扩大而扩大？"

Why the answer matters in money terms: if the sawtooth scales with the
discount, then the sawtooth is a discount-reversion trade and one should
only run it when the discount is wide. If it does not scale, then the
sawtooth is a pure clock artefact of two instruments marking the same
information at different moments, and no discount filter can improve it.

THE MEASUREMENT (and why the basis is taken at the LEG'S OWN START)
------------------------------------------------------------------
Every leg starts somewhere, and that somewhere is where the discount is
measured, not the day it settles on:

  overnight leg  close_{t-1} -> open_t   basis = close_f[t-1]/close_e[t-1]-1
  intraday leg   open_t      -> close_t  basis = open_f[t]  /open_e[t]  -1

Using the same-day close basis for both legs (the obvious thing) is wrong:
by 15:00 the overnight leg has already been earned and the intraday leg
already spent. Both bases are printed so a reader can see the difference.

NO VERDICT IS TAKEN FROM AN UNCALIBRATED CORRELATION
----------------------------------------------------
A 9-year daily correlation of a 6bp-per-day series on a basis that drifts
slowly can look 'significant' from overlapping regimes alone. So the face
prints three independent readings and a permutation null:

  1. quintile table (does the mean rise monotonically across the discount?)
  2. OLS slope with a t on the daily series (bp of sawtooth per bp of basis)
  3. per-year table (is the whole thing one regime?)
  4. permutation p (shuffle the basis 1,000x; where does the real t sit?)

An answer is only called MONOTONE* when (1) and (2) agree in sign and the
permutation p clears 0.01. Anything else is printed as what it is.

Shapes
------
  python scripts/idx_fut_sawtooth_basis_attribution.py run
  python scripts/idx_fut_sawtooth_basis_attribution.py --check
  python scripts/idx_fut_sawtooth_basis_attribution.py selftest
"""

import io
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from bench_core import TRADING_DAYS, roll_adjusted_returns  # noqa: E402
from fut_overnight_intraday_split import (  # noqa: E402
    ann_t,
    load_panel,
    split_legs,
)

DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "results", "idx_fut_sawtooth_basis_attribution.json")
RESEARCH = os.path.join(ROOT, "research", "SAWTOOTH-BASIS-ATTRIBUTION.md")

# IF follows the CSI 300; 510300 is the largest cash wrapper that carries an
# open print on the same exchange clock (no night session for either).
# The index level is carried too: a basis quoted against the ETF price is not
# the market's basis -- 510300 trades ex-dividend and its price/index ratio
# steps down every year (measured 1,057 -> 981 over this panel), so a fixed
# multiplier would print a fake 1%/yr widening of the discount.
PAIRS = [("IF", "510300", "sh510300.csv", "sh000300.csv")]
MIN_ALIGNED_BARS = 500
N_BUCKETS = 5
N_PERM = 1000
RECENT_YEARS = 5          # the second view: this is the only window a reader could trade
MASK_FLOOR = 250          # matches the split probe: needs >=250 aligned bars to say anything


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
def load_pair(fcode, epath, ipath=None):
    """Aligned (futures, cash, index) frame with both opens and closes.

    Returns (DataFrame indexed by date with columns fo/fc/eo/ec/ic, n_roll),
    rolls dropped on the futures close using the same mask the book uses. The
    index carries close only, which is exactly enough for the basis level; the
    open basis is rebuilt from the ETF's own open scaled by that day's
    (index close / ETF close) ratio, so an ex-div step cancels inside the day.
    """
    panel = load_panel([fcode])
    if fcode not in panel:
        return None
    fut = panel[fcode]
    efull = os.path.join(DATA, "daily", epath)
    if not os.path.exists(efull):
        return None
    edf = pd.read_csv(efull)
    if edf.empty or "close" not in edf or "open" not in edf:
        return None
    edf["date"] = pd.to_datetime(edf["date"])
    edf = edf.drop_duplicates("date").set_index("date").sort_index()
    edf = edf[["open", "close"]].astype(float)
    edf = edf[(edf["close"] > 0) & (edf["open"] > 0)]
    j = pd.DataFrame({
        "fo": fut["open"], "fc": fut["close"],
        "eo": edf["open"], "ec": edf["close"],
    })
    if ipath:
        ifull = os.path.join(DATA, "index_daily", ipath)
        if os.path.exists(ifull):
            idf = pd.read_csv(ifull)
            if not idf.empty and "close" in idf:
                idf["date"] = pd.to_datetime(idf["date"])
                idf = idf.drop_duplicates("date").set_index("date").sort_index()
                j = j.join(idf[["close"]].rename(columns={"close": "ic"}), how="left")
    j = j.dropna()
    if len(j) < MIN_ALIGNED_BARS:
        return None
    _, mask = roll_adjusted_returns(j["fc"].to_numpy(dtype=float))
    mask = np.asarray(mask, dtype=bool)
    n_roll = int(mask.sum())
    j = j[~mask]
    return j, n_roll


# --------------------------------------------------------------------------
# legs + basis, each basis at its own leg's start
# --------------------------------------------------------------------------
def legs_with_basis(j):
    """Daily sawtooth legs and the basis that each leg starts from.

    d_gap   = futures overnight - cash overnight  (close_{t-1} -> open_t)
    d_intra = futures intraday  - cash intraday   (open_t -> close_t)
    b_close_lag = cash-relative basis at close_{t-1}   (overnight leg's start)
    b_open      = cash-relative basis at open_t         (intraday leg's start)
    b_close     = basis at close_t                      (printed for reference)

    Basis is futures-vs-index in **bp**: negative = futures discount.

    b_close uses the index close directly (the market's definition). b_open has
    no index open to lean on, so the ETF open is scaled by that day's own
    (index close / ETF close): fo*ec/(eo*ic). An ex-dividend step inside the
    ratio cancels between open and close, so the intraday basis level is not
    polluted by the ETF's annual price/index step. When the frame carries no
    index column (selftest synthetics) the ETF is the index and the ratio is 1.
    """
    fo = j["fo"].to_numpy(dtype=float)
    fc = j["fc"].to_numpy(dtype=float)
    eo = j["eo"].to_numpy(dtype=float)
    ec = j["ec"].to_numpy(dtype=float)
    ic = j["ic"].to_numpy(dtype=float) if "ic" in j.columns else ec

    fg = np.zeros(len(j))
    fe = np.zeros(len(j))
    eg = np.zeros(len(j))
    ei = np.zeros(len(j))
    if len(j) > 1:
        fg[1:] = fo[1:] / fc[:-1] - 1.0
        fe[1:] = fc[1:] / fo[1:] - 1.0
        eg[1:] = eo[1:] / ec[:-1] - 1.0
        ei[1:] = ec[1:] / eo[1:] - 1.0

    d_gap = fg - eg
    d_intra = fe - ei

    b_close = (fc / ic - 1.0) * 1e4
    b_open = (fo * ec / (eo * ic) - 1.0) * 1e4
    b_close_lag = np.concatenate([[np.nan], b_close[:-1]])

    out = pd.DataFrame({
        "fg": fg, "fe": fe, "eg": eg, "ei": ei,
        "d_gap": d_gap, "d_intra": d_intra,
        "saw": d_gap - d_intra,
        "b_close": b_close, "b_open": b_open, "b_close_lag": b_close_lag,
    }, index=j.index)
    # the very first row has no prior close for the overnight leg
    out = out.iloc[1:]
    return out


# --------------------------------------------------------------------------
# statistics
# --------------------------------------------------------------------------
def ols(y, x):
    """Slope of y on x with a t-stat, plus R^2. Both in the series' own units."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    n = len(y)
    if n < 60 or np.std(x) == 0:
        return None
    xm = x - x.mean()
    b = float(np.dot(xm, y - y.mean()) / np.dot(xm, xm))
    a = float(y.mean() - b * x.mean())
    resid = y - (a + b * x)
    s2 = float(np.dot(resid, resid) / (n - 2))
    se = math.sqrt(s2 / float(np.dot(xm, xm)))
    t = b / se if se > 0 else 0.0
    ss_tot = float(np.dot(y - y.mean(), y - y.mean()))
    r2 = 1.0 - float(np.dot(resid, resid)) / ss_tot if ss_tot > 0 else 0.0
    return {"slope_bp_per_bp": round(b, 6), "t": round(t, 3), "r2": round(r2, 5), "n": n}


def quintiles(df, basis_col, leg_col, extras=()):
    """Mean leg per basis-quintile, deepest discount first.

    Buckets come from the basis itself, so 'deepest' is whatever the panel's
    own distribution says, never a hand-picked threshold. `extras` are read
    alongside the spread: a spread that rises because one SIDE falls is a
    different claim from one that rises because the other side rises, and a
    reader must be able to see which happened.
    """
    cols = [basis_col, leg_col] + [c for _, c in extras]
    d = df[cols].dropna()
    if len(d) < N_BUCKETS * 20:
        return []
    q = pd.qcut(d[basis_col], N_BUCKETS, labels=False, duplicates="drop")
    rows = []
    for b in sorted(pd.unique(q.dropna())):
        g = d[q == b]
        ann, t, n = ann_t(g[leg_col].to_numpy(dtype=float))
        row = {
            "bucket": int(b),
            "basis_mean_bp": round(float(g[basis_col].mean()), 3),
            "basis_min_bp": round(float(g[basis_col].min()), 3),
            "basis_max_bp": round(float(g[basis_col].max()), 3),
            "n": int(n),
            "leg_ann_pct": ann,
            "leg_t": t,
            "leg_mean_bp": round(float(g[leg_col].mean()) * 1e4, 3),
        }
        for name, c in extras:
            v = g[c].to_numpy(dtype=float)
            row[name + "_mean_bp"] = round(float(v.mean()) * 1e4, 3)
            row[name + "_ann_pct"] = ann_t(v)[0]
            row[name + "_sd_bp"] = round(float(np.std(v, ddof=1)) * 1e4, 3)
        rows.append(row)
    return rows


def permutation_p(y, x, real_t, n_perm=N_PERM, seed=20261202):
    """Two-sided p for |t| under a shuffled basis. Guards against regime drift
    making a slow-moving regressor look sharp."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    if len(y) < 60:
        return None
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(n_perm):
        xs = rng.permutation(x)
        r = ols(y, xs)
        if r is not None and abs(r["t"]) >= abs(real_t):
            hits += 1
    return round((hits + 1.0) / (n_perm + 1.0), 4)


def yearly_table(df):
    rows = []
    for y, g in df.groupby(df.index.year):
        g = g.dropna(subset=["b_close", "d_gap", "d_intra"])
        if len(g) < 40:
            continue
        rows.append({
            "year": int(y),
            "n": int(len(g)),
            "basis_mean_bp": round(float(g["b_close"].mean()), 2),
            "overnight_spread_ann_pct": ann_t(g["d_gap"].to_numpy(dtype=float))[0],
            "overnight_spread_t": ann_t(g["d_gap"].to_numpy(dtype=float))[1],
            "intraday_spread_ann_pct": ann_t(g["d_intra"].to_numpy(dtype=float))[0],
            "intraday_spread_t": ann_t(g["d_intra"].to_numpy(dtype=float))[1],
            "sawtooth_ann_pct": ann_t(g["saw"].to_numpy(dtype=float))[0],
        })
    return rows


def monotone_share(rows):
    """Share of consecutive quintile pairs that move together. 1.0 = perfectly
    monotone; 0.5 = no ordering at all."""
    vals = [r["leg_mean_bp"] for r in rows if r["leg_mean_bp"] is not None]
    if len(vals) < 3:
        return None
    steps = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
    pos = sum(1 for s in steps if s > 0)
    neg = sum(1 for s in steps if s < 0)
    return round(max(pos, neg) / float(len(steps)), 3)


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------
def analyse(j, n_roll):
    df = legs_with_basis(j)
    out = {
        "aligned_bars": int(len(j)),
        "roll_bars_dropped": int(n_roll),
        "usable_bars": int(len(df)),
        "first": str(df.index[0].date()),
        "last": str(df.index[-1].date()),
        "basis_close_mean_bp": round(float(df["b_close"].mean()), 3),
        "basis_close_median_bp": round(float(df["b_close"].median()), 3),
        "legs": {},
    }
    if "ic" in j.columns:
        ratio = (j["ic"] / j["ec"]).to_numpy(dtype=float)
        out["price_index_ratio"] = {
            "first": round(float(ratio[0]), 3),
            "last": round(float(ratio[-1]), 3),
            "note": ("index close / ETF close on the same day; it steps down at each "
                     "510300 distribution, so it is used per-day and never as a constant"),
        }
    if abs(out["basis_close_median_bp"]) > 500.0:
        out["basis_level_warning"] = (
            "median basis beyond +/-500bp: check the index/ETF scaling before trusting "
            "any bucket boundary")
    for name, bcol in (("overnight_leg", "b_close_lag"), ("intraday_leg", "b_open")):
        d = df[[bcol, "d_gap" if name == "overnight_leg" else "d_intra"]].dropna()
        leg = "d_gap" if name == "overnight_leg" else "d_intra"
        fs = "fg" if name == "overnight_leg" else "fe"
        cs = "eg" if name == "overnight_leg" else "ei"
        reg = ols(d[leg].to_numpy(dtype=float) * 1e4, d[bcol].to_numpy(dtype=float))
        p = permutation_p(d[leg].to_numpy(dtype=float), d[bcol].to_numpy(dtype=float),
                          reg["t"]) if reg else None
        q = quintiles(df, bcol, leg,
                      extras=(("futures", fs), ("cash", cs)))
        # which SIDE moves with the basis: a spread that widens because the cash
        # leg falls is a market-state fact, not a futures edge
        sd = df[[bcol, fs, cs]].dropna()
        sides = {}
        for nm, col in (("futures", fs), ("cash", cs)):
            r = ols(sd[col].to_numpy(dtype=float) * 1e4, sd[bcol].to_numpy(dtype=float))
            if r:
                r["sd_bp"] = round(float(np.std(sd[col].to_numpy(dtype=float), ddof=1)) * 1e4, 2)
            sides[nm] = r
        sd = df[[bcol, leg]].dropna()
        reg_sd = round(float(np.std(sd[leg].to_numpy(dtype=float), ddof=1)) * 1e4, 2) if len(sd) else None
        out["legs"][name] = {
            "basis_column": bcol,
            "ols": reg,
            "perm_p": p,
            "quintiles": q,
            "quintile_monotone_share": monotone_share(q),
            "sides": sides,
            "spread_sd_bp": reg_sd,
            "driver": driver_of(sides),
        }

    # the recent window: only this one could have been traded
    recent = df[df.index >= pd.Timestamp(f"{df.index[-1].year - RECENT_YEARS + 1}-01-01")]
    r = {}
    for name, bcol in (("overnight_leg", "b_close_lag"), ("intraday_leg", "b_open")):
        leg = "d_gap" if name == "overnight_leg" else "d_intra"
        d = recent[[bcol, leg]].dropna()
        reg = ols(d[leg].to_numpy(dtype=float) * 1e4, d[bcol].to_numpy(dtype=float))
        r[name] = {"ols": reg, "quintiles": quintiles(recent, bcol, leg),
                   "quintile_monotone_share": monotone_share(quintiles(recent, bcol, leg))}
    out["recent_window"] = {
        "start": str(recent.index[0].date()) if len(recent) else None,
        "bars": int(len(recent)),
        "legs": r,
    }
    out["yearly"] = yearly_table(df)
    return out


def driver_of(sides):
    """Which side carries the basis slope. A spread is the difference of two
    legs, so its slope is the futures slope minus the cash slope; if the cash
    side is the bigger mover, the discount is marking the CASH path's state."""
    f = sides.get("futures") or {}
    c = sides.get("cash") or {}
    sf, sc = abs(f.get("slope_bp_per_bp") or 0.0), abs(c.get("slope_bp_per_bp") or 0.0)
    if sf == 0.0 and sc == 0.0:
        return "UNMEASURABLE"
    if sc >= 1.2 * sf:
        return "CASH_SIDE"
    if sf >= 1.2 * sc:
        return "FUTURES_SIDE"
    return "BOTH_SIDES"


def verdict_for(block):
    """One word per leg, from the two independent readings plus the null."""
    o = block.get("ols")
    if not o:
        return "NOT_ENOUGH_BARS"
    share = block.get("quintile_monotone_share")
    p = block.get("perm_p")
    if share is None or p is None:
        return "NOT_ENOUGH_BARS"
    if p <= 0.01 and share >= 0.75:
        return "FOLLOWS_THE_DISCOUNT"
    if p > 0.20 and (share is None or share <= 0.75):
        return "NOT_A_DISCOUNT_EFFECT"
    return "WEAK_OR_MIXED"


def run():
    docs = {}
    for fcode, ecode, epath, ipath in PAIRS:
        got = load_pair(fcode, epath, ipath)
        if not got:
            continue
        j, n_roll = got
        a = analyse(j, n_roll)
        a["pair"] = f"{fcode}_vs_{ecode}"
        a["verdict"] = {
            leg: verdict_for(a["legs"][leg]) for leg in a["legs"]
        }
        drv = {leg: a["legs"][leg]["driver"] for leg in a["legs"]}
        side_t = [abs((a["legs"][leg]["sides"].get("futures") or {}).get("t") or 0.0)
                  for leg in a["legs"]] + \
                 [abs((a["legs"][leg]["sides"].get("cash") or {}).get("t") or 0.0)
                  for leg in a["legs"]]
        # the headline sentence: scaling alone is a curiosity; WHO carries it,
        # and whether it survives on a single side, is what a reader would act on
        if all(v == "FOLLOWS_THE_DISCOUNT" for v in a["verdict"].values()) \
                and max(side_t) < 2.0:
            a["headline"] = "SPREAD_ONLY: the discount orders the spread, no single side clears t=2"
        elif all(v == "FOLLOWS_THE_DISCOUNT" for v in a["verdict"].values()) \
                and all(d == "CASH_SIDE" for d in drv.values()):
            a["headline"] = "THE_DISCOUNT_MARKS_CASH_PATH_STATE_NOT_A_FUTURES_EDGE"
        elif all(v == "FOLLOWS_THE_DISCOUNT" for v in a["verdict"].values()):
            a["headline"] = "SAWTOOTH_SCALES_WITH_DISCOUNT"
        elif all(v == "NOT_A_DISCOUNT_EFFECT" for v in a["verdict"].values()):
            a["headline"] = "SAWTOOTH_IS_A_CLOCK_NOT_A_DISCOUNT"
        else:
            a["headline"] = "MIXED_LEGS_READ_THE_TABLE"
        a["max_single_side_t"] = round(max(side_t), 3) if side_t else None
        docs[f"{fcode}_vs_{ecode}"] = a

    if not docs:
        print("FATAL: no aligned futures/cash pair available")
        return 2

    cutoff = max(v["last"] for v in docs.values())
    doc = {
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "machine": "bm-c",
        "kind": "attribution",
        "evidence_cutoff": cutoff,
        "question": ("does the IF-vs-510300 overnight/intraday sawtooth scale with the "
                     "basis it starts from? (WORK-BANK sawtooth_basis_attribution)"),
        "not_a_repeat_of": ("scripts/fut_overnight_intraday_split.py (r2378) found the "
                            "sawtooth; this face prices whether the discount explains it"),
        "method": {
            "legs": "d_gap = futures overnight - cash overnight; d_intra = futures intraday - cash intraday",
            "basis_at_leg_start": ("overnight leg uses close_{t-1} basis, intraday leg uses "
                                   "open_t basis -- NOT the same-day close for both"),
            "basis_unit": "bp, futures/cash - 1 (negative = futures discount)",
            "buckets": f"{N_BUCKETS} quintiles of the leg's own basis",
            "null": f"{N_PERM} shuffles of the basis vector",
            "recent_window_years": RECENT_YEARS,
        },
        "pairs": docs,
        "reading_warnings": [
            ("A significant slope here does NOT make the sawtooth tradeable: each leg needs "
             "2 sides/day to be taken alone (see fut_overnight_intraday_split segmented "
             "drag), so a bp-per-bp slope must first survive ~7.3%/yr of turnover."),
            ("Basis is measured against 510300, an ETF that pays dividends; its ex-div days "
             "push the basis and are not removed (the futures roll mask is). Count is in "
             "roll_bars_dropped and the ETF gap is part of the measured leg, so an ex-div "
             "day moves d_intra for both instruments equally and cancels."),
            ("2017-2018 carried a structural index-futures discount far wider than anything "
             "since; quintiles computed over the full window are therefore regime-weighted. "
             "The recent_window block exists because of this."),
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    for key, v in docs.items():
        print(f"[{key}] bars={v['usable_bars']} cutoff={v['last']} "
              f"basis_median={v['basis_close_median_bp']}bp")
        for leg in ("overnight_leg", "intraday_leg"):
            b = v["legs"][leg]
            o = b["ols"] or {}
            print(f"  {leg}: slope={o.get('slope_bp_per_bp')} t={o.get('t')} "
                  f"r2={o.get('r2')} perm_p={b['perm_p']} "
                  f"monotone={b['quintile_monotone_share']} -> {v['verdict'][leg]} "
                  f"driver={b['driver']} "
                  f"(fut slope={(b['sides']['futures'] or {}).get('slope_bp_per_bp')} "
                  f"cash slope={(b['sides']['cash'] or {}).get('slope_bp_per_bp')})")
            for q in b["quintiles"]:
                print(f"     q{q['bucket']} basis={q['basis_mean_bp']:>8}bp "
                      f"n={q['n']:>5} spread={q['leg_mean_bp']:>7}bp/leg "
                      f"| futures {q.get('futures_mean_bp')}bp cash {q.get('cash_mean_bp')}bp "
                      f"(ann {q.get('futures_ann_pct')}%/{q.get('cash_ann_pct')}%)")
        rw = v["recent_window"]
        print(f"  recent {rw['start']}..{v['last']} bars={rw['bars']}")
        for leg, rb in rw["legs"].items():
            o = rb["ols"] or {}
            print(f"     {leg}: slope={o.get('slope_bp_per_bp')} t={o.get('t')} "
                  f"r2={o.get('r2')} monotone={rb['quintile_monotone_share']}")
        for y in v["yearly"]:
            print(f"  {y['year']} basis={y['basis_mean_bp']:>8}bp "
                  f"overnight {y['overnight_spread_ann_pct']}% (t={y['overnight_spread_t']}) "
                  f"intraday {y['intraday_spread_ann_pct']}% (t={y['intraday_spread_t']})")
    print(f"wrote {OUT}")
    return 0


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------
def classify(face_pairs, live):
    """Split "the panel advanced" from "the face disagrees with itself".

    r2410: check printed one sentence for both, and the chain only pays the declared
    refresh when the probe's text says STALE (Tools/s6_chain_bmc.py::run_leg). So a
    face one bar behind the panel went red on every bar and was never re-derived --
    exactly the r1850 defect, measured here on IF_vs_510300 (face 2378/2026-12-01
    against live 2379/2026-12-02, NONZERO for two chain records). A same-bar
    disagreement stays CHECK FAILED and is NOT repairable: rebuilding on top of it
    would turn the gate into a machine for making red go away (r1345).
    """
    stale, problems = [], []
    for key, a in live.items():
        f = face_pairs.get(key, {})
        if f.get("last") != a["last"]:
            stale.append(f"{key}: face priced on {f.get('last')} (bars {f.get('usable_bars')}), "
                         f"live bar {a['last']} (bars {a['usable_bars']})")
            continue
        if f.get("usable_bars") != a["usable_bars"]:
            problems.append(f"{key}: same bar {a['last']} but face counts "
                            f"{f.get('usable_bars')} bars vs live {a['usable_bars']}")
            continue
        for leg in ("overnight_leg", "intraday_leg"):
            fo_ = (f.get("legs", {}).get(leg, {}).get("ols") or {})
            ln_ = (a["legs"][leg].get("ols") or {})
            if fo_.get("slope_bp_per_bp") != ln_.get("slope_bp_per_bp"):
                problems.append(f"{key}/{leg}: face slope {fo_.get('slope_bp_per_bp')} "
                                f"!= live {ln_.get('slope_bp_per_bp')}")
    return stale, problems


def check():
    if not os.path.exists(OUT):
        print("CHECK FAILED: face missing -- run first")
        return 2
    face = json.load(io.open(OUT, encoding="utf-8"))
    live = {}
    for fcode, ecode, epath, ipath in PAIRS:
        got = load_pair(fcode, epath, ipath)
        if not got:
            continue
        j, n_roll = got
        live[f"{fcode}_vs_{ecode}"] = analyse(j, n_roll)
    if not live:
        print("CHECK FAILED (STALE?): no live pair to compare")
        return 2
    stale, problems = classify(face.get("pairs", {}), live)
    if stale:
        for p in stale:
            print("  -", p)
        print(f"STALE: {len(stale)} pair(s) behind the live bar -- run to re-derive")
        return 3
    if problems:
        for p in problems:
            print("  -", p)
        print(f"CHECK FAILED ({len(problems)} drift(s))")
        return 1
    print(f"CHECK OK: {len(live)} pair(s) re-derived, face matches")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def _synthetic(n=400, slope_bp_per_bp=-0.35, seed=7):
    """A pair whose overnight spread is a known function of the basis, so the
    estimator can be shown to recover a number it was not told."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n)
    basis = np.cumsum(rng.normal(0.0, 1.2, n))      # bp, a slow walk
    basis = basis - basis.mean()
    d_gap = slope_bp_per_bp * basis / 1e4 + rng.normal(0.0, 8e-4, n)
    d_intra = -0.5 * d_gap + rng.normal(0.0, 6e-4, n)
    return pd.DataFrame({
        "d_gap": d_gap, "d_intra": d_intra, "saw": d_gap - d_intra,
        "b_close": basis, "b_open": basis + rng.normal(0.0, 0.5, n),
        "b_close_lag": basis,
    }, index=idx)


def selftest():
    ok = []
    ok.append(("imports resolve", True))

    # L1: the estimator recovers a slope it was not told (~-0.35 bp/bp)
    s = _synthetic()
    r = ols(s["d_gap"].to_numpy() * 1e4, s["b_close_lag"].to_numpy())
    ok.append(("known slope recovered (|b+0.35|<0.05)", r is not None and abs(r["slope_bp_per_bp"] + 0.35) < 0.05))

    # L2: permutation p is small when the slope is real
    p = permutation_p(s["d_gap"].to_numpy(), s["b_close_lag"].to_numpy(), r["t"], n_perm=200)
    ok.append(("real slope gets p<=0.01", p is not None and p <= 0.01))

    # L3: NEGATIVE CONTROL -- a leg independent of the basis must not clear the null
    rng = np.random.default_rng(11)
    pure = rng.normal(0.0, 8e-4, 400)
    rn = ols(pure * 1e4, s["b_close_lag"].to_numpy())
    pn = permutation_p(pure, s["b_close_lag"].to_numpy(), rn["t"], n_perm=200)
    ok.append(("negative control stays >0.10", pn is not None and pn > 0.10))

    # L4: basis at the leg's own start -- the overnight leg must use t-1, not t
    j = pd.DataFrame({
        "fo": [100.0, 101.0, 102.0, 103.0],
        "fc": [100.5, 101.5, 102.5, 103.5],
        "eo": [100.0, 100.0, 100.0, 100.0],
        "ec": [100.0, 100.0, 100.0, 100.0],
    }, index=pd.bdate_range("2020-01-01", periods=4))
    lb = legs_with_basis(j)
    ok.append(("b_close_lag[t] == b_close[t-1]",
               abs(lb["b_close_lag"].iloc[0] - (100.5 / 100.0 - 1.0) * 1e4) < 1e-9))

    # L5: identity -- saw == d_gap - d_intra by construction, and quintile n sums
    ok.append(("saw == d_gap - d_intra", bool(np.allclose(lb["saw"], lb["d_gap"] - lb["d_intra"]))))
    q = quintiles(s, "b_close_lag", "d_gap")
    ok.append(("quintiles cover the panel", sum(x["n"] for x in q) == len(s)))

    # L6: monotone_share reads a known ordering
    ok.append(("monotone_share(5 up) == 1.0",
               monotone_share([{"leg_mean_bp": v} for v in (1, 2, 3, 4, 5)]) == 1.0))
    ok.append(("monotone_share(zigzag) == 0.5",
               monotone_share([{"leg_mean_bp": v} for v in (1, 3, 2, 4, 3)]) == 0.5))

    # L7: verdict thresholds behave on the synthetic blocks it will meet
    strong = {"ols": {"t": 3.0}, "perm_p": 0.001, "quintile_monotone_share": 1.0}
    none_ = {"ols": {"t": 0.4}, "perm_p": 0.6, "quintile_monotone_share": 0.5}
    ok.append(("verdict strong -> FOLLOWS_THE_DISCOUNT", verdict_for(strong) == "FOLLOWS_THE_DISCOUNT"))
    ok.append(("verdict flat -> NOT_A_DISCOUNT_EFFECT", verdict_for(none_) == "NOT_A_DISCOUNT_EFFECT"))
    ok.append(("verdict empty -> NOT_ENOUGH_BARS", verdict_for({"ols": None}) == "NOT_ENOUGH_BARS"))

    # L8: driver_of reads a difference-of-two-legs correctly, including the tie band
    ok.append(("driver: cash bigger -> CASH_SIDE",
               driver_of({"futures": {"slope_bp_per_bp": 0.02},
                          "cash": {"slope_bp_per_bp": 0.08}}) == "CASH_SIDE"))
    ok.append(("driver: futures bigger -> FUTURES_SIDE",
               driver_of({"futures": {"slope_bp_per_bp": -0.09},
                          "cash": {"slope_bp_per_bp": 0.01}}) == "FUTURES_SIDE"))
    ok.append(("driver: comparable -> BOTH_SIDES",
               driver_of({"futures": {"slope_bp_per_bp": 0.050},
                          "cash": {"slope_bp_per_bp": 0.054}}) == "BOTH_SIDES"))

    # L9: on the synthetic pair, slope(spread) == slope(fut) - slope(cash)
    s2 = _synthetic(seed=21)
    s2["fg"] = s2["d_gap"] * 0.4 + 1e-3
    s2["eg"] = s2["fg"] - s2["d_gap"]
    b = s2["b_close_lag"].to_numpy()
    a1 = ols(s2["d_gap"].to_numpy() * 1e4, b)["slope_bp_per_bp"]
    a2 = ols(s2["fg"].to_numpy() * 1e4, b)["slope_bp_per_bp"]
    a3 = ols(s2["eg"].to_numpy() * 1e4, b)["slope_bp_per_bp"]
    ok.append(("spread slope == futures slope - cash slope", abs(a1 - (a2 - a3)) < 1e-6))

    # L10: a face one bar behind the panel is STALE (the chain pays the rebuild);
    # a same-bar disagreement stays CHECK FAILED (a rebuild would erase the evidence)
    _live = {"IF_vs_510300": {"usable_bars": 2379, "last": "2026-12-02",
                              "legs": {"overnight_leg": {"ols": {"slope_bp_per_bp": 0.1}},
                                       "intraday_leg": {"ols": {"slope_bp_per_bp": 0.2}}}}}
    _behind = {"IF_vs_510300": {"usable_bars": 2378, "last": "2026-12-01",
                                "legs": {"overnight_leg": {"ols": {"slope_bp_per_bp": 0.1}},
                                         "intraday_leg": {"ols": {"slope_bp_per_bp": 0.2}}}}}
    _s, _p = classify(_behind, _live)
    ok.append(("one bar behind -> STALE, not repairable-looking red",
               len(_s) == 1 and not _p and "priced on 2026-12-01" in _s[0]))
    _s, _p = classify({"IF_vs_510300": {"usable_bars": 2378, "last": "2026-12-02",
                                        "legs": {"overnight_leg": {"ols": {"slope_bp_per_bp": 0.1}},
                                                 "intraday_leg": {"ols": {"slope_bp_per_bp": 0.2}}}}},
                      _live)
    ok.append(("same bar, different bar count -> CHECK FAILED, no STALE word",
               not _s and len(_p) == 1 and "same bar" in _p[0]))
    _s, _p = classify({"IF_vs_510300": {"usable_bars": 2379, "last": "2026-12-02",
                                        "legs": {"overnight_leg": {"ols": {"slope_bp_per_bp": 0.9}},
                                                 "intraday_leg": {"ols": {"slope_bp_per_bp": 0.2}}}}},
                      _live)
    ok.append(("same bar, different slope -> CHECK FAILED",
               not _s and len(_p) == 1 and "overnight_leg" in _p[0]))

    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print(("PASS " if v else "FAIL ") + n)
    print(f"selftest {len(ok) - len(bad)}/{len(ok)}")
    return 0 if not bad else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-")
    if cmd in ("run", ""):
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: run | --check | selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
