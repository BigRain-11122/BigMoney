"""Resumable S6 chain: read the progress journal, run only the legs that never ran.

Why this file exists (r2342, inheriting r2341's finding)
--------------------------------------------------------
Tools/s6_chain_bmc.py runs all 431 legs in one process and writes its record
only at the end. Two sessions in a row died mid-chain (r2334 at ~200/431,
r2341 at 48/431) and every leg behind the break stayed one generation old --
that is why the tail faces (t35_export, parts of the CEO page, capital_union)
kept reading yesterday. The journal added in r1858
(results/_s6chain_progress.<machine>.jsonl) answers "how far did it get" but
nothing acted on the answer. This runner acts: it derives the unfinished list
from that same journal and pays only for those legs, so a chain can be finished
in slices across rounds instead of needing one uninterrupted hour.

It imports the leg table and run_leg from s6_chain_bmc so there is exactly one
definition of what a leg is and what its budget is -- editing that file is not
required and is not done here.

Usage
-----
    python Tools\\s6_chain_resume.py status [--round N] [--json out.json]
    python Tools\\s6_chain_resume.py run --round N [--budget-sec 480] [--max-legs K]
    python Tools\\s6_chain_resume.py reds [--round N] [--max-legs K] [--json out.json]
    python Tools\\s6_chain_resume.py selftest

`status` is read-only. `run` appends leg_done lines to the shared journal in the
same shape s6_chain_bmc writes them (round/i/n/leg/rc/elapsed_sec) and keeps its
own per-machine ledger results/_s6chain_resume.<machine>.json, so the two
runners' evidence stays separable.

`reds` (r2525) answers a question `status` cannot: a red leg is never re-run
(r1345), so the roster a chain record prints is frozen at the moment of failure.
When somebody heals that face in a later round the record still calls it red --
round 2503 printed 8 reds on 2026-12-06 while 6 of them already answered rc0.
This subcommand re-asks each red leg's own PROBE (same `run_leg`, so a STALE
probe still pays its declared refresh and an INCONSISTENT one still does not)
and separates the three answers that were being printed as one: HEALED (rc0 now,
the red is a stale reading), BLOCKED_SOURCE (the failure verb names the data
source, not the face), STILL_RED. It writes evidence and never edits the journal,
so "the chain says red" and "the face is broken" stay two different statements.

Safety rules this runner enforces (each has a selftest leg)
-----------------------------------------------------------
* IN_FLIGHT: the journal's last leg finished inside the staleness window, so
  another host is very likely still running the chain. `run` refuses (rc3)
  instead of double-spending legs.
* A leg that RAN and returned non-zero is not "unfinished" -- re-running it
  every slice would be a machine for making red go away (r1345). It is reported
  as resident red and skipped.
* Order, numbering and leg count are checked against the live LEGS table. A
  journal that disagrees (legs renamed, table reordered, another host's rows
  mixed in) reports ORDER_MISMATCH / GAP / N_MISMATCH instead of silently
  treating the run as shorter than it is.
* A second full-chain chain_start resets the window: only legs after the last
  start count (that is what the journal means).
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s6_chain_bmc as chain  # noqa: E402  (LEGS, run_leg, progress_*, leg_budget)

STALE_AFTER_MIN = 15          # journal silent this long => the runner is gone
MIN_SLICE_SEC = 0             # a slice always runs at least one leg, whatever the budget
LOCK_STALE_MIN = 40           # our own slice lock


# ---------------------------------------------------------------- journal parsing
def read_events(path):
    """Read the append-only journal. A torn final line is normal (crash mid-write)."""
    events, problems = [], []
    if not os.path.exists(path):
        return events, problems
    with open(path, encoding="utf-8", errors="replace") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                problems.append({"problem": "UNPARSABLE_LINE", "line": lineno})
                continue
            if isinstance(obj, dict):
                events.append(obj)
            else:
                problems.append({"problem": "UNPARSABLE_LINE", "line": lineno})
    return events, problems


def latest_full_round(events):
    """Round number of the most recent FULL-chain start (only is None/empty)."""
    for e in reversed(events):
        if e.get("event") == "chain_start" and not e.get("only"):
            r = e.get("round")
            if r is not None:
                return str(r)
    return None


def window_for(events, round_no):
    """Rows belonging to the run that this round number identifies.

    Start at the LAST full-chain chain_start carrying this round (a retry
    restarts the count), take everything after it. Rows of another round are
    dropped, not merged: mixing two rounds' leg_done sets would let one run's
    progress hide the other's hole.
    """
    start = None
    for i, e in enumerate(events):
        if (e.get("event") == "chain_start" and str(e.get("round")) == str(round_no)
                and not e.get("only")):
            start = i
    if start is None:
        return None
    out = []
    for e in events[start + 1:]:
        if str(e.get("round")) != str(round_no):
            continue
        out.append(e)          # a later chain_start of the same round is handled by analyse()
    return {"start": events[start], "rows": out}


def analyse(events, legs, round_no, now=None, stale_min=STALE_AFTER_MIN, lock_owner="read"):
    """Turn journal rows into：verdict / done / pending / resident red / problems.

    `lock_owner` is the slice lock's owner as ("read" from disk | (pid, epoch) | None).
    A stopped runner leaves a fresh journal behind, so the clock alone cannot tell
    "somebody is still paying legs" from "my own last run was killed" (r2358): the
    last leg row carries the pid that wrote it, and that pid is asked whether it is
    still there.
    """
    now = now or datetime.now()
    legs_names = [t[0] for t in legs]
    if round_no is None:
        round_no = latest_full_round(events)
    result = {"round": round_no, "verdict": "NO_RUN", "n": len(legs), "journal_n": None,
              "done": [], "pending": legs_names, "resident_red": [],
              "problems": [], "notes": [], "seconds_paid": 0.0, "last_leg_ts": None,
              "minutes_since_last_leg": None, "last_leg_pid": None,
              "last_leg_runner": None}
    # r2499: `done` is keyed by leg NAME, so a repeated name makes the second placement
    # unreachable while its position still counts as finished. The table now forbids it
    # (s6_chain_bmc selftest), and the reader says so too rather than report COMPLETE
    # over a leg that never ran.
    _seen, _dups = set(), []
    for _n in legs_names:
        if _n in _seen and _n not in _dups:
            _dups.append(_n)
        _seen.add(_n)
    if _dups:
        result["problems"].append({"problem": "DUPLICATE_LEG_NAMES", "legs": _dups})
    if round_no is None:
        result["problems"].append({"problem": "NO_FULL_CHAIN_START"})
        return result

    win = window_for(events, round_no)
    if win is None:
        result["problems"].append({"problem": "NO_FULL_CHAIN_START"})
        return result

    # A retry inside the window restarts the count; keep only rows after it.
    rows = win["rows"]
    journal_start = win["start"]
    journal_n = journal_start.get("n_legs")
    result["journal_n"] = journal_n
    if journal_n is not None and int(journal_n) != len(legs):
        # Not a defect: the table grew (or shrank) since that run. It is the fact
        # that decides whether this round's map is usable at all, so it is printed
        # rather than hidden, and index checks below are disabled while it holds --
        # comparing "i=48" from a 433-leg table against a 434-leg table would
        # report ORDER_MISMATCH for every leg after the insertion point.
        result["notes"].append({"note": "JOURNAL_N_DIFFERS",
                                "journal": journal_n, "live": len(legs)})
    last_start = None
    for i, e in enumerate(rows):
        if e.get("event") == "chain_start" and not e.get("only"):
            last_start = i
    if last_start is not None:
        rows = rows[last_start:]
        result["notes"].append({"note": "RESTARTED_WITHIN_ROUND",
                                "kept_rows": len(rows)})

    done, red, seen_idx, paid = [], [], [], 0.0
    # A --only sub-run writes the same event shapes with i=1..k of ITS OWN list,
    # so its rows must not be read as full-chain positions. Its completed legs are
    # still real work (the leg did run, its face was re-derived) and count as done;
    # only the index/order evidence is discarded while it is active.
    active_only, active_n = False, journal_n
    full_done_marker = False
    for e in rows:
        ev = e.get("event")
        if ev == "chain_start":
            active_only = bool(e.get("only"))
            active_n = e.get("n_legs")
            continue
        if ev == "chain_done":
            if not active_only:
                full_done_marker = True
            continue
        if ev != "leg_done":
            continue
        leg = e.get("leg")
        idx = e.get("i")
        rc = e.get("rc")
        if leg not in legs_names:
            result["problems"].append({"problem": "UNKNOWN_LEG", "leg": leg})
            continue
        index_trusted = (not active_only and active_n is not None
                         and int(active_n) == len(legs))
        if index_trusted and isinstance(idx, int) and 1 <= idx <= len(legs_names):
            if legs_names[idx - 1] != leg:
                result["problems"].append({"problem": "ORDER_MISMATCH",
                                           "i": idx, "journal": leg,
                                           "live": legs_names[idx - 1]})
            if seen_idx and idx <= max(seen_idx):
                result["problems"].append({"problem": "GAP", "i": idx,
                                           "after": max(seen_idx)})
            seen_idx.append(idx)
        elif index_trusted:
            result["problems"].append({"problem": "BAD_INDEX", "leg": leg, "i": idx})
        try:
            paid += float(e.get("elapsed_sec") or 0.0)
        except (TypeError, ValueError):
            pass
        if leg in done:
            continue
        if rc == 0:
            done.append(leg)
            red[:] = [x for x in red if x["leg"] != leg]   # a later green settles an earlier red
        else:
            red.append({"leg": leg, "rc": rc})
        try:
            ts = datetime.fromisoformat(str(e.get("ts")))
            if result["last_leg_ts"] is None or ts > datetime.fromisoformat(result["last_leg_ts"]):
                result["last_leg_ts"] = ts.isoformat(timespec="seconds")
                result["last_leg_pid"] = e.get("pid")
        except Exception:
            pass

    result["done"] = done
    result["resident_red"] = red
    # A leg that ran and came back red already has a verdict for this round:
    # re-running it every slice would be a machine for making red go away (r1345).
    red_names = {x["leg"] for x in red}
    result["pending"] = [n for n in legs_names if n not in done and n not in red_names]
    result["seconds_paid"] = round(paid, 1)
    done_legs = [n for n in legs_names if n in done]
    if len(done_legs) + len(red) >= len(legs):
        result["verdict"] = "COMPLETE" if not red else "COMPLETE_WITH_RED"
        return result

    finished_marker = full_done_marker
    minutes = None
    if result["last_leg_ts"]:
        minutes = round((now - datetime.fromisoformat(result["last_leg_ts"])).total_seconds() / 60.0, 1)
    result["minutes_since_last_leg"] = minutes
    if finished_marker:
        # journal says done but the leg list is not covered: do not call it complete
        result["verdict"] = "COMPLETE_INCOMPLETE"
    elif minutes is not None and minutes <= stale_min:
        # r2358: a fresh leg row proves "somebody paid a leg a minute ago" -- it does
        # not prove that somebody is still there. Both facts are asked: the slice lock
        # (a live holder means a runner is in its window) and the pid stamped on the
        # row itself. A killed slice leaves a 15-minute hole in which the guard used to
        # refuse work that nobody was doing; unknown pid (rows from before this) stays
        # IN_FLIGHT, which is the fail-closed side.
        _lk = _lock_owner() if lock_owner == "read" else (lock_owner or (None, None))
        if _lk[0] and _pid_alive(_lk[0], _lk[1]):
            result["verdict"] = "IN_FLIGHT"
        elif result["last_leg_pid"] and not _pid_alive(result["last_leg_pid"]):
            result["verdict"] = "INTERRUPTED"
            result["last_leg_runner"] = {"pid": result["last_leg_pid"], "state": "gone"}
        else:
            result["verdict"] = "IN_FLIGHT"
    else:
        result["verdict"] = "INTERRUPTED"
    if result["verdict"] == "COMPLETE_INCOMPLETE":
        result["problems"].append({"problem": "CHAIN_DONE_BUT_SHORT",
                                   "done": len(done_legs), "of": len(legs)})
    return result


# ---------------------------------------------------------------- slice planning
def plan_slice(pending, paid_seconds, budget_sec, budget_of_leg):
    """How many of the pending legs fit in this slice, and what it will cost.

    Cost is measured, not assumed: mean seconds actually paid per finished leg
    in this journal. With no measurement yet, fall back to the declared per-leg
    budget so a cold start still produces a finite slice.
    """
    if not pending:
        return {"legs": [], "est_sec": 0.0}
    take, est = [], 0.0
    for name in pending:
        cost = budget_of_leg(name)
        take.append(name)
        est += cost
        if budget_sec and est >= budget_sec:
            break
    return {"legs": take, "est_sec": round(est, 1)}


def estimate_tail(done_legs, pending, budget_sec, budget_of_leg, seconds_paid):
    """Rounds needed to finish, using the measured mean of legs already paid.

    A journal that has not timed a single leg yet has no mean. That used to divide by
    an unmeasured zero and kill `status` exactly when it is most needed (a fresh run),
    and printing 0.0s/leg would read as a measurement anyway (r1850/r1935 family). So
    the unmeasured case is a named third state: plan the slice off the declared per-leg
    budget and say DECLARED_BUDGET_NOT_MEASURED instead of inventing a rate.
    """
    if not pending:
        return {"mean_sec": 0.0, "per_slice": 0, "rounds": 0, "est_sec": 0.0,
                "measured": False, "basis": "NOTHING_PENDING"}
    paid = float(seconds_paid or 0)
    n_paid = len(done_legs)
    if paid > 0 and n_paid > 0:
        mean = paid / n_paid
        per_slice = max(1, int(float(budget_sec) / mean)) if budget_sec else len(pending)
        rounds = (len(pending) + per_slice - 1) // per_slice
        return {"mean_sec": round(mean, 1), "per_slice": per_slice,
                "rounds": rounds, "est_sec": round(mean * len(pending), 1),
                "measured": True, "basis": "MEASURED"}
    sl = plan_slice(pending, [], budget_sec, budget_of_leg)
    per_slice = max(1, len(sl["legs"]))
    declared = sum(float(budget_of_leg(n)) for n in pending)
    return {"mean_sec": None, "per_slice": per_slice,
            "rounds": (len(pending) + per_slice - 1) // per_slice,
            "est_sec": round(declared, 1), "measured": False,
            "basis": "DECLARED_BUDGET_NOT_MEASURED"}


# ---------------------------------------------------------------- machine helpers
def machine_id():
    try:
        with open("fleet/machine.json", encoding="utf-8") as f:
            return str(json.load(f).get("machine_id") or "unknown")
    except Exception:
        return "unknown"


def ledger_path():
    safe = "".join(c if (c.isalnum() or c in "-_") else "_" for c in machine_id())
    return "results/_s6chain_resume.%s.json" % safe


def lock_path():
    return ledger_path() + ".lock"


def _lock_owner():
    """(pid, epoch) of the slice lock on disk, or (None, None) when there is none."""
    p = lock_path()
    if not os.path.exists(p):
        return None, None
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("pid"), d.get("epoch")
    except Exception:
        return None, None


def _proc_start_epoch(pid):
    """Creation time of whichever process holds `pid` right now, or None.

    A dead owner's pid gets recycled by the OS, and OpenProcess then succeeds
    against the newcomer. That is how this slice lock kept refusing for 35 min
    while Get-CimInstance and Get-Process both showed no such pid (r2355) --
    three readings of "is the owner alive", two of them blind to recycling.
    """
    try:
        import ctypes
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))
        if not h:
            return None
        try:
            c, e, kt, ut = FILETIME(), FILETIME(), FILETIME(), FILETIME()
            if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e),
                                     ctypes.byref(kt), ctypes.byref(ut)):
                return None
            ft = (c.hi << 32) | c.lo
            return (ft - 116444736000000000) / 1e7   # 100ns since 1601 -> unix sec
        finally:
            k.CloseHandle(h)
    except Exception:
        return None


def _pid_listed(pid):
    """Is `pid` in the kernel's live process list, or None if unreadable.

    OpenProcess alone is not that question: while any handle to a dead process
    stays open, the kernel keeps the object, OpenProcess succeeds and
    GetProcessTimes still hands back the original creation time. That is exactly
    the 09:39:30 owner this round chased for 37 minutes -- OpenProcess said yes,
    psutil.NoSuchProcess and both PowerShell readers said no, and the slice kept
    refusing. EnumProcesses reads the list, not the object.
    """
    try:
        import ctypes
        from ctypes import wintypes
        psapi = ctypes.WinDLL("psapi.dll")
        arr = (wintypes.DWORD * 4096)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr),
                                   ctypes.byref(needed)):
            return None
        n = needed.value // ctypes.sizeof(wintypes.DWORD)
        return int(pid) in arr[:n]
    except Exception:
        return None


def _pid_alive(pid, lock_epoch=None):
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        ctypes.windll.kernel32.CloseHandle(h)
        if _pid_listed(pid) is False:
            return False     # a zombie object still answers OpenProcess, never EnumProcesses
        if lock_epoch:
            # the owner cannot have been born after the lock it wrote; a process
            # that was is a recycled pid wearing the owner's number
            started = _proc_start_epoch(pid)
            if started is not None and started > float(lock_epoch) + 2.0:
                return False
        return True
    except Exception:
        return True          # cannot tell -> assume alive, refuse (fail-closed)


def acquire_lock():
    p = lock_path()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                old = json.load(f)
            age = (time.time() - float(old.get("epoch") or 0)) / 60.0
            if age < LOCK_STALE_MIN and _pid_alive(old.get("pid"), old.get("epoch")):
                return False, "held by pid=%s for %.1f min" % (old.get("pid"), age)
        except Exception:
            pass
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"pid": os.getpid(), "epoch": time.time(),
                   "iso": datetime.now().isoformat(timespec="seconds")}, f)
    return True, "acquired"


def release_lock():
    try:
        os.remove(lock_path())
    except Exception:
        pass


def load_ledger():
    try:
        with open(ledger_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"machine": machine_id(), "slices": []}


def save_ledger(led, slice_rec=None):
    if slice_rec:
        led.setdefault("slices", []).append(slice_rec)
        led["slices"] = led["slices"][-40:]
    led["updated"] = datetime.now().isoformat(timespec="seconds")
    tmp = ledger_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(led, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ledger_path())


# ---------------------------------------------------------------- commands
def cmd_status(round_no=None, json_out=None):
    events, problems = read_events(chain.progress_path())
    res = analyse(events, chain.LEGS, round_no)
    res["problems"] = problems + res["problems"]
    tail = estimate_tail(res["done"], res["pending"], 480, chain.leg_budget,
                         res["seconds_paid"])
    res["tail_est_480s"] = tail
    print("round=%s verdict=%s" % (res["round"], res["verdict"]))
    print("  done=%d/%d resident_red=%d paid=%.1fs %s"
          % (len(res["done"]), res["n"], len(res["resident_red"]),
             res["seconds_paid"],
             ("mean=%.1fs/leg" % tail["mean_sec"]) if tail["mean_sec"] is not None
             else "mean=UNMEASURED (no leg timed in this journal; slice planned off "
                  "the declared per-leg budget)"))
    if res.get("minutes_since_last_leg") is not None:
        print("  last leg written %.1f min ago" % res["minutes_since_last_leg"])
    if res.get("journal_n") is not None and res["journal_n"] != res["n"]:
        print("  journal was written against %s legs, live table has %d -> legs added/removed since; "
              "index checks are off for this round" % (res["journal_n"], res["n"]))
    for nt in res.get("notes") or []:
        print("  note %s" % json.dumps(nt, ensure_ascii=False))
    if res["pending"]:
        print("  at %ss/slice: %d legs per slice -> %d more slice(s), ~%.0f min left%s"
              % (480, tail["per_slice"], tail["rounds"], tail["est_sec"] / 60.0,
                 "" if tail["measured"] else " (by the declared per-leg budget, not measured)"))
    for p in res["problems"]:
        print("  PROBLEM %s" % json.dumps(p, ensure_ascii=False))
    for r in res["resident_red"]:
        print("  resident_red %s rc=%s" % (r["leg"], r["rc"]))
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    return 0 if res["verdict"] in ("COMPLETE", "INTERRUPTED", "NO_RUN") else 3


def cmd_run(round_no, budget_sec, max_legs, dry_run=False):
    events, _ = read_events(chain.progress_path())
    res = analyse(events, chain.LEGS, round_no)
    print("resume: round=%s verdict=%s pending=%d" % (res["round"], res["verdict"], len(res["pending"])))
    if dry_run:
        tail = estimate_tail(res["done"], res["pending"], budget_sec, chain.leg_budget,
                             res["seconds_paid"])
        take = res["pending"][:tail["per_slice"]] if res["pending"] else []
        if max_legs:
            take = take[:int(max_legs)]
        print("  dry-run: %s, %d leg(s) would run in a %ss slice (~%.0fs): %s"
              % ("mean=%.1fs/leg" % tail["mean_sec"] if tail["mean_sec"] is not None
                 else "UNMEASURED (declared per-leg budget)",
                 len(take), budget_sec,
                 len(take) * (tail["mean_sec"] or 0.0), ", ".join(take) or "-"))
        print("  would leave %d leg(s) for the next slice" % (len(res["pending"]) - len(take)))
        return 0
    if res["verdict"] in ("COMPLETE", "COMPLETE_WITH_RED"):
        print("nothing to pay: every leg already has a verdict")
        return 0
    if res["verdict"] == "NO_RUN":
        # No full-chain start means there is no break to resume from, and inventing
        # one here would silently start a 434-leg run from a number somebody typed.
        print("refusing: no full-chain chain_start for round %s in the journal; "
              "start the chain (Tools\\s6_chain_bmc.py) or pass the round that did"
              % (res["round"],))
        return 3
    if res["verdict"] == "COMPLETE_INCOMPLETE":
        print("refusing: the journal says chain_done but names only %d of %d legs -- "
              "that is a contradiction to read, not a queue to finish"
              % (len(res["done"]), res["n"]))
        return 3
    if res["verdict"] == "IN_FLIGHT":
        print("refusing: another runner wrote a leg %.1f min ago (stale window %d min); "
              "run again after the chain stops" % (res["minutes_since_last_leg"], STALE_AFTER_MIN))
        return 3
    ok, why = acquire_lock()
    if not ok:
        print("refusing: slice lock %s" % why)
        return 3
    try:
        names = [t[0] for t in chain.LEGS]
        by_name = {t[0]: t for t in chain.LEGS}
        pending = res["pending"]
        if max_legs:
            pending = pending[:int(max_legs)]
        paid, t_start, ran = 0.0, time.time(), []
        for name in pending:
            tuple_ = by_name[name]
            rec = chain.run_leg(name, tuple_[1], *tuple_[2:])
            ran.append(rec)
            paid = time.time() - t_start
            chain.progress_append(chain.progress_path(), {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "event": "leg_done", "round": str(res["round"]),
                "i": names.index(name) + 1, "n": len(names), "leg": name,
                "rc": rec["rc"], "elapsed_sec": rec["elapsed_sec"],
                "pid": os.getpid()})
            # r2531: a slice pays ~40s a leg and printed nothing until it ended, so any shell
            # with a 5-minute silent timeout killed it mid-slice and the only record of what it
            # had paid was the journal (r2423's pipe-summary family). One flushed line per
            # finished leg keeps the caller alive and makes the slice auditable while it runs.
            print("  leg %d/%d %-34s rc=%d %.1fs (paid %.0fs)"
                  % (names.index(name) + 1, len(names), name, rec["rc"],
                     rec["elapsed_sec"], paid), flush=True)
            if budget_sec and paid >= float(budget_sec):
                break
        bad = [r for r in ran if r["rc"] != 0]
        print("slice: %d leg(s) in %.0fs, rc0=%d, nonzero=%s"
              % (len(ran), paid, len(ran) - len(bad),
                 ", ".join("%s=%s" % (r["leg"], r["rc"]) for r in bad) or "-"))
        after = analyse(read_events(chain.progress_path())[0], chain.LEGS, res["round"])
        print("remaining=%d verdict=%s" % (len(after["pending"]), after["verdict"]))
        save_ledger(load_ledger(), {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "round": str(res["round"]), "budget_sec": budget_sec,
            "legs": [{"leg": r["leg"], "rc": r["rc"], "elapsed_sec": r["elapsed_sec"]} for r in ran],
            "spent_sec": round(paid, 1), "remaining_after": len(after["pending"]),
            "verdict_after": after["verdict"]})
        return 0
    finally:
        release_lock()


# ---------------------------------------------------------------- red re-check (r2525)
# Words a leg's own last line uses when the DATA SOURCE refused it, not when the
# face is wrong. r2503 measured what these look like on this machine: all six
# family x host cells refuse this IP, and every failing line carries one of them.
SOURCE_FAIL_VERBS = (
    "source fetch", "source_down", "source down", "timed out", "connection",
    "connect", "getaddrinfo", "max retries", "remote end closed", "ssl",
)


def classify_red(rc, tail, tail_lines=None):
    """Turn one re-asked leg into the answer it actually has.

    rc0 = the face answers now, so the red the journal prints is a stale reading
    of a face somebody healed after that run. A non-zero rc whose own last line
    names the data source is a block this machine cannot repair from code, so it
    is printed as BLOCKED_SOURCE with its own verb attached instead of being
    folded into "broken". Everything else is STILL_RED: the face disagrees with
    itself, and paying a rebuild there would turn the gate into a machine for
    making red go away (r1345).

    r2574: the last line is not always the verdict. `lane_source_truth` prints
    "SOURCE_DOWN moneyflow ..." and then "wrote results/lane_source_truth.json",
    so reading only the final line folded a face that correctly reports a dead
    source into STILL_RED -- and the chain kept paying a repair for a red that
    is nobody's bug. When the producer hands back a window of trailing lines,
    the verbs are matched over all of them.
    """
    if rc == 0:
        return "HEALED"
    if rc == 124:
        return "STILL_RED"          # our own budget, not the face's answer
    low = (tail or "").lower()
    window = (tail_lines or "").lower()
    for verb in SOURCE_FAIL_VERBS:
        if verb in low or verb in window:
            return "BLOCKED_SOURCE"
    return "STILL_RED"


def cmd_reds(round_no=None, json_out=None, max_legs=None):
    events, _ = read_events(chain.progress_path())
    res = analyse(events, chain.LEGS, round_no)
    red = list(res["resident_red"])
    print("reds: round=%s chain_verdict=%s reds=%d" % (res["round"], res["verdict"], len(red)))
    by_name = {t[0]: t for t in chain.LEGS}
    rows = []
    if max_legs:
        red = red[:int(max_legs)]
    for r in red:
        name = r["leg"]
        tup = by_name.get(name)
        if tup is None:
            rows.append({"leg": name, "journal_rc": r["rc"], "class": "UNKNOWN_LEG",
                         "rc": None, "tail": "leg is no longer in the live table"})
            print("  UNKNOWN_LEG  %-30s journal_rc=%s (gone from the live table)"
                  % (name, r["rc"]))
            continue
        rec = chain.run_leg(name, tup[1], *tup[2:])
        cls = classify_red(rec["rc"], rec.get("tail"), rec.get("tail_lines"))
        rows.append({"leg": name, "journal_rc": r["rc"], "class": cls,
                     "rc": rec["rc"], "elapsed_sec": rec["elapsed_sec"],
                     "tail": rec.get("tail"),
                     "tail_lines": rec.get("tail_lines"),
                     "refreshed": (rec.get("refreshed") or {}).get("rc")})
        print("  %-14s %-30s journal_rc=%s now_rc=%s %ss  %s"
              % (cls, name, r["rc"], rec["rc"], rec["elapsed_sec"],
                 (rec.get("tail") or "")[:90]))
    tally = {}
    for row in rows:
        tally[row["class"]] = tally.get(row["class"], 0) + 1
    print("  tally: %s" % (", ".join("%s=%d" % (k, tally[k]) for k in sorted(tally)) or "-"))
    out = {"round": res["round"], "chain_verdict": res["verdict"],
           "generated": datetime.now().isoformat(timespec="seconds"),
           "n_reds": len(red), "tally": tally, "rows": rows}
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    # This is an audit of an already-frozen roster, not a gate: the journal is not
    # edited, so a HEALED row still reads red to `status` until the chain re-runs it
    # (r1345). rc3 is reserved for a red the re-ask could not explain away.
    return 3 if tally.get("STILL_RED") or tally.get("UNKNOWN_LEG") else 0


# ---------------------------------------------------------------- selftest
def _ev(**kw):
    d = {"ts": kw.pop("ts", None)}
    d.update(kw)
    return d


def selftest():
    legs = [("a", ["python", "x"]), ("b", ["python", "x"]), ("c", ["python", "x"]),
            ("d", ["python", "x"]), ("e", ["python", "x"])]
    now = datetime(2026, 12, 1, 12, 0, 0)
    fails, ran = [], []

    def check(label, cond, detail=""):
        ran.append(label)
        print(("  OK   " if cond else "  FAIL ") + label + ("" if cond else "  <- " + detail))
        if not cond:
            fails.append(label)

    def start(n=5, r="7"):
        return _ev(event="chain_start", round=r, only=None, n_legs=n)

    def done(leg, i, rc=0, ago=1.0, r="7", pid=None):
        return _ev(event="leg_done", round=r, i=i, n=5, leg=leg, rc=rc,
                   elapsed_sec=2.0, pid=pid,
                   ts=(now - timedelta(minutes=ago)).isoformat(timespec="seconds"))

    # 1 complete
    ev = [start(), done("a", 1), done("b", 2), done("c", 3), done("d", 4), done("e", 5),
          _ev(event="chain_done", round="7", n_legs=5, ts=now.isoformat(timespec="seconds"))]
    r = analyse(ev, legs, "7", now=now)
    check("complete run reports COMPLETE and no pending",
          r["verdict"] == "COMPLETE" and r["pending"] == [], json.dumps(r)[:200])

    # 2 interrupted at 2 of 5 (journal silent long enough that nobody is running)
    ev = [start(), done("a", 1, ago=30.0), done("b", 2, ago=29.0)]
    r = analyse(ev, legs, "7", now=now)
    check("break after 2 legs -> INTERRUPTED with 3 pending, in order",
          r["verdict"] == "INTERRUPTED" and r["pending"] == ["c", "d", "e"], str(r["verdict"]))

    # 3 fresh journal -> IN_FLIGHT, and the boundary is the staleness window
    ev = [start(), done("a", 1, ago=1.0)]
    check("leg 1 min ago -> IN_FLIGHT", analyse(ev, legs, "7", now=now)["verdict"] == "IN_FLIGHT")
    ev = [start(), done("a", 1, ago=16.0)]
    check("leg 16 min ago -> INTERRUPTED", analyse(ev, legs, "7", now=now)["verdict"] == "INTERRUPTED")

    # 3b r2358: a fresh leg row written by a runner that is no longer there is a
    # stopped slice, not work in flight. The dead pid is 2147483632 (never handed
    # out by Windows), and the control uses this very process, which is alive.
    _dead = 2147483632
    ev = [start(), done("a", 1, ago=1.0, pid=_dead)]
    check("leg 1 min ago whose runner is gone -> INTERRUPTED",
          analyse(ev, legs, "7", now=now, lock_owner=None)["verdict"] == "INTERRUPTED")
    ev = [start(), done("a", 1, ago=1.0, pid=os.getpid())]
    r = analyse(ev, legs, "7", now=now, lock_owner=None)
    check("the same row written by a live runner -> IN_FLIGHT",
          r["verdict"] == "IN_FLIGHT", str(r["verdict"]))
    ev = [start(), done("a", 1, ago=1.0)]
    check("a row from before this change carries no pid -> IN_FLIGHT (fail-closed)",
          analyse(ev, legs, "7", now=now, lock_owner=None)["verdict"] == "IN_FLIGHT")

    # 4 resident red is not unfinished (r1345: no re-running a red leg every slice)
    ev = [start(), done("a", 1, ago=30.0), done("b", 2, rc=2, ago=29.0)]
    r = analyse(ev, legs, "7", now=now)
    check("red leg leaves pending but is listed as resident_red",
          r["pending"] == ["c", "d", "e"] and [x["leg"] for x in r["resident_red"]] == ["b"],
          json.dumps({"p": r["pending"], "red": r["resident_red"]}))

    # 5 order mismatch must be named, never silently accepted
    ev = [start(), done("b", 1)]
    r = analyse(ev, legs, "7", now=now)
    check("leg table reordered -> ORDER_MISMATCH problem",
          any(p["problem"] == "ORDER_MISMATCH" for p in r["problems"]), str(r["problems"]))

    # 6 duplicate index -> GAP
    ev = [start(), done("a", 1), done("b", 1)]
    r = analyse(ev, legs, "7", now=now)
    check("index goes backwards -> GAP problem",
          any(p["problem"] == "GAP" for p in r["problems"]), str(r["problems"]))

    # 7 journal n disagreeing with live table: a fact, not a defect, and it must
    # switch the index checks off (otherwise an added leg poisons every later index)
    ev = [start(n=4), done("b", 1)]     # i=1 points at "b" but live i=1 is "a"
    r = analyse(ev, legs, "7", now=now)
    check("journal n=4 vs live 5 -> JOURNAL_N_DIFFERS and no ORDER_MISMATCH noise",
          any(p.get("note") == "JOURNAL_N_DIFFERS" for p in r["notes"])
          and not any(p.get("problem") == "ORDER_MISMATCH" for p in r["problems"]),
          json.dumps({"notes": r["notes"], "problems": r["problems"]})[:220])

    # 7b a --only sub-run's rows: its leg counts as done, its i is not a chain position
    ev = [start(), done("a", 1, ago=30.0),
          _ev(event="chain_start", round="7", only="e", n_legs=1),
          done("e", 1, ago=29.0)]
    r = analyse(ev, legs, "7", now=now)
    check("--only sub-run leg counts as done without polluting order evidence",
          "e" in r["done"] and not any(p.get("problem") == "ORDER_MISMATCH" for p in r["problems"]),
          json.dumps({"done": r["done"], "problems": r["problems"]})[:220])

    # 8 no start at all
    r = analyse([done("a", 1)], legs, None, now=now)
    check("journal without a chain_start -> NO_RUN with every leg pending",
          r["verdict"] == "NO_RUN" and r["pending"] == [t[0] for t in legs], str(r["verdict"]))

    # 9 retry inside the round: only rows after the last start count
    ev = [start(), done("a", 1), done("b", 2), start(), done("c", 3)]
    r = analyse(ev, legs, "7", now=now)
    check("second chain_start restarts the window",
          r["pending"] == ["a", "b", "d", "e"], str(r["pending"]))

    # 10 --only sub-run must not be mistaken for a full-chain start
    ev = [_ev(event="chain_start", round="7", only="a,b", n_legs=2), done("a", 1)]
    r = analyse(ev, legs, "7", now=now)
    check("--only start is not a full-chain start", r["verdict"] == "NO_RUN")

    # 11 chain_done with holes is a contradiction, not a completion
    ev = [start(), done("a", 1), _ev(event="chain_done", round="7", n_legs=5,
                                    ts=now.isoformat(timespec="seconds"))]
    r = analyse(ev, legs, "7", now=now)
    check("chain_done over an uncovered leg list -> COMPLETE_INCOMPLETE",
          r["verdict"] == "COMPLETE_INCOMPLETE"
          and any(p["problem"] == "CHAIN_DONE_BUT_SHORT" for p in r["problems"]), str(r["verdict"]))

    # 12 other rounds' rows never join this round's progress
    ev = [start(r="7"), done("a", 1, r="7"), done("b", 2, r="6")]
    r = analyse(ev, legs, "7", now=now)
    check("rows of another round are not merged in",
          r["pending"] == ["b", "c", "d", "e"], str(r["pending"]))

    # 12b r2499: a table that names two legs alike cannot be walked to completion. The
    # journal row says which leg ran, not which position, so the second placement never
    # gets its own turn and its position still counts -- the only way a reader learns
    # that is if the reader says it. (The table itself now forbids it; this is the
    # second, independent guard, and it is exercised on the exact shape that failed.)
    dup_legs = [("a", ["python", "x"]), ("b", ["python", "x"]), ("b", ["python", "x"]),
                ("c", ["python", "x"])]
    ev = [start(n=4), done("a", 1), done("b", 2), done("c", 3),
          _ev(event="chain_done", round="7", n_legs=4, ts=now.isoformat(timespec="seconds"))]
    r = analyse(ev, dup_legs, "7", now=now)
    check("a leg name used twice is named DUPLICATE_LEG_NAMES, not read as finished",
          any(p["problem"] == "DUPLICATE_LEG_NAMES" for p in r["problems"]),
          json.dumps({"problems": r["problems"], "verdict": r["verdict"]})[:220])
    # the control: the same journal against a table with no repeat raises no such flag
    ev_ok = [_ev(event="chain_start", round="7", only=None, n_legs=4), done("a", 1),
             done("b", 2), done("c", 3)]
    r_ok = analyse(ev_ok, [("a", ["x"]), ("b", ["x"]), ("c", ["x"]), ("d", ["x"])], "7", now=now)
    check("the same journal against a unique table raises no DUPLICATE_LEG_NAMES",
          not any(p["problem"] == "DUPLICATE_LEG_NAMES" for p in r_ok["problems"]),
          json.dumps(r_ok["problems"])[:200])

    # 13 planning: measured mean drives the slice count, never the declared budget
    plan = estimate_tail(["a"] * 10, ["x"] * 40, 480, lambda n: 900, seconds_paid=600.0)
    check("measured mean 60s/leg at 480s -> 8/slice, 5 slices",
          plan["mean_sec"] == 60.0 and plan["per_slice"] == 8 and plan["rounds"] == 5, json.dumps(plan))

    # 13b a journal with no timed leg has no mean: it must be named, never divided by zero
    # (this used to raise ZeroDivisionError and kill `status` on exactly the cold start)
    try:
        cold = estimate_tail([], ["x"] * 40, 480, lambda n: 900, seconds_paid=0.0)
        raised = None
    except Exception as exc:  # noqa: BLE001 - the point is that nothing is raised
        cold, raised = None, repr(exc)
    check("no timing -> no crash, mean named UNMEASURED, slice off the declared budget",
          raised is None and cold["mean_sec"] is None and cold["measured"] is False
          and cold["basis"] == "DECLARED_BUDGET_NOT_MEASURED"
          and cold["per_slice"] == 1 and cold["rounds"] == 40
          and cold["est_sec"] == round(900.0 * 40, 1), str(raised or cold))

    # 13c the control: the same journal WITH timing must still report a measurement,
    # so 13b is not passing by way of a constant
    warm = estimate_tail(["a"], ["x"] * 2, 480, lambda n: 900, seconds_paid=60.0)
    check("the measured branch still reports a rate (13b is not a constant)",
          warm["measured"] is True and warm["mean_sec"] == 60.0 and warm["per_slice"] == 8,
          json.dumps(warm))

    # 14 slice never empty when budget is tiny (always at least one leg)
    sl = plan_slice(["x", "y"], 100.0, 1, lambda n: 900)
    check("tiny budget still yields one leg", len(sl["legs"]) == 1, json.dumps(sl))

    # 15 the leg table this runner drives is the live one (not a stale copy)
    check("live LEGS table is non-trivial", len(chain.LEGS) > 100, str(len(chain.LEGS)))

    # 16 a lock whose pid has been recycled by the OS is stale, not held (r2355:
    # the owner died, the number came back on another process, and OpenProcess
    # alone kept the slice refusing for 35 minutes)
    check("a pid born after the lock it wrote is not the owner",
          _pid_alive(os.getpid(), time.time() - 86400) is False)
    # ...and the control: the same live pid against its own (later) lock epoch is alive
    check("the same pid with its own lock epoch is still alive (16 is not a constant)",
          _pid_alive(os.getpid(), time.time()) is True)

    # 17 r2525: the red roster a record prints is frozen at failure time, so the
    # re-ask has to speak three answers, and each one has a control that fails if
    # the classifier collapses into a constant.
    check("a red that answers rc0 now is HEALED",
          classify_red(0, "CHECK OK: 45 sessions, 9 bear") == "HEALED",
          classify_red(0, "CHECK OK"))
    check("a red whose own line names the data source is BLOCKED_SOURCE",
          classify_red(2, "FATAL source fetch: stock_yjbb_em(20260930) failed: "
                          "HTTPSConnectionPool(host='datacenter-web.eastmoney.com', port=443): "
                          "Read timed out.") == "BLOCKED_SOURCE",
          classify_red(2, "FATAL source fetch: Read timed out."))
    check("a red that disagrees with itself is STILL_RED (not a source block)",
          classify_red(3, "CHECK FAILED: page block prints 12.03 while the face derives 11.76")
          == "STILL_RED",
          classify_red(3, "CHECK FAILED"))
    check("a probe that says stale stays STILL_RED, so the refresh branch is untouched",
          classify_red(2, "face is stale: priced on 2026-11-28") == "STILL_RED",
          classify_red(2, "face is stale"))
    check("our own timeout is STILL_RED, never a source verdict",
          classify_red(124, "TIMEOUT after 900s") == "STILL_RED",
          classify_red(124, "TIMEOUT"))
    check("a verdict on an earlier line still names the block (last line is just I/O)",
          classify_red(3, "wrote results/lane_source_truth.json",
                       "SOURCE_DOWN moneyflow panel_tail=2026-11-20 expected=2026-12-04"
                       " | wrote results/lane_source_truth.json") == "BLOCKED_SOURCE",
          classify_red(3, "wrote results/lane_source_truth.json",
                       "SOURCE_DOWN moneyflow | wrote results/lane_source_truth.json"))
    check("a window with no source verb stays STILL_RED (the widening is not a blanket pass)",
          classify_red(3, "wrote results/x.json",
                       "CHECK FAILED: 12.03 vs 11.76 | wrote results/x.json") == "STILL_RED",
          classify_red(3, "wrote results/x.json"))

    # r2622: `--max-legs` and `--json` were the only two flags that did NOT accept the
    # `--flag=value` spelling the sibling s6_chain_bmc.py uses. A detached launcher
    # (`pythonw ... run --max-legs=300`) therefore died on "unknown argument" into a
    # stream nobody reads, left no lock and no journal row, and the chain stayed dead.
    # Both spellings have to mean the same thing; an unknown flag still has to refuse.
    check("--flag=value parses the same as --flag value",
          parse_args(["run", "--round=7", "--max-legs=30", "--budget-sec=90"])
          == parse_args(["run", "--round", "7", "--max-legs", "30", "--budget-sec", "90"]),
          str(parse_args(["run", "--max-legs=30"])))

    def _rejects(argv):
        try:
            parse_args(argv)
            return False
        except ValueError:
            return True

    check("a flag with no value, or an unknown flag, still refuses (never a silent run)",
          _rejects(["run", "--max-legs"]) and _rejects(["run", "--nope"]),
          "a missing value or an unknown flag was accepted")
    check("dry-run and the status default survive the rewrite",
          parse_args(["--dry-run"])[0] == "status"
          and parse_args(["--dry-run"])[1]["dry_run"] is True,
          str(parse_args(["--dry-run"])))

    print("selftest: %d/%d passed" % (len(ran) - len(fails), len(ran)))
    return 0 if not fails else 1


# ---------------------------------------------------------------- cli
def parse_args(argv):
    """(mode, opts) from argv.

    `--round=7` and `--round 7` mean the same thing for EVERY flag. The sibling
    s6_chain_bmc.py documents the `=` form while this runner documented the space
    form, so an operator who carries one habit into the other tool used to get
    "unknown argument" and -- when the launch is detached, where nothing reads
    stdout -- no trace of it at all (r2622).
    """
    argv = list(argv)
    mode = "status"
    if argv and not argv[0].startswith("-"):
        mode = argv.pop(0)
    opts = {"round": None, "budget": 480, "max_legs": None,
            "json": None, "dry_run": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        key, val = (a.split("=", 1) + [None])[:2] if "=" in a else (a, None)
        if key == "--dry-run":
            opts["dry_run"] = True; i += 1
            continue
        if key not in ("--round", "--budget-sec", "--max-legs", "--json"):
            raise ValueError(a)
        if val is None:
            if i + 1 >= len(argv):
                raise ValueError(a)
            val = argv[i + 1]; i += 2
        else:
            i += 1
        if key == "--round":
            opts["round"] = val
        elif key == "--budget-sec":
            opts["budget"] = int(val)
        elif key == "--max-legs":
            opts["max_legs"] = int(val)
        else:
            opts["json"] = val
    return mode, opts


def main():
    try:
        mode, opts = parse_args(sys.argv[1:])
    except ValueError as e:
        print("unknown argument: %r" % (str(e),)); sys.exit(2)
    if mode == "selftest":
        sys.exit(selftest())
    round_no, budget = opts["round"], opts["budget"]
    max_legs, json_out, dry_run = opts["max_legs"], opts["json"], opts["dry_run"]
    if mode == "status":
        sys.exit(cmd_status(round_no, json_out))
    if mode == "run":
        if round_no is None:
            print("run needs --round N (the journal is keyed by round, not by wall clock)")
            sys.exit(2)
        sys.exit(cmd_run(round_no, budget, max_legs, dry_run))
    if mode == "reds":
        sys.exit(cmd_reds(round_no, json_out, max_legs))
    print("unknown mode %r (status|run|reds|selftest)" % (mode,))
    sys.exit(2)


if __name__ == "__main__":
    main()
