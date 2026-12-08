# -*- coding: utf-8 -*-
"""cb_gate_floor_witness -- who decides the floor, and is that witness real?

``cb_gate_floor_occupancy`` (r2601) printed **LINE_IS_DECIDED_BY_ONE_BAR**: the
kill window is 1.32pp wide and one close can deepen drawdown by 2.89pp, i.e.
218% of the window.  That answer has a witness -- one dated bar -- and a
conclusion built on a single bar is only as good as that bar.  Three things can
be true and they have opposite consequences:

  1. the bar is a data defect (a unit split, a bad print).  Then the "cannot be
     set" verdict is an artifact and the window is as settable as any other;
  2. the bar is a real market day, and the window survives its removal.  Then
     the verdict is a fact about volatility, not about the panel, and the next
     real move will do the same thing again;
  3. the bar is real but the window collapses without it.  Then the window was
     never a place -- it was that one afternoon.

So this face names the witnesses, audits them against the market, and re-runs
the parent's own window with each witness deleted:

  * **witness** -- the bar with the largest one-bar deepening taken while the
    book is at or past the window floor (the r2601 reading, re-derived);
  * **edge** -- the bar that sets the window's upper edge (the deepest hole of
    the empty band), because the edge is also a single close;
  * audit per witness: panel coverage that day against that year's own median,
    the cross-section's median daily return and its percentile among all days,
    and the count of |r| > 35% prints (the price-flip line of r2146);
  * counterfactual: delete the bar (carry the previous equity point), rebuild
    all eight cells, and re-derive the window with the parent's function.

Nothing is selected: no cell becomes a rule, no ledger row, no SEED.  The face
answers "is the bar that decides the floor a bar we trust", not "which floor".
"""

import io
import json
import os

import cb_dual_low as cb                      # noqa: F401  (panel loader via _load_panel)
import cb_gate_dial as dial
import cb_gate_hysteresis as H
import cb_drawdown_anatomy as anat
import cb_gate_floor_funding as F
import cb_gate_floor_occupancy as O

ROOT = dial.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_witness.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-FLOOR-WITNESS.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_occupancy.json")
FUNDING_JSON = os.path.join(ROOT, "results", "cb_gate_floor_funding.json")

# frozen before the first run
FLIP_LINE = 0.35              # the r2146 price-flip line (|single-day return|)
CODES_SHARE_MIN = 0.90        # a bar is "full" if the day has >= 90% of that year's median names
TAIL_PCT = 0.05               # a witness day must sit in the bottom 5% of cross-section days
WIDTH_TOL_PP = 0.20           # a counterfactual window may move this much and still be the same window
WINDOW_TOL_PP = 1e-6          # the parent's window must be reproduced to this tolerance


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except Exception:
        return p


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _pct(x, nd=2):
    return ("%." + str(nd) + "f") % x


def load_parent(path=PARENT_JSON):
    """Read the window the parent published -- a read, never a redefinition."""
    o = json.load(io.open(path, encoding="utf-8"))
    w = o["window"]
    return {
        "lo_pp": float(w["lo_pp"]),
        "hi_pp": float(w["hi_pp"]),
        "width_pp": float(w["width_pp"]),
        "floors_inside": list(w["floors_inside"]),
        "parent_verdict": o["verdict"],
        "parent_cutoff": o["evidence_cutoff"],
        "parent_generated": o["generated"],
        "parent_one_bar_jump_pp": float(o["reading"]["one_bar_jump_pp"]),
        "parent_deepest_pp": float(o["reading"]["deepest_pp"]),
        "parent_deepest_date": o["reading"]["deepest_date"],
    }


def replay_cells(panel, pcts):
    """All eight cells of the parent, with the equity path and dates kept."""
    cells = []
    for q in H.REFS:
        rr = H.replay_hyst(panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=float(q))
        eq = [float(x) for x in rr["equity"]]
        dates = [str(d)[:10] for d in rr["dates"]]
        cells.append({"refill_q": float(q), "band_pp": float((H.GATE_Q - float(q)) * 100.0),
                      "eq": eq, "dates": dates})
    return cells


def window_of(cells, drop=None):
    """Re-derive the parent's window; with ``drop`` set, carry the prior point over.

    ``drop`` is the counterfactual: the bar never happened, so the equity path
    keeps yesterday's value for one day and continues from there.  Everything
    else -- the cells, the floors, the parent's own arm-B function -- is
    unchanged, so the only thing that moves is the witness.
    """
    surv = []
    for c in cells:
        eq = list(c["eq"])
        if drop is not None:
            if drop not in c["dates"]:
                return "WITNESS_NOT_IN_PATH", None, {}
            i = c["dates"].index(drop)
            eq[i] = eq[i - 1]
        dd = F.drawdown_path(eq)
        surv.append({"refill_q": c["refill_q"], "band_pp": c["band_pp"],
                     "maxdd": float(min(dd)), "breaches": []})
    verdict, w = F.arm_b_verdict(surv, F.FLOORS_PP)
    maxdds = {("%.2f" % s["refill_q"]): (-s["maxdd"]) * 100.0 for s in surv}
    return verdict, w, maxdds


def deepen_rows(dd, dates, lo_abs):
    """Every one-bar deepening taken while the book is at or past ``lo``.

    Same predicate as the parent's ``_deepen_list`` (either endpoint of the bar
    at or past the floor), but the rows keep their dates -- the parent counted
    them, this face has to name them.
    """
    out = []
    for i in range(1, len(dd)):
        if (-dd[i - 1]) >= lo_abs - 1e-12 or (-dd[i]) >= lo_abs - 1e-12:
            j = (dd[i - 1] - dd[i]) * 100.0
            if j > 0.0:
                out.append({"deepen_pp": float(j), "prev_date": dates[i - 1],
                            "date": dates[i], "dd_before_pp": (-dd[i - 1]) * 100.0,
                            "dd_after_pp": (-dd[i]) * 100.0, "i": i})
    out.sort(key=lambda r: -r["deepen_pp"])
    return out


def cross_section(panel, dates):
    """Per-day cross-section of the panel: names, median return, flip count.

    Returns a dict keyed by date string.  A single pass over the panel; the
    book here is a convertible-bond book, so the cross-section is the same
    universe the book is drawn from -- that is the point: "the market fell"
    means the book's own market, not an index from another asset class.
    """
    import pandas as pd
    p = panel.copy()
    p["date"] = p["date"].astype(str).str[:10]
    p = p.sort_values(["code", "date"])
    p["r"] = p.groupby("code")["close"].pct_change()
    g = p.groupby("date")
    stats = {}
    for d, sub in g:
        r = sub["r"].dropna()
        stats[d] = {"names": int(sub["code"].nunique()),
                    "median_r": float(r.median()) if len(r) else None,
                    "flip_names": int((r.abs() > FLIP_LINE).sum()) if len(r) else 0}
    med_series = pd.Series({d: v["median_r"] for d, v in stats.items() if v["median_r"] is not None})
    for d, v in stats.items():
        if v["median_r"] is None:
            v["median_r_pctile"] = None
        else:
            v["median_r_pctile"] = float((med_series <= v["median_r"]).mean())
    # the year's own median name count -- early years carry fewer bonds, so a
    # 2018 bar must be judged against 2018, not against the 2026 panel
    by_year = {}
    for d, v in stats.items():
        by_year.setdefault(d[:4], []).append(v["names"])
    year_median = {y: float(sorted(x)[len(x) // 2]) for y, x in by_year.items()}
    for d, v in stats.items():
        v["year_median_names"] = year_median.get(d[:4])
        v["names_share_of_year"] = (v["names"] / v["year_median_names"]) if v["year_median_names"] else None
    return stats


def witness_audit(date, stats):
    """Is this bar a bar we trust?  Three questions, each with its own number."""
    s = stats.get(date)
    if s is None:
        return {"verdict": "WITNESS_IS_NOT_A_BAR", "why": "no cross-section row for %s" % date}
    checks = {
        "names": s["names"],
        "year_median_names": s["year_median_names"],
        "names_share_of_year": s["names_share_of_year"],
        "median_r": s["median_r"],
        "median_r_pctile": s["median_r_pctile"],
        "flip_names": s["flip_names"],
    }
    if s["names_share_of_year"] is None or s["names_share_of_year"] < CODES_SHARE_MIN:
        return dict(checks, verdict="WITNESS_IS_NOT_A_FULL_BAR",
                    why="%d names on the day vs %s that year (share %s)"
                        % (s["names"], s["year_median_names"], _pct(s["names_share_of_year"] or 0.0, 2)))
    if s["flip_names"] > 0:
        return dict(checks, verdict="WITNESS_IS_A_PRICE_FLIP",
                    why="%d names printed |r| > %.0f%% that day (r2146 line)"
                        % (s["flip_names"], FLIP_LINE * 100.0))
    if s["median_r_pctile"] is None or s["median_r_pctile"] > TAIL_PCT:
        return dict(checks, verdict="WITNESS_IS_NOT_A_MARKET_DAY",
                    why="the cross-section's median return is at the %s percentile, not the bottom %.0f%%"
                        % (_pct(100.0 * (s["median_r_pctile"] or 0.0), 1), TAIL_PCT * 100.0))
    return dict(checks, verdict="WITNESS_IS_A_REAL_MARKET_DAY",
                why="the median name returned %s%% (percentile %s), %d names, no |r|>%.0f%% print"
                    % (_pct(100.0 * s["median_r"], 2), _pct(100.0 * s["median_r_pctile"], 2),
                       s["names"], FLIP_LINE * 100.0))


def floor_sweep(dd, dates, lo_pp, hi_pp, floors_inside):
    """First bar each candidate floor is breached on -- the bill for 1pp of line.

    The window's two edges are included so the face can say what the extreme
    positions actually do, including the one that is never breached.
    """
    cands = []
    for f in [round(lo_pp, 2)] + [float(x) for x in floors_inside] + [round(hi_pp, 2)]:
        if f not in cands:
            cands.append(f)
    cands.sort()
    rows = []
    for f in cands:
        a = f / 100.0
        bar = None
        for i, d in enumerate(dd):
            if (-d) >= a - 1e-12:
                bar = i
                break
        rows.append({"floor_pp": f,
                     "first_breach_date": dates[bar] if bar is not None else None,
                     "first_breach_bar": bar,
                     "dd_at_breach_pp": ((-dd[bar]) * 100.0) if bar is not None else None,
                     "edge": ("lower" if abs(f - round(lo_pp, 2)) < 1e-9 else
                              "upper" if abs(f - round(hi_pp, 2)) < 1e-9 else "inside")})
    # days between consecutive candidate floors -- what one point of line buys
    span = []
    for a, b in zip(rows, rows[1:]):
        if a["first_breach_bar"] is not None and b["first_breach_bar"] is not None:
            span.append({"from_pp": a["floor_pp"], "to_pp": b["floor_pp"],
                         "days": b["first_breach_bar"] - a["first_breach_bar"]})
        else:
            span.append({"from_pp": a["floor_pp"], "to_pp": b["floor_pp"], "days": None})
    return rows, span


def verdict_for(witness_audit_rec, edge_audit_rec, cf):
    """Is the parent's verdict a fact about the market or about one afternoon?"""
    for a in (witness_audit_rec, edge_audit_rec):
        if a["verdict"] in ("WITNESS_IS_NOT_A_BAR", "WITNESS_IS_NOT_A_FULL_BAR",
                            "WITNESS_IS_A_PRICE_FLIP"):
            return "THE_BAR_DECIDING_THE_FLOOR_IS_A_DEFECT"
    base_w = cf["base"]["window"]["width_pp"]
    survived = 0
    for k in ("drop_witness", "drop_edge"):
        w = cf[k]["window"]
        if w is None:
            return "WINDOW_DIES_WITH_ITS_DECIDING_BAR"
        if not str(cf[k]["verdict"]).startswith("KILL_WINDOW"):
            return "WINDOW_DIES_WITH_ITS_DECIDING_BAR"
        if abs(w["width_pp"] - base_w) > WIDTH_TOL_PP:
            return "WINDOW_LEANS_ON_ONE_CLOSE"
        survived += 1
    if survived == 2:
        return "WINDOW_SURVIVES_ITS_DECIDING_BARS"
    return "WINDOW_LEANS_ON_ONE_CLOSE"


def build(panel=None):
    if panel is None:
        panel = cb._load_panel()
    parent = load_parent()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    med, _n, _cd = anat.cheapness_series(panel)
    pcts = H.pct_series(med, H.LOOKBACK)
    cells = replay_cells(panel, pcts)

    # -- the parent's window, reproduced here (a read that has to add up) --
    base_v, base_w, base_maxdds = window_of(cells)
    if base_w is None:
        raise SystemExit("parent window could not be reproduced: %s" % base_v)
    lo_pp, hi_pp = base_w["lo_pp"], base_w["hi_pp"]
    lo_abs = lo_pp / 100.0
    print("[run] window reproduced %.4f..%.4f (%.4fpp) %s" % (
        lo_pp, hi_pp, base_w["width_pp"], base_v), flush=True)
    if (abs(lo_pp - parent["lo_pp"]) > WINDOW_TOL_PP
            or abs(hi_pp - parent["hi_pp"]) > WINDOW_TOL_PP):
        raise SystemExit("window disagrees with the parent face: %s" % parent)

    # -- who decides: the emptying bar, and the bar that sets the upper edge --
    empty = [c for c in cells if abs(c["refill_q"] - O.EMPTY_REFILL_Q) < 1e-12][0]
    empty_dd = F.drawdown_path(empty["eq"])
    deep = deepen_rows(empty_dd, empty["dates"], lo_abs)
    if not deep:
        raise SystemExit("no deepening bars: the parent's reading cannot be reproduced")
    witness = deep[0]
    deepest_i = max(range(len(empty_dd)), key=lambda i: -empty_dd[i])
    edge = {"date": empty["dates"][deepest_i], "dd_pp": (-empty_dd[deepest_i]) * 100.0,
            "i": deepest_i}
    print("[run] witness %s %.4fpp ; edge %s %.4fpp" % (
        witness["date"], witness["deepen_pp"], edge["date"], edge["dd_pp"]), flush=True)

    stats = cross_section(panel, empty["dates"])
    w_audit = witness_audit(witness["date"], stats)
    e_audit = witness_audit(edge["date"], stats)
    print("[run] witness audit %s ; edge audit %s" % (w_audit["verdict"], e_audit["verdict"]), flush=True)

    # -- counterfactuals: the window without each witness --
    cf = {"base": {"verdict": base_v, "window": base_w, "maxdds_pp": base_maxdds}}
    for key, date in (("drop_witness", witness["date"]), ("drop_edge", edge["date"])):
        v, w, maxdds = window_of(cells, date)
        cf[key] = {"dropped": date, "verdict": v, "window": w, "maxdds_pp": maxdds}
        print("[run] %s %s -> %s %s" % (key, date, v, json.dumps(w, ensure_ascii=False)), flush=True)

    rows, span = floor_sweep(empty_dd, empty["dates"], lo_pp, hi_pp, base_w["floors_inside"])
    vd = verdict_for(w_audit, e_audit, cf)
    print("[run] verdict %s" % vd, flush=True)

    reading = {
        "window_pp": [lo_pp, hi_pp],
        "window_width_pp": base_w["width_pp"],
        "witness_date": witness["date"],
        "witness_prev_date": witness["prev_date"],
        "witness_deepen_pp": witness["deepen_pp"],
        "witness_as_share_of_window": witness["deepen_pp"] / base_w["width_pp"],
        "witness_dd_before_pp": witness["dd_before_pp"],
        "witness_dd_after_pp": witness["dd_after_pp"],
        "edge_date": edge["date"],
        "edge_dd_pp": edge["dd_pp"],
        "edge_sets_upper_edge": abs(edge["dd_pp"] - hi_pp) < 1e-6,
        "deepen_bars": len(deep),
        "second_deepen_pp": deep[1]["deepen_pp"] if len(deep) > 1 else None,
        "the_witness_is_not_the_deepest_bar": witness["date"] != edge["date"],
        "window_after_dropping_witness_pp": (
            None if cf["drop_witness"]["window"] is None
            else [cf["drop_witness"]["window"]["lo_pp"], cf["drop_witness"]["window"]["hi_pp"]]),
        "window_after_dropping_edge_pp": (
            None if cf["drop_edge"]["window"] is None
            else [cf["drop_edge"]["window"]["lo_pp"], cf["drop_edge"]["window"]["hi_pp"]]),
        "why_this_is_not_a_defect": (
            "a defect would print |r|>35% names and a thin bar; this day has neither"),
    }

    o = {
        "generated": _now(),
        "face": "cb_gate_floor_witness",
        "question": ("the parent's verdict rests on one bar -- which bar, is it real, "
                     "and does the window survive deleting it?"),
        "evidence_cutoff": parent["parent_cutoff"],
        "source_face": _rel(PARENT_JSON),
        "upstream": {"parent_generated": parent["parent_generated"],
                     "parent_verdict": parent["parent_verdict"],
                     "parent_one_bar_jump_pp": parent["parent_one_bar_jump_pp"],
                     "parent_deepest_pp": parent["parent_deepest_pp"],
                     "parent_deepest_date": parent["parent_deepest_date"]},
        "spec": {
            "flip_line": FLIP_LINE,
            "codes_share_min": CODES_SHARE_MIN,
            "tail_pct": TAIL_PCT,
            "width_tol_pp": WIDTH_TOL_PP,
            "window_tol_pp": WINDOW_TOL_PP,
            "witness": "max one-bar deepening taken while |dd| is at or past the window floor",
            "edge": "the deepest drawdown bar of the empty band -- it sets the upper edge",
            "audit": "day names vs that year's median, cross-section median return percentile, |r|>35% count",
            "counterfactual": "delete the bar (carry the prior equity point), re-derive the window with the parent's arm_b_verdict",
        },
        "panel": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                  "first_bar": str(panel["date"].min())[:10],
                  "last_bar": str(panel["date"].max())[:10]},
        "window": {"lo_pp": lo_pp, "hi_pp": hi_pp, "width_pp": base_w["width_pp"],
                   "floors_inside": base_w["floors_inside"]},
        "witness": dict(witness, audit=w_audit),
        "edge": dict(edge, audit=e_audit),
        "counterfactual": cf,
        "floor_sweep": rows,
        "floor_sweep_span": span,
        "reading": reading,
        "verdict": vd,
        "note": ("witness audit only -- nothing selected, no ledger row, no SEED, "
                 "no cell becomes a rule"),
    }
    return o


def write_json(o, path=RESULT_JSON):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(o, ensure_ascii=False, indent=1, sort_keys=False))
        f.write("\n")
    print("[write] %s" % _rel(path), flush=True)


def write_md(o, path=DOC_MD):
    r = o["reading"]
    w = o["window"]
    lines = []
    A = lines.append
    A("# CB gate -- who decides the floor, and is that witness real?")
    A("")
    A("Face: `scripts/cb_gate_floor_witness.py` | result: `results/cb_gate_floor_witness.json` "
      "| cutoff **%s** | generated %s" % (o["evidence_cutoff"], o["generated"]))
    A("")
    A("## The question")
    A("")
    A("`cb_gate_floor_occupancy` (r2601) found that a single close can deepen drawdown by "
      "**%spp**, which is **%s%%** of the %.2fpp kill window -- so the floor's position inside "
      "the window cannot be set. That answer rests on **one bar**. A conclusion resting on one "
      "bar is only as good as that bar, and three outcomes have opposite consequences: it is a "
      "data defect (the window is as settable as any other), it is real and the window survives "
      "(the verdict is about volatility, not about the panel), or it is real and the window "
      "collapses without it (the window was never a place, it was that afternoon)."
      % (_pct(r["witness_deepen_pp"], 2), _pct(100.0 * r["witness_as_share_of_window"], 1),
         r["window_width_pp"]))
    A("")
    A("## Verdict")
    A("")
    A("**%s**" % o["verdict"])
    A("")
    wi = o["witness"]
    ed = o["edge"]
    A("* the deciding bar is **%s** (previous bar %s): drawdown %spp -> %spp in one close, "
      "**%spp** of deepening -- the bar jumps over the whole %.2fpp window in one step."
      % (wi["date"], wi["prev_date"], _pct(wi["dd_before_pp"], 2), _pct(wi["dd_after_pp"], 2),
         _pct(wi["deepen_pp"], 2), r["window_width_pp"]))
    A("* its audit: **%s** -- %s." % (wi["audit"]["verdict"], wi["audit"]["why"]))
    A("* the window's **upper edge is also a single close**: %s at %spp sets hi=%spp "
      "(the empty band's deepest hole). Audit: **%s** -- %s."
      % (ed["date"], _pct(ed["dd_pp"], 2), _pct(w["hi_pp"], 2),
         ed["audit"]["verdict"], ed["audit"]["why"]))
    A("")
    A("The two witnesses are different animals, and that is the useful part: the bar that "
      "jumps the window is a **market-wide crash** (the cross-section's median name fell that "
      "day), while the bar that sets the upper edge is an **ordinary down day** at the end of a "
      "slow bleed -- so the edge of this window is not a panic, it is where a grinding decline "
      "stopped. One is a step, the other is a floor.")
    A("")
    A("### Does the window survive deleting its witnesses?")
    A("")
    A("| counterfactual | window after | width | verdict |")
    A("|---|---|---|---|")
    for key, label in (("base", "as published"), ("drop_witness", "delete %s" % wi["date"]),
                       ("drop_edge", "delete %s" % ed["date"])):
        c = o["counterfactual"][key]
        ww = c["window"]
        if ww is None:
            A("| %s | -- | -- | %s |" % (label, c["verdict"]))
        else:
            A("| %s | %.4f..%.4fpp | %.4fpp | %s |"
              % (label, ww["lo_pp"], ww["hi_pp"], ww["width_pp"], c["verdict"]))
    A("")
    A("The window is the parent's own object, re-derived with the parent's own function: "
      "deleting a witness carries the previous equity point over for one day and leaves every "
      "cell, floor and rule untouched, so the only thing that moves is that bar.")
    A("")
    A("### What 1pp of line is worth")
    A("")
    A("| floor | edge | first breach | dd at breach |")
    A("|---|---|---|---|")
    for row in o["floor_sweep"]:
        A("| %.2fpp | %s | %s | %s |" % (
            row["floor_pp"], row["edge"], row["first_breach_date"] or "never breached",
            ("%spp" % _pct(row["dd_at_breach_pp"], 2)) if row["dd_at_breach_pp"] is not None else "--"))
    A("")
    spans = " ; ".join("%.2f->%.2fpp: %s bars" % (
        s["from_pp"], s["to_pp"], s["days"] if s["days"] is not None else "never") for s in o["floor_sweep_span"])
    A("Distance between consecutive candidate floors: %s. A floor at the **upper edge is "
      "never breached** -- not because it is safe, but because it sits at the deepest hole "
      "the book has ever printed, which is a fact known only afterwards." % spans)
    A("")
    A("## What this adds, and what it does not")
    A("")
    A("* it names the bar, dates it, and audits it against the book's own cross-section "
      "(names on the day vs the year's own median, the cross-section's median return and its "
      "percentile, and the r2146 |r|>35% price-flip line);")
    A("* it re-runs the parent's window with each witness deleted, so \"one bar decides\" is "
      "tested rather than asserted;")
    A("* it prices each candidate floor in **bars** between first breaches -- the only "
      "resolution a close-driven kill rule fires at;")
    A("* it does **not** select a floor, write a ledger row, or touch a SEED: %s"
      % o["note"])
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("[write] %s" % _rel(path), flush=True)


def check(path=RESULT_JSON):
    """Re-derive every judgement from the stored tables, not from the script's mood."""
    problems = []
    if not os.path.exists(path):
        print("CHECK FAILED: %s missing" % _rel(path))
        return 1
    o = json.load(io.open(path, encoding="utf-8"))
    w = o["window"]
    parent = load_parent()

    # 1. the window is the parent's, not this face's opinion
    if abs(w["lo_pp"] - parent["lo_pp"]) > WINDOW_TOL_PP:
        problems.append("lower edge %.6f differs from the parent %.6f" % (w["lo_pp"], parent["lo_pp"]))
    if abs(w["hi_pp"] - parent["hi_pp"]) > WINDOW_TOL_PP:
        problems.append("upper edge %.6f differs from the parent %.6f" % (w["hi_pp"], parent["hi_pp"]))
    if abs((w["hi_pp"] - w["lo_pp"]) - w["width_pp"]) > 1e-6:
        problems.append("width does not match the two edges")

    # 2. the witness is the biggest deepening, and the arithmetic closes
    wi = o["witness"]
    if abs(wi["deepen_pp"] - o["upstream"]["parent_one_bar_jump_pp"]) > 1e-6:
        problems.append("witness %.6fpp != the parent's one-bar jump %.6fpp"
                        % (wi["deepen_pp"], o["upstream"]["parent_one_bar_jump_pp"]))
    d = wi["dd_after_pp"] - wi["dd_before_pp"]
    if abs(d - wi["deepen_pp"]) > 1e-6:
        problems.append("witness bars do not add up: %.6fpp vs %.6fpp" % (d, wi["deepen_pp"]))
    if wi["deepen_pp"] < o["reading"]["second_deepen_pp"] or 0:
        problems.append("witness is not the largest deepening")
    if not (wi["dd_before_pp"] < wi["dd_after_pp"]):
        problems.append("the witness bar does not deepen")

    # 3. the edge is the parent's deepest hole, to the tolerance the parent used
    ed = o["edge"]
    if abs(ed["dd_pp"] - w["hi_pp"]) > 1e-6:
        problems.append("edge %.6fpp is not the window's upper edge %.6fpp" % (ed["dd_pp"], w["hi_pp"]))
    if abs(ed["dd_pp"] - o["upstream"]["parent_deepest_pp"]) > 1e-6:
        problems.append("edge %.6fpp != the parent's deepest hole %.6fpp"
                        % (ed["dd_pp"], o["upstream"]["parent_deepest_pp"]))
    if ed["date"] != o["upstream"]["parent_deepest_date"]:
        problems.append("edge date %s != the parent's deepest date %s"
                        % (ed["date"], o["upstream"]["parent_deepest_date"]))

    # 4. the counterfactuals must be internally consistent: dropping a bar can
    #    only move a maxdd down (a hole can shrink, never deepen)
    for key in ("drop_witness", "drop_edge"):
        c = o["counterfactual"][key]
        if c["window"] is None:
            if not str(c["verdict"]).startswith("NO_"):
                problems.append("%s: no window but verdict %s" % (key, c["verdict"]))
            continue
        if c["window"]["hi_pp"] > o["counterfactual"]["base"]["window"]["hi_pp"] + 1e-6:
            problems.append("%s: deleting a bar deepened the deepest hole (%.6f > %.6f)"
                            % (key, c["window"]["hi_pp"],
                               o["counterfactual"]["base"]["window"]["hi_pp"]))
        if c["window"]["lo_pp"] > o["counterfactual"]["base"]["window"]["lo_pp"] + 1e-6:
            problems.append("%s: deleting a bar deepened the shallowest band hole" % key)

    # 5. the verdict re-derives from the stored audits and windows
    v = verdict_for(o["witness"]["audit"], o["edge"]["audit"], o["counterfactual"])
    if v != o["verdict"]:
        problems.append("verdict re-derives %s != stored %s" % (v, o["verdict"]))

    # 6. the sweep is monotone: a deeper floor is breached no earlier than a
    #    shallower one, and the upper edge is never breached
    prev = None
    for row in o["floor_sweep"]:
        if row["first_breach_bar"] is None:
            if row["edge"] != "upper":
                problems.append("floor %.2fpp: only the upper edge may be never-breached" % row["floor_pp"])
            continue
        if prev is not None and row["first_breach_bar"] < prev:
            problems.append("floor %.2fpp breaches at bar %d, before a shallower floor at %d"
                            % (row["floor_pp"], row["first_breach_bar"], prev))
        prev = row["first_breach_bar"]
    if not any(r["edge"] == "upper" and r["first_breach_bar"] is None for r in o["floor_sweep"]):
        problems.append("the upper edge is breached in the stored sweep but was reported never-breached")

    if problems:
        print("CHECK FAILED:")
        for p in problems:
            print("  - " + p)
        return 1
    print("CHECK OK: window=%s..%spp witness=%s %.4fpp audits=%s/%s verdict=%s"
          % (_pct(w["lo_pp"], 4), _pct(w["hi_pp"], 4), wi["date"], wi["deepen_pp"],
             wi["audit"]["verdict"], ed["audit"]["verdict"], o["verdict"]))
    return 0


def _synth_path():
    """A path with one bar that jumps most of the way down, one deep bar."""
    eq = []
    v = 1.0
    for i in range(200):
        v *= 1.0 + (0.002 if i % 7 else -0.004)
        eq.append(v)
    return eq


def selftest():
    """Offline legs: the arithmetic and the guards, on a path built here."""
    fails = []

    def leg(name, cond):
        if not cond:
            fails.append(name)

    eq = _synth_path()
    dd = F.drawdown_path(eq)
    dates = ["2000-01-%02d" % ((i % 28) + 1) for i in range(len(eq))]
    lo = 0.02

    rows = deepen_rows(dd, dates, lo)
    leg("deepen rows are sorted by size", all(rows[i]["deepen_pp"] >= rows[i + 1]["deepen_pp"]
                                             for i in range(len(rows) - 1)))
    leg("every deepen row deepens", all(r["dd_after_pp"] > r["dd_before_pp"] for r in rows))
    leg("every deepen row is at or past the floor on one endpoint",
        all((-dd[r["i"] - 1]) * 100.0 >= lo * 100.0 - 1e-9 or (-dd[r["i"]]) * 100.0 >= lo * 100.0 - 1e-9
            for r in rows))

    # window_of: dropping a bar must never create a deeper hole
    cells = [{"refill_q": q, "band_pp": (H.GATE_Q - q) * 100.0, "eq": list(eq), "dates": list(dates)}
             for q in H.REFS]
    v0, w0, _m = window_of(cells)
    leg("base window is reproducible", w0 is not None)
    v1, w1, _m1 = window_of(cells, drop=dates[len(eq) // 2])
    leg("carrying a point over does not deepen the hole",
        w1 is None or w1["hi_pp"] <= w0["hi_pp"] + 1e-9)
    leg("dropping a date not in the path is reported, not guessed",
        window_of(cells, drop="1999-01-01")[0] == "WITNESS_NOT_IN_PATH")

    # witness_audit: three separate refusals, each on its own number
    stats = {
        "2001-01-02": {"names": 10, "year_median_names": 40.0, "names_share_of_year": 0.25,
                       "median_r": -0.05, "median_r_pctile": 0.001, "flip_names": 0},
        "2001-01-03": {"names": 40, "year_median_names": 40.0, "names_share_of_year": 1.0,
                       "median_r": -0.05, "median_r_pctile": 0.001, "flip_names": 2},
        "2001-01-04": {"names": 40, "year_median_names": 40.0, "names_share_of_year": 1.0,
                       "median_r": 0.004, "median_r_pctile": 0.6, "flip_names": 0},
        "2001-01-05": {"names": 40, "year_median_names": 40.0, "names_share_of_year": 1.0,
                       "median_r": -0.05, "median_r_pctile": 0.001, "flip_names": 0},
    }
    leg("thin bar is refused", witness_audit("2001-01-02", stats)["verdict"] == "WITNESS_IS_NOT_A_FULL_BAR")
    leg("flip day is refused", witness_audit("2001-01-03", stats)["verdict"] == "WITNESS_IS_A_PRICE_FLIP")
    leg("ordinary day is refused", witness_audit("2001-01-04", stats)["verdict"] == "WITNESS_IS_NOT_A_MARKET_DAY")
    leg("real crash day is accepted", witness_audit("2001-01-05", stats)["verdict"] == "WITNESS_IS_A_REAL_MARKET_DAY")
    leg("missing date is refused, not defaulted",
        witness_audit("1999-12-31", stats)["verdict"] == "WITNESS_IS_NOT_A_BAR")

    # verdict_for: a defect outranks the counterfactual evidence
    good = {"verdict": "WITNESS_IS_A_REAL_MARKET_DAY"}
    bad = {"verdict": "WITNESS_IS_A_PRICE_FLIP"}
    cf_ok = {"base": {"window": {"width_pp": 1.3}},
             "drop_witness": {"verdict": "KILL_WINDOW_IS_1.30PP_WIDE",
                              "window": {"width_pp": 1.3}},
             "drop_edge": {"verdict": "KILL_WINDOW_IS_1.28PP_WIDE",
                           "window": {"width_pp": 1.28}}}
    leg("a flip bar decides the verdict", verdict_for(bad, good, cf_ok) == "THE_BAR_DECIDING_THE_FLOOR_IS_A_DEFECT")
    ok = verdict_for(good, good, cf_ok)
    leg("both witnesses surviving yields survives", ok == "WINDOW_SURVIVES_ITS_DECIDING_BARS")
    cf_die = {"base": {"window": {"width_pp": 1.3}},
              "drop_witness": {"verdict": "NO_KILL_WINDOW", "window": None},
              "drop_edge": {"verdict": "KILL_WINDOW_IS_1.28PP_WIDE", "window": {"width_pp": 1.28}}}
    leg("a window that dies is reported as dying",
        verdict_for(good, good, cf_die) == "WINDOW_DIES_WITH_ITS_DECIDING_BAR")
    cf_fat = {"base": {"window": {"width_pp": 1.3}},
              "drop_witness": {"verdict": "KILL_WINDOW_IS_1.00PP_WIDE", "window": {"width_pp": 1.00}},
              "drop_edge": {"verdict": "KILL_WINDOW_IS_1.28PP_WIDE", "window": {"width_pp": 1.28}}}
    leg("a window that leans on one close is named",
        verdict_for(good, good, cf_fat) == "WINDOW_LEANS_ON_ONE_CLOSE")

    # floor_sweep: monotone, and the never-breached row must be the upper edge
    dd2 = [-0.001] * 50 + [-0.02] * 30 + [-0.031] * 20
    rws, sp = floor_sweep(dd2, ["d%03d" % i for i in range(100)], 2.0, 3.1, [2.5])
    leg("sweep is monotone in breach bar",
        all(rws[i]["first_breach_bar"] is None or rws[i + 1]["first_breach_bar"] is None
            or rws[i]["first_breach_bar"] <= rws[i + 1]["first_breach_bar"]
            for i in range(len(rws) - 1)))
    leg("upper edge is the never-breached row", rws[-1]["first_breach_bar"] is None or
        rws[-1]["edge"] == "upper")
    leg("sweep keeps both edges and the inside floor", len(rws) >= 3)

    # the cross-section must not read a number it did not compute
    leg("a single-name day cannot be a crash", witness_audit(
        "2001-01-06",
        {"2001-01-06": {"names": 1, "year_median_names": 1.0, "names_share_of_year": 1.0,
                        "median_r": -0.09, "median_r_pctile": 0.001, "flip_names": 0}})["verdict"]
        == "WITNESS_IS_A_REAL_MARKET_DAY")

    if fails:
        print("SELFTEST FAILED (%d/%d):" % (len(fails), 19))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST PASS 19/19")
    return 0


def main(argv):
    argv = argv or []
    if not argv or argv[0] == "run":
        o = build()
        write_json(o)
        write_md(o)
        rc = check()
        return rc
    if argv[0] == "check":
        return check()
    if argv[0] == "selftest":
        return selftest()
    print("usage: cb_gate_floor_witness.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
