"""One ledger of every standard gate face in this repo.

Why this exists
---------------
r2660 published a capital-priority board that printed ``rev_osc_std`` as
UNMEASURED with the note "no live verdict face".  The verdict existed:
``results/rev_osc/p1_results.json`` (batch REV_OSC_STOCK_P1, 7 cells, every
cell below the g1'v2 line, and the cell the live paper account is actually
running -- FY_BG_TP8 -- reads sharpe -0.219 / max_dd -57.2%).

The board missed it because no face in this repo listed the others.  "Not
found" was printed as "not measured", and "not measured is not zero" then
read like a pass-shaped silence.  This script is that list.

It discovers every face under ``results/`` that carries the standard gate
shape (``gates`` -> per-cell ``{g1_prime_v2, dsr, g2}``), reads the numbers
out of the face itself (never from a constant in here), and publishes:

  * which batch judged which thing, on which evidence cutoff
  * how many of its cells clear the line, and the best cell's distance to it
  * whether the face says ADMITTED, NEGATIVE, or cannot be read (UNPARSED)

``find <key>`` answers "has this book been judged, and what did the judge say"
for one name.  ``check`` re-derives the ledger from the producer faces and
compares, so a stale ledger cannot outlive the faces it describes.

Usage::

    python scripts/judgment_face_ledger.py run       # publish results/judgment_face_ledger.json
    python scripts/judgment_face_ledger.py find rev_osc
    python scripts/judgment_face_ledger.py check
    python scripts/judgment_face_ledger.py selftest
"""
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

RESULTS = os.path.join(ROOT, "results")
OUT = os.path.join(RESULTS, "judgment_face_ledger.json")
SCHEMA = "judgment_face_ledger_v1"

# How deep into results/ to look.  The standard faces live at results/x.json
# and results/<batch_dir>/x.json; anything deeper is a per-cell artefact.
MAX_DEPTH = 2


def _json_paths():
    out = []
    for dirpath, dirnames, filenames in os.walk(RESULTS):
        rel = os.path.relpath(dirpath, RESULTS)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        for name in filenames:
            if name.endswith(".json"):
                out.append(os.path.join(dirpath, name))
    return sorted(out)


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_face(doc):
    """Read the standard gate shape out of one document, or None.

    A face qualifies when it has a non-empty ``gates`` dict and at least one
    cell that carries either ``g1_prime_v2`` or ``dsr``.  Every number comes
    from the document; nothing is inferred from a filename.
    """
    if not isinstance(doc, dict):
        return None
    gates = doc.get("gates")
    if not isinstance(gates, dict) or not gates:
        return None
    cells_root = doc.get("cells") if isinstance(doc.get("cells"), dict) else {}

    cells = []
    for cell, g in gates.items():
        if not isinstance(g, dict):
            continue
        g1 = g.get("g1_prime_v2") if isinstance(g.get("g1_prime_v2"), dict) else {}
        dsr_d = g.get("dsr") if isinstance(g.get("dsr"), dict) else {}
        g2 = g.get("g2") if isinstance(g.get("g2"), dict) else {}
        if not g1 and not dsr_d:
            continue
        sharpe = _num(g1.get("sharpe_full"))
        if sharpe is None:
            fallback = cells_root.get(cell)
            if isinstance(fallback, dict):
                x1 = fallback.get("x1") if isinstance(fallback.get("x1"), dict) else {}
                stats = x1.get("stats") if isinstance(x1.get("stats"), dict) else {}
                sharpe = _num(stats.get("sharpe_full"))
        line = None
        skill = g1.get("skill_line") if isinstance(g1.get("skill_line"), dict) else {}
        line = _num(skill.get("line"))
        pass_v2 = g1.get("pass_v2")
        pass_v2 = pass_v2 if isinstance(pass_v2, bool) else None
        line_ok = g1.get("line_ok")
        line_ok = line_ok if isinstance(line_ok, bool) else None
        ci_ok = g1.get("ci_lower_bound_positive")
        ci_ok = ci_ok if isinstance(ci_ok, bool) else None
        trade_gate = g1.get("trade_gate") if isinstance(g1.get("trade_gate"), dict) else {}
        trade_ok = trade_gate.get("dual_ok")
        trade_ok = trade_ok if isinstance(trade_ok, bool) else None
        blocked_by = []
        if pass_v2 is False:
            # r2576: a face can print a positive gap and still refuse; say which
            # limb of the gate refused, so a reader never has to guess.
            if line_ok is False:
                blocked_by.append("line")
            if ci_ok is False:
                blocked_by.append("bootstrap_ci")
            if trade_ok is False:
                # "not enough trades" and "not enough entries" are different
                # sentences: one asks for more names, the other for more history.
                if trade_gate.get("entries_ok") is False:
                    blocked_by.append("entries<{}".format(trade_gate.get("min")))
                elif trade_gate.get("trades_ok") is False:
                    blocked_by.append("trades<{}".format(trade_gate.get("min")))
                else:
                    blocked_by.append("trade_gate")
            if not blocked_by:
                blocked_by.append("declared")
        cells.append(
            {
                "cell": cell,
                "sharpe": sharpe,
                "line": line,
                "pass_v2": pass_v2,
                "line_ok": line_ok,
                "ci_lower_positive": ci_ok,
                "trade_ok": trade_ok,
                "n_entries": trade_gate.get("n_entries"),
                "n_trades": trade_gate.get("n_trades"),
                "blocked_by": blocked_by,
                "dsr": _num(dsr_d.get("dsr")),
                "family_pbo": _num(g2.get("family_pbo")),
                "evidence_cutoff": doc.get("evidence_cutoff"),
            }
        )
    if not cells:
        return None

    readable = [c for c in cells if c["sharpe"] is not None]
    judged = [c for c in cells if c["pass_v2"] is not None]
    if any(c["pass_v2"] is True for c in cells):
        verdict = "ADMITTED"
    elif not readable and not judged:
        verdict = "UNPARSED"
    else:
        verdict = "NEGATIVE"

    best = None
    if readable:
        best = max(readable, key=lambda c: c["sharpe"])
    gap = None
    if best is not None and best["line"] is not None:
        gap = round(best["sharpe"] - best["line"], 6)

    return {
        "batch": doc.get("batch"),
        "verdict": verdict,
        "evidence_cutoff": doc.get("evidence_cutoff"),
        "cells": len(cells),
        "cells_clearing": sum(1 for c in cells if c["pass_v2"] is True),
        "cells_with_a_line": sum(1 for c in cells if c["line"] is not None),
        "best_cell": best["cell"] if best else None,
        "best_sharpe": best["sharpe"] if best else None,
        "line_at_best": best["line"] if best else None,
        "gap_to_line": gap,
        "best_blocked_by": list(best["blocked_by"]) if best else [],
        "best_n_entries": best["n_entries"] if best else None,
        "best_n_trades": best["n_trades"] if best else None,
        "best_dsr": max([c["dsr"] for c in cells if c["dsr"] is not None], default=None),
        "family_pbo": max(
            [c["family_pbo"] for c in cells if c["family_pbo"] is not None], default=None
        ),
        "cells_readable": len(readable),
        "verdict_line": doc.get("verdict_line"),
    }


def discover():
    faces = []
    json_seen = 0
    unreadable = 0
    for path in _json_paths():
        json_seen += 1
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
        except Exception:
            unreadable += 1
            continue
        face = parse_face(doc)
        if not face:
            continue
        face["path"] = os.path.relpath(path, ROOT).replace("\\", "/")
        faces.append(face)
    faces.sort(key=lambda f: (f["verdict"] != "ADMITTED", f["path"]))
    summary = {
        "faces": len(faces),
        "admitted": sum(1 for f in faces if f["verdict"] == "ADMITTED"),
        "negative": sum(1 for f in faces if f["verdict"] == "NEGATIVE"),
        "unparsed": sum(1 for f in faces if f["verdict"] == "UNPARSED"),
        "json_seen": json_seen,
        "json_unreadable": unreadable,
    }
    return {"summary": summary, "faces": faces}


def build():
    body = discover()
    return {
        "schema": SCHEMA,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "law": (
            "a face that is not listed anywhere cannot be checked; 'not found' is not "
            "'not measured' (r2661, after r2660 printed rev_osc_std UNMEASURED while "
            "results/rev_osc/p1_results.json held its negative verdict)"
        ),
        "discover": {
            "root": "results/",
            "max_depth": MAX_DEPTH,
            "gate_shape": "gates -> per-cell {g1_prime_v2, dsr, g2}",
        },
        "summary": body["summary"],
        "faces": body["faces"],
    }


def fingerprint(doc_or_body):
    """Content fingerprint of the ledger body (volatile keys excluded)."""
    volatile = {"generated"}
    body = {k: v for k, v in doc_or_body.items() if k not in volatile}
    blob = json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def cmd_run():
    body = build()
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(body, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    s = body["summary"]
    print(
        "JUDGMENT-FACE-LEDGER {} faces (admitted {} / negative {} / unparsed {}) "
        "from {} json -> {}".format(
            s["faces"], s["admitted"], s["negative"], s["unparsed"], s["json_seen"], OUT
        )
    )
    return 0


def cmd_find(key):
    needle = key.lower().replace("-", "_")
    body = build()
    hits = [
        f
        for f in body["faces"]
        if needle in (f["path"] or "").lower().replace("-", "_")
        or needle in str(f["batch"] or "").lower().replace("-", "_")
    ]
    if not hits:
        # Honest three-state: absent from the ledger is NOT "not measured".
        print("NO_FACE_FOUND for {!r} in results/ (depth {}).".format(key, MAX_DEPTH))
        print("This means the ledger did not see a standard gate face; it does not mean the book is unmeasured.")
        return 3
    for f in hits:
        gap = "n/a" if f["gap_to_line"] is None else "{:+.4f}".format(f["gap_to_line"])
        print(
            "{verdict:9s} {path}\n  batch={batch} cutoff={cut} cells={cells} "
            "clearing={clr} best={best} sharpe={sh!r} line={line!r} gap={gap} "
            "blocked_by={blk} dsr={dsr!r} pbo={pbo!r}".format(
                verdict=f["verdict"],
                path=f["path"],
                batch=f["batch"],
                cut=f["evidence_cutoff"],
                cells=f["cells"],
                clr=f["cells_clearing"],
                best=f["best_cell"],
                sh=f["best_sharpe"],
                line=f["line_at_best"],
                gap=gap,
                blk=",".join(f.get("best_blocked_by") or []) or "-",
                dsr=f["best_dsr"],
                pbo=f["family_pbo"],
            )
        )
    return 0


def cmd_check():
    if not os.path.exists(OUT):
        print("CHECK FAILED: {} missing (run 'run' first)".format(OUT))
        return 1
    with open(OUT, "r", encoding="utf-8") as fh:
        published = json.load(fh)
    fresh = build()
    if published.get("schema") != SCHEMA:
        print("CHECK FAILED: schema {} != {}".format(published.get("schema"), SCHEMA))
        return 1
    old = {f["path"]: f for f in published.get("faces", [])}
    new = {f["path"]: f for f in fresh["faces"]}
    changed = []
    for path, f in new.items():
        prev = old.get(path)
        if prev is None:
            changed.append((path, "new face not in published ledger"))
            continue
        for k in (
            "verdict",
            "evidence_cutoff",
            "cells",
            "cells_clearing",
            "best_sharpe",
            "gap_to_line",
            "best_blocked_by",
        ):
            if prev.get(k) != f.get(k):
                changed.append((path, "{}: {!r} -> {!r}".format(k, prev.get(k), f.get(k))))
    for path in old:
        if path not in new:
            changed.append((path, "published face no longer visible in results/"))
    if changed:
        for path, why in changed[:20]:
            print("STALE: {} :: {}".format(path, why))
        print("CHECK FAILED: {} differences (re-run 'run')".format(len(changed)))
        return 1
    print("CHECK OK: {} faces match their producer documents".format(len(new)))
    return 0


def _sample(cell_pass=None, sharpe=0.4, line=1.0, with_stats=True):
    g1 = {"sharpe_full": sharpe, "skill_line": {"line": line}}
    if cell_pass is not None:
        g1["pass_v2"] = cell_pass
    doc = {
        "batch": "SAMPLE",
        "evidence_cutoff": "2026-01-01",
        "gates": {"C1": {"g1_prime_v2": g1, "dsr": {"dsr": 0.01}, "g2": {"family_pbo": 0.4}}},
    }
    if with_stats:
        doc["cells"] = {"C1": {"x1": {"stats": {"sharpe_full": sharpe}}}}
    return doc


def cmd_selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    f = parse_face(_sample())
    leg("L1 negative when no cell passes", f and f["verdict"] == "NEGATIVE")
    leg("L2 gap = sharpe - line", f and abs(f["gap_to_line"] - (-0.6)) < 1e-9)

    f2 = parse_face(_sample(cell_pass=True))
    leg("L3 admitted when a cell passes", f2 and f2["verdict"] == "ADMITTED")
    leg("L4 cells_clearing counts it", f2 and f2["cells_clearing"] == 1)

    doc3 = _sample(with_stats=False)
    doc3["gates"]["C1"]["g1_prime_v2"].pop("sharpe_full")
    doc3["cells"] = {"C1": {"x1": {"stats": {"sharpe_full": 2.5}}}}
    f3 = parse_face(doc3)
    leg("L5 sharpe falls back to cells[cell].x1.stats", f3 and f3["best_sharpe"] == 2.5)

    f4 = parse_face({"batch": "X", "gates": {}, "cells": {}})
    leg("L6 empty gates is not a face", f4 is None)
    f5 = parse_face({"gates": {"C1": {}}})
    leg("L7 a cell with neither g1 nor dsr is not a face", f5 is None)

    doc6 = _sample(cell_pass=False, sharpe=3.0, line=1.0)
    f6 = parse_face(doc6)
    leg("L8 explicit pass_v2=False still NEGATIVE at sharpe 3.0", f6 and f6["verdict"] == "NEGATIVE")
    leg("L9 positive gap read as positive", f6 and f6["gap_to_line"] == 2.0)

    f7 = parse_face({"gates": {"C1": {"dsr": {"dsr": 0.012}}}, "evidence_cutoff": "2026-02-02"})
    # A face that only carries dsr has no line and no pass flag: keeping it as
    # NEGATIVE would be inventing a verdict the document never gave.
    leg("L10 dsr-only face is kept but marked UNPARSED", f7 and f7["verdict"] == "UNPARSED")
    leg("L11 dsr-only face carries its cutoff", f7 and f7["evidence_cutoff"] == "2026-02-02")

    body = {"schema": SCHEMA, "generated": "a", "summary": {"faces": 1}, "faces": []}
    fp1 = fingerprint(body)
    body2 = dict(body, generated="b")
    leg("L12 fingerprint ignores the timestamp", fingerprint(body2) == fp1)
    body3 = dict(body, summary={"faces": 2})
    leg("L13 fingerprint moves when the body moves", fingerprint(body3) != fp1)

    # L14: the exact failure r2660 printed -- a real negative face must be found by
    # name, not reported as absent.
    real = os.path.join(RESULTS, "rev_osc", "p1_results.json")
    if os.path.exists(real):
        with open(real, "r", encoding="utf-8") as fh:
            fr = parse_face(json.load(fh))
        leg(
            "L14 rev_osc face parses as NEGATIVE on the real document",
            fr and fr["verdict"] == "NEGATIVE" and fr["batch"] == "REV_OSC_STOCK_P1",
        )
    else:
        print("  L14 SKIP: results/rev_osc/p1_results.json not in this tree")

    # L15/L16: a face can print a positive gap and still refuse (CN_SOE_ETF shape).
    # The ledger must say which limb refused instead of leaving a +gap beside NEGATIVE.
    doc8 = _sample(cell_pass=False, sharpe=0.7077, line=0.4792)
    doc8["gates"]["C1"]["g1_prime_v2"].update({"line_ok": True, "ci_lower_bound_positive": False})
    f8 = parse_face(doc8)
    leg("L15 positive gap with a refusing limb still reads NEGATIVE", f8 and f8["verdict"] == "NEGATIVE")
    leg("L16 the refusing limb is named", f8 and f8["best_blocked_by"] == ["bootstrap_ci"])

    doc9 = _sample(cell_pass=False, sharpe=0.1, line=1.0)
    doc9["gates"]["C1"]["g1_prime_v2"].update({"line_ok": False, "ci_lower_bound_positive": True})
    f9 = parse_face(doc9)
    leg("L17 a below-line face is blamed on the line", f9 and f9["best_blocked_by"] == ["line"])

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print("  {} {}".format("PASS" if ok else "FAIL", name))
    print("SELFTEST {}/{}".format(passed, len(legs)))
    return 0 if passed == len(legs) else 1


def main(argv):
    if len(argv) <= 1:
        print(__doc__.strip().splitlines()[0])
        print("usage: run | find <key> | check | selftest")
        return 2
    cmd = argv[1]
    if cmd == "run":
        return cmd_run()
    if cmd == "find":
        if len(argv) < 3:
            print("find needs a key (e.g. find rev_osc)")
            return 2
        return cmd_find(argv[2])
    if cmd == "check":
        return cmd_check()
    if cmd == "selftest":
        return cmd_selftest()
    # r2576: an unrecognised word must not fall into a default branch that writes.
    print("unknown command {!r}; usage: run | find <key> | check | selftest".format(cmd))
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
