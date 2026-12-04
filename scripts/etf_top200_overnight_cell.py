"""Is the Thursday-night gap real for the names the book can actually hold?

Why this exists
---------------
`etf_weekday_overnight` (r2454) answered the full-pool question with NO_EDGE and
printed a tier DIAGNOSTIC: among the 200 largest ETFs the Thursday-close ->
Friday-open gap read -10.18 bp (t=-2.90). That tier was ranked by 2020-2026 MEAN
turnover, i.e. with the future in hand, so it could not be acted on. The prereg
`research/PREREG-20261204-ETF-TOP200-OVERNIGHT.md` was written first and says what
this cell may claim: one hypothesis, one k, causal ranking, four frozen legs.

What is measured
----------------
For every session t from 2020-01-02 on:
    g[t] = open[t] / close[t-1] - 1
    adv[t-1] = mean(amount over the symbol's own last 60 sessions strictly before t)

The tier is the top `K` names by `adv[t-1]` -- nothing at t or later is used to pick
them. The reading is the daily CROSS-SECTIONAL mean over the tier (one observation per
session, never one per symbol-day: r2381/r2433 denominator rule).

The rival reading is printed beside it: the same statistic with the parent's STATIC
2020-2026 mean-turnover ranking. The difference between the two rulers is the whole
point of the cell -- if the effect lives only in the static tier, the tier was picked
with the future.

Decision this can change
------------------------
If the causal tier clears the frozen bar, being flat over Thursday night for the top-200
sleeve is an overlay worth two commissions a week. If it does not, the parent's tier
number was a look-ahead artefact and stays a diagnostic forever.
"""
import bisect
import contextlib
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import random
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY = os.path.join(ROOT, "data", "daily")
OUT_JSON = os.path.join(ROOT, "results", "etf_top200_overnight_cell.json")
PREREG = os.path.join(ROOT, "research", "PREREG-20261204-ETF-TOP200-OVERNIGHT.md")

FIRST = "2020-01-02"
FLIP_THR = 0.35
K = 200
K_STATIC_RIVAL = (50, 200)
ADV_WIN = 60
BLOCK = 5
N_PERM = 1000
SEED = 20261204
COST_ROUND_TRIP = 0.0003
WEEKS_PER_YEAR = 52.0

MIN_YEARS = 6
MIN_NEG_YEARS = 5
MIN_T = -3.0
MIN_NET_PP = 2.0
MAX_P = 0.01

WD = ["Mon", "Tue", "Wed", "Thu", "Fri"]

# Same three-state freshness gate as the parent face (r1850/r1934): the chain pays for a
# rebuild only on the word STALE, and a half-landed bar must never be baked in (r2396).
import etf_weekday_overnight as _parent  # noqa: E402  (same directory, same ruler)


def stats(x):
    n = len(x)
    if n < 2:
        return {"n": n, "mean_bp": None, "t": None}
    mu = st.mean(x)
    sd = st.stdev(x)
    return {"n": n, "mean_bp": round(mu * 1e4, 4),
            "t": round(mu / (sd / math.sqrt(n)), 3) if sd > 0 else None}


def load_panel():
    """Per-symbol arrays of (date, open, close, amount) from FIRST on, plus flips."""
    syms = {}
    flips = 0
    try:
        files = sorted(f for f in os.listdir(DAILY) if f.endswith(".csv"))
    except OSError:
        return syms, 0
    for fn in files:
        dates, opens, closes, amts = [], [], [], []
        try:
            with open(os.path.join(DAILY, fn), encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    d = r.get("date", "")
                    if d < FIRST:
                        continue
                    try:
                        o = float(r["open"])
                        c = float(r["close"])
                    except (TypeError, ValueError, KeyError):
                        continue
                    if o <= 0 or c <= 0:
                        continue
                    try:
                        a = float(r.get("amount") or 0.0)
                    except ValueError:
                        a = 0.0
                    dates.append(d)
                    opens.append(o)
                    closes.append(c)
                    amts.append(a)
        except OSError:
            continue
        if len(dates) < ADV_WIN + 2:
            continue
        syms[fn] = (dates, opens, closes, amts)
    return syms, flips


def sessions_of(syms):
    return sorted({d for v in syms.values() for d in v[0]})


def tier_series(syms, sessions, ranked_static=None, k=K, win=ADV_WIN):
    """Daily cross-sectional mean gap for a tier, keyed by the weekday that closed in.

    ranked_static: {date-agnostic file list} for the rival reading; None = causal ADV.
    """
    if ranked_static is not None:
        syms = {f: v for f, v in syms.items() if f in ranked_static}
    prefix = {}
    for fn, (dates, _o, _c, amts) in syms.items():
        acc = [0.0]
        for a in amts:
            acc.append(acc[-1] + a)
        prefix[fn] = acc

    by_prev = {}
    for i, d in enumerate(sessions):
        if i == 0:
            continue
        pw = dt.date.fromisoformat(sessions[i - 1]).weekday()
        picked = []
        for fn, (dates, opens, closes, _amts) in syms.items():
            j = bisect.bisect_left(dates, d)
            if j >= len(dates) or dates[j] != d or j < 2:
                continue
            if j < win:
                continue
            prev_close = closes[j - 1]
            g = opens[j] / prev_close - 1.0
            if abs(g) > FLIP_THR:
                continue
            acc = prefix[fn]
            adv = (acc[j] - acc[j - win]) / float(win)
            picked.append((adv, g))
        if not picked:
            continue
        picked.sort(key=lambda t: t[0], reverse=True)
        top = picked[:k]
        by_prev.setdefault(pw, {})[d] = st.mean(g for _, g in top)
    return by_prev


def series_of(sink, w):
    return [v for _d, v in sorted((sink.get(w) or {}).items())]


def flat_series(sink):
    """All-weekday series in session order plus the positions that fall on Thursday.

    The permutation needs a series where the null can mean zero: only the union of all
    weekdays supplies that. Reading the Thursday slice alone cannot (its every shuffle
    keeps the same mean).
    """
    rows = sorted((d, w, v) for w, m in sink.items() for d, v in m.items())
    full = [v for _d, _w, v in rows]
    pos = [i for i, (_d, w, _v) in enumerate(rows) if w == 3]
    return full, pos


def perm_p(full, positions, n=N_PERM, seed=SEED):
    """One-sided p for "this weekday subset is literally lower than a random one".

    The null must be able to say ZERO effect, so it may not permute the weekday series
    itself: any shuffle of those values has the same mean and would report p~0.5 for a
    real dip (caught by the first run of this cell, r2457). A plain circular rotation of
    the calendar is also wrong here: rotating by a multiple of 5 re-reads the very same
    Thursdays, so a weekly-periodic effect can never be detected (caught by the selftest
    control in the same round). What is drawn instead is a RANDOM BLOCK SUBSET: the same
    number of sessions as the weekday slice, taken as consecutive 5-session blocks from
    random starts. That keeps the series' local autocorrelation, randomises the calendar,
    and lets the null sit at the all-weekday mean.
    """
    if not full or not positions or len(positions) < 5:
        return None, None
    rng = random.Random(seed)
    obs = st.mean(full[p] for p in positions)
    n_full = len(full)
    n_blocks = max(1, len(positions) // BLOCK)
    hits = 0
    for _ in range(n):
        picks = []
        for _b in range(n_blocks):
            s = rng.randrange(n_full)
            picks.extend(full[(s + j) % n_full] for j in range(BLOCK))
        if st.mean(picks) <= obs:
            hits += 1
    return round((hits + 1.0) / (n + 1.0), 4), n


def year_means(sink, w):
    out = {}
    for d, v in sorted((sink.get(w) or {}).items()):
        out.setdefault(d[:4], []).append(v)
    return {y: st.mean(v) for y, v in out.items()}


def verdict_from(read, criteria):
    """The frozen predicate, in one place, so selftest can drive it both ways."""
    t = read.get("t")
    p = read.get("p_one_sided")
    net = read.get("net_ann_pp")
    return bool(
        read.get("years", 0) >= criteria["min_years"]
        and read.get("neg_years", 0) >= criteria["min_neg_years"]
        and t is not None and t <= criteria["max_t"]
        and p is not None and p <= criteria["max_p"]
        and net is not None and net >= criteria["min_net_pp"]
    )


def build():
    syms, _ = load_panel()
    sessions = sessions_of(syms)
    causal = tier_series(syms, sessions, None, K)
    w_thu = 3
    ser = series_of(causal, w_thu)
    s = stats(ser)
    full, pos = flat_series(causal)
    p, nperm = perm_p(full, pos)
    ym = year_means(causal, w_thu)
    full_years = sorted(y for y, _v in ym.items() if len(ym) and y)
    neg_years = sum(1 for y in full_years if ym[y] < 0.0)
    net = ((abs(s["mean_bp"]) * 1e-4 - COST_ROUND_TRIP) * WEEKS_PER_YEAR * 100.0
           if s["mean_bp"] is not None else None)
    read = {"weekday": WD[w_thu], "mean_bp": s["mean_bp"], "t": s["t"], "n": s["n"],
            "p_one_sided": p, "perm_n": nperm,
            "neg_years": neg_years, "years": len(full_years),
            "net_ann_pp": round(net, 3) if net is not None else None,
            "by_year_bp": {y: round(v * 1e4, 3) for y, v in sorted(ym.items())}}

    criteria = {"min_years": MIN_YEARS, "min_neg_years": MIN_NEG_YEARS,
                "max_t": MIN_T, "max_p": MAX_P, "min_net_pp": MIN_NET_PP,
                "cost_round_trip_bp": round(COST_ROUND_TRIP * 1e4, 4),
                "applies_to": "causal top-%d by trailing %d-session ADV, Thursday night only" % (K, ADV_WIN)}
    verdict = "GO" if verdict_from(read, criteria) else "NO_EDGE"

    # rival reading: the parent's static 2020-2026 mean-turnover ranking (look-ahead)
    amt_mean = {}
    for fn, (dates, _o, _c, amts) in syms.items():
        amt_mean[fn] = st.mean(amts) if amts else 0.0
    static_rank = sorted(amt_mean, key=lambda f: amt_mean[f], reverse=True)
    rivals = {}
    for k in K_STATIC_RIVAL:
        sub = tier_series(syms, sessions, set(static_rank[:k]), k)
        ss = stats(series_of(sub, w_thu))
        rivals["static_adv_top%d" % k] = {
            "mean_bp": ss["mean_bp"], "t": ss["t"], "n": ss["n"],
            "note": "ranked by the whole-window mean turnover (contains the future); "
                    "printed to show what the causal ruler changes, never to decide"}

    prereg_sha = None
    prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_top200_overnight_cell",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": max((d for v in causal.values() for d in v), default=None),
        "prereg": {"path": "research/PREREG-20261204-ETF-TOP200-OVERNIGHT.md",
                   "sha256": prereg_sha, "mtime": prereg_mtime},
        "universe": {"symbols": len(syms), "sessions": len(sessions), "k": K, "adv_win": ADV_WIN},
        "thursday_read": read,
        "rival_reads": rivals,
        "criteria": criteria,
        "verdict": verdict,
        "null": {"kind": "circular rotation of the all-weekday series, read at the same "
                         "Thursday positions",
                 "n": nperm, "all_weekday_sessions": len(full),
                 "why_not_shuffle_the_thursday_series": "every shuffle of that series keeps "
                                                        "its mean, so it can never say zero"},
        "claim": ("confirmatory, not discovery: one cell of a 10-comparison family already "
                  "seen in r2454; the tier number there was look-ahead and this cell is the "
                  "first actable reading"),
        "caveats": [
            "ETF pool is the symbols present in data/daily today (survivors); delisted funds are absent.",
            "|gap| > 0.35 dropped as a quote-face flip, counted nowhere else (same rule as the parent).",
            "the overlay is one extra round trip per week; 3.0 bp is this repo's commission+impact model, not a broker quote.",
            "no month-position decomposition: a month-end rebalancing flow can wear a Thursday mask (separate cell).",
        ],
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return face


def main():
    face = build()
    r = face["thursday_read"]
    print("universe: %d symbols, %d sessions, tier top%d by trailing %dd ADV"
          % (face["universe"]["symbols"], face["universe"]["sessions"], K, ADV_WIN))
    print("Thu night: %.2f bp (t=%s) p=%s n=%d net %.2f pp/yr, %d/%d negative years"
          % (r["mean_bp"] or 0.0, r["t"], r["p_one_sided"], r["n"],
             r["net_ann_pp"] or 0.0, r["neg_years"], r["years"]))
    for name, v in face["rival_reads"].items():
        print("  rival %-18s %6.2f bp (t=%s) n=%d" % (name, v["mean_bp"] or 0.0, v["t"], v["n"]))
    print("verdict:", face["verdict"], "->", OUT_JSON)
    return 0


def check():
    if not os.path.exists(OUT_JSON):
        print("check FAIL: no face at", OUT_JSON)
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    r = face.get("thursday_read") or {}
    crit = face.get("criteria") or {}
    if not r:
        probs.append("no thursday_read block")
    else:
        if r.get("mean_bp") is None or r.get("t") is None:
            probs.append("thursday read carries no mean/t")
        if r.get("p_one_sided") is None:
            probs.append("thursday read carries no permutation p")
        net = r.get("net_ann_pp")
        if net is None:
            probs.append("thursday read carries no net_ann_pp")
        else:
            want = (abs(r.get("mean_bp") or 0.0) * 1e-4 - COST_ROUND_TRIP) * WEEKS_PER_YEAR * 100.0
            if abs(want - net) > 1e-3:
                probs.append("net_ann_pp %.4f != recomputed %.4f" % (net, want))
        want_v = "GO" if verdict_from(r, crit) else "NO_EDGE"
        if face.get("verdict") != want_v:
            probs.append("verdict %s disagrees with the frozen predicate (would be %s)"
                         % (face.get("verdict"), want_v))
        by_year = r.get("by_year_bp") or {}
        if by_year and r.get("neg_years") is not None:
            recomputed = sum(1 for v in by_year.values() if v < 0)
            if recomputed != r["neg_years"]:
                probs.append("neg_years %s != %d recomputed from by_year_bp"
                             % (r["neg_years"], recomputed))
    if not face.get("prereg", {}).get("sha256"):
        probs.append("no prereg sha recorded (cannot show the criteria predate the run)")
    if probs:
        print("check FAILED:")
        for x in probs:
            print("  -", x)
        return 3
    kind, why = _parent.freshness_read(face.get("evidence_cutoff"),
                                       *_parent.panel_tail_dates())
    if kind == "stale":
        print("check STALE:", why)
        return 2
    print("check ok: %s, Thu %.2f bp t=%s p=%s, %d/%d negative years (%s)"
          % (face.get("verdict"), r.get("mean_bp") or 0.0, r.get("t"), r.get("p_one_sided"),
             r.get("neg_years") or 0, r.get("years") or 0, why))
    return 0


def selftest():
    import shutil
    import tempfile

    legs = []

    def _check(name, ok, detail=""):
        legs.append((name, ok, detail))

    crit = {"min_years": MIN_YEARS, "min_neg_years": MIN_NEG_YEARS,
            "max_t": MIN_T, "max_p": MAX_P, "min_net_pp": MIN_NET_PP}

    # 1-4: the frozen predicate must answer all four ways, or it is either a rubber stamp
    # or a wall. Each leg flips exactly one input.
    good = {"years": 7, "neg_years": 6, "t": -4.2, "p_one_sided": 0.001, "net_ann_pp": 4.7}
    _check("a clean pass reads GO", verdict_from(good, crit) is True)
    _check("t=-1.2 with everything else equal must not pass",
           verdict_from(dict(good, t=-1.2), crit) is False)
    _check("p=0.20 must not pass even with t=-4.2",
           verdict_from(dict(good, p_one_sided=0.20), crit) is False)
    _check("3/7 negative years must not pass even with a big t",
           verdict_from(dict(good, neg_years=3), crit) is False)

    # 5: the permutation null must be able to say "zero". A planted weekly dip must come
    # out small, and the same series with the dip flattened must come out large. The
    # first version of this cell shuffled the Thursday slice itself and reported p=0.50
    # for a -8 bp dip -- an unchanged mean can never be a null (recorded in r2457).
    # The series must carry noise: a perfectly period-5 pattern is invariant under every
    # rotation, so a control built from one cannot distinguish a shift from the pattern.
    rng = random.Random(11)
    noise = [rng.gauss(0.0, 6e-4) for _ in range(400)]
    planted = [v + (-12e-4 if i % 5 == 3 else 0.0) for i, v in enumerate(noise)]
    flat = list(noise)
    pos = list(range(3, 400, 5))
    p_planted, n1 = perm_p(planted, pos, n=200, seed=7)
    p_flat, _n2 = perm_p(flat, pos, n=200, seed=7)
    _check("permutation p is small on a planted weekly dip, large on the same series without it",
           p_planted is not None and p_flat is not None and p_planted <= 0.01 < p_flat,
           "planted=%s flat=%s n=%s" % (p_planted, p_flat, n1))

    # 6-8: the real check(), driven end to end on a copy plus a fake panel.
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
            old_daily = _parent.DAILY
            _parent.DAILY = panel
            try:
                cases = [
                    ("drift", dict(real_face, evidence_cutoff="2026-12-01"), 2, "STALE"),
                    ("current", dict(real_face, evidence_cutoff="2026-12-09"), 0, "check ok"),
                    ("verdict flipped by hand",
                     dict(real_face, verdict="GO" if real_face.get("verdict") != "GO" else "NO_EDGE"), 3, "disagrees"),
                ]
                for tag, face, want_rc, want_word in cases:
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
                _parent.DAILY = old_daily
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
