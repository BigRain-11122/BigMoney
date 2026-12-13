"""Block board: does every block of the quant line have a fresh, checkable artefact?

The point
---------
A line "running" is not the same as its blocks working. This board reads
research/QUANT-BLOCKS.json (one row per block: seat, skills, input, artefact,
cadence, probe, what to do when red) and answers, per block, three questions
with machine evidence:

  1. does the artefact exist?
  2. is it fresher than the block's cadence?
  3. where the block declares a predicate (a verdict field, a set of keys), does
     the content actually satisfy it?

A block that fails any of the three is RED, and every RED row already carries
the seat that owns it and the action that closes it -- so the board is a work
queue, not a status wall. `--fix-safe` executes only the fixes marked in the
registry as deterministic and local (re-running a face, regenerating a lane
board); anything that needs a decision is left for a person.

Exit code: 0 = no red, 1 = at least one red (so a scheduled tick can act on it).
"""
import argparse
import fnmatch
import glob
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import silent_run  # noqa: E402  (no console window from any child process)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REG = os.path.join(ROOT, "research", "QUANT-BLOCKS.json")
OUT_JSON = os.path.join(ROOT, "results", "quant_block_board.json")
OUT_MD = os.path.join(ROOT, "research", "QUANT-BLOCK-BOARD.md")
TZ = timezone(timedelta(hours=8))


def now():
    return datetime.now(TZ)


def age_h(path):
    if not os.path.exists(path):
        return None
    return (time.time() - os.path.getmtime(path)) / 3600.0


def p(path):
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def probe_dir_fresh(spec):
    d = p(spec["dir"])
    pat = spec.get("pattern", "*")
    min_count = int(spec.get("min_count", 1))
    max_age = float(spec["max_age_h"])
    if not os.path.isdir(d):
        return False, f"dir missing: {spec['dir']}"
    files = [f for f in os.listdir(d) if fnmatch.fnmatch(f, pat)]
    if len(files) < min_count:
        return False, f"only {len(files)} files matching {pat} < {min_count} in {spec['dir']}"
    newest = max(os.path.getmtime(os.path.join(d, f)) for f in files)
    age = (time.time() - newest) / 3600.0
    if age > max_age:
        return False, f"newest write {age:.1f}h ago > {max_age}h"
    return True, f"{len(files)} files, newest {age:.1f}h"


def last_bar_date(path):
    """First column of the last non-empty line, if it looks like a date."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 600))
            lines = f.read().decode("utf-8", "ignore").strip().splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        head = line.split(",")[0].strip()
        if len(head) >= 8 and head[:4].isdigit() and "-" in head:
            return head[:10]
    return None


def expected_last_weekday():
    d = now().date()
    while d.weekday() >= 5:          # Sat/Sun -> Friday
        d -= timedelta(days=1)
    return d


def probe_dir_bar_fresh(spec):
    """Freshness measured on the BAR DATE, not the file write time.

    A daily lane written on Saturday for Friday's bar is healthy on Sunday; a
    file-write probe calls it 40h stale and cries wolf. The bar date is taken as
    the MODE over a sample of files: one quarantined symbol with an old tail must
    not turn a 99.8%-covered lane red (that happened on the first run).
    """
    d = p(spec["dir"])
    pat = spec.get("pattern", "*.csv")
    min_count = int(spec.get("min_count", 1))
    if not os.path.isdir(d):
        return False, f"dir missing: {spec['dir']}"
    files = sorted(f for f in os.listdir(d) if fnmatch.fnmatch(f, pat))
    if len(files) < min_count:
        return False, f"only {len(files)} files < {min_count}"
    files.sort(key=lambda f: os.path.getmtime(os.path.join(d, f)), reverse=True)
    sample = files[:3]                       # newest writes always sampled
    step = max(1, len(files) // 300)
    sample += files[::step][:300]
    counts = {}
    for f in sample:
        b = last_bar_date(os.path.join(d, f))
        if b:
            counts[b] = counts.get(b, 0) + 1
    if not counts:
        return False, "cannot read a bar date"
    newest_mode = max(counts, key=lambda k: (counts[k], k))
    exp = expected_last_weekday()
    bar_day = datetime.strptime(newest_mode, "%Y-%m-%d").date()
    lag = (exp - bar_day).days
    allow = int(spec.get("holiday_allow_days", 4))
    share = counts[newest_mode] / max(sum(counts.values()), 1)
    if lag > allow:
        return False, f"modal bar {newest_mode} is {lag}d behind last weekday {exp} ({share:.0%} of sample)"
    return True, f"modal bar {newest_mode} ({share:.0%} of {len(counts)} sampled dates)"


def probe_file_fresh(spec):
    f = p(spec["path"])
    a = age_h(f)
    if a is None:
        return False, f"missing: {spec['path']}"
    if a > float(spec["max_age_h"]):
        return False, f"{a:.1f}h old > {spec['max_age_h']}h"
    return True, f"{a:.1f}h old"


def probe_json_keys(spec):
    f = p(spec["path"])
    a = age_h(f)
    if a is None:
        return False, f"missing: {spec['path']}"
    try:
        d = json.load(open(f, encoding="utf-8"))
    except Exception as e:
        return False, f"unreadable: {e}"
    missing = [k for k in spec["keys"] if k not in d]
    if missing:
        return False, f"missing keys {missing}"
    if "max_age_h" in spec and a > float(spec["max_age_h"]):
        return False, f"{a:.1f}h old > {spec['max_age_h']}h"
    return True, f"keys ok, {a:.1f}h old"


def probe_json_predicate(spec):
    f = p(spec["path"])
    a = age_h(f)
    if a is None:
        return False, f"missing: {spec['path']}"
    try:
        d = json.load(open(f, encoding="utf-8"))
    except Exception as e:
        return False, f"unreadable: {e}"
    got = d.get(spec["field"])
    if got != spec["expect"]:
        return False, f"{spec['field']}={got} != {spec['expect']}"
    if "max_age_h" in spec and a > float(spec["max_age_h"]):
        return False, f"{a:.1f}h old > {spec['max_age_h']}h"
    return True, f"{spec['field']}={got}, {a:.1f}h old"


def _git_tracked(paths):
    """Repo-relative paths git knows about, or None when git cannot answer.

    A face that exists on this disk because this machine wrote it is not published:
    a fresh clone reads nothing there, so a cell's evidence can look green here and
    be absent everywhere else (r1783 family). None means "do not judge", not "clean".
    """
    if not paths:
        return set()
    try:
        r = silent_run.run(["git", "ls-files", "--"] + list(paths), cwd=ROOT, timeout=60)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return set(x for x in r.stdout.split("\n") if x.strip())


def _selftest_git_reach():
    """The git leg must answer true for a tracked file and false for a missing one."""
    got = _git_tracked(["scripts/block_board.py", "no/such/face-for-selftest.json"])
    if got is None:
        return [], "SKIP (git not reachable here)"
    fails = []
    if "scripts/block_board.py" not in got:
        fails.append("git reach: scripts/block_board.py reported untracked")
    if "no/such/face-for-selftest.json" in got:
        fails.append("git reach: a nonexistent path reported as tracked")
    return fails, "git reach 2/2"


def _selftest_ingest_probe():
    """A fresh file mtime must not launder a silent peer (r2310).

    Every leg is a shape this probe has actually been fooled by or could be: a
    legit handover must still pass, and each false-green route must be red.
    """
    import tempfile

    fails = []
    legs = []

    def leg(name, ok, note=""):
        legs.append(name)
        if not ok:
            fails.append("%s%s" % (name, (" -- " + note) if note else ""))

    def face(their_machine, their_gen, verdict="COMPLETE", behind="482", unexplained=None):
        return {"theirs": {"machine": their_machine, "generated": their_gen},
                "ours": {"machine": "FLUXGROUP", "generated": now().isoformat()},
                "verdict": verdict,
                "repo": {"missing_here_count": 0, "missing_here": [],
                         "content_differs_count": 0, "content_differs": [],
                         "unverified_count": 0, "only_here_count": 0},
                "attribution": {"unexplained": unexplained or []},
                "their_git": {"behind_origin": behind}}

    tmp = tempfile.mkdtemp(prefix="blockboard_ingest_")
    q = os.path.join(tmp, "DIFF-PEER-20261130.json")

    def write(d):
        with open(q, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.utime(q, None)          # file mtime is fresh in every leg below
        return {"path": q, "max_age_h": 168, "max_peer_age_h": 48}

    ok, why = probe_ingest_diff(write(face("PEER", now().isoformat())))
    leg("I1 fresh peer statement -> green", ok, why)

    ok, why = probe_ingest_diff(write(face("PEER", (now() - timedelta(hours=138)).isoformat())))
    leg("I2 fresh file mtime + 138h-old peer stamp -> red naming the peer",
        (not ok) and ("138" in why) and ("not spoken" in why), why)

    ok, why = probe_ingest_diff(write(face("FLUXGROUP", now().isoformat())))
    leg("I3 same machine -> red self-diff", (not ok) and ("self-diff" in why), why)

    ok, why = probe_ingest_diff(write(face("PEER", now().isoformat(), unexplained=["a.py"])))
    leg("I4 COMPLETE + unexplained rows -> red", (not ok) and ("unexplained" in why), why)

    ok, why = probe_ingest_diff(write(face("PEER", now().isoformat(), verdict="GAPS_FOUND")))
    leg("I5 GAPS_FOUND -> red", (not ok) and ("GAPS" in why), why)

    ok, why = probe_ingest_diff(write(face("PEER", "not-a-date")))
    leg("I6 unreadable peer stamp -> red", (not ok) and ("stamp" in why), why)

    legacy = os.path.join(tmp, "DIFF-latest.json")
    with open(legacy, "w", encoding="utf-8") as f:
        json.dump(face("FLUXGROUP", now().isoformat()), f)
    os.utime(legacy, (time.time() + 60, time.time() + 60))   # newest file on disk
    write(face("PEER", now().isoformat()))
    ok, why = probe_ingest_diff({"path_glob": os.path.join(tmp, "DIFF-*.json"),
                                 "max_age_h": 168, "max_peer_age_h": 48})
    leg("I7 the newer legacy self-diff face is never chosen over a peer diff", ok, why)

    empty = tempfile.mkdtemp(prefix="blockboard_ingest_empty_")
    ok, why = probe_ingest_diff({"path_glob": os.path.join(empty, "DIFF-*.json"),
                                 "max_age_h": 168, "max_peer_age_h": 48})
    leg("I8 no cross-machine face -> red (absence is not a pass)",
        (not ok) and ("no cross-machine diff" in why), why)

    return fails, len(legs)


def cost_stamp_problem(d):
    """Return a reason string when a result face cannot say what its cost was, else None.

    Two shapes count as a printed cost rate:

      * legacy flat keys -- cost_bp_side / cost_bp_side_leg / cost_bp (per-side bp), or
      * a structured `cost` block whose `basis` names the unit and whose quantity for that
        unit is present.

    The structured form exists because a repo leg pays commission per lend on notional,
    which has no honest per-side bp: before it was allowed, the only options were to
    invent a bp number or to stay red. Either way the face must carry a quantity, so a
    block that names a basis but prints no number is still a miss.
    """
    crit = d.get("criteria") or {}
    legacy = [k for k in ("cost_bp_side", "cost_bp_side_leg", "cost_bp")
              if k in crit or k in d]
    blk = d.get("cost")
    if not isinstance(blk, dict):
        if legacy:
            return None
        return "no cost rate printed"
    basis = str(blk.get("basis") or "").strip()
    if not basis:
        return "cost block without a basis"
    if basis == "per_side_bp":
        qty = blk.get("side_bp")
        if isinstance(qty, (int, float)) and not isinstance(qty, bool):
            return None
        return "cost basis per_side_bp without a numeric side_bp"
    if basis == "per_trade_fee_of_notional":
        qty = blk.get("per_trade_bps_by_tenor") or blk.get("per_trade_bps")
        if isinstance(qty, dict) and any(isinstance(v, (int, float)) for v in qty.values()):
            return None
        if isinstance(qty, (int, float)) and not isinstance(qty, bool):
            return None
        return "cost basis per_trade_fee_of_notional without a numeric per-trade bps"
    # an unknown basis is only acceptable when the legacy flat keys are there too
    return None if legacy else "unknown cost basis %r" % basis


def probe_cells_cost(spec):
    """Every finished strategy cell's result must print the cost rate it used.

    Monitoring cells (revalidation) and reuse pointers are not strategy runs and
    are skipped.
    """
    q = json.load(open(p(spec["path"]), encoding="utf-8"))
    missing = []
    faces = []
    for c in q.get("cells", []):
        if c.get("status") != "done" or not c.get("result"):
            continue
        if c.get("revalidate") is False or c.get("monitor"):
            continue
        if str(c.get("id", "")).startswith(("revalidate", "idx_fut_basis_reuse",
                                            "cb_dual_low_reuse", "astock_resid_industry_reuse")):
            continue
        rp = p(c["result"])
        faces.append((c["id"], c["result"], rp))
    tracked = _git_tracked([rel for _, rel, _ in faces])
    for cid, rel, rp in faces:
        if not os.path.exists(rp):
            # a done cell whose face is gone is not "nothing to check" -- it is the hole
            # that lets a fresh clone read green (r1783 family).
            missing.append(cid + ": face missing")
            continue
        if tracked is not None and rel.replace(os.sep, "/") not in tracked:
            # the face is readable here only because this machine wrote it; git would
            # hand a fresh clone nothing, so the cell's evidence is not published.
            missing.append(cid + ": face in worktree but not in git")
            continue
        try:
            d = json.load(open(rp, encoding="utf-8"))
        except Exception:
            missing.append(cid + ":unreadable")
            continue
        why = cost_stamp_problem(d)
        if why:
            missing.append(cid + " (" + why + ")" if why != "no cost rate printed" else cid)
    if missing:
        return False, "no cost rate printed: " + ", ".join(missing)
    return True, "every finished strategy cell prints its cost rate"


def _selftest_cost_stamp():
    """Behaviour legs: the guard must go green on a real stamp and red on an empty one."""
    ok = [
        {"criteria": {"cost_bp_side": 10.0}},
        {"cost": {"basis": "per_side_bp", "side_bp": 10.0}},
        {"cost": {"basis": "per_trade_fee_of_notional",
                  "per_trade_bps_by_tenor": {"1": 0.1}}},
        {"cost": {"basis": "per_trade_fee_of_notional", "per_trade_bps": 0.1}},
    ]
    bad = [
        {},
        {"cost": {}},
        {"cost": {"basis": "per_side_bp"}},
        {"cost": {"basis": "per_side_bp", "side_bp": None}},
        {"cost": {"basis": "per_trade_fee_of_notional"}},
        {"cost": {"basis": "per_trade_fee_of_notional", "per_trade_bps_by_tenor": {}}},
        {"cost": {"basis": "made_up_unit"}},
    ]
    fails = []
    for i, d in enumerate(ok):
        if cost_stamp_problem(d) is not None:
            fails.append("ok[%d] judged %r" % (i, cost_stamp_problem(d)))
    for i, d in enumerate(bad):
        if cost_stamp_problem(d) is None:
            fails.append("bad[%d] passed" % i)
    return fails


def probe_self_board(spec):
    f = p(spec["path"])
    a = age_h(f)
    if a is None:
        return False, "board has never been written"
    if a > float(spec["max_age_h"]):
        return False, f"board {a:.1f}h old"
    return True, f"board {a:.1f}h old"


def probe_no_raw_subprocess(spec):
    """Any automation that calls subprocess directly can flash a console window.

    Measured on this box: pythonw plus a plain subprocess call to a console
    program shows one visible console window; the same call through silent_run
    shows zero. A future script that forgets the flag is what this catches.
    """
    import re
    pat = re.compile(r"(?<!silent_run\.)subprocess\.(run|Popen)\s*\(")
    offenders = []
    for f in spec.get("files", []):
        path = p(f)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for i, line in enumerate(fh, 1):
                if pat.search(line) and not line.lstrip().startswith("#"):
                    offenders.append(f"{f}:{i}")
    if offenders:
        return False, "raw subprocess call(s): " + ", ".join(offenders[:8])
    return True, f"{len(spec.get('files', []))} automation script(s) clean"


def _newest_handover(pat):
    """Newest cross-machine diff face, or None.

    The legacy writer publishes ``DIFF-latest.*``, and on 2026-11-24 that face
    held a machine compared with itself.  A handover probe therefore reads the
    cross-machine faces (``DIFF-<machine>-<date>.json``) and picks the newest.
    """
    cands = [q for q in glob.glob(p(pat))
             if "latest" not in os.path.basename(q).lower()
             and q.lower().endswith(".json")]
    return max(cands, key=os.path.getmtime) if cands else None


def _parse_stamp(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None
    return d if d.tzinfo else d.replace(tzinfo=TZ)


def probe_ingest_diff(spec):
    """A handover is only verified when a DIFFERENT machine's own statement is recent.

    Two false greens were caught here before this rule was written:
    1. 2026-11-24 -- the face held FLUXGROUP vs FLUXGROUP; a machine cannot
       disagree with itself, so "COMPLETE / 0 missing" proved nothing.
    2. 2026-11-30 -- re-diffing today against the peer's six-day-old inventory
       produces a face with a FRESH file mtime and verdict COMPLETE (every
       difference is attributed to the 482-commit gap), so a file-age test alone
       would call a silent peer a verified handover.  Freshness has to be asked
       of the peer's own statement, not of when we last recomputed.
    """
    path = _newest_handover(spec["path_glob"]) if spec.get("path_glob") else p(spec["path"])
    if not path or not os.path.exists(path):
        return False, "no cross-machine diff yet -- no handover received"
    name = os.path.basename(path)
    d = read_json_any(path)
    if not d:
        return False, f"{name} is unreadable"
    theirs = (d.get("theirs") or {}).get("machine")
    ours = (d.get("ours") or {}).get("machine")
    if not theirs or not ours or str(theirs).upper() == str(ours).upper():
        return False, f"self-diff ({ours} vs {theirs}) -- not a handover"
    peer = _parse_stamp((d.get("theirs") or {}).get("generated"))
    if peer is None:
        return False, (f"{theirs} statement carries no readable stamp -- its age cannot be "
                       "asked, so the handover cannot be verified")
    peer_age = (now() - peer).total_seconds() / 3600.0
    face_age = age_h(path)
    unexplained = (d.get("attribution") or {}).get("unexplained")
    n_unexp = len(unexplained) if isinstance(unexplained, list) else 0
    behind = (d.get("their_git") or {}).get("behind_origin")
    rear = f" (their tree {behind} commits behind)" if behind not in (None, "", "0") else ""
    face_txt = f"diff {face_age:.1f}h old" if face_age is not None else "diff age unreadable"
    head = (f"{theirs} -> {ours}: {d.get('verdict')}, {n_unexp} unexplained row(s), "
            f"peer statement {peer_age:.1f}h old, {face_txt}")
    if d.get("verdict") != "COMPLETE":
        miss = (d.get("repo") or {}).get("missing_here_count")
        diff = (d.get("repo") or {}).get("content_differs_count")
        return False, f"GAPS: missing here {miss} / content differs {diff} -- {head}"
    if n_unexp:
        return False, f"verdict says COMPLETE but {n_unexp} difference(s) are unexplained -- {head}"
    max_face = float(spec.get("max_age_h", 168))
    if face_age is None or face_age > max_face:
        return False, f"diff is {face_age:.1f}h old (max {max_face:.0f}h) -- {head}"
    max_peer = float(spec.get("max_peer_age_h", max_face))
    if peer_age > max_peer:
        return False, (f"peer has not spoken in {peer_age:.1f}h (max {max_peer:.0f}h){rear}: "
                       f"nothing is unexplained, but a silent machine is not a verified "
                       f"handover -- {head}")
    return True, head


def probe_supply(spec):
    """The line must never run out of *pre-registered* questions.

    Green: at least one pending cell in the queue, or at least one open item in
    the work bank. Red: both empty -- that is not "idle", it is a supply
    failure, because the machine has nothing to do only when nobody wrote down
    the next question. Refill cannot invent questions, so this is the one red a
    person must clear (add to research/WORK-BANK.json).

    r2315: the bank has never used the word "open" -- its items are written as
    ``queued`` / ``blocked`` / ``answered``.  Reading only "open" made this row
    red no matter what the bank held (the red's own reason, "no open question
    left", was produced by the reader, not measured from the bank).  A row that
    keeps its state in a live face (``recurring``) is not a question waiting to
    be run -- work_bank_page_audit calls that state ``live`` -- so it is not
    counted as supply either.
    """
    q = read_json_any(p(spec["queue"])) or {}
    b = read_json_any(p(spec["bank"])) or {}
    pending = sum(1 for c in q.get("cells", []) if c.get("status") in ("pending", "failed"))
    open_items = sum(1 for i in b.get("items", [])
                     if i.get("status") in ("open", "queued")
                     and not (i.get("recurring") or i.get("recur_hours")))
    if pending or open_items:
        return True, f"pending={pending} · bank_open={open_items}"
    running = [i.get("id") for i in b.get("items", [])
               if i.get("status") in ("open", "queued")]
    blocked = [i.get("id") for i in b.get("items", []) if i.get("status") == "blocked"]
    if running:
        return False, ("no question left to run; %d live row(s) keep their state in their "
                       "own results dir: %s · blocked on data: %s"
                       % (len(running), ", ".join(running),
                          ", ".join(blocked) if blocked else "none documented"))
    return False, ("no open question left; blocked on data: "
                   + (", ".join(blocked) if blocked else "none documented"))


def read_json_any(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None




def probe_duty(spec):
    """The standing worker must actually be busy, not merely alive.

    Reads results/cpu_fill/STATE.json: duty = busy core-seconds / available
    core-seconds over the last window. Below the floor means the machine is
    idling again, which is the exact failure this block exists to catch.

    r2743: duty is busy/available, so a floor only measures anything when the
    window was offered work at all. With units_done=0, units_waiting=0 and
    STATE.verdict=STARVED the machine had nothing to fill, and "0% < 60%" is a
    division by zero wearing a red badge -- the open question is supply, not
    duty. That window returns None (N/A) and spells the headroom out, because a
    gate whose pass condition cannot be reached leaks red forever (r2579).
    """
    d = read_json_any(p(spec["path"]))
    if not d:
        return False, "no cpu-fill state yet -- the standing worker has never run"
    age = age_h(p(spec["path"]))
    if age is not None and "max_age_h" in spec and age > float(spec["max_age_h"]):
        return False, f"state is {age:.1f}h old (max {spec['max_age_h']}h)"
    duty = d.get("duty_pct_of_slots")
    floor = float(spec.get("floor_pct", 60))
    if duty is None:
        return False, "state has no duty_pct_of_slots"
    units = d.get("units_done")
    waiting = d.get("units_waiting")
    verdict = str(d.get("verdict") or "").upper()
    age_txt = f"{age:.1f}h old" if age is not None else "age unreadable"
    if duty < floor:
        if not units and not waiting and verdict == "STARVED":
            return None, (f"duty {duty}% < floor {floor}% but nothing was offered "
                          f"(units=0, waiting=0, STATE.verdict=STARVED) -- the floor has no "
                          f"work to measure, so supply is the open question, not duty ({age_txt})")
        return False, (f"duty {duty}% < floor {floor}% "
                       f"(units={units}, waiting={waiting}, verdict={verdict or 'n/a'})")
    return True, f"duty {duty}% >= {floor}% · units={units} · {age_txt}"


PROBES = {
    "dir_fresh": probe_dir_fresh,
    "ingest_diff": probe_ingest_diff,
    "duty": probe_duty,
    "dir_bar_fresh": probe_dir_bar_fresh,
    "file_fresh": probe_file_fresh,
    "json_exists_keys": probe_json_keys,
    "json_predicate": probe_json_predicate,
    "cells_have_field": probe_cells_cost,
    "self_board": probe_self_board,
    "no_raw_subprocess": probe_no_raw_subprocess,
    "supply": probe_supply,
}


def run_block(b):
    kind = b["probe"]["type"]
    fn = PROBES.get(kind)
    if fn is None:
        return False, f"unknown probe type {kind}"
    try:
        return fn(b["probe"])
    except Exception as e:
        return False, f"probe error: {e}"


def build():
    reg = json.load(open(REG, encoding="utf-8"))
    rows = []
    for b in reg["blocks"]:
        ok, detail = run_block(b)
        # ok is None when the probe had nothing to measure (r2743: a duty floor
        # over a window that offered no work). N/A is its own state -- folding
        # it into GREEN would claim a measurement and folding it into RED would
        # claim a failure, and neither happened.
        status = "N/A" if ok is None else ("GREEN" if ok else "RED")
        rows.append({
            "id": b["id"], "group": b["group"], "name": b["name"],
            "granularity": b.get("granularity"),
            "seat": b["seat"], "skills": b.get("skills", []),
            "status": status,
            "detail": detail,
            "cadence_h": b.get("cadence_h"),
            "on_red": b.get("on_red"),
            "auto_fix": b.get("auto_fix"),
        })

    groups = {}
    for r in rows:
        g = groups.setdefault(r["group"], {"total": 0, "green": 0, "red": 0, "na": 0})
        g["total"] += 1
        g[{"GREEN": "green", "RED": "red"}.get(r["status"], "na")] += 1

    # idle vs starving: an empty research queue is legitimate idle only if every
    # block is green. If blocks are red while the queue is empty, that is a
    # starving line wearing an idle label.
    qpath = p("research/BENCH-QUEUE.json")
    pending = 0
    if os.path.exists(qpath):
        q = json.load(open(qpath, encoding="utf-8"))
        pending = sum(1 for c in q.get("cells", []) if c.get("status") == "pending")
    red = [r for r in rows if r["status"] == "RED"]
    if pending > 0:
        state = "BUSY"
    elif red:
        state = "STARVING"
    else:
        state = "LEGIT_IDLE"

    return {
        "generated": now().isoformat(timespec="seconds"),
        "version": reg.get("version"),
        "target_edge_pp": reg.get("target_edge_pp"),
        "blocks": len(rows),
        "green": sum(1 for r in rows if r["status"] == "GREEN"),
        "red": len(red),
        "na": sum(1 for r in rows if r["status"] == "N/A"),
        "groups": groups,
        "queue_pending": pending,
        "line_state": state,
        "red_ids": [r["id"] for r in red],
        "rows": rows,
    }


def render_md(payload):
    lines = ["# 量化线块面看板", "",
             f"generated {payload['generated']} | 块面 {payload['blocks']} · "
             f"绿 {payload['green']} · 红 {payload['red']} · 不适用 {payload.get('na', 0)} | "
             f"队列待跑 {payload['queue_pending']} | "
             f"线态 **{payload['line_state']}**", "",
             "线态读法：BUSY=队列有活；LEGIT_IDLE=全绿且无 pending（合法的空转）；"
             "STARVING=有红块却没活可干（等于断供）。不适用=该窗口没有可测的活"
             "（如占空比的分母为零），既不是通过也不是失败。", ""]
    for g, s in payload["groups"].items():
        na = f" · 不适用 {s['na']}" if s.get("na") else ""
        lines.append(f"- {g}：{s['green']}/{s['total']} 绿{na}")
    lines += ["", "| 块面 | 粒度 | 席位 | 技能 | 状态 | 证据 | 红了怎么办 |",
              "|---|---|---|---|---|---|---|"]
    for r in payload["rows"]:
        mark = {"GREEN": "🟢", "RED": "🔴", "N/A": "⬜"}[r["status"]]
        lines.append(f"| {r['name']}（{r['id']}） | {r['granularity']} | {r['seat']} | "
                     f"{', '.join(r['skills']) or '—'} | {mark} {r['status']} | {r['detail']} | "
                     f"{r['on_red'] if r['status'] == 'RED' else '—'} |")
    reds = [r for r in payload["rows"] if r["status"] == "RED"]
    if reds:
        lines += ["", "## 红块清单（带认领与动作）", ""]
        for r in reds:
            fix = r.get("auto_fix") or "需人工/需决策"
            lines.append(f"- **{r['name']}**（{r['seat']}）：{r['detail']} → {r['on_red']} "
                         f"｜可自动修复：{fix}")
    return "\n".join(lines) + "\n"


def _is_self_fix(cmd):
    """True when the declared fix invokes this board itself (r2836).

    The registry once declared `auto_fix = python scripts/block_board.py --fix-safe`
    on a row that is red exactly when the board itself is stale.  Each invocation
    found the same red and spawned the next one: 4,478 processes in 39 minutes.
    A fixer that re-runs its own fixer is a loop, not a fix.
    """
    norm = str(cmd).lower().replace("\\", "/")
    return "block_board.py" in norm


def fix_safe(payload):
    """Run only the deterministic local fixes declared in the registry."""
    done = []
    for r in payload["rows"]:
        if r["status"] != "RED" or not r.get("auto_fix"):
            continue
        cmd = r["auto_fix"]
        if _is_self_fix(cmd):
            done.append({"block": r["id"], "cmd": cmd, "skipped": "self_referential"})
            continue
        t0 = time.time()
        try:
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            res = silent_run.run(cmd, cwd=ROOT, shell=True, env=env, timeout=1500)
            done.append({"block": r["id"], "cmd": cmd, "rc": res.returncode,
                         "seconds": round(time.time() - t0, 1)})
        except Exception as e:
            done.append({"block": r["id"], "cmd": cmd, "error": str(e)})
    return done


def _selftest_supply_probe():
    """The bank's own vocabulary is queued / blocked / answered -- it never writes "open".

    r2315: reading only "open" made this row red no matter what the bank held, and the
    red's stated reason ("no open question left") was produced by the reader instead of
    measured from the bank (r1788: the sentence must come from the face that owns the
    number).  These legs pin the vocabulary, the live-row carve-out, and that the red
    still names the rows it excluded.
    """
    fails = []
    orig = globals()["read_json_any"]
    spec = {"queue": "research/BENCH-QUEUE.json", "bank": "research/WORK-BANK.json"}

    def install(bank, queue=None):
        def fake(path):
            return ({"items": bank} if "WORK-BANK" in str(path)
                    else (queue if queue is not None else {"cells": []}))
        globals()["read_json_any"] = fake

    try:
        install([{"id": "q1", "status": "queued"}])
        green, detail = probe_supply(spec)
        if not green:
            fails.append("a queued question must count as supply (the bank never writes "
                         "'open'): %s" % detail)

        install([{"id": "live1", "status": "queued", "recurring": True},
                 {"id": "b1", "status": "blocked"}])
        green, detail = probe_supply(spec)
        if green:
            fails.append("a recurring row keeps its state in its own results dir -- it is "
                         "not a question waiting to be run and must not turn supply green")
        if "live1" not in detail:
            fails.append("the red must name the live row it excluded: %s" % detail)

        install([{"id": "b1", "status": "blocked"}, {"id": "a1", "status": "answered"}])
        green, detail = probe_supply(spec)
        if green:
            fails.append("answered + blocked is still a shortage")
        if "no open question left" not in detail:
            fails.append("with no queued and no live row the old wording is the honest "
                         "one: %s" % detail)

        install([], {"cells": [{"status": "pending"}]})
        green, _ = probe_supply(spec)
        if not green:
            fails.append("a pending queue cell is supply even with an empty bank")
    finally:
        globals()["read_json_any"] = orig
    return fails


def _selftest_duty_na():
    """A floor only measures a window that was offered work (r2743).

    Legs: nothing offered -> N/A (not RED); work offered but unconsumed -> RED
    and the red names the waiting count; busy -> GREEN; a stale state is still
    RED no matter what duty says.
    """
    fails = []
    orig_read = globals()["read_json_any"]
    orig_age = globals()["age_h"]
    spec = {"path": "results/cpu_fill/STATE.json", "floor_pct": 60, "max_age_h": 2}

    def install(payload, age=0.2):
        globals()["read_json_any"] = lambda path: payload
        globals()["age_h"] = lambda path: age

    try:
        install({"duty_pct_of_slots": 0.0, "units_done": 0, "units_waiting": 0,
                 "verdict": "STARVED"})
        ok, detail = probe_duty(spec)
        if ok is not None:
            fails.append("zero work offered must be N/A, not %r: %s" % (ok, detail))
        if "nothing was offered" not in detail:
            fails.append("the N/A must say why the floor is inapplicable: %s" % detail)

        install({"duty_pct_of_slots": 0.0, "units_done": 0, "units_waiting": 3,
                 "verdict": "STARVED"})
        ok, detail = probe_duty(spec)
        if ok is not False:
            fails.append("three waiting units with 0%% duty is a real red, got %r" % (ok,))
        if "waiting=3" not in detail:
            fails.append("the red must name the waiting count: %s" % detail)

        install({"duty_pct_of_slots": 82.5, "units_done": 9, "units_waiting": 0,
                 "verdict": "BUSY"})
        ok, detail = probe_duty(spec)
        if ok is not True:
            fails.append("a busy window stays green, got %r" % (ok,))

        install({"duty_pct_of_slots": 0.0, "units_done": 0, "units_waiting": 0,
                 "verdict": "STARVED"}, age=5.0)
        ok, detail = probe_duty(spec)
        if ok is not False or "old" not in detail:
            fails.append("a stale state is red even when it is starved: %r %s" % (ok, detail))
    finally:
        globals()["read_json_any"] = orig_read
        globals()["age_h"] = orig_age
    return fails


def _selftest_fix_guard():
    """The fixer must never invoke itself (r2836: 4,478 processes in one tick).

    Legs: a self-referential fix is skipped without spawning anything (both
    slash and backslash spellings), a normal fix still runs, and the skipped
    row is reported rather than silently dropped.
    """
    fails = []
    calls = []
    orig_run = silent_run.run

    class R:
        returncode = 0

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()

    silent_run.run = fake_run
    try:
        payload = {"rows": [
            {"id": "self", "status": "RED",
             "auto_fix": "python scripts/block_board.py --fix-safe"},
            {"id": "self2", "status": "RED",
             "auto_fix": "python scripts\\block_board.py"},
            {"id": "real", "status": "RED", "auto_fix": "python scripts/ok.py run"},
            {"id": "green", "status": "GREEN",
             "auto_fix": "python scripts/skipped.py"},
        ]}
        done = fix_safe(payload)
        if calls != ["python scripts/ok.py run"]:
            fails.append("only the non-self fix may run, got %r" % (calls,))
        if len(done) != 3:
            fails.append("every red row must appear in the report: %r" % (done,))
        if not any(x["block"] == "self" and x.get("skipped") == "self_referential"
                   for x in done):
            fails.append("the self-referential row must be reported as skipped")
        if not any(x["block"] == "self2" and x.get("skipped") == "self_referential"
                   for x in done):
            fails.append("a backslash path that runs the board is still the board")
        if any(x["block"] == "green" for x in done):
            fails.append("a green row is never fixed")
    finally:
        silent_run.run = orig_run
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix-safe", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        fails = _selftest_cost_stamp()
        git_fails, git_note = _selftest_git_reach()
        ingest_fails, n_ingest = _selftest_ingest_probe()
        supply_fails = _selftest_supply_probe()
        duty_fails = _selftest_duty_na()
        fix_guard_fails = _selftest_fix_guard()
        fails += git_fails + ingest_fails + supply_fails + duty_fails + fix_guard_fails
        total = 11 + 2 + n_ingest + 4 + 4 + 4
        if fails:
            print("SELFTEST FAILED (%d):" % len(fails))
            for x in fails:
                print("  -", x)
            return 3
        print("SELFTEST %d/%d PASS (cost stamp guard 11, git reach 2, handover probe %d, "
              "supply vocabulary 4, duty N/A 4, fix guard 4) + %s"
              % (total, total, n_ingest, git_note))
        return 0

    payload = build()
    fixes = []
    if a.fix_safe:
        fixes = fix_safe(payload)
        payload = build()
        payload["fixes_applied"] = fixes

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(OUT_JSON + ".tmp", OUT_JSON)
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(payload))

    print(json.dumps({"generated": payload["generated"], "line_state": payload["line_state"],
                      "green": payload["green"], "red": payload["red"],
                      "red_blocks": [r["id"] for r in payload["rows"] if r["status"] == "RED"],
                      "fixes": fixes}, ensure_ascii=False, indent=1))
    return 0 if payload["red"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
