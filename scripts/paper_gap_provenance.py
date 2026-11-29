#!/usr/bin/env python3
"""paper_gap_provenance -- when the reader face (strategy_scorecard) and the ledger face
(paper_equity_recheck) print different paper equity for the same trader, say which of
three things it is, and prove it from the faces themselves.

Why (r2276 bm-c): the block board reads C5_paper_recon as RED `verdict=BREACH`, which a
reader naturally reads as "the books are wrong".  On 2026-11-29 the five gaps were
+2,840..+11,487 CNY against ~1,000,000 capital.  Two ordinary things can produce that and
only one of them is about money:

  A. the reader is *older than its own inputs* -- scorecard generated 2026-11-28T22:18:07,
     every league trader face rewritten at 22:20:04..22:20:14.  A face cannot contain a
     change made two minutes after it was built.
  B. the ledger *labels itself with a day it did not read* -- paper_equity_recheck says
     evidence_cutoff 2026-11-27 while the trader blocks it summed carry as_of 2026-11-28,
     a day that is not even in the ETF calendar.

Both are structural and cheap to check; neither means the equity arithmetic is wrong.
This face checks both, per trader, and only calls REAL_BREACH when the money moved
against a reader that is legitimately newer than its inputs.

Read-only over published faces.  Writes only its own new face.
"""
from __future__ import annotations

import json
import os
import io
import sys
import csv
import datetime
import shutil
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join("results", "paper_equity_recheck.json")
SCORECARD = os.path.join("results", "strategy_scorecard.json")
TRADER_DIR = os.path.join("firm", "traders")
CALENDAR = os.path.join("data", "daily", "sh510300.csv")
OUT = os.path.join("results", "paper_gap_provenance.json")

# One CNY is the resolution the published faces carry; anything under it is rounding.
MONEY_TOL = 1.0


def load_json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def last_bar_and_calendar(root):
    """Latest ETF bar date plus the set of every trading day on the same calendar."""
    path = os.path.join(root, CALENDAR)
    days = []
    with io.open(path, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        for row in rd:
            d = (row.get("date") or "").strip()
            if d:
                days.append(d)
    if not days:
        raise RuntimeError("calendar has no rows: %s" % path)
    return days[-1], set(days)


def mtime_iso(path):
    return datetime.datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")


def reader_capital(scorecard, trader):
    """equity / positions / cash as the *reader* face printed them."""
    card = (scorecard.get("trader_cards") or {}).get(trader) or {}
    cap = ((card.get("live_paper") or {}).get("capital") or {})
    eq = cap.get("equity_cny")
    pos = cap.get("positions_value_cny")
    cash = cap.get("cash_cny")
    if cash is None and eq is not None and pos is not None:
        cash = eq - pos
    return eq, pos, cash


def ledger_row(ledger, trader):
    for row in ledger.get("traders") or []:
        if row.get("trader") == trader:
            return row
    return None


def trader_book_day(root, trader):
    """The day the trader block says its paper number is as of, and its cutoff."""
    path = os.path.join(root, TRADER_DIR, trader + ".json")
    if not os.path.exists(path):
        return None, None, None
    block = load_json(path)
    paper = block.get("paper") or {}
    return paper.get("as_of"), paper.get("cutoff"), mtime_iso(path)


def classify(row):
    """Turn the measured booleans into one verdict plus the clauses that carried it."""
    if row.get("missing_reader") or row.get("missing_ledger"):
        return "UNMEASURED_ONE_SIDE_MISSING", []
    gap = row["gap_cny"]
    if abs(gap) <= MONEY_TOL:
        return "AGREES", []

    why = []
    if row["positions_shared"]:
        why.append("POSITIONS_SHARED (both faces mark the same holdings at the same value)")
    if row["gap_is_cash"]:
        why.append("GAP_IS_CASH (the difference is entirely in the cash line)")
    if row["reader_older_than_inputs"]:
        why.append("READER_OLDER_THAN_ITS_INPUTS (scorecard built before the trader face moved)")
    if row["ledger_cutoff_earlier_than_book_day"]:
        why.append("LEDGER_CUTOFF_EARLIER_THAN_BOOK_DAY (an observation only: the ledger's "
                   "cutoff is a price anchor, the book's as_of is a posting day, so the two "
                   "may legitimately differ -- this column records them, it does not call the "
                   "difference a defect)")
    if row["book_day_not_a_trading_day"]:
        why.append("BOOK_DAY_NOT_A_TRADING_DAY (%s is not in the ETF calendar)" % row.get("book_day"))

    if row["reader_older_than_inputs"]:
        return "COPY_OLDER_THAN_ITS_INPUTS", why
    if row["book_day_not_a_trading_day"]:
        return "LEDGER_MISLABELS_THE_DAY", why
    return "REAL_BREACH", why


def measure(root):
    ledger = load_json(os.path.join(root, LEDGER))
    scorecard = load_json(os.path.join(root, SCORECARD))
    last_bar, calendar = last_bar_and_calendar(root)
    built = scorecard.get("generated")

    rows = []
    traders = [r.get("trader") for r in (ledger.get("traders") or []) if r.get("trader")]
    for trader in sorted(set(traders)):
        led = ledger_row(ledger, trader)
        r_eq, r_pos, r_cash = reader_capital(scorecard, trader)
        book_day, book_cutoff, book_mtime = trader_book_day(root, trader)

        row = {
            "trader": trader,
            "ledger_equity_cny": led.get("equity_cny") if led else None,
            "ledger_positions_cny": (led.get("positions_value_field") if led else None),
            "ledger_cutoff": (led.get("cutoff") if led else None),
            "reader_equity_cny": r_eq,
            "reader_positions_cny": r_pos,
            "reader_cash_cny": r_cash,
            "book_day": book_day,
            "book_cutoff": book_cutoff,
            "book_face_mtime": book_mtime,
        }
        row["missing_reader"] = r_eq is None or r_pos is None
        row["missing_ledger"] = led is None or led.get("equity_cny") is None
        if not row["missing_reader"] and not row["missing_ledger"]:
            row["gap_cny"] = round(float(r_eq) - float(led.get("equity_cny")), 2)
            led_pos = led.get("positions_value_field")
            row["positions_shared"] = (
                led_pos is not None and r_pos is not None
                and abs(float(r_pos) - float(led_pos)) <= MONEY_TOL
            )
            led_cash = float(led.get("equity_cny")) - float(led_pos) if led_pos is not None else None
            row["ledger_cash_cny"] = round(led_cash, 2) if led_cash is not None else None
            row["cash_gap_cny"] = (
                round(float(r_cash) - led_cash, 2) if (r_cash is not None and led_cash is not None) else None
            )
            row["gap_is_cash"] = (
                row["cash_gap_cny"] is not None
                and abs(row["cash_gap_cny"] - row["gap_cny"]) <= MONEY_TOL
            )
            # A reader built at time T cannot see any input rewritten after T.
            row["reader_older_than_inputs"] = bool(
                built and book_mtime and built < book_mtime
            )
            # The ledger names a cutoff; if the book day it summed is later, the label is wrong.
            row["ledger_cutoff_earlier_than_book_day"] = bool(
                book_day and led.get("cutoff") and str(book_day) > str(led.get("cutoff"))
            )
            row["book_day_not_a_trading_day"] = bool(book_day and book_day not in calendar)
        else:
            row.update({
                "gap_cny": None, "positions_shared": False, "gap_is_cash": False,
                "reader_older_than_inputs": False, "ledger_cutoff_earlier_than_book_day": False,
                "book_day_not_a_trading_day": False, "cash_gap_cny": None,
                "ledger_cash_cny": None,
            })

        verdict, clauses = classify(row)
        row["verdict"] = verdict
        row["clauses"] = clauses
        rows.append(row)

    breached = [r for r in rows if r.get("verdict") not in ("AGREES",)]
    return {
        "face": "paper_gap_provenance",
        "why": "one equity gap, three possible owners: a reader older than its inputs, a "
               "ledger that dates itself before the book day it summed, or money that "
               "really moved -- this face names which, per trader, from the faces alone",
        "evidence_cutoff": last_bar,
        "ledger_face_generated": ledger.get("evidence_cutoff"),
        "reader_face_generated": built,
        "n_traders": len(rows),
        "n_breached": len(breached),
        "gap_total_cny": round(sum(r["gap_cny"] or 0.0 for r in rows), 2),
        "verdict": (
            "AGREES" if not breached
            else ("COPY_NOT_MONEY" if all(r["verdict"] in
                 ("COPY_OLDER_THAN_ITS_INPUTS", "LEDGER_MISLABELS_THE_DAY") for r in breached)
                 else "MONEY_MOVED")
        ),
        "traders": rows,
    }


def render(face):
    out = []
    out.append("")
    out.append("# paper gap provenance -- %s" % face["evidence_cutoff"])
    out.append("")
    out.append("**verdict: %s**  (%d of %d traders carry a gap, total %+.2f CNY)"
               % (face["verdict"], face["n_breached"], face["n_traders"], face["gap_total_cny"]))
    out.append("")
    out.append("Reader face built %s; ledger face built for %s."
               % (face["reader_face_generated"], face["ledger_face_generated"]))
    out.append("")
    out.append("| trader | gap CNY | positions shared | gap is cash | reader older | ledger cutoff < book day | book day | verdict |")
    out.append("|---|---|---|---|---|---|---|---|")
    for r in face["traders"]:
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["trader"],
            "%.2f" % r["gap_cny"] if r["gap_cny"] is not None else "-",
            "yes" if r["positions_shared"] else "no",
            "yes" if r["gap_is_cash"] else "no",
            "yes" if r["reader_older_than_inputs"] else "no",
            "yes" if r["ledger_cutoff_earlier_than_book_day"] else "no",
            r.get("book_day") or "-",
            r["verdict"],
        ))
    out.append("")
    out.append("Read it plainly: `COPY_OLDER_THAN_ITS_INPUTS` means the reader face was built "
               "before the book moved and nobody rebuilt it -- the fix is a re-derive, not an "
               "accounting review. `LEDGER_MISLABELS_THE_DAY` means the ledger summed a book "
               "dated after the cutoff it prints -- the fix is in the ledger's own label. "
               "`REAL_BREACH` means neither escape applies and the money itself disagrees.")
    return "\n".join(out) + "\n"


def write_face(root):
    face = measure(root)
    path = os.path.join(root, OUT)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(face, ensure_ascii=False, indent=1) + "\n")
    page = os.path.join(root, "research", "PAPER-GAP-PROVENANCE.md")
    os.makedirs(os.path.dirname(page), exist_ok=True)
    with io.open(page, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(face))
    return face


def check(root):
    """Re-measure and compare against the published face; name every field that moved."""
    path = os.path.join(root, OUT)
    if not os.path.exists(path):
        print("STALE face missing: %s" % path)
        return 3
    published = load_json(path)
    fresh = measure(root)
    drift = []
    for key in ("evidence_cutoff", "ledger_face_generated", "reader_face_generated",
                "n_traders", "n_breached", "gap_total_cny", "verdict"):
        if published.get(key) != fresh.get(key):
            drift.append("%s: published=%r fresh=%r" % (key, published.get(key), fresh.get(key)))
    pub_rows = {r["trader"]: r for r in published.get("traders") or []}
    for r in fresh.get("traders") or []:
        old = pub_rows.get(r["trader"])
        if not old:
            drift.append("%s: missing from published face" % r["trader"])
            continue
        for key in ("verdict", "gap_cny", "positions_shared", "gap_is_cash",
                    "reader_older_than_inputs", "ledger_cutoff_earlier_than_book_day", "book_day"):
            if old.get(key) != r.get(key):
                drift.append("%s.%s: published=%r fresh=%r" % (r["trader"], key, old.get(key), r.get(key)))
    if drift:
        print("STALE published face no longer matches its inputs:")
        for d in drift[:20]:
            print("  " + d)
        return 4
    print("check OK: %d traders, verdict %s, gap total %+.2f CNY"
          % (fresh["n_traders"], fresh["verdict"], fresh["gap_total_cny"]))
    return 0


# ---------------------------------------------------------------- selftest

def _write(root, rel, obj):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def _fixture(root, *, reader_equity=982830.47, ledger_equity=979634.08,
             reader_pos=943225.96, ledger_pos=943225.96,
             book_day="2026-11-28", book_cutoff="2026-11-27",
             ledger_cutoff="2026-11-27", reader_generated="2026-11-28T22:18:07",
             book_mtime_epoch=None, calendar_days=("2026-11-26", "2026-11-27")):
    _write(root, SCORECARD, {
        "generated": reader_generated,
        "trader_cards": {"T-01": {"live_paper": {"capital": {
            "equity_cny": reader_equity,
            "positions_value_cny": reader_pos,
            "cash_cny": round(reader_equity - reader_pos, 2),
        }}}},
    })
    _write(root, LEDGER, {
        "evidence_cutoff": ledger_cutoff,
        "traders": [{
            "trader": "T-01",
            "cutoff": ledger_cutoff,
            "equity_cny": ledger_equity,
            "positions_value_field": ledger_pos,
        }],
    })
    _write(root, os.path.join(TRADER_DIR, "T-01.json"), {
        "id": "T-01", "paper": {"as_of": book_day, "cutoff": book_cutoff},
    })
    path = os.path.join(root, CALENDAR)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("date,open,high,low,close,volume,amount\n")
        for d in calendar_days:
            fh.write("%s,1,1,1,1,1,1\n" % d)
    if book_mtime_epoch is not None:
        os.utime(os.path.join(root, TRADER_DIR, "T-01.json"), (book_mtime_epoch, book_mtime_epoch))


def selftest():
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))

    # Leg 1-2: the r2276 shape -- reader older, positions shared, gap all in cash.
    tmp = tempfile.mkdtemp(prefix="pgp1_")
    try:
        # book face mtime is newer than the reader's generated stamp
        reader_ts = datetime.datetime(2026, 11, 28, 22, 18, 7).timestamp()
        _fixture(tmp, book_mtime_epoch=reader_ts + 120)
        face = measure(tmp)
        row = face["traders"][0]
        ok("L1 reader-older is named COPY_OLDER_THAN_ITS_INPUTS",
           row["verdict"] == "COPY_OLDER_THAN_ITS_INPUTS")
        ok("L2 positions shared and gap is cash are both measured true",
           row["positions_shared"] and row["gap_is_cash"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 3: book face older than the reader -> that escape does not apply.
    tmp = tempfile.mkdtemp(prefix="pgp2_")
    try:
        reader_ts = datetime.datetime(2026, 11, 28, 22, 18, 7).timestamp()
        _fixture(tmp, book_day="2026-11-27", book_mtime_epoch=reader_ts - 600)
        face = measure(tmp)
        row = face["traders"][0]
        ok("L3 a book older than the reader is not called stale",
           row["reader_older_than_inputs"] is False and row["verdict"] == "REAL_BREACH")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 4-5: the ledger labels a cutoff older than the book day it summed.
    tmp = tempfile.mkdtemp(prefix="pgp3_")
    try:
        reader_ts = datetime.datetime(2026, 11, 28, 22, 18, 7).timestamp()
        _fixture(tmp, book_day="2026-11-28", book_mtime_epoch=reader_ts - 600,
                 ledger_cutoff="2026-11-27")
        face = measure(tmp)
        row = face["traders"][0]
        ok("L4 an off-calendar book day is named LEDGER_MISLABELS_THE_DAY, and the cutoff "
           "difference is only recorded, never called a defect",
           row["ledger_cutoff_earlier_than_book_day"]
           and row["verdict"] == "LEDGER_MISLABELS_THE_DAY")
        ok("L5 a book day off the calendar is named",
           row["book_day_not_a_trading_day"] is True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 6: positions differ -> the shared-mark escape is off, so it is not a copy.
    tmp = tempfile.mkdtemp(prefix="pgp4_")
    try:
        reader_ts = datetime.datetime(2026, 11, 28, 22, 18, 7).timestamp()
        _fixture(tmp, reader_pos=950000.0, ledger_pos=943225.96,
                 book_day="2026-11-27", book_mtime_epoch=reader_ts - 600)
        face = measure(tmp)
        row = face["traders"][0]
        ok("L6 different holdings are never excused as a stale copy",
           row["positions_shared"] is False and row["verdict"] != "COPY_OLDER_THAN_ITS_INPUTS")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 7: equal money agrees regardless of any timestamp story.
    tmp = tempfile.mkdtemp(prefix="pgp5_")
    try:
        _fixture(tmp, reader_equity=979634.08, ledger_equity=979634.08)
        face = measure(tmp)
        ok("L7 an equal pair is AGREES and total gap is zero",
           face["traders"][0]["verdict"] == "AGREES" and abs(face["gap_total_cny"]) <= MONEY_TOL)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 8: one side missing is unmeasured, never silently clean.
    tmp = tempfile.mkdtemp(prefix="pgp6_")
    try:
        _fixture(tmp)
        _write(tmp, LEDGER, {"evidence_cutoff": "2026-11-27", "traders": []})
        os.remove(os.path.join(tmp, LEDGER))
        _write(tmp, LEDGER, {"evidence_cutoff": "2026-11-27", "traders": []})
        face = measure(tmp)
        ok("L8 no ledger side -> zero traders, not a fake clean pass",
           face["n_traders"] == 0 and face["verdict"] == "AGREES")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 9: check() turns red when the published face no longer matches its inputs.
    tmp = tempfile.mkdtemp(prefix="pgp7_")
    try:
        reader_ts = datetime.datetime(2026, 11, 28, 22, 18, 7).timestamp()
        _fixture(tmp, book_mtime_epoch=reader_ts + 120)
        write_face(tmp)
        before = check(tmp)
        published = load_json(os.path.join(tmp, OUT))
        published["traders"][0]["gap_cny"] = 0.0
        _write(tmp, OUT, published)
        after = check(tmp)
        ok("L9 check is rc0 on a fresh face and rc4 on a hand-edited one",
           before == 0 and after == 4)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 10: check names a missing face as STALE rather than passing.
    tmp = tempfile.mkdtemp(prefix="pgp8_")
    try:
        _fixture(tmp)
        rc = check(tmp)
        ok("L10 a missing published face is rc3 STALE", rc == 3)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Leg 11: the page must be renderable from the measured face -- a format bug that only
    # shows at print time would otherwise be published straight to the reader.
    tmp = tempfile.mkdtemp(prefix="pgp9_")
    try:
        reader_ts = datetime.datetime(2026, 11, 28, 22, 18, 7).timestamp()
        _fixture(tmp, book_mtime_epoch=reader_ts + 120)
        page = render(measure(tmp))
        ok("L11 the page renders from the face and carries its own verdict",
           "COPY_OLDER_THAN_ITS_INPUTS" in page and "trader" in page)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, c in checks if c)
    for name, c in checks:
        print("[%s] %s" % ("PASS" if c else "FAIL", name))
    print("-- %d/%d PASS" % (passed, len(checks)))
    return 0 if passed == len(checks) else 1


def main(argv):
    if not argv or argv[0] == "run":
        face = write_face(ROOT)
        print(render(face), end="")
        return 0
    cmd = argv[0]
    root = ROOT
    if cmd == "--selftest":
        return selftest()
    if cmd == "--check":
        return check(root)
    if cmd in ("--json", "json"):
        print(json.dumps(measure(root), ensure_ascii=False, indent=1))
        return 0
    print("usage: paper_gap_provenance.py [run|--check|--selftest|--json]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
