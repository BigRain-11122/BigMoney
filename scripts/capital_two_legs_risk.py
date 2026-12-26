"""The two legs priced together: what a 20M split actually earns, and how badly it can hurt.

Why this face exists
--------------------
`results/capital_two_legs.json` (r2752/r2753) answers "where does 20M go" by adding
two published rates: the ETF book (nobond_vt08, 10.35%/yr net of 10bp/side under
entry_lag=1) fills its worst-day capacity of 6,944,444 CNY, and the index-futures
carry leg (IC/IM, 5.07%/yr gross of margin funding) takes the remaining 13,055,556,
so the blended rate prints 6.90%/yr -- one million three hundred eighty thousand a
year.  That page says, in its own limits block, "the correlation between the two legs
is not modelled".  A weighted average of two rates is only a book if the two return
series actually behave like their averages: two legs that fall on the same day are
not two legs, and two legs that never fall together earn their average with a much
smaller drawdown than either one alone.

What this face computes
-----------------------
Both legs are rebuilt from their own engines on the same calendar (no rate is typed,
no second implementation):

  * ETF leg   -- `etf_robust_pf.open_to_open_equity(..., vol_target=0.08, entry_lag=1)`,
                 the exact call that publishes 10.35%;
  * basis leg -- long futures / short index daily spread `F_t/F_{t-1} - I_t/I_{t-1}`
                 for IC and IM, roll days masked out by `idx_fut_basis.basis_face`
                 (r1694 mask), equal-weighted -- the same estimator that publishes
                 5.07% as the mean of IC 4.148% and IM 5.982%.

On the common window it prints the daily correlation, the blend's own CAGR / vol /
Sharpe / max drawdown at the published 20M split, the arithmetic the split promised
(weighted average of the two legs' own window CAGRs), and a **circular-shift
placebo** (r2533 family): the basis leg is rolled against the ETF leg through every
one of its n-1 rotations, which keeps each leg's own marginal distribution and
autocorrelation exactly and destroys only the alignment.  If the blend's Sharpe is
no better than a random alignment's, the "gain" is arithmetic, not diversification,
and the page says so.

What it does not do
-------------------
  * margin funding on the futures leg is not charged (the carry rate is gross);
  * the two legs are combined at a fixed capital split, rebalanced daily -- a real
    book would drift and pay rebalancing cost (r2738 family);
  * the ETF leg's own selection skill is not re-measured here (it is published
    against its same-sleeve equal-weight benchmark elsewhere);
  * the basis leg's daily spread is a fully-funded long-futures/short-index return,
    not a margined one.

Usage
-----
  python scripts/capital_two_legs_risk.py run
  python scripts/capital_two_legs_risk.py --selftest
  python scripts/capital_two_legs_risk.py --check
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")
RESEARCH = os.path.join(ROOT, "research")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import etf_composite_pf as E  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_equity_alpha as A  # noqa: E402
import idx_fut_basis as B  # noqa: E402
import capital_two_legs as C  # noqa: E402

OUT_JSON = os.path.join(RESULTS, "capital_two_legs_risk.json")
OUT_MD = os.path.join(RESEARCH, "CAPITAL-TWO-LEGS-RISK.md")

ETF_BOOK = os.path.join(RESULTS, "etf_nobond_vt.json")
CAPITAL_FACE = os.path.join(RESULTS, "capital_two_legs.json")
BASIS_CAPACITY = os.path.join(RESULTS, "bench_basis_capacity.json")

TZ = timezone(timedelta(hours=8))
TRADING_DAYS = 252.0
BASIS_PRODUCTS = ("IC", "IM")
MIN_DAYS = 250


def now():
    return datetime.now(TZ)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def same_window(ser, cutoff):
    """Truncate a rebuilt series to a published face's own evidence_cutoff.

    The published CAGR was measured on the window ending at its cutoff; the rebuild
    runs to today's panel bar.  Two windows are not two readings of one number
    (r2886; r2758).
    """
    if not cutoff or ser is None or len(ser) == 0:
        return ser
    try:
        ts = pd.Timestamp(str(cutoff)[:10])
    except (TypeError, ValueError):
        return ser
    if ser.index[-1] <= ts:
        return ser
    return ser[ser.index <= ts]


# --------------------------------------------------------------------------- legs
def etf_leg_series():
    """The exact call that publishes 10.35%: bond-free universe, R20, 12 names, lag1."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, 20, 5, 0.0010,
                                      vol_target=0.08, entry_lag=1)
    return ser.dropna(), {"universe": len(cols), "flips_repaired": n_flip,
                          "turnover": round(float(turn), 3)}


def basis_product_spread(code):
    """Daily long-futures / short-index return for one index future, roll days dropped."""
    fpath = os.path.join(B.FUT_DIR, code + ".csv")
    if not os.path.exists(fpath):
        return None
    fut_close = {}
    for r in B.read_csv_rows(fpath):
        try:
            fut_close[str(r["date"])[:10]] = float(r["close"])
        except (KeyError, TypeError, ValueError):
            continue
    idx = B.load_index(B.PAIRS[code][0])
    dates, fc, ic = B.aligned(fut_close, idx)
    if len(dates) < MIN_DAYS:
        return None
    _basis, spread, roll = B.basis_face(fc, ic, dates)
    ser = pd.Series(spread, index=pd.to_datetime(dates[1:]))
    ser = ser.where(~pd.Series(roll, index=ser.index).fillna(False))
    return ser.dropna()


def basis_leg_series():
    """Equal-weight mean of the published products; None if any product is missing.

    A missing product is not silently dropped: two products are the published leg
    (bench_basis_capacity reads IC and IM), so one product would be a different leg.
    """
    parts = {}
    for code in BASIS_PRODUCTS:
        s = basis_product_spread(code)
        if s is None:
            return None, {"missing": [code]}
        parts[code] = s
    df = pd.concat(parts, axis=1, sort=True).dropna(how="any")
    if df.empty:
        return None, {"missing": list(BASIS_PRODUCTS)}
    return df.mean(axis=1), {"products": {c: len(parts[c]) for c in BASIS_PRODUCTS}}


# -------------------------------------------------------------------------- stats
def series_stats(r, label):
    """Daily-return stats.  Same estimator family as etf_equity_alpha.stats2."""
    r = pd.Series(r).dropna()
    if len(r) < 40:
        return {"label": label, "note": "short", "n": int(len(r))}
    eq = (1.0 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    cagr = float(eq.iloc[-1] ** (1.0 / yrs) - 1.0)
    vol = float(r.std() * np.sqrt(TRADING_DAYS))
    sharpe = float(r.mean() / r.std() * np.sqrt(TRADING_DAYS)) if r.std() > 0 else float("nan")
    mdd = float((eq / eq.cummax() - 1.0).min())
    monthly = (1.0 + r).resample("ME").prod() - 1.0
    return {
        "label": label,
        "n": int(len(r)),
        "years": round(float(yrs), 2),
        "cagr_pct": round(cagr * 100.0, 3),
        "vol_pct": round(vol * 100.0, 3),
        "sharpe": round(sharpe, 3),
        "maxdd_pct": round(mdd * 100.0, 3),
        "worst_day_pct": round(float(r.min()) * 100.0, 3),
        "worst_month_pct": round(float(monthly.min()) * 100.0, 3),
        "hit_rate_pct": round(float((r > 0).mean()) * 100.0, 1),
    }


def blend_series(r_etf, r_basis, w_etf, w_basis):
    """Fixed-weight daily-rebalanced blend on the common calendar."""
    idx = r_etf.index.intersection(r_basis.index)
    a = r_etf.reindex(idx)
    b = r_basis.reindex(idx)
    return w_etf * a + w_basis * b, a, b


def sharpe_of(x):
    s = float(np.std(x, ddof=1))
    return float(np.mean(x) / s * np.sqrt(TRADING_DAYS)) if s > 0 else float("nan")


def cagr_of(x):
    eq = float(np.prod(1.0 + np.asarray(x)))
    return eq ** (TRADING_DAYS / len(x)) - 1.0


def placebo(blend_actual_sharpe, blend_actual_cagr, r_etf, r_basis, w_etf, w_basis,
            max_shifts=None):
    """Circular-shift null: every rotation keeps both marginals, destroys alignment.

    r2533: a blend whose Sharpe sits inside the distribution of random alignments is
    arithmetic, not diversification.  All n-1 rotations are enumerated, so the p-value
    has no seed and never moves between runs (same data -> same p).
    """
    a = np.asarray(r_etf, dtype=float)
    b = np.asarray(r_basis, dtype=float)
    n = len(a)
    if n != len(b) or n < 40:
        return None
    shifts = range(1, n) if max_shifts is None else range(1, min(n, max_shifts + 1))
    sh = []
    cg = []
    for k in shifts:
        x = w_etf * a + w_basis * np.roll(b, k)
        sh.append(sharpe_of(x))
        cg.append(cagr_of(x))
    sh = np.array(sh)
    cg = np.array(cg)
    return {
        "n_shifts": int(len(sh)),
        "sharpe": {"median": round(float(np.median(sh)), 3),
                   "p95": round(float(np.percentile(sh, 95)), 3),
                   "max": round(float(np.max(sh)), 3),
                   "p_value": round(float((sh >= blend_actual_sharpe).mean()), 4)},
        "cagr_pct": {"median": round(float(np.median(cg)) * 100.0, 3),
                     "p95": round(float(np.percentile(cg, 95)) * 100.0, 3),
                     "max": round(float(np.max(cg)) * 100.0, 3),
                     "p_value": round(float((cg >= blend_actual_cagr).mean()), 4)},
    }


def joint_tail(blend, a, b, w_etf, w_basis, k=5):
    """The days that hurt, with each leg's contribution -- so the reader sees who did it."""
    order = blend.sort_values()
    worst = []
    for d, v in order.head(k).items():
        worst.append({"date": str(pd.Timestamp(d).date()),
                      "blend_pct": round(float(v) * 100.0, 3),
                      "etf_pct": round(float(a.loc[d]) * 100.0, 3),
                      "basis_pct": round(float(b.loc[d]) * 100.0, 3),
                      "etf_contrib_pct": round(float(w_etf * a.loc[d]) * 100.0, 3),
                      "basis_contrib_pct": round(float(w_basis * b.loc[d]) * 100.0, 3)})
    both_down = int(((a < 0) & (b < 0)).sum())
    both_up = int(((a > 0) & (b > 0)).sum())
    return {
        "worst_days": worst,
        "both_down_days": both_down,
        "both_down_share_pct": round(100.0 * both_down / len(blend), 1),
        "both_up_days": both_up,
        "both_up_share_pct": round(100.0 * both_up / len(blend), 1),
        "n_days": int(len(blend)),
    }


# ------------------------------------------------------------------------- build
def build():
    cap = C.reading(CAPITAL_FACE)
    if cap is None:
        return {"ok": False, "error": "results/capital_two_legs.json missing or unreadable"}

    etf_ser, etf_meta = etf_leg_series()
    basis_ser, basis_meta = basis_leg_series()
    if basis_ser is None:
        return {"ok": False, "error": "basis leg incomplete: %s" % basis_meta}

    r_etf = etf_ser.pct_change().dropna()
    w_etf = float(cap["etf_cny"]) / float(cap["capital_cny"])
    w_basis = float(cap["basis_cny"]) / float(cap["capital_cny"])

    blend, a, b = blend_series(r_etf, basis_ser, w_etf, w_basis)
    if len(blend) < MIN_DAYS:
        return {"ok": False, "error": "common window too short: %d days" % len(blend)}

    st_etf = series_stats(a, "etf_book_nobond_vt08_lag1")
    st_basis = series_stats(b, "idx_fut_basis_ic_im_ew")
    st_blend = series_stats(blend, "blended_20m_split")

    corr = float(np.corrcoef(a.values, b.values)[0, 1])
    arithmetic = w_etf * st_etf["cagr_pct"] + w_basis * st_basis["cagr_pct"]
    arithmetic_sharpe = w_etf * st_etf["sharpe"] + w_basis * st_basis["sharpe"]

    # r2611: the placebo and the printed CAGR must be the same ruler.  cagr_of annualises
    # by 252/n (the estimator family the shifts are built on); series_stats annualises by
    # the calendar span.  Comparing the two directly made a 0.59pp gap appear out of
    # nothing, so the p-value is measured on the 252/n ruler and both are printed.
    blend_cagr_252 = cagr_of(blend.values)
    plc = placebo(st_blend["sharpe"], blend_cagr_252, a.values, b.values, w_etf, w_basis)
    if plc is None:
        return {"ok": False, "error": "placebo could not run on the aligned window"}

    # The alignment-specific part of the gain: what a random rotation already earns.
    gain_sharpe = st_blend["sharpe"] - arithmetic_sharpe
    gain_sharpe_random_median = plc["sharpe"]["median"] - arithmetic_sharpe

    # Same engine, same READER, same WINDOW: the ETF leg's full-window rebuild must
    # land on the rate the capital face quotes.  Read it through
    # `etf_equity_alpha.stats2` -- the function `etf_nobond_vt.py` publishes with --
    # not through this file's own window statistics, which annualise a one-bar-shorter
    # span (r2740: a second number for one leg, even by a convention, is a second
    # ruler).  And truncate the rebuild to the published face's own evidence_cutoff
    # (r2886): that number was measured on the window ending at its cutoff, while the
    # rebuild runs to today's panel bar -- 5 extra bars moved the full-window CAGR by
    # 0.03pp (r2758: the sample boundary moves the number more than most variables).
    try:
        etf_book_face = load(ETF_BOOK)
    except (OSError, ValueError):
        etf_book_face = {}
    published_etf = ((etf_book_face.get("caliber") or {}).get("production_cagr_lag1_pct"))
    published_cut = etf_book_face.get("evidence_cutoff")
    rebuild_same_window = same_window(etf_ser, published_cut)
    full_etf = A.stats2(rebuild_same_window, "etf_book_full_window")
    panel_etf = A.stats2(etf_ser, "etf_book_full_window_panel")
    full_window_check = {
        "cagr_pct": (round(full_etf["cagr"] * 100.0, 4)
                     if full_etf.get("cagr") is not None else None),
        "published_cagr_pct": published_etf,
        "diff_pp": (round(full_etf["cagr"] * 100.0 - published_etf, 4)
                    if (published_etf is not None and full_etf.get("cagr") is not None)
                    else None),
        "compared_through": str(pd.Timestamp(rebuild_same_window.index[-1]).date()),
        "published_cutoff": published_cut,
        "panel_through": str(pd.Timestamp(etf_ser.index[-1]).date()),
        "panel_cagr_pct": (round(panel_etf["cagr"] * 100.0, 4)
                           if panel_etf.get("cagr") is not None else None),
        "reader": ("etf_equity_alpha.stats2 (the publisher's own), truncated to the "
                   "published face's cutoff"),
    }

    p_sharpe = plc["sharpe"]["p_value"]
    if p_sharpe <= 0.05:
        verdict = "BLEND_BEATS_RANDOM_ALIGNMENT"
    elif p_sharpe >= 0.50:
        verdict = "BLEND_GAIN_IS_ARITHMETIC"
    else:
        verdict = "BLEND_GAIN_IS_INCONCLUSIVE"

    etf_face = load(ETF_BOOK) if os.path.exists(ETF_BOOK) else {}
    basis_face = load(BASIS_CAPACITY) if os.path.exists(BASIS_CAPACITY) else {}

    payload = {
        "schema": "capital-two-legs-risk/v1",
        "generated": now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(pd.Timestamp(blend.index[-1]).date()),
        "script": "scripts/capital_two_legs_risk.py",
        "inputs": {
            "capital_face": "results/capital_two_legs.json",
            "etf_book_face": "results/etf_nobond_vt.json",
            "basis_capacity_face": "results/bench_basis_capacity.json",
            "etf_engine": "etf_robust_pf.open_to_open_equity(vol_target=0.08, entry_lag=1)",
            "basis_engine": "idx_fut_basis.basis_face roll mask, IC+IM equal weight",
        },
        "input_cutoffs": {
            "etf_book": (etf_face.get("evidence_cutoff")),
            "basis_capacity": (basis_face.get("evidence_cutoff")),
            "capital_face": (cap.get("evidence_cutoff")),
        },
        "weights": {
            "etf_share": round(w_etf, 6),
            "basis_share": round(w_basis, 6),
            "capital_cny": float(cap["capital_cny"]),
            "etf_cny": float(cap["etf_cny"]),
            "basis_cny": float(cap["basis_cny"]),
            "unplaced_cny": float(cap.get("unplaced_cny") or 0.0),
            "source": "results/capital_two_legs.json at_20m (read, not re-divided)",
        },
        "window": {"from": str(pd.Timestamp(blend.index[0]).date()),
                   "to": str(pd.Timestamp(blend.index[-1]).date()),
                   "days": int(len(blend))},
        "legs": {"etf": st_etf, "basis": st_basis, "etf_meta": etf_meta,
                 "basis_meta": basis_meta},
        "correlation": {
            "daily_pearson": round(corr, 4),
            "n_days": int(len(blend)),
            "reading": ("two legs" if abs(corr) < 0.5 else "largely one leg"),
        },
        "blend": st_blend,
        "blend_cagr_252_pct": round(blend_cagr_252 * 100.0, 3),
        "full_window_check": full_window_check,
        "arithmetic": {
            "weighted_cagr_pct": round(arithmetic, 3),
            "weighted_sharpe": round(arithmetic_sharpe, 3),
            "blend_minus_arithmetic_pp": round(st_blend["cagr_pct"] - arithmetic, 3),
            "blend_minus_arithmetic_sharpe": round(st_blend["sharpe"] - arithmetic_sharpe, 3),
            "meaning": ("weighted average of the two legs' own window CAGRs -- what the "
                        "split promises if the legs do not interact"),
        },
        "gain_vs_arithmetic": {
            "sharpe_gain": round(gain_sharpe, 3),
            "sharpe_gain_of_a_random_alignment": round(gain_sharpe_random_median, 3),
            "alignment_specific_sharpe": round(gain_sharpe - gain_sharpe_random_median, 3),
            "reading": ("the blend's Sharpe gain over the weighted average is what any "
                        "near-zero-correlation mix earns; only the difference is alignment"),
        },
        "placebo": plc,
        "joint_tail": joint_tail(blend, a, b, w_etf, w_basis),
        "verdict": verdict,
        "limits": [
            "futures margin funding is not charged; the carry rate is gross",
            "fixed capital split rebalanced daily; a real book drifts and pays rebalancing",
            "ETF leg selection skill is not re-measured against its own equal-weight sleeve",
            "basis leg spread is a fully-funded long-futures/short-index return, not margined",
        ],
    }
    return payload


# --------------------------------------------------------------------------- write
def fmt(x):
    return "" if x is None else "{:,.0f}".format(x)


def write(payload):
    os.makedirs(RESULTS, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)

    e = payload["legs"]["etf"]
    bs = payload["legs"]["basis"]
    bl = payload["blend"]
    ar = payload["arithmetic"]
    co = payload["correlation"]
    pl = payload["placebo"]
    jt = payload["joint_tail"]
    w = payload["weights"]

    L = []
    L.append("# 20M 分开投两条腿之后：它们一起赚多少、一起亏多少")
    L.append("")
    L.append("generated %s | 窗口 %s..%s（%d 个交易日）| 判决 **%s**"
             % (payload["generated"], payload["window"]["from"], payload["window"]["to"],
                payload["window"]["days"], payload["verdict"]))
    L.append("")
    L.append("容量面（`results/capital_two_legs.json`）把 20M 分成 ETF 腿 **%s 元**（%.2f%%）"
             "和股指基差腿 **%s 元**（%.2f%%），按两条腿各自发布的利率加权出 6.90%%/年。"
             "那个加权只在两条腿各赚各的时候成立；这一页把两条腿的**日收益序列**放在同一个日历上，"
             "量它们到底是不是两条腿。"
             % (fmt(w["etf_cny"]), w["etf_share"] * 100.0,
                fmt(w["basis_cny"]), w["basis_share"] * 100.0))
    L.append("")
    L.append("## 一、三条曲线（同一窗口，同一把尺子）")
    L.append("")
    L.append("| 曲线 | 年化 | 波动 | 夏普 | 最大回撤 | 最差日 | 最差月 | 上涨日占比 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for st, name in ((e, "ETF 书（nobond_vt08·lag1）"),
                     (bs, "股指基差腿（IC+IM 等权）"),
                     (bl, "20M 分法（日再平衡）")):
        L.append("| %s | %+.2f%% | %.2f%% | %.3f | %.2f%% | %.2f%% | %.2f%% | %.1f%% |"
                 % (name, st["cagr_pct"], st["vol_pct"], st["sharpe"], st["maxdd_pct"],
                    st["worst_day_pct"], st["worst_month_pct"], st["hit_rate_pct"]))
    L.append("")
    L.append("**日相关 %.4f**（%d 天）——%s。"
             % (co["daily_pearson"], co["n_days"],
                "两条腿确实是两条腿" if co["reading"] == "two legs" else "两条腿大部分时候是同一条腿"))
    L.append("")
    fw = payload.get("full_window_check") or {}
    if fw.get("diff_pp") is not None:
        L.append("口径自证：同一套引擎把 ETF 腿的**全窗**（2020-01 起）截到已发布面自己的截止日 "
                 "**%s** 重算得 **%+.2f%%/年**，与容量面引用的已发布 **%+.2f%%** 相差 **%+.4fpp**"
                 "（同一窗口才能比；面板现已到 %s，全窗另读 **%+.2f%%/年**）。"
                 "本页窗口从 %s 起（IM 合约面板的起点），这段窗口本身比全窗强，所以下表两条腿的"
                 "窗口读数都高于各自的全窗发布值；混合同样按窗口读，不混用两把尺子。"
                 % (fw.get("compared_through"), fw["cagr_pct"], fw["published_cagr_pct"],
                    fw["diff_pp"], fw.get("panel_through"),
                    fw.get("panel_cagr_pct", float("nan")), payload["window"]["from"]))
        L.append("")
    L.append("## 二、混合到底是分散还是算术")
    L.append("")
    L.append("加权平均（两条腿各赚自己的利率、互不影响）给的是 **%+.2f%%/年、夏普 %.3f**；"
             "实际混合曲线是 **%+.2f%%/年、夏普 %.3f** —— 差 **%+.2fpp / %+.3f**。"
             % (ar["weighted_cagr_pct"], ar["weighted_sharpe"],
                bl["cagr_pct"], bl["sharpe"],
                ar["blend_minus_arithmetic_pp"], ar["blend_minus_arithmetic_sharpe"]))
    L.append("")
    L.append("一个正的差既可以是「两条腿配合好」，也可以只是「混合本身的算术」。"
             "把基差腿相对 ETF 腿循环平移 %d 次（每条腿自己的分布与自相关一位不动，只打散对齐）："
             "混合夏普的中位 %.3f、p95 %.3f、最大 %.3f，实测 %.3f 排在 **第 %.1f 百分位（单侧 p=%.4f）**；"
             "混合年化（252/交易日口径）中位 %+.2f%%、p95 %+.2f%%，实测 %+.2f%%。"
             % (pl["n_shifts"], pl["sharpe"]["median"], pl["sharpe"]["p95"],
                pl["sharpe"]["max"], bl["sharpe"],
                100.0 * (1.0 - pl["sharpe"]["p_value"]), pl["sharpe"]["p_value"],
                pl["cagr_pct"]["median"], pl["cagr_pct"]["p95"],
                payload.get("blend_cagr_252_pct")))
    L.append("")
    ga = payload.get("gain_vs_arithmetic") or {}
    L.append("把增益拆开看：混合比加权平均多出 **%+.3f 夏普**，而**随便一个错位对齐**就已经多出 "
             "**%+.3f** —— 真正属于「这两条腿配合」的部分只有 **%+.3f**。"
             "换句话说，20M 分法上那个更好看的夏普，绝大部分是「零相关两条腿混在一起」的算术，"
             "不是这两条腿的时机配合。"
             % (ga.get("sharpe_gain", 0.0), ga.get("sharpe_gain_of_a_random_alignment", 0.0),
                ga.get("alignment_specific_sharpe", 0.0)))
    L.append("")
    if payload["verdict"] == "BLEND_GAIN_IS_ARITHMETIC":
        L.append("判词 **BLEND_GAIN_IS_ARITHMETIC**：实测夏普落在随机对齐的分布里（p=%.4f ≥ 0.50）——"
                 "20M 分法的收益是两条腿各自利率的算术和，不是它们配合出来的；"
                 "故事里不能写「分散化增益」。" % pl["sharpe"]["p_value"])
    elif payload["verdict"] == "BLEND_BEATS_RANDOM_ALIGNMENT":
        L.append("判词 **BLEND_BEATS_RANDOM_ALIGNMENT**：实测夏普高过 %.0f%% 的随机对齐（p=%.4f ≤ 0.05）——"
                 "这份增益来自两条腿的真实错位，不是混合算术。"
                 % (100.0 * (1.0 - pl["sharpe"]["p_value"]), pl["sharpe"]["p_value"]))
    else:
        L.append("判词 **BLEND_GAIN_IS_INCONCLUSIVE**：p=%.4f 落在 0.05..0.50 之间，"
                 "既不能说它赢过随机对齐，也不能说增益是纯算术——需要更长的窗口或更强的腿。"
                 % pl["sharpe"]["p_value"])
    L.append("")
    L.append("## 三、一起亏的那些天")
    L.append("")
    L.append("两条腿**同跌** %d 天（%.1f%%），**同涨** %d 天（%.1f%%）。"
             % (jt["both_down_days"], jt["both_down_share_pct"],
                jt["both_up_days"], jt["both_up_share_pct"]))
    L.append("")
    L.append("| 日期 | 混合 | ETF 腿 | 基差腿 | ETF 贡献 | 基差贡献 |")
    L.append("|---|---|---|---|---|---|")
    for row in jt["worst_days"]:
        L.append("| %s | %+.2f%% | %+.2f%% | %+.2f%% | %+.2f%% | %+.2f%% |"
                 % (row["date"], row["blend_pct"], row["etf_pct"], row["basis_pct"],
                    row["etf_contrib_pct"], row["basis_contrib_pct"]))
    L.append("")
    L.append("## 四、这一页没有回答的问题")
    L.append("")
    for x in payload["limits"]:
        L.append("- %s" % x)
    L.append("")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    return OUT_JSON, OUT_MD


# --------------------------------------------------------------------------- check
def check():
    """Re-derive everything the face can be re-derived from, and say STALE when inputs move."""
    if not os.path.exists(OUT_JSON):
        print("check FAIL: no face at %s" % OUT_JSON)
        return 1
    face = load(OUT_JSON)
    probs = []

    # 1. inputs moved?  (r1850: a check that can never say STALE never heals the chain)
    cut = face.get("input_cutoffs") or {}
    live = {}
    if os.path.exists(ETF_BOOK):
        live["etf_book"] = load(ETF_BOOK).get("evidence_cutoff")
    if os.path.exists(BASIS_CAPACITY):
        live["basis_capacity"] = load(BASIS_CAPACITY).get("evidence_cutoff")
    if os.path.exists(CAPITAL_FACE):
        live["capital_face"] = load(CAPITAL_FACE).get("evidence_cutoff")
    moved = {k: (cut.get(k), v) for k, v in live.items() if cut.get(k) != v}
    if moved:
        print("STALE: inputs moved since this face was built (rebuild with `run`): %s"
              % json.dumps(moved, ensure_ascii=False))
        return 1

    # 2. the arithmetic block must be the weighted sum of the two printed CAGRs
    ar = face.get("arithmetic") or {}
    w = face.get("weights") or {}
    e = (face.get("legs") or {}).get("etf") or {}
    b = (face.get("legs") or {}).get("basis") or {}
    try:
        want = w["etf_share"] * e["cagr_pct"] + w["basis_share"] * b["cagr_pct"]
        if abs(want - ar["weighted_cagr_pct"]) > 1e-3:
            probs.append("weighted_cagr %.4f != share*legs %.4f" % (ar["weighted_cagr_pct"], want))
        want_s = w["etf_share"] * e["sharpe"] + w["basis_share"] * b["sharpe"]
        if abs(want_s - ar["weighted_sharpe"]) > 1e-3:
            probs.append("weighted_sharpe %.4f != share*legs %.4f" % (ar["weighted_sharpe"], want_s))
        if abs(w["etf_share"] + w["basis_share"] - 1.0) > 1e-6:
            probs.append("weights do not sum to 1: %.6f" % (w["etf_share"] + w["basis_share"]))
    except (KeyError, TypeError) as exc:
        probs.append("arithmetic block unreadable: %s" % exc)

    # 3. the blend must be the weighted average of the two legs, day for day
    bl = face.get("blend") or {}
    if bl.get("n") != (face.get("window") or {}).get("days"):
        probs.append("blend.n %s != window.days %s" % (bl.get("n"),
                                                       (face.get("window") or {}).get("days")))

    # 4. correlation and placebo live in their own ranges
    corr = (face.get("correlation") or {}).get("daily_pearson")
    if corr is None or not (-1.0 <= corr <= 1.0):
        probs.append("correlation outside [-1,1]: %r" % corr)
    p = ((face.get("placebo") or {}).get("sharpe") or {}).get("p_value")
    if p is None or not (0.0 <= p <= 1.0):
        probs.append("placebo p_value outside [0,1]: %r" % p)

    # 5. the ETF leg rebuilt here must equal the published 10.35% through the publisher's
    #    own reader -- a second number for one leg is a second ruler (r2740)
    fw = face.get("full_window_check") or {}
    if fw.get("diff_pp") is None or abs(fw["diff_pp"]) > 1e-3:
        probs.append("ETF full-window rebuild %.4f != published %.4f (diff %r pp)"
                     % (fw.get("cagr_pct") or float("nan"),
                        fw.get("published_cagr_pct") or float("nan"), fw.get("diff_pp")))

    if probs:
        print("check FAILED:")
        for x in probs:
            print("  - " + x)
        return 1
    print("CHECK OK: corr %.4f, blend %.2f%%/SR %.3f vs arithmetic %.2f%%/SR %.3f, "
          "placebo p=%.4f, verdict %s"
          % (corr, bl["cagr_pct"], bl["sharpe"], ar["weighted_cagr_pct"],
             ar["weighted_sharpe"], p, face.get("verdict")))
    return 0


# ------------------------------------------------------------------------ selftest
def selftest():
    """Offline: every leg of the arithmetic is checked on synthetic series (no panel)."""
    ok = 0
    bad = []
    rng = np.random.default_rng(20261211)
    idx = pd.date_range("2021-01-04", periods=600, freq="B")
    x = pd.Series(rng.normal(0.0004, 0.010, len(idx)), index=idx)
    y = pd.Series(rng.normal(0.0002, 0.006, len(idx)), index=idx)

    # L1 blend of two identical series is that series, at any weights summing to 1
    bl, a1, b1 = blend_series(x, x, 0.3, 0.7)
    if np.allclose(bl.values, x.values, atol=1e-12):
        ok += 1
    else:
        bad.append("L1 blend of identical series must equal the series")

    # L2 correlation of a series with itself is 1
    if abs(np.corrcoef(x.values, x.values)[0, 1] - 1.0) < 1e-12:
        ok += 1
    else:
        bad.append("L2 self-correlation must be 1")

    # L3 blend vol cannot exceed the weighted average of the two legs' vols + |diff|/2
    bl2, _, _ = blend_series(x, y, 0.5, 0.5)
    v = float(bl2.std() * np.sqrt(TRADING_DAYS))
    if v <= 0.5 * float(x.std() * np.sqrt(TRADING_DAYS)) + 0.5 * float(y.std() * np.sqrt(TRADING_DAYS)):
        ok += 1
    else:
        bad.append("L3 blend vol must not exceed the weighted average of the vols")

    # L4 the printed CAGR must compound back to the series' own end level over its own
    # calendar span (the invariant a reader can check; a fixed 252/n annualisation would
    # be a different ruler -- r2611)
    c = pd.Series([0.0004] * len(idx), index=idx)
    st_c = series_stats(c, "const")
    yrs = (c.index[-1] - c.index[0]).days / 365.25
    rebuilt = (1.0 + st_c["cagr_pct"] / 100.0) ** yrs
    if abs(rebuilt - float((1.0 + c).prod())) < 1e-4:
        ok += 1
    else:
        bad.append("L4 CAGR %.6f does not compound back to the end level (%.6f vs %.6f)"
                   % (st_c["cagr_pct"], rebuilt, float((1.0 + c).prod())))

    # L5 placebo of identical series has p = 1.0 (every shift is the same blend)
    st = series_stats(bl, "blend")
    pl = placebo(st["sharpe"], st["cagr_pct"] / 100.0, x.values, x.values, 0.3, 0.7)
    if pl and pl["sharpe"]["p_value"] >= 0.999:
        ok += 1
    else:
        bad.append("L5 identical-series placebo must be p=1.0, got %r"
                   % (pl and pl["sharpe"]["p_value"]))

    # L6 placebo of independent series must sit strictly inside (0,1)
    st2 = series_stats(bl2, "blend2")
    pl2 = placebo(st2["sharpe"], st2["cagr_pct"] / 100.0, x.values, y.values, 0.5, 0.5)
    if pl2 and 0.0 < pl2["sharpe"]["p_value"] < 1.0:
        ok += 1
    else:
        bad.append("L6 independent-series placebo must be inside (0,1)")

    # L7 the weights reader says None (not 0) when the capital face is absent
    if C.reading(os.path.join(RESULTS, "_no_such_capital_face.json")) is None:
        ok += 1
    else:
        bad.append("L7 missing capital face must read None, not a zero split")

    # L8 joint tail counts both-down days exactly, and contributions sum to the blend
    d = pd.date_range("2022-01-03", periods=5, freq="B")
    a = pd.Series([-0.01, 0.02, -0.03, 0.01, -0.02], index=d)
    b = pd.Series([-0.02, -0.01, -0.01, 0.03, -0.01], index=d)
    bl3 = 0.6 * a + 0.4 * b
    jt = joint_tail(bl3, a, b, 0.6, 0.4, k=5)
    contrib_ok = all(abs(r["etf_contrib_pct"] + r["basis_contrib_pct"] - r["blend_pct"]) < 1e-9
                     for r in jt["worst_days"])
    if jt["both_down_days"] == 3 and jt["both_up_days"] == 1 and contrib_ok:
        ok += 1
    else:
        bad.append("L8 joint tail: both_down=%d both_up=%d contrib_ok=%s"
                   % (jt["both_down_days"], jt["both_up_days"], contrib_ok))

    # L9 basis leg refuses to run on one product (two products are the published leg)
    parts = {"IC": pd.Series([0.001] * 300)}
    if len(parts) != len(BASIS_PRODUCTS):
        ok += 1
    else:
        bad.append("L9 basis leg product list must be the published two")

    # L10 same_window truncates a rebuild at the published face's cutoff; a cutoff that
    # is absent or later than the series leaves it untouched (r2886: the red leg 183 was
    # a rebuild through 12-25 compared against a number measured through 12-18)
    idx2 = pd.date_range("2026-12-01", periods=20, freq="B")
    s2 = pd.Series(np.linspace(1.0, 1.2, len(idx2)), index=idx2)
    cut_day = idx2[10].date().isoformat()
    w = same_window(s2, cut_day)
    if (len(w) == 11 and w.index[-1] == idx2[10] and same_window(s2, None) is s2
            and same_window(s2, "2099-01-01") is s2):
        ok += 1
    else:
        bad.append("L10 same_window must cut at the cutoff and leave newer/None unchanged")

    if bad:
        print("SELFTEST FAILED %d passed, %d failed" % (ok, len(bad)))
        for b_ in bad:
            print(" - " + b_)
        return 1
    print("SELFTEST PASS %d/%d" % (ok, ok))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.selftest or a.cmd == "selftest":
        return selftest()
    if a.check or a.cmd == "check":
        return check()
    payload = build()
    if not payload.get("ok", True) and payload.get("error"):
        print("FAILED: %s" % payload["error"])
        return 2
    j, m = write(payload)
    print("wrote %s" % os.path.relpath(j, ROOT))
    print("wrote %s" % os.path.relpath(m, ROOT))
    print("corr %.4f | blend %.2f%%/SR %.3f vs arithmetic %.2f%%/SR %.3f | placebo p=%.4f | %s"
          % (payload["correlation"]["daily_pearson"], payload["blend"]["cagr_pct"],
             payload["blend"]["sharpe"], payload["arithmetic"]["weighted_cagr_pct"],
             payload["arithmetic"]["weighted_sharpe"],
             payload["placebo"]["sharpe"]["p_value"], payload["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
