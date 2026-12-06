"""Where the money-flow history stops, starts again, and what is missing (r2508, bm-c).

Why this file exists
--------------------
Two money-flow panels now live side by side:

  * `data/moneyflow/per`     -- the eastmoney push2 lane.  Frozen at 2026-11-20
    because push2/push2his is hard-blocked from bm-c's egress IP (r2506).
  * `data/moneyflow_dc/per`  -- the datacenter-web lane opened in r2507, first
    day 2026-12-04.

r2507 deliberately did NOT append the new source into the old panel: the
primary panel's cutoff is derived from the MAX tail date across files, so a
2026-12-04 row would drag the cutoff over a ten-session hole and turn
`lane_source_truth` green over missing data.  The consequence is that any
consumer -- an IC batch, a factor probe, a page -- that reads the primary panel
alone silently believes the series ends 2026-11-20, and one that reads both and
assumes continuity gets a series with a hole in the middle.

This face states the fact once, mechanically: which sessions each panel
covers, how many official sessions are missing between them, and that
continuity must not be assumed.  r2508's `moneyflow_history_probe` closed the
other half of the question -- the hole is NOT recoverable from this host (three
reachable shapes of the only reachable report all return a single date; the
four plausible per-symbol-series report names do not exist), so the boundary
is not temporary pending a backfill that never comes.

Usage:
    python scripts/moneyflow_splice_map.py run       # write results/moneyflow_splice_map.json
    python scripts/moneyflow_splice_map.py check     # recompute vs the file; rc3 on drift
    python scripts/moneyflow_splice_map.py selftest  # offline, synthetic panels

Exit: run 0 = written, 2 = mechanism failure (a panel directory is missing).
      check 0 = matches, 3 = STALE / face missing (repairable by `run`),
      2 = mechanism failure.
"""
import csv
import json
import os
import shutil
import statistics
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "moneyflow_splice_map.json")
CAL = os.path.join(ROOT, "data", "exchange_calendar.csv")
PRIMARY = os.path.join(ROOT, "data", "moneyflow", "per")
PARALLEL = os.path.join(ROOT, "data", "moneyflow_dc", "per")
SWITCH_PROBE = os.path.join(ROOT, "results", "moneyflow_source_switch_probe.json")


def rel(path):
    """Repo-relative when possible; relpath raises across drives (selftest uses %TEMP%)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def calendar_days(path=CAL):
    """Official sessions, or None when the calendar is unreadable (r2226: say so)."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            days = [ln.strip().split(",")[0] for ln in fh if ln.strip()]
    except OSError:
        return None
    days = [d for d in days if len(d) == 10 and d[4] == "-"]
    return days or None


def scan_panel(path):
    """Per-day symbol counts from a per-symbol CSV directory (full pass, no sampling)."""
    if not os.path.isdir(path):
        return None
    per_day = {}
    symbols = 0
    for name in sorted(os.listdir(path)):
        if not name.endswith(".csv"):
            continue
        symbols += 1
        try:
            with open(os.path.join(path, name), encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh):
                    d = (row.get("date") or "").strip()
                    if len(d) == 10 and d[4] == "-":
                        per_day[d] = per_day.get(d, 0) + 1
        except OSError:
            continue
    if not per_day:
        return {"dir": os.path.relpath(path, ROOT), "symbols": symbols,
                "days": 0, "first": None, "last": None, "per_day": {}}
    days = sorted(per_day)
    return {
        "dir": rel(path),
        "symbols": symbols,
        "days": len(days),
        "first": days[0],
        "last": days[-1],
        "median_symbols_per_day": statistics.median(per_day.values()),
        # keep the tail visible: consumers care about the edge, not the archive
        "per_day_tail": {d: per_day[d] for d in days[-12:]},
        "per_day": per_day,
    }


def build(primary_dir=PRIMARY, parallel_dir=PARALLEL, cal_path=CAL):
    prim = scan_panel(primary_dir)
    par = scan_panel(parallel_dir)
    if prim is None or par is None:
        missing = [p for p, v in (("primary", prim), ("parallel", par)) if v is None]
        return {"verdict": "MECHANISM_FAILURE", "missing": missing}

    cal = calendar_days(cal_path)
    hole, hole_note = [], None
    if cal is None:
        hole_note = "calendar unreadable -- hole size not measurable"
    elif prim["last"] and par["first"]:
        hole = [d for d in cal if prim["last"] < d < par["first"]]
    else:
        hole_note = "one panel is empty -- the boundary cannot be dated"

    contiguous = (hole_note is None and not hole)
    reading = {
        "CONTINUITY_NOT_ASSUMABLE":
            "a consumer must splice: sessions listed in `hole` exist in neither panel "
            "and are not backfillable from this host (r2508 moneyflow_history_probe)",
        "CONTIGUOUS": "the two panels touch; no session is missing between them",
        "MECHANISM_FAILURE": "a panel directory is missing -- nothing can be stated",
    }
    doc = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "machine": "bm-c",
        "round": 2508,
        "primary": {k: v for k, v in prim.items() if k != "per_day"},
        "parallel": {k: v for k, v in par.items() if k != "per_day"},
        "calendar": {"path": rel(cal_path),
                     "readable": cal is not None,
                     "sessions": len(cal) if cal else None},
        "boundary": {"primary_last": prim["last"], "parallel_first": par["first"],
                     "hole": hole, "hole_sessions": len(hole), "note": hole_note},
        "verdict": "CONTIGUOUS" if contiguous else "CONTINUITY_NOT_ASSUMABLE",
        "consumer_contract": {
            "do_not_concatenate_without_declaring_the_hole": True,
            "primary_source": "eastmoney push2 (blocked from bm-c egress, r2506)",
            "parallel_source": "eastmoney datacenter-web RPT_DMSK_TS_STOCKNEW (r2507)",
            "parallel_missing_columns": ["中单净流入-净额", "中单净流入-净占比",
                                         "小单净流入-净额", "小单净流入-净占比",
                                         "超大单净流入-净占比", "大单净流入-净占比"],
            "source_probe": rel(SWITCH_PROBE)
                            if os.path.exists(SWITCH_PROBE) else None,
        },
        "reading": reading.get("CONTIGUOUS" if contiguous else "CONTINUITY_NOT_ASSUMABLE",
                               "nothing could be stated"),
    }
    return doc


def comparable(doc):
    """The part of the document a drift check owns (runtime stamps excluded)."""
    keep = ("primary", "parallel", "boundary", "verdict", "consumer_contract")
    return {k: doc.get(k) for k in keep}


def cmd_run():
    doc = build()
    if doc.get("verdict") == "MECHANISM_FAILURE":
        print("MECHANISM_FAILURE missing=%s" % doc.get("missing"))
        return 2
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    b = doc["boundary"]
    print(json.dumps({"verdict": doc["verdict"], "primary_last": b["primary_last"],
                      "parallel_first": b["parallel_first"],
                      "hole_sessions": b["hole_sessions"],
                      "out": os.path.relpath(OUT, ROOT)}, ensure_ascii=False))
    return 0


def cmd_check():
    if not os.path.exists(OUT):
        print("STALE face missing: %s -- run `moneyflow_splice_map.py run`"
              % os.path.relpath(OUT, ROOT))
        return 3
    try:
        with open(OUT, encoding="utf-8") as fh:
            prev = json.load(fh)
    except (OSError, ValueError) as exc:
        print("STALE face unreadable (%s) -- run `moneyflow_splice_map.py run`" % type(exc).__name__)
        return 3
    now = comparable(build())
    if now == comparable(prev):
        print("CHECK OK primary_last=%s parallel_first=%s hole=%d"
              % (now["boundary"]["primary_last"], now["boundary"]["parallel_first"],
                 now["boundary"]["hole_sessions"]))
        return 0
    diffs = [k for k in now if now[k] != comparable(prev).get(k)]
    print("STALE face inputs changed (%s) -- run `moneyflow_splice_map.py run`" % ",".join(diffs))
    return 3


def cmd_selftest():
    legs, fails = 0, []

    def ok(cond, name):
        nonlocal legs
        legs += 1
        if not cond:
            fails.append(name)
        print(("PASS " if cond else "FAIL ") + name)

    tmp = tempfile.mkdtemp(prefix="mf_splice_")
    try:
        cal = os.path.join(tmp, "cal.csv")
        with open(cal, "w", encoding="utf-8") as fh:
            for d in ("2026-11-19", "2026-11-20", "2026-11-23", "2026-11-24", "2026-12-04"):
                fh.write(d + "\n")
        p1, p2 = os.path.join(tmp, "p1"), os.path.join(tmp, "p2")
        os.makedirs(p1), os.makedirs(p2)
        for code, days in (("000001", ("2026-11-19", "2026-11-20")),
                           ("000002", ("2026-11-20",))):
            with open(os.path.join(p1, code + ".csv"), "w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["date", "主力净流入-净额"])
                for d in days:
                    w.writerow([d, 1.0])
        with open(os.path.join(p2, "000001.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "主力净流入-净额"])
            w.writerow(["2026-12-04", 2.0])

        doc = build(p1, p2, cal)
        ok(doc["verdict"] == "CONTINUITY_NOT_ASSUMABLE", "hole between panels is declared")
        ok(doc["boundary"]["hole"] == ["2026-11-23", "2026-11-24"], "hole lists the two missing sessions")
        ok(doc["primary"]["last"] == "2026-11-20" and doc["parallel"]["first"] == "2026-12-04",
           "edges are read from the data, not typed")
        ok(doc["primary"]["median_symbols_per_day"] == 1.5,
           "median symbols/day = 1.5 over {1,2} (statistics.median, not upper-median)")

        # contiguous control: give the parallel panel the next session
        with open(cal, "w", encoding="utf-8") as fh:
            fh.write("2026-11-19\n2026-11-20\n2026-12-04\n")
        with open(os.path.join(p2, "000001.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "主力净流入-净额"])
            w.writerow(["2026-12-04", 2.0])
        doc2 = build(p1, p2, cal)
        ok(doc2["boundary"]["hole"] == [], "calendar with no session in between -> empty hole")

        # unreadable calendar must be stated, not silently treated as contiguous
        doc3 = build(p1, p2, os.path.join(tmp, "nope.csv"))
        ok(doc3["boundary"]["note"] and doc3["verdict"] == "CONTINUITY_NOT_ASSUMABLE",
           "unreadable calendar is named and never read as no hole")

        # missing directory is a mechanism failure, not an empty panel
        doc4 = build(p1, os.path.join(tmp, "absent"), cal)
        ok(doc4["verdict"] == "MECHANISM_FAILURE", "absent panel -> MECHANISM_FAILURE")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("%d/%d legs PASS" % (legs - len(fails), legs))
    return 0 if not fails else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    sys.exit({"run": cmd_run, "check": cmd_check, "selftest": cmd_selftest}.get(
        cmd, lambda: (print("usage: run|check|selftest"), 2)[1])())
