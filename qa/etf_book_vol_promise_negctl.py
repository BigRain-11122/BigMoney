"""Negative control for `scripts/etf_book_vol_promise.py --check`.

Every leg runs in its own throw-away copy of the tree (script + the three engine modules
+ the two faces + the page). The real face is never touched: the legs assert that a
broken copy turns the check red for the reason it is supposed to, and that a clean copy
turns it green -- a guard that never fires is not a guard (r2268: the first version of
this file tested page equality eleven times and never exercised the arithmetic legs).

usage: python qa/etf_book_vol_promise_negctl.py
exit 0 = all legs behaved, 1 = a leg did not.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FACE = "etf_book_vol_promise.json"
PAGE = "ETF-BOOK-VOL-PROMISE.md"
UPSTREAM = "etf_nobond_vt.json"
SCRIPT = "etf_book_vol_promise.py"
MODULES = ("etf_composite_pf.py", "etf_equity_alpha.py", "etf_robust_pf.py")

LEGS = []


def leg(name, ok, detail=""):
    LEGS.append((name, bool(ok), detail))


def make_tree() -> str:
    t = tempfile.mkdtemp(prefix="volpromise-negctl-")
    os.makedirs(os.path.join(t, "scripts"), exist_ok=True)
    os.makedirs(os.path.join(t, "results"), exist_ok=True)
    os.makedirs(os.path.join(t, "research"), exist_ok=True)
    shutil.copy(os.path.join(ROOT, "scripts", SCRIPT), os.path.join(t, "scripts", SCRIPT))
    for m in MODULES:
        shutil.copy(os.path.join(ROOT, "scripts", m), os.path.join(t, "scripts", m))
    shutil.copy(os.path.join(ROOT, "results", FACE), os.path.join(t, "results", FACE))
    shutil.copy(os.path.join(ROOT, "results", UPSTREAM), os.path.join(t, "results", UPSTREAM))
    shutil.copy(os.path.join(ROOT, "research", PAGE), os.path.join(t, "research", PAGE))
    return t


def run_check(t: str):
    # the face, the page and the upstream under test all come from the temporary tree; the
    # real repo root only sits on PYTHONPATH so unrelated packages (tasks/, firm/) still import
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    p = subprocess.run([sys.executable, os.path.join(t, "scripts", SCRIPT), "--check"],
                       capture_output=True, text=True, env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def edit_json(t: str, fn):
    p = os.path.join(t, "results", FACE)
    d = json.load(open(p, encoding="utf-8"))
    fn(d)
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def sync_page(t: str):
    """Re-render the page from the tampered face so the arithmetic leg is the one that fires."""
    p = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, r'%s');"
                        "import importlib; m = importlib.import_module('scripts.etf_book_vol_promise')"
                        % t], capture_output=True, text=True)
    return p


def main() -> int:
    # 1. a clean copy must be green
    t = make_tree()
    rc, out = run_check(t)
    leg("clean copy passes", rc == 0, "rc=%d %s" % (rc, out.strip().splitlines()[-1] if out.strip() else ""))

    # 2. one character on the page
    t2 = make_tree()
    p = os.path.join(t2, "research", PAGE)
    s = open(p, encoding="utf-8").read().replace("10.51%", "10.52%", 1)
    open(p, "w", encoding="utf-8").write(s)
    rc, out = run_check(t2)
    leg("a hand-edited page is rejected", rc == 4 and "page" in out, "rc=%d" % rc)

    # 3. a flipped verdict
    t3 = make_tree()
    edit_json(t3, lambda d: d["verdicts"].update({"vol_promise": "THE_BOOK_KEEPS_ITS_PROMISE"}))
    rc, out = run_check(t3)
    leg("a verdict that the numbers do not imply is rejected",
        rc == 4 and "verdict" in out.lower(), "rc=%d" % rc)

    # 4. delivered ratio broken (vol no longer divided by the target)
    t4 = make_tree()
    edit_json(t4, lambda d: d["standing_60"].update({"delivered_over_target": 1.10}))
    rc, out = run_check(t4)
    leg("a delivered ratio that does not equal vol/target is rejected",
        rc == 4 and "delivered_over_target" in out, "rc=%d" % rc)

    # 5. the period decomposition no longer explains the headline
    t5 = make_tree()
    edit_json(t5, lambda d: d["standing_60"]["periods"]["overshoot"].update(
        {"rms_realized_over_target": 1.90}))
    rc, out = run_check(t5)
    leg("a decomposition that does not close to the headline is rejected",
        rc == 4 and "decomposition" in out, "rc=%d" % rc)

    # 6. calibrated target detached from the ratio that justifies it
    t6 = make_tree()
    edit_json(t6, lambda d: d.update({"calibrated_target": 0.075}))
    rc, out = run_check(t6)
    leg("a calibrated target that is not 8%/ratio is rejected",
        rc == 4 and "calibrated target" in out, "rc=%d" % rc)

    # 7. bucket counts that no longer add up
    t7 = make_tree()
    edit_json(t7, lambda d: d["standing_60"]["periods"]["buckets"]["SIZED_DOWN"].update(
        {"periods": 70}))
    rc, out = run_check(t7)
    leg("bucket counts that do not sum to the period count are rejected",
        rc == 4 and "bucket" in out, "rc=%d" % rc)

    # 8. the in-sample calibration is hidden
    t8 = make_tree()
    edit_json(t8, lambda d: d.update({"calibration_note": None}))
    rc, out = run_check(t8)
    leg("hiding the in-sample calibration is rejected",
        rc == 4 and "calibration" in out.lower(), "rc=%d" % rc)

    # 9. the upstream book moved: the standing arm is no longer the published one
    t9 = make_tree()
    p = os.path.join(t9, "results", UPSTREAM)
    d = json.load(open(p, encoding="utf-8"))
    for r in d["runs"]:
        if r["label"] == "nobond_vt08":
            r["cagr"] = r["cagr"] + 0.01
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rc, out = run_check(t9)
    leg("an upstream that moved is STALE, not a pass",
        rc == 3 and "STALE" in out, "rc=%d" % rc)

    # 10. the face is missing entirely
    t10 = make_tree()
    os.remove(os.path.join(t10, "results", FACE))
    rc, out = run_check(t10)
    leg("a missing face is STALE, not a pass", rc == 3 and "STALE" in out, "rc=%d" % rc)

    # 11. the parity leg: an arm that no longer reproduces the engine
    t11 = make_tree()
    edit_json(t11, lambda d: d["hook_60"]["stats"].update({"cagr": 0.1100}))
    rc, out = run_check(t11)
    leg("a parity leg that stops reproducing the engine is rejected",
        rc == 4 and "reproduce" in out, "rc=%d" % rc)

    for name, ok, detail in LEGS:
        print(("PASS " if ok else "FAIL ") + name + ("  [%s]" % detail if detail else ""))
    good = sum(1 for _, ok, _ in LEGS if ok)
    print("%d/%d PASS" % (good, len(LEGS)))
    for t in (t, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11):
        shutil.rmtree(t, ignore_errors=True)
    return 0 if good == len(LEGS) else 1


if __name__ == "__main__":
    sys.exit(main())
