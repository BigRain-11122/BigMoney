#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Negative controls for research/TWO-BOOK-RISK-BUDGET.md (r2267 bm-c).

Every case runs on a throwaway copy in the system temp dir; the published face is
never written.  The point is to prove that `--check` actually refuses broken
faces rather than merely re-deriving its own numbers:

    L1 untouched copy                                    -> rc0
    L2 page edited by one character                      -> rc4
    L3 verdict flipped (page re-rendered, so page agrees) -> rc4
    L4 risk_share_b moved but gap_pp left alone           -> rc4
    L5 input digest forged                                -> rc3 STALE
    L6 face file missing                                  -> rc3
    L7 parity verdict flipped                             -> rc4
    L8 rolling gap moved while roll_verdict stays         -> rc4
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import two_book_risk_budget as B  # noqa: E402


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(o, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
        f.write("\n")


def _run(tmp, name, mutate_json=None, mutate_md=None, drop_files=False):
    """Copy the published face into `tmp`, apply one mutation, run the real check()."""
    jp = os.path.join(tmp, "face.json")
    mp = os.path.join(tmp, "face.md")
    if drop_files:
        for p in (jp, mp):
            if os.path.exists(p):
                os.remove(p)
        note = "files removed"
    else:
        o = _load(B.OUT_JSON)
        md = None
        if mutate_json is not None:
            mutate_json(o)
            md = B.render_md(o)      # keep the page consistent with the mutated json
        else:
            with open(B.OUT_MD, encoding="utf-8") as f:
                md = f.read()
        if mutate_md is not None:
            md = mutate_md(md)
        _dump(o, jp)
        with open(mp, "w", encoding="utf-8") as f:
            f.write(md)
        note = "mutated"
    old_json, old_md = B.OUT_JSON, B.OUT_MD
    B.OUT_JSON, B.OUT_MD = jp, mp
    try:
        rc = B.check()
    finally:
        B.OUT_JSON, B.OUT_MD = old_json, old_md
    print("   %-52s rc=%d  (%s)" % (name, rc, note))
    return rc


def main() -> int:
    if not os.path.exists(B.OUT_JSON) or not os.path.exists(B.OUT_MD):
        print("FATAL: published face missing -- run the writer first")
        return 2
    fails = []
    ok = []

    def leg(name, cond):
        (ok if cond else fails).append(name)

    tmp = tempfile.mkdtemp(prefix="tbrb-negctl-")
    try:
        print("negative controls (all mutations on a temp copy):")

        rc = _run(tmp, "L1 untouched copy passes", None, None)
        leg("L1 untouched copy -> rc0", rc == 0)

        rc = _run(tmp, "L2 one page character edited", None,
                  lambda s: s.replace("**判词 `", "**判词 `坏", 1))
        leg("L2 page edit -> rc4", rc == 4)

        rc = _run(tmp, "L3 verdict flipped, page re-rendered",
                  lambda o: o.__setitem__("verdict", "CAPITAL_SHARE_IS_NOT_RISK_SHARE"), None)
        leg("L3 verdict flip -> rc4", rc == 4)

        rc = _run(tmp, "L4 risk share moved, gap left behind",
                  lambda o: o["risk"].__setitem__("risk_share_b", 0.5), None)
        leg("L4 share/gap disagreement -> rc4", rc == 4)

        rc = _run(tmp, "L5 input digest forged",
                  lambda o: o["inputs"].__setitem__("parent_sweep", "deadbeefdeadbeef"), None)
        leg("L5 forged digest -> rc3", rc == 3)

        rc = _run(tmp, "L6 face file removed", None, None, drop_files=True)
        leg("L6 missing face -> rc3", rc == 3)

        rc = _run(tmp, "L7 parity verdict flipped",
                  lambda o: o.__setitem__("parity_verdict", "RISK_PARITY_ALSO_RAISES_SHARPE"), None)
        leg("L7 parity flip -> rc4", rc == 4)

        rc = _run(tmp, "L8 rolling gap moved, verdict kept",
                  lambda o: o["rolling"].__setitem__("gap_vs_full", 0.0), None)
        leg("L8 rolling gap/verdict mismatch -> rc4", rc == 4)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("NEGCTL %d/%d" % (len(ok), len(ok) + len(fails)))
    for n in ok:
        print("  PASS " + n)
    for n in fails:
        print("  FAIL " + n)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
