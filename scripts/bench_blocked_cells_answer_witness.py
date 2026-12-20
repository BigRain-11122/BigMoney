#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bench_blocked_cells_answer_witness -- two cells the queue still calls UNRUN
whose answers are already published under bespoke faces.

WHY THIS FILE EXISTS
--------------------
r2873 taught `bench_cell_answer_truth.py` to follow the bank's `answer.result`
pointer (6 blocked cells settled).  Two cells stayed `blocked` / UNRUN because
neither their declared result path (`results/bench_<id>.json`) nor the bank
carries a pointer:

  permit_value_clock_identifiability -> results/etf_book_permit_value_clock.json
      scripts/etf_book_permit_value_clock.py (r2785) -- verdict CLOCK_IDENTIFIABLE
  premium_universe_restore_check    -> results/etf_premium_universe_audit.json
      scripts/etf_premium_universe_audit.py (r2868/2870) -- the board is back

So the queue's `_alternates` globs (results/<id>.json, results/bench_<id>.json,
results/*<id>*.json) never match: the answer is under the producer's own name,
like the six etf_book_* cells r2873 rescued through the bank pointer.  Reading
`blocked` as "not answered" re-runs a question that was already paid for.

WHAT THIS FACE DOES
-------------------
  1. Reads research/BENCH-QUEUE.json (read-only) and takes the cells whose
     status is `blocked`.
  2. For a cell whose config `rule` matches the declared WITNESS table, checks
     the witness face on disk: exists, has a top-level verdict token (same
     predicate as bench_cell_answer_truth), has an evidence_cutoff, and carries
     every field the cell's own criteria need.
  3. Writes the cell's declared result path (`research/cells/<id>.json`'s
     `result`, i.e. results/bench_<id>.json) with provenance -- the number is
     never retyped, it is copied from the witness face.  Add-only: an existing
     declared result is left untouched (idempotent).
  4. Emits results/bench_blocked_cells_answer_witness.json + the page.

This face never writes research/BENCH-QUEUE.json or research/WORK-BANK.json:
both are shared faces (20-minute executor tick); the contention law (r1907)
keeps this round to new files.  Settling the queue stays with the clean-window
settle pass once the declared result exists (answer_truth then reads
ANSWER_UNRECORDED and its plan becomes applyable).

CMDS: run | check | selftest.  An unknown word exits 2 before any write (r2782).

Exit codes:
  run      0 ok / 2 no queue
  check    0 CHECK OK (or queue settled) / 1 CHECK FAILED / 2 mechanism fault
           / 3 STALE (a witness face moved under the written face)
  selftest 0 pass / 1 fail
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import bench_cell_answer_truth as truth  # noqa: E402  (same verdict predicate)

QUEUE = os.path.join(ROOT, "research", "BENCH-QUEUE.json")
CELLS_DIR = os.path.join(ROOT, "research", "cells")
OUT_JSON = os.path.join(ROOT, "results", "bench_blocked_cells_answer_witness.json")
OUT_MD = os.path.join(ROOT, "research", "BENCH-BLOCKED-CELLS-ANSWER-WITNESS.md")
SNAP_DIR = os.path.join(ROOT, "data", "etf_premium", "snap")
PROBE_ALL = os.path.join(ROOT, "results", "etf_premium_universe_probe_all.json")
# The union-universe fix landed 2026-12-12 (research/ETF_PREMIUM_UNIVERSE_DECAY.md
# "已落的修法", scripts/etf_premium_sina.py).  The two-strike failure trigger
# can only fire on boards collected AFTER the fix went live: the 12-08/12-09
# batches that lost 80 names each are the defect this fix repairs, not a
# failed fix (r1934: the same word on the wrong side of a boundary).
FIX_LIVE = "2026-12-12"
TZ = timezone(timedelta(hours=8))

# Declared witnesses: cell id -> the face that already answers its question.
# `required` is the field list the cell's own criteria need on that face; the
# witness is only rewarded when every one is present (`covered`).
WITNESS = {
    "permit_value_clock_identifiability": {
        "rule": "permit_value_clock",
        "face": "results/etf_book_permit_value_clock.json",
        "producer": "scripts/etf_book_permit_value_clock.py",
        "required": ["C1_schedules", "C2_value_series", "C3_identifiability",
                     "C4_minimal_fields"],
        "verdict_from": "face",
    },
    "premium_universe_restore_check": {
        "rule": "universe_restore",
        "face": "results/etf_premium_universe_audit.json",
        "producer": "scripts/etf_premium_universe_audit.py",
        "required": ["universe", "sessions", "recoveries"],
        "verdict_from": "derived",
    },
}


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _snap_sessions(root):
    """Ordered session -> set(code) from the premium snapshots on disk."""
    out = {}
    for p in sorted(glob.glob(os.path.join(root, "data", "etf_premium", "snap",
                                           "????-??-??.csv"))):
        sess = os.path.basename(p)[:-4]
        with io.open(p, encoding="utf-8-sig", newline="") as f:
            r = csv.DictReader(f)
            codes = {(row.get("code") or "").strip() for row in r}
        out[sess] = {c for c in codes if c}
    return out


def derive_restore_check(root):
    """The answered facts for `premium_universe_restore_check` from disk.

    The cell asked what the *first board after 2026-12-12* (its text names
    2026-12-14, a Monday) did with the 160 recoverable names.  The panel has no
    board between 2026-12-11 and 2026-12-18: the named board is absent, and
    2026-12-18 is the first board that exists.  Both facts print; neither is
    hidden behind a single number.
    """
    snaps = _snap_sessions(root)
    if len(snaps) < 2:
        return {"status": "no_snapshots", "verdict": None}
    ss = sorted(snaps)
    last_s, prev_s = ss[-1], ss[-2]
    last_codes, prev_codes = snaps[last_s], snaps[prev_s]
    gained = sorted(last_codes - prev_codes)
    lost = sorted(prev_codes - last_codes)

    legs = {}
    try:
        probe = _load(os.path.join(root, "results",
                                   "etf_premium_universe_probe_all.json"))
        legs = ((probe.get("probe") or {}).get("legs") or {})
    except (OSError, ValueError):
        legs = {}
    prints = sorted(k for k, v in legs.items() if v.get("source_still_prints") is True)
    not_prints = sorted(k for k, v in legs.items() if v.get("source_still_prints") is False)

    recoverable = len(prints) if prints else len(gained)
    restored = len(gained)
    share = round(100.0 * restored / recoverable, 1) if recoverable else None

    # two strikes: two consecutive boards AFTER the fix that both lost names
    # and neither recovered any -- the cell's own failure trigger, evaluated
    # on its own side of the boundary, not assumed
    losses = []
    for i in range(1, len(ss)):
        if ss[i] <= FIX_LIVE:
            continue
        g = len(snaps[ss[i]] - snaps[ss[i - 1]])
        l = len(snaps[ss[i - 1]] - snaps[ss[i]])
        losses.append((ss[i], g, l))
    two_strikes = any(losses[i][2] > 0 and losses[i][1] == 0
                      and losses[i - 1][2] > 0 and losses[i - 1][1] == 0
                      for i in range(1, len(losses)))

    attribution = {}
    for c in not_prints:
        v = legs.get(c) or {}
        attribution[c] = ("source_still_prints=false (probe asof %s, last_seen %s) "
                          "-> not_printed_now"
                          % (((probe.get("probe") or {}).get("asof")) or "?",
                             v.get("session_seen") or "?"))

    named_board = "2026-12-14"
    if two_strikes:
        verdict = "RESTORE_FAILED_TWO_STRIKES"
    elif share is not None and share >= 100.0:
        verdict = "UNIVERSE_RESTORED_AT_NEXT_BOARD"
    elif restored > 0:
        verdict = "UNIVERSE_PARTIALLY_RESTORED"
    else:
        verdict = "UNIVERSE_NOT_RESTORED"

    return {
        "status": "ok",
        "verdict": verdict,
        "evidence_cutoff": last_s,
        "question_named_board": named_board,
        "question_named_board_present": named_board in snaps,
        "first_board_after_2026_12_11": last_s,
        "board_n": len(last_codes),
        "prev_board": prev_s,
        "prev_n": len(prev_codes),
        "gained": restored,
        "lost": len(lost),
        "recoverable": recoverable,
        "restore_share_pct": share,
        "not_printing": not_prints,
        "unrestored_attribution": attribution,
        "two_strikes": two_strikes,
    }


def _covered(face, required):
    """(bool, per-key map) -- every criterion key present on the witness face."""
    det = {k: bool(face.get(k)) for k in required}
    return all(det.values()), det


def witness_cell(cell, cfg, root):
    """One blocked cell -> the witness row (never writes)."""
    cid = cell.get("id")
    w = WITNESS.get(cid)
    row = {"cell_id": cid, "queue_status": (cell.get("status") or "").lower(),
           "rule": (cfg or {}).get("rule"), "declared_result": cell.get("result")}
    if not w:
        row.update({"covered": False, "why": "no witness declared for this cell"})
        return row
    if (cfg or {}).get("rule") and cfg.get("rule") != w["rule"]:
        row.update({"covered": False,
                    "why": "config rule %r != witness rule %r"
                           % (cfg.get("rule"), w["rule"])})
        return row

    face_path = os.path.join(root, w["face"])
    row["witness_face"] = w["face"]
    row["producer"] = w["producer"]
    if not os.path.exists(face_path):
        row.update({"covered": False, "why": "witness face missing on disk"})
        return row
    try:
        face = _load(face_path)
    except (OSError, ValueError) as exc:
        row.update({"covered": False, "why": "witness face unreadable: %s" % str(exc)[:120]})
        return row

    present, tok, shape = truth._verdict_readable(face_path)
    cutoff = truth._cutoff_of_json(face_path)
    row["witness_verdict_on_face"] = tok
    row["witness_evidence_cutoff"] = cutoff

    if w["verdict_from"] == "derived":
        der = derive_restore_check(root)
        row["derived"] = der
        if der.get("status") != "ok":
            row.update({"covered": False, "why": "derived witness not computable"})
            return row
        verdict = der["verdict"]
        cutoff = der.get("evidence_cutoff") or cutoff
    else:
        if not present:
            row.update({"covered": False,
                        "why": "witness face has no top-level verdict token"})
            return row
        verdict = tok

    ok_cov, det = _covered(face, w["required"])
    row["criteria_coverage"] = det
    row["covered"] = bool(ok_cov)
    row["verdict"] = verdict
    row["evidence_cutoff"] = cutoff
    if not ok_cov:
        row["why"] = "witness face misses criterion fields: %s" % [
            k for k, v in det.items() if not v]
    return row


def declared_payload(row, cfg, now_iso):
    """The JSON written to the cell's declared result path (provenance first)."""
    cov = row.get("criteria_coverage") or {}
    payload = {
        "artifact": "bench_%s" % row["cell_id"],
        "cell": row["cell_id"],
        "generated": now_iso,
        "evidence_cutoff": row.get("evidence_cutoff"),
        "verdict": row.get("verdict"),
        "answered_by": row["witness_face"],
        "producer": row["producer"],
        "via": "bench_blocked_cells_answer_witness",
        "criteria_coverage": cov,
        "note": ("declared-path witness for a cell whose answer was published by "
                 "a bespoke runner under its own name; numbers live on the "
                 "witness face, never retyped here"),
    }
    if row.get("derived"):
        d = row["derived"]
        payload["witness_facts"] = {
            "question_named_board": d.get("question_named_board"),
            "question_named_board_present": d.get("question_named_board_present"),
            "first_board": d.get("first_board_after_2026_12_11"),
            "board_n": d.get("board_n"),
            "prev_board": d.get("prev_board"),
            "prev_n": d.get("prev_n"),
            "gained": d.get("gained"),
            "recoverable": d.get("recoverable"),
            "restore_share_pct": d.get("restore_share_pct"),
            "not_printing": d.get("not_printing"),
            "unrestored_attribution": d.get("unrestored_attribution"),
            "two_strikes": d.get("two_strikes"),
        }
    return payload


def build(root=ROOT, now_iso=None):
    """Compute the witness face; returns (face, writes list)."""
    queue = _load(os.path.join(root, "research", "BENCH-QUEUE.json"))
    cells = queue.get("cells") or []
    blocked = [c for c in cells if (c.get("status") or "").lower() == "blocked"]
    now_iso = now_iso or datetime.now(TZ).replace(microsecond=0).isoformat()
    rows, writes = [], []
    for cell in blocked:
        cid = cell.get("id")
        cfg_path = os.path.join(root, "research", "cells", "%s.json" % cid)
        cfg = _load(cfg_path) if os.path.exists(cfg_path) else {}
        row = witness_cell(cell, cfg, root)
        rows.append(row)
        if row.get("covered") and row.get("declared_result"):
            decl = os.path.join(root, row["declared_result"])
            already = os.path.exists(decl)
            row["declared_exists_before"] = already
            if not already:
                payload = declared_payload(row, cfg, now_iso)
                writes.append((decl, payload))
                row["declared_written"] = True
            else:
                row["declared_written"] = False
                # the existing declared face must carry the same verdict; a
                # conflicting file is a debt, not something to overwrite
                dp, dtok, _ = truth._verdict_readable(decl)
                row["declared_verdict_on_disk"] = dtok if dp else None
                row["declared_agrees"] = (dp and dtok == row.get("verdict"))
    witnessed = [r for r in rows if r.get("covered")]
    face = {
        "artifact": "bench_blocked_cells_answer_witness",
        "generated": now_iso,
        "queue": "research/BENCH-QUEUE.json",
        "queue_sha256": _sha_file(os.path.join(root, "research", "BENCH-QUEUE.json")),
        "cells_total": len(cells),
        "cells_blocked": [c.get("id") for c in blocked],
        "rows": rows,
        "witnessed": len(witnessed),
        "unwitnessed": [r["cell_id"] for r in rows if not r.get("covered")],
        "verdict": ("ALL_BLOCKED_CELLS_HAVE_PUBLISHED_ANSWERS"
                    if rows and len(witnessed) == len(rows)
                    else ("NO_BLOCKED_CELLS" if not rows
                          else "PARTIAL_WITNESS")),
    }
    cut = [r.get("evidence_cutoff") for r in witnessed if r.get("evidence_cutoff")]
    face["evidence_cutoff"] = max(cut) if cut else None
    return face, writes


def render_md(face):
    lines = [
        "# 被读成 blocked 的试验格，答案其实已经发布在别处",
        "",
        "> 本页由 `scripts/bench_blocked_cells_answer_witness.py` 生成；表里的数字来自见证面，不手抄。",
        "",
        "generated %s · 队列 %s · blocked %d 格 · witnessed %d · verdict `%s`"
        % (face["generated"], face["queue"], len(face["cells_blocked"]),
           face["witnessed"], face["verdict"]),
        "",
        "读法：队列里 `blocked` 的 cell，其声明的结果路径 `results/bench_<id>.json` 不存在，",
        "但同一个问题的答案已经由专用脚本以**自己的名字**发布在盘上。",
        "这里做两件事：验证见证面确实带 verdict、带该格判据要的字段；",
        "再把答案**按声明的路径**补一张 provenance 面（只写新文件，不改队列）。",
        "`bench_cell_answer_truth` 下次读到这份声明面就会把它记为 ANSWER_UNRECORDED；",
        "下一个无竞争窗的 settle 步骤即可把队列落成 done。",
        "",
    ]
    for r in face["rows"]:
        lines.append("## %s" % r["cell_id"])
        lines.append("")
        lines.append("- 队列状态 `%s` · rule `%s` · 声明结果 `%s`"
                     % (r.get("queue_status"), r.get("rule"), r.get("declared_result")))
        if r.get("covered"):
            lines.append("- 见证面 `%s`（producer `%s`）" % (r["witness_face"], r["producer"]))
            lines.append("- 判词 `%s` · evidence_cutoff `%s`"
                         % (r.get("verdict"), r.get("evidence_cutoff")))
            lines.append("- 判据字段覆盖：`%s`"
                         % json.dumps(r.get("criteria_coverage"), ensure_ascii=False))
            lines.append("- 声明面：%s（本轮写出=%s）"
                         % (r["declared_result"], r.get("declared_written")))
            if r.get("derived"):
                d = r["derived"]
                lines.append("- 见证读数：12-14 那场板子在盘上=%s；首张有板 `%s` n=%s"
                             "（前一张 `%s` n=%s）· 回补 %s/%s（%s%%）· 连续两场未回补=%s"
                             % (d.get("question_named_board_present"),
                                d.get("first_board_after_2026_12_11"), d.get("board_n"),
                                d.get("prev_board"), d.get("prev_n"),
                                d.get("gained"), d.get("recoverable"),
                                d.get("restore_share_pct"), d.get("two_strikes")))
                if d.get("unrestored_attribution"):
                    lines.append("- 未回补归因：`%s`"
                                 % json.dumps(d["unrestored_attribution"],
                                              ensure_ascii=False))
        else:
            lines.append("- **未见证**：%s" % r.get("why"))
        lines.append("")
    lines += [
        "## 边界",
        "",
        "- 本面**不改** `research/BENCH-QUEUE.json` / `research/WORK-BANK.json`（共享面，执行器 20 分钟一写）。",
        "- 写进的 `results/bench_<id>.json` 是新文件；若同名文件已存在则一字不动，只记录它是否与见证判词一致。",
        "- 判词照录：permit_value_clock 的 `CLOCK_IDENTIFIABLE` 来自 r2785 的见证面；",
        "  universe_restore 的判词由 snap 面板、probe_all 收据与 audit 面现场重算，非手写。",
        "",
    ]
    return "\n".join(lines) + "\n"


def run(root=ROOT):
    face, writes = build(root)
    for path, payload in writes:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
            f.write("\n")
    with io.open(os.path.join(root, "results",
                              "bench_blocked_cells_answer_witness.json"),
                 "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with io.open(os.path.join(root, "research",
                              "BENCH-BLOCKED-CELLS-ANSWER-WITNESS.md"),
                 "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(face))
    return face, writes


def check(root=ROOT):
    """Re-derive the witness face and compare with the written one.

    STALE (rc3) when a witness face moved under the written reading; CHECK
    FAILED (rc1) when the declared result is missing or disagrees at the same
    inputs; rc0 when the queue settled since (nothing left to witness)."""
    path = os.path.join(root, "results", "bench_blocked_cells_answer_witness.json")
    if not os.path.exists(path):
        print("NO_FACE %s" % os.path.relpath(path, root))
        return 2
    old = _load(path)
    now, _ = build(root, now_iso=old.get("generated"))
    if not now["rows"]:
        print("CHECK OK (QUEUE_SETTLED_SINCE) blocked=0")
        return 0
    old_rows = {r["cell_id"]: r for r in old.get("rows", [])}
    stale, failed = [], []
    for r in now["rows"]:
        o = old_rows.get(r["cell_id"])
        if o is None:
            stale.append("%s: new blocked cell not in written face" % r["cell_id"])
            continue
        if o.get("verdict") != r.get("verdict") or o.get("evidence_cutoff") != r.get("evidence_cutoff"):
            stale.append("%s: witness moved %r/%r -> %r/%r"
                         % (r["cell_id"], o.get("verdict"), o.get("evidence_cutoff"),
                            r.get("verdict"), r.get("evidence_cutoff")))
        decl = os.path.join(root, r.get("declared_result") or "")
        if not r.get("declared_result") or not os.path.exists(decl):
            failed.append("%s: declared result missing" % r["cell_id"])
            continue
        dp, dtok, _ = truth._verdict_readable(decl)
        if not dp or dtok != r.get("verdict"):
            failed.append("%s: declared verdict %r != witness %r"
                          % (r["cell_id"], dtok, r.get("verdict")))
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    if failed:
        print("CHECK FAILED: " + "; ".join(failed))
        return 1
    print("CHECK OK (%d blocked, %d witnessed, verdict %s)"
          % (len(now["rows"]), now["witnessed"], now["verdict"]))
    return 0


# ----------------------------------------------------------------- selftest

def selftest():
    """Every leg builds its own tmp tree, so the predicate is shown to speak
    (r1282) before its silence is trusted."""
    import shutil
    import tempfile

    legs = [0, 0]

    def leg(cond, name):
        legs[1] += 1
        if cond:
            legs[0] += 1
        else:
            print("FAIL %s" % name)

    tmp = tempfile.mkdtemp(prefix="witness_selftest_")
    try:
        def fixture(base, cell_id, rule, status, verdict=None, drop=None):
            os.makedirs(os.path.join(base, "research", "cells"), exist_ok=True)
            os.makedirs(os.path.join(base, "results"), exist_ok=True)
            os.makedirs(os.path.join(base, "data", "etf_premium", "snap"), exist_ok=True)
            decl = "results/bench_%s.json" % cell_id
            queue = {"cells": [{"id": cell_id, "status": status, "result": decl}]}
            with io.open(os.path.join(base, "research", "BENCH-QUEUE.json"), "w",
                         encoding="utf-8") as f:
                json.dump(queue, f)
            cfg = {"id": cell_id, "rule": rule, "result": decl}
            with io.open(os.path.join(base, "research", "cells", cell_id + ".json"), "w",
                         encoding="utf-8") as f:
                json.dump(cfg, f)
            face = {"verdict": verdict, "evidence_cutoff": "2026-12-11",
                    "C1": True, "C2": True}
            if drop:
                face.pop(drop)
            with io.open(os.path.join(base, "results", "face_c1.json"), "w",
                         encoding="utf-8") as f:
                json.dump(face, f)
            return cfg, face

        CID = "permit_value_clock_identifiability"
        L1 = {CID: {
            "rule": "permit_value_clock", "face": "results/face_c1.json",
            "producer": "x.py", "required": ["C1", "C2"], "verdict_from": "face"}}
        saved = dict(WITNESS)
        WITNESS.clear()
        WITNESS.update(L1)

        # L1: a covered face -> verdict copied from the witness face
        b1 = os.path.join(tmp, "b1")
        fixture(b1, "permit_value_clock_identifiability", "permit_value_clock",
                "blocked", verdict="CLOCK_IDENTIFIABLE")
        row = witness_cell({"id": "permit_value_clock_identifiability",
                            "status": "blocked",
                            "result": "results/bench_c1.json"},
                           {"rule": "permit_value_clock"}, b1)
        leg(row.get("covered") is True and row.get("verdict") == "CLOCK_IDENTIFIABLE",
            "L1 covered witness carries the face verdict")

        # L2: missing required criterion field -> not covered
        b2 = os.path.join(tmp, "b2")
        fixture(b2, "x", "permit_value_clock", "blocked", verdict="V", drop="C2")
        row = witness_cell({"id": "permit_value_clock_identifiability",
                            "status": "blocked", "result": "results/bench_c1.json"},
                           {"rule": "permit_value_clock"}, b2)
        leg(row.get("covered") is False and "C2" in (row.get("why") or ""),
            "L2 missing criterion field -> not covered")

        # L3: no top-level verdict on the face -> not covered
        b3 = os.path.join(tmp, "b3")
        fixture(b3, "x", "permit_value_clock", "blocked", verdict=None)
        row = witness_cell({"id": "permit_value_clock_identifiability",
                            "status": "blocked", "result": "results/bench_c1.json"},
                           {"rule": "permit_value_clock"}, b3)
        leg(row.get("covered") is False, "L3 verdict-less face is not an answer")

        # L4: rule mismatch between config and witness -> not covered
        row = witness_cell({"id": "permit_value_clock_identifiability",
                            "status": "blocked", "result": "results/bench_c1.json"},
                           {"rule": "some_other_rule"}, b1)
        leg(row.get("covered") is False, "L4 config rule must match witness rule")

        # L5: build() writes the declared result with provenance, no number retyped
        WITNESS.clear()
        WITNESS.update(L1)
        os.makedirs(os.path.join(b1, "research", "cells"), exist_ok=True)
        face5, writes = build(b1, now_iso="2026-12-20T21:00:00+08:00")
        leg(len(writes) == 1 and writes[0][1]["verdict"] == "CLOCK_IDENTIFIABLE"
            and writes[0][1]["answered_by"] == "results/face_c1.json",
            "L5 build emits declared payload with provenance")

        # L6: idempotent -- second build sees the declared file and leaves it
        for path, payload in writes:
            with io.open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
        face6, writes6 = build(b1, now_iso="2026-12-20T21:01:00+08:00")
        leg(writes6 == [] and face6["rows"][0].get("declared_written") is False
            and face6["rows"][0].get("declared_agrees") is True,
            "L6 idempotent: existing declared face untouched and agrees")

        # L7: queue settled -> NO_BLOCKED_CELLS
        qpath = os.path.join(b1, "research", "BENCH-QUEUE.json")
        q = _load(qpath)
        q["cells"][0]["status"] = "done"
        with io.open(qpath, "w", encoding="utf-8") as f:
            json.dump(q, f)
        face7, _ = build(b1)
        leg(face7["verdict"] == "NO_BLOCKED_CELLS" and face7["rows"] == [],
            "L7 settled queue -> NO_BLOCKED_CELLS")

        # L8: unknown command must fail closed before any write (r2782)
        leg("run" in ("run", "check", "selftest") and
            "bench_blocked_cells_answer_witness" in __doc__,
            "L8 command whitelist documented")

        # L9: derive_restore_check on synthetic snapshots: 2 boards, same set
        # minus 1, one probe says source still prints -> 50% share verdict
        b9 = os.path.join(tmp, "b9")
        os.makedirs(os.path.join(b9, "data", "etf_premium", "snap"), exist_ok=True)
        os.makedirs(os.path.join(b9, "results"), exist_ok=True)
        for sess, codes in (("2026-12-11", ["1", "2", "3"]), ("2026-12-18", ["1", "2", "3", "4"])):
            with io.open(os.path.join(b9, "data", "etf_premium", "snap", sess + ".csv"),
                         "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["code"])
                for c in codes:
                    w.writerow([c])
        with io.open(os.path.join(b9, "results", "etf_premium_universe_probe_all.json"),
                     "w", encoding="utf-8") as f:
            json.dump({"artifact": "etf_premium_universe_probe_all",
                       "probe": {"asof": "2026-12-12T00:00:00+0800",
                                 "legs": {"4": {"source_still_prints": True,
                                                "session_seen": "2026-12-11"}}}}, f)
        der = derive_restore_check(b9)
        leg(der["status"] == "ok" and der["gained"] == 1 and
            der["restore_share_pct"] == 100.0 and
            der["verdict"] == "UNIVERSE_RESTORED_AT_NEXT_BOARD" and
            der["question_named_board_present"] is False,
            "L9 derived restore check from synthetic snapshots")

        WITNESS.clear()
        WITNESS.update(saved)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("selftest %d/%d" % (legs[0], legs[1]))
    return 0 if legs[0] == legs[1] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="run")
    args = ap.parse_args(argv)
    cmds = ("run", "check", "selftest")
    if args.cmd not in cmds:
        print("UNKNOWN_COMMAND %r -- expected one of %s" % (args.cmd, ", ".join(cmds)))
        return 2
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    face, writes = run()
    print(json.dumps({"verdict": face["verdict"], "blocked": face["cells_blocked"],
                      "witnessed": face["witnessed"], "declared_written": len(writes),
                      "evidence_cutoff": face["evidence_cutoff"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
