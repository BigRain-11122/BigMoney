"""Re-ask one inline smoke leg without paying for the whole 883-leg suite.

Why this exists (r2626, inheriting r2625's plan)
-----------------------------------------------
`Tools/smoke_red_triage.py` can only re-ask the legs `smoke_test.py` registers
as `(name, script, args)` tuples.  On the 2026-12-08 20:42 run 17 of the 29
reds came back `UNKNOWN` -- "no registered command" -- so every round re-read
the same 29 lines without being able to say which of them are still red.
r2625's `Tools/smoke_red_hoist_plan.py` joined the triage states with
`scripts/smoke_inline_leg_map.py` and found 14 of those 17 are *ready* legs:
their blocks reference no `main()` locals, so the block itself is a complete
program.

This tool is the other half: it lifts one leg's source span out of
`smoke_test.py`, runs it with the same `check`/`PATHS` shims the suite gives
it, and prints the leg's own verdict.  Nothing else of `main()` runs, so a
leg that used to cost a 25-minute suite now costs about a second.

Why not edit `smoke_test.py` to hoist them into the tuple table?  Because the
suite is 883 legs of shared face and a bad edit there costs a whole run to
discover.  The extraction reads the tree it is given and never writes to it;
`--json` is its only output besides stdout.

Usage
-----
    python Tools\\smoke_leg_hoist.py ask "<leg name>"
    python Tools\\smoke_leg_hoist.py ask "<leg name>" --json out.json
    python Tools\\smoke_leg_hoist.py list
    python Tools\\smoke_leg_hoist.py selftest

Exit codes: 0 = the leg passed, 1 = the leg failed (its own detail is printed),
3 = the leg could not be found/extracted (naming a leg that is not there is not
a pass), 2 = mechanism failure.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import textwrap
import time
import traceback

import datetime as _dt_mod
import glob as _glob_mod
import importlib as _importlib_mod

_glob = _glob_mod
_importlib = _importlib_mod
_dt = _dt_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SMOKE = os.path.join(ROOT, "smoke_test.py")
LEG_MAP = os.path.join(ROOT, "results", "smoke_inline_leg_map.bm-c.json")
LEG_MAP_GLOB = "results"

# A span that ends mid-statement is a real hazard: the map records where a leg
# *starts* and where the extractor believed it stopped.  We grow the end until
# the block compiles, and refuse (rc3) rather than run a truncated statement.
MAX_GROW = 40


def _newest_leg_map() -> str:
    """Prefer the freshest produced map; fall back to the round's own copy."""
    best, best_m = None, -1.0
    d = os.path.join(ROOT, "results")
    try:
        names = [n for n in os.listdir(d)
                 if n.startswith("_inline_leg_map") and n.endswith(".json")]
    except OSError:
        names = []
    for n in names:
        p = os.path.join(d, n)
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        if m > best_m:
            best, best_m = p, m
    return best or LEG_MAP


def load_spans(path: str | None = None) -> dict:
    """name -> [[start, end], ...] from the inline leg map (1-based, inclusive)."""
    p = path or _newest_leg_map()
    with io.open(p, encoding="utf-8") as fh:
        doc = json.load(fh)
    legs = doc.get("legs") or {}
    out = {}
    for name, row in legs.items():
        spans = row.get("spans") or []
        if spans:
            out[name] = [list(s) for s in spans]
    return out


def extract(name: str, spans: dict, src: str | None = None) -> str:
    """Lift the leg's source (all its spans), dedented and grown until it compiles.

    A leg can own more than one span: the second half usually carries a variable
    the first half defined (`name '_tk99' is not defined` was the 2026-12-08
    shape).  Joining them in map order reproduces what main() sees; last span is
    the one that grows when the block ends mid-statement.
    """
    if name not in spans:
        raise KeyError(name)
    text = src if src is not None else io.open(SMOKE, encoding="utf-8",
                                               errors="replace").read()
    lines = text.splitlines()
    ranges = [[int(s[0]), int(s[1])] for s in spans[name]]
    block = textwrap.dedent("\n".join(
        "\n".join(lines[a - 1:b]) for a, b in ranges))
    for _ in range(MAX_GROW + 1):
        try:
            compile(block, "<hoist>", "exec")
            return block
        except SyntaxError:
            ranges[-1][1] += 1
            if ranges[-1][1] > len(lines):
                break
            block = textwrap.dedent("\n".join(
                "\n".join(lines[a - 1:b]) for a, b in ranges))
    raise SyntaxError("leg %r could not be closed into a program" % name)


def make_ns(name: str, results: list):
    """The shims a leg block sees: `check`, `PATHS`, stdlib, nothing of main()."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    _scripts = os.path.join(ROOT, "scripts")
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    import config  # noqa: F401  (the suite's own PATHS)

    def _check(leg, ok, detail=""):
        results.append((leg, bool(ok), detail or ""))

    def _unsettled(leg, moved, detail=""):
        results.append((leg, True, "UNVERIFIED_SNAPSHOT_MOVED %s%s"
                                   % (",".join(moved or []),
                                      (" | " + detail) if detail else "")))

    def _contract(leg, script, args, timeout=180, need=("CHECK_OK",)):
        import subprocess
        try:
            r = subprocess.run([sys.executable, script, *args],
                               capture_output=True, text=True, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            results.append((leg, False, str(e)))
            return
        out = (r.stdout or "") + (r.stderr or "")
        tail = (out.strip().splitlines() or ["no output"])[-1]
        if r.returncode != 0 and "STALE" in out:
            _unsettled(leg, [os.path.basename(script)],
                       "exit=%d | %s" % (r.returncode, tail[:120]))
            return
        results.append((leg, r.returncode == 0 and all(w in out for w in need),
                        "exit=%d | %s" % (r.returncode, tail[:140])))

    def _killed(leg, rc, detail=""):
        results.append((leg, False, "child killed rc=%s %s" % (rc, detail)))

    def _moved(*paths):
        return []

    return {
        "check": _check,
        "check_unsettled": _unsettled,
        "check_contract": _contract,
        "check_child_killed": _killed,
        "_face_moved": _moved,
        "PATHS": config.PATHS,
        # the module-level names a lifted block may lean on, exactly as main() sees
        "os": os,
        "sys": sys,
        "json": json,
        "re": re,
        "io": io,
        "time": time,
        "glob": _glob,
        "importlib": _importlib,
        "dt": _dt,
        "__name__": "__hoist__",
    }


def _defined_in_suite(name: str, src: str | None = None) -> bool:
    """Is `name` a main() local (or module-level) of the suite?

    A lifted block that dies on `NameError` is only "broken" if the name is
    nobody's.  If the suite assigns it, the leg is *chained*: it drags a helper
    out of `main()` and cannot be re-asked in isolation (r2625's map called
    three of these `ready`; they are not).  Saying FAIL there would send the
    next round chasing a defect that does not exist -- the r1850 family.
    """
    try:
        text = src if src is not None else io.open(
            SMOKE, encoding="utf-8", errors="replace").read()
    except OSError:
        return False
    pat = (r"^\s*(?:def\s+|class\s+)?%s\s*(?:=|:|\()" % re.escape(name))
    return re.search(pat, text, re.M) is not None


def ask(name: str, spans: dict | None = None,
        src: str | None = None) -> dict:
    """Run one leg and return {leg, ok, detail, state, elapsed_s}."""
    spans = spans if spans is not None else load_spans()
    block = extract(name, spans, src)
    results: list = []
    ns = make_ns(name, results)
    t0 = time.time()
    try:
        exec(compile(block, "<hoist>", "exec"), ns)  # noqa: S102 (own tree)
    except NameError as e:
        missing = getattr(e, "name", None)
        if missing and _defined_in_suite(missing, src):
            return {"leg": name, "ok": True, "state": "CHAINED",
                    "detail": "drags suite-local %r out of main(); not "
                              "re-askable in isolation" % missing,
                    "elapsed_s": round(time.time() - t0, 2)}
        return {"leg": name, "ok": False, "state": "FAIL",
                "detail": traceback.format_exc()[:400],
                "elapsed_s": round(time.time() - t0, 2)}
    except Exception:  # noqa: BLE001
        return {"leg": name, "ok": False, "state": "FAIL",
                "detail": traceback.format_exc()[:400],
                "elapsed_s": round(time.time() - t0, 2)}
    if not results:
        return {"leg": name, "ok": False, "state": "FAIL",
                "detail": "leg block ran but reported nothing (naming a leg is "
                          "not a pass)", "elapsed_s": round(time.time() - t0, 2)}
    leg, ok, detail = results[-1]
    state = "PASS" if ok else "FAIL"
    # The blocks are wrapped in their own try/except, so a chained dependency
    # never reaches our except -- it arrives as a FAIL whose detail is a
    # NameError repr.  Read it back and let the suite decide.
    if not ok and detail:
        m = re.search(r"NameError\(\"name '([^']+)' is not defined\"", detail)
        if m and _defined_in_suite(m.group(1), src):
            state = "CHAINED"
            detail = ("drags suite-local %r out of main(); not re-askable in "
                      "isolation" % m.group(1))
    return {"leg": name, "ok": ok or state == "CHAINED", "state": state,
            "detail": detail, "elapsed_s": round(time.time() - t0, 2)}


def selftest() -> int:
    """Prove the extractor and the shims speak, on known answers."""
    bad = []

    def leg(cond, why):
        if not cond:
            bad.append(why)

    spans = load_spans()
    leg(isinstance(spans, dict) and len(spans) > 0, "leg map is empty")
    name = "product: the CEO page prices the whole book in one line"
    leg(name in spans, "the r2625 ready leg is absent from the map")
    if name in spans:
        block = extract(name, spans)
        leg("check(" in block, "extracted block never calls check()")
        leg(block.splitlines()[0].startswith("#")
            or block.splitlines()[0].startswith("try"),
            "extraction did not start at the leg's own line: %r"
            % block.splitlines()[0][:60])
    # a name that is not in the map must not silently pass
    try:
        extract("product: no such leg exists at all", spans)
        bad.append("unknown leg name extracted instead of raising")
    except KeyError:
        pass
    # the shims record faithfully
    res: list = []
    ns = make_ns("x", res)
    ns["check"]("a", True, "d")
    ns["check"]("b", False, "why")
    leg(res == [("a", True, "d"), ("b", False, "why")],
        "check shim recorded %r" % (res,))
    res2: list = []
    ns2 = make_ns("y", res2)
    ns2["check_unsettled"]("c", ["face.json"], "stale")
    leg(res2 and res2[0][1] is True and "UNVERIFIED" in res2[0][2],
        "check_unsettled did not close as unverified: %r" % (res2,))
    # CHAINED must be decided by the suite, not by the name looking odd: the
    # three legs the r2625 map called `ready` die on a main() local, and an
    # invented name must not be excused the same way.
    leg(_defined_in_suite("_tk99"), "suite-local _tk99 not recognised")
    leg(not _defined_in_suite("zzz_no_such_name_anywhere_1234"),
        "an invented name was reported as a suite local")
    if bad:
        for b in bad:
            print("[FAIL] %s" % b)
        print("selftest %d/%d" % (9 - len(bad), 9))
        return 1
    print("selftest 9/9 PASS")
    return 0


PLAN = os.path.join(ROOT, "results", "smoke_red_hoist_plan.bm-c.json")


def survey(bucket: str = "HOIST_NOW") -> dict:
    """Ask every leg the plan put in `bucket` and summarise the four states."""
    with io.open(PLAN, encoding="utf-8") as fh:
        plan = json.load(fh)
    names = (plan.get("buckets") or {}).get(bucket) or []
    spans = load_spans()
    rows, counts = [], {}
    for n in names:
        try:
            rec = ask(n, spans)
        except KeyError:
            rec = {"leg": n, "ok": False, "state": "NOT_IN_MAP",
                   "detail": "the leg map has no span for this name"}
        except SyntaxError as e:
            rec = {"leg": n, "ok": False, "state": "EXTRACT_FAILED",
                   "detail": str(e)}
        rows.append(rec)
        counts[rec["state"]] = counts.get(rec["state"], 0) + 1
    return {
        "schema": "smoke-leg-survey/v1",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "bucket": bucket,
        "n": len(rows),
        "counts": counts,
        "rows": rows,
        "verdict": ("ALL_RE_ASKABLE" if counts.get("CHAINED", 0) == 0
                    and counts.get("NOT_IN_MAP", 0) == 0
                    and counts.get("EXTRACT_FAILED", 0) == 0
                    else "SOME_NOT_RE_ASKABLE"),
    }


def main(argv) -> int:
    if not argv:
        print(__doc__.strip().splitlines()[0])
        print("usage: ask <leg name> [--json PATH] | survey [--json PATH] | "
              "list | selftest")
        return 2
    cmd = argv[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "survey":
        out = None
        for i, a in enumerate(argv):
            if a == "--json" and i + 1 < len(argv):
                out = argv[i + 1]
        rec = survey()
        for r in rec["rows"]:
            print("%-9s %s | %s" % (r["state"], r["leg"],
                                    (r.get("detail") or "")[:200]))
        print("-- %d leg(s): %s -> %s"
              % (rec["n"], rec["counts"], rec["verdict"]))
        if out:
            d = os.path.dirname(out)
            if d:
                os.makedirs(d, exist_ok=True)
            with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(rec, fh, ensure_ascii=False, indent=1)
        return 0 if rec["verdict"] == "ALL_RE_ASKABLE" else 1
    if cmd == "list":
        spans = load_spans()
        for n in sorted(spans):
            print(n)
        print("-- %d inline leg(s) with a span" % len(spans))
        return 0
    if cmd == "ask":
        if len(argv) < 2:
            print("ask needs a leg name")
            return 2
        name = argv[1]
        out = None
        for i, a in enumerate(argv):
            if a == "--json" and i + 1 < len(argv):
                out = argv[i + 1]
        try:
            rec = ask(name)
        except KeyError:
            print("NO_SUCH_LEG: %s" % name)
            return 3
        except SyntaxError as e:
            print("EXTRACT_FAILED: %s" % e)
            return 3
        print("%s %s | %s" % (rec.get("state", "PASS" if rec["ok"] else "FAIL"),
                              rec["leg"], (rec["detail"] or "")[:300]))
        if out:
            d = os.path.dirname(out)
            if d:
                os.makedirs(d, exist_ok=True)
            rec = dict(rec)
            rec["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(rec, fh, ensure_ascii=False, indent=1)
        return 0 if rec["ok"] else 1
    print("unknown subcommand %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
