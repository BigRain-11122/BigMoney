"""Kick the check-only contract sweep into a detached process (zero console, r2194).

Why this exists (r2842): `scripts/chain_contract_checkonly_audit.py run` probes all 262
check-only legs, which is a 10-20 minute job -- far longer than the 900s the chain
grants a leg.  Started in the foreground of a chain refresh it would time out every
round and the face would never be written; started in the foreground of an agent tool
call it dies with the caller (r2194 job object, r2679's two lost slices).

This wrapper is started by pythonw, reaps ONE `python scripts/... run` child with
CREATE_NO_WINDOW (zero-window law) and redirects both streams to a log.  A single-flight
lock keeps the chain's next refresh from stacking a second sweep on top of a live one --
a sweep that is already running is a wait, not a reason to pay for another.

Usage (no console; run from the repo root):
  pythonw Tools/run_checkonly_sweep_detached.py [log_path] [budget_sec]

Exit codes: 0 = started (or already running -- 'already running' on stdout); 2 = bad args.
Liveness is judged from the child's pid and from the progress checkpoint
(results/_checkonly_audit_progress.json), never from the transcript alone (r2445).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000


def _pid_alive(pid):
    try:
        r = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=CREATE_NO_WINDOW)
        return ("%d" % pid) in (r.stdout or "")
    except Exception:
        return False


def main(argv=None):
    argv = list(argv or sys.argv[1:])
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.abspath(argv[0]) if argv else os.path.join(
        root, "results", "_checkonly_sweep.out.txt")
    budget = argv[1] if len(argv) > 1 else "900"
    lock = os.path.join(root, "results", "_checkonly_sweep.lock")

    # Single flight: a live sweep is a wait, never a second payment.
    if os.path.exists(lock):
        try:
            held = int(json.load(open(lock, encoding="utf-8")).get("pid") or 0)
        except (ValueError, OSError):
            held = 0
        if held and _pid_alive(held):
            print("already running pid=%d" % held)
            return 0

    cmd = [
        sys.executable.replace("pythonw.exe", "python.exe"),
        os.path.join(root, "scripts", "chain_contract_checkonly_audit.py"),
        "run", "--budget-sec", str(budget),
    ]
    with open(out, "wb") as fh:
        fh.write(("CHARGE %s\n" % " ".join(cmd)).encode("utf-8"))
        fh.flush()
        proc = subprocess.Popen(
            cmd, cwd=root, stdout=fh, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        tmp = lock + ".tmp"
        with open(tmp, "w", encoding="utf-8") as lf:
            json.dump({"pid": proc.pid, "started": __import__("time").strftime(
                "%Y-%m-%dT%H:%M:%S%z"), "log": out}, lf)
        os.replace(tmp, lock)
        rc = proc.wait()
        fh.write(("\nEXIT %d\n" % rc).encode("utf-8"))
    try:
        os.remove(lock)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
