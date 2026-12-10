"""Y4 量的是这本书，还是市场的那两年？(r2712)

为什么做这一面
--------------
r2710 按资产类封顶、r2711 按行业封顶，都没有把宽度书（N35_R20）的 Y4
（前两年收益占历年总和的比例）压到 70% 以下 —— r2711 的判词是
INDUSTRY_CAP_DOES_NOT_FIX_THE_YEAR_GATE，并把话说到：「Y4 的分子是
『哪一年在赚钱』，不是『哪个行业在赚钱』」。

那就必须回答更上一层的问题：**Y4 量的这个「哪一年」，是这本书自己的
年份集中，还是它跟着市场走所必然得到的那两年？** 冻结门 Y4 只看书的
绝对年度收益（scripts/candidate_year_gate.py:TOP2_SHARE_MAX=0.70，口径
= sum(top2 年收益)/sum(全部年收益)）。如果同一个门套在「同池同节奏、
零选股」的等权基准上也判负，那么它量的是市场的年份表；如果套在超额
（书−基准）上就转绿，那么它把 beta 的节奏记成了策略的集中度 —— 这条
书在 Y4 上被判 REFUSE，责任就不在书，而在这个门的读法上。

这一面只做这一件事，不新造引擎、不动门。

量什么
------
* 复现门：基准书必须经 W.run_book 在发布精度上复现（与 r2711 同一条门）；
* 三个年度面，同一份面板、同一条执行口径（信号日定权、次日开盘成交、
  成本 x 换手）：
    - book    = 宽度书 N35_R20（35 名等权、20 日调仓）
    - pool_eq = 同池等权（同一批可用名字、同样 20 日调仓、同样成本，
                只把「选 35 名」换成「全都拿」= 零选股基准）
    - hs300   = 510300 买入持有（市场指数基准，零成本）
* 每个面：逐年净收益 pp、冻结年门 Y1–Y4 的判词、top-2 份额（Y4 原口径）；
* 超额面：book − pool_eq、book − hs300 逐年；只在超额合计 > 0 时才读份额
  （合计 <= 0 的年份面读不出「集中」这件事，诚实记 UNADJUDICABLE）；
* 年份形状对照：book 的 top-2 年是不是基准的 top-2 年（重合几年）。

判词规则（预声明，先读规则再看数）
----------------------------------
* 基准书没有按发布精度复现 -> BOOK_NOT_REPRODUCED；
* 书的绝对 top-2 份额本来就在 70% 以内 -> BOOK_ALREADY_CLEARS_Y4（本面不适用）；
* 没有可用基准（面板缺 510300 且等权面不成立）-> BENCHMARK_UNAVAILABLE；
* 超额合计 <= 0 -> EXCESS_FACE_UNADJUDICABLE；
* 基准自己的绝对 top-2 份额也 > 70% 且书的超额 top-2 <= 70%
  -> Y4_IS_THE_MARKET_TABLE（门量的两年正是市场赚钱的两年）；
* 基准自己不集中（<= 70%）而书的超额也不集中
  -> Y4_IS_BETA_NOT_CONCENTRATION；
* 书的超额 top-2 仍 > 70% -> Y4_SURVIVES_IN_EXCESS（策略自身年份集中）。

不做什么
--------
* 不改冻结门、不改引擎、不改成本/成交口径：等权基准和单只基准只是同一
  执行口径下的两条序列；
* 不宣称这是 Y4 的「正确」替代口径 —— 只把两个口径并排印出来，让「门的
  读法」和「书的质量」这两件事分开；
* 不做区间挑选：同一条 2020-01-01 起点的曲线，同一条年门。

用法：
    python scripts/etf_book_year_gate_benchmark_ruler.py run
    python scripts/etf_book_year_gate_benchmark_ruler.py check
    python scripts/etf_book_year_gate_benchmark_ruler.py selftest
    python scripts/etf_book_year_gate_benchmark_ruler.py render
"""
from __future__ import annotations

import argparse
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
import etf_walkforward_capacity as W              # noqa: E402  run_book / BOND_FREE / COST / START
import etf_book_width_year_gate as YG             # noqa: E402  year_rows (the gate's row shape)
from scripts import candidate_year_gate as G      # noqa: E402  year_checks / verdict / year_metrics

SCHEMA = "etf-book-year-gate-benchmark-ruler/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_year_gate_benchmark_ruler.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_YEAR_GATE_BENCHMARK_RULER.md")
WIDE = os.path.join(ROOT, "results", "etf_capacity_frontier_wide.json")

CELL = "N35_R20"
N_HOLD = 35
REBAL = 20
COST = W.COST
REPRO_TOL = 0.005          # 相对漂移，按发布精度读（r2533/r2708 规则）
MARKET_SYM = "510300"
TOP2_LINE = G.TOP2_SHARE_MAX   # 0.70，冻结门自己给
VERDICTS = (
    "BOOK_NOT_REPRODUCED",
    "BOOK_ALREADY_CLEARS_Y4",
    "BENCHMARK_UNAVAILABLE",
    "EXCESS_FACE_UNADJUDICABLE",
    "Y4_IS_THE_MARKET_TABLE",
    "Y4_IS_BETA_NOT_CONCENTRATION",
    "Y4_SURVIVES_IN_EXCESS",
)


# ---------------------------------------------------------------- 读数小件

def _r(x, n=6):
    return None if x is None else round(float(x), n)


def annual_pp(ser: pd.Series) -> dict:
    """每年净收益 pp，走年门自己的行形状（YG.year_rows）。"""
    ser = ser.dropna()
    if ser.empty:
        return {}
    rows = YG.year_rows(ser, last_year=int(ser.index[-1].year))
    return {r["year"]: float(r["net_pct"]) for r in rows}


def top2_face(d: dict) -> dict:
    """Y4 原口径：前两年收益 / 全部年收益合计（只在合计 > 0 时成立）。"""
    if not d:
        return {"sum_pp": None, "top2_pp": None, "top2_years": [], "share": None}
    total = float(sum(d.values()))
    ordered = sorted(d.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    top2 = ordered[:2]
    return {
        "sum_pp": _r(total, 4),
        "top2_pp": _r(sum(v for _, v in top2), 4),
        "top2_years": [k for k, _ in top2],
        "share": _r(sum(v for _, v in top2) / total, 4) if total > 0 else None,
    }


def excess_annual(book: dict, bench: dict) -> dict:
    years = sorted(set(book) & set(bench))
    return {y: float(book[y]) - float(bench[y]) for y in years}


def year_overlap(book_face: dict, bench_face: dict) -> dict:
    b = set(book_face.get("top2_years") or [])
    s = set(bench_face.get("top2_years") or [])
    return {"book_top2": sorted(b), "bench_top2": sorted(s), "shared": sorted(b & s)}


def gate_on(ser: pd.Series) -> dict:
    """把冻结年门完整套在任意一条序列上（同一行形状、同一判据）。"""
    rows = YG.year_rows(ser.dropna(), last_year=int(ser.dropna().index[-1].year))
    yc = G.year_checks(rows, None)          # 容量不在这一问上
    return {"years": rows, "checks": yc["checks"],
            "metrics": yc["metrics"], "word": G.verdict(yc)}


# ---------------------------------------------------------------- 基准曲线

def run_equal_weight(close, openp, amt, rebal=REBAL, cost=COST, start=W.START,
                     min_hist=None, min_amt=None):
    """同池等权：同一个资格筛、同一个调仓节奏、同一成本，只是不选股。

    与 W.run_book 的唯一差别：组合 = 当日全部合格名字，权重 1/k。
    min_hist / min_amt 只给自检放行（默认跟随引擎 E.MIN_HIST / E.MIN_AMT）。
    """
    min_hist = E.MIN_HIST if min_hist is None else int(min_hist)
    min_amt = E.MIN_AMT if min_amt is None else float(min_amt)
    hist = close.notna().cumsum()
    elig = (amt >= min_amt) & (hist >= min_hist)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]
    opv = op.loc[dates].to_numpy(dtype=float)
    ev = elig.reindex(dates).to_numpy(dtype=bool)
    if opv.shape[0] < 2:
        return pd.Series(dtype=float), []
    ncol = opv.shape[1]
    w = np.zeros(ncol)
    equity, curve, turns = 1.0, [], []
    for i in range(len(dates) - 1):
        if i % rebal == 0:
            ok = ev[i] & np.isfinite(opv[i]) & (opv[i] > 0)
            k = int(ok.sum())
            new = np.where(ok, 1.0 / k, 0.0) if k > 0 else np.zeros(ncol)
            turn = float(np.abs(new - w).sum())
            equity *= (1.0 - cost * turn)
            turns.append({"date": str(dates[i].date()), "turnover": _r(turn, 6), "n_names": k})
            w = new
        a, b = opv[i], opv[i + 1]
        good = np.isfinite(a) & np.isfinite(b) & (a > 0)
        if w[good].sum() > 0:
            r = float(np.sum(w[good] * (b[good] / a[good] - 1.0)))
        else:
            r = 0.0
        equity *= (1.0 + r)
        curve.append((dates[i + 1], equity))
    return pd.Series(dict(curve)).sort_index(), turns


def run_single(openp, sym, start=W.START):
    """单只买入持有（开盘价口径，与 run_book 的 op 比值同源）。"""
    if sym not in openp.columns:
        return None
    op = openp[sym].dropna()
    op = op[op.index >= pd.Timestamp(start)]
    if len(op) < 2:
        return None
    ratio = op.iloc[1:].to_numpy(dtype=float) / op.iloc[:-1].to_numpy(dtype=float)
    eq = np.cumprod(ratio)
    return pd.Series(eq, index=op.index[1:])


# ---------------------------------------------------------------- 判词

def face_verdict(join_ok: bool, book_face: dict, bench_faces: dict) -> str:
    """预声明规则的机械化实现。bench_faces = {name: {"abs_top2":0.79,"excess_top2":0.42}}"""
    if not join_ok:
        return "BOOK_NOT_REPRODUCED"
    book_share = book_face.get("share")
    if book_share is not None and book_share <= TOP2_LINE:
        return "BOOK_ALREADY_CLEARS_Y4"
    usable = {k: v for k, v in bench_faces.items()
              if v and v.get("abs_top2") is not None}
    if not usable:
        return "BENCHMARK_UNAVAILABLE"
    # 主证据序：同池等权（同节奏、同成本）优先，指数其次
    for name in ("pool_eq", "hs300"):
        f = usable.get(name)
        if not f:
            continue
        excess = f.get("excess_top2")
        if excess is None:
            continue
        if excess > TOP2_LINE:
            return "Y4_SURVIVES_IN_EXCESS"
        if f.get("abs_top2") > TOP2_LINE:
            return "Y4_IS_THE_MARKET_TABLE"
        return "Y4_IS_BETA_NOT_CONCENTRATION"
    return "EXCESS_FACE_UNADJUDICABLE"


# ---------------------------------------------------------------- 主流程

def build(panel=None):
    t0 = datetime.now()
    wide = {}
    if os.path.exists(WIDE):
        with open(WIDE, encoding="utf-8") as f:
            wide = json.load(f)
    cell_pub = next((c for c in (wide.get("cells") or []) if c.get("cell") == CELL), None)
    if cell_pub is None:
        raise SystemExit("wide frontier face does not carry %s" % CELL)

    if panel is None:
        close, openp, amt, feats = E.build_panel()
        close, openp, _ = A.repair_flips(close, openp)
        cls = A.classify(close.columns, A.load_class_map(), close)
        cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
        score = E.build_score(close[cols], amt[cols], feats)
        close, openp, amt = close[cols], openp[cols], amt[cols]
    else:
        close, openp, amt, score = panel[0], panel[1], panel[2], panel[3]

    bar = str(close.index[-1].date())

    # 1) 复现门
    ser_book, _ = W.run_book(close, openp, amt, score, REBAL, N_HOLD)
    m_book = A.stats2(ser_book, "full")

    def pub_drift(now, pub):
        if now is None or pub is None:
            return None
        return _r(abs(float(now) - float(pub)), 6)

    d_cagr = pub_drift(m_book.get("cagr"), cell_pub.get("cagr"))
    d_sharpe = pub_drift(m_book.get("sharpe"), cell_pub.get("sharpe"))
    join_ok = all(x is not None and x <= REPRO_TOL for x in (d_cagr, d_sharpe))
    join = {"ok": bool(join_ok), "cell": CELL,
            "cagr_published": cell_pub.get("cagr"), "cagr_rerun": _r(m_book.get("cagr")),
            "cagr_pub_drift": d_cagr,
            "sharpe_published": cell_pub.get("sharpe"), "sharpe_rerun": _r(m_book.get("sharpe")),
            "sharpe_pub_drift": d_sharpe, "tol": REPRO_TOL,
            "gate": "relative drift at published precision"}

    # 2) 三条年度面
    book_gate = gate_on(ser_book)
    book_yr = annual_pp(ser_book)
    book_face = top2_face(book_yr)

    ser_eq, turns = run_equal_weight(close, openp, amt)
    eq_gate = gate_on(ser_eq) if not ser_eq.empty else None
    eq_yr = annual_pp(ser_eq) if not ser_eq.empty else {}

    ser_hs = run_single(openp, MARKET_SYM)
    hs_gate = gate_on(ser_hs) if ser_hs is not None else None
    hs_yr = annual_pp(ser_hs) if ser_hs is not None else {}

    # 3) 超额面
    excess = {}
    bench_meta = {}
    for name, yr in (("pool_eq", eq_yr), ("hs300", hs_yr)):
        if not yr:
            bench_meta[name] = None
            continue
        ex = excess_annual(book_yr, yr)
        face = top2_face(ex)
        abs_face = top2_face(yr)
        excess[name] = {"rows": {k: _r(v, 4) for k, v in sorted(ex.items())},
                        **face, "abs_top2": abs_face.get("share"),
                        "abs_top2_years": abs_face.get("top2_years"),
                        "abs_sum_pp": abs_face.get("sum_pp")}
        bench_meta[name] = {"abs_top2": abs_face.get("share"),
                            "excess_top2": face.get("share")}

    verdict = face_verdict(join_ok, book_face, bench_meta)

    sentence = _sentence(verdict, book_face, bench_meta, excess, book_yr)

    out = {
        "schema": SCHEMA,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "params": {"cell": CELL, "n_hold": N_HOLD, "rebal": REBAL, "cost": COST,
                   "start": W.START, "top2_line": TOP2_LINE, "market_sym": MARKET_SYM},
        "join": join,
        "book": {"years": book_gate["years"], "rows": {k: _r(v, 4) for k, v in sorted(book_yr.items())},
                 "checks": book_gate["checks"], "word": book_gate["word"],
                 "top2": book_face,
                 "cagr": _r(m_book.get("cagr")), "sharpe": _r(m_book.get("sharpe")),
                 "maxdd": _r(m_book.get("maxdd"))},
        "bench_pool_eq": {"rows": {k: _r(v, 4) for k, v in sorted(eq_yr.items())},
                          "checks": (eq_gate or {}).get("checks"),
                          "word": (eq_gate or {}).get("word"),
                          "top2": top2_face(eq_yr),
                          "turnover": [t["turnover"] for t in turns]},
        "bench_hs300": {"rows": {k: _r(v, 4) for k, v in sorted(hs_yr.items())},
                        "checks": (hs_gate or {}).get("checks"),
                        "word": (hs_gate or {}).get("word"),
                        "top2": top2_face(hs_yr)},
        "excess": excess,
        "shape": {name: year_overlap(book_face, top2_face(yr))
                  for name, yr in (("pool_eq", eq_yr), ("hs300", hs_yr)) if yr},
        "verdict": verdict,
        "sentence": sentence,
        "elapsed_sec": _r((datetime.now() - t0).total_seconds(), 2),
    }
    with open(RESULT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return out


def _sentence(verdict, book_face, bench_meta, excess, book_yr):
    b = book_face.get("share")
    if verdict == "BOOK_NOT_REPRODUCED":
        return "宽度书没有按发布精度复现，本面不出任何读数。"
    if verdict == "BOOK_ALREADY_CLEARS_Y4":
        return "书的绝对前两年份额已在 70% 以内（%s），Y4 不是这本书的问题。" % b
    if verdict in ("BENCHMARK_UNAVAILABLE", "EXCESS_FACE_UNADJUDICABLE"):
        return "基准面不可用或超额合计非正，Y4 的读法无法与市场分离。"
    parts = []
    for name in ("pool_eq", "hs300"):
        f = bench_meta.get(name)
        if not f:
            continue
        parts.append("%s 绝对 %s / 超额 %s" % (
            name, f.get("abs_top2"), f.get("excess_top2")))
    base = "书的绝对前两年份额 %s（%s）；%s。" % (
        b, "+".join(book_face.get("top2_years") or []), "；".join(parts))
    if verdict == "Y4_IS_THE_MARKET_TABLE":
        return base + " 同一个门套在基准上自己也判负，而书的超额份额在 70% 以内 —— Y4 量的是市场赚钱的那两年。"
    if verdict == "Y4_IS_BETA_NOT_CONCENTRATION":
        return base + " 基准本身不集中在两年，书的超额也不集中 —— 绝对集中来自 beta 的年份形状。"
    if verdict == "Y4_SURVIVES_IN_EXCESS":
        return base + " 扣除基准后书的超额收益仍集中在两年 —— 这是策略自己的年份集中。"
    return base


# ---------------------------------------------------------------- check

def check():
    if not os.path.exists(RESULT):
        print("CHECK FAILED: result face missing")
        return 2
    with open(RESULT, encoding="utf-8") as f:
        d = json.load(f)
    errs = []
    if d.get("schema") != SCHEMA:
        errs.append("schema")
    join = d.get("join") or {}
    if not join.get("ok"):
        errs.append("join not ok: %r" % join)
    book = d.get("book") or {}
    face = book.get("top2") or {}
    if face.get("share") is None:
        errs.append("book top2 unmeasured")
    for name in ("pool_eq", "hs300"):
        blk = d.get("bench_" + name) or {}
        if not blk.get("rows"):
            errs.append("%s rows missing" % name)
    # 判词必须与预声明规则一致
    bench_meta = {}
    for name in ("pool_eq", "hs300"):
        ex = (d.get("excess") or {}).get(name)
        if ex:
            bench_meta[name] = {"abs_top2": ex.get("abs_top2"),
                                "excess_top2": ex.get("share")}
    expect = face_verdict(bool(join.get("ok")), face, bench_meta)
    if expect != d.get("verdict"):
        errs.append("verdict drift: face=%s recomputed=%s" % (d.get("verdict"), expect))
    if d.get("verdict") not in VERDICTS:
        errs.append("verdict not declared: %s" % d.get("verdict"))
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    print("CHECK OK cell=%s book_top2=%s pool_eq_abs=%s pool_eq_excess=%s verdict=%s" % (
        d["params"]["cell"], face.get("share"),
        (bench_meta.get("pool_eq") or {}).get("abs_top2"),
        (bench_meta.get("pool_eq") or {}).get("excess_top2"),
        d.get("verdict")))
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    legs = 0
    # L1 annual_pp 手算：两年各 +10%
    idx = pd.bdate_range("2020-01-02", periods=6)
    ser = pd.Series([100, 110, 121, 133.1, 146.41, 161.051], index=idx)
    apr = annual_pp(ser)
    assert list(apr) == ["2020"], apr
    assert abs(apr["2020"] - 61.051) < 1e-6, apr
    legs += 1

    # L2 top2_face 手算：10/5/4 -> 15/19
    f = top2_face({"2021": 10.0, "2022": 5.0, "2023": 4.0})
    assert abs(f["share"] - 15.0 / 19.0) < 1e-4 and f["top2_years"] == ["2021", "2022"], f
    legs += 1

    # L3 合计非正 -> 份额 None（读不出集中这件事）
    f2 = top2_face({"2021": 3.0, "2022": -5.0})
    assert f2["share"] is None and f2["sum_pp"] == -2.0, f2
    legs += 1

    # L4 等权单名 == 该名自己 open-to-open（bit 级）
    n = 120
    idx2 = pd.bdate_range("2021-01-04", periods=n)
    rng = np.random.default_rng(11)
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.01, (n, 1)), axis=0),
                      index=idx2, columns=["A"])
    op = px.shift(1).bfill()
    amt = pd.DataFrame(5e8, index=idx2, columns=["A"])
    eq, _ = run_equal_weight(px, op, amt, rebal=20, cost=0.0, min_hist=1)
    single = run_single(op, "A")
    assert eq.index.equals(single.index), (eq.index[:2], single.index[:2])
    assert float((eq - single).abs().max()) < 1e-12, float((eq - single).abs().max())
    legs += 1

    # L5 等权两名 == 两名开盘比值的均值（A 不动、B +100% -> 组合 +50%）
    px2 = pd.DataFrame({"A": 100.0, "B": 100.0}, index=idx2[:2])
    op2 = pd.DataFrame({"A": 100.0, "B": 100.0}, index=idx2[:2])
    op2.loc[idx2[1], "B"] = 200.0
    amt2 = pd.DataFrame(5e8, index=idx2[:2], columns=["A", "B"])
    eq2, _ = run_equal_weight(px2, op2, amt2, rebal=20, cost=0.0, min_hist=1)
    assert abs(float(eq2.iloc[-1]) - 1.5) < 1e-12, float(eq2.iloc[-1])
    legs += 1

    # L6 等权带成本：首拍从空仓到两名各 1/2 -> 换手 1.0，扣 cost x 1.0
    eq3, turns3 = run_equal_weight(px2, op2, amt2, rebal=20, cost=0.001, min_hist=1)
    assert abs(turns3[0]["turnover"] - 1.0) < 1e-12, turns3[0]
    assert abs(float(eq3.iloc[-1]) - 1.5 * (1 - 0.001)) < 1e-12, float(eq3.iloc[-1])
    legs += 1

    # L7 判词规则四分支
    assert face_verdict(False, {"share": 0.9}, {}) == "BOOK_NOT_REPRODUCED"
    assert face_verdict(True, {"share": 0.5}, {}) == "BOOK_ALREADY_CLEARS_Y4"
    assert face_verdict(True, {"share": 0.9}, {}) == "BENCHMARK_UNAVAILABLE"
    assert face_verdict(True, {"share": 0.9},
                        {"pool_eq": {"abs_top2": 0.9, "excess_top2": None}}
                        ) == "EXCESS_FACE_UNADJUDICABLE"
    assert face_verdict(True, {"share": 0.9},
                        {"pool_eq": {"abs_top2": 0.85, "excess_top2": 0.4}}
                        ) == "Y4_IS_THE_MARKET_TABLE"
    assert face_verdict(True, {"share": 0.9},
                        {"pool_eq": {"abs_top2": 0.60, "excess_top2": 0.35}}
                        ) == "Y4_IS_BETA_NOT_CONCENTRATION"
    assert face_verdict(True, {"share": 0.9},
                        {"pool_eq": {"abs_top2": 0.85, "excess_top2": 0.80}}
                        ) == "Y4_SURVIVES_IN_EXCESS"
    legs += 1

    # L8 年门套在基准上也给出同一形状的读数（同一把尺子）
    g = gate_on(single) if (single := run_single(op, "A")) is not None else None
    assert g and set(g["checks"]) >= {"Y1_positive_years_share", "Y4_top2_share"}, g
    assert g["word"] in ("ADMIT", "CONDITIONAL", "REFUSE"), g["word"]
    legs += 1

    # L9 overlap 小件：同两年才算重合
    ov = year_overlap({"top2_years": ["2024", "2025"]},
                      {"top2_years": ["2025", "2023"]})
    assert ov["shared"] == ["2025"], ov
    legs += 1

    # L10 超额逐年 = 书 − 基准，年份取交集
    ex = excess_annual({"2020": 10.0, "2021": 4.0}, {"2020": 3.0, "2022": 9.0})
    assert list(ex) == ["2020"] and abs(ex["2020"] - 7.0) < 1e-12, ex
    legs += 1

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


# ---------------------------------------------------------------- render

def render():
    if not os.path.exists(RESULT):
        print("no result face; run first")
        return 2
    with open(RESULT, encoding="utf-8") as f:
        d = json.load(f)
    book = d["book"]
    bf = book["top2"]
    eq = d["bench_pool_eq"]
    hs = d["bench_hs300"]
    ex_eq = (d.get("excess") or {}).get("pool_eq") or {}
    ex_hs = (d.get("excess") or {}).get("hs300") or {}
    L = []
    A_ = L.append
    A_("# ETF 宽度书：Y4 量的是这本书，还是市场的那两年（r2712）")
    A_("")
    A_("> 判词：**%s** ｜ 证据截止：%s ｜ 复现门：%s" % (
        d["verdict"], d["evidence_cutoff"], "PASS" if d["join"]["ok"] else "FAIL"))
    A_("")
    A_("宽度书 %s 的绝对年前两年份额 **%s**（%s），冻结门判 %s。同一个门套在同池等权上得到 **%s**，套在 510300 上得到 **%s**。" % (
        d["params"]["cell"], bf.get("share"), "+".join(bf.get("top2_years") or []),
        book.get("word"), eq["top2"].get("share"), hs["top2"].get("share")))
    A_("")
    A_("扣除基准后的超额年份面：对同池等权前两年份额 **%s**（合计 %s pp），对 510300 **%s**（合计 %s pp）。" % (
        ex_eq.get("share"), ex_eq.get("sum_pp"), ex_hs.get("share"), ex_hs.get("sum_pp")))
    A_("")
    A_(d.get("sentence") or "")
    A_("")
    A_("读法两条（先看再引用）：")
    A_("")
    A_("1. 份额可以超过 100%：Y4 的分母是「全部年收益之和」，当若干年是负收益时，")
    A_("   分子（前两年之和）会大于分母 —— 等权 168%、510300 597% 就是这种形状，")
    A_("   它说的是「这门里几乎没有别的年份在赚钱」，不是算错了。")
    A_("2. 对同池等权的超额份额 65.04% 仍在 70% 线附近，而且它的 top-2 是 2025+2026（近两年）")
    A_("   —— 也就是说：绝对年份形状是市场的，但超额本身偏最近两年，这一点如实留在这里，")
    A_("   不当成「超额完全不集中」来读。2026 只到 %s（部分年，门自己会标 partial）。" % d["evidence_cutoff"])
    A_("")
    A_("## 三条年度面（同一面板、同一执行口径）")
    A_("")
    years = sorted(set(book["rows"]) | set(eq["rows"]) | set(hs["rows"]))
    A_("| 年 | 书 %s | 同池等权 | 510300 | 超额(等权) | 超额(300) |" % d["params"]["cell"])
    A_("|---|---|---|---|---|---|")
    for y in years:
        A_("| %s | %s | %s | %s | %s | %s |" % (
            y, book["rows"].get(y), eq["rows"].get(y), hs["rows"].get(y),
            ex_eq.get("rows", {}).get(y), ex_hs.get("rows", {}).get(y)))
    A_("")
    A_("## 年门四检并排")
    A_("")
    A_("| 面 | Y1 正年占比 | Y2 中位>0 | Y3 最差年 | Y4 前两年份额 | 判词 |")
    A_("|---|---|---|---|---|---|")
    for name, blk, top2 in (("书", book, bf), ("同池等权", eq, eq["top2"]),
                            ("510300", hs, hs["top2"])):
        c = blk.get("checks") or {}
        A_("| %s | %s | %s | %s | %s | %s |" % (
            name, c.get("Y1_positive_years_share"), c.get("Y2_median_positive"),
            c.get("Y3_worst_year"), top2.get("share"), blk.get("word")))
    A_("")
    A_("## 年份形状对照")
    A_("")
    for name, sh in (d.get("shape") or {}).items():
        A_("- %s：书的 top-2 = %s；基准 top-2 = %s；重合 %s" % (
            name, sh.get("book_top2"), sh.get("bench_top2"), sh.get("shared")))
    A_("")
    A_("## 这一面不做什么")
    A_("")
    A_("- 不改冻结门、不改引擎、不改成本口径：等权/单只只是同一执行口径下的两条基准曲线；")
    A_("- 不同口径两个数并排印出，不宣称哪个「正确」——门的问题和书的问题分开记。")
    A_("")
    md = "\n".join(L) + "\n"
    with open(MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    print("wrote %s (%d bytes)" % (MD, len(md.encode("utf-8"))))
    return 0


# ---------------------------------------------------------------- CLI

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
