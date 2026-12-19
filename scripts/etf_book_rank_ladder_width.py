"""Is the width drawdown in the tail of the ranking? A ladder, not a second look.

r2560 closed the mix channel (a commodity name quota buys back 0.31pp of a 10.22pp width
spread, print 3.0%) and named its own next pointer: after removing the mix, the remaining
~9.9pp "candidate is the tail of the ranking -- N35 ranks 6-35 vs N5 ranks 2-5". That
pointer was a sentence, not a measurement. This face measures it, and it does so with an
identity rather than a narrator:

    the engine is equal weight, so the widest book's gross return on any bar is exactly

        book35 = (5/35) * head(ranks 1-5) + (30/35) * tail(ranks 6-35)

    where head/tail are the SAME names renormalised to a 100% allocation. The narrow book
    is 100% head. Therefore "the width spread is the tail" is not a hypothesis about
    behaviour -- it is the arithmetic of swapping 85.7% of the book from head to tail, and
    the only open question is how deep each sleeve actually fell.

Three readings, in the order they are printed:
  1. ladder     -- window drawdown and full-sample stats for each depth band (1 / 2-5 /
                   6-10 / 11-20 / 21-35), each renormalised to a 100% allocation so the
                   numbers are comparable across bands of different size.
  2. blend      -- the identity above, checked per bar at 1e-12; the printed blend weights
                   say how much of the wide book is tail.
  3. verdict    -- tail sleeve window drawdown vs head sleeve window drawdown, against
                   frozen lines stated HERE, before the run.

Frozen lines (this face's own, not borrowed):
  gap_pp = (dd_tail - dd_head) * 100        negative = the tail fell deeper
  TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE   gap_pp <= -5.0  AND the tail sleeve reproduces the
                                      book's own window drawdown within 3.0pp
  HEAD_RANKS_CARRY_THE_WIDTH_DAMAGE   gap_pp >= +2.0
  ALL_RANKS_FALL_TOGETHER             |gap_pp| < 2.0
  MIXED_BAND                          otherwise (the tail is deeper but is not the book)

The 5pp line is r2560's remaining 9.9pp cut in half: a tail that does not give up at least
half the spread is not "the" cause. The 3.0pp reproduction band is the same band r2557 used
for its random-book control, so a tail sleeve that misses the book by more than that is
telling a different story than "the book is the tail".

What this face does NOT do: no new engine, no new score, no preregistration, no admission
claim. `baseline` reproduces `etf_equity_alpha.run_with_attribution` bar for bar at N35 and
at N5, and the bucket ladder is proven to add up to the book before any bucket is read.

  python scripts/etf_book_rank_ladder_width.py run [--bp=8] [--out=...]
  python scripts/etf_book_rank_ladder_width.py run --check
  python scripts/etf_book_rank_ladder_width.py --selftest
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
from config import PATHS


import face_input_gate as FIG                            # noqa: E402  bar + pin rulers (r2857)

# r2857: this face read results/etf_book_commodity_floor_attribution.json and the engines but its check() only re-added its own arithmetic --
# it could not see an input move (r1311). Same bar + pin rulers as r2855/r2856.
INPUTS = [
    "results/etf_book_commodity_floor_attribution.json",
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
]

WIDE = 35
NARROW = 5
REBAL = 20
# r2557's measured window, carried as a POINTER for the reproduction check, never as an input
R2557_WINDOW = ("2021-09-14", "2022-11-01")
R2560_SPREAD_PP = 10.22
# frozen lines -- see docstring
TAIL_GAP_LINE_PP = 5.0
HEAD_GAP_LINE_PP = 2.0
TAIL_REPRO_BAND_PP = 3.0

DEPTH_BANDS = [("rank1", [1]), ("ranks2to5", [2, 3, 4, 5]), ("ranks6to10", list(range(6, 11))),
               ("ranks11to20", list(range(11, 21))), ("ranks21to35", list(range(21, 36)))]
HEAD_BAND = [1, 2, 3, 4, 5]
TAIL_BAND = list(range(6, 36))

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_rank_ladder_width.json")


def run_ranked(close, openp, amt, score, cls, rebal, n_hold, cost, start=A.START):
    """`etf_equity_alpha.run_with_attribution`'s leg chain verbatim, plus a rank ledger.

    Only addition: at every decision the picks are numbered 1..n_hold by the score that
    bought them, and each bar's P&L is booked against that number. Nothing about selection,
    weighting, costing or timing changes -- `baseline_identical` below proves it.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held, rank = 1.0, {}, {}
    curve, gross, turns = [], [], []
    ledgers = []

    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        cost_paid = 0.0
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                cost_paid = cost * turn
                equity *= (1.0 - cost_paid)
                turns.append(turn)
                held = w
                rank = {p: j + 1 for j, p in enumerate(picks)}
        r_tot = 0.0
        by_rank = {}
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                rp = wt * (b / a - 1.0)
                r_tot += rp
                j = rank[p]
                by_rank[j] = by_rank.get(j, 0.0) + rp
        equity *= (1.0 + r_tot)
        curve.append((nxt, equity))
        gross.append((nxt, r_tot))
        ledgers.append(by_rank)

    ser = pd.Series(dict(curve)).sort_index()
    gross_ser = pd.Series(dict(gross)).sort_index()
    ledger = pd.DataFrame(ledgers, index=pd.DatetimeIndex([d for d, _ in curve]))
    ledger = ledger.reindex(columns=list(range(1, n_hold + 1))).fillna(0.0)
    return {
        "net": ser,
        "gross": gross_ser,
        "rank_ledger": ledger,
        "turnover": float(np.mean(turns)) if turns else 0.0,
    }


def band_curve(ledger, ranks, n_hold):
    """A band renormalised to a 100% allocation: sum the band's booked P&L, scale by n_hold/k.

    The ledger already carries the 1/n_hold weight, so the sum over a band of k names is
    (1/n_hold) * (sum of the k names' returns); multiplying by n_hold / k turns it into the
    equal-weight return of holding only that band. Empty bands return an empty curve, never
    a zero curve that would read as "flat".
    """
    cols = [r for r in ranks if r in ledger.columns]
    k = len(cols)
    if k == 0:
        return None
    sub = ledger[cols].sum(axis=1)
    return (1.0 + sub * (float(n_hold) / float(k))).cumprod()


def max_drawdown_window(ser):
    """Peak-to-trough of the deepest drawdown, both ends taken from THIS series alone."""
    ser = ser.dropna()
    dd = ser / ser.cummax() - 1.0
    trough = dd.idxmin()
    peak = ser.loc[:trough].idxmax()
    return peak, trough, float(dd.min())


def in_window_drawdown(ser, peak, trough):
    """How deep a (possibly different) sleeve fell between those two dates, own peak inside."""
    sl = ser.loc[(ser.index >= peak) & (ser.index <= trough)]
    if len(sl) < 2:
        return None
    return float((sl / sl.cummax() - 1.0).min())


def blend_identity(ledger, n_hold, head=HEAD_BAND, tail=TAIL_BAND):
    """book gross == (k_head/n) * head + (k_tail/n) * tail, per bar, in simple returns."""
    h = ledger[[r for r in head if r in ledger.columns]].sum(axis=1)
    t = ledger[[r for r in tail if r in ledger.columns]].sum(axis=1)
    book = ledger.sum(axis=1)
    k_h, k_t = len([r for r in head if r in ledger.columns]), len([r for r in tail if r in ledger.columns])
    # h and t already carry the 1/n weight, so the identity is just h + t == book; the
    # printed blend weights come from the same counts.
    dev = float((h + t - book).abs().max()) if len(book) else 0.0
    return {
        "bars": int(len(book)),
        "max_abs_dev": dev,
        "head_names": k_h,
        "tail_names": k_t,
        "head_share_of_book": round(k_h / float(n_hold), 6),
        "tail_share_of_book": round(k_t / float(n_hold), 6),
        "identical": bool(len(book) > 0 and dev <= 1e-12),
    }


def verdict_for(read):
    """Frozen rule (see docstring). `read` carries the two sleeve window drawdowns."""
    dd_head, dd_tail = read["head"], read["tail"]
    gap = round((dd_tail - dd_head) * 100.0, 4)
    book_gap = round((dd_tail - read["book"]) * 100.0, 4)
    if gap <= -TAIL_GAP_LINE_PP and abs(book_gap) <= TAIL_REPRO_BAND_PP:
        v = "TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE"
    elif gap >= HEAD_GAP_LINE_PP:
        v = "HEAD_RANKS_CARRY_THE_WIDTH_DAMAGE"
    elif abs(gap) < HEAD_GAP_LINE_PP:
        v = "ALL_RANKS_FALL_TOGETHER"
    else:
        v = "MIXED_BAND"
    return v, {"gap_pp": gap, "tail_vs_book_pp": book_gap,
               "head_window_dd": round(dd_head, 6), "tail_window_dd": round(dd_tail, 6),
               "book_window_dd": round(read["book"], 6),
               "narrow_window_dd": round(read["narrow"], 6) if read.get("narrow") is not None else None}


def run(bp=8, out_path=OUT_JSON):
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    sub_close, sub_open, sub_amt = close[cols], openp[cols], amt[cols]
    sub_cls = cls[cols]
    score = E.build_score(sub_close, sub_amt, feats)
    cost = bp / 10000.0

    wide = run_ranked(sub_close, sub_open, sub_amt, score, sub_cls, REBAL, WIDE, cost)
    narrow = run_ranked(sub_close, sub_open, sub_amt, score, sub_cls, REBAL, NARROW, cost)
    print(json.dumps({"stage": "books", "bars": int(len(wide["net"])),
                      "cutoff": str(wide["net"].index[-1].date())}), flush=True)

    # CONTROL: both books must be the published engine, bar for bar.
    identity = {}
    for label, mine, n in (("n%d" % WIDE, wide, WIDE), ("n%d" % NARROW, narrow, NARROW)):
        eng, _, _, _ = A.run_with_attribution(sub_close, sub_open, sub_amt, score, sub_cls,
                                              rebal=REBAL, n_hold=n, cost=cost)
        joined = pd.concat([eng.rename("engine"), mine["net"].rename("mine")], axis=1).dropna()
        max_abs = float((joined["engine"] - joined["mine"]).abs().max()) if len(joined) else None
        identity[label] = {
            "cell": "N%d_R%d" % (n, REBAL),
            "bars_compared": int(len(joined)),
            "bars_engine": int(len(eng)),
            "bars_mine": int(len(mine["net"])),
            "max_abs_diff": max_abs,
            "identical": bool(len(joined) == len(eng) == len(mine["net"])
                              and max_abs is not None and max_abs <= 1e-12),
        }

    blend = blend_identity(wide["rank_ledger"], WIDE)

    peak, trough, book_dd = max_drawdown_window(wide["net"])
    window_ok = (str(peak.date()) == R2557_WINDOW[0] and str(trough.date()) == R2557_WINDOW[1])

    bands = []
    for name, ranks in DEPTH_BANDS:
        cur = band_curve(wide["rank_ledger"], ranks, WIDE)
        if cur is None:
            bands.append({"band": name, "names": len(ranks), "note": "empty band"})
            continue
        st = A.stats2(cur, name)
        bands.append({
            "band": name,
            "names": len(ranks),
            "window_dd": round(in_window_drawdown(cur, peak, trough), 6),
            "cagr": st.get("cagr"),
            "sharpe": st.get("sharpe"),
            "maxdd": st.get("maxdd"),
        })

    head_cur = band_curve(wide["rank_ledger"], HEAD_BAND, WIDE)
    tail_cur = band_curve(wide["rank_ledger"], TAIL_BAND, WIDE)
    read = {
        "head": in_window_drawdown(head_cur, peak, trough),
        "tail": in_window_drawdown(tail_cur, peak, trough),
        "book": in_window_drawdown(wide["net"], peak, trough),
        "narrow": in_window_drawdown(narrow["net"], peak, trough),
    }
    # the head sleeve of the wide book IS the narrow book's selection; prove the scale-up.
    # NOTE: head_cur is already a gross curve -- do NOT pass it through pct_change(), whose
    # first element is NaN: fillna(0) there silently drops the first bar's return and shifts
    # the whole level (caught by this very identity at 0.039 on the first run).
    head_identity = None
    ng = run_ranked(sub_close, sub_open, sub_amt, score, sub_cls, REBAL, NARROW, 0.0)
    joined = pd.concat([ng["net"].rename("narrow_gross"), head_cur.rename("head")], axis=1).dropna()
    if len(joined):
        d = float((joined["narrow_gross"] - joined["head"]).abs().max())
        head_identity = {"bars_compared": int(len(joined)), "max_abs_diff": d,
                         "identical": bool(len(joined) == len(ng["net"]) and d <= 1e-9)}

    verdict, detail = verdict_for(read)
    spread_pp = round((in_window_drawdown(narrow["net"], peak, trough) - read["book"]) * 100.0, 4)

    def own_window(ser):
        p, t, dd = max_drawdown_window(ser)
        return {"peak": str(p.date()), "trough": str(t.date()), "maxdd": round(dd, 6)}

    alignment = {
        "wide_own_window": own_window(wide["net"]),
        "narrow_own_window": own_window(narrow["net"]),
        "head_sleeve_own_window": own_window(head_cur),
        "tail_sleeve_own_window": own_window(tail_cur),
        "same_window_as_wide": {
            "narrow": str(max_drawdown_window(narrow["net"])[0].date()) == str(peak.date()),
            "head_sleeve": str(max_drawdown_window(head_cur)[0].date()) == str(peak.date()),
            "tail_sleeve": str(max_drawdown_window(tail_cur)[0].date()) == str(peak.date()),
        },
        "note": "the published 10.22pp width spread is a FULL-SAMPLE maxdd difference; "
                "`window.width_spread_pp` here is the same two books measured inside the "
                "wide book's own window. Read them side by side: if the narrow book's worst "
                "14 months sit elsewhere, those two numbers are not the same question.",
    }
    out = {
        "kind": "etf_book_rank_ladder_width",
        "evidence_cutoff": str(wide["net"].index[-1].date()),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "script": "scripts/etf_book_rank_ladder_width.py",
        "engine": "etf_equity_alpha.run_with_attribution leg chain (rank ledger added; "
                  "selection/weights/cost/timing unchanged, proven identical bar-by-bar)",
        "caliber": {
            "universe": "equity + commodity + convertible (etf_walkforward_capacity.BOND_FREE)",
            "universe_symbols": len(cols),
            "rebal": REBAL,
            "cost_bp_per_side": bp,
            "no_vol_target": True,
            "band_scaling": "band P&L summed then scaled by n_hold/k, so every band is a "
                            "100%-allocation sleeve and bands of different size are comparable",
            "window": [str(peak.date()), str(trough.date())],
            "window_source": "peak->trough of this face's own N%d net curve, not an input" % WIDE,
            "relation_to_published_faces": [
                "results/etf_book_commodity_floor_attribution.json (r2560) -- closed the mix "
                "channel at 3.0% and named this pointer; this face measures the pointer",
                "research/ETF_BOOK_DRAWDOWN_MECHANISM.md (r2557) -- split the same window into "
                "beta leg vs selection leg; this face splits the SELECTION leg by rank depth",
            ],
        },
        "books": {"wide_n": WIDE, "narrow_n": NARROW,
                  "wide_maxdd": round(book_dd, 6),
                  "narrow_maxdd": round(A.stats2(narrow["net"], "n%d" % NARROW)["maxdd"], 6),
                  "wide_turnover": round(wide["turnover"], 4),
                  "narrow_turnover": round(narrow["turnover"], 4)},
        "window": {"peak": str(peak.date()), "trough": str(trough.date()),
                   "book_window_dd": round(read["book"], 6),
                   "width_spread_pp": spread_pp,
                   "r2557_window": list(R2557_WINDOW),
                   "window_reproduced": bool(window_ok),
                   "r2560_spread_pp_pointer": R2560_SPREAD_PP},
        "engine_identity": identity,
        "head_sleeve_identity": head_identity,
        "blend_identity": blend,
        "depth_ladder": bands,
        "alignment": alignment,
        "read": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in read.items()},
        "verdict": verdict,
        "verdict_detail": detail,
    }
    if not all(v["identical"] for v in identity.values()) or not blend["identical"]:
        out["verdict"] = "INPUT_DRIFT"
        out["honest"] = ["a control did not hold (engine identity or the per-bar blend); "
                         "no ladder reading is published"]
    elif head_identity is not None and not head_identity["identical"]:
        out["verdict"] = "HEAD_SCALE_DRIFT"
        out["honest"] = ["the head sleeve of the wide book does not reproduce the narrow book "
                         "at 1e-9; the ladder is arithmetically fine but the comparison is not"]
    elif not window_ok:
        out["verdict"] = "WINDOW_DRIFT"
        out["honest"] = ["the window re-derives to %s->%s, published was %s->%s"
                         % (peak.date(), trough.date(), R2557_WINDOW[0], R2557_WINDOW[1])]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("verdict", "verdict_detail", "read", "window",
                                          "blend_identity", "depth_ladder")},
                     ensure_ascii=False, indent=1))
    print("saved", out_path)
    return out


def check(out_path=OUT_JSON):
    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    stale = FIG.stale_reasons(doc, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    problems = []
    for k in ("n%d" % WIDE, "n%d" % NARROW):
        e = (doc.get("engine_identity") or {}).get(k) or {}
        if not e.get("identical"):
            problems.append("engine identity %s does not hold" % k)
        if e.get("bars_compared") != e.get("bars_engine"):
            problems.append("%s compared a different number of bars" % k)
    b = doc.get("blend_identity") or {}
    if not b.get("identical"):
        problems.append("per-bar blend identity does not hold (dev=%s)" % b.get("max_abs_dev"))
    if abs((b.get("head_share_of_book") or 0) + (b.get("tail_share_of_book") or 0) - 1.0) > 1e-9:
        problems.append("blend shares do not sum to 1")
    read = doc.get("read") or {}
    if read.get("head") is None or read.get("tail") is None:
        problems.append("sleeve window drawdown missing")
    else:
        v, det = verdict_for({"head": read["head"], "tail": read["tail"],
                              "book": read["book"], "narrow": read.get("narrow")})
        if v != doc.get("verdict"):
            problems.append("verdict re-derives to %s, published %s" % (v, doc.get("verdict")))
        if abs(det["gap_pp"] - ((doc.get("verdict_detail") or {}).get("gap_pp") or 0)) > 1e-6:
            problems.append("gap re-derives to %s, published %s"
                            % (det["gap_pp"], (doc.get("verdict_detail") or {}).get("gap_pp")))
    # every band's drawdown must be at or above -100% and the widest band must be present
    names = [r.get("band") for r in (doc.get("depth_ladder") or [])]
    want = [n for n, _ in DEPTH_BANDS]
    if names != want:
        problems.append("depth ladder moved: %s" % names)
    for r in doc.get("depth_ladder") or []:
        if r.get("window_dd") is not None and not (-1.0 <= r["window_dd"] <= 0.0):
            problems.append("%s window_dd out of range: %s" % (r.get("band"), r["window_dd"]))
    # the ladder must partition the ledger: every rank 1..WIDE belongs to exactly one band
    seen = []
    for _, ranks in DEPTH_BANDS:
        seen.extend(ranks)
    if sorted(seen) != list(range(1, WIDE + 1)):
        problems.append("depth bands do not partition ranks 1..%d" % WIDE)
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "window": (doc.get("window") or {}).get("window")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        assert cond, msg
        legs += 1

    # L1 depth bands partition ranks 1..WIDE with no gap and no overlap
    seen = []
    for _, ranks in DEPTH_BANDS:
        seen.extend(ranks)
    chk(sorted(seen) == list(range(1, WIDE + 1)), "bands partition 1..%d: %s" % (WIDE, sorted(seen)))
    chk(len(seen) == len(set(seen)), "no rank appears twice")
    chk(HEAD_BAND + TAIL_BAND == list(range(1, WIDE + 1)), "head+tail is the whole book")

    # L2 the ledger's weight is 1/n, so a band of k is scaled by n/k to become a 100% sleeve.
    #    Five names each returning +2% must read +2% whether the book is 5 wide or 35 wide.
    idx = pd.DatetimeIndex(["2024-01-01", "2024-01-02"])
    led5 = pd.DataFrame({r: [0.02 / 5, 0.0] for r in HEAD_BAND}, index=idx).reindex(
        columns=list(range(1, 6))).fillna(0.0)
    head = band_curve(led5, HEAD_BAND, 5)
    chk(abs(float(head.iloc[0]) - 1.02) < 1e-12, "5-name band at n=5 -> %s" % float(head.iloc[0]))
    led35 = pd.DataFrame({r: [0.02 / 35, 0.0] for r in HEAD_BAND}, index=idx).reindex(
        columns=list(range(1, 36))).fillna(0.0)
    head35 = band_curve(led35, HEAD_BAND, WIDE)
    chk(abs(float(head35.iloc[0]) - 1.02) < 1e-12,
        "same 5 names inside a 35-name book scale back to 100%%: %s" % float(head35.iloc[0]))
    # ...and a 1-name band at +1% is +1% whether its weight is 1/5 or 1/35
    led1 = pd.DataFrame({1: [0.01 / 35, 0.0]}, index=idx).reindex(
        columns=list(range(1, 36))).fillna(0.0)
    chk(abs(float(band_curve(led1, [1], WIDE).iloc[0]) - 1.01) < 1e-12, "1-name band scale")

    # L3 empty band returns None, never a flat curve that would read as "no damage"
    chk(band_curve(led1, [99], WIDE) is None, "empty band -> None")

    # L4 window detection is peak-then-trough, and the peak is taken from the same series
    ser = pd.Series([1.0, 1.2, 0.9, 1.5, 0.6, 0.8],
                    index=pd.date_range("2024-01-01", periods=6))
    peak, trough, dd = max_drawdown_window(ser)
    chk(str(peak.date()) == "2024-01-04", "peak is the pre-trough max: %s" % peak.date())
    chk(str(trough.date()) == "2024-01-05", "trough: %s" % trough.date())
    chk(abs(dd + 0.6) < 1e-12, "maxdd -60%%: %s" % dd)

    # L4b an outside-the-window peak must not be used (r2558's lesson, restated here)
    other = pd.Series([2.0, 0.9, 1.0, 0.75], index=pd.date_range("2024-01-01", periods=4))
    wd = in_window_drawdown(other, pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-04"))
    chk(abs(wd + 0.25) < 1e-12, "window drawdown uses its own peak: %s" % wd)

    # L5 the frozen verdict arms are reachable and land on the right word
    def v(head, tail, book, narrow=None):
        return verdict_for({"head": head, "tail": tail, "book": book,
                            "narrow": narrow if narrow is not None else book})[0]

    chk(v(-0.13, -0.26, -0.2593) == "TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE", "tail deep + matches book")
    chk(v(-0.13, -0.26, -0.19) == "MIXED_BAND", "tail deep but not the book")
    chk(v(-0.20, -0.21, -0.26) == "ALL_RANKS_FALL_TOGETHER", "same shape -> together")
    chk(v(-0.26, -0.13, -0.2593) == "HEAD_RANKS_CARRY_THE_WIDTH_DAMAGE", "head deeper")

    # L6 the frozen lines are the ones the docstring names
    chk((TAIL_GAP_LINE_PP, HEAD_GAP_LINE_PP, TAIL_REPRO_BAND_PP) == (5.0, 2.0, 3.0), "frozen lines")

    # L7 the blend identity is an identity, and a broken ledger is caught instead of tolerated
    led2 = pd.DataFrame({1: [0.01, -0.02], 2: [0.005, 0.01], 6: [-0.004, 0.003]},
                        index=idx).reindex(columns=list(range(1, 36))).fillna(0.0)
    b = blend_identity(led2, 35)
    chk(b["identical"] and b["max_abs_dev"] <= 1e-12, "blend identity holds: %s" % b["max_abs_dev"])
    chk(abs(b["head_share_of_book"] - 5 / 35.0) < 1e-6, "head share %s" % b["head_share_of_book"])
    chk(abs(b["tail_share_of_book"] - 30 / 35.0) < 1e-6, "tail share %s" % b["tail_share_of_book"])
    led3 = led2.copy()
    led3.loc[idx[0], 35] = 0.02  # a rank that the head+tail partition must cover
    b3 = blend_identity(led3, 35, tail=list(range(6, 35)))  # tail stops at 34 -> rank 35 leaks
    chk(not b3["identical"], "a band partition with a gap must break the blend identity")

    # L8 books of different width cannot produce the same ledger width
    chk(len(HEAD_BAND) == 5 and len(TAIL_BAND) == 30, "band sizes 5/30")

    # L9 a sleeve curve must keep its OWN first bar. Rebuilding a gross curve through
    #    pct_change().fillna(0) loses bar 1 and shifts the level for the whole sample --
    #    this face's first run published HEAD_SCALE_DRIFT for exactly that reason.
    led_f = pd.DataFrame({1: [0.02 / WIDE, 0.0], 2: [0.0, 0.0]}, index=idx).reindex(
        columns=list(range(1, 36))).fillna(0.0)
    c1 = band_curve(led_f, [1], WIDE)
    chk(abs(float(c1.iloc[0]) - 1.02) < 1e-12, "sleeve keeps bar 1: %s" % float(c1.iloc[0]))
    shifted = (1.0 + c1.pct_change().fillna(0.0)).cumprod()
    chk(abs(float(shifted.iloc[0]) - 1.0) < 1e-12,
        "pct_change rebuild drops bar 1 -- the bug this leg pins")
    # L8 the face gate (r2857): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [],
        "a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "a face without a pin map says NO_INPUT_FINGERPRINT")
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    chk(any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)),
        "a moved input is caught by the pin, not the bar")

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if not args or args[0] != "run":
        print(__doc__)
        return 2
    bp = 8
    out_path = OUT_JSON
    for a in args[1:]:
        if a.startswith("--bp="):
            bp = int(float(a.split("=", 1)[1]))
        elif a.startswith("--out="):
            out_path = a.split("=", 1)[1]
    if "--check" in args:
        return check(out_path)
    run(bp=bp, out_path=out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
