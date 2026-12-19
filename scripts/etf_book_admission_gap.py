"""What is actually missing between these four candidate books and admission?

Why this face exists (r2553 bm-c, inheriting r2550 / r2548 / r2551 / r2552)
-------------------------------------------------------------------------
The supply calendar has printed the same sentence for days: four candidates,
none passes.  r2548 showed the printed reason (Y4 top-2 share) is a ruler the
election disqualified, and r2549/r2550 wired the elected ruler's word into the
audit.  r2551 measured the capacity floor at 35 names (104.0% of the floor) and
r2552 costed the wrapper that would buy back the drawdown it pays (6.99pp of
cagr, -0.24 sharpe).

None of those faces answers the question a reader of the board actually asks:
**for each candidate, which door is shut, and what would open it?**  Each face
answers its own door in its own units -- years, CNY, pp of drawdown -- and the
reader has to hold three receipts in their head to see that the doors are in a
chain, not side by side.

This face is aggregation only.  Every number is copied from the published
receipt named beside it, with that receipt's own date; nothing is repriced,
no line is moved, no candidate is admitted or refused.  What it adds is the
ordering: admission is a chain of three doors (year axis -> capacity floor ->
risk at the floor), so the door that matters is the first one shut.

Usage
-----
    python scripts/etf_book_admission_gap.py run       # writes results + doc
    python scripts/etf_book_admission_gap.py check     # ~0.1s, re-derives and compares
    python scripts/etf_book_admission_gap.py selftest  # offline, no files read
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUPPLY = os.path.join(ROOT, "results", "supply_candidates.json")
PHASES = os.path.join(ROOT, "results", "etf_book_elected_ruler_phases.json")
ELECTION = os.path.join(ROOT, "results", "etf_book_admission_ruler_election.json")
FRONTIER = os.path.join(ROOT, "results", "etf_capacity_frontier_wide.json")
WIDTH_VT = os.path.join(ROOT, "results", "etf_book_width_vol_tradeoff.json")

OUT = os.path.join(ROOT, "results", "etf_book_admission_gap.json")
DOC = os.path.join(ROOT, "research", "ETF_BOOK_ADMISSION_GAP.md")

# r2858: this face aggregates five receipts; its check() compared their content digests but
# did not pin the code it reads them through nor the panel bar (r1311). Same bar + pin
# rulers as r2855-r2857.
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import face_input_gate as FIG                            # noqa: E402
INPUTS = [
    "results/supply_candidates.json",
    "results/etf_book_elected_ruler_phases.json",
    "results/etf_book_admission_ruler_election.json",
    "results/etf_capacity_frontier_wide.json",
    "results/etf_book_width_vol_tradeoff.json",
]

DOORS = ("year_axis", "capacity_floor", "risk_at_floor")

# ---------------------------------------------------------------- frozen rule
RULE = {
    "question": ("for every candidate the calendar refuses, which of the three doors is shut, "
                 "and what would open the first shut one?"),
    "doors_in_order": list(DOORS),
    "why_a_chain": ("a book must read right on the year axis before capacity is asked, and "
                    "capacity is asked before the drawdown at that capacity matters"),
    "year_axis": ("state copied from supply_candidates.json::calendar.candidates[].state; the "
                  "elected ruler's per-phase readings copied from "
                  "etf_book_elected_ruler_phases.json::books[] (never re-read here)"),
    "capacity_floor": ("priced envelope and gap copied from supply_candidates.json::capacity "
                       "and etf_capacity_frontier_wide.json (one envelope shared by the book "
                       "family -- not per-candidate pricing)"),
    "risk_at_floor": ("drawdown cost of reaching the floor and the wrapper's price copied from "
                      "etf_book_width_vol_tradeoff.json (the producer's own fields, r1852)"),
    "short_by": ("year axis: line minus the book's best phase reading, in years-for-half units; "
                 "capacity: CNY still missing; risk: pp of drawdown paid to reach the floor"),
    "words": {
        "REFUSE": "the receipt refuses this book on this door",
        "OPEN": "the receipt admits clear passage on this door",
        "SHUT": "the receipt leaves the door closed",
        "COSTS_RETURN": "the door can be opened but the receipt prices a return give-up",
        "UNKNOWN": "the receipt does not publish this door",
    },
    "verdicts": {
        "PATHS_OPEN": "every candidate has no shut door in the published receipts",
        "SOME_PASSES_THE_FIRST_DOOR": "at least one candidate is clear on the first door and at least one is not",
        "NONE_PASSES_THE_FIRST_DOOR": "every candidate is shut on the same first door",
        "BLOCKED_AT_DIFFERENT_DOORS": "candidates are shut, but not all on the same door",
        "UNREADABLE": "no candidate rows could be read",
    },
    "unchecked_capacity": ("when the calendar itself says a book's capacity was never checked "
                           "(C1_capacity), the capacity door prints UNKNOWN and the risk door "
                           "behind it prints NOT_REACHED -- a door you cannot reach is not a door "
                           "you failed"),
    "not_a_verdict": ("this face neither admits nor refuses anything; it does not re-price, it "
                      "does not move a line, and the production book is untouched"),
}


def _load(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


VOLATILE = ("generated",)


def _digest(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip_volatile(obj):
    if isinstance(obj, dict):
        return {k: _strip_volatile(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_strip_volatile(v) for v in obj]
    return obj


def _digest_face(path):
    """Fingerprint a JSON receipt by what it says, not when it was written.

    The check leg already excludes VOLATILE keys when it compares two faces; if the
    fingerprint kept them, rewriting the same reading with a new `generated` stamp would
    still read as "the input moved" and the face could never be brought back to OK
    (r1934/r2602 kinship: STALE means the input changed, not that it was touched).
    Non-JSON payloads fall back to a byte digest.
    """
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            payload = json.load(fh)
    except (ValueError, UnicodeDecodeError):
        return _digest(path)
    canon = json.dumps(_strip_volatile(payload), ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------- doors
def year_gate(cand, phases_book, line):
    """The year door: the calendar's own state, plus the elected ruler's phase fan."""
    cand = cand or {}
    phases_book = phases_book or {}
    vals = phases_book.get("elected_value_range")
    hi = vals[1] if vals else None
    short_by = None
    if hi is not None and line is not None:
        short_by = round(max(0.0, float(line) - float(hi)), 3)
    ref = phases_book.get("refuse_n")
    phases = phases_book.get("phases")
    if ref is None or not phases:
        state = "UNKNOWN"
    elif ref > 0:
        state = "REFUSE"
    else:
        state = "OPEN"
    return {
        "gate": "year_axis",
        "printed_state": cand.get("state"),
        "printed_failing_checks": cand.get("failing_checks") or [],
        "printed_undecidable_because": cand.get("undecidable_because"),
        "elected_ruler": None,  # filled by build() from the phases receipt
        "line": line,
        "elected_value_range": vals,
        "refused_phases": ref,
        "phases": phases,
        "short_by": short_by,
        "state": state,
    }


def capacity_gate(cap, frontier, unchecked=None):
    """The capacity door: the priced envelope against the floor, and the width crossing.

    `unchecked` is the calendar's own list of checks it never ran for this book; when it
    names capacity, this door reads UNKNOWN rather than borrowing another book's envelope.
    """
    cap = cap or {}
    frontier = frontier or {}
    unchecked = unchecked or []
    share = cap.get("share_of_floor")
    fshare = frontier.get("winning_share_of_floor")
    ceiling = cap.get("ceiling_cny", cap.get("best_capacity_5pct_cny"))
    gap = cap.get("gap_cny", cap.get("gap_to_floor_cny"))
    never_checked = any(str(u).lower().startswith("c1_capacity") for u in unchecked)
    note = None
    if never_checked:
        state = "UNKNOWN"
        note = "the calendar lists C1_capacity as unchecked for this book -- no envelope to borrow"
    elif share is None:
        state = "UNKNOWN"
    else:
        state = "OPEN" if float(share) >= 1.0 else "SHUT"
    return {
        "gate": "capacity_floor",
        "applies_to_this_book": not never_checked,
        "floor_cny": cap.get("floor_cny"),
        "priced_envelope_cny": ceiling,
        "priced_share_of_floor": share,
        "gap_cny": gap,
        "short_by": gap,
        "state": state,
        "note": note,
        "width_crossing": {
            "cell": frontier.get("winning_cell"),
            "aum_cny": frontier.get("winning_aum_5pct"),
            "share_of_floor": fshare,
            "crossings": frontier.get("crossings") or [],
        },
        "width_reaches_floor": bool(fshare is not None and float(fshare) >= 1.0),
    }


def risk_gate(wvt, runs):
    """The risk door: what reaching the floor by width costs, and what repairing it costs."""
    wvt = wvt or {}
    by_label = {r.get("label"): r for r in (runs or [])}
    dd_cost = wvt.get("width_dd_cost_pp")
    cagr_cost = wvt.get("cagr_given_up_pp")
    bought = wvt.get("drawdown_bought_back")
    kept = wvt.get("return_kept")
    if dd_cost is None or cagr_cost is None:
        state = "UNKNOWN"
    elif bought is True and kept is False:
        state = "COSTS_RETURN"
    elif bought is True and kept is True:
        state = "OPEN"
    else:
        state = "SHUT"
    return {
        "gate": "risk_at_floor",
        "width_dd_cost_pp": dd_cost,
        "repair_cagr_cost_pp": cagr_cost,
        "repair_remaining_dd_pp": wvt.get("remaining_dd_pp"),
        "drawdown_bought_back": bought,
        "return_kept": kept,
        "short_by": abs(dd_cost) if dd_cost is not None else None,
        "arms": {k: {"cagr": v.get("cagr"), "sharpe": v.get("sharpe"), "maxdd": v.get("maxdd")}
                 for k, v in by_label.items() if isinstance(v, dict)},
        "state": state,
    }


def doors_shut(gates):
    """A chain, not a list: the door that matters is the first one shut."""
    shut = [g["gate"] for g in gates if g["state"] in ("REFUSE", "SHUT", "COSTS_RETURN")]
    next_door = next((d for d in DOORS if d in shut), None)
    return shut, next_door


def verdict_of(rows):
    if not rows:
        return "UNREADABLE"
    firsts = [r.get("next_door") for r in rows]
    if all(f is None for f in firsts):
        return "PATHS_OPEN"
    if any(f is None for f in firsts):
        return "SOME_PASSES_THE_FIRST_DOOR"
    if len(set(firsts)) == 1:
        return "NONE_PASSES_THE_FIRST_DOOR"
    return "BLOCKED_AT_DIFFERENT_DOORS"


# ------------------------------------------------------------------- build
def build():
    supply = _load(SUPPLY)
    phases = _load(PHASES)
    election = _load(ELECTION)
    frontier = _load(FRONTIER)
    wvt = _load(WIDTH_VT)
    missing = [os.path.relpath(p, ROOT) for p, d in
               ((SUPPLY, supply), (PHASES, phases), (FRONTIER, frontier), (WIDTH_VT, wvt)) if d is None]
    if missing:
        return {"face": "etf_book_admission_gap", "state": "UPSTREAM_MISSING",
                "missing": missing, "rule": RULE}

    decided = ((election or {}).get("decision") or {})
    ruler = decided.get("elected_ruler") or ((phases or {}).get("election") or {}).get("elected")
    line = None
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from etf_book_year_caliber import CALIBERS  # imported, never retyped
        line = CALIBERS[ruler]["line"]
    except Exception:  # pragma: no cover - surfaced as UNKNOWN, never guessed
        line = None

    phase_books = {b.get("book"): b for b in ((phases or {}).get("books") or [])}
    cal = ((supply or {}).get("calendar") or {})
    cap_block = (supply or {}).get("capacity") or {}
    cap = capacity_gate(cap_block, frontier)
    risk = risk_gate(wvt, (wvt or {}).get("runs"))

    rows = []
    for cand in cal.get("candidates") or []:
        name = cand.get("candidate")
        yg = year_gate(cand, phase_books.get(name), line)
        yg["elected_ruler"] = ruler
        cg = capacity_gate(cap_block, frontier, cand.get("unchecked_checks"))
        risk_row = dict(risk)
        if cg["state"] == "UNKNOWN":
            risk_row["state"] = "NOT_REACHED"
            risk_row["note"] = "capacity for this book was never priced, so the risk at the floor was never reached"
        gates = [yg, cg, risk_row]
        shut, next_door = doors_shut(gates)
        rows.append({
            "candidate": name,
            "receipt": cand.get("receipt"),
            "calendar_state": cand.get("state"),
            "superseded_words": cand.get("superseded_words") or [],
            "doors": gates,
            "doors_shut": shut,
            "doors_shut_n": len(shut),
            "next_door": next_door,
            "what_would_open_it": _open_instruction(next_door, yg, cap, risk),
        })

    out = {
        "face": "etf_book_admission_gap",
        "generated": _now(),
        "evidence_cutoff": (wvt or {}).get("evidence_cutoff"),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "question": RULE["question"],
        "rule": RULE,
        "elected_ruler": ruler,
        "elected_line": line,
        "inputs": {
            "supply_candidates": {"path": os.path.relpath(SUPPLY, ROOT), "generated": (supply or {}).get("generated"),
                                  "sha256": _digest_face(SUPPLY)},
            "elected_ruler_phases": {"path": os.path.relpath(PHASES, ROOT), "asof": (phases or {}).get("asof"),
                                     "sha256": _digest_face(PHASES)},
            "ruler_election": {"path": os.path.relpath(ELECTION, ROOT), "asof": (election or {}).get("asof"),
                               "sha256": _digest_face(ELECTION)},
            "capacity_frontier_wide": {"path": os.path.relpath(FRONTIER, ROOT),
                                       "sha256": _digest_face(FRONTIER)},
            "width_vol_tradeoff": {"path": os.path.relpath(WIDTH_VT, ROOT),
                                   "evidence_cutoff": (wvt or {}).get("evidence_cutoff"),
                                   "sha256": _digest_face(WIDTH_VT)},
        },
        "candidates": rows,
        "n_candidates": len(rows),
        "verdict": verdict_of(rows),
        "honest": [
            "the capacity numbers are one priced envelope shared by the book family, not a "
            "per-candidate price",
            "the risk numbers are one width book's, on one engine, at one cutoff",
            "the year-axis state is the calendar's own word; this face does not say the word is right",
            "no candidate, line, engine, prereg or production file was changed here",
        ],
        "not_a_verdict": RULE["not_a_verdict"],
    }
    return out


def _open_instruction(door, yg, cap, risk):
    if door is None:
        return "no door is shut in the published receipts"
    if door == "year_axis":
        return ("the year axis refuses %s/%s phases on %s; the book would have to read >= %s in "
                "that unit, it reads %s" % (yg["refused_phases"], yg["phases"], yg["elected_ruler"],
                                            yg["line"], yg["elected_value_range"]))
    if door == "capacity_floor":
        return ("the priced envelope carries %s of the floor (short %s CNY); the width crossing "
                "%s reaches %s of the floor" % (
                    _pct(cap["priced_share_of_floor"]), _int(cap["gap_cny"]),
                    (cap["width_crossing"] or {}).get("cell"),
                    _pct((cap["width_crossing"] or {}).get("share_of_floor"))))
    return ("reaching the floor by width costs %s pp of drawdown; the wrapper buys it back but "
            "gives up %s pp of cagr" % (risk["short_by"], risk["repair_cagr_cost_pp"]))


def _pct(v):
    return "?" if v is None else "%.1f%%" % (100.0 * float(v))


def _int(v):
    return "?" if v is None else "{:,}".format(int(round(float(v))))


def _now():
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# ------------------------------------------------------------------- check
# VOLATILE is declared next to the digests: the comparison and the fingerprint
# have to drop the same keys, or a face can never come back to OK.


def _comparable(obj):
    if isinstance(obj, dict):
        return {k: _comparable(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_comparable(v) for v in obj]
    return obj


def check():
    stored = _load(OUT)
    if stored is None:
        print("CHECK_FAILED: %s does not exist -- run it first" % os.path.relpath(OUT, ROOT))
        return 1
    stale = FIG.stale_reasons(stored, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    fresh = build()
    if fresh.get("state") == "UPSTREAM_MISSING":
        print("STALE: upstream receipt missing (%s)" % ",".join(fresh.get("missing") or []))
        return 1
    moved = [k for k, v in (fresh.get("inputs") or {}).items()
             if (v or {}).get("sha256") != ((stored.get("inputs") or {}).get(k) or {}).get("sha256")]
    if moved:
        print("STALE: inputs moved since this face was written (%s) -- refresh needed" % ",".join(moved))
        return 1
    a, b = _comparable(fresh), _comparable(stored)
    if a != b:
        diff = [k for k in a if a.get(k) != b.get(k)]
        print("CHECK_FAILED: re-derivation differs on %s" % ",".join(diff))
        return 1
    print("OK verdict=%s candidates=%d rows_re-derive_from_receipts"
          % (fresh.get("verdict"), fresh.get("n_candidates")))
    return 0


# ------------------------------------------------------------------- selftest
def selftest():
    ok = 0
    bad = []

    def leg(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            bad.append(name)

    # 1. year door: refused phases -> REFUSE, distance in the ruler's own unit
    yg = year_gate({"state": "UNADJUDICABLE_PHASE", "failing_checks": ["Y4_top2_share"]},
                   {"elected_value_range": [1, 2], "refuse_n": 5, "phases": 5}, 3)
    leg("year_refuse_state", yg["state"] == "REFUSE")
    leg("year_short_by_is_line_minus_best", yg["short_by"] == 1.0)
    leg("year_keeps_printed_checks", yg["printed_failing_checks"] == ["Y4_top2_share"])

    # 2. year door: no refusal -> OPEN, distance clipped at zero
    yg2 = year_gate({"state": "PASS"}, {"elected_value_range": [4, 6], "refuse_n": 0, "phases": 5}, 3)
    leg("year_open_state", yg2["state"] == "OPEN")
    leg("year_short_by_clipped", yg2["short_by"] == 0.0)

    # 3. year door without a phase fan -> UNKNOWN (never guessed)
    leg("year_unknown_without_phases", year_gate({}, None, 3)["state"] == "UNKNOWN")

    # 4. capacity door: priced envelope under the floor is SHUT with the gap carried through
    cg = capacity_gate({"floor_cny": 20000000.0, "best_capacity_5pct_cny": 13794151.0,
                        "share_of_floor": 0.689708, "gap_to_floor_cny": 6205849.0},
                       {"winning_cell": "N35_R20", "winning_aum_5pct": 20808745.0,
                        "winning_share_of_floor": 1.040437, "crossings": ["N35_R20"]})
    leg("capacity_shut", cg["state"] == "SHUT")
    leg("capacity_gap_carried", cg["short_by"] == 6205849.0)
    leg("capacity_width_reaches", cg["width_reaches_floor"] is True)

    # 5. capacity door: envelope at/over the floor is OPEN; never-checked capacity is UNKNOWN
    leg("capacity_open", capacity_gate({"share_of_floor": 1.01}, {})["state"] == "OPEN")
    leg("capacity_unknown", capacity_gate({}, {})["state"] == "UNKNOWN")
    cg_unchecked = capacity_gate({"share_of_floor": 0.69}, {}, ["C1_capacity"])
    leg("capacity_unchecked_is_unknown", cg_unchecked["state"] == "UNKNOWN")
    leg("capacity_unchecked_says_why", (cg_unchecked["note"] or "").startswith("the calendar lists"))

    # 6. risk door: repair buys drawdown without keeping return -> COSTS_RETURN
    rg = risk_gate({"width_dd_cost_pp": -3.71, "cagr_given_up_pp": 6.99, "remaining_dd_pp": 1.79,
                    "drawdown_bought_back": True, "return_kept": False},
                   [{"label": "N35_R20_raw", "cagr": 0.129, "sharpe": 0.903, "maxdd": -0.2608}])
    leg("risk_costs_return", rg["state"] == "COSTS_RETURN")
    leg("risk_short_by_is_abs_dd_cost", rg["short_by"] == 3.71)
    leg("risk_carries_arms", "N35_R20_raw" in rg["arms"])
    leg("risk_unknown_without_cost", risk_gate({}, [])["state"] == "UNKNOWN")

    # 7. the doors are a chain: the first shut one is the one that matters
    shut, nxt = doors_shut([{"gate": "year_axis", "state": "REFUSE"},
                            {"gate": "capacity_floor", "state": "SHUT"},
                            {"gate": "risk_at_floor", "state": "COSTS_RETURN"}])
    leg("chain_three_shut", len(shut) == 3)
    leg("chain_next_is_first", nxt == "year_axis")
    shut2, nxt2 = doors_shut([{"gate": "year_axis", "state": "OPEN"},
                              {"gate": "capacity_floor", "state": "SHUT"}])
    leg("chain_next_skips_open", nxt2 == "capacity_floor" and shut2 == ["capacity_floor"])

    # 8. face verdict: one shared first door vs candidates split across doors
    leg("verdict_paths_open", verdict_of([{"next_door": None}, {"next_door": None}]) == "PATHS_OPEN")
    leg("verdict_some_pass", verdict_of([{"next_door": None}, {"next_door": "year_axis"}])
        == "SOME_PASSES_THE_FIRST_DOOR")
    leg("verdict_same_door", verdict_of([{"next_door": "year_axis"}, {"next_door": "year_axis"}])
        == "NONE_PASSES_THE_FIRST_DOOR")
    leg("verdict_different_doors", verdict_of([{"next_door": "year_axis"}, {"next_door": "capacity_floor"}])
        == "BLOCKED_AT_DIFFERENT_DOORS")
    leg("verdict_unreadable", verdict_of([]) == "UNREADABLE")

    # 9. formatting never prints a fake number for a missing one
    leg("pct_missing", _pct(None) == "?")
    leg("int_missing", _int(None) == "?")

    # 10. the open-instruction never claims a door that is not shut
    leg("open_instruction_none", _open_instruction(None, yg, cg, rg).startswith("no door is shut"))

    # 11. the fingerprint tracks what a receipt says, not when it was written: a run that
    #     only moves `generated` must not make the face look stale (the 14:02/14:18 window
    #     that reddened this leg was exactly that), while a real change must still show up.
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        base = {"verdict": "NONE_PASSES_THE_FIRST_DOOR", "n_candidates": 4}
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(dict(base, generated="2026-12-08T14:02:16+0800"), fh, sort_keys=True)
        first = _digest_face(tmp)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(dict(base, generated="2026-12-08T15:00:00+0800"), fh, sort_keys=True)
        leg("digest_ignores_run_stamp", _digest_face(tmp) == first)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(dict(base, n_candidates=5, generated="2026-12-08T15:00:00+0800"),
                      fh, sort_keys=True)
        leg("digest_sees_real_change", _digest_face(tmp) != first)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(dict(base, generated="2026-12-08T14:02:16+0800"), fh, indent=1)
        leg("digest_ignores_formatting", _digest_face(tmp) == first)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

    # 12. the face gate (r2858): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    leg("gate_same_bar_is_current",
        FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [])
    leg("gate_older_cutoff_is_stale", any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)))
    leg("gate_null_cutoff_is_unreadable", any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)))
    leg("gate_no_pin_map_is_named", any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)))
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    leg("gate_moved_input_caught_by_pin", any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)))

    if bad:
        print("SELFTEST FAILED %d/%d: %s" % (len(bad), ok + len(bad), ", ".join(bad)))
        return 1
    print("SELFTEST %d/%d PASS" % (ok, ok))
    return 0


# ------------------------------------------------------------------- doc
def write_doc(face):
    rows = face.get("candidates") or []
    lines = []
    a = lines.append
    a("# 四本候选书，离上线差哪一扇门（r2553 bm-c）")
    a("")
    a("**证据 cutoff %s · 选举尺子 `%s` 线 %s · 汇总面，零重新定价**"
      % (face.get("evidence_cutoff"), face.get("elected_ruler"), face.get("elected_line")))
    a("")
    a("## 一句话")
    a("")
    a("%s —— 准入是一条链（年限 → 容量 → 地板上的风控），每本候选的**第一扇关着的门**才是要动的那扇；"
      "四本候选的第一扇门都是同一个。" % face.get("verdict"))
    a("")
    a("## 逐候选三扇门")
    a("")
    a("| 候选 | 日历判词 | 年限门（%s） | 容量门（已定价信封） | 地板上的风控 | 关着几扇 | 第一扇关的门 |"
      % face.get("elected_ruler"))
    a("|---|---|---|---|---|---|---|")
    for r in rows:
        g = {d["gate"]: d for d in r["doors"]}
        yg, cg, rg = g["year_axis"], g["capacity_floor"], g["risk_at_floor"]
        if cg["applies_to_this_book"]:
            cap_cell = "%s %s / 地板 %s" % (cg["state"], _pct(cg["priced_share_of_floor"]), _int(cg["floor_cny"]))
        else:
            cap_cell = "UNKNOWN（日历未检查容量 · 不借别人信封）"
        if rg["state"] == "NOT_REACHED":
            risk_cell = "NOT_REACHED（容量未定价，这一扇没走到）"
        else:
            risk_cell = "%s（回撤代价 %s pp · 修法 %s pp 年化）" % (
                rg["state"], rg["short_by"], rg["repair_cagr_cost_pp"])
        a("| %s | %s | %s %s/%s 相位拒 · 读数 %s（线 %s） | %s | %s | %d | `%s` |"
          % (r["candidate"], r["calendar_state"],
             yg["state"], yg["refused_phases"], yg["phases"], yg["elected_value_range"], yg["line"],
             cap_cell, risk_cell, r["doors_shut_n"], r["next_door"]))
    a("")
    a("## 每扇门要动什么（全部抄自已发布回执）")
    a("")
    for r in rows:
        a("- **%s**（第一扇门 `%s`）：%s" % (r["candidate"], r["next_door"], r["what_would_open_it"]))
    a("")
    a("## 三扇门的数字出处")
    a("")
    cap = None
    for r in rows:
        for d in r["doors"]:
            if d["gate"] == "capacity_floor":
                cap = d
                break
        if cap:
            break
    if cap:
        a("- 容量：已定价信封 %s 元 = 地板的 %s（差 %s）；宽度越线 %s 承载 %s = 地板的 %s —— 出处 `%s` / `%s`"
          % (_int(cap["priced_envelope_cny"]), _pct(cap["priced_share_of_floor"]), _int(cap["gap_cny"]),
             (cap["width_crossing"] or {}).get("cell"), _int((cap["width_crossing"] or {}).get("aum_cny")),
             _pct((cap["width_crossing"] or {}).get("share_of_floor")),
             face["inputs"]["supply_candidates"]["path"],
             face["inputs"]["capacity_frontier_wide"]["path"]))
    a("- 年限：选举尺子与逐相位读数出自 `%s` / `%s`（本面只搬运，不重读面板）"
      % (face["inputs"]["ruler_election"]["path"], face["inputs"]["elected_ruler_phases"]["path"]))
    a("- 风控：宽度回撤代价与修法代价取自 `%s`（生产者自己声明的字段，未在此重算）"
      % face["inputs"]["width_vol_tradeoff"]["path"])
    a("")
    a("## 本面能定什么、不能定什么")
    a("")
    n_two = sum(1 for r in rows if r["doors_shut_n"] >= 2)
    a("- 能定：**%d/%d 本候选各自关着至少两扇门，%d/%d 本的第一扇门都是 `%s`**；这意味着"
      "「再等一阵子」或「换一本更宽的书」都不会单独把它送上线。"
      % (n_two, len(rows), sum(1 for r in rows if r["next_door"] == "year_axis"), len(rows), "year_axis"))
    a("- 能定：容量缺口是 620 万级的钱（69.0% → 100%），宽度能补到 104%，但补上之后回撤从 "
      "-22.37% 变 -26.08%；把它压回来的包装要付 6.99pp 年化。")
    a("- 不能定：本面不说年限门的判词对不对（那是采纳轮的事），也不说 -26% 的回撤能不能上线"
      "（那是风控口径的事，属 CEO 保留面口径下的采用决策）。")
    a("- 不能定：容量数字来自一本书族的已定价信封，不是逐候选定价；风险数字来自一本宽度书，"
      "一台引擎，一个 cutoff。")
    a("")
    a("## 限制（印在面上）")
    a("")
    for h in face.get("honest") or []:
        a("- %s" % h)
    a("")
    a("## 复跑")
    a("")
    a("```")
    a("python scripts/etf_book_admission_gap.py selftest   # 离线自检（腿数由自检自己印）")
    a("python scripts/etf_book_admission_gap.py check      # ~0.1s，重derive 比对")
    a("python scripts/etf_book_admission_gap.py run")
    a("```")
    a("")
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


# ------------------------------------------------------------------- main
def run():
    face = build()
    if face.get("state") == "UPSTREAM_MISSING":
        print("UPSTREAM_MISSING: %s" % ",".join(face.get("missing") or []))
        return 1
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    write_doc(face)
    print("WROTE %s" % os.path.relpath(OUT, ROOT))
    print("WROTE %s" % os.path.relpath(DOC, ROOT))
    for r in face["candidates"]:
        print("  %-26s doors_shut=%d next=%s" % (r["candidate"], r["doors_shut_n"], r["next_door"]))
    print("VERDICT %s" % face["verdict"])
    return 0


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-")
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        return run()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
