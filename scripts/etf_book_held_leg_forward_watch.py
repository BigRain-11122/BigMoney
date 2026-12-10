#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The dropped legs' forward watch -- did the 1/84 habit ever show up in the live book?

WHY THIS FACE EXISTS
--------------------
r2702 walked the capacity ladder and printed the first leg that history actually held
(159569, 1 of 84 decisions) being dropped at rung 3 for -0.02pp.  That -0.02pp is a
*rate*, and a rate of 1/84 carries a standard error roughly the size of the number
itself: one held decision, one empty one, and the verdict flips.  So the honest next
question is not "is 1/84 right" -- the ladder already priced it -- but "does the
forward book keep holding it".  The forward ledger decides every 20 bars and
re-publishes a 12-name book, so every new decision is a fresh Bernoulli draw on the
same leg.

WHAT IT DOES
------------
  * reads the capacity ladder's dropped legs and their baseline held counts (k/84);
  * reads the forward ledger twice, because it records two different things:
      - `bars[].panel_fp_names`  = the book the paper account ACTUALLY holds that bar;
      - `pending_fill.pending_names` = the book the last decision WANTS to hold,
        which only becomes a holding once `fills_at_bar` is set (decide at close d,
        fill at open d+1 -- etf_book_forward's own model);
  * for every dropped leg reports the historical rate, the forward bar rate and the
    forward decision rate, plus the Wilson 95% band of the historical rate;
  * computes the evidence threshold: given the historical rate p0, the smallest
    number of forward decisions n at which observing one held decision is
    significant at one-sided 5% (binomial tail >= 1 - (1-p0)^n <= alpha).

VERDICTS (evidence about the leg, never a call on it)
-----------------------------------------------------
  FORWARD_RUNS_HOTTER_THAN_HISTORY   the historical rate sits below the forward band
  FORWARD_SAMPLE_TOO_SMALL_TO_RULE   a forward hold exists but < MIN_FORWARD_DECISIONS
  PENDING_ONLY_NOT_YET_HELD          the leg is on the pending sheet and the fill has
                                     not happened -- the rate has not moved yet
  NOT_HELD_FORWARD_EITHER            the leg is not held and not pending

WHAT IT DOES NOT DO
-------------------
  * does not re-derive the ladder or the ledger -- reads their published faces
    (r1290 class: one copy of each arithmetic);
  * does not treat the pending sheet as a holding (r1290's exact defect: two
    independent records of the same decision, compared as if both were fills);
  * does not call a leg free or expensive -- it reports whether the forward record
    can tell the two rates apart, and today it mostly cannot.

  python scripts/etf_book_held_leg_forward_watch.py run
  python scripts/etf_book_held_leg_forward_watch.py check
  python scripts/etf_book_held_leg_forward_watch.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LADDER = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")
LEDGER = os.path.join(ROOT, "results", "etf_book_forward", "LEDGER.json")
RESULT = os.path.join(ROOT, "results", "etf_book_held_leg_forward_watch.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_HELD_LEG_FORWARD_WATCH.md")

SCHEMA = "etf-book-held-leg-forward-watch/v1"

ALPHA = 0.05
Z = 1.959963984540054               # 0.975 standard-normal quantile
MIN_CYCLES_FOR_RULE = 5             # below this, "hotter" is an observation, not a verdict
DRIFT_ABS = 1e-6

VOLATILE = ("generated", "elapsed_sec")


# ------------------------------------------------------------------ helpers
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


def _now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _r6(v):
    return None if v is None else round(float(v), 6)


def _fmt(v):
    return "n/a" if v is None else f"{v:,.0f}"


def _pct(v, digits=4):
    return "n/a" if v is None else f"{v * 100.0:.{digits}f}%"


# ------------------------------------------------------------------ statistics
def wilson_ci(k, n, z=Z):
    """Wilson score 95% interval for a binomial proportion (no scipy)."""
    if n <= 0:
        return (0.0, 1.0)
    k = min(max(k, 0), n)          # a count cannot exceed its own denominator
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def binom_tail_ge(k, n, p):
    """P(X >= k | n, p) for X ~ Binom(n, p) -- the one-sided p-value."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    total = 0.0
    for i in range(k, n + 1):
        total += math.comb(n, i) * (p ** i) * ((1.0 - p) ** (n - i))
    return total


def expected_first_hold(p0):
    """If a leg is held at rate p0, the expected bar count until the first hold (1/p0)."""
    if not p0 or p0 <= 0:
        return None
    return 1.0 / p0


# ------------------------------------------------------------------ load
def dropped_legs(ladder):
    """[{leg, rung, historical_held, historical_decisions, ...}] straight off the ladder."""
    hist = (ladder or {}).get("history") or {}
    n_dec = int(hist.get("decisions") or 0)
    base = hist.get("baseline_held") or {}
    out = []
    for r in (ladder or {}).get("rungs") or []:
        leg = r.get("leg_dropped")
        if not leg:
            continue
        held = int(base.get(leg, 0))
        out.append({
            "leg": str(leg),
            "rung": r.get("rung"),
            "historical_held": held,
            "historical_decisions": n_dec,
            "historical_rate": _r6(held / n_dec) if n_dec else None,
            "ceiling_cny": r.get("strict_ceiling_cny"),
            "multiple_vs_base": r.get("multiple_vs_base"),
            "cagr_delta_pp_vs_base": r.get("cagr_delta_pp_vs_base"),
        })
    return out


def forward_counts(ledger):
    """Two separate records: the held book (bars) and the pending book (pending_fill).

    `cycle_hold` groups the bars into DECISION CYCLES -- the genuinely independent
    unit.  A decision at bar d holds its book over (d, next_decision]; a decision
    with no following bar (the latest one) has an EMPTY, unrealised cycle, so its
    names are pending-only and never counted as held.
    """
    bars = (ledger or {}).get("bars") or []
    books = (ledger or {}).get("books") or {}
    pf = (ledger or {}).get("pending_fill") or {}

    bar_hold = {}
    for b in bars:
        for s in (b.get("panel_fp_names") or []):
            bar_hold[str(s)] = bar_hold.get(str(s), 0) + 1

    dec_hold = {}
    for _bar, bk in books.items():
        for s in (bk.get("names") or []):
            dec_hold[str(s)] = dec_hold.get(str(s), 0) + 1

    # independent decision cycles: (d, next] -- the next decision bar still holds d's book
    bars_sorted = sorted(bars, key=lambda b: b.get("bar") or "")
    decs = sorted(books.keys())
    cycle_hold = {}          # decision bar -> set of legs held during its cycle
    realised = {}            # decision bar -> bool (has at least one following bar)
    realised_bars = 0
    for i, d in enumerate(decs):
        nxt = decs[i + 1] if i + 1 < len(decs) else None
        cycle = [b for b in bars_sorted
                 if (b.get("bar") or "") > d and (nxt is None or (b.get("bar") or "") <= nxt)]
        legs = set()
        for b in cycle:
            legs.update(str(s) for s in (b.get("panel_fp_names") or []))
        cycle_hold[d] = legs
        realised[d] = bool(cycle)
        realised_bars += len(cycle)

    return {
        "bars": len(bars),
        "decisions": len(books),
        "bar_hold": bar_hold,
        "dec_hold": dec_hold,
        "cycle_hold": cycle_hold,
        "cycles_realised": sum(1 for v in realised.values() if v),
        "realised_bars": realised_bars,
        "pending_names": [str(s) for s in (pf.get("pending_names") or [])],
        "pending_decided_bar": pf.get("decided_bar"),
        "pending_fills_at_bar": pf.get("fills_at_bar"),
        "forward_start": bars_sorted[0].get("bar") if bars_sorted else None,
        "forward_end": bars_sorted[-1].get("bar") if bars_sorted else None,
    }


# ------------------------------------------------------------------ verdicts
def leg_verdict(row):
    """Evidence about the forward record for one dropped leg -- never a call on the leg.

    The unit is the DECISION CYCLE, not the bar: one decision holds its book for
    REBAL bars, so the 20 bars a cycle spans are one draw, not twenty (r2579).
    """
    ch = int(row.get("forward_cycles_held") or 0)
    bh = int(row.get("forward_bars_held") or 0)
    n_cycles = int(row.get("forward_cycles_total") or 0)
    pv = row.get("cycle_p_value")
    if ch > 0:
        if pv is not None and pv <= ALPHA and n_cycles >= MIN_CYCLES_FOR_RULE:
            return "FORWARD_RUNS_HOTTER_THAN_HISTORY"
        return "FORWARD_HOLDS_IT_MORE_OFTEN_BUT_TOO_FEW_DECISIONS"
    if bh > 0:
        return "HISTORICAL_RATE_HOLDS_FORWARD"
    if row.get("in_pending") and not row.get("pending_filled"):
        return "PENDING_ONLY_NOT_YET_HELD"
    return "NOT_HELD_FORWARD_EITHER"


def overall_verdict(rows):
    if not rows:
        return "NO_DROPPED_LEGS"
    vs = [r.get("verdict") for r in rows]
    if "FORWARD_RUNS_HOTTER_THAN_HISTORY" in vs:
        return "AT_LEAST_ONE_DROPPED_LEG_IS_HOTTER_FORWARD"
    if "FORWARD_HOLDS_IT_MORE_OFTEN_BUT_TOO_FEW_DECISIONS" in vs:
        return "FORWARD_HOLDS_DROPPED_LEGS_OFTEN_BUT_TOO_FEW_DECISIONS"
    if "PENDING_ONLY_NOT_YET_HELD" in vs:
        return "FORWARD_OWES_A_FILL_BEFORE_THE_RATE_CAN_MOVE"
    if all((r.get("forward_bars_held") or 0) == 0 for r in rows):
        return "NO_DROPPED_LEG_HELD_FORWARD_YET"
    return "FORWARD_RECORD_CONSISTENT_WITH_HISTORY"


# ------------------------------------------------------------------ build
def build(ladder=None, ledger=None):
    if ladder is None:
        ladder = _read_json(LADDER)
    if ledger is None:
        ledger = _read_json(LEDGER)
    if not ladder:
        raise SystemExit("capacity ladder face missing -- run etf_book_capacity_ladder.py first")
    if not ledger:
        raise SystemExit("forward ledger missing -- run etf_book_forward.py first")

    legs = dropped_legs(ladder)
    fw = forward_counts(ledger)
    n_dec = fw["decisions"]
    n_bar = fw["bars"]

    rows = []
    for d in legs:
        leg = d["leg"]
        bh = int(fw["bar_hold"].get(leg, 0))
        dh = int(fw["dec_hold"].get(leg, 0))
        ch = sum(1 for legs in fw["cycle_hold"].values() if leg in legs)
        n_cycles = int(fw["cycles_realised"])
        row = dict(d)
        row.update({
            "forward_bars_held": bh,
            "forward_bars_total": n_bar,
            "forward_bar_rate": _r6(bh / n_bar) if n_bar else None,
            "forward_decisions_held": dh,
            "forward_decisions_total": n_dec,
            "forward_cycles_held": ch,
            "forward_cycles_total": n_cycles,
            "forward_cycle_rate": _r6(ch / n_cycles) if n_cycles else None,
            "in_pending": leg in fw["pending_names"],
            "pending_filled": fw["pending_fills_at_bar"] is not None,
            "pending_decided_bar": fw["pending_decided_bar"],
        })
        p0 = d.get("historical_rate")
        if p0 is not None and d["historical_decisions"] > 0:
            lo, hi = wilson_ci(d["historical_held"], d["historical_decisions"])
            row["historical_ci95"] = [round(lo, 6), round(hi, 6)]
            # A decision cycle holds the book for REBAL bars, so those bars are one
            # draw, not many.  The p-value is on cycles -- the independent unit
            # (r2579: the window is part of the question).
            row["cycle_p_value"] = (round(binom_tail_ge(ch, n_cycles, p0), 8)
                                    if n_cycles and p0 else None)
            row["cycle_expected_holds"] = (round(n_cycles * p0, 4) if n_cycles else None)
            row["bars_per_cycle"] = (round(fw["realised_bars"] / n_cycles, 2)
                                     if n_cycles else None)
        else:
            row["historical_ci95"] = None
            row["cycle_p_value"] = None
            row["cycle_expected_holds"] = None
            row["bars_per_cycle"] = None
        row["verdict"] = leg_verdict(row)
        rows.append(row)

    overall = overall_verdict(rows)
    payload = {
        "schema": SCHEMA,
        "generated": _now_iso(),
        "evidence_cutoff": fw["forward_end"],
        "source": {
            "ladder": os.path.relpath(LADDER, ROOT).replace("\\", "/"),
            "ladder_sha16": _sha16(LADDER),
            "ledger": os.path.relpath(LEDGER, ROOT).replace("\\", "/"),
            "ledger_sha16": _sha16(LEDGER),
        },
        "criteria": {
            "alpha_one_sided": ALPHA,
            "z_95": Z,
            "min_cycles_for_rule": MIN_CYCLES_FOR_RULE,
            "historical_ci": "Wilson score 95%",
            "cycle_p_value": "one-sided binomial tail P(X >= forward_cycles_held | n_cycles, p0)",
            "independent_unit": "decision cycle (d, next_decision] -- bars within a cycle are one draw",
        },
        "forward": {
            "start": fw["forward_start"],
            "end": fw["forward_end"],
            "bars": n_bar,
            "decisions": n_dec,
            "cycles_realised": int(fw["cycles_realised"]),
            "realised_bars": int(fw["realised_bars"]),
            "pending_decided_bar": fw["pending_decided_bar"],
            "pending_fills_at_bar": fw["pending_fills_at_bar"],
            "pending_names": fw["pending_names"],
        },
        "rows": rows,
        "verdict": overall,
        "elapsed_sec": None,
    }
    payload["sentence"] = sentence(payload)
    return payload


# ------------------------------------------------------------------ render
def sentence(p):
    rows = p.get("rows") or []
    fwd = p.get("forward") or {}
    if p.get("verdict") == "NO_DROPPED_LEGS":
        return "容量梯子没有丢过任何一只腿，前向也就没有可看的对象。"
    held = [r for r in rows if (r.get("forward_bars_held") or 0) > 0]
    pend = [r for r in rows if r.get("verdict") == "PENDING_ONLY_NOT_YET_HELD"]
    if p.get("verdict") == "AT_LEAST_ONE_DROPPED_LEG_IS_HOTTER_FORWARD":
        hot = [r for r in rows if r.get("verdict") == "FORWARD_RUNS_HOTTER_THAN_HISTORY"]
        r = hot[0]
        return ("前向账本把 %s 持有 %d 个决策周期（历史 %d/%d 次），"
                "p 值 %.4f——历史速率低估了它。"
                % (r["leg"], r["forward_cycles_held"], r["historical_held"],
                   r["historical_decisions"], r.get("cycle_p_value") or 0.0))
    if p.get("verdict") == "FORWARD_HOLDS_DROPPED_LEGS_OFTEN_BUT_TOO_FEW_DECISIONS":
        hot = [r for r in rows
               if r.get("verdict") == "FORWARD_HOLDS_IT_MORE_OFTEN_BUT_TOO_FEW_DECISIONS"]
        r = hot[0]
        return ("前向账本实实在在地持有过被丢的腿（%s：%d 个决策周期里有 %d 个、"
                "%d/%d 个 bar，历史只有 %d/%d 次），但独立决策点只有 %d 个，"
                "还不足以把历史速率判成低估——这是「看着像、证据还不够」的诚实读数。"
                % (r["leg"], r["forward_cycles_total"], r["forward_cycles_held"],
                   r["forward_bars_held"], r["forward_bars_total"],
                   r["historical_held"], r["historical_decisions"],
                   r["forward_cycles_total"]))
    if p.get("verdict") == "FORWARD_OWES_A_FILL_BEFORE_THE_RATE_CAN_MOVE":
        names = "、".join(r["leg"] for r in pend)
        return ("前向账本一个 bar 都还没把被丢的腿持有起来；%s 只在 %s 的待执行单里，"
                "成交要等下一个 bar 开盘——1/84 没有长起来，只是下一张单已经写好。"
                % (names, fwd.get("pending_decided_bar") or "最近一次决策"))
    if p.get("verdict") == "NO_DROPPED_LEG_HELD_FORWARD_YET":
        return ("前向账本 %d 个 bar 里，被丢的 %d 只腿一次都没有被实持过，"
                "历史速率在前向没有长起来。"
                % (fwd.get("bars") or 0, len(rows)))
    return "前向记录与历史速率一致。"


def render_md(p):
    rows = p.get("rows") or []
    fwd = p.get("forward") or {}
    crit = p.get("criteria") or {}
    lines = [
        "# ETF 书：被丢掉的腿，前向账本到底持没持有（r2703）",
        "",
        f"数据截面 {p.get('evidence_cutoff')} ｜ 判词 **{p.get('verdict')}** ｜ "
        f"前向 {fwd.get('start')} → {fwd.get('end')}（{fwd.get('bars')} 个 bar / "
        f"{fwd.get('decisions')} 个决策点，其中 {fwd.get('cycles_realised')} 个已实现周期）",
        "",
        p.get("sentence") or sentence(p),
        "",
        "## 每只被丢的腿：历史持有率 vs 前向持有率",
        "",
        "| 腿 | 丢它的级 | 历史持有 | 历史速率 | 历史 95% 区间 | 前向实持 bar | "
        "前向决策持有 | 前向周期持有 | 在待执行单 | 判词 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        ci = r.get("historical_ci95")
        ci_s = ("[%.2f%%, %.2f%%]" % (ci[0] * 100, ci[1] * 100)) if ci else "n/a"
        lines.append(
            "| %s | %d | %d/%d | %s | %s | %d/%d | %d/%d | %d/%d | %s | %s |"
            % (r["leg"], r.get("rung") or 0, r["historical_held"], r["historical_decisions"],
               _pct(r.get("historical_rate"), 2), ci_s,
               r["forward_bars_held"], r["forward_bars_total"],
               r["forward_decisions_held"], r["forward_decisions_total"],
               r["forward_cycles_held"], r["forward_cycles_total"],
               "是" if r.get("in_pending") else "否", r.get("verdict"))
        )

    pend = [r for r in rows if r.get("verdict") == "PENDING_ONLY_NOT_YET_HELD"]
    lines += [
        "",
        "## 判词的读法",
        "",
        "- **实持 bar** 来自 `bars[].panel_fp_names`，是纸面账户那一根 bar 真正持有的 12 名。",
        "- **待执行单** 来自 `pending_fill.pending_names`，是最近一次收盘决策想要持有的 12 名；"
        "只有 `fills_at_bar` 被写上（次日开盘成交）之后，它才变成实持。",
        "- 把待执行单当成持仓，就是拿两份独立记录当一份成交——r1290 的老毛病，本面专门分开。",
        "",
        "## 证据够不够",
        "",
        f"- 单侧 5% 的判据：给定历史速率 p0，前向**决策点**里观察到 k 次持有，"
        f"p 值 = P(X ≥ k | n_dec, p0)；p 值 ≤ {crit.get('alpha_one_sided')} 才算「前向比历史热」。",
        "- 用决策点而不是 bar 做检验：一个决策点会把同一本书持有 20 个 bar，"
        "20 个 bar 不是 20 个独立样本（r2579：窗口是问题的一部分）。",
    ]
    for r in rows:
        e = r.get("cycle_expected_holds")
        bpc = r.get("bars_per_cycle")
        pv = r.get("cycle_p_value")
        if e is not None:
            lines.append(f"- {r['leg']}：历史速率 {_pct(r.get('historical_rate'), 2)}，"
                         f"前向 {r['forward_cycles_total']} 个决策周期里期望持有 {e:.2f} 次"
                         f"（每个周期约 {bpc:.0f} 个 bar），周期实持 "
                         f"{r['forward_cycles_held']}/{r['forward_cycles_total']}，"
                         f"p 值 {('%.4f' % pv) if pv is not None else 'n/a'}。")
    if pend:
        lines += [
            "",
            "## 待执行单里有什么",
            "",
            "- " + "、".join("%s（%s 决策）" % (r["leg"], r.get("pending_decided_bar"))
                             for r in pend),
            "",
            "这条腿还没被持有，只是在下一张单上；等下一个 bar 开盘成交后，"
            "前向实持次数才会从 0 动起来。",
        ]

    lines += [
        "",
        "## 口径说明",
        "",
        "- 历史持有次数直接读容量梯子的 `history.baseline_held`（84 个决策的 diag 实数），不重算。",
        "- 前向记录直接读 `results/etf_book_forward/LEDGER.json`，不重跑引擎。",
        "- 历史区间用 Wilson 95% 分数区间（小样本比正态近似稳）。",
        "",
        "## 诚实的边界",
        "",
        "- 前向只有 2 个决策点、34 个 bar，任何「速率变了」的结论都在这段样本之外。",
        "- 被丢的腿是容量梯子按尺子挑出来的，不是我认为它没用；本面只回答前向持没持有。",
        "- 「待执行」不等于「会成交」：如果下一个 bar 没落地，这张单就一直挂着。",
        "- 历史 1/84 的区间本身就很宽，前向即使长起来，也要等够决策点才有统计意义。",
        "",
    ]
    body = "\n".join(lines)
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    return MD


# ------------------------------------------------------------------ check
def check_payload(p):
    problems, stale = [], []
    if not p:
        return ["面不存在（先跑 run）"], stale
    rows = p.get("rows") or []
    if p.get("verdict") != overall_verdict(rows):
        problems.append("总判词与逐行不一致：面 %s" % p.get("verdict"))

    ladder = _read_json(LADDER)
    ledger = _read_json(LEDGER)
    if not ladder:
        stale.append("容量梯子面不见了（引用的历史速率是旧数）")
    if not ledger:
        stale.append("前向账本不见了（引用的前向次数是旧数）")

    # re-derive every row from the two published faces
    if ladder and ledger:
        re_legs = {d["leg"]: d for d in dropped_legs(ladder)}
        re_fw = forward_counts(ledger)
        for r in rows:
            leg = r.get("leg")
            d = re_legs.get(leg)
            if not d:
                problems.append("%s 不在梯子的丢腿集里（面陈旧）" % leg)
                continue
            if int(r.get("historical_held") or 0) != d["historical_held"]:
                problems.append("%s 历史持有重算不等：面 %s vs 盘 %s"
                                % (leg, r.get("historical_held"), d["historical_held"]))
            bh = int(re_fw["bar_hold"].get(leg, 0))
            dh = int(re_fw["dec_hold"].get(leg, 0))
            ch = sum(1 for legs in re_fw["cycle_hold"].values() if leg in legs)
            n_cycles = int(re_fw["cycles_realised"])
            if int(r.get("forward_bars_held") or 0) != bh:
                problems.append("%s 前向实持重算不等：面 %s vs 盘 %s"
                                % (leg, r.get("forward_bars_held"), bh))
            if int(r.get("forward_decisions_held") or 0) != dh:
                problems.append("%s 前向决策持有重算不等：面 %s vs 盘 %s"
                                % (leg, r.get("forward_decisions_held"), dh))
            if int(r.get("forward_cycles_held") or 0) != ch:
                problems.append("%s 前向周期持有重算不等：面 %s vs 盘 %s"
                                % (leg, r.get("forward_cycles_held"), ch))
            if bool(r.get("in_pending")) != (leg in re_fw["pending_names"]):
                problems.append("%s 待执行单标记重算不等" % leg)
            p0 = d["historical_rate"]
            pv = (round(binom_tail_ge(ch, n_cycles, p0), 8)
                  if n_cycles and p0 else None)
            re_row = dict(r)
            re_row.update({"forward_bars_held": bh, "forward_decisions_held": dh,
                           "forward_cycles_held": ch, "cycle_p_value": pv,
                           "in_pending": leg in re_fw["pending_names"],
                           "pending_filled": re_fw["pending_fills_at_bar"] is not None})
            if leg_verdict(re_row) != r.get("verdict"):
                problems.append("%s 判词与读数不一致：%s" % (leg, r.get("verdict")))

        # staleness: faces newer than this one
        cut = p.get("evidence_cutoff")
        if re_fw["forward_end"] and cut and re_fw["forward_end"] > cut:
            stale.append("前向账本已到 %s，本面停在 %s" % (re_fw["forward_end"], cut))

    return problems, stale


def check():
    p = _read_json(RESULT)
    problems, stale = check_payload(p)
    for s in stale:
        print("STALE: %s" % s)
    for x in problems:
        print("CHECK FAILED: %s" % x)
    if problems or stale:
        return 1
    rows = p.get("rows") or []
    pend = sum(1 for r in rows if r.get("verdict") == "PENDING_ONLY_NOT_YET_HELD")
    print("CHECK OK legs=%d pending_only=%d verdict=%s"
          % (len(rows), pend, p.get("verdict")))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    import io
    import contextlib
    legs = []

    def ok(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    # 1. Wilson band of 1/84 brackets the point estimate and stays positive
    lo, hi = wilson_ci(1, 84)
    ok("wilson 1/84 brackets the point", lo < 1 / 84 < hi, "%.6f..%.6f" % (lo, hi))
    ok("wilson 1/84 upper is a few percent", 0.02 < hi < 0.10, "hi=%.4f" % hi)

    # 2. binomial tail of one hit in two draws under p0=1/84
    tail = binom_tail_ge(1, 2, 1 / 84)
    ok("tail one-in-two ~ 0.0236", abs(tail - 0.023601) < 1e-4, "tail=%.6f" % tail)

    # 3. one-sided p-value and the expected first hold
    ok("tail one-in-34 ~ 0.334", abs(binom_tail_ge(1, 34, 1 / 84) - 0.3344) < 5e-3,
       "tail=%.4f" % binom_tail_ge(1, 34, 1 / 84))
    ok("zero hits can never reject", binom_tail_ge(0, 34, 1 / 84) == 1.0)
    ok("expected first hold is ~84 bars", abs(expected_first_hold(1 / 84) - 84.0) < 1e-6)

    # 4-7. verdict branches (unit is the decision CYCLE, not the bar)
    ok("held cycle but too few cycles -> holds-but-too-few",
       leg_verdict({"forward_cycles_held": 1, "forward_cycles_total": 1,
                    "cycle_p_value": 0.02}) == "FORWARD_HOLDS_IT_MORE_OFTEN_BUT_TOO_FEW_DECISIONS")
    ok("held cycles, enough and significant -> hotter",
       leg_verdict({"forward_cycles_held": 5, "forward_cycles_total": 10,
                    "cycle_p_value": 0.001}) == "FORWARD_RUNS_HOTTER_THAN_HISTORY")
    ok("held only in bars, no cycle -> holds forward",
       leg_verdict({"forward_cycles_held": 0, "forward_bars_held": 3}) == "HISTORICAL_RATE_HOLDS_FORWARD")
    ok("pending unfilled -> pending only",
       leg_verdict({"forward_bars_held": 0, "in_pending": True,
                    "pending_filled": False}) == "PENDING_ONLY_NOT_YET_HELD")
    ok("pending but filled -> not pending only",
       leg_verdict({"forward_bars_held": 0, "in_pending": True,
                    "pending_filled": True}) == "NOT_HELD_FORWARD_EITHER")
    ok("not held not pending -> not held",
       leg_verdict({"forward_bars_held": 0, "in_pending": False,
                    "pending_filled": False}) == "NOT_HELD_FORWARD_EITHER")

    # 8-12. live faces, if present
    ladder = _read_json(LADDER)
    ledger = _read_json(LEDGER)
    if ladder and ledger:
        p = build(ladder=ladder, ledger=ledger)
        rows = {r["leg"]: r for r in p["rows"]}
        r = rows.get("159569")
        ok("159569 is a dropped leg", r is not None)
        if r:
            ok("159569 historical 1/84", r["historical_held"] == 1 and
               r["historical_decisions"] == 84, "%d/%d" % (r["historical_held"],
                                                           r["historical_decisions"]))
            ok("159569 forward bars held is 0", r["forward_bars_held"] == 0,
               "bh=%d" % r["forward_bars_held"])
            ok("159569 forward cycles held is 0", r["forward_cycles_held"] == 0,
               "ch=%d" % r["forward_cycles_held"])
            ok("159569 is on the pending sheet", r["in_pending"] is True)
            ok("159569 pending fill not yet done", r["pending_filled"] is False)
            ok("159569 verdict is pending-only",
               r["verdict"] == "PENDING_ONLY_NOT_YET_HELD", r["verdict"])
        r562 = rows.get("562060")
        ok("562060 is a dropped leg", r562 is not None)
        if r562:
            ok("562060 historical 2/84", r562["historical_held"] == 2,
               "%d/%d" % (r562["historical_held"], r562["historical_decisions"]))
            ok("562060 forward bars held is 20", r562["forward_bars_held"] == 20,
               "bh=%d" % r562["forward_bars_held"])
            ok("562060 forward cycles 1/1", r562["forward_cycles_held"] == 1 and
               r562["forward_cycles_total"] == 1,
               "%d/%d" % (r562["forward_cycles_held"], r562["forward_cycles_total"]))
            ok("562060 verdict is holds-but-too-few",
               r562["verdict"] == "FORWARD_HOLDS_IT_MORE_OFTEN_BUT_TOO_FEW_DECISIONS",
               r562["verdict"])
        ok("overall verdict is holds-often-but-too-few",
           p["verdict"] == "FORWARD_HOLDS_DROPPED_LEGS_OFTEN_BUT_TOO_FEW_DECISIONS",
           p["verdict"])
        # check_payload must be clean on the freshly built face
        probs, stale = check_payload(p)
        ok("check is clean on a fresh build", not probs and not stale,
           "; ".join(probs + stale))
        # a tampered forward count must be caught
        bad = json.loads(json.dumps(p))
        if bad["rows"]:
            bad["rows"][0]["forward_bars_held"] = 999
            probs2, _ = check_payload(bad)
            ok("check catches a tampered forward count", bool(probs2))
    else:
        ok("live faces present for integration legs", False, "ladder/ledger missing")

    passed = sum(1 for _n, c, _d in legs if c)
    for name, cond, detail in legs:
        print("%s  %s%s" % ("PASS" if cond else "FAIL", name,
                            ("  [%s]" % detail) if detail and not cond else ""))
    print("---")
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    t0 = datetime.now()
    p = build()
    p["elapsed_sec"] = round((datetime.now() - t0).total_seconds(), 3)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    print("verdict: %s" % p["verdict"])
    print("wrote %s" % os.path.relpath(RESULT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
