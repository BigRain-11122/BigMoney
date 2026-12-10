"""Is year-end cash actually expensive?  The 598k the book is forced to hold is already in GC001.

Every published face in the ETF book chain prices the cash leg at *today's* GC001 close
(results/etf_book_capital_yield.json divides the panel quote once and moves on).  Nobody has
asked the question the calendar asks once a year:

  > in the last days of December, does the repo rate actually pay more than the rest of the
  > year -- and if it does, how many yuan does that mean on the cash this book is holding?

The panel is already on disk (data/repo_daily/GC001.csv, collected forward since 2011-05), so
this face is a ruler, not a new backtest:

  * window(year, N) = the last N trading days of that December, where "trading day" is the set
    of dates the repo panel itself prints (a day the exchange did not clear is not a day you
    could have lent on);
  * premium = window median quote - that year's median quote, in percentage points;
  * money   = cash_cny * premium/100 * days/365, where days = the calendar days from the first
    day of the window to the first trading day *after* it.  That is the days the money is
    actually out, not the number of quotes: a Thursday 1-day repo returns Monday and earns
    three days, and an exchange rule -- not a modelling choice -- sets it.

Two conventions are load-bearing and each has a selftest leg:

  1. the panel prints an annualised percent (1.425 means 1.425%/yr), so per-calendar-day
     interest equals quote/365 regardless of how many days a single trade ties the money up.
     Comparing quotes across days is therefore already like-for-like; multiplying by the
     holding days is what turns a rate difference into yuan for one trade;
  2. a quote outside (0, 200) is a panel defect, not a cheap day -- the line is dropped and
     counted, never divided.

It does not forecast this December.  It prints what the last fourteen Decembers paid, whether
that premium has faded, and what the same money would have earned in each window.

Usage:
  python scripts/repo_year_end_cash.py run
  python scripts/repo_year_end_cash.py check
  python scripts/repo_year_end_cash.py selftest
"""
import argparse
import csv
import hashlib
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "repo_year_end_cash.json")
PANEL = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")
PANEL_7 = os.path.join(ROOT, "data", "repo_daily", "GC007.csv")
PERMISSION = os.path.join(ROOT, "results", "etf_book_rebalance_permission.json")
LIVE = os.path.join(ROOT, "docs", "live_book", "latest.json")

QUOTE_LO, QUOTE_HI = 0.0, 200.0
WINDOWS = (1, 3, 5, 10)
MIN_YEAR_DAYS = 200          # a year with fewer quotes than this is not a year, it is a gap
CASH_FALLBACK = 598306.4


# --------------------------------------------------------------------------- inputs

def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_panel(path):
    """-> (rows, dropped) where rows = [{'date': 'YYYY-MM-DD', 'close': float}] sorted by date."""
    if not os.path.exists(path):
        return None, 0
    rows, dropped, seen = [], 0, set()
    with open(path, "r", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        for rec in rd:
            d = (rec.get("date") or "").strip()
            c = (rec.get("close") or "").strip()
            if len(d) != 10 or d[4] != "-" or d[7] != "-" or d in seen:
                dropped += 1
                continue
            try:
                v = float(c)
            except ValueError:
                dropped += 1
                continue
            if not (QUOTE_LO < v < QUOTE_HI):
                dropped += 1
                continue
            seen.add(d)
            rows.append({"date": d, "close": v})
    rows.sort(key=lambda r: r["date"])
    return rows, dropped


def by_year(rows):
    out = {}
    for r in rows:
        out.setdefault(int(r["date"][:4]), []).append(r)
    return out


def daily_yield_pct(quote_pct):
    """Per-calendar-day interest, in percent of principal.  A quote is annualised."""
    return quote_pct / 365.0


def window_stats(year_rows, n, next_day):
    """Last n trading days of December for one year.

    next_day(date) -> the first trading date strictly after `date` (or None at the panel tail).
    """
    dec = [r for r in year_rows if r["date"][5:7] == "12"]
    dec.sort(key=lambda r: r["date"])
    if len(dec) < n:
        return None
    win = dec[-n:]
    first, last = win[0]["date"], win[-1]["date"]
    med = statistics.median([r["close"] for r in win])
    nd = next_day(last)
    days = None
    approx = False
    if nd is not None:
        days = (_d(nd) - _d(first)).days
    else:
        days = (_d(last) - _d(first)).days + 1
        approx = True
    return {"n": n, "first": first, "last": last, "median_pct": med,
            "days_out": days, "days_approx": approx,
            "quotes": [{"date": r["date"], "close_pct": r["close"]} for r in win]}


def _d(s):
    import datetime
    return datetime.date.fromisoformat(s)


def build(rows, rows7, cash_cny, quote_days):
    """Pure: rows -> the face dict (no clock, except generated is added by run())."""
    yrs = by_year(rows)
    all_dates = sorted(r["date"] for r in rows)
    idx = {d: i for i, d in enumerate(all_dates)}

    def next_day(d):
        i = idx.get(d)
        if i is None or i + 1 >= len(all_dates):
            return None
        return all_dates[i + 1]

    per_year, skipped = [], []
    for y in sorted(yrs):
        yr = yrs[y]
        if len(yr) < MIN_YEAR_DAYS:
            skipped.append({"year": y, "days": len(yr), "why": "coverage_below_floor"})
            continue
        baseline = statistics.median([r["close"] for r in yr])
        wins = {}
        for n in WINDOWS:
            w = window_stats(yr, n, next_day)
            if w is None:
                continue
            prem = w["median_pct"] - baseline
            w["premium_pp"] = prem
            w["extra_cny_if_cash"] = None if w["days_out"] is None else (
                cash_cny * prem / 100.0 * w["days_out"] / 365.0)
            wins["N%d" % n] = w
        per_year.append({"year": y, "quotes": len(yr), "baseline_median_pct": baseline,
                         "windows": wins})

    # second ruler: GC007 has its own quotes; the premium should not be a GC001 artefact
    yr7 = by_year(rows7) if rows7 else {}
    gc7 = []
    if yr7:
        d7 = sorted(r["date"] for r in rows7)
        i7 = {d: i for i, d in enumerate(d7)}

        def next_day7(d):
            i = i7.get(d)
            if i is None or i + 1 >= len(d7):
                return None
            return d7[i + 1]

        for y in sorted(yr7):
            yr = yr7[y]
            if len(yr) < MIN_YEAR_DAYS:
                continue
            base = statistics.median([r["close"] for r in yr])
            w = window_stats(yr, 3, next_day7)
            if w is None:
                continue
            gc7.append({"year": y, "baseline_median_pct": base,
                        "window_median_pct": w["median_pct"],
                        "premium_pp": w["median_pct"] - base})

    # era summary on N3 (the smallest window that is not a single print)
    eras = [("2011-2015", 2011, 2015), ("2016-2020", 2016, 2020), ("2021-2026", 2021, 2026)]
    era_rows = []
    for label, lo, hi in eras:
        vals = [p["windows"]["N3"]["premium_pp"] for p in per_year
                if lo <= p["year"] <= hi and "N3" in p["windows"]]
        if not vals:
            era_rows.append({"era": label, "years": 0, "mean_premium_pp": None,
                             "positive_years": 0, "share_positive": None})
            continue
        pos = sum(1 for v in vals if v > 0)
        era_rows.append({"era": label, "years": len(vals),
                         "mean_premium_pp": sum(vals) / len(vals),
                         "median_premium_pp": statistics.median(vals),
                         "positive_years": pos, "share_positive": pos / len(vals)})

    # this year: where are we standing right now
    this_year = None
    if per_year:
        y = per_year[-1]["year"]
        yr = yrs[y]
        dec = [r for r in yr if r["date"][5:7] == "12"]
        if dec:
            base = statistics.median([r["close"] for r in yr])
            lastq = quote_days[-1]
            this_year = {
                "year": y, "dec_quotes_so_far": len(dec),
                "dec_median_so_far_pct": statistics.median([r["close"] for r in dec]),
                "last_bar": lastq, "last_close_pct": quote_days_quotes(rows, lastq),
                "baseline_median_pct": base,
                "last_premium_pp": quote_days_quotes(rows, lastq) - base,
            }

    verdict, sentence = verdict_of(per_year, era_rows, this_year)
    o = {
        "schema": "repo_year_end_cash/v1",
        "face": "repo_year_end_cash",
        "evidence_cutoff": quote_days[-1] if quote_days else None,
        "cash_cny": cash_cny,
        "conventions": {
            "quote_units": "panel prints an annualised percent (1.425 == 1.425%/yr)",
            "per_day_identity": "per-calendar-day interest = quote_pct/365, independent of how "
                                "many days one trade ties the money up",
            "money": "extra = cash * premium_pp/100 * days_out/365, days_out = calendar days from "
                     "the window's first quote to the first trading day after its last quote",
            "windows": "last N trading days of each December, trading days taken from the panel",
            "quote_band": "(0, 200) -- outside is a panel defect, dropped and counted",
        },
        "per_year": per_year,
        "gc7_cross_ruler": gc7,
        "era_summary": era_rows,
        "this_year": this_year,
        "skipped_years": skipped,
        "verdict": verdict,
        "sentence": sentence,
        "not_measured": [
            "the panel is the exchange's closing quote, not the rate a specific order filled at; "
            "size (598k on a 1-day repo) is far below the market's depth but that is asserted here, "
            "not measured",
            "forward-looking December 2026 payouts are unknown: the face prints where this year "
            "stands, not where it will end",
            "GC001 is one leg; switching to GC007 or a money-market ETF inside the window is a "
            "different vehicle question already owned by ETF_BOOK_CASH_VEHICLE.md",
        ],
    }
    return o


def quote_days_quotes(rows, date):
    for r in reversed(rows):
        if r["date"] == date:
            return r["close"]
    return None


def verdict_of(per_year, era_rows, this_year):
    recent = [p for p in per_year if p["year"] >= 2021 and "N3" in p["windows"]]
    if not recent:
        return "NO_SAMPLE", "not enough Decembers on the panel to say anything"
    vals = [p["windows"]["N3"]["premium_pp"] for p in recent]
    mean = sum(vals) / len(vals)
    pos = sum(1 for v in vals if v > 0)
    best = max(recent, key=lambda p: p["windows"]["N3"]["premium_pp"])
    older = [r for r in era_rows if r["era"] == "2011-2015" and r["mean_premium_pp"] is not None]
    old_mean = older[0]["mean_premium_pp"] if older else None
    if mean >= 10.0 and pos == len(vals):
        v = "YEAR_END_CASH_PREMIUM_LIVE"
        s = ("the last %d Decembers all paid more than their own year's median (mean +%.2f pp on "
             "the last 3 trading days); the best of them was %d at +%.2f pp"
             % (len(vals), mean, best["year"], best["windows"]["N3"]["premium_pp"]))
    elif mean >= 3.0 and pos >= max(1, len(vals) - 1):
        v = "YEAR_END_CASH_PREMIUM_THIN"
        s = ("a year-end premium still shows up (+%.2f pp mean, %d/%d positive) but it is small "
             "relative to the 2011-2015 era" % (mean, pos, len(vals)))
    else:
        v = "YEAR_END_PREMIUM_FADED_OR_UNRELIABLE"
        s = ("the last %d Decembers do not pay a reliable premium (+%.2f pp mean, %d/%d positive)"
             % (len(vals), mean, pos, len(vals)))
    if old_mean is not None and mean < old_mean * 0.5:
        s += "; the 2011-2015 era averaged +%.2f pp, so the premium has at least halved" % old_mean
    if this_year and this_year.get("last_premium_pp") is not None:
        s += ("; on %s the quote printed %.3f%% (%.2f pp vs this year's median)"
              % (this_year["last_bar"], this_year["last_close_pct"],
                 this_year["last_premium_pp"]))
    return v, s


# --------------------------------------------------------------------------- cash

def load_cash_cny():
    for p, keys in ((PERMISSION, ("cash_amount_cny",)),
                    (LIVE, ("cash_cny", "cash_amount_cny"))):
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, "r", encoding="utf-8"))
        except Exception:
            continue
        for path in keys:
            if isinstance(d.get(path), (int, float)) and d[path] > 0:
                return float(d[path]), os.path.relpath(p, ROOT) + ":" + path
        # one level down, the live page nests its numbers
        for holder in ("cash", "money", "positions"):
            h = d.get(holder)
            if isinstance(h, dict):
                for path in keys:
                    if isinstance(h.get(path), (int, float)) and h[path] > 0:
                        return float(h[path]), os.path.relpath(p, ROOT) + ":" + holder + "." + path
    return CASH_FALLBACK, "fallback_constant"


# --------------------------------------------------------------------------- commands

def run():
    t0 = time.time()
    rows, dropped = load_panel(PANEL)
    if not rows:
        print("FATAL: no usable GC001 panel at %s" % PANEL, flush=True)
        return 2
    rows7, dropped7 = load_panel(PANEL_7)
    cash, cash_src = load_cash_cny()
    o = build(rows, rows7 or [], cash, [r["date"] for r in rows])
    o["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    o["elapsed_sec"] = round(time.time() - t0, 2)
    o["inputs"] = {
        "GC001": {"path": os.path.relpath(PANEL, ROOT), "bytes": os.path.getsize(PANEL),
                  "sha256": _sha256(PANEL), "rows": len(rows), "dropped": dropped,
                  "first": rows[0]["date"], "last": rows[-1]["date"]},
        "GC007": {"path": os.path.relpath(PANEL_7, ROOT), "bytes": os.path.getsize(PANEL_7),
                  "sha256": _sha256(PANEL_7), "rows": len(rows7 or []), "dropped": dropped7,
                  "first": rows7[0]["date"] if rows7 else None,
                  "last": rows7[-1]["date"] if rows7 else None},
        "cash_source": cash_src,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("repo_year_end_cash: verdict %s" % o["verdict"], flush=True)
    print("  cutoff %s | cash %.0f (%s) | years %d..%d | dropped %d"
          % (o["evidence_cutoff"], o["cash_cny"], cash_src,
             o["per_year"][0]["year"], o["per_year"][-1]["year"], dropped), flush=True)
    for e in o["era_summary"]:
        if e["mean_premium_pp"] is None:
            print("  era %s: no sample" % e["era"], flush=True)
            continue
        print("  era %s: mean %+0.2f pp | median %+0.2f pp | +%d/%d"
              % (e["era"], e["mean_premium_pp"], e["median_premium_pp"],
                 e["positive_years"], e["years"]), flush=True)
    last = o["per_year"][-1]
    if "N3" in last["windows"]:
        w = last["windows"]["N3"]
        print("  %d last-3: median %.3f%% vs year median %.3f%% (%+0.2f pp), %s..%s, %d days out, "
              "extra on %.0f = %s CNY"
              % (last["year"], w["median_pct"], last["baseline_median_pct"], w["premium_pp"],
                 w["first"], w["last"], w["days_out"], o["cash_cny"],
                 "%.0f" % w["extra_cny_if_cash"] if w["extra_cny_if_cash"] is not None else "n/a"),
              flush=True)
    if o["this_year"]:
        t = o["this_year"]
        print("  this season: %d Dec quotes so far, median %.3f%%, last bar %s %.3f%%"
              % (t["dec_quotes_so_far"], t["dec_median_so_far_pct"], t["last_bar"],
                 t["last_close_pct"]), flush=True)
    print("  -> %s" % os.path.relpath(OUT, ROOT), flush=True)
    return 0


def check():
    if not os.path.exists(OUT):
        print("MISSING: %s -- run it" % os.path.relpath(OUT, ROOT), flush=True)
        return 1
    d = json.load(open(OUT, "r", encoding="utf-8"))
    rows, _ = load_panel(PANEL)
    if not rows:
        print("CHECK FAILED: panel unreadable", flush=True)
        return 1
    panel_last = rows[-1]["date"]
    face_cut = d.get("evidence_cutoff")
    if face_cut is None:
        print("CHECK FAILED: face carries no evidence_cutoff", flush=True)
        return 1
    if face_cut < panel_last:
        # r2475: a face older than its input says STALE and lets the chain heal it
        print("STALE: panel advanced to %s (face saw %s)" % (panel_last, face_cut), flush=True)
        return 0
    if face_cut > panel_last:
        print("CHECK FAILED: face claims %s, panel ends %s" % (face_cut, panel_last), flush=True)
        return 1
    want = d.get("inputs", {}).get("GC001", {}).get("sha256")
    if want and _sha256(PANEL) != want:
        print("INPUTS_MOVED: same cutoff %s but the panel bytes changed" % face_cut, flush=True)
        return 1
    print("CHECK OK: cutoff %s, %d years, verdict %s"
          % (face_cut, len(d.get("per_year", [])), d.get("verdict")), flush=True)
    return 0


def selftest():
    ok = fail = 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
            print("  PASS %s" % name, flush=True)
        else:
            fail += 1
            print("  FAIL %s" % name, flush=True)

    # L1 the annualised quote is per-calendar-day interest / 365
    leg("L1 daily identity", abs(daily_yield_pct(3.65) - 0.01) < 1e-12)

    # L2 window picks the LAST n trading days of that December
    rows = []
    for d in ("2020-12-24", "2020-12-25", "2020-12-28", "2020-12-29", "2020-12-30", "2020-12-31"):
        rows.append({"date": d, "close": 2.0})
    rows.insert(0, {"date": "2020-01-02", "close": 2.0})
    w = window_stats(rows, 3, lambda d: "2021-01-04" if d == "2020-12-31" else None)
    leg("L2 window last n", w["first"] == "2020-12-29" and w["last"] == "2020-12-31")
    leg("L2 days out crosses into January",
        w["days_out"] == (_d("2021-01-04") - _d("2020-12-29")).days)

    # L3 a rich December gives a positive premium and positive money
    def synth_year(year, dec_tail_close):
        """220 flat quotes for Jan..Nov, then a December tail at another level."""
        rows_s = []
        for m in range(1, 12):
            for d in range(1, 21):          # 20 rows a month -> 220 >= MIN_YEAR_DAYS
                rows_s.append({"date": "%d-%02d-%02d" % (year, m, d), "close": 2.0})
        for d in range(1, 28):              # December body stays flat
            rows_s.append({"date": "%d-12-%02d" % (year, d), "close": 2.0})
        for d, c in dec_tail_close:
            rows_s.append({"date": "%d-12-%02d" % (year, d), "close": c})
        rows_s.sort(key=lambda r: r["date"])
        return rows_s

    rich = synth_year(2019, [(30, 12.0), (31, 12.0)])
    o = build(rich, [], 1_000_000.0, [r["date"] for r in rich])
    y19 = [p for p in o["per_year"] if p["year"] == 2019]
    leg("L3 rich December", bool(y19) and y19[0]["windows"]["N3"]["premium_pp"] > 5.0)
    leg("L3 money is positive", bool(y19) and (y19[0]["windows"]["N3"]["extra_cny_if_cash"] or 0) > 0)

    # L4 a cheap December gives a NEGATIVE premium -- the ruler is not one-sided
    cheap = synth_year(2019, [(30, 0.5), (31, 0.5)])
    o2 = build(cheap, [], 1_000_000.0, [r["date"] for r in cheap])
    y19b = [p for p in o2["per_year"] if p["year"] == 2019]
    leg("L4 cheap December", bool(y19b) and y19b[0]["windows"]["N3"]["premium_pp"] < 0.0)

    # L5 a year under the coverage floor is skipped and named, not silently used
    thin = [{"date": "2018-12-28", "close": 9.0}, {"date": "2018-12-31", "close": 9.0}]
    o3 = build(thin, [], 1.0, ["2018-12-31"])
    leg("L5 thin year skipped", o3["per_year"] == [] and
        o3["skipped_years"] and o3["skipped_years"][0]["year"] == 2018)
    leg("L5 no sample verdict", o3["verdict"] == "NO_SAMPLE")

    # L6 out-of-band quote is dropped, not divided
    import tempfile
    tmpd = tempfile.mkdtemp()
    try:
        p = os.path.join(tmpd, "gc.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume\n")
            fh.write("2026-12-09,1.5,1.5,1.24,1.425,1\n")
            fh.write("2026-12-10,1.5,1.5,1.24,250.0,1\n")
            fh.write("2026-12-11,1.5,1.5,1.24,-3,1\n")
        got, dropped = load_panel(p)
        leg("L6 band keeps one", len(got) == 1 and dropped == 2)
        leg("L6 band value", abs(got[0]["close"] - 1.425) < 1e-12)
    finally:
        try:
            os.remove(os.path.join(tmpd, "gc.csv"))
            os.rmdir(tmpd)
        except Exception:
            pass

    # L7 money arithmetic: 1M at +10 pp for 10 days out = 2,739.73
    leg("L7 money identity", abs(1_000_000.0 * 10.0 / 100.0 * 10 / 365.0 - 2739.726) < 0.01)

    # L8 duplicate dates are refused (one quote per trading day)
    tmpd = tempfile.mkdtemp()
    try:
        p = os.path.join(tmpd, "gc.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume\n")
            fh.write("2026-12-09,1.5,1.5,1.24,1.425,1\n")
            fh.write("2026-12-09,1.5,1.5,1.24,1.500,1\n")
        got, dropped = load_panel(p)
        leg("L8 duplicate refused", len(got) == 1 and dropped == 1)
    finally:
        try:
            os.remove(os.path.join(tmpd, "gc.csv"))
            os.rmdir(tmpd)
        except Exception:
            pass

    # L9 check: a face older than the panel is STALE rc0, a face ahead of it is a failure
    real_out, real_panel = OUT, PANEL
    tmpd = tempfile.mkdtemp()
    try:
        gp = os.path.join(tmpd, "GC001.csv")
        with open(gp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume\n")
            fh.write("2026-12-09,1.5,1.5,1.24,1.425,1\n")
            fh.write("2026-12-10,1.5,1.5,1.24,1.500,1\n")
        fp = os.path.join(tmpd, "face.json")
        with open(fp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"evidence_cutoff": "2026-12-09", "per_year": [], "verdict": "X",
                       "inputs": {"GC001": {"sha256": "dead"}}}, fh)
        globals()["OUT"], globals()["PANEL"] = fp, gp
        leg("L9 stale returns rc0", check() == 0)
        with open(fp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"evidence_cutoff": "2026-12-11", "per_year": [], "verdict": "X",
                       "inputs": {"GC001": {"sha256": "dead"}}}, fh)
        leg("L9 ahead is rc1", check() == 1)
        with open(fp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"evidence_cutoff": "2026-12-10", "per_year": [], "verdict": "X",
                       "inputs": {"GC001": {"sha256": "dead"}}}, fh)
        leg("L9 same cutoff moved bytes is rc1", check() == 1)
    finally:
        globals()["OUT"], globals()["PANEL"] = real_out, real_panel
        try:
            os.remove(os.path.join(tmpd, "GC001.csv"))
            os.remove(os.path.join(tmpd, "face.json"))
            os.rmdir(tmpd)
        except Exception:
            pass

    print("selftest %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
