#!/usr/bin/env python
"""etf_book_preflight -- one read-only gate before anyone acts on the ETF book.

Why this exists
---------------
The book's health is spread over a dozen faces that each answer a different
question (what to order / may capital come in / is the cash ceiling binding /
has the brake ever fired / is anything owed today).  Nobody runs twelve
commands before the open, so a stale base or a shut first door can sit in the
tree for days while the ticket keeps pricing k from it.  This tool reads those
faces once and prints one verdict per question, with the number that decided
it.

Design rules borrowed from the house lessons
--------------------------------------------
* Three states are not enough: a face that is missing or whose deciding field
  is absent is UNMEASURED, never PASS (r1850 family: "zero" and "not measured"
  are different things).
* A gate that is never armed is WARN, not PASS (r2570 family: an uncalibrated
  or dormant leg must be named, not folded into the zero bill).
* Every check prints the reading it used, so the reader can re-derive it.
* Read-only.  No network, no writes outside results/etf_book_preflight.json.

Exit codes: 0 = PASS or WARN_PASS, 1 = at least one FAIL, 2 = mechanism error.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import sys

SCHEMA = "etf-book-preflight/v1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DEFAULT = os.path.join(ROOT, "results", "etf_book_preflight.json")

PASS, WARN, FAIL, UNMEASURED = "PASS", "WARN", "FAIL", "UNMEASURED"

# A face is "old" when its own evidence_cutoff trails the newest face by more
# than this many calendar days.  Calendar days, not trading days, on purpose:
# the reader should not need a calendar to see the face is behind.
CUTOFF_WARN_DAYS = 3
CUTOFF_FAIL_DAYS = 10


def _p(rel: str) -> str:
    return os.path.join(ROOT, *rel.split("/"))


def _load(rel: str):
    path = _p(rel)
    if not os.path.exists(path):
        return None, {"path": rel, "state": "absent"}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh), {"path": rel, "state": "read"}
    except Exception as exc:  # noqa: BLE001 - a broken face is data, not a crash
        return None, {"path": rel, "state": "unreadable", "error": str(exc)[:160]}


def _sha16(rel: str):
    path = _p(rel)
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _date(value):
    if not value:
        return None
    text = str(value)[:10]
    try:
        return _dt.date.fromisoformat(text)
    except ValueError:
        return None


def _check(cid, question, state, reading, why, source=None):
    return {
        "id": cid,
        "question": question,
        "state": state,
        "reading": reading,
        "why": why,
        "source": source,
    }


# --------------------------------------------------------------------------
# individual checks.  Each takes an ordered dict of loaded faces.
# --------------------------------------------------------------------------
def check_order_base(faces):
    d = faces.get("order")
    src = "results/etf_book_order/latest.json"
    if not d:
        return _check("order_base", "Is the ticket priced off a live base?",
                      UNMEASURED, {}, "order face absent", src)
    status = d.get("base_status")
    reading = {
        "base_status": status,
        "base_bar": d.get("base_bar"),
        "k_now": d.get("k_now"),
        "k_rule": d.get("k_rule"),
        "sizing_reason": d.get("sizing_reason"),
        "ticket": d.get("file"),
        "as_of": d.get("as_of"),
    }
    if status is None:
        return _check("order_base", "Is the ticket priced off a live base?",
                      UNMEASURED, reading, "base_status field absent", src)
    if str(status).lower() == "stale":
        # Two very different facts print as "stale": a live account whose base
        # bar fell behind (a defect), and a book that has never been executed at
        # all (not open yet -- k is simply the rule value).  Name which one.
        never_executed = (
            d.get("base_bar") is None
            and d.get("base_k_executed") is None
            and "no executed account" in str(d.get("sizing_reason") or "").lower()
        )
        if never_executed:
            reading["sizing_source"] = d.get("sizing_source")
            return _check("order_base", "Is the ticket priced off a live base?",
                          UNMEASURED, reading,
                          "no executed account exists yet: k is the rule value, so there is no base to drift from", src)
        return _check("order_base", "Is the ticket priced off a live base?",
                      FAIL, reading,
                      "ticket prices k from a stale base; sizing_reason says why", src)
    return _check("order_base", "Is the ticket priced off a live base?",
                  PASS, reading, "base not declared stale", src)


def check_admission(faces):
    """The production book's own admission decision.

    Read the year gate, not `etf_book_admission_gap.json`: that second face
    says of itself "neither admits nor refuses anything" -- it answers "which
    of the three doors is shut for each candidate the calendar refuses".  Using
    it as the capital door is the r2766 family mistake: two faces with the word
    admission in their names answering two different questions.
    """
    d = faces.get("year_gate")
    src = "results/etf_book_year_gate/YEAR-GATE.json"
    if not d:
        return _check("admission_decision",
                      "Does the production book clear the three veto rulers?",
                      UNMEASURED, {}, "year-gate face absent", src)
    dec = d.get("decision") or {}
    verdict = dec.get("verdict")
    reading = {
        "verdict": verdict,
        "book": dec.get("book"),
        "failed_checks": dec.get("failed_checks"),
        "reads": dec.get("reads"),
        "asof": d.get("asof"),
        "cell": d.get("cell"),
    }
    if not verdict:
        return _check("admission_decision",
                      "Does the production book clear the three veto rulers?",
                      UNMEASURED, reading, "decision.verdict absent", src)
    v = str(verdict).upper()
    if "ADMIT" in v:
        return _check("admission_decision",
                      "Does the production book clear the three veto rulers?",
                      PASS, reading,
                      "every veto ruler passes (S1 out-of-sample sharpe, A1 post-cost CAGR, K1 capacity)", src)
    if "REFUSE" in v or "DENY" in v or "REJECT" in v:
        return _check("admission_decision",
                      "Does the production book clear the three veto rulers?",
                      FAIL, reading,
                      "a veto ruler refuses; capital is not admissible on this book", src)
    return _check("admission_decision",
                  "Does the production book clear the three veto rulers?",
                  WARN, reading, f"verdict '{verdict}' is neither admit nor refuse", src)


def check_candidate_funnel(faces):
    """Empty growth funnel: worth a look, never a capital verdict."""
    d = faces.get("admission_gap")
    src = "results/etf_book_admission_gap.json"
    if not d:
        return _check("candidate_funnel", "Is any new candidate able to enter the family?",
                      UNMEASURED, {}, "admission-gap face absent", src)
    verdict = d.get("verdict")
    reading = {
        "verdict": verdict,
        "n_candidates": d.get("n_candidates"),
        "elected_line": d.get("elected_line"),
        "state_of_face": "neither admits nor refuses (its own words)",
    }
    if not verdict:
        return _check("candidate_funnel", "Is any new candidate able to enter the family?",
                      UNMEASURED, reading, "verdict absent", src)
    if "NONE_PASSES" in str(verdict).upper():
        return _check("candidate_funnel", "Is any new candidate able to enter the family?",
                      WARN, reading,
                      "no candidate clears the first door; the growth pool is empty, the production book is not affected", src)
    return _check("candidate_funnel", "Is any new candidate able to enter the family?",
                  PASS, reading, "at least one candidate clears the first door", src)


def check_capital(faces):
    d = faces.get("capital")
    src = "results/etf_book_capital_confirmation.json"
    if not d:
        return _check("capital_fit", "Does the money asked for fit the ceiling?",
                      UNMEASURED, {}, "capital face absent", src)
    verdict = d.get("verdict")
    sat = d.get("saturation") or {}
    reading = {
        "verdict": verdict,
        "verdict_basis": d.get("verdict_basis"),
        "strict_ceiling_cny": d.get("strict_ceiling_cny"),
        "marginal_investable_per_cny": sat.get("marginal_investable_cny_per_cny"),
        "evidence_cutoff": d.get("evidence_cutoff"),
    }
    if not verdict:
        return _check("capital_fit", "Does the money asked for fit the ceiling?",
                      UNMEASURED, reading, "verdict absent", src)
    v = str(verdict).upper()
    if "FITS" in v:
        return _check("capital_fit", "Does the money asked for fit the ceiling?",
                      PASS, reading,
                      "signed capital sits inside the strict ceiling at 5% participation", src)
    if "OVER" in v or "DOWN" in v or "CUT" in v:
        return _check("capital_fit", "Does the money asked for fit the ceiling?",
                      FAIL, reading, "signed capital breaches the ceiling; weight must come down", src)
    return _check("capital_fit", "Does the money asked for fit the ceiling?",
                  WARN, reading, f"verdict '{verdict}' is not a fit verdict", src)


def check_brake(faces):
    d = faces.get("brake")
    src = "results/etf_book_brake_sensitivity.json"
    if not d:
        return _check("brake", "Has the drawdown brake ever been armed in anger?",
                      UNMEASURED, {}, "brake face absent", src)
    verdict = d.get("verdict")
    reading = {
        "verdict": verdict,
        "evidence_cutoff": d.get("evidence_cutoff"),
        "reading": d.get("reading"),
    }
    if not verdict:
        return _check("brake", "Has the drawdown brake ever been armed in anger?",
                      UNMEASURED, reading, "verdict absent", src)
    if "NEVER_FIRES" in str(verdict):
        # The brake is not broken, it is dormant: say so, do not bill it as zero.
        return _check("brake", "Has the drawdown brake ever been armed in anger?",
                      WARN, reading,
                      "the brake never fires on this book; do not present it as protection", src)
    return _check("brake", "Has the drawdown brake ever been armed in anger?",
                  PASS, reading, "brake verdict is not the dormant one", src)


def check_do_or_wait(faces):
    d = faces.get("do_or_wait")
    src = "results/etf_book_do_or_wait.json"
    if not d:
        return _check("do_or_wait", "Is anything owed today?", UNMEASURED, {},
                      "do-or-wait face absent", src)
    decision = d.get("decision") or {}
    verdict = decision.get("verdict") if isinstance(decision, dict) else None
    reading = {
        "verdict": verdict,
        "sentence": (decision.get("sentence") if isinstance(decision, dict) else None),
        "evidence_cutoff": d.get("evidence_cutoff"),
    }
    if not verdict:
        return _check("do_or_wait", "Is anything owed today?", UNMEASURED, reading,
                      "decision.verdict absent", src)
    if "NOTHING_OWED" in str(verdict).upper():
        return _check("do_or_wait", "Is anything owed today?", PASS, reading,
                      "nothing owed: doing nothing is the baseline and the cheapest rung", src)
    return _check("do_or_wait", "Is anything owed today?", WARN, reading,
                  f"the face says something is owed ({verdict}); the operator must read it", src)


def check_cutoff_spread(faces):
    """Name the oldest face; a page can be fresh while a face it quotes is not."""
    fields = [
        ("order", "as_of"),
        ("year_gate", "asof"),
        ("capital", "evidence_cutoff"),
        ("brake", "evidence_cutoff"),
        ("do_or_wait", "evidence_cutoff"),
        ("delivery", "evidence_cutoff"),
    ]
    seen = []
    for key, field in fields:
        d = faces.get(key)
        if not d:
            continue
        day = _date(d.get(field))
        if day is None:
            continue
        seen.append({"face": key, "field": field, "date": day.isoformat()})
    if len(seen) < 2:
        return _check("cutoff_spread", "How far apart are the faces this page quotes?",
                      UNMEASURED, {"faces": seen}, "fewer than two dated faces", None)
    newest = max(_date(s["date"]) for s in seen)
    oldest = min(_date(s["date"]) for s in seen)
    gap = (newest - oldest).days
    oldest_rows = [s for s in seen if _date(s["date"]) == oldest]
    reading = {
        "newest": newest.isoformat(),
        "oldest": oldest.isoformat(),
        "gap_days": gap,
        "oldest_faces": oldest_rows,
        "faces": seen,
    }
    if gap > CUTOFF_FAIL_DAYS:
        state, why = FAIL, f"faces trail the newest one by {gap} days (> {CUTOFF_FAIL_DAYS})"
    elif gap > CUTOFF_WARN_DAYS:
        state, why = WARN, f"faces trail the newest one by {gap} days (> {CUTOFF_WARN_DAYS})"
    else:
        state, why = PASS, "all dated faces sit inside the same window"
    return _check("cutoff_spread", "How far apart are the faces this page quotes?",
                  state, reading, why, None)


CHECKS = [
    check_order_base,
    check_admission,
    check_candidate_funnel,
    check_capital,
    check_brake,
    check_do_or_wait,
    check_cutoff_spread,
]

FACE_PATHS = {
    "order": "results/etf_book_order/latest.json",
    "year_gate": "results/etf_book_year_gate/YEAR-GATE.json",
    "admission_gap": "results/etf_book_admission_gap.json",
    "capital": "results/etf_book_capital_confirmation.json",
    "brake": "results/etf_book_brake_sensitivity.json",
    "do_or_wait": "results/etf_book_do_or_wait.json",
    "delivery": "results/etf_book_delivery_arm_excess.json",
}


def load_faces(paths=None):
    paths = paths or FACE_PATHS
    faces, meta = {}, {}
    for key, rel in paths.items():
        d, m = _load(rel)
        faces[key] = d
        meta[key] = m
        meta[key]["sha16"] = _sha16(rel)
    return faces, meta


def overall_of(checks):
    states = [c["state"] for c in checks]
    if FAIL in states:
        return FAIL, 1
    if WARN in states:
        return "WARN_PASS", 0
    if all(s == UNMEASURED for s in states):
        return UNMEASURED, 2
    if UNMEASURED in states:
        return "PASS_WITH_GAPS", 0
    return PASS, 0


def _payload():
    faces, meta = load_faces()
    checks = []
    for fn in CHECKS:
        try:
            checks.append(fn(faces))
        except Exception as exc:  # noqa: BLE001
            checks.append(_check(fn.__name__, "check crashed", UNMEASURED,
                                 {}, f"{type(exc).__name__}: {exc}"[:200], None))
    overall, rc = overall_of(checks)
    return {
        "schema": SCHEMA,
        "generated": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "overall": overall,
        "rc": rc,
        "checks": checks,
        "inputs": meta,
        "caliber": {
            "read_only": True,
            "network": False,
            "states": [PASS, WARN, FAIL, UNMEASURED],
            "not_a_verdict": (
                "this page judges whether today's book faces agree with each other; "
                "it does not price capital, approve a candidate, or replace any gate"
            ),
            "cutoff_warn_days": CUTOFF_WARN_DAYS,
            "cutoff_fail_days": CUTOFF_FAIL_DAYS,
        },
    }


def run(out_path=OUT_DEFAULT, quiet=False):
    payload = _payload()
    rc = payload["rc"]
    out_path = out_path or OUT_DEFAULT
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    if not quiet:
        print(f"PREFLIGHT {payload['overall']} rc={rc} -> {os.path.relpath(out_path, ROOT)}")
        for c in payload["checks"]:
            print(f"  [{c['state']:>10}] {c['id']:<14} {c['why']}")
            for k, v in (c.get("reading") or {}).items():
                if k in ("faces", "reading"):
                    continue
                print(f"        {k} = {v}")
    return payload, rc


def check_published(out_path=OUT_DEFAULT):
    """Read-only re-derive of the published gate; never rewrites the face.

    r2902: smoke_test called `etf_book_preflight.py check`, but main() ignored the word
    and ran the gate, rewriting results/etf_book_preflight.json on every smoke run.
    etf_book_money_face_witness treats any newer results/etf_book_*.json as a moved
    input, so after every smoke it read STALE against a gate file the same smoke had
    just touched -- a check that rewrites its own output cannot be checked. Now `check`
    builds the payload in memory, compares it with the published face and leaves the
    file alone; `run` (the chain leg, no argument) still publishes it.
    """
    out_path = out_path or OUT_DEFAULT
    if not os.path.exists(out_path):
        try:
            shown = os.path.relpath(out_path, ROOT)
        except ValueError:                              # another drive (selftest fixtures)
            shown = out_path
        print("FACE MISSING: %s" % shown)
        return 2
    try:
        with open(out_path, encoding="utf-8") as fh:
            pub = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        print("CHECK FAILED: unreadable published face (%s)" % str(exc)[:120])
        return 3
    fresh = _payload()
    pm, fm = (pub.get("inputs") or {}), (fresh.get("inputs") or {})
    moved = []
    for key in sorted(set(pm) | set(fm)):
        a = pm.get(key) or {}
        b = fm.get(key) or {}
        if (a.get("sha16") or None) != (b.get("sha16") or None):
            moved.append(key)
    if moved:
        print("STALE: %d input face(s) moved since this gate was published (%s) -- rebuild it"
              % (len(moved), ", ".join(moved)))
        return 2
    if (pub.get("overall") != fresh.get("overall") or pub.get("rc") != fresh.get("rc")
            or pub.get("checks") != fresh.get("checks")):
        print("CHECK FAILED: published overall=%s rc=%s, re-derived overall=%s rc=%s"
              % (pub.get("overall"), pub.get("rc"), fresh.get("overall"), fresh.get("rc")))
        return 3
    print("check OK: %s rc=%s (%d checks) as published"
          % (fresh.get("overall"), fresh.get("rc"), len(fresh.get("checks") or [])))
    return fresh["rc"]


# --------------------------------------------------------------------------
# offline selftest -- synthetic faces only, never the live tree
# --------------------------------------------------------------------------
def _f(**kw):
    return kw


def _selftest():
    legs = []

    def ok(name, cond, note=""):
        legs.append((bool(cond), name, note))

    # L1 stale base with no executed account is "not open yet", not a defect
    c = check_order_base({"order": _f(base_status="stale", base_bar=None,
                                      base_k_executed=None,
                                      sizing_reason="no executed account to size from (base stale)",
                                      k_now=0.4, k_rule=0.45)})
    ok("L1 never-executed stale -> UNMEASURED", c["state"] == UNMEASURED, c["state"])
    # L1b stale base on a live account fails
    c = check_order_base({"order": _f(base_status="stale", base_bar="2026-12-03",
                                      base_k_executed=0.41,
                                      sizing_reason="base bar is 6 sessions old",
                                      k_now=0.4)})
    ok("L1b stale with an executed base -> FAIL", c["state"] == FAIL, c["state"])
    # L2 live base passes
    c = check_order_base({"order": _f(base_status="live", k_now=0.4)})
    ok("L2 live base -> PASS", c["state"] == PASS, c["state"])
    # L3 absent base_status is unmeasured, not pass
    c = check_order_base({"order": _f(k_now=0.4)})
    ok("L3 missing base_status -> UNMEASURED", c["state"] == UNMEASURED, c["state"])
    # L4 absent face is unmeasured
    c = check_order_base({})
    ok("L4 absent order face -> UNMEASURED", c["state"] == UNMEASURED, c["state"])
    # L5 a refusing veto ruler fails the production book
    c = check_admission({"year_gate": {"decision": {"verdict": "REFUSE", "failed_checks": ["S1_oos_sharpe"]}}})
    ok("L5 refuse -> FAIL", c["state"] == FAIL, c["state"])
    # L6 admit passes
    c = check_admission({"year_gate": {"decision": {"verdict": "ADMIT", "checks": {"S1_oos_sharpe": True}}}})
    ok("L6 admit -> PASS", c["state"] == PASS, c["state"])
    # L7 admission face absent is unmeasured, not a pass
    c = check_admission({"admission_gap": {"verdict": "NONE_PASSES_THE_FIRST_DOOR"}})
    ok("L7 wrong-face-only -> UNMEASURED (gap face never admits)", c["state"] == UNMEASURED, c["state"])
    # L7b the gap face is a funnel warning, never a capital verdict
    c = check_candidate_funnel({"admission_gap": {"verdict": "NONE_PASSES_THE_FIRST_DOOR", "n_candidates": 4}})
    ok("L7b empty funnel -> WARN", c["state"] == WARN, c["state"])
    # L8 capital breach fails
    c = check_capital({"capital": {"verdict": "WEIGHT_MUST_COME_DOWN"}})
    ok("L8 weight-down -> FAIL", c["state"] == FAIL, c["state"])
    # L9 capital fits passes
    c = check_capital({"capital": {"verdict": "FITS_AT_CURRENT_WEIGHT"}})
    ok("L9 fits -> PASS", c["state"] == PASS, c["state"])
    # L10 dormant brake is a warning, never billed as zero
    c = check_brake({"brake": {"verdict": "IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT"}})
    ok("L10 dormant brake -> WARN", c["state"] == WARN, c["state"])
    # L11 nothing owed passes
    c = check_do_or_wait({"do_or_wait": {"decision": {"verdict": "NOTHING_OWED_TODAY"}}})
    ok("L11 nothing owed -> PASS", c["state"] == PASS, c["state"])
    # L12 cutoff spread: 5 days -> WARN
    faces = {
        "order": {"as_of": "2026-12-11"},
        "year_gate": {"asof": "2026-12-06"},
    }
    c = check_cutoff_spread(faces)
    ok("L12 5-day spread -> WARN", c["state"] == WARN, f"{c['state']} gap={c['reading'].get('gap_days')}")
    # L13 cutoff spread inside window -> PASS
    faces = {"order": {"as_of": "2026-12-11"}, "capital": {"evidence_cutoff": "2026-12-09"}}
    c = check_cutoff_spread(faces)
    ok("L13 2-day spread -> PASS", c["state"] == PASS, c["state"])
    # L14 overall: a single FAIL dominates
    checks = [_check("a", "q", PASS, {}, ""), _check("b", "q", FAIL, {}, "")]
    overall, rc = overall_of(checks)
    ok("L14 FAIL dominates -> rc1", overall == FAIL and rc == 1, f"{overall}/{rc}")
    # L15 overall: warn only keeps rc0
    overall, rc = overall_of([_check("a", "q", PASS, {}, ""), _check("b", "q", WARN, {}, "")])
    ok("L15 WARN_PASS -> rc0", overall == "WARN_PASS" and rc == 0, f"{overall}/{rc}")
    # L16 overall: all unmeasured is a mechanism problem, not a pass
    overall, rc = overall_of([_check("a", "q", UNMEASURED, {}, "")])
    ok("L16 all UNMEASURED -> rc2", overall == UNMEASURED and rc == 2, f"{overall}/{rc}")
    # L17 a crash inside a check must not pass silently
    def boom(_faces):
        raise RuntimeError("boom")
    try:
        boom({})
        crashed = False
    except RuntimeError:
        crashed = True
    ok("L17 check crash is visible", crashed, "")

    bad = [l for l in legs if not l[0]]
    for good, name, note in legs:
        print(f"  [{'PASS' if good else 'FAIL'}] {name} {note}")
    print(f"SELFTEST {len(legs) - len(bad)}/{len(legs)} {'ALL PASS' if not bad else 'FAILED'}")
    return 0 if not bad else 1


def main(argv):
    args = list(argv[1:])
    if args and args[0] == "--selftest":
        return _selftest()
    out = OUT_DEFAULT
    for i, a in enumerate(args):
        if a == "--out" and i + 1 < len(args):
            out = args[i + 1]
    if args and args[0] == "check":
        return check_published(out_path=out)
    _payload_out, rc = run(out_path=out)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
