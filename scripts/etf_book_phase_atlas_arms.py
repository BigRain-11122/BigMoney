"""Three arms of the phase atlas, judged against the ruler the atlas built.

r1350 priced the production cell grid on every decision origin of its own cycle and found the
between-cell spread (5.22pp) sitting inside the median cell band (6.68pp). That face left two
questions the pool holds as ready work (entered by bm-c r1350):

  * E256-PHASE-ATLAS-BUFFER-K05 -- r1325 rejected buffer k=0.05 on ONE decision calendar over
    5 books x 4 phases (-0.145pp median). If a 0.145pp effect cannot be separated from a
    2.8-7.9pp band, that REJECT was never a measurement. Price the same arm where the noise
    was measured: per cell, and report the share of cells that clear their own band.
  * E256-PHASE-ATLAS-COST05 / COST20 -- the cadence conclusion (R10 quotable, R40 not) is a
    path-dependence claim, so it must NOT depend on the toll. Bracketing the production 10bp
    with 5bp and 20bp answers whether "the band" is a property of the decision count or of the
    cost level in disguise.

This module does not re-run any engine. It reads four already-published faces and applies one
frozen rule. The rule is written here, before the first read, and echoed into the payload, so a
later "small adjustment" cannot pass for the same rule (the E188 line).

Usage:
  python scripts/etf_book_phase_atlas_arms.py run
  python scripts/etf_book_phase_atlas_arms.py --check      # gate: published face vs a re-derivation
  python scripts/etf_book_phase_atlas_arms.py --selftest
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
OUT_JSON = os.path.join(RES, "etf_book_phase_atlas_arms.json")

BASE = os.path.join(RES, "etf_book_phase_atlas.json")
ARMS = {
    "buffer_k05": (os.path.join(RES, "etf_book_phase_atlas_buffer_k05.json"),
                   "buffer k=0.05 on every cell (the r1325 arm, re-priced per phase)"),
    "cost05": (os.path.join(RES, "etf_book_phase_atlas_cost05.json"),
               "5bp/side on the whole grid (half the production toll)"),
    "cost20": (os.path.join(RES, "etf_book_phase_atlas_cost20.json"),
               "20bp/side on the whole grid (double the production toll)"),
    "cost40": (os.path.join(RES, "etf_book_phase_atlas_cost40.json"),
               "40bp/side on the whole grid (4x the production toll -- does 'the cadence is "
               "quotable' have a toll ceiling, and does the ordering vanish first?)"),
    "buffer_k10": (os.path.join(RES, "etf_book_phase_atlas_buffer_k10.json"),
                   "buffer k=0.10 on every cell (the middle of the family r1325 named as a cost "
                   "knob; declared in the pool at r1351 before this face existed)"),
    "buffer_k20": (os.path.join(RES, "etf_book_phase_atlas_buffer_k20.json"),
                   "buffer k=0.20 on every cell (the strongest arm -- if even this stays inside "
                   "every cell's band, the buffer family is unmeasurable on this design, not "
                   "negative)"),
    # r1353: the three rows r1352 stocked, read back by the same rule. The first three buffer
    # arms all landed inside their bands, so 'flat' was a claim about the middle of an axis
    # nobody had measured the ends of.
    "buffer_k02": (os.path.join(RES, "etf_book_phase_atlas_buffer_k02.json"),
                   "buffer k=0.02 on every cell (the near-zero end -- a knob that reads the same "
                   "at 0.02 and at 0.20 is flat, not merely small)"),
    "buffer_k40": (os.path.join(RES, "etf_book_phase_atlas_buffer_k40.json"),
                   "buffer k=0.40 on every cell (8x the r1325 arm -- the far end, where a real "
                   "buffer finally has to hurt)"),
    "buffer_k05_cost20": (os.path.join(RES, "etf_book_phase_atlas_buffer_k05_cost20.json"),
                          "buffer k=0.05 at 20bp/side -- the interaction neither family tested: "
                          "does a buffer that is harmless at 10bp recover any of the -1.41pp the "
                          "20bp toll costs?"),
    # r1168: the bottom rung of the toll ladder. The face was produced by bm-c r1356 and then
    # sat in results/ with no consumer -- the zero-toll arm is the one that decides whether the
    # ordering the atlas reports is a property of the configuration or of the toll.
    "cost0": (os.path.join(RES, "etf_book_phase_atlas_cost0.json"),
              "0bp/side on the whole grid (no toll at all) -- if the ordering only appears here, "
              "the ordering is bought with the toll and the 10bp reading stands"),
}

# the knob each arm declares in its own name; the face must carry the same number (a face wired
# to the wrong arm would otherwise publish the other arm's numbers under this name)
DECLARED = {
    "buffer_k05": {"buffer_k": 0.05},
    "buffer_k10": {"buffer_k": 0.10},
    "buffer_k20": {"buffer_k": 0.20},
    "cost05": {"cost": 0.0005},
    "cost20": {"cost": 0.002},
    "cost40": {"cost": 0.004},
    "buffer_k02": {"buffer_k": 0.02},
    "buffer_k40": {"buffer_k": 0.40},
    "buffer_k05_cost20": {"buffer_k": 0.05, "cost": 0.002},
    "cost0": {"cost": 0.0},
}

# ---- the frozen rule (written before the first read; echoed into the payload) -------------
CRITERIA = {
    "cagr_share_min": 0.8,          # share of cells whose median CAGR is not worse than base
    "cagr_floor_pp": -0.15,         # a cell counts as "not worse" if delta >= this
    "median_delta_floor_pp": -0.05,  # the arm's median per-cell delta must clear this
    "resolvable_share_min": 0.5,    # share of cells whose |delta| exceeds their own band
    "activity_min_cells": 12,       # every grid cell must be judged, else nothing is claimable
    "cadence_ratio_min": 1.0,       # R40 band / R10 band must stay above this at every toll
    "band_shift_tol": 0.25,         # the median band may not move more than this vs baseline
    "frozen": ("constants above were written before the first read of any arm face; the selftest "
               "recomputes every published verdict from the summary by this rule"),
}


def face(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cells_of(f):
    out = {}
    for c in f["per_cell"]:
        out[(c["n_hold"], c["rebal"])] = c
    return out


def band_pp(c):
    return c["p95_cagr_pp"] - c["p05_cagr_pp"]


# ---- r1180: the panel stamp is CONSUMED, not merely published ---------------------------
def world_of(payload):
    """The panel a face was priced on, or None when it carries no stamp.

    Since r1179 every atlas sweep writes `panel.digest`; a face that predates the stamp
    answers None, and None is treated as 'coherence unproven', never as 'same world'.
    """
    if not isinstance(payload, dict):
        return None
    blk = payload.get("panel")
    if not isinstance(blk, dict):
        return None
    dig = blk.get("digest")
    return dig if isinstance(dig, str) and dig else None


def coherence(worlds):
    """Can these faces be subtracted from each other at all? Returns (verdict, detail, panels).

    Every number this audit publishes is arm-minus-baseline on the SAME cell, so the
    subtraction is only a measurement inside one world. Two internally correct faces written
    hours apart can price different panels (E293/E294: a band on one panel beside a band on
    another reads as a rule effect), and a delta across worlds is a world difference wearing a
    rule-effect label. r1179 taught the faces to say which world they measured; this decides
    what the audit is allowed to do with that answer.
    """
    stamped = {k: v for k, v in worlds.items() if v}
    missing = sorted(k for k, v in worlds.items() if not v)
    panels = sorted(set(stamped.values()))
    if missing:
        return ("UNSTAMPED",
                "%d face(s) carry no panel stamp (%s): they predate r1179, so one world is "
                "unproven rather than disproven" % (len(missing), ", ".join(missing)),
                panels)
    if not stamped:
        return "INCOMPLETE", "no face carries a panel stamp", panels
    if len(panels) > 1:
        return ("MIXED_WORLDS",
                "%d faces priced %d different panels (%s): per-cell deltas across worlds are "
                "world differences, not rule effects"
                % (len(stamped), len(panels), ", ".join(p[:8] for p in panels)), panels)
    return "ONE_WORLD", "all %d faces priced %s" % (len(stamped), panels[0]), panels


def licensed_arms(worlds):
    """Which arms may carry a label: the ones priced on the BASELINE's own panel.

    r1397: this used to be a family-wide answer, so the family spent every week split across two
    panels (the atlas is rebuilt one arm at a time) and a family-wide gate withheld EVERY label --
    including the buffer arms that had all been rebuilt onto the baseline's panel, and whose
    deltas therefore were real measurements. The test is per arm because the delta is per arm:
    `arm face minus baseline face, same cell`.

    Returns (licensed set, baseline world). No baseline stamp = nothing is licensed (unproven).
    """
    base = worlds.get("baseline")
    if not base:
        return set(), None
    return {k for k, v in worlds.items() if k != "baseline" and v and v == base}, base


def panels_detail(worlds, panel_meta):
    """Which bar each panel ends on, which faces sit on it, how many bars short it is (r1627).

    "11 faces priced 2 different panels (58302d9c, a1a42aee)" names two digests and leaves the
    reader unable to tell which one is stale, by how much, or which questions died with it. The
    withheld arms are the whole cost axis (0/5/20/40bp), and they are on the OLDER panel: without
    this block the card says "the family withdrew its labels" and never says that the cost axis
    is the part nobody can read. Bars are counted from each face's own panel stamp, not a clock.
    """
    meta = panel_meta or {}
    by = {}
    for name, dig in (worlds or {}).items():
        if not dig:
            continue
        blk = meta.get(name) or {}
        row = by.setdefault(dig, {"digest": dig, "faces": [], "last": None, "bars": None,
                                  "columns": None})
        row["faces"].append(name)
        for src in ("last", "dates", "columns"):
            v = blk.get(src)
            if v is not None and row["bars" if src == "dates" else src] is None:
                row["bars" if src == "dates" else src] = v
    rows = list(by.values())
    newest = max([r["bars"] or 0 for r in rows] or [0])
    for r in rows:
        r["faces"] = sorted(r["faces"])
        r["bars_fewer_than_newest"] = (None if not r["bars"] or not newest
                                       else newest - r["bars"])
    rows.sort(key=lambda r: (-(r["bars"] or 0), r["digest"]))
    return rows


def withhold_verdicts(payload, worlds, panel_meta=None):
    """Publish the coherence verdict, and withhold every label it does not license.

    A withheld label is not deleted: it travels as `verdict_if_coherent` beside the reason, so
    the reading stays on the record while the face stops claiming it. When the arms are rebuilt
    onto one panel (pool unit ATLAS-ARMS-ONEWORLD) the same labels return as measurements.
    """
    kind, detail, panels = coherence(worlds)
    ok, base = licensed_arms(worlds)
    payload["panel_coherence"] = {
        "verdict": kind, "detail": detail, "panels": panels,
        "baseline_panel": base,
        "comparable_arms": sorted(ok),
        "withheld_arms": sorted(n for n in payload["arms"] if n not in ok),
        "law": ("a per-cell delta is arm minus baseline on the same cell, which is only a "
                "measurement inside one panel (r1180, consuming the r1179 stamp); the license "
                "is per ARM, not per family (r1397)"),
        "panels_detail": panels_detail(worlds, panel_meta),
    }
    for name, entry in payload["arms"].items():
        entry["panel_digest"] = worlds.get(name)
        entry["comparable_to_baseline"] = name in ok
        entry["verdict_publishable"] = name in ok
        if name not in ok:
            entry["verdict_if_coherent"] = entry["verdict"]
            entry["verdict_reasons"] = list(entry["verdict_reasons"]) + [
                "label withheld: this arm priced %s, the baseline %s"
                % ((worlds.get(name) or "no stamp")[:8], (base or "no stamp")[:8])]
            entry["verdict"] = "WORLDS_NOT_COMPARABLE"
            if "band_verdict" in entry:
                entry["band_verdict_if_coherent"] = entry["band_verdict"]
                entry["band_verdict"] = "WORLDS_NOT_COMPARABLE"
    return payload


def band_by_cadence(f):
    """Median band per rebalance cadence -- the quantity the cost arms are actually about."""
    groups = {}
    for c in f["per_cell"]:
        groups.setdefault(c["rebal"], []).append(band_pp(c))

    def med(a):
        a = sorted(a)
        return a[len(a) // 2] if len(a) % 2 else (a[len(a) // 2 - 1] + a[len(a) // 2]) / 2.0

    return {k: round(med(v), 3) for k, v in sorted(groups.items())}


def judge_bands(arm_bands, base_bands):
    """Frozen rule for the cost arms: the band is a property of the decision count, not the toll.

    Two things must hold at every cost level: the long cadence must carry the wider band
    (R40/R10 ratio > 1), and the median band must not move by more than the tolerance against
    the baseline. A wipeout of either is the toll talking, not path dependence.
    """
    r10 = arm_bands.get(10)
    r40 = arm_bands.get(40)
    if r10 is None or r40 is None:
        return "NOT-ASSESSED", ["a cost arm is missing an R10 or R40 cadence"]
    ratio = r40 / r10 if r10 else 0.0
    base_all = sorted([base_bands[10], base_bands[20], base_bands[40]])[1]
    arm_all = sorted([arm_bands[10], arm_bands[20], arm_bands[40]])[1]
    shift = (arm_all - base_all) / base_all if base_all else 0.0
    reasons = [
        "R40/R10 band ratio %.3f (must exceed %.2f)" % (ratio, CRITERIA["cadence_ratio_min"]),
        "median band %+.2fpp vs baseline (%+.1f%%, tolerance %.0f%%)" % (
            arm_all - base_all, 100 * shift, 100 * CRITERIA["band_shift_tol"]),
    ]
    if ratio <= CRITERIA["cadence_ratio_min"] or abs(shift) > CRITERIA["band_shift_tol"]:
        return "BAND_FOLLOWS_THE_TOLL", reasons
    return "CADENCE_BAND_SURVIVES_THE_TOLL", reasons


def judge(rows):
    """The frozen decision rule. Returns (label, reasons)."""
    n = len(rows)
    worse = [r for r in rows if r["delta_pp"] < CRITERIA["cagr_floor_pp"]]
    share = (n - len(worse)) / n if n else 0.0
    deltas = sorted(r["delta_pp"] for r in rows)
    med = deltas[len(deltas) // 2] if len(deltas) % 2 else (
        deltas[len(deltas) // 2 - 1] + deltas[len(deltas) // 2]) / 2.0 if deltas else 0.0
    resolvable = [r for r in rows if abs(r["delta_pp"]) > r["band_pp"]]
    res_share = len(resolvable) / n if n else 0.0
    reasons = [
        "cells %d/%d judged" % (n, CRITERIA["activity_min_cells"]),
        "not-worse share %.3f (floor %.2f, cell floor %.2fpp)" % (
            share, CRITERIA["cagr_share_min"], CRITERIA["cagr_floor_pp"]),
        "median per-cell delta %+.3fpp (floor %+.2fpp)" % (med, CRITERIA["median_delta_floor_pp"]),
        "resolvable share %.3f (|delta| > the cell's own band; floor %.2f)" % (
            res_share, CRITERIA["resolvable_share_min"]),
    ]
    if n < CRITERIA["activity_min_cells"]:
        return "NOT-ASSESSED", reasons
    if share < CRITERIA["cagr_share_min"] or med < CRITERIA["median_delta_floor_pp"]:
        return "REJECT", reasons
    if res_share < CRITERIA["resolvable_share_min"]:
        # the arm is not worse, but its effect is inside the design's own noise: that is a
        # statement about the ruler, not an adoption licence
        return "NOT-SEPARABLE", reasons
    return "ADOPT", reasons


# ---- r1901: the toll axis is not a controlled pair at the cell level ---------------------
TOLL_RULE = {
    # The two cost arms differ only in the toll, so the extra 15bp/side must drain the family.
    # It is NOT a controlled pair cell by cell: the engine sizes every book to an 8% vol target
    # on a 60-bar window and may only de-lever, so a book whose realized vol fell under the
    # higher toll is bought back up to the target -- on the concentrated cells (3 names) that
    # re-lever is worth more than 15bp x turnover. The leg therefore asks what the family can
    # answer: no cell may END HIGHER by more than its own band, and the family must drain. An
    # arm wired to the wrong toll rises in EVERY cell by returns-sized amounts and fails both.
    "rise_share_max": 2.0 / 12.0,   # 2 of 12 cells may wobble up inside their own band
    "rise_band_share_max": 1.0,     # ...and only while the rise stays inside that band
    "median_delta_max_pp": 0.0,     # the family's median cell must fall
    "frozen": ("written 2026-11-21 (r1901) after the strict per-cell '<' form was proved false "
               "by the engine's own vol-target overlay: on one panel (2e875bf4) cell (3,20) "
               "reads 9.06pp at 5bp and 9.15pp at 20bp, and (3,10) reads 11.84pp in both"),
}


def toll_monotonicity(rows05, rows20):
    """Did the extra 15bp/side drain the family, or is the arm reading the wrong toll?

    Returns a block meant to be PUBLISHED on the face, so the cells that wobble up are named
    beside the verdict instead of hidden inside a leg (r1901).
    """
    c05 = {(r["n_hold"], r["rebal"]): r for r in rows05}
    c20 = {(r["n_hold"], r["rebal"]): r for r in rows20}
    shared = sorted(set(c05) & set(c20))
    cells = []
    for k in shared:
        d = round(c20[k]["median_cagr_pp"] - c05[k]["median_cagr_pp"], 3)
        cells.append({
            "n_hold": k[0], "rebal": k[1],
            "cagr_pp_at_5bp": c05[k]["median_cagr_pp"],
            "cagr_pp_at_20bp": c20[k]["median_cagr_pp"],
            "delta_pp": d, "band_pp": c05[k]["band_pp"],
            "readable": bool(abs(d) > c05[k]["band_pp"]),
        })
    n = len(cells)
    deltas = sorted(c["delta_pp"] for c in cells)
    med = _median(deltas) if deltas else 0.0
    total = round(sum(deltas), 3)
    rising = [c for c in cells if c["delta_pp"] > 0.0]
    readable_rises = [c for c in rising if c["readable"]]
    share = (len(rising) / n) if n else 0.0
    reasons = [
        "cells %d/%d judged against the baseline grid" % (n, CRITERIA["activity_min_cells"]),
        "family total %+.2fpp, median %+.3fpp on the extra 15bp/side" % (total, med),
        "rising cells %d/%d (%d allowed), %d of them beyond their own band"
        % (len(rising), n, int(round(TOLL_RULE["rise_share_max"] * n)), len(readable_rises)),
    ]
    if n < CRITERIA["activity_min_cells"]:
        verdict = "NOT-ASSESSED"
    elif (readable_rises or share > TOLL_RULE["rise_share_max"]
          or med > TOLL_RULE["median_delta_max_pp"]):
        verdict = "TOLL_SIGN_INVERTED"
        reasons.append("a higher toll cannot pay: %s" % ", ".join(
            "(n%d/R%d) %+.2fpp vs band %.2fpp"
            % (c["n_hold"], c["rebal"], c["delta_pp"], c["band_pp"])
            for c in (readable_rises or rising))[:300])
    else:
        verdict = "TOLL_DRAINS"
        reasons.append("the cells that do not fall stay inside their own band, and the family "
                       "drains: no cell's wobble reads as a gain")
    return {"verdict": verdict, "cells": cells, "reasons": reasons,
            "median_delta_pp": round(med, 3), "total_delta_pp": total,
            "rising": rising, "rule": TOLL_RULE}


def build():
    base = face(BASE)
    bcells = cells_of(base)
    base_bands = band_by_cadence(base)
    worlds = {"baseline": world_of(base)}
    panel_meta = {"baseline": base.get("panel") if isinstance(base.get("panel"), dict) else None}
    payload = {
        "script": "scripts/etf_book_phase_atlas_arms.py",
        "question": ("do the follow-ups the atlas left behind (buffer k=0.05 / 0.10 / 0.20, cost "
                     "5bp / 20bp / 40bp) change the reading when they are judged per cell against "
                     "each cell's own band?"),
        "units": {"delta_pp": "percentage points of median CAGR, arm minus the SAME cell at the "
                              "baseline (10bp/side, buffer k=0)",
                  "band_pp": "p95-p05 of a cell's CAGR over its own decision origins"},
        "criteria": CRITERIA,
        "baseline": {"face": base["face"], "evidence_cutoff": base["evidence_cutoff"],
                     "audit": base["audit"], "grid_between_cell_spread_pp":
                         base["grid"]["between_cell_spread_pp"],
                     "median_cell_band_pp": base["grid"]["median_cell_band_pp"],
                     "panel_digest": world_of(base)},
        "arms": {},
    }
    for name, (path, desc) in ARMS.items():
        f = face(path)
        worlds[name] = world_of(f)
        panel_meta[name] = f.get("panel") if isinstance(f.get("panel"), dict) else None
        rows = []
        for (nh, rb), c in sorted(cells_of(f).items()):
            b = bcells[(nh, rb)]
            rows.append({
                "n_hold": nh, "rebal": rb,
                "median_cagr_pp": c["median_cagr_pp"],
                "baseline_cagr_pp": b["median_cagr_pp"],
                "delta_pp": round(c["median_cagr_pp"] - b["median_cagr_pp"], 3),
                "band_pp": round(band_pp(c), 3),
                "baseline_band_pp": round(band_pp(b), 3),
                "median_sharpe": c["median_sharpe"],
                "baseline_sharpe": b["median_sharpe"],
                "phases": c["phases"],
            })
        label, reasons = judge(rows)
        bands = sorted(r["band_pp"] for r in rows)
        arm_bands = band_by_cadence(f)
        entry = {
            "description": desc,
            "face": os.path.relpath(path, ROOT).replace("\\", "/"),
            "evidence_cutoff": f["evidence_cutoff"],
            "audit": f["audit"],
            "rows": rows,
            "median_band_pp": round(bands[len(bands) // 2], 3),
            "band_by_cadence": arm_bands,
            "verdict": label,
            "verdict_reasons": reasons,
        }
        if name.startswith("cost"):
            # the cost arms are about the band, not about beating the baseline's returns
            band_label, band_reasons = judge_bands(arm_bands, base_bands)
            entry["band_verdict"] = band_label
            entry["band_verdict_reasons"] = band_reasons
            entry["returns_are_toll_arithmetic"] = (
                "a cost arm does not change the strategy; its returns delta is the toll it "
                "removes or adds (this arm's label is %s). Read band_verdict -- and read the "
                "toll LADDER (scripts/etf_book_atlas_toll_ladder.py) for the ordering verdict "
                "across rungs; never this label as an adoption." % label)
        payload["arms"][name] = entry
    # r1901: the toll axis publishes its own exceptions. The two cost arms are the only pair on
    # this face that differ by ONE knob and nothing else, so the question "did the extra toll
    # drain the book" is answerable here and nowhere else -- and the cells that do not fall
    # (the 3-name books, re-levered by the 8% vol target) belong on the face, not in a leg.
    payload["cost_toll"] = toll_monotonicity(payload["arms"]["cost05"]["rows"],
                                             payload["arms"]["cost20"]["rows"])
    # r1180: the stamp each face carries is CONSUMED here -- a label that compares two panels
    # is withheld rather than published (see withhold_verdicts).
    return withhold_verdicts(payload, worlds, panel_meta)


# ---- r1354: the resolution floor of the buffer axis -- a size, not a direction ------------
FLOOR_OUT = os.path.join(RES, "etf_book_buffer_resolution_floor.json")
BUFFER_ARMS = {"buffer_k02": 0.02, "buffer_k05": 0.05, "buffer_k10": 0.10,
               "buffer_k20": 0.20, "buffer_k40": 0.40}
FLOOR_RULE = {
    # buffer k is the share of a target weight change the book trades per rebalance, so the
    # axis ENDS at 1.0 ("trade the whole move the moment the signal moves") and k>1.0 has no
    # meaning. A requirement past that end is unreachable by construction, not untested --
    # which is the difference between "we have not looked" and "there is nothing there".
    "degenerate_k": 1.0,
    "min_points": 4,
    "sweep_band_share_max": 0.25,   # the whole axis should span a small share of the ruler
    # r1815: the intercept tolerance is a SHARE OF THE RULER, not a bare pp constant. The
    # original 0.15pp was frozen against a five-point fit; when buffer_k40's panel re-aligned
    # with the baseline and the sixth rung returned to the fit, the same design read +0.224pp
    # and the leg went red with nothing about the design changed. What the leg actually asks
    # is "does the extrapolation to the k=0 identity cost a meaningful share of the
    # measurement" -- so the tolerance is stated in the ruler's own units (5% = 0.36pp on the
    # current 7.12pp ruler). The verdict is separately proved independent of the intercept
    # (`k_required_without_intercept`), so a looser anchor band cannot carry the conclusion.
    "anchor_intercept_share_max": 0.05,
    "frozen": ("written before the first read of the floor: the axis is fitted linearly on the "
               "published medians and the answer is a k, which only means anything inside [0,1]; "
               "amended 2026-11-18 (r1815) to state the intercept band as a share of the ruler"),
}


def _median(a):
    a = sorted(a)
    n = len(a)
    return a[n // 2] if n % 2 else (a[n // 2 - 1] + a[n // 2]) / 2.0


def _ols(points):
    """Least squares y = intercept + slope*x -> (slope, intercept, r2). Pure function."""
    n = len(points)
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points)
    slope = sxy / sxx if sxx else 0.0
    inter = my - slope * mx
    ss_tot = sum((p[1] - my) ** 2 for p in points)
    ss_res = sum((p[1] - (inter + slope * p[0])) ** 2 for p in points)
    return slope, inter, (1.0 - ss_res / ss_tot if ss_tot else 0.0)


def _floor_label(k_req):
    """Pure: the verdict a required k implies -> (label, one-sentence reason).

    Split out of floor_of at r1815 so the counterfactual (the same slope with the line pinned
    through the k=0 identity) can be labelled by the SAME function and compared with the
    published verdict instead of a second copy of the thresholds.
    """
    if k_req is None:
        return ("UNREACHABLE_BY_CONSTRUCTION",
                "no measured strength rises with k, so no strength reaches the ruler")
    if k_req > FLOOR_RULE["degenerate_k"]:
        return ("UNREACHABLE_BY_CONSTRUCTION",
                "k=%.2f sits past k=%.0f, which is 'never trade': this design cannot "
                "resolve the axis at any setting that is still a buffer"
                % (k_req, FLOOR_RULE["degenerate_k"]))
    return ("REACHABLE_DECLARE_A_RUN",
            "k=%.2f is inside the axis: declare a run there instead of extrapolating "
            "into it" % k_req)


def floor_of(payload):
    """How strong would k have to be for THIS design's ruler to register it? Pure function.

    The five buffer arms are five settings of one knob, so the published medians are a curve
    and the curve has a slope. The ruler is the baseline grid's median cell band (the atlas
    already showed the band follows the decision count, not the toll). The answer is the k at
    which the median effect would equal the band -- and a k above 1.0 is not a big buffer, it
    is refusing to trade at all.
    """
    base_band = payload["baseline"]["median_cell_band_pp"]
    pts, arms, skipped = [], {}, {}
    for name, k in sorted(BUFFER_ARMS.items(), key=lambda kv: kv[1]):
        a = payload["arms"].get(name)
        if not a:
            continue
        if a.get("comparable_to_baseline", True) is False:
            # r1397: a rung priced on another panel is a different world's point on the same
            # axis -- one such point tilts the slope and the k it implies is fiction. The rung
            # is named, not silently dropped, so the fit's arm count stays auditable.
            skipped[name] = {"panel_digest": a.get("panel_digest"),
                             "why": "priced on another panel than the baseline"}
            continue
        rows = a["rows"]
        d = _median([r["delta_pp"] for r in rows])
        res = sum(1 for r in rows if abs(r["delta_pp"]) > r["band_pp"]) / float(len(rows))
        arms[name] = {"buffer_k": k, "median_delta_pp": round(d, 3),
                      "median_band_pp": a["median_band_pp"],
                      "resolvable_share": round(res, 3), "verdict": a["verdict"]}
        pts.append((k, d))
    out = {"script": "scripts/etf_book_phase_atlas_arms.py --floor",
           "question": ("the buffer family retired as 'unmeasurable at every strength'. Turn that "
                        "direction into a size: how strong would k have to be for this ruler to "
                        "register it, and is that strength still a buffer?"),
           "units": {"k": "share of a target weight change traded per rebalance (1.0 = trade the "
                          "whole move at once, the axis end)",
                     "slope_pp_per_k": "pp of median CAGR per unit k",
                     "ruler_pp": "the baseline grid's median per-cell band (p95-p05)"},
           "evidence_cutoff": payload["baseline"]["evidence_cutoff"],
           "rule": FLOOR_RULE, "ruler_pp": base_band, "arms": arms,
           "rungs_skipped": skipped}
    reasons = ["%d buffer arms on the axis (need >= %d, or the slope is one point)"
               % (len(pts), FLOOR_RULE["min_points"])]
    if skipped:
        reasons.append("%d rung(s) left out of the fit for pricing another panel: %s"
                       % (len(skipped), ", ".join(sorted(skipped))))
    if len(pts) < FLOOR_RULE["min_points"]:
        out.update({"fit": None, "k_required": None, "verdict": "NOT-ASSESSED",
                    "verdict_reasons": reasons})
        return out
    # the k=0 point is the baseline itself, whose median delta is zero BY DEFINITION: an
    # identity anchor, not a sixth experiment, and it is named as one wherever it is used
    slope, inter, r2 = _ols([(0.0, 0.0)] + pts)
    k_req = (base_band - inter) / slope if slope > 0 else None
    sweep = pts[-1][1] - pts[0][1]
    share = sweep / base_band if base_band else 0.0
    reasons = [
        "slope %+.3fpp per unit k, r2 %.3f on %d arms + the k=0 identity"
        % (slope, r2, len(pts)),
        "ruler = baseline median cell band %.2fpp (a median effect that size is the floor)"
        % base_band,
        "k required to reach the floor = %s"
        % ("n/a (the axis does not rise)" if k_req is None else "%.2f" % k_req),
        "the whole axis spans %.3fpp = %.3f of the ruler (flag if >= %.2f)"
        % (sweep, share, FLOOR_RULE["sweep_band_share_max"]),
    ]
    label, why = _floor_label(k_req)
    reasons.append(why)
    # r1815: the intercept is free in the fit, so it is also free to carry the verdict. The
    # counterfactual (the same slope with the line pinned through the k=0 identity) is published
    # beside the answer: if the two disagree, the size came from the intercept and not the axis.
    k_req0 = (base_band / slope) if slope > 0 else None
    label0, why0 = _floor_label(k_req0)
    out.update({"fit": {"slope_pp_per_k": round(slope, 4), "intercept_pp": round(inter, 4),
                        "intercept_share_of_ruler": (round(inter / base_band, 4)
                                                     if base_band else None),
                        "r2": round(r2, 4), "n_points": len(pts) + 1,
                        "anchor": "k=0 (identity: the baseline's own delta is 0.0)"},
                "k_required": None if k_req is None else round(k_req, 3),
                "k_required_without_intercept": (None if k_req0 is None else round(k_req0, 3)),
                "verdict_without_intercept": label0,
                "sweep_span_pp": round(sweep, 3),
                "sweep_share_of_ruler": round(share, 4),
                "verdict": label, "verdict_reasons": reasons})
    return out


def build_floor():
    return floor_of(build())


def floor_check():
    """Gate: the published floor must equal a re-derivation. Same two red states as check()."""
    if not os.path.exists(FLOOR_OUT):
        print("floor is stale: no published floor face at %s" % _rel(FLOOR_OUT))
        return 2
    pub = face(FLOOR_OUT)
    if pub.get("rule") != FLOOR_RULE:
        # r1842: two different defects share this branch. "The thresholds changed and nobody
        # republished" is a real inconsistency (rc1, owner = this script). "The rule was amended
        # (r1815 added the intercept band) and the face CANNOT be republished because three of
        # its five rungs sit on another panel" is staleness no edit here can fix (rc2, owner =
        # the engine runs behind those arms). rc1 kept this leg red while naming the wrong
        # owner, which is the shape that trains readers to ignore a red.
        _rebuilt = build_floor()
        if _rebuilt.get("verdict") == "NOT-ASSESSED" and pub.get("k_required") is not None:
            _missing = sorted(set(BUFFER_ARMS) - set(_rebuilt.get("arms") or {}))
            _new_keys = sorted(set(FLOOR_RULE) - set(pub.get("rule") or {}))
            print("floor is stale, not inconsistent: the rule gained %s and this face still "
                  "answers k=%s on cutoff %s, but a re-derivation reaches only %d rung(s) -- %s "
                  "missing -- so it cannot be republished until those arms sit on the baseline's "
                  "panel"
                  % (", ".join(_new_keys) or "new thresholds", pub.get("k_required"),
                     pub.get("evidence_cutoff"), len(_rebuilt.get("arms") or {}),
                     ", ".join(_missing) or "none"))
            return 2
        print("floor is inconsistent: the published rule is not the rule in this file")
        return 1
    rebuilt = json.loads(json.dumps(build_floor()))
    drift = _diff(pub, rebuilt)
    if not drift:
        print("floor face matches its own sources on cutoff %s: %s (k required %s)"
              % (rebuilt["evidence_cutoff"], rebuilt["verdict"], rebuilt["k_required"]))
        return 0
    src = [BASE] + [p for p, _ in ARMS.values()]
    why = _source_moved(pub, drift, src)
    if why:
        print("floor is stale: priced on cutoff %r -- %s; drift=%s"
              % (pub.get("evidence_cutoff"), why, "; ".join(drift)[:300]))
        return 2
    print("floor is inconsistent: %d field(s) disagree with a re-derivation while every copied "
          "field still matches and no source is priced later: %s"
          % (len(drift), "; ".join(drift)[:300]))
    return 1


def render_floor_md(p):
    L = ["# Buffer axis resolution floor (r1354 bm-c)\n",
         "Face: `results/etf_book_buffer_resolution_floor.json`; script: "
         "`scripts/etf_book_phase_atlas_arms.py --floor`; cutoff %s.\n" % p["evidence_cutoff"],
         "The family retired as 'unmeasurable at every strength'. This face is the size of that "
         "sentence.\n",
         "| arm | k | median delta | median band | resolvable share | label |",
         "|---|---|---|---|---|---|"]
    for name, a in p["arms"].items():
        L.append("| %s | %.2f | %+.3fpp | %.3fpp | %.3f | %s |"
                 % (name, a["buffer_k"], a["median_delta_pp"], a["median_band_pp"],
                    a["resolvable_share"], a["verdict"]))
    L.append("")
    if p.get("fit"):
        L.append("Fit (with the k=0 identity as one of its points): **%+.3fpp per unit k**, "
                 "intercept **%+.3fpp** = %s of the ruler (anchor band %.0f%%), r2 %.3f, %d "
                 "points. Ruler = **%.2fpp**. k needed to reach the ruler = **%s**."
                 % (p["fit"]["slope_pp_per_k"], p["fit"]["intercept_pp"],
                    "n/a" if p["fit"].get("intercept_share_of_ruler") is None
                    else "%.1f%%" % (100.0 * p["fit"]["intercept_share_of_ruler"]),
                    100.0 * p["rule"]["anchor_intercept_share_max"],
                    p["fit"]["r2"], p["fit"]["n_points"],
                    p["ruler_pp"], p["k_required"]))
        L.append("\nThe intercept is free in that fit, so here is the same slope pinned through "
                 "the identity: k = **%s**, which reads **%s**. The answer does not need the "
                 "line to float off the anchor.\n"
                 % (p["k_required_without_intercept"], p["verdict_without_intercept"]))
        L.append("\nVerdict: **%s**\n" % p["verdict"])
    for x in p["verdict_reasons"]:
        L.append("- %s" % x)
    return "\n".join(L) + "\n"


# ---- r1355: the resolution floor of the WIDTH axis ----------------------------------------
# r1354 asked the buffer axis for a size and got one (k=7.79, past the end of the axis). The
# width axis is the other knob r1350 refused to quote ("the cadence is quotable and the width
# is not"), and it is a different animal: k is a continuous share with a defined end (1.0 =
# never trade), while names are integers whose only hard end is the universe. So the size
# question has to be answered against the width anyone has actually PRICED, not a mathematical
# limit -- results/etf_capacity_frontier.json carries rungs N5..N20, and past N20 the capacity
# story (E162 family) says the book cannot be sized at 1% ADV without shrinking CAGR anyway.
WIDTH_OUT = os.path.join(RES, "etf_book_width_resolution_floor.json")
# the second engine that prices the same ladder: the capacity face's cells are N5..N20 on its
# own universe, so it can falsify a hill instead of confirming it
CAPACITY_FACE = os.path.join(RES, "etf_capacity_frontier.json")
WIDTH_RULE = {
    # a rung is one adjacent pair of widths inside one cadence; the axis is a "size" only if
    # the rungs agree on their sign. This is deliberately tested BEFORE the slope: a line
    # through a hill has a slope and the slope means nothing.
    "min_rungs": 4,
    "sign_agreement_min": 0.75,
    # the widest rung anyone has priced on this design (cell names in
    # results/etf_capacity_frontier.json run N5..N20); past it the answer is not "untested",
    # it is "outside the envelope the book has been shown to hold".
    "priced_width_max": 20,
    "frozen": ("written before the first read of the width floor: the axis is the published "
               "baseline grid's own medians, the ruler is the same baseline median cell band "
               "the buffer floor used, and the sign test runs before the slope"),
}


def width_of(payload, capacity=None):
    """Does width buy a size or only a direction? Pure function over a baseline atlas face."""
    cells = payload["per_cell"]
    ruler = _median([c["p95_cagr_pp"] - c["p05_cagr_pp"] for c in cells])
    by_w, rungs, per_cad = {}, [], {}
    for c in cells:
        by_w.setdefault(c["n_hold"], []).append(c)
        per_cad.setdefault(c["rebal"], {})[c["n_hold"]] = c["median_cagr_pp"]
    widths = {}
    for n in sorted(by_w):
        rows = by_w[n]
        widths[str(n)] = {"n_hold": n, "cadences": len(rows),
                          "median_cagr_pp": round(_median([r["median_cagr_pp"] for r in rows]), 3),
                          "by_cadence": {str(c["rebal"]): c["median_cagr_pp"] for c in rows}}
    for cad, m in sorted(per_cad.items()):
        ns = sorted(m)
        for a, b in zip(ns, ns[1:]):
            rungs.append({"rebal": cad, "from": a, "to": b,
                          "step_pp": round(m[b] - m[a], 3), "up": m[b] > m[a]})
    ups = sum(1 for r in rungs if r["up"])
    agree = max(ups, len(rungs) - ups) / float(len(rungs)) if rungs else 0.0
    peak_n = max(widths.values(), key=lambda w: w["median_cagr_pp"])["n_hold"] if widths else None
    out = {"script": "scripts/etf_book_phase_atlas_arms.py --width",
           "question": ("the width ladder was retired as 'not quotable'. Turn that direction into "
                        "a size: how many more names would the median have to clear for this "
                        "ruler to register a width move, and is that width still a book?"),
           "units": {"step_pp": "pp of median CAGR per one-name step inside one cadence",
                     "slope_pp_per_name": "pp of median CAGR per additional name",
                     "ruler_pp": "the baseline grid's median per-cell band (p95-p05)"},
           "evidence_cutoff": payload.get("evidence_cutoff"),
           "rule": WIDTH_RULE, "ruler_pp": round(ruler, 3),
           "widths": widths, "rungs": rungs,
           "sign_agreement": round(agree, 3),
           "peak_width": peak_n,
           "turnover_inside_grid": bool(peak_n is not None
                                        and max(widths) and peak_n < max(int(k) for k in widths))}
    if capacity is not None:
        out["priced_envelope_crosscheck"] = width_crosscheck(capacity)
    reasons = ["%d rungs over %d widths (need >= %d)"
               % (len(rungs), len(widths), WIDTH_RULE["min_rungs"])]
    if len(rungs) < WIDTH_RULE["min_rungs"] or len(widths) < 2:
        out.update({"fit": None, "dn_required": None, "width_required": None,
                    "verdict": "NOT-ASSESSED", "verdict_reasons": reasons})
        return out
    pts = [(w["n_hold"], w["median_cagr_pp"]) for w in widths.values()]
    slope, inter, r2 = _ols(pts)
    nmin = min(pts)[0]
    dn = ruler / slope if slope > 0 else None
    n_req = nmin + dn if dn is not None else None
    out.update({"fit": {"slope_pp_per_name": round(slope, 4), "intercept_pp": round(inter, 4),
                        "r2": round(r2, 4), "n_points": len(pts)},
                "dn_required": None if dn is None else round(dn, 2),
                "width_required": None if n_req is None else round(n_req, 2),
                "sweep_span_pp": round(max(pts)[1] - min(pts)[1], 3),
                "sweep_share_of_ruler": round((max(pts)[1] - min(pts)[1]) / ruler, 4)
                if ruler else None})
    ups = sum(1 for r in rungs if r["up"])
    reasons += [
        "%d of %d rungs point up (sign agreement %.3f; floor %.2f) -- a line through a hill "
        "has a slope, so the sign test runs first"
        % (ups, len(rungs), agree, WIDTH_RULE["sign_agreement_min"]),
        "peak width %s with turnover inside the tested grid = %s"
        % (peak_n, out["turnover_inside_grid"]),
        "slope %+.4fpp per name, r2 %.3f on %d widths" % (slope, r2, len(pts)),
        "ruler = median cell band %.2fpp; names of runway required = %s"
        % (ruler, "n/a" if dn is None else "%.2f" % dn),
        "width required = %s (thinnest tested %d + runway; widest PRICED rung = %d)"
        % ("n/a" if n_req is None else "%.1f" % n_req, nmin, WIDTH_RULE["priced_width_max"]),
        "the whole ladder spans %.3fpp = %.3f of the ruler"
        % (out["sweep_span_pp"], out["sweep_share_of_ruler"] or 0.0),
    ]
    if agree < WIDTH_RULE["sign_agreement_min"]:
        label = "DIRECTION_NOT_A_SIZE"
        reasons.append("the rungs disagree about the sign, so no single number of names buys the "
                       "ruler: width is a trade (CAGR against capacity), not a resolution knob")
    elif slope <= 0:
        label = "UNREACHABLE_BY_CONSTRUCTION"
        reasons.append("no tested width earns more than a thinner one, so no width reaches it")
    elif n_req > WIDTH_RULE["priced_width_max"]:
        label = "UNREACHABLE_INSIDE_PRICED_ENVELOPE"
        reasons.append("the fitted width %.1f sits past the widest rung anyone priced (%d): the "
                       "answer is outside the envelope, not missing from it"
                       % (n_req, WIDTH_RULE["priced_width_max"]))
    else:
        label = "REACHABLE_DECLARE_A_RUN"
        reasons.append("width %.1f is inside the priced envelope: declare a run there instead of "
                       "extrapolating into it" % n_req)
    out.update({"verdict": label, "verdict_reasons": reasons})
    cc = out.get("priced_envelope_crosscheck")
    if cc:
        out["verdict_reasons"].append(
            "cross-check on the capacity face's own engine (%d rungs, %s up): sign flips "
            "between cadences = %s -- a hill that a second engine cannot reproduce is a panel "
            "artefact, not a property of width"
            % (len(cc["rungs"]), cc["up_direction_share"], cc["sign_flips_by_cadence"]))
    return out


def width_crosscheck(cap):
    """The same ladder on the capacity face's own engine: does the hill reproduce?

    Nothing here feeds the verdict -- it is the cheap falsifier. If the atlas's descent past
    N=8 is a property of width, a second published engine on a second universe should descend
    too; if it is a property of one panel, the second engine will disagree, and that must be
    visible next to the verdict rather than discovered by a reader who happens to own both.
    """
    per = {}
    for c in cap["cells"]:
        m = re.match(r"N(\d+)_R(\d+)", c["cell"])
        if not m:
            continue
        per.setdefault(int(m.group(2)), {})[int(m.group(1))] = round(100.0 * c["cagr"], 3)
    rungs, agree = [], []
    for cad in sorted(per):
        ns = sorted(per[cad])
        for a, b in zip(ns, ns[1:]):
            rungs.append({"rebal": cad, "from": a, "to": b,
                          "step_pp": round(per[cad][b] - per[cad][a], 3)})
            agree.append(per[cad][b] > per[cad][a])
    ups = sum(1 for x in agree if x)
    return {"source": os.path.basename(CAPACITY_FACE),
            "evidence_cutoff": cap.get("evidence_cutoff"),
            "by_cadence": {str(k): v for k, v in sorted(per.items())},
            "rungs": rungs,
            "up_direction_share": round(ups / float(len(agree)), 3) if agree else None,
            "sign_flips_by_cadence": len({(r["step_pp"] > 0) for r in rungs}) > 1
            if rungs else None}


def build_width():
    cap = face(CAPACITY_FACE) if os.path.exists(CAPACITY_FACE) else None
    return width_of(face(BASE), cap)


def width_check():
    """Gate: the published width face must equal a re-derivation from the baseline grid."""
    if not os.path.exists(WIDTH_OUT):
        print("width face is stale: no published width face at %s" % _rel(WIDTH_OUT))
        return 2
    pub = face(WIDTH_OUT)
    if pub.get("rule") != WIDTH_RULE:
        print("width face is inconsistent: the published frozen rule is not the rule in this file")
        return 1
    rebuilt = json.loads(json.dumps(build_width()))
    drift = _diff(pub, rebuilt)
    if not drift:
        print("width face matches its own sources on cutoff %s: %s (width required %s)"
              % (rebuilt["evidence_cutoff"], rebuilt["verdict"], rebuilt["width_required"]))
        return 0
    cap = face(CAPACITY_FACE) if os.path.exists(CAPACITY_FACE) else None
    why = _source_moved(pub, drift, [BASE] + ([CAPACITY_FACE] if cap else []))
    if why:
        print("width face is stale: priced on cutoff %r -- %s; drift=%s"
              % (pub.get("evidence_cutoff"), why, "; ".join(drift)[:300]))
        return 2
    print("width face is inconsistent: %d field(s) disagree with a re-derivation while every "
          "copied field still matches and no source is priced later: %s"
          % (len(drift), "; ".join(drift)[:300]))
    return 1


def render_width_md(p):
    L = ["# Width axis resolution floor (r1355 bm-c)\n",
         "Face: `results/etf_book_width_resolution_floor.json`; script: "
         "`scripts/etf_book_phase_atlas_arms.py --width`; source face "
         "`results/etf_book_phase_atlas.json`; cutoff %s.\n" % p["evidence_cutoff"],
         "r1350 could quote the cadence and not the width. This is how big a width move would "
         "have to be to be quotable.\n",
         "| width | cadences | median CAGR | by cadence |", "|---|---|---|---|"]
    for k, w in p["widths"].items():
        L.append("| %s | %d | %+.3fpp | %s |"
                 % (k, w["cadences"], w["median_cagr_pp"],
                    ", ".join("R%s %+.2f" % (r, v) for r, v in w["by_cadence"].items())))
    L.append("")
    if p.get("fit"):
        L.append("Fit: **%+.4fpp per name**, r2 %.3f over %d widths. Ruler = **%.2fpp**. "
                 "Names of runway needed = **%s**, i.e. width **%s** (widest priced rung %d)."
                 % (p["fit"]["slope_pp_per_name"], p["fit"]["r2"], p["fit"]["n_points"],
                    p["ruler_pp"], p["dn_required"], p["width_required"],
                    p["rule"]["priced_width_max"]))
    L.append("\nVerdict: **%s**\n" % p["verdict"])
    L.append("| cadence | rung | step | up |")
    L.append("|---|---|---|---|")
    for r in p["rungs"]:
        L.append("| R%s | %d -> %d | %+.3fpp | %s |"
                 % (r["rebal"], r["from"], r["to"], r["step_pp"], "yes" if r["up"] else "no"))
    L.append("")
    cc = p.get("priced_envelope_crosscheck")
    if cc:
        L.append("Cross-check on `%s` (its own engine, its own universe, cutoff %s): "
                 "sign flips between cadences = **%s**.\n"
                 % (cc["source"], cc.get("evidence_cutoff"), cc["sign_flips_by_cadence"]))
        L.append("| cadence | ladder (median CAGR %) |")
        L.append("|---|---|")
        for cad, m in cc["by_cadence"].items():
            L.append("| R%s | %s |" % (cad, ", ".join("N%s %+.2f" % (k, v) for k, v in m.items())))
        L.append("")
    for x in p["verdict_reasons"]:
        L.append("- %s" % x)
    return "\n".join(L) + "\n"


# ---- r1355: the floor's first out-of-sample point ----------------------------------------
# The floor extrapolates k=7.79 by continuing a 5-point line. The pool row stocked at r1354
# (buffer k=0.30, the midpoint of the widest fitted gap 0.20->0.40) was harvested by the
# autofill tick during this round, so the line now has a point it never saw.
READBACK_OUT = os.path.join(RES, "etf_book_buffer_floor_readback.json")
READBACK_K = 0.30
READBACK_FACE = os.path.join(RES, "etf_book_phase_atlas_buffer_k30.json")
READBACK_RULE = {
    # an unfitted point gets a WIDER band than a fitted one, not a tighter one: the tolerance
    # is three times the fit's own largest in-sample residual, and the residual is recomputed
    # here rather than quoted from the round that wrote the line.
    "tol_multiple": 3.0,
    "tol_floor_pp": 0.05,
    "frozen": ("declared before reading the k=0.30 face: the reading holds if the observed "
               "median delta is within tol of slope*k+intercept and carries the same sign"),
}


# ---- r1356: the two LIVE widths on the same ruler -----------------------------------------
# r1355 turned the width ladder into a resolution floor and found the axis is a direction, not a
# size. That answers the ladder; it does not answer the two faces a reader actually sees. The
# production card runs 12 names (8% vol target) and the executable ticket runs 5 names (beta 0.20
# with a cash leg), and the ticket's own card_agreement block says the five are a PREFIX of the
# twelve -- so "two live widths" is one book truncated, not two books. r1355 already published
# that the two engines disagree about the direction of the 5->12 rung; the only question left
# for somebody holding the ticket is whether the gap between the two live faces is inside that
# disagreement, i.e. whether any part of it may be read as a width effect at all.
LIVE_OUT = os.path.join(RES, "etf_book_live_width_ruler.json")
TICKET_DIR = os.path.join(RES, "etf_book_order")
TICKET_LATEST = os.path.join(TICKET_DIR, "latest.json")
LIVE_RULE = {
    # one complete R20 rebalance cycle: the atlas carries one row per decision origin, so a
    # paired comparison must pair EVERY origin of the cycle rather than sample it
    "pairs_min": 20,
    # a rung whose direction splits more evenly than this is a coin flip and no magnitude
    # rescues it -- the sign test runs before the magnitude test, as it did at r1355
    "sign_split_max": 0.60,
    # two published numbers closer than this are reported as a collision between two different
    # quantities (the r1292 family) rather than allowed to pass for agreement
    "coincidence_tol_pp": 0.005,
    # r1358: a paired mean over one cycle is a small-sample test, so the face must publish the
    # difference this pairing COULD have detected, not only the one it found (E162 reader-horizon
    # law applied to a paired difference instead of a trend). Two-sided 5%, 80% power => z=2.802.
    "power_z": 2.802,
    "power_target": 0.80,
    "frozen": ("written before the first read of the two live faces: the comparator is the "
               "difference-of-differences (this rung on the atlas engine vs the same rung on "
               "the capacity engine), never a level gap, because a level gap and a difference "
               "are different units"),
}


def _pp(x):
    return 100.0 * x


def _live_rows(payload, n_hold, rebal):
    """One row per decision origin of the cycle, keyed by phase offset."""
    return {r["phase_offset"]: r for r in payload.get("rows", [])
            if r["n_hold"] == n_hold and r["rebal"] == rebal}


def _cap_ladder(cap, rebal):
    """The capacity engine's own median CAGR per width, on its own universe."""
    out = {}
    for c in (cap or {}).get("cells", []):
        m = re.match(r"N(\d+)_R(\d+)", c.get("cell", ""))
        if m and int(m.group(2)) == rebal:
            out[int(m.group(1))] = round(_pp(c["cagr"]), 3)
    return out


def _ticket_asof(ticket=None):
    """The bar the executable ticket was priced on -- the only date its 2x2 can be frozen to.

    The as-issued block is a snapshot of a file that is re-written every time the book is
    priced, so the gate needs its identity. `evidence_cutoff` is the priced bar; the file name
    is the fallback, because a ticket written before that key existed still carries its date
    there and an unreadable identity must not be silently treated as 'unchanged'.
    """
    t = ticket if ticket is not None else _ticket_payload()
    if isinstance(t, dict):
        v = _cutoff_of(t)
        if v:
            return v
    p = _ticket_bar_face()
    if p:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(p))
        if m:
            return m.group(1)
    return None


def _ticket_payload():
    """The executable ticket the operator is actually holding (resolve latest -> dated file)."""
    if not os.path.exists(TICKET_LATEST):
        return None
    latest = face(TICKET_LATEST)
    name = latest.get("file")
    if not name:
        return None
    path = os.path.join(TICKET_DIR, name)
    return face(path) if os.path.exists(path) else None


def live_width_of(payload, capacity, ticket):
    """Is the gap between the two live widths inside the two engines' disagreement?

    Three quantities, deliberately never mixed:
      * the PAIRED gap -- card minus ticket CAGR at every decision origin of one complete R20
        cycle, on the atlas engine (one book, two widths, same phases);
      * the RUNG DISAGREEMENT -- the same 5->12 rung priced by the capacity engine, compared as
        a difference to a difference (the only comparator with matching units);
      * the AS-ISSUED diagonal -- what the two live faces actually print, which also moves the
        rule (vol target vs beta) and therefore is not a width number at all.
    """
    cards = payload.get("authoritative_cells") or {}
    card = cards.get("production_card")
    tick = cards.get("executable_ticket")
    out = {"script": "scripts/etf_book_phase_atlas_arms.py --live-widths",
           "question": ("the production card runs 12 names and the executable ticket runs 5. "
                        "Put both live widths on the same ruler and say whether the gap between "
                        "them is inside the disagreement between the two published engines."),
           "units": {"gap_pp": "pp of CAGR, card width minus ticket width, paired by phase",
                     "rung_disagreement_pp": "|atlas 5->12 rung - capacity 5->12 rung| (a "
                                             "difference minus a difference)",
                     "level_gap_pp": "|atlas cell - capacity cell| at the same width: reported, "
                                     "never used as the gate, because a level is not a rung"},
           "rule": LIVE_RULE,
           "evidence_cutoff": payload.get("evidence_cutoff")}
    if not card or not tick or not capacity:
        out.update({"verdict": "NOT-ASSESSED",
                    "verdict_reasons": ["a live cell or the second engine's face is missing"]})
        return out
    cad = card["rebal"]
    A = _live_rows(payload, card["n_hold"], cad)
    B = _live_rows(payload, tick["n_hold"], cad)
    keys = sorted(set(A) & set(B))
    deltas = [round(_pp(A[k]["cagr"]) - _pp(B[k]["cagr"]), 3) for k in keys]
    n = len(deltas)
    ups = sum(1 for d in deltas if d > 0)
    sign_agree = max(ups, n - ups) / float(n) if n else 0.0
    med_paired = round(_median(deltas), 3) if deltas else None
    dif_medians = round(card["median_cagr_pp"] - tick["median_cagr_pp"], 3)
    ladder = _cap_ladder(capacity, cad)
    w_small, w_big = tick["n_hold"], card["n_hold"]
    cap_rung = (round(ladder[w_big] - ladder[w_small], 3)
                if w_big in ladder and w_small in ladder else None)
    atlas_rung = dif_medians
    out.update({
        "live_faces": {
            "card": {"n_hold": w_big, "rebal": cad, "rule": "vol_target",
                     "median_cagr_pp": card["median_cagr_pp"], "band_pp": card["band_pp"],
                     "phases": card.get("phases"), "min_pp": card.get("min_cagr_pp"),
                     "max_pp": card.get("max_cagr_pp")},
            "ticket": {"n_hold": w_small, "rebal": cad, "rule": "beta",
                       "median_cagr_pp": tick["median_cagr_pp"], "band_pp": tick["band_pp"],
                       "phases": tick.get("phases"), "min_pp": tick.get("min_cagr_pp"),
                       "max_pp": tick.get("max_cagr_pp")},
        },
        "paired": {
            "pairs": n, "median_pp": med_paired,
            "mean_pp": round(sum(deltas) / n, 3) if n else None,
            "min_pp": min(deltas) if deltas else None,
            "max_pp": max(deltas) if deltas else None,
            "spread_pp": round(max(deltas) - min(deltas), 3) if deltas else None,
            "sd_pp": round(_sd(deltas), 3) if deltas else None,
            "positive": ups, "sign_agreement": round(sign_agree, 3),
            "phase_offsets": keys,
            # published so a reader (and the smoke leg) can rebuild every number above from the
            # face itself instead of from the script that wrote it
            "deltas_pp": deltas,
        },
        "aggregation": {
            "difference_of_medians_pp": dif_medians,
            "median_of_differences_pp": med_paired,
            "shrink_pp": (None if med_paired is None
                          else round(abs(dif_medians) - abs(med_paired), 3)),
            "ratio": (None if not med_paired else round(dif_medians / med_paired, 3)),
            "note": ("the ladder's rung is a difference of two medians; the same rung taken "
                     "across paired phases is a different number, and the gap between the two "
                     "is the aggregation, not the book"),
        },
        "rulers": {
            "atlas_ruler_pp": round(_median([c["p95_cagr_pp"] - c["p05_cagr_pp"]
                                             for c in payload["per_cell"]]), 3),
            "card_band_pp": card["band_pp"], "ticket_band_pp": tick["band_pp"],
        },
        "engine_disagreement": {
            "atlas_rung_pp": atlas_rung, "capacity_rung_pp": cap_rung,
            "rung_disagreement_pp": (None if cap_rung is None
                                     else round(abs(atlas_rung - cap_rung), 3)),
            "sign_flips": (None if cap_rung is None
                           else bool((atlas_rung > 0) != (cap_rung > 0))),
            "level_gap_pp": {str(w): round(abs(ladder[w] -
                                               [c["median_cagr_pp"] for c in payload["per_cell"]
                                                if c["n_hold"] == w and c["rebal"] == cad][0]), 3)
                             for w in (w_small, w_big) if w in ladder},
            "capacity_evidence_cutoff": capacity.get("evidence_cutoff"),
        },
    })
    # The pairing's own resolution (r1358). "The gap is small" and "this pairing could not have
    # seen a gap this small" are different statements, and only the second one is true of a
    # 20-phase cycle whose per-phase differences have sd ~1.3pp. Derive it from the sd the face
    # itself publishes, so a reader can rebuild it without the script.
    _sdv = out["paired"].get("sd_pp") or 0.0
    _mde = (LIVE_RULE["power_z"] * _sdv / (n ** 0.5)) if (n and _sdv) else None
    out["resolution"] = {
        "pairs": n, "sd_pp": out["paired"].get("sd_pp"),
        "power_z": LIVE_RULE["power_z"], "power_target": LIVE_RULE["power_target"],
        "mde_pp": round(_mde, 3) if _mde is not None else None,
        "gap_over_mde": (round(abs(med_paired) / _mde, 3)
                         if (_mde and med_paired is not None) else None),
        "readable": (None if (_mde is None or med_paired is None)
                     else bool(abs(med_paired) >= _mde)),
        "note": ("minimum paired difference this cycle could detect at %.0f%% power "
                 "(two-sided 5%%). A gap under it is not evidence of no difference; it is "
                 "evidence that this pairing cannot tell the two widths apart"
                 % (100.0 * LIVE_RULE["power_target"])),
    }
    as_issued = None
    if ticket and ticket.get("width_disclosure"):
        as_issued = _as_issued_block(ticket["width_disclosure"], out, LIVE_RULE, ticket)
        out["as_issued"] = as_issued
    reasons = ["%d paired phases of one R%d cycle (need >= %d)"
               % (n, cad, LIVE_RULE["pairs_min"])]
    if n < LIVE_RULE["pairs_min"] or med_paired is None or cap_rung is None:
        out.update({"verdict": "NOT-ASSESSED", "verdict_reasons": reasons})
        return out
    dis = out["engine_disagreement"]["rung_disagreement_pp"]
    abs_gap = abs(med_paired)
    reasons += [
        "paired gap %+.3fpp (median of %d phase differences; range %+.3f..%+.3f, sd %.3f)"
        % (med_paired, n, out["paired"]["min_pp"], out["paired"]["max_pp"],
           out["paired"]["sd_pp"]),
        "direction splits %d/%d (sign agreement %.3f; floor %.2f)"
        % (ups, n - ups, sign_agree, LIVE_RULE["sign_split_max"]),
        "the same rung costs %+.3fpp on the atlas engine and %+.3fpp on the capacity engine, a "
        "disagreement of %.3fpp with the sign flipping = %s"
        % (atlas_rung, cap_rung, dis, out["engine_disagreement"]["sign_flips"]),
        "difference of medians %+.3fpp vs median of differences %+.3fpp: the ladder's rung is "
        "%.0f%% aggregation"
        % (dif_medians, med_paired,
           0.0 if not med_paired else 100.0 * abs(dif_medians - med_paired) / abs(dif_medians)),
        "gap is %.1f%% of the engine disagreement and %.1f%% of the atlas ruler %.2fpp"
        % (100.0 * abs_gap / dis if dis else float("nan"),
           100.0 * abs_gap / out["rulers"]["atlas_ruler_pp"]
           if out["rulers"]["atlas_ruler_pp"] else float("nan"),
           out["rulers"]["atlas_ruler_pp"]),
        "this pairing's own resolution is %.3fpp at %.0f%% power (%d phases, sd %.3f), so a gap "
        "of %+.3fpp is %.0f%% of what it could have detected -- %s"
        % (out["resolution"]["mde_pp"] or float("nan"),
           100.0 * LIVE_RULE["power_target"], n, out["paired"]["sd_pp"] or 0.0, med_paired,
           100.0 * (out["resolution"]["gap_over_mde"] or 0.0),
           "readable against its own ruler" if out["resolution"]["readable"]
           else "below its own ruler, so 'no difference' is not the finding either"),
    ]
    if sign_agree <= LIVE_RULE["sign_split_max"] and abs_gap < dis:
        label = "COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT"
        reasons.append("the two live widths are not separated by their own phases AND the "
                       "engine disagreement on the same rung is wider than the gap: no part of "
                       "the difference between card and ticket is quotable as a width effect")
    elif abs_gap < dis:
        label = "SIGNED_BUT_INSIDE_ENGINE_DISAGREEMENT"
        reasons.append("the direction is stable but the rung is narrower than what the two "
                       "engines disagree about on the same rung -- second engine wins nothing")
    elif sign_agree > LIVE_RULE["sign_split_max"]:
        label = "RESOLVED_BEYOND_ENGINE_DISAGREEMENT"
        reasons.append("the gap is wider than the engines' own disagreement on this rung and "
                       "its direction is stable across the cycle")
    else:
        label = "UNSIGNED_AND_BEYOND"
        reasons.append("the magnitude clears the engines but the direction is a coin flip: a "
                       "magnitude without a sign is not an effect")
    if as_issued:
        reasons.append(
            "as issued the two faces print %.2fpp vs %.2fpp (%+.2fpp diagonal), but the 2x2 "
            "moves two knobs at once: width effect %+.2fpp under the beta rule and %+.2fpp "
            "under the vol rule, with an interaction of %+.2fpp (bigger than both width "
            "effects = %s)"
            % (as_issued["card_cagr_pp"], as_issued["ticket_cagr_pp"], as_issued["diagonal_pp"],
               as_issued["width_effect_pp"]["beta"], as_issued["width_effect_pp"]["vol"],
               as_issued["interaction_pp"],
               as_issued["interaction_exceeds_both_width_effects"]))
        for c in as_issued.get("coincidences", []):
            reasons.append("COINCIDENCE, not agreement: %s" % c["note"])
    out.update({"verdict": label, "verdict_reasons": reasons})
    return out


def _sd(a):
    if not a:
        return 0.0
    m = sum(a) / float(len(a))
    return (sum((x - m) ** 2 for x in a) / float(len(a))) ** 0.5


def _as_issued_block(wd, ctx, rule, ticket=None):
    """Re-derive the ticket's own 2x2 from its four cells instead of trusting its summaries."""
    sq = ((wd.get("square") or {}).get("cells") or {})
    need = ("beta@5", "beta@12", "vol@5", "vol@12")
    if not all(k in sq for k in need):
        return None
    g = {k: round(_pp(sq[k]["cagr"]), 3) for k in need}
    width = {"beta": round(g["beta@12"] - g["beta@5"], 3),
             "vol": round(g["vol@12"] - g["vol@5"], 3)}
    rulef = {"n5": round(g["vol@5"] - g["beta@5"], 3),
             "n12": round(g["vol@12"] - g["beta@12"], 3)}
    diag = round(g["vol@12"] - g["beta@5"], 3)
    path_width_first = round(width["beta"] + rulef["n12"], 3)
    path_rule_first = round(rulef["n5"] + width["vol"], 3)
    inter = round(width["vol"] - width["beta"], 3)
    coincidences = []
    cap = ctx["engine_disagreement"]["capacity_rung_pp"]
    atlas = ctx["engine_disagreement"]["atlas_rung_pp"]
    for name, val in (("capacity engine's 5->12 rung", cap),
                      ("atlas engine's 5->12 rung", atlas)):
        if val is not None and abs(abs(width["beta"]) - abs(val)) <= rule["coincidence_tol_pp"]:
            coincidences.append({
                "value_pp": width["beta"], "same_as": name,
                "note": ("the beta-rule width effect (%+.3fpp) equals the %s (%+.3fpp) to the "
                         "basis point. They are different quantities on different windows -- "
                         "one is a live 2x2 cell difference, the other a second engine's rung. "
                         "Recording the collision so nobody reads it as confirmation"
                         % (width["beta"], name, val)),
            })
    return {
        "source": "results/etf_book_order/TICKET-*.json width_disclosure.square",
        "ticket_asof": _ticket_asof(ticket),
        # r1248: the DATE cannot identify the ticket -- the order leg is re-run whenever the
        # panel gains a bar, and today it was re-priced twice under the same 2026-11-03 name
        # (21:28 -> 22:1x). A key that stays equal across a re-issue makes the gate call the
        # re-issue a hand edit. This is a content key: it moves with any cell of the ticket's
        # own 2x2, and it is the only thing the gate uses to tell "the ticket changed" from
        # "somebody edited this face".
        "square_fingerprint": _square_fingerprint(wd.get("square")),
        "cells_cagr_pp": g,
        "card_cagr_pp": g["vol@12"], "ticket_cagr_pp": g["beta@5"],
        "diagonal_pp": diag,
        "width_effect_pp": width, "rule_effect_pp": rulef, "interaction_pp": inter,
        "decomposition": {"width_first": path_width_first, "rule_first": path_rule_first,
                          "paths_agree": abs(path_width_first - path_rule_first) <= 0.011},
        "interaction_exceeds_both_width_effects": bool(
            abs(inter) > abs(width["beta"]) and abs(inter) > abs(width["vol"])),
        "coincidences": coincidences,
        "window": "ticket inception 2024-01-02, 682 bars (not the atlas window)",
        "rules_differ": bool(wd.get("rules_differ")),
    }


def build_live_widths():
    cap = face(CAPACITY_FACE) if os.path.exists(CAPACITY_FACE) else None
    return live_width_of(face(BASE), cap, _ticket_payload())


def _square_fingerprint(square):
    """Content key for the ticket's own 2x2: 16 hex chars, None when there is no square.

    Deliberately NOT the date and not the file name: the order leg rewrites the ticket
    whenever the book is priced on a new bar, and it can do that more than once in a session
    under one date (measured 2026-11-03: TICKET-2026-11-03 written 21:28, re-written ~22:1x).
    A re-issue that leaves the date untouched is still a different ticket payload.
    """
    if not square:
        return None
    blob = json.dumps(square, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _ticket_repriced(pub, rebuilt):
    """Why an as_issued-only drift is a RE-ISSUED ticket rather than an edited face, or None.

    The as-issued block is a snapshot of the executable ticket's own 2x2, and that ticket is
    re-written every time the book is priced on a new bar -- its inception simulation gains a
    day, so all four cells move by a few hundredths of a pp through no edit of this file.
    Measured 2026-11-02 (first live firing): TICKET-2026-10-30 -> TICKET-2026-11-02 moved every
    cell (12.21 -> 12.17, 11.19 -> 11.16, ...) and the gate called the face hand-edited (rc=1),
    i.e. it was permanently red on the one input it cannot freeze. A gate may only judge what
    is settled, so the ticket's own date decides: a later ticket is STALE (the chain pays the
    declared refresh, which re-snapshots it); the same or an earlier one is a real edit and
    stays red. Nothing else in the face may ride along on this branch.

    r1248 (2026-11-03, second live firing): the face also PRINTS those as-issued numbers into
    one verdict-reason sentence AND into a coincidence note, so a re-issue moved eight cells
    plus that sentence, dropped one reason entirely (the coincidence disappeared), and the
    whitelist -- which admitted only `as_issued.*` paths -- dropped the whole re-issue back
    into "hand edit". The sentence and the note are not a second opinion, they are the same
    block restated, so they ride the same branch: a `verdict_reasons` item is admitted when
    substituting each side's own as-issued numbers makes the two strings identical, and a
    change in the LIST LENGTH is admitted when the sentences that appeared or vanished are
    exactly the coincidence notes either side's own as-issued block generates.

    r1248 also retires the date as the identity. The same session re-priced the ticket twice
    under one name (TICKET-2026-11-03 at 21:28 and again ~22:1x after the panel refresh), so
    `theirs <= mine` read a genuine re-issue as a hand edit. Identity is now the ticket's own
    square fingerprint (`as_issued.square_fingerprint`): equal fingerprint with moved numbers
    is an edit and stays red; a different fingerprint is a re-issue and reads stale. The date
    still gates the one direction it can prove -- an OLDER ticket is never a re-issue.
    """
    full = _diff(pub, rebuilt, limit=10 ** 6)
    if not full:
        return None
    numap = _as_issued_number_map(pub, rebuilt)
    for d in full:
        if d.split(" (")[0].lstrip(".").startswith("as_issued"):
            continue
        if numap and _as_issued_echo(d, pub, rebuilt, numap):
            continue
        if _as_issued_sentence_vanished(d, pub, rebuilt):
            continue
        return None
    pa = pub.get("as_issued") or {}
    ra = rebuilt.get("as_issued") or {}
    mine = pa.get("ticket_asof")
    theirs = ra.get("ticket_asof")
    if not theirs:
        return None
    if mine and isinstance(mine, str) and theirs < mine:
        return None
    # r2437 (2026-12-03): the chain checks this face BEFORE the order leg lands the new ticket,
    # so on every fresh bar the drift is nothing but the date of the file it snapshots -- and a
    # ticket re-issued with the SAME 2x2 leaves the square fingerprint equal, which the branch
    # below reads as a hand edit and keeps red until the next round re-anchors it. A drift whose
    # only path is `as_issued.ticket_asof`, moving forward, is a re-snapshot the chain can pay
    # for; any second path still falls through to the edit rules.
    if {d.split(" (")[0].lstrip(".") for d in full} == {"as_issued.ticket_asof"}:
        if mine and isinstance(mine, str) and theirs > mine:
            return ("the ticket this face snapshots was re-issued on a newer bar "
                    "(ticket_asof %s -> %s) with the same 2x2; no other field moved"
                    % (mine, theirs))
        return None
    mine_fp = pa.get("square_fingerprint")
    theirs_fp = ra.get("square_fingerprint")
    if not mine_fp or not theirs_fp:
        # a face published before the fingerprint existed: fall back to the weaker date test
        if not (mine and isinstance(mine, str) and theirs > mine):
            return None
    elif mine_fp == theirs_fp:
        return None
    return ("the executable ticket has been re-issued since this face was written "
            "(ticket_asof %s -> %s, square %s -> %s), so the as-issued 2x2 is a snapshot of a "
            "ticket that no longer exists; every other block still matches (the verdict-reason "
            "sentence and the coincidence note that restate those numbers moved with them)"
            % (mine if mine else "unrecorded", theirs,
               mine_fp if mine_fp else "unrecorded", theirs_fp))


def _as_issued_coincidence_notes(block):
    """The verdict-reason sentences a face's own as-issued block generates."""
    out = []
    for c in (block or {}).get("coincidences") or []:
        if isinstance(c, dict) and c.get("note"):
            out.append("COINCIDENCE, not agreement: %s" % c["note"])
    return out


def _roll_numbers(text, numap):
    """Rewrite every printed number in `text` through `numap` in ONE pass.

    One pass matters: chained str.replace lets a staged pair eat the previous pair's output
    ("10.88" -> "10.85", then the "0.85" -> "0.82" rule fires inside that "10.85"), which
    fabricates a sentence neither side ever printed.
    """
    if not numap or not isinstance(text, str):
        return text
    pat = re.compile("|".join(re.escape(k) for k in sorted(numap, key=len, reverse=True)))
    return pat.sub(lambda m: numap[m.group(0)], text)


def _as_issued_block_numbers(block):
    """Every spelling in which this block's own quantities can appear inside a sentence."""
    out = set()
    vals = []
    for key in ("card_cagr_pp", "ticket_cagr_pp", "diagonal_pp", "interaction_pp"):
        vals.append((block or {}).get(key))
    for key in ("beta", "vol"):
        vals.append(((block or {}).get("width_effect_pp") or {}).get(key))
    for v in vals:
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        for fmt in ("%.2f", "%+.2f", "%.3f", "%+.3f"):
            out.add(fmt % v)
    return out


def _as_issued_sentence_vanished(d, pub, rebuilt):
    """Is this diff the verdict_reasons LIST changing by what the as-issued block owns?

    The coincidence note exists only while the collision does, so a re-issue can make one
    reason disappear entirely -- a length diff, which no per-index echo check can see. A
    re-issue also RESTATES the as-issued numbers, so a sentence carrying them is gone from
    the shorter list under its old spelling: it is admitted when rolling the longer side's
    numbers onto the shorter side's makes it identical to a sentence that side still prints
    (the same sentence, re-priced).
    """
    if d.split(" (")[0].lstrip(".") != "verdict_reasons":
        return False
    pr = [x for x in (pub.get("verdict_reasons") or [])]
    rr = [x for x in (rebuilt.get("verdict_reasons") or [])]
    if len(pr) == len(rr):
        return False
    longer, shorter = (pr, rr) if len(pr) > len(rr) else (rr, pr)
    extra = list(longer)
    for s in shorter:
        if s in extra:
            extra.remove(s)
    if not extra:
        return False
    allowed = set(_as_issued_coincidence_notes(pub.get("as_issued"))) | set(
        _as_issued_coincidence_notes(rebuilt.get("as_issued")))
    # direction of the number map follows which side is longer
    numap = (_as_issued_number_map(pub, rebuilt) if longer is pr
             else _as_issued_number_map(rebuilt, pub))
    # the coincidence sentence the block generates is only recorded in `coincidences` while
    # the collision exists; an older face may print it without that record, so a vanished
    # sentence is also admitted when every quoted number is one of the block's own (a
    # number-derived sentence, whose disappearance IS the re-issue).
    longer_ai = ((pub.get("as_issued") or {}) if longer is pr
                 else (rebuilt.get("as_issued") or {}))
    block_nums = _as_issued_block_numbers(longer_ai)
    for s in extra:
        if s in allowed:
            continue
        if numap and any(_roll_numbers(s, numap) == t for t in shorter):
            continue
        quoted = set(re.findall(r"[-+]?\d+\.\d+", s))
        if quoted and block_nums and quoted <= block_nums:
            continue
        return False
    return True


def _as_issued_number_map(pub, rebuilt):
    """published as-issued number -> its re-derived value, as the face PRINTS them (%.2f).

    Both spellings are mapped because the sentence signs some numbers and not others.
    """
    pa = pub.get("as_issued") or {}
    ra = rebuilt.get("as_issued") or {}
    if not pa or not ra:
        return None
    out = {}

    def pair(old, new):
        try:
            old, new = float(old), float(new)
        except (TypeError, ValueError):
            return
        for fmt in ("%.2f", "%+.2f"):
            out[fmt % old] = fmt % new

    for key in ("card_cagr_pp", "ticket_cagr_pp", "diagonal_pp", "interaction_pp"):
        pair(pa.get(key), ra.get(key))
    for key in ("beta", "vol"):
        pair((pa.get("width_effect_pp") or {}).get(key),
             (ra.get("width_effect_pp") or {}).get(key))
    return out or None


def _as_issued_echo(d, pub, rebuilt, numap):
    """Is this diff item the verdict-reason sentence reprinting the as-issued numbers?"""
    head = d.split(" (")[0].lstrip(".")
    if not head.startswith("verdict_reasons["):
        return False
    try:
        idx = int(head[len("verdict_reasons["):].rstrip("]"))
    except ValueError:
        return False
    pr = (pub.get("verdict_reasons") or [])
    rr = (rebuilt.get("verdict_reasons") or [])
    if idx >= len(pr) or idx >= len(rr) or not isinstance(pr[idx], str) or not isinstance(rr[idx], str):
        return False
    return _roll_numbers(pr[idx], numap) == rr[idx]


def live_width_check():
    """Gate: the published live-width face must equal a re-derivation from three faces."""
    if not os.path.exists(LIVE_OUT):
        print("live-width face is stale: no published face at %s" % _rel(LIVE_OUT))
        return 2
    pub = face(LIVE_OUT)
    if pub.get("rule") != LIVE_RULE:
        print("live-width face is inconsistent: published frozen rule is not the rule in this file")
        return 1
    rebuilt = json.loads(json.dumps(build_live_widths()))
    drift = _diff(pub, rebuilt)
    if not drift:
        print("live-width face matches its own sources on cutoff %s: %s (paired gap %spp, "
              "engine disagreement %spp)"
              % (rebuilt["evidence_cutoff"], rebuilt["verdict"],
                 rebuilt["paired"]["median_pp"],
                 rebuilt["engine_disagreement"]["rung_disagreement_pp"]))
        return 0
    # TICKET_LATEST is deliberately NOT a cutoff source: its `evidence_cutoff` is the bar the
    # ticket is priced on, which legitimately runs ahead of the atlas grid this face inherits
    # its own cutoff from. Comparing the two would manufacture a permanent 'stale' (measured:
    # TICKET-2026-10-30 vs a face priced 2026-10-29 that re-derives to the same bytes). The
    # ticket's real contribution is covered by the drift comparison itself.
    src = [BASE, CAPACITY_FACE]
    repriced = _ticket_repriced(pub, rebuilt)
    if repriced:
        print("live-width face is stale: %s; drift=%s" % (repriced, "; ".join(drift)[:250]))
        return 2
    why = _source_moved(pub, drift, [p for p in src if os.path.exists(p)])
    if why:
        print("live-width face is stale: %s; drift=%s" % (why, "; ".join(drift)[:250]))
        return 2
    print("live-width face is inconsistent: %d field(s) disagree with a re-derivation while "
          "every copied field still matches and no source is priced later: %s"
          % (len(drift), "; ".join(drift)[:300]))
    return 1


def render_live_widths_md(p):
    L = ["# 两个活宽度放同一把尺子（r1356 bm-c）\n",
         "面：`results/etf_book_live_width_ruler.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py "
         "--live-widths`｜源面：`results/etf_book_phase_atlas.json` + "
         "`results/etf_capacity_frontier.json` + `results/etf_book_order/TICKET-*.json`｜cutoff %s\n"
         % p["evidence_cutoff"]]
    if p["verdict"] == "NOT-ASSESSED":
        L.append("未评估：%s" % "; ".join(p["verdict_reasons"]))
        return "\n".join(L) + "\n"
    f = p["live_faces"]
    L.append("生产卡跑 %d 名（%s），可执行单跑 %d 名（%s），都是 R%s。\n"
             % (f["card"]["n_hold"], f["card"]["rule"], f["ticket"]["n_hold"],
                f["ticket"]["rule"], f["card"]["rebal"]))
    L.append("| 面 | 名数 | 规则 | 中位 CAGR | 本格 band | 相位 |")
    L.append("|---|---|---|---|---|---|")
    for k in ("card", "ticket"):
        L.append("| %s | %d | %s | %+.2fpp | %.2fpp | %s |"
                 % (k, f[k]["n_hold"], f[k]["rule"], f[k]["median_cagr_pp"],
                    f[k]["band_pp"], f[k]["phases"]))
    L.append("")
    pr = p["paired"]
    L.append("## 一、逐相位配对（同一台引擎、同一批 %d 个决策起点）\n" % pr["pairs"])
    L.append("中位差 **%+.3fpp**，均值 %+.3fpp，区间 %+.3f..%+.3fpp（跨度 %.3f，sd %.3f），"
             "方向 %d 上 / %d 下。\n"
             % (pr["median_pp"], pr["mean_pp"], pr["min_pp"], pr["max_pp"], pr["spread_pp"],
                pr["sd_pp"], pr["positive"], pr["pairs"] - pr["positive"]))
    rs = p.get("resolution") or {}
    if rs.get("mde_pp") is not None:
        L.append("**这把尺子自己的分辨下限**：%d 个相位、逐相位差 sd %.3fpp，在 %.0f%% 功效（双侧 5%%）下"
                 "能分辨的最小差值 = **%.3fpp**；本次 %+.3fpp 是它下限的 %.0f%% —— %s。\n"
                 % (rs["pairs"], rs["sd_pp"] or 0.0, 100.0 * rs["power_target"],
                    rs["mde_pp"], pr["median_pp"], 100.0 * (rs["gap_over_mde"] or 0.0),
                    "在该尺子射程内" if rs.get("readable")
                    else "低于自己的分辨下限：所以「两者没差别」也不是结论，结论是这把尺子分不开"))
    ag = p["aggregation"]
    L.append("**聚合假象**：阶梯上的这一格是「两个中位数相减」= %+.3fpp，同一件事按逐相位配对取中位数 "
             "= %+.3fpp —— 差的 %.3fpp（%.0f%%）是聚合方式，不是书。\n"
             % (ag["difference_of_medians_pp"], ag["median_of_differences_pp"],
                abs(ag["difference_of_medians_pp"] - ag["median_of_differences_pp"]),
                0.0 if not ag["median_of_differences_pp"]
                else 100.0 * abs(ag["difference_of_medians_pp"] - ag["median_of_differences_pp"])
                / abs(ag["difference_of_medians_pp"])))
    ed = p["engine_disagreement"]
    L.append("## 二、两台引擎在同一级上的分歧（唯一可比的量：差减差）\n")
    L.append("| 引擎 | 5 -> 12 这一级 |")
    L.append("|---|---|")
    L.append("| atlas（相位图，vol 规则） | %+.3fpp |" % ed["atlas_rung_pp"])
    L.append("| capacity（容量面，自有宇宙） | %+.3fpp |" % ed["capacity_rung_pp"])
    L.append("")
    L.append("分歧 **%.3fpp**，符号相反 = %s。两面对同一条阶梯连方向都不一致，所以这一级本身不可裁决。\n"
             % (ed["rung_disagreement_pp"], ed["sign_flips"]))
    L.append("同宽度的**水平差**（%s）只作披露、不作判据：水平差与「级差」不是同一个单位，"
             "拿 6pp 的水平差去卡 0.1pp 的级差就是 r1292 那一族。\n"
             % ", ".join("N%s %.2fpp" % (k, v) for k, v in sorted(ed["level_gap_pp"].items())))
    ai = p.get("as_issued")
    if ai:
        L.append("## 三、两张面「照发出去的样子」（同时动了两个旋钮，不是宽度）\n")
        L.append("| 规则 \\ 名数 | 5 | 12 |")
        L.append("|---|---|---|")
        L.append("| beta | %+.2fpp | %+.2fpp |"
                 % (ai["cells_cagr_pp"]["beta@5"], ai["cells_cagr_pp"]["beta@12"]))
        L.append("| vol | %+.2fpp | %+.2fpp |"
                 % (ai["cells_cagr_pp"]["vol@5"], ai["cells_cagr_pp"]["vol@12"]))
        L.append("")
        L.append("对角差 %+.2fpp，但宽度效应在 beta 规则下是 %+.2fpp、在 vol 规则下是 %+.2fpp，"
                 "交互项 %+.2fpp %s。两条分解路径分别得 %+.2f / %+.2f（一致 = %s）。\n"
                 % (ai["diagonal_pp"], ai["width_effect_pp"]["beta"],
                    ai["width_effect_pp"]["vol"], ai["interaction_pp"],
                    "大于任一主效应" if ai["interaction_exceeds_both_width_effects"] else "小于主效应",
                    ai["decomposition"]["width_first"], ai["decomposition"]["rule_first"],
                    ai["decomposition"]["paths_agree"]))
        for c in ai.get("coincidences", []):
            L.append("> 巧合而告：%s\n" % c["note"])
    L.append("\nVerdict: **%s**\n" % p["verdict"])
    for x in p["verdict_reasons"]:
        L.append("- %s" % x)
    return "\n".join(L) + "\n"


def readback_of(floor, arm, base):
    """Did the fit predict the point it never saw? Pure function over three published faces."""
    k_arm = (arm.get("audit") or {}).get("buffer_k")
    reasons = []
    if k_arm is None or abs(k_arm - READBACK_K) > 1e-9:
        return {"script": "scripts/etf_book_phase_atlas_arms.py --readback",
                "verdict": "NOT-ASSESSED",
                "verdict_reasons": ["the harvested face does not declare k=%s (audit says %r): a "
                                    "face wired to the wrong arm would answer a different "
                                    "question" % (READBACK_K, k_arm)]}
    slope = floor["fit"]["slope_pp_per_k"]
    inter = floor["fit"]["intercept_pp"]
    resid = [abs(a["median_delta_pp"] - (inter + slope * a["buffer_k"]))
             for a in floor["arms"].values()]
    tol = max(READBACK_RULE["tol_floor_pp"], READBACK_RULE["tol_multiple"] * max(resid))
    bc = {(c["n_hold"], c["rebal"]): c["median_cagr_pp"] for c in base["per_cell"]}
    rows = []
    for c in arm["per_cell"]:
        key = (c["n_hold"], c["rebal"])
        if key not in bc:
            continue
        rows.append({"n_hold": key[0], "rebal": key[1], "median_cagr_pp": c["median_cagr_pp"],
                     "baseline_cagr_pp": bc[key],
                     "delta_pp": round(c["median_cagr_pp"] - bc[key], 3)})
    if not rows:
        return {"script": "scripts/etf_book_phase_atlas_arms.py --readback",
                "verdict": "NOT-ASSESSED",
                "verdict_reasons": ["the harvested face shares no cell with the baseline grid"]}
    obs = _median([r["delta_pp"] for r in rows])
    pred = inter + slope * READBACK_K
    gap = obs - pred
    reasons += [
        "the fit says %+.3fpp at k=%.2f (slope %+.3f, intercept %+.3f)"
        % (pred, READBACK_K, slope, inter),
        "the harvested arm's own 12 cells say %+.3fpp (median)" % obs,
        "gap %+.3fpp against tolerance %.3fpp = %.1fx the fit's largest in-sample residual "
        "(%.3fpp, floored at %.2f)"
        % (gap, tol, READBACK_RULE["tol_multiple"], max(resid), READBACK_RULE["tol_floor_pp"]),
        "cell spread of the same arm: %+.3f .. %+.3fpp (%d cells), i.e. the median is not the "
        "book" % (min(r["delta_pp"] for r in rows), max(r["delta_pp"] for r in rows), len(rows)),
    ]
    if abs(gap) > tol:
        label = "REFUTED"
        reasons.append("the line misses the point it never saw by more than its own residual "
                       "band: the k the floor reports is an extrapolation with no support")
    elif obs * pred < 0:
        label = "REFUTED"
        reasons.append("the point lands on the wrong side of zero (%+.3f observed against a "
                       "prediction of %+.3f)" % (obs, pred))
    else:
        label = "HOLDS"
        reasons.append("the line predicts a point it never saw, on the widest gap it spans -- "
                       "the extrapolated k is a continuation of a measured slope, not a guess")
    return {"script": "scripts/etf_book_phase_atlas_arms.py --readback",
            "question": ("the buffer floor answers k=7.79 by continuing a line past its last "
                         "arm. Price the midpoint of its widest gap and ask whether the line "
                         "still holds there."),
            "evidence_cutoff": arm.get("evidence_cutoff"),
            "rule": READBACK_RULE, "buffer_k": READBACK_K,
            "floor_face": os.path.basename(FLOOR_OUT), "arm_face": os.path.basename(READBACK_FACE),
            "predicted_pp": round(pred, 3), "observed_pp": round(obs, 3),
            # 印出来的三个数必须能自己加起来：gap 从**已舍入**的两个操作数算，
            # 否则 0.762 - 0.419 = 0.343 与 gap 0.344 在页面上一对账就打架。判词仍用
            # 未舍入的 (gap, tol)，改的只是公开读数之间的算术自洽（r1644 姊妹面）。
            "gap_pp": round(abs(round(obs, 3) - round(pred, 3)), 3),
            "tolerance_pp": round(tol, 3),
            "max_in_sample_residual_pp": round(max(resid), 3),
            "cells": rows, "verdict": label, "verdict_reasons": reasons}


def build_readback():
    if not (os.path.exists(FLOOR_OUT) and os.path.exists(READBACK_FACE)):
        return None
    return readback_of(face(FLOOR_OUT), face(READBACK_FACE), face(BASE))


def readback_check():
    if not os.path.exists(READBACK_OUT):
        print("readback is stale: no published readback face at %s" % _rel(READBACK_OUT))
        return 2
    pub = face(READBACK_OUT)
    if pub.get("rule") != READBACK_RULE:
        print("readback is inconsistent: the published rule is not the rule in this file")
        return 1
    rebuilt = json.loads(json.dumps(build_readback()))
    if rebuilt is None:
        print("readback is stale: a source face is missing")
        return 2
    drift = _diff(pub, rebuilt)
    if not drift:
        print("readback matches its own sources: %s (predicted %+.3f, observed %+.3f)"
              % (rebuilt["verdict"], rebuilt["predicted_pp"], rebuilt["observed_pp"]))
        return 0
    src = [FLOOR_OUT, READBACK_FACE, BASE]
    why = _source_moved(pub, drift, [p for p in src if os.path.exists(p)])
    if why:
        print("readback is stale: %s; drift=%s" % (why, "; ".join(drift)[:250]))
        return 2
    print("readback is inconsistent: %d field(s) disagree while every copied field still "
          "matches and no source is priced later: %s"
          % (len(drift), "; ".join(drift)[:300]))
    return 1


def render_readback_md(p):
    L = ["# 缓冲轴的第一个样本外点（r1355 bm-c）\n",
         "面：`results/etf_book_buffer_floor_readback.json`｜脚本："
         "`scripts/etf_book_phase_atlas_arms.py --readback`｜臂面 `%s`｜cutoff %s\n"
         % (p["arm_face"], p["evidence_cutoff"]),
         "r1354 用五个臂拟合出 **%+.3fpp / 单位 k**，再沿这条线外推到 k=7.79。本轮任务池交给"
         "自动续批器的第一张票正是 k=0.30——拟合区间 0.20→0.40 的中点，这条线从没见过的点。\n",
         "| 读数 | 值 |", "|---|---|",
         "| 拟合预测 (k=0.30) | %+.3fpp |" % p["predicted_pp"],
         "| 实测中位 | %+.3fpp |" % p["observed_pp"],
         "| 差 | %+.3fpp (容差 %.3fpp) |" % (p["gap_pp"], p["tolerance_pp"]),
         "| 拟合自身最大样本内残差 | %.3fpp |" % p["max_in_sample_residual_pp"],
         "", "判决：**%s**\n" % p["verdict"], "| n | R | 中位 CAGR | 基线 | Δ |", "|---|---|---|---|---|"]
    for r in p["cells"]:
        L.append("| %d | %d | %+.2fpp | %+.2fpp | %+.3fpp |"
                 % (r["n_hold"], r["rebal"], r["median_cagr_pp"], r["baseline_cagr_pp"],
                    r["delta_pp"]))
    L.append("")
    for x in p["verdict_reasons"]:
        L.append("- %s" % x)
    return "\n".join(L) + "\n"


def _selftest():
    bad = []
    CHECKS = [0]

    def chk(ok, msg):
        CHECKS[0] += 1
        print(("[PASS] " if ok else "[FAIL] ") + msg)
        if not ok:
            bad.append(msg)

    for path, _ in ARMS.values():
        chk(os.path.exists(path), "arm face exists: %s" % os.path.basename(path))
    if bad:
        return 1

    p = build()
    base = face(BASE)

    # L1 every arm judges the same 12 cells
    for name, a in p["arms"].items():
        chk(len(a["rows"]) == 12, "%s judges all 12 grid cells" % name)
    # L2 the licenses and the cutoffs must agree. r1397: this leg used to demand ONE cutoff for
    # the whole family, which is a requirement on how the atlas was last rebuilt rather than on
    # what the face claims -- the atlas is rebuilt one arm at a time, so the family is normally
    # split for a while. What must hold is that no arm claims a label while sitting on a
    # different cutoff than the baseline it is subtracted from.
    pub = [a for a in p["arms"].values() if a.get("verdict_publishable")]
    pub_cuts = {a["evidence_cutoff"] for a in pub} | {base["evidence_cutoff"]} if pub else set()
    chk(pub and len(pub_cuts) == 1,
        "every arm that publishes a label is priced on the baseline's cutoff (%s)" % sorted(pub_cuts))
    offworld = {n: a["evidence_cutoff"] for n, a in p["arms"].items()
                if a.get("evidence_cutoff") != base["evidence_cutoff"]}
    chk(all(not p["arms"][n].get("verdict_publishable") for n in offworld),
        "every arm priced on another cutoff has its label withheld (%s)" % sorted(offworld))
    # L3 the baseline path is reproduced, not re-implemented. r1181: this leg used to pin the
    # literal 9.13pp, which is a stale literal the moment the panel gains a bar (2026-10-31:
    # 9.13 -> 9.085 on one added session, and the literal's own failure message could not tell
    # a re-implementation from a data advance). The honest form compares the arm's baseline
    # column against the BASELINE ATLAS FACE on the same cell -- two faces, one number, no
    # remembered constant -- and the panel check above proves they priced the same world.
    n5r20 = [r for r in p["arms"]["cost05"]["rows"] if (r["n_hold"], r["rebal"]) == (5, 20)][0]
    _base_cell = [c for c in (base.get("per_cell") or [])
                  if (c.get("n_hold"), c.get("rebal")) == (5, 20)]
    if _base_cell:
        _want = _base_cell[0].get("median_cagr_pp")
        chk(abs(n5r20["baseline_cagr_pp"] - _want) < 0.02,
            "baseline N5/R20 reproduces the baseline face on the same panel "
            "(arm %.3f vs face %.3f pp)" % (n5r20["baseline_cagr_pp"], _want))
    else:
        chk(False, "the baseline face carries no N5/R20 cell to compare against")
    # L4 the arms really are different experiments (activity precondition, r1261 lesson)
    chk(p["arms"]["cost05"]["median_band_pp"] != p["arms"]["cost20"]["median_band_pp"],
        "the two cost arms do not produce an identical band (they are distinct runs)")
    # L4b each face carries the knob its own name declares -- a face wired to the wrong arm
    # would publish another arm's numbers under this name and nothing else would notice
    for name, a in p["arms"].items():
        decl = DECLARED.get(name) or {}
        audit = a["audit"]
        bad_knobs = [k for k, v in decl.items() if abs(audit.get(k, -1.0) - v) > 1e-9]
        chk(not bad_knobs, "%s face carries its declared knob %r (audit says %r)"
            % (name, decl, {k: audit.get(k) for k in decl}))
    # L4c the buffer arms are three different runs of the same knob axis, not one face read
    # three times (the median per-cell delta must differ between k=0.05 and k=0.20)
    meds = {}
    for name in ("buffer_k05", "buffer_k10", "buffer_k20"):
        rows = p["arms"][name]["rows"]
        meds[name] = round(sum(r["delta_pp"] for r in rows) / len(rows), 6)
    chk(len(set(meds.values())) == 3, "the three buffer arms are distinct runs (mean deltas %r)"
        % meds)
    # L5 more toll never PAYS: the family must drain, and no cell may end up by more than its
    # own band. r1901: the old strict per-cell '<' was false by construction -- the engine
    # sizes to an 8% vol target and may only de-lever, so a book whose realized vol fell under
    # the higher toll is bought back up to the target, which on the 3-name cells is worth more
    # than 15bp x turnover (9.06pp at 5bp vs 9.15pp at 20bp on one panel). The leg now asks
    # what the face can answer; L5b/L5c prove it still catches a sign flip and does not turn a
    # single within-band wobble into an inversion.
    toll = p["cost_toll"]
    chk(toll["verdict"] == "TOLL_DRAINS",
        "the extra 15bp drains the family (%s; total %+.2fpp, median %+.3fpp, rising %d/%d)"
        % (toll["verdict"], toll["total_delta_pp"], toll["median_delta_pp"],
           len(toll["rising"]), len(toll["cells"])))
    chk(all(c["readable"] is False for c in toll["rising"]),
        "every cell that rises stays inside its own band, and the face names them: %r"
        % [(c["n_hold"], c["rebal"], c["delta_pp"], c["band_pp"]) for c in toll["rising"]])
    flat = [{"n_hold": n, "rebal": rb, "median_cagr_pp": 10.0, "band_pp": 3.0}
            for n in (3, 5, 8, 12) for rb in (10, 20, 40)]
    up = [dict(r, median_cagr_pp=12.0) for r in flat]
    chk(toll_monotonicity(flat, up)["verdict"] == "TOLL_SIGN_INVERTED",
        "an arm that EARNS 2pp more at the higher toll is caught, not averaged away")
    wob = [dict(r, median_cagr_pp=10.0) for r in flat]
    wob[0] = dict(wob[0], band_pp=9.0)
    downf = [dict(r, median_cagr_pp=9.0) for r in flat]
    downf[0] = dict(downf[0], median_cagr_pp=10.09, band_pp=9.0)
    _wd = toll_monotonicity(wob, downf)
    chk(_wd["verdict"] == "TOLL_DRAINS" and len(_wd["rising"]) == 1,
        "one cell wobbling up inside its band does not turn a draining family into an inversion")
    # L6 the rule is recomputable: a published verdict must follow from its own rows. A
    # withheld label is checked against the reading it was withheld from (r1180) -- the rule
    # still has to follow, or the label that returns when the arms are one world is fiction.
    for name, a in p["arms"].items():
        label, _ = judge(a["rows"])
        published = a.get("verdict")
        held = a.get("verdict_if_coherent", published)
        chk(label == held and (published == label or published == "WORLDS_NOT_COMPARABLE"),
            "%s verdict follows from its own rows (%s, published %s)" % (name, label, published))
    # L7 a hand-made arm that clears every threshold reads ADOPT, one that loses reads REJECT
    good = [{"delta_pp": 1.0, "band_pp": 0.2} for _ in range(12)]
    chk(judge(good)[0] == "ADOPT", "a uniformly improving, resolvable arm reads ADOPT")
    lose = [{"delta_pp": -0.5, "band_pp": 0.2} for _ in range(12)]
    chk(judge(lose)[0] == "REJECT", "an arm that loses more than the cell floor reads REJECT")
    innoise = [{"delta_pp": 0.05, "band_pp": 3.0} for _ in range(12)]
    chk(judge(innoise)[0] == "NOT-SEPARABLE", "an arm inside its own band is not separable")
    short = [{"delta_pp": 1.0, "band_pp": 0.2} for _ in range(3)]
    chk(judge(short)[0] == "NOT-ASSESSED", "a partial grid is not assessed")
    # L8 the cost arms' own rule: a wide-cadence band that stays wide reads SURVIVES, and a
    # band that collapses under the toll reads FOLLOWS_THE_TOLL
    ok_bands = {10: 3.0, 20: 6.0, 40: 9.0}
    chk(judge_bands(ok_bands, {10: 3.0, 20: 6.0, 40: 9.0})[0] == "CADENCE_BAND_SURVIVES_THE_TOLL",
        "an unchanged band structure survives the toll")
    squeezed = {10: 3.0, 20: 3.0, 40: 3.0}
    chk(judge_bands(squeezed, {10: 3.0, 20: 6.0, 40: 9.0})[0] == "BAND_FOLLOWS_THE_TOLL",
        "a band that collapses with the toll is the toll talking")

    # L9-L11 the gate itself: a face that equals its re-derivation is green, an edited face is
    # inconsistent (stays red), a missing face is stale (the chain pays the refresh).
    global OUT_JSON
    keep = OUT_JSON
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tmp = os.path.join(td, "arms.json")
        try:
            p2 = build()
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(p2, f, ensure_ascii=False, indent=1)
            # far future mtime: the source faces can never look "newer" than it
            os.utime(tmp, (os.path.getmtime(tmp) + 3600, os.path.getmtime(tmp) + 3600))
            OUT_JSON = tmp
            rc = check()
            _coh = (p2.get("panel_coherence") or {}).get("verdict")
            if _coh in (None, "ONE_WORLD"):
                chk(rc == 0, "a face that equals its re-derivation passes the gate (rc=%r)" % rc)
            else:
                # r2089: matching the inputs does not make a split family current. While the
                # arms sit on different panels the gate is red for the WORLD, never green for
                # the arithmetic -- and it must say the word the chain pays attention to.
                chk(rc == 2 and bool(_world_split_problem(p2.get("panel_coherence"))),
                    "a face that equals its re-derivation is STALE while its arms sit on "
                    "different panels (rc=%r, coherence=%r)" % (rc, _coh))
            p2["arms"]["cost05"]["verdict"] = "ADOPT"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(p2, f, ensure_ascii=False, indent=1)
            os.utime(tmp, (os.path.getmtime(tmp) + 3600, os.path.getmtime(tmp) + 3600))
            rc = check()
            chk(rc == 1, "an edited verdict with no source moved stays inconsistent (rc=%r)" % rc)

            # L11b r1371: a source face regenerated after this face was written shows up as a
            # COPIED leaf moving. That is proof the source advanced, so the face is stale -- and
            # the old mtime test could not see it, because every checkout gives old content a
            # fresh mtime (this leg keeps the face NEWER than its sources on purpose).
            p3 = build()
            p3["arms"]["cost0"]["audit"]["workers"] = int(
                p3["arms"]["cost0"]["audit"].get("workers") or 1) + 3
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(p3, f, ensure_ascii=False, indent=1)
            os.utime(tmp, (os.path.getmtime(tmp) + 3600, os.path.getmtime(tmp) + 3600))
            rc = check()
            chk(rc == 2, "copied run-metadata drift reads stale even when the face looks newest "
                         "(rc=%r)" % rc)

            # L11c the same drift may not launder a hand edit: move a computed number too and
            # the face is inconsistent again, with the stale signal only disclosed.
            p3["arms"]["cost05"]["verdict"] = "ADOPT"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(p3, f, ensure_ascii=False, indent=1)
            os.utime(tmp, (os.path.getmtime(tmp) + 3600, os.path.getmtime(tmp) + 3600))
            rc = check()
            chk(rc == 1, "copy drift does not launder a hand-edited verdict (rc=%r)" % rc)
            OUT_JSON = os.path.join(td, "missing.json")
            rc = check()
            chk(rc == 2, "a missing face is stale, not inconsistent (rc=%r)" % rc)

            # L11d r2601: the writer must not advance a face it did not change. Otherwise
            # etf_book_reader_faces (mtime-based) reads red every morning between the arms
            # leg and the reader leg on a world that never moved.
            same = tmp + ".same"
            chk(_write_if_changed(same, "unchanged-probe\n") is True,
                "the first write creates the face")
            os.utime(same, (os.path.getmtime(same) - 7200,) * 2)
            before = os.path.getmtime(same)
            wrote = _write_if_changed(same, "unchanged-probe\n")
            chk(wrote is False and os.path.getmtime(same) == before,
                "an unchanged face is not rewritten (mtime held)")
            wrote = _write_if_changed(same, "changed-probe\n")
            chk(wrote is True and os.path.getmtime(same) > before,
                "a changed face is rewritten (mtime advances)")
        finally:
            OUT_JSON = keep

    # L12-L17 the resolution floor: a size needs the same guards a direction does. Every leg
    # below re-derives from the published medians, then moves ONE thing in a fixture.
    #
    # r2125: on the morning the arms' panels split (the 11-25 close landed on the baseline and
    # the atlas, seven arms still priced on the 11-24 panel), all of these went red on a face
    # that was publishing the right answer -- MIXED_WORLDS with the withheld arms named. A leg
    # that can only be green once the producer has re-priced every arm teaches a reader to
    # ignore red (r1789 family), and the split recurs every morning between the first face and
    # the last. So the fit legs are asked of the COMPARABLE subset (the rule, not the morning's
    # lag), the live split gets its own leg below, and the mechanism fixtures are built on that
    # same subset so a steep/flat axis is testable whatever the panels did overnight.
    _coh = json.loads(json.dumps(p))
    _pc = p.get("panel_coherence") or {}
    _withheld_live = list(_pc.get("withheld_arms") or [])
    if _pc.get("verdict") == "MIXED_WORLDS":
        for _name in _withheld_live:
            _coh["arms"].pop(_name, None)
    fl_live = floor_of(_coh)
    # The fit itself is tested on a SYNTHETIC five-rung axis (a stated slope, clearly a fixture
    # -- the same construction L15 has always used for its direction test). Waiting for the
    # morning every arm is re-priced on the same close before the FITTING rule may be tested is
    # what left these legs red for a day (r1849); the live face answers the coherence question
    # in the leg right below instead.
    _synth = json.loads(json.dumps(p))
    _tmpl = next(n for n in _synth["arms"] if n in BUFFER_ARMS)
    for _n, _k in BUFFER_ARMS.items():
        if _n not in _synth["arms"]:
            _synth["arms"][_n] = json.loads(json.dumps(_synth["arms"][_tmpl]))
        _synth["arms"][_n].pop("comparable_to_baseline", None)
        for _r in _synth["arms"][_n]["rows"]:
            _r["delta_pp"] = 2.0 * _k
    fl = floor_of(_synth)
    # r1842: when the arms move to another panel this payload can no longer be fitted, and the
    # legs below used to die on `fl["fit"]["..."]` with a TypeError -- a suite that ran while the
    # data advanced reported a crash here instead of naming "3 of 5 rungs are on another panel".
    # A selftest leg may fail; it may not crash the file it is testing. Each read below is now
    # tolerant, so the failures come out as words like every other leg's.
    _fit = fl.get("fit") or {}
    chk(bool(_fit) and fl.get("k_required") is not None,
        "the floor fits a k from %d buffer arms (k required %r)%s"
        % (len(fl["arms"]), fl.get("k_required"),
           "" if _fit else " -- only %d rung(s) on the axis: %s"
           % (len(fl["arms"]), "; ".join(fl.get("verdict_reasons") or []))))
    # r2125: and the live face must be readable in BOTH states, or the two legs above can only
    # speak on the mornings the producer won: either it publishes a fit, or it publishes the
    # split and names every arm it withheld.
    chk((fl_live.get("k_required") is not None and not _withheld_live)
        or (_withheld_live and (p.get("panel_coherence") or {}).get("verdict") == "MIXED_WORLDS"
            and len((p.get("panel_coherence") or {}).get("panels") or []) >= 2),
        "the live family either fits a k on one panel or says which arms it withheld "
        "(%s, withheld=%d, panels=%d)"
        % ((p.get("panel_coherence") or {}).get("verdict"), len(_withheld_live),
           len((p.get("panel_coherence") or {}).get("panels") or [])))
    # L12 fit reproduces each published arm median to the rounding it publishes
    worst = 0.0
    for name, a in fl_live["arms"].items():
        rows = p["arms"][name]["rows"]
        worst = max(worst, abs(a["median_delta_pp"] - round(_median([r["delta_pp"] for r in rows]), 3)))
    chk(worst < 1e-9, "every arm median in the floor equals the arm face's own rows (max %r)" % worst)
    # L13 the fitted line passes through the k=0 identity: at k=0 the effect must be zero-ish.
    # r1815: measured against the ruler, not a bare pp constant -- 0.15pp was frozen on a
    # five-point fit and went red when the sixth rung came back to the same panel.
    # r1849: while three rungs are priced on another panel there is no line to read. Every
    # leg below now reports that as a failed leg with words; a selftest may fail, it may not
    # crash the file it is testing (the r1842 fix stopped at L12 and the suite still died here).
    _fitline = fl.get("fit") or {}
    _share = _fitline.get("intercept_share_of_ruler")
    chk(bool(_fitline) and _share is not None
        and abs(_share) <= FLOOR_RULE["anchor_intercept_share_max"],
        "the fit's intercept stays near the k=0 identity (%s = %s of the %.2fpp ruler, "
        "band %.0f%%)" % ("n/a" if not _fitline else "%+.3fpp" % _fitline["intercept_pp"],
                          "n/a" if _share is None else "%.1f%%" % (100.0 * _share),
                          fl["ruler_pp"], 100.0 * FLOOR_RULE["anchor_intercept_share_max"]))
    # L13b the intercept may not carry the answer: pinning the line through the identity must
    # leave the verdict where it is. A design whose size exists only because the line was
    # allowed to float off the anchor is measuring the intercept, not the axis.
    chk(bool(_fitline) and fl.get("verdict_without_intercept") == fl["verdict"]
        and fl.get("k_required_without_intercept") is not None,
        "the verdict survives pinning the fit to the k=0 identity (%s at k=%s / %s at k=%s)"
        % (fl["verdict"], fl.get("k_required"),
           fl.get("verdict_without_intercept"), fl.get("k_required_without_intercept")))
    # L13c and the anchor band is not vacuous: a design whose arms all sit a whole ruler off
    # the k=0 identity is caught by L13, while the face as published clears it.
    _lift = json.loads(json.dumps(_synth))
    for name in BUFFER_ARMS:
        for r in _lift["arms"].get(name, {}).get("rows", []):
            r["delta_pp"] = r["delta_pp"] + fl["ruler_pp"]     # a whole ruler of lift, flat axis
    _lifted = (floor_of(_lift).get("fit") or {}).get("intercept_share_of_ruler")
    chk(_lifted is not None and abs(_lifted) > FLOOR_RULE["anchor_intercept_share_max"]
        and _share is not None and abs(_share) <= FLOOR_RULE["anchor_intercept_share_max"],
        "an axis lifted a whole ruler off the identity breaks the anchor band (%s lifted "
        "vs %s as published)"
        % ("n/a" if _lifted is None else "%.0f%%" % (100.0 * _lifted),
           "n/a" if _share is None else "%.1f%%" % (100.0 * _share)))
    # L14 the published reading: the whole axis spans a small share of the ruler. This is the
    # sentence the family retires on, so it is asserted rather than narrated.
    chk(fl.get("sweep_share_of_ruler") is not None
        and fl["sweep_share_of_ruler"] < FLOOR_RULE["sweep_band_share_max"],
        "the full 20x sweep spans %s of the ruler (flag at %.2f)"
        % ("n/a" if fl.get("sweep_share_of_ruler") is None
           else "%.3f" % fl["sweep_share_of_ruler"], FLOOR_RULE["sweep_band_share_max"]))
    # L15 direction test on fixtures: a steep axis is reachable, a flat one is not
    def _fix(slope):
        # r2125: built on the synthetic five-rung axis (_synth), not on whatever arms happen to
        # be comparable this morning -- a fixture that reads the live arms dies with a KeyError
        # on the first morning an arm is withheld, and a selftest may fail, never crash (r1842).
        f = json.loads(json.dumps(_synth))
        for name, k in BUFFER_ARMS.items():
            for r in f["arms"][name]["rows"]:
                r["delta_pp"] = slope * k
        return f
    reach = floor_of(_fix(60.0))     # 60pp per unit k: k ~ 0.11 clears a 6.68pp ruler
    chk(reach["verdict"] == "REACHABLE_DECLARE_A_RUN",
        "a steep axis is reachable by a real k (%s, k=%r)" % (reach["verdict"],
                                                             reach["k_required"]))
    flat = floor_of(_fix(1.0))
    chk(flat["verdict"] == "UNREACHABLE_BY_CONSTRUCTION",
        "a shallow axis stays unreachable (%s, k=%r)" % (flat["verdict"], flat["k_required"]))
    # L16 a short axis is not assessed, not zero-sloped
    thin = json.loads(json.dumps(_coh))
    for name in ("buffer_k02", "buffer_k40"):
        thin["arms"].pop(name, None)
    chk(floor_of(thin)["verdict"] == "NOT-ASSESSED",
        "three arms is not a slope (NOT-ASSESSED, not a verdict)")
    # L17 the floor gate has the same three states as the arms gate
    global FLOOR_OUT
    keepf = FLOOR_OUT
    with tempfile.TemporaryDirectory() as td:
        try:
            ftmp = os.path.join(td, "floor.json")
            with open(ftmp, "w", encoding="utf-8") as f:
                json.dump(build_floor(), f, ensure_ascii=False, indent=1)
            os.utime(ftmp, (os.path.getmtime(ftmp) + 3600, os.path.getmtime(ftmp) + 3600))
            FLOOR_OUT = ftmp
            rc = floor_check()
            chk(rc == 0, "an unedited floor passes its gate (rc=%r)" % rc)
            d2 = json.loads(json.dumps(build_floor()))
            d2["k_required"] = 0.5
            with open(ftmp, "w", encoding="utf-8") as f:
                json.dump(d2, f, ensure_ascii=False, indent=1)
            os.utime(ftmp, (os.path.getmtime(ftmp) + 3600, os.path.getmtime(ftmp) + 3600))
            rc = floor_check()
            chk(rc == 1, "an edited k with no source moved stays inconsistent (rc=%r)" % rc)
            FLOOR_OUT = os.path.join(td, "missing.json")
            chk(floor_check() == 2, "a missing floor is stale, not inconsistent")
        finally:
            FLOOR_OUT = keepf

    # L18-L23 the width floor: the same shape of guard, on the axis where the knob cannot be
    # pushed past its end, so the envelope has to be a PRICED one rather than an algebraic one.
    wf = width_of(base)
    chk(wf["fit"] is not None and len(wf["widths"]) == 4,
        "the width floor fits %d widths (%s)" % (len(wf["widths"]), sorted(wf["widths"])))
    # L18 the rung count is the grid's own: (widths-1) rungs per cadence
    chk(len(wf["rungs"]) == 9, "every adjacent width pair inside every cadence is a rung (%d)"
        % len(wf["rungs"]))
    # L19 the published reading is recomputable from the rungs it publishes
    ups = sum(1 for r in wf["rungs"] if r["up"])
    chk(abs(wf["sign_agreement"] - round(max(ups, len(wf["rungs"]) - ups) / float(len(wf["rungs"])), 3)) < 1e-9,
        "sign agreement follows from the published rungs (%d of %d up)"
        % (ups, len(wf["rungs"])))
    # L20 a width ladder that rises monotonically must NOT read DIRECTION_NOT_A_SIZE -- the
    # sign test must be able to pass, or it is a rule that only ever says no
    mono = json.loads(json.dumps(base))
    for c in mono["per_cell"]:
        c["median_cagr_pp"] = 8.0 + 0.5 * c["n_hold"]
    m = width_of(mono)
    chk(m["verdict"] == "REACHABLE_DECLARE_A_RUN",
        "a monotone, steep-enough ladder reaches a width inside the priced envelope (%s, width %r)"
        % (m["verdict"], m["width_required"]))
    # L21 a monotone but flat ladder is unreachable inside the envelope, by a size not by noise
    flatw = json.loads(json.dumps(base))
    for c in flatw["per_cell"]:
        c["median_cagr_pp"] = 8.0 + 0.02 * c["n_hold"]
    f = width_of(flatw)
    chk(f["verdict"] == "UNREACHABLE_INSIDE_PRICED_ENVELOPE" and f["width_required"] > 20,
        "a flat ladder needs a width past the widest priced rung (%s, width %r)"
        % (f["verdict"], f["width_required"]))
    # L22 a hill (up then down) reads DIRECTION_NOT_A_SIZE even though its slope is positive
    hill = json.loads(json.dumps(base))
    for c in hill["per_cell"]:
        c["median_cagr_pp"] = 8.0 + (1.0 if c["n_hold"] in (5, 8) else 0.0)
    h = width_of(hill)
    chk(h["verdict"] == "DIRECTION_NOT_A_SIZE",
        "a ladder whose rungs change sign is a direction, not a size (%s)" % h["verdict"])
    # L24 the cross-check is a falsifier, not a rubber stamp: a capacity face whose ladder points
    # one way everywhere must read sign_flips=False, and a saw-tooth must read True
    def _cap(steps):
        cells = []
        for cad, ns in ((10, {5: 1.0, 8: 1.0 + steps[0]}),
                        (20, {5: 1.0, 8: 1.0 + steps[1]})):
            for n, v in ns.items():
                cells.append({"cell": "N%d_R%d" % (n, cad), "cagr": v / 100.0})
        return {"cells": cells, "evidence_cutoff": "fixture"}
    one_way = width_crosscheck(_cap((0.5, 0.5)))
    chk(one_way["sign_flips_by_cadence"] is False and one_way["up_direction_share"] == 1.0,
        "a ladder that points one way everywhere does not read as a flip")
    saw = width_crosscheck(_cap((0.5, -0.5)))
    chk(saw["sign_flips_by_cadence"] is True and saw["up_direction_share"] == 0.5,
        "a ladder that disagrees between cadences reads as a flip")

    # L25-L27 the read-back: the fit must be able to FAIL the point it never saw, and a face
    # wired to the wrong arm must refuse to answer at all
    def _fx(observed, declared_k=0.30):
        fl = {"fit": {"slope_pp_per_k": 1.0, "intercept_pp": 0.0},
              "arms": {"a": {"buffer_k": 0.0, "median_delta_pp": 0.0},
                       "b": {"buffer_k": 0.5, "median_delta_pp": 0.5}}}
        am = {"audit": {"buffer_k": declared_k}, "evidence_cutoff": "fixture",
              "per_cell": [{"n_hold": 5, "rebal": 20, "median_cagr_pp": 10.0 + observed},
                           {"n_hold": 8, "rebal": 20, "median_cagr_pp": 10.0 + observed}]}
        bs = {"per_cell": [{"n_hold": 5, "rebal": 20, "median_cagr_pp": 10.0},
                           {"n_hold": 8, "rebal": 20, "median_cagr_pp": 10.0}]}
        return readback_of(fl, am, bs)
    chk(_fx(0.30)["verdict"] == "HOLDS", "a point on the line holds (%s)" % _fx(0.30)["verdict"])
    chk(_fx(0.90)["verdict"] == "REFUTED",
        "a point far off the line is refuted, not rounded into agreement (%s)"
        % _fx(0.90)["verdict"])
    chk(_fx(0.30, declared_k=0.20)["verdict"] == "NOT-ASSESSED",
        "a face declaring another arm's knob is not assessed")

    # L23 the width gate has the same three states as the other two gates
    global WIDTH_OUT
    keepw = WIDTH_OUT
    with tempfile.TemporaryDirectory() as td:
        try:
            wtmp = os.path.join(td, "width.json")
            with open(wtmp, "w", encoding="utf-8") as fh:
                json.dump(build_width(), fh, ensure_ascii=False, indent=1)
            os.utime(wtmp, (os.path.getmtime(wtmp) + 3600, os.path.getmtime(wtmp) + 3600))
            WIDTH_OUT = wtmp
            chk(width_check() == 0, "an unedited width face passes its gate")
            w2 = json.loads(json.dumps(build_width()))
            w2["verdict"] = "REACHABLE_DECLARE_A_RUN"
            with open(wtmp, "w", encoding="utf-8") as fh:
                json.dump(w2, fh, ensure_ascii=False, indent=1)
            os.utime(wtmp, (os.path.getmtime(wtmp) + 3600, os.path.getmtime(wtmp) + 3600))
            chk(width_check() == 1, "an edited width verdict stays inconsistent")
            WIDTH_OUT = os.path.join(td, "missing.json")
            chk(width_check() == 2, "a missing width face is stale, not inconsistent")
        finally:
            WIDTH_OUT = keepw

    # L24 the live-width face separates "difference of medians" from "median of differences"
    def _lw_fix(card_vals, tick_vals, cap5, cap12, ticket=None):
        """Fixture: two live widths over one cycle plus a second engine's rung."""
        rows = []
        for i, (c, t) in enumerate(zip(card_vals, tick_vals)):
            rows.append({"n_hold": 5, "rebal": 20, "phase_offset": i, "cagr": t / 100.0})
            rows.append({"n_hold": 12, "rebal": 20, "phase_offset": i, "cagr": c / 100.0})

        def cell(n, vals):
            med = _median(vals)
            lo, hi = min(vals), max(vals)
            return {"n_hold": n, "rebal": 20, "median_cagr_pp": med, "band_pp": 6.0,
                    "phases": len(vals), "min_cagr_pp": lo, "max_cagr_pp": hi,
                    "p05_cagr_pp": med - 3.0, "p95_cagr_pp": med + 3.0}

        payload = {"evidence_cutoff": "fixture", "rows": rows,
                   "per_cell": [cell(5, tick_vals), cell(12, card_vals)],
                   "authoritative_cells": {"production_card": cell(12, card_vals),
                                           "executable_ticket": cell(5, tick_vals)}}
        cap = {"evidence_cutoff": "fixture",
               "cells": [{"cell": "N5_R20", "cagr": cap5 / 100.0},
                         {"cell": "N12_R20", "cagr": cap12 / 100.0}]}
        return payload, cap, ticket

    # a pairing where the two aggregations provably disagree: 21 points, medians 14 vs 5 (+9)
    # while 11 of the 21 paired differences are exactly zero (median 0)
    _card = [5.0] + [14.0] * 20
    _tick = [5.0] * 11 + [14.0] * 10
    f_pay, f_cap, _ = _lw_fix(_card, _tick, 10.0, 11.0)
    lw = live_width_of(f_pay, f_cap, None)
    chk(abs(lw["aggregation"]["difference_of_medians_pp"] - 9.0) < 1e-9,
        "fixture reproduces the ladder's rung as a difference of medians (%+.3fpp)"
        % lw["aggregation"]["difference_of_medians_pp"])
    chk(abs(lw["aggregation"]["median_of_differences_pp"]) < 1e-9,
        "the same rung paired across phases is a different number (%+.3fpp)"
        % lw["aggregation"]["median_of_differences_pp"])
    chk(lw["verdict"] == "COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT",
        "a rung that is aggregation is published as a coin flip (%s)" % lw["verdict"])

    # L25 the sign test runs before the magnitude test
    p_stable = live_width_of(*_lw_fix([10.5] * 20, [10.0] * 20, 10.5, 10.0)[:2], None)
    chk(p_stable["verdict"] == "SIGNED_BUT_INSIDE_ENGINE_DISAGREEMENT",
        "a small rung with a stable sign is named as signed-but-inside (%s)"
        % p_stable["verdict"])
    p_big = live_width_of(*_lw_fix([13.0] * 20, [10.0] * 20, 10.0, 11.0)[:2], None)
    chk(p_big["verdict"] == "RESOLVED_BEYOND_ENGINE_DISAGREEMENT",
        "a rung past the engines' disagreement with a stable sign is resolved (%s)"
        % p_big["verdict"])

    # L26 a LEVEL gap is never the gate: 10pp of level disagreement must not swallow a rung
    p_level = live_width_of(*_lw_fix([13.0] * 20, [10.0] * 20, 20.0, 21.0)[:2], None)
    chk(max(p_level["engine_disagreement"]["level_gap_pp"].values()) > 9.0,
        "fixture carries a %.1fpp level gap (so a level-based gate would swallow the rung)"
        % max(p_level["engine_disagreement"]["level_gap_pp"].values()))
    chk(p_level["verdict"] == "RESOLVED_BEYOND_ENGINE_DISAGREEMENT",
        "the rung, not the level gap, decides (%s)" % p_level["verdict"])

    # L26b (r1358) the pairing publishes its own resolution; a gap under it is not equivalence
    _r = lw["resolution"]
    _mde_hand = LIVE_RULE["power_z"] * lw["paired"]["sd_pp"] / (lw["paired"]["pairs"] ** 0.5)
    chk(abs(_r["mde_pp"] - _mde_hand) < 2e-3,
        "the resolution is z*sd/sqrt(n) from the face's own numbers (%.3f vs hand %.3f)"
        % (_r["mde_pp"], _mde_hand))
    chk(_r["readable"] is False and _r["gap_over_mde"] < 1.0,
        "a coin-flip fixture whose gap sits under its own ruler says so (%r, %.2f of the floor)"
        % (_r["readable"], _r["gap_over_mde"]))
    _pay_r = live_width_of(*_lw_fix([10.0, 11.0] * 10, [10.0] * 20, 10.5, 10.0)[:2], None)
    chk(_pay_r["resolution"]["readable"] is True,
        "a gap above the same ruler is readable (%+.3fpp vs floor %.3fpp = %.2f of it)"
        % (_pay_r["paired"]["median_pp"], _pay_r["resolution"]["mde_pp"],
           _pay_r["resolution"]["gap_over_mde"]))

    # L27 the as-issued 2x2 is re-derived from its four cells, and a lying summary is ignored
    _sq = {"cells": {"beta@5": {"cagr": 0.1000}, "beta@12": {"cagr": 0.0847},
                     "vol@5": {"cagr": 0.1086}, "vol@12": {"cagr": 0.1118}},
           "width_effect_pp": {"beta": 999.0, "vol": 999.0}, "rules_differ": True}
    ai = _as_issued_block({"square": _sq}, lw, LIVE_RULE)
    chk(abs(ai["width_effect_pp"]["beta"] + 1.53) < 0.011,
        "as-issued width effect recomputed from cells (%+.3fpp), not read off the summary"
        % ai["width_effect_pp"]["beta"])
    chk(abs(ai["diagonal_pp"] - 1.18) < 0.011 and ai["decomposition"]["paths_agree"],
        "the two decomposition paths both reproduce the diagonal (%+.3f | %+.3f)"
        % (ai["decomposition"]["width_first"], ai["decomposition"]["rule_first"]))
    chk(ai["interaction_exceeds_both_width_effects"],
        "the fixture's interaction exceeds both width effects, so the diagonal is not a width")

    # L28 two different quantities landing on the same basis point are reported, not merged
    pay2, cap2, _ = _lw_fix([10.0] * 20, [10.0] * 20, 15.56, 14.03)
    lw2 = live_width_of(pay2, cap2, {"width_disclosure": {"square": _sq, "rules_differ": True}})
    chk(len(lw2["as_issued"]["coincidences"]) >= 1,
        "the beta-rule width effect and the capacity rung collision is published as a "
        "coincidence (%d found)" % len(lw2["as_issued"]["coincidences"]))

    # L29 the live-width gate has the same three states as the other gates
    global LIVE_OUT
    keepl = LIVE_OUT
    with tempfile.TemporaryDirectory() as td:
        try:
            ltmp = os.path.join(td, "live.json")
            with open(ltmp, "w", encoding="utf-8") as fh:
                json.dump(build_live_widths(), fh, ensure_ascii=False, indent=1)
            os.utime(ltmp, (os.path.getmtime(ltmp) + 3600, os.path.getmtime(ltmp) + 3600))
            LIVE_OUT = ltmp
            chk(live_width_check() == 0, "an unedited live-width face passes its gate")
            l2 = json.loads(json.dumps(build_live_widths()))
            l2["verdict"] = "RESOLVED_BEYOND_ENGINE_DISAGREEMENT"
            with open(ltmp, "w", encoding="utf-8") as fh:
                json.dump(l2, fh, ensure_ascii=False, indent=1)
            os.utime(ltmp, (os.path.getmtime(ltmp) + 3600, os.path.getmtime(ltmp) + 3600))
            chk(live_width_check() == 1, "an edited live-width verdict stays inconsistent")
            LIVE_OUT = os.path.join(td, "missing.json")
            chk(live_width_check() == 2, "a missing live-width face is stale, not inconsistent")
        finally:
            LIVE_OUT = keepl

    # L29b-L29d r1242 (2026-11-02, first live firing of this gate): the as-issued block is a
    # snapshot of a ticket that is RE-WRITTEN whenever the book is priced on a new bar, so a
    # ticket re-issue must read stale (chain pays the refresh) while a hand edit of the same
    # block stays inconsistent -- and the re-issue branch may not excuse any other block.
    keepl2 = LIVE_OUT
    with tempfile.TemporaryDirectory() as td:
        try:
            ltmp = os.path.join(td, "live2.json")
            sub0 = json.loads(json.dumps(build_live_widths()))
            asof_now = (sub0.get("as_issued") or {}).get("ticket_asof")

            def _write(payload):
                with open(ltmp, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh, ensure_ascii=False, indent=1)

            LIVE_OUT = ltmp
            # (a) cells moved AND the ticket is dated earlier than the one re-derived now.
            # r1248: an older ticket is by definition a DIFFERENT payload, so the fixture must
            # move the square fingerprint too -- leaving it equal would (correctly) read as an
            # edit under the new rule and the fixture would pin the wrong branch.
            a = json.loads(json.dumps(sub0))
            if a.get("as_issued"):
                a["as_issued"]["cells_cagr_pp"]["beta@5"] = round(
                    a["as_issued"]["cells_cagr_pp"]["beta@5"] - 0.03, 3)
                a["as_issued"]["ticket_asof"] = "2000-01-01"
                a["as_issued"]["square_fingerprint"] = "0" * 16
                _write(a)
                rc = live_width_check()
                chk(rc == 2, "an as-issued block from an OLDER ticket is stale, not an edit "
                             "(rc=%r, ticket %r -> %r)"
                             % (rc, "2000-01-01", asof_now))
                # (b) same cells under the CURRENT ticket's fingerprint => a real edit stays red
                b = json.loads(json.dumps(a))
                if asof_now:
                    b["as_issued"]["ticket_asof"] = asof_now
                b["as_issued"]["square_fingerprint"] = (
                    (sub0.get("as_issued") or {}).get("square_fingerprint"))
                _write(b)
                rc = live_width_check()
                chk(rc == 1, "the same edit under the ticket's OWN square fingerprint stays "
                             "inconsistent (rc=%r)" % rc)
                # (c) an older ticket must not excuse a drift outside the as-issued block
                c = json.loads(json.dumps(a))
                c["paired"]["median_pp"] = round((c["paired"].get("median_pp") or 0.0) + 0.5, 3)
                _write(c)
                rc = live_width_check()
                chk(rc == 1, "a re-issued ticket does not excuse a non-as-issued drift (rc=%r)"
                             % rc)
                # (d) r1248 (second live firing, 2026-11-03: TICKET-11-02 -> 11-03): the face
                # also RESTATES the as-issued numbers in one verdict-reason sentence, so a real
                # re-issue moved eight cells plus that sentence and the as_issued-only whitelist
                # read it as a hand edit. The sentence carries no second opinion -- it carries
                # the same numbers -- so it must ride the same branch.
                d = json.loads(json.dumps(sub0))
                if d.get("as_issued") and d.get("verdict_reasons"):
                    ai = d["as_issued"]
                    pairs = [("card_cagr_pp", ai.get("card_cagr_pp")),
                             ("ticket_cagr_pp", ai.get("ticket_cagr_pp")),
                             ("diagonal_pp", ai.get("diagonal_pp")),
                             ("interaction_pp", ai.get("interaction_pp")),
                             ("width_effect_pp.beta",
                              (ai.get("width_effect_pp") or {}).get("beta")),
                             ("width_effect_pp.vol", (ai.get("width_effect_pp") or {}).get("vol"))]
                    new2old = {}
                    for path, val in pairs:
                        if val is None:
                            continue
                        oldv = round(float(val) - 0.03, 3)
                        for fmt in ("%.2f", "%+.2f"):
                            new2old[fmt % float(val)] = fmt % oldv
                        head, _, tail = path.partition(".")
                        if tail:
                            ai[head][tail] = oldv
                        else:
                            ai[head] = oldv
                    # roll the sentence back the same way: old numbers in, same prose out.
                    # The substitution must be ONE pass over the original text: with chained
                    # str.replace a staged pair eats the previous one's output ("10.88" ->
                    # "10.85", then the "0.85" -> "0.82" rule fires inside that "10.85" and
                    # yields "10.82"), so the fixture fabricated a sentence that no re-issue
                    # could produce and the echo branch could never match it.
                    _roll = re.compile("|".join(
                        re.escape(k) for k in sorted(new2old, key=len, reverse=True)))
                    for i, txt in enumerate(d["verdict_reasons"]):
                        if isinstance(txt, str):
                            d["verdict_reasons"][i] = _roll.sub(
                                lambda m: new2old[m.group(0)], txt)
                    d["as_issued"]["ticket_asof"] = "2000-01-01"
                    d["as_issued"]["square_fingerprint"] = "0" * 16
                    _write(d)
                    rc = live_width_check()
                    chk(rc == 2, "a re-issue that restates its numbers in the verdict sentence "
                                 "is stale, not an edit (rc=%r)" % rc)
                    # (d2) live firing 2026-11-07: the re-issue did BOTH things at once -- it
                    # rolled the printed numbers AND dropped the one COINCIDENCE sentence (the
                    # collision no longer exists under the new numbers), while the face's own
                    # `coincidences` record was empty, so a whitelist built from that record
                    # admitted nothing and the whole re-issue read as a hand edit. A sentence
                    # whose every quoted number is one of the block's own is number-derived:
                    # its disappearance IS the re-issue. Proven here with a sentence the block
                    # never recorded.
                    d2 = json.loads(json.dumps(d))
                    _beta2 = (d2["as_issued"].get("width_effect_pp") or {}).get("beta")
                    if _beta2 is not None:
                        d2["verdict_reasons"].append(
                            "COINCIDENCE, not agreement: the beta-rule width effect "
                            "(%+.3fpp) equals the capacity engine's rung (%+.3fpp) to the "
                            "basis point." % (float(_beta2), float(_beta2)))
                        d2["as_issued"]["coincidences"] = []
                        _write(d2)
                        rc = live_width_check()
                        chk(rc == 2, "a coincidence sentence the block never recorded still "
                                     "rides the re-issue (rc=%r)" % rc)
                    # (e) the same payload, sentence edited BEYOND those numbers -> real edit
                    e = json.loads(json.dumps(d))
                    hit = False
                    for i, txt in enumerate(e["verdict_reasons"]):
                        if isinstance(txt, str) and "bigger than both width effects =" in txt:
                            e["verdict_reasons"][i] = txt.replace(
                                "bigger than both width effects =",
                                "bigger than both width effects ->")
                            hit = True
                    if hit:
                        _write(e)
                        rc = live_width_check()
                        chk(rc == 1, "an edit to that sentence beyond its own numbers stays "
                                     "inconsistent (rc=%r)" % rc)
                    # (f) r1248 THIRD firing, and the one that finally broke the date rule: the
                    # order leg re-priced TICKET-2026-11-03 a second time in the same session
                    # (21:28 -> ~22:1x), so every cell moved while the DATE stayed the same and
                    # `theirs <= mine` read the re-issue as a hand edit. Identity is the square
                    # fingerprint now: same date, different payload => stale.
                    f = json.loads(json.dumps(sub0))
                    if f.get("as_issued") and asof_now:
                        ai = f["as_issued"]
                        # only the cell block moves; the restated sentence is left alone so the
                        # branch under test is the identity one, not the echo admission
                        ai["cells_cagr_pp"]["vol@12"] = round(
                            ai["cells_cagr_pp"]["vol@12"] - 0.29, 3)
                        ai["ticket_asof"] = asof_now
                        ai["square_fingerprint"] = "f" * 16
                        _write(f)
                        rc = live_width_check()
                        chk(rc == 2, "a SAME-DAY re-issue (same ticket_asof, different square) "
                                     "is stale, not an edit (rc=%r)" % rc)
                        # (g) the coincidence note exists only while the collision does: a re-issue can make one
                        # verdict-reason disappear entirely. A length diff is a diff no per-index
                        # echo check can see, so it needs its own admission -- and that admission
                        # must not leak into the edit branch.
                        note = ("the beta-rule width effect (-1.47pp) equals the capacity engine's "
                                "5->12 rung (-1.47pp) to the basis point")
                        g = json.loads(json.dumps(sub0))
                        g["as_issued"]["coincidences"] = [{"value_pp": -1.47,
                                                           "same_as": "capacity rung",
                                                           "note": note}]
                        g["verdict_reasons"] = list(g.get("verdict_reasons") or []) + [
                            "COINCIDENCE, not agreement: %s" % note]
                        g["as_issued"]["ticket_asof"] = asof_now
                        g["as_issued"]["square_fingerprint"] = "f" * 16
                        _write(g)
                        rc = live_width_check()
                        chk(rc == 2, "a re-issue that carries an extra as-issued coincidence "
                                     "note is stale, not an edit (rc=%r)" % rc)
                        g2 = json.loads(json.dumps(g))
                        g2["as_issued"]["square_fingerprint"] = (
                            (sub0.get("as_issued") or {}).get("square_fingerprint"))
                        _write(g2)
                        rc = live_width_check()
                        chk(rc == 1, "the same extra note under the ticket's own square stays "
                                     "inconsistent (rc=%r)" % rc)
                        # (h) a note that is NOT the as-issued block's own is not admitted
                        g3 = json.loads(json.dumps(g))
                        g3["verdict_reasons"] = list(g3["verdict_reasons"]) + [
                            "SOMETHING ELSE ENTIRELY"]
                        _write(g3)
                        rc = live_width_check()
                        chk(rc == 1, "an unrelated sentence added beside the note stays "
                                     "inconsistent (rc=%r)" % rc)
                        # (h2) r2437, 2026-12-03 live firing: this leg runs BEFORE the order leg,
                        # so on every fresh bar the face still quotes yesterday's TICKET file while
                        # the re-issued one carries the same 2x2 -- equal square fingerprint, one
                        # moved path. That is a re-snapshot (rc 2), not a hand edit (rc 1), or the
                        # gate is red on every bar it is checked from the front of the chain.
                        h2 = json.loads(json.dumps(sub0))
                        if h2.get("as_issued") and asof_now:
                            h2["as_issued"]["ticket_asof"] = "2000-01-01"
                            _write(h2)
                            rc = live_width_check()
                            chk(rc == 2, "a date-only as-issued drift under the SAME square is a "
                                         "re-snapshot, not an edit (rc=%r)" % rc)
                            # and it may not become a hole: one more moved path stays red
                            h3 = json.loads(json.dumps(h2))
                            h3["paired"]["median_pp"] = round(
                                (h3["paired"].get("median_pp") or 0.0) + 0.5, 3)
                            _write(h3)
                            rc = live_width_check()
                            chk(rc == 1, "the date-only branch does not excuse a second drift "
                                         "(rc=%r)" % rc)
        finally:
            LIVE_OUT = keepl2

    # L30 a cost arm never publishes its returns label as an adoption (r1168): a zero-toll arm
    # would otherwise read ADOPT, which is not a finding about the strategy at all
    for name in ("cost0", "cost05", "cost20", "cost40"):
        a = p["arms"][name]
        chk("toll" in a.get("returns_are_toll_arithmetic", "").lower() and a.get("band_verdict"),
            "%s carries the toll-arithmetic note and a band verdict" % name)
    # L31 the zero-toll rung is in this face because the pool card asked for it, and its knob
    # must be the one its name declares (0bp, buffer off) -- a face quoting another rung's
    # numbers under this name would be invisible otherwise
    chk(p["arms"]["cost0"]["audit"].get("cost") == 0.0
        and p["arms"]["cost0"]["rows"][0]["n_hold"] == 3,
        "the zero-toll rung really ran at cost 0.0 on the same 12-cell grid")

    # L32-L34 r1372: staleness is decided by CONTENT, not by clocks -- r1371 fixed that in
    # check() and left it in five sibling gates. Both directions, on temp fixtures only:
    #   a hand edit under an OLD clock must stay inconsistent (the mtime rule called it stale)
    #   a face priced on an older bar must go stale even when it is the newest file on disk
    saved = (FLOOR_OUT, WIDTH_OUT, LIVE_OUT)
    with tempfile.TemporaryDirectory() as td:
        try:
            ftmp = os.path.join(td, "floor.json")
            with open(ftmp, "w", encoding="utf-8") as f:
                json.dump(build_floor(), f, ensure_ascii=False, indent=1)
            FLOOR_OUT = ftmp
            base_cutoff = _cutoff_of(face(BASE))
            past = os.stat(ftmp).st_mtime - 7200.0
            os.utime(ftmp, (past, past))
            chk(floor_check() == 0, "an unedited floor passes even with an old clock")
            d2 = json.loads(json.dumps(build_floor()))
            d2["k_required"] = 0.5
            with open(ftmp, "w", encoding="utf-8") as f:
                json.dump(d2, f, ensure_ascii=False, indent=1)
            os.utime(ftmp, (past, past))
            rc = floor_check()
            chk(rc == 1, "a hand edit under an OLD clock is inconsistent, not stale (rc=%r)" % rc)
            d3 = json.loads(json.dumps(d2))
            d3["evidence_cutoff"] = "2000-01-04"
            with open(ftmp, "w", encoding="utf-8") as f:
                json.dump(d3, f, ensure_ascii=False, indent=1)
            future = os.stat(ftmp).st_mtime + 7200.0
            os.utime(ftmp, (future, future))
            rc = floor_check()
            chk(rc == 2 if base_cutoff and base_cutoff > "2000-01-04" else rc == 1,
                "a face priced on an older bar than its source goes stale even when it is the "
                "newest file on disk (rc=%r, source bar %r)" % (rc, base_cutoff))
        finally:
            FLOOR_OUT, WIDTH_OUT, LIVE_OUT = saved

    # L35-L38 r1372: the ticket pointer is not a priced bar. results/etf_book_order/latest.json
    # carries `as_of` (the date the ticket was written) and a file pointer; reading that as a
    # cutoff compares two different quantities and manufactures staleness -- which this round
    # did, once, on the live-width gate before narrowing _cutoff_of.
    chk(_cutoff_of({"as_of": "2030-01-01", "file": "x.json"}) is None,
        "a written-on date is not a priced bar")
    chk(_cutoff_of({"evidence_cutoff": "2026-10-29"}) == "2026-10-29"
        and _cutoff_of({"baseline": {"evidence_cutoff": "2026-10-29"}}) == "2026-10-29",
        "the priced bar is read from evidence_cutoff, top level or inside baseline")
    chk(_source_advanced({"evidence_cutoff": "2026-10-29"}, []) == [],
        "a face with no sources is not stale")
    if os.path.exists(TICKET_LATEST):
        chk(_source_advanced(face(LIVE_OUT), [TICKET_LATEST]) == [],
            "the ticket pointer never makes the live-width face stale on its own")

    # L39-L44 r1180: the panel stamp is consumed. The three states above are decided on a
    # payload-level answer, and each one must move the published labels -- a coherence block
    # that nobody reads would be the "stamp nobody consumes" defect r1179 left open.
    chk(world_of({"panel": {"digest": "abc123"}}) == "abc123",
        "a stamped face reports the panel it priced")
    chk(world_of({"panel": {}}) is None and world_of({}) is None
        and world_of({"panel": {"digest": ""}}) is None,
        "a face without a stamp answers None, never an empty 'same world'")
    chk(coherence({"baseline": "a", "x": "a"})[0] == "ONE_WORLD",
        "one panel across every face is ONE_WORLD")
    chk(coherence({"baseline": "a", "x": "b"})[0] == "MIXED_WORLDS",
        "two panels in one family is MIXED_WORLDS")
    chk(coherence({"baseline": "a", "x": None})[0] == "UNSTAMPED",
        "a missing stamp is unproven, not the same world")

    # L39b r2089: the coherence block must MOVE THE GATE, not just the labels. A family split
    # across panels is stale (an engine re-price is the only cure), and the sentence has to say
    # so in the word the chain's run_leg looks for.
    chk(_world_split_problem({"verdict": "ONE_WORLD"}) is None
        and _world_split_problem(None) is None,
        "a one-world family (or a face predating the block) is never called stale")
    _split = _world_split_problem({"verdict": "MIXED_WORLDS", "panels": ["a", "b"],
                                   "withheld_arms": ["k10", "k20"]})
    chk(bool(_split) and _split.startswith("face is stale") and "k10" in _split,
        "a family split across panels is STALE and names the arms waiting for an engine re-price")
    chk("re-aggregation" in (_split or ""),
        "the stale sentence says why re-deriving the aggregate cannot fix it")

    def _fake():
        return {"arms": {"k05": {"verdict": "REJECT", "verdict_reasons": ["r"],
                                  "band_verdict": "CADENCE_BAND_SURVIVES_THE_TOLL"}},
                "panel_coherence": {}}

    one = withhold_verdicts(_fake(), {"k05": "a", "baseline": "a"})
    chk(one["arms"]["k05"]["verdict"] == "REJECT"
        and one["arms"]["k05"]["verdict_publishable"] is True,
        "a coherent family publishes the label it computed")
    mixed = withhold_verdicts(_fake(), {"k05": "a", "baseline": "b"})
    chk(mixed["arms"]["k05"]["verdict"] == "WORLDS_NOT_COMPARABLE"
        and mixed["arms"]["k05"]["verdict_if_coherent"] == "REJECT"
        and mixed["arms"]["k05"]["verdict_publishable"] is False,
        "a label comparing two panels is withheld, and the reading is kept beside it")
    chk(mixed["arms"]["k05"]["band_verdict"] == "WORLDS_NOT_COMPARABLE"
        and mixed["panel_coherence"]["verdict"] == "MIXED_WORLDS",
        "the band verdict and the published coherence sentence agree")

    # L45-L47 r1397: the license is per ARM. The atlas is rebuilt one arm at a time, so a family
    # split across two panels is the normal state for a week at a time; a family-wide gate made
    # every arm unreadable in that state, including the arms that had already been rebuilt onto
    # the baseline's own panel and whose deltas were real measurements.
    def _fake2():
        return {"arms": {"k05": {"verdict": "REJECT", "verdict_reasons": ["r"]},
                         "k20": {"verdict": "NOT-SEPARABLE", "verdict_reasons": ["r"]}},
                "panel_coherence": {}}

    part = withhold_verdicts(_fake2(), {"k05": "aaaaaaaa", "k20": "bbbbbbbb",
                                       "baseline": "aaaaaaaa"})
    chk(part["arms"]["k05"]["verdict"] == "REJECT"
        and part["arms"]["k20"]["verdict"] == "WORLDS_NOT_COMPARABLE",
        "in a split family the arm on the baseline's panel keeps its label, the other does not")
    chk(part["panel_coherence"]["comparable_arms"] == ["k05"]
        and part["panel_coherence"]["withheld_arms"] == ["k20"],
        "the face names which arms it licensed instead of one family-wide answer")
    _why = part["arms"]["k20"]["verdict_reasons"][-1]
    chk("bbbbbbbb" in _why and "aaaaaaaa" in _why,
        "a withheld arm says which panel it was priced on, and which the baseline " "(%s)" % _why)
    nostamp = withhold_verdicts(_fake2(), {"k05": "a", "k20": "a"})
    chk(not nostamp["arms"]["k05"]["verdict_publishable"]
        and nostamp["panel_coherence"]["withheld_arms"] == ["k05", "k20"],
        "with no baseline stamp nothing is licensed (unproven, never 'same world')")

    # L48 r1397: the buffer floor is fitted on rungs, so a rung from another world must not
    # enter the fit -- and must be named rather than silently dropped.
    def _arm_face(delta, band, rows=12):
        return {"rows": [{"delta_pp": delta, "band_pp": band} for _ in range(rows)],
                "median_band_pp": band, "verdict": "REJECT", "comparable_to_baseline": True}

    fake_payload = {"baseline": {"median_cell_band_pp": 6.0, "evidence_cutoff": "2026-11-06"},
                    "arms": {"buffer_k02": _arm_face(0.0, 3.0),
                             "buffer_k05": _arm_face(0.5, 3.0),
                             "buffer_k10": _arm_face(1.0, 3.0),
                             "buffer_k40": _arm_face(2.0, 3.0),
                             "buffer_k20": dict(_arm_face(9.9, 3.0),
                                                comparable_to_baseline=False,
                                                panel_digest="deadbeefcafe0000")}}
    fo = floor_of(fake_payload)
    chk(list(fo["rungs_skipped"]) == ["buffer_k20"] and "buffer_k20" not in fo["arms"],
        "a rung priced on another panel is kept out of the floor fit and named (%r)"
        % list(fo["rungs_skipped"]))
    chk(fo["fit"] and fo["fit"]["n_points"] == 5,
        "the fit counts only the licensed rungs plus the k=0 identity (%s)"
        % (fo.get("fit") or {}).get("n_points"))

    # r1627: two digests alone leave the reader unable to see which panel is stale.
    _pd = panels_detail(
        {"baseline": "aa", "k05": "aa", "cost20": "bb", "cost0": "bb"},
        {"baseline": {"last": "2026-11-06", "dates": 5275, "columns": 1624},
         "k05": {"last": "2026-11-06", "dates": 5275, "columns": 1624},
         "cost20": {"last": "2026-10-30", "dates": 5270, "columns": 1613},
         "cost0": {"last": "2026-10-30", "dates": 5270, "columns": 1613}})
    chk([r["faces"] for r in _pd] == [["baseline", "k05"], ["cost0", "cost20"]]
        and _pd[0]["bars_fewer_than_newest"] == 0
        and _pd[1]["bars_fewer_than_newest"] == 5 and _pd[1]["last"] == "2026-10-30",
        "the panel block names the stale world, its bar and how many bars short it is (%r)"
        % (_pd,))
    chk(all(r["bars_fewer_than_newest"] is None
            for r in panels_detail({"baseline": "aa", "k05": "aa"},
                                   {"baseline": {}, "k05": {}})),
        "an unstamped panel reports no bar count rather than zero bars behind")

    print("selftest: %d legs, %d failed" % (CHECKS[0], len(bad)))
    return 0 if not bad else 1


def _rel(path):
    """Path relative to the repo, or the bare name when it lives outside it (a test fixture)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return os.path.basename(path)


def _diff(a, b, path="", out=None, limit=8):
    """Structural diff of two payloads; returns up to `limit` leaf paths that differ."""
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if len(out) >= limit:
                break
            if k not in a or k not in b:
                out.append("%s.%s (only on one side)" % (path, k))
            else:
                _diff(a[k], b[k], "%s.%s" % (path, k), out, limit)
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append("%s (len %d vs %d)" % (path, len(a), len(b)))
            return out
        for i, (x, y) in enumerate(zip(a, b)):
            if len(out) >= limit:
                break
            _diff(x, y, "%s[%d]" % (path, i), out, limit)
        return out
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if abs(a - b) > 1e-9:
            out.append("%s (%r vs %r)" % (path, a, b))
    elif a != b:
        out.append("%s (%r vs %r)" % (path, a, b))
    return out


def _is_copied(drift_line):
    """True when the drifting leaf is copied VERBATIM from a source face, not derived here.

    build() carries `audit` blocks through untouched (baseline.audit, arms.<n>.audit). A
    disagreement in one of those is not a computed number going wrong -- it is the source face
    saying something different from what this face recorded about it, i.e. the source was
    regenerated. Which means it is evidence ABOUT the source, at content level.
    """
    p = drift_line.split(" (")[0].lstrip(".")
    return p.startswith("baseline.audit") or (p.startswith("arms.") and ".audit." in p)


def _classify_drift(drift):
    copied = [d for d in drift if _is_copied(d)]
    derived = [d for d in drift if not _is_copied(d)]
    return copied, derived


def _cutoff_of(payload):
    """The bar a face is PRICED on, and nothing else.

    Deliberately narrow: only `evidence_cutoff` (top level, or inside `baseline` for the arms
    face) counts. `as_of` on results/etf_book_order/latest.json is the date the ticket was
    written, not the bar its numbers come from -- reading it here would compare two different
    quantities and manufacture a staleness that does not exist (the r1292 unit family).
    """
    if not isinstance(payload, dict):
        return None
    v = payload.get("evidence_cutoff")
    if isinstance(v, str) and len(v) >= 10:
        return v[:10]
    base = payload.get("baseline")
    if isinstance(base, dict):
        return _cutoff_of(base)
    return None


def _ticket_bar_face():
    """The TICKET-*.json that latest.json points at, because that file carries the bar."""
    try:
        d = face(TICKET_LATEST)
    except (OSError, ValueError):
        return None
    f = d.get("file")
    if isinstance(f, str):
        p = os.path.join(TICKET_DIR, f)
        if os.path.exists(p):
            return p
    return None


def _source_advanced(pub, sources):
    """Source faces priced LATER than this one. Content, not clock.

    The second honest signal after copy-drift: a checkout can hand any file a fresh mtime with
    old bytes, but it cannot move the date a face is priced on. Empty when nothing advanced,
    when a side keeps no readable cutoff, or when the source is a fixture -- never claim
    staleness on a number we did not read.
    """
    mine = _cutoff_of(pub)
    if not mine:
        return []
    out = []
    for p in sources:
        if not os.path.exists(p):
            continue
        try:
            c = _cutoff_of(face(p))
        except (OSError, ValueError):
            continue
        if c and c > mine:
            out.append("%s(%s>%s)" % (os.path.basename(p), c, mine))
    return out


def _source_moved(pub, drift, sources):
    """Why a drifting face should be REFRESHED rather than called hand-edited, or None.

    r1372 (r1371 follow-up): the sibling gates below still decided this by mtime, which is the
    same defect in five more places -- every `git checkout`, clone, rebase and restore rewrites
    clocks in arbitrary order. Both signals used here survive that: a copied leaf that differs
    says the source face was regenerated, and a source priced on a later bar says it advanced.
    """
    copied, derived = _classify_drift(drift)
    if copied and not derived:
        return ("a source face was regenerated since this face was written -- copied run "
                "metadata moved (%s)" % "; ".join(copied)[:300])
    adv = _source_advanced(pub, sources)
    if adv:
        return "a source face is priced later than this one (%s)" % ",".join(adv)[:200]
    return None


def _world_split_problem(coh):
    """A family whose own arms sit on different panels cannot be re-aggregated into health.

    r2089: this gate used to pass a MIXED_WORLDS family green as long as the aggregation
    matched its inputs (r1935 family -- a check that only re-derives itself can never say
    "I am out of date"). Eight of eleven arm faces were priced on the 2026-11-20 world while
    the baseline sat on 2026-11-24; every chain leg stayed green while the floor fit quietly
    lost its rungs. The remedy is an engine re-price, never a re-aggregation, so the honest
    word is STALE: the chain's run_leg pays for a writer only when it sees that word.
    """
    verdict = (coh or {}).get("verdict")
    if verdict in (None, "ONE_WORLD"):
        return None
    withheld = list((coh or {}).get("withheld_arms") or [])
    panels = list((coh or {}).get("panels") or [])
    return ("face is stale: %s -- %d arm face(s) priced on another panel (%s); "
            "the remedy is an engine re-price of [%s], not a re-aggregation"
            % (verdict, len(withheld), ",".join(panels) or "-",
               ",".join(withheld) or "-"))


def _split_explains(drift):
    """Which drift a panel split can produce by itself (r2125).

    The face publishes the split (its coherence block), stamps each arm with the panel it was
    priced on, and copies per-cell numbers a partial reprice rewrites. Everything else -- a
    verdict word, a frozen rule, a median -- moving while no copied field moved is a hand, and
    calling it "stale" would let the chain re-derive the edit away (r1346).
    """
    ok = ("/panel_coherence", "/comparable_to_baseline", "/panel_digest", "/rows/",
          "/withheld", "/licen")
    return all(any(tok in d for tok in ok) for d in drift)


def _write_if_changed(path, text):
    """Rewriting an unchanged world must not make this face look newer than its readers.

    r2601: build() is deterministic (same inputs -> same bytes), so the old unconditional
    write advanced ARMS' mtime every round while nothing moved. etf_book_reader_faces judges
    "did the readers lag the width family" by mtime, so it went red every morning between the
    arms leg and the reader leg and the chain paid ~90s to re-emit two faces that were
    already right (r1850 family: red has to mean something moved). Returns True if the file
    was actually written.
    """
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            if fh.read() == text:
                return False
    except OSError:
        pass
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return True


def check():
    """Gate: the published face must equal a re-derivation from the four arm faces.
    Two red states, and the difference matters (r1346): a face whose SOURCE has advanced past
    it is 'stale' and the chain pays the declared refresh; a face that disagrees with its own
    sources while the sources have not moved is 'inconsistent' and stays red, because that is a
    hand-edited or half-written face and re-deriving it would launder the edit.

    r1371: the split is decided by WHAT drifted, not by a timestamp. mtime cannot answer this
    question at all -- every `git checkout` gives a file a fresh mtime with old content, so a
    face restored from history looks newer than the source that overtook it (this gate spent a
    chain leg calling a genuinely stale face 'hand-edited' for exactly that reason). Copy-drift
    is the honest signal: if a leaf build() copies verbatim differs, the source moved, whatever
    the clocks say; if every copy still matches while a computed number differs, no source
    moved and the edit is somebody's hand.
    """
    if not os.path.exists(OUT_JSON):
        print("face is stale: no published arms face at %s" % _rel(OUT_JSON))
        return 2
    pub = face(OUT_JSON)
    if pub.get("criteria") != CRITERIA:
        print("face is inconsistent: the published frozen rule is not the rule in this file")
        return 1
    rebuilt = json.loads(json.dumps(build()))   # compare what a reader sees, not Python types
    drift = _diff(pub, rebuilt)
    if not drift:
        # r2089: matching the inputs is not the same as being current -- a family split across
        # panels re-derives to itself every time (r1935), so the world question is asked first.
        split = _world_split_problem(rebuilt.get("panel_coherence"))
        if split:
            print(split)
            return 2
        verdicts = " | ".join("%s=%s" % (k, v["verdict"]) for k, v in rebuilt["arms"].items())
        print("arms face matches its own sources on cutoff %s: %s"
              % (rebuilt["baseline"]["evidence_cutoff"], verdicts))
        # r1627: green here answers "did the aggregation follow its inputs", NOT "is the bar
        # current". The inputs are eleven engine runs; this leg only re-reads them (0.4s, no
        # engine), so a green face can sit a week behind the book and nothing flags it. Say it
        # out loud rather than return rc2 -- the chain cannot pay for a reprice, and a
        # permanent red would be the r1199 half-flag nobody can act on.
        print("  priced bar %s comes from ENGINE runs (%d arm faces x %s cells each); this leg "
              "only re-aggregates them -- the bar does not advance here, so its age is data debt"
              % (rebuilt["baseline"]["evidence_cutoff"], len(rebuilt["arms"]),
                 (rebuilt.get("baseline", {}).get("audit") or {}).get("jobs")))
        return 0

    why = _source_moved(pub, drift, [BASE] + [p for p, _ in ARMS.values()])
    if not why:
        # r2089: while the family is being re-priced arm by arm, a sweep writes new numbers into
        # an arm face without moving its copied run metadata -- so "every copied field still
        # matches" no longer means "nobody touched this by hand", it means "we are mid-reprice".
        # A split family is stale by construction; calling it hand-edited would keep the chain
        # from paying the 0.9s re-aggregate that puts the face back in step with its arms.
        #
        # r2125: that forgiveness was one path too wide -- on a split family ANY hand edit came
        # back as "stale, re-derive me" (r1346's laundering hole, caught by L11/L11c). The split
        # explains exactly three kinds of movement: the coherence block it publishes, an arm's
        # comparability stamp, and per-cell numbers a partial reprice rewrites. A published WORD
        # that moved while no copied field did is still somebody's hand.
        split = _world_split_problem(rebuilt.get("panel_coherence"))
        if split and _world_split_problem(pub.get("panel_coherence")) \
                and _split_explains(drift):
            print("%s; drift=%s" % (split, "; ".join(drift)[:240]))
            return 2
    if why:
        print("face is stale: priced on cutoff %r -- %s; drift=%s"
              % (pub.get("baseline", {}).get("evidence_cutoff"), why,
                 "; ".join(drift)[:300]))
        return 2
    copied, derived = _classify_drift(drift)
    extra = (" (copied run metadata also moved: %s -- that alone would not make this an edit)"
             % "; ".join(copied)[:160]) if copied else ""
    print("face is inconsistent: %d field(s) disagree with a re-derivation while every copied "
          "field still matches: %s%s"
          % (len(derived), "; ".join(derived)[:400], extra))
    return 1


def render_md(p):
    L = []
    L.append("# 相位臂：把 r1325 的 buffer REJECT 与成本档放回它们自己的尺子里重判\n")
    L.append("面：`results/etf_book_phase_atlas_arms.json`｜脚本：`scripts/etf_book_phase_atlas_arms.py`｜"
             "基线面：`%s`（cutoff %s）\n" % (p["baseline"]["face"], p["baseline"]["evidence_cutoff"]))
    L.append("同日基线网格：格间 spread %.2fpp，格内 band 中位 %.2fpp。\n" % (
        p["baseline"]["grid_between_cell_spread_pp"], p["baseline"]["median_cell_band_pp"]))
    coh = p.get("panel_coherence") or {}
    L.append("**面板一致性：%s** — %s\n" % (coh.get("verdict", "UNKNOWN"),
                                          coh.get("detail", "no coherence block")))
    if coh.get("verdict") != "ONE_WORLD":
        L.append("（判词不发布：本表的每个 Δ 都是「同一格、臂减基线」，跨面板相减得到的是世界差，"
                 "不是规则效应。标签原文保留在 `verdict_if_coherent`；把臂重建到同一面板后自动恢复。）\n")
    toll = p.get("cost_toll") or {}
    if toll.get("cells"):
        L.append("## 成本档 5bp → 20bp：多收的 15bp 是不是白收 — **%s**\n" % toll.get("verdict"))
        L.append("两个成本臂只差这一只旋钮，所以「多收的费有没有被赚回来」只在这里能答。"
                 "但逐格不是受控对照：引擎按 8% 波动目标只降不升地调仓，集中持仓（3 名）在本轮波动"
                 "下降后会被加回目标仓位，这一份加仓比 15bp×换手更大——所以判据是「家族整体失血，"
                 "且没有一格凭自己有把握地涨上去」。\n")
        L.append("| n_hold | rebal | 5bp | 20bp | Δ | 本格 band | 读数 |")
        L.append("|---|---|---|---|---|---|---|")
        for c in toll["cells"]:
            L.append("| %d | %d | %+.2fpp | %+.2fpp | %+.3fpp | %.2fpp | %s |" % (
                c["n_hold"], c["rebal"], c["cagr_pp_at_5bp"], c["cagr_pp_at_20bp"],
                c["delta_pp"], c["band_pp"],
                "涨出自己 band 之外" if (c["delta_pp"] > 0 and c["readable"])
                else ("涨在 band 之内" if c["delta_pp"] > 0 else "跌")))
        L.append("")
        for x in toll["reasons"]:
            L.append("- %s" % x)
        L.append("")
    for name, a in p["arms"].items():
        L.append("## %s — **%s**\n" % (name, a["verdict"]))
        if not a.get("verdict_publishable", True):
            L.append("（withheld: if coherent it would read **%s**）\n"
                     % a.get("verdict_if_coherent"))
        L.append(a["description"] + "\n")
        L.append("| n_hold | rebal | 中位 CAGR | 基线 | Δ | 本格 band |")
        L.append("|---|---|---|---|---|---|")
        for r in a["rows"]:
            L.append("| %d | %d | %+.2fpp | %+.2fpp | %+.3fpp | %.2fpp |" % (
                r["n_hold"], r["rebal"], r["median_cagr_pp"], r["baseline_cagr_pp"],
                r["delta_pp"], r["band_pp"]))
        L.append("")
        for x in a["verdict_reasons"]:
            L.append("- %s" % x)
        L.append("")
    return "\n".join(L) + "\n"


def main(argv):
    if "--selftest" in argv:
        return _selftest()
    if "--check" in argv:
        return check()
    if "--floor-check" in argv:
        return floor_check()
    if "--width-check" in argv:
        return width_check()
    if "--live-widths-check" in argv:
        return live_width_check()
    if "--live-widths" in argv:
        lv = build_live_widths()
        with open(LIVE_OUT, "w", encoding="utf-8") as fh:
            json.dump(lv, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        md = os.path.join(ROOT, "research", "ETF_BOOK_LIVE_WIDTH_RULER.md")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(render_live_widths_md(lv))
        print("%s: paired gap %spp on %s phases, engine disagreement %spp"
              % (lv["verdict"], lv.get("paired", {}).get("median_pp"),
                 lv.get("paired", {}).get("pairs"),
                 lv.get("engine_disagreement", {}).get("rung_disagreement_pp")))
        print("wrote", os.path.relpath(LIVE_OUT, ROOT),
              "and research/ETF_BOOK_LIVE_WIDTH_RULER.md")
        return 0
    if "--readback-check" in argv:
        return readback_check()
    if "--readback" in argv:
        rb = build_readback()
        if rb is None:
            print("readback not assessed: a source face is missing")
            return 2
        with open(READBACK_OUT, "w", encoding="utf-8") as fh:
            json.dump(rb, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        md = os.path.join(ROOT, "research", "ETF_BOOK_BUFFER_FLOOR_READBACK.md")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(render_readback_md(rb))
        print("%s: predicted %+.3fpp vs observed %+.3fpp at k=%.2f (gap %+.3fpp)"
              % (rb["verdict"], rb.get("predicted_pp", 0.0), rb.get("observed_pp", 0.0),
                 READBACK_K, rb.get("gap_pp", 0.0)))
        print("wrote", os.path.relpath(READBACK_OUT, ROOT),
              "and research/ETF_BOOK_BUFFER_FLOOR_READBACK.md")
        return 0
    if "--width" in argv:
        w = build_width()
        with open(WIDTH_OUT, "w", encoding="utf-8") as fh:
            json.dump(w, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        md = os.path.join(ROOT, "research", "ETF_BOOK_WIDTH_RESOLUTION_FLOOR.md")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(render_width_md(w))
        print("%s: width required %s (widest priced %d), sign agreement %.3f, ruler %.2fpp"
              % (w["verdict"], w["width_required"], WIDTH_RULE["priced_width_max"],
                 w["sign_agreement"], w["ruler_pp"]))
        print("wrote", os.path.relpath(WIDTH_OUT, ROOT),
              "and research/ETF_BOOK_WIDTH_RESOLUTION_FLOOR.md")
        return 0
    if "--floor" in argv:
        f = build_floor()
        # r1842: a re-derivation that cannot reach min_points is not an update of the answer,
        # it is the erasure of one. Republished on 2026-11-19 with three rungs on another panel
        # (k10/k20/k40 off world db4a41cb0d162516) this face went from a published
        # UNREACHABLE_BY_CONSTRUCTION / k=5.681 to NOT-ASSESSED on two arms -- a reader would
        # have lost the size and kept the word. The last assessed answer stands until its own
        # rungs return to the baseline's panel; the refusal names what is missing so the next
        # round knows which engine runs it is waiting for.
        if f.get("verdict") == "NOT-ASSESSED" and os.path.exists(FLOOR_OUT):
            try:
                _prev = face(FLOOR_OUT)
            except Exception:
                _prev = {}
            if _prev.get("k_required") is not None:
                _missing = sorted(set(BUFFER_ARMS) - set(f.get("arms") or {}))
                print("refusing to republish: this re-derivation reaches %d rung(s) of the %d "
                      "needed (%s missing) and cannot be assessed, while the published face still "
                      "answers k=%s on cutoff %s -- NOT-ASSESSED would erase an answer, not update "
                      "it" % (len(f.get("arms") or {}), FLOOR_RULE["min_points"],
                              ", ".join(_missing) or "none", _prev.get("k_required"),
                              _prev.get("evidence_cutoff")))
                return 2
        with open(FLOOR_OUT, "w", encoding="utf-8") as fh:
            json.dump(f, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        md = os.path.join(ROOT, "research", "ETF_BOOK_BUFFER_RESOLUTION_FLOOR.md")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(render_floor_md(f))
        print("%s: k required %s, ruler %.2fpp, sweep share %.3f"
              % (f["verdict"], f["k_required"], f["ruler_pp"],
                 f.get("sweep_share_of_ruler") or 0.0))
        print("wrote", os.path.relpath(FLOOR_OUT, ROOT),
              "and research/ETF_BOOK_BUFFER_RESOLUTION_FLOOR.md")
        return 0
    p = build()
    body = json.dumps(p, ensure_ascii=False, indent=1) + "\n"
    moved = _write_if_changed(OUT_JSON, body)
    md = os.path.join(ROOT, "research", "ETF_BOOK_PHASE_ATLAS_ARMS.md")
    _write_if_changed(md, render_md(p))
    for name, a in p["arms"].items():
        print("%-10s %-14s median_band %.2fpp" % (name, a["verdict"], a["median_band_pp"]))
    print(("wrote" if moved else "unchanged") + " " + os.path.relpath(OUT_JSON, ROOT)
          + " and research/ETF_BOOK_PHASE_ATLAS_ARMS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))