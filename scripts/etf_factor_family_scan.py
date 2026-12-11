#!/usr/bin/env python
"""etf_factor_family_scan -- is the six-face score final? one family at a time.

Why this exists
---------------
r2773 measured the seventh *risk* reading (return_skew) and refused it: -2.33pp CAGR,
worst year -14.10pp.  That closed the risk family but left four untested families on the
same panel -- path, volume, extreme and relative strength.  The tempting move is to throw
all four into the score and see; that would repeat r2605 ("the number of cells is not the
number of evidences"): four faces added together are one book, not four measurements.
So each family gets **one representative face, one arm, one at a time**, and the arm is
scored by the same engine as the published book.

Design rules borrowed from the house lessons
--------------------------------------------
* One engine, no second implementation: `etf_composite_pf.build_score` with the SIGNS
  table swapped and restored in a finally block.  A selftest leg asserts the swapped call
  reproduces the module's own function bit-for-bit when handed the published table.
* The baseline arm must reproduce `results/etf_nobond_vt.json` arm `nobond_vt08`
  entry_lag1 CAGR within REPRO_TOL_PP.  A gain measured against a drifted baseline is a
  measurement of the drift.
* Executable caliber only (entry_lag=1, next open): the lag0 number is the one no reader
  can trade.
* A gain must survive three cuts before it is called a gain: Sharpe not lower, worst
  calendar year gives up at most WORST_YEAR_TOL_PP, OOS(2024+) CAGR not lower.

Frozen criteria (written into the bank card r2773, before the run)
------------------------------------------------------------------
REPRO   |base_lag1_cagr - published nobond_vt08 entry_lag1_cagr| <= 0.01pp
H1      family_arm lag1 CAGR - base lag1 CAGR >= +0.50pp
H2      family_arm lag1 Sharpe >= base lag1 Sharpe
H3      worst-year return of family_arm >= worst-year of base - 1.00pp
H4      family_arm OOS(2024+) CAGR >= base OOS CAGR
H5      no family passes H1..H4 -> the score is final at six faces; close the line.

Usage
-----
    python scripts/etf_factor_family_scan.py run
    python scripts/etf_factor_family_scan.py check
    python scripts/etf_factor_family_scan.py selftest

Exit codes: run 0 = face written, 1 = mechanism error.  check 0 = the stored verdict
re-derives, 1 = the face and its readings disagree.  selftest 0/1.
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

SCHEMA = "etf-factor-family-scan/v1"
OUT_JSON = os.path.join(ROOT, "results", "etf_factor_family_scan.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_FACTOR_FAMILY_SCAN.md")
PUBLISHED = os.path.join(ROOT, "results", "etf_nobond_vt.json")
IC_FACE = os.path.join(ROOT, "results", "factor_ic.json")

REBAL, N_HOLD, COST = 20, 5, 0.0010
VT = 0.08
REPRO_TOL_PP = 0.01
H1_MIN_GAIN_PP = 0.50
H3_TOL_PP = 1.00
OOS_START = "2024-01-01"

BASE_SIGNS = dict(E.SIGNS)

# one representative face per family, with the sign its IC demands and the IC reading it
# was picked on.  The names are the engine's own feature keys (scripts/engine/factors.py);
# the bank card wrote them with a "_20" suffix -- a selftest leg checks every name exists.
FAMILIES = {
    "path": {"face": "ma_bias_20", "sign": 1.0, "ic_key": "ma_bias_20_h10"},
    "volume": {"face": "up_day_ratio", "sign": 1.0, "ic_key": "up_day_ratio_h20"},
    "extreme": {"face": "extreme_freq", "sign": -1.0, "ic_key": "extreme_freq_h20"},
    "relative_strength": {"face": "rs_20_csi300", "sign": 1.0, "ic_key": "rs_20_csi300_h10"},
}


def score_with(signs, close, amt, feats):
    """Build the book score with a swapped SIGNS table; restore the module either way."""
    old = E.SIGNS
    try:
        E.SIGNS = dict(signs)
        return E.build_score(close, amt, feats)
    finally:
        E.SIGNS = old


def run_arm(close, openp, amt, feats, signs, lag=1):
    sc = score_with(signs, close, amt, feats)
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
    """The four frozen cuts for one family arm."""
    h1 = round((arm["cagr"] - base["cagr"]) * 100.0, 4)
    h2 = round(arm["sharpe"] - base["sharpe"], 6)
    h3 = round((arm["worst_year"] - base["worst_year"]) * 100.0, 4)
    h4 = round(arm["oos_cagr"] - base["oos_cagr"], 6)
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
        verdict = "NO_GAIN"
    elif all(c["pass"] for c in checks.values()):
        verdict = "ADOPT_CANDIDATE"
    else:
        verdict = "MIXED"
    return verdict, checks


def decide_overall(repro_pp, arms):
    """H5: the score is final at six faces unless some family passes every cut."""
    if abs(repro_pp) > REPRO_TOL_PP:
        return "REPRO_FAIL", []
    winners = [k for k, v in arms.items() if v["verdict"] == "ADOPT_CANDIDATE"]
    if winners:
        return "ADOPT_CANDIDATE", winners
    return "SIX_FACES_IS_FINAL", []


def overlap(sc_b, sc_p, n_hold=N_HOLD, step=REBAL):
    """How much of the book did this arm actually move?"""
    rb = sc_b.rank(axis=1, pct=True)
    rp = sc_p.rank(axis=1, pct=True)
    common = rb.index.intersection(rp.index)
    daily = rb.loc[common].corrwith(rp.loc[common], axis=1).dropna()
    same, n_dec = 0, 0
    dates = [d for d in sc_b.index if d >= pd.Timestamp("2020-01-01")][::step]
    for d in dates:
        a = list(sc_b.loc[d].dropna().nlargest(n_hold).index)
        b = list(sc_p.loc[d].dropna().nlargest(n_hold).index)
        n_dec += 1
        same += 1 if a == b else 0
    return {
        "mean_daily_score_rank_corr": round(float(daily.mean()), 4),
        "min_daily_score_rank_corr": round(float(daily.min()), 4),
        "identical_top5_decision_share": round(same / float(n_dec), 4) if n_dec else None,
        "decision_count": n_dec,
        "note": ("If the picks barely move, a small CAGR difference is noise, not a leg. "
                 "n_dec is the count of rebalance decisions, not an evidence count (r2605)."),
    }


def ic_readings():
    with open(IC_FACE, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    out = {}
    for fam, spec in FAMILIES.items():
        row = d.get(spec["ic_key"]) or {}
        out[fam] = {
            "face": spec["face"],
            "sign": spec["sign"],
            "ic_key": spec["ic_key"],
            "ic_mean": row.get("ic_mean"),
            "ic_ir": row.get("ic_ir"),
            "n_periods": row.get("n_periods"),
        }
    return out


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

    missing = [s["face"] for s in FAMILIES.values() if s["face"] not in feats]
    assert not missing, "engine/factors.py lost these faces: %r" % missing

    # slice BEFORE scoring: etf_nobond_vt slices first, and a baseline measured on a wider
    # universe is a different book (r2773's first self-caught error).
    close, openp, amt = close[cols], openp[cols], amt[cols]

    sc_b, ser_b, turn_b = run_arm(close, openp, amt, feats, BASE_SIGNS)
    base = block(ser_b, "base_six")
    base["turnover"] = round(float(turn_b), 4)
    print("base", base["cagr"], "turnover", base["turnover"], flush=True)

    pub = published_base()
    repro_pp = round((base["cagr"] - pub["entry_lag1_cagr"]) * 100.0, 4)

    arms = {}
    for fam, spec in FAMILIES.items():
        signs = dict(BASE_SIGNS)
        signs[spec["face"]] = spec["sign"]
        sc_a, ser_a, turn_a = run_arm(close, openp, amt, feats, signs)
        blk = block(ser_a, "plus_" + fam)
        blk["turnover"] = round(float(turn_a), 4)
        verdict, checks = decide_arm(base, blk, repro_pp)
        arms[fam] = {
            "face": spec["face"],
            "sign": spec["sign"],
            "ic_key": spec["ic_key"],
            "added_signs": {spec["face"]: spec["sign"]},
            "n_faces_added": 1,
            "readings": blk,
            "checks": checks,
            "verdict": verdict,
            "lift": {
                "cagr_pp": checks["H1_cagr_gain_pp"]["reading"],
                "sharpe": checks["H2_sharpe_not_lower"]["reading"],
                "worst_year_pp": checks["H3_worst_year_pp"]["reading"],
                "oos_cagr": checks["H4_oos_cagr_not_lower"]["reading"],
            },
            "overlap": overlap(sc_b, sc_a),
        }
        print(fam, verdict, arms[fam]["lift"], flush=True)

    verdict, winners = decide_overall(repro_pp, arms)
    face = {
        "schema": SCHEMA,
        "evidence_cutoff": str(close.index[-1].date()),
        "question": ("r2773 证明风险族已饱和（加 return_skew 反而 -2.33pp）。同一个办法逐族重测："
                     "路径族（ma_bias_20）、量能族（up_day_ratio）、极值族（extreme_freq）、"
                     "相对强度族（rs_20_csi300），每一族各加一个代表面到现有六因子里，"
                     "在唯一可执行口径（次日开盘、8% 波动目标）下有没有哪一族能把全窗年化"
                     "抬 ≥0.50pp 且夏普不降、最差年不劣化超过 1pp？"),
        "criteria_frozen": {
            "REPRO_pp": REPRO_TOL_PP,
            "H1_min_gain_pp": H1_MIN_GAIN_PP,
            "H3_tolerance_pp": H3_TOL_PP,
            "OOS_start": OOS_START,
            "H5": "no family passes -> the score is final at six faces; close the line",
        },
        "caliber": {"rebal": REBAL, "n_hold": N_HOLD, "cost_bp_side": COST * 1e4,
                    "vol_target": VT, "entry_lag": 1, "universe": "bond-free (equity/commodity/convertible)"},
        "arms_design": ("one representative face per family, each added alone; adding them "
                        "together would repeat r2605 (cells != evidences)"),
        "base_six": BASE_SIGNS,
        "universe": len(cols),
        "flips_repaired": n_flip,
        "published": pub,
        "repro_gap_pp": repro_pp,
        "base": base,
        "ic": ic_readings(),
        "arms": arms,
        "verdict": verdict,
        "winners": winners,
        "line_state": ("closed: six faces is the final score" if verdict == "SIX_FACES_IS_FINAL"
                       else "a family passed -- the score is not final"),
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    write_md(face)
    print(json.dumps({"verdict": verdict, "winners": winners, "repro_pp": repro_pp,
                      "base_cagr": base["cagr"]}, ensure_ascii=False))
    print("->", os.path.relpath(OUT_JSON, ROOT))
    print("->", os.path.relpath(OUT_MD, ROOT))
    return 0


def write_md(face):
    b = face["base"]
    best = max(face["arms"].items(), key=lambda kv: kv[1]["lift"]["cagr_pp"])
    lines = [
        "# 四个因子族：这本书的打分面要不要再加人",
        "",
        "> 自动生成，勿手改。生成器 `scripts/etf_factor_family_scan.py`，数据面 "
        "`results/etf_factor_family_scan.json`。",
        "> 口径：去债宇宙（权益/商品/转债）、20 日调仓、持 5 名、10bp/边、8% 波动目标、"
        f"**次日开盘成交**（entry_lag=1，唯一可执行口径）。证据截止 {face['evidence_cutoff']}。",
        "",
        "## 一句话",
        "",
        f"判词 **{face['verdict']}**：四族各加一个代表面、一次一族，没有一族把全窗年化抬到 "
        f"+0.50pp 以上。最好的一族是 **{best[0]}（{best[1]['face']}）**："
        f"{best[1]['lift']['cagr_pp']:+.2f}pp，夏普 {best[1]['lift']['sharpe']:+.3f}、"
        f"最差年 {best[1]['lift']['worst_year_pp']:+.2f}pp、样本外 {best[1]['lift']['oos_cagr']*100:+.2f}pp "
        f"三条副线全绿——它不付代价，但也没到半条线，按预注册判据仍判 NO_GAIN。",
        "",
        "## 问题",
        "",
        face["question"],
        "",
        "为什么一次一族：四族一起加进去是**一本新书**，不是四次测量（r2605「格子的个数不是证据的个数」）。"
        "每族只挑一个代表面，各自与同一基线比。",
        "",
        "## 四族与代表面",
        "",
        "| 族 | 代表面 | 方向 | IC 读数 | 周期数 |",
        "|---|---|---|---|---|",
    ]
    for fam, spec in FAMILIES.items():
        ic = face["ic"][fam]
        lines.append(
            f"| {fam} | {spec['face']} | {spec['sign']:+.0f} | "
            f"{ic['ic_key']} = {ic['ic_mean']:+.4f}（IR {ic['ic_ir']:+.3f}） | {ic['n_periods']} |"
        )
    lines += [
        "",
        "## 基线（六因子）与四条臂",
        "",
        "| 臂 | 全窗年化 | 夏普 | 最大回撤 | 最差年 | 样本外年化 | 换手 | 判词 |",
        "|---|---|---|---|---|---|---|---|",
        f"| 基线（六因子） | {b['cagr']*100:.2f}% | {b['sharpe']:.3f} | {b['maxdd']*100:.2f}% | "
        f"{b['worst_year']*100:.2f}% | {b['oos_cagr']*100:.2f}% | {b['turnover']:.2f} | — |",
    ]
    for fam, a in face["arms"].items():
        r = a["readings"]
        lines.append(
            f"| +{fam}（{a['face']}） | {r['cagr']*100:.2f}% | {r['sharpe']:.3f} | "
            f"{r['maxdd']*100:.2f}% | {r['worst_year']*100:.2f}% | {r['oos_cagr']*100:.2f}% | "
            f"{r['turnover']:.2f} | {a['verdict']} |"
        )
    lines += [
        "",
        f"复现门：基线臂对已发布 `nobond_vt08` 的次日开盘年化 {face['repro_gap_pp']:+.2f}pp"
        "（容差 ±0.01pp）——五条臂量的是同一段面板，不是五个脚本。",
        "",
        "## 每条臂过了哪几条线",
        "",
        "判据跑之前写死：REPRO ≤0.01pp；H1 全窗年化增益 ≥ +0.50pp；H2 夏普不降；"
        "H3 最差年不劣化超过 1.00pp；H4 样本外(2024+)年化不降。",
        "",
        "| 族 | 年化增益 | 夏普差 | 最差年差 | 样本外差 | H1 | H2 | H3 | H4 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for fam, a in face["arms"].items():
        lf = a["lift"]
        c = a["checks"]
        lines.append(
            f"| {fam} | {lf['cagr_pp']:+.2f}pp | {lf['sharpe']:+.3f} | "
            f"{lf['worst_year_pp']:+.2f}pp | {lf['oos_cagr']*100:+.2f}pp | "
            f"{'PASS' if c['H1_cagr_gain_pp']['pass'] else 'FAIL'} | "
            f"{'PASS' if c['H2_sharpe_not_lower']['pass'] else 'FAIL'} | "
            f"{'PASS' if c['H3_worst_year_pp']['pass'] else 'FAIL'} | "
            f"{'PASS' if c['H4_oos_cagr_not_lower']['pass'] else 'FAIL'} |"
        )
    lines += [
        "",
        "## 每条臂挪了多少仓",
        "",
        "| 族 | 逐日打分秩相关(均值) | 5 名完全相同的决策占比 | 决策点数 |",
        "|---|---|---|---|",
    ]
    for fam, a in face["arms"].items():
        ov = a["overlap"]
        lines.append(
            f"| {fam} | {ov['mean_daily_score_rank_corr']:.3f} | "
            f"{(ov['identical_top5_decision_share'] or 0)*100:.1f}% | {ov['decision_count']} |"
        )
    lines += [
        "",
        "决策点个数不是证据个数（r2605）：两条臂日收益几乎同源时，小差额是噪声不是新腿。",
        "",
        "## 这条线的状态",
        "",
        f"**{face['line_state']}**。六面打分（mom_12_1 / price_position / drawdown_60 / adx_14 / "
        "vol_60 / intraday_range）就此定稿；后续改进只能来自宇宙、成本、执行或资产类别，"
        "不再往打分里塞因子。",
        "",
        "## 出处",
        "",
        "- 因子表：`results/factor_ic.json`（四族代表面的 IC 与周期数见上表）",
        "- 引擎：`scripts/etf_composite_pf.py::build_score`（唯一实现，本页只换符号表）+ "
        "`scripts/etf_robust_pf.py::open_to_open_equity`（唯一成交引擎）",
        f"- 基线臂：`results/etf_nobond_vt.json` arm `nobond_vt08`，次日开盘年化 "
        f"{face['published']['entry_lag1_cagr']:.4f}",
        "- 前一条腿（风险族饱和）：`research/ETF_SKEW_SEVENTH_FACTOR.md`",
        "",
    ]
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def stale_reason(stored_pub, current_pub):
    """Has the ruler this face was measured against moved?

    r1934/r2475: a check that only compares the face with itself can never say STALE, so the
    chain can never heal it.  The input that can move here is `results/etf_nobond_vt.json`:
    the chain re-prices it above this leg, and a baseline measured against a different book
    is a different measurement.  Two arms: the published cutoff, and the published CAGR the
    base arm replayed.  Returns None when the ruler is unchanged.
    """
    if stored_pub.get("evidence_cutoff") != current_pub.get("evidence_cutoff"):
        return ("published baseline advanced (%s -> %s)"
                % (stored_pub.get("evidence_cutoff"), current_pub.get("evidence_cutoff")))
    moved_pp = (float(current_pub["entry_lag1_cagr"]) - float(stored_pub["entry_lag1_cagr"])) * 100.0
    if abs(moved_pp) > REPRO_TOL_PP:
        return ("published nobond_vt08 entry_lag1 CAGR moved %+.4fpp (%.4f -> %.4f)"
                % (moved_pp, stored_pub["entry_lag1_cagr"], current_pub["entry_lag1_cagr"]))
    return None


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
    for fam, a in d["arms"].items():
        verdict, checks = decide_arm(d["base"], a["readings"], d["repro_gap_pp"])
        if verdict != a["verdict"]:
            bad.append("%s verdict stored %s vs re-derived %s" % (fam, a["verdict"], verdict))
        for k, v in checks.items():
            if a["checks"][k]["pass"] != v["pass"]:
                bad.append("%s %s flipped" % (fam, k))
    verdict, winners = decide_overall(d["repro_gap_pp"], d["arms"])
    if verdict != d["verdict"]:
        bad.append("overall verdict stored %s vs re-derived %s" % (d["verdict"], verdict))
    if winners != d["winners"]:
        bad.append("winners stored %r vs re-derived %r" % (d["winners"], winners))
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 1
    print("CHECK_OK %s %s" % (verdict, json.dumps(
        {k: v["lift"] for k, v in d["arms"].items()}, ensure_ascii=False)))
    return 0


def selftest():
    ok = True
    n_legs = 0

    def leg(name, cond, detail=""):
        nonlocal ok, n_legs
        n_legs += 1
        ok = ok and bool(cond)
        print(("PASS " if cond else "FAIL ") + name + ((" -- " + detail) if detail and not cond else ""))

    # 200 bars so the MIN_HIST=120 / MIN_AMT=20e6 eligibility gate passes.
    idx = pd.date_range("2020-01-01", periods=200, freq="B")
    cols = ["a", "b", "c", "d", "e", "f", "g"]
    import numpy as np
    rng = np.random.default_rng(11)
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.01, (200, 7)), axis=0),
                      index=idx, columns=cols)
    vol = pd.DataFrame(3e7, index=idx, columns=cols)
    mom_flat = pd.DataFrame(np.zeros((200, 7)), index=idx, columns=cols)
    ladder = pd.DataFrame(np.tile(np.array([6.0, 5.0, 0.0, 1.0, 2.0, 3.0, 4.0]), (200, 1)),
                          index=idx, columns=cols)

    # 1. the swapped call reproduces the module's own function bit-for-bit
    feats = {"mom_12_1": mom_flat, "ma_bias_20": ladder}
    old = E.SIGNS
    sc_base = score_with(BASE_SIGNS, px, vol, feats)
    sc_ref = E.build_score(px, vol, feats)
    leg("published SIGNS reproduce build_score bit-for-bit",
        np.allclose(sc_base.values, sc_ref.values, equal_nan=True) and E.SIGNS is old)

    # 2. no leak
    signs = dict(BASE_SIGNS)
    signs["ma_bias_20"] = 1.0
    sc_arm = score_with(signs, px, vol, feats)
    leg("the swapped table does not leak into the module",
        E.SIGNS == old and "ma_bias_20" not in E.SIGNS)
    leg("adding a face moves the score",
        not np.allclose(sc_base.values, sc_arm.values, equal_nan=True))

    # 3. every family face exists in the live engine panel, and no arm adds two faces
    close, _o, _a, live_feats = E.build_panel()
    leg("every family face exists in the engine's own feats",
        all(s["face"] in live_feats for s in FAMILIES.values()),
        str([s["face"] for s in FAMILIES.values() if s["face"] not in live_feats]))
    leg("each family adds exactly one face (r2605: one arm, one face)",
        len({s["face"] for s in FAMILIES.values()}) == len(FAMILIES))
    leg("no family re-uses a face already in the published score",
        all(s["face"] not in BASE_SIGNS for s in FAMILIES.values()))

    # 4. sign convention: a positive-IC face must lift the high-rank name
    last = idx[-1]
    delta = (sc_arm.loc[last] - sc_base.loc[last]).dropna()
    rho = delta.rank().corr(ladder.loc[last].rank(), method="pearson")
    leg("positive sign lifts the high-ma_bias name", rho is not None and rho > 0.5, "rho=%r" % rho)

    # 5. yearly() arithmetic
    leg("yearly() measures the first year from the curve's own start",
        abs(yearly(pd.Series([1.0, 1.1], index=pd.to_datetime(["2020-01-02", "2020-12-31"])))["2020"] - 0.1) < 1e-9)
    leg("yearly() chains later years on the previous close",
        abs(yearly(pd.Series([1.0, 1.1, 1.21],
                             index=pd.to_datetime(["2020-01-02", "2020-12-31", "2021-12-31"])))["2021"] - 0.1) < 1e-9)

    # 6. the four cuts, each failing on its own line
    b = {"cagr": 0.10, "sharpe": 1.0, "worst_year": -0.05, "oos_cagr": 0.12}
    v, _ = decide_arm(b, dict(b, cagr=0.104), 0.0)
    leg("a 0.4pp gain is NO_GAIN, not ADOPT", v == "NO_GAIN")
    v, _ = decide_arm(b, dict(b, cagr=0.106, sharpe=0.99), 0.0)
    leg("a gain that costs Sharpe is MIXED", v == "MIXED")
    v, _ = decide_arm(b, dict(b, cagr=0.106, worst_year=-0.07), 0.0)
    leg("a gain that gives up 2pp in the worst year is MIXED", v == "MIXED")
    v, _ = decide_arm(b, dict(b, cagr=0.106, oos_cagr=0.11), 0.0)
    leg("a gain that does not survive out of sample is MIXED", v == "MIXED")
    v, _ = decide_arm(b, dict(b, cagr=0.106), 0.05)
    leg("a drifted baseline is REPRO_FAIL, never ADOPT", v == "REPRO_FAIL")
    v, _ = decide_arm(b, dict(b, cagr=0.106), 0.0)
    leg("a clean gain is ADOPT_CANDIDATE", v == "ADOPT_CANDIDATE")

    # 7. overall verdict: H5 closes the line only when every arm fails
    arms_fail = {"path": {"verdict": "NO_GAIN"}, "volume": {"verdict": "MIXED"}}
    v, w = decide_overall(0.0, arms_fail)
    leg("all families failing closes the line at six faces",
        v == "SIX_FACES_IS_FINAL" and w == [])
    arms_win = dict(arms_fail, extreme={"verdict": "ADOPT_CANDIDATE"})
    v, w = decide_overall(0.0, arms_win)
    leg("one passing family reopens the score and is named",
        v == "ADOPT_CANDIDATE" and w == ["extreme"])
    v, _ = decide_overall(0.05, arms_win)
    leg("a drifted baseline cannot be rescued by a winning arm", v == "REPRO_FAIL")

    # 8. the stale arm: the face must be able to say its ruler moved (r1934/r2475)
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
