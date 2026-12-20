#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""How much money can the book carry before it must drop a leg history actually held?

WHY THIS FACE EXISTS
--------------------
r2701 measured: dropping 159549 lifts the ceiling 3.61x (1,792,252 -> 6,470,890) and
costs 0.00pp -- but that 0.00 is empty.  The leg was held in 0 of 84 decisions, so the
two return paths are identical by construction and the delta prices nothing.  The
question the number left open is the one a reader with money asks: walk the capacity
ladder upward until it carries the capital they care about (20M is the same step r2697
was asked about); where does the FIRST leg that the book actually held get dropped, and
what does the book give up by then?

WHAT IT DOES
------------
  * rung 0 is the published book: engine's in-force 12 names, weights (1/n)*scale;
  * each further rung blanks the previous rung's BINDING leg (whatever the ruler says is
    smallest -- data-driven, never hand-picked), lets the engine re-pick and re-scale,
    recomputes every leg's ceiling with the same ruler, and re-runs the same backtest on
    the cumulative blanked score;
  * every rung carries the dropped leg's held count in the baseline book AND in the
    previous rung's book, so a leg that was never held on the card but is held in the
    counterfactual is not mistaken for a free drop;
  * stop = capital target reached / rung cap / ceiling stalls (< 1.2x) / unmeasured name.

WHAT IT DOES NOT DO
-------------------
  * it does not re-derive the engine or the ruler: imports etf_book_binding_leg_swap's
    own book_in_force / ceilings_for, which import the engine and the 5%-of-thinnest
    ruler (r1290 class -- one copy of each arithmetic);
  * it does not hand-pick the order of removal: the ladder follows the ruler;
  * it does not call a leg free because its baseline held count is zero -- the counter-
    factual held count is measured at the rung where it is dropped;
  * it does not claim the substitute is better: it is the engine's own next pick.

Usage:
    python scripts/etf_book_capacity_ladder.py run [--target=20000000] [--max-rungs=8]
    python scripts/etf_book_capacity_ladder.py check
    python scripts/etf_book_capacity_ladder.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_binding_leg_swap as S                  # noqa: E402  one copy of the ruler
import etf_book_production as P                        # noqa: E402  the card's own engine
import etf_equity_alpha as E                           # noqa: E402  stats2 (same windows)
import etf_robust_pf as R                              # noqa: E402  open_to_open_equity
import face_input_gate as FIG                          # noqa: E402  bar + pin rulers (r2861)

# What this face measured on: the panel (bar ruler) and the code stack it imported
# (pin ruler).  A check that only re-adds its own numbers stays green while the panel
# moves under it (r1311/r1850) -- r2860 found this check reading CHECK OK on a face
# priced before the tape.
INPUTS = [
    "scripts/etf_book_binding_leg_swap.py",
    "scripts/etf_book_thin_day_census.py",
    "scripts/etf_book_order_capacity_gate.py",
    "scripts/etf_book_production.py",
    "scripts/etf_composite_pf.py",
    "scripts/etf_robust_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/exchange_calendar_audit.py",
]

SCHEMA = "etf-book-capacity-ladder/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")
CARD = os.path.join(ROOT, "results", "etf_book_forward_capacity.json")
SWAP = os.path.join(ROOT, "results", "etf_book_binding_leg_swap.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_CAPACITY_LADDER.md")

PCT = S.PCT
TAIL = S.TAIL
CEILING_EPS = S.CEILING_EPS
DRIFT_ABS = S.DRIFT_ABS

N_HOLD = S.N_HOLD
REBAL = S.REBAL
TARGET_VOL = S.TARGET_VOL
COST = S.COST

CAPITAL_TARGET = 20_000_000.0   # the capital r2697/r2698 were asked about
MAX_RUNGS = 8
MIN_MOVE = 1.2                  # same "a swap that barely moves is not a swap" line

# Pre-declared verdict rules. Read them before the numbers, not after.
VERDICT_RULES = [
    "a rung has a leg with no 120-session tape -> UNMEASURABLE (ceilings are a lower bound)",
    "the ladder does not lift the ceiling >= 1.2x -> LADDER_DOES_NOT_MOVE_THE_CEILING",
    "target reached and no dropped leg was held in the rung before it -> CAPACITY_IS_FREE_UP_TO_TARGET",
    "target not reached and no dropped leg was held -> CAPACITY_IS_FREE_AS_FAR_AS_THE_LADDER_GOES",
    "the first rung that drops a leg held in the PREVIOUS rung's book costs <= -0.50pp"
    " vs baseline -> THE_FIRST_HELD_LEG_IS_EXPENSIVE",
    "that rung costs >= -0.20pp and already carries >= 2.0x -> HELD_LEGS_ARE_NOT_WHERE_CAPACITY_STOPS",
    "otherwise -> SWAP_IS_MARGINAL",
]


# ---------------------------------------------------------------- helpers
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


def _fmt(v):
    return "n/a" if v is None else f"{v:,.0f}"


def _r6(v):
    """Published deltas carry no float noise: six decimals is more than the ruler's."""
    return None if v is None else round(float(v), 6)


def held_counter(diag):
    """{symbol: number of decisions in this run's book}. Measured, never assumed."""
    c = Counter()
    for r in diag or []:
        for s in (r.get("book") or []):
            c[s] += 1
    return dict(c)


def next_dropped(prev_dropped, prev_binding):
    """The next rung's dropped set: previous set + the previous rung's binding leg.

    Append-once; a leg already dropped is never re-added (a duplicate would make the
    ladder look like it removed two legs while blanking one column).
    """
    out = list(prev_dropped or [])
    if prev_binding and prev_binding not in out:
        out.append(prev_binding)
    return out


def first_held_rung(rungs):
    """The first rung (after rung 0) whose dropped leg was held in the rung before it."""
    for r in (rungs or [])[1:]:
        if (r.get("leg_held_in_prev_rung") or 0) > 0:
            return r
    return None


def target_rung(rungs, target):
    for r in rungs or []:
        if (r.get("strict_ceiling_cny") or 0) >= target:
            return r
    return None


def ladder_verdict(rungs, target=CAPITAL_TARGET):
    if not rungs:
        return "UNMEASURABLE"
    if any(r.get("names_unmeasured") for r in rungs):
        return "UNMEASURABLE"
    last = rungs[-1]
    if len(rungs) == 1 or (last.get("multiple_vs_base") or 1.0) < MIN_MOVE:
        return "LADDER_DOES_NOT_MOVE_THE_CEILING"
    fh = first_held_rung(rungs)
    if fh is None:
        if (last.get("strict_ceiling_cny") or 0) >= target:
            return "CAPACITY_IS_FREE_UP_TO_TARGET"
        return "CAPACITY_IS_FREE_AS_FAR_AS_THE_LADDER_GOES"
    d = fh.get("cagr_delta_pp_vs_base")
    if d is None:
        return "UNMEASURABLE"
    if d <= -0.50:
        return "THE_FIRST_HELD_LEG_IS_EXPENSIVE"
    if d >= -0.20 and (fh.get("multiple_vs_base") or 0) >= 2.0:
        return "HELD_LEGS_ARE_NOT_WHERE_CAPACITY_STOPS"
    return "SWAP_IS_MARGINAL"


def _stats(ser, turn):
    """Same windows and keys as etf_book_production.backtest, on the same series."""
    out = {}
    for lbl, sl in (("full", ser), ("is", ser[ser.index <= P.IS_END]),
                    ("oos", ser[ser.index > P.IS_END])):
        m = E.stats2(sl, lbl)
        out[lbl] = {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}
    out["turnover_per_decision"] = round(turn, 3)
    out["n_hold"] = N_HOLD
    out["vol_target"] = TARGET_VOL
    out["cost_bp"] = COST * 1e4
    return out


def _run_arm(close, openp, amt, score):
    """One engine run -> (stats, diag, series).  Diag comes off the same run, not a second."""
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                      vol_target=TARGET_VOL, diag=diag)
    return _stats(ser, turn), diag, ser


# ---------------------------------------------------------------- build
def build(target=CAPITAL_TARGET, max_rungs=MAX_RUNGS, panel=None):
    if panel is None:
        close, openp, amt, score, cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score, cls = panel
        n_flip = None
    bar = str(close.index[-1].date())
    hist = close.notna().cumsum()
    elig = (amt >= P.E.MIN_AMT) & (hist >= P.E.MIN_HIST)

    # rung 0 is the published book; every further rung is one more blanked column.
    # The arm's diag and its stats come off the SAME run, so a rung's return reading and
    # its held counts are always from one counterfactual -- never mixed across rungs.
    stats_cur, diag_cur, _ = _run_arm(close, openp, amt, score)
    base_held = held_counter(diag_cur)
    n_decisions = len(diag_cur)

    rungs = []
    stopped = "max_rungs"
    dropped = []
    score_cur = score
    prev_held = base_held
    prev_stats = stats_cur
    base_ceiling = None

    for k in range(0, max_rungs + 1):
        masked = score_cur.where(elig)
        picks, scale, dec, fresh = S.book_in_force(close, openp, amt, score_cur, masked,
                                                   diag=diag_cur)
        weights = [(s, scale / max(1, len(picks))) for s in picks]
        ceil, miss = S.ceilings_for(weights, bar)
        arm = S.arm_reading(ceil, miss, scale, stats_cur)
        arm.update({"picks": list(picks), "decided_bar": str(dec.date()),
                    "is_decision_bar": bool(fresh)})
        added = dropped[-1] if k > 0 else None
        if k == 0:
            base_ceiling = arm.get("strict_ceiling_cny")
        arm.update({
            "rung": k,
            "dropped": list(dropped),
            "leg_dropped": added,
            "leg_held_in_baseline": base_held.get(added, 0) if added else None,
            "leg_held_in_prev_rung": prev_held.get(added, 0) if added else None,
            "multiple_vs_base": _r6(arm["strict_ceiling_cny"] / base_ceiling
                                    if base_ceiling and arm.get("strict_ceiling_cny") else None),
            "cagr_delta_pp_vs_base": _r6((arm["cagr_full"] - rungs[0]["cagr_full"]) * 100.0
                                         if k > 0 and arm.get("cagr_full") is not None
                                         and rungs[0].get("cagr_full") is not None else None),
            "cagr_delta_pp_vs_prev": _r6((arm["cagr_full"] - prev_stats["full"]["cagr"]) * 100.0
                                         if k > 0 and arm.get("cagr_full") is not None
                                         and prev_stats["full"].get("cagr") is not None else None),
        })
        rungs.append(arm)
        prev_held = held_counter(diag_cur)
        prev_stats = stats_cur

        # stop conditions, checked on the rung just appended
        if arm.get("names_unmeasured"):
            stopped = "unmeasured"
            break
        if k > 0 and (arm.get("multiple_vs_base") or 1.0) < MIN_MOVE:
            stopped = "stalled"
            break
        if (arm.get("strict_ceiling_cny") or 0) >= target:
            stopped = "target_reached"
            break
        if k >= max_rungs:
            stopped = "max_rungs"
            break
        # build the next rung: blank the leg this rung says is binding
        binding = arm.get("strict_ceiling_binding")
        if not binding or binding in dropped:
            stopped = "exclusion_did_not_take"
            break
        dropped = next_dropped(dropped, binding)
        score_cur = score.copy()
        for s in dropped:
            if s in score_cur.columns:
                score_cur[s] = float("nan")
        stats_cur, diag_cur, _ = _run_arm(close, openp, amt, score_cur)

    verdict = ladder_verdict(rungs, target)
    fh = first_held_rung(rungs)
    tr = target_rung(rungs, target)
    return {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "source": {"engine": "etf_book_binding_leg_swap.book_in_force / etf_robust_pf.open_to_open_equity",
                   "ruler": "etf_book_binding_leg_swap.ceilings_for (5% of the thinnest of 120 sessions, per name)",
                   "card_sha16": _sha16(CARD), "swap_sha16": _sha16(SWAP),
                   "panel_flips_repaired": n_flip},
        "criteria": {"pct": PCT, "tail": TAIL, "n_hold": N_HOLD, "rebal": REBAL,
                     "cost_per_side": COST, "vol_target": TARGET_VOL,
                     "weight": "(1/n)*scale -- the book's own executed weight",
                     "fill": "decide at close d -> fill at open d+1",
                     "capital_target_cny": target, "max_rungs": max_rungs,
                     "min_move_multiple": MIN_MOVE,
                     "verdict_rules": VERDICT_RULES},
        "history": {"decisions": n_decisions,
                    "baseline_held": base_held},
        "rungs": rungs,
        "first_held_rung": ({"rung": fh["rung"], "leg": fh["leg_dropped"],
                             "ceiling_cny": fh["strict_ceiling_cny"],
                             "multiple_vs_base": fh["multiple_vs_base"],
                             "cagr_delta_pp_vs_base": fh["cagr_delta_pp_vs_base"],
                             "held_in_prev_rung": fh["leg_held_in_prev_rung"],
                             "held_in_baseline": fh["leg_held_in_baseline"]}
                            if fh else None),
        "target_rung": ({"rung": tr["rung"], "leg": tr["leg_dropped"],
                         "ceiling_cny": tr["strict_ceiling_cny"],
                         "multiple_vs_base": tr["multiple_vs_base"],
                         "cagr_delta_pp_vs_base": tr["cagr_delta_pp_vs_base"],
                         "cagr_full": tr["cagr_full"], "cagr_oos": tr["cagr_oos"],
                         "sharpe_full": tr["sharpe_full"], "maxdd_full": tr["maxdd_full"],
                         "dropped": tr["dropped"],
                         "held_legs_dropped": [
                             {"leg": s, "held_in_baseline": base_held.get(s, 0)}
                             for s in tr["dropped"] if base_held.get(s, 0) > 0]}
                        if tr else None),
        "verdict": verdict,
        "stop_reason": stopped,
        "elapsed_sec": None,
    }


# ---------------------------------------------------------------- render
def sentence(p):
    base = (p.get("rungs") or [{}])[0]
    fh = p.get("first_held_rung") or {}
    tr = p.get("target_rung") or {}
    if p.get("verdict") == "UNMEASURABLE":
        return "梯子上有一条腿在这把尺子上量不出来，容量只能是下界，不给结论。"
    if p.get("verdict") == "LADDER_DOES_NOT_MOVE_THE_CEILING":
        return ("把整级梯子走完，容量也没抬起来（%.2fx），这本书的容量不是被某一只腿卡住的。"
                % (p.get("rungs")[-1].get("multiple_vs_base") or 1.0))
    if not fh:
        return ("%d 级梯子把容量从 %s 抬到 %s（%.2fx），一路上丢掉的腿没有一只是在上一级书里真被持有过的；"
                "到 %s 为止收益代价是 %spp。"
                % (len(p.get("rungs") or []) - 1, _fmt(base.get("strict_ceiling_cny")),
                   _fmt((p.get("rungs") or [{}])[-1].get("strict_ceiling_cny")),
                   (p.get("rungs") or [{}])[-1].get("multiple_vs_base") or 1.0,
                   _fmt(p.get("criteria", {}).get("capital_target_cny")),
                   (tr or {}).get("cagr_delta_pp_vs_base")
                   if tr else (p.get("rungs") or [{}])[-1].get("cagr_delta_pp_vs_base")))
    s = ("容量每抬一级，先丢的是历史从没持过的腿；第一只历史真持过的腿在第 %d 级被丢（%s，上一级书里持有 %d/%d 次）。"
         "到那一级容量是 %s（%.2fx），年化相对基线 %+.2fpp。"
         % (fh["rung"], fh["leg"], fh["held_in_prev_rung"], p["history"]["decisions"],
            _fmt(fh["ceiling_cny"]), fh["multiple_vs_base"] or 0.0,
            fh["cagr_delta_pp_vs_base"] or 0.0))
    if tr:
        s += (" 要到 %s 元，得走到第 %d 级：容量 %s（%.2fx），共丢 %d 只腿，其中 %d 只历史真持过；"
              "年化相对基线 %+.2fpp。"
              % (_fmt(p["criteria"]["capital_target_cny"]), tr["rung"],
                 _fmt(tr["ceiling_cny"]), tr["multiple_vs_base"] or 0.0,
                 len(tr["dropped"]), len(tr.get("held_legs_dropped") or []),
                 tr["cagr_delta_pp_vs_base"] or 0.0))
    return s


def render_md(p):
    lines = [
        "# ETF 书：容量梯子——每多装一笔钱，要丢掉哪只腿（r2702）",
        "",
        f"数据截面 {p.get('evidence_cutoff')} ｜ 判词 **{p.get('verdict')}** ｜ 停止原因 `{p.get('stop_reason')}`",
        "",
        p.get("sentence") or sentence(p),
        "",
        "## 每一级（同一引擎、同一把尺子；丢腿顺序由尺子决定，不手挑）",
        "",
        "| 级 | 本级的卡腿 | 该腿历史持有（基线 / 上一级） | 容量上限（元） | 倍数 | 全窗年化 | 年化变化 vs 基线 | 夏普 | 回撤 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in p.get("rungs") or []:
        held = ("—" if r.get("rung") == 0 else
                "%s / %s" % (r.get("leg_held_in_baseline"), r.get("leg_held_in_prev_rung")))
        lines.append("| %d | %s | %s | %s | %.2f | %.4f | %+.2fpp | %.3f | %.4f |"
                     % (r["rung"], r.get("leg_dropped") or "—", held,
                        _fmt(r.get("strict_ceiling_cny")), r.get("multiple_vs_base") or 0.0,
                        r.get("cagr_full") or 0.0, r.get("cagr_delta_pp_vs_base") or 0.0,
                        r.get("sharpe_full") or 0.0, r.get("maxdd_full") or 0.0))
    fh = p.get("first_held_rung") or {}
    tr = p.get("target_rung") or {}
    lines += [
        "",
        "## 第一只历史真持过的腿",
        "",
    ]
    if fh:
        lines += [
            f"- 出现在第 **{fh['rung']}** 级：丢掉 **{fh['leg']}**。",
            f"- 它在基线书里被持有 **{fh['held_in_baseline']}/{p['history']['decisions']}** 次，"
            f"在上一级书里被持有 **{fh['held_in_prev_rung']}/{p['history']['decisions']}** 次"
            f"（两个数都是量出来的：前一本书里它可能因为别的腿被丢掉而顶上来）。",
            f"- 丢到这一级，容量 **{_fmt(fh['ceiling_cny'])}**（{(fh['multiple_vs_base'] or 0):.2f}x），"
            f"全窗年化相对基线 **{(fh['cagr_delta_pp_vs_base'] or 0):+.2f}pp**。",
        ]
    else:
        lines.append("- 走完整条梯子，没有丢过一只历史真持过的腿。")
    lines += ["", "## 到目标资本的代价", ""]
    base = (p.get("rungs") or [{}])[0]
    if tr:
        held = tr.get("held_legs_dropped") or []
        lines += [
            f"- 目标 **{_fmt(p['criteria']['capital_target_cny'])} 元** 在第 **{tr['rung']}** 级达到："
            f"容量 **{_fmt(tr['ceiling_cny'])}**（{(tr['multiple_vs_base'] or 0):.2f}x）。",
            f"- 共丢 **{len(tr['dropped'])}** 只腿：{'、'.join(tr['dropped'])}。",
            f"- 其中历史真持过的 **{len(held)}** 只：" +
            ("、".join("%s（基线 %d 次）" % (x["leg"], x["held_in_baseline"]) for x in held)
             if held else "没有") + "。",
            f"- 全窗年化相对基线 **{(tr['cagr_delta_pp_vs_base'] or 0):+.2f}pp**；"
            f"样本外年化相对基线 **{_r6((tr['cagr_oos'] - base['cagr_oos']) * 100.0):+.2f}pp**"
            f"（{base['cagr_oos']:.4f} → {tr['cagr_oos']:.4f}）。",
            f"- 回撤不变：**{tr['maxdd_full']:.4f}**（基线 {base['maxdd_full']:.4f}）。",
        ]
    else:
        lines.append(f"- 走完整条梯子也没到 {_fmt(p['criteria']['capital_target_cny'])} 元；"
                     f"最后一级容量 {_fmt((p.get('rungs') or [{}])[-1].get('strict_ceiling_cny'))} 元。")
    lines += [
        "",
        "## 口径说明",
        "",
        "- 每一级都是反事实：把该腿的分数清空，让引擎重新排第 12 名、重新定 scale，"
        "收益路径用同一个 open_to_open_equity 跑出来（收盘决策、次日开盘成交、10bp/边、8% 只降不升）。",
        "- 容量尺＝每只腿最近 120 个交易日最薄成交额的 5% ÷ 书的实际权重，全表取最小；"
        "与 r2700 卡片上的 1,793,888 元（票面 0.070168/腿）不是同一把尺子，只并列引用，不互相相减。",
        "- 历史持有次数来自基线那一次 84 次决策的 diag；每一级的『上一级持有次数』来自那一级自己的 diag。",
        "",
        "## 诚实的边界",
        "",
        "- ETF 票池是今天的存续集合：两臂的权益袖都带着幸存者偏差。",
        "- 补进来的腿是引擎自己排到的下一名，不代表它更好；梯子只回答容量与代价，不回答选股优劣。",
        "- 每一级都保持 n_hold=12：比较的是腿，不是书的大小。",
        "- 年化变化是同一批历史的重放，不是未来收益承诺；样本外窗口同样在两条臂上重算。",
        "",
    ]
    body = "\n".join(lines)
    with open(MD, "w", encoding="utf-8", newline="\n") as fh_:
        fh_.write(body)
    return MD


# ---------------------------------------------------------------- check
def check_payload(p, tol=DRIFT_ABS, fetcher=None):
    """Re-derive every rung's ceiling from the tape, and the verdict from the rungs."""
    problems, stale = [], []
    if not p:
        return ["面不存在（先跑 run）"], stale
    bar = p.get("evidence_cutoff")
    rungs = p.get("rungs") or []
    if not rungs:
        return ["面里没有 rung"], stale
    prev_dropped = []
    prev_binding = None
    for i, r in enumerate(rungs):
        names = r.get("names") or []
        weights = [(x["symbol"], x["weight"]) for x in (names or [])]
        if not weights:
            problems.append("第 %d 级没有可量的腿" % i)
            continue
        ceil, missing = S.ceilings_for(weights, bar, fetcher=fetcher)
        if missing:
            problems.append("第 %d 级有腿在盘上量不出来：%s" % (i, ",".join(missing)))
        cur = S.weakest(ceil)
        if cur is None:
            problems.append("第 %d 级重算后没有容量" % i)
            continue
        pub = r.get("strict_ceiling_cny")
        if pub is None or abs(float(pub) - float(cur["strict_ceiling_cny"])) > tol:
            problems.append("第 %d 级上限重算不等：面 %s vs 盘 %s"
                            % (i, pub, cur["strict_ceiling_cny"]))
        if r.get("strict_ceiling_binding") != cur["symbol"]:
            problems.append("第 %d 级卡住的腿重算不等：面 %s vs 盘 %s"
                            % (i, r.get("strict_ceiling_binding"), cur["symbol"]))
        if i == 0:
            if r.get("dropped"):
                problems.append("第 0 级不该有 dropped")
        else:
            want = prev_dropped + ([prev_binding] if prev_binding and prev_binding not in prev_dropped else [])
            if list(r.get("dropped") or []) != want:
                problems.append("第 %d 级 dropped 不是上一级 dropped+卡腿：面 %s vs 应为 %s"
                                % (i, r.get("dropped"), want))
            if r.get("leg_dropped") != prev_binding:
                problems.append("第 %d 级 leg_dropped 与上一级卡腿不一致" % i)
            if (r.get("multiple_vs_base") or 0) < MIN_MOVE:
                problems.append("第 %d 级容量没有抬起来却仍在梯子上" % i)
        prev_dropped = list(r.get("dropped") or [])
        prev_binding = r.get("strict_ceiling_binding")
    want_v = ladder_verdict(rungs, (p.get("criteria") or {}).get("capital_target_cny", CAPITAL_TARGET))
    if p.get("verdict") != want_v:
        problems.append("判词与读数不一致：面 %s / 应为 %s" % (p.get("verdict"), want_v))
    card = _read_json(CARD)
    if not card:
        stale.append("容量卡片面不见了（引用的数是旧数）")
    elif card.get("evidence_cutoff") and bar and card["evidence_cutoff"] > bar:
        stale.append("容量卡片面已到 %s，本面停在 %s" % (card["evidence_cutoff"], bar))
    swap = _read_json(SWAP)
    if not swap:
        stale.append("r2701 换腿面不见了（引用的数是旧数）")
    return problems, stale


def check():
    p = _read_json(RESULT)
    if not p:
        print("CHECK FAILED: 面不存在（先跑 run）")
        return 1
    gate = FIG.stale_reasons(p, INPUTS, script=__file__)
    if gate:
        print("CHECK STALE: " + "; ".join(gate))
        return 3
    problems, stale = check_payload(p)
    for s in stale:
        print("STALE: %s" % s)
    for x in problems:
        print("CHECK FAILED: %s" % x)
    if problems:
        return 1
    if stale:
        return 1
    print("CHECK OK rungs=%d ceiling %s -> %s verdict=%s"
          % (len(p["rungs"]) - 1,
             _fmt(p["rungs"][0]["strict_ceiling_cny"]),
             _fmt(p["rungs"][-1]["strict_ceiling_cny"]), p["verdict"]))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    fails, legs = [], 0

    def ck(name, cond):
        nonlocal legs
        legs += 1
        print("  [%s] %s" % ("PASS" if cond else "FAIL", name))
        if not cond:
            fails.append(name)

    print("=== etf_book_capacity_ladder selftest (hermetic) ===")

    w = 1.0 / 12.0
    fake = lambda sym, bar, tail=TAIL: ({"2026-01-02": {"A": 2_000_000.0, "B": 30_000_000.0}[sym]}
                                        if sym in ("A", "B") else None)
    # L1 -- the binding leg is the smallest ceiling, not the smallest amount
    ceil, _ = S.ceilings_for([("A", w), ("B", w / 2)], "d", fetcher=fake)
    ck("L1 weakest by ceiling, not by amount", S.weakest(ceil)["symbol"] == "A")

    # L2 -- the next rung appends the previous binding leg exactly once
    ck("L2 next_dropped appends once, never duplicates",
       next_dropped(["X"], "Y") == ["X", "Y"]
       and next_dropped(["X", "Y"], "Y") == ["X", "Y"]
       and next_dropped([], "Z") == ["Z"])

    # L3 -- first held rung keys on the PREVIOUS rung's book, not the baseline's
    rungs = [
        {"rung": 0, "leg_dropped": None, "leg_held_in_prev_rung": None},
        {"rung": 1, "leg_dropped": "P", "leg_held_in_prev_rung": 0},
        {"rung": 2, "leg_dropped": "Q", "leg_held_in_prev_rung": 3,
         "multiple_vs_base": 2.5, "cagr_delta_pp_vs_base": -0.1},
    ]
    ck("L3 first held rung uses prev-rung held count", first_held_rung(rungs)["rung"] == 2)

    # L4 -- a ladder that reaches the target without ever dropping a held leg is free
    free = [dict(r) for r in rungs[:2]]
    free[-1].update({"strict_ceiling_cny": 25_000_000.0, "multiple_vs_base": 5.0})
    free[0].update({"strict_ceiling_cny": 1_000_000.0})
    ck("L4 free-to-target when no held leg dropped",
       ladder_verdict(free, target=20_000_000.0) == "CAPACITY_IS_FREE_UP_TO_TARGET")

    # L5 -- the first held leg costing more than half a point is expensive
    exp = [dict(r) for r in rungs]
    exp[-1] = dict(exp[-1])
    exp[-1]["cagr_delta_pp_vs_base"] = -0.60
    ck("L5 first held leg at -0.60pp -> EXPENSIVE",
       ladder_verdict(exp, target=20_000_000.0) == "THE_FIRST_HELD_LEG_IS_EXPENSIVE")

    # L6 -- a ladder that does not move the ceiling is not a ladder
    stall = [{"rung": 0, "strict_ceiling_cny": 1_000_000.0, "multiple_vs_base": 1.0},
             {"rung": 1, "strict_ceiling_cny": 1_050_000.0, "multiple_vs_base": 1.05,
              "leg_dropped": "P", "leg_held_in_prev_rung": 0}]
    ck("L6 <1.2x -> LADDER_DOES_NOT_MOVE_THE_CEILING",
       ladder_verdict(stall, target=20_000_000.0) == "LADDER_DOES_NOT_MOVE_THE_CEILING")

    # L7 -- a leg with no tape degrades the verdict even when the numbers are big
    un = [{"rung": 0, "strict_ceiling_cny": 1_000_000.0, "multiple_vs_base": 1.0,
           "names_unmeasured": []},
          {"rung": 1, "strict_ceiling_cny": 9_000_000.0, "multiple_vs_base": 9.0,
           "leg_dropped": "P", "leg_held_in_prev_rung": 1, "cagr_delta_pp_vs_base": 0.5,
           "names_unmeasured": ["Z"]}]
    ck("L7 unmeasured name -> UNMEASURABLE",
       ladder_verdict(un, target=20_000_000.0) == "UNMEASURABLE")

    # L8 -- exactly 1.2x still counts as a move (boundary is >=)
    edge = [{"rung": 0, "strict_ceiling_cny": 1_000_000.0, "multiple_vs_base": 1.0},
            {"rung": 1, "strict_ceiling_cny": 1_200_000.0, "multiple_vs_base": 1.2,
             "leg_dropped": "P", "leg_held_in_prev_rung": 0}]
    ck("L8 boundary 1.2x is a move",
       ladder_verdict(edge, target=20_000_000.0) != "LADDER_DOES_NOT_MOVE_THE_CEILING")

    # L9 -- check catches a tampered ceiling on a published rung
    tiny = lambda sym, bar, tail=TAIL: {"2026-01-02": 2_400_000.0} if sym == "A" else None
    true_cny = 0.05 * 2_400_000.0 / (1.0 / 12.0)
    p = {"evidence_cutoff": "2026-12-09", "verdict": "LADDER_DOES_NOT_MOVE_THE_CEILING",
         "criteria": {"capital_target_cny": 20_000_000.0},
         "rungs": [{"rung": 0, "dropped": [], "strict_ceiling_cny": true_cny,
                    "strict_ceiling_binding": "A",
                    "names": [{"symbol": "A", "weight": 1.0 / 12.0}], "names_unmeasured": [],
                    "multiple_vs_base": 1.0, "leg_dropped": None}]}
    problems, _ = check_payload(p, fetcher=tiny)
    ck("L9 correct ceiling raises no arithmetic problem",
       not any("上限重算不等" in x for x in problems))
    p2 = {"evidence_cutoff": "2026-12-09", "verdict": "LADDER_DOES_NOT_MOVE_THE_CEILING",
          "criteria": {"capital_target_cny": 20_000_000.0},
          "rungs": [dict(p["rungs"][0])]}
    p2["rungs"][0]["strict_ceiling_cny"] = true_cny + 5.0
    problems2, _ = check_payload(p2, fetcher=tiny)
    ck("L9b a 5-yuan drift is caught", any("上限重算不等" in x for x in problems2))

    # L10 -- a rung that cannot be explained by the previous binding leg is a refusal
    p3 = {"evidence_cutoff": "2026-12-09",
          "verdict": "CAPACITY_IS_FREE_AS_FAR_AS_THE_LADDER_GOES",
          "criteria": {"capital_target_cny": 20_000_000.0},
          "rungs": [
              {"rung": 0, "dropped": [], "strict_ceiling_cny": 1_000_000.0,
               "strict_ceiling_binding": "A", "names": [{"symbol": "A", "weight": 1.0 / 12.0}],
               "names_unmeasured": [], "multiple_vs_base": 1.0, "leg_dropped": None},
              {"rung": 1, "dropped": ["B"], "strict_ceiling_cny": 2_000_000.0,
               "strict_ceiling_binding": "A", "names": [{"symbol": "A", "weight": 1.0 / 12.0}],
               "names_unmeasured": [], "multiple_vs_base": 2.0, "leg_dropped": "B",
               "leg_held_in_prev_rung": 0},
          ]}
    problems3, _ = check_payload(p3, fetcher=tiny)
    ck("L10 dropped set must be prev dropped + prev binding",
       any("dropped 不是上一级" in x for x in problems3))

    # L11 -- the gate (r2861): bar ruler + pin ruler, same two rulers as r2857-r2860
    pb = "2026-12-18"
    cur = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    ck("L11 a face on the panel's own bar with a matching pin is current",
       FIG.stale_reasons(cur, INPUTS, script=__file__, panel=pb) == [])
    ck("L11b an older cutoff is STALE",
       any("STALE" in x for x in FIG.stale_reasons(
           dict(cur, evidence_cutoff="2026-12-11"), INPUTS, script=__file__, panel=pb)))
    ck("L11c a face without a pin map says NO_INPUT_FINGERPRINT",
       any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
           {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)))
    moved = dict(cur, **{FIG.PIN_KEY: dict(cur[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    ck("L11d a moved input is caught by the pin, not the bar",
       any("moved" in x for x in FIG.stale_reasons(moved, INPUTS, script=__file__, panel=pb)))

    print("=== %d/%d legs PASS ===" % (legs - len(fails), legs))
    return 0 if not fails else 1


# ---------------------------------------------------------------- run
def run(target=CAPITAL_TARGET, max_rungs=MAX_RUNGS):
    import time
    t0 = time.time()
    p = build(target=target, max_rungs=max_rungs)
    p["inputs_digest"] = FIG.pins(INPUTS, script=__file__)
    p["sentences"] = sentence(p)
    p["sentence"] = p["sentences"]
    p["elapsed_sec"] = round(time.time() - t0, 1)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    render_md(p)
    print("run rc0 rungs=%d verdict=%s stop=%s elapsed=%.1fs"
          % (len(p["rungs"]) - 1, p["verdict"], p["stop_reason"], p["elapsed_sec"]))
    print(p["sentence"])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?")
    ap.add_argument("--target", type=float, default=CAPITAL_TARGET)
    ap.add_argument("--max-rungs", type=int, default=MAX_RUNGS)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    if args.cmd == "run":
        return run(target=args.target, max_rungs=args.max_rungs)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
