"""Supply truth for the research work bank (research/WORK-BANK.json).

Why this exists
---------------
`scripts/bench_refill.py` writes only one edge of the card's lifecycle: it
flips `open` -> `queued` when it takes a card into the bench queue. Nothing
ever writes the outcome back. So the 18 cards that the queue answered on
2026-11-24 still read `queued`, and every reader -- including
`bench_refill.py --status` and `block_board.probe_supply` -- has to guess
whether `queued` means "in flight" or "finished weeks ago".

The two guesses cost differently:
  * read as "in flight"  -> the line looks busy while it has actually run dry
                            (this is what happened: 18 queued, 0 real work left)
  * read as "answered"   -> the supply block stays red for the only honest
                            reason: nobody has authored card #21.

This module does the join and prints the three states a supply decision needs:
answered / in flight / never taken. Read-only: it never writes the bank.

Usage
-----
  python scripts/work_bank_supply_truth.py            # write json + page
  python scripts/work_bank_supply_truth.py --check    # selftest, offline
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK = os.path.join(ROOT, "research", "WORK-BANK.json")
QUEUE = os.path.join(ROOT, "research", "BENCH-QUEUE.json")
OUT_JSON = os.path.join(ROOT, "results", "work_bank_supply_truth.json")
OUT_MD = os.path.join(ROOT, "research", "WORK-BANK-SUPPLY.md")

ANSWERED = "ANSWERED"
IN_FLIGHT = "IN_FLIGHT"
UNTAKEN = "UNTAKEN"
BLOCKED = "BLOCKED"
STRANDED = "STRANDED"
# bank row says `answered` but the token could not be read: a debt, not a gap
ANSWERED_UNPROVEN = "ANSWERED_UNPROVEN"

IN_FLIGHT_CELL_STATES = ("pending", "running", "failed")
OPEN_BANK_STATES = ("open",)
# a card whose answer was published on another face before it was ever queued
ANSWERED_STATE = "answered"


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _split_sources(rel):
    """`answered_by` is hand-written and comes in many shapes: one json path, a
    json + md + qa triple joined with ' + ' or ' · ', a path with a parenthetical
    QA note, or a prose pointer ('r2394 bm-c'). Only the path-shaped pieces can be
    read; the rest are named, not guessed."""
    if not isinstance(rel, str):
        return []
    text = rel
    extra = []
    for a, b in (("(", ")"), ("（", "）")):
        while a in text and b in text:
            i = text.index(a)
            j = text.index(b, i)
            extra.append(text[i + 1:j])
            text = text[:i] + text[j + 1:]
    parts = []
    for chunk in [text] + extra:
        for sep in (" + ", " · ", " | ", ", "):
            chunk = chunk.replace(sep, "\x00")
        parts.extend(chunk.split("\x00"))
    return [p.strip().strip("`").strip() for p in parts if p.strip()]


def _is_path_like(s):
    return "/" in s or "\\" in s


def _quote_candidates(quote):
    """The row's `answered_quote` is sometimes the bare verdict word and sometimes the
    verdict word plus the author's gloss ("SPREAD_ONLY (monotone with basis, ...)").
    The gloss is not required to appear in the file verbatim -- the verdict word is
    the token, and it is printed in capitals for exactly this reason."""
    out = []
    if isinstance(quote, str) and quote.strip():
        out.append(quote.strip())
        head = quote.strip().split()[0].strip("(:,")
        if head and head != out[0]:
            out.append(head)
    return out


# The card format that r2735 onwards uses carries a structured `answer` object
# (result / page / qa / verdict / reading) instead of a hand-written
# `answered_by` path. Those keys are the evidence; `answered_by` on the same
# rows is the signature ("bm-c"), and a signature is not a file path.
_ANSWER_PATH_KEYS = ("result", "page", "doc", "qa", "face", "evidence")


def _answer_block(item):
    ans = item.get("answer")
    return ans if isinstance(ans, dict) else None


def _answer_paths(item):
    ans = _answer_block(item)
    if not ans:
        return []
    out = []
    for k in _ANSWER_PATH_KEYS:
        for s in _split_sources(ans.get(k)):
            if _is_path_like(s) and s not in out:
                out.append(s)
    return out


def _verdict_of(item):
    ans = _answer_block(item)
    if ans is not None and ans.get("verdict"):
        return ans.get("verdict")
    if ans is None and isinstance(item.get("answer"), str):
        return item.get("answer")
    return item.get("answered_quote")


def _paths_of(item):
    raw = [item.get("answered_by"), item.get("answer_pointer"), item.get("evidence")]
    paths = []
    for r in raw:
        for s in _split_sources(r):
            if _is_path_like(s) and s not in paths:
                paths.append(s)
    for s in _answer_paths(item):
        if s not in paths:
            paths.append(s)
    return paths


def _prose_pointer(item):
    raw = [item.get("answered_by"), item.get("answer_pointer"), item.get("evidence")]
    named = [r for r in raw if isinstance(r, str) and r.strip() and not _is_path_like(r)]
    return " / ".join(named)


def _read(path):
    try:
        with io.open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _evidence_check(item, root=None):
    """Can this card prove it was answered? Returns (ok, detail).

    Three things had to be taught here, each from a real row in the bank:
      * the token may live in a research .md, not only in a json face (r2369's
        REBALANCE_DAY_FUNDING.md carries UNDERPOWERED_GAP_BELOW_LINE verbatim);
      * the pointer may be `answer_pointer` or `evidence` rather than `answered_by`,
        and several files may be joined with ' + ' / ' · ';
      * a row may carry its own `answer` prose next to the files that support it --
        then the audit trail is "those files are on disk", not "this sentence appears
        in them", because a ledger row is itself the answer record.

    Returning False never means "nobody did this"; it means the claim could not be
    read, and the caller reports it as a named debt.
    """
    base = root or ROOT
    paths = _paths_of(item)
    quotes = _quote_candidates(item.get("answered_quote"))
    answer = item.get("answer")
    block = _answer_block(item)
    if block is not None:
        # a structured answer block is itself the claim; its files are the proof
        inline = json.dumps(block, ensure_ascii=False)
    else:
        inline = answer.strip() if isinstance(answer, str) else ""
    existing = [p for p in paths if os.path.exists(os.path.join(base, p))]

    if paths and quotes:
        for s in existing:
            text = _read(os.path.join(base, s))
            if text is None:
                continue
            try:
                blob = json.dumps(json.loads(text), ensure_ascii=False)
            except ValueError:
                blob = text      # a .md answer is text, and its token still counts
            for q in quotes:
                if q in blob:
                    return True, "verdict token '%s' in %s" % (q, s)
    if inline and paths and existing and len(existing) == len(paths):
        return True, "inline answer + %d/%d evidence file(s) on disk" % (len(existing), len(paths))
    if not paths:
        prose = _prose_pointer(item)
        return False, ("evidence pointer is not a file path (%s)" % prose) if prose \
            else "the card names no evidence file/token"
    if quotes:
        return False, "verdict token %s absent from %s" % (quotes[0], ", ".join(paths))
    if inline:
        missing = [p for p in paths if p not in existing]
        return False, "inline answer but %d of %d evidence file(s) missing: %s" % (
            len(missing), len(paths), ", ".join(missing))
    return False, "the card names files (%s) but no verdict token" % ", ".join(paths)


def classify(item, cell, root=None):
    """One card -> one state. The order matters: a done cell always wins,
    because that is the whole point -- a card cannot be 'in flight' once its
    cell has a verdict.

    Returns (state, verdict, evidence) where evidence is a one-line pointer for a
    card whose bank row claims `answered`: either where the token was found, or why
    it could not be read. An unreadable claim is a bookkeeping debt, and it is
    reported as one -- it is NOT turned into "nobody has done this" (that bucket is
    what makes a round re-derive a finished face, r2392 family).
    """
    if cell is not None:
        st = (cell.get("status") or "").lower()
        if st == "done":
            return ANSWERED, cell.get("verdict"), None
        if st == "blocked" and (item.get("status") or "").lower() == ANSWERED_STATE:
            # A blocked cell is a dead channel, not a live one (r2767: the DCA
            # day-offset card was answered on its own face at 15:08 while the
            # generic cell gave up after 2 attempts at 15:14). Only the bank's
            # own claim plus evidence on disk overturns it -- a pending or
            # running cell still wins, because that one may really be moving.
            ok, detail = _evidence_check(item, root)
            if ok:
                return ANSWERED, _verdict_of(item), detail
        if st in IN_FLIGHT_CELL_STATES:
            return IN_FLIGHT, None, None
        return IN_FLIGHT, None, None  # unknown cell state: treat as still moving
    status = (item.get("status") or "").lower()
    # a card that names the face which already answered it is answered -- but only
    # if that face is on disk and still says so (r2314: the funding/impact card was
    # merged into the bank after its own answer had been published)
    if status == ANSWERED_STATE:
        ok, detail = _evidence_check(item, root)
        if ok:
            return ANSWERED, _verdict_of(item), detail
        return ANSWERED_UNPROVEN, None, detail
    if status in OPEN_BANK_STATES:
        return UNTAKEN, None, None
    if status == "blocked":
        return BLOCKED, None, None
    if status == "queued":
        # taken by refill, but its cell is gone -- not in flight, not answered
        return STRANDED, None, None
    return STRANDED, None, None


def build(bank, queue, root=None):
    cells = {c.get("id"): c for c in (queue.get("cells") or [])}
    rows = []
    for item in bank.get("items") or []:
        cid = item.get("id")
        cell = cells.get(cid)
        state, verdict, evidence = classify(item, cell, root=root)
        stale_cell = None
        if state == ANSWERED and (cell or {}).get("status") == "blocked":
            stale_cell = "blocked"
        rows.append({
            "id": cid,
            "bank_status": item.get("status"),
            "cell_status": (cell or {}).get("status"),
            "stale_cell": stale_cell,
            "state": state,
            "verdict": verdict if verdict is not None else (cell or {}).get("verdict"),
            "finished": (cell or {}).get("finished"),
            "result": (cell or {}).get("result"),
            "question": item.get("question") or item.get("title"),
            "evidence": evidence,
        })

    bank_ids = {i.get("id") for i in bank.get("items") or []}
    off_bank = []
    for cell in queue.get("cells") or []:
        if cell.get("id") in bank_ids:
            continue
        off_bank.append({
            "id": cell.get("id"),
            "cell_status": cell.get("status"),
            "verdict": cell.get("verdict"),
            "finished": cell.get("finished"),
            "result": cell.get("result"),
        })

    counts = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1

    untaken = counts.get(UNTAKEN, 0)
    in_flight = counts.get(IN_FLIGHT, 0)
    finished = [r["finished"] for r in rows + off_bank if r.get("finished")]
    return {
        "schema": "work-bank-supply-truth/v1",
        "evidence_cutoff": max(finished)[:10] if finished else None,
        "generated": None,  # filled by caller
        "bank_items": len(rows),
        "queue_cells": len(cells),
        "counts": counts,
        "supply": {
            # same question the block board asks, but asked with honest words
            "has_work_to_take": untaken + in_flight > 0,
            "untaken": untaken,
            "in_flight": in_flight,
            "answered": counts.get(ANSWERED, 0),
            # claims we could not read: excluded from "work to take" (re-deriving a
            # finished face is the expensive mistake) but printed with its reason
            "answered_unproven": counts.get(ANSWERED_UNPROVEN, 0),
            "read_as_in_flight_if_naive": counts.get(ANSWERED, 0) + counts.get(STRANDED, 0) + in_flight,
        },
        "rows": rows,
        "off_bank": off_bank,
    }


def render(report):
    s = report["supply"]
    c = report["counts"]
    lines = []
    lines.append("generated %s" % report["generated"])
    lines.append("evidence_cutoff %s" % report["evidence_cutoff"])
    lines.append("")
    lines.append("银行 %d 张卡 · 队列 %d 格 · 已答 %d / 在飞 %d / 未取 %d / 数据阻塞 %d / 悬空 %d / 答了但证不出 %d"
                 % (report["bank_items"], report["queue_cells"], c.get(ANSWERED, 0),
                    c.get(IN_FLIGHT, 0), c.get(UNTAKEN, 0), c.get(BLOCKED, 0), c.get(STRANDED, 0),
                    c.get(ANSWERED_UNPROVEN, 0)))
    lines.append("")
    if not s["has_work_to_take"]:
        lines.append("供给判词 = **无题可取**（未取 0 + 在飞 0）。红是真的红，但它的意思不是"
                     "「队列坏了」而是「没人写下第 %d 张卡」。" % (report["bank_items"] + 1))
    else:
        lines.append("供给判词 = 有题可取（未取 %d + 在飞 %d）。" % (s["untaken"], s["in_flight"]))
    lines.append("")
    stale = [r for r in report["rows"] if r.get("stale_cell")]
    if stale:
        lines.append("另有 %d 张卡的队列格是死通道（%s），但它们自己的答案面在盘上，所以按已答记；"
                     "这些格子需要清理或退役，否则下一轮还会有人把它读成「在飞」。"
                     % (len(stale), ", ".join(r["id"] for r in stale)))
        lines.append("")
    unproven = [r for r in report["rows"] if r["state"] == ANSWERED_UNPROVEN]
    if unproven:
        lines.append("另有 %d 张卡在银行里写着「已答」但证据读不出来。它们**不算可取**——重做一遍"
                     "已答的题比修一个指针贵得多——但也不是干净，逐张点名它的指针："
                     % len(unproven))
        lines.append("")
        for r in unproven:
            lines.append("* `%s` — %s" % (r["id"], r.get("evidence") or "no reason recorded"))
        lines.append("")
    lines.append("朴素读法会把 %d 张已答卡读成在飞（`queued` 一旦写下就再没人翻面），"
                 "差 %d 张。" % (s["read_as_in_flight_if_naive"], s["read_as_in_flight_if_naive"]))
    lines.append("")
    lines.append("| 卡 | 银行状态 | 格状态 | 判词 | 完成 |")
    lines.append("|---|---|---|---|---|")
    for r in report["rows"]:
        lines.append("| %s | %s | %s | %s | %s |" % (
            r["id"], r["bank_status"], r["cell_status"] or "-",
            (r["verdict"] if isinstance(r["verdict"], str) else json.dumps(r["verdict"], ensure_ascii=False))
            if r["verdict"] is not None else "-",
            (r["finished"] or "-")[:19]))
    lines.append("")
    lines.append("队列里不属于银行的格 %d 个——赚钱线（基差 carry/容量/时点）全在这一侧，"
                 "银行里一张都没有，所以银行答完 18 张也不等于研究面见底。" % len(report["off_bank"]))
    lines.append("")
    lines.append("| 格 | 状态 | 判词 | 完成 |")
    lines.append("|---|---|---|---|")
    for r in report["off_bank"]:
        v = r["verdict"]
        lines.append("| %s | %s | %s | %s |" % (
            r["id"], r["cell_status"],
            (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) if v is not None else "-",
            (r["finished"] or "-")[:19]))
    return "\n".join(lines) + "\n"


def _fixtures():
    bank = {"items": [
        {"id": "done_card", "status": "queued"},        # answered but still `queued`
        {"id": "flying", "status": "queued"},           # genuinely in flight
        {"id": "fresh", "status": "open"},              # never taken
        {"id": "blocked", "status": "blocked"},         # data blocked
        {"id": "lost", "status": "queued"},             # taken, cell gone
    ]}
    queue = {"cells": [
        {"id": "done_card", "status": "done", "verdict": "NO_EDGE", "finished": "2026-11-24T21:24:50+08:00"},
        {"id": "flying", "status": "pending"},
        {"id": "outsider", "status": "done", "verdict": "GO", "finished": "2026-11-24T21:43:53+08:00"},
    ]}
    return bank, queue


def selftest():
    bank, queue = _fixtures()
    rep = build(bank, queue)
    rows = {r["id"]: r for r in rep["rows"]}
    checks = []

    checks.append(("a done cell beats the stale `queued` word",
                   rows["done_card"]["state"] == ANSWERED))
    checks.append(("a pending cell is in flight",
                   rows["flying"]["state"] == IN_FLIGHT))
    checks.append(("an `open` card is untaken",
                   rows["fresh"]["state"] == UNTAKEN))
    checks.append(("a blocked card is blocked",
                   rows["blocked"]["state"] == BLOCKED))
    checks.append(("a queued card with no cell is stranded, not in flight",
                   rows["lost"]["state"] == STRANDED))
    checks.append(("answered count is 1, in flight is 1",
                   rep["counts"].get(ANSWERED) == 1 and rep["counts"].get(IN_FLIGHT) == 1))
    checks.append(("naive reader would see 3 in flight (answered+stranded+flying)",
                   rep["supply"]["read_as_in_flight_if_naive"] == 3))
    checks.append(("supply has work because one card is untaken",
                   rep["supply"]["has_work_to_take"] is True))
    checks.append(("cells outside the bank are reported, not silently dropped",
                   [r["id"] for r in rep["off_bank"]] == ["outsider"]))
    checks.append(("evidence_cutoff is the newest finishing date",
                   rep["evidence_cutoff"] == "2026-11-24"))

    # the negative control: take the untaken card away -> supply must flip red,
    # and it must flip red for the honest reason, not because a done card got
    # counted as flight.
    bank2 = {"items": [i for i in bank["items"] if i["id"] != "fresh"]}
    queue2 = {"cells": [c for c in queue["cells"] if c["id"] != "flying"]}
    rep2 = build(bank2, queue2)
    checks.append(("no untaken + nothing pending = no work to take",
                   rep2["supply"]["has_work_to_take"] is False))
    checks.append(("the red is not caused by the answered card",
                   rep2["counts"].get(ANSWERED) == 1))

    # r2314: a card can name the face that already answered it -- but the token has
    # to be on disk.  A story is not an answer, and neither is a token that lapsed.
    import tempfile
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    with io.open(os.path.join(d, "results", "fake_face.json"), "w", encoding="utf-8") as f:
        json.dump({"verdict": "GO_SURVIVES_THE_TWO_COSTS"}, f)
    pre = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                      "answered_by": "results/fake_face.json",
                      "answered_quote": "GO_SURVIVES_THE_TWO_COSTS"}]}
    rp = build(pre, {"cells": []}, root=d)
    checks.append(("a card answered by a face on disk reads answered",
                   rp["rows"][0]["state"] == ANSWERED))
    lapsed = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                         "answered_by": "results/fake_face.json",
                         "answered_quote": "NOT_THIS_TOKEN"}]}
    rl = build(lapsed, {"cells": []}, root=d)
    checks.append(("a lapsed token is a named debt, not 'nobody did this'",
                   rl["rows"][0]["state"] == ANSWERED_UNPROVEN
                   and "fake_face.json" in (rl["rows"][0]["evidence"] or "")))
    checks.append(("an unproven claim is not counted as work to take",
                   rl["supply"]["has_work_to_take"] is False
                   and rl["supply"]["answered_unproven"] == 1))
    missing = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                          "answered_by": "results/no_such_face.json",
                          "answered_quote": "GO_SURVIVES_THE_TWO_COSTS"}]}
    rm = build(missing, {"cells": []}, root=d)
    checks.append(("a card naming a face that is not on disk is unproven, named",
                   rm["rows"][0]["state"] == ANSWERED_UNPROVEN
                   and "no_such_face.json" in (rm["rows"][0]["evidence"] or "")))

    # r2369: five finished cards were re-offered as fresh work because their answer
    # was published as a research .md and this gate only read json. A .md token counts.
    with io.open(os.path.join(d, "results", "note.md"), "w", encoding="utf-8") as f:
        f.write("# note\n\nverdict: UNDERPOWERED_GAP_BELOW_LINE\n")
    md = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                     "answered_by": "results/note.md",
                     "answered_quote": "UNDERPOWERED_GAP_BELOW_LINE"}]}
    checks.append(("a research .md carrying the token closes the card",
                   build(md, {"cells": []}, root=d)["rows"][0]["state"] == ANSWERED))
    triple = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                         "answered_by": "results/gone.json + results/note.md + qa/x.md",
                         "answered_quote": "UNDERPOWERED_GAP_BELOW_LINE"}]}
    checks.append(("a ' + '-joined pointer is read source by source",
                   build(triple, {"cells": []}, root=d)["rows"][0]["state"] == ANSWERED))
    prose = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                        "answered_by": "r2394 bm-c",
                        "answered_quote": "ANY"}]}
    rpr = build(prose, {"cells": []}, root=d)
    checks.append(("a prose pointer is unproven and names itself",
                   rpr["rows"][0]["state"] == ANSWERED_UNPROVEN
                   and "not a file path" in (rpr["rows"][0]["evidence"] or "")))

    # two more real shapes from the bank: `answer_pointer` (+ parenthetical QA path)
    # instead of `answered_by`, and a row that carries its own `answer` prose.
    ptr = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                      "answered_by": "r2394 bm-c",
                      "answer_pointer": "results/note.md + results/gone.json (QA qa/x.md)"}]}
    checks.append(("an `answer_pointer` row reads its files, parenthetical included",
                   build(ptr, {"cells": []}, root=d)["rows"][0]["state"] == ANSWERED_UNPROVEN
                   and "results/note.md" in (build(ptr, {"cells": []}, root=d)["rows"][0]["evidence"] or "")))
    inline = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                         "answer": "IF +6.20% vs 1.48% (+4.72pp, permutation p=0.008)",
                         "evidence": "results/note.md · qa/x.md"}]}
    os.makedirs(os.path.join(d, "qa"), exist_ok=True)
    with io.open(os.path.join(d, "qa", "x.md"), "w", encoding="utf-8") as f:
        f.write("# qa\n")
    checks.append(("a row carrying its own answer needs its evidence files, not a token",
                   build(inline, {"cells": []}, root=d)["rows"][0]["state"] == ANSWERED))
    inline_bad = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                             "answer": "some prose answer that is long enough",
                             "evidence": "results/note.md · qa/gone.md"}]}
    rb = build(inline_bad, {"cells": []}, root=d)
    checks.append(("an inline answer with a missing evidence file is unproven, named",
                   rb["rows"][0]["state"] == ANSWERED_UNPROVEN
                   and "qa/gone.md" in (rb["rows"][0]["evidence"] or "")))

    # r2767: the card format from r2735 onwards carries a structured `answer`
    # object, and its `answered_by` is the signature ("bm-c"), not a path. The
    # reader used to look only at answered_by/answer_pointer/evidence, so three
    # finished cards read as "answered but unproven" while their faces sat on disk.
    struct = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                         "answered_by": "bm-c",
                         "answer": {"result": "results/note.md",
                                    "verdict": "DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER"}}]}
    rs = build(struct, {"cells": []}, root=d)
    checks.append(("a structured answer block proves itself from answer.result",
                   rs["rows"][0]["state"] == ANSWERED))
    checks.append(("the signature in answered_by is not used as evidence",
                   rs["rows"][0]["state"] == ANSWERED
                   and "bm-c" not in (rs["rows"][0]["evidence"] or "")))
    checks.append(("the verdict is read from the answer block, not the whole dict",
                   rs["rows"][0]["verdict"] == "DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER"))

    # r2767: a blocked cell is a dead channel (the generic cell gave up after 2
    # attempts) while the card was answered on a face of its own. It must not be
    # read as in flight, and the dead cell must still be named for clean-up.
    stalled = build(struct, {"cells": [{"id": "pre", "status": "blocked"}]}, root=d)
    checks.append(("a blocked cell does not hide a proven answer",
                   stalled["rows"][0]["state"] == ANSWERED))
    checks.append(("the dead cell is still named for clean-up",
                   stalled["rows"][0].get("stale_cell") == "blocked"))
    # the guard against over-fixing: a cell that may really be moving still wins
    live = build(struct, {"cells": [{"id": "pre", "status": "running"}]}, root=d)
    checks.append(("a running cell still wins over the bank's own claim",
                   live["rows"][0]["state"] == IN_FLIGHT))
    gone = {"items": [{"id": "pre", "status": ANSWERED_STATE,
                       "answered_by": "bm-c",
                       "answer": {"result": "results/no_such_own_face.json"}}]}
    rg = build(gone, {"cells": []}, root=d)
    checks.append(("a structured answer naming a missing face is unproven, named",
                   rg["rows"][0]["state"] == ANSWERED_UNPROVEN
                   and "no_such_own_face.json" in (rg["rows"][0]["evidence"] or "")))

    # r2314: the face has a reader in block_red_triage but no writer in the chain,
    # so its drift check must actually compare against a fresh build (r1282/r1850).
    import tempfile as _tf
    d2 = _tf.mkdtemp()
    pub = build(bank, queue)
    pub["generated"] = "2026-01-01T00:00:00+08:00"
    p_ok = os.path.join(d2, "same.json")
    with io.open(p_ok, "w", encoding="utf-8") as f:
        json.dump(pub, f, ensure_ascii=False)
    checks.append(("a face matching a fresh build verifies (generated is not a reading)",
                   verify(p_ok, bank, queue) == 0))
    pub2 = json.loads(json.dumps(pub))
    pub2["supply"]["untaken"] = 7
    p_bad = os.path.join(d2, "moved.json")
    with io.open(p_bad, "w", encoding="utf-8") as f:
        json.dump(pub2, f, ensure_ascii=False)
    checks.append(("a face whose supply count moved verifies STALE",
                   verify(p_bad, bank, queue) == 3))
    checks.append(("a missing face verifies STALE, not OK",
                   verify(os.path.join(d2, "nope.json"), bank, queue) == 3))

    bad = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(("PASS " if ok else "FAIL ") + n)
    print("selftest %d/%d" % (len(checks) - len(bad), len(checks)))
    return 0 if not bad else 3


def verify(out_json=None, bank=None, queue=None, root=None):
    """Published face vs a fresh build from the bank+queue bytes on disk.

    A check that only re-runs its own selftest can never say "I am out of date"
    (r1850): this one re-derives from today's inputs and compares.  The face has a
    reader (`block_red_triage` counts its rows) but had no writer in the S6 chain,
    so it used to sit on whatever state the last manual run left behind (r1282).
    """
    out = out_json or OUT_JSON

    def _show(p):
        try:
            return os.path.relpath(p, root or ROOT)
        except ValueError:          # a temp face on another drive is still a face
            return p

    if not os.path.exists(out):
        print("STALE face missing: %s" % _show(out))
        return 3
    try:
        with io.open(out, encoding="utf-8") as f:
            pub = json.load(f)
    except (OSError, ValueError) as exc:
        print("STALE face unreadable: %s" % exc)
        return 3
    fresh = build(bank if bank is not None else _load(BANK),
                  queue if queue is not None else _load(QUEUE),
                  root=root)

    def _strip(d):
        return {k: v for k, v in (d or {}).items() if k != "generated"}

    if json.dumps(_strip(fresh), sort_keys=True, ensure_ascii=False) == \
            json.dumps(_strip(pub), sort_keys=True, ensure_ascii=False):
        print("OK supply face matches a fresh build of the bank+queue")
        return 0
    moved = [k for k in ("bank_items", "queue_cells", "counts", "supply", "rows", "off_bank")
             if json.dumps(_strip(fresh).get(k), sort_keys=True) !=
                json.dumps(_strip(pub).get(k), sort_keys=True)]
    print("STALE supply face differs from a fresh build (bank or queue moved): %s"
          % ", ".join(moved))
    return 3


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="offline selftest")
    ap.add_argument("--verify", action="store_true",
                    help="drift check: published face vs a fresh build (rc3 = STALE)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    if a.check:
        return selftest()
    if a.verify:
        return verify()

    report = build(_load(BANK), _load(QUEUE))
    import datetime
    report["generated"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(report))

    if not a.quiet:
        s = report["supply"]
        print("bank %d · answered %d · in_flight %d · untaken %d · blocked %d · stranded %d · off_bank %d"
              % (report["bank_items"], s["answered"], s["in_flight"], s["untaken"],
                 report["counts"].get(BLOCKED, 0), report["counts"].get(STRANDED, 0),
                 len(report["off_bank"])))
        print("has_work_to_take=%s (naive reader would see %d in flight)"
              % (s["has_work_to_take"], s["read_as_in_flight_if_naive"]))
        print("-> %s" % os.path.relpath(OUT_JSON, ROOT))
        print("-> %s" % os.path.relpath(OUT_MD, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
