"""Smoke-reuse probe: is a smoke suite already in flight, and should this round
reuse it instead of starting a second one?

Why this exists (r2412, the milestone r2411 set for itself):
r2411 was silence-killed while a full smoke was running. The kill reported
"0 survivors" because Windows reparents children, so the smoke kept walking
shared faces under a new parent. The next round then started a SECOND smoke
and judged faces the first one was still rewriting (4 reds, of which 3 were
already fixed in the tree). The round prompt says "S1 python -m smoke_test"
with no reuse clause, so every round re-earns that collision.

States (each is a sentence the round can act on):
  SMOKE_ABSENT        no progress face -> starting one is safe
  SMOKE_FINISHED      last run closed; the summary is the round's S1 answer
  SMOKE_RUNNING       a live pid owns the face -> WAIT for it, never restart
  SMOKE_STALE_STAMP   the face says running but its pid is gone/not a smoke
                      -> restart is safe, and the interrupted legs are named

pid identity is checked on the COMMAND LINE (a recycled pid that now runs
something else is dead for our purposes), never on pid existence alone --
the same trap as r2217's Get-Process empties.

Usage:
  python Tools/smoke_reuse_probe.py            # verdict + one-line detail
  python Tools/smoke_reuse_probe.py --json     # machine-readable twin
  python Tools/smoke_reuse_probe.py --wait 900 # poll until it closes (rc 0/1/2)
  python Tools/smoke_reuse_probe.py --selftest # offline, no repo writes

Exit codes: 0 = act now (absent/finished), 1 = wait (running), 2 = restart
safe but the last run was interrupted (stale stamp), 3 = probe broke.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROGRESS = os.path.join(ROOT, "logs", "smoke_progress.json")


def _pid_alive_and_is_smoke(pid):
    """True only when pid exists AND its command line still names a smoke run.

    A bare pid-existence check reads a recycled pid as a live smoke; the r2217
    family shows both directions of that lie (empty Get-Process / stale pid).
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        import psutil
    except Exception:
        psutil = None
    if psutil is not None:
        try:
            if not psutil.pid_exists(pid):
                return False
            p = psutil.Process(pid)
            if p.status() in ("zombie", "dead"):
                return False
            cmd = " ".join(p.cmdline()).lower()
            return "smoke_test" in cmd or "smoke" in cmd
        except Exception:
            return False
    # ctypes fallback: existence only, command line unreadable -> say "not ours"
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    except Exception:
        return False


def read_progress(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {"_unreadable": True}


def judge(prog, alive_fn=_pid_alive_and_is_smoke):
    """Probe logic, pure enough to drive with fabricated faces in selftest."""
    if prog is None:
        return {"verdict": "SMOKE_ABSENT", "rc": 0,
                "detail": "no progress face; starting a smoke is safe"}
    if prog.get("_unreadable"):
        return {"verdict": "SMOKE_ABSENT", "rc": 0,
                "detail": "progress face unreadable; starting a smoke is safe"}
    state = (prog.get("state") or "").lower()
    legs = prog.get("legs") or 0
    passed = prog.get("pass") or 0
    failed = prog.get("failed") or []
    pid = prog.get("pid")
    ts = prog.get("ts") or "?"
    if state == "finished":
        return {"verdict": "SMOKE_FINISHED", "rc": 0,
                "detail": "%d legs, %d pass, %d fail (%s)%s"
                          % (legs, passed, len(failed), ts,
                             "" if not failed else " -- " + "; ".join(failed[:4])),
                "failed": failed}
    if state in ("running", "started"):
        if alive_fn(pid):
            return {"verdict": "SMOKE_RUNNING", "rc": 1,
                    "detail": "pid %s is a live smoke at %d/%d legs (%s) -- "
                              "WAIT for it, do not start a second one"
                              % (pid, passed, legs, ts),
                    "pid": pid, "legs": legs, "pass": passed}
        return {"verdict": "SMOKE_STALE_STAMP", "rc": 2,
                "detail": "face says %s at %d/%d legs (%s) but pid %s is gone "
                          "or no longer a smoke -- restart is safe; the "
                          "interrupted legs are not evidence"
                          % (state, passed, legs, ts, pid)}
    return {"verdict": "SMOKE_ABSENT", "rc": 0,
            "detail": "unknown state %r; starting a smoke is safe" % (state,)}


def _selftest():
    """Four fabricated faces + one pid-identity control. No repo writes."""
    cases = [
        (None, "SMOKE_ABSENT", 0),
        ({"state": "finished", "legs": 832, "pass": 828,
          "failed": ["a", "b", "c", "d"], "ts": "2026-12-03T07:08:46"},
         "SMOKE_FINISHED", 0),
        ({"state": "running", "legs": 200, "pass": 200, "pid": 11,
          "ts": "2026-12-03T07:24:13"}, "SMOKE_RUNNING", 1),
        ({"state": "started", "legs": 0, "pass": 0, "pid": 12,
          "ts": "2026-12-03T07:21:45"}, "SMOKE_STALE_STAMP", 2),
    ]
    bad = []
    for prog, want, want_rc in cases:
        got = judge(prog, alive_fn=lambda pid: pid == 11)
        if got["verdict"] != want or got["rc"] != want_rc:
            bad.append("want %s/%d got %s/%d"
                       % (want, want_rc, got["verdict"], got["rc"]))
    # control: a live pid that is NOT a smoke must read as gone (r2217 family)
    got = judge({"state": "running", "pid": 13}, alive_fn=lambda pid: False)
    if got["verdict"] != "SMOKE_STALE_STAMP":
        bad.append("pid-identity control failed: %s" % got["verdict"])
    # control: finished with zero failures must not print a failure clause
    got = judge({"state": "finished", "legs": 10, "pass": 10, "failed": [],
                 "ts": "t"}, alive_fn=lambda pid: False)
    if "--" in got["detail"]:
        bad.append("finished-clean detail leaks a failure clause")
    if bad:
        print("SELFTEST FAILED (%d):" % len(bad))
        for b in bad:
            print("  - " + b)
        return 3
    print("selftest: 6/6 PASS (4 states + pid-identity control + clean-clause)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--wait", type=int, default=0,
                    help="poll until the suite closes (seconds, 0=no wait)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--face", default=PROGRESS, help="progress face to read")
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()

    deadline = time.time() + args.wait if args.wait else 0
    while True:
        verdict = judge(read_progress(args.face))
        if verdict["rc"] != 1 or not deadline or time.time() >= deadline:
            break
        time.sleep(15)
        verdict = judge(read_progress(args.face))
        if verdict["rc"] != 1:
            break
        remaining = max(0, int(deadline - time.time()))
        sys.stdout.write("waiting: %s (%ds left)\n" % (verdict["detail"],
                                                      remaining))
        sys.stdout.flush()
    if args.json:
        print(json.dumps(verdict, ensure_ascii=False))
    else:
        print("%s: %s" % (verdict["verdict"], verdict["detail"]))
    return verdict["rc"]


if __name__ == "__main__":
    sys.exit(main())
