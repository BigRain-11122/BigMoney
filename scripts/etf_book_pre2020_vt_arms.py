"""Production-card arms for the pre-2020 window (extends cell A; it does not repeat it).

`scripts/etf_book_pre2020.py` (already in the repo) prices the six-factor composite on
U_pre -- the 224 ETFs that existed before 2020 -- over 2015-2019, on a n_hold x rebal
grid, in cells A/B/C. It answers "does the composite pay before the boom" for the
ALL-CLASS book.

What that face cannot answer, and the only thing this one adds (nothing is
re-implemented -- every number rides etf_composite_pf + etf_robust_pf + etf_equity_alpha):

  * the PRODUCTION CARD's universe: bond-free (equity/commodity/convertible), which is
    what the published 2020+ candidate actually holds (bonds were shown to be a drag on
    the book, not a defence for it);
  * the PRODUCTION CARD's sizing arm: the 8% vol target, which the existing grid does not
    run at all -- so "is the vol target a 2020s artefact?" had no pre-2020 answer;
  * a same-universe equal-weight control plus a 510300 reference in the same window, so
    the pre-2020 number is read against something instead of in isolation (r2157: a
    verdict may not measure one dimension and speak for the other -- the selection arm
    and the sizing arm are therefore reported separately).

Honesty surfaces printed, not buried:
  * universe thinness: eligible names per rebalance (min/median/max) inside the window;
  * the panel is today's listing (survivors): restricting to bars that already exist is
    the operable part of removing "recently listed" look-ahead, it does NOT recover
    delisted ETFs;
  * mom_12_1 needs 12 months of prior bars, so a 2015 start consumes 2014 data;
  * bench file data/basic/csi300.csv starts 2020-01-02 -> the index reference is the
    510300 ETF column, and that substitution is named in the face.

Run: python scripts/etf_book_pre2020_vt_arms.py            (writes results/etf_book_pre2020_vt_arms.{json,md})
     python scripts/etf_book_pre2020_vt_arms.py --selftest (offline, no panel)
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

PRE_START = "2015-01-01"
PRE_END = "2019-12-31"
REBAL, N_HOLD, COST = 20, 5, 0.0010
ARMS = (("pre_base", None), ("pre_vt08", 0.08))
OUT_JSON = os.path.join("results", "etf_book_pre2020_vt_arms.json")
OUT_MD = os.path.join("results", "etf_book_pre2020_vt_arms.md")


def window(ser):
    return ser[(ser.index >= pd.Timestamp(PRE_START)) & (ser.index <= pd.Timestamp(PRE_END))].dropna()


def yearly_map(ser):
    if len(ser) < 2:
        return {}
    y = ser.groupby(ser.index.year).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1)
    return {int(k): round(float(v), 4) for k, v in y.items()}


def bench_column(close):
    for c in close.columns:
        if "510300" in str(c):
            return c
    return None


def selftest():
    """Guards that must be able to speak: window clipping and the yearly map."""
    idx = pd.date_range("2019-12-01", "2020-03-02", freq="D")
    ser = pd.Series(np.linspace(1.0, 1.2, len(idx)), index=idx)
    w = window(ser)
    assert w.index.min() >= pd.Timestamp(PRE_START), w.index.min()
    assert w.index.max() <= pd.Timestamp(PRE_END), w.index.max()
    assert len(w) == 31, len(w)  # 2019-12-01..2019-12-31 inclusive
    ys = yearly_map(pd.Series([1.0, 1.1, 1.2], index=pd.to_datetime(["2019-01-02", "2019-12-31", "2020-12-31"])))
    assert ys == {2019: 0.1, 2020: 0.0}, ys
    print("selftest PASS (2 legs: window clip, yearly map)")


def main():
    if "--selftest" in sys.argv:
        selftest()
        return 0

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    n_pre = sum(1 for c in cols if close[c].dropna().index.min() < pd.Timestamp(PRE_START))
    print("bond-free universe", len(cols), "of which alive before %s:" % PRE_START, n_pre,
          "flips repaired", n_flip, flush=True)

    sc = E.build_score(close[cols], amt[cols], feats)
    win_idx = sc.index[(sc.index >= pd.Timestamp(PRE_START)) & (sc.index <= pd.Timestamp(PRE_END))]

    runs = []
    for label, vt in ARMS:
        ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD,
                                          COST, vol_target=vt, start=PRE_START)
        w = window(ser)
        m = A.stats2(w, label)
        m["turnover_per_year"] = round(turn, 2)
        m["yearly"] = yearly_map(w)
        m["first_pick_date"] = str(w.index.min().date()) if len(w) else None
        runs.append(m)
        print(label, {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}, flush=True)

    # control 1: equal weight of the same bond-free universe, same window
    px = close[cols].ffill()
    ret = px.pct_change()
    ew = ret.mean(axis=1).loc[(ret.index >= pd.Timestamp(PRE_START)) & (ret.index <= pd.Timestamp(PRE_END))]
    ew = ew.dropna()
    ew_curve = (1.0 + ew).cumprod()
    ew_curve = ew_curve / ew_curve.iloc[0]
    ew_m = A.stats2(ew_curve, "pre_ew_universe")
    ew_m["yearly"] = yearly_map(ew_curve)

    # control 2: 510300 as the index reference (csi300.csv starts 2020-01-02)
    bcol = bench_column(close)
    bm_m = {"label": "pre_510300", "note": "bench_file_starts_2020_using_etf_column"}
    if bcol:
        b = close[bcol].ffill()
        b = b[(b.index >= pd.Timestamp(PRE_START)) & (b.index <= pd.Timestamp(PRE_END))].dropna()
        if len(b) > 40:
            bm_m = A.stats2(b / b.iloc[0], "pre_510300")
            bm_m["yearly"] = yearly_map(b / b.iloc[0])
            bm_m["column"] = str(bcol)

    # universe thinness: eligible names at each rebalance inside the window
    rebal_days = list(win_idx[::REBAL])
    counts = []
    for d in rebal_days:
        row = sc.loc[d].dropna() if d in sc.index else pd.Series(dtype=float)
        counts.append(int(len(row)))
    thin = {
        "n_rebalance_decisions": len(rebal_days),
        "eligible_min": min(counts) if counts else 0,
        "eligible_median": int(np.median(counts)) if counts else 0,
        "eligible_max": max(counts) if counts else 0,
        "decisions_with_fewer_than_n_hold": int(sum(1 for c in counts if c < N_HOLD)),
        "first_decision": str(rebal_days[0].date()) if rebal_days else None,
    }

    vt = [r for r in runs if r["label"] == "pre_vt08"][0]
    base = [r for r in runs if r["label"] == "pre_base"][0]
    excess_cagr = None
    dims = {}
    if vt.get("cagr") is not None and ew_m.get("cagr") is not None and base.get("cagr") is not None:
        excess_cagr = round((vt["cagr"] - ew_m["cagr"]) * 100.0, 2)
        # r2157: a verdict may not measure one dimension and speak for the other. The
        # selection arm and the sizing arm answer different questions here -- report both.
        dims = {
            "selection_arm_vs_ew_pp": round((base["cagr"] - ew_m["cagr"]) * 100.0, 2),
            "sizing_arm_vs_ew_pp": excess_cagr,
            "sharpe_base_vs_ew": [base.get("sharpe"), ew_m.get("sharpe")],
            "sharpe_vt_vs_ew": [vt.get("sharpe"), ew_m.get("sharpe")],
            "maxdd_vt_vs_ew_pp": [round(vt.get("maxdd", 0) * 100.0, 2), round(ew_m.get("maxdd", 0) * 100.0, 2)],
        }
    verdict = "UNMEASURED"
    if dims:
        if dims["selection_arm_vs_ew_pp"] > 0:
            verdict = "SELECTION_PAYS_PRE2020"
        elif dims["sizing_arm_vs_ew_pp"] > 0 and dims["sharpe_vt_vs_ew"][0] > dims["sharpe_vt_vs_ew"][1]:
            verdict = "EDGE_IS_RISK_CONTROL_NOT_SELECTION_PRE2020"
        else:
            verdict = "NEITHER_ARM_BEATS_EW_PRE2020"

    face = {
        "evidence_cutoff": PRE_END,
        "window": [PRE_START, PRE_END],
        "extends": {
            "face": "results/etf_book_pre2020.json",
            "why_not_a_repeat": "that face tests the all-class composite on U_pre with no vol "
                                 "target; this one tests the production card's bond-free universe "
                                 "and its 8% sizing arm, with its own controls",
        },
        "rule": {"rebal_days": REBAL, "n_hold": N_HOLD, "cost_per_side": COST,
                 "factors": E.SIGNS, "min_amt": E.MIN_AMT, "min_hist": E.MIN_HIST},
        "universe": {"bond_free_symbols": len(cols), "alive_before_start": n_pre},
        "arms": runs,
        "control_ew_universe": ew_m,
        "control_510300": bm_m,
        "thinness": thin,
        "excess_cagr_pp_vs_ew": excess_cagr,
        "two_dimensions": dims,
        "verdict": verdict,
        "caveats": [
            "universe is today's listing: restricting to symbols with pre-2020 bars removes "
            "'recently listed' look-ahead but does not recover delisted ETFs",
            "mom_12_1 requires 12 months of prior bars, so early-window picks are thinner than "
            "the printed first_decision implies",
            "bench file data/basic/csi300.csv starts 2020-01-02; index reference is the 510300 "
            "ETF column and is named as such",
            "same engine/factors/costs as the published 2020+ face; no parameter is re-tuned "
            "on this window",
        ],
    }
    os.makedirs("results", exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)

    rows = []
    for r in runs + [ew_m, bm_m]:
        rows.append("| %s | %s | %s | %s | %s | %s |" % (
            r.get("label"), r.get("cagr"), r.get("sharpe"), r.get("maxdd"), r.get("vol"), r.get("years")))
    md = ["# ETF 复合书 · 2020 年前窗·生产卡两臂（%s..%s）" % (PRE_START, PRE_END), "",
          "增量面：`results/etf_book_pre2020.json` 已在（全类复合书 × U_pre × 无波动目标）。",
          "本面只补它没有的两件：生产卡的去债宇宙 + 8% 波动目标臂，外加同窗等权/510300 对照。", "",
          "| arm | cagr | sharpe | maxdd | vol | years |", "|---|---|---|---|---|---|"] + rows + [
          "", "判词：**%s**" % verdict,
          "- 裸选股臂（无波动目标）vs 同宇宙等权：年化 %s pp，夏普 %s vs %s" % (
              dims.get("selection_arm_vs_ew_pp"), dims.get("sharpe_base_vs_ew", [None, None])[0],
              dims.get("sharpe_base_vs_ew", [None, None])[1]),
          "- 波动目标臂（8%%）vs 同宇宙等权：年化 %s pp，夏普 %s vs %s，回撤 %s%% vs %s%%" % (
              dims.get("sizing_arm_vs_ew_pp"), dims.get("sharpe_vt_vs_ew", [None, None])[0],
              dims.get("sharpe_vt_vs_ew", [None, None])[1],
              dims.get("maxdd_vt_vs_ew_pp", [None, None])[0], dims.get("maxdd_vt_vs_ew_pp", [None, None])[1]),
          "", "宇宙：%d 只去债标的，其中 %d 只在 %s 之前已有 bar；重平衡决策 %d 次，可选名数 min/median/max = %d/%d/%d，不足 %d 名的决策 %d 次。"
          % (len(cols), n_pre, PRE_START, thin["n_rebalance_decisions"], thin["eligible_min"],
             thin["eligible_median"], thin["eligible_max"], N_HOLD, thin["decisions_with_fewer_than_n_hold"]),
          "",
          "诚实面：票池=今日在市（幸存者）；mom_12_1 需 12 个月前置 bar；指数参照用 510300 ETF 列（csi300.csv 自 2020-01-02 起）。"]
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")

    print("verdict", verdict, "excess_pp", excess_cagr, "->", OUT_JSON, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
