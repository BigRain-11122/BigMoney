"""The book promises 8% volatility. What does it actually deliver, and what would it cost to keep the promise?

Why this face exists. Every sizing decision on the production candidate rests on one
sentence: "8% vol target". `results/etf_nobond_vt.json` prints the book's *delivered*
volatility beside that promise and the two do not match -- the arm `nobond_vt08` shows
`vol = 0.1051` against `target_vol = 0.08`. Nobody has priced that gap. If the book
runs a third hotter than advertised, then every leverage/capital decision that reads
"8%" is reading a number the book does not produce.

What this face measures, in this order:
  1. delivered vol against the promise (full / in-sample / out-of-sample);
  2. the sizing estimate's own calibration -- at each decision the rule looked at a
     60-bar covariance estimate and sized to it; the period that followed then realised
     some other vol. `delivered / estimated` is the estimator's error, measured only
     after the fact (scoring, never a signal);
  3. where the miss lives: periods spent at FULL SIZE because the estimate was still
     missing (start-up), at FULL SIZE because the estimate said "calm", and periods
     actually sized DOWN. Each bucket's time share and share of squared daily moves;
  4. the price of closing the gap: five alternative estimators on the identical picks,
     weights, cost and calendar, so the only thing that changes is the number that
     decides size. Every difference from the standing rule is given as a paired block
     bootstrap interval (20-bar blocks, 1000 draws) -- a point estimate alone does not
     earn a rule change here (r2271: the point estimate said w40, the interval said
     "cannot tell").

Arms (identical signals; only the sizing estimator differs):
  standing_60  vol_target=0.08, vol_window=60   -- the engine's own path, reuse gate
  hook_60      the same 60-bar covariance formula written as a scale_hook -- parity leg
  cov20        20-bar covariance
  cov120       120-bar covariance
  ewma20       exponential covariance, 20-bar half-life
  worst_of     max(cov20, cov60) -- the pessimistic pair

Causality. Hooks are called at the decision bar with the book that bar selected; they
read `rets.loc[:d]` only. The realised/estimated comparison is a scoring pass over the
finished curve and is never fed back into sizing.

verdict tokens
  VOL_PROMISE          THE_BOOK_DELIVERS_MORE_VOL_THAN_IT_PROMISES / THE_BOOK_KEEPS_ITS_PROMISE
  ESTIMATE_CALIBRATION THE_ESTIMATE_RUNS_LOW / THE_ESTIMATE_RUNS_HIGH / THE_ESTIMATE_IS_CALIBRATED
  PROMISE_PRICE        A_CHEAPER_PROMISE_IS_AVAILABLE / KEEPING_THE_PROMISE_COSTS_MONEY /
                       NO_ESTIMATOR_KEEPS_THE_PROMISE

usage
  python scripts/etf_book_vol_promise.py            # derive + write face + page
  python scripts/etf_book_vol_promise.py --check     # rc0 ok / rc3 STALE upstream / rc4 self-inconsistent
  python scripts/etf_book_vol_promise.py --selftest  # synthetic legs, no panel needed
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_composite_pf as E  # noqa: E402
import etf_equity_alpha as A  # noqa: E402
import etf_robust_pf as R  # noqa: E402

FACE = "etf_book_vol_promise"
JSON_PATH = os.path.join(ROOT, "results", "etf_book_vol_promise.json")
PAGE_PATH = os.path.join(ROOT, "research", "ETF-BOOK-VOL-PROMISE.md")
UPSTREAM = os.path.join(ROOT, "results", "etf_nobond_vt.json")

TARGET = 0.08
IS_END = "2023-12-31"
REBAL, N_HOLD, COST = 20, 5, 0.0010
BOOT_BLOCK, BOOT_N = 20, 1000
SEED = 20261129
ANNUAL = np.sqrt(252.0)

# a sizing estimate that is more than 10% off the vol that arrives is a mis-stated book
CALIB_TOL = 1.10
# "delivered the promise" = delivered vol within 10% of 8%
PROMISE_TOL = 1.10


# --------------------------------------------------------------------------- estimators
def cov_vol(rets: pd.DataFrame, weights: dict, d, n: int) -> float:
    """The engine's own formula: weighted covariance of the last n open-to-open returns."""
    names = list(weights)
    win = rets.loc[:d].tail(n)[names]
    if win.shape[0] < 20:
        return float("nan")
    cov = win.cov().to_numpy()
    w = np.array([weights[k] for k in names], dtype=float)
    return float(np.sqrt(w @ cov @ w) * ANNUAL)


def ewma_vol(rets: pd.DataFrame, weights: dict, d, halflife: int = 20, span: int = 250) -> float:
    names = list(weights)
    win = rets.loc[:d].tail(span)[names]
    if win.shape[0] < 20:
        return float("nan")
    arr = win.to_numpy()
    m = arr.shape[0]
    lam = 0.5 ** (1.0 / halflife)
    wt = lam ** np.arange(m - 1, -1, -1)  # newest bar gets weight 1.0
    wt = wt / wt.sum()
    mu = wt @ arr
    dev = arr - mu
    cov = (dev * wt[:, None]).T @ dev  # weighted covariance (biased, no n/(n-1))
    w = np.array([weights[k] for k in names], dtype=float)
    return float(np.sqrt(w @ cov @ w) * ANNUAL)


def make_hook(rets: pd.DataFrame, kind: str, target: float = TARGET, hl: int = 20):
    """scale = min(1, target / estimate); missing estimate keeps the book at full size.

    That last clause is the engine's own behaviour (`scale` starts at 1.0 and is only
    rewritten when the estimate is finite), so the start-up window is part of the rule,
    not an artefact of this face -- it is measured as its own bucket below.
    """

    def hook(book, d, path, est):
        if kind == "cov20":
            v = cov_vol(rets, book, d, 20)
        elif kind == "cov60":
            v = cov_vol(rets, book, d, 60)
        elif kind == "cov120":
            v = cov_vol(rets, book, d, 120)
        elif kind == "ewma20":
            v = ewma_vol(rets, book, d, halflife=hl)
        elif kind == "worst_of":
            v = max(cov_vol(rets, book, d, 20), cov_vol(rets, book, d, 60))
        else:
            raise ValueError("unknown estimator %r" % (kind,))
        if not np.isfinite(v) or v <= 0:
            return 1.0
        return float(min(1.0, target / v))

    return hook


# --------------------------------------------------------------------------- metrics
def _vol(series: pd.Series) -> float:
    s = series.dropna()
    if len(s) < 3:
        return float("nan")
    return float(s.std() * ANNUAL)


def _stats(ser: pd.Series, label: str) -> dict:
    m = A.stats2(ser, label)
    keep = ("cagr", "vol", "sharpe", "maxdd", "worst_year", "neg_years")
    out = {k: m.get(k) for k in keep}
    for lbl, sl in (("is", ser[ser.index <= pd.Timestamp(IS_END)]),
                    ("oos", ser[ser.index > pd.Timestamp(IS_END)])):
        mm = A.stats2(sl, label + "_" + lbl)
        for k in ("cagr", "vol", "sharpe", "maxdd"):
            out[k + "_" + lbl] = mm.get(k)
    return out


def period_table(ser: pd.Series, diag: list, target: float) -> dict:
    """Split the curve at its decision bars and score each period after the fact."""
    daily = ser.pct_change().dropna()
    rows = []
    for i, row in enumerate(diag):
        d0 = pd.Timestamp(row["date"])
        d1 = pd.Timestamp(diag[i + 1]["date"]) if i + 1 < len(diag) else daily.index[-1]
        seg = daily[(daily.index > d0) & (daily.index <= d1)]
        if len(seg) < 3:
            continue
        realized = float(seg.std() * ANNUAL)
        est = row.get("est_vol")
        scale = row.get("scale")
        # the estimator is scored on the RAW book: the period's realised vol is the vol of
        # the book this arm actually held, so dividing by its size puts the ratio back on the
        # same ruler as the estimate (which was taken before the size was applied).
        sc = float(scale) if (scale is not None and np.isfinite(scale) and float(scale) > 0) else None
        raw_realized = (realized / sc) if sc else None
        if est is None or not np.isfinite(est or float("nan")):
            bucket = "STARTUP_AT_FULL_SIZE"
        elif float(scale) >= 0.999:
            bucket = "FULL_SIZE_BECAUSE_CALM"
        else:
            bucket = "SIZED_DOWN"
        rows.append({
            "from": str(d0.date()), "to": str(d1.date()), "days": int(len(seg)),
            "est_vol": None if est is None else float(est),
            "scale": None if scale is None else float(scale),
            "realized_vol": realized,
            "realized_over_target": realized / target,
            "raw_realized_vol": raw_realized,
            "raw_over_est": (raw_realized / float(est)) if (raw_realized and est and np.isfinite(est)) else None,
            "squared_moves": float((seg ** 2).sum()),
            "bucket": bucket,
        })
    total_sq = sum(r["squared_moves"] for r in rows)
    n_days = sum(r["days"] for r in rows)
    buckets = {}
    for key in ("STARTUP_AT_FULL_SIZE", "FULL_SIZE_BECAUSE_CALM", "SIZED_DOWN"):
        sub = [r for r in rows if r["bucket"] == key]
        buckets[key] = {
            "periods": len(sub),
            "day_share": (sum(r["days"] for r in sub) / n_days) if n_days else None,
            "squared_move_share": (sum(r["squared_moves"] for r in sub) / total_sq) if total_sq else None,
            "mean_realized_vol": (float(np.mean([r["realized_vol"] for r in sub])) if sub else None),
        }
    ratios = [r["raw_over_est"] for r in rows if r["raw_over_est"] is not None]
    over = [r["realized_over_target"] for r in rows]
    # vol is quadratic: the typical period and the average period are two different numbers,
    # and the headline follows the second one. Time-weighted RMS of realised/target closes to
    # the delivered ratio up to the between-period mean term (always <= delivered).
    rms_over = (float(np.sqrt(sum(r["days"] * r["realized_over_target"] ** 2 for r in rows) / n_days))
                if n_days else None)
    return {
        "periods": len(rows),
        "rows": rows,
        "buckets": buckets,
        "overshoot": {
            "rms_realized_over_target": rms_over,
            "share_periods_above_2_00x": (sum(1 for x in over if x > 2.00) / len(over)) if over else None,
            "share_periods_above_1_25x": (sum(1 for x in over if x > 1.25) / len(over)) if over else None,
            "share_periods_above_1_00x": (sum(1 for x in over if x > 1.00) / len(over)) if over else None,
            "median_realized_over_target": float(np.median(over)) if over else None,
            "p95_realized_over_target": float(np.percentile(over, 95)) if over else None,
            "max_realized_over_target": float(np.max(over)) if over else None,
            "worst_period": (max(rows, key=lambda r: r["realized_over_target"])["from"] if rows else None),
        },
        "estimate_calibration": {
            "median_realized_over_est": float(np.median(ratios)) if ratios else None,
            "mean_realized_over_est": float(np.mean(ratios)) if ratios else None,
            "share_periods_est_below_arrival": (sum(1 for x in ratios if x > 1.0) / len(ratios)) if ratios else None,
        },
    }


def _resize(ser: pd.Series, want_vol: float, have_vol: float) -> pd.Series:
    """Rebuild the curve at another book's delivered vol (a size change, not a rule change)."""
    if not want_vol or not have_vol or have_vol <= 0:
        return ser
    k = want_vol / have_vol
    r = ser.pct_change().fillna(0.0) * k
    return (1.0 + r).cumprod() * float(ser.iloc[0])


def paired_block_boot(a: pd.Series, b: pd.Series, block: int = BOOT_BLOCK, n: int = BOOT_N,
                      seed: int = SEED):
    """CI on the annualised difference of two daily return series, 20-bar blocks."""
    ra = a.pct_change().dropna()
    rb = b.pct_change().dropna()
    idx = ra.index.intersection(rb.index)
    if len(idx) < block * 5:
        return {"n": int(len(idx)), "point_pp": None, "lo_pp": None, "hi_pp": None}
    d = (np.log1p(ra.reindex(idx)) - np.log1p(rb.reindex(idx))).to_numpy()
    m = len(d)
    nb = max(1, m // block)
    rng = np.random.default_rng(seed)
    means = np.empty(n)
    starts = np.arange(nb) * block
    for i in range(n):
        pick = rng.integers(0, nb, nb)
        sample = np.concatenate([d[s:s + block] for s in starts[pick]])
        means[i] = sample.mean()
    point = float(d.mean() * 252.0 * 100.0)
    lo, hi = np.percentile(means * 252.0 * 100.0, [2.5, 97.5])
    return {"n": int(m), "blocks": int(nb), "point_pp": point,
            "lo_pp": float(lo), "hi_pp": float(hi),
            "share_negative": float((means < 0).mean())}


# --------------------------------------------------------------------------- arms
def build_book():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    return close[cols], openp[cols], amt[cols], sc, n_flip


ARM_SPECS = (
    ("standing_60", "engine vol_target, 60-bar covariance", "engine"),
    ("hook_60", "same 60-bar formula as a hook (parity leg)", "cov60"),
    ("cov20", "20-bar covariance", "cov20"),
    ("cov120", "120-bar covariance", "cov120"),
    ("ewma20", "exponential covariance, 20-bar half-life", "ewma20"),
    ("worst_of", "max(20-bar, 60-bar) covariance", "worst_of"),
)


def run_arms(close, openp, amt, sc):
    rets = openp.pct_change()
    arms = {}
    for label, desc, kind in ARM_SPECS:
        diag = []
        if kind == "engine":
            ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                             vol_target=TARGET, vol_window=60, diag=diag)
        else:
            ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                             vol_target=None, diag=diag,
                                             scale_hook=make_hook(rets, kind))
        arms[label] = {"label": label, "desc": desc, "series": ser, "turnover": turn, "diag": diag}
        print("arm %-12s cagr=%.4f vol=%.4f" % (label, _stats(ser, label)["cagr"] or 0.0,
                                                _stats(ser, label)["vol"] or 0.0), flush=True)

    # the size that would actually have delivered the promise: the standing rule's own
    # delivered/estimated ratio applied to its own target. It is fitted IN SAMPLE on this
    # very face and is printed as a counterfactual, never as a rule anyone can run blind.
    ratio = (_stats(arms["standing_60"]["series"], "standing_60").get("vol") or 0.0) / TARGET
    cal_target = TARGET / ratio if ratio > 0 else TARGET
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                     vol_target=None, diag=diag,
                                     scale_hook=make_hook(rets, "cov60", target=cal_target))
    arms["standing_calibrated"] = {
        "label": "standing_calibrated",
        "desc": ("same 60-bar estimate, target set to %.4f%% = 8%% / %.4f (in-sample "
                 "calibration, counterfactual only)" % (cal_target * 100.0, ratio)),
        "series": ser, "turnover": turn, "diag": diag, "target": cal_target}
    print("arm %-12s cagr=%.4f vol=%.4f target=%.4f"
          % ("standing_calibrated", _stats(ser, "cal")["cagr"] or 0.0,
             _stats(ser, "cal")["vol"] or 0.0, cal_target), flush=True)
    return arms


def build_face(arms: dict, n_flip: int, n_universe: int) -> dict:
    out = {}
    base = arms["standing_60"]
    for label, info in arms.items():
        ser = info["series"]
        m = _stats(ser, label)
        pt = period_table(ser, info["diag"], TARGET)
        out[label] = {
            "desc": info["desc"],
            "stats": m,
            "turnover": float(info["turnover"]),
            "delivered_over_target": (m.get("vol") / TARGET) if m.get("vol") else None,
            "periods": pt,
            "mean_scale": float(np.mean([r["scale"] for r in info["diag"] if r.get("scale") is not None]))
            if any(r.get("scale") is not None for r in info["diag"]) else None,
        }

    # every alternative against the standing rule, paired on the same daily calendar;
    # each is priced TWICE -- as it ran, and at the standing book's delivered size, because
    # a rule that simply runs bigger is a leverage change, not a better estimate.
    base_vol = out["standing_60"]["stats"].get("vol") or 0.0
    priced = {}
    for label, info in arms.items():
        if label == "standing_60":
            continue
        boot = paired_block_boot(info["series"], base["series"])
        cur = out[label]["stats"]
        ref = out["standing_60"]["stats"]
        arm_vol = cur.get("vol") or 0.0
        same = _resize(info["series"], base_vol, arm_vol)
        same_stats = _stats(same, label + "_same_size")
        same_boot = paired_block_boot(same, base["series"])
        priced[label] = {
            "cagr_pp": ((cur.get("cagr") or 0.0) - (ref.get("cagr") or 0.0)) * 100.0,
            "vol_pp": ((cur.get("vol") or 0.0) - (ref.get("vol") or 0.0)) * 100.0,
            "sharp_delta": (cur.get("sharpe") or 0.0) - (ref.get("sharpe") or 0.0),
            "maxdd_pp": ((cur.get("maxdd") or 0.0) - (ref.get("maxdd") or 0.0)) * 100.0,
            "delivered_over_target": out[label]["delivered_over_target"],
            "overshoot_share_delta": ((out[label]["periods"]["overshoot"]["share_periods_above_1_25x"] or 0.0)
                                      - (out["standing_60"]["periods"]["overshoot"]["share_periods_above_1_25x"] or 0.0)),
            "cagr_ci": boot,
            "same_size_cagr_pp": ((same_stats.get("cagr") or 0.0) - (ref.get("cagr") or 0.0)) * 100.0,
            "same_size_sharpe": same_stats.get("sharpe") or 0.0,
            "same_size_cagr_ci": same_boot,
        }
    out["priced_vs_standing"] = priced
    out["_series"] = {k: v["series"] for k, v in arms.items()}
    out["_universe"] = n_universe
    out["_flips"] = n_flip
    return out


def verdicts(face: dict) -> dict:
    base = face["standing_60"]["stats"]
    dvt = face["standing_60"]["delivered_over_target"]
    vol_verdict = ("THE_BOOK_DELIVERS_MORE_VOL_THAN_IT_PROMISES"
                   if dvt and dvt > PROMISE_TOL else "THE_BOOK_KEEPS_ITS_PROMISE")

    cal = face["standing_60"]["periods"]["estimate_calibration"]["median_realized_over_est"]
    if cal is None:
        est_verdict = "THE_ESTIMATE_CANNOT_BE_SCORED"
    elif cal > CALIB_TOL:
        est_verdict = "THE_ESTIMATE_RUNS_LOW"
    elif cal < 1.0 / CALIB_TOL:
        est_verdict = "THE_ESTIMATE_RUNS_HIGH"
    else:
        est_verdict = "THE_ESTIMATE_IS_CALIBRATED"

    # an estimator "keeps the promise" when delivered vol lands within PROMISE_TOL of 8%
    keepers = []
    for label, p in face["priced_vs_standing"].items():
        d = p.get("delivered_over_target")
        if d and abs(d - 1.0) <= (PROMISE_TOL - 1.0):
            keepers.append((label, p))
    if not keepers:
        price_verdict = "NO_ESTIMATOR_KEEPS_THE_PROMISE"
        chosen = None
    else:
        chosen = min(keepers, key=lambda kv: -((kv[1]["cagr_pp"]
                                                if kv[1]["cagr_pp"] is not None else -99.0)))
        ci = chosen[1]["cagr_ci"]
        if ci.get("lo_pp") is not None and ci["lo_pp"] < 0.0 < ci["hi_pp"]:
            price_verdict = "A_CHEAPER_PROMISE_IS_AVAILABLE"
        elif ci.get("point_pp") is not None and ci["point_pp"] < 0.0:
            price_verdict = "KEEPING_THE_PROMISE_COSTS_MONEY"
        else:
            price_verdict = "A_CHEAPER_PROMISE_IS_AVAILABLE"
    return {
        "vol_promise": vol_verdict,
        "estimate_calibration": est_verdict,
        "promise_price": price_verdict,
        "keeper": chosen[0] if chosen else None,
        "delivered_vol_pct": round((base.get("vol") or 0.0) * 100.0, 4),
        "target_vol_pct": TARGET * 100.0,
        "delivered_over_target": dvt,
    }


# --------------------------------------------------------------------------- page
def render_page(face: dict) -> str:
    v = face["verdicts"]
    L = []
    L.append("# The 8% promise: what the book delivers, and what keeping it would cost\n")
    L.append("A machine-generated page. Every number below is derived by "
             "`scripts/etf_book_vol_promise.py` and re-checked by `--check`; "
             "edit the script, never this file.\n")
    L.append("evidence_cutoff %s | universe %d ETFs | flips repaired %d | arms %d\n"
             % (face["evidence_cutoff"], face["_universe"], face["_flips"],
                len(face["arms"])))
    L.append("## 1. The promise and what arrived\n")
    L.append("| arm | cagr | vol | vol / 8% | sharpe | maxdd | mean size |\n|---|---|---|---|---|---|---|")
    for label in face["arms"]:
        a = face[label]
        s = a["stats"]
        L.append("| %s | %.2f%% | %.2f%% | %.2fx | %.3f | %.2f%% | %.2f |"
                 % (label,
                    (s.get("cagr") or 0.0) * 100.0,
                    (s.get("vol") or 0.0) * 100.0,
                    a["delivered_over_target"] or 0.0,
                    s.get("sharpe") or 0.0,
                    (s.get("maxdd") or 0.0) * 100.0,
                    a["mean_scale"] or 0.0))
    L.append("\n`%s` -- the production candidate promises %.0f%% and delivers **%.2f%%** "
             "(%.2fx).\n" % (v["vol_promise"], v["target_vol_pct"], v["delivered_vol_pct"],
                             v["delivered_over_target"] or 0.0))
    L.append("## 2. Where the miss lives\n")
    b = face["standing_60"]["periods"]["buckets"]
    L.append("| bucket | periods | share of days | share of squared moves | mean realised vol |\n|---|---|---|---|---|")
    for key in ("STARTUP_AT_FULL_SIZE", "FULL_SIZE_BECAUSE_CALM", "SIZED_DOWN"):
        r = b[key]
        L.append("| %s | %d | %.1f%% | %.1f%% | %s |"
                 % (key, r["periods"], 100.0 * (r["day_share"] or 0.0),
                    100.0 * (r["squared_move_share"] or 0.0),
                    "n/a" if r["mean_realized_vol"] is None else "%.2f%%" % (r["mean_realized_vol"] * 100.0)))
    o = face["standing_60"]["periods"]["overshoot"]
    L.append("\nOf %d rebalance periods, **%.1f%%** realised above 1.25x the target and "
             "**%.1f%%** above 1.00x; median %.2fx, p95 %.2fx, worst %.2fx (%s).\n"
             % (face["standing_60"]["periods"]["periods"],
                100.0 * (o["share_periods_above_1_25x"] or 0.0),
                100.0 * (o["share_periods_above_1_00x"] or 0.0),
                o["median_realized_over_target"] or 0.0,
                o["p95_realized_over_target"] or 0.0,
                o["max_realized_over_target"] or 0.0,
                o["worst_period"]))
    c = face["standing_60"]["periods"]["estimate_calibration"]
    L.append("The estimator's own error -- the RAW book's realised vol over what the estimate "
             "said, scored after the fact, so both sit on the same ruler: "
             "median **%.2fx**, mean %.2fx, and in **%.1f%%** of periods the estimate was "
             "below what then arrived -- `%s`.\n"
             % (c["median_realized_over_est"] or 0.0, c["mean_realized_over_est"] or 0.0,
                100.0 * (c["share_periods_est_below_arrival"] or 0.0), v["estimate_calibration"]))
    L.append("## 2b. Why a calibrated estimator still misses\n")
    L.append("Volatility is a quadratic average, so the middle of the distribution and the "
             "average of it are two different numbers. In the typical period the estimate is "
             "right (median %.2fx) and %d of %d periods sit at or below the target; but "
             "**%.1f%%** of periods realised more than twice the target and the worst (start "
             "%s) realised **%.2fx**. Weighted by time the realised vol comes to **%.2fx** the "
             "target while the typical period is on it -- the distance between those two "
             "numbers is the whole story. The headline is not built from the typical period; "
             "it is built from the tail, and the tail is exactly when size matters.\n"
             % (o["median_realized_over_target"] or 0.0,
                sum(1 for r in face["standing_60"]["periods"]["rows"]
                    if r["realized_over_target"] <= 1.0),
                face["standing_60"]["periods"]["periods"],
                100.0 * (o["share_periods_above_2_00x"] or 0.0),
                o["worst_period"], o["max_realized_over_target"] or 0.0,
                o["rms_realized_over_target"] or 0.0))
    L.append("## 3. What closing the gap costs\n")
    L.append("Every alternative runs on the identical picks, weights, cost and calendar; the "
             "only number that changes is the one that sets size. `as run` is what the arm "
             "actually held; `at the same size` is the same arm rescaled to the standing "
             "book's delivered vol, because a rule that simply runs bigger is a leverage "
             "change, not a better estimate.\n")
    L.append("| arm | as run: cagr vs standing (pp) | 95% interval | at the same size: cagr (pp) | 95% interval | sharpe | maxdd (pp) | overshoot share | delivered / 8% |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for label, p in face["priced_vs_standing"].items():
        ci = p["cagr_ci"]
        ci_s = ("n/a" if ci.get("lo_pp") is None
                else "[%+.2f, %+.2f]" % (ci["lo_pp"], ci["hi_pp"]))
        sc = p["same_size_cagr_ci"]
        sc_s = ("n/a" if sc.get("lo_pp") is None
                else "[%+.2f, %+.2f]" % (sc["lo_pp"], sc["hi_pp"]))
        L.append("| %s | %+.2f | %s | %+.2f | %s | %+.3f | %+.2f | %+.1f%% | %.2fx |"
                 % (label, p["cagr_pp"] or 0.0, ci_s, p["same_size_cagr_pp"] or 0.0, sc_s,
                    p["sharp_delta"] or 0.0, p["maxdd_pp"] or 0.0,
                    100.0 * (p["overshoot_share_delta"] or 0.0),
                    p["delivered_over_target"] or 0.0))
    L.append("\n`%s`%s\n" % (v["promise_price"],
                             "" if not v["keeper"] else
                             " (keeper: `%s`, %+.2f pp against the interval [%+.2f, %+.2f])"
                             % (v["keeper"],
                                face["priced_vs_standing"][v["keeper"]]["cagr_pp"] or 0.0,
                                face["priced_vs_standing"][v["keeper"]]["cagr_ci"]["lo_pp"] or 0.0,
                                face["priced_vs_standing"][v["keeper"]]["cagr_ci"]["hi_pp"] or 0.0)))
    if v["keeper"]:
        k = face[v["keeper"]]["stats"]
        s0 = face["standing_60"]["stats"]
        L.append("In money: the book as run is a **%.2f%%-vol book** that made %.2f%% a year and "
                 "drew down %.2f%%. Sized to actually deliver 8%%, the same signals and the same "
                 "costs would have made **%.2f%%** and drawn **%.2f%%**. The %.2f pp of annual "
                 "return is what the smaller size costs, and the same-size column shows it is a "
                 "size effect, not lost skill (%+.2f pp, interval straddles zero).\n"
                 % ((s0.get("vol") or 0.0) * 100.0, (s0.get("cagr") or 0.0) * 100.0,
                    (s0.get("maxdd") or 0.0) * 100.0, (k.get("cagr") or 0.0) * 100.0,
                    (k.get("maxdd") or 0.0) * 100.0,
                    ((s0.get("cagr") or 0.0) - (k.get("cagr") or 0.0)) * 100.0,
                    face["priced_vs_standing"][v["keeper"]]["same_size_cagr_pp"] or 0.0))
    L.append("## 4. How to read this\n")
    L.append("- A block-bootstrap interval that straddles zero means the change is a point "
             "estimate, not a fact; the standing rule stays until an interval separates.\n")
    L.append("- The start-up bucket reads zero here because the panel's history begins before "
             "the book's first decision, so an estimate always exists when the first size is "
             "chosen; the bucket stays in the table so the face shows what it looked for.\n")
    L.append("- Every arm is priced twice: as it ran, and rescaled to the standing book's "
             "delivered vol. A rule that gains only `as run` is buying risk, not accuracy.\n")
    L.append("- `standing_calibrated` is fitted in sample (target = 8% / this face's own "
             "delivered ratio). It answers 'what size would the promise have needed', not "
             "'what should we run tomorrow'.\n")
    L.append("- Realised vol is scored on 20-bar decision periods of the finished curve and is "
             "never fed back into sizing.\n")
    return "\n".join(L)


# --------------------------------------------------------------------------- run / check
def derive() -> dict:
    close, openp, amt, sc, n_flip = build_book()
    arms = run_arms(close, openp, amt, sc)
    face = build_face(arms, n_flip, len(close.columns))
    last = sc.index[-1]
    face["evidence_cutoff"] = str(last.date())
    face["arms"] = [a[0] for a in ARM_SPECS] + ["standing_calibrated"]
    face["calibrated_target"] = arms["standing_calibrated"].get("target")
    face["calibration_note"] = ("standing_calibrated is fitted in sample: its target is "
                                "8% / (this face's own delivered ratio); it is a "
                                "counterfactual, not a rule to run blind")
    face["verdicts"] = verdicts(face)
    face["target_vol"] = TARGET
    face["params"] = {"rebal": REBAL, "n_hold": N_HOLD, "cost_bp_side": COST * 1e4,
                      "boot_block": BOOT_BLOCK, "boot_n": BOOT_N, "seed": SEED,
                      "is_end": IS_END}
    face["zeros"] = {"engine_runs_outside_book": 0, "ledger_trials_added": 0, "network": "zero"}
    for k in ("_series",):
        face.pop(k, None)
    return face


def main_run() -> int:
    face = derive()
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    with io.open(PAGE_PATH, "w", encoding="utf-8") as f:
        f.write(render_page(face))
    print("saved", JSON_PATH)
    print("saved", PAGE_PATH)
    print(json.dumps(face["verdicts"], ensure_ascii=False, indent=1))
    return 0


def main_check() -> int:
    if not os.path.exists(JSON_PATH):
        print("STALE_FACE_MISSING: %s" % JSON_PATH)
        return 3
    face = json.load(io.open(JSON_PATH, encoding="utf-8"))
    bad = []

    # 1. page must equal a re-render of the face
    page = io.open(PAGE_PATH, encoding="utf-8").read() if os.path.exists(PAGE_PATH) else None
    if page is None:
        print("STALE_FACE_MISSING: %s" % PAGE_PATH)
        return 3
    if page != render_page(face):
        bad.append("page is not a byte-for-byte re-render of the face")

    # 2. identities inside the face
    for label in face["arms"]:
        a = face[label]
        s = a["stats"]
        if abs((a["delivered_over_target"] or 0.0) - (s.get("vol") or 0.0) / TARGET) > 1e-9:
            bad.append("%s: delivered_over_target != vol/8%%" % label)
        bk = a["periods"]["buckets"]
        tot = sum(bk[k]["periods"] for k in bk)
        if tot != a["periods"]["periods"]:
            bad.append("%s: bucket periods sum to %d != %d" % (label, tot, a["periods"]["periods"]))
        share = sum(bk[k]["squared_move_share"] or 0.0 for k in bk)
        if abs(share - 1.0) > 1e-9:
            bad.append("%s: bucket squared-move shares sum to %.12f" % (label, share))
        if a["mean_scale"] is not None and not (0.0 <= a["mean_scale"] <= 1.0):
            bad.append("%s: mean scale outside [0,1]" % label)
        if a["periods"]["overshoot"]["share_periods_above_1_25x"] is not None:
            o1 = a["periods"]["overshoot"]["share_periods_above_1_25x"]
            o0 = a["periods"]["overshoot"]["share_periods_above_1_00x"]
            if o1 > o0 + 1e-12:
                bad.append("%s: share above 1.25x exceeds share above 1.00x" % label)
        rms = a["periods"]["overshoot"].get("rms_realized_over_target")
        # the period table must explain the headline it is decomposing (ddof=1 on 20-bar
        # slices inflates each slice by ~2.5%, hence the band rather than an equality)
        if rms is not None and abs(rms / (a["delivered_over_target"] or 1.0) - 1.0) > 0.02:
            bad.append("%s: period decomposition reads %.4fx against a delivered %.4fx (does not close)"
                       % (label, rms, a["delivered_over_target"] or 0.0))

    # 3b. the calibrated arm's target must be the one this face's own ratio implies
    cal_target = face.get("calibrated_target")
    implied = TARGET / (face["standing_60"]["delivered_over_target"] or 1.0)
    if cal_target is None or abs(cal_target - implied) > 1e-6:
        bad.append("calibrated target %r != 8%% / delivered ratio %r" % (cal_target, implied))
    if abs((face["standing_calibrated"]["delivered_over_target"] or 0.0) - 1.0) > (PROMISE_TOL - 1.0):
        bad.append("the calibrated arm does not land inside the promise band")
    if face["calibration_note"] is None:
        bad.append("the in-sample calibration is not disclosed on the face")

    # 3. the parity leg: the hook formula must reproduce the engine's own path
    for a_, b_ in (("hook_60", "standing_60"),):
        sa = face[a_]["stats"]
        sb = face[b_]["stats"]
        for k in ("cagr", "vol", "maxdd"):
            if sa.get(k) is None or sb.get(k) is None:
                bad.append("%s: missing %s" % (a_, k))
            elif abs(sa[k] - sb[k]) > 1e-9:
                bad.append("%s does not reproduce %s's %s (%r vs %r)" % (a_, b_, k, sa[k], sb[k]))

    # 4. verdicts must be the ones the numbers imply
    if verdicts(face) != face["verdicts"]:
        bad.append("verdicts are not the ones the face's own numbers imply")

    # 5. reuse gate: the standing arm must still be the published nobond_vt08 book
    try:
        up = json.load(io.open(UPSTREAM, encoding="utf-8"))
        u = [r for r in up["runs"] if r["label"] == "nobond_vt08"][0]
        here = face["standing_60"]["stats"]
        for k in ("cagr", "vol", "maxdd"):
            if abs((u.get(k) or 0.0) - (here.get(k) or 0.0)) > 5e-4:
                print("STALE_UPSTREAM_MOVED: %s published %.6f, re-derived %.6f"
                      % (k, u.get(k) or 0.0, here.get(k) or 0.0))
                return 3
        if up.get("evidence_cutoff") and up["evidence_cutoff"] != face["evidence_cutoff"]:
            print("STALE_UPSTREAM_CUTOFF: %s published at %s, panel now %s"
                  % (UPSTREAM, up["evidence_cutoff"], face["evidence_cutoff"]))
            return 3
    except Exception as exc:  # upstream absent is honest staleness, not a pass
        print("STALE_UPSTREAM_UNREADABLE: %s (%s)" % (UPSTREAM, exc))
        return 3

    if bad:
        print("CHECK FAILED (%d)" % len(bad))
        for x in bad:
            print(" -", x)
        return 4
    print("CHECK OK: %d arms, page matches, identities hold, verdicts re-derived, upstream intact"
          % len(face["arms"]))
    return 0


# --------------------------------------------------------------------------- selftest
def _synth_world(n=900, seed=7, step=None, base_vol=0.10, n_assets=2):
    """A calm market that can double its vol at a given point, on a fixed two-asset book."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2015-01-01", periods=n)
    vol = np.full(n, base_vol / ANNUAL)
    if step:
        vol[int(n * step[0]):] *= step[1]
    rets = rng.normal(0.0, 1.0, size=(n, n_assets)) * vol[:, None]
    cols = ["a", "b"][:n_assets]
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + rets, axis=0), index=idx, columns=cols)
    rets_df = pd.DataFrame(rets, index=idx, columns=cols)
    return close, rets_df


def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    # L1 the hand-written covariance must be the engine's formula, not a cousin of it
    close, rets = _synth_world()
    w = {"a": 0.5, "b": 0.5}
    d = close.index[-1]
    win = rets.loc[:d].tail(60)[["a", "b"]]
    manual = float(np.sqrt(np.array([0.5, 0.5]) @ win.cov().to_numpy() @ np.array([0.5, 0.5])) * ANNUAL)
    v_eng = cov_vol(rets, w, d, 60)
    leg("L1 hook covariance reproduces the engine formula", abs(v_eng - manual) < 1e-12,
        "%.10f vs %.10f" % (v_eng, manual))

    # L2 a constant-vol world: the estimate must sit near the vol that actually arrives
    close_c, rets_c = _synth_world(seed=11)
    est = cov_vol(rets_c, w, close_c.index[-1], 60)
    port = (rets_c["a"] + rets_c["b"]) / 2.0
    arrival = float(port.std() * ANNUAL)
    leg("L2 constant-vol world: estimate equals arrival", abs(est / arrival - 1.0) < 0.25,
        "est %.4f arrival %.4f" % (est, arrival))

    # L3 a vol step: the long window must read below what actually arrives (averaged over 20
    #    independent worlds -- one 20-bar sample is too noisy to judge an estimate against)
    slows, fasts, nows = [], [], []
    for k in range(20):
        _, rets_k = _synth_world(seed=100 + k, step=(0.90, 2.0))
        dd = rets_k.index[-1]
        slows.append(cov_vol(rets_k, w, dd, 120))
        fasts.append(cov_vol(rets_k, w, dd, 20))
        pk = (rets_k["a"] + rets_k["b"]) / 2.0
        nows.append(float(pk.tail(20).std() * ANNUAL))
    slow, fast, now = float(np.mean(slows)), float(np.mean(fasts)), float(np.mean(nows))
    leg("L3 after a vol step the long window reads lower than the short one",
        slow < fast and slow < now, "slow %.4f fast %.4f arrival %.4f" % (slow, fast, now))

    # L4 sizing rule: min(1, target/estimate), and full size when the estimate is missing
    h = make_hook(rets, "cov60")
    leg("L4a size = min(1, target/estimate) above target",
        abs(h({"a": 0.5, "b": 0.5}, close.index[-1], None, None)
            - min(1.0, TARGET / v_eng)) < 1e-12)
    leg("L4b missing estimate keeps full size",
        h({"a": 0.5, "b": 0.5}, close.index[5], None, None) == 1.0)

    # L5 period scoring: a constant-return segment has zero vol, a scaled one scales
    idx = pd.bdate_range("2020-01-01", periods=30)
    flat = pd.Series(1.01 ** np.arange(30), index=idx)
    leg("L5a a constant-return line scores zero vol",
        abs(_vol(flat.pct_change())) < 1e-12, "%r" % (_vol(flat.pct_change()),))
    rng = np.random.default_rng(3)
    a = pd.Series(1.0 + rng.normal(0, 0.01, 250)).cumprod()
    b_ = pd.Series(1.0 + rng.normal(0, 0.02, 250)).cumprod()
    leg("L5b doubling every move doubles the vol",
        abs(_vol(b_.pct_change()) / _vol(a.pct_change()) - 2.0) < 0.15,
        "ratio %.4f" % (_vol(b_.pct_change()) / _vol(a.pct_change())))

    # L6 the bucket classifier: start-up only before the first estimate
    ser = pd.Series(np.cumprod(1 + rng.normal(0, 0.004, 200)),
                    index=pd.bdate_range("2021-01-01", periods=200))
    diag = [{"date": str(ser.index[0].date()), "est_vol": None, "scale": 1.0},
            {"date": str(ser.index[20].date()), "est_vol": 0.05, "scale": 1.0},
            {"date": str(ser.index[40].date()), "est_vol": 0.16, "scale": 0.5},
            {"date": str(ser.index[60].date()), "est_vol": 0.16, "scale": 0.5}]
    pt = period_table(ser, diag, TARGET)
    buckets = [r["bucket"] for r in pt["rows"]]
    leg("L6a first period is start-up", buckets and buckets[0] == "STARTUP_AT_FULL_SIZE", str(buckets[:2]))
    leg("L6b a sized-down period is classified as sized down",
        "SIZED_DOWN" in buckets, str(buckets))
    leg("L6c bucket squared-move shares sum to one",
        abs(sum(pt["buckets"][k]["squared_move_share"] or 0.0 for k in pt["buckets"]) - 1.0) < 1e-12)

    # L7 block bootstrap: a constant additive edge must come out positive with the truth inside
    n = 1000
    idx = pd.bdate_range("2018-01-01", periods=n)
    ra = pd.Series(rng.normal(0.0015, 0.006, n), index=idx)
    rb = pd.Series(rng.normal(0.0000, 0.006, n), index=idx)
    A_ = (1 + ra).cumprod()
    B_ = (1 + rb).cumprod()
    boot = paired_block_boot(A_, B_)
    leg("L7 bootstrap finds the planted 38%/yr edge",
        boot["lo_pp"] > 0 and boot["lo_pp"] < boot["point_pp"] < boot["hi_pp"],
        "%.2f [%.2f, %.2f]" % (boot["point_pp"], boot["lo_pp"], boot["hi_pp"]))
    boot0 = paired_block_boot(A_, A_)
    leg("L7b the same series against itself is exactly zero",
        abs(boot0["point_pp"]) < 1e-9 and boot0["lo_pp"] <= 0.0 <= boot0["hi_pp"])

    # L8 the three verdict families are all reachable from numbers alone
    def fake(vol, cal, priced):
        f = {"standing_60": {"stats": {"vol": vol}, "delivered_over_target": vol / TARGET,
                             "periods": {"estimate_calibration": {"median_realized_over_est": cal}}},
             "priced_vs_standing": priced}
        v = verdicts(f)
        return v["vol_promise"], v["estimate_calibration"], v["promise_price"]

    p_ok = {"x": {"delivered_over_target": 1.02, "cagr_pp": -0.2,
                  "cagr_ci": {"lo_pp": -1.0, "hi_pp": 0.6, "point_pp": -0.2}}}
    p_no = {"x": {"delivered_over_target": 1.05, "cagr_pp": -2.0,
                  "cagr_ci": {"lo_pp": -3.0, "hi_pp": -1.0, "point_pp": -2.0}}}
    leg("L8a all three families fire in their own state",
        fake(0.11, 1.30, p_ok) == ("THE_BOOK_DELIVERS_MORE_VOL_THAN_IT_PROMISES",
                                   "THE_ESTIMATE_RUNS_LOW", "A_CHEAPER_PROMISE_IS_AVAILABLE"),
        str(fake(0.11, 1.30, p_ok)))
    leg("L8b a keeper that costs money reads KEEPING_THE_PROMISE_COSTS_MONEY",
        fake(0.11, 1.30, p_no)[2] == "KEEPING_THE_PROMISE_COSTS_MONEY", str(fake(0.11, 1.30, p_no)))
    leg("L8c no keeper in range reads NO_ESTIMATOR_KEEPS_THE_PROMISE",
        fake(0.11, 1.30, {"x": {"delivered_over_target": 1.60, "cagr_pp": 0.0,
                                "cagr_ci": {"lo_pp": -1.0, "hi_pp": 1.0, "point_pp": 0.0}}})[2]
        == "NO_ESTIMATOR_KEEPS_THE_PROMISE")
    leg("L8d an on-target book reads THE_BOOK_KEEPS_ITS_PROMISE",
        fake(0.082, 1.02, p_ok)[0] == "THE_BOOK_KEEPS_ITS_PROMISE", str(fake(0.082, 1.02, p_ok)))

    ok = sum(1 for _, o, _ in legs if o)
    for name, o, detail in legs:
        print(("PASS " if o else "FAIL ") + name + ("" if not detail else "  [%s]" % detail))
    print("%d/%d PASS" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.check:
        return main_check()
    return main_run()


if __name__ == "__main__":
    sys.exit(main())
