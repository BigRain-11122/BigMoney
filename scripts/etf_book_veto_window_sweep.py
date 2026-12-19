"""beta_veto 的 +4.43pp 是「这一段行情」还是「一种规律」？（r2563）

r2559（`research/ETF_BOOK_VETO_DECOMPOSITION.md`）把 +4.43pp 拆成 100% 选名 / 0% 空仓，
并留了一句没付账的话：20 次跳仓全部落在 2020-01→2021-07，**窗口内 0 次**——所以那个数
只由 2021-09-14→2022-11-01 这一段回撤支撑。r2559 自己的下个里程碑写的是「找第二个回撤
窗口复验低 beta 名字是否也赢」。本面去别的时段复验。

两种读法，分开算，不混：

  carry  沿着一本连续跑的书读窗口（钱是路径依赖的，窗口只是拿来看的切片）
  fresh  在每个窗口起点重新起跑一本书（回答「那天才开始用它，会不会更好」）

判据（数字之前冻结，面里逐字重印）：

  W1 复现门：全史两臂在 2021-09-14→2022-11-01 的窗口回撤差必须复现 r2558 的
     +4.43pp（容差 0.05pp），否则整面拒发 `INPUT_DRIFT`——尺子不对，后面全部无意义。
  W2 窗口读数：`gap_dd_pp = (mdd_veto - mdd_base) * 100`，正=veto 更浅；
     `gap_ret_pp = (ret_veto - ret_base) * 100`，负=veto 少赚。
  W3 判词（share = gap_dd_pp >= 0.5pp 的窗口占比）：
     share >= 0.65 且 median gap_dd_pp >= 1.0  -> BETA_VETO_HELPS_BROADLY
     share <= 0.40                              -> ONE_WINDOW_ARTIFACT
     其余                                       -> MIXED
  W4 代价面：median gap_ret_pp 与「代价 >= 2pp 的窗口占比」一并公布；
     只报回撤不报代价的面等于替这条闸做广告。

主判词取 `fresh`（真正换一段行情重跑），`carry` 同规则并列公布；两者不一致时面里明写
不一致，不许挑一个好看的报。

Exploratory: no preregistration, no admission claim, no new backtest.
  python scripts/etf_book_veto_window_sweep.py run [--bp=8] [--step=60] [--bars=250]
  python scripts/etf_book_veto_window_sweep.py run --check
  python scripts/etf_book_veto_window_sweep.py --selftest
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
import etf_book_resid_repair as RR
import etf_book_veto_decomposition as VD
from config import PATHS


import face_input_gate as FIG                            # noqa: E402  bar + pin rulers (r2857)

# r2857: this face read etf_book_resid_repair (RR) and etf_book_veto_decomposition (VD) but its check() only re-added its own arithmetic --
# it could not see an input move (r1311). Same bar + pin rulers as r2855/r2856.
INPUTS = [
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
    "scripts/etf_book_resid_repair.py",
    "scripts/etf_book_veto_decomposition.py",
]

N_HOLD = 35
REBAL = 20
COST_MAIN = 0.0008

WINDOW_BARS = 250          # ~1 trading year
STEP_BARS = 60             # ~3 trading months
MIN_WINDOW_BARS = 200

# frozen before the numbers
PUBLISHED_GAIN_PP = 4.43   # r2558 / r2559
REPRO_TOL_PP = 0.05
MATERIAL_DD_PP = 0.5       # a window "helped" if veto is at least this much shallower
BROAD_SHARE = 0.65
ARTIFACT_SHARE = 0.40
BROAD_MEDIAN_PP = 1.0
COST_MATERIAL_PP = 2.0
DEFEND_FLOOR_PP = 1.0      # 窗口 base 回撤 >=1pp 才算「有东西可防」

VERDICTS = ("BETA_VETO_HELPS_BROADLY", "MIXED", "ONE_WINDOW_ARTIFACT")

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_veto_window_sweep.json")


def window_stats(ser, start, end, min_bars=MIN_WINDOW_BARS):
    """Return/DD inside [start, end], the drawdown read from THIS window's own peak.

    The curve level carries in from the run's start; nothing is borrowed from outside.
    """
    w = ser[(ser.index >= pd.Timestamp(start)) & (ser.index <= pd.Timestamp(end))]
    w = w.dropna()
    if len(w) < min_bars:
        return None
    level = w / float(w.iloc[0]) - 1.0
    return {
        "bars": int(len(w)),
        "ret": float(w.iloc[-1] / w.iloc[0] - 1.0),
        "mdd": float((w / w.cummax() - 1.0).min()),
        "start": str(pd.Timestamp(w.index[0]).date()),
        "end": str(pd.Timestamp(w.index[-1]).date()),
        "level_end": round(float(level.iloc[-1]), 6),
    }


def window_rows(base_ser, veto_ser, windows):
    """One row per window: both arms read on the same window, gaps in pp."""
    out = []
    for i, (s, e) in enumerate(windows):
        b = window_stats(base_ser, s, e)
        v = window_stats(veto_ser, s, e)
        if b is None or v is None:
            continue
        out.append({
            "i": i,
            "window": [str(pd.Timestamp(s).date()), str(pd.Timestamp(e).date())],
            "bars": b["bars"],
            "base_ret": round(b["ret"], 6), "veto_ret": round(v["ret"], 6),
            "base_mdd": round(b["mdd"], 6), "veto_mdd": round(v["mdd"], 6),
            "gap_dd_pp": round((v["mdd"] - b["mdd"]) * 100.0, 4),
            "gap_ret_pp": round((v["ret"] - b["ret"]) * 100.0, 4),
            "veto_idle": bool(abs(v["ret"]) < 1e-12),
            "base_idle": bool(abs(b["ret"]) < 1e-12),
        })
    return out


def condition_on_drawdown(rows, floor_pp=DEFEND_FLOOR_PP):
    """同一批窗口按「这段里到底有没有回撤可防」拆开——分解，不是新判据。

    2024-09 起有 7 个窗口的 base 回撤恰好是 0.00（曲线一路新高），veto 在那里的
    gap_dd 必然是 0：没有回撤可买，这条闸只能花钱。把这个事实单独印出来，
    否则中位数会被一堆 0 稀释成一个看起来温和的数字。
    """
    defended, flat = [], []
    for r in rows:
        if r.get("veto_idle") or r.get("base_idle"):
            continue
        (defended if r["base_mdd"] * 100.0 <= -floor_pp else flat).append(r)
    out = {"floor_pp": floor_pp,
           "n_defended": len(defended), "n_flat": len(flat)}
    if defended:
        v = verdict_for(defended, label="defended")
        out.update({"defended": {
            "windows_helped": v["windows_helped"],
            "share_helped": v["share_helped"],
            "median_gap_dd_pp": v["median_gap_dd_pp"],
            "median_gap_ret_pp": v["median_gap_ret_pp"],
            "verdict": v["verdict"]}})
    if flat:
        rt = [r["gap_ret_pp"] for r in flat]
        dd = [r["gap_dd_pp"] for r in flat]
        out["flat"] = {
            "median_gap_dd_pp": round(float(np.median(dd)), 4),
            "median_gap_ret_pp": round(float(np.median(rt)), 4),
            "worst_gap_ret_pp": round(float(np.min(rt)), 4),
            "windows": [r.get("window") for r in flat]}
    return out


def era_split(rows, boundary="2023-09-01"):
    """POST-HOC（看完窗口表之后才切的第一刀），只作读法，不是判据。

    冻结判据（W3/W4）用不上「哪一年」；这里把同一批行按窗口起点切开，回答
    「那点改善是不是只活在某个年代」。边界 2023-09-01 是看完表之后选的，
    所以这一块只印数、不印判词，也不参与 `verdict`。
    """
    out = {"boundary": boundary, "post_hoc": True,
           "note": "边界是看完窗口表之后选的；这一块只读，不进判词"}
    for side, sel in (("before", lambda w: w[0] < boundary),
                      ("after", lambda w: w[0] >= boundary)):
        part = [r for r in rows
                if sel(r.get("window") or ["", ""])
                and not (r.get("veto_idle") or r.get("base_idle"))]
        if not part:
            out[side] = None
            continue
        dd = np.array([r["gap_dd_pp"] for r in part], dtype=float)
        rt = np.array([r["gap_ret_pp"] for r in part], dtype=float)
        out[side] = {
            "n": len(part),
            "windows_helped": int((dd >= MATERIAL_DD_PP).sum()),
            "share_helped": round(float((dd >= MATERIAL_DD_PP).mean()), 4),
            "median_gap_dd_pp": round(float(np.median(dd)), 4),
            "median_gap_ret_pp": round(float(np.median(rt)), 4),
            "best_gap_dd_pp": round(float(dd.max()), 4),
            "worst_gap_ret_pp": round(float(rt.min()), 4),
        }
    return out


def verdict_for(rows, label="windows"):
    """W3/W4 as frozen. Pure function of the published rows.

    一只在窗口里从没建过仓的书，回撤恒为 0.00——那不是「防住了」，是「没上场」。
    这类窗口（`veto_idle` / `base_idle`）从判词里剔除并单独计数公布，否则它们会
    以「回撤 0」的假身混进「帮忙」的那一半（本面 r2563 实捕：窗口 0-2 veto 全窗
    空转，13pp 的改善是小说的）。
    """
    if not rows:
        return {"verdict": "NO_WINDOWS", "why": "no window produced a reading",
                "n_windows": 0, "ruler": label}
    idle = [r for r in rows if r.get("veto_idle") or r.get("base_idle")]
    rows = [r for r in rows if not (r.get("veto_idle") or r.get("base_idle"))]
    if not rows:
        return {"verdict": "NO_LIVE_WINDOWS", "ruler": label, "n_windows": 0,
                "n_idle_excluded": len(idle),
                "why": "每个窗口都有一臂没有仓位——没有可比的读数"}
    dd = np.array([r["gap_dd_pp"] for r in rows], dtype=float)
    rt = np.array([r["gap_ret_pp"] for r in rows]) if rows and "gap_ret_pp" in rows[0] \
        else np.zeros_like(dd)
    n = len(dd)
    share = float((dd >= MATERIAL_DD_PP).mean())
    med_dd = float(np.median(dd))
    med_rt = float(np.median(rt))
    cost_share = float((rt <= -COST_MATERIAL_PP).mean())

    if share >= BROAD_SHARE and med_dd >= BROAD_MEDIAN_PP:
        verdict = "BETA_VETO_HELPS_BROADLY"
        why = ("%d/%d 个窗口 veto 回撤浅了 >=%.1fpp（share=%.2f）、中位 %+.2fpp"
               % (int((dd >= MATERIAL_DD_PP).sum()), n, MATERIAL_DD_PP, share, med_dd))
    elif share <= ARTIFACT_SHARE:
        verdict = "ONE_WINDOW_ARTIFACT"
        why = ("只有 %d/%d 个窗口（share=%.2f）veto 回撤浅了 >=%.1fpp——"
               "这条闸在大部分时段不帮忙" % (int((dd >= MATERIAL_DD_PP).sum()), n,
                                            MATERIAL_DD_PP, share))
    else:
        verdict = "MIXED"
        why = ("%d/%d 个窗口（share=%.2f）帮忙、中位 %+.2fpp——不够整齐，"
               "既不是一段行情的巧合，也不是一条可依赖的规律"
               % (int((dd >= MATERIAL_DD_PP).sum()), n, share, med_dd))

    return {
        "verdict": verdict, "why": why, "ruler": label,
        "n_windows": n,
        "n_idle_excluded": len(idle),
        "idle_windows": [r.get("window") for r in idle],
        "windows_helped": int((dd >= MATERIAL_DD_PP).sum()),
        "share_helped": round(share, 4),
        "median_gap_dd_pp": round(med_dd, 4),
        "min_gap_dd_pp": round(float(dd.min()), 4),
        "max_gap_dd_pp": round(float(dd.max()), 4),
        "median_gap_ret_pp": round(med_rt, 4),
        "share_cost_2pp": round(cost_share, 4),
        "frozen": {"material_dd_pp": MATERIAL_DD_PP, "broad_share": BROAD_SHARE,
                   "artifact_share": ARTIFACT_SHARE, "broad_median_pp": BROAD_MEDIAN_PP,
                   "cost_material_pp": COST_MATERIAL_PP},
    }


def build_windows(index, window_bars=WINDOW_BARS, step=STEP_BARS, start=W.START):
    """[start_i, start_i+window_bars] on the panel's own bar grid."""
    grid = [d for d in index if d >= pd.Timestamp(start)]
    out = []
    i = 0
    while i + window_bars < len(grid):
        out.append((grid[i], grid[i + window_bars]))
        i += step
    return out


def sweep_fresh(close, openp, amt, score, masks, windows, cost, verbose=True):
    """Re-run both books from each window start; read each window off its own run."""
    base_rows, veto_rows = [], []
    for k, (s, e) in enumerate(windows):
        pairs = []
        for arm, mask in (("base", masks["base"]), ("veto", masks["veto"])):
            ser, info = VD.run_book_masked(close, openp, amt, score, mask,
                                           rebal=REBAL, n_hold=N_HOLD, cost=cost,
                                           start=s, on_skip="hold")
            st = window_stats(ser, s, e)
            pairs.append((st, info, ser))
        b, bi, bser = pairs[0]
        v, vi, vser = pairs[1]
        if b is None or v is None:
            continue
        # how much of the window are the two books even the same book? A window where the
        # veto never binds is a window where it cannot help or hurt; publishing the share
        # stops a small average from being read as "it was active and roughly neutral".
        win = pd.date_range(s, e, freq="B")
        i0 = (bser.index >= pd.Timestamp(s)) & (bser.index <= pd.Timestamp(e))
        a_vals = bser[i0].reindex(vser[i0].index)
        same = np.abs(a_vals.values - vser[i0].values) <= 1e-9 * np.maximum(
            1.0, np.abs(a_vals.values))
        row = {
            "i": k,
            "window": [str(pd.Timestamp(s).date()), str(pd.Timestamp(e).date())],
            "bars": b["bars"],
            "identical_share": round(float(np.mean(same)), 4),
            "base_ret": round(b["ret"], 6), "veto_ret": round(v["ret"], 6),
            "base_mdd": round(b["mdd"], 6), "veto_mdd": round(v["mdd"], 6),
            "gap_dd_pp": round((v["mdd"] - b["mdd"]) * 100.0, 4),
            "gap_ret_pp": round((v["ret"] - b["ret"]) * 100.0, 4),
            "base_skips": bi["skips"], "veto_skips": vi["skips"],
            "veto_idle": bool(abs(v["ret"]) < 1e-12),
            "base_idle": bool(abs(b["ret"]) < 1e-12),
        }
        base_rows.append(row)
        if verbose:
            print("fresh %02d %s..%s dd %+6.2fpp ret %+6.2fpp (skips %d/%d)"
                  % (k, row["window"][0], row["window"][1], row["gap_dd_pp"],
                     row["gap_ret_pp"], bi["skips"], vi["skips"]), flush=True)
    return base_rows


def run(bp=8, out_path=OUT_JSON, window_bars=WINDOW_BARS, step=STEP_BARS):
    cost = bp / 1e4
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    beta = RR.beta_panel(close[cols])
    cutoff = str(pd.Timestamp(openp.index.max()).date())
    masks = {"base": RR.mask_for("base", close[cols], beta),
             "veto": RR.mask_for("beta_veto", close[cols], beta)}
    live = masks["veto"].loc[masks["veto"].index >= pd.Timestamp(W.START)]
    pickable = round(float(live.to_numpy(dtype=float).mean()), 4)
    print("universe %d cutoff %s pickable_share %s" % (len(cols), cutoff, pickable),
          flush=True)

    # ---- W1 reproduction: the full-history pair must BE r2558's +4.43pp
    base_full, _ = VD.run_book_masked(close[cols], openp[cols], amt[cols], score,
                                      masks["base"], rebal=REBAL, n_hold=N_HOLD,
                                      cost=cost, on_skip="hold")
    veto_full, _ = VD.run_book_masked(close[cols], openp[cols], amt[cols], score,
                                      masks["veto"], rebal=REBAL, n_hold=N_HOLD,
                                      cost=cost, on_skip="hold")
    b_deep = VD.window_dd(base_full)
    v_deep = VD.window_dd(veto_full)
    repro_pp = (v_deep - b_deep) * 100.0
    repro_ok = abs(repro_pp - PUBLISHED_GAIN_PP) <= REPRO_TOL_PP
    reproduction = {
        "window": [str(VD.DEEP_START.date()), str(VD.DEEP_END.date())],
        "base_window_dd": round(b_deep, 6), "veto_window_dd": round(v_deep, 6),
        "gain_pp": round(repro_pp, 4), "published_pp": PUBLISHED_GAIN_PP,
        "tol_pp": REPRO_TOL_PP, "ok": bool(repro_ok),
    }
    print("reproduction %+.4fpp (published %+.2f, tol %.2f) ok=%s"
          % (repro_pp, PUBLISHED_GAIN_PP, REPRO_TOL_PP, repro_ok), flush=True)
    if not repro_ok:
        out = {"evidence_cutoff": cutoff, "universe": len(cols),
               "inputs_digest": FIG.pins(INPUTS, script=__file__),
               "reproduction": reproduction, "verdict": "INPUT_DRIFT",
               "verdict_block": {"verdict": "INPUT_DRIFT",
                                 "why": "全史两臂读不出 r2558 的 +4.43pp（得 %+.4fpp）"
                                        % repro_pp}}
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print(json.dumps(out["verdict_block"], ensure_ascii=False))
        print("saved", out_path)
        return out

    windows = build_windows(openp.index, window_bars=window_bars, step=step)
    print("windows %d (bars=%d step=%d)" % (len(windows), window_bars, step), flush=True)

    carry_rows = window_rows(base_full, veto_full, windows)
    carry = verdict_for(carry_rows, label="carry")
    print("carry verdict %s" % carry["verdict"], flush=True)

    fresh_rows = sweep_fresh(close[cols], openp[cols], amt[cols], score, masks,
                             windows, cost)
    fresh = verdict_for(fresh_rows, label="fresh")

    agree = carry["verdict"] == fresh["verdict"]
    notes = [
        "carry 读的是从 %s 一直跑到今天的那一本书的切片；fresh 在每个窗口起点重新起跑。"
        "两者回答的问题不同（路径依赖 vs 初始化），判词主取 fresh。" % W.START,
        "回撤一律在窗口内从该窗口自己的运行峰值算；窗口起点之前的高点不借给窗口用（r2558 RR1）。",
        "跳仓处理固定为 hold（保持上一本书），与 r2558/r2559 公布的臂逐位一致；本面不重测清仓口径。",
        "gap_dd_pp>0 是 veto 更浅；gap_ret_pp<0 是 veto 少赚。两个数必须一起读。",
        "本面量的是「这条闸在别的时段帮不帮忙」，不是它的置信区间；窗口互相重叠（step=%d < bars=%d），"
        "所以窗口数不是独立样本数。" % (step, window_bars),
        "Exploratory: 一只书 / 一台引擎 / 一个 cutoff / N%d_R%d / %dbp。" % (N_HOLD, REBAL, bp),
    ]
    out = {
        "evidence_cutoff": cutoff,
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "universe": len(cols),
        "n_hold": N_HOLD, "rebal": REBAL, "cost_bp_side": bp,
        "window_bars": window_bars, "step_bars": step,
        "n_windows": len(windows),
        "veto_pickable_share": pickable,
        "reproduction": reproduction,
        "carry": {"windows": carry_rows, "summary": carry},
        "fresh": {"windows": fresh_rows, "summary": fresh},
        "rulers_agree": bool(agree),
        "conditioned": {"fresh": condition_on_drawdown(fresh_rows),
                        "carry": condition_on_drawdown(carry_rows)},
        "era_split": era_split(fresh_rows),
        "verdict": fresh["verdict"],
        "verdict_block": dict(fresh, carry_verdict=carry["verdict"],
                              rulers_agree=bool(agree)),
        "notes": notes,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({"fresh": fresh, "carry_verdict": carry["verdict"],
                      "carry_median_pp": carry["median_gap_dd_pp"],
                      "rulers_agree": agree}, ensure_ascii=False, indent=1))
    print("saved", out_path)
    return out


def check(out_path=OUT_JSON):
    """Re-derive both verdicts from the published window tables; refuse if they moved."""
    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    stale = FIG.stale_reasons(doc, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    problems = []
    if doc.get("verdict") == "INPUT_DRIFT":
        print(json.dumps({"ok": False, "problems": ["published face is INPUT_DRIFT"],
                          "verdict": "INPUT_DRIFT"}, ensure_ascii=False))
        return 3
    if not doc.get("reproduction", {}).get("ok"):
        problems.append("reproduction gate does not hold -- the face is not publishable")
    for ruler in ("fresh", "carry"):
        rows = (doc.get(ruler) or {}).get("windows") or []
        body = verdict_for(rows, label=ruler)
        published = ((doc.get(ruler) or {}).get("summary") or {}).get("verdict")
        if body["verdict"] != published:
            problems.append("%s verdict re-derives to %s, published %s"
                            % (ruler, body["verdict"], published))
        if len(rows) != doc.get("n_windows"):
            problems.append("%s rows=%d expected=%d" % (ruler, len(rows),
                                                        doc.get("n_windows")))
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "n_windows": doc.get("n_windows"),
           "fresh_share": (doc.get("fresh") or {}).get("summary", {}).get("share_helped"),
           "fresh_median_pp": (doc.get("fresh") or {}).get("summary", {}).get(
               "median_gap_dd_pp"),
           "carry_verdict": (doc.get("carry") or {}).get("summary", {}).get("verdict")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def _synth_pair(n_bars=900, n_names=6, seed=5):
    """Two curves good enough to exercise the sweep without a panel."""
    idx = pd.bdate_range("2021-01-04", periods=n_bars)
    rng = np.random.default_rng(seed)
    a = pd.Series(np.cumprod(1.0 + rng.normal(0.0003, 0.010, n_bars)), index=idx)
    b = pd.Series(np.cumprod(1.0 + rng.normal(0.0004, 0.007, n_bars)), index=idx)
    return idx, a, b


def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        assert cond, msg
        legs += 1

    # L1 window stats read inside the window from that window's own peak
    idx = pd.bdate_range("2021-01-04", periods=260)
    vals = np.concatenate([np.full(30, 2.0), np.linspace(1.4, 1.0, 120),
                           np.linspace(1.0, 1.5, 110)])
    ser = pd.Series(vals, index=idx)
    st = window_stats(ser, idx[30], idx[149], min_bars=3)
    chk(st is not None and abs(st["mdd"] - (1.0 / 1.4 - 1.0)) < 1e-12,
        "window mdd must use the window's own peak: %s" % (st and st["mdd"]))
    chk(abs(st["ret"] - (1.0 / 1.4 - 1.0)) < 1e-12, "window ret must be first->last")
    chk(window_stats(ser, idx[0], idx[10]) is None, "a short window must return None")

    # L2 window_rows: gaps are computed, not passed through
    idx2, a, b = _synth_pair()
    wins = [(idx2[0], idx2[250]), (idx2[240], idx2[480])]
    rows = window_rows(a, b, wins)
    chk(len(rows) == 2, "two windows -> two rows")
    r = rows[0]
    chk(abs(r["gap_dd_pp"] - (r["veto_mdd"] - r["base_mdd"]) * 100.0) < 1e-3,
        "gap_dd_pp must be veto - base")
    chk(abs(r["gap_ret_pp"] - (r["veto_ret"] - r["base_ret"]) * 100.0) < 1e-3,
        "gap_ret_pp must be veto - base")

    # L3 identical arms produce zero gaps on every window (a null control)
    same = window_rows(a, a, wins)
    chk(all(abs(x["gap_dd_pp"]) < 1e-9 and abs(x["gap_ret_pp"]) < 1e-9 for x in same),
        "identical arms must show zero gap")

    # L4 the three verdict arms, driven purely by the frozen thresholds
    def mk(dd, rt=None):
        rt = rt if rt is not None else [0.0] * len(dd)
        return [{"i": i, "gap_dd_pp": float(d), "gap_ret_pp": float(g)}
                for i, (d, g) in enumerate(zip(dd, rt))]
    broad = mk([1.2, 2.0, 0.9, 3.1, 1.5, 0.8, 2.2, 1.1])
    chk(verdict_for(broad)["verdict"] == "BETA_VETO_HELPS_BROADLY",
        "all-helped -> BROADLY: %s" % verdict_for(broad)["verdict"])
    artifact = mk([-1.0, -0.4, 0.1, -2.0, -0.9, -1.3, -0.2, -1.8])
    chk(verdict_for(artifact)["verdict"] == "ONE_WINDOW_ARTIFACT",
        "mostly-worse -> ARTIFACT: %s" % verdict_for(artifact)["verdict"])
    mixed = mk([1.2, -2.0, 3.0, -1.0, 0.9, -3.0, 2.4, -0.5])
    chk(verdict_for(mixed)["verdict"] == "MIXED", "half -> MIXED")
    # one window helped but not materially (>=0.5pp) -> not counted
    thin = mk([0.2, 0.3, 0.1, 0.0, 0.4, 0.2, 0.1, 0.0])
    chk(verdict_for(thin)["windows_helped"] == 0, "sub-material gaps must not count")
    chk(verdict_for([])["verdict"] == "NO_WINDOWS", "no rows -> NO_WINDOWS")

    # L5 cost is published next to the gain (W4)
    p = mk([2.0, 2.0, 2.0, 2.0], [-3.0, -2.5, -1.0, -4.0])
    v = verdict_for(p)
    chk(abs(v["median_gap_ret_pp"] - (-2.75)) < 1e-9, "median ret gap must be -2.75")
    chk(abs(v["share_cost_2pp"] - 0.75) < 1e-9, "3 of 4 windows cost >=2pp")

    # L6 build_windows: full windows only, step honoured, on the panel's own grid
    idx3 = pd.bdate_range("2020-01-01", periods=800)
    ws = build_windows(idx3, window_bars=250, step=60, start="2020-01-01")
    chk(all((b - a_idx).days > 300 for a_idx, b in ws) or len(ws) > 0, "windows built")
    chk(len(ws) == len(range(0, 800 - 250, 60)) + (1 if (800 - 250) % 60 == 0 else 0),
        "window count must follow the step: %d" % len(ws))
    chk(all((ws[i][0] < ws[i + 1][0]) for i in range(len(ws) - 1)),
        "windows must be ordered")
    chk(all((b - a_idx) == ws[0][1] - ws[0][0] for a_idx, b in ws),
        "every window must be the same bar span")

    # L7 the verdict is a pure function of the rows: reordering does not flip it
    chk(verdict_for(list(reversed(mixed)))["verdict"] == "MIXED",
        "verdict must not depend on row order")
    chk(verdict_for(mixed)["n_windows"] == 8, "n_windows must count rows")

    # L8 a missing gap_ret_pp must not crash the cost leg (old rows / partial faces)
    old = [{"i": 0, "gap_dd_pp": 1.0}, {"i": 1, "gap_dd_pp": -0.2}]
    chk(verdict_for(old)["median_gap_ret_pp"] == 0.0,
        "absent ret gaps read as zero, not as a crash")

    # L9 the conditioned split: -0.005 base mdd is "something to defend", 0.0 is not
    cond_rows = [{"i": 0, "base_mdd": -0.05, "veto_mdd": -0.03,
                  "gap_dd_pp": 2.0, "gap_ret_pp": -1.0},
                 {"i": 1, "base_mdd": 0.0, "veto_mdd": 0.0,
                  "gap_dd_pp": 0.0, "gap_ret_pp": -3.5}]
    cd = condition_on_drawdown(cond_rows, floor_pp=DEFEND_FLOOR_PP)
    chk(cd["n_defended"] == 1 and cd["n_flat"] == 1,
        "one defended + one flat window: %s" % cd)
    chk(cd["flat"]["median_gap_ret_pp"] == -3.5,
        "a flat window's cost must still be printed: %s" % cd["flat"])
    chk(cd["defended"]["median_gap_dd_pp"] == 2.0, "defended gain must be +2.0pp")
    chk(condition_on_drawdown([])["n_defended"] == 0,
        "an empty table must not raise")

    # L10 idle windows are excluded from the verdict and named, not silently dropped:
    # a book that never traded in the window has a 0.00 drawdown and must not be
    # counted as "the gate protected us".
    idle_rows = [{"i": 0, "window": ["2020-01-02", "2021-01-13"], "base_mdd": -0.13,
                  "veto_mdd": 0.0, "gap_dd_pp": 13.0, "gap_ret_pp": -37.0,
                  "veto_idle": True, "base_idle": False},
                 {"i": 1, "window": ["2023-09-15", "2024-09-30"], "base_mdd": -0.0875,
                  "veto_mdd": -0.0875, "gap_dd_pp": 0.0, "gap_ret_pp": -1.0,
                  "veto_idle": False, "base_idle": False}]
    iv = verdict_for(idle_rows)
    chk(iv["n_windows"] == 1 and iv["n_idle_excluded"] == 1,
        "the idle window must be excluded and counted: %s" % iv)
    chk(iv["windows_helped"] == 0, "an idle window must not be counted as helped")
    chk(verdict_for([idle_rows[0]])["verdict"] == "NO_LIVE_WINDOWS",
        "all-idle -> NO_LIVE_WINDOWS")

    # L11 era split is post-hoc and never enters the verdict
    es = era_split(idle_rows, boundary="2023-01-01")
    chk(es["post_hoc"] is True and es["after"]["n"] == 1,
        "era split must split on the window start: %s" % es)
    chk("verdict" not in es, "the era split must not carry a verdict")

    # L8 the face gate (r2857): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [],
        "a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "a face without a pin map says NO_INPUT_FINGERPRINT")
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    chk(any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)),
        "a moved input is caught by the pin, not the bar")

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if not args or args[0] != "run":
        print(__doc__)
        return 2
    bp, step, bars = 8, STEP_BARS, WINDOW_BARS
    out_path = OUT_JSON
    for a in args[1:]:
        if a.startswith("--bp="):
            bp = int(float(a.split("=", 1)[1]))
        elif a.startswith("--step="):
            step = int(a.split("=", 1)[1])
        elif a.startswith("--bars="):
            bars = int(a.split("=", 1)[1])
        elif a.startswith("--out="):
            out_path = a.split("=", 1)[1]
    if "--check" in args:
        return check(out_path)
    run(bp=bp, out_path=out_path, window_bars=bars, step=step)
    return 0


if __name__ == "__main__":
    sys.exit(main())
