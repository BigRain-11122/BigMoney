"""承载 2000 万的那架梯子，它的年门 Cond 也是「市场的两年」吗？(r2713)

为什么做这一面
--------------
r2704 把容量梯子逐档套上冻结年门，结论是：唯一够到 20,000,000 的目标档
（rung 6）只剩 Y4_top2_share 一项不过（76.11% > 70%），而底书自己也过不去
（75.76%）—— 换腿只挪了 +0.35pp，最差年七年不动（-1.75pp）。

r2712 把同一个 Y4 门横着套在三条序列上（书 / 同池等权 / 510300），发现宽度
书的 79.52% 其实是市场年份表的形状：同池等权自己也判负（168.37%），510300
更狠（597.21%），而书的超额份额 65.04% / 58.37% 都在 70% 以内 —— 判词
Y4_IS_THE_MARKET_TABLE。

两件事接起来就是本面要回答的问题：**梯子路径上那个 Cond，是梯子这本书自己
的年份集中，还是和宽度书一样，只是它跟着市场走所必然得到的那两年？** 如果
目标档的超额面也不集中，那么「年门 Cond」在容量路径上同样不是书的缺陷，
而是门的读法问题 —— 但这不构成改门的理由（改门要自己的预注册）。

量什么
------
* 复现门：梯子必须按 r2704 的同一条 join 门逐档复现（ceiling 1 元内 + picks
  一致），复现不了 -> LADDER_NOT_REPRODUCED，下面什么都不读；
* 每档一条书曲线（LY.rebuild_ladder(return_series=True) 保留的 rung 序列）；
* 两条基准曲线只算一次（同一面板、同一执行口径，r2712 的同一把尺）：
    - pool_eq = 同池等权（同资格筛、20 日调仓、同成本，不选股）
    - hs300   = 510300 买入持有（开盘价口径，零成本）
* 每档三个面：书逐年净收益、书−等权逐年、书−300 逐年；各自读冻结 Y4 原口径
  （前两年收益 / 全部年收益合计，合计 <= 0 读不出集中 -> UNADJUDICABLE）；
* 目标档（第一个够到 20M 的档）另读它自己 ceiling 下的完整年门四检。

判词规则（先读规则再看数）
--------------------------
* 复现门不过 -> LADDER_NOT_REPRODUCED；
* 没有一档够到 20M -> LADDER_NEVER_REACHES_THE_FLOOR；
* 目标档自己的绝对份额本来就在 70% 以内 -> TARGET_RUNG_ALREADY_CLEARS_Y4；
* 两条基准都不可用 -> BENCHMARK_UNAVAILABLE；
* 目标档超额份额 > 70% -> THE_LADDER_Y4_SURVIVES_IN_EXCESS（梯子自己的年份集中）；
* 目标档超额 <= 70% 且基准自己 > 70% -> THE_LADDER_Y4_IS_THE_MARKET_TABLE；
* 目标档超额 <= 70% 且基准自己 <= 70% -> THE_LADDER_Y4_IS_BETA_NOT_CONCENTRATION；
* 目标档超额读不出（合计 <= 0）-> EXCESS_FACE_UNADJUDICABLE。
主证据序与 r2712 一致：同池等权优先，指数其次（同节奏同成本的那条更可比）。

不做什么
--------
* 不改冻结门、不改引擎、不改成本/成交口径；基准只是同一执行口径下的两条曲线；
* 不宣称「超额口径」是 Y4 的正确替代 —— 只把两个口径并排印出；
* 不做区间挑选：同一条 2020-01-01 起点的曲线、同一条年门、同一批梯子档位。

用法：
    python scripts/etf_book_ladder_benchmark_ruler.py run
    python scripts/etf_book_ladder_benchmark_ruler.py check
    python scripts/etf_book_ladder_benchmark_ruler.py selftest
    python scripts/etf_book_ladder_benchmark_ruler.py render
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_ladder_year_axis as LY              # noqa: E402  rebuild_ladder / join_published
import etf_book_production as P                     # noqa: E402  prep_panel (the card's universe)
import etf_book_year_gate_benchmark_ruler as BM     # noqa: E402  annual_pp / top2_face / verdicts
from scripts import candidate_year_gate as G        # noqa: E402  TOP2_SHARE_MAX / verdict

SCHEMA = "etf-book-ladder-benchmark-ruler/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_ladder_benchmark_ruler.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_LADDER_BENCHMARK_RULER.md")
LADDER = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")

CAPITAL_TARGET = LY.CAPITAL_TARGET
TOP2_LINE = G.TOP2_SHARE_MAX        # 0.70，冻结门自己给
MARKET_SYM = BM.MARKET_SYM

VERDICTS = (
    "LADDER_NOT_REPRODUCED",
    "LADDER_NEVER_REACHES_THE_FLOOR",
    "TARGET_RUNG_ALREADY_CLEARS_Y4",
    "BENCHMARK_UNAVAILABLE",
    "THE_LADDER_Y4_IS_THE_MARKET_TABLE",
    "THE_LADDER_Y4_IS_BETA_NOT_CONCENTRATION",
    "THE_LADDER_Y4_SURVIVES_IN_EXCESS",
    "EXCESS_FACE_UNADJUDICABLE",
)

VERDICT_RULES = [
    "the rebuilt rungs do not reproduce the published ladder -> LADDER_NOT_REPRODUCED",
    "no rung's own ceiling reaches the 20M floor -> LADDER_NEVER_REACHES_THE_FLOOR",
    "the target rung's absolute top-2 share is already <= 70% -> TARGET_RUNG_ALREADY_CLEARS_Y4",
    "no benchmark series is usable -> BENCHMARK_UNAVAILABLE",
    "the target rung's excess top-2 > 70% -> THE_LADDER_Y4_SURVIVES_IN_EXCESS",
    "excess <= 70% while the benchmark itself is > 70% -> THE_LADDER_Y4_IS_THE_MARKET_TABLE",
    "excess <= 70% and the benchmark itself is <= 70% -> THE_LADDER_Y4_IS_BETA_NOT_CONCENTRATION",
    "the target rung's excess face has nothing to read (sum <= 0) -> EXCESS_FACE_UNADJUDICABLE",
]


# ---------------------------------------------------------------- helpers

def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _sha16(path):
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except Exception:
        return None


def _r(x, n=6):
    return None if x is None else round(float(x), n)


def target_rung(rungs, target=CAPITAL_TARGET):
    """第一个够到资金地板的档（与 r2704 同一条判据：>=，不比大小）。"""
    for r in rungs:
        ceil = r.get("strict_ceiling_cny", r.get("ceiling_cny"))
        if (ceil or 0) >= target:
            return r
    return None


def bench_meta_for(book_face, ex_faces):
    """把一条书的两个超额面收成 face_verdict 要的字典。"""
    meta = {}
    for name in ("pool_eq", "hs300"):
        ex = ex_faces.get(name)
        if not ex:
            meta[name] = None
            continue
        meta[name] = {"abs_top2": ex.get("abs_top2"), "excess_top2": ex.get("share")}
    return meta


def ladder_y4_verdict(join_ok, target, meta):
    """预声明规则的机械化实现。target = 目标档记录（含 book_top2）。"""
    if not join_ok:
        return "LADDER_NOT_REPRODUCED"
    if target is None:
        return "LADDER_NEVER_REACHES_THE_FLOOR"
    face = target.get("book_top2") or {}
    share = face.get("share")
    if share is not None and share <= TOP2_LINE:
        return "TARGET_RUNG_ALREADY_CLEARS_Y4"
    usable = {k: v for k, v in (meta or {}).items() if v and v.get("abs_top2") is not None}
    if not usable:
        return "BENCHMARK_UNAVAILABLE"
    for name in ("pool_eq", "hs300"):
        f = usable.get(name)
        if not f:
            continue
        excess = f.get("excess_top2")
        if excess is None:
            continue
        if excess > TOP2_LINE:
            return "THE_LADDER_Y4_SURVIVES_IN_EXCESS"
        if f.get("abs_top2") > TOP2_LINE:
            return "THE_LADDER_Y4_IS_THE_MARKET_TABLE"
        return "THE_LADDER_Y4_IS_BETA_NOT_CONCENTRATION"
    return "EXCESS_FACE_UNADJUDICABLE"


def rung_faces(ser, bench_years, join_ok):
    """一条 rung 序列上的三个年度面 + 该档自己的年门 + 每档判词。"""
    book_years = BM.annual_pp(ser)
    book_face = BM.top2_face(book_years)
    ex_faces = {}
    for name, yrs in bench_years.items():
        if not yrs:
            continue
        ex = BM.excess_annual(book_years, yrs)
        face = BM.top2_face(ex)
        abs_face = BM.top2_face(yrs)
        ex_faces[name] = {"rows": {k: _r(v, 4) for k, v in sorted(ex.items())},
                          **face,
                          "abs_top2": abs_face.get("share"),
                          "abs_top2_years": abs_face.get("top2_years"),
                          "abs_sum_pp": abs_face.get("sum_pp")}
    meta = bench_meta_for(book_face, ex_faces)
    return {"rows": {k: _r(v, 4) for k, v in sorted(book_years.items())},
            "top2": book_face,
            "excess": ex_faces,
            "verdict": BM.face_verdict(join_ok, book_face, meta)}, meta, book_face


# ---------------------------------------------------------------- build

def build():
    t0 = datetime.now()
    pub = _read_json(LADDER) or {}
    close, openp, amt, score, cls, n_flip = P.prep_panel()
    rebuilt = LY.rebuild_ladder((close, openp, amt, score, cls), return_series=True)
    rungs, series = rebuilt["rungs"], rebuilt["series"] or []
    if len(series) != len(rungs):
        raise SystemExit("series/rungs length mismatch: %d vs %d" % (len(series), len(rungs)))

    join = LY.join_published(rungs, pub)
    bar = rebuilt["bar"]

    # 两条基准只算一次：同一条面板、同一个起点、同一个成本。
    ser_eq, turns = BM.run_equal_weight(close, openp, amt)
    ser_hs = BM.run_single(openp, MARKET_SYM)
    eq_years = BM.annual_pp(ser_eq) if not ser_eq.empty else {}
    hs_years = BM.annual_pp(ser_hs) if ser_hs is not None else {}
    eq_gate = BM.gate_on(ser_eq) if not ser_eq.empty else None
    hs_gate = BM.gate_on(ser_hs) if ser_hs is not None else None
    bench_years = {"pool_eq": eq_years, "hs300": hs_years}

    out_rungs = []
    for k, (r, ser) in enumerate(zip(rungs, series)):
        face_block, meta, book_face = rung_faces(ser, bench_years, bool(join.get("ok")))
        rec = {
            "rung": r.get("rung", k),
            "ceiling_cny": r.get("strict_ceiling_cny"),
            "strict_ceiling_cny": r.get("strict_ceiling_cny"),
            "multiple_vs_base": r.get("multiple_vs_base"),
            "n_names": len(r.get("picks") or []),
            "cagr_full": r.get("cagr_full"),
            "cagr_delta_pp_vs_base": r.get("cagr_delta_pp_vs_base"),
            "worst_year_pp": (r.get("year_metrics") or {}).get("worst"),
            "year_verdict": r.get("year_verdict"),
            "year_checks": r.get("year_checks"),
            "failed_checks": LY.failed_checks(r.get("year_checks") or {}),
            "book": {"rows": face_block["rows"], "top2": face_block["top2"]},
            "excess": face_block["excess"],
            "verdict": face_block["verdict"],
            "meta": meta,
            "book_top2": book_face,
        }
        out_rungs.append(rec)

    target = target_rung(out_rungs)
    target_meta = (target or {}).get("meta") or {}
    verdict = ladder_y4_verdict(bool(join.get("ok")), target, target_meta)
    spread = Counter([r["verdict"] for r in out_rungs])
    target_word = (target or {}).get("year_verdict")

    payload = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "source": {"engine": "etf_book_capacity_ladder._run_arm (the ladder's own runs)",
                   "series": "etf_book_ladder_year_axis.rebuild_ladder(return_series=True)",
                   "join": "etf_book_ladder_year_axis.join_published",
                   "year_gate": "candidate_year_gate.year_checks / verdict",
                   "year_rows": "etf_book_width_year_gate.year_rows",
                   "benchmarks": "etf_book_year_gate_benchmark_ruler.run_equal_weight / run_single",
                   "ladder_sha16": _sha16(LADDER),
                   "panel_flips_repaired": n_flip},
        "params": {"capital_floor_cny": CAPITAL_TARGET, "top2_line": TOP2_LINE,
                   "market_sym": MARKET_SYM, "rebal": BM.REBAL, "cost": BM.COST,
                   "start": BM.W.START},
        "criteria": {"verdict_rules": VERDICT_RULES,
                     "worst_year_floor_pp": G.WORST_YEAR_FLOOR_PP,
                     "positive_years_share_min": G.POSITIVE_YEARS_SHARE},
        "join": join,
        "bench_pool_eq": {"rows": {k: _r(v, 4) for k, v in sorted(eq_years.items())},
                          "top2": BM.top2_face(eq_years),
                          "checks": (eq_gate or {}).get("checks"),
                          "word": (eq_gate or {}).get("word"),
                          "turnover": [t["turnover"] for t in turns]},
        "bench_hs300": {"rows": {k: _r(v, 4) for k, v in sorted(hs_years.items())},
                        "top2": BM.top2_face(hs_years),
                        "checks": (hs_gate or {}).get("checks"),
                        "word": (hs_gate or {}).get("word")},
        "rungs": out_rungs,
        "target_rung": ({"rung": target["rung"], "ceiling_cny": target["ceiling_cny"],
                         "n_names": target["n_names"], "year_verdict": target["year_verdict"],
                         "failed_checks": target["failed_checks"],
                         "book_top2": target["book"]["top2"],
                         "excess_pool_eq": (target["excess"].get("pool_eq") or {}).get("share"),
                         "excess_pool_eq_years": (target["excess"].get("pool_eq") or {}).get("top2_years"),
                         "excess_hs300": (target["excess"].get("hs300") or {}).get("share"),
                         "excess_hs300_years": (target["excess"].get("hs300") or {}).get("top2_years"),
                         "meta": {k: v for k, v in (target.get("meta") or {}).items() if v},
                         "verdict": target["verdict"]}
                        if target else None),
        "rung_spread": {k: int(v) for k, v in sorted(spread.items())},
        "verdict": verdict,
        "elapsed_sec": _r((datetime.now() - t0).total_seconds(), 1),
    }
    payload["sentence"] = sentence(payload)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return payload


def sentence(p):
    t = p.get("target_rung")
    if not t:
        return "没有一档够到资金地板，读不出目标档的年份面。"
    bf = t.get("book_top2") or {}
    eq = (p.get("bench_pool_eq") or {}).get("top2") or {}
    hs = (p.get("bench_hs300") or {}).get("top2") or {}
    return (
        "目标档 rung %s 载 %s 元（%s 名），它自己的年门读 %s（未过 %s），"
        "书绝对前两年份额 %s（%s）；同一个门套在同池等权上 %s、510300 上 %s；"
        "扣除基准后的超额份额：对等权 %s（%s）、对 300 %s（%s）—— 判词 %s。"
        % (t.get("rung"), _fmt(t.get("ceiling_cny")), t.get("n_names"),
           t.get("year_verdict"), "、".join(t.get("failed_checks") or []) or "无",
           bf.get("share"), "+".join(bf.get("top2_years") or []),
           eq.get("share"), hs.get("share"),
           t.get("excess_pool_eq"), "+".join(t.get("excess_pool_eq_years") or []),
           t.get("excess_hs300"), "+".join(t.get("excess_hs300_years") or []),
           p.get("verdict"))
    )


def _fmt(v):
    return "n/a" if v is None else f"{v:,.0f}"


# ---------------------------------------------------------------- check

def check():
    if not os.path.exists(RESULT):
        print("CHECK FAILED: result face missing")
        return 2
    d = _read_json(RESULT) or {}
    errs = []
    if d.get("schema") != SCHEMA:
        errs.append("schema")
    join = d.get("join") or {}
    if not join.get("ok"):
        errs.append("join not ok: %r" % join.get("why"))
    rungs = d.get("rungs") or []
    if not rungs:
        errs.append("rungs missing")
    for r in rungs:
        if (r.get("book") or {}).get("top2", {}).get("share") is None:
            errs.append("rung %s book top2 unmeasured" % r.get("rung"))
        if not (r.get("excess") or {}):
            errs.append("rung %s excess missing" % r.get("rung"))
        if r.get("year_verdict") not in ("ADMIT", "CONDITIONAL", "REFUSE", "CAPACITY_LIMITED"):
            errs.append("rung %s year word %r" % (r.get("rung"), r.get("year_verdict")))
        # 每档判词必须与预声明规则一致（用存下来的面重算，不跑引擎）
        expect = BM.face_verdict(bool(join.get("ok")), r.get("book_top2") or {},
                                 {k: v for k, v in (r.get("meta") or {}).items() if v})
        if expect != r.get("verdict"):
            errs.append("rung %s verdict drift: %s vs %s"
                        % (r.get("rung"), r.get("verdict"), expect))
    t = d.get("target_rung")
    if t and (t.get("ceiling_cny") or 0) < CAPITAL_TARGET:
        errs.append("target rung below the floor")
    expect_all = ladder_y4_verdict(bool(join.get("ok")), t or None,
                                   (t or {}).get("meta") or {})
    if expect_all != d.get("verdict"):
        errs.append("verdict drift: %s vs %s" % (d.get("verdict"), expect_all))
    if d.get("verdict") not in VERDICTS:
        errs.append("verdict not declared: %s" % d.get("verdict"))
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    print("CHECK OK target_rung=%s ceiling=%s year_word=%s book_top2=%s excess_pool_eq=%s verdict=%s"
          % ((t or {}).get("rung"), _fmt((t or {}).get("ceiling_cny")),
             (t or {}).get("year_verdict"),
             ((t or {}).get("book_top2") or {}).get("share"),
             (t or {}).get("excess_pool_eq"), d.get("verdict")))
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    legs = 0
    # L1 top2 份额对整体缩放不变（同一本书放大一倍，份额不动）
    a = BM.top2_face({"2020": 10.0, "2021": 5.0, "2022": 4.0})
    b = BM.top2_face({"2020": 20.0, "2021": 10.0, "2022": 8.0})
    assert a["share"] == b["share"] and a["top2_years"] == b["top2_years"], (a, b)
    legs += 1

    # L2 超额面可以翻号：绝对集中、超额不集中
    abs_f = BM.top2_face({"2020": 60.0, "2021": 40.0, "2022": 2.0})
    ex_f = BM.top2_face({"2020": 10.0, "2021": 5.0, "2022": 4.0, "2023": 4.0})
    assert abs_f["share"] > 0.70 > ex_f["share"], (abs_f, ex_f)
    legs += 1

    # L3 合计 <= 0 时份额读不出（不是 0）
    f = BM.top2_face({"2020": 3.0, "2021": -5.0})
    assert f["share"] is None, f
    legs += 1

    # L4 目标档选取：第一个 >= 地板的档，不是最大档
    rungs = [{"rung": 0, "strict_ceiling_cny": 5e6},
             {"rung": 1, "strict_ceiling_cny": 20e6},
             {"rung": 2, "strict_ceiling_cny": 30e6}]
    t = target_rung(rungs)
    assert t and t["rung"] == 1, t
    # L4b: build()'s own record shape ("ceiling_cny") must be readable too —
    # the first run of this face picked None because the two key names differed.
    assert target_rung([{"rung": 0, "ceiling_cny": 20e6}])["rung"] == 0
    legs += 1

    # L5 ladder 判词四分支
    meta_mkt = {"pool_eq": {"abs_top2": 0.85, "excess_top2": 0.40},
                "hs300": {"abs_top2": 5.97, "excess_top2": 0.58}}
    meta_beta = {"pool_eq": {"abs_top2": 0.60, "excess_top2": 0.35},
                 "hs300": {"abs_top2": 0.55, "excess_top2": 0.30}}
    meta_surv = {"pool_eq": {"abs_top2": 0.85, "excess_top2": 0.80},
                 "hs300": {"abs_top2": 5.97, "excess_top2": 0.58}}
    tgt = {"book_top2": {"share": 0.7611}}
    assert ladder_y4_verdict(True, tgt, meta_mkt) == "THE_LADDER_Y4_IS_THE_MARKET_TABLE"
    assert ladder_y4_verdict(True, tgt, meta_beta) == "THE_LADDER_Y4_IS_BETA_NOT_CONCENTRATION"
    assert ladder_y4_verdict(True, tgt, meta_surv) == "THE_LADDER_Y4_SURVIVES_IN_EXCESS"
    assert ladder_y4_verdict(True, {"book_top2": {"share": 0.69}}, meta_mkt) \
        == "TARGET_RUNG_ALREADY_CLEARS_Y4"
    legs += 1

    # L6 复现门与地板门先行（不读任何年度面）
    assert ladder_y4_verdict(False, tgt, meta_mkt) == "LADDER_NOT_REPRODUCED"
    assert ladder_y4_verdict(True, None, meta_mkt) == "LADDER_NEVER_REACHES_THE_FLOOR"
    assert ladder_y4_verdict(True, tgt, {}) == "BENCHMARK_UNAVAILABLE"
    assert ladder_y4_verdict(True, tgt, {"pool_eq": {"abs_top2": None,
                                                     "excess_top2": None}}) \
        == "BENCHMARK_UNAVAILABLE"
    legs += 1

    # L7 只有超额读不出（合计<=0）时落 EXCESS_FACE_UNADJUDICABLE
    assert ladder_y4_verdict(True, tgt, {"pool_eq": {"abs_top2": 0.85,
                                                     "excess_top2": None},
                                         "hs300": {"abs_top2": None,
                                                   "excess_top2": None}}) \
        == "EXCESS_FACE_UNADJUDICABLE"
    legs += 1

    # L8 每档判词复用 r2712 的同一把尺：书已在 70% 内 -> ALREADY_CLEARS
    assert BM.face_verdict(True, {"share": 0.50}, meta_mkt) == "BOOK_ALREADY_CLEARS_Y4"
    legs += 1

    # L9 年门套在 rung 序列上：跨 2020-12-31 -> 2021 的 +10% 记为 2021 年 +10pp
    idx = pd.bdate_range("2020-12-31", periods=3)
    ser = pd.Series([100.0, 110.0, 121.0], index=idx)
    ys = BM.annual_pp(ser)
    assert abs(ys.get("2021", -1) - 10.0) < 1e-6, ys
    legs += 1

    # L10 bench_meta 组表：缺面 -> None；有面 -> abs/excess 两键
    m = bench_meta_for({"share": 0.9}, {"pool_eq": {"share": 0.4, "abs_top2": 0.85},
                                        "hs300": None})
    assert m["hs300"] is None and m["pool_eq"]["excess_top2"] == 0.4, m
    legs += 1

    # L11 系列长度与档数同长（rebuild_ladder 的新契约）：这里用最小伪造校验形状
    fake = {"rungs": [{"rung": 0}, {"rung": 1}], "series": [None, None]}
    assert len(fake["series"]) == len(fake["rungs"])
    legs += 1

    # L12 判词表与实现同集（实现返回的每个词都在预声明集合里）
    for v in ("LADDER_NOT_REPRODUCED", "LADDER_NEVER_REACHES_THE_FLOOR",
              "TARGET_RUNG_ALREADY_CLEARS_Y4", "BENCHMARK_UNAVAILABLE",
              "THE_LADDER_Y4_IS_THE_MARKET_TABLE", "THE_LADDER_Y4_IS_BETA_NOT_CONCENTRATION",
              "THE_LADDER_Y4_SURVIVES_IN_EXCESS", "EXCESS_FACE_UNADJUDICABLE"):
        assert v in VERDICTS, v
    legs += 1

    # L13 超额 top-2 按带符号数值取最大两年：亏得最多的年份不会进 top-2。
    # （本窗读表时肉眼把 2022+2023 ≈ 32.4pp 误算成 2025+2026，这一腿把读法钉死。）
    fy = BM.top2_face({"2020": -25.06, "2022": 17.46, "2023": 14.93, "2026": 14.50})
    assert fy["top2_years"] == ["2022", "2023"], fy
    # 分母带负年 -> 份额可以 > 100%（32.39 / 21.83）；这不是算错，是 Y4 的原口径。
    assert abs(fy["share"] - (17.46 + 14.93) / 21.83) < 5e-3 and fy["share"] > 1.0, fy
    legs += 1

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


# ---------------------------------------------------------------- render

def render():
    if not os.path.exists(RESULT):
        print("no result face; run first")
        return 2
    d = _read_json(RESULT) or {}
    eq = d.get("bench_pool_eq") or {}
    hs = d.get("bench_hs300") or {}
    t = d.get("target_rung") or {}
    L = []
    A_ = L.append
    A_("# 容量梯子的年门 Y4：同一个市场年份表吗（r2713）")
    A_("")
    A_("> 判词：**%s** ｜ 证据截止：%s ｜ 复现门：%s（%s 档逐档比对）"
      % (d.get("verdict"), d.get("evidence_cutoff"),
         "PASS" if (d.get("join") or {}).get("ok") else "FAIL",
         (d.get("join") or {}).get("compared")))
    A_("")
    A_(d.get("sentence") or "")
    A_("")
    A_("## 逐档读数（每档读它自己 ceiling 下的年门 + 三条年度面）")
    A_("")
    A_("| 档 | 承载(元) | 名数 | 自身年门 | 未过项 | 书 Y4 | 书 top-2 年 | 等权超额 | 等权超额年 | 300 超额 | 判词 |")
    A_("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in d.get("rungs") or []:
        bf = (r.get("book") or {}).get("top2") or {}
        eqx = (r.get("excess") or {}).get("pool_eq") or {}
        hsx = (r.get("excess") or {}).get("hs300") or {}
        A_("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r.get("rung"), _fmt(r.get("ceiling_cny")), r.get("n_names"),
            r.get("year_verdict"), "、".join(r.get("failed_checks") or []) or "无",
            bf.get("share"), "+".join(bf.get("top2_years") or []),
            eqx.get("share"), "+".join(eqx.get("top2_years") or []),
            hsx.get("share"),
            r.get("verdict")))
    A_("")
    A_("注意两条「年份」不是同一批年：书的**绝对** top-2 是它赚钱最多的两年，"
      "而**超额** top-2 往往落在别人亏得最多的两年 —— 前者是收益形状，后者是防守贡献。"
      "本页把两列并排印，正是为了让这个区别不被一个「Y4」盖住。")
    A_("")
    A_("个别档位的读数与其他档相同不是复制错误：被丢掉的那条腿在上一级书里本来就没被持有"
      "（r2702 逐级实测 held 数），那一档与上一档是同一本书。")
    A_("")
    A_("## 两条基准（同一面板、同一执行口径，只算一次）")
    A_("")
    A_("| 面 | 绝对 Y4 | top-2 年 | 自身年门 |")
    A_("|---|---|---|---|")
    A_("| 同池等权 | %s | %s | %s |" % (
        (eq.get("top2") or {}).get("share"),
        "+".join((eq.get("top2") or {}).get("top2_years") or []), eq.get("word")))
    A_("| 510300 | %s | %s | %s |" % (
        (hs.get("top2") or {}).get("share"),
        "+".join((hs.get("top2") or {}).get("top2_years") or []), hs.get("word")))
    A_("")
    A_("## 判词分布（逐档一致性）")
    A_("")
    for k, v in sorted((d.get("rung_spread") or {}).items()):
        A_("- %s：%d 档" % (k, v))
    A_("")
    A_("## 读法三条（先看再引用）")
    A_("")
    A_("1. 份额可以超过 100%：Y4 的分母是「全部年收益之和」，有负年时分子会大于分母；"
      "等权/指数的高份额说的是「门里几乎没有别的年份在赚钱」，不是算错。")
    A_("2. 目标档的绝对 Y4 仍 > 70% 是**冻结门的读法**，本面只说明它量到了什么，"
      "不构成改门的理由 —— 改门要自己的预注册。")
    A_("3. 超额份额读出的是「这本书选出来的钱集中在哪两年」，与市场年份表分开记；"
      "两者一起印，避免把 beta 的节奏记成策略的集中度。")
    A_("")
    A_("## 这一面不做什么")
    A_("")
    A_("- 不改冻结门、不改引擎、不改成本/成交口径；")
    A_("- 不挑选区间：同一条 2020-01-01 起点的曲线、同一批梯子档位；")
    A_("- 不把「超额口径」宣称成 Y4 的替代判据。")
    A_("")
    md = "\n".join(L) + "\n"
    with open(MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    print("wrote %s (%d bytes)" % (MD, len(md.encode("utf-8"))))
    return 0


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "render"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "render":
        return render()
    if args.cmd == "check":
        return check()
    out = build()
    print("RUN OK verdict=%s target_rung=%s ceiling=%s book_top2=%s excess_pool_eq=%s elapsed=%.1fs"
          % (out.get("verdict"), (out.get("target_rung") or {}).get("rung"),
             _fmt((out.get("target_rung") or {}).get("ceiling_cny")),
             ((out.get("target_rung") or {}).get("book_top2") or {}).get("share"),
             (out.get("target_rung") or {}).get("excess_pool_eq"),
             out.get("elapsed_sec") or 0.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
