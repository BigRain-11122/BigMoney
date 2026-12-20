"""Which chain legs can never heal themselves?

The S6 chain pays a leg's writer only when that leg's own probe prints the literal word
STALE (or "face missing") -- `run_leg` in Tools/s6_chain_bmc.py:

    _repairable = ("stale" in text.lower() or "face missing" in text.lower())
    if rc != 0 and refresh and _repairable:   # ... pay the rebuild
    # INCONSISTENT stays red on purpose: paying a rebuild would make red go away

That contract is right (r1934/r1850).  Its consequence is mechanical: a leg whose check
describes a moved upstream with words like "behind", "moved" or "advanced" but never says
STALE is a *permanent* red -- no writer is ever bought, the face freezes on an old bar, and
the only way it turns green is a human running the writer by hand.  r2159 found three of
these by hand (ticket_band, cash_roll_today, k_grid) and fixed them; this face asks how
many are left, and which of them are red right now.

Readings:

  candidates        legs that declare a writer but whose check source never says the word
  red now           of those, the ones failing on this tree today (a frozen face)
  says it moved     candidates whose source does describe a move (behind/moved/advanced/
                    drift) -- the ones that look like drift to a reader but not to the chain

Verdict:

  PERMANENT_REDS_PRESENT   at least one writer leg is red today and cannot pay for itself
  NO_PERMANENT_RED         every red writer leg can pay for its own rebuild
  STRUCTURAL_RISK_ONLY     nothing is red, but N legs would freeze the day their input moves

Usage:
    python scripts/chain_contract_word_audit.py run
    python scripts/chain_contract_word_audit.py --check
    python scripts/chain_contract_word_audit.py --selftest

`run` executes only the candidate checks (never the 110 legs that already speak the
contract), so it is bounded by the size of the defect.  `check` re-reads the chain source
and the candidate scripts (static, ~0.2s) and calls the stored live rows STALE as soon as
one of those scripts or the chain table changes -- the live column is only as fresh as the
digests it prints.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAIN = os.path.join("Tools", "s6_chain_bmc.py")
OUT_JSON = os.path.join(ROOT, "results", "chain_contract_word_audit.json")
OUT_MD = os.path.join(ROOT, "research", "CHAIN_CONTRACT_WORD_AUDIT.md")

CONTRACT = ("stale", "face missing")
DRIFT_WORDS = ("behind", "moved", "advanced", "drift", "changed")
CHECK_TIMEOUT = 60    # r2159: a deep sweep of 134 legs is unbounded at 180s -- the first
                      # deep run sat past 11 minutes on slow checks and was killed by hand
PROBE_CAP = 120       # r2840: one leg may eat at most this much of a round's budget, or a
                      # single 900s writer starves the 200 legs nobody has looked at yet
                      # r2845: 75 sat inside the measured spread of legitimate checks
                      # (eight legs: 64.2s / 65.3 / 65.9 / 68.3 / 70.1 / 77.7 / ...), so
                      # the wall cut legs that were merely slow and the face called the
                      # result "nobody can probe it" -- a coin flip is not a finding.
MAX_PROBE_ATTEMPTS = 4  # r2845: 120 -> 240 -> 480 -> 900, then the wall is the answer
PROGRESS_JSON = os.path.join(ROOT, "results", "_word_audit_progress.json")


def _load_progress(path, chain_sha):
    """Readings already taken on this exact leg table, so a killed sweep is not re-paid.

    r2840: the first --deep attempt (r2839) ran 5 minutes inline, got cancelled with the
    tool call, and left two empty logs -- 317 probes paid for nothing.  A sweep is only
    resumable if every reading is on disk before the next one starts, and if a reading
    taken against a different LEGS table is thrown away (the leg may now be a different
    script -- r1934: a digest that predates its source proves nothing).
    """
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError):
        return {}
    if d.get("chain_sha256") != chain_sha:
        return {}
    # A reading taken under the old flat 60s ceiling says "timed out", not "carries no
    # word" -- keep it out so the leg is re-probed with its own budget.  Real readings
    # (rc != 124) do not depend on the ceiling and stay reusable.
    return {k: v for k, v in (d.get("probed") or {}).items()
            if isinstance(v, dict) and (v.get("rc") != 124 or v.get("budget") is not None)}


def _save_progress(path, chain_sha, probed):
    """Atomic: the file a later run reads is never a half-written one."""
    if not path:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"chain_sha256": chain_sha,
                   "saved": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                   "probed": probed}, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def legs_from(src_text):
    """The chain's LEGS table, read as data (no import: importing would run the chain)."""
    tree = ast.parse(src_text)
    for node in tree.body:
        targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
        if node.__class__.__name__ in ("Assign", "AnnAssign") and \
                any(getattr(t, "id", None) == "LEGS" for t in targets if t is not None):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                return None
    return None


def script_of(cmd):
    for arg in cmd or []:
        if isinstance(arg, str) and arg.endswith(".py"):
            return arg.replace("\\", "/")
    return None


def speaks_contract(script_text):
    low = script_text.lower()
    return any(w in low for w in CONTRACT)


def drift_words(script_text):
    low = script_text.lower()
    return [w for w in DRIFT_WORDS if w in low]


def check_shaped(cmd):
    """Does this leg's "check" command actually ask for a check? (r2847)

    `etf_book_k_gap` listed its writer as its own check (`python scripts/etf_book_k_gap.py`),
    so the chain never had a probe at all: the leg could only answer by rewriting, and the
    words its `check()` branch prints were unreachable from the chain.  A text-level word
    scan catches that leg today, but the same blind spot would hide behind any `stale`
    string that lives on a branch the chain never calls -- so the predicate is named here
    and unshaped legs are always candidates, whatever their source says.
    """
    argv = [str(a).lower() for a in (cmd or [])[1:]]
    return any(("check" in a) or ("verify" in a) for a in argv)


def scan(root=ROOT, chain=CHAIN):
    """Every writer leg whose check source cannot say the word the chain pays on."""
    path = os.path.join(root, chain)
    legs = legs_from(_read(path))
    if legs is None:
        return {"ok": False, "why": "no LEGS table in %s" % chain}
    rows, n_writer, writers = [], 0, []
    for leg in legs:
        name = leg[0]
        chk = leg[1] if len(leg) > 1 else None
        run_cmd = leg[2] if len(leg) > 2 else None
        if not run_cmd:
            continue                       # check-only legs have no writer to buy
        n_writer += 1
        writers.append([name, chk, run_cmd])
        shaped = check_shaped(chk)
        rel = script_of(chk)
        if not rel:
            rows.append({"leg": name, "script": None, "why": "no script in the check command",
                         "check_cmd": chk, "check_shaped": shaped})
            continue
        full = os.path.join(root, rel)
        if not os.path.exists(full):
            rows.append({"leg": name, "script": rel, "why": "script not on disk",
                         "check_cmd": chk, "check_shaped": shaped})
            continue
        text = _read(full)
        # r2847: an unshaped check command is a candidate even when the script carries the
        # word -- the chain calls the writer, not the branch that prints it.
        if speaks_contract(text) and shaped:
            continue
        rows.append({"leg": name, "script": rel, "check_cmd": chk,
                     "script_sha256": _digest(full), "check_shaped": shaped,
                     "drift_words": drift_words(text)})
    return {"ok": True, "n_legs": len(legs), "n_writer_legs": n_writer,
            "chain_sha256": _digest(path), "candidates": rows, "writer_legs": writers,
            "n_check_unshaped": len([r for r in rows if r.get("check_shaped") is False])}


def _kill_tree(proc):
    """Kill the child AND everything it spawned (r2867).

    subprocess.run(timeout=) kills only the direct child, then waits for the stdout
    pipe to close.  A check that fans out into a ProcessPool (etf_book_phase_atlas
    refresh: 24 workers, sweep row 127) leaves its workers alive still holding the
    pipe, so the wait never ends -- the r2865b sweep sat 15 minutes past its budget.
    """
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass


def probe(cmd, timeout=CHECK_TIMEOUT, cwd=None):
    """Run one candidate check exactly as the chain would, and keep its first line."""
    kwargs = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace",
                                cwd=cwd or ROOT, **kwargs)
    except OSError as exc:
        return 127, str(exc), str(exc)
    try:
        out, err = proc.communicate(timeout=timeout)
        rc = proc.returncode
        text = ((out or "") + (err or "")).strip()
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            for stream in (proc.stdout, proc.stderr):
                try:
                    if stream:
                        stream.close()
                except OSError:
                    pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        rc, text = 124, "TIMEOUT after %ds" % timeout
    first = ""
    for line in text.splitlines():
        if line.strip():
            first = line.strip()
            break
    return rc, first, text


def budgets_from(src_text):
    """The wall clock the chain itself grants each leg, read as data (never hand-copied).

    r2840: this face used one flat 60s ceiling while the chain pays `DEFAULT_LEG_TIMEOUT`
    (900s) and up to 2400s for the long writers.  A check that needs three minutes was
    therefore reported as a permanent red -- "I did not wait long enough" printed as "it can
    never heal itself", which is the r2381 family.  The probe now uses the leg's own budget,
    and a leg that still times out is UNPROBED, not red.
    """
    per, default = {}, 900
    for node in ast.parse(src_text).body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            name = getattr(target, "id", None)
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                continue
            if name == "LEG_TIMEOUT" and isinstance(value, dict):
                per = {str(k): float(v) for k, v in value.items()
                       if isinstance(v, (int, float))}
            elif name == "DEFAULT_LEG_TIMEOUT" and isinstance(value, (int, float)):
                default = int(value)
    return per, default


def ladder_budget(declared, attempts, base=None):
    """How long one leg gets on probe number `attempts` (0 = first), r2845.

    The r2840 ceiling exists so a single slow leg cannot starve 200 others -- but the
    r2840 climb was written `min(_tb, max(PROBE_CAP, prev_budget * 2))`, and since the
    first rung is `min(_tb, PROBE_CAP)` the ladder could never climb above the wall that
    timed the leg out: for a leg whose declared budget is the 900s default every rung
    came back 75s.  Measured (r2845): two of the legs stuck behind that wall finish in
    65.9s and 70.1s on an idle machine, i.e. they are 70-second checks, not unprobeable
    scripts -- so a full sweep reads them as "nobody can probe this" forever.

    The climb is PROBE_CAP -> 2x -> 4x -> the declared budget (120 -> 240 -> 480 -> 900 for
    a leg the table does not name), and after `MAX_PROBE_ATTEMPTS` the wall itself is the
    answer: the reader reuses the timeout instead of paying for it again.
    """
    base = float(PROBE_CAP if base is None else base)
    rung = base * (2 ** max(0, int(attempts)))
    return max(1.0, min(float(declared or base), rung))


def classify(rc, text):
    """A leg that cannot say the word can only heal by a human -- name that.

    A timeout says nothing about the script's words: it says the reader gave up.
    """
    if rc == 0:
        return "CURRENT"
    if rc == 124:
        return "UNPROBED_TIMEOUT"
    if speaks_contract(text):
        return "WORD_APPEARS_AT_RUNTIME"
    return "PERMANENT_RED"


def verdict_of(rows):
    reds = [r for r in rows if r.get("state") == "PERMANENT_RED"]
    if reds:
        return "PERMANENT_REDS_PRESENT", len(reds)
    return ("STRUCTURAL_RISK_ONLY" if rows else "NO_PERMANENT_RED"), 0


def _self_ref(root):
    """This script's path inside `root`; the basename when root is on another drive.

    The selftest sweeps a fixture tree under %TEMP% (C:), and ntpath.relpath raises across
    drives.  A leg names its script, so the basename is enough to recognise this face.
    """
    me = os.path.abspath(__file__)
    try:
        return os.path.relpath(me, root)
    except ValueError:
        return os.path.basename(me)


def mark_self(rows, self_rel):
    """The audit's own leg cannot be measured while this run is writing its face.

    r2841: this face has a leg on the chain, and --deep probed it like any other.  That leg
    reads the face on disk (the one from the previous run, 31 candidates) and compares it
    with what the current table derives (30), so the sweep printed PERMANENT_RED for the
    audit itself -- a defect named by the reader's own ordering, not by the script.  r1850:
    an instrument that recomputes itself and calls the difference a failure is measuring its
    own clock.  The leg is still checked by the chain, after this run has written the face.
    """
    hit = 0
    me = os.path.basename(self_rel)
    for row in rows:
        sc = (row.get("script") or "").replace("\\", "/")
        cmd_script = (script_of(row.get("check_cmd") or []) or "").replace("\\", "/")
        # Basenames, not relpaths: the selftest runs the sweep against a fixture tree on
        # another drive, where relpath() raises (r2841), and a leg always names its script.
        if os.path.basename(sc) == me or os.path.basename(cmd_script) == me:
            row["state"] = "SELF_NOT_PROBED"
            row["rc"] = None
            row["first_line"] = ("this is the audit itself; the chain runs its check after "
                                 "this face is written, so a sweep may not read it mid-run")
            hit += 1
    return hit


def run(root=ROOT, chain=CHAIN, deep=False, budget_sec=None, progress=None):
    s = scan(root, chain)
    if not s.get("ok"):
        print(json.dumps(s, ensure_ascii=False))
        return 2
    t0 = time.time()
    deadline = (time.monotonic() + float(budget_sec)) if budget_sec is not None else None
    per_leg, default_tb = budgets_from(_read(os.path.join(root, chain)))
    rows = [dict(r) for r in s["candidates"]]
    if deep:
        # The static filter cannot see which *branch* the word sits on: a script can carry
        # "stale" in an option name and still describe a moved input as "drifted".  --deep
        # probes every writer leg, which is the only honest count (and costs minutes).
        had = {r["leg"] for r in rows}
        for name, chk, _run_cmd in s["writer_legs"]:
            if name in had:
                continue
            rows.append({"leg": name, "script": script_of(chk), "check_cmd": chk,
                         "contract_in_source": True})
    mark_self(rows, _self_ref(root))
    probed = _load_progress(progress, s["chain_sha256"]) if deep else {}
    resumed = 0
    incomplete = False
    # Cheap first: a leg already known to blow through its budget must never stand in front
    # of the 200 legs nobody has looked at yet -- one 15-minute probe at row 3 would burn the
    # whole round's budget on every attempt (r2840: three slow legs froze the sweep at 104).
    pending = [r for r in rows if not r.get("state")]
    pending.sort(key=lambda r: 0 if r["leg"] not in probed else 1)
    for i, row in enumerate(pending, 1):
        if row.get("state"):
            continue
        cmd = list(row.get("check_cmd") or [])
        _script = row.get("script") or script_of(cmd)
        _full = os.path.join(root, _script) if _script else None
        _sd = _digest(_full) if (_full and os.path.exists(_full)) else None
        _prev = probed.get(row["leg"])
        if not cmd:
            row["state"] = "NO_CHECK_COMMAND"
            continue
        _tb = per_leg.get(row["leg"], default_tb)
        _left = None
        if deadline is not None:
            _left = deadline - time.monotonic()
            if _left <= 0:
                incomplete = True
                break
        _prev = probed.get(row["leg"])
        reuse = bool(_prev and _prev.get("check_cmd") == cmd
                     and _prev.get("script_digest") == _sd
                     and _prev.get("budget") is not None)
        if reuse and _prev.get("state") == "UNPROBED_TIMEOUT":
            _att = int(_prev.get("attempts") or 0)
            _exhausted = _att >= MAX_PROBE_ATTEMPTS - 1
            _room = _left is None or _left > 2 * float(_prev.get("budget") or 0)
            if not _exhausted and _room:
                reuse = False    # r2845: a wall is climbed, not printed again
        if reuse:
            row.update({k: _prev[k] for k in ("state", "rc", "first_line", "secs")
                        if k in _prev})
            resumed += 1
            continue
        _attempts = int(_prev.get("attempts") or 0) if _prev else 0
        if _prev and _prev.get("state") == "UNPROBED_TIMEOUT":
            _attempts += 1
        _cap = ladder_budget(_tb, _attempts)                      # 75 -> 150 -> ... -> 900
        _probe_tb = _cap if _left is None else min(_cap, max(1.0, _left))
        _t0_leg = time.time()
        rc, first, text = probe(cmd, timeout=_probe_tb, cwd=root)
        _secs = round(time.time() - _t0_leg, 1)
        row["state"] = classify(rc, text)
        row["rc"] = rc
        row["secs"] = _secs
        row["first_line"] = first[:300]
        if row["state"] == "UNPROBED_TIMEOUT":
            row["first_line"] = ("TIMEOUT after %ds (attempt %d of %d)"
                                 % (_probe_tb, _attempts + 1, MAX_PROBE_ATTEMPTS))
        if deep:
            probed[row["leg"]] = {"state": row["state"], "rc": rc,
                                  "first_line": row["first_line"],
                                  "check_cmd": cmd, "script_digest": _sd,
                                  "budget": _probe_tb, "attempts": _attempts,
                                  "secs": _secs}
            _save_progress(progress, s["chain_sha256"], probed)
            print("PROGRESS %d/%d %s %s" % (i, len(pending), row["leg"], row["state"]),
                  flush=True)
    if incomplete:
        n_done = sum(1 for r in rows if r.get("state"))
        print(json.dumps({"verdict": "INCOMPLETE", "n_probed": n_done,
                          "n_rows": len(rows), "resumed": resumed,
                          "progress": progress,
                          "elapsed_sec": round(time.time() - t0, 1)},
                         ensure_ascii=False), flush=True)
        return 3
    state, n_red = verdict_of(rows)
    out = {
        "artifact": "chain_contract_word_audit",
        "face": "results/chain_contract_word_audit.json",
        "script": "scripts/chain_contract_word_audit.py",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "contract": {"word": "stale / face missing",
                     "source": "Tools/s6_chain_bmc.py::run_leg::_repairable"},
        "chain": chain,
        "chain_sha256": s["chain_sha256"],
        "n_legs": s["n_legs"],
        "n_writer_legs": s["n_writer_legs"],
        "n_candidates": len([r for r in rows if r.get("script_sha256")]),
        "n_check_unshaped": s.get("n_check_unshaped", 0),
        "n_probed": len([r for r in rows if r.get("state")]),
        "deep": bool(deep),
        "resumed": resumed,
        "budget_sec": budget_sec,
        "n_unprobed_timeout": len([r for r in rows if r.get("state") == "UNPROBED_TIMEOUT"]),
        "n_permanent_red": n_red,
        "verdict": state,
        "elapsed_sec": round(time.time() - t0, 1),
        "rows": rows,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("verdict", "n_legs", "n_writer_legs",
                                          "n_candidates", "n_permanent_red",
                                          "elapsed_sec")}, ensure_ascii=False))
    render_md(out)
    return 0


def _rows_md(rows):
    L = ["| 腿 | 脚本 | 现在 | 它用来描述「上游动了」的词 | 首行 |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda x: (x.get("state") != "PERMANENT_RED",
                                         x.get("leg") or "")):
        L.append("| %s | `%s` | %s | %s | %s |" % (
            r.get("leg"), r.get("script") or "-", r.get("state") or "-",
            ", ".join(r.get("drift_words") or []) or "（一个都没有）",
            (r.get("first_line") or "").replace("|", "/")[:120] or "-"))
    return L


def render_md(out):
    L = ["# 哪些链腿永远不会自己好\n"]
    L.append("> 生成 %s ｜ 链 `%s` ｜ %d 腿 / %d 条带写者的腿\n"
             % (out.get("generated"), out.get("chain"), out.get("n_legs"),
                out.get("n_writer_legs")))
    L.append("## 一句话\n")
    L.append("链只在探针自己印出 **STALE**（或“face missing”）时才付钱重生一张面（r1934/r1850 判例，"
             "这条规矩是对的——放宽它等于用重生把真缺陷抹掉）。于是凡是把「上游动了」写成 "
             "“behind / moved / advanced” 而从不写 STALE 的腿，就成了**永久红**：写者永远不会被买，"
             "面停在旧 bar 上，只有人手动跑一次才会绿。\n")
    L.append("读数：**%d 条带写者的腿里 %d 条不会说那个词，其中今天红着、且无法自愈的 %d 条**。"
             "判词 **%s**。\n" % (out.get("n_writer_legs"), out.get("n_candidates"),
                                 out.get("n_permanent_red"), out.get("verdict")))
    if out.get("n_check_unshaped"):
        L.append("结构面：其中 **%d** 条腿的 check 命令根本不带 check/verify 子词——它只能靠重写"
                 "回答，脚本里写好的 STALE 词在链上永远执行不到（r2847，`etf_book_k_gap` 首例）。"
                 "这类腿即使词面看着齐全，也必须算候选。\n" % out.get("n_check_unshaped"))
    L.append("## 逐腿\n")
    L.extend(_rows_md(out.get("rows") or []))
    L.append("")
    L.append("## 这张面不回答什么\n")
    L.append("- 它不判这些面算得对不对：`CURRENT` 只说明此刻是绿的，`PERMANENT_RED` 只说明"
             "它红了且没有写者会被买。\n")
    L.append("- 源码里出现 STALE 不等于运行时一定会印（词可能在另一条分支上），反向也只对本次"
             "运行成立——所以 live 列带着每条腿脚本的摘要，脚本一改这张面的 live 列就 STALE。\n")
    L.append("- 只查 `s6_chain_bmc.py` 的 LEGS 表；冒烟腿与人工跑的面不在射程。\n")
    L.append("复现：`python scripts\\chain_contract_word_audit.py run`（只跑候选腿，约 %ss）"
             "；`--check` 静态复核 + 摘要门；`--selftest` 离线行为腿。\n"
             % (out.get("elapsed_sec")))
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    return OUT_MD


def _list_verdict(want, got, pub_n, live_n):
    """Which list differences are a rebuild and which are this face contradicting itself.

    r2168: a leg LEAVING the candidate list is the good news -- some check learned to say
    STALE, so it moved from "would not survive a moved input" to "can name one". That is the
    world moving under a reading, not this face disagreeing with itself, and the repair is a
    rebuild (r1934: the word "stale" is what makes the chain pay for one). A count that
    disagrees while the rows are intact is a defect and must NOT carry that word. Naming who
    left and who joined keeps a fix distinguishable from a parser regression.

    Extracted from `check()` so both branches can be proved on synthetic inputs; a test that
    has to move the live face to exercise one branch cannot exercise both.
    """
    moved, problems = [], []
    departed = sorted(set(got) - set(want))
    arrived = sorted(set(want) - set(got))
    if departed or arrived:
        moved.append("the candidate set moved: left [%s], joined [%s]"
                     % (", ".join(departed) or "-", ", ".join(arrived) or "-"))
    elif got != want:
        problems.append("the probed leg list changed (%d rows now, %d on the face)"
                        % (len(want), len(got)))
    if pub_n != live_n:
        _msg = "n_candidates re-derives to %d, face says %s" % (live_n, pub_n)
        (moved if (departed or arrived) else problems).append(_msg)
    return moved, problems


def check():
    """Static re-derivation plus a digest gate on the live column."""
    problems = []
    if not os.path.exists(OUT_JSON):
        print(json.dumps({"ok": False, "problems": ["face missing"]}, ensure_ascii=False))
        return 2
    with open(OUT_JSON, "r", encoding="utf-8") as fh:
        pub = json.load(fh)
    s = scan()
    if not s.get("ok"):
        print(json.dumps({"ok": False, "problems": [s.get("why")]}, ensure_ascii=False))
        return 1
    moved = []
    if pub.get("chain_sha256") != s["chain_sha256"]:
        moved.append("the chain's leg table changed since this face was written")
    for key in ("n_legs", "n_writer_legs"):
        if pub.get(key) != s[key]:
            problems.append("%s re-derives to %s, face says %s" % (key, s[key], pub.get(key)))
    want = sorted((l[0] for l in s["writer_legs"]) if pub.get("deep")
                  else (r["leg"] for r in s["candidates"]))
    got = sorted(r.get("leg") or "" for r in (pub.get("rows") or []))
    _m, _p = _list_verdict(want, got, pub.get("n_candidates"), len(s["candidates"]))
    moved.extend(_m)
    problems.extend(_p)
    cur = {r["leg"]: r.get("script_sha256") for r in s["candidates"]}
    for row in (pub.get("rows") or []):
        if row.get("script") and cur.get(row["leg"]) and \
                row.get("script_sha256") != cur.get(row["leg"]):
            moved.append("the check script of leg %s changed since its live reading"
                         % row["leg"])
    # This face is a claim about what each candidate script does when it runs, so a moved
    # digest alone is enough to make the live column unknown -- unlike a face of numbers,
    # where drift with identical readings is still the truth it prints.
    if moved:
        problems = ["STALE " + m for m in moved] + (
            ["these moved with the sources: " + " | ".join(problems)] if problems else [])
    elif problems:
        problems = ["CHECK FAILED " + p for p in problems]
    print(json.dumps({"ok": not problems, "problems": problems,
                      "verdict": pub.get("verdict"), "moved_inputs": moved,
                      "n_current": sum(1 for r in (pub.get("rows") or [])
                                       if r.get("state") == "CURRENT")},
                     ensure_ascii=False))
    return 0 if not problems else 1


# ---------------------------------------------------------------- selftest

def selftest():
    legs = []
    PROBE_SLEEP = 0.08   # one fake probe; a budget below this stops after exactly one leg

    def leg(name, fn):
        try:
            fn()
            legs.append({"leg": name, "pass": True})
        except AssertionError as exc:
            legs.append({"leg": name, "pass": False, "why": str(exc)})

    SYNTH = ('LEGS = [\n'
             '    ("a", ["python", "scripts/with_word.py", "check"],\n'
             '     ["python", "scripts/with_word.py", "run"]),\n'
             '    ("b", ["python", "scripts/no_word.py", "check"],\n'
             '     ["python", "scripts/no_word.py", "run"]),\n'
             '    ("c", ["python", "scripts/with_word.py", "check"], None),\n'
             ']\n')

    def l1():
        got = legs_from(SYNTH)
        assert got is not None and len(got) == 3, got

    def l2():
        assert speaks_contract("stale: the panel moved") is True
        assert speaks_contract("face missing on disk") is True
        assert speaks_contract("the panel moved / is behind") is False

    def l3():
        assert classify(0, "") == "CURRENT"
        assert classify(1, "the ledger moved") == "PERMANENT_RED"
        assert classify(1, "STALE the ledger moved") == "WORD_APPEARS_AT_RUNTIME"
        # r2840: running out of patience is not a verdict on the script's words
        assert classify(124, "TIMEOUT after 60s") == "UNPROBED_TIMEOUT"
        assert verdict_of([{"state": "UNPROBED_TIMEOUT"}])[0] == "STRUCTURAL_RISK_ONLY"

    def l3b():
        """The probe's clock is the chain's own budget, read from the chain source."""
        src = ('DEFAULT_LEG_TIMEOUT = 900\n'
               'LEG_TIMEOUT = {"slow_leg": 2400, "sleep_fixture": 1}\n')
        per, default = budgets_from(src)
        assert default == 900, default
        assert per.get("slow_leg") == 2400 and per.get("sleep_fixture") == 1, per

    def l3c():
        """r2845: the climb must pass the ceiling that cut the leg.

        The old climb was `min(_tb, max(PROBE_CAP, prev*2))`, i.e. exactly PROBE_CAP for a
        leg whose declared budget is the 900s default -- so the rung could never exceed the
        wall that timed it out and the same legs were UNPROBED in every sweep.  The first
        rung was also 75s while eight measured check-only legs finish in 64-78s, i.e. the
        wall sat inside the distribution of legitimate checks.
        """
        assert [ladder_budget(900, k) for k in range(5)] == [120.0, 240.0, 480.0, 900.0,
                                                            900.0]
        assert ladder_budget(2400, 3) == 960.0 and ladder_budget(2400, 9) == 2400.0
        assert ladder_budget(60, 3) == 60.0     # never past the leg's own declared budget
        assert ladder_budget(0, 0) == 120.0     # a leg the table does not name

    def l4():
        rows = [{"state": "CURRENT"}] * 3
        assert verdict_of(rows)[0] == "STRUCTURAL_RISK_ONLY"
        assert verdict_of([{"state": "PERMANENT_RED"}])[0] == "PERMANENT_REDS_PRESENT"
        assert verdict_of([])[0] == "NO_PERMANENT_RED"

    def l5():
        assert script_of(["python", "scripts\\x.py", "check"]) == "scripts/x.py"
        assert script_of(["python", "-m", "smoke_test"]) is None

    def l6():
        assert set(drift_words("it moved")) == {"moved"}
        assert drift_words("STALE the panel is behind") == ["behind"]

    def _check_on(mutator):
        """Run the real check() against a poisoned copy of the published face."""
        import contextlib
        import copy
        import io as _io
        import tempfile
        global OUT_JSON
        with open(OUT_JSON, "r", encoding="utf-8") as fh:
            poisoned = copy.deepcopy(json.load(fh))
        mutator(poisoned)
        old = OUT_JSON
        with tempfile.TemporaryDirectory() as d:
            tmp = os.path.join(d, "face.json")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(poisoned, fh)
            OUT_JSON = tmp
            buf = _io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    rc = check()
            finally:
                OUT_JSON = old
        return rc, buf.getvalue()

    def l7():
        def poison(p):
            p["rows"][0]["script_sha256"] = "deadbeef"
        rc, text = _check_on(poison)
        assert rc == 1, (rc, text)
        assert "STALE" in text, text
        assert "CHECK FAILED" not in text, text

    def l8():
        """A count that disagrees while the rows are intact is a defect, never stale."""
        moved, problems = _list_verdict(["a", "b"], ["a", "b"], 3, 2)
        assert not moved, moved
        assert problems and "n_candidates" in problems[0], problems

    def l9():
        """A candidate that LEAVES the list is a fix, not a defect (r2168)."""
        moved, problems = _list_verdict(["a"], ["a", "b"], 2, 1)
        assert not problems, problems
        assert moved and "left [b]" in moved[0], moved
        # and the reverse direction is a reading that predates a candidate
        moved, problems = _list_verdict(["a", "c"], ["a"], 1, 2)
        assert not problems, problems
        assert moved and "joined [c]" in moved[0], moved

    def _sweep_fixture(d):
        """Three writer legs whose check never says the word -- the defect this face counts."""
        os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
        with open(os.path.join(d, "chain.py"), "w", encoding="utf-8") as fh:
            fh.write('DEFAULT_LEG_TIMEOUT = 900\n'
                     'LEG_TIMEOUT = {"a": 0.1, "b": 0.1, "c": 0.1}\n'
                     'LEGS = [\n'
                     '    ("a", ["python", "scripts/a.py", "check"],\n'
                     '     ["python", "scripts/a.py", "run"]),\n'
                     '    ("b", ["python", "scripts/b.py", "check"],\n'
                     '     ["python", "scripts/b.py", "run"]),\n'
                     '    ("c", ["python", "scripts/c.py", "check"],\n'
                     '     ["python", "scripts/c.py", "run"]),\n'
                     ']\n')
        for nm in ("a", "b", "c"):
            with open(os.path.join(d, "scripts", nm + ".py"), "w", encoding="utf-8") as fh:
                fh.write("COUNTER = 0   # the panel moved\n")

    def _sweep(d, **kw):
        import contextlib
        import io as _io
        global OUT_JSON, OUT_MD, probe
        calls = {"n": 0}

        def fake_probe(cmd, timeout=None, cwd=None):
            calls["n"] += 1
            t = float(timeout) if timeout is not None else 1e6
            time.sleep(PROBE_SLEEP)
            if t < PROBE_SLEEP:          # the budget cannot hold one leg: the probe times out
                return 124, "TIMEOUT after %.2fs" % t, "TIMEOUT"
            return 1, "the panel moved", "the panel moved"

        old = (probe, OUT_JSON, OUT_MD)
        probe = fake_probe
        OUT_JSON = os.path.join(d, "face.json")
        OUT_MD = os.path.join(d, "face.md")
        buf = _io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = run(root=d, chain="chain.py", deep=True,
                         progress=os.path.join(d, "p.json"), **kw)
        finally:
            probe, OUT_JSON, OUT_MD = old
        return rc, calls["n"], os.path.join(d, "face.json"), buf.getvalue()

    def l10():
        """Running out of budget is INCOMPLETE: readings stay on disk, nothing is published."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            _sweep_fixture(d)
            rc, n, face, out = _sweep(d, budget_sec=0.15)
            assert rc == 3, (rc, out)
            assert n >= 1, (n, out)
            assert "INCOMPLETE" in out, out
            assert not os.path.exists(face), "an incomplete sweep must not publish a face"
            with open(os.path.join(d, "p.json"), "r", encoding="utf-8") as fh:
                prog = json.load(fh)
            assert prog["probed"], "readings must survive the stop"

    def l11():
        """A resumed sweep pays only for what is missing -- and a changed script is missing."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            _sweep_fixture(d)
            rc, _n, _face, _out = _sweep(d, budget_sec=0)
            assert rc == 3, rc
            rc, n, face, out = _sweep(d)
            assert rc == 0, (rc, out)
            with open(face, "r", encoding="utf-8") as fh:
                pub = json.load(fh)
            assert pub["n_permanent_red"] == 3, pub["n_permanent_red"]
            assert pub["resumed"] + n == 3, (pub["resumed"], n)
            rc, n, face, out = _sweep(d)
            assert rc == 0 and n == 0, (n, out)
            with open(face, "r", encoding="utf-8") as fh:
                assert json.load(fh)["resumed"] == 3, "every reading must be reused"
            with open(os.path.join(d, "scripts", "a.py"), "w", encoding="utf-8") as fh:
                fh.write("COUNTER = 1   # the panel moved\n")
            rc, n, _face, out = _sweep(d)
            assert rc == 0 and n == 1, (n, out)

    def l12():
        """The audit's own leg is never graded by the sweep that is writing its face."""
        rows = [{"leg": "me",
                 "script": "scripts/chain_contract_word_audit.py",
                 "check_cmd": ["python", "scripts/chain_contract_word_audit.py", "check"]},
                {"leg": "other", "script": "scripts/x.py",
                 "check_cmd": ["python", "scripts\\x.py", "check"]}]
        n = mark_self(rows, "scripts/chain_contract_word_audit.py")
        assert n == 1, n
        assert rows[0]["state"] == "SELF_NOT_PROBED", rows[0]
        assert "state" not in rows[1], rows[1]
        assert verdict_of(rows)[0] == "STRUCTURAL_RISK_ONLY"

    def l13():
        """r2847: a leg whose "check" is the writer itself is a candidate even with the word.

        `etf_book_k_gap` listed `python scripts/etf_book_k_gap.py` as both check and run, so
        the STALE word inside its check() branch was unreachable from the chain.  A text-only
        scan calls that leg fixed the moment the word appears in the file; the shape check
        must keep it a candidate.
        """
        assert check_shaped(["python", "scripts/x.py", "check"]) is True
        assert check_shaped(["python", "scripts/x.py", "--check"]) is True
        assert check_shaped(["python", "x.py", "verify"]) is True
        assert check_shaped(["python", "scripts/x.py"]) is False
        assert check_shaped(["python", "scripts/x.py", "run"]) is False
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
            with open(os.path.join(d, "chain.py"), "w", encoding="utf-8") as fh:
                fh.write('LEGS = [\n'
                         '    ("unshaped", ["python", "scripts/u.py"],\n'
                         '     ["python", "scripts/u.py"]),\n'
                         '    ("shaped_ok", ["python", "scripts/s.py", "check"],\n'
                         '     ["python", "scripts/s.py", "run"]),\n'
                         '    ("shaped_candidate", ["python", "scripts/c.py", "check"],\n'
                         '     ["python", "scripts/c.py", "run"]),\n'
                         ']\n')
            for nm, body in (("u", "print('STALE the panel moved')\n"),
                             ("s", "print('STALE the panel moved')\n"),
                             ("c", "print('CHECK_OK')\n")):
                with open(os.path.join(d, "scripts", nm + ".py"), "w",
                          encoding="utf-8") as fh:
                    fh.write(body)
            s = scan(root=d, chain="chain.py")
        names = [r["leg"] for r in s["candidates"]]
        assert names == ["unshaped", "shaped_candidate"], names
        assert s["n_check_unshaped"] == 1, s["n_check_unshaped"]

    def l14():
        """r2867: a probe that hits its wall kills the whole tree, not only the child.

        subprocess.run(timeout=) kills the direct child and then waits for the stdout pipe
        to close.  A check that fans out into a ProcessPool (etf_book_phase_atlas refresh,
        sweep row 127) leaves its workers alive holding the pipe, so the wait never ends:
        the r2865b sweep sat 15 minutes past its budget with 24 idle workers.
        """
        import sys as _sys
        import time as _time
        grand = "import time; time.sleep(60)"
        code = ("import subprocess, sys, time; "
                "subprocess.Popen([sys.executable, '-c', %r]); "
                "print('spawned', flush=True); time.sleep(60)" % grand)
        t0 = _time.time()
        rc, first, text = probe([_sys.executable, "-c", code], timeout=1.0)
        dt = _time.time() - t0
        assert rc == 124, (rc, first)
        assert "TIMEOUT" in text, text
        assert dt < 20.0, "probe waited %.1fs on a grandchild holding the pipe" % dt
        # an ordinary command still reports its own rc and first line
        rc2, first2, _ = probe(
            [_sys.executable, "-c", "print('CHECK_OK'); raise SystemExit(3)"], timeout=10.0)
        assert rc2 == 3 and first2 == "CHECK_OK", (rc2, first2)

    for name, fn in (("the LEGS table is read as data", l1),
                     ("the contract word is a literal, not a description", l2),
                     ("a red leg without the word is a permanent red", l3),
                     ("the probe's deadline is the leg's own chain budget", l3b),
                     ("a timed-out leg climbs past the ceiling that cut it", l3c),
                     ("the verdicts follow the rows", l4),
                     ("the script is found inside the check command", l5),
                     ("drift words are listed, not guessed", l6),
                     ("a changed check script makes the live column STALE", l7),
                     ("a disagreeing count with still digests is a defect", l8),
                     ("a candidate leaving the list is a fix, not a defect", l9),
                     ("a sweep that runs out of budget keeps its readings", l10),
                     ("a resumed sweep pays only for what is missing", l11),
                     ("the audit does not grade its own leg mid-sweep", l12),
                     ("a check that is the writer itself stays a candidate", l13),
                     ("a timed-out probe kills the tree holding its pipe", l14)):
        leg(name, fn)
    npass = sum(1 for x in legs if x["pass"])
    for x in legs:
        if not x["pass"]:
            print("FAIL", x)
    print("selftest %d/%d" % (npass, len(legs)))
    return 0 if npass == len(legs) else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "selftest", "check"])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--deep", action="store_true",
                    help="probe every writer leg, not only the statically flagged ones")
    ap.add_argument("--budget-sec", type=float, default=None,
                    help="stop after this many seconds and keep the readings taken so far "
                         "(exit 3 = INCOMPLETE, rerun the same command to continue)")
    ap.add_argument("--progress", default=None,
                    help="checkpoint file (default results/_word_audit_progress.json; "
                         "a reading is reused only while the LEGS table and script digest match)")
    ap.add_argument("--no-progress", action="store_true", help="never read or write a checkpoint")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.check or args.cmd == "check":
        return check()
    prog = None if args.no_progress else (args.progress or (PROGRESS_JSON if args.deep else None))
    return run(deep=args.deep, budget_sec=args.budget_sec, progress=prog)


if __name__ == "__main__":
    sys.exit(main())
