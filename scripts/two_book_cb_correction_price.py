"""两本书的转债额度修正：这条规则到底值多少钱（r2272·bm-c）。

父面：`research/TWO-BOOK-CB-FACTOR-OVERLAP.md`（r2268）把钱包转债额度定成
`30% ? 0.7 × w_cb_etf × β`，β=0.517；`TWO-BOOK-CB-BETA-STABILITY.md`（r2269）证明常数测
得准但逐日拿不到；`TWO-BOOK-CB-BETA-WINDOW.md`（r2271）证明换窗口换不来逐日精度。
三张面都用「额度百分点」计价——**没有一张面把这条规则折成钱**。

本面只问一句：把修正真的执行（砍下来的钱按 GC001 日滚拿利息），这本钱包在
「同一风险预算」下多了/少了多少年化？三个问题：

  1. 修正本身值多少（R2 对 R0）？
  2. β 用 1 还是 0.517（R1 对 R2）值多少？
  3. 常数 β 还是滚动 60 日 β（R3 对 R2）值多少？

比较口径不是裸年化（各臂风险不同，不可比），而是**缩放后年化**：本公司的书按 8% 波动
目标运行，钱包实测波动 8.77% > 8%，所以每臂都按 `scale = min(1, 8%/σ)` 缩到同一条
风险线，剩下 `1-scale` 的钱去 GC001 拿利息。这样四臂同风险，差的就是钱。

用法：
  python scripts/two_book_cb_correction_price.py            # derive + 写两面
  python scripts/two_book_cb_correction_price.py --check    # 只校验（rc0 / rc3 STALE / rc4 违规）
  python scripts/two_book_cb_correction_price.py --selftest # 离线自检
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
OUT_JSON = os.path.join(ROOT, "results", "two_book_cb_correction_price.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-CB-CORRECTION-PRICE.md")

PARENT_OVERLAP = os.path.join(ROOT, "results", "two_book_cb_factor_overlap.json")
PARENT_WALLET = os.path.join(ROOT, "results", "two_book_joint_drawdown.json")

WA_ETF = 0.70              # the wallet weight of the ETF book (every parent face prices this)
WA_CB = 0.30               # the wallet weight of the convertible book
REBAL_COST_BP = 10.0       # per side, on the weight reset turnover (the parents' own cost)
PERIOD = "M"               # the wallet resets monthly (the parents' own period)
TARGET_VOL = 0.08          # the ETF book's own vol target; the wallet inherits it as its line
SCALE_FLOOR_PP = 0.10      # pp of scaled CAGR needed before a difference is called money
ROLL_WINDOW = 60           # bars for the rolling beta (the parents' own window)
MIN_ROLL_BARS = 40         # the parents' own floor; below this a rolling reading is not printed
BETA_GATE_TOL = 2.0e-6     # parent's published beta must equal our recomputation
WCB_GATE_TOL = 2.0e-6      # parent's published mean w_cb must equal our recomputation
WALLET_GATE_TOL = 5.0e-6   # R0 must land on the parent's published 70/30 wallet
SCALE_ID_TOL = 5.0e-5      # the published vol is stored to 6dp; one ulp moves the scale ~5e-6
RULE_NAMES = ("R0_raw", "R1_beta1", "R2_beta_hat", "R3_rolling")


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


def _pp(x):
    v = _f(x, 6)
    return "n/a" if v is None else "%+.2f 个百分点" % (100.0 * v)


def _ppp(x):
    """A value already in percentage points (the `gaps` block); never multiply again."""
    v = _f(x, 6)
    return "n/a" if v is None else "%+.2f 个百分点" % v


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return p


def _sha16(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _now():
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _count(x):
    """A repo-engine field may be a count or the list of the things counted."""
    if x is None:
        return None
    if isinstance(x, (list, tuple, dict, set)):
        return len(x)
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def ann_vol(ser: pd.Series) -> float:
    step = ser.pct_change().dropna()
    if len(step) < 3:
        return float("nan")
    return float(step.std(ddof=1)) * math.sqrt(252.0)


def maxdd(ser: pd.Series) -> float:
    s = ser.dropna()
    if len(s) < 2:
        return float("nan")
    return float((s / s.cummax() - 1.0).min())


def cagr(ser: pd.Series) -> float:
    s = ser.dropna()
    if len(s) < 2:
        return float("nan")
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    if yrs <= 0:
        return float("nan")
    return float((s.iloc[-1] / s.iloc[0]) ** (1.0 / yrs) - 1.0)


def sharpe(ser: pd.Series) -> float:
    step = ser.pct_change().dropna()
    if len(step) < 3:
        return float("nan")
    sd = float(step.std(ddof=1))
    if sd <= 0.0:
        return float("nan")
    return float(step.mean()) / sd * math.sqrt(252.0)


def combo_w(ra: pd.Series, rb: pd.Series, rc: pd.Series, wb_t: pd.Series, wc_t: pd.Series,
            cost_bp: float = REBAL_COST_BP, period: str = PERIOD) -> tuple[pd.Series, dict]:
    """Three-leg wallet: ETF book / CB book / cash.

    Targets are taken at each reset (the first bar of the period) and drift inside it; the
    reset charges the parents' own `cost_bp` per side on the total turnover. With `wc_t=0`
    and `rc=0` this is byte-for-byte the parent's two-leg `_combo` (that is the reuse gate).
    """
    nav = 1.0
    wa = wb = wc = None
    cur = None
    out = []
    resets = 0
    cost_paid = 0.0
    for d, a, b, c in zip(ra.index, ra.values, rb.values, rc.values):
        mk = (d.year, d.month) if period == "M" else d
        t_wb = float(wb_t.get(d, WA_CB))
        t_wc = float(wc_t.get(d, 0.0))
        if cur is None:
            wa, wb, wc = WA_ETF, t_wb, t_wc
        elif mk != cur:
            turn = abs(WA_ETF - wa) + abs(t_wb - wb) + abs(t_wc - wc)
            cost = turn * cost_bp / 10000.0
            nav *= (1.0 - cost)
            cost_paid += cost
            resets += 1
            wa, wb, wc = WA_ETF, t_wb, t_wc
        cur = mk
        nav *= (1.0 + wa * a + wb * b + wc * c)
        wa *= (1.0 + a)
        wb *= (1.0 + b)
        wc *= (1.0 + c)
        tot = wa + wb + wc
        if tot > 0:
            wa, wb, wc = wa / tot, wb / tot, wc / tot
        out.append(nav)
    ser = pd.Series(out, index=ra.index, dtype=float)
    return ser, {"resets": resets, "rebalance_period": period,
                 "rebalance_cost_bp": cost_bp, "cost_paid_total": _f(cost_paid)}


def scale_to_target(ser: pd.Series, cash_step: pd.Series,
                    target: float = TARGET_VOL) -> tuple[pd.Series, float, float]:
    """Scale the book down to the vol target (never up); the freed weight earns cash."""
    vol = ann_vol(ser)
    if not math.isfinite(vol) or vol <= 0.0:
        return ser.copy(), 1.0, vol
    scale = min(1.0, target / vol)
    step = ser.pct_change().fillna(0.0)
    cs = cash_step.reindex(ser.index).fillna(0.0)
    scaled_step = scale * step + (1.0 - scale) * cs
    return (1.0 + scaled_step).cumprod(), scale, vol


def _arm(ser: pd.Series, cash_step: pd.Series, meta: dict, wb_t: pd.Series,
         wc_t: pd.Series) -> dict:
    s = ser.dropna()
    scaled, scale, vol = scale_to_target(s, cash_step)
    cut = (WA_CB - wb_t.reindex(s.index)).clip(lower=0.0)
    out = {
        "bars": int(len(s)),
        "start": s.index[0].strftime("%Y-%m-%d"),
        "end": s.index[-1].strftime("%Y-%m-%d"),
        "cagr": _f(cagr(s)),
        "vol": _f(vol),
        "sharpe": _f(sharpe(s)),
        "maxdd": _f(maxdd(s)),
        "scale_to_target": _f(scale),
        "scaled_cagr": _f(cagr(scaled)),
        "scaled_vol": _f(ann_vol(scaled)),
        "scaled_sharpe": _f(sharpe(scaled)),
        "scaled_maxdd": _f(maxdd(scaled)),
        "cb_weight_mean": _f(float(wb_t.reindex(s.index).mean())),
        "cash_weight_mean": _f(float(wc_t.reindex(s.index).mean())),
        "days_cut": int((cut > 0.0).sum()),
        "cut_pp_mean": _f(float(cut.mean())),
        "cut_pp_max": _f(float(cut.max())),
        "today_date": s.index[-1].strftime("%Y-%m-%d"),
        "today_cb_weight": _f(float(wb_t.reindex(s.index).iloc[-1])),
        "today_cash_weight": _f(float(wc_t.reindex(s.index).iloc[-1])),
    }
    out.update(meta)
    return out


def judge(o: dict) -> list[str]:
    """Every word is a function of numbers already on the face."""
    A = o["arms"]
    r0, r1, r2, r3 = (A[k] for k in RULE_NAMES)
    out = []

    vol0 = r0["vol"] or 0.0
    if vol0 > TARGET_VOL:
        out.append("THE_WALLET_IS_ABOVE_ITS_OWN_TARGET")
    else:
        out.append("THE_WALLET_IS_ALREADY_INSIDE_ITS_TARGET")

    d_corr = (r2["scaled_cagr"] or 0.0) - (r0["scaled_cagr"] or 0.0)
    if abs(d_corr) * 100.0 < SCALE_FLOOR_PP:
        out.append("THE_CORRECTION_IS_LABELLING_NOT_MONEY")
    elif d_corr > 0:
        out.append("THE_CORRECTION_PAYS_%.2f_PP" % (d_corr * 100.0))
    else:
        out.append("THE_CORRECTION_COSTS_%.2f_PP" % (-d_corr * 100.0))

    d_beta = (r2["scaled_cagr"] or 0.0) - (r1["scaled_cagr"] or 0.0)
    if abs(d_beta) * 100.0 < SCALE_FLOOR_PP:
        out.append("THE_BETA_PRECISION_IS_NOT_WORTH_A_TENTH_OF_A_POINT")
    elif d_beta > 0:
        out.append("THE_BETA_PRECISION_IS_WORTH_%.2f_PP" % (d_beta * 100.0))
    else:
        out.append("THE_BETA_PRECISION_COSTS_%.2f_PP" % (-d_beta * 100.0))

    d_roll = (r3["scaled_cagr"] or 0.0) - (r2["scaled_cagr"] or 0.0)
    if abs(d_roll) * 100.0 < SCALE_FLOOR_PP:
        out.append("THE_ROLLING_BETA_DOES_NOT_MOVE_THE_MONEY")
    elif d_roll > 0:
        out.append("THE_ROLLING_BETA_MOVES_THE_MONEY_BY_%.2f_PP" % (d_roll * 100.0))
    else:
        out.append("THE_ROLLING_BETA_COSTS_%.2f_PP" % (-d_roll * 100.0))
    return out


# ------------------------------------------------------------------ derive
def derive() -> dict:
    import two_book_joint_drawdown as P
    import two_book_exposure_overlap as O
    import two_book_cb_factor_overlap as F
    import etf_composite_pf as E
    import etf_equity_alpha as A
    import etf_book_cash_ladder as CL
    import etf_book_idle_cash as IC
    import cb_dual_low as CB

    with open(PARENT_OVERLAP, encoding="utf-8") as f:
        po = json.load(f)
    with open(PARENT_WALLET, encoding="utf-8") as f:
        pw = json.load(f)

    nav_etf, meta_etf = P.etf_book_nav()
    nav_cb, meta_cb = P.cb_book_nav()

    ra = nav_etf.pct_change().dropna()
    rb = nav_cb.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")
    days = ra.index

    # the convertible ETFs the ETF book holds, on the parent overlap face's own construction
    _nav2, recs, diag, cls, meta_h = O.etf_book_with_holdings()
    bars = pd.DatetimeIndex(sorted(set(nav_etf.index.normalize())
                                   & set(nav_cb.index.normalize())))
    W = F.holdings_by_bar(F.decision_holdings(recs, diag, cls), bars)
    w_cb_bars = W.sum(axis=1).reindex(bars).fillna(0.0) if len(W.columns) \
        else pd.Series(0.0, index=bars)
    w_cb = w_cb_bars.reindex(days).ffill().fillna(0.0)

    r_cb_bars = nav_cb.reindex(bars).pct_change(fill_method=None)
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    rets = close.pct_change(fill_method=None)
    basket, n_held, coverage = F.basket_returns(W, rets) if len(W.columns) \
        else (pd.Series(np.nan, index=bars), pd.Series(0, index=bars),
              pd.Series(np.nan, index=bars))
    beta_fit = F.regress(r_cb_bars, basket)
    beta = beta_fit.get("beta")

    roll = F.rolling_beta(r_cb_bars, basket)      # reading at bar t uses bars <= t
    roll_prev = roll.shift(1).reindex(days).ffill()   # so the wallet sees only bars <= t-1

    rates = CL.load_panel()
    cash_step, cash_info, _cash_raw, _repo_bars = IC.cash_step_returns(rates, days)

    cut1 = (WA_ETF * w_cb).clip(upper=WA_CB)
    cut2 = (WA_ETF * w_cb * (beta if beta else 1.0)).clip(upper=WA_CB)
    cut3 = (WA_ETF * w_cb * roll_prev.fillna(beta if beta else 1.0)).clip(upper=WA_CB)

    zeros = pd.Series(0.0, index=days)
    plan = {
        "R0_raw": (pd.Series(WA_CB, index=days), zeros),
        "R1_beta1": ((WA_CB - cut1).clip(lower=0.0), cut1),
        "R2_beta_hat": ((WA_CB - cut2).clip(lower=0.0), cut2),
        "R3_rolling": ((WA_CB - cut3).clip(lower=0.0), cut3),
    }
    flat_cash = pd.Series(0.0, index=days)
    arms = {}
    for name in RULE_NAMES:
        wb_t, wc_t = plan[name]
        ser, meta = combo_w(ra, rb, cash_step, wb_t, wc_t)
        arms[name] = _arm(ser, cash_step, meta, wb_t, wc_t)

    # reuse gate 1: R0 must land on the parent's published 70/30 wallet
    p70 = (pw.get("combo") or {}).get("70_30") or {}
    gate = {}
    for k in ("cagr", "vol", "sharpe", "maxdd"):
        mine, theirs = arms["R0_raw"].get(k), p70.get(k)
        gate["wallet_" + k] = None if (mine is None or theirs is None) else abs(mine - theirs)
    # reuse gate 2/3: the parent's own published beta and mean convertible weight
    par_beta = ((po.get("factor") or {}).get("beta"))
    par_wcb = ((po.get("cb_etfs") or {}).get("w_in_etf_book_mean"))
    w_cb_bars_mean = float(w_cb_bars.mean())
    gate["beta_gap"] = None if (beta is None or par_beta is None) else abs(beta - par_beta)
    gate["w_cb_gap"] = abs(w_cb_bars_mean - par_wcb) if par_wcb is not None else None

    today = days[-1]
    o = {
        "schema": "two-book-cb-correction-price/v1",
        "generated": _now(),
        "evidence_cutoff": today.strftime("%Y-%m-%d"),
        "window": {"start": days[0].strftime("%Y-%m-%d"),
                   "end": today.strftime("%Y-%m-%d"), "return_bars": int(len(days)),
                   "face_bars": int(len(bars))},
        "constants": {
            "wallet_w_etf": WA_ETF, "wallet_w_cb": WA_CB,
            "rebalance_cost_bp": REBAL_COST_BP, "rebalance_period": PERIOD,
            "target_vol": TARGET_VOL, "scale_floor_pp": SCALE_FLOOR_PP,
            "roll_window": ROLL_WINDOW, "min_roll_bars": MIN_ROLL_BARS,
            "beta": _f(beta), "cash_vehicle": "GC001 daily roll",
            "units": "pp = percentage points of the wallet (1pp = 1% of the wallet)",
        },
        "inputs": {
            "etf_book": meta_etf, "cb_book": meta_cb,
            "holdings_hook_match_rel": meta_h.get("hook_match_rel"),
            "cb_etf_codes": sorted(W.columns) if len(W.columns) else [],
            "w_cb_etf_mean": _f(w_cb_bars_mean),
            "w_cb_etf_mean_on_wallet_days": _f(float(w_cb.mean())),
            "w_cb_holding_days": int((w_cb_bars > 0).sum()),
            "basket_coverage_mean": _f(float(coverage.mean())) if coverage.notna().any()
            else None,
            "cash_ann_mean": _f(float(cash_step.mean()) * 252.0),
            "cash_repo_contracts": _count(cash_info.get("contracts")),
            "cash_repo_missing_quotes": _count(cash_info.get("missing")),
            "parent_overlap_sha": _sha16(PARENT_OVERLAP),
            "parent_wallet_sha": _sha16(PARENT_WALLET),
        },
        "gates": {k: _f(v, 9) for k, v in gate.items()},
        "arms": arms,
        "gaps": {
            "correction_scaled_pp": _f(((arms["R2_beta_hat"]["scaled_cagr"] or 0.0)
                                         - (arms["R0_raw"]["scaled_cagr"] or 0.0)) * 100.0),
            "beta_precision_scaled_pp": _f(((arms["R2_beta_hat"]["scaled_cagr"] or 0.0)
                                            - (arms["R1_beta1"]["scaled_cagr"] or 0.0)) * 100.0),
            "rolling_scaled_pp": _f(((arms["R3_rolling"]["scaled_cagr"] or 0.0)
                                     - (arms["R2_beta_hat"]["scaled_cagr"] or 0.0)) * 100.0),
            "correction_vol_pp": _f(((arms["R2_beta_hat"]["vol"] or 0.0)
                                     - (arms["R0_raw"]["vol"] or 0.0)) * 100.0),
            "correction_unscaled_cagr_pp": _f(((arms["R2_beta_hat"]["cagr"] or 0.0)
                                               - (arms["R0_raw"]["cagr"] or 0.0)) * 100.0),
            "cash_added_pp": _f((arms["R2_beta_hat"]["cash_weight_mean"] or 0.0) * 100.0),
            "beta1_over_cut_cash_pp": _f(((arms["R1_beta1"]["cash_weight_mean"] or 0.0)
                                          - (arms["R2_beta_hat"]["cash_weight_mean"] or 0.0))
                                         * 100.0),
        },
    }
    o["judge"] = judge(o)
    o["verdict"] = o["judge"][0]
    o["money_verdict"] = o["judge"][1]
    o["beta_verdict"] = o["judge"][2]
    o["rolling_verdict"] = o["judge"][3]
    o["inputs"]["parent_overlap_sha_at_write"] = o["inputs"]["parent_overlap_sha"]
    o["inputs"]["parent_wallet_sha_at_write"] = o["inputs"]["parent_wallet_sha"]
    return o


# ------------------------------------------------------------------ page
def render_md(o: dict) -> str:
    A = o["arms"]
    G = o["gaps"]
    C = o["constants"]
    W = o["window"]
    I = o["inputs"]
    r0, r1, r2, r3 = (A[k] for k in RULE_NAMES)
    names = {
        "R0_raw": "R0 不修正（30% 照旧）",
        "R1_beta1": "R1 按 β=1 砍",
        "R2_beta_hat": "R2 按 β=%.3f 砍" % (C["beta"] or 1.0),
        "R3_rolling": "R3 按滚动 60 日 β 砍",
    }
    L = []
    L.append("# 转债额度修正值多少钱：一条规则的四本账")
    L.append("")
    L.append("> 父面：`research/TWO-BOOK-CB-FACTOR-OVERLAP.md`（r2268，β=0.517 的额度规则）、"
             "`TWO-BOOK-CB-BETA-STABILITY.md`（r2269，常数测得准、逐日拿不到）、"
             "`TWO-BOOK-CB-BETA-WINDOW.md`（r2271，换窗口换不来逐日精度）。")
    L.append("> 三张面都用「额度百分点」计价。本面把这条规则折成钱，比较口径＝"
             "**同一条 8%% 风险线上的年化**（各臂按 `scale = min(1, 8%%/σ)` 缩放，"
             "砍下来/缩下来的钱按 GC001 日滚拿利息，约 %.2f%%/年）。"
             % (100.0 * (I.get("cash_ann_mean") or 0.0)))
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("**判词 `%s`**。" % o["verdict"])
    L.append("")
    L.append("钱包（%.0f%% ETF 无债书 + %.0f%% 转债书）实测年化波动 **%s**，"
             "高于它自己的 8%% 线，所以每臂都缩到同一条风险线再比钱。"
             % (100 * C["wallet_w_etf"], 100 * C["wallet_w_cb"], _p2(r0["vol"])))
    L.append("在这条风险线上：修正（R2 对 R0）**%s**；β 用 1 还是 %.3f（R2 对 R1）**%s**；"
             "常数 β 还是滚动 β（R3 对 R2）**%s**。"
             % (_ppp(G["correction_scaled_pp"]), C["beta"] or 1.0,
                _ppp(G["beta_precision_scaled_pp"]), _ppp(G["rolling_scaled_pp"])))
    L.append("")
    vpp = None
    if G.get("cash_added_pp") and G.get("correction_vol_pp") is not None:
        vpp = G["correction_vol_pp"] / G["cash_added_pp"]
    L.append("换句话说：r2268→r2271 三轮把 β 从 1 修到 %.3f、再试到滚动，"
             "换来的钱是 %s与%s——这不是收益，是把账写对。"
             % (C["beta"] or 1.0, _ppp(G["beta_precision_scaled_pp"]),
                _ppp(G["rolling_scaled_pp"])))
    if vpp is not None:
        L.append("而每 **1 个百分点的重复敞口**只对应 **%.3f 个百分点的钱包波动**——"
                 "重复的是账，不是风险：转债书每 1 个百分点权重只带约 2.1 个百分点的钱包波动，"
                 "被重复的那 %.2f 个百分点自然也就只带约 0.1 个。"
                 % (-vpp, G["cash_added_pp"] or 0.0))
    L.append("")
    L.append("## 四本账（窗 %s → %s，%d 个收益日）"
             % (W["start"], W["end"], W["return_bars"]))
    L.append("")
    L.append("| 臂 | 裸年化 | 裸波动 | 夏普 | 最大回撤 | 缩放 | 缩放后年化 | 缩放后波动 | "
             "转债权重均值 | 现金权重均值 | 砍的日子 |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for k in RULE_NAMES:
        a = A[k]
        L.append("| %s | %s | %s | %.2f | %s | %.3f | %s | %s | %.2f%% | %.2f%% | %d |"
                 % (names[k], _p2(a["cagr"]), _p2(a["vol"]), a["sharpe"] or 0.0,
                    _p2(a["maxdd"]), a["scale_to_target"] or 1.0, _p2(a["scaled_cagr"]),
                    _p2(a["scaled_vol"]), 100 * (a["cb_weight_mean"] or 0.0),
                    100 * (a["cash_weight_mean"] or 0.0), a["days_cut"]))
    L.append("")
    L.append("## 修正买到了什么、卖掉了什么")
    L.append("")
    L.append("- **风险真的降了**：裸波动从 %s 降到 %s（%s）；砍下来的钱平均 **%.2f 个百分点的钱包**"
             "去拿 GC001 的 %.2f%%/年。"
             % (_p2(r0["vol"]), _p2(r2["vol"]), _ppp(G["correction_vol_pp"]),
                G["cash_added_pp"] or 0.0, 100.0 * (I.get("cash_ann_mean") or 0.0)))
    L.append("- **裸年化的代价**：%s（%s → %s）。这一段是「少赌了」本身，不是规则的成本。"
             % (_ppp(G["correction_unscaled_cagr_pp"]), _p2(r0["cagr"]), _p2(r2["cagr"])))
    L.append("- **缩放后**：%s（%s → %s，夏普 %.3f → %.3f）。"
             % (_ppp(G["correction_scaled_pp"]), _p2(r0["scaled_cagr"]), _p2(r2["scaled_cagr"]),
                r0["scaled_sharpe"] or 0.0, r2["scaled_sharpe"] or 0.0))
    L.append("- **β=1 版多砍了多少**：现金权重上 **%.2f 个百分点**（R1 %.2f%% 对 R2 %.2f%%），"
             "折成缩放后年化 %s。"
             % (G["beta1_over_cut_cash_pp"] or 0.0,
                100 * (r1["cash_weight_mean"] or 0.0), 100 * (r2["cash_weight_mean"] or 0.0),
                _ppp(G["beta_precision_scaled_pp"])))
    L.append("")
    L.append("## 读数与它们的前提（如实）")
    L.append("")
    L.append("- 转债 ETF 只在 %d 个日子里被 ETF 书持有（均值 %.2f%%），"
             "所以修正**只在那 %d 天出现**；其余日子四臂是同一条曲线。"
             % (I["w_cb_holding_days"], 100 * (I.get("w_cb_etf_mean") or 0.0),
                I["w_cb_holding_days"]))
    L.append("- 砍下来的钱按 **GC001 日滚**计息（%.2f%%/年，%d 张合约、%d 个缺失报价），"
             "没有假设更高的现金收益。"
             % (100.0 * (I.get("cash_ann_mean") or 0.0),
                _count(I.get("cash_repo_contracts")) or 0,
                _count(I.get("cash_repo_missing_quotes")) or 0))
    L.append("- 缩放到 8% 只降不升（`scale ≤ 1`）：这不是加杠杆，是把超线的书按比例撤回现金。")
    L.append("- 两条书的曲线都是父面原样（ETF 书 8% 目标、entry_lag=1；转债书 20 只/20 日/"
             "10bp）；钱包月重置、单边 10bp，全部照父面口径。")
    L.append("- 滚动 β 臂在读数不足 %d 根 bar 时用常数 β 顶上，并在此披露。"
             % C["min_roll_bars"])
    L.append("")
    L.append("## 复用门（这张面不是把父面重算一遍）")
    L.append("")
    Gt = o["gates"]
    L.append("| 门 | 实测差 | 容差 |")
    L.append("|---|---:|---:|")
    L.append("| R0 对父面 70/30 钱包年化 | %.2e | %.0e |"
             % (Gt.get("wallet_cagr") or 0.0, 5e-6))
    L.append("| R0 对父面 70/30 钱包波动 | %.2e | %.0e |"
             % (Gt.get("wallet_vol") or 0.0, 5e-6))
    L.append("| R0 对父面 70/30 钱包夏普 | %.2e | %.0e |"
             % (Gt.get("wallet_sharpe") or 0.0, 5e-6))
    L.append("| R0 对父面 70/30 钱包回撤 | %.2e | %.0e |"
             % (Gt.get("wallet_maxdd") or 0.0, 5e-6))
    L.append("| 重算 β 对父面发布 β | %.2e | %.0e |"
             % (Gt.get("beta_gap") or 0.0, 2e-6))
    L.append("| 重算转债权重均值对父面 | %.2e | %.0e |"
             % (Gt.get("w_cb_gap") or 0.0, 2e-6))
    L.append("")
    L.append("## 今天")
    L.append("")
    L.append("%s：转债书目标权重 R0 %.2f%% / R2 %.2f%%，现金 %.2f%%。"
             % (r2["today_date"], 100 * (r0["today_cb_weight"] or 0.0),
                100 * (r2["today_cb_weight"] or 0.0), 100 * (r2["today_cash_weight"] or 0.0)))
    if abs((r2["today_cash_weight"] or 0.0)) < 1e-9:
        L.append("今天 ETF 书不持转债 ETF，四条规则给出同一本书——"
                 "修正今天不需要动任何仓位。")
    L.append("")
    return "\n".join(L) + "\n"


def write_faces(o: dict) -> int:
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("wrote %s" % _rel(OUT_JSON))
    print("wrote %s" % _rel(OUT_MD))
    return 0


# ------------------------------------------------------------------ check
def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("CHECK FAILED: face missing -- run the derive first (STALE face missing)")
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)
    errs = []

    def bad(msg):
        errs.append(msg)

    # parents must still be the ones this face was priced against
    for key, path in (("parent_overlap_sha", PARENT_OVERLAP),
                      ("parent_wallet_sha", PARENT_WALLET)):
        if not os.path.exists(path):
            print("CHECK FAILED: STALE parent missing %s" % _rel(path))
            return 3
        now = _sha16(path)
        was = (o.get("inputs") or {}).get(key)
        if now != was:
            print("CHECK FAILED: STALE parent changed since this face was written "
                  "(%s %s -> %s) -- re-derive" % (_rel(path), was, now))
            return 3

    G = o.get("gates") or {}
    if G.get("wallet_cagr") is None or G.get("beta_gap") is None \
            or G.get("w_cb_gap") is None:
        bad("gate rows missing (wallet_cagr/beta_gap/w_cb_gap)")
    else:
        if G["wallet_cagr"] > WALLET_GATE_TOL:
            bad("R0 wallet CAGR no longer lands on the parent 70/30 (%s)" % G["wallet_cagr"])
        if G.get("wallet_vol") is not None and G["wallet_vol"] > WALLET_GATE_TOL:
            bad("R0 wallet vol no longer lands on the parent 70/30 (%s)" % G["wallet_vol"])
        if G["beta_gap"] > BETA_GATE_TOL:
            bad("published beta is not this face's recomputation (%s)" % G["beta_gap"])
        if G["w_cb_gap"] > WCB_GATE_TOL:
            bad("published mean convertible weight is not this face's recomputation (%s)"
                % G["w_cb_gap"])

    A = o.get("arms") or {}
    for k in RULE_NAMES:
        a = A.get(k)
        if not a:
            bad("arm missing: %s" % k)
            continue
        # the scale is a function of the arm's own vol, and it never levers up
        expect = 1.0 if (a["vol"] or 0.0) <= TARGET_VOL else TARGET_VOL / a["vol"]
        if a["scale_to_target"] is None \
                or abs(a["scale_to_target"] - expect) > SCALE_ID_TOL:
            bad("%s: scale_to_target is not min(1, target/vol)" % k)
        # the cut comes out of the convertible weight and lands in cash: they must add up
        tot = (a["cb_weight_mean"] or 0.0) + (a["cash_weight_mean"] or 0.0)
        if abs(tot - WA_CB) > 1e-6:
            bad("%s: convertible + cash weight != %.2f (%s)" % (k, WA_CB, tot))
        if a["scaled_cagr"] is None or a["scaled_vol"] is None:
            bad("%s: scaled readings missing" % k)

    # the judges are a function of the published gaps, never typed
    j = judge(o)
    if o.get("judge") != j:
        bad("judge does not follow from the published numbers")

    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        bad("page is not the re-render of the JSON")

    if errs:
        for e in errs:
            print("CHECK FAILED: %s" % e)
        return 4
    print("CHECK OK: parents unchanged, gates hold, %d arms, page == re-render"
          % len(RULE_NAMES))
    return 0


# ------------------------------------------------------------------ selftest
def _synth(seed=0, n=800, beta=0.5, vol_a=0.010, vol_e=0.004):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2021-01-04", periods=n)
    a = pd.Series(rng.normal(0.0004, vol_a, n), index=idx)
    e = pd.Series(rng.normal(0.0, vol_e, n), index=idx)
    b = beta * a + e
    return a, b, idx


def selftest() -> int:
    import two_book_joint_drawdown as P

    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, ""))
        except AssertionError as ex:
            legs.append((name, False, str(ex)))

    a, b, idx = _synth()
    zeros = pd.Series(0.0, index=idx)
    const = pd.Series(WA_CB, index=idx)

    def l1():
        mine, _m = combo_w(a, b, zeros, const, zeros)
        theirs, _mt = P._combo(a, b, WA_ETF, REBAL_COST_BP)
        rel = float(np.max(np.abs(mine.to_numpy() / theirs.to_numpy() - 1.0)))
        assert rel < 1e-12, "three-leg engine does not reproduce the parent's two-leg (rel=%g)" % rel

    def l2():
        cash = pd.Series(0.0002, index=idx)
        wc = pd.Series(0.10, index=idx)
        wb = pd.Series(WA_CB - 0.10, index=idx)
        with_cash, _1 = combo_w(a, b, cash, wb, wc)
        no_cash, _2 = combo_w(a, b, cash, const, zeros)
        assert with_cash.iloc[-1] > no_cash.iloc[-1] * 0.5, "cash leg produced nonsense"

    def l3():
        # the CB book is the same bet at 0.5 size: cutting it must lower the wallet's vol
        cash = zeros
        cut = (WA_ETF * const * 0.5).clip(upper=WA_CB)
        raw, _ = combo_w(a, b, cash, const, zeros)
        cutv, _ = combo_w(a, b, cash, (WA_CB - cut), cut)
        assert ann_vol(cutv) < ann_vol(raw), "a cut did not lower vol"

    def l4():
        # vol above the target: scaled vol must land on the target
        rng = np.random.default_rng(3)
        hot = pd.Series(rng.normal(0.0008, 0.02, 600), index=idx[:600])
        nav = (1.0 + hot).cumprod()
        scaled, scale, vol = scale_to_target(nav, pd.Series(0.00005, index=nav.index))
        assert vol > TARGET_VOL and abs(scale - TARGET_VOL / vol) < 1e-12
        assert abs(ann_vol(scaled) - TARGET_VOL) < 0.01, "scaled vol %g" % ann_vol(scaled)

    def l5():
        calm = (1.0 + pd.Series(np.random.default_rng(4).normal(0.0002, 0.002, 600),
                                index=idx[:600])).cumprod()
        _s, scale, vol = scale_to_target(calm, pd.Series(0.0, index=calm.index))
        assert vol <= TARGET_VOL and scale == 1.0, "scale levers up a calm book"

    def l6():
        import two_book_cb_factor_overlap as F
        ra = a
        rb2 = b.copy()
        basket = (0.5 * a + 0.5 * b).rename("basket")
        before = F.rolling_beta(ra, basket)
        rb2.iloc[-5:] = 5.0
        basket2 = (0.5 * a + 0.5 * rb2).rename("basket")
        after = F.rolling_beta(ra, basket2)
        # a reading taken before the perturbation must not move
        head = [i for i in before.index if i <= idx[-6]]
        dev = float((before.reindex(head) - after.reindex(head)).abs().max())
        assert dev < 1e-15, "a rolling reading saw the future (dev=%g)" % dev

    def l7():
        s = pd.Series([1.0, 1.1], index=[pd.Timestamp("2020-01-01"),
                                         pd.Timestamp("2021-01-01")])
        assert abs(cagr(s) - 0.10) < 0.005, "cagr off: %g" % cagr(s)

    def l8():
        s = pd.Series([1.0, 1.2, 0.96], index=pd.bdate_range("2021-01-04", periods=3))
        assert abs(maxdd(s) + 0.20) < 1e-12, "maxdd off: %g" % maxdd(s)

    def l9():
        base = {"arms": {k: {"scaled_cagr": 0.10, "vol": 0.09} for k in RULE_NAMES}}
        assert judge(base)[1] == "THE_CORRECTION_IS_LABELLING_NOT_MONEY"
        up = json.loads(json.dumps(base))
        up["arms"]["R2_beta_hat"]["scaled_cagr"] = 0.105
        assert judge(up)[1] == "THE_CORRECTION_PAYS_0.50_PP", judge(up)[1]
        dn = json.loads(json.dumps(base))
        dn["arms"]["R2_beta_hat"]["scaled_cagr"] = 0.095
        assert judge(dn)[1] == "THE_CORRECTION_COSTS_0.50_PP", judge(dn)[1]

    def l10():
        cash = zeros
        navs = []
        for wb_t, wc_t in ((const, zeros), (const, zeros), (const, zeros), (const, zeros)):
            navs.append(combo_w(a, b, cash, wb_t, wc_t)[0])
        for n in navs[1:]:
            assert float((navs[0] - n).abs().max()) == 0.0, "zero cut moved the book"

    def l11():
        for cut in (pd.Series(0.0, index=idx), pd.Series(0.05, index=idx),
                    pd.Series(WA_CB, index=idx)):
            wb = (WA_CB - cut).clip(lower=0.0)
            assert float((wb + cut - WA_CB).abs().max()) < 1e-12, "weights do not add up"

    for name, fn in (("three-leg engine reproduces the parent two-leg", l1),
                     ("cash weight earns the cash step", l2),
                     ("a cut lowers the wallet vol", l3),
                     ("scale lands vol on the target when above it", l4),
                     ("scale never levers up a calm book", l5),
                     ("rolling beta has no lookahead", l6),
                     ("cagr on an analytic series", l7),
                     ("maxdd on an analytic path", l8),
                     ("judge three states are reachable", l9),
                     ("zero cut is byte-identical", l10),
                     ("convertible + cash weights add up", l11)):
        leg(name, fn)

    ok = sum(1 for _n, p, _m in legs if p)
    for name, p, msg in legs:
        print("%s %s%s" % ("PASS" if p else "FAIL", name, ("  <- " + msg) if msg else ""))
    print("%d/%d PASS" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


# ------------------------------------------------------------------ main
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    o = derive()
    rc = write_faces(o)
    print("verdict: %s" % o["verdict"])
    print("money:   %s" % o["money_verdict"])
    print("beta:    %s" % o["beta_verdict"])
    print("rolling: %s" % o["rolling_verdict"])
    return rc


if __name__ == "__main__":
    sys.exit(main())
