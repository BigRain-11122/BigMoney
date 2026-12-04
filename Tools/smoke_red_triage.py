"""Re-triage the last smoke run's reds now that the tree has moved on.

Why this exists (r2473): a smoke run taken while the S6 chain is in flight keeps
35 legs red, nearly all of them with a "STALE ... moved" tail -- the face was
republished underneath the run. Those reds are not defects, but the summary file
prints them next to real ones with no difference, so each round starts by
eyeballing 35 lines again (r1861/r1934 family: "the face moved" is a third
state, not a failure).

This tool answers one question per red: does it still fail if I ask it again
now? It re-runs the failing leg's own command when the leg is a plain
(name, script, args) contract leg that smoke_test.py registers as a tuple, and
classifies every red into kinds so the operator can see at a glance which ones
are the moving-chain family.

Read-only: it never repairs a face, never writes to any face -- only the
evidence file results/_smoke_red_triage.<machine>.json.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SMOKE = os.path.join(ROOT, "logs", "smoke_legs.json")
TEST_SRC = os.path.join(ROOT, "smoke_test.py")

STALE_WORDS = ("STALE", "moved", "MOVED", "NOT current", "priced on")
PARITY_WORDS = ("parity", "agrees", "does not print", "omits", "!= ")
CONTRACT_WORDS = ("unrecognized arguments", "No such file", "Traceback",
                  "NameError", "syntax", "usage:")


def kind_of(detail: str) -> str:
    d = detail or ""
    if any(w in d for w in CONTRACT_WORDS):
        return "CONTRACT"
    if any(w in d for w in STALE_WORDS):
        return "STALE_MOVED"
    if any(w in d for w in PARITY_WORDS):
        return "PARITY"
    return "OTHER"


def leg_commands() -> dict:
    """Name -> (script, args) for the legs smoke_test.py registers as tuples.

    Matches the shape:
        ("product: ... ",
         "scripts/foo.py", ["--check"]),
    Inline try/except legs have no tuple and stay unmapped (UNKNOWN).
    """
    try:
        src = io.open(TEST_SRC, encoding="utf-8", errors="replace").read()
    except OSError:
        return {}
    out = {}
    pat = re.compile(
        r'\(\s*"([^"]+)"\s*,\s*\n?\s*"(scripts/[^"]+\.py)"\s*,\s*\[([^\]]*)\]',
        re.S)
    for name, script, args in pat.findall(src):
        argv = re.findall(r'"([^"]*)"', args)
        out[name] = (script, argv)
    return out


def selftest() -> int:
    """Prove the classifier speaks, on inputs whose right answer is known."""
    bad = []
    cases = [
        ("exit=2 | STALE the panels moved since this face priced them", "STALE_MOVED"),
        ("STALE FACE: priced before swap_stack, swap_units was rewritten", "STALE_MOVED"),
        ("this face is priced on the panel bar 2026-12-03", "STALE_MOVED"),
        ("selftest: FAIL ['risk tape agrees with daily report']", "PARITY"),
        ("the page does not print the premium (4,596)", "PARITY"),
        ("unrecognized arguments: check", "CONTRACT"),
        ("Traceback (most recent call last)", "CONTRACT"),
        ("dash=24/45=53.33% holes=21 tier=marks face=24/45", "OTHER"),
        ("", "OTHER"),
    ]
    for detail, want in cases:
        got = kind_of(detail)
        if got != want:
            bad.append(f"{detail[:40]!r} -> {got} (want {want})")
    cmds = leg_commands()
    if not cmds:
        bad.append("no contract legs parsed out of smoke_test.py")
    else:
        sample = next(iter(cmds.items()))
        if not sample[0] or not sample[1][0].startswith("scripts/"):
            bad.append(f"parsed leg shape looks wrong: {sample}")
    print("SMOKE-RED-TRIAGE selftest: %d/%d OK, %d contract legs mapped"
          % (len(cases) - len(bad), len(cases), len(cmds)))
    for b in bad:
        print("  FAIL", b)
    return 0 if not bad else 3


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if "--selftest" in argv:
        return selftest()
    wait = 240
    path = SMOKE
    for a in argv:
        if a.startswith("--smoke="):
            path = os.path.join(ROOT, a.split("=", 1)[1])
        elif a.startswith("--timeout="):
            wait = int(a.split("=", 1)[1])
    try:
        d = json.load(io.open(path, encoding="utf-8", errors="replace"))
    except OSError as e:
        print(f"no smoke summary at {path}: {e}")
        return 2
    failed = d.get("failed") or []
    cmds = leg_commands()
    rows = []
    for f in failed:
        name = f.get("name", "")
        detail = f.get("detail", "")
        k = kind_of(detail)
        row = {"name": name, "kind": k, "detail": detail[:200],
               "smoke_ts": d.get("ts"), "rerun": None}
        cmd = cmds.get(name)
        if cmd and k in ("STALE_MOVED", "PARITY"):
            script, args = cmd
            try:
                r = subprocess.run([sys.executable, script, *args], cwd=ROOT,
                                   capture_output=True, timeout=wait)
                tail = ((r.stdout or b"") + (r.stderr or b"")).decode(
                    "utf-8", "replace").strip().splitlines()
                row["rerun"] = {"rc": r.returncode, "tail": (tail or [""])[-1][:200]}
                row["state"] = ("HEALED_SINCE" if r.returncode == 0
                                else "STILL_RED")
            except subprocess.TimeoutExpired:
                row["rerun"] = {"rc": None, "tail": f"timeout {wait}s"}
                row["state"] = "UNKNOWN"
        else:
            row["state"] = "UNKNOWN" if not cmd else "SKIPPED_KIND"
        rows.append(row)

    counts = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    out = {"ts": d.get("ts"), "smoke_legs": d.get("legs"),
           "smoke_pass": d.get("pass"), "smoke_fail": d.get("fail"),
           "kinds": kinds, "states": counts, "rows": rows}
    dst = os.path.join(ROOT, "results", f"_smoke_red_triage.{os.environ.get('BIGMONEY_MACHINE', 'bm-c')}.json")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with io.open(dst, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(f"SMOKE-RED-TRIAGE legs={d.get('legs')} red={len(rows)} kinds={kinds} "
          f"states={counts} -> {os.path.relpath(dst, ROOT)}")
    for r in rows:
        if r["state"] in ("HEALED_SINCE",):
            print(f"  HEALED {r['name']}  (smoke: {r['detail'][:60]})")
        elif r["state"] == "STILL_RED":
            print(f"  RED    {r['name']}  {r['rerun']['tail'][:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
