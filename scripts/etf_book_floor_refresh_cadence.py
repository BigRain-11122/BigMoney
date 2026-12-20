#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""etf_book_floor_refresh_cadence -- how often is the permission floor re-measured,
and what does the date on the ticket actually mean?

WHY THIS FILE EXISTS
--------------------
r2777 read 25 daily tickets and saw one thing that looked alarming: the permission
floor's `floor_source.decision_date` only ever took two values (2026-11-11 and
2026-12-09), so between 11-12 and 12-08 the floor appeared never to have been
re-measured, while the rule value `k_rule` moved twice.  That reading supports two very
different stories:

  * the re-measurement calendar is weekly/monthly, not daily -- by design; or
  * the refresh leg is broken and the sheet is sizing from a stale authorisation.

The two cost different money and call for different actions, and the difference cannot
be settled by looking at how long one value sat there.  This face settles it from the
producers' own receipts, without re-pricing anything and without re-deciding k (r1852).

WHAT THE FIELD TURNS OUT TO BE
------------------------------
`decision_date` is not a "last measured" stamp.  It is the *decision bar the permit
signs for*, and until that bar arrives it is a FUTURE date.  Three pieces of published
evidence, each readable in-repo:

  (1) TICKET-2026-11-12.json was generated 2026-11-13T05:57 and carries
      decision_date = 2026-12-09 -- a session 19 trading days away.  A "last measured"
      field cannot be 19 sessions ahead of the ticket that carries it.
  (2) The append-only floor ledger holds TWO rows for that same ticket
      (same evidence_cutoff 2026-11-12, same permitted_k 0.432195) whose only difference
      is decision_date 2026-11-11 -> 2026-12-09.  The label rolled forward; the permit
      did not change.  A stale-refresh story would move the permit, not the label.
  (3) The rulers receipt that signs the permission writes
      `decision_date_source = sheet_last_decision_bar` and explains that the official
      calendar cannot name a future phase-0 bar, so the table signs for the session the
      sheet itself decided at.

So the cadence question has three separate clocks, and the 21-day anxiety conflates
them:

  * the k grid          -- 20 decision bars (etf_book_next_decision: rebal=20)
  * the permit label    -- the grid bar the permit signs for; forward-dated by
                           construction before that bar, then re-read as "the session
                           we decided at"
  * the permit VALUE    -- re-derived whenever the permission receipt is re-issued
                           (the ledger's own row dates), which is not the grid

THE MONEY, AND THE ONE THING THAT DOES NOT HAPPEN
-------------------------------------------------
Between two grid bars the sheet is capped at the permit while `k_rule` may sit higher.
The under-deployed capital is priced at the book's own published entry_lag1 CAGR
(nobond_vt08's delivery caliber), the same average-return price r2777 used -- capital,
not return; no financing assumed, the money stays in the cash leg.

The counter-intuitive part, which is the answer to the card's fourth question: at the
12-09 grid bar the permit did NOT catch up to `k_rule`.  It moved to that bar's ruler
value and the gap WIDENED (2.50pp -> 5.45pp) because the ruler moved down.  Waiting for
the re-measurement does not recover the under-deployment; the cap is standing, not a
timing delay.

WHAT IT IS NOT
--------------
Not a signal, not a recommendation, and not a claim that the permit is wrong.  It does
not re-measure the floor, does not change a position, and does not argue with r2777's
GAP_IS_CALIBER -- it answers how often the authorisation is re-read and what the frozen
stretch costs.  Read-only over published faces; no network, no engine, no booking.

MODES
-----
  run       write results/etf_book_floor_refresh_cadence.json (+ research card)
  check     re-derive every published number from the same inputs and refuse drift;
            STALE names inputs that moved under the face (the chain pays the refresh),
            CHECK FAILED names numbers that disagree on the same inputs (r1934)
  selftest  offline legs over synthetic receipts (this file's own contract)

Exit codes: 0 ok / 2 cannot build (no tickets) / 3 refused or drift.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

TICKET_DIR = os.path.join(ROOT, "results", "etf_book_order")
LEDGER_FACE = os.path.join(ROOT, "results", "etf_book_floor_ledger.json")
RULERS_FACE = os.path.join(ROOT, "results", "etf_book_size_rulers_decision.json")
PRODUCTION_FACE = os.path.join(ROOT, "results", "etf_book_production", "latest.json")
NEXT_DECISION_FACE = os.path.join(ROOT, "results", "etf_book_next_decision.json")
CALENDAR = os.path.join(ROOT, "data", "exchange_calendar.csv")
OUT_JSON = os.path.join(ROOT, "results", "etf_book_floor_refresh_cadence.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_FLOOR_REFRESH_CADENCE.md")

# The book whose published return prices marginal capital.  Reused, not re-derived:
# the same helper (and the same arm) r2777's gap face reads.
BOOK_FALLBACK_CAGR_PCT = 10.35

PUB_PP = 4          # published pp decimals
PUB_CNY = 0         # published CNY decimals

VERDICT_FORWARD = "GAP_IS_A_FORWARD_LABEL"
VERDICT_STALE = "REFRESH_IS_STALE"
VERDICT_UNMEASURED = "UNMEASURED"

C2_BY_DESIGN = "CADENCE_IS_BY_DESIGN"
C2_STALE = "REFRESH_IS_STALE"
C2_UNMEASURED = "UNMEASURED"


# --------------------------------------------------------------------------------- io
def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _book_cagr_pct(face_path=None):
    """The book's own published annual return (entry_lag1 = the delivery caliber).

    Reuses r2777's reader when importable so the two faces can never quote two different
    calibers; the constant is only the fallback when that module is absent, and the run
    says which one it used."""
    try:
        import etf_book_k_rule_gap_series as KGS                     # noqa: WPS433
        v, cutoff = KGS._book_cagr_pct()
        if v is not None:
            return float(v), "import:etf_book_k_rule_gap_series", cutoff
    except Exception:                                               # noqa: BLE001
        pass
    try:
        face = _load(face_path or os.path.join(ROOT, "results", "etf_nobond_vt.json"))
        v = (face.get("caliber") or {}).get("production_cagr_lag1_pct")
        if v is not None:
            return float(v), "results/etf_nobond_vt.json#,", face.get("evidence_cutoff")
    except Exception:                                               # noqa: BLE001
        pass
    return BOOK_FALLBACK_CAGR_PCT, "fallback-constant", None


def trading_days(path=None):
    """Session list from the exchange calendar.  Never date arithmetic: a Monday minus a
    Friday is three calendar days and one session (r1005 family)."""
    p = path or CALENDAR
    out = []
    with open(p, encoding="utf-8") as f:
        head = f.readline().strip().split(",")
        col = 0
        for i, h in enumerate(head):
            if h.strip().lower() in ("date", "trade_date", "day"):
                col = i
                break
        for line in f:
            parts = line.strip().split(",")
            if len(parts) > col and parts[col]:
                out.append(parts[col].strip())
    return out


def ticket_paths(ticket_dir=None):
    """Daily tickets only.  `-card.json` is a different schema and would inflate every
    denominator (the predicate is reused from r2777 rather than re-written)."""
    try:
        import etf_book_k_rule_gap_series as KGS                     # noqa: WPS433
        return KGS.ticket_paths(ticket_dir)
    except Exception:                                               # noqa: BLE001
        d = ticket_dir or TICKET_DIR
        hits = sorted(glob.glob(os.path.join(d, "TICKET-*.json")))
        return [h for h in hits if not h.endswith("-card.json")]


# ------------------------------------------------------------------- pure measurement
def td_between(a, b, days):
    """Sessions from a to b.  Positive = b is later.  None when either is off-calendar."""
    if a not in days or b not in days:
        return None
    return days.index(b) - days.index(a)


def label_series(tickets, days):
    """C1: one row per ticket that carries a floor label, plus the runs.

    `ahead_td` is positive when the label points at a session AFTER the ticket's own
    bar -- the direction that makes "it has not changed in N days" a statement about a
    forward date rather than about staleness."""
    rows = []
    for t in tickets:
        bar = t.get("bar")
        dd = t.get("decision_date")
        if not bar or not dd:
            continue
        rows.append({
            "bar": bar,
            "decision_date": dd,
            "ahead_td": td_between(bar, dd, days),
            "permitted_k": t.get("floor"),
            "k_now": t.get("k_now"),
            "k_rule": t.get("k_rule"),
            "generated": t.get("generated"),
        })
    rows.sort(key=lambda r: r["bar"])

    runs = []
    for r in rows:
        if runs and runs[-1]["decision_date"] == r["decision_date"] \
                and runs[-1]["permitted_k"] == r["permitted_k"]:
            runs[-1]["end"] = r["bar"]
            runs[-1]["n_days"] += 1
        else:
            runs.append({"decision_date": r["decision_date"],
                         "permitted_k": r["permitted_k"],
                         "start": r["bar"], "end": r["bar"], "n_days": 1})
    return rows, runs


def relabel_events(ledger_rows):
    """M2: the same ticket, the same permit, a different label -- the label rolled.

    A row group that differs in permitted_k is a genuine re-issue and must NOT be
    counted here: that distinction is the whole point of the face (r2576: two things
    that look alike in one table must not be read as one)."""
    groups = {}
    for r in ledger_rows or []:
        key = (r.get("ticket_file"), r.get("evidence_cutoff"))
        groups.setdefault(key, []).append(r)
    out = []
    for (tf, cutoff), g in groups.items():
        if len(g) < 2:
            continue
        dds = sorted({str(x.get("decision_date")) for x in g if x.get("decision_date")})
        ks = {x.get("permitted_k") for x in g if x.get("permitted_k") is not None}
        if len(dds) < 2 and len(ks) < 2:
            continue
        # Two rows on one ticket are only a RELABEL when the permit is identical; if the
        # permit itself moved it is a genuine re-issue and must not be counted as one.
        kind = "RELABEL" if (len(ks) == 1 and len(dds) >= 2) else "REISSUE"
        out.append({
            "ticket_file": tf,
            "evidence_cutoff": cutoff,
            "decision_dates": dds,
            "permitted_k": (sorted(ks)[0] if len(ks) == 1 else None),
            "n_permitted_k_levels": len(ks),
            "kind": kind,
            "issued_at": sorted({str(x.get("issued_at")) for x in g}),
        })
    out.sort(key=lambda e: (e["evidence_cutoff"] or "", e["ticket_file"] or ""))
    return out


def grid_verdict(ledger_rows, rebal, last_decision_bar, days):
    """C2 part 2: did any GRID bar pass without a permit signing for it?

    Anchors are the ledger's distinct decision_dates at or before the sheet's last
    decision bar -- i.e. bars that have actually happened.  A gap larger than the grid
    means at least one decision bar was skipped, and that is the only mechanical way
    this face can say REFRESH_IS_STALE (r2594: "it has not changed lately" is not
    evidence of a broken refresh)."""
    bars = sorted({str(r.get("decision_date")) for r in ledger_rows or []
                   if r.get("decision_date")})
    if last_decision_bar:
        bars = [b for b in bars if b <= str(last_decision_bar)]
    if len(bars) < 2 or not rebal:
        return {"anchors": bars, "observed_gap_td": None, "grid_td": rebal,
                "verdict": "GRID_UNREADABLE"}
    gap = td_between(bars[-2], bars[-1], days)
    if gap is None:
        return {"anchors": bars, "observed_gap_td": None, "grid_td": rebal,
                "verdict": "GRID_UNREADABLE"}
    if gap == int(rebal):
        v = "GRID_CONFIRMED"
    elif gap > int(rebal):
        v = "GRID_SKIPPED"
    else:
        v = "GRID_SHORTER_THAN_NOMINAL"
    return {"anchors": bars, "observed_gap_td": gap, "grid_td": int(rebal),
            "verdict": v}


def money(tickets, cagr_pct, days):
    """C3: what the cap keeps out of the book, in capital and in annual carry.

    `gap_k = max(0, k_rule - k_now)` -- the floor is a CAP.  A session where the rule
    sits BELOW the permit contributes zero, never a negative: the permit does not hand
    the book extra exposure, and summing a negative would silently turn an unused
    permission into a subsidy (r2386: the denominator must be what the claim is about).

    Each daily ticket governs exactly one session, so the sample is a session count, not
    a calendar span."""
    rows = [t for t in tickets if t.get("k_now") is not None and t.get("k_rule") is not None]
    rows.sort(key=lambda t: t.get("bar") or "")
    per = []
    for t in rows:
        kn, kr = float(t["k_now"]), float(t["k_rule"])
        nav = float(((t.get("nav")) or 1000000.0))
        gap_k = max(0.0, kr - kn)
        per.append({"bar": t.get("bar"), "nav_cny": nav,
                    "gap_pp": round(100.0 * gap_k, PUB_PP),
                    "gap_cny": round(gap_k * nav, PUB_CNY)})

    # The frozen stretch: the longest run of tickets that all carry the SAME forward
    # label (ahead_td > 0).  This is the window the card was worried about, derived
    # rather than hard-coded.
    lab, _ = label_series(tickets, days)
    best, cur = [], []
    for r in lab:
        if r["ahead_td"] is not None and r["ahead_td"] > 0:
            if cur and cur[-1]["decision_date"] != r["decision_date"]:
                cur = []
            cur.append(r)
            if len(cur) > len(best):
                best = list(cur)
        else:
            cur = []

    def _agg(subset):
        if not subset:
            return None
        n = len(subset)
        tot = sum(x["gap_cny"] for x in subset)
        avg = tot / float(n)
        return {"n_sessions": n,
                "first_bar": subset[0]["bar"], "last_bar": subset[-1]["bar"],
                "avg_gap_pp": round(sum(x["gap_pp"] for x in subset) / float(n), PUB_PP),
                "avg_under_cny": round(avg, PUB_CNY),
                "annual_carry_cny": round(avg * cagr_pct / 100.0, PUB_CNY),
                "window_carry_cny": round(tot * cagr_pct / 100.0 / 252.0, PUB_CNY)}

    by_bar = {x["bar"]: x for x in per}
    frozen = [by_bar[r["bar"]] for r in best if r["bar"] in by_bar]
    out = {
        "n_sessions_with_both": len(per),
        "per_session": per,
        "sample": _agg(per),
        "frozen_window": _agg(frozen),
        "latest": (per[-1] if per else None),
        "cagr_pct": cagr_pct,
    }
    if frozen:
        out["frozen_window"]["decision_date"] = best[0]["decision_date"]
        out["frozen_window"]["ahead_td_range"] = [best[0]["ahead_td"],
                                                  best[-1]["ahead_td"]]
        out["frozen_window"]["calendar_span_td"] = td_between(
            frozen[0]["bar"], frozen[-1]["bar"], days)
    return out


def recoverability(tickets, last_decision_bar, days):
    """C4: when the grid bar arrives, does the permit jump to catch up with k_rule?

    Measured on the two tickets straddling the bar -- the session before it and the
    session at/after it -- because that is the pair the question is about."""
    rows = [t for t in tickets
            if t.get("k_now") is not None and t.get("k_rule") is not None and t.get("bar")]
    rows.sort(key=lambda t: t["bar"])
    if not last_decision_bar or len(rows) < 2:
        return {"verdict": "UNMEASURED"}
    before = [t for t in rows if t["bar"] < str(last_decision_bar)]
    at = [t for t in rows if t["bar"] >= str(last_decision_bar)]
    if not before or not at:
        return {"verdict": "UNMEASURED"}
    b, a = before[-1], at[0]
    gap_before = 100.0 * (float(b["k_rule"]) - float(b["k_now"]))
    gap_after = 100.0 * (float(a["k_rule"]) - float(a["k_now"]))
    delta = gap_after - gap_before
    if delta < -1e-9:
        v = "GAP_NARROWED"
    elif delta > 1e-9:
        v = "GAP_WIDENED"
    else:
        v = "GAP_UNCHANGED"
    return {"before_bar": b["bar"], "after_bar": a["bar"],
            "gap_before_pp": round(gap_before, PUB_PP),
            "gap_after_pp": round(gap_after, PUB_PP),
            "gap_delta_pp": round(delta, PUB_PP),
            "k_now_before": b["k_now"], "k_now_after": a["k_now"],
            "k_rule_before": b["k_rule"], "k_rule_after": a["k_rule"],
            "verdict": v}


# -------------------------------------------------------------------------------- build
def build(ticket_dir=None, ledger_path=None, rulers_path=None, prod_path=None,
          next_path=None, cal_path=None):
    tickets = []
    for p in ticket_paths(ticket_dir):
        try:
            t = _load(p)
        except Exception:                                           # noqa: BLE001
            continue
        bar = t.get("evidence_cutoff") or t.get("as_of")
        if not bar:
            continue
        perm = t.get("permission") or {}
        sf = perm.get("floor_source") or {}
        tk = t.get("ticket") or {}
        tickets.append({
            "bar": bar,
            "file": os.path.basename(p),
            "generated": t.get("generated"),
            "k_now": t.get("k_now"),
            "k_rule": t.get("k_rule"),
            "decision_date": sf.get("decision_date"),
            "floor": sf.get("floor"),
            "floor_source": sf.get("source"),
            "nav": tk.get("nav") or perm.get("nav_cny"),
        })
    if not tickets:
        return {"verdict": VERDICT_UNMEASURED,
                "sentence": "没有日票面：这张面没有可读的样本。",
                "reason": "no_tickets"}

    days = trading_days(cal_path)

    ledger = {}
    try:
        ledger = _load(ledger_path or LEDGER_FACE)
    except Exception:                                               # noqa: BLE001
        ledger = {}
    lrows = ledger.get("rows") or []

    rulers = {}
    try:
        rulers = _load(rulers_path or RULERS_FACE)
    except Exception:                                               # noqa: BLE001
        rulers = {}

    prod = {}
    try:
        prod = (_load(prod_path or PRODUCTION_FACE) or {}).get("sheet") or {}
    except Exception:                                               # noqa: BLE001
        prod = {}

    nd = {}
    try:
        nd = _load(next_path or NEXT_DECISION_FACE)
    except Exception:                                               # noqa: BLE001
        nd = {}

    rebal = nd.get("rebal") or 20
    last_decision_bar = prod.get("last_decision_bar") or rulers.get("decision_date")
    label_rows, label_runs = label_series(tickets, days)
    relabels = relabel_events(lrows)
    grid = grid_verdict(lrows, rebal, last_decision_bar, days)
    cagr, cagr_src, book_cutoff = _book_cagr_pct()
    mon = money(tickets, cagr, days)
    rec = recoverability(tickets, last_decision_bar, days)

    producer_source = rulers.get("decision_date_source")
    ahead = [r for r in label_rows if (r.get("ahead_td") or 0) > 0]
    relabel_only = [e for e in relabels if e["kind"] == "RELABEL"]

    # ---- verdict ----------------------------------------------------------------
    if grid["verdict"] == "GRID_SKIPPED":
        verdict, c2 = VERDICT_STALE, C2_STALE
    elif producer_source == "sheet_last_decision_bar" and relabel_only and ahead:
        verdict, c2 = VERDICT_FORWARD, C2_BY_DESIGN
    elif not producer_source and not label_rows:
        verdict, c2 = VERDICT_UNMEASURED, C2_UNMEASURED
    else:
        verdict, c2 = VERDICT_UNMEASURED, C2_UNMEASURED

    fw = mon.get("frozen_window") or {}
    # The semantics is inferred from HISTORICAL artifacts first; the producer's own field
    # today only names it.  Keeping them apart matters because a current-moment receipt
    # cannot testify about what it meant three weeks ago (r2439).
    first_ahead = ahead[0] if ahead else {}
    evidence = [
        "A ticket generated BEFORE the date it carries cannot be reporting a measurement: "
        "%s was generated %s and carries decision_date %s (%s sessions ahead)."
        % (first_ahead.get("bar"), first_ahead.get("generated"),
           first_ahead.get("decision_date"), first_ahead.get("ahead_td")),
        "The same ticket is in the append-only ledger twice with the same permitted_k and "
        "the same cutoff and two different labels (%s relabel event(s)); a stale refresh "
        "would move the permit, not the label."
        % len(relabel_only),
        "Today's producer names the semantics: decision_date_source=%s, and says the clock "
        "cannot name a future phase-0 bar so it signs for the session the sheet decided at."
        % producer_source,
    ]
    sentence = None
    if verdict == VERDICT_FORWARD:
        sentence = (
            "票面上的 decision_date 不是「上次重测日」，而是这张许可签的那根决策 bar——在 bar 到"
            "来之前它是一个未来日期（同一张 11-12 票在台账里留下两条行，permitted_k 与 cutoff "
            "完全相同，只有标签从 11-11 滚到 12-09）。真实网格是 %s 个交易日（台账两根锚 bar "
            "相距 %s 根，%s）；冻结窗 %s..%s（%s 个交易日，标签前瞻 %s~%s 根）里平均少投 %s 元，"
            "按书本 %s%% 折 %s 元/年；到 %s 这根网格 bar，许可没有补回，缺口 %s 反而从 %spp 走宽到 %spp。"
            % (grid["grid_td"], grid["observed_gap_td"], grid["verdict"],
               fw.get("first_bar"), fw.get("last_bar"), fw.get("n_sessions"),
               (fw.get("ahead_td_range") or [None, None])[0],
               (fw.get("ahead_td_range") or [None, None])[1],
               format(fw.get("avg_under_cny") or 0, ",.0f"), cagr,
               format(fw.get("annual_carry_cny") or 0, ",.0f"),
               rec.get("after_bar"), rec.get("verdict"),
               rec.get("gap_before_pp"), rec.get("gap_after_pp")))
    elif verdict == VERDICT_STALE:
        sentence = ("台账两根决策 bar 相距 %s 根，超过名义网格 %s 根：中间有网格 bar 没有许可签"
                    "字，刷新腿断了。" % (grid["observed_gap_td"], grid["grid_td"]))
    else:
        sentence = ("权限面没有自述 decision_date 的语义，票面也没有可读的前瞻标签：这题只能记"
                    "UNMEASURED（r2594：看起来很久没变不是刷新断了的证据）。")

    out = {
        "face": "etf_book_floor_refresh_cadence",
        "schema": "etf-book-floor-refresh-cadence/v1",
        "question": "权限地板多久重测一次；冻结窗内少投的本金折一年多少钱；重测时会不会补回",
        "evidence_cutoff": tickets[-1]["bar"] if tickets else None,
        "ticket_file": tickets[-1]["file"] if tickets else None,
        "book_arm": "nobond_vt08",
        "cagr_pp": round(cagr, 4),
        "cagr_source": cagr_src,
        "book_evidence_cutoff": book_cutoff,
        "grid": grid,
        "decision_date_source": producer_source,
        "decision_date_why": rulers.get("decision_date_why"),
        "label_series": label_rows,
        "label_runs": label_runs,
        "n_with_label": len(label_rows),
        "n_ahead": len(ahead),
        "max_ahead_td": max([r["ahead_td"] for r in ahead], default=None),
        "relabels": relabels,
        "n_relabel": len(relabel_only),
        "n_reissue": len([e for e in relabels if e["kind"] == "REISSUE"]),
        "money": mon,
        "recoverability": rec,
        "evidence_for_semantics": evidence,
        "c2_cadence": c2,
        "verdict": verdict,
        "sentence": sentence,
        "what_this_does_not_claim": [
            "不重测地板、不改权限面、不改任何仓位（r1852：生产者已声明的事读者不再判一遍）",
            "不宣称 k_rule 是正确尺寸；本面只量许可与规则之间的差额值多少钱",
            "少投的钱按书本平均收益定价，不是已实现的损失；钱停在现金腿，未计融资成本",
            "不是信号、不是建议",
        ],
        "generated": None,
    }
    return out


def _now():
    import datetime
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


# -------------------------------------------------------------------------------- check
def _cmp(a, b, nd):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return round(float(a), nd) == round(float(b), nd)
    except Exception:                                               # noqa: BLE001
        return a == b


def input_staleness(face, fresh):
    """Inputs that moved under this face: a reprice is what that buys (r2862/r2475).

    The book's own annual return prices every CNY in `money`, and it is not a constant:
    etf_nobond_vt moved 12-11 -> 12-18 (10.35 -> 10.32) while every ticket stayed put.
    The old check had no slot for that input, so the money totals disagreed and it
    printed CHECK FAILED -- a word the chain never pays a refresh for (r2576).
    """
    stale = []
    if face.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        stale.append("cutoff %s -> %s" % (face.get("evidence_cutoff"),
                                          fresh.get("evidence_cutoff")))
    if face.get("n_with_label") != fresh.get("n_with_label"):
        stale.append("n_with_label %s -> %s" % (face.get("n_with_label"),
                                                fresh.get("n_with_label")))
    if (face.get("grid") or {}).get("verdict") != (fresh.get("grid") or {}).get("verdict"):
        stale.append("grid verdict %s -> %s" % ((face.get("grid") or {}).get("verdict"),
                                                (fresh.get("grid") or {}).get("verdict")))
    if (face.get("grid") or {}).get("observed_gap_td") != \
            (fresh.get("grid") or {}).get("observed_gap_td"):
        stale.append("observed_gap_td %s -> %s"
                     % ((face.get("grid") or {}).get("observed_gap_td"),
                        (fresh.get("grid") or {}).get("observed_gap_td")))
    if face.get("n_relabel") != fresh.get("n_relabel"):
        stale.append("n_relabel %s -> %s" % (face.get("n_relabel"), fresh.get("n_relabel")))
    for key in ("book_evidence_cutoff", "cagr_pp", "cagr_source"):
        if face.get(key) != fresh.get(key):
            stale.append("%s %s -> %s" % (key, face.get(key), fresh.get(key)))
    return stale


def check():
    if not os.path.exists(OUT_JSON):
        return ["面不存在"], [], []
    face = _load(OUT_JSON)
    fresh = build()
    bad, mism = [], []
    stale = input_staleness(face, fresh)

    if not stale:
        if face.get("verdict") != fresh.get("verdict"):
            mism.append("verdict %s != %s" % (face.get("verdict"), fresh.get("verdict")))
        if face.get("c2_cadence") != fresh.get("c2_cadence"):
            mism.append("c2 %s != %s" % (face.get("c2_cadence"), fresh.get("c2_cadence")))
        fm, nm = (face.get("money") or {}), (fresh.get("money") or {})
        for win in ("sample", "frozen_window", "latest"):
            a, b = (fm.get(win) or {}), (nm.get(win) or {})
            for key in ("n_sessions", "avg_gap_pp", "avg_under_cny", "annual_carry_cny",
                        "bar"):
                if not _cmp(a.get(key), b.get(key), PUB_PP if key.endswith("_pp") else PUB_CNY):
                    mism.append("%s.%s %s != %s" % (win, key, a.get(key), b.get(key)))
        fr, nr = (face.get("recoverability") or {}), (fresh.get("recoverability") or {})
        for key in ("verdict", "gap_before_pp", "gap_after_pp", "gap_delta_pp"):
            if not _cmp(fr.get(key), nr.get(key), PUB_PP):
                mism.append("recoverability.%s %s != %s" % (key, fr.get(key), nr.get(key)))
        if len(face.get("label_runs") or []) != len(fresh.get("label_runs") or []):
            mism.append("label_runs length %s != %s"
                        % (len(face.get("label_runs") or []),
                           len(fresh.get("label_runs") or [])))
    return bad, stale, mism


# ----------------------------------------------------------------------------------- md
def render_md(face):
    L = []
    m = face.get("money") or {}
    fw = m.get("frozen_window") or {}
    rec = face.get("recoverability") or {}
    grid = face.get("grid") or {}
    L.append("# ETF 书：权限地板多久重测一次，票面上那个日期到底是什么")
    L.append("")
    L.append("> %s 自动生成（`scripts/etf_book_floor_refresh_cadence.py run`）。"
             "只读已发布票面与权限面，不重测地板、不改仓位。" % face.get("evidence_cutoff"))
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append(face.get("sentence") or "")
    L.append("")
    L.append("## 三个时钟，别混成一个")
    L.append("")
    L.append("| 时钟 | 是什么 | 证据 |")
    L.append("|---|---|---|")
    L.append("| 决策网格 | %s 个交易日一根 | 台账两根锚 bar（%s）相距 %s 根，%s |"
             % (grid.get("grid_td"),
                " → ".join(grid.get("anchors") or [])[-24:],
                grid.get("observed_gap_td"), grid.get("verdict")))
    L.append("| 许可标签 | 这张许可签的那根 bar；到之前是未来日期 | 权限面自述 `decision_date_source=%s`；同一张票两条台账行只有标签变了（%s 次 RELABEL，%s 次真正的重签） |"
             % (face.get("decision_date_source"), face.get("n_relabel"),
                face.get("n_reissue")))
    L.append("| 许可数值 | 权限面被重跑时才变 | 台账行日期＝许可签发日，不等于网格日 |")
    L.append("")
    L.append("## 冻结窗的钱（按书本 %s%% 定价）" % face.get("cagr_pp"))
    L.append("")
    if fw:
        L.append("- 窗口 **%s .. %s**（%s 个交易日，标签前瞻 %s~%s 根）"
                 % (fw.get("first_bar"), fw.get("last_bar"), fw.get("n_sessions"),
                    (fw.get("ahead_td_range") or [None, None])[0],
                    (fw.get("ahead_td_range") or [None, None])[1]))
        L.append("- 平均少投 **%s 元**（%spp），折 **%s 元/年**；这 %s 个交易日实际少收 %s 元"
                 % (format(fw.get("avg_under_cny") or 0, ",.0f"), fw.get("avg_gap_pp"),
                    format(fw.get("annual_carry_cny") or 0, ",.0f"),
                    fw.get("n_sessions"), format(fw.get("window_carry_cny") or 0, ",.0f")))
    if m.get("sample"):
        s = m["sample"]
        L.append("- 全样本 %s 个交易日：平均 %spp，折 %s 元/年"
                 % (s.get("n_sessions"), s.get("avg_gap_pp"),
                    format(s.get("annual_carry_cny") or 0, ",.0f")))
    lt = m.get("latest") or {}
    if lt:
        L.append("- 最新一场 %s：%spp，%s 元/年" % (lt.get("bar"), lt.get("gap_pp"),
                                                   format(round((lt.get("gap_cny") or 0) * (face.get("cagr_pp") or 0) / 100.0), ",.0f")))
    L.append("")
    L.append("## 重测那根 bar 补没补回来")
    L.append("")
    L.append("- %s（网格 bar 前一场）→ %s：许可 %s → %s，规则 %s → %s，缺口 %s → %s（%+.2fpp），判词 **%s**"
             % (rec.get("before_bar"), rec.get("after_bar"),
                rec.get("k_now_before"), rec.get("k_now_after"),
                rec.get("k_rule_before"), rec.get("k_rule_after"),
                rec.get("gap_before_pp"), rec.get("gap_after_pp"),
                rec.get("gap_delta_pp") or 0.0, rec.get("verdict")))
    L.append("- 所以「等下一次重测就补回来」是错的：重测把许可换成那一根自己的尺子值，缺口可以走宽。")
    L.append("")
    L.append("## 不宣称")
    L.append("")
    for x in face.get("what_this_does_not_claim") or []:
        L.append("- %s" % x)
    L.append("")
    return "\n".join(L)


# ------------------------------------------------------------------------------ selftest
def _ticket(bar, dd, k_now, k_rule, nav=1000000.0, gen=None):
    return {"bar": bar, "decision_date": dd, "k_now": k_now, "k_rule": k_rule,
            "floor": k_now, "nav": nav, "generated": gen, "file": "T-%s.json" % bar}


def selftest():
    fails = []
    ran = []

    def leg(ok, msg):
        ran.append(True)
        if not ok:
            fails.append(msg)

    days = ["2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12",
            "2026-11-13", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19",
            "2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26",
            "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03",
            "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10",
            "2026-12-11"]

    # L1 the calendar decides, not subtraction: Fri 11-06 -> Mon 11-09 is ONE session,
    # three calendar days.
    leg(td_between("2026-11-06", "2026-11-09", days) == 1, "L1 calendar sessions")
    leg(td_between("2026-11-12", "2026-12-09", days) == 19, "L1b 19 sessions to the label")

    # L2 a forward label reads positive; a same-day label reads zero.
    tos = [_ticket("2026-11-12", "2026-12-09", 0.43, 0.46),
           _ticket("2026-12-09", "2026-12-09", 0.40, 0.45)]
    rows, runs = label_series(tos, days)
    leg(rows[0]["ahead_td"] == 19 and rows[1]["ahead_td"] == 0, "L2 ahead sign")
    leg(len(runs) == 2, "L2b two runs")

    # L3 the same ticket + same permit + a different label is a RELABEL; a different
    # permit is a REISSUE and must not be counted as one.
    led = [{"ticket_file": "A", "evidence_cutoff": "2026-11-12", "decision_date": "2026-11-11",
            "permitted_k": 0.432195, "issued_at": "2026-11-12T16:53"},
           {"ticket_file": "A", "evidence_cutoff": "2026-11-12", "decision_date": "2026-12-09",
            "permitted_k": 0.432195, "issued_at": "2026-11-13T20:56"},
           {"ticket_file": "B", "evidence_cutoff": "2026-11-20", "decision_date": "2026-12-09",
            "permitted_k": 0.435003, "issued_at": "2026-11-20T19:36"},
           {"ticket_file": "B", "evidence_cutoff": "2026-11-20", "decision_date": "2026-12-09",
            "permitted_k": 0.431646, "issued_at": "2026-11-21T19:36"}]
    ev = relabel_events(led)
    kinds = {e["ticket_file"]: e["kind"] for e in ev}
    leg(kinds.get("A") == "RELABEL", "L3 relabel detected")
    leg(kinds.get("B") == "REISSUE", "L3b reissue not counted as relabel")

    # L4 the grid: 20 sessions confirms, 13 sessions is a skipped bar (and the face must
    # then say REFRESH_IS_STALE).
    g_ok = grid_verdict([{"decision_date": "2026-11-11"}, {"decision_date": "2026-12-09"}],
                        20, "2026-12-09", days)
    leg(g_ok["verdict"] == "GRID_CONFIRMED" and g_ok["observed_gap_td"] == 20,
        "L4 grid confirmed")
    g_bad = grid_verdict([{"decision_date": "2026-11-06"}, {"decision_date": "2026-12-09"}],
                         20, "2026-12-09", days)
    leg(g_bad["verdict"] == "GRID_SKIPPED", "L4b skipped grid")
    g_short = grid_verdict([{"decision_date": "2026-11-20"}, {"decision_date": "2026-12-09"}],
                           20, "2026-12-09", days)
    leg(g_short["verdict"] == "GRID_SHORTER_THAN_NOMINAL", "L4b2 shorter than nominal is its own word")
    g_none = grid_verdict([{"decision_date": "2026-12-09"}], 20, "2026-12-09", days)
    leg(g_none["verdict"] == "GRID_UNREADABLE", "L4c one anchor is not a grid")

    # L5 the cap never pays: k_now > k_rule contributes ZERO, not a negative.
    mon = money([_ticket("2026-12-01", None, 0.50, 0.40),
                 _ticket("2026-12-02", None, 0.40, 0.45)], 10.0, days)
    leg(mon["per_session"][0]["gap_pp"] == 0.0, "L5 cap is one-sided")
    leg(mon["per_session"][1]["gap_cny"] == 50000, "L5b 5pp on 1m")

    # L6 the annual price is mean capital x CAGR, NOT the sum over 252 sessions.
    leg(mon["sample"]["avg_under_cny"] == 25000, "L6 mean, not sum")
    leg(mon["sample"]["annual_carry_cny"] == 2500, "L6b 25k x 10%")

    # L7 the label is not an input to the money: relabelling the same two tickets must
    # not move a single CNY.
    a = money([_ticket("2026-12-01", "2026-12-09", 0.40, 0.45)], 10.0, days)
    b = money([_ticket("2026-12-01", "2026-11-11", 0.40, 0.45)], 10.0, days)
    leg(a["sample"]["avg_under_cny"] == b["sample"]["avg_under_cny"], "L7 label not money")

    # L8 recoverability reads the pair that straddles the bar, and widening is named.
    r = recoverability([_ticket("2026-12-08", "2026-12-09", 0.431646, 0.45663),
                        _ticket("2026-12-09", "2026-12-09", 0.402137, 0.45663)],
                       "2026-12-09", days)
    leg(r["verdict"] == "GAP_WIDENED" and abs(r["gap_delta_pp"] - 2.9509) < 5e-4,
        "L8 widened by 2.9509")
    r2 = recoverability([_ticket("2026-12-08", "2026-12-09", 0.40, 0.45663),
                         _ticket("2026-12-09", "2026-12-09", 0.45663, 0.45663)],
                        "2026-12-09", days)
    leg(r2["verdict"] == "GAP_NARROWED" and abs(r2["gap_delta_pp"] + 5.663) < 5e-3,
        "L8b narrowing named")

    # L9 the frozen window is DERIVED (longest run of same forward label), not typed in.
    tk = [_ticket("2026-11-12", "2026-12-09", 0.43, 0.46),
          _ticket("2026-11-13", "2026-12-09", 0.43, 0.46),
          _ticket("2026-12-09", "2026-12-09", 0.40, 0.46)]
    m9 = money(tk, 10.0, days)
    leg(m9["frozen_window"]["n_sessions"] == 2, "L9 longest forward run")
    leg(m9["frozen_window"]["first_bar"] == "2026-11-12", "L9b run start")

    # L10 a ticket with no k_rule is counted out of the money, not silently zero-filled.
    m10 = money([_ticket("2026-12-01", "2026-12-09", 0.40, None)], 10.0, days)
    leg(m10["n_sessions_with_both"] == 0 and m10["sample"] is None, "L10 refusal counted")

    # L11 nothing readable -> UNMEASURED, never a silent pass (r1108).
    g11 = grid_verdict([], 20, None, days)
    leg(g11["verdict"] == "GRID_UNREADABLE", "L11 unreadable grid")
    leg(recoverability([], None, days)["verdict"] == "UNMEASURED", "L11b unreadable pair")

    # L12 a label off the calendar cannot be turned into a lag (no invented sessions).
    leg(td_between("2026-11-12", "2027-01-07", days) is None, "L12 off-calendar is None")

    # L13 (r2862) the book's own annual return is an input, not a constant.  It moved
    # 10.35 -> 10.32 when etf_nobond_vt refreshed to 12-18 while every ticket stood
    # still; the money totals disagreed and the old check called that CHECK FAILED,
    # which the chain never pays a refresh for.  A moved input is STALE.
    base_face = {"evidence_cutoff": "2026-12-11", "n_with_label": 30,
                 "book_evidence_cutoff": "2026-12-11", "cagr_pp": 10.35,
                 "cagr_source": "import:etf_book_k_rule_gap_series",
                 "grid": {"verdict": "GRID_CONFIRMED", "observed_gap_td": 20},
                 "n_relabel": 1}
    moved_face = dict(base_face, book_evidence_cutoff="2026-12-18", cagr_pp=10.32)
    leg(any("cagr_pp" in x for x in input_staleness(base_face, moved_face)),
        "L13 moved book CAGR is STALE, not a money mismatch")
    leg(input_staleness(base_face, dict(base_face)) == [],
        "L13b same inputs are not stale")

    if fails:
        print("SELFTEST FAILED %d/%d" % (len(fails), len(ran)))
        for f in fails:
            print("  - %s" % f)
        return 1
    print("SELFTEST PASS %d/%d" % (len(ran), len(ran)))
    return 0


# ---------------------------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)

    if args.mode == "selftest":
        return selftest()

    if args.mode == "check":
        bad, stale, mism = check()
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
        print("CHECK_OK %s grid=%s/%s relabel=%s frozen=%s/%spp"
              % (face.get("verdict"), (face.get("grid") or {}).get("observed_gap_td"),
                 (face.get("grid") or {}).get("grid_td"), face.get("n_relabel"),
                 ((face.get("money") or {}).get("frozen_window") or {}).get("n_sessions"),
                 ((face.get("money") or {}).get("frozen_window") or {}).get("avg_gap_pp")))
        return 0

    face = build()
    if face.get("verdict") == VERDICT_UNMEASURED and face.get("reason") == "no_tickets":
        print("CANNOT BUILD: no tickets")
        return 2
    face["generated"] = _now()
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(face) + "\n")
    print("%s :: %s" % (face.get("verdict"), face.get("c2_cadence")))
    print(face.get("sentence"))
    print("wrote %s" % os.path.relpath(OUT_JSON, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
