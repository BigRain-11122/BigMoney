"""Does the vol target buy back the drawdown that width costs?

r2551 measured the floor crossing: at 35 names the book carries 20,808,745 CNY
(104.0% of the 20,000,000 floor) for 12.90% cagr and -26.08% maxdd, while the narrow
20-name book that is 69% of the floor runs 12.68% and -22.37%. The gap between those two
books is 3.71pp of drawdown -- wide enough to matter to whoever funds the account.

The production candidate on the CEO page (`nobond_vt08`) is the same book wrapped in an
8% vol target. So the obvious next question is whether that wrapper absorbs the width
cost. It is not answerable by reading the two faces side by side: the width face runs
`etf_walkforward_capacity.run_book` and every vol-target number is produced by
`etf_robust_pf.open_to_open_equity`. Two engines, two rulers.

So all four arms here are priced on ONE engine (the only one that supports vol_target),
and the cross-face readings are printed as a reproduction gate only:

    N20_R20 raw   -- narrow control, the book the floor face says is too small
    N35_R20 raw   -- the floor-crossing book, unpriced drawdown
    N35_R20 vt08  -- the same wide book with the production wrapper
    N20_R20 vt08  -- the narrow book with the same wrapper (so the comparison is fair)

Reading rule frozen before the run: the wrapper "buys back the width cost" only if the
wide+vt book's drawdown is no worse than the NARROW RAW book's (-22.37% in the wide
face's caliber) AND its cagr is no lower than that narrow raw book's. Anything softer is
a cost reduction, not a cure, and is named as such.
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
import etf_robust_pf as R
import etf_walkforward_capacity as W

# (label, names, rebalance, vol target)
ARMS = (
    ("N20_R20_raw", 20, 20, None),
    ("N35_R20_raw", 35, 20, None),
    ("N35_R20_vt08", 35, 20, 0.08),
    ("N20_R20_vt08", 20, 20, 0.08),
)
# what the wide face published, used as a reproduction gate, never as an arm
WIDE_FACE = {"N20_R20": {"cagr": 0.1268, "maxdd": -0.2237},
             "N35_R20": {"cagr": 0.1290, "maxdd": -0.2608}}
REPRO_TOL = 0.25          # 25% relative on a ratio of two small numbers is still "same book"
NARROW_RAW_DD = -0.2237   # the drawdown the wrapper would have to buy back


def verdict(runs):
    """Frozen reading rule: a cure must match the narrow raw book on BOTH risk and return."""
    by = {r["label"]: r for r in runs}
    wide_vt = by.get("N35_R20_vt08")
    wide_raw = by.get("N35_R20_raw")
    narrow_raw = by.get("N20_R20_raw")
    if not (wide_vt and wide_raw and narrow_raw):
        return {"verdict": "ARMS_MISSING"}
    dd_ok = wide_vt["maxdd"] >= NARROW_RAW_DD
    ret_ok = wide_vt["cagr"] >= narrow_raw["cagr"]
    gave_up = round((wide_raw["cagr"] - wide_vt["cagr"]) * 100.0, 4)
    body = {
        "drawdown_bought_back": bool(dd_ok),
        "return_kept": bool(ret_ok),
        "width_dd_cost_pp": round((wide_raw["maxdd"] - narrow_raw["maxdd"]) * 100.0, 4),
        "remaining_dd_pp": round((wide_vt["maxdd"] - NARROW_RAW_DD) * 100.0, 4),
        "cagr_given_up_pp": gave_up,
        "turnover_raw": wide_raw.get("turnover"),
        "turnover_vt": wide_vt.get("turnover"),
    }
    if dd_ok and ret_ok:
        body["verdict"] = "VOL_TARGET_BUYS_BACK_THE_WIDTH_COST"
    elif dd_ok:
        body["verdict"] = "VOL_TARGET_FIXES_RISK_BUT_COSTS_RETURN"
    else:
        body["verdict"] = "VOL_TARGET_DOES_NOT_REACH_THE_NARROW_DRAWDOWN"
    return body


def selftest():
    legs = 0
    base = [
        {"label": "N20_R20_raw", "cagr": 0.1268, "maxdd": -0.2237, "turnover": 1.13},
        {"label": "N35_R20_raw", "cagr": 0.1290, "maxdd": -0.2608, "turnover": 0.93},
    ]
    # L1 a wrapper that lands exactly on the narrow drawdown with equal return is a cure
    v = verdict(base + [{"label": "N35_R20_vt08", "cagr": 0.1300, "maxdd": -0.2200,
                         "turnover": 0.70}])
    assert v["verdict"] == "VOL_TARGET_BUYS_BACK_THE_WIDTH_COST", v
    legs += 1
    # L2 drawdown bought back but return surrendered is NOT a cure
    v = verdict(base + [{"label": "N35_R20_vt08", "cagr": 0.1100, "maxdd": -0.2200,
                         "turnover": 0.70}])
    assert v["verdict"] == "VOL_TARGET_FIXES_RISK_BUT_COSTS_RETURN", v
    assert v["cagr_given_up_pp"] == round((0.1290 - 0.1100) * 100, 4), v
    legs += 1
    # L3 a shallow improvement that still sits below the narrow drawdown is not a cure
    v = verdict(base + [{"label": "N35_R20_vt08", "cagr": 0.1300, "maxdd": -0.2400,
                         "turnover": 0.70}])
    assert v["verdict"] == "VOL_TARGET_DOES_NOT_REACH_THE_NARROW_DRAWDOWN", v
    assert v["remaining_dd_pp"] == round((-0.2400 + 0.2237) * 100, 4), v
    legs += 1
    # L4 missing arm is named, not crashed
    assert verdict(base)["verdict"] == "ARMS_MISSING"
    legs += 1
    # L5 the width cost printed is wide-raw minus narrow-raw, sign included
    v = verdict(base + [{"label": "N35_R20_vt08", "cagr": 0.1300, "maxdd": -0.2400,
                         "turnover": 0.70}])
    assert v["width_dd_cost_pp"] == round((-0.2608 + 0.2237) * 100, 4), v
    legs += 1
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    print("universe %d flips %d" % (len(cols), n_flip), flush=True)

    runs = []
    for label, n, r, vt in ARMS:
        diag = [] if vt else None
        ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], score, r, n,
                                          W.COST, vol_target=vt, diag=diag)
        m = A.stats2(ser, label)
        row = {"label": label, "names": n, "rebalance": r, "vol_target": vt,
               "cagr": m.get("cagr"), "sharpe": m.get("sharpe"),
               "maxdd": m.get("maxdd"), "turnover": round(float(turn), 2),
               "bars": int(len(ser))}
        if diag:
            sc = pd.Series([x["scale"] for x in diag if x.get("scale") is not None])
            row["scale"] = {
                "decisions": int(len(sc)),
                "mean": round(float(sc.mean()), 4),
                "median": round(float(sc.median()), 4),
                "min": round(float(sc.min()), 4),
                "share_below_075": round(float((sc < 0.75).mean()), 4),
                "deployed_capital_share": round(float(sc.mean()), 4),
            }
        runs.append(row)
        print(json.dumps(row), flush=True)

    # reproduction gate: the same book through the other entry point. If vol_target=None is
    # bit-identical (it is documented to be), the two faces may be read together -- and that
    # is a fact about this run, not an assumption, so it is derived from the drift.
    gate = {}
    for lab, key in (("N20_R20_raw", "N20_R20"), ("N35_R20_raw", "N35_R20")):
        mine = next(r for r in runs if r["label"] == lab)
        ref = WIDE_FACE[key]
        gate[key] = {
            "this_engine_cagr": mine["cagr"], "wide_face_cagr": ref["cagr"],
            "cagr_rel_drift": round(abs(mine["cagr"] - ref["cagr"]) / max(abs(ref["cagr"]), 1e-9), 6),
            "this_engine_maxdd": mine["maxdd"], "wide_face_maxdd": ref["maxdd"],
            "dd_abs_drift_pp": round(abs(mine["maxdd"] - ref["maxdd"]) * 100.0, 4),
        }
    bitwise = all(gate[k]["cagr_rel_drift"] <= 1e-6 and gate[k]["dd_abs_drift_pp"] <= 1e-4
                  for k in ("N20_R20", "N35_R20"))
    gate["rulers_agree_bitwise"] = bool(bitwise)
    gate["note"] = ("width face entry = etf_walkforward_capacity.run_book; this face = "
                    "etf_robust_pf.open_to_open_equity. With vol_target=None the two must be "
                    "bit-identical; the residual drift above is the measurement of that claim, "
                    "and the two books may only be read side by side when it is zero.")

    body = verdict(runs)
    out = {
        "evidence_cutoff": str(close.index[-1].date()),
        "runs": runs,
        "arms": [a[0] for a in ARMS],
        "reading_rule": ("a cure must reach the narrow RAW book's drawdown (-22.37%) AND keep "
                         "its return; softer outcomes are named as cost reduction"),
        "narrow_raw_dd_line": NARROW_RAW_DD,
        "reproduction_gate": gate,
        "universe": len(cols),
        "flips_repaired": n_flip,
        "limits": [
            "no capacity column here: the width face's capacity needs per-trade deltas that "
            "this engine does not record, so the floor share under vol_target is NOT measured",
            "same survivorship caveat as the parent faces (ETF universe is today's listings)",
        ],
    }
    out.update(body)
    p = os.path.join(E.PATHS.results_dir, "etf_book_width_vol_tradeoff.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", p, "| verdict", out["verdict"])
    return 0


def check():
    p = os.path.join(E.PATHS.results_dir, "etf_book_width_vol_tradeoff.json")
    if not os.path.exists(p):
        print("check FAIL: no face at", p)
        return 1
    with open(p, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    runs = face.get("runs") or []
    by = {r.get("label"): r for r in runs}
    for lab, n, r, vt in ARMS:
        if lab not in by:
            probs.append("arm %s missing from the face" % lab)
    if not probs:
        want = verdict(runs)
        for k, v in want.items():
            if k == "verdict":
                continue
            if face.get(k) != v:
                probs.append("%s disagrees with the re-derivation (%r vs %r)"
                             % (k, face.get(k), v))
        if face.get("verdict") != want.get("verdict"):
            probs.append("verdict does not follow the frozen reading rule")
    gate = face.get("reproduction_gate") or {}
    if gate.get("rulers_agree_bitwise") is not True:
        probs.append("reproduction gate: the two entry points are not bit-identical, so the "
                     "cross-face reading is not licensed")
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 1
    print("check OK verdict=%s arms=%d cutoff=%s"
          % (face.get("verdict"), len(runs), face.get("evidence_cutoff")))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(selftest())
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        sys.exit(check())
    sys.exit(main())
