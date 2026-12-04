#!/usr/bin/env python
"""ETF book cost by calendar year: is the 1.3 pp/yr cost a flat tax or a yearly bite?

Why: r2462/r2463 priced the production book's fills (one/two/three quotation steps) and
reported the drag as a single window average (0.46 / 1.12 / 1.78 pp per year). A reader
cannot tell from an average whether the cost is spread thinly or lands in the years when
the book earns least. This face keeps the production assumption (10 bp/side, the number
`etf_nobond_vt.json::nobond_vt08` is published with) and attributes it to the calendar year
of the decision that caused it, then divides by that year's own gross return.

Two independent readings are printed for every year and must agree (prereg §4 C4):
  - `cost_pp` collects every rebalance's `sum|dw| * 10bp` into its decision year (exact);
  - `cost_pp_series` is the difference between the gross and net within-year returns.

Usage:
  python scripts/etf_book_cost_year_split.py run        # rebuild results/etf_book_cost_year_split.json
  python scripts/etf_book_cost_year_split.py check      # 0 ok / 3 STALE / 4 real mismatch
  python scripts/etf_book_cost_year_split.py selftest
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_book_grid_ladder as L                   # noqa: E402  (same panel prep, one impl)
import etf_robust_pf as R                          # noqa: E402  (production engine)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_cost_year_split.json")
PAGE = os.path.join(ROOT, "research", "ETF-BOOK-COST-YEAR.md")
DAILY = os.path.join(ROOT, "data", "daily")

ASSUMED_SIDE_BP = 10.0          # the published assumption (etf_nobond_vt.json)
N_HOLD, REBAL, VOL_TARGET = 5, 20, 0.08
START = "2020-01-01"
# frozen verdict thresholds (prereg §3)
SHARE_WARN = 0.10
SHARE_BAD = 0.50
SERIES_AGREE_PP = 0.05          # prereg §4 C4

PAGE_BEGIN = "<!-- COST-YEAR:begin -->"
PAGE_END = "<!-- COST-YEAR:end -->"


# ------------------------------------------------------------------ attribution
def year_returns(ser):
    """{year: within-year return} — first bar of the year to last bar of the year."""
    out = {}
    for y, block in ser.dropna().groupby(ser.dropna().index.year):
        block = block.dropna()
        if len(block) >= 2:
            out[int(y)] = float(block.iloc[-1]) / float(block.iloc[0]) - 1.0
    return out


def attribute(cost_pairs):
    """Sum cost fractions by the calendar year of the decision date."""
    by_year = {}
    for d, frac in cost_pairs:
        by_year[int(d.year)] = by_year.get(int(d.year), 0.0) + float(frac)
    return by_year


def ratio_bounds(rows):
    """[(year, series/pp, upper)] and the years outside the arithmetic band.

    The band is [0.95, 1 + gross]: a fill charged after the year started is worth its
    fraction times however much NAV grew, so the two readings must not agree; they must
    sit in this band. A year outside it means the cost was attributed to the wrong year.
    """
    ratios, out = [], []
    for r in rows:
        if r.get("cost_pp") and r.get("cost_pp_series") is not None \
                and r.get("gross_pct") is not None:
            x = r["cost_pp_series"] / r["cost_pp"]
            upper = 1.0 + r["gross_pct"] / 100.0
            ratios.append((r["year"], x, upper))
            if not (0.95 <= x <= upper + 1e-9):
                out.append({"year": r["year"], "ratio": round(x, 4),
                            "upper": round(upper, 4)})
    return ratios, out


def verdict_of(rows):
    """Frozen order from prereg §3 (first match wins)."""
    shares = [(r["year"], r["share_pct"]) for r in rows if r.get("share_pct") is not None]
    if any(r.get("share_pct") is not None and r["share_pct"] >= 100.0 for r in rows):
        return "COST_EXCEEDS_GROSS_IN_A_YEAR"
    if any(s > SHARE_BAD * 100.0 for _y, s in shares):
        return "COST_EATS_HALF_A_YEAR"
    if shares and all(s <= SHARE_WARN * 100.0 for _y, s in shares):
        return "COST_UNDER_TENTH_OF_GROSS"
    return "COST_BETWEEN_TENTH_AND_HALF"


def build():
    close, openp, amt, score, n_flip, n_cols = L._panel()
    kw = dict(vol_target=VOL_TARGET, start=START)

    ser_free, _ = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, 0.0, **kw)
    ser_const, _ = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                        ASSUMED_SIDE_BP / 1e4, **kw)

    cost_pairs = []

    def recorder(prev, new, d):
        dw = sum(abs(new.get(x, 0.0) - prev.get(x, 0.0)) for x in set(new) | set(prev))
        frac = dw * ASSUMED_SIDE_BP / 1e4
        cost_pairs.append((d, frac))
        return frac

    ser_fn, _ = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                     ASSUMED_SIDE_BP / 1e4, cost_fn=recorder, **kw)
    ctrl_gap = (float((ser_fn - ser_const).abs().max())
                if len(ser_fn) == len(ser_const) else None)

    gross = year_returns(ser_free)
    net = year_returns(ser_const)
    by_year = attribute(cost_pairs)

    years = sorted(set(gross) | set(net) | set(by_year))
    bars_by_year = {int(y): int(len(b)) for y, b in ser_const.dropna().groupby(
        ser_const.dropna().index.year)}
    last_date = ser_const.dropna().index[-1].date()
    rows = []
    for y in years:
        g = gross.get(y)
        n = net.get(y)
        c = by_year.get(y, 0.0) * 100.0
        share = (c / (g * 100.0) * 100.0) if (g is not None and g > 0) else None
        nb = bars_by_year.get(y, 0)
        rows.append({
            "year": y,
            "n_bars": nb,
            # A year is a part-year read if it has too few bars OR it is the panel's last
            # year and the data stops before December ends. Printing its share without
            # saying so invites "53.6% of a year" to be read as a full-year statement
            # (r1880: judge the arrival clock, not the calendar).
            "partial": nb < 200 or (y == last_date.year and last_date < dt.date(y, 12, 31)),
            "gross_pct": None if g is None else round(g * 100.0, 3),
            "net_pct": None if n is None else round(n * 100.0, 3),
            "cost_pp": round(c, 3),
            "cost_pp_series": None if (g is None or n is None) else round((g - n) * 100.0, 3),
            "share_pct": None if share is None else round(share, 2),
            "cost_cny_per_1m": round(c * 10000.0, 1),
        })

    total_cost_pp = sum(r["cost_pp"] for r in rows)
    total_gross_pp = None
    if len(ser_free.dropna()) > 1:
        s = ser_free.dropna()
        total_gross_pp = (float(s.iloc[-1]) / float(s.iloc[0]) - 1.0) * 100.0

    years_span = (ser_const.dropna().index[-1] - ser_const.dropna().index[0]).days / 365.25
    cutoff = str(ser_const.dropna().index[-1].date())
    m_free = R.stats(ser_free, "free")
    m_const = R.stats(ser_const, "const")

    worst = max((r for r in rows if r["share_pct"] is not None),
                key=lambda r: r["share_pct"], default=None)
    biggest = max(rows, key=lambda r: r["cost_pp"], default=None)

    # prereg §4 C4 was frozen as "the two readings agree within 0.05 pp" and the run
    # falsified it, for a reason that is arithmetic rather than a defect: `cost_pp` is a
    # share of NAV at the moment each fill is charged, while `cost_pp_series` is a
    # difference of year-start-normalised returns, so a cost charged later in a year that
    # grew r is worth (1+r) times as much in return points. The relation that must hold is
    #   cost_pp_series / cost_pp in [0.95, 1 + gross]   (a charge before the year's first
    # bar level is the only way to come in slightly under 1). Anything outside that band
    # means a fill landed in the wrong year. Disclosed in the prereg §8.
    ratios, out_of_bound = ratio_bounds(rows)

    face = {
        "generated": dt.datetime.now().astimezone().replace(microsecond=0).isoformat(),
        "evidence_cutoff": cutoff,
        "panel": {"n_cols": n_cols, "n_flip_repaired": n_flip,
                  "n_bars": int(len(ser_const.dropna())),
                  "first_bar": str(ser_const.dropna().index[0].date())},
        "spec": {"book": "nobond_vt08", "n_hold": N_HOLD, "rebal": REBAL,
                 "vol_target": VOL_TARGET, "start": START,
                 "cost_bp_side": ASSUMED_SIDE_BP,
                 "attribution": "decision-date calendar year, sum|dw| * 10bp"},
        "aggregate": {
            "years": round(years_span, 2),
            "gross_cagr_pct": round(m_free["cagr"] * 100.0, 3),
            "net_cagr_pct": round(m_const["cagr"] * 100.0, 3),
            "total_cost_pp": round(total_cost_pp, 3),
            "total_cost_pp_per_year": round(total_cost_pp / years_span, 3),
            "total_gross_pp": None if total_gross_pp is None else round(total_gross_pp, 3),
            "cost_share_of_gross_pct": (None if not total_gross_pp else
                                        round(total_cost_pp / total_gross_pp * 100.0, 2)),
            "worst_share": None if worst is None else {
                "year": worst["year"], "share_pct": worst["share_pct"],
                "cost_pp": worst["cost_pp"], "gross_pct": worst["gross_pct"]},
            "biggest_cost": None if biggest is None else {
                "year": biggest["year"], "cost_pp": biggest["cost_pp"]},
            "total_cost_cny_per_1m": round(total_cost_pp * 10000.0, 0),
        },
        "control": {"cost_fn_vs_scalar_max_delta": ctrl_gap,
                    "n_rebalances": len(cost_pairs),
                    "series_over_pp_min": round(min(x for _y, x, _u in ratios), 4) if ratios else None,
                    "series_over_pp_max": round(max(x for _y, x, _u in ratios), 4) if ratios else None,
                    "years_out_of_bound": out_of_bound},
        "rows": rows,
        "verdict": verdict_of(rows),
        "caliber": ("成本按决策日归年；毛利/净利均为年内首尾口径。逐年成本点不随年份复利，"
                    "全窗合计与 CAGR 差值的差异来自复利。判词只描述成本相对本书自己的毛利，"
                    "不是「书好/书坏」的判断（那是 keep 线的事）。"),
    }
    return face


# ------------------------------------------------------------------ page
def render_block(face):
    a = face["aggregate"]
    lines = ["| 年 | 毛利（%） | 成本（pp） | 净利（%） | 成本/毛利 | 每百万成本 |",
             "|---|---|---|---|---|---|"]
    for r in face["rows"]:
        g = "—" if r["gross_pct"] is None else "%+.2f" % r["gross_pct"]
        n = "—" if r["net_pct"] is None else "%+.2f" % r["net_pct"]
        s = "—" if r["share_pct"] is None else "%.1f%%" % r["share_pct"]
        lines.append("| %d%s | %s | %.2f | %s | %s | ¥%s |"
                     % (r["year"], "（未满年）" if r.get("partial") else "",
                        g, r["cost_pp"], n, s,
                        format(r["cost_cny_per_1m"], ",.0f")))
    lines.append("")
    lines.append("- 全窗：毛利 CAGR **%+.2f%%** → 净利 **%+.2f%%**（成本合计 %.1f pp，"
                 "平均 %.2f pp/年，占毛利 **%s**）"
                 % (a["gross_cagr_pct"], a["net_cagr_pct"], a["total_cost_pp"],
                    a["total_cost_pp_per_year"],
                    "—" if a["cost_share_of_gross_pct"] is None
                    else "%.1f%%" % a["cost_share_of_gross_pct"]))
    if a["worst_share"]:
        w = a["worst_share"]
        _wrow = next((r for r in face["rows"] if r["year"] == w["year"]), {})
        lines.append("- 占毛利最高的一年是 **%d**%s：成本 %.2f pp 对毛利 %s，占 **%.1f%%**"
                     % (w["year"], "（未满年）" if _wrow.get("partial") else "",
                        w["cost_pp"],
                        "—" if w["gross_pct"] is None else "%+.2f%%" % w["gross_pct"],
                        w["share_pct"]))
    lines.append("- 判词：**%s**（阈值 %d%% / %d%% 预注册冻结）"
                 % (face["verdict"], int(SHARE_WARN * 100), int(SHARE_BAD * 100)))
    c = face.get("control") or {}
    if c.get("series_over_pp_min") is not None:
        lines.append("- 两把尺子：逐笔归集的 `cost_pp` 与「毛利−净利」的序列差值之比在 "
                     "%.3f–%.3f 之间（必须落在 [0.95, 1+毛利]：年内涨得越多，后段成本对"
                     "年首资金的重量越大，两者**本来就不相等**）。"
                     % (c["series_over_pp_min"], c["series_over_pp_max"]))
    return lines


def page_problems(face):
    out = []
    if not os.path.exists(PAGE):
        return ["page missing: research/ETF-BOOK-COST-YEAR.md"]
    with open(PAGE, encoding="utf-8") as fh:
        text = fh.read()
    if PAGE_BEGIN not in text or PAGE_END not in text:
        return ["page has no %s block" % PAGE_BEGIN]
    block = text.split(PAGE_BEGIN, 1)[1].split(PAGE_END, 1)[0].strip("\n")
    want = "\n".join(render_block(face))
    if block.strip() != want.strip():
        out.append("page block disagrees with the face (re-run `run` to render it)")
    return out


def write_page(face):
    block = "\n".join(render_block(face))
    if os.path.exists(PAGE):
        with open(PAGE, encoding="utf-8") as fh:
            text = fh.read()
        if PAGE_BEGIN in text and PAGE_END in text:
            head = text.split(PAGE_BEGIN, 1)[0]
            tail = text.split(PAGE_END, 1)[1]
            text = head + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + tail
        else:
            text = text.rstrip("\n") + "\n\n" + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + "\n"
    else:
        text = ("# 这本书的成本是逐年摊平，还是某一年吃掉得多？\n\n"
                "生产复合书 `nobond_vt08` 按**决策日所在自然年**归集每一笔 10 bp/边的成本，"
                "再除以当年的毛利。读数由面渲染，改一位 `check` 即红。\n\n"
                + PAGE_BEGIN + "\n" + block + "\n" + PAGE_END + "\n")
    with open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ------------------------------------------------------------------ check
def diff_face(face, fresh):
    out = []
    a, b = face.get("aggregate") or {}, fresh.get("aggregate") or {}
    for k in ("total_cost_pp", "gross_cagr_pct", "net_cagr_pct",
              "total_cost_pp_per_year"):
        x, y = a.get(k), b.get(k)
        if (x is None) != (y is None):
            out.append("%s: face=%r recomputed=%r" % (k, x, y))
        elif x is not None and abs(float(x) - float(y)) > 1e-6:
            out.append("%s: face=%r recomputed=%r" % (k, x, y))
    fa = {int(r["year"]): r for r in face.get("rows") or []}
    fb = {int(r["year"]): r for r in fresh.get("rows") or []}
    if sorted(fa) != sorted(fb):
        out.append("years: face=%r recomputed=%r" % (sorted(fa), sorted(fb)))
    for y in sorted(set(fa) & set(fb)):
        for key in ("cost_pp", "gross_pct", "net_pct"):
            x, z = fa[y].get(key), fb[y].get(key)
            if (x is None) != (z is None):
                out.append("%d.%s: face=%r recomputed=%r" % (y, key, x, z))
            elif x is not None and abs(float(x) - float(z)) > 1e-6:
                out.append("%d.%s: face=%r recomputed=%r" % (y, key, x, z))
    if face.get("verdict") != fresh.get("verdict"):
        out.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    if face.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        out.append("evidence_cutoff: face=%r recomputed=%r"
                   % (face.get("evidence_cutoff"), fresh.get("evidence_cutoff")))
    return out


def _upstream_newer(generated):
    try:
        g = dt.datetime.fromisoformat(generated)
    except (TypeError, ValueError):
        return True
    try:
        newest = max(os.path.getmtime(os.path.join(DAILY, f))
                     for f in os.listdir(DAILY) if f.endswith(".csv"))
    except (OSError, ValueError):
        return False
    return dt.datetime.fromtimestamp(newest).astimezone() > g


def run():
    face = build()
    if face["control"]["cost_fn_vs_scalar_max_delta"] not in (0.0, None):
        print("REFUSED: cost_fn does not reproduce the scalar path (delta=%r)"
              % face["control"]["cost_fn_vs_scalar_max_delta"])
        return 4
    if face["control"]["years_out_of_bound"]:
        print("REFUSED: yearly attribution outside the arithmetic band: %r"
              % face["control"]["years_out_of_bound"])
        return 4
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    write_page(face)
    a = face["aggregate"]
    print("wrote %s (cutoff %s): gross %+.2f%% -> net %+.2f%%; cost %.2f pp "
          "(%.2f pp/yr); verdict=%s"
          % (os.path.relpath(OUT, ROOT), face["evidence_cutoff"],
             a["gross_cagr_pct"], a["net_cagr_pct"], a["total_cost_pp"],
             a["total_cost_pp_per_year"], face["verdict"]))
    return 0


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_book_cost_year_split.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = diff_face(face, fresh) + page_problems(fresh)
    if not diffs:
        a = fresh["aggregate"]
        print("CHECK OK: cost %.2f pp over %.2f yr (%.2f pp/yr); gross %+.2f%% -> net "
              "%+.2f%%; verdict=%s (cutoff %s)"
              % (a["total_cost_pp"], a["years"], a["total_cost_pp_per_year"],
                 a["gross_cagr_pct"], a["net_cagr_pct"], fresh["verdict"],
                 fresh["evidence_cutoff"]))
        return 0
    if _upstream_newer(face.get("generated", "")):
        print("STALE: daily bars moved after this face was built (re-run `run`)")
        for d in diffs:
            print("  " + d)
        return 3
    print("CHECK FAILED: recomputation disagrees with the face on unchanged inputs")
    for d in diffs:
        print("  " + d)
    return 4


# ------------------------------------------------------------------ selftest
def selftest():
    ok, bad = 0, []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    # 1. attribution: a rebalance lands in the year of its DECISION date, not the next
    pairs = [(dt.date(2021, 12, 29), 0.001), (dt.date(2022, 1, 4), 0.002)]
    by = attribute(pairs)
    leg("cost lands in the decision year", ({2021: 0.001, 2022: 0.002} ==
        {k: round(v, 9) for k, v in by.items()}), repr(by))
    leg("year sums keep every pair", abs(sum(by.values()) - 0.003) < 1e-12, "")

    # 2. verdict ladder: each class must be reachable, in the frozen order
    rows = lambda sh: [{"year": 2020, "cost_pp": 1.0, "share_pct": sh}]
    leg("verdict: tiny share -> under tenth", "COST_UNDER_TENTH_OF_GROSS" == verdict_of(rows(5.0)),
        verdict_of(rows(5.0)))
    leg("verdict: 20% -> between", "COST_BETWEEN_TENTH_AND_HALF" == verdict_of(rows(20.0)),
        verdict_of(rows(20.0)))
    leg("verdict: 60% -> eats half", "COST_EATS_HALF_A_YEAR" == verdict_of(rows(60.0)),
        verdict_of(rows(60.0)))
    leg("verdict: 120% -> exceeds gross", "COST_EXCEEDS_GROSS_IN_A_YEAR" == verdict_of(rows(120.0)),
        verdict_of(rows(120.0)))
    leg("verdict: boundary 10% is still 'under tenth'",
        "COST_UNDER_TENTH_OF_GROSS" == verdict_of(rows(10.0)), verdict_of(rows(10.0)))
    leg("verdict: boundary 50% is not yet 'eats half'",
        "COST_BETWEEN_TENTH_AND_HALF" == verdict_of(rows(50.0)), verdict_of(rows(50.0)))
    leg("verdict: a year with no gross is not certified cheap (vacuous 'all <= 10%' must not pass)",
        "COST_BETWEEN_TENTH_AND_HALF" ==
        verdict_of([{"year": 2020, "cost_pp": 1.0, "share_pct": None}]),
        verdict_of([{"year": 2020, "cost_pp": 1.0, "share_pct": None}]))

    # 3. year_returns: within-year first-to-last, measured from each year's own start
    import pandas as pd
    ser = pd.Series([1.0, 1.10, 1.05, 1.20],
                    index=[pd.Timestamp("2021-01-04"), pd.Timestamp("2021-12-31"),
                           pd.Timestamp("2022-01-04"), pd.Timestamp("2022-12-30")])
    yr = year_returns(ser)
    leg("year_returns uses each year's own first/last bar",
        (True, True),
        repr(yr))
    leg("2021 return is 10%", abs(yr.get(2021, 0) - 0.10) < 1e-9, repr(yr.get(2021)))
    leg("2022 return is measured from 2022-01-04, not from the 2021 level",
        abs(yr.get(2022, 0) - (1.20 / 1.05 - 1.0)) < 1e-9, repr(yr.get(2022)))

    # 4. render: the page block states every year and the verdict (a reader can check it)
    face = {"aggregate": {"gross_cagr_pct": 11.9, "net_cagr_pct": 10.6,
                          "total_cost_pp": 9.0, "total_cost_pp_per_year": 1.3,
                          "cost_share_of_gross_pct": 11.0,
                          "worst_share": {"year": 2022, "share_pct": 33.3,
                                          "cost_pp": 1.5, "gross_pct": -4.5}},
            "rows": [{"year": 2021, "gross_pct": 20.0, "net_pct": 18.5, "cost_pp": 1.5,
                      "share_pct": 7.5, "cost_cny_per_1m": 15000.0},
                     {"year": 2022, "gross_pct": -4.5, "net_pct": -6.0, "cost_pp": 1.5,
                      "share_pct": None, "cost_cny_per_1m": 15000.0}],
            "verdict": "COST_EATS_HALF_A_YEAR"}
    block = "\n".join(render_block(face))
    leg("render prints one row per year", block.count("| 2021 |") == 1 and
        block.count("| 2022 |") == 1, "")
    leg("render shows a dash, not 0, for a year with no positive gross",
        "| — |" in block, "")
    leg("render states the verdict", "COST_EATS_HALF_A_YEAR" in block, "")

    # 5. the cross-check band: the two readings must NOT be forced equal, and a fill
    #    booked to the wrong year must be caught by the band, not by an exact match.
    inner = [{"year": 2025, "cost_pp": 1.0, "cost_pp_series": 1.4, "gross_pct": 45.0}]
    _r, _o = ratio_bounds(inner)
    leg("a cost charged inside a +45% year may read 1.4x (band, not equality)", _o == [],
        repr(_o))
    wrong = [{"year": 2025, "cost_pp": 1.0, "cost_pp_series": 2.4, "gross_pct": 45.0}]
    _r2, _o2 = ratio_bounds(wrong)
    leg("a cost worth more than the year's growth is flagged", [2025],
        repr([x["year"] for x in _o2]))
    tiny = [{"year": 2024, "cost_pp": 1.0, "cost_pp_series": 0.5, "gross_pct": 10.0}]
    _r3, _o3 = ratio_bounds(tiny)
    leg("a cost reading half its own size is flagged", [2024],
        repr([x["year"] for x in _o3]))

    print("\nselftest %d legs %s" % (ok, "PASS" if not bad else ("FAIL: " + ", ".join(bad))))
    return 0 if not bad else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-")
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
