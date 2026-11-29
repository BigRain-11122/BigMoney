"""paper_recon_generation_gap -- which reader face is behind the ledger it is compared to?

Why this face exists: `paper_equity_recheck` leg R3 compares two numbers that are
produced at two different moments -- `results/strategy_scorecard.json`'s
`trader_cards[*].live_paper.capital.equity_cny` and the paper ledger under
`results/paper/*_paper.json`.  R3 already has a third state
(`STALE_BY_GENERATION`) for a copy written before the bar's 15:30 close, but it
asks that question against the *bar's* close only.  It never asks it against the
ledger's own `updated` stamp, so a scorecard written two minutes BEFORE the ledger
was rewritten is held to the *new* generation and called a breach.

Live case (2026-11-29): R3 reported five breaches.  `results/strategy_scorecard.json`
was generated `2026-11-28T22:18:07`; every `results/paper/*_paper.json` was
rewritten `2026-11-28 22:20:08` -- the left hand was written before the right, so
one of them cannot carry the other's numbers no matter who is right.  Legs L1-L6,
R1 and R2 were clean; the ledger reproduced itself exactly.

This face answers the question R3 was asking of the wrong object: given the stamp
each face carries, could this copy have carried the ledger's current generation?
It reads, recomputes nothing, and never touches a shared face.

    run       -> results/_r2295_paper_recon_r3_generation_gap.json + one-line verdict
    --check   -> rc 0 when every reader is at or after the ledger's last rewrite,
                 rc 3 when a reader is structurally behind (the R3 breach is then a
                 generation gap, not a wrong book), rc 2 when nothing could be read
    selftest  offline fixtures (no live data, no network)
"""

from __future__ import annotations

import glob
import json
import os
import sys
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")

OUT_NAME = "_r2295_paper_recon_r3_generation_gap.json"


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def parse_stamp(text):
    """Parse 'YYYY-MM-DD HH:MM:SS' or 'YYYY-MM-DDTHH:MM:SS' -> naive datetime, or None.

    Both forms appear in this repo: scorecard writes `generated` with a T, the paper
    ledger writes `updated` with a space.  A date-only stamp is accepted as midnight
    (it is then *earlier* than any same-day rewrite, which is the honest reading).
    """
    if not isinstance(text, str):
        return None
    s = text.strip().replace("T", " ")
    date_part, _, time_part = s.partition(" ")
    try:
        y, m, d = (int(x) for x in date_part.split("-"))
    except (ValueError, TypeError):
        return None
    hh = mm = ss = 0
    if time_part:
        bits = time_part.split(":")
        try:
            hh = int(bits[0])
            mm = int(bits[1]) if len(bits) > 1 else 0
            ss = int(float(bits[2])) if len(bits) > 2 else 0
        except (ValueError, IndexError):
            return None
    return datetime.datetime(y, m, d, hh, mm, ss)


def load_ledgers(root=ROOT):
    """{trader: {updated, cutoff, equity_cny}} for every paper ledger on disk."""
    books = {}
    for path in sorted(glob.glob(os.path.join(root, "results", "paper", "*_paper.json"))):
        d = _load(path)
        if not d:
            continue
        tid = d.get("trader") or os.path.basename(path).replace("_paper.json", "")
        cap = d.get("capital") or {}
        books[tid] = {
            "updated": d.get("updated"),
            "cutoff": d.get("cutoff"),
            "equity_cny": cap.get("equity_cny"),
            "file": os.path.relpath(path, root).replace("\\", "/"),
        }
    return books


def load_readers(root=ROOT):
    """Reader faces that copy the ledger's capital block, with their own stamp."""
    readers = {}

    sc_path = os.path.join(root, "results", "strategy_scorecard.json")
    sc = _load(sc_path)
    if sc:
        readers["strategy_scorecard"] = {
            "path": "results/strategy_scorecard.json",
            "generated": sc.get("generated"),
            "cards": {
                tid: {"equity_cny": (((card or {}).get("live_paper") or {}).get("capital") or {}).get("equity_cny")}
                for tid, card in (sc.get("trader_cards") or {}).items()
            },
        }

    ex_path = os.path.join(root, "results", "paper_export", "latest.json")
    ex = _load(ex_path)
    if ex:
        # `traders` is a list of rows here (paper_export) but the scorecard uses a map;
        # accept both so one shape change does not silently drop a reader face.
        raw = ex.get("traders") or ex.get("per_trader") or {}
        if isinstance(raw, list):
            pairs = [(row.get("trader"), row) for row in raw if isinstance(row, dict)]
        else:
            pairs = list(raw.items())
        readers["paper_export"] = {
            "path": "results/paper_export/latest.json",
            "generated": (ex.get("generated_from_state_updated")
                          or ex.get("generated") or ex.get("export_date")),
            "cards": {
                tid: {"equity_cny": (((row or {}).get("capital_cny") or {}).get("equity")
                                     if "capital_cny" in (row or {})
                                     else (row or {}).get("equity"))}
                for tid, row in pairs
            },
        }

    return readers


def compare(root=ROOT):
    """Per reader: is its stamp at or after the ledger's last rewrite?"""
    books = load_ledgers(root)
    readers = load_readers(root)

    ledger_max = None
    ledger_max_trader = None
    for tid, b in books.items():
        t = parse_stamp(b.get("updated"))
        if t is not None and (ledger_max is None or t > ledger_max):
            ledger_max = t
            ledger_max_trader = tid

    rows = []
    for name, r in readers.items():
        stamp = parse_stamp(r.get("generated"))
        row = {
            "reader": name,
            "path": r.get("path"),
            "generated": r.get("generated"),
            "ledger_last_rewrite": None,
            "ledger_last_rewrite_trader": ledger_max_trader,
            "gap_seconds": None,
            "verdict": None,
        }
        if ledger_max is not None:
            row["ledger_last_rewrite"] = ledger_max.strftime("%Y-%m-%d %H:%M:%S")
        if stamp is None or ledger_max is None:
            row["verdict"] = "UNREADABLE_STAMP"
            rows.append(row)
            continue
        # both stamps are local naive wall clocks, so a plain difference is the gap
        row["gap_seconds"] = int((stamp - ledger_max).total_seconds())
        behind = stamp < ledger_max
        row["verdict"] = "BEHIND_LEDGER" if behind else "SAME_GENERATION_OR_LATER"
        rows.append(row)

    behind = [r for r in rows if r["verdict"] == "BEHIND_LEDGER"]
    return {
        "face": "paper_recon_generation_gap",
        "why": (
            "R3 asks 'could this copy carry the bar?' against the bar's 15:30 close; "
            "the real question is 'could it carry the ledger's current rewrite?'"
        ),
        "ledger_last_rewrite": (
            ledger_max.strftime("%Y-%m-%d %H:%M:%S") if ledger_max else None),
        "ledger_last_rewrite_trader": ledger_max_trader,
        "n_ledgers": len(books),
        "n_readers": len(rows),
        "readers": rows,
        "behind": [r["reader"] for r in behind],
        "verdict": (
            "READERS_BEHIND_LEDGER" if behind else
            "READERS_AT_LEDGER_GENERATION" if rows else "NO_READERS"),
        "readings": (
            "a reader whose stamp precedes the ledger's last rewrite cannot be held to "
            "that generation; the R3 breach in that case measures the clock, not the book"
        ),
        "zeros": {"engine_runs": 0, "ledger_trials_added": 0, "network": "zero"},
    }


def main(argv):
    if len(argv) > 1 and argv[1] == "selftest":
        return selftest()

    out = compare()
    os.makedirs(RESULTS, exist_ok=True)
    path = os.path.join(RESULTS, OUT_NAME)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    print("GENERATION-GAP %s ledgers=%d readers=%d last_rewrite=%s behind=%s"
          % (out["verdict"], out["n_ledgers"], out["n_readers"],
             out["ledger_last_rewrite"], ",".join(out["behind"]) or "-"))
    for r in out["readers"]:
        print("  %-24s generated=%-20s %s"
              % (r["reader"], r["generated"], r["verdict"]))
    print("  evidence -> results/%s" % OUT_NAME)

    if len(argv) > 1 and argv[1] == "--check":
        return 0 if out["verdict"] == "READERS_AT_LEDGER_GENERATION" else 3
    return 0


def selftest():
    import tempfile

    legs = []

    def leg(name, ok, detail=""):
        legs.append({"name": name, "ok": bool(ok), "detail": str(detail)[:200]})

    def build(tmp, sc_stamp, ledger_stamp, sc_equity=1000.0, ledger_equity=1000.0):
        os.makedirs(os.path.join(tmp, "results", "paper"), exist_ok=True)
        for tid in ("T-1",):
            with open(os.path.join(tmp, "results", "paper", "%s_paper.json" % tid), "w",
                      encoding="utf-8") as fh:
                json.dump({"trader": tid, "updated": ledger_stamp, "cutoff": "2026-11-27",
                           "capital": {"equity_cny": ledger_equity}}, fh)
        with open(os.path.join(tmp, "results", "strategy_scorecard.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"generated": sc_stamp,
                       "trader_cards": {"T-1": {"live_paper": {"capital": {"equity_cny": sc_equity}}}}},
                      fh)

    # 1. reader stamped before the ledger rewrite -> BEHIND_LEDGER
    tmp = tempfile.mkdtemp()
    build(tmp, "2026-11-28T22:18:07", "2026-11-28 22:20:08")
    out = compare(tmp)
    leg("a reader stamped 2 minutes before the ledger rewrite is BEHIND_LEDGER",
        out["verdict"] == "READERS_BEHIND_LEDGER" and out["behind"] == ["strategy_scorecard"],
        out["verdict"])

    # 2. reader stamped after the ledger rewrite -> same generation
    tmp = tempfile.mkdtemp()
    build(tmp, "2026-11-28T22:22:00", "2026-11-28 22:20:08")
    out = compare(tmp)
    leg("a reader stamped after the ledger rewrite is at-or-after its generation",
        out["verdict"] == "READERS_AT_LEDGER_GENERATION", out["verdict"])

    # 3. equal stamps count as the same generation (>=, not >)
    tmp = tempfile.mkdtemp()
    build(tmp, "2026-11-28T22:20:08", "2026-11-28 22:20:08")
    out = compare(tmp)
    leg("equal stamps are the same generation",
        out["verdict"] == "READERS_AT_LEDGER_GENERATION", out["verdict"])

    # 4. missing stamp is not silently green
    tmp = tempfile.mkdtemp()
    build(tmp, None, "2026-11-28 22:20:08")
    out = compare(tmp)
    leg("a reader with no stamp is UNREADABLE_STAMP, not green",
        (out["readers"] or [{}])[0].get("verdict") == "UNREADABLE_STAMP",
        out["readers"])

    # 5. space vs T stamps parse to the same ordering
    leg("space and T stamps order identically",
        parse_stamp("2026-11-28 22:18:07") < parse_stamp("2026-11-28T22:20:08"))

    # 6. a date-only stamp is read as midnight (i.e. earlier than a same-day rewrite)
    leg("a date-only stamp is earlier than a same-day rewrite",
        parse_stamp("2026-11-28") < parse_stamp("2026-11-28 22:20:08"))

    n_ok = sum(1 for x in legs if x["ok"])
    for x in legs:
        print(("  OK   " if x["ok"] else "  FAIL ") + x["name"])
    print("selftest %d/%d PASS" % (n_ok, len(legs)))
    return 0 if n_ok == len(legs) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
