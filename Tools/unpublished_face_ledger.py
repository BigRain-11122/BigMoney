"""Unpublished-face ledger: which faces are already re-derived on disk but
still not on origin/main, and are any of them real content rather than a
re-generation timestamp?

r2243 bm-c.  Sibling of Tools/stale_face_drivers.py, which answers "how old is
the byte on disk vs the stale line".  That question is about age.  This one is
about **address**: a face can be brand new on disk and still invisible to the
CEO because it was never committed.  The two failures look identical from the
reader's side (the page shows yesterday) but have opposite fixes, and a round
that only ever measures age will keep "publishing" by running the writer again.

What it measures, per dirty path:
  * add/del churn from `git diff --numstat -z` (against HEAD, i.e. origin/main
    when the tree is level -- head_equals_origin is printed, not assumed)
  * class:  TIMESTAMP_ONLY  every changed line carries only a volatile field
                            (generated/ts/asof/last_seen/...), so the byte moved
                            but no published number did
            NEW_DATA        under data/, pure append (del == 0, add > 0)
            NEW_FILE        untracked (`??`)
            REAL_CONTENT    anything else -- a published number changed
  * domain: the top directory, so the summary groups by owning area

And once at the top, the gate that a round actually needs: is this session
allowed to publish at all?  Consumed from results/_repo_write_contention.json
(r1852: the producer already judged; a reader must not re-judge it).

Usage
    python Tools/unpublished_face_ledger.py             # write json, print summary
    python Tools/unpublished_face_ledger.py --json      # print the face to stdout
    python Tools/unpublished_face_ledger.py --check     # rc3 if the json on disk
                                                        # no longer matches a fresh measure
    python Tools/unpublished_face_ledger.py --selftest  # offline legs, no tree write

Exit: 0 ok, 2 mechanism failure (git unreadable), 3 --check drift.
"""
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "results", "unpublished_face_ledger.json")
CONTENTION = os.path.join(ROOT, "results", "_repo_write_contention.json")

# Fields whose value is expected to move on every re-derive.  A changed line
# must carry one of these *and nothing else* to be called TIMESTAMP_ONLY --
# "nothing else" is what keeps a real number from hiding behind a timestamp.
VOLATILE = re.compile(
    r"(generated|generated_at|elapsed_sec|\"ts\"|\"asof\"|asoff|clock_read|"
    r"last_seen|heartbeat_epoch|ran_at|timestamp|_mtime|probe_at)",
    re.I,
)

SMALL_CHURN = 4  # only files at or below this get read line-by-line

_VOL_WORDS = (r"(?:generated|generated_at|elapsed_sec|ts|asof|asoff|clock_read|"
              r"last_seen|heartbeat_epoch|ran_at|timestamp|_mtime|probe_at)")
# a JSON "key": value pair whose key names a volatile field
VOL_PAIR = re.compile(r'"[^"]*%s[^"]*"\s*:\s*(?:"[^"]*"|[-+]?\d[\d.eE+-]*|null|true|false)'
                      % _VOL_WORDS, re.I)
VOL_KEY = re.compile(r'^[A-Za-z0-9_.\[\]-]*%s[A-Za-z0-9_.\[\]-]*$' % _VOL_WORDS, re.I)


def volatile_only_lines(lines):
    """True only when EVERY changed line carries volatile fields and nothing else.

    Two shapes are handled: a whole JSON object (parse it and ask whether every
    key is volatile -- a key like `nav` next to `generated` makes it real), and a
    bare `"key": value` fragment (strip the volatile pairs and see what is left).
    Anything unrecognised is real content: a wrong REAL_CONTENT costs one review,
    a wrong TIMESTAMP_ONLY hides a moved number.
    """
    for line in lines:
        s = line.strip().rstrip(",")
        if not s:
            continue
        # whole-object shape
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
            except Exception:
                obj = None
            if isinstance(obj, dict):
                if obj and all(VOL_KEY.match(str(k)) for k in obj):
                    continue
                return False
        # fragment shape: drop the volatile pairs, then demand only punctuation
        rest = VOL_PAIR.sub("", s)
        if re.search(r"[A-Za-z0-9\u4e00-\u9fff]", rest):
            return False
    return True


def _git(*args, text=True):
    p = subprocess.run(
        ["git"] + list(args),
        cwd=ROOT,
        capture_output=True,
        text=text,
        encoding="utf-8" if text else None,
        errors="replace" if text else None,
    )
    return p.returncode, (p.stdout or "")


def machine_id():
    try:
        with io.open(os.path.join(ROOT, "fleet", "machine.json"), encoding="utf-8") as fh:
            return json.load(fh).get("machine_id") or "unknown"
    except Exception:
        return "unknown"


def classify(path, add, dele, changed_lines=None):
    """Pure classifier -- the whole judgement lives here so selftest can drive it."""
    if path.startswith("data/") and dele == 0 and add > 0:
        return "NEW_DATA"
    churn = add + dele
    if churn <= SMALL_CHURN and changed_lines:
        if volatile_only_lines(changed_lines):
            return "TIMESTAMP_ONLY"
    return "REAL_CONTENT"


def changed_lines_for(path):
    """Return the +/- payload lines for one path, or None if we can't read them."""
    rc, out = _git("diff", "-U0", "--no-color", "--", path)
    if rc != 0:
        return None
    lines = []
    for line in out.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+") or line.startswith("-"):
            lines.append(line[1:])
    return lines


def domain_of(path):
    return path.split("/")[0] if "/" in path else "(root)"


CEO_PREFIXES = (
    "docs/live_usage/", "docs/daily_report/", "results/paper_",
    "results/daily_scorecard.json", "results/bench_", "results/strategy_scorecard.json",
)


def is_ceo_facing(path):
    """The subset a reader actually opens: if one of these is unpublished the
    page shows an older bar, whatever the math on disk says."""
    p = path.replace("\\", "/")
    return any(p.startswith(pref) for pref in CEO_PREFIXES)


def read_contention_gate():
    """Consume the contention verdict; a reader must not re-judge it (r1852)."""
    for cand in (CONTENTION, os.path.join(ROOT, "results", "_repo_write_contention.%s.json" % machine_id())):
        if os.path.exists(cand):
            try:
                with io.open(cand, encoding="utf-8") as fh:
                    d = json.load(fh)
                verdict = str(d.get("verdict") or d.get("status") or "").upper()
                if not verdict:
                    # some writers only expose a boolean/rc
                    verdict = "CONTENTION" if d.get("contention") else "CLEAN"
                return {
                    "verdict": verdict,
                    "publish_allowed": verdict == "CLEAN",
                    "evidence": os.path.relpath(cand, ROOT).replace("\\", "/"),
                }
            except Exception:
                continue
    return {"verdict": "UNKNOWN", "publish_allowed": False,
            "evidence": "results/_repo_write_contention*.json (none readable)"}


def _self_paths():
    """This face must not count itself: its own script and its own output move
    every run, and a ledger that reports itself as unpublished content is a
    loop (r2243)."""
    me = os.path.relpath(os.path.abspath(__file__), ROOT).replace("\\", "/")
    out = os.path.relpath(OUT, ROOT).replace("\\", "/")
    return {me, out}


def measure():
    rc, head = _git("rev-parse", "HEAD")
    if rc != 0:
        raise RuntimeError("git rev-parse HEAD failed")
    head = head.strip()
    _, origin = _git("rev-parse", "origin/main")
    origin = origin.strip()
    rc, raw = _git("diff", "--numstat", "-z")
    if rc != 0:
        raise RuntimeError("git diff --numstat failed")

    skip = _self_paths()
    faces = []
    # -z numstat: records are "add\tdel\tpath" separated by NUL
    records = [r for r in raw.split("\0") if r.strip()]
    for rec in records:
        parts = rec.split("\t")
        if len(parts) < 3:
            continue
        a, d, path = parts[0], parts[1], parts[2]
        if path.replace("\\", "/") in skip:
            continue
        try:
            add = 0 if a == "-" else int(a)
            dele = 0 if d == "-" else int(d)
        except ValueError:
            add = dele = 0
        lines = changed_lines_for(path) if (add + dele) <= SMALL_CHURN else None
        faces.append({
            "path": path,
            "add": add,
            "del": dele,
            "class": classify(path, add, dele, lines),
            "domain": domain_of(path),
            "ceo_facing": is_ceo_facing(path),
        })

    rc, status = _git("status", "--porcelain")
    untracked = []
    for line in status.splitlines():
        if line.startswith("??"):
            p = line[3:].strip().strip('"').replace("\\\\", "/")
            if p in skip:
                continue
            untracked.append(p)
            faces.append({
                "path": p,
                "add": None,
                "del": None,
                "class": "NEW_FILE",
                "domain": domain_of(p),
                "ceo_facing": is_ceo_facing(p),
            })

    counts = {}
    for f in faces:
        counts[f["class"]] = counts.get(f["class"], 0) + 1
    domains = {}
    for f in faces:
        if f["class"] in ("REAL_CONTENT", "NEW_DATA"):
            domains[f["domain"]] = domains.get(f["domain"], 0) + 1

    real = counts.get("REAL_CONTENT", 0) + counts.get("NEW_DATA", 0)
    ceo_ready = sorted(f["path"] for f in faces
                       if f.get("ceo_facing") and f["class"] in ("REAL_CONTENT", "NEW_DATA"))
    gate = read_contention_gate()
    if real == 0:
        verdict = "TREE_HOLDS_NOTHING_NEW"
        nxt = "nothing to publish; a round can spend its time on new work"
    elif not gate["publish_allowed"]:
        verdict = "REAL_CONTENT_UNPUBLISHED_HOLD"
        nxt = ("%d real face(s) ready (%d read by a CEO page) but publish window "
               "closed (%s); re-measure before publishing, do not run writers again"
               % (real, len(ceo_ready), gate["verdict"]))
    else:
        verdict = "REAL_CONTENT_UNPUBLISHED_PUBLISHABLE"
        nxt = ("publish window open: review the %d REAL_CONTENT face(s), %d of them "
               "read by a CEO page, then commit+push" % (real, len(ceo_ready)))

    return {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "machine": machine_id(),
        "head": head,
        "head_equals_origin": bool(origin) and head == origin,
        "tree_dirty_items": len(faces),
        "counts": counts,
        "real_by_domain": domains,
        "ceo_facing_ready": ceo_ready,
        "publish_window": gate,
        "faces": sorted(faces, key=lambda f: (f["class"], f["path"])),
        "verdict": verdict,
        "next_action": nxt,
    }


def selftest():
    legs = []

    def leg(name, ok, detail=""):
        legs.append({"leg": name, "ok": bool(ok), "detail": detail})

    # 1 pure timestamp drift -> TIMESTAMP_ONLY
    leg("volatile-only small churn is TIMESTAMP_ONLY",
        classify("results/x.json", 1, 1,
                 ['  "generated": "2026-11-29T04:00:00+08:00"',
                  '  "generated": "2026-11-29T04:10:00+08:00"']) == "TIMESTAMP_ONLY")
    # 2 a real number hiding in a small churn is NOT timestamp drift
    leg("real number in small churn is REAL_CONTENT",
        classify("results/x.json", 1, 1,
                 ['  "sharpe": 1.132', '  "sharpe": 1.090']) == "REAL_CONTENT")
    # 3 data append -> NEW_DATA regardless of churn
    leg("data append is NEW_DATA", classify("data/minute_feed/510300.csv", 238, 0) == "NEW_DATA")
    # 4 data with deletions is not a pure append
    leg("data rewrite with deletions is not NEW_DATA",
        classify("data/minute_feed/510300.csv", 10, 3) == "REAL_CONTENT")
    # 5 line carrying both a timestamp and a number is not pure drift
    leg("timestamp+number on same line is REAL_CONTENT",
        classify("results/x.json", 1, 1,
                 ['{"generated": "...", "nav": 1.01}']) == "REAL_CONTENT")
    # 6 empty tree -> nothing new
    leg("empty changed-lines list cannot be drift",
        classify("results/x.json", 1, 1, []) == "REAL_CONTENT")
    # 7 the pages a reader opens are named as such, other results are not
    leg("CEO pages are flagged",
        is_ceo_facing("docs/live_usage/LIVE-2026-11-28.md")
        and is_ceo_facing("results/bench_bond_curve.json")
        and not is_ceo_facing("results/_scratch.json"))
    # 8 backslash paths from git still classify
    leg("windows path separators tolerated",
        is_ceo_facing("docs\\daily_report\\REPORT-2026-11-28.md"))

    ok = all(l["ok"] for l in legs)
    print(json.dumps({"selftest": "%d/%d" % (sum(1 for l in legs if l["ok"]), len(legs)),
                      "ok": ok, "legs": legs}, ensure_ascii=False, indent=1))
    return 0 if ok else 2


def main(argv):
    if "--selftest" in argv:
        return selftest()
    try:
        face = measure()
    except Exception as exc:
        print("MECHANISM FAILURE: %s" % exc)
        return 2
    blob = json.dumps(face, ensure_ascii=False, indent=1, sort_keys=True)

    if "--json" in argv:
        print(blob)
        return 0

    if "--check" in argv:
        if not os.path.exists(OUT):
            print("STALE FACE_MISSING %s" % os.path.relpath(OUT, ROOT))
            return 3
        try:
            with io.open(OUT, encoding="utf-8") as fh:
                old = json.load(fh)
        except Exception:
            print("STALE FACE_UNREADABLE %s" % os.path.relpath(OUT, ROOT))
            return 3
        # generated always moves; compare the load-bearing fields only
        keys = ("head", "head_equals_origin", "tree_dirty_items", "counts",
                "real_by_domain", "ceo_facing_ready", "verdict")
        diff = [k for k in keys if old.get(k) != face.get(k)]
        if diff:
            print("STALE FACE_BEHIND_TREE fields=%s (tree now %d items, %s)"
                  % (",".join(diff), face["tree_dirty_items"], face["verdict"]))
            return 3
        print("OK unpublished-face ledger matches a fresh measure (%d items, %s)"
              % (face["tree_dirty_items"], face["verdict"]))
        return 0

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(blob + "\n")

    print("UNPUBLISHED-FACE LEDGER  machine=%s head=%s (==origin:%s)"
          % (face["machine"], face["head"][:10], face["head_equals_origin"]))
    print("  tree_dirty_items=%d  counts=%s"
          % (face["tree_dirty_items"], json.dumps(face["counts"], sort_keys=True)))
    print("  publish_window=%s allowed=%s (%s)"
          % (face["publish_window"]["verdict"], face["publish_window"]["publish_allowed"],
             face["publish_window"]["evidence"]))
    if face["real_by_domain"]:
        print("  real faces by domain: %s"
              % json.dumps(face["real_by_domain"], sort_keys=True))
    ceo = face.get("ceo_facing_ready") or []
    if ceo:
        print("  CEO-facing pages that would show an older bar: %d" % len(ceo))
        for p in ceo[:8]:
            print("    - %s" % p)
        if len(ceo) > 8:
            print("    (+%d more)" % (len(ceo) - 8))
    print("  VERDICT %s" % face["verdict"])
    print("  NEXT    %s" % face["next_action"])
    print("  -> %s" % os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
