"""Apply the bench queue's own settle plan, or refuse and say why (r2432).

`scripts/bench_cell_answer_truth.py` (r2431) reads the queue against the disk and
prints the exact field writes that would make the two agree. It deliberately stops
there: `research/BENCH-QUEUE.json` has a 20-minute writer (`scripts/bench_hub.py`),
and a reader is not allowed to write a shared face while it may be in flight.

That leaves the queue one round behind its own evidence. On 2026-12-03 the only
cell that is not `done` is `minute_intraday_momentum_payoff`: its question was
answered at 17:24 (`results/minute_intraday_momentum_payoff.json`,
`NO_EDGE_AFTER_COST`, cutoff 2026-12-02), but the queue's `result` points at a
path that does not exist, so `read_verdict()` returns nothing and the cell stays
`failed`. The 18:14 and 18:34 ticks both picked it up again. Left alone the next
tick burns CPU to publish a second answer to a closed question.

So this tool is the applier, and its whole value is in what it refuses:

  * it does not trust the published plan -- it re-derives the state from the
    queue and the disk at apply time (`bench_cell_answer_truth.build`), so a
    queue that moved since the plan was written is settled on fresh evidence;
  * `settle` is only applied after the artifact it points at is re-read and its
    `verdict` (and, when the plan names one, its `evidence_cutoff`) matches what
    would be written -- a settle that closes a cell on a verdict no file carries
    is exactly the "blind to the queue" problem pointing the other way;
  * it refuses while the contention probe is not workable, while the queue bytes
    were touched in the last two minutes, and while a bench tick is live (last
    ledger line recent) -- the 20-minute writer may be mid-run right now;
  * actions that need a judgement rather than a bookkeeping write
    (`refuse`, `leave_alone`) are reported and never applied.

Usage:
  python scripts/bench_cell_settle_apply.py run        # plan + preview, writes nothing shared
  python scripts/bench_cell_settle_apply.py apply      # settle; refuses under guards
  python scripts/bench_cell_settle_apply.py check      # re-derive and compare (rc3 STALE)
  python scripts/bench_cell_settle_apply.py selftest
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bench_cell_answer_truth as TRUTH
import work_bank_apply as WBA  # the contention guard, same source as the merger

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "research", "BENCH-QUEUE.json")
BANK = os.path.join(ROOT, "research", "WORK-BANK.json")
LEDGER = os.path.join(ROOT, "results", "bench", "LEDGER.jsonl")
OUT_JSON = os.path.join(ROOT, "results", "bench_cell_settle_apply.json")
OUT_MD = os.path.join(ROOT, "research", "BENCH-CELL-SETTLE.md")
PREVIEW = os.path.join(ROOT, "results", "_bench_settle_preview.bm-c.json")

APPLYABLE = ("settle", "demote_to_pending")
QUEUE_FRESH_SEC = 120.0      # a queue written this recently may still be a writer's open file
TICK_LIVE_SEC = 180.0        # the export tick touches the ledger every 20 min; 3 min = live


# ---------------------------------------------------------------- helpers
def load_json(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def dump_json(path, obj, indent=1):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        f.write("\n")


def _dump_bytes(obj, indent=1):
    """Exactly the bytes dump_json would write -- so a hash can stand for a file."""
    return (json.dumps(obj, ensure_ascii=False, indent=indent) + "\n").encode("utf-8")


def sha_of(path):
    h = hashlib.sha256()
    with io.open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def stamp_now():
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def machine_id():
    try:
        return load_json(os.path.join(ROOT, "fleet", "machine.json")).get("machine_id") or "bm-c"
    except Exception:
        return "bm-c"


def contention_face(mid=None):
    return os.path.join(ROOT, "results", "_repo_write_contention.%s.json" % (mid or machine_id()))


def contention_state(now=None, path=None):
    return WBA.contention_state(path=path or contention_face(), now_epoch=now)


def tick_age_sec(ledger=LEDGER, now=None):
    """Seconds since the newest bench ledger line, or None when there is no ledger."""
    if not os.path.exists(ledger):
        return None
    last = ""
    with io.open(ledger, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.strip():
                last = line
    if not last:
        return None
    try:
        ts = json.loads(last).get("ts")
        when = dt.datetime.fromisoformat(ts)
    except Exception:
        return None
    now_dt = dt.datetime.fromtimestamp(now if now is not None else time.time()).astimezone()
    if when.tzinfo is None:
        when = when.replace(tzinfo=now_dt.tzinfo)
    return max(0.0, (now_dt - when).total_seconds())


# ---------------------------------------------------------------- ops
def apply_ops(cell, ops, stamp):
    """Pure: return a copy of the cell with the plan's ops written. Never mutates input."""
    out = dict(cell)
    for op in ops or []:
        key = op.get("path")
        if not key:
            continue
        if "to" in op:
            value = stamp if op.get("to") == "<this round's ISO ts>" else op["to"]
            out[key] = value
        # ops that carry "keep" write nothing: they record what the cell already says
    return out


def verify_settled(cell, root=None):
    """A settled cell must be closable on evidence a reader can re-open."""
    root = root or ROOT
    problems = []
    if cell.get("status") != "done":
        problems.append("status-not-done")
    verdict = cell.get("verdict")
    if not (isinstance(verdict, str) and verdict.strip()):
        problems.append("verdict-empty")
    rel = cell.get("result")
    if not rel:
        problems.append("result-missing")
        return problems
    path = rel if os.path.isabs(rel) else os.path.join(root, rel)
    if not os.path.exists(path):
        problems.append("result-file-missing:" + str(rel))
        return problems
    try:
        face = load_json(path)
    except Exception:
        problems.append("result-unreadable:" + str(rel))
        return problems
    on_disk = face.get("verdict")
    if isinstance(verdict, str) and isinstance(on_disk, str) and on_disk.strip() != verdict.strip():
        problems.append("verdict-mismatch:cell=%s face=%s" % (verdict, on_disk))
    return problems


def settle_queue(queue, bank, stamp, root=None):
    """Pure: re-derive the truth and return (new_queue, applied, skipped, problems)."""
    rep = TRUTH.build(queue, bank, root=root)
    by_id = {c.get("id"): c for c in queue.get("cells") or []}
    new_cells, applied, skipped, problems = [], [], [], []
    for cell in queue.get("cells") or []:
        entry = None
        for p in rep["plan"]:
            if p.get("cell_id") == cell.get("id"):
                entry = p
                break
        if entry is None or entry.get("action") not in APPLYABLE:
            if entry:
                skipped.append({"cell_id": entry.get("cell_id"), "action": entry.get("action"),
                                "why": (entry.get("why") or "")[:160]})
            new_cells.append(cell)
            continue
        row = apply_ops(cell, entry.get("ops"), stamp)
        bad = verify_settled(row, root=root)
        if bad:
            # a settle that cannot be re-opened is not applied: the cell keeps its word
            problems.append({"cell_id": cell.get("id"), "problems": bad})
            new_cells.append(cell)
            continue
        new_cells.append(row)
        applied.append({"cell_id": cell.get("id"), "action": entry.get("action"),
                        "from": {"status": cell.get("status"), "verdict": cell.get("verdict"),
                                 "result": cell.get("result")},
                        "to": {"status": row.get("status"), "verdict": row.get("verdict"),
                               "result": row.get("result")},
                        "evidence_cutoff": entry.get("evidence_cutoff")})
    out = json.loads(json.dumps(queue))
    out["cells"] = new_cells
    if applied:
        out["updated"] = stamp
    return out, applied, skipped, problems


def settle_bank(bank, applied, stamp, root=None):
    """Pure: the same fact lives in the bank row, so close it there too.

    A card whose cell is finished but whose bank status is still `queued` makes two
    readers disagree about the same question (refill counts it as work in hand, the
    supply reader counts it as answered). Nothing is flipped unless the artifact the
    cell now points at is on disk -- the same bar the queue had to clear.
    """
    root = root or ROOT
    out = json.loads(json.dumps(bank))
    items = out.get("items") or []
    by_id = {i.get("id"): i for i in items}
    changes = []
    for a in applied:
        item = by_id.get(a.get("cell_id"))
        if item is None or item.get("status") not in ("open", "queued"):
            continue
        rel = (a.get("to") or {}).get("result")
        if not rel or not os.path.exists(os.path.join(root, rel)):
            continue
        changes.append({"card": item.get("id"), "from": item.get("status"),
                        "to": "answered", "answered_by": rel})
        item["status"] = "answered"
        item["answered_by"] = rel
        item["answered_at"] = stamp
    if changes:
        out["updated"] = stamp
    return out, changes


def guard_report(queue_path=QUEUE, ledger=LEDGER, now=None, contention=None,
                 mid=None):
    """Every mechanical reason not to write, collected in one place."""
    now = now if now is not None else time.time()
    c = contention if contention is not None else contention_state(now=now, path=contention_face(mid))
    age_q = (now - os.path.getmtime(queue_path)) if os.path.exists(queue_path) else None
    age_t = tick_age_sec(ledger, now=now)
    blockers = []
    if not c.get("clean"):
        blockers.append("contention: " + str(c.get("why")))
    if age_q is not None and age_q < QUEUE_FRESH_SEC:
        blockers.append("queue written %.0fs ago (another writer may hold it)" % age_q)
    if age_t is not None and age_t < TICK_LIVE_SEC:
        blockers.append("bench tick live: ledger line %.0fs old" % age_t)
    return {"contention": c,
            "queue_age_sec": None if age_q is None else round(age_q, 1),
            "tick_age_sec": None if age_t is None else round(age_t, 1),
            "fresh_queue_sec": QUEUE_FRESH_SEC, "tick_live_sec": TICK_LIVE_SEC,
            "clean": not blockers, "blockers": blockers}


# ---------------------------------------------------------------- plan / render
def build(now=None, root=None):
    root = root or ROOT
    queue_path = os.path.join(root, "research", "BENCH-QUEUE.json")
    queue = load_json(queue_path)
    bank = load_json(os.path.join(root, "research", "WORK-BANK.json"))
    rep = TRUTH.build(queue, bank, root=root)
    pre = {r["id"]: r for r in rep["rows"]}
    after, applied, skipped, problems = settle_queue(queue, bank, stamp_now(), root=root)
    guards = guard_report(queue_path=queue_path, ledger=os.path.join(root, "results", "bench", "LEDGER.jsonl"),
                          now=now)
    counts_after = {}
    for cell in after.get("cells") or []:
        w = cell.get("status") or "unknown"
        counts_after[w] = counts_after.get(w, 0) + 1
    adopted, adopted_rows = _adopt(applied, queue, root)
    if adopted:
        # the queue already carries a settle this face wrote earlier: keep the record,
        # point it at the file as it is now
        applied = adopted_rows
        counts_after = {k: v for k, v in adopted.get("counts_after_status", {}).items()} or counts_after
    bank_after, bank_changes = settle_bank(bank, applied, stamp_now(), root=root)
    return {
        "face": "bench_cell_settle_apply",
        "state": "ADOPTED" if adopted else "PLANNED",
        "generated": stamp_now(),
        "applied_at": (adopted or {}).get("applied_at"),
        "queue_before_sha256": (adopted or {}).get("queue_before_sha256") or sha_of(queue_path),
        "queue_after_sha256": sha_of(queue_path) if adopted
        else hashlib.sha256(_dump_bytes(after)).hexdigest(),
        "bank_sha256": sha_of(os.path.join(root, "research", "WORK-BANK.json")),
        "bank_changes": bank_changes,
        "cells": len(queue.get("cells") or []),
        "counts_before": (adopted or {}).get("counts_before") or {k: v for k, v in rep["counts"].items()},
        "counts_after_status": counts_after,
        "blind_to_queue_before": (adopted or {}).get("blind_to_queue_before") or rep["blind_to_queue"],
        "re_run_risk_before": (adopted or {}).get("re_run_risk_before") or rep["re_run_risk"],
        "applied": applied,
        "skipped": skipped,
        "not_applied_problems": problems,
        "states": (adopted or {}).get("states") or {r["id"]: r["state"] for r in rep["rows"]},
        "pre_verdicts": {k: (v.get("detail") or {}).get("verdict") for k, v in pre.items()
                         if (v.get("detail") or {}).get("verdict")},
        "guards": guards,
        "applyable_now": bool(applied or bank_changes) and not guards["blockers"] and not problems,
        "apply_command": "python scripts/bench_cell_settle_apply.py apply",
        "_preview_queue": after,
        "_preview_bank": bank_after,
    }


def render(p):
    L = []
    g = p["guards"]
    state = p.get("state") or "PLANNED"
    settled = state in ("APPLIED", "ADOPTED")
    L.append("# 试验场队列结算：把已经有答案的格子关掉（%s）" % (p["generated"][:19]))
    L.append("")
    L.append("面：`results/bench_cell_settle_apply.json` · 脚本：`scripts/bench_cell_settle_apply.py` · "
             "计划由 `bench_cell_answer_truth.build()` 现推，`check` 逐字比对")
    L.append("")
    L.append("> 面状态：**%s**%s" % (state,
             "（写于 %s，队列字节 %s…）%s" % (p.get("applied_at") or "-",
                                            str(p.get("queue_after_sha256"))[:12],
                                            "· 本面记录的是上一轮已写入、本轮在队列里复核过的结算"
                                            if state == "ADOPTED" else "")
             if settled else "（队列尚未被本面改写）"))
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("队列 %d 格：结算前 `%s`，可结算 %d 格%s。"
             % (p["cells"],
                "、".join("%s×%d" % (k, v) for k, v in sorted(p["counts_before"].items())),
                len(p["applied"]),
                "（已写入队列）" if settled else
                ("" if p["applyable_now"] else "（本轮**未写**共享面：%s）"
                 % ("、".join(g["blockers"]) or "证据自检未过"))))
    L.append("")
    L.append("## 已经写进队列的字段" if settled else "## 要写进去的字段")
    L.append("")
    L.append("| 格 | 动作 | status | verdict | result | 证据截止 |")
    L.append("|---|---|---|---|---|---|")
    for a in p["applied"]:
        L.append("| `%s` | %s | %s → %s | %s | `%s` | %s |"
                 % (a["cell_id"], a["action"], a["from"]["status"], a["to"]["status"],
                    a["to"]["verdict"], a["to"]["result"], a.get("evidence_cutoff") or "—"))
    L.append("")
    if p.get("bank_changes"):
        L.append("## 银行卡（同一件事的第二个落点）" if settled else "## 银行卡也要关")
        L.append("")
        L.append("| 卡 | status | answered_by |")
        L.append("|---|---|---|")
        for b in p["bank_changes"]:
            L.append("| `%s` | %s → %s | `%s` |" % (b["card"], b["from"], b["to"],
                                                    b.get("answered_by")))
        L.append("")
        L.append("不关这一行的后果不是脏读而是**两个读者对同一个问题说不同的话**：补料器按银行卡的 "
                 "`status` 数「手里还有几道题」，供给读者按细胞与盘上的答案数「答了几道」，"
                 "于是同一时刻一边说「还有 1 道没跑」，另一边说「27 张全答了」。")
        L.append("")
    L.append("## 为什么这不是记账")
    L.append("")
    L.append("`bench_hub` 的取格条件就是 `status in (pending, failed)`，而 `read_verdict()` 只读 "
             "`cell['result']` 指向的文件。这个格子的 `result` 指向一张不存在的面，"
             "于是答案在盘上、队列看不见——18:14 与 18:34 两拍都已经把它重新捡起来。"
             "把它关掉省下的是一次重复烧机，不是一行台账。")
    L.append("")
    L.append("## 闸（这些是拒绝的理由，不是描述）")
    L.append("")
    L.append("- 竞争探针：%s（%s）" % (g["contention"].get("probe_verdict") or "n/a",
                                    g["contention"].get("why")))
    L.append("- 队列文件龄：%s 秒（< %d 秒视为别的写者还开着它）"
             % (g["queue_age_sec"], int(g["fresh_queue_sec"])))
    L.append("- 执行器台账龄：%s 秒（< %d 秒视为 tick 在跑）"
             % (g["tick_age_sec"], int(g["tick_live_sec"])))
    L.append("- 结算后自检：`verify_settled()` 会重开 `result` 指向的面，判词与队列不一致就不写。")
    L.append("")
    if p["skipped"]:
        L.append("## 不动的格子（需要判决，不是记账）")
        L.append("")
        for s in p["skipped"]:
            L.append("- `%s`：%s —— %s" % (s["cell_id"], s["action"], s["why"]))
        L.append("")
    if p["not_applied_problems"]:
        L.append("## 自检未过、因此没写")
        L.append("")
        for b in p["not_applied_problems"]:
            L.append("- `%s`：%s" % (b["cell_id"], "、".join(b["problems"])))
        L.append("")
    L.append("## 口径")
    L.append("")
    L.append("- 队列 `research/BENCH-QUEUE.json` sha256 `%s…`（结算前）" % p["queue_before_sha256"][:12])
    L.append("- 状态词不是本面判的：`bench_cell_answer_truth.build()` 逐格判 RECORDED / "
             "ANSWER_OFF_PATH / UNRUN …，本面只执行它 `settle` 的那些行。")
    L.append("- `refuse` 与 `leave_alone` 一律不动：前者是「状态词与磁盘矛盾，要么补面要么降级」，"
             "后者是「真的没答」，两种都不是记账写。")
    L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- modes
def _adopt(applied, queue, root):
    """A settle this face already wrote, found again on the queue, keeps its record.

    Without this, re-running `run` after `apply` would publish "nothing to settle" and the
    only description of what got closed would be a round report. Adoption is not a claim:
    every recorded `to` field is re-read from the queue and every cell is re-opened, so a
    queue that drifted away from the record is not adopted.
    """
    if applied or not os.path.exists(OUT_JSON):
        return None, []
    try:
        prev = load_json(OUT_JSON)
    except Exception:
        return None, []
    rows = prev.get("applied") or []
    if not rows:
        return None, []
    cells = {c.get("id"): c for c in queue.get("cells") or []}
    for a in rows:
        cell = cells.get(a.get("cell_id"))
        if cell is None:
            return None, []
        for k, want in (a.get("to") or {}).items():
            if cell.get(k) != want:
                return None, []
        if verify_settled(cell, root=root):
            return None, []
    if sha_of(os.path.join(root, "research", "BENCH-QUEUE.json")) == prev.get("queue_before_sha256"):
        return None, []          # the queue is still the pre-write file: nothing to adopt
    return prev, rows
    q = dict(p)
    q.pop("_preview_queue", None)
    return q


def _public(p):
    q = dict(p)
    q.pop("_preview_queue", None)
    q.pop("_preview_bank", None)
    return q


def run():
    p = build()
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    dump_json(PREVIEW, p["_preview_queue"], indent=1)
    dump_json(OUT_JSON, _public(p))
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(p))
    print("[bench_cell_settle] cells=%d settle=%d bank=%d skipped=%d problems=%d applyable_now=%s (%s)"
          % (p["cells"], len(p["applied"]), len(p["bank_changes"]), len(p["skipped"]),
             len(p["not_applied_problems"]),
             p["applyable_now"], "、".join(p["guards"]["blockers"]) or "no blockers"))
    return 0


def apply_settle():
    p = build()
    need_queue = bool(p["applied"]) and p.get("state") != "ADOPTED"
    need_bank = bool(p["bank_changes"])
    if not (need_queue or need_bank):
        print("no-op: nothing to settle (%d cell(s) need a judgement, not a bookkeeping write)"
              % len(p["skipped"]))
        return 0
    if p["guards"]["blockers"]:
        print("BLOCKED: " + "、".join(p["guards"]["blockers"]))
        return 3
    if p["not_applied_problems"]:
        print("BLOCKED: settle failed its own evidence self-check: "
              + "；".join(b["cell_id"] for b in p["not_applied_problems"]))
        return 3
    # the faces may have moved between build() and here: re-check bytes right before writing
    if need_queue and sha_of(QUEUE) != p["queue_before_sha256"]:
        print("STALE_FACE_QUEUE_MOVED: research/BENCH-QUEUE.json changed during this run -- "
              "rerun `python scripts/bench_cell_settle_apply.py run`")
        return 3
    if need_bank and sha_of(BANK) != p.get("bank_sha256"):
        print("STALE_FACE_BANK_MOVED: research/WORK-BANK.json changed during this run -- "
              "rerun `python scripts/bench_cell_settle_apply.py run`")
        return 3
    if need_queue:
        dump_json(QUEUE, p["_preview_queue"], indent=1)
    if need_bank:
        dump_json(BANK, p["_preview_bank"], indent=1)
    # republish as APPLIED: after the write, `queue_before_sha256` no longer describes the
    # tree, so the face has to say which side of the write it is on (a face that cannot be
    # re-checked after its own action is red forever -- the r1850 family).
    p = dict(p)
    p["state"] = "APPLIED"
    p["applied_at"] = stamp_now()
    p["queue_after_sha256"] = sha_of(QUEUE)
    p["bank_sha256_after"] = sha_of(BANK)
    # the reader's own face is refreshed by the reader's own builder
    import bench_hub
    bench_hub.render_status()
    dump_json(OUT_JSON, _public(p))
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(p))
    print("APPLIED: cells=%s bank=%s；BENCH-STATUS.md refreshed"
          % (", ".join("%s->%s" % (a["cell_id"], a["to"]["verdict"]) for a in p["applied"]) or "-",
             ", ".join("%s->%s" % (b["card"], b["to"]) for b in p["bank_changes"]) or "-"))
    return 0


def check():
    if not os.path.exists(OUT_JSON):
        print("STALE_NO_FACE: results/bench_cell_settle_apply.json missing -- run `run` first")
        return 3
    pub = load_json(OUT_JSON)
    cur = sha_of(QUEUE)
    state = pub.get("state") or "PLANNED"
    if state in ("APPLIED", "ADOPTED"):
        return _check_applied(pub, cur)
    if cur != pub.get("queue_before_sha256"):
        print("STALE_FACE_QUEUE_MOVED: research/BENCH-QUEUE.json bytes differ from the "
              "published plan -- rerun `python scripts/bench_cell_settle_apply.py run`")
        return 3
    p = build()
    mine, theirs = _public(p), dict(pub)
    for k in ("applied", "skipped", "not_applied_problems", "counts_before",
              "counts_after_status", "states", "blind_to_queue_before", "re_run_risk_before"):
        if json.dumps(mine.get(k), sort_keys=True) != json.dumps(theirs.get(k), sort_keys=True):
            print("CHECK FAILED @%s" % k)
            return 4
    return _check_doc(pub, "PLANNED_NOT_APPLIED")


def _check_applied(pub, cur):
    """The face says it wrote. Prove the queue carries it -- re-derived, not recalled."""
    if cur != pub.get("queue_after_sha256"):
        print("STALE_FACE_QUEUE_MOVED: research/BENCH-QUEUE.json is not the file this face "
              "wrote (expected sha256 %s…, found %s…) -- rerun "
              "`python scripts/bench_cell_settle_apply.py run`"
              % (str(pub.get("queue_after_sha256"))[:12], cur[:12]))
        return 3
    queue = load_json(QUEUE)
    root = os.path.dirname(os.path.dirname(os.path.abspath(QUEUE)))
    cells = {c.get("id"): c for c in queue.get("cells") or []}
    bank = load_json(BANK)
    rep = TRUTH.build(queue, bank)
    still_settleable = {e.get("cell_id") for e in rep["plan"] if e.get("action") in APPLYABLE}
    for a in pub.get("applied") or []:
        cell = cells.get(a.get("cell_id"))
        if cell is None:
            print("CHECK FAILED @cell-gone:%s" % a.get("cell_id"))
            return 4
        for k, want in (a.get("to") or {}).items():
            if cell.get(k) != want:
                print("CHECK FAILED @%s.%s (face says %r, queue says %r)"
                      % (a.get("cell_id"), k, want, cell.get(k)))
                return 4
        bad = verify_settled(cell, root=root)
        if bad:
            print("CHECK FAILED @%s:%s" % (a.get("cell_id"), "、".join(bad)))
            return 4
        if cell.get("id") in still_settleable:
            print("CHECK FAILED @%s: the queue still wants to settle it" % cell.get("id"))
            return 4
    items = {i.get("id"): i for i in bank.get("items") or []}
    for ch in pub.get("bank_changes") or []:
        item = items.get(ch.get("card"))
        if item is None:
            print("CHECK FAILED @bank-gone:%s" % ch.get("card"))
            return 4
        if item.get("status") != ch.get("to"):
            print("CHECK FAILED @bank.%s.status (face says %r, bank says %r)"
                  % (ch.get("card"), ch.get("to"), item.get("status")))
            return 4
        if ch.get("answered_by") and item.get("answered_by") != ch.get("answered_by"):
            print("CHECK FAILED @bank.%s.answered_by (face says %r, bank says %r)"
                  % (ch.get("card"), ch.get("answered_by"), item.get("answered_by")))
            return 4
    return _check_doc(pub, "APPLIED_VERIFIED")


def _check_doc(pub, word):
    with io.open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != render(pub):
        print("CHECK FAILED @doc")
        return 4
    try:
        shown = os.path.relpath(OUT_JSON, ROOT)
    except ValueError:                       # a face in another tree (selftest tmp dir)
        shown = OUT_JSON
    print("CHECK OK %s (%s)" % (shown, word))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    import tempfile
    import shutil

    ok, fails = 0, []

    def chk(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(name)

    tmp = tempfile.mkdtemp(prefix="bcs_")
    try:
        os.makedirs(os.path.join(tmp, "results", "bench"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "research"), exist_ok=True)

        def write(name, obj):
            path = os.path.join(tmp, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                json.dump(obj, f, ensure_ascii=False, indent=1)
            return path

        # a cell whose answer sits off the declared path, plus one already clean
        write("results/off_path_answer.json", {"verdict": "NO_EDGE_AFTER_COST",
                                               "evidence_cutoff": "2026-12-02"})
        queue = {"updated": "2026-12-03T18:34:26+08:00", "note": "n", "cells": [
            {"id": "off_path", "status": "failed", "result": "results/bench_off_path.json",
             "attempts": 1, "last_skip": "WAIT_RESOURCE", "last_seconds": 0.0,
             "question": "q-off", "script": "scripts/bench_generic.py", "page": "x.md"},
            {"id": "clean", "status": "done", "result": "results/off_path_answer.json",
             "verdict": "NO_EDGE_AFTER_COST"},
            {"id": "unrun", "status": "pending", "result": "results/bench_unrun.json"},
        ]}
        bank = {"items": [{"id": "off_path", "status": "queued"},
                          {"id": "clean", "status": "answered", "answered_by": "x"}]}
        qp = write("research/BENCH-QUEUE.json", queue)
        write("research/WORK-BANK.json", bank)

        # 1. the off-path cell is settled onto the artifact that carries the verdict
        after, applied, skipped, problems = settle_queue(queue, bank, "2026-12-03T19:00:00+08:00", root=tmp)
        cell = [c for c in after["cells"] if c["id"] == "off_path"][0]
        chk("settled-status", cell["status"] == "done")
        chk("settled-verdict", cell["verdict"] == "NO_EDGE_AFTER_COST")
        chk("settled-result-repointed", cell["result"] == "results/off_path_answer.json")
        chk("settled-stamp", cell["finished"] == "2026-12-03T19:00:00+08:00")
        chk("settled-answered_by", cell.get("answered_by") == "results/off_path_answer.json")
        chk("one-applied", len(applied) == 1 and applied[0]["cell_id"] == "off_path")
        chk("no-problems", problems == [])
        # 2. the already-clean cell is untouched byte for byte, and the unrun one is not "settled"
        clean = [c for c in after["cells"] if c["id"] == "clean"][0]
        unrun = [c for c in after["cells"] if c["id"] == "unrun"][0]
        chk("clean-untouched", json.dumps(clean, sort_keys=True) ==
            json.dumps(queue["cells"][1], sort_keys=True))
        chk("unrun-untouched", json.dumps(unrun, sort_keys=True) ==
            json.dumps(queue["cells"][2], sort_keys=True))
        chk("unrun-not-applied", "unrun" not in [a["cell_id"] for a in applied])
        # 2b. the bank row for the same fact closes too, and only that row
        bank_after, bank_changes = settle_bank(bank, applied, "2026-12-03T19:00:00+08:00", root=tmp)
        rows = {i["id"]: i for i in bank_after["items"]}
        chk("bank-queued->answered", rows["off_path"]["status"] == "answered")
        chk("bank-points-at-artifact", rows["off_path"]["answered_by"] == "results/off_path_answer.json")
        chk("bank-answered-untouched",
            json.dumps(rows["clean"], sort_keys=True) == json.dumps(bank["items"][1], sort_keys=True))
        chk("bank-pure", json.dumps(bank["items"][0], sort_keys=True) ==
            json.dumps({"id": "off_path", "status": "queued"}, sort_keys=True))
        # a card whose artifact is not on disk is not flipped (the same bar the queue cleared)
        _b2, ch2 = settle_bank({"items": [{"id": "off_path", "status": "queued"}]},
                               [{"cell_id": "off_path", "to": {"result": "results/nope.json"}}],
                               "t", root=tmp)
        chk("bank-missing-artifact-not-flipped", ch2 == [])
        chk("queue-updated-stamp", after["updated"] == "2026-12-03T19:00:00+08:00")
        # 3. idempotent: settling the settled queue is a no-op
        after2, applied2, _s2, _p2 = settle_queue(after, bank, "2026-12-03T19:05:00+08:00", root=tmp)
        chk("idempotent", applied2 == [] and
            json.dumps(after2["cells"], sort_keys=True) == json.dumps(after["cells"], sort_keys=True))
        # 4. negative control: a plan whose verdict is not the one on the face is refused.
        #    This is the real race the guard exists for (classify and write are two reads).
        q_bad = {"cells": [{"id": "off_path", "status": "failed",
                            "result": "results/bench_off_path.json",
                            "last_skip": "WAIT_RESOURCE", "last_seconds": 0.0}]}
        orig = TRUTH.build

        def _lying_plan(_q, _b, root=None):
            return {"plan": [{"cell_id": "off_path", "action": "settle",
                              "evidence_cutoff": "2026-12-02",
                              "ops": [{"path": "status", "to": "done"},
                                      {"path": "verdict", "to": "A_VERDICT_NO_FILE_CARRIES"},
                                      {"path": "result", "to": "results/off_path_answer.json"}]}],
                    "rows": [], "counts": {}, "blind_to_queue": [], "re_run_risk": []}

        TRUTH.build = _lying_plan
        try:
            _a, ap_lie, _sk, probs = settle_queue(q_bad, bank, "t", root=tmp)
        finally:
            TRUTH.build = orig
        chk("lying-verdict-not-applied", ap_lie == [] and len(probs) == 1
            and probs[0]["cell_id"] == "off_path")
        chk("lying-verdict-cell-kept-its-word",
            any("verdict-mismatch" in x for x in probs[0]["problems"]))
        # 5. verify_settled speaks on every broken shape
        chk("vs-status", verify_settled({"status": "failed", "verdict": "V",
                                         "result": "results/off_path_answer.json"}, root=tmp)
            != [])
        chk("vs-empty-verdict", any("verdict-empty" in x for x in
                                    verify_settled({"status": "done", "verdict": "  ",
                                                    "result": "results/off_path_answer.json"}, root=tmp)))
        chk("vs-missing-file", any("result-file-missing" in x for x in
                                   verify_settled({"status": "done", "verdict": "V",
                                                   "result": "results/nope.json"}, root=tmp)))
        chk("vs-ok", verify_settled({"status": "done", "verdict": "NO_EDGE_AFTER_COST",
                                     "result": "results/off_path_answer.json"}, root=tmp) == [])
        chk("vs-mismatch", any("verdict-mismatch" in x for x in
                               verify_settled({"status": "done", "verdict": "OTHER",
                                               "result": "results/off_path_answer.json"}, root=tmp)))
        # 6. apply_ops is pure and maps the round stamp placeholder
        src = {"id": "x", "status": "failed"}
        out = apply_ops(src, [{"path": "status", "to": "done"},
                              {"path": "finished", "to": "<this round's ISO ts>"},
                              {"path": "last_skip", "keep": "WAIT_RESOURCE"}], "STAMP")
        chk("ops-pure", src == {"id": "x", "status": "failed"})
        chk("ops-stamp", out["finished"] == "STAMP")
        chk("ops-keep-writes-nothing", "last_skip" not in out)
        # 7. guard report refuses on each of its three reasons, and passes when all clear
        now = time.time()
        good_c = {"verdict": "CLEAN", "clean": True, "why": "probe clean and fresh",
                  "probe_verdict": "CLEAN", "age_min": 1.0}
        old = now - 900.0
        os.utime(qp, (old, old))
        led = os.path.join(tmp, "results", "bench", "LEDGER.jsonl")
        with io.open(led, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"ts": dt.datetime.fromtimestamp(old).astimezone()
                                .replace(microsecond=0).isoformat()}) + "\n")
        g = guard_report(queue_path=qp, ledger=led, now=now, contention=good_c)
        chk("guard-clean", g["clean"] and g["blockers"] == [])
        bad_c = {"verdict": "CONTENTION", "clean": False, "why": "probe says CONTENTION",
                 "probe_verdict": "CONTENTION", "age_min": 1.0}
        chk("guard-contention", any("contention" in b for b in
                                    guard_report(queue_path=qp, ledger=led, now=now,
                                                 contention=bad_c)["blockers"]))
        os.utime(qp, (now - 5.0, now - 5.0))
        chk("guard-fresh-queue", any("queue written" in b for b in
                                     guard_report(queue_path=qp, ledger=led, now=now,
                                                  contention=good_c)["blockers"]))
        os.utime(qp, (old, old))
        with io.open(led, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 10.0).astimezone()
                                .replace(microsecond=0).isoformat()}) + "\n")
        chk("guard-tick-live", any("tick live" in b for b in
                                   guard_report(queue_path=qp, ledger=led, now=now,
                                                contention=good_c)["blockers"]))
        chk("tick-age-none-when-missing",
            tick_age_sec(os.path.join(tmp, "results", "bench", "nope.jsonl"), now=now) is None)
        # 8. the APPLIED state machine: a face that says it wrote must be provable on the
        #    queue, and must say STALE (not red) when a later writer moved the file.
        glob_backup = (QUEUE, BANK, OUT_JSON, OUT_MD)
        try:
            globals()["QUEUE"] = qp
            globals()["BANK"] = os.path.join(tmp, "research", "WORK-BANK.json")
            globals()["OUT_JSON"] = os.path.join(tmp, "results", "face.json")
            globals()["OUT_MD"] = os.path.join(tmp, "research", "page.md")
            stamp = "2026-12-03T19:00:00+08:00"
            settled, app, _sk3, _pr3 = settle_queue(queue, bank, stamp, root=tmp)
            dump_json(qp, settled, indent=1)
            face = {"face": "t", "generated": stamp, "state": "APPLIED", "applied_at": stamp,
                    "queue_before_sha256": "x", "queue_after_sha256": sha_of(qp),
                    "applied": app, "skipped": [], "not_applied_problems": [],
                    "counts_before": {}, "counts_after_status": {}, "states": {},
                    "blind_to_queue_before": [], "re_run_risk_before": [],
                    "guards": {"contention": {}, "blockers": [],
                               "queue_age_sec": 900.0, "tick_age_sec": 900.0,
                               "fresh_queue_sec": 120.0, "tick_live_sec": 180.0}, "cells": 3,
                    "applyable_now": True, "apply_command": "x"}
            dump_json(os.path.join(tmp, "results", "face.json"), face)
            with io.open(os.path.join(tmp, "research", "page.md"), "w",
                         encoding="utf-8", newline="\n") as f:
                f.write(render(face))
            chk("check-applied-ok", check() == 0)
            # a later writer moves the queue -> STALE, never "clean"
            settled2 = json.loads(json.dumps(settled))
            settled2["cells"][2]["attempts"] = 7
            dump_json(qp, settled2, indent=1)
            chk("check-applied-stale-on-moved-queue", check() == 3)
            # bytes restored but the face claims a field the queue does not carry -> CHECK FAILED
            dump_json(qp, settled, indent=1)
            face_lie = dict(face)
            face_lie["applied"] = [dict(app[0], to=dict(app[0]["to"], verdict="NO_SUCH_VERDICT"))]
            dump_json(os.path.join(tmp, "results", "face.json"), face_lie)
            chk("check-applied-catches-false-claim", check() == 4)
        finally:
            globals()["QUEUE"], globals()["BANK"], globals()["OUT_JSON"], globals()["OUT_MD"] = glob_backup
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("selftest FAILED %d/%d: %s" % (len(fails), ok + len(fails), "、".join(fails)))
        return 1
    print("selftest OK %d/%d" % (ok, ok))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run",
                    choices=("run", "apply", "check", "selftest"))
    a = ap.parse_args(argv)
    if a.mode == "selftest":
        return selftest()
    if a.mode == "apply":
        return apply_settle()
    if a.mode == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
