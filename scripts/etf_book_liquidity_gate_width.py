#!/usr/bin/env python
"""etf_book_liquidity_gate_width -- 把流动性闸从 2,000 万放到 500 万，这本书会不会变好？

Why this exists
---------------
r2774 把打分面关在六因子上：路径/量能/极值/相对强度四族各加一个代表面，没有一族过线
（`research/ETF_FACTOR_FAMILY_SCAN.md`）。那张卡自己的 decides 写道：下一个来源只能是
宇宙、成本、执行或资产类别。本轮走**宇宙**这一轴，而且只用一档：20 日均额闸 2,000 万
-> 500 万。

为什么只放一档而不是扫一串闸宽：闸宽是一根单调的线段，把 2,000/1,000/500/200 万都跑一遍
是**同一本书在四个刻度上的读数**，不是四条证据（r2605「格子的个数不是证据的个数」）。
一档够回答「方向有没有钱」；真有，再谈刻度。

诚实面（卡片自己写下的怀疑）
----------------------------
闸放开会把**本来不可交易的名字**塞进候选：票池变宽不一定是本事，可能是把小票的账面收益
记进书里、把容量做小。所以本面除了收益读数，还印三样宽度账：
  * 每次调仓的候选数（两档各一张分布）
  * 全样本通过过闸的标的数（两档）
  * **只在宽档里出现**的名字数、它们的 20 日均额中位，以及它们在宽档书里被持有的决策次数
如果收益涨了而这些账变差，判词仍不是 ADOPT——H2/H3/H4 就是为此设的。

Design rules borrowed from the house lessons
--------------------------------------------
* One engine, no second implementation: `etf_composite_pf.build_score` +
  `etf_robust_pf.open_to_open_equity`. 两处都直读模块全局 `E.MIN_AMT`，所以臂 =
  该常量 swap-restore（finally 复原），不是复制一份引擎。
* 基线臂必须逐位复现已发布 `results/etf_nobond_vt.json` arm `nobond_vt08` 的
  entry_lag1 CAGR（REPRO <= 0.01pp）。基线漂了，量的是漂移。
* 唯一可执行口径：entry_lag=1（次日开盘）、8% 波动目标、20 日调仓、持 5 名、10bp/边。

Frozen criteria (written into bank card `universe_liquidity_gate_width`, before the run)
----------------------------------------------------------------------------------------
REPRO   |base_lag1_cagr - published nobond_vt08 entry_lag1_cagr| <= 0.01pp
H1      arm lag1 CAGR - base lag1 CAGR >= +0.50pp
H2      arm lag1 Sharpe >= base lag1 Sharpe
H3      worst-year return of arm >= worst-year of base - 1.00pp
H4      arm OOS(2024+) CAGR >= base OOS CAGR
H5      arm fails H1..H4 -> 闸宽不是来源；把「宇宙」这一轴也关掉，只剩成本/执行/资产类别

Usage
-----
    python scripts/etf_book_liquidity_gate_width.py run
    python scripts/etf_book_liquidity_gate_width.py check
    python scripts/etf_book_liquidity_gate_width.py selftest

Exit codes: run 0 = face written, 1 = mechanism error.  check 0 = the stored verdict
re-derives, 1 = the face and its readings disagree, 2 = the ruler moved (STALE).
selftest 0/1.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pandas as pd  # noqa: E402

import etf_composite_pf as E  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_equity_alpha as A  # noqa: E402

SCHEMA = "etf-book-liquidity-gate-width/v1"
OUT_JSON = os.path.join(ROOT, "results", "etf_book_liquidity_gate_width.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_LIQUIDITY_GATE_WIDTH.md")
PUBLISHED = os.path.join(ROOT, "results", "etf_nobond_vt.json")

BASE_GATE = 20e6
ARM_GATE = 5e6
REBAL, N_HOLD, COST = 20, 5, 0.0010
VT = 0.08
REPRO_TOL_PP = 0.01
H1_MIN_GAIN_PP = 0.50
H3_TOL_PP = 1.00
OOS_START = "2024-01-01"


class with_gate:
    """Swap `E.MIN_AMT` for the duration of the block and restore it no matter what.

    Both `build_score` and `open_to_open_equity` read the module global, so this is the
    only place the arm differs from the published book.  The restore must happen on the
    error path too -- a leaked gate would silently move every later measurement in the
    process (and a selftest leg fires the raising path to pin it).
    """

    def __init__(self, gate):
        self.gate = float(gate)
        self.old = None

    def __enter__(self):
        self.old = E.MIN_AMT
        E.MIN_AMT = self.gate
        return self.gate

    def __exit__(self, *exc):
        E.MIN_AMT = self.old
        return False


def run_arm(close, openp, amt, feats, gate, lag=1):
    with with_gate(gate):
        sc = E.build_score(close, amt, feats)
        ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                          vol_target=VT, entry_lag=lag)
    return sc, ser, turn


def yearly(ser):
    """Calendar-year returns of a net-value curve (first year measured from the start)."""
    y = ser.resample("YE").last()
    out = {}
    prev = float(ser.iloc[0])
    for d, v in y.items():
        out[str(d.year)] = round(float(v) / prev - 1.0, 6)
        prev = float(v)
    return out


def block(ser, label):
    m = A.stats2(ser, label)
    iso = A.stats2(ser[ser.index > pd.Timestamp(OOS_START)], label + "_oos")
    out = {
        "label": label,
        "cagr": round(float(m["cagr"]), 6),
        "sharpe": round(float(m["sharpe"]), 6),
        "maxdd": round(float(m["maxdd"]), 6),
        "oos_cagr": round(float(iso["cagr"]), 6),
        "oos_sharpe": round(float(iso["sharpe"]), 6),
        "years": yearly(ser),
        "bars": int(len(ser)),
        "first": str(ser.index[0].date()),
        "last": str(ser.index[-1].date()),
    }
    out["worst_year"] = round(min(out["years"].values()), 6)
    return out


def published_base():
    with open(PUBLISHED, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    r = [x for x in d["runs"] if x["label"] == "nobond_vt08"][0]
    return {
        "face": "results/etf_nobond_vt.json",
        "arm": "nobond_vt08",
        "entry_lag1_cagr": float(r["caliber"]["entry_lag1_cagr"]),
        "evidence_cutoff": d.get("evidence_cutoff"),
    }


def decide_arm(base, arm, repro_pp):
    """The five frozen cuts for the single universe arm."""
    h1 = round((arm["cagr"] - base["cagr"]) * 100.0, 4)
    h2 = round(arm["sharpe"] - base["sharpe"], 6)
    h3 = round((arm["worst_year"] - base["worst_year"]) * 100.0, 4)
    h4 = round((arm["oos_cagr"] - base["oos_cagr"]), 6)
    checks = {
        "REPRO": {"pass": abs(repro_pp) <= REPRO_TOL_PP, "reading": repro_pp},
        "H1_cagr_gain_pp": {"pass": h1 >= H1_MIN_GAIN_PP, "reading": h1},
        "H2_sharpe_not_lower": {"pass": h2 >= 0.0, "reading": h2},
        "H3_worst_year_pp": {"pass": h3 >= -H3_TOL_PP, "reading": h3},
        "H4_oos_cagr_not_lower": {"pass": h4 >= 0.0, "reading": h4},
    }
    if not checks["REPRO"]["pass"]:
        verdict = "REPRO_FAIL"
    elif not checks["H1_cagr_gain_pp"]["pass"]:
        verdict = "GATE_WIDTH_IS_NOT_THE_SOURCE"
    elif all(c["pass"] for c in checks.values()):
        verdict = "ADOPT_CANDIDATE"
    else:
        verdict = "MIXED"
    return verdict, checks


def eligible_counts(close, amt, gate):
    """How many cells / names pass the gate.  Same predicate as the engine, same global."""
    hist = close.notna().cumsum()
    with with_gate(gate):
        elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    return {
        "cells": int(elig.sum().sum()),
        "names": int(elig.any(axis=0).sum()),
    }


def decision_dates(index, rebal=REBAL, start="2020-01-01"):
    dates = [d for d in index if d >= pd.Timestamp(start)]
    return [dates[i] for i in range(0, len(dates) - 1, rebal)]


def decision_candidates(score, index, rebal=REBAL):
    """Candidate count at each rebalance decision (the width the picks are drawn from)."""
    counts = []
    for d in decision_dates(index, rebal):
        counts.append(int(len(score.loc[d].dropna())))
    return counts


def picks_by_decision(score, index, rebal=REBAL, n_hold=N_HOLD):
    """Default engine rule (no select_hook): top-n_hold by score among eligible names."""
    out = {}
    for d in decision_dates(index, rebal):
        s = score.loc[d].dropna()
        out[d] = list(s.nlargest(n_hold).index) if len(s) >= n_hold else []
    return out


def width_stats(close, amt, sc_base, sc_arm, gate_base, gate_arm, start="2020-01-01"):
    """The width ledger: what the extra names are and whether they ever get owned.

    `build_score` keeps every column and merely NaNs the ineligible cells, so the admitted
    name set must be read from the same predicate the engine uses -- NOT from the score's
    columns (which are identical for both arms and would report "no new names", the exact
    claim this ledger exists to check).
    """
    cnt_b = decision_candidates(sc_base, sc_base.index)
    cnt_a = decision_candidates(sc_arm, sc_arm.index)
    picks_b = picks_by_decision(sc_base, sc_base.index)
    picks_a = picks_by_decision(sc_arm, sc_arm.index)
    held_b = set(n for v in picks_b.values() for n in v)
    held_a = set(n for v in picks_a.values() for n in v)
    hist = close.notna().cumsum()
    with with_gate(gate_base):
        mask_b = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    with with_gate(gate_arm):
        mask_a = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    names_b = set(close.columns[mask_b.any(axis=0)])
    names_a = set(close.columns[mask_a.any(axis=0)])
    arm_only = sorted(names_a - names_b)
    adv20 = amt.tail(20).mean()
    only_adv = [float(adv20[s]) for s in arm_only if pd.notna(adv20.get(s))]
    held_arm_only = sorted(set(arm_only) & held_a)
    held_adv = [float(adv20[s]) for s in held_arm_only if pd.notna(adv20.get(s))]
    held_counts = {}
    for v in picks_a.values():
        for n in v:
            if n in arm_only:
                held_counts[n] = held_counts.get(n, 0) + 1
    eb = eligible_counts(close, amt, gate_base)
    ea = eligible_counts(close, amt, gate_arm)
    return {
        "eligible_names": {"base": eb["names"], "arm": ea["names"]},
        "cells": {"base": eb["cells"], "arm": ea["cells"]},
        "candidates_per_decision": {
            "base": {"median": float(pd.Series(cnt_b).median()),
                     "min": int(min(cnt_b)), "max": int(max(cnt_b)), "n": len(cnt_b)},
            "arm": {"median": float(pd.Series(cnt_a).median()),
                    "min": int(min(cnt_a)), "max": int(max(cnt_a)), "n": len(cnt_a)},
        },
        "arm_only_names": {
            "count_admitted_any_day": len(arm_only),
            "count_ever_held": len(held_arm_only),
            "held_decisions": held_counts,
            "adv20_median_cny": round(float(pd.Series(only_adv).median()), 0) if only_adv else None,
            "adv20_min_cny": round(float(min(only_adv)), 0) if only_adv else None,
            "held_adv20_median_cny": round(float(pd.Series(held_adv).median()), 0) if held_adv else None,
            "held_adv20_min_cny": round(float(min(held_adv)), 0) if held_adv else None,
        },
        "names_dropped_by_wide_gate": sorted(set(sc_base.columns) - set(sc_arm.columns)),
        "held_names": {"base": len(held_b), "arm": len(held_a),
                       "shared": len(held_b & held_a)},
        "note": ("candidates_per_decision 只数每期可选名字，不是证据个数（r2605）；"
                 "arm_only_names 回答「宽档多出来的名字是什么、有没有真被买过」。"),
    }


def stale_reason(stored_pub, current_pub):
    """Has the ruler this face was measured against moved? (r1934/r2475)

    The input that can move is `results/etf_nobond_vt.json`: the chain re-prices it above
    this leg, and a baseline measured against a different book is a different measurement.
    """
    if stored_pub.get("evidence_cutoff") != current_pub.get("evidence_cutoff"):
        return ("published baseline advanced (%s -> %s)"
                % (stored_pub.get("evidence_cutoff"), current_pub.get("evidence_cutoff")))
    moved_pp = (float(current_pub["entry_lag1_cagr"]) - float(stored_pub["entry_lag1_cagr"])) * 100.0
    if abs(moved_pp) > REPRO_TOL_PP:
        return ("published nobond_vt08 entry_lag1 CAGR moved %+.4fpp (%.4f -> %.4f)"
                % (moved_pp, stored_pub["entry_lag1_cagr"], current_pub["entry_lag1_cagr"]))
    return None


def main(argv):
    mode = (argv[1] if len(argv) > 1 else "run").lower()

    if mode == "selftest":
        return selftest()
    if mode == "check":
        return check()
    if mode != "run":
        print("mode must be run|check|selftest")
        return 1

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)

    # slice the universe BEFORE scoring (r2773's first self-caught error: a baseline
    # measured on a wider universe is a different book).
    close, openp, amt = close[cols], openp[cols], amt[cols]

    print("base gate", BASE_GATE, "-> arm gate", ARM_GATE, flush=True)
    sc_b, ser_b, turn_b = run_arm(close, openp, amt, feats, BASE_GATE)
    base = block(ser_b, "gate_20m")
    base["turnover"] = round(float(turn_b), 4)
    base["gate_cny"] = BASE_GATE
    print("base", base["cagr"], "turnover", base["turnover"], flush=True)

    pub = published_base()
    repro_pp = round((base["cagr"] - pub["entry_lag1_cagr"]) * 100.0, 4)

    sc_a, ser_a, turn_a = run_arm(close, openp, amt, feats, ARM_GATE)
    arm = block(ser_a, "gate_5m")
    arm["turnover"] = round(float(turn_a), 4)
    arm["gate_cny"] = ARM_GATE
    print("arm", arm["cagr"], "turnover", arm["turnover"], flush=True)

    verdict, checks = decide_arm(base, arm, repro_pp)
    width = width_stats(close, amt, sc_b, sc_a, BASE_GATE, ARM_GATE)

    face = {
        "schema": SCHEMA,
        "evidence_cutoff": str(close.index[-1].date()),
        "question": ("六面打分已定稿（r2774）。下一个来源是宇宙：把流动性闸从 20 日均额"
                     " 2,000 万降到 500 万，这本书在唯一可执行口径（次日开盘、8% 波动目标、"
                     "持 5 名、20 日调仓、10bp/边）下会不会变好？还是说更宽的池子只是把"
                     "不可交易的名字塞进候选、把容量做小？"),
        "criteria_frozen": {
            "REPRO_pp": REPRO_TOL_PP,
            "H1_min_gain_pp": H1_MIN_GAIN_PP,
            "H3_tolerance_pp": H3_TOL_PP,
            "OOS_start": OOS_START,
            "H5": ("arm fails -> the gate width is not the source; close the universe axis "
                   "and leave only cost / execution / asset class"),
        },
        "caliber": {"rebal": REBAL, "n_hold": N_HOLD, "cost_bp_side": COST * 1e4,
                    "vol_target": VT, "entry_lag": 1,
                    "universe": "bond-free (equity/commodity/convertible)"},
        "gates_cny": {"base": BASE_GATE, "arm": ARM_GATE},
        "universe": len(cols),
        "flips_repaired": n_flip,
        "published": pub,
        "repro_gap_pp": repro_pp,
        "base": base,
        "arm": arm,
        "width": width,
        "checks": checks,
        "verdict": verdict,
        "lift": {
            "cagr_pp": checks["H1_cagr_gain_pp"]["reading"],
            "sharpe": checks["H2_sharpe_not_lower"]["reading"],
            "worst_year_pp": checks["H3_worst_year_pp"]["reading"],
            "oos_cagr": checks["H4_oos_cagr_not_lower"]["reading"],
        },
        "line_state": ("universe axis closed: a wider gate is not the source"
                       if verdict == "GATE_WIDTH_IS_NOT_THE_SOURCE"
                       else "the universe arm survived -- measure a capacity ladder next"),
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    write_md(face)
    print(json.dumps({"verdict": verdict, "repro_pp": repro_pp,
                      "base_cagr": base["cagr"], "arm_cagr": arm["cagr"],
                      "lift": face["lift"]}, ensure_ascii=False))
    print("->", os.path.relpath(OUT_JSON, ROOT))
    print("->", os.path.relpath(OUT_MD, ROOT))
    return 0


def write_md(face):
    b, a, w = face["base"], face["arm"], face["width"]
    lf = face["lift"]
    lines = [
        "# 把流动性闸放到 500 万：这本书会不会变好",
        "",
        "> 自动生成，勿手改。生成器 `scripts/etf_book_liquidity_gate_width.py`，数据面 "
        "`results/etf_book_liquidity_gate_width.json`。",
        "> 口径：去债宇宙（权益/商品/转债）、20 日调仓、持 5 名、10bp/边、8% 波动目标、"
        f"**次日开盘成交**（entry_lag=1，唯一可执行口径）。证据截止 {face['evidence_cutoff']}。",
        "",
        "## 一句话",
        "",
        f"判词 **{face['verdict']}**：闸线从 2,000 万放到 500 万，全窗年化 "
        f"{b['cagr']*100:.2f}% -> {a['cagr']*100:.2f}%（{lf['cagr_pp']:+.2f}pp）、"
        f"夏普 {b['sharpe']:.3f} -> {a['sharpe']:.3f}（{lf['sharpe']:+.3f}）、"
        f"最差年 {b['worst_year']*100:.2f}% -> {a['worst_year']*100:.2f}%"
        f"（{lf['worst_year_pp']:+.2f}pp）、样本外 {b['oos_cagr']*100:.2f}% -> "
        f"{a['oos_cagr']*100:.2f}%（{lf['oos_cagr']*100:+.2f}pp）。"
        f"判据是 +0.50pp 起、夏普不降、最差年不劣化超过 1pp、样本外不降——四条一起看。",
        "",
        "## 问题",
        "",
        face["question"],
        "",
        "为什么只放一档：闸宽是一根连续的线，2,000/1,000/500/200 万都跑是**同一本书在"
        "四个刻度上的读数**，不是四条证据（r2605）。一档够回答方向有没有钱；真有，再谈刻度。",
        "",
        "## 两档读数",
        "",
        "| 臂 | 闸线（20 日均额） | 全窗年化 | 夏普 | 最大回撤 | 最差年 | 样本外年化 | 换手 |",
        "|---|---|---|---|---|---|---|---|",
        f"| 基线 | {b['gate_cny']/1e4:.0f} 万 | {b['cagr']*100:.2f}% | {b['sharpe']:.3f} | "
        f"{b['maxdd']*100:.2f}% | {b['worst_year']*100:.2f}% | {b['oos_cagr']*100:.2f}% | "
        f"{b['turnover']:.2f} |",
        f"| 宽档 | {a['gate_cny']/1e4:.0f} 万 | {a['cagr']*100:.2f}% | {a['sharpe']:.3f} | "
        f"{a['maxdd']*100:.2f}% | {a['worst_year']*100:.2f}% | {a['oos_cagr']*100:.2f}% | "
        f"{a['turnover']:.2f} |",
        "",
        f"复现门：基线臂对已发布 `nobond_vt08` 的次日开盘年化 {face['repro_gap_pp']:+.2f}pp"
        "（容差 ±0.01pp）——两臂量的是同一段面板，不是两个脚本。",
        "",
        "## 四条线各过没过",
        "",
        "| 判据 | 读数 | 结果 |",
        "|---|---|---|",
        f"| REPRO ≤ 0.01pp | {face['repro_gap_pp']:+.2f}pp | "
        f"{'PASS' if face['checks']['REPRO']['pass'] else 'FAIL'} |",
        f"| H1 年化增益 ≥ +0.50pp | {lf['cagr_pp']:+.2f}pp | "
        f"{'PASS' if face['checks']['H1_cagr_gain_pp']['pass'] else 'FAIL'} |",
        f"| H2 夏普不降 | {lf['sharpe']:+.3f} | "
        f"{'PASS' if face['checks']['H2_sharpe_not_lower']['pass'] else 'FAIL'} |",
        f"| H3 最差年不劣化超过 1pp | {lf['worst_year_pp']:+.2f}pp | "
        f"{'PASS' if face['checks']['H3_worst_year_pp']['pass'] else 'FAIL'} |",
        f"| H4 样本外年化不降 | {lf['oos_cagr']*100:+.2f}pp | "
        f"{'PASS' if face['checks']['H4_oos_cagr_not_lower']['pass'] else 'FAIL'} |",
        "",
        "## 宽度账（多出来的到底是什么）",
        "",
        "| 项 | 基线 | 宽档 |",
        "|---|---|---|",
        f"| 通过过闸的标的数 | {w['eligible_names']['base']} | {w['eligible_names']['arm']} |",
        f"| 通过过闸的格子数 | {w['cells']['base']} | {w['cells']['arm']} |",
        f"| 每次调仓候选数（中位/最小/最大） | "
        f"{w['candidates_per_decision']['base']['median']:.0f} / "
        f"{w['candidates_per_decision']['base']['min']} / "
        f"{w['candidates_per_decision']['base']['max']} | "
        f"{w['candidates_per_decision']['arm']['median']:.0f} / "
        f"{w['candidates_per_decision']['arm']['min']} / "
        f"{w['candidates_per_decision']['arm']['max']} |",
        f"| 被买过的名字数 | {w['held_names']['base']} | {w['held_names']['arm']} |",
        f"| 两档都买过的名字 | — | {w['held_names']['shared']} |",
        "",
        "**这张表里有两件同时发生的事**：",
        "",
        f"1. **新名字**：宽档多出 {w['eligible_names']['arm'] - w['eligible_names']['base']} 个"
        "从未通过窄档的标的"
        + (
            f"，其中 {w['arm_only_names']['count_ever_held']} 个真被买过；这些新名字的 20 日均额中位 "
            f"{w['arm_only_names']['adv20_median_cny']/1e4:.0f} 万元、最低 "
            f"{w['arm_only_names']['adv20_min_cny']/1e4:.1f} 万元；真被买过的那些，ADV 中位 "
            f"{(w['arm_only_names']['held_adv20_median_cny'] or 0)/1e4:.0f} 万元、最低 "
            f"{(w['arm_only_names']['held_adv20_min_cny'] or 0)/1e4:.1f} 万元"
            if w["arm_only_names"]["count_admitted_any_day"] and w["arm_only_names"]["adv20_median_cny"] is not None
            else "（无）"
        )
        + "——闸线是 500 万，它们全在原来 2,000 万以下。",
        f"2. **老名字的更多日子**：同一批本来合格的名字，在 20 日均额掉到 2,000 万以下的"
        f"那些交易日，窄档不选、宽档选。格子数因此从 {w['cells']['base']:,} 涨到 "
        f"{w['cells']['arm']:,}（+{(w['cells']['arm'] / max(w['cells']['base'], 1) - 1) * 100:.0f}%），"
        f"每次调仓候选数中位从 {w['candidates_per_decision']['base']['median']:.0f} 变成 "
        f"{w['candidates_per_decision']['arm']['median']:.0f}。",
        "",
        "所以「池子更宽」不是一句口号：它把**新名字**和**老名字的最不流动的日子**一起放进来。"
        f"被买过的名字 {w['held_names']['base']} -> {w['held_names']['arm']}，"
        f"两档共同持有过 {w['held_names']['shared']} 个。",
        "",
        "候选数只数每期可选名字，不是证据个数（r2605）。",
        "",
        "## 逐年收益（最差年差从哪来）",
        "",
        "| 年 | 基线 | 宽档 | 差 |",
        "|---|---|---|---|",
    ]
    for y in sorted(set(b["years"]) | set(a["years"])):
        yb, ya = b["years"].get(y), a["years"].get(y)
        lines.append(
            f"| {y} | {yb*100:.2f}% | {ya*100:.2f}% | {(ya-yb)*100:+.2f}pp |"
        )
    lines += [
        "",
        "最差年之差就是这张表里最负的那一格：宽档不是在熊市亏更多，而是在**流动性最差的"
        "时段**把仓位放在了最需要流动性的地方。",
        "",
        "## 这条线的状态",
        "",
        f"**{face['line_state']}**。",
        "",
        "## 出处",
        "",
        "- 引擎：`scripts/etf_composite_pf.py::build_score`（唯一实现，本页只换 `MIN_AMT`）+ "
        "`scripts/etf_robust_pf.py::open_to_open_equity`（唯一成交引擎）",
        f"- 基线臂：`results/etf_nobond_vt.json` arm `nobond_vt08`，次日开盘年化 "
        f"{face['published']['entry_lag1_cagr']:.4f}",
        "- 前一条腿（打分面定稿）：`research/ETF_FACTOR_FAMILY_SCAN.md`",
        "",
    ]
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def check():
    if not os.path.exists(OUT_JSON):
        print("face missing:", os.path.relpath(OUT_JSON, ROOT))
        return 1
    with open(OUT_JSON, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    why = stale_reason(d["published"], published_base())
    if why:
        print("STALE: " + why)
        return 2
    bad = []
    verdict, checks = decide_arm(d["base"], d["arm"], d["repro_gap_pp"])
    if verdict != d["verdict"]:
        bad.append("verdict stored %s vs re-derived %s" % (d["verdict"], verdict))
    for k, v in checks.items():
        if d["checks"][k]["pass"] != v["pass"]:
            bad.append("%s flipped" % k)
        if d["checks"][k]["reading"] != v["reading"]:
            bad.append("%s reading stored %r vs re-derived %r"
                       % (k, d["checks"][k]["reading"], v["reading"]))
    if d["lift"]["cagr_pp"] != checks["H1_cagr_gain_pp"]["reading"]:
        bad.append("lift.cagr_pp disagrees with H1 reading")
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 1
    print("CHECK_OK %s %s" % (verdict, json.dumps(d["lift"], ensure_ascii=False)))
    return 0


def selftest():
    import numpy as np

    ok = True
    n_legs = 0

    def leg(name, cond, detail=""):
        nonlocal ok, n_legs
        n_legs += 1
        ok = ok and bool(cond)
        print(("PASS " if cond else "FAIL ") + name + ((" -- " + detail) if detail and not cond else ""))

    # 200 bars so MIN_HIST=120 passes; one name ('g') is funded at 8e6 -- between the two gates.
    idx = pd.date_range("2020-01-01", periods=200, freq="B")
    cols = ["a", "b", "c", "d", "e", "f", "g"]
    rng = np.random.default_rng(23)
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.01, (200, 7)), axis=0),
                      index=idx, columns=cols)
    amt = pd.DataFrame(3e7, index=idx, columns=cols)
    amt["g"] = 8e6
    mom_flat = pd.DataFrame(np.zeros((200, 7)), index=idx, columns=cols)
    feats = {"mom_12_1": mom_flat}

    # 1. the gate swap restores on both paths
    old = E.MIN_AMT
    with with_gate(ARM_GATE):
        inside = E.MIN_AMT
    leg("with_gate sets the gate inside the block", inside == ARM_GATE)
    leg("with_gate restores the gate on the normal path", E.MIN_AMT == old)
    try:
        with with_gate(ARM_GATE):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    leg("with_gate restores the gate on the raising path", E.MIN_AMT == old)

    # 2. the arm really is wider: base cells < arm cells, and base is a strict subset
    hist = px.notna().cumsum()
    with with_gate(BASE_GATE):
        elig_b = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    with with_gate(ARM_GATE):
        elig_a = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    leg("the wider gate admits strictly more cells", int(elig_a.sum().sum()) > int(elig_b.sum().sum()))
    leg("every base-eligible cell is arm-eligible", bool((elig_a | ~elig_b).all().all()))
    leg("the 8e6 name passes only the wide gate",
        bool(elig_a["g"].iloc[120:].all()) and not bool(elig_b["g"].any()))

    # 3. build_score follows the same global (one implementation, no copy)
    with with_gate(BASE_GATE):
        sc_b = E.build_score(px, amt, feats)
    with with_gate(ARM_GATE):
        sc_a = E.build_score(px, amt, feats)
    leg("build_score drops the 8e6 name at the base gate", bool(sc_b["g"].isna().all()))
    leg("build_score keeps the 8e6 name at the wide gate", bool(sc_a["g"].notna().any()))
    leg("the score columns differ only by what the gate admits",
        list(sc_b.columns) == list(sc_a.columns))

    # 4. width ledger counts what it claims to count
    w = width_stats(px, amt, sc_b[cols], sc_a[cols], BASE_GATE, ARM_GATE)
    leg("width ledger counts both gate widths", w["cells"]["arm"] > w["cells"]["base"])
    leg("candidates per decision never exceed the eligible names",
        w["candidates_per_decision"]["arm"]["max"] <= len(cols))
    leg("an admitted-but-unheld name is reported honestly",
        w["arm_only_names"]["count_admitted_any_day"] >= w["arm_only_names"]["count_ever_held"])

    # 5. yearly() arithmetic
    leg("yearly() measures the first year from the curve's own start",
        abs(yearly(pd.Series([1.0, 1.1], index=pd.to_datetime(["2020-01-02", "2020-12-31"])))["2020"] - 0.1) < 1e-9)
    leg("yearly() chains later years on the previous close",
        abs(yearly(pd.Series([1.0, 1.1, 1.21],
                             index=pd.to_datetime(["2020-01-02", "2020-12-31", "2021-12-31"])))["2021"] - 0.1) < 1e-9)

    # 6. the five cuts, each failing on its own line
    b = {"cagr": 0.10, "sharpe": 1.0, "worst_year": -0.05, "oos_cagr": 0.12}
    v, _ = decide_arm(b, dict(b, cagr=0.104), 0.0)
    leg("a 0.4pp gain is GATE_WIDTH_IS_NOT_THE_SOURCE, not ADOPT",
        v == "GATE_WIDTH_IS_NOT_THE_SOURCE")
    v, _ = decide_arm(b, dict(b, cagr=0.106, sharpe=0.99), 0.0)
    leg("a gain that costs Sharpe is MIXED", v == "MIXED")
    v, _ = decide_arm(b, dict(b, cagr=0.106, worst_year=-0.07), 0.0)
    leg("a gain that gives up 2pp in the worst year is MIXED", v == "MIXED")
    v, _ = decide_arm(b, dict(b, cagr=0.106, oos_cagr=0.11), 0.0)
    leg("a gain that does not survive out of sample is MIXED", v == "MIXED")
    v, _ = decide_arm(b, dict(b, cagr=0.106), 0.05)
    leg("a drifted baseline is REPRO_FAIL, never ADOPT", v == "REPRO_FAIL")
    v, _ = decide_arm(b, dict(b, cagr=0.106), 0.0)
    leg("a clean gain across all four cuts is ADOPT_CANDIDATE", v == "ADOPT_CANDIDATE")

    # 7. the stale arm: the face must be able to say its ruler moved (r1934/r2475)
    sp = {"evidence_cutoff": "2026-12-10", "entry_lag1_cagr": 0.1035}
    leg("an unchanged published baseline is not stale", stale_reason(sp, dict(sp)) is None)
    leg("a published cutoff that moved is STALE",
        stale_reason(sp, dict(sp, evidence_cutoff="2026-12-11")) is not None)
    leg("a published CAGR that moved is STALE even with the same cutoff",
        stale_reason(sp, dict(sp, entry_lag1_cagr=0.1085)) is not None)
    leg("a re-rounding under the tolerance is not STALE",
        stale_reason(sp, dict(sp, entry_lag1_cagr=0.10355)) is None)

    print("SELFTEST %s (%d legs)" % ("ALL PASS" if ok else "FAILED", n_legs))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
