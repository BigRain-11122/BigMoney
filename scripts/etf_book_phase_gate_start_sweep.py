"""Is a one-phase ADMIT a property of the book, or a property of where the grid starts?

`candidate_year_gate_phases.py` adjudicates a book over five weekly starts
(2020-01-01 .. 2020-01-29) and r2576 showed the third word was being spent on books whose
five phases all say the same thing. Two books in that receipt are the mirror problem: they
carry exactly ONE ADMIT in five phases --

    nobond_base        ADMIT only at 2020-01-08 (top-2 0.6678), CONDITIONAL at 4 others
    nobond_vt08_floor_050  ADMIT only at 2020-01-01 (top-2 0.6624), CONDITIONAL at 4 others

and one ADMIT out of five says nothing on its own: it is either a book that clears the gate
on most decision grids and got unlucky four times, or a book that clears it once and that
once happens to be one of the five starts we looked at. r2576's next milestone asks the
narrow version of this ("is the ADMIT only the panel's first phase?"). This face asks the
wide version and pays for it: sweep the decision start across the sample, count how often
the gate says ADMIT, and report the share of starts on which the word holds.

RULE (frozen before the read, printed into the receipt):

  grid = every 20th trading bar from the producer's first phase (2020-01-01) forward,
         keeping only starts with >= 4 calendar years of sample left (the gate reads Y4),
         unioned with the producer's own five weekly phases so the two faces are comparable
  for each book:
    n_admit == 0                -> ADMIT_NOT_REPRODUCIBLE   (the receipt's ADMIT is that
                                   one start, not a reading of the book)
    admit_share >= 0.50         -> ADMIT_SURVIVES_THE_START_GRID
    0.25 <= admit_share < 0.50  -> ADMIT_IS_A_MINORITY_START
    admit_share <  0.25         -> ADMIT_IS_START_LUCK
  boundary_only (reported, not part of the state) = every ADMIT start lies within 90
  calendar days of the first grid start -- the r2576 hunch, answered separately so that
  "luck" and "sample edge" are not printed as the same fact.

The starts are NOT independent draws: every grid start shares almost its whole sample with
its neighbours, so `admit_share` is a share of the decision-date dimension, not a
probability, and no p-value is computed from it. What it does buy is the one thing the
five-phase receipt cannot say: whether the word moves when nothing but the start moves.

This face is ADVISORY and read-only over shared faces. It re-uses the producer's engine
(imported, not retyped) and writes only its own result/qualifying files.

Usage:
    python scripts/etf_book_phase_gate_start_sweep.py run [--max-starts=N]
    python scripts/etf_book_phase_gate_start_sweep.py check
    python scripts/etf_book_phase_gate_start_sweep.py selftest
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
import etf_equity_alpha as A  # noqa: E402
import etf_book_scale_floor as S  # noqa: E402
import etf_book_year_gate as Y  # noqa: E402

OUT = os.path.join(ROOT, "results", "etf_book_phase_gate_start_sweep.json")
PRODUCER_RECEIPT = os.path.join(ROOT, "results", "etf_book_phase_gate.json")

STEP_BARS = 20          # one rebalance block == the producer's five-week phase span
MIN_YEARS = 4           # the gate reads Y4, so a start needs four calendar years of runway
BOUNDARY_DAYS = 90      # "same edge of the sample" for the boundary flag
ADMIT = "ADMIT"

RULE = {
    "grid": ("every %d-th trading bar from %s while >= %d calendar years remain, plus the "
             "producer's five weekly phase starts" % (STEP_BARS, P.PHASE_STARTS[0], MIN_YEARS)),
    "states": {
        "ADMIT_NOT_REPRODUCIBLE": "no grid start admits the book",
        "ADMIT_IS_START_LUCK": "0 < admit_share < 0.25",
        "ADMIT_IS_A_MINORITY_START": "0.25 <= admit_share < 0.50",
        "ADMIT_SURVIVES_THE_START_GRID": "admit_share >= 0.50",
    },
    "boundary_only": ("every ADMIT start within %d calendar days of the first grid start "
                      "-- reported beside the state, never folded into it" % BOUNDARY_DAYS),
    "independence": ("starts overlap almost completely; admit_share is a share of the "
                     "decision-date dimension, not a probability, and carries no p-value"),
    "descriptive_only": ("admit_start_span_days / admits_after_first_year are printed "
                         "beside the state and never feed it (they were added after the "
                         "first read, when the 90-day boundary window turned out to be "
                         "narrower than the observed clustering)"),
}


def annotate():
    """Re-derive the descriptive counters onto an existing receipt -- rows only, no engine."""
    with open(OUT, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    if "evidence_cutoff" not in d:
        d["evidence_cutoff"] = d["data"]["last_bar"]
    for b in d.get("books", []):
        redo = classify(b["rows"], first_start=d["grid"]["first"])
        b["adjudication"]["admit_start_span_days"] = redo["admit_start_span_days"]
        b["adjudication"]["admits_after_first_year"] = redo["admits_after_first_year"]
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    for b in d["books"]:
        a = b["adjudication"]
        print("%-26s %-24s admits span %s days, after first year: %d"
              % (b["book"], a["state"], a["admit_start_span_days"],
                 a["admits_after_first_year"]))
    return 0


def classify(rows, first_start=None):
    """rows: [{'start','verdict',...}] -> the frozen four-word state + its evidence."""
    n = len(rows)
    admits = [r for r in rows if r.get("verdict") == ADMIT]
    if n == 0:
        return {"state": "ADMIT_NOT_REPRODUCIBLE", "n_starts": 0,
                "reason": "empty grid -- nothing was measured"}
    share = len(admits) / float(n)
    if not admits:
        state = "ADMIT_NOT_REPRODUCIBLE"
        reason = "0 of %d starts admit: the receipt's ADMIT belongs to that one start" % n
    elif share >= 0.50:
        state = "ADMIT_SURVIVES_THE_START_GRID"
        reason = "%d of %d starts admit (%.0f%%)" % (len(admits), n, 100 * share)
    elif share >= 0.25:
        state = "ADMIT_IS_A_MINORITY_START"
        reason = "only %d of %d starts admit (%.0f%%)" % (len(admits), n, 100 * share)
    else:
        state = "ADMIT_IS_START_LUCK"
        reason = "only %d of %d starts admit (%.0f%%)" % (len(admits), n, 100 * share)

    tops = [r["top2_share"] for r in rows if r.get("top2_share") is not None]
    out = {
        "state": state, "reason": reason, "n_starts": n, "n_admit": len(admits),
        "admit_share": round(share, 4),
        "admit_starts": [r["start"] for r in admits],
        "starts_below_top2_line": sum(1 for t in tops if t <= G.TOP2_SHARE_MAX),
        "top2_min": round(float(min(tops)), 4) if tops else None,
        "top2_median": round(float(statistics.median(tops)), 4) if tops else None,
        "top2_max": round(float(max(tops)), 4) if tops else None,
    }
    first = first_start or (rows[0]["start"] if rows else None)
    if admits and first is not None:
        edge = pd.Timestamp(first) + pd.Timedelta(days=BOUNDARY_DAYS)
        out["boundary_only"] = all(pd.Timestamp(r["start"]) <= edge for r in admits)
        out["admit_start_years"] = sorted({pd.Timestamp(r["start"]).year for r in admits})
    else:
        out["boundary_only"] = None
        out["admit_start_years"] = []
    # descriptive counters only -- they never enter the state (added after the first read,
    # disclosed as such in the doc: the frozen 90-day boundary window was too narrow to
    # separate "sample edge" from "spread", so the clustering is printed beside it)
    out["admit_start_span_days"] = (
        int((pd.Timestamp(max(r["start"] for r in admits))
             - pd.Timestamp(min(r["start"] for r in admits))).days) if admits else None)
    out["admits_after_first_year"] = (
        sum(1 for r in admits
            if pd.Timestamp(r["start"]).year > pd.Timestamp(first).year)
        if admits and first is not None else 0)
    return out


def build_grid(index, first_phase=None, last_bar=None, max_starts=None, step=STEP_BARS,
               min_years=MIN_YEARS):
    """Trading-bar starts every `step` bars, plus the producer's phases, inside the runway."""
    first_phase = pd.Timestamp(first_phase or P.PHASE_STARTS[0])
    idx = [pd.Timestamp(d) for d in index]
    start_i = next((i for i, d in enumerate(idx) if d >= first_phase), None)
    if start_i is None:
        return []
    last = pd.Timestamp(last_bar if last_bar is not None else idx[-1])
    starts = []
    for i in range(start_i, len(idx), step):
        d = idx[i]
        # need MIN_YEARS calendar years of sample after this start
        if d + pd.DateOffset(years=min_years) > last:
            break
        starts.append(d.strftime("%Y-%m-%d"))
    for s in P.PHASE_STARTS:
        if pd.Timestamp(s) + pd.DateOffset(years=min_years) <= last and s not in starts:
            starts.append(s)
    starts = sorted(set(starts))
    if max_starts:
        starts = starts[:int(max_starts)]
    return starts


def _read_book(close, openp, amt, sc, cap, start, vol_target, vol_floor):
    ser, turn = P.arm(close, openp, amt, sc, vol_target, vol_floor, start)
    yrs = Y.yearly_returns(ser)
    st = A.stats2(ser, "p")
    blk = G.admission_block(yrs, cap, None, st.get("cagr"))
    return {
        "start": start,
        "verdict": blk["verdict"],
        "top2_share": blk["year_metrics"]["top2_share"],
        "cagr_pct": blk["cagr_pct"],
        "sharpe": None if st.get("sharpe") is None else round(float(st["sharpe"]), 4),
        "maxdd": None if st.get("maxdd") is None else round(float(st["maxdd"]), 4),
        "years": len(yrs),
        "failing_checks": [k for k, v in blk["checks"].items() if v is False],
    }


def run(max_starts=None):
    t0 = time.time()
    close, openp, amt, sc, _n = S.nobond_universe()
    cap = S.published_capacity()
    grid = build_grid(close.index, last_bar=close.index[-1], max_starts=max_starts)
    producer = {}
    if os.path.exists(PRODUCER_RECEIPT):
        with open(PRODUCER_RECEIPT, "r", encoding="utf-8") as fh:
            pr = json.load(fh)
        for b in pr.get("books", []):
            producer[b["book"]] = {r["start"]: r["verdict"] for r in b.get("phase_rows", [])}

    books = []
    for label, vt, floor in P.ARMS:
        rows = []
        for start in grid:
            rows.append(_read_book(close, openp, amt, sc, cap, start, vt, floor))
        agg = classify(rows, first_start=grid[0] if grid else None)
        prod = producer.get(label, {})
        # the producer read the same starts; where they overlap the two faces must agree
        overlap = [(r["start"], prod[r["start"]], r["verdict"]) for r in rows
                   if r["start"] in prod]
        disagree = [{"start": s, "producer": pv, "sweep": sv}
                    for s, pv, sv in overlap if pv != sv]
        books.append({
            "book": label, "vol_target": vt, "vol_floor": floor,
            "adjudication": agg, "rows": rows,
            "producer_overlap": {"n": len(overlap), "disagreements": disagree},
            "producer_phase_verdicts": prod,
            "producer_single_phase_admit": [s for s, v in prod.items() if v == ADMIT],
        })
        print("%-26s -> %-28s %s" % (label, agg["state"], agg["reason"]), flush=True)
        print("%-26s    top2 min/med/max %.4f/%.4f/%.4f  below-line %d/%d  boundary_only=%s"
              % ("", agg["top2_min"], agg["top2_median"], agg["top2_max"],
                 agg["starts_below_top2_line"], agg["n_starts"], agg["boundary_only"]),
              flush=True)

    out = {
        "face": "etf_book_phase_gate_start_sweep",
        "evidence_cutoff": str(close.index[-1].date()),
        "asof": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "question": ("do the two single-phase ADMITs in the phase-gate receipt survive when "
                     "only the decision start moves?"),
        "rule": RULE,
        "gate_lines_imported": {"top2_share_max": G.TOP2_SHARE_MAX,
                                "from": "candidate_year_gate"},
        "grid": {"starts": grid, "n": len(grid), "step_bars": STEP_BARS,
                 "min_years": MIN_YEARS, "first": grid[0] if grid else None,
                 "last": grid[-1] if grid else None},
        "data": {"universe": int(close.shape[1]), "bars": int(close.shape[0]),
                 "first_bar": str(close.index[0].date()),
                 "last_bar": str(close.index[-1].date()),
                 "capacity_cny_1day_5pct": cap},
        "cost_per_side": 0.0010, "rebal_bars": 20, "n_hold": 5,
        "books": books,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("wrote %s  (%d starts/book, %.1fs)" % (os.path.basename(OUT), len(grid),
                                                 out["elapsed_sec"]))
    return out


def check():
    """Read-only: every state must re-derive from its own rows; the producer overlap must agree."""
    if not os.path.exists(OUT):
        print("CHECK FAILED no receipt at %s" % OUT)
        return 2
    with open(OUT, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    problems = []
    for b in d.get("books", []):
        agg = b["adjudication"]
        redo = classify(b["rows"], first_start=d["grid"]["first"])
        for k in ("state", "n_starts", "n_admit", "admit_share", "boundary_only",
                  "admit_start_span_days", "admits_after_first_year"):
            if k in agg and redo.get(k) != agg.get(k):
                problems.append("%s %s: saved %r re-derived %r"
                                % (b["book"], k, agg.get(k), redo.get(k)))
        if b["producer_overlap"]["disagreements"]:
            problems.append("%s disagrees with the producer on %d start(s)"
                            % (b["book"], len(b["producer_overlap"]["disagreements"])))
        for r in b["rows"]:
            if r["verdict"] == ADMIT and r.get("failing_checks"):
                problems.append("%s %s: ADMIT with failing checks %s"
                                % (b["book"], r["start"], r["failing_checks"]))
    if problems:
        for p in problems:
            print("CHECK FAILED " + p)
        return 1
    heads = " | ".join("%s=%s" % (b["book"], b["adjudication"]["state"])
                       for b in d.get("books", []))
    print("CHECK OK starts=%d cutoff=%s %s" % (d["grid"]["n"], d["data"]["last_bar"], heads))
    return 0


def _rows(pairs):
    return [{"start": s, "verdict": v, "top2_share": t, "failing_checks": []}
            for s, v, t in pairs]


def selftest():
    fails = []

    def ok(cond, msg):
        if not cond:
            fails.append(msg)
        print(("  ok   " if cond else "  FAIL ") + msg)

    # L1 all-admit
    rows = _rows([("2020-01-0%d" % (i + 1), ADMIT, 0.60) for i in range(6)])
    ok(classify(rows)["state"] == "ADMIT_SURVIVES_THE_START_GRID", "L1 6/6 admit -> SURVIVES")
    # L2 single admit in ten
    rows = _rows([("2020-01-0%d" % (i + 1), "CONDITIONAL", 0.80) for i in range(9)]
                 + [("2020-01-10", ADMIT, 0.66)])
    c = classify(rows)
    ok(c["state"] == "ADMIT_IS_START_LUCK", "L2 1/10 admit -> START_LUCK")
    ok(c["n_admit"] == 1 and c["admit_starts"] == ["2020-01-10"], "L2b the admit start is named")
    # L3 minority
    rows = _rows([("2020-0%d-01" % m, ADMIT if m in (1, 4, 7) else "REFUSE", 0.60)
                  for m in range(1, 10)])
    ok(classify(rows)["state"] == "ADMIT_IS_A_MINORITY_START", "L3 3/9 admit -> MINORITY")
    # L4 none
    rows = _rows([("2020-0%d-01" % m, "CONDITIONAL", 0.90) for m in range(1, 6)])
    ok(classify(rows)["state"] == "ADMIT_NOT_REPRODUCIBLE", "L4 0 admit -> NOT_REPRODUCIBLE")
    # L5 boundary flag separates edge from spread
    edge = _rows([("2020-01-01", ADMIT, 0.66), ("2020-02-01", ADMIT, 0.67),
                  ("2020-03-01", "REFUSE", 0.90), ("2020-04-01", "REFUSE", 0.90)])
    ok(classify(edge, first_start="2020-01-01")["boundary_only"] is True,
       "L5a both admits inside 90 days -> boundary_only True")
    spread = _rows([("2020-01-01", ADMIT, 0.66), ("2021-06-02", ADMIT, 0.67),
                    ("2022-03-01", "REFUSE", 0.90), ("2020-04-01", "REFUSE", 0.90)])
    ok(classify(spread, first_start="2020-01-01")["boundary_only"] is False,
       "L5b admit two years later -> boundary_only False")
    # L6 below-line count is the driver, not the state
    c = classify(_rows([("2020-01-01", "CONDITIONAL", 0.70), ("2020-02-01", ADMIT, 0.69)]))
    ok(c["starts_below_top2_line"] == 2, "L6 below-line counts the line exactly")
    # L7 grid: starts every step bars, all with the runway, plus the producer phases
    idx = pd.bdate_range("2020-01-01", "2027-12-31")
    grid = build_grid(idx, last_bar=idx[-1])
    ok(grid[0] == "2020-01-01", "L7a grid starts at the producer's first phase")
    ok(len(grid) > 50, "L7b grid is wide (%d starts)" % len(grid))
    ok(all(pd.Timestamp(s) + pd.DateOffset(years=MIN_YEARS) <= idx[-1] for s in grid),
       "L7c every start keeps %d years of runway" % MIN_YEARS)
    ok(all(s in grid for s in P.PHASE_STARTS), "L7d the producer's five phases are included")
    # L8 the 4-year floor actually bites: a late panel keeps fewer starts
    short = pd.bdate_range("2020-01-01", "2022-12-31")
    ok(len(build_grid(short, last_bar=short[-1])) == 0,
       "L8 a panel shorter than the runway yields no grid (no silent short samples)")
    # L9 negative controls on check(): tampered state and tampered row both fail
    import tempfile
    tmp = OUT + ".selftest.json"
    payload = {"grid": {"n": 5, "first": "2020-01-01"}, "data": {"last_bar": "2026-12-04"},
               "books": [{"book": "synthetic", "rows": _rows([("2020-01-01", ADMIT, 0.66),
                                                              ("2020-02-01", "REFUSE", 0.9),
                                                              ("2020-03-01", "REFUSE", 0.9),
                                                              ("2020-04-01", "REFUSE", 0.9),
                                                              ("2020-05-01", "REFUSE", 0.9)]),
                          "adjudication": classify(_rows([("2020-01-01", ADMIT, 0.66),
                                                          ("2020-02-01", "REFUSE", 0.9),
                                                          ("2020-03-01", "REFUSE", 0.9),
                                                          ("2020-04-01", "REFUSE", 0.9),
                                                          ("2020-05-01", "REFUSE", 0.9)]),
                                                   first_start="2020-01-01"),
                          "producer_overlap": {"n": 0, "disagreements": []}}]}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    saved_out = globals()["OUT"]
    try:
        globals()["OUT"] = tmp
        ok(check() == 0, "L9a a consistent receipt passes check")
        true_state = payload["books"][0]["adjudication"]["state"]
        payload["books"][0]["adjudication"]["state"] = "ADMIT_SURVIVES_THE_START_GRID"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        ok(true_state == "ADMIT_IS_START_LUCK" and check() == 1,
           "L9b a tampered state fails check (negative control)")
        payload["books"][0]["adjudication"] = classify(
            _rows([("2020-01-01", ADMIT, 0.66), ("2020-02-01", "REFUSE", 0.9)]),
            first_start="2020-01-01")
        payload["books"][0]["producer_overlap"]["disagreements"] = [{"start": "x"}]
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        ok(check() == 1, "L9c a producer disagreement fails check (negative control)")
    finally:
        globals()["OUT"] = saved_out
        if os.path.exists(tmp):
            os.remove(tmp)

    # L10 descriptive counters (they never enter the state, so they must not move it)
    c = classify(_rows([("2020-01-01", ADMIT, 0.66), ("2020-06-04", ADMIT, 0.67),
                        ("2021-02-01", "REFUSE", 0.9)]), first_start="2020-01-01")
    ok(c["admit_start_span_days"] == 155, "L10a admit span is the admit-to-admit distance")
    ok(c["admits_after_first_year"] == 0, "L10b no admit leaves the first start year")
    c = classify(_rows([("2020-01-01", ADMIT, 0.66), ("2021-02-01", ADMIT, 0.67)]),
                 first_start="2020-01-01")
    ok(c["admits_after_first_year"] == 1, "L10c an admit a year later is counted")

    print("selftest %d/%d" % (19 - len(fails), 19))
    return 1 if fails else 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        mx = None
        for a in argv[2:]:
            if a.startswith("--max-starts="):
                mx = int(a.split("=", 1)[1])
        run(max_starts=mx)
        return 0
    if cmd == "check":
        return check()
    if cmd == "annotate":
        return annotate()
    if cmd == "selftest":
        return selftest()
    print("usage: run [--max-starts=N] | check | selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
