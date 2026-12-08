"""Turn "17 reds cannot be re-asked" into a hoist list with a coverage number.

Why this exists (r2625)
-----------------------
`Tools/smoke_red_triage.py` re-runs every red whose argv lives in the suite's
declarative table and says so in four states.  On the 2026-12-08 20:42 run it
could only speak about 12 of 29 reds; the other 17 came back `UNKNOWN`
("no registered command").  So each new round re-reads the same 29 lines --
not because attribution is hard, but because those legs have no command to
re-ask.

`scripts/smoke_inline_leg_map.py` already computes, for every inline leg, how
much of `smoke_test.py:main()` it drags with it: `ready` (no main() locals),
`one_hop` (deps are self-contained statements), `chained` (deps read other
main locals).  This tool joins the two faces and answers one question:

    if we hoist every red leg this map calls cheap, what share of the reds
    would the next triage be able to re-ask?

Read-only.  It never edits `smoke_test.py`, never repairs a face; its only
writes are the evidence file it is given.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "smoke_red_hoist_plan.json")
CHEAP = ("ready", "one_hop")


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def plan(reds, shapes):
    """reds: [(name, state)]; shapes: {name: shape}.  Returns the joined rows.

    The state wins over the shape: a leg the last triage already re-asked is not a
    hoist candidate even if the suite map calls it cheap, and a leg the triage
    skipped by *policy* (kind not re-runnable) is not one either -- hoisting would
    not change that policy, so promising it would overstate the plan.
    """
    rows = []
    for name, state in reds:
        shape = shapes.get(name)
        if state in ("HEALED_SINCE", "STILL_RED"):
            bucket = "ALREADY_ASKABLE"
        elif state == "SKIPPED_KIND":
            bucket = "SKIPPED_BY_POLICY"
        elif shape in CHEAP:
            bucket = "HOIST_NOW"
        elif shape == "chained":
            bucket = "HOIST_LATER"
        elif shape is None:
            bucket = "NOT_IN_SUITE"
        else:
            bucket = "ALREADY_ASKABLE"
        rows.append({"leg": name, "state": state, "shape": shape, "bucket": bucket})
    return rows


def coverage(rows):
    """How many reds the triage could re-ask before and after hoisting."""
    askable_states = ("HEALED_SINCE", "STILL_RED")
    before = sum(1 for r in rows if r["state"] in askable_states)
    after = before + sum(1 for r in rows if r["bucket"] == "HOIST_NOW")
    return before, after, len(rows)


def verdict_of(before, after, total):
    if total == 0:
        return "NO_REDS"
    if after == total:
        return "HOIST_PLAN_CLOSES_THE_GAP"
    if after * 100 >= total * 90:
        return "HOIST_PLAN_LANDS_90PCT"
    return "HOIST_PLAN_PARTIAL"


def build(triage_path, map_path):
    triage = load(triage_path)
    shapes = {k: (v or {}).get("shape") for k, v in (load(map_path).get("legs") or {}).items()}
    reds = [(r.get("name"), r.get("state") or "UNKNOWN") for r in (triage.get("rows") or [])]
    rows = plan(reds, shapes)
    before, after, total = coverage(rows)
    buckets = {}
    for r in rows:
        buckets.setdefault(r["bucket"], []).append(r["leg"])
    return {
        "schema": "smoke-red-hoist-plan/v1",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "inputs": {"triage": os.path.relpath(triage_path, ROOT),
                   "inline_leg_map": os.path.relpath(map_path, ROOT),
                   "smoke_ts": triage.get("smoke_ts")},
        "reds": total,
        "askable_before": before,
        "askable_after": after,
        "verdict": verdict_of(before, after, total),
        "bucket_counts": {k: len(v) for k, v in sorted(buckets.items())},
        "buckets": {k: v for k, v in sorted(buckets.items())},
        "rows": rows,
    }


def selftest():
    fails = []

    def leg(ok, msg):
        if not ok:
            fails.append(msg)

    rows = plan(
        [("r1", "UNKNOWN"), ("r2", "UNKNOWN"), ("r3", "UNKNOWN"), ("r4", "HEALED_SINCE"),
         ("r6", "SKIPPED_KIND")],
        {"r1": "ready", "r2": "one_hop", "r3": "chained", "r4": "ready", "r6": "ready"},
    )
    by = {r["leg"]: r for r in rows}
    leg(by["r1"]["bucket"] == "HOIST_NOW" and by["r2"]["bucket"] == "HOIST_NOW",
        "ready/one_hop must be hoistable: %r %r" % (by["r1"]["bucket"], by["r2"]["bucket"]))
    leg(by["r3"]["bucket"] == "HOIST_LATER", "chained must not be promised: %r" % by["r3"]["bucket"])
    leg(by["r4"]["bucket"] == "ALREADY_ASKABLE",
        "an already re-asked red is not a hoist candidate: %r" % by["r4"]["bucket"])
    leg(by["r6"]["bucket"] == "SKIPPED_BY_POLICY",
        "a state the triage skipped by policy is not a hoist promise: %r" % by["r6"]["bucket"])
    r5 = plan([("absent", "UNKNOWN")], {})[0]
    leg(r5["bucket"] == "NOT_IN_SUITE",
        "a leg the suite map cannot place must be named as missing, not counted as cheap: %r"
        % r5["bucket"])
    before, after, total = coverage(rows)
    leg((before, after, total) == (1, 3, 5), "coverage maths: %r" % ((before, after, total),))
    leg(after <= total, "a plan can never promise more reds than were red: %d > %d" % (after, total))
    leg(verdict_of(0, 0, 0) == "NO_REDS", "an empty smoke is not a 100% plan")
    leg(verdict_of(1, 9, 10) == "HOIST_PLAN_LANDS_90PCT", "9/10 must read as 90pct")
    leg(verdict_of(1, 8, 10) == "HOIST_PLAN_PARTIAL", "8/10 must not read as 90pct")
    leg(verdict_of(1, 10, 10) == "HOIST_PLAN_CLOSES_THE_GAP", "full coverage must say so")
    n = 13
    print("selftest %d/%d PASS" % (n - len(fails), n))
    for f in fails:
        print("  FAIL " + f)
    return 0 if not fails else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    triage = os.path.join(ROOT, "results", "_smoke_red_triage.bm-c.json")
    map_path = None
    out = OUT
    for a in argv:
        if a.startswith("--triage="):
            triage = os.path.join(ROOT, a.split("=", 1)[1])
        elif a.startswith("--map="):
            map_path = os.path.join(ROOT, a.split("=", 1)[1])
        elif a.startswith("--out="):
            out = os.path.join(ROOT, a.split("=", 1)[1])
    if map_path is None:
        print("need --map=<inline leg map json>", file=sys.stderr)
        return 2
    face = build(triage, map_path)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("%s reds=%d askable %d->%d buckets=%s -> %s"
          % (face["verdict"], face["reds"], face["askable_before"], face["askable_after"],
             face["bucket_counts"], os.path.relpath(out, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
