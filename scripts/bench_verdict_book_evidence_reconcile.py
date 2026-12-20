"""Reconcile the published verdict book's "missing evidence" rows against answers on disk.

Why
---
research/BENCH-VERDICT-BOOK.md (built 2026-12-13 16:09) prints a section
"缺证据的行" naming 8 bench cells whose result face it could not open
(`results/bench_<id>.json MISSING`). Every one of those 8 cells has since
been answered: six by bespoke etf_book_* / etf_* scripts whose bank answer
pointers work_bank_supply_truth now reads, and two by the witness faces
bench_blocked_cells_answer_witness wrote on 2026-12-20 (r2874).

The book itself is a shared face and has not been rebuilt yet -- the chain
leg that rebuilds it (`bench_verdict_book`, check `--verify` rc3 STALE) has
not reached its turn in the 581-leg chain. This probe is read-only: it
re-derives the book in memory from the same modules the book itself uses
(bench_verdict_book.build + work_bank_supply_truth.build -- never a copy of
the join), diffs the published face against it, and writes a small
reconciliation face a reader can use until the rebuild lands.

Nothing here edits the book, the bank, the queue, or any result face.

Usage
-----
  python scripts/bench_verdict_book_evidence_reconcile.py run       # write face
  python scripts/bench_verdict_book_evidence_reconcile.py check     # re-derive, compare
  python scripts/bench_verdict_book_evidence_reconcile.py selftest  # offline legs

Verdict rule (frozen before any number was read)
------------------------------------------------
  EVIDENCE_STILL_MISSING
      the fresh re-derive still has at least one missing-evidence card
  PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE
      the published book names missing cards, the fresh re-derive names none,
      and every reclaimed result path exists on disk
  BOOK_STALE_ONLY
      neither list is non-empty, but at least one card row moved (arms split,
      verdict or digest changed)
  BOOK_CURRENT
      neither list is non-empty and no card row moved
  UNCLASSIFIED
      anything else (a named missing card whose reclaimed path is not on disk)
"""
from __future__ import annotations

import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import bench_verdict_book as vb  # noqa: E402  (same join, never re-implemented)
import work_bank_supply_truth as supply  # noqa: E402

OUT = os.path.join(ROOT, "results", "bench_verdict_book_reconcile.json")
CMDS = ("run", "check", "selftest")

RULE = (
    "EVIDENCE_STILL_MISSING if fresh missing>0; "
    "PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE if published missing>0 and fresh "
    "missing==0 and every reclaimed result path exists; BOOK_STALE_ONLY if both "
    "missing lists are empty and at least one card row moved; BOOK_CURRENT if "
    "both lists are empty and no card row moved; else UNCLASSIFIED."
)


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def _idx(rows):
    out = {}
    for r in rows or []:
        out.setdefault(r.get("id"), []).append(r)
    return out


def _arms(rows):
    return [r.get("arm") for r in rows or [] if r.get("arm") not in (None, "")]


def _norm_rows(rows):
    return sorted(
        (r.get("arm") or "", r.get("verdict") or "", r.get("disposition") or "",
         r.get("result") or "", bool(r.get("result_present")),
         r.get("evidence_digest") or "")
        for r in rows or []
    )


def fresh_book():
    """Re-derive the verdict book in memory from its own inputs (read-only)."""
    return vb.build(supply.build(supply._load(supply.BANK), supply._load(supply.QUEUE)))


def reconcile(published, fresh, exists=None):
    """Compare the published book with a fresh re-derive; return a face dict."""
    if exists is None:
        exists = os.path.exists
    pm = list(published.get("missing_evidence") or [])
    fm = list(fresh.get("missing_evidence") or [])
    pi, fi = _idx(published.get("rows")), _idx(fresh.get("rows"))

    rows = []
    for cid in sorted(set(pi) | set(fi)):
        p, f = pi.get(cid) or [], fi.get(cid) or []
        changed = _norm_rows(p) != _norm_rows(f)
        if not changed and cid not in pm and cid not in fm:
            continue
        p_res = sorted({r.get("result") for r in p if r.get("result")})
        f_res = sorted({r.get("result") for r in f if r.get("result")})
        reclaimed = cid in pm
        path_ok = all(bool(exists(x if os.path.isabs(x) else os.path.join(ROOT, x)))
                      for x in (f_res or [])) if f_res else False
        if sorted(set(p_res)) != sorted(set(f_res)):
            change = "path_repaired"
        elif len(p) != len(f):
            change = "arms_split"
        else:
            change = "refreshed"
        rows.append({
            "id": cid,
            "was_missing": reclaimed,
            "still_missing": cid in fm,
            "published_results": p_res,
            "fresh_results": f_res,
            "fresh_path_exists": path_ok,
            "published_present": any(bool(r.get("result_present")) for r in p),
            "fresh_present": all(bool(r.get("result_present")) for r in f) if f else False,
            "published_arms": _arms(p),
            "fresh_arms": _arms(f),
            "fresh_verdicts": sorted({(r.get("verdict") or "") for r in f}),
            "fresh_disposition": sorted({(r.get("disposition") or "") for r in f}),
            "evidence_digest": (f[0].get("evidence_digest") if f else None),
            "change": change,
        })

    reclaimed_rows = [r for r in rows if r["was_missing"]]
    if fm:
        verdict = "EVIDENCE_STILL_MISSING"
    elif pm and reclaimed_rows and all(r["fresh_path_exists"] for r in reclaimed_rows):
        verdict = "PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE"
    elif not pm and not fm and rows:
        verdict = "BOOK_STALE_ONLY"
    elif not pm and not fm and not rows:
        verdict = "BOOK_CURRENT"
    else:
        verdict = "UNCLASSIFIED"

    drift = vb.classify_drift(published, fresh)
    counts = {
        "published_cards": len(pi),
        "fresh_cards": len(fi),
        "published_rows": len(published.get("rows") or []),
        "fresh_rows": len(fresh.get("rows") or []),
        "published_missing": len(pm),
        "fresh_missing": len(fm),
        "reclaimed": len(reclaimed_rows),
        "reclaimed_paths_on_disk": sum(1 for r in reclaimed_rows if r["fresh_path_exists"]),
        "changed_cards": len(rows),
        "changed_rows": sum(1 for r in rows if r["change"] != "path_repaired"),
    }
    return {
        "schema": "bench-verdict-book-reconcile/v1",
        "generated": _now(),
        "evidence_cutoff": fresh.get("evidence_cutoff"),
        "published_generated": published.get("generated"),
        "published_evidence_cutoff": published.get("evidence_cutoff"),
        "published_source_digest": published.get("source_digest"),
        "fresh_source_digest": fresh.get("source_digest"),
        "drift": drift,
        "drift_rc": 0 if drift == "OK" else 3,
        "verdict": verdict,
        "rule": RULE,
        "counts": counts,
        "missing_published": pm,
        "missing_fresh": fm,
        "dispositions": {
            "published": (published.get("dispositions") or {}),
            "fresh": (fresh.get("dispositions") or {}),
        },
        "rows": rows,
        "next_action": (
            "clean window: run `python scripts/bench_verdict_book.py` (or the chain leg "
            "`bench_verdict_book`, which does --verify then refresh) once and the published "
            "book's 8 stale MISSING rows clear; this reconcile face becomes BOOK_CURRENT"
        ),
        "does_not_claim": [
            "does not rewrite the published verdict book or its page",
            "does not settle any queue cell: the two witness cards still read disposition UNKNOWN until bench_cell_settle_apply runs in a clean window",
            "does not re-judge any verdict: every verdict, digest and arm comes from bench_verdict_book.build",
        ],
    }


def _strip_generated(face):
    f = json.loads(json.dumps(face, ensure_ascii=False))
    f.pop("generated", None)
    return f


def check(face_path=None):
    path = face_path or OUT
    if not os.path.exists(path):
        print(f"STALE: reconcile face missing {os.path.relpath(path, ROOT)}")
        return 3
    try:
        with open(path, encoding="utf-8") as f:
            prev = json.load(f)
    except (OSError, ValueError) as e:
        print(f"CHECK FAILED: cannot read {os.path.relpath(path, ROOT)}: {e}")
        return 3
    published = vb._load(vb.OUT_JSON)
    fresh = fresh_book()
    cur = reconcile(published, fresh)
    if _strip_generated(prev) == _strip_generated(cur):
        c = cur["counts"]
        print(f"CHECK OK: reconcile re-derives from inputs (verdict {cur['verdict']}, "
              f"missing {c['published_missing']}->{c['fresh_missing']}, "
              f"reclaimed {c['reclaimed']})")
        return 0
    moved = (prev.get("evidence_cutoff") != cur.get("evidence_cutoff")
             or prev.get("published_source_digest") != cur.get("published_source_digest")
             or prev.get("fresh_source_digest") != cur.get("fresh_source_digest")
             or prev.get("published_generated") != cur.get("published_generated"))
    if moved:
        print(f"STALE: inputs moved since this face was written "
              f"(published digest {prev.get('published_source_digest')} -> "
              f"{cur.get('published_source_digest')}; fresh digest "
              f"{prev.get('fresh_source_digest')} -> {cur.get('fresh_source_digest')})")
    else:
        keys = sorted(k for k in set(prev) | set(cur) if k != "generated"
                      and prev.get(k) != cur.get(k))
        print("CHECK FAILED: reconcile face disagrees with a fresh derive on " + ", ".join(keys))
    return 3


def run():
    published = vb._load(vb.OUT_JSON)
    fresh = fresh_book()
    face = reconcile(published, fresh)
    _write_json(OUT, face)
    c = face["counts"]
    print(f"{face['verdict']} · published book {face['published_generated']} "
          f"cutoff {face['published_evidence_cutoff']} · fresh cutoff {face['evidence_cutoff']} · "
          f"drift {face['drift']} (rc {face['drift_rc']})")
    print(f"cards {c['published_cards']}->{c['fresh_cards']} · missing "
          f"{c['published_missing']}->{c['fresh_missing']} · reclaimed "
          f"{c['reclaimed']} (paths on disk {c['reclaimed_paths_on_disk']}) · "
          f"changed cards {c['changed_cards']}")
    for r in face["rows"]:
        if r["was_missing"]:
            arms = f" arms={len(r['fresh_arms'])}" if r["fresh_arms"] else ""
            print(f"  - {r['id']}: {r['published_results']} -> {r['fresh_results']} "
                  f"@{r['evidence_digest']} exists={r['fresh_path_exists']} "
                  f"verdict={r['fresh_verdicts']}{arms} [{r['change']}]")
    print(f"-> {os.path.relpath(OUT, ROOT)}")
    return 0


def selftest():
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))

    def book(rows, missing, generated="g-pub", digest="d-pub", cutoff="2026-12-13", src="s"):
        return {
            "generated": generated,
            "evidence_cutoff": cutoff,
            "source_digest": digest,
            "rows": rows,
            "missing_evidence": missing,
            "dispositions": {},
            "cards": len({r["id"] for r in rows}),
            "to_order": {},
        }

    def row(cid, result, present, digest, arm=None, verdict="V", disp="OTHER"):
        return {"id": cid, "arm": arm, "result": result, "result_present": present,
                "evidence_digest": digest, "verdict": verdict, "disposition": disp}

    # 1. the published book names a missing card; fresh resolves it and the path exists
    pub = book([row("a", "results/bench_a.json", False, None)], ["a"])
    fre = book([row("a", "results/real_a.json", True, "abc123", verdict="YES")], [],
               generated="g-new", digest="d-new", cutoff="2026-12-20")
    face = reconcile(pub, fre, exists=lambda p: p.endswith("real_a.json"))
    ok("stale book with a reclaimed path -> STALE_EVIDENCE_IS_COMPLETE",
       face["verdict"] == "PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE")
    ok("reclaimed count is 1 and path is on disk",
       face["counts"]["reclaimed"] == 1 and face["counts"]["reclaimed_paths_on_disk"] == 1)
    ok("reclaimed row carries the fresh path, digest and verdict",
       face["rows"][0]["fresh_results"] == ["results/real_a.json"]
       and face["rows"][0]["evidence_digest"] == "abc123"
       and face["rows"][0]["fresh_verdicts"] == ["YES"])
    ok("path change is labelled path_repaired",
       face["rows"][0]["change"] == "path_repaired")

    # 2. fresh still names a missing card
    fre2 = book([row("a", "results/bench_a.json", False, None)], ["a"])
    ok("fresh still missing -> EVIDENCE_STILL_MISSING",
       reconcile(pub, fre2, exists=lambda p: True)["verdict"] == "EVIDENCE_STILL_MISSING")

    # 3. identical books -> BOOK_CURRENT
    ok("no missing, no row moved -> BOOK_CURRENT",
       reconcile(fre, fre, exists=lambda p: True)["verdict"] == "BOOK_CURRENT")

    # 4. arms split: one published row -> four fresh arms on the same path
    pub4 = book([row("b", "results/real_b.json", True, "b0")], [])
    fre4 = book([row("b", "results/real_b.json", True, "b1", arm=f"arm{i}", verdict="NO_GAIN")
                 for i in range(1, 5)], [])
    face4 = reconcile(pub4, fre4, exists=lambda p: True)
    ok("arms split -> BOOK_STALE_ONLY and change arms_split",
       face4["verdict"] == "BOOK_STALE_ONLY" and face4["rows"][0]["change"] == "arms_split")
    ok("four fresh arms are carried", len(face4["rows"][0]["fresh_arms"]) == 4)

    # 5. named missing card whose reclaimed path is NOT on disk -> UNCLASSIFIED
    face5 = reconcile(pub, fre, exists=lambda p: False)
    ok("reclaimed path absent on disk -> UNCLASSIFIED",
       face5["verdict"] == "UNCLASSIFIED" and face5["counts"]["reclaimed_paths_on_disk"] == 0)

    # 6. drift classification is inherited from the book (STALE when inputs moved)
    ok("drift is STALE when source digests moved and rc is non-zero",
       face["drift"] == "STALE" and face["drift_rc"] == 3)

    # 7. unknown subcommand is refused before any write (rc2)
    before = os.path.exists(OUT) and os.path.getsize(OUT)
    rc_bad = main(["bogus"])
    after = os.path.exists(OUT) and os.path.getsize(OUT)
    ok("unknown subcommand -> rc2 and face untouched", rc_bad == 2 and before == after)

    # 8. check on a missing face path says STALE and exits non-zero
    missing = os.path.join(ROOT, "results", "_no_such_reconcile_face_r2875.json")
    ok("check on a missing face -> rc3", check(face_path=missing) == 3)

    passed = sum(1 for _, c in checks if c)
    for name, c in checks:
        print(("PASS " if c else "FAIL ") + name)
    print(f"selftest {passed}/{len(checks)}")
    return 0 if passed == len(checks) else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in CMDS:
        print("usage: bench_verdict_book_evidence_reconcile.py <run|check|selftest>")
        return 2
    cmd = argv[0]
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
