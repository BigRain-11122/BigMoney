#!/usr/bin/env python3
"""etf_book_kallow_independent_ruler.py — `k_allow` gets a second, differently-shaped path.

Why this file exists (r2828's own next milestone)
-------------------------------------------------
`k_allow` answers the question the signature depends on: *at this wallet, how big a book
weight still fits inside the thinnest name's traded value?*  Today exactly one face prints
it (the capital-confirmation face's `signed_proposal.k_allow`), and the witness face
(r2826) reports that field as **SOLE** — one voice.  r2827 gave `strict_ceiling_cny` a
second ruler; `k_allow` was left as the next open item on the same signature chain.

This face is that second voice, and it is deliberately shaped so the two paths cannot share
a bug:

  A (ceiling first)   ceiling = min_i (pct * min_amt_i / w_i);   k = k_now * ceiling / X
  B (name direct)     k = min_i (pct * min_amt_i * k_now / (w_i * X))

Path A builds a book-level number first and then scales it.  Path B never builds the ceiling
at all: it asks each name "how big may the book be before I break your participation cap?"
and takes the minimum.  Same arithmetic by construction — so if they disagree, one traversal
is wrong, and this face refuses to publish (rc3) rather than picking one.

Independence rules (same law as r2827, so the witness can prove the second voice):
  * standard library only — no pandas, no `scripts/` imports;
  * no `results/etf_book_*.json` is read, not even to compare.

CALIBER (identical to the ceiling ruler, so the two readings are one object)
  * traded value (`amount`), pct participation, trailing 120 sessions per name;
  * rows after `priced_bar` are dropped before anything else (no future bars);
  * the cash leg does not trade: weight <= 0 never constrains a session;
  * a name that did not trade on a session does not constrain it (union of sessions), so a
    suspension makes this reading optimistic — printed, not hidden;
  * one-shot build, not a rebalance: this is a capital cap, not a rebalance size.

FROZEN JUDGEMENT (written before the reading that follows):
  K_ALLOW_TWO_PATHS_AGREE       both paths give the same k_allow (relative gap <= 1e-9)
  K_ALLOW_PATHS_DISAGREE        they do not: mechanism failure, nothing published (rc3)
  K_ALLOW_INPUTS_MISSING        no live book / no priced name at all (rc2)

Exit codes (run/check):
  0  face is present, self-consistent and priced on its current inputs
  2  STALE — an input is newer than the face, or the reading moved on the same bar; the text
     carries the word "stale" because run_leg only pays for that or a missing face
  2  missing input (no live book / no panel) — refuses rather than inventing a k_allow
  3  the two paths disagree, or the published face does not re-derive (never adopt such a face)

Usage:
    python scripts/etf_book_kallow_independent_ruler.py run
    python scripts/etf_book_kallow_independent_ruler.py check
    python scripts/etf_book_kallow_independent_ruler.py selftest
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
RESULT = os.path.join(ROOT, "results", "etf_book_kallow_independent_ruler.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_KALLOW_INDEPENDENT_RULER.md")

TAIL = 120
PCT = 0.05
REL_EPS = 1e-9             # two traversals of the same arithmetic, not two estimates
CAPITAL_FLOOR = 1.0        # a wallet of zero has no k_allow (division would be a lie)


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
    """[(symbol, weight, [(date, amount)])] + missing symbols + the bar it was priced on."""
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


def weights_sum(rows):
    """The design weight the ticket implies, re-added from the order lines (r2827 caliber)."""
    return float(sum(w for _sym, w, _am in rows))


# ---------------------------------------------------------------- the two paths
def kallow_ceiling_first(rows, k_now, capital, pct=PCT):
    """A: build the book-level ceiling first, then scale it to this wallet.

    Returns (k_allow, binding_symbol, binding_day, ceiling_cny) or None.
    """
    if not rows or k_now is None or capital is None or float(capital) < CAPITAL_FLOOR:
        return None
    best = None
    for sym, w, am in rows:
        if w <= 0:
            continue
        d, amt = min(am, key=lambda kv: kv[1])
        cap = pct * amt / w
        if best is None or cap < best[0]:
            best = (cap, sym, d)
    if best is None:
        return None
    ceiling = best[0]
    return (float(k_now) * ceiling / float(capital), best[1], best[2], ceiling)


def kallow_name_direct(rows, k_now, capital, pct=PCT):
    """B: never build the ceiling — ask each name its own k cap and take the minimum.

    Returns (k_allow, binding_symbol, binding_day, implied_ceiling_cny) or None.
    The implied ceiling is printed for disclosure only; path B never uses it.
    """
    if not rows or k_now is None or capital is None or float(capital) < CAPITAL_FLOOR:
        return None
    best = None
    for sym, w, am in rows:
        if w <= 0:
            continue
        d, amt = min(am, key=lambda kv: kv[1])
        k_i = pct * amt * float(k_now) / (w * float(capital))
        if best is None or k_i < best[0]:
            best = (k_i, sym, d, pct * amt / w)
    return best


def both_paths(rows, k_now, capital, pct=PCT):
    a = kallow_ceiling_first(rows, k_now, capital, pct=pct)
    b = kallow_name_direct(rows, k_now, capital, pct=pct)
    if a is None or b is None:
        return a, b, None
    denom = max(abs(a[0]), abs(b[0]), 1e-18)
    rel = abs(a[0] - b[0]) / denom
    agree = (rel <= REL_EPS and a[1] == b[1] and a[2] == b[2])
    return a, b, (agree, rel)


# ---------------------------------------------------------------- identity of inputs
def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _panel_id(sym, am, daily_dir=None):
    p = daily_csv_path(sym, daily_dir)
    return {"symbol": sym, "panel": os.path.basename(p) if p else None,
            "rows": len(am), "last_day": am[-1][0] if am else None}


def input_ids(live, rows, live_path=None, daily_dir=None):
    out = {"live_book": {"path": os.path.relpath(live_path, ROOT).replace("\\", "/")
                         if live_path else None,
                         "sha256": _sha256(live_path) if live_path else None,
                         "evidence_cutoff": live.get("evidence_cutoff"),
                         "priced_bar": live.get("priced_bar")},
           "panels": [_panel_id(sym, am, daily_dir=daily_dir) for sym, _w, am in rows]}
    return out


# ---------------------------------------------------------------- build
def build(live, live_path=None, rows=None, missing=None, tail=TAIL, pct=PCT, daily_dir=None,
          capital=1000000.0):
    if rows is None:
        rows, missing, _bar = book_rows(live, tail=tail, daily_dir=daily_dir)
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    k_now = live.get("k_now")
    a, b, rel = both_paths(rows, k_now, capital, pct=pct)

    if a is None or b is None:
        ka = None
        verdict = "K_ALLOW_INPUTS_MISSING"
    elif not rel[0]:
        ka = a[0]
        verdict = "K_ALLOW_PATHS_DISAGREE"
    else:
        ka = a[0]
        verdict = "K_ALLOW_TWO_PATHS_AGREE"

    signed_cap = float(capital)
    inv = None if ka is None else min(signed_cap * float(k_now), float(k_now) * (a[3] if a else 0))
    k_used = None if ka is None else (float(k_now) if ka >= float(k_now) else ka)
    cash = None if inv is None else signed_cap - inv

    out = {
        "schema": "etf-book-kallow-independent-ruler/v1",
        "evidence_cutoff": bar,
        "source_face": {"path": os.path.relpath(live_path, ROOT).replace("\\", "/")
                        if live_path else None,
                        "priced_bar": bar},
        "caliber": {
            "tail_sessions": tail,
            "pct": pct,
            "rules": [
                "one-shot build, not a rebalance: this is a capital cap, not a rebalance size",
                "traded value (amount column), pct participation, trailing sessions per name",
                "no future bars: rows after priced_bar are dropped before anything else",
                "the cash leg does not trade and is excluded by weight > 0",
                "a name that did not trade does not constrain that session (suspensions make "
                "this reading optimistic; printed, not hidden)",
                "k_allow scales the whole book weight; exact only for an unchanged name set",
            ],
        },
        "book": {
            "n_hold": len(rows),
            "k_now": k_now,
            "weights_sum": round(weights_sum(rows), 8),
            "capital_cny": live.get("capital_cny"),
            "signed_nav_cny": signed_cap,
        },
        "signed_proposal": {
            "capital_cny": signed_cap,
            "k_allow": None if ka is None else round(float(ka), 9),
            "k_used": None if k_used is None else round(float(k_used), 6),
            "investable_cny": None if inv is None else round(float(inv), 0),
            "cash_cny": None if cash is None else round(float(cash), 0),
            "verdict": ("FITS_AT_CURRENT_WEIGHT"
                        if (ka is not None and k_now is not None and ka >= float(k_now))
                        else ("WEIGHT_MUST_DROP_TO_K" if ka is not None else "NO_HELD_NAME")),
        },
        "strict_ceiling_cny": None if a is None else int(round(a[3])),
        "strict_ceiling_binding": None if a is None else a[1],
        "strict_ceiling_day": None if a is None else a[2],
        "paths": {
            "ceiling_first": None if a is None else {
                "k_allow": round(a[0], 9), "binding": a[1], "day": a[2],
                "ceiling_cny": round(a[3], 2)},
            "name_direct": None if b is None else {
                "k_allow": round(b[0], 9), "binding": b[1], "day": b[2],
                "implied_ceiling_cny": round(b[3], 2)},
            "agree": None if rel is None else bool(rel[0]),
            "rel_diff": None if rel is None else rel[1],
        },
        "missing": missing or [],
        "verdict": verdict,
        "independence": {
            "what": "second path for k_allow: per-name caps taken directly, never building a "
                    "book-level ceiling; raw ticket + raw panel amounts, standard library only",
            "does_not_import": ["scripts/etf_book_capital_confirmation.py",
                                "scripts/etf_book_order_capacity_gate.py",
                                "scripts/etf_book_thin_day_census.py"],
            "does_not_read": ["results/etf_book_*.json"],
            "why_it_matters": "r2826: a field printed by one face is one voice; r2828 left "
                              "k_allow as the last sole money field on the signature chain",
        },
        "unverified": [
            "ADV is daily traded value, not an intraday depth model; the opening auction is "
            "assumed to carry the day's pace",
            "one-shot build: no prior position to sell, so this is not a rebalance cap",
            "the cash leg is excluded by weight > 0; a negative (short) weight would be "
            "dropped with it — this book does not take shorts on the invested legs",
            "k_now is consumed from the live-book ticket (the design weight); the same ticket "
            "prints weights_sum within one rounding step, and that gap is disclosed not judged",
        ],
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    out["inputs"] = input_ids(live, rows, live_path=live_path, daily_dir=daily_dir)
    return out


def zh_page(o):
    L = []
    L.append("# k_allow 的第二条路：不先造书级上限")
    L.append("")
    L.append("> 生成：%s ｜ 证据截至：%s ｜ 判词：`%s`"
             % (o.get("generated") or "—", o.get("evidence_cutoff") or "—", o.get("verdict")))
    L.append("")
    L.append("## 一句话")
    L.append("")
    sp = o.get("signed_proposal") or {}
    bk = o.get("book") or {}
    paths = o.get("paths") or {}
    if o.get("verdict") == "K_ALLOW_TWO_PATHS_AGREE":
        L.append("在这本书、这个钱包（%s 元）上，`k_allow` 由两条形状不同的算术各自算出，"
                 "结果一致：**%s**（约束来自 %s 的 %s）。"
                 % (format(int(sp.get("capital_cny") or 0), ","),
                    ("%.9f" % sp.get("k_allow")) if sp.get("k_allow") is not None else "—",
                    o.get("strict_ceiling_binding") or "—", o.get("strict_ceiling_day") or "—"))
    else:
        L.append("两条路没有走出一致的 `k_allow`（判词 `%s`），本面拒绝发布读数。"
                 % o.get("verdict"))
    L.append("")
    L.append("## 两条路各是什么")
    L.append("")
    L.append("| 路 | 算法 | 结果 |")
    L.append("|---|---|---|")
    cf = paths.get("ceiling_first") or {}
    nd = paths.get("name_direct") or {}
    L.append("| A 先造上限 | `min_i(pct·min_amt_i/w_i)` 后乘 `k_now / 资本` | %s |"
             % (("%.9f" % cf.get("k_allow")) if cf.get("k_allow") is not None else "—"))
    L.append("| B 逐名直算 | `min_i(pct·min_amt_i·k_now /(w_i·资本))`，从不造上限 | %s |"
             % (("%.9f" % nd.get("k_allow")) if nd.get("k_allow") is not None else "—"))
    L.append("")
    if paths.get("rel_diff") is not None:
        L.append("相对差 **%s**（门槛 1e-9，`k_allow` 一旦有两条路就不再是单声）。"
                 % ("%.3e" % paths["rel_diff"]))
        L.append("")
    L.append("## 读数")
    L.append("")
    L.append("- 书：`n_hold=%s`，设计权重 `k_now=%s`，票面权重和 `%s`"
             % (bk.get("n_hold"), bk.get("k_now"), bk.get("weights_sum")))
    L.append("- 上限：%s 元（绑定 %s @ %s）"
             % (format(int(o.get("strict_ceiling_cny") or 0), ",") if o.get("strict_ceiling_cny")
                else "—", o.get("strict_ceiling_binding") or "—",
                o.get("strict_ceiling_day") or "—"))
    L.append("- 这个钱包：`k_allow=%s` → 可执行权重 `k_used=%s`、可投 %s 元、现金 %s 元"
             % (sp.get("k_allow"), sp.get("k_used"),
                format(int(sp.get("investable_cny") or 0), ",") if sp.get("investable_cny")
                is not None else "—",
                format(int(sp.get("cash_cny") or 0), ",") if sp.get("cash_cny") is not None
                else "—"))
    L.append("")
    L.append("## 为什么这条面存在")
    L.append("")
    L.append("r2826 的见证面把这根链上的 `strict_ceiling_cny` 从「一面四嘴」判成两根独立声音，"
             "但 `k_allow`（CEO 签字时决定「这个钱包能开多大仓位」的那个数）当时仍是单声。"
             "r2827 给了上限第二把尺子，r2828 把两张面接进冒烟；本面补上最后一块："
             "`k_allow` 自己的第二条路。")
    L.append("")
    L.append("## 诚实边界")
    L.append("")
    for u in o.get("unverified") or []:
        L.append("- %s" % u)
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
    if o["verdict"] != "K_ALLOW_TWO_PATHS_AGREE":
        print("REFUSED %s: nothing published" % o["verdict"], flush=True)
        return 3
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(RESEARCH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(zh_page(o))
    print("verdict %s bar %s k_allow %.9f (binding %s on %s) ceiling %s k_used %s "
          "rel_diff %.3e n_hold %d"
          % (o["verdict"], o["evidence_cutoff"], o["signed_proposal"]["k_allow"],
             o["strict_ceiling_binding"], o["strict_ceiling_day"],
             format(o["strict_ceiling_cny"], ","), o["signed_proposal"]["k_used"],
             o["paths"]["rel_diff"], o["book"]["n_hold"]), flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(RESEARCH, ROOT), flush=True)
    return 0


# ---------------------------------------------------------------- check
def _newest_input_mtime(rows):
    newest = 0.0
    for _sym, _w, am in rows:
        p = daily_csv_path(_sym)
        if p:
            newest = max(newest, os.path.getmtime(p))
    best = latest_live_book()
    if best is not None:
        newest = max(newest, os.path.getmtime(best[1]))
    return newest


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

    # r2522/r2822: a check that only re-derives itself goes green on an old bar forever.
    # The text must carry the word "stale" or run_leg will not pay the rebuild.
    if _newest_input_mtime(rows) > os.path.getmtime(RESULT) + 1e-6:
        print("STALE: an input was written after this face — rebuild it", flush=True)
        return 2

    if now["verdict"] != "K_ALLOW_TWO_PATHS_AGREE":
        print("CHECK FAILED: %s (rel diff %s) — refuse to compare against a face that "
              "cannot re-derive" % (now["verdict"], (now.get("paths") or {}).get("rel_diff")),
              flush=True)
        return 3

    if str(now.get("evidence_cutoff")) != str(pub.get("evidence_cutoff")):
        print("STALE: face priced on %s, inputs now at %s"
              % (pub.get("evidence_cutoff"), now.get("evidence_cutoff")), flush=True)
        return 2

    moved = []
    pu, nu = pub.get("signed_proposal") or {}, now.get("signed_proposal") or {}
    pk, nk = pu.get("k_allow"), nu.get("k_allow")
    if pk is None or nk is None or abs(float(pk) - float(nk)) > 1e-6:
        moved.append("k_allow %s -> %s" % (pk, nk))
    pc, nc = pub.get("strict_ceiling_cny"), now.get("strict_ceiling_cny")
    if pc is None or nc is None or abs(float(pc) - float(nc)) > 0.5:
        moved.append("strict_ceiling_cny %s -> %s" % (pc, nc))
    if (pub.get("strict_ceiling_binding") or "") != (now.get("strict_ceiling_binding") or ""):
        moved.append("binding %s -> %s" % (pub.get("strict_ceiling_binding"),
                                           now.get("strict_ceiling_binding")))
    if (pub.get("strict_ceiling_day") or "") != (now.get("strict_ceiling_day") or ""):
        moved.append("day %s -> %s" % (pub.get("strict_ceiling_day"),
                                       now.get("strict_ceiling_day")))
    if set(pub.get("missing") or []) != set(now.get("missing") or []):
        moved.append("missing %s -> %s" % (pub.get("missing"), now.get("missing")))

    if moved:
        print("STALE: reading moved on the same bar (%s)" % "; ".join(moved), flush=True)
        return 2

    # the face must still re-derive its own words from its own rows (r1850) — and the two
    # paths published inside it must be the ones the panel still supports.
    if pub.get("verdict") != now["verdict"]:
        print("CHECK FAILED: published verdict=%r re-derived=%r"
              % (pub.get("verdict"), now["verdict"]), flush=True)
        return 3
    for which in ("ceiling_first", "name_direct"):
        pp = (pub.get("paths") or {}).get(which) or {}
        nn = now["paths"].get(which) or {}
        if (pp.get("binding"), pp.get("day")) != (nn.get("binding"), nn.get("day")):
            print("CHECK FAILED: %s binding/day published %s/%s re-derived %s/%s"
                  % (which, pp.get("binding"), pp.get("day"),
                     nn.get("binding"), nn.get("day")), flush=True)
            return 3
        if abs(float(pp.get("k_allow") or 0) - float(nn.get("k_allow") or 0)) > 1e-6:
            print("CHECK FAILED: %s k_allow published %s re-derived %s"
                  % (which, pp.get("k_allow"), nn.get("k_allow")), flush=True)
            return 3

    print("CHECK OK: k_allow %.9f (binding %s on %s) ceiling %s paths_rel_diff %.3e "
          "n_hold %d bar %s"
          % (now["signed_proposal"]["k_allow"], now["strict_ceiling_binding"],
             now["strict_ceiling_day"], format(now["strict_ceiling_cny"], ","),
             now["paths"]["rel_diff"], now["book"]["n_hold"], now["evidence_cutoff"]),
          flush=True)
    return 0


# ---------------------------------------------------------------- selftest
def _rows(spec):
    """spec: [(sym, weight, [(day, amount)])] — a hand-made book for offline legs."""
    return [(s, w, list(am)) for s, w, am in spec]


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    slim = _rows([("A", 0.5, [("d1", 10_000_000.0), ("d2", 9_000_000.0)]),
                  ("B", 0.5, [("d1", 30_000_000.0), ("d2", 40_000_000.0)])])
    # A's thinnest session caps the book: 0.05*9,000,000/0.5 = 900,000 CNY
    a, b, rel = both_paths(slim, k_now=0.4, capital=1_000_000.0)
    leg("L1 两条路同解", a is not None and b is not None and rel[0]
        and abs(a[0] - 0.4 * 900_000.0 / 1_000_000.0) < 1e-15)

    # the binding name is A (thin) not B (fat), on A's thinnest day
    leg("L2 绑定名字与日子", a[1] == "A" and a[2] == "d2" and b[1] == "A" and b[2] == "d2")

    # k_allow scales 1/capital: half the wallet, twice the weight
    a2 = kallow_ceiling_first(slim, 0.4, 500_000.0)
    leg("L3 与钱包反比", a2 is not None and abs(a2[0] - 2 * a[0]) < 1e-15)

    # the cash leg (w <= 0) never constrains: a zero-weight zero-amount name changes nothing
    with_cash = slim + [("CASH", 0.0, [("d1", 1.0), ("d2", 1.0)])]
    a3, b3, rel3 = both_paths(with_cash, 0.4, 1_000_000.0)
    leg("L4 现金腿不约束", rel3[0] and abs(a3[0] - a[0]) < 1e-18)

    # a wallet of zero is not a number: both paths refuse instead of dividing by zero
    leg("L5 零钱包拒发", kallow_ceiling_first(slim, 0.4, 0.0) is None
        and kallow_name_direct(slim, 0.4, 0.0) is None)

    # a missing k_now is a missing input, not a zero
    leg("L6 缺 k_now 拒发", both_paths(slim, None, 1_000_000.0)[2] is None)

    # empty book refuses
    leg("L7 空书拒发", both_paths([], 0.4, 1_000_000.0)[2] is None)

    # the two paths disagree only when the arithmetic differs — prove the red leg is reachable
    a4 = kallow_ceiling_first(slim, 0.4, 1_000_000.0)
    b4 = kallow_name_direct(slim, 0.4000001, 1_000_000.0)   # a different k_now on purpose
    denom = max(abs(a4[0]), abs(b4[0]), 1e-18)
    rel4 = abs(a4[0] - b4[0]) / denom
    leg("L8 分歧红灯可达", rel4 > REL_EPS)

    # build() over a hand-made live book: agree verdict + the pct/caliber shape the witness
    # groups on
    live = {"evidence_cutoff": "2026-12-11", "priced_bar": "2026-12-11", "k_now": 0.4,
            "capital_cny": 1_000_000.0}
    o = build(live, live_path=None, rows=slim, missing=[], capital=1_000_000.0)
    leg("L9 面形状", o["verdict"] == "K_ALLOW_TWO_PATHS_AGREE"
        and o["signed_proposal"]["capital_cny"] == 1_000_000.0
        and o["book"]["n_hold"] == 2
        and o["caliber"]["tail_sessions"] == TAIL and o["caliber"]["pct"] == PCT
        and o["signed_proposal"]["k_allow"] is not None)

    # k_used never exceeds k_now (r2697: the executable weight only walks down)
    live_big = dict(live, k_now=0.4)
    toobig = _rows([("A", 0.5, [("d1", 20_000_000.0)]), ("B", 0.5, [("d1", 20_000_000.0)])])
    ob = build(live_big, live_path=None, rows=toobig, missing=[], capital=1_000_000.0)
    leg("L10 k_used 不高于 k_now",
        ob["signed_proposal"]["k_used"] <= 0.4 + 1e-12 and ob["signed_proposal"]["k_allow"] > 0.4)

    # a tiny wallet cannot make k_used negative (the r2697 self-caught defect)
    live_small = dict(live, k_now=0.4)
    small = _rows([("A", 0.5, [("d1", 100_000.0)]), ("B", 0.5, [("d1", 100_000.0)])])
    os_ = build(live_small, live_path=None, rows=small, missing=[], capital=1_000_000.0)
    leg("L11 小钱包 k_used 非负", os_["signed_proposal"]["k_used"] >= 0.0)

    # weights_sum is the order lines re-added, not a second read of k_now
    leg("L12 权重和独立重加", abs(weights_sum(slim) - 1.0) < 1e-15)

    # the page mentions both paths and the frozen verdict word
    page = zh_page(o)
    leg("L13 页含判词与两条路", "K_ALLOW_TWO_PATHS_AGREE" in page and "A 先造上限" in page
        and "B 逐名直算" in page)

    ok = sum(1 for _n, c in legs if c)
    for n, c in legs:
        print("  [%s] %s" % ("PASS" if c else "FAIL", n), flush=True)
    print("SELFTEST %d/%d %s" % (ok, len(legs), "PASS" if ok == len(legs) else "FAIL"),
          flush=True)
    return 0 if ok == len(legs) else 1


# ---------------------------------------------------------------- entry
def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").strip().lower()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: %s [run|check|selftest]" % os.path.basename(argv[0]), flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
