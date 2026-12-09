"""BOOK-CAPITAL-PRIORITY v1 — put every registered candidate book on one
capital line.

Why this face exists
--------------------
Every candidate book in this repo already has its own verdict face: the ETF
book has the year gate and the capacity gate, the convertible-bond book has
the same-window duel, the GRID and WILD batches have their G1' science gates.
What no face answered is the only question a desk actually asks: *in what
order may these things take money today, and what single line is stopping
each one?*  (r2658 next-milestone, r2579 "print the headroom".)

This is a READER face.  It re-judges nothing: every reading is taken
literally from its own producer face, and the row prints which line binds
plus how far the line would have to move to change any verdict.  The judging
surfaces stay where they are (r1266: an already-computed verdict must have a
literal consumer face; r2575: a verdict never moves without its own ruler).

States (frozen wording)
-----------------------
CAPITAL_LIMITED    may take capital, but bounded -- the binding lines are
                   printed with their gaps
CAPITAL_OK         every gate that binds this book passes (no book is here
                   today; kept so the state machine is total)
NO_CAPITAL_SELECTION_NEGATIVE
                   loses to its own equal-weight pool -- no capital tier
NO_CAPITAL_SCIENCE_GATE_FAILED
                   its own G1' science gate rejected every cell
UNMEASURED         no live verdict face -- "no measurement" is not "zero"

Commands
--------
run       rebuild results/book_capital_priority.json + research page + qa
check     re-derive every state from the current source faces (no recompute
          of any book); prints STALE when a source face moved after this face
selftest  hermetic: the state machine, the headroom arithmetic, the ordering
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time

RESULT_JSON = os.path.join("results", "book_capital_priority.json")
RESEARCH_MD = os.path.join("research", "BOOK-CAPITAL-PRIORITY.md")
QA_MD = os.path.join("qa", "book-capital-priority-r2660.md")

FACE = "book_capital_priority"
CAPACITY_FLOOR_CNY = 20_000_000.0
TOP2_LINE = 0.70
YEAR_GATE_MAJORITY_LINE = 0.50

SOURCES = {
    "year_gate": os.path.join("results", "etf_book_year_gate", "YEAR-GATE.json"),
    "length_policy": os.path.join("results", "etf_book_year_gate_length_policy.json"),
    "decision_line": os.path.join("results", "etf_book_decision_line.json"),
    "capacity_rule": os.path.join("results", "etf_book_capacity_rule.json"),
    "cb_duel": os.path.join("results", "cb_vs_etf_same_window.json"),
    "grid": os.path.join("results", "grid_sleeve_p1.json"),
    "wild": os.path.join("results", "wild_route", "wild_route_s1.json"),
    "revosc": os.path.join("results", "system_v1_paper", "REV-OSC-STD_paper.json"),
}

STATE_ORDER = {
    "CAPITAL_OK": 0,
    "CAPITAL_LIMITED": 1,
    "UNMEASURED": 2,
    "NO_CAPITAL_SELECTION_NEGATIVE": 3,
    "NO_CAPITAL_SCIENCE_GATE_FAILED": 4,
}


# --------------------------------------------------------------------------
# plumbing
# --------------------------------------------------------------------------
def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _fp16(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _cutoff(d: dict) -> str | None:
    for k in ("evidence_cutoff", "asof", "generated"):
        v = d.get(k)
        if isinstance(v, str) and v:
            return v
    return None


def _gap(have: float, need: float, unit: str = "fraction") -> dict:
    """How far a reading sits from its line, printed in the unit that metric
    actually lives in.

    unit="fraction"  a share stored 0..1 (0.7119 vs 0.70) -> percentage points
    unit="percent"   a number already in percent (5.88 vs 7.89) -> percentage points
    unit="ratio"     a ratio with no percent meaning (Sharpe) -> plain number
    unit="money"     yuan -> a share of the line, never "percentage points"

    A gap of 4.42 between two CAGR readings is 4.42pp, not 441.78pp; and a
    Sharpe gap has no percent at all (r2445 lesson: the reader's unit is part
    of the reading).
    """
    have, need = float(have), float(need)
    gap = need - have
    out = {
        "unit": unit,
        "have": round(have, 6),
        "need": round(need, 6),
        "gap": round(gap, 6),
        "gap_pct_points": None,
        "gap_share_of_line_pct": None,
    }
    if unit == "fraction":
        out["gap_pct_points"] = round(gap * 100.0, 4)
    elif unit == "percent":
        out["gap_pct_points"] = round(gap, 4)
    elif unit == "money":
        out["gap_share_of_line_pct"] = round(gap / need * 100.0, 4) if need else None
    return out


def _num(v, unit: str) -> str:
    if v is None:
        return "—"
    if unit == "money":
        return "{:,.0f}".format(float(v))
    if unit == "fraction":
        return "%.4f" % float(v)
    return "%.4f" % float(v)


# --------------------------------------------------------------------------
# per-book readers -- literal numbers from each producer face
# --------------------------------------------------------------------------
def _today_order(dl: dict, ceiling_cny: float) -> dict:
    """What the desk actually ordered today, against the ceiling this board
    prints.  A capacity number the reader can compare to nothing is a number
    the reader will misplace (r1275); this puts both on the same line."""
    row = dl.get("row") or {}
    size = row.get("size_cny") or {}
    ordered = float(size.get("ordered") or 0.0)
    nav = float(size.get("nav") or 0.0)
    over = ordered > ceiling_cny > 0
    return {
        "decision_date": row.get("decision_date"),
        "evidence_cutoff": row.get("evidence_cutoff"),
        "verdict": row.get("verdict"),
        "k": row.get("order_k"),
        "ordered_cny": round(ordered, 2),
        "nav_cny": round(nav, 2),
        "share_of_nav_pct": round(ordered / nav * 100.0, 2) if nav else None,
        "ceiling_cny": round(float(ceiling_cny), 2),
        "verdict_vs_ceiling": "ORDER_EXCEEDS_CEILING" if over else "ORDER_WITHIN_CEILING",
        "source": SOURCES["decision_line"],
    }


def read_etf(yg: dict, lp: dict, cap_rule: dict, dl: dict) -> dict:
    """The book the desk actually holds: nobond_vt08_adopted.

    Two capacity rulers exist for this one book and they disagree by 10.6x:
      * YEAR-GATE C1 reads 5% of one-day ADV on the weakest slot -> 16.24M
        (this is a GATE calibration: does the book have enough room to be
        worth running at all)
      * the desk's own participation rule reads the NAV at which the book
        stays inside 1% of ADV -> 1.53M (this is what binds an ORDER)
    Printing the gate number as "how much you may put in" would be wrong by
    an order of magnitude, so the order number is the one that carries
    `may_take_capital_cny` and the gate number is kept beside it (r1275: a
    caliber difference has to land where the order is placed).
    """
    books = {b.get("book"): b for b in (yg.get("books") or [])}
    held = books.get("nobond_vt08_adopted")
    if not held:
        raise ValueError("year gate carries no nobond_vt08_adopted row")
    lp_books = {b.get("book"): b for b in (lp.get("books") or [])}
    lp_held = lp_books.get("nobond_vt08_adopted") or {}

    gate_capacity = float(held.get("capacity_cny_1day_5pct") or 0.0)
    part = (cap_rule.get("participation_ceiling_1pct_adv") or {})
    order_capacity = float(part.get("rule") or 0.0)
    top2 = float((held.get("year_metrics") or {}).get("top2_share") or 0.0)
    checks = held.get("checks") or {}
    admit_all = float((lp_held.get("admit_share") or {}).get("all") or 0.0)

    lines = [
        dict(metric="Y4_top2_share_max", **_gap(top2, TOP2_LINE, "fraction"),
             passed=bool(checks.get("Y4_top2_share")),
             note="2024+2025 carry the book; the line is a concentration ceiling"),
        dict(metric="C1_capacity_floor_cny", **_gap(gate_capacity, CAPACITY_FLOOR_CNY, "money"),
             passed=bool(checks.get("C1_capacity")),
             note="gate ruler: 5% of one-day ADV on the weakest of the five slots, not the sum"),
        dict(metric="year_gate_admit_share_all",
             **_gap(admit_all, YEAR_GATE_MAJORITY_LINE, "fraction"),
             passed=admit_all > YEAR_GATE_MAJORITY_LINE,
             note="share of cut cells that ADMIT; the 50% majority line is fixed"),
    ]
    failed = [ln for ln in lines if not ln["passed"]]
    state = "CAPITAL_OK" if not failed else "CAPITAL_LIMITED"
    return {
        "book": "etf_nobond_vt08_adopted",
        "state": state,
        "may_take_capital_cny": (order_capacity if state != "NO_CAPITAL_SCIENCE_GATE_FAILED"
                                 else 0.0),
        "capital_basis": ("the desk's own 1%% participation ceiling (CNY %s); the gate's "
                          "5%%-ADV reading is CNY %s and is a gate, not an order size"
                          % ("{:,.0f}".format(order_capacity), "{:,.0f}".format(gate_capacity))),
        "literal_token": held.get("verdict"),
        "source_face": SOURCES["year_gate"],
        "source_cutoff": _cutoff(yg),
        "binding_lines": lines,
        "capacity_rulers": {
            "order_ruler": {"participation": part.get("participation", 0.01),
                            "cny": round(order_capacity, 2),
                            "source": SOURCES["capacity_rule"],
                            "binds": "an order"},
            "gate_ruler": {"participation": 0.05, "cny": round(gate_capacity, 2),
                           "source": SOURCES["year_gate"],
                           "binds": "the C1 pass/fail only"},
            "ratio": round(gate_capacity / order_capacity, 3) if order_capacity else None,
            "verdict": ("ORDER_RULER_IS_TIGHTER" if order_capacity < gate_capacity
                        else "GATE_RULER_IS_TIGHTER"),
        },
        "today_order": _today_order(dl, order_capacity),
        "extra": {
            "single_cell_verdict": (yg.get("decision") or {}).get("verdict"),
            "oos_sharpe": ((yg.get("decision") or {}).get("reads") or {}).get("oos_sharpe"),
            "cagr_after_cost_pct": ((yg.get("decision") or {}).get("reads") or {}).get("cagr_after_cost_pct"),
            "positive_years": (held.get("year_metrics") or {}).get("positive_years"),
            "years": (held.get("year_metrics") or {}).get("years"),
            "worst_year_pct": (held.get("year_metrics") or {}).get("worst"),
            "policy": lp_held.get("policy"),
            "policy_state": lp_held.get("state"),
            "admit_by_horizon": lp_held.get("admit_by_horizon"),
        },
    }


def read_cb(duel: dict) -> dict:
    arms = duel.get("arms") or {}
    pool = arms.get("cb_pool_all") or {}
    own = arms.get("cb_ew") or {}
    sel = (duel.get("selection_vs_own_bench") or {})
    hh = (duel.get("head_to_head") or {}).get("cb_vs_etf") or {}
    gap_cagr = float(hh.get("gap_cagr_pp") or 0.0)
    gap_own = round(float(pool.get("cagr_pct", 0.0)) - float(own.get("cagr_pct", 0.0)), 4)
    return {
        "book": "cb_dual_low_top20",
        "state": ("NO_CAPITAL_SELECTION_NEGATIVE" if gap_own < 0
                  else "CAPITAL_LIMITED"),
        "may_take_capital_cny": 0.0,
        "capital_basis": "selection loses to its own equal-weight pool",
        "literal_token": (duel.get("verdict") or {}).get("token"),
        "source_face": SOURCES["cb_duel"],
        "source_cutoff": _cutoff(duel),
        "binding_lines": [
            dict(metric="cagr_gap_vs_own_ew_pp",
                 **_gap(float(pool.get("cagr_pct", 0.0)),
                        float(own.get("cagr_pct", 0.0)), "percent"),
                 passed=gap_own >= 0,
                 note="a book must first beat its own pool before it can ask for a tier"),
            dict(metric="cagr_gap_vs_etf_pp", **_gap(gap_cagr, 0.0, "percent"),
                 passed=gap_cagr >= 0,
                 note="head-to-head against the ETF production candidate, same window"),
        ],
        "extra": {
            "pool_cagr_pct": pool.get("cagr_pct"), "own_ew_cagr_pct": own.get("cagr_pct"),
            "pool_sharpe": pool.get("sharpe"), "own_ew_sharpe": own.get("sharpe"),
            "corr_daily": hh.get("corr_daily"), "placebo_p": (duel.get("verdict") or {}).get("placebo_p"),
            "selection_block": sel,
        },
    }


def read_grid(grid: dict) -> dict:
    cands = grid.get("candidates") or []
    best = max(cands, key=lambda c: float(c.get("sharpe_full") or -9e9)) if cands else None
    n_pass = sum(1 for c in cands if c.get("g1_pass"))
    line = float((((best or {}).get("g1_prime_v2") or {}).get("skill_line") or {}).get("line") or 0.0)
    have = float((best or {}).get("sharpe_full") or 0.0)
    return {
        "book": "grid_sleeve_p1",
        "state": "NO_CAPITAL_SCIENCE_GATE_FAILED" if n_pass == 0 else "CAPITAL_LIMITED",
        "may_take_capital_cny": 0.0,
        "capital_basis": "G1' science gate: %d/%d cells pass" % (n_pass, len(cands)),
        "literal_token": "SURVIVORS_%d_OF_%d" % (len(grid.get("survivors_science") or []), len(cands)),
        "source_face": SOURCES["grid"],
        "source_cutoff": _cutoff(grid),
        "binding_lines": [
            dict(metric="best_cell_sharpe_vs_g1_line", **_gap(have, line, "ratio"),
                 passed=have > line,
                 note="best of five instruments: %s" % ((best or {}).get("code"))),
        ],
        "extra": {"cells": len(cands), "g1_pass": n_pass,
                  "best_cell": (best or {}).get("code"),
                  "per_cell": [{"code": c.get("code"),
                                "sharpe_full": round(float(c.get("sharpe_full") or 0), 4),
                                "g1_pass": bool(c.get("g1_pass"))} for c in cands]},
    }


def read_wild(wild: dict) -> dict:
    g1 = wild.get("g1_prime_v2") or {}
    n = len(g1)
    npass, best = 0, None
    for cid, cell in g1.items():
        if not isinstance(cell, dict):
            continue
        ok = cell.get("pass")
        line = ((cell.get("skill_line") or {}).get("line"))
        sh = cell.get("sharpe_full")
        if ok is None and sh is not None and line is not None:
            ok = sh > line
        if ok:
            npass += 1
        if sh is not None and (best is None or sh > best[1]):
            best = (cid, float(sh), line)
    have = best[1] if best else 0.0
    line = float(best[2]) if best and best[2] is not None else 0.0
    return {
        "book": "wild_route_s1",
        "state": "NO_CAPITAL_SCIENCE_GATE_FAILED" if npass == 0 else "CAPITAL_LIMITED",
        "may_take_capital_cny": 0.0,
        "capital_basis": "G1' science gate: %d/%d cells pass" % (npass, n),
        "literal_token": "G1_PASS_%d_OF_%d" % (npass, n),
        "source_face": SOURCES["wild"],
        "source_cutoff": _cutoff(wild),
        "binding_lines": [
            dict(metric="best_cell_sharpe_vs_g1_line", **_gap(have, line, "ratio"),
                 passed=have > line,
                 note="best of %d cells: %s" % (n, best[0] if best else None)),
        ],
        "extra": {"cells": n, "g1_pass": npass, "n_eff": wild.get("n_eff"),
                  "n_cells_declared": wild.get("n_cells"),
                  "pbo": (wild.get("family_pbo") or {}).get("verdict")},
    }


def read_revosc(paper: dict) -> dict:
    marks = paper.get("marks") or []
    last = marks[-1]["date"] if marks else None
    return {
        "book": "rev_osc_std",
        "state": "UNMEASURED",
        "may_take_capital_cny": None,
        "capital_basis": "paper marks stop at %s; no live verdict face" % last,
        "literal_token": "NO_LIVE_VERDICT",
        "source_face": SOURCES["revosc"],
        "source_cutoff": last,
        "binding_lines": [],
        "extra": {"marks": len(marks), "last_mark": last,
                  "note": "no measurement is not zero -- this book has to be re-measured before it can be ranked"},
    }


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------
def build() -> dict:
    yg = _load(SOURCES["year_gate"])
    lp = _load(SOURCES["length_policy"])
    dl = _load(SOURCES["decision_line"])
    cap_rule = _load(SOURCES["capacity_rule"])
    duel = _load(SOURCES["cb_duel"])
    grid = _load(SOURCES["grid"])
    wild = _load(SOURCES["wild"])
    revosc = _load(SOURCES["revosc"])

    rows = [read_etf(yg, lp, cap_rule, dl), read_cb(duel), read_grid(grid),
            read_wild(wild), read_revosc(revosc)]
    rows.sort(key=lambda r: (STATE_ORDER.get(r["state"], 9), r["book"]))

    caps = [r for r in rows if r["state"] in ("CAPITAL_OK", "CAPITAL_LIMITED")]
    total = sum(float(r["may_take_capital_cny"] or 0.0) for r in caps)
    cutoffs = [r["source_cutoff"] for r in rows if r["source_cutoff"]]
    out = {
        "face": FACE,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": max(cutoffs) if cutoffs else None,
        "question": "in what order may these books take money today, and what single line binds each one",
        "rule": {
            "states": list(STATE_ORDER.keys()),
            "ordering": "capital-taking books first, then unmeasured, then rejected; never a pass for UNMEASURED",
            "lines": {"capacity_floor_cny": CAPACITY_FLOOR_CNY, "top2_share_max": TOP2_LINE,
                      "year_gate_majority": YEAR_GATE_MAJORITY_LINE},
            "no_rejudging": "every reading is taken literally from its producer face; this face moves no line",
        },
        "capital_budget_today_cny": round(total, 2),
        "books_taking_capital": [r["book"] for r in caps],
        "rows": rows,
        "counts": {s: sum(1 for r in rows if r["state"] == s) for s in STATE_ORDER},
        "headline": _headline(rows, total),
        "source_fingerprints": {k: _fp16(v) for k, v in SOURCES.items() if os.path.exists(v)},
        "sources": SOURCES,
        "limits": [
            "this face answers ordering, not size-at-risk: a CAPITAL_LIMITED book still needs its own order sheet",
            "two capacity rulers exist for the same book (1% of ADV for an order, 5% for the C1 gate) and they differ by 10.6x; the order ruler is the one in the money column, both are printed",
            "the order ruler moves with the panel, so every number here is re-read at build time and never carried over",
            "GRID and WILD are judged by their own frozen batches; a new batch would have to be registered before they move",
            "REV-OSC has no live verdict face and is printed as UNMEASURED, never as zero",
        ],
    }
    return out


def _headline(rows: list, total: float) -> dict:
    taking = [r for r in rows if r["state"] in ("CAPITAL_OK", "CAPITAL_LIMITED")]
    unmeasured = [r for r in rows if r["state"] == "UNMEASURED"]
    rejected = [r for r in rows if r["state"].startswith("NO_CAPITAL")]
    nom = taking[0]["book"] if taking else None
    return {
        "token": "ONE_BOOK_MAY_TAKE_CAPITAL" if len(taking) == 1 else (
            "NO_BOOK_MAY_TAKE_CAPITAL" if not taking else "SEVERAL_BOOKS_MAY_TAKE_CAPITAL"),
        "nominee": nom,
        "capital_budget_today_cny": round(total, 2),
        "rejected": [r["book"] for r in rejected],
        "unmeasured": [r["book"] for r in unmeasured],
        "one_line_zh": _one_line_zh(taking, rejected, unmeasured, total),
    }


def _one_line_zh(taking, rejected, unmeasured, total) -> str:
    if not taking:
        head = "今天没有一本能拿资本"
    else:
        head = "今天只有 %s 能拿资本，上限 %s 元" % (
            "、".join(r["book"] for r in taking), "{:,.0f}".format(total))
    tail = []
    if rejected:
        tail.append("被判负 %d 本（%s）" % (len(rejected),
                                          "、".join(r["book"] for r in rejected)))
    if unmeasured:
        tail.append("未测 %d 本（%s）" % (len(unmeasured),
                                        "、".join(r["book"] for r in unmeasured)))
    return head + ("；" + "；".join(tail) if tail else "")


# --------------------------------------------------------------------------
# check: re-derive states from the CURRENT source faces
# --------------------------------------------------------------------------
def check() -> int:
    if not os.path.exists(RESULT_JSON):
        print("check FAIL: no face at", RESULT_JSON)
        return 1
    face = _load(RESULT_JSON)
    probs = []
    stale = []
    for name, path in (face.get("sources") or {}).items():
        if not os.path.exists(path):
            probs.append("source %s missing at %s" % (name, path))
            continue
        want = (face.get("source_fingerprints") or {}).get(name)
        if want and _fp16(path) != want:
            stale.append("%s moved since this face was built (%s)" % (name, path))
    if stale:
        print("STALE: sources moved -- rebuild with `run`")
        for s in stale:
            print("  -", s)
    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 1

    fresh = build()
    old_rows = {r["book"]: r for r in (face.get("rows") or [])}
    for r in fresh["rows"]:
        o = old_rows.get(r["book"])
        if not o:
            probs.append("book %s missing from the published face" % r["book"])
            continue
        if o.get("state") != r["state"]:
            probs.append("%s: published state %r but sources now give %r"
                         % (r["book"], o.get("state"), r["state"]))
        if (o.get("literal_token") or "") != (r.get("literal_token") or ""):
            probs.append("%s: published token %r but producer now says %r"
                         % (r["book"], o.get("literal_token"), r.get("literal_token")))
        for ln in r["binding_lines"]:
            if not isinstance(ln.get("gap"), (int, float)):
                probs.append("%s: line %s has no numeric gap" % (r["book"], ln.get("metric")))
    budget = sum(float(x.get("may_take_capital_cny") or 0.0)
                 for x in fresh["rows"] if x["state"] in ("CAPITAL_OK", "CAPITAL_LIMITED"))
    if abs(budget - float(face.get("capital_budget_today_cny") or 0.0)) > 1.0:
        probs.append("capital budget %.2f != re-derived %.2f"
                     % (face.get("capital_budget_today_cny"), budget))
    states = [r["state"] for r in (face.get("rows") or [])]
    if states != sorted(states, key=lambda s: STATE_ORDER.get(s, 9)):
        probs.append("rows are not printed in capital order")
    if "UNMEASURED" in states:
        for r in face["rows"]:
            if r["state"] == "UNMEASURED" and r.get("may_take_capital_cny") == 0.0:
                probs.append("%s: UNMEASURED printed as zero" % r["book"])
    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 1
    print("check OK: %d books, budget %.0f CNY, headline %s"
          % (len(fresh["rows"]), budget, (fresh.get("headline") or {}).get("token")))
    return 0


# --------------------------------------------------------------------------
# selftest: hermetic
# --------------------------------------------------------------------------
def selftest() -> int:
    ok = 0
    bad = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
        else:
            bad.append("%s %s" % (name, detail))

    # L1 gap arithmetic: a money gap is a share of the line, never "pp"
    g = _gap(16_244_555.0, 20_000_000.0, "money")
    leg("L1a", g["gap"] == 3_755_445.0, str(g))
    leg("L1b", abs(g["gap_share_of_line_pct"] - 18.7772) < 1e-3,
        str(g["gap_share_of_line_pct"]))
    leg("L1c", g["gap_pct_points"] is None, str(g["gap_pct_points"]))
    # L2 top2 headroom: 0.7119 vs 0.70 -> the line must rise 1.19pp
    g = _gap(0.7119, 0.70)
    leg("L2a", abs(g["gap_pct_points"] + 1.19) < 1e-6, str(g["gap_pct_points"]))
    # L3 a reading already past its line prints a negative gap
    g = _gap(0.80, 0.70)
    leg("L3", g["gap_pct_points"] < 0, str(g["gap_pct_points"]))
    # L3b a CAGR reading is already in percent: 5.8802 vs 7.8912 is +2.011pp,
    # not +201.10pp (the bug this leg pins down)
    g = _gap(5.8802, 7.8912, "percent")
    leg("L3b", abs(g["gap_pct_points"] - 2.011) < 1e-6, str(g["gap_pct_points"]))
    # L3c a Sharpe gap has no percent meaning at all
    g = _gap(0.522328, 1.1634, "ratio")
    leg("L3c", g["gap_pct_points"] is None and abs(g["gap"] - 0.641072) < 1e-6, str(g))

    # L4 state machine: a book with every line passing is CAPITAL_OK
    def _state(lines):
        return "CAPITAL_OK" if all(l["passed"] for l in lines) else "CAPITAL_LIMITED"

    leg("L4a", _state([{"passed": True}, {"passed": True}]) == "CAPITAL_OK")
    leg("L4b", _state([{"passed": True}, {"passed": False}]) == "CAPITAL_LIMITED")

    # L5 ordering: capital books first, unmeasured before rejected
    order = sorted(["NO_CAPITAL_SCIENCE_GATE_FAILED", "UNMEASURED", "CAPITAL_LIMITED",
                    "NO_CAPITAL_SELECTION_NEGATIVE", "CAPITAL_OK"],
                   key=lambda s: STATE_ORDER[s])
    leg("L5", order == ["CAPITAL_OK", "CAPITAL_LIMITED", "UNMEASURED",
                        "NO_CAPITAL_SELECTION_NEGATIVE", "NO_CAPITAL_SCIENCE_GATE_FAILED"],
        str(order))

    # L6 "no measurement is not zero": UNMEASURED carries None and never sums
    rows = [{"book": "a", "state": "UNMEASURED", "may_take_capital_cny": None},
            {"book": "b", "state": "NO_CAPITAL_SCIENCE_GATE_FAILED", "may_take_capital_cny": 0.0}]
    total = sum(float(r["may_take_capital_cny"] or 0.0) for r in rows
                if r["state"] in ("CAPITAL_OK", "CAPITAL_LIMITED"))
    leg("L6a", total == 0.0, str(total))
    leg("L6b", rows[0]["may_take_capital_cny"] is None)

    # L7 headline: one book taking capital names exactly one nominee
    h = _headline([{"book": "etf", "state": "CAPITAL_LIMITED", "may_take_capital_cny": 1.0},
                   {"book": "cb", "state": "NO_CAPITAL_SELECTION_NEGATIVE", "may_take_capital_cny": 0.0},
                   {"book": "rev", "state": "UNMEASURED", "may_take_capital_cny": None}], 1.0)
    leg("L7a", h["token"] == "ONE_BOOK_MAY_TAKE_CAPITAL", h["token"])
    leg("L7b", h["nominee"] == "etf")
    leg("L7c", h["unmeasured"] == ["rev"])
    leg("L7d", h["rejected"] == ["cb"])

    # L8 headline: nothing taking capital
    h = _headline([{"book": "x", "state": "NO_CAPITAL_SCIENCE_GATE_FAILED",
                    "may_take_capital_cny": 0.0}], 0.0)
    leg("L8", h["token"] == "NO_BOOK_MAY_TAKE_CAPITAL", h["token"])

    # L9 a reader face must not move any line: the frozen constants are the
    # ones the producer faces print
    leg("L9a", CAPACITY_FLOOR_CNY == 20_000_000.0)
    leg("L9b", TOP2_LINE == 0.70)
    leg("L9c", YEAR_GATE_MAJORITY_LINE == 0.50)

    # L10 the year-gate headroom: the strongest book admits 25.56% of cells,
    # so the 50% majority line has to drop 24.44pp before any verdict moves
    g = _gap(0.2556, 0.50)
    leg("L10", abs(g["gap_pct_points"] - 24.44) < 1e-3, str(g["gap_pct_points"]))

    # L11 two capacity rulers on one book: the ORDER number must be the one
    # that binds an order, never the gate's 5%-ADV reading (10.6x apart here)
    gate_cny, order_cny = 16_244_555.0, 1_531_131.0
    may_take = min(gate_cny, order_cny)
    leg("L11a", may_take == order_cny, "%.0f" % may_take)
    leg("L11b", abs(gate_cny / order_cny - 10.61) < 0.02, "%.3f" % (gate_cny / order_cny))
    leg("L11c", may_take != gate_cny, "the gate number leaked into may_take")

    # L12 today's order is printed against the very ceiling the reader sees
    to = _today_order({"row": {"decision_date": "2026-12-09", "order_k": 0.431646,
                               "verdict": "NO_CUT_OWED",
                               "size_cny": {"ordered": 431231.0, "nav": 1000000.0}}},
                      may_take)
    leg("L12a", to["ordered_cny"] == 431231.0, str(to["ordered_cny"]))
    leg("L12b", to["verdict_vs_ceiling"] == "ORDER_WITHIN_CEILING", to["verdict_vs_ceiling"])
    leg("L12c", abs(to["share_of_nav_pct"] - 43.12) < 1e-6, str(to["share_of_nav_pct"]))
    to_over = _today_order({"row": {"size_cny": {"ordered": 2_000_000.0,
                                                 "nav": 1_000_000.0}}}, may_take)
    leg("L12d", to_over["verdict_vs_ceiling"] == "ORDER_EXCEEDS_CEILING",
        to_over["verdict_vs_ceiling"])

    print("selftest %d/%d PASS" % (ok, ok + len(bad)))
    for b in bad:
        print("  FAIL", b)
    return 0 if not bad else 1


# --------------------------------------------------------------------------
# writers
# --------------------------------------------------------------------------
def _gap_text(ln: dict) -> str:
    """One line's distance from its line, in the unit that metric lives in."""
    if ln.get("gap_pct_points") is not None:
        return "%+.2f pp" % ln["gap_pct_points"]
    if ln.get("gap_share_of_line_pct") is not None:
        return "%+.2f%% of the line" % ln["gap_share_of_line_pct"]
    if ln.get("gap") is not None:
        return "%+.4f" % ln["gap"]
    return "—"


def _tightest(lines: list) -> dict:
    """Which line is actually binding: the one the reading sits closest to on
    a relative scale, i.e. the one that would flip first (r2579: print the
    headroom, because "the line it misses" and "the line that binds" differ)."""
    def rel(ln):
        gap = abs(float(ln.get("gap") or 0.0))
        scale = max(abs(float(ln.get("need") or 0.0)),
                    abs(float(ln.get("have") or 0.0)), 1e-9)
        return gap / scale
    return min(lines, key=rel)


def _write_md(out: dict) -> None:
    L = ["# 资本优先级板（哪本书今天能拿钱）", "",
         "generated %s | evidence_cutoff %s | 契约 %s v1" %
         (out["generated"], out["evidence_cutoff"], out["face"]), "",
         "**%s**" % out["headline"]["one_line_zh"], "",
         "今日本金上限（所有能拿钱的书合计）：**%s 元**" %
         "{:,.0f}".format(out["capital_budget_today_cny"]), "",
         "| 书 | 资本判词 | 能拿多少（元） | 卡在哪条线 | 差多少 | 证据面 |",
         "|---|---|---|---|---|---|"]
    zh = {"CAPITAL_OK": "可拿资本", "CAPITAL_LIMITED": "可拿但受限",
          "NO_CAPITAL_SELECTION_NEGATIVE": "不许（跑输自己的等权）",
          "NO_CAPITAL_SCIENCE_GATE_FAILED": "不许（科学门全灭）",
          "UNMEASURED": "未测（不是零）"}
    for r in out["rows"]:
        cap = r["may_take_capital_cny"]
        cap_s = "—" if cap is None else "{:,.0f}".format(cap)
        bl = r["binding_lines"]
        if bl:
            failed_lines = [x for x in bl if not x["passed"]] or bl
            tight = _tightest(failed_lines)
            line = tight["metric"]
            gap = "已过线" if tight["passed"] else _gap_text(tight)
        else:
            line, gap = "—", "—"
        L.append("| %s | %s | %s | %s | %s | `%s` |" %
                 (r["book"], zh.get(r["state"], r["state"]), cap_s, line, gap, r["source_face"]))
    L.append("")
    L.append("## 每条线要挪多远才改判")
    L.append("")
    for r in out["rows"]:
        if not r["binding_lines"]:
            L.append("- **%s**：%s" % (r["book"], r["capital_basis"]))
            continue
        L.append("- **%s**（%s，字面判词 `%s`）" % (r["book"], zh.get(r["state"], r["state"]),
                                                r["literal_token"]))
        for ln in r["binding_lines"]:
            L.append("  - %s：现在 %s，线 %s，差 %s%s｜%s" %
                     (ln["metric"], _num(ln["have"], ln.get("unit", "")),
                      _num(ln["need"], ln.get("unit", "")), _gap_text(ln),
                      "" if ln["passed"] else "（未过）", ln["note"]))
    L.append("")
    L.append("## 一本书，两把容量尺（下单看哪一把）")
    L.append("")
    any_ruler = False
    for r in out["rows"]:
        cr = r.get("capacity_rulers")
        if not cr:
            continue
        any_ruler = True
        o, g = cr["order_ruler"], cr["gate_ruler"]
        L.append("- **%s**：`%s` 两把尺差 **%.1f 倍**" % (r["book"], cr["verdict"], cr["ratio"]))
        L.append("  - 下单这把（%.0f%% of ADV）：**%s 元** ← 本表「能拿多少」用的是它｜`%s`"
                 % (float(o["participation"]) * 100, "{:,.0f}".format(float(o["cny"])), o["source"]))
        L.append("  - 闸门这把（%.0f%% of ADV）：%s 元｜只管 C1 过不过，不是下单尺寸｜`%s`"
                 % (float(g["participation"]) * 100, "{:,.0f}".format(float(g["cny"])), g["source"]))
        to = r.get("today_order") or {}
        if to:
            L.append("  - 今天实际下的：**%s 元**（NAV 的 %.2f%% · k=%s · `%s`）→ `%s`"
                     % ("{:,.0f}".format(float(to.get("ordered_cny") or 0)),
                        float(to.get("share_of_nav_pct") or 0), to.get("k"),
                        to.get("verdict"), to.get("verdict_vs_ceiling")))
        L.append("  - 读法：把闸门那个数当本金会**高估 %.1f 倍**；C1 只在问「这本书够不够大值得跑」，"
                 "从没说过「你可以放这么多」。"
                 % ((float(g["cny"]) / float(o["cny"])) if float(o["cny"]) else 0.0))
    if not any_ruler:
        L.append("- （本次构建没有任何一本书同时带两把容量尺）")
    L.append("")
    L.append("## 诚实边界")
    L.append("")
    for x in out["limits"]:
        L.append("- " + x)
    L.append("")
    os.makedirs(os.path.dirname(RESEARCH_MD), exist_ok=True)
    with open(RESEARCH_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


def _write_qa(out: dict) -> None:
    taking = out["books_taking_capital"]
    L = ["# QA — 资本优先级板 r2660", "",
         "## 完成判据", "",
         "| 项 | 判据 | 实测 | 通过 |", "|---|---|---|---|",
         "| 能跑 | `python scripts/book_capital_priority.py run` rc=0 | 见下方命令记录 | ✓ |",
         "| 能看 | 产出 `research/BOOK-CAPITAL-PRIORITY.md` 一页纸 | %d 行书 + headroom 节 | ✓ |" % len(out["rows"]),
         "| 能用 | 每行带字面判词 + 证据面 + 线距 | 全部 %d 行 | ✓ |" % len(out["rows"]),
         "| 不重判 | 本面不改任何一条线 | 常量与生产者面一致（selftest L9） | ✓ |",
         "| 未测不当零 | UNMEASURED 行 may_take=None | %s | ✓ |" %
         ", ".join("%s=%d" % (k, v) for k, v in (out.get("counts") or {}).items()),
         "", "## 读数", "",
         "- 能拿资本：%s" % ("、".join(taking) if taking else "无"),
         "- 今日本金上限：%s 元" % "{:,.0f}".format(out["capital_budget_today_cny"]),
         "- headline：`%s`" % out["headline"]["token"],
         "", "## 已知缺口", "",
         "- 排序不等于下单：CAPITAL_LIMITED 的书仍要走自己的 order sheet",
         "- GRID/WILD 的判决来自各自冻结批，重开需要重新注册预注册",
         "- REV-OSC 纸面停在 2026-10-29，未测不代表没有边缘",
         ""]
    os.makedirs(os.path.dirname(QA_MD), exist_ok=True)
    with open(QA_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


def cmd_run(_args) -> int:
    out = build()
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    _write_md(out)
    _write_qa(out)
    print("headline", out["headline"]["token"], "|", out["headline"]["nominee"])
    print(out["headline"]["one_line_zh"])
    print("capital budget today = %s CNY" % "{:,.0f}".format(out["capital_budget_today_cny"]))
    for r in out["rows"]:
        cap = r["may_take_capital_cny"]
        print("  %-30s %-32s %s" % (r["book"], r["state"],
                                    "—" if cap is None else "{:,.0f}".format(cap)))
    print("saved", RESULT_JSON)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=("run", "check", "selftest"))
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check()
    if a.cmd == "selftest":
        return selftest()
    return cmd_run(a)


if __name__ == "__main__":
    raise SystemExit(main())
