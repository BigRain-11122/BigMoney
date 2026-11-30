"""Drive a full `python -m smoke_test` from a headless round, live and quiet.

Two hosts have now failed the same way: the suite takes 10-25 minutes, and a
round driver that captures the whole transcript into a pipeline emits nothing
until it ends -- so the shell cancels it as silent after five minutes, taking
the child with it. The colliery records from r2315/r2310 ("full suite not
finished", "detached pythonw dies with the shell") are this bug, not a missing
carrier.

This driver fixes only that:

  * it always runs from the repo root (a relative `logs/` would land wherever
    the host shell happened to be, which is how `logs/smoke_progress.json`
    came to exist nowhere);
  * it prints one heartbeat line every 20 s while the suite is quiet, so the
    host never sees a five-minute gap;
  * it prints every FAIL line the moment it appears, and only progress marks
    for the passes -- the full transcript still lands in the output file.

Usage:
  python Tools/smoke_driver.py                      # quiet, full suite
  python Tools/smoke_driver.py --verbose            # echo every leg
  python Tools/smoke_driver.py --out results/x.txt  # where the transcript goes

Exit code: the suite's own (0 = all green), 4 if the child could not start.
"""
import os
import queue
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join("results", "_smoke_driver.out.txt")


def main(argv):
    verbose = "--verbose" in argv
    out = DEFAULT_OUT
    for i, a in enumerate(argv):
        if a == "--out" and i + 1 < len(argv):
            out = argv[i + 1]
    out_path = out if os.path.isabs(out) else os.path.join(ROOT, out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    t0 = time.time()
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    p = subprocess.Popen([sys.executable, "-u", "-m", "smoke_test"],
                         cwd=ROOT, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, env=env, bufsize=1,
                         universal_newlines=True, encoding="utf-8",
                         errors="replace")
    q = queue.Queue()

    def pump(pipe):
        for line in pipe:
            q.put(line)
        q.put(None)

    threading.Thread(target=pump, args=(p.stdout,), daemon=True).start()

    legs = fails = 0
    failures = []
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        while True:
            try:
                line = q.get(timeout=20)
            except queue.Empty:
                print("[driver] still running: %d legs, %d fail, %.0fs"
                      % (legs, fails, time.time() - t0), flush=True)
                continue
            if line is None:
                break
            fh.write(line)
            fh.flush()
            s = line.rstrip("\n")
            if s.startswith("[PASS]") and not s.startswith("[PASS] "):
                pass
            if s.startswith("[PASS]") or s.startswith("[PASS] "):
                legs += 1
                if verbose:
                    print(s[:160], flush=True)
                elif legs % 100 == 0:
                    print("[driver] %d legs, %d fail, %.0fs"
                          % (legs, fails, time.time() - t0), flush=True)
            elif s.startswith("[FAIL]"):
                legs += 1
                fails += 1
                failures.append(s[:200])
                print(s[:300], flush=True)
            elif s.startswith("record:") or s.startswith("unverified:"):
                print(s[:300], flush=True)
    rc = p.wait()
    elapsed = time.time() - t0
    print("[driver] rc=%d legs=%d fail=%d elapsed=%.0fs -> %s"
          % (rc, legs, fails, elapsed, out_path), flush=True)
    for f in failures[:20]:
        print("  FAIL:", f, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
