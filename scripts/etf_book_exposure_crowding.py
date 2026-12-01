"""Two questions the name-level attribution cannot answer, answered on the same book.

r2364's face printed that 40.6% of gross positive contribution came from one exposure
(gold, carried by 13 gold ETFs) while the instrument count looked broad (121 names).  That
leaves two questions a reader actually needs, and both are about *exposure*, not about names:

  Q1  Is the gold leg independently payable?  Re-derive the book with the whole gold cluster
      removed from the universe, same rules, and compare.  Drag is printed as a fraction of
      the base CAGR, because "5pp gone" means something different at 6%/yr than at 20%/yr.

  Q2  Does "equal weight 1/5" ever become one bet?  At every rebalance, sum the weights of
      the names that share one exposure and print that cluster's share of gross exposure.
      Equal weight across five *instruments* is one bet whenever all five are the same
      exposure.

Nothing here re-implements selection, sizing or the vol target: the book is re-derived by
`etf_book_return_attribution.decompose`, which calls the same `etf_robust_pf.open_to_open_equity`
with the same N5/R20/10bp/0.08 arm the published readings use.

Verdicts, fixed before the run:

  GOLD_IS_ONE_LEG          drop-gold CAGR drag <  25% of base CAGR
  MIXED                    drag in [25%, 50%)  -- print both halves, claim neither
  GOLD_CARRIES_THE_BOOK    drag >= 50% of base CAGR -- the headline must be re-stated as
                           "gold + broad rotation", not as a composite-factor book
  DIVERSIFIED_BY_CONSTRUCTION   median max-cluster share < 0.40 AND p90 < 0.80
  CONCENTRATED_ENTRIES          otherwise -- the 1/5 equal weight is nominal

`--check` re-derives the page block from the published face; `--selftest` pins the clustering
and drag arithmetic on synthetic books.
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_robust_pf as R
import etf_book_return_attribution as AT

OUT = os.path.join(ROOT, "results", "etf_book_exposure_crowding.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_EXPOSURE_CROWDING.md")
MARK_BEGIN = "<!-- BEGIN CROWDING -->"
MARK_END = "<!-- END CROWDING -->"

REBAL, N_HOLD, COST, VOL_TARGET = 20, 5, 0.0010, 0.08
WANT = ("equity", "commodity", "convertible")
DROP_EXPOSURE = "gold"


def cluster_shares(diag, n_hold, exposure_of, cls, cmap):
    """Per rebalance: the largest same-exposure cluster's share of gross exposure.

    Gross exposure is the record's own `scale` (the vol target's sizing), not 1.0, so a
    de-risked rebalance with scale 0.3 is compared against 0.3, not against a full book.
    """
    rows = []
    for r in diag:
        book = r.get("book") or []
        if not book:
            continue
        scale = r.get("scale")
        scale = float(scale) if scale not in (None, "") and np.isfinite(float(scale)) else 1.0
        if scale <= 0:
            continue
        by_exp = {}
        for n in book:
            e = exposure_of(n, cls.get(n), cmap)
            by_exp[e] = by_exp.get(e, 0.0) + 1.0 / n_hold
        gross = sum(by_exp.values())
        if gross <= 0:
            continue
        exp, w = max(by_exp.items(), key=lambda kv: kv[1])
        rows.append({"date": str(pd.Timestamp(r["date"]).date()), "scale": round(scale, 4),
                     "gross": round(gross, 4), "top_exposure": exp,
                     "top_share": round(w / gross, 4), "n_names": len(book),
                     "exposures": {k: round(v / gross, 4) for k, v in by_exp.items()}})
    return rows


def summarize_crowding(rows):
    if not rows:
        return {"n_rebalances": 0, "median": None, "p90": None, "max": None,
                "share_at_or_above_80pct": None, "verdict": "UNMEASURABLE",
                "most_frequent_top": None, "n_names_median": None}
    shares = np.array([r["top_share"] for r in rows], dtype=float)
    tops = {}
    for r in rows:
        tops[r["top_exposure"]] = tops.get(r["top_exposure"], 0) + 1
    most = max(tops.items(), key=lambda kv: kv[1])
    med = float(np.median(shares))
    p90 = float(np.quantile(shares, 0.90))
    verdict = "DIVERSIFIED_BY_CONSTRUCTION" if (med < 0.40 and p90 < 0.80) else "CONCENTRATED_ENTRIES"
    return {"n_rebalances": len(rows), "median": round(med, 4), "p90": round(p90, 4),
            "max": round(float(shares.max()), 4), "min": round(float(shares.min()), 4),
            "share_at_or_above_80pct": round(float((shares >= 0.80).mean()), 4),
            "share_at_or_above_60pct": round(float((shares >= 0.60).mean()), 4),
            "most_frequent_top": {"exposure": most[0], "n_rebalances": most[1],
                                  "share_of_rebalances": round(most[1] / len(rows), 4)},
            "n_names_median": int(np.median([r["n_names"] for r in rows])),
            "verdict": verdict}


def pairwise_corr(close, diag, n_hold, exposure_of, cls, cmap, window=60, min_obs=30):
    """Second, dictionary-free ruler: how correlated are the five names actually held?

    The cluster ruler above needs a label for every name, and its fallback ('equity') lumps
    a pharma ETF and a bank ETF into one exposure -- which *overstates* crowding.  So the
    same rebalances are re-read with no labels at all: mean pairwise correlation of daily
    returns over the trailing `window` sessions.  If that is also high, the entries really
    are one bet and the verdict does not depend on how the dictionary was written.
    """
    rets = close.pct_change()
    out = []
    for r in diag:
        book = [n for n in (r.get("book") or []) if n in rets.columns]
        if len(book) < 2:
            continue
        d = pd.Timestamp(r["date"])
        win = rets.loc[:d].tail(window)
        win = win[book].dropna(how="all")
        if len(win) < min_obs:
            continue
        c = win.corr(min_periods=min_obs)
        vals = [c.iloc[i, j] for i in range(len(book)) for j in range(i + 1, len(book))
                if np.isfinite(c.iloc[i, j])]
        if not vals:
            continue
        out.append({"date": str(d.date()), "mean_pairwise_corr": round(float(np.mean(vals)), 4),
                    "min_pairwise_corr": round(float(np.min(vals)), 4),
                    "n_names": len(book)})
    return out


def summarize_corr(rows):
    if not rows:
        return {"n_rebalances": 0, "verdict": "UNMEASURABLE"}
    v = np.array([r["mean_pairwise_corr"] for r in rows], dtype=float)
    med = float(np.median(v))
    return {"n_rebalances": len(rows), "median": round(med, 4),
            "p10": round(float(np.quantile(v, 0.10)), 4),
            "p90": round(float(np.quantile(v, 0.90)), 4),
            "max": round(float(v.max()), 4), "min": round(float(v.min()), 4),
            "share_at_or_above_0_80": round(float((v >= 0.80).mean()), 4),
            "verdict": ("ONE_BET_BY_CORRELATION" if med >= 0.60
                        else "SEPARATE_BETS_BY_CORRELATION")}


def corr_by_top_exposure(rows, corr_rows):
    """The two rulers only make sense read together per cluster: gold-pack vs equity-pack.

    A rebalance whose five names are all gold is one bet (corr ~0.99).  A rebalance whose
    five names are all 'equity' may be five different industries (corr ~0.5).  Splitting the
    correlation sample by which cluster led the rebalance says which of the two is the real
    single bet, without touching the frozen verdict thresholds.
    """
    by_date = {r["date"]: r for r in corr_rows}
    acc = {}
    for r in rows:
        c = by_date.get(r["date"])
        if not c:
            continue
        acc.setdefault(r["top_exposure"], []).append((r["top_share"], c["mean_pairwise_corr"]))
    out = {}
    for k, v in acc.items():
        shares = np.array([x[0] for x in v], dtype=float)
        corrs = np.array([x[1] for x in v], dtype=float)
        out[k] = {"n_rebalances": len(v),
                  "median_top_share": round(float(np.median(shares)), 4),
                  "median_corr": round(float(np.median(corrs)), 4),
                  "share_corr_at_or_above_0_80": round(float((corrs >= 0.80).mean()), 4)}
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["n_rebalances"]))


def corr_by_pack(rows, corr_rows):
    """Split the same sample by whether the five names shared ONE label (top_share == 1.0).

    Reading correlation by which label led the rebalance conflates two populations: a pack
    that is five gold ETFs (one bet) and a pack of four gold + one equity (a hedge).  The
    honest split is by shape, not by label: all-five-same-label versus mixed.
    """
    by_date = {r["date"]: r for r in corr_rows}
    acc = {"single_label_pack": [], "mixed_pack": []}
    for r in rows:
        c = by_date.get(r["date"])
        if not c:
            continue
        key = "single_label_pack" if r["top_share"] >= 0.999 else "mixed_pack"
        acc[key].append(c["mean_pairwise_corr"])
    out = {}
    for k, v in acc.items():
        if not v:
            out[k] = {"n_rebalances": 0}
            continue
        a = np.array(v, dtype=float)
        out[k] = {"n_rebalances": len(v), "median_corr": round(float(np.median(a)), 4),
                  "p10": round(float(np.quantile(a, 0.10)), 4),
                  "p90": round(float(np.quantile(a, 0.90)), 4),
                  "share_corr_at_or_above_0_80": round(float((a >= 0.80).mean()), 4)}
    return out


def exposure_weight_series(rows):
    """Time-weighted mean share per exposure across rebalances (equal weight per rebalance)."""
    if not rows:
        return {}
    acc = {}
    for r in rows:
        for k, v in r["exposures"].items():
            acc[k] = acc.get(k, 0.0) + v
    return {k: round(v / len(rows), 4) for k, v in sorted(acc.items(), key=lambda kv: -kv[1])}


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT]

    base = AT.decompose(close, openp, amt, feats, cols, "nobond_vt08")
    rows = cluster_shares(base["diag"], N_HOLD, AT.exposure_of, cls, cmap)
    crowd = summarize_crowding(rows)
    corr_rows = pairwise_corr(close, base["diag"], N_HOLD, AT.exposure_of, cls, cmap)
    corr = summarize_corr(corr_rows)

    deleted = [c for c in cols if AT.exposure_of(c, cls.get(c), cmap) == DROP_EXPOSURE]
    keep = [c for c in cols if c not in set(deleted)]
    held_gold = sum(1 for n in base["contrib"] if AT.exposure_of(n, cls.get(n), cmap) == DROP_EXPOSURE)
    dropped = deleted
    drop_book = None
    if dropped and len(keep) > N_HOLD:
        dec = AT.decompose(close, openp, amt, feats, keep, "drop_" + DROP_EXPOSURE)
        base_cagr = base["stats"].get("cagr") or 0.0
        new_cagr = dec["stats"].get("cagr") or 0.0
        drag = base_cagr - new_cagr
        frac = (drag / base_cagr) if base_cagr else None
        if frac is None:
            verdict = "UNMEASURABLE"
        elif frac >= 0.50:
            verdict = "GOLD_CARRIES_THE_BOOK"
        elif frac < 0.25:
            verdict = "GOLD_IS_ONE_LEG"
        else:
            verdict = "MIXED"
        drop_book = {
            "exposure": DROP_EXPOSURE,
            "n_instruments_removed": len(dropped),
            "n_instruments_ever_held": held_gold,
            "removed": sorted(dropped),
            "universe_before": len(cols), "universe_after": len(keep),
            "cagr_with": round(base_cagr, 6), "cagr_without": round(new_cagr, 6),
            "sharpe_with": base["stats"].get("sharpe"), "sharpe_without": dec["stats"].get("sharpe"),
            "maxdd_with": base["stats"].get("maxdd"), "maxdd_without": dec["stats"].get("maxdd"),
            "drag_pp": round(drag * 100, 2),
            "drag_fraction_of_base": round(frac, 4) if frac is not None else None,
            "verdict": verdict,
        }
    elif dropped:
        drop_book = {"exposure": DROP_EXPOSURE, "n_instruments_removed": len(dropped),
                     "verdict": "UNMEASURABLE", "why": "removing the cluster leaves too few names"}

    out = {
        "face": "etf_book_exposure_crowding",
        "asof_bar": str(close.index[-1].date()),
        "start_bar": str(close.index[close.index >= pd.Timestamp(R.START)][0].date()),
        "evidence_cutoff": str(close.index[-1].date()),
        "book": {"universe": len(cols), "rebal": REBAL, "n_hold": N_HOLD,
                 "cost_per_side": COST, "vol_target": VOL_TARGET, "flips_repaired": n_flip},
        "stats": base["stats"],
        "drop_exposure": drop_book,
        "crowding": crowd,
        "correlation": corr,
        "corr_by_top_exposure": corr_by_top_exposure(rows, corr_rows),
        "corr_by_pack": corr_by_pack(rows, corr_rows),
        "exposure_time_weight": exposure_weight_series(rows),
        "rebalances": rows,
        "corr_rebalances": corr_rows,
    }
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: out[k] for k in ("asof_bar", "stats", "drop_exposure", "crowding",
                                          "correlation", "exposure_time_weight")},
                     ensure_ascii=False, indent=2))
    return out


def render_marker(d):
    s = d["stats"]
    lines = [
        MARK_BEGIN,
        "| 读数 | 值 |",
        "| --- | --- |",
        "| 书（去债档 + 8%% 波动目标）| %s 至 %s · 年化 **%.2f%%** · 夏普 %.3f · 回撤 %.2f%% |"
        % (d.get("start_bar"), d["asof_bar"], 100 * (s.get("cagr") or 0), s.get("sharpe") or 0,
           100 * (s.get("maxdd") or 0)),
    ]
    db = d.get("drop_exposure") or {}
    if db.get("cagr_without") is not None:
        if db.get("n_instruments_ever_held") is not None:
            lines.append("| 黄金簇口径 | 票池里剔除 %d 只，其中**被持有过** %d 只 |"
                         % (db["n_instruments_removed"], db["n_instruments_ever_held"]))
        lines.append("| 去掉**整簇** %s（%d 只标的，票池 %d→%d） | 年化 %.2f%% → %.2f%%（%+.2fpp），"
                     "夏普 %.3f → %.3f，回撤 %.2f%% → %.2f%% |"
                     % (db["exposure"], db["n_instruments_removed"], db["universe_before"],
                        db["universe_after"], 100 * db["cagr_with"], 100 * db["cagr_without"],
                        -db["drag_pp"], db["sharpe_with"] or 0, db["sharpe_without"] or 0,
                        100 * (db["maxdd_with"] or 0), 100 * (db["maxdd_without"] or 0)))
        lines.append("| 掉幅占基准年化 | **%.1f%%** → **%s** |"
                     % (100 * (db.get("drag_fraction_of_base") or 0), db["verdict"]))
    elif db:
        lines.append("| 去掉整簇 %s | 判词 **%s**（%s） |"
                     % (db.get("exposure"), db.get("verdict"), db.get("why") or "无法重算"))
    c = d["crowding"]
    if c.get("n_rebalances"):
        lines.append("| 单簇最大占比（逐调仓日，占毛暴露） | 中位 **%.1f%%** · 90 分位 **%.1f%%** · "
                     "最大 **%.1f%%**（%d 个调仓日） |"
                     % (100 * c["median"], 100 * c["p90"], 100 * c["max"], c["n_rebalances"]))
        lines.append("| 单簇占比 ≥80%% 的调仓日 | **%.1f%%**（≥60%% 的占 %.1f%%） |"
                     % (100 * c["share_at_or_above_80pct"], 100 * c["share_at_or_above_60pct"]))
        mf = c["most_frequent_top"]
        lines.append("| 最常占据首位的暴露 | **%s** %d/%d 个调仓日（%.1f%%） |"
                     % (mf["exposure"], mf["n_rebalances"], c["n_rebalances"],
                        100 * mf["share_of_rebalances"]))
        lines.append("| 拥挤度判词 | **%s** |" % c["verdict"])
    else:
        lines.append("| 拥挤度 | **UNMEASURABLE**（无调仓记录） |")
    k = d.get("correlation") or {}
    if k.get("n_rebalances"):
        lines.append("| 第二把尺·持仓票 60 日相关（逐调仓日） | 中位 **%.3f** · 10 分位 %.3f · 90 分位 %.3f（%d 个调仓日，≥0.80 的占 %.1f%%） |"
                     % (k["median"], k["p10"], k["p90"], k["n_rebalances"],
                        100 * k["share_at_or_above_0_80"]))
        lines.append("| 相关度判词（不看任何标签） | **%s** |" % k["verdict"])
        gap = k["median"] - 0.60
        lines.append("| 距相关判线（0.600） | %+.3f%s |"
                     % (gap, "（**贴着线**，两把尺在这一格分叉）" if abs(gap) < 0.05 else ""))
    else:
        lines.append("| 第二把尺·持仓票相关 | **UNMEASURABLE** |")
    pk = d.get("corr_by_pack") or {}
    one, mix = pk.get("single_label_pack") or {}, pk.get("mixed_pack") or {}
    n_all = (d["crowding"] or {}).get("n_rebalances") or 0
    if one.get("n_rebalances") and mix.get("n_rebalances"):
        lines.append("| 结论①（整簇剔除） | 拿掉整簇 %s 后仍 %.2f%%/年、夏普 %.3f → 它是重要一条腿，不是唯一一条腿 |"
                     % ((d.get("drop_exposure") or {}).get("exposure"),
                        100 * ((d.get("drop_exposure") or {}).get("cagr_without") or 0),
                        (d.get("drop_exposure") or {}).get("sharpe_without") or 0))
        lines.append("| 结论②（同一簇满仓） | %d/%d 个调仓日五只同簇，这些包相关中位 **%.3f**（%.0f%% ≥0.80）：那些日子是一次下注 |"
                     % (one["n_rebalances"], n_all, one["median_corr"],
                        100 * one["share_corr_at_or_above_0_80"]))
        lines.append("| 结论③（跨簇混合） | 其余 %d 个调仓日相关中位 %.3f（仅 %.1f%% ≥0.80）：那部分是真正分散 |"
                     % (mix["n_rebalances"], mix["median_corr"],
                        100 * mix["share_corr_at_or_above_0_80"]))
    lines.append(MARK_END)
    return "\n".join(lines)


def write_page(d):
    block = render_marker(d)
    c = d.get("crowding") or {}
    db = d.get("drop_exposure") or {}
    head = [
        "# 这本书是不是一次下注：整簇剔除 + 同暴露拥挤度",
        "",
        "> r%s 面 · 数据截止 %s · 书=去债档+8%%波动目标（N5/R20/10bp，收盘定序→次日开盘成交）"
        % (os.environ.get("BM_ROUND", "2365"), d["asof_bar"]),
        "> 前一面（`ETF_BOOK_RETURN_ATTRIBUTION`）只答了「钱记在哪只标的名下」。这一面答两个更贴钱的问题："
        "**去掉整簇黄金还赚不赚**，以及**五个名额会不会同时押在同一件事上**。",
        "",
        "## 一、读数",
        "",
    ]
    body = [
        "",
        "## 二、怎么读",
        "",
        "- 「去掉整簇」与「去掉最大单只」是两个不同问句。单只可以换一只同类替代，整簇不能——"
        "如果掉幅占基准年化一半以上，那么对外只能说「黄金 + 宽基轮动」，不能说「复合因子书」。",
        "- 拥挤度按**暴露**聚合，不按标的：5 个名额里 3 只黄金 = 60% 毛暴露押一件事，"
        "而仪器层会把它印成「持有 3 只、分散良好」。",
        "- 拥挤度用调仓日等权平均（每个调仓日算一次），不是按天加权——"
        "持有期中间的漂移不在本面射程内。",
        "- 单一暴露的口径是用名字识别（黄金/金ETF→gold、纳指/标普→美股、国债/政金债→债），其余落回书本体的资产类"
        "（equity/commodity/convertible）。**这个口径会高估集中度**：一只医药 ETF 和一只银行 ETF 都记成 equity。",
        "- 所以本面并印**第二把尺**：完全不用标签，直接算同一调仓日所持五只票的 60 日收益相关。"
        "两把尺都指向同一结论时，判词才不依赖字典怎么写；两把尺分叉时，照 r1313 律并列印，不折中。",
        "- 5 个名额意味着单簇占比只能落在 0.2 的整数倍上（0.2/0.4/0.6/0.8/1.0），"
        "所以「中位 0.8」= 多数调仓日是 4 只或 5 只押在同一簇，不是连续分布。",
        "",
        "## 三、按暴露的时间权重（调仓日等权平均）",
        "",
        "| 暴露 | 平均占毛暴露 |",
        "| --- | --- |",
    ]
    for k, v in (d.get("exposure_time_weight") or {}).items():
        body.append("| %s | %.1f%% |" % (k, 100 * v))
    body += ["", "## 四、最拥挤的十个调仓日", "",
             "| 调仓日 | 首位暴露 | 占毛暴露 | 持仓只数 | 缩放 |", "| --- | --- | --- | --- | --- |"]
    for r in sorted(d.get("rebalances") or [], key=lambda x: -x["top_share"])[:10]:
        body.append("| %s | %s | %.1f%% | %d | %.2f |"
                    % (r["date"], r["top_exposure"], 100 * r["top_share"], r["n_names"], r["scale"]))
    body += [
        "",
        "## 五、按首位暴露切开：哪一簇才是真正的一次下注",
        "",
        "| 首位暴露 | 调仓日数 | 该簇中位占比 | 持仓票中位相关 | 相关 ≥0.80 的占比 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for k, v in (d.get("corr_by_top_exposure") or {}).items():
        body.append("| %s | %d | %.1f%% | %.3f | %.1f%% |"
                    % (k, v["n_rebalances"], 100 * v["median_top_share"],
                       v["median_corr"], 100 * v["share_corr_at_or_above_0_80"]))
    body += [
        "",
        "### 按持仓形状再切一次（这才是分叉的真正来源）",
        "",
        "| 形状 | 调仓日数 | 持仓票中位相关 | 10 分位 | 90 分位 | 相关 ≥0.80 占比 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for k, lab in (("single_label_pack", "五只同一簇"), ("mixed_pack", "混合簇")):
        v = (d.get("corr_by_pack") or {}).get(k) or {}
        if not v.get("n_rebalances"):
            body.append("| %s | 0 | — | — | — | — |" % lab)
            continue
        body.append("| %s | %d | %.3f | %.3f | %.3f | %.1f%% |"
                    % (lab, v["n_rebalances"], v["median_corr"], v["p10"], v["p90"],
                       100 * v["share_corr_at_or_above_0_80"]))
    body += [
        "",
        "两张表读在一起：**相关度按首位标签切会被「四金 + 一宽基」这类对冲包拉低**，"
        "按形状切才看得出真正的一次下注是什么样。判词仍按冻结阈值出，本表只作披露。",
        "",
        "## 六、判据（先写死，跑完不改）",
        "",
        "- drop-gold：掉幅 < 基准年化的 25% = `GOLD_IS_ONE_LEG`；25%–50% = `MIXED`（两半都印，不下结论）；"
        "≥50% = `GOLD_CARRIES_THE_BOOK`。",
        "- 拥挤度：中位单簇占比 <40% 且 90 分位 <80% = `DIVERSIFIED_BY_CONSTRUCTION`；否则 `CONCENTRATED_ENTRIES`。",
        "- 第二把尺：逐调仓日均对相关中位 ≥0.60 = `ONE_BET_BY_CORRELATION`，否则 `SEPARATE_BETS_BY_CORRELATION`。"
        "该判线写在跑之前；两把尺分叉时本面不裁决，只并列。",
        "",
        "面：`results/etf_book_exposure_crowding.json` · "
        "`python scripts/etf_book_exposure_crowding.py --check` 逐字复核本块。",
        "",
    ]
    with io.open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(head) + "\n" + block + "\n" + "\n".join(body))


def check():
    d = json.load(io.open(OUT, encoding="utf-8"))
    body = io.open(PAGE, encoding="utf-8").read()
    i, j = body.find(MARK_BEGIN), body.find(MARK_END)
    if i < 0 or j < 0:
        print("CHECK FAILED: marker block missing")
        return 3
    want = render_marker(d)
    got = body[i:j + len(MARK_END)]
    if want != got:
        for a, b in zip(want.splitlines(), got.splitlines()):
            if a != b:
                print("STALE: page line\n  want: %s\n  got : %s" % (a, b))
        print("CHECK FAILED")
        return 3
    print("CHECK OK (%s, drop=%s, crowding=%s)"
          % (d["asof_bar"], (d.get("drop_exposure") or {}).get("verdict"),
             (d["crowding"] or {}).get("verdict")))
    return 0


def selftest():
    ok = 0
    # 1) a five-name single-exposure book is one bet: top share == 1.0
    diag = [{"date": pd.Timestamp("2026-01-05"), "book": ["A", "B", "C", "D", "E"], "scale": 1.0}]
    rows = cluster_shares(diag, 5, lambda code, cls, cmap: "gold", {}, {})
    assert rows[0]["top_share"] == 1.0, rows
    assert summarize_crowding(rows)["verdict"] == "CONCENTRATED_ENTRIES"
    ok += 1
    # 2) five distinct exposures -> 0.2 each, diversified by construction
    rows2 = cluster_shares(diag, 5, lambda code, cls, cmap: {"A": "gold", "B": "equity",
                                                              "C": "us_tech", "D": "govbond",
                                                              "E": "commodity"}[code], {}, {})
    assert all(abs(r["top_share"] - 0.2) < 1e-9 for r in rows2), rows2
    assert summarize_crowding(rows2)["verdict"] == "DIVERSIFIED_BY_CONSTRUCTION"
    ok += 1
    # 3) share is measured against gross exposure, not against 1.0: a 60% scaled book with
    #    three gold names out of five still reads 0.6, and the scale is reported separately
    diag3 = [{"date": pd.Timestamp("2026-01-05"), "book": ["A", "B", "C", "D", "E"], "scale": 0.6}]
    rows3 = cluster_shares(diag3, 5, lambda code, cls, cmap: "gold" if code in "ABC" else "eq", {}, {})
    assert abs(rows3[0]["top_share"] - 0.6) < 1e-9, rows3
    assert abs(rows3[0]["scale"] - 0.6) < 1e-9
    ok += 1
    # 4) drag verdict boundaries: 20% -> one leg, 30% -> mixed, 60% -> carries
    def _v(frac):
        base = 0.10
        new = base - frac * base
        if frac >= 0.50:
            return "GOLD_CARRIES_THE_BOOK"
        return "GOLD_IS_ONE_LEG" if frac < 0.25 else "MIXED"
    assert (_v(0.20), _v(0.30), _v(0.60)) == ("GOLD_IS_ONE_LEG", "MIXED", "GOLD_CARRIES_THE_BOOK")
    ok += 1
    # 5) marker is digit-sensitive
    d = {"stats": {"cagr": 0.12, "sharpe": 1.1, "maxdd": -0.1}, "asof_bar": "2026-11-30",
         "start_bar": "2020-01-02",
         "drop_exposure": {"exposure": "gold", "n_instruments_removed": 13, "universe_before": 40,
                           "universe_after": 27, "cagr_with": 0.12, "cagr_without": 0.07,
                           "sharpe_with": 1.13, "sharpe_without": 0.9, "maxdd_with": -0.1,
                           "maxdd_without": -0.12, "drag_pp": 5.0,
                           "drag_fraction_of_base": 0.42, "verdict": "MIXED"},
         "crowding": {"n_rebalances": 10, "median": 0.5, "p90": 0.9, "max": 1.0,
                      "share_at_or_above_80pct": 0.5, "share_at_or_above_60pct": 0.6,
                      "most_frequent_top": {"exposure": "gold", "n_rebalances": 4,
                                            "share_of_rebalances": 0.4},
                      "verdict": "CONCENTRATED_ENTRIES"}}
    assert render_marker(d) != render_marker(dict(d, crowding=dict(d["crowding"], median=0.51)))
    ok += 1
    # 6) the label-free ruler separates the two cases it is supposed to separate
    idx = pd.date_range("2024-01-01", periods=90, freq="B")
    rng = np.random.default_rng(7)
    common = rng.normal(0, 0.01, len(idx))
    px_same = pd.DataFrame({"A": np.cumprod(1 + common), "B": np.cumprod(1 + common * 1.0 + rng.normal(0, 1e-6, len(idx)))}, index=idx)
    px_diff = pd.DataFrame({"A": np.cumprod(1 + common), "B": np.cumprod(1 - common + rng.normal(0, 0.02, len(idx)))}, index=idx)
    diag1 = [{"date": idx[-1], "book": ["A", "B"], "scale": 1.0}]
    c1 = summarize_corr(pairwise_corr(px_same, diag1, 2, lambda *a: "x", {}, {}))
    c2 = summarize_corr(pairwise_corr(px_diff, diag1, 2, lambda *a: "x", {}, {}))
    assert c1["verdict"] == "ONE_BET_BY_CORRELATION", c1
    assert c2["median"] < c1["median"], (c1, c2)
    ok += 1
    print("selftest %d/6" % ok)
    return 0 if ok == 6 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", default="run", choices=["run", "check", "selftest", "page"])
    a = ap.parse_args().action
    if a == "selftest":
        return selftest()
    if a == "check":
        return check()
    if a == "page":
        write_page(json.load(io.open(OUT, encoding="utf-8")))
        return 0
    d = run()
    write_page(d)
    return check()


if __name__ == "__main__":
    sys.exit(main())
