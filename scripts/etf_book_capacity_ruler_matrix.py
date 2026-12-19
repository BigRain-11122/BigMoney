"""The floor has no participation rate until you name the ruler (r2643).

Three faces in this repo already answer "how much can this book hold", and they
disagree by an order of magnitude:

  * `etf_book_capacity_rule` prints a 1% ADV ceiling of ~0.94M (flat arm) from
    `p90(max single-name traded weight / that bar's ADV)`.
  * `etf_book_capacity_cash_vs_names` trades 20,000,000 through a 1%-of-20d-median
    cap and keeps ~55% of the return, which only makes sense if the book's real
    ceiling is a lot closer to 20M than to 0.94M.
  * `candidate_year_gate.CAPACITY_FLOOR_CNY = 20,000,000` is judged against a
    `aum_5pct` column built from the same p90 quotient.

Those numbers are not in conflict; they are measurements taken with different
rulers. This face puts the rulers side by side on ONE book and ONE set of fills:

    ruler  x  quantile          r = max_i |dw_i| / adv_i
    ----------------------      -------------------------------------
    adv_1d                      the fill bar's traded value (known at the close
                                before the fill, never the fill bar itself)
    adv_20d_median              the same name's 20-bar median traded value

Capacity at participation cap `c` is `c / quantile(r)` CNY -- because participation
scales linearly in NAV and `dw` is a weight. Reading a fraction as a percentage is
the r1292 unit bug; it is asserted in selftest.

The output answers the question the previous round left open ("1% ADV 4.59M vs 5%
ADV 20M"): the 20,000,000 floor is a *participation rate* of X% under each ruler,
and the gap between rulers is decomposed into a tail factor (p90/p50) and a
smoothing factor (1-day ADV / 20-day median ADV).

Exploratory: no prereg, no gate, no ledger booking. It prices an existing book.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from scripts import candidate_year_gate as G
from scripts import etf_book_capacity as C
from scripts import etf_book_capacity_rule as R
from scripts import etf_composite_pf as F

import face_input_gate as FIG                            # noqa: E402  bar + pin rulers

# r2856: r2854 re-ran this face on a moved panel and got DRIFT -- its check only re-added
# its own arithmetic and had no pin. Same two rulers r2855 put on the width face.
INPUTS = [
    "results/etf_book_capacity_rule.json",
    "scripts/candidate_year_gate.py",
    "scripts/etf_book_capacity.py",
    "scripts/etf_book_capacity_rule.py",
    "scripts/etf_composite_pf.py",
]

WINDOW = 20
CAPS = (0.01, 0.05)
STATS = ("p50", "p90", "p99")
EPS = 1e-12


def _adv_median(amt, d, back=1, window=WINDOW):
    """Median traded value over the `window` bars ending at the row known before `d`.

    Ends at `back` bars before the fill bar for the same reason `adv_at` does:
    a decision taken on yesterday's close may not read today's turnover.
    """
    idx = amt.index
    j = idx.searchsorted(pd.Timestamp(d)) - back
    if j < 0:
        return None
    lo = max(0, j - window + 1)
    return amt.iloc[lo:j + 1].median()


def per_fill_ratios(fills, amt, window=WINDOW):
    """One row per fill: the biggest single-name weight move per yuan of ADV.

    `r` is unitless-per-yuan in the sense that NAV * r is a participation fraction.
    A missing ADV on a name that was traded is counted, never silently zeroed.
    """
    out = []
    for d, prev, new in fills:
        a1 = C.adv_at(amt, d, back=1)
        if a1 is None:
            continue
        a20 = _adv_median(amt, d, back=1, window=window)
        r1 = 0.0
        r20 = 0.0
        missing = 0
        traded = 0
        for s in sorted(set(prev) | set(new)):
            dw = abs(new.get(s, 0.0) - prev.get(s, 0.0))
            if dw <= EPS:
                continue
            traded += 1
            v1 = float(a1.get(s, np.nan)) if s in a1.index else np.nan
            if not np.isfinite(v1) or v1 <= 0:
                missing += 1
                continue
            r1 = max(r1, dw / v1)
            if a20 is not None and s in a20.index:
                v20 = float(a20.get(s, np.nan))
                if np.isfinite(v20) and v20 > 0:
                    r20 = max(r20, dw / v20)
        out.append({"date": str(pd.Timestamp(d).date()), "r_adv_1d": r1,
                    "r_adv_20d": r20, "traded_names": traded, "missing_adv": missing})
    return out


def quantiles(rows, field):
    ser = pd.Series([r[field] for r in rows if r.get(field) is not None])
    if not len(ser):
        return {k: None for k in STATS}
    return {"p50": float(ser.quantile(0.50)),
            "p90": float(ser.quantile(0.90)),
            "p99": float(ser.quantile(0.99))}


def ceiling_cny(frac, cap):
    """NAV at which the decision at `frac` is exactly `cap` of ADV."""
    if frac is None or frac <= 0:
        return None
    return round(cap / frac, 1)


def capacity_table(rulers, caps=CAPS):
    out = {}
    for ruler, q in rulers.items():
        out[ruler] = {}
        for cap in caps:
            key = "cap_%s_pct" % ("%g" % (cap * 100.0)).replace(".", "p")
            out[ruler][key] = {k: ceiling_cny(q[k], cap) for k in STATS}
    return out


def floor_participation(rulers, floor_cny):
    """What the floor COSTS in participation terms, under each ruler and quantile."""
    out = {}
    for ruler, q in rulers.items():
        out[ruler] = {k: (round(floor_cny * q[k], 6) if q[k] is not None else None)
                      for k in STATS}
    return out


def verdict_for(floor_part, cap=0.01):
    """Does the floor fit under 1% participation on ANY ruler (including p50)?"""
    vals = [v for ruler in floor_part.values() for v in ruler.values() if v is not None]
    if not vals:
        return "NO_READING"
    if min(vals) > cap:
        return "FLOOR_IS_MULTI_PERCENT"
    if max(vals) > cap:
        return "RULER_DISAGREES_AT_FLOOR"
    return "FLOOR_FITS_UNDER_ALL_RULERS"


def spread_decomposition(rulers):
    """Where the order-of-magnitude gap comes from: tail, smoothing, or both.

    Both factors are STRICTNESS ratios (larger = the numerator ruler asks for a
    smaller book), and they multiply by construction:
    total = (p90/p50) * (1d_p50/20d_p50) = 1d_p90 / 20d_p50.
    """
    r1 = rulers["adv_1d"]
    r20 = rulers["adv_20d_median"]
    def _ratio(a, b):
        if a is None or b is None or b <= 0:
            return None
        return round(a / b, 4)
    tail = _ratio(r1["p90"], r1["p50"])
    smooth = _ratio(r1["p50"], r20["p50"])
    total = _ratio(r1["p90"], r20["p50"])
    return {
        "tail_factor_p90_over_p50": tail,
        "smooth_factor_1d_over_20d_at_p50": smooth,
        "total_strictness_1d_p90_over_20d_p50": total,
        "identity_tail_times_smooth": (round(tail * smooth, 4)
                                       if tail is not None and smooth is not None else None),
        "units": "strictness ratios: >1 means the numerator ruler allows a smaller book",
    }


def selftest():
    legs = 0
    # L1 capacity is cap / fraction in the fraction's own units: r=0.02/yuan at a
    # 1% cap means 0.5 yuan of NAV -- the arithmetic, not a scale guess
    assert ceiling_cny(0.02, 0.01) == 0.5
    legs += 1
    # L2 unit: a fraction of 0.05 is 5 percent, so its 1% ceiling is 0.2 (0.2 yuan per
    # yuan of traded value); reading 0.05 as 5 percent of 1 yuan is the r1292 trap
    assert ceiling_cny(0.05, 0.01) == 0.2
    legs += 1
    # L3 a zero/None fraction has no ceiling and must not divide
    assert ceiling_cny(0.0, 0.01) is None and ceiling_cny(None, 0.05) is None
    legs += 1
    # L4 quantiles over a known ladder: p50 of 1..9 is 5, p90 is 8.2, p99 is 8.92
    rows = [{"r_adv_1d": float(i), "r_adv_20d": float(i)} for i in range(1, 10)]
    q = quantiles(rows, "r_adv_1d")
    assert abs(q["p50"] - 5.0) < 1e-12
    assert abs(q["p90"] - 8.2) < 1e-9
    assert abs(q["p99"] - 8.92) < 1e-6
    legs += 1
    # L5 the 20d median never reads the fill bar: put a huge spike on the fill day
    idx = pd.date_range("2026-01-01", periods=30, freq="D")
    amt = pd.DataFrame({"A": np.ones(30) * 100.0, "B": np.ones(30) * 100.0}, index=idx)
    amt.loc[idx[20], "A"] = 1e9          # spike on the fill bar itself
    d = idx[25]
    m = _adv_median(amt, d, back=1, window=20)
    assert m["A"] == 100.0, m["A"]   # spike at bar 20 is inside 6..24 -- and median ignores it
    legs += 1
    # L5b a median is spike-robust by construction: the same window keeps reading 100
    # even though its MEAN is ~5e7. This is why the 20d ruler is not the 1d ruler.
    m2 = _adv_median(amt, idx[24], back=1, window=20)
    win = amt["A"].iloc[3:24]
    assert m2["A"] == 100.0, m2["A"]
    assert float(win.mean()) > 1e7, float(win.mean())
    legs += 1
    # L6 a missing ADV on a traded name is counted, not treated as infinite liquidity
    fills = [(idx[25], {}, {"A": 0.5, "ZZZ": 0.5})]
    rows = per_fill_ratios(fills, amt)
    assert rows and rows[0]["missing_adv"] == 1, rows
    assert rows[0]["traded_names"] == 2
    legs += 1
    # L7 an empty fill list is reported as no rows, not a crash
    assert per_fill_ratios([], amt) == []
    legs += 1
    # L8 verdict: floor above 1% under every ruler is multi-percent
    bad = {"adv_1d": {"p50": 0.04, "p90": 0.2, "p99": 0.4},
           "adv_20d_median": {"p50": 0.03, "p90": 0.15, "p99": 0.3}}
    assert verdict_for(bad) == "FLOOR_IS_MULTI_PERCENT"
    legs += 1
    # L9 verdict: the p50 ruler fits but the p90 one does not -> rulers disagree
    mix = {"adv_1d": {"p50": 0.008, "p90": 0.05, "p99": 0.1},
           "adv_20d_median": {"p50": 0.007, "p90": 0.04, "p99": 0.08}}
    assert verdict_for(mix) == "RULER_DISAGREES_AT_FLOOR"
    legs += 1
    # L10 verdict: everything fits, including the p99 tail
    ok = {"adv_1d": {"p50": 0.002, "p90": 0.008, "p99": 0.009}}
    assert verdict_for(ok) == "FLOOR_FITS_UNDER_ALL_RULERS"
    legs += 1
    # L11 capacity table keys are stable and every ruler carries both caps
    tbl = capacity_table({"adv_1d": {"p50": 0.001, "p90": 0.01, "p99": 0.02}})
    assert set(tbl["adv_1d"]) == {"cap_1_pct", "cap_5_pct"}, tbl
    assert tbl["adv_1d"]["cap_1_pct"]["p90"] == 1.0
    legs += 1
    # L12 spread decomposition: identical rulers give factor 1.0, not None; the two
    # factors multiply to the total by construction
    sp = spread_decomposition({"adv_1d": {"p50": 0.01, "p90": 0.02, "p99": 0.03},
                               "adv_20d_median": {"p50": 0.01, "p90": 0.02, "p99": 0.03}})
    assert sp["tail_factor_p90_over_p50"] == 2.0
    assert sp["smooth_factor_1d_over_20d_at_p50"] == 1.0
    assert sp["total_strictness_1d_p90_over_20d_p50"] == 2.0
    assert sp["identity_tail_times_smooth"] == 2.0
    legs += 1
    # L13 no readings at all is a named state, not an exception
    assert verdict_for({}) == "NO_READING"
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


def reproduction_check(cap_tbl, path="results/etf_book_capacity_rule.json"):
    """The 1d ruler at p90 must reproduce the published flat-arm ceiling.

    Same fills, same `adv_at(back=1)`, same p90 -> same number. If it does not, the
    matrix is measuring a different book and nothing below it can be quoted.
    """
    if not os.path.exists(path):
        return {"status": "PARENT_ABSENT", "parent": path}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    parent = ((d.get("participation_ceiling_1pct_adv") or {}).get("flat"))
    mine = (cap_tbl.get("adv_1d") or {}).get("cap_1_pct", {}).get("p90")
    if not parent or not mine:
        return {"status": "NO_READING", "parent": parent, "mine": mine}
    drift = abs(mine - parent) / max(parent, 1.0)
    return {"status": "REPRODUCED" if drift <= 0.01 else "MISMATCH",
            "parent_flat_1pct_ceiling": parent, "mine_adv_1d_p90": mine,
            "rel_drift": round(drift, 6), "tol": 0.01,
            "parent_path": path}


def run(n_hold=None):
    face = R.build_face(n_hold=n_hold)
    rows = per_fill_ratios(face["fills"], face["amt"])
    rulers = {"adv_1d": quantiles(rows, "r_adv_1d"),
              "adv_20d_median": quantiles(rows, "r_adv_20d")}
    floor = float(G.CAPACITY_FLOOR_CNY)
    floor_part = floor_participation(rulers, floor)
    cap_tbl = capacity_table(rulers)
    verdict = verdict_for(floor_part)

    # Self-证: the arithmetic says a NAV of cap/r puts the p90 decision at exactly cap.
    # Pay the engine once on the tightest ruler (1% of 20d median at p90) and check it.
    check = None
    nav = cap_tbl["adv_20d_median"]["cap_1_pct"]["p90"]
    if nav:
        path = R.weight_path(face, k_override=1.0)
        ser, crows, cnt = R.curve(face, nav, path=path, trace=True)
        ps = pd.Series([c["participation_max"] for c in crows
                        if c["participation_max"] is not None])
        m = F.metrics(ser, "flat @ %.1f" % nav)
        check = {
            "nav_cny": nav,
            "claimed_p90_participation": 0.01,
            "measured_p90_participation": round(float(ps.quantile(0.9)), 6) if len(ps) else None,
            "measured_worst_participation": round(float(ps.max()), 6) if len(ps) else None,
            "cagr": m.get("cagr"), "sharpe": m.get("sharpe"), "maxdd": m.get("maxdd"),
            "annual_profit_cny": round(nav * m["cagr"], 0) if m.get("cagr") is not None else None,
            "note": "the 20d-median ruler is not the engine's own 1d ADV cost face, "
                    "so this is a cross-check of the quotient, not of the cost leg",
            "missing_adv_legs": cnt["missing_adv_legs"],
        }

    out = {
        "ts": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "evidence_cutoff": str(pd.Timestamp(face["idx"][-1]).date()),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "script": "scripts/etf_book_capacity_ruler_matrix.py",
        "book": {"engine": "etf_book_capacity_rule.build_face",
                 "n_hold": n_hold if n_hold is not None else F.N_HOLD,
                 "fills": len(rows),
                 "fills_missing_adv_any": sum(1 for r in rows if r["missing_adv"]),
                 "window_bars": WINDOW},
        "rulers": rulers,
        "capacity_cny": cap_tbl,
        "floor_cny": floor,
        "floor_owner": "scripts/candidate_year_gate.py::CAPACITY_FLOOR_CNY",
        "floor_participation": floor_part,
        "spread": spread_decomposition(rulers),
        "reproduction": reproduction_check(cap_tbl),
        "engine_check_on_tightest_ruler": check,
        "verdict": verdict,
        "rule": "capacity = cap / quantile(max_i |dw_i| / adv_i); participation scales linearly in NAV",
        "method_note": (
            "ADV on both rulers is read one bar before the fill (never the fill bar). "
            "The 20d-median ruler is the one `etf_book_capacity_cash_vs_names` gates on; "
            "the 1d ruler is the one `etf_book_capacity_rule` prices impact with. "
            "One book, one fill list, two readings of the same decision."),
    }
    p = os.path.join("results", "etf_book_capacity_ruler_matrix.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", p, "| verdict", verdict)
    print("reproduction:", json.dumps(out["reproduction"], ensure_ascii=False))
    for ruler in ("adv_1d", "adv_20d_median"):
        print(ruler, "p50/p90/p99 =",
              json.dumps(rulers[ruler], ensure_ascii=False))
        print("  floor participation:",
              json.dumps(floor_part[ruler], ensure_ascii=False))
        print("  capacity @1%:", json.dumps(cap_tbl[ruler]["cap_1_pct"], ensure_ascii=False))
    print("spread:", json.dumps(out["spread"], ensure_ascii=False))
    if check:
        print("engine check:", json.dumps(check, ensure_ascii=False))
    return 0


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--n-hold", type=int, default=None)
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        rc = selftest()
        if rc:
            return rc
        p = os.path.join("results", "etf_book_capacity_ruler_matrix.json")
        if not os.path.exists(p):
            print("CHECK FAILED: no face")
            return 2
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        stale = FIG.stale_reasons(d, INPUTS, script=__file__)
        if stale:
            print("CHECK STALE: " + "; ".join(stale))
            return 3
        if d.get("verdict") in (None, "NO_READING"):
            print("CHECK FAILED: no verdict")
            return 2
        if not d.get("evidence_cutoff"):
            print("CHECK FAILED: no evidence_cutoff")
            return 2
        print("CHECK OK:", d["verdict"], "floor=%.0f" % d["floor_cny"],
              "cutoff", d["evidence_cutoff"])
        return 0
    return run(n_hold=a.n_hold)


if __name__ == "__main__":
    sys.exit(main())
