"""The other half of the chain: legs that have no writer to buy.

r2841 priced the 317 writer legs (a leg whose check never says STALE freezes its face
the day its input moves, because `run_leg` only pays a rebuild on that word).  The
chain has 579 legs -- the remaining 262 are check-only.  They have no refresh command
at all, so the writer contract cannot apply to them and nothing has ever asked what
happens when one of them goes red.

It happens silently.  A check-only leg that says "the panel advanced past the bar this
face was priced on" can never be paid; it stays red until a human re-derives the face
by hand.  Worse, the same leg may describe the move with words like behind / moved /
advanced / drift, so a reader of the chain record sees a red leg and no reason.

The question this face answers, for the 262 legs nobody has priced:

  how many are red right now, and of those, how many are red for a reason a writer
  would have fixed (STALE_UNPAYABLE) versus a reason that is a real defect
  (DEFECT_RED, "inconsistent") versus a red nobody can name (UNEXPLAINED_RED)?

Readings:

  n_checkonly        check-only legs on the chain
  n_probed           of those, how many this sweep actually ran (a budget cut is
                     INCOMPLETE, never a reading)
  STALE_UNPAYABLE    red + the word the chain pays on -- nobody can pay it
  SOURCE_BLOCKED     red + the source refused (SOURCE_DOWN / conn-fuse / circuit open)
                     -- named, and rebuilding it is not the repair (r2842)
  SILENT_FREEZE      red + describes a move (behind/moved/advanced/drift) without
                     the word -- the r2159 family, on a leg with no writer at all
  DEFECT_RED         red + "inconsistent" -- a genuine disagreement, correctly red
  UNEXPLAINED_RED    red + none of the above -- a red with no name

Verdicts (priority order):

  CHECKONLY_DEFECTS_PRESENT     at least one red is a genuine defect
  CHECKONLY_STALE_UNPAYABLE     at least one red names staleness and has no writer
  CHECKONLY_SOURCE_BLOCKED      at least one red names a source outage
  CHECKONLY_FREEZES_PRESENT     at least one red describes a move and cannot heal
  CHECKONLY_UNEXPLAINED_REDS    at least one red names nothing
  INCOMPLETE_SWEEP              the budget cut the sweep; reds below are the probed
                                subset only (rerun the same command to continue)
  CHECKONLY_NO_FREEZE_TODAY     every check-only leg is green right now

Usage:
    python scripts/chain_contract_checkonly_audit.py run [--budget-sec N]
    python scripts/chain_contract_checkonly_audit.py --check
    python scripts/chain_contract_checkonly_audit.py --selftest

The sweep is resumable: every reading is on disk before the next one starts, keyed by
the chain table digest so a leg that became a different script is re-probed (r1934).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHAIN = os.path.join("Tools", "s6_chain_bmc.py")
OUT_JSON = os.path.join(ROOT, "results", "chain_contract_checkonly_audit.json")
OUT_MD = os.path.join(ROOT, "research", "CHAIN_CONTRACT_CHECKONLY_AUDIT.md")
PROGRESS_JSON = os.path.join(ROOT, "results", "_checkonly_audit_progress.json")

# The writer audit is the single source for "how a leg is read off the chain": the
# LEGS table parser, the script resolver, the digest, the probe and the chain's own
# per-leg budgets.  Re-implementing any of them here would make the two faces disagree
# about the same table the day one of them changes.
sys.path.insert(0, HERE)
import chain_contract_word_audit as wa  # noqa: E402

CONTRACT = wa.CONTRACT
DRIFT_WORDS = wa.DRIFT_WORDS
PROBE_CAP = wa.PROBE_CAP          # one leg may eat at most this much of a sweep budget

# r2842: a source outage is a named red of its own.  The vocabulary in wa covers the two
# words the chain acts on (stale, face missing) and the words a face uses when it
# describes a move; it has no word for "the vendor refused", which is why a legitimately
# blocked lane was being reported as a red nobody can name.
SOURCE_WORDS = ("source_down", "source down", "source blocked", "source-blocked",
                "source-failure", "source failure", "circuit open", "conn-fuse")


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def scan_checkonly(root=ROOT, chain=CHAIN):
    """Every leg with no writer: the population nobody has priced."""
    path = os.path.join(root, chain)
    legs = wa.legs_from(_read(path))
    if legs is None:
        return {"ok": False, "why": "no LEGS table in %s" % chain}
    rows, n_writer = [], 0
    for leg in legs:
        name = leg[0]
        chk = leg[1] if len(leg) > 1 else None
        run_cmd = leg[2] if len(leg) > 2 else None
        if run_cmd:
            n_writer += 1
            continue                     # writer legs belong to the r2841 face
        rel = wa.script_of(chk)
        row = {"leg": name, "script": rel, "check_cmd": chk}
        if not rel:
            row["why"] = "no script in the check command"
        elif not os.path.exists(os.path.join(root, rel)):
            row["why"] = "script not on disk"
        else:
            text = _read(os.path.join(root, rel))
            row["script_sha256"] = _digest(os.path.join(root, rel))
            row["contract_in_source"] = wa.speaks_contract(text)
            row["drift_words"] = wa.drift_words(text)
        rows.append(row)
    return {"ok": True, "n_legs": len(legs), "n_writer_legs": n_writer,
            "chain_sha256": _digest(path), "rows": rows}


def classify_checkonly(rc, text):
    """A red with no writer has exactly one honest name.

    A timeout says nothing about the script: it says the reader gave up (UNPROBED).
    INCONSISTENT is a genuine defect and stays red on purpose (r1345) -- naming it
    STALE would buy a rebuild that erases the disagreement.

    SOURCE_BLOCKED is the fourth kind (r2842): the leg is behind because the *source*
    refused, and rebuilding a panel the vendor will not serve is not a repair.  It is
    named, not unexplained -- mixing it into UNEXPLAINED_RED sends someone to rewrite a
    face whose only defect is that the vendor is down (r2594: three refusals are not a
    closed source, but a named outage is still not our bug).
    """
    low = text.lower()
    if rc == 0:
        return "CURRENT"
    if rc == 124:
        return "UNPROBED_TIMEOUT"
    if "inconsistent" in low:
        return "DEFECT_RED"
    # The payable word wins: a leg that both names staleness and names the source is
    # actionable, and dropping it into SOURCE_BLOCKED would hide a rebuild we owe.
    if any(w in low for w in CONTRACT):
        return "STALE_UNPAYABLE"
    if any(w in low for w in SOURCE_WORDS):
        return "SOURCE_BLOCKED"
    if any(w in low for w in DRIFT_WORDS):
        return "SILENT_FREEZE"
    return "UNEXPLAINED_RED"


RED_STATES = ("DEFECT_RED", "STALE_UNPAYABLE", "SOURCE_BLOCKED", "SILENT_FREEZE",
              "UNEXPLAINED_RED")

# The verdict is read off the red kinds, in the order a reader must act on them.  The
# names are spelled out rather than derived from the state word, because "DEFECT_RED" +
# "S" is not a sentence anybody reads twice (r2811: a verdict that exists only by string
# arithmetic cannot be grepped for).
VERDICT_BY_STATE = {
    "DEFECT_RED": "CHECKONLY_DEFECTS_PRESENT",
    "STALE_UNPAYABLE": "CHECKONLY_STALE_UNPAYABLE",
    "SOURCE_BLOCKED": "CHECKONLY_SOURCE_BLOCKED",
    "SILENT_FREEZE": "CHECKONLY_FREEZES_PRESENT",
    "UNEXPLAINED_RED": "CHECKONLY_UNEXPLAINED_REDS",
}


def verdict_of(rows, incomplete=False):
    """Red kinds in the order a reader must act: defect, unpayable, freeze, unnamed."""
    if incomplete:
        return "INCOMPLETE_SWEEP"
    for state in RED_STATES:
        if any(r.get("state") == state for r in rows):
            return VERDICT_BY_STATE[state]
    return "CHECKONLY_NO_FREEZE_TODAY"


def classifier_fingerprint():
    """The ruler itself, so a cached reading cannot outlive the rules that made it.

    r1934 keys a cached reading on the script it measured and on the chain table; the
    reading is produced by THIS classifier.  r2843 is the case in point -- SOURCE_WORDS
    was added in r2842, `lane_source_truth` re-probes as SOURCE_BLOCKED today, and the
    sweep still published UNEXPLAINED_RED for it because nothing in the cache key had
    changed.  A red that has a name must not keep its old nameless reading.
    """
    import inspect
    parts = [repr(tuple(CONTRACT)), repr(tuple(DRIFT_WORDS)), repr(tuple(SOURCE_WORDS))]
    try:
        parts.append(inspect.getsource(classify_checkonly))
    except (OSError, TypeError):
        parts.append(classify_checkonly.__doc__ or "")
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()


def _load_progress(path, chain_sha, classifier_sha=None):
    if not path or not os.path.exists(path):
        return {}
    try:
        d = json.load(open(path, "r", encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    if d.get("chain_sha256") != chain_sha:
        return {}                        # r1934: a reading under another table proves nothing
    if classifier_sha is not None and d.get("classifier_sha256") != classifier_sha:
        return {}                        # r2843: a reading under another ruler proves nothing
    return {k: v for k, v in (d.get("probed") or {}).items() if isinstance(v, dict)}


def _save_progress(path, chain_sha, probed, classifier_sha=None):
    if not path:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    doc = {"chain_sha256": chain_sha, "saved": _now_iso(), "probed": probed}
    if classifier_sha is not None:
        doc["classifier_sha256"] = classifier_sha
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _evidence_cutoff(root, chain_sha_rows):
    """Newest source mtime the sweep read, so the face says what world it describes."""
    newest = 0.0
    for rel in chain_sha_rows:
        full = os.path.join(root, rel)
        try:
            newest = max(newest, os.path.getmtime(full))
        except OSError:
            continue
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(newest)) if newest else None


def run(root=ROOT, chain=CHAIN, budget_sec=None, progress=PROGRESS_JSON,
        out_json=OUT_JSON, out_md=OUT_MD, quiet=False):
    s = scan_checkonly(root, chain)
    if not s.get("ok"):
        print(json.dumps(s, ensure_ascii=False))
        return 2
    t0 = time.time()
    deadline = (time.monotonic() + float(budget_sec)) if budget_sec is not None else None
    per_leg, default_tb = wa.budgets_from(_read(os.path.join(root, chain)))
    rows = [dict(r) for r in s["rows"]]
    _fp = classifier_fingerprint()
    probed = _load_progress(progress, s["chain_sha256"], classifier_sha=_fp)
    resumed = 0
    incomplete = False
    for i, row in enumerate(rows, 1):
        cmd = list(row.get("check_cmd") or [])
        _script = row.get("script") or wa.script_of(cmd)
        _full = os.path.join(root, _script) if _script else None
        _sd = _digest(_full) if (_full and os.path.exists(_full)) else None
        if not cmd:
            row["state"] = "NO_CHECK_COMMAND"
            continue
        _prev = probed.get(row["leg"])
        reuse = bool(_prev and _prev.get("check_cmd") == cmd
                     and _prev.get("script_digest") == _sd
                     and _prev.get("budget") is not None)
        _left = None
        if deadline is not None:
            _left = deadline - time.monotonic()
            if _left <= 0:
                incomplete = True
                break
        if reuse and _prev.get("state") == "UNPROBED_TIMEOUT":
            _att = int(_prev.get("attempts") or 0)
            _exhausted = _att >= wa.MAX_PROBE_ATTEMPTS - 1
            _room = _left is None or _left > 2 * float(_prev.get("budget") or 0)
            if not _exhausted and _room:
                reuse = False            # r2845: a wall is climbed, not printed again
        if reuse:
            row.update({k: _prev[k] for k in ("state", "rc", "first_line", "secs")
                        if k in _prev})
            resumed += 1
            continue
        _tb = per_leg.get(row["leg"], default_tb)
        _attempts = int(_prev.get("attempts") or 0) if _prev else 0
        if _prev and _prev.get("state") == "UNPROBED_TIMEOUT":
            _attempts += 1
        _cap = wa.ladder_budget(_tb, _attempts)       # 75 -> 150 -> 300 -> 600 -> 900
        _probe_tb = _cap if _left is None else min(_cap, max(1.0, _left))
        _t0_leg = time.time()
        rc, first, text = wa.probe(cmd, timeout=_probe_tb, cwd=root)
        _secs = round(time.time() - _t0_leg, 1)
        row["state"] = classify_checkonly(rc, text)
        row["rc"] = rc
        row["secs"] = _secs
        row["first_line"] = first[:300]
        if row["state"] == "UNPROBED_TIMEOUT":
            row["first_line"] = ("TIMEOUT after %ds (attempt %d of %d)"
                                 % (_probe_tb, _attempts + 1, wa.MAX_PROBE_ATTEMPTS))
        probed[row["leg"]] = {"state": row["state"], "rc": rc,
                              "first_line": row["first_line"],
                              "check_cmd": cmd, "script_digest": _sd,
                              "budget": _probe_tb, "attempts": _attempts,
                              "secs": _secs}
        _save_progress(progress, s["chain_sha256"], probed, classifier_sha=_fp)
        if not quiet:
            print("PROGRESS %d/%d %-40s %s" % (i, len(rows), row["leg"], row["state"]),
                  flush=True)
    state = verdict_of(rows, incomplete=incomplete)
    n_red = len([r for r in rows if r.get("state") in RED_STATES])
    out = {
        "artifact": "chain_contract_checkonly_audit",
        "face": "results/chain_contract_checkonly_audit.json",
        "script": "scripts/chain_contract_checkonly_audit.py",
        "generated": _now_iso(),
        "evidence_cutoff": _evidence_cutoff(
            root, [chain] + [r.get("script") for r in rows if r.get("script")]),
        "contract": {"word": "stale / face missing",
                     "source": "Tools/s6_chain_bmc.py::run_leg::_repairable",
                     "why": "a check-only leg has no refresh command: the word cannot pay"},
        "chain": chain,
        "chain_sha256": s["chain_sha256"],
        "classifier_sha256": _fp,
        "n_legs": s["n_legs"],
        "n_writer_legs": s["n_writer_legs"],
        "n_checkonly": len(rows),
        "n_probed": len([r for r in rows if r.get("state")]),
        "n_red": n_red,
        "resumed": resumed,
        "budget_sec": budget_sec,
        "incomplete": bool(incomplete),
        "n_unprobed_timeout": len([r for r in rows
                                   if r.get("state") == "UNPROBED_TIMEOUT"]),
        "n_source_blocked": len([r for r in rows if r.get("state") == "SOURCE_BLOCKED"]),
        "verdict": state,
        "elapsed_sec": round(time.time() - t0, 1),
        "rows": rows,
    }
    os.makedirs(os.path.dirname(out_json) or ".", exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("verdict", "n_checkonly", "n_probed", "n_red",
                                          "incomplete", "elapsed_sec")},
                     ensure_ascii=False))
    render_md(out, out_md)
    return 3 if incomplete else 0


def _rows_md(rows):
    L = ["| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |", "|---|---|---|---|---|"]
    order = {s: i for i, s in enumerate(RED_STATES)}
    for r in sorted(rows, key=lambda x: (order.get(x.get("state"), 99),
                                         x.get("leg") or "")):
        L.append("| %s | `%s` | %s | %s | %s |" % (
            r.get("leg"), r.get("script") or "-", r.get("state") or "-",
            ", ".join(r.get("drift_words") or []) or "（一个都没有）",
            (r.get("first_line") or "").replace("|", "/")[:120] or "-"))
    return L


def render_md(out, out_md=OUT_MD):
    counts = {s: len([r for r in out["rows"] if r.get("state") == s]) for s in RED_STATES}
    L = ["# 没有写者的那一半链腿\n"]
    L.append("> 生成 %s ｜ 链 `%s` ｜ %d 腿 / %d 条带写者 / **%d 条只有检查**\n"
             % (out.get("generated"), out.get("chain"), out.get("n_legs"),
                out.get("n_writer_legs"), out.get("n_checkonly")))
    L.append("## 一句话\n")
    L.append("r2841 只量了带写者的 317 条腿：写者只在探针印出 **STALE** 时才被买（r1934/r1850）。"
             "剩下 %d 条腿**没有写者**——它们红了就没有任何人能被买，面会一直红到有人手动重生。"
             "这张面第一次给这半条链定价。\n" % out.get("n_checkonly"))
    L.append("读数：**%d 条只有检查的腿里，%d 条今天红着**（STALE_UNPAYABLE %d ／ SOURCE_BLOCKED %d ／ "
             "SILENT_FREEZE %d ／ DEFECT_RED %d ／ UNEXPLAINED_RED %d），%d 条未探到。判词 **%s**。\n"
             % (out.get("n_checkonly"), out.get("n_red"),
                counts["STALE_UNPAYABLE"], counts["SOURCE_BLOCKED"], counts["SILENT_FREEZE"],
                counts["DEFECT_RED"], counts["UNEXPLAINED_RED"],
                out.get("n_unprobed_timeout"), out.get("verdict")))
    L.append("## 逐腿\n")
    L.extend(_rows_md(out.get("rows") or []))
    L.append("")
    L.append("## 这张面不回答什么\n")
    L.append("- 它不判这些面算得对不对：`CURRENT` 只说明此刻是绿的。\n")
    L.append("- 它不替你决定「该给哪条腿补写者」：`STALE_UNPAYABLE` 只说明这条腿的检查"
             "已经会描述上游移动，缺的是一条 `run` 命令；`SILENT_FREEZE` 连词都没有。\n")
    L.append("- 一次被预算截断的扫是 `INCOMPLETE_SWEEP`，红名单只覆盖已探子集"
             "（进度在 `results/_checkonly_audit_progress.json`，重跑同一条命令继续）。\n")
    L.append("复现：`python scripts\\chain_contract_checkonly_audit.py run`"
             "（可续跑，约 %ss）；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。\n"
             % (out.get("elapsed_sec")))
    os.makedirs(os.path.dirname(out_md) or ".", exist_ok=True)
    with open(out_md, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    return out_md


def check(root=ROOT, chain=CHAIN, out_json=OUT_JSON):
    """Static re-derivation plus a digest gate on the live column."""
    if not os.path.exists(out_json):
        print(json.dumps({"ok": False, "problems": ["face missing"]}, ensure_ascii=False))
        return 2
    pub = json.load(open(out_json, "r", encoding="utf-8"))
    s = scan_checkonly(root, chain)
    if not s.get("ok"):
        print(json.dumps({"ok": False, "problems": [s.get("why")]}, ensure_ascii=False))
        return 1
    moved, problems = [], []
    if pub.get("chain_sha256") != s["chain_sha256"]:
        moved.append("the chain's leg table changed since this face was written")
    for key in ("n_legs", "n_writer_legs"):
        if pub.get(key) != s[key]:
            problems.append("%s re-derives to %s, face says %s" % (key, s[key], pub.get(key)))
    want = sorted(r["leg"] for r in s["rows"])
    got = sorted(r.get("leg") or "" for r in (pub.get("rows") or []))
    departed = sorted(set(got) - set(want))
    arrived = sorted(set(want) - set(got))
    if departed or arrived:
        moved.append("the check-only population moved: left [%s], joined [%s]"
                     % (", ".join(departed) or "-", ", ".join(arrived) or "-"))
    elif int(pub.get("n_checkonly") or 0) != len(s["rows"]):
        problems.append("n_checkonly re-derives to %d, face says %s"
                        % (len(s["rows"]), pub.get("n_checkonly")))
    cur = {r["leg"]: r.get("script_sha256") for r in s["rows"]}
    for row in (pub.get("rows") or []):
        if row.get("script") and cur.get(row["leg"]) and \
                row.get("script_sha256") != cur.get(row["leg"]):
            moved.append("the check script of leg %s changed since its live reading"
                         % row["leg"])
    # A face whose whole claim is "what each script prints when it runs" is unknown the
    # moment a script digest moves -- the chain must pay the sweep again, not read old rows.
    if moved:
        problems = ["STALE " + m for m in moved] + (
            ["these moved with the sources: " + " | ".join(problems)] if problems else [])
    elif problems:
        problems = ["CHECK FAILED " + p for p in problems]
    if pub.get("incomplete") and not problems:
        problems = ["STALE the published sweep is INCOMPLETE (%d of %d legs probed); "
                    "rerun run to continue" % (pub.get("n_probed"), pub.get("n_checkonly"))]
    print(json.dumps({"ok": not problems, "problems": problems, "verdict": pub.get("verdict"),
                      "n_red": pub.get("n_red"), "n_probed": pub.get("n_probed"),
                      "n_checkonly": pub.get("n_checkonly")}, ensure_ascii=False))
    return 0 if not problems else 1


# ---------------------------------------------------------------- selftest

def selftest():
    import tempfile
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append({"leg": name, "pass": True})
        except AssertionError as exc:
            legs.append({"leg": name, "pass": False, "why": str(exc)})

    def eq(a, b, why=""):
        assert a == b, "%r != %r %s" % (a, b, why)

    leg("rc 0 is CURRENT", lambda: eq(classify_checkonly(0, "CHECK OK"), "CURRENT"))
    leg("a timeout is UNPROBED, not red",
        lambda: eq(classify_checkonly(124, "TIMEOUT after 75s"), "UNPROBED_TIMEOUT"))
    leg("inconsistent stays a DEFECT (r1345: never buys a rebuild)",
        lambda: eq(classify_checkonly(2, "face is inconsistent: control arm does not "
                                         "reproduce the cell"), "DEFECT_RED"))
    leg("the chain's own word is STALE_UNPAYABLE when there is no writer",
        lambda: eq(classify_checkonly(3, "STALE: inputs moved"), "STALE_UNPAYABLE"))
    leg("a move described without the word is a SILENT_FREEZE",
        lambda: eq(classify_checkonly(3, "panel advanced past the bar this face was "
                                         "priced on"), "SILENT_FREEZE"))
    leg("a red naming nothing is UNEXPLAINED_RED",
        lambda: eq(classify_checkonly(1, "Traceback: boom"), "UNEXPLAINED_RED"))
    # r2842: a source outage is a named red.  Read the real lane_source_truth line that
    # the sweep mislabelled as UNEXPLAINED_RED so the fix is pinned to the actual words.
    leg("a source outage is SOURCE_BLOCKED, not a red without a name",
        lambda: eq(classify_checkonly(
            3, "moneyflow  SOURCE_DOWN  panel_tail=2026-11-20 expected=2026-12-11 "
               "files=40/5228 log_fail=33/40\n why: panel tail 2026-11-20 < expected "
               "2026-12-11 and 33 of 40 logged lines are source-failure verbs"),
            "SOURCE_BLOCKED"))
    leg("a leg that names staleness AND the source still owes a rebuild (STALE wins)",
        lambda: eq(classify_checkonly(3, "STALE: panel moved; source_down last pass"),
                   "STALE_UNPAYABLE"))
    leg("verdict: source-blocked alone",
        lambda: eq(verdict_of([{"state": "SOURCE_BLOCKED"}]),
                   "CHECKONLY_SOURCE_BLOCKED"))
    leg("verdict: unpayable outranks source-blocked (a rebuild we owe comes first)",
        lambda: eq(verdict_of([{"state": "SOURCE_BLOCKED"}, {"state": "STALE_UNPAYABLE"}]),
                   "CHECKONLY_STALE_UNPAYABLE"))
    leg("verdict: defects outrank unpayable outrank freeze",
        lambda: eq(verdict_of([{"state": "SILENT_FREEZE"}, {"state": "DEFECT_RED"}]),
                   "CHECKONLY_DEFECTS_PRESENT"))
    leg("verdict: unpayable alone",
        lambda: eq(verdict_of([{"state": "STALE_UNPAYABLE"}]), "CHECKONLY_STALE_UNPAYABLE"))
    leg("verdict: all green",
        lambda: eq(verdict_of([{"state": "CURRENT"}]), "CHECKONLY_NO_FREEZE_TODAY"))
    leg("verdict: an unfinished sweep is INCOMPLETE, never a red list",
        lambda: eq(verdict_of([{"state": "CURRENT"}], incomplete=True), "INCOMPLETE_SWEEP"))

    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "scripts"))
        os.makedirs(os.path.join(td, "Tools"))
        # A fixture chain: one writer leg (must be excluded) and two check-only legs.
        chain_src = (
            "LEGS = [\n"
            "    ('writer_leg', ['python', 'scripts/w.py', 'check'], "
            "['python', 'scripts/w.py', 'run']),\n"
            "    ('stale_only', ['python', 'scripts/stale_only.py', 'check']),\n"
            "    ('defect_only', ['python', 'scripts/defect_only.py', 'check']),\n"
            "]\n"
            "DEFAULT_LEG_TIMEOUT = 30\n"
            "LEG_TIMEOUT = {}\n")
        open(os.path.join(td, "Tools", "s6_chain_bmc.py"), "w",
             encoding="utf-8").write(chain_src)
        open(os.path.join(td, "scripts", "w.py"), "w", encoding="utf-8").write(
            "print('CHECK OK')\n")
        open(os.path.join(td, "scripts", "stale_only.py"), "w",
             encoding="utf-8").write(
                 "import sys\nprint('STALE: the panel moved')\nsys.exit(3)\n")
        open(os.path.join(td, "scripts", "defect_only.py"), "w",
             encoding="utf-8").write(
                 "import sys\nprint('face is inconsistent: two counts disagree')\nsys.exit(2)\n")

        s = scan_checkonly(td, os.path.join("Tools", "s6_chain_bmc.py"))
        leg("scan excludes writer legs and keeps both check-only legs",
            lambda: eq(sorted(r["leg"] for r in s["rows"]), ["defect_only", "stale_only"]))
        leg("scan counts the writer population honestly",
            lambda: eq((s["n_legs"], s["n_writer_legs"]), (3, 1)))

        outj = os.path.join(td, "face.json")
        outm = os.path.join(td, "face.md")
        prog = os.path.join(td, "progress.json")
        rc = run(td, os.path.join("Tools", "s6_chain_bmc.py"), budget_sec=None,
                 progress=prog, out_json=outj, out_md=outm, quiet=True)
        leg("run completes and writes the face", lambda: eq(rc, 0))
        face = json.load(open(outj, encoding="utf-8"))
        leg("the sweep names the unpayable leg",
            lambda: eq({r["leg"]: r["state"] for r in face["rows"]},
                       {"stale_only": "STALE_UNPAYABLE",
                        "defect_only": "DEFECT_RED"}))
        leg("verdict puts the genuine defect first",
            lambda: eq(face["verdict"], "CHECKONLY_DEFECTS_PRESENT"))
        leg("check() re-derives the same face",
            lambda: eq(check(td, os.path.join("Tools", "s6_chain_bmc.py"), outj), 0))

        # A script that changes after its reading must make the live column STALE.
        open(os.path.join(td, "scripts", "stale_only.py"), "a", encoding="utf-8").write(
            "# moved\n")
        leg("a moved script digest makes the face STALE",
            lambda: eq(check(td, os.path.join("Tools", "s6_chain_bmc.py"), outj), 1))

        # r2843: the cache key includes the ruler.  Same ruler -> resumed reading is
        # reused; a different classifier digest -> every old reading is re-probed.
        outj3 = os.path.join(td, "face3.json")
        run(td, os.path.join("Tools", "s6_chain_bmc.py"), budget_sec=None,
            progress=prog, out_json=outj3, out_md=outm, quiet=True)
        face3 = json.load(open(outj3, encoding="utf-8"))
        leg("same ruler reuses every unchanged leg's reading (only the moved script re-probes)",
            lambda: eq((face3["resumed"], face3["n_probed"]), (1, 2)))
        doc = json.load(open(prog, encoding="utf-8"))
        leg("the progress face publishes the ruler it was read with",
            lambda: eq(doc.get("classifier_sha256"), classifier_fingerprint()))
        doc["classifier_sha256"] = "0" * 64
        json.dump(doc, open(prog, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        outj4 = os.path.join(td, "face4.json")
        run(td, os.path.join("Tools", "s6_chain_bmc.py"), budget_sec=None,
            progress=prog, out_json=outj4, out_md=outm, quiet=True)
        face4 = json.load(open(outj4, encoding="utf-8"))
        leg("a different ruler re-probes every leg instead of trusting old words",
            lambda: eq((face4["resumed"], face4["n_probed"]), (0, 2)))

        # r2845: the rung a timed-out leg climbs must be able to pass the ceiling that cut
        # it.  The r2840 climb was `min(_tb, max(PROBE_CAP, prev*2))`, i.e. exactly
        # PROBE_CAP for a leg whose declared budget is the 900s default -- the wall was its
        # own ceiling, so the same 8 legs time out in every sweep forever.
        leg("the ladder climbs past the first ceiling up to the leg's declared budget",
            lambda: eq([wa.ladder_budget(900, k) for k in range(5)],
                       [120.0, 240.0, 480.0, 900.0, 900.0]))
        leg("the ladder never exceeds a leg whose declared budget is smaller",
            lambda: eq(wa.ladder_budget(60, 3), 60.0))

        # And the climb has to happen: a cached timeout must be re-probed, not re-printed,
        # when the sweep has no total budget (the old rule only retried when a deadline
        # existed, so `run` on its own kept publishing yesterday's wall).
        prog5 = os.path.join(td, "p5.json")
        run(td, os.path.join("Tools", "s6_chain_bmc.py"), budget_sec=None,
            progress=prog5, out_json=os.path.join(td, "face5a.json"), out_md=outm,
            quiet=True)
        doc = json.load(open(prog5, encoding="utf-8"))
        doc["probed"]["defect_only"] = {
            "state": "UNPROBED_TIMEOUT", "rc": 124, "first_line": "TIMEOUT after 75s",
            "check_cmd": ["python", "scripts/defect_only.py", "check"],
            "script_digest": _digest(os.path.join(td, "scripts", "defect_only.py")),
            "budget": 75.0, "attempts": 0}
        json.dump(doc, open(prog5, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        outj5 = os.path.join(td, "face5.json")
        run(td, os.path.join("Tools", "s6_chain_bmc.py"), budget_sec=None,
            progress=prog5, out_json=outj5, out_md=outm, quiet=True)
        face5 = json.load(open(outj5, encoding="utf-8"))
        leg("a cached timeout is climbed, not reprinted, even without a sweep budget",
            lambda: eq({r["leg"]: r["state"] for r in face5["rows"]}["defect_only"],
                       "DEFECT_RED"))

        # A budget of zero must publish INCOMPLETE, never a partial red list.
        outj2 = os.path.join(td, "face2.json")
        rc2 = run(td, os.path.join("Tools", "s6_chain_bmc.py"), budget_sec=0,
                  progress=os.path.join(td, "p2.json"), out_json=outj2, out_md=outm,
                  quiet=True)
        face2 = json.load(open(outj2, encoding="utf-8"))
        leg("a zero budget publishes INCOMPLETE with exit 3",
            lambda: eq((rc2, face2["verdict"]), (3, "INCOMPLETE_SWEEP")))
        leg("an INCOMPLETE face is STALE, so the chain pays the sweep again",
            lambda: eq(check(td, os.path.join("Tools", "s6_chain_bmc.py"), outj2), 1))

    n_pass = sum(1 for l in legs if l["pass"])
    print(json.dumps({"selftest": "chain_contract_checkonly_audit",
                      "pass": n_pass, "total": len(legs),
                      "legs": legs}, ensure_ascii=False, indent=1))
    return 0 if n_pass == len(legs) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--budget-sec", type=float, default=None)
    ap.add_argument("--progress", default=PROGRESS_JSON)
    ap.add_argument("--no-progress", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.check:
        return check()
    return run(budget_sec=args.budget_sec,
               progress=None if args.no_progress else args.progress)


if __name__ == "__main__":
    sys.exit(main())
