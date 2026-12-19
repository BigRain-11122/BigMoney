"""The production candidate's own fills, priced on the same rulers (r2644).

r2643 put two ADV rulers side by side on the walkforward 5-name book and left one
thing open in its own verdict: the delivered basket is not that book. The production
card (`results/etf_nobond_vt.json`) says the candidate is `nobond_vt08` -- bond-free
universe, 5 names, 20-bar rebalance, an 8% vol target on top. That overlay de-levers:
the book spends most of its life at a fraction of full size, so the same 20,000,000
CNY asks a smaller share of ADV than the walkforward book asks.

So the question "how many percent of ADV is the floor" has a different answer for the
book we would actually trade, and nobody had measured it. This face does:

    same rulers, same fill rule, same 20,000,000 floor
    book = nobond_vt08 (the production candidate), fills read off its own diag

Nothing is re-implemented: the fills come from `etf_robust_pf.open_to_open_equity`'s
own `diag` (one row per rebalance: selected names + the vol-target scale in force),
and the ruler arithmetic is imported from `etf_book_capacity_ruler_matrix` so the two
faces cannot drift apart.

Readings:
  * capacity at 1% participation under each ruler and quantile;
  * what the 20,000,000 floor costs in participation terms;
  * the ratio to the walkforward book -- printed as a SCALE effect (the vol target's
    average size), not as a different book, with the mean/median scale beside it.

Exploratory: no prereg, no gate, no ledger booking. It prices an existing book.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
from scripts import etf_book_capacity_ruler_matrix as M

import face_input_gate as FIG                            # noqa: E402  bar + pin rulers

# r2856: r2854 re-ran this face on a moved panel and got DRIFT -- its check only re-added
# its own arithmetic and had no pin. Same two rulers r2855 put on the width face.
INPUTS = [
    "results/etf_book_capacity_ruler_matrix.json",
    "results/etf_nobond_vt.json",
    "scripts/etf_composite_pf.py",
    "scripts/etf_robust_pf.py",
    "scripts/etf_equity_alpha.py",
    "scripts/etf_book_capacity_ruler_matrix.py",
]

VOL_TARGET = 0.08
N_HOLD = 5
REBAL = 20
COST = 0.0010
WANT_CLASSES = ("equity", "commodity", "convertible")
FLOOR_CNY = 20_000_000.0


def production_run(vol_target=VOL_TARGET, n_hold=N_HOLD, rebal=REBAL, cost=COST):
    """One engine pass on the production universe, with the diag needed to read fills."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT_CLASSES]
    sc = E.build_score(close[cols], amt[cols], feats)
    diag = []
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, rebal,
                                      n_hold, cost, vol_target=vol_target, diag=diag)
    return {"ser": ser, "turn": turn, "diag": diag, "amt": amt[cols],
            "n_flip": n_flip, "universe": len(cols)}


def rebuild_fills(diag, n_hold=N_HOLD):
    """Turn the engine's diagnostic rows back into (date, prev, new) weight books.

    The vol target multiplies the equal-weight book by one scale, so a picked name
    carries `scale / n_hold`. The first fill's previous book is empty (the book starts
    from cash), which is what the engine does too.
    """
    fills = []
    prev = {}
    for row in diag:
        scale = float(row.get("scale") or 0.0)
        book = list(row.get("book") or [])
        if len(book) != n_hold or len(set(book)) != n_hold:
            raise ValueError("diag row %s carries %d names (%d unique), expected %d"
                             % (row.get("date"), len(book), len(set(book)), n_hold))
        w = {p: scale / n_hold for p in book}
        fills.append((pd.Timestamp(row["date"]), dict(prev), w))
        prev = w
    return fills


def scale_stats(diag):
    """How much of full size the book actually runs: the scale effect, printed."""
    vals = [float(r["scale"]) for r in diag if r.get("scale") is not None]
    if not vals:
        return {"n": 0}
    s = pd.Series(vals)
    return {"n": int(len(s)),
            "mean": round(float(s.mean()), 6),
            "median": round(float(s.median()), 6),
            "min": round(float(s.min()), 6),
            "max": round(float(s.max()), 6),
            "share_full_size": round(float((s >= 0.999).mean()), 6),
            "share_below_half": round(float((s < 0.5).mean()), 6)}


def vs_walkforward(my_rulers, path="results/etf_book_capacity_ruler_matrix.json"):
    """Capacity ratio against the walkforward book, ruler by ruler.

    A ratio above 1 means the production book can hold MORE money at the same
    participation cap -- the de-levered book is the smaller trade for the same NAV.
    """
    if not os.path.exists(path):
        return {"status": "PARENT_ABSENT", "parent": path}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    base = d.get("rulers") or {}
    out = {"parent_path": path, "parent_cutoff": d.get("evidence_cutoff"), "ratio": {}}
    for ruler, q in my_rulers.items():
        bq = base.get(ruler) or {}
        out["ratio"][ruler] = {}
        for k in M.STATS:
            a, b = q.get(k), bq.get(k)
            if a is None or b is None or a <= 0 or b <= 0:
                out["ratio"][ruler][k] = None
            else:
                out["ratio"][ruler][k] = round(b / a, 4)
    return out


def reproduction(ser, path="results/etf_nobond_vt.json", tol=1e-6):
    """Same engine, same parameters -> the published production CAGR, to six places.

    If this does not reproduce, the fills are not the production book's and nothing
    below it can be quoted.
    """
    if not os.path.exists(path):
        return {"status": "PARENT_ABSENT", "parent": path}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    run = next((r for r in (d.get("runs") or []) if r.get("label") == "nobond_vt08"), None)
    if not run:
        return {"status": "NO_ARM", "parent": path}
    m = A.stats2(ser, "nobond_vt08")
    mine = m.get("cagr")
    parent = run.get("cagr")
    if mine is None or parent is None:
        return {"status": "NO_READING", "mine": mine, "parent": parent}
    drift = abs(float(mine) - float(parent))
    return {"status": "REPRODUCED" if drift <= tol else "MISMATCH",
            "mine_cagr": round(float(mine), 8), "parent_cagr": parent,
            "abs_drift": round(drift, 10), "tol": tol, "parent_path": path,
            "parent_cutoff": d.get("evidence_cutoff")}


def run(vol_target=VOL_TARGET):
    face = production_run(vol_target=vol_target)
    fills = rebuild_fills(face["diag"])
    rows = M.per_fill_ratios(fills, face["amt"])
    rulers = {"adv_1d": M.quantiles(rows, "r_adv_1d"),
              "adv_20d_median": M.quantiles(rows, "r_adv_20d")}
    floor_part = M.floor_participation(rulers, FLOOR_CNY)
    cap_tbl = M.capacity_table(rulers)
    verdict = M.verdict_for(floor_part)
    vs = vs_walkforward(rulers)
    rep = reproduction(face["ser"])
    scales = scale_stats(face["diag"])

    m = A.stats2(face["ser"], "nobond_vt08")
    out = {
        "ts": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "evidence_cutoff": str(pd.Timestamp(face["ser"].index[-1]).date()),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "script": "scripts/etf_book_capacity_production_fills.py",
        "book": {
            "label": "nobond_vt08",
            "engine": "etf_robust_pf.open_to_open_equity",
            "universe": face["universe"],
            "n_hold": N_HOLD, "rebal": REBAL, "vol_target": VOL_TARGET, "cost": COST,
            "flips_repaired": face["n_flip"],
            "turnover_mean": round(float(face["turn"]), 4),
            "fills": len(fills),
            "fills_missing_adv_any": sum(1 for r in rows if r["missing_adv"]),
            "cagr": m.get("cagr"), "sharpe": m.get("sharpe"), "maxdd": m.get("maxdd"),
        },
        "size": scales,
        "rulers": rulers,
        "capacity_cny": cap_tbl,
        "floor_cny": FLOOR_CNY,
        "floor_participation": floor_part,
        "spread": M.spread_decomposition(rulers),
        "vs_walkforward_5name": vs,
        "reproduction": rep,
        "verdict": verdict,
        "rule": "capacity = cap / quantile(max_i |dw_i| / adv_i); participation scales linearly in NAV",
        "method_note": (
            "Fills are read off the production engine's own diag (selected names + the "
            "vol-target scale in force at each rebalance), so the weight path is the one "
            "the printed CAGR used -- not a re-derivation. ADV is read one bar before the "
            "fill on both rulers. The vol target de-levers, so the same NAV is a smaller "
            "trade; the ratio to the walkforward book is that scale effect, printed "
            "beside the mean scale rather than argued."),
    }
    p = os.path.join("results", "etf_book_capacity_production_fills.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", p, "| verdict", verdict)
    print("reproduction:", json.dumps(rep, ensure_ascii=False))
    print("size:", json.dumps(scales, ensure_ascii=False))
    for ruler in ("adv_1d", "adv_20d_median"):
        print(ruler, "p50/p90/p99 =", json.dumps(rulers[ruler], ensure_ascii=False))
        print("  floor participation:", json.dumps(floor_part[ruler], ensure_ascii=False))
        print("  capacity @1%:", json.dumps(cap_tbl[ruler]["cap_1_pct"], ensure_ascii=False))
        print("  vs walkforward:", json.dumps((vs.get("ratio") or {}).get(ruler), ensure_ascii=False))
    print("spread:", json.dumps(out["spread"], ensure_ascii=False))
    return 0


def selftest():
    legs = 0
    # L1 a picked name carries scale / n_hold, and the book sums to the scale
    diag = [{"date": "2026-01-05", "scale": 0.5, "book": list("ABCDE")},
            {"date": "2026-02-05", "scale": 1.0, "book": list("FGHIJ")}]
    fills = rebuild_fills(diag)
    assert abs(sum(fills[0][2].values()) - 0.5) < 1e-12, fills[0][2]
    assert abs(sum(fills[1][2].values()) - 1.0) < 1e-12, fills[1][2]
    legs += 1
    # L2 the first fill starts from cash (an empty previous book), not from itself
    assert fills[0][1] == {}, fills[0][1]
    assert fills[1][1] == fills[0][2]
    legs += 1
    # L3 a wrong-width diag row raises instead of silently resizing the book
    try:
        rebuild_fills([{"date": "2026-01-05", "scale": 1.0, "book": ["A", "B"]}])
        raise AssertionError("expected ValueError")
    except ValueError:
        legs += 1
    # L4 no diag rows is an empty fill list, not a crash
    assert rebuild_fills([]) == []
    legs += 1
    # L5 scale statistics: half-size book reads mean 0.5, never 1.0
    st = scale_stats(diag)
    assert st["n"] == 2 and abs(st["mean"] - 0.75) < 1e-12
    assert abs(st["share_full_size"] - 0.5) < 1e-12
    assert st["n"] and scale_stats([])["n"] == 0
    legs += 1
    # L6 capacity is inverse in the fraction: de-levering to half size doubles the
    # capacity a given participation cap allows (this is the whole reading)
    assert M.ceiling_cny(0.01, 0.01) == 1.0
    assert M.ceiling_cny(0.005, 0.01) == 2.0
    legs += 1
    # L7 quantiles over a known ladder (shared ruler code, pinned here too so the
    # import cannot drift silently)
    rows = [{"r_adv_1d": float(i), "r_adv_20d": float(i)} for i in range(1, 10)]
    q = M.quantiles(rows, "r_adv_1d")
    assert abs(q["p50"] - 5.0) < 1e-12 and abs(q["p90"] - 8.2) < 1e-9
    legs += 1
    # L8 verdict: the floor above 1% under every ruler is multi-percent; a mix is a
    # ruler disagreement; a tiny floor fits everywhere
    bad = {"adv_1d": {"p50": 0.04, "p90": 0.2, "p99": 0.4}}
    mix = {"adv_1d": {"p50": 0.008, "p90": 0.05, "p99": 0.1},
           "adv_20d_median": {"p50": 0.007, "p90": 0.04, "p99": 0.08}}
    ok = {"adv_1d": {"p50": 0.002, "p90": 0.008, "p99": 0.009}}
    assert M.verdict_for(bad) == "FLOOR_IS_MULTI_PERCENT"
    assert M.verdict_for(mix) == "RULER_DISAGREES_AT_FLOOR"
    assert M.verdict_for(ok) == "FLOOR_FITS_UNDER_ALL_RULERS"
    assert M.verdict_for({}) == "NO_READING"
    legs += 1
    # L9 spread identity: tail x smoothing = total, and identical rulers give 1.0
    sp = M.spread_decomposition({"adv_1d": {"p50": 0.01, "p90": 0.02, "p99": 0.03},
                                 "adv_20d_median": {"p50": 0.01, "p90": 0.02, "p99": 0.03}})
    assert sp["tail_factor_p90_over_p50"] == 2.0
    assert sp["identity_tail_times_smooth"] == 2.0
    legs += 1
    # L10 the walkforward ratio is printed as base/mine: a de-levered book (smaller
    # fraction) reads above 1.0, and a missing parent is a named state
    vs = vs_walkforward({"adv_1d": {"p50": 0.005, "p90": 0.005, "p99": 0.005}},
                        path="results/_definitely_absent_parent.json")
    assert vs["status"] == "PARENT_ABSENT", vs
    legs += 1
    # L11 a missing ADV on a traded name is counted, never treated as infinite
    idx = pd.date_range("2026-01-01", periods=30, freq="D")
    amt = pd.DataFrame({"A": np.ones(30) * 100.0}, index=idx)
    rows = M.per_fill_ratios([(idx[25], {}, {"A": 0.5, "ZZZ": 0.5})], amt)
    assert rows and rows[0]["missing_adv"] == 1 and rows[0]["traded_names"] == 2, rows
    legs += 1
    # L12 an empty fill list is no rows, not a crash
    assert M.per_fill_ratios([], amt) == []
    legs += 1
    # L8 the face gate (r2856): the two rulers r2855 put on the width face -- bar + pin.
    pb = "2026-12-11"
    cur = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    assert FIG.stale_reasons(cur, INPUTS, script=__file__, panel=pb) == []
    legs += 1
    assert any("STALE" in x for x in FIG.stale_reasons(
        dict(cur, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb))
    legs += 1
    assert any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(cur, evidence_cutoff=None), INPUTS, script=__file__, panel=pb))
    legs += 1
    assert any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb))
    legs += 1
    _moved = dict(cur, inputs_digest=dict(cur[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16}))
    assert any("moved" in x for x in FIG.stale_reasons(
        _moved, INPUTS, script=__file__, panel=pb))
    legs += 1
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def check():
    rc = selftest()
    if rc:
        return rc
    p = os.path.join("results", "etf_book_capacity_production_fills.json")
    if not os.path.exists(p):
        print("CHECK FAILED: no face")
        return 2
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    stale = FIG.stale_reasons(d, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    probs = []
    if d.get("verdict") in (None, "NO_READING"):
        probs.append("no verdict")
    if not d.get("evidence_cutoff"):
        probs.append("no evidence_cutoff")
    if (d.get("reproduction") or {}).get("status") != "REPRODUCED":
        probs.append("reproduction is %r" % ((d.get("reproduction") or {}).get("status"),))
    # the floor participation must be the floor times the ruler fraction, recomputed
    floor = d.get("floor_cny")
    for ruler, q in (d.get("rulers") or {}).items():
        for k, v in q.items():
            want = None if v is None else round(floor * v, 6)
            got = ((d.get("floor_participation") or {}).get(ruler) or {}).get(k)
            if want is not None and (got is None or abs(got - want) > 1e-6):
                probs.append("floor_participation %s/%s = %r, recomputed %r" % (ruler, k, got, want))
    if probs:
        print("CHECK FAILED:")
        for x in probs:
            print("  -", x)
        return 2
    print("CHECK OK:", d["verdict"], "floor=%.0f" % floor,
          "cutoff", d["evidence_cutoff"], "| fill p50=%.4f%%" % (100.0 * d["floor_participation"]["adv_1d"]["p50"]))
    return 0


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--vol-target", type=float, default=VOL_TARGET)
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    return run(vol_target=a.vol_target)


if __name__ == "__main__":
    sys.exit(main())
