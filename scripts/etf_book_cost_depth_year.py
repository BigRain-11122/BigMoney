#!/usr/bin/env python
"""ETF book cost by calendar year AND by walk depth: which thin year does the depth kill?

Why: r2465 showed the cost is not a flat tax -- its weight against that year's own gross swings from
2.9% (2025, gross +44.97%) to 53.6% (2026 part-year, gross +2.52%). r2462/r2463 showed a fill is not
one quotation step: one grid costs 3.53 bp/side, two 8.60, three 13.67, and even three keep the book
above the +2%/yr keep line. Neither face answers the combined question a reader actually asks:
**in the thin year, does one more grid turn that year into a loser?** This face crosses the two
axes: one row per calendar year, one column per depth k, reading (a) how much of THAT year's own
gross the cost eats and (b) whether that year's net return is still positive.

Reuse, not reimplementation (r2467):
  - panel prep, per-name quoted width and depth rule = `etf_book_grid_ladder` / `etf_book_grid_floor`
    (k=1 is r2462's rule verbatim; C1' pins that identity in selftest);
  - year returns / decision-year attribution / arithmetic band = `etf_book_cost_year_split`
    (r2465: two readings need not agree, but must sit in the same arithmetic band).

Usage:
  python scripts/etf_book_cost_depth_year.py run        # rebuild results/etf_book_cost_depth_year.json
  python scripts/etf_book_cost_depth_year.py check      # 0 ok / 3 STALE / 4 real mismatch
  python scripts/etf_book_cost_depth_year.py selftest
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_book_cost_year_split as Y                # noqa: E402  (year returns, attribution, band)
import etf_book_grid_floor as F                    # noqa: E402  (per-name quoted width, one impl)
import etf_book_grid_ladder as L                    # noqa: E402  (panel, depth rule, charge_k)
import etf_robust_pf as R                           # noqa: E402  (production engine)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_cost_depth_year.json")
PAGE = os.path.join(ROOT, "research", "ETF-BOOK-COST-DEPTH-YEAR.md")
LADDER_FACE = os.path.join(ROOT, "results", "etf_book_grid_ladder.json")
DAILY = os.path.join(ROOT, "data", "daily")

N_HOLD, REBAL, VOL_TARGET = 5, 20, 0.08
START = "2020-01-01"
DEPTHS = tuple(L.LADDER_K)              # (1, 2, 3)
ASSUMED_SIDE_BP = L.ASSUMED_SIDE_BP

# frozen in research/PREREG-20261204-ETF-BOOK-COST-DEPTH-YEAR.md §3/§4
SHARE_WARN_PCT = 10.0
SHARE_BAD_PCT = 50.0
MONO_TOL_PP = 0.01
BAND_LO = 0.95
BAND_PATH_TOL_PP = 0.05          # return-point slack for the depth run's own path (disclosed, §8)

PAGE_BEGIN = "<!-- COST-DEPTH-YEAR:begin -->"
PAGE_END = "<!-- COST-DEPTH-YEAR:end -->"


# ------------------------------------------------------------------ verdict
def verdict_of(rows):
    """Frozen order from prereg §3 (first match wins). Empty evidence never certifies cheap."""
    cells = []
    for r in rows:
        for k in DEPTHS:
            c = (r.get("cells") or {}).get(str(k))
            if c:
                cells.append((r["year"], k, c))
    if any(c.get("share_pct") is not None and c["share_pct"] >= 100.0 for _y, _k, c in cells):
        return "DEPTH_COST_EXCEEDS_A_YEAR"
    deepest = str(DEPTHS[-1])
    if any((r.get("cells") or {}).get(deepest, {}).get("net_pct") is not None
           and (r.get("cells") or {})[deepest]["net_pct"] < 0.0
           and (r.get("gross_pct") or 0.0) > 0.0 for r in rows):
        return "DEPTH_TURNS_THIN_YEAR_NEGATIVE"
    if any(c.get("share_pct") is not None and c["share_pct"] > SHARE_BAD_PCT
           for _y, _k, c in cells):
        return "DEPTH_EATS_HALF_A_YEAR"
    shares = [c["share_pct"] for _y, _k, c in cells if c.get("share_pct") is not None]
    if shares and all(s <= SHARE_WARN_PCT for s in shares):
        return "DEPTH_UNDER_TENTH_ALL"
    return "DEPTH_BETWEEN_TENTH_AND_HALF"


def first_k_negative(row):
    """Shallowest measured depth at which this year's net return turns negative (None if never)."""
    for k in DEPTHS:
        c = (row.get("cells") or {}).get(str(k)) or {}
        if c.get("net_pct") is not None and c["net_pct"] < 0.0:
            return k
    return None


def step_pp(row):
    """How much of THAT year's own gross each extra grid eats, versus the rung before it.

    r2467 wrote "每加一格多吃 32–33 pp" as prose. A prose number is not re-derivable: it drifts the
    moment a bar lands. This turns it into a column the face recomputes, so `check` catches a stale
    prose figure the same way it catches a stale share. k=1 has no predecessor, so it carries no step.
    """
    out, prev_share, prev_cost = {}, None, None
    for k in DEPTHS:
        c = (row.get("cells") or {}).get(str(k)) or {}
        if prev_share is not None:
            out[str(k)] = {
                "share_pp": (None if c.get("share_pct") is None
                             else round(c["share_pct"] - prev_share, 2)),
                "cost_pp": (None if c.get("cost_pp") is None
                            else round(c["cost_pp"] - prev_cost, 3)),
            }
        prev_share = c.get("share_pct")
        prev_cost = c.get("cost_pp")
    return out


def monotone_violations(rows, tol=MONO_TOL_PP):
    """Depth must not make a year cheaper. Tolerance covers the weight path drifting with cost."""
    out = []
    for r in rows:
        vals = [((r.get("cells") or {}).get(str(k)) or {}).get("cost_pp") for k in DEPTHS]
        vals = [v for v in vals if v is not None]
        for a, b, k in zip(vals, vals[1:], DEPTHS[1:]):
            if b < a - tol:
                out.append({"year": r["year"], "k": k, "prev": a, "value": b})
    return out


def band_out(rows):
    """r2465 C4' band, applied per (year, depth): a fill booked to the wrong year lands outside.

    The upper bound is `1 + that year's cost-free gross`, which is exact only when the run is the
    same weight path. A depth run is NOT the cost-free path (cost moves NAV, hence weights), so its
    own gross differs by a few hundredths of a point; BAND_PATH_TOL_PP absorbs that and nothing
    more -- a fill booked to the wrong year shows up as tens of points, not hundredths (prereg §8).
    """
    out = []
    for r in rows:
        for k in DEPTHS:
            c = (r.get("cells") or {}).get(str(k)) or {}
            cp, cs = c.get("cost_pp"), c.get("cost_pp_series")
            g = r.get("gross_pct")
            if cp and cs is not None and g is not None:
                x = cs / cp
                upper = (1.0 + g / 100.0) * (1.0 + BAND_PATH_TOL_PP / 100.0)
                if not (BAND_LO <= x <= upper + 1e-12):
                    out.append({"year": r["year"], "k": k, "ratio": round(x, 4),
                                "band": [BAND_LO, round(upper, 5)]})
    return out


def band_excess_pp(rows):
    """How far above `1 + gross` the two rulers actually sit, in return points (disclosure only)."""
    worst = 0.0
    for r in rows:
        for k in DEPTHS:
            c = (r.get("cells") or {}).get(str(k)) or {}
            cp, cs = c.get("cost_pp"), c.get("cost_pp_series")
            g = r.get("gross_pct")
            if cp and cs is not None and g is not None:
                worst = max(worst, (cs / cp - (1.0 + g / 100.0)) * 100.0)
    return round(worst, 5)


def completeness(pairs, n_rebal):
    """Every rebalance lands in exactly one year, and the years keep every fraction."""
    total = sum(f for _d, f in pairs)
    by = Y.attribute(pairs)
    return {"n_rebal": n_rebal, "n_attributed": len(pairs),
            "sum_gap": abs(sum(by.values()) - total)}


# ------------------------------------------------------------------ build
def _lookup_factory(close):
    """Per-(symbol, day) quoted one-step width -- same rule as `etf_book_grid_ladder.build`.

    Duplicated rather than imported because there it is a closure over the ladder's own panel; the
    rule itself is single-source (`etf_book_grid_floor.side_bp_of`), and C1' pins k=1 to it.
    """
    idx_of = {d: i for i, d in enumerate(close.index)}
    closes = {c: [float(x) if x == x else None for x in close[c].tolist()] for c in close.columns}
    px = close.ffill()
    cache = {}

    def lookup_for(d):
        def lookup(sym):
            j = idx_of.get(d)
            if j is None or sym not in closes:
                return None, None, None
            price = px.at[d, sym]
            price = float(price) if price == price else None
            if price is None:
                return None, None, None
            key = (sym, j)
            if key not in cache:
                cache[key] = F.side_bp_of(closes[sym], j, price)
            sb, tick = cache[key]
            return sb, tick, price
        return lookup
    return lookup_for


def build():
    close, openp, amt, score, n_flip, n_cols = L._panel()
    lookup_for = _lookup_factory(close)
    kw = dict(vol_target=VOL_TARGET, start=START)

    ser_free, _ = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, 0.0, **kw)

    runs = {}
    for k in DEPTHS:
        pairs, fills, unpriced = [], [], []

        def make_fn(kk, _pairs=pairs, _fills=fills, _unpriced=unpriced):
            def depth_cost(prev, new, d):
                frac = L.charge_k(prev, new, lookup_for(d), kk,
                                  record=_fills, unpriced=_unpriced)
                _pairs.append((d, frac))
                return frac
            return depth_cost

        ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                          ASSUMED_SIDE_BP / 1e4, cost_fn=make_fn(k), **kw)
        runs[k] = {"ser": ser, "turn": turn, "pairs": pairs, "fills": fills,
                   "unpriced": unpriced, "n_rebal": len(pairs)}

    # C1: the hook must not change the engine -- constant 10 bp via cost_fn == constant 10 bp scalar
    def const_via_fn(prev, new, d):
        return ASSUMED_SIDE_BP * sum(abs(new.get(x, 0.0) - prev.get(x, 0.0))
                                     for x in set(new) | set(prev)) / 1e4

    ser_scalar, _t = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                           ASSUMED_SIDE_BP / 1e4, **kw)
    ser_hooked, _t2 = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                            ASSUMED_SIDE_BP / 1e4, cost_fn=const_via_fn, **kw)
    hook_delta = (float((ser_hooked - ser_scalar).abs().max())
                  if len(ser_hooked) == len(ser_scalar) else None)

    gross = Y.year_returns(ser_free)
    bars_by_year = {int(y): int(len(b)) for y, b in ser_free.dropna().groupby(
        ser_free.dropna().index.year)}
    last_date = ser_scalar.dropna().index[-1].date()
    years = sorted(gross)

    by_year = {k: Y.attribute(runs[k]["pairs"]) for k in DEPTHS}
    net_year = {k: Y.year_returns(runs[k]["ser"]) for k in DEPTHS}

    rows = []
    for y in years:
        g = gross.get(y)
        row = {"year": y, "n_bars": bars_by_year.get(y, 0),
               "partial": bars_by_year.get(y, 0) < 200
                          or (y == last_date.year and last_date < dt.date(y, 12, 31)),
               "gross_pct": None if g is None else round(g * 100.0, 3),
               "cells": {}}
        for k in DEPTHS:
            net = net_year[k].get(y)
            c = by_year[k].get(y, 0.0) * 100.0
            share = (c / (g * 100.0) * 100.0) if (g is not None and g > 0) else None
            row["cells"][str(k)] = {
                "cost_pp": round(c, 3),
                "cost_pp_series": None if (g is None or net is None)
                                  else round((g - net) * 100.0, 3),
                "net_pct": None if net is None else round(net * 100.0, 3),
                "share_pct": None if share is None else round(share, 2),
                "cost_cny_per_1m": round(c * 10000.0, 1),
            }
        row["first_k_negative"] = first_k_negative(row)
        row["step"] = step_pp(row)
        rows.append(row)

    years_span = (ser_scalar.dropna().index[-1] - ser_scalar.dropna().index[0]).days / 365.25
    cutoff = str(ser_scalar.dropna().index[-1].date())

    per_depth = {}
    for k in DEPTHS:
        rk = runs[k]
        total_pp = sum(f for _d, f in rk["pairs"]) * 100.0
        m = R.stats(rk["ser"], "k%d" % k)
        # C5: the same traded path priced at depth k, so the reader can see how far the weight path
        # itself drifted once cost entered (the three rungs are not literally the same path).
        # `record["tick"]` is a raw price tick; the bp width is recovered from the k=1 side reading.
        path1 = 0.0
        for t in runs[DEPTHS[0]]["fills"]:
            tb = L.tick_bp_from_side(t.get("side_bp_k1"))
            sb = ASSUMED_SIDE_BP if tb is None else L.side_bp_at(tb, k)
            path1 += t["dw"] * sb / 1e4
        c = completeness(rk["pairs"], rk["n_rebal"])
        per_depth[str(k)] = {
            "cost_pp": round(total_pp, 3),
            "cost_pp_per_year": round(total_pp / years_span, 3),
            "cagr_pct": round(m["cagr"] * 100.0, 3),
            "sharpe": m["sharpe"],
            "maxdd_pct": round(m["maxdd"] * 100.0, 3),
            "n_rebal": c["n_rebal"],
            "n_attributed": c["n_attributed"],
            "sum_gap": c["sum_gap"],
            "unpriced_trades": len(rk["unpriced"]),
            "path_divergence_pp": round((path1 - sum(f for _d, f in rk["pairs"])) * 100.0, 4),
        }

    cells_flat = [(r["year"], k, (r["cells"] or {}).get(str(k)) or {}) for r in rows
                  for k in DEPTHS]
    worst = max((c for _y, _k, c in cells_flat if c.get("share_pct") is not None),
                key=lambda c: c["share_pct"], default=None)
    worst_at = None
    if worst is not None:
        for y, k, c in cells_flat:
            if c is worst:
                worst_at = {"year": y, "k": k}
    negative_years = [{"year": r["year"], "k": r["first_k_negative"],
                       "gross_pct": r["gross_pct"],
                       "net_pct": r["cells"][str(r["first_k_negative"])]["net_pct"]}
                      for r in rows if r["first_k_negative"]]

    # cross-face: only comparable when the ladder face sits on the same cutoff (a moving panel is
    # not a disagreement -- r1880: judge the arrival clock, not the calendar)
    cross = {"ladder_cutoff": None, "matched": False, "delta_pp": {}}
    try:
        with open(LADDER_FACE, encoding="utf-8") as fh:
            lad = json.load(fh)
        cross["ladder_cutoff"] = lad.get("evidence_cutoff")
        cross["matched"] = lad.get("evidence_cutoff") == cutoff
        if cross["matched"]:
            rungs = {int(x["k"]): x for x in (lad.get("aggregate") or {}).get("rungs") or []}
            for k in DEPTHS:
                if k in rungs:
                    cross["delta_pp"][str(k)] = round(
                        per_depth[str(k)]["cost_pp"] - float(rungs[k]["cost_pp"]) *
                        float((lad.get("aggregate") or {}).get("years") or 1.0), 6)
    except (OSError, ValueError, TypeError):
        cross["ladder_cutoff"] = None

    face = {
        "generated": dt.datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "evidence_cutoff": cutoff,
        "panel": {"n_cols": n_cols, "n_flip_repaired": n_flip,
                  "n_bars": int(len(ser_scalar.dropna())),
                  "first_bar": str(ser_scalar.dropna().index[0].date())},
        "spec": {"book": "nobond_vt08", "n_hold": N_HOLD, "rebal": REBAL,
                 "vol_target": VOL_TARGET, "start": START, "depths": list(DEPTHS),
                 "side_bp_rule": "tick_bp*(k-0.5)+1bp (k=1 == r2462 one-grid rule)",
                 "fallback_side_bp": ASSUMED_SIDE_BP,
                 "band_path_tol_pp": BAND_PATH_TOL_PP,
                 "attribution": "decision-date calendar year, sum|dw|*side_bp(k)"},
        "aggregate": {
            "years": round(years_span, 2),
            "gross_cagr_pct": round(R.stats(ser_free, "free")["cagr"] * 100.0, 3),
            "per_depth": per_depth,
            "worst_cell": None if worst is None else dict(worst_at, **worst),
            "negative_by_depth": negative_years,
            "cross_face_ladder": cross,
        },
        "controls": {"hook_vs_scalar_max_delta": hook_delta,
                     "monotone_violations": monotone_violations(rows),
                     "band_path_tol_pp": BAND_PATH_TOL_PP,
                     "band_excess_pp_max": band_excess_pp(rows),
                     "band_out": band_out(rows)},
        "rows": rows,
        "verdict": verdict_of(rows),
        "caliber": ("成本＝决策日归年的 sum|Δw|×该档边成本；毛利＝零成本序列年内首尾；净利(k)＝该档"
                    "序列年内首尾；成本占毛利比在毛利≤0 的年份不印。三档不是同一条成交路径（成本"
                    "影响净值与波动目标），path_divergence_pp 印出这条差异。判词只描述成本/深度相对"
                    "本书自己的毛利，不是「书好/书坏」判断。"),
    }
    return face


# ------------------------------------------------------------------ page
def render_block(face):
    rows = face["rows"]
    head = ["| 年 | 毛利（%） | " + " | ".join("k=%d 成本/占毛利" % k for k in DEPTHS)
            + " | 每格多吃（占毛利 pp） | 先死档 |",
            "|---" * (len(DEPTHS) + 4) + "|"]
    lines = list(head)
    for r in rows:
        g = "—" if r["gross_pct"] is None else "%+.2f" % r["gross_pct"]
        cells = []
        for k in DEPTHS:
            c = r["cells"][str(k)]
            s = "—" if c["share_pct"] is None else "%.1f%%" % c["share_pct"]
            cells.append("%.2f / %s" % (c["cost_pp"], s))
        st = r.get("step") or step_pp(r)
        steps_txt = " / ".join(
            "k%d→%d %s" % (DEPTHS[i - 1], k,
                           "—" if (st.get(str(k)) or {}).get("share_pp") is None
                           else "%+.1f" % st[str(k)]["share_pp"])
            for i, k in enumerate(DEPTHS) if i > 0) or "—"
        fk0 = r.get("first_k_negative")
        fk = "—" if fk0 is None else "k=%d" % fk0
        lines.append("| %d%s | %s | %s | %s | %s |"
                     % (r["year"], "（未满年）" if r.get("partial") else "",
                        g, " | ".join(cells), steps_txt, fk))
    a = face["aggregate"]
    pd = a["per_depth"]
    lines.append("")
    lines.append("- 全窗：毛利 CAGR **%+.2f%%**；" % a["gross_cagr_pct"]
                 + "、".join("k=%d 成本 %.2f pp/年（CAGR %+.2f%%、Sharpe %.3f、回撤 %.1f%%）"
                             % (k, pd[str(k)]["cost_pp_per_year"], pd[str(k)]["cagr_pct"],
                                pd[str(k)]["sharpe"], pd[str(k)]["maxdd_pct"])
                             for k in DEPTHS))
    w = a["worst_cell"]
    if w:
        _row = next((r for r in rows if r["year"] == w["year"]), {})
        lines.append("- 最吃毛利的一格＝**%d 年 k=%d**%s：成本 %.2f pp 占毛利 **%.1f%%**"
                     % (w["year"], w["k"], "（未满年）" if _row.get("partial") else "",
                        w["cost_pp"], w["share_pct"]))
    neg = a["negative_by_depth"]
    if neg:
        lines.append("- 毛利为正、却被深度做成亏损的年份："
                     + "；".join("%d 年（毛利 %+.2f%%，k=%d 净利 %+.2f%%）"
                                 % (n["year"], n["gross_pct"], n["k"], n["net_pct"])
                                 for n in neg))
    else:
        lines.append("- 没有哪一年被深度从正收益做成亏损（k=%d 全部为正）。" % DEPTHS[-1])
    lines.append("- 判词：**%s**（占毛利 >%d%% 记「吃掉半个好年」，>100%% 记「成本超过毛利」，"
                 "全 ≤%d%% 记「不到一成」；阈值预注册冻结）"
                 % (face["verdict"], int(SHARE_BAD_PCT), int(SHARE_WARN_PCT)))
    c = face["controls"]
    if not c.get("band_out"):
        lines.append("- 两把尺子（逐笔归集 vs 毛利−净利）逐 (年,档) 都落在 [0.95, 1+当年毛利] 带内"
                     "（实测最高只比上界高 %s pp，带宽 0.05 pp 的路径漂移余量；越界＝成本归错年），"
                     "说明每一笔成本都归在它发生的年份。"
                     % ("—" if c.get("band_excess_pp_max") is None else "%.4f" % c["band_excess_pp_max"]))
    else:
        lines.append("- ⚠ 两把尺子有 %d 格落在算术带外：%r"
                     % (len(c["band_out"]), c["band_out"][:3]))
    return lines


def block_problems(face, text):
    if PAGE_BEGIN not in text or PAGE_END not in text:
        return ["page has no %s block" % PAGE_BEGIN]
    block = text.split(PAGE_BEGIN, 1)[1].split(PAGE_END, 1)[0].strip("\n")
    want = "\n".join(render_block(face))
    if block.strip() != want.strip():
        return ["page block disagrees with the face (re-run `run` to render it)"]
    return []


def page_problems(face):
    if not os.path.exists(PAGE):
        return ["page missing: research/ETF-BOOK-COST-DEPTH-YEAR.md"]
    with open(PAGE, encoding="utf-8") as fh:
        return block_problems(face, fh.read())


def write_page(face):
    block = "\n".join(render_block(face))
    if os.path.exists(PAGE):
        with open(PAGE, encoding="utf-8") as fh:
            text = fh.read()
        if PAGE_BEGIN in text and PAGE_END in text:
            head = text.split(PAGE_BEGIN, 1)[0]
            tail = text.split(PAGE_END, 1)[1]
            text = head + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + tail
        else:
            text = text.rstrip("\n") + "\n\n" + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + "\n"
    else:
        text = ("# 薄年遇上深成交：多走一格，哪一年先死？\n\n"
                "生产复合书 `nobond_vt08` 的成本按**决策日所在自然年**归年，成交按每只票自己的"
                "报价宽度走 k 格（k=1 即 r2462 的一格规则）。左轴是年，横轴是深度，读数是该年成本占"
                "**该年自己**毛利的多少，以及该年在各档下的净收益正负。读数由面渲染，改一位 "
                "`check` 即红。\n\n"
                + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + "\n")
    with open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ------------------------------------------------------------------ check
def diff_face(face, fresh):
    out = []
    a, b = face.get("aggregate") or {}, fresh.get("aggregate") or {}
    for k in DEPTHS:
        for key in ("cost_pp", "cagr_pct"):
            x = ((a.get("per_depth") or {}).get(str(k)) or {}).get(key)
            y = ((b.get("per_depth") or {}).get(str(k)) or {}).get(key)
            if (x is None) != (y is None):
                out.append("k%d.%s: face=%r recomputed=%r" % (k, key, x, y))
            elif x is not None and abs(float(x) - float(y)) > 1e-6:
                out.append("k%d.%s: face=%r recomputed=%r" % (k, key, x, y))
    fa = {int(r["year"]): r for r in face.get("rows") or []}
    fb = {int(r["year"]): r for r in fresh.get("rows") or []}
    if sorted(fa) != sorted(fb):
        out.append("years: face=%r recomputed=%r" % (sorted(fa), sorted(fb)))
    for y in sorted(set(fa) & set(fb)):
        for k in DEPTHS:
            ca = (fa[y].get("cells") or {}).get(str(k)) or {}
            cb = (fb[y].get("cells") or {}).get(str(k)) or {}
            for key in ("cost_pp", "net_pct"):
                x, z = ca.get(key), cb.get(key)
                if (x is None) != (z is None):
                    out.append("%d.k%d.%s: face=%r recomputed=%r" % (y, k, key, x, z))
                elif x is not None and abs(float(x) - float(z)) > 1e-6:
                    out.append("%d.k%d.%s: face=%r recomputed=%r" % (y, k, key, x, z))
    if face.get("verdict") != fresh.get("verdict"):
        out.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    if face.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        out.append("evidence_cutoff: face=%r recomputed=%r"
                   % (face.get("evidence_cutoff"), fresh.get("evidence_cutoff")))
    return out


def _upstream_newer(generated):
    try:
        g = dt.datetime.fromisoformat(generated)
    except (TypeError, ValueError):
        return True
    try:
        newest = max(os.path.getmtime(os.path.join(DAILY, f))
                     for f in os.listdir(DAILY) if f.endswith(".csv"))
    except (OSError, ValueError):
        return False
    return dt.datetime.fromtimestamp(newest).astimezone() > g


def run():
    face = build()
    c = face["controls"]
    if c["hook_vs_scalar_max_delta"] not in (0.0, None):
        print("REFUSED: cost_fn does not reproduce the scalar path (delta=%r)"
              % c["hook_vs_scalar_max_delta"])
        return 4
    if c["monotone_violations"]:
        print("REFUSED: depth made a year cheaper: %r" % c["monotone_violations"][:3])
        return 4
    if c["band_out"]:
        print("REFUSED: attribution outside the arithmetic band: %r" % c["band_out"][:3])
        return 4
    gaps = [d for d in face["aggregate"]["per_depth"].values()
            if d["n_attributed"] != d["n_rebal"] or d["sum_gap"] > 1e-9]
    if gaps:
        print("REFUSED: attribution incomplete: %r" % gaps[:3])
        return 4
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    write_page(face)
    a = face["aggregate"]
    p = a["per_depth"]
    print("wrote %s (cutoff %s): gross %+.2f%%; " % (os.path.relpath(OUT, ROOT),
                                                     face["evidence_cutoff"],
                                                     a["gross_cagr_pct"])
          + ", ".join("k=%d %.2f pp/yr (CAGR %+.2f%%)" % (k, p[str(k)]["cost_pp_per_year"],
                                                          p[str(k)]["cagr_pct"])
                      for k in DEPTHS)
          + "; negative at depth: %r; verdict=%s"
          % ([n["year"] for n in a["negative_by_depth"]], face["verdict"]))
    return 0


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_book_cost_depth_year.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = diff_face(face, fresh) + page_problems(fresh)
    if not diffs:
        print("CHECK OK: cutoff %s, verdict=%s" % (fresh["evidence_cutoff"], fresh["verdict"]))
        return 0
    if _upstream_newer(face.get("generated", "")):
        print("STALE: daily bars moved after this face was built (re-run `run`)")
        for d in diffs:
            print("  " + d)
        return 3
    print("CHECK FAILED: recomputation disagrees with the face on unchanged inputs")
    for d in diffs:
        print("  " + d)
    return 4


# ------------------------------------------------------------------ selftest
def _row(year, gross, cells, partial=False):
    return {"year": year, "gross_pct": gross, "partial": partial, "cells": cells}


def selftest():
    ok, bad = 0, []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    # 1. C1': k=1 IS r2462's one-grid rule, and depth is monotone in price
    sb = 20.0
    tick = L.tick_bp_from_side(sb)
    leg("k=1 recovers the one-grid width exactly",
        abs(L.side_bp_at(tick, 1) - sb) < 1e-12, repr(L.side_bp_at(tick, 1)))
    leg("depth 2 and 3 cost strictly more than depth 1",
        L.side_bp_at(tick, 2) > L.side_bp_at(tick, 1) and L.side_bp_at(tick, 3) > L.side_bp_at(tick, 2),
        "%r %r %r" % (L.side_bp_at(tick, 1), L.side_bp_at(tick, 2), L.side_bp_at(tick, 3)))

    # 2. verdict ladder: every class reachable, in the frozen order
    c = lambda cp, net, share: {"cost_pp": cp, "net_pct": net, "share_pct": share}
    deep = DEPTHS[-1]
    leg("verdict: share 120% -> exceeds gross",
        "DEPTH_COST_EXCEEDS_A_YEAR" == verdict_of([_row(2022, -5.0,
            {str(k): c(1.0, -6.0, 120.0) for k in DEPTHS})]),
        verdict_of([_row(2022, -5.0, {str(k): c(1.0, -6.0, 120.0) for k in DEPTHS})]))
    leg("verdict: gross +2% but deepest net -0.5% -> turns the thin year negative",
        "DEPTH_TURNS_THIN_YEAR_NEGATIVE" == verdict_of([_row(2026, 2.0,
            {"1": c(0.5, 1.5, 25.0), "2": c(1.0, 1.0, 50.0), str(deep): c(1.5, -0.5, 75.0)})]),
        verdict_of([_row(2026, 2.0, {"1": c(0.5, 1.5, 25.0), "2": c(1.0, 1.0, 50.0),
                                     str(deep): c(1.5, -0.5, 75.0)})]))
    leg("verdict: 60% share without a negative year -> eats half",
        "DEPTH_EATS_HALF_A_YEAR" == verdict_of([_row(2023, 2.0,
            {str(k): c(1.2, 0.8, 60.0) for k in DEPTHS})]),
        verdict_of([_row(2023, 2.0, {str(k): c(1.2, 0.8, 60.0) for k in DEPTHS})]))
    leg("verdict: all shares <= 10% -> under tenth",
        "DEPTH_UNDER_TENTH_ALL" == verdict_of([_row(2025, 45.0,
            {str(k): c(1.0, 44.0, 2.2) for k in DEPTHS})]),
        verdict_of([_row(2025, 45.0, {str(k): c(1.0, 44.0, 2.2) for k in DEPTHS})]))
    leg("verdict: 20% share -> between",
        "DEPTH_BETWEEN_TENTH_AND_HALF" == verdict_of([_row(2021, 10.0,
            {str(k): c(2.0, 8.0, 20.0) for k in DEPTHS})]),
        verdict_of([_row(2021, 10.0, {str(k): c(2.0, 8.0, 20.0) for k in DEPTHS})]))
    leg("verdict: a negative-gross year is not certified cheap (null share must not read as 5%)",
        "DEPTH_BETWEEN_TENTH_AND_HALF" == verdict_of([_row(2022, -4.0,
            {str(k): c(1.5, -5.5, None) for k in DEPTHS})]),
        verdict_of([_row(2022, -4.0, {str(k): c(1.5, -5.5, None) for k in DEPTHS})]))

    # 3. first_k_negative picks the SHALLOWEST flipping rung (that is the reading a reader needs)
    r = _row(2022, 3.0, {"1": c(0.5, 2.5, 16.7), "2": c(1.2, 1.8, 40.0),
                         str(deep): c(1.9, -0.4, 63.3)})
    leg("shallowest depth that flips the year negative is reported", first_k_negative(r) == deep,
        repr(first_k_negative(r)))
    r2 = _row(2022, 3.0, {"1": c(0.5, -0.1, 16.7), "2": c(1.2, -0.7, 40.0),
                          str(deep): c(1.9, -1.4, 63.3)})
    leg("a year already negative at depth 1 reports depth 1", first_k_negative(r2) == 1,
        repr(first_k_negative(r2)))
    leg("a year positive at every depth reports no flipping rung",
        first_k_negative(_row(2025, 45.0, {str(k): c(1.0, 44.0, 2.2) for k in DEPTHS})) is None)

    # 4. monotone control speaks: a cheaper deeper rung beyond tolerance is caught, a hair is not
    bad_rows = [_row(2022, 3.0, {"1": c(1.5, 1.5, 50.0), "2": c(1.2, 1.8, 40.0),
                                 str(deep): c(1.9, 1.1, 63.3)})]
    leg("monotone control flags a deeper rung that is cheaper", len(monotone_violations(bad_rows)) == 1,
        repr(monotone_violations(bad_rows)))
    hair = [_row(2022, 3.0, {"1": c(1.5, 1.5, 50.0), "2": c(1.4995, 1.5005, 49.98),
                             str(deep): c(1.9, 1.1, 63.3)})]
    leg("monotone control tolerates path drift under 0.01 pp", monotone_violations(hair) == [],
        repr(monotone_violations(hair)))

    # 4b. step column: r2467's "每加一格多吃 32–33 pp" becomes a reading the face recomputes
    rstep = _row(2026, 2.55, {"1": c(0.55, 2.00, 21.6), "2": c(1.38, 1.17, 54.2),
                              str(deep): c(2.22, 0.30, 86.9)}, partial=True)
    st = step_pp(rstep)
    leg("step: k=1 has no predecessor", "1" not in st, repr(list(st)))
    leg("step: share delta per extra grid is recomputed (2026: +32.6 / +32.7 pp)",
        st.get("2", {}).get("share_pp") == 32.6
        and st.get(str(deep), {}).get("share_pp") == 32.7, repr(st))
    leg("step: a negative-gross year carries no share step (null must not read as 0)",
        all(v.get("share_pp") is None for v in step_pp(
            _row(2022, -4.0, {str(k): c(1.5, -5.5, None) for k in DEPTHS})).values()))
    leg("step: cost delta is the absolute pp each extra grid adds",
        abs(st["2"]["cost_pp"] - 0.83) < 1e-9, repr(st.get("2")))

    # 5. band: the two rulers must sit inside [0.95, 1+gross] per (year, depth), not be equal
    inb = [_row(2025, 45.0, {"1": {"cost_pp": 1.0, "cost_pp_series": 1.4,
                                   "net_pct": 43.6, "share_pct": 2.2}})]
    leg("a cost charged inside a +45% year may read 1.4x (band, not equality)", band_out(inb) == [],
        repr(band_out(inb)))
    outb = [_row(2025, 45.0, {"1": {"cost_pp": 1.0, "cost_pp_series": 2.4,
                                    "net_pct": 42.6, "share_pct": 2.2}})]
    leg("a cost worth more than the year's growth is caught by the band",
        [2025] == [x["year"] for x in band_out(outb)], repr(band_out(outb)))
    outl = [_row(2024, 10.0, {"1": {"cost_pp": 1.0, "cost_pp_series": 0.5,
                                    "net_pct": 9.5, "share_pct": 10.0}})]
    leg("a cost reading half its own size is caught by the band",
        [2024] == [x["year"] for x in band_out(outl)], repr(band_out(outl)))
    edge = [_row(2022, 3.96, {"1": {"cost_pp": 1.4, "cost_pp_series": 1.4557,
                                    "net_pct": 2.5, "share_pct": 35.4}})]
    leg("the path-drift slack admits a 0.0002 overshoot of the exact bound",
        band_out(edge) == [], repr(band_out(edge)))
    leg("the path-drift slack does not admit a mis-binned year (50 pp off)",
        band_out([_row(2025, 45.0, {"1": {"cost_pp": 1.0, "cost_pp_series": 0.4,
                                          "net_pct": 44.6, "share_pct": 2.2}})]) != [])

    # 6. completeness speaks
    c_ok = completeness([(dt.date(2021, 12, 29), 0.001), (dt.date(2022, 1, 4), 0.002)], 2)
    leg("completeness: every rebalance is attributed once", c_ok["n_attributed"] == 2
        and abs(c_ok["sum_gap"]) < 1e-12, repr(c_ok))

    # 7. render: one row per year, partial-year marked, dash not 0 for a negative-gross year
    face = {"aggregate": {"gross_cagr_pct": 11.0,
                          "per_depth": {str(k): {"cost_pp_per_year": 0.5 * k / 1.0,
                                                 "cagr_pct": 11.0 - k, "sharpe": 1.1,
                                                 "maxdd_pct": -12.0} for k in DEPTHS},
                          "worst_cell": {"year": 2022, "k": 2, "cost_pp": 1.5,
                                         "share_pct": 63.3, "net_pct": 1.8},
                          "negative_by_depth": [{"year": 2022, "k": 3, "gross_pct": 3.0,
                                                  "net_pct": -0.4}]},
            "rows": [dict(_row(2021, 20.0, {str(k): c(1.0, 19.0, 5.0) for k in DEPTHS}),
                          first_k_negative=None),
                     dict(_row(2022, 3.0, {"1": c(0.5, 2.5, 16.7), "2": c(1.2, 1.8, 40.0),
                                           str(deep): c(1.9, -0.4, 63.3)}),
                          first_k_negative=deep)],
            "controls": {"band_out": []},
            "verdict": "DEPTH_TURNS_THIN_YEAR_NEGATIVE"}
    block = "\n".join(render_block(face))
    leg("render prints one row per year", block.count("| 2021 |") == 1 and block.count("| 2022 |") == 1)
    leg("render names the shallowest depth that flips the year", "| k=%d |" % deep in block, "")
    leg("render states the verdict", "DEPTH_TURNS_THIN_YEAR_NEGATIVE" in block, "")
    leg("render prints the per-step column", block.count("每格多吃") == 1, "")
    leg("render prints a recomputed step value for the thin year",
        "k1→2 +23.3" in block and "k2→%d +23.3" % deep in block,
        repr([ln for ln in block.splitlines() if "2022" in ln]))
    leg("render prints the per-depth footer", block.count("全窗：毛利 CAGR") == 1, "")

    # 8. page guard: a missing marker block is a problem, an identical block is not
    text_ok = "x\n" + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + "\n"
    leg("page guard accepts a block that matches the face", block_problems(face, text_ok) == [],
        repr(block_problems(face, text_ok)))
    leg("page guard refuses a page without the marker", block_problems(face, "no markers") != [])
    leg("page guard refuses a block that drifted",
        block_problems(face, text_ok.replace("| 2021 |", "| 2021 | ")) != [])

    print("\nselftest %d legs %s" % (ok, "PASS" if not bad else ("FAIL: " + ", ".join(bad))))
    return 0 if not bad else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-")
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
