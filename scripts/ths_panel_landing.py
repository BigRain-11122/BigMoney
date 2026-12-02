"""Does the THS aggregate panel have holes, or only a newest slice?

Why this exists
---------------
`data/ths_ggzjl/daily/<bar-day>.csv` is a forward-accumulating, gitignored
panel (one file per session, 105 pages of page-by-page scraping).  The
collector's own status face says, on 2026-12-02:

    "cutoff": "2026-12-02", "complete": true, "rows": 5218

and the CEO one-pager repeats that as "12 lanes catching up / 0 behind".
Both of those words describe *the newest day*.  Nobody checks the axis in
between.  On 2026-12-02 the directory held 16 slices against 19 sessions in
the calendar: 2026-11-18, 2026-11-23 and 2026-12-01 were simply missing, and
`complete: true` was still true -- it is a statement about one bar.

That is the r2324/r1788 family one layer over: ask the panel its own tail and
it always answers "I am current".  This face asks the calendar, then walks the
window it finds, and prints the days that are not there.

Two distinct defects, kept distinct on purpose
----------------------------------------------
  hole   -- the session has no slice file at all (a missed pull)
  hollow -- the slice exists but carries far fewer rows than its neighbours
            (a truncated pull that a file-exists gate reads as "collected")

A file-exists gate cannot see either one, so neither can a "complete" flag
derived from it.

Commands
--------
    python scripts/ths_panel_landing.py check      # seconds, read-only
    python scripts/ths_panel_landing.py run        # rewrite the face
    python scripts/ths_panel_landing.py selftest

Exit codes
----------
    0  every calendar session in the window has a full slice (CONTIGUOUS)
    2  unmeasurable (no slices, or no calendar) -- we refuse to call it OK
    3  BEHIND (the panel tail is older than the session that should exist) or
       INCOMPLETE (holes and/or hollow slices inside the window)

Why the hole wording avoids the word "stale"
--------------------------------------------
The chain's `run_leg` pays a writer only when a check's text says STALE or
"face missing" (r1850).  No writer in this repo can fill a hole -- the
collector gate forbids backfilling past sessions (THS_PANEL §2), so a paid
rebuild would retry a pull that is designed to refuse and then re-report the
same hole.  The face therefore says HOLE / HOLLOW and names the dates, which
keeps the chain from confusing a data debt with a face that needs rebuilding.
A missing *face* is a different state and does say "face missing".
"""

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_DIR = os.path.join(ROOT, "data", "ths_ggzjl")
SLICE_DIR = os.path.join(PANEL_DIR, "daily")
STATUS_JSON = os.path.join(PANEL_DIR, "status.json")
CAL_CSV = os.path.join(ROOT, "data", "daily", "510300.csv")
OUT_JSON = os.path.join(ROOT, "results", "ths_panel_landing.json")

# A slice below this share of the median slice is called hollow.  Half is
# deliberately loose: a half-day session still pages through the same 105
# pages, so a real session never lands near 50% of its neighbours.
HOLLOW_SHARE = 0.5
CUTOFF_HHMM = (15, 30)


# ------------------------------------------------------------------- readers
def read_calendar(path: str):
    """Session dates from the primary calendar (510300 daily, first column)."""
    if not os.path.exists(path):
        return None
    out = []
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        for i, row in enumerate(csv.reader(fh)):
            if i == 0 or not row:
                continue
            cell = (row[0] or "").strip()
            if len(cell) >= 10 and cell[:4].isdigit() and cell[4] == "-":
                out.append(cell[:10])
    out = sorted(set(out))
    return out or None


def required_session(cal, now: dt.datetime):
    """The newest session that must already have a complete bar.

    15:30 convention: today's bar only counts once the close is in.
    """
    if not cal:
        return None
    today = now.date().isoformat()
    cut = now.replace(hour=CUTOFF_HHMM[0], minute=CUTOFF_HHMM[1],
                      second=0, microsecond=0)
    if today in cal and now < cut:
        # today's close is not in yet, so today does not count -- and the
        # filter must stay strictly below it, or a calendar that carries
        # future sessions would hand back tomorrow as "required".
        seen = [d for d in cal if d < today]
    else:
        seen = [d for d in cal if d <= today]
    return seen[-1] if seen else None


def slice_table(slice_dir: str):
    """{date: rows} for every slice file, plus a digest of the directory."""
    if not os.path.isdir(slice_dir):
        return {}, None
    rows = {}
    h = hashlib.sha256()
    for name in sorted(os.listdir(slice_dir)):
        if not name.endswith(".csv"):
            continue
        day = name[:-4]
        if len(day) != 10:
            continue
        path = os.path.join(slice_dir, name)
        try:
            with open(path, "rb") as fh:
                blob = fh.read()
        except OSError:
            rows[day] = None
            continue
        h.update(name.encode("utf-8"))
        h.update(str(len(blob)).encode("ascii"))
        h.update(blob)
        # rows = lines that look like data (first cell starts with a digit)
        n = 0
        for i, line in enumerate(blob.decode("utf-8", "replace").splitlines()):
            if i == 0 or not line.strip():
                continue
            n += 1
        rows[day] = n
    return rows, (h.hexdigest() if rows else None)


def read_declared(path: str):
    """What the collector says about itself (may be absent or unreadable)."""
    if not os.path.exists(path):
        return {"readable": False}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return {"readable": False}
    return {
        "readable": True,
        "cutoff": d.get("cutoff"),
        "complete": d.get("complete"),
        "rows": d.get("rows"),
    }


# ------------------------------------------------------------------ verdict
def compute_verdict(window_start, window_end, holes, hollow, tail,
                    req, present_n, sessions_expected):
    """Single source of truth for the word, used by both run and selftest."""
    if present_n == 0:
        return "NO_PANEL", 2
    if not window_start or not window_end:
        return "UNMEASURABLE", 2
    if not sessions_expected:
        # slices without a ruler: a missing calendar must never read as
        # "nothing is missing".
        return "UNMEASURABLE", 2
    if req and tail and tail < req:
        return "BEHIND", 3
    if holes or hollow:
        return "INCOMPLETE", 3
    return "CONTIGUOUS", 0


def sentence_of(res: dict) -> str:
    v = res["verdict"]
    if v == "NO_PANEL":
        return "no slice files under %s -- the panel cannot be read" % (
            res.get("slice_dir", SLICE_DIR),)
    if v == "UNMEASURABLE":
        return ("no session calendar at %s -- a missing calendar is not an "
                "empty panel" % (res.get("calendar_source", CAL_CSV),))
    parts = []
    if v == "BEHIND":
        parts.append(
            "the newest slice is %s but the session that should exist is %s"
            % (res.get("tail"), res.get("required_session")))
    if res.get("holes"):
        parts.append("HOLE: %d of %d calendar sessions in %s..%s have no "
                     "slice (%s)"
                     % (len(res["holes"]), res.get("sessions_expected"),
                        res.get("window", {}).get("start"),
                        res.get("window", {}).get("end"),
                        ", ".join(res["holes"])))
    if res.get("hollow"):
        items = ", ".join("%s=%d rows" % (h["date"], h["rows"])
                          for h in res["hollow"])
        parts.append("HOLLOW: %d slice(s) far below the %d-row median (%s)"
                     % (len(res["hollow"]), res.get("median_rows", 0), items))
    if v == "CONTIGUOUS":
        parts.append(
            "%d slices cover every calendar session in %s..%s (%d expected), "
            "all within %d%% of the %d-row median"
            % (res.get("slices_present"), res.get("window", {}).get("start"),
               res.get("window", {}).get("end"), res.get("sessions_expected"),
               int(HOLLOW_SHARE * 100), res.get("median_rows", 0)))
    decl = res.get("declared") or {}
    if decl.get("readable"):
        if res.get("declared_vs_disk") == "AGREE":
            parts.append("the collector's own face agrees (cutoff=%s, "
                         "complete=%s)"
                         % (decl.get("cutoff"), decl.get("complete")))
        else:
            parts.append("the collector's own face says cutoff=%s while the "
                         "newest slice on disk is %s (DISAGREE)"
                         % (decl.get("cutoff"), res.get("tail")))
    else:
        parts.append("the collector's own face is unreadable")
    return "; ".join(parts)


def measure(slice_dir: str = SLICE_DIR, status_path: str = STATUS_JSON,
            cal_path: str = CAL_CSV, now=None) -> dict:
    now = now or dt.datetime.now()
    cal = read_calendar(cal_path)
    table, digest = slice_table(slice_dir)
    declared = read_declared(status_path)

    present = sorted(d for d, n in table.items() if n is not None)
    window_start = present[0] if present else None
    window_end = (declared.get("cutoff") if declared.get("readable")
                  else None) or (present[-1] if present else None)

    res = {
        "schema": "ths-panel-landing/v1",
        "generated": now.replace(microsecond=0).isoformat(),
        "slice_dir": slice_dir,
        "calendar_source": cal_path,
        "declared": declared,
        "slices_present": len(present),
        "tail": present[-1] if present else None,
        "panel_digest": digest,
        "window": {"start": window_start, "end": window_end},
        "required_session": required_session(cal, now) if cal else None,
        "median_rows": None,
        "holes": [],
        "hollow": [],
        "sessions_expected": 0,
    }
    if declared.get("readable"):
        res["declared_vs_disk"] = (
            "AGREE" if declared.get("cutoff") == res["tail"] else "DISAGREE")
    else:
        res["declared_vs_disk"] = "UNKNOWN"

    if present:
        counts = [table[d] for d in present if table[d] is not None]
        median = int(statistics.median(counts)) if counts else 0
        res["median_rows"] = median
        if median > 0:
            res["hollow"] = [
                {"date": d, "rows": table[d]}
                for d in present
                if table[d] is not None and table[d] < HOLLOW_SHARE * median
            ]

    if cal and window_start and window_end:
        window = [d for d in cal if window_start <= d <= window_end]
        res["sessions_expected"] = len(window)
        res["holes"] = [d for d in window if d not in table]

    verdict, code = compute_verdict(
        window_start, window_end, res["holes"], res["hollow"], res["tail"],
        res["required_session"], len(present), res["sessions_expected"])
    res["verdict"] = verdict
    res["code"] = code
    res["sentence"] = sentence_of(res)
    # C2 legal key (science_gates.cutoff_meta): the bar this face is about.
    res["evidence_cutoff"] = res["tail"]
    return res


# ------------------------------------------------------------------ checker
def verify(face: dict, fresh: dict) -> tuple:
    """Compare a stored face against a re-read disk.

    Two different reds, never one (r1934):
      STALE        -- the inputs moved (slices landed); pay a cheap re-run.
      CHECK FAILED -- the face contradicts itself; do not paper over it.
    """
    if face.get("schema") != "ths-panel-landing/v1":
        return "CHECK FAILED", "unknown schema %r" % (face.get("schema"),)

    # (a) self-consistency: recompute the word from the face's own rows only.
    own_v, own_c = compute_verdict(
        (face.get("window") or {}).get("start"),
        (face.get("window") or {}).get("end"),
        face.get("holes") or [], face.get("hollow") or [],
        face.get("tail"), face.get("required_session"),
        face.get("slices_present") or 0,
        face.get("sessions_expected") or 0)
    if own_v != face.get("verdict"):
        return ("CHECK FAILED",
                "the face says %s but its own rows give %s"
                % (face.get("verdict"), own_v))
    if own_c != face.get("code"):
        return ("CHECK FAILED",
                "the face says rc %s but its own rows give rc %s"
                % (face.get("code"), own_c))

    # (b) drift: did the inputs move since this face was written?
    moved = []
    if face.get("panel_digest") != fresh.get("panel_digest"):
        moved.append("slice directory digest")
    if face.get("tail") != fresh.get("tail"):
        moved.append("newest slice %s -> %s"
                     % (face.get("tail"), fresh.get("tail")))
    if (face.get("window") or {}).get("start") != \
            (fresh.get("window") or {}).get("start"):
        moved.append("window start")
    if sorted(face.get("holes") or []) != sorted(fresh.get("holes") or []):
        moved.append("hole list")
    if moved:
        return ("STALE", "inputs moved since this face was written: %s "
                         "(re-run; it is a directory walk, not a pull)"
                         % "; ".join(moved))
    return "OK", ""


# ------------------------------------------------------------------- writers
def _write(res: dict) -> None:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)


def cmd_run(_args) -> int:
    res = measure()
    _write(res)
    print("THS-PANEL-LANDING %s rc=%d" % (res["verdict"], res["code"]))
    print("  %s" % res["sentence"])
    return res["code"]


def cmd_check(_args) -> int:
    if not os.path.exists(OUT_JSON):
        print("THS-PANEL-LANDING STALE: face missing (%s) -- run it"
              % OUT_JSON)
        return 3
    with open(OUT_JSON, "r", encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = measure()
    state, why = verify(face, fresh)
    if state == "OK":
        print("THS-PANEL-LANDING CHECK OK: %s (%s..%s, %d/%d sessions)"
              % (face.get("verdict"),
                 (face.get("window") or {}).get("start"),
                 (face.get("window") or {}).get("end"),
                 face.get("slices_present"),
                 face.get("sessions_expected")))
        return 0
    print("THS-PANEL-LANDING %s: %s" % (state, why))
    if state == "STALE":
        return 3
    return 1


# ------------------------------------------------------------------ selftest
def cmd_selftest(_args) -> int:
    import tempfile

    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    cal = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]
    now_closed = dt.datetime(2026, 12, 2, 16, 0)

    def build(tmp, slices, declared=None, cal_rows=None):
        cal_path = os.path.join(tmp, "cal.csv")
        with open(cal_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "open", "close"])
            for d in (cal_rows if cal_rows is not None else cal):
                w.writerow([d, "1", "1"])
        d = os.path.join(tmp, "daily")
        os.makedirs(d, exist_ok=True)
        for day, n in slices.items():
            with open(os.path.join(d, day + ".csv"), "w", encoding="utf-8",
                      newline="") as fh:
                fh.write("code,net\n")
                for i in range(n):
                    fh.write("%06d,%d\n" % (600000 + i, i))
        st = os.path.join(tmp, "status.json")
        with open(st, "w", encoding="utf-8") as fh:
            json.dump(declared if declared is not None else {}, fh)
        return d, st, cal_path

    full = {"2026-11-30": 400, "2026-12-01": 410, "2026-12-02": 405}

    # L1 contiguous -> CONTIGUOUS rc0
    with tempfile.TemporaryDirectory() as t:
        d, st, cp = build(t, full, {"cutoff": "2026-12-02", "complete": True})
        r = measure(d, st, cp, now=now_closed)
        leg("L1-contiguous", r["verdict"] == "CONTIGUOUS" and r["code"] == 0)

    # L2 one hole -> INCOMPLETE rc3 and the date is named
    with tempfile.TemporaryDirectory() as t:
        part = {k: v for k, v in full.items() if k != "2026-12-01"}
        d, st, cp = build(t, part, {"cutoff": "2026-12-02", "complete": True})
        r = measure(d, st, cp, now=now_closed)
        leg("L2-hole-named",
            r["verdict"] == "INCOMPLETE" and r["code"] == 3
            and r["holes"] == ["2026-12-01"]
            and "2026-12-01" in r["sentence"])

    # L3 hollow slice (file exists, 5 rows) -> INCOMPLETE, zero holes
    with tempfile.TemporaryDirectory() as t:
        hol = dict(full)
        hol["2026-12-01"] = 5
        d, st, cp = build(t, hol, {"cutoff": "2026-12-02", "complete": True})
        r = measure(d, st, cp, now=now_closed)
        leg("L3-hollow-not-a-hole",
            r["verdict"] == "INCOMPLETE" and r["code"] == 3
            and r["holes"] == []
            and [h["date"] for h in r["hollow"]] == ["2026-12-01"])

    # L4 no slices at all -> NO_PANEL rc2 (not OK)
    with tempfile.TemporaryDirectory() as t:
        d, st, cp = build(t, {}, {"cutoff": None})
        r = measure(d, st, cp, now=now_closed)
        leg("L4-no-panel-rc2", r["verdict"] == "NO_PANEL" and r["code"] == 2)

    # L5 no calendar -> UNMEASURABLE rc2 (a missing ruler is not an empty panel)
    with tempfile.TemporaryDirectory() as t:
        d, st, cp = build(t, full, {"cutoff": "2026-12-02"}, cal_rows=[])
        r = measure(d, st, cp, now=now_closed)
        leg("L5-no-calendar-rc2",
            r["verdict"] == "UNMEASURABLE" and r["code"] == 2)

    # L6 tail behind the required session -> BEHIND rc3
    with tempfile.TemporaryDirectory() as t:
        old = {"2026-11-30": 400, "2026-12-01": 410}
        d, st, cp = build(t, old, {"cutoff": "2026-12-01"})
        r = measure(d, st, cp, now=now_closed)
        leg("L6-behind-rc3",
            r["verdict"] == "BEHIND" and r["code"] == 3
            and r["required_session"] == "2026-12-02")

    # L7 declared vs disk disagreement is printed with both sides
    with tempfile.TemporaryDirectory() as t:
        part = {k: v for k, v in full.items() if k != "2026-12-02"}
        d, st, cp = build(t, part, {"cutoff": "2026-12-02", "complete": True,
                                    "rows": 5218})
        r = measure(d, st, cp, now=now_closed)
        leg("L7-declared-disagrees",
            r["declared_vs_disk"] == "DISAGREE"
            and "cutoff=2026-12-02" in r["sentence"]
            and "newest slice on disk is 2026-12-01" in r["sentence"])

    # L8 15:30 gate, 14:00 today -> today's bar does not count yet
    with tempfile.TemporaryDirectory() as t:
        d, st, cp = build(t, {"2026-11-30": 400, "2026-12-01": 410},
                          {"cutoff": "2026-12-01"})
        r = measure(d, st, cp, now=dt.datetime(2026, 12, 2, 14, 0))
        leg("L8-before-close-not-behind",
            r["required_session"] == "2026-12-01" and r["code"] == 0)

    # L9 15:30 gate, 16:00 today -> today's bar is required
    with tempfile.TemporaryDirectory() as t:
        d, st, cp = build(t, {"2026-11-30": 400, "2026-12-01": 410},
                          {"cutoff": "2026-12-01"})
        r = measure(d, st, cp, now=now_closed)
        leg("L9-after-close-behind",
            r["required_session"] == "2026-12-02" and r["code"] == 3)

    # L10 negative control: a face that claims fewer holes than its own rows
    # must be caught (a guard that cannot speak is not a guard, r1282).
    with tempfile.TemporaryDirectory() as t:
        part = {k: v for k, v in full.items() if k != "2026-12-01"}
        d, st, cp = build(t, part, {"cutoff": "2026-12-02"})
        fresh = measure(d, st, cp, now=now_closed)
        lying = dict(fresh)
        lying["verdict"] = "CONTIGUOUS"
        lying["code"] = 0
        state, _why = verify(lying, fresh)
        leg("L10-negative-control-catches-lie",
            state == "CHECK FAILED")

    # L11 same-digest stutter is NOT called stale
    with tempfile.TemporaryDirectory() as t:
        d, st, cp = build(t, full, {"cutoff": "2026-12-02"})
        face = measure(d, st, cp, now=now_closed)
        state, _why = verify(face, measure(d, st, cp, now=now_closed))
        leg("L11-no-drift-no-stale", state == "OK")

    # L12 a landed slice does move the face to STALE within one run
    with tempfile.TemporaryDirectory() as t:
        part = {k: v for k, v in full.items() if k != "2026-12-02"}
        d, st, cp = build(t, part, {"cutoff": "2026-12-02"})
        face = measure(d, st, cp, now=now_closed)
        with open(os.path.join(d, "2026-12-02.csv"), "w", encoding="utf-8",
                  newline="") as fh:
            fh.write("code,net\n")
            for i in range(403):
                fh.write("%06d,%d\n" % (600000 + i, i))
        state, why = verify(face, measure(d, st, cp, now=now_closed))
        leg("L12-drift-is-stale", state == "STALE" and "hole list" in why)

    passed = sum(1 for _n, c in legs if c)
    for name, cond in legs:
        if not cond:
            print("  FAIL %s" % name)
    print("THS-PANEL-LANDING selftest %d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


# ---------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")
    for name, fn in (("run", cmd_run), ("check", cmd_check),
                     ("selftest", cmd_selftest)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return 2
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
