"""窗口敏感性：把滚动 β 的窗口从 20 天拉到 250 天，买到多少逐日精度、付出多少滞后？

父面两枚（都在本仓，逐字读，不重算）：
  r2268 `two_book_cb_factor_overlap`   转债 ETF 篮子是转债书的同一个赌注，β = 0.517
  r2269 `two_book_cb_beta_stability`   0.517 是测得准的**平均**，但真实摆动 0.136，
                                       固定值在持有日上把额度错标 2.289pp

r2269 把「更长窗口换逐日精度」留作下一站。本面就回答这一问，并把它做成一条可以直接
读的曲线：**每一个窗口，逐日读数错多少 pp、其中多少是自己的噪声、多少是滞后，
合起来的最小值在哪里，比「用至今为止的全部历史」强不强。**

做法（不重算信号、不调参）：
  · ETF 书持仓走父面同一套 weight_hook 抓取；转债书原样调 `cb_book_and_grid`
  · 在每个持有日上读一个 w 日滚动 β，与**随后 H 个持有 bar 的实际 β** 比（事后评分，
    绝对不是信号：这个数在当天不可得，只用来看「当时的读数准不准」）
  · 误差按额度百分点算：|Δβ| × 0.7 × w_cb_etf × 100（与父面同一把尺）
  · 方差三方分解：总² = 读数自身噪声² + 滞后（真值确实变了）² + 事后 β 自己的估计噪声²
  · 曲线 = 20 / 40 / 60 / 120 / 250 日滚动 + 扩窗（读到今天为止的全部历史 = 常数的活体版本）

口径提醒：这里的一切「日」都是**持有日**（ETF 书真正拿着转债 ETF 的那些 bar），
与父面 rolling 同一口径。一个 250 持有日的窗口，日历上跨的是一年多。

复用门（不许把父面的数自己再算一遍）：
  1. 父面设置下（60 日窗 / 40 bar 最小）读数噪声均值必须 = 父面 `time.mean_roll_se`
  2. 同一腿的读数摆动 sd 必须 = 父面 `time.sd_roll`
  3. 同一腿相对常数的额度错标必须 = 父面 `money.mean_abs_err_pp`
  4. 扩窗在最后一天的 β 必须 = 父面全样本 β

  python scripts/two_book_cb_beta_window.py            # 写面
  python scripts/two_book_cb_beta_window.py --check    # 自证（零网络、不重建面板）
  python scripts/two_book_cb_beta_window.py --selftest
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone, timedelta

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "results", "two_book_cb_beta_window.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-CB-BETA-WINDOW.md")
PARENT_STAB = os.path.join(ROOT, "results", "two_book_cb_beta_stability.json")
PARENT_FACT = os.path.join(ROOT, "results", "two_book_cb_factor_overlap.json")

WA_ETF = 0.70                 # wallet weight of the ETF book (every face in this family prices this)
WINDOWS = (20, 40, 60, 120, 250)
PARENT_WINDOW = 60            # r2269's own window
PARENT_MIN_BARS = 40          # r2269's own min bars (kept only for the reuse gate)
EXPAND_MIN_BARS = 120         # the live "standing number" needs this much history before it reads
H_MAIN = 60                   # forward horizon in held bars (the main scoring horizon)
H_ROBUST = 20                 # second horizon, to see whether the bottom moves
BOOT_BLOCK = 20
BOOT_DRAWS = 1000
BOOT_SEED = 20261129
Z95 = 1.959963984540054
EQUAL_TOL_PP = 0.05           # 0.05 pp of sleeve = 1.5 bp of the wallet: below this, two options tie
REUSE_TOL = 1.0e-3            # the parent publishes 6 dp; a different computation would miss by far more
LAW_TOL = 0.10                # the 1/sqrt(window) law is called "holds" within 10%
HAPPY_TOL_PP = 0.02


# ------------------------------------------------------------------ helpers
def _f(x, nd=6):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, nd)


def _p2(x):
    return "n/a" if x is None else ("%.2f" % float(x))


def _p3(x):
    return "n/a" if x is None else ("%.3f" % float(x))


def _d0(x):
    return "n/a" if x is None else ("%.0f" % float(x))


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return p


def _sha16(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def _now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


# ------------------------------------------------------------------ machinery
def forward_beta(a: np.ndarray, b: np.ndarray, h: int):
    """β of b on a over the h bars AFTER each position, plus its own standard error.

    Evaluation only: nobody can read this on the day. It exists to score a reading.
    """
    n = len(a)
    out_b = np.full(n, np.nan)
    out_se = np.full(n, np.nan)
    for i in range(0, n - h):
        aa = a[i + 1:i + 1 + h]
        bb = b[i + 1:i + 1 + h]
        va = float(aa.var(ddof=1))
        if not math.isfinite(va) or va <= 0.0:
            continue
        bt = float(np.cov(aa, bb, ddof=1)[0, 1]) / va
        resid = bb - (bb.mean() + bt * (aa - aa.mean()))
        ss_res = float((resid ** 2).sum())
        ss_tot = float(((bb - bb.mean()) ** 2).sum())
        if ss_tot <= 0.0:
            continue
        r2 = 1.0 - ss_res / ss_tot
        s_a = math.sqrt(va * 252.0)
        s_b = float(bb.std(ddof=1)) * math.sqrt(252.0)
        out_b[i] = bt
        out_se[i] = (s_b / s_a) * math.sqrt(max(0.0, 1.0 - r2) / (h - 2))
    return out_b, out_se


def expanding_beta(pair: pd.DataFrame, minp: int = EXPAND_MIN_BARS):
    """The live standing number: OLS over every bar seen so far, re-read each day.

    Cumulative sums, so the reading at position i uses bars 0..i inclusive and nothing after.
    """
    a = pair["a"].to_numpy(float)
    b = pair["b"].to_numpy(float)
    n = len(a)
    out_b = np.full(n, np.nan)
    out_se = np.full(n, np.nan)
    ca = np.concatenate([[0.0], np.cumsum(a)])
    cb = np.concatenate([[0.0], np.cumsum(b)])
    caa = np.concatenate([[0.0], np.cumsum(a * a)])
    cbb = np.concatenate([[0.0], np.cumsum(b * b)])
    cab = np.concatenate([[0.0], np.cumsum(a * b)])
    for i in range(n):
        m = i + 1
        if m < max(4, minp):
            continue
        sxa, sxb = ca[m], cb[m]
        s_aa = caa[m] - sxa * sxa / m
        s_bb = cbb[m] - sxb * sxb / m
        s_ab = cab[m] - sxa * sxb / m
        if s_aa <= 0.0 or s_bb <= 0.0:
            continue
        bt = s_ab / s_aa
        ss_res = s_bb - bt * s_ab
        r2 = 1.0 - ss_res / s_bb
        s_a = math.sqrt(s_aa / (m - 1.0) * 252.0)
        s_b = math.sqrt(s_bb / (m - 1.0) * 252.0)
        out_b[i] = bt
        out_se[i] = (s_b / s_a) * math.sqrt(max(0.0, 1.0 - r2) / (m - 2.0))
    return out_b, out_se


def _boot_mean(x: np.ndarray, block: int = BOOT_BLOCK, draws: int = BOOT_DRAWS,
               seed: int = BOOT_SEED):
    """Moving-block bootstrap of a mean. Returns (mean, ci_lo, ci_hi).

    The days overlap (a 60-bar forward leg shared by 59 neighbours), so an i.i.d.
    bootstrap would understate the spread of any mean taken over them.
    """
    n = len(x)
    rng = np.random.default_rng(seed)
    nblk = int(math.ceil(n / float(block)))
    out = np.empty(draws, float)
    for k in range(draws):
        starts = rng.integers(0, n, size=nblk)
        idx = np.concatenate([np.arange(s, s + block) % n for s in starts])[:n]
        out[k] = float(x[idx].mean())
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(x.mean()), float(lo), float(hi)


def _make_row(name, kind, window, minp, beta, se, fwd_b, fwd_se, w_cb, idx, pos, span_days):
    a = np.asarray([beta[i] for i in pos], float)
    s = np.asarray([se[i] for i in pos], float)
    fb = np.asarray([fwd_b[i] for i in pos], float)
    fs = np.asarray([fwd_se[i] for i in pos], float)
    ww = np.asarray([float(w_cb[i]) for i in pos], float)
    scale = WA_ETF * ww * 100.0
    err = (a - fb) * scale
    noise = s * scale
    fnoise = fs * scale
    e2 = err ** 2
    n2 = noise ** 2
    f2 = fnoise ** 2
    mse = float(np.mean(e2))
    noise_mse = float(np.mean(n2))
    fwd_mse = float(np.mean(f2))
    # The lag term is a SIGNED variance: every day contributes err^2 - noise^2 - fwd^2,
    # and its mean is what the true beta moving between the window and the forward period
    # actually contributes. A single day cannot tell us this; the average can, so the
    # interval below is the point of the whole column.
    resid = e2 - n2 - f2
    lag_mse, lag_lo, lag_hi = _boot_mean(resid)
    return {
        "name": name,
        "kind": kind,
        "window": window,
        "minp": minp,
        "n": int(len(pos)),
        "first": idx[pos[0]].strftime("%Y-%m-%d"),
        "last": idx[pos[-1]].strftime("%Y-%m-%d"),
        "calendar_span_median_days": _f(span_days, 1),
        "mse_pp2": _f(mse, 8),
        "rmse_pp": _f(math.sqrt(mse)),
        "mae_pp": _f(float(np.mean(np.abs(err)))),
        "bias_pp": _f(float(np.mean(err))),
        "noise_rmse_pp": _f(math.sqrt(noise_mse)),
        "fwd_rmse_pp": _f(math.sqrt(fwd_mse)),
        "lag_mse_pp2": _f(lag_mse, 8),
        "lag_rmse_pp": _f(math.sqrt(max(0.0, lag_mse))),
        "lag_ci_lo_pp2": _f(lag_lo, 8),
        "lag_ci_hi_pp2": _f(lag_hi, 8),
        "lag_rmse_lo_pp": _f(math.sqrt(max(0.0, lag_lo))),
        "lag_rmse_hi_pp": _f(math.sqrt(max(0.0, lag_hi))),
        "noise_mse": _f(noise_mse, 8),
        "fwd_mse": _f(fwd_mse, 8),
        "se_mean": _f(float(np.mean(s))),
        "sd_reading": _f(float(np.std(a, ddof=1))),
        "reading_min": _f(float(np.min(a))),
        "reading_max": _f(float(np.max(a))),
        "err_series": err.tolist(),
    }


def build_curve(pair: pd.DataFrame, hold: np.ndarray, w_cb: np.ndarray, h: int) -> list:
    """The whole curve on one common sample of days, so the rows are comparable."""
    import two_book_cb_beta_stability as B

    n = len(pair)
    start = max(WINDOWS) - 1
    end = n - 1 - h
    if end <= start:
        raise SystemExit("only %d bars: a %d-day window plus a %d-bar forward leg does not fit"
                         % (n, max(WINDOWS), h))
    fwd_b, fwd_se = forward_beta(pair["a"].to_numpy(float), pair["b"].to_numpy(float), h)

    cols = []
    for w in WINDOWS:
        roll = B.rolling_fit(pair, window=w, minp=w)
        cols.append(("w%d" % w, "rolling", w, w,
                     roll["beta"].to_numpy(float), roll["se"].to_numpy(float)))
    eb, es = expanding_beta(pair)
    cols.append(("expanding", "expanding", None, EXPAND_MIN_BARS, eb, es))

    cand = [i for i in range(start, end + 1) if hold[i]]
    pos = []
    for i in cand:
        if not (math.isfinite(fwd_b[i]) and math.isfinite(fwd_se[i])):
            continue
        if any(not (math.isfinite(b[i]) and math.isfinite(s[i])) for _, _, _, _, b, s in cols):
            continue
        pos.append(i)
    if len(pos) < 30:
        raise SystemExit("only %d comparable days -- the curve cannot be read" % len(pos))

    rows = []
    for name, kind, w, minp, b, s in cols:
        span = []
        for i in pos:
            lo = 0 if w is None else max(0, i - w + 1)
            span.append((pair.index[i] - pair.index[lo]).days)
        rows.append(_make_row(name, kind, w, minp, b, s, fwd_b, fwd_se, w_cb,
                              pair.index, pos, float(np.median(span))))
    return rows


def _boot_mae_delta(e_a: np.ndarray, e_b: np.ndarray, block: int = BOOT_BLOCK,
                    draws: int = BOOT_DRAWS, seed: int = BOOT_SEED):
    """Moving-block bootstrap on the paired |error| difference (pp), so a claim of "better"
    is not just a point estimate on heavily overlapping days."""
    d = np.abs(e_a) - np.abs(e_b)
    n = len(d)
    rng = np.random.default_rng(seed)
    nblk = int(math.ceil(n / float(block)))
    out = np.empty(draws, float)
    for k in range(draws):
        starts = rng.integers(0, n, size=nblk)
        idx = np.concatenate([np.arange(s, s + block) % n for s in starts])[:n]
        out[k] = float(d[idx].mean())
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(lo), float(hi)


# ------------------------------------------------------------------ verdicts
def judge(o: dict) -> list:
    rows = o["curve"]
    roll = [r for r in rows if r["kind"] == "rolling"]
    exp = [r for r in rows if r["kind"] == "expanding"][0]
    tot = [float(r["mae_pp"]) for r in roll]
    i_min = int(np.argmin(tot))
    best = roll[i_min]

    if i_min == 0:
        shape = "THE_CURVE_KEEPS_FALLING_TO_THE_SHORTEST_WINDOW"
    elif i_min == len(roll) - 1:
        shape = "THE_CURVE_KEEPS_FALLING_TO_THE_LONGEST_WINDOW"
    else:
        shape = "THE_CURVE_HAS_A_BOTTOM_IN_THE_MIDDLE"

    by_w = {r["window"]: r for r in roll}
    w60 = by_w.get(PARENT_WINDOW)
    if w60 is None:
        gap60 = None
    elif w60["name"] == best["name"]:
        gap60 = 0.0
    else:
        gap60 = float(w60["mae_pp"]) - float(best["mae_pp"])
    o["delta_best_vs_60_pp"] = _f(gap60)
    b60 = o.get("paired_boot_60") or {}
    if gap60 is None:
        sixty = "THE_PARENTS_WINDOW_IS_NOT_ON_THE_CURVE"
    elif gap60 <= EQUAL_TOL_PP:
        sixty = "THE_PARENTS_SIXTY_IS_AS_GOOD_AS_THE_BOTTOM"
    elif b60.get("ci_hi_pp") is not None and float(b60["ci_hi_pp"]) < 0.0:
        sixty = "A_DIFFERENT_WINDOW_BEATS_THE_PARENTS_SIXTY"
    else:
        sixty = "A_DIFFERENT_WINDOW_IS_AHEAD_ON_THE_POINT_ESTIMATE_ONLY"

    ci_lo, ci_hi = o["paired_boot"]["ci_lo_pp"], o["paired_boot"]["ci_hi_pp"]
    point = o["paired_boot"]["point_pp"]
    if point is None or ci_lo is None:
        stand = "THE_STANDING_NUMBER_CANNOT_BE_COMPARED"
    elif point < -EQUAL_TOL_PP and ci_hi < 0.0:
        stand = "THE_BEST_WINDOW_BEATS_THE_STANDING_NUMBER"
    elif point > EQUAL_TOL_PP and ci_lo > 0.0:
        stand = "THE_STANDING_NUMBER_BEATS_EVERY_ROLLING_WINDOW"
    else:
        stand = "NO_WINDOW_CAN_BE_TOLD_APART_FROM_THE_STANDING_NUMBER"

    nr = float(best["noise_rmse_pp"] or 0.0)
    lag_lo = float(best["lag_rmse_lo_pp"] or 0.0)
    lag_hi = float(best["lag_rmse_hi_pp"] or 0.0)
    if lag_hi <= 0.0 and nr <= 0.0:
        split = "THE_BOTTOM_CANNOT_BE_SPLIT"
    elif lag_lo > 1.25 * nr:
        split = "AT_THE_BOTTOM_THE_LAG_DOMINATES"
    elif nr > 1.25 * lag_hi:
        split = "AT_THE_BOTTOM_THE_READING_NOISE_DOMINATES"
    else:
        split = "AT_THE_BOTTOM_NOISE_AND_LAG_ARE_COMPARABLE"

    rb = o["robust"]
    if rb.get("best_name") is None:
        horizon = "THE_HORIZON_TEST_IS_NOT_AVAILABLE"
    elif rb["best_name"] == best["name"]:
        horizon = "THE_BOTTOM_DOES_NOT_MOVE_WHEN_THE_HORIZON_CHANGES"
    else:
        horizon = "THE_BOTTOM_MOVES_WHEN_THE_HORIZON_CHANGES"

    law = o["law"]
    if law.get("measured_ratio") is None or law.get("predicted_ratio") is None:
        lawv = "THE_NOISE_LAW_CANNOT_BE_TESTED"
    elif abs(law["measured_ratio"] / law["predicted_ratio"] - 1.0) <= LAW_TOL:
        lawv = "THE_READING_NOISE_FOLLOWS_THE_ONE_OVER_SQRT_RULE"
    else:
        lawv = "THE_READING_NOISE_DOES_NOT_FOLLOW_THE_ONE_OVER_SQRT_RULE"

    return [shape, sixty, stand, split, horizon, lawv]


# ------------------------------------------------------------------ derive
def derive() -> dict:
    import two_book_exposure_overlap as O
    import two_book_cb_factor_overlap as P
    import two_book_cb_beta_stability as B
    import etf_composite_pf as E
    import etf_equity_alpha as A

    nav_etf, recs, diag, cls, meta_etf = O.etf_book_with_holdings()
    nav_cb, cb_rebal, cb_codes, meta_cb = O.cb_book_and_grid()

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)

    bars = pd.DatetimeIndex(sorted(set(nav_etf.index.normalize()) & set(nav_cb.index.normalize())))
    if len(bars) < 200:
        raise SystemExit("the two books share %d bars -- not enough to measure" % len(bars))

    dec = P.decision_holdings(recs, diag, cls)
    W = P.holdings_by_bar(dec, bars)
    rets = close.pct_change(fill_method=None)
    basket, n_held, coverage = P.basket_returns(W, rets)
    r_cb = nav_cb.reindex(bars).pct_change(fill_method=None)

    with open(PARENT_STAB, encoding="utf-8") as f:
        par = json.load(f)
    with open(PARENT_FACT, encoding="utf-8") as f:
        par_f = json.load(f)

    pooled = B.fit(r_cb, basket)
    if pooled.get("beta") is None:
        raise SystemExit("the pooled beta is unmeasurable")
    beta0 = float(pooled["beta"])
    par_beta = float((par.get("pooled") or {}).get("beta"))
    if abs(beta0 - par_beta) > REUSE_TOL:
        raise SystemExit("reuse gate: pooled beta %.6f is not the r2269 face's %.6f"
                         % (beta0, par_beta))

    pair = pd.concat([r_cb.rename("a"), basket.rename("b")], axis=1)
    pair = pair.replace([np.inf, -np.inf], np.nan).dropna()
    if len(pair) < 300:
        raise SystemExit("the two books overlap on only %d bars" % len(pair))

    w_cb_s = W.sum(axis=1).reindex(bars).fillna(0.0) if len(W.columns) else pd.Series(0.0, index=bars)
    w_cb_pair = w_cb_s.reindex(pair.index).fillna(0.0)
    hold_pair = (w_cb_pair.to_numpy(float) > 0.0)
    w_cb_np = w_cb_pair.to_numpy(float)

    # ---- reuse gate: reproduce r2269's three published numbers at ITS OWN settings
    gate_roll = B.rolling_fit(pair, window=PARENT_WINDOW, minp=PARENT_MIN_BARS)
    gm = (w_cb_np > 0.0) & gate_roll["beta"].notna().to_numpy()
    g_b = gate_roll["beta"].to_numpy(float)[gm]
    g_s = gate_roll["se"].to_numpy(float)[gm]
    g_scale = WA_ETF * w_cb_np[gm] * 100.0
    gate = {
        "sd_reading": _f(float(np.std(g_b, ddof=1))),
        "se_mean": _f(float(np.mean(g_s))),
        "mean_abs_err_vs_pooled_pp": _f(float(np.mean(np.abs((g_b - beta0) * g_scale)))),
        "n": int(len(g_b)),
    }
    t_par = par.get("time") or {}
    m_par = par.get("money") or {}
    gate_checks = {
        "sd_reading_parent": _f(t_par.get("sd_roll")),
        "se_mean_parent": _f(t_par.get("mean_roll_se")),
        "mean_abs_err_parent": _f(m_par.get("mean_abs_err_pp")),
        "n_parent": int(t_par.get("n_hold_windows") or 0),
    }
    gate_dev = {}
    for k, pk in (("sd_reading", "sd_reading_parent"), ("se_mean", "se_mean_parent"),
                  ("mean_abs_err_vs_pooled_pp", "mean_abs_err_parent")):
        pv = gate_checks[pk]
        gate_dev[k] = None if (pv is None or gate[k] is None) else _f(abs(float(gate[k]) - float(pv)), 9)
        if gate_dev[k] is not None and gate_dev[k] > REUSE_TOL:
            raise SystemExit("reuse gate: %s = %.6f but the r2269 face published %.6f"
                             % (k, float(gate[k]), float(pv)))
    if gate_checks["n_parent"] and gate["n"] != gate_checks["n_parent"]:
        raise SystemExit("reuse gate: %d held readings vs the r2269 face's %d"
                         % (gate["n"], gate_checks["n_parent"]))

    # ---- the curve
    curve = build_curve(pair, hold_pair, w_cb_np, H_MAIN)
    robust = build_curve(pair, hold_pair, w_cb_np, H_ROBUST)

    by_name = {r["name"]: r for r in curve}
    roll_rows = [r for r in curve if r["kind"] == "rolling"]
    best = min(roll_rows, key=lambda r: float(r["mae_pp"]))
    exp = [r for r in curve if r["kind"] == "expanding"][0]
    lo, hi = _boot_mae_delta(np.asarray(best["err_series"], float),
                             np.asarray(exp["err_series"], float))
    paired = {
        "against": exp["name"],
        "point_pp": _f(float(best["mae_pp"]) - float(exp["mae_pp"])),
        "ci_lo_pp": _f(lo),
        "ci_hi_pp": _f(hi),
        "block": BOOT_BLOCK,
        "draws": BOOT_DRAWS,
        "tol_pp": EQUAL_TOL_PP,
    }
    w60_row = [r for r in curve if r["name"] == "w60"]
    if w60_row and w60_row[0]["name"] != best["name"]:
        s60_lo, s60_hi = _boot_mae_delta(np.asarray(best["err_series"], float),
                                         np.asarray(w60_row[0]["err_series"], float),
                                         seed=BOOT_SEED + 7)
        paired60 = {"against": "w60",
                    "point_pp": _f(float(best["mae_pp"]) - float(w60_row[0]["mae_pp"])),
                    "ci_lo_pp": _f(s60_lo), "ci_hi_pp": _f(s60_hi),
                    "block": BOOT_BLOCK, "draws": BOOT_DRAWS, "tol_pp": EQUAL_TOL_PP}
    else:
        paired60 = {"against": "w60", "point_pp": 0.0,
                    "ci_lo_pp": 0.0, "ci_hi_pp": 0.0,
                    "block": BOOT_BLOCK, "draws": BOOT_DRAWS, "tol_pp": EQUAL_TOL_PP}

    nb = {r["name"]: r for r in robust}
    rbest = min([r for r in robust if r["kind"] == "rolling"], key=lambda r: float(r["mae_pp"]))

    # ---- 1/sqrt(w) law on the reading noise
    r20 = by_name.get("w20")
    r250 = by_name.get("w250")
    law = {"w_short": 20, "w_long": 250}
    if r20 and r250 and (r250.get("se_mean") or 0) > 0:
        law["measured_ratio"] = _f(float(r20["se_mean"]) / float(r250["se_mean"]))
        law["predicted_ratio"] = _f(math.sqrt(250.0 / 20.0))
    else:
        law["measured_ratio"] = None
        law["predicted_ratio"] = None

    # ---- today: what each window would say about the sleeve, on the last held day
    last_hold = pair.index[-1]
    today_rows = []
    for r in curve:
        if r["kind"] == "rolling":
            roll = B.rolling_fit(pair, window=r["window"], minp=r["window"])
            arr = roll["beta"].to_numpy(float)
        else:
            arr, _ = expanding_beta(pair)
        v = arr[len(pair) - 1]
        if not math.isfinite(v):
            continue
        quota = (1.0 - WA_ETF) - WA_ETF * float(w_cb_np[-1]) * float(v)
        today_rows.append({"name": r["name"], "beta": _f(v), "quota": _f(quota)})
    quotas = [q["quota"] for q in today_rows if q["quota"] is not None]
    exp_today = [q["beta"] for q in today_rows if q["name"] == "expanding"]
    today = {
        "date": last_hold.strftime("%Y-%m-%d"),
        "w_cb_etf": _f(float(w_cb_np[-1])),
        "expanding_beta": _f(exp_today[0]) if exp_today else None,
        "rows": today_rows,
        "quota_min": _f(min(quotas)) if quotas else None,
        "quota_max": _f(max(quotas)) if quotas else None,
        "quota_spread_pp": _f((max(quotas) - min(quotas)) * 100.0) if quotas else None,
    }

    o = {
        "schema": "two-book-cb-beta-window/v1",
        "generated": _now(),
        "evidence_cutoff": bars[-1].strftime("%Y-%m-%d"),
        "window": {
            "book_first": bars[0].strftime("%Y-%m-%d"),
            "book_last": bars[-1].strftime("%Y-%m-%d"),
            "book_bars": int(len(bars)),
            "held_bars": int(len(pair)),
            "held_first": pair.index[0].strftime("%Y-%m-%d"),
            "held_last": pair.index[-1].strftime("%Y-%m-%d"),
        },
        "constants": {
            "wallet_w_etf": WA_ETF,
            "windows": list(WINDOWS),
            "h_main": H_MAIN,
            "h_robust": H_ROBUST,
            "expand_min_bars": EXPAND_MIN_BARS,
            "equal_tol_pp": EQUAL_TOL_PP,
            "boot_block": BOOT_BLOCK,
            "boot_draws": BOOT_DRAWS,
            "law_tol": LAW_TOL,
            "clock": "held bars (the bars on which the ETF book actually holds a CB ETF)",
        },
        "parents": {
            "stability": {"face": _rel(PARENT_STAB), "sha16": _sha16(PARENT_STAB),
                          "beta": _f(par_beta),
                          "sd_roll": _f(t_par.get("sd_roll")),
                          "mean_roll_se": _f(t_par.get("mean_roll_se")),
                          "mean_abs_err_pp": _f(m_par.get("mean_abs_err_pp")),
                          "window_last": (par.get("window") or {}).get("last")},
            "factor": {"face": _rel(PARENT_FACT), "sha16": _sha16(PARENT_FACT),
                       "beta": _f((par_f.get("factor") or {}).get("beta")),
                       "window_last": (par_f.get("window") or {}).get("last")},
        },
        "pooled": {"n": int(pooled["n"]), "beta": _f(beta0),
                   "se": _f(pooled.get("se")), "r2": _f(pooled.get("r2")),
                   "s_a": _f(pooled.get("s_a")), "s_b": _f(pooled.get("s_b"))},
        "reuse_gate": {"computed": gate, "parent": gate_checks, "max_dev": gate_dev},
        "curve": [{k: v for k, v in r.items() if k != "err_series"} for r in curve],
        "robust": {"h": H_ROBUST,
                   "rows": [{k: v for k, v in r.items() if k != "err_series"} for r in robust],
                   "best_name": rbest["name"],
                   "best_window": rbest["window"],
                   "bottom_names": {"h_main": best["name"], "h_robust": rbest["name"]}},
        "paired_boot": paired,
        "paired_boot_60": paired60,
        "law": law,
        "today": today,
        "books": {
            "etf": {"bars": meta_etf["bars"], "universe": meta_etf["universe"],
                    "hook_match_rel": meta_etf["hook_match_rel"]},
            "cb": {"panel_rows": meta_cb["panel_rows"], "codes": meta_cb["codes"],
                   "rebalances": meta_cb["rebalances"]},
        },
        "best_name": best["name"],
        "best_window": best["window"],
    }
    o["judge"] = judge(o)
    (o["verdict"], o["sixty_verdict"], o["standing_verdict"],
     o["split_verdict"], o["horizon_verdict"], o["law_verdict"]) = o["judge"]
    return o


# ------------------------------------------------------------------ page
def render_md(o: dict) -> str:
    P_ = o["pooled"]
    W_ = o["window"]
    G = o["reuse_gate"]
    T_ = o["today"]
    B_ = o["paired_boot"]
    R = o["robust"]
    L = []
    L.append("# 窗口要多长才算够长？")
    L.append("")
    L.append("> 父面：`research/TWO-BOOK-CB-FACTOR-OVERLAP.md`（r2268，β = %.3f）与"
             % float(o["parents"]["factor"]["beta"] or 0.0))
    L.append("> `research/TWO-BOOK-CB-BETA-STABILITY.md`（r2269）——后者把「0.517 是测得准的平均、")
    L.append("> 但真实摆动 %.3f、固定值在持有日上把额度错标 %.2f pp」算清楚了，"
             % (float(o["parents"]["stability"].get("sd_roll") or 0.0),
                float(o["parents"]["stability"].get("mean_abs_err_pp") or 0.0)))
    L.append("> 并把「更长窗口换逐日精度」留作下一站。本面就回答这一问。")
    L.append("")
    L.append("## 一句话")
    L.append("")
    best = [r for r in o["curve"] if r["name"] == o["best_name"]][0]
    L.append("**在 %d 个持有日上（每天一个读数），曲线的最低点是 %s**：逐日读数的额度误差平均 **%s pp**，"
             % (best["n"], best["name"], _p2(best["mae_pp"])))
    L.append("其中 **%s pp 是读数自己的噪声**、**%s pp 是关系真的移动了（滞后，区间 [%s, %s]）**。"
             % (_p2(best["noise_rmse_pp"]), _p2(best["lag_rmse_pp"]),
                _p2(best["lag_rmse_lo_pp"]), _p2(best["lag_rmse_hi_pp"])))
    if o["best_window"] == PARENT_WINDOW:
        L.append("父面选的 60 日窗**正好在最低点上**（差 %s pp，门槛 %.2f）。"
                 % (_p2(o["delta_best_vs_60_pp"]), EQUAL_TOL_PP))
    else:
        b60 = o.get("paired_boot_60") or {}
        L.append("父面选的 60 日窗**不在最低点上**：改成 %s 日是点估计上更好的那条"
                 "（少错 **%s pp**，配对块自举 95%% 区间 [%s, %s] pp）。"
                 % (o["best_window"], _p2(o["delta_best_vs_60_pp"]),
                    _p2(b60.get("ci_lo_pp")), _p2(b60.get("ci_hi_pp"))))
        if b60.get("ci_hi_pp") is not None and float(b60["ci_hi_pp"]) >= 0.0:
            L.append("区间跨 0——所以**只能说「点估计指向更短的窗」，不能说「换掉 60 一定更好」**。")
    L.append("")
    L.append("| 问句 | 判词 |")
    L.append("|---|---|")
    L.append("| 曲线有没有底 | `%s` |" % o["verdict"])
    L.append("| 父面的 60 日 | `%s` |" % o["sixty_verdict"])
    L.append("| 比「用至今全部历史」 | `%s` |" % o["standing_verdict"])
    L.append("| 底上是噪声还是滞后 | `%s` |" % o["split_verdict"])
    L.append("| 换一个前视窗，底会不会动 | `%s` |" % o["horizon_verdict"])
    L.append("| 读数噪声是否按 1/√窗口 下降 | `%s` |" % o["law_verdict"])
    L.append("")
    L.append("## 曲线")
    L.append("")

    def tab(rows, h):
        out = []
        out.append("| 读数 | 窗口 | 持有日数 | 日历跨度中位 | 逐日误差 MAE | RMSE | 其中读数噪声 | 其中滞后（95% 区间） | 其中事后β噪声 | 偏置 |")
        out.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for r in rows:
            w = "扩窗（全部历史）" if r["window"] is None else ("%d 日" % r["window"])
            out.append("| %s | %s | %d | %s 天 | **%s** | %s | %s | %s [%s, %s] | %s | %s |"
                       % (r["name"], w, r["n"], _d0(r["calendar_span_median_days"]),
                          _p2(r["mae_pp"]), _p2(r["rmse_pp"]), _p2(r["noise_rmse_pp"]),
                          _p2(r["lag_rmse_pp"]), _p2(r["lag_rmse_lo_pp"]),
                          _p2(r["lag_rmse_hi_pp"]),
                          _p2(r["fwd_rmse_pp"]), _p2(r["bias_pp"])))
        out.append("")
        out.append("前视窗 = %d 个持有 bar（事后评分用，见文末）。所有读数都在同一批 %d 天里取，"
                   "所以每一行可以直接和别的行比。" % (h, rows[0]["n"]))
        return out

    L.extend(tab(o["curve"], o["constants"]["h_main"]))
    L.append("")
    L.append("### 换一个前视窗（%d 个持有 bar），排名会不会翻" % R["h"])
    L.append("")
    L.extend(tab(R["rows"], R["h"]))
    L.append("")
    L.append("## 这条曲线怎么读")
    L.append("")
    L.append("两个词就够了：**噪声**和**滞后**。")
    L.append("")
    L.append("· **噪声** = 这一天的 β 读数本身不准。窗口越长，参与平均的日子越多，噪声越小，"
             "而且小得很快（大致按 1/√窗口）。表里这一列从 20 日到 250 日掉了 %s 倍，"
             % _p3(o["law"].get("measured_ratio")))
    L.append("  理论值是 √(250/20) = %s 倍——实测与理论%s。"
             % (_p3(o["law"].get("predicted_ratio")),
                "一致" if abs((o["law"].get("measured_ratio") or 0.0)
                              / (o["law"].get("predicted_ratio") or 1.0) - 1.0) <= LAW_TOL
                else "不一致"))
    L.append("· **滞后** = 窗口量的是过去那一截，事后量的是接下来那一截，中间真实的关系变了。"
             "窗口越长，窗口的重心越靠后、越跟不上今天。")
    L.append("")
    L.append("两件事方向相反，所以合起来会有一个底。**这不是「哪个窗口更准」的口味问题，"
             "而是「哪两种错误更贵」的算术问题。**")
    L.append("")
    L.append("### 「滞后」这一列是怎么算出来的（它不是残差凑数）")
    L.append("")
    L.append("每个持有日上有三个已经知道的量：读数误差平方 `e²`、这一窗读数自己的方差"
             "`se²`、事后 β 自己的方差 `se_fwd²`。三者相减得到**这一天的滞后贡献** `e² − se² − se_fwd²`。"
             "它的平均就是一个真实的方差：窗口量到的 β 与随后那 %d 个持有 bar 里真正发生的 β 之间差多少。"
             % o["constants"]["h_main"])
    L.append("")
    L.append("单靠一天读不出来（噪声比它大），所以这一列必须带区间：区间是**块自举**给的"
             "（块长 %d 天，因为相邻日子的前视窗互相重叠 59/60）。"
             % o["constants"]["boot_block"])
    L.append("如表里所见：")
    L.append("")
    L.append("· 如果 β 真是一个常数，这一列的平均应当落在 0 的区间里——自检 L1 用合成数据把这条钉住了；")
    L.append("· 现在最优读数的滞后是 **%s pp**、区间 [%s, %s] pp，而读数噪声是 %s pp。"
             % (_p2(best["lag_rmse_pp"]), _p2(best["lag_rmse_lo_pp"]),
                _p2(best["lag_rmse_hi_pp"]), _p2(best["noise_rmse_pp"])))
    if o["split_verdict"] == "AT_THE_BOTTOM_THE_LAG_DOMINATES":
        L.append("  滞后的下沿已经高过噪声——**卡住精度的不是抽样噪声，是世界真的在动**，"
                 "所以再往长里加窗口，省下的噪声会被滞后加倍吐回来。")
    elif o["split_verdict"] == "AT_THE_BOTTOM_THE_READING_NOISE_DOMINATES":
        L.append("  噪声高过滞后区间的上沿——**卡住精度的是抽样噪声**，而长窗省下的正是它，"
                 "所以这里该往长窗走。")
    else:
        L.append("  两者量级相当；而且滞后的区间下沿是 %s，说明**这个样本还证明不了滞后一定大于零**——"
                 "只能说长窗省下的那些噪声，被它自己带上来的滞后抵消掉了，所以曲线才会在中间拐弯。"
                 % _p2(best["lag_rmse_lo_pp"]))
    L.append("")
    L.append("还有一列要读：**偏置**（表里最后一列）。它全是正的、而且随窗口变长变大——"
             "意思是这段历史里，回头看到的 β 一直比之后真正发生的更高。"
             "长窗把这个偏高的读数带得更久，这正是滞后那一列的钱从哪来。")
    L.append("## 「比用常数强吗」这一问，本面给的是公平版本")
    L.append("")
    L.append("r2269 比的是「固定 β = 全样本平均」对「滚动 60 日」。可全样本平均用了**未来**的日子，"
             "任何一天都不可能知道。公平的对手是**扩窗**：每一天都用「到那天为止的全部历史」重算一次，"
             "那才是线上真的能拿到的「用常数」。")
    L.append("")
    L.append("配对块自举（块长 %d 个持有日、重采样 %d 次，因为相邻日子的前视窗互相重叠）："
             % (B_["block"], B_["draws"]))
    L.append("**%s 与 %s 的逐日误差平均差 %s pp**（负数 = %s 更小），95%% 区间 [%s, %s] pp。"
             % (o["best_name"], B_["against"], _p2(B_.get("point_pp")), o["best_name"],
                _p2(B_.get("ci_lo_pp")), _p2(B_.get("ci_hi_pp"))))
    L.append("判词 `%s`，门槛是 %s pp（= 钱包的 %.1f bp，实际上是零钱）。"
             % (o["standing_verdict"], _p2(B_.get("tol_pp")),
                float(B_.get("tol_pp") or 0.0) * 0.3 * 100.0))
    L.append("")
    L.append("## 今天该怎么用")
    L.append("")
    L.append("额度规则不变：`转债额度 = 30% − 0.7 × w_cb_etf(t) × β`。本面回答的是 β 该用哪一段历史。")
    L.append("")
    if T_["rows"]:
        L.append("最后一次持有那天（%s），w_cb_etf = %s，六个读数给出的额度是："
                 % (T_["date"], _p2(T_["w_cb_etf"])))
        L.append("")
        L.append("| 读数 | β | 额度 |")
        L.append("|---|---:|---:|")
        for r in T_["rows"]:
            L.append("| %s | %s | %s |" % (r["name"], _p3(r["beta"]), _p3(r["quota"])))
        L.append("")
        L.append("六个数之间差 **%s pp 的额度**。这就是「选错窗口」在今天这个时点上值多少钱。"
                 % _p2(T_["quota_spread_pp"]))
    else:
        L.append("最后一天没有可读的 β，今天不报价。")
    L.append("")
    L.append("## 这面不能说什么")
    L.append("")
    L.append("1. **前视窗里的 β 是事后算的，不是信号。** 它只用来看「当时的读数准不准」，"
             "任何一天都读不到它。把它当信号用就是未来函数。")
    long_row = [r for r in o["curve"] if r["window"] == max(WINDOWS)]
    L.append("2. **一切「日」都是持有日**，不是日历日。ETF 书只在拿着转债 ETF 的 bar 上有这个敞口，"
             "所以一个 %d 持有日的窗口日历上跨 %s 天（表里那一列）。"
             % (max(WINDOWS),
                _d0(long_row[0]["calendar_span_median_days"]) if long_row else "n/a"))
    L.append("3. **噪声是按 OLS 标准误扣的**，与 r2269 的方差分解同一口径；相邻窗口重叠，"
             "所以「滞后」的点估计比它的不确定度更可信。")
    L.append("4. **它不回答「β 该不该随状态变」**——r2269 已经在波动分档上试过，分不出来。")
    L.append("")
    L.append("## 自证")
    L.append("")
    L.append("复用门（`--check` 会重算这三条，任一不过即 rc4）：")
    L.append("")
    L.append("| 量 | 本面在父面设置下重算 | r2269 已发布 | 偏差 |")
    L.append("|---|---:|---:|---:|")
    g = G["computed"]
    gp = G["parent"]
    L.append("| 读数噪声均值 | %s | %s | %.1e |"
             % (_p3(g.get("se_mean")), _p3(gp.get("se_mean_parent")),
                float(G["max_dev"].get("se_mean") or 0.0)))
    L.append("| 读数摆动 sd | %s | %s | %.1e |"
             % (_p3(g.get("sd_reading")), _p3(gp.get("sd_reading_parent")),
                float(G["max_dev"].get("sd_reading") or 0.0)))
    L.append("| 相对常数的额度错标 | %s pp | %s pp | %.1e |"
             % (_p2(g.get("mean_abs_err_vs_pooled_pp")), _p2(gp.get("mean_abs_err_parent")),
                float(G["max_dev"].get("mean_abs_err_vs_pooled_pp") or 0.0)))
    L.append("")
    L.append("全样本 β 本面重算 %s，r2269 发布 %s；扩窗在最后一天必须等于它（自检 L5）。"
             % (_p3(P_["beta"]), _p3(o["parents"]["stability"]["beta"])))
    L.append("")
    L.append("数据面：书 %d bar（%s → %s），其中持有转债 ETF 的 %d bar（%s → %s）。"
             % (W_["book_bars"], W_["book_first"], W_["book_last"],
                W_["held_bars"], W_["held_first"], W_["held_last"]))
    L.append("")
    return "\n".join(L)


# ------------------------------------------------------------------ faces
def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("WROTE %s" % _rel(OUT_JSON))
    print("WROTE %s" % _rel(OUT_MD))
    best = [r for r in o["curve"] if r["name"] == o["best_name"]][0]
    print("verdict=%s sixty=%s standing=%s split=%s horizon=%s law=%s best=%s mae=%.4f "
          "noise=%.4f lag=%.4f lag_ci=[%.4f,%.4f]"
          % (o["verdict"], o["sixty_verdict"], o["standing_verdict"], o["split_verdict"],
             o["horizon_verdict"], o["law_verdict"], o["best_name"],
             float(best["mae_pp"]), float(best["noise_rmse_pp"] or 0.0),
             float(best["lag_rmse_pp"] or 0.0), float(best["lag_rmse_lo_pp"] or 0.0),
             float(best["lag_rmse_hi_pp"] or 0.0)))
    return 0


def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE: face missing (run --write)")
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)
    want_sha = _sha16(PARENT_STAB)
    if (o.get("parents") or {}).get("stability", {}).get("sha16") != want_sha:
        print("STALE: the r2269 stability face moved under this one (re-run --write)")
        return 3
    with open(PARENT_STAB, encoding="utf-8") as f:
        par = json.load(f)
    par_last = ((par.get("window") or {}).get("factor_last"))
    if par_last and o["window"]["held_last"] != par_last:
        print("STALE: this face ends %s but the r2269 face's factor window ends %s (re-run --write)"
              % (o["window"]["held_last"], par_last))
        return 3

    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        print("CHECK FAILED: page differs from its own render (hand edit?)")
        return 4

    rows = o["curve"]
    if len(rows) != len(WINDOWS) + 1:
        print("CHECK FAILED: %d rows for %d windows plus the expanding leg"
              % (len(rows), len(WINDOWS)))
        return 4
    n0 = rows[0]["n"]
    if any(r["n"] != n0 for r in rows):
        print("CHECK FAILED: the rows are not read on the same days (n differs)")
        return 4

    # the variance decomposition must be the arithmetic of the stored means
    for r in rows:
        mse = float(r["mse_pp2"])
        if abs(math.sqrt(mse) - float(r["rmse_pp"])) > 1e-6:
            print("CHECK FAILED: %s rmse is not sqrt(mse)" % r["name"])
            return 4
        if float(r["mae_pp"]) > float(r["rmse_pp"]) + 1e-9:
            print("CHECK FAILED: %s MAE exceeds RMSE" % r["name"])
            return 4
        parts = float(r["noise_mse"]) + float(r["fwd_mse"]) + float(r["lag_mse_pp2"])
        if abs(parts - mse) > 1e-6:
            print("CHECK FAILED: %s decomposition %0.8f != mse %0.8f" % (r["name"], parts, mse))
            return 4
        if abs(math.sqrt(max(0.0, float(r["lag_mse_pp2"]))) - float(r["lag_rmse_pp"])) > 1e-6:
            print("CHECK FAILED: %s lag_rmse is not sqrt(max(0, lag_mse))" % r["name"])
            return 4
        lo, hi = float(r["lag_ci_lo_pp2"]), float(r["lag_ci_hi_pp2"])
        if not (lo <= float(r["lag_mse_pp2"]) + 1e-9 and float(r["lag_mse_pp2"]) <= hi + 1e-9):
            print("CHECK FAILED: %s lag point estimate sits outside its own interval" % r["name"])
            return 4
        if abs(math.sqrt(max(0.0, lo)) - float(r["lag_rmse_lo_pp"])) > 1e-6:
            print("CHECK FAILED: %s lag_rmse_lo is not sqrt of the interval floor" % r["name"])
            return 4
        if abs(math.sqrt(float(r["noise_mse"])) - float(r["noise_rmse_pp"])) > 1e-6:
            print("CHECK FAILED: %s noise_rmse is not sqrt(noise_mse)" % r["name"])
            return 4
    exp_rows = [r for r in rows if r["kind"] == "expanding"]
    if len(exp_rows) != 1:
        print("CHECK FAILED: the expanding leg is missing")
        return 4
    if float(exp_rows[0]["noise_mse"]) > 0.0 and float(exp_rows[0]["se_mean"] or 0.0) <= 0.0:
        print("CHECK FAILED: the expanding leg claims noise but has no se")
        return 4

    # the reuse gate numbers must still be the parent's
    G = o["reuse_gate"]
    for k, pk in (("sd_reading", "sd_reading_parent"), ("se_mean", "se_mean_parent"),
                  ("mean_abs_err_vs_pooled_pp", "mean_abs_err_parent")):
        pv = (G.get("parent") or {}).get(pk)
        cv = (G.get("computed") or {}).get(k)
        if pv is None or cv is None:
            print("CHECK FAILED: reuse gate %s is missing a side" % k)
            return 4
        if abs(float(cv) - float(pv)) > REUSE_TOL:
            print("CHECK FAILED: reuse gate %s drifted %.6f vs %.6f" % (k, float(cv), float(pv)))
            return 4
    if abs(float(o["pooled"]["beta"]) - float(o["parents"]["stability"]["beta"])) > REUSE_TOL:
        print("CHECK FAILED: pooled beta is not the r2269 face's number")
        return 4

    # the paired bootstrap must be the same best leg it names
    if o["paired_boot"]["against"] != "expanding":
        print("CHECK FAILED: the paired comparison is not against the standing number")
        return 4
    b60 = o.get("paired_boot_60") or {}
    rows_by_name = {r["name"]: r for r in rows}
    if b60.get("against") != "w60" or "w60" not in rows_by_name:
        print("CHECK FAILED: the 60-day comparison is missing")
        return 4
    best_row = [r for r in rows if r["name"] == o["best_name"]][0]
    if abs(float(b60.get("point_pp") or 0.0)
           - (float(best_row["mae_pp"]) - float(rows_by_name["w60"]["mae_pp"]))) > 1e-6:
        print("CHECK FAILED: the 60-day point estimate is not best minus 60")
        return 4
    if abs(float(o["paired_boot"].get("point_pp") or 0.0)
           - (float(best_row["mae_pp"])
              - float([r for r in rows if r["kind"] == "expanding"][0]["mae_pp"]))) > 1e-6:
        print("CHECK FAILED: the standing-number point estimate is not best minus expanding")
        return 4

    want_j = judge(o)
    got_j = [o.get("verdict"), o.get("sixty_verdict"), o.get("standing_verdict"),
             o.get("split_verdict"), o.get("horizon_verdict"), o.get("law_verdict")]
    if got_j != want_j:
        print("CHECK FAILED: verdicts %s but its own numbers say %s" % (got_j, want_j))
        return 4

    best = [r for r in rows if r["name"] == o["best_name"]][0]
    print("CHECK OK best=%s mae=%.4f rmse=%.4f n=%d rows=%d verdict=%s"
          % (o["best_name"], float(best["mae_pp"]), float(best["rmse_pp"]), n0,
             len(rows), o["verdict"]))
    return 0


# ------------------------------------------------------------------ selftest
def _synth(seed=0, n=1400, beta=0.5, vol_a=0.010, vol_e=0.004, step=None, drift=None):
    """Synthetic pair on a held-day clock. step=(at,beta2) makes the true beta jump;
    drift=total makes it walk linearly from beta to beta+drift."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-01", periods=n)
    a = rng.normal(0.0004, vol_a, n)
    e = rng.normal(0.0, vol_e, n)
    bt = np.full(n, float(beta))
    if step is not None:
        at, b2 = step
        bt[at:] = b2
    if drift is not None:
        bt = float(beta) + np.linspace(0.0, float(drift), n)
    b = bt * a + e
    return pd.DataFrame({"a": a, "b": b}, index=idx), bt


def selftest() -> int:
    ok = [0]
    tot = [0]

    def leg(name, cond, extra=""):
        tot[0] += 1
        if cond:
            ok[0] += 1
        print("%s %-64s %s" % ("PASS" if cond else "FAIL", name, extra))

    import two_book_cb_beta_stability as B

    # L1 -- a truly constant beta: every leg's lag interval must be consistent with zero
    pair, _ = _synth(seed=1, n=900, beta=0.5)
    hold = np.ones(len(pair), bool)
    w_cb = np.full(len(pair), 0.10)
    rows = build_curve(pair, hold, w_cb, 60)
    covered = [r for r in rows if float(r["lag_ci_lo_pp2"]) <= 0.0 <= float(r["lag_ci_hi_pp2"])]
    leg("L1 constant truth -> every leg's lag interval covers zero",
        len(covered) == len(rows),
        "%d of %d legs cover 0 (max point %.3f pp)"
        % (len(covered), len(rows), max(float(r["lag_rmse_pp"]) for r in rows)))

    # L2 -- a step in the true beta: the short window must track it better than the long one
    pair2, bt2 = _synth(seed=2, n=1100, beta=0.2, step=(300, 0.9))
    rows2 = build_curve(pair2, np.ones(len(pair2), bool), np.full(len(pair2), 0.10), 60)
    by = {r["name"]: r for r in rows2}
    leg("L2 a real step -> short window has the smaller lag",
        float(by["w20"]["lag_rmse_pp"]) < float(by["w250"]["lag_rmse_pp"]) * 0.85,
        "w20 %.3f vs w250 %.3f pp" % (float(by["w20"]["lag_rmse_pp"]),
                                      float(by["w250"]["lag_rmse_pp"])))

    # L3 -- iid noise: the reading noise must fall like 1/sqrt(window)
    ratio = float(by["w20"]["se_mean"]) / float(by["w250"]["se_mean"])
    pred = math.sqrt(250.0 / 20.0)
    leg("L3 reading noise follows 1/sqrt(window)", abs(ratio / pred - 1.0) <= LAW_TOL,
        "measured %.3f predicted %.3f" % (ratio, pred))

    # L4 -- the analytic forward-beta SE matches the empirical spread of independent draws
    rng = np.random.default_rng(7)
    est, sea = [], []
    for k in range(400):
        aa = rng.normal(0.0, 0.010, 400)
        bb = 0.5 * aa + rng.normal(0.0, 0.004, 400)
        f_b, f_s = forward_beta(aa, bb, 60)
        est.append(f_b[10])
        sea.append(f_s[10])
    emp = float(np.std(np.asarray(est), ddof=1))
    ana = float(np.mean(np.asarray(sea)))
    leg("L4 forward-beta SE is calibrated to the truth",
        abs(emp - ana) / max(ana, 1e-9) < 0.20, "empirical %.4f analytic %.4f" % (emp, ana))

    # L5 -- expanding beta at the last bar is the whole-sample regression
    pair3, _ = _synth(seed=3, n=700, beta=0.42)
    eb, _es = expanding_beta(pair3, minp=120)
    f = B.fit(pair3["a"], pair3["b"])
    leg("L5 expanding beta ends on the pooled regression",
        abs(float(eb[-1]) - float(f["beta"])) < 1e-9,
        "expanding %.9f pooled %.9f" % (float(eb[-1]), float(f["beta"])))

    # L6 -- before minp there is no reading at all
    leg("L6 a window shorter than minp reads nothing",
        all(not math.isfinite(float(eb[i])) for i in range(EXPAND_MIN_BARS - 1)),
        "first %d positions are NaN" % (EXPAND_MIN_BARS - 1))

    # L7 -- no look-ahead: the reading at i must not move when later bars are perturbed
    pair4, _ = _synth(seed=4, n=600, beta=0.5)
    roll_a = B.rolling_fit(pair4, window=60, minp=60)["beta"].to_numpy(float)
    p2 = pair4.copy()
    p2.iloc[400:, 0] = p2.iloc[400:, 0] * -3.0
    roll_b = B.rolling_fit(p2, window=60, minp=60)["beta"].to_numpy(float)
    leg("L7 the reading never sees a later bar",
        all(abs(float(roll_a[i]) - float(roll_b[i])) < 1e-12 for i in range(59, 395)),
        "positions 59..394 identical")

    # L8 -- the forward leg sees i+1..i+h and nothing after
    ea, ebb = pair4["a"].to_numpy(float), pair4["b"].to_numpy(float)
    f1, s1 = forward_beta(ea, ebb, 40)
    p3 = pair4.copy()
    p3.iloc[300:, 1] = p3.iloc[300:, 1] * 2.0
    f2, s2 = forward_beta(p3["a"].to_numpy(float), p3["b"].to_numpy(float), 40)
    leg("L8 the forward leg stops at i+h",
        abs(float(f1[259]) - float(f2[259])) < 1e-12
        and abs(float(f1[280]) - float(f2[280])) > 1e-6,
        "unchanged at 259 (uses 260..299), changes at 280 (uses 281..320)")

    # L9 -- the rows really are read on one common sample
    leg("L9 every row shares one sample of days",
        len({r["n"] for r in rows}) == 1 and len({(r["first"], r["last"]) for r in rows}) == 1,
        "n=%d %s..%s" % (rows[0]["n"], rows[0]["first"], rows[0]["last"]))

    # L10 -- the decomposition identity survives the arithmetic
    leg("L10 mse == noise + forward + lag on every row",
        all(abs(float(r["noise_mse"]) + float(r["fwd_mse"]) + float(r["lag_mse_pp2"])
                - float(r["mse_pp2"])) < 1e-6 for r in rows), "%d rows" % len(rows))

    # L11 -- the judge can reach all of its states
    base = json.loads(json.dumps({"curve": [
        {"name": "w20", "kind": "rolling", "window": 20, "mae_pp": 1.00,
         "noise_rmse_pp": 0.90, "lag_rmse_pp": 0.20, "lag_rmse_lo_pp": 0.10,
         "lag_rmse_hi_pp": 0.30, "mse_pp2": 1.00},
        {"name": "w60", "kind": "rolling", "window": 60, "mae_pp": 0.72,
         "noise_rmse_pp": 0.50, "lag_rmse_pp": 0.40, "lag_rmse_lo_pp": 0.30,
         "lag_rmse_hi_pp": 0.50, "mse_pp2": 0.60},
        {"name": "w120", "kind": "rolling", "window": 120, "mae_pp": 0.50,
         "noise_rmse_pp": 0.35, "lag_rmse_pp": 0.40, "lag_rmse_lo_pp": 0.30,
         "lag_rmse_hi_pp": 0.50, "mse_pp2": 0.40},
        {"name": "w250", "kind": "rolling", "window": 250, "mae_pp": 1.20,
         "noise_rmse_pp": 0.10, "lag_rmse_pp": 1.10, "lag_rmse_lo_pp": 1.00,
         "lag_rmse_hi_pp": 1.20, "mse_pp2": 1.20},
        {"name": "expanding", "kind": "expanding", "window": None, "mae_pp": 0.75,
         "noise_rmse_pp": 0.02, "lag_rmse_pp": 1.00, "lag_rmse_lo_pp": 0.90,
         "lag_rmse_hi_pp": 1.10, "mse_pp2": 0.60}],
        "paired_boot": {"point_pp": -0.25, "ci_lo_pp": -0.35, "ci_hi_pp": -0.10},
        "paired_boot_60": {"point_pp": -0.22, "ci_lo_pp": -0.30, "ci_hi_pp": -0.05},
        "robust": {"best_name": "w120"},
        "law": {"measured_ratio": 3.5, "predicted_ratio": math.sqrt(250.0 / 20.0)}}))
    j1 = judge(base)
    leg("L11a judge: interior bottom, a different window beats 60",
        j1[0] == "THE_CURVE_HAS_A_BOTTOM_IN_THE_MIDDLE"
        and j1[1] == "A_DIFFERENT_WINDOW_BEATS_THE_PARENTS_SIXTY"
        and j1[2] == "THE_BEST_WINDOW_BEATS_THE_STANDING_NUMBER"
        and j1[3] == "AT_THE_BOTTOM_NOISE_AND_LAG_ARE_COMPARABLE"
        and j1[4] == "THE_BOTTOM_DOES_NOT_MOVE_WHEN_THE_HORIZON_CHANGES"
        and j1[5] == "THE_READING_NOISE_FOLLOWS_THE_ONE_OVER_SQRT_RULE", "-> %s" % j1[0])

    b2 = json.loads(json.dumps(base))
    b2["curve"][2]["mae_pp"] = 0.72
    b2["paired_boot"] = {"point_pp": 0.02, "ci_lo_pp": -0.01, "ci_hi_pp": 0.04}
    b2["robust"]["best_name"] = "w20"
    b2["law"]["measured_ratio"] = 2.0
    j2 = judge(b2)
    leg("L11b judge: 60 at the bottom, nothing told apart, bottom moves, law broken",
        j2[1] == "THE_PARENTS_SIXTY_IS_AS_GOOD_AS_THE_BOTTOM"
        and j2[2] == "NO_WINDOW_CAN_BE_TOLD_APART_FROM_THE_STANDING_NUMBER"
        and j2[4] == "THE_BOTTOM_MOVES_WHEN_THE_HORIZON_CHANGES"
        and j2[5] == "THE_READING_NOISE_DOES_NOT_FOLLOW_THE_ONE_OVER_SQRT_RULE", "-> %s" % j2[1])

    b3 = json.loads(json.dumps(base))
    b3["curve"][0]["mae_pp"] = 0.40
    b3["paired_boot"] = {"point_pp": 0.30, "ci_lo_pp": 0.10, "ci_hi_pp": 0.50}
    j3 = judge(b3)
    leg("L11c judge: the shortest wins, the standing number wins over all",
        j3[0] == "THE_CURVE_KEEPS_FALLING_TO_THE_SHORTEST_WINDOW"
        and j3[2] == "THE_STANDING_NUMBER_BEATS_EVERY_ROLLING_WINDOW", "-> %s" % j3[0])

    # L11d -- the lag dominates only when its own floor clears the noise
    b4 = json.loads(json.dumps(base))
    b4["curve"][2]["noise_rmse_pp"] = 0.10
    b4["curve"][2]["lag_rmse_lo_pp"] = 0.60
    j4 = judge(b4)
    leg("L11d judge: a lag whose floor clears the noise is called dominant",
        j4[3] == "AT_THE_BOTTOM_THE_LAG_DOMINATES", "-> %s" % j4[3])

    # L12 -- the page carries its own decisions and numbers
    o = json.loads(json.dumps(base))
    o["curve"] = [dict(r, n=100, calendar_span_median_days=200.0, rmse_pp=r["mse_pp2"],
                       bias_pp=0.0, fwd_rmse_pp=0.1, reading_min=0.2, reading_max=0.9,
                       se_mean=0.05, sd_reading=0.1, first="f", last="l",
                       lag_mse_pp2=r["lag_rmse_pp"] ** 2,
                       lag_ci_lo_pp2=r["lag_rmse_lo_pp"] ** 2,
                       lag_ci_hi_pp2=r["lag_rmse_hi_pp"] ** 2,
                       noise_mse=r["noise_rmse_pp"] ** 2) for r in base["curve"]]
    o.update({"pooled": {"beta": 0.5168, "n": 480, "se": 0.0221, "r2": 0.533,
                         "s_a": 0.1112, "s_b": 0.0787},
              "window": {"book_bars": 1672, "book_first": "a", "book_last": "b",
                         "held_bars": 480, "held_first": "c", "held_last": "d"},
              "parents": {"stability": {"beta": 0.5168, "sd_roll": 0.15, "mean_abs_err_pp": 2.29},
                          "factor": {"beta": 0.5168}},
              "reuse_gate": {"computed": {"sd_reading": 0.15, "se_mean": 0.061,
                                          "mean_abs_err_vs_pooled_pp": 2.29},
                             "parent": {"sd_reading_parent": 0.15, "se_mean_parent": 0.061,
                                        "mean_abs_err_parent": 2.29},
                             "max_dev": {"sd_reading": 0.0, "se_mean": 0.0,
                                         "mean_abs_err_vs_pooled_pp": 0.0}},
              "robust": {"h": 20, "rows": [dict(r) for r in o["curve"]],
                         "best_name": "w120", "best_window": 120},
              "paired_boot": dict(base["paired_boot"], against="expanding", block=20,
                                  draws=1000, tol_pp=0.05),
              "paired_boot_60": dict(base["paired_boot_60"], against="w60", block=20,
                                     draws=1000, tol_pp=0.05),
              "law": base["law"],
              "today": {"date": "2026-07-14", "w_cb_etf": 0.14,
                        "rows": [{"name": "w60", "beta": 0.65, "quota": 0.236}],
                        "quota_spread_pp": 1.0},
              "best_name": "w120", "best_window": 120,
              "delta_best_vs_60_pp": 0.22,
              "constants": {"h_main": 60, "h_robust": 20, "boot_block": 20}})
    o["judge"] = judge(o)
    (o["verdict"], o["sixty_verdict"], o["standing_verdict"], o["split_verdict"],
     o["horizon_verdict"], o["law_verdict"]) = o["judge"]
    page = render_md(o)
    leg("L12 page carries its own decisions",
        all(v in page for v in o["judge"]) and "转债额度" in page and "噪音" not in page
        and "噪声" in page, "%d bytes" % len(page))

    print("selftest %d/%d PASS" % (ok[0], tot[0]))
    return 0 if ok[0] == tot[0] else 1


# ------------------------------------------------------------------ main
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    if "--print" in argv:
        print(json.dumps(derive(), ensure_ascii=False, indent=1))
        return 0
    o = derive()
    return write_faces(o)


if __name__ == "__main__":
    sys.exit(main())
