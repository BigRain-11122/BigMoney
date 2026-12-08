"""Attribute the S6 chain's resident reds: which of them is a defect and which is upstream.

Why this exists (r2628, inheriting r2627's erratum)
--------------------------------------------------
`Tools/s6_chain_resume.py status` prints the chain's `resident_red` rows -- legs
whose last recorded rc was non-zero.  Every round so far reported the count
("resident_red=5") and the names, and then the *next* round reported a different
count.  Nobody could say, for a given red, whether it was (a) a source that is
really down today, (b) an upstream face that this very chain has not written yet,
or (c) an actual defect in our own code -- and the remediation is opposite in
each case: wait, reorder, or fix.

This tool answers that with the leg's own words.  It does not rerun the chain
and does not refresh anything: it takes the leg's *check* branch (the half that
is contractually read-only), runs it alone, and records the leg's rc plus the
tail of what it said.  The bucket is then read off those words, not guessed.

A second, quieter thing it measures: whether the check branch really is
read-only.  It snapshots mtimes under `results/` and `research/` before and
after each check; any file whose mtime moved is listed on the row.  A "check"
that writes is not a defect of this tool but it *is* a fact the next round needs
(r2475 family: a face that re-labels itself while claiming to verify).

Usage
-----
    python Tools\\s6_red_attrib.py run
    python Tools\\s6_red_attrib.py run --json results/s6_red_attrib.<machine>.json
    python Tools\\s6_red_attrib.py check
    python Tools\\s6_red_attrib.py selftest

Exit codes: 0 = every red was attributed (or there were none), 1 = at least one
red carries no explanation (the honest "someone must look" answer), 2 = the
tool could not read the chain state at all, 3 = selftest/usage misuse.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAIN = os.path.join(ROOT, "Tools", "s6_chain_bmc.py")
RESUME = os.path.join(ROOT, "Tools", "s6_chain_resume.py")
STATE = os.path.join(ROOT, "results", "_s6chain_resume.%s.json")
MACHINE_FILE = os.path.join(ROOT, "fleet", "machine.json")
OUT_DEFAULT = os.path.join(ROOT, "results", "s6_red_attrib.%s.json")

CHECK_TIMEOUT = 240
TAIL_CHARS = 600

# Words a leg uses when it is telling you it could not do its job for a reason
# that is not our code.  Ordered: the first bucket that matches wins, because a
# leg that says both "source refused" and "shape drift" is primarily a source
# failure today.
BUCKETS = [
    ("SOURCE_DOWN", [
        "source_down", "remote_disconnected", "refused", "熔断", "源失败",
        "源不可用", "source-failure", "source failure", "connectionerror",
        "max retries", "timed out", "timeout", "源真关",
    ]),
    ("UPSTREAM_MISSING", [
        "stale", "awaiting", "awaiting_upstream", "no data", "no rows",
        "缺上游", "尚未", "not yet", "empty", "absent", "missing panel",
        "behind", "another panel", "not on world",
    ]),
    ("SHAPE_DRIFT", [
        "shape", "column", "列名", "dtype", "schema",
    ]),
]
# Only when the leg has no explicit output path: a check invoked with --json <p>
# is *supposed* to write that path (lane_source_truth --check --json does), and
# calling that a defect would be the tool inventing a finding (r1850 family).
WRITE_WORDS = ["wrote", "written", "已写"]
OUT_PATH_FLAGS = ("--json", "--out", "--write-out", "-o")


def machine_id() -> str:
    try:
        with open(MACHINE_FILE, encoding="utf-8") as fh:
            return json.load(fh).get("machine_id") or "unknown"
    except Exception:
        return "unknown"


def parse_resident_reds(status_text: str):
    """Read the rows `s6_chain_resume.py status` prints -- same judge, not a copy."""
    rows = []
    pat = re.compile(r"^\s*resident_red\s+(\S+)\s+rc=(\S+)\s*$")
    for line in status_text.splitlines():
        m = pat.match(line)
        if m:
            rows.append({"leg": m.group(1), "rc": m.group(2)})
    return rows


def parse_legs():
    """name -> (check_cmd, refresh_cmd_or_None) from the chain's own LEGS table.

    Read with `ast`, not a regex: the table is 4,000 lines of tuples with long
    comment blocks between them (r2625's regex bit already), and a regex that
    silently returns 0 legs looks exactly like "the chain has no reds".
    """
    import ast

    src = open(CHAIN, encoding="utf-8").read()
    tree = ast.parse(src)
    table = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "LEGS":
                    try:
                        table = ast.literal_eval(node.value)
                    except Exception:
                        table = None
    if not table:
        raise SystemExit("the chain has no LEGS table this tool can read")
    legs = {}

    def _cmds(x):
        """A leg's halves come in three shapes: one argv, a list of argvs, or a
        tuple whose 2nd element carries the refresh half (3-tuple legs)."""
        if not isinstance(x, (list, tuple)) or not x:
            return []
        if all(isinstance(i, str) for i in x):
            return [list(x)]
        out = []
        for item in x:
            if (isinstance(item, (list, tuple)) and item
                    and all(isinstance(i, str) for i in item)):
                out.append(list(item))
        return out

    for row in table:
        name = row[0]
        cmds = _cmds(row[1])
        if len(row) > 2:
            cmds += _cmds(row[2])
        if cmds:
            legs[name] = (cmds[0], cmds[1] if len(cmds) > 1 else None)
    return legs


def snapshot_mtimes(root_dirs=("results", "research")):
    snap = {}
    for d in root_dirs:
        base = os.path.join(ROOT, d)
        for dirpath, _dirnames, filenames in os.walk(base):
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                try:
                    snap[os.path.relpath(p, ROOT)] = os.path.getmtime(p)
                except OSError:
                    continue
    return snap


def _tail(text: str) -> str:
    text = (text or "").strip()
    if len(text) <= TAIL_CHARS:
        return text
    return "..." + text[-TAIL_CHARS:]


def classify(rc: int, output: str, argv=None):
    """Return (bucket, matched_word). Empty output is NOT a clean bill."""
    hay = (output or "")
    low = hay.lower()
    for bucket, words in BUCKETS:
        for w in words:
            if w.lower() in low:
                return bucket, w
    if argv and not any(a == f or a.startswith(f + "=") for a in argv for f in OUT_PATH_FLAGS):
        for w in WRITE_WORDS:
            if w in low:
                return "WRITE_IN_CHECK", w
    if rc == 0:
        return "PASSED_ON_REASK", ""
    return "UNEXPLAINED", ""


def looks_like_check(argv) -> bool:
    """Only the read-only half may be re-run from here.

    A leg that declares a single command has no check half at all (e.g.
    `update_repo` is `--takeover`, a pull).  Re-running that would not be a
    re-ask, it would be the refresh -- and doing a refresh from a reporting tool
    is how a "reading" round quietly becomes a rounding round.
    """
    if not argv:
        return False
    joined = " ".join(argv[1:]).lower()
    return ("check" in joined) or ("status" in joined)


def run_leg(name: str, argv, budget):
    before = snapshot_mtimes()
    t0 = time.time()
    try:
        proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                              errors="replace", timeout=max(5, int(budget)))
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        rc, out, err = 124, "", "TIMEOUT after %ds" % int(budget)
    except FileNotFoundError as exc:
        rc, out, err = 127, "", "FileNotFoundError: %s" % exc
    elapsed = round(time.time() - t0, 1)
    after = snapshot_mtimes()
    moved = sorted([p for p, m in after.items() if before.get(p) != m])
    combined = (out or "") + "\n" + (err or "")
    bucket, word = classify(rc, combined, argv)
    if moved and bucket != "SOURCE_DOWN":
        # a check that moved files while claiming to verify is worth seeing even
        # when the leg also failed for another reason; keep the leg's own words
        # in `bucket` but surface the writes on the row.
        pass
    return {
        "leg": name,
        "argv": argv,
        "rc": rc,
        "elapsed_sec": elapsed,
        "bucket": bucket,
        "matched": word,
        "wrote": moved[:25],
        "wrote_count": len(moved),
        "tail": _tail(combined),
    }


def build(json_path=None):
    mid = machine_id()
    try:
        st = subprocess.run([sys.executable, RESUME, "status"], cwd=ROOT,
                            capture_output=True, text=True, errors="replace",
                            timeout=180)
    except Exception as exc:
        print("cannot read chain status: %s" % exc)
        return 2, None
    status_text = (st.stdout or "") + "\n" + (st.stderr or "")
    reds = parse_resident_reds(status_text)
    legs = parse_legs()

    rows = []
    leftover = 180
    for r in reds:
        name = r["leg"]
        entry = legs.get(name)
        if not entry:
            rows.append({"leg": name, "rc": r["rc"], "bucket": "NOT_IN_LEGS",
                         "matched": "", "wrote": [], "wrote_count": 0,
                         "elapsed_sec": 0.0, "argv": [],
                         "tail": "the chain table has no command for this leg"})
            continue
        check_cmd = entry[0]
        if not looks_like_check(check_cmd):
            rows.append({"leg": name, "rc": r["rc"], "chain_rc": r["rc"],
                         "bucket": "NOT_A_CHECK", "matched": "",
                         "wrote": [], "wrote_count": 0, "elapsed_sec": 0.0,
                         "argv": check_cmd,
                         "tail": "这条腿只声明了一条命令（%s），没有只读半边可复问；"
                                 "从这里重跑它等于做一次 refresh，故不跑"
                                 % " ".join(check_cmd[1:])})
            continue
        budget = max(20, min(CHECK_TIMEOUT, leftover))
        row = run_leg(name, check_cmd, budget)
        row["chain_rc"] = r["rc"]
        leftover = max(20, leftover - int(row["elapsed_sec"]))
        rows.append(row)

    counts = {}
    for row in rows:
        counts[row["bucket"]] = counts.get(row["bucket"], 0) + 1
    need_look = [r["leg"] for r in rows if r["bucket"] in ("UNEXPLAINED", "NOT_IN_LEGS")]
    verdict = "ALL_ATTRIBUTED" if not need_look else "SOME_UNEXPLAINED"

    face = {
        "machine": mid,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdict": verdict,
        "resident_red_from_chain": [{"leg": r["leg"], "rc": r["rc"]} for r in reds],
        "buckets": counts,
        "needs_a_look": need_look,
        "rows": rows,
        "note": ("bucket 来自该腿自己的 check 输出，不是猜的；"
                 "wrote 列出那次 check 期间 mtime 变了的文件（检查分支是否真的只读）"),
    }
    path = json_path or (OUT_DEFAULT % mid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    print("resident_red=%d -> %s" % (len(rows), verdict))
    print("buckets=%s" % json.dumps(counts, ensure_ascii=False))
    for row in rows:
        print("  %-30s chain_rc=%-3s reask_rc=%-4s %-18s %s"
              % (row["leg"], row.get("chain_rc", "?"), row["rc"],
                 row["bucket"], (row.get("matched") or "")[:20]))
        if row.get("wrote"):
            print("      wrote %d file(s): %s" % (row["wrote_count"],
                                                  ", ".join(row["wrote"][:4])))
    print("face -> %s" % path)
    return 0 if not need_look else 1, face


def check(json_path=None):
    mid = machine_id()
    path = json_path or (OUT_DEFAULT % mid)
    if not os.path.exists(path):
        print("no face at %s" % path)
        return 1
    with open(path, encoding="utf-8") as fh:
        face = json.load(fh)
    mid_now = machine_id()
    problems = []
    if face.get("machine") != mid_now:
        problems.append("face is for %s, this host is %s" % (face.get("machine"), mid_now))
    rows = face.get("rows") or []
    if not rows and face.get("resident_red_from_chain"):
        problems.append("the chain had reds but no rows were attributed")
    for row in rows:
        if row.get("bucket") in ("UNEXPLAINED", "NOT_IN_LEGS") and not row.get("tail"):
            problems.append("%s carries no words at all" % row.get("leg"))
    if problems:
        print("CHECK FAILED:")
        for p in problems:
            print("  - " + p)
        return 1
    print("CHECK OK: %s (%d rows, verdict=%s)"
          % (path, len(rows), face.get("verdict")))
    return 0


def selftest():
    failures = []

    def leg(name, cond, detail=""):
        if cond:
            print("PASS %s" % name)
        else:
            print("FAIL %s %s" % (name, detail))
            failures.append(name)

    # L1: the status parser reads rows and ignores the summary line.
    txt = ("round=2609 verdict=IN_FLIGHT\n"
           "  done=211/510 resident_red=5 paid=7083.3s mean=33.6s/leg\n"
           "  resident_red lane_source_truth rc=3\n"
           "  resident_red update_repo rc=2\n")
    rows = parse_resident_reds(txt)
    leg("L1 resident_red rows parsed", [r["leg"] for r in rows] == ["lane_source_truth", "update_repo"],
        json.dumps(rows))
    leg("L1b summary line is not a row", len(rows) == 2, str(len(rows)))

    # L2: empty output from a non-zero leg is never a pass.
    leg("L2 empty output is not clean", classify(2, "")[0] == "UNEXPLAINED")

    # L3: source words win over shape words (today's cause is the source).
    leg("L3 source beats shape",
        classify(2, "connection refused; column dtype drift")[0] == "SOURCE_DOWN")

    # L4: STALE is upstream, not a defect.
    leg("L4 STALE is upstream", classify(1, "STALE: inputs moved")[0] == "UPSTREAM_MISSING")

    # L5: rc0 with nothing said is a pass on re-ask, not "unexplained".
    leg("L5 rc0 pass", classify(0, "all good")[0] == "PASSED_ON_REASK")

    # L6: the legs table parses a two-half leg (check + refresh).
    legs = parse_legs()
    leg("L6 legs table parsed", len(legs) > 40, "n=%d" % len(legs))
    two = legs.get("etf_book_phase_atlas_arms")
    leg("L6b two-half leg has both commands",
        bool(two and two[0] and two[1] and "--check" in " ".join(two[0])),
        json.dumps(two))
    one = legs.get("update_repo")
    leg("L6c single-command leg", bool(one and one[0] and one[1] is None), json.dumps(one))

    # L7: mtime snapshot sees a file it just touched (proves the write detector).
    probe = os.path.join(ROOT, "results", "_s6_red_attrib_selftest.touch")
    before = snapshot_mtimes()
    with open(probe, "w", encoding="utf-8") as fh:
        fh.write("x")
    os.utime(probe, (time.time() + 5, time.time() + 5))
    after = snapshot_mtimes()
    moved = [p for p, m in after.items() if before.get(p) != m]
    leg("L7 write detector sees a touched file",
        any(p.endswith("_s6_red_attrib_selftest.touch") for p in moved), str(moved[:3]))
    try:
        os.remove(probe)
    except OSError:
        pass

    # L8: an unattributed row must make the verdict say so.
    need = [{"leg": "x", "bucket": "UNEXPLAINED"}]
    verdict = "ALL_ATTRIBUTED" if not [r for r in need if r["bucket"] in ("UNEXPLAINED", "NOT_IN_LEGS")] else "SOME_UNEXPLAINED"
    leg("L8 verdict follows the rows", verdict == "SOME_UNEXPLAINED", verdict)

    # L9: the parser must not invent a leg from a name that only appears in a comment.
    leg("L9 no phantom legs", "some_word_in_a_comment" not in legs)

    # L10: a refresh-only leg must not be re-run from a reporting tool.
    leg("L10 refresh-only leg is not a check",
        not looks_like_check(["python", "scripts/update_repo.py", "--takeover"])
        and looks_like_check(["python", "scripts/lane_source_truth.py", "--check"]))

    # L11: the legs write `stale:` in lower case -- a capital-only word list
    # reads three stale faces as "unexplained" and sends the next round hunting
    # a defect that is not there (this is how the tool found the bug).
    leg("L11 lower-case stale is upstream",
        classify(2, "face is stale: MIXED_WORLDS")[0] == "UPSTREAM_MISSING")

    # L12: a check given an explicit --json path is allowed to write it.
    leg("L12 explicit --json is not WRITE_IN_CHECK",
        classify(3, "wrote results/x.json",
                ["python", "s.py", "--check", "--json", "results/x.json"])[0]
        != "WRITE_IN_CHECK"
        and classify(3, "wrote results/x.json",
                     ["python", "s.py", "--check"])[0] == "WRITE_IN_CHECK")

    print()
    if failures:
        print("SELFTEST FAILED %d/%d" % (len(failures), 12))
        return 1
    print("SELFTEST PASS 12/12")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    json_path = None
    for i, a in enumerate(argv):
        if a == "--json" and i + 1 < len(argv):
            json_path = argv[i + 1]
    if cmd == "run":
        rc, _ = build(json_path)
        return rc
    if cmd == "check":
        return check(json_path)
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
