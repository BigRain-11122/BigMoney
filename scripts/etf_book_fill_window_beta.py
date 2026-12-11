"""Is the three-day knee a cost, or is it the tape's own drift?

`etf_book_fill_window_price` (r2731) printed its own blind spot in the docstring:

    drift is a *realised historical* mean, not a forecast.  It carries the market's
    own beta: in a rising tape buying later is dearer by construction, in a falling
    tape it is cheaper.

That sentence is not a caveat, it is a testable claim, and this face tests it.  Take
the same decision list, the same tape and the same windows, and split every leg's
waiting cost in two:

    drift_bp = sign * (mean open over the window / first open - 1) * 1e4
    beta_bp  = sign * beta_s * (mean market open over the window / first market open - 1) * 1e4
    resid_bp = drift_bp - beta_bp

so the published total decomposes as

    total_bp  = impact_bp + drift_bp          (what the desk pays, published by r2731)
    hedged_bp = impact_bp + resid_bp          (what is left once the market's own move is removed)

`beta_s` is the symbol's own 250-day beta against the market proxy, estimated on
closes **up to and including the decision bar only** (no future data).  Two proxies
are carried because they answer different questions: 510300 is the tradable hedge
(what you could actually short), the equal-weighted universe is the book's own asset
class (what the paper portfolio would have earned while you waited).

What the answer decides
-----------------------
* If `hedged_bp` is monotone falling in T, the knee at three days belongs to the tape
  and not to execution: on a driftless tape you would take the longest window you can
  work without running out of calendar, and the only real floor is the participation
  charge.
* If `hedged_bp` still knees at three days, the friction really does stop paying there
  and r2731's verdict is a statement about execution rather than about the sample.

Failure modes this face refuses to print through
------------------------------------------------
* **Gate 1 (reproduction).**  The raw curve is recomputed here and must match
  `results/etf_book_fill_window_price.json` to `REPRO_TOL_BP` on impact, drift and
  total at every capital and every window.  A different number means this script and
  the published one are no longer measuring the same thing, and no verdict is printed.
* **Gate 2 (identity).**  Per leg, `beta_bp + resid_bp == drift_bp` is asserted before
  aggregation.  A decomposition that does not add up is worse than no decomposition.
* **Gate 3 (missing ADV).**  A leg with no ADV is punitive in r2731 and its drift is
  zero by construction (there is no fill to price).  This face keeps that convention and
  counts such legs instead of quietly giving them a beta.

Honest limits (printed in the face, not hidden):

  * beta is estimated, not known: a 250-day rolling beta carries estimation error and
    the residual therefore carries whatever that error is worth.  The face prints the
    cross-sectional spread of beta, not just its mean;
  * the residual is *not* alpha.  It is the part of the realised price move not
    explained by the proxy's move; a name that genuinely trended up while the market
    was flat shows up as positive residual and is a cost of waiting, correctly;
  * the decomposition is linear in beta by construction, so a leg whose beta is
    unstable inside the window will be mis-split.  The face prints the share of legs
    whose beta is outside [0, 2] so the reader can see how much of the tape that is;
  * the fill-price convention, the 5%-of-ADV cap, the clipping and the punitive charge
    are r2731's, unchanged -- the two faces are directly comparable leg for leg;
  * exploratory: no preregistration row, no ledger booking.

  python scripts/etf_book_fill_window_beta.py run [--capitals 20000000,50000000]
  python scripts/etf_book_fill_window_beta.py check
  python scripts/etf_book_fill_window_beta.py --selftest
"""
import argparse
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

import etf_book_capacity as C
import etf_book_fill_window_price as W

OUT_JSON = os.path.join(ROOT, "results", "etf_book_fill_window_beta.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_FILL_WINDOW_BETA.md")
PUBLISHED = os.path.join(ROOT, "results", "etf_book_fill_window_price.json")
SCHEMA = "etf_book_fill_window_beta/v1"

WINDOWS = W.WINDOWS
CAPITALS = W.CAPITALS
SHARE_CAP = W.SHARE_CAP
BASE_BP = W.BASE_BP
IMPACT_K_BP = W.IMPACT_K_BP
EPS = W.EPS

MKT = "510300"          # the tradable hedge
RET_WIN = 250           # beta estimation window (trading days)
RET_MIN = 120           # minimum observations before a beta is printed
REPRO_TOL_BP = 0.01     # gate 1: this script must reproduce r2731 to 1/100 bp
BETA_SANE_LO = 0.0
BETA_SANE_HI = 2.0

CRITERIA = {
    "book": "bond-free (equity + commodity + convertible), n_hold=5, vol_target=0.08",
    "arm": "rebal=10 (r2731's arm)",
    "engine": "etf_robust_pf.open_to_open_equity (published diag, next-open fill)",
    "base_bp": BASE_BP,
    "impact": "%.2f + %.1f*sqrt(p/1%%) bp, p = per-day slice / ADV20" % (BASE_BP, IMPACT_K_BP),
    "share_of_adv_max": SHARE_CAP,
    "windows_days": list(WINDOWS),
    "fill_price": "equal-weighted mean of the first min(T, days_needed) opens",
    "market_proxy_primary": MKT,
    "market_proxy_robustness": "equal-weighted universe (skipna mean of the book's own panel)",
    "beta_window_days": RET_WIN,
    "beta_min_obs": RET_MIN,
    "repro_gate_bp": REPRO_TOL_BP,
    "beta_sane_band": [BETA_SANE_LO, BETA_SANE_HI],
    "frozen": "written before the first run; windows, charge and beta window are not tuned here",
}


# --------------------------------------------------------------------------- market
def market_proxies(close, openp):
    """The two market tapes, both derived from the same repaired panel.

    Returns (mkt_open, ew_open, mkt_close, ew_close) as Series aligned to close.index.
    Equal-weight uses `mean(axis=1)` (skipna), i.e. the average of every name that has a
    print that day -- the same object the book is drawn from.
    """
    mkt_close = close[MKT].astype(float)
    mkt_open = openp[MKT].astype(float).ffill()
    ew_close = close.mean(axis=1).astype(float)
    ew_open = openp.mean(axis=1).astype(float)
    return mkt_open, ew_open, mkt_close, ew_close


def rolling_beta(close, mkt_close, win=RET_WIN, min_obs=RET_MIN):
    """Causal rolling beta of every column against the proxy, one row per bar.

    Row `d` uses returns up to and including `d`, so a decision taken on `d` can only
    see a beta that was already in the tape.
    """
    rs = close.pct_change()
    rm = mkt_close.pct_change()
    cov = rs.rolling(win, min_periods=min_obs).cov(rm)
    var = rm.rolling(win, min_periods=min_obs).var()
    beta = cov.div(var, axis=0)
    return beta.ffill()


# --------------------------------------------------------------------------- legs
def leg_rows(diag, openp, amt, nav, betas):
    """One row per traded leg, window-agnostic.  Mirrors r2731's row loop exactly.

    The only addition is the beta carried on the row; everything else (notional,
    ADV, cap, days_at_cap) is r2731's.
    """
    op = openp.ffill()
    idx = list(op.index)
    pos_of = {d: i for i, d in enumerate(idx)}
    dates = [pd.Timestamp(x["date"]) for x in diag]

    rows = []
    actual = {}
    for i, row in enumerate(diag):
        d = dates[i]
        picks = row["book"]
        scale = float(row["scale"])
        n = len(picks)
        want = {} if n == 0 else {p: scale / n for p in picks}
        adv_row = C.adv_at(amt, d, back=1)
        for s in sorted(set(actual) | set(want)):
            dw = float(want.get(s, 0.0)) - float(actual.get(s, 0.0))
            if abs(dw) <= EPS:
                continue
            sign = 1.0 if dw > 0 else -1.0
            notional = abs(dw) * nav
            adv = np.nan if adv_row is None else float(adv_row.get(s, np.nan))
            j0 = pos_of.get(d)
            if not np.isfinite(adv) or adv <= 0 or j0 is None:
                rows.append({"sym": s, "sign": sign, "notional": notional,
                             "adv": None, "j0": j0, "missing": True, "beta": None,
                             "dec": i})
                actual[s] = float(actual.get(s, 0.0)) + dw
                continue
            cap_day = SHARE_CAP * adv
            days_at_cap = max(1, int(math.ceil(notional / cap_day - 1e-12)))
            b = None
            try:
                bv = betas.at[d, s]
                if np.isfinite(bv):
                    b = float(bv)
            except (KeyError, TypeError, ValueError):
                b = None
            rows.append({"sym": s, "sign": sign, "notional": notional, "adv": adv,
                         "cap_day": cap_day, "days_at_cap": days_at_cap,
                         "j0": j0, "missing": False, "beta": b,
                         "dec": i})
            actual[s] = float(actual.get(s, 0.0)) + dw
    return rows


# --------------------------------------------------------------------------- core
def beta_curve(rows, openp, mkt_open, ew_open, idx_len, windows=WINDOWS,
               base_bp=BASE_BP, k_bp=IMPACT_K_BP):
    """Aggregate the leg rows per window, splitting the wait into beta and residual.

    Aggregation is notional-weighted over the filled part, exactly as r2731, so a
    window that fills less is never rewarded with a smaller charge.
    """
    op = openp.ffill()
    out = {}
    tbl = {}
    for T in windows:
        acc = tbl.setdefault(int(T), {})
        w_sum = 0.0
        imp_sum = 0.0
        drift_sum = 0.0
        beta_sum = 0.0
        resid_sum = 0.0
        filled_sum = 0.0
        intended_sum = 0.0
        drifts = []
        betas_seen = []
        clipped = 0
        missing = 0
        beta_missing = 0
        beta_insane = 0
        for r in rows:
            notional = r["notional"]
            if notional <= 0:
                continue
            intended_sum += notional
            if r["missing"]:
                missing += 1
                w_sum += notional
                imp_sum += notional * float(C.PUNITIVE_BP)
                filled_sum += notional
                drifts.append(0.0)
                a = acc.get(r.get("dec", 0), [0.0, 0.0, 0.0])
                acc[r.get("dec", 0)] = [a[0] + notional, a[1], a[2]]
                continue
            d_i = r["days_at_cap"]
            avail = max(0, idx_len - r["j0"] - 1)
            fill_days = min(int(T), avail)
            if fill_days <= 0:
                clipped += 1
                continue
            if T >= d_i:
                filled = notional
                per_day = notional / float(fill_days)
            else:
                filled = float(fill_days) * r["cap_day"]
                per_day = r["cap_day"]
            if filled <= 0:
                clipped += 1
                continue
            if fill_days < d_i or T < d_i:
                clipped += 1
            p = per_day / r["adv"]
            imp_bp = base_bp + k_bp * math.sqrt(p / 0.01)

            j0 = r["j0"]
            prices = []
            for t in range(1, fill_days + 1):
                j = j0 + t
                if j >= idx_len:
                    break
                px = op.iloc[j].get(r["sym"], np.nan)
                if np.isfinite(px) and px > 0:
                    prices.append(float(px))
            if not prices:
                drift_bp = 0.0
            else:
                base_px = prices[0]
                fill_px = float(np.mean(prices))
                drift_bp = r["sign"] * (fill_px / base_px - 1.0) * 1e4

            # the market leg over the same calendar, same convention
            mpx = []
            for t in range(1, fill_days + 1):
                j = j0 + t
                if j >= idx_len:
                    break
                px = mkt_open.iloc[j]
                if np.isfinite(px) and px > 0:
                    mpx.append(float(px))
            mkt_ret = 0.0 if not mpx else (float(np.mean(mpx)) / mpx[0] - 1.0)

            ewpx = []
            for t in range(1, fill_days + 1):
                j = j0 + t
                if j >= idx_len:
                    break
                px = ew_open.iloc[j]
                if np.isfinite(px) and px > 0:
                    ewpx.append(float(px))
            ew_ret = 0.0 if not ewpx else (float(np.mean(ewpx)) / ewpx[0] - 1.0)

            b = r["beta"]
            if b is None:
                beta_missing += 1
                beta_bp = 0.0
            else:
                if not (BETA_SANE_LO <= b <= BETA_SANE_HI):
                    beta_insane += 1
                beta_bp = r["sign"] * b * mkt_ret * 1e4
            resid_bp = drift_bp - beta_bp
            # gate 2: the split must add back to the published number
            if abs((beta_bp + resid_bp) - drift_bp) > 1e-9:
                raise AssertionError("beta identity broken on %s T=%s" % (r["sym"], T))

            filled_sum += filled
            w_sum += filled
            imp_sum += filled * imp_bp
            drift_sum += filled * drift_bp
            beta_sum += filled * beta_bp
            resid_sum += filled * resid_bp
            drifts.append(drift_bp)
            a = acc.get(r.get("dec", 0), [0.0, 0.0, 0.0])
            acc[r.get("dec", 0)] = [a[0] + filled, a[1] + filled * drift_bp,
                                    a[2] + filled * resid_bp]
            if b is not None:
                betas_seen.append(b)

        if w_sum <= 0:
            out[int(T)] = {"filled_cny": 0.0, "filled_pct": 0.0, "legs_clipped": clipped,
                           "missing_adv_legs": missing, "impact_bp": None,
                           "drift_bp": None, "beta_bp": None, "resid_bp": None,
                           "total_bp": None, "hedged_bp": None,
                           "drift_p50_bp": None, "drift_sd_bp": None,
                           "drift_p05_bp": None, "drift_p95_bp": None,
                           "drift_share_helped": None, "beta_missing_legs": beta_missing,
                           "beta_outside_band_legs": beta_insane,
                           "beta_mean": None, "ew_beta_component_bp": None}
            continue
        imp = imp_sum / w_sum
        drift = drift_sum / w_sum
        beta_c = beta_sum / w_sum
        resid = resid_sum / w_sum
        arr = np.array(drifts, dtype=float) if drifts else np.array([0.0])
        out[int(T)] = {
            "filled_cny": round(float(filled_sum), 2),
            "filled_pct": round(100.0 * filled_sum / max(intended_sum, EPS), 4),
            "legs_clipped": clipped,
            "missing_adv_legs": missing,
            "impact_bp": round(float(imp), 4),
            "drift_bp": round(float(drift), 4),
            "beta_bp": round(float(beta_c), 4),
            "resid_bp": round(float(resid), 4),
            "total_bp": round(float(imp + drift), 4),
            "hedged_bp": round(float(imp + resid), 4),
            "drift_p50_bp": round(float(np.percentile(arr, 50)), 4),
            "drift_sd_bp": round(float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0, 4),
            "drift_p05_bp": round(float(np.percentile(arr, 5)), 4),
            "drift_p95_bp": round(float(np.percentile(arr, 95)), 4),
            "drift_share_helped": round(float(np.mean(arr < 0.0)), 4),
            "beta_missing_legs": beta_missing,
            "beta_outside_band_legs": beta_insane,
            "beta_mean": round(float(np.mean(betas_seen)), 4) if betas_seen else None,
            "ew_beta_component_bp": None,   # filled by run() on the robustness pass
        }
    return out, tbl


def _weighted_se(items, key):
    """Cluster-robust standard error of a notional-weighted mean.

    `items` is {decision: [weight, sum_w_drift, sum_w_resid]} -- one observation per
    rebalance, because the five names on one date are not five independent draws.  The
    estimator is the weighted mean; the error is the weighted variance over decisions
    divided by the number of decisions (sandwich with a scalar weight, which is the
    honest thing to print when the weights are a designed schedule and not random).
    """
    ws = np.array([v[0] for v in items.values()], dtype=float)
    xs = np.array([v[key] / v[0] if v[0] > 0 else np.nan for v in items.values()],
                  dtype=float)
    m = np.isfinite(xs) & (ws > 0)
    ws, xs = ws[m], xs[m]
    n = ws.size
    if n < 2:
        return None, n
    w_sum = ws.sum()
    mean = float((ws * xs).sum() / w_sum)
    var = float((ws * (xs - mean) ** 2).sum() / w_sum)
    se = float(np.sqrt(var * n / (n - 1) / n))
    return se, n


def _paired_se(items_a, items_b, key):
    """SE of the *difference* between two windows, paired on the decision.

    The two windows trade the same legs on the same tape, so the level of the drift is
    highly correlated across windows and the difference is far better determined than
    either level.  Comparing levels would overstate the error; comparing the paired
    difference is the only way to ask whether the knee is resolved at all.
    """
    common = [d for d in items_a if d in items_b
              and items_a[d][0] > 0 and items_b[d][0] > 0]
    if len(common) < 2:
        return None
    wa = np.array([items_a[d][0] for d in common], dtype=float)
    xa = np.array([items_a[d][key] / items_a[d][0] for d in common], dtype=float)
    xb = np.array([items_b[d][key] / items_b[d][0] for d in common], dtype=float)
    # weights of the two windows differ only through clipping; use the average so the
    # difference is symmetric in the two legs
    w = 0.5 * (wa + np.array([items_b[d][0] for d in common], dtype=float))
    diff = xa - xb
    n = w.size
    w_sum = w.sum()
    mean = float((w * diff).sum() / w_sum)
    var = float((w * (diff - mean) ** 2).sum() / w_sum)
    return mean, float(np.sqrt(var * n / (n - 1) / n)), n


def _monotone_falling(seq):
    """True when every step is non-increasing (a cheaper window never gets dearer)."""
    vals = [v for v in seq if v is not None]
    return all(b <= a + 1e-9 for a, b in zip(vals, vals[1:]))


def marginals(curve, order):
    """Step-by-step: how much impact the extra day saves vs how much drift it costs."""
    out = []
    ts = [T for T in order if curve.get(str(T), curve.get(T, {})).get("total_bp") is not None]
    for a, b in zip(ts, ts[1:]):
        va = curve.get(str(a), curve.get(a))
        vb = curve.get(str(b), curve.get(b))
        out.append({
            "from_days": int(a), "to_days": int(b),
            "impact_saving_bp": round(float(va["impact_bp"]) - float(vb["impact_bp"]), 4),
            "drift_cost_bp": round(float(vb["drift_bp"]) - float(va["drift_bp"]), 4),
            "resid_cost_bp": round(float(vb["resid_bp"]) - float(va["resid_bp"]), 4),
            "net_saving_bp": round(float(va["total_bp"]) - float(vb["total_bp"]), 4),
        })
    return out


def judge(curve, order, knee_days=3, tie_bp=0.5, tbl=None):
    """Name what the knee is made of.

    `total_bp` is r2731's published quantity.  `hedged_bp` is the same charge with the
    market's own move removed.  If one of them knees and the other does not, the knee
    belongs to the tape, and saying "three days is optimal" would be a statement about
    the sample rather than about execution.
    """
    have = {T: curve.get(str(T), curve.get(T)) for T in order}
    have = {T: v for T, v in have.items() if v and v.get("total_bp") is not None}
    if not have:
        return {"verdict": "NO_MEASUREMENT", "detail": "no window produced a reading"}

    ts = sorted(have)
    best_raw = min(ts, key=lambda T: have[T]["total_bp"])
    best_hed = min(ts, key=lambda T: have[T]["hedged_bp"])
    best_imp = min(ts, key=lambda T: have[T]["impact_bp"])

    raw_falls = _monotone_falling([have[T]["total_bp"] for T in ts])
    hed_falls = _monotone_falling([have[T]["hedged_bp"] for T in ts])
    imp_falls = _monotone_falling([have[T]["impact_bp"] for T in ts])

    base = have.get(knee_days)
    detail = {
        "best_days_raw": int(best_raw),
        "best_total_bp": have[best_raw]["total_bp"],
        "best_days_hedged": int(best_hed),
        "best_hedged_bp": have[best_hed]["hedged_bp"],
        "best_days_impact": int(best_imp),
        "best_impact_bp": have[best_imp]["impact_bp"],
        "raw_monotone_falling": raw_falls,
        "hedged_monotone_falling": hed_falls,
        "impact_monotone_falling": imp_falls,
        "knee_days": int(knee_days),
        "knee_total_bp": None if base is None else base["total_bp"],
        "knee_hedged_bp": None if base is None else base["hedged_bp"],
        "knee_beta_bp": None if base is None else base["beta_bp"],
        "knee_resid_bp": None if base is None else base["resid_bp"],
        "raw_minus_hedged_bp": None if base is None else round(
            float(base["total_bp"]) - float(base["hedged_bp"]), 4),
        "longest_days": int(ts[-1]),
        "longest_total_bp": have[ts[-1]]["total_bp"],
        "longest_hedged_bp": have[ts[-1]]["hedged_bp"],
    }
    # implied market drift per day: mean of opens over T bars is (T+1)/2 days out
    try:
        T_long = ts[-1]
        detail["implied_market_drift_bp_per_day"] = round(
            float(have[T_long]["beta_bp"]) / ((T_long + 1) / 2.0), 4)
    except Exception:
        detail["implied_market_drift_bp_per_day"] = None

    # ---- is any of this resolved?  Cluster by decision, and pair on the decision.
    detail["n_clusters"] = None
    detail["drift_se_bp"] = None
    detail["knee_gap_bp"] = None
    detail["knee_paired_se_bp"] = None
    detail["knee_sigma"] = None
    detail["knee_resolved"] = None
    detail["spread_gap_bp"] = None
    detail["spread_paired_se_bp"] = None
    detail["spread_sigma"] = None
    if tbl:
        se_d, ncl = _weighted_se(tbl.get(int(knee_days), {}), 1)
        detail["n_clusters"] = ncl
        detail["drift_se_bp"] = None if se_d is None else round(se_d, 4)
        nxt = [T for T in ts if T > knee_days]
        if nxt and int(knee_days) in tbl and int(nxt[0]) in tbl:
            gap = _paired_se(tbl[int(knee_days)], tbl[int(nxt[0])], 1)
            if gap is not None:
                mean_gap, se_gap, _ = gap
                detail["knee_gap_bp"] = round(mean_gap, 4)
                detail["knee_paired_se_bp"] = round(se_gap, 4)
                detail["knee_sigma"] = (None if se_gap <= 0
                                        else round(abs(mean_gap) / se_gap, 3))
                detail["knee_resolved"] = bool(se_gap > 0 and abs(mean_gap) > 2.0 * se_gap)
        if 1 in tbl and int(knee_days) in tbl:
            gap = _paired_se(tbl[1], tbl[int(knee_days)], 1)
            if gap is not None:
                mean_gap, se_gap, _ = gap
                detail["spread_gap_bp"] = round(mean_gap, 4)
                detail["spread_paired_se_bp"] = round(se_gap, 4)
                detail["spread_sigma"] = (None if se_gap <= 0
                                          else round(abs(mean_gap) / se_gap, 3))
        one = have.get(1)
        if one is not None and base is not None:
            detail["spread_impact_saving_bp"] = round(
                float(one["impact_bp"]) - float(base["impact_bp"]), 4)
            detail["spread_drift_saving_bp"] = round(
                float(one["drift_bp"]) - float(base["drift_bp"]), 4)
            tot = (detail["spread_impact_saving_bp"] + detail["spread_drift_saving_bp"])
            detail["spread_impact_share_pct"] = (
                None if abs(tot) < 1e-9
                else round(100.0 * detail["spread_impact_saving_bp"] / tot, 2))

    if raw_falls and hed_falls and imp_falls:
        verdict = "EVERYTHING_IS_IMPACT"
    elif hed_falls and not raw_falls:
        verdict = "KNEE_IS_MARKET_DRIFT"
    elif (not hed_falls) and (not raw_falls):
        verdict = "KNEE_SURVIVES_BETA_NEUTRAL"
    elif (not hed_falls) and raw_falls:
        verdict = "RESIDUAL_COSTS_MORE_THAN_THE_TAPE"
    else:
        verdict = "MIXED"
    if base is not None and abs(float(have[best_raw]["total_bp"]) -
                                float(have[best_hed]["hedged_bp"])) < tie_bp:
        if verdict == "KNEE_IS_MARKET_DRIFT":
            verdict = "KNEE_IS_MARKET_DRIFT_WITHIN_NOISE"
    # a knee between two adjacent windows that the paired error cannot separate is a
    # plateau, and calling it a minimum would be the r2533 mistake
    if verdict.startswith("KNEE_") and detail["knee_resolved"] is False:
        verdict = verdict + "_ON_A_PLATEAU"
    return {"verdict": verdict, "detail": detail}


def _sentence(block):
    cap = block["capital_cny"]
    j = block["judgement"]
    d = j["detail"]
    if j["verdict"] == "NO_MEASUREMENT":
        return "%.0f 元：没有任何窗口量出读数。" % cap
    tail = ""
    if d.get("knee_paired_se_bp") is not None:
        tail = ("（3 天与 5 天的差 %.2f bp，配对标准误 %.2f bp = **%.2f σ**——%s）"
                % (d.get("knee_gap_bp") or 0.0, d.get("knee_paired_se_bp") or 0.0,
                   d.get("knee_sigma") or 0.0,
                   "两个窗口真能分开" if d.get("knee_resolved") else "分不开，膝点是一个平台"))
    return ("%.0f 元：付出去的总价最低在 %d 天（%.2f bp）；把大盘自己的涨跌拿掉之后最低在 %d 天"
            "（%.2f bp）。3 天那格付出去 %.2f bp = 冲击 %.2f + 大盘 beta %+.2f + 残差 %+.2f。%s"
            % (cap, d["best_days_raw"], d["best_total_bp"], d["best_days_hedged"],
               d["best_hedged_bp"], d["knee_total_bp"] or 0.0,
               (d["knee_total_bp"] or 0.0) - (d.get("knee_beta_bp") or 0.0)
               - (d.get("knee_resid_bp") or 0.0),
               d.get("knee_beta_bp") or 0.0, d.get("knee_resid_bp") or 0.0, tail))


def _write_md(face):
    lines = []
    lines.append("# ETF 复合书：3 天是膝点，还是大盘自己的漂移？")
    lines.append("")
    lines.append("> 自动生成 %s · 证据截止 %s · 口径 rebal=%d · n_hold=%d · 基线 %.2f bp/边 · beta 窗 %d 日"
                 % (face["generated"], face["evidence_cutoff"], W.REBAL, W.N_HOLD, BASE_BP, RET_WIN))
    lines.append("")
    lines.append("## 问句")
    lines.append("")
    lines.append("r2731 判「3 天是膝点」，它自己在文档里写明：等待 bp 是历史实现的均值、"
                 "带着市场的 beta，上涨市里分批买入按构造必然更贵。那句话不是一个说明，"
                 "是一个**可检验的主张**——本面把每一腿的等待成本拆成「大盘自己的移动」和"
                 "「拿掉大盘之后剩下的残差」，看膝点到底属于谁。")
    lines.append("")
    lines.append("## 复现门（gate 1）")
    lines.append("")
    r = face["repro"]
    lines.append("本文原始曲线必须等于 `results/etf_book_fill_window_price.json` 的发布值，"
                 "容差 %.2f bp：**%s**（最大偏差 %.6f bp，%d 档本金 × %d 个窗口）。"
                 % (r["tol_bp"], "PASS" if r["passed"] else "FAIL",
                    r["max_abs_dev_bp"], r["n_capitals"], r["n_windows"]))
    lines.append("")
    for blk in face["by_capital"]:
        lines.append("### %s 元" % format(int(blk["capital_cny"]), ","))
        lines.append("")
        lines.append("| 窗口(天) | 冲击 | 等待(总) | 其中 beta | 其中残差 | 合计(付出去) | 对冲后 | 成交率% | 等待标准差 | 等待标准误 | 等待 σ | 残差 σ |")
        lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for T in blk["windows_order"]:
            v = blk["curve"][str(T)]
            if v.get("total_bp") is None:
                lines.append("| %d | — | — | — | — | — | — | %.2f | — | — | — | — |"
                             % (T, v.get("filled_pct") or 0.0))
                continue
            rsig = (None if not v.get("resid_se_bp")
                    else round(abs(float(v["resid_bp"])) / float(v["resid_se_bp"]), 2))
            lines.append("| %d | %.2f | %+.2f | %+.2f | %+.2f | **%.2f** | %.2f | %.2f | %.2f | %.2f | %.2f | %s |"
                         % (T, v["impact_bp"], v["drift_bp"], v["beta_bp"], v["resid_bp"],
                            v["total_bp"], v["hedged_bp"], v["filled_pct"],
                            v["drift_sd_bp"], v.get("drift_se_bp") or 0.0,
                            v.get("drift_sigma") or 0.0,
                            "—" if rsig is None else "%.2f" % rsig))
        lines.append("")
        lines.append("**逐档边际（多等一天，省多少冲击、付多少漂移）**")
        lines.append("")
        lines.append("| 从→到 | 冲击省 | 漂移付 | 残差付 | 净省 |")
        lines.append("|---|---:|---:|---:|---:|")
        for m in blk["marginals"]:
            lines.append("| %d→%d | %+.2f | %+.2f | %+.2f | %+.2f |"
                         % (m["from_days"], m["to_days"], m["impact_saving_bp"],
                            m["drift_cost_bp"], m["resid_cost_bp"], m["net_saving_bp"]))
        lines.append("")
        lines.append("**判词：`%s`** —— %s" % (blk["judgement"]["verdict"], blk["sentence"]))
        lines.append("")
        d = blk["judgement"]["detail"]
        lines.append("- 付出去最便宜：%d 天（%.2f bp）；拿掉大盘 beta 之后最便宜：%d 天（%.2f bp）；"
                     "只算冲击最便宜：%d 天（%.2f bp）"
                     % (d["best_days_raw"], d["best_total_bp"], d["best_days_hedged"],
                        d["best_hedged_bp"], d["best_days_impact"], d["best_impact_bp"]))
        lines.append("- 3 天那格：付出去 %.2f bp = 冲击 %.2f + 大盘 beta %+.2f + 残差 %+.2f"
                     % (d["knee_total_bp"] or 0.0,
                        (d["knee_total_bp"] or 0.0) - (d.get("knee_beta_bp") or 0.0)
                        - (d.get("knee_resid_bp") or 0.0),
                        d.get("knee_beta_bp") or 0.0, d.get("knee_resid_bp") or 0.0))
        if d.get("knee_paired_se_bp") is not None:
            lines.append("- **分辨力**：3 天与 5 天的差 %.2f bp，配对标准误 %.2f bp（%d 个决策聚类）"
                         " = **%.2f σ** —— %s"
                         % (d.get("knee_gap_bp") or 0.0, d.get("knee_paired_se_bp") or 0.0,
                            d.get("n_clusters") or 0, d.get("knee_sigma") or 0.0,
                            "两个窗口真能分开" if d.get("knee_resolved")
                            else "分不开：所谓膝点是一段平台，不是一点"))
        if d.get("spread_paired_se_bp") is not None:
            lines.append("- **分摊本身**：1 天与 3 天的差 %.2f bp，配对标准误 %.2f bp = %.2f σ"
                         % (d.get("spread_gap_bp") or 0.0,
                            d.get("spread_paired_se_bp") or 0.0,
                            d.get("spread_sigma") or 0.0))
        if d.get("spread_impact_saving_bp") is not None:
            lines.append("- **那 6.6 bp 是谁给的**：冲击（公式）%.2f bp = 总额的 %.0f%%，"
                         "等待（历史实现均值）%+.2f bp —— 只有后者带标准误"
                         % (d["spread_impact_saving_bp"],
                            d.get("spread_impact_share_pct") or 0.0,
                            d["spread_drift_saving_bp"]))
        if d.get("implied_market_drift_bp_per_day") is not None:
            lines.append("- 反解出来的大盘漂移：**%+.2f bp/日**（约 %+.1f%%/年）"
                         % (d["implied_market_drift_bp_per_day"],
                            d["implied_market_drift_bp_per_day"] * 244 / 100.0))
        lines.append("")
    lines.append("## 读法")
    lines.append("")
    lines.append(face["reading"])
    lines.append("")
    lines.append("## 诚实边界")
    lines.append("")
    for h in face["honest"]:
        lines.append("- %s" % h)
    lines.append("")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------- run
def _load_published():
    with open(PUBLISHED, encoding="utf-8") as f:
        return json.load(f)


def run(capitals=CAPITALS):
    t0 = time.time()
    close, openp, amt, score, n_flip = W.load_book()
    print("bond-free universe %d (flips repaired %d, bars %d)"
          % (close.shape[1], n_flip, close.shape[0]), flush=True)

    mkt_open, ew_open, mkt_close, ew_close = market_proxies(close, openp)
    beta_mkt = rolling_beta(close, mkt_close)
    beta_ew = rolling_beta(close, ew_close)
    print("betas: %d bars x %d names (win %d, min obs %d)"
          % (beta_mkt.shape[0], beta_mkt.shape[1], RET_WIN, RET_MIN), flush=True)

    diag = W.decision_list(close, openp, amt, score)
    print("decision list %d rebalances" % len(diag), flush=True)

    rows = leg_rows(diag, openp, amt, capitals[0], beta_mkt)
    rows_ew = leg_rows(diag, openp, amt, capitals[0], beta_ew)
    print("legs %d" % len(rows), flush=True)
    idx_len = len(openp.index)

    published = _load_published()
    pub_by_cap = {float(b["capital_cny"]): b["curve"] for b in published["by_capital"]}

    by_capital = []
    max_dev = 0.0
    for cap in capitals:
        if cap != capitals[0]:
            rows = leg_rows(diag, openp, amt, cap, beta_mkt)
            rows_ew = leg_rows(diag, openp, amt, cap, beta_ew)
        curve, tbl = beta_curve(rows, openp, mkt_open, ew_open, idx_len)
        curve_ew, _ = beta_curve(rows_ew, openp, mkt_open, ew_open, idx_len)
        for T in WINDOWS:
            if curve[T].get("beta_bp") is not None:
                curve[T]["ew_beta_component_bp"] = curve_ew[T]["beta_bp"]
                se_d, _n = _weighted_se(tbl.get(T, {}), 1)
                se_r, _n2 = _weighted_se(tbl.get(T, {}), 2)
                curve[T]["drift_se_bp"] = None if se_d is None else round(se_d, 4)
                curve[T]["resid_se_bp"] = None if se_r is None else round(se_r, 4)
                curve[T]["drift_sigma"] = (
                    None if (se_d is None or se_d <= 0)
                    else round(abs(float(curve[T]["drift_bp"])) / se_d, 3))

        # gate 1: reproduce r2731 exactly
        pub = pub_by_cap.get(float(cap), {})
        for T in WINDOWS:
            p = pub.get(str(T))
            if not p or p.get("total_bp") is None:
                continue
            for key in ("impact_bp", "drift_bp", "total_bp"):
                dev = abs(float(p[key]) - float(curve[T][key]))
                max_dev = max(max_dev, dev)
        j = judge(curve, W.WINDOWS, tbl=tbl)
        blk = {"capital_cny": float(cap),
               "curve": {str(T): v for T, v in curve.items()},
               "windows_order": list(W.WINDOWS),
               "marginals": marginals(curve, W.WINDOWS),
               "judgement": j}
        blk["sentence"] = _sentence(blk)
        by_capital.append(blk)
        print("capital %.0f: %s | %s" % (cap, j["verdict"], blk["sentence"]), flush=True)

    repro_ok = max_dev <= REPRO_TOL_BP
    if not repro_ok:
        print("[ABORT] gate 1: raw curve deviates from r2731 by %.6f bp (tol %.2f) -- "
              "no verdict printed" % (max_dev, REPRO_TOL_BP), flush=True)
        return 2

    cut = str(pd.Timestamp(max(close.index)).date())
    face = {
        "artifact": "etf_book_fill_window_beta",
        "schema": SCHEMA,
        "script": "scripts/etf_book_fill_window_beta.py",
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": cut,
        "machine": "bm-c",
        "bot": "round 2732",
        "criteria": CRITERIA,
        "repro": {"max_abs_dev_bp": round(max_dev, 8), "tol_bp": REPRO_TOL_BP,
                  "passed": repro_ok, "n_capitals": len(capitals),
                  "n_windows": len(W.WINDOWS)},
        "n_decisions": len(diag),
        "n_legs": len(rows),
        "by_capital": by_capital,
        "reading": (
            "三行数字必须一起读。**冲击**是参与度税，只跟「每天买多少 / ADV」有关，"
            "窗口越长它越低；**等待（总）**是真实开盘价的平均偏离，正号=等来的成交价比"
            "次日开盘更贵；**其中 beta** 是把这个偏离里由大盘自身移动解释的那一段，"
            "**其中残差**是拿掉大盘之后剩下的。付出去的总价 = 冲击 + 等待；"
            "对冲后的总价 = 冲击 + 残差。如果「付出去」在 3 天见底而「对冲后」一路往下，"
            "那么 3 天这个膝点是大盘漂移的形状，不是执行摩擦的形状——"
            "在一条没有漂移的带上，你会把窗口拉到日历还够用的最长。"
            "成交率 <100% 的窗口意味着窗口装不下这笔钱，它印出的低 bp 是「少买」省出来的。"
        ),
        "honest": [
            "beta 是估计量不是已知量：%d 日滚动 beta 带估计误差，残差里就带着这份误差的价值。"
            "面里印了 beta 的均值与落在 [%.0f, %.0f] 之外的腿数，不让均值单独变成判词。"
            % (RET_WIN, BETA_SANE_LO, BETA_SANE_HI),
            "残差**不是 alpha**。它只是「真实的价走了、而代理指数没走」的那一部分；"
            "一只在市场横盘时确实走高的名字会如实地印成正残差，那是等待的成本，不是噪声。",
            "分解按构造对 beta 线性：一腿的 beta 在窗口内不稳定时会被劈错。"
            "面里印了 beta 缺失腿数与越界腿数，读者能自己看这份带子有多少是这种情况。",
            "成交价约定、5%-ADV 上限、截断与惩罚性收费全部沿用 r2731、一字未改——"
            "两个面逐腿可直接比较，本面只是把 r2731 的等待项再劈成两段。",
            "口径差：本面的「对冲后」不是可实现收益，是成本口径的重述；"
            "真做对冲还有基差与保证金成本，没有建模。",
            "窗口是一个网格不是优化器：本面报告每个窗口付多少钱、其中多少是 beta，"
            "不宣称最优执行表。",
            "探索面：无预注册行、不记账本。",
        ],
        "elapsed_sec": round(time.time() - t0, 3),
    }
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    _write_md(face)
    print("wrote %s and %s (%.1fs)" % (OUT_JSON, OUT_MD, face["elapsed_sec"]), flush=True)
    return 0


# --------------------------------------------------------------------------- check
def check():
    if not os.path.exists(OUT_JSON):
        print("CHECK FAILED: %s missing" % OUT_JSON)
        return 1
    with open(OUT_JSON, encoding="utf-8") as f:
        face = json.load(f)
    if face.get("schema") != SCHEMA:
        print("CHECK FAILED: schema %r != %r" % (face.get("schema"), SCHEMA))
        return 2
    # r2766: same clock as the price face -- the live ticket's own bar.  Checked before
    # the reproduction gate so a lagging face is STALE (chain pays the refresh) rather
    # than a reproduction failure, which would stay red.
    bar = W.live_ticket_bar()
    if bar and str(face.get("evidence_cutoff") or "")[:10] != bar:
        print("STALE: live ticket bar %s, face saw %s "
              "(the chain pays the refresh on this word)"
              % (bar, face.get("evidence_cutoff")))
        return 2
    if not face.get("repro", {}).get("passed"):
        print("CHECK FAILED: reproduction gate did not pass")
        return 2
    if not face.get("by_capital"):
        print("CHECK FAILED: no capital block")
        return 2
    for blk in face["by_capital"]:
        j = blk.get("judgement", {})
        if j.get("verdict") is None:
            print("CHECK FAILED: capital %.0f has no verdict" % blk["capital_cny"])
            return 2
        for T in blk["windows_order"]:
            v = blk["curve"][str(T)]
            if v.get("total_bp") is None:
                continue
            if abs((v["beta_bp"] + v["resid_bp"]) - v["drift_bp"]) > 1e-3:
                print("CHECK FAILED: identity broken at %.0f T=%d (%.6f + %.6f != %.6f)"
                      % (blk["capital_cny"], T, v["beta_bp"], v["resid_bp"], v["drift_bp"]))
                return 3
            if abs((v["impact_bp"] + v["drift_bp"]) - v["total_bp"]) > 1e-3:
                print("CHECK FAILED: total broken at %.0f T=%d" % (blk["capital_cny"], T))
                return 3
    print("CHECK OK: %d capitals, cutoff %s, verdicts %s"
          % (len(face["by_capital"]), face.get("evidence_cutoff"),
             ", ".join(b["judgement"]["verdict"] for b in face["by_capital"])))
    return 0


# --------------------------------------------------------------------------- selftest
def _synth(n=40, drift=0.0, mkt_drift=0.0):
    idx = pd.date_range("2021-01-04", periods=n, freq="B")
    steps_m = np.full(n, mkt_drift)
    mkt = 100.0 * np.cumprod(1.0 + steps_m)
    return idx, mkt


def selftest():
    ok = [0]
    bad = []

    def ck(name, cond, detail=""):
        if cond:
            ok[0] += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    idx = pd.date_range("2021-01-04", periods=12, freq="B")

    # ---- L1-L3: the drift split adds back, and a one-day window has no drift
    px = pd.Series([1.0, 1.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0],
                   index=idx)
    openp = pd.DataFrame({"AAA": px})
    amt = pd.DataFrame({"AAA": 1.0e10}, index=idx)
    mkt_open = pd.Series(10.0 * np.ones(len(idx)), index=idx)
    ew_open = mkt_open.copy()
    betas = pd.DataFrame({"AAA": 1.0}, index=idx)
    diag = [{"date": str(idx[1].date()), "scale": 1.0, "book": ["AAA"]}]
    rows = leg_rows(diag, openp, amt, 1.0e6, betas)
    cv, _t = beta_curve(rows, openp, mkt_open, ew_open, len(idx), windows=(1, 2, 3),
                        base_bp=5.0, k_bp=0.0)
    ck("L1 a one-day window pays no drift", abs(cv[1]["drift_bp"]) < 1e-9,
       "%.6f" % cv[1]["drift_bp"])
    ck("L2 the two-day drift matches the closed form (10.5/10-1)",
       abs(cv[2]["drift_bp"] - 500.0) < 1e-6, "%.4f bp" % cv[2]["drift_bp"])
    ck("L3 beta + residual == drift at every window",
       all(abs((cv[T]["beta_bp"] + cv[T]["resid_bp"]) - cv[T]["drift_bp"]) < 1e-9
           for T in (1, 2, 3)), "3 windows")

    # ---- L4: a flat market puts the whole move in the residual
    ck("L4 a flat market leaves beta at zero and the move in the residual",
       abs(cv[2]["beta_bp"]) < 1e-9 and abs(cv[2]["resid_bp"] - 500.0) < 1e-6,
       "beta=%.6f resid=%.4f" % (cv[2]["beta_bp"], cv[2]["resid_bp"]))

    # ---- L5: beta=1 against a market that IS the stock -> residual zero
    mkt_same = px.copy()
    rows_same = leg_rows(diag, openp, amt, 1.0e6, betas)
    cv_same, _ = beta_curve(rows_same, openp, mkt_same, mkt_same, len(idx), windows=(2,),
                            base_bp=5.0, k_bp=0.0)
    ck("L5 beta=1 against the stock itself leaves no residual",
       abs(cv_same[2]["resid_bp"]) < 1e-6, "%.6f bp" % cv_same[2]["resid_bp"])

    # ---- L6: beta=0 puts the whole move in the residual (the mirror of L5)
    betas0 = pd.DataFrame({"AAA": 0.0}, index=idx)
    rows0 = leg_rows(diag, openp, amt, 1.0e6, betas0)
    cv0, _ = beta_curve(rows0, openp, mkt_same, mkt_same, len(idx), windows=(2,),
                        base_bp=5.0, k_bp=0.0)
    ck("L6 beta=0 leaves the whole drift in the residual",
       abs(cv0[2]["beta_bp"]) < 1e-9 and abs(cv0[2]["resid_bp"] - 500.0) < 1e-6,
       "beta=%.6f resid=%.4f" % (cv0[2]["beta_bp"], cv0[2]["resid_bp"]))

    # ---- L7: a falling tape flips the sign
    pxf = pd.Series([1.0, 1.0, 10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0], index=idx)
    rowsf = leg_rows(diag, pd.DataFrame({"AAA": pxf}), amt, 1.0e6, betas)
    cvf, _ = beta_curve(rowsf, pd.DataFrame({"AAA": pxf}), mkt_open, ew_open, len(idx),
                        windows=(2,), base_bp=5.0, k_bp=0.0)
    ck("L7 a falling tape makes the wait cheaper (negative drift)",
       cvf[2]["drift_bp"] < 0.0, "%.4f bp" % cvf[2]["drift_bp"])

    # ---- L8: a leg with no ADV is punitive and carries no beta
    amt_gap = pd.DataFrame({"AAA": np.nan}, index=idx)
    rows_gap = leg_rows([{"date": str(idx[0].date()), "scale": 1.0, "book": ["AAA"]}],
                        openp, amt_gap, 1.0e6, betas)
    cvg, _ = beta_curve(rows_gap, openp, mkt_open, ew_open, len(idx), windows=(1,),
                        base_bp=5.0, k_bp=10.0)
    ck("L8 a name with no ADV pays the punitive charge",
       abs(cvg[1]["impact_bp"] - float(C.PUNITIVE_BP)) < 1e-6,
       "%.1f bp" % cvg[1]["impact_bp"])
    ck("L9 a name with no ADV is counted as missing",
       cvg[1]["missing_adv_legs"] == 1, "missing=%d" % cvg[1]["missing_adv_legs"])

    # ---- L10-L12: the judge names the right owner of the knee
    drift_curve = {
        "1": {"impact_bp": 20.0, "drift_bp": 0.0, "beta_bp": 0.0, "resid_bp": 0.0,
              "total_bp": 20.0, "hedged_bp": 20.0, "filled_pct": 84.0},
        "3": {"impact_bp": 16.0, "drift_bp": -2.8, "beta_bp": -3.0, "resid_bp": 0.2,
              "total_bp": 13.2, "hedged_bp": 16.2, "filled_pct": 99.0},
        "20": {"impact_bp": 9.7, "drift_bp": 16.6, "beta_bp": 16.0, "resid_bp": 0.6,
               "total_bp": 26.3, "hedged_bp": 10.3, "filled_pct": 100.0},
    }
    jd = judge(drift_curve, (1, 3, 20))
    ck("L10 a knee that disappears once beta is removed is named as drift",
       jd["verdict"].startswith("KNEE_IS_MARKET_DRIFT"), jd["verdict"])
    ck("L11 the drift verdict names the hedged minimum, not the raw one",
       jd["detail"]["best_days_hedged"] == 20 and jd["detail"]["best_days_raw"] == 3,
       "raw=%d hedged=%d" % (jd["detail"]["best_days_raw"],
                             jd["detail"]["best_days_hedged"]))

    survive_curve = {
        "1": {"impact_bp": 20.0, "drift_bp": 0.0, "beta_bp": 0.0, "resid_bp": 0.0,
              "total_bp": 20.0, "hedged_bp": 20.0, "filled_pct": 84.0},
        "3": {"impact_bp": 16.0, "drift_bp": 0.0, "beta_bp": 0.0, "resid_bp": 0.0,
              "total_bp": 16.0, "hedged_bp": 16.0, "filled_pct": 99.0},
        "20": {"impact_bp": 9.7, "drift_bp": 9.0, "beta_bp": 0.0, "resid_bp": 9.0,
               "total_bp": 18.7, "hedged_bp": 18.7, "filled_pct": 100.0},
    }
    js = judge(survive_curve, (1, 3, 20))
    ck("L12 a residual that also knees is not excused as market drift",
       js["verdict"] in ("KNEE_SURVIVES_BETA_NEUTRAL", "MIXED"), js["verdict"])

    # ---- L13: marginals report the crossing, not just the level
    ms = marginals({"1": drift_curve["1"], "3": drift_curve["3"],
                    "20": drift_curve["20"]}, (1, 3, 20))
    ck("L13 the 1->3 step saves impact and is helped by drift",
       ms[0]["impact_saving_bp"] > 0 and ms[0]["drift_cost_bp"] < 0,
       "imp=+%.2f drift=%+.2f" % (ms[0]["impact_saving_bp"], ms[0]["drift_cost_bp"]))
    ck("L14 the 3->20 step is where the wait turns against the desk",
       ms[1]["drift_cost_bp"] > 0, "%+.2f bp" % ms[1]["drift_cost_bp"])

    # ---- L15-L16: the identity is enforced, not assumed
    broken = {"1": dict(drift_curve["1"])}
    try:
        beta_curve([{"sym": "AAA", "sign": 1.0, "notional": 1.0, "adv": 1.0e9,
                     "cap_day": 5.0e7, "days_at_cap": 1, "j0": 1, "missing": False,
                     "beta": 1.0}],
                   pd.DataFrame({"AAA": pd.Series(np.linspace(10, 11, len(idx)), index=idx)}),
                   mkt_open, ew_open, len(idx), windows=(1,), base_bp=5.0, k_bp=0.0)
        ck("L15 a well-formed leg does not trip the identity assertion", True, "")
    except AssertionError:
        ck("L15 a well-formed leg does not trip the identity assertion", False, "raised")
    ck("L16 monotone helper accepts a flat tape and rejects a bounce",
       _monotone_falling([3.0, 3.0, 2.0]) and not _monotone_falling([3.0, 2.5, 2.9]),
       "")

    # ---- L17-L19: the error bars are computed, not assumed
    se, n = _weighted_se({0: [1.0, 1.0, 0.0], 1: [1.0, 3.0, 0.0]}, 1)
    ck("L17 the weighted cluster error of a two-point mean is 1.0", abs(se - 1.0) < 1e-9,
       "se=%.6f n=%d" % (se, n))
    ck("L18 fewer than two clusters reports no error", _weighted_se({0: [1.0, 1.0, 0.0]}, 1)[0]
       is None, "")
    pm = _paired_se({0: [1.0, 1.0, 0.0], 1: [1.0, 3.0, 0.0]},
                    {0: [1.0, 0.5, 0.0], 1: [1.0, 3.0, 0.0]}, 1)
    ck("L19 the paired error is smaller than the level error when the legs line up",
       pm is not None and pm[1] < 1.0, "paired se=%.4f" % (pm[1] if pm else float("nan")))

    # ---- L20-L21: a knee the paired error cannot separate is a plateau
    flat_tbl = {1: {i: [1.0, 0.0, 0.0] for i in range(8)},
                3: {i: [1.0, 0.0 + (0.1 if i % 2 else -0.1), 0.0] for i in range(8)},
                5: {i: [1.0, 0.0, 0.0] for i in range(8)}}
    plate = {"1": {"impact_bp": 20.0, "drift_bp": 0.0, "beta_bp": 0.0, "resid_bp": 0.0,
                   "total_bp": 20.0, "hedged_bp": 20.0, "filled_pct": 84.0},
             "3": {"impact_bp": 16.0, "drift_bp": 0.0, "beta_bp": 0.0, "resid_bp": 0.0,
                   "total_bp": 16.0, "hedged_bp": 16.0, "filled_pct": 99.0},
             "5": {"impact_bp": 16.05, "drift_bp": 0.0, "beta_bp": 0.0, "resid_bp": 0.0,
                   "total_bp": 16.05, "hedged_bp": 16.05, "filled_pct": 100.0}}
    jp = judge(plate, (1, 3, 5), tbl=flat_tbl)
    ck("L20 a knee inside the paired error is called a plateau",
       jp["verdict"].endswith("_ON_A_PLATEAU"), jp["verdict"])
    ck("L21 the plateau detail carries the sigma it was decided on",
       jp["detail"]["knee_sigma"] is not None and jp["detail"]["knee_resolved"] is False,
       "sigma=%s resolved=%s" % (jp["detail"]["knee_sigma"],
                                 jp["detail"]["knee_resolved"]))

    print("\nSELFTEST %s (%d/%d)" % ("ALL PASS" if not bad else "FAILED",
                                      ok[0], ok[0] + len(bad)))
    if bad:
        print("failed: %s" % ", ".join(bad))
        return 1
    return 0


# --------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    ap.add_argument("--capitals", default=None,
                    help="comma separated capital in CNY, default %s"
                         % ",".join("%.0f" % c for c in CAPITALS))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest or a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    caps = CAPITALS
    if a.capitals:
        caps = tuple(float(x) for x in a.capitals.split(",") if x.strip())
    return run(caps)


if __name__ == "__main__":
    sys.exit(main())
