"""One of the page's expectation rows failed its own control arm -- on paper from a week ago.

`etf_book_band_ruler.json` carries three identity arms: the ticket's book and the card's
band, each re-priced on its own ruler, must land on the number the operator page prints.
On 2026-12-08 the ticket arm failed by 0.13 pp (measured 12.07 vs published 11.94) against
a frozen tolerance of 0.125 pp -- five thousandths of a point over the line -- and a failed
identity arm refuses to quote every dial price in that face.

The obvious reading is "one of the two engines is wrong". This face asks the cheaper
question first: are the two sides even looking at the same sheet of paper?

The band ruler records the numbers it compared against under `published_faces` -- a
snapshot it took from `docs/live_book/LIVE-BOOK-<day>.json` when it ran (19:47). The page
is re-derived several times a day (21:35 is a later one). So the arm can fail because the
page moved after the snapshot, in which case:

    the measurement is right      (confirmed by a third engine: the ticket's own metrics)
    the live page is right        (it now prints the measured number)
    the snapshot in the face is old (it is the only thing that disagrees)

and re-running the face clears the red without changing a single number in either engine.

Verdicts (top-level `verdict.state`):

  AWAITING_INPUTS                the face, the page it names, or the ticket is missing;
                                 nothing is invented
  SNAPSHOT_ON_ANOTHER_BAR        the live page is priced on a different bar than the
                                 snapshot -- that is a feed lag, a different disease
  SNAPSHOT_MATCHES_LIVE          the page still prints the snapshot: the arm's red is real
  SNAPSHOT_BEHIND_PAGE           the page moved and every arm passes against it: the red
                                 is a stale snapshot, cleared by a refresh, no engine wrong
  PAGE_MOVED_IDENTITY_STILL_FAILS
                                 the page moved but an arm still fails against it: a real
                                 defect survives the refresh

`check` re-reads the live page and shouts STALE when the page has moved since this face was
written (r1934/r2475: a check that only re-verifies its own snapshot can never say "the
world moved"), and only reports CHECK FAILED when the stored face contradicts itself.

Usage:
    python scripts/etf_book_band_ruler_staleness.py run
    python scripts/etf_book_band_ruler_staleness.py check
    python scripts/etf_book_band_ruler_staleness.py selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE_JSON = os.path.join(ROOT, "results", "etf_book_band_ruler.json")
OUT_JSON = os.path.join(ROOT, "results", "etf_book_band_ruler_staleness.json")
TICKET_GLOB_DIR = os.path.join(ROOT, "results", "etf_book_order")

TICKET_ROW_PREFIX = "5 名·可执行单口径"
CARD_ROW_PREFIX = "12 名·8% 波动目标"

CRITERIA = {
    "moved_pp": 0.0,
    "identity_tol_pp_fallback": 0.125,
    "verdict_rule": (
        "SNAPSHOT_ON_ANOTHER_BAR iff the live page's priced_bar differs from the snapshot's; "
        "else AWAITING_INPUTS iff an input is missing; else SNAPSHOT_MATCHES_LIVE iff no "
        "compared number moved; else SNAPSHOT_BEHIND_PAGE iff every identity arm passes "
        "against the live page; else PAGE_MOVED_IDENTITY_STILL_FAILS."),
    "arms": "the three arms the band ruler froze: ticket 2024+, card full window, card 2024+",
    "frozen": "thresholds written before the first run; the tolerance is read off the band "
              "ruler's own criteria, never re-chosen here",
}


# ---------------------------------------------------------------- io
def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:12]


def _pp(x):
    return None if x is None else round(float(x), 4)


def _row_by_prefix(rows, prefix):
    """A page row is found by its label, never by its position."""
    for key, row in (rows or {}).items():
        if str(key).startswith(prefix):
            return key, row
    return None, None


# ---------------------------------------------------------------- read both sides
def read_snapshot(face):
    pub = face.get("published_faces") or {}
    rows = pub.get("rows") or []
    tick_row = next((r for r in rows if str(r.get("label") or "").startswith(TICKET_ROW_PREFIX)),
                    None)
    card_row = next((r for r in rows if str(r.get("label") or "").startswith(CARD_ROW_PREFIX)),
                    None)
    return {
        "source": pub.get("source"),
        "priced_bar": pub.get("priced_bar"),
        "values": {
            "ticket_full_pp": _pp((tick_row or {}).get("full")),
            "ticket_oos_pp": _pp(pub.get("ticket_oos") if pub.get("ticket_oos") is not None
                                 else (tick_row or {}).get("oos")),
            "card_full_pp": _pp(pub.get("card_full") if pub.get("card_full") is not None
                                else (card_row or {}).get("full")),
            "card_oos_pp": _pp(pub.get("card_oos") if pub.get("card_oos") is not None
                               else (card_row or {}).get("oos")),
        },
        "labels_found": {"ticket": bool(tick_row), "card": bool(card_row)},
    }


def read_live(page_doc):
    rows = page_doc.get("backtest_band") or {}
    tick_key, tick = _row_by_prefix(rows, TICKET_ROW_PREFIX)
    card_key, card = _row_by_prefix(rows, CARD_ROW_PREFIX)
    return {
        "priced_bar": str(page_doc.get("priced_bar") or "")[:10] or None,
        "generated_for_date": page_doc.get("generated_for_date"),
        "values": {
            "ticket_full_pp": _pp(((tick or {}).get("full") or {}).get("cagr_pct")),
            "ticket_oos_pp": _pp(((tick or {}).get("oos") or {}).get("cagr_pct")),
            "card_full_pp": _pp(((card or {}).get("full") or {}).get("cagr_pct")),
            "card_oos_pp": _pp(((card or {}).get("oos") or {}).get("cagr_pct")),
        },
        "labels_found": {"ticket": bool(tick), "card": bool(card)},
        "ticket_label": tick_key,
        "card_label": card_key,
    }


def read_ticket_engine(bar):
    """The ticket's own metrics -- an engine that is not the band ruler."""
    if not bar:
        return {"available": False, "why": "no priced bar"}
    path = os.path.join(TICKET_GLOB_DIR, "TICKET-%s.json" % bar)
    if not os.path.exists(path):
        return {"available": False, "why": "no %s" % os.path.basename(path)}
    doc = _load(path)
    book = ((doc.get("metrics") or {}).get("book") or {})
    cagr = book.get("cagr")
    return {"available": cagr is not None,
            "path": os.path.relpath(path, ROOT).replace(os.sep, "/"),
            "as_of": doc.get("as_of"),
            "evidence_cutoff": doc.get("evidence_cutoff"),
            "cagr_pp": None if cagr is None else round(float(cagr) * 100.0, 4),
            "bars": book.get("bars")}


# ---------------------------------------------------------------- the arithmetic
def compare(snapshot, live):
    """Every number the arms read, side by side. `moved_pp` is live - snapshot."""
    out = []
    for key, what in (("ticket_full_pp", "row 1 · full window"),
                      ("ticket_oos_pp", "row 1 · 2024+"),
                      ("card_full_pp", "row 3 · full window"),
                      ("card_oos_pp", "row 3 · 2024+")):
        s, lv = snapshot["values"].get(key), live["values"].get(key)
        out.append({"what": what, "key": key, "snapshot_pp": s, "live_pp": lv,
                    "moved_pp": (None if (s is None or lv is None)
                                 else round(lv - s, 4))})
    return out


def arms_on(identity, published, tol):
    """Re-run the three frozen arms against one set of published numbers."""
    out = []
    for label, arm in (identity or {}).items():
        measured = arm.get("measured_pp")
        if "ticket 2024+" in label:
            pub = published.get("ticket_oos_pp")
        elif "card full window" in label:
            pub = published.get("card_full_pp")
        elif "card 2024+" in label:
            pub = published.get("card_oos_pp")
        else:
            pub = None
        delta = None if (measured is None or pub is None) else round(measured - pub, 4)
        out.append({"arm": label, "measured_pp": measured, "published_pp": pub,
                    "delta_pp": delta,
                    "pass": (None if delta is None else abs(delta) <= tol)})
    return out


def decide(rows, snapshot, live, arms_live, arms_snapshot, tol):
    if not snapshot.get("source") or not live.get("values"):
        return {"state": "AWAITING_INPUTS",
                "why": "the band ruler's snapshot or the page it names is not readable; "
                       "no verdict is invented from a missing side",
                "criteria": CRITERIA["verdict_rule"]}
    if snapshot.get("priced_bar") and live.get("priced_bar") and \
            str(snapshot["priced_bar"])[:10] != str(live["priced_bar"])[:10]:
        return {"state": "SNAPSHOT_ON_ANOTHER_BAR",
                "why": "the snapshot was taken on %s, the page now prices %s -- a feed lag, "
                       "not a broken arm" % (snapshot["priced_bar"], live["priced_bar"]),
                "criteria": CRITERIA["verdict_rule"]}
    moved = [r for r in rows if r.get("moved_pp") not in (None, 0.0)]
    if not moved:
        return {"state": "SNAPSHOT_MATCHES_LIVE",
                "why": "the page still prints every number the snapshot holds; the arm's red "
                       "is real and none of it is staleness",
                "criteria": CRITERIA["verdict_rule"]}
    still = [a for a in arms_live if a.get("pass") is False]
    if still:
        return {"state": "PAGE_MOVED_IDENTITY_STILL_FAILS",
                "why": "the page moved (%d number(s)) but %d arm(s) still fail against it: a "
                       "defect survives the refresh"
                       % (len(moved), len(still)),
                "failing_arms_on_live": [a["arm"] for a in still],
                "criteria": CRITERIA["verdict_rule"]}
    return {"state": "SNAPSHOT_BEHIND_PAGE",
            "why": ("the page moved on %d of 4 compared numbers (largest %+.2f pp) and every "
                    "arm passes against the live page at the frozen %.3f pp tolerance: the red "
                    "is the face's own snapshot, not either engine -- re-running the band "
                    "ruler clears it without changing a number"
                    % (len(moved), max(abs(r["moved_pp"]) for r in moved), tol)),
            "cleared_by_refresh": True,
            "criteria": CRITERIA["verdict_rule"]}


def build():
    t0 = time.time()
    doc = {"schema": "etf-book-band-ruler-staleness/v1",
           "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "script": "scripts/etf_book_band_ruler_staleness.py",
           "criteria": CRITERIA}
    if not os.path.exists(FACE_JSON):
        doc["verdict"] = {"state": "AWAITING_INPUTS", "why": "results/etf_book_band_ruler.json missing"}
        return doc
    face = _load(FACE_JSON)
    tol = float(((face.get("criteria") or {}).get("identity_tol_pp")
                 or CRITERIA["identity_tol_pp_fallback"]))
    snapshot = read_snapshot(face)
    doc["inputs"] = {"face": {"path": "results/etf_book_band_ruler.json",
                              "generated": face.get("generated"),
                              "sha256_12": _digest(FACE_JSON)},
                     "tolerance_pp": tol}

    page_path = os.path.join(ROOT, snapshot["source"].replace("/", os.sep)) \
        if snapshot.get("source") else None
    live = {"values": {}, "labels_found": {}}
    if page_path and os.path.exists(page_path):
        page_doc = _load(page_path)
        live = read_live(page_doc)
        doc["inputs"]["page"] = {
            "path": snapshot["source"],
            "generated_for_date": page_doc.get("generated_for_date"),
            "priced_bar": live.get("priced_bar"),
            "mtime": time.strftime("%Y-%m-%dT%H:%M:%S",
                                   time.localtime(os.path.getmtime(page_path))),
            "sha256_12": _digest(page_path),
            "matches_the_file_the_face_named": True,
        }

    doc["snapshot"] = snapshot
    doc["live"] = live
    doc["rows"] = compare(snapshot, live) if live.get("values") else []

    identity = face.get("identity") or {}
    arms_snap = arms_on(identity, snapshot["values"], tol)
    arms_live = arms_on(identity, live["values"], tol) if live.get("values") else []
    doc["arms"] = {"on_snapshot": arms_snap, "on_live": arms_live,
                   "stored": {k: {"delta_pp": v.get("delta_pp"), "pass": v.get("pass")}
                              for k, v in identity.items()}}

    # negative control: the stored red must be reproducible from the stored snapshot
    reproduced = all(abs((a.get("delta_pp") or 0.0) - ((identity.get(a["arm"]) or {}).get("delta_pp") or 0.0)) < 1e-9
                     for a in arms_snap)
    doc["negative_control"] = {
        "stored_red_reproduced_from_the_stored_snapshot": bool(reproduced),
        "note": "if this is false the face's own identity block does not match its own "
                "published_faces and nothing below should be believed",
    }

    # third engine: the ticket's own metrics, priced on the page's bar
    wit = read_ticket_engine(snapshot.get("priced_bar") or live.get("priced_bar"))
    measured_ticket = None
    for a in arms_snap:
        if "ticket 2024+" in a["arm"]:
            measured_ticket = a["measured_pp"]
    if wit.get("available") and measured_ticket is not None:
        gap = round(measured_ticket - float(wit["cagr_pp"]), 4)
        wit["gap_vs_measured_pp"] = gap
        wit["state"] = ("MEASURED_CONFIRMED_BY_TICKET" if abs(gap) <= tol
                        else "MEASURED_DISAGREES_WITH_TICKET")
    else:
        wit.setdefault("state", "WITNESS_UNKNOWN")
    doc["ticket_engine_witness"] = wit

    row_moved = [r for r in doc["rows"] if r.get("moved_pp") not in (None, 0.0)]
    verdict = decide(doc["rows"], snapshot, live, arms_live, arms_snap, tol)
    if verdict["state"] != "AWAITING_INPUTS" and wit.get("state") == "MEASURED_DISAGREES_WITH_TICKET":
        verdict["witness_note"] = ("the ticket's own engine disagrees with the measurement the "
                                   "arm used by %+.3f pp -- the refresh may not be enough"
                                   % (wit.get("gap_vs_measured_pp") or 0.0))
    doc["verdict"] = verdict
    doc["limits"] = [
        "this face does not re-price anything: it compares the numbers the band ruler already "
        "measured against the numbers the page prints now",
        "the ticket witness confirms the arm's measured side only on the 2024+ window (that is "
        "the window the ticket's own metrics publish)",
        "a moved page is evidence that the two sides were not on the same sheet, not proof "
        "that the refreshed arm will pass -- that needs the refresh itself",
    ]
    doc["moved_numbers"] = len(row_moved)
    doc["elapsed_sec"] = round(time.time() - t0, 2)
    return doc


# ---------------------------------------------------------------- commands
def cmd_run():
    doc = build()
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    v = doc["verdict"]
    print("%s -- %s" % (v["state"], v.get("why")))
    for r in doc.get("rows") or []:
        print("  %-18s snapshot %8.2f | live %8.2f | moved %+7.2f pp"
              % (r["what"], r["snapshot_pp"], r["live_pp"], r["moved_pp"]))
    wit = doc.get("ticket_engine_witness") or {}
    print("  ticket engine: %s (%.2f pp, %s bars)"
          % (wit.get("state"), wit.get("cagr_pp") or 0.0, wit.get("bars")))
    print("evidence -> results/etf_book_band_ruler_staleness.json")
    return 0


def cmd_check():
    if not os.path.exists(OUT_JSON):
        print("check: no face on disk (run first)")
        return 1
    stored = _load(OUT_JSON)
    fresh = build()
    s_state = (stored.get("verdict") or {}).get("state")
    f_state = (fresh.get("verdict") or {}).get("state")
    # internal consistency: the stored identity block must match the stored snapshot
    if not (stored.get("negative_control") or {}).get(
            "stored_red_reproduced_from_the_stored_snapshot", True):
        print("CHECK FAILED: the stored identity block does not reproduce from its own "
              "published_faces")
        return 1
    if s_state != f_state:
        print("STALE: face says %s, the page now says %s (r1934: the world moved, re-run)"
              % (s_state, f_state))
        for r in fresh.get("rows") or []:
            print("  %-18s was %8.2f | now %8.2f | moved %+7.2f pp"
                  % (r["what"], (next((x["snapshot_pp"] for x in (stored.get("rows") or [])
                                       if x["key"] == r["key"]), 0.0) or 0.0),
                     r["live_pp"], r.get("moved_pp") or 0.0))
        return 0
    print("CHECK OK: %s" % f_state)
    return 0


# ---------------------------------------------------------------- selftest
def _leg(name, cond, detail=""):
    return (name, bool(cond), detail)


def cmd_selftest():
    tol = 0.125
    base_snap = {"source": "p", "priced_bar": "2026-12-08",
                 "values": {"ticket_full_pp": 7.53, "ticket_oos_pp": 11.94,
                            "card_full_pp": 9.52, "card_oos_pp": 17.32},
                 "labels_found": {"ticket": True, "card": True}}
    base_live = {"priced_bar": "2026-12-08",
                 "values": {"ticket_full_pp": 7.59, "ticket_oos_pp": 12.07,
                            "card_full_pp": 9.52, "card_oos_pp": 17.32},
                 "labels_found": {"ticket": True, "card": True}}
    ident = {"ticket 2024+ (page prints 11.94%) reproduced on its own ruler":
             {"measured_pp": 12.07, "delta_pp": 0.13},
             "card full window (page prints 9.52%) reproduced on its own ruler":
             {"measured_pp": 9.52, "delta_pp": 0.0},
             "card 2024+ (page prints 17.32%) reproduced on its own ruler":
             {"measured_pp": 17.32, "delta_pp": 0.0}}

    legs = []
    rows = compare(base_snap, base_live)
    arms_live = arms_on(ident, base_live["values"], tol)
    arms_snap = arms_on(ident, base_snap["values"], tol)
    # 1. the shipped case: page moved, every arm passes against it
    v = decide(rows, base_snap, base_live, arms_live, arms_snap, tol)
    legs.append(_leg("a page that moved to the measured number is SNAPSHOT_BEHIND_PAGE",
                     v["state"] == "SNAPSHOT_BEHIND_PAGE", v["state"]))
    # 2. negative control: the same arms fail against the snapshot
    legs.append(_leg("the same arms fail against the stored snapshot (the red reproduces)",
                     [a["pass"] for a in arms_snap] == [False, True, True],
                     str([a["pass"] for a in arms_snap])))
    # 3. a page that did not move leaves the red real
    same_live = dict(base_live, values=dict(base_snap["values"]))
    v2 = decide(compare(base_snap, same_live), base_snap, same_live,
                arms_on(ident, same_live["values"], tol), arms_snap, tol)
    legs.append(_leg("a page still printing the snapshot leaves the red real",
                     v2["state"] == "SNAPSHOT_MATCHES_LIVE", v2["state"]))
    # 4. a page on another bar is a feed lag, not a stale snapshot
    v3 = decide(rows, base_snap, dict(base_live, priced_bar="2026-12-09"),
                arms_live, arms_snap, tol)
    legs.append(_leg("a page priced on another bar reads SNAPSHOT_ON_ANOTHER_BAR",
                     v3["state"] == "SNAPSHOT_ON_ANOTHER_BAR", v3["state"]))
    # 5. a page that moved but still fails some arm is not called stale
    bad = {"ticket 2024+ x": {"measured_pp": 12.07, "delta_pp": 0.13},
           "card full window x": {"measured_pp": 9.52, "delta_pp": 0.0},
           "card 2024+ x": {"measured_pp": 17.32, "delta_pp": 0.0}}
    moved_bad = dict(base_live, values=dict(base_live["values"], card_full_pp=9.30))
    v4 = decide(compare(base_snap, moved_bad), base_snap, moved_bad,
                arms_on(bad, moved_bad["values"], tol), arms_snap, tol)
    legs.append(_leg("a moved page with a surviving failure is not called stale",
                     v4["state"] == "PAGE_MOVED_IDENTITY_STILL_FAILS", v4["state"]))
    # 6. delta arithmetic is live - snapshot, both signs
    r_oos = next(r for r in rows if r["key"] == "ticket_oos_pp")
    legs.append(_leg("moved_pp is live - snapshot", abs(r_oos["moved_pp"] - 0.13) < 1e-9,
                     str(r_oos["moved_pp"])))
    down = compare(base_snap, dict(base_live, values=dict(base_live["values"],
                                                         card_oos_pp=17.00)))
    r_dn = next(r for r in down if r["key"] == "card_oos_pp")
    legs.append(_leg("a page that moved down reads negative", abs(r_dn["moved_pp"] + 0.32) < 1e-9,
                     str(r_dn["moved_pp"])))
    # 7. tolerance is inclusive at the line and fails past it
    at_line = arms_on({"a card full window": {"measured_pp": 9.645, "delta_pp": tol}},
                      {"card_full_pp": 9.52}, tol)
    past = arms_on({"a card full window": {"measured_pp": 9.65, "delta_pp": tol}},
                   {"card_full_pp": 9.52}, tol)
    legs.append(_leg("an arm exactly on the tolerance passes", at_line[0]["pass"] is True,
                     str(at_line[0]["delta_pp"])))
    legs.append(_leg("an arm past the tolerance fails", past[0]["pass"] is False,
                     str(past[0]["delta_pp"])))
    # 8. a page row is found by label, never by position
    page_doc = {"backtest_band": {"12 名·8% 波动目标（生产卡片口径）":
                                  {"full": {"cagr_pct": 9.52}, "oos": {"cagr_pct": 17.32}}}}
    lv = read_live(page_doc)
    legs.append(_leg("a missing ticket row is not read off row 0",
                     lv["values"]["ticket_oos_pp"] is None and lv["labels_found"]["ticket"] is False,
                     str(lv["values"])))
    # 9. missing source path invents nothing
    v5 = decide([], {"source": None, "priced_bar": None, "values": {}}, {"values": {}},
                [], [], tol)
    legs.append(_leg("a missing side reads AWAITING_INPUTS", v5["state"] == "AWAITING_INPUTS",
                     v5["state"]))
    # 10. the tolerance is read off the face, not chosen here
    legs.append(_leg("the tolerance fallback is the band ruler's frozen constant",
                     abs(CRITERIA["identity_tol_pp_fallback"] - 0.125) < 1e-12))
    # 11. an unknown ticket witness never flips the verdict
    wit = read_ticket_engine("1999-01-01")
    legs.append(_leg("an absent ticket witness is honest, not fatal",
                     wit.get("available") is False and wit.get("why")))

    ok = sum(1 for _, c, _ in legs if c)
    for name, cond, detail in legs:
        print(("PASS " if cond else "FAIL ") + name
              + (("  [%s]" % detail) if detail and not cond else ""))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = "run"
    for arg in argv[1:]:
        if arg in ("run", "check", "selftest"):
            cmd = arg
        else:
            print("unknown argument %r; use run | check | selftest" % arg)
            return 2
    return {"run": cmd_run, "check": cmd_check, "selftest": cmd_selftest}[cmd]()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
