#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""What does the book pay, in return, for the capacity one leg is holding back?

WHY THIS FACE EXISTS
--------------------
r2700 measured the forward book's own ceiling: 1,793,888 CNY, and the whole number is set
by ONE leg (159549, thin day 2026-08-13 traded 2,517,470).  The second-thinnest leg
(159697) sits at 6,310,314, i.e. 3.5x higher.  So the reader is left with a trade nobody
has priced: keep the leg and stay small, or drop it and take 3.5x the money.

r2699 already costs the SWITCH (sells, trims, droplist) at today's size; this face asks
the different question -- if the leg were simply not in the pool, what would the book
EARN and how much would it CARRY.  Both arms are produced by the same engine the card
prints (etf_book_production.backtest / open_to_open_equity, next-open fill, 10bp/side,
8% de-lever-only vol target), so the return delta is measured, not re-implemented; and
both ceilings come off the same ruler (etf_book_thin_day_census.amount_map +
etf_book_order_capacity_gate.per_name_ceiling, 5% of the thinnest of the last 120
sessions, per name).

WHAT IT DOES NOT DO
-------------------
  * it does not re-derive the engine or the ruler: imports, never copies (r1290 class);
  * it does not mix the two weight conventions: both arms price at the book's own
    (1/n)*scale weight; the r2700 ticket-weighted reading is quoted beside them and
    never subtracted from them (r1580 family -- two conventions under one name);
  * it does not treat a name it cannot measure as a name that passes: a leg with no
    120-session tape degrades the answer to UNMEASURABLE (r98);
  * it does not re-pick the replacement by hand: the substitute is whatever the frozen
    score ranks 12th once the leg's score is blanked -- the pool is the input, the
    ranking is the engine's.

REFUSALS (each is a selftest leg)
---------------------------------
  * the leg survives the exclusion -> EXCLUSION_DID_NOT_TAKE, no capacity claim;
  * the ceiling barely moves (< 1.2x) -> SWAP_DOES_NOT_MOVE_THE_CEILING;
  * a held name has no tape -> UNMEASURABLE, the ceiling is a lower bound;
  * a capital exactly ON the ceiling is a fit, not a breach (BOUNDARY_EPS family).

Usage:
    python scripts/etf_book_binding_leg_swap.py run [--leg=159549]
    python scripts/etf_book_binding_leg_swap.py check
    python scripts/etf_book_binding_leg_swap.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_production as P                          # noqa: E402  the card's own engine
import etf_book_thin_day_census as TDC                   # noqa: E402  the thin-day ruler
import etf_book_order_capacity_gate as GATE              # noqa: E402  ceiling arithmetic
import etf_robust_pf as R                                # noqa: E402  open_to_open_equity

SCHEMA = "etf-book-binding-leg-swap/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_binding_leg_swap.json")
CARD = os.path.join(ROOT, "results", "etf_book_forward_capacity.json")
TICKET = os.path.join(ROOT, "results", "etf_book_forward_ticket.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_BINDING_LEG_SWAP.md")

PCT = TDC.PCT                    # 0.05 -- the gate's own line, never typed here
TAIL = TDC.TAIL                  # 120 sessions
CEILING_EPS = 0.5                # half a yuan is the same wallet (r2697 lesson)
DRIFT_ABS = 1.0                  # a re-derived ceiling may differ by a whole yuan

N_HOLD = 12
REBAL = 20
TARGET_VOL = 0.08
COST = 0.0010

# Pre-declared verdict rules. Read them before the numbers, not after.
VERDICT_RULES = [
    "the leg was never picked in any historical decision -> LEG_NEVER_PRICED_BY_HISTORY"
    " (the return delta is zero by construction, so this face measures capacity only)",
    "exclusion did not take (the leg is still in the arm's book) -> EXCLUSION_DID_NOT_TAKE",
    "a held name has no 120-session tape -> UNMEASURABLE (the ceiling is a lower bound)",
    "ceiling multiple < 1.2x -> SWAP_DOES_NOT_MOVE_THE_CEILING",
    "full-window CAGR delta <= -0.50pp -> CAPACITY_IS_PAID_IN_RETURN",
    "full-window CAGR delta >= -0.20pp and ceiling multiple >= 2.0x -> DROP_IS_CHEAP",
    "otherwise -> SWAP_IS_MARGINAL",
]


# ---------------------------------------------------------------- aux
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


# ---------------------------------------------------------------- capacity arithmetic
def ceilings_for(weights, bar, fetcher=None):
    """[{symbol, weight, amounts, ...ceiling}] for a book, or (rows, missing).

    `weights` is [(symbol, weight)].  `fetcher(symbol, bar, tail)` defaults to the
    repository ruler so the selftest can inject a fake tape without touching disk.
    """
    f = fetcher or TDC.amount_map
    rows, missing = [], []
    for sym, w in weights:
        if w <= 0:
            continue
        am = f(sym, bar, tail=TAIL)
        if not am:
            missing.append(sym)
            continue
        rows.append({"symbol": sym, "weight": float(w), "amounts": am})
    return GATE.per_name_ceiling(rows, pct=PCT), missing


def weakest(ceilings):
    """The leg that sets the ceiling, or None when nothing was measurable."""
    if not ceilings:
        return None
    return min(ceilings, key=lambda r: r["strict_ceiling_cny"])


def swap_verdict(base, excl, cagr_delta_pp, unmeasured, leg="159549", leg_picks=None):
    """Apply the pre-declared rules to two published readings.

    `leg_picks` is how many of the historical decisions actually held the leg.  When it is
    zero the two arms cannot differ, so a 0.00pp delta says nothing about the leg's worth --
    it is read as LEG_NEVER_PRICED_BY_HISTORY, never as "the swap is free".
    """
    if leg_picks == 0:
        return "LEG_NEVER_PRICED_BY_HISTORY"
    if not base or not excl:
        return "UNMEASURABLE"
    if leg in [r["symbol"] for r in excl["names"]]:
        return "EXCLUSION_DID_NOT_TAKE"
    if unmeasured:
        return "UNMEASURABLE"
    mult = excl["strict_ceiling_cny"] / base["strict_ceiling_cny"] if base["strict_ceiling_cny"] else None
    if mult is None:
        return "UNMEASURABLE"
    if mult < 1.2:
        return "SWAP_DOES_NOT_MOVE_THE_CEILING"
    if cagr_delta_pp is None:
        return "UNMEASURABLE"
    if cagr_delta_pp <= -0.50:
        return "CAPACITY_IS_PAID_IN_RETURN"
    if cagr_delta_pp >= -0.20 and mult >= 2.0:
        return "DROP_IS_CHEAP"
    return "SWAP_IS_MARGINAL"


def swap_rate(capacity_gain_cny, cagr_delta_pp):
    """How many yuan of capacity one percentage point of annual return buys."""
    if capacity_gain_cny is None or cagr_delta_pp is None:
        return None
    if abs(cagr_delta_pp) < 1e-12:
        return None
    return capacity_gain_cny / abs(cagr_delta_pp)


def arm_reading(ceilings, missing, scale, stats):
    """One arm's numbers, published with its own weight convention."""
    weak = weakest(ceilings)
    out = {
        "n": len(ceilings),
        "scale": round(float(scale), 6),
        "names": [{"symbol": r["symbol"], "weight": round(float(r["weight"]), 10),
                   "min_amount_cny": r["min_amount_cny"],
                   "min_amount_date": r["min_amount_date"],
                   "strict_ceiling_cny": r["strict_ceiling_cny"]} for r in
                  sorted(ceilings, key=lambda r: r["strict_ceiling_cny"])],
        "names_unmeasured": list(missing),
        "strict_ceiling_cny": weak["strict_ceiling_cny"] if weak else None,
        "strict_ceiling_binding": weak["symbol"] if weak else None,
        "strict_ceiling_day": weak["min_amount_date"] if weak else None,
        "binding_min_amount_cny": weak["min_amount_cny"] if weak else None,
    }
    for lbl in ("full", "is", "oos"):
        m = (stats or {}).get(lbl) or {}
        out["cagr_" + lbl] = m.get("cagr")
        out["sharpe_" + lbl] = m.get("sharpe")
        out["maxdd_" + lbl] = m.get("maxdd")
        out["vol_" + lbl] = m.get("vol")
    return out


# ---------------------------------------------------------------- book in force
def book_in_force(close, openp, amt, score, masked, n_hold=N_HOLD, rebal=REBAL, diag=None):
    """The book the engine would be holding at the panel's last bar.

    Mirrors etf_book_production.run's own reading: when the last bar IS a decision bar the
    engine has not paid for it yet (open_to_open_equity iterates len(dates)-1), so the
    fresh top-N off that bar is the book; otherwise the last closed grid step is.
    """
    import pandas as pd

    hist = close.notna().cumsum()
    elig = (amt >= P.E.MIN_AMT) & (hist >= P.E.MIN_HIST)
    last = masked.index[-1]
    op_dates = [d for d in openp.index if d >= pd.Timestamp(R.START)]
    grid = P.grid_position(op_dates, last, rebal)
    diag = [] if diag is None else diag
    if not diag:
        R.open_to_open_equity(close, openp, amt, score, rebal, n_hold, COST,
                              vol_target=TARGET_VOL, diag=diag)
    if not diag:
        raise RuntimeError("panel too short for one decision on the grid")
    today = masked.loc[last].dropna()
    if grid["is_decision_bar"] and len(today) >= n_hold:
        picks = list(today.nlargest(n_hold).index)
        scale, _ = P.scale_for({p: 1.0 / len(picks) for p in picks}, openp, last)
        return picks, float(scale), last, True
    drow = diag[-1]
    picks = list(drow["book"])
    return picks, float(drow["scale"]), pd.Timestamp(drow["date"]), False


# ---------------------------------------------------------------- build
def build(leg="159549", capital=1_000_000.0, panel=None):
    """Run both arms end to end.  `panel` is (close, openp, amt, score, cls) when given."""
    if panel is None:
        close, openp, amt, score, cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score, cls = panel
        n_flip = None
    bar = str(close.index[-1].date())

    hist = close.notna().cumsum()
    elig = (amt >= P.E.MIN_AMT) & (hist >= P.E.MIN_HIST)
    masked = score.where(elig)

    # arm A -- the book as the card publishes it.  One full-window diag run answers both
    # "what is in force now" and "was the leg ever held" -- a 0.00pp delta means different
    # things depending on that count, so the count is measured, not assumed.
    diag_all = []
    R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                          vol_target=TARGET_VOL, diag=diag_all)
    leg_picks = sum(1 for r in diag_all if leg in (r.get("book") or []))
    decisions = len(diag_all)
    picks_a, scale_a, dec_a, fresh_a = book_in_force(close, openp, amt, score, masked,
                                                     diag=diag_all)
    # arm B -- the same rule with the leg's score blanked: the pool is the input
    score_b = score.copy()
    if leg in score_b.columns:
        score_b[leg] = float("nan")
    masked_b = score_b.where(elig)
    picks_b, scale_b, dec_b, fresh_b = book_in_force(close, openp, amt, score_b, masked_b)

    weights_a = [(s, scale_a / max(1, len(picks_a))) for s in picks_a]
    weights_b = [(s, scale_b / max(1, len(picks_b))) for s in picks_b]
    ceil_a, miss_a = ceilings_for(weights_a, bar)
    ceil_b, miss_b = ceilings_for(weights_b, bar)

    stats_a, ser_a = P.backtest(close, openp, amt, score, N_HOLD, REBAL, vol_target=TARGET_VOL)
    stats_b, ser_b = P.backtest(close, openp, amt, score_b, N_HOLD, REBAL, vol_target=TARGET_VOL)
    series_max_abs_diff = None
    if len(ser_a) == len(ser_b) and len(ser_a):
        series_max_abs_diff = float((ser_a - ser_b).abs().max())

    a = arm_reading(ceil_a, miss_a, scale_a, stats_a)
    b = arm_reading(ceil_b, miss_b, scale_b, stats_b)
    a.update({"picks": picks_a, "decided_bar": str(dec_a.date()), "is_decision_bar": fresh_a})
    b.update({"picks": picks_b, "decided_bar": str(dec_b.date()), "is_decision_bar": fresh_b})

    cagr_delta = None
    if a.get("cagr_full") is not None and b.get("cagr_full") is not None:
        cagr_delta = (b["cagr_full"] - a["cagr_full"]) * 100.0
    cap_gain = None
    if a["strict_ceiling_cny"] and b["strict_ceiling_cny"]:
        cap_gain = b["strict_ceiling_cny"] - a["strict_ceiling_cny"]

    unmeasured = list(miss_a) + list(miss_b)
    verdict = swap_verdict(a, b, cagr_delta, unmeasured, leg=leg, leg_picks=leg_picks)

    # the peer's ticket-weighted reading, quoted -- never subtracted (r1580 family)
    card = _read_json(CARD) or {}
    peer = {"present": bool(card),
            "ticket_weighted_ceiling_cny": card.get("strict_ceiling_cny"),
            "ticket_weighted_binding": card.get("strict_ceiling_binding"),
            "weight_convention": "ticket weight 0.070168/leg (r2699/r2700)",
            "note": "quoted beside this face's (1/n)*scale weights; the two conventions are"
                    " never subtracted from each other"}

    return {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "leg": leg,
        "evidence_cutoff": bar,
        "source": {"engine": "etf_book_production.backtest / etf_robust_pf.open_to_open_equity",
                   "ruler": "etf_book_thin_day_census.amount_map + etf_book_order_capacity_gate.per_name_ceiling",
                   "card_sha16": _sha16(CARD), "ticket_sha16": _sha16(TICKET),
                   "panel_flips_repaired": n_flip},
        "criteria": {"pct": PCT, "tail": TAIL, "n_hold": N_HOLD, "rebal": REBAL,
                     "cost_per_side": COST, "vol_target": TARGET_VOL,
                     "weight": "(1/n)*scale -- the book's own executed weight",
                     "fill": "decide at close d -> fill at open d+1",
                     "verdict_rules": VERDICT_RULES},
        "baseline": a,
        "excluded": b,
        "history": {
            "decisions": decisions,
            "leg_picks": leg_picks,
            "series_max_abs_diff": series_max_abs_diff,
            "read": ("the leg never appears in a historical decision, so the two return paths"
                     " are the same by construction and the delta prices nothing"
                     if leg_picks == 0 else
                     "the leg was held in %d of %d decisions, so the return delta is measured"
                     % (leg_picks, decisions)),
        },
        "delta": {"capacity_gain_cny": cap_gain,
                  "capacity_multiple": (b["strict_ceiling_cny"] / a["strict_ceiling_cny"]
                                        if a["strict_ceiling_cny"] and b["strict_ceiling_cny"] else None),
                  "cagr_delta_pp_full": cagr_delta,
                  "sharpe_delta_full": (b["sharpe_full"] - a["sharpe_full"]
                                        if a.get("sharpe_full") is not None and b.get("sharpe_full") is not None else None),
                  "maxdd_delta_pp_full": ((b["maxdd_full"] - a["maxdd_full"]) * 100.0
                                          if a.get("maxdd_full") is not None and b.get("maxdd_full") is not None else None),
                  "cagr_delta_pp_oos": (b["cagr_oos"] - a["cagr_oos"]) * 100.0
                  if a.get("cagr_oos") is not None and b.get("cagr_oos") is not None else None,
                  "swap_rate_cny_per_pp": swap_rate(cap_gain, cagr_delta)},
        "verdict": verdict,
        "peer": peer,
        "caveats": [
            "ETF pool is today's listed set: survivorship is in the equity sleeve on both arms.",
            "The substitute is the engine's own 12th pick, not a judgement that it is a better leg.",
            "The excluded arm keeps n_hold=12, so its weights are 1/12 of the same scale -- the"
            " comparison isolates the leg, not the book size.",
            f"Ceilings use the book's own weights ((1/n)*scale); the card's 1,793,888 uses the"
            f" ticket's 0.070168/leg and is quoted, never compared as a ranking.",
        ],
        "elapsed_sec": None,
    }


# ---------------------------------------------------------------- render
def sentence(p):
    d = p.get("delta") or {}
    a = p.get("baseline") or {}
    b = p.get("excluded") or {}
    h = p.get("history") or {}
    if p.get("verdict") == "UNMEASURABLE":
        return "有一条腿在这把尺子上量不出来，容量只能是下界，不给结论。"
    mult = d.get("capacity_multiple") or 0.0
    if p.get("verdict") == "LEG_NEVER_PRICED_BY_HISTORY":
        return ("去掉 %s，这本书的容量从 %s 变成 %s（%.2f 倍）——但两条收益路径逐位相同："
                "它在 %s 次历史决策里一次都没被选中过，净值最大差 %s。所以 0.00pp 不是"
                "「换掉不要钱」，是「历史从没为这只腿定过价」；容量是真的，收益代价未测。"
                % (p.get("leg"), _fmt(a.get("strict_ceiling_cny")),
                   _fmt(b.get("strict_ceiling_cny")), mult,
                   h.get("decisions"), h.get("series_max_abs_diff")))
    cd = d.get("cagr_delta_pp_full")
    return ("去掉 %s，这本书的容量从 %s 变成 %s（%.2f 倍），全窗年化变化 %+.2fpp、"
            "夏普变化 %+.2f（该腿在 %s/%s 次决策中被持有）——判词：%s。"
            % (p.get("leg"), _fmt(a.get("strict_ceiling_cny")),
               _fmt(b.get("strict_ceiling_cny")), mult, cd or 0.0,
               d.get("sharpe_delta_full") or 0.0, h.get("leg_picks"), h.get("decisions"),
               p.get("verdict")))


def render_md(p):
    a, b, d = p.get("baseline") or {}, p.get("excluded") or {}, p.get("delta") or {}
    h = p.get("history") or {}
    lines = [
        "# ETF 书：卡住容量的那只腿，换掉值不值（r2701）",
        "",
        f"数据截面 {p.get('evidence_cutoff')} ｜ 判词 **{p.get('verdict')}**",
        "",
        p.get("sentence") or sentence(p),
        "",
        "## 两臂读数（同一引擎、同一把尺子）",
        "",
        "| 臂 | 腿数 | 名义仓位 scale | 容量上限（元） | 卡住的腿 | 全窗年化 | 夏普 | 回撤 |",
        "|---|---|---|---|---|---|---|---|",
        f"| 原书（含 {p.get('leg')}） | {a.get('n')} | {a.get('scale')} | {_fmt(a.get('strict_ceiling_cny'))} "
        f"| {a.get('strict_ceiling_binding')} | {a.get('cagr_full')} | {a.get('sharpe_full')} | {a.get('maxdd_full')} |",
        f"| 换腿（禁 {p.get('leg')}） | {b.get('n')} | {b.get('scale')} | {_fmt(b.get('strict_ceiling_cny'))} "
        f"| {b.get('strict_ceiling_binding')} | {b.get('cagr_full')} | {b.get('sharpe_full')} | {b.get('maxdd_full')} |",
        "",
        f"容量增益 **{_fmt(d.get('capacity_gain_cny'))} 元**（{(d.get('capacity_multiple') or 0):.2f} 倍）；"
        f"年化变化 **{d.get('cagr_delta_pp_full')}pp**；样本外年化变化 {d.get('cagr_delta_pp_oos')}pp。",
        "",
        "## 换腿后的名单（按各自容量上限由紧到松）",
        "",
        "| 代码 | 权重 | 最薄日成交额（元） | 最薄日 | 该腿容量（元） |",
        "|---|---|---|---|---|",
    ]
    for r in (b.get("names") or []):
        lines.append(f"| {r['symbol']} | {r['weight']:.6f} | {_fmt(r['min_amount_cny'])} "
                     f"| {r['min_amount_date']} | {_fmt(r['strict_ceiling_cny'])} |")
    if b.get("names_unmeasured"):
        lines += ["", "量不出来的腿：" + "、".join(b["names_unmeasured"]) + "（容量为下界）"]
    peer = p.get("peer") or {}
    lines += [
        "",
        "## 收益差为什么是 0（历史问过这只腿没有）",
        "",
        f"- 历史决策次数 **{h.get('decisions')}**，其中持有 {p.get('leg')} 的次数 **{h.get('leg_picks')}**。",
        f"- 两臂净值最大差 **{h.get('series_max_abs_diff')}**（逐 bar 比较，不是比较四个刻度）。",
        f"- 读数：{('该腿在全部历史决策里一次都没被选中，两条收益路径按构造相同，收益差测不到东西' if h.get('leg_picks') == 0 else '该腿在 %s/%s 次决策中被持有，收益差是量出来的' % (h.get('leg_picks'), h.get('decisions')))}",
        "",
        "## 口径说明",
        "",
        f"- 本面权重＝(1/n)×scale（书实际执行权重）；卡片上的 {_fmt(peer.get('ticket_weighted_ceiling_cny'))} "
        f"元用的是票面 0.070168/腿口径（{peer.get('ticket_weighted_binding')}），只并列引用，不互相相减。",
        "- 补入的腿是引擎自己排到第 12 名的名字，不代表它是更好的腿。",
        "- 引擎＝卡片自己的 etf_book_production（收盘决策、次日开盘成交、10bp/边、8% 只降不升的波动目标）。",
        "",
        "## 诚实的边界",
        "",
    ]
    for c in (p.get("caveats") or []):
        lines.append("- " + c)
    lines.append("")
    body = "\n".join(lines)
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    return MD


# ---------------------------------------------------------------- check
def check_payload(p, card=None, tol=DRIFT_ABS, fetcher=None):
    """Re-derive the ceiling face from the tape on disk and compare. -> (problems, stale)."""
    problems, stale = [], []
    if not p:
        return ["面不存在（先跑 run）"], stale
    bar = p.get("evidence_cutoff")
    for arm_key in ("baseline", "excluded"):
        arm = p.get(arm_key) or {}
        weights = [(r["symbol"], r["weight"]) for r in (arm.get("names") or [])]
        if not weights:
            problems.append("%s 臂没有可量的腿" % arm_key)
            continue
        ceil, missing = ceilings_for(weights, bar, fetcher=fetcher)
        if missing:
            problems.append("%s 臂有腿在盘上量不出来：%s" % (arm_key, ",".join(missing)))
        cur = weakest(ceil)
        if cur is None:
            problems.append("%s 臂重算后没有容量" % arm_key)
            continue
        pub = arm.get("strict_ceiling_cny")
        if pub is None or abs(float(pub) - float(cur["strict_ceiling_cny"])) > tol:
            problems.append("%s 臂上限重算不等：面 %s vs 盘 %s"
                            % (arm_key, pub, cur["strict_ceiling_cny"]))
        if arm.get("strict_ceiling_binding") != cur["symbol"]:
            problems.append("%s 臂卡住的腿重算不等：面 %s vs 盘 %s"
                            % (arm_key, arm.get("strict_ceiling_binding"), cur["symbol"]))
    # the verdict has to follow the two published numbers, not the other way round
    a, b, d = p.get("baseline") or {}, p.get("excluded") or {}, p.get("delta") or {}
    want = swap_verdict(a, b, d.get("cagr_delta_pp_full"),
                        list(b.get("names_unmeasured") or []), leg=p.get("leg"),
                        leg_picks=(p.get("history") or {}).get("leg_picks"))
    if p.get("verdict") != want:
        problems.append("判词与读数不一致：面 %s / 应为 %s" % (p.get("verdict"), want))
    # the quoted peer must still be the peer's own published number
    peer = p.get("peer") or {}
    if peer.get("present"):
        cur_card = card if card is not None else _read_json(CARD)
        if not cur_card:
            stale.append("卡片面不见了（引用的数是旧数）")
        elif (cur_card.get("strict_ceiling_cny") is not None
              and abs(float(cur_card["strict_ceiling_cny"])
                      - float(peer.get("ticket_weighted_ceiling_cny") or 0)) > tol):
            stale.append("卡片面已更新（引用的是旧数）")
    return problems, stale


def check():
    p = _read_json(RESULT)
    problems, stale = check_payload(p, _read_json(CARD))
    for s in stale:
        print("STALE: %s" % s)
    for x in problems:
        print("CHECK FAILED: %s" % x)
    if problems:
        return 1
    if stale:
        return 1
    print("CHECK OK legs=%s/%s ceiling %s -> %s verdict=%s"
          % (p["baseline"]["n"], p["excluded"]["n"],
             _fmt(p["baseline"]["strict_ceiling_cny"]),
             _fmt(p["excluded"]["strict_ceiling_cny"]), p["verdict"]))
    return 0


# ---------------------------------------------------------------- selftest
def _rows(names, amount):
    """A fake tape: every name trades `amount` on one day."""
    return lambda sym, bar, tail=TAIL: ({"2026-01-02": amount.get(sym, 0.0)}
                                        if sym in amount else None)


def selftest():
    fails, legs = [], 0

    def ck(name, cond):
        nonlocal legs
        legs += 1
        print("  [%s] %s" % ("PASS" if cond else "FAIL", name))
        if not cond:
            fails.append(name)

    print("=== etf_book_binding_leg_swap selftest (hermetic) ===")
    w = 1.0 / 12.0

    # L1 -- the ceiling is pct*min_amount/weight, on the ruler's own arithmetic
    fake = _rows(None, {"159549": 2_517_470.0})
    ceil, miss = ceilings_for([("159549", w)], "2026-12-09", fetcher=fake)
    ck("L1 ceiling = 5% x min_amount / weight",
       abs(ceil[0]["strict_ceiling_cny"] - round(PCT * 2_517_470.0 / w, 0)) <= 1.0)

    # L2 -- the weakest leg is the one with the smallest ceiling, not the smallest amount
    fake2 = _rows(None, {"A": 2_000_000.0, "B": 30_000_000.0})
    ceil2, _ = ceilings_for([("A", w), ("B", w / 2)], "d", fetcher=fake2)
    # A: 0.05*2M/0.0833 = 1.2M ; B: 0.05*30M/0.04167 = 36M -> A is binding
    ck("L2 weakest leg by ceiling, not by amount", weakest(ceil2)["symbol"] == "A")

    # L3 -- a leg with no tape is missing, never zero
    ceil3, miss3 = ceilings_for([("A", w), ("Z", w)], "d", fetcher=fake2)
    ck("L3 no-tape leg is MISSING, not zero", miss3 == ["Z"] and len(ceil3) == 1)

    # L4 -- the exclusion not taking is a refusal, not a pass
    a = {"names": [{"symbol": "159549", "strict_ceiling_cny": 1_793_888.0}],
         "strict_ceiling_cny": 1_793_888.0}
    b_bad = {"names": [{"symbol": "159549", "strict_ceiling_cny": 6_000_000.0}],
             "strict_ceiling_cny": 6_000_000.0}
    ck("L4 leg still present -> EXCLUSION_DID_NOT_TAKE",
       swap_verdict(a, b_bad, 0.0, []) == "EXCLUSION_DID_NOT_TAKE")

    # L5 -- an unmeasured leg degrades the answer even when the number is big
    b_big = {"names": [{"symbol": "159697", "strict_ceiling_cny": 6_310_314.0},
                       {"symbol": "X", "strict_ceiling_cny": 9_000_000.0}],
             "strict_ceiling_cny": 6_310_314.0}
    ck("L5 unmeasured name -> UNMEASURABLE",
       swap_verdict(a, b_big, 0.0, ["X"]) == "UNMEASURABLE")

    # L6 -- a ceiling that barely moves is not a swap
    a6 = dict(a)
    b6 = {"names": [{"symbol": "159697", "strict_ceiling_cny": 1_900_000.0}],
          "strict_ceiling_cny": 1_900_000.0}
    ck("L6 <1.2x -> SWAP_DOES_NOT_MOVE_THE_CEILING",
       swap_verdict(a6, b6, 0.0, []) == "SWAP_DOES_NOT_MOVE_THE_CEILING")

    # L7 -- a real return cost is named as a cost
    ck("L7 CAGR -1.0pp -> CAPACITY_IS_PAID_IN_RETURN",
       swap_verdict(a, b_big, -1.0, []) == "CAPACITY_IS_PAID_IN_RETURN")

    # L8 -- 3.5x capacity at no measurable return cost is cheap
    ck("L8 3.5x at -0.05pp -> DROP_IS_CHEAP",
       swap_verdict(a, b_big, -0.05, []) == "DROP_IS_CHEAP")

    # L9 -- in between is named as in between
    ck("L9 3.5x at -0.35pp -> SWAP_IS_MARGINAL",
       swap_verdict(a, b_big, -0.35, []) == "SWAP_IS_MARGINAL")

    # L10 -- the exchange rate is a positive number no matter the sign of the delta
    ck("L10 swap rate sign-free", abs(swap_rate(4_516_426.0, -1.0) - 4_516_426.0) < 1e-6)
    ck("L10b zero delta -> no rate (not infinity)", swap_rate(4_516_426.0, 0.0) is None)

    # L11 -- a capital exactly on the ceiling is a fit (BOUNDARY_EPS family)
    ck("L11 exact fit is not a breach",
       GATE.verdict_for(1_793_888.0 - CEILING_EPS, 1_793_888.0) == "ORDER_FITS_INSIDE_CEILING")

    # L12 -- the pp conversion is a pp conversion (not a ratio)
    d = {"cagr_full": 0.0962}
    e = {"cagr_full": 0.0862}
    ck("L12 pp delta = (b-a)*100", abs((e["cagr_full"] - d["cagr_full"]) * 100.0 - (-1.0)) < 1e-9)

    # L13 -- a 0.00pp delta from a leg that was never held is a measuring gap, not a bargain
    ck("L13 never-held leg -> LEG_NEVER_PRICED_BY_HISTORY",
       swap_verdict(a, b_big, 0.0, [], leg_picks=0) == "LEG_NEVER_PRICED_BY_HISTORY")
    ck("L13b the same numbers WITH history are judged normally",
       swap_verdict(a, b_big, 0.0, [], leg_picks=7) == "DROP_IS_CHEAP")
    ck("L13c an unknown history count does not fabricate the never-priced verdict",
       swap_verdict(a, b_big, -1.0, [], leg_picks=None) == "CAPACITY_IS_PAID_IN_RETURN")

    # L14 -- check must re-derive the ceilings and must shout STALE when the quoted card moves
    w2 = 1.0 / 12.0
    tape = _rows(None, {"P": 2_517_470.0, "Q": 8_855_516.0})
    doc = {"leg": "P", "evidence_cutoff": "d",
           "history": {"leg_picks": 0, "decisions": 1},
           "baseline": {"n": 1, "names": [{"symbol": "P", "weight": w2}],
                        "strict_ceiling_cny": round(PCT * 2_517_470.0 / w2, 0),
                        "strict_ceiling_binding": "P"},
           "excluded": {"n": 1, "names": [{"symbol": "Q", "weight": w2}],
                        "names_unmeasured": [],
                        "strict_ceiling_cny": round(PCT * 8_855_516.0 / w2, 0),
                        "strict_ceiling_binding": "Q"},
           "delta": {"cagr_delta_pp_full": 0.0},
           "verdict": "LEG_NEVER_PRICED_BY_HISTORY",
           "peer": {"present": True, "ticket_weighted_ceiling_cny": 1_793_888.0}}
    probs, stale = check_payload(doc, card={"strict_ceiling_cny": 1_793_888.0},
                                 fetcher=tape)
    ck("L14 clean doc re-derives with no problems and no stale", not probs and not stale)
    probs2, stale2 = check_payload(doc, card={"strict_ceiling_cny": 2_000_000.0},
                                   fetcher=tape)
    ck("L14b a moved quoted card is STALE, not a pass", bool(stale2) and not probs2)
    doc_bad = json.loads(json.dumps(doc))
    doc_bad["baseline"]["strict_ceiling_cny"] = 1.0
    probs3, _ = check_payload(doc_bad, card={"strict_ceiling_cny": 1_793_888.0}, fetcher=tape)
    ck("L14c a ceiling that no longer re-derives is a PROBLEM", bool(probs3))

    print("=== %d/%d PASS ===" % (legs - len(fails), legs))
    return 0 if not fails else 1


# ---------------------------------------------------------------- run
def run(leg="159549", capital=1_000_000.0):
    t0 = time.time()
    p = build(leg=leg, capital=capital)
    p["elapsed_sec"] = round(time.time() - t0, 1)
    p["sentence"] = sentence(p)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
    render_md(p)
    print(p["sentence"])
    print("verdict=%s  legs %d -> %d  ceiling %s -> %s"
          % (p["verdict"], p["baseline"]["n"], p["excluded"]["n"],
             _fmt(p["baseline"]["strict_ceiling_cny"]),
             _fmt(p["excluded"]["strict_ceiling_cny"])))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        leg = "159549"
        cap = 1_000_000.0
        for a in rest:
            if a.startswith("--leg="):
                leg = a.split("=", 1)[1]
            elif a.startswith("--capital="):
                cap = float(a.split("=", 1)[1])
        return run(leg=leg, capital=cap)
    print("unknown command: %s" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
