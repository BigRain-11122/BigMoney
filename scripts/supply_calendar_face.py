#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SUPPLY CALENDAR FACE -- is the empty pool "no topic", or "no topic survives
its own calendar"?

r1415/r1418/r1420 built a yearly gate that judges a candidate book by its
calendar-year shape, and a phase layer that lets the same gate answer "cannot
tell". Their readings left the supply floor red for a third reason, and that
reason was invisible in every supply face:

  pool        status=ready entries                    -> 0
  tickets     open unclaimed tickets                  -> 0
  queue       live drafts (need a prereg freeze)      -> 0
  backlog     cross-company rows                      -> not ours

So supply_candidate_face prints AGENDA_DEBT, whose reading says "generate a
topic". But this desk HAS candidates: the adopted ETF book, its un-overlaid
sibling, the floor arm, the smallcap and breadth books. They were judged, and
the judgement was a refusal -- `r1415`: CONDITIONAL on a partial year;
`r1418`: CONDITIONAL, top-2 share 71.08% against a 70% line; `r1420`: the
sibling cannot be judged at all across phases. "Nobody wrote a topic" and
"every topic we have fails its own calendar" need opposite responses (write a
new topic vs. wait for another year of evidence / re-cut the book), and they
were printing the same word -- the exact defect class r1199 fixed for the pool
and r98 fixed for unreadable files, one layer up.

THIS FACE ONLY READS PUBLISHED RECEIPTS. It computes no returns, re-prices
nothing, and imports no engines; every number it prints is copied from a
receipt that already exists and is re-derived in --check.

Verdict (frozen before any receipt was read):
  ADMITTED_CANDIDATE_EXISTS    at least one candidate reads ADMIT
  NO_CANDIDATE_PASSES_CALENDAR at least one candidate was judged and none
                               reads ADMIT (each carries its failing checks)
  NO_CANDIDATES                no receipt declares any candidate
  UNKNOWN                      declared receipts were unreadable and no
                               candidate could be read (unknown is not empty)

Only the literal word `ADMIT` is a pass. CONDITIONAL / REFUSE /
REFUSE_AS_CANDIDATE / UNADJUDICABLE_PHASE are all refusals here on purpose: a
candidate the gate will not admit cannot be offered to the supply floor as
"startable today".

  python scripts/supply_calendar_face.py run
  python scripts/supply_calendar_face.py --selftest
  python scripts/supply_calendar_face.py --check
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT_JSON = os.path.join(ROOT, "results", "supply_calendar.json")
OUT_MD = os.path.join(ROOT, "results", "supply_calendar.md")

PASS_WORD = "ADMIT"

# r1837: one string for the page and the check -- a page that says something and
# a gate that looks for something else is the same defect one layer up.
DISCARDED_ADMISSION_MARK = "被弃掉的那份读数里有 ADMIT"

# "the caller said nothing about the ruler" -- distinct from "the caller proved
# there is no elected ruler" (r1432 selftest leg: no_election must be reachable).
_AUTO = object()

# Declared receipts, in preference order. The phase-aware reading supersedes a
# single-phase one for the same book, so it is listed first and wins the merge.
RECEIPTS = (
    ("results/etf_book_phase_gate.json", "phase_gate"),
    ("results/etf_book_year_gate/YEAR-GATE.json", "year_gate"),
)


def elected_ruler():
    """The ruler the desk elected on fixtures (r1429), imported -- never retyped.

    r1431 adopted it as the calendar's refusal reason; this face therefore names
    the reason with the same ruler instead of with the one r1426 disqualified.
    Returns (name_or_None, error)."""
    try:
        from scripts import etf_book_admission_ruler_election as E
        return (E.elect() or {}).get("elected"), ""
    except Exception as exc:                      # noqa: BLE001 - reported, not swallowed
        return None, "election unreadable: %s" % exc


WINDOW_RECEIPT = "results/etf_book_window_sensitivity.json"

WINDOW_WORDS = {
    "does_not_heal": "a wider window does not heal it",
    "heals": "a wider window heals it",
    "heals_where_it_can_be_judged": "a wider window heals every start it can be judged at",
    "fails_where_it_can_be_judged": "a wider window changes nothing where it can be judged",
    "partly_heals": "a wider window heals some starts and not others",
    "undecidable": "even a wider window cannot be judged",
    "ruler_not_on_record": "the window receipt has no reading for this ruler",
}




def classify_windows(windows):
    """Word for 'does the refusal number move when the window start moves'.

    Derived from the per-start states only -- a caller cannot declare a verdict."""
    fail = sum(1 for w in windows if w.get("state") == "FAIL")
    und = sum(1 for w in windows if "UNADJUDICABLE" in str(w.get("state") or ""))
    ok = len(windows) - fail - und
    if not any(w.get("state") for w in windows):
        return "ruler_not_on_record"
    if fail == len(windows):
        return "does_not_heal"
    if ok == len(windows):
        return "heals"
    if ok and not fail:
        return "heals_where_it_can_be_judged"
    if fail and not ok:
        return "fails_where_it_can_be_judged"
    if ok and fail:
        return "partly_heals"
    return "undecidable"


def window_sentence(block):
    """The one line an operator reads next to the refusal. Pure given the block."""
    ws = block.get("windows") or []
    if not ws:
        return ""
    word = block.get("reading") or classify_windows(ws)
    medians = sorted({w.get("median") for w in ws if w.get("median") is not None})
    line = next((w.get("line") for w in ws if w.get("line") is not None), None)
    fail = sum(1 for w in ws if w.get("state") == "FAIL")
    und = sum(1 for w in ws if "UNADJUDICABLE" in str(w.get("state") or ""))
    ok = len(ws) - fail - und
    sentence = ("window: %s median %s vs line %s, %d fail/%d undecidable/%d pass "
                "over %d starts -> %s" % (
                    block.get("ruler"), "/".join(_fmt(m) for m in medians) or "?",
                    _fmt(line), fail, und, ok, len(ws),
                    WINDOW_WORDS.get(word, word)))
    dated = [w for w in ws if w.get("start")]
    widest = min(dated, key=lambda w: w["start"]) if dated else None
    if widest is not None and widest.get("cagr_pct") is not None:
        sentence += (" (widest start %s cagr %s%% maxdd %s%%; plain arm only, "
                     "exploratory -- decides nothing)" % (
                         widest["start"], _fmt(widest.get("cagr_pct")),
                         _fmt(widest.get("maxdd_pct"))))
    return sentence


def window_sensitivity(elected, root=ROOT, path=None):
    """Is the refusal number a property of the book, or of where the window starts?

    r1433 re-priced the published plain arm at five window starts through the
    frozen phase set; that receipt decides nothing (exploratory: no prereg, no
    verdict, no ledger), so this face carries it as a NOTE and never as a pass.
    The caliber is the one the desk ELECTED -- imported name, never retyped here;
    when the receipt has no reading for it the block says so instead of guessing.

    Returns (block_or_None, error)."""
    if not elected:
        # no elected ruler = nobody to nominate a caliber = no window sentence.
        # Printing one under a default name would be the "picked to pass" error
        # r1429 forbids, in the other direction.
        return None, "no elected ruler"
    p = path or os.path.join(root, WINDOW_RECEIPT)
    obj, err = _load(p)
    if obj is None:
        return None, err
    windows = []
    for w in obj.get("windows") or []:
        adj = (w.get("adjudication") or {}).get(elected) if elected else None
        if not isinstance(adj, dict):
            adj = {}
        windows.append({
            "start": w.get("start"),
            "years": w.get("median_years"),
            "state": adj.get("state"),
            "median": adj.get("median"),
            "spread": adj.get("spread"),
            "margin": adj.get("margin"),
            "line": adj.get("line"),
            "cagr_pct": w.get("median_cagr_pct"),
            "sharpe": w.get("median_sharpe"),
            "maxdd_pct": w.get("median_maxdd_pct"),
        })
    if not windows:
        return None, "no window rows"
    block = {
        "receipt": _rel(p, root),
        "evidence_cutoff": obj.get("evidence_cutoff"),
        "arm": (obj.get("arm") or {}).get("label"),
        "ruler": elected,
        "windows": windows,
    }
    block["reading"] = classify_windows(windows)
    block["sentence"] = window_sentence(block)
    return block, ""


HALF_RECEIPT = "results/etf_book_half_year_provenance.json"


def half_year_sentence(block):
    """One line: WHICH years are in the half the refusal is about.  Pure given the block."""
    rows = block.get("books") or []
    if not rows:
        return ""
    book = block.get("book") or rows[0].get("book")
    row = next((r for r in rows if r.get("book") == book), rows[0])
    body = row.get("sentence") or ""
    if not body:
        return ""
    return "half_year: %s (exploratory -- decides nothing)" % body


def half_year(elected, root=ROOT, path=None, candidates=()):
    """Decompose the refusal number into the years it is made of.

    r1433 asked whether the refusal moves with the window and r1428 how many years of
    new data would heal it; neither said WHICH years make up the half, so the desk has
    been reading `years_for_half` as "front-loaded" on no evidence at all.  The ruler
    sorts the year nets descending -- it is order-free and never claimed a direction.

    Same rules as window_sensitivity: the receipt decides nothing, so it travels as a
    NOTE; the ruler name is the ELECTED one (never retyped here); and an absent receipt
    prints nothing rather than a guess.  The book named is the first candidate this
    receipt also knows, so the sentence the operator reads is about a book on the board.
    """
    if not elected:
        return None, "no elected ruler"
    p = path or os.path.join(root, HALF_RECEIPT)
    obj, err = _load(p)
    if obj is None:
        return None, err
    rows = [{"book": b.get("book"),
             "direction": (b.get("aggregate") or {}).get("direction"),
             "years_for_half_median": (b.get("aggregate") or {}).get("years_for_half_median"),
             "dominant_years": (b.get("aggregate") or {}).get("dominant_years") or [],
             "sentence": b.get("sentence") or ""}
            for b in obj.get("books") or []]
    if not rows:
        return None, "no book rows"
    known = {r["book"] for r in rows}
    picked = next((c for c in candidates if c in known), None)
    block = {
        "receipt": _rel(p, root),
        "evidence_cutoff": obj.get("evidence_cutoff"),
        "ruler": elected,
        "book": picked or rows[0]["book"],
        "book_is_a_candidate": bool(picked),
        "books": rows,
    }
    block["sentence"] = half_year_sentence(block)
    return block, ""


def _rel(path, root):
    """Repo-relative label, safe across drives (a temp fixture on C: under a
    repo on K: makes os.path.relpath raise -- r1371 family)."""
    try:
        return os.path.relpath(path, root).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


def _load(path):
    """(obj, error). Missing/corrupt is an ERROR, never an empty candidate
    list -- r98: unknown is not empty."""
    if not os.path.exists(path):
        return None, "absent"
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f), ""
    except Exception as exc:                      # noqa: BLE001 - reported
        return None, "unreadable: %s" % exc


def _phase_state(obj, book):
    """Phase verdict from the receipt's own summary block, or re-derived from
    its phase rows with the receipt's stated rule. Never guessed."""
    summ = (obj.get("summary") or {}).get(book)
    if isinstance(summ, dict) and summ.get("state"):
        return summ["state"], summ
    return None, summ if isinstance(summ, dict) else {}


UNDECIDABLE_WORDS = {
    "phase_spread_wider_than_margin":
        "the phase spread is wider than the distance from the median to the line",
    "phases_disagree_on_verdict":
        "the phases do not agree on the verdict",
    "no_top2_share":
        "no phase published a top-2 share",
    "not_recorded":
        "the receipt says 'cannot be judged' without the numbers that say why",
}


def undecidable_because(row):
    """Why a phase reading cannot be adjudicated -- derived from the row's own
    numbers, never from the English sentence in the receipt (that sentence is
    written by another tool and may be reworded; a reader must not depend on it).

    None when the row was adjudicated. The three words are kept apart because an
    operator's next move differs: a spread wider than the margin is a property of
    the book's own noise (another day will not heal it), whereas phases that
    disagree are a property of where the phase set was cut."""
    if str(row.get("state") or "") != "UNADJUDICABLE_PHASE":
        return None
    verdicts = row.get("phase_verdicts")
    if isinstance(verdicts, (list, tuple)) and len(set(verdicts)) > 1:
        return "phases_disagree_on_verdict"
    spread, margin = row.get("spread_pp"), row.get("margin_pp")
    if spread is not None and margin is not None and float(spread) > float(margin):
        return "phase_spread_wider_than_margin"
    if row.get("median_top2_share") is None:
        return "no_top2_share"
    return "not_recorded"


def read_phase_gate(path, obj, err, root=ROOT):
    """Books + phases. A book is a candidate only if it carries phase rows."""
    rows = []
    if obj is None:
        return rows, err
    for b in obj.get("books") or []:
        name = b.get("book")
        if not name:
            continue
        phases = b.get("phase_rows") or []
        state, summ = _phase_state(obj, name)
        failing = []
        for p in phases:
            for c in p.get("failing_checks") or []:
                if c not in failing:
                    failing.append(c)
        rows.append({
            "candidate": name,
            "receipt": _rel(path, root),
            "receipt_asof": obj.get("asof"),
            "reading": "phase",
            "phases": len(phases),
            "state": state,
            "pass": state == PASS_WORD,
            "failing_checks": failing,
            "median_top2_share": summ.get("median_top2_share"),
            "spread_pp": summ.get("spread_pp"),
            "margin_pp": summ.get("margin_pp"),
            "single_phase_verdict": summ.get("single_phase_verdict"),
            # r1427: a refusal is only as good as the ruler that produced it. The
            # phase receipt now re-reads every book through the calibers r1426 proved
            # self-adjudicable, so carry its word here instead of leaving the reader
            # with a number nobody can trust (r1426: net_top2_share cannot adjudicate
            # three of its own four arms).
            "refusal_survival": (b.get("refusal_survival") or {}).get("word"),
            "trusted_states": {
                c: (b.get("caliber_adjudication") or {}).get(c, {}).get("state")
                for c in ((b.get("refusal_survival") or {}).get("trusted") or [])},
            # r1432: the WORD above says a trusted ruler also refuses; the operator
            # still had to open the receipt to learn with what number. Carry the
            # adjudicated reading (median against its own line) for every trusted
            # caliber so the refusal sentence can be printed from a ruler we trust.
            "trusted_readings": {
                c: _reading_of((b.get("caliber_adjudication") or {}).get(c))
                for c in ((b.get("refusal_survival") or {}).get("trusted") or [])},
            # A5 input, from the receipt's own published sums (never re-derived
            # from returns): how many phases would make "half" a rounding artefact.
            "degenerate_phases": _degenerate_phases(phases),
            # r1657: the phase rows' own verdict words. The receipt's summary
            # carries the three-word state but not why it is the third word; a
            # reader downstream (audit floor, daily page) was left holding
            # "UNADJUDICABLE_PHASE" with no way to tell "the phases disagree"
            # from "the noise is wider than the margin".
            "phase_verdicts": [p.get("verdict") for p in phases if p.get("verdict")],
        })
        rows[-1]["undecidable_because"] = undecidable_because(rows[-1])
    return rows, ""


def _reading_of(adj):
    """Compact copy of one caliber adjudication block (median vs its own line)."""
    if not isinstance(adj, dict):
        return None
    # r2549: the median says where the book sits; `side` says whether EVERY phase
    # sits on the same side of that line -- the difference r2548 measured between
    # "the refusal belongs to the book" and "it belongs to the ruler". The gate
    # already computed both, so they are carried here, never re-derived.
    return {k: adj.get(k) for k in ("state", "median", "line", "spread", "margin",
                                    "unit", "side", "phases_read")
            if adj.get(k) is not None} or None


def _degenerate_phases(phases):
    """Count phases where |net|/gross <= 0.5 -- the A5 printing rule's input."""
    from scripts import etf_book_admission_refusal_caliber_adoption as A
    n = 0
    for p in phases:
        cal = p.get("calibers") or {}
        ratio = A.net_over_gross(cal.get("net_sum_pct"), cal.get("gross_sum_pct"))
        if A.is_degenerate(ratio):
            n += 1
    return n


def _fmt(value):
    if value is None:
        return "?"
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    return ("%d" % f) if abs(f - round(f)) < 1e-9 else ("%.3f" % f)


def phase_stability(reading):
    """Did every phase land on the same side of the elected ruler's line?

    Pure given the gate's own `side`/`phases_read` (nothing re-derived here). The
    words are kept apart because the operator's next move differs: a refusal that
    holds on every phase is about the book (replace or rebuild it), a ruler the
    phases straddle is about the line (the reading is not evidence yet).
    """
    if not isinstance(reading, dict):
        return "not_recorded", None
    side = reading.get("side")
    n = reading.get("phases_read")
    if side == "fail" and n:
        return "every_phase_fails", n
    if side == "pass" and n:
        return "every_phase_passes", n
    if side == "mixed":
        return "phases_straddle", n
    return "not_recorded", n


def _stability_clause(word, n_phases, reading):
    """The phrase appended to the refusal sentence, or '' when none may be printed."""
    if word == "every_phase_fails":
        return "refused on all %s phases" % n_phases
    if word == "every_phase_passes":
        return "passes on all %s phases" % n_phases
    if word == "phases_straddle":
        return "the phases land on both sides of the line (spread %s)" % _fmt(
            (reading or {}).get("spread"))
    return ""


def elected_reason(row, elected):
    """The refusal sentence under the ruler r1431 adopted, or an honest 'cannot'.

    Pure given `elected` (which the caller takes from the election, never from a
    constant here). Words:
      refuse         the elected ruler refuses this book, reading carried here
      admitted       the elected ruler admits it -- r1431 A2 says this cannot
                     happen for a cell refused today; printed, never hidden
      indeterminate  every phase is flat (A5): 'half' is a rounding artefact
      not_on_record  the receipt carries no reading for the elected ruler
      no_election    the election could not be read

    The sentence carries the phase stability next to the median (r2549): a reader
    told only "median 2 vs line 3" cannot tell a book that fails everywhere from
    one whose phases straddle the line, and r2548 measured that distinction to be
    the whole difference between "wrong book" and "wrong ruler".
    """
    if row.get("pass"):
        return None
    if not elected:
        return {"ruler": None, "word": "no_election"}
    readings = row.get("trusted_readings") or {}
    got = readings.get(elected)
    if not got:
        return {"ruler": elected, "word": "not_on_record"}
    state = got.get("state")
    if state and "UNADJUDICABLE" in str(state):
        return {"ruler": elected, "word": "cannot_adjudicate", "state": state,
                "reading": got}
    if row.get("phases") and row.get("degenerate_phases") == row.get("phases"):
        return {"ruler": elected, "word": "indeterminate", "state": state,
                "reading": got}
    word = "refuse" if state != PASS_WORD else "admitted"
    stability, n_phases = phase_stability(got)
    sentence = "%s median %s vs line %s (%s)" % (
        elected, _fmt(got.get("median")), _fmt(got.get("line")), state)
    clause = _stability_clause(stability, n_phases, got)
    if clause:
        sentence += " -- " + clause
    return {"ruler": elected, "word": word, "state": state, "reading": got,
            "phase_stability": stability, "sentence": sentence}


def _reason_clause(row):
    """(name, phrase) for the summary, or None when nothing may be printed."""
    reason = row.get("elected_reason") or {}
    word = reason.get("word")
    if word == "refuse":
        return "%s refused at %s" % (row["candidate"], reason["sentence"])
    if word == "admitted":
        return ("%s is ADMITTED by %s -- not a refusal any more"
                % (row["candidate"], reason["ruler"]))
    if word == "indeterminate":
        return "%s indeterminate under %s (flat years, no sentence)" % (
            row["candidate"], reason["ruler"])
    if word == "cannot_adjudicate":
        return "%s cannot be judged by %s (phase spread)" % (row["candidate"], reason["ruler"])
    if word == "not_on_record":
        return "%s has no %s reading on record" % (row["candidate"], reason["ruler"])
    return None


def read_year_gate(path, obj, err, root=ROOT):
    """One verdict per book, with the failing check names the receipt printed."""
    rows = []
    if obj is None:
        return rows, err
    for b in obj.get("books") or []:
        name = b.get("book")
        if not name:
            continue
        checks = b.get("checks") or {}
        failing = [k for k, v in checks.items() if v is False]
        # r1836: a check the receipt never measured is None, not True. Printing
        # only the False ones lets a reader (and the audit floor above) read
        # "the rest passed" out of "the rest was never looked at" -- the r98
        # family. The year receipt says this itself ("that is not a pass and not
        # a fail, it is an unchecked column"), so carry the list rather than
        # deciding anything here.
        unchecked = [k for k, v in checks.items() if v is None]
        vm = b.get("year_metrics") or {}
        rows.append({
            "candidate": name,
            "receipt": _rel(path, root),
            "receipt_asof": obj.get("asof"),
            "reading": "single_phase",
            "phases": 1,
            "state": b.get("verdict"),
            "pass": b.get("verdict") == PASS_WORD,
            "failing_checks": failing,
            "unchecked_checks": unchecked,
            "capacity_checked": b.get("capacity_checked"),
            "top2_share": vm.get("top2_share"),
            "positive_years": vm.get("positive_years"),
            "years": vm.get("years"),
            "worst_year_pp": vm.get("worst"),
        })
    return rows, ""


ADAPTERS = {"phase_gate": read_phase_gate, "year_gate": read_year_gate}


def verdict_of(rows, unreadable):
    """Pure. Refusals need a candidate to refuse; an unreadable receipt with
    nothing readable is UNKNOWN, never 'nobody passes'."""
    if not rows:
        return "UNKNOWN" if unreadable else "NO_CANDIDATES"
    if any(r["pass"] for r in rows):
        return "ADMITTED_CANDIDATE_EXISTS"
    return "NO_CANDIDATE_PASSES_CALENDAR"


READING = {
    "ADMITTED_CANDIDATE_EXISTS":
        "a candidate reads ADMIT on its own calendar: it may be offered to "
        "the supply floor",
    "NO_CANDIDATE_PASSES_CALENDAR":
        "every candidate the desk has judged was refused by its own "
        "calendar: the empty pool is not a missing topic, it is a missing "
        "year of evidence",
    "NO_CANDIDATES":
        "no receipt declares a candidate -- the empty pool is genuine agenda "
        "debt (write a topic)",
    "UNKNOWN":
        "declared receipts were unreadable -- unknown is not empty (r98)",
}


def _superseded_entry(row):
    """One losing receipt's reading, in its own words (r1837).

    Keys mirror the row keys they come from so a reader can compare the two
    readings field by field instead of being told only that a second receipt
    exists. Nothing here decides anything: the winner's `pass` is untouched.
    """
    return {
        "receipt": row.get("receipt"),
        "reading": row.get("reading"),
        "state": row.get("state"),
        "pass": bool(row.get("pass")),
        "failing_checks": list(row.get("failing_checks") or []),
        "unchecked_checks": list(row.get("unchecked_checks") or []),
        "receipt_asof": row.get("receipt_asof"),
    }


def superseded_words(row):
    """Compact `STATE [reading · receipt]` strings for a row's discarded readings.

    Accepts the pre-r1837 shape (a bare path) and says so rather than inventing
    a word for it (r98: unknown is not a reading).
    """
    out = []
    for s in row.get("superseded_receipts") or []:
        if isinstance(s, str):
            out.append("%s (older face: word not recorded)" % s)
            continue
        extra = (" via " + ", ".join(s["failing_checks"])
                 if s.get("failing_checks") else "")
        out.append("%s%s [%s · %s]" % (s.get("state") or "?", extra,
                                       s.get("reading") or "?",
                                       s.get("receipt") or "?"))
    return out


def superseded_admissions(rows):
    """Candidates whose DISCARDED reading was an ADMIT.

    The face's verdict is decided by the winning reading only (A2: a reporting
    change may only ever refuse more, never fewer). This block exists because
    "no candidate passes its calendar" is true of the elected reading and
    false of another reading the desk actually made — a reader is owed both.
    """
    out = []
    for r in rows:
        for s in r.get("superseded_receipts") or []:
            if isinstance(s, dict) and s.get("pass"):
                out.append({"candidate": r["candidate"],
                            "receipt": s.get("receipt"),
                            "reading": s.get("reading"),
                            "state": s.get("state"),
                            "failing_checks": list(s.get("failing_checks") or []),
                            "unchecked_checks": list(s.get("unchecked_checks") or [])})
    return out


def build(receipts=None, root=None, elected=_AUTO):
    """Assemble the face. Injection exists for hermetic selftests."""
    root = root or ROOT
    receipts = RECEIPTS if receipts is None else receipts
    if elected is _AUTO:
        elected, election_err = elected_ruler()
    else:
        election_err = ""
    rows, by_name, unreadable, seen = [], {}, [], []
    for rel, kind in receipts:
        path = rel if os.path.isabs(rel) else os.path.join(root, rel)
        obj, err = _load(path)
        adapter = ADAPTERS[kind]
        got, err2 = adapter(path, obj, err, root)
        if err or err2:
            unreadable.append({"receipt": rel, "reason": err or err2})
            continue
        seen.append(rel)
        for r in got:
            # first declaration wins for a given candidate (phase beats
            # single-phase because it is listed first); the loser is recorded
            # WITH ITS OWN WORD (r1837). A path alone says "another receipt
            # spoke about this book" and nothing about what it said, so a
            # discarded ADMIT and a discarded REFUSE printed the same -- the
            # live case is nobond_base: phase gate UNADJUDICABLE_PHASE (spread
            # wider than the margin), year gate ADMIT.
            if r["candidate"] in by_name:
                by_name[r["candidate"]]["superseded_receipts"].append(
                    _superseded_entry(r))
                continue
            r["superseded_receipts"] = []
            by_name[r["candidate"]] = r
            rows.append(r)
    verdict = verdict_of(rows, unreadable)
    # r1434: the operator who reads "refused at <ruler> median 2" is owed the
    # answer to "and is that 2 the book, or the window?" -- carried as a note
    # only; both the block and its sentence are re-derived from the exploratory
    # receipt under the ELECTED ruler, and a missing receipt prints nothing
    # rather than a guess (r98: unknown is not empty).
    window, window_err = window_sensitivity(elected, root)
    # r1435: and when the operator is told "median 2 years", which years are those?
    # The ruler sorts year nets descending, so it is order-free; the desk's word for
    # the refusal ("front-loaded") is a reading nobody measured.  Note only, same
    # guards as the window block: elected ruler, absent receipt prints nothing.
    half, half_err = half_year(elected, root, candidates=tuple(r["candidate"] for r in rows))
    # The refusal reason is printed with the ruler r1431 adopted, not with the
    # one r1426 disqualified; the verdict words above are untouched (A2: a
    # reporting change may only ever refuse more, never fewer).
    for r in rows:
        r["elected_reason"] = elected_reason(r, elected)
    # The summary carries only reasons that say something about the book; "the
    # receipt has no reading for this ruler" is a note for the md page (the ruler
    # split line already says when a book was not re-read).
    active = ("refuse", "admitted", "indeterminate", "cannot_adjudicate")
    sentences, notes = [], []
    for r in rows:
        clause = _reason_clause(r)
        if not clause:
            continue
        (sentences if (r.get("elected_reason") or {}).get("word") in active
         else notes).append(clause)
    return {
        "tool": "supply_calendar_face",
        "pass_word": PASS_WORD,
        "receipts_declared": [r[0] for r in receipts],
        "receipts_read": seen,
        "receipts_unreadable": unreadable,
        "candidates": rows,
        "n_candidates": len(rows),
        "n_refused": sum(1 for r in rows if not r["pass"]),
        "n_admitted": sum(1 for r in rows if r["pass"]),
        "ruler_split": ruler_split(rows),
        # r1837: every reading the merge discarded, with its own word, plus the
        # subset that admitted the book. The verdict above is unchanged -- this
        # is what the desk said under the other ruler, not a second verdict.
        "superseded_readings": [
            dict(candidate=r["candidate"], **s)
            for r in rows for s in (r.get("superseded_receipts") or [])
            if isinstance(s, dict)],
        "superseded_admissions": superseded_admissions(rows),
        "elected_ruler": elected,
        "election_error": election_err,
        "elected_reasons": sentences,
        "elected_notes": notes,
        "window_sensitivity": window,
        "window_sensitivity_error": window_err,
        "half_year": half,
        "half_year_error": half_err,
        "verdict": verdict,
        "reading": READING[verdict],
    }


RULER_WORDS = {
    "REFUSAL_SURVIVES_TRUSTED_RULER": "survives",
    "REFUSAL_WAS_RULER_ARTIFACT": "artifact",
    "PARTIAL_TRUSTED_READ": "partial",
    "UNCERTIFIED": "uncertified",
}


def ruler_split(rows):
    """Split the refusals by whether a self-adjudicable ruler also refuses them --
    a refusal carried only by a ruler that cannot judge itself is an artifact and
    must not be read as evidence about the book (r1426/r1427)."""
    out = {"survives": [], "artifact": [], "partial": [], "uncertified": [],
           "no_phase_set": []}
    for r in rows:
        if r.get("pass"):
            continue
        word = r.get("refusal_survival")
        if word is None:
            out["no_phase_set"].append(r["candidate"])
            continue
        key = RULER_WORDS.get(word)
        if key is None:
            out["uncertified"].append(r["candidate"])
        else:
            out[key].append(r["candidate"])
    return out


def _one_line(row):
    """Name the failing check and the reason for the third word, not just the word."""
    checks = ", ".join(row.get("failing_checks") or []) or "no named check"
    extra = ""
    if row.get("state") == "UNADJUDICABLE_PHASE" and row.get("spread_pp") is not None:
        why = row.get("undecidable_because")
        extra = " (phase spread %.2fpp vs margin %spp%s)" % (
            row["spread_pp"], row.get("margin_pp"),
            (" -- %s" % UNDECIDABLE_WORDS.get(why, why)) if why else "")
    # r1836: name the columns nobody measured, so "via <failing>" is never read
    # as "everything else passed".
    if row.get("unchecked_checks"):
        extra += " (never measured: %s)" % ", ".join(row["unchecked_checks"])
    return "%s: %s via %s%s" % (row["candidate"], row.get("state"), checks, extra)


def summary_line(face):
    """The sentence an operator needs: why the pool is empty."""
    if face["verdict"] == "NO_CANDIDATE_PASSES_CALENDAR":
        names = "; ".join(_one_line(r) for r in face["candidates"])
        line = "no candidate passes its calendar (%d refused): %s" % (
            face["n_refused"], names)
        rs = face.get("ruler_split") or {}
        if rs.get("survives"):
            line += (" | ruler: %d refusal(s) survive a self-adjudicable caliber (%s)"
                     % (len(rs["survives"]), ", ".join(rs["survives"])))
        if rs.get("artifact"):
            line += (" | WARNING %d refusal(s) only from an untrustworthy ruler (%s)"
                     % (len(rs["artifact"]), ", ".join(rs["artifact"])))
        if rs.get("no_phase_set") and (rs.get("survives") or rs.get("artifact")
                                       or rs.get("partial") or rs.get("uncertified")):
            line += (" | no phase set, ruler not re-read (%s)"
                     % ", ".join(rs["no_phase_set"]))
        if face.get("elected_reasons"):
            line += " | reason: " + "; ".join(face["elected_reasons"])
        if (face.get("window_sensitivity") or {}).get("sentence"):
            line += " | " + face["window_sensitivity"]["sentence"]
        if (face.get("half_year") or {}).get("sentence"):
            line += " | " + face["half_year"]["sentence"]
        # r1837: "no candidate passes" was true of the elected reading and could
        # be false of another reading the desk made. Print the discarded ADMITs
        # here, or the sentence is a property of the merge order, not the book.
        adm = face.get("superseded_admissions") or []
        if adm:
            line += (" | discarded reading(s) that ADMIT: %s -- the sentence above "
                     "is the elected reading, not the only one made"
                     % ", ".join("%s under %s (%s)" % (a["candidate"], a["reading"],
                                                       a["receipt"]) for a in adm))
        return line
    return face["reading"]


def write_md(face, path):
    lines = [
        "# 供给日历面：池子空着，是没题，还是题都过不了自己的日历",
        "",
        "判词 **%s** —— %s" % (face["verdict"], face["reading"]),
        "",
        "| 候选 | 读数 | 判决 | 未过的检查 | 收据 | 被取代的读数 |",
        "|---|---|---|---|---|---|",
    ]
    for r in face["candidates"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            r["candidate"], r["reading"], r.get("state"),
            ", ".join(r.get("failing_checks") or []) or "—", r["receipt"],
            "; ".join(superseded_words(r)) or "—"))
    adm = face.get("superseded_admissions") or []
    if adm:
        lines += ["",
                  "**被弃掉的那份读数里有 ADMIT**：%s。同一本书、同一天，两张收据"
                  "给了不同的话，合并按列序只留第一张（相位）；上面的判词说的是"
                  "**留下来的那份读数**，不是这本书的全部记录。两份都印出来，读者"
                  "才知道「池子空」是书的结论还是合并顺序的结论。"
                  % "、".join("%s 在 %s（%s）读 %s" % (
                      a["candidate"], a["reading"], a["receipt"], a["state"])
                      for a in adm)]
    if face["receipts_unreadable"]:
        lines += ["", "读不到的收据（未知不是空）："]
        for u in face["receipts_unreadable"]:
            lines.append("- %s —— %s" % (u["receipt"], u["reason"]))
    rs = face.get("ruler_split") or {}
    if any(v for k, v in rs.items() if v):
        lines += ["", "## 拒的是书还是尺子（r1426 口径复读）", ""]
        if rs.get("survives"):
            lines.append("- 尺子可自判且同样拒：%s —— 拒是真的，处置是等证据或重切书"
                         % ", ".join(rs["survives"]))
        if rs.get("artifact"):
            lines.append("- **仅由不可自判的尺子拒**：%s —— 这是尺子的问题，不许当证据"
                         % ", ".join(rs["artifact"]))
        if rs.get("partial"):
            lines.append("- 可自判尺子在本组相位上读不出：%s" % ", ".join(rs["partial"]))
        if rs.get("uncertified"):
            lines.append("- 无在册可自判尺子：%s（不猜）" % ", ".join(rs["uncertified"]))
        if rs.get("no_phase_set"):
            lines.append("- 无相位集、尺子未复读：%s" % ", ".join(rs["no_phase_set"]))
    if face.get("elected_reasons") or face.get("elected_notes") or face.get("election_error"):
        lines += ["", "## 拒的理由用的是哪把尺子（r1431 采纳：%s）"
                  % (face.get("elected_ruler") or "选举读不出"), ""]
        if face.get("election_error"):
            lines.append("- 选举不可读：%s（不猜尺子）" % face["election_error"])
        for clause in face.get("elected_reasons") or []:
            lines.append("- %s" % clause)
        for clause in face.get("elected_notes") or []:
            lines.append("- %s" % clause)
        lines += ["", "选举来自 `scripts/etf_book_admission_ruler_election.py`（fixtures 上选出"
                  "，不在本书上挑）；每本候选的读数抄自相位闸收据的 caliber 裁定块，本面不重算。"
                  "判决词不变：换的只是「拒的理由」，不是「拒」本身。",
                  "",
                  "「refused on all N phases」里的 N 与 side 也抄自同一块（闸自己算的），本面只"
                  "负责印出来（r2549）。它分开的是两件事：每相位同词拒 = 这书的事（换书或重做书）；"
                  "相位在线两侧 = 这读数还不是证据（r2548：同一批相位下 Y4 在 2 本上侧别混合，"
                  "选举尺子 5/5 同词）。"]
    window = face.get("window_sensitivity")
    lines += ["", "## 这个拒法换个大点的窗还在吗（r1433 探针 · 只印不改）", ""]
    if not window:
        lines.append("- 窗敏感性收据读不出：%s（不猜）"
                     % (face.get("window_sensitivity_error") or "absent"))
    else:
        lines.append("- %s" % window["sentence"])
        lines.append("")
        lines.append("| 起点 | 尺子中位 | 状态 | 年数 | 年化% | 夏普 | 回撤% |")
        lines.append("|---|---|---|---|---|---|---|")
        for w in window["windows"]:
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                w.get("start"), _fmt(w.get("median")), w.get("state") or "?",
                _fmt(w.get("years")), _fmt(w.get("cagr_pct")),
                _fmt(w.get("sharpe")), _fmt(w.get("maxdd_pct"))))
        lines.append("")
        lines.append("读数抄自 `%s`（arm=%s · cutoff %s），只重排不重算；这是**探索性**"
                     "探针：无预注册、无判决、不入账本——它不安检任何人，只是让读者知道"
                     "「2 年」这个数是不是换个窗就变。"
                     % (window["receipt"], window.get("arm") or "?",
                        window.get("evidence_cutoff") or "?"))
    half = face.get("half_year")
    lines += ["", "## 这「2 年」是哪两年（r1435 取证 · 只印不改）", ""]
    if not half:
        lines.append("- 年份归属收据读不出：%s（不猜）"
                     % (face.get("half_year_error") or "absent"))
    else:
        lines.append("- %s" % half["sentence"])
        lines.append("")
        lines.append("| 书 | 方向 | 中位年数 | 主年 |")
        lines.append("|---|---|---|---|")
        for b in half["books"]:
            lines.append("| %s | %s | %s | %s |" % (
                b["book"], b["direction"] or "?",
                _fmt(b["years_for_half_median"]), ", ".join(b["dominant_years"]) or "—"))
        lines.append("")
        lines.append("读数抄自 `%s`（cutoff %s），只重排不重算。这张表要说的是："
                     "尺子把各年净值降序累到一半，它**分不出先后**——所以「前置」"
                     "是读的人加的词，不是尺子说的。若主年在窗口末尾，那么「钱早就赚"
                     "完了」这话方向反了：真正要问的是「这一年还能不能复现」。"
                     % (half["receipt"], half.get("evidence_cutoff") or "?"))
    lines += [
        "",
        "读法：只有字面 `ADMIT` 算过。CONDITIONAL / REFUSE / UNADJUDICABLE_PHASE "
        "在本面一律是拒——日历闸不肯放行的候选，不能当作「今天就能点火」的供给。"
        "「没人写题」要开题，「题都过不了日历」要等证据或重切书，两件事的处置相反，"
        "把两种都印成 agenda debt 等于没说。",
        "",
    ]
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


# ----------------------------------------------------------------- selftest
def _selftest():
    ok = [0, 0]

    def check(name, got, want):
        ok[1] += 1
        if got == want:
            ok[0] += 1
            print("  PASS %s" % name)
        else:
            print("  FAIL %s -> %r != %r" % (name, got, want))

    import tempfile
    tmp = tempfile.mkdtemp(prefix="supplycal-")

    def write(name, obj):
        p = os.path.join(tmp, name)
        with io.open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        return p

    # (1) the frozen word rule: only ADMIT passes
    check("ADMIT passes", verdict_of([{"pass": True}], []),
          "ADMITTED_CANDIDATE_EXISTS")
    check("CONDITIONAL alone is a refusal",
          verdict_of([{"pass": False}], []), "NO_CANDIDATE_PASSES_CALENDAR")
    check("UNADJUDICABLE alone is a refusal",
          verdict_of([{"pass": False}], []), "NO_CANDIDATE_PASSES_CALENDAR")
    check("no rows and no unreadable -> no candidates",
          verdict_of([], []), "NO_CANDIDATES")
    check("no rows but an unreadable receipt -> unknown, not empty",
          verdict_of([], [{"receipt": "x"}]), "UNKNOWN")

    # (2) year-gate adapter names the failing check (r1418's live shape)
    yg = write("year.json", {"asof": "2026-11-08T08:38:12+0800", "books": [
        {"book": "nobond_vt08_adopted", "verdict": "CONDITIONAL",
         "checks": {"Y1_positive_years_share": True, "Y4_top2_share": False},
         "year_metrics": {"top2_share": 0.7108, "positive_years": 7,
                          "years": 7, "worst": 1.898}},
        {"book": "nobond_base", "verdict": "ADMIT",
         "checks": {"Y1_positive_years_share": True}, "year_metrics": {}},
        # r1836: a column the receipt never measured (None) -- the live shape of
        # all_classes_published, whose only printed failure was Y4 while its
        # capacity column was simply unchecked.
        {"book": "unmeasured", "verdict": "CONDITIONAL",
         "checks": {"Y1_positive_years_share": True, "Y4_top2_share": False,
                    "C1_capacity": None}, "year_metrics": {}},
    ]})
    f = build(receipts=[(yg, "year_gate")], root=tmp)
    check("year receipt read", f["verdict"], "ADMITTED_CANDIDATE_EXISTS")
    by = {r["candidate"]: r for r in f["candidates"]}
    check("failing check carried verbatim",
          by["nobond_vt08_adopted"]["failing_checks"], ["Y4_top2_share"])
    check("named in the one-line reason",
          "Y4_top2_share" in _one_line(by["nobond_vt08_adopted"]), True)
    check("r1836 an unchecked column is carried, not dropped",
          by["unmeasured"]["unchecked_checks"], ["C1_capacity"])
    check("r1836 a checked column is not called unchecked",
          by["nobond_vt08_adopted"]["unchecked_checks"], [])
    check("r1836 the one-line reason says nothing was measured there",
          "never measured: C1_capacity" in _one_line(by["unmeasured"]), True)

    # (3) phase adapter: state from summary, spread printed for cannot-tell
    pg = write("phase.json", {
        "asof": "2026-11-08T09:25:05+08:00",
        "summary": {"a_book": {"state": "CONDITIONAL", "median_top2_share": 0.7958,
                               "spread_pp": 8.74, "margin_pp": 9.58},
                    "b_book": {"state": "UNADJUDICABLE_PHASE",
                               "median_top2_share": 0.8207, "spread_pp": 20.82,
                               "margin_pp": 12.07}},
        "books": [
            {"book": "a_book", "phase_rows": [
                {"start": "2020-01-01", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"]},
                {"start": "2020-01-08", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"]}]},
            {"book": "b_book", "phase_rows": [
                {"start": "2020-01-01", "verdict": "ADMIT", "failing_checks": []},
                {"start": "2020-01-08", "verdict": "REFUSE",
                 "failing_checks": ["Y4_top2_share", "Y3_worst_year"]}]},
        ]})
    f2 = build(receipts=[(pg, "phase_gate")], root=tmp)
    check("phase book kept", sorted(r["candidate"] for r in f2["candidates"]),
          ["a_book", "b_book"])
    b = {r["candidate"]: r for r in f2["candidates"]}
    check("phase count", b["a_book"]["phases"], 2)
    check("cannot-tell is a refusal",
          b["b_book"]["pass"], False)
    check("cannot-tell prints its phase spread",
          "phase spread 20.82pp" in _one_line(b["b_book"]), True)
    check("union of failing checks across phases",
          b["b_book"]["failing_checks"], ["Y4_top2_share", "Y3_worst_year"])

    # (4) the same book in both receipts: read order decides, loser recorded.
    #     Fixtures share one candidate name on purpose -- a merge test whose
    #     two sides never overlap proves nothing (caught by this very leg).
    same = "BOOK_X"
    pg_same = write("phase_same.json", {
        "asof": "p", "summary": {same: {"state": "UNADJUDICABLE_PHASE",
                                        "spread_pp": 20.8, "margin_pp": 12.0}},
        "books": [{"book": same, "phase_rows": [
            {"start": "p1", "verdict": "ADMIT", "failing_checks": []},
            {"start": "p2", "verdict": "REFUSE",
             "failing_checks": ["Y3_worst_year"]}]}]})
    yg_same = write("year_same.json", {"asof": "y", "books": [
        {"book": same, "verdict": "ADMIT", "checks": {}, "year_metrics": {}}]})
    f_phase = build(receipts=[(pg_same, "phase_gate"), (yg_same, "year_gate")],
                    root=tmp)
    f_year = build(receipts=[(yg_same, "year_gate"), (pg_same, "phase_gate")],
                   root=tmp)
    r_phase = {r["candidate"]: r for r in f_phase["candidates"]}
    r_year = {r["candidate"]: r for r in f_year["candidates"]}
    check("phase reading wins when listed first",
          r_phase[same]["reading"], "phase")
    check("single-phase reading wins when listed first",
          r_year[same]["reading"], "single_phase")
    check("the loser is recorded, not dropped",
          len(r_phase[same]["superseded_receipts"]), 1)
    check("one row per candidate after the merge",
          len(f_phase["candidates"]), 1)
    # r1837: the loser is recorded with its own word -- the live case is a book
    # the phase ruler cannot judge and the year receipt admits.
    lost = r_phase[same]["superseded_receipts"][0]
    check("the discarded receipt keeps its own state word",
          (lost.get("state"), lost.get("pass")), ("ADMIT", True))
    check("the discarded receipt is named by path",
          lost.get("receipt"), os.path.basename(yg_same))
    check("the discarded word reaches the row's printable form",
          superseded_words(r_phase[same])[0].startswith("ADMIT ["), True)
    check("the face names the discarded admission",
          [(a["candidate"], a["reading"]) for a in f_phase["superseded_admissions"]],
          [(same, "single_phase")])
    check("the operator summary says the ADMIT was discarded",
          "discarded reading(s) that ADMIT" in summary_line(f_phase), True)
    check("the admission block does not turn the verdict",
          f_phase["verdict"], "NO_CANDIDATE_PASSES_CALENDAR")
    check("when the ADMIT wins there is no discarded admission to report",
          f_year["superseded_admissions"], [])
    check("and that row still names the discarded phase reading",
          superseded_words(r_year[same])[0].startswith("UNADJUDICABLE_PHASE"), True)
    check("a pre-r1837 face shape is not given an invented word",
          superseded_words({"superseded_receipts": ["old.json"]}),
          ["old.json (older face: word not recorded)"])

    # (5) absent receipt is not "no candidates" and not a pass
    f5 = build(receipts=[(os.path.join(tmp, "__absent__.json"), "year_gate")],
               root=tmp)
    check("absent receipt -> UNKNOWN", f5["verdict"], "UNKNOWN")
    check("absent receipt named", f5["receipts_unreadable"][0]["reason"], "absent")

    # (6) all-refused fixture summarises as the calendar sentence, not silence
    only_refused = write("r.json", {"asof": "x", "books": [
        {"book": "only", "verdict": "CONDITIONAL",
         "checks": {"Y4_top2_share": False}, "year_metrics": {}}]})
    f6 = build(receipts=[(only_refused, "year_gate")], root=tmp)
    check("all-refused verdict", f6["verdict"], "NO_CANDIDATE_PASSES_CALENDAR")
    check("summary names the candidate and the check",
          summary_line(f6), "no candidate passes its calendar (1 refused): "
                            "only: CONDITIONAL via Y4_top2_share")

    # (7) determinism
    check("deterministic", json.dumps(f_phase, sort_keys=True),
          json.dumps(build(receipts=[(pg_same, "phase_gate"),
                                     (yg_same, "year_gate")],
                           root=tmp), sort_keys=True))

    # (8) r1427: the refusal is split by whether a self-adjudicable ruler agrees
    pg_ruler = write("phase_ruler.json", {
        "asof": "r", "summary": {"survives_book": {"state": "CONDITIONAL"},
                                 "artifact_book": {"state": "CONDITIONAL"},
                                 "unread_book": {"state": "CONDITIONAL"},
                                 "old_book": {"state": "CONDITIONAL"}},
        "books": [
            {"book": "survives_book", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"]}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {"state": "FAIL"}}},
            {"book": "artifact_book", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"]}],
             "refusal_survival": {"word": "REFUSAL_WAS_RULER_ARTIFACT",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {"state": "PASS"}}},
            {"book": "unread_book", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL", "failing_checks": []}],
             "refusal_survival": {"word": "PARTIAL_TRUSTED_READ",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {"state": "UNADJUDICABLE_CALIBER"}}},
            {"book": "old_book", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL", "failing_checks": []}]},
        ]})
    f8 = build(receipts=[(pg_ruler, "phase_gate")], root=tmp)
    rs = f8["ruler_split"]
    check("survives named", rs["survives"], ["survives_book"])
    check("artifact named", rs["artifact"], ["artifact_book"])
    check("partial named", rs["partial"], ["unread_book"])
    check("no phase set is not called an artifact", rs["no_phase_set"], ["old_book"])
    check("the split does not change the verdict", f8["verdict"],
          "NO_CANDIDATE_PASSES_CALENDAR")
    check("summary warns on an artifact-only refusal",
          "WARNING 1 refusal(s) only from an untrustworthy ruler" in summary_line(f8), True)
    check("summary states the surviving refusal",
          "1 refusal(s) survive a self-adjudicable caliber" in summary_line(f8), True)
    check("trusted states carried per row",
          {r["candidate"]: r["trusted_states"] for r in f8["candidates"]}["artifact_book"],
          {"years_for_half": "PASS"})

    # (9) r1432: the refusal sentence must come from the ELECTED ruler, and a flat
    # book may not carry one at all (r1431's A5 printing rule).
    pg_elected = write("elected.json", {
        "asof": "r1432", "summary": {
            "book_a": {"state": "CONDITIONAL"},
            "book_flat": {"state": "CONDITIONAL"},
            "book_norec": {"state": "CONDITIONAL"},
        },
        "books": [
            {"book": "book_a", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"],
                 "calibers": {"net_sum_pct": 81.0, "gross_sum_pct": 81.0}},
                {"start": "p2", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"],
                 "calibers": {"net_sum_pct": 78.9, "gross_sum_pct": 91.9}}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half", "effective_years"]},
             "caliber_adjudication": {
                 "years_for_half": {"state": "FAIL", "median": 2, "line": 3,
                                    "unit": "years"},
                 "effective_years": {"state": "PASS", "median": 4.98, "line": 3}}},
            {"book": "book_flat", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"],
                 "calibers": {"net_sum_pct": 10.0, "gross_sum_pct": 100.0}}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {"state": "FAIL", "median": 1,
                                                         "line": 3}}},
            {"book": "book_norec", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL", "failing_checks": []}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {}},
        ]})
    f9 = build(receipts=[(pg_elected, "phase_gate")], root=tmp, elected="years_for_half")
    rows9 = {r["candidate"]: r for r in f9["candidates"]}
    check("elected ruler reading carried",
          rows9["book_a"]["trusted_readings"]["years_for_half"],
          {"state": "FAIL", "median": 2, "line": 3, "unit": "years"})
    check("refusal sentence names the elected ruler and its own line",
          rows9["book_a"]["elected_reason"]["sentence"],
          "years_for_half median 2 vs line 3 (FAIL)")
    check("the sentence reaches the operator summary",
          "book_a refused at years_for_half median 2 vs line 3 (FAIL)"
          in summary_line(f9), True)
    check("a flat book prints indeterminate, not a refusal sentence",
          rows9["book_flat"]["elected_reason"]["word"], "indeterminate")
    check("flat book carries no sentence into the summary",
          "book_flat refused" in summary_line(f9), False)
    check("no reading for the elected ruler is named, never guessed",
          rows9["book_norec"]["elected_reason"]["word"], "not_on_record")
    check("the ruler is not pinned to the election's current answer",
          build(receipts=[(pg_elected, "phase_gate")], root=tmp,
                elected="effective_years")["candidates"][0]["elected_reason"]["ruler"],
          "effective_years")
    check("the new block cannot turn a refusal into a pass",
          (f9["verdict"], [r["pass"] for r in f9["candidates"]]),
          ("NO_CANDIDATE_PASSES_CALENDAR", [False, False, False]))
    check("no elected ruler prints no_election, never a sentence",
          build(receipts=[(pg_elected, "phase_gate")], root=tmp,
                elected=None)["candidates"][0]["elected_reason"]["word"], "no_election")

    # (9b) r2549: r2548 measured that "the phases disagree" was a property of Y4,
    # while the elected ruler refused on all five. A reader told only "median 2 vs
    # line 3" cannot tell which case they are in, so the sentence must carry the
    # side -- and must say nothing when the gate recorded no side at all.
    pg_side = write("phase_side.json", {
        "asof": "2026-12-07T00:00:00+0800",
        "summary": {"S": {"state": "UNADJUDICABLE_PHASE", "spread_pp": 21.0,
                          "margin_pp": 11.0, "median_top2_share": 0.82}},
        "books": [
            {"book": "all_fail", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"],
                 "calibers": {"net_sum_pct": 50.0, "gross_sum_pct": 50.0}}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {
                 "state": "FAIL", "median": 2, "line": 3, "side": "fail",
                 "phases_read": 5, "spread": 1}}},
            {"book": "straddle", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"],
                 "calibers": {"net_sum_pct": 50.0, "gross_sum_pct": 50.0}}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {
                 "state": "FAIL", "median": 2, "line": 3, "side": "mixed",
                 "phases_read": 5, "spread": 2}}},
            {"book": "no_side", "phase_rows": [
                {"start": "p1", "verdict": "CONDITIONAL",
                 "failing_checks": ["Y4_top2_share"],
                 "calibers": {"net_sum_pct": 50.0, "gross_sum_pct": 50.0}}],
             "refusal_survival": {"word": "REFUSAL_SURVIVES_TRUSTED_RULER",
                                  "trusted": ["years_for_half"]},
             "caliber_adjudication": {"years_for_half": {
                 "state": "FAIL", "median": 2, "line": 3}}},
        ]})
    fside = build(receipts=[(pg_side, "phase_gate")], root=tmp, elected="years_for_half")
    srows = {r["candidate"]: r for r in fside["candidates"]}
    check("a refusal that holds on every phase says so",
          srows["all_fail"]["elected_reason"]["sentence"],
          "years_for_half median 2 vs line 3 (FAIL) -- refused on all 5 phases")
    check("a straddling ruler prints the spread instead of a verdict word",
          "the phases land on both sides of the line (spread 2)"
          in srows["straddle"]["elected_reason"]["sentence"], True)
    check("no recorded side leaves the old sentence byte-identical",
          srows["no_side"]["elected_reason"]["sentence"],
          "years_for_half median 2 vs line 3 (FAIL)")
    check("the stability word is carried, not only the sentence",
          (srows["all_fail"]["elected_reason"]["phase_stability"],
           srows["no_side"]["elected_reason"]["phase_stability"]),
          ("every_phase_fails", "not_recorded"))
    check("the phase clause cannot turn a refusal into a pass",
          (fside["verdict"], [r["pass"] for r in fside["candidates"]]),
          ("NO_CANDIDATE_PASSES_CALENDAR", [False, False, False]))

    # (10) r1434: is the refusal number a property of the book or of the window?
    # The fixture is written only now, so the earlier legs really did build
    # without a window receipt (that is what the published face looked like).
    win_path = os.path.join(tmp, "results", "etf_book_window_sensitivity.json")
    os.makedirs(os.path.dirname(win_path), exist_ok=True)
    with io.open(win_path, "w", encoding="utf-8") as fw_:
        json.dump({
            "evidence_cutoff": "2026-11-06",
            "arm": {"label": "plain"},
            "windows": [
                {"start": "2013-01-01", "median_years": 15, "median_cagr_pct": 8.06,
                 "median_sharpe": 0.845, "median_maxdd_pct": -16.9,
                 "adjudication": {"years_for_half": {
                     "state": "UNADJUDICABLE_CALIBER", "median": 3.0,
                     "spread": 1.0, "margin": 0.0, "line": 3}}},
                {"start": "2019-01-01", "median_years": 8, "median_cagr_pct": 9.7,
                 "median_sharpe": 1.0, "median_maxdd_pct": -12.56,
                 "adjudication": {"years_for_half": {
                     "state": "FAIL", "median": 2.0, "spread": 0.0,
                     "margin": 1.0, "line": 3}}},
            ]}, fw_, ensure_ascii=False)
    fw1 = build(receipts=[(pg_elected, "phase_gate")], root=tmp,
                elected="years_for_half")
    win = fw1["window_sensitivity"] or {}
    check("window block re-derived from the receipt", win.get("reading"),
          "fails_where_it_can_be_judged")
    check("window sentence counts exactly what it read",
          "1 fail/1 undecidable/0 pass over 2 starts" in win.get("sentence", ""), True)
    check("window sentence says it decides nothing",
          "decides nothing" in win.get("sentence", ""), True)
    check("window sentence prints the widest start it priced",
          "(widest start 2013-01-01 cagr 8.060% maxdd -16.900" in win.get("sentence", ""),
          True)
    check("window note reaches the operator summary",
          win["sentence"] in summary_line(fw1), True)
    check("a window note can never turn a refusal into a pass",
          fw1["verdict"], "NO_CANDIDATE_PASSES_CALENDAR")
    check("a ruler with no window reading is named, not guessed",
          build(receipts=[(pg_elected, "phase_gate")], root=tmp,
                elected="effective_years")["window_sensitivity"]["reading"],
          "ruler_not_on_record")
    check("no elected ruler -> no window sentence at all",
          build(receipts=[(pg_elected, "phase_gate")], root=tmp,
                elected=None)["window_sensitivity"], None)
    tmp2 = tempfile.mkdtemp(prefix="supplycal-nowin-")
    nowin = build(receipts=[(yg, "year_gate")], root=tmp2,
                  elected="years_for_half")
    check("missing window receipt prints nothing and says why",
          (nowin["window_sensitivity"], nowin["window_sensitivity_error"]),
          (None, "absent"))
    check("missing window receipt adds no clause to the summary",
          "window:" in summary_line(nowin), False)

    # r1435: the half-year note. It must name the book the board carries, say who supplied
    # the half, and never be able to change the verdict.
    half_path = os.path.join(tmp, "results", "etf_book_half_year_provenance.json")
    os.makedirs(os.path.dirname(half_path), exist_ok=True)
    with io.open(half_path, "w", encoding="utf-8") as fh_:
        json.dump({
            "evidence_cutoff": "2026-11-06",
            "books": [
                {"book": "OTHER_BOOK",
                 "aggregate": {"direction": "early", "years_for_half_median": 2,
                               "dominant_years": ["2020"]},
                 "sentence": "OTHER_BOOK: half supplied by 2020 -> early"},
                {"book": "book_a",
                 "aggregate": {"direction": "one_year", "years_for_half_median": 1,
                               "dominant_years": ["2025"]},
                 "sentence": "book_a: half supplied by 2025 -> one_year"},
            ]}, fh_, ensure_ascii=False)
    fh1 = build(receipts=[(pg_elected, "phase_gate")], root=tmp, elected="years_for_half")
    hb = fh1["half_year"] or {}
    check("half-year block names the book the board carries",
          hb.get("book"), "book_a")
    check("half-year block says that book is a real candidate",
          hb.get("book_is_a_candidate"), True)
    check("half-year sentence quotes the receipt, not a default",
          (hb.get("sentence") or "").startswith(
              "half_year: book_a: half supplied by 2025"), True)
    check("half-year sentence says it decides nothing",
          "decides nothing" in (hb.get("sentence") or ""), True)
    check("half-year note reaches the operator summary",
          (hb.get("sentence") or "") in summary_line(fh1), True)
    check("a half-year note can never turn a refusal into a pass",
          fh1["verdict"], "NO_CANDIDATE_PASSES_CALENDAR")
    check("no elected ruler -> no half-year sentence at all",
          build(receipts=[(pg_elected, "phase_gate")], root=tmp,
                elected=None)["half_year"], None)
    nohalf = build(receipts=[(yg, "year_gate")], root=tmp2, elected="years_for_half")
    check("missing half-year receipt prints nothing and says why",
          (nohalf["half_year"], nohalf["half_year_error"]), (None, "absent"))
    check("missing half-year receipt adds no clause to the summary",
          "half_year:" in summary_line(nohalf), False)

    # r1657: the third word has to say WHY it is the third word. Three cases,
    # each forced by a fixture that differs only in the numbers that carry the
    # answer -- a leg that only checks the live face would pass if the
    # classifier quietly returned one word for all of them.
    check("spread wider than margin -> noise, not disagreement",
          undecidable_because({"state": "UNADJUDICABLE_PHASE", "spread_pp": 9.0,
                               "margin_pp": 8.0, "median_top2_share": 0.79,
                               "phase_verdicts": ["CONDITIONAL", "CONDITIONAL"]}),
          "phase_spread_wider_than_margin")
    check("phases that disagree outrank the spread comparison",
          undecidable_because({"state": "UNADJUDICABLE_PHASE", "spread_pp": 9.0,
                               "margin_pp": 8.0, "median_top2_share": 0.79,
                               "phase_verdicts": ["ADMIT", "CONDITIONAL"]}),
          "phases_disagree_on_verdict")
    check("a third word without a top-2 share says so",
          undecidable_because({"state": "UNADJUDICABLE_PHASE",
                               "phase_verdicts": []}), "no_top2_share")
    check("a third word with numbers that do not explain it is not guessed",
          undecidable_because({"state": "UNADJUDICABLE_PHASE", "spread_pp": 1.0,
                               "margin_pp": 8.0, "median_top2_share": 0.79,
                               "phase_verdicts": ["CONDITIONAL"]}), "not_recorded")
    check("an adjudicated row has no 'why' at all",
          undecidable_because({"state": "CONDITIONAL", "spread_pp": 9.0,
                               "margin_pp": 8.0}), None)
    # ... and the word reaches the sentence an operator reads, not just the JSON.
    pg_split = write("phase_split.json", {
        "asof": "2026-11-14T00:00:00+0800",
        "summary": {"B": {"state": "UNADJUDICABLE_PHASE", "spread_pp": 21.0,
                          "margin_pp": 11.0, "median_top2_share": 0.82}},
        "books": [{"book": "B", "phase_rows": [
            {"start": "2020-01-01", "verdict": "ADMIT", "top2_share": 0.92,
             "failing_checks": []},
            {"start": "2020-01-08", "verdict": "CONDITIONAL", "top2_share": 0.71,
             "failing_checks": ["Y4_top2_share"]}]}]})
    fsplit = build(receipts=[(pg_split, "phase_gate")], root=tmp, elected=None)
    check("the disagreement reaches the operator's sentence",
          "the phases do not agree" in summary_line(fsplit), True)
    check("the row carries the word, not only the sentence",
          (fsplit["candidates"][0] or {}).get("undecidable_because"),
          "phases_disagree_on_verdict")

    print("selftest %d/%d PASS" % (ok[0], ok[1]))
    return 0 if ok[0] == ok[1] else 1


def check_published(path=None):
    """Re-derive the verdict from the published rows (falsifiability leg)."""
    path = path or OUT_JSON
    if not os.path.exists(path):
        print("supply_calendar_face: no published face at %s" % path)
        return 2
    with io.open(path, encoding="utf-8") as f:
        d = json.load(f)
    want = verdict_of(d.get("candidates") or [],
                      d.get("receipts_unreadable") or [])
    problems = []
    if d.get("verdict") != want:
        problems.append("verdict %r != recomputed %r" % (d.get("verdict"), want))
    for r in d.get("candidates") or []:
        if r.get("pass") != (r.get("state") == PASS_WORD):
            problems.append("%s: pass flag %r != state %r"
                            % (r.get("candidate"), r.get("pass"), r.get("state")))
        # r1432: the printed refusal reason must re-derive from the row itself and
        # the elected ruler the face published -- a hard-coded sentence is red.
        want_reason = elected_reason(r, d.get("elected_ruler")) or {}
        if (r.get("elected_reason") or {}) != want_reason:
            problems.append("%s: elected_reason %r != recomputed %r"
                            % (r.get("candidate"), r.get("elected_reason"), want_reason))
        if (r.get("elected_reason") or {}).get("word") == "refuse" and r.get("pass"):
            problems.append("%s: a refusal sentence on a passing candidate"
                            % r.get("candidate"))
    want_win, win_err = window_sensitivity(d.get("elected_ruler"))
    if (d.get("window_sensitivity") or None) != (want_win or None):
        problems.append("window_sensitivity does not re-derive from the receipt "
                        "(a hand-written window clause is red)")
    if (d.get("window_sensitivity_error") or "") != (win_err or "") and want_win is None:
        problems.append("window_sensitivity_error %r != %r"
                        % (d.get("window_sensitivity_error"), win_err))
    # r1435: the half-year note must re-derive from its own receipt under the elected
    # ruler -- a hand-typed "this is where the money came from" sentence is red.
    want_half, half_err = half_year(d.get("elected_ruler"),
                                    candidates=tuple(r.get("candidate") or ""
                                                     for r in d.get("candidates") or []))
    if (d.get("half_year") or None) != (want_half or None):
        problems.append("half_year does not re-derive from the receipt "
                        "(a hand-written year-provenance clause is red)")
    if (d.get("half_year_error") or "") != (half_err or "") and want_half is None:
        problems.append("half_year_error %r != %r" % (d.get("half_year_error"), half_err))
    # r1837: a discarded reading must carry its own word -- a bare path is the
    # defect this face was fixed for, and it must not be typeable back in. The
    # admission list is re-derived from the rows, and the printed page must
    # agree with both (the lost ADMIT is exactly what a reader came for).
    for r in d.get("candidates") or []:
        for s in r.get("superseded_receipts") or []:
            if isinstance(s, str):
                problems.append("%s: discarded reading recorded as a bare path"
                                % r.get("candidate"))
            elif not s.get("state"):
                problems.append("%s: discarded reading carries no state word"
                                % r.get("candidate"))
    want_adm = superseded_admissions(d.get("candidates") or [])
    if (d.get("superseded_admissions") or []) != want_adm:
        problems.append("superseded_admissions %r != re-derived %r"
                        % (d.get("superseded_admissions"), want_adm))
    md_path = path.replace(".json", ".md") if path.endswith(".json") else None
    if md_path and os.path.exists(md_path):
        with io.open(md_path, encoding="utf-8") as fh:
            page = fh.read()
        for r in d.get("candidates") or []:
            for w in superseded_words(r):
                if w not in page:
                    problems.append("%s: the page does not print its discarded "
                                    "reading %r" % (r.get("candidate"), w))
        if want_adm and DISCARDED_ADMISSION_MARK not in page:
            problems.append("the page carries a discarded ADMIT without saying so")
        if not want_adm and DISCARDED_ADMISSION_MARK in page:
            problems.append("the page claims a discarded ADMIT the rows do not carry")
    if problems:
        print("supply_calendar_face: FAIL " + "; ".join(problems))
        return 1
    print("supply_calendar_face: check OK (%s)" % want)
    return 0


def main(argv):
    if "--selftest" in argv:
        return _selftest()
    if "--check" in argv:
        return check_published()
    if "run" in argv or len(argv) <= 1:
        face = build()
        face["generated"] = __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z")
        with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
            json.dump(face, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        write_md(face, OUT_MD)
        print("supply_calendar_face: %s" % summary_line(face))
        return 0
    print(__doc__.strip().splitlines()[0])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))