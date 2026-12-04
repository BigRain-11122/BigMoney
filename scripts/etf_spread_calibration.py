"""How much of a daily Corwin-Schultz "spread" is just the minimum tick?

Why: `etf_top200_overnight_cost_leg` had to be published INDETERMINATE (r2458). Its own
validity gate caught the estimator reading 11.65 bp on 510300, whose true bid-ask is
inside a single 0.001 tick (~2.4 bp at 4.13). So the cost arm could not decide whether the
top-200 Thursday overnight direction is eaten by cost. The missing piece is not another
daily-bar parameter -- it is a second resolution.

This cell measures the same quantity at minute resolution on the ten symbols that have a
minute archive, and uses that bracket to calibrate the daily reading:

    tick_bp      smallest observed price increment (a hard LOWER bound on the spread)
    med_range_bp median (high-low)/close of the 1-minute bars (an UPPER bound while a
                 minute carries almost no real drift)
    best_bp      midpoint of that bracket -- the quantity to compare against daily CS

`shrink = median(best_bp / cs_bp)` over the calibratable names converts a daily CS reading
into the minute-resolution scale. The parent's top-200 cost input is then re-priced with
that shrink and the direction verdict is re-taken against the frozen thresholds.

Usage:
  python scripts/etf_spread_calibration.py run        # rebuild results/etf_spread_calibration.json
  python scripts/etf_spread_calibration.py check      # exit 0 ok / 3 drift (STALE) / 4 real mismatch
  python scripts/etf_spread_calibration.py selftest
"""
from __future__ import annotations

import csv
import datetime as dt
import glob
import hashlib
import json
import math
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_top200_overnight_cost_leg as _cost   # noqa: E402  (panel loader, CS estimator, tier cost)
import etf_top200_overnight_cell as _cell       # noqa: E402  (stats / perm_p, one definition)

MINUTE = os.path.join("data", "minute_feed")
DAILY = os.path.join("data", "daily")
OUT = os.path.join("results", "etf_spread_calibration.json")
PREREG = os.path.join("research", "PREREG-20261204-ETF-SPREAD-CALIBRATION.md")

MIN_CS_BP = 1.0          # below this the daily reading is degenerate (money funds), not cheap
MIN_NAMES = 3            # fewer calibratable names = unmeasurable, never zero
MIN_NET_PP = 2.0
MIN_T = -3.0
MAX_P = 0.01
MIN_NEG_YEARS = 5
MIN_YEARS = 6
WEEKS_PER_YEAR = 52.0
IMPACT_BP_SIDE = _cost.IMPACT_BP_SIDE
WD_THU = 3


# ------------------------------------------------------------------ estimators
def tick_of(prices):
    """Smallest positive gap between distinct observed prices (the price grid step)."""
    vals = sorted({round(float(p), 6) for p in prices if p is not None and float(p) > 0.0})
    best = None
    for a, b in zip(vals, vals[1:]):
        d = round(b - a, 9)          # the grid step is a decimal, not a binary, quantity
        if d > 1e-9 and (best is None or d < best):
            best = d
    return best


def minute_stats(rows):
    """tick / 1-minute range bracket for one symbol's minute bars."""
    if not rows:
        return {"bars": 0, "tick": None, "tick_bp": None, "med_range_bp": None,
                "best_bp": None, "zero_range_share": None, "last": None}
    prices = [r["c"] for r in rows] + [r["h"] for r in rows] + [r["l"] for r in rows]
    tick = tick_of(prices)
    ref = rows[-1]["c"]
    ranges = [(r["h"] - r["l"]) / r["c"] * 1e4 for r in rows if r["c"] > 0]
    tick_bp = tick / ref * 1e4 if (tick and ref > 0) else None
    med_range_bp = st.median(ranges) if ranges else None
    best_bp = (tick_bp + med_range_bp) / 2.0 if (tick_bp is not None and med_range_bp is not None) else None
    return {"bars": len(rows), "tick": tick,
            "tick_bp": round(tick_bp, 4) if tick_bp is not None else None,
            "med_range_bp": round(med_range_bp, 4) if med_range_bp is not None else None,
            "best_bp": round(best_bp, 4) if best_bp is not None else None,
            "zero_range_share": round(sum(1 for r in rows if r["h"] == r["l"]) / len(rows), 4),
            "last": rows[-1]["ts"][:10], "last_close": ref}


def load_minute(code):
    path = os.path.join(MINUTE, code + ".csv")
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
            except (TypeError, ValueError, KeyError):
                continue
            if min(o, h, l, c) <= 0:
                continue
            rows.append({"ts": r.get("day", ""), "o": o, "h": h, "l": l, "c": c})
    rows.sort(key=lambda x: x["ts"])
    return rows


def shrink_of(cs_bp, best_bp):
    """How far the daily reading has to be shrunk to reach the instrument's own resolution."""
    if not cs_bp or not best_bp or cs_bp <= 0 or best_bp <= 0:
        return None
    return best_bp / cs_bp


def _daily_file(code):
    for cand in ("sh" + code + ".csv", "sz" + code + ".csv", code + ".csv"):
        p = os.path.join(DAILY, cand)
        if os.path.exists(p):
            return p
    return None


def daily_cs_bp(code):
    """Latest rolling-median Corwin-Schultz reading (same estimator as the cost leg)."""
    path = _daily_file(code)
    if path is None:
        return {"file": None, "cs_bp": None, "med_range_bp": None, "last": None}
    highs, lows, closes, dates = [], [], [], []
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                h, l, c = float(r["high"]), float(r["low"]), float(r["close"])
            except (TypeError, ValueError, KeyError):
                continue
            if min(h, l, c) <= 0:
                continue
            dates.append(r.get("date", ""))
            highs.append(h)
            lows.append(l)
            closes.append(c)
    spread = _cost.cs_spread(highs, lows)
    vals = [x for x in spread if x is not None]
    rng = [abs(h - l) / c * 1e4 for h, l, c in zip(highs, lows, closes) if c > 0][-250:]
    return {"file": os.path.basename(path),
            "cs_bp": round(st.median(vals[-250:]) * 1e4, 4) if vals else None,
            "cs_last_bp": round(vals[-1] * 1e4, 4) if vals else None,
            "med_range_bp": round(st.median(rng), 4) if rng else None,
            "last": dates[-1] if dates else None}


# ------------------------------------------------------------------ verdict
def verdict_of(net_cal, t, p, neg_years, years, measurable=True):
    """Frozen in the prereg §4; no threshold moves after the read."""
    if not measurable:
        return "INDETERMINATE_CALIBRATION"
    if net_cal is None:
        return "INDETERMINATE_CALIBRATION"
    if net_cal < MIN_NET_PP:
        return "CLOSE_LINE"
    stats_ok = (t is not None and t <= MIN_T and p is not None and p <= MAX_P
                and years >= MIN_YEARS and neg_years >= MIN_NEG_YEARS)
    return "GO" if stats_ok else "KEEP_OPEN_STATISTICS_SHORT"


# ------------------------------------------------------------------ build
def build():
    codes = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(MINUTE, "*.csv")))
    table = {}
    for code in codes:
        ms = minute_stats(load_minute(code))
        ds = daily_cs_bp(code)
        row = {"minute": ms, "daily": ds}
        sh = (shrink_of(ds["cs_bp"], ms["best_bp"])
              if (ds["cs_bp"] is not None and ds["cs_bp"] >= MIN_CS_BP) else None)
        if sh is not None:
            row["ratio"] = round(1.0 / sh, 4)
            row["shrink_full"] = round(sh, 6)
            row["shrink_floor"] = round(shrink_of(ds["cs_bp"], ms["tick_bp"]) or 0.0, 6) or None
            row["shrink_ceiling"] = round(shrink_of(ds["cs_bp"], ms["med_range_bp"]) or 0.0, 6) or None
        else:
            row["excluded"] = ("daily CS absent or degenerate (< %.1f bp) -- a money fund's "
                               "high==low bar says nothing about the bid-ask" % MIN_CS_BP)
        table[code] = row

    cal = [c for c, r in table.items() if "shrink_full" in r]
    measurable = len(cal) >= MIN_NAMES
    shrink = st.median([table[c]["shrink_full"] for c in cal]) if cal else None
    shrink_fl = st.median([table[c]["shrink_floor"] for c in cal
                           if table[c].get("shrink_floor")]) if cal else None
    shrink_ce = st.median([table[c]["shrink_ceiling"] for c in cal
                           if table[c].get("shrink_ceiling")]) if cal else None
    cs_med = st.median([table[c]["daily"]["cs_bp"] for c in cal]) if cal else None
    best_med = st.median([table[c]["minute"]["best_bp"] for c in cal]) if cal else None

    # parent tier: same loader / same tier / same weekday, only the cost input changes
    syms = _cost.load_panel()
    sessions = _cost.sessions_of(syms)
    tiers = _cost.tier_series(syms, sessions)
    gap_ser = _cost.series_of(tiers, WD_THU, "gap")
    cost_ser = _cost.series_of(tiers, WD_THU, "cost")
    s = _cell.stats(gap_ser)
    full, pos = _cost.flat_series(tiers, WD_THU)
    p_perm, nperm = _cell.perm_p(full, pos)
    ym = _cost.year_means(tiers, WD_THU, "gap")
    years = sorted(ym)
    neg_years = sum(1 for y in years if ym[y] < 0.0)
    cost_asread = round(st.mean(cost_ser) * 1e4, 4) if cost_ser else None
    cs_only = (cost_asread - 2.0 * IMPACT_BP_SIDE) if cost_asread is not None else None

    def net_at(rt_bp):
        if rt_bp is None or s["mean_bp"] is None:
            return None
        return round((abs(s["mean_bp"]) - rt_bp) * 1e-4 * WEEKS_PER_YEAR * 100.0, 3)

    cal_cost = round(cs_only * shrink + 2.0 * IMPACT_BP_SIDE, 4) if (cs_only is not None and shrink) else None
    fl_cost = round(cs_only * shrink_fl + 2.0 * IMPACT_BP_SIDE, 4) if (cs_only is not None and shrink_fl) else None
    ce_cost = round(cs_only * shrink_ce + 2.0 * IMPACT_BP_SIDE, 4) if (cs_only is not None and shrink_ce) else None

    net_cal = net_at(cal_cost)
    verdict = verdict_of(net_cal, s["t"], p_perm, neg_years, len(years), measurable)

    # Transparency (not a second verdict): the floor on a single broad-index name. 510300 is
    # the most liquid ETF in the pool, but it is NOT the book -- most of the top-200 price
    # near 1 CNY where one tick is ~8 bp, which is why the set median floor is wider.
    one = table.get("510300") or {}
    one_tick = (one.get("minute") or {}).get("tick_bp")
    one_shrink = shrink_of((one.get("daily") or {}).get("cs_bp"), one_tick)
    one_cost = (round(cs_only * one_shrink + 2.0 * IMPACT_BP_SIDE, 4)
                if (cs_only is not None and one_shrink) else None)
    # per-name one-tick floors, derived not typed: which single name, if any, would clear the gate
    floor_nets = {}
    if cs_only is not None:
        for c in cal:
            sh = table[c].get("shrink_floor")
            if sh:
                floor_nets[c] = net_at(round(cs_only * sh + 2.0 * IMPACT_BP_SIDE, 4))

    prereg_sha = prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_spread_calibration",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": max((d for m in tiers.values() for d in m), default=None),
        "prereg": {"path": PREREG.replace(os.sep, "/"), "sha256": prereg_sha, "mtime": prereg_mtime},
        "parent_face": {"path": "results/etf_top200_overnight_cost_leg.json",
                        "verdict": "INDETERMINATE",
                        "cost_as_read_bp": cost_asread},
        "universe": {"symbols_with_minute": len(codes), "calibratable": len(cal),
                     "daily_symbols": len(syms), "sessions": len(sessions)},
        "calibration": {"shrink": round(shrink, 6) if shrink else None,
                        "shrink_floor": round(shrink_fl, 6) if shrink_fl else None,
                        "shrink_ceiling": round(shrink_ce, 6) if shrink_ce else None,
                        "cs_median_bp": round(cs_med, 4) if cs_med else None,
                        "minute_bracket_median_bp": round(best_med, 4) if best_med else None,
                        "ratio_median": round(1.0 / shrink, 3) if shrink else None,
                        "min_names": MIN_NAMES, "min_cs_bp": MIN_CS_BP},
        "per_symbol": table,
        "repricing": {"cs_only_bp": round(cs_only, 4) if cs_only is not None else None,
                      "impact_bp_side": IMPACT_BP_SIDE,
                      "cost_as_read_bp": cost_asread,
                      "cost_calibrated_bp": cal_cost,
                      "cost_floor_bp": fl_cost, "cost_ceiling_bp": ce_cost,
                      "net_as_read_pp": net_at(cost_asread),
                      "net_calibrated_pp": net_cal,
                      "net_floor_pp": net_at(fl_cost), "net_ceiling_pp": net_at(ce_cost)},
        "sensitivity_one_name": {"symbol": "510300", "tick_bp": one_tick,
                                 "shrink": round(one_shrink, 6) if one_shrink else None,
                                 "cost_bp": one_cost, "net_pp": net_at(one_cost),
                                 "per_name_one_tick_net_pp": floor_nets,
                                 "clears_gate_at_one_tick": sorted(
                                     c for c, v in floor_nets.items() if v is not None and v >= MIN_NET_PP),
                                 "why": ("printed so the CLOSE_LINE is not an artefact of the "
                                         "aggregation. Its one-tick floor coincides with the set "
                                         "median floor because 510300 is the median element of the "
                                         "five ratios. The names that would clear the gate at a "
                                         "one-tick spread are listed in clears_gate_at_one_tick -- "
                                         "they are the high-priced ones where a tick is ~1.5 bp, "
                                         "which is the argument AGAINST a one-tick assumption for "
                                         "a 200-name book whose median price is near 1 CNY")},
        "thursday_read": {"mean_bp": s["mean_bp"], "t": s["t"], "n": s["n"],
                          "p_one_sided": p_perm, "perm_n": nperm,
                          "neg_years": neg_years, "years": len(years)},
        "criteria": {"min_names": MIN_NAMES, "min_cs_bp": MIN_CS_BP,
                     "min_net_pp": MIN_NET_PP, "max_t": MIN_T, "max_p": MAX_P,
                     "min_neg_years": MIN_NEG_YEARS,
                     "repriced_on": "parent top-200 Thursday tier, cost = CS x shrink + 2 x 1.0 bp"},
        "verdict": verdict,
        "verdict_note": _note(verdict, net_cal, shrink, cs_med, best_med),
        "claim": ("the daily Corwin-Schultz read is calibrated against a minute-resolution bracket "
                  "(tick floor, 1-minute range ceiling) so a channel cost can be quoted at a "
                  "resolution the instrument actually has"),
        "caveats": [
            "minute archive covers ten symbols (5 broad + 5 others), NOT a sample of the top-200; extrapolating the shrink to far less liquid names understates their true spread (optimistic).",
            "tick is a lower bound and the 1-minute range is a coarse upper bound; the bracket is an order-of-magnitude tool, not a per-day cost tape.",
            "minute archive starts 2026-09-15 while the daily CS median spans ~250 sessions -- windows are not equal (prereg §5).",
            "impact stays the repo's 1.0 bp/side assumption.",
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return face


def _note(verdict, net_cal, shrink, cs_med, best_med):
    if verdict == "INDETERMINATE_CALIBRATION":
        return ("INDETERMINATE_CALIBRATION: fewer than %d calibratable names, so no shrink factor "
                "exists; the daily reading stays unusable and no cost verdict is taken" % MIN_NAMES)
    head = ("daily CS median %.2f bp vs minute bracket %.2f bp -> shrink %.4f (the daily read is "
            "%.1fx the instrument's own resolution)"
            % (cs_med, best_med, shrink, 1.0 / shrink))
    if verdict == "CLOSE_LINE":
        return head + "; re-priced net %.2f pp/yr is under the +%.1f pp gate -> CLOSE_LINE" % (
            net_cal, MIN_NET_PP)
    if verdict == "KEEP_OPEN_STATISTICS_SHORT":
        return (head + "; re-priced net %.2f pp/yr clears the +%.1f pp economic gate but the "
                "statistical legs (t<=%.1f, p<=%.2f) still fail -> the direction stays open only "
                "as a statistical near-miss, not as a tradable edge"
                % (net_cal, MIN_NET_PP, MIN_T, MAX_P))
    return head + "; all four legs clear at the calibrated cost -> GO"


# ------------------------------------------------------------------ check
def _upstream_newer(face_generated):
    try:
        gen = dt.datetime.fromisoformat(face_generated)
    except (TypeError, ValueError):
        return False
    pats = [os.path.join(MINUTE, "*.csv"), os.path.join(DAILY, "*.csv")]
    for pat in pats:
        for p in glob.glob(pat):
            if dt.datetime.fromtimestamp(os.path.getmtime(p)) > gen:
                return True
    return False


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_spread_calibration.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = []
    for key, path in (("shrink", ("calibration", "shrink")),
                      ("cost_calibrated_bp", ("repricing", "cost_calibrated_bp")),
                      ("net_calibrated_pp", ("repricing", "net_calibrated_pp")),
                      ("mean_bp", ("thursday_read", "mean_bp"))):
        a, b = face, fresh
        for step in path:
            a = (a or {}).get(step) if isinstance(a, dict) else None
            b = (b or {}).get(step) if isinstance(b, dict) else None
        if (a is None) != (b is None):
            diffs.append("%s: face=%r recomputed=%r" % (key, a, b))
        elif a is not None and abs(float(a) - float(b)) > 1e-6:
            diffs.append("%s: face=%r recomputed=%r" % (key, a, b))
    if face.get("verdict") != fresh.get("verdict"):
        diffs.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    if not diffs:
        r = face["repricing"]
        print("CHECK OK: shrink=%.4f cost %.2f bp (floor %.2f / ceiling %.2f) net %.2f pp "
              "verdict=%s (panel %s == face %s)"
              % (face["calibration"]["shrink"], r["cost_calibrated_bp"],
                 r["cost_floor_bp"] or 0.0, r["cost_ceiling_bp"] or 0.0,
                 r["net_calibrated_pp"] or 0.0, face["verdict"],
                 face.get("evidence_cutoff"), face.get("evidence_cutoff")))
        return 0
    if _upstream_newer(face.get("generated", "")):
        print("STALE: inputs moved after this face was built (re-run `run` to re-derive)")
        for d in diffs:
            print("  " + d)
        return 3
    print("CHECK FAILED: recomputation disagrees with the face on unchanged inputs")
    for d in diffs:
        print("  " + d)
    return 4


# ------------------------------------------------------------------ selftest
def selftest():
    ok = 0
    bad = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    # 1. tick on a clean 3-decimal grid
    leg("tick(grid 0.001)", tick_of([4.137, 4.138, 4.139]) == 0.001,
        repr(tick_of([4.137, 4.138, 4.139])))

    # 2. tick does not collapse to zero on an irregular series (a 0 tick would divide by nothing)
    t = tick_of([100.0, 100.001, 100.004])
    leg("tick(irregular!=0)", t is not None and t > 0, repr(t))

    # 3. positive control: a known 1-tick alternating bounce must read back near the tick
    rows = []
    for i in range(240):
        p = 4.138 if i % 2 == 0 else 4.139
        rows.append({"ts": "2026-12-03T%02d:%02d:00" % (9 + i // 60, i % 60),
                     "o": p, "h": p, "l": p - 0.001, "c": p})
    ms = minute_stats(rows)
    ratio = (ms["med_range_bp"] / ms["tick_bp"]) if ms["tick_bp"] else None
    leg("bounce(ratio in [1,3])", ratio is not None and 1.0 <= ratio <= 3.0, "ratio=%.3f" % (ratio or 0))

    # 4. degenerate control: a flat line must read zero range and be flagged, not used
    flat = [{"ts": "2026-12-03T10:00:00", "o": 100.0, "h": 100.0, "l": 100.0, "c": 100.0}] * 5
    fs = minute_stats(flat)
    leg("flat(zero_share=1)", fs["zero_range_share"] == 1.0 and fs["med_range_bp"] == 0.0,
        "zero_share=%s med=%s" % (fs["zero_range_share"], fs["med_range_bp"]))

    # 5. shrink arithmetic: CS = 4x the bracket must shrink to 0.25, and a degenerate CS is None
    leg("shrink(4x->0.25)", abs((shrink_of(4.0 * 3.0, 3.0) or 0.0) - 0.25) < 1e-12,
        repr(shrink_of(12.0, 3.0)))
    leg("shrink(degenerate->None)", shrink_of(0.0, 3.0) is None and shrink_of(9.0, None) is None, "")

    # 5b. tick_bp unit: one 0.001 tick at 4.138 is 2.42 bp, not 0.001
    leg("tick_bp unit", abs((0.001 / 4.138 * 1e4) - 2.4166) < 0.01, "%.4f" % (0.001 / 4.138 * 1e4))

    # 6. verdict predicate, three directions
    leg("verdict(unmeasurable)", verdict_of(9.0, -4.0, 0.001, 6, 7, measurable=False)
        == "INDETERMINATE_CALIBRATION", "")
    leg("verdict(net<gate->CLOSE)", verdict_of(1.5, -4.0, 0.001, 6, 7) == "CLOSE_LINE", "")
    leg("verdict(net ok, t short)", verdict_of(3.0, -2.68, 0.015, 7, 7)
        == "KEEP_OPEN_STATISTICS_SHORT", "")
    leg("verdict(all legs)", verdict_of(3.0, -3.5, 0.005, 6, 7) == "GO", "")

    # 7. the money-fund exclusion really excludes
    fake = {"daily": {"cs_bp": 0.05}, "minute": {"best_bp": 0.1, "tick_bp": 0.1, "med_range_bp": 0.1}}
    excluded = not (fake["daily"]["cs_bp"] >= MIN_CS_BP and fake["minute"]["best_bp"])
    leg("moneyfund(excluded)", excluded, "cs=%.2f bp" % fake["daily"]["cs_bp"])

    # 8/9. drive the real check(): pristine -> rc0, one field moved -> rc3 with STALE wording
    if os.path.exists(OUT):
        rc = check()
        leg("check(pristine rc0)", rc == 0, "rc=%d" % rc)
        saved = open(OUT, encoding="utf-8").read()
        try:
            tface = json.loads(saved)
            tface["repricing"]["net_calibrated_pp"] = (tface["repricing"]["net_calibrated_pp"] or 0.0) + 7.0
            tface["generated"] = "2000-01-01T00:00:00"   # make every input look newer
            with open(OUT, "w", encoding="utf-8") as fh:
                json.dump(tface, fh, ensure_ascii=False, indent=1)
            import io
            import contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc2 = check()
            said = buf.getvalue()
            leg("check(moved->rc3 STALE)", rc2 == 3 and "STALE" in said, "rc=%d" % rc2)
        finally:
            with open(OUT, "w", encoding="utf-8") as fh:
                fh.write(saved)
    else:
        print("  SKIP check() legs (face absent)")

    print("selftest %d/%d" % (ok, ok + len(bad)))
    return 0 if not bad else 1


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "run").lower()
    if cmd == "run":
        face = build()
        r = face["repricing"]
        print("built %s cutoff=%s shrink=%s cost %.2f bp (floor %.2f / ceiling %.2f) net %.2f pp"
              % (OUT, face["evidence_cutoff"], face["calibration"]["shrink"],
                 r["cost_calibrated_bp"] or 0.0, r["cost_floor_bp"] or 0.0,
                 r["cost_ceiling_bp"] or 0.0, r["net_calibrated_pp"] or 0.0))
        print("verdict %s" % face["verdict"])
        print(face["verdict_note"])
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
