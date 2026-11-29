#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""钱包转债额度的那个 β 到底有多准，以及它的不确定度值多少钱（r2269）。

背景（r2266 → r2268 两跳）：
- r2266 数出钱包的转债敞口是 34.68%（名义 30.00%），给出规则 `转债额度 = 30% - 0.7 x w_cb_etf(t)`；
- r2268 测出转债 ETF 篮子对转债书 β = 0.517（同一个赌注的 0.517 倍），把规则改成
  `转债额度 = 30% - 0.7 x w_cb_etf(t) x β`，并把「条件 β」留作下一里程碑。

本面回答那个里程碑，并且先问一个更基本的问题：**一个数够不够**。
- 抽样精度：β 的标准误、解析 95% 区间，以及块自举区间（i.i.d. 自举做对照——
  日收益有自相关，把每天当独立抽样会给一个偏窄的区间）；
- 状态条件性：按转债书**滞后一日的滚动波动**分档（扩张分位，标签只用 t 之前的数据），
  每档 β 与**其余日子**比（不是与含它自己的全样本比，那样两个估计不独立）；
- 时间变化：滚动 β 的摆动有多大，其中有多少是它**自己的估计噪声**（方差分解：
  真实摆动² = 观测摆动² − 平均估计方差）；以及「用固定 β」与「用滚动 β」在额度上的差；
- 最后翻译成钱：β 的一个标准误、整个区间，分别等于额度上的多少个百分点。

只复用已发布面的构造，不重算信号、不调参：ETF 书持仓走父面同一套 weight_hook 抓取，
转债书原样调 `cb_book_and_grid`，回归直接调父面函数。全样本 β 必须逐位复现父面的 0.517，
滚动 β 的 min/median/max 也必须复现父面已发布的三元组（两道 reuse 门都在 --check 里）。

用法：
  python scripts/two_book_cb_beta_stability.py            # 重新导出面（写 JSON + 页面）
  python scripts/two_book_cb_beta_stability.py --check    # 只读校验（rc3=陈旧/缺面, rc4=自相矛盾）
  python scripts/two_book_cb_beta_stability.py --print    # 只算不写
  python scripts/two_book_cb_beta_stability.py --selftest # 离线自检（不碰重数据）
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
OUT_JSON = os.path.join(ROOT, "results", "two_book_cb_beta_stability.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-CB-BETA-STABILITY.md")
PARENT_CB = os.path.join(ROOT, "results", "two_book_cb_factor_overlap.json")

WA_ETF = 0.70           # wallet weight of the ETF book (every face in this family prices this)
N_HOLD_ETF = 5          # the ETF book's own hold count
ROLL_WINDOW = 60        # rolling-beta / trailing-vol window (~ one rotation period)
ROLL_MIN_BARS = 40      # below this a rolling reading is not printed
STATE_MIN_BARS = 120    # a state label needs this much history before it is assigned
STATE_WINDOW = 60       # trailing-vol window used to label the state
BOOT_BLOCK = 20         # block length for the block bootstrap (~ one rotation period of the CB book)
BOOT_DRAWS = 1000
BOOT_SEED = 20261129
Z95 = 1.959963985
MIN_BUCKET_N = 40       # below this a conditional beta is not called (a thin bucket cannot be read)
THIN_SE = 0.10          # a conditional beta with SE above this cannot separate states
MONEY_PP = 0.5          # 0.5 pp of sleeve = "the uncertainty is immaterial"
STATE_LINE = 1.0        # 1 pp of sleeve = "a fixed number mis-states the sleeve"
NOISE_SHARE = 0.75      # >= 75% of the rolling variance explained by its own noise = "mostly noise"
REUSE_TOL = 1.0e-6      # the pooled beta must land on the parent's published number (6 dp)
ROLL_TOL = 1.0e-5       # the rolling quantiles must land on the parent's published number


# ------------------------------------------------------------------ helpers
def _f(x, nd=6):
    if x is None:
        return None
    x = float(x)
    if not math.isfinite(x):
        return None
    return round(x, nd)


def _p2(x):
    v = _f(x, 6)
    return "n/a" if v is None else "%.2f%%" % (100.0 * v)


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:  # a temp copy can live on another drive (r1850 family)
        return p


def _sha16(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _now():
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")


# ------------------------------------------------------------------ measuring
def fit(ra: pd.Series, rb: pd.Series) -> dict:
    """Parent regression plus its standard error.

    SE(beta) = (s_b/s_a) * sqrt((1 - R2)/(n - 2))  -- the usual OLS slope error,
    written in the annualised-vol ratio the parent already publishes.
    """
    import two_book_cb_factor_overlap as P

    r = P.regress(ra, rb)
    out = dict(r)
    n = int(r.get("n") or 0)
    if r.get("beta") is None or n < 4 or not r.get("s_a"):
        out["se"] = None
        return out
    out["se"] = float(r["s_b"] / r["s_a"]) * math.sqrt(max(0.0, 1.0 - float(r["r2"])) / (n - 2.0))
    return out


def rolling_fit(pair: pd.DataFrame, window: int = ROLL_WINDOW,
                minp: int = ROLL_MIN_BARS) -> pd.DataFrame:
    """Rolling beta and its own standard error -- the same windows as the parent's rolling beta."""
    a = pair["a"].to_numpy(float)
    b = pair["b"].to_numpy(float)
    n = len(a)
    beta = np.full(n, np.nan)
    se = np.full(n, np.nan)
    for i in range(n):
        lo = max(0, i + 1 - window)
        m = i + 1 - lo
        if m < minp:
            continue
        aa = a[lo:i + 1]
        bb = b[lo:i + 1]
        va = float(aa.var(ddof=1))
        if va <= 0.0:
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
        beta[i] = bt
        se[i] = (s_b / s_a) * math.sqrt(max(0.0, 1.0 - r2) / (m - 2.0))
    return pd.DataFrame({"beta": beta, "se": se}, index=pair.index)


def trailing_vol(r: pd.Series, window: int = STATE_WINDOW, minp: int = ROLL_MIN_BARS) -> pd.Series:
    return r.rolling(window, min_periods=minp).std(ddof=1) * math.sqrt(252.0)


def state_labels(vol: pd.Series, min_bars: int = STATE_MIN_BARS, n_states: int = 3) -> pd.Series:
    """Expanding-quantile state labels: the label at t only sees vol readings before t."""
    vals = vol.to_numpy(float)
    labs = np.full(len(vals), -1, dtype=int)
    cuts = np.linspace(0.0, 1.0, n_states + 1)[1:-1]
    for i in range(len(vals)):
        if not math.isfinite(vals[i]) or i < min_bars:
            continue
        hist = vals[:i]
        hist = hist[np.isfinite(hist)]
        if len(hist) < min_bars:
            continue
        qs = np.quantile(hist, cuts)
        labs[i] = int(np.searchsorted(qs, vals[i], side="right"))
    return pd.Series(labs, index=vol.index, dtype=int)


def _beta_of(a: np.ndarray, b: np.ndarray):
    va = float(a.var(ddof=1))
    if not math.isfinite(va) or va <= 0.0:
        return float("nan")
    return float(np.cov(a, b, ddof=1)[0, 1]) / va


def block_bootstrap_beta(a: np.ndarray, b: np.ndarray, block: int = BOOT_BLOCK,
                         draws: int = BOOT_DRAWS, seed: int = BOOT_SEED) -> np.ndarray:
    """Moving-block bootstrap: keeps the autocorrelation the daily returns actually have."""
    n = len(a)
    rng = np.random.default_rng(seed)
    nblk = int(math.ceil(n / float(block)))
    out = np.empty(draws, dtype=float)
    for k in range(draws):
        starts = rng.integers(0, n, size=nblk)
        idx = np.concatenate([np.arange(s, s + block) % n for s in starts])[:n]
        out[k] = _beta_of(a[idx], b[idx])
    return out


def iid_bootstrap_beta(a: np.ndarray, b: np.ndarray, draws: int = BOOT_DRAWS,
                       seed: int = BOOT_SEED + 1) -> np.ndarray:
    n = len(a)
    rng = np.random.default_rng(seed)
    out = np.empty(draws, dtype=float)
    for k in range(draws):
        idx = rng.integers(0, n, size=n)
        out[k] = _beta_of(a[idx], b[idx])
    return out


def _ci(x):
    ok = x[np.isfinite(x)]
    if len(ok) < 10:
        return None, None
    lo, hi = np.percentile(ok, [2.5, 97.5])
    return float(lo), float(hi)


def _z(gap, se_k, se_p):
    if gap is None or se_k is None or se_p is None:
        return None
    den = math.sqrt(se_k * se_k + se_p * se_p)
    if den <= 0.0:
        return None
    return float(gap) / den


# ------------------------------------------------------------------ verdicts
def judge(o: dict) -> list:
    """Every word is a function of numbers already on the face."""
    S = o["states"]
    T_ = o["time"]
    M = o["money"]
    D = o["today"]
    P_ = o["pooled"]

    bets = [b for b in S["buckets"] if b.get("beta") is not None]
    thin = (len(bets) < S["n_states"]) or any(
        (b.get("n") or 0) < MIN_BUCKET_N or (b.get("se") or 0.0) > THIN_SE for b in bets)
    if thin:
        state = "THE_CONDITIONAL_SPLIT_HAS_NO_POWER"
    elif all(abs(b["z"] or 0.0) < Z95 for b in bets):
        state = "THE_STATE_BETAS_CANNOT_BE_TOLD_APART_FROM_ONE_NUMBER"
    else:
        state = "THE_BETA_DOES_MOVE_WITH_THE_VOLATILITY_STATE"

    if T_.get("sd_roll") is None or T_.get("noise_share") is None:
        time = "THE_ROLLING_SERIES_IS_TOO_SHORT_TO_DECOMPOSE"
    elif T_["noise_share"] >= NOISE_SHARE:
        time = "THE_TIME_VARIATION_IS_MOSTLY_ITS_OWN_ESTIMATION_NOISE"
    else:
        time = "THE_BETA_REALLY_MOVES_OVER_TIME"

    if M.get("ci_half_pp") is None:
        money = "THE_BETA_UNCERTAINTY_CANNOT_BE_PRICED"
    elif M["ci_half_pp"] < MONEY_PP:
        money = "THE_BETA_UNCERTAINTY_IS_WORTH_LESS_THAN_HALF_A_POINT_OF_SLEEVE"
    else:
        money = "THE_BETA_UNCERTAINTY_COSTS_MORE_THAN_HALF_A_POINT_OF_SLEEVE"

    if M.get("mean_abs_err_pp") is None:
        sleeve = "THE_FIXED_NUMBER_CANNOT_BE_COMPARED"
    elif M["mean_abs_err_pp"] < STATE_LINE:
        sleeve = "THE_FIXED_NUMBER_MIS_STATES_THE_SLEEVE_BY_LESS_THAN_A_POINT"
    else:
        sleeve = "THE_FIXED_NUMBER_MIS_STATES_THE_SLEEVE_BY_MORE_THAN_A_POINT"

    if D.get("rolling_beta") is None or P_.get("ci_lo") is None:
        today = "TODAY_THERE_IS_NO_READING_TO_COMPARE"
    elif P_["ci_lo"] <= D["rolling_beta"] <= P_["ci_hi"]:
        today = "TODAYS_READING_IS_INSIDE_THE_POOLED_INTERVAL"
    else:
        today = "TODAYS_READING_IS_OUTSIDE_THE_POOLED_INTERVAL"
    return [state, time, money, sleeve, today]


# ------------------------------------------------------------------ derive
def derive() -> dict:
    import two_book_exposure_overlap as O
    import two_book_cb_factor_overlap as P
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

    with open(PARENT_CB, encoding="utf-8") as f:
        par = json.load(f)
    par_beta = (par.get("factor") or {}).get("beta")

    pooled = fit(r_cb, basket)
    if pooled["beta"] is None:
        raise SystemExit("pooled beta is unmeasurable")
    if par_beta is not None and abs(pooled["beta"] - float(par_beta)) > REUSE_TOL:
        raise SystemExit("reuse gate: pooled beta %.6f does not reproduce the parent's %.6f"
                         % (pooled["beta"], float(par_beta)))

    se = float(pooled["se"])
    beta = float(pooled["beta"])
    ci_lo, ci_hi = beta - Z95 * se, beta + Z95 * se

    # ---- one aligned pair; every split below reuses it
    pair = pd.concat([r_cb.rename("a"), basket.rename("b")], axis=1)
    pair = pair.replace([np.inf, -np.inf], np.nan).dropna()
    a_np = pair["a"].to_numpy(float)
    b_np = pair["b"].to_numpy(float)

    blk = block_bootstrap_beta(a_np, b_np)
    iid = iid_bootstrap_beta(a_np, b_np)
    blk_lo, blk_hi = _ci(blk)
    iid_lo, iid_hi = _ci(iid)

    # ---- state-conditional betas: each bucket is compared with the OTHER days, not the pool
    vol = trailing_vol(r_cb).shift(1)          # label at t uses readings through t-1 only
    lab = state_labels(vol)
    names = ["低波动", "中波动", "高波动"]
    buckets = []
    for k in range(3):
        idx = lab.index[lab.to_numpy() == k]
        sub = pair.reindex(idx).dropna()       # labels come from the bar index, values from the pair
        rest = pair.drop(sub.index)
        fb = fit(sub["a"], sub["b"]) if len(sub) else {"n": 0, "beta": None, "se": None}
        fr = fit(rest["a"], rest["b"]) if len(rest) else {"n": 0, "beta": None, "se": None}
        gap = None
        if fb.get("beta") is not None and fr.get("beta") is not None:
            gap = float(fb["beta"]) - float(fr["beta"])
        z = _z(gap, fb.get("se"), fr.get("se"))
        buckets.append({
            "name": names[k],
            "n": int(fb.get("n") or 0),
            "beta": _f(fb.get("beta")),
            "se": _f(fb.get("se")),
            "rest_n": int(fr.get("n") or 0),
            "rest_beta": _f(fr.get("beta")),
            "rest_se": _f(fr.get("se")),
            "gap_vs_rest": _f(gap),
            "gap_vs_pooled": None if fb.get("beta") is None else _f(float(fb["beta"]) - beta),
            "z": _f(z, 4),
            "inside": None if z is None else bool(abs(z) < Z95),
            "first": fb.get("first"),
            "last": fb.get("last"),
        })
    bs = [b["beta"] for b in buckets if b["beta"] is not None]
    spread = (max(bs) - min(bs)) if len(bs) >= 2 else None
    labelled_in_pair = int(sum(1 for t in pair.index
                               if lab.get(t) is not None and int(lab.get(t)) >= 0))

    # ---- halves (descriptive stability)
    half = len(pair) // 2
    halves = {}
    for nm, sl in (("first", slice(0, half)), ("second", slice(half, len(pair)))):
        f = fit(pair["a"].iloc[sl], pair["b"].iloc[sl])
        halves[nm] = {"n": int(f["n"]), "beta": _f(f["beta"]), "se": _f(f.get("se")),
                      "first": f.get("first"), "last": f.get("last")}
    if halves["first"]["beta"] is not None and halves["second"]["beta"] is not None:
        hgap = halves["second"]["beta"] - halves["first"]["beta"]
        halves["gap"] = _f(hgap)
        halves["z"] = _f(_z(hgap, halves["first"]["se"], halves["second"]["se"]), 4)
    else:
        halves["gap"] = None
        halves["z"] = None

    years = []
    for yr, grp in pair.groupby(pair.index.year):
        f = fit(grp["a"], grp["b"])
        years.append({"year": int(yr), "n": int(f["n"]), "beta": _f(f["beta"]), "se": _f(f.get("se"))})

    # ---- rolling beta / its own noise / what a constant costs
    roll = rolling_fit(pair)
    w_cb = W.sum(axis=1).reindex(bars).fillna(0.0) if len(W.columns) else pd.Series(0.0, index=bars)
    w_mean = float(w_cb.mean())

    # reuse gate #2: reproduce the parent's published rolling quantiles
    par_roll = par.get("rolling") or {}
    my_rb = roll["beta"].dropna()
    roll_gate = None
    if par_roll.get("median") is not None and len(my_rb):
        roll_gate = max(abs(float(my_rb.min()) - float(par_roll.get("min") or 0.0)),
                        abs(float(my_rb.median()) - float(par_roll.get("median") or 0.0)),
                        abs(float(my_rb.max()) - float(par_roll.get("max") or 0.0)))
        if roll_gate > ROLL_TOL:
            raise SystemExit("reuse gate: rolling quantiles differ from the parent's by %.3e" % roll_gate)

    hold_mask = w_cb.reindex(roll.index).fillna(0.0) > 0.0
    rb_h = roll.loc[hold_mask, "beta"].dropna()
    se_h = roll.loc[hold_mask, "se"].dropna()
    common = rb_h.index.intersection(se_h.index)
    rb_h, se_h = rb_h.reindex(common), se_h.reindex(common)

    sd_roll = float(rb_h.std(ddof=1)) if len(rb_h) > 2 else None
    mean_se = float(se_h.mean()) if len(se_h) else None
    noise_var = float((se_h ** 2).mean()) if len(se_h) else None
    true_sd = None
    noise_share = None
    if sd_roll is not None and noise_var is not None and sd_roll > 0.0:
        true_var = max(0.0, sd_roll * sd_roll - noise_var)
        true_sd = math.sqrt(true_var)
        noise_share = min(1.0, noise_var / (sd_roll * sd_roll))

    rule_fixed = (1.0 - WA_ETF) - WA_ETF * w_cb * beta
    rule_roll = (1.0 - WA_ETF) - WA_ETF * w_cb * roll["beta"].reindex(bars)
    diff = (rule_roll - rule_fixed) * 100.0
    mask = (w_cb > 0.0) & diff.notna()
    err = np.round(diff[mask].to_numpy(float), 4)
    mean_abs = float(np.abs(err).mean()) if len(err) else None
    max_abs = float(np.abs(err).max()) if len(err) else None
    share_over = float((np.abs(err) > 1.0).mean()) if len(err) else None

    one_se_pp = se * WA_ETF * w_mean * 100.0
    ci_half_pp = Z95 * one_se_pp

    holding_days = int((w_cb > 0).sum())
    last_hold = w_cb[w_cb > 0].index[-1] if holding_days else None
    rb_today = None
    if last_hold is not None and last_hold in roll.index:
        v = float(roll.at[last_hold, "beta"])
        rb_today = None if not math.isfinite(v) else v

    o = {
        "schema": "two-book-cb-beta-stability/v1",
        "generated": _now(),
        "evidence_cutoff": bars[-1].strftime("%Y-%m-%d"),
        "window": {"first": pair.index[0].strftime("%Y-%m-%d"),
                   "last": bars[-1].strftime("%Y-%m-%d"),
                   "factor_first": pair.index[0].strftime("%Y-%m-%d"),
                   "factor_last": pair.index[-1].strftime("%Y-%m-%d"),
                   "bars": int(len(pair)), "book_bars": int(len(bars))},
        "constants": {
            "wallet_w_etf": WA_ETF,
            "roll_window": ROLL_WINDOW,
            "state_window": STATE_WINDOW,
            "state_min_bars": STATE_MIN_BARS,
            "boot_block": BOOT_BLOCK,
            "boot_draws": BOOT_DRAWS,
            "z95": Z95,
            "min_bucket_n": MIN_BUCKET_N,
            "thin_se": THIN_SE,
            "money_pp": MONEY_PP,
            "state_line": STATE_LINE,
            "noise_share": NOISE_SHARE,
        },
        "parent": {
            "face": _rel(PARENT_CB),
            "sha16": _sha16(PARENT_CB),
            "beta": _f(par_beta),
            "r2": _f((par.get("factor") or {}).get("r2")),
            "n": (par.get("factor") or {}).get("n"),
            "window_last": ((par.get("window") or {}).get("last")),
            "rolling": {"min": _f(par_roll.get("min")), "median": _f(par_roll.get("median")),
                        "max": _f(par_roll.get("max"))},
        },
        "pooled": {
            "n": int(pooled["n"]),
            "beta": _f(beta),
            "se": _f(se),
            "r2": _f(pooled.get("r2")),
            "rho": _f(pooled.get("rho")),
            "s_a": _f(pooled.get("s_a")),
            "s_b": _f(pooled.get("s_b")),
            "ci_lo": _f(ci_lo),
            "ci_hi": _f(ci_hi),
            "ci_half_width": _f(Z95 * se),
            "first": pooled.get("first"),
            "last": pooled.get("last"),
        },
        "boot": {
            "draws": BOOT_DRAWS,
            "block": BOOT_BLOCK,
            "block_ci_lo": _f(blk_lo),
            "block_ci_hi": _f(blk_hi),
            "block_half_width": _f(None if blk_lo is None else (blk_hi - blk_lo) / 2.0),
            "iid_ci_lo": _f(iid_lo),
            "iid_ci_hi": _f(iid_hi),
            "iid_half_width": _f(None if iid_lo is None else (iid_hi - iid_lo) / 2.0),
            "width_ratio": _f(None if (blk_lo is None or iid_lo is None) else
                              (blk_hi - blk_lo) / (iid_hi - iid_lo)),
            "share_below_one": _f(float((blk[np.isfinite(blk)] < 1.0).mean()),
                                  4) if np.isfinite(blk).any() else None,
        },
        "states": {
            "key": "cb_book_trailing_vol_%dd_lag1" % STATE_WINDOW,
            "n_states": 3,
            "labelled_bars": labelled_in_pair,
            "buckets": buckets,
            "spread": _f(spread),
            "max_abs_gap": _f(max([abs(b["gap_vs_rest"]) for b in buckets
                                   if b["gap_vs_rest"] is not None], default=None)),
        },
        "halves": halves,
        "years": years,
        "time": {
            "n_hold_windows": int(len(rb_h)),
            "roll_min": _f(float(my_rb.min())) if len(my_rb) else None,
            "roll_median": _f(float(my_rb.median())) if len(my_rb) else None,
            "roll_max": _f(float(my_rb.max())) if len(my_rb) else None,
            "sd_roll": _f(sd_roll),
            "min": _f(float(rb_h.min())) if len(rb_h) else None,
            "max": _f(float(rb_h.max())) if len(rb_h) else None,
            "mean_roll_se": _f(mean_se),
            "noise_var": _f(noise_var, 8),
            "true_sd": _f(true_sd),
            "noise_share": _f(noise_share, 4),
            "parent_gate": _f(roll_gate, 8),
        },
        "money": {
            "w_cb_etf_mean": _f(w_mean),
            "one_se_pp": _f(one_se_pp),
            "ci_half_pp": _f(ci_half_pp),
            "days_compared": int(len(err)),
            "mean_abs_err_pp": _f(mean_abs),
            "max_abs_err_pp": _f(max_abs),
            "share_days_over_1pp": _f(share_over),
        },
        "today": {
            "date": last_hold.strftime("%Y-%m-%d") if last_hold is not None else None,
            "rolling_beta": _f(rb_today),
            "distance_sigmas": _f(None if rb_today is None else (rb_today - beta) / se),
            "holding_days": holding_days,
            "w_cb_etf_on_that_day": _f(float(w_cb.at[last_hold])) if last_hold is not None else None,
        },
        "books": {
            "etf": {"bars": meta_etf["bars"], "universe": meta_etf["universe"],
                    "hook_match_rel": meta_etf["hook_match_rel"]},
            "cb": {"panel_rows": meta_cb["panel_rows"], "codes": meta_cb["codes"],
                   "rebalances": meta_cb["rebalances"]},
        },
    }
    o["judge"] = judge(o)
    (o["verdict"], o["time_verdict"], o["money_verdict"],
     o["sleeve_verdict"], o["today_verdict"]) = o["judge"]
    return o


# ------------------------------------------------------------------ page
def render_md(o: dict) -> str:
    P_ = o["pooled"]
    B = o["boot"]
    S = o["states"]
    H = o["halves"]
    T_ = o["time"]
    M = o["money"]
    D = o["today"]
    C = o["constants"]
    L = []
    L.append("# β = 0.517 是一个数，还是一段时间？")
    L.append("")
    L.append("> 父面：`research/TWO-BOOK-CB-FACTOR-OVERLAP.md`（r2268）把钱包转债额度的规则定成")
    L.append("> `转债额度 = 30%% − 0.7 × w_cb_etf(t) × β`，β = %.3f，并把「条件 β」留作下一里程碑。"
             % (o["parent"]["beta"] or 0.0))
    L.append(">")
    L.append("> 本面先问一个更基本的问题：**那个 β 有多准，一个数够不够。** 不重算信号、不调参：")
    L.append("> ETF 书持仓走父面同一套 weight_hook 抓取（带钩子曲线须逐点复现已发布曲线，相对误差 %.1e），"
             % float(o["books"]["etf"]["hook_match_rel"] or 0.0))
    L.append("> 转债书原样调 `cb_book_and_grid`，回归直接调父面函数。两道复用门：全样本 β 必须逐位复现父面的 %.3f，"
             % float(o["parent"]["beta"] or 0.0))
    L.append("> 滚动 β 的 min/median/max 也必须复现父面（实测最大偏差 %.1e）。" % float(T_["parent_gate"] or 0.0))
    L.append("")
    L.append("<!-- BEGIN generated numbers -->")
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("**判词 `%s`**。" % o["verdict"])
    L.append("")
    L.append("时间面 `%s`｜钱面 `%s`｜固定值面 `%s`｜今天 `%s`。"
             % (o["time_verdict"], o["money_verdict"], o["sleeve_verdict"], o["today_verdict"]))
    L.append("")
    L.append("β = **%.3f**，标准误 **%.4f** → 解析 95%% 区间 **[%.3f, %.3f]**（%d 个重叠交易日，R² = %.3f）。"
             % (P_["beta"] or 0.0, P_["se"] or 0.0, P_["ci_lo"] or 0.0, P_["ci_hi"] or 0.0,
                P_["n"], P_["r2"] or 0.0))
    L.append("")
    L.append("换算成钱：一个标准误只等于额度上的 **%.3f 个百分点**，整个 95%% 区间也只有 **%.3f 个百分点**。"
             % (M["one_se_pp"] or 0.0, M["ci_half_pp"] or 0.0))
    L.append("")
    L.append("## 这个区间稳不稳：两种自举")
    L.append("")
    L.append("| | 下限 | 上限 | 半宽 |")
    L.append("|---|---:|---:|---:|")
    L.append("| 解析（OLS 斜率的 SE） | %.3f | %.3f | %.3f |"
             % (P_["ci_lo"] or 0.0, P_["ci_hi"] or 0.0, P_["ci_half_width"] or 0.0))
    L.append("| 块自举（%d 日一块，%d 次） | %s | %s | %s |"
             % (B["block"], B["draws"],
                "%.3f" % B["block_ci_lo"] if B["block_ci_lo"] is not None else "n/a",
                "%.3f" % B["block_ci_hi"] if B["block_ci_hi"] is not None else "n/a",
                "%.3f" % B["block_half_width"] if B["block_half_width"] is not None else "n/a"))
    L.append("| i.i.d. 自举（同一批数据打散） | %s | %s | %s |"
             % ("%.3f" % B["iid_ci_lo"] if B["iid_ci_lo"] is not None else "n/a",
                "%.3f" % B["iid_ci_hi"] if B["iid_ci_hi"] is not None else "n/a",
                "%.3f" % B["iid_half_width"] if B["iid_half_width"] is not None else "n/a"))
    L.append("")
    if B["width_ratio"] is not None:
        L.append("块自举的区间是 i.i.d. 版的 **%.2f 倍**——日收益有自相关，把每一天当成独立抽样会低估 β 的不确定度，"
                 "所以本面以块自举为准，i.i.d. 版留在表里当对照。" % B["width_ratio"])
        L.append("")
    if B["share_below_one"] is not None:
        L.append("自举的 %d 次里 β<1 的比例 **%s**——「转债 ETF 比转债书小一号」不是抽样的巧合。"
                 % (B["draws"], _p2(B["share_below_one"])))
        L.append("")
    L.append("## 按转债书的波动状态分档（标签只用 t 之前的数据）")
    L.append("")
    L.append("每档与**其余日子**比，不与含它自己的全样本比——两个重叠样本的估计不独立，那个 z 会偏保守。")
    L.append("")
    L.append("| 状态（滞后一日的 %d 日滚动波动） | 天数 | β | 标准误 | 其余日子 β | 差 | z | 差得出吗 |"
             % C["state_window"])
    L.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for b in S["buckets"]:
        L.append("| %s | %d | %s | %s | %s | %s | %s | %s |"
                 % (b["name"], b["n"],
                    "%.3f" % b["beta"] if b["beta"] is not None else "n/a",
                    "%.3f" % b["se"] if b["se"] is not None else "n/a",
                    "%.3f" % b["rest_beta"] if b["rest_beta"] is not None else "n/a",
                    ("%+.3f" % b["gap_vs_rest"]) if b["gap_vs_rest"] is not None else "n/a",
                    ("%+.2f" % b["z"]) if b["z"] is not None else "n/a",
                    ("是" if b["inside"] else "否") if b["inside"] is not None else "n/a"))
    L.append("")
    if S["spread"] is not None:
        L.append("三档之间最大差 **%.3f**；|z| > 1.96 才算这一次分档真的分出了不同的 β。" % S["spread"])
        L.append("")
    L.append("## β 随时间摆动吗：摆动的成分拆开看")
    L.append("")
    L.append("滚动 %d 日 β 在持有日上的观测摆动（标准差）**%s**，而每个窗口自己的估计标准误平均 %s。"
             % (C["roll_window"],
                "%.3f" % T_["sd_roll"] if T_["sd_roll"] is not None else "n/a",
                "%.3f" % T_["mean_roll_se"] if T_["mean_roll_se"] is not None else "n/a"))
    L.append("")
    L.append("| | 值 |")
    L.append("|---|---:|")
    L.append("| 持有日上的滚动窗口数 | %d |" % T_["n_hold_windows"])
    L.append("| 观测摆动（sd of 滚动 β） | %s |" % ("%.3f" % T_["sd_roll"] if T_["sd_roll"] is not None else "n/a"))
    L.append("| 持有日上的滚动 β 区间 | %s ~ %s |"
             % ("%.3f" % T_["min"] if T_["min"] is not None else "n/a",
                "%.3f" % T_["max"] if T_["max"] is not None else "n/a"))
    L.append("| 全部窗口的滚动 β（与父面同口径） | %s ~ %s（中位 %s） |"
             % ("%.3f" % T_["roll_min"] if T_["roll_min"] is not None else "n/a",
                "%.3f" % T_["roll_max"] if T_["roll_max"] is not None else "n/a",
                "%.3f" % T_["roll_median"] if T_["roll_median"] is not None else "n/a"))
    L.append("| 每个窗口自己的标准误（均值） | %s |"
             % ("%.3f" % T_["mean_roll_se"] if T_["mean_roll_se"] is not None else "n/a"))
    L.append("| 扣掉估计噪声后剩下的真实摆动 | %s |"
             % ("%.3f" % T_["true_sd"] if T_["true_sd"] is not None else "n/a"))
    L.append("| 观测方差里由噪声解释的份额 | %s |"
             % ("%.1f%%" % (100.0 * T_["noise_share"]) if T_["noise_share"] is not None else "n/a"))
    L.append("")
    L.append("读法：真实摆动² = 观测摆动² − 平均估计方差。若噪声解释了绝大部分，那滚动 β 的起伏**不是**"
             "「β 变了」，而是「60 天太短、估不准」。")
    L.append("")
    L.append("## 用固定 β 会不会砍错：额度上的差")
    L.append("")
    L.append("| | 值 |")
    L.append("|---|---:|")
    L.append("| ETF 书里转债 ETF 的权重（全窗均值） | %s |" % _p2(M["w_cb_etf_mean"]))
    L.append("| 固定 β vs 滚动 β：平均绝对差 | %s |"
             % ("%.3f 个百分点" % M["mean_abs_err_pp"] if M["mean_abs_err_pp"] is not None else "n/a"))
    L.append("| 同上：最大差 | %s |"
             % ("%.3f 个百分点" % M["max_abs_err_pp"] if M["max_abs_err_pp"] is not None else "n/a"))
    L.append("| 同上：差超 1 个百分点的日子占比 | %s |" % _p2(M["share_days_over_1pp"]))
    L.append("| 参与比较的持有日 | %d 天 |" % M["days_compared"])
    L.append("| β 的一个标准误 → 额度 | %.3f 个百分点 |" % (M["one_se_pp"] or 0.0))
    L.append("| β 的 95%% 区间半宽 → 额度 | %.3f 个百分点 |" % (M["ci_half_pp"] or 0.0))
    L.append("")
    L.append("这两组数回答的是两件不同的事：**上面那组**是「换成一个会动的 β 会改动多少额度」，"
             "**下面两行**是「β 自己估不准会让额度错多少」。前者是策略选择，后者是测量精度。")
    L.append("")
    L.append("**该怎么做（本面的建议）**：全样本 β 是**测得准**的（±%.3f → 额度 ±%.3f 个百分点），"
             "所以用它当「平均该砍多少」是对的；而滚动 β 的真摆动有 %.3f，说明**逐日精确是拿不到的**。"
             "于是：规则继续用常数 β，但页面/执行单上不要把它写成「这一天该砍多少」，只能写成「这段时间平均该砍多少」；"
             "要逐日精度就得用更长的窗口（估得更准但更慢）——本面未做那条线的敏感性。"
             % (P_["se"] or 0.0, M["ci_half_pp"] or 0.0, T_["true_sd"] or 0.0))
    L.append("")
    L.append("## 时间上稳不稳（描述，不作判据）")
    L.append("")
    L.append("| 段 | 天数 | β | 标准误 |")
    L.append("|---|---:|---:|---:|")
    for nm, lab in (("first", "前半段"), ("second", "后半段")):
        h = H.get(nm) or {}
        L.append("| %s（%s → %s） | %d | %s | %s |"
                 % (lab, h.get("first") or "n/a", h.get("last") or "n/a", h.get("n") or 0,
                    "%.3f" % h["beta"] if h.get("beta") is not None else "n/a",
                    "%.3f" % h["se"] if h.get("se") is not None else "n/a"))
    L.append("")
    if H.get("gap") is not None:
        L.append("前后两半差 **%+.3f**，z = **%+.2f**——%s。"
                 % (H["gap"], H["z"] or 0.0,
                    "两半之间没有可分辨的漂移" if abs(H["z"] or 0.0) < Z95 else "两半之间确有可分辨的漂移"))
        L.append("")
    L.append("| 年 | 天数 | β | 标准误 |")
    L.append("|---|---:|---:|---:|")
    for y in o["years"]:
        L.append("| %d | %d | %s | %s |"
                 % (y["year"], y["n"],
                    "%.3f" % y["beta"] if y["beta"] is not None else "n/a",
                    "%.3f" % y["se"] if y["se"] is not None else "n/a"))
    L.append("")
    L.append("逐年只有几十个重叠日，标准误很大，所以这一列只作稳定性描述。")
    L.append("")
    L.append("## 今天")
    L.append("")
    if D["date"] is None:
        L.append("全窗没有持有转债 ETF 的日子，没有可比的读数。")
    else:
        L.append("最后一次持有转债 ETF 那天（**%s**，ETF 书里权重 %s）滚动 %d 日 β = **%s**，"
                 "距离全样本 β %.3f 有 **%s 个标准误**，%s。"
                 % (D["date"], _p2(D["w_cb_etf_on_that_day"]), C["roll_window"],
                    "%.3f" % D["rolling_beta"] if D["rolling_beta"] is not None else "n/a",
                    P_["beta"] or 0.0,
                    "%.2f" % D["distance_sigmas"] if D["distance_sigmas"] is not None else "n/a",
                    "落在解析区间内" if "OUTSIDE" not in o["today_verdict"] else "落在解析区间外"))
        L.append("")
        L.append("这一行读的是**最后一天还有转债 ETF 的日子**，不是面板最后一天——没有持仓就没有篮子，不硬造读数。"
                 "「今天偏离几个标准误」和上一节的噪声份额要一起读：偏离大而噪声份额高，说明那是窗口短，不是 β 变了。")
    L.append("")
    L.append("## 边界与限制（本面没有回答的）")
    L.append("")
    L.append("- β 是**已实现**的等价性，不是预测性的；本面只量化它自己的抽样误差。")
    L.append("- 状态分档用的是转债书**自己的**波动；用篮子波动或市场波动分档可能给出不同切面，本面未做。")
    L.append("- 分档是按**扩张分位**切的，所以各档天数天然不等（高波动段在这个样本里本来就少）；"
             "超过 %.2f 的标准误照样报 no power，不做「探不出就等于恒定」的推断。" % C["thin_se"])
    L.append("- 块自举的块长 %d 是选出来的（约一个换手周期），不是从数据标定；区间宽度对块长有依赖，未做块长敏感性。"
             % B["block"])
    L.append("- 方差分解假设各窗口的估计误差相互独立，相邻窗口其实高度重叠，所以「真实摆动」这一列偏乐观。")
    L.append("- 篮子的取价覆盖与等权近似沿用父面构造，未穿透转债 ETF 的成分券。")
    L.append("")
    L.append("## 怎么验证这一页")
    L.append("")
    L.append("```")
    L.append("python scripts/two_book_cb_beta_stability.py --selftest   # 离线自检（合成数据）")
    L.append("python scripts/two_book_cb_beta_stability.py --check      # 输入摘要 + 页面逐字重渲染 + 算术 + 判词重推")
    L.append("python qa/two_book_cb_beta_stability_negctl.py           # 在临时副本上九条负控")
    L.append("```")
    L.append("")
    L.append("<!-- END generated numbers -->")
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
    print("verdict=%s time=%s money=%s sleeve=%s today=%s beta=%.4f se=%.4f ci=[%.3f,%.3f] "
          "sd_roll=%s mean_se=%s noise_share=%s"
          % (o["verdict"], o["time_verdict"], o["money_verdict"], o["sleeve_verdict"],
             o["today_verdict"], o["pooled"]["beta"], o["pooled"]["se"],
             o["pooled"]["ci_lo"], o["pooled"]["ci_hi"], o["time"]["sd_roll"],
             o["time"]["mean_roll_se"], o["time"]["noise_share"]))
    return 0


def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE: face missing (run --write)")
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)
    if (o.get("parent") or {}).get("sha16") != _sha16(PARENT_CB):
        print("STALE: the parent cb-factor face moved under this one (re-run --write)")
        return 3
    with open(PARENT_CB, encoding="utf-8") as f:
        par = json.load(f)
    par_last = ((par.get("window") or {}).get("last"))
    if par_last and o["window"]["last"] != par_last:
        print("STALE: this face ends %s but the parent ends %s (re-run --write)"
              % (o["window"]["last"], par_last))
        return 3

    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        print("CHECK FAILED: page differs from its own render (hand edit?)")
        return 4

    P_ = o["pooled"]
    if P_.get("beta") is None or P_.get("se") is None:
        print("CHECK FAILED: no pooled beta/se on the face")
        return 4

    # reuse gate #1: the pooled beta must be the parent's published number
    par_beta = (o["parent"] or {}).get("beta")
    if par_beta is not None and abs(P_["beta"] - float(par_beta)) > REUSE_TOL:
        print("CHECK FAILED: pooled beta %.6f is not the parent's %.6f" % (P_["beta"], float(par_beta)))
        return 4
    # reuse gate #2: the rolling quantiles must be the parent's published ones
    pr = o["parent"].get("rolling") or {}
    if pr.get("median") is not None:
        d = max(abs((pr["min"] or 0.0) - (o["time"]["roll_min"] or 0.0)),
                abs((pr["median"] or 0.0) - (o["time"]["roll_median"] or 0.0)),
                abs((pr["max"] or 0.0) - (o["time"]["roll_max"] or 0.0)))
        if d > ROLL_TOL:
            print("CHECK FAILED: rolling quantiles differ from the parent by %.3e" % d)
            return 4

    # identity: beta == rho * s_b / s_a and r2 == rho^2
    if abs(P_["beta"] - P_["rho"] * P_["s_b"] / P_["s_a"]) > 1e-5:
        print("CHECK FAILED: beta is not rho*s_b/s_a")
        return 4
    if abs(P_["r2"] - P_["rho"] ** 2) > 1e-5:
        print("CHECK FAILED: r2 is not rho^2")
        return 4

    # identity: the standard error is the OLS slope error
    want_se = (P_["s_b"] / P_["s_a"]) * math.sqrt(max(0.0, 1.0 - P_["r2"]) / (P_["n"] - 2.0))
    if abs(want_se - P_["se"]) > 1e-5:
        print("CHECK FAILED: se %.6f is not (s_b/s_a)*sqrt((1-r2)/(n-2)) = %.6f" % (P_["se"], want_se))
        return 4

    # identity: the analytic interval is beta +- z95*se
    if abs((P_["ci_hi"] - P_["beta"]) - Z95 * P_["se"]) > 1e-5:
        print("CHECK FAILED: ci_hi is not beta + z95*se")
        return 4
    if abs((P_["beta"] - P_["ci_lo"]) - Z95 * P_["se"]) > 1e-5:
        print("CHECK FAILED: ci_lo is not beta - z95*se")
        return 4

    # identity: every bucket gap/z is the arithmetic on its own numbers
    for b in o["states"]["buckets"]:
        if b.get("beta") is None:
            continue
        if b.get("rest_beta") is None:
            print("CHECK FAILED: bucket %s has a beta but no rest beta" % b["name"])
            return 4
        if abs((b["beta"] - b["rest_beta"]) - b["gap_vs_rest"]) > 1e-5:
            print("CHECK FAILED: bucket %s gap is not beta - rest_beta" % b["name"])
            return 4
        if abs((b["beta"] - P_["beta"]) - b["gap_vs_pooled"]) > 1e-5:
            print("CHECK FAILED: bucket %s gap_vs_pooled is not beta - pooled" % b["name"])
            return 4
        if b.get("se") is not None and b.get("rest_se") is not None:
            den = math.sqrt(b["se"] ** 2 + b["rest_se"] ** 2)
            if abs(b["gap_vs_rest"] / den - b["z"]) > 1e-3:
                print("CHECK FAILED: bucket %s z is not gap/sqrt(se_k^2+se_rest^2)" % b["name"])
                return 4
            if bool(abs(b["z"]) < Z95) != bool(b["inside"]):
                print("CHECK FAILED: bucket %s inside flag disagrees with its own z" % b["name"])
                return 4
        if (b["n"] + b["rest_n"]) != o["pooled"]["n"]:
            print("CHECK FAILED: bucket %s n + rest_n does not add up to the pooled n" % b["name"])
            return 4
    bs = [b["beta"] for b in o["states"]["buckets"] if b.get("beta") is not None]
    if len(bs) >= 2 and abs((max(bs) - min(bs)) - (o["states"]["spread"] or 0.0)) > 1e-6:
        print("CHECK FAILED: spread is not max - min of the bucket betas")
        return 4

    # identity: the variance decomposition is its own arithmetic
    T_ = o["time"]
    if T_["sd_roll"] is not None and T_["noise_var"] is not None:
        want_true = math.sqrt(max(0.0, T_["sd_roll"] ** 2 - T_["noise_var"]))
        if abs(want_true - (T_["true_sd"] or 0.0)) > 1e-5:
            print("CHECK FAILED: true_sd is not sqrt(sd^2 - noise_var)")
            return 4
        want_share = min(1.0, T_["noise_var"] / (T_["sd_roll"] ** 2))
        if abs(want_share - (T_["noise_share"] or 0.0)) > 1e-4:
            print("CHECK FAILED: noise_share is not noise_var/sd^2")
            return 4

    # identity: the money column is arithmetic on the pooled numbers
    M = o["money"]
    want_one = P_["se"] * WA_ETF * M["w_cb_etf_mean"] * 100.0
    if abs(want_one - M["one_se_pp"]) > 1e-5:
        print("CHECK FAILED: one_se_pp is not se*0.7*mean_w*100")
        return 4
    if abs(Z95 * want_one - M["ci_half_pp"]) > 1e-4:
        print("CHECK FAILED: ci_half_pp is not z95*one_se_pp")
        return 4

    # the verdicts must follow from the numbers on the face
    want_j = judge(o)
    if [o.get("verdict"), o.get("time_verdict"), o.get("money_verdict"),
            o.get("sleeve_verdict"), o.get("today_verdict")] != want_j:
        print("CHECK FAILED: verdicts %s but its own numbers say %s"
              % ([o.get("verdict"), o.get("time_verdict"), o.get("money_verdict"),
                  o.get("sleeve_verdict"), o.get("today_verdict")], want_j))
        return 4

    print("CHECK OK beta=%.4f se=%.4f ci=[%.3f,%.3f] block_ci=[%s,%s] spread=%s "
          "noise_share=%s one_se=%.4fpp n=%d"
          % (P_["beta"], P_["se"], P_["ci_lo"], P_["ci_hi"],
             o["boot"]["block_ci_lo"], o["boot"]["block_ci_hi"],
             o["states"]["spread"], o["time"]["noise_share"], M["one_se_pp"] or 0.0, P_["n"]))
    return 0


# ------------------------------------------------------------------ selftest
def _synth(seed=0, n=1400, beta=0.5, vol_a=0.010, vol_e=0.004, state_beta=None):
    """Synthetic pair. If state_beta=(lo,hi) the beta of b on a depends on a's own vol state."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-01", periods=n)
    a = rng.normal(0.0004, vol_a, n)
    e = rng.normal(0.0, vol_e, n)
    if state_beta is None:
        b = beta * a + e
    else:
        vol = pd.Series(a, index=idx).rolling(20, min_periods=10).std().bfill().to_numpy()
        hi = vol > np.median(vol)
        b = np.where(hi, state_beta[1], state_beta[0]) * a + e
    return pd.Series(a, index=idx), pd.Series(b, index=idx)


def selftest() -> int:
    ok = [0]
    tot = [0]

    def leg(name, cond, extra=""):
        tot[0] += 1
        if cond:
            ok[0] += 1
            print("  ok   %s %s" % (name, extra))
        else:
            print("  FAIL %s %s" % (name, extra))

    ra, rb = _synth()

    # L1 the standard error matches a direct OLS slope error
    f = fit(ra, rb)
    x = ra.to_numpy(float)
    y = rb.to_numpy(float)
    A_ = np.column_stack([np.ones(len(x)), x])
    coef, _res, _rank, _sv = np.linalg.lstsq(A_, y, rcond=None)
    resid = y - A_ @ coef
    s2 = float(resid @ resid) / (len(x) - 2)
    se_direct = math.sqrt(s2 / float(((x - x.mean()) ** 2).sum()))
    leg("L1 se matches the direct OLS slope error",
        abs(se_direct - f["se"]) < 1e-9 and abs(coef[1] - f["beta"]) < 1e-9,
        "se=%.6f direct=%.6f beta=%.4f" % (f["se"], se_direct, f["beta"]))

    # L2 a constant-beta series has no state the split can see
    lab = state_labels(trailing_vol(ra).shift(1), min_bars=STATE_MIN_BARS, n_states=3)
    zs = []
    pair0 = pd.concat([ra.rename("a"), rb.rename("b")], axis=1).dropna()
    for k in range(3):
        ix = lab.index[lab.to_numpy() == k]
        sub = pair0.reindex(ix).dropna()
        rest = pair0.drop(sub.index)
        gb = fit(sub["a"], sub["b"])
        gr = fit(rest["a"], rest["b"])
        zs.append(_z(gb["beta"] - gr["beta"], gb["se"], gr["se"]))
    leg("L2 constant beta: every state z is inside 1.96",
        len(zs) == 3 and all(abs(z) < Z95 for z in zs),
        "z=%s" % ["%.2f" % z for z in zs])

    # L3 a truly state-dependent beta IS separated by the same split
    ra3, rb3 = _synth(seed=5, state_beta=(0.2, 1.0))
    pair3 = pd.concat([ra3.rename("a"), rb3.rename("b")], axis=1).dropna()
    lab3 = state_labels(trailing_vol(ra3).shift(1), min_bars=STATE_MIN_BARS, n_states=3)
    hi_ix = lab3.index[lab3.to_numpy() == 2]
    sub_h = pair3.reindex(hi_ix).dropna()
    rest_h = pair3.drop(sub_h.index)
    gh = fit(sub_h["a"], sub_h["b"])
    gr = fit(rest_h["a"], rest_h["b"])
    zh = _z(gh["beta"] - gr["beta"], gh["se"], gr["se"])
    leg("L3 state-dependent beta is separated from the rest",
        gh["beta"] > gr["beta"] and zh > Z95, "hi=%.3f rest=%.3f z=%+.2f" % (gh["beta"], gr["beta"], zh))

    # L4 the block bootstrap interval covers the true beta
    a_np = ra.to_numpy(float)
    b_np = rb.to_numpy(float)
    blk = block_bootstrap_beta(a_np, b_np, block=BOOT_BLOCK, draws=200, seed=7)
    lo, hi = _ci(blk)
    leg("L4 block bootstrap covers the truth", lo < 0.5 < hi and hi - lo > 0.0,
        "ci=[%.3f,%.3f]" % (lo, hi))

    # L5 the state label never sees the bar it labels (no lookahead)
    rngn = np.random.default_rng(3)
    vol = pd.Series(np.abs(rngn.normal(1.0, 0.1, 400)), index=pd.bdate_range("2020-01-01", periods=400))
    lab_v = state_labels(vol, min_bars=STATE_MIN_BARS, n_states=3).to_numpy()
    vol2 = vol.copy()
    vol2.iloc[200:] = vol2.iloc[200:] * 10.0
    lab2 = state_labels(vol2, min_bars=STATE_MIN_BARS, n_states=3).to_numpy()
    leg("L5 label at t is blind to bars >= t", bool((lab_v[:200] == lab2[:200]).all()),
        "moved=%d" % int((lab_v[:200] != lab2[:200]).sum()))

    # L6 on a stationary vol series the expanding terciles are balanced; warm-up stays unlabelled
    rngs = np.random.default_rng(23)
    vol_s = pd.Series(np.abs(rngs.normal(1.0, 0.15, 1200)), index=pd.bdate_range("2018-01-01", periods=1200))
    lab_s = state_labels(vol_s, min_bars=STATE_MIN_BARS, n_states=3)
    counts = [int((lab_s.to_numpy() == k).sum()) for k in range(3)]
    warm = int((lab_s.to_numpy() < 0).sum())
    leg("L6 stationary vol -> balanced terciles, warm-up unlabelled",
        min(counts) > 0.75 * (sum(counts) / 3.0) and warm >= STATE_MIN_BARS,
        "counts=%s warmup=%d" % (counts, warm))

    # L7 rolling_fit reproduces the parent's rolling_beta and reports its own SE
    import two_book_cb_factor_overlap as P
    pair7 = pd.concat([ra.rename("a"), rb.rename("b")], axis=1).dropna()
    mine = rolling_fit(pair7, window=ROLL_WINDOW, minp=ROLL_MIN_BARS)["beta"].dropna()
    theirs = P.rolling_beta(pair7["a"], pair7["b"]).dropna()
    same = (len(mine) == len(theirs)) and float((mine - theirs).abs().max()) < 1e-12
    sev = rolling_fit(pair7, window=ROLL_WINDOW, minp=ROLL_MIN_BARS)["se"].dropna()
    leg("L7 rolling_fit reproduces the parent's rolling beta and has a live SE",
        same and len(sev) == len(mine) and bool((sev > 0).all()),
        "n=%d max_dev=%.1e se_med=%.4f" % (len(mine), float((mine - theirs).abs().max()), float(sev.median())))

    # L8 a pure-noise rolling beta: the decomposition says the wobble is its own noise
    rng8 = np.random.default_rng(31)
    n8 = 1200
    idx8 = pd.bdate_range("2016-01-01", periods=n8)
    a8 = rng8.normal(0.0004, 0.010, n8)
    b8 = 0.5 * a8 + rng8.normal(0.0, 0.004, n8)
    pair8 = pd.DataFrame({"a": a8, "b": b8}, index=idx8)
    r8 = rolling_fit(pair8)
    sd8 = float(r8["beta"].dropna().std(ddof=1))
    nv8 = float((r8["se"].dropna() ** 2).mean())
    share8 = min(1.0, nv8 / (sd8 * sd8))
    leg("L8a constant beta -> noise explains most of the rolling wobble",
        share8 >= NOISE_SHARE, "sd=%.4f noise_share=%.3f" % (sd8, share8))

    # L9 a beta that truly ramps: the decomposition leaves real movement on the table
    ramp = np.linspace(0.2, 0.9, n8)
    b9 = ramp * a8 + rng8.normal(0.0, 0.0002, n8)
    r9 = rolling_fit(pd.DataFrame({"a": a8, "b": b9}, index=idx8))
    sd9 = float(r9["beta"].dropna().std(ddof=1))
    nv9 = float((r9["se"].dropna() ** 2).mean())
    share9 = min(1.0, nv9 / (sd9 * sd9))
    leg("L9a a real ramp is NOT explained away as noise",
        share9 < NOISE_SHARE and math.sqrt(max(0.0, sd9 ** 2 - nv9)) > 0.1,
        "sd=%.4f noise_share=%.3f true_sd=%.3f"
        % (sd9, share9, math.sqrt(max(0.0, sd9 ** 2 - nv9))))

    # L10 the five verdicts are each reachable and driven by their own numbers
    def face(state_z, bucket_n=300, bucket_se=0.02, ci_half=0.2, mean_err=0.5,
             rb_today=0.5, ci=(0.47, 0.56), noise_share=0.9, sd_roll=0.12):
        gap = state_z * 0.04
        return {
            "pooled": {"beta": 0.517, "se": 0.0221, "ci_lo": ci[0], "ci_hi": ci[1]},
            "states": {"n_states": 3,
                       "buckets": [{"name": n, "n": bucket_n, "beta": 0.517 + gap,
                                    "se": bucket_se, "rest_n": 160, "rest_beta": 0.517,
                                    "rest_se": bucket_se, "gap_vs_rest": gap, "z": state_z,
                                    "inside": bool(abs(state_z) < Z95)}
                                   for n in ("低波动", "中波动", "高波动")]},
            "time": {"sd_roll": sd_roll, "noise_share": noise_share},
            "money": {"ci_half_pp": ci_half, "mean_abs_err_pp": mean_err},
            "today": {"rolling_beta": rb_today},
        }

    j_flat = judge(face(0.5))
    j_move = judge(face(3.0))
    j_thin = judge(face(3.0, bucket_n=20))
    j_thin_se = judge(face(3.0, bucket_se=0.2))
    j_rich = judge(face(0.5, ci_half=2.0, mean_err=3.0))
    j_real = judge(face(0.5, noise_share=0.2))
    leg("L10a flat -> cannot be told apart", j_flat[0] == "THE_STATE_BETAS_CANNOT_BE_TOLD_APART_FROM_ONE_NUMBER", j_flat[0])
    leg("L10b a big z -> the beta moves", j_move[0] == "THE_BETA_DOES_MOVE_WITH_THE_VOLATILITY_STATE", j_move[0])
    leg("L10c a thin bucket -> no power", j_thin[0] == "THE_CONDITIONAL_SPLIT_HAS_NO_POWER", j_thin[0])
    leg("L10d a wide SE -> no power", j_thin_se[0] == "THE_CONDITIONAL_SPLIT_HAS_NO_POWER", j_thin_se[0])
    leg("L10e high noise share -> the wobble is its own noise",
        j_flat[1] == "THE_TIME_VARIATION_IS_MOSTLY_ITS_OWN_ESTIMATION_NOISE", j_flat[1])
    leg("L10f a low noise share -> the beta really moves",
        j_real[1] == "THE_BETA_REALLY_MOVES_OVER_TIME", j_real[1])
    leg("L10g immaterial uncertainty -> less than half a point",
        j_flat[2] == "THE_BETA_UNCERTAINTY_IS_WORTH_LESS_THAN_HALF_A_POINT_OF_SLEEVE", j_flat[2])
    leg("L10h material uncertainty -> more than half a point",
        j_rich[2] == "THE_BETA_UNCERTAINTY_COSTS_MORE_THAN_HALF_A_POINT_OF_SLEEVE", j_rich[2])
    leg("L10i fixed number within a point",
        j_flat[3] == "THE_FIXED_NUMBER_MIS_STATES_THE_SLEEVE_BY_LESS_THAN_A_POINT", j_flat[3])
    leg("L10j fixed number beyond a point",
        j_rich[3] == "THE_FIXED_NUMBER_MIS_STATES_THE_SLEEVE_BY_MORE_THAN_A_POINT", j_rich[3])
    leg("L10k today inside the pooled interval",
        j_flat[4] == "TODAYS_READING_IS_INSIDE_THE_POOLED_INTERVAL", j_flat[4])
    leg("L10l today outside the pooled interval",
        judge(face(0.5, rb_today=1.2))[4] == "TODAYS_READING_IS_OUTSIDE_THE_POOLED_INTERVAL")
    leg("L10m no reading -> honest word",
        judge(face(0.5, rb_today=None))[4] == "TODAY_THERE_IS_NO_READING_TO_COMPARE")

    # L11 the page renders the decisions from the object it is given
    o = {
        "schema": "x", "generated": "2026-01-01T00:00:00+08:00", "evidence_cutoff": "2026-01-01",
        "window": {"first": "2020-01-02", "last": "2026-01-01", "bars": 400, "book_bars": 500},
        "constants": {"wallet_w_etf": WA_ETF, "roll_window": ROLL_WINDOW, "state_window": STATE_WINDOW,
                      "state_min_bars": STATE_MIN_BARS, "boot_block": BOOT_BLOCK, "boot_draws": BOOT_DRAWS,
                      "z95": Z95, "min_bucket_n": MIN_BUCKET_N, "thin_se": THIN_SE,
                      "money_pp": MONEY_PP, "state_line": STATE_LINE, "noise_share": NOISE_SHARE},
        "parent": {"face": "results/two_book_cb_factor_overlap.json", "sha16": "x", "beta": 0.517,
                   "r2": 0.533, "n": 480, "window_last": "2026-01-01",
                   "rolling": {"min": 0.279, "median": 0.542, "max": 0.804}},
        "pooled": {"n": 480, "beta": 0.5168, "se": 0.0221, "r2": 0.533, "rho": 0.73,
                   "s_a": 0.1112, "s_b": 0.0787, "ci_lo": 0.473, "ci_hi": 0.560,
                   "ci_half_width": 0.043, "first": "2021-07-29", "last": "2026-07-14"},
        "boot": {"draws": 1000, "block": 20, "block_ci_lo": 0.43, "block_ci_hi": 0.60,
                 "block_half_width": 0.082, "iid_ci_lo": 0.46, "iid_ci_hi": 0.58,
                 "iid_half_width": 0.060, "width_ratio": 1.38, "share_below_one": 1.0},
        "states": {"key": "k", "n_states": 3, "labelled_bars": 300,
                   "buckets": [{"name": "低波动", "n": 271, "beta": 0.511, "se": 0.033,
                                "rest_n": 209, "rest_beta": 0.524, "rest_se": 0.032,
                                "gap_vs_rest": -0.013, "gap_vs_pooled": -0.006,
                                "z": -0.28, "inside": True,
                                "first": "2021-07-29", "last": "2026-01-12"}],
                   "spread": 0.05, "max_abs_gap": 0.031},
        "halves": {"first": {"n": 240, "beta": 0.54, "se": 0.029, "first": "2021-07-29", "last": "2022-08-23"},
                   "second": {"n": 240, "beta": 0.474, "se": 0.036, "first": "2022-08-24", "last": "2026-07-14"},
                   "gap": -0.066, "z": -1.44},
        "years": [{"year": 2024, "n": 120, "beta": 0.52, "se": 0.09}],
        "time": {"n_hold_windows": 441, "sd_roll": 0.118, "min": 0.30, "max": 0.80,
                 "roll_min": 0.279, "roll_median": 0.542, "roll_max": 0.804,
                 "mean_roll_se": 0.061, "noise_var": 0.0037, "true_sd": 0.0,
                 "noise_share": 1.0, "parent_gate": 0.0},
        "money": {"w_cb_etf_mean": 0.0668, "one_se_pp": 0.1035, "ci_half_pp": 0.2029,
                  "days_compared": 441, "mean_abs_err_pp": 2.29, "max_abs_err_pp": 8.05,
                  "share_days_over_1pp": 0.70},
        "today": {"date": "2026-07-14", "rolling_beta": 0.65, "distance_sigmas": 6.0,
                  "holding_days": 480, "w_cb_etf_on_that_day": 0.14},
        "books": {"etf": {"bars": 500, "universe": 10, "hook_match_rel": 0.0},
                  "cb": {"panel_rows": 10, "codes": 5, "rebalances": 3}},
    }
    o["judge"] = judge(o)
    (o["verdict"], o["time_verdict"], o["money_verdict"],
     o["sleeve_verdict"], o["today_verdict"]) = o["judge"]
    page = render_md(o)
    leg("L11 page carries its own decisions",
        o["verdict"] in page and o["time_verdict"] in page and o["money_verdict"] in page
        and o["sleeve_verdict"] in page and o["today_verdict"] in page
        and "0.517" in page and "β" in page, "%d bytes" % len(page))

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
