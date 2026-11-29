"""block_age_clock_vs_data.py -- does a red freshness row measure the clock or the data?

The block board's `file_fresh` probes ask one question: "is this file younger than
N hours?".  That question is answerable, cheap, and -- on a Friday night / over a
weekend -- wrong about the thing the reader cares about.  A face whose own data
cutoff already equals the newest bar in the panel cannot be improved by any
re-derive, yet the row stays RED for 63 hours every week because 24h of cadence
plus 30h of tolerance is less than the gap between two sessions.

This face prints BOTH numbers per row -- wall-clock age and how many sessions the
face's own data cutoff sits behind the panel's last bar -- and names the class.
It never picks one for the reader: a row can be old and current (CLOCK_ONLY_RED),
young and behind (GREEN_BUT_BEHIND), or honestly stale (DATA_STALE).

Usage:
    python scripts/block_age_clock_vs_data.py run [--out=...]
    python scripts/block_age_clock_vs_data.py --check
    python scripts/block_age_clock_vs_data.py --selftest
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOCKS = ROOT / "research" / "QUANT-BLOCKS.json"
BOARD = ROOT / "results" / "quant_block_board.json"
PANEL = ROOT / "data" / "daily" / "sh510300.csv"
OUT = ROOT / "results" / "block_age_clock_vs_data.json"

SCRIPT = "scripts/block_age_clock_vs_data.py"
FACE = "results/block_age_clock_vs_data.json"

# Where a face states which data day it read.  Order matters only for preference:
# the first key present and parseable wins, and the key used is printed so a
# reader can disagree with the choice instead of guessing it.
CUTOFF_KEYS = (
    "asof", "ledger_bar", "ticket_bar", "evidence_cutoff", "data_cutoff",
    "cutoff", "session", "bars_last", "last_bar", "panel_last",
)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CLASSES = (
    "CLOCK_ONLY_RED",       # old by the clock, level with the data
    "DATA_STALE",           # old by the clock and behind the data
    "GREEN_BUT_BEHIND",     # young by the clock, behind the data
    "GREEN_AT_FRONTIER",    # young and level
    "CUTOFF_UNPRINTED",     # the face never says which day it read
    "MISSING_ARTIFACT",
    "NOT_THIS_PROBE",       # not a file_fresh probe: the clock question is not asked
)


def parse_day(s):
    if not isinstance(s, str) or not DATE_RE.match(s.strip()):
        return None
    try:
        return dt.date.fromisoformat(s.strip())
    except ValueError:
        return None


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def panel_sessions(path=PANEL):
    """Every date the panel actually printed, ascending. No calendar library:
    the panel is the calendar."""
    days = []
    p = Path(path)
    if not p.exists():
        return days
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            head = line.split(",", 1)[0].strip()
            d = parse_day(head)
            if d:
                days.append(d)
    return sorted(set(days))


def age_hours(path, now=None):
    p = Path(path)
    if not p.exists():
        return None
    now = now or now_utc()
    m = dt.datetime.fromtimestamp(p.stat().st_mtime, tz=dt.timezone.utc)
    return (now - m).total_seconds() / 3600.0


def face_cutoff(face):
    """(key, date) for the first cutoff-looking field the face carries."""
    if not isinstance(face, dict):
        return None, None
    for k in CUTOFF_KEYS:
        d = parse_day(face.get(k))
        if d:
            return k, d
    return None, None


def lag_sessions(cutoff, sessions):
    """How many panel sessions printed strictly after the face's cutoff."""
    if cutoff is None or not sessions:
        return None
    return sum(1 for d in sessions if d > cutoff)


def classify(age, max_age_h, lag):
    if age is None:
        return "MISSING_ARTIFACT", "artifact not on disk"
    over = max_age_h is not None and age > float(max_age_h)
    if lag is None:
        return "CUTOFF_UNPRINTED", "face prints no data day; the clock is all we have"
    if over and lag == 0:
        return "CLOCK_ONLY_RED", "no re-derive can move it: it already reads the newest bar"
    if over and lag > 0:
        return "DATA_STALE", "old by the clock and behind the panel by %d session(s)" % lag
    if not over and lag > 0:
        return "GREEN_BUT_BEHIND", "young file, %d session(s) behind the panel" % lag
    return "GREEN_AT_FRONTIER", "young and level with the newest bar"


def audit(blocks_path=BLOCKS, panel_path=PANEL, root=ROOT, now=None):
    root = Path(root)
    now = now or now_utc()
    with open(blocks_path, "r", encoding="utf-8") as f:
        blocks = json.load(f).get("blocks") or []
    sessions = panel_sessions(panel_path)
    latest = sessions[-1] if sessions else None

    rows = []
    for b in blocks:
        probe = b.get("probe") or {}
        kind = probe.get("type")
        if kind != "file_fresh" or not probe.get("path"):
            continue
        rel = probe["path"]
        fp = root / rel
        age = age_hours(fp, now)
        face = {}
        if fp.exists():
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    face = json.load(f)
            except Exception:
                face = {}
        key, cutoff = face_cutoff(face)
        lag = lag_sessions(cutoff, sessions)
        cls, why = classify(age, probe.get("max_age_h"), lag)
        rows.append({
            "id": b.get("id"),
            "artifact": rel,
            "max_age_h": probe.get("max_age_h"),
            "age_h": None if age is None else round(age, 2),
            "cutoff_key": key,
            "cutoff": cutoff.isoformat() if cutoff else None,
            "panel_last": latest.isoformat() if latest else None,
            "lag_sessions": lag,
            "class": cls,
            "why": why,
        })

    # Read the board's own colour for the same rows, read-only, so the two
    # questions sit side by side.
    board_red = {}
    bp = root / "results" / "quant_block_board.json"
    if bp.exists():
        try:
            with open(bp, "r", encoding="utf-8") as f:
                for r in (json.load(f).get("rows") or []):
                    board_red[r.get("id")] = (r.get("status"), r.get("detail"))
        except Exception:
            pass
    for r in rows:
        st = board_red.get(r["id"])
        r["board_status"] = st[0] if st else None
        r["board_detail"] = st[1] if st else None

    counts = {}
    for r in rows:
        counts[r["class"]] = counts.get(r["class"], 0) + 1
    clock_red = [r for r in rows if r.get("board_status") == "RED"]
    unhappable = [r["id"] for r in clock_red if r["class"] == "CLOCK_ONLY_RED"]
    real = [r["id"] for r in clock_red if r["class"] in ("DATA_STALE", "MISSING_ARTIFACT")]
    blind = [r["id"] for r in rows if r["class"] == "CUTOFF_UNPRINTED"]

    return {
        "schema": "block_age_clock_vs_data/v1",
        "script": SCRIPT,
        "face": FACE,
        "generated": now.astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": latest.isoformat() if latest else None,
        "panel_bars": len(sessions),
        "panel_source": str(Path(panel_path)).replace("\\", "/").split("bigmoney/")[-1],
        "n_file_fresh_rows": len(rows),
        "class_counts": counts,
        "board_red": len(clock_red),
        "board_red_that_no_rederive_can_clear": unhappable,
        "board_red_that_are_real": real,
        "rows_with_no_data_day_printed": blind,
        "headline": (
            "%d of %d file_fresh row(s) are checked by the clock; %d of the %d RED one(s) "
            "already read the newest bar (panel %s), so no re-derive moves them"
            % (len(rows), len(rows), len(unhappable), len(clock_red),
               latest.isoformat() if latest else "?")
        ),
        "rows": rows,
        "check_excludes": ["generated", "rows[].age_h (a wall-clock reading, moves every minute)"],
    }


def write_face(face, out=OUT):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    os.replace(tmp, out)


def strip_volatile(face):
    """--check compares the parts that mean something.  `generated` and each
    row's `age_h` are pure wall-clock readings: they move every minute the file
    sits on disk, and comparing them would make this face permanently STALE for
    a reason that is not about the data -- the exact confusion it exists to
    name.  Which fields are excluded is printed in the face itself."""
    out = {k: v for k, v in face.items() if k not in ("generated", "check_excludes")}
    out["rows"] = [{k: v for k, v in r.items() if k != "age_h"} for r in (face.get("rows") or [])]
    return out


def check(out=OUT, **kw):
    if not Path(out).exists():
        print("STALE face missing: %s" % out)
        return 3
    with open(out, "r", encoding="utf-8") as f:
        old = json.load(f)
    # Re-derive with the face's own clock, so the question --check answers is
    # "were these readings right when the face was written, against today's
    # table?" and not "has time passed?".  A row crossing the 30h line later is
    # a new reading, not a defect in the old one.
    now = None
    try:
        now = dt.datetime.fromisoformat(str(old.get("generated")))
    except Exception:
        pass
    new = audit(now=now, **kw)
    if strip_volatile(old) != strip_volatile(new):
        a, b = strip_volatile(old), strip_volatile(new)
        diff = [k for k in set(a) | set(b) if a.get(k) != b.get(k)]
        print("STALE face %s: differs from re-derivation on %s" % (out, sorted(diff)))
        return 3
    print("OK %s reproduces from the live block table" % out)
    return 0


def _mkface(d, name, payload, mtime):
    p = Path(d) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f)
    ts = mtime.timestamp()
    os.utime(p, (ts, ts))
    return p


def selftest():
    ok = 0
    fail = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fail.append("%s %s" % (name, detail))

    now = dt.datetime(2026, 11, 30, 0, 0, tzinfo=dt.timezone.utc)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        panel = tmp / "panel.csv"
        with open(panel, "w", encoding="utf-8", newline="\n") as f:
            f.write("date,open,high,low,close,vol,amount\n")
            f.write("2026-11-26,1,1,1,1,1,1\n")
            f.write("2026-11-27,1,1,1,1,1,1\n")
        # 37h old, cutoff == newest bar -> clock-only red
        _mkface(tmp, "results/a.json", {"asof": "2026-11-27"},
                now - dt.timedelta(hours=37))
        # same age, cutoff two sessions back -> data stale
        _mkface(tmp, "results/b.json", {"asof": "2026-11-24"},
                now - dt.timedelta(hours=37))
        # young file but behind -> green-but-behind
        _mkface(tmp, "results/c.json", {"asof": "2026-11-26"},
                now - dt.timedelta(hours=2))
        # no data day printed
        _mkface(tmp, "results/d.json", {"verdict": "x"},
                now - dt.timedelta(hours=37))
        blocks = {"blocks": [
            {"id": "A", "probe": {"type": "file_fresh", "path": "results/a.json", "max_age_h": 30}},
            {"id": "B", "probe": {"type": "file_fresh", "path": "results/b.json", "max_age_h": 30}},
            {"id": "C", "probe": {"type": "file_fresh", "path": "results/c.json", "max_age_h": 30}},
            {"id": "D", "probe": {"type": "file_fresh", "path": "results/d.json", "max_age_h": 30}},
            {"id": "E", "probe": {"type": "file_fresh", "path": "results/none.json", "max_age_h": 30}},
            {"id": "F", "probe": {"type": "cells_have_field", "path": "results/a.json"}},
        ]}
        bpath = tmp / "blocks.json"
        with open(bpath, "w", encoding="utf-8", newline="\n") as f:
            json.dump(blocks, f)
        # the board's own colours, so the headline can be checked against them
        _mkface(tmp, "results/quant_block_board.json",
                {"rows": [{"id": "A", "status": "RED", "detail": "37.0h old > 30h"},
                          {"id": "B", "status": "RED", "detail": "37.0h old > 30h"},
                          {"id": "C", "status": "GREEN", "detail": "2.0h old"}]},
                now)

        got = audit(bpath, panel, tmp, now)
        by = {r["id"]: r for r in got["rows"]}
        leg("A clock_only", by["A"]["class"] == "CLOCK_ONLY_RED", by["A"]["class"])
        leg("A lag 0", by["A"]["lag_sessions"] == 0, by["A"]["lag_sessions"])
        leg("B data_stale", by["B"]["class"] == "DATA_STALE", by["B"]["class"])
        leg("B lag 2", by["B"]["lag_sessions"] == 2, by["B"]["lag_sessions"])
        leg("C green_behind", by["C"]["class"] == "GREEN_BUT_BEHIND", by["C"]["class"])
        leg("D unpainted", by["D"]["class"] == "CUTOFF_UNPRINTED", by["D"]["class"])
        leg("E missing", by["E"]["class"] == "MISSING_ARTIFACT", by["E"]["class"])
        leg("F not_this_probe", "F" not in by, list(by))
        leg("counts add up", sum(got["class_counts"].values()) == len(got["rows"]),
            got["class_counts"])
        leg("lag counted on the panel calendar, not on weekdays",
            lag_sessions(dt.date(2026, 11, 26), [dt.date(2026, 11, 24), dt.date(2026, 11, 27)]) == 1)
        leg("date parser rejects prose",
            parse_day("yesterday") is None and parse_day("2026-11-27") == dt.date(2026, 11, 27))
        leg("blank/missing panel -> lag unknown, not zero",
            lag_sessions(dt.date(2026, 11, 27), []) is None)

        # negative control: move the cutoff back one session; A must stop being
        # clearable-by-clock and become DATA_STALE.
        _mkface(tmp, "results/a.json", {"asof": "2026-11-26"},
                now - dt.timedelta(hours=37))
        got2 = audit(bpath, panel, tmp, now)
        a2 = {r["id"]: r for r in got2["rows"]}["A"]
        leg("neg-control flips A", a2["class"] == "DATA_STALE", a2["class"])
        leg("neg-control lag 1", a2["lag_sessions"] == 1, a2["lag_sessions"])
        leg("headline counts only the board's RED rows", "1 of the 2" in got["headline"],
            got["headline"])
        leg("neg-control empties the clearable set",
            "0 of the 2" in got2["headline"] and got2["board_red_that_no_rederive_can_clear"] == [],
            got2["headline"])

        # --check semantics: a moved clock reading must not count as drift, a
        # moved judgement must.
        out = tmp / "face.json"
        kw = dict(blocks_path=bpath, panel_path=panel, root=tmp)
        write_face(got2, out)
        leg("check green right after run", check(out, **kw) == 0)
        f2 = json.loads(out.read_text(encoding="utf-8"))
        for r in f2["rows"]:
            r["age_h"] = 999.0
        out.write_text(json.dumps(f2, ensure_ascii=False), encoding="utf-8")
        leg("age_h alone is not drift", check(out, **kw) == 0)
        for r in f2["rows"]:
            if r["id"] == "A":
                r["class"] = "CLOCK_ONLY_RED"
        out.write_text(json.dumps(f2, ensure_ascii=False), encoding="utf-8")
        leg("a changed class IS drift", check(out, **kw) == 3)

    total = ok + len(fail)
    print("SELFTEST %d/%d" % (ok, total))
    for f in fail:
        print("  FAIL", f)
    return 0 if not fail else 1


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest or a.cmd == "--selftest":
        return selftest()
    if a.check or a.cmd == "--check":
        return check(a.out)
    face = audit()
    write_face(face, a.out)
    print(face["headline"])
    for r in face["rows"]:
        print("  %-24s board=%-5s age=%sh lag=%s class=%s (%s)"
              % (r["id"], r["board_status"], r["age_h"], r["lag_sessions"],
                 r["class"], r["cutoff_key"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
