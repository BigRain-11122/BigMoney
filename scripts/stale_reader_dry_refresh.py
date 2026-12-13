"""Stale-reader dry refresh: would a consumed-but-never-says-STALE face change today?

r2851 (bm-c).  r2848 split the 29 never-says-STALE legs into 16 with readers and 13
without; r2850 repriced the 13 and found 5 of them are really consumed.  Both rounds
left the same question open: is a stale label on one of those 5 faces *harm* (the
published numbers would move if the face were rebuilt on today's panel) or just a
label (same numbers, only the calendar moved)?

This tool answers it without touching any published face: it imports each producer,
calls its pure ``build()`` in memory, and compares the fresh payload against the
bytes on disk.  No face is written; the only output is this tool's own result file.

Subcommands
  run       rebuild-in-memory x compare x write results/stale_reader_dry_refresh.json
  check     re-derive the verdict from the result face; STALE (rc3) when an input
            face or its evidence_cutoff moved since the run
  selftest  offline negative controls (no producer import, no panel read)

Exit codes: 0 ok / 1 build error on some face (still writes the face) / 2 usage
"""
import hashlib
import importlib.util
import json
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "stale_reader_dry_refresh.json")

# face name -> (module file relative to ROOT, published face path, readers from r2850)
FACES = {
    "etf_book_width_gate_headroom": (
        "scripts/etf_book_width_gate_headroom.py",
        "results/etf_book_width_gate_headroom.json",
        2, "scripts/cb_gate_transfer_audit.py + qa card",
    ),
    "etf_book_capacity_worst_day": (
        "scripts/etf_book_capacity_worst_day.py",
        "results/etf_book_capacity_worst_day.json",
        6, "capacity floor book / impact pricing / qa card",
    ),
    "etf_book_ladder_year_axis": (
        "scripts/etf_book_ladder_year_axis.py",
        "results/etf_book_ladder_year_axis.json",
        3, "binding leg swap / capacity ladder / benchmark ruler",
    ),
    "etf_book_voltarget_dial": (
        "scripts/etf_book_voltarget_dial.py",
        "results/etf_book_voltarget_dial.json",
        1, "etf_book_delivery_arm_excess",
    ),
    "trial_labor_direction_audit": (
        "scripts/trial_labor_direction_audit.py",
        "results/trial_labor_direction_audit.json",
        2, "trial_labor_w20 intake + reform face",
    ),
}

# keys whose value is a wall-clock stamp of the run, not a reading
VOLATILE = ("generated", "generated_at", "ts", "elapsed_sec", "machine", "run_id")


def _load_module(rel_path, alias):
    path = os.path.join(ROOT, rel_path)
    spec = importlib.util.spec_from_file_location(alias, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)


def _strip(payload):
    if not isinstance(payload, dict):
        return payload
    return {k: v for k, v in payload.items() if k not in VOLATILE}


def _unwrap(payload):
    """Some producers return (payload, rc); the reading is the first element."""
    while isinstance(payload, tuple):
        payload = payload[0]
    return payload


def diff_payload(old, fresh):
    """Top-level keys whose reading moved, after dropping wall-clock keys."""
    old_s, fresh_s = _strip(old), _strip(fresh)
    if not isinstance(old_s, dict) or not isinstance(fresh_s, dict):
        return None if _canon(old_s) == _canon(fresh_s) else ["<root>"]
    keys = sorted(set(old_s) | set(fresh_s))
    return [k for k in keys if _canon(old_s.get(k)) != _canon(fresh_s.get(k))]


def _cutoff(payload):
    if isinstance(payload, dict):
        for k in ("evidence_cutoff", "cutoff", "asof"):
            if k in payload and not isinstance(payload[k], (dict, list)):
                return payload[k]
    return None


def build_one(name, rel_script, rel_face):
    t0 = time.time()
    row = {"face": name, "script": rel_script, "reads": 0, "readers": FACES[name][2],
           "reader_kind": FACES[name][3]}
    with open(os.path.join(ROOT, rel_face), encoding="utf-8") as fh:
        old = json.load(fh)
    row["face_sha16"] = hashlib.sha256(open(os.path.join(ROOT, rel_face), "rb").read()).hexdigest()[:16]
    row["cutoff_published"] = _cutoff(old)
    try:
        mod = _load_module(rel_script, "dry_" + name)
        if not hasattr(mod, "build"):
            # no in-memory rebuild entry: the producer assembles its payload inline
            # inside main(), so the only way to re-derive it is to write the face.
            # That is itself why this leg can never answer STALE cheaply.
            row["verdict"] = "NO_BUILD_ENTRY"
            row["changed_keys"] = []
            row["n_changed_keys"] = 0
            row["note"] = "producer has no build(); payload assembled inline in main()"
            row["secs"] = round(time.time() - t0, 1)
            return row
        fresh = mod.build()
        fresh = _unwrap(fresh)
        row["verdict"] = "DRIFT" if diff_payload(old, fresh) else "NO_DRIFT"
        row["changed_keys"] = (diff_payload(old, fresh) or [])[:12]
        row["n_changed_keys"] = len(diff_payload(old, fresh) or [])
        row["cutoff_fresh"] = _cutoff(fresh)
    except Exception:
        row["verdict"] = "BUILD_ERROR"
        row["error"] = traceback.format_exc(limit=3).strip().splitlines()[-1][:300]
        row["changed_keys"] = []
        row["n_changed_keys"] = 0
    row["secs"] = round(time.time() - t0, 1)
    return row


def run(only=None):
    todo = [n for n in FACES if not only or n in only]
    fresh_rows = [build_one(n, *FACES[n][:2]) for n in todo]
    rows = fresh_rows
    if only and os.path.exists(OUT):
        # partial rerun: keep the rows this run did not touch, replace the rest
        with open(OUT, encoding="utf-8") as fh:
            prev = {r["face"]: r for r in json.load(fh).get("rows", [])}
        for r in fresh_rows:
            prev[r["face"]] = r
        rows = [prev[n] for n in FACES if n in prev]
    n_drift = sum(1 for r in rows if r["verdict"] == "DRIFT")
    n_same = sum(1 for r in rows if r["verdict"] == "NO_DRIFT")
    n_err = sum(1 for r in rows if r["verdict"] == "BUILD_ERROR")
    n_nob = sum(1 for r in rows if r["verdict"] == "NO_BUILD_ENTRY")
    harm = [r["face"] for r in rows if r["verdict"] == "DRIFT"]
    payload = {
        "schema": "stale-reader-dry-refresh/v1",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "question": ("among the 5 faces r2850 found really consumed, which would change "
                     "their numbers if rebuilt on today's panel (harm) and which are only "
                     "labelled stale (label)?"),
        "verdict": ("HARM" if harm else "LABEL_ONLY"),
        "n_faces": len(rows),
        "n_drift": n_drift,
        "n_no_drift": n_same,
        "n_build_error": n_err,
        "n_no_build_entry": n_nob,
        "harm_faces": harm,
        "rows": rows,
        "inputs": {},
    }
    for row in rows:
        p = os.path.join(ROOT, row["script"])
        payload["inputs"][row["script"]] = hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
        payload["inputs"]["results/" + row["face"] + ".json"] = row["face_sha16"]
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"{payload['verdict']} drift={n_drift} no_drift={n_same} build_error={n_err} "
          f"no_build_entry={n_nob} faces={len(rows)} -> {os.path.relpath(OUT, ROOT)}")
    for row in rows:
        ch = ",".join(row["changed_keys"][:4])
        print(f"  {row['face']:<32} {row['verdict']:<13} {row['secs']:>6.1f}s "
              f"cutoff {row['cutoff_published']}->{row.get('cutoff_fresh')} {ch}")
    return 1 if n_err else 0


def check():
    if not os.path.exists(OUT):
        print("STALE face missing")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    moved = []
    for rel, want in (face.get("inputs") or {}).items():
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            moved.append(rel + " (missing)")
            continue
        got = hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
        if got != want:
            moved.append(rel)
    if moved:
        print("STALE inputs moved: " + "; ".join(sorted(moved)[:6]))
        return 3
    print(f"CHECK_OK verdict={face.get('verdict')} drift={face.get('n_drift')} "
          f"faces={face.get('n_faces')}")
    return 0


def selftest():
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, ""))
        except AssertionError as exc:
            legs.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001
            legs.append((name, False, type(exc).__name__ + ": " + str(exc)))

    def l1():
        assert diff_payload({"a": 1}, {"a": 1}) == []

    def l2():
        assert diff_payload({"a": 1}, {"a": 2}) == ["a"]

    def l3():
        # wall-clock keys never count as readings
        assert diff_payload({"a": 1, "generated": "x"}, {"a": 1, "generated": "y"}) == []

    def l4():
        assert diff_payload({"a": 1}, {"a": 1, "b": 2}) == ["b"]

    def l5():
        assert _cutoff({"evidence_cutoff": "2026-12-09"}) == "2026-12-09"

    def l6():
        assert _cutoff({"x": 1}) is None

    def l7():
        # a face whose only moved key is a wall-clock stamp must read NO_DRIFT
        row = {"old": {"evidence_cutoff": "d", "generated": "t0"},
               "fresh": {"evidence_cutoff": "d", "generated": "t1"}}
        assert diff_payload(row["old"], row["fresh"]) == []

    def l8():
        assert _strip({"generated": 1, "machine": "x", "k": 2}) == {"k": 2}

    def l9():
        # producers that return (payload, rc) must not be read as a root mismatch
        assert diff_payload({"a": 1}, _unwrap(({"a": 1}, 2))) == []

    def l10():
        assert _unwrap((( {"a": 1}, 2 ),)) == {"a": 1}

    for name, fn in (("L1 identical", l1), ("L2 scalar moved", l2), ("L3 wall-clock ignored", l3),
                     ("L4 added key", l4), ("L5 cutoff", l5), ("L6 no cutoff", l6),
                     ("L7 stamp-only is NO_DRIFT", l7), ("L8 strip volatile", l8),
                     ("L9 tuple payload", l9), ("L10 nested tuple", l10)):
        leg(name, fn)
    bad = [x for x in legs if not x[1]]
    for name, ok, err in legs:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + err))
    print(f"selftest {len(legs) - len(bad)}/{len(legs)}")
    return 0 if not bad else 1


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip().splitlines()[0])
        print("usage: run [--only=face,...] | check | selftest")
        return 2
    cmd = argv[0]
    if cmd not in ("run", "check", "selftest"):
        print(f"unknown subcommand: {cmd}")
        return 2
    if cmd == "run":
        only = None
        for arg in argv[1:]:
            if arg.startswith("--only="):
                only = {x for x in arg.split("=", 1)[1].split(",") if x}
        unknown = (only or set()) - set(FACES)
        if unknown:
            print("unknown face(s): " + ",".join(sorted(unknown)))
            return 2
        return run(only)
    return {"check": check, "selftest": selftest}[cmd]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
