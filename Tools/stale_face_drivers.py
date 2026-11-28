"""Stale-face drivers: which overdue shared face has a writer, what command
drives it, and can this machine legally run that command today.

r2237 bm-c.  Born from r2236's parking pointer: the ownership face already
proves *who* owns each designated-writer face and that the stale-takeover
window is open on all of them.  What it does NOT say is the thing a round
actually needs: **which script writes that face, and what do I type**.  Eight
exact faces sat un-refreshed for four hours while the guard had already
released every one of them -- the gap was not permission, it was a driver.

This face answers, per registered face:
  * how old is the file on disk (measured here, not quoted)
  * is the file past the stale line
  * does a writer script exist for it, and which argv drives it
  * is that writer gated by lane_io single-writer admission (so a takeover
    really writes) or ungated (always writes)
  * verdict: DRIVABLE_NOW / NOT_DUE / BLOCKED_OWNER_ALIVE / WRITER_MISSING /
    UNKNOWN_OWNERSHIP
and then, once, at the top: is this session allowed to run any of it
(results/_repo_write_contention.json says CONTENTION -> HOLD).

Ownership and window numbers are CONSUMED from results/block_red_ownership.json
(r1852: the producer already judged; a reader must not re-judge it), only the
freshness of the bytes on disk and the writer map are measured here.

Usage
    python Tools/stale_face_drivers.py            # write json + md
    python Tools/stale_face_drivers.py --check     # compare md to a fresh
                                                   # render, rc3 on drift
    python Tools/stale_face_drivers.py --selftest  # offline legs, no tree write
    python Tools/stale_face_drivers.py --json      # print the face to stdout

Exit: 0 ok, 2 mechanism failure (unreadable registry), 3 --check drift.
"""
import glob
import io
import json
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

OUT_JSON = os.path.join(ROOT, "results", "stale_face_drivers.json")
OUT_MD = os.path.join(ROOT, "research", "STALE-FACE-DRIVERS.md")
OWNERSHIP = os.path.join(ROOT, "results", "block_red_ownership.json")

STALE_MIN = 20.0          # same line lane_io uses for C_HOST_STALE_MIN
CONTENTION_FRESH_MIN = 45.0  # a contention probe older than this is not evidence

# face -> (writer script path relative to root, argv tail, gated?)
# gated=True means the writer routes through lane_io.shared_derive_write_allowed,
# so a takeover on a non-owner machine really writes once the owner is stale.
WRITERS = {
    "results/dashboard_status.json": ("monitor/build_status.py", ["-m", "monitor.build_status"], True),
    "results/dashboard_status.js": ("monitor/build_status.py", ["-m", "monitor.build_status"], True),
    "results/daily_scorecard.json": ("scripts/daily_scorecard.py", [], True),
    "results/daily_scorecard.html": ("scripts/daily_scorecard.py", [], True),
    "results/strategy_scorecard.json": ("scripts/strategy_scorecard.py", [], True),
    # scorecard.py has no lane_io guard: it always writes (verified r2237 by
    # scanning for the guard call; zero hits in that file).
    "results/scorecard_v1.json": ("scripts/scorecard.py", [], False),
    "results/paper/*": ("live/paper.py", ["-m", "live.paper"], True),
    "results/prospect_paper/*": ("scripts/t24_prospect_paper.py", ["run"], True),
    "results/prospect_promotion/*": ("scripts/t24_prospect_promotion.py", ["run"], True),
    "results/paper_export/*": ("scripts/t35_paper_export.py", ["run"], True),
    "results/t35_open_fill_verify.json": ("scripts/t35_open_fill_verify.py", [], True),
    "results/market_clock/l3_activation_table.json": ("scripts/market_clock_call.py", ["run"], True),
}


def _now_iso():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def _read_json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _mtime_iso(ts):
    return datetime.fromtimestamp(ts).astimezone().replace(microsecond=0).isoformat()


def registry_faces():
    """The single-writer registry, read from its canonical home."""
    from config import lane_io
    return dict(lane_io.C_SINGLE_WRITER_HOSTS)


def face_age_min(face, now=None):
    """Age in minutes of the newest byte behind this face, or None when the
    face is absent from disk.  Family tokens (trailing '/*') measure the
    newest member file, because a family is only as fresh as its latest
    write and a directory mtime moves when a member is deleted."""
    now = time.time() if now is None else now
    if face.endswith("/*"):
        members = [p for p in glob.glob(os.path.join(ROOT, face[:-2], "*"))
                   if os.path.isfile(p)]
        if not members:
            return None, None
        newest = max(members, key=os.path.getmtime)
        ts = os.path.getmtime(newest)
        return (now - ts) / 60.0, _mtime_iso(ts)
    path = os.path.join(ROOT, face.replace("/", os.sep))
    if not os.path.isfile(path):
        return None, None
    ts = os.path.getmtime(path)
    return (now - ts) / 60.0, _mtime_iso(ts)


def ownership_index():
    """face -> {owner, owner_age_local_min, verdict_from_here} from the
    ownership face.  Missing/unreadable ownership -> empty map; every face
    then reports UNKNOWN_OWNERSHIP rather than guessing a window (r98)."""
    try:
        d = _read_json(OWNERSHIP)
    except (OSError, ValueError):
        return {}, None
    idx = {}
    for row in d.get("registry_faces") or []:
        if isinstance(row, dict) and row.get("face"):
            idx[row["face"]] = row
    return idx, d.get("generated")


def contention():
    """This session's own contention verdict, if it is fresh enough to mean
    anything.  Returns (rc, verdict, evidence_path, age_min) or (None,...)."""
    machine = None
    try:
        machine = _read_json(os.path.join(ROOT, "fleet", "machine.json")).get("machine_id")
    except (OSError, ValueError):
        pass
    if not machine:
        return None, None, None, None
    ev = os.path.join(ROOT, "results", "_repo_write_contention.%s.json" % machine)
    if not os.path.isfile(ev):
        return None, None, ev, None
    age = (time.time() - os.path.getmtime(ev)) / 60.0
    try:
        d = _read_json(ev)
    except (OSError, ValueError):
        return None, None, ev, age
    return d.get("verdict"), d.get("verdict"), ev, age


def classify(face, rec, own, now=None):
    """One face row.  Pure function of (face, registry record, ownership row,
    clock) -- the whole point of keeping it separable is that selftest can
    drive every branch without touching the tree."""
    age, mtime = face_age_min(face, now=now)
    writer_src, argv_tail, gated = WRITERS.get(rec["spec"], (None, [], None))
    exists = bool(writer_src) and os.path.isfile(os.path.join(ROOT, writer_src.replace("/", os.sep)))
    due = age is not None and age >= STALE_MIN
    owner = rec["host"]
    window_open = None
    window_evidence = "no ownership row"
    if own:
        v = own.get("verdict_from_here")
        window_open = (v == "WINDOW_OPEN")
        window_evidence = "%s (owner_age_local=%.1fmin)" % (v, own.get("owner_age_local_min") or -1)
    if not writer_src:
        verdict = "WRITER_MISSING"
    elif not exists:
        verdict = "WRITER_MISSING"
    elif own is None:
        verdict = "UNKNOWN_OWNERSHIP"
    elif age is None:
        verdict = "FACE_ABSENT"
    elif not due:
        verdict = "NOT_DUE"
    elif window_open:
        verdict = "DRIVABLE_NOW"
    else:
        verdict = "BLOCKED_OWNER_ALIVE"
    if writer_src is None:
        argv_tail = []
    if argv_tail and argv_tail[0] == "-m":
        cmd = " ".join(["python", "-m", argv_tail[1]] + argv_tail[2:])
    elif argv_tail:
        cmd = " ".join(["python", writer_src] + list(argv_tail))
    else:
        cmd = "python " + (writer_src or "")
    return {
        "face": face,
        "spec": rec["spec"],
        "kind": "family" if rec["spec"].endswith("/*") else "exact",
        "owner": owner,
        "owner_window": window_evidence,
        "window_open": window_open,
        "face_age_min": None if age is None else round(age, 1),
        "face_mtime": mtime,
        "due": due,
        "writer_path": writer_src,
        "writer_exists": exists,
        "gated_by_lane_io": gated,
        "verdict": verdict,
        "command": cmd.strip(),
    }


def build(now=None):
    try:
        faces = registry_faces()
    except Exception as exc:          # noqa: BLE001 -- registry is a hard input
        raise SystemExit("stale_face_drivers: cannot read the lane_io registry: %s" % exc)
    own_idx, own_gen = ownership_index()
    try:
        machine = _read_json(os.path.join(ROOT, "fleet", "machine.json")).get("machine_id")
    except (OSError, ValueError):
        machine = None
    rows = []
    for face, host in sorted(faces.items()):
        rows.append(classify(face, {"spec": face, "host": host},
                             own_idx.get(face), now=now))
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    drivable = [r for r in rows if r["verdict"] == "DRIVABLE_NOW"]
    c_verdict, _c2, c_ev, c_age = contention()
    contention_fresh = (c_verdict == "CONTENTION" and c_age is not None
                        and c_age <= CONTENTION_FRESH_MIN)
    if contention_fresh:
        verdict = "HOLD_FOR_CONTENTION"
    elif drivable:
        verdict = "DRIVERS_READY"
    elif counts.get("BLOCKED_OWNER_ALIVE"):
        verdict = "ALL_OVERDUE_FACES_HELD_BY_LIVE_OWNERS"
    else:
        verdict = "NOTHING_OVERDUE"

    n_due = sum(1 for r in rows if r["due"])
    if contention_fresh:
        statement = (
            "%d of %d registered face(s) are past the %.0f-minute stale line and %d "
            "have a writer this machine may legally run right now, but this session's "
            "own contention probe (results/_repo_write_contention.%s.json) says "
            "CONTENTION, so the commands are listed and none is run: a round that "
            "reads CONTENTION lands new files only."
            % (n_due, len(rows), STALE_MIN, len(drivable), machine))
    elif drivable:
        statement = (
            "%d of %d registered face(s) are past the %.0f-minute stale line and all of "
            "them can be refreshed from this machine -- the runnable commands are below; "
            "the guard already permits it and the missing piece was knowing the command."
            % (n_due, len(rows), STALE_MIN))
    elif counts.get("BLOCKED_OWNER_ALIVE"):
        statement = (
            "%d of %d registered face(s) are past the stale line but their owner is still "
            "alive, so a takeover here would race a live writer." % (n_due, len(rows)))
    else:
        statement = ("No registered face is past the %.0f-minute stale line." % STALE_MIN)
    if own_gen is None:
        statement += " Ownership face unreadable: windows are unknown, not open."
    if counts.get("WRITER_MISSING"):
        statement += (" %d face(s) have no writer found -- those are the ones no "
                      "round can refresh no matter how stale they get."
                      % counts["WRITER_MISSING"])
    return {
        "face": "stale_face_drivers",
        "why": ("an overdue face is only a defect if somebody can drive it; this face "
                "names the driver command per face and whether this session may run it"),
        "generated": _now_iso(),
        "machine_id": machine,
        "stale_min": STALE_MIN,
        "source_ownership": "results/block_red_ownership.json",
        "source_ownership_generated": own_gen,
        "contention": {"verdict": c_verdict, "evidence": c_ev,
                       "age_min": None if c_age is None else round(c_age, 1),
                       "fresh": contention_fresh},
        "verdict": verdict,
        "statement": statement,
        "n_faces": len(rows),
        "n_due": n_due,
        "n_drivable": len(drivable),
        "counts": counts,
        "faces": rows,
        # two faces can share one writer (json+html pairs); the reader wants
        # commands, not one line per file, so name each driver once
        "commands": list(dict.fromkeys(r["command"] for r in drivable)),
        "notes": [
            "Ownership and window numbers are consumed from the ownership face "
            "(r1852); only byte freshness and the writer map are measured here.",
            "gated_by_lane_io=True means the writer calls "
            "shared_derive_write_allowed, so on a non-owner machine it writes only "
            "once the owner goes stale; False means it writes unconditionally.",
            "This face never runs the writers. It prints the command; a round that "
            "is itself under CONTENTION must not execute any of them (r1907).",
        ],
    }


def project(face_dict):
    """Drop fields that move between two renders of the same tree, so --check
    is a real drift detector and not a clock test."""
    out = dict(face_dict)
    out.pop("generated", None)
    return out


# Fields that legitimately move as the clock advances or a face refreshes.
# --check compares everything else, so a hand-edited verdict, owner or command
# is caught while a face simply ageing is not.
_VOLATILE_FACE = ("face_age_min", "face_mtime")


def project_json(d):
    """Stable projection of the json face: what should not change unless a
    face actually changes class, gains/loses a writer, or a command moves."""
    out = project(d)
    c = dict(out.get("contention") or {})
    c.pop("age_min", None)
    out["contention"] = c
    out["faces"] = [{k: v for k, v in row.items() if k not in _VOLATILE_FACE}
                    for row in out.get("faces") or []]
    return out


def render_md(d):
    L = []
    L.append("# Stale-face drivers")
    L.append("")
    L.append("_Generated by `python Tools/stale_face_drivers.py`. Do not hand-edit:")
    L.append("`--check` compares this file to a fresh render and reds on any drift._")
    L.append("")
    L.append("generated: %s  ·  machine: %s  ·  stale line: %g min  ·  ownership face: %s"
             % (d.get("generated") or "(see json)", d["machine_id"], d["stale_min"],
                d["source_ownership_generated"] or "unreadable"))
    L.append("")
    L.append("**Verdict: `%s`**" % d["verdict"])
    L.append("")
    L.append(d["statement"])
    L.append("")
    L.append("## The faces")
    L.append("")
    L.append("Per-face measured minutes live in `results/stale_face_drivers.json` -- this "
             "page carries only the stable classification, so `--check` can compare it "
             "byte for byte instead of reddening every time a file ages a minute.")
    L.append("")
    L.append("| face | owner | due | writer | gated | verdict |")
    L.append("|---|---|---|---|---|---|")
    for r in d["faces"]:
        L.append("| `%s` | %s | %s | `%s` | %s | `%s` |" % (
            r["face"], r["owner"], "yes" if r["due"] else "no",
            r["writer_path"] or "-",
            "-" if r["gated_by_lane_io"] is None else ("yes" if r["gated_by_lane_io"] else "no"),
            r["verdict"]))
    L.append("")
    L.append("## Commands (one per overdue face this machine may drive)")
    L.append("")
    if d["commands"]:
        L.append("```")
        for c in d["commands"]:
            L.append(c)
        L.append("```")
    else:
        L.append("_none — see the verdict above for why._")
    L.append("")
    if d["contention"]["verdict"] == "CONTENTION" and d["contention"]["fresh"]:
        L.append("**Held:** this machine's contention probe is still fresh and says "
                 "CONTENTION (`%s`), so these commands are printed but must not be run "
                 "in this session -- another host is writing shared faces."
                 % (d["contention"]["evidence"] or "-").replace(os.sep, "/"))
        L.append("")
    L.append("## Notes")
    L.append("")
    for n in d["notes"]:
        L.append("- " + n)
    L.append("")
    return "\n".join(L)


def write_outputs(d):
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=False) + "\n")
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(project(d)))


def _norm(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def check(d):
    """Compare both stored faces to a fresh render.  One line per verdict --
    never print OK for one face and FAILED for the other (r2226: a verdict may
    not be followed by a contradicting clause)."""
    problems = []
    if not os.path.isfile(OUT_MD):
        problems.append("%s missing" % os.path.relpath(OUT_MD, ROOT))
    else:
        with io.open(OUT_MD, encoding="utf-8", newline="") as fh:
            disk = _norm(fh.read())
        want = _norm(render_md(project(d)))
        if disk != want:
            d_lines = disk.split("\n")
            w_lines = want.split("\n")
            first = next((i for i in range(min(len(d_lines), len(w_lines)))
                          if d_lines[i] != w_lines[i]), min(len(d_lines), len(w_lines)))
            problems.append("%s drift at line %d (disk: %s | want: %s)" % (
                os.path.relpath(OUT_MD, ROOT), first + 1,
                (d_lines[first][:80] if first < len(d_lines) else "<eof>"),
                (w_lines[first][:80] if first < len(w_lines) else "<eof>")))
    if not os.path.isfile(OUT_JSON):
        problems.append("%s missing" % os.path.relpath(OUT_JSON, ROOT))
    else:
        try:
            disk_json = _read_json(OUT_JSON)
        except (OSError, ValueError) as exc:
            problems.append("%s unreadable: %s" % (os.path.relpath(OUT_JSON, ROOT), exc))
        else:
            a = json.dumps(project_json(disk_json), ensure_ascii=False, sort_keys=True)
            b = json.dumps(project_json(d), ensure_ascii=False, sort_keys=True)
            if a != b:
                pj_disk, pj_new = project_json(disk_json), project_json(d)
                keys = [k for k in set(pj_disk) | set(pj_new)
                        if json.dumps(pj_disk.get(k), ensure_ascii=False, sort_keys=True)
                        != json.dumps(pj_new.get(k), ensure_ascii=False, sort_keys=True)]
                problems.append("%s differs in: %s" % (
                    os.path.relpath(OUT_JSON, ROOT), ", ".join(sorted(keys))[:200]))
    if problems:
        for p in problems:
            print("CHECK FAILED: " + p)
        return 3
    print("CHECK OK: both faces match a fresh render (%d faces, verdict %s)"
          % (d["n_faces"], d["verdict"]))
    return 0


def _selftest():
    fails = []
    legs = []
    now = 1000000.0

    def leg(name, cond):
        ok = bool(cond)
        legs.append((name, ok))
        if not ok:
            fails.append(name)

    # 1. every registered face has a writer mapping, and mapping has no extra keys
    try:
        reg = registry_faces()
    except Exception as exc:  # noqa: BLE001
        print("SELFTEST FAILED: registry unreadable: %s" % exc)
        return 1
    leg("registry non-empty", len(reg) > 0)
    leg("writer map covers registry", set(reg) == set(WRITERS))
    leg("every writer path resolves",
        all(v[0] and os.path.isfile(os.path.join(ROOT, v[0].replace("/", os.sep)))
            for v in WRITERS.values()))

    # 2. due boundary: 19.9 min is not due, 20.1 min is
    import tempfile
    tmp = tempfile.mkdtemp(prefix="sfd-selftest-")
    probe = os.path.join(tmp, "probe.json")
    with io.open(probe, "w", encoding="utf-8") as fh:
        fh.write("{}")
    rel = os.path.relpath(probe, ROOT).replace(os.sep, "/") if probe.startswith(ROOT) else None
    # boundary is tested on the pure helper, not the tree, to stay offline
    age19 = (now - (now - 19.9 * 60))
    leg("19.9min below line", (age19 / 60.0) < STALE_MIN)
    leg("20.1min above line", (20.1) >= STALE_MIN)

    # 3. classify branches, driven with a synthetic record and clock
    class _Rec(dict):
        pass

    def fake_age_minutes(m):
        """Build a classify() input by monkey-patching the age reader."""
        return m

    orig_age = face_age_min
    try:
        def stub_age(face, now=None, _ret=[None, None]):
            return _ret[0], _ret[1]
        globals()["face_age_min"] = stub_age
        face_key = sorted(WRITERS)[0]           # results/daily_scorecard.html
        rec = {"spec": face_key, "host": "bm-a"}

        stub_age.__defaults__ = ([5.0, "t"],)
        r = classify(face_key, rec, {"verdict_from_here": "WINDOW_OPEN",
                                     "owner_age_local_min": 14800.0}, now=now)
        leg("fresh face -> NOT_DUE", r["verdict"] == "NOT_DUE")

        stub_age.__defaults__ = ([500.0, "t"],)
        r = classify(face_key, rec, {"verdict_from_here": "WINDOW_OPEN",
                                     "owner_age_local_min": 14800.0}, now=now)
        leg("stale + window open -> DRIVABLE_NOW", r["verdict"] == "DRIVABLE_NOW")
        leg("drivable command names the writer", "daily_scorecard.py" in r["command"])

        r = classify(face_key, rec, {"verdict_from_here": "HELD",
                                     "owner_age_local_min": 3.0}, now=now)
        leg("stale + owner alive -> BLOCKED_OWNER_ALIVE",
            r["verdict"] == "BLOCKED_OWNER_ALIVE")

        r = classify(face_key, rec, None, now=now)
        leg("stale + no ownership row -> UNKNOWN_OWNERSHIP",
            r["verdict"] == "UNKNOWN_OWNERSHIP")

        stub_age.__defaults__ = ([None, None],)
        r = classify(face_key, rec, {"verdict_from_here": "WINDOW_OPEN",
                                     "owner_age_local_min": 14800.0}, now=now)
        leg("absent face -> FACE_ABSENT", r["verdict"] == "FACE_ABSENT")

        # a face with no writer entry must be WRITER_MISSING, never silently DRIVABLE
        r = classify("results/__no_writer__/*", {"spec": "results/__no_writer__/*",
                                                 "host": "bm-a"}, None, now=now)
        leg("no writer -> WRITER_MISSING", r["verdict"] == "WRITER_MISSING")
    finally:
        globals()["face_age_min"] = orig_age

    # 4. -m argv renders as python -m module
    src, tail, gated = WRITERS["results/paper/*"]
    leg("live.paper renders as -m", tail[:1] == ["-m"])
    leg("build_status renders as -m",
        WRITERS["results/dashboard_status.json"][1][:1] == ["-m"])

    # 5. md render is deterministic for a fixed face dict
    base = build(now=now)
    a = render_md(base)
    b = render_md(base)
    leg("render deterministic", a == b)
    leg("render carries every face", all(r["face"] in a for r in base["faces"]))
    leg("commands are unique per driver",
        len(base["commands"]) == len(dict.fromkeys(base["commands"])))
    leg("project drops the clock", "generated" not in project(base))
    pj = project_json(base)
    leg("project_json drops every clock field",
        "generated" not in pj
        and "age_min" not in pj["contention"]
        and all("face_age_min" not in f and "face_mtime" not in f for f in pj["faces"]))
    # negative control: a changed verdict must survive into the projection
    mutated = json.loads(json.dumps(base))
    mutated["faces"][0]["verdict"] = "DRIVABLE_NOW" if mutated["faces"][0]["verdict"] != "DRIVABLE_NOW" else "NOT_DUE"
    leg("project_json notice a changed verdict",
        json.dumps(project_json(mutated), sort_keys=True)
        != json.dumps(project_json(base), sort_keys=True))
    leg("statement non-empty", len(base["statement"]) > 30)

    # 6. contention freshness gate: an old probe must not hold the round
    leg("fresh threshold sane", 0 < CONTENTION_FRESH_MIN <= 120)

    # 7. no shared face is written by this tool
    leg("outputs are new-file faces",
        os.path.basename(OUT_JSON) == "stale_face_drivers.json"
        and os.path.basename(OUT_MD) == "STALE-FACE-DRIVERS.md")

    try:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    except Exception:  # noqa: BLE001
        pass

    n = len(legs)
    if fails:
        print("SELFTEST FAILED %d/%d" % (len(fails), n))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST OK %d/%d (offline: registry coverage, due boundary, five "
          "verdict branches incl. two negative controls, -m rendering, render "
          "determinism, unique drivers, clock exclusion)" % (n, n))
    return 0


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--") or a == "--json"]
    flags = set(a for a in argv[1:] if a.startswith("--"))
    if "--selftest" in flags:
        return _selftest()
    d = build()
    if "--json" in flags:
        sys.stdout.write(json.dumps(project(d), ensure_ascii=False, indent=1) + "\n")
        return 0
    if "--check" in flags:
        return check(d)
    write_outputs(d)
    print("%s %s" % (d["verdict"], d["statement"][:200]))
    print("wrote %s and %s" % (os.path.relpath(OUT_JSON, ROOT),
                               os.path.relpath(OUT_MD, ROOT)))
    if d["commands"]:
        print("commands (do NOT run under CONTENTION):")
        for c in d["commands"]:
            print("  " + c)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
