#!/usr/bin/env python3
"""Negative controls for `scripts/two_book_drift_band.py --check`.

Every case runs on a throw-away copy in the system temp directory; the published
faces under `results/` and `research/` are never touched. Each case states what a
reader would be misled about if the check stayed green.

  python qa/two_book_drift_band_negctl.py     # 8/8 PASS expected
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import two_book_drift_band as M  # noqa: E402

RESULTS = []
TMP = None


def run(name, expect_rc, mutate=None):
    """Copy the published faces to a temp dir, mutate, run check, restore globals."""
    global TMP
    tmp_json = os.path.join(TMP, "face.json")
    tmp_md = os.path.join(TMP, "face.md")
    shutil.copy2(M.OUT_JSON, tmp_json)
    shutil.copy2(M.OUT_MD, tmp_md)
    old = (M.OUT_JSON, M.OUT_MD, M.PARENT_SWEEP)
    M.OUT_JSON, M.OUT_MD = tmp_json, tmp_md
    # the parent digest is compared against the real parent face; a case that wants
    # staleness points the face at a different (real) file it has not recorded
    if mutate:
        mutate(tmp_json, tmp_md)
    try:
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = M.check()
        out = buf.getvalue().strip()
    finally:
        M.OUT_JSON, M.OUT_MD, M.PARENT_SWEEP = old
    ok = (rc == expect_rc)
    RESULTS.append((ok, name, expect_rc, rc, out.splitlines()[0] if out else ""))
    return ok


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def dump(p, o):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
        f.write("\n")


def main() -> int:
    global TMP
    if not os.path.exists(M.OUT_JSON) or not os.path.exists(M.OUT_MD):
        print("SETUP FAILED: publish the face first (--write)")
        return 2
    TMP = tempfile.mkdtemp(prefix="driftband_neg_")
    try:
        # 1 untouched copies must pass
        run("L1 untouched copy passes", 0)

        # 2 a hand-edited digit on the page must be caught
        def c2(j, m):
            s = open(m, encoding="utf-8").read()
            o = load(j)
            # flip a published number that appears in the page's plan table
            key = sorted(o["plan"])[0]
            cagr = o["plan"][key]["cagr"]
            text = "%.2f%%" % (cagr * 100)
            if text in s:
                s = s.replace(text, "%.2f%%" % (cagr * 100 + 0.01), 1)
            else:
                s = s.replace("±5 pp", "±6 pp", 1)
            open(m, "w", encoding="utf-8", newline="").write(s)
        run("L2 hand-edited page", 4, c2)

        # 3 a rewritten verdict (page and json agree with each other, neither with the rows)
        def c3(j, m):
            o = load(j)
            o["verdict"] = "EVERY_BAND_BUYS_COST_WITH_DEPTH" if o["verdict"] != "EVERY_BAND_BUYS_COST_WITH_DEPTH" else "BAND_IS_FREE_AT_EVERY_WIDTH_TRIED"
            dump(j, o)
            open(m, "w", encoding="utf-8", newline="").write(M.render_md(o))
        run("L3 rewritten verdict (self-consistent, still wrong)", 4, c3)

        # 4 a broken cross-check leg: band=0 no longer on the parent's curve
        def c4(j, m):
            o = load(j)
            for k in o["rows"]:
                o["rows"][k]["_parent_daily"]["gap_vs_band0"] = 0.01
            dump(j, o)
            open(m, "w", encoding="utf-8", newline="").write(M.render_md(o))
        run("L4 band=0 departs from the parent curve", 4, c4)

        # 5 a missing cross-check leg must fail rather than pass by omission
        def c5(j, m):
            o = load(j)
            for k in o["rows"]:
                o["rows"][k].pop("_parent_daily", None)
            dump(j, o)
            open(m, "w", encoding="utf-8", newline="").write(M.render_md(o))
        run("L5 cross-check leg absent", 4, c5)

        # 6 trade counts that rise with the band: the whole product claim inverted
        def c6(j, m):
            o = load(j)
            k = sorted(o["rows"])[0]
            o["rows"][k]["0.40"]["trades"] = o["rows"][k]["0.02"]["trades"] + 5
            dump(j, o)
            open(m, "w", encoding="utf-8", newline="").write(M.render_md(o))
        run("L6 trades rise as the band widens", 4, c6)

        # 7 the parent face moved under this face
        def c7(j, m):
            o = load(j)
            o["inputs"]["parent_sweep"] = "0" * 16
            dump(j, o)
            open(m, "w", encoding="utf-8", newline="").write(M.render_md(o))
        run("L7 parent sweep digest moved", 3, c7)

        # 8 the face is simply not there
        def c8(j, m):
            os.remove(j)
        run("L8 face missing", 3, c8)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)

    ok = sum(1 for r in RESULTS if r[0])
    print("NEGCTL %d/%d" % (ok, len(RESULTS)))
    for good, name, exp, got, first in RESULTS:
        print("  %s %s (expect rc%d, got rc%d) %s"
              % ("PASS" if good else "FAIL", name, exp, got, first))
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
