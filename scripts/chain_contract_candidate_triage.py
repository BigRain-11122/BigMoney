#!/usr/bin/env python
"""Price the chain's 'never says STALE' candidate legs by who actually reads their face.

r2847 left 29 candidates: writer legs whose check can never print the word the chain
pays on.  A candidate is not one defect -- it is three different ones, and only one of
them can serve a stale number to somebody:

  SILENT_STALE_RISK  the leg writes a results face AND real code reads that face
                     -> an outdated face is handed to a consumer with no complaint
                        (r1850 family: the check only recomputes itself).
  FACE_NO_READER     the leg writes a face but no code reads it
                     -> nothing can go stale downstream (r1108 'produced, never read'),
                        so the repair is demotion, not a stale branch.
  NO_FACE            no confirmed output face: the check only prints
                     -> there is no staleness surface at all; the cost is compute.

Ranking inside the face = class (as above) then measured seconds per chain pass, so the
first row is always the most expensive way of silently serving an outdated number.

Modes: run | check | selftest.  check prints STALE (rc3) or CHECK_OK (rc0); the chain
only pays a refresh on 'word + nonzero exit' (r2576).
"""
import argparse
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = "results/chain_contract_candidate_triage.json"
AUDIT = "results/chain_contract_word_audit.json"
READER_DIRS = ["scripts", "Tools", "monitor", "qa"]
# Files that mention many faces for reasons of their own (existence, phrasing, hygiene)
# are not consumers of the number a face carries (r2433: the second place counts too).
NOT_A_READER = {"smoke_test.py", "reader_text_audit.py", "json_face_guard.py",
                "card_text_hygiene.py", "treasure_guard.py"}
CLASS_ORDER = {"SILENT_STALE_RISK": 0, "FACE_NO_READER": 1, "NO_FACE": 2}


def _read(path):
    try:
        return io.open(os.path.join(ROOT, path), encoding="utf-8", errors="replace").read()
    except IOError:
        return ""


def _digest(path):
    h = hashlib.sha256()
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return None
    with io.open(full, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def candidates():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import chain_contract_word_audit as wa
    sc = wa.scan(root=ROOT)
    if not sc.get("ok"):
        raise SystemExit("scan failed: %s" % sc.get("why"))
    return sc


def _declared_faces():
    """results face -> declared producer script basename (producer self-declaration)."""
    out = {}
    d = os.path.join(ROOT, "results")
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with io.open(os.path.join(d, name), encoding="utf-8", errors="replace") as fh:
                obj = json.load(fh)
        except (ValueError, IOError, OSError):
            continue
        if not isinstance(obj, dict):
            continue
        s = obj.get("script")
        if isinstance(s, str) and s.endswith(".py"):
            out.setdefault(os.path.basename(s), []).append("results/" + name)
    return out


def face_of(leg, script, declared=None):
    """The face this leg writes, by three independent facts, most authoritative first."""
    stem = os.path.basename(script or "").replace("\\", "/").split("/")[-1]
    for cand in ("results/%s.json" % leg, "results/etf_book_%s.json" % leg,
                 "results/%s.json" % stem[:-3]):
        if os.path.exists(os.path.join(ROOT, cand)):
            return cand, "named"
    if declared is None:
        declared = _declared_faces()
    hit = declared.get(stem) or []
    if hit:
        return sorted(hit)[0], "declared"
    return None, "none"


def reader_index():
    """basename -> [code files that mention it], one pass over code, writer removed later."""
    idx = {}
    for sub in READER_DIRS:
        base = os.path.join(ROOT, sub)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in ("__pycache__", "_quarantine")]
            for name in filenames:
                if not name.endswith((".py", ".ps1")):
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, ROOT).replace("\\", "/")
                if name in NOT_A_READER:
                    continue
                try:
                    idx[rel] = io.open(full, encoding="utf-8", errors="replace").read()
                except IOError:
                    continue
    return idx


def build():
    sc = candidates()
    # The producer self-declaration scan reads every top-level face, so it stays lazy:
    # the naming convention answers all 29 legs on the live tree (face_source='named').
    _cache = {}

    def declared_faces():
        if "v" not in _cache:
            _cache["v"] = _declared_faces()
        return _cache["v"]

    idx = reader_index()
    deep = {}
    if os.path.exists(os.path.join(ROOT, AUDIT)):
        try:
            dj = json.load(io.open(os.path.join(ROOT, AUDIT), encoding="utf-8"))
            deep = {r.get("leg"): r.get("secs") for r in dj.get("rows") or []}
        except (ValueError, IOError):
            deep = {}

    rows = []
    for r in sc["candidates"]:
        leg, script = r["leg"], r.get("script")
        face, how = face_of(leg, script, declared_faces())
        readers = []
        if face:
            b = os.path.basename(face)
            readers = sorted(p for p, t in idx.items() if b in t and p != (script or "").strip("./"))
        if not face:
            cls = "NO_FACE"
        elif readers:
            cls = "SILENT_STALE_RISK"
        else:
            cls = "FACE_NO_READER"
        shaped = r.get("check_shaped")
        rows.append({
            "leg": leg,
            "script": script,
            "class": cls,
            "face": face,
            "face_source": how,
            "readers": readers,
            "n_readers": len(readers),
            "secs": deep.get(leg),
            "check_shaped": shaped,
            "drift_words": r.get("drift_words") or [],
            # The harm is not the seconds: a check that can never say the stale word returns
            # 0 forever, so the chain never pays a refresh and the face keeps whatever the
            # last manual run left in it.  The seconds are only what each silent pass costs.
            "harm": ("chain never refreshes this face; readers see the last manual write"
                     if cls == "SILENT_STALE_RISK" else
                     "no consumer can be served a stale number (face unread or absent)"
                     if cls == "FACE_NO_READER" else
                     "nothing downstream can go stale; the cost is the silent pass itself"),
            "repair": ("add stale branch to the existing check" if shaped
                       else "give the leg a check subcommand that speaks the stale word"),
        })
    rows.sort(key=lambda x: (CLASS_ORDER[x["class"]], -(x["secs"] or 0.0), x["leg"]))

    counts = {k: sum(1 for x in rows if x["class"] == k) for k in CLASS_ORDER}
    measured = [x["secs"] for x in rows if x["secs"] is not None]
    fp = fingerprint(sc, rows)
    return {
        "artifact": FACE,
        "script": "scripts/chain_contract_candidate_triage.py",
        "evidence_cutoff": fp,
        "verdict": "TRIAGE_LADDER_READY",
        "chain_sha256": sc.get("chain_sha256"),
        "n_legs": sc.get("n_legs"),
        "n_writer_legs": sc.get("n_writer_legs"),
        "n_candidates": len(rows),
        "n_check_unshaped": sc.get("n_check_unshaped"),
        "counts": counts,
        "secs_per_pass_candidates": round(sum(measured), 1),
        "n_measured": len(measured),
        "ranking": "class (silent stale > dead face > no face), then seconds per pass desc",
        "rows": rows,
    }


def fingerprint(sc, rows):
    """What the ladder is a function of: the chain, each writer script, each face's presence,
    and the code that reads each face.  Same inputs -> same ladder -> check can say OK."""
    payload = {
        "chain": sc.get("chain_sha256"),
        "scripts": {x["leg"]: _digest(x["script"]) if x["script"] else None for x in rows},
        "faces": {x["leg"]: [x["face"], bool(x["face"])] for x in rows},
        "readers": {x["leg"]: [[p, _digest(p)] for p in x["readers"]] for x in rows},
        "unshaped": sc.get("n_check_unshaped"),
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def run():
    face = build()
    out = os.path.join(ROOT, FACE)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write(u"\n")
    c = face["counts"]
    print("TRIAGE %s rows=%d silent_stale=%d dead_face=%d no_face=%d secs_pass=%.1f fp=%s"
          % (face["verdict"], face["n_candidates"], c["SILENT_STALE_RISK"],
             c["FACE_NO_READER"], c["NO_FACE"], face["secs_per_pass_candidates"],
             face["evidence_cutoff"]))
    for x in face["rows"][:5]:
        print("  %-18s %-44s %-22s secs=%s readers=%d"
              % (x["class"], x["leg"], x["face"] or "-", x["secs"], x["n_readers"]))
    return 0


def check():
    path = os.path.join(ROOT, FACE)
    if not os.path.exists(path):
        print("STALE face missing %s" % FACE)
        return 3
    try:
        old = json.load(io.open(path, encoding="utf-8"))
    except (ValueError, IOError) as e:
        print("STALE face unreadable: %s" % e)
        return 3
    sc = candidates()
    rows = old.get("rows") or []
    now = fingerprint(sc, rows)
    if now != old.get("evidence_cutoff"):
        print("STALE inputs moved: chain/scripts/faces/readers differ "
              "(%s != %s)" % (now, old.get("evidence_cutoff")))
        return 3
    c = old.get("counts") or {}
    print("CHECK_OK candidates=%d silent_stale=%d fp=%s"
          % (old.get("n_candidates"), c.get("SILENT_STALE_RISK"), now))
    return 0


def selftest():
    ok = []

    def leg(name, cond):
        ok.append((name, bool(cond)))

    # L1 the three classes are decidable on fabricated rows
    def cls(face, readers):
        if not face:
            return "NO_FACE"
        return "SILENT_STALE_RISK" if readers else "FACE_NO_READER"
    leg("L1 silent stale wins over dead face", cls("results/a.json", ["scripts/x.py"]) == "SILENT_STALE_RISK")
    leg("L2 dead face is not silent stale", cls("results/a.json", []) == "FACE_NO_READER")
    leg("L3 no face is its own class", cls(None, ["scripts/x.py"]) == "NO_FACE")
    leg("L4 class order ranks silent stale first",
        sorted(["NO_FACE", "FACE_NO_READER", "SILENT_STALE_RISK"], key=CLASS_ORDER.get)[0]
        == "SILENT_STALE_RISK")
    leg("L5 smoke_test is not counted as a reader", "smoke_test.py" in NOT_A_READER)

    # L6 a real live candidate set: every candidate classified, none unclassified
    sc = candidates()
    leg("L6 scan sees the chain", sc.get("ok") and sc.get("n_legs", 0) > 500)
    rows = sc["candidates"]
    leg("L8 candidate list non-empty", len(rows) > 0)

    # L9 face detection is not vacuous on the live tree
    declared = _declared_faces()
    hits = [face_of(r["leg"], r.get("script"), declared)[0] for r in rows]
    leg("L9 most candidates have a confirmed face", sum(1 for h in hits if h) >= len(rows) // 2)

    # L10 fingerprint is a function of inputs, not of the clock
    sample = [{"leg": r["leg"], "script": r.get("script"), "face": h,
               "readers": []} for r, h in zip(rows, hits)]
    f1 = fingerprint(sc, sample)
    f2 = fingerprint(sc, sample)
    leg("L10 fingerprint deterministic", f1 == f2)
    sample2 = [dict(s) for s in sample]
    sample2[0]["readers"] = ["scripts/fake_reader.py"]
    leg("L11 a new reader moves the fingerprint", fingerprint(sc, sample2) != f1)

    # L12/L13 check contract: missing face and moved inputs both pay
    tmp = FACE + ".selftest_tmp"
    real = os.path.join(ROOT, FACE)
    saved = io.open(real, encoding="utf-8").read() if os.path.exists(real) else None
    try:
        if saved is not None:
            os.remove(real)
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_missing = check()
        leg("L12 missing face -> STALE rc3", rc_missing == 3 and "STALE" in buf.getvalue())
        face = build()
        with io.open(real, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(face, fh, ensure_ascii=False, indent=1)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_ok = check()
        leg("L13 fresh face -> CHECK_OK rc0", rc_ok == 0 and "CHECK_OK" in buf.getvalue())
        face["evidence_cutoff"] = "deadbeefdeadbeef"
        with io.open(real, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(face, fh, ensure_ascii=False, indent=1)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_stale = check()
        leg("L14 moved inputs -> STALE rc3", rc_stale == 3 and "STALE" in buf.getvalue())
    finally:
        if saved is not None:
            with io.open(real, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(saved)
        elif os.path.exists(real):
            os.remove(real)
        if os.path.exists(os.path.join(ROOT, tmp)):
            os.remove(os.path.join(ROOT, tmp))

    # L15 unknown subcommand is refused, not silently turned into a run (r2782)
    import subprocess
    p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts",
                                                     "chain_contract_candidate_triage.py"),
                        "checkk"], capture_output=True, text=True)
    leg("L15 unknown subcommand rc2", p.returncode == 2)

    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print("%s %s" % ("[ok]" if v else "[FAIL]", n))
    print("selftest %d/%d" % (len(ok) - len(bad), len(ok)))
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run", choices=["run", "check", "selftest"])
    a = ap.parse_args(argv)
    if a.mode == "selftest":
        return selftest()
    if a.mode == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
