#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The only live blocker on the only profitable book misses its line by 0.7pp.
Read the same line on twelve calendars.

WHY THIS FILE EXISTS
--------------------
results/etf_book_year_gate/YEAR-GATE.json points the desk's own yearly gate at the
book the desk actually holds (bond-free ETF composite, 8% vol target) and prints
Y4_top2_share = 0.707 against a frozen line of 0.700.  That one check is the whole
distance between the only profitable book and an ADMIT, and it misses by 0.71pp.

A calendar-year reading is a reading of the book's years, but it is also a reading
of *where 1 January falls*: the same daily curve cut twelve months later is a
different set of years, a different top-2 share and, possibly, a different verdict.
Nobody has asked whether the book fails on every calendar or only on the one the
desk happens to be sitting on.

This face answers exactly that and nothing else:

  * one book (the adopted arm), one series, twelve month-end boundaries;
  * the line, the metrics and the partial-year rule (60-bar window counts) are
    IMPORTED from scripts/candidate_year_gate.py -- the same single source the gate
    itself imports, so the ruler cannot drift between the two files;
  * the book is repriced by the same engine faces etf_book_year_gate.py imports
    (etf_composite_pf / etf_equity_alpha / etf_robust_pf), never re-implemented;
  * H0 must hold before any alternative boundary is read: the December calendar
    has to reproduce the already-published top-2 share, otherwise this face says
    MISMATCH and prints no verdict (r1788: prove it is the same book first).

FROZEN BEFORE THE FIRST RUN (never tuned afterwards)
----------------------------------------------------
  fail_n = how many of the twelve month-end calendars put top2_share above the
           published line
  fail_n == 0            -> EVERY_CALENDAR_PASSES
  fail_n in 1..4         -> THE_LINE_READS_THE_CALENDAR   (a minority of calendars
                            fail, so the published FAIL is not the book's property)
  fail_n in 5..8         -> THE_BOOK_IS_MOSTLY_ON_THE_WRONG_SIDE
  fail_n in 9..12        -> EVERY_CALENDAR_FAILS           (the reading is the book)

What this face does NOT claim: it does not re-judge the frozen rule (calendar years
stay the rule), it does not claim twelve independent samples (they are twelve cuts
of one history, highly overlapping), and it prints the full-only reading next to the
published one because the gate publishes both and they disagree in level (0.707 vs
0.717) while agreeing in direction.

Usage: python scripts/etf_book_year_boundary.py [run|--check|selftest]
"""
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pandas as pd  # noqa: E402

import candidate_year_gate as G  # noqa: E402
import etf_composite_pf as E  # noqa: E402
import etf_equity_alpha as A  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_book_cohort_age as C  # noqa: E402

OUT = os.path.join(ROOT, "results", "etf_book_year_boundary.json")
PUBLISHED = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
BARS_PER_WINDOW = 60
WANT = ("equity", "commodity", "convertible")


def boundaries(lv: pd.Series, offset_month: int) -> list:
    """Month-end timestamps whose month equals `offset_month` inside the sample."""
    last = lv.index[-1]
    stamps = []
    for ts in pd.date_range(lv.index[0], last, freq="ME"):
        if ts.month == offset_month:
            stamps.append(ts)
    first = pd.Timestamp(lv.index[0])
    if not stamps or stamps[0] > first:
        stamps.insert(0, first - pd.Timedelta(days=1))
    return stamps


def segments(lv: pd.Series, offset_month: int) -> list:
    """Cut one level series at month-end boundaries; return gate-shaped rows."""
    lv = lv.dropna().astype(float)
    bounds = boundaries(lv, offset_month)
    idx = lv.index
    labels = []
    k = 0
    for ts in idx:
        while k + 1 < len(bounds) and ts > bounds[k + 1]:
            k += 1
        labels.append(k + 1)
    rows = []
    lab = pd.Series(labels, index=idx)
    for key, blk in lv.groupby(lab):
        ret = float(blk.iloc[-1]) / float(blk.iloc[0]) - 1.0
        bars = int(len(blk))
        cohorts = bars // BARS_PER_WINDOW
        rows.append({"segment": int(key),
                     "start": str(blk.index[0].date()),
                     "end": str(blk.index[-1].date()),
                     "bars": bars,
                     "net_pct": round(ret * 100.0, 4),
                     "cohorts": cohorts,
                     "partial": cohorts < 4})
    return rows


def read_offset(lv: pd.Series, offset_month: int) -> dict:
    rows = segments(lv, offset_month)
    m = G.year_metrics([{"net_pct": r["net_pct"], "partial": r["partial"]}
                        for r in rows])
    share = m["top2_share"]
    return {"offset_month": offset_month,
            "share": share,
            "share_full_only": m["top2_share_full_only"],
            "margin_pp": None if share is None else round((share - G.TOP2_SHARE_MAX) * 100, 3),
            "passes": None if share is None else bool(share <= G.TOP2_SHARE_MAX),
            "segments": rows}


def verdict_for(fail_n: int) -> str:
    if fail_n == 0:
        return "EVERY_CALENDAR_PASSES"
    if fail_n <= 4:
        return "THE_LINE_READS_THE_CALENDAR"
    if fail_n <= 8:
        return "THE_BOOK_IS_MOSTLY_ON_THE_WRONG_SIDE"
    return "EVERY_CALENDAR_FAILS"


def rebuild_series():
    """The adopted book, from the same engine faces the gate imports."""
    close, openp, amt, feats = E.build_panel()
    close, openp, _n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, 20, 5,
                                      0.0010, vol_target=0.08)
    return ser, turn


def published_reading() -> dict:
    if not os.path.exists(PUBLISHED):
        return {}
    try:
        with io.open(PUBLISHED, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:
        return {}
    for b in doc.get("books") or []:
        ym = b.get("year_metrics") or {}
        if ym.get("top2_share") is not None and b.get("book") == "nobond_vt08_adopted":
            return {"top2_share": ym["top2_share"],
                    "share_full_only": ym.get("top2_share_full_only"),
                    "years": ym.get("years"),
                    "verdict": b.get("verdict"),
                    "asof": doc.get("asof")}
    return {}


def run() -> int:
    t0 = time.time()
    print("repricing the adopted book ...", flush=True)
    ser, turn = rebuild_series()
    lv = ser.dropna().astype(float)
    print("book priced %s..%s (%d bars, turnover/side %.2f)"
          % (lv.index[0].date(), lv.index[-1].date(), len(lv), turn), flush=True)
    cal = read_offset(lv, 12)
    pub = published_reading()

    h0 = {"target": pub.get("top2_share"),
          "rebuilt": cal["share"],
          "ok": None}
    if pub.get("top2_share") is not None and cal["share"] is not None:
        h0["ok"] = abs(cal["share"] - pub["top2_share"]) <= 0.001
        h0["diff_pp"] = round((cal["share"] - pub["top2_share"]) * 100, 3)

    offsets = [read_offset(lv, m) for m in range(1, 13)]
    fails = [o["offset_month"] for o in offsets if o["passes"] is False]
    shares = [o["share"] for o in offsets if o["share"] is not None]
    share_full = [o["share_full_only"] for o in offsets
                  if o["share_full_only"] is not None]
    fails_full = [o["offset_month"] for o in offsets if o["share_full_only"] is not None
                  and o["share_full_only"] > G.TOP2_SHARE_MAX]

    out = {
        "face": "etf_book_year_boundary",
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": str(lv.index[-1].date()),
        "bar_span": [str(lv.index[0].date()), str(lv.index[-1].date())],
        "book": "nobond_vt08_adopted (bond-free ETF composite, 8% vol target)",
        "rule": {"source": "scripts/candidate_year_gate.py (imported, not copied)",
                 "top2_share_max": G.TOP2_SHARE_MAX,
                 "partial_rule": "cohorts = bars // 60; cohorts < 4 -> partial"},
        "h0_same_book": h0,
        "published": pub,
        "calendar_years": cal,
        "offsets": offsets,
        "summary": {
            "calendars": len(offsets),
            "fail_n": len(fails),
            "fail_offsets": fails,
            "fail_n_full_only": len(fails_full),
            "share_min": min(shares) if shares else None,
            "share_median": float(pd.Series(shares).median()) if shares else None,
            "share_max": max(shares) if shares else None,
            "share_full_min": min(share_full) if share_full else None,
            "share_full_max": max(share_full) if share_full else None,
            "verdict": None,
        },
        "honest": [
            "十二个月界不是十二个独立样本：它们是同一条历史曲线的十二种切法，高度重叠，所以 fail_n 是分布描述，不是 12 次试验。",
            "这条面不重判冻结规则（年份=日历年是门的规则），它只量这条读数里有多少是 12 月 31 日带来的。",
            "两种口径并排印：published top2_share（含 partial 年）与 full_only（剔除 partial 年）——两者水平不同（0.707 vs 0.717），方向一致，不相加、不平均。",
            "票池是现存 ETF（幸存者）；2020 年前上市的名字在面板里第一根 bar 都算 2020-01-01。",
        ],
        "turnover_sides_pct": round(turn, 2),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    if h0["ok"] is not False:
        out["summary"]["verdict"] = verdict_for(len(fails))

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("share by month-end boundary (top2_share, line %.2f):" % G.TOP2_SHARE_MAX)
    for o in offsets:
        print("  %2d -> %.4f  margin %+6.2fpp  %s"
              % (o["offset_month"], o["share"], o["margin_pp"],
                 "pass" if o["passes"] else "FAIL"))
    print("fail_n=%d/%d verdict=%s h0=%s elapsed=%.1fs"
          % (len(fails), len(offsets), out["summary"]["verdict"], h0["ok"],
             out["elapsed_sec"]))
    print("evidence -> %s" % OUT)
    return 0


def check() -> int:
    if not os.path.exists(OUT):
        print("STALE: face missing at %s" % OUT)
        return 3
    with io.open(OUT, encoding="utf-8") as fh:
        doc = json.load(fh)
    bar = doc.get("evidence_cutoff")
    panel_bar = C.panel_last_bar_probe()
    stale = C.is_stale(bar, panel_bar)
    if stale is True:
        print("STALE: the face was priced on %s, the panel now prices %s"
              % (bar, panel_bar))
        return 3
    if stale is None:
        print("PANEL TAIL UNMEASURABLE: face=%s probe=%s -- freshness not asserted"
              % (bar, panel_bar))
    bad = []
    offsets = doc.get("offsets") or []
    if len(offsets) != 12:
        bad.append("offsets=%d expected 12" % len(offsets))
    if sorted(o.get("offset_month") for o in offsets) != list(range(1, 13)):
        bad.append("offset months are not 1..12")
    h0 = doc.get("h0_same_book") or {}
    if h0.get("ok") is not True:
        bad.append("the December calendar does not reproduce the published share")
    s = doc.get("summary") or {}
    fails = [o["offset_month"] for o in offsets if o.get("passes") is False]
    if s.get("fail_offsets") != fails or s.get("fail_n") != len(fails):
        bad.append("summary fail list does not match the offset rows")
    cal = doc.get("calendar_years") or {}
    pub = doc.get("published") or {}
    if pub.get("top2_share") is not None and cal.get("share") is not None \
            and abs((cal.get("share") or 0) - pub["top2_share"]) > 0.001:
        bad.append("the December row and the published gate disagree")
    if s.get("verdict") != verdict_for(len(fails)):
        bad.append("verdict %s is not the band the rule gives for fail_n=%d"
                   % (s.get("verdict"), len(fails)))
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 3
    print("CHECK OK verdict=%s fail_n=%d/12 span=%s..%s calendar=%.4f line=%.2f"
          % (s.get("verdict"), len(fails), (doc.get("bar_span") or [None, None])[0],
             (doc.get("bar_span") or [None, None])[1], cal.get("share") or 0.0,
             G.TOP2_SHARE_MAX))
    return 0


def selftest() -> int:
    errs = []

    def chk(ok, msg):
        print("[%s] %s" % ("PASS" if ok else "FAIL", msg))
        if not ok:
            errs.append(msg)

    # 1. a partition: every bar lands in exactly one segment, for all twelve offsets
    idx = pd.bdate_range("2021-01-01", "2024-12-31")
    lv = pd.Series(1.0 + 0.0004 * pd.RangeIndex(len(idx)), index=idx)
    part_ok = True
    for m in range(1, 13):
        rows = segments(lv, m)
        if sum(r["bars"] for r in rows) != len(idx):
            part_ok = False
    chk(part_ok, "selftest: the twelve month-end cuts each partition the series")

    # 2. boundaries are strictly ordered and end inside the sample
    part_ok = all(all(b < c for b, c in zip(boundaries(lv, m), boundaries(lv, m)[1:]))
                  for m in range(1, 13))
    chk(part_ok, "selftest: boundaries are strictly increasing for every offset")

    # 3. placement is the whole reading: four years of +20/0/+20/0 read as one
    #    concentrated stretch when the boundary lines up with the years, and as a
    #    broad earning pattern when a six-month boundary cuts each year in half
    idx2 = pd.bdate_range("2020-01-01", "2023-12-31")
    per_year = {2020: 0.20, 2021: 0.0, 2022: 0.20, 2023: 0.0}
    rets = []
    for ts in idx2:
        r = per_year[ts.year]
        n = len(idx2[idx2.year == ts.year])
        rets.append((1.0 + r) ** (1.0 / n) - 1.0)
    lv2 = (1.0 + pd.Series(rets, index=idx2)).cumprod()
    aligned = read_offset(lv2, 12)["share"]
    halved = read_offset(lv2, 6)["share"]
    chk(aligned is not None and halved is not None
        and aligned > 0.99 and halved < 0.60,
        "selftest: the same +20/0/+20/0 history reads %.3f on the aligned calendar "
        "and %.3f when a six-month boundary halves each year"
        % (aligned or 0, halved or 0))

    # 4. the pass predicate is the imported line, inclusive
    chk(verdict_for(0).startswith("EVERY_CALENDAR_PASSES")
        and verdict_for(3).startswith("THE_LINE_READS_THE_CALENDAR")
        and verdict_for(6).startswith("THE_BOOK_IS_MOSTLY")
        and verdict_for(12).startswith("EVERY_CALENDAR_FAILS"),
        "selftest: the four verdict bands are cut where the docstring says")

    # 5. an empty series is unreadable, never a pass
    m = G.year_metrics([])
    chk(m["top2_share"] is None, "selftest: no rows -> top2_share is None, not 0")

    print("selftest: %d/%d" % (5 - len(errs), 5))
    return 0 if not errs else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(run())
    elif cmd == "--check":
        sys.exit(check())
    elif cmd == "selftest":
        sys.exit(selftest())
    else:
        print(__doc__)
        sys.exit(2)
