"""Run one s6_chain_resume slice without a console and without dying with the caller.

Why this exists (r2679): r2678 lost two slices to the tool shell's 5-minute silence
watchdog -- the slice was started in the foreground of an agent shell call, and when
the call was cancelled the child went with it (job object, r2194). r2677 had already
shown the shape of the fix (pythonw detaches), but a bare `pythonw Tools/s6_chain_resume.py`
dies instantly: pythonw has no stdout, and the first print raises AttributeError, so
nothing at all is written and the run looks like a silent refusal.

This wrapper is started by pythonw, reaps ONE `python -m Tools.s6_chain_resume`-style
child with CREATE_NO_WINDOW (zero-window law) and redirects both streams to the path
it is given. The child is a console python, so it can print; the parent has no console,
so nothing flashes.

Usage (no console; run from the repo root):
  pythonw Tools/run_chain_detached.py results/_s6chain_r<round>.out.txt <round> [max_legs] [budget_sec]

Liveness is judged from the child's pid and from the chain journal
(results/_s6chain_progress.bm-c.jsonl), never from the transcript alone (r2445).
"""
from __future__ import annotations

import os
import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000


def main(argv=None):
    argv = list(argv or sys.argv[1:])
    if len(argv) < 2:
        return 2
    out = os.path.abspath(argv[0])
    round_no = argv[1]
    max_legs = argv[2] if len(argv) > 2 else "60"
    budget = argv[3] if len(argv) > 3 else "600"

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cmd = [
        sys.executable.replace("pythonw.exe", "python.exe"),
        os.path.join(root, "Tools", "s6_chain_resume.py"),
        "run",
        "--round=%s" % round_no,
        "--max-legs=%s" % max_legs,
        "--budget-sec=%s" % budget,
    ]
    with open(out, "wb") as fh:
        fh.write(("CHARGE %s\n" % " ".join(cmd)).encode("utf-8"))
        fh.flush()
        proc = subprocess.Popen(
            cmd, cwd=root, stdout=fh, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        rc = proc.wait()
        fh.write(("\nEXIT %d\n" % rc).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
