"""Are the ETF book's 16 parameter cells 16 books -- or one list printed 16 times?

WHAT THIS FACE IS FOR
---------------------
r2692 (scripts/etf_book_split_capacity_alloc.py) closed the split-capacity question by
ARITHMETIC on published faces: every cell draws on the same name universe, so the book's
capacity is the widest single cell, not the sum of caps. That reading rested on an
assumption it could not test: that the cells hold the same names. This face measures the
assumption, from the engine's own books.

WHAT IS MEASURED (all replayed by the engine, nothing copied)
-------------------------------------------------------------
  lists    -- the held book of every cell at every rebalance. Base cells replay through
              etf_walkforward_capacity.run_book (the frontier's own path) with the held
              book rebuilt from the same score row the engine ranks; the rebuild is
              cross-checked against every recorded turnover number, so it cannot drift
              onto a second strategy. Vol-target cells replay through
              etf_book_capacity_year_frontier.run_vt (hook + diag, the published path).
  identity -- same n_hold, different vol target: the names must be identical at every
              date (the overlay only scales weights). Measured, not assumed; the face
              refuses to publish if any same-n pair differs.
  nesting  -- smaller n vs larger n at the same date. If one score ranks one list, N20
              must be a subset of N40. The measured subset ratio is printed; anything
              below 1.0 means the two cells rank different lists.
  pair cap -- run two cells together on the same capital unit: add their per-name trade
              deltas on each date, apply the published p90(max delta/ADV) ruler, read the
              capacity of the PAIR. Two reference points:
                  harmonic = 1/(1/capA + 1/capB)
                    exactly what two identical deltas give under one shared budget
                  additive = capA + capB
                    the split story: disjoint names, capacities add
  binding  -- which names the capacity is actually stuck on, per cell and per pair
              (the p90 binding name, counted across rebalances).

VERDICT RULES (fixed before the run, pinned by selftest legs)
-------------------------------------------------------------
  pair_ratio = pair_cap / harmonic
    FULLY_SHARED       <= 1.05    two cells spend one budget
    PARTLY_SHARED      <= 1.50
    MOSTLY_INDEPENDENT >  1.50
  headline
    ONE_LIST_PRINTED_N_TIMES   every same-n pair is list-identical AND every smaller book
                               is a subset of every larger one -> the 16 cells are 4
                               nested lists
    CELLS_SHARE_ONE_BUDGET     lists differ somewhere but no pair buys capacity
    SOME_CELLS_ADD_CAPACITY    at least one pair reaches MOSTLY_INDEPENDENT

REPRODUCTION GATE
-----------------
Every cell's cagr and 5%-ADV capacity must reproduce results/etf_book_capacity_year_frontier
.json within REPRO_CAGR_TOL / REPRO_CAP_TOL (the frontier's own repro tolerances). If a
cell drifts, the panel or an engine moved and nothing is published (INPUT_DRIFT).

Usage
-----
  python scripts/etf_book_cell_overlap_witness.py run
  python scripts/etf_book_cell_overlap_witness.py check
  python scripts/etf_book_cell_overlap_witness.py selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
import etf_book_capacity_year_frontier as F
from config import PATHS

OUT = os.path.join(PATHS.results_dir, "etf_book_cell_overlap_witness.json")
FRONTIER = os.path.join(PATHS.results_dir, "etf_book_capacity_year_frontier.json")

N_LIST = (20, 30, 35, 40)
VT_LIST = (None, 0.12, 0.10, 0.08)

REPRO_CAGR_TOL = 0.005   # relative, the frontier's own repro tolerance
REPRO_CAP_TOL = 0.02     # relative, the frontier's own CAP_TOL

PAIR_RATIO_SHARED = 1.05   # pair_cap / harmonic at or below this = one budget
PAIR_RATIO_INDEP = 1.50    # above this = capacities mostly add

# pairs worth quoting: same n across the widest vol span, adjacent n, the extremes
PAIR_SPECS = (
    [(n, None, n, 0.08) for n in N_LIST]                     # 4: widest vt span, same names
    + [(20, None, 30, None), (30, None, 35, None),
       (35, None, 40, None), (20, None, 40, None)]           # 4: nesting depth
)


def cell_name(n, vt):
    return F.cell_name(n, vt)


def _load(path, encoding="utf-8"):
    with open(path, encoding=encoding) as fh:
        return json.load(fh)


# ---------------------------------------------------------------- books from the engine

def rebuild_base(close, openp, amt, score, n):
    """Base cell on the frontier's own path, with the held book rebuilt from the same
    score row the engine ranks, cross-checked against every recorded turnover number."""
    ser, trades = W.run_book(close, openp, amt, score, F.REBAL, n, record_trades=True)
    books, prev = [], {}
    for t in trades:
        d = t["date"]
        s = score.loc[d].dropna()
        picks = list(s.nlargest(n).index)
        w = {p: 1.0 / n for p in picks}
        turn = sum(abs(w.get(k, 0.0) - prev.get(k, 0.0)) for k in set(w) | set(prev))
        if abs(turn - t["turnover"]) > 1e-9:
            raise RuntimeError(
                "rebuilt book does not reproduce recorded turnover at %s: %.12f vs %.12f"
                % (d, turn, t["turnover"]))
        books.append((d, w))
        prev = w
    return ser, trades, books


def build_cell(panel_full, panel_bf, score, n, vt):
    """One cell's curve, books and (where applicable) scale diagnostics.

    Base cells replay on the bond-free slice (the frontier's own calling convention);
    vol-target cells replay on the full panel with the masked score (also the frontier's
    own convention). The masked score keeps both paths on the same bond-free names.
    """
    if vt is None:
        ser, trades, books = rebuild_base(*panel_bf, score, n)
        return {"ser": ser, "books": books, "trades": trades,
                "scale_stats": {"rebalances": len(trades), "avg_scale": 1.0,
                                "min_scale": 1.0, "binds_share": 0.0}}
    ser, turn, books, diag = F.run_vt(*panel_full, score, n, vt)
    return {"ser": ser, "books": books, "trades": None,
            "scale_stats": F.scale_stats(diag)}


# ------------------------------------------------------------------------ name readings

def list_pair_stats(books_a, books_b):
    """Subset ratio and Jaccard between two book paths, one row per shared date.

    Cells with different n_hold can hold different date grids: a rebalance where fewer
    than n_hold names clear the eligibility gates is skipped by the wider book only.
    The shared-date reading stays valid (both books are at their last known holding on
    any date either is quoted on); the grid difference is reported, not hidden.
    """
    da = dict(books_a)
    db = dict(books_b)
    dates = sorted(set(da) & set(db))
    subset, jac = [], []
    for d in dates:
        na, nb = set(da[d]), set(db[d])
        if not na or not nb:
            continue
        subset.append(len(na & nb) / float(min(len(na), len(nb))))
        jac.append(len(na & nb) / float(len(na | nb)))
    return {
        "dates": len(dates),
        "dates_a": len(da),
        "dates_b": len(db),
        "grid_identical": set(da) == set(db),
        "median_subset_ratio": round(float(np.median(subset)), 6) if subset else None,
        "min_subset_ratio": round(float(np.min(subset)), 6) if subset else None,
        "all_subset": bool(subset) and min(subset) >= 1.0 - 1e-12,
        "identical": bool(subset) and min(subset) >= 1.0 - 1e-12 and max(subset) <= 1.0 + 1e-12,
        "median_jaccard": round(float(np.median(jac)), 6) if jac else None,
    }


def merge_books(*book_lists):
    """Add the per-name held weights of several cells on one capital unit.

    Each book only quotes on its own rebalance dates; a book that did not trade on a
    date still holds what it last held, so the merged trade flow on the union of the
    grids is the sum of each book's own flow (the missing side contributes a zero
    delta). This is the right reading for "run both cells at once".
    """
    grids = [dict(b) for b in book_lists]
    dates = sorted(set().union(*[set(g) for g in grids]))
    out = []
    cur = [{} for _ in grids]
    for d in dates:
        w = {}
        for i, g in enumerate(grids):
            if d in g:
                cur[i] = g[d]
            for k, v in cur[i].items():
                w[k] = w.get(k, 0.0) + v
        out.append((d, w))
    return out


def binding_names(books, amt, top=5):
    """Which names the capacity is stuck on: the per-rebalance binding name, counted."""
    cnt = Counter()
    prev = {}
    for d, w in books:
        if d in amt.index:
            a = amt.loc[d]
            best, bestv = None, 0.0
            for sym in set(w) | set(prev):
                dw = abs(w.get(sym, 0.0) - prev.get(sym, 0.0))
                v = a.get(sym, np.nan)
                if dw > 0 and np.isfinite(v) and v > 0:
                    r = dw / v
                    if r > bestv:
                        best, bestv = sym, r
            if best is not None:
                cnt[best] += 1
        prev = w
    return [{"name": k, "times_binding": v} for k, v in cnt.most_common(top)]


# -------------------------------------------------------------------------- the verdict

def pair_verdict(ratio):
    if ratio is None:
        return "UNADJUDICABLE"
    if ratio <= PAIR_RATIO_SHARED:
        return "FULLY_SHARED"
    if ratio <= PAIR_RATIO_INDEP:
        return "PARTLY_SHARED"
    return "MOSTLY_INDEPENDENT"


def headline_verdict(identity_all, nesting_all, pair_verdicts):
    if identity_all and nesting_all:
        return "ONE_LIST_PRINTED_N_TIMES"
    if all(v != "MOSTLY_INDEPENDENT" for v in pair_verdicts):
        return "CELLS_SHARE_ONE_BUDGET"
    return "SOME_CELLS_ADD_CAPACITY"


# ------------------------------------------------------------------------------ builder

def build(close=None, openp=None, amt=None, score=None, frontier=None):
    t0 = time.time()
    if frontier is None:
        frontier = _load(FRONTIER)
    published = {c["cell"]: c for c in frontier.get("cells", [])}

    n_flip = None
    if close is None:
        close, openp, amt, feats = E.build_panel()
        close, openp, n_flip = A.repair_flips(close, openp)
        cls = A.classify(close.columns, A.load_class_map(), close)
        cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
        score = E.build_score(close[cols], amt[cols], feats)
        panel_bf = (close[cols], openp[cols], amt[cols])
        amt_u = amt[cols]
        universe = len(cols)
        print("universe", universe, "flips", n_flip, flush=True)
    else:
        panel_bf = (close, openp, amt)   # synthetic panels are already bond-free
        amt_u = amt
        universe = int(close.shape[1])
    panel_full = (close, openp, amt)

    cells, books_by_cell = {}, {}
    for n in N_LIST:
        for vt in VT_LIST:
            name = cell_name(n, vt)
            c = build_cell(panel_full, panel_bf, score, n, vt)
            cap5 = F.cap_from_books(c["books"], amt_u, 0.05)
            cap1 = F.cap_from_books(c["books"], amt_u, 0.01)
            m = A.stats2(c["ser"], name)
            cells[name] = {
                "cell": name,
                "n_hold": n,
                "vol_target": vt,
                "cagr": round(float(m["cagr"]), 6),
                "sharpe": round(float(m["sharpe"]), 4) if np.isfinite(m["sharpe"]) else None,
                "maxdd": round(float(m["maxdd"]), 6),
                "cap_5pct_cny": cap5,
                "cap_1pct_cny": cap1,
                "scale_stats": c["scale_stats"],
                "names_last_book": len(c["books"][-1][1]) if c["books"] else 0,
                "last_book_sample": sorted(c["books"][-1][1])[:8] if c["books"] else [],
                "binding_names": binding_names(c["books"], amt_u),
            }
            pub = published.get(name)
            if pub:
                cells[name]["published"] = {
                    "cagr": pub.get("cagr"),
                    "aum_5pct": pub.get("aum_5pct"),
                }
            books_by_cell[name] = c["books"]
            print("cell %s cagr %.4f cap5 %.0f" % (name, m["cagr"], cap5 or -1), flush=True)

    # ---- repro gate: every cell must reproduce the published frontier -------------------
    drift = []
    for name, row in cells.items():
        pub = row.get("published")
        if not pub:
            drift.append({"cell": name, "why": "missing_in_published_face"})
            continue
        if pub.get("cagr"):
            rel = abs(row["cagr"] - pub["cagr"]) / abs(pub["cagr"])
            if rel > REPRO_CAGR_TOL:
                drift.append({"cell": name, "field": "cagr",
                              "mine": row["cagr"], "published": pub["cagr"],
                              "rel": round(rel, 6)})
        if pub.get("aum_5pct") and row["cap_5pct_cny"]:
            rel = abs(row["cap_5pct_cny"] - pub["aum_5pct"]) / abs(pub["aum_5pct"])
            if rel > REPRO_CAP_TOL:
                drift.append({"cell": name, "field": "cap_5pct",
                              "mine": row["cap_5pct_cny"], "published": pub["aum_5pct"],
                              "rel": round(rel, 6)})
    repro = {"cagr_tol": REPRO_CAGR_TOL, "cap_tol": REPRO_CAP_TOL,
             "checks": 2 * len(cells), "drift": drift, "reproduced": not drift}

    # ---- identity: same n_hold must hold the same names at every date ------------------
    identity_rows = []
    for n in N_LIST:
        base = cell_name(n, VT_LIST[0])
        for vt in VT_LIST[1:]:
            other = cell_name(n, vt)
            st = list_pair_stats(books_by_cell[base], books_by_cell[other])
            identity_rows.append({"n_hold": n, "a": base, "b": other, **st})
    identity_all = all(r["identical"] for r in identity_rows)

    # ---- nesting: every smaller n must be a subset of every larger n -------------------
    nesting_rows = []
    for i, n1 in enumerate(N_LIST):
        for n2 in N_LIST[i + 1:]:
            a, b = cell_name(n1, None), cell_name(n2, None)
            st = list_pair_stats(books_by_cell[a], books_by_cell[b])
            nesting_rows.append({"small": a, "large": b, **st})
    nesting_all = all(r["all_subset"] for r in nesting_rows)

    # ---- pair capacity: two cells on one capital unit ----------------------------------
    pairs = []
    for (n1, vt1, n2, vt2) in PAIR_SPECS:
        a, b = cell_name(n1, vt1), cell_name(n2, vt2)
        merged = merge_books(books_by_cell[a], books_by_cell[b])
        cap_pair = F.cap_from_books(merged, amt_u, 0.05)
        cap_a = cells[a]["cap_5pct_cny"]
        cap_b = cells[b]["cap_5pct_cny"]
        harmonic = (1.0 / (1.0 / cap_a + 1.0 / cap_b)) if (cap_a and cap_b) else None
        additive = (cap_a + cap_b) if (cap_a and cap_b) else None
        ratio = (cap_pair / harmonic) if (cap_pair and harmonic) else None
        pairs.append({
            "a": a, "b": b,
            "cap_a_cny": cap_a, "cap_b_cny": cap_b,
            "cap_pair_cny": cap_pair,
            "cap_min_cny": min(cap_a, cap_b) if (cap_a and cap_b) else None,
            "harmonic_cny": round(harmonic, 0) if harmonic else None,
            "additive_cny": additive,
            "pair_over_harmonic": round(ratio, 4) if ratio else None,
            "pair_over_min": round(cap_pair / min(cap_a, cap_b), 4)
            if (cap_pair and cap_a and cap_b) else None,
            "verdict": pair_verdict(ratio),
            "binding_names": binding_names(merged, amt_u, top=3),
        })
        print("pair %s + %s cap %.0f vs harmonic %.0f -> %s"
              % (a, b, cap_pair or -1, harmonic or -1, pair_verdict(ratio)), flush=True)

    # ---- quartet: all four lists at once (the "split everything" ceiling) --------------
    quartet_cells = [cell_name(n, None) for n in N_LIST]
    merged4 = merge_books(*[books_by_cell[c] for c in quartet_cells])
    cap4 = F.cap_from_books(merged4, amt_u, 0.05)
    caps4 = [cells[c]["cap_5pct_cny"] for c in quartet_cells]
    harmonic4 = 1.0 / sum(1.0 / c for c in caps4)
    quartet = {
        "cells": quartet_cells,
        "cap_quartet_cny": cap4,
        "harmonic4_cny": round(harmonic4, 0),
        "additive4_cny": sum(caps4),
        "quartet_over_harmonic": round(cap4 / harmonic4, 4) if cap4 else None,
        "widest_cell": max(quartet_cells, key=lambda c: cells[c]["cap_5pct_cny"]),
        "widest_cell_cap_cny": max(caps4),
        "quartet_over_widest": round(cap4 / max(caps4), 4) if cap4 else None,
        "verdict": pair_verdict(cap4 / harmonic4 if cap4 else None),
    }

    headline = headline_verdict(identity_all, nesting_all,
                                [p["verdict"] for p in pairs])
    cutoff = str(close.index[-1].date()) if close is not None and len(close) else None
    return {
        "artifact": "etf_book_cell_overlap_witness",
        "question": ("do the 16 parameter cells hold 16 different name lists, and what "
                     "does that say about buying capacity by splitting the wallet"),
        "evidence_cutoff": cutoff,
        "panel": {"universe": universe, "flips_repaired": n_flip},
        "cells": list(cells.values()),
        "cells_seen": len(cells),
        "repro": repro,
        "list_identity": {"rows": identity_rows, "all_identical": identity_all},
        "nesting": {"rows": nesting_rows, "all_nested": nesting_all},
        "pairs": pairs,
        "quartet": quartet,
        "verdict": headline if repro["reproduced"] else "INPUT_DRIFT",
        "verdict_rule": {
            "pair_full_shared": PAIR_RATIO_SHARED,
            "pair_independent": PAIR_RATIO_INDEP,
            "headline": headline,
        },
        "method_note": (
            "books replayed by the engine: base cells on etf_walkforward_capacity.run_book "
            "(rebuild cross-checked against every recorded turnover), vol-target cells on "
            "etf_book_capacity_year_frontier.run_vt (hook+diag). Capacity always "
            "etf_book_capacity_year_frontier.cap_from_books (p90 max per-name "
            "delta/ADV). Pair capacity = the two held books added on one capital unit. "
            "harmonic = 1/(1/capA+1/capB) is what identical deltas give under one shared "
            "budget; additive = capA+capB is the disjoint-names story."),
        "elapsed_sec": round(time.time() - t0, 2),
    }


# ---------------------------------------------------------------------------------- run

def run():
    res = build()
    if res.get("verdict") == "INPUT_DRIFT":
        print(json.dumps({"status": "INPUT_DRIFT", "repro": res["repro"]},
                         ensure_ascii=False, indent=1))
        return 1
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    q = res["quartet"]
    print("WROTE %s cells=%d verdict=%s" % (os.path.relpath(OUT, ROOT),
                                            res["cells_seen"], res["verdict"]))
    print("  identity_all=%s nesting_all=%s"
          % (res["list_identity"]["all_identical"], res["nesting"]["all_nested"]))
    print("  quartet cap=%.0f harmonic4=%.0f additive4=%.0f over_widest=%.2f -> %s"
          % (q["cap_quartet_cny"] or -1, q["harmonic4_cny"], q["additive4_cny"] or -1,
             q["quartet_over_widest"] or -1, q["verdict"]))
    return 0


def check(artifact=None, frontier=None):
    art = artifact or _load(OUT)
    fr = frontier or _load(FRONTIER)
    pub = {c["cell"]: c for c in fr.get("cells", [])}
    bad, stale = [], []

    if art.get("cells_seen") != len(N_LIST) * len(VT_LIST):
        bad.append({"why": "cell count", "got": art.get("cells_seen")})
    if not (art.get("repro") or {}).get("reproduced"):
        bad.append({"why": "repro gate failed", "drift": (art.get("repro") or {}).get("drift")})
    if not (art.get("list_identity") or {}).get("all_identical"):
        bad.append({"why": "same-n cells do not share a name list"})
    if not (art.get("nesting") or {}).get("all_nested"):
        bad.append({"why": "smaller books are not subsets of larger ones"})
    for row in art.get("cells", []):
        p = pub.get(row["cell"])
        if not p:
            stale.append({"cell": row["cell"], "why": "missing in frontier"})
            continue
        if p.get("aum_5pct") and row.get("cap_5pct_cny"):
            rel = abs(row["cap_5pct_cny"] - p["aum_5pct"]) / abs(p["aum_5pct"])
            if rel > REPRO_CAP_TOL:
                stale.append({"cell": row["cell"], "field": "cap_5pct", "rel": round(rel, 6)})
        if p.get("cagr") and row.get("cagr"):
            rel = abs(row["cagr"] - p["cagr"]) / abs(p["cagr"])
            if rel > REPRO_CAGR_TOL:
                stale.append({"cell": row["cell"], "field": "cagr", "rel": round(rel, 6)})
    if stale and not bad:
        print(json.dumps({"status": "STALE", "upstream_moved": stale[:8]},
                         ensure_ascii=False, indent=1))
        return 1
    if bad:
        print(json.dumps({"status": "CHECK_FAILED", "issues": bad[:8]},
                         ensure_ascii=False, indent=1))
        return 1
    print("CHECK OK cells=%d verdict=%s quartet_over_widest=%s"
          % (art.get("cells_seen"), art.get("verdict"),
             (art.get("quartet") or {}).get("quartet_over_widest")))
    return 0


# ------------------------------------------------------------------------------ selftest

def _synth(seed=7, n_days=320, n_names=12, amt_level=5e7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2022-01-03", periods=n_days)
    cols = ["T%02d" % i for i in range(n_names)]
    # daily 2% vol random walk -> annualised ~32%: the 8% vol target must bind
    rets = rng.normal(0.0004, 0.02, size=(n_days, n_names))
    close = pd.DataFrame(100.0 * np.exp(np.cumsum(rets, axis=0)), index=idx, columns=cols)
    openp = close.shift(1).bfill()
    amt = pd.DataFrame(amt_level, index=idx, columns=cols)
    # a fixed, known ranking: name i ranks by a smooth trend so books are stable
    rank = np.tile(np.arange(n_names) * -1.0, (n_days, 1))
    score = pd.DataFrame(rank, index=idx, columns=cols)
    return close, openp, amt, score


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    close, openp, amt, score = _synth()
    panel = (close, openp, amt)

    # 1) base cell replays: rebuilt book reproduces the engine's turnover
    try:
        ser_b, trades_b, books_b = rebuild_base(close, openp, amt, score, 4)
        leg("L1 rebuild reproduces every recorded turnover", len(books_b) == len(trades_b))
    except Exception as exc:  # noqa: BLE001
        leg("L1 rebuild reproduces every recorded turnover (%s)" % exc, False)

    # 2) vol target binds (otherwise the identity test proves nothing)
    c_lo = build_cell(panel, panel, score, 4, 0.08)
    leg("L2 vol target actually binds (min scale < 1)", c_lo["scale_stats"]["min_scale"] < 0.999)

    # 3) same n, different vol target -> identical names at every date
    c_hi = build_cell(panel, panel, score, 4, None)
    st = list_pair_stats(c_hi["books"], c_lo["books"])
    leg("L3 vt does not change names (identical sets every date)", st["identical"])

    # 4) nesting: n=3 book is a subset of the n=6 book
    c3 = build_cell(panel, panel, score, 3, None)
    c6 = build_cell(panel, panel, score, 6, None)
    st36 = list_pair_stats(c3["books"], c6["books"])
    leg("L4 smaller book is a subset of the larger one", st36["all_subset"])

    # 5) capacity ruler: held-book reading == trade-list reading on the same book
    cap_books = F.cap_from_books(c_hi["books"], amt, 0.05)
    rows, prev = [], {}
    for d, w in c_hi["books"]:
        rows.append({"date": d,
                     "delta": {k: abs(w.get(k, 0.0) - prev.get(k, 0.0))
                               for k in set(w) | set(prev)}})
        prev = w
    cap_manual = F.cap_from_trades(rows, amt, 0.05)
    leg("L5 held-book ruler == trade-list ruler on the same book",
        abs(cap_books - cap_manual) <= 1.0)

    # 6) two identical deltas under one budget -> capacity halves (harmonic identity)
    merged_same = merge_books(c_hi["books"], c_hi["books"])
    cap_same = F.cap_from_books(merged_same, amt, 0.05)
    leg("L6 same book twice -> half the capacity (harmonic)",
        abs(cap_same - cap_books / 2.0) <= max(2.0, cap_books * 0.01))

    # 7) disjoint books -> pair capacity does not collapse (the opposite pole)
    half = len(close.columns) // 2
    score_a = score.copy()
    score_a.iloc[:, half:] = np.nan   # only first half eligible
    score_b = score.copy()
    score_b.iloc[:, :half] = np.nan   # only second half eligible
    a_book = build_cell(panel, panel, score_a, 3, None)
    b_book = build_cell(panel, panel, score_b, 3, None)
    st_ab = list_pair_stats(a_book["books"], b_book["books"])
    cap_a = F.cap_from_books(a_book["books"], amt, 0.05)
    cap_b = F.cap_from_books(b_book["books"], amt, 0.05)
    merged_ab = merge_books(a_book["books"], b_book["books"])
    cap_ab = F.cap_from_books(merged_ab, amt, 0.05)
    harmonic_ab = 1.0 / (1.0 / cap_a + 1.0 / cap_b)
    leg("L7 disjoint books: zero name overlap", st_ab["median_jaccard"] == 0.0)
    leg("L8 disjoint books: pair capacity clears the harmonic reading",
        cap_ab / harmonic_ab > PAIR_RATIO_INDEP)

    # 9) verdict ladder flips at the fixed lines
    leg("L9 verdict ladder",
        pair_verdict(1.0) == "FULLY_SHARED"
        and pair_verdict(1.2) == "PARTLY_SHARED"
        and pair_verdict(2.0) == "MOSTLY_INDEPENDENT")

    # 10) headline ladder
    leg("L10 headline ladder",
        headline_verdict(True, True, []) == "ONE_LIST_PRINTED_N_TIMES"
        and headline_verdict(False, False, ["FULLY_SHARED"]) == "CELLS_SHARE_ONE_BUDGET"
        and headline_verdict(False, False, ["MOSTLY_INDEPENDENT"]) == "SOME_CELLS_ADD_CAPACITY")

    # 11) merge tolerates different date grids by carrying the last book forward
    #     (a book that did not trade still holds what it last held)
    shorter = [(d, w) for d, w in c_hi["books"][:-3]]
    m = merge_books(c_hi["books"], shorter)
    leg("L11 merge carries a non-trading book forward", len(m) == len(c_hi["books"]))

    # 12) binding names returns names that are actually in the book
    bn = binding_names(c_hi["books"], amt, top=3)
    leg("L12 binding names come from the held book",
        bool(bn) and all(b["name"] in set(close.columns) for b in bn))

    # 13) empty book -> None capacity, not a crash
    leg("L13 empty book gives None, not a crash", F.cap_from_books([], amt, 0.05) is None)

    # 14) list_pair_stats on identical books prints jaccard 1.0
    leg("L14 identical books -> jaccard 1.0",
        list_pair_stats(c_hi["books"], c_hi["books"])["median_jaccard"] == 1.0)

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print(("PASS " if ok else "FAIL ") + name)
    print("SELFTEST %d/%d" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
