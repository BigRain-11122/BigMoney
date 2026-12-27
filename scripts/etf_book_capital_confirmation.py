#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Capital confirmation gate: sign X yuan -- how much of it can buy stock at all?

WHY THIS FACE EXISTS
--------------------
r2696 (`etf_book_order_capacity_gate`) printed a capital expansion table at six frozen
wallets and stopped there: at 20M the weight k "must drop to 0.2791".  A number that
says *what fraction* is useless to the person about to sign the wire -- they need
*yuan*.  Two facts were never printed together:

  * the book's invested notional is capped at `ceiling x k_now` = 5,582,325 CNY
    **forever** -- capital above 13,881,650 buys exactly zero additional stock;
  * every yuan above that ceiling lands in cash, and the invested fraction k falls
    as `k_now x ceiling / capital`.

So "expand the capital" is a trap: at 20M you run 27.9% invested, at 50M 11.2%, and
the stock you own never grows.  This gate answers the only pre-trade question left:
**given the capital I am about to sign, how much of it becomes stock, how much stays
cash, and what does the executable (whole-lot) ticket look like at that size?**

WHY IT IS A *GATE*, NOT A PAGE
------------------------------
`confirm --capital X` is meant to be wired in front of the order pipeline.  A ticket
that fits today can stop fitting the moment capital grows, and the failure is silent
(the extra money simply never trades).  Exit codes are therefore the contract:

    exit 0   cleared at the ticket's own weight (X <= strict ceiling)
    exit 1   NOT cleared -- weight must drop to k_allow(X); invested is saturated
    exit 3   cannot be computed (no held name / no panel)

`run` rebuilds the published face; `check` re-derives drift; `selftest` is offline.

FROZEN JUDGEMENT (written before the reading)
---------------------------------------------
    FITS_AT_CURRENT_WEIGHT     X <= strict ceiling   (k_allow >= k_now)
    WEIGHT_MUST_DROP_TO_K      X >  strict ceiling   (k_allow <  k_now)
    NO_HELD_NAME               nothing to size

CALIBER (stated, not hidden)
----------------------------
1. One-shot build, not a rebalance -- no sell leg (same caliber as r2694/r2695/r2696).
2. `k` is the *invested* fraction of NAV; cash = 1 - k by construction, so cutting k
   is not a free lunch, it is the only way to fit a larger wallet.
3. Whole-lot execution (100 shares/lot) floors every name down, so the executable
   notional is <= the intended one.  Lot granularity can therefore never *create* a
   breach, only leave residual cash (printed per name).
4. `k_allow(X)` scales the whole book weight; exact only while the name set is
   unchanged.  A new bar with new names needs a fresh run.
5. Sessions are the union of names' sessions; a suspended name does not constrain that
   day, so the ceiling is optimistic on suspensions (printed, not hidden).

Usage:
  python scripts/etf_book_capital_confirmation.py run
  python scripts/etf_book_capital_confirmation.py confirm --capital 20000000
  python scripts/etf_book_capital_confirmation.py check
  python scripts/etf_book_capital_confirmation.py selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts import etf_book_order_capacity_gate as OCG   # noqa: E402  (same ruler)
from scripts import etf_book_thin_day_census as TDC       # noqa: E402

RESULT = os.path.join(ROOT, "results", "etf_book_capital_confirmation.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_CAPITAL_CONFIRMATION.md")
GATE = os.path.join(ROOT, "results", "etf_book_order_capacity_gate.json")

LOT = 100
# cross-check tolerance vs the published capacity gate ceiling (CNY)
DRIFT_ABS = 1.0
# the ceiling is published in whole yuan; half a yuan is the same wallet, not a larger one
CEILING_EPS = 0.5
# proposals a reader actually weighs; the ceiling rung is inserted at runtime
LADDER = (1_000_000.0, 5_000_000.0, 10_000_000.0, 20_000_000.0,
          30_000_000.0, 50_000_000.0, 100_000_000.0)


# ---------------------------------------------------------------- arithmetic
def bk_budget(strict_ceiling, k_now):
    """Invested notional cap: `ceiling x k_now`.  Constant for any wallet size."""
    if not strict_ceiling or k_now is None:
        return None
    return float(strict_ceiling) * float(k_now)


def investable(budget, k_now, capital):
    """Stock actually bought: `min(capital x k_now, budget)`."""
    if budget is None or k_now is None or capital is None or capital <= 0:
        return None
    return min(float(capital) * float(k_now), float(budget))


def marginal_investable(k_now, capital, strict_ceiling):
    """Yuan of stock bought per extra yuan of capital (0 once saturated)."""
    if k_now is None or capital is None or strict_ceiling is None:
        return None
    if capital > float(strict_ceiling) + CEILING_EPS:
        return 0.0
    return float(k_now)


def lot_grid(rows, capital, k, k_now):
    """Per-name executable lots at (capital, book weight k).  Floors, never rounds up."""
    out = []
    if not capital or k is None or not k_now or float(k_now) <= 0:
        return out
    scale = float(k) / float(k_now)
    for r in rows:
        w = float(r.get("weight") or 0.0)
        price = r.get("price")
        if w <= 0 or not price or float(price) <= 0:
            continue
        notional = float(capital) * w * scale
        unit = LOT * float(price)
        lots = int((notional / unit) + 1e-9)
        executed = lots * unit
        out.append({
            "symbol": r["symbol"],
            "weight": round(w, 6),
            "price": round(float(price), 4),
            "notional_cny": round(notional, 2),
            "lots": lots,
            "shares": lots * LOT,
            "executed_cny": round(executed, 2),
            "residual_cny": round(notional - executed, 2),
        })
    return out


def verdict_for(capital, strict_ceiling):
    if strict_ceiling is None or capital is None:
        return "NO_HELD_NAME"
    if float(capital) <= float(strict_ceiling) + CEILING_EPS:
        return "FITS_AT_CURRENT_WEIGHT"
    return "WEIGHT_MUST_DROP_TO_K"


def proposal(rows, capital, strict_ceiling, k_now, budget):
    """One wallet size: k_allow, investable, cash, and the executable lot grid."""
    ka = OCG.k_allow(strict_ceiling, k_now, capital)      # reuse, never re-type
    inv = investable(budget, k_now, capital)
    cash = None if inv is None else round(float(capital) - inv, 2)
    share = None if (cash is None or not capital) else round(cash / float(capital), 6)
    # The executable book weight never exceeds the design weight; it only drops
    # (k_allow > k_now means "this wallet fits as designed", not "invest more").
    k_exec = k_now if (ka is None or k_now is None or float(ka) >= float(k_now)) else ka
    grid = lot_grid(rows, capital, k_exec, k_now)
    executed = round(sum(g["executed_cny"] for g in grid), 2) if grid else None
    return {
        "capital_cny": round(float(capital), 2),
        "k_allow": None if ka is None else round(float(ka), 6),
        "k_used": None if k_exec is None else round(float(k_exec), 6),
        "weight_cut_pct": None if (k_exec is None or k_now in (None, 0))
        else round(100.0 * (1.0 - float(k_exec) / float(k_now)), 4),
        "investable_cny": None if inv is None else round(inv, 2),
        "cash_cny": cash,
        "cash_share": share,
        "marginal_investable_cny_per_cny": marginal_investable(k_now, capital, strict_ceiling),
        "lots_executed_cny": executed,
        "lots_residual_cny": None if (executed is None or inv is None)
        else round(float(inv) - executed, 2),
        "lots": {g["symbol"]: g["lots"] for g in grid},
        "verdict": verdict_for(capital, strict_ceiling),
    }


# ---------------------------------------------------------------- build
def build(ticket_path, ticket, rows=None):
    tk = ticket.get("ticket") or {}
    bar = ticket.get("evidence_cutoff") or ticket.get("as_of")
    signed_nav = tk.get("nav")
    k_now = tk.get("beta_k", tk.get("book_weight"))
    if rows is None:
        rows, missing = OCG.ticket_rows(ticket, bar)
    else:
        missing = []

    sc, sc_sym, sc_day = TDC.strict_ceiling(rows, pct=TDC.PCT)
    budget = bk_budget(sc, k_now)

    ladder = []
    rungs = list(LADDER)
    if sc is not None:
        rungs = sorted(set([round(x, 2) for x in rungs] + [round(float(sc), 2)]))
    for cap in rungs:
        ladder.append(proposal(rows, cap, sc, k_now, budget))

    signed = proposal(rows, signed_nav, sc, k_now, budget) if signed_nav else None

    return {
        "schema": "etf-book-capital-confirmation/v1",
        "evidence_cutoff": bar,
        "source_face": {
            "path": os.path.relpath(ticket_path, ROOT).replace("\\", "/"),
            "priced_bar": bar,
        },
        "caliber": {
            "tail_sessions": TDC.TAIL,
            "pct": TDC.PCT,
            "lot_shares": LOT,
            "rules": [
                "one-shot build, not a rebalance",
                "k is the invested fraction of NAV; cash = 1 - k by construction",
                "whole-lot execution floors each name, so executable <= intended notional",
                "k_allow(X) scales the whole book weight; exact only for an unchanged name set",
                "sessions are the union of names' sessions (suspensions do not constrain)",
                "no future bars: amounts after priced_bar are dropped",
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
        "invested_notional_cap_cny": None if budget is None else round(budget, 0),
        "saturation": {
            "capital_at_design_weight_cny": None if sc is None else round(sc, 0),
            "marginal_investable_cny_per_cny": None if k_now is None else round(float(k_now), 6),
            "marginal_investable_above_ceiling_cny_per_cny": 0.0,
            "statement": (
                "every yuan of capital above the strict ceiling buys zero additional "
                "stock; the invested notional is fixed at ceiling x k_now"
            ),
        },
        "signed_proposal": signed,
        "ladder": ladder,
        "missing": missing,
        "verdict": verdict_for(signed_nav, sc),
        "verdict_basis": "proposed capital vs strict ceiling at %g%% participation, "
                         "trailing %d sessions" % (100 * TDC.PCT, TDC.TAIL),
        "unverified": [
            "120 sessions is a window, not all history -- thinner suspended/extreme days "
            "outside it are not covered",
            "ADV is daily traded value, not intraday depth; the opening auction is not modelled",
            "one-shot build only; a rebalance carries a sell leg this face does not price",
            "k_allow(X) assumes the same names; a new bar with new names needs a fresh run",
            "cutting k adds cash by construction -- this face prices the fit, not the "
            "opportunity cost of holding cash",
        ],
        "generated": None,
    }


# ---------------------------------------------------------------- cross-check
def cross_check(o, ticket=None):
    """The lot grid at the signed capital must reproduce the ticket's own lots.

    The ticket is the broker-ready book, so a disagreement means one of the two faces
    is wrong about how much stock the money buys.  A moved bar is STALE (self-healing),
    not a defect; a moved ceiling is INPUT_DRIFT.
    """
    if not os.path.exists(GATE):
        return "MISSING_GATE", {}
    try:
        g = json.load(open(GATE, encoding="utf-8"))
    except Exception:
        return "UNREADABLE_GATE", {}
    if g.get("evidence_cutoff") != o.get("evidence_cutoff"):
        return "CUTOFF_DIFFERS", {"gate_bar": g.get("evidence_cutoff"),
                                   "face_bar": o.get("evidence_cutoff")}
    pub = g.get("strict_ceiling_cny")
    mine = o.get("strict_ceiling_cny")
    if pub is None or mine is None:
        return "NO_RECOMPUTE", {"published": pub, "recomputed": mine}
    if abs(float(mine) - float(pub)) > DRIFT_ABS:
        return "INPUT_DRIFT", {"published": pub, "recomputed": mine}

    if ticket is None:
        best = OCG.latest_ticket()
        ticket = best[1] if best else None
    if ticket is None:
        return "MISSING_TICKET", {"published": pub, "recomputed": mine}
    tk = ticket.get("ticket") or {}
    want = {str(r["symbol"]): int(r["lots"]) for r in (tk.get("order") or [])
            if float(r.get("weight") or 0) > 0 and r.get("lots") is not None}
    got = (o.get("signed_proposal") or {}).get("lots") or {}
    if want != got:
        diff = {k: {"ticket": want.get(k), "face": got.get(k)}
                for k in sorted(set(want) | set(got)) if want.get(k) != got.get(k)}
        return "LOT_DIFFERS", {"published": pub, "recomputed": mine, "lots": diff}
    return "MATCH", {"published": pub, "recomputed": mine, "lots": want}


# ---------------------------------------------------------------- page
def _fmt(v):
    return "—" if v is None else format(int(round(float(v))), ",")


def _pct(v, nd=1):
    return "—" if v is None else ("%.*f%%" % (nd, 100.0 * float(v)))


def zh_page(o):
    L = []
    bar = o.get("evidence_cutoff") or "—"
    L.append("# 资本确认闸：签进去的钱，有多少能买到股票")
    L.append("")
    L.append("> 生成：%s ｜ 证据截至：%s ｜ 判词：`%s`" % (o.get("generated") or "—", bar, o["verdict"]))
    L.append("")
    sc = o.get("strict_ceiling_cny")
    k_now = (o.get("book") or {}).get("k_now")
    cap = o.get("invested_notional_cap_cny")
    signed = o.get("signed_proposal") or {}
    L.append("## 一句话")
    L.append("")
    if sc is None:
        L.append("没有可估的持仓，资本确认闸不可算。")
    else:
        L.append("这本书能买进股票的钱**最多只有 %s 元**——不管签 %s 还是 %s。"
                 "资本一旦超过 **%s 元**，多出来的每一分钱都是现金：仓位 k 从 %s 一路降到 "
                 "20M 时的 %s、50M 时的 %s，而买进的股票一分没多。" %
                 (_fmt(cap), _fmt(signed.get("capital_cny")), _fmt(100000000),
                  _fmt(sc), "%.4f" % k_now if k_now else "—",
                  "%.4f" % (o["ladder"][[r["capital_cny"] for r in o["ladder"]].index(20000000.0)]["k_allow"])
                  if 20000000.0 in [r["capital_cny"] for r in o["ladder"]] else "—",
                  "%.4f" % (o["ladder"][[r["capital_cny"] for r in o["ladder"]].index(50000000.0)]["k_allow"])
                  if 50000000.0 in [r["capital_cny"] for r in o["ladder"]] else "—"))
    L.append("")
    L.append("## 资本饱和曲线：资本翻倍，股票不翻")
    L.append("")
    L.append("> 不超过 %s 元时，每 1 元资本买进 %s 元股票；超过之后，每 1 元买进 **0 元**。" %
             (_fmt(sc), "%.4f" % k_now if k_now else "—"))
    L.append("")
    L.append("| 签发资本(元) | 仓位 k 上限 | 降仓幅度 | 买得进(元) | 现金(元) | 现金占比 | 边际投资率 | 判词 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in o["ladder"]:
        L.append("| %s | %s | %s | %s | %s | %s | %s | `%s` |" % (
            _fmt(r["capital_cny"]),
            "—" if r["k_allow"] is None else "%.4f" % r["k_allow"],
            "—" if r["weight_cut_pct"] is None else "%.1f%%" % r["weight_cut_pct"],
            _fmt(r["investable_cny"]), _fmt(r["cash_cny"]), _pct(r["cash_share"]),
            "—" if r["marginal_investable_cny_per_cny"] is None
            else "%.4f" % r["marginal_investable_cny_per_cny"],
            r["verdict"]))
    L.append("")
    L.append("## 整手执行：签发资本下每只买多少手")
    L.append("")
    L.append("> 整手（%d 股/手）向下取整，所以实际买进 ≤ 应买，差额就是整手残余现金。" % LOT)
    L.append("")
    L.append("| 代码 | 权重 | 价格(元) | 应买(元) | 手数 | 股数 | 实买(元) | 残余(元) |")
    L.append("|---|---|---|---|---|---|---|---|")
    rows = lot_grid_of(o, signed.get("capital_cny"), signed.get("k_used"))
    for g in rows:
        L.append("| %s | %.4f%% | %.3f | %s | %s | %s | %s | %s |" % (
            g["symbol"], 100 * g["weight"], g["price"], _fmt(g["notional_cny"]),
            _fmt(g["lots"]), _fmt(g["shares"]), _fmt(g["executed_cny"]),
            "%.2f" % g["residual_cny"]))
    L.append("")
    L.append("## 判词刻度")
    L.append("")
    L.append("- 签发 ≤ 上限：`FITS_AT_CURRENT_WEIGHT`（当前仓位装得下，闸放行）")
    L.append("- 签发 > 上限：`WEIGHT_MUST_DROP_TO_K`（必须把仓位降到 k_allow，闸拦截）")
    L.append("- 无持仓：`NO_HELD_NAME`（不可算）")
    L.append("")
    L.append("## 交叉核对（与 r2696 容量闸 / 票面手数）")
    L.append("")
    cc = o.get("cross_check") or {}
    L.append("- 上游面：`results/etf_book_order_capacity_gate.json`（同一把尺子）")
    L.append("- 本面重算：**%s 元** ｜ 上游发布：**%s 元** ｜ 判：`%s`（容差 %.1f 元）" % (
        _fmt(cc.get("recomputed")), _fmt(cc.get("published")), cc.get("status") or "—", DRIFT_ABS))
    L.append("- 签发资本下逐名手数与票面 `TICKET-%s.json` 逐一对账：**%s**" % (
        bar, "一致" if cc.get("status") == "MATCH" else "不一致（见 JSON lots 差异）"))
    L.append("")
    L.append("## 本面不做什么")
    L.append("")
    for u in o["unverified"]:
        L.append("- %s" % u)
    L.append("")
    return "\n".join(L) + "\n"


def lot_grid_of(o, capital, k):
    """Re-derive the grid for the page (rows are not stored per rung)."""
    rows = o.get("_rows")
    if rows is None:
        best = OCG.latest_ticket()
        if best is None:
            return []
        _, ticket = best
        bar = ticket.get("evidence_cutoff") or ticket.get("as_of")
        rows, _ = OCG.ticket_rows(ticket, bar)
    k_now = (o.get("book") or {}).get("k_now")
    return lot_grid(rows, capital, k, k_now)


# ---------------------------------------------------------------- commands
def _load(ticket):
    bar = ticket.get("evidence_cutoff") or ticket.get("as_of")
    rows, _ = OCG.ticket_rows(ticket, bar)
    return rows


def run():
    best = OCG.latest_ticket()
    if best is None:
        print("no TICKET-*.json under results/etf_book_order", flush=True)
        return 2
    path, ticket = best
    o = build(path, ticket)
    status, detail = cross_check(o, ticket)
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
    # the page needs the raw rows for its lot table; keep them out of the JSON face
    o["_rows"] = _load(ticket)
    with open(PAGE, "w", encoding="utf-8") as f:
        f.write(zh_page(o))
    print("verdict", o["verdict"], "bar", o["evidence_cutoff"],
          "ceiling", o["strict_ceiling_cny"],
          "cap", o["invested_notional_cap_cny"],
          "k_now", o["book"]["k_now"], "cross", status, flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(PAGE, ROOT), flush=True)
    return 0


def confirm(capital):
    best = OCG.latest_ticket()
    if best is None:
        print("CONFIRM: no ticket", flush=True)
        return 3
    path, ticket = best
    o = build(path, ticket)
    sc = o.get("strict_ceiling_cny")
    if sc is None:
        print("CONFIRM: NO_HELD_NAME (no sizing panel)", flush=True)
        return 3
    k_now = o["book"]["k_now"]
    p = proposal(_load(ticket), capital, sc, k_now, o["invested_notional_cap_cny"])
    print("VERDICT: %s" % p["verdict"], flush=True)
    print("  proposed capital : %s CNY" % _fmt(capital), flush=True)
    print("  strict ceiling   : %s CNY  (binding %s on %s)"
          % (_fmt(sc), o.get("strict_ceiling_binding") or "—",
             o.get("strict_ceiling_day") or "—"), flush=True)
    print("  invested cap     : %s CNY  (ceiling x k_now)"
          % _fmt(o["invested_notional_cap_cny"]), flush=True)
    print("  k allowed        : %s  (now %s)" % (
        "—" if p["k_allow"] is None else "%.6f" % p["k_allow"], "%.6f" % k_now), flush=True)
    print("  weight cut       : %s" % ("—" if p["weight_cut_pct"] is None
                                       else "%.2f%%" % p["weight_cut_pct"]), flush=True)
    print("  buys stock       : %s CNY  (%s of capital)" % (
        _fmt(p["investable_cny"]), _pct(1.0 - (p["cash_share"] or 0.0))), flush=True)
    print("  stays cash       : %s CNY  (%s)" % (_fmt(p["cash_cny"]), _pct(p["cash_share"])), flush=True)
    print("  marginal rate    : %s CNY stock per CNY capital"
          % ("—" if p["marginal_investable_cny_per_cny"] is None
             else "%.4f" % p["marginal_investable_cny_per_cny"]), flush=True)
    print("  lot grid (whole lots, %d shares each):" % LOT, flush=True)
    for g in lot_grid(_load(ticket), capital, p["k_used"], k_now):
        print("    %s  %6d lots  %8d sh  %12s CNY  (residual %.2f)"
              % (g["symbol"], g["lots"], g["shares"], _fmt(g["executed_cny"]),
                 g["residual_cny"]), flush=True)
    return 0 if p["verdict"] == "FITS_AT_CURRENT_WEIGHT" else 1


def check():
    """STALE is self-healing (bar moved); a moved ceiling is a real defect."""
    if not os.path.exists(RESULT):
        print("MISSING_FACE")
        return 1
    o = json.load(open(RESULT, encoding="utf-8"))
    best = OCG.latest_ticket()
    if best is None:
        print("CHECK FAILED: no ticket")
        return 1
    _, ticket = best
    want = ticket.get("evidence_cutoff") or ticket.get("as_of")
    if o.get("evidence_cutoff") != want:
        # r2901: STALE must carry a non-zero exit. The chain's run_leg pays the
        # declared refresh only on (word STALE + rc != 0); rc 0 here left this
        # face at 2026-12-11 while the preflight read it as trailing forever.
        print("STALE: ticket bar %s, face saw %s" % (want, o.get("evidence_cutoff")))
        return 3
    status, detail = cross_check(o, ticket)
    if status in ("INPUT_DRIFT", "LOT_DIFFERS"):
        print("CHECK FAILED: %s %s" % (status, json.dumps(detail, ensure_ascii=False)))
        return 1
    if status not in ("MATCH", "MISSING_GATE", "UNREADABLE_GATE", "CUTOFF_DIFFERS",
                      "NO_RECOMPUTE", "MISSING_TICKET"):
        print("CHECK FAILED: cross-check %s" % status)
        return 1
    print("CHECK OK (%s)" % status)
    return 0


# ---------------------------------------------------------------- selftest
def _rows(spec):
    return [{"symbol": s, "weight": w, "price": p, "amounts": a} for s, w, p, a in spec]


def selftest():
    ok, fail = 0, 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL", name, flush=True)

    rows = _rows([("A", 0.20, 1.00, {"d1": 1e8, "d2": 5e7}),
                  ("B", 0.20, 2.50, {"d1": 2e7, "d2": 3e7})])
    # strict ceiling: min(pct*minamt/w) -> A: .05*5e7/.2 = 1.25e7 ; B: .05*2e7/.2 = 5e6
    sc, sym, day = TDC.strict_ceiling(rows, pct=TDC.PCT)
    k_now = 0.40
    budget = bk_budget(sc, k_now)

    # L1 budget = ceiling x k_now (the one constant every rung shares)
    leg("L1 budget", abs(budget - 5e6 * 0.40) < 1e-9)

    # L2 investable saturates: below ceiling it is capital*k, above it stays at budget
    leg("L2 below", abs(investable(budget, k_now, 1e6) - 4e5) < 1e-6)
    leg("L2 at ceiling", abs(investable(budget, k_now, 5e6) - budget) < 1e-6)
    leg("L2 above saturates", abs(investable(budget, k_now, 5e7) - budget) < 1e-6)
    leg("L2 monotone", investable(budget, k_now, 2e6) >= investable(budget, k_now, 1e6))

    # L3 k_allow is the gate's inverse: at capital == ceiling it equals k_now
    leg("L3 at ceiling", abs(OCG.k_allow(sc, k_now, 5e6) - k_now) < 1e-12)
    leg("L3 halves", abs(OCG.k_allow(sc, k_now, 1e7) - k_now / 2) < 1e-12)
    # and the product capital*k_allow is constant
    leg("L3 invariant", abs(1e7 * OCG.k_allow(sc, k_now, 1e7) - budget) < 1e-3)

    # L4 marginal rate: k_now below the ceiling, 0 above
    leg("L4 marginal below", abs(marginal_investable(k_now, 1e6, sc) - k_now) < 1e-12)
    leg("L4 marginal above", marginal_investable(k_now, 6e6, sc) == 0.0)
    leg("L4 marginal at ceiling", marginal_investable(k_now, 5e6, sc) - k_now < 1e-12)

    # L5 lot grid floors (never rounds up) and residual is bounded by one lot
    g = lot_grid(rows, 1e6, k_now, k_now)
    a = next(x for x in g if x["symbol"] == "A")
    # notional A = 1e6*0.20 = 2e5 ; unit = 100*1.00 = 100 -> 2000 lots exactly
    leg("L5 exact lots", a["lots"] == 2000 and abs(a["residual_cny"]) < 1e-9)
    b = next(x for x in g if x["symbol"] == "B")
    # notional B = 1e6*0.20 = 2e5 ; unit = 100*2.50 = 250 -> 800 lots exactly
    leg("L5 B lots", b["lots"] == 800 and abs(b["residual_cny"]) < 1e-9)
    g2 = lot_grid(rows, 1_000_001.0, k_now, k_now)
    for x in g2:
        leg("L5 floor %s" % x["symbol"],
            x["executed_cny"] <= x["notional_cny"] + 1e-9
            and x["residual_cny"] >= 0.0
            and x["residual_cny"] < 100 * x["price"] + 1e-9)

    # L6 state machine (frozen boundary: exactly at the ceiling still fits)
    leg("L6 fits", verdict_for(4e6, sc) == "FITS_AT_CURRENT_WEIGHT")
    leg("L6 at ceiling", verdict_for(5e6, sc) == "FITS_AT_CURRENT_WEIGHT")
    leg("L6 must cut", verdict_for(5e6 + 1.0, sc) == "WEIGHT_MUST_DROP_TO_K")
    leg("L6 no name", verdict_for(1e6, None) == "NO_HELD_NAME")

    # L7 proposal carries cash = capital - investable and k_used never exceeds 1
    p = proposal(rows, 1e7, sc, k_now, budget)
    leg("L7 cash", abs(p["cash_cny"] - (1e7 - budget)) < 1e-6)
    leg("L7 cash share", abs(p["cash_share"] - (1e7 - budget) / 1e7) < 1e-9)
    leg("L7 k_used cap", p["k_used"] <= 1.0 + 1e-12)
    leg("L7 cut positive", p["weight_cut_pct"] > 0)

    # L8 cross-check: a moved lot is LOT_DIFFERS, a moved bar is STALE, agreement is MATCH
    o = build("x", {"evidence_cutoff": "d1",
                    "ticket": {"nav": 1e6, "beta_k": k_now,
                               "order": [{"symbol": "A", "weight": 0.20, "price": 1.0, "lots": 2000},
                                         {"symbol": "B", "weight": 0.20, "price": 2.5, "lots": 800}]}},
              rows=rows)
    real_gate = GATE
    import tempfile
    tmpd = tempfile.mkdtemp()
    try:
        gp = os.path.join(tmpd, "gate.json")
        globals()["GATE"] = gp
        good = {"evidence_cutoff": "d1", "strict_ceiling_cny": sc}
        json.dump(good, open(gp, "w", encoding="utf-8"))
        tk = {"evidence_cutoff": "d1", "ticket": {"nav": 1e6, "beta_k": k_now,
                                                  "order": [{"symbol": "A", "weight": 0.20, "price": 1.0, "lots": 2000},
                                                            {"symbol": "B", "weight": 0.20, "price": 2.5, "lots": 800}]}}
        st, _ = cross_check(o, tk)
        leg("L8 MATCH", st == "MATCH")
        tk_bad = json.loads(json.dumps(tk))
        tk_bad["ticket"]["order"][0]["lots"] = 1
        st, _ = cross_check(o, tk_bad)
        leg("L8 LOT_DIFFERS", st == "LOT_DIFFERS")
        good["evidence_cutoff"] = "d2"
        json.dump(good, open(gp, "w", encoding="utf-8"))
        st, _ = cross_check(o, tk)
        leg("L8 STALE bar", st == "CUTOFF_DIFFERS")
        good["evidence_cutoff"] = "d1"
        good["strict_ceiling_cny"] = sc + 5.0
        json.dump(good, open(gp, "w", encoding="utf-8"))
        st, _ = cross_check(o, tk)
        leg("L8 INPUT_DRIFT", st == "INPUT_DRIFT")
    finally:
        globals()["GATE"] = real_gate

    # L9 page renders the verdict, the saturation table and the lot table
    o["generated"] = "x"
    o["cross_check"] = {"status": "MATCH", "published": sc, "recomputed": sc}
    o["_rows"] = rows
    page = zh_page(o)
    leg("L9 page", "资本饱和曲线" in page and "整手执行" in page and o["verdict"] in page)
    leg("L9 page carries cap", _fmt(o["invested_notional_cap_cny"]) in page)

    # L10 above the ceiling, invested never grows while capital does
    lo = proposal(rows, 1e7, sc, k_now, budget)["investable_cny"]
    hi = proposal(rows, 5e7, sc, k_now, budget)["investable_cny"]
    leg("L10 saturated", abs(lo - hi) < 1e-6 and abs(lo - budget) < 1e-6)

    # L11 the lot grid's notional must sum to the investable amount, at every rung
    for cap in (1e6, 5e6, 2e7):
        pp = proposal(rows, cap, sc, k_now, budget)
        tot = sum(x["notional_cny"] for x in lot_grid(rows, cap, pp["k_used"], k_now))
        leg("L11 sum %.0f" % cap, abs(tot - pp["investable_cny"]) <= 0.01 * max(1.0, len(rows)))

    print("selftest %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "confirm", "check", "selftest"])
    ap.add_argument("--capital", type=float, default=None)
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "confirm":
        if a.capital is None or a.capital <= 0:
            print("confirm needs --capital <CNY> > 0", flush=True)
            return 3
        return confirm(a.capital)
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
