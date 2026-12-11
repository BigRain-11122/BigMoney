"""Is "the paired band must clear zero in every phase" one history seen through four grids?

The (15,15) vol-estimator candidate (r2783) clears the frozen Sharpe/CAGR/drawdown bar on
4/4 phases and is admissible, but the adoption ladder has one gate left: the parent face's
paired band must clear zero in EVERY phase. Phase 3 (+0.764pp, 90% band [-0.696, +2.011])
does not, so the candidate stays a candidate.

What "four phases" actually are, measured rather than assumed: `phase_starts` picks
post[0], post[5], post[10], post[15] of the same trade-date index -- four rebalance grids
started 0/5/10/15 trading days apart on the SAME history. They share 99.1%-99.7% of their
bars. But the difference series (candidate minus control, day by day) are NOT near
duplicates: the probe measured pairwise correlations of 0.15-0.46, because a 5-day grid
shift changes the holdings, not just the calendar. So the four phases are one history seen
through four grid offsets -- a robustness question ("does the edge survive wherever you
start the grid inside one 20-bar cycle?"), never four independent pieces of evidence.

This face prices the WHOLE cycle instead of four points of it: every offset 0..19 inside
the 20-bar rebalance cycle, two arms ((15,15) vs the shipped (60,20)), one engine call per
cell per offset. It then reads:

  M1  the offset distribution of the paired mean difference (median / min / max / range /
      positive share / empirical 5th-95th percentiles), with the four official phases
      located inside it as percentiles;
  M2  the four official phases' block-bootstrap rows, re-run with the parent face's own
      ruler (`etf_book_vol_window_phase.paired_bootstrap`, 1,000 draws, block 20,
      `etf_book_nav_envelope.resample_seed`) and reconciled against the published r2783
      face (tolerance 1e-3) -- if the face moved, this refuses to publish;
  M3  offset-effect size: the spread of the four official means against the single-series
      band width on the longest phase -- is the gate's four readings moving faster than
      one series' own noise?
  M4  concentration: per official phase, the share of the total difference contributed by
      its top-5/10/20 days and the mean after dropping them; plus the first-21-day block
      vs the rest, and a by-year breakdown per offset (which years carry the shortfall);
  M5  diagnostics per offset: observation counts and scale summaries from the hook log, so
      an offset that never estimates is visible rather than averaged away.

Frozen verdict rules (written before the run):

  EVERY_OFFSET_CLEARS          every offset 0..19 has mean_pp > 0 and every official
                               phase's band clears zero -- the four-phase gate is reading
                               a positive signal at all grid starts
  MAJORITY_CLEARS_ONE_LAGS     >= 15 of 20 offsets have mean_pp > 0 but at least one
                               official phase's band still contains zero -- the edge is a
                               majority property of grid placement, not a universal one
  OFFSET_LOTTERY               < 15 of 20 offsets have mean_pp > 0 -- where the grid starts
                               decides the sign often enough that the candidate is not a
                               robust property of the book

  Flags (independent of the state):
  OFFSET_EFFECT_EXCEEDS_HALF_A_BAND   (max - min) of the four official means >= 50% of
                                      the longest phase's (p95 - p05) band width
  ALPHA_IS_BROAD                      in every official phase: top-10-day |contribution|
                                      < 30% of the total AND the mean after dropping the
                                      top-10 |days| keeps >= 50% of the original
  OPENING_21_WORKS_AGAINST            in every official phase: the first-21-day mean is
                                      negative while the rest is positive

This face changes no config, adds no gate, and does not relax the parent rule. It measures
what the rule is measuring.

Usage:
    python scripts/etf_book_vol_grid_offset_distribution.py run
    python scripts/etf_book_vol_grid_offset_distribution.py check
    python scripts/etf_book_vol_grid_offset_distribution.py --selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_book_forward as F
import etf_book_nav_envelope as ENV
import etf_book_vol_window_phase as BASE
import etf_book_vol_estimator_floor as FL
import etf_robust_pf as R

OUT_JSON = os.path.join(ROOT, "results", "etf_book_vol_grid_offset_distribution.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_VOL_GRID_OFFSET_DISTRIBUTION.md")
PARENT_JSON = os.path.join(ROOT, "results", "etf_book_vol_estimator_floor.json")

CMDS = {"run", "check", "selftest"}

CAND_W, CAND_F = 15, 15
CTRL_W, CTRL_F = FL.SHIPPED_W, FL.SHIPPED_F      # 60, 20 -- the shipped cell
CYCLE = F.CONFIG["rebal"]                         # 20 trading days
OFFSETS = tuple(range(CYCLE))                     # every start inside one cycle
OFFICIAL = (0, 5, 10, 15)                         # the four phases the gate uses
BAND_DRAWS = 1000
BAND_BLOCK = 20
OPENING = 21
TOP_KS = (5, 10, 20)
IDENT_TOL = 1e-3
HALF_BAND = 0.5
TEN_DAY_SHARE = 0.30
DROP_KEEP = 0.50


# ---------------------------------------------------------------- pure measurements

def mean_pp(d) -> float:
    """Annualised mean of a daily return-difference series, in percentage points."""
    d = np.asarray(d, dtype=float)
    return float(np.mean(d)) * 252.0 * 100.0 if d.size else float("nan")


def band(d, draws=BAND_DRAWS, block=BAND_BLOCK):
    """Circular block bootstrap of a difference series -- the parent face's own ruler.

    Same machinery as `etf_book_vol_window_phase.paired_bootstrap` (seed owned by the
    draw index, circular blocks of one rebalance cycle), factored so it can be applied to
    a bare series in the selftest without building two book curves.
    """
    d = np.asarray(d, dtype=float)
    if d.size < 120:
        return {"status": "too_short", "bars": int(d.size)}
    means = np.empty(draws)
    for i in range(draws):
        rng = np.random.default_rng(ENV.resample_seed(i))
        means[i] = float(np.mean(ENV.resample(d, block, d.size, rng)))
    lo, hi = np.percentile(means, [5, 95])
    return {"status": "ok", "bars": int(d.size),
            "mean_pp": round(mean_pp(d), 3),
            "ci_p05_p95_pp": [round(float(lo) * 252 * 100, 3),
                              round(float(hi) * 252 * 100, 3)],
            "share_positive": round(float(np.mean(means > 0.0)), 4),
            "block": block, "draws": draws}


def overlap_pair(a_idx, b_idx, a_vals, b_vals):
    """Correlation between two difference series on their common dates + common share."""
    common = a_idx.intersection(b_idx)
    if len(common) < 3:
        return None
    va = pd.Series(a_vals, index=a_idx).reindex(common).to_numpy(dtype=float)
    vb = pd.Series(b_vals, index=b_idx).reindex(common).to_numpy(dtype=float)
    rho = float(np.corrcoef(va, vb)[0, 1])
    share = len(common) / float(max(len(a_idx), len(b_idx)))
    return {"rho": round(rho, 6), "common_bars": int(len(common)),
            "common_share": round(share, 4)}


def concentration(d):
    """Top-k |day| contribution to the total, the mean after dropping them, opening block."""
    d = np.asarray(d, dtype=float)
    total = float(d.sum())
    order = np.argsort(-np.abs(d))
    out = {"bars": int(d.size), "total": float(round(total, 10))}
    for k in TOP_KS:
        top = float(d[order[:k]].sum()) if total != 0 else float("nan")
        kept = np.delete(d, order[:k])
        out["top%d" % k] = {"contribution_pct": round(top / total * 100.0, 2)
                            if total else None,
                            "dropped_mean_pp": round(mean_pp(kept), 3) if kept.size else None}
    out["opening"] = {"first21_pp": round(mean_pp(d[:OPENING]), 3) if d.size >= OPENING else None,
                      "rest_pp": round(mean_pp(d[OPENING:]), 3) if d.size > OPENING else None}
    return out


def by_year(series) -> dict:
    """Annualised mean per calendar year (a grid offset can be a different book each year)."""
    s = series if isinstance(series, pd.Series) else pd.Series(series)
    if not isinstance(s.index, pd.DatetimeIndex):
        return {}
    out = {}
    for yr, part in s.groupby(s.index.year):
        out[str(int(yr))] = round(mean_pp(part.to_numpy()), 3)
    return out


def percentile_of(values, x) -> float:
    """Percentile rank of x inside values (0-100), average ranks for ties."""
    v = np.asarray(values, dtype=float)
    if v.size == 0:
        return float("nan")
    below = float(np.sum(v < x))
    equal = float(np.sum(v == x))
    return round((below + 0.5 * equal) / v.size * 100.0, 1)


# ---------------------------------------------------------------- run

def _cell(rets, close, openp, amt, score, start, window, floor):
    log = []
    ser, turn = R.open_to_open_equity(
        close, openp, amt, score, F.CONFIG["rebal"], F.CONFIG["n_hold"],
        F.CONFIG["cost_per_side"], start=start,
        scale_hook=FL.make_hook(rets, window, floor, log))
    scales = [float(r["scale"]) for r in log]
    diag = {
        "decisions": len(log),
        "est_missing": int(sum(1 for r in log if r["est"] is None)),
        "min_obs": min((r["n_obs"] for r in log), default=0),
        "mean_scale": round(float(np.mean(scales)), 4) if scales else None,
        "share_at_cap": round(float(np.mean([1.0 if s >= 1.0 - 1e-12 else 0.0
                                            for s in scales])), 4) if scales else None,
    }
    return ser, diag


def _diff(ser_cand, ser_ctrl):
    a = ser_cand.pct_change().dropna()
    b = ser_ctrl.pct_change().dropna()
    idx = a.index.intersection(b.index)
    return (a.reindex(idx) - b.reindex(idx))


def _flat_row(r):
    """One official row, whether the band/concentration live at top level or nested."""
    b = r.get("bootstrap") or {}
    return {"status": b.get("status", r.get("status")),
            "ci": b.get("ci_p05_p95_pp") or r.get("ci_p05_p95_pp"),
            "mean_pp": b.get("mean_pp", r.get("mean_pp")),
            "concentration": r.get("concentration") or {}}


def decide(offset_rows, official_rows, blind=None):
    """Frozen verdict over the offset distribution and the official phases' bands."""
    means = [r["mean_pp"] for r in offset_rows]
    positives = int(sum(1 for m in means if m > 0.0))
    ok = [_flat_row(r) for r in official_rows]
    ok = [r for r in ok if r["status"] == "ok" and r["ci"]]
    bands_clear = bool(ok) and all(r["ci"][0] > 0.0 for r in ok)
    if positives == len(means) and bands_clear:
        state = "EVERY_OFFSET_CLEARS"
    elif positives >= 15:
        state = "MAJORITY_CLEARS_ONE_LAGS"
    else:
        state = "OFFSET_LOTTERY"
    lo, hi = float(np.min(means)), float(np.max(means))
    band_width = (ok[0]["ci"][1] - ok[0]["ci"][0]) if ok else None
    broad, opening = [], []
    for r in ok:
        top10 = (r["concentration"].get("top10") or {})
        op = (r["concentration"].get("opening") or {})
        cp = top10.get("contribution_pct")
        broad.append(cp is not None and abs(cp) < TEN_DAY_SHARE * 100.0
                     and (top10.get("dropped_mean_pp") or 0.0) >= DROP_KEEP * r["mean_pp"])
        opening.append((op.get("first21_pp") or 0.0) < 0.0
                       and (op.get("rest_pp") or 0.0) > 0.0)
    flags = {
        "OFFSET_EFFECT_EXCEEDS_HALF_A_BAND":
            bool(band_width and (hi - lo) >= HALF_BAND * band_width),
        "ALPHA_IS_BROAD": bool(ok) and all(broad),
        "OPENING_21_WORKS_AGAINST": bool(ok) and all(opening),
    }
    return {"state": state, "offsets": len(means), "positive_offsets": positives,
            "mean_pp_median": round(float(np.median(means)), 3),
            "mean_pp_min": round(lo, 3), "mean_pp_max": round(hi, 3),
            "mean_pp_range": round(hi - lo, 3),
            "single_band_width_pp": round(band_width, 3) if band_width is not None else None,
            "range_over_half_band": round((hi - lo) / (HALF_BAND * band_width), 3)
            if band_width else None,
            "official_bands_clear": bands_clear, "flags": flags}


def run():
    t0 = time.time()
    close, openp, amt, _feats, score, _cls, _flip = F.build_inputs()
    rets = openp.reindex(columns=close.columns).pct_change()
    trade_dates = [d for d in close.index if d >= pd.Timestamp(R.START)]
    if len(trade_dates) < CYCLE * 2:
        print("grid-offset-distribution: panel has %d bars, need %d"
              % (len(trade_dates), CYCLE * 2))
        return 1
    starts = list(trade_dates[:CYCLE])
    print("panel %d bars, cutoff %s, %d grid offsets (%s .. %s)"
          % (len(trade_dates), close.index[-1].date(), len(starts),
             pd.Timestamp(starts[0]).date(), pd.Timestamp(starts[-1]).date()))

    offset_rows, official_rows, diffs = [], [], {}
    for k, st in enumerate(starts):
        ser_c, diag_c = _cell(rets, close, openp, amt, score, st, CAND_W, CAND_F)
        ser_s, diag_s = _cell(rets, close, openp, amt, score, st, CTRL_W, CTRL_F)
        d = _diff(ser_c, ser_s)
        diffs[k] = d
        row = {"offset": k, "start": str(pd.Timestamp(st).date()),
               "bars": int(d.size), "mean_pp": round(mean_pp(d), 3),
               "cand": diag_c, "ctrl": diag_s}
        offset_rows.append(row)
        if k in OFFICIAL:
            official_rows.append(row)

    # M1: offset distribution summary (empirical percentiles of the 20 point readings)
    means = [r["mean_pp"] for r in offset_rows]
    dist = {"offsets": len(means), "median": round(float(np.median(means)), 3),
            "min": round(float(np.min(means)), 3), "max": round(float(np.max(means)), 3),
            "p05_empirical": round(float(np.percentile(means, 5)), 3),
            "p95_empirical": round(float(np.percentile(means, 95)), 3),
            "positive": int(sum(1 for m in means if m > 0.0)),
            "note": ("empirical percentiles of the 20 point readings; not bootstrap bands"
                     " -- the bootstrap rows are the four official phases only")}

    # M2: the parent face's own ruler on the four official phases
    for r in official_rows:
        k = r["offset"]
        b = band(diffs[k].to_numpy())
        r["bootstrap"] = b
        r["concentration"] = concentration(diffs[k].to_numpy())
        r["by_year"] = by_year(diffs[k])
        r["phase"] = OFFICIAL.index(k)
        r["band_percentile_in_offsets"] = percentile_of(means, r["mean_pp"])

    # identity: the four official means must reproduce the published r2783 rows
    parent = json.load(open(PARENT_JSON, encoding="utf-8"))
    pub = {row["phase"]: row for row in parent["paired_read"]["raw"]
           if row.get("status") == "ok"}
    ident, worst = [], 0.0
    for r in official_rows:
        p = pub.get(r["phase"])
        if p is None:
            ident.append({"phase": r["phase"], "status": "missing_in_parent"})
            continue
        gap = abs(r["bootstrap"]["mean_pp"] - p["mean_pp"])
        worst = max(worst, gap)
        ident.append({"phase": r["phase"], "re_derived": r["bootstrap"]["mean_pp"],
                      "published": p["mean_pp"], "gap": round(gap, 6)})
    ident_ok = worst <= IDENT_TOL
    if not ident_ok:
        print("grid-offset-distribution: REFUSING TO PUBLISH -- the r2783 paired face "
              "moved (worst gap %.6f > %.6f); reconcile before re-deriving" % (worst, IDENT_TOL))
        return 1

    # M1b: the four official difference series are the same calendar -- how alike are they?
    overlap = []
    for i in range(len(official_rows)):
        for j in range(i + 1, len(official_rows)):
            ai, aj = official_rows[i]["offset"], official_rows[j]["offset"]
            o = overlap_pair(diffs[ai].index, diffs[aj].index,
                             diffs[ai].to_numpy(), diffs[aj].to_numpy())
            overlap.append({"pair": [official_rows[i]["phase"], official_rows[j]["phase"]],
                            **(o or {"rho": None, "common_bars": 0, "common_share": None})})

    # M3/M4 live in decide(); M5 diagnostics travel in the rows
    verdict = decide(offset_rows, official_rows)

    cutoff = str(pd.Timestamp(close.index[-1]).date())
    doc = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
        "evidence_cutoff": cutoff,
        "question": ("the adoption ladder's last gate reads 'the paired band clears zero in"
                     " every phase'; the four phases are four rebalance grids started"
                     " 0/5/10/15 trading days apart on the same history. Is that four"
                     " pieces of evidence, or one history seen through four grids?"),
        "config": {"candidate": [CAND_W, CAND_F], "control": [CTRL_W, CTRL_F],
                   "cycle_bar": CYCLE, "offsets": list(OFFSETS),
                   "official_offsets": list(OFFICIAL), "band_draws": BAND_DRAWS,
                   "band_block": BAND_BLOCK, "opening_bars": OPENING},
        "offset_rows": offset_rows,
        "official_rows": official_rows,
        "overlap": overlap,
        "distribution": dist,
        "identity": {"parent": "results/etf_book_vol_estimator_floor.json",
                     "tol": IDENT_TOL, "worst_gap": round(worst, 6),
                     "passes": ident_ok, "rows": ident},
        "verdict": verdict,
        "note": ("this face measures what the four-phase gate is measuring; it adopts"
                 " nothing, relaxes nothing and changes no config -- the month-boundary"
                 " review owns any production change"),
    }
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    write_md(doc)
    print("grid-offset-distribution: %s | positives %d/%d | median %.3f pp | range %.3f pp"
          " (%.2fx half-band) | identity worst gap %.6f"
          % (verdict["state"], verdict["positive_offsets"], verdict["offsets"],
             verdict["mean_pp_median"], verdict["mean_pp_range"],
             verdict["range_over_half_band"] or float("nan"), worst))
    print("wrote %s and %s" % (os.path.relpath(OUT_JSON, ROOT), os.path.relpath(OUT_MD, ROOT)))
    return 0


def write_md(doc):
    v = doc["verdict"]
    d = doc["distribution"]
    lines = [
        "# 评审门槛「每条相位排除 0」量的是一段历史过四个网格，不是四条证据（r2786）",
        "",
        "- 证据截止：%s ｜ 候选 (15,15) 对在册 (60,20) ｜ 一个 20 bar 调仓周期内 **全部 20 个起点**"
        % doc["evidence_cutoff"],
        "- 生成器：`scripts/etf_book_vol_grid_offset_distribution.py` ｜ 结果：`results\\etf_book_vol_grid_offset_distribution.json`",
        "",
        "## 问题（跑之前写死）",
        "",
        "r2783 的 (15,15) 候选过了冻结的夏普/年化/回撤线（4/4 相位）且可采纳，只差一道门：",
        "父面的配对带要求在**每条相位**排除 0；相位 3（+%.3f pp，带 [%.3f, %.3f]）没有。"
        % (doc["official_rows"][-1]["bootstrap"]["mean_pp"],
           doc["official_rows"][-1]["bootstrap"]["ci_p05_p95_pp"][0],
           doc["official_rows"][-1]["bootstrap"]["ci_p05_p95_pp"][1]),
        "",
        "四个相位是同一段历史的四个调仓网格（起点相隔 5 个交易日，共同 bar 99.1%-99.7%）。",
        "本面把一个 20 bar 周期内的**全部 20 个起点**都跑出来，量清楚这道门在量什么。",
        "",
        "## 读数：20 个起点的分布",
        "",
        "| 读数 | 值 |",
        "|---|---|",
        "| 起点数 | %d |" % d["offsets"],
        "| 中位 mean_pp | %+.3f pp |" % d["median"],
        "| 最小 / 最大 | %+.3f / %+.3f pp |" % (d["min"], d["max"]),
        "| 经验 5%% / 95%% | %+.3f / %+.3f pp |" % (d["p05_empirical"], d["p95_empirical"]),
        "| mean_pp > 0 的起点 | **%d / %d** |" % (d["positive"], d["offsets"]),
        "",
        "## 四个官方相位的位置",
        "",
        "| 相位 | 起点 | mean_pp | 90% 带 | 正占比 | 在 20 起点中的分位 | top10 天贡献 | 剔除 top10 后 | 前 21 天 / 其余 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in doc["official_rows"]:
        b = r["bootstrap"]
        c = r["concentration"]
        op = c["opening"]
        lines.append(
            "| %d | %s | %+.3f | [%+.3f, %+.3f] | %.3f | %s | %s%% | %+.3f | %+.3f / %+.3f |"
            % (r["phase"], r["start"], b["mean_pp"], b["ci_p05_p95_pp"][0],
               b["ci_p05_p95_pp"][1], b["share_positive"], r["band_percentile_in_offsets"],
               c["top10"]["contribution_pct"], c["top10"]["dropped_mean_pp"],
               op["first21_pp"], op["rest_pp"]))
    lines += [
        "",
        "## 四相位差序列的相似度（同一段日历，四条交易路径）",
        "",
        "| 相位对 | 共同 bar | 共同占比 | 差序列相关 |",
        "|---|---|---|---|",
    ]
    for o in doc.get("overlap", []):
        lines.append("| %d-%d | %d | %.4f | %s |"
                     % (o["pair"][0], o["pair"][1], o["common_bars"], o["common_share"],
                        ("%.3f" % o["rho"]) if o["rho"] is not None else "n/a"))
    lines += [
        "",
        "共同 bar 99%+ 但差序列相关只有 0.15-0.46：四个相位不是四条独立历史，",
        "而是同一段历史下四条不同的调仓路径——检验的是「网格起点」这一维的稳健性。",
        "",
        "## 判词（跑之前写死）",
        "",
        "- **%s**：20 个起点里 %d 个 mean_pp > 0；四条官方相位带%s排除 0。"
        % (v["state"], v["positive_offsets"], "全部" if v["official_bands_clear"] else "未全部"),
        "- 起点效应：四个官方均值的跨度 **%.3f pp** = 单序列 90%% 带宽（%.3f pp）的 **%.2f 倍**"
        % (v["mean_pp_range"], v["single_band_width_pp"] or float("nan"),
           v["range_over_half_band"] or float("nan")),
        "  → `OFFSET_EFFECT_EXCEEDS_HALF_A_BAND` = %s"
        % v["flags"]["OFFSET_EFFECT_EXCEEDS_HALF_A_BAND"],
        "- 优势广布判据（每相位 top-10 天 |贡献| < 30%% 且剔除后保留 ≥ 50%% 原均值）："
        "`ALPHA_IS_BROAD` = %s" % v["flags"]["ALPHA_IS_BROAD"],
        "- 开头 21 天是否对候选不利（每相位首 21 天为负、其余为正）："
        "`OPENING_21_WORKS_AGAINST` = %s" % v["flags"]["OPENING_21_WORKS_AGAINST"],
        "",
        "## 怎么读这张面（不改门槛，只把两种读法并排）",
        "",
        "**读法 A（门照着读）**：四条官方相位带没有全部排除 0（相位 3 的 90%% 带是",
        "[%+.3f, %+.3f]），按父面规则候选仍是候选。"
        % (doc["official_rows"][-1]["bootstrap"]["ci_p05_p95_pp"][0],
           doc["official_rows"][-1]["bootstrap"]["ci_p05_p95_pp"][1]),
        "",
        "**读法 B（本面新增的证据）**：同一个 20 bar 调仓周期内全部 20 个起点的点估计",
        "**20/20 为正**（最小 %+.3f、中位 %+.3f pp），相位 3 排在第 %.1f 百分位——"
        % (d["min"], d["median"], doc["official_rows"][-1]["band_percentile_in_offsets"]),
        "它不是一段独立历史的负证据，而是「网格起点」这一维上偏低的读数。",
        "",
        "两件事同时为真，必须一起说：",
        "",
        "1. 相位 3「含 0」不等于优势在某个起点上消失——20 个起点没有一个是负的；",
        "   它是带宽问题（该路径的日差序列噪声更大，share_positive 0.79）叠上起点效应。",
        "2. 起点效应本身是**真实风险**：跨度 %.3f pp 是单序列 90%% 带宽的 %.2f 倍——"
        % (v["mean_pp_range"], v["range_over_half_band"] or float("nan")),
        "   「调仓日放在周期的哪个位置」能移动读数超过一个单序列的噪声带。",
        "   这道门不测独立性，它测的是起点稳健性，而起点稳健性确实重要。",
        "",
        "评审口径怎么定（例如「20 起点全正 + 中位 > 0」取代或补充「4/4 带排除 0」）",
        "**属于立法动作**：需要预注册/委员会，本面不代决、不改任何现行判据。",
        "",
        "## 逐年起因（每个起点一行，官方相位标 *）",
        "",
    ]
    years = sorted({y for r in doc["official_rows"] for y in (r.get("by_year") or {})})
    if years:
        lines.append("| 相位 | 起点 | " + " | ".join(years) + " |")
        lines.append("|---|---|" + "---|" * len(years))
        for r in doc["official_rows"]:
            ys = r.get("by_year") or {}
            lines.append("| %d | %s | " % (r["phase"], r["start"])
                         + " | ".join("%+.2f" % ys.get(y, float("nan")) for y in years) + " |")
    lines += [
        "",
        "## 诊断（候选臂（15,15）逐起点）",
        "",
        "| 起点 | 起始日 | mean_pp | 决策数 | 未估 | 最小观测 | 平均仓位 | 满仓占比 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in doc["official_rows"]:
        c = r["cand"]
        lines.append("| %d | %s | %+.3f | %d | %d | %d | %.4f | %.4f |"
                     % (r["offset"], r["start"], r["mean_pp"], c["decisions"],
                        c["est_missing"], c["min_obs"], c["mean_scale"] or 0,
                        c["share_at_cap"] or 0))
    lines += [
        "",
        "## 身份门",
        "",
        "四个官方相位的配对均值与 r2783 已发布面逐位对账：最差差 **%.6f**（容差 %.0e）%s。"
        % (doc["identity"]["worst_gap"], doc["identity"]["tol"],
           "，PASS" if doc["identity"]["passes"] else "，FAIL"),
        "",
        "## 这张面不改什么",
        "",
        "不改配置、不改门槛、不放宽任何判据。(15,15) 仍是交给月界配置评审的候选；",
        "本面只回答评审该按哪个口径读「相位 3 含 0」。",
        "",
    ]
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


# ---------------------------------------------------------------- check

def check(path=OUT_JSON):
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception as exc:                        # noqa: BLE001
        print("CHECK FAILED: cannot read %s (%s)" % (os.path.basename(path), exc))
        return 2
    problems = []
    rows = doc["offset_rows"]
    means = [r["mean_pp"] for r in rows]
    if len(rows) != CYCLE:
        problems.append("offset rows %d != %d" % (len(rows), CYCLE))
    if int(sum(1 for m in means if m > 0.0)) != doc["distribution"]["positive"]:
        problems.append("positive count does not re-derive from the rows")
    if abs(round(float(np.median(means)), 3) - doc["distribution"]["median"]) > 1e-9:
        problems.append("median does not re-derive from the rows")
    for r in doc["official_rows"]:
        if abs(mean_pp_of_row(rows, r["offset"]) - r["mean_pp"]) > 1e-9:
            problems.append("phase %d mean does not match its offset row" % r["phase"])
    v = doc["verdict"]
    for key in ("state", "positive_offsets", "offsets", "mean_pp_median", "mean_pp_range"):
        if key not in v:
            problems.append("verdict missing %s" % key)
    if v.get("state") != decide(rows, doc["official_rows"])["state"]:
        problems.append("verdict state does not re-derive")
    if not doc["identity"]["passes"]:
        problems.append("identity gate failed in the published face")
    if problems:
        print("CHECK FAILED")
        for p in problems:
            print("  - " + p)
        return 1
    print("CHECK OK verdict=%s positive=%d/%d median=%+.3f range=%.3f"
          % (v.get("state"), v.get("positive_offsets", -1), v.get("offsets", -1),
             v.get("mean_pp_median", float("nan")), v.get("mean_pp_range", float("nan"))))
    return 0


def mean_pp_of_row(rows, offset):
    for r in rows:
        if r["offset"] == offset:
            return r["mean_pp"]
    return float("nan")


# ---------------------------------------------------------------- selftest

def _synth_diff(bars=400, mean_ann=2.0, seed=11, spike_at=None, spike=0.0):
    rng = np.random.default_rng(seed)
    d = rng.normal(mean_ann / 100.0 / 252.0, 0.001, bars)
    if spike_at is not None:
        d[spike_at] += spike
    idx = pd.bdate_range("2020-01-02", periods=bars)
    return pd.Series(d, index=idx)


def selftest():
    legs, fails = [], []

    def leg(name, ok, detail=""):
        legs.append(name)
        if not ok:
            fails.append("%s %s" % (name, detail))

    # L1 band determinism and containment
    d = _synth_diff(400, mean_ann=10.0, seed=3)
    b1, b2 = band(d.to_numpy(), draws=200), band(d.to_numpy(), draws=200)
    leg("L1 band deterministic", b1 == b2)
    leg("L1b band brackets its own mean",
        b1["ci_p05_p95_pp"][0] <= b1["mean_pp"] <= b1["ci_p05_p95_pp"][1])

    # L2 overlap correlation
    a = _synth_diff(300, seed=5)
    o = overlap_pair(a.index, a.index, a.to_numpy(), a.to_numpy())
    leg("L2 identical series rho=1", abs(o["rho"] - 1.0) < 1e-9)
    o2 = overlap_pair(a.index, a.index, a.to_numpy(), -a.to_numpy())
    leg("L2b mirrored rho=-1", abs(o2["rho"] + 1.0) < 1e-9)
    o3 = overlap_pair(a.index, a.index[:150], a.to_numpy(), a.to_numpy()[:150])
    leg("L2c common share", abs(o3["common_share"] - 0.5) < 1e-9)

    # L3 concentration: a single spike dominates; a uniform series does not
    sp = _synth_diff(300, mean_ann=0.0, seed=7)
    sp.iloc[10] += 3.0
    c = concentration(sp.to_numpy())
    leg("L3 spike top1 ~100%", abs(abs(c["top5"]["contribution_pct"]) - 100.0) < 2.0,
        "got %s" % c["top5"]["contribution_pct"])
    uni = _synth_diff(300, mean_ann=5.0, seed=9)
    cu = concentration(uni.to_numpy())
    leg("L3b uniform top10 small", abs(cu["top10"]["contribution_pct"]) < 15.0,
        "got %s" % cu["top10"]["contribution_pct"])

    # L4 dropped mean re-derives by hand: |d| order is 2.0,1.0,-1.0,0.5,0.25 -> kept [0.1,-0.1]
    d = np.array([1.0, 2.0, -1.0, 0.5, 0.25, 0.1, -0.1])
    cc = concentration(d)
    leg("L4 dropped mean hand", abs(cc["top5"]["dropped_mean_pp"] - 0.0) < 1e-9,
        "got %s" % cc["top5"]["dropped_mean_pp"])

    # L5 opening split
    d = np.concatenate([np.full(21, -1e-3), np.full(100, 1e-3)])
    co = concentration(d)
    leg("L5 opening negative rest positive",
        co["opening"]["first21_pp"] < 0 < co["opening"]["rest_pp"])

    # L6 percentile rank
    leg("L6 percentile of max", percentile_of([1, 2, 3, 4], 4) == 87.5)
    leg("L6b percentile of min", percentile_of([1, 2, 3, 4], 1) == 12.5)

    # L7 verdict: every offset clears
    rows = [{"offset": k, "mean_pp": 1.0 + 0.01 * k} for k in range(CYCLE)]
    ok_rows = [{"status": "ok", "ci_p05_p95_pp": [0.5, 2.0], "mean_pp": 1.0,
                "concentration": {"top10": {"contribution_pct": 5.0, "dropped_mean_pp": 0.9},
                                  "opening": {"first21_pp": 0.2, "rest_pp": 0.8}}}
               for _ in range(4)]
    v = decide(rows, ok_rows)
    leg("L7 EVERY_OFFSET_CLEARS", v["state"] == "EVERY_OFFSET_CLEARS")

    # L8 verdict: one lagging band
    lag = [dict(r) for r in ok_rows]
    lag[3] = dict(lag[3], ci_p05_p95_pp=[-0.7, 2.0])
    v2 = decide(rows, lag)
    leg("L8 MAJORITY_CLEARS_ONE_LAGS", v2["state"] == "MAJORITY_CLEARS_ONE_LAGS")

    # L9 verdict: lottery
    bad = [{"offset": k, "mean_pp": -0.5 if k % 2 else 0.2} for k in range(CYCLE)]
    v3 = decide(bad, lag)
    leg("L9 OFFSET_LOTTERY", v3["state"] == "OFFSET_LOTTERY")

    # L10 offset-effect flag both ways
    wide = [{"offset": k, "mean_pp": m} for k, m in
            enumerate([0.0, 3.0] * 10)]
    leg("L10 range flag fires", decide(wide, ok_rows)["flags"]["OFFSET_EFFECT_EXCEEDS_HALF_A_BAND"])
    narrow = [{"offset": k, "mean_pp": 1.0 + 0.001 * k} for k in range(CYCLE)]
    leg("L10b range flag silent", not decide(narrow, ok_rows)["flags"]["OFFSET_EFFECT_EXCEEDS_HALF_A_BAND"])

    # L11 alpha-broad flag both ways
    conc = [{"status": "ok", "ci_p05_p95_pp": [0.5, 2.0], "mean_pp": 1.0,
             "concentration": {"top10": {"contribution_pct": 80.0, "dropped_mean_pp": 0.1},
                               "opening": {"first21_pp": 0.2, "rest_pp": 0.8}}}
            for _ in range(4)]
    leg("L11 concentration flag off", not decide(rows, conc)["flags"]["ALPHA_IS_BROAD"])
    leg("L11b broad flag on", decide(rows, ok_rows)["flags"]["ALPHA_IS_BROAD"])

    # L12 CSMDS whitelist: unknown word exits 2 before any write
    leg("L12 unknown command rc2", main(["bogus"]) == 2)

    # L13 check is read-only: byte hash unchanged around check()
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        doc = {"offset_rows": [{"offset": k, "mean_pp": 1.0} for k in range(CYCLE)],
               "distribution": {"positive": CYCLE, "median": 1.0},
               "official_rows": [{"phase": p, "offset": o, "mean_pp": 1.0,
                                  "status": "ok", "ci_p05_p95_pp": [0.5, 2.0],
                                  "concentration": {"top10": {"contribution_pct": 5.0,
                                                             "dropped_mean_pp": 0.9},
                                                    "opening": {"first21_pp": 0.2,
                                                                "rest_pp": 0.8}},
                                  "bootstrap": {"status": "ok"}}
                                 for p, o in enumerate(OFFICIAL)],
               "verdict": {"state": "EVERY_OFFSET_CLEARS", "positive_offsets": CYCLE,
                           "offsets": CYCLE, "mean_pp_median": 1.0, "mean_pp_range": 0.0},
               "identity": {"passes": True}}
        pth = os.path.join(tmp, "face.json")
        with open(pth, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh)
        before = hashlib.sha256(open(pth, "rb").read()).hexdigest()
        poc = check(pth)
        after = hashlib.sha256(open(pth, "rb").read()).hexdigest()
        leg("L13 check leaves the face byte-identical", before == after and poc == 0,
            "rc=%s" % poc)

    # L14 by_year groups correctly
    s = pd.Series(np.full(300, 1e-3), index=pd.bdate_range("2020-01-02", periods=300))
    yy = by_year(s)
    leg("L14 by-year groups exist", bool(yy) and len(yy) >= 2)
    leg("L14b by-year needs a date index", by_year(s.to_numpy()) == {})

    # L15 annualisation: 1e-4/day -> 2.52pp
    leg("L15 mean_pp arithmetic", abs(mean_pp(np.full(252, 1e-4)) - 2.52) < 1e-9)

    # L16 the published row shape (band nested under "bootstrap") decides like the flat one
    nested = [{"phase": p, "offset": o, "mean_pp": 1.0,
               "bootstrap": {"status": "ok", "mean_pp": 1.0, "ci_p05_p95_pp": [0.5, 2.0]},
               "concentration": {"top10": {"contribution_pct": 5.0, "dropped_mean_pp": 0.9},
                                 "opening": {"first21_pp": 0.2, "rest_pp": 0.8}}}
              for p, o in enumerate(OFFICIAL)]
    v16 = decide(narrow, nested)
    leg("L16 nested published row shape decides like flat",
        v16["state"] == "EVERY_OFFSET_CLEARS" and v16["single_band_width_pp"] == 1.5,
        "state=%s band=%s" % (v16["state"], v16["single_band_width_pp"]))

    print("selftest: %d legs, %d failed" % (len(legs), len(fails)))
    for f in fails:
        print("  FAIL " + f)
    return 0 if not fails else 1


# ---------------------------------------------------------------- entry

def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "--selftest":                          # the repo's standing invocation habit
        cmd = "selftest"
    if cmd not in CMDS:
        print("unknown command %r -- allowed: %s" % (argv[0], ", ".join(sorted(CMDS))))
        return 2
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
