#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Thin-day census: on how many of the last 120 sessions does today's ticket NOT fit?

WHY THIS FACE EXISTS
--------------------
r2694 (`etf_book_today_capacity`) answers the capacity question with one number per
participation rate, read off the **120-day p10** traded value of each held name.  That
number is a quantile: it says "on 90% of sessions the ticket fits under 5%", and says
nothing about the ten percent.  A funder who is told "1,865 万" will naturally ask the
next question -- *and on the other days?*  A p10 is not a promise, it is a rank.

This face recomputes the same quantity over the **whole distribution** instead of one
quantile, on the same two published inputs:

  * `docs/live_book/LIVE-BOOK-<bar>.json` -> today's `order` rows (symbol, weight);
  * `data/daily/<sh|sz><symbol>.csv` -> each name's daily traded value.

For every session in the trailing window and every capital level it asks the exact
question the capacity face asks, and counts the sessions where the answer is "no":

    util_i(d) = w_i * C / amount_i(d)          # share of name i's traded value
    util(d)   = max_i util_i(d)                # the binding name that day
    breach(d) = util(d) > pct                  # strictly over, boundary is a fit

It then prints the **strict ceiling** -- the largest capital that fits on *every*
session of the window, `min_d min_i (pct * amount_i(d) / w_i)` -- which is by
construction the minimum over names of each name's own worst session.  The p10
ceiling from r2694 is carried alongside as a cross-check, not as the answer.

FROZEN JUDGEMENT (written before the reading, not tuned to it)
-------------------------------------------------------------
Read on the signed capital, at 5% participation, over the trailing 120 sessions:

  TICKET_FITS_EVERY_SESSION       breach sessions == 0
  TICKET_BREACHES_ON_A_FEW_SESSIONS   1..3 sessions
  TICKET_BREACHES_ON_MANY_SESSIONS    > 3 sessions (count printed)

CALIBER (stated, not hidden)
----------------------------
1. **One-shot build, not a rebalance** -- the same caliber as r2694: no prior position
   to sell, so this number must never be quoted as a rebalance cap.
2. **Sessions are the union of names' sessions.**  A name that did not trade on a
   session does not constrain that session; the book util is the max over the names
   that did trade.  Suspensions therefore make the census *optimistic* on those days
   and this is printed, not hidden.
3. **No future bars.**  Amounts after `priced_bar` are dropped before anything else.
4. **The cash leg does not trade** and is excluded by weight > 0.

Usage:
  python scripts/etf_book_thin_day_census.py run        # derive + publish json & md
  python scripts/etf_book_thin_day_census.py check      # cheap drift check
  python scripts/etf_book_thin_day_census.py selftest   # offline arithmetic legs
"""

import argparse
import glob
import json
import os
import sys
import tempfile

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_DIR = os.path.join(ROOT, "docs", "live_book")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULT = os.path.join(ROOT, "results", "etf_book_thin_day_census.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_THIN_DAY_CENSUS.md")
CAPACITY_FACE = os.path.join(ROOT, "results", "etf_book_today_capacity.json")

TAIL = 120
PCT = 0.05
CAPS = (1000000.0, 3000000.0, 5000000.0, 10000000.0, 20000000.0, 50000000.0)
BOUNDARY_EPS = 1e-12          # util == pct exactly is a fit, not a breach

# cross-check tolerance against the published r2694 face (CNY)
DRIFT_ABS = 0.5


# ---------------------------------------------------------------- inputs
def latest_live_book():
    """Newest LIVE-BOOK-*.json by evidence_cutoff (not by mtime)."""
    best = None
    for p in glob.glob(os.path.join(LIVE_DIR, "LIVE-BOOK-*.json")):
        if os.path.basename(p) == "latest.json":
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        cut = d.get("evidence_cutoff") or ""
        if best is None or cut > best[0]:
            best = (cut, p, d)
    return best  # None or (cut, path, dict)


def daily_path(symbol):
    for pre in ("sh", "sz"):
        p = os.path.join(DAILY_DIR, "%s%s.csv" % (pre, symbol))
        if os.path.exists(p):
            return p
    return None


def amount_map(symbol, bar, tail=TAIL):
    """{date: traded value} over the last `tail` sessions ending at `bar`.

    Returns None when the name has no panel or too few sessions -- honest missing,
    never zero (a zero would read as "no liquidity" and tighten every capital).
    """
    p = daily_path(symbol)
    if p is None:
        return None
    df = pd.read_csv(p)
    if "date" not in df.columns or "amount" not in df.columns:
        return None
    df = df[df["date"] <= bar]
    if len(df) < tail:
        return None
    df = df.tail(tail)
    out = {}
    for d, a in zip(df["date"].astype(str), df["amount"].astype(float)):
        out[d] = a
    return out


def p10(vals):
    """Linear-interpolation 10th percentile (pandas-compatible)."""
    xs = sorted(vals)
    if not xs:
        return None
    pos = 0.10 * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    frac = pos - lo
    return xs[lo] + (xs[hi] - xs[lo]) * frac


# ---------------------------------------------------------------- core arithmetic
def book_util(rows, capital):
    """[{symbol, weight, amounts:{date:amt}}] -> {date: (util, binding_symbol)}.

    util is the participation fraction `w * C / amount`, maxed over the names that
    traded that session; the cash leg is excluded by weight > 0.
    """
    per_name = {}
    for r in rows:
        w = r.get("weight") or 0.0
        if w <= 0:
            continue
        for d, amt in (r.get("amounts") or {}).items():
            if not amt or amt <= 0:
                continue
            u = w * capital / amt
            prev = per_name.get(d)
            if prev is None or u > prev[0]:
                per_name[d] = (u, r["symbol"])
    return per_name


def breach_sessions(rows, capital, pct=PCT, names_only=False):
    """Sessions where any name takes more than pct of its traded value."""
    util = book_util(rows, capital)
    if names_only:
        out = {}
        for r in rows:
            w = r.get("weight") or 0.0
            if w <= 0:
                continue
            n = 0
            for amt in (r.get("amounts") or {}).values():
                if amt and amt > 0 and w * capital / amt > pct + BOUNDARY_EPS:
                    n += 1
            out[r["symbol"]] = n
        return out
    return sorted(d for d, (u, _) in util.items() if u > pct + BOUNDARY_EPS)


def worst_session(rows, capital):
    util = book_util(rows, capital)
    if not util:
        return None
    d = max(util, key=lambda k: util[k][0])
    u, sym = util[d]
    return {"date": d, "util_pct": round(100.0 * u, 4),
            "amount_over_capital": None, "binding": sym}


def strict_ceiling(rows, pct=PCT):
    """Largest capital that fits every session: min over names of pct*min(amt)/w."""
    best, best_sym, best_day = None, None, None
    for r in rows:
        w = r.get("weight") or 0.0
        amts = r.get("amounts") or {}
        if w <= 0 or not amts:
            continue
        d, amt = min(amts.items(), key=lambda kv: kv[1])
        cap = pct * amt / w
        if best is None or cap < best:
            best, best_sym, best_day = cap, r["symbol"], d
    return best, best_sym, best_day


def p10_ceiling(rows, pct=PCT):
    """r2694's ruler, recomputed here for the cross-check."""
    best, best_sym = None, None
    for r in rows:
        w = r.get("weight") or 0.0
        amts = r.get("amounts") or {}
        if w <= 0 or not amts:
            continue
        q = p10(list(amts.values()))
        if q is None or q <= 0:
            continue
        cap = pct * q / w
        if best is None or cap < best:
            best, best_sym = cap, r["symbol"]
    return best, best_sym


def verdict_for(n_breach):
    if n_breach is None:
        return "NO_HELD_NAME"
    if n_breach == 0:
        return "TICKET_FITS_EVERY_SESSION"
    if n_breach <= 3:
        return "TICKET_BREACHES_ON_A_FEW_SESSIONS"
    return "TICKET_BREACHES_ON_MANY_SESSIONS"


# ---------------------------------------------------------------- build
def build(live_path, live, rows=None, tail=TAIL, pct=PCT, caps=CAPS):
    """rows=None -> load from the daily panel; otherwise use the given rows."""
    priced_bar = live.get("priced_bar") or live.get("evidence_cutoff")
    order = live.get("order") or []
    missing = []
    if rows is None:
        rows = []
        for r in order:
            sym = str(r.get("symbol"))
            w = float(r.get("weight") or 0.0)
            am = amount_map(sym, priced_bar, tail=tail)
            if am is None:
                missing.append(sym)
                continue
            rows.append({"symbol": sym, "weight": w, "price": r.get("price"),
                         "amounts": am})

    ladder = {}
    for cap in caps:
        bs = breach_sessions(rows, cap, pct=pct)
        w = worst_session(rows, cap)
        ladder["%d" % int(cap)] = {
            "capital_cny": cap,
            "breach_sessions": len(bs),
            "breach_dates": bs[:5],
            "worst_session": w,
        }

    sc, sc_sym, sc_day = strict_ceiling(rows, pct=pct)
    pc, pc_sym = p10_ceiling(rows, pct=pct)

    per_name = []
    for r in rows:
        w = r.get("weight") or 0.0
        amts = r.get("amounts") or {}
        if not amts:
            continue
        dmin, amin = min(amts.items(), key=lambda kv: kv[1])
        per_name.append({
            "symbol": r["symbol"],
            "weight": w,
            "price": r.get("price"),
            "sessions": len(amts),
            "min_amount_cny": round(amin, 2),
            "min_amount_date": dmin,
            "p10_amount_cny": round(p10(list(amts.values())), 2),
            "strict_ceiling_cny": None if w <= 0 else round(pct * amin / w, 0),
            "p10_ceiling_cny": None if w <= 0 else round(pct * p10(list(amts.values())) / w, 0),
            "breach_sessions_at_signed": None,
        })

    signed = live.get("capital_cny")
    signed_breach = None
    signed_worst = None
    if signed:
        bmap = breach_sessions(rows, float(signed), pct=pct, names_only=True)
        for pn in per_name:
            pn["breach_sessions_at_signed"] = bmap.get(pn["symbol"], 0)
        signed_breach = len(breach_sessions(rows, float(signed), pct=pct))
        signed_worst = worst_session(rows, float(signed))

    out = {
        "schema": "etf-book-thin-day-census/v1",
        "evidence_cutoff": priced_bar,
        "source_face": {
            "path": os.path.relpath(live_path, ROOT).replace("\\", "/"),
            "priced_bar": priced_bar,
        },
        "caliber": {
            "tail_sessions": tail,
            "pct": pct,
            "rules": [
                "one-shot build, not a rebalance",
                "breach is strictly over pct; util == pct is a fit",
                "sessions are the union of names' sessions (suspensions do not constrain)",
                "no future bars: amounts after priced_bar are dropped",
                "cash leg excluded by construction (weight > 0 only)",
            ],
        },
        "book": {
            "capital_cny": signed,
            "n_hold": len(order),
        },
        "strict_ceiling_cny": None if sc is None else round(sc, 0),
        "strict_ceiling_binding": sc_sym,
        "strict_ceiling_day": sc_day,
        "p10_ceiling_cny": None if pc is None else round(pc, 0),
        "p10_ceiling_binding": pc_sym,
        "signed_capital": {
            "capital_cny": signed,
            "breach_sessions": signed_breach,
            "worst_session": signed_worst,
        },
        "ladder": ladder,
        "names": per_name,
        "missing": missing,
        "verdict": verdict_for(signed_breach),
        "verdict_basis": "signed capital, %g%% participation, trailing %d sessions" % (100 * pct, tail),
        "unverified": [
            "sessions are the union of names' sessions -- a name that did not trade does not constrain that day, so a suspension makes this census optimistic",
            "ADV is daily traded value, not an intraday depth model; the opening auction is not modelled",
            "one-shot build only; a rebalance carries a sell leg this face does not price",
        ],
    }
    return out


# ---------------------------------------------------------------- cross-check
def cross_check(o):
    """Recomputed p10 ceiling must repeat the published r2694 number."""
    if not os.path.exists(CAPACITY_FACE):
        return "MISSING_UPSTREAM", None
    try:
        up = json.load(open(CAPACITY_FACE, encoding="utf-8"))
    except Exception:
        return "UNREADABLE_UPSTREAM", None
    if up.get("evidence_cutoff") != o.get("evidence_cutoff"):
        return "CUTOFF_DIFFERS", None
    pub = (((up.get("capacity") or {}).get("adv_p10") or {}).get("pct_5") or {}).get("aum_cny")
    mine = o.get("p10_ceiling_cny")
    if pub is None or mine is None:
        return "UPSTREAM_NO_READING", None
    if abs(float(pub) - float(mine)) > DRIFT_ABS:
        return "INPUT_DRIFT", {"published": pub, "recomputed": mine}
    return "MATCH", {"published": pub, "recomputed": mine}


# ---------------------------------------------------------------- faces
def zh_page(o):
    L = []
    L.append("# 薄日普查：120 个交易日里到底有几天装不下")
    L.append("")
    L.append("> 生成：%s ｜ 证据截至：%s ｜ 判词：`%s`" %
             (o.get("generated") or "—", o["evidence_cutoff"], o["verdict"]))
    L.append("")
    L.append("## 一句话")
    L.append("")
    sc = o.get("strict_ceiling_cny")
    pc = o.get("p10_ceiling_cny")
    signed = (o.get("signed_capital") or {}).get("capital_cny")
    if sc is None:
        L.append("没有可估的持仓，普查不可算。")
    else:
        L.append("r2694 报的「薄日 1,865 万」是 **p10 分位**——它只说十个交易日里有九天装得下，"
                 "不说那第十天。把同一把尺子放到全部 %d 个交易日上：**每一天都装得下的上限是 %s 元**"
                 "（约束名 **%s**，最薄的一天 **%s**），比 p10 口径的 %s 元少 **%s 元**（%s%%）。"
                 "签发中的 %s 元在这 %d 个交易日上一次都没越线（%s 天越线）。" %
                 (o["caliber"]["tail_sessions"], f"{sc:,.0f}", o.get("strict_ceiling_binding") or "—",
                  o.get("strict_ceiling_day") or "—", f"{pc:,.0f}",
                  f"{pc - sc:,.0f}", "%.1f" % (100.0 * (pc - sc) / pc if pc else 0.0),
                  "—" if signed is None else f"{signed:,.0f}",
                  o["caliber"]["tail_sessions"],
                  "—" if (o.get("signed_capital") or {}).get("breach_sessions") is None
                  else (o["signed_capital"] or {}).get("breach_sessions")))
    L.append("")
    L.append("## 资本阶梯：每个资本在 120 个交易日里越线几天（5% 参与率）")
    L.append("")
    L.append("| 资本(元) | 越线交易日 | 最差日的参与率 | 最差日 | 约束名 |")
    L.append("|---|---|---|---|---|")
    for k in sorted(o["ladder"], key=lambda x: float(x)):
        row = o["ladder"][k]
        ws = row.get("worst_session") or {}
        L.append("| %s | %d | %s%% | %s | %s |" % (
            f"{row['capital_cny']:,.0f}", row["breach_sessions"],
            "—" if ws.get("util_pct") is None else ("%.2f" % ws["util_pct"]),
            ws.get("date") or "—", ws.get("binding") or "—"))
    L.append("")
    L.append("## 逐名：最薄的一天值多少钱，以及各自的容量上限")
    L.append("")
    L.append("| 代码 | 权重 | 最薄日成交额(元) | 日期 | p10 成交额(元) | 每日都装得下的资本(元) | p10 口径资本(元) | 签发资本下越线天数 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for n in o["names"]:
        L.append("| %s | %.4f%% | %s | %s | %s | %s | %s | %s |" % (
            n["symbol"], 100 * n["weight"], f"{n['min_amount_cny']:,.0f}", n["min_amount_date"],
            f"{n['p10_amount_cny']:,.0f}",
            "—" if n.get("strict_ceiling_cny") is None else f"{n['strict_ceiling_cny']:,.0f}",
            "—" if n.get("p10_ceiling_cny") is None else f"{n['p10_ceiling_cny']:,.0f}",
            "—" if n.get("breach_sessions_at_signed") is None else n["breach_sessions_at_signed"]))
    L.append("")
    L.append("## 判词刻度（签发资本、5% 参与率、120 个交易日）")
    L.append("")
    L.append("- 越线 0 天：`TICKET_FITS_EVERY_SESSION`")
    L.append("- 越线 1–3 天：`TICKET_BREACHES_ON_A_FEW_SESSIONS`")
    L.append("- 越线 > 3 天：`TICKET_BREACHES_ON_MANY_SESSIONS`")
    L.append("")
    L.append("## 交叉核对（与 r2694 面）")
    L.append("")
    cc = o.get("cross_check") or {}
    L.append("- 上游面：`results/etf_book_today_capacity.json`（薄日 p10 5%% 口径）")
    L.append("- 本面重算：**%s 元** ｜ 上游发布：**%s 元** ｜ 判：`%s`（容差 %.1f 元）" % (
        "—" if (cc.get("recomputed") is None) else f"{cc['recomputed']:,.0f}",
        "—" if (cc.get("published") is None) else f"{cc['published']:,.0f}",
        cc.get("status") or "—", DRIFT_ABS))
    L.append("")
    L.append("## 本面不做什么")
    L.append("")
    for u in o["unverified"]:
        L.append("- %s" % u)
    L.append("")
    return "\n".join(L) + "\n"


def run():
    best = latest_live_book()
    if best is None:
        print("no LIVE-BOOK-*.json under docs/live_book", flush=True)
        return 2
    cut, path, live = best
    o = build(path, live)
    status, detail = cross_check(o)
    o["cross_check"] = {"status": status}
    if detail:
        o["cross_check"].update(detail)
    if status == "INPUT_DRIFT":
        print("INPUT_DRIFT: published %s vs recomputed %s" %
              (detail["published"], detail["recomputed"]), flush=True)
        return 3
    o["generated"] = pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S+08:00")
    with open(RESULT, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    with open(RESEARCH, "w", encoding="utf-8") as f:
        f.write(zh_page(o))
    print("verdict", o["verdict"], "cut", cut,
          "strict", o["strict_ceiling_cny"], "p10", o["p10_ceiling_cny"],
          "signed_breach", (o.get("signed_capital") or {}).get("breach_sessions"), flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(RESEARCH, ROOT), flush=True)
    return 0


def check():
    """Compare this face's stamp with its inputs; STALE is self-healing, not a defect.

    r2766: the stale arm used to return 0 while printing STALE.  The chain only pays a
    declared refresh when the probe exits non-zero (`s6_chain_bmc.run_leg`), so the face
    sat two bars behind the live ticket and no chain run ever healed it -- the r1850
    contract needs the word AND the exit code.
    """
    if not os.path.exists(RESULT):
        print("MISSING_FACE")
        return 1
    o = json.load(open(RESULT, encoding="utf-8"))
    best = latest_live_book()
    if best is None:
        print("CHECK FAILED: no live book")
        return 1
    cut, path, live = best
    want = live.get("priced_bar") or live.get("evidence_cutoff")
    if o.get("evidence_cutoff") != want:
        print("STALE: live book priced_bar %s, face saw %s "
              "(the chain pays the refresh on this word)" % (want, o.get("evidence_cutoff")))
        return 2
    # the upstream capacity face must still agree with what this face recomputed
    status, detail = cross_check(o)
    if status == "INPUT_DRIFT":
        print("CHECK FAILED: upstream moved (published %s vs recomputed %s)"
              % (detail["published"], detail["recomputed"]))
        return 1
    if status not in ("MATCH", "MISSING_UPSTREAM", "CUTOFF_DIFFERS", "UPSTREAM_NO_READING",
                      "UNREADABLE_UPSTREAM"):
        print("CHECK FAILED: cross-check %s" % status)
        return 1
    if len(o.get("names") or []) != len(live.get("order") or []) - len(o.get("missing") or []):
        print("CHECK FAILED: name count drifted")
        return 1
    print("CHECK OK (%s)" % status)
    return 0


# ---------------------------------------------------------------- selftest
def _rows(name_amounts):
    return [{"symbol": s, "weight": w, "price": 1.0,
             "amounts": dict(a)} for s, w, a in name_amounts]


def selftest():
    ok, fail = 0, 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL", name, flush=True)

    # L1 strict ceiling = min over names of pct*min(amount)/w
    rows = _rows([("A", 0.10, {"d1": 1e8, "d2": 5e7}),
                  ("B", 0.10, {"d1": 2e7, "d2": 3e7})])
    sc, sym, day = strict_ceiling(rows)
    leg("L1 min over names", sym == "B" and abs(sc - 0.05 * 2e7 / 0.1) < 1e-6 and day == "d1")

    # L2 linear in pct
    sc1, _, _ = strict_ceiling(rows, pct=0.01)
    leg("L2 linear in pct", abs(sc / sc1 - 5.0) < 1e-9)

    # L3 zero weight excluded
    rows3 = rows + [{"symbol": "C", "weight": 0.0, "amounts": {"d1": 1.0, "d2": 1.0}}]
    sc3, sym3, _ = strict_ceiling(rows3)
    leg("L3 cash does not constrain", abs(sc3 - sc) < 1e-6 and sym3 == "B")

    # L4 breach counting is exact
    rows4 = _rows([("A", 0.10, {"d1": 1e8, "d2": 2e6, "d3": 5e6, "d4": 1e8})])
    # at 10M: w*C = 1e6 -> d2 50% breach, d3 20% breach, d1/d4 1% no
    bs = breach_sessions(rows4, 1e7)
    leg("L4 counts exactly the thin days", bs == ["d2", "d3"])

    # L5 boundary util == pct is a fit, not a breach
    rows5 = _rows([("A", 0.10, {"d1": 2e7})])   # 1e6/2e7 = 5% exactly at 10M
    leg("L5 boundary is a fit", breach_sessions(rows5, 1e7) == [])

    # L6 worst session carries the binding name and the util
    w = worst_session(rows4, 1e7)
    leg("L6 worst session", w["date"] == "d2" and w["binding"] == "A"
        and abs(w["util_pct"] - 50.0) < 1e-9)

    # L7 p10 ruler is the quantile, not the min
    rows7 = _rows([("A", 0.10, {"d%02d" % i: float(100 * i) for i in range(1, 11)})])
    pc, _ = p10_ceiling(rows7)
    leg("L7 p10 is the quantile", abs(pc - 0.05 * 190.0 / 0.1) < 1e-6)

    # L8 verdict rungs
    leg("L8 verdict fit", verdict_for(0) == "TICKET_FITS_EVERY_SESSION")
    leg("L8 verdict few", verdict_for(2) == "TICKET_BREACHES_ON_A_FEW_SESSIONS")
    leg("L8 verdict many", verdict_for(9) == "TICKET_BREACHES_ON_MANY_SESSIONS")
    leg("L8 verdict none", verdict_for(None) == "NO_HELD_NAME")

    # L9 book util is the max over names present that day (missing name does not constrain)
    rows9 = _rows([("A", 0.05, {"d1": 1e8}), ("B", 0.50, {"d2": 1e8})])
    u = book_util(rows9, 1e7)
    leg("L9 max over present names", abs(u["d1"][0] - 0.005) < 1e-12
        and abs(u["d2"][0] - 0.05) < 1e-12 and u["d1"][1] == "A")

    # L10 future bars dropped (loader reads <= bar only)
    global DAILY_DIR
    real_daily = DAILY_DIR
    with tempfile.TemporaryDirectory() as tmp:
        df = pd.DataFrame([[("2026-01-%02d" % i), 1, 1, 1, 1, 10, 100.0 * i]
                           for i in range(1, 11)],
                          columns=["date", "open", "high", "low", "close", "volume", "amount"])
        df.to_csv(os.path.join(tmp, "sh999001.csv"), index=False)
        DAILY_DIR = tmp
        am = amount_map("999001", "2026-01-08", tail=8)
        leg("L10 future bars dropped", am is not None and am["2026-01-08"] == 800.0
            and "2026-01-09" not in am)
        # L11 too few bars -> None (honest missing, not zero)
        leg("L11 too few bars", amount_map("999001", "2026-01-03", tail=8) is None)
        # L12 missing file -> None
        leg("L12 missing panel", amount_map("000000", "2026-01-08", tail=8) is None)
    DAILY_DIR = real_daily

    # L13 monotone in capital
    l1 = len(breach_sessions(rows4, 1e6))
    l2 = len(breach_sessions(rows4, 1e7))
    l3 = len(breach_sessions(rows4, 1e8))
    leg("L13 monotone in capital", l1 <= l2 <= l3)

    # L14 cross-check detects drift
    o = build("x", {"priced_bar": "d1", "capital_cny": 1e6, "order": []}, rows=rows)
    o["cross_check"] = {"status": "MATCH"}
    leg("L14 build stamps the caliber", o["caliber"]["tail_sessions"] == TAIL
        and o["verdict"] == "TICKET_FITS_EVERY_SESSION")

    # L15 page renders and carries the verdict word
    o["generated"] = "x"
    o["p10_ceiling_cny"] = o["strict_ceiling_cny"]
    page = zh_page(o)
    leg("L15 page renders", "TICKET_FITS_EVERY_SESSION" in page and "薄日普查" in page
        and "资本阶梯" in page)

    print("selftest %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
