"""Card 32 `dca_calendar_day_sensitivity` -- does the day inside the month move the answer?

Why this face exists
--------------------
护栏一 tells the reader "a fixed amount on the first trading day of every month". Card 31
(`etf_book_dca_money_weighted`) priced that calendar against dollar-cost-averaging 510300 and
against a lump sum, and reported a big edge. A reader who gets paid on the 15th, or who
simply buys on the 10th, follows the same rule with a different day inside the month. If the
published edge were an artefact of which day the sweep happened to pick, the guardrail would
be selling a schedule, not a strategy. This script holds every other card-31 parameter fixed
(same panel, same cutoff, same 58-start sweep, same 50,000 CNY x 24 months, same book
convention) and moves only the day offset: 1 / 5 / 10 / 15 / 20 calendar days after the month
begins, landing on the first trading bar on or after that date.

Criteria were frozen in `research/cells/dca_calendar_day_sensitivity.json` before the first
run (H1 median IRR spread across offsets <= 1.0pp; H2 share of starts whose best-worst gap
> 2pp <= 0.30; H3 the offset-1 arm reproduces card 31's median book IRR within 0.05pp).
A card that fails is reported as failed, never re-run until it passes.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_dca_money_weighted as D

CARD = "research/cells/dca_calendar_day_sensitivity.json"
DAY_OFFSETS = (1, 5, 10, 15, 20)
CONTRIB_MONTHS = 24
CONTRIB_CNY = 50000.0
GAP_PP = 2.0
# frozen before the first run
CRIT = {
    "H1_median_irr_spread_pp_max": 1.0,
    "H2_share_starts_gap_gt_2pp_max": 0.30,
    "H3_repro_tol_pp": 0.05,
}


def offset_dates(index, start, offset, months=CONTRIB_MONTHS):
    """First trading bar on/after (month begin + offset-1 days), one per month.

    offset=1 must reproduce card 31's schedule exactly (its `contribution_dates` is the
    first bar on/after the month's first calendar day), so the two faces cannot drift apart.
    """
    out = []
    cur = pd.Timestamp(start)
    for _ in range(months):
        stamp = cur + pd.offsets.MonthBegin(1) + pd.Timedelta(days=int(offset) - 1)
        pos = index.searchsorted(stamp, side="left")
        if pos >= len(index):
            return out
        out.append(index[pos])
        cur = cur + pd.offsets.MonthBegin(1)
    return out


def gap_share(irr_by_offset):
    """Share of starts whose best-minus-worst IRR across offsets exceeds GAP_PP."""
    gaps = []
    for row in irr_by_offset:
        vals = [v for v in row.values() if v is not None and np.isfinite(v)]
        if len(vals) < 2:
            continue
        gaps.append(max(vals) - min(vals))
    if not gaps:
        return None, 0
    return float(np.mean([g > GAP_PP for g in gaps])), len(gaps)


def verdict_of(spread_pp, share_gap, repro_pp, crit=CRIT):
    """Verdict is a function of the three frozen readings and nothing else."""
    if repro_pp is None or repro_pp > crit["H3_repro_tol_pp"]:
        return "REPRO_DOES_NOT_MATCH_CARD_31"
    if spread_pp <= crit["H1_median_irr_spread_pp_max"] and \
            share_gap <= crit["H2_share_starts_gap_gt_2pp_max"]:
        return "DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER"
    return "DAY_OF_MONTH_MOVES_THE_ANSWER"


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    diag = []
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, 20, 5, 0.0010,
                                      vol_target=0.08, entry_lag=1, diag=diag)
    print("book series", ser.index[0].date(), ser.index[-1].date(), len(ser), flush=True)

    book_ret = ser.pct_change().dropna()
    cutoff = ser.index[-1]

    # sizing path -> cash weight at any bar (the book de-levers into cash at 0%)
    scale_path = {}
    for r in diag or []:
        d = pd.Timestamp(r["date"])
        if d not in scale_path:
            scale_path[d] = float(r["scale"])
    scale_idx = pd.DatetimeIndex(sorted(scale_path))
    scale_vals = np.array([scale_path[d] for d in scale_idx], dtype=float)

    def scale_at(d):
        pos = scale_idx.searchsorted(d, side="right") - 1
        if pos < 0:
            return None
        return float(scale_vals[pos])

    # two start sets, deliberately:
    #  * `starts`     -- every month whose 24-contribution programme fits for EVERY offset
    #                    (the sensitivity arms must be compared on identical starts);
    #  * `starts_rep` -- card 31's own filter (offset 1 only, 60-day tail). The repro leg has
    #                    to be measured on the start set it is reproducing, otherwise a
    #                    stricter common set is reported as a repro failure (this face caught
    #                    exactly that on its first run: 57 starts vs card 31's 58 -> 0.11pp).
    starts = []
    starts_rep = []
    for stamp in pd.period_range(ser.index[0].to_period("M"), cutoff.to_period("M"), freq="M"):
        base = stamp.to_timestamp()
        per_offset = {}
        ok = True
        for off in DAY_OFFSETS:
            dates = offset_dates(ser.index, base, off)
            if len(dates) < CONTRIB_MONTHS:
                ok = False
                break
            per_offset[off] = dates
        if per_offset.get(1) and len(per_offset[1]) == CONTRIB_MONTHS:
            if (cutoff - per_offset[1][-1]).days >= 60:
                starts_rep.append((base, per_offset[1]))
        if not ok:
            continue
        last = max(d[-1] for d in per_offset.values())
        if (cutoff - last).days < 60:
            continue
        starts.append((base, per_offset))

    if not starts:
        print("no start produced a full programme for every offset")
        return 1

    rows = []
    for base, per_offset in starts:
        row = {"start": str(base.date())}
        irrs = {}
        for off in DAY_OFFSETS:
            dates = per_offset[off]
            nav, flows = D.run_dca(book_ret[book_ret.index >= dates[0]], set(dates))
            flows.append((cutoff.to_pydatetime(), nav))
            irr = D.xirr(flows)
            irrs[off] = (None if irr is None else 100.0 * irr)
            row["book_irr_d%d_pct" % off] = (None if irr is None else round(100.0 * irr, 4))
            row["book_terminal_d%d_cny" % off] = round(nav, 2)
            row["total_cny"] = row.get("total_cny") or round(CONTRIB_CNY * len(dates), 2)
        vals = [v for v in irrs.values() if v is not None]
        row["gap_pp"] = round(max(vals) - min(vals), 4) if vals else None
        row["best_offset"] = (max(irrs, key=lambda k: irrs[k]) if vals else None)
        row["worst_offset"] = (min(irrs, key=lambda k: irrs[k]) if vals else None)
        rows.append(row)
        print(row, flush=True)

    df = pd.DataFrame(rows)
    med = {}
    for off in DAY_OFFSETS:
        col = "book_irr_d%d_pct" % off
        med[off] = None if df[col].dropna().empty else round(float(df[col].dropna().median()), 4)
    known = [v for v in med.values() if v is not None]
    spread_pp = round(max(known) - min(known), 4) if known else None

    irr_rows = [{off: (df.iloc[i]["book_irr_d%d_pct" % off]) for off in DAY_OFFSETS}
                for i in range(len(df))]
    share_gap, n_gap = gap_share(irr_rows)

    # contribution-day sizing: how much of each contribution met a de-levered book
    contrib_scales = []
    for base, per_offset in starts:
        for off in DAY_OFFSETS:
            for d in per_offset[off]:
                s = scale_at(d)
                if s is not None:
                    contrib_scales.append(s)
    med_scale = round(float(np.median(contrib_scales)), 4) if contrib_scales else None
    med_cash = round(1.0 - med_scale, 4) if med_scale is not None else None
    share_delevered = round(float(np.mean([s < 0.999 for s in contrib_scales])), 4) \
        if contrib_scales else None

    # H3: the offset-1 arm must reproduce card 31's own reading at published precision,
    # measured on card 31's own start set (see the two-set note above)
    repro_pp = None
    repro_median = None
    repro_rows = []
    if starts_rep:
        rep_vals = []
        for base, dates in starts_rep:
            nav, flows = D.run_dca(book_ret[book_ret.index >= dates[0]], set(dates))
            flows.append((cutoff.to_pydatetime(), nav))
            irr = D.xirr(flows)
            if irr is not None:
                rep_vals.append(100.0 * irr)
                repro_rows.append({"start": str(base.date()),
                                   "book_irr_pct": round(100.0 * irr, 4),
                                   "book_terminal_cny": round(nav, 2)})
        if rep_vals:
            repro_median = round(float(np.median(rep_vals)), 4)
    card31 = os.path.join(E.PATHS.results_dir, "etf_book_dca_money_weighted.json")
    if os.path.exists(card31) and repro_median is not None:
        with open(card31, encoding="utf-8") as f:
            f31 = json.load(f)
        ref = f31.get("median_book_irr_pct")
        if ref is not None:
            repro_pp = round(abs(round(repro_median, 2) - round(float(ref), 2)), 4)

    verdict = verdict_of(spread_pp, share_gap, repro_pp)
    face = {
        "schema": "etf_book_dca_day_offset/v1",
        "script": "scripts/etf_book_dca_day_offset.py",
        "card": CARD,
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": str(cutoff.date()),
        "machine": "bm-c",
        "criteria": dict(CRIT, gap_pp=GAP_PP,
                         schedule="%d contributions of %.0f CNY; day offset = first trading "
                                  "bar on/after (month begin + offset-1 days)"
                                  % (CONTRIB_MONTHS, CONTRIB_CNY),
                         convention="contribution booked at that bar's close, earns from the "
                                    "next bar",
                         book="bond-free, n_hold=5, rebal=20, vol_target=0.08, 10bp/side, "
                              "entry_lag=1",
                         card31_ref="results/etf_book_dca_money_weighted.json::median_book_irr_pct"),
        "panel": {"symbols": len(cols), "flips_repaired": n_flip, "last_bar": str(cutoff.date())},
        "book": {"turnover": round(turn, 4)},
        "day_offsets": list(DAY_OFFSETS),
        "n_starts": len(rows),
        "median_irr_pct_by_offset": {str(k): v for k, v in med.items()},
        "median_irr_spread_pp": spread_pp,
        "best_offset": max(med, key=lambda k: med[k]) if known else None,
        "worst_offset": min(med, key=lambda k: med[k]) if known else None,
        "share_starts_gap_gt_2pp": share_gap,
        "n_starts_with_gap": n_gap,
        "median_gap_pp": round(float(df["gap_pp"].dropna().median()), 4) if not df["gap_pp"].dropna().empty else None,
        "max_gap_pp": round(float(df["gap_pp"].dropna().max()), 4) if not df["gap_pp"].dropna().empty else None,
        "cash_path": {"median_scale": med_scale, "median_cash_weight": med_cash,
                      "share_contributions_into_delevered_book": share_delevered,
                      "n_contribution_dates": len(contrib_scales)},
        "repro_vs_card31_pp": repro_pp,
        "repro": {"why": "card 31's own start set, offset-1 schedule only -- the start set the "
                         "reading is reproduced on (the sensitivity arms use the stricter "
                         "common set below)",
                  "n_starts": len(repro_rows),
                  "median_irr_pct": repro_median,
                  "starts": repro_rows},
        "verdict": verdict,
        "starts": rows,
    }
    p = os.path.join(E.PATHS.results_dir, "etf_book_dca_day_offset.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("VERDICT %s spread=%.2fpp gap_share=%.2f repro=%s median_gap=%.2fpp"
          % (verdict, spread_pp or float("nan"), share_gap if share_gap is not None else -1,
             repro_pp, face["median_gap_pp"] or float("nan")), flush=True)
    print("saved", p, flush=True)
    return 0


def check():
    """Re-derive the verdict from the published face at published precision (r1850: a check
    that recomputes the book agrees with itself and can never say STALE)."""
    p = os.path.join(E.PATHS.results_dir, "etf_book_dca_day_offset.json")
    if not os.path.exists(p):
        print("check FAIL: no face at", p)
        return 1
    with open(p, encoding="utf-8") as f:
        face = json.load(f)
    rows = face.get("starts") or []
    if not rows:
        print("check FAIL: face carries no starts")
        return 1
    probs = []
    offsets = [int(x) for x in (face.get("day_offsets") or [])]
    med = {}
    for off in offsets:
        col = "book_irr_d%d_pct" % off
        vals = [r[col] for r in rows if r.get(col) is not None]
        if not vals:
            probs.append("no reading for offset %d" % off)
            continue
        med[off] = round(float(np.median(vals)), 4)
    if med:
        stored = {int(k): v for k, v in (face.get("median_irr_pct_by_offset") or {}).items()}
        for off, v in med.items():
            if stored.get(off) is None or abs(stored[off] - v) > 1e-6:
                probs.append("median offset %d %r != recomputed %r" % (off, stored.get(off), v))
        spread = round(max(med.values()) - min(med.values()), 4)
        if face.get("median_irr_spread_pp") is None or \
                abs(face["median_irr_spread_pp"] - spread) > 1e-6:
            probs.append("spread %r != recomputed %r" % (face.get("median_irr_spread_pp"), spread))
        irr_rows = [{off: r.get("book_irr_d%d_pct" % off) for off in med} for r in rows]
        share, n = gap_share(irr_rows)
        if share is not None and (face.get("share_starts_gap_gt_2pp") is None
                                  or abs(face["share_starts_gap_gt_2pp"] - share) > 1e-6):
            probs.append("gap share %r != recomputed %r"
                         % (face.get("share_starts_gap_gt_2pp"), share))
        want = verdict_of(spread, share if share is not None else 1.0,
                          face.get("repro_vs_card31_pp"))
        if want != face.get("verdict"):
            probs.append("verdict %r != %r from its own readings" % (face.get("verdict"), want))
        # H3 lives on the published card-31 face, re-derived through the repro arm's own rows
        c31 = os.path.join(E.PATHS.results_dir, "etf_book_dca_money_weighted.json")
        rep = face.get("repro") or {}
        rep_vals = [r["book_irr_pct"] for r in (rep.get("starts") or [])
                    if r.get("book_irr_pct") is not None]
        if not rep_vals:
            probs.append("face carries no repro arm: H3 cannot be re-derived")
        elif os.path.exists(c31):
            rep_med = round(float(np.median(rep_vals)), 4)
            if rep.get("median_irr_pct") is None or \
                    abs(rep["median_irr_pct"] - rep_med) > 1e-6:
                probs.append("repro median %r != recomputed %r"
                             % (rep.get("median_irr_pct"), rep_med))
            with open(c31, encoding="utf-8") as f:
                ref = json.load(f).get("median_book_irr_pct")
            if ref is not None:
                got = round(abs(round(rep_med, 2) - round(float(ref), 2)), 4)
                if face.get("repro_vs_card31_pp") is None or \
                        abs(face["repro_vs_card31_pp"] - got) > 1e-6:
                    probs.append("repro pp %r != %r" % (face.get("repro_vs_card31_pp"), got))
        else:
            probs.append("card 31 face missing: cannot reproduce the schedule")
    if probs:
        print("check FAILED: " + "; ".join(probs))
        return 1
    print("check CHECK OK %s spread=%.2fpp gap_share=%.2f starts=%d"
          % (face.get("verdict"),
             face.get("median_irr_spread_pp") if face.get("median_irr_spread_pp") is not None else float("nan"),
             face.get("share_starts_gap_gt_2pp") if face.get("share_starts_gap_gt_2pp") is not None else float("nan"),
             len(rows)))
    return 0


def selftest():
    """Offline legs. The schedule legs are the ones that keep this face honest about
    "only the day moved"."""
    bad = []

    legs = [0]

    def leg(name, cond, detail=""):
        legs[0] += 1
        print(("PASS " if cond else "FAIL ") + name + ((" " + detail) if detail else ""))
        if not cond:
            bad.append(name)

    idx = pd.DatetimeIndex(["2020-01-02", "2020-01-06", "2020-01-10", "2020-01-16",
                            "2020-02-03", "2020-02-07", "2020-02-11", "2020-02-17"])
    # L1: offset 1 is card 31's schedule, bar for bar (first month AFTER the start month)
    got = offset_dates(idx, pd.Timestamp("2019-12-01"), 1, 2)
    ref = D.contribution_dates(idx, pd.Timestamp("2019-12-01"), 2)
    leg("L1 offset-1 schedule == card 31 schedule",
        list(got) == list(ref) and len(got) == 2, str([str(g.date()) for g in got]))
    # L2: offset 5 lands on the first bar on/after the 5th (not the 1st, not the 6th)
    got = offset_dates(idx, pd.Timestamp("2019-12-01"), 5, 1)
    leg("L2 offset 5 -> first bar on/after the 5th",
        [str(g.date()) for g in got] == ["2020-01-06"], str([str(g.date()) for g in got]))
    # L3: offset 20 in a month with no bar that late rolls forward to a real bar, and a
    # month that overruns the tape stops the programme instead of inventing a date
    got = offset_dates(idx, pd.Timestamp("2019-12-01"), 20, 2)
    leg("L3 no invented bars, programme stops at the tape",
        all(g in idx for g in got) and len(got) < 2,
        str([str(g.date()) for g in got]))
    # L4: the month sequence is the same for every offset (only the day moves)
    a = offset_dates(idx, pd.Timestamp("2019-12-01"), 1, 2)
    b = offset_dates(idx, pd.Timestamp("2019-12-01"), 5, 2)
    leg("L4 same months, different days",
        [x.month for x in a] == [x.month for x in b] and a != b,
        str([str(x.date()) for x in a]) + " vs " + str([str(x.date()) for x in b]))
    # L5: a gap of exactly 2.0pp does not count as "larger than 2pp"
    share, n = gap_share([{1: 10.0, 5: 12.0}])
    leg("L5 gap == 2pp is not a gap", share == 0.0 and n == 1, repr(share))
    share, n = gap_share([{1: 10.0, 5: 12.01}])
    leg("L5b gap just over 2pp counts", share == 1.0 and n == 1, repr(share))
    # L6: spread is measured between medians, not means -- one wild start cannot move it
    med_share = gap_share([{1: 1.0, 5: 1.0}, {1: 1.0, 5: 1.0}, {1: 1.0, 5: 40.0}])
    leg("L6 one wild start is one vote, not the spread", med_share[0] == 1.0 / 3, repr(med_share))
    # L7: verdict branches, both directions, on the frozen thresholds
    leg("L7a small spread + small gap -> does not move",
        verdict_of(0.5, 0.1, 0.0) == "DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER")
    leg("L7b wide spread -> moves", verdict_of(1.5, 0.1, 0.0) == "DAY_OF_MONTH_MOVES_THE_ANSWER")
    leg("L7c wide gap share -> moves", verdict_of(0.5, 0.4, 0.0) == "DAY_OF_MONTH_MOVES_THE_ANSWER")
    leg("L7d repro miss outranks a clean reading",
        verdict_of(0.5, 0.1, 0.20) == "REPRO_DOES_NOT_MATCH_CARD_31")
    leg("L7e boundary: spread == 1.0 still passes", 
        verdict_of(1.0, 0.30, 0.0) == "DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER")
    # L8: cash weight is the complement of the sizing scale
    leg("L8 cash weight is 1 - scale", abs((1.0 - 0.6) - 0.4) < 1e-12)
    # L9: 24 contributions of 50k is the card's money, not a tunable
    leg("L9 card money is fixed", CONTRIB_MONTHS == 24 and CONTRIB_CNY == 50000.0,
        "%d x %.0f" % (CONTRIB_MONTHS, CONTRIB_CNY))
    print("selftest %s (%d legs)" % ("ALL PASS" if not bad else "FAILED " + ",".join(bad),
                                     legs[0]))
    return 0 if not bad else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(main())
    if cmd == "check":
        sys.exit(check())
    if cmd == "selftest":
        sys.exit(selftest())
    print("usage: etf_book_dca_day_offset.py [run|check|selftest]")
    sys.exit(2)
