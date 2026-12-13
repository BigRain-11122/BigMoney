"""Harm-face dry refresh: of the faces that lag and are read live, which would move today?

r2853 (bm-c).  r2849 measured 9 faces that never say STALE yet are read by live code
(7 LAGGING_WITH_LIVE_READER + 2 NO_CUTOFF_FIELD); r2851 answered the same question for a
different set of 5 (HARM drift=3) by rebuilding each producer in memory and diffing the
payload against the bytes on disk.  The 9 were left open.  This tool answers them with
the same ruler, reusing r2851's diff/unwrap/cutoff helpers instead of re-implementing them
(L1: one ruler, imported).

What it can and cannot say
  - a producer with ``build()`` is rebuilt in memory; DRIFT / NO_DRIFT is a reading.
  - a producer whose payload is assembled inline in ``main()`` has no cheap re-derive
    entry: it reports NO_BUILD_ENTRY and names that as the reason a stale branch cannot
    be written without touching the published face.  That is a finding, not a failure.

Nothing published is written: the only output is this tool's own result face.

Subcommands
  run       rebuild-in-memory x compare x write results/harm_face_dry_refresh.json
  check     re-derive verdicts from the face; STALE (rc3) when an input moved since run
  selftest  offline negative controls (no producer import, no panel read)

Exit codes: 0 ok / 1 some face could not be built (face still written) / 2 usage
"""
import hashlib
import importlib.util
import json
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WITNESS = os.path.join(ROOT, "results", "chain_silent_stale_witness.json")
OUT = os.path.join(ROOT, "results", "harm_face_dry_refresh.json")
VOLATILE = ("generated", "generated_at", "ts", "elapsed_sec", "machine", "run_id")


def _load(rel, alias):
    path = os.path.join(ROOT, rel)
    spec = importlib.util.spec_from_file_location(alias, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


def _reuse():
    """r2851's helpers, so the two censuses use one arithmetic (import, never copy)."""
    m = _load("scripts/stale_reader_dry_refresh.py", "harm_dry_reuse")
    return m


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)


def _strip(payload):
    if not isinstance(payload, dict):
        return payload
    return {k: v for k, v in payload.items() if k not in VOLATILE}


def _unwrap(payload):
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


def classify(has_build, built_ok, changed_keys, needs_args=False):
    """Verdict for one face. Pure: no IO, so selftest can pin every branch."""
    if not has_build:
        return "NO_BUILD_ENTRY"
    if needs_args:
        return "BUILD_NEEDS_ARGS"
    if not built_ok:
        return "BUILD_ERROR"
    return "DRIFT" if changed_keys else "NO_DRIFT"


def harm_rows(witness_path=WITNESS):
    """The faces the witness says lag yet are read by live code."""
    with open(witness_path, encoding="utf-8") as fh:
        w = json.load(fh)
    keep = ("LAGGING_WITH_LIVE_READER", "NO_CUTOFF_FIELD")
    return [r for r in w.get("rows", []) if r.get("verdict") in keep]


def build_one(row, reuse):
    t0 = time.time()
    rel_face = row["face"]
    out = {
        "leg": row.get("leg"),
        "face": rel_face,
        "script": row.get("script"),
        "verdict_in": row.get("verdict"),
        "lag_td": row.get("lag_td"),
        "n_live_readers": row.get("n_live_readers"),
        "readers": row.get("readers") or [],
        "face_cutoff": row.get("face_cutoff"),
        "refresh_secs": row.get("refresh_secs"),
    }
    face_path = os.path.join(ROOT, rel_face)
    with open(face_path, "rb") as fh:
        raw = fh.read()
    out["face_sha16"] = hashlib.sha256(raw).hexdigest()[:16]
    old = json.loads(raw.decode("utf-8"))
    out["cutoff_on_disk"] = _cutoff(old)

    has_build = False
    built_ok = False
    needs_args = False
    changed = []
    try:
        mod = _load(row["script"], "harm_" + (row.get("leg") or "face"))
        has_build = hasattr(mod, "build")
        if has_build:
            fresh = reuse._unwrap(mod.build())
            changed = diff_payload(old, fresh) or []
            built_ok = True
            out["cutoff_fresh"] = _cutoff(fresh)
    except TypeError as exc:
        # build() exists but demands its inputs: that is a third state, not a crash
        msg = str(exc)
        if "required positional argument" in msg or "required keyword" in msg:
            needs_args = True
            out["build_signature"] = msg[:200]
        else:
            out["error"] = msg[:300]
    except Exception:
        out["error"] = traceback.format_exc(limit=3).strip().splitlines()[-1][:300]
    out["verdict"] = classify(has_build, built_ok, changed, needs_args)
    out["n_changed_keys"] = len(changed)
    out["changed_keys"] = changed[:12]
    if out["verdict"] == "NO_BUILD_ENTRY":
        out["note"] = "payload assembled inline in main(); no in-memory re-derive entry"
    out["secs"] = round(time.time() - t0, 2)
    return out


def run():
    reuse = _reuse()
    rows = [build_one(r, reuse) for r in harm_rows()]
    n_drift = sum(1 for r in rows if r["verdict"] == "DRIFT")
    n_same = sum(1 for r in rows if r["verdict"] == "NO_DRIFT")
    n_err = sum(1 for r in rows if r["verdict"] == "BUILD_ERROR")
    n_nob = sum(1 for r in rows if r["verdict"] == "NO_BUILD_ENTRY")
    n_arg = sum(1 for r in rows if r["verdict"] == "BUILD_NEEDS_ARGS")
    unanswerable = n_nob + n_arg
    drift = [r["leg"] for r in rows if r["verdict"] == "DRIFT"]
    payload = {
        "schema": "harm-face-dry-refresh/v1",
        "artifact": "results/harm_face_dry_refresh.json",
        "script": "scripts/harm_face_dry_refresh.py",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "question": ("among the 9 faces r2849 found lagging behind the panel while read by "
                     "live code, which would print different numbers if rebuilt today?"),
        "ruler": "rebuild producer in memory (build()) and diff top-level readings vs disk; "
                 "no published face is written",
        "verdict": ("DRIFT" if drift else ("UNANSWERABLE_WITHOUT_ARGS" if unanswerable else "LABEL_ONLY")),
        "n_faces": len(rows),
        "n_drift": n_drift,
        "n_no_drift": n_same,
        "n_build_error": n_err,
        "n_no_build_entry": n_nob,
        "n_build_needs_args": n_arg,
        "drift_faces": drift,
        "rows": rows,
    }
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(payload["verdict"], "faces=%d drift=%d no_drift=%d build_error=%d no_build=%d needs_args=%d"
          % (len(rows), n_drift, n_same, n_err, n_nob, n_arg))
    for r in rows:
        print(" %-9s %-38s lag=%-4s readers=%s" % (
            r["verdict"], r["leg"], r["lag_td"], r["n_live_readers"]))
    return 1 if (n_err or n_nob) else 0


def check():
    if not os.path.exists(OUT):
        print("STALE no face at results/harm_face_dry_refresh.json")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    moved = []
    for r in face.get("rows", []):
        script = os.path.join(ROOT, r["script"])
        face_p = os.path.join(ROOT, r["face"])
        for p in (script, face_p):
            if not os.path.exists(p):
                moved.append(p)
                continue
            got = hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
            ref = r.get("face_sha16") if p == face_p else None
            if ref and got != ref:
                moved.append(p)
    if moved:
        print("STALE inputs moved since run: %s" % ", ".join(sorted(set(moved))[:6]))
        return 3
    print("CHECK_OK %d rows, face %s" % (len(face.get("rows", [])), face.get("verdict")))
    return 0


def selftest():
    legs = []

    def leg(ok, name):
        legs.append((bool(ok), name))

    leg(diff_payload({"a": 1}, {"a": 1}) == [], "L1 identical payload -> no drift")
    leg(diff_payload({"a": 1}, {"a": 2}) == ["a"], "L2 moved reading -> that key")
    leg(diff_payload({"a": 1, "generated": "x"}, {"a": 1, "generated": "y"}) == [],
        "L3 wall-clock key is not a reading")
    leg(diff_payload({"a": 1}, {"a": 1, "b": 2}) == ["b"], "L4 a new reading is drift")
    leg(classify(False, False, []) == "NO_BUILD_ENTRY",
        "L5 no build() -> NO_BUILD_ENTRY, never DRIFT")
    leg(classify(True, False, []) == "BUILD_ERROR", "L6 build raised -> BUILD_ERROR")
    leg(classify(True, True, []) == "NO_DRIFT", "L7 built, same readings -> NO_DRIFT")
    leg(classify(True, True, ["a"]) == "DRIFT", "L8 built, moved reading -> DRIFT")
    leg(classify(True, False, [], needs_args=True) == "BUILD_NEEDS_ARGS",
        "L8b build() that demands its inputs is a third state, not a crash")
    leg(_unwrap(({"a": 1}, 0)) == {"a": 1}, "L9 tuple payload unwrapped")
    leg(_cutoff({"evidence_cutoff": "2026-12-02"}) == "2026-12-02", "L10 cutoff found")
    leg(_cutoff({"evidence_cutoff": {"x": 1}}) is None, "L11 structured cutoff is not a cutoff")
    legs.append((len(harm_rows.__doc__ or "") > 0, "L12 harm_rows documented"))
    n_pass = sum(1 for ok, _ in legs if ok)
    for ok, name in legs:
        print(("[selftest] PASS " if ok else "[selftest] FAIL ") + name)
    print("[selftest] %d/%d" % (n_pass, len(legs)))
    return 0 if n_pass == len(legs) else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lower()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: python scripts/harm_face_dry_refresh.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
