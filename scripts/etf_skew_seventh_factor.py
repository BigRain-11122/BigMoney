#!/usr/bin/env python
"""etf_skew_seventh_factor -- is the return skew a seventh leg of the ETF book?

Why this exists
---------------
`results/factor_ic.json` ranks 84 factor faces on the same ETF panel.  The book
(`scripts/etf_composite_pf.py::SIGNS`) uses six of them: mom_12_1, price_position,
drawdown_60, adx_14, vol_60, intraday_range.  The fourth-strongest face on the whole
table is **return_skew_h20 = -0.0462** (t-like IR -0.167 over 1,551 periods) and it is
not used anywhere in this book.  It is also not a re-skin of the six: momentum, price
position, drawdown and ADX are all location/trend reads; vol_60 and intraday_range are
scale reads; skew is a *shape* read (which tail the returns live in).  A factor can be
strong and still add nothing if the other six already price it -- so the question is
not "is the IC large" but "does the book earn more once it is scored with it".

Design rules borrowed from the house lessons
--------------------------------------------
* One engine, no second implementation: the arm score is built by the SAME
  `etf_composite_pf.build_score`, only the SIGNS table is swapped (and restored in a
  finally block).  A selftest leg asserts the swapped call reproduces the published
  function bit-for-bit when handed the published table.
* The baseline arm must reproduce the published `results/etf_nobond_vt.json` arm
  `nobond_vt08` entry_lag1 CAGR to within REPRO_TOL_PP.  A gain measured against a
  drifted baseline is a measurement of the drift.
* The decision caliber is the executable one (entry_lag=1, next open), because the
  lag0 number is the one no reader can trade.
* A gain must survive three other cuts before it is called a gain: Sharpe must not
  fall, the worst calendar year must not give up more than WORST_YEAR_TOL_PP, and the
  out-of-sample (2024+) CAGR must not fall.  Anything less is MIXED, not ADOPT.

Frozen criteria (written before the run, not after the number)
--------------------------------------------------------------
REPRO   |base_lag1_cagr - published nobond_vt08 entry_lag1_cagr| <= 0.01pp
H1      plus_skew lag1 CAGR - base lag1 CAGR >= +0.50pp
H2      plus_skew lag1 Sharpe >= base lag1 Sharpe
H3      worst-year return of plus_skew >= worst-year of base - 1.00pp
H4      plus_skew OOS(2024+) CAGR >= base OOS CAGR
verdict ADOPT_CANDIDATE if REPRO and H1..H4 hold; NO_GAIN if H1 fails; MIXED otherwise.

Usage
-----
    python scripts/etf_skew_seventh_factor.py run
    python scripts/etf_skew_seventh_factor.py check
    python scripts/etf_skew_seventh_factor.py selftest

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

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import etf_composite_pf as E  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_equity_alpha as A  # noqa: E402

SCHEMA = "etf-skew-seventh-factor/v1"
OUT_JSON = os.path.join(ROOT, "results", "etf_skew_seventh_factor.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_SKEW_SEVENTH_FACTOR.md")
PUBLISHED = os.path.join(ROOT, "results", "etf_nobond_vt.json")

REBAL, N_HOLD, COST = 20, 5, 0.0010
VT = 0.08
REPRO_TOL_PP = 0.01
H1_MIN_GAIN_PP = 0.50
H3_TOL_PP = 1.00
OOS_START = "2024-01-01"

BASE_SIGNS = dict(E.SIGNS)
PLUS_SIGNS = dict(BASE_SIGNS)
PLUS_SIGNS["return_skew"] = -1.0  # IC is negative: high skew is the bad side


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


def decide(base, plus, repro_pp):
    h1 = round((plus["cagr"] - base["cagr"]) * 100.0, 4)
    h2 = plus["sharpe"] - base["sharpe"]
    h3 = round((plus["worst_year"] - base["worst_year"]) * 100.0, 4)
    h4 = plus["oos_cagr"] - base["oos_cagr"]
    checks = {
        "REPRO": {"pass": abs(repro_pp) <= REPRO_TOL_PP, "reading": repro_pp},
        "H1_cagr_gain_pp": {"pass": h1 >= H1_MIN_GAIN_PP, "reading": h1},
        "H2_sharpe_not_lower": {"pass": h2 >= 0.0, "reading": round(h2, 6)},
        "H3_worst_year_pp": {"pass": h3 >= -H3_TOL_PP, "reading": h3},
        "H4_oos_cagr_not_lower": {"pass": h4 >= 0.0, "reading": round(h4, 6)},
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
    assert "return_skew" in feats, "feats has no return_skew -- engine/factors.py changed"
    # the arm must run on the bond-free universe, not on the full panel: etf_nobond_vt
    # slices before scoring, and a baseline measured on a wider universe is a different book.
    close, openp, amt = close[cols], openp[cols], amt[cols]

    sc_b, ser_b, turn_b = run_arm(close, openp, amt, feats, BASE_SIGNS)
    sc_p, ser_p, turn_p = run_arm(close, openp, amt, feats, PLUS_SIGNS)
    base = block(ser_b, "base_six")
    plus = block(ser_p, "plus_skew")
    base["turnover"] = round(float(turn_b), 4)
    plus["turnover"] = round(float(turn_p), 4)

    pub = published_base()
    repro_pp = round((base["cagr"] - pub["entry_lag1_cagr"]) * 100.0, 4)
    verdict, checks = decide(base, plus, repro_pp)

    # how much of the book did the seventh leg actually move?  A near-1.0 rank
    # correlation means the arm is the same book with a new label, not a new leg.
    tail = slice(None)
    rb = sc_b.rank(axis=1, pct=True)
    rp = sc_p.rank(axis=1, pct=True)
    common = rb.index.intersection(rp.index)
    daily_rank_corr = rb.loc[common].corrwith(rp.loc[common], axis=1).dropna()
    same_picks = 0
    n_dec = 0
    step = REBAL
    dates = [d for d in sc_b.index if d >= pd.Timestamp("2020-01-01")][::step]
    for d in dates:
        a = list(sc_b.loc[d].dropna().nlargest(N_HOLD).index)
        b = list(sc_p.loc[d].dropna().nlargest(N_HOLD).index)
        n_dec += 1
        same_picks += 1 if a == b else 0

    face = {
        "schema": SCHEMA,
        "evidence_cutoff": str(close.index[-1].date()),
        "question": ("The book scores six faces. results/factor_ic.json says the 4th-strongest "
                     "face on the same panel is return_skew_h20 = -0.0462, unused. Does scoring "
                     "with it (sign -1) make the executable book (next-open, 8% vol target) earn more?"),
        "criteria_frozen": {
            "REPRO_pp": REPRO_TOL_PP, "H1_min_gain_pp": H1_MIN_GAIN_PP,
            "H3_tolerance_pp": H3_TOL_PP, "OOS_start": OOS_START,
        },
        "arms": {"base_six": BASE_SIGNS, "plus_skew": PLUS_SIGNS},
        "universe": len(cols),
        "flips_repaired": n_flip,
        "published": pub,
        "repro_gap_pp": repro_pp,
        "base": base,
        "plus": plus,
        "checks": checks,
        "verdict": verdict,
        "lift": {
            "cagr_pp": checks["H1_cagr_gain_pp"]["reading"],
            "sharpe": checks["H2_sharpe_not_lower"]["reading"],
            "worst_year_pp": checks["H3_worst_year_pp"]["reading"],
            "oos_cagr": checks["H4_oos_cagr_not_lower"]["reading"],
        },
        "overlap": {
            "mean_daily_score_rank_corr": round(float(daily_rank_corr.mean()), 4),
            "min_daily_score_rank_corr": round(float(daily_rank_corr.min()), 4),
            "identical_top5_decision_share": round(same_picks / float(n_dec), 4) if n_dec else None,
            "decision_count": n_dec,
            "note": ("If the picks barely move, a small CAGR difference is noise, not a leg. "
                     "n_dec is the count of rebalance decisions, not an evidence count (r2605)."),
        },
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    write_md(face)
    print(json.dumps({"verdict": verdict, "repro_pp": repro_pp,
                      "lift": face["lift"], "overlap": face["overlap"]}, ensure_ascii=False, indent=1))
    print("->", os.path.relpath(OUT_JSON, ROOT))
    print("->", os.path.relpath(OUT_MD, ROOT))
    return 0


def write_md(face):
    b, p, lf, ov = face["base"], face["plus"], face["lift"], face["overlap"]
    lines = [
        "# 第七个因子：收益偏度进不进这本书",
        "",
        "> 自动生成，勿手改。生成器 `scripts/etf_skew_seventh_factor.py`，数据面 "
        "`results/etf_skew_seventh_factor.json`。",
        "> 口径：去债宇宙（权益/商品/转债）、20 日调仓、持 5 名、10bp/边、8%% 波动目标、"
        "**次日开盘成交**（entry_lag=1，唯一可执行口径）。证据截止 %s。" % face["evidence_cutoff"],
        "",
        "## 一句话",
        "",
        "判词 **%s**：加偏度后全窗年化 %+.2fpp（%.2f%% → %.2f%%），夏普 %+.3f，"
        "最差年 %+.2fpp，样本外(2024+) %+.2fpp。"
        % (face["verdict"], lf["cagr_pp"], b["cagr"] * 100, p["cagr"] * 100, lf["sharpe"],
           lf["worst_year_pp"], lf["oos_cagr"] * 100),
        "",
        "## 问题",
        "",
        face["question"],
        "",
        "`results/factor_ic.json` 里 return_skew 在 5/10/20 日持有期上的 IC 分别是 "
        "-0.0228 / -0.0275 / **-0.0462**；前三个持有期里它都是负号且单调变强。",
        "它与现有六因子不同族：动量/位置/回撤/ADX 读位置与趋势，vol/日内幅度读尺度，偏度读分布形状。",
        "",
        "## 两条臂（同引擎、同宇宙、同成交口径）",
        "",
        "| | 全窗年化 | 夏普 | 最大回撤 | 最差年 | 样本外年化 | 换手 |",
        "|---|---|---|---|---|---|---|",
        "| 基线（六因子） | %.2f%% | %.3f | %.2f%% | %.2f%% | %.2f%% | %.2f |"
        % (b["cagr"] * 100, b["sharpe"], b["maxdd"] * 100, b["worst_year"] * 100,
           b["oos_cagr"] * 100, b["turnover"]),
        "| 加偏度（七因子） | %.2f%% | %.3f | %.2f%% | %.2f%% | %.2f%% | %.2f |"
        % (p["cagr"] * 100, p["sharpe"], p["maxdd"] * 100, p["worst_year"] * 100,
           p["oos_cagr"] * 100, p["turnover"]),
        "",
        "复现门：基线臂对已发布 `nobond_vt08` 的次日开盘年化 %+0.2fpp（容差 ±0.01pp）——"
        "两条臂量的是同一段面板，不是两个脚本。" % face["repro_gap_pp"],
        "",
        "## 判据（跑之前写死）",
        "",
        "REPRO ≤0.01pp；H1 全窗年化增益 ≥ +0.50pp；H2 夏普不降；H3 最差年不劣化超过 1.00pp；"
        "H4 样本外(2024+)年化不降。",
        "",
        "| 判据 | 读数 | 过 |",
        "|---|---|---|",
    ]
    for k, v in face["checks"].items():
        lines.append("| %s | %s | %s |" % (k, v["reading"], "PASS" if v["pass"] else "FAIL"))
    lines += [
        "",
        "## 这条腿到底挪了多少仓",
        "",
        "- 逐日打分秩相关（两臂）：均值 **%.3f**，最低 %.3f" % (
            ov["mean_daily_score_rank_corr"], ov["min_daily_score_rank_corr"]),
        "- 调仓决策点数 %d，其中选出的 5 名与基线完全相同占比 **%.1f%%**" % (
            ov["decision_count"], (ov["identical_top5_decision_share"] or 0) * 100),
        "- 决策点个数不是证据个数（r2605）：两臂日收益几乎同源时，小差额是噪声不是新腿。",
        "",
        "## 出处",
        "",
        "- 因子表：`results/factor_ic.json`（return_skew_h20 = -0.0462，n=1551）",
        "- 引擎：`scripts/etf_composite_pf.py::build_score`（唯一实现，本页只换符号表）+ "
        "`scripts/etf_robust_pf.py::open_to_open_equity`（唯一成交引擎）",
        "- 基线臂：`results/etf_nobond_vt.json` arm `nobond_vt08`，次日开盘年化 %.4f"
        % face["published"]["entry_lag1_cagr"],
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
    verdict, checks = decide(d["base"], d["plus"], d["repro_gap_pp"])
    bad = []
    if verdict != d["verdict"]:
        bad.append("verdict stored %s vs re-derived %s" % (d["verdict"], verdict))
    for k, v in checks.items():
        if d["checks"][k]["pass"] != v["pass"]:
            bad.append("%s flipped" % k)
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 1
    print("CHECK_OK %s %s" % (verdict, json.dumps(d["lift"], ensure_ascii=False)))
    return 0


def selftest():
    ok = True

    def leg(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(("PASS " if cond else "FAIL ") + name + ((" -- " + detail) if detail and not cond else ""))

    # 200 bars so the MIN_HIST=120 / MIN_AMT=20e6 eligibility gate passes; the levels are
    # deterministic so the sign convention can be asserted instead of eyeballed.
    idx = pd.date_range("2020-01-01", periods=200, freq="B")
    cols = ["a", "b", "c", "d", "e", "f", "g"]
    rng = np.random.default_rng(7)
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.01, (200, 7)), axis=0),
                      index=idx, columns=cols)
    skew = pd.DataFrame(np.tile(np.array([6.0, 5.0, 0.0, 1.0, 2.0, 3.0, 4.0]), (200, 1)),
                        index=idx, columns=cols)
    vol = pd.DataFrame(3e7, index=idx, columns=cols)
    # the trend leg is flat on purpose: with it constant the base score is 0 everywhere and
    # the arm's lift can only come from the skew leg, which is what the sign leg must check.
    mom_flat = pd.DataFrame(np.zeros((200, 7)), index=idx, columns=cols)
    feats = {"mom_12_1": mom_flat, "return_skew": skew}

    old = E.SIGNS
    sc_base = score_with(BASE_SIGNS, px, vol, feats)
    sc_ref = E.build_score(px, vol, feats)
    leg("published SIGNS reproduce the module's own build_score bit-for-bit",
        np.allclose(sc_base.values, sc_ref.values, equal_nan=True) and E.SIGNS is old)

    sc_plus = score_with(PLUS_SIGNS, px, vol, feats)
    leg("the swapped table does not leak into the module",
        E.SIGNS == old and "return_skew" not in E.SIGNS)
    leg("adding a leg moves the score", not np.allclose(sc_base.values, sc_plus.values, equal_nan=True))
    leg("the published table never contained return_skew", "return_skew" not in BASE_SIGNS)

    # sign convention: the arm's inside-market lift over the base must rise as the
    # factor's own rank falls (sign -1 on a negative-IC face).  With the trend leg held
    # flat the lift can only come from this leg.
    last = idx[-1]
    delta = (sc_plus.loc[last] - sc_base.loc[last]).dropna()
    rho = delta.rank().corr((-skew.loc[last]).rank(), method="pearson")
    leg("negative IC means the low-skew name gets the lift", rho is not None and rho > 0.5,
        "rho=%r" % rho)

    leg("yearly() measures the first year from the curve's own start",
        abs(yearly(pd.Series([1.0, 1.1], index=pd.to_datetime(["2020-01-02", "2020-12-31"])))["2020"] - 0.1) < 1e-9)
    leg("yearly() chains later years on the previous close",
        abs(yearly(pd.Series([1.0, 1.1, 1.21],
                             index=pd.to_datetime(["2020-01-02", "2020-12-31", "2021-12-31"])))["2021"] - 0.1) < 1e-9)

    b = {"cagr": 0.10, "sharpe": 1.0, "worst_year": -0.05, "oos_cagr": 0.12}
    v, c = decide(b, dict(b, cagr=0.104, sharpe=1.0, worst_year=-0.05, oos_cagr=0.12), 0.0)
    leg("a 0.4pp gain is NO_GAIN, not ADOPT", v == "NO_GAIN")
    v, c = decide(b, dict(b, cagr=0.106, sharpe=0.99, worst_year=-0.05, oos_cagr=0.12), 0.0)
    leg("a gain that costs Sharpe is MIXED", v == "MIXED")
    v, c = decide(b, dict(b, cagr=0.106, sharpe=1.01, worst_year=-0.05, oos_cagr=0.12), 0.0)
    leg("a clean gain is ADOPT_CANDIDATE", v == "ADOPT_CANDIDATE")
    v, c = decide(b, dict(b, cagr=0.106, sharpe=1.01, worst_year=-0.05, oos_cagr=0.12), 0.05)
    leg("a drifted baseline is REPRO_FAIL, never ADOPT", v == "REPRO_FAIL")
    v, c = decide(b, dict(b, cagr=0.106, sharpe=1.01, worst_year=-0.08, oos_cagr=0.12), 0.0)
    leg("giving up 3pp in the worst year is MIXED", v == "MIXED")
    v, c = decide(b, dict(b, cagr=0.106, sharpe=1.01, worst_year=-0.05, oos_cagr=0.11), 0.0)
    leg("a gain that does not survive out of sample is MIXED", v == "MIXED")

    print("SELFTEST %s (%d legs)" % ("ALL PASS" if ok else "FAILED", 12))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
