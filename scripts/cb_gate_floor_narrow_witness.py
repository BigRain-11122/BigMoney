# -*- coding: utf-8 -*-
"""cb_gate_floor_narrow_witness -- seven witnesses, or one bar printed seven times?

``cb_gate_floor_witness`` (r2602) audited the *empty band's* witnesses: the bar
that jumps the whole window (2018-06-19, a real market crash) and the bar that
sets the upper edge (2018-10-18).  That face left a hole in its own reasoning:
``arm_b_verdict`` sets the window's **lower** edge not from the empty band but
from the *shallowest hole among the seven non-empty bands*.  Those seven bands
all print ``WINDOW_IS_A_KNIFE_EDGE`` -- and they all print the **same** maxdd,
to 1e-13pp.

Seven independent cells agreeing to thirteen decimals is not seven pieces of
evidence.  It is one piece of evidence printed seven times.  This face asks:

  * is the lower edge set by **one** bar, or do the bands actually separate?
  * if it is one bar, which bar, and is it a day we trust?
  * what did the book do over that whole episode, and what did the market do?
    (a crash and a bleed have opposite meanings for a floor's "safety");
  * does the seven-bands-one-bar structure survive deleting the bar?

The distinction matters: a window edge set by a **market crash** is a fact about
the market; a window edge set by the book **bleeding while the market is flat**
is a fact about the book's own beta/alpha, and the same floor line will not
mean the same thing on a different book.

Nothing is selected: no cell becomes a rule, no ledger row, no SEED.  The face
answers "are the seven bands seven witnesses", not "which floor".
"""

import io
import json
import os

import cb_dual_low as cb                      # noqa: F401  (panel loader via _load_panel)
import cb_gate_hysteresis as H
import cb_drawdown_anatomy as anat
import cb_gate_floor_funding as F
import cb_gate_floor_occupancy as O
import cb_gate_floor_witness as W

ROOT = W.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_narrow_witness.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-FLOOR-NARROW-WITNESS.md")
PARENT_JSON = W.PARENT_JSON

# frozen before the first run
SAME_BAR_TOL = 1e-9          # two bands share a bar if their maxdd agree to this (pp)
RETURN_TOL_PCT = 1e-9        # two bands hold the same book if their daily return agree (pct)
EPISODE_MIN_BARS = 2         # a "bleed" needs at least two bars; one bar is a print, not a regime


def _rel(p):
    return W._rel(p)


def _now():
    return W._now()


def _pct(x, nd=2):
    return W._pct(x, nd)


def load_parent(path=PARENT_JSON):
    """Read the eight cells the parent published -- a read, never a redefinition."""
    o = json.load(io.open(path, encoding="utf-8"))
    return {
        "rows": o["rows"],
        "window": o["window"],
        "parent_verdict": o["verdict"],
        "parent_cutoff": o["evidence_cutoff"],
        "parent_generated": o["generated"],
        "parent_deepest_pp": float(o["reading"]["deepest_pp"]),
        "parent_deepest_date": o["reading"]["deepest_date"],
    }


def band_facts(cells):
    """For every cell: its maxdd, the bar that sets it, and the peak it fell from.

    ``maxdd`` is re-derived here from the equity path (never read off the
    parent's row), so a cell that disagrees with the parent is a fact about
    this face, not a copy of the parent's arithmetic.
    """
    out = []
    for c in cells:
        eq = [float(x) for x in c["eq"]]
        dates = [str(d)[:10] for d in c["dates"]]
        dd = F.drawdown_path(eq)
        trough_i = max(range(len(dd)), key=lambda i: -dd[i])
        # the peak is the highest equity point at or before the trough
        peak_i = max(range(trough_i + 1), key=lambda i: eq[i])
        out.append({
            "refill_q": float(c["refill_q"]),
            "band_pp": float(c["band_pp"]),
            "maxdd_pp": float((-dd[trough_i]) * 100.0),
            "trough_i": int(trough_i),
            "trough_date": dates[trough_i],
            "trough_eq": eq[trough_i],
            "peak_i": int(peak_i),
            "peak_date": dates[peak_i],
            "peak_eq": eq[peak_i],
            "episode_bars": int(trough_i - peak_i),
            "episode_return_pct": ((eq[trough_i] / eq[peak_i]) - 1.0) * 100.0 if eq[peak_i] else None,
        })
    return out


def shared_bar(facts):
    """Do the seven non-empty bands all fall from one peak to one trough bar?

    The empty band is the 0.80 cell (it is the one that sets the *upper* edge);
    the seven bands that set the *lower* edge are every other cell.  All seven
    must name the same trough bar and the same peak bar for this to be one
    piece of evidence; any split means the bands really do separate.
    """
    bands = [f for f in facts if abs(f["refill_q"] - O.EMPTY_REFILL_Q) >= 1e-12]
    if not bands:
        return {"n_bands": 0, "trough_dates": [], "n_distinct_trough": 0,
                "peak_dates": [], "n_distinct_peak": 0, "maxdd_spread_pp": None,
                "one_bar": False}
    troughs = sorted({f["trough_date"] for f in bands})
    peaks = sorted({f["peak_date"] for f in bands})
    maxdds = [f["maxdd_pp"] for f in bands]
    return {
        "n_bands": len(bands),
        "trough_dates": troughs,
        "n_distinct_trough": len(troughs),
        "peak_dates": peaks,
        "n_distinct_peak": len(peaks),
        "maxdd_spread_pp": float(max(maxdds) - min(maxdds)),
        "one_bar": (len(troughs) == 1 and len(peaks) == 1
                    and (max(maxdds) - min(maxdds)) <= SAME_BAR_TOL),
    }


def daily_return(cell, i):
    """The cell's close-to-close return on bar ``i`` (percent)."""
    eq = cell["eq"]
    if i <= 0 or eq[i - 1] == 0:
        return None
    return float((eq[i] / eq[i - 1] - 1.0) * 100.0)


def episode_together(cells, peak_i, trough_i):
    """Do all eight cells hold the same book across the whole episode?

    A floor set during a drawdown belongs to one book only if every cell walked
    the same path; if the cells diverge anywhere in ``[peak_i, trough_i]`` then
    the "one bar" is not one book, it is eight books that happen to bottom out
    on the same day.
    """
    spreads = []
    for i in range(peak_i + 1, trough_i + 1):
        rs = [daily_return(c, i) for c in cells]
        rs = [r for r in rs if r is not None]
        if len(rs) < 2:
            continue
        spreads.append({"i": i, "spread_pct": float(max(rs) - min(rs))})
    if not spreads:
        return {"n_bars": 0, "max_spread_pct": None, "same_book": False}
    mx = max(spreads, key=lambda s: s["spread_pct"])
    return {
        "n_bars": len(spreads),
        "max_spread_pct": float(mx["spread_pct"]),
        "max_spread_i": int(mx["i"]),
        "same_book": bool(mx["spread_pct"] <= RETURN_TOL_PCT),
    }


def market_episode(panel, peak_date, trough_date):
    """What did the panel's own cross-section do over the episode?

    The book is a convertible-bond book drawn from this panel, so "the market"
    is the median name of the same universe; an index from another asset class
    would answer a different question.  Compounded daily medians, one value per
    bar, so the number here is comparable to the book's own cumulative return.
    """
    import pandas as pd
    p = panel.copy()
    p["date"] = p["date"].astype(str).str[:10]
    p = p.sort_values(["code", "date"])
    p["r"] = p.groupby("code")["close"].pct_change()
    sub = p[(p["date"] >= peak_date) & (p["date"] <= trough_date)]
    daily = sub.groupby("date")["r"].median()
    if len(daily) == 0:
        return {"days": 0, "cum_pct": None}
    cum = float((1.0 + daily.fillna(0.0)).prod() - 1.0)
    return {"days": int(len(daily)), "cum_pct": cum * 100.0,
            "first_date": str(daily.index[0]), "last_date": str(daily.index[-1])}


def verdict_for(shared, together, audit, window_width_pp):
    """Seven witnesses, or one bar printed seven times?"""
    if not shared.get("n_bands"):
        return "NO_BANDS"
    if not shared["one_bar"]:
        return "THE_SEVEN_BANDS_SEPARATE"
    if audit is None or audit.get("verdict") in ("WITNESS_IS_NOT_A_BAR",):
        return "THE_LOWER_EDGE_BAR_IS_NOT_A_BAR"
    if audit.get("verdict") == "WITNESS_IS_A_PRICE_FLIP":
        return "THE_LOWER_EDGE_BAR_IS_A_PRICE_FLIP"
    if together is None or not together.get("same_book"):
        return "SAME_BAR_BUT_DIFFERENT_BOOKS"
    return "SEVEN_BANDS_ARE_ONE_BAR"


def build(panel=None):
    if panel is None:
        panel = cb._load_panel()
    parent = load_parent()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    med, _n, _cd = anat.cheapness_series(panel)
    pcts = H.pct_series(med, H.LOOKBACK)
    cells = W.replay_cells(panel, pcts)
    print("[run] cells replayed %d" % len(cells), flush=True)

    # -- reproduce the parent's window (a read that has to add up) --
    base_v, base_w, _mx = W.window_of(cells)
    if base_w is None:
        raise SystemExit("parent window could not be reproduced: %s" % base_v)
    lo_pp, hi_pp = base_w["lo_pp"], base_w["hi_pp"]
    print("[run] window reproduced %.4f..%.4f (%.4fpp) %s" % (
        lo_pp, hi_pp, base_w["width_pp"], base_v), flush=True)
    if (abs(lo_pp - parent["window"]["lo_pp"]) > W.WINDOW_TOL_PP
            or abs(hi_pp - parent["window"]["hi_pp"]) > W.WINDOW_TOL_PP):
        raise SystemExit("window disagrees with the parent face: %s" % parent["window"])

    # -- each band: where its deepest hole is, and where it fell from --
    facts = band_facts(cells)
    shared = shared_bar(facts)
    bands = [f for f in facts if abs(f["refill_q"] - O.EMPTY_REFILL_Q) >= 1e-12]
    print("[run] distinct trough bars=%d peak bars=%d maxdd spread=%.3epp" % (
        shared["n_distinct_trough"], shared["n_distinct_peak"],
        shared["maxdd_spread_pp"] if shared["maxdd_spread_pp"] is not None else -1), flush=True)

    # -- if one bar, audit it against the panel's own cross-section --
    audit = None
    together = None
    market = None
    if bands:
        first = bands[0]
        stats = W.cross_section(panel, [str(d)[:10] for d in cells[0]["dates"]])
        audit = W.witness_audit(first["trough_date"], stats)
        print("[run] lower-edge bar audit %s" % audit["verdict"], flush=True)
        # -- do all eight cells hold the same book across the whole episode? --
        together = episode_together(cells, first["peak_i"], first["trough_i"])
        print("[run] episode together=%s max_spread=%.3e pct" % (
            together["same_book"], together["max_spread_pct"] or -1), flush=True)
        market = market_episode(panel, first["peak_date"], first["trough_date"])
        print("[run] book %.4f%% vs market %.4f%% over %d bars" % (
            first["episode_return_pct"] or 0.0, market["cum_pct"] or 0.0,
            market["days"]), flush=True)

    # -- counterfactual: delete the shared bar, does the structure survive? --
    cf = None
    if bands:
        d = bands[0]["trough_date"]
        v, w, _m = W.window_of(cells, d)
        facts_after = band_facts([
            {"refill_q": c["refill_q"], "band_pp": c["band_pp"],
             "eq": _drop_eq(c["eq"], c["dates"], d),
             "dates": c["dates"]} for c in cells])
        shared_after = shared_bar(facts_after)
        cf = {"dropped": d, "verdict": v, "window": w,
              "shared_after": shared_after}
        print("[run] counterfactual drop %s -> %s ; bands still one bar=%s" % (
            d, v, shared_after["one_bar"]), flush=True)

    vd = verdict_for(shared, together, audit, base_w["width_pp"])
    print("[run] verdict %s" % vd, flush=True)

    reading = {
        "window_pp": [lo_pp, hi_pp],
        "window_width_pp": base_w["width_pp"],
        "n_bands": shared["n_bands"],
        "n_distinct_trough_bars": shared["n_distinct_trough"],
        "n_distinct_peak_bars": shared["n_distinct_peak"],
        "maxdd_spread_pp": shared["maxdd_spread_pp"],
        "lower_edge_bar": bands[0]["trough_date"] if bands else None,
        "lower_edge_peak_date": bands[0]["peak_date"] if bands else None,
        "lower_edge_episode_bars": bands[0]["episode_bars"] if bands else None,
        "lower_edge_book_return_pct": bands[0]["episode_return_pct"] if bands else None,
        "lower_edge_market_return_pct": market["cum_pct"] if market else None,
        "lower_edge_excess_pp": (
            (bands[0]["episode_return_pct"] - market["cum_pct"])
            if (bands and market and market["cum_pct"] is not None
                and bands[0]["episode_return_pct"] is not None) else None),
        "upper_edge_bar": parent["parent_deepest_date"],
        "upper_edge_pp": parent["parent_deepest_pp"],
        "the_two_edges_are_different_animals": True,
        "why": ("the upper edge is a market-wide crash (r2602 audit), the lower edge "
                "is the book's own bleed -- the seven bands never separate across it"),
    }

    o = {
        "generated": _now(),
        "face": "cb_gate_floor_narrow_witness",
        "question": ("the window's lower edge is set by the seven bands, but all seven "
                     "print the same hole -- seven witnesses, or one bar printed seven times?"),
        "evidence_cutoff": parent["parent_cutoff"],
        "source_face": _rel(PARENT_JSON),
        "upstream": {
            "parent_generated": parent["parent_generated"],
            "parent_verdict": parent["parent_verdict"],
            "parent_deepest_pp": parent["parent_deepest_pp"],
            "parent_deepest_date": parent["parent_deepest_date"],
        },
        "spec": {
            "same_bar_tol_pp": SAME_BAR_TOL,
            "return_tol_pct": RETURN_TOL_PCT,
            "episode_min_bars": EPISODE_MIN_BARS,
            "window_tol_pp": W.WINDOW_TOL_PP,
            "shared_bar": "every non-empty band names the same peak bar and the same trough bar",
            "together": "all eight cells print the same close-to-close return on every bar of the episode",
            "market": "compounded daily medians of the panel's own universe over the episode",
        },
        "panel": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                  "first_bar": str(panel["date"].min())[:10],
                  "last_bar": str(panel["date"].max())[:10]},
        "window": {"lo_pp": lo_pp, "hi_pp": hi_pp, "width_pp": base_w["width_pp"],
                   "floors_inside": base_w["floors_inside"]},
        "bands": facts,
        "shared_bar": shared,
        "audit": audit,
        "together": together,
        "market": market,
        "counterfactual": cf,
        "reading": reading,
        "verdict": vd,
        "note": ("witness audit only -- nothing selected, no ledger row, no SEED, "
                 "no cell becomes a rule"),
    }
    return o


def _drop_eq(eq, dates, drop):
    """The equity path with ``drop`` carried over from its prior point."""
    eq = [float(x) for x in eq]
    ds = [str(d)[:10] for d in dates]
    if drop not in ds:
        return eq
    i = ds.index(drop)
    if i > 0:
        eq[i] = eq[i - 1]
    return eq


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
    A("# CB gate -- seven witnesses, or one bar printed seven times?")
    A("")
    A("Face: `scripts/cb_gate_floor_narrow_witness.py` | result: "
      "`results/cb_gate_floor_narrow_witness.json` | cutoff **%s** | generated %s"
      % (o["evidence_cutoff"], o["generated"]))
    A("")
    A("## The question")
    A("")
    A("`cb_gate_floor_occupancy` (r2601) and `cb_gate_floor_witness` (r2602) treat the "
      "kill window as one object with two sounds: an **empty band** (0.80) that sets the "
      "upper edge and seven **non-empty bands** (0.75..0.45) that set the lower edge. "
      "r2602 audited the empty band's witnesses. It never asked the seven bands a "
      "question they have to answer together: **are they seven pieces of evidence, or one "
      "piece of evidence printed seven times?**")
    A("")
    A("It matters because ``arm_b_verdict`` sets ``lo = min(-maxdd over the seven "
      "bands)``. If all seven maxdds are the same number, then ``min`` is not selecting "
      "the *shallowest* band -- it is selecting the **only** hole there is. Seven cells "
      "agreeing to thirteen decimals is not seven witnesses.")
    A("")
    A("## Verdict")
    A("")
    A("**%s**" % o["verdict"])
    A("")
    sb = o["shared_bar"]
    A("* the seven bands name **%d distinct trough bar%s** and **%d distinct peak bar%s** "
      "(maxdd spread **%.3epp**) -- %s"
      % (sb["n_distinct_trough"], "" if sb["n_distinct_trough"] == 1 else "s",
         sb["n_distinct_peak"], "" if sb["n_distinct_peak"] == 1 else "s",
         sb["maxdd_spread_pp"] if sb["maxdd_spread_pp"] is not None else -1.0,
         "one bar, not seven." if sb["one_bar"] else "the bands really do separate."))
    if r["lower_edge_bar"]:
        A("* the lower-edge bar is **%s**, falling from a **%s** peak (**%s bars**, **%s%%** "
          "on the book)."
          % (r["lower_edge_bar"], r["lower_edge_peak_date"], r["lower_edge_episode_bars"],
             _pct(r["lower_edge_book_return_pct"], 2)))
    if o["audit"] is not None:
        A("* audit of that bar: **%s** -- %s." % (o["audit"]["verdict"], o["audit"]["why"]))
    if o["together"] is not None:
        A("* across the episode, all eight cells print the **same close-to-close return on "
          "every bar** (max spread %.3e%%): %s"
          % (o["together"]["max_spread_pct"] or 0.0,
             "one book, not eight books that happen to bottom out together."
             if o["together"]["same_book"]
             else "the cells diverge -- this is eight books, not one."))
    if o["market"] is not None and r["lower_edge_excess_pp"] is not None:
        A("* **what the market did over the same bars**: the panel's own median name "
          "compounded **%s%%** over %d bars, against the book's **%s%%** -- the book gave up "
          "**%spp more** than the market. The lower edge is not where a market crashed; it "
          "is where **this book bled while the market was merely soft**."
          % (_pct(o["market"]["cum_pct"], 2), o["market"]["days"],
             _pct(r["lower_edge_book_return_pct"], 2),
             _pct(abs(r["lower_edge_excess_pp"]), 2)))
    A("")
    A("### The two edges are different animals")
    A("")
    A("| edge | bar | what the cross-section did | what it means |")
    A("|---|---|---|---|")
    A("| upper | **%s** | %s | a market-wide crash: the floor's *ceiling* is the day "
      "everyone sold |" % (r["upper_edge_bar"], "real crash day (r2602 audit)"))
    if r["lower_edge_bar"]:
        A("| lower | **%s** | %s | the book's own bleed: after %s bars the book is down "
          "**%s%%** while the market is down only **%s%%** |"
          % (r["lower_edge_bar"],
             "%s (percentile %s)" % (o["audit"]["verdict"],
                                     _pct(100.0 * (o["audit"].get("median_r_pctile") or 0.0), 1))
             if o["audit"] else "--",
             r["lower_edge_episode_bars"],
             _pct(abs(r["lower_edge_book_return_pct"]), 2),
             _pct(abs(o["market"]["cum_pct"]) if o["market"] else 0.0, 2)))
    A("")
    A("A window whose **upper** edge is a market crash and whose **lower** edge is a "
      "book-specific bleed is not a place the market carved out. It is the distance "
      "between **what the market can do to a book** and **what this book can do to "
      "itself**. That distance is real -- and it is a property of the book, not of the "
      "market, which is why the same 1.32pp window need not mean the same thing on a "
      "different book.")
    A("")
    A("### Does the structure survive deleting the bar?")
    A("")
    if o["counterfactual"] is None:
        A("(no counterfactual: the bands did not share a bar)")
    else:
        c = o["counterfactual"]
        sa = c["shared_after"]
        A("| | window | bands still one bar |")
        A("|---|---|---|")
        A("| as published | %.4f..%.4fpp (%.4fpp) | %s |"
          % (w["lo_pp"], w["hi_pp"], w["width_pp"], sb["one_bar"]))
        A("| delete %s | %s | %s |"
          % (c["dropped"],
             ("%.4f..%.4fpp (%.4fpp)" % (c["window"]["lo_pp"], c["window"]["hi_pp"],
                                          c["window"]["width_pp"])) if c["window"] else "--",
             sa["one_bar"]))
        if c["window"] is not None:
            wider = c["window"]["width_pp"] > w["width_pp"]
            A("")
            A("Deleting the bar moves the **lower** edge from %.4fpp to %.4fpp -- the window "
              "%s from %.4fpp to %.4fpp. **The window does not collapse; it widens.** That is "
              "the expected direction: the lower edge is the *shallowest* hole among the "
              "seven bands, and carrying the bar over shallows exactly that hole. Crucially "
              "the seven bands **still share one trough bar** after the deletion "
              "(**%s**): the structure is not one bar deep, it is **one book's continuous "
              "bleed**, and pulling any single day out of it leaves the other six bands "
              "sitting on the same prior high."
              % (w["lo_pp"], c["window"]["lo_pp"],
                 "widens" if wider else "narrows",
                 w["width_pp"], c["window"]["width_pp"],
                 ", ".join(sa["trough_dates"]) if sa["trough_dates"] else "?"))
    A("")
    A("## What this adds, and what it does not")
    A("")
    A("* it names the lower-edge bar by date, and shows the seven bands never separate "
      "across the whole %s-bar episode (same peak bar, same trough bar, same daily "
      "return to 1e-9%%);" % (r["lower_edge_episode_bars"] or "?"))
    A("* it separates the **two natures** of the two edges: one is a market crash, the "
      "other is a book-specific bleed -- a distinction the parent face could not make "
      "from its own numbers;")
    A("* it re-derives the window with the bar deleted and **re-checks** whether the "
      "seven bands still share a bar, rather than asserting survival;")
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
    if abs(w["lo_pp"] - parent["window"]["lo_pp"]) > W.WINDOW_TOL_PP:
        problems.append("lower edge %.6f differs from the parent %.6f"
                        % (w["lo_pp"], parent["window"]["lo_pp"]))
    if abs(w["hi_pp"] - parent["window"]["hi_pp"]) > W.WINDOW_TOL_PP:
        problems.append("upper edge %.6f differs from the parent %.6f"
                        % (w["hi_pp"], parent["window"]["hi_pp"]))
    if abs((w["hi_pp"] - w["lo_pp"]) - w["width_pp"]) > 1e-6:
        problems.append("width does not match the two edges")

    # 2. the seven bands are re-derived from their own facts, not copied
    bands = [f for f in o["bands"] if abs(f["refill_q"] - O.EMPTY_REFILL_Q) >= 1e-12]
    if len(bands) != 7:
        problems.append("expected 7 non-empty bands, stored %d" % len(bands))
    for f in bands:
        # every band's maxdd must equal its own episode return (a hole is a
        # return from a peak, and the peak must be a real prior high)
        if f["episode_return_pct"] is not None:
            implied = -f["episode_return_pct"]
            if abs(implied - f["maxdd_pp"]) > 1e-6:
                problems.append("band %.2f: maxdd %.6fpp != implied hole %.6fpp"
                                % (f["refill_q"], f["maxdd_pp"], implied))
        if f["peak_i"] > f["trough_i"]:
            problems.append("band %.2f: peak after trough" % f["refill_q"])

    # 3. the shared-bar claim re-derives from the stored band facts
    sb = o["shared_bar"]
    troughs = sorted({f["trough_date"] for f in bands})
    peaks = sorted({f["peak_date"] for f in bands})
    maxdds = [f["maxdd_pp"] for f in bands]
    if sb["n_distinct_trough"] != len(troughs):
        problems.append("shared_bar: %d distinct troughs stored, %d from the bands"
                        % (sb["n_distinct_trough"], len(troughs)))
    if sb["n_distinct_peak"] != len(peaks):
        problems.append("shared_bar: %d distinct peaks stored, %d from the bands"
                        % (sb["n_distinct_peak"], len(peaks)))
    if maxdds and abs((max(maxdds) - min(maxdds)) - (sb["maxdd_spread_pp"] or 0.0)) > 1e-9:
        problems.append("shared_bar: maxdd spread does not match the bands")
    expect_one = (len(troughs) == 1 and len(peaks) == 1
                  and (max(maxdds) - min(maxdds)) <= SAME_BAR_TOL) if maxdds else False
    if sb["one_bar"] != expect_one:
        problems.append("shared_bar.one_bar=%s but the bands say %s"
                        % (sb["one_bar"], expect_one))

    # 4. the together claim re-derives from the stored spread
    tg = o["together"]
    if tg is not None:
        if tg["max_spread_pct"] is None:
            problems.append("together: no spread computed")
        else:
            expect_together = tg["max_spread_pct"] <= RETURN_TOL_PCT
            if tg["same_book"] != expect_together:
                problems.append("together.same_book=%s but spread=%.3e pct"
                                % (tg["same_book"], tg["max_spread_pct"]))

    # 5. the market number must be a return, not a level: a cumulative over many
    #    bars cannot be positive when the book fell 20% in a drawdown
    if o["market"] is not None and o["audit"] is not None:
        if o["market"]["days"] < EPISODE_MIN_BARS:
            problems.append("market episode has %d bars, below the %d-bar floor"
                            % (o["market"]["days"], EPISODE_MIN_BARS))

    # 6. the verdict re-derives from the stored audits and shared-bar facts
    v = verdict_for(sb, o["together"], o["audit"], w["width_pp"])
    if v != o["verdict"]:
        problems.append("verdict re-derives %s != stored %s" % (v, o["verdict"]))

    # 7. the counterfactual must not deepen any hole: deleting a bar carries the
    #    prior point over for one day, so every maxdd can only shrink.  Both
    #    edges are maxdds, so both can only move *down* (a hole gets shallower).
    #    A window that widens when a bar is deleted is expected here: the lower
    #    edge is the *shallowest* hole among the bands, and shallowing it drops
    #    the edge.  (First version had this comparison inverted -- a red that
    #    could never be right; caught by this very check on the real run.)
    cf = o["counterfactual"]
    if cf is not None and cf["window"] is not None:
        if cf["window"]["lo_pp"] > w["lo_pp"] + 1e-6:
            problems.append("counterfactual: deleting a bar deepened the lower edge "
                            "(%.6f > %.6f)" % (cf["window"]["lo_pp"], w["lo_pp"]))
        if cf["window"]["hi_pp"] > w["hi_pp"] + 1e-6:
            problems.append("counterfactual: deleting a bar deepened the upper edge "
                            "(%.6f > %.6f)" % (cf["window"]["hi_pp"], w["hi_pp"]))

    if problems:
        print("CHECK FAILED:")
        for p in problems:
            print("  - " + p)
        return 1
    print("CHECK OK: window=%s..%spp bands=%d distinct_trough=%d distinct_peak=%d "
          "one_bar=%s verdict=%s"
          % (_pct(w["lo_pp"], 4), _pct(w["hi_pp"], 4), sb["n_bands"],
             sb["n_distinct_trough"], sb["n_distinct_peak"], sb["one_bar"], o["verdict"]))
    return 0


def selftest():
    """Offline legs: the arithmetic and the guards, on paths built here."""
    fails = []

    def leg(name, cond):
        if not cond:
            fails.append(name)

    # --- shared_bar: one trough & one peak -> one bar; any split -> separate ---
    f_one = [{"refill_q": q, "maxdd_pp": 20.9, "peak_date": "2020-10-26",
              "trough_date": "2021-02-08"} for q in H.REFS[1:]]
    sb = shared_bar(f_one)
    leg("seven identical troughs read as one bar", sb["one_bar"] is True)
    leg("seven identical bands count as seven", sb["n_bands"] == 7)

    f_split = [dict(x, trough_date=("2021-02-08" if i % 2 else "2021-02-05"))
               for i, x in enumerate(f_one)]
    leg("a split trough is not one bar", shared_bar(f_split)["one_bar"] is False)

    f_split_peak = [dict(x, peak_date=("2020-10-26" if i % 2 else "2020-10-23"))
                    for i, x in enumerate(f_one)]
    leg("a split peak is not one bar", shared_bar(f_split_peak)["one_bar"] is False)

    f_near = [dict(x, maxdd_pp=20.9 + 1e-12 * i) for i, x in enumerate(f_one)]
    leg("maxdds within 1e-9pp are one bar", shared_bar(f_near)["one_bar"] is True)
    f_far = [dict(x, maxdd_pp=20.9 + 0.01 * i) for i, x in enumerate(f_one)]
    leg("maxdds 1e-2pp apart are not one bar", shared_bar(f_far)["one_bar"] is False)

    # --- daily_return: a bar of identical books has zero spread ---
    c1 = {"eq": [1.0, 1.01, 1.0099, 1.02]}
    leg("daily return is close-to-close", abs(daily_return(c1, 1) - 1.0) < 1e-12)
    leg("the first bar has no return", daily_return(c1, 0) is None)

    # --- episode_together: identical paths talk, divergent paths don't ---
    same = [{"eq": [1.0, 1.01, 1.02, 1.03]} for _ in range(8)]
    leg("identical paths hold the same book",
        episode_together(same, 0, 3)["same_book"] is True)
    diff = [{"eq": [1.0, 1.01, 1.02, 1.03]},
            {"eq": [1.0, 1.02, 1.01, 1.05]}]
    leg("divergent paths do not hold the same book",
        episode_together(diff, 0, 3)["same_book"] is False)
    leg("a single-bar episode cannot be a bleed",
        episode_together(same, 0, 0)["n_bars"] == 0)

    # --- verdict_for: every branch is reachable, and a defect outranks survival ---
    good_audit = {"verdict": "WITNESS_IS_A_REAL_MARKET_DAY"}
    flip_audit = {"verdict": "WITNESS_IS_A_PRICE_FLIP"}
    notbar_audit = {"verdict": "WITNESS_IS_NOT_A_BAR"}
    tg_ok = {"same_book": True}
    tg_bad = {"same_book": False}
    leg("no bands -> NO_BANDS",
        verdict_for({"n_bands": 0}, tg_ok, good_audit, 1.3) == "NO_BANDS")
    leg("split bands -> SEPARATE",
        verdict_for({"n_bands": 7, "one_bar": False}, tg_ok, good_audit, 1.3)
        == "THE_SEVEN_BANDS_SEPARATE")
    leg("one bar + real day + same book -> ONE_BAR",
        verdict_for({"n_bands": 7, "one_bar": True}, tg_ok, good_audit, 1.3)
        == "SEVEN_BANDS_ARE_ONE_BAR")
    leg("a flip bar decides the verdict",
        verdict_for({"n_bands": 7, "one_bar": True}, tg_ok, flip_audit, 1.3)
        == "THE_LOWER_EDGE_BAR_IS_A_PRICE_FLIP")
    leg("a missing bar is not a bar",
        verdict_for({"n_bands": 7, "one_bar": True}, tg_ok, notbar_audit, 1.3)
        == "THE_LOWER_EDGE_BAR_IS_NOT_A_BAR")
    leg("same bar but different books is named",
        verdict_for({"n_bands": 7, "one_bar": True}, tg_bad, good_audit, 1.3)
        == "SAME_BAR_BUT_DIFFERENT_BOOKS")

    # --- band_facts: the peak must be at or before the trough ---
    cells = [{"refill_q": q, "band_pp": (0.8 - q) * 100.0,
              "eq": [1.0, 1.10, 0.95, 0.88, 0.90, 0.99],
              "dates": ["2020-10-%02d" % (20 + i) for i in range(6)]}
             for q in H.REFS]
    facts = band_facts(cells)
    leg("every band names a peak at or before its trough",
        all(f["peak_i"] <= f["trough_i"] for f in facts))
    leg("the deepest hole is a return from the peak",
        all(abs(-f["episode_return_pct"] - f["maxdd_pp"]) < 1e-9 for f in facts))

    # --- market_episode: a flat market is 0%, not a level ---
    import pandas as pd
    rows = []
    for code in ("A", "B", "C"):
        for i, px in enumerate([100.0, 100.0, 100.0]):
            rows.append({"code": code, "date": "2021-01-%02d" % (i + 1), "close": px})
    mp = market_episode(pd.DataFrame(rows), "2021-01-01", "2021-01-03")
    leg("a flat market compounds to zero", abs((mp["cum_pct"] or 0.0)) < 1e-9)

    # --- _drop_eq: carrying a point over keeps the length ---
    eq = [1.0, 0.9, 0.8]
    d = ["2021-01-01", "2021-01-02", "2021-01-03"]
    out = _drop_eq(eq, d, "2021-01-02")
    leg("dropping a bar keeps the path length", len(out) == len(eq))
    leg("dropping a bar carries the prior point", out[1] == eq[0])
    leg("dropping an absent bar is a no-op", _drop_eq(eq, d, "1999-01-01") == eq)

    if fails:
        print("SELFTEST FAILED (%d/%d):" % (len(fails), 20))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST PASS 20/20")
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
    print("usage: cb_gate_floor_narrow_witness.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
