"""Is the board's supply red a real shortage, or a bank that never got flipped?

The board reads W1_supply as red -- "no open question left" -- and its own
on_red text says that is the one red a person must clear by writing card #21.
Two different things wear that same red:

  * nobody wrote the next question (a real supply failure), and
  * the questions were answered, but the rows were never moved off "queued",
    so the probe counts zero (a stale bank).

Those want opposite fixes, so the red has to be split before anyone acts on it.
This audit answers exactly one question per bank row, from published faces
only: does a research page exist that names this cell id and prints a
cutoff + verdict line? Nothing is written back -- work_bank_apply.py owns the
bank and refuses under contention; this tool only reads the bank and the pages.

Output: results/work_bank_page_audit.json + research/WORK-BANK-PAGE-AUDIT.md

Exit codes: 0 = audit written, 2 = mechanism error.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK = os.path.join(ROOT, "research", "WORK-BANK.json")
OUT_JSON = os.path.join(ROOT, "results", "work_bank_page_audit.json")
OUT_MD = os.path.join(ROOT, "research", "WORK-BANK-PAGE-AUDIT.md")
CST = timezone(timedelta(hours=8))

CELL_RE = re.compile(r"cell\s+`([^`]+)`")
VERDICT_RE = re.compile(r"cutoff\s+(\d{4}-\d{2}-\d{2})\s*·\s*\*\*([A-Z][A-Z0-9_]*)\*\*")
ANSWERED_STATUSES = ("done", "answered")


def now_iso():
    return datetime.now(CST).replace(microsecond=0).isoformat()


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def page_of(item):
    """Where this row's reader page lives.

    r2315: a row may declare its own page.  The bench family writes
    ``research/BENCH-<ID>.md``, but a face that already publishes a page under its
    own name (``research/IDX-FUT-BASIS-FUNDING.md``) must not be sent off to
    re-run a line that is already written -- this audit used to read only the
    family default and called that page "unrun" (r98: missing != absent).
    """
    declared = (item.get("page") or "").strip()
    if declared:
        return os.path.join(ROOT, declared.replace("/", os.sep))
    return os.path.join(ROOT, "research", "BENCH-%s.md" % item["id"].upper())


def result_of(item):
    declared = (item.get("result") or "").strip()
    if declared and os.path.exists(os.path.join(ROOT, declared.replace("/", os.sep))):
        return declared
    item_id = item["id"]
    for rel in ("results/%s.json" % item_id,
                "results/bench_%s.json" % item_id,
                "results/bench_%s.json" % item_id.lower()):
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            return rel
    return None


def classify(item):
    """answered | live | page_no_verdict | unrun | blocked -- read from faces, not from status."""
    if (item.get("status") or "") == "blocked":
        return {"state": "blocked", "why": item.get("blocked_reason") or "blocked on data"}

    # A recurring row keeps its state in a live face, not in a BENCH-*.md page.
    # Calling it "unrun" would send the next round off to re-run a line that is
    # already accruing daily.
    if item.get("recurring") or item.get("recur_hours"):
        return {"state": "live", "why": "recurring row: state lives in its own results dir"}

    pg = page_of(item)
    if not os.path.exists(pg):
        return {"state": "unrun",
                "why": "no research page at %s" % os.path.relpath(pg, ROOT).replace("\\", "/")}

    with io.open(pg, encoding="utf-8", errors="replace") as fh:
        text = fh.read()

    if item["id"] not in set(CELL_RE.findall(text)):
        return {"state": "page_no_verdict", "why": "page exists but never names cell %s" % item["id"]}
    m = VERDICT_RE.search(text)
    if not m:
        return {"state": "page_no_verdict", "why": "page names the cell but prints no cutoff+verdict line"}

    return {
        "state": "answered",
        "cutoff": m.group(1),
        "verdict": m.group(2),
        "page": os.path.relpath(pg, ROOT).replace("\\", "/"),
        "result": result_of(item),
    }


def audit(bank):
    rows = []
    for item in bank.get("items", []):
        c = classify(item)
        stale = c["state"] == "answered" and item.get("status") not in ANSWERED_STATUSES
        rows.append({
            "id": item.get("id"),
            "bank_status": item.get("status"),
            "declared_target_edge_pp": item.get("target_edge_pp"),
            "state": c["state"],
            "verdict": c.get("verdict"),
            "cutoff": c.get("cutoff"),
            "page": c.get("page"),
            "result": c.get("result"),
            "why": c.get("why"),
            "stale_row": stale,
        })

    counts = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    stale_n = sum(1 for r in rows if r["stale_row"])
    runnable_n = counts.get("unrun", 0) + counts.get("page_no_verdict", 0)

    if stale_n and runnable_n:
        verdict = "SUPPLY_RED_IS_A_STALE_BANK_WITH_RUNNABLE_BACKLOG"
        fix = ("%d answered row(s) still read queued and %d row(s) have criteria but no page -- flip the "
               "first with bank_apply.py --apply, run the second." % (stale_n, runnable_n))
    elif stale_n:
        verdict = "SUPPLY_RED_IS_REAL_BUT_BANK_STALE"
        fix = ("The red's conclusion holds -- there is no unanswered question left -- but its stated reason "
               "is wrong: %d row(s) were written and answered, then never flipped off queued. Flipping them "
               "does NOT turn the red green (no row becomes open); it only makes the bank readable. The red "
               "clears when card #21 is written and passes the power precheck." % stale_n)
    elif runnable_n:
        verdict = "SUPPLY_RED_IS_REAL_WITH_RUNNABLE_BACKLOG"
        fix = "%d question(s) have criteria but no page yet -- run them before writing card #21." % runnable_n
    else:
        verdict = "SUPPLY_RED_IS_REAL_NO_BACKLOG"
        fix = "every row is answered or blocked on data: card #21 is genuinely missing."

    return {
        "generated": now_iso(),
        "evidence_cutoff": max([r["cutoff"] for r in rows if r.get("cutoff")] or [None]) or None,
        "bank": os.path.relpath(BANK, ROOT).replace("\\", "/"),
        "rows_total": len(rows),
        "counts": counts,
        "stale_rows": stale_n,
        "runnable_rows": runnable_n,
        "verdict": verdict,
        "next_action": fix,
        "rows": rows,
    }


def write_md(rep):
    L = [
        "# 作业银行 vs 已发布研究页的对账",
        "",
        "generated %s | 银行 %d 条 | %s" % (
            rep["generated"], rep["rows_total"],
            " · ".join("%s=%d" % (k, v) for k, v in sorted(rep["counts"].items()))),
        "",
        "**判词 %s**" % rep["verdict"],
        "",
        rep["next_action"],
        "",
        "判据：一条题只有在自己的研究页存在、页里点名 cell id、并印出 cutoff+判决词时才算答过；",
        "只有页没有判决词的是草稿，不算答；银行里的 status 字段不参与判读，只用来标出「该翻没翻」的行。",
        "",
        "| 题 | 银行状态 | 判读 | 判决 | cutoff | 结果件 | 单位边际目标 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rep["rows"]:
        L.append("| %s%s | %s | %s | %s | %s | %s | %s |" % (
            r["id"], " [stale]" if r["stale_row"] else "", r["bank_status"] or "-", r["state"],
            r["verdict"] or "—", r["cutoff"] or "—", r["result"] or "—",
            ("%.1fpp" % r["declared_target_edge_pp"]) if r["declared_target_edge_pp"] is not None else "—"))
    L += ["", "## 该翻没翻的行", ""]
    stale = [r for r in rep["rows"] if r["stale_row"]]
    if stale:
        for r in stale:
            L.append("- `%s` 读 %s，但 %s 已印 %s（cutoff %s）" % (
                r["id"], r["bank_status"], r["page"], r["verdict"], r["cutoff"]))
    else:
        L.append("- 无")
    L += ["", "## 有判据但还没页面（可跑）", ""]
    runnable = [r for r in rep["rows"] if r["state"] in ("unrun", "page_no_verdict")]
    if runnable:
        for r in runnable:
            L.append("- `%s`：%s" % (r["id"], r["why"]))
    else:
        L.append("- 无")
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


def selftest():
    legs = []

    legs.append(("verdict_line_parses", bool(VERDICT_RE.search(
        "cell `x` · type `y` · rule `z` · cutoff 2026-11-26 · **NO_EDGE**"))))
    legs.append(("draft_has_no_verdict", not VERDICT_RE.search("cell `x` · draft")))
    # negative control for the cell-naming leg: a page naming another cell must not answer
    legs.append(("foreign_cell_not_answer",
                 "pair_all10_60d" not in set(CELL_RE.findall("cell `pair_index_60d` · x"))))
    legs.append(("missing_page_is_unrun",
                 classify({"id": "zz_no_such_cell", "status": "queued"})["state"] == "unrun"))
    legs.append(("blocked_short_circuits",
                 classify({"id": "zz_no_such_cell", "status": "blocked"})["state"] == "blocked"))
    legs.append(("known_row_answers", classify({"id": "pair_index_60d", "status": "queued"})["state"] == "answered"))
    # a recurring row is alive, not missing: sending a round to "run" it would re-derive
    # a face that already accrues daily
    legs.append(("recurring_is_live_not_unrun",
                 classify({"id": "zz_no_such_cell", "status": "queued", "recurring": True})["state"] == "live"))
    # r2315: a row that declares its own page is read there, and a row whose page lives
    # under its own name must not be reported against the bench family default
    _declared = page_of({"id": "zz_row", "page": "research/IDX-FUT-BASIS-FUNDING.md"})
    legs.append(("declared_page_is_used",
                 _declared.replace("\\", "/").endswith("research/IDX-FUT-BASIS-FUNDING.md")))
    legs.append(("undeclared_page_is_family_default",
                 page_of({"id": "pool_row"}).replace("\\", "/").endswith("research/BENCH-POOL_ROW.md")))
    # the two names must be different, or the leg above would pass for the wrong reason
    legs.append(("declared_page_differs_from_default",
                 page_of({"id": "basis_timing_funding_impact",
                          "page": "research/IDX-FUT-BASIS-FUNDING.md"}).replace("\\", "/")
                 != page_of({"id": "basis_timing_funding_impact"}).replace("\\", "/")))
    for n, ok in legs:
        print("%-26s %s" % (n, "PASS" if ok else "FAIL"))
    print("%d/%d legs PASS" % (sum(1 for _, ok in legs if ok), len(legs)))
    return 0 if all(ok for _, ok in legs) else 1


def main():
    if "--selftest" in sys.argv:
        return selftest()
    try:
        bank = load(BANK)
    except Exception as e:  # noqa: BLE001
        print("MECHANISM_ERROR %s" % e)
        return 2
    rep = audit(bank)
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    write_md(rep)
    print("[work_bank_page_audit] bank=%d %s stale_rows=%d runnable=%d -> %s" % (
        rep["rows_total"],
        " ".join("%s=%d" % (k, v) for k, v in sorted(rep["counts"].items())),
        rep["stale_rows"], rep["runnable_rows"], rep["verdict"]))
    print("[work_bank_page_audit] next: %s" % rep["next_action"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
