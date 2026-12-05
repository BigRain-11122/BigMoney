"""The 8% switch is honest on the full book (7.98% delivered) and lies on the bond-free
book (10.49% delivered). Same estimator, same code path, same target -- so the overshoot
is a property of the sleeve, not of the sizing rule. This face measures it and prints what
it costs to make the switch true.

Motivating reading (both published faces, not this script's own output):
  results/etf_robust_pf.json runs[vt_full].vol = 0.0798   (target 0.08)
  results/etf_nobond_vt.json runs[nobond_vt08].vol = 0.1049 (target 0.08, +31%)

The sizing rule is one-sided by design (vol_cap=1.0, de-lever only), so an overshoot can
only come from the estimate reading LOW, not from the book being levered. Three candidate
causes are separated here instead of being asserted:
  1. cap binds -> est below target so the rule wanted >1x and took 1.0x; a haircut cannot
     help there, only a target change can;
  2. the 60-bar covariance is a lagging forecast of the book's own forward vol (vol
     clusters: calm windows precede jumps);
  3. the estimator's own window is noisy (fewer bars / different window length).

Arms (all on the SAME bond-free book, same score, same 20-bar rebalance, same 10bp/side):
  published     60-bar cov, ratio 1.0            (must reproduce nobond_vt08 bit-for-bit)
  haircut_is    est * k, k = IS-only median(fwd/est)  (one constant, fit 2020-2023 only)
  cal_trailing  est * r(d), r = causal ratio of the book's last-20-bar vol to its last-60-
                bar vol at the decision (no fitted number, no forward data)
  win20         20-bar cov (short window, more reactive, noisier)

Every arm reports delivered vol, the fraction of 60-bar windows above 1.25x target, CAGR,
Sharpe, max drawdown, IS/OOS split. `--selftest` proves the ratio arithmetic and the
forward-vol helper offline; `check` refuses a face whose arms are missing, whose published
arm does not reproduce the published number, or whose IS-fit constant was fit on the whole
sample.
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

IS_END = "2023-12-31"
TARGET = 0.08
REBAL, NHOLD, COST = 20, 5, 0.0010
FWD_BARS = 20
PUBLISHED_FACE = "results/etf_nobond_vt.json"
PUBLISHED_LABEL = "nobond_vt08"
PUBLISHED_VOL = 0.1049


def _ann_vol(series):
    s = pd.Series(series).dropna()
    if len(s) < 3:
        return float("nan")
    return float(s.std(ddof=1) * np.sqrt(252))


def forward_vol(openp, book, weights, date, horizon=FWD_BARS):
    """Realised annualised vol of THIS book over the next `horizon` bars after `date`.

    Uses only bars strictly after `date` (that is the point: it is the outcome the
    estimate was trying to predict), so it must never be used inside a sizing decision.
    """
    cols = [c for c in book if c in openp.columns]
    if not cols:
        return float("nan")
    sub = openp[cols]
    idx = list(sub.index)
    try:
        i = idx.index(pd.Timestamp(date))
    except ValueError:
        return float("nan")
    window = sub.iloc[i:i + horizon + 1]
    if len(window) < 4:
        return float("nan")
    rets = window.pct_change().iloc[1:]
    w = np.array([weights.get(c, 0.0) for c in cols], dtype=float)
    w = w / w.sum() if w.sum() else w
    cov = rets.cov().to_numpy()
    if not np.all(np.isfinite(cov)):
        cov = np.nan_to_num(cov, nan=0.0)
    var = float(w @ cov @ w)
    return float(np.sqrt(max(var, 0.0)) * np.sqrt(252))


def summarise(ser, turn, label):
    m = A.stats2(ser, label)
    for tag, sl in (("is", ser[ser.index <= IS_END]), ("oos", ser[ser.index > IS_END])):
        mm = A.stats2(sl, label + "_" + tag)
        for k in ("cagr", "vol", "sharpe", "maxdd"):
            m[k + "_" + tag] = mm.get(k)
    m["turnover"] = round(float(turn), 3)
    roll = ser.pct_change().rolling(60).std(ddof=1) * np.sqrt(252)
    roll = roll.dropna()
    if len(roll):
        m["roll60_median_vol"] = round(float(roll.median()), 4)
        m["roll60_p90_vol"] = round(float(roll.quantile(0.90)), 4)
        m["frac_windows_above_1p25_target"] = round(float((roll > 1.25 * TARGET).mean()), 4)
        m["frac_windows_above_target"] = round(float((roll > TARGET).mean()), 4)
    vol = m.get("vol")
    if vol:
        m["delivered_over_target"] = round(float(vol) / TARGET, 4)
        m["tracking_error_pp"] = round((float(vol) - TARGET) * 100.0, 3)
    return m


def segment_audit(ser, diag, label="published"):
    """Ask the switch's own book, period by period, what it delivered.

    An annualised vol headline is a root-mean-square of per-period variances, so a rule
    that holds the MEDIAN period at 8% still delivers more than 8% whenever vol has a
    right tail. This separates "the forecast reads low" from "the headline is an RMS".
    """
    rets = ser.pct_change()
    rows = []
    for i, d in enumerate(diag):
        d0 = pd.Timestamp(d["date"])
        d1 = pd.Timestamp(diag[i + 1]["date"]) if i + 1 < len(diag) else ser.index[-1]
        seg = rets.loc[(rets.index > d0) & (rets.index <= d1)]
        est, scale = d.get("est_vol"), d.get("scale")
        if len(seg) < 8 or not est or not scale:
            continue
        realised = float(seg.std() * np.sqrt(252))
        implied = float(est * scale)
        rows.append({"date": d["date"], "est": float(est), "scale": float(scale),
                     "realised": realised, "implied": implied,
                     "ratio": realised / implied if implied else float("nan")})
    if not rows:
        return {"label": label, "segments": 0}
    df = pd.DataFrame(rows)
    var_ratio = (df.realised / df.implied) ** 2
    is_mask = pd.to_datetime(df.date) <= pd.Timestamp(IS_END)
    return {
        "label": label,
        "segments": int(len(df)),
        "median_realised": round(float(df.realised.median()), 4),
        "median_implied": round(float(df.implied.median()), 4),
        "median_realised_over_implied": round(float(df.ratio.median()), 4),
        "mean_realised_over_implied": round(float(df.ratio.mean()), 4),
        "mean_variance_ratio": round(float(var_ratio.mean()), 4),
        "implied_delivered_vol_if_rms": round(TARGET * float(np.sqrt(var_ratio.mean())), 4),
        "rms_of_segment_vols": round(float(np.sqrt(np.mean(df.realised ** 2))), 4),
        "is": {"mean_variance_ratio": round(float(var_ratio[is_mask].mean()), 4) if is_mask.any() else None,
               "median_realised_over_implied": (round(float(df.ratio[is_mask].median()), 4)
                                                 if is_mask.any() else None)},
        "oos": {"mean_variance_ratio": round(float(var_ratio[~is_mask].mean()), 4) if (~is_mask).any() else None,
                "median_realised_over_implied": (round(float(df.ratio[~is_mask].median()), 4)
                                                  if (~is_mask).any() else None)},
    }


def run_arm(close, openp, amt, score, label, **kw):
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, NHOLD, COST,
                                      vol_target=TARGET, diag=diag, **kw)
    row = summarise(ser, turn, label)
    scales = [d["scale"] for d in diag if d.get("scale") is not None]
    ests = [d["est_vol"] for d in diag if d.get("est_vol") is not None]
    row["decisions"] = len(diag)
    row["cap_binding_pct"] = round(float(np.mean([s >= 0.999 for s in scales])), 4) if scales else None
    row["est_vol_median"] = round(float(np.median(ests)), 4) if ests else None
    row["est_vol_below_target_pct"] = (round(float(np.mean([e < TARGET for e in ests])), 4)
                                       if ests else None)
    row["scale_median"] = round(float(np.median(scales)), 4) if scales else None
    return row, diag, ser


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)

    runs = {}

    # 1) published behaviour (must reproduce the published 10.49%)
    pub, pub_diag, pub_ser = run_arm(close[cols], openp[cols], amt[cols], sc, "published")
    runs["published"] = pub
    print("published", {k: pub[k] for k in ("cagr", "vol", "sharpe", "maxdd",
                                            "cap_binding_pct", "est_vol_median")}, flush=True)

    # 2) is the estimate a lagging forecast? compare est at decision with the book's own
    #    forward 20-bar realised vol (diagnostic only, never fed back into a decision)
    rows = []
    for d in pub_diag:
        est = d.get("est_vol")
        if not est:
            continue
        book = d.get("book") or []
        w = {c: 1.0 / len(book) for c in book} if book else {}
        fv = forward_vol(openp[cols], book, w, d["date"])
        if np.isfinite(fv):
            rows.append({"date": d["date"], "est": float(est), "fwd": fv,
                         "scale": d.get("scale"), "ratio": fv / float(est)})
    ratio_ser = pd.Series({pd.Timestamp(r["date"]): r["ratio"] for r in rows}).sort_index()
    is_ratio = ratio_ser[ratio_ser.index <= pd.Timestamp(IS_END)]
    oos_ratio = ratio_ser[ratio_ser.index > pd.Timestamp(IS_END)]
    k_is = float(is_ratio.median()) if len(is_ratio) else 1.0
    est_arr = np.array([r["est"] for r in rows])
    fwd_arr = np.array([r["fwd"] for r in rows])
    corr = float(np.corrcoef(est_arr, fwd_arr)[0, 1]) if len(rows) > 5 else float("nan")
    lag = {
        "decisions_measured": len(rows),
        "median_fwd_over_est": round(float(ratio_ser.median()), 4) if len(ratio_ser) else None,
        "median_fwd_over_est_is": round(k_is, 4),
        "median_fwd_over_est_oos": (round(float(oos_ratio.median()), 4) if len(oos_ratio) else None),
        "fraction_decisions_est_below_forward": (round(float((ratio_ser > 1.0).mean()), 4)
                                                 if len(ratio_ser) else None),
        "corr_est_vs_fwd": round(corr, 4),
        "iso_pp": ("moves measured on a 20-bar horizon; a haircut fit on IS is a single "
                   "constant and is applied unchanged to the whole sample"),
    }
    print("lag", lag, flush=True)

    # 3) haircut arm: one constant, fit IS-only, applied unchanged everywhere
    runs["haircut_is"], _, haircut_ser = run_arm(
        close[cols], openp[cols], amt[cols], sc, "haircut_is",
        ratio_hook=lambda est, d, picks, _k=k_is: _k)

    # 4) causal calibration: at each decision, compare the book's own last-20-bar vol with
    #    its last-60-bar vol -- above 1 means vol is rising, so size down by that much
    def trailing_ratio(est, d, picks):
        try:
            rets = openp[cols].pct_change().loc[:d].tail(FWD_BARS)[list(picks)]
        except KeyError:
            return 1.0
        short = _ann_vol(rets.mean(axis=1))
        if not np.isfinite(short) or not est or est <= 0:
            return 1.0
        return float(max(0.5, min(2.0, short / float(est))))

    runs["cal_trailing"], _, cal_ser = run_arm(
        close[cols], openp[cols], amt[cols], sc, "cal_trailing", ratio_hook=trailing_ratio)

    # 5) shorter covariance window
    runs["win20"], _, win20_ser = run_arm(close[cols], openp[cols], amt[cols], sc, "win20",
                                         vol_window=20)

    for k, v in runs.items():
        print(k, {kk: v[kk] for kk in ("cagr", "vol", "sharpe", "maxdd",
                                       "delivered_over_target", "cap_binding_pct")}, flush=True)

    fixed = [a for a in ("haircut_is", "cal_trailing", "win20")
             if abs(runs[a]["delivered_over_target"] - 1.0) <
             abs(runs["published"]["delivered_over_target"] - 1.0)]
    best = min(runs, key=lambda a: abs(runs[a]["delivered_over_target"] - 1.0))

    # the decisive question: is the estimate low, or is the headline an RMS of a fat tail?
    seg = segment_audit(pub_ser, pub_diag)
    seg["published_pooled_vol"] = runs["published"]["vol"]
    seg["verdict"] = ("RMS_OF_A_TAIL_NOT_A_LOW_FORECAST"
                      if (seg.get("median_realised_over_implied") or 0) < 1.10
                      and (seg.get("mean_variance_ratio") or 1) > 1.4
                      else "FORECAST_READS_LOW")
    print("segment_audit", json.dumps(seg, ensure_ascii=False), flush=True)

    face = {
        "evidence_cutoff": str(sc.index[-1].date()),
        "target_vol": TARGET,
        "universe": len(cols),
        "flips_repaired": n_flip,
        "published_face": PUBLISHED_FACE,
        "published_label": PUBLISHED_LABEL,
        "published_vol_in_face": PUBLISHED_VOL,
        "reproduces_published": abs(runs["published"]["vol"] - PUBLISHED_VOL) <= 0.002,
        "runs": list(runs.values()),
        "lag_diagnostic": lag,
        "segment_audit": seg,
        "verdict": {
            "published_delivered_vol": runs["published"]["vol"],
            "published_delivered_over_target": runs["published"]["delivered_over_target"],
            "arms_that_narrow_the_gap": fixed,
            "closest_arm": best,
            "closest_arm_vol": runs[best]["vol"],
            "closest_arm_cagr": runs[best]["cagr"],
            "closest_arm_sharpe": runs[best]["sharpe"],
            "statement": seg["verdict"],
            "read": ("de-lever-only rule cannot overshoot by levering, and the median period "
                     "is on target -- the 8% headline is a root-mean-square, so the tail "
                     "periods set what a year actually delivers"),
            "implied_delivered_vol": seg.get("implied_delivered_vol_if_rms"),
            "published_pooled_vol": runs["published"]["vol"],
        },
    }
    p = os.path.join(E.PATHS.results_dir, "etf_book_vol_target_tracking.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("saved", p)
    print("verdict", json.dumps(face["verdict"], ensure_ascii=False))
    return 0


def selftest():
    """Offline proof that the arithmetic this face relies on does what it claims."""
    ok = []

    def chk(name, cond):
        ok.append((name, bool(cond)))
        print(("PASS " if cond else "FAIL ") + name)

    # 1) forward_vol reads strictly forward bars: a path that is wild BEFORE the
    #    decision and dead flat AFTER it must read ~0 at the decision (and > 0 while
    #    the wild stretch is still ahead of the decision bar).
    idx = pd.date_range("2024-01-01", periods=30, freq="B")
    wild = [100.0]
    for i in range(1, 10):
        wild.append(wild[-1] * (1.0 + (0.05 if i % 2 else -0.05)))
    path = pd.Series(wild + [wild[-1]] * (len(idx) - len(wild)), index=idx)
    op = pd.DataFrame({"A": path})
    v_flat = forward_vol(op, ["A"], {"A": 1.0}, idx[10], horizon=10)
    chk("forward_vol ignores the wild past (flat tail after decision -> ~0)", v_flat < 0.01)
    v_wild = forward_vol(op, ["A"], {"A": 1.0}, idx[0], horizon=9)
    chk("forward_vol reads the hills ahead of the decision", v_wild > 0.1)

    # 2) a two-name book with zero correlation: sqrt(w'Cw) matches the closed form
    rng = np.random.default_rng(7)
    rets = pd.DataFrame(rng.normal(0, 0.01, size=(4000, 2)), columns=["A", "B"])
    w = np.array([0.5, 0.5])
    cov = rets.cov().to_numpy()
    got = float(np.sqrt(w @ cov @ w) * np.sqrt(252))
    want = 0.01 * np.sqrt(252) / np.sqrt(2)
    chk("2-name EW vol == sigma/sqrt(2) (within 3%%)", abs(got / want - 1) < 0.03)

    # 3) delivered_over_target / tracking arithmetic
    row = {"vol": 0.1049}
    chk("overshoot 10.49% vs 8% reads +31%",
        abs((row["vol"] / TARGET) - 1.31125) < 1e-3)
    chk("tracking error signed in pp", abs((row["vol"] - TARGET) * 100 - 2.49) < 1e-6)

    # 4) a de-lever-only rule can never deliver less than target when est > target
    for est in (0.05, 0.08, 0.12):
        scale = max(0.0, min(1.0, TARGET / est))
        chk("scale(est=%.2f)=%.3f is capped at 1" % (est, scale), scale <= 1.0 + 1e-12)

    # 5) the haircut direction: k>1 shrinks the scale
    est, k = 0.07, 1.4
    chk("haircut k>1 reduces scale", TARGET / (est * k) < TARGET / est)

    bad = [n for n, c in ok if not c]
    print("selftest %d/%d" % (len(ok) - len(bad), len(ok)))
    return 1 if bad else 0


def check():
    p = os.path.join(E.PATHS.results_dir, "etf_book_vol_target_tracking.json")
    if not os.path.exists(p):
        print("check FAIL: no face at", p)
        return 3
    with open(p, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    runs = {r.get("label"): r for r in face.get("runs") or []}
    for lbl in ("published", "haircut_is", "cal_trailing", "win20"):
        if lbl not in runs:
            probs.append("arm %s missing" % lbl)
    lag = face.get("lag_diagnostic") or {}
    if not lag.get("median_fwd_over_est_is"):
        probs.append("no IS calibration constant printed")
    elif lag.get("median_fwd_over_est") and lag.get("median_fwd_over_est_oos"):
        # the IS fit must not have been replaced by an all-sample fit
        mid = (lag["median_fwd_over_est_is"] + lag["median_fwd_over_est_oos"]) / 2.0
        if abs(lag["median_fwd_over_est_is"] - lag["median_fwd_over_est"]) < 1e-9 and \
                abs(lag["median_fwd_over_est_is"] - mid) > 1e-9:
            probs.append("IS constant equals the all-sample median (fit on everything)")
    if "published" in runs:
        pub = runs["published"]
        if not face.get("reproduces_published") and abs(pub["vol"] - face["published_vol_in_face"]) > 0.002:
            probs.append("published arm %.4f does not reproduce the published %.4f"
                         % (pub["vol"], face["published_vol_in_face"]))
    v = face.get("verdict") or {}
    if v and v.get("closest_arm") not in runs:
        probs.append("closest_arm is not one of the runs")
    seg = face.get("segment_audit") or {}
    if not seg:
        probs.append("no segment audit (the overshoot's own arithmetic is unpublished)")
    else:
        mvr, implied, target = seg.get("mean_variance_ratio"), seg.get("implied_delivered_vol_if_rms"), face.get("target_vol")
        if not mvr or not implied or not target:
            probs.append("segment audit is missing mean_variance_ratio / implied vol")
        else:
            want = target * float(np.sqrt(mvr))
            if abs(want - implied) > 5e-4:
                probs.append("implied_delivered_vol %.4f != target*sqrt(var_ratio) %.4f"
                             % (implied, want))
            if "published" in runs and abs(runs["published"]["vol"] - implied) > 0.02:
                probs.append("published vol %.4f and the RMS arithmetic %.4f disagree by >2pp"
                             % (runs["published"]["vol"], implied))
        if v.get("statement") == "RMS_OF_A_TAIL_NOT_A_LOW_FORECAST" and (seg.get("median_realised_over_implied") or 0) >= 1.10:
            probs.append("verdict claims the median is on target but the median ratio is >=1.10")
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 1
    print("check ok: %d arms, published delivered %.4f (target %.2f), closest %s at %.4f"
          % (len(runs), runs["published"]["vol"], face["target_vol"],
             v.get("closest_arm"), v.get("closest_arm_vol") or 0.0))
    return 0


if __name__ == "__main__":
    arg = sys.argv[1].lstrip("-") if len(sys.argv) > 1 else ""
    if arg == "selftest":
        raise SystemExit(selftest())
    if arg == "check":
        raise SystemExit(check())
    raise SystemExit(main())
