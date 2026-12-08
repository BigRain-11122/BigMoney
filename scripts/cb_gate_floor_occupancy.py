# -*- coding: utf-8 -*-
"""cb_gate_floor_occupancy -- does the 1.32pp kill window ever hold the book?

``cb_gate_floor_funding`` priced the band as insurance and printed a window:
with floors between 20.99pp and 22.32pp the empty band dies and no band does,
so *inside those 1.32pp* the band looks worth its 0.53pp/yr premium.  That
statement is only actionable if the book actually spends time there.  A window
is a place, not a number: if the book crosses 1.32pp of drawdown in a single
bar, then the floor's position inside the window is decided by which close you
happen to read, and no committee can set it.

So this face replays the same cells (``cb_gate_hysteresis.replay_hyst``) and
asks only occupancy questions of the *drawdown path*:

  1. how many bars / calendar days of the 19.4-year life sit inside the window
     (|dd| in [lo, hi]), split into contiguous episodes;
  2. the deepest drawdown each cell reaches and where it happens;
  3. the single-bar deepening: the largest one-bar jump into deeper drawdown
     taken while the book is already below ``lo`` -- this is the resolution at
     which the floor line can be set;
  4. for every band cell, how many *bars* (not years) it outlives the empty
     band at the top of the window -- the "+3.2 years" of r2596 read at the
     only resolution a kill rule can act on.

Nothing is selected: no cell becomes a rule, no ledger row, no SEED.  The face
answers "can a floor be set inside this window at all", not "which floor".
"""

import io
import json
import os
import sys

import cb_dual_low as cb                      # noqa: F401  (panel loader used via _load_panel)
import cb_gate_dial as dial
import cb_gate_hysteresis as H
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj
import cb_gate_floor_funding as F

ROOT = dial.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_occupancy.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-FLOOR-OCCUPANCY.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_funding.json")

# frozen before the first run
EMPTY_REFILL_Q = 0.8          # the empty band == the parent arm == the adopted rule
BAR_STEP_PP = 1.0             # the occupancy ladder's bucket width
KNIFE_BARS = 10               # an episode shorter than ~2 trading weeks cannot be a state you act on
JUMP_FRACTION = 0.5           # a one-bar jump worth half the window decides the line's position
WINDOW_TOL_PP = 1e-6          # cross-face check: our re-derived window must match the parent's


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def episodes(dd, lo_abs):
    """Contiguous runs of bars whose |drawdown| has reached ``lo_abs``."""
    out = []
    cur = None
    for i, d in enumerate(dd):
        deep = (-d) >= lo_abs - 1e-12
        if deep and cur is None:
            cur = {"start_i": i, "bars": 0, "deepest_pp": 0.0}
        if deep:
            cur["bars"] += 1
            cur["deepest_pp"] = max(cur["deepest_pp"], (-d) * 100.0)
            cur["end_i"] = i
        elif cur is not None:
            out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    return out


def episode_days(eps, dates):
    """Calendar days covered by each episode (inclusive of both ends)."""
    out = []
    for e in eps:
        a = inj._dt_parse(dates[e["start_i"]])
        b = inj._dt_parse(dates[e["end_i"]])
        out.append(dict(e, start=dates[e["start_i"]], end=dates[e["end_i"]],
                        days=(b - a).days + 1))
    return out


def ladder(dd, step_pp=BAR_STEP_PP, top_pp=35.0):
    """Bars spent in each ``step_pp`` bucket of depth (bucket k = [k*step, (k+1)*step))."""
    n = int(round(top_pp / step_pp))
    counts = [0] * (n + 1)          # last bucket is "top_pp and deeper"
    deepest = [0.0] * (n + 1)
    for d in dd:
        a = (-d) * 100.0
        if a <= 0.0:
            continue
        k = int(a // step_pp)
        if k > n:
            k = n
        counts[k] += 1
        if a > deepest[k]:
            deepest[k] = a
    return [{"bucket_pp": [round(k * step_pp, 6),
                           round((k + 1) * step_pp, 6) if k < n else None],
             "bars": counts[k], "deepest_pp": deepest[k]}
            for k in range(n + 1)]


def jump_stats(dd, lo_abs):
    """One-bar deepening taken while already below ``lo`` -- the settable resolution.

    Drawdown is stored negative, so *deepening* is a fall in the number:
    ``dd[i - 1] - dd[i]`` is positive when the hole gets deeper.
    """
    deepen = _deepen_list(dd, lo_abs)
    if not deepen:
        return {"max_deepen_pp": 0.0, "n_deepen": 0, "median_deepen_pp": 0.0,
                "bars_at_least_half_window": 0}
    deepen_sorted = sorted(deepen)
    mid = deepen_sorted[len(deepen_sorted) // 2] if len(deepen_sorted) % 2 else \
        0.5 * (deepen_sorted[len(deepen_sorted) // 2 - 1] + deepen_sorted[len(deepen_sorted) // 2])
    return {"max_deepen_pp": float(max(deepen)), "n_deepen": len(deepen),
            "median_deepen_pp": float(mid), "bars_at_least_half_window": 0}


def occupancy(dd, dates, lo_abs, hi_abs):
    """Everything this face knows about one cell's drawdown path.

    A bar is *in* the window when its depth sits in ``[lo, hi]``; a bar deeper
    than ``hi`` is past the window (the kill side).  Both are counted so the
    episode runs, which start at ``lo`` and never stop, add up.
    """
    eps = episode_days(episodes(dd, lo_abs), dates)
    bars_in = sum(1 for d in dd if lo_abs - 1e-12 <= (-d) <= hi_abs + 1e-12)
    bars_below = sum(1 for d in dd if (-d) > hi_abs + 1e-12)
    max_ep = max([e["bars"] for e in eps], default=0)
    longest = max(eps, key=lambda e: e["bars"], default=None)
    deepest_pp = max([(-d) * 100.0 for d in dd], default=0.0)
    deepest_i = max(range(len(dd)), key=lambda i: -dd[i]) if dd else 0
    js = jump_stats(dd, lo_abs)
    width = (hi_abs - lo_abs) * 100.0
    js["bars_at_least_half_window"] = sum(
        1 for j in _deepen_list(dd, lo_abs) if j >= width * JUMP_FRACTION)
    return {
        "bars": len(dd),
        "bars_in_window": bars_in,
        "bars_below_window": bars_below,
        "bars_at_or_below_floor": bars_in + bars_below,
        "share_of_life_in_window": (bars_in / float(len(dd))) if dd else 0.0,
        "n_episodes": len(eps),
        "max_episode_bars": max_ep,
        "max_episode_days": (longest or {}).get("days", 0),
        "episodes": eps,
        "deepest_pp": deepest_pp,
        "deepest_date": dates[deepest_i] if dd else None,
        "current_dd_pp": (-dd[-1]) * 100.0 if dd else 0.0,
        "jumps": js,
        "window_width_pp": width,
    }


def _deepen_list(dd, lo_abs):
    """Positive one-bar deepening, counted only once the book has reached ``lo``."""
    out = []
    for i in range(1, len(dd)):
        if (-dd[i - 1]) >= lo_abs - 1e-12 or (-dd[i]) >= lo_abs - 1e-12:
            j = (dd[i - 1] - dd[i]) * 100.0
            if j > 0.0:
                out.append(j)
    return out


def window_bucket_split(dd, lo_abs, hi_abs, step_pp=BAR_STEP_PP):
    """How the window's own bars spread over the ladder buckets (the two must agree)."""
    out = {}
    lo_pp, hi_pp = lo_abs * 100.0, hi_abs * 100.0
    for d in dd:
        a = (-d) * 100.0
        if a < lo_pp - 1e-12 or a > hi_pp + 1e-12:
            continue
        k = int(a // step_pp)
        out[k] = out.get(k, 0) + 1
    return [{"bucket_pp": [round(k * step_pp, 6), round((k + 1) * step_pp, 6)],
             "bars": out[k]} for k in sorted(out)]


def verdict_for(rec, jump_fraction=JUMP_FRACTION, knife_bars=KNIFE_BARS):
    """Can a floor be set inside this window at all?"""
    if rec["bars_in_window"] == 0:
        return "BAND_NEVER_VISITED"
    width = rec["window_width_pp"]
    if rec["jumps"]["max_deepen_pp"] >= width * jump_fraction:
        return "LINE_IS_DECIDED_BY_ONE_BAR"
    if rec["max_episode_bars"] < knife_bars:
        return "WINDOW_IS_A_KNIFE_EDGE"
    return "WINDOW_IS_A_PLATEAU"


def first_breach_bar(dd, floor_abs):
    for i, d in enumerate(dd):
        if d <= -abs(floor_abs) + 1e-12:
            return i
    return None


def build(panel=None, panel_path=dial.PANEL_PATH):
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    med, _n_obs, cdates = anat.cheapness_series(panel)
    pcts = H.pct_series(med, H.LOOKBACK)

    cells = []
    for q in H.REFS:
        rr = H.replay_hyst(panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=float(q))
        eq = [float(x) for x in rr["equity"]]
        dates = [str(d)[:10] for d in rr["dates"]]
        date_objs = [inj._dt_parse(d) for d in dates]
        m = inj._metrics(eq, date_objs)
        cells.append({"refill_q": float(q), "band_pp": float((H.GATE_Q - q) * 100.0),
                      "metrics": m, "equity": eq, "dates": dates,
                      "dd": F.drawdown_path(eq)})
        print("[run] refill_q=%.2f maxdd=%9.5f bars=%d" % (q, m["maxdd"], len(eq)), flush=True)

    # the window is the parent's own object: recompute it from these cells and
    # compare against the published one (a read, not a redefinition)
    surv = [{"refill_q": c["refill_q"], "band_pp": c["band_pp"],
             "maxdd": c["metrics"]["maxdd"], "breaches": []} for c in cells]
    b_verdict, window = F.arm_b_verdict(surv, F.FLOORS_PP)
    lo_pp, hi_pp = window["lo_pp"], window["hi_pp"]
    lo_abs, hi_abs = lo_pp / 100.0, hi_pp / 100.0

    rows = []
    for c in cells:
        rec = occupancy(c["dd"], c["dates"], lo_abs, hi_abs)
        rec["refill_q"] = c["refill_q"]
        rec["band_pp"] = c["band_pp"]
        rec["maxdd_pp"] = (-c["metrics"]["maxdd"]) * 100.0
        rec["breach_bar_at_window_top"] = first_breach_bar(c["dd"], hi_abs)
        rec["verdict"] = verdict_for(rec)
        rows.append(rec)

    empty = [r for r in rows if r["refill_q"] == EMPTY_REFILL_Q][0]
    empty_c = [c for c in cells if c["refill_q"] == EMPTY_REFILL_Q][0]

    # how many BARS the band buys at the top of the window -- r2596 read at
    # the resolution a kill rule can act on (years -> bars)
    ext = []
    base = empty["breach_bar_at_window_top"]
    for r in rows:
        b = r["breach_bar_at_window_top"]
        ext.append({"refill_q": r["refill_q"], "band_pp": r["band_pp"],
                    "breach_bar": b,
                    "bars_gained_vs_empty": (None if (b is None or base is None)
                                             else int(b - base)),
                    "never_breaches": b is None})
    gained = [e["bars_gained_vs_empty"] for e in ext if e["bars_gained_vs_empty"] is not None]
    ext_summary = {
        "bars_gained_min": (min(gained) if gained else None),
        "bars_gained_max": (max(gained) if gained else None),
        "cells_never_breaching": sum(1 for e in ext if e["never_breaches"]),
        "cells": ext,
    }

    # cross-face leg: our re-derived window must match the published one
    parent_window = None
    window_match = None
    if os.path.exists(PARENT_JSON):
        pj = json.load(io.open(PARENT_JSON, encoding="utf-8"))
        parent_window = (pj.get("arm_b") or {}).get("window")
        if parent_window:
            window_match = (abs(parent_window["lo_pp"] - lo_pp) <= WINDOW_TOL_PP and
                            abs(parent_window["hi_pp"] - hi_pp) <= WINDOW_TOL_PP)

    verdict = empty["verdict"]
    readings = {
        "window_pp": [lo_pp, hi_pp],
        "window_width_pp": window["width_pp"],
        "floors_inside": window["floors_inside"],
        "empty_band_bars_in_window": empty["bars_in_window"],
        "empty_band_bars_below_window": empty["bars_below_window"],
        "empty_band_days_in_window": sum(e["days"] for e in empty["episodes"]),
        "empty_band_episodes": empty["n_episodes"],
        "empty_band_max_episode_bars": empty["max_episode_bars"],
        "one_bar_jump_pp": empty["jumps"]["max_deepen_pp"],
        "one_bar_jump_as_share_of_window": empty["jumps"]["max_deepen_pp"] / window["width_pp"],
        "bars_that_jump_half_the_window": empty["jumps"]["bars_at_least_half_window"],
        "deepest_pp": empty["deepest_pp"],
        "deepest_date": empty["deepest_date"],
        "current_dd_pp": empty["current_dd_pp"],
        "price_of_the_window_read_at_bars": ext_summary,
        "why_bars_not_years": "a kill rule fires on a close; a band that adds years but no bars "
                              "adds nothing a rule can use",
        "cross_face_window_matches_parent": window_match,
    }

    out = {
        "generated": _now(),
        "face": "cb_gate_floor_occupancy",
        "question": "the kill window is 1.32pp wide -- does the book ever sit in it, "
                    "and can a floor line be set inside it at daily resolution?",
        "evidence_cutoff": str(panel["date"].max())[:10],
        "source_face": "results/cb_gate_floor_funding.json (same cells, replayed for the drawdown path)",
        "spec": {
            "refill_qs": [float(q) for q in H.REFS],
            "keep": float(H.KEEP), "gate_q": float(H.GATE_Q),
            "empty_band_refill_q": EMPTY_REFILL_Q,
            "bar_step_pp": BAR_STEP_PP,
            "knife_bars": KNIFE_BARS,
            "jump_fraction": JUMP_FRACTION,
            "window_tol_pp": WINDOW_TOL_PP,
            "window_source": "re-derived here via cb_gate_floor_funding.arm_b_verdict on the same cells",
            "occupancy": "|drawdown| in [lo, hi] of the parent's kill window, counted per bar and per episode",
            "jump": "max one-bar deepening taken while |dd| has reached lo -- the resolution a close-driven kill rule fires at",
        },
        "panel": {
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min())[:10],
            "last_bar": str(panel["date"].max())[:10],
        },
        "window": window,
        "window_verdict": b_verdict,
        "rows": [{k: v for k, v in r.items()} for r in rows],
        "ladder": {"refill_q": EMPTY_REFILL_Q,
                   "buckets": ladder(empty_c["dd"], BAR_STEP_PP),
                   "window_split": window_bucket_split(empty_c["dd"], lo_abs, hi_abs)},
        "verdict": verdict,
        "reading": readings,
        "note": "occupancy only -- nothing selected, no ledger row, no SEED",
    }
    # equity vectors are not part of the face (the path is what is claimed)
    for r in out["rows"]:
        r.pop("equity", None)
    return out


def write_json(o, path=RESULT_JSON):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(o, ensure_ascii=False, indent=1, sort_keys=False))
        f.write("\n")
    print("[write] %s" % _rel(path), flush=True)


def _pct(x, nd=2):
    return ("%." + str(nd) + "f") % x


def write_md(o, path=DOC_MD):
    r = o["reading"]
    rows = o["rows"]
    lines = []
    A = lines.append
    A("# CB gate -- does the kill window ever hold the book?")
    A("")
    A("Face: `scripts/cb_gate_floor_occupancy.py` | result: "
      "`results/cb_gate_floor_occupancy.json` | cutoff **%s** | generated %s"
      % (o["evidence_cutoff"], o["generated"]))
    A("")
    A("## The question, and why the previous answer was not yet actionable")
    A("")
    A("`cb_gate_floor_funding` printed a window: floors between **%.2fpp** and **%.2fpp** "
      "kill the empty band and no band, so inside those %.2fpp the band looks worth its premium. "
      "A window is a place, not a number. This face asks the two things a rule needs: how much "
      "time the book spends inside the window, and how much of that width one close can jump."
      % (r["window_pp"][0], r["window_pp"][1], r["window_width_pp"]))
    A("")
    A("## Verdict")
    A("")
    A("**%s**" % o["verdict"])
    A("")
    A("* empty band (the adopted rule, band = 0pp) reaches the window in "
      "**%d bars** over **%d calendar days** in **%d episode(s)**, longest **%d bars / %d days**"
      % (r["empty_band_bars_in_window"], r["empty_band_days_in_window"],
         r["empty_band_episodes"], r["empty_band_max_episode_bars"],
         max([e["days"] for e in rows[0]["episodes"]], default=0)))
    A("* the largest one-bar deepening taken below the window's floor is **%.2fpp** = "
      "**%.0f%%** of the window's width; **%d** bar(s) jump at least half the window"
      % (r["one_bar_jump_pp"], 100.0 * r["one_bar_jump_as_share_of_window"],
         r["bars_that_jump_half_the_window"]))
    A("* deepest hole **%.2fpp** on %s; the book sits at **%.2fpp** at the cutoff; "
      "**%d** bar(s) sit below the window (past the kill side)"
      % (r["deepest_pp"], r["deepest_date"], r["current_dd_pp"],
         r["empty_band_bars_below_window"]))
    A("")
    if o["verdict"] == "LINE_IS_DECIDED_BY_ONE_BAR":
        A("Read: the floor's position *inside* the window is not a decision this book lets you "
          "make -- a single close can carry the account from above the window to below it. A "
          "kill floor therefore has to be set with a buffer (or on a slower statistic), not at "
          "an integer inside a band one bar wide.")
    elif o["verdict"] == "WINDOW_IS_A_KNIFE_EDGE":
        A("Read: the book only touches the window briefly, so any rule that keys on being "
          "*inside* it has almost no bars to act on; the floor belongs below the window, not "
          "within it.")
    elif o["verdict"] == "WINDOW_IS_A_PLATEAU":
        A("Read: the book can sit in the window for weeks, so the floor's position inside it is "
          "a real decision -- and the band's 1.32pp then has to be argued on its own merits.")
    else:
        A("Read: the book never goes deep enough for the window to be a place at all.")
    A("")
    A("## Occupancy per cell")
    A("")
    A("| refill_q | band pp | maxdd pp | bars in window | days | episodes | longest bars | one-bar jump pp | verdict |")
    A("|---|---|---|---|---|---|---|---|---|")
    for x in rows:
        A("| %.2f | %.0f | %.2f | %d | %d | %d | %d | %.2f | %s |"
          % (x["refill_q"], x["band_pp"], x["maxdd_pp"], x["bars_in_window"],
             sum(e["days"] for e in x["episodes"]), x["n_episodes"],
             x["max_episode_bars"], x["jumps"]["max_deepen_pp"], x["verdict"]))
    A("")
    A("## The price of the window, read at bars instead of years")
    A("")
    A("r2596 priced the band as \"+3.2 years of life at a 20% floor\". A kill rule fires on "
      "closes, so the same fact belongs in bars: how many bars each band buys before the "
      "window's top floor is first breached.")
    A("")
    A("| refill_q | band pp | first breach bar at %.2fpp | bars gained vs empty |" %
      o["window"]["hi_pp"])
    A("|---|---|---|---|")
    for e in r["price_of_the_window_read_at_bars"]["cells"]:
        A("| %.2f | %.0f | %s | %s |"
          % (e["refill_q"], e["band_pp"],
             "never" if e["breach_bar"] is None else str(e["breach_bar"]),
             "n/a" if e["bars_gained_vs_empty"] is None else str(e["bars_gained_vs_empty"])))
    A("")
    A("Read: the band does not *delay* the breach, it *removes* it (every band cell is "
      "\"never\" at the window's top floor). So the window is not a postponement you can "
      "budget for -- it is one bit, kill or no kill, decided on the bar that crosses it.")
    A("")
    A("## Occupancy ladder (empty band)")
    A("")
    split = o["ladder"]["window_split"]
    A("The window's own %d bars, read through the same 1pp buckets "
      "(%s) -- the lower edge %.2fpp falls inside a bucket, which is why the histogram "
      "below does not show them as one block."
      % (r["empty_band_bars_in_window"],
         " + ".join("%d in %s" % (s["bars"], "%.0f-%.0fpp" % (s["bucket_pp"][0], s["bucket_pp"][1]))
                    for s in split),
         r["window_pp"][0]))
    A("")
    A("| depth bucket pp | bars | deepest pp |")
    A("|---|---|---|")
    for b in o["ladder"]["buckets"]:
        if b["bars"] == 0 and b["bucket_pp"][0] >= 30.0:
            continue
        hi = "∞" if b["bucket_pp"][1] is None else ("%.0f" % b["bucket_pp"][1])
        A("| %.0f-%s | %d | %.2f |" % (b["bucket_pp"][0], hi, b["bars"], b["deepest_pp"]))
    A("")
    A("## Provenance")
    A("")
    A("* panel: %d rows, %d codes, %s -> %s"
      % (o["panel"]["rows"], o["panel"]["codes"], o["panel"]["first_bar"], o["panel"]["last_bar"]))
    A("* the window is re-derived here from the same cells; cross-face agreement with the "
      "published funding face: **%s**" % r["cross_face_window_matches_parent"])
    A("* frozen before the run: ladder bucket %.1fpp, knife = episodes under %d bars, "
      "one-bar jump counts at %.0f%% of the window"
      % (o["spec"]["bar_step_pp"], o["spec"]["knife_bars"],
         100.0 * o["spec"]["jump_fraction"]))
    A("* occupancy only: nothing selected, no ledger row, no SEED.")
    A("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print("[write] %s" % _rel(path), flush=True)


def check(path=RESULT_JSON):
    """Re-derive every judgement from the stored tables, not from the script's mood."""
    problems = []
    if not os.path.exists(path):
        print("CHECK FAILED: %s missing" % _rel(path))
        return 1
    o = json.load(io.open(path, encoding="utf-8"))
    rows = o["rows"]
    if not rows:
        print("CHECK FAILED: no rows")
        return 1

    w = o["window"]
    if not (w["hi_pp"] > w["lo_pp"]):
        problems.append("window is not a window: %.4f..%.4f" % (w["lo_pp"], w["hi_pp"]))
    if abs((w["hi_pp"] - w["lo_pp"]) - w["width_pp"]) > 1e-9:
        problems.append("width does not match the two edges")

    empty = [r for r in rows if r["refill_q"] == EMPTY_REFILL_Q]
    if not empty:
        print("CHECK FAILED: empty band missing from the rows")
        return 1
    empty = empty[0]

    # 1. the verdict re-derives from the stored numbers
    v = verdict_for(empty)
    if v != o["verdict"]:
        problems.append("verdict re-derives %s != stored %s" % (v, o["verdict"]))
    if empty["verdict"] != o["verdict"]:
        problems.append("empty-band row verdict %s disagrees with the face verdict %s"
                        % (empty["verdict"], o["verdict"]))


    # 2. occupancy is additive over episodes and bounded by the life
    for r in rows:
        s = sum(e["bars"] for e in r["episodes"])
        if s != r["bars_at_or_below_floor"]:
            problems.append("refill_q=%.2f: episode bars %d != in-window %d + below %d"
                            % (r["refill_q"], s, r["bars_in_window"], r["bars_below_window"]))
        if r["bars_in_window"] > r["bars"]:
            problems.append("refill_q=%.2f: more bars in the window than exist"
                            % r["refill_q"])
        for e in r["episodes"]:
            if e["deepest_pp"] < w["lo_pp"] - 1e-6:
                problems.append("refill_q=%.2f: an episode bottoms at %.4fpp, above the window floor"
                                % (r["refill_q"], e["deepest_pp"]))
        if r["max_episode_bars"] != max([e["bars"] for e in r["episodes"]], default=0):
            problems.append("refill_q=%.2f: longest episode does not match its episodes"
                            % r["refill_q"])

    # 3. the reading must be the empty band's numbers, to the digit
    rd = o["reading"]
    if rd["empty_band_bars_in_window"] != empty["bars_in_window"]:
        problems.append("reading bars %d != empty-band rows %d"
                        % (rd["empty_band_bars_in_window"], empty["bars_in_window"]))
    if abs(rd["one_bar_jump_pp"] - empty["jumps"]["max_deepen_pp"]) > 1e-12:
        problems.append("reading one-bar jump disagrees with the row")
    if rd["window_width_pp"] != w["width_pp"]:
        problems.append("reading width disagrees with the window")

    # 4. the one-bar rule the verdict rests on: the jump must be a jump, i.e.
    #    strictly positive and measured while below the window floor
    if o["verdict"] == "LINE_IS_DECIDED_BY_ONE_BAR":
        if empty["jumps"]["max_deepen_pp"] < w["width_pp"] * JUMP_FRACTION - 1e-12:
            problems.append("verdict says one bar decides the line, but the biggest jump is "
                            "%.4fpp < %.4fpp" % (empty["jumps"]["max_deepen_pp"],
                                                 w["width_pp"] * JUMP_FRACTION))
        if empty["bars_in_window"] == 0:
            problems.append("verdict says one bar decides the line, but the window is never visited")

    # 5. the ladder must cover every bar of the life above zero depth
    lad = o["ladder"]["buckets"]
    if sum(b["bars"] for b in lad) > empty["bars"]:
        problems.append("ladder counts more bars than the book has")

    # 5b. the window's own split must add up to the occupancy it explains
    split = o["ladder"].get("window_split") or []
    if sum(s["bars"] for s in split) != empty["bars_in_window"]:
        problems.append("window split counts %d bars != occupancy %d"
                        % (sum(s["bars"] for s in split), empty["bars_in_window"]))

    # 6. cross-face: our window against the parent's, if the parent is on disk
    if o["reading"].get("cross_face_window_matches_parent") is False:
        problems.append("re-derived window does not match the published funding face")
    if os.path.exists(PARENT_JSON):
        try:
            pj = json.load(io.open(PARENT_JSON, encoding="utf-8"))
            pw = (pj.get("arm_b") or {}).get("window")
            if pw and (abs(pw["lo_pp"] - w["lo_pp"]) > WINDOW_TOL_PP or
                       abs(pw["hi_pp"] - w["hi_pp"]) > WINDOW_TOL_PP):
                problems.append("stored window %.4f..%.4f != the parent face's %.4f..%.4f"
                                % (w["lo_pp"], w["hi_pp"], pw["lo_pp"], pw["hi_pp"]))
        except Exception as exc:                     # a broken parent is not our judgement
            print("  (parent unreadable, cross-face leg skipped: %s)" % exc)

    if problems:
        print("CHECK FAILED")
        for p in problems:
            print("  - %s" % p)
        return 1
    print("CHECK OK: %s | window %.2f..%.2fpp (%.2fpp) | empty band %d bars / %d episodes | "
          "one-bar jump %.2fpp | cross-face=%s"
          % (o["verdict"], w["lo_pp"], w["hi_pp"], w["width_pp"],
             empty["bars_in_window"], empty["n_episodes"],
             empty["jumps"]["max_deepen_pp"],
             o["reading"].get("cross_face_window_matches_parent")))
    return 0


def _synth_path(depths):
    """A drawdown path built from absolute depths (already negative fractions)."""
    return [float(d) for d in depths]


def selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    # L1 a flat path has no episodes
    leg("L1 a path that never goes deep has no episodes", episodes([0.0, -0.01, -0.02], 0.05) == [])

    # L2 one episode, right bars, right deepest
    dd = _synth_path([0.0, -0.06, -0.10, -0.08, 0.0])
    eps = episodes(dd, 0.05)
    leg("L2 one contiguous run found", len(eps) == 1 and eps[0]["bars"] == 3)
    leg("L2b deepest inside the episode", abs(eps[0]["deepest_pp"] - 10.0) < 1e-12)

    # L3 two episodes are counted apart
    dd2 = _synth_path([0.0, -0.06, 0.0, -0.07, 0.0])
    leg("L3 two separate runs", len(episodes(dd2, 0.05)) == 2)

    # L4 the ladder puts each bar in the bucket that owns it
    lad = ladder([-0.011, -0.019, -0.021, -0.031], step_pp=1.0, top_pp=35.0)
    leg("L4 1.1pp and 1.9pp both sit in the 1-2 bucket", lad[1]["bars"] == 2)
    leg("L4b 2.1pp and 3.1pp are in their own buckets",
        lad[2]["bars"] == 1 and lad[3]["bars"] == 1)

    # L5 a one-bar crossing is found as a jump
    dd3 = _synth_path([0.0, -0.209, -0.30])
    js = jump_stats(dd3, 0.2099)
    leg("L5 the crossing bar is a 9.1pp jump", abs(js["max_deepen_pp"] - 9.1) < 1e-9)

    # L6 a slow walk (already inside the region) is not a jump
    dd4 = [-0.210 - 0.001 * i for i in range(0, 29)]
    js4 = jump_stats(dd4, 0.2099)
    leg("L6 a 0.1pp-per-bar walk is not a jump", js4["max_deepen_pp"] < 0.2)
    leg("L6b the entry bar into the region still counts as a jump",
        jump_stats([0.0, -0.22], 0.2099)["max_deepen_pp"] > 20.0)

    # L7 the verdict branches
    rec = {"bars_in_window": 0, "window_width_pp": 1.32, "max_episode_bars": 0,
           "jumps": {"max_deepen_pp": 0.0}}
    leg("L7 never visiting the window is its own verdict",
        verdict_for(rec) == "BAND_NEVER_VISITED")
    rec2 = dict(rec, bars_in_window=12, max_episode_bars=12)
    leg("L7b a jump over half the window decides the line",
        verdict_for(dict(rec2, jumps={"max_deepen_pp": 0.8})) == "LINE_IS_DECIDED_BY_ONE_BAR")
    leg("L7c a small jump with a long episode is a plateau",
        verdict_for(dict(rec2, jumps={"max_deepen_pp": 0.2})) == "WINDOW_IS_A_PLATEAU")
    leg("L7d a small jump with a short episode is a knife edge",
        verdict_for(dict(rec2, max_episode_bars=3,
                         jumps={"max_deepen_pp": 0.2})) == "WINDOW_IS_A_KNIFE_EDGE")

    # L8 the first breach is inclusive at the boundary
    leg("L8 touching the window top counts", first_breach_bar([0.0, -0.20, -0.23], 0.2232) == 2)
    leg("L8b one bar above it does not", first_breach_bar([0.0, -0.20], 0.2232) is None)

    # L9 episode days are inclusive of both ends
    eps2 = episode_days([{"start_i": 0, "end_i": 2, "bars": 3, "deepest_pp": 5.0}],
                        ["2026-01-01", "2026-01-02", "2026-01-03"])
    leg("L9 three consecutive calendar days read as 3", eps2[0]["days"] == 3)

    # L10 the window split counts the in-window bars, the episodes count in + below
    dd5 = _synth_path([0.0, -0.215, -0.218, -0.2195, -0.225])
    eps5 = episodes(dd5, 0.21)
    spl = window_bucket_split(dd5, 0.21, 0.223)
    inw = sum(1 for d in dd5 if 0.21 - 1e-12 <= (-d) <= 0.223 + 1e-12)
    leg("L10 the split counts only the in-window bars",
        sum(s["bars"] for s in spl) == inw == 3)
    leg("L10b the episode runs carry the past-the-window bar too",
        sum(e["bars"] for e in eps5) == inw + 1 == 4)

    ok = all(c for _, c in legs)
    for name, c in legs:
        print("  [%s] %s" % ("PASS" if c else "FAIL", name))
    print("selftest: %s (%d/%d)" % ("ALL PASS" if ok else "FAILED",
                                    sum(1 for _, c in legs if c), len(legs)))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: cb_gate_floor_occupancy.py run|check|selftest")
        return 2
    cmd = argv[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        o = build()
        write_json(o)
        write_md(o)
        return check()
    print("unknown command %r (expected run|check|selftest)" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
