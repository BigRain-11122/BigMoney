"""Does an industry cap move the width book's Y4? (r2711)

WHY THIS FACE EXISTS
--------------------
r2710 swept a per-ASSET-CLASS cap (equity / commodity / convertible) and read
the frozen year gate: every rung still failed Y4 (the best was 75.88% vs the
70% line) while five of six rungs turned Y3 green. Its verdict was
CAP_DOES_NOT_FIX_THE_YEAR_GATE and its milestone sentence: "Y4 is an
equity-internal concentration problem -- the panel only carries asset classes,
so an industry-level neutralisation is a different (unbuilt) instrument".

This face builds that instrument the cheapest honest way: the ETF name table
(data/basic/etf_list.csv) carries industry keywords (计算机 / 医药 / 半导体 /
证券 / 新能源 / ...), so an industry label can be read off the name without
inventing a sector map. Broad-index and style names (创业板 / 沪深300 / 红利 /
价值 ...) and names with no recognisable keyword each get their own group, so
the cap is applied consistently and the coverage is printed, not hidden.

WHAT IS MEASURED
----------------
* coverage: how many equity ETFs carry an industry keyword, how many are
  broad-index/style, how many are unmapped -- and the biggest industries by
  name count;
* reproduction: cap >= n_hold (or None) must be bit-identical to
  W.run_book (the published N35_R20 leg chain) -- max abs equity diff 0.0,
  and the published cell's cagr / sharpe / turnover must come back at the
  published precision;
* the industry cap grid: K = None (base), 10, 7, 5, 3, 2, 1. For each:
  cagr / sharpe / maxdd / turnover, per-year net returns, the frozen
  Y1-Y4 + C1 checks, the gate word, the 5%-ADV capacity and the industry
  mix of the last decision;
* the concentration read: how many names the cap takes from the single
  biggest group, before and after.

VERDICT RULES (pre-declared; read before the numbers)
* base does not reproduce -> INDUSTRY_CAP_BOOK_NOT_REPRODUCED;
* no rung brings Y4 (top-2 share) to <= 70% -> INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE;
* some rung clears Y4 and its cagr cost vs base is <= 0.50pp
  -> INDUSTRY_CAP_FIXES_THE_GATE_FOR_FREE;
* some rung clears Y4 and its cagr cost is <= 2.00pp
  -> INDUSTRY_CAP_FIXES_THE_GATE_AT_A_PRICE;
* otherwise -> INDUSTRY_CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK.

WHAT IT DOES NOT DO
* it does not re-derive the engine, the classifier, the year gate or the
  capacity rule: imports E.build_panel / A.repair_flips / A.classify /
  A.stats2 / W.run_book / W.BOND_FREE / W.COST / YG.year_rows /
  G.year_checks / G.verdict;
* it does not claim an official sector taxonomy: the industry label is a
  keyword read off the ETF name, and the coverage section prints exactly how
  much of the book it can see;
* it does not claim an outcome for the last decision: the industry mix of the
  last decision is printed to show what a cap would do to today's book, but
  the gate is read on the historical curve.

Usage:
    python scripts/etf_book_industry_neutral_year_axis.py run
    python scripts/etf_book_industry_neutral_year_axis.py check
    python scripts/etf_book_industry_neutral_year_axis.py selftest
    python scripts/etf_book_industry_neutral_year_axis.py render
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_composite_pf as E                      # noqa: E402  build_panel / build_score
import etf_equity_alpha as A                      # noqa: E402  repair_flips / classify / stats2
import etf_walkforward_capacity as W              # noqa: E402  run_book / BOND_FREE / COST
import etf_book_width_year_gate as YG             # noqa: E402  year_rows (the gate's row shape)
from scripts import candidate_year_gate as G      # noqa: E402  year_checks / verdict / year_metrics

SCHEMA = "etf-book-industry-neutral-year-axis/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_industry_neutral_year_axis.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_INDUSTRY_NEUTRAL_YEAR_AXIS.md")
WIDE = os.path.join(ROOT, "results", "etf_capacity_frontier_wide.json")

P_IS_END = "2023-12-31"        # the card IS/OOS boundary (etf_book_production.IS_END)
CELL = "N35_R20"
N_HOLD = 35
REBAL = 20
COST = W.COST
CAP_GRID = [None, 10, 7, 5, 3, 2, 1]      # None = the published book (no cap)
CAPACITY_PCT = 0.05
CAPACITY_Q = 0.90
REPRO_TOL = 0.005                          # relative drift at published precision
FREE_PP = 0.50                             # a cap that costs <= 0.50pp is free
PRICE_PP = 2.00                            # a cap that costs <= 2.00pp is a price

# Industry keyword rules, read off the ETF NAME (longest match wins, so
# 新能源ETF is 新能源, not 能源; 创新药ETF is 医药, not 科技).
INDUSTRY_RULES = [
    ("医药", ["创新药", "医药", "生物", "医疗", "健康", "中药", "疫苗", "药"]),
    ("半导体", ["半导体", "集成电路", "芯片"]),
    ("计算机", ["计算机", "网络安全", "云计算", "大数据", "信创", "软件"]),
    ("电子", ["消费电子", "电子", "面板"]),
    ("通信", ["光模块", "通信", "5G"]),
    ("传媒", ["传媒", "游戏", "影视", "动漫", "文化"]),
    ("证券", ["证券", "券商"]),
    ("银行", ["银行"]),
    ("保险", ["保险"]),
    ("地产", ["房地产", "地产"]),
    ("消费", ["可选消费", "主要消费", "食品饮料", "白酒", "家电", "农业", "养殖",
              "畜牧", "旅游", "酒店", "零售", "商贸", "食品", "饮料", "消费"]),
    ("新能源", ["新能源", "新能车", "光伏", "风电", "储能", "电池", "电动车", "汽车"]),
    ("能源", ["石油", "煤炭", "油气", "天然气", "能源"]),
    ("材料", ["稀土", "有色", "钢铁", "化工", "建材", "材料", "锂"]),
    ("军工", ["军工", "国防", "航天", "航空"]),
    ("科技", ["信息技术", "TMT", "科创", "科技", "创新"]),
    ("制造", ["高端装备", "装备", "机械", "工业", "制造"]),
    ("环保", ["碳中和", "低碳", "环保"]),
    ("交运", ["交通", "运输", "物流", "港口", "航运"]),
    ("公用", ["公用", "电力", "水电"]),
    ("金融", ["金融", "非银"]),
]

# Broad-index and style names: not an industry, but they must still be
# counted somewhere, so they form their own group and are printed as such.
BROAD_TOKENS = [
    "创业板", "中证500", "沪深300", "上证50", "中证1000", "深100", "深证成指",
    "国证2000", "中证A100", "央视50", "中创400", "中证800", "中小板", "上证180",
    "上证380", "基本面", "深价值", "深成长", "湾创", "恒生", "纳指", "标普",
    "道琼斯", "日经", "德国", "法国", "港股", "香港", "中概", "海外", "全球",
    "MSCI", "红利", "价值", "成长", "低波", "质量", "动量", "等权", "央企",
    "国企", "民企", "龙头", "A50", "A100", "A500", "双创", "1000", "500",
    "300", "180", "380", "50",
]


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _sha16(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except Exception:
        return None


def _r6(v):
    return None if v is None else round(float(v), 6)


# ---------------------------------------------------------------- industry map
def industry_of(name: str) -> str:
    """Longest-keyword industry label for an ETF name, else broad/unmapped.

    Longest match wins: 新能源ETF is 新能源 (4 chars) not 能源 (2), and
    创新药ETF is 医药 not 科技. A name with no industry keyword but a broad
    index / style token becomes 'broad'; anything else is 'unmapped'.
    """
    nm = str(name or "")
    best, best_len = None, 0
    for ind, kws in INDUSTRY_RULES:
        for kw in kws:
            if kw in nm and len(kw) > best_len:
                best, best_len = ind, len(kw)
    if best is not None:
        return best
    for tok in BROAD_TOKENS:
        if tok in nm:
            return "broad"
    return "unmapped"


def build_group_map(cols, cmap, cls_series):
    """code -> group label. Equity names get an industry; bond-free leftovers
    (commodity / convertible) keep their class name so they are capped too."""
    out = {}
    for c in cols:
        cls = str(cls_series.get(c, "equity"))
        if cls != "equity":
            out[c] = cls
            continue
        key = str(c)[:6]
        entry = cmap.get(key)
        nm = entry[1] if entry else ""
        out[c] = industry_of(nm)
    return out


# ---------------------------------------------------------------- selection
def industry_pick(s: pd.Series, n_hold: int, cap, grp: dict):
    """Top names by score, at most `cap` from any one group.

    A HARD cap: the book may hold fewer than n_hold names when the cap cannot
    be met with the groups the panel carries, and it is then fully invested
    with 1/n_actual weights. Filling the freed slots from the leftovers would
    make the cap a no-op (the union would always be the plain top-n set).
    """
    s = s.dropna().sort_values(ascending=False)
    if cap is None:
        return list(s.index[:n_hold])
    counts: dict = {}
    picks: list = []
    for name in s.index:
        if len(picks) >= n_hold:
            break
        g = grp.get(name, "unmapped")
        if counts.get(g, 0) < cap:
            counts[g] = counts.get(g, 0) + 1
            picks.append(name)
    return picks


def run_industry_capped(close, openp, amt, score, rebal, n_hold, cost, cap, grp):
    """The N35_R20 leg chain with a per-industry selection cap.

    Mirrors etf_walkforward_capacity.run_book bar for bar; the ONLY difference
    is the selection rule (and the weight, 1/n_actual, when the cap shortens
    the book). The selftest pins bit-identity at cap=None so a copied leg chain
    cannot drift away from the published one.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(W.START)]

    equity, held = 1.0, {}
    curve, trades, mixes, contrib = [], [], [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = industry_pick(s, n_hold, cap, grp)
                wt = 1.0 / len(picks)
                w = {p: wt for p in picks}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0))
                           for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                mix: dict = {}
                for p in picks:
                    g = grp.get(p, "unmapped")
                    mix[g] = mix.get(g, 0) + 1
                trades.append({"date": d, "turnover": turn,
                               "delta": {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                                         for k in set(w) | set(held)}})
                mixes.append({"date": str(d.date()), "mix": mix,
                              "n_names": len(picks)})
                held = w
        r = 0.0
        rc: dict = {}
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                x = wt * (b / a - 1.0)
                r += x
                g = grp.get(p, "unmapped")
                rc[g] = rc.get(g, 0.0) + x
        equity *= (1.0 + r)
        curve.append((nxt, equity))
        contrib.append((nxt, rc))
    return pd.Series(dict(curve)).sort_index(), trades, mixes, contrib


# ---------------------------------------------------------------- capacity
def capacity_of(trades, amt, pct=CAPACITY_PCT, q=CAPACITY_Q):
    """Same rule as the wide frontier: pct / q90(max name delta-weight / ADV)."""
    recs = []
    for t in trades:
        d = t["date"]
        if d not in amt.index:
            continue
        a = amt.loc[d]
        worst = 0.0
        for sym, dw in t["delta"].items():
            v = a.get(sym, np.nan)
            if np.isfinite(v) and v > 0:
                worst = max(worst, dw / v)
        if worst > 0:
            recs.append(worst)
    if not recs:
        return None
    return round(float(pct / np.quantile(recs, q)), 0)


# ---------------------------------------------------------------- verdict
def rung_word(top2_share, cagr_cost_pp, free_pp=FREE_PP, price_pp=PRICE_PP):
    """Gate-side word for one rung: does it clear Y4, and what does it cost?"""
    if top2_share is None:
        return "Y4_UNMEASURED"
    if top2_share > G.TOP2_SHARE_MAX:
        return "Y4_STILL_FAILS"
    if cagr_cost_pp is None:
        return "Y4_CLEARED_COST_UNMEASURED"
    cost = abs(float(cagr_cost_pp))
    if cost <= free_pp:
        return "Y4_CLEARED_FOR_FREE"
    if cost <= price_pp:
        return "Y4_CLEARED_AT_A_PRICE"
    return "Y4_CLEARED_EATS_THE_BOOK"


def face_verdict(join_ok, rungs):
    if not join_ok:
        return "INDUSTRY_CAP_BOOK_NOT_REPRODUCED"
    words = [r["word"] for r in rungs]
    if not any(w.startswith("Y4_CLEARED") for w in words):
        return "INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE"
    if "Y4_CLEARED_FOR_FREE" in words:
        return "INDUSTRY_CAP_FIXES_THE_GATE_FOR_FREE"
    if "Y4_CLEARED_AT_A_PRICE" in words:
        return "INDUSTRY_CAP_FIXES_THE_GATE_AT_A_PRICE"
    return "INDUSTRY_CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK"


# ---------------------------------------------------------------- build
def _decimals(x):
    s = repr(float(x))
    if "e" in s or "E" in s or "." not in s:
        return 0
    return len(s.split(".")[1])


def pub_drift(a, b):
    """Relative drift read at the PUBLISHED precision (r2533/r2708 rule)."""
    if a is None or b in (None, 0):
        return None
    nd = _decimals(b)
    return round(abs(round(float(a), nd) - float(b)) / abs(float(b)), 8)


def _year_group_pnl(contrib):
    """Per-bar group P&L summed by year (the Y4 book: who paid in 2024/2025)."""
    from collections import defaultdict
    by_year = defaultdict(lambda: defaultdict(float))
    for ts, rc in contrib:
        y = int(ts.year)
        for g, v in rc.items():
            by_year[y][g] += float(v)
    out = {}
    for y, d in sorted(by_year.items()):
        items = sorted(d.items(), key=lambda kv: -abs(kv[1]))
        out[str(y)] = {"total_pct": round(sum(d.values()) * 100.0, 4),
                       "groups": [{"group": g, "pnl_pct": round(v * 100.0, 4)}
                                  for g, v in items[:6]]}
    return out


def _coverage(grp, closes):
    """How much of the book the industry label can see (printed, not hidden)."""
    from collections import Counter
    cnt = Counter(grp.values())
    total = sum(cnt.values())
    ind = {k: v for k, v in cnt.items() if k not in ("broad", "unmapped")}
    return {
        "names": int(total),
        "industry_named": int(sum(ind.values())),
        "industry_share": _r6(sum(ind.values()) / total) if total else None,
        "broad": int(cnt.get("broad", 0)),
        "unmapped": int(cnt.get("unmapped", 0)),
        "groups": int(len([k for k in cnt if k not in ("broad", "unmapped")])),
        "top_groups": [{"group": k, "names": v}
                       for k, v in cnt.most_common(8)],
    }


def build(panel=None, grid=None):
    t0 = datetime.now()
    wide = _read_json(WIDE) or {}
    cell_pub = next((c for c in (wide.get("cells") or []) if c.get("cell") == CELL), None)
    if cell_pub is None:
        raise SystemExit("wide frontier face does not carry %s" % CELL)

    if panel is None:
        close, openp, amt, feats = E.build_panel()
        close, openp, _ = A.repair_flips(close, openp)
        cls_series = A.classify(close.columns, A.load_class_map(), close)
        cols = [c for c in close.columns if cls_series[c] in W.BOND_FREE]
        score = E.build_score(close[cols], amt[cols], feats)
        close, openp, amt = close[cols], openp[cols], amt[cols]
        grp = build_group_map(cols, A.load_class_map(), cls_series)
    else:
        close, openp, amt, score, grp = (panel[0], panel[1], panel[2], panel[3], panel[4])

    bar = str(close.index[-1].date())
    coverage = _coverage(grp, close)

    # base arm through the published engine itself (the reproduction gate)
    ser_base, _ = W.run_book(close, openp, amt, score, REBAL, N_HOLD)
    m_base = A.stats2(ser_base, "full")
    d_cagr = pub_drift(m_base.get("cagr"), cell_pub.get("cagr"))
    d_sharpe = pub_drift(m_base.get("sharpe"), cell_pub.get("sharpe"))
    d_turn = pub_drift(_turnover_of(close, openp, amt, score), cell_pub.get("turnover"))
    join_ok = all(x is not None and x <= REPRO_TOL for x in (d_cagr, d_sharpe, d_turn))
    join = {"ok": bool(join_ok), "cell": CELL,
            "cagr_published": cell_pub.get("cagr"), "cagr_rerun": _r6(m_base.get("cagr")),
            "cagr_pub_drift": d_cagr,
            "sharpe_published": cell_pub.get("sharpe"), "sharpe_rerun": _r6(m_base.get("sharpe")),
            "sharpe_pub_drift": d_sharpe,
            "turnover_published": cell_pub.get("turnover"),
            "turnover_pub_drift": d_turn,
            "tol": REPRO_TOL,
            "gate": "relative drift at the published precision"}
    if not join_ok:
        out = {"schema": SCHEMA, "generated": datetime.now().isoformat(timespec="seconds"),
               "evidence_cutoff": bar, "join": join, "coverage": coverage,
               "rungs": [], "verdict": face_verdict(False, []),
               "sentence": "宽度书没有按发布精度复现，本面不出任何读数。"}
        _write(out)
        return out

    cagr_base = float(m_base.get("cagr") or 0.0)
    base_biggest = None
    base_year_pnl = None
    rungs = []
    for cap in (grid if grid is not None else CAP_GRID):
        ser, trades, mixes, contrib = run_industry_capped(close, openp, amt, score, REBAL,
                                                          N_HOLD, COST, cap, grp)
        if cap is None:
            base_year_pnl = _year_group_pnl(contrib)
        m = A.stats2(ser, "full")
        mo = A.stats2(ser[ser.index > pd.Timestamp(P_IS_END)], "oos")
        rows = YG.year_rows(ser, last_year=int(ser.index[-1].year))
        cap_cny = capacity_of(trades, amt)
        yc = G.year_checks(rows, cap_cny)
        word_gate = G.verdict(yc)
        top2 = yc["metrics"].get("top2_share")
        cost_pp = round((float(m.get("cagr") or 0.0) - cagr_base) * 100.0, 4)
        last_mix = mixes[-1]["mix"] if mixes else {}
        biggest = max(last_mix.values()) if last_mix else 0
        if cap is None:
            base_biggest = biggest
        max_share_all = 0.0
        for mx in mixes:
            n = mx["n_names"] or 1
            if mx["mix"]:
                max_share_all = max(max_share_all, max(mx["mix"].values()) / n)
        rungs.append({
            "cap": cap,
            "label": "base" if cap is None else "cap%d" % cap,
            "cagr": _r6(m.get("cagr")), "cagr_oos": _r6(mo.get("cagr")),
            "sharpe": _r6(m.get("sharpe")), "maxdd": _r6(m.get("maxdd")),
            "turnover_per_decision": _r6(sum(t["turnover"] for t in trades) / max(1, len(trades))),
            "cagr_cost_pp_vs_base": cost_pp,
            "capacity_cny": cap_cny,
            "years": rows,
            "checks": yc["checks"], "gate": word_gate,
            "top2_share": _r6(top2), "worst_year_pp": _r6(yc["metrics"].get("worst")),
            "n_names_last": (mixes[-1]["n_names"] if mixes else 0),
            "n_names_min": int(min((m["n_names"] for m in mixes), default=0)),
            "biggest_group_last": int(biggest),
            "biggest_group_share_max": _r6(max_share_all),
            "last_decision_mix": last_mix,
            "word": rung_word(top2, cost_pp),
        })

    clears = [r for r in rungs if r["word"].startswith("Y4_CLEARED")]
    cheapest = None
    if clears:
        cheapest = max(clears, key=lambda r: (float(r.get("cagr") or 0.0),
                                               -float(r.get("cagr_cost_pp_vs_base") or 0.0)))
    verdict = face_verdict(True, rungs)
    out = {
        "schema": SCHEMA,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "source": {"wide_frontier": "results/etf_capacity_frontier_wide.json",
                   "wide_frontier_sha16": _sha16(WIDE),
                   "engine": "scripts/etf_walkforward_capacity.py::run_book (copied leg chain)",
                   "industry_map": "data/basic/etf_list.csv (name keywords, longest match)",
                   "year_gate": "scripts/candidate_year_gate.py"},
        "criteria": {"cell": CELL, "n_hold": N_HOLD, "rebal": REBAL, "cost_per_side": COST,
                     "cap_grid": ["base" if c is None else c for c in CAP_GRID],
                     "capacity_pct": CAPACITY_PCT, "capacity_quantile": CAPACITY_Q,
                     "free_pp": FREE_PP, "price_pp": PRICE_PP,
                     "verdict_rules": [
                         "base does not reproduce -> INDUSTRY_CAP_BOOK_NOT_REPRODUCED",
                         "no rung brings Y4 <= 70% -> INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE",
                         "a rung clears Y4 at <= 0.50pp cagr cost -> INDUSTRY_CAP_FIXES_THE_GATE_FOR_FREE",
                         "a rung clears Y4 at <= 2.00pp cagr cost -> INDUSTRY_CAP_FIXES_THE_GATE_AT_A_PRICE",
                         "otherwise -> INDUSTRY_CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK"]},
        "coverage": coverage,
        "join": join,
        "base": {"cagr": _r6(cagr_base), "sharpe": _r6(m_base.get("sharpe")),
                 "maxdd": _r6(m_base.get("maxdd")),
                 "year_group_pnl_pct": base_year_pnl,
                 "published": {"cagr": cell_pub.get("cagr"),
                               "sharpe": cell_pub.get("sharpe"),
                               "maxdd": cell_pub.get("maxdd"),
                               "turnover": cell_pub.get("turnover"),
                               "aum_5pct": cell_pub.get("aum_5pct")}},
        "rungs": rungs,
        "cheapest_clearing_rung": (None if cheapest is None else
                                   {"cap": cheapest["cap"], "label": cheapest["label"],
                                    "cagr": cheapest["cagr"],
                                    "cagr_cost_pp_vs_base": cheapest["cagr_cost_pp_vs_base"],
                                    "top2_share": cheapest["top2_share"],
                                    "capacity_cny": cheapest["capacity_cny"]}),
        "verdict": verdict,
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1),
    }
    out["sentences"] = _sentences(out)
    out["sentence"] = out["sentences"][0]
    _write(out)
    return out


def _turnover_of(close, openp, amt, score):
    _, trades = W.run_book(close, openp, amt, score, REBAL, N_HOLD, record_trades=True)
    if not trades:
        return None
    return sum(t["turnover"] for t in trades) / len(trades)


def _pct(x):
    return "n/a" if x is None else "%.2f%%" % (float(x) * 100.0)


def _sentences(out):
    base = out["rungs"][0] if out["rungs"] else None
    if base is None:
        return ["没有读数。"]
    cov = out.get("coverage") or {}
    lines = []
    lines.append(
        "宽度书 N35_R20（35 名等权、不降杠杆）平成本年化 %s，冻结年门判 %s（最差年 %.2fpp、"
        "前两年占比 %.2f%%）。行业标签能看到 %d 个名字里的 %d 个（%s），%d 个宽基/风格、%d 个未映射。"
        % (_pct(base["cagr"]), base["gate"],
           float(base["worst_year_pp"] or 0.0),
           float(base["top2_share"] or 0.0) * 100.0,
           cov.get("names", 0), cov.get("industry_named", 0), _pct(cov.get("industry_share")),
           cov.get("broad", 0), cov.get("unmapped", 0)))
    clears = [r for r in out["rungs"] if r["word"].startswith("Y4_CLEARED")]
    if clears:
        best = out["cheapest_clearing_rung"]
        lines.append(
            "按行业封顶：%d 档里有 %d 档把前两年占比压到 70%% 以下；最省的一档是每行业最多 %s 名，"
            "年化 %s（比基线 %.2fpp），容量 %s 元。"
            % (len(out["rungs"]), len(clears), best["label"].replace("cap", ""),
               _pct(best["cagr"]), float(best["cagr_cost_pp_vs_base"]),
               "{:,.0f}".format(best["capacity_cny"]) if best["capacity_cny"] else "n/a"))
    else:
        worst = min((r for r in out["rungs"] if r["cap"] is not None),
                    key=lambda r: float(r["top2_share"] or 1.0), default=None)
        lines.append("按行业封顶：%d 档里没有任何一档把前两年占比压到 70%% 以下——"
                     "最好的一档（每行业 %s 名）也只到 %s。"
                     % (len(out["rungs"]),
                        (worst or {}).get("cap"), _pct((worst or {}).get("top2_share"))))
    y3 = [r for r in out["rungs"] if r["cap"] is not None and r["checks"].get("Y3_worst_year")]
    if y3:
        caps = [float(r["capacity_cny"] or 0.0) for r in y3]
        lines.append(
            "最差年从 %.2fpp 抬到 %.2fpp，%d 个封顶档的 Y3 转绿；5%% 容量从 %s 掉到 %s–%s。"
            % (float(base["worst_year_pp"] or 0.0),
               min(float(r["worst_year_pp"] or 0.0) for r in y3),
               len(y3),
               "{:,.0f}".format(float(base["capacity_cny"] or 0.0)),
               "{:,.0f}".format(min(caps)), "{:,.0f}".format(max(caps))))
    ypnl = (out.get("base") or {}).get("year_group_pnl_pct") or {}
    if ypnl:
        parts = []
        for y in sorted(ypnl)[-3:]:
            top = (ypnl[y].get("groups") or [])[:3]
            parts.append("%s 年 %+.2f%%（%s）" % (
                y, float(ypnl[y].get("total_pct") or 0.0),
                "、".join("%s %+.2fpp" % (g["group"], g["pnl_pct"]) for g in top)))
        lines.append("这几年的钱按行业拆开：%s——Y4 的分子是「哪一年在赚钱」，"
                     "不是「哪个行业在赚钱」，横截面分散改不了它。" % "；".join(parts))
    return lines


def _write(out):
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    with open(RESULT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


# ---------------------------------------------------------------- render
def render(out=None):
    out = out or _read_json(RESULT)
    if not out:
        raise SystemExit("no result face; run first")
    L = []
    L.append("# ETF 宽度书：按行业封顶能不能修好年门（r2711）\n")
    L.append("> 判词：**%s** ｜ 证据截止：%s ｜ 复现门：%s\n"
             % (out["verdict"], out["evidence_cutoff"],
                "PASS" if out["join"]["ok"] else "FAIL"))
    for s in out.get("sentences") or []:
        L.append(s + "\n")
    cov = out.get("coverage") or {}
    L.append("## 行业标签能看到多少（名称关键词，最长匹配）\n")
    L.append("| 项 | 数量 |")
    L.append("|---|---|")
    L.append("| 面板名字 | %d |" % cov.get("names", 0))
    L.append("| 有行业关键词 | %d |" % cov.get("industry_named", 0))
    L.append("| 宽基/风格 | %d |" % cov.get("broad", 0))
    L.append("| 未映射 | %d |" % cov.get("unmapped", 0))
    L.append("| 行业组数 | %d |" % cov.get("groups", 0))
    L.append("")
    L.append("最大的几组：%s\n" % "、".join(
        "%s %d" % (g["group"], g["names"]) for g in (cov.get("top_groups") or [])))
    L.append("## 各档读数（同一份面板、同一条腿链，只换选择规则）\n")
    L.append("| 档 | 每行业上限 | 年化 | 样本外 | 夏普 | 最大回撤 | 换手/决策 | 最差年(pp) | 前两年占比 | 容量(元) | 书内最大组 | 年门 | 档位词 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in out["rungs"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["label"], "—" if r["cap"] is None else r["cap"],
            _pct(r["cagr"]), _pct(r["cagr_oos"]),
            "n/a" if r["sharpe"] is None else "%.3f" % r["sharpe"],
            _pct(r["maxdd"]),
            "n/a" if r["turnover_per_decision"] is None else "%.3f" % r["turnover_per_decision"],
            "n/a" if r["worst_year_pp"] is None else "%.2f" % r["worst_year_pp"],
            "n/a" if r["top2_share"] is None else "%.2f%%" % (r["top2_share"] * 100.0),
            "n/a" if r["capacity_cny"] is None else "{:,.0f}".format(r["capacity_cny"]),
            "%d 名（书内 %d 名）" % (r["biggest_group_last"], r["n_names_last"]),
            r["gate"], r["word"]))
    L.append("")
    L.append("## 年度收益（%）\n")
    years = [y["year"] for y in out["rungs"][0]["years"]] if out["rungs"] else []
    L.append("| 档 | %s |" % " | ".join(str(y) for y in years))
    L.append("|---|%s|" % ("---|" * len(years)))
    for r in out["rungs"]:
        m = {y["year"]: y["net_pct"] for y in r["years"]}
        L.append("| %s | %s |" % (r["label"], " | ".join(
            "%.2f" % m[y] if y in m else "—" for y in years)))
    L.append("")
    L.append("## 年度收益按行业拆开（Y4 的分子是谁给的）\n")
    ypnl = (out.get("base") or {}).get("year_group_pnl_pct") or {}
    if ypnl:
        L.append("| 年 | 合计 | 前几组 |")
        L.append("|---|---|---|")
        for y in sorted(ypnl):
            top = (ypnl[y].get("groups") or [])[:5]
            L.append("| %s | %+.2f%% | %s |" % (
                y, float(ypnl[y].get("total_pct") or 0.0),
                "、".join("%s %+.2fpp" % (g["group"], g["pnl_pct"]) for g in top)))
    else:
        L.append("—")
    L.append("")
    L.append("## 最后一期决策的行业构成（封顶对今天的书做了什么）\n")
    for r in out["rungs"]:
        mix = ", ".join("%s×%d" % (k, v) for k, v in sorted(r["last_decision_mix"].items()))
        L.append("- **%s**：%s（书内 %d 名）" % (r["label"], mix or "—", r["n_names_last"]))
    L.append("")
    L.append("## 复现门\n")
    j = out["join"]
    L.append("- 发布 %s：年化 %s / 夏普 %s / 换手 %s" % (
        j["cell"], j["cagr_published"], j["sharpe_published"], j["turnover_published"]))
    L.append("- 重推：年化 %s / 夏普 %s（发布精度漂移 %s / %s）" % (
        j["cagr_rerun"], j["sharpe_rerun"], j["cagr_pub_drift"], j["sharpe_pub_drift"]))
    L.append("")
    L.append("## 这张纸不做什么\n")
    L.append("- 不声称官方行业分类：行业标签是从 ETF 名称关键词读出来的，覆盖率印在上面；")
    L.append("- 不重推引擎/分类器/年门/容量规则，全部 import；")
    L.append("- 不把「今天被封顶后的持仓」当历史结论，年门只在历史曲线上读；")
    L.append("- 封顶档位的换手成本仍按 10bp 平成本计，未叠加冲击（r2705–r2708 的冲击尺子是另一张纸）。")
    os.makedirs(os.path.dirname(MD), exist_ok=True)
    with open(MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print("rendered", MD)
    return 0


# ---------------------------------------------------------------- check
def check(out=None):
    out = out or _read_json(RESULT)
    if not out:
        return 2
    errs = []
    if not out["join"]["ok"]:
        return 1
    base = out["rungs"][0]
    if abs(float(base["cagr_cost_pp_vs_base"] or 0.0)) > 1e-9:
        errs.append("base rung carries a non-zero cagr cost")
    for r in out["rungs"]:
        word = G.verdict({"checks": r["checks"]})
        if word != r["gate"]:
            errs.append("%s: gate word %s != recomputed %s" % (r["label"], r["gate"], word))
        top2 = r["top2_share"]
        if top2 is None:
            errs.append("%s: no top2 share" % r["label"])
            continue
        want = rung_word(top2, r["cagr_cost_pp_vs_base"])
        if want != r["word"]:
            errs.append("%s: rung word %s != recomputed %s" % (r["label"], r["word"], want))
        if r["cap"] is not None:
            over = {k: v for k, v in r["last_decision_mix"].items() if v > r["cap"]}
            if over:
                errs.append("%s: last decision breaks the cap: %s" % (r["label"], over))
    verdict = face_verdict(True, out["rungs"])
    if verdict != out["verdict"]:
        errs.append("face verdict %s != recomputed %s" % (out["verdict"], verdict))
    cov = out.get("coverage") or {}
    if cov.get("names") and cov.get("industry_named", 0) + cov.get("broad", 0) + \
            cov.get("unmapped", 0) != cov["names"]:
        errs.append("coverage does not add up: %s" % cov)
    if errs:
        for e in errs:
            print("CHECK FAILED:", e)
        return 1
    print("CHECK OK: cell=%s rungs=%d verdict=%s cheapest=%s" % (
        CELL, len(out["rungs"]), out["verdict"],
        (out.get("clearest") or out.get("cheapest_clearing_rung") or {}).get("label")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    # L1 longest keyword wins: 新能源ETF is 新能源 not 能源; 创新药 is 医药 not 科技
    assert industry_of("新能源ETF") == "新能源", industry_of("新能源ETF")
    assert industry_of("能源ETF") == "能源"
    assert industry_of("创新药ETF") == "医药", industry_of("创新药ETF")
    assert industry_of("科技ETF") == "科技"
    legs += 1

    # L2 broad-index and style names become 'broad'; unknown names 'unmapped'
    assert industry_of("创业板ETF") == "broad"
    assert industry_of("沪深300ETF") == "broad"
    assert industry_of("某某主题ETF") in ("unmapped", "broad")
    assert industry_of("") == "unmapped"
    legs += 1

    # L3 non-equity classes keep their class name (capped too, but not industry)
    cmap = {"510300": ("equity", "沪深300ETF"), "518880": ("commodity", "黄金ETF"),
            "511010": ("equity", "国债ETF")}
    cls = pd.Series({"510300": "equity", "518880": "commodity", "511010": "equity"})
    gm = build_group_map(["510300", "518880", "511010"], cmap, cls)
    assert gm["518880"] == "commodity", gm
    assert gm["510300"] == "broad"
    legs += 1

    # L4 the picker never returns more than asked and never repeats a name
    s = pd.Series({("A%02d" % i): float(100 - i) for i in range(40)})
    four = ("equity", "commodity", "convertible", "bond")
    grp4 = {("A%02d" % i): four[i // 10] for i in range(40)}
    picks = industry_pick(s, 35, 10, grp4)
    assert len(picks) == 35, len(picks)
    assert len(set(picks)) == 35
    legs += 1

    # L5 a binding cap respects the per-group limit
    cnt = {}
    for p in picks:
        cnt[grp4[p]] = cnt.get(grp4[p], 0) + 1
    assert max(cnt.values()) <= 10 and sum(cnt.values()) == 35, cnt
    legs += 1

    # L6 a cap tighter than the group count runs a shorter book, never padded
    picks1 = industry_pick(s, 35, 1, grp4)
    assert len(picks1) == 4, len(picks1)
    legs += 1

    # L7 cap=None is the plain top-n rule
    picks0 = industry_pick(s, 35, None, grp4)
    assert picks0 == list(s.sort_values(ascending=False).index[:35])
    legs += 1

    # L8 rung words
    assert rung_word(0.7952, -0.1) == "Y4_STILL_FAILS"
    assert rung_word(0.69, -0.2) == "Y4_CLEARED_FOR_FREE"
    assert rung_word(0.69, -1.0) == "Y4_CLEARED_AT_A_PRICE"
    assert rung_word(0.69, -5.0) == "Y4_CLEARED_EATS_THE_BOOK"
    assert rung_word(None, None) == "Y4_UNMEASURED"
    legs += 1

    # L9 face verdicts
    assert face_verdict(False, []) == "INDUSTRY_CAP_BOOK_NOT_REPRODUCED"
    assert face_verdict(True, [{"word": "Y4_STILL_FAILS"}]) == \
        "INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE"
    assert face_verdict(True, [{"word": "Y4_STILL_FAILS"},
                               {"word": "Y4_CLEARED_FOR_FREE"}]) == \
        "INDUSTRY_CAP_FIXES_THE_GATE_FOR_FREE"
    assert face_verdict(True, [{"word": "Y4_CLEARED_AT_A_PRICE"}]) == \
        "INDUSTRY_CAP_FIXES_THE_GATE_AT_A_PRICE"
    assert face_verdict(True, [{"word": "Y4_CLEARED_EATS_THE_BOOK"}]) == \
        "INDUSTRY_CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK"
    legs += 1

    # L10 published-precision drift: rounding is not drift, a real move still reds
    assert pub_drift(0.934, 0.93) == 0.0
    assert pub_drift(0.96, 0.93) > 0.0
    legs += 1

    # L11 capacity rule on a synthetic trade table
    amt = pd.DataFrame({"X": [1e6]}, index=[pd.Timestamp("2020-01-02")])
    tr = [{"date": pd.Timestamp("2020-01-02"), "delta": {"X": 0.05}}]
    assert capacity_of(tr, amt) == 1_000_000, capacity_of(tr, amt)
    legs += 1

    # L12 run_industry_capped at cap=None is bit-identical to W.run_book
    idx = pd.bdate_range("2020-01-01", periods=140)
    rng = np.random.default_rng(7)
    syms = ["S%02d" % i for i in range(12)]
    close = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.01, (140, 12)), axis=0),
                         index=idx, columns=syms)
    openp = close.shift(1).bfill()
    amt2 = pd.DataFrame(5e8, index=idx, columns=syms)
    score = pd.DataFrame(rng.normal(0, 1, (140, 12)), index=idx, columns=syms)
    g = {s: ("equity" if i < 8 else "commodity") for i, s in enumerate(syms)}
    sa, _ = W.run_book(close, openp, amt2, score, 5, 6)
    sb, _, _, _ = run_industry_capped(close, openp, amt2, score, 5, 6, W.COST, None, g)
    assert float((sa - sb).abs().max()) == 0.0, float((sa - sb).abs().max())
    legs += 1

    # L13 a cap of 8 on an 8/4 universe is also bit-identical (cap not binding)
    sc, _, _, _ = run_industry_capped(close, openp, amt2, score, 5, 6, W.COST, 8, g)
    assert float((sa - sc).abs().max()) == 0.0
    legs += 1

    # L14 a binding cap changes the book (and therefore the curve)
    sd, _, md, _ = run_industry_capped(close, openp, amt2, score, 5, 6, W.COST, 2, g)
    assert float((sa - sd).abs().max()) > 0.0
    assert all(max(m["mix"].values()) <= 2 for m in md)
    assert all(m["n_names"] <= 4 for m in md)
    legs += 1

    # L15 year_rows carries the gate's row shape and the gate reads it
    rows = YG.year_rows(sa, last_year=int(sa.index[-1].year))
    assert rows and all({"year", "net_pct", "cohorts", "partial"} <= set(r) for r in rows)
    for r in rows:
        assert r["partial"] == (int(r["cohorts"]) < 4), r
    yc = G.year_checks(rows, None)
    assert yc["metrics"]["years"] == len(rows)
    assert yc["checks"]["C1_capacity"] is None
    legs += 1

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "render"])
    args = ap.parse_args()
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "render":
        return render()
    if args.cmd == "check":
        return check()
    out = build()
    print(json.dumps({"verdict": out["verdict"], "elapsed_sec": out["elapsed_sec"],
                      "sentence": out["sentence"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
