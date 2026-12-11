#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""etf_book_k_rule_gap_series -- the k_rule-vs-k_now gap read as a series, not a number.

WHY THIS FILE EXISTS
--------------------
`scripts/etf_book_k_gap.py` prices ONE sheet: on 2026-12-11 the permission floor cut
54,520 CNY of whole lots off the rule's size.  A single total answers "how much today",
and it cannot answer the three questions an operator actually has:

  * which ruler pressed the difference -- the universe cell, the window cell, the
    intersection of the two, or the static denominator floor?
  * if the gap were closed, how much money a year would the book make on it -- in the
    book's OWN expected return, not a leverage multiple?
  * is the gap a stable caliber, or is it noise that moves every day and must not be
    read as a number at all?

The last one is the one that decides whether any of this is quotable.  A gap that
changes every session is not a measurement; a gap that sits on a handful of levels for
days at a time is a RULER, and a ruler can be named.  This face names it, on the
tickets the order sheet already wrote -- it re-prices nothing and re-selects nothing
(r1852: the producer already declared this; a reader must not judge it again).

WHAT IT IS NOT
--------------
Not a signal, not a recommendation, and not a claim that k_rule is the right size.  The
permission floor exists because the permission face measured a narrower k.  This face
does not argue with that measurement; it says what the difference costs, which ruler
made it, and whether the difference is a reading or a day-to-day accident.

THE MONEY, NAMED (M3)
----------------------
`k_gap_pp * 0.01 * NAV` is capital, not return.  Pricing it at the book's published
entry_lag1 CAGR (10.35%/yr, the delivery caliber of nobond_vt08) gives the annual money
the unspent capital would have earned if it had been deployed into the same book.  That
is an AVERAGE-return price on marginal capital, and it is labelled as such: the true
marginal return of the next name is not the book average, and no financing cost is
assumed because k < 1 leaves the money in the cash leg.

MODES
-----
  run       write results/etf_book_k_rule_gap_series.json (+ .md) over every daily ticket.
  check     re-derive every published number from the tickets and refuse a drift.  A face
            that can only re-read its own JSON can never say "I am behind the panel" and
            the chain will never pay the refresh (r1850).
  selftest  offline legs over synthetic tickets (the face's own contract).

Exit codes: 0 ok / 2 cannot build (no tickets) / 3 refused (no ticket carries both k's).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TICKET_DIR = os.path.join(ROOT, "results", "etf_book_order")
OUT_JSON = os.path.join(ROOT, "results", "etf_book_k_rule_gap_series.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_K_RULE_GAP_SERIES.md")
BOOK_FACE = os.path.join(ROOT, "results", "etf_nobond_vt.json")

# The book whose return prices the gap.  Read from its published face at run time; the
# constant is only the fallback when that face is missing, and the run says so.
BOOK_ARM = "nobond_vt08"

# A gap that repeats itself on this few levels (or fewer) over the sample is a ruler.
# Above it the series is rewriting itself faster than the permission receipt can be
# re-measured, which means it is noise and must be printed as UNMEASURED.
MAX_LEVELS_CALIBER = 8

# A caliber has to hold for more than a session or two, otherwise "stable" is a word
# about the sample, not about the ruler.
MIN_MEDIAN_RUN_DAYS = 2.0


# --------------------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------------------
def ticket_paths(ticket_dir=None):
    """Daily tickets only.  `TICKET-<bar>-card.json` is a different face with a different
    schema (it has no k_rule at all), and mixing it in would silently inflate the
    denominator of every share this file prints."""
    d = ticket_dir or TICKET_DIR
    hits = sorted(glob.glob(os.path.join(d, "TICKET-*.json")))
    return [h for h in hits if not h.endswith("-card.json")]


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _book_cagr_pct():
    """The book's own published annual return (entry_lag1 = the delivery caliber)."""
    try:
        face = _load(BOOK_FACE)
    except Exception:                                               # noqa: BLE001
        return None, None
    cal = face.get("caliber") or {}
    v = cal.get("production_cagr_lag1_pct")
    return (float(v) if v is not None else None), face.get("evidence_cutoff")


# --------------------------------------------------------------------------------------
# one row per ticket
# --------------------------------------------------------------------------------------
def row_from_ticket(path):
    """(row, reason) -- a ticket that cannot carry the comparison is a counted refusal,
    not a silent skip.  Tickets before 2026-11-06 predate k_rule; they are the reason
    this face prints `n_without_rule` instead of quietly dividing by a smaller n."""
    try:
        t = _load(path)
    except Exception as e:                                          # noqa: BLE001
        return None, "unreadable: %s" % e
    kr, kn = t.get("k_rule"), t.get("k_now")
    if kr is None or kn is None:
        return None, "no_k_rule" if kn is not None else "no_k_now"
    kr, kn = float(kr), float(kn)
    perm = t.get("permission") or {}
    cells = perm.get("path_cells") or {}
    cells = {k: float(v) for k, v in cells.items() if v is not None}
    binding = min(cells, key=cells.get) if cells else None
    face = ((perm.get("k_gap") or {}).get("face") or {})
    return {
        "bar": t.get("evidence_cutoff") or t.get("as_of"),
        "ticket_file": os.path.basename(path),
        "k_rule": kr,
        "k_now": kn,
        "dk_pp": round(100.0 * (kr - kn), 4),
        "binding_cell": binding,
        "path_cells": cells,
        "path_floor": perm.get("path_floor"),
        "rulers_floor": perm.get("rulers_floor"),
        "floor_source": (perm.get("floor_source") or {}).get("source"),
        "floor_decision_date": (perm.get("floor_source") or {}).get("decision_date"),
        "short_total_cny": face.get("short_total_cny"),
        "kg_n_rows": len(face.get("rows") or []),
        "kg_max_price": max([float(r.get("price") or 0.0)
                             for r in (face.get("rows") or [])] or [0.0]),
        "nav_sizing_cny": face.get("nav_sizing_cny") or perm.get("nav_cny"),
    }, None


# --------------------------------------------------------------------------------------
# the series
# --------------------------------------------------------------------------------------
def runs_of(rows, key="dk_pp"):
    """Consecutive tickets sharing one value.  This is what separates a ruler from noise:
    a ruler repeats, noise does not."""
    out = []
    for r in rows:
        v = r.get(key)
        if out and out[-1]["value"] == v:
            out[-1]["n_days"] += 1
            out[-1]["end"] = r["bar"]
        else:
            out.append({"value": v, "start": r["bar"], "end": r["bar"], "n_days": 1})
    return out


def _median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return None
    m = n // 2
    return float(s[m]) if n % 2 else (s[m - 1] + s[m]) / 2.0


def cell_switches(rows):
    """Where the binding ruler changed, and what that change was worth in pp.

    r2571: a line only owns the part above it.  A cell switch is not the whole gap --
    it is the difference between two rulers, which is exactly the part an operator can
    name and argue with."""
    out = []
    for a, b in zip(rows, rows[1:]):
        if a.get("binding_cell") and b.get("binding_cell") \
                and a["binding_cell"] != b["binding_cell"]:
            out.append({
                "from_bar": a["bar"], "to_bar": b["bar"],
                "from_cell": a["binding_cell"], "to_cell": b["binding_cell"],
                "from_k": a["k_now"], "to_k": b["k_now"],
                "delta_pp": round(100.0 * (b["k_now"] - a["k_now"]), 4),
                "gap_before_pp": a["dk_pp"], "gap_after_pp": b["dk_pp"],
            })
    return out


def build(ticket_dir=None):
    paths = ticket_paths(ticket_dir)
    rows, refused = [], {}
    for p in paths:
        row, why = row_from_ticket(p)
        if row is None:
            refused[why] = refused.get(why, 0) + 1
        else:
            rows.append(row)

    face = {
        "face": "etf_book_k_rule_gap_series",
        "book_arm": BOOK_ARM,
        "n_tickets_scanned": len(paths),
        "n_with_rule": len(rows),
        "n_without_rule": len(paths) - len(rows),
        "refused_reasons": refused,
        "series": rows,
    }
    if not paths:
        face["verdict"] = "UNMEASURED"
        face["reason_zh"] = "一张日票面都没有，无从读起"
        return face
    if len(rows) < 3:
        face["verdict"] = "UNMEASURED"
        face["reason_zh"] = ("只有 %d 张票面同时带 k_rule 与 k_now，"
                             "少于 3 张不足以判断这是口径还是噪声" % len(rows))
        face["runs"] = runs_of(rows)
        return face

    runs = runs_of(rows)
    levels = sorted({r["dk_pp"] for r in rows})
    counts = {lv: sum(1 for r in rows if r["dk_pp"] == lv) for lv in levels}
    top_level = max(counts, key=counts.get)
    switches = cell_switches(rows)

    face.update({
        "evidence_cutoff": rows[-1]["bar"],
        "first_bar": rows[0]["bar"],
        "last_bar": rows[-1]["bar"],
        "runs": runs,
        "n_levels": len(levels),
        "levels_pp": levels,
        "level_days": {"%.4f" % k: v for k, v in counts.items()},
        "top_level_pp": top_level,
        "top_level_share_pct": round(100.0 * counts[top_level] / len(rows), 4),
        "median_run_days": _median([r["n_days"] for r in runs]),
        "cell_switches": switches,
        "n_cell_switches": len(switches),
        "binding_cell_days": {},
        "k_rule_levels": sorted({r["k_rule"] for r in rows}),
        "latest": dict(rows[-1]),
    })
    for r in rows:
        c = r.get("binding_cell") or "unknown"
        face["binding_cell_days"][c] = face["binding_cell_days"].get(c, 0) + 1

    # ---- M3: the money, in the book's own expected return -------------------------
    cagr, cagr_cutoff = _book_cagr_pct()
    nav = rows[-1].get("nav_sizing_cny")
    face["money"] = {
        "book_cagr_pct": cagr,
        "book_cagr_source": ("results/etf_nobond_vt.json::caliber.production_cagr_lag1_pct"
                             if cagr is not None else "MISSING"),
        "book_cagr_cutoff": cagr_cutoff,
        "nav_sizing_cny": nav,
        "basis_zh": ("k 差 × 0.01 × NAV = 未投出的本金；再乘书本自己的 entry_lag1 年化"
                     "= 这笔本金一年少赚的钱。这是按平均收益给边际本金定价，"
                     "不是边际收益，也未计融资成本（k<1，钱留在现金腿）"),
    }
    if cagr is not None and nav:
        per_pp = round(float(nav) * 0.01 * float(cagr) / 100.0, 2)
        face["money"]["cny_per_pp_per_year"] = per_pp
        face["money"]["latest_gap_pp"] = rows[-1]["dk_pp"]
        face["money"]["latest_gap_cny_per_year"] = round(per_pp * rows[-1]["dk_pp"], 2)
        face["money"]["latest_gap_principal_cny"] = (
            round(float(nav) * 0.01 * rows[-1]["dk_pp"], 2))
        if switches:
            sw = max(switches, key=lambda s: abs(s["delta_pp"]))
            face["money"]["biggest_cell_switch"] = dict(sw)
            face["money"]["biggest_cell_switch_cny_per_year"] = round(
                per_pp * abs(sw["delta_pp"]), 2)
        # The ticket's own face prices the same gap in CNY, but by summing whole lots --
        # so it is NOT expected to equal k_gap x NAV.  Each of the n_hold names rounds up
        # to a whole lot, so the ticket total sits above the continuous principal by less
        # than n_hold x lot x (most expensive name).  Printing the difference without that
        # bound would read as a defect; printing it with the bound makes it a reconciliation.
        st = rows[-1].get("short_total_cny")
        face["money"]["ticket_face_short_cny"] = st
        if st is not None:
            diff = round(float(st) - face["money"]["latest_gap_principal_cny"], 2)
            face["money"]["ticket_vs_series_cny"] = diff
            n_rows = rows[-1].get("kg_n_rows") or 0
            max_px = rows[-1].get("kg_max_price") or 0.0
            bound = round(n_rows * 100 * max_px, 2)
            face["money"]["lot_rounding_bound_cny"] = bound or None
            if n_rows:
                face["money"]["reconciles_with_ticket_face"] = abs(diff) <= bound + 1.0
                face["money"]["reconcile_note_zh"] = (
                    "票面按整手向上取整求和，连续本金按 k 差×NAV 算；两者差 %+.2f 元，"
                    "整手舍入界 %.2f 元（%d 名×100 股×最高价 %.3f），界内即不是口径冲突"
                    % (diff, bound, n_rows, max_px))
            else:
                # No per-name rows on the ticket: the whole-lot total cannot be bounded,
                # so the difference is printed and left UNRECONCILED rather than excused.
                face["money"]["reconciles_with_ticket_face"] = None
                face["money"]["reconcile_note_zh"] = (
                    "票面没有逐名行，整手求和界无法计算；差 %+.2f 元原样印出，"
                    "记 UNRECONCILED，不当作已对账" % diff)

    # ---- M4: caliber or noise ------------------------------------------------------
    med = face["median_run_days"]
    if face["n_levels"] <= MAX_LEVELS_CALIBER and med is not None \
            and med >= MIN_MEDIAN_RUN_DAYS:
        face["verdict"] = "GAP_IS_CALIBER"
    else:
        face["verdict"] = "GAP_IS_NOISE"
    face["verdict_zh"] = {
        "GAP_IS_CALIBER": ("差值是尺子压出来的：%d 个水平、中位连续 %s 个交易日，"
                           "可以命名、可以折成钱" % (face["n_levels"], med)),
        "GAP_IS_NOISE": ("差值逐日变动（%d 个水平 / %d 张票面），"
                         "不能当读数引用" % (face["n_levels"], len(rows))),
        "UNMEASURED": face.get("reason_zh", "票面不足以定基"),
    }[face["verdict"]]
    return face


# --------------------------------------------------------------------------------------
# check: re-derive from the tickets, refuse a drift at publication precision
# --------------------------------------------------------------------------------------
_PUB = 4          # dk_pp and levels are published to 4 decimals
_PUB_CNY = 2      # money is published in whole cents


def _cmp(published, fresh, nd):
    if published is None and fresh is None:
        return True
    if published is None or fresh is None:
        return False
    return round(float(published), nd) == round(float(fresh), nd)


def check(ticket_dir=None, stored=None):
    """Returns (bad, stale, mism).  `stale` names inputs that moved under the face (the
    chain pays the refresh); `mism` names numbers that disagree with the same inputs
    (a real defect).  r1934: the two must not share a word."""
    face = stored if stored is not None else (
        _load(OUT_JSON) if os.path.exists(OUT_JSON) else None)
    if face is None:
        return ["面不存在"], [], []
    fresh = build(ticket_dir)
    bad, stale, mism = [], [], []
    if fresh.get("verdict") == "UNMEASURED":
        bad.append("票面不足以定基（%s）" % fresh.get("reason_zh"))
        return bad, stale, mism

    if face.get("last_bar") != fresh.get("last_bar"):
        stale.append("last_bar %s -> %s" % (face.get("last_bar"), fresh.get("last_bar")))
    if face.get("n_with_rule") != fresh.get("n_with_rule"):
        stale.append("n_with_rule %s -> %s" % (face.get("n_with_rule"),
                                                fresh.get("n_with_rule")))
    if face.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        stale.append("cutoff %s -> %s" % (face.get("evidence_cutoff"),
                                          fresh.get("evidence_cutoff")))

    # Same inputs -> every published number must re-derive bit for bit.
    if not stale:
        if face.get("n_levels") != fresh.get("n_levels"):
            mism.append("n_levels %s != %s" % (face.get("n_levels"), fresh.get("n_levels")))
        if face.get("levels_pp") != fresh.get("levels_pp"):
            mism.append("levels %s != %s" % (face.get("levels_pp"), fresh.get("levels_pp")))
        if not _cmp(face.get("median_run_days"), fresh.get("median_run_days"), 4):
            mism.append("median_run_days %s != %s" % (face.get("median_run_days"),
                                                      fresh.get("median_run_days")))
        if face.get("n_cell_switches") != fresh.get("n_cell_switches"):
            mism.append("n_cell_switches %s != %s" % (face.get("n_cell_switches"),
                                                       fresh.get("n_cell_switches")))
        fr = (face.get("runs") or [])
        nr = (fresh.get("runs") or [])
        if len(fr) != len(nr):
            mism.append("runs length %d != %d" % (len(fr), len(nr)))
        else:
            for a, b in zip(fr, nr):
                if a.get("start") != b.get("start") or a.get("n_days") != b.get("n_days") \
                        or not _cmp(a.get("value"), b.get("value"), _PUB):
                    mism.append("run %s differs" % b.get("start"))
                    break
        fm, nm = (face.get("money") or {}), (fresh.get("money") or {})
        for key in ("cny_per_pp_per_year", "latest_gap_cny_per_year",
                    "latest_gap_principal_cny", "biggest_cell_switch_cny_per_year"):
            if key in nm and not _cmp(fm.get(key), nm.get(key), _PUB_CNY):
                mism.append("%s %s != %s" % (key, fm.get(key), nm.get(key)))
        if face.get("verdict") != fresh.get("verdict"):
            mism.append("verdict %s != %s" % (face.get("verdict"), fresh.get("verdict")))
    return bad, stale, mism


# --------------------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------------------
def render_md(face):
    L = []
    L.append("# ETF 书：k_rule 与 k_now 的口径差，逐票读一遍")
    L.append("")
    L.append("> %s 自动生成（`scripts/etf_book_k_rule_gap_series.py run`）。"
             "本面只读已发布票面，不重跑引擎、不重选股。" % face.get("evidence_cutoff"))
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("**%s** —— %s" % (face.get("verdict"), face.get("verdict_zh")))
    L.append("")
    m = face.get("money") or {}
    if m.get("cny_per_pp_per_year") is not None:
        L.append("按书本自己的期望收益（%s%%/年，%s）折算：**每 1pp 的 k 差 "
                 "= %s 元/年**；最新一张票上 %spp 的差 = **%s 元/年**"
                 "（本金 %s 元）。"
                 % (m.get("book_cagr_pct"), m.get("book_cagr_source"),
                    "{:,.0f}".format(m["cny_per_pp_per_year"]),
                    m.get("latest_gap_pp"),
                    "{:,.0f}".format(m.get("latest_gap_cny_per_year") or 0),
                    "{:,.0f}".format(m.get("latest_gap_principal_cny") or 0)))
        L.append("")
        L.append("> %s" % m.get("basis_zh"))
    L.append("")
    L.append("## 覆盖面（如实）")
    L.append("")
    L.append("| 项 | 值 |")
    L.append("|---|---|")
    L.append("| 扫描日票面 | %s |" % face.get("n_tickets_scanned"))
    L.append("| 同时带 k_rule 与 k_now | %s |" % face.get("n_with_rule"))
    L.append("| 不带（早于 k_rule 上线） | %s |" % face.get("n_without_rule"))
    L.append("| 样本窗 | %s → %s |" % (face.get("first_bar"), face.get("last_bar")))
    L.append("| 不同水平数 | %s |" % face.get("n_levels"))
    L.append("| 中位连续天数 | %s |" % face.get("median_run_days"))
    L.append("| 绑定格切换次数 | %s |" % face.get("n_cell_switches"))
    L.append("")
    L.append("## 每一档（这就是尺子）")
    L.append("")
    L.append("| 差值 pp | 天数 |")
    L.append("|---|---|")
    for k, v in sorted(((float(k), v) for k, v in (face.get("level_days") or {}).items()),
                       reverse=True):
        L.append("| %.4f | %d |" % (k, v))
    L.append("")
    L.append("## 绑定格与切换")
    L.append("")
    L.append("| 格 | 天数 |")
    L.append("|---|---|")
    for k, v in sorted((face.get("binding_cell_days") or {}).items()):
        L.append("| `%s` | %d |" % (k, v))
    L.append("")
    for sw in (face.get("cell_switches") or []):
        L.append("* %s → %s：`%s` %.6f → `%s` %.6f（%+.4fpp）；差 %+.4fpp → %+.4fpp"
                 % (sw["from_bar"], sw["to_bar"], sw["from_cell"], sw["from_k"],
                    sw["to_cell"], sw["to_k"], sw["delta_pp"],
                    sw["gap_before_pp"], sw["gap_after_pp"]))
    if not (face.get("cell_switches") or []):
        L.append("* 样本内绑定格未切换")
    L.append("")
    L.append("## 逐票")
    L.append("")
    L.append("| bar | k_rule | k_now | 差 pp | 绑定格 | 票面少投 CNY |")
    L.append("|---|---|---|---|---|---|")
    for r in (face.get("series") or []):
        L.append("| %s | %.6f | %.6f | %.4f | `%s` | %s |"
                 % (r["bar"], r["k_rule"], r["k_now"], r["dk_pp"],
                    r.get("binding_cell"),
                    ("{:,.0f}".format(r["short_total_cny"])
                     if r.get("short_total_cny") is not None else "—")))
    L.append("")
    L.append("## 诚实边界")
    L.append("")
    L.append("1. 只读已发布票面。票面由 `scripts/etf_book_order.py` 写，本面不改它一个字。")
    L.append("2. `k_rule` 与 `k_now` 都是票面自己的字段；本面不重算选股、不重算权重。")
    L.append("3. 2026-12-09 起 k_now 从 `universe` 格换到 `window_x_universe` 格——"
             "这不是市场动了，是权限面重测时换了压制的格。")
    L.append("4. 11-12..12-08 各票的 `floor_source.decision_date` 都写着 2026-12-09，"
             "说明这些票是事后重生成的；因此本面的「连续天数」是**按渲染结果**算的，"
             "不是当日原始快照（r2439）。")
    L.append("5. 钱是按**平均**收益给边际本金定价，不是边际收益；k<1 时这笔钱本就在"
             "现金腿上，未计融资成本。")
    L.append("")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------------------
def _synth_ticket(bar, k_rule, k_now, cells=None, short=None, nav=1000000.0):
    perm = {
        "k_now": k_now,
        "ceiling_k": k_rule,
        "path_cells": cells or {},
        "path_floor": min(cells.values()) if cells else None,
        "rulers_floor": 0.291915,
        "floor_source": {"source": "permission_receipt", "decision_date": bar},
        "k_gap": {"status": "ok", "face": {"short_total_cny": short,
                                           "nav_sizing_cny": nav}},
    }
    return {"evidence_cutoff": bar, "k_rule": k_rule, "k_now": k_now,
            "permission": perm}


def selftest():
    import tempfile

    results = []

    def ok(name, cond, why=""):
        results.append((name, bool(cond), why))

    def write(d, name, obj):
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        return p

    # L1 a clean step series is a caliber
    with tempfile.TemporaryDirectory() as d:
        for i, bar in enumerate(["2026-01-05", "2026-01-06", "2026-01-07"]):
            write(d, "TICKET-%s.json" % bar,
                  _synth_ticket(bar, 0.45663, 0.402137,
                                {"universe": 0.431646, "window": 0.411747,
                                 "window_x_universe": 0.402137}))
        f = build(d)
        ok("L1 三张同值票面判 GAP_IS_CALIBER", f["verdict"] == "GAP_IS_CALIBER",
           f["verdict"])
        ok("L1b 水平数=1", f["n_levels"] == 1, f["n_levels"])
        ok("L1c 中位连续=3", f["median_run_days"] == 3.0, f["median_run_days"])
        ok("L1d 绑定格=window_x_universe",
           f["latest"]["binding_cell"] == "window_x_universe",
           f["latest"]["binding_cell"])
        ok("L1e 切换数=0", f["n_cell_switches"] == 0, f["n_cell_switches"])

    # L2 a series that rewrites itself every day is noise
    with tempfile.TemporaryDirectory() as d:
        vals = [0.402137, 0.431646, 0.456630, 0.393073, 0.435003,
                0.411747, 0.450001, 0.420002, 0.444003, 0.399004]
        for bar, kn in zip(["2026-02-%02d" % i for i in range(1, 11)], vals):
            write(d, "TICKET-%s.json" % bar, _synth_ticket(bar, 0.45663, kn,
                                                          {"universe": kn}))
        f = build(d)
        ok("L2 逐日变号判 GAP_IS_NOISE", f["verdict"] == "GAP_IS_NOISE", f["verdict"])
        ok("L2b 水平数=10", f["n_levels"] == 10, f["n_levels"])

    # L3 too few tickets is UNMEASURED, and says why
    with tempfile.TemporaryDirectory() as d:
        write(d, "TICKET-2026-03-02.json", _synth_ticket("2026-03-02", 0.45663, 0.402137))
        f = build(d)
        ok("L3 少于 3 张判 UNMEASURED", f["verdict"] == "UNMEASURED", f["verdict"])
        ok("L3b 带理由", bool(f.get("reason_zh")), f.get("reason_zh"))

    # L4 tickets without k_rule are counted, not silently dropped
    with tempfile.TemporaryDirectory() as d:
        write(d, "TICKET-2026-04-01.json", {"evidence_cutoff": "2026-04-01",
                                            "k_now": 0.47149, "permission": {}})
        for bar in ["2026-04-02", "2026-04-03", "2026-04-06"]:
            write(d, "TICKET-%s.json" % bar, _synth_ticket(bar, 0.45663, 0.402137,
                                                          {"universe": 0.402137}))
        f = build(d)
        ok("L4 旧票面计入 n_without_rule", f["n_without_rule"] == 1,
           f["n_without_rule"])
        ok("L4b 参与计算的仍是 3 张", f["n_with_rule"] == 3, f["n_with_rule"])
        ok("L4c 拒绝理由点名 no_k_rule",
           (f.get("refused_reasons") or {}).get("no_k_rule") == 1,
           f.get("refused_reasons"))

    # L5 -card tickets are a different face and must not enter the denominator
    with tempfile.TemporaryDirectory() as d:
        for bar in ["2026-05-01", "2026-05-02", "2026-05-03"]:
            write(d, "TICKET-%s.json" % bar, _synth_ticket(bar, 0.45663, 0.402137,
                                                          {"universe": 0.402137}))
        write(d, "TICKET-2026-05-04-card.json", {"evidence_cutoff": "2026-05-04"})
        f = build(d)
        ok("L5 -card 面不入扫描分母", f["n_tickets_scanned"] == 3,
           f["n_tickets_scanned"])

    # L6 a cell switch is measured as the delta between the two rulers
    with tempfile.TemporaryDirectory() as d:
        # 06-01: universe is the binding cell (lowest); 06-02: the intersection is.
        cells_1 = {"universe": 0.431646, "window": 0.440000, "window_x_universe": 0.455000}
        cells_2 = {"universe": 0.431646, "window": 0.411747, "window_x_universe": 0.402137}
        write(d, "TICKET-2026-06-01.json",
              _synth_ticket("2026-06-01", 0.45663, 0.431646, cells_1))
        write(d, "TICKET-2026-06-02.json",
              _synth_ticket("2026-06-02", 0.45663, 0.402137, cells_2))
        write(d, "TICKET-2026-06-03.json",
              _synth_ticket("2026-06-03", 0.45663, 0.402137, cells_2))
        f = build(d)
        ok("L6 切换数=1", f["n_cell_switches"] == 1, f["n_cell_switches"])
        sw = (f.get("cell_switches") or [{}])[0]
        ok("L6b 切换幅度=-2.9509pp", round(sw.get("delta_pp", 0), 4) == -2.9509,
           sw.get("delta_pp"))
        ok("L6c 切换前后两个格都点名",
           sw.get("from_cell") == "universe" and sw.get("to_cell") == "window_x_universe",
           (sw.get("from_cell"), sw.get("to_cell")))

    # L7 money is per pp of NAV at the book's own return -- not the leverage multiple
    with tempfile.TemporaryDirectory() as d:
        write(d, "TICKET-2026-07-01.json",
              _synth_ticket("2026-07-01", 0.45663, 0.402137,
                             {"universe": 0.402137}, short=54520.0, nav=1000000.0))
        write(d, "TICKET-2026-07-02.json",
              _synth_ticket("2026-07-02", 0.45663, 0.402137,
                             {"universe": 0.402137}, short=54520.0, nav=1000000.0))
        write(d, "TICKET-2026-07-03.json",
              _synth_ticket("2026-07-03", 0.45663, 0.402137,
                             {"universe": 0.402137}, short=54520.0, nav=1000000.0))
        f = build(d)
        m = f.get("money") or {}
        if m.get("cny_per_pp_per_year") is not None:
            # 1pp of 1,000,000 = 10,000 CNY principal, at the book CAGR
            exp = round(10000.0 * float(m["book_cagr_pct"]) / 100.0, 2)
            ok("L7 每 pp = NAV*0.01*CAGR", _cmp(m["cny_per_pp_per_year"], exp, 2),
               (m.get("cny_per_pp_per_year"), exp))
            ok("L7b 本金 = NAV*0.01*dk_pp",
               _cmp(m.get("latest_gap_principal_cny"), 54493.0, 1),
               m.get("latest_gap_principal_cny"))
            ok("L7c 无逐名行时对账记 None 而非假绿",
               m.get("reconciles_with_ticket_face") is None,
               (m.get("ticket_vs_series_cny"), m.get("lot_rounding_bound_cny")))
        else:
            ok("L7 书本 CAGR 面缺席时诚实留空", True, "SKIP: no book face")

    # L8 check: identical inputs no drift; a moved ticket is STALE, not CHECK FAILED
    with tempfile.TemporaryDirectory() as d:
        for bar in ["2026-08-03", "2026-08-04", "2026-08-05"]:
            write(d, "TICKET-%s.json" % bar,
                  _synth_ticket(bar, 0.45663, 0.402137, {"universe": 0.402137}))
        face = build(d)
        bad, stale, mism = check(d, stored=face)
        ok("L8 同输入零漂移", not bad and not stale and not mism, (bad, stale, mism))
        write(d, "TICKET-2026-08-06.json",
              _synth_ticket("2026-08-06", 0.45663, 0.402137, {"universe": 0.402137}))
        bad, stale, mism = check(d, stored=face)
        ok("L8b 新票面判 STALE 而非缺陷", bool(stale) and not mism, (bad, stale, mism))

    # L9 check: a tampered number with the same inputs is a real defect
    with tempfile.TemporaryDirectory() as d:
        for bar in ["2026-09-01", "2026-09-02", "2026-09-03"]:
            write(d, "TICKET-%s.json" % bar,
                  _synth_ticket(bar, 0.45663, 0.402137, {"universe": 0.402137}))
        face = build(d)
        face["n_levels"] = 7
        bad, stale, mism = check(d, stored=face)
        ok("L9 篡改读数判缺陷（非 STALE）", bool(mism) and not stale, (bad, stale, mism))

    # L10 publication precision: rounding is not drift (r2708)
    with tempfile.TemporaryDirectory() as d:
        for bar in ["2026-10-01", "2026-10-02", "2026-10-05"]:
            write(d, "TICKET-%s.json" % bar,
                  _synth_ticket(bar, 0.45663, 0.402137, {"universe": 0.402137}))
        face = build(d)
        face["median_run_days"] = round(float(face["median_run_days"]), 4)
        bad, stale, mism = check(d, stored=face)
        ok("L10 舍入不算漂移", not mism, mism)

    # L11 a ticket whose k_now is missing is refused by name, not by exception
    with tempfile.TemporaryDirectory() as d:
        write(d, "TICKET-2026-11-01.json", {"evidence_cutoff": "2026-11-01",
                                            "k_rule": 0.45663, "permission": {}})
        f = build(d)
        ok("L11 缺 k_now 记 no_k_now",
           (f.get("refused_reasons") or {}).get("no_k_now") == 1,
           f.get("refused_reasons"))

    n_pass = sum(1 for _, o, _ in results if o)
    n_fail = len(results) - n_pass
    for name, o, why in results:
        print("%s %s%s" % ("PASS" if o else "FAIL", name,
                           "" if o else "  <- %s" % (why,)))
    print("\nselftest %d/%d PASS" % (n_pass, len(results)))
    return 0 if n_fail == 0 else 1


# --------------------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    ap.add_argument("--ticket-dir", default=None)
    args = ap.parse_args(argv)

    if args.mode == "selftest":
        return selftest()

    if args.mode == "check":
        bad, stale, mism = check(args.ticket_dir)
        if bad:
            for b in bad:
                print("CHECK FAILED: %s" % b)
            return 3
        if stale:
            for s in stale:
                print("STALE: %s" % s)
            return 3
        if mism:
            for m in mism:
                print("CHECK FAILED: %s" % m)
            return 3
        face = _load(OUT_JSON)
        print("CHECK_OK %s levels=%s median_run=%s switches=%s"
              % (face.get("verdict"), face.get("n_levels"),
                 face.get("median_run_days"), face.get("n_cell_switches")))
        return 0

    face = build(args.ticket_dir)
    if face.get("verdict") == "UNMEASURED" and not face.get("series"):
        print("CANNOT BUILD: %s" % face.get("reason_zh"))
        return 2
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(face))
    m = face.get("money") or {}
    print("%s n=%d levels=%d median_run=%s switches=%d per_pp_cny=%s latest_cny_yr=%s"
          % (face.get("verdict"), face.get("n_with_rule"), face.get("n_levels"),
             face.get("median_run_days"), face.get("n_cell_switches"),
             m.get("cny_per_pp_per_year"), m.get("latest_gap_cny_per_year")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
