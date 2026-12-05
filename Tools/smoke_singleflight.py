"""Single-flight guard for the smoke suite: only one live smoke per repo.

Why this exists (r2485, five concurrent smokes on one host):
the r2485 window died mid-round after starting a detached smoke, and the next
attempts started more of them -- five `-m smoke_test` processes ran at once,
all truncating the SAME transcript with "wb" and all writing the same shared
faces. The damage was not the wasted CPU; it was evidence that lies:

  * the transcript became interleaved garbage, so no summary could be read;
  * two legs went red for reasons that do not exist in a quiet tree
    (`PermissionError: [WinError 32] 另一个程序正在使用此文件` on
    capital_union_decision, and a JSONDecodeError on a face another smoke was
    mid-write) -- the r2411/r2412 family, one level up;
  * `logs/smoke_progress.json` is a SINGLE-writer face, so the reuse probe
    could only ever see the last launcher: it reported "pid 21996 is a live
    smoke" while four others walked the tree beside it.

The reuse probe answers "should this round start one"; this module answers the
question the launcher itself must never get wrong -- "may this process start
one at all". Detection is by COMMAND LINE over the whole process table, not by
the progress face (a single-writer face cannot count its peers).

Two gates, both cheap:
  1. live scan   -- any pid whose command line names smoke_test (other than us)
                    means refuse, even if it holds no lock (old-code launchers).
  2. lock file   -- <out>.lock, O_EXCL, naming the launcher pid; a live holder
                    refuses, a dead holder is reclaimed.

Usage:
  python Tools/smoke_singleflight.py status            # who is running, if anyone
  python Tools/smoke_singleflight.py --selftest        # offline, temp dir only

Exit codes: 0 = clear to start / status printed, 3 = another live smoke,
4 = lock held by a live launcher, 5 = selftest failed.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SMOKE_TOKEN = "smoke_test"


def _psutil():
    try:
        import psutil
        return psutil
    except Exception:
        return None


def _cmdline(proc):
    try:
        return " ".join(proc.cmdline()).lower()
    except Exception:
        return ""


def filter_table(rows, exclude_pids=()):
    """Rows -> live smokes. Pure, so the self-match trap can be driven offline.

    Two filters, in this order:
      * the process NAME must be a python interpreter -- the guard's own prompt
        and any agent shell quoting this file name smoke_test in their command
        line, and reading that as a live smoke is the self-match family
        (a detector that cannot tell itself from its subject);
      * the COMMAND LINE must name smoke_test, and must not be our own launcher
        wrapper (run_smoke_detached) whose child is already counted.
    """
    skip = set(int(p) for p in exclude_pids) | {os.getpid()}
    out = []
    for row in rows:
        try:
            pid = row["pid"]
            if pid in skip:
                continue
            name = (row.get("name") or "").lower()
            if not name.startswith("python"):
                continue
            cmd = (row.get("cmd") or "").lower()
            if SMOKE_TOKEN not in cmd:
                continue
            out.append({
                "pid": pid,
                "ppid": row.get("ppid"),
                "started": row.get("started") or "?",
                "cmd": cmd[:120],
            })
        except Exception:
            continue
    return out


def scan_table():
    """Snapshot the process table as rows; unreadable psutil yields []."""
    psutil = _psutil()
    rows = []
    if psutil is None:
        return rows
    for p in psutil.process_iter(["pid", "ppid", "name"]):
        try:
            rows.append({
                "pid": p.info.get("pid"),
                "ppid": p.info.get("ppid"),
                "name": p.info.get("name") or "",
                "cmd": _cmdline(p),
                "started": time.strftime("%H:%M:%S",
                                         time.localtime(p.create_time()))
                if hasattr(p, "create_time") else "?",
            })
        except Exception:
            continue
    return rows


def live_smokes(exclude_pids=(), rows=None):
    """Every live process whose command line names a smoke run."""
    return filter_table(scan_table() if rows is None else rows, exclude_pids)


def lock_path(out_path):
    return os.path.abspath(out_path) + ".lock"


def read_lock(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except Exception:
        return {"_unreadable": True}


def _holder_is_live(meta):
    """A lock holder counts as live only if its pid still runs a smoke."""
    if not meta or meta.get("_unreadable"):
        return False
    pid = meta.get("pid")
    psutil = _psutil()
    if psutil is None or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        if not psutil.pid_exists(pid):
            return False
        p = psutil.Process(pid)
        if p.status() in ("zombie", "dead"):
            return False
        return "smoke" in _cmdline(p)
    except Exception:
        return False


def claim(out_path, live_fn=None, holder_live_fn=None):
    """Try to become the one smoke of this repo.

    Returns {"ok": bool, "rc": int, "reason": str, "live": [...], "lock": path}.
    rc 0 = go, 3 = another live smoke, 4 = lock held by a live launcher.
    """
    live_fn = live_fn or live_smokes
    holder_live_fn = holder_live_fn or _holder_is_live
    lock = lock_path(out_path)
    os.makedirs(os.path.dirname(lock), exist_ok=True)

    live = live_fn()
    if live:
        return {"ok": False, "rc": 3,
                "reason": "%d live smoke process(es): %s"
                          % (len(live),
                             ", ".join("pid %s since %s"
                                       % (d["pid"], d.get("started", "?"))
                                       for d in live[:5])),
                "live": live, "lock": lock}

    for attempt in (0, 1):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(),
                           "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
                           "out": os.path.abspath(out_path)}, fh)
            return {"ok": True, "rc": 0, "reason": "lock acquired by pid %d"
                                                   % os.getpid(),
                    "live": [], "lock": lock}
        except FileExistsError:
            meta = read_lock(lock)
            if holder_live_fn(meta):
                return {"ok": False, "rc": 4,
                        "reason": "lock %s held by live launcher pid %s (%s)"
                                  % (lock, (meta or {}).get("pid"),
                                     (meta or {}).get("started", "?")),
                        "live": [], "lock": lock}
            # stale holder: reclaim once, and say so instead of silently winning
            try:
                os.unlink(lock)
            except FileNotFoundError:
                pass
            if attempt == 1:
                return {"ok": False, "rc": 4,
                        "reason": "lock %s could not be reclaimed" % lock,
                        "live": [], "lock": lock}
    return {"ok": False, "rc": 4, "reason": "unreachable", "live": [],
            "lock": lock}


def release(out_path):
    """Drop the lock only if it names us -- never a peer's lock."""
    lock = lock_path(out_path)
    meta = read_lock(lock)
    if not meta or meta.get("_unreadable"):
        return {"released": False, "reason": "no readable lock"}
    if meta.get("pid") != os.getpid():
        return {"released": False,
                "reason": "lock names pid %s, not me" % meta.get("pid")}
    try:
        os.unlink(lock)
        return {"released": True, "reason": "lock removed"}
    except Exception as exc:  # pragma: no cover - filesystem edge
        return {"released": False, "reason": str(exc)}


def _selftest():
    bad = []
    tmp = tempfile.mkdtemp(prefix="smoke_sf_")
    out = os.path.join(tmp, "run.out.txt")

    # 1. clear tree -> go
    got = claim(out, live_fn=lambda: [], holder_live_fn=lambda m: False)
    if not got["ok"] or got["rc"] != 0:
        bad.append("clear tree should be go, got %s/%s" % (got["rc"], got["reason"]))
    if not os.path.exists(lock_path(out)):
        bad.append("claim did not create the lock")

    # 2. same launcher pid twice -> second claim seen as held-by-live (control)
    got = claim(out, live_fn=lambda: [], holder_live_fn=lambda m: True)
    if got["rc"] != 4 or got["ok"]:
        bad.append("live holder must refuse with rc4, got %s" % got["rc"])

    # 3. stale holder -> reclaimed and go
    got = claim(out, live_fn=lambda: [], holder_live_fn=lambda m: False)
    if got["rc"] != 0 or not got["ok"]:
        bad.append("stale lock must be reclaimed, got %s/%s"
                   % (got["rc"], got["reason"]))

    # 4. release only our own lock
    r = release(out)
    if not r["released"]:
        bad.append("release of own lock failed: %s" % r["reason"])
    if os.path.exists(lock_path(out)):
        bad.append("release left the lock behind")
    with open(lock_path(out), "w", encoding="utf-8") as fh:
        json.dump({"pid": 999999, "started": "t"}, fh)
    r = release(out)
    if r["released"]:
        bad.append("release deleted a peer's lock")
    os.unlink(lock_path(out))

    # 5. a live smoke with no lock at all (old-code launcher) -> refuse rc3
    got = claim(out, live_fn=lambda: [{"pid": 4242, "started": "23:24:40"}],
                holder_live_fn=lambda m: False)
    if got["rc"] != 3 or got["ok"]:
        bad.append("live smoke without lock must refuse rc3, got %s" % got["rc"])
    if os.path.exists(lock_path(out)):
        bad.append("refusal must not create a lock")

    # 6. five live smokes are counted as five, not as one
    five = [{"pid": 1, "started": "a"}, {"pid": 2, "started": "b"},
            {"pid": 3, "started": "c"}, {"pid": 4, "started": "d"},
            {"pid": 5, "started": "e"}]
    got = claim(out, live_fn=lambda: five, holder_live_fn=lambda m: False)
    if "5 live smoke" not in got["reason"]:
        bad.append("reason should count all five, got %r" % got["reason"])

    # 7. lock path derivation is per-output (two paths do not collide)
    if lock_path("a/b.out.txt") == lock_path("a/c.out.txt"):
        bad.append("lock path must be per output file")

    # 8. the self-match trap: an agent shell whose prompt quotes smoke_test is
    #    not a smoke (name filter), while its python child is (command filter)
    rows = [
        {"pid": 9001, "name": "codely.exe",
         "cmd": "codely.exe -y -p ... python -m smoke_test", "started": "x"},
        {"pid": 9002, "name": "node.exe",
         "cmd": "node server.js --watch smoke_test", "started": "y"},
        {"pid": 9003, "name": "pythonw.exe",
         "cmd": "pythonw.exe -m smoke_test", "started": "z"},
        {"pid": 9004, "name": "pythonw.exe",
         "cmd": "pythonw.exe tools/run_smoke_detached.py results/_smoke_r2485.out.txt",
         "started": "w"},
        {"pid": os.getpid(), "name": "python.exe",
         "cmd": "python.exe tools/smoke_singleflight.py status", "started": "v"},
    ]
    hits = filter_table(rows)
    if [h["pid"] for h in hits] != [9003]:
        bad.append("name/command filter picked %r, want only the python smoke"
                   % [h["pid"] for h in hits])

    # 9. exclude_pids drops a named peer (the caller's own child)
    if [h["pid"] for h in filter_table(rows, exclude_pids=(9003,))] != []:
        bad.append("exclude_pids did not drop pid 9003")

    # 10. a five-way collision is counted as five, not collapsed
    many = [{"pid": 9100 + i, "name": "pythonw.exe",
             "cmd": "pythonw.exe -m smoke_test", "started": "t%d" % i}
            for i in range(5)]
    if len(filter_table(many)) != 5:
        bad.append("five concurrent smokes must count as five")

    # 11. bite control: the name filter must be the thing that rejects 9001 --
    #     rename it to python and it becomes a smoke, so leg 8 cannot pass by
    #     an empty table
    flipped = [dict(rows[0], name="python.exe")]
    if [h["pid"] for h in filter_table(flipped)] != [9001]:
        bad.append("name filter is not what rejects the agent shell")

    if bad:
        print("SELFTEST FAILED (%d):" % len(bad))
        for b in bad:
            print("  - " + b)
        return 5
    print("selftest: 11/11 PASS (go / live-holder / stale-reclaim / own-lock-only "
          "/ lockless-live / five-counted / per-path / self-match / "
          "exclude-pids / five-way / name-filter-bites)")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    if argv and argv[0] == "status":
        live = live_smokes()
        if not live:
            print("SINGLE_FLIGHT_CLEAR: no live smoke process")
            return 0
        print("SINGLE_FLIGHT_BUSY: %d live smoke process(es)" % len(live))
        for d in live:
            print("  pid %s ppid %s since %s :: %s"
                  % (d["pid"], d["ppid"], d.get("started"), d.get("cmd")))
        return 3
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
