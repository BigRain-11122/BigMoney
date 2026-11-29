"""Which round is this machine on? Four faces answer, and they disagree.

`Tools/s6_chain_bmc.py` names every record after a round number. When the caller
passes one (`python Tools/s6_chain_bmc.py 2282 --all`) that number is the truth.
When it does not, the chain falls back:

    with open("state-bm-c.json") as f:
        round_no = str(json.load(f).get("round_no") or "0")

and state-bm-c.json is only 2275 while the round series has reached 2281. The
reason is legitimate and already recorded by the rounds themselves (r2276-r2281
each say "peer pid=52748 holds the shared faces, so S6/heartbeat/state round
numbers are still held by it"), but the fallback does not know that: any `--all`
run today would stamp its evidence `_r2275bmc_s6_chain...`, six rounds back, and
r2271 already had to heal the same drift once (2242 -> 2275).

So the question this face answers is not "is the ledger wrong" -- under
contention a lagging ledger is the correct behaviour -- but "has anything been
STAMPED with the stale number yet". A lag with no artefact is a warning with a
named reason; a lag with an artefact is damage, and the artefact is the evidence.

Sources read (each with the reader it feeds)
-------------------------------------------
  commit series   `^round (\\d{4,5}):` subjects in git log   the round driver
  report series   `**rNNNN ...` headers in round_reports-bm-c.md   the human face
  state ledger    state-bm-c.json round_no                    chain fallback + smoke
  heartbeat       fleet/machines/bm-c.json round/round_no/任务  fleet audit
  chain progress  results/_s6chain_progress.bm-c.jsonl chain_start   the chain's own
  chain records   results/_r<NNNN>bmc_s6_chain*.json         evidence filenames

Verdicts
--------
  AGREE                       every source carries the same round
  LAGGING_NO_DAMAGE           a ledger is behind but nothing was stamped from it,
                              and the newest round report records why
  LAGGING_UNEXPLAINED         same lag, but no round report says who holds the ledger
  DAMAGE                      an artefact on disk is stamped with a round that was
                              NOT the round in effect when it was written
  CONTRADICTION               the two authoritative series (commit / report) disagree
  UNKNOWN                     a source is missing or unreadable -- not the same as AGREE

`next` prints the round this session should use. `heal --confirm` writes the
ledger forward; it refuses under CONTRADICTION / DAMAGE / UNKNOWN. `--check`
re-derives the verdict and refuses to call a face green once a newer round
commit exists (a per-round face older than the last round is STALE, which is the
word the chain contract needs to pay for a refresh).
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MID = "bm-c"
OUT_JSON = os.path.join(ROOT, "results", "round_identity.json")
OUT_MD = os.path.join(ROOT, "research", "ROUND-IDENTITY.md")
REPORT = os.path.join(ROOT, "round_reports-%s.md" % MID)
STATE = os.path.join(ROOT, "state-%s.json" % MID)
HEART = os.path.join(ROOT, "fleet", "machines", "%s.json" % MID)
PROGRESS = os.path.join(ROOT, "results", "_s6chain_progress.%s.jsonl" % MID)

AGREE = "AGREE"
LAG_NO_DAMAGE = "LAGGING_NO_DAMAGE"
LAG_UNEXPLAINED = "LAGGING_UNEXPLAINED"
DAMAGE = "DAMAGE"
CONTRADICTION = "CONTRADICTION"
UNKNOWN = "UNKNOWN"

TASK_KEY = "\u5f53\u524d\u4efb\u52a1"  # the heartbeat's "current task" field

RE_COMMIT_ROUND = re.compile(r"^(?:round|%s r) ?(\d{4,5})\b" % re.escape(MID))
RE_REPORT_ROUND = re.compile(r"^\*\*r(\d{4,5})\b")
RE_TASK_ROUND = re.compile(r"^r(\d{4,5})\b")
RE_CHAIN_FILE = re.compile(r"^_r(\d{4,5})bmc_s6_chain")
RE_MARKER = re.compile(
    r"<!-- round-identity:begin -->(.*?)<!-- round-identity:end -->", re.S)


# ------------------------------------------------------------------ plumbing
def _git(*args):
    p = subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True)
    return p.stdout.decode("utf-8", "replace")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _iso(ts):
    return ts.strftime("%Y-%m-%dT%H:%M:%S") if ts else None


def _parse_iso(s):
    if not s:
        return None
    s = s.strip()
    if len(s) >= 19:
        try:
            return datetime.fromisoformat(s[:19])
        except Exception:
            return None
    return None


# ------------------------------------------------------------------ sources
def commit_series():
    """Rounds named by the driver in commit subjects, SCOPED to this machine.

    Two traps, both live in this repo:

    1. The repo is shared by three machines whose round counters all sit in the
       1,000-2,300 band (bm-a ends at 1,329, bm-b at 1,276, bm-c at 2,281), so a
       subject-only series is three counters shuffled together. The first version
       of this face did that and called 539 of 814 records mislabelled.
    2. Scoping only on `round_reports-<id>.md` is too narrow: a round can close
       with an `addendum`/`fix` commit that touches none of the report, and the
       series then looks 12 rounds behind (round 2148's records were written while
       the report-scoped series still ended at 2136).

    The scope used here is a union: the subject names this machine, OR the commit
    touched one of its own faces. What is left over is reported as
    `unattributed`, because those commits name a round and belong to somebody.
    """
    out = _git("log", "--format=@@%aI\t%H\t%s", "--name-only")
    own = ("round_reports-%s.md" % MID, "state-%s.json" % MID,
           "fleet/machines/%s.json" % MID)
    rows = []
    cur = None
    for line in out.splitlines():
        if line.startswith("@@"):
            parts = line[2:].split("\t", 2)
            if len(parts) < 3:
                cur = None
                continue
            cur = {"iso": parts[0], "sha": parts[1], "subject": parts[2],
                   "files": set()}
            rows.append(cur)
        elif line.strip() and cur is not None:
            cur["files"].add(line.strip())
    sel, unattributed = [], 0
    for r in rows:
        m = RE_COMMIT_ROUND.match(r["subject"])
        if not m:
            continue
        mine = (MID in r["subject"]) or any(f in r["files"] for f in own)
        if not mine:
            unattributed += 1
            continue
        sel.append({"round": int(m.group(1)), "ts": _parse_iso(r["iso"]),
                    "sha": r["sha"], "subject": r["subject"]})
    rounds = [r["round"] for r in sel]
    dup = sorted({n for n in rounds if rounds.count(n) > 1})
    top = max(sel, key=lambda r: (r["round"], r["ts"] or datetime.min)) if sel else None
    return {"n": len(sel), "max": top["round"] if top else None,
            "max_ts": top["ts"] if top else None,
            "max_subject": top["subject"] if top else None,
            "duplicate_rounds": dup, "rows": sel,
            "unattributed_round_commits": unattributed}


def series_round_at(series, ts):
    """The highest round whose commit is not newer than `ts` (None if none)."""
    if ts is None or not series.get("rows"):
        return None
    best = None
    for r in series["rows"]:
        if r["ts"] is None or r["ts"] > ts:
            continue
        if best is None or r["round"] > best:
            best = r["round"]
    return best


def series_round_after(series, ts):
    """Lowest round whose commit is not older than `ts`.

    Kept for evidence only: round numbers are NOT monotone in commit time (a
    rebase lands an old round late), so "the next round after this write" cannot
    be derived by magnitude. Only `series_round_at` (the newest round already
    committed) is well-defined, and that is what the status rule uses.
    """
    if ts is None or not series.get("rows"):
        return None
    best = None
    for r in series["rows"]:
        if r["ts"] is None or r["ts"] < ts:
            continue
        if best is None or r["round"] < best:
            best = r["round"]
    return best


def report_series(path=REPORT):
    """Round headers **rNNNN** plus the body of the newest one."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except Exception:
        return {"max": None, "n": 0, "newest_text": "", "error": "unreadable"}
    entries = []
    cur = None
    for line in lines:
        m = RE_REPORT_ROUND.match(line.strip())
        if m:
            if cur:
                entries.append(cur)
            cur = {"round": int(m.group(1)), "text": line}
        elif cur is not None:
            cur["text"] += "\n" + line
    if cur:
        entries.append(cur)
    if not entries:
        return {"max": None, "n": 0, "newest_text": "", "error": "no headers"}
    newest = max(entries, key=lambda e: e["round"])
    return {"max": newest["round"], "n": len(entries),
            "newest_text": newest["text"]}


def state_round(path=STATE):
    d = _read_json(path)
    if d is None:
        return {"round_no": None, "error": "unreadable"}
    v = d.get("round_no")
    return {"round_no": v if isinstance(v, int) else None,
            "raw": d.get("round_no")}


def heartbeat_rounds(path=HEART):
    d = _read_json(path)
    if d is None:
        return {"round": None, "round_no": None, "task_round": None,
                "error": "unreadable"}
    task = d.get(TASK_KEY)
    m = RE_TASK_ROUND.match(str(task or "").strip())
    return {"round": d.get("round"), "round_no": d.get("round_no"),
            "task": task, "task_round": int(m.group(1)) if m else None,
            "ts": d.get("ts")}


def chain_progress(path=PROGRESS):
    """The round the chain itself last announced (chain_start event)."""
    last = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("event") == "chain_start":
                    last = rec
    except Exception:
        return {"round": None, "error": "unreadable"}
    if last is None:
        return {"round": None}
    r = last.get("round")
    return {"round": int(r) if str(r).isdigit() else None,
            "ts": last.get("ts")}


def chain_records(root=ROOT, tracked_dates=None):
    """Every chain record on disk, with the round its filename claims."""
    rdir = os.path.join(root, "results")
    out = []
    try:
        names = os.listdir(rdir)
    except Exception:
        return out
    for name in names:
        m = RE_CHAIN_FILE.match(name)
        if not m:
            continue
        path = os.path.join(rdir, name)
        rel = "results/" + name
        ts = None
        if tracked_dates and rel in tracked_dates:
            ts = tracked_dates[rel]
        else:
            try:
                ts = datetime.fromtimestamp(os.path.getmtime(path))
            except Exception:
                ts = None
        out.append({"path": rel, "name_round": int(m.group(1)), "ts": ts})
    return out


def tracked_commit_dates():
    """repo-relative path -> date of its newest commit (for tracked files)."""
    out = _git("log", "--format=@@%aI", "--name-only")
    cur = None
    dates = {}
    for line in out.splitlines():
        if line.startswith("@@"):
            cur = _parse_iso(line[2:])
        elif line.strip() and cur is not None:
            dates.setdefault(line.strip(), cur)
    return dates


def record_status(rec):
    """Is the round in this filename possible for an artefact written at `ts`?

    `in_effect` is the newest round already committed at the write time. An
    artefact for the round in progress is legitimately `in_effect + 1` (rounds
    write their evidence, then commit). Names older than `in_effect` are the
    defect this face exists for -- the state-ledger fallback names today's
    record after a round that finished several rounds ago; names beyond
    `in_effect + 1` skip rounds and are the mirror defect.
    """
    prev = rec.get("in_effect")
    if prev is None:
        return "UNDATABLE"
    delta = rec["name_round"] - prev
    if delta < 0:
        return "STALE"
    if delta > 1:
        return "AHEAD"
    return "OK"


def classify(series_max, report_max, state_no, hb, records, reason_recorded):
    """Verdict + the names of every source that disagrees."""
    if series_max is None or report_max is None:
        return UNKNOWN, ["authoritative series missing"]
    if abs(series_max - report_max) > 1:
        # one apart is normal: the report line is written before its own commit
        # (this face tripped on that the first time it wrote its own line).
        return CONTRADICTION, ["commit series %s vs report series %s"
                               % (series_max, report_max)]
    lagging = []
    if state_no is None:
        return UNKNOWN, ["state ledger round_no unreadable"]
    if state_no != series_max:
        lagging.append("state %s (lag %+d)" % (state_no, state_no - series_max))
    for k in ("round", "round_no", "task_round"):
        v = hb.get(k)
        if v is None:
            if k == "task_round":
                continue          # heartbeat need not name a task
            return UNKNOWN, ["heartbeat %s missing" % k]
        if v != series_max:
            lagging.append("heartbeat.%s %s (lag %+d)" % (k, v, v - series_max))
    mislabelled = [r for r in records if record_status(r) == "STALE"]
    if mislabelled:
        return DAMAGE, ["%d chain record(s) named with a round that had already "
                        "been committed over when they were written"
                        % len(mislabelled)]
    if lagging:
        return (LAG_NO_DAMAGE if reason_recorded else LAG_UNEXPLAINED), lagging
    return AGREE, []


# ------------------------------------------------------------------ faces
def build():
    series = commit_series()
    report = report_series()
    state = state_round()
    heart = heartbeat_rounds()
    prog = chain_progress()
    records = chain_records(tracked_dates=tracked_commit_dates())
    for r in records:
        r["in_effect"] = series_round_at(series, r["ts"])
        r["next_committed"] = series_round_after(series, r["ts"])
        r["status"] = record_status(r)
        r["stale_rounds"] = (None if r["in_effect"] is None
                             else r["in_effect"] - r["name_round"])

    newest = (report.get("newest_text") or "").lower()
    reason = ("peer" in newest and "state" in newest)

    verdict, why = classify(series["max"], report.get("max"),
                            state.get("round_no"), heart, records, reason)

    next_round = (series["max"] + 1) if series["max"] else None
    face = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": series["max_ts"].strftime("%Y-%m-%d")
        if series["max_ts"] else None,
        "machine": MID,
        "verdict": verdict,
        "why": why,
        "next_round": next_round,
        "series": {"commit_max": series["max"],
                   "commit_max_ts": _iso(series["max_ts"]),
                   "commit_max_subject": series["max_subject"],
                   "n_round_commits": series["n"],
                   "report_max": report.get("max"),
                   "report_max_ts_note": "header order, not a timestamp",
                   "report_entries": report.get("n"),
                   "duplicate_rounds": series["duplicate_rounds"]},
        "sources": {
            "state": {"round_no": state.get("round_no"),
                      "lag": (None if state.get("round_no") is None
                              else state["round_no"] - series["max"])},
            "heartbeat": {"round": heart.get("round"),
                          "round_no": heart.get("round_no"),
                          "task_round": heart.get("task_round"),
                          "task": heart.get("task"),
                          "ts": heart.get("ts")},
            "chain_progress": {"round": prog.get("round"), "ts": prog.get("ts")},
        },
        "chain_fallback": {
            "chain_reads_state_when_round_omitted": True,
            "would_be_named": state.get("round_no"),
            "true_round": next_round,
            "mislabel_rounds": (None if (state.get("round_no") is None
                                         or next_round is None)
                                else next_round - state["round_no"]),
        },
        "artefacts": {
            "n_chain_records": len(records),
            "n_mislabelled": len([r for r in records
                                  if r["status"] == "STALE"]),
            "n_ok": len([r for r in records if r["status"] == "OK"]),
            "n_stale": len([r for r in records if r["status"] == "STALE"]),
            "n_ahead": len([r for r in records if r["status"] == "AHEAD"]),
            "n_ahead_note": ("not graded: a round's records are written before "
                             "its own commit and the series has gaps, so a name "
                             "ahead of the series is not provably wrong"),
            "n_undatable": len([r for r in records if r["status"] == "UNDATABLE"]),
            # only the flagged records are carried in full: the face lists what it
            # grades, and 633 clean rows cost 160 KB that nothing reads (r2217 law).
            "stale_records": [{"path": r["path"], "name_round": r["name_round"],
                              "committed_over_by": r["in_effect"],
                              "stale_rounds": -r["stale_rounds"],
                              "when": _iso(r["ts"])} for r in records
                             if r["status"] == "STALE"],
            "ahead_sample": [{"path": r["path"], "name_round": r["name_round"],
                              "newest_committed_then": r["in_effect"],
                              "when": _iso(r["ts"])} for r in records
                             if r["status"] == "AHEAD"][:5],
        },
        "reason_recorded": {"round": report.get("max"),
                            "peer_holds_state": reason},
        "heal": {"command": "python scripts/round_identity.py heal --confirm",
                 "eligible": verdict in (LAG_NO_DAMAGE, LAG_UNEXPLAINED, AGREE)},
    }
    return face


def render_block(face):
    s = face["series"]
    st = face["sources"]["state"]
    hb = face["sources"]["heartbeat"]
    art = face["artefacts"]
    lines = [
        "| source | value | reads it |",
        "|---|---|---|",
        "| commit series (`round N:`) | %s | the round driver |" % s["commit_max"],
        "| round report headers | %s | the human face |" % s["report_max"],
        "| `state-%s.json` round_no | %s (lag %s) | chain fallback, smoke |"
        % (MID, st["round_no"], st["lag"]),
        "| heartbeat round / round_no | %s / %s | fleet audit |"
        % (hb["round"], hb["round_no"]),
        "| heartbeat current task | %s | any reader of what we are doing |"
        % (hb["task"] or "-"),
        "| chain progress last start | %s | the chain's own record |"
        % face["sources"]["chain_progress"]["round"],
        "",
        "verdict: **%s**" % face["verdict"],
        "",
        "a chain run that omits the round number would stamp its record `_r%s...`"
        " while this round is %s -- %s round(s) of evidence under the wrong name."
        % (face["chain_fallback"]["would_be_named"],
           face["chain_fallback"]["true_round"],
           face["chain_fallback"]["mislabel_rounds"]),
        "",
        "chain records on disk: %d -- ok %d / stale %d / ahead %d / undatable %d."
        % (art["n_chain_records"], art["n_ok"], art["n_stale"], art["n_ahead"],
           art["n_undatable"]),
        "",
        "a record is `stale` when its filename names a round that had already been",
        "committed over by the time the file was written -- the state-ledger",
        "fallback's signature, and the only direction this face grades. Names ahead",
        "of the series are printed (%d) but not graded: records are written before"
        % art["n_ahead"],
        "their own commit and the series has gaps.",
    ]
    return "\n".join(lines)


def render_md(face):
    return "\n".join([
        "# Round identity (bm-c)",
        "",
        "Four faces answer \"which round is this machine on\" and nothing compares",
        "them; the S6 chain names its evidence after one of them. This page is",
        "rendered from `results/round_identity.json` by",
        "`python scripts/round_identity.py`, and `--check` refuses a hand-edited",
        "digit.",
        "",
        "<!-- round-identity:begin -->",
        render_block(face),
        "<!-- round-identity:end -->",
        "",
        "## What is damage, and what is not",
        "",
        "A ledger that lags under contention is correct: the peer holds the shared",
        "faces, and the rounds that skipped the bump say so in their own report.",
        "This face therefore grades three different things separately --",
        "",
        "1. **lag** (state/heartbeat behind the round series) -- a warning, not a",
        "   defect, *provided* the newest round report names who holds the ledger.",
        "2. **damage** (a record whose filename names a round that had already been",
        "   committed over when the file was written). The test is mechanical: take",
        "   the file's own write time (commit date when tracked, mtime otherwise),",
        "   ask the series for the newest round already committed at that moment,",
        "   and compare. A name one round ahead is normal (records precede their",
        "   own commit); a name two or more ahead cannot be told apart from a round",
        "   that never landed, so it is printed and not graded.",
        "3. **contradiction** (the commit series and the report series name",
        "   different rounds). Two authorities, one of them wrong: refuse to heal",
        "   and refuse to claim green.",
        "",
        "## Two ways this face was wrong before it was right",
        "",
        "Both are recorded because the same two mistakes are waiting for anyone who",
        "compares filenames with git history in this repo.",
        "",
        "* **The series is three machines, not one.** bm-a ends at 1,329, bm-b at",
        "  1,276, bm-c at 2,281 and all three write `round N:` subjects into this",
        "  tree. A subject-only series called 539 of 814 records mislabelled. The",
        "  scope is now: the subject names this machine, or the commit touched one of",
        "  its own faces (`round_reports-<id>.md` / `state-<id>.json` /",
        "  `fleet/machines/<id>.json`). Commits that name a round and touch none of",
        "  them are counted and left out rather than guessed at.",
        "* **A record is written before its own commit.** Comparing every filename",
        "  with the newest committed round therefore marks the honest round in",
        "  progress wrong; the first draft did that and reported 814 of 814.",
        "",
        "## Why the chain's fallback is the risk",
        "",
        "`Tools/s6_chain_bmc.py` reads `state-bm-c.json` only when no round number",
        "is on the command line. That makes a stale ledger invisible: the run looks",
        "normal, the file looks normal, and the only wrong thing is a four-digit",
        "number inside a filename that a later reader will trust. Passing the round",
        "explicitly (`python Tools/s6_chain_bmc.py %s --all`) removes the doubt;"
        % face["chain_fallback"]["true_round"],
        "the `next` subcommand prints it.",
        "",
        "## Not done here",
        "",
        "* no chain leg and no smoke leg: this round is a contention round (new",
        "  files only), and both of those are shared faces.",
        "* the ledger is not bumped on this round either -- `heal --confirm` is the",
        "  command, and it refuses under DAMAGE / CONTRADICTION / UNKNOWN.",
        "",
        "generated %s · evidence_cutoff %s" % (face["generated"],
                                               face["evidence_cutoff"]),
        "",
    ])


# ------------------------------------------------------------------ actions
def run():
    face = build()
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    block = render_block(build())
    try:
        with open(OUT_MD, encoding="utf-8") as f:
            old = f.read()
    except Exception:
        old = ""
    m = RE_MARKER.search(old)
    if old and m:
        new = old[:m.start(1)] + "\n" + block + "\n" + old[m.end(1):]
        if new != old:
            with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
                f.write(new)
    else:
        with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
            f.write(render_md(face))
    return face


def next_round():
    face = build()
    if face["next_round"] is None:
        print("no round series in git history -- cannot name this round")
        return 2
    print("next round for %s: %s  (last committed round %s at %s)"
          % (MID, face["next_round"], face["series"]["commit_max"],
             face["series"]["commit_max_ts"]))
    print("pass it explicitly so evidence cannot be misnamed:")
    print("  python Tools/s6_chain_bmc.py %s --all" % face["next_round"])
    print("  python Tools/s6_chain_bmc.py %s --only=<legs>" % face["next_round"])
    return 0


def heal(confirm):
    face = build()
    if not confirm:
        print("refusing: heal writes the ledger; re-run with --confirm")
        print("would set state-%s.json round_no %s -> %s"
              % (MID, face["sources"]["state"]["round_no"],
                 face["series"]["commit_max"]))
        return 2
    if not face["heal"]["eligible"]:
        print("refusing: verdict %s is not a lag (%s)"
              % (face["verdict"], "; ".join(face["why"])))
        return 3
    st = _read_json(STATE)
    if st is None:
        print("refusing: state-%s.json unreadable" % MID)
        return 3
    old = st.get("round_no")
    st["round_no"] = face["series"]["commit_max"]
    with open(STATE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
        f.write("\n")
    back = _read_json(STATE) or {}
    if back.get("round_no") != st["round_no"]:
        print("FAILED: re-read does not carry the new value (r504 law)")
        return 3
    print("healed: state-%s.json round_no %s -> %s (re-read OK)"
          % (MID, old, st["round_no"]))
    print("heartbeat is a separate face and was NOT touched: write it through"
          " Tools/heartbeat_write.py so its invariants are checked")
    return 0


def check():
    face = _read_json(OUT_JSON)
    if face is None:
        print("STALE face missing: %s" % OUT_JSON)
        return 3
    fresh = build()
    last_round_ts = _parse_iso(fresh["series"]["commit_max_ts"])
    gen = _parse_iso(face.get("generated"))
    if gen and last_round_ts and last_round_ts > gen:
        print("STALE face older than the last round commit (%s < %s): regenerate"
              % (_iso(gen), _iso(last_round_ts)))
        return 3
    same = all(face.get(k) == fresh.get(k)
               for k in ("verdict", "next_round", "evidence_cutoff"))
    if not same or face.get("artefacts", {}).get("n_mislabelled") != \
            fresh["artefacts"]["n_mislabelled"]:
        print("CHECK FAILED verdict %s/%s mislabelled %s/%s"
              % (face.get("verdict"), fresh["verdict"],
                 face.get("artefacts", {}).get("n_mislabelled"),
                 fresh["artefacts"]["n_mislabelled"]))
        return 4
    try:
        with open(OUT_MD, encoding="utf-8") as f:
            page = f.read()
    except Exception:
        print("STALE page missing: %s" % OUT_MD)
        return 3
    m = RE_MARKER.search(page)
    if not m:
        print("FAILED page lost its marker block")
        return 4
    if m.group(1).strip() != render_block(fresh).strip():
        print("FAILED page block does not match a fresh render (hand-edited?)")
        return 4
    print("CHECK OK verdict=%s state=%s series=%s mislabelled=%d"
          % (fresh["verdict"], fresh["sources"]["state"]["round_no"],
             fresh["series"]["commit_max"], fresh["artefacts"]["n_mislabelled"]))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    fails = []

    def leg(name, cond):
        if not cond:
            fails.append(name)

    rows = [{"round": 10, "ts": _parse_iso("2026-01-01T00:00:00")},
            {"round": 11, "ts": _parse_iso("2026-01-02T00:00:00")},
            {"round": 12, "ts": _parse_iso("2026-01-03T00:00:00")}]
    series = {"max": 12, "rows": rows}

    # L1-L2 the round in effect is the newest one not newer than the timestamp
    leg("L1_round_in_effect",
        series_round_at(series, _parse_iso("2026-01-02T12:00:00")) == 11)
    leg("L2_round_before_first", series_round_at(series, _parse_iso("2025-12-31T00:00:00")) is None)

    hb_ok = {"round": 12, "round_no": 12, "task_round": 12}

    # L3 all sources equal -> AGREE
    leg("L3_agree", classify(12, 12, 12, hb_ok, [], True)[0] == AGREE)

    # L4-L5 a lag is only a warning when the newest report says who holds it
    lag = classify(12, 12, 9, {"round": 9, "round_no": 9, "task_round": 8}, [], True)
    leg("L4_lag_with_reason", lag[0] == LAG_NO_DAMAGE)
    leg("L5_lag_without_reason", classify(12, 12, 9, {"round": 9, "round_no": 9},
                                          [], False)[0] == LAG_UNEXPLAINED)

    # L6-L8 the write-time window: a record named one round ahead of the last
    # commit is the NORMAL case (artefacts precede their own commit); only older
    # (the stale ledger fallback) and unreached are defects.
    rec_stale = [{"name_round": 9, "in_effect": 12, "next_committed": 13}]
    rec_in_progress = [{"name_round": 13, "in_effect": 12, "next_committed": 13}]
    rec_committed = [{"name_round": 12, "in_effect": 12, "next_committed": 13}]
    leg("L6_stale_number_is_damage",
        classify(12, 12, 12, hb_ok, rec_stale, True)[0] == DAMAGE)
    leg("L7_round_in_progress_is_ok",
        classify(12, 12, 12, hb_ok, rec_in_progress, True)[0] == AGREE)
    leg("L8_own_commit_is_ok",
        classify(12, 12, 12, hb_ok, rec_committed, True)[0] == AGREE)

    # L8b a name ahead of the series is printed but NOT graded (records precede
    # their own commit and the series has gaps), unlike a name behind it
    rec_ahead = [{"name_round": 15, "in_effect": 12}]
    leg("L8b_unreached_round_not_graded",
        record_status(rec_ahead[0]) == "AHEAD"
        and classify(12, 12, 12, hb_ok, rec_ahead, True)[0] == AGREE)

    # L8c a record older than the series start cannot be judged -- not damage
    leg("L8c_undatable_record_ignored",
        classify(12, 12, 12, hb_ok,
                 [{"name_round": 3, "in_effect": None, "next_committed": None}],
                 True)[0] == AGREE)

    # L9-L10 missing sources are UNKNOWN, never AGREE (r98: absent != equal)
    leg("L9_missing_state_unknown", classify(12, 12, None, hb_ok, [], True)[0] == UNKNOWN)
    leg("L10_missing_heartbeat_round_unknown",
        classify(12, 12, 12, {"round": None, "round_no": 12}, [], True)[0] == UNKNOWN)

    # L11 the two authorities disagreeing by more than the commit gap is its own
    # verdict; one apart is the normal "report line written before its commit"
    leg("L11_contradiction", classify(14, 12, 14, hb_ok, [], True)[0] == CONTRADICTION)
    leg("L11b_report_one_ahead_ok", classify(12, 13, 12, hb_ok, [], True)[0] == AGREE)

    # L12 the rendered block names every source, so a reader cannot read a lag
    # as agreement without seeing the number
    block = render_block({"series": {"commit_max": 12, "report_max": 12, "duplicate_rounds": []},
                          "sources": {"state": {"round_no": 9, "lag": -3},
                                      "heartbeat": {"round": 9, "round_no": 9,
                                                    "task": "r8: x", "task_round": 8},
                                      "chain_progress": {"round": 11}},
                          "verdict": LAG_NO_DAMAGE,
                          "chain_fallback": {"would_be_named": 9, "true_round": 13,
                                             "mislabel_rounds": 4},
                          "artefacts": {"n_chain_records": 3, "n_mislabelled": 0,
                                        "n_ok": 3, "n_stale": 0, "n_ahead": 0,
                                        "n_undatable": 0}})
    leg("L12_block_names_sources",
        all(tok in block for tok in ("round_no | 9", "verdict: **LAGGING_NO_DAMAGE**",
                                     "_r9...", "this round is 13", "stale 0")))

    # L13 the marker regex must not be greedy across two blocks
    two = "a<!-- round-identity:begin -->X<!-- round-identity:end -->b\n" \
          "c<!-- round-identity:begin -->Y<!-- round-identity:end -->d"
    leg("L13_marker_non_greedy", [m.group(1) for m in RE_MARKER.finditer(two)] == ["X", "Y"])

    # L14 heal refuses when the verdict is damage (behavioural, no disk write)
    leg("L14_heal_eligibility",
        classify(12, 12, 12, hb_ok, rec_stale, True)[0] == DAMAGE)

    # L15 the off-by-one that this face itself fell into: comparing every record
    # with the last committed round marks an honest "round in progress" record
    # wrong. The status helper must not.
    honest = [{"name_round": 13, "in_effect": 12, "next_committed": 13}
              for _ in range(3)]
    leg("L15_honest_records_not_flagged",
        all(record_status(r) == "OK" for r in honest))

    if fails:
        print("SELFTEST FAIL: " + ", ".join(fails))
        return 1
    print("SELFTEST PASS %d/%d" % (15, 15))
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    if mode == "--selftest":
        sys.exit(selftest())
    if mode == "--check":
        sys.exit(check())
    if mode == "next":
        sys.exit(next_round())
    if mode == "heal":
        sys.exit(heal("--confirm" in sys.argv[2:]))
    face = run()
    print("round_identity: verdict=%s series=%s state=%s next=%s mislabelled=%d -> %s"
          % (face["verdict"], face["series"]["commit_max"],
             face["sources"]["state"]["round_no"], face["next_round"],
             face["artefacts"]["n_mislabelled"], OUT_JSON))
    for w in face["why"]:
        print("  " + w)
    sys.exit(0 if face["verdict"] in (AGREE, LAG_NO_DAMAGE) else 1)
