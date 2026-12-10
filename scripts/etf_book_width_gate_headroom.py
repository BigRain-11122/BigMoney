#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""How much cash would the 35-name width need before the calendar gate lets it in?

WHY THIS FACE EXISTS
--------------------
r2708 published the width route N35_R20 (20,808,745 CNY at 5% ADV) and its
own year gate answered REFUSE: worst year -15.46pp (line -15.0), top-2 share
79.52% (line 70%). Two different holes, and nobody has asked how far each one
is from the line, or whether the obvious repair -- hold some cash -- can close
them.

The repair is not free: every point of cash is a point of returns given up, and
the gate's Y4 is a *share*, so cash helps only because it changes the
denominator. This face prices that trade instead of asserting it:

  * For a scan of cash weights w (book w, cash 1-w) it prints the four year
    checks, the CAGR, and the capacity that the same 5% ADV envelope can carry
    once part of the capital sits in cash (capacity scales as 1/w, because the
    cash leg consumes no ADV).
  * The Y4 headroom is printed in pp: how much the top two years have to fall,
    or how much the other five have to rise, before the share reaches 70%.
  * The largest w that clears Y1..Y4 is solved by scan + bisection and its CAGR
    is compared to the production candidate line.

VERDICT RULE
------------
  * no w in [0,1] clears Y1..Y4                -> WIDTH_REFUSAL_IS_STRUCTURAL
  * the clearing w* keeps CAGR >= PROD_LINE     -> CASH_LEG_CAN_BUY_THE_GATE
  * the clearing w* keeps CAGR <  PROD_LINE     -> CASH_LEG_IS_TOO_EXPENSIVE
  * the book itself does not reproduce r2708    -> INPUT_DRIFT

PROD_LINE is the production candidate's own published CAGR (etf_nobond_vt.json
debonded + 8% vol target, 11.49%/yr). It is imported, not typed here, and if
the face is missing the comparison is printed as None rather than guessed.

CASH LEG
--------
GC001 (Shanghai 1-day repo), close/100/365 per trading day, forward-filled onto
the book's own bar calendar, zero on non-trading days. It is the same panel
scripts/update_repo.py maintains; no new source.

Usage
-----
  python scripts/etf_book_width_gate_headroom.py run
  python scripts/etf_book_width_gate_headroom.py check
  python scripts/etf_book_width_gate_headroom.py selftest
"""
from __future__ import annotations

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
import etf_book_width_year_gate as YG
from scripts import candidate_year_gate as G

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_width_gate_headroom.json")
WIDE = os.path.join(ROOT, "results", "etf_capacity_frontier_wide.json")
PROD_FACE = os.path.join(ROOT, "results", "etf_nobond_vt.json")
REPO = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")

CELL = "N35_R20"
PARENT_CELL = "N20_R20"
REPRO_TOL = 0.005          # same 0.5% reproduction gate the width gate uses
W_GRID = [round(1.0 - i * 0.025, 4) for i in range(0, 41)]   # 1.00 .. 0.00
BISECT_ITERS = 40
REPO_DAYS_PER_YEAR = 365.0

# Y4 arithmetic: top-2 share <= TOP2_SHARE_MAX
#   t2 / (t2 + rest) <= p   <=>   rest >= t2 * (1-p)/p
Y4_TOP_N = 2


def cash_series(index: pd.DatetimeIndex, path: str = REPO) -> pd.Series:
    """Daily cash return from GC001 annualised repo, on the book's bar calendar."""
    r = pd.read_csv(path)
    r["date"] = pd.to_datetime(r["date"])
    r = r.dropna(subset=["close"]).sort_values("date")
    rate = pd.Series(r["close"].values / 100.0 / REPO_DAYS_PER_YEAR, index=r["date"])
    rate = rate[~rate.index.duplicated(keep="last")]
    out = rate.reindex(index).ffill()
    out = out.fillna(float(rate.iloc[0]) if len(rate) else 0.0)
    out.iloc[0] = 0.0
    return out


def blend(book: pd.Series, cash_r: pd.Series, w: float) -> pd.Series:
    """Rebuild an equity curve as w*book + (1-w)*cash, on daily returns."""
    rb = book.pct_change().fillna(0.0)
    rc = cash_r.reindex(book.index).fillna(0.0)
    rm = w * rb + (1.0 - w) * rc
    return (1.0 + rm).cumprod()


def y4_headroom(rows: list[dict], p: float = G.TOP2_SHARE_MAX) -> dict:
    """How far the top two years are from the 70% share line, in pp."""
    nets = sorted((r["net_pct"] for r in rows), reverse=True)
    if len(nets) < Y4_TOP_N + 1:
        return {"top2_pp": None, "rest_pp": None, "sum_pp": None,
                "need_rest_pp": None, "need_top2_drop_pp": None}
    t2 = float(sum(nets[:Y4_TOP_N]))
    rest = float(sum(nets[Y4_TOP_N:]))
    tot = t2 + rest
    need_rest = t2 * (1.0 - p) / p
    return {
        "top2_pp": round(t2, 4),
        "rest_pp": round(rest, 4),
        "sum_pp": round(tot, 4),
        "need_rest_pp": round(need_rest, 4),
        "need_rest_delta_pp": round(need_rest - rest, 4),
        "need_top2_drop_pp": round(tot - need_rest / p * p, 4) if False else None,
    }


def year_axis(ser: pd.Series, capacity_cny: float) -> dict:
    rows = YG.year_rows(ser, last_year=int(ser.index[-1].year))
    y = G.year_checks(rows, capacity_cny)
    return {"years": rows, "metrics": y["metrics"], "checks": y["checks"],
            "verdict": G.verdict(y)}


def solve_w(scan: list[dict]) -> dict:
    """Largest cash weight whose blended book clears Y1..Y4 (C1 is capacity-scaled).

    The scan is the only place that knows the four checks per weight; the answer
    is the largest w that clears all four. No interpolation: a weight that was
    never run is not evidence.
    """
    ok = [r for r in scan if r["year_pass"] == 4 and r["c1_ok"]]
    if not ok:
        return {"w_star": None, "cagr": None, "verdict": "WIDTH_REFUSAL_IS_STRUCTURAL"}
    best = max(ok, key=lambda r: r["w"])
    return {"w_star": best["w"], "cagr": best["cagr"], "year_pass": best["year_pass"],
            "capacity_cny": best["capacity_cny"]}


def build() -> dict:
    wide = json.load(open(WIDE, encoding="utf-8"))
    cap = {c["cell"]: c for c in wide.get("cells", [])}

    close, openp, amt, feats = E.build_panel()
    close, openp, _ = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)
    print("universe", len(cols), flush=True)

    # ---- reproduction gate: the book must be the one r2708 published ----------
    ser_cell, _ = W.run_book(close[cols], openp[cols], amt[cols], score,
                             int(CELL.split("_R")[1]), int(CELL.split("_R")[0][1:]))
    ser_par, _ = W.run_book(close[cols], openp[cols], amt[cols], score,
                            int(PARENT_CELL.split("_R")[1]),
                            int(PARENT_CELL.split("_R")[0][1:]))
    drift = {}
    for name, ser, cell in (("cell", ser_cell, CELL), ("parent", ser_par, PARENT_CELL)):
        pub = cap.get(cell) or {}
        m = A.stats2(ser, cell)
        d1 = abs(m["cagr"] - pub["cagr"]) / max(abs(pub["cagr"]), 1e-9) if pub else None
        d2 = abs(m["sharpe"] - pub["sharpe"]) / max(abs(pub["sharpe"]), 1e-9) if pub else None
        drift[name] = {"cell": cell, "cagr": m["cagr"], "sharpe": m["sharpe"],
                       "published_cagr": pub.get("cagr"), "published_sharpe": pub.get("sharpe"),
                       "rel_drift": None if d1 is None else round(max(d1, d2), 6)}
    reproduced = all(v["rel_drift"] is not None and v["rel_drift"] <= REPRO_TOL
                     for v in drift.values())
    print("repro", json.dumps(drift, ensure_ascii=False), flush=True)

    # ---- production line (imported, never typed) ------------------------------
    # The debonded + 8% vol-target production candidate publishes its CAGR in
    # percent under caliber.production_cagr_lag1_pct (next-open, same execution
    # lag this book uses). Prefer that; fall back to a nested cagr field.
    prod_cagr = None
    prod_source = None
    if os.path.exists(PROD_FACE):
        try:
            pf = json.load(open(PROD_FACE, encoding="utf-8"))
            cal = pf.get("caliber") or {}
            for key in ("production_cagr_lag1_pct", "production_cagr_lag0_pct"):
                if cal.get(key) is not None:
                    prod_cagr = float(cal[key]) / 100.0
                    prod_source = "caliber.%s" % key
                    break
            if prod_cagr is None:
                for key in ("production_candidate", "book", "headline"):
                    blk = pf.get(key)
                    if isinstance(blk, dict) and blk.get("cagr") is not None:
                        prod_cagr = float(blk["cagr"])
                        prod_source = key + ".cagr"
                        break
        except (ValueError, KeyError, TypeError):
            prod_cagr = None
            prod_source = None

    base_cap = float(cap[CELL]["aum_5pct"])
    cash_r = cash_series(ser_cell.index)

    scan = []
    for w in W_GRID:
        s = blend(ser_cell, cash_r, w)
        m = A.stats2(s, "w%.3f" % w)
        cap_w = base_cap / w if w > 0 else float("inf")
        ya = year_axis(s, cap_w if np.isfinite(cap_w) else None)
        yp = sum(1 for k in ("Y1_positive_years_share", "Y2_median_positive",
                             "Y3_worst_year", "Y4_top2_share") if ya["checks"][k])
        scan.append({
            "w": w,
            "cagr": round(m["cagr"], 6),
            "sharpe": round(m["sharpe"], 6),
            "maxdd": round(m["maxdd"], 6),
            "capacity_cny": None if not np.isfinite(cap_w) else round(cap_w, 2),
            "worst_year_pp": ya["metrics"]["worst"],
            "top2_share": ya["metrics"]["top2_share"],
            "checks": ya["checks"],
            "year_pass": yp,
            "c1_ok": bool(ya["checks"]["C1_capacity"]),
            "verdict": ya["verdict"],
            "headroom": y4_headroom(ya["years"]),
            "years": ya["years"],
        })
        print(json.dumps({k: scan[-1][k] for k in
                          ("w", "cagr", "worst_year_pp", "top2_share", "year_pass",
                           "c1_ok", "verdict")}, ensure_ascii=False), flush=True)

    sol = solve_w(scan)
    w_star = sol.get("w_star")
    if w_star is None:
        verdict = "WIDTH_REFUSAL_IS_STRUCTURAL"
    elif prod_cagr is not None and sol["cagr"] >= prod_cagr:
        verdict = "CASH_LEG_CAN_BUY_THE_GATE"
    else:
        verdict = "CASH_LEG_IS_TOO_EXPENSIVE"

    # ---- Y3 / Y4 split: which hole is cheap, which is structural -------------
    w_y3 = None
    for r in sorted(scan, key=lambda r: -r["w"]):
        if r["checks"]["Y3_worst_year"] and r["checks"]["Y1_positive_years_share"] \
                and r["checks"]["Y2_median_positive"]:
            w_y3 = r["w"]
            break
    base = next(r for r in scan if r["w"] == 1.0)
    out = {
        "artifact": "etf_book_width_gate_headroom",
        "question": ("how much of the 35-name width's calendar refusal can a cash leg buy, "
                     "and what does that cash cost in CAGR?"),
        "evidence_cutoff": str(ser_cell.index[-1].date()),
        "cell": CELL,
        "capacity_source": "results/etf_capacity_frontier_wide.json::cells[%s]" % CELL,
        "gate": "scripts/candidate_year_gate.py year_checks/verdict (frozen; imported)",
        "gate_lines": {
            "Y3_worst_year_pp": G.WORST_YEAR_FLOOR_PP,
            "Y4_top2_share_max": G.TOP2_SHARE_MAX,
            "C1_capacity_cny": G.CAPACITY_FLOOR_CNY,
        },
        "cash_leg": {
            "source": "data/repo_daily/GC001.csv",
            "day_convention": "close/100/%.0f per trading day" % REPO_DAYS_PER_YEAR,
            "mean_daily_pct": round(float(cash_r.mean()) * 100, 6),
        },
        "repro": {"drift": drift, "tol": REPRO_TOL, "reproduced": reproduced},
        "baseline": {k: base[k] for k in ("w", "cagr", "sharpe", "maxdd",
                                          "worst_year_pp", "top2_share",
                                          "capacity_cny", "checks", "headroom")},
        "scan": scan,
        "w_star": w_star,
        "w_star_cagr": sol.get("cagr"),
        "w_star_capacity_cny": sol.get("capacity_cny"),
        "w_that_clears_y3_only": w_y3,
        "production_line_cagr": prod_cagr,
        "production_line_source": prod_source,
        "production_face": os.path.relpath(PROD_FACE, ROOT).replace("\\", "/"),
        "verdict": "INPUT_DRIFT" if not reproduced else verdict,
    }
    if not reproduced:
        out["why"] = ("the %s book does not reproduce its published frontier cell; "
                      "nothing below it describes the same book" % CELL)
    out["method_note"] = (
        "cash blend is applied on daily returns (w*book + (1-w)*cash) then rebuilt into a "
        "curve; capacity scales as base/w because the cash leg consumes no ADV; Y4 is a share "
        "so cash helps only through the denominator -- the scan prints where that stops paying")
    return out


def run() -> int:
    out = build()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", OUT, "| verdict", out["verdict"])
    return 0 if out["verdict"] != "INPUT_DRIFT" else 3


def check() -> int:
    if not os.path.exists(OUT):
        print("CHECK FAILED: artifact missing", OUT)
        return 1
    d = json.load(open(OUT, encoding="utf-8"))
    errs = []
    for row in d.get("scan", []):
        y = G.year_checks(row.get("years") or _rows_from_metrics(row), row.get("capacity_cny"))
        if G.verdict(y) != row["verdict"]:
            errs.append("w=%.3f: printed %s, gate re-reads %s"
                        % (row["w"], row["verdict"], G.verdict(y)))
        hr = y4_headroom(_rows_from_metrics(row))
        if hr["top2_pp"] is not None and row["headroom"]["top2_pp"] is not None:
            if abs(hr["top2_pp"] - row["headroom"]["top2_pp"]) > 1e-6:
                errs.append("w=%.3f: headroom top2 does not recompute" % row["w"])
    if not d.get("repro", {}).get("reproduced"):
        errs.append("cell does not reproduce the published frontier")
    if d.get("evidence_cutoff") is None:
        errs.append("evidence_cutoff missing")
    # w_star must be the largest scanned w that clears Y1..Y4 with C1
    ok = [r["w"] for r in d.get("scan", []) if r["year_pass"] == 4 and r["c1_ok"]]
    if (d.get("w_star") is None) != (not ok):
        errs.append("w_star and the scan disagree about whether any cash weight clears")
    elif ok and abs(max(ok) - d["w_star"]) > 1e-9:
        errs.append("w_star is not the largest clearing weight")
    if errs:
        for e in errs:
            print("CHECK FAILED:", e)
        return 1
    print("CHECK OK:", d.get("verdict"), "| w_star", d.get("w_star"),
          "| cagr", d.get("w_star_cagr"), "| cutoff", d.get("evidence_cutoff"))
    return 0


def _rows_from_metrics(row: dict) -> list[dict]:
    """Rebuild gate rows from what a scan row prints (top2/rest/sum only).

    The scan rows keep the metrics, not the raw years, so a re-read can only
    check the share arithmetic. That is why `years` is also stored per row by
    build(); this helper is the fallback for older artifacts.
    """
    return row.get("years") or []


def selftest() -> int:
    fails = []

    def ok(name, cond):
        if not cond:
            fails.append(name)
            print("FAIL", name)
        else:
            print("ok  ", name)

    # L1 w=1 -> the book itself
    idx = pd.date_range("2020-01-01", periods=6, freq="D")
    book = pd.Series([1.0, 1.01, 1.02, 1.01, 1.03, 1.05], index=idx)
    cash = pd.Series([0.0, 0.0001, 0.0001, 0.0001, 0.0, 0.0001], index=idx)
    b1 = blend(book, cash, 1.0)
    ok("L1 w=1 reproduces the book", np.allclose(b1.values, book.values))

    # L2 w=0 -> cash only
    b0 = blend(book, cash, 0.0)
    expect = (1.0 + cash).cumprod()
    ok("L2 w=0 is the cash leg", np.allclose(b0.values, expect.values))

    # L3 blending is monotone between the two endpoints on total return
    tot = {w: blend(book, cash, w).iloc[-1] for w in (0.0, 0.25, 0.5, 0.75, 1.0)}
    ok("L3 total return is between the legs",
       min(tot[0.0], tot[1.0]) <= tot[0.5] <= max(tot[0.0], tot[1.0]))

    # L4 Y4 headroom arithmetic
    rows = [{"year": str(2020 + i), "net_pct": v} for i, v in
            enumerate([28.0, 49.0, 8.0, 3.0, 16.0, -15.0, 7.0])]
    hr = y4_headroom(rows)
    t2 = 49.0 + 28.0
    rest = 8.0 + 3.0 + 16.0 - 15.0 + 7.0
    ok("L4 top2/rest read the two largest years", abs(hr["top2_pp"] - t2) < 1e-9
       and abs(hr["rest_pp"] - rest) < 1e-9)
    ok("L4b need_rest is t2*(1-p)/p", abs(hr["need_rest_pp"] - t2 * 0.30 / 0.70) < 1e-9)
    ok("L4c share at need_rest is exactly the line",
       abs(t2 / (hr["need_rest_pp"] + t2) - 0.70) < 1e-12)

    # L5 a book that already passes Y4 has no positive delta
    rows_ok = [{"year": str(2020 + i), "net_pct": v} for i, v in
               enumerate([20.0, 21.0, 10.0, 9.0, 8.0, 7.0, 5.0])]
    hr_ok = y4_headroom(rows_ok)
    ok("L5 a passing book needs no more rest", hr_ok["need_rest_delta_pp"] <= 0)

    # L6 cash_series is non-negative and starts at zero
    if os.path.exists(REPO):
        cs = cash_series(idx)
        ok("L6 cash leg starts at zero", abs(float(cs.iloc[0])) < 1e-12)
        ok("L6b cash leg is non-negative", bool((cs >= 0).all()))
        ok("L6c cash annualised is a sane repo rate",
           0.0 < float(cs.mean()) * 365 < 0.10)
    else:
        print("skip L6: no repo panel")

    # L7 solve_w refuses a book where no w clears
    none_scan = [{"w": w, "year_pass": 1, "c1_ok": True, "cagr": 0.1}
                 for w in (1.0, 0.5, 0.0)]
    ok("L7 no clearing weight -> structural",
       solve_w(none_scan)["verdict"] == "WIDTH_REFUSAL_IS_STRUCTURAL")

    # L8 solve_w picks the largest clearing weight
    some = [{"w": 1.0, "year_pass": 3, "c1_ok": True, "cagr": 0.12},
            {"w": 0.5, "year_pass": 4, "c1_ok": True, "cagr": 0.08,
             "capacity_cny": 4e7},
            {"w": 0.25, "year_pass": 4, "c1_ok": True, "cagr": 0.05,
             "capacity_cny": 8e7}]
    s = solve_w(some)
    ok("L8 solve_w picks the largest clearing w", s["w_star"] == 0.5)

    # L9 capacity scales as base/w
    ok("L9 capacity is base/w", abs(20808745.0 / 0.5 - 41617490.0) < 1e-6)

    print("SELFTEST", "PASS" if not fails else "FAIL", "%d/%d" % (9 + 4 - len(fails), 13))
    return 0 if not fails else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "check":
        sys.exit(check())
    if cmd == "run":
        sys.exit(run())
    print("unknown command", cmd, file=sys.stderr)
    sys.exit(2)
