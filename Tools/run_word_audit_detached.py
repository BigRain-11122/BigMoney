"""Kick the writer-face deep sweep into a detached process (zero console, r2846).

Why this exists (r2845 milestone): `scripts/chain_contract_word_audit.py run --deep`
probes every writer leg (318 of 580), each of which may run for a minute or more
(reader_text_audit measured 105.7s).  Started inline it dies with the agent tool call
(r2194 job object), and started inside a chain refresh it would time out every round.

Same shape as Tools/run_checkonly_sweep_detached.py (r2842): a single-flight lock so a
second launch is a wait, not a second payment; both streams to one log; the child runs
with CREATE_NO_WINDOW.  Liveness is judged from the child pid and the progress
checkpoint (results/_word_audit_progress.json), never from the transcript alone (r2445).

Usage (no console; run from the repo root):
  pythonw Tools/run_word_audit_detached.py [log_path] [budget_sec]

Exit codes: 0 = started (or already running -- 'already running' on stdout); 2 = bad args.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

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
        root, "results", "_word_audit_sweep.out.txt")
    budget = argv[1] if len(argv) > 1 else "3600"
    lock = os.path.join(root, "results", "_word_audit_sweep.lock")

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
        os.path.join(root, "scripts", "chain_contract_word_audit.py"),
        "run", "--deep", "--budget-sec", str(budget),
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
            json.dump({"pid": proc.pid, "started": time.strftime(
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
