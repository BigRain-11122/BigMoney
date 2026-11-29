#!/usr/bin/env python3
"""Negative controls for `scripts/two_book_time_under_water.py --check`.

Every mutation is made on the published files themselves, then restored byte for byte in
a finally block. The point is to prove that each leg of `check()` can fail -- a check that
has never been seen to go red is a claim, not a gate (r2157 / r2264 families).
"""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import two_book_time_under_water as T  # noqa: E402


def _read(p):
    with open(p, "rb") as f:
        return f.read()


def _write(p, b):
    with open(p, "wb") as f:
        f.write(b)


def main() -> int:
    jb = _read(T.OUT_JSON)
    mb = _read(T.OUT_MD)
    results = []

    def run(name, want, mutate):
        try:
            mutate()
            rc = T.check()
            results.append((name, rc == want, rc, want))
        finally:
            _write(T.OUT_JSON, jb)
            _write(T.OUT_MD, mb)

    try:
        run("L0 untouched", 0, lambda: None)

        def edit_page():
            b = _read(T.OUT_MD).decode("utf-8")
            _write(T.OUT_MD, b.replace("**判词一 `", "**判词一 `改", 1).encode("utf-8"))
        run("L1 one character in the page", 4, edit_page)

        def edit_digit():
            b = _read(T.OUT_MD).decode("utf-8")
            _write(T.OUT_MD, b.replace("%d 次下水", "%d 次下水").replace("61 次下水", "62 次下水", 1).encode("utf-8"))
        run("L2 one digit in the page", 4, edit_digit)

        def flip_verdict():
            o = json.loads(_read(T.OUT_JSON).decode("utf-8"))
            o["verdict"] = "THE_TYPICAL_DIP_NEEDS_A_SEASON"
            _write(T.OUT_JSON, json.dumps(o, ensure_ascii=False, indent=1).encode("utf-8"))
            # keep the page consistent with the mutated json so the page leg cannot mask this
            _write(T.OUT_MD, T.render_md(o).encode("utf-8"))
        run("L3 verdict typed in", 4, flip_verdict)

        def break_ladder():
            o = json.loads(_read(T.OUT_JSON).decode("utf-8"))
            o["wait_ladder"][-1]["n_episodes"] = 99
            _write(T.OUT_JSON, json.dumps(o, ensure_ascii=False, indent=1).encode("utf-8"))
            _write(T.OUT_MD, T.render_md(o).encode("utf-8"))
        run("L4 a deeper rung carrying more dips", 4, break_ladder)

        def break_counts():
            o = json.loads(_read(T.OUT_JSON).decode("utf-8"))
            o["rows"]["wallet_0.7"]["n_resolved"] += 1
            _write(T.OUT_JSON, json.dumps(o, ensure_ascii=False, indent=1).encode("utf-8"))
            _write(T.OUT_MD, T.render_md(o).encode("utf-8"))
        run("L5 episode counts no longer add up", 4, break_counts)

        def stale_input():
            o = json.loads(_read(T.OUT_JSON).decode("utf-8"))
            o["inputs"]["parent_sweep"] = "0" * 16
            _write(T.OUT_JSON, json.dumps(o, ensure_ascii=False, indent=1).encode("utf-8"))
        run("L6 parent face moved (STALE)", 3, stale_input)

        def missing():
            os.remove(T.OUT_MD)
        run("L7 page missing (STALE)", 3, missing)
    finally:
        _write(T.OUT_JSON, jb)
        _write(T.OUT_MD, mb)

    bad = [r for r in results if not r[1]]
    for name, good, rc, want in results:
        print("%s %s rc=%s want=%s" % ("PASS" if good else "FAIL", name, rc, want))
    print("NEGCTL %d/%d" % (len(results) - len(bad), len(results)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
