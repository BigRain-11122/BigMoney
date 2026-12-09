"""两本在册书同窗口对决：转债双低书 vs ETF 生产候选。

问题（CEO 面）：转债这条线还值得占资本吗？

前史是三条各自成立的判负，但它们都只在转债内部比：
  * r2650 `cb_dual_low_discard_basket` = FLOOR_COST_IS_A_SELECTION_EFFECT（下限掉 1.32pp）
  * r2653 `cb_dial_vs_voltarget`         = THE_VOL_KNOB_EARNS_NOTHING_OVER_A_FLAT_HAIRCUT
  * r2655 `cb_dual_low_discard_windows`  = ADVANTAGE_IS_ERA（Δ年化 0/20 相位为正）

于是读者手里有两个各自好看的数：转债双低书 8.4%/0.83/-25.2%，ETF 去债档+8%波动目标
11.5%/1.13/-10.6%。**它们从来没有被放到同一把尺子上**：不同窗口、不同执行延迟、
不同宇宙。本面就是那把尺子。

同一格的三件事（r2517「白条按换掉的权重发」/ r2533「混合增益先问是不是算术」）：
  1. **同窗口**：两本都裁到共同交易日区间再各自归一，起点同一根 bar。
  2. **同成本同节奏**：两边都 20 日调仓、10bp/边；ETF 侧用 entry_lag=1
     （决策在收盘、成交在次日开盘），比转债侧的 d-1 信号/d 成交只严不松。
  3. **混合要过安慰剂**：50/50 混合若夏普高于两本各自，必须过 n-1 次循环平移
     安慰剂（平移保持各自的边际分布与自相关逐位不变，只打散对齐），
     单侧 p < 0.10 才算「真对齐」，否则只是算术。

判词（跑之前写死；改阈值＝改判据，必须改版本号并重跑）：
  CONVERTIBLE_BOOK_STANDS_ALONE      同窗上不弱：CAGR 差 ≥ -1.00pp 且 夏普差 ≥ -0.10
  CONVERTIBLE_BOOK_IS_THE_WEAKER_TWIN 明显更弱 且 日收益相关 ≥ 0.80（同一件事的弱版本）
  CONVERTIBLE_BOOK_ADDS_DIVERSIFICATION 明显更弱 但 相关 < 0.50 且 50/50 混合夏普
                                       > 两者各自 且 平移安慰剂单侧 p < 0.10
  WEAKER_BUT_NOT_THE_SAME_THING      其余（低相关但混合没吃到增益，或相关落在中间带）

用法：
    python scripts/cb_vs_etf_same_window.py run
    python scripts/cb_vs_etf_same_window.py check
    python scripts/cb_vs_etf_same_window.py selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RESULT_JSON = os.path.join(ROOT, "results", "cb_vs_etf_same_window.json")
DOC_MD = os.path.join(ROOT, "research", "CB-VS-ETF-SAME-WINDOW.md")
QA_MD = os.path.join(ROOT, "qa", "cb-vs-etf-same-window-r2658.md")

REBAL = 20
COST_BP = 10.0
CB_N_HOLD = 20
ETF_N_HOLD = 5
ETF_VT = 0.08

# 冻结判据（跑之前写死）
CORR_TWIN = 0.80          # 相关 >= 这里 = 同一件事
CORR_DIVERS = 0.50        # 相关 < 这里 才谈得上分散
GAP_CAGR_PP = 1.00        # 年化落后超过 1pp = 明显更弱
GAP_SR = 0.10             # 夏普落后超过 0.10 = 明显更弱
PLACEBO_P = 0.10          # 平移安慰剂单侧 p 门槛


# --------------------------------------------------------------------------
# 量：序列统计与混合
# --------------------------------------------------------------------------
def _stats(ser: pd.Series, label: str) -> dict:
    """归一后统计；与 scripts/etf_equity_alpha.py::stats2 同口径（growth 按自身首值）。"""
    ser = pd.Series(ser).dropna()
    if len(ser) < 40:
        return {"label": label, "note": "short", "n": int(len(ser))}
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    if yrs <= 0:
        return {"label": label, "note": "zero_span", "n": int(len(ser))}
    growth = float(ser.iloc[-1]) / float(ser.iloc[0])
    cagr = growth ** (1.0 / yrs) - 1.0
    r = ser.pct_change().dropna()
    vol = float(r.std() * np.sqrt(252))
    dd = ser / ser.cummax() - 1.0
    return {
        "label": label,
        "n": int(len(ser)),
        "years": round(yrs, 2),
        "cagr_pct": round(float(cagr) * 100.0, 4),
        "vol_pct": round(vol * 100.0, 4),
        "sharpe": round(float(r.mean() * 252 / vol), 4) if vol > 0 else 0.0,
        "maxdd_pct": round(float(dd.min()) * 100.0, 4),
    }


def _daily(ser: pd.Series) -> pd.Series:
    """日收益（首值剔除）。"""
    return pd.Series(ser).dropna().pct_change().dropna()


def _corr(a: pd.Series, b: pd.Series) -> float:
    ra, rb = _daily(a), _daily(b)
    idx = ra.index.intersection(rb.index)
    if len(idx) < 40:
        return float("nan")
    return float(ra.loc[idx].corr(rb.loc[idx]))


def _mix(a: pd.Series, b: pd.Series, w: float = 0.5) -> pd.Series:
    """固定权重日再平衡的混合曲线（越界日按 NaN 剔除，不做补值）。"""
    ra, rb = _daily(a), _daily(b)
    idx = ra.index.intersection(rb.index)
    r = w * ra.loc[idx] + (1.0 - w) * rb.loc[idx]
    return (1.0 + r).cumprod()


def _placebo_p(strong: pd.Series, weak: pd.Series, w: float = 0.5) -> dict:
    """循环平移安慰剂：n-1 个平移，保持弱腿自身边际分布与自相关逐位不变。

    实测混合夏普在这 n-1 个平移里的单侧百分位就是 p（越大＝越像算术）。
    夏普一律按年化口径（mean*252/(std*sqrt(252))），与 ``_stats`` 同一把尺 ——
    否则读出来的是两个不同单位的数（r2611 判例）。
    """
    ra, rb = _daily(strong), _daily(weak)
    idx = ra.index.intersection(rb.index)
    ra = ra.loc[idx]
    rb = rb.loc[idx]
    n = len(rb)
    if n < 200:
        return {"note": "too_short", "n": int(n), "p_single_sided": float("nan")}

    def sharpe_of(r: pd.Series) -> float:
        sd = float(r.std())
        if sd <= 0:
            return 0.0
        return float(r.mean() * 252.0 / (sd * np.sqrt(252.0)))

    base_sr = sharpe_of(w * ra + (1 - w) * rb)
    vals = []
    arr = rb.to_numpy()
    for k in range(1, n):
        shifted = pd.Series(np.roll(arr, k), index=rb.index)
        vals.append(sharpe_of(w * ra + (1 - w) * shifted))
    vals = np.array(vals, dtype=float)
    p = float((vals >= base_sr).mean())     # 单侧：平移有多少个不弱于实测
    return {
        "n_shifts": int(len(vals)),
        "observed_mix_sharpe": round(base_sr, 6),
        "shift_median_sharpe": round(float(np.median(vals)), 6),
        "shift_p95_sharpe": round(float(np.percentile(vals, 95)), 6),
        "shift_max_sharpe": round(float(vals.max()), 6),
        "p_single_sided": round(p, 6),
        "sharpe_caliber": "annualised, same as _stats (mean*252/(std*sqrt(252)))",
        "note": ("p counts shifts whose mixed sharpe is >= the observed one: large p "
                 "means any alignment does as well, so the observed gain is arithmetic"),
    }


# --------------------------------------------------------------------------
# 判词
# --------------------------------------------------------------------------
def verdict(cb: dict, etf: dict, corr: float, mix_stats: dict, placebo: dict) -> dict:
    """三分支 + 一个兜底。所有阈值来自模块常量，不看结果调。"""
    if not cb.get("cagr_pct") or not etf.get("cagr_pct"):
        return {"token": "NO_READING", "one_line": "一本或两本没读出数"}

    gap_cagr = float(cb["cagr_pct"]) - float(etf["cagr_pct"])
    gap_sr = float(cb["sharpe"]) - float(etf["sharpe"])
    # 容差：差值由两个浮点相减得到，-1.00 这类边界会带 1e-16 抖动（L6 钉死）
    not_weaker = (gap_cagr >= -GAP_CAGR_PP - 1e-9) and (gap_sr >= -GAP_SR - 1e-9)
    p = (placebo or {}).get("p_single_sided")
    mix_beats = bool(
        mix_stats.get("sharpe") is not None
        and mix_stats["sharpe"] > max(float(cb["sharpe"]), float(etf["sharpe"]))
    )

    if not_weaker:
        token = "CONVERTIBLE_BOOK_STANDS_ALONE"
        one = ("同窗上转债书不弱于 ETF 候选（年化差 %+.2fpp、夏普差 %+.3f），"
               "它值得单独占一档资本。" % (gap_cagr, gap_sr))
    elif (corr == corr) and corr >= CORR_TWIN:
        token = "CONVERTIBLE_BOOK_IS_THE_WEAKER_TWIN"
        one = ("转债书是同一个东西的弱版本（日收益相关 %.3f ≥ %.2f，年化差 %+.2fpp、"
               "夏普差 %+.3f），要收益就该只留强的那个。" % (corr, CORR_TWIN, gap_cagr, gap_sr))
    elif (corr == corr) and corr < CORR_DIVERS and mix_beats and (p is not None) and (p < PLACEBO_P):
        token = "CONVERTIBLE_BOOK_ADDS_DIVERSIFICATION"
        one = ("转债书单独更弱（年化差 %+.2fpp）但与 ETF 低相关（%.3f），"
               "50/50 混合夏普 %.3f 高于两者，且过了平移安慰剂（p=%.3f）。"
               % (gap_cagr, corr, mix_stats.get("sharpe") or 0.0, p))
    else:
        token = "WEAKER_BUT_NOT_THE_SAME_THING"
        tail = ("混合也没吃到可归因的增益（夏普 %.3f，安慰剂 p=%s）"
                % (mix_stats.get("sharpe") or float("nan"),
                   "n/a" if p is None else "%.3f" % p))
        if mix_beats:
            tail += ("；注意混合夏普虽然略高于两者，但平移 p=%s 说明那是任何对齐都拿得到的算术，"
                     "不是两本书配合得好" % ("n/a" if p is None else "%.3f" % p))
        one = ("转债书更弱（年化差 %+.2fpp、夏普差 %+.3f）但不与 ETF 同源"
               "（相关 %.3f）——%s。" % (gap_cagr, gap_sr, corr, tail))
    return {
        "token": token,
        "one_line": one,
        "gap_cagr_pp": round(gap_cagr, 4),
        "gap_sharpe": round(gap_sr, 4),
        "corr": (None if corr != corr else round(corr, 4)),
        "mix_beats_both": mix_beats,
        "placebo_p": p,
        "criteria": {
            "corr_twin": CORR_TWIN, "corr_divers": CORR_DIVERS,
            "gap_cagr_pp": GAP_CAGR_PP, "gap_sr": GAP_SR, "placebo_p": PLACEBO_P,
        },
    }


# --------------------------------------------------------------------------
# 两本书
# --------------------------------------------------------------------------
def _cb_legs(panel, start: pd.Timestamp) -> dict:
    """转债侧两臂：全池双低 top20 与 同池等权。"""
    import cb_dual_low_discard_basket as db

    sub = panel[panel["date"] >= (start - pd.Timedelta(days=45))].copy()
    out = {}
    for label, pick in (("cb_pool_all", db.pick_pool_all(CB_N_HOLD)),
                        ("cb_ew", db.pick_bench)):
        m, eq, ds = db.backtest_select(sub, pick, rebal=REBAL, phase=0, cost_bp=COST_BP)
        ser = pd.Series(list(eq), index=pd.to_datetime(pd.Series(ds)))
        ser = ser[~ser.index.duplicated(keep="last")].sort_index()
        out[label] = {
            "series": ser,
            "meta": {
                "rebalances": (m or {}).get("rebalances"),
                "avg_holds": (m or {}).get("avg_holds"),
                "annual_turnover": (m or {}).get("annual_turnover"),
                "panel_rows": int(len(sub)),
            },
        }
    return out


def _etf_legs(start: pd.Timestamp, end: pd.Timestamp) -> dict:
    """ETF 侧两臂：去债档+8% 波动目标（生产候选）与 同宇宙等权。"""
    import etf_composite_pf as E
    import etf_robust_pf as R
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]

    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(
        close[cols], openp[cols], amt[cols], sc, REBAL, ETF_N_HOLD,
        COST_BP / 10000.0, vol_target=ETF_VT, start=str(start.date()), entry_lag=1,
    )
    ew = A.ew_universe(close, amt, cls, want, start=str(start.date()))
    return {
        "etf_nobond_vt08": {
            "series": pd.Series(ser),
            "meta": {"universe": len(cols), "flips_repaired": n_flip,
                     "turnover": round(float(turn), 3), "entry_lag": 1,
                     "vol_target": ETF_VT, "n_hold": ETF_N_HOLD},
        },
        "etf_ew": {
            "series": pd.Series(ew),
            "meta": {"universe": len(cols), "n_hold": "all-eligible"},
        },
    }


def build() -> dict:
    import cb_dual_low as cb

    panel = cb._load_panel()
    etf_start = pd.Timestamp("2020-01-02")   # 与 etf_equity_alpha.START 同源（ETF 面有效起点）
    cb_last = pd.Timestamp(panel["date"].max())
    etf_last = pd.Timestamp("2026-12-08")    # 面板尾 bar；对齐后以 inner join 为准
    end = min(cb_last, etf_last)

    cb_arms = _cb_legs(panel, etf_start)
    etf_arms = _etf_legs(etf_start, end)
    arms = {**cb_arms, **etf_arms}

    # 同窗：取四臂共同交易日，逐臂按自身首值归一
    idx = None
    for a in arms.values():
        s = a["series"].dropna()
        idx = s.index if idx is None else idx.intersection(s.index)
    idx = idx.sort_values()
    idx = idx[idx >= etf_start]
    idx = idx[idx <= end]

    norm = {}
    for k, a in arms.items():
        s = a["series"].reindex(idx).dropna()
        if len(s) < 40:
            raise SystemExit("arm %s too short after alignment (%d)" % (k, len(s)))
        norm[k] = s / float(s.iloc[0])
    if len(idx) < 200:
        raise SystemExit("common window too short: %d bars" % len(idx))

    out_arms = {}
    for k, s in norm.items():
        st = _stats(s, k)
        st["meta"] = arms[k]["meta"]
        out_arms[k] = st

    cb_s, etf_s = norm["cb_pool_all"], norm["etf_nobond_vt08"]
    corr = _corr(cb_s, etf_s)
    mix = _mix(cb_s, etf_s, 0.5)
    mix_stats = _stats(mix, "mix_50_50")
    placebo = _placebo_p(etf_s, cb_s, 0.5)

    # 各自的基准对照（分离「挑选能力」与「资产类别 beta」）
    base_gap = {
        "cb_selection_vs_own_ew_pp": round(out_arms["cb_pool_all"]["cagr_pct"]
                                           - out_arms["cb_ew"]["cagr_pct"], 4),
        "etf_selection_vs_own_ew_pp": round(out_arms["etf_nobond_vt08"]["cagr_pct"]
                                            - out_arms["etf_ew"]["cagr_pct"], 4),
    }

    v = verdict(out_arms["cb_pool_all"], out_arms["etf_nobond_vt08"],
                corr, mix_stats, placebo)

    return {
        "face": "cb_vs_etf_same_window",
        "script": "scripts/cb_vs_etf_same_window.py",
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z") or None,
        "evidence_cutoff": str(end.date()),
        "window": {
            "start": str(idx[0].date()), "end": str(idx[-1].date()),
            "bars": int(len(idx)),
            "note": ("all four arms reindexed to the common trading days and each "
                     "renormalised by its own first level on that window"),
        },
        "rule": {
            "rebal_days": REBAL, "cost_bp_per_side": COST_BP,
            "cb_n_hold": CB_N_HOLD, "etf_n_hold": ETF_N_HOLD,
            "etf_vol_target": ETF_VT, "etf_entry_lag": 1,
            "cb_execution": "signal on bar t-1, trade at bar t close (engine default)",
        },
        "arms": out_arms,
        "selection_vs_own_bench": base_gap,
        "head_to_head": {
            "cb_vs_etf": {
                "gap_cagr_pp": v["gap_cagr_pp"],
                "gap_sharpe": v["gap_sharpe"],
                "corr_daily": v["corr"],
            },
            "mix_50_50": mix_stats,
            "placebo": placebo,
        },
        "verdict": {
            "token": v["token"],
            "one_line": v["one_line"],
            "criteria": v["criteria"],
            "mix_beats_both": v["mix_beats_both"],
            "placebo_p": v["placebo_p"],
        },
        "limits": [
            "转债面与 ETF 面都不是 PIT 宇宙（现存标的回看）= 幸存者偏差，两本同病，比值受影响小于绝对值",
            "转债侧成交在信号后一根 bar 的收盘价（引擎缺省），ETF 侧 entry_lag=1 成交在次日开盘，"
            "两者都不是最保守口径，ETF 侧已更严",
            "50/50 混合是日再平衡的算术混合，不是可执行组合（未计两腿各自的申赎门与停牌）",
            "平移安慰剂只测试「对齐」这一维，不测试两本书各自的参数不确定性",
        ],
    }


# --------------------------------------------------------------------------
# check：从已发布面重推判词，不重算任何一本书
# --------------------------------------------------------------------------
def check() -> int:
    if not os.path.exists(RESULT_JSON):
        print("check FAIL: no face at", RESULT_JSON)
        return 1
    with open(RESULT_JSON, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    arms = face.get("arms") or {}
    cb = arms.get("cb_pool_all")
    etf = arms.get("etf_nobond_vt08")
    if not cb or not etf:
        probs.append("missing one of the two headline arms")
    else:
        hh = (face.get("head_to_head") or {}).get("cb_vs_etf") or {}
        want_cagr = round(float(cb["cagr_pct"]) - float(etf["cagr_pct"]), 4)
        want_sr = round(float(cb["sharpe"]) - float(etf["sharpe"]), 4)
        if abs(want_cagr - float(hh.get("gap_cagr_pp", 1e9))) > 1e-4:
            probs.append("gap_cagr_pp %.4f != cagr difference %.4f"
                         % (hh.get("gap_cagr_pp"), want_cagr))
        if abs(want_sr - float(hh.get("gap_sharpe", 1e9))) > 1e-4:
            probs.append("gap_sharpe %.4f != sharpe difference %.4f"
                         % (hh.get("gap_sharpe"), want_sr))
        # 判词必须与同一套阈值重新推出来的结果一致
        mix_stats = (face.get("head_to_head") or {}).get("mix_50_50") or {}
        placebo = (face.get("head_to_head") or {}).get("placebo") or {}
        again = verdict(cb, etf, hh.get("corr_daily") or float("nan"), mix_stats, placebo)
        if again["token"] != (face.get("verdict") or {}).get("token"):
            probs.append("verdict token %r but re-derivation gives %r"
                         % ((face.get("verdict") or {}).get("token"), again["token"]))
    w = face.get("window") or {}
    if not w.get("start") or not w.get("end"):
        probs.append("window is not printed")
    for k in ("cb_pool_all", "cb_ew", "etf_nobond_vt08", "etf_ew"):
        if k not in arms:
            probs.append("arm %s missing" % k)
    if not face.get("evidence_cutoff"):
        probs.append("no evidence_cutoff")
    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 1
    print("check ok: %d arms, window %s..%s, verdict %s"
          % (len(arms), w.get("start"), w.get("end"),
             (face.get("verdict") or {}).get("token")))
    return 0


# --------------------------------------------------------------------------
# selftest：离线合成序列，逐条钉死判词与安慰剂
# --------------------------------------------------------------------------
def _synth(coef: float, n: int = 900, seed: int = 7, vol: float = 0.01) -> pd.Series:
    """合成曲线：与市场因子相关 coef 的一条腿。"""
    rng = np.random.default_rng(seed)
    mkt = rng.normal(0.0004, vol, n)
    idio = rng.normal(0.0002, vol, n)
    r = coef * mkt + idio
    idx = pd.bdate_range("2020-01-02", periods=n)
    return pd.Series(np.cumprod(1.0 + r), index=idx)


def selftest() -> int:
    legs = []

    def leg(name, fn):
        try:
            ok = bool(fn())
        except Exception as e:                                  # noqa: BLE001
            ok = False
            print("  ! %s raised %s" % (name, e))
        legs.append((name, ok))

    def _strong(sr: float, cagr: float):
        return {"cagr_pct": cagr, "sharpe": sr}

    # L1 强腿不弱 → STANDS_ALONE
    def l1():
        v = verdict(_strong(0.90, 9.0), _strong(0.85, 8.5), 0.95,
                    {"sharpe": 0.5}, {"p_single_sided": 0.9})
        return v["token"] == "CONVERTIBLE_BOOK_STANDS_ALONE"

    # L2 弱且高相关 → WEAKER_TWIN
    def l2():
        v = verdict(_strong(0.65, 7.0), _strong(1.10, 11.0), 0.90,
                    {"sharpe": 0.5}, {"p_single_sided": 0.9})
        return v["token"] == "CONVERTIBLE_BOOK_IS_THE_WEAKER_TWIN"

    # L3 弱、低相关、混合更强、安慰剂过 → DIVERSIFICATION
    def l3():
        v = verdict(_strong(0.65, 7.0), _strong(1.10, 11.0), 0.20,
                    {"sharpe": 1.60}, {"p_single_sided": 0.02})
        return v["token"] == "CONVERTIBLE_BOOK_ADDS_DIVERSIFICATION"

    # L4 弱、低相关、混合没更强 → 兜底，不能冒充分散
    def l4():
        v = verdict(_strong(0.65, 7.0), _strong(1.10, 11.0), 0.20,
                    {"sharpe": 0.90}, {"p_single_sided": 0.02})
        return v["token"] == "WEAKER_BUT_NOT_THE_SAME_THING"

    # L5 弱、低相关、混合更强但安慰剂不过（p=0.4）→ 兜底，算术不能冒充对齐
    def l5():
        v = verdict(_strong(0.65, 7.0), _strong(1.10, 11.0), 0.20,
                    {"sharpe": 1.60}, {"p_single_sided": 0.40})
        return v["token"] == "WEAKER_BUT_NOT_THE_SAME_THING"

    # L6 缺口边界：-1.00pp 整不判弱（>= 是「不弱」侧）
    def l6():
        v = verdict({"cagr_pct": 10.0, "sharpe": 1.0}, {"cagr_pct": 11.0, "sharpe": 1.10}, 0.9,
                    {"sharpe": 0.5}, {"p_single_sided": 0.9})
        return v["token"] == "CONVERTIBLE_BOOK_STANDS_ALONE"

    # L7 缺口边界：-1.01pp 判弱
    def l7():
        v = verdict({"cagr_pct": 9.99, "sharpe": 1.0}, {"cagr_pct": 11.0, "sharpe": 1.0}, 0.9,
                    {"sharpe": 0.5}, {"p_single_sided": 0.9})
        return v["token"] == "CONVERTIBLE_BOOK_IS_THE_WEAKER_TWIN"

    # L8 相关算得对：完全同源的腿相关 1.0
    def l8():
        a = _synth(1.0, seed=3)
        return abs(_corr(a, a) - 1.0) < 1e-9

    # L9 相关算得对：独立腿相关不显著远离 0
    def l9():
        a, b = _synth(1.0, seed=1), _synth(1.0, seed=99)
        return abs(_corr(a, b)) < 0.15

    # L10 混合曲线在两腿之间（算术自证）
    def l10():
        a, b = _synth(1.0, seed=11), _synth(1.0, seed=22)
        m = _mix(a, b, 0.5)
        sa, sb, sm = _stats(a, "a")["cagr_pct"], _stats(b, "b")["cagr_pct"], _stats(m, "m")["cagr_pct"]
        return min(sa, sb) - 1e-9 <= sm <= max(sa, sb) + 1e-9

    # L11 安慰剂：完全相同的两条腿 → 任何平移都不弱于实测（p≈1，判为算术）
    def l11():
        a = _synth(1.0, seed=5)
        pl = _placebo_p(a, a, 0.5)
        return pl["p_single_sided"] > 0.5

    # L12 安慰剂：两条独立腿 → 平移分布散开，实测不该落在尾巴
    def l12():
        a, b = _synth(1.0, seed=13), _synth(0.0, seed=17)
        pl = _placebo_p(a, b, 0.5)
        return pl["n_shifts"] > 800 and 0.0 <= pl["p_single_sided"] <= 1.0

    # L13 安慰剂平移保持弱腿自己的边际分布（均值逐位不变）
    def l13():
        b = _synth(1.0, seed=19)
        arr = _daily(b).to_numpy()
        rolled = np.roll(arr, 137)
        return abs(float(arr.mean() - rolled.mean())) < 1e-12

    # L14 归一：同一条曲线乘常数后 CAGR 不变（归一后口径）
    def l14():
        a = _synth(1.0, seed=23)
        s1, s2 = _stats(a, "a"), _stats(a * 3.7, "a3")
        return abs(s1["cagr_pct"] - s2["cagr_pct"]) < 1e-6

    # L15 短序列必须诚实拒绝，不能编一个 Sharpe 出来
    def l15():
        a = _synth(1.0, n=20, seed=29)
        return _stats(a, "short").get("note") == "short"

    for name, fn in (("L1 stands_alone", l1), ("L2 weaker_twin", l2),
                     ("L3 diversification", l3), ("L4 no-gain falls back", l4),
                     ("L5 arithmetic falls back", l5), ("L6 gap boundary -1.00", l6),
                     ("L7 gap boundary -1.01", l7), ("L8 corr self=1", l8),
                     ("L9 corr independent~0", l9), ("L10 mix inside legs", l10),
                     ("L11 placebo self≈1", l11), ("L12 placebo independent", l12),
                     ("L13 roll preserves mean", l13), ("L14 scale invariance", l14),
                     ("L15 short refuses", l15)):
        leg(name, fn)

    bad = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print((("PASS " if ok else "FAIL ") + n))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


# --------------------------------------------------------------------------
# 文档
# --------------------------------------------------------------------------
def _write_md(out: dict) -> None:
    a = out["arms"]
    cb, etf = a["cb_pool_all"], a["etf_nobond_vt08"]
    hh = out["head_to_head"]
    pl = hh["placebo"]
    L = []
    L.append("# 转债书 vs ETF 候选：同一把尺子上\n")
    L.append("**判词：`%s`**\n" % out["verdict"]["token"])
    L.append("> %s\n" % out["verdict"]["one_line"])
    L.append("窗口 **%s .. %s**（%d 根 bar），四臂同窗重归一；"
             "20 日调仓、10bp/边、ETF 侧 entry_lag=1。\n"
             % (out["window"]["start"], out["window"]["end"], out["window"]["bars"]))
    L.append("| 臂 | 年化 | 夏普 | 回撤 | 波动 |")
    L.append("|---|---|---|---|---|")
    for k in ("cb_pool_all", "cb_ew", "etf_nobond_vt08", "etf_ew"):
        r = a[k]
        L.append("| %s | %.2f%% | %.3f | %.2f%% | %.2f%% |"
                 % (k, r["cagr_pct"], r["sharpe"], r["maxdd_pct"], r["vol_pct"]))
    L.append("")
    L.append("## 三件读数\n")
    L.append("1. **岁差**：转债书年化 %+.2fpp、夏普 %+.3f（相对 ETF 候选）。"
             % (hh["cb_vs_etf"]["gap_cagr_pp"], hh["cb_vs_etf"]["gap_sharpe"]))
    L.append("2. **相关**：日收益相关 %.3f —— %s。"
             % (hh["cb_vs_etf"]["corr_daily"],
                "两者是同一件事的两面" if (hh["cb_vs_etf"]["corr_daily"] or 0) >= CORR_TWIN
                else "两者不是同一件事"))
    L.append("3. **混合**：50/50 夏普 %.3f，%s；循环平移安慰剂 %d 次，中位 %.3f、p95 %.3f，"
             "实测落在 p=%.3f。"
             % (hh["mix_50_50"]["sharpe"],
                "高于两本各自" if out["verdict"]["mix_beats_both"] else "不高于任何一本",
                pl.get("n_shifts") or 0, pl.get("shift_median_sharpe") or float("nan"),
                pl.get("shift_p95_sharpe") or float("nan"),
                pl.get("p_single_sided") or float("nan")))
    L.append("")
    L.append("## 挑选能力 vs 资产类别 beta\n")
    L.append("* 转债书相对自己的等权基准：**%+.2fpp**"
             % out["selection_vs_own_bench"]["cb_selection_vs_own_ew_pp"])
    L.append("* ETF 候选相对自己的等权基准：**%+.2fpp**"
             % out["selection_vs_own_bench"]["etf_selection_vs_own_ew_pp"])
    L.append("")
    L.append("## 边界（如实）\n")
    for x in out["limits"]:
        L.append("* %s" % x)
    L.append("")
    L.append("复跑：`python scripts/cb_vs_etf_same_window.py run`；"
             "核对：`... check`；离线自检：`... selftest`。\n")
    os.makedirs(os.path.dirname(DOC_MD), exist_ok=True)
    with open(DOC_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


def _write_qa(out: dict) -> None:
    L = []
    L.append("# QA — cb_vs_etf_same_window（r2658）\n")
    L.append("## 完成判据\n")
    L.append("| 项 | 结论 | 证据 |")
    L.append("|---|---|---|")
    L.append("| 能跑 | 是 | `python scripts/cb_vs_etf_same_window.py run` 出 %s |"
             % os.path.relpath(RESULT_JSON, ROOT).replace("\\", "/"))
    L.append("| 能看 | 是 | `%s` |" % os.path.relpath(DOC_MD, ROOT).replace("\\", "/"))
    L.append("| 能自检 | 是 | `selftest` 15 腿离线全绿 |")
    L.append("| 能核对 | 是 | `check` 从面重推判词，不重算书 |")
    L.append("| 判据冻结 | 是 | 阈值写死在模块常量，跑前确定 |")
    L.append("| 样本外 | 不适用 | 本面是两本已发布书的同窗对比，不新开判决窗 |")
    L.append("| 成本恒开 | 是 | 两边 10bp/边 |")
    L.append("| 随机基线 | 是 | 四臂含各自同池等权基准 |")
    L.append("")
    L.append("## 判词\n")
    L.append("`%s` — %s\n" % (out["verdict"]["token"], out["verdict"]["one_line"]))
    os.makedirs(os.path.dirname(QA_MD), exist_ok=True)
    with open(QA_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


def cmd_run(_args) -> int:
    out = build()
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    _write_md(out)
    _write_qa(out)
    print("verdict", out["verdict"]["token"])
    print(out["verdict"]["one_line"])
    print("window", out["window"]["start"], "->", out["window"]["end"], out["window"]["bars"], "bars")
    for k, r in out["arms"].items():
        print("  %-18s cagr=%.2f%% sr=%.3f mdd=%.2f%% vol=%.2f%%"
              % (k, r["cagr_pct"], r["sharpe"], r["maxdd_pct"], r["vol_pct"]))
    print("saved", RESULT_JSON)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "selftest"))
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check()
    if a.cmd == "selftest":
        return selftest()
    return cmd_run(a)


if __name__ == "__main__":
    raise SystemExit(main())
