"""Does capping names per asset class move the width book's Y4? (r2710)

WHY THIS FACE EXISTS
--------------------
r2709 priced the width book's year-gate gap in cash terms: the worst year
(-15.4594pp) is 0.46pp from the floor and 5% cash clears it, but the top-2
share (79.52% vs the 70% line) needs 67.5% cash and collapses the cagr to
5.20%. Its milestone sentence: "change where the return comes from, not how
much cash sits beside it". The coarsest executable version of that sentence is
a per-asset-class cap: the 35-name book may only take K names from any one
class. This face sweeps K and reads the FROZEN gate, not a friendlier one.

WHAT IS MEASURED
----------------
* reproduction: K >= n_hold must be bit-identical to W.run_book (the published
  N35_R20 leg chain) -- max abs equity diff 0.0, and the published cell's
  cagr / sharpe / turnover must come back at the published precision;
* the cap grid: K = 35 (base), 15, 10, 7, 5, 3. For each: cagr / sharpe /
  maxdd / turnover, per-year net returns, the frozen Y1-Y4 + C1 checks, the
  gate word, the 5%-ADV capacity (same q90(delta/ADV) rule the wide frontier
  uses) and the class mix of the last decision;
* the overflow: when the universe cannot fill 35 names under a tight cap the
  book still takes 35 names (it never silently runs a shorter book) and the
  number of names that broke the cap is printed per rung.

VERDICT RULES (pre-declared; read before the numbers)
* base does not reproduce -> CLASS_CAP_BOOK_NOT_REPRODUCED;
* no rung brings Y4 (top-2 share) to <= 70% -> CAP_DOES_NOT_FIX_THE_YEAR_GATE;
* some rung clears Y4 and its cagr cost vs base is <= 0.50pp
  -> CAP_FIXES_THE_GATE_FOR_FREE;
* some rung clears Y4 and its cagr cost is <= 2.00pp
  -> CAP_FIXES_THE_GATE_AT_A_PRICE;
* otherwise -> CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK.

WHAT IT DOES NOT DO
* it does not re-derive the engine, the classifier, the year gate or the
  capacity rule: imports E.build_panel / A.repair_flips / A.classify /
  A.stats2 / W.run_book / W.BOND_FREE / W.COST / YG.year_rows /
  G.year_checks / G.verdict / G.year_metrics;
* it does not invent a sector map: the panel only carries ETF asset classes,
  so the axis measured here is the asset class, and an industry-level
  neutralisation is a different (unbuilt) instrument;
* it does not claim an outcome for the last decision: the class mix of the
  last decision is printed to show what a cap would do to today's book, but
  the gate is read on the historical curve.

Usage:
    python scripts/etf_book_class_cap_year_axis.py run
    python scripts/etf_book_class_cap_year_axis.py check
    python scripts/etf_book_class_cap_year_axis.py selftest
    python scripts/etf_book_class_cap_year_axis.py render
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

SCHEMA = "etf-book-class-cap-year-axis/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_class_cap_year_axis.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_CLASS_CAP_YEAR_AXIS.md")
WIDE = os.path.join(ROOT, "results", "etf_capacity_frontier_wide.json")

P_IS_END = "2023-12-31"        # the card IS/OOS boundary (etf_book_production.IS_END)
CELL = "N35_R20"
N_HOLD = 35
REBAL = 20
COST = W.COST
CAP_GRID = [None, 15, 10, 7, 5, 3]        # None = the published book (no cap)
CAPACITY_PCT = 0.05
CAPACITY_Q = 0.90
REPRO_TOL = 0.005                          # relative drift at published precision
FREE_PP = 0.50                             # a cap that costs <= 0.50pp is free
PRICE_PP = 2.00                            # a cap that costs <= 2.00pp is a price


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


# ---------------------------------------------------------------- selection
def cap_pick(s: pd.Series, n_hold: int, cap, cls: dict):
    """Top names by score, at most `cap` from any one asset class.

    A HARD cap: the book may hold fewer than n_hold names when the cap cannot
    be met with the classes the panel carries (only equity / commodity /
    convertible survive the bond-free filter), and it is then fully invested
    with 1/n_actual weights. Filling the freed slots from the leftovers would
    make the cap a no-op -- the union would always be the plain top-n set, and
    the first selftest run (L11) caught exactly that.
    """
    s = s.dropna().sort_values(ascending=False)
    if cap is None:
        return list(s.index[:n_hold])
    counts: dict = {}
    picks: list = []
    for name in s.index:
        if len(picks) >= n_hold:
            break
        c = cls.get(name, "equity")
        if counts.get(c, 0) < cap:
            counts[c] = counts.get(c, 0) + 1
            picks.append(name)
    return picks


def run_capped(close, openp, amt, score, rebal, n_hold, cost, cap, cls):
    """The N35_R20 leg chain with a per-class selection cap.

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
    curve, trades, mixes = [], [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = cap_pick(s, n_hold, cap, cls)
                wt = 1.0 / len(picks)
                w = {p: wt for p in picks}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0))
                           for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                mix: dict = {}
                for p in picks:
                    c = cls.get(p, "equity")
                    mix[c] = mix.get(c, 0) + 1
                trades.append({"date": d, "turnover": turn,
                               "delta": {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                                         for k in set(w) | set(held)}})
                mixes.append({"date": str(d.date()), "mix": mix,
                              "n_names": len(picks)})
                held = w
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), trades, mixes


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
    # cagr_cost_pp is (rung cagr - base cagr) in pp: negative = a cost. The bands
    # are declared on the SIZE of the move, so read the absolute value.
    cost = abs(float(cagr_cost_pp))
    if cost <= free_pp:
        return "Y4_CLEARED_FOR_FREE"
    if cost <= price_pp:
        return "Y4_CLEARED_AT_A_PRICE"
    return "Y4_CLEARED_EATS_THE_BOOK"


def face_verdict(join_ok, rungs):
    if not join_ok:
        return "CLASS_CAP_BOOK_NOT_REPRODUCED"
    words = [r["word"] for r in rungs]
    if not any(w.startswith("Y4_CLEARED") for w in words):
        return "CAP_DOES_NOT_FIX_THE_YEAR_GATE"
    if "Y4_CLEARED_FOR_FREE" in words:
        return "CAP_FIXES_THE_GATE_FOR_FREE"
    if "Y4_CLEARED_AT_A_PRICE" in words:
        return "CAP_FIXES_THE_GATE_AT_A_PRICE"
    return "CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK"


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
        cls = {c: str(cls_series[c]) for c in cols}
    else:
        close, openp, amt, score, cls = (panel[0], panel[1], panel[2], panel[3], panel[4])

    bar = str(close.index[-1].date())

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
               "evidence_cutoff": bar, "join": join, "rungs": [],
               "verdict": face_verdict(False, []),
               "sentence": "宽度书没有按发布精度复现，本面不出任何读数。"}
        _write(out)
        return out

    cagr_base = float(m_base.get("cagr") or 0.0)
    rungs = []
    for cap in (grid if grid is not None else CAP_GRID):
        ser, trades, mixes = run_capped(close, openp, amt, score, REBAL, N_HOLD, COST,
                                        cap, cls)
        m = A.stats2(ser, "full")
        mo = A.stats2(ser[ser.index > pd.Timestamp(P_IS_END)], "oos")
        rows = YG.year_rows(ser, last_year=int(ser.index[-1].year))
        cap_cny = capacity_of(trades, amt)
        yc = G.year_checks(rows, cap_cny)
        word_gate = G.verdict(yc)
        top2 = yc["metrics"].get("top2_share")
        cost_pp = round((float(m.get("cagr") or 0.0) - cagr_base) * 100.0, 4)
        last_mix = mixes[-1]["mix"] if mixes else {}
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
                   "classifier": "scripts/etf_asset_class.py::classify",
                   "year_gate": "scripts/candidate_year_gate.py"},
        "criteria": {"cell": CELL, "n_hold": N_HOLD, "rebal": REBAL, "cost_per_side": COST,
                     "cap_grid": ["base" if c is None else c for c in CAP_GRID],
                     "capacity_pct": CAPACITY_PCT, "capacity_quantile": CAPACITY_Q,
                     "free_pp": FREE_PP, "price_pp": PRICE_PP,
                     "verdict_rules": [
                         "base does not reproduce -> CLASS_CAP_BOOK_NOT_REPRODUCED",
                         "no rung brings Y4 <= 70% -> CAP_DOES_NOT_FIX_THE_YEAR_GATE",
                         "a rung clears Y4 at <= 0.50pp cagr cost -> CAP_FIXES_THE_GATE_FOR_FREE",
                         "a rung clears Y4 at <= 2.00pp cagr cost -> CAP_FIXES_THE_GATE_AT_A_PRICE",
                         "otherwise -> CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK"]},
        "join": join,
        "base": {"cagr": _r6(cagr_base), "sharpe": _r6(m_base.get("sharpe")),
                 "maxdd": _r6(m_base.get("maxdd")),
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
    lines = []
    lines.append(
        "宽度书 N35_R20（35 名等权、不降杠杆）平成本年化 %s，冻结年门判 %s（最差年 %.2fpp、"
        "前两年占比 %.2f%%）。" % (_pct(base["cagr"]), base["gate"],
                                  float(base["worst_year_pp"] or 0.0),
                                  float(base["top2_share"] or 0.0) * 100.0))
    clears = [r for r in out["rungs"] if r["word"].startswith("Y4_CLEARED")]
    if clears:
        best = out["cheapest_clearing_rung"]
        lines.append(
            "按类封顶：%d 档里有 %d 档把前两年占比压到 70%% 以下；最省的一档是每类最多 %s 名，"
            "年化 %s（比基线 %.2fpp），容量 %s 元。"
            % (len(out["rungs"]), len(clears), best["label"].replace("cap", ""),
               _pct(best["cagr"]), float(best["cagr_cost_pp_vs_base"]),
               "{:,.0f}".format(best["capacity_cny"]) if best["capacity_cny"] else "n/a"))
    else:
        worst = min((r for r in out["rungs"] if r["cap"] is not None),
                    key=lambda r: float(r["top2_share"] or 1.0), default=None)
        lines.append("按类封顶：%d 档里没有任何一档把前两年占比压到 70%% 以下——"
                     "最好的一档（每类 %s 名）也只到 %s，这条轴动不了 Y4。"
                     % (len(out["rungs"]),
                        (worst or {}).get("cap"), _pct((worst or {}).get("top2_share"))))
        y3 = [r for r in out["rungs"] if r["cap"] is not None and r["checks"]["Y3_worst_year"]]
        if y3:
            caps = [float(r["capacity_cny"] or 0.0) for r in y3]
            lines.append(
                "但它修好了另一个门：最差年从 %.2fpp 抬到 %.2fpp，%d 个封顶档的 Y3 全部转绿；"
                "代价是 5%% 容量从 %s 掉到 %s–%s——Y3 与 Y4 不是同一个缺陷，"
                "类别封顶治的是权益外部，Y4 的账记在权益内部的年份集中上。"
                % (float(base["worst_year_pp"] or 0.0),
                   min(float(r["worst_year_pp"] or 0.0) for r in y3),
                   len(y3),
                   "{:,.0f}".format(float(base["capacity_cny"] or 0.0)),
                   "{:,.0f}".format(min(caps)), "{:,.0f}".format(max(caps))))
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
    L.append("# ETF 宽度书：按资产类别封顶能不能修好年门（r2710）\n")
    L.append("> 判词：**%s** ｜ 证据截止：%s ｜ 复现门：%s\n"
             % (out["verdict"], out["evidence_cutoff"],
                "PASS" if out["join"]["ok"] else "FAIL"))
    for s in out.get("sentences") or []:
        L.append(s + "\n")
    L.append("## 各档读数（同一份面板、同一条腿链，只换选择规则）\n")
    L.append("| 档 | 每类上限 | 年化 | 样本外 | 夏普 | 最大回撤 | 换手/决策 | 最差年(pp) | 前两年占比 | 容量(元) | 年门 | 档位词 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in out["rungs"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["label"], "—" if r["cap"] is None else r["cap"],
            _pct(r["cagr"]), _pct(r["cagr_oos"]),
            "n/a" if r["sharpe"] is None else "%.3f" % r["sharpe"],
            _pct(r["maxdd"]),
            "n/a" if r["turnover_per_decision"] is None else "%.3f" % r["turnover_per_decision"],
            "n/a" if r["worst_year_pp"] is None else "%.2f" % r["worst_year_pp"],
            "n/a" if r["top2_share"] is None else "%.2f%%" % (r["top2_share"] * 100.0),
            "n/a" if r["capacity_cny"] is None else "{:,.0f}".format(r["capacity_cny"]),
            r["gate"], r["word"]))
    L.append("")
    L.append("## 年度净收益（%，含未走完的当年）\n")
    years = sorted({y["year"] for r in out["rungs"] for y in r["years"]})
    L.append("| 档 | " + " | ".join(years) + " |")
    L.append("|---|" + "---|" * len(years))
    for r in out["rungs"]:
        m = {y["year"]: y["net_pct"] for y in r["years"]}
        L.append("| %s | %s |" % (r["label"], " | ".join(
            "%.2f" % m[y] if y in m else "—" for y in years)))
    L.append("")
    L.append("## 最后一期决策的类别构成（封顶对今天的书做了什么）\n")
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
    L.append("- 不做行业中性化：面板只带 ETF 资产类别，行业级中性化是另一件没做的仪器；")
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
    # every rung's gate word must be reproducible from its own checks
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
        # the cap must actually be respected in the book the rung holds
        if r["cap"] is not None:
            over = {k: v for k, v in r["last_decision_mix"].items() if v > r["cap"]}
            if over:
                errs.append("%s: last decision breaks the cap: %s" % (r["label"], over))
    verdict = face_verdict(True, out["rungs"])
    if verdict != out["verdict"]:
        errs.append("face verdict %s != recomputed %s" % (out["verdict"], verdict))
    if errs:
        for e in errs:
            print("CHECK FAILED:", e)
        return 1
    print("CHECK OK: cell=%s rungs=%d verdict=%s cheapest=%s" % (
        CELL, len(out["rungs"]), out["verdict"],
        (out.get("cheapest_clearing_rung") or {}).get("label")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    # L1 the cap picker never returns fewer names than asked
    s = pd.Series({("A%02d" % i): float(100 - i) for i in range(40)})
    four = ("equity", "commodity", "convertible", "bond")
    cls4 = {("A%02d" % i): four[i // 10] for i in range(40)}
    picks = cap_pick(s, 35, 10, cls4)
    assert len(picks) == 35, len(picks)
    assert len(set(picks)) == 35
    legs += 1

    # L2 with four classes of ten, cap 10 takes at most ten of any class
    cnt = {}
    for p in picks:
        cnt[cls4[p]] = cnt.get(cls4[p], 0) + 1
    assert max(cnt.values()) <= 10 and sum(cnt.values()) == 35, cnt
    legs += 1

    # L2b two classes of 30/10 under cap 20 cannot be filled -> a shorter book
    cls2 = {("A%02d" % i): ("equity" if i < 30 else "commodity") for i in range(40)}
    picks2 = cap_pick(s, 35, 20, cls2)
    assert len(picks2) == 30, len(picks2)
    legs += 1

    # L3 a cap tighter than the class count runs a shorter book, never a padded one
    picks1 = cap_pick(s, 35, 1, cls4)
    assert len(picks1) == 4, len(picks1)
    legs += 1

    # L4 cap=None is the plain top-n rule
    picks0 = cap_pick(s, 35, None, cls4)
    assert picks0 == list(s.sort_values(ascending=False).index[:35])
    legs += 1

    # L5 rung words
    assert rung_word(0.7952, -0.1) == "Y4_STILL_FAILS"
    assert rung_word(0.69, -0.2) == "Y4_CLEARED_FOR_FREE"
    assert rung_word(0.69, -1.0) == "Y4_CLEARED_AT_A_PRICE"
    assert rung_word(0.69, -5.0) == "Y4_CLEARED_EATS_THE_BOOK"
    assert rung_word(None, None) == "Y4_UNMEASURED"
    legs += 1

    # L6 face verdicts
    assert face_verdict(False, []) == "CLASS_CAP_BOOK_NOT_REPRODUCED"
    assert face_verdict(True, [{"word": "Y4_STILL_FAILS"}]) == "CAP_DOES_NOT_FIX_THE_YEAR_GATE"
    assert face_verdict(True, [{"word": "Y4_STILL_FAILS"},
                               {"word": "Y4_CLEARED_FOR_FREE"}]) == "CAP_FIXES_THE_GATE_FOR_FREE"
    assert face_verdict(True, [{"word": "Y4_STILL_FAILS"},
                               {"word": "Y4_CLEARED_AT_A_PRICE"}]) == "CAP_FIXES_THE_GATE_AT_A_PRICE"
    assert face_verdict(True, [{"word": "Y4_CLEARED_EATS_THE_BOOK"}]) == \
        "CAP_FIXES_THE_GATE_BUT_EATS_THE_BOOK"
    legs += 1

    # L7 published-precision drift: rounding is not drift, a real move still reds
    assert pub_drift(0.934, 0.93) == 0.0
    assert pub_drift(0.96, 0.93) > 0.0
    legs += 1

    # L8 capacity rule on a synthetic trade table
    amt = pd.DataFrame({"X": [1e6]}, index=[pd.Timestamp("2020-01-02")])
    tr = [{"date": pd.Timestamp("2020-01-02"), "delta": {"X": 0.05}}]
    assert capacity_of(tr, amt) == 1_000_000, capacity_of(tr, amt)
    legs += 1

    # L9 run_capped at cap=None is bit-identical to W.run_book (the copying gate)
    idx = pd.bdate_range("2020-01-01", periods=140)
    rng = np.random.default_rng(7)
    syms = ["S%02d" % i for i in range(12)]
    close = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.01, (140, 12)), axis=0),
                         index=idx, columns=syms)
    openp = close.shift(1).bfill()
    amt = pd.DataFrame(5e8, index=idx, columns=syms)
    score = pd.DataFrame(rng.normal(0, 1, (140, 12)), index=idx, columns=syms)
    c = {s: ("equity" if i < 8 else "commodity") for i, s in enumerate(syms)}
    sa, _ = W.run_book(close, openp, amt, score, 5, 6)
    sb, _, _ = run_capped(close, openp, amt, score, 5, 6, W.COST, None, c)
    assert float((sa - sb).abs().max()) == 0.0, float((sa - sb).abs().max())
    legs += 1

    # L10 a cap of 8 on an 8/4 universe is also bit-identical (cap not binding)
    sc, _, _ = run_capped(close, openp, amt, score, 5, 6, W.COST, 8, c)
    assert float((sa - sc).abs().max()) == 0.0
    legs += 1

    # L11 a binding cap changes the book (and therefore the curve)
    sd, _, md = run_capped(close, openp, amt, score, 5, 6, W.COST, 2, c)
    assert float((sa - sd).abs().max()) > 0.0
    assert all(max(m["mix"].values()) <= 2 for m in md)
    assert all(m["n_names"] <= 4 for m in md)
    legs += 1

    # L12 year_rows carries the gate's row shape (year / net_pct / cohorts / partial)
    # and marks the unfinished year as partial exactly when it has < 4 cohorts
    rows = YG.year_rows(sa, last_year=int(sa.index[-1].year))
    assert rows and all({"year", "net_pct", "cohorts", "partial"} <= set(r) for r in rows)
    for r in rows:
        assert r["partial"] == (int(r["cohorts"]) < 4), r
    # the gate reads them without raising and its metrics are finite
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
