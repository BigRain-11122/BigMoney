"""Is the ADMIT decided by how long the sample is, or by which years are inside it?

r2577 (etf_book_phase_gate_start_sweep) swept the decision start across the panel and
found every ADMIT of the three nobond books sitting in the first half-year of the sample
(5/41, 4/41, 7/41 starts; none after 2020-07). But a start sweep moves two things at
once and the receipt could not tell them apart:

    which calendar years are inside the sample   (a 2020-01 entry sees 2020..2026)
    how long the sample is                       (6.9 years vs 4.0 years)

This face separates them by putting every cell on a complete calendar-year boundary:

    cell = (entry, h),  h in (4, 5, 6),  cell ends at 1 January of entry.year + h

so the LAST year of every cell is complete, the only partial year is the first one
(identical across the h values of the same entry), and `Y.yearly_returns` -- which reads
each year as last/first inside that year -- is unchanged for the complete years however
far the cell is cut. Truncating a level curve at 1 January therefore removes whole years
and nothing else.

    composition axis = every cell with h = 4 (uniform length; the blocks are
                       2020-2023, 2021-2024, 2022-2025 -- different years, same length)
    length axis      = the producer's PHASE_STARTS entries read at h = 4, 5, 6
                       (same entry, whole years added one at a time)

RULE (frozen before the read, printed into the receipt):

  a book ADMITS in a cell when candidate_year_gate.admission_block says ADMIT on that
  cell's own yearly returns -- the frozen gate, imported, never retuned here.

  H4   = cells with h = 4 (one per entry, all evaluable entries)
  LEN  = cells on the length entries (candidate_year_gate_phases.PHASE_STARTS) with
         h in (4, 5, 6)

    no ADMIT in H4 and no ADMIT in LEN        -> ADMIT_NOWHERE_IN_GRID
    no ADMIT in H4, at least one in LEN       -> ADMIT_NEEDS_LENGTH_NOT_YEARS
    every H4 ADMIT sits in the earliest entry year present in the grid
                                              -> ADMIT_TRACKS_THE_YEARS
    H4 ADMITs in two or more entry years      -> ADMIT_SURVIVES_THE_YEARS

  Printed beside the state, never folded into it:
    admit_rate_h4, admits_by_entry_year, bind_counts (which frozen check refuses each
    group), and per-cell failing_checks plus the gate's own full-years-only diagnostics
    (r1934: the partial first year is disclosed, never switched off).

Read-only over shared faces: the engine is imported (candidate_year_gate_phases.arm ->
etf_robust_pf.open_to_open_equity, the published repricing) and this face writes only its
own receipt.

Usage:
    python scripts/etf_book_phase_gate_horizon_grid.py run [--max-entries=N]
    python scripts/etf_book_phase_gate_horizon_grid.py check
    python scripts/etf_book_phase_gate_horizon_grid.py selftest
"""
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pandas as pd  # noqa: E402

import candidate_year_gate as G  # noqa: E402
import candidate_year_gate_phases as P  # noqa: E402
import etf_book_scale_floor as S  # noqa: E402
import etf_book_year_gate as Y  # noqa: E402
import etf_equity_alpha as A  # noqa: E402

OUT = os.path.join(ROOT, "results", "etf_book_phase_gate_horizon_grid.json")

STEP_BARS = 20            # one rebalance block, the same step r2577 used
FIRST_ENTRY = P.PHASE_STARTS[0]
LAST_ENTRY_YEAR = 2022    # last entry year that still leaves four complete years
HORIZONS = (4, 5, 6)
MIN_HORIZON = 4           # the gate reads Y4, so fewer than four years cannot be read
ADMIT = "ADMIT"

RULE = {
    "cell": ("(entry, h) with h in %s; the cell ends at 1 January of entry.year + h, so "
             "every cell's last year is complete and only its first year is partial "
             "(the same first year for all h of one entry)" % (list(HORIZONS),)),
    "composition_axis": "all evaluable entries read at h = 4 (uniform length)",
    "length_axis": ("the producer's PHASE_STARTS entries read at h = %s (same entry, whole "
                    "years added)" % (list(HORIZONS),)),
    "admit_word": ("candidate_year_gate.admission_block verdict == ADMIT on that cell's own "
                   "yearly returns (frozen gate, imported)"),
    "states": {
        "ADMIT_NOWHERE_IN_GRID": "no cell admits at h=4 and no length entry admits",
        "ADMIT_NEEDS_LENGTH_NOT_YEARS": "nothing admits at h=4, something admits at h>=5",
        "ADMIT_TRACKS_THE_YEARS": "every h=4 ADMIT sits in the earliest entry year",
        "ADMIT_SURVIVES_THE_YEARS": "h=4 ADMITs appear in two or more entry years",
    },
    "disclosure": ("the first year of a cell is partial (entry mid-year); the gate counts "
                   "partial calendar years in Y3/Y4 by design, so every cell also prints "
                   "the gate's full-years-only diagnostics and the verdict they would give "
                   "-- printed, never switched"),
    "independence": ("cells overlap in calendar years and share one panel; the rates are "
                     "shares over entries, not probabilities, and carry no p-value"),
}


# ---------------------------------------------------------------------------------------
# arithmetic


def end_for(entry, h):
    """1 January of entry.year + h -- the cell boundary, always a complete-year edge."""
    d = pd.Timestamp(entry)
    return pd.Timestamp(year=int(d.year) + int(h), month=1, day=1)


def evaluable(entry, h, last_bar):
    """A cell exists only when its boundary is inside the panel (no future data)."""
    return end_for(entry, h) <= pd.Timestamp(last_bar) + pd.Timedelta(days=1)


def truncate(ser, end):
    return ser[ser.index < pd.Timestamp(end)]


def full_years_only(years):
    """Drop the first (partial) year -- the diagnostic, not the gate."""
    ks = sorted(years)
    return {k: years[k] for k in ks[1:]} if len(ks) > 1 else {}


def cell_read(ser, entry, h, cap):
    """One cell: the same level curve cut at 1 January of entry.year + h."""
    end = end_for(entry, h)
    part = truncate(ser, end)
    yrs = Y.yearly_returns(part)
    st = A.stats2(part, "p")
    blk = G.admission_block(yrs, cap, None, st.get("cagr"))
    full = G.admission_block(full_years_only(yrs), cap, None, st.get("cagr"))
    first_year = str(min(yrs)) if yrs else None
    return {
        "entry": pd.Timestamp(entry).strftime("%Y-%m-%d"),
        "entry_year": int(pd.Timestamp(entry).year),
        "horizon_years": int(h),
        "end": end.strftime("%Y-%m-%d"),
        "verdict": blk["verdict"],
        "verdict_full_years_only": full["verdict"],
        "top2_share": blk["year_metrics"].get("top2_share"),
        "cagr_pct": blk["cagr_pct"],
        "sharpe": None if st.get("sharpe") is None else round(float(st["sharpe"]), 4),
        "maxdd": None if st.get("maxdd") is None else round(float(st["maxdd"]), 4),
        "n_years": len(yrs),
        "first_year": first_year,
        "first_year_bars": (yrs.get(first_year) or {}).get("bars") if first_year else None,
        "years": {y: {"net_pct": round(v["net_pct"], 4), "cohorts": v["cohorts"],
                      "bars": v["bars"]} for y, v in yrs.items()},
        "failing_checks": [k for k, v in blk["checks"].items() if v is False],
    }


# ---------------------------------------------------------------------------------------
# the frozen word


def classify(rows, first_entry_year=None):
    """rows: cell dicts -> the frozen four-word state plus its evidence."""
    h4 = [r for r in rows if int(r["horizon_years"]) == 4]
    entries = {r["entry"] for r in rows}
    length_rows = [r for r in rows
                   if r["entry"] in P.PHASE_STARTS and int(r["horizon_years"]) in HORIZONS]
    admits_h4 = [r for r in h4 if r["verdict"] == ADMIT]
    admits_len = [r for r in length_rows if r["verdict"] == ADMIT]

    if first_entry_year is None:
        first_entry_year = min((r["entry_year"] for r in rows), default=None)

    years_with_admit = sorted({r["entry_year"] for r in admits_h4})
    if not admits_h4 and not admits_len:
        state = "ADMIT_NOWHERE_IN_GRID"
        reason = ("no cell admits: %d h=4 cells and %d length cells, all refused or "
                  "conditional" % (len(h4), len(length_rows)))
    elif not admits_h4:
        state = "ADMIT_NEEDS_LENGTH_NOT_YEARS"
        reason = ("nothing admits at h=4 but %d cell(s) admit at h>=5 (%s)"
                  % (len(admits_len),
                     ", ".join("%s h%d" % (r["entry"], r["horizon_years"])
                               for r in admits_len)))
    elif years_with_admit == [first_entry_year]:
        state = "ADMIT_TRACKS_THE_YEARS"
        reason = ("every h=4 ADMIT is an entry from %s (%d of %d); entries from later "
                  "years never admit at the same length"
                  % (first_entry_year, len(admits_h4), len(h4)))
    else:
        state = "ADMIT_SURVIVES_THE_YEARS"
        reason = ("h=4 ADMITs appear in entry years %s (%d of %d)"
                  % (years_with_admit, len(admits_h4), len(h4)))

    bind = {}
    for r in h4:
        for c in r["failing_checks"]:
            bind[c] = bind.get(c, 0) + 1
    return {
        "state": state,
        "reason": reason,
        "n_cells": len(rows),
        "n_h4_cells": len(h4),
        "n_h4_admit": len(admits_h4),
        "admit_rate_h4": round(len(admits_h4) / float(len(h4)), 4) if h4 else None,
        "admits_by_entry_year_h4": {str(y): sum(1 for r in h4 if r["entry_year"] == y
                                                and r["verdict"] == ADMIT)
                                    for y in sorted({r["entry_year"] for r in h4})},
        "entries_seen": len(entries),
        "n_length_cells": len(length_rows),
        "n_length_admit": len(admits_len),
        "length_entry_verdicts": {"%s h%d" % (r["entry"], r["horizon_years"]): r["verdict"]
                                  for r in length_rows},
        "bind_counts_h4": bind,
        "top2_median_h4": (round(float(statistics.median(
            [r["top2_share"] for r in h4 if r["top2_share"] is not None])), 4)
            if any(r["top2_share"] is not None for r in h4) else None),
    }


# ---------------------------------------------------------------------------------------
# grid + run


def build_entries(index, first=FIRST_ENTRY, step=STEP_BARS, last_entry_year=LAST_ENTRY_YEAR,
                  max_entries=None):
    idx = [pd.Timestamp(d) for d in index]
    first = pd.Timestamp(first)
    start_i = next((i for i, d in enumerate(idx) if d >= first), None)
    if start_i is None:
        return []
    entries = []
    for i in range(start_i, len(idx), step):
        d = idx[i]
        if d.year > last_entry_year:
            break
        entries.append(d.strftime("%Y-%m-%d"))
    for s in P.PHASE_STARTS:
        if s not in entries:
            entries.append(s)
    entries = sorted(set(entries))
    if max_entries:
        entries = entries[:int(max_entries)]
    return entries


def run(max_entries=None):
    t0 = time.time()
    close, openp, amt, sc, _n = S.nobond_universe()
    cap = S.published_capacity()
    last_bar = close.index[-1]
    entries = build_entries(close.index, max_entries=max_entries)

    books = []
    for label, vt, floor in P.ARMS:
        rows = []
        for entry in entries:
            ser, _turn = P.arm(close, openp, amt, sc, vt, floor, entry)
            for h in HORIZONS:
                if not evaluable(entry, h, last_bar):
                    continue
                rows.append(cell_read(ser, entry, h, cap))
        agg = classify(rows, first_entry_year=min(int(pd.Timestamp(e).year)
                                                  for e in entries))
        books.append({"book": label, "vol_target": vt, "vol_floor": floor,
                      "adjudication": agg, "cells": rows})
        print("%-26s -> %-30s %s" % (label, agg["state"], agg["reason"]), flush=True)
        print("%-26s    h4 admit %d/%d (rate %s) by entry year %s; bind %s"
              % ("", agg["n_h4_admit"], agg["n_h4_cells"], agg["admit_rate_h4"],
                 agg["admits_by_entry_year_h4"], agg["bind_counts_h4"]), flush=True)

    out = {
        "face": "etf_book_phase_gate_horizon_grid",
        "evidence_cutoff": str(last_bar.date()),
        "asof": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "question": ("r2577 found every ADMIT in the first half-year of the panel: is that "
                     "the sample LENGTH or the sample YEARS?"),
        "rule": RULE,
        "gate_lines_imported": {
            "positive_years_share": G.POSITIVE_YEARS_SHARE,
            "worst_year_floor_pp": G.WORST_YEAR_FLOOR_PP,
            "top2_share_max": G.TOP2_SHARE_MAX,
            "capacity_floor_cny": G.CAPACITY_FLOOR_CNY,
            "from": "candidate_year_gate",
        },
        "engine_imported": ("candidate_year_gate_phases.arm -> "
                            "etf_robust_pf.open_to_open_equity (published repricing, "
                            "rebal 20, n_hold 5, cost 0.0010)"),
        "data": {"universe": int(close.shape[1]), "bars": int(close.shape[0]),
                 "first_bar": str(close.index[0].date()), "last_bar": str(last_bar.date()),
                 "capacity_cny_1day_5pct": cap},
        "grid": {"entries": entries, "n_entries": len(entries), "step_bars": STEP_BARS,
                 "horizons": list(HORIZONS), "last_entry_year": LAST_ENTRY_YEAR,
                 "length_entries": list(P.PHASE_STARTS),
                 "first_entries": {"h%d" % h: next((e for e in entries
                                                    if evaluable(e, h, last_bar)), None)
                                   for h in HORIZONS}},
        "books": books,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("wrote %s  (%d entries, %d arms, %.1fs)"
          % (os.path.basename(OUT), len(entries), len(P.ARMS), out["elapsed_sec"]))
    return out


# ---------------------------------------------------------------------------------------
# check


def rederive_cell(cell, cap):
    """Re-run the frozen gate on the cell's own stored yearly returns -- no engine."""
    years = {y: {"net_pct": v["net_pct"], "cohorts": v["cohorts"], "bars": v["bars"]}
             for y, v in cell["years"].items()}
    cagr = None if cell["cagr_pct"] is None else cell["cagr_pct"] / 100.0
    return G.admission_block(years, cap, None, cagr)["verdict"]


def check():
    if not os.path.exists(OUT):
        print("CHECK FAILED no receipt at %s" % OUT)
        return 2
    with open(OUT, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    cap = d["data"].get("capacity_cny_1day_5pct")
    problems = []
    for b in d.get("books", []):
        rows = b.get("cells") or []
        agg = b.get("adjudication") or {}
        redo = classify(rows, first_entry_year=min(r["entry_year"] for r in rows)
                        if rows else None)
        for k in ("state", "n_h4_cells", "n_h4_admit", "admit_rate_h4",
                  "admits_by_entry_year_h4", "n_length_admit", "bind_counts_h4"):
            if k in agg and redo.get(k) != agg.get(k):
                problems.append("%s: %s stored %r re-derives %r"
                                % (b["book"], k, agg.get(k), redo.get(k)))
        for c in rows:
            again = rederive_cell(c, cap)
            if again != c["verdict"]:
                problems.append("%s: cell %s h%d stored %s gate re-derives %s"
                                % (b["book"], c["entry"], c["horizon_years"],
                                   c["verdict"], again))
            if not str(c["end"]).endswith("-01-01"):
                problems.append("%s: cell %s h%d end %s is not a 1-January boundary"
                                % (b["book"], c["entry"], c["horizon_years"], c["end"]))
            if int(c["horizon_years"]) not in HORIZONS:
                problems.append("%s: cell %s horizon %s outside the frozen set"
                                % (b["book"], c["entry"], c["horizon_years"]))
        # shape: every entry the receipt lists must carry an h=4 cell (the composition axis)
        have_h4 = {c["entry"] for c in rows if int(c["horizon_years"]) == 4}
        for e in d["grid"]["entries"]:
            if e not in have_h4 and evaluable(e, 4, d["data"]["last_bar"]):
                problems.append("%s: entry %s is evaluable at h=4 but has no h=4 cell"
                                % (b["book"], e))
    if "evidence_cutoff" not in d:
        problems.append("receipt carries no evidence_cutoff")
    if d.get("evidence_cutoff") != d["data"].get("last_bar"):
        problems.append("evidence_cutoff %r != data.last_bar %r"
                        % (d.get("evidence_cutoff"), d["data"].get("last_bar")))
    if problems:
        print("CHECK FAILED %d problem(s)" % len(problems))
        for p in problems[:12]:
            print("  - %s" % p)
        return 1
    print("CHECK OK books=%d entries=%d cutoff=%s"
          % (len(d.get("books", [])), d["grid"]["n_entries"], d["evidence_cutoff"]))
    for b in d["books"]:
        a = b["adjudication"]
        print("  %-26s %-30s h4 %d/%d %s" % (b["book"], a["state"], a["n_h4_admit"],
                                             a["n_h4_cells"], a["bind_counts_h4"]))
    return 0


# ---------------------------------------------------------------------------------------
# selftest (synthetic -- no engine, no network, no receipt)


def selftest():
    fails = []
    n = [0]

    def leg(name, cond):
        n[0] += 1
        if not cond:
            fails.append(name)

    def cell(entry, h, verdict, entry_year=None):
        return {"entry": entry, "entry_year": entry_year or int(entry[:4]),
                "horizon_years": h, "end": "%d-01-01" % (int(entry[:4]) + h),
                "verdict": verdict, "verdict_full_years_only": verdict,
                "top2_share": 0.6, "cagr_pct": 8.0, "sharpe": 0.9, "maxdd": -0.1,
                "n_years": h, "first_year": entry[:4], "first_year_bars": 12,
                "years": {}, "failing_checks": []}

    # 1-4: the four frozen words
    only_first = [cell("2020-01-01", 4, "ADMIT"), cell("2021-01-04", 4, "REFUSE"),
                  cell("2022-01-03", 4, "CONDITIONAL")]
    leg("L1 admits only in the earliest entry year -> ADMIT_TRACKS_THE_YEARS",
        classify(only_first, first_entry_year=2020)["state"] == "ADMIT_TRACKS_THE_YEARS")
    spread = [cell("2020-01-01", 4, "ADMIT"), cell("2021-01-04", 4, "ADMIT")]
    leg("L2 admits in two entry years -> ADMIT_SURVIVES_THE_YEARS",
        classify(spread, first_entry_year=2020)["state"] == "ADMIT_SURVIVES_THE_YEARS")
    length_only = [cell("2020-01-01", 4, "CONDITIONAL"),
                   cell("2020-01-01", 6, "ADMIT"),
                   cell("2021-01-04", 4, "REFUSE")]
    leg("L3 nothing at h=4, admits at h=6 -> ADMIT_NEEDS_LENGTH_NOT_YEARS",
        classify(length_only, first_entry_year=2020)["state"]
        == "ADMIT_NEEDS_LENGTH_NOT_YEARS")
    leg("L4 nothing anywhere -> ADMIT_NOWHERE_IN_GRID",
        classify([cell("2020-01-01", 4, "REFUSE")], first_entry_year=2020)["state"]
        == "ADMIT_NOWHERE_IN_GRID")

    # 5-6: boundaries
    leg("L5 end is 1 January of entry.year + h",
        end_for("2020-07-15", 4) == pd.Timestamp("2024-01-01"))
    leg("L6 a cell past the last bar is not evaluable",
        not evaluable("2020-01-01", 7, "2026-12-04")
        and evaluable("2020-01-01", 6, "2026-12-04"))

    # 7: grid shape -- step, entry-year bound, phases present
    idx = pd.bdate_range("2019-12-20", "2026-12-04")
    g = build_entries(idx)
    leg("L7 entries step by 20 bars, stop at 2022, and include the phase starts",
        all(e in g for e in P.PHASE_STARTS)
        and max(int(e[:4]) for e in g) == LAST_ENTRY_YEAR
        and len(g) > 10)

    # 8: the arithmetic the whole face rests on -- cutting at 1 January removes whole
    #    years and leaves every complete year's return bit-identical
    lv = pd.Series(1.0, index=pd.bdate_range("2020-01-01", "2025-06-30"))
    lv = lv * pd.Series([1.0004] * len(lv), index=lv.index).cumprod()
    full = Y.yearly_returns(lv)
    cut = Y.yearly_returns(truncate(lv, "2024-01-01"))
    leg("L8 truncation keeps every complete year's return identical",
        "2020" in cut and "2023" in cut and "2024" not in cut
        and all(abs(cut[y]["net_pct"] - full[y]["net_pct"]) < 1e-9 for y in cut))

    # 9-10: check's own teeth -- a hand-edited verdict and a missing h=4 cell are caught
    good = {"years": {"2020": {"net_pct": 10.0, "cohorts": 12, "bars": 240},
                      "2021": {"net_pct": 5.0, "cohorts": 12, "bars": 240}},
            "cagr_pct": 8.0}
    leg("L9a a cell re-derives from its own years", rederive_cell(good, 2e9) in
        ("ADMIT", "CONDITIONAL", "REFUSE", "CAPACITY_LIMITED"))
    tampered = dict(good)
    tampered["years"] = {"2020": {"net_pct": 10.0, "cohorts": 12, "bars": 240},
                         "2021": {"net_pct": -40.0, "cohorts": 12, "bars": 240}}
    leg("L9b changing a year changes the verdict (the gate is really reading it)",
        rederive_cell(tampered, 2e9) != rederive_cell(good, 2e9))
    rows = [cell("2020-01-01", 4, "ADMIT"), cell("2021-01-04", 4, "REFUSE")]
    leg("L10 the composition axis is defined by h=4 rows only",
        classify([c for c in rows] + [cell("2020-01-01", 6, "REFUSE")],
                 first_entry_year=2020)["n_h4_cells"] == 2)

    # 11: the bind tally counts the frozen checks, not the verdict
    r = cell("2020-01-01", 4, "REFUSE")
    r["failing_checks"] = ["positive_years_share", "worst_year_floor_pp"]
    leg("L11 bind_counts_h4 tallies failing checks",
        classify([r], first_entry_year=2020)["bind_counts_h4"]
        == {"positive_years_share": 1, "worst_year_floor_pp": 1})

    # 12: full-years-only is printed, never consulted by classify
    mix = cell("2020-01-01", 4, "REFUSE")
    mix["verdict_full_years_only"] = "ADMIT"
    leg("L12 the full-years-only diagnostic cannot upgrade the state",
        classify([mix], first_entry_year=2020)["state"] == "ADMIT_NOWHERE_IN_GRID")

    # 13: an empty book is not silently a pass
    leg("L13 an empty book refuses to be ADMIT_SURVIVES_THE_YEARS",
        classify([], first_entry_year=2020)["state"] == "ADMIT_NOWHERE_IN_GRID")

    total = n[0]
    if fails:
        print("SELFTEST FAILED %d/%d" % (len(fails), total))
        for f in fails:
            print("  - %s" % f)
        return 1
    print("SELFTEST OK %d/%d" % (total, total))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        max_entries = None
        for a in argv[2:]:
            if a.startswith("--max-entries="):
                max_entries = int(a.split("=", 1)[1])
        run(max_entries=max_entries)
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("unknown command %r" % cmd)
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
