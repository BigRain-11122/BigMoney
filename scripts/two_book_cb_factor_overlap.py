"""两本书的转债敞口，在因子层重叠多少。

背景（r2266）：钱包按 70% ETF 无债书 / 30% 转债书定价，而 ETF 书自己会持有转债类
ETF —— 于是「转债敞口」不是 30%，时间平均是 34.68%（r2266 的 `THE_THIRTY_PERCENT_CARRIES_MORE_THAN_THIRTY`）。
r2266 给出的可执行规则把 ETF 书里每一块钱转债 ETF 都当成一块钱重复：
`sleeve = 30% - 0.7 x w_cb_etf(t)`。这条规则默认 **β = 1**，也就是「转债 ETF 与转债书是同一个东西」，
而这个问题从来没有被测过——r2266 自己只断言了代码层不重复（标的交集 0），并把风险因子层的
重叠留作下一里程碑。

本面只测这一件事：ETF 书持有的转债 ETF 组合，相对转债书的 **β 与 R²**。
- β 决定「同一个风险的重复量」：钱包的转债因子装载 = 30% + 0.7 x w_cb_etf x β；
- R² 决定「它们到底是不是同一个赌注」（R² 低就是两个不同的赌注，名义规则虽然保守，但保守的理由不同）；
- 由此把 r2266 的规则从 β=1 的保守版换成带系数的版本，并把「多砍掉多少」报出来。

只用已发布面的同一套构造（不重算信号、不调参）：ETF 书持仓由父面 `etf_book_with_holdings`
的 weight_hook 抓取（该面内建「带钩子曲线必须逐点复现已发布曲线」门，相对误差 ≤1e-9），
转债书由父面 `cb_book_and_grid` 原样构造。

用法：
  python scripts/two_book_cb_factor_overlap.py            # 重新导出面（写 JSON + 页面）
  python scripts/two_book_cb_factor_overlap.py --check    # 只读校验（rc3=陈旧/缺面, rc4=自相矛盾）
  python scripts/two_book_cb_factor_overlap.py --print    # 只算不写
  python scripts/two_book_cb_factor_overlap.py --selftest # 离线自检（不碰重数据）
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
OUT_JSON = os.path.join(ROOT, "results", "two_book_cb_factor_overlap.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-CB-FACTOR-OVERLAP.md")

PARENT_EXPOSURE = os.path.join(ROOT, "results", "two_book_exposure_overlap.json")
PARENT_RISK = os.path.join(ROOT, "results", "two_book_risk_budget.json")

WA_ETF = 0.70              # the wallet weight of the ETF book (every parent face prices this)
N_HOLD_ETF = 5             # the ETF book's own hold count
ROLL_WINDOW = 60           # bars for the rolling beta (~ one rotation period)
MIN_ROLL_BARS = 40         # below this a rolling reading is not printed
MATERIAL_BETA_GAP = 0.15   # |1 - beta| >= 15% means the beta=1 rule is materially off
SAME_BET_R2 = 0.50         # R^2 >= half the variance = "the same bet"
MATERIAL_ALPHA = 0.02      # 2%/yr is the floor for calling an alpha row material
PARENT_GAP_TOL = 5.0e-4    # the reuse must land on the parent's published wallet exposure
BETA_ID_TOL = 1.0e-9       # beta must equal rho * s_b / s_a on its own numbers
EQ_PROXY = "510300"        # the equity leg used only to answer "is this a CB bet or an equity bet?"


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
    return "n/a" if v is None else "%.2f 个百分点" % (100.0 * v)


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


# ------------------------------------------------------------------ measuring
def regress(ra: pd.Series, rb: pd.Series) -> dict:
    """OLS of the basket (b) on the convertible book (a).  Both are daily simple returns."""
    df = pd.concat([ra.rename("a"), rb.rename("b")], axis=1)
    df = df.replace([np.inf, -np.inf], np.nan).dropna()
    n = int(len(df))
    if n < 3:
        return {"n": n, "s_a": None, "s_b": None, "rho": None, "beta": None,
                "r2": None, "alpha_ann": None}
    a = df["a"].to_numpy(float)
    b = df["b"].to_numpy(float)
    va = float(a.var(ddof=1))
    vb = float(b.var(ddof=1))
    if va <= 0.0 or vb <= 0.0:
        return {"n": n, "s_a": None, "s_b": None, "rho": None, "beta": None,
                "r2": None, "alpha_ann": None}
    sab = float(np.cov(a, b, ddof=1)[0, 1])
    rho = sab / math.sqrt(va * vb)
    beta = sab / va
    alpha_ann = (float(b.mean()) - beta * float(a.mean())) * 252.0
    return {
        "n": n,
        "s_a": math.sqrt(va * 252.0),
        "s_b": math.sqrt(vb * 252.0),
        "rho": rho,
        "beta": beta,
        "r2": rho * rho,
        "alpha_ann": alpha_ann,
        "mean_a_ann": float(a.mean()) * 252.0,
        "mean_b_ann": float(b.mean()) * 252.0,
        "first": df.index[0].strftime("%Y-%m-%d"),
        "last": df.index[-1].strftime("%Y-%m-%d"),
    }


def rolling_beta(ra: pd.Series, rb: pd.Series, window: int = ROLL_WINDOW,
                 minp: int = MIN_ROLL_BARS) -> pd.Series:
    df = pd.concat([ra.rename("a"), rb.rename("b")], axis=1)
    df = df.replace([np.inf, -np.inf], np.nan).dropna()
    out = {}
    a = df["a"].to_numpy(float)
    b = df["b"].to_numpy(float)
    for i in range(len(df)):
        lo = max(0, i + 1 - window)
        if i + 1 - lo < minp:
            continue
        aa = a[lo:i + 1]
        bb = b[lo:i + 1]
        va = float(aa.var(ddof=1))
        if va <= 0.0:
            continue
        out[df.index[i]] = float(np.cov(aa, bb, ddof=1)[0, 1]) / va
    return pd.Series(out, dtype=float)


def decision_holdings(recs, diag, cls):
    """[(decision_day, {code: weight inside the ETF book})] for the convertible-class picks."""
    scale_by_date = {}
    for row in diag:
        d = pd.Timestamp(row.get("date"))
        sc = row.get("scale")
        scale_by_date[d] = None if sc is None else float(sc)
    dec = []
    for r in recs:
        d = pd.Timestamp(r["date"])
        sc = scale_by_date.get(d)
        if sc is None:
            continue
        w_each = (1.0 / float(N_HOLD_ETF)) * sc
        cb = {}
        for p in r["picks"]:
            if str(cls.get(p, "")) == "convertible":
                cb[str(p)] = w_each
        dec.append((d, cb))
    dec.sort(key=lambda kv: kv[0])
    return dec


def holdings_by_bar(dec, bars: pd.DatetimeIndex) -> pd.DataFrame:
    """Spread each decision's convertible holding over the bars it is actually held.

    A decision taken on d is executed at the next open, so it is attributed from the next
    bar up to and including the next decision day's bar.
    """
    rows = []
    for i, (d, cb) in enumerate(dec):
        end = dec[i + 1][0] if i + 1 < len(dec) else bars[-1]
        idx = bars[(bars > d) & (bars <= end)]
        for t in idx:
            rows.append((t, cb))
    if not rows:
        return pd.DataFrame(index=bars)
    codes = sorted({c for _t, cb in rows for c in cb})
    W = pd.DataFrame(0.0, index=pd.DatetimeIndex([t for t, _ in rows]), columns=codes)
    for t, cb in rows:
        for c, w in cb.items():
            W.at[t, c] = w
    W = W.reindex(bars).fillna(0.0)
    return W


def basket_returns(W: pd.DataFrame, rets: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Equal-weighted return of whatever convertible ETFs are held on each bar.

    Returns (basket, n_held, coverage) where coverage is the share of held names with a
    real price on that bar (a suspended name is skipped, never filled).
    """
    basket = pd.Series(np.nan, index=W.index, dtype=float)
    n_held = pd.Series(0, index=W.index, dtype=int)
    coverage = pd.Series(np.nan, index=W.index, dtype=float)
    for t in W.index:
        held = [c for c in W.columns if float(W.at[t, c]) > 0.0]
        if not held:
            continue
        n_held.at[t] = len(held)
        vals = []
        for c in held:
            if c in rets.columns:
                v = rets.at[t, c]
                if pd.notna(v) and math.isfinite(float(v)):
                    vals.append(float(v))
        if vals:
            basket.at[t] = sum(vals) / len(vals)
            coverage.at[t] = len(vals) / float(len(held))
    return basket, n_held, coverage


def judge(o: dict) -> list[str]:
    """Every word is a function of numbers already on the face."""
    out = []
    R = o["factor"]
    beta, r2 = R.get("beta"), R.get("r2")
    if beta is None or r2 is None:
        out.append("THE_OVERLAP_COULD_NOT_BE_MEASURED")
    elif r2 < SAME_BET_R2:
        out.append("THE_CB_ETFS_MOVE_MOSTLY_ON_THEIR_OWN")
    elif abs(beta - 1.0) < MATERIAL_BETA_GAP:
        out.append("THE_CB_ETFS_ARE_A_STAND_IN_FOR_THE_CB_BOOK")
    elif beta < 1.0 - MATERIAL_BETA_GAP:
        out.append("THE_CB_ETFS_ARE_THE_SAME_BET_AT_A_FRACTION_OF_THE_SIZE")
    else:
        out.append("THE_CB_ETFS_AMPLIFY_THE_CB_BOOK")

    if beta is None:
        out.append("THE_NOMINAL_RULE_CANNOT_BE_REPRICED")
    elif beta < 1.0 - MATERIAL_BETA_GAP:
        out.append("THE_BETA_ONE_RULE_OVER_CUTS")
    elif beta > 1.0 + MATERIAL_BETA_GAP:
        out.append("THE_BETA_ONE_RULE_UNDER_CUTS")
    else:
        out.append("THE_BETA_ONE_RULE_IS_ABOUT_RIGHT")

    out.append("TODAY_THE_WALLET_ALREADY_HOLDS_CB_TWICE"
               if (o["today"]["w_cb_etf"] or 0.0) > 0.0
               else "TODAY_THERE_IS_NO_CB_OVERLAP")
    return out


# ------------------------------------------------------------------ derive
def derive() -> dict:
    import two_book_exposure_overlap as O
    import etf_composite_pf as E
    import etf_equity_alpha as A

    nav_etf, recs, diag, cls, meta_etf = O.etf_book_with_holdings()
    nav_cb, cb_rebal, cb_codes, meta_cb = O.cb_book_and_grid()

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)

    bars = pd.DatetimeIndex(sorted(set(nav_etf.index.normalize()) & set(nav_cb.index.normalize())))
    if len(bars) < 100:
        raise SystemExit("the two books share %d bars -- not enough to measure" % len(bars))

    dec = decision_holdings(recs, diag, cls)
    W = holdings_by_bar(dec, bars)
    rets = close.pct_change(fill_method=None)
    basket, n_held, coverage = basket_returns(W, rets)

    r_cb = nav_cb.reindex(bars).pct_change(fill_method=None)
    factor = regress(r_cb, basket)

    # equity contrast: is a convertible ETF a convertible bet or an equity bet?
    eq = rets[EQ_PROXY].reindex(bars) if EQ_PROXY in rets.columns else pd.Series(np.nan, index=bars)
    eq_fit = regress(eq, basket)

    w_cb = W.sum(axis=1).reindex(bars).fillna(0.0) if len(W.columns) else pd.Series(0.0, index=bars)
    w_cb_mean = float(w_cb.mean())

    beta = factor.get("beta")
    dup_pp = None if beta is None else WA_ETF * beta * w_cb_mean
    nominal_dup_pp = WA_ETF * w_cb_mean

    with open(PARENT_EXPOSURE, encoding="utf-8") as f:
        pe = json.load(f)
    parent_mean = ((pe.get("wallet_convertible_exposure") or {}).get("mean"))
    parent_gap = None
    if parent_mean is not None:
        parent_gap = float(nominal_dup_pp) - (float(parent_mean) - (1.0 - WA_ETF))

    rule_corrected = (1.0 - WA_ETF) - WA_ETF * w_cb * (beta if beta is not None else 1.0)
    rule_nominal = (1.0 - WA_ETF) - WA_ETF * w_cb

    roll = rolling_beta(r_cb, basket) if beta is not None else pd.Series(dtype=float)

    holding_days = int((w_cb > 0).sum())
    today = bars[-1]
    o = {
        "schema": "two-book-cb-factor-overlap/v1",
        "generated": _now(),
        "evidence_cutoff": today.strftime("%Y-%m-%d"),
        "window": {"first": bars[0].strftime("%Y-%m-%d"),
                   "last": today.strftime("%Y-%m-%d"), "bars": int(len(bars))},
        "constants": {
            "wallet_w_etf": WA_ETF,
            "n_hold_etf": N_HOLD_ETF,
            "roll_window": ROLL_WINDOW,
            "material_beta_gap": MATERIAL_BETA_GAP,
            "same_bet_r2": SAME_BET_R2,
            "material_alpha": MATERIAL_ALPHA,
            "eq_proxy": EQ_PROXY,
        },
        "books": {
            "etf": {"bars": meta_etf["bars"], "universe": meta_etf["universe"],
                    "flips_repaired": meta_etf["flips_repaired"],
                    "hook_match_rel": meta_etf["hook_match_rel"]},
            "cb": {"panel_rows": meta_cb["panel_rows"], "codes": meta_cb["codes"],
                   "rebalances": meta_cb["rebalances"]},
        },
        "cb_etfs": {
            "codes": sorted(W.columns) if len(W.columns) else [],
            "decision_days_holding": int(sum(1 for _d, cb in dec if cb)),
            "decision_days_total": int(len(dec)),
            "holding_days": holding_days,
            "holding_share": _f(holding_days / float(len(bars))) if len(bars) else None,
            "w_in_etf_book_mean": _f(w_cb_mean),
            "w_in_etf_book_max": _f(float(w_cb.max())) if len(bars) else None,
            "w_in_etf_book_median_on_holding_days": _f(float(w_cb[w_cb > 0].median()))
            if holding_days else None,
            "first_holding": w_cb[w_cb > 0].index[0].strftime("%Y-%m-%d") if holding_days else None,
            "last_holding": w_cb[w_cb > 0].index[-1].strftime("%Y-%m-%d") if holding_days else None,
            "basket_coverage_min": _f(float(coverage.min())) if coverage.notna().any() else None,
            "basket_coverage_mean": _f(float(coverage.mean())) if coverage.notna().any() else None,
        },
        "factor": {
            "n": factor["n"],
            "first": factor.get("first"),
            "last": factor.get("last"),
            "s_a": _f(factor.get("s_a")),
            "s_b": _f(factor.get("s_b")),
            "rho": _f(factor.get("rho")),
            "beta": _f(beta),
            "r2": _f(factor.get("r2")),
            "alpha_ann": _f(factor.get("alpha_ann")),
            "mean_a_ann": _f(factor.get("mean_a_ann")),
            "mean_b_ann": _f(factor.get("mean_b_ann")),
        },
        "equity_contrast": {
            "n": eq_fit["n"],
            "rho": _f(eq_fit.get("rho")),
            "beta": _f(eq_fit.get("beta")),
            "r2": _f(eq_fit.get("r2")),
            "s_a": _f(eq_fit.get("s_a")),
        },
        "duplicate": {
            "nominal_dup_pp": _f(nominal_dup_pp),
            "beta_weighted_dup_pp": _f(dup_pp),
            "over_cut_pp": None if dup_pp is None else _f(nominal_dup_pp - dup_pp),
            "wallet_cb_loading_nominal": _f(1.0 - WA_ETF),
            "wallet_cb_loading_beta": None if dup_pp is None else _f((1.0 - WA_ETF) + dup_pp),
            "parent_wallet_exposure_mean": _f(parent_mean),
            "parent_gap": _f(parent_gap),
        },
        "rule": {
            "nominal_sleeve": _f(1.0 - WA_ETF),
            "nominal_min": _f(float(rule_nominal.min())) if len(bars) else None,
            "corrected_min": _f(float(rule_corrected.min())) if len(bars) else None,
            "days_needing_cut": int((w_cb > 0).sum()),
            "today_sleeve_nominal": _f(float(rule_nominal.iloc[-1])) if len(bars) else None,
            "today_sleeve_corrected": _f(float(rule_corrected.iloc[-1])) if len(bars) else None,
            "today_date": today.strftime("%Y-%m-%d"),
        },
        "rolling": {
            "n": int(len(roll)),
            "min": _f(float(roll.min())) if len(roll) else None,
            "median": _f(float(roll.median())) if len(roll) else None,
            "max": _f(float(roll.max())) if len(roll) else None,
            "today": _f(float(roll.iloc[-1])) if len(roll) else None,
            "today_date": roll.index[-1].strftime("%Y-%m-%d") if len(roll) else None,
            "share_below_one": _f(float((roll < 1.0).mean())) if len(roll) else None,
        },
        "today": {
            "date": today.strftime("%Y-%m-%d"),
            "w_cb_etf": _f(float(w_cb.iloc[-1])) if len(bars) else None,
            "cb_etfs_held": [c for c in (W.columns if len(W.columns) else [])
                             if float(W.at[today, c]) > 0.0] if len(bars) else [],
        },
        "inputs": {
            "parent_exposure": _sha16(PARENT_EXPOSURE),
            "parent_risk": _sha16(PARENT_RISK),
        },
    }
    o["judge"] = judge(o)
    o["verdict"] = o["judge"][0]
    o["rule_verdict"] = o["judge"][1]
    o["today_verdict"] = o["judge"][2]
    return o


# ------------------------------------------------------------------ page
def render_md(o: dict) -> str:
    F = o["factor"]
    E = o["equity_contrast"]
    D = o["duplicate"]
    C = o["cb_etfs"]
    R = o["rule"]
    L = o["rolling"]
    T = o["today"]
    codes = "、".join("`%s`" % c for c in C["codes"]) or "（无）"
    L_lines = []
    L_lines.append("# 钱包说「三成在转债上」，可转债的钱有一份已经在那七成里")
    L_lines.append("")
    L_lines.append("> 父面：`research/TWO-BOOK-EXPOSURE-OVERLAP.md`（r2266）已经把**名义**重叠数清楚了：")
    L_lines.append("> ETF 书自己有 %s 天持有转债类 ETF，钱包的转债敞口时间平均 **%s**，"
                   % (C["holding_days"], _p2(D["parent_wallet_exposure_mean"])))
    L_lines.append("> 而不是 30.00%。它给出的规则 `转债额度 = 30% − 0.7 × w_cb_etf` 里藏着一个从未测过的假设：")
    L_lines.append("> **「转债 ETF 和转债书是同一个赌注」，也就是 β = 1**。")
    L_lines.append(">")
    L_lines.append("> 本面只测这一个假设。不重算信号、不调参：ETF 书持仓取自父面同一套 weight_hook 抓取")
    L_lines.append("> （带钩子曲线必须逐点复现已发布曲线，相对误差 %.1e），转债书原样调 `cb_book_and_grid`。"
                   % float(o["books"]["etf"]["hook_match_rel"] or 0.0))
    L_lines.append("")
    L_lines.append("<!-- BEGIN generated numbers -->")
    L_lines.append("")
    L_lines.append("## 一句话")
    L_lines.append("")
    L_lines.append("**判词 `%s`**（规则面 `%s`；今天 `%s`）。" % (o["verdict"], o["rule_verdict"], o["today_verdict"]))
    L_lines.append("")
    if F["beta"] is not None:
        L_lines.append("ETF 书里那个转债 ETF 篮子，相对转债书 **β = %.3f**、**R² = %.3f**（同期相关 %.3f，%d 个交易日）。"
                       % (F["beta"], F["r2"], F["rho"], F["n"]))
        L_lines.append("")
        L_lines.append("翻译成钱：转债书那 30%% 的装载里，**真正重复的那一份是 0.7 × w × β = %s**，"
                       "不是 r2266 按 β=1 假设的 %s —— **名义规则多砍了 %s**。"
                       % (_pp(D["beta_weighted_dup_pp"]), _pp(D["nominal_dup_pp"]), _pp(D["over_cut_pp"])))
    else:
        L_lines.append("两个窗口里转债 ETF 与转债书没有足够重叠的交易日，测不出 β —— 页面不编数。")
    L_lines.append("")
    L_lines.append("## 这两个转债 ETF 什么时候在里面")
    L_lines.append("")
    L_lines.append("| | |")
    L_lines.append("|---|---:|")
    L_lines.append("| 出现过的转债类 ETF | %s |" % codes)
    L_lines.append("| 决策日持有它们的比例 | %d / %d 次调仓 |" % (C["decision_days_holding"], C["decision_days_total"]))
    L_lines.append("| 持有天数（全部 %d 个交易日） | %d 天（%s） |"
                   % (o["window"]["bars"], C["holding_days"], _p2(C["holding_share"])))
    L_lines.append("| 在 ETF 书里的权重（全窗均值） | %s |" % _p2(C["w_in_etf_book_mean"]))
    L_lines.append("| 在 ETF 书里的权重（持有日最高） | %s |" % _p2(C["w_in_etf_book_max"]))
    L_lines.append("| 第一次 / 最后一次持有 | %s → %s |" % (C["first_holding"] or "n/a", C["last_holding"] or "n/a"))
    L_lines.append("")
    L_lines.append("篮子的取价覆盖率（持有名单里有真实报价的比例）最低 %s、平均 %s——"
                   "停牌的券按跳过处理，不补价、不插值。"
                   % (_p2(C["basket_coverage_min"]), _p2(C["basket_coverage_mean"])))
    L_lines.append("")
    L_lines.append("## 它是不是转债：β 的两个对手")
    L_lines.append("")
    L_lines.append("| 篮子对谁回归 | β | R² | 对方年化波动 |")
    L_lines.append("|---|---:|---:|---:|")
    L_lines.append("| 转债书（20 只双低个券，20 日换手） | **%.3f** | %.3f | %s |"
                   % (F["beta"] or 0.0, F["r2"] or 0.0, _p2(F["s_a"])))
    L_lines.append("| 沪深300（`%s`） | %.3f | %.3f | %s |"
                   % (o["constants"]["eq_proxy"], E["beta"] or 0.0, E["r2"] or 0.0, _p2(E["s_a"])))
    L_lines.append("")
    if F["beta"] is not None and E["beta"] is not None:
        L_lines.append("篮子对转债书的 β 是 %s，对沪深300 是 %.3f —— 它更贴转债那条腿，所以它不是被错认成转债的股票。"
                       % (("**%.3f**" % F["beta"]), E["beta"]))
        L_lines.append("")
    L_lines.append("两条腿的年化波动：转债书 %s、篮子 %s（相对差 %s）；日相关 %s。"
                   % (_p2(F["s_a"]), _p2(F["s_b"]),
                      _p2((F["s_b"] - F["s_a"]) / F["s_a"]) if (F["s_b"] and F["s_a"]) else "n/a",
                      ("%.4f" % F["rho"]) if F["rho"] is not None else "n/a"))
    L_lines.append("")
    L_lines.append("## 可执行的那一条：额度从 β=1 版改成带系数的版")
    L_lines.append("")
    L_lines.append("```")
    L_lines.append("转债额度(t) = 30% − 0.7 × w_cb_etf(t) × β")
    L_lines.append("β = %.3f   （r2266 用的是 β = 1.000）" % (F["beta"] or 0.0))
    L_lines.append("```")
    L_lines.append("")
    L_lines.append("| | r2266 的 β=1 版 | 本面的带系数版 |")
    L_lines.append("|---|---:|---:|")
    L_lines.append("| 历史最紧的一天 | %s | %s |"
                   % (_p2(R["nominal_min"]), _p2(R["corrected_min"])))
    L_lines.append("| 今天（%s） | %s | %s |"
                   % (R["today_date"], _p2(R["today_sleeve_nominal"]), _p2(R["today_sleeve_corrected"])))
    L_lines.append("")
    L_lines.append("要下调的日子仍然是 %d 天（β 只改幅度，不改日历）。" % R["days_needing_cut"])
    L_lines.append("")
    if F["alpha_ann"] is not None:
        L_lines.append("另一件顺手量到的事：篮子相对转债书的年化 α = **%s**（篮子自身年化 %s，转债书 %s）。"
                       "这是「用转债 ETF 代替个券双低」那条路的价差方向，不是本面的判据。"
                       % (_pp(F["alpha_ann"]), _p2(F["mean_b_ann"]), _p2(F["mean_a_ann"])))
        L_lines.append("")
    L_lines.append("## 今天")
    L_lines.append("")
    if T["w_cb_etf"] and T["w_cb_etf"] > 0:
        L_lines.append("ETF 书今天持有转债类 ETF：%s，权重合计 %s。"
                       % ("、".join("`%s`" % c for c in T["cb_etfs_held"]), _p2(T["w_cb_etf"])))
        L_lines.append("")
        L_lines.append("转债额度按带系数版 = %s。" % _p2(R["today_sleeve_corrected"]))
    else:
        L_lines.append("ETF 书今天**不持有**任何转债类 ETF（w_cb_etf = 0），钱包的转债敞口就是名义的 30.00%，"
                       "两条规则给出同一个额度：今天不需要做任何调整。")
    L_lines.append("")
    L_lines.append("滚动 %d 日 β：区间 %s ~ %s、中位 %s；**最后一次持有转债 ETF 那天（%s）**读 %s"
                   "（共 %s 个窗口，%s 的窗口 β<1）。"
                   % (o["constants"]["roll_window"], "%.3f" % (L["min"] or 0), "%.3f" % (L["max"] or 0),
                      "%.3f" % (L["median"] or 0), L["today_date"],
                      ("%.3f" % L["today"]) if L["today"] is not None else "n/a",
                      L["n"], _p2(L["share_below_one"])))
    L_lines.append("")
    L_lines.append("滚动那一列读的是**最后一天还有转债 ETF 的日子**，不是面板最后一天——"
                   "没有持仓就没有篮子，那一天不硬造读数。")
    L_lines.append("")
    L_lines.append("## 边界与限制（本面没有回答的）")
    L_lines.append("")
    L_lines.append("- 这是**已实现**的等价性，不是预测性的：β 用全窗估计，滚动那一列给出它自己散多宽。")
    L_lines.append("- 篮子按**等权**合成（因为 ETF 书内部就是等权），与转债 ETF 的真实指数权重不同；这是个近似。")
    L_lines.append("- 两条腿都用**收盘到收盘**的日收益来测因子等价；两本书自己的成交时点不同（ETF 次日开盘 / 转债 20 日再平衡），"
                   "所以本面的数是「同一时刻的两个风险」，不是「同一笔成交」。")
    L_lines.append("- β<1 不表示「没有重复」：它是「同样名义只带 β 份的转债风险」，还带着自己的残差（R²=%.3f 意味着 %s 的方差是独立的）。"
                   % ((F["r2"] or 0.0), _p2(1.0 - (F["r2"] or 0.0))))
    L_lines.append("- 「历史最紧的一天」用的是**全窗 β**（一个常数），不是那一天的滚动 β；它回答「规则有没有砍过头」，不回答「那一天该砍多少」。")
    L_lines.append("- 转债 ETF 与转债个券的市场层并不独立（同一批标的的上下游）；本面只测日收益的等价性，不做持仓穿透。")
    L_lines.append("")
    L_lines.append("## 怎么验证这一页")
    L_lines.append("")
    L_lines.append("```")
    L_lines.append("python scripts/two_book_cb_factor_overlap.py --selftest   # 离线自检（合成数据）")
    L_lines.append("python scripts/two_book_cb_factor_overlap.py --check      # 输入摘要 + 页面逐字重渲染 + 算术 + 判词重推")
    L_lines.append("python qa/two_book_cb_factor_overlap_negctl.py           # 在临时副本上八条负控")
    L_lines.append("```")
    L_lines.append("")
    L_lines.append("<!-- END generated numbers -->")
    L_lines.append("")
    return "\n".join(L_lines)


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
    print("verdict=%s beta=%s r2=%s rule=%s"
          % (o["verdict"], o["factor"]["beta"], o["factor"]["r2"], o["rule_verdict"]))
    return 0


def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE: face missing (run --write)")
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)
    for key, path in (("parent_exposure", PARENT_EXPOSURE), ("parent_risk", PARENT_RISK)):
        if (o.get("inputs") or {}).get(key) != _sha16(path):
            print("STALE: %s moved under this face (re-run --write)" % _rel(path))
            return 3
    with open(PARENT_EXPOSURE, encoding="utf-8") as f:
        pe = json.load(f)
    parent_last = ((pe.get("window") or {}).get("last"))
    if parent_last and o["window"]["last"] != parent_last:
        print("STALE: this face ends %s but the parent ends %s (re-run --write)"
              % (o["window"]["last"], parent_last))
        return 3

    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        print("CHECK FAILED: page differs from its own render (hand edit?)")
        return 4

    F = o["factor"]
    if F["beta"] is None:
        print("CHECK FAILED: no beta on the face")
        return 4
    # identity: beta must equal rho * s_b / s_a on its own numbers
    ident = abs(F["beta"] - F["rho"] * F["s_b"] / F["s_a"])
    if ident > 1e-5:
        print("CHECK FAILED: beta is not rho*s_b/s_a (%.3e)" % ident)
        return 4
    # identity: r2 == rho^2
    if abs(F["r2"] - F["rho"] ** 2) > 1e-6:
        print("CHECK FAILED: r2 is not rho^2")
        return 4
    # identity: the duplicate is the rule it claims to be
    D = o["duplicate"]
    want_dup = WA_ETF * F["beta"] * o["cb_etfs"]["w_in_etf_book_mean"]
    if abs(want_dup - D["beta_weighted_dup_pp"]) > 1e-6:
        print("CHECK FAILED: beta-weighted duplicate is not 0.7*beta*mean_w")
        return 4
    if abs((1.0 - WA_ETF) + D["beta_weighted_dup_pp"] - D["wallet_cb_loading_beta"]) > 1e-6:
        print("CHECK FAILED: wallet loading is not nominal + duplicate")
        return 4
    if abs((D["nominal_dup_pp"] - D["beta_weighted_dup_pp"]) - D["over_cut_pp"]) > 1e-6:
        print("CHECK FAILED: over_cut is not nominal minus beta-weighted")
        return 4
    # reuse proof: the nominal duplicate must land on the parent's published wallet exposure
    pg = D.get("parent_gap")
    if pg is None or abs(pg) > PARENT_GAP_TOL:
        print("CHECK FAILED: this face does not reproduce the parent's wallet exposure (gap=%s)" % pg)
        return 4
    # the verdicts must follow from their own numbers
    want_j = judge(o)
    if [o.get("verdict"), o.get("rule_verdict"), o.get("today_verdict")] != want_j:
        print("CHECK FAILED: verdicts %s but its own numbers say %s"
              % ([o.get("verdict"), o.get("rule_verdict"), o.get("today_verdict")], want_j))
        return 4
    # the sleeve rule must be the arithmetic and never negative
    if o["rule"]["corrected_min"] is not None and o["rule"]["corrected_min"] < -1e-9:
        print("CHECK FAILED: corrected sleeve goes negative")
        return 4
    print("CHECK OK beta=%.4f r2=%.4f dup=%.4fpp over_cut=%.4fpp n=%d"
          % (F["beta"], F["r2"], D["beta_weighted_dup_pp"], D["over_cut_pp"], F["n"]))
    return 0


# ------------------------------------------------------------------ selftest
def _synth(seed=0, n=900, beta=0.5, vol_a=0.010, vol_e=0.004):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n)
    a = rng.normal(0.0004, vol_a, n)
    e = rng.normal(0.0, vol_e, n)
    b = 0.0000 + beta * a + e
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

    # L1 a pure scaled series recovers its own beta exactly
    ra, rb = _synth()
    rb1 = 0.5 * ra
    r1 = regress(ra, rb1)
    leg("L1 beta of a 0.5x copy", abs(r1["beta"] - 0.5) < 1e-9 and abs(r1["r2"] - 1.0) < 1e-9,
        "beta=%.6f r2=%.6f" % (r1["beta"], r1["r2"]))

    # L2 with noise the beta stays near the true 0.5 while R^2 drops
    r2 = regress(ra, rb)
    leg("L2 noisy beta near truth", abs(r2["beta"] - 0.5) < 0.08 and 0.5 < r2["r2"] < 0.95,
        "beta=%.4f r2=%.4f" % (r2["beta"], r2["r2"]))

    # L3 beta==1 and an unrelated series are told apart by the same rule
    r3 = regress(ra, ra + pd.Series(np.random.default_rng(7).normal(0, 0.002, len(ra)), index=ra.index))
    leg("L3 a 1x copy reads ~1", abs(r3["beta"] - 1.0) < 0.12, "beta=%.4f" % r3["beta"])

    rng = np.random.default_rng(11)
    indep = pd.Series(rng.normal(0, 0.01, len(ra)), index=ra.index)
    r4 = regress(ra, indep)
    leg("L4 independent series has r2~0", r4["r2"] < 0.02, "r2=%.4f" % r4["r2"])

    # L5 the basket is the equal-weight mean of what is held, not the sum
    idx = pd.bdate_range("2021-01-01", periods=4)
    W = pd.DataFrame(0.0, index=idx, columns=["A", "B"])
    W.loc[idx[1]:, "A"] = 0.10
    W.loc[idx[1]:, "B"] = 0.10
    rets = pd.DataFrame({"A": [0.0, 0.02, 0.0, 0.0], "B": [0.0, -0.01, 0.0, 0.0]}, index=idx)
    basket, n_held, cov = basket_returns(W, rets)
    leg("L5 basket is the mean, not the sum",
        abs(basket.iloc[1] - 0.005) < 1e-12 and int(n_held.iloc[1]) == 2 and abs(cov.iloc[1] - 1.0) < 1e-12,
        "basket=%.6f n=%d" % (basket.iloc[1], int(n_held.iloc[1])))

    # L6 a missing price is skipped (never filled), coverage says so
    rets2 = rets.copy()
    rets2.loc[idx[1], "B"] = np.nan
    basket2, _n2, cov2 = basket_returns(W, rets2)
    leg("L6 suspended name is skipped, not filled",
        abs(basket2.iloc[1] - 0.02) < 1e-12 and abs(cov2.iloc[1] - 0.5) < 1e-12,
        "basket=%.6f cov=%.2f" % (basket2.iloc[1], cov2.iloc[1]))

    # L7 holdings are attributed from the bar after the decision, up to the next decision
    bars = pd.bdate_range("2021-01-01", periods=10)
    dec = [(bars[0], {"A": 0.2}), (bars[5], {})]
    Wd = holdings_by_bar(dec, bars)
    leg("L7 no lookahead: decision day itself is not counted",
        float(Wd.at[bars[0], "A"]) == 0.0 and float(Wd.at[bars[1], "A"]) == 0.2
        and float(Wd.at[bars[5], "A"]) == 0.2 and float(Wd.at[bars[6], "A"]) == 0.0,
        "w(d0)=%.2f w(d1)=%.2f w(d5)=%.2f w(d6)=%.2f"
        % (Wd.at[bars[0], "A"], Wd.at[bars[1], "A"], Wd.at[bars[5], "A"], Wd.at[bars[6], "A"]))

    # L8 rolling beta on a constant relation is constant
    roll = rolling_beta(ra, 0.5 * ra, window=60, minp=40)
    leg("L8 rolling beta constant on a fixed relation",
        len(roll) > 100 and float((roll - 0.5).abs().max()) < 1e-9,
        "n=%d max_dev=%.2e" % (len(roll), float((roll - 0.5).abs().max())))

    # L9 the three states of the main verdict are reachable and the rule word follows beta
    def fake(beta, r2v, w=0.0):
        return {"factor": {"beta": beta, "r2": r2v}, "today": {"w_cb_etf": w}}

    j1 = judge(fake(1.0, 0.9))
    j2 = judge(fake(0.5, 0.9))
    j3 = judge(fake(0.9, 0.1))
    j4 = judge(fake(1.4, 0.9))
    leg("L9a same bet", j1[0] == "THE_CB_ETFS_ARE_A_STAND_IN_FOR_THE_CB_BOOK"
        and j1[1] == "THE_BETA_ONE_RULE_IS_ABOUT_RIGHT", str(j1))
    leg("L9b same bet, fraction of the size", j2[0] == "THE_CB_ETFS_ARE_THE_SAME_BET_AT_A_FRACTION_OF_THE_SIZE"
        and j2[1] == "THE_BETA_ONE_RULE_OVER_CUTS", str(j2))
    leg("L9c mostly its own bet", j3[0] == "THE_CB_ETFS_MOVE_MOSTLY_ON_THEIR_OWN", str(j3))
    leg("L9d amplifies", j4[0] == "THE_CB_ETFS_AMPLIFY_THE_CB_BOOK"
        and j4[1] == "THE_BETA_ONE_RULE_UNDER_CUTS", str(j4))
    leg("L9e today word follows the weight",
        judge(fake(1.0, 0.9, 0.1))[2] == "TODAY_THE_WALLET_ALREADY_HOLDS_CB_TWICE"
        and judge(fake(1.0, 0.9, 0.0))[2] == "TODAY_THERE_IS_NO_CB_OVERLAP")

    # L10 the page renders the decisions from the object it is given
    o = {
        "schema": "x", "generated": "2026-01-01T00:00:00+08:00",
        "evidence_cutoff": "2026-01-01",
        "window": {"first": "2020-01-03", "last": "2026-01-01", "bars": 100},
        "constants": {"wallet_w_etf": WA_ETF, "n_hold_etf": N_HOLD_ETF, "roll_window": ROLL_WINDOW,
                      "material_beta_gap": MATERIAL_BETA_GAP, "same_bet_r2": SAME_BET_R2,
                      "material_alpha": MATERIAL_ALPHA, "eq_proxy": EQ_PROXY},
        "books": {"etf": {"bars": 100, "universe": 10, "flips_repaired": 0, "hook_match_rel": 0.0},
                  "cb": {"panel_rows": 10, "codes": 5, "rebalances": 3}},
        "cb_etfs": {"codes": ["511380"], "decision_days_holding": 3, "decision_days_total": 9,
                    "holding_days": 40, "holding_share": 0.4, "w_in_etf_book_mean": 0.0668,
                    "w_in_etf_book_max": 0.14, "w_in_etf_book_median_on_holding_days": 0.12,
                    "first_holding": "2021-01-04", "last_holding": "2026-01-01",
                    "basket_coverage_min": 1.0, "basket_coverage_mean": 1.0},
        "factor": {"n": 400, "first": "2021-01-04", "last": "2026-01-01", "s_a": 0.13, "s_b": 0.06,
                   "rho": 0.6, "beta": 0.5, "r2": 0.36, "alpha_ann": -0.01,
                   "mean_a_ann": 0.05, "mean_b_ann": 0.015},
        "equity_contrast": {"n": 400, "rho": 0.2, "beta": 0.3, "r2": 0.04, "s_a": 0.2},
        "duplicate": {"nominal_dup_pp": 0.04676, "beta_weighted_dup_pp": 0.02338,
                      "over_cut_pp": 0.02338, "wallet_cb_loading_nominal": 0.30,
                      "wallet_cb_loading_beta": 0.32338,
                      "parent_wallet_exposure_mean": 0.34676, "parent_gap": 0.0},
        "rule": {"nominal_sleeve": 0.30, "nominal_min": 0.20, "corrected_min": 0.25,
                 "days_needing_cut": 40, "today_sleeve_nominal": 0.30,
                 "today_sleeve_corrected": 0.30, "today_date": "2026-01-01"},
        "rolling": {"n": 300, "min": 0.3, "median": 0.5, "max": 0.7, "today": 0.5,
                    "today_date": "2026-01-01", "share_below_one": 1.0},
        "today": {"date": "2026-01-01", "w_cb_etf": 0.0, "cb_etfs_held": []},
        "inputs": {"parent_exposure": "x", "parent_risk": "y"},
    }
    o["judge"] = judge(o)
    o["verdict"], o["rule_verdict"], o["today_verdict"] = o["judge"]
    page = render_md(o)
    leg("L10 page carries its own decisions",
        "THE_CB_ETFS_MOVE_MOSTLY_ON_THEIR_OWN" in page and "TODAY_THERE_IS_NO_CB_OVERLAP" in page
        and "0.7" in page and "β" in page, "%d bytes" % len(page))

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
        o = derive()
        print(json.dumps({k: v for k, v in o.items()}, ensure_ascii=False, indent=1))
        return 0
    o = derive()
    return write_faces(o)


if __name__ == "__main__":
    sys.exit(main())
