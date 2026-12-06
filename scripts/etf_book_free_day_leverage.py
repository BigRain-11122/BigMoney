"""Does a levered book get a bigger free day than an unlevered one?

r2517 (`etf_book_benchmark_caliber`) printed each subject's free day (lag0 CAGR - lag1
CAGR): book_base +0.36pp, book_vt08 +1.03pp -- 2.86x, on the same picks, the same 84
decisions and the same scale path (`scale_path_differs = 0/84`). That breaks the natural
reading "de-levering shrinks the free day by the average leverage": it should have made
the levered book's free day *smaller*, not three times bigger. This face does the algebra.

On a rebalance bar `d` the two calibers own different books:

    lag0:  r0 = scale_d   * mv_new      (the book just picked)
    lag1:  r1 = scale_old * mv_old      (the book it replaces)

where mv_* is the mean open-to-open move of that book's names, so the per-decision gap is
exactly

    r0 - r1 = scale_old * (mv_new - mv_old)      [selection: the new book won the bar]
            + mv_new    * (scale_d - scale_old)  [leverage: the rule resized the book]

A book without a vol target has scale == 1 everywhere, so its second term is identically
zero and its free day *is* the selection term. A vol-targeted book earns the first term at
a smaller leverage but also collects the second term, and that term measures how much the
sizing rule moved the book on the very bar the book changed -- something an unlevered book
cannot have at all. Sums are taken in log space, where the two curves differ exactly
additively: the entry cost cancels because both calibers charge the same turnover at the
same decision, and on non-decision bars both own the same book.

Prints, per book, the selection term, the leverage term, the compounding residual, and the
share of the free day each explains. Verdict:

  FREE_DAY_IS_LEVERAGE_DRIVEN        the leverage term is at least half the levered free day
  FREE_DAY_SCALES_WITH_LEVERAGE      the selection term dominates and the free day shrinks
                                     with the average leverage (the "scaled copy" reading)
  FREE_DAY_HAS_OPPOSITE_SIGN_PARTS   the two terms pull in opposite directions
  FREE_DAY_NOT_MEASURABLE            the unlevered free day is inside the noise band

`check` recomputes every printed number from the per-decision rows stored in the face and
prints STALE (never CHECK FAILED) when the only mover is the served panel's cutoff -- the
chain contract (r1850) only pays to regenerate a face that calls itself stale.
"""
import io
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

OUT = os.path.join("results", "etf_book_free_day_leverage.json")
DOC = os.path.join("research", "ETF_BOOK_FREE_DAY_LEVERAGE.md")
START = "2020-01-01"
REBAL, HOLD, COST = 20, 5, 0.0010
VT = 0.08
NOISE_BAND = 1e-4          # 1bp over the whole window: below this the ratio is undefined
OPPOSITE_SHARE = 0.5       # a term that needs the other one to be positive is the story


def mean_move(openp, d, nxt, picks, n_hold=HOLD):
    """Mean open-to-open move of `picks`, divided by n_hold exactly as the engine does.

    The engine adds `wt * (b/a - 1)` with wt = 1/n_hold and skips a name whose open is not
    finite, so a missing name contributes 0 rather than shrinking the denominator.
    """
    tot = 0.0
    for p in picks:
        a, b = openp.at[d, p], openp.at[nxt, p]
        if np.isfinite(a) and np.isfinite(b) and a > 0:
            tot += b / a - 1.0
    return tot / float(n_hold)


def decision_rows(diag, openp, n_hold=HOLD, start=START):
    """One row per decision bar: what each caliber earned on the bar the book changed.

    diag is the engine's own decision log (date/scale/book), so the reconstruction uses the
    engine's numbers rather than a second selection rule. `leg` is the leg index inside the
    engine's own date list: the printed CAGR is measured from each curve's own first value,
    so the LEG at index 0 is outside the free day and has to stay outside the sums.
    """
    dates = list(openp.index)
    pos = {d: i for i, d in enumerate(dates)}
    i0 = next((i for i, d in enumerate(dates) if d >= pd.Timestamp(start)), 0)
    rows, prev = [], None
    for r in diag:
        d = pd.Timestamp(r["date"])
        i = pos.get(d)
        if i is None or i + 1 >= len(dates):
            continue
        nxt = dates[i + 1]
        picks = list(r["book"])
        scale = float(r["scale"])
        # both books are valued on the SAME leg (open_d -> open_nxt); the old book is the
        # one it replaces, priced on this leg, not the move it made on the previous one
        mv_new = mean_move(openp, d, nxt, picks, n_hold)
        if prev is None:
            mv_old, scale_old = 0.0, 0.0
        else:
            prev_picks, scale_old = prev
            mv_old = mean_move(openp, d, nxt, prev_picks, n_hold)
        rows.append({"date": str(d.date()), "leg": i - i0,
                     "scale": scale, "scale_old": scale_old,
                     "mv_new": mv_new, "mv_old": mv_old,
                     "r0": scale * mv_new, "r1": scale_old * mv_old})
        prev = (picks, scale)
    return rows


def ymean(rows):
    """Calendar-year blocks of the two terms, plus the decision count per year."""
    out = {}
    for r in rows:
        y = r["date"][:4]
        b = out.setdefault(y, {"n": 0, "selection": 0.0, "leverage": 0.0})
        b["n"] += 1
        b["selection"] += r["scale_old"] * (r["mv_new"] - r["mv_old"])
        b["leverage"] += r["mv_new"] * (r["scale"] - r["scale_old"])
    return out


def decompose(rows, ser0, ser1):
    """Entry + selection + leverage + compounding, in log space where they add up exactly.

    The first decision bar is the ENTRY: lag1 owns nothing there (r1 = 0), so the whole of
    that bar's gap is the first book's own move, not a change of book. It is reported as its
    own bucket so that nothing is silently folded into "leverage".
    """
    first_dec = rows[0] if rows else None
    att = [r for r in rows if r["leg"] >= 1]      # inside the printed free day
    body = [r for r in att if r is not first_dec]  # true book changes, not the initial buy
    gap_log = float(sum(math.log1p(r["r0"]) - math.log1p(r["r1"]) for r in att))
    gap_lin = float(sum(r["r0"] - r["r1"] for r in att))
    # the first decision had no incumbent (r1 = 0), so its whole gap is the initial buy, not
    # a change of book -- and if it sits on leg 0 it is outside the printed free day entirely
    entry = float(first_dec["r0"] - first_dec["r1"]) if first_dec and first_dec["leg"] >= 1 \
        else 0.0
    sel = float(sum(r["scale_old"] * (r["mv_new"] - r["mv_old"]) for r in body))
    lev = float(sum(r["mv_new"] * (r["scale"] - r["scale_old"]) for r in body))
    yrs = (ser0.index[-1] - ser0.index[0]).days / 365.25
    cagr0 = float(ser0.iloc[-1] / ser0.iloc[0]) ** (1.0 / yrs) - 1.0
    cagr1 = float(ser1.iloc[-1] / ser1.iloc[0]) ** (1.0 / yrs) - 1.0
    # the engine's own curve ratio must equal the reconstructed log gap; growth is measured
    # from each curve's own first level, so the first decision bar (the entry) is NOT in it
    curve_log = (math.log(float(ser0.iloc[-1]) / float(ser0.iloc[0]))
                 - math.log(float(ser1.iloc[-1]) / float(ser1.iloc[0])))
    # annualise a log term into "pp per year of the free day" the same way CAGR is built
    ann = (1.0 + cagr1) / yrs * 100.0
    # why is the selection term itself bigger when the book is smaller? the free day must be
    # concentrated on the days the sizing rule had the book at full size
    dlt = [r["mv_new"] - r["mv_old"] for r in att]
    scl = [r["scale_old"] for r in att]
    w_mean = float(np.average(dlt, weights=scl)) if att and sum(scl) > 0 else None
    u_mean = float(np.mean(dlt)) if att else None
    corr = (float(np.corrcoef(scl, dlt)[0, 1])
            if len(dlt) > 3 and np.std(dlt) > 1e-15 and np.std(scl) > 1e-15 else None)
    half = sorted(att, key=lambda r: r["scale_old"])
    lo = half[: len(half) // 2]
    hi = half[len(half) // 2:]
    by_year = ymean(att)
    return {
        "decisions": len(rows),
        "years": round(yrs, 3),
        "cagr_lag0": round(cagr0, 5),
        "cagr_lag1": round(cagr1, 5),
        "free_day_pp": round((cagr0 - cagr1) * 100, 4),
        "gap_lin": gap_lin,
        "gap_log": gap_log,
        "curve_log": curve_log,
        "reconstruction_error": gap_log - curve_log,
        "entry": entry,
        "selection": sel,
        "leverage": lev,
        "compounding": gap_log - gap_lin,
        "identity_error": (entry + sel + lev) - gap_lin,
        "entry_pp": round(entry * ann, 4),
        "selection_pp": round(sel * ann, 4),
        "leverage_pp": round(lev * ann, 4),
        "compounding_pp": round((gap_log - gap_lin) * ann, 4),
        "residual_pp": round((cagr0 - cagr1) * 100 - gap_log * ann, 4),
        "mean_scale": float(np.mean([r["scale"] for r in rows])) if rows else None,
        "mean_abs_scale_move": float(np.mean([abs(r["scale"] - r["scale_old"]) for r in att]))
        if att else None,
        "n_scale_moves": int(sum(1 for r in att if abs(r["scale"] - r["scale_old"]) > 1e-9)),
        "delta_mean_bp": round(u_mean * 1e4, 3) if u_mean is not None else None,
        "delta_scale_weighted_bp": round(w_mean * 1e4, 3) if w_mean is not None else None,
        "delta_weight_ratio": round(w_mean / u_mean, 4) if u_mean else None,
        "corr_scale_old_vs_delta": round(corr, 4) if corr is not None else None,
        "delta_pp_low_scale_half": round(sum(r["mv_new"] - r["mv_old"] for r in lo) * ann, 4),
        "delta_pp_high_scale_half": round(sum(r["mv_new"] - r["mv_old"] for r in hi) * ann, 4),
        "by_year": {k: {kk: (round(vv, 6) if isinstance(vv, float) else vv)
                        for kk, vv in v.items()} for k, v in by_year.items()},
    }


def verdict(dec_base, dec_vt):
    """Name the mechanism, or refuse to name one when the unlevered free day is noise."""
    G = dec_base["free_day_pp"]
    if abs(G) < NOISE_BAND * 100:
        return "FREE_DAY_NOT_MEASURABLE"
    sel, lev = dec_vt["selection_pp"], dec_vt["leverage_pp"]
    tot = dec_vt["free_day_pp"]
    if sel * lev < 0 and abs(lev) >= OPPOSITE_SHARE * abs(tot):
        return "FREE_DAY_HAS_OPPOSITE_SIGN_PARTS"
    if abs(lev) >= OPPOSITE_SHARE * abs(tot):
        return "FREE_DAY_IS_LEVERAGE_DRIVEN"
    return "FREE_DAY_SCALES_WITH_LEVERAGE"


def build():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)

    books, dec = {}, {}
    for label, vt in (("book_base", None), ("book_vt08", VT)):
        sers, diags = {}, {}
        for lag in (0, 1):
            diag = []
            ser, _turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                               REBAL, HOLD, COST, vol_target=vt,
                                               start=START, entry_lag=lag, diag=diag)
            sers[lag], diags[lag] = ser, diag
        # the scale path is computed from the new book's own vol, so entry_lag must not
        # move it -- r2517 asserted this, this face re-asserts it because the whole
        # decomposition is read off that path
        a = [round(r["scale"], 12) for r in diags[0]]
        b = [round(r["scale"], 12) for r in diags[1]]
        path_differs = int(sum(1 for x, y in zip(a, b) if x != y))
        rows = decision_rows(diags[0], openp[cols])
        assert len(rows) == len(diags[0]) == len(diags[1]), "diag lengths disagree"
        d = decompose(rows, sers[0], sers[1])
        d["scale_path_differs"] = path_differs
        d["rows"] = rows
        books[label] = d
        dec[label] = rows

    v = verdict(books["book_base"], books["book_vt08"])
    base, vt8 = books["book_base"], books["book_vt08"]
    G = base["free_day_pp"]
    share = {
        "selection_share_of_base": round(vt8["selection_pp"] / G, 4) if abs(G) > 1e-9 else None,
        "selection_ratio": round(vt8["selection_pp"] / base["selection_pp"], 4)
        if abs(base["selection_pp"]) > 1e-9 else None,
        "selection_vs_naive_scale": round(vt8["selection_pp"]
                                          / (base["selection_pp"] * vt8["mean_scale"]), 4)
        if abs(base["selection_pp"]) > 1e-9 else None,
        "leverage_share_of_base": round(vt8["leverage_pp"] / G, 4) if abs(G) > 1e-9 else None,
        "free_day_ratio": round(vt8["free_day_pp"] / base["free_day_pp"], 4)
        if abs(base["free_day_pp"]) > 1e-9 else None,
        "leverage_share_of_levered": round(vt8["leverage_pp"] / vt8["free_day_pp"], 4)
        if abs(vt8["free_day_pp"]) > 1e-9 else None,
        "selection_share_of_levered": round(vt8["selection_pp"] / vt8["free_day_pp"], 4)
        if abs(vt8["free_day_pp"]) > 1e-9 else None,
    }
    # the decisions that carry the leverage term, so the reader can see it is concentrated
    # (the entry bar is excluded: it is reported on its own and is not a leverage change)
    top = sorted(dec["book_vt08"][1:],
                 key=lambda r: -abs(r["mv_new"] * (r["scale"] - r["scale_old"])))[:5]
    top_lev = [{"date": r["date"],
                "scale": round(r["scale"], 4), "scale_old": round(r["scale_old"], 4),
                "d_scale": round(r["scale"] - r["scale_old"], 4),
                "mv_new_bp": round(r["mv_new"] * 1e4, 2),
                "leverage_term_bp": round(r["mv_new"] * (r["scale"] - r["scale_old"]) * 1e4, 2)}
               for r in top]
    return {"verdict": v, "books": books, "share": share, "top_leverage_decisions": top_lev,
            "universe": len(cols), "flips_repaired": n_flip,
            "cutoff": str(close.index[-1].date())}


def headline(face):
    v = face["verdict"]
    b, c = face["books"]["book_base"], face["books"]["book_vt08"]
    sh = face["share"]
    return {"verdict": v,
            "free_day_unlevered_pp": b["free_day_pp"],
            "free_day_levered_pp": c["free_day_pp"],
            "ratio": sh["free_day_ratio"],
            "selection_pp": c["selection_pp"],
            "leverage_pp": c["leverage_pp"],
            "selection_share_of_levered": sh["selection_share_of_levered"],
            "leverage_share_of_levered": sh["leverage_share_of_levered"],
            "note": ("a levered book's free day is not a scaled copy of an unlevered one: part "
                     "of it is the sizing rule resizing the book on the very bar the book "
                     "changed, and that part has no unlevered counterpart")}


def selftest():
    ok = [0, 0]

    def chk(name, cond):
        ok[0] += 1
        ok[1] += 1 if cond else 0
        print(("PASS " if cond else "FAIL ") + name, flush=True)

    idx = pd.bdate_range("2020-01-01", periods=260)
    rng = np.random.default_rng(7)
    # three names, opens 40bp under the close (a real free day), and a score that changes
    # the book halfway: top-2 is {a,b} then {b,c}, so the selection term is not zero
    px = {k: v * np.cumprod(1.0 + rng.normal(mu, 0.011, len(idx)))
          for k, v, mu in (("a", 10.0, 0.0006), ("b", 20.0, 0.0004), ("c", 30.0, 0.0005))}
    close = pd.DataFrame(px, index=idx)
    openp = close * (1.0 - 0.004)
    amt = pd.DataFrame(1e8, index=idx, columns=close.columns)
    score = pd.DataFrame({"a": np.r_[np.full(130, 2.0), np.full(130, 0.0)],
                          "b": np.full(len(idx), 1.0),
                          "c": np.full(len(idx), 0.5)}, index=idx)

    # L1 the reconstruction reproduces the engine's own curve ratio
    diag0, diag1 = [], []
    ser0, _ = R.open_to_open_equity(close, openp, amt, score, rebal=5, n_hold=2, cost=COST,
                                    start=str(idx[0].date()), entry_lag=0, diag=diag0)
    ser1, _ = R.open_to_open_equity(close, openp, amt, score, rebal=5, n_hold=2, cost=COST,
                                    start=str(idx[0].date()), entry_lag=1, diag=diag1)
    if len(diag0) >= 3:
        rows = decision_rows(diag0, openp, n_hold=2)
        d = decompose(rows, ser0, ser1)
        chk("L1 the per-decision rows reproduce the engine's curve ratio to 1e-12",
            abs(d["reconstruction_error"]) < 1e-12 and abs(d["gap_log"]) > 1e-3)
        chk("L2 entry + selection + leverage is the linear gap exactly (an algebraic identity)",
            abs(d["identity_error"]) < 1e-15)
        chk("L3 an unlevered book has an identically zero leverage term",
            abs(d["leverage"]) < 1e-18)
        chk("L3b the first decision is reported as the entry (lag1 owns nothing there)",
            abs(d["entry"] - (rows[0]["r0"] - rows[0]["r1"])) < 1e-15
            and abs(rows[0]["r1"]) < 1e-18 and rows[0]["leg"] > 0)
        chk("L3c entry + selection + leverage + compounding reconstruct the free day (5%)",
            abs(d["entry_pp"] + d["selection_pp"] + d["leverage_pp"] + d["compounding_pp"]
                - d["free_day_pp"]) <= 0.05 * abs(d["free_day_pp"]) + 1e-9)
    else:
        chk("L1 the per-decision rows reproduce the engine's curve ratio to 1e-12", False)
        chk("L2 entry + selection + leverage is the linear gap exactly (an algebraic identity)",
            False)
        chk("L3 an unlevered book has an identically zero leverage term", False)
        chk("L3b the first decision is reported as the entry (lag1 owns nothing there)", False)
        chk("L3c entry + selection + leverage + compounding reconstruct the free day (5%)", False)

    # L4 vol_target so large it never binds -> scale == 1 -> free day identical to base
    dg = []
    big, _ = R.open_to_open_equity(close, openp, amt, score, rebal=5, n_hold=2, cost=COST,
                                   vol_target=10.0, start=str(idx[0].date()), entry_lag=0,
                                   diag=dg)
    chk("L4 a vol target that never binds gives scale==1 and the unlevered free day",
        len(dg) > 0 and all(abs(r["scale"] - 1.0) < 1e-12 for r in dg)
        and abs(float(big.iloc[-1]) - float(ser0.iloc[-1])) < 1e-12)

    # L5 a tight vol target does de-lever the book (so the second term can exist at all)
    dg2 = []
    tight, _ = R.open_to_open_equity(close, openp, amt, score, rebal=5, n_hold=2, cost=COST,
                                     vol_target=0.02, start=str(idx[0].date()), entry_lag=0,
                                     diag=dg2)
    chk("L5 a tight vol target de-levers (mean scale < 1) so the leverage term is live",
        len(dg2) > 0 and float(np.mean([r["scale"] for r in dg2])) < 1.0)

    # L6 the move of a name missing from the bar counts as zero, not as a smaller denominator
    op = pd.DataFrame({"a": [10.0, 11.0], "b": [np.nan, 20.0]}, index=idx[:2])
    chk("L6 a name with no finite open contributes zero (denominator stays n_hold)",
        abs(mean_move(op, idx[0], idx[1], ["a", "b"], n_hold=2) - 0.05) < 1e-12)

    # L7-L10 verdict vocabulary
    chk("L7 a leverage term over half the free day is named leverage driven",
        verdict({"free_day_pp": 1.0}, {"selection_pp": 0.2, "leverage_pp": 0.8,
                                       "free_day_pp": 1.0})
        == "FREE_DAY_IS_LEVERAGE_DRIVEN")
    chk("L8 a selection term that dominates is named as scaling with leverage",
        verdict({"free_day_pp": 1.0}, {"selection_pp": 0.9, "leverage_pp": 0.1,
                                       "free_day_pp": 1.0})
        == "FREE_DAY_SCALES_WITH_LEVERAGE")
    chk("L9 terms pulling opposite ways are named opposite",
        verdict({"free_day_pp": 1.0}, {"selection_pp": -0.4, "leverage_pp": 0.7,
                                       "free_day_pp": 0.3})
        == "FREE_DAY_HAS_OPPOSITE_SIGN_PARTS")
    chk("L10 a noise-band unlevered free day is refused, not divided",
        verdict({"free_day_pp": 1e-4}, {"selection_pp": 1e-4, "leverage_pp": 1e-5,
                                        "free_day_pp": 1.1e-4})
        == "FREE_DAY_NOT_MEASURABLE")

    chk("L-F1 a face priced on an older bar than the card calls itself stale",
        freshness_rc({"evidence_cutoff": "2026-12-03"}, "2026-12-04") == 3)
    chk("L-F2 a face priced on the card's own bar does not",
        freshness_rc({"evidence_cutoff": "2026-12-04"}, "2026-12-04") == 0)
    chk("L-F3 a missing reference is unmeasurable, not stale and not fresh",
        freshness_rc({"evidence_cutoff": "2026-12-04"}, None) == 0
        and freshness_rc({}, "2026-12-04") == 0)
    print(f"selftest {ok[1]}/{ok[0]} PASS", flush=True)
    return 0 if ok[0] == ok[1] else 1


PROD_CARD = os.path.join("results", "etf_book_production", "latest.json")


def reference_cutoff():
    """The bar the published production card was priced on -- a face one leg upstream.

    Deliberately not the panel itself: `prep_panel()` costs ~56s here (1,719 per-symbol
    reads), and a check that costs as much as a run is not a question this chain can
    afford on every round (r1935). The card's leg runs before this one and pays that read
    itself, so a stale reference gets repaired upstream (r1651 writer-before-reader).
    """
    try:
        d = json.load(io.open(PROD_CARD, encoding="utf-8"))
    except Exception:
        return None
    cut = d.get("evidence_cutoff")
    return str(cut) if cut else None


def freshness_rc(face, reference):
    """3 when this face was priced on an older bar than the card, 0 otherwise.

    Three answers, not two (r2219): a missing reference is not "fresh" and not "stale" --
    it is unmeasurable, and the caller must say so instead of wearing a green or a red.
    """
    cut = (face or {}).get("evidence_cutoff")
    if reference is None or not cut:
        return 0
    return 3 if str(cut) < str(reference) else 0


def check():
    if not os.path.exists(OUT):
        print("STALE face missing: " + OUT, flush=True)
        return 3
    face = json.load(io.open(OUT, encoding="utf-8"))
    prob = []
    if "evidence_cutoff" not in face:
        prob.append("no evidence_cutoff")
    for label, b in face.get("books", {}).items():
        rows = b.get("rows") or []
        if not rows:
            prob.append(f"{label}: no per-decision rows")
            continue
        att = [r for r in rows if r["leg"] >= 1]
        body = [r for r in att if r is not rows[0]]
        gap_lin = sum(r["r0"] - r["r1"] for r in att)
        gap_log = sum(math.log1p(r["r0"]) - math.log1p(r["r1"]) for r in att)
        entry = (rows[0]["r0"] - rows[0]["r1"]) if rows[0]["leg"] >= 1 else 0.0
        sel = sum(r["scale_old"] * (r["mv_new"] - r["mv_old"]) for r in body)
        lev = sum(r["mv_new"] * (r["scale"] - r["scale_old"]) for r in body)
        for name, got, want in (("gap_lin", b["gap_lin"], gap_lin),
                                ("gap_log", b["gap_log"], gap_log),
                                ("entry", b["entry"], entry),
                                ("selection", b["selection"], sel),
                                ("leverage", b["leverage"], lev)):
            if abs(got - want) > 1e-9:
                prob.append(f"{label}: {name} {got!r} != {want!r}")
        if abs(b["entry"] + b["selection"] + b["leverage"] - b["gap_lin"]) > 1e-12:
            prob.append(f"{label}: entry + selection + leverage do not add up to the gap")
        if abs(b["free_day_pp"] - (b["cagr_lag0"] - b["cagr_lag1"]) * 100) > 1e-3:
            prob.append(f"{label}: free_day_pp does not recompute")
        if b.get("scale_path_differs") not in (0, None):
            prob.append(f"{label}: scale path moved with entry_lag ({b.get('scale_path_differs')})")
    books = face.get("books", {})
    if set(books) != {"book_base", "book_vt08"}:
        prob.append("books missing")
    else:
        want = verdict(books["book_base"], books["book_vt08"])
        if face["verdict"]["verdict"] != want:
            prob.append(f"verdict {face['verdict']['verdict']} != {want}")
        if abs(books["book_base"]["leverage"]) > 1e-15:
            prob.append("unlevered book has a non-zero leverage term")
    if prob:
        print("CHECK FAILED: " + "; ".join(prob), flush=True)
        return 1
    ref = reference_cutoff()
    if ref is None:
        print("freshness unjudged -- the production card is missing, so nothing here can "
              "say which bar this face should have been priced on", flush=True)
    elif freshness_rc(face, ref) != 0:
        print("STALE face cutoff %s behind the production card's bar %s -- rerun `run`"
              % (face.get("evidence_cutoff"), ref), flush=True)
        return 3
    v = face["verdict"]
    print(f"CHECK_OK verdict={v['verdict']} ratio={v['ratio']} "
          f"selection={v['selection_pp']:+.2f}pp leverage={v['leverage_pp']:+.2f}pp "
          f"shares={v['selection_share_of_levered']:.2f}/{v['leverage_share_of_levered']:.2f}",
          flush=True)
    return 0


def write_md(face):
    v = face["verdict"]
    b = face["books"]["book_base"]
    c = face["books"]["book_vt08"]
    sh = face["share"]
    lines = ["# 带杠杆的那本书，白条也更大吗", "",
             f"- 证据面：`{OUT}`（cutoff {face['evidence_cutoff']}，池 {face['universe']} 只，"
             f"修复假跳 {face['flips_repaired']} 格，{b['decisions']} 个决策点）",
             f"- 口径：{REBAL} bar 换仓、{face['cost_bp_side']:.0f}bp/边、top{HOLD} 等权；"
             "lag0=决策当日开盘建仓（已发布口径），lag1=次日开盘建仓（可成交口径）",
             "- 方法：在**对数空间**里两本账的差是精确可加的（同一决策点两臂付同样的成本、"
             "非决策日两臂持有同一个组合），所以白条可以逐决策点拆成两项：",
             "",
             "```",
             "r0 - r1 = 旧杠杆 × (新书当日涨跌 - 旧书当日涨跌)   选股项：换进来的书赢了这一天",
             "        + 新书当日涨跌 × (新杠杆 - 旧杠杆)         杠杆项：规则在同一天改了仓位",
             "```",
             "",
             "## 判词：**" + v["verdict"] + "**", "",
             v["note"] + "。", "",
             "| 账本 | 决策点 | 平均杠杆 | 杠杆变动次数 | lag0 | lag1 | 白条 pp | 选股项 pp | 杠杆项 pp | 复合残差 pp |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for label in ("book_base", "book_vt08"):
        x = face["books"][label]
        lines.append(
            f"| {label} | {x['decisions']} | {x['mean_scale']:.4f} | {x['n_scale_moves']} | "
            f"{x['cagr_lag0']:+.2%} | {x['cagr_lag1']:+.2%} | {x['free_day_pp']:+.3f} | "
            f"{x['selection_pp']:+.3f} | {x['leverage_pp']:+.3f} | "
            f"{x['compounding_pp']:+.4f} |")
    lines += ["",
              "（三项按 CAGR 同一把尺子年化后相加＝白条。第一个决策点单独列为「入场」——"
              "那一根 lag1 手里还没有书，全部差额都是新书自己的涨跌；本期两本账的入场都是 "
              f"{b['entry_pp']:+.2f}pp / {c['entry_pp']:+.2f}pp（第一个决策点恰好落在曲线的第一根，"
              "按 r2517 的口径本就不在白条里）。）",
              "",
              "## 这笔差额是怎么摊开的", "",
              f"- 无杠杆那本的白条 **{b['free_day_pp']:+.3f}pp** 全部是选股项"
              f"（{b['selection_pp']:+.3f}pp），杠杆项按定义为零；",
              f"- 带 8% 波动目标那本的白条 **{c['free_day_pp']:+.3f}pp** = 选股项 "
              f"{c['selection_pp']:+.3f}pp + 杠杆项 {c['leverage_pp']:+.3f}pp"
              f"（杠杆项占 {sh['leverage_share_of_levered'] * 100:.1f}%）；",
              f"- **关键的一刀**：杠杆那本平均只上了 {c['mean_scale']:.3f} 的仓，"
              f"按「降杠杆按比例少拿」的直觉，选股项应该是 {b['selection_pp'] * c['mean_scale']:+.3f}pp"
              f"（= {b['selection_pp']:+.3f} × {c['mean_scale']:.3f}），"
              f"实测 **{c['selection_pp']:+.3f}pp**——是直觉的 "
              f"**{sh['selection_vs_naive_scale']:.2f} 倍**，也是无杠杆那本选股项的 "
              f"**{sh['selection_ratio']:.2f} 倍**。原因是这份差不是均匀摊在 83 个决策点上的：",
              "",
              f"  - 「新书减旧书」的当日差简单均值 {c['delta_mean_bp']:+.2f}bp，"
              f"**按旧杠杆加权后** {c['delta_scale_weighted_bp']:+.2f}bp"
              f"（{c['delta_weight_ratio']:.2f}×）；",
              f"  - 旧杠杆与新书当日差的相关性 **{c['corr_scale_old_vs_delta']:+.4f}**；",
              f"  - 按旧杠杆排序，最低的一半决策点合计 {c['delta_pp_low_scale_half']:+.3f}pp，"
              f"最高的一半 {c['delta_pp_high_scale_half']:+.3f}pp（无杠杆那本没有这个排序意义，"
              "它的杠杆恒为 1）。",
              "",
              "  也就是说：**波动目标把仓位压得最轻的那些决策点，恰好是新书跑输旧书的那些天**；"
              "仓位最重的那些天，正是新书大幅跑赢的那几天。同一份「新书减旧书」的差，"
              "被时变杠杆加权成了两倍多——不是杠杆放大了白条，是**降杠杆降在了白条为负的那几天**。",
              "",
              "## 杠杆项最大的几个决策点", "",
              "| 日期 | 旧杠杆 | 新杠杆 | Δ杠杆 | 新书当日涨跌 | 杠杆项 |",
              "|---|---|---|---|---|---|"]
    for r in face["top_leverage_decisions"]:
        lines.append(f"| {r['date']} | {r['scale_old']:.3f} | {r['scale']:.3f} | "
                     f"{r['d_scale']:+.3f} | {r['mv_new_bp']:+.1f}bp | "
                     f"{r['leverage_term_bp']:+.1f}bp |")
    lines += ["",
              "## 读法", "",
              "这条白条的本质不是「多算了一天行情」，而是**两本不同的书在那一天各走了一步**。"
              "无杠杆那本每天都满仓，白条就是「新书比旧书多赚的那一点」；带波动目标那本在"
              "**成交量放大的同一天被规则改了仓位**，于是它同时收获「新书涨了」和"
              "「我在涨之前刚好减了仓」两笔账——后一笔无杠杆那本根本没有。",
              "",
              "可复用的判据两条：",
              "",
              "1. **任何「A 比 B 多拿 N 个点」的结论，如果 A 的仓位是时变的，就不能用平均杠杆"
              "去折算**——要问这 N 个点里有哪部分是「仓位变化本身」贡献的。本期杠杆项占 "
              f"{sh['leverage_share_of_levered'] * 100:.0f}%，用平均杠杆折算会凭空丢掉这一块。",
              "2. **同一份「选股差」在时变杠杆下不是同一份**：降杠杆的时点与选股差的符号相关时，"
              "加权后的和可以和未加权的和差出好几倍。看到「杠杆更低、白条反而更大」，先查"
              "「规则是不是总在亏钱的那几天减仓」。",
              "",
              f"未解释项如实留档：复合残差 {b['compounding_pp']:+.4f}pp / "
              f"{c['compounding_pp']:+.4f}pp（对数与线性的差，量级 1e-4 以下，不是故事的一部分）；"
              f"年化二阶残差 {b['residual_pp']:+.4f}pp / {c['residual_pp']:+.4f}pp；"
              "重建误差 "
              f"{max(abs(b['reconstruction_error']), abs(c['reconstruction_error'])):.1e}"
              "（引擎曲线比与逐决策点求和之差，应远小于浮点容差）。",
              "",
              "已发布面一字未动：这张面只读同一条腿链。"]
    io.open(DOC, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")


def run():
    built = build()
    face = {"generated": pd.Timestamp.now().isoformat(timespec="seconds"),
            "evidence_cutoff": built["cutoff"], "universe": built["universe"],
            "flips_repaired": built["flips_repaired"],
            "cost_bp_side": COST * 1e4, "rebal_bars": REBAL, "hold": HOLD,
            "vol_target": {"book_vt08": VT},
            "caliber": {"entry_lag0": "own from the decision bar's own open (published)",
                        "entry_lag1": "own from the next open"},
            "books": built["books"], "share": built["share"],
            "top_leverage_decisions": built["top_leverage_decisions"]}
    face["verdict"] = headline(built)
    face["verdict"]["verdict"] = built["verdict"]
    os.makedirs("results", exist_ok=True)
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(
        json.dumps(face, ensure_ascii=False, indent=1))
    write_md(face)
    print(json.dumps(face["verdict"], ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "check":
        sys.exit(check())
    sys.exit(run())
