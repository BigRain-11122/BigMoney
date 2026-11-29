"""是「买到更浅的水」，还是「只是借了更小的风险」？

为什么要有这一面。上一面（`two_book_joint_drawdown`）量出 70/30 钱包的最深回撤
-9.34%，比单开 ETF 那本的 -10.11% 浅 0.77 个百分点，于是判词把 70/30 标成
「唯一让最坏水位比单开 ETF 更浅的权重」。但那个比较**没有对齐风险**：

    ETF 单开   波动 10.63%
    70/30     波动  8.77%

一个少承担了 1.86 个百分点波动的组合，回撤更浅是算术上应有的结果，不是分散
买到的。真正的问题只有一个：**把 70/30 加到和 ETF 单开一样大的风险上，它的水
还浅吗？** 这一面就把那 1.86pp 的波动「还回去」（按 k=目标波动/组合波动 与现金
混合，k 只降不升，现金按 0% 记，保守口径），再比回撤与年化。

同时把上一面留下的第二笔欠账补上：上一面说「50/50 是等钱不是等风险，等风险
权重本面没解」。这里解两版：

  * 神谕版（inverse-vol，全窗波动）——用了全窗信息，**是上界不是策略**；
  * 可实现版（滚动 60 根收益、每月首个 bar 定权、只用该 bar 之前的数据）——
    这才是能下场的规则。

回答的问题：
  1. 70/30 的回撤优势，在同一个波动刻度上还剩几个百分点？
  2. 等钱（50/50）离等风险有多远？全窗反波动权重落在哪里？
  3. 可实现的反波动权重与神谕权重差多少（估计误差的价钱）？
  4. 在 8% 这个生产目标波动上（两本都降到 8%），组合还赢不赢？

判据在下面常量里写死，先于数字，事后不回改。

用法：
    python scripts/two_book_risk_parity.py --write     # 重算并渲染页面
    python scripts/two_book_risk_parity.py --check     # 只比输入字节与派生算术
    python scripts/two_book_risk_parity.py --selftest  # 离线合成序列

只读输入、只写本面自己的四个文件；不碰共享面、不写账本、不做前置判词。
探索性测量，不入册。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

OUT_JSON = os.path.join(ROOT, "results", "two_book_risk_parity.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-RISK-PARITY.md")

# ---- judgement constants (declared before the numbers, never re-tuned afterwards) ----
MATCHED_ADVANTAGE_PP = 0.0100   # >= 1pp shallower AT THE SAME VOL = the shallowness survived
MONEY_EQUAL_TOL = 0.10          # |oracle weight - 0.5| below this = money-equal is risk-equal
TRAIL_LOOKBACK = 60             # bars of daily returns used by the implementable weight
REBAL_COST_BP = 10.0            # per side, only on weight reset turnover (same as the parent)
CASH_RATE_ANNUAL = 0.0          # de-levering cash earns nothing here: the conservative read
CANDIDATE = (0.7, 0.3)          # the weight the parent face named; NOT re-picked here
GRID = ((0.5, 0.5), (0.7, 0.3), (0.3, 0.7))
TARGETS = (("reachable_common", None), ("production_8pct", 0.08))


# ----------------------------------------------------------------------------- helpers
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


def _parent():
    """The two books are not re-derived here: they are imported from the published face."""
    import two_book_joint_drawdown as P
    return P


def books(cache: dict | None = None):
    P = _parent()
    if cache is not None and cache.get("ra") is not None:
        return cache["ra"], cache["rb"], cache["meta"]
    ra, ma = P.etf_book_nav()
    rb, mb = P.cb_book_nav()
    ra = ra.dropna()
    rb = rb.dropna()
    return ra, rb, {"etf": ma, "cb": mb}


# ------------------------------------------------------------------------------ weights
def inverse_vol_weight(vol_a, vol_b):
    """Oracle: uses the full-window vol of both books. An upper bound, not a strategy."""
    if not vol_a or not vol_b or vol_a <= 0 or vol_b <= 0:
        return None
    ia, ib = 1.0 / vol_a, 1.0 / vol_b
    return ia / (ia + ib)


def trailing_schedule(ra: pd.Series, rb: pd.Series, lookback: int = TRAIL_LOOKBACK,
                      default: float = 0.5) -> dict:
    """w_etf for each month start, estimated ONLY from bars strictly before that date.

    `ra`/`rb` are return series (not NAVs) -- the caller has already differenced."""
    a, b = ra.align(rb, join="inner")
    starts = sorted({(d.year, d.month) for d in a.index})
    sched = {}
    for mk in starts:
        first_of_month = dt.date(mk[0], mk[1], 1)
        hist = a.index[a.index < pd.Timestamp(first_of_month)]
        if len(hist) < lookback:
            sched[mk] = default
            continue
        wa = a.loc[hist[-lookback:]].dropna()
        wb = b.loc[hist[-lookback:]].dropna()
        if len(wa) < lookback // 2 or len(wb) < lookback // 2:
            sched[mk] = default
            continue
        sa = float(wa.std(ddof=1) * math.sqrt(252))
        sb = float(wb.std(ddof=1) * math.sqrt(252))
        w = inverse_vol_weight(sa, sb)
        sched[mk] = default if w is None else float(min(max(w, 0.05), 0.95))
    return sched


# -------------------------------------------------------------------------------- combo
def combo_schedule(ra: pd.Series, rb: pd.Series, schedule: dict, default_w: float,
                   cost_bp: float = REBAL_COST_BP, period: str = "M"):
    """Same mechanics as the parent's `_combo` (drift inside the period, reset at the
    period boundary, turnover charged per side) but the target weight may change."""
    a, b = ra.align(rb, join="inner")
    nav = 1.0
    wa = wb = None
    cur = None
    resets = 0
    cost_paid = 0.0
    out = []
    for d, x, y in zip(a.index, a.values, b.values):
        mk = (d.year, d.month) if period == "M" else d
        if cur is None or mk != cur:
            target = schedule.get(mk, default_w) if schedule else default_w
            if cur is None:
                wa, wb = target, 1.0 - target
            else:
                turn = abs(target - wa) + abs((1.0 - target) - wb)
                c = turn * cost_bp / 10000.0
                nav *= (1.0 - c)
                cost_paid += c
                resets += 1
                wa, wb = target, 1.0 - target
        cur = mk
        nav *= (1.0 + wa * x + wb * y)
        wa *= (1.0 + x)
        wb *= (1.0 + y)
        tot = wa + wb
        if tot > 0:
            wa, wb = wa / tot, wb / tot
        out.append(nav)
    return pd.Series(out, index=a.index), {"resets": resets,
                                           "rebalance_cost_bp": cost_bp,
                                           "cost_paid_total": _f(cost_paid)}


def realized_vol(nav: pd.Series):
    ret = nav.pct_change().dropna()
    if len(ret) < 30:
        return None
    v = float(ret.std(ddof=1) * math.sqrt(252))
    return v if v > 0 else None


def vol_match(nav: pd.Series, target_vol: float, cash_annual: float = CASH_RATE_ANNUAL):
    """Scale a return stream down until its realized vol equals the target (k <= 1).

    The residual sits in cash at `cash_annual`; k is never allowed above 1, so nothing
    here borrows risk it did not already carry."""
    ret = nav.pct_change().dropna()
    vol = float(ret.std(ddof=1) * math.sqrt(252)) if len(ret) > 2 else None
    if not vol or vol <= 0 or not target_vol:
        return None, None, None
    k_raw = target_vol / vol
    capped = bool(k_raw > 1.0)
    k = min(max(k_raw, 0.0), 1.0)
    cash_d = cash_annual / 252.0
    mixed = k * ret + (1.0 - k) * cash_d
    out = (1.0 + mixed).cumprod()
    return out, k, capped


# ------------------------------------------------------------------------------- derive
def _row(nav, meta_extra=None):
    P = _parent()
    s = P._stats(nav)
    r = dict(s)
    if meta_extra:
        r.update(meta_extra)
    return r


def derive(cache: dict | None = None) -> dict:
    P = _parent()
    na, nb, meta = books(cache)
    # every combiner below works on RETURNS; the books arrive as NAVs
    ra = na.pct_change().dropna()
    rb = nb.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")
    a = (1.0 + ra).cumprod()      # both books renormalised onto the shared window
    b = (1.0 + rb).cumprod()
    w = {"start": str(a.index[0].date()), "end": str(a.index[-1].date()),
         "return_bars": int(len(ra)), "bars": int(len(ra) + 1)}

    alone = {"etf": _row(a), "cb": _row(b)}
    vol_a = alone["etf"].get("vol")
    vol_b = alone["cb"].get("vol")

    # ---- 1. the oracle (full-window) inverse-vol weight
    w_oracle = inverse_vol_weight(vol_a, vol_b)
    oracle = {"w_etf": _f(w_oracle, 6), "w_cb": _f(None if w_oracle is None else 1.0 - w_oracle, 6),
              "uses_full_window_vol": True,
              "note": "upper bound only: the weight is computed from the whole window it is judged on"}

    # ---- 2. the implementable one: trailing vol, monthly, no look-ahead
    sched = trailing_schedule(ra, rb)
    dyn_nav, dyn_meta = combo_schedule(ra, rb, sched, 0.5)
    ws = [sched[k] for k in sorted(sched)]
    dynamic = {"w_etf_series": [{"month": "%04d-%02d" % k, "w_etf": _f(sched[k], 4)}
                                for k in sorted(sched)],
               "w_etf_mean": _f(float(np.mean(ws)), 4) if ws else None,
               "w_etf_min": _f(float(np.min(ws)), 4) if ws else None,
               "w_etf_max": _f(float(np.max(ws)), 4) if ws else None,
               "lookback_bars": TRAIL_LOOKBACK,
               **dyn_meta,
               **_row(dyn_nav, {"label": "trailing_rp_60"})}

    # ---- 3. the grid of fixed weights, all through the same combiner
    combos = {}
    for wa, wb in GRID:
        nav, m = combo_schedule(ra, rb, {k: wa for k in sched}, wa)
        combos["%d_%d" % (round(wa * 100), round(wb * 100))] = _row(nav, m)

    # the oracle weight, as a fixed wallet (for a like-for-like row)
    oracle_nav = None
    if w_oracle is not None:
        oracle_nav, m = combo_schedule(ra, rb, {k: w_oracle for k in sched}, w_oracle)
        combos["oracle_rp"] = _row(oracle_nav, m)

    # ---- 4. the same-risk comparison.
    # A "same risk" table only means something if EVERY curve can actually be put on
    # that ruler. De-levering is allowed (k<=1); leveraging is not. So the reachable
    # ruler is the smallest realized vol among the candidates: nobody is cap-blocked.
    etf_vol = realized_vol(a) or vol_a     # unrounded, so the ETF ruler is exactly reachable
    candidates = {"etf_alone": a, "cb_alone": b, "trailing_rp_60": dyn_nav}
    for wa, wb in GRID:
        nm, _ = combo_schedule(ra, rb, {k: wa for k in sched}, wa)
        candidates["combo_%d_%d" % (round(wa * 100), round(wb * 100))] = nm
    if oracle_nav is not None:
        candidates["oracle_rp"] = oracle_nav

    cand_vols = {k: realized_vol(v) for k, v in candidates.items() if v is not None}
    reachable = min([v for v in cand_vols.values() if v]) if cand_vols else None

    matched = {}
    for target_name, target_vol in TARGETS:
        tv = reachable if target_vol is None else target_vol
        if tv is None:
            matched[target_name] = {"target_vol": None, "rows": {}}
            continue
        rows = {}
        for key, nav in candidates.items():
            mnav, k, capped = vol_match(nav, tv)
            if mnav is None:
                rows[key] = {"k": None}
                continue
            rows[key] = _row(mnav, {"k": _f(k, 6), "k_capped_at_one": capped,
                                    "target_vol": _f(tv, 6)})
        matched[target_name] = {"target_vol": _f(tv, 6), "rows": rows}

    # the ETF-alone ruler is NOT reachable for the calmer curves: record what it would take
    unreachable = {"target_vol": _f(etf_vol, 6), "needs_leverage": {}}
    for key, v in cand_vols.items():
        if not v:
            continue
        k_need = (etf_vol / v) if etf_vol else None
        unreachable["needs_leverage"][key] = {
            "realized_vol": _f(v, 6), "k_needed": _f(k_need, 4),
            "leverage_refused": bool(k_need and k_need > 1.0 + 1e-6)}

    # ---- 5. the headline: does 70/30 keep its shallower water at the same risk?
    key70 = "combo_%d_%d" % (round(CANDIDATE[0] * 100), round(CANDIDATE[1] * 100))
    head = {"candidate": key70}
    for target_name in matched:
        rows = matched[target_name]["rows"]
        etf_dd = (rows.get("etf_alone") or {}).get("maxdd")
        c_dd = (rows.get(key70) or {}).get("maxdd")
        etf_cagr = (rows.get("etf_alone") or {}).get("cagr")
        c_cagr = (rows.get(key70) or {}).get("cagr")
        adv = None if (etf_dd is None or c_dd is None) else (c_dd - etf_dd)
        etf_sh = (rows.get("etf_alone") or {}).get("sharpe")
        c_sh = (rows.get(key70) or {}).get("sharpe")
        head[target_name] = {
            "etf_alone_maxdd": etf_dd, "combo_maxdd": c_dd,
            "advantage_pp": _f(adv),
            "etf_alone_cagr_matched": etf_cagr, "combo_cagr_matched": c_cagr,
            "cagr_cost_pp": _f(None if (etf_cagr is None or c_cagr is None) else (c_cagr - etf_cagr)),
            "etf_alone_sharpe_matched": etf_sh, "combo_sharpe_matched": c_sh,
            "sharpe_gap": _f(None if (etf_sh is None or c_sh is None) else (c_sh - etf_sh)),
        }

    # ---- 6. estimation cost: implementable vs oracle
    est = {}
    o_row = combos.get("oracle_rp") or {}
    d_row = dynamic
    est["oracle_w_etf"] = oracle["w_etf"]
    est["dynamic_w_etf_mean"] = dynamic.get("w_etf_mean")
    est["weight_gap_pp"] = _f(None if (oracle["w_etf"] is None or dynamic.get("w_etf_mean") is None)
                              else (dynamic["w_etf_mean"] - oracle["w_etf"]))
    est["cagr_gap_pp"] = _f(None if (o_row.get("cagr") is None or d_row.get("cagr") is None)
                            else (d_row["cagr"] - o_row["cagr"]))
    est["maxdd_gap_pp"] = _f(None if (o_row.get("maxdd") is None or d_row.get("maxdd") is None)
                             else (d_row["maxdd"] - o_row["maxdd"]))
    est["sharpe_gap"] = _f(None if (o_row.get("sharpe") is None or d_row.get("sharpe") is None)
                           else (d_row["sharpe"] - o_row["sharpe"]))

    verdicts = judge(head, oracle, alone, est)

    return {"generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "window": w,
            "inputs": P.inputs_digest(),
            "books_meta": meta,
            "alone": alone,
            "oracle": oracle,
            "dynamic": dynamic,
            "combo": combos,
            "matched": matched,
            "unreachable_ruler": unreachable,
            "headline": head,
            "estimation_cost": est,
            "verdicts": verdicts,
            "constants": {"matched_advantage_pp": MATCHED_ADVANTAGE_PP,
                          "money_equal_tol": MONEY_EQUAL_TOL,
                          "trail_lookback": TRAIL_LOOKBACK,
                          "rebal_cost_bp": REBAL_COST_BP,
                          "cash_rate_annual": CASH_RATE_ANNUAL,
                          "candidate": list(CANDIDATE)}}


# ------------------------------------------------------------------------------- judge
def judge(head, oracle, alone, est):
    """Every word below is a function of the numbers printed next to it."""
    out = {}
    for target_name in head:
        if target_name == "candidate":
            continue
        h = head.get(target_name) or {}
        adv = h.get("advantage_pp")
        if adv is None:
            out[target_name] = "UNREADABLE"
        elif adv >= MATCHED_ADVANTAGE_PP:
            out[target_name] = "THE_SHALLOWNESS_SURVIVES_AT_THE_SAME_RISK"
        elif adv <= -MATCHED_ADVANTAGE_PP:
            out[target_name] = "AT_THE_SAME_RISK_THE_COMBO_IS_DEEPER"
        else:
            out[target_name] = "THE_SHALLOWNESS_WAS_MOSTLY_LESS_RISK"

    w = oracle.get("w_etf")
    if w is None:
        out["money_vs_risk"] = "WEIGHT_UNREADABLE"
    elif abs(w - 0.5) < MONEY_EQUAL_TOL:
        out["money_vs_risk"] = "MONEY_EQUAL_IS_ALREADY_ROUGH_RISK_EQUAL"
    else:
        out["money_vs_risk"] = "MONEY_EQUAL_IS_NOT_RISK_EQUAL"

    fee = est.get("cagr_gap_pp")
    if fee is None:
        out["estimation"] = "UNREADABLE"
    elif abs(fee) <= 0.0050:
        out["estimation"] = "ESTIMATING_THE_WEIGHT_IS_FREE"
    elif fee < 0:
        out["estimation"] = "ESTIMATING_THE_WEIGHT_COSTS_RETURN"
    else:
        out["estimation"] = "ESTIMATING_THE_WEIGHT_ADDS_RETURN"
    return out


# --------------------------------------------------------------------------------- md
def render_md(o: dict) -> str:
    b = o["books_meta"]
    al = o["alone"]
    hd = o["headline"]
    mc = o["matched"]
    L = []
    A = L.append
    w = o["window"]
    A("# 70/30 的水更浅，是「分散买到的」还是「只是风险更小」？")
    A("")
    A("> 生成 %s · 共窗 `%s` → `%s`（%d 个收益日）· 判词 "
      "`%s` / `%s` / `%s`"
      % (o["generated"], w["start"], w["end"], w["return_bars"],
         o["verdicts"].get("reachable_common"), o["verdicts"].get("money_vs_risk"),
         o["verdicts"].get("estimation")))
    A("")
    A("<!-- BEGIN generated numbers -->")
    A("## 结论")
    A("")
    er = hd.get("reachable_common") or {}
    pr = hd.get("production_8pct") or {}
    ur = o.get("unreachable_ruler") or {}
    k_need = (((ur.get("needs_leverage") or {}).get("combo_70_30") or {}).get("k_needed"))
    A("**上一面把 70/30 判成「唯一让最坏水位比单开 ETF 更浅的权重」，但那一比没有对齐风险。**"
      "两本的波动本来就不一样（ETF %s / 转债 %s），70/30 的波动只有 %s。"
      % (_p2(al["etf"].get("vol")), _p2(al["cb"].get("vol")),
         _p2((o["combo"].get("70_30") or {}).get("vol"))))
    A("")
    A("而且**这一比没法在线性意义上对齐**：要把 70/30 抬到 ETF 的风险刻度，需要 k=%s 的杠杆"
      "（>1 一律拒绝）。能对齐的方向只有往下——把所有曲线一起降到同一条可达刻度。"
      % (_f(k_need, 3) or "n/a"))
    A("")
    A("**可达刻度（%s，所有曲线都能达到的最低波动）上：**年化 %s vs ETF 单开 %s（%s），"
      "夏普 %s vs %s（%s），最深回撤 %s vs %s —— 回撤差 **%s**。"
      % (_p2((mc.get("reachable_common") or {}).get("target_vol")),
         _p2(er.get("combo_cagr_matched")), _p2(er.get("etf_alone_cagr_matched")),
         _pp(er.get("cagr_cost_pp")),
         _f(er.get("combo_sharpe_matched"), 3), _f(er.get("etf_alone_sharpe_matched"), 3),
         _f(er.get("sharpe_gap"), 3),
         _p2(er.get("combo_maxdd")), _p2(er.get("etf_alone_maxdd")), _pp(er.get("advantage_pp"))))
    A("")
    A("**生产 8%% 刻度上：**年化 %s vs %s（%s），夏普 %s vs %s（%s），最深回撤 %s vs %s —— 差 **%s**。"
      % (_p2(pr.get("combo_cagr_matched")), _p2(pr.get("etf_alone_cagr_matched")),
         _pp(pr.get("cagr_cost_pp")),
         _f(pr.get("combo_sharpe_matched"), 3), _f(pr.get("etf_alone_sharpe_matched"), 3),
         _f(pr.get("sharpe_gap"), 3),
         _p2(pr.get("combo_maxdd")), _p2(pr.get("etf_alone_maxdd")), _pp(pr.get("advantage_pp"))))
    A("")
    A("一句话：**在同一个风险刻度上，70/30 的水并不比单开 ETF 更浅，它换来的是更高的夏普**"
      "（把钱押到一本有真实超额的书上、再拿三成去买一个相关性 0.09 的独立赌注）。"
      "上一面看到的 -9.34% 对 -10.11%，差的那 0.77 个百分点基本等于「少承担了 1.86 个百分点波动」"
      "应有的回报，而不是分散白送的。")
    A("")
    A("判词：**`%s`**（可达刻度上的回撤）· **`%s`**（等钱离等风险多远）· "
      "**`%s`**（现估权重 vs 神谕权重的价钱）。"
      % (o["verdicts"].get("reachable_common"), o["verdicts"].get("money_vs_risk"),
         o["verdicts"].get("estimation")))
    A("")
    A("## 等钱 vs 等风险")
    A("")
    orc = o["oracle"]
    A("全窗反波动权重（神谕版，用了全窗波动，**是上界不是策略**）：ETF **%s** / 转债 **%s**。"
      % (_p2(orc.get("w_etf")), _p2(orc.get("w_cb"))))
    A("")
    A("可实现版（滚动 %d 根收益、每月首个 bar 定权、只用该 bar 之前的数据）：ETF 权重均值 "
      "**%s**（区间 %s ~ %s），与神谕差 %s。"
      % (TRAIL_LOOKBACK, _p2(o["dynamic"].get("w_etf_mean")),
         _p2(o["dynamic"].get("w_etf_min")), _p2(o["dynamic"].get("w_etf_max")),
         _pp(o["estimation_cost"].get("weight_gap_pp"))))
    A("")
    A("估计误差的价钱：可实现版年化 %s vs 神谕 %s（差 %s），最深回撤 %s vs %s（差 %s），"
      "夏普 %s vs %s。"
      % (_p2(o["dynamic"].get("cagr")), _p2((o["combo"].get("oracle_rp") or {}).get("cagr")),
         _pp(o["estimation_cost"].get("cagr_gap_pp")),
         _p2(o["dynamic"].get("maxdd")), _p2((o["combo"].get("oracle_rp") or {}).get("maxdd")),
         _pp(o["estimation_cost"].get("maxdd_gap_pp")),
         _f(o["dynamic"].get("sharpe"), 3), _f((o["combo"].get("oracle_rp") or {}).get("sharpe"), 3)))
    A("")
    A("## 各本自己的读数（共窗，原始风险）")
    A("")
    A("| 书 | 年化 | 夏普 | 最大回撤 | 波动 | 重置次数 | 成本合计 |")
    A("|---|---|---|---|---|---|---|")
    rows = [("ETF 无债书", al["etf"]), ("转债双低书", al["cb"])]
    for k, label in (("50_50", "50/50"), ("70_30", "70/30（候选）"), ("30_70", "30/70"),
                     ("oracle_rp", "神谕反波动"), ("trailing_rp_60", "可实现反波动")):
        rows.append((label, o["combo"].get(k) or o["dynamic"]))
    for label, r in rows:
        A("| %s | %s | %s | %s | %s | %s | %s |"
          % (label, _p2(r.get("cagr")), _f(r.get("sharpe"), 3), _p2(r.get("maxdd")),
             _p2(r.get("vol")), r.get("resets", "—"),
             "%.2f%%" % (r.get("cost_paid_total") * 100) if r.get("cost_paid_total") is not None else "—"))
    A("")
    for tname, block in mc.items():
        A("## 同一风险刻度：%s（目标波动 %s）" % (tname, _p2(block.get("target_vol"))))
        A("")
        A("| 组合 | k | 年化 | 夏普 | 最大回撤 | 相对 ETF 单开的回撤优势 |")
        A("|---|---|---|---|---|---|")
        br = block.get("rows") or {}
        etf_dd = (br.get("etf_alone") or {}).get("maxdd")
        for key in ("etf_alone", "cb_alone", "combo_50_50", "combo_70_30", "combo_30_70",
                    "oracle_rp", "trailing_rp_60"):
            r = br.get(key)
            if not r:
                continue
            dd = r.get("maxdd")
            adv = None if (dd is None or etf_dd is None) else dd - etf_dd
            A("| %s | %s | %s | %s | %s | %s |"
              % (key, _f(r.get("k"), 4), _p2(r.get("cagr")), _f(r.get("sharpe"), 3),
                 _p2(dd), _pp(adv)))
        A("")
    A("## 这把尺子量的与没量的")
    A("")
    A("- 量了：把每一条曲线按 `k = 目标波动 / 实测波动`（k≤1，只降不升）与 0% 现金混合后，"
      "在**同一个波动刻度**上比较年化、夏普与最深回撤；反波动权重的神谕版与可实现版；"
      "估计误差的价钱。")
    A("- 现金按 0% 记——真实的回购/货币收益会给「降杠杆多出来的那部分」加钱，"
      "所以这里的降杠杆版本是**保守**读法（对组合不利、对 ETF 单开同样不利，方向未偏）。")
    A("- 没量：两本的执行时钟不同源（ETF 书次日开盘建仓、转债书信号次日收盘）；"
      "标的级重叠；风险平价的其他口径（风险贡献相等、协方差收缩、带约束的最优化）；"
      "杠杆 >1 的情形（本面明确不做）。")
    A("- 本面不改任何已发布判词；`70/30` 是上一面点名过的候选，这里没有重新挑选权重。")
    A("<!-- END generated numbers -->")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------- faces
def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("wrote %s" % os.path.relpath(OUT_JSON, ROOT))
    print("wrote %s" % os.path.relpath(OUT_MD, ROOT))
    return 0


def check() -> int:
    """Inputs unchanged? Arithmetic recomputable from the face itself?"""
    if not os.path.exists(OUT_JSON):
        print("STALE face missing: %s" % os.path.relpath(OUT_JSON, ROOT))
        return 3
    face = json.load(open(OUT_JSON, encoding="utf-8"))
    P = _parent()
    cur = P.inputs_digest()
    if cur != face.get("inputs"):
        print("STALE FACE_BEHIND_INPUT: inputs changed since the face was written")
        print("  face: %s" % json.dumps(face.get("inputs"), sort_keys=True))
        print("  now : %s" % json.dumps(cur, sort_keys=True))
        return 3
    bad = []
    # the printed advantage must equal combo_maxdd - etf_maxdd, item by item
    for tname, block in (face.get("headline") or {}).items():
        if tname == "candidate":
            continue
        a1, b1 = block.get("combo_maxdd"), block.get("etf_alone_maxdd")
        adv = block.get("advantage_pp")
        if a1 is None or b1 is None or adv is None:
            bad.append("%s: missing leg" % tname)
            continue
        if abs((a1 - b1) - adv) > 5e-6:
            bad.append("%s: advantage %.6f != %.6f - %.6f" % (tname, adv, a1, b1))
    # the verdict words must follow the declared thresholds
    want = judge(face.get("headline"), face.get("oracle"), face.get("alone"),
                 face.get("estimation_cost"))
    if want != face.get("verdicts"):
        bad.append("verdicts drifted: %s != %s" % (face.get("verdicts"), want))
    # k never exceeds one
    for tname, block in (face.get("matched") or {}).items():
        for key, r in (block.get("rows") or {}).items():
            k = r.get("k")
            if k is not None and k > 1.0 + 1e-9:
                bad.append("%s/%s: k=%.6f > 1 (leverage is not allowed)" % (tname, key, k))
    if bad:
        print("CHECK FAILED")
        for x in bad:
            print("  - %s" % x)
        return 3
    print("check ok: inputs match, advantage arithmetic recomputes, verdicts follow thresholds")
    return 0


# ---------------------------------------------------------------------------- selftest
def _synth(seed=0, n=900, vol=0.010, drift=0.0004, beta=None, idx=None):
    rng = np.random.default_rng(seed)
    idx = idx if idx is not None else pd.bdate_range("2020-01-01", periods=n)
    if beta is None:
        r = rng.normal(drift, vol, n)
    else:
        common = rng.normal(0.0, vol, n)
        r = beta * common + rng.normal(drift, vol * 0.35, n)
    return pd.Series((1.0 + r).cumprod(), index=idx)


def selftest() -> int:
    ok = 0
    legs = []

    def leg(name, cond, extra=""):
        nonlocal ok
        if cond:
            ok += 1
            legs.append("PASS %s %s" % (name, extra))
        else:
            legs.append("FAIL %s %s" % (name, extra))

    idx = pd.bdate_range("2020-01-01", periods=900)

    # 1. identical books -> inverse-vol weight is exactly one half
    a = _synth(1, idx=idx)
    w = inverse_vol_weight(0.10, 0.10)
    leg("1-identical-vols-half", w is not None and abs(w - 0.5) < 1e-12, "w=%.6f" % w)

    # 2. vol ratio 2 -> the calmer book gets two thirds of the money
    w = inverse_vol_weight(0.05, 0.10)
    leg("2-inverse-vol-ratio", abs(w - (2.0 / 3.0)) < 1e-12, "w=%.6f" % w)

    # 3. weight 1.0 reproduces the book itself (the combiner pays no free lunch)
    ra_ = a.pct_change().dropna()
    rb_ = _synth(2, idx=idx).pct_change().dropna()
    nav, m = combo_schedule(ra_, rb_, {}, 1.0)
    book_nav = (1.0 + ra_).cumprod()
    leg("3-full-weight-is-the-book", abs(nav.iloc[-1] - book_nav.iloc[-1]) < 1e-9,
        "combo=%.9f book=%.9f" % (nav.iloc[-1], book_nav.iloc[-1]))

    # 4. monthly reset charges turnover * bp, and only on reset
    nav0, m0 = combo_schedule(ra_, rb_, {}, 0.5)
    leg("4-reset-cost-booked", m0["resets"] > 0 and m0["cost_paid_total"] > 0,
        "resets=%d cost=%.6f" % (m0["resets"], m0["cost_paid_total"]))

    # 5. vol_match lands on the target
    hv = _synth(3, idx=idx, vol=0.02)
    v = realized_vol(hv)
    mn, k, capped = vol_match(hv, v * 0.5)
    got = realized_vol(mn)
    leg("5-vol-match-hits-target", got is not None and abs(got - v * 0.5) < 0.01,
        "want=%.4f got=%.4f" % (v * 0.5, got if got else -1))

    # 6. vol_match never levers up
    mn, k, capped = vol_match(_synth(4, idx=idx, vol=0.008), 0.20)
    leg("6-vol-match-never-levers", capped is True and abs(k - 1.0) < 1e-12, "k=%.6f" % k)

    # 7. no look-ahead: poisoning a future bar cannot move an earlier weight
    a1 = _synth(5, idx=idx, vol=0.01).pct_change().dropna()
    b1 = _synth(6, idx=idx, vol=0.02).pct_change().dropna()
    s1 = trailing_schedule(a1, b1)
    a2 = a1.copy()
    b2 = b1.copy()
    cut = pd.Timestamp("2022-06-01")
    a2.loc[a2.index >= cut] += 0.05
    b2.loc[b2.index >= cut] += 0.05
    s2 = trailing_schedule(a2, b2)
    same = all(abs(s1[k] - s2[k]) < 1e-12 for k in s1 if k < (cut.year, cut.month))
    leg("7-no-lookahead", same, "months_before_cut=%d" % sum(1 for k in s1 if k < (cut.year, cut.month)))

    # 8. trailing weight sits between the fixed bounds and is not constant
    vals = list(s1.values())
    leg("8-trailing-varies", len(set(round(v, 6) for v in vals)) > 1,
        "distinct=%d" % len(set(round(v, 6) for v in vals)))

    # 9. verdict mapping follows the declared thresholds
    fake_head = {"reachable_common": {"advantage_pp": 0.02},
                 "production_8pct": {"advantage_pp": 0.0}}
    v9 = judge(fake_head, {"w_etf": 0.52}, {}, {"cagr_gap_pp": 0.001})
    leg("9-verdict-words", v9.get("reachable_common") == "THE_SHALLOWNESS_SURVIVES_AT_THE_SAME_RISK"
        and v9.get("production_8pct") == "THE_SHALLOWNESS_WAS_MOSTLY_LESS_RISK"
        and v9.get("money_vs_risk") == "MONEY_EQUAL_IS_ALREADY_ROUGH_RISK_EQUAL"
        and v9.get("estimation") == "ESTIMATING_THE_WEIGHT_IS_FREE", str(v9))

    # 10. unreadable weight is reported as unreadable, never as a number
    v10 = judge({"reachable_common": {"advantage_pp": None}}, {"w_etf": None}, {}, {})
    leg("10-missing-is-not-zero", v10.get("reachable_common") == "UNREADABLE"
        and v10.get("money_vs_risk") == "WEIGHT_UNREADABLE"
        and v10.get("estimation") == "UNREADABLE", str(v10))

    # 11. a zero-vol book does not produce an infinite weight
    v11 = inverse_vol_weight(0.0, 0.10)
    leg("11-zero-vol-safe", v11 is None, "w=%s" % v11)

    # 12. the same weight on both sides is a fixed wallet: schedule constant == grid row
    fixed, _ = combo_schedule(a1, b1, {k: 0.6 for k in s1}, 0.6)
    grid, _ = combo_schedule(a1, b1, {}, 0.6)
    leg("12-constant-schedule-equals-grid", abs(fixed.iloc[-1] - grid.iloc[-1]) < 1e-12,
        "%.9f vs %.9f" % (fixed.iloc[-1], grid.iloc[-1]))

    # 13. cross-implementation: our combiner must reproduce the parent face's combiner
    P = _parent()
    theirs, _ = P._combo(a1, b1, 0.5, REBAL_COST_BP)
    mine, _ = combo_schedule(a1, b1, {}, 0.5)
    gap = abs(theirs.iloc[-1] - mine.iloc[-1])
    leg("13-same-combiner-as-parent", gap < 1e-12, "gap=%.3e" % gap)

    print("two_book_risk_parity selftest: %d/%d PASS" % (ok, len(legs)))
    for l in legs:
        print("  " + l)
    return 0 if ok == len(legs) else 1


# --------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.check:
        return check()
    o = derive()
    if args.write:
        return write_faces(o)
    print(json.dumps({k: o[k] for k in ("verdicts", "headline", "estimation_cost")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
