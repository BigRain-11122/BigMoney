"""How much of the width drawdown is the commodity squeeze? An attribution, not a re-answer.

r2555 measured the squeeze (commodity 25.2% -> 11.2% as width goes N5 -> N35, drawdown
-15.71% -> -25.93%). r2563 already PAID for the obvious follow-up with a weight re-scaling
floor (`scripts/etf_book_commodity_floor.py`, verdict FLOOR_PARTIALLY_RESTORES, card
research/ETF_BOOK_COMMODITY_FLOOR.md): pinning the commodity weight buys back 2.06pp of a
10.2pp spread and costs a third of the capacity. That question is answered; this face does
not re-answer it and does not re-run r2563's 15 cells or its AUM column.

What r2563 left unnamed is the SIZE of the mix channel as a share of the width damage. This
face names it with a SECOND, independent mechanism -- a NAME quota instead of a weight
re-scaling -- so the reading does not rest on one implementation:
  * the engine is equal weight (w = 1/n_hold), so this face requires at least
    `ceil(floor * n_hold)` commodity NAMES per decision, picked by the same score; the rest
    are the highest scoring non-commodity names. floor=0 is the control arm and must
    reproduce `etf_equity_alpha.run_with_attribution` BAR FOR BAR to 1e-12, or nothing below
    the control line is published (verdict INPUT_DRIFT).
  * the readout is `attribution`: width_effect_pp = widest maxdd minus narrowest maxdd with
    the mix left alone; floor_effect_pp = what the pin buys back at the widest arm;
    mix_share_of_width_drawdown_pct = floor_effect / |width_effect|. That last number is what
    this face exists to print, and the check re-derives it.

Agreement with r2563 is the point: two different floor mechanics (weight re-scale vs name
quota) must land on the same reading -- the squeeze is not the lever. A disagreement between
them would itself be the finding.

The four verdict words below (FLOOR_RESTORES_*/FLOOR_TOO_SMALL/FLOOR_PARTIAL_BAND) are this
face's own frozen lines, stated against r2555's 10.22pp spread:
  * dd_gain = maxdd(floor) - maxdd(0)   in pp, positive = shallower
  * cagr_loss = cagr(0) - cagr(floor)   in pp, positive = the pin costs return
  FLOOR_RESTORES_DRAWDOWN_CHEAPLY   dd_gain >= 8.0 and cagr_loss <= 2.0
  FLOOR_RESTORES_DRAWDOWN_AT_A_PRICE dd_gain >= 8.0 and cagr_loss >  2.0
  FLOOR_TOO_SMALL_TO_MATTER         dd_gain <  3.0
  FLOOR_PARTIAL_BAND                otherwise
The 8pp line is r2555's complaint restated: a pin that cannot buy back at least 8 of those
10.2 points is not answering it. r2563 printed 2.06pp at a 25% weight floor; under 3pp is
called noise here.

Nothing here is a new backtest: same panel, same score, same cost, one constraint added.
Exploratory: no preregistration, no admission claim.

  python scripts/etf_book_commodity_floor_attribution.py run [--bp=8] [--out=...]
  python scripts/etf_book_commodity_floor_attribution.py run --check
  python scripts/etf_book_commodity_floor_attribution.py --selftest
"""
import json
import math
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

import face_input_gate as FIG                            # noqa: E402  bar + pin rulers

# r2856: r2854 re-ran this face on a moved panel and got DRIFT -- its check only re-added
# its own arithmetic and had no pin. Same two rulers r2855 put on the width face.
INPUTS = [
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
]

WIDTHS = [5, 12, 20, 35]
FLOORS = [0.0, 0.15, 0.30]
REBAL = 20
FLOOR_CLASS = "commodity"
# frozen thresholds (see docstring) -- the widest priced arm is the verdict arm
DD_GAIN_LINE_PP = 8.0
CAGR_LOSS_LINE_PP = 2.0
DD_NOISE_PP = 3.0
# r2555's published spread, carried as a POINTER for the reader, never as a gate
R2555_SPREAD_PP = 10.22

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_commodity_floor_attribution.json")


def names_for_floor(floor, n_hold):
    """How many names of the pinned class a `floor` weight implies on an equal-weight book."""
    if floor <= 0:
        return 0
    k = int(math.ceil(floor * n_hold - 1e-12))
    return max(0, min(k, n_hold))


def pick_with_floor(s, cls, n_hold, floor, pinned=FLOOR_CLASS):
    """Top-`n_hold` by score, but at least `names_for_floor(floor, n_hold)` from `pinned`.

    Ties are broken by `nlargest`, exactly as the engine does, so floor=0 reproduces the
    engine's own selection rather than a lookalike.
    """
    k = names_for_floor(floor, n_hold)
    if k <= 0:
        return list(s.nlargest(n_hold).index)
    members = [p for p in s.index if cls[p] == pinned]
    k = min(k, len(members), n_hold)
    if k <= 0:
        return list(s.nlargest(n_hold).index)
    top_pin = list(s.loc[members].nlargest(k).index)
    rest = s.drop(index=top_pin, errors="ignore")
    others = list(rest.nlargest(n_hold - k).index)
    picks = top_pin + others
    # a short book can happen if the panel has fewer than n_hold eligible names on a bar;
    # the engine has the same guard (it only rebalances when len(s) >= n_hold), so this face
    # mirrors it by refusing the rebalance instead of holding a partial book.
    return picks if len(picks) == n_hold else []


def run_floor(close, openp, amt, score, cls, rebal, n_hold, cost, floor,
              start=A.START, class_list=A.CLASSES):
    """The engine's leg chain verbatim, with the selection replaced by `pick_with_floor`."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, contrib, turns, mixes = [], [], [], []

    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        cost_paid = 0.0
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = pick_with_floor(s, cls, n_hold, floor)
                if picks:
                    w = {p: 1.0 / n_hold for p in picks}
                    turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0))
                               for k in set(w) | set(held))
                    cost_paid = cost * turn
                    equity *= (1.0 - cost_paid)
                    turns.append(turn)
                    held = w
                    mixes.append({c: sum(wt for p, wt in w.items() if cls[p] == c)
                                  for c in class_list})
        r_cls = {c: 0.0 for c in class_list}
        r_tot = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                rp = wt * (b / a - 1.0)
                r_tot += rp
                r_cls[cls[p]] += rp
        equity *= (1.0 + r_tot)
        curve.append((nxt, equity))
        contrib.append((nxt, r_tot, r_cls, cost_paid))

    ser = pd.Series(dict(curve)).sort_index()
    return ser, (float(np.mean(turns)) if turns else 0.0), mixes


def mean_mix(mixes, class_list=A.CLASSES):
    if not mixes:
        return {}
    return {c: round(float(np.mean([m.get(c, 0.0) for m in mixes])), 6) for c in class_list}


def attribution(rows, floor_label):
    """Split the drawdown damage into a MIX part and a WIDTH part on the same grip.

    width_effect_pp = maxdd(widest, floor 0) - maxdd(narrowest, floor 0)   (negative = wider is
                      deeper) -- what r2555 measured, with the mix left alone.
    floor_effect_pp = maxdd(widest, floor_label) - maxdd(widest, floor 0)  (positive = the pin
                      buys drawdown back) -- the part a writer could have fixed by pinning.
    mix_share_pct   = floor_effect / |width_effect| * 100 -- how much of the widening damage is
                      explained by the sleeve being squeezed out. If this is small, the squeeze
                      is a symptom and pinning the sleeve cannot fix the book.
    """
    widest = max(r["width"] for r in rows)
    narrow = min(r["width"] for r in rows)
    w0 = next(r for r in rows if r["width"] == widest and r["floor"] == 0.0)
    n0 = next(r for r in rows if r["width"] == narrow and r["floor"] == 0.0)
    wf = next(r for r in rows if r["width"] == widest and r["floor"] == floor_label)
    width_effect = round((w0["maxdd"] - n0["maxdd"]) * 100.0, 4)
    floor_effect = round((wf["maxdd"] - w0["maxdd"]) * 100.0, 4)
    share = None
    if abs(width_effect) > 1e-9:
        share = round(100.0 * floor_effect / abs(width_effect), 3)
    return {
        "narrow_arm": n0["cell"],
        "widest_arm": w0["cell"],
        "floor_arm": wf["cell"],
        "width_effect_pp": width_effect,
        "floor_effect_pp": floor_effect,
        "mix_share_of_width_drawdown_pct": share,
    }


def verdict_for(rows, floor_label):
    """Frozen rule (see docstring). `rows` must be the floor=0 sweep and the pinned sweep.

    Reads the widest arm only: that is where r2555 measured the damage.
    """
    widest = max(r["width"] for r in rows)
    base = next(r for r in rows if r["width"] == widest and r["floor"] == 0.0)
    pin = next(r for r in rows if r["width"] == widest and r["floor"] == floor_label)
    dd_gain = round((pin["maxdd"] - base["maxdd"]) * 100.0, 4)
    cagr_loss = round((base["cagr"] - pin["cagr"]) * 100.0, 4)
    if dd_gain >= DD_GAIN_LINE_PP and cagr_loss <= CAGR_LOSS_LINE_PP:
        v = "FLOOR_RESTORES_DRAWDOWN_CHEAPLY"
    elif dd_gain >= DD_GAIN_LINE_PP:
        v = "FLOOR_RESTORES_DRAWDOWN_AT_A_PRICE"
    elif dd_gain < DD_NOISE_PP:
        v = "FLOOR_TOO_SMALL_TO_MATTER"
    else:
        v = "FLOOR_PARTIAL_BAND"
    return v, {"width": widest, "dd_gain_pp": dd_gain, "cagr_loss_pp": cagr_loss,
               "base": {"maxdd": base["maxdd"], "cagr": base["cagr"]},
               "pinned": {"floor": pin["floor"], "maxdd": pin["maxdd"], "cagr": pin["cagr"]}}


def run(bp=8, out_path=OUT_JSON):
    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    sub_close, sub_open, sub_amt = close[cols], openp[cols], amt[cols]
    sub_cls = cls[cols]
    score = E.build_score(sub_close, sub_amt, feats)
    cost = bp / 10000.0

    rows = []
    for n in WIDTHS:
        for fl in FLOORS:
            ser, turnover, mixes = run_floor(sub_close, sub_open, sub_amt, score, sub_cls,
                                             REBAL, n, cost, fl)
            m = A.stats2(ser, "N%d_F%.2f" % (n, fl))
            mm = mean_mix(mixes)
            rows.append({
                "width": n,
                "floor": fl,
                "names_pinned": names_for_floor(fl, n),
                "cell": "N%d_F%.2f" % (n, fl),
                "cagr": round(float(m["cagr"]), 6),
                "sharpe": round(float(m["sharpe"]), 6),
                "maxdd": round(float(m["maxdd"]), 6),
                "turnover": round(float(turnover), 4),
                "mean_class_weight": mm,
                "decisions": len(mixes),
            })
            print(json.dumps({k: rows[-1][k] for k in ("cell", "cagr", "sharpe", "maxdd")},
                             ensure_ascii=False), flush=True)

    # CONTROL: floor=0 must be the engine, bar for bar, not merely "close enough".
    n_ctrl = 20
    ser_ctrl, _, _, _ = A.run_with_attribution(sub_close, sub_open, sub_amt, score, sub_cls,
                                               rebal=REBAL, n_hold=n_ctrl, cost=cost)
    ser_mine, _, _ = run_floor(sub_close, sub_open, sub_amt, score, sub_cls, REBAL, n_ctrl,
                               cost, 0.0)
    joined = pd.concat([ser_ctrl.rename("engine"), ser_mine.rename("mine")], axis=1).dropna()
    max_abs = float((joined["engine"] - joined["mine"]).abs().max()) if len(joined) else None
    identical = (len(joined) == len(ser_ctrl) == len(ser_mine)
                 and max_abs is not None and max_abs <= 1e-12)
    engine_identity = {
        "cell": "N%d_F0.00" % n_ctrl,
        "bars_compared": int(len(joined)),
        "bars_engine": int(len(ser_ctrl)),
        "bars_mine": int(len(ser_mine)),
        "max_abs_diff": max_abs,
        "identical": bool(identical),
    }

    verdict_floor = 0.15
    verdict, detail = verdict_for(rows, verdict_floor)
    # the same comparison at the other pinned level, printed so a reader cannot read one
    # floor as an update of the other
    verdict2, detail2 = verdict_for(rows, 0.30)
    attrib = attribution(rows, verdict_floor)
    attrib_alt = attribution(rows, 0.30)
    out = {
        "kind": "etf_book_commodity_floor_attribution",
        "evidence_cutoff": str(ser_ctrl.index[-1].date()),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "script": "scripts/etf_book_commodity_floor_attribution.py",
        "engine": "etf_equity_alpha.run_with_attribution leg chain (selection replaced by a "
                  "class floor; floor=0 is proven identical bar-by-bar)",
        "caliber": {
            "universe": "equity + commodity + convertible (etf_walkforward_capacity.BOND_FREE)",
            "universe_symbols": len(cols),
            "rebal": REBAL,
            "cost_bp_per_side": bp,
            "no_vol_target": True,
            "floor_semantics": "names = ceil(floor * n_hold), equal weight, picked by the "
                               "same score; a weight floor on an equal-weight book is a "
                               "name-count floor",
            "relation_to_published_faces": [
                "results/etf_book_class_weight_by_width.json (r2555) -- same engine and "
                "universe; that face MEASURED the squeeze, this one tries to PIN it",
                "results/etf_capacity_frontier.json -- the width sweep those numbers come from",
                "results/etf_book_width_vol_tradeoff.json (r2552) -- the other packaging "
                "attempt (vol target) on the same width problem",
            ],
        },
        "widths": WIDTHS,
        "floors": FLOORS,
        "rows": rows,
        "engine_identity": engine_identity,
        "verdict_arm": {"floor": verdict_floor, "spread_being_answered_pp": R2555_SPREAD_PP},
        "attribution": attrib,
        "verdict": verdict,
        "verdict_detail": detail,
        "verdict_alt_floor": {"floor": 0.30, "verdict": verdict2, "detail": detail2,
                              "attribution": attrib_alt},
    }
    if not engine_identity["identical"]:
        out["verdict"] = "INPUT_DRIFT"
        out["honest"] = ["floor=0 does not reproduce the engine bar for bar; nothing below "
                         "the control line is published"]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("verdict", "verdict_detail", "attribution",
                                          "engine_identity")}, ensure_ascii=False, indent=1))
    print("saved", out_path)
    return out


def check(out_path=OUT_JSON):
    """Re-derive the verdict from the published rows; refuse if inputs or arithmetic moved."""
    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    stale = FIG.stale_reasons(doc, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    problems = []
    rows = doc.get("rows") or []
    want = [(n, f) for n in WIDTHS for f in FLOORS]
    got = [(r.get("width"), r.get("floor")) for r in rows]
    if got != want:
        problems.append("grid moved: %s" % got)
    if not doc.get("engine_identity", {}).get("identical"):
        problems.append("engine identity does not hold -- the face is not publishable")
    if doc.get("engine_identity", {}).get("bars_compared") != doc.get("engine_identity", {}).get("bars_engine"):
        problems.append("control compared a different number of bars than the engine produced")
    arm = (doc.get("verdict_arm") or {}).get("floor")
    if arm is None:
        problems.append("no verdict arm named")
    else:
        v, det = verdict_for(rows, arm)
        if v != doc.get("verdict"):
            problems.append("verdict re-derives to %s, published %s" % (v, doc.get("verdict")))
        if abs((det.get("dd_gain_pp") or 0) - ((doc.get("verdict_detail") or {}).get("dd_gain_pp") or 0)) > 1e-6:
            problems.append("dd_gain re-derives to %s, published %s"
                            % (det.get("dd_gain_pp"), (doc.get("verdict_detail") or {}).get("dd_gain_pp")))
        if abs((det.get("cagr_loss_pp") or 0) - ((doc.get("verdict_detail") or {}).get("cagr_loss_pp") or 0)) > 1e-6:
            problems.append("cagr_loss re-derives to %s, published %s"
                            % (det.get("cagr_loss_pp"), (doc.get("verdict_detail") or {}).get("cagr_loss_pp")))
    alt = doc.get("verdict_alt_floor") or {}
    if alt.get("floor") is not None:
        v2, _ = verdict_for(rows, alt["floor"])
        if v2 != alt.get("verdict"):
            problems.append("alt floor %s re-derives to %s, published %s"
                            % (alt.get("floor"), v2, alt.get("verdict")))
        a2 = attribution(rows, alt["floor"])
        if abs((a2.get("mix_share_of_width_drawdown_pct") or 0)
               - ((alt.get("attribution") or {}).get("mix_share_of_width_drawdown_pct") or 0)) > 1e-6:
            problems.append("alt attribution re-derives to %s, published %s"
                            % (a2.get("mix_share_of_width_drawdown_pct"),
                               (alt.get("attribution") or {}).get("mix_share_of_width_drawdown_pct")))
    if arm is not None:
        a1 = attribution(rows, arm)
        pub_a = doc.get("attribution") or {}
        if abs((a1.get("width_effect_pp") or 0) - (pub_a.get("width_effect_pp") or 0)) > 1e-6:
            problems.append("width_effect re-derives to %s, published %s"
                            % (a1.get("width_effect_pp"), pub_a.get("width_effect_pp")))
        if abs((a1.get("mix_share_of_width_drawdown_pct") or 0)
               - (pub_a.get("mix_share_of_width_drawdown_pct") or 0)) > 1e-6:
            problems.append("mix_share re-derives to %s, published %s"
                            % (a1.get("mix_share_of_width_drawdown_pct"),
                               pub_a.get("mix_share_of_width_drawdown_pct")))
    # A pinned cell must never hold FEWER names of the pinned class than its own floor asks.
    for r in rows:
        k = names_for_floor(r.get("floor", 0.0), r.get("width", 0))
        if k and (r.get("names_pinned") != k):
            problems.append("%s names_pinned %s != %d" % (r.get("cell"), r.get("names_pinned"), k))
            break
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "arm": arm}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        assert cond, msg
        legs += 1

    # L1 the name floor is ceil(floor*n) and never exceeds the book
    chk(names_for_floor(0.0, 35) == 0, "floor 0 -> 0 names")
    chk(names_for_floor(0.15, 35) == 6, "0.15*35 -> 6")
    chk(names_for_floor(0.15, 5) == 1, "0.15*5 -> 1")
    chk(names_for_floor(0.30, 35) == 11, "0.30*35 -> 11")
    chk(names_for_floor(1.0, 8) == 8, "floor 1.0 cannot ask for more than the book")
    chk(names_for_floor(2.0, 8) == 8, "floor >1 is clamped, not an error")

    cls = {"A": "commodity", "B": "commodity", "C": "commodity", "D": "equity",
           "E": "equity", "F": "equity", "G": "equity"}
    s = pd.Series({"A": 9.0, "B": 8.0, "C": 1.0, "D": 7.0, "E": 6.0, "F": 5.0, "G": 4.0})

    # L2 floor 0 is exactly the engine's own selection (nlargest)
    p0 = pick_with_floor(s, cls, 4, 0.0)
    chk(p0 == list(s.nlargest(4).index), "floor 0 -> nlargest, got %s" % p0)
    chk(p0 == ["A", "B", "D", "E"], "floor 0 picks %s" % p0)

    # L3 a 50% floor on 4 names forces 2 commodity names even though C scores last-but-one
    p1 = pick_with_floor(s, cls, 4, 0.5)
    chk(sum(1 for p in p1 if cls[p] == "commodity") == 2, "50%% floor holds 2 commodity: %s" % p1)
    chk(set(p for p in p1 if cls[p] == "commodity") == {"A", "B"},
        "the pinned slots are the BEST commodity names, got %s" % p1)
    chk(len(p1) == 4, "book size is unchanged by the floor")

    # L4 the floor never LOWERS the score of a name it was not forced to take:
    #    the non-pinned slots are still the best non-pinned names
    others = [p for p in p1 if cls[p] != "commodity"]
    chk(others == ["D", "E"], "non-pinned slots stay best-of-rest: %s" % others)

    # L5 a floor the panel cannot satisfy degrades to the plain selection instead of crashing
    cls2 = {"A": "commodity", "D": "equity", "E": "equity", "F": "equity"}
    s2 = s.loc[["A", "D", "E", "F"]]
    p2 = pick_with_floor(s2, cls2, 3, 0.9)
    chk(len(p2) == 3 and p2[0] == "A", "unsatisfiable floor still books 3: %s" % p2)

    # L6 a short cross-section refuses the rebalance (engine parity) rather than holding a stub
    s3 = s.loc[["A", "D"]]
    chk(pick_with_floor(s3, cls, 4, 0.5) == [], "short cross-section -> no rebalance")

    # L7 verdict lines: the four arms are reachable and land on the right word
    def rows_for(base_dd, pin_dd, base_cagr, pin_cagr):
        return [
            {"width": 35, "floor": 0.0, "maxdd": base_dd, "cagr": base_cagr},
            {"width": 35, "floor": 0.15, "maxdd": pin_dd, "cagr": pin_cagr},
        ]

    v, d = verdict_for(rows_for(-0.2593, -0.1593, 0.1316, 0.1216), 0.15)
    chk(v == "FLOOR_RESTORES_DRAWDOWN_CHEAPLY" and abs(d["dd_gain_pp"] - 10.0) < 1e-6,
        "cheap restore -> %s %s" % (v, d))
    v, _ = verdict_for(rows_for(-0.2593, -0.1593, 0.1316, 0.1016), 0.15)
    chk(v == "FLOOR_RESTORES_DRAWDOWN_AT_A_PRICE", "costly restore -> %s" % v)
    v, _ = verdict_for(rows_for(-0.2593, -0.2493, 0.1316, 0.1316), 0.15)
    chk(v == "FLOOR_TOO_SMALL_TO_MATTER", "1pp is noise -> %s" % v)
    v, _ = verdict_for(rows_for(-0.2593, -0.2093, 0.1316, 0.1316), 0.15)
    chk(v == "FLOOR_PARTIAL_BAND", "5pp -> %s" % v)

    # L8 the frozen lines are the ones the docstring names
    chk((DD_GAIN_LINE_PP, CAGR_LOSS_LINE_PP, DD_NOISE_PP) == (8.0, 2.0, 3.0), "frozen lines")

    # L9 mean_mix keeps a class absent from a decision at zero instead of dropping it
    mm = mean_mix([{**{c: 0.0 for c in A.CLASSES}, "equity": 1.0}])
    chk(set(mm) == set(A.CLASSES) and mm["commodity"] == 0.0, "mean mix keys %s" % sorted(mm))

    # L10 attribution splits the damage and the split is arithmetic, not narration:
    # narrow -15.71%, wide -25.93% (= -10.22pp width), pin at the wide arm +0.31pp
    grid = [
        {"width": 5, "floor": 0.0, "maxdd": -0.1571, "cell": "N5_F0.00"},
        {"width": 35, "floor": 0.0, "maxdd": -0.2593, "cell": "N35_F0.00"},
        {"width": 35, "floor": 0.15, "maxdd": -0.2562, "cell": "N35_F0.15"},
    ]
    at = attribution(grid, 0.15)
    chk(abs(at["width_effect_pp"] + 10.22) < 1e-6, "width effect %s" % at["width_effect_pp"])
    chk(abs(at["floor_effect_pp"] - 0.31) < 1e-6, "floor effect %s" % at["floor_effect_pp"])
    chk(abs(at["mix_share_of_width_drawdown_pct"] - 3.033) < 0.01,
        "mix share %s" % at["mix_share_of_width_drawdown_pct"])
    # L10b a degenerate grid (no width spread) must not divide by zero or invent a share
    flat = [{"width": 5, "floor": 0.0, "maxdd": -0.10, "cell": "N5_F0.00"},
            {"width": 35, "floor": 0.0, "maxdd": -0.10, "cell": "N35_F0.00"}]
    at2 = attribution(flat, 0.0)
    chk(at2["mix_share_of_width_drawdown_pct"] is None, "zero width effect -> no share")
    # L8 the face gate (r2856): the two rulers r2855 put on the width face -- bar + pin.
    pb = "2026-12-11"
    cur = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(cur, INPUTS, script=__file__, panel=pb) == [],
        "a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(cur, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(cur, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "a face without a pin map says NO_INPUT_FINGERPRINT")
    _moved = dict(cur, inputs_digest=dict(cur[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16}))
    chk(any("moved" in x for x in FIG.stale_reasons(
        _moved, INPUTS, script=__file__, panel=pb)),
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
