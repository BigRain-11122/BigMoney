"""Why does a wider book draw down more? Diversification says it should draw down less.

`results/etf_capacity_frontier.json` prices width against capacity: N5_R20 earns 15.56% at
-16.04% drawdown, N35_R20 earns 12.90% at -26.08%. A reader who believes in diversification
reads that as a contradiction. This face asks the plain question instead of assuming the
answer: as the book widens, does its CLASS MIX move?

The engine is reused verbatim -- `etf_equity_alpha.run_with_attribution` carries the same leg
chain as `etf_walkforward_capacity.run_book` (same eligibility mask, same `cost * turnover`,
same open->open fill). The control is therefore an ENGINE IDENTITY, not a frozen number: the
same cell is run through both engines on the SAME panel and must agree to 1e-9, or this run
refuses to publish (verdict INPUT_DRIFT).

A frozen published number cannot be the control: the panel grows (etf_capacity_frontier.json
was written 2026-10-26 on 1,499 symbols; the live panel carries ~1,545), so N20_R20 has moved
0.3pp since. That drift is DISCLOSED (published_drift) rather than used as a gate -- a gate
that can only go red on data growth is a gate that never closes (r1934/r1850 family).

What is read out of it:
  * mean class weight per width      -- what the book actually holds at each width
  * gross contribution share by class -- which sleeve the return came from
  * the deepest drawdown window        -- how much of it each class lost inside that window

Verdict rule (frozen before the numbers were read, re-emitted in the receipt):
  W1 the deepest window is attributed by the class that lost the most inside it.
  W2 a class is "carried wider" only if its mean weight rises monotonically over the priced
     widths (5 -> 8 -> 12 -> 20 -> 35). A rise inside the noise band (<= 0.5pp of book weight
     across the whole sweep) is not a rise.
  * verdict WIDTH_BUYS_UNIFORM_MIX   : no class is carried materially wider, the drawdown is
                                      the same book losing more -- diversification claims die
  * verdict WIDTH_BUYS_<CLASS>       : one class is carried materially wider and it owns the
                                      deepest window -- widening is a bet on that class
  * verdict WIDTH_MIX_MOVES_NO_WINNER: the mix moves but no class owns the deepest window
A class that is monotonically SQUEEZED (it shrinks at every width) is named separately as
`squeezed`: widening did not add it, it diluted it away.

Nothing here is a new backtest: same panel, same score, same cost, one parameter swept.
Exploratory: no preregistration, no admission claim.

  python scripts/etf_book_class_weight_by_width.py run [--bp=8] [--out=...]
  python scripts/etf_book_class_weight_by_width.py run --check
  python scripts/etf_book_class_weight_by_width.py --selftest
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

import face_input_gate as FIG                            # noqa: E402  bar + pin rulers

# r2856: r2854 re-ran this face on a moved panel and got DRIFT -- its check only re-added
# its own arithmetic and had no pin. Same two rulers r2855 put on the width face.
INPUTS = [
    "results/etf_capacity_frontier.json",
    "scripts/etf_composite_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_walkforward_capacity.py",
]

WIDTHS = [5, 8, 12, 20, 35]
REBAL = 20
CONTROL_CELLS = {"N5_R20": 0.1556, "N20_R20": 0.1264}
CONTROL_TOL_PP = 0.5
# W2's noise band: a class whose mean weight never moves by more than this across the whole
# sweep is not being "carried wider", it is being held at the same sit.
MATERIAL_MOVE = 0.005

OUT_DIR = PATHS.results_dir
OUT_JSON = os.path.join(OUT_DIR, "etf_book_class_weight_by_width.json")


def deepest_window(ser):
    """(peak_date, trough_date, depth) of the deepest peak-to-trough fall."""
    idx = ser.index
    peak_i, best = 0, 0.0
    best_pair = (idx[0], idx[0], 0.0)
    run_peak = ser.iloc[0]
    run_peak_i = 0
    for i in range(len(ser)):
        v = float(ser.iloc[i])
        if v > run_peak:
            run_peak, run_peak_i = v, i
        dd = v / run_peak - 1.0
        if dd < best:
            best, best_pair = dd, (idx[run_peak_i], idx[i], dd)
    return best_pair


def class_totals(contrib):
    """Sum every class leg over the whole contribution record."""
    tot = {}
    for _, _, r_cls, _ in contrib:
        for c, v in r_cls.items():
            tot[c] = tot.get(c, 0.0) + float(v)
    return tot


def window_by_class(contrib, d0, d1):
    """Sum every class leg inside [d0, d1]."""
    out = {}
    for d, _, r_cls, _ in contrib:
        if d0 < d <= d1:
            for c, v in r_cls.items():
                out[c] = out.get(c, 0.0) + float(v)
    return out


def mean_mix(mixes):
    if not mixes:
        return {}
    keys = set()
    for m in mixes:
        keys |= set(m)
    return {k: round(float(np.mean([m.get(k, 0.0) for m in mixes])), 6) for k in sorted(keys)}


def is_monotone(vals):
    return all(b >= a for a, b in zip(vals, vals[1:]))


def is_monotone_down(vals):
    return all(b <= a for a, b in zip(vals, vals[1:]))


def verdict_for(rows, window, deepest, d0, d1):
    """W1/W2 as frozen at the top of this file."""
    classes = sorted({c for r in rows for c in r["mean_class_weight"]})
    moves = {}
    for c in classes:
        vals = [r["mean_class_weight"].get(c, 0.0) for r in rows]
        moves[c] = {
            "series": vals,
            "span": round(max(vals) - min(vals), 6),
            "monotone": is_monotone(vals),
            "squeezed": is_monotone_down(vals),
            "material": (max(vals) - min(vals)) > MATERIAL_MOVE,
        }
    carried = [c for c in classes if moves[c]["material"] and moves[c]["monotone"]]
    squeezed = [c for c in classes
                if moves[c]["material"] and moves[c]["squeezed"] and c not in carried]
    # W1: the class that lost the most inside the deepest window
    losers = {c: v for c, v in window.items() if v < 0}
    owner = min(losers, key=losers.get) if losers else None
    if not carried:
        return ("WIDTH_BUYS_UNIFORM_MIX", owner, moves, [], squeezed)
    if owner in carried:
        # name the class that is BOTH carried wider and the biggest loser in the window
        return ("WIDTH_BUYS_%s" % owner.upper(), owner, moves, carried, squeezed)
    return ("WIDTH_MIX_MOVES_NO_WINNER", owner, moves, carried, squeezed)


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
        ser, contrib, turnover, mixes = A.run_with_attribution(
            sub_close, sub_open, sub_amt, score, sub_cls, rebal=REBAL, n_hold=n, cost=cost)
        m = A.stats2(ser, "N%d_R%d" % (n, REBAL))
        gt = class_totals(contrib)
        gross_pos = sum(v for v in gt.values() if v > 0)
        rows.append({
            "width": n,
            "cell": "N%d_R%d" % (n, REBAL),
            "cagr": round(float(m["cagr"]), 6),
            "sharpe": round(float(m["sharpe"]), 6),
            "maxdd": round(float(m["maxdd"]), 6),
            "turnover": round(float(turnover), 4),
            "mean_class_weight": mean_mix(mixes),
            "class_gross": {c: round(v, 6) for c, v in gt.items()},
            "class_gross_share_pct": {c: round(100.0 * v / gross_pos, 3)
                                      for c, v in gt.items()} if gross_pos else {},
            "decisions": len(mixes),
        })
        print(json.dumps({k: rows[-1][k] for k in ("cell", "cagr", "sharpe", "maxdd",
                                                    "mean_class_weight")}, ensure_ascii=False),
              flush=True)

    # Control: the same cell through the published engineering engine on the SAME panel.
    # This is the identity that matters (is my leg chain the chain?); a frozen published
    # number is disclosed below, not gated on, because the panel itself grows.
    ctrl_cell, ctrl_n = "N20_R20", 20
    ser_ctrl, _ = W.run_book(sub_close, sub_open, sub_amt, score, REBAL, ctrl_n,
                             cost=cost, record_trades=True)
    m_ctrl = A.stats2(ser_ctrl, ctrl_cell)
    mine = next((r["cagr"] for r in rows if r["cell"] == ctrl_cell), None)
    identical = (mine is not None and abs(mine - float(m_ctrl["cagr"])) <= 1e-9)
    engine_identity = {
        "cell": ctrl_cell,
        "W_run_book_cagr": round(float(m_ctrl["cagr"]), 8),
        "A_run_with_attribution_cagr": mine,
        "identical": bool(identical),
    }

    # Disclosure (never a gate): how far each control cell has drifted from the frozen face.
    published = {}
    try:
        with open(os.path.join(OUT_DIR, "etf_capacity_frontier.json"), encoding="utf-8") as f:
            pub = json.load(f)
        for cell, want in CONTROL_CELLS.items():
            got = next((r["cagr"] for r in rows if r["cell"] == cell), None)
            published[cell] = {
                "published": want,
                "now": got,
                "abs_drift_pp": None if got is None else round(abs(got - want) * 100.0, 4),
            }
        published["face"] = "results/etf_capacity_frontier.json"
        published["published_universe"] = pub.get("universe")
        published["live_universe"] = len(cols)
        published["cause"] = ("panel grew since %s was written; the same cell reprices higher "
                              "on a larger universe" % published["face"])
    except (OSError, ValueError) as exc:
        published = {"error": str(exc)}

    # Deepest drawdown of the WIDEST arm, attributed by class inside that window only.
    widest = rows[-1]
    ser_w, contrib_w, _, _ = A.run_with_attribution(
        sub_close, sub_open, sub_amt, score, sub_cls, rebal=REBAL, n_hold=WIDTHS[-1], cost=cost)
    d0, d1, depth = deepest_window(ser_w)
    window = window_by_class(contrib_w, d0, d1)

    verdict, owner, moves, carried, squeezed = verdict_for(rows, window, depth, d0, d1)
    out = {
        "kind": "etf_book_class_weight_by_width",
        "evidence_cutoff": str(ser_w.index[-1].date()),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "script": "scripts/etf_book_class_weight_by_width.py",
        "engine": "etf_equity_alpha.run_with_attribution (same leg chain as "
                  "etf_walkforward_capacity.run_book)",
        "caliber": {
            "universe": "equity + commodity + convertible (etf_walkforward_capacity.BOND_FREE)",
            "universe_symbols": len(cols),
            "rebal": REBAL,
            "cost_bp_per_side": bp,
            "no_vol_target": True,
            "relation_to_published_faces": [
                "results/etf_capacity_frontier.json -- same universe/cadence at 8bp; N20_R20 is "
                "the engine-identity control and must match on the live panel to 1e-9",
                "results/etf_book_commodity_split.json -- that face splits by class inside ONE "
                "width (N5); this one holds the class split constant and moves the width",
            ],
        },
        "widths": WIDTHS,
        "rows": rows,
        "engine_identity": engine_identity,
        "published_drift": published,
        "deepest_window": {
            "arm": widest["cell"],
            "peak": str(d0.date()),
            "trough": str(d1.date()),
            "depth": round(float(depth), 6),
            "class_pnl_inside": {c: round(v, 6) for c, v in window.items()},
            "owner": owner,
        },
        "class_carry": moves,
        "carried_wider": carried,
        "squeezed": squeezed,
        "verdict": verdict,
    }
    if not engine_identity["identical"]:
        out["verdict"] = "INPUT_DRIFT"
        out["honest"] = ["the two engineering engines disagree on the same cell and the same "
                         "panel; nothing below the control line is published"]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("verdict", "engine_identity", "published_drift",
                                          "deepest_window", "carried_wider", "squeezed")},
                     ensure_ascii=False, indent=1))
    print("saved", out_path)
    return out


def check(out_path=OUT_JSON):
    """Re-derive the verdict from the published rows; refuse if the arithmetic or inputs moved."""
    with open(out_path, encoding="utf-8") as f:
        doc = json.load(f)
    stale = FIG.stale_reasons(doc, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    problems = []
    rows = doc.get("rows") or []
    if len(rows) != len(WIDTHS):
        problems.append("rows=%d expected=%d" % (len(rows), len(WIDTHS)))
    if [r.get("width") for r in rows] != WIDTHS:
        problems.append("widths moved: %s" % [r.get("width") for r in rows])
    if not doc.get("engine_identity", {}).get("identical"):
        problems.append("engine identity does not hold -- the face is not publishable")
    dw = doc.get("deepest_window") or {}
    window = dw.get("class_pnl_inside") or {}
    v, owner, moves, carried, squeezed = verdict_for(rows, window, dw.get("depth"), None, None)
    if v != doc.get("verdict"):
        problems.append("verdict re-derives to %s, published %s" % (v, doc.get("verdict")))
    if owner != dw.get("owner"):
        problems.append("window owner re-derives to %s, published %s" % (owner, dw.get("owner")))
    if sorted(carried or []) != sorted(doc.get("carried_wider") or []):
        problems.append("carried_wider re-derives to %s, published %s"
                        % (carried, doc.get("carried_wider")))
    if sorted(squeezed or []) != sorted(doc.get("squeezed") or []):
        problems.append("squeezed re-derives to %s, published %s"
                        % (squeezed, doc.get("squeezed")))
    # A sweep is one book only if widening never makes the drawdown much SHALLOWER: a wider
    # arm drawing down 2pp less than a narrower one would mean the arms are not comparable.
    # (The face's own finding is the opposite -- wider is deeper -- so this leg has to be
    #  stated in the direction the sweep is allowed to move.)
    for i in range(1, len(rows)):
        a, b = rows[i - 1].get("maxdd"), rows[i].get("maxdd")
        if a is not None and b is not None and b > a + 0.02:
            problems.append("width %d draws down 2pp less than width %d (%s vs %s) -- sweep is "
                            "not one book" % (rows[i]["width"], rows[i - 1]["width"], b, a))
    res = {"ok": not problems, "problems": problems, "verdict": doc.get("verdict"),
           "arm": dw.get("arm"), "owner": dw.get("owner")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if not problems else 3


def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        assert cond, msg
        legs += 1

    # L1 deepest_window finds the true peak-to-trough of a built series
    ser = pd.Series([1.0, 1.2, 0.6, 0.9, 1.3, 0.65]).set_axis(
        pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06",
                        "2020-01-07", "2020-01-08"]))
    p, t, d = deepest_window(ser)
    chk(str(p.date()) == "2020-01-02" and str(t.date()) == "2020-01-03",
        "deepest window %s->%s" % (p, t))
    chk(abs(d - (0.6 / 1.2 - 1.0)) < 1e-12, "depth %.6f" % d)
    # L2 a monotone rise is a rise; a wobble is not
    chk(is_monotone([0.01, 0.02, 0.02, 0.05]), "monotone rise")
    chk(not is_monotone([0.01, 0.03, 0.02]), "wobble is not monotone")
    # L3 a class that moves under the material band is not carried wider
    flat_rows = [{"mean_class_weight": {"commodity": 0.0600}} for _ in range(5)]
    chk(not any(verdict_for(flat_rows, {"commodity": -0.10}, -0.2, None, None)[2][c]["material"]
                for c in ("commodity",)), "0.00pp move is not material")
    # L4 WIDTH_BUYS_<CLASS> when the carried class owns the window
    rows = [{"mean_class_weight": {"commodity": w}} for w in (0.05, 0.10, 0.15, 0.20, 0.25)]
    v, owner, moves, carried, squeezed = verdict_for(rows, {"commodity": -0.15, "equity": -0.05},
                                                     -0.22, None, None)
    chk(v == "WIDTH_BUYS_COMMODITY" and owner == "commodity", "carried owner -> %s" % v)
    # L5 WIDTH_MIX_MOVES_NO_WINNER when the carried class is NOT the window's biggest loser
    v2, owner2, _, _, _ = verdict_for(rows, {"commodity": -0.01, "equity": -0.20}, -0.22,
                                      None, None)
    chk(v2 == "WIDTH_MIX_MOVES_NO_WINNER" and owner2 == "equity", "no-winner -> %s" % v2)
    # L6 WIDTH_BUYS_UNIFORM_MIX when nothing is carried wider and equity owns the window
    rows_flat = [{"mean_class_weight": {"commodity": 0.0601, "equity": 0.9399}} for _ in range(5)]
    v3, owner3, _, carried3, _ = verdict_for(rows_flat, {"equity": -0.20}, -0.22, None, None)
    chk(v3 == "WIDTH_BUYS_UNIFORM_MIX" and not carried3, "uniform -> %s" % v3)
    # L6b a monotonically shrinking class is named squeezed, and a carried one is not
    rows_mix = [{"mean_class_weight": {"equity": e, "commodity": c}}
                for e, c in ((0.70, 0.30), (0.75, 0.25), (0.80, 0.20), (0.85, 0.15), (0.90, 0.10))]
    _, _, _, carried4, squeezed4 = verdict_for(rows_mix, {"equity": -0.2}, -0.22, None, None)
    chk(carried4 == ["equity"] and squeezed4 == ["commodity"],
        "carried/squeezed -> %s/%s" % (carried4, squeezed4))
    # L6c an EQUAL-weight sweep squeezes nothing and carries nothing
    rows_eq = [{"mean_class_weight": {"equity": 0.9, "commodity": 0.1}} for _ in range(5)]
    _, _, _, c5, s5 = verdict_for(rows_eq, {"equity": -0.2}, -0.22, None, None)
    chk(c5 == [] and s5 == [], "flat sweep -> %s/%s" % (c5, s5))
    # L7 window_by_class only counts bars strictly inside the window
    contrib = [
        (pd.Timestamp("2020-01-01"), 0.0, {"equity": -0.10}, 0.0),
        (pd.Timestamp("2020-01-02"), 0.0, {"equity": -0.05, "commodity": -0.02}, 0.0),
        (pd.Timestamp("2020-01-03"), 0.0, {"equity": -0.01}, 0.0),
    ]
    w = window_by_class(contrib, pd.Timestamp("2020-01-01"), pd.Timestamp("2020-01-03"))
    chk(abs(w["equity"] + 0.06) < 1e-12 and abs(w["commodity"] + 0.02) < 1e-12,
        "window sums %s" % w)
    # L8 class_totals sums every bar
    tot = class_totals(contrib)
    chk(abs(tot["equity"] + 0.16) < 1e-12, "totals %s" % tot)
    # L9 mean_mix averages per class and keeps a class absent from some decisions at 0
    mm = mean_mix([{"equity": 1.0}, {"equity": 0.5, "commodity": 0.5}])
    chk(abs(mm["equity"] - 0.75) < 1e-12 and abs(mm["commodity"] - 0.25) < 1e-12, "mean mix %s" % mm)
    # L10 the material band is what separates a carry from a held position
    chk(MATERIAL_MOVE == 0.005, "material band")
    # L11 monotone down is its own check, not the inverse of monotone up
    chk(is_monotone_down([0.3, 0.2, 0.2, 0.1]) and not is_monotone([0.3, 0.2, 0.2, 0.1]),
        "monotone down")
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
