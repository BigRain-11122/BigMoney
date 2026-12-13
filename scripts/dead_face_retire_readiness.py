#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Dead-face retire readiness.

r2848 sorted the 29 never-says-STALE candidate legs into SILENT_STALE_RISK (16,
someone reads the face and is being fed a stale number) and FACE_NO_READER (13,
nobody reads it).  It also said, in its own "not done" list, that the reader test
was *a text mention in code*, not proof of consumption, and that the 13 dead faces
were never judged for retirement.

This tool answers the second question with a different ruler: for each dead face,
does anyone anywhere (code, research, docs, other result faces) touch a
*distinctive number or key* of that face, or only its filename?

  CONSUMED   a non-appearance file mentions a distinctive value or key  -> KEEP
  MENTIONED  only the face path/basename is mentioned (index, list)     -> EDIT_REFS_THEN_RETIRE
  ORPHAN     zero mentions outside the writer and the face itself       -> RETIRE_READY

The face-path mention and the value mention are deliberately different rulers:
an index line saying "results/x.json" costs nothing to keep, a script reading
results/x.json["sharpe"] is a consumer.

Subcommands (unknown -> rc2, r2782): run | check | selftest
  run      rebuild results/dead_face_retire_readiness.json (deterministic, no network)
  check    rc0 fresh and self-consistent / rc3 STALE (inputs moved) / rc1 CHECK_FAIL
"""

import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRIAGE = "results/chain_contract_candidate_triage.json"
FACE = "results/dead_face_retire_readiness.json"

# Keys that every face carries for its own bookkeeping.  They are not evidence that
# anyone consumed the answer (r2433: a shared word is not a shared reading).
META_KEYS = {
    "face", "script", "generated", "evidence_cutoff", "question", "spec", "panel",
    "verdict", "tool", "note", "notes", "source_note", "source_check", "asof",
    "cutoff", "version", "schema", "elapsed_sec", "runtime_sec", "why", "ok",
    "disclaimer", "method", "method_note", "kind", "lane", "host", "machine",
}

# Files that mention many faces for reasons of their own: existence checks, phrasing
# audits, card hygiene, treasure guards, and the two audit tools that produced the
# candidate list in the first place.  Reading a face to check it exists is not
# consuming the number it carries.
APPEARANCE = {
    "smoke_test.py", "reader_text_audit.py", "json_face_guard.py",
    "card_text_hygiene.py", "treasure_guard.py",
    "chain_contract_candidate_triage.py", "chain_contract_word_audit.py",
    "chain_contract_checkonly_audit.py", "dead_face_retire_readiness.py",
    "s6_chain_bmc.py", "s6_chain_bma.py", "s6_chain_bmb.py",
}

SCAN_DIRS = ["scripts", "Tools", "monitor", "qa", "research", "docs", "knowledge",
             "live", "firm", "state", "results"]
SCAN_EXT = (".py", ".ps1", ".md", ".json", ".html", ".js", ".txt", ".yml", ".yaml")
SKIP_DIRS = {"__pycache__", "_quarantine", "node_modules", ".git"}
MAX_BYTES = 512 * 1024

VERDICT_ORDER = {"CONSUMED": 0, "RING_ONLY": 1, "MENTIONED": 2, "UNJUDGEABLE": 3,
                 "ORPHAN": 4, "NO_FACE_ANYMORE": 5}
RETIRE = {"CONSUMED": "KEEP", "MENTIONED": "EDIT_REFS_THEN_RETIRE",
          "RING_ONLY": "BREAK_RING_THEN_RETIRE",
          "UNJUDGEABLE": "NEEDS_MANUAL_READER_CHECK", "ORPHAN": "RETIRE_READY",
          "NO_FACE_ANYMORE": "ALREADY_GONE"}
ROUND_WORDS = {"0.0000", "1.0000", "-1.0000", "2.0000", "100.0000", "0.5000", "0.1000"}
# The triage face names every dead face it classifies, and this tool names them again.
# If they counted as readers, every face would always look "mentioned".
SKIP_FACES = {TRIAGE, FACE}


def _read(path):
    try:
        return io.open(os.path.join(ROOT, path), encoding="utf-8", errors="replace").read()
    except IOError:
        return ""


def _sha(path):
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return None
    h = hashlib.sha256()
    with io.open(full, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _nums(obj, out, depth=0):
    if depth > 6 or len(out) >= 8:
        return
    if isinstance(obj, bool):
        return
    if isinstance(obj, float):
        # Only a long-tailed float is a fingerprint.  "6.9000" lives in a hundred
        # documents as a percentage; 0.43714285714285715 lives in one place.  The
        # 4-decimal form is kept only for large numbers, where it is still rare.
        s = repr(obj)
        if len(s) >= 10:
            out.add(s)
        elif abs(obj) >= 100:
            t = "%.4f" % obj
            if len(t) >= 8:
                out.add(t)
    elif isinstance(obj, int):
        if abs(obj) >= 100000:
            out.add(str(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _nums(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj[:200]:
            _nums(v, out, depth + 1)


def fingerprints(face_obj):
    """Distinctive words of one face, split by what a hit would prove."""
    nums = set()
    _nums(face_obj, nums)
    # The floor is now on the whole fingerprint: only long-tailed numbers survive
    # _nums, so anything that arrives here is already rare enough to be evidence.
    nums = {n for n in nums if len(n) >= 8}
    keys = set()
    if isinstance(face_obj, dict):
        for k in face_obj:
            if isinstance(k, str) and len(k) >= 8 and k not in META_KEYS:
                keys.add(k)
    longest = sorted(
        [v for v in _walk_strings(face_obj) if len(v) >= 24], key=len, reverse=True)[:2]
    return {"value": sorted(nums)[:8], "key": sorted(keys)[:10],
            "text": [s[:40] for s in longest]}


def _walk_strings(obj, depth=0, out=None):
    if out is None:
        out = []
    if depth > 5:
        return out
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _walk_strings(v, depth + 1, out)
    elif isinstance(obj, list):
        for v in obj[:100]:
            _walk_strings(v, depth + 1, out)
    return out


def _scan_files():
    """Every text file we are willing to read, as (rel, basename)."""
    out = []
    for sub in SCAN_DIRS:
        base = os.path.join(ROOT, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                if not name.endswith(SCAN_EXT):
                    continue
                if name.startswith("_") and sub == "results":
                    continue
                full = os.path.join(dirpath, name)
                try:
                    if os.path.getsize(full) > MAX_BYTES:
                        continue
                except OSError:
                    continue
                out.append((os.path.relpath(full, ROOT).replace("\\", "/"), name))
    return out


def _scan_hits(face_path, fp, files, own_script=None):
    """word -> [files that contain it].  One pass, one alternation."""
    words = {}
    for w in fp["value"]:
        words[w] = "value"
    for w in fp["key"]:
        words[w] = "key"
    for w in fp["text"]:
        words[w] = "text"
    path_words = {face_path, os.path.basename(face_path)}
    all_words = sorted(set(words) | path_words, key=len, reverse=True)
    if not all_words:
        return {}, {}, path_words
    pat = re.compile("|".join(re.escape(w) for w in all_words))
    hit_files = dict((w, []) for w in all_words)
    for rel, name in files:
        if rel == face_path or name in APPEARANCE or rel in SKIP_FACES:
            continue
        if own_script and rel == own_script:
            continue
        try:
            body = io.open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace").read()
        except IOError:
            continue
        for m in pat.finditer(body):
            tok = m.group(0)
            lst = hit_files[tok]
            if not lst or lst[-1] != rel:
                lst.append(rel)
    return hit_files, words, path_words


# A word that lives in more than a handful of files is shared vocabulary, not a
# reading (r2433: a shared word is not a shared reading).  Three is the floor at
# which a hit can still be called "this file reads this face".
DF_MAX = 3


def _is_own_doc(rel, leg):
    """A leg's own research card or QA card quotes its field names; that is the leg
    talking about itself, not a reader consuming the number (r2848 excluded the same
    family on the code side)."""
    stem = os.path.basename(rel).rsplit(".", 1)[0].lower()
    leg = (leg or "").lower()
    norm = lambda s: "".join(c for c in s if c.isalnum())
    stem, leg = norm(stem), norm(leg)
    if not leg or len(stem) < 8:
        return False
    return stem == leg or leg in stem or stem in leg


def judge(hit_files, words, path_words, leg=None):
    value_hits, key_hits, text_hits, path_hits = [], [], [], []
    for w, kind in sorted(words.items()):
        fl = [f for f in (hit_files.get(w) or []) if not _is_own_doc(f, leg)]
        if not fl or len(fl) > DF_MAX:
            continue
        entry = [w, fl[:6], len(fl)]
        if kind == "value":
            value_hits.append(entry)
        elif kind == "key":
            key_hits.append(entry)
        else:
            text_hits.append(entry)
    for w in sorted(path_words):
        fl = [f for f in (hit_files.get(w) or []) if not _is_own_doc(f, leg)]
        if fl:
            path_hits.append([w, fl[:6], len(fl)])
    any_hit = any([f for f in (hit_files.get(w) or []) if not _is_own_doc(f, leg)]
                  for w in words)
    if value_hits or key_hits or text_hits:
        v = "CONSUMED"
    elif path_hits:
        v = "MENTIONED"
    elif any_hit or not words:
        # Every word fired, but only in files too crowded to prove a reader: we
        # cannot tell "nobody reads it" from "we have no word distinctive enough".
        v = "UNJUDGEABLE"
    else:
        v = "ORPHAN"
    consumers = sorted({f for entry in (value_hits + key_hits + text_hits)
                        for f in entry[1]})
    return v, {"value": value_hits, "key": key_hits, "text": text_hits,
               "path": path_hits}, consumers


def _dead_rows(triage):
    rows = triage.get("rows") or triage.get("legs") or []
    out = []
    for r in rows:
        if r.get("class") != "FACE_NO_READER":
            continue
        out.append({"leg": r.get("leg"), "face": r.get("face"),
                    "script": r.get("script"), "secs": r.get("secs")})
    return out


def _ring_mark(rows):
    """Two dead faces reading each other are not two readers.  A consumer that is
    itself one of this batch's faces (or its writer) proves a ring, not an audience."""
    own = {}
    legs = []
    for r in rows:
        legs.append(r.get("leg"))
        for key in ("face", "script"):
            v = (r.get(key) or "").replace("\\", "/")
            if v:
                own[v] = r.get("leg")
    for r in rows:
        if r.get("verdict") != "CONSUMED":
            continue
        outside, ring = [], []
        for c in r.get("consumers") or []:
            who = own.get(c)
            if not who:
                for other in legs:
                    if other and other != r.get("leg") and _is_own_doc(c, other):
                        who = other
                        break
            if who and who != r.get("leg"):
                ring.append(c)
            else:
                outside.append(c)
        r["ring_consumers"] = ring
        r["outside_consumers"] = outside
        if not outside and ring:
            r["verdict"] = "RING_ONLY"
            r["retire"] = RETIRE["RING_ONLY"]


def build(root=ROOT):
    global ROOT
    old = ROOT
    ROOT = root
    try:
        triage_path = os.path.join(root, TRIAGE)
        if not os.path.exists(triage_path):
            return {"ok": False, "why": "triage face missing: %s" % TRIAGE}
        triage = json.load(io.open(triage_path, encoding="utf-8"))
        files = _scan_files()
        rows = []
        for dead in _dead_rows(triage):
            face_path = dead.get("face")
            row = dict(dead)
            obj = None
            if face_path and os.path.exists(os.path.join(root, face_path)):
                try:
                    obj = json.load(io.open(os.path.join(root, face_path), encoding="utf-8"))
                except (ValueError, IOError, OSError):
                    obj = None
            if obj is None:
                row.update({"verdict": "NO_FACE_ANYMORE", "retire": "ALREADY_GONE",
                            "hits": {"value": [], "key": [], "text": [], "path": []},
                            "fp": None})
                rows.append(row)
                continue
            fp = fingerprints(obj)
            hit_files, words, path_words = _scan_hits(
                face_path, fp, files, own_script=dead.get("script"))
            v, hits, consumers = judge(hit_files, words, path_words, leg=dead.get("leg"))
            row.update({"verdict": v, "retire": RETIRE[v], "hits": hits, "fp": fp,
                        "consumers": consumers,
                        "n_value": len(hits["value"]), "n_key": len(hits["key"]),
                        "n_text": len(hits["text"]), "n_path": len(hits["path"]),
                        "n_words": len(words)})
            rows.append(row)
        _ring_mark(rows)
        rows.sort(key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), r.get("leg") or ""))
        counts = {}
        for r in rows:
            counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        return {
            "ok": True,
            "tool": "dead_face_retire_readiness",
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "evidence_cutoff": triage.get("evidence_cutoff") or time.strftime("%Y-%m-%d"),
            "inputs": {"triage": TRIAGE, "triage_sha256": _sha(TRIAGE)},
            "n_dead": len(rows),
            "counts": counts,
            "retire_ready": sum(1 for r in rows if r["retire"] == "RETIRE_READY"),
            "rows": rows,
        }
    finally:
        ROOT = old


def render(face):
    lines = ["dead faces: %d  %s" % (face["n_dead"], json.dumps(face["counts"], sort_keys=True))]
    for r in face["rows"]:
        cons = ",".join(r.get("consumers") or []) or "-"
        lines.append("  %-22s %-11s %-22s value=%d key=%d path=%d  %s" % (
            r["leg"], r["verdict"], r["retire"], r.get("n_value") or 0,
            r.get("n_key") or 0, r.get("n_path") or 0, cons))
    return "\n".join(lines)


def run():
    face = build()
    if not face.get("ok"):
        sys.stdout.write("DEAD_FACE_AUDIT_BLOCKED: %s\n" % face.get("why"))
        return 2
    with io.open(os.path.join(ROOT, FACE), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(face, ensure_ascii=False, indent=1) + "\n")
    sys.stdout.write(render(face) + "\n")
    return 0


def check():
    path = os.path.join(ROOT, FACE)
    if not os.path.exists(path):
        sys.stdout.write("STALE face missing %s\n" % FACE)
        return 3
    face = json.load(io.open(path, encoding="utf-8"))
    now_sha = _sha(TRIAGE)
    if (face.get("inputs") or {}).get("triage_sha256") != now_sha:
        sys.stdout.write("STALE inputs moved (triage sha %s -> %s)\n" % (
            (face.get("inputs") or {}).get("triage_sha256"), now_sha))
        return 3
    bad = []
    for r in face.get("rows") or []:
        v = r.get("verdict")
        hits = r.get("hits") or {}
        strong = bool(hits.get("value") or hits.get("key") or hits.get("text"))
        weak = bool(hits.get("path"))
        if v == "CONSUMED" and not strong:
            bad.append("%s: CONSUMED without a distinctive hit" % r.get("leg"))
        elif v == "RING_ONLY" and (not strong or r.get("outside_consumers")):
            bad.append("%s: RING_ONLY without a closed ring" % r.get("leg"))
        elif v == "MENTIONED" and (strong or not weak):
            bad.append("%s: MENTIONED with the wrong hits" % r.get("leg"))
        elif v in ("ORPHAN", "UNJUDGEABLE") and (strong or weak):
            bad.append("%s: %s carries a hit" % (r.get("leg"), v))
        elif v not in RETIRE:
            bad.append("%s: unknown verdict %s" % (r.get("leg"), v))
        elif r.get("retire") != RETIRE[v]:
            bad.append("%s: retire %s != %s" % (r.get("leg"), r.get("retire"), RETIRE[v]))
    if bad:
        sys.stdout.write("CHECK_FAIL %s\n" % "; ".join(bad[:5]))
        return 1
    sys.stdout.write("CHECK_OK dead=%d ready=%d\n" % (face.get("n_dead") or 0,
                                                     face.get("retire_ready") or 0))
    return 0


# ---------------------------------------------------------------- selftest

def _w(root, rel, body):
    full = os.path.join(root, rel)
    d = os.path.dirname(full)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(full, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)


def selftest():
    ok = []

    def leg(name, cond):
        ok.append((name, bool(cond)))

    # L1 meta keys never become fingerprints
    fp = fingerprints({"face": "x", "script": "y", "generated": "z", "sharpe_ratio_6m": 1.0})
    leg("L1 meta keys excluded", "face" not in fp["key"] and "sharpe_ratio_6m" in fp["key"])

    # L2 only long-tailed floats are fingerprints; 6.9 is not
    val = 0.43714285714285715
    fp = fingerprints({"a": val, "b": 6.9})
    leg("L2 long-tail only", repr(val) in fp["value"] and "6.9" not in fp["value"])

    # L3 a docs index line is a mention, not a consumer
    root = tempfile.mkdtemp(prefix="dfrr_")
    _w(root, "results/chain_contract_candidate_triage.json", json.dumps(
        {"evidence_cutoff": "2026-12-13", "rows": [
            {"leg": "leg_a", "face": "results/leg_a.json", "script": "scripts/leg_a.py", "class": "FACE_NO_READER"}]}))
    _w(root, "results/leg_a.json", json.dumps({"sharpe_ratio_6m": 0.43714285, "n_days": 1234}))
    _w(root, "docs/INDEX.md", "see results/leg_a.json for details\n")
    face = build(root=root)
    leg("L3 path only = MENTIONED", face["rows"][0]["verdict"] == "MENTIONED")

    # L4 reading the number in code is consumption
    _w(root, "scripts/reader.py", 'd = json.load(open("results/leg_a.json"))\nprint(d["sharpe_ratio_6m"])\n')
    face = build(root=root)
    leg("L4 value in code = CONSUMED", face["rows"][0]["verdict"] == "CONSUMED"
        and "scripts/reader.py" in face["rows"][0]["consumers"])

    # L5 the appearance set is not a consumer
    _w(root, "scripts/reader.py", "pass\n")
    _w(root, "scripts/smoke_test.py", 'open("results/leg_a.json")\n')
    face = build(root=root)
    leg("L5 appearance excluded", face["rows"][0]["verdict"] == "MENTIONED")

    # L6 a vanished face is its own verdict, not a zero-hit orphan
    os.remove(os.path.join(root, "results/leg_a.json"))
    face = build(root=root)
    leg("L6 missing face", face["rows"][0]["verdict"] == "NO_FACE_ANYMORE")

    # L7 unknown subcommand -> rc2 (r2782)
    leg("L7 cmds whitelisted", set(CMDS) == {"run", "check", "selftest"})

    # L8 a number that lives in more files than DF_MAX is vocabulary, not a reader:
    # we must say "cannot judge", not "consumed" and not "nobody reads it" (r2818).
    root2 = tempfile.mkdtemp(prefix="dfrr2_")
    _w(root2, "results/chain_contract_candidate_triage.json", json.dumps(
        {"evidence_cutoff": "2026-12-13", "rows": [
            {"leg": "leg_b", "face": "results/leg_b.json", "script": "scripts/leg_b.py", "class": "FACE_NO_READER"}]}))
    val2 = 0.43714285714285715
    _w(root2, "results/leg_b.json", json.dumps({"sharpe_ratio_6m": val2}))
    for i in range(5):
        _w(root2, "scripts/user%d.py" % i, "X = %s\n" % repr(val2))
    face2 = build(root=root2)
    leg("L8 crowded word = UNJUDGEABLE", face2["rows"][0]["verdict"] == "UNJUDGEABLE")

    # L9 two dead faces reading each other are a ring, not an audience
    root3 = tempfile.mkdtemp(prefix="dfrr3_")
    _w(root3, "results/chain_contract_candidate_triage.json", json.dumps(
        {"evidence_cutoff": "2026-12-13", "rows": [
            {"leg": "leg_x", "face": "results/leg_x.json", "script": "scripts/leg_x.py", "class": "FACE_NO_READER"},
            {"leg": "leg_y", "face": "results/leg_y.json", "script": "scripts/leg_y.py", "class": "FACE_NO_READER"}]}))
    _w(root3, "results/leg_x.json", json.dumps({"sharpe_ratio_6m": 0.43714285}))
    _w(root3, "results/leg_y.json", json.dumps({"sharpe_ratio_6m": 0.43714285}))
    _w(root3, "scripts/leg_y.py", 'd = json.load(open("results/leg_x.json"))\nprint(d["sharpe_ratio_6m"])\n')
    face3 = build(root=root3)
    by = dict((r["leg"], r) for r in face3["rows"])
    leg("L9 mutual readers = RING_ONLY", by["leg_x"]["verdict"] == "RING_ONLY")

    n_ok = sum(1 for _, c in ok if c)
    for name, c in ok:
        sys.stdout.write("%s %s\n" % ("PASS" if c else "FAIL", name))
    sys.stdout.write("selftest %d/%d\n" % (n_ok, len(ok)))
    return 0 if n_ok == len(ok) else 1


CMDS = {"run": run, "check": check, "selftest": selftest}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stdout.write(__doc__)
        return 0
    fn = CMDS.get(argv[0])
    if fn is None:
        sys.stderr.write("unknown subcommand: %s (rc2)\n" % argv[0])
        return 2
    return fn()


if __name__ == "__main__":
    sys.exit(main())
