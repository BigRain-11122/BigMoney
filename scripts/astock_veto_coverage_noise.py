#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""What a 75%-written panel does to the residual veto list.

Why this face exists
--------------------
`results/astock_resid_veto_layer.json` publishes a verdict (`VETO_ADDS_VALUE`)
that is estimated on a cross-section which currently covers 3,904 of 5,184
names (75.3%).  Every name without a bar on 2026-12-04 is simply absent from the
score, from the ranking, and therefore from the veto.  The face never says what
that absence costs.

Three questions, all cheap and deterministic on one date:

  A  the arithmetic of a short cross-section
     the veto removes 20% *of the names it can see*, which is
     `20% * coverage` of the pool it claims to cover.  Today that is 15.1%.
     The 1,280 names with no bar are not "not bad" -- they are unmeasured.

  B  how much of the list is just "who happened to be in the sample"
     draw the same coverage at random on the last well-covered day -- the only
     day where the names missing today still have a score -- recompute the rank,
     and compare the top-20% list to the full one.  This is the noise floor: if a
     random 24.7% hole moves the list a lot, the published list cannot be read as
     more precise than that; if it barely moves it, the list is stable to *random*
     absence and the real question is whether today's absence is random.

  C  is today's absence random?
     take the last calendar day the panel priced >=95% of names (`t_ref`) and
     compare the reference residual percentile of the names that are MISSING
     today against the ones that are PRESENT today.  If the missing names sit
     materially higher in the reference residual distribution, the hole hides
     bad names -> the veto is biased toward keeping them.  If the two
     distributions match, the hole is approximately random absence and the only
     cost is the 4.9pp of drop share that no one applies.

Design (frozen here, not tuned on results)
------------------------------------------
* the score is imported, never reimplemented: `astock_resid_veto_layer.
  score_slice` is the single implementation of eligibility + residual.
* the reference day is the last day with coverage >= REF_COVERAGE, chosen by a
  rule, not by looking at results.
* the comparison in C is a difference of means of rank01 (uniform on [0,1) when
  the two groups are exchangeable) with a Welch standard error; the verdict
  needs |t| >= 2.
* random draws are seeded (SEED) so the noise floor is reproducible.

Usage
-----
    python scripts/astock_veto_coverage_noise.py run
    python scripts/astock_veto_coverage_noise.py check
    python scripts/astock_veto_coverage_noise.py selftest

Chain contract (r1850/r1934)
----------------------------
`check` answers only "is my published face a reading of the CURRENT upstream?"
and it must be cheap -- it reads two JSON faces and never loads the panel:

  * drift (my cutoff != veto face cutoff)              -> "STALE", rc 3
    the chain pays the rebuild on that word, and only on that word.
  * same bar but a different count of priced names     -> rc 1
    that is a contradiction between two faces on one bar, not age; rebuilding
    would hide it (r2217/r1935).
  * my face absent, or the upstream absent             -> "face missing", rc 3
    "I cannot compare" is not "clean" (r1311/r1861).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import astock_resid_reversal_probe as P  # noqa: E402
import astock_resid_veto_layer as V  # noqa: E402
from astock_resid_reversal_probe import rank01  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "astock_veto_coverage_noise.json")

REF_COVERAGE = 0.95   # a reference day must price this share of the universe
DRAWS = 200           # random-hole draws for the noise floor
SEED = 20261205
VETO_SHARE = 0.20     # frozen in the veto face (q < 4 of 5)
# r2562: the upstream publishes exactly three status words -- "orderable" and
# "no_eligible_names" are SETTLED readings of a finished bar, only
# "unsettled_panel" means names are still arriving.  Treating every word other
# than "ok" as "still being written" put a false sentence on a settled face
# (2026-12-07: the face printed "the bar is still being written" while the
# upstream said "orderable").
UNSETTLED_STATUS = "unsettled_panel"

# r2840: my own face records the share of the universe it could price
# (`a_arithmetic.coverage`).  A count taken on a 20%-priced bar is a reading of
# a bar that was still being written, not a second opinion about a finished one
# -- so a mismatch against a settled upstream is STALE, not CHECK FAILED.  Only
# a mismatch on a bar I could see almost whole is a contradiction of two counts
# (r2475: a red the chain can never heal is a red nobody owns).
SETTLED_COVERAGE = 0.98
# A count gap this small cannot move any reading the face publishes: the veto
# list is VETO_SHARE of the pool, so k names of gap shift it by VETO_SHARE*k,
# and k <= TAIL_GAP keeps that below one name.  Derived from the face's own
# arithmetic, not from a result (r2840).
TAIL_GAP = int(1.0 / VETO_SHARE) - 1


def last_reference_day(close, universe, coverage=REF_COVERAGE):
    """Last row index t with >= `coverage` of the universe priced.

    Returns (t or None, share_at_t).  Scanned backwards from the end; a row can
    exist for the whole calendar while only a sliver of names has a bar (r2379),
    so coverage -- not the calendar -- is the test.
    """
    n = int(np.count_nonzero(universe))
    if n == 0:
        return None, 0.0
    finite = np.isfinite(close[:, universe])
    for t in range(close.shape[0] - 1, -1, -1):
        share = float(np.count_nonzero(finite[t])) / n
        if share >= coverage:
            return t, share
    return None, 0.0


def welch(a, b):
    """Difference of means with Welch standard error; t is None if undefined."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    if len(a) < 2 or len(b) < 2:
        return {"n_a": int(len(a)), "n_b": int(len(b)), "mean_a": None,
                "mean_b": None, "diff": None, "se": None, "t": None}
    diff = float(a.mean() - b.mean())
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return {"n_a": int(len(a)), "n_b": int(len(b)),
            "mean_a": float(a.mean()), "mean_b": float(b.mean()),
            "diff": diff, "se": se, "t": (diff / se) if se > 0 else None}


def noise_floor_for_keep(resid, keep_n, draws=DRAWS, seed=SEED, share=VETO_SHARE):
    """Noise floor with an explicit keep size (n_have_scale names from n visible)."""
    n = len(resid)
    keep = int(min(keep_n, n))
    if keep < 60:
        return {"draws": 0, "keep": keep, "jaccard": None, "reason": "too_few_kept"}
    # open the veto on the full visible cross-section: what the face publishes
    base_k = int(max(1, round(n * share)))
    base = set(np.argsort(-resid)[:base_k].tolist())
    rng = np.random.default_rng(seed)
    jac, recall = [], []
    for _ in range(draws):
        pick = rng.choice(n, size=keep, replace=False)
        sub = resid[pick]
        kk = int(max(1, round(keep * share)))
        chosen = set(pick[np.argsort(-sub)[:kk]].tolist())
        inter = len(chosen & base)
        union = len(chosen | base)
        jac.append(inter / union if union else 1.0)
        recall.append(inter / len(base) if base else 1.0)
    return {
        "draws": draws,
        "keep": keep,
        "full_list": len(base),
        "jaccard_median": float(np.median(jac)),
        "jaccard_p10": float(np.percentile(jac, 10)),
        "recall_median": float(np.median(recall)),
    }


def build(dates, symbols, close, amount, shares):
    rets = P.daily_returns(close)
    mkt = P.market_return(rets)
    univ = V.universe_mask(close)
    t = len(dates) - 1

    idx, resid, q, _ = V.score_slice(t, close, amount, shares, rets, mkt, need_forward=False)
    if resid is None:
        return {"as_of": dates[t], "status": "no_eligible_names"}

    have = np.isfinite(close[t])
    present = univ & have
    missing = univ & ~have
    n_univ = int(np.count_nonzero(univ))
    n_present = int(np.count_nonzero(present))
    n_missing = int(np.count_nonzero(missing))
    coverage = n_present / float(n_univ) if n_univ else 0.0

    veto_n = int(round(len(idx) * VETO_SHARE))
    a_block = {
        "universe": n_univ,
        "priced_today": n_present,
        "missing_today": n_missing,
        "coverage": coverage,
        "eligible_scored": int(len(idx)),
        "veto_list_size": veto_n,
        "veto_share_of_universe": veto_n / float(n_univ) if n_univ else None,
        "veto_share_claimed": VETO_SHARE,
        "drop_share_shortfall_pp": (VETO_SHARE - veto_n / float(n_univ)) * 100.0 if n_univ else None,
    }

    # --- B / C: the reference day is where the hole can actually be simulated --
    # A random hole cannot be drawn on today's score: the missing names have no
    # score to remove.  So both the noise floor and the "is it random" test live
    # on the last day the panel priced (almost) everything, with the subsample
    # sized to today's coverage.
    t_ref, ref_share = last_reference_day(close, univ)
    b_block = {"reference_day": None, "keep": 0}
    c_block = {"reference_day": None, "reference_coverage": ref_share}
    if t_ref is not None:
        ridx, rresid, rq, _ = V.score_slice(t_ref, close, amount, shares, rets, mkt,
                                            need_forward=False)
        if rresid is not None:
            keep = int(round(len(ridx) * coverage))
            b_block = noise_floor_for_keep(rresid, keep_n=keep)
            b_block["reference_day"] = dates[t_ref]
            b_block["reference_eligible"] = int(len(ridx))
            b_block["keep_share"] = keep / float(len(ridx))
            pct = rank01(rresid)          # uniform on ~[0,1) if exchangeable
            present_today = have[ridx]    # priced today vs missing today
            c_block = {
                "reference_day": dates[t_ref],
                "reference_coverage": ref_share,
                "reference_eligible": int(len(ridx)),
                "missing_vs_present": welch(pct[~present_today], pct[present_today]),
                "missing_share_of_reference": float(np.mean(~present_today)),
                # how many of today's missing names were in the reference top 20%
                "missing_in_reference_top20pct": int(
                    np.count_nonzero((~present_today) & (rq >= 4))),
                "present_in_reference_top20pct": int(
                    np.count_nonzero(present_today & (rq >= 4))),
            }
    return {"as_of": dates[t], "status": "ok", "a_arithmetic": a_block,
            "b_noise_floor": b_block, "c_is_absence_random": c_block}


def judge(face):
    """One word over the three blocks; None if the face did not build."""
    if face.get("status") != "ok":
        return "NO_FACE", "the score could not be built on this bar"
    c = face["c_is_absence_random"]
    diff = c.get("missing_vs_present", {}).get("diff")
    t = c.get("missing_vs_present", {}).get("t")
    if diff is None or t is None:
        return "UNMEASURABLE", "no well-covered reference day to compare the hole against"
    if t >= 2.0 and diff > 0:
        return "HOLE_HIDES_BAD_NAMES", (
            "names missing today sit %.3f higher in the reference residual "
            "distribution (t=%.2f): the veto is measured on the better half" % (diff, t))
    if t <= -2.0 and diff < 0:
        return "HOLE_HIDES_GOOD_NAMES", (
            "names missing today sit %.3f lower in the reference residual "
            "distribution (t=%.2f): the hole costs drop share, not book quality" % (diff, t))
    return "HOLE_LOOKS_RANDOM", (
        "missing and present names are exchangeable on the reference day "
        "(diff %.3f, t=%s)" % (diff, "n/a" if t is None else "%.2f" % t))


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def check(noise_path=None, veto_path=None):
    """Cheap drift probe: is the published face a reading of the current upstream?

    Returns (rc, words).  rc 3 = the chain should pay the rebuild (STALE or a
    face is missing); rc 1 = two faces contradict each other on one bar, which a
    rebuild would paper over; rc 0 = the published face reads the same bar the
    upstream just read.
    """
    noise_path = noise_path or OUT
    veto_path = veto_path or getattr(V, "OUT", None)
    mine = _load_json(noise_path)
    if mine is None:
        return 3, "face missing: %s (no published coverage-noise face)" % (
            os.path.basename(noise_path),)
    if not veto_path:
        return 3, "face missing: upstream veto face path unknown"
    up = _load_json(veto_path)
    if up is None:
        return 3, "face missing: upstream %s (cannot say whether I am stale)" % (
            os.path.basename(veto_path),)

    my_cut = mine.get("evidence_cutoff")
    up_cut = up.get("evidence_cutoff")
    if my_cut is None:
        return 3, "STALE: my face carries no evidence_cutoff (unreadable date)"
    if my_cut != up_cut:
        return 3, ("STALE: noise face priced %s, veto face priced %s -- "
                   "the upstream advanced, my readings describe the old bar"
                   % (my_cut, up_cut))

    # Same bar.  Both faces scored the same panel on it, so the same quantity
    # must agree -- and it has to be the SAME quantity: my `priced_today` is
    # "names with a bar today" (3904) while the veto face publishes
    # `current.eligible` (3809), which is `eligible_scored` after the eligibility
    # filter.  Comparing those two would manufacture a 95-name contradiction out
    # of a definition (E238, the denominator contains the numerator).
    mine_n = (mine.get("a_arithmetic") or {}).get("eligible_scored")
    up_n = (up.get("current") or {}).get("eligible")
    status = (up.get("current") or {}).get("status")
    if mine_n is not None and up_n is not None and int(mine_n) != int(up_n):
        # r2536: a mismatch on a bar the upstream itself calls unsettled is a
        # RACE, not a contradiction -- names keep arriving while the bar is
        # written, so whichever of us read first scored fewer.  Calling that
        # rc1 makes a red no one can repair (r2475: a check that never says
        # STALE can never be healed by the chain); the honest word is STALE.
        if status == UNSETTLED_STATUS:
            return 3, ("STALE: on %s I scored %d eligible names, the veto face "
                       "scored %d, and the upstream says %s -- one of us read "
                       "the bar while it was still being written; re-read when "
                       "it settles" % (my_cut, int(mine_n), int(up_n), status))
        # r2840: my own face records how much of the universe it could price.
        # At 20% coverage the bar was still being written when I read it, so my
        # count is a partial read, not a second opinion about a finished bar.
        cov = (mine.get("a_arithmetic") or {}).get("coverage")
        if cov is not None and float(cov) < SETTLED_COVERAGE:
            return 3, ("STALE: on %s I scored %d eligible names at %.1f%% coverage "
                       "(the bar was still being written when I read it); the veto "
                       "face now scores %d -- rebuild pays for the settled bar"
                       % (my_cut, int(mine_n), 100.0 * float(cov), int(up_n)))
        # r2840: a gap smaller than one name of the published list cannot move
        # any reading this face publishes -- the list is VETO_SHARE of the pool,
        # so k names of count gap shift it by VETO_SHARE*k, and k <= TAIL_GAP
        # keeps that under one name.  Those are the bar's last arriving names,
        # not two different quantities; the counts are printed either way.
        if abs(int(mine_n) - int(up_n)) <= TAIL_GAP:
            tail_note = (" [tail: I score %d, the veto face %d -- %d name(s), "
                         "under the list's own granularity]"
                         % (int(mine_n), int(up_n), abs(int(mine_n) - int(up_n))))
        else:
            tail_note = ""
            return 1, ("CHECK FAILED: on %s I scored %d eligible names but the veto "
                       "face scored %d -- same bar, two counts (rebuilding would "
                       "hide it)" % (my_cut, int(mine_n), int(up_n)))
    else:
        tail_note = ""

    # An unsettled panel is not my drift, but it is the reader's problem: the
    # face is a reading of a bar the upstream itself marks unsettled (r2479's
    # gate).  Say so in the words rather than passing a clean OK (r1861).
    status = (up.get("current") or {}).get("status")
    note = ""
    if status and status != "ok":
        if status == UNSETTLED_STATUS:
            note = " [upstream self-reports %s: the bar is still being written]" % status
        else:
            # r2562: "orderable" / "no_eligible_names" are settled readings --
            # naming the word is honest, calling the bar unfinished is not.
            note = " [upstream self-reports %s (a settled word, not an unfinished bar)]" % status
    return 0, ("OK cutoff %s == veto face cutoff, eligible names %s agree%s%s"
               % (my_cut, "n/a" if mine_n is None else int(mine_n), note, tail_note))


def selftest() -> int:
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    close = np.array([
        [1.0, 1.0, 1.0, 1.0, 1.0, np.nan],
        [1.1, 1.1, 1.1, 1.1, 1.1, 1.1],
        [1.2, 1.2, 1.2, 1.2, np.nan, np.nan],
        [1.3, 1.3, 1.3, np.nan, np.nan, np.nan],
    ])
    univ = np.array([True, True, True, True, True, True])
    t, share = last_reference_day(close, univ, coverage=0.99)
    leg("reference day skips rows missing any name", t == 1)
    leg("reference coverage is reported", abs(share - 1.0) < 1e-12)
    t2, _ = last_reference_day(close, univ, coverage=0.5)
    leg("a looser coverage walks forward", t2 == 3)
    t3, _ = last_reference_day(np.full((3, 2), np.nan), np.array([True, True]), 0.5)
    leg("an empty panel has no reference day", t3 is None)

    a = [0.1, 0.2, 0.3, 0.4]
    b = [0.1, 0.2, 0.3, 0.4]
    w = welch(a, b)
    leg("equal groups give zero difference", w["diff"] == 0.0)
    flat = welch([0.5, 0.5], [0.5, 0.5])
    leg("a zero-variance difference has no t", flat["t"] is None)
    w2 = welch([0.9, 0.95, 0.85], [0.1, 0.15, 0.05])
    leg("a cleanly separated pair is loud", w2["t"] is not None and w2["t"] > 5)

    rng = np.random.default_rng(7)
    resid = rng.normal(size=1000)
    nf_full = noise_floor_for_keep(resid, keep_n=1000, draws=20)
    leg("keeping every name reproduces the list", nf_full["jaccard_median"] == 1.0)
    nf = noise_floor_for_keep(resid, keep_n=750, draws=60)
    leg("a random hole leaves the list mostly intact",
        0.5 < nf["jaccard_median"] <= 1.0)
    leg("the p10 is not better than the median", nf["jaccard_p10"] <= nf["jaccard_median"])
    tiny = noise_floor_for_keep(resid, keep_n=10, draws=5)
    leg("too few kept names refuses rather than guesses", tiny.get("reason") == "too_few_kept")

    face_ok = {"status": "ok", "c_is_absence_random": {
        "missing_vs_present": {"diff": 0.08, "t": 3.1}}}
    leg("a loud positive gap reads as hidden bad names",
        judge(face_ok)[0] == "HOLE_HIDES_BAD_NAMES")
    face_flat = {"status": "ok", "c_is_absence_random": {
        "missing_vs_present": {"diff": 0.005, "t": 0.4}}}
    leg("a quiet gap reads as random absence",
        judge(face_flat)[0] == "HOLE_LOOKS_RANDOM")
    face_none = {"status": "ok", "c_is_absence_random": {
        "missing_vs_present": {"diff": None, "t": None}}}
    leg("an unmeasurable gap is not called random",
        judge(face_none)[0] == "UNMEASURABLE")

    # Behaviour legs: the gate must be shown to speak, on inputs where the
    # answer is known (r1282).  Each drives the real check() on temp files.
    def _write(d, name, payload):
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return path

    def _up(cut, n, status="ok"):
        return {"evidence_cutoff": cut, "current": {"eligible": n, "status": status}}

    def _mine(cut, n, priced=None, coverage=None):
        out = {"evidence_cutoff": cut,
               "a_arithmetic": {"eligible_scored": n,
                                "priced_today": n if priced is None else priced}}
        if coverage is not None:
            out["a_arithmetic"]["coverage"] = coverage
        return out

    with tempfile.TemporaryDirectory() as d:
        rc, w = check(os.path.join(d, "absent.json"), _write(d, "u.json", _up("2026-12-04", 10)))
        leg("an unpublished face is STALE-worthy, not clean", rc == 3 and "face missing" in w)
        rc, w = check(_write(d, "m.json", _mine("2026-12-04", 10)), os.path.join(d, "absent.json"))
        leg("a missing upstream cannot be called consistent", rc == 3 and "face missing" in w)
        rc, w = check(_write(d, "m2.json", _mine("2026-12-03", 10)), _write(d, "u2.json", _up("2026-12-04", 10)))
        leg("an older cutoff says STALE in so many words", rc == 3 and w.startswith("STALE"))
        rc, w = check(_write(d, "m3.json", _mine("2026-12-04", 10)), _write(d, "u3.json", _up("2026-12-04", 10)))
        leg("the same bar with the same count is OK", rc == 0 and w.startswith("OK"))
        rc, w = check(_write(d, "m4.json", _mine("2026-12-04", 10 + TAIL_GAP + 5)),
                      _write(d, "u4.json", _up("2026-12-04", 10)))
        leg("one bar, two counts is a FAILED check not a stale face",
            rc == 1 and "CHECK FAILED" in w and "STALE" not in w)
        # The trap this leg exists for: "names with a bar today" (3904) and
        # "eligible names" (3809) are two different quantities on the same bar.
        # If the comparison ever drifts back to the wrong one, this goes red.
        rc, w = check(_write(d, "m5.json", _mine("2026-12-04", 10, priced=95)),
                      _write(d, "u5.json", _up("2026-12-04", 10)))
        leg("a bigger 'priced today' does not contradict 'eligible'", rc == 0)
        rc, w = check(_write(d, "m6.json", _mine("2026-12-04", 10)),
                      _write(d, "u6.json", _up("2026-12-04", 10, status="unsettled_panel")))
        leg("an unsettled upstream still reads OK but says so in the words",
            rc == 0 and "unsettled_panel" in w)
        # r2536: a count gap on a bar the upstream calls unsettled is a race with
        # a moving bar, not a contradiction -- and it must be STALE, not a red
        # the chain can never clear (r2475).
        rc, w = check(_write(d, "m7.json", _mine("2026-12-04", 5001)),
                      _write(d, "u7.json", _up("2026-12-04", 4959,
                                               status="unsettled_panel")))
        leg("a count gap on a still-written bar says STALE, not FAILED",
            rc == 3 and w.startswith("STALE") and "unsettled_panel" in w)
        rc, w = check(_write(d, "m8.json", _mine("2026-12-04", 5001)),
                      _write(d, "u8.json", _up("2026-12-04", 4959)))
        leg("the same gap on a settled bar is still a FAILED check",
            rc == 1 and "CHECK FAILED" in w)
        # r2562: "orderable" is a settled word.  It must not make this face call
        # a finished bar unfinished (the false sentence the live face printed on
        # 2026-12-07), and it must not buy a count gap the STALE escape.
        rc, w = check(_write(d, "m9.json", _mine("2026-12-04", 10)),
                      _write(d, "u9.json", _up("2026-12-04", 10, status="orderable")))
        leg("a settled non-ok word reads OK without claiming the bar is unfinished",
            rc == 0 and "orderable" in w and "still being written" not in w)
        rc, w = check(_write(d, "m10.json", _mine("2026-12-04", 5001)),
                      _write(d, "u10.json", _up("2026-12-04", 4959, status="orderable")))
        leg("a count gap under a settled word is a FAILED check, not STALE",
            rc == 1 and "CHECK FAILED" in w and "STALE" not in w)
        # r2840: my own coverage says whether I read a finished bar at all.  At
        # 20% the count is a partial read -> STALE (the chain can heal it); at
        # 99% the same gap is a real contradiction of two counts on one bar.
        rc, w = check(_write(d, "m11.json", _mine("2026-12-04", 1030, coverage=0.2036)),
                      _write(d, "u11.json", _up("2026-12-04", 4996, status="orderable")))
        leg("a count taken at 20% coverage says STALE, not FAILED",
            rc == 3 and w.startswith("STALE") and "20.4%" in w)
        rc, w = check(_write(d, "m12.json", _mine("2026-12-04", 4990, coverage=0.99)),
                      _write(d, "u12.json", _up("2026-12-04", 4996, status="orderable")))
        leg("a count taken at 99% coverage keeps the FAILED word",
            rc == 1 and "CHECK FAILED" in w)
        rc, w = check(_write(d, "m13.json", _mine("2026-12-04", 10)),
                      _write(d, "u13.json", _up("2026-12-04", 10)))
        leg("a face with no coverage reading still passes when counts agree",
            rc == 0 and w.startswith("OK"))
        # r2840: a gap under the list's own granularity is the bar's last names,
        # and the counts are printed; one name more is a contradiction again.
        rc, w = check(_write(d, "m14.json", _mine("2026-12-04", 4997, coverage=0.9988)),
                      _write(d, "u14.json", _up("2026-12-04", 4996, status="orderable")))
        leg("a one-name gap at settled coverage reads OK and prints both counts",
            rc == 0 and "4997" in w and "4996" in w and "tail" in w)
        rc, w = check(_write(d, "m15.json", _mine("2026-12-04", 4996 + TAIL_GAP + 1,
                                                  coverage=0.9988)),
                      _write(d, "u15.json", _up("2026-12-04", 4996, status="orderable")))
        leg("one name past the tail is a FAILED check again",
            rc == 1 and "CHECK FAILED" in w)

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print(("PASS " if ok else "FAIL ") + name)
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        rc, words = check()
        print(words)
        return rc
    if args.cmd != "run":
        ap.error("unknown command: %s" % args.cmd)

    dates, symbols, close, amount, shares = P.load_panel()
    face = build(dates, symbols, close, amount, shares)
    verdict, why = judge(face)
    face = dict(face)
    # Carry the upstream's own words about this bar.  A verdict like
    # HOLE_LOOKS_RANDOM is about the list a reader would USE today, and today's
    # cross-section is only 75% written -- the veto face already says
    # `current.status = unsettled_panel`; repeating it here is what stops this
    # face being read as "the list is fine" (r2482's own finding, r2479's gate).
    upstream = _load_json(getattr(V, "OUT", "") or "") or {}
    face.update({
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": face.get("as_of"),
        "upstream_status": (upstream.get("current") or {}).get("status"),
        "machine": V._machine(),
        "kind": "astock_veto_coverage_noise",
        "verdict": verdict,
        "verdict_reason": why,
        "spec": {"veto_share": VETO_SHARE, "draws": DRAWS, "seed": SEED,
                 "ref_coverage": REF_COVERAGE,
                 "score_source": "astock_resid_veto_layer.score_slice"},
    })
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    a = face.get("a_arithmetic", {})
    b = face.get("b_noise_floor", {})
    print("as_of %s  coverage %.1f%% (%d/%d)  veto %d names = %.1f%% of universe" % (
        face.get("as_of"), 100 * a.get("coverage", 0), a.get("priced_today", 0),
        a.get("universe", 0), a.get("veto_list_size", 0),
        100 * (a.get("veto_share_of_universe") or 0)))
    print("random-hole noise floor: jaccard median %s p10 %s (keep %s of %s)" % (
        b.get("jaccard_median"), b.get("jaccard_p10"), b.get("keep"), a.get("priced_today")))
    c = face.get("c_is_absence_random", {})
    print("reference %s (cov %.3f): %s" % (
        c.get("reference_day"), c.get("reference_coverage") or 0,
        c.get("missing_vs_present")))
    print("%s: %s" % (verdict, why))
    if face.get("upstream_status"):
        if face["upstream_status"] == UNSETTLED_STATUS:
            print("upstream veto face self-reports %s -- this reads a bar still being "
                  "written, not a finished cross-section" % face["upstream_status"])
        else:
            print("upstream veto face self-reports %s (a settled word: the bar this "
                  "reads is finished, only the count comparison above decides)"
                  % face["upstream_status"])
    print("-> %s" % OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
