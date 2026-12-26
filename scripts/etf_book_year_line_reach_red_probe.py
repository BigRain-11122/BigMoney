#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""What were the two year_line_reach reds the check-only sweep printed on 2026-12-26?

At 22:36 the check-only sweep probed the WRITE leg of the year reach face
(`scripts/etf_book_year_line_reach.py run`) and got rc=2 with first line
"[cell] N3_R10_10bp cagr=11.1 top2=0.675561"; at 22:44 it probed the check leg
(`... check`) and got rc=1 with a traceback.  Both landed in the sweep audit as
UNEXPLAINED_RED.

This file answers what those two reds are out of numbers already on disk.  It does not
re-run the book, does not re-derive the 12 cells, and writes only its own face:

  R1  the shape on disk is the REFUSAL variant run() writes when its control fails to
      reproduce the source (lines 233-241 of the reach script): it carries
      face/asof/verdict/published/control/cells/elapsed_sec and OMITS checks_frozen,
      evidence_cutoff and source_face -- the three keys the accepted face carries.
  R2  the refusal arithmetic: the control that run rebuilt from its own panel and the
      published pair it read out of the gate face disagree on the share by 1.56e-4,
      over the reach script's own TOL_TOP2 = 5e-5 -> that is the rc=2.  The CAGR leg
      (0.04pp) is inside its TOL_CAGR_PP = 0.05pp.
  R3  against the gate face that stands on disk NOW (data.last 2026-12-25, written
      10.9 min AFTER the refusal) the same control reproduces: |d share| = 4.4e-5 <=
      5e-5, |d cagr| = 0.0 <= 0.05.  So what failed at 22:36 was the AGE of the gate
      face, not the control; the refusal's own published pair is no longer the gate's.
  R4  the traceback: the reach script's check() reads d["checks_frozen"] unconditionally
      (line 555) and the refusal variant never writes that key.  Reproduced here by
      calling that check() under a guard: it raises KeyError('checks_frozen').
  R5  what the next clean run will print, from the stored cells against the gate's
      frozen rules: passing = [], shape-ok-but-capacity-fail = [N3_R10_10bp,
      N5_R10_10bp] -> REACHED_IN_SHAPE_NOT_IN_CAPACITY; both of those cells sit under
      the gate's own C1 floor (20,000,000) at 6,283,047 and 10,471,745.
  R6  the shape of the gap on the control book: the 2025 year would give back 2.26pp
      of its 43.06%, or the unfinished 2026 would need +0.97pp on its 0.99%, to land
      the two largest years on the 70.00% line.

VERDICTS (declared before the first run):

  STALE_PARENT_READ_AS_CONTROL_MISMATCH   the face on disk is a refusal, the refusal's
                                           own comparison does exceed a tolerance, and
                                           the control reproduces the gate that stands
                                           now -> the rc=2 was the parent's age
  CONTROL_DOES_NOT_REPRODUCE_TODAY        the control disagrees with today's gate as
                                           well -> the script or the panel moved, not
                                           only the parent
  REFUSAL_DOES_NOT_EXPLAIN_ITSELF          the stored control is inside tolerance of
                                           the stored published pair, so nothing the
                                           reach script measures should have refused
  INPUTS_MOVED_SINCE_REFUSAL               the face on disk today is not the refusal
                                           variant (someone re-ran it) -> nothing here
                                           is about a red that is still on the page

FLAGS (independent of the verdict word):

  CHECK_CRASHES_ON_REFUSED_SHAPE   the reach script's check() raised on the face
  REFUSAL_OMITS_FROZEN_CHECKS      checks_frozen / evidence_cutoff / source_face absent
  PARENT_MOVED_AFTER_REFUSAL       the gate face's asof is later than the face's asof
  NEXT_VERDICT_FROM_CELLS          the word the stored cells support under today's rules

Usage:
    python scripts/etf_book_year_line_reach_red_probe.py run
    python scripts/etf_book_year_line_reach_red_probe.py check
    python scripts/etf_book_year_line_reach_red_probe.py --selftest
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_year_line_reach as YL  # noqa: E402

FACE = "etf_book_year_line_reach_red_probe"
TARGET = os.path.join(ROOT, "results", "etf_book_year_line_reach.json")
GATE = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
OUT = os.path.join(ROOT, "results", "etf_book_year_line_reach_red_probe.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_YEAR_LINE_REACH_RED.md")
REL_TARGET = "results/etf_book_year_line_reach.json"
REL_GATE = "results/etf_book_year_gate/YEAR-GATE.json"

TOL_TOP2 = float(YL.TOL_TOP2)
TOL_CAGR_PP = float(YL.TOL_CAGR_PP)
CAGR_MIN_PCT = float(YL.CAGR_MIN_PCT)
REFUSED_WORD = "REFUSED_CONTROL_MISMATCH"
NEEDED_KEYS = ("checks_frozen", "evidence_cutoff", "source_face")

VERDICT_WORDS = (
    "STALE_PARENT_READ_AS_CONTROL_MISMATCH",
    "CONTROL_DOES_NOT_REPRODUCE_TODAY",
    "REFUSAL_DOES_NOT_EXPLAIN_ITSELF",
    "INPUTS_MOVED_SINCE_REFUSAL",
)
CMDS = {"run", "check", "selftest"}


def diffs(control, published, tol_top2=TOL_TOP2, tol_cagr=TOL_CAGR_PP):
    """|control - published| on the two numbers the control is required to reproduce."""
    ct, cc = control.get("top2_share"), control.get("cagr_pct")
    pt, pc = published.get("top2_share"), published.get("cagr_pct")
    dt = None if (ct is None or pt is None) else abs(float(ct) - float(pt))
    dc = None if (cc is None or pc is None) else abs(float(cc) - float(pc))
    beyond = []
    if dt is None:
        beyond.append("SHARE_MISSING")
    elif dt > tol_top2:
        beyond.append("SHARE")
    if dc is None:
        beyond.append("CAGR_MISSING")
    elif dc > tol_cagr:
        beyond.append("CAGR")
    return {
        "d_top2": dt,
        "d_cagr_pp": dc,
        "tol_top2": tol_top2,
        "tol_cagr_pp": tol_cagr,
        "reproduces": not beyond,
        "beyond": beyond,
    }


def expected_verdict(cells, rules, cagr_min=CAGR_MIN_PCT):
    """The word the stored cells support, mirroring run()'s own two lists (lines 243-256).

    passing              share<=line, cagr>=cagr_min, pos share>=min, worst>=floor,
                         capacity_ok is True
    year_ok_cap_fail     share<=line, cagr>=cagr_min, capacity_ok is not True  (the
                         reach script's own definition; pos/worst are NOT asked here --
                         this face reports whether that is idle on today's rows)
    """
    line = float(rules["top2_share_max"])
    pos_min = float(rules["positive_years_share_min"])
    worst_min = float(rules["worst_year_floor_pp"])
    passing, capfail = [], []
    capfail_shape_ok = True
    for c in cells or []:
        share, cagr = c.get("top2_share"), c.get("cagr_pct")
        if share is None or cagr is None:
            continue
        if share <= line and cagr >= cagr_min:
            pos_ok = (c.get("positive_years_share") or 0) >= pos_min
            worst_ok = (c.get("worst_year_pct") or 0) >= worst_min
            if c.get("capacity_ok") is True:
                if pos_ok and worst_ok:
                    passing.append(c.get("cell"))
            else:
                capfail.append(c.get("cell"))
                if not (pos_ok and worst_ok):
                    capfail_shape_ok = False
    word = ("REACHED_BY_A_CELL" if passing
            else ("REACHED_IN_SHAPE_NOT_IN_CAPACITY" if capfail else "NO_CELL_REACHES"))
    return {
        "verdict": word,
        "passing": passing,
        "shape_ok_capacity_fail": capfail,
        "capfail_also_meets_pos_and_worst": bool(capfail) and capfail_shape_ok,
    }


def classify(face, to_refusal, to_gate_now):
    if face.get("verdict") != REFUSED_WORD:
        return "INPUTS_MOVED_SINCE_REFUSAL"
    if to_refusal["reproduces"]:
        return "REFUSAL_DOES_NOT_EXPLAIN_ITSELF"
    if not to_gate_now["reproduces"]:
        return "CONTROL_DOES_NOT_REPRODUCE_TODAY"
    return "STALE_PARENT_READ_AS_CONTROL_MISMATCH"


def asof_epoch(value):
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    return None


def gate_book(gate):
    for book in gate.get("books") or []:
        if book.get("book") == "nobond_vt08_adopted":
            return book
    return None


def run_check_guarded():
    """Call the reach script's own check() on whatever face stands on disk."""
    buf = io.StringIO()
    rc, crash = None, None
    with contextlib.redirect_stdout(buf):
        try:
            rc = int(YL.check())
        except Exception as exc:  # noqa: BLE001 -- the crash is the evidence
            crash = "%s: %s" % (type(exc).__name__, exc)
    tail = [line for line in buf.getvalue().splitlines() if line.strip()]
    return {"check_rc": rc, "raised": crash, "stdout_tail": tail[-1] if tail else None}


def prior_on_head():
    """The face as committed at HEAD, if it is an accepted (non-refused) one."""
    try:
        done = subprocess.run(
            ["git", "-C", ROOT, "show", "HEAD:" + REL_TARGET],
            capture_output=True, timeout=30)
    except Exception:  # noqa: BLE001
        return None
    if done.returncode != 0:
        return None
    try:
        old = json.loads(done.stdout.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if old.get("verdict") == REFUSED_WORD:
        return None
    ctrl = old.get("control") or {}
    return {
        "asof": old.get("asof"),
        "verdict": old.get("verdict"),
        "evidence_cutoff": old.get("evidence_cutoff"),
        "control": {"top2_share": ctrl.get("top2_share"), "cagr_pct": ctrl.get("cagr_pct")},
        "capacity_cny_1day_5pct": {
            c.get("cell"): c.get("capacity_cny_1day_5pct") for c in old.get("cells") or []
        },
    }


def build():
    t0 = time.time()
    with io.open(TARGET, "r", encoding="utf-8") as fh:
        face = json.load(fh)
    with io.open(GATE, "r", encoding="utf-8") as fh:
        gate = json.load(fh)
    book = gate_book(gate)
    if book is None:
        raise SystemExit("REFUSED: gate face has no nobond_vt08_adopted book")
    rules = gate.get("gate_rules") or {}
    line = float(rules["top2_share_max"])
    gate_pub = {"top2_share": book["year_metrics"]["top2_share"],
                "cagr_pct": book["cagr_pct"]}
    control = {"top2_share": (face.get("control") or {}).get("top2_share"),
               "cagr_pct": (face.get("control") or {}).get("cagr_pct")}
    refused_pub = {"top2_share": (face.get("published") or {}).get("top2_share"),
                   "cagr_pct": (face.get("published") or {}).get("cagr_pct")}

    to_refusal = diffs(control, refused_pub)
    to_gate_now = diffs(control, gate_pub)
    missing = [key for key in NEEDED_KEYS if key not in face]

    crash_block = run_check_guarded()
    gap = None
    a, b = asof_epoch(face.get("asof")), asof_epoch(gate.get("asof"))
    if a is not None and b is not None:
        gap = b - a

    cells = face.get("cells") or []
    nxt = expected_verdict(cells, rules)
    best = None
    for c in cells:
        if c.get("top2_share") is None:
            continue
        if best is None or c["top2_share"] < best["top2_share"]:
            best = {"cell": c.get("cell"), "top2_share": c.get("top2_share"),
                    "cagr_pct": c.get("cagr_pct")}
    floor = float(rules.get("capacity_floor_cny") or 0.0)
    caps = [c.get("capacity_cny_1day_5pct") for c in cells
            if c.get("capacity_cny_1day_5pct") is not None]
    best_cap = max(caps) if caps else None
    cap_block = {
        "floor_cny": floor,
        "max_cell_cny": best_cap,
        "max_pct_of_floor": None if (best_cap is None or floor <= 0)
        else round(100.0 * best_cap / floor, 1),
        "shape_ok_capacity_fail_cells": [
            {"cell": c.get("cell"),
             "capacity_cny_1day_5pct": c.get("capacity_cny_1day_5pct"),
             "pct_of_floor": None if (c.get("capacity_cny_1day_5pct") is None or floor <= 0)
             else round(100.0 * c["capacity_cny_1day_5pct"] / floor, 1)}
            for c in cells if c.get("cell") in nxt["shape_ok_capacity_fail"]
        ],
    }
    shape = None
    if (face.get("control") or {}).get("yearly_returns_pct"):
        shape = YL.shape_arithmetic(face["control"], line)

    verdict = classify(face, to_refusal, to_gate_now)
    flags = {
        "CHECK_CRASHES_ON_REFUSED_SHAPE": bool(crash_block["raised"]),
        "REFUSAL_OMITS_FROZEN_CHECKS": bool(missing),
        "PARENT_MOVED_AFTER_REFUSAL": bool(gap is not None and gap > 0),
        "NEXT_VERDICT_FROM_CELLS": nxt["verdict"],
    }
    out = {
        "face": FACE,
        "asof": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": (gate.get("data") or {}).get("last"),
        "question": ("the two UNEXPLAINED_RED rows the check-only sweep printed for "
                     "year_line_reach_write (rc=2) and year_line_reach (rc=1 traceback) "
                     "-- are they a defect in the book, in the control, or in the page?"),
        "verdict": verdict,
        "flags": flags,
        "control": control,
        "refused_face": {
            "path": REL_TARGET,
            "asof": face.get("asof"),
            "verdict": face.get("verdict"),
            "keys": sorted(face.keys()),
            "missing_keys": missing,
            "published": refused_pub,
            "elapsed_sec": face.get("elapsed_sec"),
        },
        "gate": {
            "path": REL_GATE,
            "asof": gate.get("asof"),
            "evidence_cutoff": (gate.get("data") or {}).get("last"),
            "published": gate_pub,
        },
        "gate_rules": {
            "top2_share_max": rules.get("top2_share_max"),
            "positive_years_share_min": rules.get("positive_years_share_min"),
            "worst_year_floor_pp": rules.get("worst_year_floor_pp"),
            "capacity_floor_cny": rules.get("capacity_floor_cny"),
            "cagr_min_pct": CAGR_MIN_PCT,
        },
        "tolerances": {"top2": TOL_TOP2, "cagr_pp": TOL_CAGR_PP},
        "refusal_check": to_refusal,
        "gate_now_check": to_gate_now,
        "parent_age_after_refusal_sec": None if gap is None else round(gap, 1),
        "cells": [
            {"cell": c.get("cell"), "top2_share": c.get("top2_share"),
             "cagr_pct": c.get("cagr_pct"),
             "positive_years_share": c.get("positive_years_share"),
             "worst_year_pct": c.get("worst_year_pct"),
             "capacity_cny_1day_5pct": c.get("capacity_cny_1day_5pct"),
             "capacity_ok": c.get("capacity_ok")}
            for c in cells
        ],
        "next_run": dict(nxt, best_cell=best),
        "capacity": cap_block,
        "shape": shape,
        "crash": crash_block,
        "prior_face_on_head": prior_on_head(),
        "honest": [
            "this face reads two stored faces and the reach script's own constants "
            "(imported); it does not rebuild the panel or re-derive the 12 cells",
            "the refusal's published pair is what run() read at 22:36:29; that older "
            "gate file is gone -- the parent's age is inferred from the pair not "
            "matching the gate that stands now, plus the gate's later asof",
            "the share tolerance (5e-5) is the rounding half-step of the gate's own "
            "4-decimal top2_share (0.7083); the control passes today 6e-6 inside it",
            "capacity is today's weakest live pick; the word did not move but the "
            "numbers did",
            "no repair is applied here: under repo contention this face only records "
            "the diagnosis; the guard belongs in a clean-window round",
        ],
        "elapsed_sec": round(time.time() - t0, 1),
    }
    return out


def render_md(d):
    lines = []
    lines.append("# The two year_line_reach reds on 2026-12-26")
    lines.append("")
    lines.append("Face: `%s`  ·  verdict **%s**  ·  cutoff %s"
                 % (d["face"], d["verdict"], d.get("evidence_cutoff")))
    lines.append("")
    lines.append("`%s` on disk (asof %s) is the refusal variant the reach script's "
                 "run() wrote when its control failed to reproduce the pair it stored: "
                 "keys %s, missing %s."
                 % (REL_TARGET, d["refused_face"]["asof"],
                    d["refused_face"]["keys"], d["refused_face"]["missing_keys"]))
    lines.append("")
    rc = d["refusal_check"]
    gn = d["gate_now_check"]
    lines.append("- refusal arithmetic (control vs the pair the refusal stored): "
                 "d share %.6g (tol %.5g), d cagr %.4gpp (tol %.3g) -> beyond=%s, "
                 "reproduces=%s"
                 % (rc["d_top2"], rc["tol_top2"], rc["d_cagr_pp"] or 0.0,
                    rc["tol_cagr_pp"], rc["beyond"], rc["reproduces"]))
    lines.append("- against the gate that stands now (asof %s, cutoff %s): d share %.6g "
                 "(tol %.5g) d cagr %.6gpp -> reproduces %s"
                 % (d["gate"]["asof"], d["gate"]["evidence_cutoff"], gn["d_top2"],
                    gn["tol_top2"], gn["d_cagr_pp"] or 0.0, gn["reproduces"]))
    lines.append("- the gate moved %.1f s after the refusal was written"
                 % (d["parent_age_after_refusal_sec"] or 0.0))
    cr = d["crash"]
    lines.append("- the reach script's own check() on this face: rc=%s raised=%s"
                 % (cr.get("check_rc"), cr.get("raised")))
    nr = d["next_run"]
    lines.append("- cells under today's frozen rules: passing=%s, "
                 "shape-ok-capacity-fail=%s -> %s; best cell %s"
                 % (nr["passing"], nr["shape_ok_capacity_fail"], nr["verdict"],
                    nr.get("best_cell")))
    cp = d["capacity"]
    lines.append("- capacity floor %.0f CNY: best cell %.0f (%.1f%% of floor); the two "
                 "shape-passing cells %s"
                 % (cp["floor_cny"], cp["max_cell_cny"] or 0.0,
                    cp["max_pct_of_floor"] or 0.0,
                    ", ".join("%s %.0f (%.1f%%)" % (x["cell"], x["capacity_cny_1day_5pct"],
                                                    x["pct_of_floor"])
                              for x in cp["shape_ok_capacity_fail_cells"])))
    sh = d.get("shape") or {}
    if sh:
        lines.append("- shape of the gap on the control book: give back %.4fpp of %s "
                     "(to %.4f%%), or lift %s by %.4fpp (to %.4f%%) to reach the line %.2f%%"
                     % (sh["best_year_give_back_pp"], sh["best_year"], sh["best_year_after_pct"],
                        sh["last_year"], sh["last_year_lift_pp"], sh["last_year_after_pct"],
                        100.0 * sh["line"]))
    pv = d.get("prior_face_on_head") or {}
    if pv.get("control"):
        lines.append("- the accepted face at HEAD (asof %s, cutoff %s): control share "
                     "%.6g, cagr %.4g%%, word %s"
                     % (pv.get("asof"), pv.get("evidence_cutoff"),
                        pv["control"].get("top2_share"), pv["control"].get("cagr_pct"),
                        pv.get("verdict")))
        old_caps = pv.get("capacity_cny_1day_5pct") or {}
        moved = []
        for row in cp["shape_ok_capacity_fail_cells"]:
            old = old_caps.get(row["cell"])
            if old:
                moved.append("%s %.0f -> %.0f (%+.1f%%)"
                             % (row["cell"], old, row["capacity_cny_1day_5pct"],
                                100.0 * (row["capacity_cny_1day_5pct"] / old - 1.0)))
        if moved:
            lines.append("- capacity of the shape-passing cells vs that accepted face: "
                         + "; ".join(moved))
    lines.append("")
    lines.append("## What this is not")
    for h in d.get("honest") or []:
        lines.append("- " + h)
    with io.open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def run():
    d = build()
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    render_md(d)
    print(json.dumps({
        "face": d["face"], "verdict": d["verdict"], "flags": d["flags"],
        "d_top2_refusal": d["refusal_check"]["d_top2"],
        "d_top2_now": d["gate_now_check"]["d_top2"],
        "next_verdict": d["next_run"]["verdict"],
        "elapsed_sec": d["elapsed_sec"],
    }, ensure_ascii=False))
    return 0


def check():
    if not os.path.exists(OUT):
        print("STALE: face missing: " + OUT)
        return 3
    with io.open(OUT, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    errs = []
    # freshness: the two inputs this face quotes must still stand as recorded
    if os.path.exists(TARGET):
        with io.open(TARGET, "r", encoding="utf-8") as fh:
            now_face = json.load(fh)
        if (now_face.get("asof") != d["refused_face"].get("asof")
                or now_face.get("verdict") != d["refused_face"].get("verdict")):
            print("STALE: %s moved (asof %s -> %s, verdict %s -> %s)"
                  % (REL_TARGET, d["refused_face"].get("asof"), now_face.get("asof"),
                     d["refused_face"].get("verdict"), now_face.get("verdict")))
            return 3
    if os.path.exists(GATE):
        with io.open(GATE, "r", encoding="utf-8") as fh:
            now_gate = json.load(fh)
        now_book = gate_book(now_gate) or {}
        now_pub = {"top2_share": (now_book.get("year_metrics") or {}).get("top2_share"),
                   "cagr_pct": now_book.get("cagr_pct")}
        if (now_gate.get("asof") != d["gate"].get("asof")
                or now_pub != d["gate"].get("published")):
            print("STALE: the gate face moved (%s -> %s)"
                  % (d["gate"].get("asof"), now_gate.get("asof")))
            return 3

    def chk(ok, msg):
        if not ok:
            errs.append(msg)

    chk(d.get("face") == FACE, "face name")
    chk(d.get("verdict") in VERDICT_WORDS, "verdict word")
    # re-derive both comparisons from the stored numbers, not from the flags
    rc = diffs(d["control"], d["refused_face"]["published"])
    gn = diffs(d["control"], d["gate"]["published"])
    for got, put in ((rc, d["refusal_check"]), (gn, d["gate_now_check"])):
        chk(got["reproduces"] == put["reproduces"], "reproduces flag must re-derive")
        chk(got["beyond"] == put["beyond"], "beyond list must re-derive")
        for key in ("d_top2", "d_cagr_pp"):
            if got[key] is None or put[key] is None:
                chk(got[key] is None and put[key] is None, key + " null-ness")
            else:
                chk(abs(float(got[key]) - float(put[key])) <= 1e-12, key + " must re-derive")
    shown = {"verdict": d["refused_face"].get("verdict")}
    chk(classify(shown, rc, gn) == d["verdict"], "verdict word must follow from the two checks")
    # next-run word re-derived from cells + frozen rules
    nr = expected_verdict(d.get("cells"), d.get("gate_rules") or {})
    chk(nr["verdict"] == d["next_run"]["verdict"], "next-run verdict must re-derive")
    chk(sorted(nr["shape_ok_capacity_fail"]) == sorted(d["next_run"]["shape_ok_capacity_fail"]),
        "cap-fail list must re-derive")
    chk(sorted(nr["passing"]) == sorted(d["next_run"]["passing"]), "passing list must re-derive")
    # the crash claim is re-run live, not trusted from the file
    live = run_check_guarded()
    chk(bool(live["raised"]) == bool(d["flags"].get("CHECK_CRASHES_ON_REFUSED_SHAPE")),
        "check() crash flag must match the live call")
    chk((live["raised"] or None) == (d.get("crash") or {}).get("raised"),
        "check() crash text must match the live call")
    chk(bool(d["flags"].get("REFUSAL_OMITS_FROZEN_CHECKS")) == bool(d["refused_face"]["missing_keys"]),
        "missing-keys flag")
    if errs:
        print("CHECK FAILED: " + " | ".join(errs))
        return 1
    print("CHECK OK: verdict=%s d_top2_now=%.3g next=%s crashed=%s"
          % (d["verdict"], d["gate_now_check"]["d_top2"] or 0.0,
             d["next_run"]["verdict"], bool(d["crash"]["raised"])))
    return 0


# ------------------------------------------------------------------------ selftest
def selftest():
    legs = []

    def leg(name, ok, extra=""):
        legs.append((name, bool(ok), extra))

    a = diffs({"top2_share": 0.708256, "cagr_pct": 11.35},
              {"top2_share": 0.7081, "cagr_pct": 11.39})
    leg("L1 refusal arithmetic: share outside, cagr inside", (not a["reproduces"]) and a["beyond"] == ["SHARE"], a)
    b = diffs({"top2_share": 0.708256, "cagr_pct": 11.35},
              {"top2_share": 0.7083, "cagr_pct": 11.35})
    leg("L2 today's gate is reproduced", b["reproduces"] and abs(b["d_top2"] - 4.4e-5) < 1e-12, b)
    leg("L3 tolerance is inclusive at the boundary",
        diffs({"top2_share": 0.0, "cagr_pct": 0.0},
              {"top2_share": 5e-5, "cagr_pct": 0.0})["reproduces"])
    leg("L4 cagr outside is named", "CAGR" in diffs({"top2_share": 0.5, "cagr_pct": 1.0},
                                                   {"top2_share": 0.5, "cagr_pct": 1.2})["beyond"])
    leg("L5 a missing leg never passes",
        not diffs({"top2_share": None, "cagr_pct": 1.0}, {"top2_share": 0.5, "cagr_pct": 1.0})["reproduces"])

    rules = {"top2_share_max": 0.70, "positive_years_share_min": 0.70,
             "worst_year_floor_pp": -15.0, "capacity_floor_cny": 20000000.0}
    ok_row = {"cell": "X", "top2_share": 0.65, "cagr_pct": 9.0, "positive_years_share": 0.8,
              "worst_year_pct": -2.0, "capacity_ok": False}
    pass_row = dict(ok_row, cell="P", capacity_ok=True)
    dead_row = {"cell": "D", "top2_share": 0.65, "cagr_pct": 9.0, "positive_years_share": 0.5,
                "worst_year_pct": -20.0, "capacity_ok": True}
    failed_row = {"cell": "F", "top2_share": 0.72, "cagr_pct": 9.0, "positive_years_share": 0.9,
                  "worst_year_pct": 0.0, "capacity_ok": True}
    e1 = expected_verdict([ok_row, failed_row], rules)
    leg("L6 shape ok but capacity fails", e1["verdict"] == "REACHED_IN_SHAPE_NOT_IN_CAPACITY"
        and e1["shape_ok_capacity_fail"] == ["X"] and e1["passing"] == [], e1)
    leg("L7 capfail rows also meet pos/worst", e1["capfail_also_meets_pos_and_worst"] is True)
    leg("L8 a full passing row wins", expected_verdict([ok_row, pass_row], rules)["verdict"]
        == "REACHED_BY_A_CELL")
    leg("L9 pos/worst alone do not pass (L6's other leg)", expected_verdict([dead_row], rules)
        ["verdict"] == "NO_CELL_REACHES")
    leg("L10 capfail with bad pos/worst is flagged idle",
        expected_verdict([dict(ok_row, positive_years_share=0.1)], rules)
        ["capfail_also_meets_pos_and_worst"] is False)

    base_face = {"verdict": REFUSED_WORD}
    leg("L11 stale parent word", classify(base_face, a, b) == "STALE_PARENT_READ_AS_CONTROL_MISMATCH")
    leg("L12 control still disagrees today", classify(base_face, a, a)
        == "CONTROL_DOES_NOT_REPRODUCE_TODAY")
    leg("L13 a refusal that explains nothing", classify(base_face, b, b)
        == "REFUSAL_DOES_NOT_EXPLAIN_ITSELF")
    leg("L14 a face that is no longer a refusal",
        classify({"verdict": "NO_CELL_REACHES"}, a, b) == "INPUTS_MOVED_SINCE_REFUSAL")

    cell = {"yearly_returns_pct": {"2022": 5.0, "2023": 20.0, "2024": 10.0},
            "last_year_bars_lt_240": True}
    sh = YL.shape_arithmetic(cell, 0.70)
    total, best, second = 35.0, 20.0, 10.0
    after = ((best - sh["best_year_give_back_pp"]) + second) / (total - sh["best_year_give_back_pp"])
    # the reach helper rounds both currencies to 4 decimals, so the landing is exact to 1e-5
    leg("L15 give-back lands on the line (4dp rounding)", abs(after - 0.70) < 1e-5, after)
    lift_after = (best + second) / (total + sh["last_year_lift_pp"])
    leg("L16 lift lands on the line (4dp rounding)", abs(lift_after - 0.70) < 1e-5, lift_after)

    before = os.path.getmtime(OUT) if os.path.exists(OUT) else None
    diffs({"top2_share": 0.1, "cagr_pct": 1.0}, {"top2_share": 0.2, "cagr_pct": 1.0})
    expected_verdict([ok_row], rules)
    classify(base_face, a, b)
    after_m = os.path.getmtime(OUT) if os.path.exists(OUT) else None
    leg("L17 pure helpers do not write", before == after_m)

    leg("L18 cmd set", CMDS == {"run", "check", "selftest"})

    n_ok = sum(1 for _n, ok, _e in legs if ok)
    for name, ok, extra in legs:
        if not ok:
            print("[FAIL] %s %s" % (name, extra))
    print("selftest: %d/%d PASS" % (n_ok, len(legs)))
    return 0 if n_ok == len(legs) else 1


def main(argv):
    argv = list(argv)
    if argv and argv[0] in ("--selftest", "--check"):
        argv[0] = argv[0][2:]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="selftest",
                    choices=["run", "check", "selftest"])
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
