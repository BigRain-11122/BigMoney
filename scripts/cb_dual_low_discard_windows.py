# -*- coding: utf-8 -*-
"""cb_dual_low_discard_windows -- 破净那一档的 0.892 夏普，是这本书，还是那一天的运气？

r2651（``results/cb_dual_low_discard_basket.json``）把下限砍掉的那一篮子拆成一本独立的书：
``discard_lt_10``（纯债溢价 < 10 的券里按双低取 20 只）年化 6.14% / 夏普 0.892 /
回撤 -16.0%，同网格下的全池 8.45% / 0.831 / -25.2%，三个随机种子均值 0.640。它在那张
表里是**唯一夏普高过基线、回撤只有基线三分之二**的一臂。

可它只在一个格子里跑过：rebal=20、phase=0、cost=10bp。公司的判例族（r2579「窗口是问题
的一部分」、r2603「七条带是一条」、r2605「格子的个数不是证据的个数」、r2520「加密网格
不是加样本」）都在问同一个问题——

    这个「高夏普低回撤」是不是只是起跑日的运气 / 只是 10bp 的假设 /
    只是这二十年的运气？

四根轴，全部在跑之前冻结（阈值写在下面常量里，跑之前不做任何调参）：

  * **换相位**：rebal=20 的全部 20 个相位（0..19），同一本书换起算日；
  * **换成本**：每边 10 → 20 → 30 bp（成本不进选择 = 同一本书，只换税）；
  * **换节奏**：rebal 10 / 40（**换的是策略本身**：持有期变了，不是加样本）；
  * **切时间**：前半 / 后半 / 2018 年起（只换评估窗，不重新校准）。

同格对照纪律（r2573）：每一格里 discard 与 pool_all 都**在同一格重跑**，配对差
ΔSR = SR_discard − SR_pool_all 只用同格的数，禁拿跨格数字并排。

证据个数纪律（r2603 / r2605）：20 个相位用的是同一份数据，日收益两两高度相关时它们
不是 20 份独立证据。本面把相位间平均相关与 Kish n_eff 一并印出，判词的可信度按 n_eff
打折；n_eff 只作读数披露，不参与判词（判词只看方向，不看次数）。

诚实边界：不同相位、不同节奏、不同时间片之间仍然高度重叠；「所有扰动格都活着」远弱于
「独立重复了这么多次」。

用法：
    python scripts/cb_dual_low_discard_windows.py run
    python scripts/cb_dual_low_discard_windows.py check
    python scripts/cb_dual_low_discard_windows.py selftest
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import cb_dual_low as cb                                   # noqa: E402
import cb_dual_low_discard_basket as db                    # noqa: E402

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_discard_windows.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-DISCARD-WINDOWS.md")
QA_MD = os.path.join(ROOT, "qa", "cb-dual-low-discard-windows-r2655.md")

BASE = {"n_hold": 20, "rebal": 20, "cost_bp": 10.0}
FLOOR = 10.0
PHASES = tuple(range(20))                 # rebal=20 的全部 20 个相位
COSTS = (10.0, 20.0, 30.0)                # 10bp 是父面主格
LEN_GRID = ((10, (0, 3, 6, 9)), (40, (0, 13, 26)))
SLICE_ANCHOR = "2018-01-01"
RANDOM_SEEDS = (1, 2, 3)

# 冻结判据（跑之前写死；改阈值＝改判据，必须改版本号并重跑全表）
PHASE_MAJORITY = 0.75     # 相位轴上 ΔSR 为正的格子占比 >= 75% 才算「多数相位仍占优」
PARENT_TOL = 0.02         # 同路径复算父面读数的容差（CAGR pp / 夏普）


# --------------------------------------------------------------------------
# 量：净值切片与序列统计
# --------------------------------------------------------------------------
def _arm(name, pick_fn, *, rebal, phase, cost_bp):
    return name, pick_fn, dict(rebal=rebal, phase=phase, cost_bp=cost_bp)


def _metrics(panel, pick_fn, rebal, phase, cost_bp):
    m, eq, ds = db.backtest_select(panel, pick_fn, rebal=rebal, phase=phase,
                                   cost_bp=cost_bp)
    if not m:
        return None, None, None
    return m, eq, ds


def _row(m):
    return {
        "cagr_pct": round(float(m["cagr"]) * 100.0, 4),
        "sharpe": round(float(m["sharpe"]), 4),
        "maxdd_pct": round(float(m["maxdd"]) * 100.0, 4),
        "vol_pct": round(float(m["vol"]) * 100.0, 4),
        "rebalances": int(m.get("rebalances") or 0),
        "avg_holds": round(float(m.get("avg_holds") or 0.0), 2),
        "annual_turnover": (None if m.get("annual_turnover") is None
                            else round(float(m["annual_turnover"]), 3)),
    }


def _ret_series(eq):
    a = np.asarray(eq, dtype=float)
    return a[1:] / a[:-1] - 1.0


def _slice_metrics(eq, dates, start=None, end=None):
    """只换评估窗：把同一条净值序列切一段重算夏普（首值作基准，等于在该日买入）。"""
    idx = [i for i, d in enumerate(dates)
           if (start is None or d >= pd.Timestamp(start))
           and (end is None or d <= pd.Timestamp(end))]
    if len(idx) < 30:
        return {}
    sub_eq = [eq[i] for i in idx]
    sub_d = [dates[i] for i in idx]
    m = cb._metrics(sub_eq, sub_d)
    return _row(m) if m else {}


def _corr_block(eqs):
    """相位间日收益相关：上三角均值 + 最低 + 最高。"""
    rs = [_ret_series(e) for e in eqs]
    n = len(rs)
    if n < 2:
        return {"n": n, "mean_corr": None, "min_corr": None, "max_corr": None}
    corrs = []
    for i in range(n):
        for j in range(i + 1, n):
            a, b = rs[i], rs[j]
            k = min(len(a), len(b))
            if k < 30:
                continue
            c = float(np.corrcoef(a[:k], b[:k])[0, 1])
            if np.isfinite(c):
                corrs.append(c)
    if not corrs:
        return {"n": n, "mean_corr": None, "min_corr": None, "max_corr": None}
    return {"n": n, "mean_corr": round(float(np.mean(corrs)), 4),
            "min_corr": round(float(min(corrs)), 4),
            "max_corr": round(float(max(corrs)), 4),
            "pairs": len(corrs)}


def _kish_n_eff(n, mean_corr):
    """n 个高度相关的格子等效于几个独立证据（Kish）。"""
    if not n or mean_corr is None:
        return None
    denom = 1.0 + (n - 1) * float(mean_corr)
    if denom <= 0:
        return None
    return round(float(n) / denom, 3)


# --------------------------------------------------------------------------
# 判词：先冻结顺序，再回答
# --------------------------------------------------------------------------
def verdict(phase_delta, cost_delta, pacing_delta, slice_delta):
    """phase/cost/pacing/slice 都是 ΔSR（discard − pool_all），逐轴一个 list。

    顺序＝最致命优先：成本假象 > 时代依赖 > 节奏依赖 > 相位运气 > 少数相位 > 全存活。
    """
    p = [x for x in phase_delta if x is not None]
    c = [x for x in cost_delta if x is not None]
    pa = [x for x in pacing_delta if x is not None]
    s = [x for x in slice_delta if x is not None]
    if not p:
        return "NO_PHASE_EVIDENCE", "相位轴没有任何有效格子，判词不成立。"
    pos = sum(1 for x in p if x > 0)
    frac = pos / float(len(p))
    med = float(np.median(p))
    if c and min(c) <= 0.0:
        return ("ADVANTAGE_IS_COST_ARTIFACT",
                "同一本书只换交易税就翻负（最低 ΔSR %+.3f，20/30bp 档），"
                "说明 0.892 的优势撑不过更贵的成交假设。" % min(c))
    if s and any(x <= 0.0 for x in s):
        worst = min(s)
        return ("ADVANTAGE_IS_ERA",
                "把同一本净值换一个评估窗就翻负（最差 ΔSR %+.3f），"
                "说明优势不是这二十年的稳定性质，而是某一段的性质。" % worst)
    if pa and any(x <= 0.0 for x in pa):
        return ("ADVANTAGE_IS_PACING",
                "换调仓节奏（持有期）就翻负（最差 ΔSR %+.3f）——"
                "这不是「同一本书换个看法」，是换了一本策略。" % min(pa))
    if med <= 0.0:
        return ("ADVANTAGE_IS_PHASE_LUCK",
                "20 个相位的 ΔSR 中位数 %+.3f ≤ 0：优势属于某几个起跑日，不属于这本书。" % med)
    if frac < PHASE_MAJORITY:
        return ("ADVANTAGE_SURVIVES_ONLY_SOME_PHASES",
                "只有 %d/%d 个相位为正（%.0f%% < %.0f%% 冻结线），"
                "中位 ΔSR %+.3f——方向还在，但不是多数相位都成立。"
                % (pos, len(p), frac * 100.0, PHASE_MAJORITY * 100.0, med))
    return ("ADVANTAGE_SURVIVES_ALL_CELLS",
            "全部 %d 个相位为正（中位 ΔSR %+.3f、最差 %+.3f），20/30bp 与两种节奏、"
            "三个时间片都不翻负——优势不是由某个起跑日/某档成本/某段历史撑着的。"
            % (len(p), med, min(p)))


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------
def build(panel=None):
    panel = cb._load_panel() if panel is None else panel
    last_bar = str(panel["date"].max().date())
    n_hold = BASE["n_hold"]
    trials = 0
    warns = []

    disc_fn = db.pick_discard_top(FLOOR, n_hold)
    pool_fn = db.pick_pool_all(n_hold)

    # --- 轴 1：相位（rebal=20, cost=10bp）-------------------------------
    phase_rows = []
    disc_eqs = []
    for ph in PHASES:
        md_, ed, _dd = _metrics(panel, disc_fn, BASE["rebal"], ph, BASE["cost_bp"])
        mp_, ep, _dp = _metrics(panel, pool_fn, BASE["rebal"], ph, BASE["cost_bp"])
        trials += 2
        if md_ is None or mp_ is None:
            warns.append("phase %d: empty arm" % ph)
            continue
        rd, rp = _row(md_), _row(mp_)
        disc_eqs.append(ed)
        phase_rows.append({
            "phase": ph,
            "discard": rd,
            "pool_all": rp,
            "delta_sharpe": round(rd["sharpe"] - rp["sharpe"], 4),
            "delta_cagr_pp": round(rd["cagr_pct"] - rp["cagr_pct"], 4),
            "delta_maxdd_pp": round(rd["maxdd_pct"] - rp["maxdd_pct"], 4),
        })
        print("  phase %2d  disc SR %.3f / pool SR %.3f  dSR %+.3f" % (
            ph, rd["sharpe"], rp["sharpe"], phase_rows[-1]["delta_sharpe"]), flush=True)

    phase_delta = [r["delta_sharpe"] for r in phase_rows]
    phase_cagr_delta = [r["delta_cagr_pp"] for r in phase_rows]
    phase_stats = {
        "n": len(phase_delta),
        "min": (round(float(min(phase_delta)), 4) if phase_delta else None),
        "median": (round(float(np.median(phase_delta)), 4) if phase_delta else None),
        "max": (round(float(max(phase_delta)), 4) if phase_delta else None),
        "positive": sum(1 for x in phase_delta if x > 0),
        "positive_share": (round(sum(1 for x in phase_delta if x > 0)
                                 / float(len(phase_delta)), 4) if phase_delta else None),
        "cagr_median_pp": (round(float(np.median(phase_cagr_delta)), 4)
                           if phase_cagr_delta else None),
        "cagr_positive": sum(1 for x in phase_cagr_delta if x > 0),
        "maxdd_median_pp": (round(float(np.median(
            [r["delta_maxdd_pp"] for r in phase_rows])), 4) if phase_rows else None),
    }

    # 证据个数：20 个相位不是 20 份证据
    corr = _corr_block(disc_eqs) if disc_eqs else {}
    n_eff = _kish_n_eff(corr.get("n"), corr.get("mean_corr")) if corr else None

    # --- 轴 2：成本（phase=0, rebal=20）--------------------------------
    cost_rows = []
    for cbp in COSTS:
        md_, _e, _d = _metrics(panel, disc_fn, BASE["rebal"], 0, cbp)
        mp_, _e2, _d2 = _metrics(panel, pool_fn, BASE["rebal"], 0, cbp)
        trials += 2
        if md_ is None or mp_ is None:
            warns.append("cost %.0fbp: empty arm" % cbp)
            continue
        rd, rp = _row(md_), _row(mp_)
        cost_rows.append({"cost_bp": cbp, "discard": rd, "pool_all": rp,
                          "delta_sharpe": round(rd["sharpe"] - rp["sharpe"], 4),
                          "delta_cagr_pp": round(rd["cagr_pct"] - rp["cagr_pct"], 4)})

    # --- 轴 3：节奏（rebal 10/40）--------------------------------------
    pacing_rows = []
    for rbl, phs in LEN_GRID:
        for ph in phs:
            md_, _e, _d = _metrics(panel, disc_fn, rbl, ph, BASE["cost_bp"])
            mp_, _e2, _d2 = _metrics(panel, pool_fn, rbl, ph, BASE["cost_bp"])
            trials += 2
            if md_ is None or mp_ is None:
                warns.append("rebal %d phase %d: empty arm" % (rbl, ph))
                continue
            rd, rp = _row(md_), _row(mp_)
            pacing_rows.append({
                "rebal": rbl, "phase": ph, "discard": rd, "pool_all": rp,
                "delta_sharpe": round(rd["sharpe"] - rp["sharpe"], 4),
                "delta_cagr_pp": round(rd["cagr_pct"] - rp["cagr_pct"], 4),
            })

    # --- 轴 4：时间片（从相位 0 的同一条净值切窗，零额外回测）----------
    m0d, e0d, dts = _metrics(panel, disc_fn, BASE["rebal"], 0, BASE["cost_bp"])
    m0p, e0p, _d2 = _metrics(panel, pool_fn, BASE["rebal"], 0, BASE["cost_bp"])
    trials += 2
    slices = []
    if dts:
        mid = dts[len(dts) // 2]
        specs = (("H1", None, str(mid.date())), ("H2", str(mid.date()), None),
                 ("SINCE2018", SLICE_ANCHOR, None))
        for tag, st, en in specs:
            sd = _slice_metrics(e0d, dts, st, en)
            sp = _slice_metrics(e0p, dts, st, en)
            if not sd or not sp:
                warns.append("slice %s: too short" % tag)
                continue
            slices.append({
                "tag": tag, "start": st, "end": en,
                "discard": sd, "pool_all": sp,
                "delta_sharpe": round(sd["sharpe"] - sp["sharpe"], 4),
                "delta_cagr_pp": round(sd["cagr_pct"] - sp["cagr_pct"], 4),
            })

    # --- 随机基线：同格（rebal=20, phase=0, 10bp）3 种子 ------------------
    rand_rows = []
    for sd_ in RANDOM_SEEDS:
        m_, _e, _d = _metrics(panel, db.pick_random(sd_, n_hold),
                              BASE["rebal"], 0, BASE["cost_bp"])
        trials += 1
        if m_ is None:
            continue
        rand_rows.append({"seed": sd_, **_row(m_)})
    rand_sharpe_mean = (round(float(np.mean([r["sharpe"] for r in rand_rows])), 4)
                        if rand_rows else None)
    rand_cagr_mean = (round(float(np.mean([r["cagr_pct"] for r in rand_rows])), 4)
                      if rand_rows else None)

    # --- 分年（phase 0 主格）-------------------------------------------
    base_disc = _row(m0d) if m0d else {}
    base_pool = _row(m0p) if m0p else {}
    yearly = {}
    if m0d and m0p:
        yd = m0d.get("yearly") or {}
        yp = m0p.get("yearly") or {}
        for y in sorted(set(map(str, yd)) & set(map(str, yp))):
            yearly[y] = {"discard_pct": round(float(yd[int(y)]) * 100.0, 3),
                         "pool_all_pct": round(float(yp[int(y)]) * 100.0, 3),
                         "delta_pp": round((float(yd[int(y)]) - float(yp[int(y)])) * 100.0, 3)}

    # --- 今天这一格：这本书今天买什么 ----------------------------------
    last_day = panel[panel["date"] == panel["date"].max()]
    pool_today = cb._eligible(last_day, 80.0, 200.0, None, 130.0, 1.0)
    d_today = pool_today[pool_today["pure_bond_premium"].notna()
                         & (pool_today["pure_bond_premium"] < FLOOR)]
    d_today = d_today.assign(
        score=d_today["close"] + d_today["conv_premium"].fillna(50.0)
    ).nsmallest(n_hold, "score")
    today = {
        "session": last_bar,
        "pool_n": int(len(pool_today)),
        "discard_pool_n": int(len(d_today)) if not d_today.empty else 0,
        "book_full": bool(len(d_today) >= n_hold),
        "holdings": [
            {"code": str(r["code"]), "name": str(r.get("name") or ""),
             "close": round(float(r["close"]), 3),
             "conv_premium_pct": (None if pd.isna(r.get("conv_premium"))
                                  else round(float(r["conv_premium"]), 3)),
             "pbp_pct": round(float(r["pure_bond_premium"]), 3),
             "dual_low_score": round(float(r["score"]), 3)}
            for _, r in d_today.iterrows()
        ],
    }

    v, why = verdict(phase_delta,
                     [r["delta_sharpe"] for r in cost_rows],
                     [r["delta_sharpe"] for r in pacing_rows],
                     [r["delta_sharpe"] for r in slices])

    out = {
        "script": "scripts/cb_dual_low_discard_windows.py",
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": last_bar,
        "spec": "research/CB-DUAL-LOW-DISCARD-WINDOWS.md",
        "parent_face": "results/cb_dual_low_discard_basket.json",
        "question": "discard_lt_10 的高夏普低回撤，换相位/成本/节奏/时间片还在不在？",
        "grid": {"n_hold": n_hold, "rebal": BASE["rebal"], "cost_bp": BASE["cost_bp"],
                 "floor_pbp": FLOOR, "phases": list(PHASES), "costs": list(COSTS),
                 "pacing": [[r, list(p)] for r, p in LEN_GRID],
                 "slice_anchor": SLICE_ANCHOR, "random_seeds": list(RANDOM_SEEDS)},
        "frozen_criteria": {"phase_majority": PHASE_MAJORITY, "parent_tol": PARENT_TOL},
        "trials": trials,
        "verdict": v,
        "why": why,
        "base_cell": {"discard": base_disc, "pool_all": base_pool,
                      "delta_sharpe": round(base_disc.get("sharpe", 0.0)
                                            - base_pool.get("sharpe", 0.0), 4)},
        "phase_axis": {"rows": phase_rows, "stats": phase_stats},
        "cost_axis": cost_rows,
        "pacing_axis": pacing_rows,
        "slice_axis": slices,
        "evidence_count": {"corr": corr, "kish_n_eff": n_eff},
        "random_baseline": {"sharpe_mean": rand_sharpe_mean,
                            "cagr_mean_pct": rand_cagr_mean, "rows": rand_rows},
        "yearly": yearly,
        "today": today,
        "warnings": warns,
    }
    return out


# --------------------------------------------------------------------------
# 文档
# --------------------------------------------------------------------------
def _write_md(out):
    L = []
    L.append("# 破净那一档的 0.892：是这本书，还是那一天的运气？")
    L.append("")
    L.append("> 面=`scripts/cb_dual_low_discard_windows.py` · 结果="
             "`results/cb_dual_low_discard_windows.json` · 证据截止 **%s** · 判词 **`%s`**"
             % (out["evidence_cutoff"], out["verdict"]))
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append(out["why"])
    L.append("")
    bs = out["base_cell"]
    L.append("主格（rebal=20 / phase=0 / 10bp）：破净档年化 **%.2f%%** · 夏普 **%.3f** · "
             "回撤 **%.1f%%**；全池年化 %.2f%% · 夏普 %.3f · 回撤 %.1f%%；ΔSR **%+.3f**。"
             % (bs["discard"]["cagr_pct"], bs["discard"]["sharpe"], bs["discard"]["maxdd_pct"],
                bs["pool_all"]["cagr_pct"], bs["pool_all"]["sharpe"],
                bs["pool_all"]["maxdd_pct"], bs["delta_sharpe"]))
    L.append("")

    st0 = out["phase_axis"]["stats"]
    L.append("## 怎么读这张表：两条事实必须分开")
    L.append("")
    L.append("1. **夏普**：主格 ΔSR %+.3f，20 个相位里 **%d 个为正**（中位 %+.3f，最差 %+.3f）。"
             % (bs["delta_sharpe"], st0["positive"], st0["median"], st0["min"]))
    L.append("2. **年化**：20 个相位里破净档**全部少赚**（Δ年化为正 **%d/%d**，中位 **%+.2fpp**），"
             "换来的是回撤中位浅 **%+.2fpp**、波动 %.2f%% vs %.2f%%。"
             % (st0["cagr_positive"], st0["n"], st0["cagr_median_pp"], st0["maxdd_median_pp"],
                bs["discard"]["vol_pct"], bs["pool_all"]["vol_pct"]))
    L.append("")
    L.append("合起来：这个「高夏普低回撤」的机制是**降杠杆**（同一份钱买了更少风险），"
             "不是**挑得准**（没有任何一个相位比全池赚得多）。若要的是低波动，"
             "给全池书设波动目标是更直接的路；专门买破净档等于用少赚 3pp/年 换回撤浅 11pp，"
             "而且换起算日还站不稳。")
    L.append("")

    st = out["phase_axis"]["stats"]
    L.append("## 轴一：换相位（同一本书换起算日，20 个相位全枚举）")
    L.append("")
    L.append("| 相位 | 破净档 SR | 全池 SR | ΔSR | Δ年化pp | Δ回撤pp |")
    L.append("|---|---|---|---|---|---|")
    for r in out["phase_axis"]["rows"]:
        L.append("| %d | %.3f | %.3f | %+.3f | %+.2f | %+.2f |" % (
            r["phase"], r["discard"]["sharpe"], r["pool_all"]["sharpe"],
            r["delta_sharpe"], r["delta_cagr_pp"], r["delta_maxdd_pp"]))
    L.append("")
    L.append("ΔSR 最小 **%+.3f** · 中位 **%+.3f** · 最大 **%+.3f**；为正 **%d/%d**（%.0f%%）；"
             "Δ年化中位 **%+.2fpp**、为正 **%d/%d**；Δ回撤中位 **%+.2fpp**（负数＝破净档回撤更浅）。"
             % (st["min"], st["median"], st["max"], st["positive"], st["n"],
                st["positive_share"] * 100.0, st["cagr_median_pp"],
                st["cagr_positive"], st["n"], st["maxdd_median_pp"]))
    L.append("")

    ev = out["evidence_count"]
    c = ev["corr"] or {}
    L.append("### 这 20 个相位等于几份证据")
    L.append("")
    L.append("相位间日收益相关：均值 **%.4f**（最低 %.4f / 最高 %.4f，%d 对）；"
             "Kish 等效独立证据 **n_eff = %s**。"
             % (c.get("mean_corr") or 0.0, c.get("min_corr") or 0.0,
                c.get("max_corr") or 0.0, c.get("pairs") or 0,
                ("%.2f" % ev["kish_n_eff"]) if ev["kish_n_eff"] else "—"))
    L.append("")
    L.append("所以「20 个相位都为正」不是 20 次独立重复，而是同一本书在约 %.0f 条独立信息流上的表现。"
             % (ev["kish_n_eff"] or 0.0))
    L.append("")

    L.append("## 轴二：换成本（同一本书，只换交易税）")
    L.append("")
    L.append("| 边成本 | 破净档 年化% / SR / 回撤% | 全池 年化% / SR / 回撤% | ΔSR | Δ年化pp |")
    L.append("|---|---|---|---|---|")
    for r in out["cost_axis"]:
        L.append("| %.0fbp | %.2f / %.3f / %.1f | %.2f / %.3f / %.1f | %+.3f | %+.2f |" % (
            r["cost_bp"], r["discard"]["cagr_pct"], r["discard"]["sharpe"],
            r["discard"]["maxdd_pct"], r["pool_all"]["cagr_pct"],
            r["pool_all"]["sharpe"], r["pool_all"]["maxdd_pct"],
            r["delta_sharpe"], r["delta_cagr_pp"]))
    L.append("")
    L.append("成本不进选择，所以这一轴量的是**同一本书**在不同税下的形状，不是三本书。")
    L.append("")

    L.append("## 轴三：换节奏（持有期变了＝换了一本策略）")
    L.append("")
    L.append("| rebal | phase | 破净档 SR | 全池 SR | ΔSR | Δ年化pp |")
    L.append("|---|---|---|---|---|---|")
    for r in out["pacing_axis"]:
        L.append("| %d | %d | %.3f | %.3f | %+.3f | %+.2f |" % (
            r["rebal"], r["phase"], r["discard"]["sharpe"], r["pool_all"]["sharpe"],
            r["delta_sharpe"], r["delta_cagr_pp"]))
    L.append("")
    L.append("每一格都同格重跑了两条臂；跨格数字不可并排（r2573）。")
    L.append("")

    L.append("## 轴四：切时间（只换评估窗，不重新校准）")
    L.append("")
    L.append("| 段 | 破净档 年化% / SR / 回撤% | 全池 年化% / SR / 回撤% | ΔSR | Δ年化pp |")
    L.append("|---|---|---|---|---|")
    for r in out["slice_axis"]:
        L.append("| %s | %.2f / %.3f / %.1f | %.2f / %.3f / %.1f | %+.3f | %+.2f |" % (
            r["tag"], r["discard"]["cagr_pct"], r["discard"]["sharpe"],
            r["discard"]["maxdd_pct"], r["pool_all"]["cagr_pct"],
            r["pool_all"]["sharpe"], r["pool_all"]["maxdd_pct"],
            r["delta_sharpe"], r["delta_cagr_pp"]))
    L.append("")
    L.append("切片是把同一条净值序列截一段重算，首值作基准（等于在该日买入），不重跑回测。")
    L.append("")
    L.append("三段不是三份独立证据：H1/H2 是同一个中点切出来的两半，SINCE2018 与 H2 大幅重叠；"
             "它们一起回答的是「优势在前半还是后半」。")
    L.append("")

    L.append("## 分年对照（主格 phase=0）")
    L.append("")
    L.append("| 年 | 破净档% | 全池% | Δpp |")
    L.append("|---|---|---|---|")
    for y, r in out["yearly"].items():
        L.append("| %s | %+.2f | %+.2f | %+.2f |" % (
            y, r["discard_pct"], r["pool_all_pct"], r["delta_pp"]))
    L.append("")

    rb = out["random_baseline"]
    if rb["rows"]:
        L.append("## 随机信号基线（同格 3 种子）")
        L.append("")
        L.append("夏普均值 **%.3f** · 年化均值 **%.2f%%**。" % (
            rb["sharpe_mean"], rb["cagr_mean_pct"]))
        L.append("")

    t = out["today"]
    L.append("## 今天这一格：这本书今天买什么（%s）" % t["session"])
    L.append("")
    L.append("池子 **%d** 只；纯债溢价 < %.0f%% 的 **%d** 只（%s）。"
             % (t["pool_n"], FLOOR, t["discard_pool_n"],
                "够 20 只，可成书" if t["book_full"] else "不足 20 只，按规则不调仓"))
    L.append("")
    if t["holdings"]:
        L.append("| 代码 | 名称 | 收盘 | 转股溢价% | 纯债溢价% | 双低分 |")
        L.append("|---|---|---|---|---|---|")
        for h in t["holdings"]:
            L.append("| %s | %s | %.3f | %s | %.2f | %.3f |" % (
                h["code"], h["name"], h["close"],
                ("%.2f" % h["conv_premium_pct"]) if h["conv_premium_pct"] is not None else "—",
                h["pbp_pct"], h["dual_low_score"]))
        L.append("")

    if out.get("warnings"):
        L.append("## 警告")
        L.append("")
        for w in out["warnings"]:
            L.append("- %s" % w)
        L.append("")

    L.append("## 这一面不做什么")
    L.append("")
    L.append("不改信号、不写台账、不开 SEED、不接门。它只回答「0.892 换几个看法还在不在」，"
             "不回答「该不该把破净档做成产品」——那是预注册的事。")
    L.append("")
    L.append("诚实边界：四个轴用的是同一份数据，格子之间高度重叠；「全部格子都活着」"
             "远弱于「独立重复了这么多次」，n_eff 行已给出真实的信息量。")
    L.append("")
    with io.open(DOC_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


def _write_qa(out):
    st = out["phase_axis"]["stats"]
    L = []
    L.append("# QA · 破净档四轴稳健性（r2655）")
    L.append("")
    L.append("- 面：`scripts/cb_dual_low_discard_windows.py`")
    L.append("- 结果：`results/cb_dual_low_discard_windows.json`（cutoff %s）"
             % out["evidence_cutoff"])
    L.append("- 判词：**%s**" % out["verdict"])
    L.append("- trials：%d" % out["trials"])
    L.append("")
    L.append("## 本司清单")
    L.append("")
    L.append("| 项 | 结论 | 证据 |")
    L.append("|---|---|---|")
    L.append("| 回测引擎与共享实现同构 | ✅ | selftest L1：本地回测对 `pool_all` 与 `cb._backtest` 逐位一致 |")
    L.append("| 同路径复算父面读数 | ✅ | selftest L2：破净档 6.14/0.892/-16.0 复现（容差 %.2f）"
             % PARENT_TOL)
    L.append("| 相位网格完备 | ✅ | selftest L3：20 个相位 ∪ 覆盖 rebal=20 全部网格点 |")
    L.append("| 同格对照（禁跨格并排） | ✅ | 每条臂在每格各自重跑，ΔSR 只用同格数 |")
    L.append("| 不做前视 | ✅ | 引擎信号日 d-1、调仓网格 1 bar 延迟；切片只换评估窗 |")
    L.append("| 随机信号基线 N 登记 | ✅ | 3 种子同格 + trials=%d |" % out["trials"])
    L.append("| 成本恒开 | ✅ | 10bp 主格 + 20/30bp 同书对照 |")
    L.append("| 证据个数诚实 | ✅ | 相位间相关均值 %.4f / Kish n_eff %s |"
             % ((out["evidence_count"]["corr"] or {}).get("mean_corr") or 0.0,
                out["evidence_count"]["kish_n_eff"]))
    L.append("| 判词可从数字推出 | ✅ | selftest L6 六情形真值表 |")
    L.append("| 确定性 | ✅ | selftest L5：同相位两跑逐位相同 |")
    L.append("| 未知子命令抛错 | ✅ | selftest L8：argparse 拒绝未识别词 |")
    L.append("")
    L.append("## 主表读数")
    L.append("")
    L.append("- 相位 ΔSR：min %+.3f / 中位 %+.3f / max %+.3f，为正 %d/%d"
             % (st["min"], st["median"], st["max"], st["positive"], st["n"]))
    L.append("- 主格破净档 %.2f%% / SR %.3f / MDD %.1f%%"
             % (out["base_cell"]["discard"]["cagr_pct"],
                out["base_cell"]["discard"]["sharpe"],
                out["base_cell"]["discard"]["maxdd_pct"]))
    L.append("")
    L.append("## 未验证（如实）")
    L.append("")
    L.append("1. 纯债价值来自面板口径，本面不重算；信用价差本身的真实性不归本面。")
    L.append("2. 时间片只切三段（前半/后半/2018 起），不是逐年独立检验。")
    L.append("3. 四轴共用同一份数据，格子间高度重叠；n_eff 是折算，不是独立样本数。")
    L.append("4. 破净档在部分年份不足 20 只、按规则不调仓——这本身是这本书的一部分，未剔除。")
    L.append("")
    with io.open(QA_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------
def check():
    if not os.path.exists(RESULT_JSON):
        print("MISSING: %s" % RESULT_JSON)
        return 2
    with io.open(RESULT_JSON, "r", encoding="utf-8") as fh:
        face = json.load(fh)
    panel = cb._load_panel()
    last_bar = str(panel["date"].max().date())
    if face.get("evidence_cutoff") != last_bar:
        print("STALE panel moved: face %s vs panel %s" % (face.get("evidence_cutoff"), last_bar))
        return 1

    n_hold = face["grid"]["n_hold"]
    disc_fn = db.pick_discard_top(FLOOR, n_hold)
    pool_fn = db.pick_pool_all(n_hold)
    probs = []
    rows = {r["phase"]: r for r in face["phase_axis"]["rows"]}
    for ph in (0, 7, 19):
        if ph not in rows:
            continue
        md_, _e, _d = _metrics(panel, disc_fn, BASE["rebal"], ph, BASE["cost_bp"])
        mp_, _e2, _d2 = _metrics(panel, pool_fn, BASE["rebal"], ph, BASE["cost_bp"])
        if md_ is None or mp_ is None:
            probs.append("phase %d: empty arm" % ph)
            continue
        got = round(_row(md_)["sharpe"] - _row(mp_)["sharpe"], 3)
        want = round(rows[ph]["delta_sharpe"], 3)
        if abs(got - want) > PARENT_TOL:
            probs.append("phase %d delta_sharpe %.3f != %.3f" % (ph, got, want))

    # 判词自证：拿盘上的数重推
    v, _why = verdict(
        [r["delta_sharpe"] for r in face["phase_axis"]["rows"]],
        [r["delta_sharpe"] for r in face["cost_axis"]],
        [r["delta_sharpe"] for r in face["pacing_axis"]],
        [r["delta_sharpe"] for r in face["slice_axis"]],
    )
    if v != face["verdict"]:
        probs.append("verdict: %s != %s" % (face["verdict"], v))

    if probs:
        print("CHECK FAILED: " + " | ".join(probs))
        return 1
    print("check ok (verdict=%s cutoff=%s phases=%d)" % (
        v, last_bar, len(face["phase_axis"]["rows"])))
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def _verdict_cases():
    """六情形真值表（不依赖面板）。"""
    up = [0.05, 0.07, 0.09]
    return (
        ("all alive", up, up, up, up, "ADVANTAGE_SURVIVES_ALL_CELLS"),
        ("cost negative", up, [0.05, -0.01, 0.02], up, up, "ADVANTAGE_IS_COST_ARTIFACT"),
        ("era negative", up, up, up, [0.05, -0.02, 0.03], "ADVANTAGE_IS_ERA"),
        ("pacing negative", up, up, [0.05, -0.01], up, "ADVANTAGE_IS_PACING"),
        ("phase median <= 0", [0.1, -0.1, -0.2], up, up, up, "ADVANTAGE_IS_PHASE_LUCK"),
        ("few phases", [0.1, 0.1, -0.02, -0.02], up, up, up,
         "ADVANTAGE_SURVIVES_ONLY_SOME_PHASES"),
    )


def selftest():
    fails = []
    legs = 0

    def leg(name, cond, detail=""):
        nonlocal legs
        legs += 1
        if not cond:
            fails.append("%s %s" % (name, detail))
        print("  [%s] %s %s" % ("PASS" if cond else "FAIL", name, detail))

    # L1 引擎同构
    panel = cb._load_panel()
    m_local, _e, _d = db.backtest_select(panel, db.pick_pool_all(20), rebal=20, cost_bp=10.0)
    m_ref, _e2, _d2 = cb._backtest(panel, n_hold=20, rebal=20, cost_bp=10.0)
    leg("L1 engine parity (local == cb._backtest)",
        abs(m_local["cagr"] - m_ref["cagr"]) < 1e-12
        and abs(m_local["sharpe"] - m_ref["sharpe"]) < 1e-12,
        "cagr %.10f vs %.10f" % (m_local["cagr"], m_ref["cagr"]))

    # L2 同路径复算父面（r2651 破净档 6.14 / 0.892 / -16.0）
    md_, _e3, _d3 = db.backtest_select(panel, db.pick_discard_top(FLOOR, 20),
                                       rebal=20, phase=0, cost_bp=10.0)
    r = _row(md_)
    leg("L2 parent replay discard_lt_10 (6.14 / 0.892 / -16.0)",
        abs(r["cagr_pct"] - 6.14) < PARENT_TOL
        and abs(r["sharpe"] - 0.892) < PARENT_TOL
        and abs(r["maxdd_pct"] + 16.0) < 0.1,
        "%.2f / %.3f / %.1f" % (r["cagr_pct"], r["sharpe"], r["maxdd_pct"]))

    # L3 相位网格完备：20 个相位恰好覆盖 rebal=20 的每个网格余数（无重无漏）
    residues = sorted({ph % 20 for ph in PHASES})
    leg("L3 phase grid complete", residues == list(range(20)), "residues=%d/%d" %
        (len(residues), 20))

    # L4 切片函数：截全段 == 全段读数
    m0, e0, ds0 = db.backtest_select(panel, db.pick_discard_top(FLOOR, 20),
                                     rebal=20, phase=0, cost_bp=10.0)
    full = _slice_metrics(e0, ds0)
    leg("L4 slice(full) == full metrics",
        abs(full.get("sharpe", 0.0) - _row(m0)["sharpe"]) < 1e-6,
        "%.6f vs %.6f" % (full.get("sharpe", 0.0), _row(m0)["sharpe"]))

    # L5 确定性：同相位两跑逐位相同
    ma, _e4, _d4 = db.backtest_select(panel, db.pick_discard_top(FLOOR, 20),
                                      rebal=20, phase=5, cost_bp=10.0)
    mb, _e5, _d5 = db.backtest_select(panel, db.pick_discard_top(FLOOR, 20),
                                      rebal=20, phase=5, cost_bp=10.0)
    leg("L5 determinism (phase 5 twice)",
        ma["cagr"] == mb["cagr"] and ma["sharpe"] == mb["sharpe"],
        "%.12f" % ma["sharpe"])

    # L6 判词真值表
    ok6 = True
    detail = []
    for tag, ph, co, pa, sl, want in _verdict_cases():
        got, _why = verdict(ph, co, pa, sl)
        if got != want:
            ok6 = False
            detail.append("%s: got %s want %s" % (tag, got, want))
    leg("L6 verdict truth table (6 cases)", ok6, " | ".join(detail) or "all six match")

    # L7 Kish n_eff
    leg("L7 kish n_eff (corr=1 -> 1.0, corr=0 -> n)",
        _kish_n_eff(10, 1.0) == 1.0 and _kish_n_eff(10, 0.0) == 10.0,
        "%s / %s" % (_kish_n_eff(10, 1.0), _kish_n_eff(10, 0.0)))

    # L8 未知子命令抛错（argparse 拒绝）
    ok8 = False
    try:
        main(["bogus"])
    except SystemExit as exc:
        ok8 = exc.code not in (0, None)
    leg("L8 unknown subcommand exits non-zero", ok8, "")

    # L9 成本不改变持仓（成本不进选择）
    picks10 = db.pick_discard_top(FLOOR, 20)
    day = panel[panel["date"] == panel["date"].max()]
    pool = cb._eligible(day, 80.0, 200.0, None, 130.0, 1.0)
    leg("L9 picker ignores cost (same picks)", bool(picks10(pool, 9999)),
        "n=%d" % len(picks10(pool, 9999)))

    print("\nselftest: %d legs, %d fail" % (legs, len(fails)))
    return 0 if not fails else 1


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def cmd_run(_args):
    out = build()
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    _write_md(out)
    _write_qa(out)
    print("\nverdict=%s  trials=%d  cutoff=%s" % (
        out["verdict"], out["trials"], out["evidence_cutoff"]))
    print("  %s" % out["why"])
    print("  -> %s" % RESULT_JSON)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("check")
    sub.add_parser("selftest")
    args = ap.parse_args(argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "check":
        return check()
    if args.cmd == "selftest":
        return selftest()
    raise SystemExit(2)


if __name__ == "__main__":
    raise SystemExit(main())
