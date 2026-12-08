# -*- coding: utf-8 -*-
"""ETF book: how many years of its record does one year carry? (leave-one-year-out)

Question this face answers, in one line:
    the book prints 11.37% CAGR over 6.93 years; if any single year had not
    happened, what would the book's CAGR be -- and how much lands on 2025?

Ruler (stated up front so nobody compares it to the wrong thing):
    * CAGR / leave-one-out weights come from the tearsheet's own calendar-year
      returns compounded multiplicatively.  Year lengths are the actual trading
      spans between first_bar, each year boundary and evidence_cutoff, so the
      identity  (1+cagr)^total_years == product(1+r_y)  holds to float noise.
    * The "annual" Sharpe printed here is mean/std over 7 yearly observations.
      It is a different ruler from the daily Sharpe 1.121 in the tearsheet and
      is never compared to it.
    * Every number is a re-reading of published faces; nothing is re-simulated.

Verdict rule (pinned before the numbers are read):
    RECORD_RESTS_ON_ONE_YEAR  if dropping the best year leaves CAGR < 50% of
                              the full CAGR
    RECORD_SPREAD_ACROSS_YEARS otherwise
    Plus one arm: the best year replaced by the median of the other years
    (keeps the sample length, answers "what if the best year was an ordinary one").

Exit codes: 0 ok / 3 STALE (upstream year table moved, this face must be rebuilt)
            4 upstream tie broken (calendar years do not compound to the headline)
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEARSHEET = ROOT / "results" / "etf_book_tearsheet.json"
FACE = ROOT / "results" / "etf_book_year_leave_one_out.json"
TOOL = "etf_book_year_leave_one_out"
TIE_TOL = 5e-4          # 0.05 pp between compounded years and the headline CAGR
NDIG = 12


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _digest(payload: dict) -> str:
    return hashlib.sha256(_canon(payload).encode("utf-8")).hexdigest()[:16]


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def year_span(year: int, first_bar: date, cutoff: date) -> tuple[date, date]:
    start = max(date(year, 1, 1), first_bar)
    end = min(date(year, 12, 31), cutoff)
    return start, end


def _span_years(start: date, end: date) -> float:
    return ((end - start).days + 1) / 365.25


def build_face(ts: dict) -> dict:
    """Pure function: tearsheet dict -> face dict (no I/O)."""
    cal = {int(k): float(v) for k, v in ts["calendar_years"].items()}
    cal_ew = {int(k): float(v) for k, v in ts.get("calendar_years_ew", {}).items()}
    first_bar = _d(ts["first_bar"])
    cutoff = _d(ts["evidence_cutoff"])
    headline_cagr = float(ts["book"]["cagr"])
    headline_years = float(ts["book"]["years"])

    rows, total_years, product = [], 0.0, 1.0
    for y in sorted(cal):
        start, end = year_span(y, first_bar, cutoff)
        frac = _span_years(start, end)
        r = cal[y]
        rows.append({
            "year": y,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "years_frac": round(frac, 9),
            "book": r,
            "ew": cal_ew.get(y),
            "beat_ew": (cal_ew.get(y) is not None and r > cal_ew[y]),
        })
        total_years += frac
        product *= (1.0 + r)

    cagr = product ** (1.0 / total_years) - 1.0
    tie = abs(cagr - headline_cagr) <= TIE_TOL

    # leave-one-year-out
    loyo = []
    for row in rows:
        r, frac = row["book"], row["years_frac"]
        remain_years = total_years - frac
        if remain_years <= 0:
            cagr_wo = float("nan")
        else:
            cagr_wo = (product / (1.0 + r)) ** (1.0 / remain_years) - 1.0
        loyo.append({
            "year": row["year"],
            "cagr_without": round(cagr_wo, NDIG),
            "cost_of_the_year_pp": round(cagr - cagr_wo, NDIG),
            "weight_in_log_return": round(math.log1p(r) / math.log1p(product - 1.0), NDIG)
            if product > 1 else None,
        })

    best = max(rows, key=lambda x: x["book"])
    worst = min(rows, key=lambda x: x["book"])
    others = sorted(x["book"] for x in rows if x["year"] != best["year"])
    med = statistics.median(others)
    product_med_sub = product / (1.0 + best["book"]) * (1.0 + med)
    cagr_med_sub = product_med_sub ** (1.0 / total_years) - 1.0

    cagr_wo_best = next(x["cagr_without"] for x in loyo if x["year"] == best["year"])
    verdict = ("RECORD_RESTS_ON_ONE_YEAR"
               if cagr_wo_best < 0.5 * cagr else "RECORD_SPREAD_ACROSS_YEARS")

    yearly = [x["book"] for x in rows if x["years_frac"] > 0.9]
    ann_vol = statistics.pstdev(yearly) if len(yearly) > 1 else float("nan")
    ann_sharpe = (statistics.fmean(yearly) / ann_vol) if ann_vol else float("nan")

    beat_n = sum(1 for x in rows if x["beat_ew"])
    inputs_payload = {
        "evidence_cutoff": ts["evidence_cutoff"],
        "first_bar": ts["first_bar"],
        "bars": ts["bars"],
        "book_cagr": headline_cagr,
        "book_years": headline_years,
        "calendar_years": ts["calendar_years"],
        "calendar_years_ew": ts.get("calendar_years_ew", {}),
    }

    face = {
        "tool": TOOL,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": ts["evidence_cutoff"],
        "inputs": {
            "tearsheet": "results/etf_book_tearsheet.json",
            "digest": _digest(inputs_payload),
            "payload": inputs_payload,
        },
        "years_table": rows,
        "total": {
            "years": round(total_years, 9),
            "headline_years": headline_years,
            "product": round(product, 12),
            "cagr_from_years": round(cagr, NDIG),
            "headline_cagr": headline_cagr,
            "tie_pp": round((cagr - headline_cagr) * 100.0, 6),
            "ties_headline": tie,
        },
        "loyo": loyo,
        "arms": {
            "best_year": best["year"],
            "best_year_return": best["book"],
            "cagr_without_best": round(cagr_wo_best, NDIG),
            "cost_of_best_pp": round(cagr - cagr_wo_best, NDIG),
            "median_of_other_years": round(med, NDIG),
            "cagr_best_replaced_by_median": round(cagr_med_sub, NDIG),
            "worst_year": worst["year"],
            "worst_year_return": worst["book"],
        },
        "annual_ruler": {
            "n_full_years": len(yearly),
            "mean": round(statistics.fmean(yearly), NDIG),
            "pstdev": round(ann_vol, NDIG),
            "sharpe_of_yearly_observations": round(ann_sharpe, 6),
            "note": "different ruler from the daily Sharpe 1.121; never compare the two",
        },
        "beat_ew": {"years": len(rows), "book_beats_ew": beat_n},
        "verdict": verdict,
    }
    return face


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cmd_build() -> int:
    ts = _load(TEARSHEET)
    face = build_face(ts)
    FACE.write_text(json.dumps(face, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"WROTE {FACE.relative_to(ROOT)}")
    print(f"  cagr_from_years={face['total']['cagr_from_years']:.4%} "
          f"headline={face['total']['headline_cagr']:.4%} tie={face['total']['ties_headline']}")
    print(f"  best={face['arms']['best_year']} ({face['arms']['best_year_return']:.2%}) "
          f"cagr_without_best={face['arms']['cagr_without_best']:.4%} "
          f"cost={face['arms']['cost_of_best_pp']*100:.2f}pp")
    print(f"  beat_ew={face['beat_ew']['book_beats_ew']}/{face['beat_ew']['years']} "
          f"verdict={face['verdict']}")
    return 0 if face["total"]["ties_headline"] else 4


def cmd_check() -> int:
    if not FACE.exists():
        print("MISSING face; run build")
        return 3
    old = _load(FACE)
    ts = _load(TEARSHEET)
    fresh = build_face(ts)
    if old.get("inputs", {}).get("digest") != fresh["inputs"]["digest"]:
        print(f"STALE: upstream year table moved "
              f"({old.get('inputs',{}).get('digest')} -> {fresh['inputs']['digest']}); run build")
        return 3
    problems = []

    def cmp(label, a, b, tol=1e-9):
        if isinstance(a, float) and isinstance(b, float):
            if math.isnan(a) and math.isnan(b):
                return
            if abs(a - b) > tol:
                problems.append(f"{label}: {a!r} != {b!r}")
        elif a != b:
            problems.append(f"{label}: {a!r} != {b!r}")

    cmp("verdict", old.get("verdict"), fresh["verdict"])
    cmp("total.cagr_from_years", old["total"]["cagr_from_years"], fresh["total"]["cagr_from_years"])
    cmp("total.ties_headline", old["total"]["ties_headline"], fresh["total"]["ties_headline"])
    cmp("arms.cagr_without_best", old["arms"]["cagr_without_best"], fresh["arms"]["cagr_without_best"])
    cmp("arms.cagr_best_replaced_by_median",
        old["arms"]["cagr_best_replaced_by_median"], fresh["arms"]["cagr_best_replaced_by_median"])
    if len(old.get("loyo", [])) != len(fresh["loyo"]):
        problems.append("loyo row count changed")
    else:
        for a, b in zip(old["loyo"], fresh["loyo"]):
            cmp(f"loyo[{a['year']}].cagr_without", a["cagr_without"], b["cagr_without"])
    if old.get("beat_ew") != fresh["beat_ew"]:
        problems.append(f"beat_ew {old.get('beat_ew')} != {fresh['beat_ew']}")
    if not fresh["total"]["ties_headline"]:
        problems.append("years do not compound to the headline CAGR (tie broken)")
    if problems:
        print("CHECK FAILED")
        for p in problems:
            print("  -", p)
        return 4
    print(f"CHECK OK verdict={fresh['verdict']} "
          f"cagr={fresh['total']['cagr_from_years']:.4%} "
          f"cagr_wo_best={fresh['arms']['cagr_without_best']:.4%}")
    return 0


# --------------------------------------------------------------------------- #
# selftest: every leg states the counter-example it must catch
# --------------------------------------------------------------------------- #
def _mk_ts(years: dict, ew: dict | None = None, first="2020-01-03", cutoff="2026-12-08",
           cagr=None, yrs=None, bars=1679):
    ys = sorted(years)
    start = _d(first)
    end = _d(cutoff)
    total = 0.0
    prod = 1.0
    for y in ys:
        s, e = year_span(y, start, end)
        total += _span_years(s, e)
        prod *= 1.0 + years[y]
    return {
        "evidence_cutoff": cutoff,
        "first_bar": first,
        "bars": bars,
        "calendar_years": {str(k): v for k, v in years.items()},
        "calendar_years_ew": {str(k): v for k, v in (ew or {}).items()},
        "book": {"cagr": cagr if cagr is not None else prod ** (1.0 / total) - 1.0,
                 "years": yrs if yrs is not None else total},
    }


def selftest() -> int:
    legs, fails = 0, []

    def leg(name, cond, detail=""):
        nonlocal legs
        legs += 1
        if not cond:
            fails.append(f"{name} {detail}")

    real = build_face(_load(TEARSHEET))
    legs += 1
    if not real["total"]["ties_headline"]:
        fails.append(f"real_face_ties_headline tie_pp={real['total']['tie_pp']}")

    # L: multiplicative identity on real data
    prod = real["total"]["product"]
    cagr, yrs = real["total"]["cagr_from_years"], real["total"]["years"]
    leg("compound_identity", abs((1 + cagr) ** yrs - prod) < 1e-9, f"{(1+cagr)**yrs!r} vs {prod!r}")

    # L: leave-one-out identity.  Convention: a calendar year's return is one
    # link; its span only weights the CAGR denominator, so removing year y must
    # satisfy  (1+cagr_wo)^(yrs-frac) * (1+r_y) == product  exactly.
    by_year = {row["year"]: row for row in real["years_table"]}
    for row in real["loyo"]:
        y = row["year"]
        frac = by_year[y]["years_frac"]
        r = by_year[y]["book"]
        lhs = (1 + row["cagr_without"]) ** (yrs - frac) * (1 + r)
        leg(f"loyo_identity_{y}", abs(lhs - (1 + cagr) ** yrs) < 1e-8, f"{lhs!r}")

    # L: dropping the best year must lower CAGR; dropping the worst must raise it
    best = real["arms"]["best_year"]
    worst = real["arms"]["worst_year"]
    cwo = {r["year"]: r["cagr_without"] for r in real["loyo"]}
    leg("best_year_costs_cagr", cwo[best] < cagr, f"{cwo[best]!r} !< {cagr!r}")
    leg("worst_year_pays_cagr", cwo[worst] > cagr, f"{cwo[worst]!r} !> {cagr!r}")

    # L: year spans must add up to the headline years
    leg("spans_sum_to_years", abs(real["total"]["years"] - real["total"]["headline_years"]) < 0.02,
        f"{real['total']['years']!r} vs {real['total']['headline_years']!r}")

    # L: one-year-carried synthetic record must flip the verdict
    one = _mk_ts({2019: 0.02, 2020: 0.02, 2021: 0.02, 2022: 0.30, 2023: 0.02, 2024: 0.01},
                 first="2019-01-02", cutoff="2024-12-31")
    f1 = build_face(one)
    leg("verdict_flags_one_year", f1["verdict"] == "RECORD_RESTS_ON_ONE_YEAR", f1["verdict"])

    # L: flat record must read as spread (negative control for the verdict rule)
    flat = _mk_ts({2019: 0.06, 2020: 0.07, 2021: 0.05, 2022: 0.08, 2023: 0.06},
                  first="2019-01-02", cutoff="2023-12-29")
    f2 = build_face(flat)
    leg("verdict_flat_is_spread", f2["verdict"] == "RECORD_SPREAD_ACROSS_YEARS", f2["verdict"])

    # L: crossing the 50% line flips the verdict (boundary leg)
    just_above = _mk_ts({2019: 0.01, 2020: 0.01, 2021: 0.40, 2022: 0.01},
                        first="2019-01-02", cutoff="2022-12-30")
    f3 = build_face(just_above)
    leg("verdict_boundary_is_half", f3["verdict"] == "RECORD_RESTS_ON_ONE_YEAR", f3["verdict"])

    # L: digest must move when a single year moves by 1e-6 (STALE detection unit)
    a = _mk_ts({2019: 0.05, 2020: 0.06}, first="2019-01-02", cutoff="2020-12-31")
    b = _mk_ts({2019: 0.05, 2020: 0.060001}, first="2019-01-02", cutoff="2020-12-31")
    da = build_face(a)["inputs"]["digest"]
    db = build_face(b)["inputs"]["digest"]
    leg("digest_moves_on_tiny_change", da != db, f"{da} == {db}")

    # L: same payload twice -> identical digest (no clock in the digest)
    dc = build_face(a)["inputs"]["digest"]
    leg("digest_is_stable", da == dc, f"{da} != {dc}")

    # L: tie gate must reject a headline CAGR off by 1pp
    c = _mk_ts({2019: 0.05, 2020: 0.06}, first="2019-01-02", cutoff="2020-12-31",
               cagr=build_face(a)["total"]["cagr_from_years"] + 0.01)
    f4 = build_face(c)
    leg("tie_gate_rejects_1pp", f4["total"]["ties_headline"] is False, str(f4["total"]["tie_pp"]))

    # L: beats-EW arithmetic on a synthetic pair
    e = _mk_ts({2019: 0.05, 2020: 0.06}, ew={2019: 0.04, 2020: 0.07},
               first="2019-01-02", cutoff="2020-12-31")
    f5 = build_face(e)
    leg("beat_ew_count", f5["beat_ew"]["book_beats_ew"] == 1, str(f5["beat_ew"]))

    # L: no NaN/inf anywhere in the published numbers
    def finite(o):
        if isinstance(o, float):
            return math.isfinite(o)
        if isinstance(o, dict):
            return all(finite(v) for v in o.values())
        if isinstance(o, list):
            return all(finite(v) for v in o)
        return True
    leg("all_numbers_finite", finite({k: v for k, v in real.items() if k != "inputs"}))

    print(f"selftest: {legs - len(fails)}/{legs} PASS")
    for f in fails:
        print("  FAIL", f)
    return 0 if not fails else 1


def main(argv) -> int:
    if "--selftest" in argv:
        return selftest()
    if "check" in argv:
        return cmd_check()
    return cmd_build()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
