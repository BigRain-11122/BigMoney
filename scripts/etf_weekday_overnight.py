"""Does the overnight gap have a weekday, and is avoiding it worth the commission?

Why this exists
---------------
`ETF_BOOK_OVERNIGHT_GAP` (E26) asked whether the gap is an *information* channel for
choosing names and found MIXED_ACROSS_PHASES -- no recommendation. It never asked the
narrower, cheaper question a holder of the book can actually act on: is the overnight
move the same on every night? A 250-ETF probe on 2020-2026 said Thursday-close ->
Friday-open carried about -9 bp (pooled over symbol-days) while Monday-close ->
Tuesday-open carried +4 bp. That probe is what started this face; the face is what has
to decide, and it does so on a stricter statistic (below).

What is measured
----------------
For every ETF in `data/daily` from 2020-01-02 on:
    g[t] = open[t] / close[t-1] - 1        (the overnight move that lands on open[t])

Reads are reported two ways, because they answer different questions:
  * `by_prev_close`  -- rows keyed by the weekday of the session that CLOSED into the gap.
                        This is the calendar a seller acts on ("Thursday close -> Friday open").
  * `by_open`        -- rows keyed by the weekday of the OPEN that receives the gap.

Three guards keep the number honest:
  * |g| > 0.35 is a share-count flip read as a return (`etf_equity_alpha.repair_flips`
    family, r2386); those bars are counted and dropped, never dropped silently.
  * the t-statistic is computed on the DAILY CROSS-SECTIONAL MEAN series, not on
    pooled symbol-days -- 1,500 ETFs on one session are one observation, not 1,500.
    This is the r2381/r2433 lesson: the denominator is part of the measurement.
  * the pooled symbol-day mean is still printed beside it, because the gap between the
    two (a wider pool of young funds enters the pooled mean) is itself the finding.

Sleeve tiers
------------
The full pool averages a young, heterogeneous universe. A tier read by 2020-2026 mean
daily turnover answers the question the book actually asks -- "is the night bad for the
names I hold" -- and is printed as a DIAGNOSTIC ONLY: a tier that clears the bar is a
reason to preregister that tier next round, never a reason to declare this face GO.
That distinction is what keeps the frozen criterion below from turning into
"run until something clears".

Decision this can change
------------------------
The production book holds its sleeve continuously; every night it takes this gap for
free. If one night of the week is reliably negative, spending two commissions a week to
be flat over that night is a legitimate overlay. The verdict gates on sign stability
across years, because a one-decade calendar effect that flips in a sub-window is a
fitted pattern, not a calendar.

Frozen criteria (written before the run, on the FULL POOL only):
  GO        sign is negative in >= 5 of the >= 6 full years, |t| >= 6 on the daily
            mean series, and the net annualised value of avoiding that night (52 weeks,
            3.0 bp round-trip cost) is >= +2.0 pp/yr.
  NO_EDGE   anything else. A positive tier diagnostic does not overturn this verdict;
            it queues a tier-specific prereg for a later round.
"""
import contextlib
import csv
import datetime as dt
import io
import json
import math
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY = os.path.join(ROOT, "data", "daily")
OUT_JSON = os.path.join(ROOT, "results", "etf_weekday_overnight.json")

FIRST = "2020-01-02"
FLIP_THR = 0.35
COST_ROUND_TRIP = 0.0003      # 0.5 bp/side commission + 1.0 bp/side impact
WEEKS_PER_YEAR = 52.0
MIN_YEARS = 6
MIN_NEG_YEARS = 5
MIN_T = 6.0
MIN_NET_PP = 2.0
TIERS = (("top50", 50), ("top200", 200))

WD = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def stats(x):
    """Mean in bp and a t-statistic on the series as given (one obs per element)."""
    n = len(x)
    if n < 2:
        return {"n": n, "mean_bp": None, "t": None}
    mu = st.mean(x)
    sd = st.stdev(x)
    return {"n": n, "mean_bp": round(mu * 1e4, 4),
            "t": round(mu / (sd / math.sqrt(n)), 3) if sd > 0 else None}


def read_file(fn):
    """Rows from FIRST on; returns (rows, mean_amount) with rows sorted by date."""
    path = os.path.join(DAILY, fn)
    rows = []
    amt = []
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("date", "") >= FIRST:
                rows.append(r)
                try:
                    amt.append(float(r.get("amount") or 0.0))
                except ValueError:
                    pass
    rows.sort(key=lambda r: r["date"])
    return rows, (st.mean(amt) if amt else 0.0)


def panel_tail_dates():
    """Newest session per file, read from each CSV's tail.

    Cheap on purpose: this runs on every chain pass, so it reads 256 bytes per
    symbol instead of the whole panel. Nothing is recomputed -- the panel's date
    axis is the outside fact the face cannot derive from itself (r1311/r1850).
    """
    bars, total = {}, 0
    try:
        files = sorted(f for f in os.listdir(DAILY) if f.endswith(".csv"))
    except OSError:
        return bars, total
    for fn in files:
        total += 1
        try:
            with open(os.path.join(DAILY, fn), "rb") as fh:
                fh.seek(0, os.SEEK_END)
                fh.seek(max(0, fh.tell() - 256))
                chunk = fh.read().decode("utf-8", "replace")
        except OSError:
            continue
        lines = [ln for ln in chunk.splitlines() if ln.strip()]
        if not lines:
            continue
        last = lines[-1].split(",")[0]
        if len(last) == 10 and last[4] == "-":
            bars[last] = bars.get(last, 0) + 1
    return bars, total


def freshness_read(cutoff, bars, total, landing_share=0.5):
    """Three answers, because "behind" and "still arriving" need opposite repairs.

    A face priced on an older bar is STALE and the fix is to re-derive it. A bar
    that is only half landed is not stale at all -- rebuilding then would bake a
    partial session in and the face would look FRESH afterwards (r2396 shape).
    """
    if not bars:
        return ("unknown", "no panel bars readable")
    newest = max(bars)
    share = (bars[newest] / float(total)) if total else 0.0
    if not cutoff or newest <= cutoff:
        return ("ok", "panel %s == face %s" % (newest, cutoff))
    if share < landing_share:
        return ("landing", "panel still landing: %d/%d files on %s, face on %s"
                % (bars[newest], total, newest, cutoff))
    return ("stale", "panel has bars through %s (%d/%d files), face priced on %s"
            % (newest, bars[newest], total, cutoff))


def walk(rows, sink_prev, sink_open, sink_year=None, sink_pool=None):
    """Accumulate one symbol's overnight readings into the given sinks."""
    flips = 0
    prev = None
    prev_d = None
    for r in rows:
        try:
            o = float(r["open"])
            c = float(r["close"])
        except (TypeError, ValueError):
            prev, prev_d = None, r["date"]
            continue
        if prev and prev > 0 and o > 0:
            g = o / prev - 1.0
            if abs(g) > FLIP_THR:
                flips += 1
            else:
                pw = dt.date.fromisoformat(prev_d).weekday()
                ow = dt.date.fromisoformat(r["date"]).weekday()
                sink_prev.setdefault(pw, {}).setdefault(r["date"], []).append(g)
                sink_open.setdefault(ow, {}).setdefault(r["date"], []).append(g)
                if sink_year is not None:
                    sink_year.setdefault(r["date"][:4], {}).setdefault(pw, []).append(g)
                if sink_pool is not None:
                    sink_pool.setdefault(pw, []).append(g)
        prev, prev_d = c, r["date"]
    return flips


def main():
    files = sorted(f for f in os.listdir(DAILY) if f.endswith(".csv"))
    cache = {}
    amt_by_file = {}
    for fn in files:
        rows, mean_amt = read_file(fn)
        if len(rows) >= 250:
            cache[fn] = rows
            amt_by_file[fn] = mean_amt
    ranked = sorted(amt_by_file, key=lambda f: amt_by_file[f], reverse=True)

    prev_days, open_days, year_sink, pool = {}, {}, {}, {}
    flips = 0
    for fn in cache:
        flips += walk(cache[fn], prev_days, open_days, year_sink, pool)

    def series(sink, w):
        return [st.mean(v) for k, v in sorted((sink.get(w) or {}).items()) if v]

    by_prev = {}
    for w in range(5):
        row = stats(series(prev_days, w))
        row["pooled_mean_bp"] = round(st.mean(pool[w]) * 1e4, 4) if pool.get(w) else None
        row["pooled_n"] = len(pool.get(w) or [])
        by_prev[w] = row
    by_open = {w: {"pooled_mean_bp": (round(st.mean(pool[w]) * 1e4, 4) if pool.get(w) else None),
                   "n": len(pool.get(w) or [])} for w in range(5)}

    years = sorted(year_sink)
    by_year = {y: {w: (round(st.mean(year_sink[y][w]) * 1e4, 3)
                       if len(year_sink[y][w]) >= 200 else None)
                   for w in range(5)} for y in years}
    full_years = [y for y in years if all(by_year[y][w] is not None for w in range(5))]

    def night_read(bp, t, neg_years, n_years):
        net = (abs(bp) * 1e-4 - COST_ROUND_TRIP) * WEEKS_PER_YEAR * 100.0 if bp is not None else None
        return {"mean_bp": bp, "t": t, "neg_years": neg_years, "years": n_years,
                "net_ann_pp": round(net, 3) if net is not None else None}

    worst_w = min(range(5), key=lambda w: (by_prev[w]["mean_bp"]
                                           if by_prev[w]["mean_bp"] is not None else 1e9))
    full = night_read(by_prev[worst_w]["mean_bp"], by_prev[worst_w]["t"],
                      sum(1 for y in full_years if (by_year[y][worst_w] or 0.0) < 0.0),
                      len(full_years))

    go = (full["years"] >= MIN_YEARS and full["neg_years"] >= MIN_NEG_YEARS
          and full["t"] is not None and abs(full["t"]) >= MIN_T
          and full["net_ann_pp"] is not None and full["net_ann_pp"] >= MIN_NET_PP)

    tier_reads = {}
    for name, k in TIERS:
        sub_prev = {}
        for fn in ranked[:k]:
            if fn in cache:
                walk(cache[fn], sub_prev, {}, None, None)
        s = stats(series(sub_prev, worst_w))
        neg = 0
        for y in full_years:
            vals = []
            # yearly read for the tier is approximated from the same daily means
            for date, v in sorted((sub_prev.get(worst_w) or {}).items()):
                if date.startswith(y):
                    vals.append(st.mean(v))
            if vals and st.mean(vals) < 0:
                neg += 1
        tier_reads[name] = night_read(s["mean_bp"], s["t"], neg, len(full_years))
        tier_reads[name]["note"] = ("diagnostic: a tier that clears the bar queues a "
                                    "tier-specific prereg next round; it does not change "
                                    "this face's verdict")

    face = {
        "artifact": "etf_weekday_overnight",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "evidence_cutoff": max((d for w in prev_days for d in (prev_days.get(w) or {})),
                               default=None),
        "window": {"first": FIRST, "flip_thr": FLIP_THR, "cost_round_trip_bp": 3.0},
        "universe": {"files": len(files), "symbols_used": len(cache),
                     "bars_kept": sum(r["n"] for r in by_prev.values()),
                     "flip_bars_dropped": flips},
        "by_prev_close": {WD[w]: by_prev[w] for w in range(5)},
        "by_open": {WD[w]: by_open[w] for w in range(5)},
        "by_year": by_year,
        "full_years": full_years,
        "worst_night": {"prev_close_weekday": WD[worst_w], **full},
        "tiers_by_turnover": tier_reads,
        "criteria": {"min_years": MIN_YEARS, "min_neg_years": MIN_NEG_YEARS,
                     "min_abs_t": MIN_T, "min_net_pp": MIN_NET_PP,
                     "applies_to": "full pool only"},
        "verdict": "GO" if go else "NO_EDGE",
        "t_note": ("t is computed on the daily cross-sectional mean series -- one "
                   "observation per session, never one per symbol-day; the pooled "
                   "symbol-day mean is printed beside it so the two rulers stay visible"),
        "caveats": [
            "ETF universe is the symbols that exist in data/daily today (survivors); "
            "delisted funds are not in the panel.",
            "a weekly overlay is a second order of trades; the printed cost is the "
            "commission+impact model used everywhere in this repo, not a broker quote.",
            "sign stability is checked on the WORST night only; a night that is merely "
            "second-worst can be noise and must not be added to the overlay.",
            "the pooled symbol-day mean and the daily-mean series disagree by design "
            "when young funds enter; the verdict reads the daily-mean series only.",
        ],
    }

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print("universe: %d symbols, %d gaps kept, %d flips dropped"
          % (len(cache), face["universe"]["bars_kept"], flips))
    for w in range(5):
        r = by_prev[w]
        print("  prev %s -> open: daily-mean %6.2f bp (t=%6.2f) | pooled %6.2f bp"
              % (WD[w], r["mean_bp"] or 0.0, r["t"] or 0.0, r["pooled_mean_bp"] or 0.0))
    print("worst night %s: net %.2f pp/yr over %d/%d years -> %s"
          % (WD[worst_w], full["net_ann_pp"] or 0.0, full["neg_years"], full["years"],
             face["verdict"]))
    for name, r in tier_reads.items():
        print("  tier %-7s %s: %6.2f bp (t=%6.2f) net %.2f pp"
              % (name, WD[worst_w], r["mean_bp"] or 0.0, r["t"] or 0.0, r["net_ann_pp"] or 0.0))
    print("saved", OUT_JSON)
    return 0


def check():
    """Re-derive the verdict from the published face; never recompute a book."""
    if not os.path.exists(OUT_JSON):
        print("check FAIL: no face at", OUT_JSON)
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    wn = face.get("worst_night") or {}
    crit = face.get("criteria") or {}
    if not wn:
        probs.append("no worst_night block")
    else:
        if wn["neg_years"] < crit.get("min_neg_years", 0):
            probs.append("neg_years %s < min %s but no verdict flag"
                         % (wn["neg_years"], crit.get("min_neg_years")))
        t = wn.get("t")
        if t is None:
            probs.append("worst night carries no t")
        net = wn.get("net_ann_pp")
        if net is None:
            probs.append("worst night carries no net_ann_pp")
        else:
            want = (abs(wn.get("mean_bp") or 0.0) * 1e-4 - 0.0003) * 52.0 * 100.0
            if abs(want - net) > 1e-3:
                probs.append("net_ann_pp %.4f != recomputed %.4f" % (net, want))
        go_now = (wn.get("years", 0) >= crit.get("min_years", 0)
                  and wn.get("neg_years", 0) >= crit.get("min_neg_years", 0)
                  and t is not None and abs(t) >= crit.get("min_abs_t", 0)
                  and net is not None and net >= crit.get("min_net_pp", 0))
        claimed = face.get("verdict") == "GO"
        if claimed != go_now:
            probs.append("verdict %s disagrees with the frozen criteria (would be %s)"
                         % (face.get("verdict"), "GO" if go_now else "NO_EDGE"))
    days = face.get("by_prev_close") or {}
    if len(days) != 5:
        probs.append("by_prev_close has %d weekdays, expected 5" % len(days))
    for k, row in days.items():
        if row.get("mean_bp") is None or row.get("t") is None:
            probs.append("%s: missing daily-mean read" % k)
        if row.get("pooled_mean_bp") is None:
            probs.append("%s: missing pooled ruler beside it (two rulers must stay visible)" % k)
    tiers = face.get("tiers_by_turnover") or {}
    for name, r in tiers.items():
        if face.get("verdict") == "GO" and r.get("note", "").find("does not change") < 0:
            probs.append("tier %s lacks the 'does not change this verdict' note" % name)
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 3
    kind, why = freshness_read(face.get("evidence_cutoff"), *panel_tail_dates())
    if kind == "stale":
        # Named STALE on purpose: the chain pays for a rebuild only on that word
        # (r1850/r1934), and "the panel moved" is the cheap repair, not a defect.
        print("check STALE:", why)
        return 2
    print("check ok: %s, worst %s net %.2f pp, t=%.2f, %d/%d negative years (%s)"
          % (face.get("verdict"), wn.get("prev_close_weekday"), wn.get("net_ann_pp") or 0.0,
             wn.get("t") or 0.0, wn.get("neg_years") or 0, wn.get("years") or 0, why))
    return 0


def selftest():
    """Prove the freshness gate speaks in all three shapes before trusting it."""
    import shutil
    import tempfile

    legs = []

    def _check(name, ok, detail=""):
        legs.append((name, ok, detail))

    # 1-3: the pure decision. Three inputs must give three different answers.
    kind, _ = freshness_read("2026-12-01", {"2026-12-03": 90, "2026-12-02": 10}, 100)
    _check("drift reads STALE", kind == "stale", kind)
    kind, _ = freshness_read("2026-12-01", {"2026-12-03": 20, "2026-12-02": 80}, 100)
    _check("half-landed reads landing, not STALE", kind == "landing", kind)
    kind, _ = freshness_read("2026-12-03", {"2026-12-03": 99}, 100)
    _check("same bar reads ok", kind == "ok", kind)
    kind, _ = freshness_read("2026-12-03", {}, 0)
    _check("unreadable panel is not called ok", kind == "unknown", kind)

    # 4-6: the real check(), driven on a copy of the published face and a fake panel,
    # so the gate is shown to fire end to end (a guard never shown speaking is r1282).
    real = OUT_JSON
    real_face = json.load(open(real, encoding="utf-8")) if os.path.exists(real) else None
    if real_face is None:
        _check("published face present to drive check()", False, real)
    else:
        with tempfile.TemporaryDirectory() as td:
            panel = os.path.join(td, "daily")
            os.makedirs(panel)
            for i in range(4):
                with open(os.path.join(panel, "sh%06d.csv" % i), "w", encoding="utf-8") as fh:
                    fh.write("date,open,close,amount\n2026-12-02,1,1,1e6\n2026-12-09,1,1,1e6\n")
            globals()["DAILY"] = panel
            try:
                for tag, cutoff, want_rc, want_word in (
                        ("drift", "2026-12-01", 2, "STALE"),
                        ("current", "2026-12-09", 0, "== face"),
                        ("landing", "2026-12-01", 0, "still landing")):
                    face = dict(real_face, evidence_cutoff=cutoff)
                    if tag == "landing":
                        # only one of the four files carries the newest bar
                        for i in (1, 2, 3):
                            p = os.path.join(panel, "sh%06d.csv" % i)
                            with open(p, "w", encoding="utf-8") as fh:
                                fh.write("date,open,close,amount\n2026-12-02,1,1,1e6\n")
                    out = os.path.join(td, "face.json")
                    with open(out, "w", encoding="utf-8") as fh:
                        json.dump(face, fh, ensure_ascii=False)
                    globals()["OUT_JSON"] = out
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = check()
                    text = buf.getvalue()
                    _check("check() on %s -> rc %d and says %r" % (tag, want_rc, want_word),
                           rc == want_rc and want_word in text,
                           "rc=%s text=%s" % (rc, text.strip().splitlines()[-1][:90]))
            finally:
                globals()["DAILY"] = os.path.join(ROOT, "data", "daily")
                globals()["OUT_JSON"] = real

    bad = [x for x in legs if not x[1]]
    for name, ok, detail in legs:
        print(("  PASS " if ok else "  FAIL ") + name + ("  [" + detail + "]" if detail and not ok else ""))
    print("selftest: %d/%d pass" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 3


if __name__ == "__main__":
    import sys as _sys
    arg = (_sys.argv[1].lstrip("-") if len(_sys.argv) > 1 else "")
    if arg == "check":
        raise SystemExit(check())
    if arg == "selftest":
        raise SystemExit(selftest())
    raise SystemExit(main())
