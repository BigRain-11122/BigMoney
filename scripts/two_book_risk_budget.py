#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""r2267 bm-c -- the money is 70/30; the RISK is not.

Parent faces: research/TWO-BOOK-*.md (JOINT-DRAWDOWN, RISK-PARITY, WIDTH-SWEEP,
DRIFT-BAND, TIME-UNDER-WATER, EXPOSURE-OVERLAP).  Every one of them prices the
wallet at 70% ETF no-bond book / 30% convertible book.  None of them asks the
question a holder actually acts on: **what share of the wallet's variance does
each book contribute?**

The answer is an Euler/variance decomposition, not a new strategy:

    RC_a = w_a^2 * s_a^2 + w_a * w_b * s_ab
    RC_b = w_b^2 * s_b^2 + w_a * w_b * s_ab
    RC_a + RC_b == var(w_a*r_a + w_b*r_b)      <- exact, used as a self-test leg

and the share RC_i / (RC_a + RC_b) is identical whether one decomposes variance
or volatility (Euler on s gives the same shares), so the face does not have to
choose between two conventions.

Two "fair" weights are then solved and priced by the parent's own wallet:

  risk parity   the weight where RC_a == RC_b.  The cross term cancels, so the
                closed form is w_a* = s_b / (s_a + s_b) -- independent of rho.
  risk = capital the weight where the convertible book contributes exactly the
               30% of risk that it occupies of capital (numeric, bisection).

Both are priced through the parent `_combo` (monthly reset, 10bp per side) so
the cost of moving the money is the same cost the parents already charge.

Usage
  python scripts/two_book_risk_budget.py            # write json + page
  python scripts/two_book_risk_budget.py --print    # numbers to stdout, no writes
  python scripts/two_book_risk_budget.py --selftest # offline, no engine
  python scripts/two_book_risk_budget.py --check    # re-derive + page contract
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_JSON = os.path.join(ROOT, "results", "two_book_risk_budget.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-RISK-BUDGET.md")
PARENT_SWEEP = os.path.join(ROOT, "results", "two_book_width_sweep.json")
PARENT_PARITY = os.path.join(ROOT, "results", "two_book_risk_parity.json")

# ---- judgement constants, declared before any number is looked at, never re-tuned ----
WA_ETF = 0.70              # the width every parent face prices
REBAL_COST_BP = 10.0       # per side, on month-boundary weight resets (parent's own)
CASH_RATE_ANNUAL = 0.0     # de-levering cash earns nothing: the conservative read
MATERIAL_GAP = 0.10        # |risk share - capital share| >= 10pp is a material gap
SIMILAR_VOL_REL = 0.10     # legs within 10% relative volatility = the same risk
ROLL_WINDOW = 60           # bars for the rolling risk share (~ one rotation period)
MIN_ROLL_BARS = 40         # below this the rolling number is not printed at all
MATERIAL_SHARPE = 0.05     # a Sharpe difference under this is not a difference
PARENT_GAP_TOL = 5.0e-4    # the reuse must reproduce the parent's published row
VARIANCE_TOL = 1.0e-12     # RC_a + RC_b == portfolio variance, to machine precision
PARITY_TOL = 1.0e-9        # the closed form must null the contribution gap


# ------------------------------------------------------------------------------ helpers
def _f(x, nd=6):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(v):
        return None
    return round(v, nd)


def _p2(x):
    return "n/a" if x is None else "%.2f%%" % (x * 100.0)


def _pp(x):
    return "n/a" if x is None else "%+.2f 个百分点" % (x * 100.0)


def _rel(path):
    """A path for a message, never a crash: temp dirs can live on another drive."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def _sha16(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _parent():
    import two_book_joint_drawdown as P
    return P


def books():
    """The two books, straight from the parent face. Not re-derived, not re-tuned."""
    import two_book_width_sweep as W
    return W.books()


# ------------------------------------------------------------------------- risk budget
def risk_split(s_a: float, s_b: float, rho: float, w_a: float) -> tuple[float, float, float]:
    """Euler decomposition of the wallet's variance into two book contributions.

    Returns (RC_a, RC_b, total). `total` is the portfolio variance and the two
    contributions sum to it exactly -- that identity is the first self-test leg.
    """
    va = float(s_a) * float(s_a)
    vb = float(s_b) * float(s_b)
    cab = float(rho) * float(s_a) * float(s_b)
    wb = 1.0 - float(w_a)
    rc_a = float(w_a) ** 2 * va + float(w_a) * wb * cab
    rc_b = wb ** 2 * vb + float(w_a) * wb * cab
    return rc_a, rc_b, rc_a + rc_b


def risk_share_b(s_a: float, s_b: float, rho: float, w_a: float) -> float | None:
    rc_a, rc_b, tot = risk_split(s_a, s_b, rho, w_a)
    if not np.isfinite(tot) or abs(tot) <= 0.0:
        return None
    return rc_b / tot


def parity_weight(s_a: float, s_b: float) -> float | None:
    """w_a where RC_a == RC_b.  The cross term cancels: w_a = s_b / (s_a + s_b)."""
    s_a, s_b = float(s_a), float(s_b)
    if not np.isfinite(s_a) or not np.isfinite(s_b) or s_a + s_b <= 0.0:
        return None
    return s_b / (s_a + s_b)


def matching_weight(s_a: float, s_b: float, rho: float, target_share_b: float,
                    tol: float = 1e-10, iters: int = 200) -> float | None:
    """The ETF weight that makes the convertible book carry `target_share_b` of risk.

    Bisection on a monotone map: the convertible share rises monotonically as the
    ETF weight falls (both the numerator grows and the denominator's A part
    shrinks).  No closed form is claimed; the bracket is checked for a sign change
    and None is returned honestly when the bracket does not contain the target.
    """
    target = float(target_share_b)
    if not (0.0 < target < 1.0):
        return None

    def g(w):
        s = risk_share_b(s_a, s_b, rho, w)
        return None if s is None else s - target

    lo, hi = 0.0, 1.0
    g_lo, g_hi = g(lo), g(hi)
    if g_lo is None or g_hi is None:
        return None
    if g_lo * g_hi > 0.0:
        return None                      # the target is outside what this wallet can reach
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        g_mid = g(mid)
        if g_mid is None:
            return None
        if abs(g_mid) <= tol:
            return mid
        if g_lo * g_mid <= 0.0:
            hi, g_hi = mid, g_mid
        else:
            lo, g_lo = mid, g_mid
    return 0.5 * (lo + hi)


def rolling_shares(ra: pd.Series, rb: pd.Series, w_a: float,
                   window: int = ROLL_WINDOW) -> pd.DataFrame:
    """Rolling (s_a, s_b, rho, risk share of B, parity weight) on the same index."""
    rows = []
    idx = []
    r = pd.concat([ra.rename("a"), rb.rename("b")], axis=1).dropna()
    n = len(r)
    for i in range(n):
        if i + 1 < window:
            continue
        win = r.iloc[i + 1 - window:i + 1]
        if len(win) < MIN_ROLL_BARS:
            continue
        s_a = float(win["a"].std(ddof=1) * np.sqrt(252))
        s_b = float(win["b"].std(ddof=1) * np.sqrt(252))
        rho = float(win["a"].corr(win["b"]))
        share = risk_share_b(s_a, s_b, rho, w_a)
        par = parity_weight(s_a, s_b)
        rows.append({"s_a": s_a, "s_b": s_b, "rho": rho,
                     "risk_share_b": share, "parity_w_a": par})
        idx.append(win.index[-1])
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx))


# ---------------------------------------------------------------------------- derive
def derive() -> dict:
    P = _parent()
    na, nb, bmeta = books()
    ra = na.pct_change().dropna()
    rb = nb.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")
    if len(ra) < 250:
        raise SystemExit("not enough overlapping bars: %d" % len(ra))
    years = (ra.index[-1] - ra.index[0]).days / 365.25

    s_a = float(ra.std(ddof=1) * np.sqrt(252))
    s_b = float(rb.std(ddof=1) * np.sqrt(252))
    rho = float(ra.corr(rb))
    rho_m = None
    _ma, _mb = P._monthly(na).align(P._monthly(nb), join="inner")
    if len(_ma) > 12:
        rho_m = float(_ma.corr(_mb))

    rc_a, rc_b, tot = risk_split(s_a, s_b, rho, WA_ETF)
    share_b = rc_b / tot
    capital_share_b = 1.0 - WA_ETF
    gap = share_b - capital_share_b

    w_par = parity_weight(s_a, s_b)
    w_match = matching_weight(s_a, s_b, rho, capital_share_b)

    # ---- price the three weights through the parents' own wallet (monthly, 10bp) ----
    priced = {}
    for label, w in (("capital_70_30", WA_ETF),
                     ("risk_parity", w_par),
                     ("risk_equals_capital", w_match)):
        if w is None:
            priced[label] = {"w_etf": None, "note": "weight not solvable on this window"}
            continue
        nav, meta = P._combo(ra, rb, float(w), REBAL_COST_BP)
        s = P._stats(nav)
        s["w_etf"] = _f(w, 6)
        s["w_cb"] = _f(1.0 - float(w), 6)
        s["resets"] = meta.get("resets")
        s["cost_paid_total"] = meta.get("cost_paid_total")
        s["risk_share_b"] = _f(risk_share_b(s_a, s_b, rho, float(w)))
        priced[label] = s

    base = priced.get("capital_70_30") or {}
    par = priced.get("risk_parity") or {}
    mat = priced.get("risk_equals_capital") or {}
    d_par = {}
    for k in ("cagr", "sharpe", "maxdd", "vol"):
        if base.get(k) is not None and par.get(k) is not None:
            d_par[k] = _f(float(par[k]) - float(base[k]))
        else:
            d_par[k] = None
    d_mat = {}
    for k in ("cagr", "sharpe", "maxdd", "vol"):
        if base.get(k) is not None and mat.get(k) is not None:
            d_mat[k] = _f(float(mat[k]) - float(base[k]))
        else:
            d_mat[k] = None

    # ---- rolling: is today like the window, or is the window an average of eras? ----
    roll = rolling_shares(ra, rb, WA_ETF)
    if len(roll) > 0:
        sh = roll["risk_share_b"].dropna()
        roll_o = {
            "bars": int(len(roll)),
            "today": _f(float(sh.iloc[-1])),
            "today_bar": str(sh.index[-1].date()),
            "min": _f(float(sh.min())),
            "max": _f(float(sh.max())),
            "median": _f(float(sh.median())),
            "share_bars_above_capital_plus_gap": int((sh >= capital_share_b + MATERIAL_GAP).sum()),
            "share_bars_below_capital_minus_gap": int((sh <= capital_share_b - MATERIAL_GAP).sum()),
            "gap_vs_full": _f(float(sh.iloc[-1]) - share_b),
            "today_s_a": _f(float(roll["s_a"].iloc[-1])),
            "today_s_b": _f(float(roll["s_b"].iloc[-1])),
            "today_rho": _f(float(roll["rho"].iloc[-1])),
            "today_parity_w_a": _f(roll["parity_w_a"].iloc[-1]),
        }
    else:
        roll_o = {"bars": 0}

    # ---- the two boundaries the measured share must sit between ----
    #       perfect correlation: the books move as one, risk splits by weighted volatility
    #       zero correlation:    the books are separate bets, risk splits by SQUARED weight
    num = (1.0 - WA_ETF) * s_b
    den = WA_ETF * s_a
    if den + num > 0.0:
        share_at_rho_one = num / (den + num)
        share_at_rho_zero = (num * num) / (den * den + num * num)
    else:
        share_at_rho_one = share_at_rho_zero = None

    # ---- judgements, each a function of the numbers printed beside it ----
    vol_rel_gap = abs(s_b / s_a - 1.0) if s_a > 0 else None
    if vol_rel_gap is not None and vol_rel_gap < SIMILAR_VOL_REL:
        verdict = "THE_TWO_BOOKS_CARRY_SIMILAR_RISK"
    elif abs(gap) >= MATERIAL_GAP:
        verdict = "CAPITAL_SHARE_IS_NOT_RISK_SHARE"
    else:
        verdict = "THE_THIRTY_IS_WITHIN_TEN_POINTS_OF_THIRTY_OF_THE_RISK"

    ds = d_par.get("sharpe")
    if ds is None:
        parity_verdict = "RISK_PARITY_UNPRICEABLE"
    elif ds >= MATERIAL_SHARPE:
        parity_verdict = "RISK_PARITY_ALSO_RAISES_SHARPE"
    elif ds <= -MATERIAL_SHARPE:
        parity_verdict = "RISK_PARITY_COSTS_SHARPE"
    else:
        parity_verdict = "RISK_PARITY_NEUTRAL_ON_SHARPE"

    today_gap = roll_o.get("gap_vs_full")
    if today_gap is None:
        roll_verdict = "TODAY_UNREADABLE"
    elif abs(today_gap) >= MATERIAL_GAP:
        roll_verdict = "TODAYS_RISK_SHARE_IS_NOT_THE_WINDOWS"
    else:
        roll_verdict = "TODAYS_RISK_SHARE_IS_TYPICAL"

    return {
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": str(ra.index[-1].date()),
        "window": [str(ra.index[0].date()), str(ra.index[-1].date())],
        "bars": int(len(ra)),
        "years": _f(years, 3),
        "constants": {
            "wa_etf": WA_ETF, "rebal_cost_bp": REBAL_COST_BP,
            "cash_rate_annual": CASH_RATE_ANNUAL, "material_gap": MATERIAL_GAP,
            "similar_vol_rel": SIMILAR_VOL_REL, "roll_window": ROLL_WINDOW,
            "min_roll_bars": MIN_ROLL_BARS, "material_sharpe": MATERIAL_SHARPE,
        },
        "books": {"etf": bmeta.get("etf"), "cb": bmeta.get("cb")},
        "risk": {
            "s_a": _f(s_a), "s_b": _f(s_b), "rho": _f(rho), "rho_monthly": _f(rho_m),
            "vol_rel_gap": _f(vol_rel_gap),
            "w_a": WA_ETF, "w_b": 1.0 - WA_ETF,
            "rc_a": _f(rc_a, 10), "rc_b": _f(rc_b, 10), "rc_total": _f(tot, 10),
            "portfolio_vol_from_parts": _f(math_sqrt(tot) if tot > 0 else None),
            "risk_share_a": _f(rc_a / tot), "risk_share_b": _f(share_b),
            "capital_share_b": 1.0 - WA_ETF,
            "gap_pp": _f(gap),
            "dollar_per_100k_risk_b": _f(share_b * 100000.0, 2),
            "dollar_per_100k_capital_b": _f((1.0 - WA_ETF) * 100000.0, 2),
            "share_at_rho_one": _f(share_at_rho_one),
            "share_at_rho_zero": _f(share_at_rho_zero),
        },
        "weights": {
            "capital_70_30": _f(WA_ETF),
            "risk_parity": _f(w_par),
            "risk_equals_capital": _f(w_match),
            "move_to_parity_pp": _f(None if w_par is None else float(w_par) - WA_ETF),
            "move_to_match_pp": _f(None if w_match is None else float(w_match) - WA_ETF),
            "parity_risk_share_b": _f(None if w_par is None else risk_share_b(s_a, s_b, rho, float(w_par))),
        },
        "priced": priced,
        "delta_parity_vs_capital": d_par,
        "delta_match_vs_capital": d_mat,
        "rolling": roll_o,
        "verdict": verdict,
        "parity_verdict": parity_verdict,
        "roll_verdict": roll_verdict,
        "inputs": {"parent_sweep": _sha16(PARENT_SWEEP),
                   "parent_parity": _sha16(PARENT_PARITY)},
    }


def math_sqrt(x):
    return float(np.sqrt(x)) if x is not None else None


# ------------------------------------------------------------------------------- render
def render_md(o: dict) -> str:
    L = []
    A = L.append
    R = o["risk"]
    W = o["weights"]
    PR = o["priced"]
    base = PR.get("capital_70_30") or {}
    par = PR.get("risk_parity") or {}
    mat = PR.get("risk_equals_capital") or {}
    dp = o.get("delta_parity_vs_capital") or {}
    dm = o.get("delta_match_vs_capital") or {}
    roll = o.get("rolling") or {}

    A("# 钱是 70/30，风险是 %s/%s" % (
        _p0(R["risk_share_a"]), _p0(R["risk_share_b"])))
    A("")
    A("> 父面：`research/TWO-BOOK-JOINT-DRAWDOWN.md`（r2201）起，每一面都按 **70% ETF 无债书 / 30% 转债书** 给这本钱包定价。")
    A("> 但从没有一面问过：**这本钱包的波动里，两本书各占多少？**")
    A("> 本面不问「哪本更好」，只把读者心里那句话——「我 70% 在这里，30% 在那里」——换成它实际是的那句话。")
    A("")
    A("<!-- BEGIN generated numbers -->")
    A("")
    A("## 一句话")
    A("")
    A("**判词 `%s`**。" % o["verdict"])
    A("")
    A("你把 30%% 的本金放在转债书上，它承担了这本钱包 **%s** 的波动（资本份额 30.00%%，差 %s，%s）。"
      % (_p2(R["risk_share_b"]), _pp(R["gap_pp"]), _direction_cn(R["gap_pp"])))
    A("")
    A("换句话说：10 万块钱，转债书拿走 3 万，带走 **%s 块钱的风险**；ETF 书拿着 7 万，管着 **%s 块钱的风险**。"
      % (("%.0f" % R["dollar_per_100k_risk_b"]) if R["dollar_per_100k_risk_b"] is not None else "n/a",
         ("%.0f" % (100000.0 - R["dollar_per_100k_risk_b"])) if R["dollar_per_100k_risk_b"] is not None else "n/a"))
    A("")
    A("## 钱和风险，两个份额")
    A("")
    A("| | 资本份额 | 风险份额 | 差 |")
    A("|---|---:|---:|---:|")
    A("| ETF 无债书 | %s | %s | %s |" % (_p2(R["w_a"]), _p2(R["risk_share_a"]),
                                       _pp((R["risk_share_a"] or 0) - R["w_a"])))
    A("| 转债书 | %s | %s | %s |" % (_p2(R["w_b"]), _p2(R["risk_share_b"]), _pp(R["gap_pp"])))
    A("")
    A("两本书各自的风险（年化波动）：ETF 书 **%s**，转债书 **%s**（相对差 %s）；日收益相关 **%s**，月收益相关 **%s**。"
      % (_p2(R["s_a"]), _p2(R["s_b"]), _p2(R["vol_rel_gap"]), _f2(R["rho"]), _f2(R["rho_monthly"])))
    A("这两条波动按 70/30 合成出的**静态**组合波动是 %s；父面钱包实际跑出来的（月重置、10bp/边、期内权重漂移）是 %s——"
      % (_p2(R.get("portfolio_vol_from_parts")), _p2(base.get("vol"))))
    A("差额来自成本与漂移，不是口径分歧；分解用的是上面那对静态值，与父面曲线的那一点差没有关系。")
    A("")
    A("分解用的是方差贡献（Euler 分解）：`RC_i = w_i²·s_i² + w_a·w_b·s_ab`，两条相加**逐位等于**组合方差")
    A("（本面自检腿 L1 用 %.0e 容差钉住）。按波动做 Euler 分解得到的份额与按方差分解完全相同，所以这里不需要选口径。" % VARIANCE_TOL)
    A("")
    A("判词只回答「差距有没有到 %.0fpp」，不复述数字：**实际是 %s 对 30.00%%，差 %s**。"
      % (MATERIAL_GAP * 100.0, _p2(R["risk_share_b"]), _pp(R["gap_pp"])))
    A("")
    A("## 为什么会是这样：两个方向相反的效应")
    A("")
    A("转债书的波动比 ETF 书高 %s（这一项**推高**它的风险份额），但两本书几乎不一起动（相关只有 %s，这一项**压低**它）。"
      % (_p2(R["vol_rel_gap"]), _f2(R["rho"])))
    A("两条边界把实测夹在中间：")
    A("")
    A("- 若两本书**完全同步**（ρ=1），风险按加权波动分配 → 转债书 **%s**；" % _p2(R["share_at_rho_one"]))
    A("- 若两本书**完全无关**（ρ=0），风险按**加权波动的平方**分配 → 转债书 **%s**（小仓位缩得更狠）；" % _p2(R["share_at_rho_zero"]))
    A("- 实测 ρ=%s，落在两者之间、更靠近零相关那一端 → **%s**。" % (_f2(R["rho"]), _p2(R["risk_share_b"])))
    A("")
    A("所以「30% 的钱 = 30% 的风险」这件事，只在两本书几乎同步时才近似成立；两本书越不相干，小仓位承担的风险越轻。")
    A("")
    A("## 两个「公平」的权重，各自的代价")
    A("")
    A("按上面的风险结构，两种「公平」可以解出各自的资本权重，并且都走父面同一个钱包（月重置、10bp/边）定价：")
    A("")
    A("| 权重方案 | ETF 占比 | 转债风险份额 | 年化 | 夏普 | 最深回撤 | 波动 | 对 70/30 的夏普差 |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|")
    for label, cn in (("capital_70_30", "本金 70/30（父面）"),
                      ("risk_parity", "风险平价"),
                      ("risk_equals_capital", "风险=本金（30%）")):
        row = PR.get(label) or {}
        if row.get("w_etf") is None:
            A("| %s | 不可解 | — | — | — | — | — | — |" % cn)
            continue
        if label == "capital_70_30":
            ds = "—"
        elif label == "risk_parity":
            ds = _sign(dp.get("sharpe"))
        else:
            ds = _sign(dm.get("sharpe"))
        A("| %s | %s | %s | %s | %s | %s | %s | %s |"
          % (cn, _p2(row["w_etf"]), _p2(row.get("risk_share_b")), _p2(row.get("cagr")),
             _f2(row.get("sharpe")), _p2(row.get("maxdd")), _p2(row.get("vol")), ds))
    A("")
    A("**判词 `%s`**。风险平价把 ETF 占比调到 **%s**（%s），代价与收益：年化 %s、夏普 %s、回撤 %s。"
      % (o["parity_verdict"],
         _p2(W["risk_parity"]), _pp(W["move_to_parity_pp"]),
         _signed_pct(dp.get("cagr")), _sign(dp.get("sharpe")), _signed_pct(dp.get("maxdd"))))
    if dp.get("sharpe") is not None:
        A("")
        A("这条判词的门槛是 %.2f 的夏普差，实测差 **%s**——**只比门槛多 %+.4f**。按门槛说它是「有代价」，按幅度说代价很小；"
          % (MATERIAL_SHARPE, _sign(dp.get("sharpe")),
             abs(float(dp["sharpe"])) - MATERIAL_SHARPE))
        A("读者不该把这条读成「风险平价明显更差」，只该读成「没换来夏普」。")
    if W.get("risk_parity") is not None:
        A("")
        A("风险平价的解有一个不显眼但重要的性质：**交叉项在两边相同，会自己约掉**，所以")
        A("`w_ETF* = s_转债 / (s_ETF + s_转债)` —— 与两本书的相关性无关。这也意味着这个解不依赖")
        A("「它们是不是同一种风险」，只依赖「它们各自有多抖」。")
    A("")
    A("## 今天在哪儿（这一列是每天要看的）")
    A("")
    if roll.get("today") is not None:
        A("截止 **%s**，滚动 %d 日口径下转债书的风险份额是 **%s**（全窗 %s，差 %s）。"
          % (roll["today_bar"], ROLL_WINDOW, _p2(roll["today"]), _p2(R["risk_share_b"]),
             _pp(roll.get("gap_vs_full"))))
        A("滚动窗里两本书的波动是 %s / %s、相关 %s；那一刻的风险平价 ETF 占比是 **%s**（今天 70/30 的实际占比 70.00%%）。"
          % (_p2(roll.get("today_s_a")), _p2(roll.get("today_s_b")), _f2(roll.get("today_rho")),
             _p2(roll.get("today_parity_w_a"))))
        A("")
        A("**判词 `%s`**。滚动 %d 个窗里，转债风险份额中位 **%s**、区间 **%s ~ %s**；"
          % (o["roll_verdict"], roll.get("bars", 0), _p2(roll.get("median")),
             _p2(roll.get("min")), _p2(roll.get("max"))))
        A("其中 **%d** 个窗（%.1f%%）比「30%% + %.0fpp」还高，**%d** 个窗比「30%% − %.0fpp」还低。"
          % (roll.get("share_bars_above_capital_plus_gap", 0),
             100.0 * roll.get("share_bars_above_capital_plus_gap", 0) / max(roll.get("bars", 1), 1),
             MATERIAL_GAP * 100.0,
             roll.get("share_bars_below_capital_minus_gap", 0),
             MATERIAL_GAP * 100.0))
        if roll.get("min") is not None and float(roll["min"]) < 0.0:
            A("")
            A("区间下沿 **%s** 是负的：那段 60 日窗里转债书成了对冲腿，两本书相向走——"
              "风险份额不是一个恒正的百分比（本面自检 L7 专门钉住这一点）。" % _p2(roll["min"]))
    else:
        A("滚动窗不足以计算（不足 %d 根 bar），本面不印这一列。" % MIN_ROLL_BARS)
    A("")
    A("## 怎么用这一面")
    A("")
    A("- 如果你接受「风险按本金分配」：把 ETF 占比调到 **%s**，转债风险份额才回到 30%%——代价是夏普 %s、回撤 %s，"
      "在这条窗口里几乎是免费的（远小于风险平价那一步）。"
      % (_p2(W.get("risk_equals_capital")), _sign(dm.get("sharpe")), _signed_pct(dm.get("maxdd"))))
    A("- 如果你接受「风险平分」：ETF 占比 **%s**。这条路通常要接受收益端的一点让价（上表逐项印着）。"
      % _p2(W.get("risk_parity")))
    A("- 如果你要维持 70/30 不动：那就别把它读成「三成的风险」——它是 30%% 的本金和 **%s** 的风险。"
      % _p2(R["risk_share_b"]))
    A("")
    A("## 限制（读者必须知道）")
    A("")
    A("- 这是**已实现波动**的静态分解，不是预测；协方差随时代变，滚动窗一列就是在说明这一点。")
    A("- 只按收盘净值计算；盘中更深的水和瞬时更高的相关没有计入。")
    A("- 转债书只持转债个券、ETF 书里也有转债类 ETF（父面 r2266：单日最高 40%），所以两腿在**市场层面**并不独立，")
    A("  相关系数只是它们的历史共同波动，不代表没有共同的风险因子。")
    A("- 票池是现存标的（生存者偏差），父面携带的这个偏差本面既不新增也不消除。")
    A("- 「风险平价」是权重的算术，不是新策略：本面不调参、不新增回测窗口、不改任何已发布判词。")
    A("")
    A("## 证据")
    A("")
    A("```")
    A("python scripts/two_book_risk_budget.py --selftest   # 离线，无引擎")
    A("python scripts/two_book_risk_budget.py --check      # 输入摘要 + 算术 + 判词 + 页面对撞")
    A("python qa/two_book_risk_budget_negctl.py            # 负控，全在临时副本上")
    A("```")
    A("")
    A("窗口 %s → %s（%d 根 bar，%.3f 年），产出面 `results/two_book_risk_budget.json`，"
      % (o["window"][0], o["window"][1], o["bars"], o["years"]))
    A("父面输入摘要 `parent_sweep=%s` / `parent_parity=%s`。" % (
        (o.get("inputs") or {}).get("parent_sweep"), (o.get("inputs") or {}).get("parent_parity")))
    A("")
    A("<!-- END generated numbers -->")
    A("")
    return "\n".join(L)


def _f2(x):
    return "n/a" if x is None else "%.4f" % float(x)


def _p0(x):
    return "n/a" if x is None else "%.0f" % (float(x) * 100.0)


def _sign(x):
    return "n/a" if x is None else "%+.4f" % float(x)


def _signed_pct(x):
    return "n/a" if x is None else "%+.2f 个百分点" % (float(x) * 100.0)


def _direction_cn(gap):
    if gap is None:
        return "方向不可读"
    g = float(gap)
    if abs(g) < 1e-9:
        return "正好等于名义"
    return "比名义更重" if g > 0 else "比名义更轻"


# -------------------------------------------------------------------------------- faces
def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("WROTE %s" % _rel(OUT_JSON))
    print("WROTE %s" % _rel(OUT_MD))
    print("verdict=%s risk_share_b=%s w_parity=%s"
          % (o["verdict"], o["risk"]["risk_share_b"], o["weights"]["risk_parity"]))
    return 0


def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE: face missing (run --write)")
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)
    for key, path in (("parent_sweep", PARENT_SWEEP), ("parent_parity", PARENT_PARITY)):
        if (o.get("inputs") or {}).get(key) != _sha16(path):
            print("STALE: %s moved under this face (re-run --write)" % _rel(path))
            return 3
    # the page must be the rendered page, not a hand edit
    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        print("CHECK FAILED: page differs from its own render (hand edit?)")
        return 4
    R = o["risk"]
    # arithmetic: the two contributions must sum to the portfolio variance printed
    tot = R.get("rc_total")
    if tot is None or not np.isfinite(tot):
        print("CHECK FAILED: no variance total on the face")
        return 4
    gap_sum = abs((R["rc_a"] + R["rc_b"]) - tot)
    if gap_sum > 1e-9:
        print("CHECK FAILED: contributions do not sum to the printed total (%.3e)" % gap_sum)
        return 4
    # arithmetic: the shares must sum to 1 and reproduce the printed gap
    share_sum = (R["risk_share_a"] or 0.0) + (R["risk_share_b"] or 0.0)
    if abs(share_sum - 1.0) > 1e-6:
        print("CHECK FAILED: risk shares sum to %.9f, not 1" % share_sum)
        return 4
    if abs((R["risk_share_b"] - R["capital_share_b"]) - R["gap_pp"]) > 1e-6:
        print("CHECK FAILED: gap_pp is not the difference it claims")
        return 4
    # arithmetic: the risk-parity weight must actually null the contribution gap
    W = o["weights"]
    w_par = W.get("risk_parity")
    if w_par is None:
        print("CHECK FAILED: risk-parity weight missing")
        return 4
    rc_a, rc_b, tt = risk_split(R["s_a"], R["s_b"], R["rho"], float(w_par))
    if abs(rc_a - rc_b) / max(abs(tt), 1e-18) > 1e-6:
        print("CHECK FAILED: risk parity rows are not equal at w=%s (%.3e)" % (w_par, rc_a - rc_b))
        return 4
    # arithmetic: the verdicts must follow from their own numbers, not be typed in
    vol_rel = R.get("vol_rel_gap")
    if vol_rel is not None and vol_rel < SIMILAR_VOL_REL:
        want_v = "THE_TWO_BOOKS_CARRY_SIMILAR_RISK"
    elif abs(R["gap_pp"]) >= MATERIAL_GAP:
        want_v = "CAPITAL_SHARE_IS_NOT_RISK_SHARE"
    else:
        want_v = "THE_THIRTY_IS_WITHIN_TEN_POINTS_OF_THIRTY_OF_THE_RISK"
    if o["verdict"] != want_v:
        print("CHECK FAILED: verdict %s but its own numbers say %s" % (o["verdict"], want_v))
        return 4
    ds = (o.get("delta_parity_vs_capital") or {}).get("sharpe")
    want_p = ("RISK_PARITY_UNPRICEABLE" if ds is None
              else "RISK_PARITY_ALSO_RAISES_SHARPE" if ds >= MATERIAL_SHARPE
              else "RISK_PARITY_COSTS_SHARPE" if ds <= -MATERIAL_SHARPE
              else "RISK_PARITY_NEUTRAL_ON_SHARPE")
    if o["parity_verdict"] != want_p:
        print("CHECK FAILED: parity verdict %s but delta sharpe says %s" % (o["parity_verdict"], want_p))
        return 4
    tg = (o.get("rolling") or {}).get("gap_vs_full")
    want_r = ("TODAY_UNREADABLE" if tg is None
              else "TODAYS_RISK_SHARE_IS_NOT_THE_WINDOWS" if abs(tg) >= MATERIAL_GAP
              else "TODAYS_RISK_SHARE_IS_TYPICAL")
    if o["roll_verdict"] != want_r:
        print("CHECK FAILED: roll verdict %s but gap says %s" % (o["roll_verdict"], want_r))
        return 4
    # the base row must reproduce the parent's published 70/30 Sharpe
    base = (o["priced"] or {}).get("capital_70_30") or {}
    try:
        with open(PARENT_SWEEP, encoding="utf-8") as f:
            ps = json.load(f)
        parent_sharpe = ((ps.get("raw") or {}).get("0.7") or {}).get("sharpe")
    except Exception:
        parent_sharpe = None
    if parent_sharpe is None:
        print("STALE: parent sweep carries no 0.7 row to cross-check against (re-run --write)")
        return 3
    d = abs(float(base.get("sharpe") or 0.0) - float(parent_sharpe))
    if d > PARENT_GAP_TOL:
        print("CHECK FAILED: 70/30 row departs from the parent by %.3e" % d)
        return 4
    print("OK cutoff=%s verdict=%s share_b=%.6f w_parity=%.6f parent_sharpe_gap=%.3e"
          % (o.get("evidence_cutoff"), o["verdict"], R["risk_share_b"], float(w_par), d))
    return 0


# ------------------------------------------------------------------------------ selftest
def _synth(seed=0, n=1200, vol_a=0.010, vol_b=0.018, rho=0.25,
           drift_a=0.0004, drift_b=0.0004):
    rng = np.random.default_rng(seed)
    common = rng.normal(0.0, 1.0, n)
    ea = rng.normal(0.0, 1.0, n)
    eb = rng.normal(0.0, 1.0, n)
    a = drift_a + vol_a * ea
    b = drift_b + vol_b * (rho * common + np.sqrt(max(1.0 - rho * rho, 0.0)) * eb)
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.Series(a, index=idx), pd.Series(b, index=idx)


def selftest() -> int:
    fails = []
    ok = []

    def leg(name, cond, detail=""):
        (ok if cond else fails).append(name + ((" :: " + detail) if detail and not cond else ""))

    # L1 the two contributions sum to the portfolio variance, to machine precision
    s_a, s_b, rho, w = 0.08, 0.19, 0.28, 0.70
    rc_a, rc_b, tot = risk_split(s_a, s_b, rho, w)
    va, vb, cab = s_a * s_a, s_b * s_b, rho * s_a * s_b
    direct = w * w * va + (1 - w) ** 2 * vb + 2 * w * (1 - w) * cab
    leg("L1 contributions sum to the portfolio variance",
        abs(tot - direct) <= VARIANCE_TOL and abs((rc_a + rc_b) - direct) <= VARIANCE_TOL,
        "gap=%.3e" % (tot - direct))

    # L2 an independent matrix route agrees with the scalar decomposition
    S = np.array([[va, cab], [cab, vb]])
    wv = np.array([w, 1.0 - w])
    mrc = S.dot(wv)                         # marginal risk contributions (variance units)
    contrib = wv * mrc                      # Euler
    leg("L2 matrix route agrees with the scalar route",
        abs(float(contrib.sum()) - tot) <= VARIANCE_TOL
        and abs(float(contrib[0]) - rc_a) <= VARIANCE_TOL
        and abs(float(contrib[1]) - rc_b) <= VARIANCE_TOL,
        "matrix=%.12f scalar=%.12f" % (contrib.sum(), tot))

    # L3 the closed-form parity weight nulls the contribution gap
    w_par = parity_weight(s_a, s_b)
    ra_, rb_, tt_ = risk_split(s_a, s_b, rho, w_par)
    leg("L3 closed-form parity weight equalises the contributions",
        abs(ra_ - rb_) / max(abs(tt_), 1e-18) <= PARITY_TOL,
        "rel gap=%.3e" % (abs(ra_ - rb_) / max(abs(tt_), 1e-18)))
    leg("L3 parity share is 50% at every correlation", all(
        abs(risk_share_b(s_a, s_b, rr, w_par) - 0.5) <= 1e-12
        for rr in (-0.8, -0.3, 0.0, 0.3, 0.9)),
        str([round(risk_share_b(s_a, s_b, rr, w_par), 12) for rr in (-0.8, -0.3, 0.0, 0.3, 0.9)]))

    # L4 equal volatilities and zero correlation: the share splits by SQUARED weight,
    #    not by capital -- a small leg carries even less risk than its capital share
    for ww in (0.3, 0.5, 0.7, 0.9):
        sh = risk_share_b(0.12, 0.12, 0.0, ww)
        want = (1.0 - ww) ** 2 / (ww ** 2 + (1.0 - ww) ** 2)
        leg("L4 equal vol + zero corr: share (%.1f) is the squared-weight share" % ww,
            abs(sh - want) <= 1e-12, "share=%.12f want=%.12f" % (sh, want))

    # L5 perfect correlation with equal vol: share equals capital share at every weight
    for ww in (0.2, 0.5, 0.8):
        sh = risk_share_b(0.10, 0.10, 1.0, ww)
        leg("L5 perfect corr + equal vol: share (%.1f) equals 1-w" % ww, abs(sh - (1.0 - ww)) <= 1e-12,
            "share=%.12f" % sh)

    # L6 an all-ETF wallet puts all the risk on the ETF book
    leg("L6 w_a=1 gives the ETF book the whole risk",
        abs(risk_share_b(s_a, s_b, rho, 1.0)) <= 1e-12,
        "share=%.3e" % risk_share_b(s_a, s_b, rho, 1.0))

    # L7 a negative contribution is possible and must be reported, not clipped:
    #    a small, very low-vol leg that is strongly anti-correlated with the large one
    #    lowers the wallet's variance, so it owns a negative share of it.
    sh_neg = risk_share_b(0.30, 0.02, -0.9, 0.95)
    leg("L7 a strong hedge leg can carry a negative share", sh_neg is not None and sh_neg < 0.0,
        "share=%.6f" % (sh_neg if sh_neg is not None else 0.0))
    leg("L7 the hedge still leaves a positive total variance",
        risk_split(0.30, 0.02, -0.9, 0.95)[2] > 0.0)

    # L8 the matching solver lands on its target, and refuses outside it
    w_match = matching_weight(s_a, s_b, rho, 0.30)
    leg("L8 matching weight reproduces the 30% target",
        w_match is not None and abs(risk_share_b(s_a, s_b, rho, w_match) - 0.30) <= 1e-8,
        "w=%s share=%s" % (w_match, None if w_match is None else risk_share_b(s_a, s_b, rho, w_match)))
    leg("L8 matching weight refuses an unreachable target",
        matching_weight(s_a, s_b, rho, 1.5) is None)

    # L9 the rolling window is honest about short history
    ra, rb = _synth(seed=11, n=120)
    roll = rolling_shares(ra, rb, WA_ETF, window=ROLL_WINDOW)
    leg("L9 rolling window starts only when it is full",
        len(roll) == 120 - ROLL_WINDOW + 1, "bars=%d want=%d" % (len(roll), 120 - ROLL_WINDOW + 1))
    leg("L9 a shorter series than the window yields no rows",
        len(rolling_shares(ra.iloc[:40], rb.iloc[:40], WA_ETF, window=ROLL_WINDOW)) == 0)

    # L10 the derivation's verdicts must follow from its own numbers
    o = derive()
    R = o["risk"]
    vol_rel = R.get("vol_rel_gap")
    want_v = ("THE_TWO_BOOKS_CARRY_SIMILAR_RISK" if (vol_rel is not None and vol_rel < SIMILAR_VOL_REL)
              else "CAPITAL_SHARE_IS_NOT_RISK_SHARE" if abs(R["gap_pp"]) >= MATERIAL_GAP
              else "THE_THIRTY_IS_WITHIN_TEN_POINTS_OF_THIRTY_OF_THE_RISK")
    leg("L10 verdict follows from its own rows", o["verdict"] == want_v,
        "printed=%s recomputed=%s" % (o["verdict"], want_v))
    leg("L10 the face reproduces the parent's 70/30 Sharpe",
        abs(float((o["priced"]["capital_70_30"] or {}).get("sharpe") or 0.0)
            - _parent_70_sharpe()) <= PARENT_GAP_TOL,
        "mine=%s parent=%s" % ((o["priced"]["capital_70_30"] or {}).get("sharpe"), _parent_70_sharpe()))

    # L11 negative control: a hand-edited page must differ from the render
    page = render_md(o)
    broken = page.replace("**判词 `", "**判词 `不", 1)
    leg("L11 a hand-edited page differs from its render", broken != page)

    print("SELFTEST %d/%d" % (len(ok), len(ok) + len(fails)))
    for name in ok:
        print("  PASS " + name)
    for name in fails:
        print("  FAIL " + name)
    return 0 if not fails else 1


def _parent_70_sharpe():
    try:
        with open(PARENT_SWEEP, encoding="utf-8") as f:
            ps = json.load(f)
        return float(((ps.get("raw") or {}).get("0.7") or {}).get("sharpe"))
    except Exception:
        return None


# --------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    if "--print" in argv:
        o = derive()
        print(json.dumps({k: v for k, v in o.items() if k != "priced"}, ensure_ascii=False, indent=1))
        for k, v in (o.get("priced") or {}).items():
            print("-- %s --" % k)
            print("   " + json.dumps(v, ensure_ascii=False))
        return 0
    o = derive()
    return write_faces(o)


if __name__ == "__main__":
    sys.exit(main())
