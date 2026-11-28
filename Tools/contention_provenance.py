#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""contention_provenance -- who actually wrote the faces inside the overlap window?

WHY
    `Tools/repo_write_contention.py` answers "was a shared face written while two
    codely hosts were alive together?"  It cannot answer "by whom", so every
    scheduled tick (arbiter, cpu_fill, saturation_engine, market data gates) that
    lands a shared face is counted as contention and the round is told to stay on
    new files only (r1907).  On bm-c that verdict has fired for seven consecutive
    rounds while the peer codely host wrote nothing at all -- production sat still
    for hours for a write this machine's own ticker made.

    This probe closes that gap with one measurable fact instead of a guess: a
    scheduled task writes at the moment `schtasks` records as its Last Run Time.
    If a face's mtime lands inside that task's run window, the writer was the
    task, not a host.  Everything else stays unattributed -- this probe never
    invents an owner.

WHAT IT IS NOT
    It is evidence, not law.  It cannot relax r1907 by itself: a round that reads
    ALL_WRITES_SCHEDULER still has to get the rule changed (GM/committee) before
    it may re-derive shared faces.  It exists so that the next proposal to change
    the rule carries a number, not an opinion.

USAGE
    python Tools/contention_provenance.py                     # latest payload
    python Tools/contention_provenance.py --payload <path> --json <out>
    python Tools/contention_provenance.py --window 20         # seconds
    python Tools/contention_provenance.py --selftest

VERDICTS (exit code)
    0  ALL_WRITES_SCHEDULER   every write in the window matches a task run
    3  HOST_WRITES_PRESENT    at least one write has no scheduler owner
    4  NO_WRITES              the payload carries no write in the window
    2  UNMEASURED             the scheduler table itself could not be read
                              (never report CLEAN because we failed to look)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# Windows: keep the console window out of it (U060 zero-window law).
if os.name == "nt":
    _NO_WINDOW = 0x08000000
else:  # pragma: no cover - only used on Windows
    _NO_WINDOW = 0


def machine_id() -> str:
    p = os.path.join(REPO, "fleet", "machine.json")
    try:
        with io.open(p, encoding="utf-8") as fh:
            return json.load(fh).get("machine_id") or "unknown"
    except Exception:
        return "unknown"


def default_payload(mid: str) -> str:
    return os.path.join(REPO, "results", f"_repo_write_contention.{mid}.json")


# --------------------------------------------------------------------------- #
# scheduler table
# --------------------------------------------------------------------------- #

_TIME_FORMATS = (
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%m/%d/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
)


def parse_ts(text: str):
    """Best-effort wall clock parse; None when the field is not a timestamp."""
    if not text:
        return None
    s = text.strip()
    if not s:
        return None
    for fmt in _TIME_FORMATS:
        try:
            return time.mktime(time.strptime(s, fmt))
        except ValueError:
            continue
    return None


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp936", "gbk", "mbcs"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def list_task_runs(settle_s: float = 0.0):
    """[(task_name, last_run_epoch)] read from `schtasks /query /fo CSV /v`.

    Column order is fixed by schtasks (HostName, TaskName, Next Run Time, Status,
    Logon Mode, Last Run Time, Last Result, ...), so we index by position and
    never by translated header words -- on a zh-CN box those words are Chinese and
    a header-name filter silently returns nothing (r2236).
    """
    cmd = ["schtasks", "/query", "/fo", "CSV", "/v"]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_NO_WINDOW,
            timeout=90,
        )
    except Exception as exc:
        return None, f"schtasks could not run: {type(exc).__name__}: {exc}"
    if proc.returncode != 0:
        return None, f"schtasks rc={proc.returncode}"
    text = _decode(proc.stdout)
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return None, "schtasks produced no rows"
    out = []
    for row in rows[1:]:  # header first
        if len(row) < 6:
            continue
        name = (row[1] or "").strip().lstrip("\\")
        if not name:
            continue
        ts = parse_ts(row[5])
        if ts is not None:
            out.append((name, ts))
    if not out:
        return None, "no parseable Last Run Time in the task table"
    return out, None


# --------------------------------------------------------------------------- #
# attribution
# --------------------------------------------------------------------------- #

def attribute(writes, runs, window_s: float):
    """Split writes into scheduler-owned and unattributed.

    A write belongs to a task when the task's Last Run Time is within `window_s`
    before the write (the task started, then wrote).  Writes strictly earlier
    than every candidate run stay unattributed: we do not stretch the window to
    make a verdict look nicer.
    """
    owned, loose = [], []
    for w in writes:
        mt = w.get("mtime_epoch")
        if mt is None:
            loose.append(dict(w, why="no mtime"))
            continue
        best = None
        for name, ts in runs:
            lag = mt - ts
            if 0 <= lag <= window_s:
                if best is None or lag < best[1]:
                    best = (name, lag)
        if best is None:
            loose.append(dict(w, why="no task ran in the window"))
        else:
            owned.append(dict(w, task=best[0], lag_s=round(best[1], 1)))
    return owned, loose


def judge(writes, owned, loose, runs_ok: bool):
    if not runs_ok:
        return "UNMEASURED", 2, "the scheduler table could not be read"
    if not writes:
        return "NO_WRITES", 4, "the payload carries no write in the window"
    if loose:
        return ("HOST_WRITES_PRESENT", 3,
                f"{len(loose)} of {len(writes)} write(s) have no scheduler owner")
    return ("ALL_WRITES_SCHEDULER", 0,
            f"all {len(writes)} write(s) match a scheduled task run")


# --------------------------------------------------------------------------- #
# selftest
# --------------------------------------------------------------------------- #

def selftest() -> int:
    ok = 0
    fails = []

    def chk(cond, label):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(label)

    base = 1795894000.0
    runs = [("Bigmoney-Arbiter", base + 100.0), ("Bigmoney-CpuFill", base + 300.0)]
    w_in = [{"path": "research/ARBITER-BOARD.md", "mtime_epoch": base + 110.0}]
    w_out = [{"path": "fleet/machines/bm-c.json", "mtime_epoch": base + 500.0}]

    owned, loose = attribute(w_in, runs, 20.0)
    chk(len(owned) == 1 and owned[0]["task"] == "Bigmoney-Arbiter", "run before write owns it")
    chk(not loose, "owned write leaves nothing loose")

    owned, loose = attribute(w_out, runs, 20.0)
    chk(not owned and len(loose) == 1, "outside every window stays unattributed")
    chk(judge(w_out, owned, loose, True)[0] == "HOST_WRITES_PRESENT", "loose write -> HOST_WRITES_PRESENT")

    # a task that ran AFTER the write must not own it (headers say started-then-wrote)
    w = [{"path": "x.md", "mtime_epoch": base + 100.0}]
    owned, loose = attribute(w, [("T", base + 160.0)], 20.0)
    chk(not owned and len(loose) == 1, "a later task run does not own an earlier write")

    chk(judge([], [], [], True)[0] == "NO_WRITES", "empty window -> NO_WRITES")
    chk(judge(w_in, [], [], False)[0] == "UNMEASURED", "unreadable table never reports clean")

    owned, loose = attribute(w_in + w_out, runs, 20.0)
    v, rc, _ = judge(w_in + w_out, owned, loose, True)
    chk((v, rc) == ("HOST_WRITES_PRESENT", 3), "mixed window is not all-scheduler")

    chk(parse_ts("2026/11/29 03:37:44") is not None, "zh-CN timestamp parses")
    chk(parse_ts("2026-11-29 03:37:44") is not None, "ISO-ish timestamp parses")
    chk(parse_ts("N/A") is None, "placeholder does not parse")
    chk(parse_ts("") is None, "empty does not parse")

    total = ok + len(fails)
    for f in fails:
        print("FAIL " + f)
    print(f"selftest {ok}/{total} legs")
    return 0 if not fails else 1


# --------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------- #

def load_writes(payload_path):
    with io.open(payload_path, encoding="utf-8") as fh:
        p = json.load(fh)
    writes = list(p.get("recent_writes") or [])
    return p, writes


def run(args) -> int:
    mid = machine_id()
    path = args.payload or default_payload(mid)
    if not os.path.exists(path):
        print(f"CONTENTION-PROVENANCE UNMEASURED no payload at {path}")
        return 2
    payload, writes = load_writes(path)
    runs, err = list_task_runs()
    runs_ok = runs is not None
    owned, loose = attribute(writes, runs or [], float(args.window))
    verdict, rc, why = judge(writes, owned, loose, runs_ok)

    out = {
        "schema": "contention-provenance/v1",
        "machine_id": mid,
        "probed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "payload": os.path.relpath(path, REPO).replace("\\", "/"),
        "payload_verdict": payload.get("verdict"),
        "window_s": float(args.window),
        "tasks_seen": len(runs or []),
        "scheduler_error": err,
        "verdict": verdict,
        "why": why,
        "scheduler_owned": owned,
        "unattributed": loose,
        "note": ("Evidence only. It cannot relax r1907 by itself: a round that "
                 "reads ALL_WRITES_SCHEDULER still needs the rule changed before "
                 "it may re-derive shared faces."),
    }
    print(f"CONTENTION-PROVENANCE {verdict} rc={rc} machine={mid}")
    print(f"  why: {why}")
    print(f"  payload: {out['payload']} ({payload.get('verdict')}) window={args.window}s tasks={out['tasks_seen']}")
    for w in owned:
        print(f"  task  {w.get('task')} -> {w.get('path')} (lag {w.get('lag_s')}s)")
    for w in loose:
        print(f"  loose {w.get('path')} ({w.get('why')})")
    if err:
        print(f"  scheduler error: {err}")
    if args.json:
        target = args.json
        if not os.path.isabs(target):
            target = os.path.join(REPO, target)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with io.open(target, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"  evidence -> {os.path.relpath(target, REPO)}")
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--payload", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--window", default="20")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
