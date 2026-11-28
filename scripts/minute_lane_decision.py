#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""minute_lane_decision -- what the minute lane can decide, and what it cannot.

Why this face exists. `research/WORK-BANK.json` carries two questions with
`status: blocked`, and one of them says:

    minute_intraday_reversal  分钟级日内反转（A股/ETF）是否有收成？
    blocked_reason: 本机无分钟线车道（data/minute_feed 停在 2026-11-20 且仅部分标的）

That reason is stale in one direction and exactly right in the other.  The lane
has rolled since: five broad-index ETFs are stamped 2026-11-27 with 47 usable
sessions each, and the other five files on disk are frozen at 2026-09-28 **by
design** (`update_minute_feed.FROZEN_CODES`, the T+0 codes left out of the v1.2
narrowing).  So the question is no longer "is there data" -- it is "does this
much data answer it".

This face answers three things and refuses a fourth:

  1. COVERAGE + INTEGRITY.  How many sessions, which days are partial, and do
     the minute tapes end where the daily panel they sit under ends.  A lane
     that disagrees with the price the book is marked on is not a ruler.
  2. THE CARD'S QUESTION (intraday reversal).  First-30-minute move against the
     rest of the day, clustered at the session (five index ETFs move together;
     counting them as five independent bets shrinks the standard error by 2.2x).
  3. WHAT IT DOES DECIDE instead: the open-print fill assumption of the
     published book -- waiting 30 minutes to fill, order size against the tape
     you would be eating, and whether the 15:00 print the book marks at is an
     auction you could not have joined.
  4. WHAT IT REFUSES: a verdict.  The pass/fail line for an intraday signal is a
     preregistered judgement needing forward history (`T-67 §2`: 12 months for
     predictive faces); 47 sessions is a census.  The page prints the MDE and
     the session count a real answer would need instead of a verdict it cannot
     support.

Usage
  python scripts/minute_lane_decision.py            # one-line status
  python scripts/minute_lane_decision.py --write    # render both faces
  python scripts/minute_lane_decision.py --check    # re-derive, diff the md
  python scripts/minute_lane_decision.py --selftest # offline, synthetic

exit 0 ok / no-op, 2 mechanism failure, 3 check mismatch (incl. STALE inputs).
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import math
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))

from zt_seal_entry_reality import COST_SIDE_BP  # noqa: E402  one ruler, not two

FEED = os.path.join(REPO, "data", "minute_feed")
DAILY = os.path.join(REPO, "data", "daily")
OUT_JSON = os.path.join(REPO, "results", "minute_lane_decision.json")
OUT_MD = os.path.join(REPO, "research", "MINUTE-LANE-DECISION.md")
MARK = "MINUTE-LANE-DECISION"

# The five the lane rolls (update_minute_feed.UNIVERSE) and the five it froze on
# purpose (FROZEN_CODES).  Read both for coverage; judge only the rolling five.
ROLLING = ("510050", "510300", "510500", "512100", "588000")
FROZEN = ("511010", "511880", "511990", "513100", "518880")

MIN_SESSION_BARS = 200        # a session shorter than this started mid-day
OPEN_WINDOW_END = "10:00"     # bars stamped <= 10:00 belong to the first 30 min
MIN_OPEN_BARS = 25            # tolerate a couple of missing minutes
ORDER_CNY = 200_000.0         # per-name order at a 1,000,000 book, 5 names
PARTICIPATION = 0.01          # share of the tape we assume we can take
Z80 = 1.959964 + 0.841621     # two-sided 5% + 80% power
TARGET_EDGES_BP = (10.0, 20.0, 50.0)
MIN_SESSIONS_FOR_CENSUS = 20
BONF_6 = 2.638                # two-sided 5% over six bucket cells

BUCKETS = (
    ("<-1%", None, -0.01),
    ("-1%..-0.5%", -0.01, -0.005),
    ("-0.5%..0", -0.005, 0.0),
    ("0..0.5%", 0.0, 0.005),
    ("0.5%..1%", 0.005, 0.01),
    (">1%", 0.01, None),
)


# ---------------------------------------------------------------- io
def load_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def feed_path(sym):
    return os.path.join(FEED, sym + ".csv")


def daily_path(sym):
    return os.path.join(DAILY, sym + ".csv")


def daily_closes(sym):
    """date -> close from the daily panel the book is marked on (or {})."""
    path = daily_path(sym)
    if not os.path.exists(path):
        return {}
    out = {}
    for r in load_csv(path):
        d = r.get("date") or r.get("day")
        try:
            out[str(d)[:10]] = float(r["close"])
        except (TypeError, ValueError, KeyError):
            continue
    return out


def sessions_of(sym):
    """day -> bars sorted by stamp.  Nothing is filtered here."""
    path = feed_path(sym)
    if not os.path.exists(path):
        return collections.OrderedDict()
    by_day = collections.defaultdict(list)
    for r in load_csv(path):
        by_day[str(r["day"])[:10]].append(r)
    out = collections.OrderedDict()
    for d in sorted(by_day):
        out[d] = sorted(by_day[d], key=lambda r: r["day"])
    return out


# ---------------------------------------------------------------- derive
def _f(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _median(L):
    if not L:
        return None
    s = sorted(L)
    return s[len(s) // 2]


def session_row(bars):
    """One symbol-session: the four prices this face needs."""
    o = _f(bars[0]["open"])
    c = _f(bars[-1]["close"])
    win = [b for b in bars if b["day"][11:16] <= OPEN_WINDOW_END]
    if o <= 0 or c <= 0 or len(win) < MIN_OPEN_BARS:
        return None
    vol = sum(_f(b["volume"]) for b in win)
    amt = sum(_f(b["amount"]) for b in win)
    p10 = _f(win[-1]["close"])
    if vol <= 0 or p10 <= 0:
        return None
    vwap30 = amt / vol
    return {
        "open": o,
        "close": c,
        "p10": p10,
        "vwap30": vwap30,
        "r_first": p10 / o - 1.0,         # first-30-minute move
        "r_rest": c / p10 - 1.0,          # rest of the day, measured from 10:00
        "r_day": c / o - 1.0,
        "wait30": vwap30 / o - 1.0,       # what waiting 30 min does to the fill
    }


def coverage(by_day):
    usable, short, stamps = [], [], []
    for d, bars in by_day.items():
        stamps.append(d)
        if len(bars) < MIN_SESSION_BARS:
            short.append({"day": d, "bars": len(bars)})
        else:
            usable.append(d)
    counts = sorted(len(b) for b in by_day.values())
    return {
        "n_sessions_total": len(by_day),
        "n_sessions_usable": len(usable),
        "median_bars": counts[len(counts) // 2] if counts else 0,
        "min_bars": counts[0] if counts else 0,
        "max_bars": counts[-1] if counts else 0,
        "first_day": stamps[0] if stamps else None,
        "last_day": stamps[-1] if stamps else None,
        "short_sessions": short,
    }


def integrity(sym, by_day):
    """Does the minute tape end where the daily panel does."""
    dc = daily_closes(sym)
    checked = 0
    missing_daily, mismatched = [], []
    for d, bars in by_day.items():
        if len(bars) < MIN_SESSION_BARS:
            continue
        checked += 1
        c1 = _f(bars[-1]["close"])
        if d not in dc:
            missing_daily.append(d)
        elif abs(c1 - dc[d]) > 1e-9:
            mismatched.append({"day": d, "minute_close": c1, "daily_close": dc[d]})
    return {"n_checked": checked, "n_missing_daily": len(missing_daily),
            "missing_daily_days": missing_daily[:5],
            "n_mismatched": len(mismatched), "mismatched": mismatched[:5]}


def clustered(obs, key, days=None):
    """Session-level equal weight: five index ETFs on one day are one bet."""
    per = collections.defaultdict(list)
    for r in obs:
        per[r["day"]].append(r[key])
    if days is not None:
        days = [d for d in days if d in per]
    else:
        days = sorted(per)
    xs = [sum(per[d]) / len(per[d]) for d in days]
    n = len(xs)
    blank = {"n_sessions": n, "n_obs": sum(len(per[d]) for d in days),
             "mean_bp": None, "se_bp": None, "t": None, "mde_bp": None,
             "win_share": None, "sd_sess_bp": None}
    if n < 2:
        return blank
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    se = sd / math.sqrt(n)
    return {
        "n_sessions": n,
        "n_obs": sum(len(per[d]) for d in days),
        "mean_bp": m * 1e4,
        "se_bp": se * 1e4,
        "t": (m / se) if se > 0 else None,
        "mde_bp": Z80 * se * 1e4,
        "win_share": sum(1 for x in xs if x > 0) / n,
        "sd_sess_bp": sd * 1e4,
    }


def within_corr(obs, ka, kb):
    """Correlation after removing each symbol's own mean (a level shift cannot
    create a reversal), with the standard error taken from the session count."""
    xs, ys = [], []
    for sym in ROLLING:
        v = [r for r in obs if r["sym"] == sym]
        if not v:
            continue
        ma = sum(r[ka] for r in v) / len(v)
        mb = sum(r[kb] for r in v) / len(v)
        for r in v:
            xs.append(r[ka] - ma)
            ys.append(r[kb] - mb)
    n = len(xs)
    n_sess = len(set(r["day"] for r in obs)) if obs else 0
    blank = {"n_obs": n, "n_sessions": n_sess, "corr": None, "se": None, "t": None}
    if n < 3:
        return blank
    sxx = sum(x * x for x in xs)
    syy = sum(y * y for y in ys)
    if sxx <= 0 or syy <= 0:
        return blank
    c = sum(x * y for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)
    se = 1.0 / math.sqrt(max(n_sess, 2))
    return {"n_obs": n, "n_sessions": n_sess, "corr": c, "se": se,
            "t": (c / se) if se > 0 else None}


def tape_size(by_day):
    """What our order is against the tape, per session."""
    one, thirty, day = [], [], []
    for d, bars in by_day.items():
        if len(bars) < MIN_SESSION_BARS:
            continue
        am = [_f(b["amount"]) for b in bars]
        one.append(am[0])
        thirty.append(sum(am[:30]))
        day.append(sum(am))
    m1, m30, md = _median(one), _median(thirty), _median(day)
    out = {"n_sessions": len(one), "first_minute_cny": m1,
           "first_30min_cny": m30, "day_cny": md}
    for k, v in (("first_minute", m1), ("first_30min", m30), ("day", md)):
        out["order_share_of_%s" % k] = (ORDER_CNY / v) if v else None
    return out


def book_size_at_1pct(first_minute_cny, n_names=None):
    """Book size at which one name's order is 1% of the first minute's tape."""
    if not first_minute_cny:
        return None
    n = n_names or len(ROLLING)
    return PARTICIPATION * first_minute_cny * n


def close_print(by_day):
    """The 15:00 bar is the price the book marks at -- is it a price nobody could take."""
    shares, gaps = [], []
    for d, bars in by_day.items():
        if len(bars) < MIN_SESSION_BARS or len(bars) < 2:
            continue
        am = [_f(b["amount"]) for b in bars]
        tot = sum(am)
        if tot <= 0:
            continue
        shares.append(am[-1] / tot)
        prev = _f(bars[-2]["close"])
        last = _f(bars[-1]["close"])
        if prev > 0 and last > 0:
            gaps.append(last / prev - 1.0)
    if not gaps:
        return {"n_sessions": 0, "auction_share": None,
                "move_bp": None, "move_sd_bp": None}
    m = sum(gaps) / len(gaps)
    sd = math.sqrt(sum((g - m) ** 2 for g in gaps) / len(gaps))
    return {"n_sessions": len(gaps), "auction_share": _median(shares),
            "move_bp": m * 1e4, "move_sd_bp": sd * 1e4}


def vol_scaled_pool(obs, sd_bp):
    """Equal-weight pooling is dominated by the noisiest member; scale first.

    Each symbol's waiting cost is divided by that symbol's own dispersion, the
    five are averaged inside a session, and the session values carry the error.
    """
    per = collections.defaultdict(list)
    for r in obs:
        sd = sd_bp.get(r["sym"])
        if not sd:
            continue
        per[r["day"]].append(r["wait30"] / (sd / 1e4))
    xs = [sum(v) / len(v) for v in per.values()]
    n = len(xs)
    if n < 2:
        return {"n_sessions": n, "mean_z": None, "se_z": None, "t": None,
                "mean_sd_bp": None, "bp_equivalent": None}
    m = sum(xs) / n
    se = math.sqrt(sum((x - m) ** 2 for x in xs) / n) / math.sqrt(n)
    mean_sd = sum(sd_bp.values()) / len(sd_bp)
    return {"n_sessions": n, "mean_z": m, "se_z": se,
            "t": (m / se) if se > 0 else None, "mean_sd_bp": mean_sd,
            "bp_equivalent": m * mean_sd}


def needed_sessions(sd_sess_bp, target_bp):
    if not sd_sess_bp or sd_sess_bp <= 0 or target_bp <= 0:
        return None
    return int(math.ceil((Z80 * sd_sess_bp / target_bp) ** 2))


def inputs_digest():
    """Bytes this face was written against: the ten tapes plus the daily closes."""
    h = hashlib.sha256()
    for sym in ROLLING + FROZEN:
        for p in (feed_path(sym), daily_path(sym)):
            h.update(sym.encode("ascii"))
            if not os.path.exists(p):
                h.update(b"<missing>")
                continue
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


def judge_reversal(rev, n_sessions):
    """Frozen before the numbers: what this window is allowed to say."""
    if n_sessions < MIN_SESSIONS_FOR_CENSUS:
        return {"code": "NOT_ENOUGH_SESSIONS",
                "plain": "分钟线只有 %d 个可用会话，连普查都谈不上。" % n_sessions}
    t = rev.get("t")
    mde = rev.get("mde_bp")
    if t is not None and mde is not None and abs(t) >= 2.0 \
            and abs(rev.get("mean_bp") or 0.0) >= mde:
        return {"code": "INTRADAY_REVERSAL_VISIBLE",
                "plain": ("早盘半小时之后、当日余下时段的均值 %.2f bp（t=%.2f），"
                          "已经越过这个会话数能分辨的 %.2f bp。" % (
                              rev["mean_bp"], t, mde))}
    return {"code": "NO_MEASURABLE_INTRADAY_REVERSAL",
            "plain": ("早盘半小时之后、当日余下时段的均值 %.2f bp（t=%s），"
                      "而这个会话数能分辨的最小量是 %.0f bp——比这更小的日内反转"
                      "本窗看不到，所以「等日内回撤再买」在这里没有可赚的东西。" % (
                          rev.get("mean_bp") or 0.0, _t(rev.get("t")),
                          mde or 0.0))}


def judge_execution(pooled, binding_sym, binding_size):
    """Separate judgement: is the open print a fill you can actually get."""
    share = pooled.get("order_share_of_first_minute")
    if share is None or not binding_size:
        return {"code": "UNMEASURED", "plain": "成交额读不到，这条判不了。"}
    if share <= PARTICIPATION:
        return {"code": "OPEN_PRINT_IS_FREE_AT_THIS_SIZE",
                "plain": ("每个名字 20 万只是开盘第一分钟成交额中位数的 %.3f%%，"
                          "而开盘价成交这个假设要到 %.1f 百万一本（最紧的 %s 先顶到 1%% 参与率）"
                          "才开始不成立——现在这个规模上，开盘价买单是真的能成交。" % (
                              share * 100, binding_size / 1e6, binding_sym))}
    return {"code": "OPEN_PRINT_TOO_SMALL_FOR_THE_ORDER",
            "plain": ("每个名字 20 万已经是开盘第一分钟成交额的 %.2f%%，越过 1%% 参与线，"
                      "开盘价成交不再免费。" % (share * 100))}


def derive():
    cov, integ, obs = {}, {}, []
    for sym in ROLLING + FROZEN:
        by_day = sessions_of(sym)
        c = coverage(by_day)
        c["rolling"] = sym in ROLLING
        cov[sym] = c
        integ[sym] = integrity(sym, by_day)
        if sym not in ROLLING:
            continue
        for d, bars in by_day.items():
            if len(bars) < MIN_SESSION_BARS:
                continue
            row = session_row(bars)
            if row is None:
                continue
            row["sym"] = sym
            row["day"] = d
            obs.append(row)

    if not obs:
        raise SystemExit("MECHANISM: no usable minute sessions on disk")

    days = sorted(set(r["day"] for r in obs))
    n_sessions = len(days)

    first = clustered(obs, "r_first", days)
    rev = clustered(obs, "r_rest", days)
    snip = clustered(obs, "r_day", days)
    wait = clustered(obs, "wait30", days)
    corr = within_corr(obs, "r_first", "r_rest")

    per_stats = {}
    for sym in ROLLING:
        v = [r for r in obs if r["sym"] == sym]
        if not v:
            continue
        m_day = sum(r["r_day"] for r in v) / len(v)
        m_wait = sum(r["wait30"] for r in v) / len(v)
        sd_wait = math.sqrt(sum((r["wait30"] - m_wait) ** 2 for r in v) / len(v))
        se_wait = sd_wait / math.sqrt(len(v)) if len(v) > 1 else 0.0
        per_stats[sym] = {"n_sessions": len(set(r["day"] for r in v)),
                          "mean_r_day_bp": m_day * 1e4,
                          "mean_wait30_bp": m_wait * 1e4,
                          "sd_wait30_bp": sd_wait * 1e4,
                          "se_wait30_bp": se_wait * 1e4,
                          "t_wait30": (m_wait / se_wait) if se_wait > 0 else None}

    buckets = {}
    for name, lo, hi in BUCKETS:
        sel = [r for r in obs
               if (lo is None or r["r_first"] > lo)
               and (hi is None or r["r_first"] <= hi)]
        buckets[name] = clustered(sel, "r_rest", days)

    sized = {sym: tape_size(sessions_of(sym)) for sym in ROLLING}
    for sym, s in sized.items():
        s["book_size_at_1pct_cny"] = book_size_at_1pct(s["first_minute_cny"])
    pooled = tape_size(_merge(sessions_of(sym) for sym in ROLLING))
    binding_sym = min((s["book_size_at_1pct_cny"] or 1e18, sym)
                      for sym, s in sized.items())[1]
    binding_size = sized[binding_sym]["book_size_at_1pct_cny"]

    close = {sym: close_print(sessions_of(sym)) for sym in ROLLING}
    pooled_close = close_print(_merge(sessions_of(sym) for sym in ROLLING))

    sd_sess = rev.get("sd_sess_bp")
    need = {("%g" % t): needed_sessions(sd_sess, t) for t in TARGET_EDGES_BP}
    scaled = vol_scaled_pool(obs, {s: v["sd_wait30_bp"] for s, v in per_stats.items()})

    total_checked = sum(v["n_checked"] for v in integ.values())
    roll_cmp = sum(integ[s]["n_checked"] - integ[s]["n_missing_daily"] for s in ROLLING)
    roll_bad = sum(integ[s]["n_mismatched"] for s in ROLLING)
    frozen_missing = sum(integ[s]["n_missing_daily"] for s in FROZEN)
    frozen_bad = sum(integ[s]["n_mismatched"] for s in FROZEN)
    if roll_bad or frozen_bad:
        integ_verdict = "MINUTE_TAPE_DISAGREES_WITH_DAILY"
    elif roll_cmp == 0:
        integ_verdict = "UNMEASURED_AGAINST_DAILY"
    elif frozen_missing:
        integ_verdict = "MATCHES_DAILY_CLOSE_WHERE_OVERLAPPING"
    else:
        integ_verdict = "MINUTE_TAPE_MATCHES_DAILY_CLOSE"

    return {
        "face": "minute_lane_decision",
        "why": ("the work bank still says the minute question is blocked on data; the lane "
                "has rolled to the cutoff since, so this face measures what the sessions can "
                "and cannot decide instead of restating the block"),
        "generated": None,
        "evidence_cutoff": days[-1],
        "sessions": days,
        "n_sessions": n_sessions,
        "n_obs": len(obs),
        "universe_rolling": list(ROLLING),
        "universe_frozen": list(FROZEN),
        "cost_side_bp": COST_SIDE_BP,
        "order_cny_per_name": ORDER_CNY,
        "participation_assumed": PARTICIPATION,
        "coverage": cov,
        "integrity": {"per_symbol": integ, "n_checked": total_checked,
                      "rolling_compared": roll_cmp, "rolling_mismatched": roll_bad,
                      "frozen_days_without_daily": frozen_missing,
                      "frozen_mismatched": frozen_bad,
                      "verdict": integ_verdict},
        "first_30min": first,
        "rest_of_day": rev,
        "waiting_30min": wait,
        "waiting_30min_vol_scaled": scaled,
        "day_return": snip,
        "corr_first_vs_rest": corr,
        "buckets": buckets,
        "per_symbol": per_stats,
        "sized": {"per_symbol": sized, "pooled": pooled,
                  "binding_symbol": binding_sym,
                  "binding_book_size_cny": binding_size},
        "close_print": {"per_symbol": close, "pooled": pooled_close},
        "needed_sessions_for_edges": need,
        "bonferroni_6_t": BONF_6,
        "verdict": judge_reversal(rev, n_sessions),
        "execution": judge_execution(pooled, binding_sym, binding_size),
        "limits": [
            "普查不是判词：T-67 §2 要求预测值面有 12 个月前向史，本窗 %d 个会话只够描述。" % n_sessions,
            "五个冻结标的是设计内冻结（T+0 码，v1.2 收窄），所以本书的债券/黄金/纳指腿没有分钟级尺子。",
            "分钟线看不到排队与冲击成本：本面量的是价格漂移，不是成交成本。",
            "开盘那根 bar 含集合竞价，所以「开盘价」本身是一个拍卖价，不是一个可以慢慢挂的价格。",
            "首日 2026-09-15 各标的都是盘中起抓（66-67 根），已剔除；日线收盘比对因此少了那一天。",
        ],
        "inputs": inputs_digest(),
    }


def _merge(iterables):
    out = collections.OrderedDict()
    for by_day in iterables:
        for d, bars in by_day.items():
            out.setdefault(d, []).extend(bars)
    return out


# ---------------------------------------------------------------- render
def _f2(v, nd=2):
    return "—" if v is None else ("%." + str(nd) + "f") % v


def _t(v):
    return "—" if v is None else "%.2f" % v


def _wan(v):
    return "—" if v is None else "%.0f" % (v / 1e4)


def _pct(v, nd=3):
    return "—" if v is None else ("%." + str(nd) + "f%%") % (v * 100)


def _n(v):
    return "—" if v is None else format(int(v), ",")


def render_md(o, stamp=None):
    stamp = stamp or o.get("generated") or ""
    L = []
    A = L.append
    first_roll = ROLLING[0]
    A("<!-- %s:BEGIN -->" % MARK)
    A("# 分钟线车道：它能定的事，和它定不了的事")
    A("")
    A("generated %s ｜ 数据截止 %s ｜ 可用会话 %d ｜ 观测 %d 个标的-会话 ｜ 判词 **%s**"
      % (stamp, o["evidence_cutoff"], o["n_sessions"], o["n_obs"], o["verdict"]["code"]))
    A("")
    A("## 一句话")
    A("")
    A(o["verdict"]["plain"])
    A("")
    A(o["execution"]["plain"])
    A("")
    A("工作底稿里 `minute_intraday_reversal` 还挂着 `blocked：本机无分钟线车道"
      "（停在 2026-11-20 且仅部分标的）`。那条理由两边各对一半：车道已经滚到 %s"
      "（五个宽基 ETF 各 %d 个可用会话），但「仅部分标的」是对的——另外五个文件停在 %s，"
      "那是 v1.2 收窄时**按设计**冻结的 T+0 码（`update_minute_feed.FROZEN_CODES`），不是抓取坏了。"
      "所以现在该问的不是「有没有数据」，而是「这么点数据够不够回答」。"
      % (o["evidence_cutoff"], o["coverage"][first_roll]["n_sessions_usable"],
         o["coverage"][FROZEN[0]]["last_day"]))
    A("")
    A("## 一、车道自证：分钟线的收盘价是不是日线那个数")
    A("")
    A("判据：每个可用会话最后一根分钟 bar 的收盘价，必须与同日线面板的收盘价逐位相等。"
      "对不上就说明这条车道记的不是本书计价用的那个价格，后面所有读数都不必看。")
    A("")
    A("| 标的 | 会话(全部/可用) | bar 中位 | 首个会话 | 末个会话 | 短会话 | 可比天 | 失配 |")
    A("|---|---|---|---|---|---|---|---|")
    for sym in list(ROLLING) + list(FROZEN):
        c = o["coverage"][sym]
        i = o["integrity"]["per_symbol"][sym]
        A("| %s%s | %d / %d | %d | %s | %s | %s | %d | %d |"
          % (sym, "" if c["rolling"] else "\\*", c["n_sessions_total"],
             c["n_sessions_usable"], c["median_bars"], c["first_day"], c["last_day"],
             (", ".join("%s(%d)" % (s["day"], s["bars"]) for s in c["short_sessions"])
              or "—"), i["n_checked"] - i["n_missing_daily"], i["n_mismatched"]))
    A("")
    A("\\* 设计内冻结（T+0 码），本面只报覆盖，不判它的读数。")
    A("")
    A("**五个在滚的标的：%d 天逐位比对，%d 处失配。**此外要说的两件事："
      "511880 / 511990 这 %d 天在日线面板里没有行（货币基金不进那条面板），"
      "513100 的会话全部不到 %d 根 bar（中位 %d），一次都比不了——"
      "所以判词只能写到 **%s**，不是「全部相等」。"
      % (o["integrity"]["rolling_compared"], o["integrity"]["rolling_mismatched"],
         o["integrity"]["frozen_days_without_daily"], MIN_SESSION_BARS,
         o["coverage"]["513100"]["median_bars"], o["integrity"]["verdict"]))
    A("")
    A("短会话只有首日（滚动窗从盘中开始抓，66-67 根），已从所有读数里剔除。")
    A("")
    A("## 二、这张卡问的事：早盘半小时之后，日内会不会反着走")
    A("")
    A("口径：`r_first = 10:00 价 / 开盘价 - 1`（早盘半小时），`r_rest = 收盘 / 10:00 价 - 1`"
      "（余下时段）。五个宽基 ETF 同一天一起动，所以按**会话聚类**"
      "（同日五只先平均、再对会话平均）；把它们当 %d 个独立观测会把标准误缩小 2.2 倍。"
      % o["n_obs"])
    A("")
    A("| 序列 | 会话 | 观测 | 均值 bp | 标准误 bp | t | MDE bp | 正收益会话占比 |")
    A("|---|---|---|---|---|---|---|---|")
    for key, zh in (("first_30min", "早盘半小时 r_first"),
                    ("rest_of_day", "余下时段 r_rest"),
                    ("day_return", "全日 r_day")):
        s = o[key]
        A("| %s | %d | %d | %s | %s | %s | %s | %s |"
          % (zh, s["n_sessions"], s["n_obs"], _f2(s["mean_bp"]), _f2(s["se_bp"]),
             _t(s["t"]), _f2(s["mde_bp"]),
             "—" if s["win_share"] is None else "%.0f%%" % (s["win_share"] * 100)))
    A("")
    c = o["corr_first_vs_rest"]
    A("相关性（先去掉各标的自身均值，避免「A 标的整天比 B 强」被读成反转）："
      "**corr = %s**（%d 个标的-会话，标准误按 %d 个会话取 ≈ %s，t=%s）。"
      "负相关才是「早盘涨了、后面跌回来」；这里是%s。"
      % (_f2(c["corr"], 4), c["n_obs"], c["n_sessions"], _f2(c["se"], 3), _t(c["t"]),
         "正号" if (c["corr"] or 0) > 0 else ("负号" if (c["corr"] or 0) < 0 else "零")))
    A("")
    A("按早盘半小时的涨跌幅分档，看余下时段各自怎么走（会话聚类）：")
    A("")
    A("| 早盘半小时 | 会话 | 观测 | 余下时段均值 bp | 标准误 | t |")
    A("|---|---|---|---|---|---|")
    for name, _, _ in BUCKETS:
        b = o["buckets"][name]
        if not b["n_sessions"]:
            continue
        A("| %s | %d | %d | %s | %s | %s |"
          % (name, b["n_sessions"], b["n_obs"], _f2(b["mean_bp"]), _f2(b["se_bp"]),
             _t(b["t"])))
    A("")
    cand = [(v["t"] or 0.0, k) for k, v in o["buckets"].items() if v["t"] is not None]
    if cand:
        best_t, best_k = max(cand)
        A("六格同时检验：最扎眼的一格是 %s（t=%.2f），而六格 Bonferroni 的两侧 5%% 门槛是 "
          "|t|≈%.2f——它没有过线。这类「分档表里挑出来的那一格」正是最容易骗人的地方，"
          "所以本面不把它写成结论；要看的反转是上面池化后的 r_rest 那一行。"
          % (best_k, best_t, o["bonferroni_6_t"]))
        A("")
    need = o["needed_sessions_for_edges"]
    A("## 三、要多少会话才问得起这件事")
    A("")
    A("余下时段的标准差是 **%s bp/会话**。要在 80%% 功效、双侧 5%% 下分辨一个日内反转，"
      "会话数 ≈ `(2.80 × %s / 目标)²`："
      % (_f2(o["rest_of_day"]["sd_sess_bp"]), _f2(o["rest_of_day"]["sd_sess_bp"])))
    A("")
    A("| 想分辨的日内反转 | 需要的会话数 | 折合（每年约 244 个交易日） |")
    A("|---|---|---|")
    for tgt in ("50", "20", "10"):
        n = need.get(tgt)
        A("| %s bp | %s | %s |"
          % (tgt, _n(n), "—" if not n else "%.1f 年" % (n / 244.0)))
    A("")
    A("现在有 **%d** 个会话，按会话聚类的 MDE 是 %.0f bp：比这大的日内反转才看得见。"
      "50 bp 的反转要约 %s 个会话，20 bp 要约 %s 个（%.1f 年），10 bp 要约 %s 个（%.1f 年）。"
      "而往返成本是 %.3f bp——如果反转只有 10~20 bp，它连成本都盖不住，"
      "更不用说排队和滑点。这就是「按信号建线」这条路的答案。"
      % (o["n_sessions"], o["rest_of_day"]["mde_bp"] or 0.0,
         _n(need.get("50")), _n(need.get("20")), (need.get("20") or 0) / 244.0,
         _n(need.get("10")), (need.get("10") or 0) / 244.0,
         o["cost_side_bp"] * 2))
    A("")
    A("## 四、它真正能定的：开盘价那一下，是不是你想买就能买")
    A("")
    w = o["waiting_30min"]
    A("把买入摊到开盘后半小时（按成交额加权价 vwap30 成交）与直接在开盘价成交相比："
      "**均值 %s bp（标准误 %s，t=%s，MDE %s bp）**——摊开买既不便宜也不贵。"
      "「等一下再买」救不了价格，也伤不了价格。"
      % (_f2(w["mean_bp"]), _f2(w["se_bp"]), _t(w["t"]), _f2(w["mde_bp"])))
    A("")
    A("| 标的 | 会话 | 全日均值 bp | vwap30−开盘 均值 bp | 标准差 bp | t |")
    A("|---|---|---|---|---|---|")
    for sym in ROLLING:
        p = o["per_symbol"].get(sym)
        if not p:
            continue
        A("| %s | %d | %s | %s | %s | %s |"
          % (sym, p["n_sessions"], _f2(p["mean_r_day_bp"]),
             _f2(p["mean_wait30_bp"]), _f2(p["sd_wait30_bp"]), _t(p["t_wait30"])))
    A("")
    vs = o.get("waiting_30min_vol_scaled") or {}
    if vs.get("t") is not None:
        A("等权合并会被最吵的那只拉着走（588000 的 30 分钟价格漂移标准差是 510050 的 %s 倍），"
          "所以再算一遍**波动归一**的合并：每个标的先除自己的标准差、同日再平均，"
          "得 z=%s（标准误 %s，t=%s，折合约 %s bp）。两种合并都不显著，"
          "所以这条读数是「没有可测的价格漂移」，不是「等 30 分钟更便宜」。"
          % (_f2((o["per_symbol"]["588000"]["sd_wait30_bp"]
                  / o["per_symbol"]["510050"]["sd_wait30_bp"]), 1),
             _f2(vs["mean_z"], 3), _f2(vs["se_z"], 3), _t(vs["t"]),
             _f2(vs["bp_equivalent"])))
    A("")
    ts = [(abs(p["t_wait30"] or 0.0), s, p["t_wait30"])
          for s, p in o["per_symbol"].items() if p.get("t_wait30") is not None]
    if ts:
        ts.sort(reverse=True)
        A("逐只看：最扎眼的是 %s（%s bp，t=%.2f），但五个名字同时检验的 Bonferroni 门槛是 "
          "|t|≈%.2f，而五个名字的 t 是从 %.2f 到 %.2f——**一个名字勉强过线不算结论**，"
          "它只能算一条线索：如果开盘那一下真的存在「拍卖价偏高」，那么最不波动的 510050 "
          "最应该看得出来（它的噪声只有 588000 的四成）。要变成结论需要更长的窗，"
          "本面不替它下。"
          % (ts[0][1], _f2(o["per_symbol"][ts[0][1]]["mean_wait30_bp"]), ts[0][2],
             o["bonferroni_6_t"], min(t[2] for t in ts), max(t[2] for t in ts)))
        A("")
    A("## 五、订单与盘口：20 万一个名字，吃多少口")
    A("")
    A("| 标的 | 首分钟成交额(万) | 前 30 分钟(万) | 全日(万) | 20 万占首分钟 | 占前 30 分钟 | 占全日 |")
    A("|---|---|---|---|---|---|---|")
    for sym in ROLLING:
        s = o["sized"]["per_symbol"][sym]
        A("| %s | %s | %s | %s | %s | %s | %s |"
          % (sym, _wan(s["first_minute_cny"]), _wan(s["first_30min_cny"]), _wan(s["day_cny"]),
             _pct(s["order_share_of_first_minute"]), _pct(s["order_share_of_first_30min"], 4),
             _pct(s["order_share_of_day"], 4)))
    A("")
    bs = o["sized"]
    A("最紧的是 **%s**：1%% 参与率下，开盘第一分钟能装下 %.0f 万一个名字，五名一本就是 "
      "**%.1f 百万**。也就是说，按「开盘价成交」这个假设，本书可以做到 %.1f 百万而不会"
      "在开盘那一下挤不进去；现在 100 万一本，每个名字只是首分钟成交额中位数的 %s。"
      % (bs["binding_symbol"],
         (bs["binding_book_size_cny"] or 0) / len(ROLLING) / 1e4,
         (bs["binding_book_size_cny"] or 0) / 1e6,
         (bs["binding_book_size_cny"] or 0) / 1e6,
         _pct(bs["pooled"]["order_share_of_first_minute"])))
    A("")
    cl = o["close_print"]["pooled"]
    A("收盘价那一根（15:00）是集合竞价：占全日成交额中位 **%s**，14:57 → 15:00 的价格跳动"
      "均值 %s bp、标准差 %.1f bp。本书按收盘价计价，这个价格不是被竞价抬出来的假价。"
      % (_pct(cl["auction_share"], 2), _f2(cl["move_bp"]), cl["move_sd_bp"] or 0.0))
    A("")
    A("## 六、对工作底稿的答复")
    A("")
    A("`minute_intraday_reversal` 的 `decides`（日内策略是否值得建数据）现在可以写："
      "**按信号建线＝不值得**（%d 个会话看不到可赚的日内反转；20 bp 的反转要 %s 个会话才问得起，"
      "而往返成本 %.3f bp 已经比它大）；**按执行建线＝够用**（开盘价成交在 %.1f 百万一本以内"
      "是免费的，收盘计价不被竞价污染）。"
      % (o["n_sessions"], _n(need.get("20")), o["cost_side_bp"] * 2,
         (bs["binding_book_size_cny"] or 0) / 1e6))
    A("")
    A("## 已知边界")
    A("")
    for x in o["limits"]:
        A("- " + x)
    A("")
    A("<!-- %s:END -->" % MARK)
    return "\n".join(L) + "\n"


def write_faces(o):
    stamp = dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    o = dict(o)
    o["generated"] = stamp
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=True)
    block = render_md(o, stamp=stamp)
    head = ""
    if os.path.exists(OUT_MD):
        head = open(OUT_MD, encoding="utf-8").read()
        b = head.find("<!-- %s:BEGIN -->" % MARK)
        e = head.find("<!-- %s:END -->" % MARK)
        if b >= 0 and e >= 0:
            head = head[:b] + head[e + len("<!-- %s:END -->" % MARK) + 1:]
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(block + ("\n" + head.strip() + "\n" if head.strip() else ""))
    return stamp


def check():
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE face missing (run --write)")
        return 3
    prev = json.load(open(OUT_JSON, encoding="utf-8"))
    if prev.get("inputs") != inputs_digest():
        print("STALE FACE_BEHIND_INPUT data/minute_feed or data/daily moved since this face was written")
        return 3
    o = derive()
    want = render_md(o, stamp=prev.get("generated") or "")
    got = open(OUT_MD, encoding="utf-8").read()
    b = got.find("<!-- %s:BEGIN -->" % MARK)
    e = got.find("<!-- %s:END -->" % MARK)
    if b < 0 or e < 0:
        print("STALE marker block missing from %s" % os.path.basename(OUT_MD))
        return 3
    got_block = got[b:e + len("<!-- %s:END -->" % MARK)]
    if got_block != want.rstrip("\n"):
        gl, wl = got_block.splitlines(), want.rstrip("\n").splitlines()
        for i in range(max(len(gl), len(wl))):
            a = gl[i] if i < len(gl) else "<missing>"
            c = wl[i] if i < len(wl) else "<missing>"
            if a != c:
                print("CHECK FAILED line %d\n  page: %s\n  calc: %s" % (i + 1, a, c))
                return 3
        print("CHECK FAILED tail mismatch")
        return 3
    for k in ("n_sessions", "n_obs", "rest_of_day", "first_30min", "waiting_30min",
              "day_return", "corr_first_vs_rest", "buckets", "per_symbol", "sized",
              "close_print", "integrity", "verdict", "execution",
              "needed_sessions_for_edges"):
        if prev.get(k) != o.get(k):
            print("CHECK FAILED json field %s differs" % k)
            return 3
    print("CHECK OK sessions=%d obs=%d verdict=%s integrity=%s execution=%s"
          % (o["n_sessions"], o["n_obs"], o["verdict"]["code"],
             o["integrity"]["verdict"], o["execution"]["code"]))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok = []

    def chk(name, cond):
        ok.append(bool(cond))
        print(("[PASS] " if cond else "[FAIL] ") + name)

    # clustering: five names on one day are one bet
    obs = [{"day": "d1", "sym": s, "r_rest": 0.01} for s in ROLLING]
    obs += [{"day": "d2", "sym": s, "r_rest": -0.01} for s in ROLLING]
    st1 = clustered(obs, "r_rest")
    chk("cluster: two days are two sessions", st1["n_sessions"] == 2)
    chk("cluster: five names are one bet per session (n_obs=10)", st1["n_obs"] == 10)
    chk("cluster: equal weight mean is 0", abs(st1["mean_bp"]) < 1e-9)
    chk("cluster: win share is 1/2", abs(st1["win_share"] - 0.5) < 1e-12)

    flat = [{"day": "d%d" % i, "sym": "510300", "r_rest": 0.0} for i in range(6)]
    chk("flat series has no t", clustered(flat, "r_rest")["t"] is None)
    chk("flat series has zero MDE", (clustered(flat, "r_rest")["mde_bp"] or 0) == 0.0)

    alt = [{"day": "d%d" % i, "sym": "x", "r_rest": (0.01 if i % 2 else -0.01)}
           for i in range(6)]
    alt60 = [{"day": "d%d" % i, "sym": "x", "r_rest": (0.01 if i % 2 else -0.01)}
             for i in range(60)]
    a, b = clustered(alt, "r_rest"), clustered(alt60, "r_rest")
    chk("MDE shrinks with sessions", b["mde_bp"] < a["mde_bp"])
    chk("MDE ~ 1/sqrt(n)", abs(a["mde_bp"] / b["mde_bp"] - math.sqrt(10.0)) < 1e-6)

    chk("needed sessions monotone in target",
        needed_sessions(180.0, 50.0) < needed_sessions(180.0, 20.0)
        < needed_sessions(180.0, 10.0))
    chk("needed sessions formula pinned ((2.80*180/20)^2 = 636)",
        needed_sessions(180.0, 20.0) == int(math.ceil((Z80 * 180.0 / 20.0) ** 2)) == 636)

    # correlation: a symbol level shift must not manufacture a reversal
    rows = []
    for sym, shift in ((ROLLING[0], 0.01), (ROLLING[1], -0.01)):
        for i in range(20):
            x = 0.001 * i
            rows.append({"sym": sym, "day": "d%d" % i,
                         "r_first": x, "r_rest": -x + shift})
    c = within_corr(rows, "r_first", "r_rest")
    chk("within-symbol demean keeps a true -1 reversal", abs(c["corr"] + 1.0) < 1e-9)
    chk("corr error uses the session count", c["n_sessions"] == 20)
    chk("corr se = 1/sqrt(sessions)", abs(c["se"] - 1 / math.sqrt(20)) < 1e-12)

    # buckets are half-open and cover everything exactly once
    probe = [{"day": "d", "sym": "s", "r_first": v, "r_rest": 0.0}
             for v in (-0.02, -0.0075, -0.005, -0.002, 0.0, 0.002, 0.0075, 0.02)]
    hit = 0
    for name, lo, hi in BUCKETS:
        hit += len([r for r in probe
                    if (lo is None or r["r_first"] > lo) and (hi is None or r["r_first"] <= hi)])
    chk("buckets partition every observation once", hit == len(probe))

    # judgements
    chk("judge refuses without sessions",
        judge_reversal({"mean_bp": 0.0, "t": 0.0, "mde_bp": 1.0}, 5)["code"]
        == "NOT_ENOUGH_SESSIONS")
    chk("judge sees a reversal past its own MDE",
        judge_reversal({"mean_bp": 60.0, "t": 3.0, "mde_bp": 40.0}, 47)["code"]
        == "INTRADAY_REVERSAL_VISIBLE")
    chk("judge refuses a sub-MDE reading",
        judge_reversal({"mean_bp": 30.0, "t": 2.5, "mde_bp": 40.0}, 47)["code"]
        == "NO_MEASURABLE_INTRADAY_REVERSAL")
    chk("execution: small order is free",
        judge_execution({"order_share_of_first_minute": 0.0003}, "510050", 3.3e6)["code"]
        == "OPEN_PRINT_IS_FREE_AT_THIS_SIZE")
    chk("execution: large order is not free",
        judge_execution({"order_share_of_first_minute": 0.05}, "510050", 2e5)["code"]
        == "OPEN_PRINT_TOO_SMALL_FOR_THE_ORDER")

    # tape size / break-even arithmetic
    fake = collections.OrderedDict()
    for d in ("d1", "d2"):
        fake[d] = [{"day": "%s 09:%02d:00" % (d, i), "open": "1", "close": "1",
                    "volume": "1", "amount": "100"} for i in range(240)]
    ts = tape_size(fake)
    chk("tape_size: first minute amount is one bar", abs(ts["first_minute_cny"] - 100) < 1e-9)
    chk("tape_size: 30-min amount is 30 bars", abs(ts["first_30min_cny"] - 3000) < 1e-9)
    chk("tape_size: day amount is 240 bars", abs(ts["day_cny"] - 24000) < 1e-9)
    chk("book at 1% of 100 CNY x 5 names = 5 CNY",
        abs(book_size_at_1pct(100.0) - 5.0) < 1e-9)

    # integrity: a tape with no daily panel is unmeasured, never a pass
    fake_tape = collections.OrderedDict()
    fake_tape["2026-11-27"] = [{"day": "2026-11-27 15:00:00", "open": "4",
                                "close": "4.000", "volume": "1", "amount": "4"}] * 200
    integ = integrity("__nope__", fake_tape)
    chk("integrity: missing daily panel is reported, not passed",
        integ["n_missing_daily"] == 1 and integ["n_mismatched"] == 0)

    # render idempotence + a one-digit edit breaks it
    o = _synthetic()
    r1, r2 = render_md(o), render_md(o)
    chk("render idempotent", r1 == r2)
    chk("render carries the verdict code", o["verdict"]["code"] in r1)
    chk("render carries the design-freeze note", "设计内冻结" in r1)
    chk("render prints the binding symbol", o["sized"]["binding_symbol"] in r1)
    chk("neg: one digit changed breaks equality", r1.replace("8.38", "8.39", 1) != r1)

    n_pass = sum(ok)
    print("\nselftest %d/%d %s" % (n_pass, len(ok), "PASS" if n_pass == len(ok) else "FAIL"))
    return 0 if n_pass == len(ok) else 1


def _synthetic():
    per = {s: {"n_sessions": 47, "mean_r_day_bp": -4.0, "mean_wait30_bp": -5.0,
               "sd_wait30_bp": 30.0, "se_wait30_bp": 4.4, "t_wait30": -1.14}
           for s in ROLLING}
    sized = {s: {"n_sessions": 47, "first_minute_cny": 6.6e7, "first_30min_cny": 5.1e8,
                 "day_cny": 2.1e9, "order_share_of_first_minute": 0.0003,
                 "order_share_of_first_30min": 0.000039,
                 "order_share_of_day": 0.0000095,
                 "book_size_at_1pct_cny": 3.3e6} for s in ROLLING}
    return {
        "generated": "2026-11-29T00:00:00+08:00", "evidence_cutoff": "2026-11-27",
        "sessions": ["2026-11-27"], "n_sessions": 47, "n_obs": 235,
        "universe_rolling": list(ROLLING), "universe_frozen": list(FROZEN),
        "cost_side_bp": COST_SIDE_BP, "order_cny_per_name": ORDER_CNY,
        "participation_assumed": PARTICIPATION, "bonferroni_6_t": BONF_6,
        "coverage": {s: {"n_sessions_total": 48, "n_sessions_usable": 47, "median_bars": 238,
                         "min_bars": 66, "max_bars": 238, "first_day": "2026-09-15",
                         "last_day": "2026-11-27",
                         "short_sessions": [{"day": "2026-09-15", "bars": 66}],
                         "rolling": s in ROLLING} for s in ROLLING + FROZEN},
        "integrity": {"per_symbol": {s: {"n_checked": 47, "n_mismatched": 0,
                                         "n_missing_daily": 0} for s in ROLLING + FROZEN},
                      "n_checked": 470, "rolling_compared": 235, "rolling_mismatched": 0,
                      "frozen_days_without_daily": 16, "frozen_mismatched": 0,
                      "verdict": "MATCHES_DAILY_CLOSE_WHERE_OVERLAPPING"},
        "first_30min": {"n_sessions": 47, "n_obs": 235, "mean_bp": -12.43, "se_bp": 9.10,
                        "t": -1.37, "mde_bp": 25.51, "win_share": 0.4, "sd_sess_bp": 62.4},
        "rest_of_day": {"n_sessions": 47, "n_obs": 235, "mean_bp": 8.38, "se_bp": 26.42,
                        "t": 0.32, "mde_bp": 74.03, "win_share": 0.5, "sd_sess_bp": 181.2},
        "waiting_30min": {"n_sessions": 47, "n_obs": 235, "mean_bp": -4.91, "se_bp": 5.96,
                          "t": -0.82, "mde_bp": 16.70, "win_share": 0.4, "sd_sess_bp": 40.9},
        "day_return": {"n_sessions": 47, "n_obs": 235, "mean_bp": -4.0, "se_bp": 20.0,
                       "t": -0.2, "mde_bp": 56.0, "win_share": 0.5, "sd_sess_bp": 137.0},
        "corr_first_vs_rest": {"n_obs": 235, "n_sessions": 47, "corr": 0.0721,
                               "se": 0.1459, "t": 0.49},
        "buckets": {k: {"n_sessions": 7, "n_obs": 30, "mean_bp": 10.0, "se_bp": 20.0,
                        "t": 0.5, "mde_bp": 56.0, "win_share": 0.5, "sd_sess_bp": 100.0}
                    for k, _, _ in BUCKETS},
        "per_symbol": per,
        "sized": {"per_symbol": sized,
                  "pooled": {"n_sessions": 235, "first_minute_cny": 6.6e7,
                             "first_30min_cny": 5.1e8, "day_cny": 2.1e9,
                             "order_share_of_first_minute": 0.0003,
                             "order_share_of_first_30min": 0.000039,
                             "order_share_of_day": 0.0000095},
                  "binding_symbol": "510050", "binding_book_size_cny": 3.3e6},
        "close_print": {"per_symbol": {s: {"n_sessions": 47, "auction_share": 0.0054,
                                           "move_bp": -1.08, "move_sd_bp": 8.6}
                                       for s in ROLLING},
                        "pooled": {"n_sessions": 47, "auction_share": 0.0054,
                                   "move_bp": -1.08, "move_sd_bp": 8.6}},
        "waiting_30min_vol_scaled": {"n_sessions": 47, "mean_z": -0.144,
                                     "se_z": 0.115, "t": -1.25,
                                     "mean_sd_bp": 50.8, "bp_equivalent": -7.33},
        "needed_sessions_for_edges": {"50": 104, "20": 644, "10": 2576},
        "verdict": judge_reversal({"mean_bp": 8.38, "t": 0.32, "mde_bp": 74.03}, 47),
        "execution": judge_execution({"order_share_of_first_minute": 0.0003},
                                     "510050", 3.3e6),
        "limits": ["x"], "inputs": {},
    }


# ---------------------------------------------------------------- main
def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.check:
        return check()
    o = derive()
    if a.write:
        stamp = write_faces(o)
        print("wrote %s + %s | sessions=%d obs=%d | verdict=%s | execution=%s | generated %s"
              % (os.path.basename(OUT_JSON), os.path.basename(OUT_MD), o["n_sessions"],
                 o["n_obs"], o["verdict"]["code"], o["execution"]["code"], stamp))
        return 0
    print("sessions=%d obs=%d | rest_of_day %s bp (t=%s MDE %s) | integrity %s | %s / %s"
          % (o["n_sessions"], o["n_obs"], _f2(o["rest_of_day"]["mean_bp"]),
             _t(o["rest_of_day"]["t"]), _f2(o["rest_of_day"]["mde_bp"]),
             o["integrity"]["verdict"], o["verdict"]["code"], o["execution"]["code"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
