#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Does any *production* face read the research family, or only its siblings?

r2690 (bm-c sidecar).  `scripts/face_consumer_census.py` answers "how many source
files name this face" for the whole tree.  For the ETF-book research line that
answer is misleading in one specific way: the probes of this line read each
other's published faces as inputs (that is how `repro` gates work), so a face
that only feeds the next probe still shows up as CODE_MULTI and reads, at a
glance, as "wired".

The question this tool asks is narrower and answerable:

    for each face of this family, name the readers; then split them into
      SELF        its own producer script (the face would exist anyway)
      SIBLING     another script of the same family line (science chain, not a
                  consumer of the answer)
      GATE        smoke_test.py / Tools/* (the face is exercised, not used)
      PRODUCTION  anything else under scripts/ (a page, a paper book, a
                  registry, a decision surface)
    and report NO_PRODUCTION_READER when SELF|SIBLING is all there is.

It is read-only and builds the census in memory -- it never writes the shared
`results/face_consumer_census.json` / `research/FACE_CONSUMER_CENSUS.md`, which is
why it can run while another host owns the tree (r1907).

Usage:
    python scripts/etf_book_face_readers.py run [--prefix etf_book] [--out results/etf_book_face_readers.json]
    python scripts/etf_book_face_readers.py check
    python scripts/etf_book_face_readers.py --selftest
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

OUT = "results/etf_book_face_readers.json"
# This face lives inside the family it audits. Without this, every re-run adds one face
# and every check says "new face" -- the census would be counting its own report (r2531).
SELF_OUTPUT = OUT

GATE_FILES = ("smoke_test.py", "s6_chain_bmc.py", "s6_chain_bma.py", "s6_chain_bmb.py")


def _stem(path):
    return os.path.splitext(os.path.basename(path.replace("\\", "/")))[0]


def _is_gate(ref):
    r = ref.replace("\\", "/")
    return os.path.basename(r) in GATE_FILES or r.startswith("Tools/")


def classify(face_path, code_refs, prefix):
    """Pure function: one face + its code_refs -> reader buckets. No I/O."""
    stem = _stem(face_path)
    buckets = {"SELF": [], "SIBLING": [], "GATE": [], "PRODUCTION": []}
    for ref in code_refs or []:
        rs = _stem(ref)
        if rs == stem:
            buckets["SELF"].append(ref)
        elif _is_gate(ref):
            buckets["GATE"].append(ref)
        elif rs.startswith(prefix):
            buckets["SIBLING"].append(ref)
        else:
            buckets["PRODUCTION"].append(ref)
    wired = bool(buckets["PRODUCTION"] or buckets["GATE"])
    return {
        "face": face_path.replace("\\", "/"),
        "verdict": "HAS_PRODUCTION_READER" if wired else "NO_PRODUCTION_READER",
        "n_self": len(buckets["SELF"]),
        "n_sibling": len(buckets["SIBLING"]),
        "n_gate": len(buckets["GATE"]),
        "n_production": len(buckets["PRODUCTION"]),
        "production_readers": buckets["PRODUCTION"][:8],
        "gate_readers": buckets["GATE"][:8],
        "sibling_readers": buckets["SIBLING"][:8],
    }


def _face_cutoff(root, face_path):
    """Honest cutoff: the face's own field if it has one, else its mtime date."""
    p = os.path.join(root, face_path.replace("/", os.sep))
    try:
        with open(p, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict):
            for k in ("evidence_cutoff", "cutoff", "asof", "tape_bar"):
                v = d.get(k)
                if isinstance(v, str) and len(v) >= 10:
                    return v[:10], "face_field:" + k
    except Exception:
        pass
    try:
        return _dt.date.fromtimestamp(os.path.getmtime(p)).isoformat(), "file_mtime"
    except Exception:
        return None, "unknown"


def build(root=ROOT, prefix="etf_book"):
    import scripts.face_consumer_census as fcc  # noqa: E402

    census = fcc.build(root=root)
    rows = []
    cutoffs = []
    for f in census.get("faces", []):
        face = (f.get("face") or "").replace("\\", "/")
        if not face.endswith(".json") or "/" not in face:
            continue
        if not os.path.basename(face).startswith(prefix):
            continue
        if face == SELF_OUTPUT:
            continue
        if f.get("tier") in ("SCRATCH",):
            continue
        row = classify(face, f.get("code_refs"), prefix)
        row["census_tier"] = f.get("tier")
        cut, src = _face_cutoff(root, face)
        row["face_cutoff"] = cut
        row["face_cutoff_src"] = src
        if cut:
            cutoffs.append(cut)
        rows.append(row)

    rows.sort(key=lambda r: (r["verdict"] != "NO_PRODUCTION_READER", r["face"]))
    bad = [r for r in rows if r["verdict"] == "NO_PRODUCTION_READER"]
    wired = [r for r in rows if r["verdict"] == "HAS_PRODUCTION_READER"]
    if not rows:
        verdict = "NO_FACES"
    elif not wired:
        verdict = "FAMILY_SELF_REFERENTIAL"
    elif len(bad) > len(wired):
        verdict = "FAMILY_MOSTLY_SELF_REFERENTIAL"
    else:
        verdict = "FAMILY_WIRED"

    return {
        "artifact": OUT,
        "question": "for each face of the '%s' family, is any reader outside the family line?" % prefix,
        "generated": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": max(cutoffs) if cutoffs else None,
        "evidence_cutoff_src": "max over family faces (face_field>file_mtime)",
        "prefix": prefix,
        "faces": len(rows),
        "n_no_production_reader": len(bad),
        "n_has_production_reader": len(wired),
        "verdict": verdict,
        "note": (
            "SIBLING readers are the science chain: probe B reads probe A's face as a repro "
            "input. They prove the face is reproducible, not that anything consumes the answer."
        ),
        "scope_note": (
            "Scope is the filename prefix only. The parent books of this line (etf_nobond_vt.json, "
            "etf_equity_alpha.json, etf_robust_pf.json) do not carry the prefix and are NOT counted here "
            "even though they are the heavily-read faces; a 'no reader' row below therefore says the "
            "probe's answer went nowhere, not that the line has no production book."
        ),
        "rows": rows,
    }


def run(prefix, out):
    d = build(prefix=prefix)
    path = os.path.join(ROOT, out.replace("/", os.sep))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("%s faces=%d no_reader=%d wired=%d cutoff=%s"
          % (d["verdict"], d["faces"], d["n_no_production_reader"],
             d["n_has_production_reader"], d["evidence_cutoff"]))
    for r in d["rows"]:
        if r["verdict"] == "NO_PRODUCTION_READER":
            print("  NO_READER %-52s sibling=%d gate=%d" % (r["face"], r["n_sibling"], r["n_gate"]))
        else:
            print("  WIRED     %-52s readers=%s" % (r["face"], r["production_readers"][:3] or r["gate_readers"][:3]))
    print("wrote", out)
    return 0


def check(prefix="etf_book"):
    path = os.path.join(ROOT, OUT.replace("/", os.sep))
    if not os.path.exists(path):
        print("CHECK FAILED: %s missing" % OUT)
        return 1
    with open(path, "r", encoding="utf-8") as fh:
        old = json.load(fh)
    new = build(prefix=prefix)
    problems = []
    if old.get("verdict") != new.get("verdict"):
        problems.append("verdict %s -> %s" % (old.get("verdict"), new.get("verdict")))
    if old.get("faces") != new.get("faces"):
        problems.append("faces %s -> %s" % (old.get("faces"), new.get("faces")))
    old_by = {r["face"]: r for r in old.get("rows", [])}
    for r in new["rows"]:
        o = old_by.get(r["face"])
        if o is None:
            problems.append("new face %s" % r["face"])
        elif o["verdict"] != r["verdict"]:
            problems.append("%s %s -> %s" % (r["face"], o["verdict"], r["verdict"]))
    if problems:
        print("CHECK FAILED")
        for p in problems[:12]:
            print("  -", p)
        return 1
    print("CHECK OK faces=%d %s" % (new["faces"], new["verdict"]))
    return 0


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # a producer-only face is NOT wired
    r = classify("results/etf_book_x.json", ["scripts/etf_book_x.py"], "etf_book")
    leg("producer only -> NO_PRODUCTION_READER", r["verdict"] == "NO_PRODUCTION_READER" and r["n_self"] == 1)
    # a sibling probe is not a consumer
    r = classify("results/etf_book_x.json",
                 ["scripts/etf_book_x.py", "scripts/etf_book_y.py"], "etf_book")
    leg("sibling probe -> still NO_PRODUCTION_READER", r["verdict"] == "NO_PRODUCTION_READER" and r["n_sibling"] == 1)
    # a gate reader counts (it is exercised by every machine)
    r = classify("results/etf_book_x.json", ["Tools/s6_chain_bmc.py"], "etf_book")
    leg("gate -> HAS_PRODUCTION_READER", r["verdict"] == "HAS_PRODUCTION_READER" and r["n_gate"] == 1)
    # a real consumer counts
    r = classify("results/etf_book_x.json", ["scripts/ceo_live_usage.py"], "etf_book")
    leg("foreign script -> HAS_PRODUCTION_READER", r["verdict"] == "HAS_PRODUCTION_READER" and r["n_production"] == 1)
    # smoke_test.py is a gate, Tools/ is a gate
    r = classify("results/etf_book_x.json", ["smoke_test.py", "Tools/foo.py"], "etf_book")
    leg("smoke+Tools are gates", r["n_gate"] == 2 and r["verdict"] == "HAS_PRODUCTION_READER")
    # prefix guarding: a 'etf_bookish' script is NOT a sibling
    r = classify("results/etf_book_x.json", ["scripts/etf_bookish.py"], "etf_book")
    leg("prefix match is a sibling", r["n_sibling"] == 1)
    # stem match on the producer, even from another directory
    r = classify("results/etf_book_x.json", ["Tools/etf_book_x.py"], "etf_book")
    leg("same stem from Tools is SELF", r["n_self"] == 1 and r["verdict"] == "NO_PRODUCTION_READER")
    # windows path normalisation
    r = classify("results\\etf_book_x.json", ["scripts\\etf_book_x.py"], "etf_book")
    leg("backslashes normalise", r["face"].startswith("results/") and r["n_self"] == 1)
    # empty refs
    r = classify("results/etf_book_x.json", [], "etf_book")
    leg("no refs -> NO_PRODUCTION_READER", r["verdict"] == "NO_PRODUCTION_READER")
    # the live family right now: the four newest 16-grid faces must be named by the run
    d = build(prefix="etf_book")
    names = {r["face"] for r in d["rows"]}
    leg("build sees etf_book_admission_rulers",
        "results/etf_book_admission_rulers.json" in names)
    leg("build verdict is one of the three family words",
        d["verdict"] in ("FAMILY_SELF_REFERENTIAL", "FAMILY_MOSTLY_SELF_REFERENTIAL", "FAMILY_WIRED"))
    leg("no face is missing a verdict", all(r["verdict"] in ("NO_PRODUCTION_READER", "HAS_PRODUCTION_READER") for r in d["rows"]))
    leg("evidence_cutoff looks like a date", (d["evidence_cutoff"] or "")[:2] == "20")
    leg("the census does not count its own face",
        OUT not in names and all(r["face"] != OUT for r in d["rows"]))

    bad = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print(("[ok] " if ok else "[FAIL] ") + n)
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check"])
    ap.add_argument("--prefix", default="etf_book")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd == "check":
        return check(a.prefix)
    return run(a.prefix, a.out)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
