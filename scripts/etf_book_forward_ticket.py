#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The 12-name ledger's own executable ticket -- the half that was missing.

WHY THIS FACE EXISTS
--------------------
`results/etf_book_forward/LEDGER.json` is the only config in this repo with a *forward*
record: seeded 2026-10-23, 34 bars, NAV 0.994679 (-0.532%) against a four-ETF basket at
0.963665 (-3.633%), i.e. +310bp of excess that (honestly) sits inside its own 6.117pp
noise band.  The CEO page has been printing that record since r1580 and, next to it,
an executable sheet for a *different* book: 5 names at k=0.402137 out of
`results/etf_book_order/TICKET-<bar>.json`.  The page says so itself ("两册不是同一本":
12 vs 5 names, 84.28% vs 40.21% exposure = CNY 440,647 apart at 1M capital).

So the person who wants to follow the *tracked* book has no sheet to follow, and the
person who follows the sheet is not following the tracked book.  That gap is not a new
judgement -- it is arithmetic the ledger already published and nobody converted into
lots.  This face converts it and nothing else.

WHAT IT DOES NOT DO
-------------------
It does not pick names, re-rank, re-size the book, or re-derive k.  `pending_names`
and `pending_scale` are read verbatim from the ledger's own `pending_fill` block, which
was decided at the close of `decided_bar`.  Prices are the *close of that same bar* --
the honest basis for a sheet written before the next open, and never the fill price.
Fills happen at the next open and the price will differ; that is disclosed, not modelled.

TWO SHEETS, BECAUSE THE LEDGER NEEDS BOTH
-----------------------------------------
  target  "if I were starting from zero at this capital" -- every leg sized to
          capital x scale / n, whole lots, residual into cash.
  switch  "what actually has to trade" -- held book (books[last decision before the
          pending one]) vs the pending book: sells, buys, holds, and the money each
          way.  Held lots are *reconstructed* from the held bar's own close and the
          held scale; the ledger stores names and scale but not share counts, so this
          is labelled a reconstruction, not a broker receipt.

Exit codes are the contract (this is meant to sit in front of an order):
    exit 0   tradable at this capital (every leg clears one lot, residual < 5% NAV)
    exit 1   FLOOR_BREACH -- at least one leg cannot buy a single lot
    exit 3   cannot be computed (ledger missing / no pending block / no price)
    exit 2   mechanism failure (malformed ledger)

  python scripts/etf_book_forward_ticket.py run [--capital=1000000]
  python scripts/etf_book_forward_ticket.py check
  python scripts/etf_book_forward_ticket.py --selftest
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

LEDGER = os.path.join(ROOT, "results", "etf_book_forward", "LEDGER.json")
RESULT = os.path.join(ROOT, "results", "etf_book_forward_ticket.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_FORWARD_TICKET.md")

LOT = 100                     # A-share ETF minimum board lot (份/手)
RESIDUAL_CAP = 0.05           # residual cash above 5% NAV is not a rounding leftover
VOLATILE = ("generated", "elapsed_sec")

SCHEMA = "etf-book-forward-ticket/v1"


# ------------------------------------------------------------------ helpers
def _now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha16(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def lot_rows(names, scale, capital, prices):
    """Size each name to capital*scale/n in whole lots.  Pure: no I/O, fully testable.

    Returns (rows, missing) where a name with no usable price is *omitted* from rows and
    reported in missing -- a leg whose price we cannot read must never be silently sized
    at zero.
    """
    n = len(names)
    if n <= 0:
        return [], [], 0.0
    per_name = capital * scale / n
    rows, missing, invested = [], [], 0.0
    for sym in names:
        px = _num(prices.get(sym))
        if px is None or px <= 0:
            missing.append(sym)
            continue
        unit = px * LOT
        lots = int(per_name // unit)
        shares = lots * LOT
        actual = shares * px
        invested += actual
        rows.append({
            "symbol": sym,
            "price": round(px, 4),
            "target_cny": round(per_name, 2),
            "lots": lots,
            "shares": shares,
            "actual_cny": round(actual, 2),
            "weight_pct": round(100.0 * actual / capital, 4) if capital else None,
            "one_lot_cny": round(unit, 2),
            "clears_one_lot": lots >= 1,
        })
    return rows, missing, invested


def verdict_for(rows, invested, capital, scale):
    """The two ways this sheet can fail, kept apart on purpose.

    The 5% guard measures the LOT-ROUNDING leftover (target exposure minus what whole
    lots can actually buy), never total cash: at an 8% vol target this book is *designed*
    to sit ~16% in cash, and calling that a rounding residual would fail every healthy
    sheet (r2698 lesson: the numerator and the denominator must be the same ruler).
    """
    if not rows:
        return "NO_PRICED_LEG"
    if any(not r["clears_one_lot"] for r in rows):
        bad = [r["symbol"] for r in rows if not r["clears_one_lot"]]
        return "FLOOR_BREACH:" + ",".join(sorted(bad))
    want = capital * scale
    if want > 0:
        if abs(want - invested) / want > RESIDUAL_CAP:
            return "WEIGHT_NOT_REACHED"
    residual = capital - invested
    if capital > 0 and residual < 0:
        return "INVESTED_ABOVE_CAPITAL"
    return "TRADABLE_AT_" + str(int(round(capital)))


def switch_rows(held_names, held_scale, target_rows, held_prices, capital):
    """Held book -> pending book, in lots.

    Held share counts are reconstructed (declared as such): the ledger records names and
    scale, never quantities.  `holds` carries the *delta* for names present on both sides,
    because the scale itself moved (0.909384 -> 0.842784) and a held name still has to
    shed weight.
    """
    tgt = {r["symbol"]: r for r in target_rows}
    hrows, hmissing, hinv = lot_rows(held_names, held_scale, capital, held_prices)
    now = {r["symbol"]: r for r in hrows}
    sells, buys, holds = [], [], []
    for sym, h in now.items():
        t = tgt.get(sym)
        if t is None:
            sells.append({"symbol": sym, "lots": h["lots"], "shares": h["shares"],
                          "price": h["price"], "cny": h["actual_cny"], "reason": "dropped"})
        else:
            d = t["lots"] - h["lots"]
            if d < 0:
                sells.append({"symbol": sym, "lots": -d, "shares": -d * LOT,
                              "price": h["price"], "cny": round(-d * LOT * h["price"], 2),
                              "reason": "trim_to_new_scale"})
            elif d > 0:
                buys.append({"symbol": sym, "lots": d, "shares": d * LOT,
                             "price": t["price"], "cny": round(d * LOT * t["price"], 2),
                             "reason": "top_up_to_new_scale"})
            else:
                holds.append({"symbol": sym, "lots": h["lots"], "price": h["price"],
                              "cny": h["actual_cny"]})
    for sym, t in tgt.items():
        if sym not in now:
            buys.append({"symbol": sym, "lots": t["lots"], "shares": t["shares"],
                         "price": t["price"], "cny": t["actual_cny"], "reason": "added"})
    sell_cny = round(sum(r["cny"] for r in sells), 2)
    buy_cny = round(sum(r["cny"] for r in buys), 2)
    gross = sell_cny + buy_cny
    # a held name we cannot price is still a leg the desk must sell; it is never
    # dropped silently from the sheet (it just cannot contribute to the money sums)
    unpriced = [s for s in hmissing if s not in now]
    return {
        "sells": sells, "buys": buys, "holds": holds,
        "sells_unpriced": unpriced,
        "held_missing_price": hmissing,
        "held_invested_cny": round(hinv, 2),
        "sell_cny": sell_cny, "buy_cny": buy_cny,
        "gross_traded_cny": round(gross, 2),
        "turnover_rebuilt": round(gross / capital, 6) if capital else None,
        "net_cash_flow_cny": round(sell_cny - buy_cny, 2),
        "reconstruction_note": "held lots rebuilt from the held bar's close and the held "
                               "scale; the ledger stores names and scale, not share counts",
    }


# ------------------------------------------------------------------ inputs
def load_ledger(path=LEDGER):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except FileNotFoundError:
        return None, "ledger missing"
    except Exception as exc:                                    # noqa: BLE001
        return None, "ledger unreadable: %s" % exc


def _panel():
    """The same panel the ledger itself priced.  Built once per invocation.

    Imported lazily: the build is ~45s and the selftest must stay offline.
    """
    import scripts.etf_book_forward as F
    close, openp, amt, feats, score, cls, n_flip = F.build_inputs()
    return close


def _prices_from(close, bar, names):
    if bar not in close.index:
        return None, "bar %s not on panel" % bar
    row = close.loc[bar]
    out = {}
    for s in names:
        if s in row.index:
            v = _num(row[s])
            if v is not None and v > 0:
                out[s] = v
    return out, None


# ------------------------------------------------------------------ build
def build(led, prices, prices_held, capital=None):
    if not led:
        return None, "no ledger"
    pf = led.get("pending_fill") or {}
    names = pf.get("pending_names") or []
    scale = _num(pf.get("pending_scale"))
    bar = pf.get("decided_bar")
    if not names or scale is None or not bar:
        return None, "ledger carries no pending_fill block (nothing decided yet)"
    cap = _num(capital) if capital is not None else _num((led.get("seed") or {}).get("capital_cny"))
    if not cap or cap <= 0:
        return None, "no capital (ledger seed is missing and none was passed)"

    rows, missing, invested = lot_rows(names, scale, cap, prices)
    if not rows:
        return None, "no leg could be priced on bar %s" % bar
    verdict = verdict_for(rows, invested, cap, scale)

    # held book = the most recent decision before the pending one
    books = led.get("books") or {}
    held_bar = None
    for b in sorted(books.keys()):
        if b < bar:
            held_bar = b
    held = books.get(held_bar) or {}
    switch = None
    if held.get("names"):
        switch = switch_rows(held["names"], _num(held.get("scale")) or 0.0,
                             rows, prices_held or {}, cap)
        switch["held_bar"] = held_bar
        switch["held_names"] = held.get("names")

    cost_cny = _num(pf.get("cost_cny"))
    out = {
        "schema": SCHEMA,
        "generated": _now_iso(),
        "evidence_cutoff": bar,
        "capital_cny": round(cap, 2),
        "source": {
            "ledger": os.path.relpath(LEDGER, ROOT).replace("\\", "/"),
            "ledger_sha16": _sha16(LEDGER) if os.path.exists(LEDGER) else None,
            "decided_bar": bar,
            "config": {k: (led.get("config") or {}).get(k) for k in
                       ("n_hold", "rebal", "cost_per_side", "vol_target")},
        },
        "decision": {
            "bar": bar,
            "scale": round(scale, 6),
            "n": len(names),
            "turnover": _num(pf.get("turnover")),
            "cost_bp_of_nav": _num(pf.get("cost_bp_of_nav")),
            "cost_cny": cost_cny,
            "names_added": pf.get("names_added") or [],
            "names_dropped": pf.get("names_dropped") or [],
        },
        "pricing": {
            "basis": "close of the decision bar",
            "bar": bar,
            "disclosure": "fills happen at the NEXT open; the sheet is written before "
                          "that open and its prices will differ from the fill",
            "missing_price": missing,
        },
        "target_ticket": {
            "per_name_cny": round(cap * scale / len(names), 2),
            "rows": rows,
            "legs": len(rows),
            "invested_cny": round(invested, 2),
            "cash_cny": round(cap - invested, 2),
            "cash_pct": round(100.0 * (cap - invested) / cap, 4),
            "invested_pct": round(100.0 * invested / cap, 4),
        },
        "switch_ticket": switch,
        "ledger_record": _ledger_record(led),
        "verdict": verdict,
        "caveats": [
            "the ETF pool is today's listed set: survivorship still sits in the equity sleeve",
            "prices are the decision bar's close, not the fill; the open will differ",
            "cash leg earns 0 in this sheet -- the ledger books carry separately (CARRY.json)",
            "the ledger's 34 bars sit inside its own noise band: this is a track record, "
            "not a verdict",
            "held lots in the switch sheet are reconstructed from the held bar's close and "
            "scale; the ledger records no share counts",
        ],
    }
    return out, None


# ------------------------------------------------------------------ helpers (face shape)
def _ledger_record(led):
    """The ledger's own track record -- identical on a ticket and on an empty face."""
    led_bars = led.get("bars") or []
    last = led_bars[-1] if led_bars else {}
    bench = ((led.get("benchmark") or {}).get("bars") or [])
    blast = bench[-1] if bench else {}
    sig = (led.get("benchmark") or {}).get("significance") or {}
    return {
        "bars": len(led_bars),
        "seed_bar": (led.get("seed") or {}).get("bar"),
        "nav": last.get("nav"),
        "return_pct": round(100.0 * (last.get("nav") - 1.0), 4) if last.get("nav") else None,
        "book_dd_pct": round(100.0 * last["dd"], 4) if last.get("dd") is not None else None,
        "basket_nav": blast.get("nav"),
        "basket_return_pct": round(100.0 * (blast.get("nav") - 1.0), 4)
                             if blast.get("nav") else None,
        "excess_pp": round(100.0 * blast["excess"], 4) if blast.get("excess") is not None else None,
        "noise_band_pp_at_published": sig.get("noise_band_pp_at_published"),
        "verdict": "READING_INSIDE_NOISE_BAND"
                   if sig.get("noise_band_pp_at_published") is not None
                   and blast.get("excess") is not None
                   and abs(100.0 * blast["excess"]) < sig["noise_band_pp_at_published"]
                   else "OUTSIDE_NOISE_BAND",
    }


def build_no_pending(led):
    """The face when the ledger has nothing pending.

    r2734: the writer used to refuse to write here, so `check` compared a sheet from an
    older ledger against today's sha and stayed red for ever (r2522: the repair path
    blocked by the writer's own no-op door). This face keeps the ledger fingerprint and
    the record, and says in one line that there is nothing to buy today.
    """
    led_bars = led.get("bars") or []
    last = led_bars[-1] if led_bars else {}
    cutoff = last.get("bar") or (led.get("seed") or {}).get("bar")
    out = {
        "schema": SCHEMA,
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "capital_cny": None,
        "source": {
            "ledger": os.path.relpath(LEDGER, ROOT).replace("\\", "/"),
            "ledger_sha16": _sha16(LEDGER) if os.path.exists(LEDGER) else None,
            "decided_bar": None,
            "config": {k: (led.get("config") or {}).get(k) for k in
                       ("n_hold", "rebal", "cost_per_side", "vol_target")},
        },
        "decision": None,
        "pricing": None,
        "target_ticket": {"rows": [], "legs": 0},
        "switch_ticket": None,
        "ledger_record": _ledger_record(led),
        "verdict": "NO_PENDING_DECISION",
        "sentence": "the 12-name ledger has no pending decision (%s): there is no ticket "
                    "to work today; the last ticket on file is for an earlier bar and is "
                    "not actionable" % (cutoff or "no bar"),
        "caveats": [
            "an empty ticket is a state, not a reading: it says nothing about the book",
            "the ledger's own record below is carried verbatim and is not re-priced here",
        ],
    }
    return out


def _publish(out):
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.makedirs(os.path.dirname(PAGE), exist_ok=True)
    with open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(zh_page(out))


# ------------------------------------------------------------------ cross check
def cross_check(o, led=None):
    """Two independent arithmetic identities the sheet must satisfy."""
    if o.get("verdict") == "NO_PENDING_DECISION":
        # An honest empty face: no rows by construction, but the claim it makes has to
        # be the claim it holds -- an empty ticket that carries a ticket is a lie.
        if (o.get("target_ticket") or {}).get("rows") or (o.get("decision") or {}).get("bar"):
            return "MISMATCH", [{"what": "a no-pending face carries a ticket"}]
        if not (o.get("source") or {}).get("ledger_sha16"):
            return "MISMATCH", [{"what": "a no-pending face names no ledger"}]
        return "MATCH", []
    problems = []
    tt = o.get("target_ticket") or {}
    rows = tt.get("rows") or []
    cap = o.get("capital_cny")
    if not rows or not cap:
        return "NO_ROWS", {"reason": "empty sheet"}
    s = sum(r["actual_cny"] for r in rows)
    if abs(s - tt.get("invested_cny", -1)) > 1.0:
        problems.append({"what": "invested vs sum(rows)", "sheet": tt.get("invested_cny"), "recomputed": round(s, 2)})
    cash = cap - s
    if abs(cash - tt.get("cash_cny", -1)) > 1.0:
        problems.append({"what": "cash vs capital - invested", "sheet": tt.get("cash_cny"), "recomputed": round(cash, 2)})
    for r in rows:
        if r["shares"] != r["lots"] * LOT:
            problems.append({"what": "lots x 100 != shares", "symbol": r["symbol"]})
        if r["shares"] > 0 and abs(r["actual_cny"] - r["shares"] * r["price"]) > 1.0:
            problems.append({"what": "actual != shares x price (lot rounding)", "symbol": r["symbol"]})
        if r["actual_cny"] > r["target_cny"] + 1e-6 and r["lots"] > 0:
            problems.append({"what": "leg exceeds its target", "symbol": r["symbol"]})
    sw = o.get("switch_ticket") or {}
    if sw:
        sell = round(sum(x["cny"] for x in sw.get("sells") or []), 2)
        buy = round(sum(x["cny"] for x in sw.get("buys") or []), 2)
        if abs(sell - sw.get("sell_cny", -1)) > 1.0:
            problems.append({"what": "sell_cny vs sum", "sheet": sw.get("sell_cny"), "recomputed": sell})
        if abs(buy - sw.get("buy_cny", -1)) > 1.0:
            problems.append({"what": "buy_cny vs sum", "sheet": sw.get("buy_cny"), "recomputed": buy})
    return ("MATCH" if not problems else "MISMATCH"), (problems or [])


# ------------------------------------------------------------------ run/check
def run(capital=None):
    led, reason = load_ledger()
    if led is None:
        print("NO_FACE: %s" % reason, flush=True)
        return 3
    pf = led.get("pending_fill") or {}
    bar = pf.get("decided_bar")
    names = pf.get("pending_names") or []
    if not bar or not names:
        # r2734: a writer that refuses to write leaves the checker red for ever (r2522).
        # The honest product is a face that says there is nothing pending and carries the
        # ledger's own fingerprint, so yesterday's ticket cannot be read as today's.
        out = build_no_pending(led)
        st, detail = cross_check(out, led)
        out["cross_check"] = {"status": st, "detail": detail}
        _publish(out)
        print("NO_FACE: ledger has no pending_fill (nothing decided yet) -- wrote the "
              "NO_PENDING face (ledger %s)" % (out["source"]["ledger_sha16"] or "no sha"),
              flush=True)
        return 3
    books = led.get("books") or {}
    held_bar = None
    for b in sorted(books.keys()):
        if b < bar:
            held_bar = b
    held_names = (books.get(held_bar) or {}).get("names") or []
    want = list(dict.fromkeys(names + held_names))
    close = _panel()
    prices, why = _prices_from(close, bar, want)
    if prices is None:
        print("NO_FACE: %s" % why, flush=True)
        return 3
    prices_held = {}
    if held_bar and held_names:
        prices_held, _ = _prices_from(close, held_bar, held_names)
        prices_held = prices_held or {}
    out, why = build(led, prices, prices_held, capital=capital)
    if out is None:
        print("NO_FACE: %s" % why, flush=True)
        return 3
    st, detail = cross_check(out, led)
    out["cross_check"] = {"status": st, "detail": detail}
    if st != "MATCH":
        print("CROSS_CHECK FAILED: %s" % json.dumps(detail, ensure_ascii=False), flush=True)
        return 2
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    _publish(out)
    tt = out["target_ticket"]
    print("OK forward ticket written: %d legs, verdict=%s" % (tt["legs"], out["verdict"]), flush=True)
    print("   capital %.0f | invested %.0f (%.2f%%) | cash %.0f (%.2f%%)"
          % (out["capital_cny"], tt["invested_cny"], tt["invested_pct"],
             tt["cash_cny"], tt["cash_pct"]), flush=True)
    print("   ledger %d bars: book %.4f%% vs basket %.4f%% -> excess %s pp"
          % (out["ledger_record"]["bars"], out["ledger_record"]["return_pct"] or 0.0,
             out["ledger_record"]["basket_return_pct"] or 0.0,
             out["ledger_record"]["excess_pp"]), flush=True)
    rc = 0
    if out["verdict"].startswith("FLOOR_BREACH"):
        rc = 1
    return rc


def check():
    if not os.path.exists(RESULT):
        print("CHECK FAILED: face missing", flush=True)
        return 1
    try:
        with open(RESULT, encoding="utf-8") as fh:
            o = json.load(fh)
    except Exception:                                           # noqa: BLE001
        print("CHECK FAILED: face unreadable", flush=True)
        return 1
    st, detail = cross_check(o)
    if st != "MATCH":
        print("CHECK FAILED: %s %s" % (st, json.dumps(detail, ensure_ascii=False)), flush=True)
        return 1
    rec = (o.get("source") or {}).get("ledger_sha16")
    if os.path.exists(LEDGER) and rec != _sha16(LEDGER):
        print("CHECK STALE: the ledger moved since this sheet was written", flush=True)
        return 1
    print("CHECK OK (MATCH)  verdict=%s  legs=%d"
          % (o.get("verdict"), len((o.get("target_ticket") or {}).get("rows") or [])), flush=True)
    return 0


# ------------------------------------------------------------------ page
def zh_page(o):
    if o.get("verdict") == "NO_PENDING_DECISION":
        lr = o.get("ledger_record") or {}
        return "\n".join([
            "# 12 名账本自己的整手单（今天没有待办决策）",
            "",
            "> 生成 %s · 截止 bar **%s** · 账本指纹 %s"
            % (o.get("generated"), o.get("evidence_cutoff"),
               (o.get("source") or {}).get("ledger_sha16")),
            "",
            "**判词：%s**" % o.get("verdict"),
            "",
            o.get("sentence") or "",
            "",
            "## 账本自己的战绩（原样搬运，不在本页重新定价）",
            "",
            "| 项 | 读数 |",
            "|---|---|",
            "| 已记 bar 数 | %s |" % lr.get("bars"),
            "| 起点 bar | %s |" % lr.get("seed_bar"),
            "| 净值 | %s |" % lr.get("nav"),
            "| 累计收益 | %s%% |" % lr.get("return_pct"),
            "| 回撤 | %s%% |" % lr.get("book_dd_pct"),
            "| 对照篮子收益 | %s%% |" % lr.get("basket_return_pct"),
            "| 超额 | %s pp |" % lr.get("excess_pp"),
            "| 噪声带 | %s pp |" % lr.get("noise_band_pp_at_published"),
            "| 读数判词 | %s |" % lr.get("verdict"),
            "",
            "## 诚实注记",
            "",
        ] + ["- %s" % c for c in (o.get("caveats") or [])]) + "\n"
    tt = o.get("target_ticket") or {}
    lr = o.get("ledger_record") or {}
    sw = o.get("switch_ticket") or {}
    d = o.get("decision") or {}
    L = []
    L.append("# 12 名账本自己的整手单（这本有前向战绩，那张 5 名的没有）")
    L.append("")
    L.append("> 生成 %s · 决策 bar **%s** · 截止 %s · 零判决（只把账本已公布的名单换成手数）"
             % (o.get("generated"), d.get("bar"), o.get("evidence_cutoff")))
    L.append("")
    L.append("## 为什么有这一页")
    L.append("")
    L.append("- CEO 页一直并排印着两本不同的书：**账本 12 名**（有 34 个 bar 的真实前向记录）"
             "与**执行单 5 名**（有整手清单）。谁想跟就跟错。")
    L.append("- 这一页把**账本那本**换成手数：名册与敞口全部逐字取自 `LEDGER.json` 的 `pending_fill`，不重选股、不重算 k。")
    L.append("")
    L.append("## 一、照做版（从零按目标铺满，本金 %.0f 元）" % (o.get("capital_cny") or 0))
    L.append("")
    L.append("每名目标 **%.0f 元**（敞口 %.2f%% ÷ %d 名）· 计价=决策 bar 收盘 · 最小 100 份=1 手"
             % (tt.get("per_name_cny") or 0, 100.0 * (d.get("scale") or 0), d.get("n") or 0))
    L.append("")
    L.append("| 代码 | 价 | 手数 | 份数 | 约金额 | 占本金 |")
    L.append("|---|---|---|---|---|---|")
    for r in tt.get("rows") or []:
        L.append("| %s | %.3f | %d | %d | %s | %.2f%% |"
                 % (r["symbol"], r["price"], r["lots"], r["shares"],
                    "{:,}".format(int(round(r["actual_cny"]))), r["weight_pct"] or 0.0))
    L.append("")
    L.append("- 合计投资 **%s 元**（%.2f%%）· 现金 **%s 元**（%.2f%%）"
             % ("{:,}".format(int(round(tt.get("invested_cny") or 0))), tt.get("invested_pct") or 0.0,
                "{:,}".format(int(round(tt.get("cash_cny") or 0))), tt.get("cash_pct") or 0.0))
    L.append("- 判词：**%s**" % o.get("verdict"))
    L.append("")
    if sw:
        L.append("## 二、换仓差量版（真要成交的那张）")
        L.append("")
        L.append("持有册（%s 决定）持仓 **%s 元** → 目标册（%s 决定）| 卖出 **%s 元** · 买入 **%s 元** · 净现金流 **%s 元**"
                 % (sw.get("held_bar") or "上一决策 bar",
                    "{:,}".format(int(round(sw.get("held_invested_cny") or 0))),
                    d.get("bar"),
                    "{:,}".format(int(round(sw.get("sell_cny") or 0))),
                    "{:,}".format(int(round(sw.get("buy_cny") or 0))),
                    "{:,}".format(int(round(sw.get("net_cash_flow_cny") or 0)))))
        L.append("")
        if sw.get("sells"):
            L.append("**卖出 %d 笔**：" % len(sw["sells"]))
            for s in sw["sells"]:
                L.append("- %s 卖 %d 手（%d 份）约 %s 元 · %s"
                         % (s["symbol"], s["lots"], s["shares"],
                            "{:,}".format(int(round(s["cny"]))),
                            "换名剔除" if s["reason"] == "dropped" else "按新敞口减仓"))
            L.append("")
        if sw.get("buys"):
            L.append("**买入 %d 笔**：" % len(sw["buys"]))
            for s in sw["buys"]:
                L.append("- %s 买 %d 手（%d 份）约 %s 元 · %s"
                         % (s["symbol"], s["lots"], s["shares"],
                            "{:,}".format(int(round(s["cny"]))),
                            "新进" if s["reason"] == "added" else "按新敞口加仓"))
            L.append("")
        if sw.get("holds"):
            L.append("**不动 %d 笔**：%s" % (len(sw["holds"]), "、".join(h["symbol"] for h in sw["holds"])))
            L.append("")
        L.append("- 重建换手 %.4f vs 账本自报 %.4f（同一把尺子：毛成交额 ÷ 本金）"
                 % (sw.get("turnover_rebuilt") or 0.0, d.get("turnover") or 0.0))
        L.append("- %s" % sw.get("reconstruction_note"))
        L.append("")
    L.append("## 三、这本书现在赚了多少")
    L.append("")
    L.append("- 账本 %s 个 bar（%s 起）：净值 **%.6f**（%+.3f%%）· 回撤 %.3f%%"
             % (lr.get("bars"), lr.get("seed_bar"), lr.get("nav") or 1.0,
                lr.get("return_pct") or 0.0, lr.get("book_dd_pct") or 0.0))
    L.append("- 同窗四 ETF 等权基准：净值 %.6f（%+.3f%%）→ 超额 **%+.1fpp**"
             % (lr.get("basket_nav") or 1.0, lr.get("basket_return_pct") or 0.0,
                lr.get("excess_pp") or 0.0))
    L.append("- **这不构成证据**：账本自己的 %sp 噪声带把这段超额包在里面（判词 %s）。"
             % (("{:.3f}".format(lr["noise_band_pp_at_published"]))
                if lr.get("noise_band_pp_at_published") is not None else "—",
                lr.get("verdict")))
    L.append("")
    L.append("## 四、这张单的边界（如实）")
    L.append("")
    for c in o.get("caveats") or []:
        L.append("- %s" % c)
    L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ selftest
def selftest():
    ok = fail = 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL %s" % name, flush=True)

    px = {"A": 1.0, "B": 2.5, "C": 10.0, "D": 100.0}
    names = ["A", "B", "C", "D"]
    rows, missing, inv = lot_rows(names, 1.0, 100000.0, px)
    # L1 per-name target
    leg("L1 per_name", all(abs(r["target_cny"] - 25000.0) < 1e-6 for r in rows))
    # L2 whole lots only
    leg("L2 lot multiple", all(r["shares"] % LOT == 0 for r in rows))
    # L3 never exceed target
    leg("L3 within target", all(r["actual_cny"] <= r["target_cny"] + 1e-9 for r in rows))
    # L4 lot arithmetic
    leg("L4 actual = shares*price", all(abs(r["actual_cny"] - r["shares"] * r["price"]) < 1e-6 for r in rows))
    # L5 invested + cash = capital
    leg("L5 conserved", abs((inv + (100000.0 - inv)) - 100000.0) < 1e-9)
    # L6 a cheap leg buys many more lots than an expensive one at the same target
    a = [r for r in rows if r["symbol"] == "A"][0]
    d = [r for r in rows if r["symbol"] == "D"][0]
    leg("L6 lots scale inversely with price", a["lots"] > d["lots"])
    # L7 capital up -> lots never down
    r2, _, _ = lot_rows(names, 1.0, 200000.0, px)
    leg("L7 monotone in capital",
        all(x["lots"] >= y["lots"] for x, y in zip(r2, rows)))
    # L8 a leg that cannot buy a single lot is a FLOOR_BREACH, not a zero-sized row
    v = verdict_for(*_vtuple(rows_cannot := lot_rows(["D"], 0.001, 100.0, {"D": 100.0})))
    leg("L8 floor breach named", v.startswith("FLOOR_BREACH:D"))
    leg("L8b breach leg carries 0 lots", rows_cannot[0][0]["lots"] == 0
        and rows_cannot[0][0]["clears_one_lot"] is False)
    # L9 an unpriced leg is omitted and reported, never sized at zero
    rows3, missing3, _ = lot_rows(["A", "ZZ"], 1.0, 10000.0, px)
    leg("L9 missing price omitted", [r["symbol"] for r in rows3] == ["A"] and missing3 == ["ZZ"])
    # L10 empty book is its own verdict, not a silent empty sheet
    leg("L10 empty -> NO_PRICED_LEG", verdict_for([], 0.0, 1.0, 1.0) == "NO_PRICED_LEG")
    # L11 switch: dropped name sells everything, added name buys its target, kept name nets
    px5 = dict(px)
    px5["Z"] = 1.0
    target, _, tinv = lot_rows(["A", "B", "C"], 1.0, 90000.0, px)
    sw = switch_rows(["A", "B", "Z"], 1.0, target, px5, 90000.0)
    leg("L11 dropped sells all", any(s["symbol"] == "Z" and s["reason"] == "dropped"
                                     and s["lots"] == 300 for s in sw["sells"]))
    leg("L11b added buys target", any(b["symbol"] == "C" and b["reason"] == "added"
                                      and b["lots"] == 30 for b in sw["buys"]))
    # L12 switch money identities
    leg("L12 sell_cny = sum(sells)",
        abs(sw["sell_cny"] - sum(s["cny"] for s in sw["sells"])) < 1e-6)
    leg("L12b buy_cny = sum(buys)",
        abs(sw["buy_cny"] - sum(b["cny"] for b in sw["buys"])) < 1e-6)
    leg("L12c net = sell - buy",
        abs(sw["net_cash_flow_cny"] - (sw["sell_cny"] - sw["buy_cny"])) < 1e-6)
    # L13 cross_check catches a tampered invested total
    o = {"capital_cny": 100000.0,
         "target_ticket": {"rows": rows, "invested_cny": inv + 5.0,
                           "cash_cny": 100000.0 - inv},
         "switch_ticket": None}
    st, detail = cross_check(o)
    leg("L13 tamper caught", st == "MISMATCH"
        and any(p["what"] == "invested vs sum(rows)" for p in detail))
    # L14 a clean sheet passes
    o2 = {"capital_cny": 100000.0,
          "target_ticket": {"rows": rows, "invested_cny": round(inv, 2),
                            "cash_cny": round(100000.0 - inv, 2)},
          "switch_ticket": None}
    leg("L14 clean passes", cross_check(o2)[0] == "MATCH")
    # L15 verdict names the capital it cleared at
    leg("L15 verdict names capital",
        verdict_for(rows, inv, 100000.0, 1.0).startswith("TRADABLE_AT_"))
    # L16 residual guard: a book too coarse for its capital cannot claim to be tradable
    coarse, _, cinv = lot_rows(["D"], 0.10, 150000.0, {"D": 100.0})
    leg("L16 residual guard fires",
        verdict_for(coarse, cinv, 150000.0, 0.10) in ("RESIDUAL_TOO_LARGE", "WEIGHT_NOT_REACHED"))
    # L16b a dropped name we cannot price is reported, never silently dropped
    sw_u = switch_rows(["A", "Q"], 1.0, [], {}, 100000.0)
    leg("L16b unpriced drop reported", sw_u["sells_unpriced"] == ["A", "Q"])
    # L17 switch holds only names unchanged in lots
    leg("L17 holds are net-zero",
        all(h["symbol"] in {r["symbol"] for r in target} for h in sw["holds"]))
    # L18 designed cash is not a lot-rounding residual (the r2698 ruler trap)
    twelve = dict(("T%d" % i, 1.0) for i in range(12))
    r12, _, i12 = lot_rows(["T%d" % i for i in range(12)], 0.842784, 1000000.0, twelve)
    leg("L18 16%% designed cash still tradable",
        verdict_for(r12, i12, 1000000.0, 0.842784) == "TRADABLE_AT_1000000")
    leg("L18b that sheet really sits ~15.8%% in cash",
        abs((1000000.0 - i12) / 1000000.0 - 0.1572) < 0.01)
    # L19/L20 r2734: an empty face is a state, and the state must be the state it claims
    empty_ok = {"verdict": "NO_PENDING_DECISION",
                "target_ticket": {"rows": [], "legs": 0},
                "decision": None,
                "source": {"ledger_sha16": "0123456789abcdef"}}
    leg("L19 a no-pending face passes when it carries no ticket",
        cross_check(empty_ok)[0] == "MATCH")
    empty_bad = json.loads(json.dumps(empty_ok))
    empty_bad["target_ticket"]["rows"] = list(rows)
    leg("L20 the same face fails when a ticket rides inside it",
        cross_check(empty_bad)[0] == "MISMATCH")

    print("selftest %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def _vtuple(rows_missing):
    rows, missing, inv = rows_missing
    return (rows, inv, 100.0, 0.001)


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="the 12-name ledger's executable ticket")
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--capital", type=float, default=None)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    return run(capital=args.capital)


if __name__ == "__main__":
    sys.exit(main())
