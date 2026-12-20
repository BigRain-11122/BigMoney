"""Answer truth for the strategy bench queue (research/BENCH-QUEUE.json).

Why this exists
---------------
`scripts/work_bank_supply_truth.py` joins the bank to the queue and decides
"answered / in flight / untaken" from the *cell's status word*.  That is one
edge too few: the status word is written by the executor tick, not by whoever
produced the answer, and the two can disagree in both directions.

Live case (2026-12-03): the cell `minute_intraday_momentum_payoff` declares
`result = results/bench_minute_intraday_momentum_payoff.json`, which has never
existed.  The question was in fact answered by a bespoke runner at
`results/minute_intraday_momentum_payoff.json` (verdict NO_EDGE_AFTER_COST,
evidence_cutoff 2026-12-02) with its page at
`research/MINUTE-INTRADAY-MOMENTUM-PAYOFF.md`.  The cell still reads `failed`,
and its `last_skip` is `WAIT_RESOURCE` with `last_seconds = 0.0`, i.e. the
status word was produced by a *lawful resource denial*, not by a crash.

Two costs follow, and they cost differently:
  * read as "failed, will retry" -> the 20-minute executor burns the same
    question a second time the moment the machine has room, and the second
    answer lands on a *different* path: one question, two answer faces, exactly
    the "two worlds" disease that `r1580` had to fence off on the CEO page.
  * read as "answered" -> nothing is retried, but the reader must be shown the
    off-path artifact or the claim is a story, not a measurement.

This module asks the disk, not the status word:

  RECORDED             status done, declared result exists and carries a verdict
  DONE_UNVERIFIABLE    status done, declared result missing (a verdict nobody can open)
  ANSWER_OFF_PATH      status != done, declared result missing, an artifact for the
                       same cell id exists elsewhere *with* a verdict
  ANSWER_UNRECORDED    status != done but the declared result itself carries a verdict
  LAWFUL_SKIP_AS_FAILURE  status failed whose last attempt was a resource/law denial
  UNRUN                no artifact anywhere and no verdict: honestly not answered

Every non-RECORDED cell also gets a settle *plan* (the exact field writes), on
purpose: the queue is a shared face written by a tick every 20 minutes, so a
reader/second-executor may not write it mid-flight (repo-write contention law).
The plan is emitted, not applied.

Usage
-----
  python scripts/bench_cell_answer_truth.py            # write json + page + plan
  python scripts/bench_cell_answer_truth.py --check    # offline selftest
  python scripts/bench_cell_answer_truth.py --quiet
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "research", "BENCH-QUEUE.json")
BANK = os.path.join(ROOT, "research", "WORK-BANK.json")
OUT_JSON = os.path.join(ROOT, "results", "bench_cell_answer_truth.json")
OUT_MD = os.path.join(ROOT, "research", "BENCH-CELL-ANSWER-TRUTH.md")
OUT_PLAN = os.path.join(ROOT, "results", "bench_cell_answer_settle_plan.json")

RECORDED = "RECORDED"
RECORDED_NO_VERDICT = "RECORDED_NO_VERDICT"
DONE_UNVERIFIABLE = "DONE_UNVERIFIABLE"
ANSWER_OFF_PATH = "ANSWER_OFF_PATH"
ANSWER_UNRECORDED = "ANSWER_UNRECORDED"
LAWFUL_SKIP_AS_FAILURE = "LAWFUL_SKIP_AS_FAILURE"
UNRUN = "UNRUN"

# a status word that a *skip* wrote, not a failure: the executor denies by
# resource and reuses the same cell record.
SKIP_PREFIXES = ("WAIT_", "DENY_", "SKIP_")
ALIVE_STATES = ("pending", "running", "failed")


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _verdict_readable(path):
    """(present, token, shape) for an artifact's verdict.

    A verdict is not always one word: the multi-arm cells (`fut_trend`,
    `bond_curve`, ...) publish a dict of per-arm verdicts.  Treating only
    `isinstance(verdict, str)` as "has a verdict" turned four finished cells
    into verdict debt on this module's first live run -- the guard cried wolf on
    its own predicate, which is how a real red gets ignored (r1789 family).
    So: str -> itself; dict/list -> the distinct tokens joined, honestly marked.
    """
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return False, None, "unreadable"
    if not isinstance(d, dict):
        return False, None, "not-an-object"
    v = d.get("verdict")
    if isinstance(v, str) and v.strip():
        return True, v.strip(), "string"
    if isinstance(v, dict) and v:
        toks = []
        for k in sorted(v, key=str):
            s = v[k]
            if isinstance(s, str) and s.strip() and s.strip() not in toks:
                toks.append(s.strip())
        if toks:
            return True, " · ".join("%s=%s" % (k, v[k]) for k in sorted(v, key=str)), "multi-arm/%d" % len(v)
        return False, None, "empty-mapping"
    if isinstance(v, list) and v:
        return True, json.dumps(v, ensure_ascii=False)[:160], "list/%d" % len(v)
    return False, None, "absent"


def _cutoff_of_json(path):
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None
    if isinstance(d, dict):
        for k in ("evidence_cutoff", "as_of", "cutoff"):
            v = d.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _alternates(cell_id, root, bank_item=None):
    """Artifacts for this cell id that are NOT the declared path.

    Deliberately narrow: `results/<id>.json` and `results/bench_<id>.json` (the
    generic runner's naming, and the bare name a bespoke runner would use), plus
    a glob on the id so a hand-made variant is still found.  Every hit must
    carry a top-level verdict, otherwise it is a by-product, not an answer.

    r2873: also accept the answer pointer the bank already carries.  Six cells
    were answered by bespoke runners named `etf_book_*` (no cell id in the
    filename) and the bank recorded `answer.result` + status `answered`, while
    the queue still read them UNRUN.  The pointer is still checked against the
    disk: a missing or verdict-less file does not count.
    """
    found, seen = [], set()
    for pat in ("results/%s.json" % cell_id,
                "results/bench_%s.json" % cell_id,
                "results/*%s*.json" % cell_id):
        for p in sorted(glob.glob(os.path.join(root, pat))):
            p = os.path.normpath(os.path.abspath(p))
            if p in seen:
                continue
            seen.add(p)
            present, tok, shape = _verdict_readable(p)
            if present:
                found.append({"path": os.path.relpath(p, root).replace(os.sep, "/"),
                              "verdict": tok, "verdict_shape": shape,
                              "evidence_cutoff": _cutoff_of_json(p)})
    a = bank_item.get("answer") if isinstance(bank_item, dict) else None
    rel = a.get("result") if isinstance(a, dict) else None
    if isinstance(rel, str) and rel.strip():
        p = os.path.normpath(os.path.abspath(os.path.join(root, rel)))
        if p not in seen and os.path.exists(p):
            present, tok, shape = _verdict_readable(p)
            if present:
                found.append({"path": os.path.relpath(p, root).replace(os.sep, "/"),
                              "verdict": tok, "verdict_shape": shape,
                              "evidence_cutoff": _cutoff_of_json(p),
                              "via": "work_bank_answer"})
    return found


def classify(cell, root=None, bank_item=None):
    """One cell -> (state, detail).  The disk wins over the status word."""
    root = root or ROOT
    cid = cell.get("id")
    status = (cell.get("status") or "").lower()
    declared = cell.get("result")
    declared_abs = os.path.join(root, declared) if declared else None
    declared_exists = bool(declared_abs and os.path.exists(declared_abs))
    present, declared_verdict, vshape = ((False, None, "no-path")
                                         if not declared_exists
                                         else _verdict_readable(declared_abs))
    # second source: the executor copies the finished verdict into the cell record
    cell_verdict = cell.get("verdict")
    cell_tok = None
    if isinstance(cell_verdict, str) and cell_verdict.strip():
        cell_tok = cell_verdict.strip()
    elif isinstance(cell_verdict, (dict, list)) and cell_verdict:
        cell_tok = json.dumps(cell_verdict, ensure_ascii=False)[:160]

    if status == "done":
        if not declared_exists:
            return DONE_UNVERIFIABLE, {"declared": declared, "declared_exists": False,
                                       "why": "status says done, the declared result "
                                              "is not on disk"}
        if present:
            return RECORDED, {"verdict": declared_verdict, "artifact": declared,
                              "verdict_shape": vshape,
                              "evidence_cutoff": _cutoff_of_json(declared_abs)}
        if cell_tok:
            return RECORDED, {"verdict": cell_tok, "artifact": declared,
                              "verdict_shape": "cell-record (%s)" % vshape,
                              "evidence_cutoff": _cutoff_of_json(declared_abs)}
        return RECORDED_NO_VERDICT, {"artifact": declared, "verdict_shape": vshape,
                                     "why": "the run is on disk but neither the "
                                            "artifact nor the cell record carries a "
                                            "verdict token: nothing to judge from"}

    # status is not done -----------------------------------------------------
    if present:
        return ANSWER_UNRECORDED, {"verdict": declared_verdict,
                                   "artifact": declared, "verdict_shape": vshape,
                                   "why": "the answer is on the declared path and "
                                          "the queue still calls this %r" % status}

    alts = _alternates(cid, root, bank_item=bank_item)
    last_skip = (cell.get("last_skip") or "").upper()
    last_sec = cell.get("last_seconds")
    lawful = (status == "failed" and last_skip.startswith(SKIP_PREFIXES)
              and (last_sec in (0, 0.0)))

    detail = {"declared": declared,
              "declared_exists": bool(declared_abs and os.path.exists(declared_abs)),
              "alternates": alts,
              "status": status,
              "attempts": cell.get("attempts"),
              "last_skip": cell.get("last_skip"),
              "last_seconds": last_sec,
              "last_reason": (cell.get("last_reason") or "")[:180]}

    if alts:
        return ANSWER_OFF_PATH, detail
    if lawful:
        return LAWFUL_SKIP_AS_FAILURE, detail
    if status in ALIVE_STATES:
        return UNRUN, detail
    return UNRUN, detail


def settle_ops(cell, state, detail):
    """The exact field writes that would make the queue agree with the disk.

    Emitted, never applied here: the queue is a shared face with a 20-minute
    writer, and the contention law forbids a reader/second executor to write it
    mid-flight.  A clean round applies the plan as-is.
    """
    cid = cell.get("id")
    if state == RECORDED:
        return None
    if state in (ANSWER_OFF_PATH, ANSWER_UNRECORDED):
        art = (detail.get("alternates") or [{}])[0].get("path") \
            if state == ANSWER_OFF_PATH else detail.get("artifact")
        verdict = (detail.get("alternates") or [{}])[0].get("verdict") \
            if state == ANSWER_OFF_PATH else detail.get("verdict")
        cutoff = (detail.get("alternates") or [{}])[0].get("evidence_cutoff") \
            if state == ANSWER_OFF_PATH else None
        return {"cell_id": cid, "action": "settle",
                "ops": [{"path": "status", "to": "done"},
                        {"path": "verdict", "to": verdict},
                        {"path": "answered_by", "to": art},
                        {"path": "finished", "to": "<this round's ISO ts>"},
                        {"path": "result",
                         "to": art if state == ANSWER_OFF_PATH else cell.get("result"),
                         "note": "point the declared path at the artifact that "
                                 "actually carries the verdict"}],
                "evidence_cutoff": cutoff,
                "why": "an answer exists on disk; the queue cannot see it, so the "
                       "executor will re-run the same question and publish a "
                       "second answer face"}
    if state == DONE_UNVERIFIABLE:
        return {"cell_id": cid, "action": "refuse",
                "why": "status says done but the declared result is not on disk: "
                       "either restore the artifact or demote the cell, but do not "
                       "leave a verdict nobody can verify"}
    if state == RECORDED_NO_VERDICT:
        return {"cell_id": cid, "action": "refuse",
                "why": "the run is on disk but no verdict token exists in either the "
                       "artifact or the cell record; re-deriving the judgement is a "
                       "decision (costs a run), not a bookkeeping write"}
    if state == LAWFUL_SKIP_AS_FAILURE:
        return {"cell_id": cid, "action": "demote_to_pending",
                "ops": [{"path": "status", "to": "pending"},
                        {"path": "last_skip", "keep": cell.get("last_skip")}],
                "why": "the `failed` word was written by a resource denial, not by a "
                       "crash; leaving it makes a lawful skip indistinguishable "
                       "from a broken cell"}
    return {"cell_id": cid, "action": "leave_alone",
            "why": "no artifact and no verdict: honestly not answered"}


def build(queue, bank, root=None):
    root = root or ROOT
    items = {i.get("id"): i for i in (bank.get("items") or [])}
    rows, plan, counts = [], [], {}
    for cell in queue.get("cells") or []:
        bi = items.get(cell.get("id"))
        state, detail = classify(cell, root=root, bank_item=bi)
        counts[state] = counts.get(state, 0) + 1
        row = {"id": cell.get("id"), "state": state, "detail": detail,
               "bank_status": (items.get(cell.get("id")) or {}).get("status"),
               "decides": (cell.get("decides") or "")[:160]}
        rows.append(row)
        p = settle_ops(cell, state, detail)
        if p:
            plan.append(p)

    # thing that actually costs compute: a cell the executor will pick up again
    re_run = [r["id"] for r in rows if r["state"] in
              (ANSWER_OFF_PATH, ANSWER_UNRECORDED, LAWFUL_SKIP_AS_FAILURE)
              or (r["state"] == UNRUN and r["detail"].get("status") in ALIVE_STATES)]
    answered = [r["id"] for r in rows if r["state"] in (RECORDED, ANSWER_OFF_PATH,
                                                        ANSWER_UNRECORDED)]
    blanks = [r["id"] for r in rows if r["state"] in (DONE_UNVERIFIABLE,
                                                      RECORDED_NO_VERDICT)]
    return {"rows": rows, "plan": plan, "counts": counts,
            "cells": len(rows),
            "answered_any_path": answered,
            "blind_to_queue": [r["id"] for r in rows
                               if r["state"] in (ANSWER_OFF_PATH, ANSWER_UNRECORDED)],
            "re_run_risk": re_run,
            "verdict_debt": blanks,
            "clean": not (re_run or blanks)}


def render(rep):
    c = rep["counts"]
    lines = [
        "# 试验场细胞答案真值（磁盘 vs 状态词）",
        "",
        "generated %s · 细胞 %d · %s" % (rep.get("generated", "-"), rep["cells"],
                                         "CLEAN" if rep["clean"] else "NOT_CLEAN"),
        "",
        "读法：状态词由执行器 tick 写，答案由产出者写；两者可以互相说谎。",
        "本面只问磁盘——声明的 `result` 在不在、有没有顶层 verdict。",
        "",
        "| 状态 | 数 | 意思 |",
        "|---|---|---|",
        "| RECORDED | %d | 完成且答案在声明路径上，可打开 |" % c.get(RECORDED, 0),
        "| RECORDED_NO_VERDICT | %d | 件在盘上，但件与细胞记录都没有判决词 |" % c.get(RECORDED_NO_VERDICT, 0),
        "| ANSWER_OFF_PATH | %d | 有答案但不在声明路径，队列看不见 = 会被重跑 |" % c.get(ANSWER_OFF_PATH, 0),
        "| ANSWER_UNRECORDED | %d | 答案就在声明路径，队列仍说没做完 |" % c.get(ANSWER_UNRECORDED, 0),
        "| LAWFUL_SKIP_AS_FAILURE | %d | 资源拒绝被写成失败，与崩溃无法区分 |" % c.get(LAWFUL_SKIP_AS_FAILURE, 0),
        "| DONE_UNVERIFIABLE | %d | 说完成但结果打不开（无法核验的判决） |" % c.get(DONE_UNVERIFIABLE, 0),
        "| UNRUN | %d | 真没答案 |" % c.get(UNRUN, 0),
        "",
    ]
    if rep["re_run_risk"]:
        lines += ["## 执行器会再烧一次的细胞", ""]
        for r in rep["rows"]:
            if r["id"] not in rep["re_run_risk"]:
                continue
            d = r["detail"]
            lines.append("- **%s** · state=%s · 队列状态=%s · 银行行=%s"
                         % (r["id"], r["state"], d.get("status"), r["bank_status"]))
            if d.get("alternates"):
                for a in d["alternates"]:
                    lines.append("  - 答案在别处：`%s` verdict=%s cutoff=%s"
                                 % (a["path"], a["verdict"], a.get("evidence_cutoff")))
            if d.get("last_skip"):
                lines.append("  - 最近一次=skip `%s` · seconds=%s · reason=%s"
                             % (d.get("last_skip"), d.get("last_seconds"),
                                d.get("last_reason")))
            lines.append("  - 它决定：%s" % (r.get("decides") or "-"))
        lines.append("")
    if rep["verdict_debt"]:
        lines += ["## 无法核验的判决", ""] + ["- %s" % x for x in rep["verdict_debt"]] + [""]
    lines += [
        "## 结算计划（只出计划，不写队列）",
        "",
        "队列 `research/BENCH-QUEUE.json` 是共享面，每 20 分钟有执行器整文件重写；",
        "按仓库写竞争律，读数/第二执行体不得在手飞时改它。计划落",
        "`results/bench_cell_answer_settle_plan.json`，下一轮干净窗按原样应用即可。",
        "",
    ]
    for p in rep["plan"]:
        lines.append("- `%s` → %s：%s" % (p["cell_id"], p["action"], p["why"]))
    lines.append("")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------- selftest

def selftest():
    """Six buckets, one negative control.  Every leg builds its own tmp tree so
    the predicates are proven to read the disk (r1282: a guard must be shown to
    speak before you trust its silence)."""
    import shutil
    import tempfile

    tmp = tempfile.mkdtemp(prefix="bench_cell_truth_")
    checks = []
    try:
        os.makedirs(os.path.join(tmp, "results"), exist_ok=True)

        def art(name, verdict):
            p = os.path.join(tmp, "results", name)
            with io.open(p, "w", encoding="utf-8") as f:
                json.dump({"verdict": verdict, "evidence_cutoff": "2026-12-02"}, f)
            return "results/" + name

        def raw(name, payload):
            p = os.path.join(tmp, "results", name)
            with io.open(p, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            return "results/" + name

        art("bench_done_cell.json", "NO_EDGE")
        art("offpath_cell.json", "NO_EDGE_AFTER_COST")
        art("declared_cell.json", "GO")
        art("bench_multiarm_cell.json", {"tsmom": "NO_EDGE", "ma_cross": "NO_EDGE"})
        raw("bench_novv_cell.json", {"cell": "novv_cell", "arms": {}})
        raw("bench_cellverdict_cell.json", {"cell": "cellverdict_cell", "arms": {}})
        # r2873: an answer reached only through the bank's answer.result pointer
        # (filename carries no cell id -> the three globs cannot see it).
        art("etf_book_bank_answer_only.json", "ANSWERED_BY_BANK")
        # `skip_cell` and `unrun_cell` get no artifact at all

        queue = {"cells": [
            {"id": "done_cell", "status": "done", "result": "results/bench_done_cell.json"},
            {"id": "ghost_cell", "status": "done", "result": "results/bench_ghost_cell.json"},
            {"id": "multiarm_cell", "status": "done",
             "result": "results/bench_multiarm_cell.json"},
            {"id": "novv_cell", "status": "done", "result": "results/bench_novv_cell.json"},
            {"id": "cellverdict_cell", "status": "done",
             "result": "results/bench_cellverdict_cell.json",
             "verdict": "NO_EDGE · ann 7.64%"},
            {"id": "offpath_cell", "status": "failed",
             "result": "results/bench_offpath_cell.json",
             "last_skip": "WAIT_RESOURCE", "last_seconds": 0.0, "attempts": 1},
            {"id": "declared_cell", "status": "failed",
             "result": "results/declared_cell.json", "attempts": 1},
            {"id": "skip_cell", "status": "failed",
             "result": "results/bench_skip_cell.json",
             "last_skip": "DENY_CPU_LOAD", "last_seconds": 0.0, "attempts": 1},
            {"id": "unrun_cell", "status": "pending",
             "result": "results/bench_unrun_cell.json"},
            {"id": "bank_cell", "status": "blocked", "attempts": 2,
             "result": "results/bench_bank_cell.json"},
            {"id": "bank_ghost_cell", "status": "blocked", "attempts": 2,
             "result": "results/bench_bank_ghost_cell.json"},
        ]}
        bank = {"items": [
            {"id": "offpath_cell", "status": "queued"},
            {"id": "bank_cell", "status": "answered",
             "answer": {"result": "results/etf_book_bank_answer_only.json",
                        "verdict": "ANSWERED_BY_BANK"}},
            {"id": "bank_ghost_cell", "status": "answered",
             "answer": {"result": "results/etf_book_does_not_exist.json",
                        "verdict": "GHOST"}},
        ]}
        rep = build(queue, bank, root=tmp)
        rows = {r["id"]: r for r in rep["rows"]}

        checks.append(("done + artifact on declared path = RECORDED",
                       rows["done_cell"]["state"] == RECORDED))
        checks.append(("a multi-arm verdict dict is a verdict, not debt",
                       rows["multiarm_cell"]["state"] == RECORDED
                       and rows["multiarm_cell"]["detail"]["verdict_shape"].startswith(
                           "multi-arm")))
        checks.append(("no verdict in the artifact, none in the cell = RECORDED_NO_VERDICT",
                       rows["novv_cell"]["state"] == RECORDED_NO_VERDICT))
        checks.append(("the cell record's own verdict closes the gap",
                       rows["cellverdict_cell"]["state"] == RECORDED
                       and "cell-record" in rows["cellverdict_cell"]["detail"]["verdict_shape"]))
        checks.append(("done without an artifact = DONE_UNVERIFIABLE (verdict debt)",
                       rows["ghost_cell"]["state"] == DONE_UNVERIFIABLE))
        checks.append(("answer on another path beats the `failed` word",
                       rows["offpath_cell"]["state"] == ANSWER_OFF_PATH))
        checks.append(("the off-path answer is reported with its verdict",
                       rows["offpath_cell"]["detail"]["alternates"][0]["verdict"]
                       == "NO_EDGE_AFTER_COST"))
        checks.append(("three glob patterns hitting one file yield one row, not three",
                       len(rows["offpath_cell"]["detail"]["alternates"]) == 1
                       and rows["offpath_cell"]["detail"]["alternates"][0]["path"]
                       == "results/offpath_cell.json"))
        checks.append(("a verdict on the declared path beats a non-done status",
                       rows["declared_cell"]["state"] == ANSWER_UNRECORDED))
        checks.append(("a resource denial recorded as `failed` is named as such",
                       rows["skip_cell"]["state"] == LAWFUL_SKIP_AS_FAILURE))
        checks.append(("no artifact anywhere = UNRUN, not a story",
                       rows["unrun_cell"]["state"] == UNRUN))
        checks.append(("all four retryable buckets land in re_run_risk",
                       sorted(rep["re_run_risk"]) == sorted(
                           ["declared_cell", "offpath_cell", "skip_cell", "unrun_cell",
                            "bank_cell"])))
        checks.append(("a bank answer pointer is an alternate even with no name match",
                       rows["bank_cell"]["state"] == ANSWER_OFF_PATH
                       and rows["bank_cell"]["detail"]["alternates"][0].get("via")
                       == "work_bank_answer"))
        checks.append(("negative control: a bank pointer to a missing file does not count",
                       rows["bank_ghost_cell"]["state"] == UNRUN
                       and not rows["bank_ghost_cell"]["detail"]["alternates"]))
        checks.append(("the bank row is carried alongside, not inferred",
                       rows["offpath_cell"]["bank_status"] == "queued"))
        checks.append(("a settle plan is emitted for the off-path answer",
                       any(p["cell_id"] == "offpath_cell" and p["action"] == "settle"
                           for p in rep["plan"])))
        checks.append(("a demote plan is emitted for the lawful skip",
                       any(p["cell_id"] == "skip_cell"
                           and p["action"] == "demote_to_pending"
                           for p in rep["plan"])))
        checks.append(("UNRUN is left alone (no invented verdict)",
                       any(p["cell_id"] == "unrun_cell"
                           and p["action"] == "leave_alone" for p in rep["plan"])))

        # negative control: delete the off-path artifact -> the same cell must stop
        # being ANSWER_OFF_PATH.  Proves the predicate reads the disk, not the story.
        os.remove(os.path.join(tmp, "results", "offpath_cell.json"))
        rep2 = build(queue, bank, root=tmp)
        rows2 = {r["id"]: r for r in rep2["rows"]}
        checks.append(("negative control: no artifact -> not ANSWER_OFF_PATH",
                       rows2["offpath_cell"]["state"] != ANSWER_OFF_PATH))
        checks.append(("negative control: it falls back to the lawful-skip read",
                       rows2["offpath_cell"]["state"] == LAWFUL_SKIP_AS_FAILURE))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    bad = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print("%s  %s" % ("PASS" if ok else "FAIL", n))
    print("%d/%d legs" % (len(checks) - len(bad), len(checks)))
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="offline selftest")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    if a.check:
        return selftest()

    import datetime
    queue = _load(QUEUE)
    bank = _load(BANK) if os.path.exists(BANK) else {"items": []}
    rep = build(queue, bank)
    rep["generated"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    rep["queue_updated"] = queue.get("updated")

    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    with io.open(OUT_PLAN, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"generated": rep["generated"],
                   "applies_to": "research/BENCH-QUEUE.json",
                   "apply_when": "clean-contention round (no other host writing "
                                 "shared faces); never while the bench tick is live",
                   "plan": rep["plan"]}, f, ensure_ascii=False, indent=1)
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(rep))

    if not a.quiet:
        c = rep["counts"]
        print("cells %d · RECORDED %d · NO_VERDICT %d · OFF_PATH %d · UNRECORDED %d · "
              "SKIP_AS_FAILURE %d · DONE_UNVERIFIABLE %d · UNRUN %d"
              % (rep["cells"], c.get(RECORDED, 0), c.get(RECORDED_NO_VERDICT, 0),
                 c.get(ANSWER_OFF_PATH, 0),
                 c.get(ANSWER_UNRECORDED, 0), c.get(LAWFUL_SKIP_AS_FAILURE, 0),
                 c.get(DONE_UNVERIFIABLE, 0), c.get(UNRUN, 0)))
        print("queue-blind answers=%d · re-run risk=%d · verdict debt=%d · clean=%s"
              % (len(rep["blind_to_queue"]), len(rep["re_run_risk"]),
                 len(rep["verdict_debt"]), rep["clean"]))
        for i in rep["blind_to_queue"]:
            print("  blind: %s" % i)
        print("-> %s" % os.path.relpath(OUT_JSON, ROOT))
        print("-> %s" % os.path.relpath(OUT_PLAN, ROOT))
        print("-> %s" % os.path.relpath(OUT_MD, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
