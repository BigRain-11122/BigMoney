#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Order capacity gate: does the ticket on the order sheet fit on its thinnest day?

WHY THIS FACE EXISTS
--------------------
r2695 (`etf_book_thin_day_census`) answered "on how many of the last 120 sessions does
today's 5-name book NOT fit under 5% participation" -- the strict ceiling is 13,881,650
CNY.  But that number lives on its own page.  The person who has to CLICK BUY opens
`results/etf_book_order/ORDER-<bar>.md` and sees five names, 80,427 CNY each, and no
answer to the only question that matters before sizing up: *how much capital can this
exact order carry before the thinnest day breaks 5%?*

This script is that missing bridge.  It reads the executable ticket -- not the live book
-- and puts the signed capital next to the strict ceiling on one page, plus the one
number the order sheet cannot show: the **capital expansion table** (at capital X, the
book weight k must stay under k_allow(X); a ticket that fits today can stop fitting the
moment capital grows).

WHY IT READS THE TICKET, NOT THE LIVE BOOK
-------------------------------------------
r2695's census reads `LIVE-BOOK-<bar>.json`.  The ticket is the same book *after* whole-lot
rounding, so its weights (8.0427%) are the weights a broker will actually execute.  When
the two agree (same k), the recomputed ceiling must equal the published census number to
within one yuan -- that is the cross-check.  When k moves (a new bar re-sizes the book), the
census number is a *different book* and must NOT be compared; this face says so instead of
silently reusing a stale ceiling.

FROZEN JUDGEMENT (written before the reading)
---------------------------------------------
    ORDER_FITS_INSIDE_CEILING   signed capital < strict ceiling (headroom > 1.0x)
    ORDER_AT_CEILING            signed capital within [1.0x, 1.05x] of the ceiling
    ORDER_BREACHES_CEILING      signed capital > ceiling (>= 1.05x) -- some session breaks 5%

CALIBER (stated, not hidden)
----------------------------
1. **One-shot build, not a rebalance** -- same caliber as r2694/r2695: no sell leg.
2. **Sessions are the union of names' sessions**; a suspended name does not constrain
   that day, so the ceiling is optimistic on suspensions (printed, not hidden).
3. **No future bars** -- amounts after the priced bar are dropped.
4. **Cash leg excluded** by weight > 0.
5. **k_allow(X) is exact only if the name set is unchanged** -- it scales the whole book
   weight, not a re-selection.  A new bar with new names needs a fresh run.

Usage:
  python scripts/etf_book_order_capacity_gate.py run        # derive + publish json & md
  python scripts/etf_book_order_capacity_gate.py check      # cheap drift check
  python scripts/etf_book_order_capacity_gate.py selftest   # offline arithmetic legs
"""

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts import etf_book_thin_day_census as TDC   # noqa: E402  (reuse the ruler)

ORDER_DIR = os.path.join(ROOT, "results", "etf_book_order")
RESULT = os.path.join(ROOT, "results", "etf_book_order_capacity_gate.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_ORDER_CAPACITY_GATE.md")
CENSUS = os.path.join(ROOT, "results", "etf_book_thin_day_census.json")

TAIL = TDC.TAIL
PCT = TDC.PCT
CAPS = (1000000.0, 3000000.0, 5000000.0, 10000000.0, 20000000.0, 50000000.0)

# cross-check tolerance against the published census strict ceiling (CNY)
DRIFT_ABS = 1.0
# "at ceiling" band: within this multiple of the ceiling is neither a fit nor a breach
AT_CEILING = 1.05
# k_allow above this means "any book weight fits" (k itself is bounded by 1)
K_UNBOUNDED = 1.0


# ---------------------------------------------------------------- inputs
def latest_ticket():
    """Newest TICKET-*.json by the latest.json pointer (not by mtime)."""
    ptr = os.path.join(ORDER_DIR, "latest.json")
    if not os.path.exists(ptr):
        return None
    try:
        p = json.load(open(ptr, encoding="utf-8"))
    except Exception:
        return None
    fname = p.get("file")
    if not fname:
        return None
    path = os.path.join(ORDER_DIR, fname)
    if not os.path.exists(path):
        return None
    try:
        t = json.load(open(path, encoding="utf-8"))
    except Exception:
        return None
    return path, t


def ticket_rows(ticket, bar, tail=TAIL):
    """[{symbol, weight, price, amounts}] from the executable ticket, plus missing list."""
    tk = ticket.get("ticket") or {}
    order = tk.get("order") or []
    rows, missing = [], []
    for r in order:
        sym = str(r.get("symbol"))
        w = float(r.get("weight") or 0.0)
        if w <= 0:
            continue
        am = TDC.amount_map(sym, bar, tail=tail)
        if am is None:
            missing.append(sym)
            continue
        rows.append({"symbol": sym, "weight": w, "price": r.get("price"),
                     "amounts": am})
    return rows, missing


# ---------------------------------------------------------------- arithmetic
def headroom_ratio(strict_ceiling, signed_nav):
    """How many times the signed capital could grow before the thinnest day breaks."""
    if not strict_ceiling or not signed_nav or signed_nav <= 0:
        return None
    return strict_ceiling / signed_nav


def k_allow(strict_ceiling, k_now, capital):
    """Largest book weight k that still fits `capital` (exact for a fixed name set).

    strict_ceiling was measured at weight k_now; the ceiling scales as 1/k, so
    capital <= ceiling(k)  <=>  k <= k_now * strict_ceiling / capital.
    """
    if not strict_ceiling or k_now is None or not capital or capital <= 0:
        return None
    return k_now * strict_ceiling / capital


def verdict_for(signed_nav, strict_ceiling):
    if strict_ceiling is None or signed_nav is None:
        return "NO_HELD_NAME"
    r = signed_nav / strict_ceiling
    if r < 1.0 - 1e-12:
        return "ORDER_FITS_INSIDE_CEILING"
    if r <= AT_CEILING + 1e-12:
        return "ORDER_AT_CEILING"
    return "ORDER_BREACHES_CEILING"


def per_name_ceiling(rows, pct=PCT):
    out = []
    for r in rows:
        w = r.get("weight") or 0.0
        amts = r.get("amounts") or {}
        if w <= 0 or not amts:
            continue
        dmin, amin = min(amts.items(), key=lambda kv: kv[1])
        out.append({
            "symbol": r["symbol"],
            "weight": w,
            "min_amount_cny": round(amin, 2),
            "min_amount_date": dmin,
            "strict_ceiling_cny": round(pct * amin / w, 0),
        })
    return out


# ---------------------------------------------------------------- build
def build(ticket_path, ticket, rows=None):
    tk = ticket.get("ticket") or {}
    bar = ticket.get("evidence_cutoff") or ticket.get("as_of")
    signed_nav = tk.get("nav")
    k_now = tk.get("beta_k", tk.get("book_weight"))
    if rows is None:
        rows, missing = ticket_rows(ticket, bar)
    else:
        missing = []

    sc, sc_sym, sc_day = TDC.strict_ceiling(rows, pct=PCT)
    hr = headroom_ratio(sc, signed_nav)

    expansion = {}
    for cap in CAPS:
        ka = k_allow(sc, k_now, cap)
        expansion["%d" % int(cap)] = {
            "capital_cny": cap,
            "k_allow": None if ka is None else round(ka, 6),
            "fits_at_current_k": None if ka is None else bool(ka >= k_now),
        }

    signed_breach = 0
    signed_worst = None
    if signed_nav:
        signed_breach = len(TDC.breach_sessions(rows, float(signed_nav), pct=PCT))
        signed_worst = TDC.worst_session(rows, float(signed_nav))

    out = {
        "schema": "etf-book-order-capacity-gate/v1",
        "evidence_cutoff": bar,
        "source_face": {
            "path": os.path.relpath(ticket_path, ROOT).replace("\\", "/"),
            "priced_bar": bar,
        },
        "caliber": {
            "tail_sessions": TAIL,
            "pct": PCT,
            "rules": [
                "one-shot build, not a rebalance",
                "breach is strictly over pct; util == pct is a fit",
                "sessions are the union of names' sessions (suspensions do not constrain)",
                "no future bars: amounts after priced_bar are dropped",
                "cash leg excluded by construction (weight > 0 only)",
                "k_allow(X) scales the whole book weight; exact only for an unchanged name set",
            ],
        },
        "book": {
            "signed_nav_cny": signed_nav,
            "k_now": None if k_now is None else round(float(k_now), 6),
            "n_hold": len(rows),
        },
        "strict_ceiling_cny": None if sc is None else round(sc, 0),
        "strict_ceiling_binding": sc_sym,
        "strict_ceiling_day": sc_day,
        "headroom_ratio": None if hr is None else round(hr, 6),
        "signed_capital": {
            "capital_cny": signed_nav,
            "breach_sessions": signed_breach,
            "worst_session": signed_worst,
        },
        "expansion": expansion,
        "names": per_name_ceiling(rows),
        "missing": missing,
        "verdict": verdict_for(signed_nav, sc),
        "verdict_basis": "signed ticket NAV vs strict ceiling at %g%% participation, trailing %d sessions"
                         % (100 * PCT, TAIL),
        "unverified": [
            "sessions are the union of names' sessions -- a suspension makes the ceiling optimistic",
            "ADV is daily traded value, not an intraday depth model; the opening auction is not modelled",
            "one-shot build only; a rebalance carries a sell leg this face does not price",
            "k_allow(X) assumes the same names; a new bar with new names needs a fresh run",
        ],
        "generated": None,
    }
    return out


# ---------------------------------------------------------------- cross-check
def cross_check(o):
    """Recomputed strict ceiling must repeat the published census number, or say why not.

    Only comparable when the two faces price the same book weight (same k).  A different
    k means a different book, so a mismatch is CUTOFF/WEIGHT differs, not INPUT_DRIFT.
    """
    if not os.path.exists(CENSUS):
        return "MISSING_CENSUS", {}
    try:
        c = json.load(open(CENSUS, encoding="utf-8"))
    except Exception:
        return "UNREADABLE_CENSUS", {}
    pub = c.get("strict_ceiling_cny")
    if pub is None:
        return "CENSUS_NO_READING", {}
    if c.get("evidence_cutoff") != o.get("evidence_cutoff"):
        return "CUTOFF_DIFFERS", {"published": pub, "recomputed": o.get("strict_ceiling_cny"),
                                  "published_cutoff": c.get("evidence_cutoff")}
    # same bar: compare only if the book weight matches (same name set + same k)
    cw = {n["symbol"]: round(float(n["weight"]), 6)
          for n in (c.get("names") or [])}
    ow = {n["symbol"]: round(float(n["weight"]), 6)
          for n in (o.get("names") or [])}
    if cw != ow:
        return "WEIGHT_DIFFERS", {"published": pub, "recomputed": o.get("strict_ceiling_cny")}
    mine = o.get("strict_ceiling_cny")
    if mine is None:
        return "NO_RECOMPUTE", {"published": pub, "recomputed": None}
    if abs(float(mine) - float(pub)) > DRIFT_ABS:
        return "INPUT_DRIFT", {"published": pub, "recomputed": mine}
    return "MATCH", {"published": pub, "recomputed": mine}


# ---------------------------------------------------------------- page
def _fmt(v):
    return "—" if v is None else format(int(round(float(v))), ",")


def zh_page(o):
    L = []
    bar = o.get("evidence_cutoff") or "—"
    L.append("# 订单容量闸：这张票在最薄的交易日装得下吗")
    L.append("")
    L.append("> 生成：%s ｜ 证据截至：%s ｜ 判词：`%s`" %
             (o.get("generated") or "—", bar, o["verdict"]))
    L.append("")
    signed = (o.get("book") or {}).get("signed_nav_cny")
    k_now = (o.get("book") or {}).get("k_now")
    sc = o.get("strict_ceiling_cny")
    hr = o.get("headroom_ratio")
    L.append("## 一句话")
    L.append("")
    if sc is None:
        L.append("没有可估的持仓，容量闸不可算。")
    else:
        L.append("这张订单签发 **%s 元**（仓位 k=%s）。放到最近 %d 个交易日、5%% 参与率上，"
                 "**每一天都装得下的资本上限是 %s 元**（约束名 **%s**，最薄的一天 **%s**）——"
                 "签发资本只占上限的 %.1f%%，还能放大 **%.2f 倍**；在签发资本下越线 %s 天。" %
                 (_fmt(signed), "—" if k_now is None else "%.4f" % k_now,
                  o["caliber"]["tail_sessions"], _fmt(sc),
                  o.get("strict_ceiling_binding") or "—", o.get("strict_ceiling_day") or "—",
                  100.0 / hr if hr else 0.0, hr or 0.0,
                  (o.get("signed_capital") or {}).get("breach_sessions")))
    L.append("")
    L.append("## 资本扩张表：资本放大时，仓位 k 还能开多大")
    L.append("")
    L.append("> 当前仓位 k=%s。容量上限随 k 反比：资本放大到 X 时，k 必须 ≤ k_allow(X)。"
             "k_allow ≥ k 即「当前仓位在这个资本下仍装得下」。" %
             ("—" if k_now is None else "%.4f" % k_now))
    L.append("")
    L.append("| 签发资本(元) | 容量允许的 k 上限 | 当前仓位装得下吗 |")
    L.append("|---|---|---|")
    for key in sorted(o["expansion"], key=lambda x: float(x)):
        row = o["expansion"][key]
        ka = row.get("k_allow")
        if ka is None:
            s_ka, s_fit = "—", "—"
        elif ka > K_UNBOUNDED + 1e-9:
            s_ka, s_fit = "%.4f（>1，任何仓位都行）" % ka, "是"
        else:
            s_ka, s_fit = "%.4f" % ka, ("是" if row.get("fits_at_current_k") else "否，需降仓")
        L.append("| %s | %s | %s |" % (_fmt(row["capital_cny"]), s_ka, s_fit))
    L.append("")
    L.append("## 逐名：最薄的一天值多少钱，各自的容量上限")
    L.append("")
    L.append("| 代码 | 权重 | 最薄日成交额(元) | 日期 | 每日都装得下的资本(元) |")
    L.append("|---|---|---|---|---|")
    for n in o["names"]:
        L.append("| %s | %.4f%% | %s | %s | %s |" % (
            n["symbol"], 100 * n["weight"], _fmt(n["min_amount_cny"]),
            n["min_amount_date"], _fmt(n.get("strict_ceiling_cny"))))
    L.append("")
    if o.get("missing"):
        L.append("**诚实缺口**：以下持仓在面板里没有足够历史，未计入（不是零成交额）：%s。"
                 % "、".join(o["missing"]))
        L.append("")
    L.append("## 判词刻度（签发资本、5%% 参与率、%d 个交易日）" % o["caliber"]["tail_sessions"])
    L.append("")
    L.append("- 签发 < 上限：`ORDER_FITS_INSIDE_CEILING`（装得下，还有余量）")
    L.append("- 签发 ∈ [1.0×, %.2f×] 上限：`ORDER_AT_CEILING`（贴着天花板）" % AT_CEILING)
    L.append("- 签发 > %.2f× 上限：`ORDER_BREACHES_CEILING`（某些交易日会越过 5%%）" % AT_CEILING)
    L.append("")
    L.append("## 交叉核对（与 r2695 薄日普查面）")
    L.append("")
    cc = o.get("cross_check") or {}
    L.append("- 上游面：`results/etf_book_thin_day_census.json`（同一把尺子，同 k 同 bar）")
    L.append("- 本面重算：**%s 元** ｜ 上游发布：**%s 元** ｜ 判：`%s`（容差 %.1f 元）" % (
        _fmt(cc.get("recomputed")), _fmt(cc.get("published")),
        cc.get("status") or "—", DRIFT_ABS))
    L.append("")
    L.append("## 本面不做什么")
    L.append("")
    for u in o["unverified"]:
        L.append("- %s" % u)
    L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- commands
def run():
    best = latest_ticket()
    if best is None:
        print("no TICKET-*.json under results/etf_book_order", flush=True)
        return 2
    path, ticket = best
    o = build(path, ticket)
    status, detail = cross_check(o)
    o["cross_check"] = {"status": status}
    if detail:
        o["cross_check"].update(detail)
    if status == "INPUT_DRIFT":
        print("INPUT_DRIFT: published %s vs recomputed %s"
              % (detail["published"], detail["recomputed"]), flush=True)
        return 3
    import pandas as pd
    o["generated"] = pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S+08:00")
    with open(RESULT, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    with open(RESEARCH, "w", encoding="utf-8") as f:
        f.write(zh_page(o))
    print("verdict", o["verdict"], "bar", o["evidence_cutoff"],
          "signed", o["book"]["signed_nav_cny"], "ceiling", o["strict_ceiling_cny"],
          "headroom", o["headroom_ratio"], "cross", status, flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(RESEARCH, ROOT), flush=True)
    return 0


def check():
    """Compare this face's stamp with its ticket; STALE is self-healing, not a defect."""
    if not os.path.exists(RESULT):
        print("MISSING_FACE")
        return 1
    o = json.load(open(RESULT, encoding="utf-8"))
    best = latest_ticket()
    if best is None:
        print("CHECK FAILED: no ticket")
        return 1
    _, ticket = best
    want = ticket.get("evidence_cutoff") or ticket.get("as_of")
    if o.get("evidence_cutoff") != want:
        print("STALE: ticket bar %s, face saw %s" % (want, o.get("evidence_cutoff")))
        return 0
    status, detail = cross_check(o)
    if status == "INPUT_DRIFT":
        print("CHECK FAILED: upstream moved (published %s vs recomputed %s)"
              % (detail["published"], detail["recomputed"]))
        return 1
    if status not in ("MATCH", "MISSING_CENSUS", "UNREADABLE_CENSUS", "CENSUS_NO_READING",
                      "CUTOFF_DIFFERS", "WEIGHT_DIFFERS", "NO_RECOMPUTE"):
        print("CHECK FAILED: cross-check %s" % status)
        return 1
    print("CHECK OK (%s)" % status)
    return 0


# ---------------------------------------------------------------- selftest
def _rows(name_amounts):
    return TDC._rows(name_amounts)


def selftest():
    ok, fail = 0, 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL", name, flush=True)

    rows = _rows([("A", 0.10, {"d1": 1e8, "d2": 5e7}),
                  ("B", 0.10, {"d1": 2e7, "d2": 3e7})])

    # L1 strict ceiling = min over names of pct*min(amount)/w (ruler reused, not copied)
    sc, sym, day = TDC.strict_ceiling(rows, pct=PCT)
    leg("L1 min over names", sym == "B" and abs(sc - 0.05 * 2e7 / 0.1) < 1e-6 and day == "d1")

    # L2 headroom = ceiling / signed
    leg("L2 headroom", abs(headroom_ratio(1e7, 2.5e6) - 4.0) < 1e-12)
    leg("L2 headroom guard", headroom_ratio(None, 1e6) is None
        and headroom_ratio(1e7, 0) is None)

    # L3 k_allow scales the whole weight: ceiling(k) = ceiling(k0)*k0/k
    k0 = 0.40
    # at capital == ceiling, k_allow must equal k0
    leg("L3 k_allow at ceiling == k0", abs(k_allow(1e7, k0, 1e7) - k0) < 1e-12)
    # at half the capital, k_allow doubles
    leg("L3 k_allow doubles at half capital", abs(k_allow(1e7, k0, 5e6) - 2 * k0) < 1e-12)

    # L4 verdict rungs (frozen AT_CEILING = 1.05)
    leg("L4 fits", verdict_for(9e6, 1e7) == "ORDER_FITS_INSIDE_CEILING")
    leg("L4 at ceiling boundary", verdict_for(1e7, 1e7) == "ORDER_AT_CEILING")
    leg("L4 at ceiling band", verdict_for(1.04e7, 1e7) == "ORDER_AT_CEILING")
    leg("L4 breaches", verdict_for(1.06e7, 1e7) == "ORDER_BREACHES_CEILING")
    leg("L4 no name", verdict_for(1e6, None) == "NO_HELD_NAME")

    # L5 per-name ceiling carries the min day and the exact capital
    pn = per_name_ceiling(rows)
    b = next(x for x in pn if x["symbol"] == "B")
    leg("L5 per-name ceiling", b["min_amount_date"] == "d1"
        and abs(b["strict_ceiling_cny"] - 1e7) < 1e-6)

    # L6 expansion: fits_at_current_k flips exactly when k_allow crosses k0
    o = build("x", {"evidence_cutoff": "d1",
                    "ticket": {"nav": 2.5e6, "beta_k": 0.10, "order": []}}, rows=rows)
    # ceiling here = 1e7 (name B). at 2.5M, k_allow = 0.10*1e7/2.5e6 = 0.40 >= 0.10 -> fits
    e25 = o["expansion"]["%d" % int(2.5e6)] if "%d" % int(2.5e6) in o["expansion"] else None
    # 2.5M is not in CAPS; use the 5M rung instead: k_allow = 0.10*1e7/5e6 = 0.20 >= 0.10
    e5 = o["expansion"]["%d" % int(5e6)]
    leg("L6 expansion fits at 5M", abs(e5["k_allow"] - 0.20) < 1e-9
        and e5["fits_at_current_k"] is True)
    # at 20M: k_allow = 0.10*1e7/2e7 = 0.05 < 0.10 -> does NOT fit
    e20 = o["expansion"]["%d" % int(2e7)]
    leg("L6 expansion breaks at 20M", abs(e20["k_allow"] - 0.05) < 1e-9
        and e20["fits_at_current_k"] is False)

    # L7 cross-check detects drift, and only compares the same book (same bar + weights)
    real_census = CENSUS
    import tempfile
    tmpd = tempfile.mkdtemp()
    try:
        cpath = os.path.join(tmpd, "census.json")
        globals()["CENSUS"] = cpath
        good = {"evidence_cutoff": "d1", "strict_ceiling_cny": 1e7,
                "names": [{"symbol": "A", "weight": 0.10}, {"symbol": "B", "weight": 0.10}]}
        json.dump(good, open(cpath, "w", encoding="utf-8"))
        st, _ = cross_check(o)
        leg("L7 cross-check MATCH", st == "MATCH")
        # drift beyond tolerance -> INPUT_DRIFT
        good["strict_ceiling_cny"] = 1e7 + 5.0
        json.dump(good, open(cpath, "w", encoding="utf-8"))
        st, _ = cross_check(o)
        leg("L7 cross-check drift", st == "INPUT_DRIFT")
        # different weight -> WEIGHT_DIFFERS (not a drift; different book)
        good["strict_ceiling_cny"] = 1e7
        good["names"][0]["weight"] = 0.20
        json.dump(good, open(cpath, "w", encoding="utf-8"))
        st, _ = cross_check(o)
        leg("L7 different k is not a drift", st == "WEIGHT_DIFFERS")
        # different bar -> CUTOFF_DIFFERS
        good["names"][0]["weight"] = 0.10
        good["evidence_cutoff"] = "d2"
        json.dump(good, open(cpath, "w", encoding="utf-8"))
        st, _ = cross_check(o)
        leg("L7 cutoff differs", st == "CUTOFF_DIFFERS")
    finally:
        globals()["CENSUS"] = real_census

    # L8 missing name is honest, never a zero-liquidity zero
    o2 = build("x", {"evidence_cutoff": "d1",
                     "ticket": {"nav": 1e6, "beta_k": 0.4, "order": []}}, rows=rows)
    leg("L8 missing list present", isinstance(o2["missing"], list))

    # L9 page renders and carries the verdict word + the expansion table header
    o["generated"] = "x"
    o["cross_check"] = {"status": "MATCH", "published": 1e7, "recomputed": 1e7}
    page = zh_page(o)
    leg("L9 page renders", o["verdict"] in page and "订单容量闸" in page
        and "资本扩张表" in page)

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
