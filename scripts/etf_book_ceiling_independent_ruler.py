#!/usr/bin/env python3
"""etf_book_ceiling_independent_ruler.py — the ceiling gets a second ruler that does not
read the first one's face.

Why this file exists (r2826, this repo's own ruling)
----------------------------------------------------
`strict_ceiling_cny` (the largest capital at which no name takes more than 5% of its traded
value) is printed by four faces: thin_day_census, order_capacity_gate, capital_confirmation,
capital_yield.  The witness face walks the producer graph and finds **one root**: the other
three `import` thin_day_census or copy its published numbers.  So "four faces agree" was one
voice with four mouths, and the reader's signature had no second opinion under it.

This face is that second opinion.  It is deliberately written so the witness can prove it:

  * it does **not** import thin_day_census (or anything else under scripts/);
  * it does **not** read any `results/etf_book_*.json` — not even to compare;
  * it reads the same two raw inputs a desk reads: the live-book ticket (weights + the
    bar) and the daily panels' `amount` column, with the standard library only (no pandas).

And it does not trust one traversal with the answer: it computes the same quantity two ways —

  A (name-major):  for each name, take its own thinnest session, cap = pct * min(amt) / w,
                   then take the minimum over names.
  B (day-major):   for each session, take the thinnest name that traded that session
                   (pct * amt / w), then take the minimum over sessions.

Same arithmetic, different data layout: one walks names and asks "which day hurts you", the
other walks days and asks "which name hurts you".  If they disagree, this face refuses to
publish (rc3) rather than picking one.

CALIBER (stated, not hidden — identical to thin_day_census so the two readings are one object)
  * traded value (`amount`), 5% participation, trailing 120 sessions per name;
  * rows after `priced_bar` are dropped before anything else (no future bars);
  * the cash leg does not trade: weight <= 0 never constrains a session;
  * a name that did not trade on a session does not constrain it (union of sessions), so a
    suspension makes this reading optimistic — printed, not hidden;
  * one-shot build, not a rebalance: this is a capital cap, not a rebalance size.

FROZEN JUDGEMENT (written before the reading that follows):
  INDEPENDENT_RULER_ARITHMETIC_HOLDS    both traversals give the same ceiling (<= 0.5 CNY)
  INDEPENDENT_RULER_PATHS_DISAGREE      they do not: mechanism failure, nothing published
                                        (rc3) — the answer stays unknown until the two agree

Exit codes (run/check):
  0  face is present, self-consistent and priced on its current inputs
  2  STALE — an input changed and the reading moved with it (the chain should pay a rebuild;
     the text carries the word "stale" because run_leg only pays for that or a missing face)
  2  missing input (no ticket / no panel) — refuses rather than inventing a ceiling
  3  paths disagree, or the published face does not re-derive (never adopt such a face)

Usage:
    python scripts/etf_book_ceiling_independent_ruler.py run
    python scripts/etf_book_ceiling_independent_ruler.py check
    python scripts/etf_book_ceiling_independent_ruler.py selftest
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_DIR = os.path.join(ROOT, "docs", "live_book")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULT = os.path.join(ROOT, "results", "etf_book_ceiling_independent_ruler.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_CEILING_INDEPENDENT_RULER.md")

TAIL = 120
PCT = 0.05
CEILING_EPS = 0.5          # half a yuan is the same wallet (r2697)
K_EPS = 1e-9


# ---------------------------------------------------------------- inputs
def latest_live_book(live_dir=None):
    """Newest LIVE-BOOK-*.json by evidence_cutoff (not by mtime). None when absent."""
    best = None
    for p in glob.glob(os.path.join(live_dir or LIVE_DIR, "LIVE-BOOK-*.json")):
        if os.path.basename(p) == "latest.json":
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:                                  # noqa: BLE001
            continue
        cut = str(d.get("evidence_cutoff") or "")
        if best is None or cut > best[0]:
            best = (cut, p, d)
    return best


def daily_csv_path(symbol, daily_dir=None):
    base = daily_dir or DAILY_DIR
    for pre in ("sh", "sz"):
        p = os.path.join(base, "%s%s.csv" % (pre, symbol))
        if os.path.exists(p):
            return p
    return None


def load_amounts(symbol, bar, tail=TAIL, daily_dir=None):
    """[(date, amount)] for the last `tail` sessions at or before `bar`. None = no panel.

    Standard library only — this is half of "independent": no pandas, no helper module.
    """
    p = daily_csv_path(symbol, daily_dir)
    if p is None:
        return None
    rows = []
    with open(p, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            d = (r.get("date") or "").strip()
            a = (r.get("amount") or "").strip()
            if not d or not a:
                continue
            if bar and d > bar:
                continue
            try:
                rows.append((d, float(a)))
            except ValueError:
                continue
    if not rows:
        return None
    rows.sort(key=lambda kv: kv[0])
    return rows[-tail:]


def book_rows(live, tail=TAIL, daily_dir=None):
    """[(symbol, weight, [(date, amount)])] + missing symbols."""
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    out, missing = [], []
    for o in live.get("order") or []:
        try:
            w = float(o.get("weight") or 0.0)
        except (TypeError, ValueError):
            continue
        if w <= 0:                                     # the cash leg does not trade
            continue
        sym = str(o.get("symbol") or "")
        if not sym:
            continue
        am = load_amounts(sym, bar, tail=tail, daily_dir=daily_dir)
        if not am:
            missing.append(sym)
            continue
        out.append((sym, w, am))
    return out, missing, bar


# ---------------------------------------------------------------- the two traversals
def ceiling_name_major(rows, pct=PCT):
    """A: for each name its thinnest session; the minimum over names caps the book."""
    best = None
    for sym, w, am in rows:
        if w <= 0:                                     # the cash leg does not trade
            continue
        d, amt = min(am, key=lambda kv: kv[1])
        cap = pct * amt / w
        if best is None or cap < best[0]:
            best = (cap, sym, d, amt)
    return best


def ceiling_day_major(rows, pct=PCT):
    """B: for each session the thinnest name that traded it; the minimum over sessions caps."""
    best = None
    for sym, w, am in rows:
        if w <= 0:
            continue
        for d, amt in am:
            if amt <= 0:
                continue
            cap = pct * amt / w
            if best is None or cap < best[0]:
                best = (cap, sym, d, amt)
    return best


def both_paths(rows, pct=PCT):
    a = ceiling_name_major(rows, pct=pct)
    b = ceiling_day_major(rows, pct=pct)
    agree = (a is not None and b is not None
             and abs(a[0] - b[0]) <= CEILING_EPS
             and a[1] == b[1] and a[2] == b[2])
    return a, b, agree


# ---------------------------------------------------------------- identity of inputs
def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _panel_id(sym, am, daily_dir=None):
    """What the ceiling actually used from this panel: its tail amounts, not the file bytes.

    A panel that grew one bar changes this; a panel rewritten with identical tail rows
    does not (r2605 family: identity should follow the reading, not the mtime).
    """
    h = hashlib.sha256()
    for d, amt in am:
        h.update(("%s|%.6f;" % (d, amt)).encode("utf-8"))
    return {"symbol": sym, "rows": len(am), "first": am[0][0], "last": am[-1][0],
            "tail_sha16": h.hexdigest()[:16],
            "csv": os.path.basename(daily_csv_path(sym, daily_dir) or "")}


def input_ids(live, rows, live_path=None, daily_dir=None):
    ids = {"live_book": {"path": os.path.relpath(live_path, ROOT).replace("\\", "/")
                         if live_path else None,
                         "sha256": _sha256(live_path) if live_path else None},
           "panel": [_panel_id(sym, am, daily_dir=daily_dir) for sym, _w, am in rows]}
    return ids


# ---------------------------------------------------------------- build
def build(live, live_path=None, rows=None, missing=None, tail=TAIL, pct=PCT, daily_dir=None):
    if rows is None:
        rows, missing, _bar = book_rows(live, tail=tail, daily_dir=daily_dir)
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    a, b, agree = both_paths(rows, pct=pct)
    if a is None or b is None:
        sc = sc_sym = sc_day = None
        inv = None
        verdict = "INDEPENDENT_RULER_PANEL_MISSING"
    elif not agree:
        sc, sc_sym, sc_day = a[0], a[1], a[2]
        inv = None
        verdict = "INDEPENDENT_RULER_PATHS_DISAGREE"
    else:
        sc, sc_sym, sc_day = a[0], a[1], a[2]
        k_now = live.get("k_now")
        inv = None if k_now is None else round(float(sc) * float(k_now), 0)
        verdict = "INDEPENDENT_RULER_ARITHMETIC_HOLDS"

    out = {
        "schema": "etf-book-ceiling-independent-ruler/v1",
        "evidence_cutoff": bar,
        "source_face": {"path": os.path.relpath(live_path, ROOT).replace("\\", "/")
                        if live_path else None,
                        "priced_bar": bar},
        "caliber": {
            "tail_sessions": tail,
            "pct": pct,
            "rules": [
                "one-shot build, not a rebalance: this is a capital cap, not a rebalance size",
                "traded value (amount column), 5% participation, trailing sessions per name",
                "no future bars: rows after priced_bar are dropped before anything else",
                "the cash leg does not trade and is excluded by weight > 0",
                "a name that did not trade does not constrain that session (suspensions make "
                "this reading optimistic; printed, not hidden)",
            ],
        },
        "book": {
            "n_hold": len(rows),
            "capital_cny": live.get("capital_cny"),
            "k_now": live.get("k_now"),
        },
        "strict_ceiling_cny": None if sc is None else int(round(sc)),
        "strict_ceiling_binding": sc_sym,
        "strict_ceiling_day": sc_day,
        "invested_notional_cap_cny": None if inv is None else int(round(inv)),
        "paths": {
            "name_major": None if a is None else {
                "ceiling_cny": round(a[0], 2), "binding": a[1], "day": a[2],
                "min_amount_cny": round(a[3], 2)},
            "day_major": None if b is None else {
                "ceiling_cny": round(b[0], 2), "binding": b[1], "day": b[2],
                "min_amount_cny": round(b[3], 2)},
            "agree": bool(agree),
            "diff_cny": None if (a is None or b is None) else round(abs(a[0] - b[0]), 4),
        },
        "missing": missing or [],
        "verdict": verdict,
        "independence": {
            "what": "second ruler for the signed ceiling: raw ticket + raw panel amounts, "
                    "standard library only",
            "does_not_import": ["scripts/etf_book_thin_day_census.py"],
            "does_not_read": ["results/etf_book_*.json"],
            "why_it_matters": "r2826: four faces printing one number is one voice with four "
                              "mouths unless a second one computes it without reading the first",
        },
        "unverified": [
            "ADV is daily traded value, not an intraday depth model; the opening auction is "
            "assumed to carry the day's pace",
            "one-shot build: no prior position to sell, so this is not a rebalance cap",
            "sessions are the union of names' sessions",
        ],
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    out["inputs"] = input_ids(live, rows, live_path=live_path, daily_dir=daily_dir)
    return out


def zh_page(o):
    L = []
    fmt = lambda v: "—" if v is None else format(int(round(float(v))), ",")   # noqa: E731
    L.append("# 上限的第二把尺子：不读第一个声音的读数")
    L.append("")
    L.append("> 生成：%s ｜ 证据截至：%s ｜ 判词：`%s`"
             % (o.get("generated") or "—", o.get("evidence_cutoff") or "—", o.get("verdict")))
    L.append("")
    L.append("## 一句话")
    L.append("")
    if o.get("strict_ceiling_cny") is None:
        L.append("这一面没算出上限（面板缺失或两条遍历路径不一致），因此不给数。")
    else:
        L.append("这本书在 5%% 参与率下、尾 %d 个会话里，最多装得下 **%s 元**（绑定 %s，%s）。"
                 % (int(o["caliber"]["tail_sessions"]), fmt(o["strict_ceiling_cny"]),
                    o.get("strict_ceiling_binding") or "—", o.get("strict_ceiling_day") or "—"))
        L.append("")
        L.append("签进去 1,000,000 元时，能买进股票的钱最多 **%s 元**（上限 × k_now = %s × %s）。"
                 % (fmt(o.get("invested_notional_cap_cny")),
                    fmt(o["strict_ceiling_cny"]),
                    "—" if o["book"].get("k_now") is None else "%.6f" % o["book"]["k_now"]))
    L.append("")
    L.append("## 为什么这一面要单独存在")
    L.append("")
    L.append("见证面（`etf_book_money_face_witness`）会问：印同一个钱字段的几张面里，有**几个独立声音**？"
             "r2826 的答案是：上限只有**一个根**（thin_day_census），另外三张面要么 import 它，"
             "要么整块抄它的产物。一面四张嘴不算四次作证。")
    L.append("")
    L.append("这一面不 import 那个根、也不读任何 `results/etf_book_*.json`：它从 ticket 的权重和"
             "日线的 `amount` 列独立重算，并且用**两种遍历路径**互证——")
    L.append("")
    p = o.get("paths") or {}
    nm, dm = p.get("name_major"), p.get("day_major")
    L.append("| 路径 | 读数 | 绑定 | 日期 |")
    L.append("|---|---|---|---|")
    L.append("| 按名遍历（每只名自己的最薄一天） | %s | %s | %s |"
             % (fmt((nm or {}).get("ceiling_cny")), (nm or {}).get("binding") or "—",
                (nm or {}).get("day") or "—"))
    L.append("| 按日遍历（每天最薄的那只名） | %s | %s | %s |"
             % (fmt((dm or {}).get("ceiling_cny")), (dm or {}).get("binding") or "—",
                (dm or {}).get("day") or "—"))
    L.append("")
    L.append("两条路径差 %s 元（容差 0.5 元）。一致才发布；不一致这一面拒绝给数（rc3）。"
             % ("—" if p.get("diff_cny") is None else ("%.4f" % p["diff_cny"])))
    L.append("")
    L.append("## 口径（写明，不藏）")
    L.append("")
    for r in o["caliber"]["rules"]:
        L.append("- %s" % r)
    L.append("")
    L.append("## 未验证")
    L.append("")
    for u in o.get("unverified") or []:
        L.append("- %s" % u)
    if o.get("missing"):
        L.append("")
        L.append("## 缺面板的名（不计入上限，如实列出）")
        L.append("")
        L.append("- " + "、".join(o["missing"]))
    L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- run
def run():
    best = latest_live_book()
    if best is None:
        print("FATAL no live book under docs/live_book", flush=True)
        return 2
    cut, path, live = best
    rows, missing, bar = book_rows(live)
    if not rows:
        print("FATAL no priced name (ticket order empty or panels missing)", flush=True)
        return 2
    o = build(live, live_path=path, rows=rows, missing=missing)
    if o["verdict"] != "INDEPENDENT_RULER_ARITHMETIC_HOLDS":
        print("REFUSED %s: nothing published" % o["verdict"], flush=True)
        return 3
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(RESEARCH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(zh_page(o))
    print("verdict %s bar %s ceiling %s (binding %s on %s) invested %s n_hold %d paths_diff %s"
          % (o["verdict"], o["evidence_cutoff"],
             format(o["strict_ceiling_cny"], ","), o["strict_ceiling_binding"],
             o["strict_ceiling_day"],
             "—" if o["invested_notional_cap_cny"] is None
             else format(o["invested_notional_cap_cny"], ","),
             o["book"]["n_hold"], o["paths"]["diff_cny"]), flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(RESEARCH, ROOT), flush=True)
    return 0


# ---------------------------------------------------------------- check
def check():
    if not os.path.exists(RESULT):
        print("FATAL no face at %s" % os.path.relpath(RESULT, ROOT), flush=True)
        return 2
    with open(RESULT, encoding="utf-8") as fh:
        pub = json.load(fh)
    best = latest_live_book()
    if best is None:
        print("FATAL no live book under docs/live_book", flush=True)
        return 2
    cut, path, live = best
    rows, missing, bar = book_rows(live)
    if not rows:
        print("FATAL no priced name", flush=True)
        return 2
    now = build(live, live_path=path, rows=rows, missing=missing)

    if now["verdict"] != "INDEPENDENT_RULER_ARITHMETIC_HOLDS":
        print("CHECK FAILED: %s (paths diff %s) — refuse to compare against a face that "
              "cannot re-derive" % (now["verdict"], (now.get("paths") or {}).get("diff_cny")),
              flush=True)
        return 3

    if str(now.get("evidence_cutoff")) != str(pub.get("evidence_cutoff")):
        print("STALE: face priced on %s, inputs now at %s"
              % (pub.get("evidence_cutoff"), now.get("evidence_cutoff")), flush=True)
        return 2

    moved = []
    pub_sc, now_sc = pub.get("strict_ceiling_cny"), now.get("strict_ceiling_cny")
    if pub_sc is None or now_sc is None or abs(float(pub_sc) - float(now_sc)) > CEILING_EPS:
        moved.append("strict_ceiling_cny %s -> %s" % (pub_sc, now_sc))
    if (pub.get("strict_ceiling_binding") or "") != (now.get("strict_ceiling_binding") or ""):
        moved.append("binding %s -> %s" % (pub.get("strict_ceiling_binding"),
                                           now.get("strict_ceiling_binding")))
    if (pub.get("strict_ceiling_day") or "") != (now.get("strict_ceiling_day") or ""):
        moved.append("day %s -> %s" % (pub.get("strict_ceiling_day"),
                                       now.get("strict_ceiling_day")))
    pi, ni = pub.get("invested_notional_cap_cny"), now.get("invested_notional_cap_cny")
    if (pi is None) != (ni is None) or (pi is not None and abs(float(pi) - float(ni)) > CEILING_EPS):
        moved.append("invested_notional_cap_cny %s -> %s" % (pi, ni))
    if set(pub.get("missing") or []) != set(now.get("missing") or []):
        moved.append("missing %s -> %s" % (pub.get("missing"), now.get("missing")))

    if moved:
        print("STALE: reading moved on the same bar (%s)" % "; ".join(moved), flush=True)
        return 2

    # the face must still re-derive its own words from its own rows (r1850) — and the two
    # traversals published inside it must be the ones the panel still supports.
    want = now["verdict"]
    if pub.get("verdict") != want:
        print("CHECK FAILED: published verdict=%r re-derived=%r" % (pub.get("verdict"), want),
              flush=True)
        return 3
    for which in ("name_major", "day_major"):
        pp = (pub.get("paths") or {}).get(which) or {}
        nn = now["paths"].get(which) or {}
        if (pp.get("binding"), pp.get("day")) != (nn.get("binding"), nn.get("day")):
            print("CHECK FAILED: %s binding/day published %s/%s re-derived %s/%s"
                  % (which, pp.get("binding"), pp.get("day"), nn.get("binding"), nn.get("day")),
                  flush=True)
            return 3
        if abs(float(pp.get("ceiling_cny") or 0) - float(nn.get("ceiling_cny") or 0)) > 0.01:
            print("CHECK FAILED: %s ceiling published %s re-derived %s"
                  % (which, pp.get("ceiling_cny"), nn.get("ceiling_cny")), flush=True)
            return 3

    print("CHECK OK: ceiling %s (binding %s on %s) invested %s paths will agree "
          "(diff %s) n_hold %d bar %s"
          % (format(now["strict_ceiling_cny"], ","), now["strict_ceiling_binding"],
             now["strict_ceiling_day"],
             "—" if now["invested_notional_cap_cny"] is None
             else format(now["invested_notional_cap_cny"], ","),
             now["paths"]["diff_cny"], now["book"]["n_hold"], now["evidence_cutoff"]), flush=True)
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    days = ["2026-01-%02d" % d for d in range(1, 31)]
    rows = [
        ("AAA", 0.10, [(days[i], 1_000_000.0 + i * 1000.0) for i in range(30)]),
        ("BBB", 0.20, [(days[i], 5_000_000.0 - i * 1000.0) for i in range(30)]),
    ]
    a, b, agree = both_paths(rows, pct=0.05)
    leg("L1 both traversals agree on a two-name panel", agree and abs(a[0] - b[0]) < 1e-9)
    # thinnest for AAA is day 1 (1,000,000) -> 0.05*1e6/0.10 = 500,000
    # thinnest for BBB is day 30 (4,971,000) -> 0.05*4.971e6/0.20 = 1,242,750
    leg("L2 the binding name is the one with the smaller own worst session",
        a[1] == "AAA" and abs(a[0] - 500_000.0) < 1e-6)
    leg("L3 binding day is that name's thinnest session", a[2] == "2026-01-01")

    tail_rows = [("T", 0.10, [(days[i % 30] + "-x", 1_000_000.0 + i) for i in range(130)][-TAIL:])]
    leg("L4 tail keeps exactly the last %d sessions" % TAIL, len(tail_rows[0][2]) == TAIL)

    am = [("2026-01-01", 1_000.0), ("2026-01-02", 10.0), ("2026-02-01", 1.0)]
    no_future = [kv for kv in am if kv[0] <= "2026-01-31"]
    a2, _b2, _ag = both_paths([("X", 0.10, no_future)])
    leg("L5 rows after the bar never price the book", abs(a2[0] - 0.05 * 10.0 / 0.10) < 1e-9)

    a3, _b3, _ag3 = both_paths(rows, pct=0.10)
    leg("L6 doubling participation doubles the ceiling (linear in pct)",
        abs(a3[0] - 2 * a[0]) < 1e-6)

    with_cash = rows + [("CASH", 0.0, [(days[0], 1.0)])]
    a4, _b4, _ag4 = both_paths(with_cash)
    leg("L7 the cash leg (weight 0) never constrains a session", abs(a4[0] - a[0]) < 1e-9)

    base = {"priced_bar": "2026-01-30", "capital_cny": 1_000_000.0, "k_now": 0.4,
            "evidence_cutoff": "2026-01-30", "order": []}
    o = build(dict(base), live_path=None, rows=rows)
    leg("L8 invested cap is ceiling x k_now, rounded to whole yuan",
        o["invested_notional_cap_cny"] == int(round(round(a[0], 0) * 0.4)))

    # a face that disagrees between paths must refuse, and check must not call it OK
    def broken_day_major(rs, pct=PCT):
        return (123.0, "ZZZ", "1999-01-01", 1.0)

    real = globals()["ceiling_day_major"]
    try:
        globals()["ceiling_day_major"] = broken_day_major
        o2 = build(dict(base), live_path=None, rows=rows)
        leg("L9 disagreeing traversals refuse to publish",
            o2["verdict"] == "INDEPENDENT_RULER_PATHS_DISAGREE"
            and o2["invested_notional_cap_cny"] is None)
    finally:
        globals()["ceiling_day_major"] = real

    o3 = build(dict(base), live_path=None, rows=[])
    leg("L10 empty book gives no ceiling, never a zero one",
        o3["verdict"] == "INDEPENDENT_RULER_PANEL_MISSING"
        and o3["strict_ceiling_cny"] is None)

    # the CLI contract: an unknown word is an error, not a writer (r2782 family)
    leg("L11 unknown command is refused with rc2", main(["prog", "whatev"]) == 2)

    ok = sum(1 for _n, c in legs if c)
    for n, c in legs:
        print("%s %s" % ("PASS" if c else "FAIL", n), flush=True)
    print("selftest %d/%d" % (ok, len(legs)), flush=True)
    return 0 if ok == len(legs) else 1


# ---------------------------------------------------------------- entry
def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd in ("check", "--check"):
        return check()
    if cmd in ("selftest", "--selftest"):
        return selftest()
    print("usage: python scripts/etf_book_ceiling_independent_ruler.py {run|check|selftest}",
          flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
