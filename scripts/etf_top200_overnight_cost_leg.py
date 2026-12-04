"""Does the top-200 Thursday-night gap survive the spread the tape actually quotes?

Why this exists
---------------
`etf_top200_overnight_cell` (r2457) read the Thursday-close -> Friday-open gap for the
causal top-200 ADV tier at **-8.38 bp** (t=-2.68, p=0.015) and charged a flat
**3.0 bp round trip** that the repo assumed, not one it measured. Its own "next step"
says: swap the assumption for the measured channel cost and re-run the four legs; if it
still does not clear, close the direction.

`etf_book_cost_tape` already builds the estimator this leg needs (Corwin-Schultz 2012
effective spread from daily high/low, 20-day rolling median, lagged one bar). This cell
reuses that estimator unchanged -- one definition of "what a side costs" in the repo.

What is measured
----------------
For every session t from 2020-01-02 on, same tier rule as the parent:
    g[t]    = open[t] / close[t-1] - 1
    adv[t-1]= mean(amount over the symbol's own last 60 sessions strictly before t)
    sp[t]   = Corwin-Schultz relative spread, 20-day rolling median, shifted one bar
    cost_rt[t] = 2 * (sp[t] / 2 + IMPACT)          # per-side half-spread + impact, x2

The tier cost is the equal-weight mean of the selected names' cost_rt (the parent's tier
is equal weight too). Net = (|mean_gap_bp| - mean_cost_rt_bp) * 52 * 100.

The decision this can change
----------------------------
If the measured cost pushes the net below +2.0 pp/yr, the direction is CLOSED and stops
taking compute. If the tape is cheaper than the 3.0 bp assumption, the cell turns GO and
the overlay is worth two commissions a week. The criteria were frozen in
`research/PREREG-20261204-ETF-TOP200-OVERNIGHT-COST.md` before this ran.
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
OUT_JSON = os.path.join(ROOT, "results", "etf_top200_overnight_cost_leg.json")
PREREG = os.path.join(ROOT, "research", "PREREG-20261204-ETF-TOP200-OVERNIGHT-COST.md")
PARENT_JSON = os.path.join(ROOT, "results", "etf_top200_overnight_cell.json")

FIRST = "2020-01-02"
FLIP_THR = 0.35
K = 200
ADV_WIN = 60
BLOCK = 5
N_PERM = 1000
SEED = 20261204
WEEKS_PER_YEAR = 52.0

# cost model: per-side half-spread (measured) + impact (assumed, same as the parent)
IMPACT_BP_SIDE = 1.0
CS_WINDOW = 20
MAX_SPREAD = 0.0100        # 100 bp cap: above this the high/low pair is an artefact

MIN_YEARS = 6
MIN_NEG_YEARS = 5
MIN_T = -3.0
MIN_NET_PP = 2.0
MAX_P = 0.01

# Estimator validity gate (addendum §7 in the prereg). Corwin-Schultz reads the daily
# high-low range, so on an instrument whose daily range is ~100 bp it can report a
# "spread" that is mostly volatility. The most liquid ETF in the pool (510300) trades a
# bid-ask far inside 5 bp; if the estimator reads more than that on the top-10 ADV names,
# it is not measuring a spread and the cost arm must not decide anything.
VALIDITY_TOP_N = 10
MAX_PLAUSIBLE_SPREAD_BP = 5.0
NON_DEGENERATE_RANGE_BP = 30.0   # below this the high/low pair is a static series (money funds)

WD = ["Mon", "Tue", "Wed", "Thu", "Fri"]

import etf_weekday_overnight as _parent  # noqa: E402  (freshness_read / panel_tail_dates, same ruler)
import etf_top200_overnight_cell as _cell  # noqa: E402  (stats / perm_p / verdict_from, one definition)


# ------------------------------------------------------------------ Corwin-Schultz
def rolling_median(xs, window):
    """Rolling median over a plain list, None-safe (mirrors pandas rolling(window).median())."""
    n = len(xs)
    out = [None] * n
    minp = max(5, window // 2)
    buf = []
    for i in range(n):
        v = xs[i]
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            buf.append(v)
        else:
            buf.append(None)
        if len(buf) > window:
            buf.pop(0)
        good = [b for b in buf if b is not None]
        if len(good) >= minp:
            out[i] = st.median(good)
    return out


def cs_spread(highs, lows, window=CS_WINDOW, cap=MAX_SPREAD):
    """Relative effective spread per bar (Corwin-Schultz 2012), rolling median, lagged one.

    Same estimator as `scripts/etf_book_cost_tape.py::cs_spread`; reimplemented on plain
    lists so this cell does not drag pandas/numpy in. Values are stored as None when the
    estimator cannot be computed (zero/negative range, missing bar).
    """
    n = len(highs)
    k = 3.0 - 2.0 * math.sqrt(2.0)
    raw = [None] * n
    for i in range(n - 1):
        h, l = highs[i], lows[i]
        h2_, l2_ = highs[i + 1], lows[i + 1]
        if None in (h, l, h2_, l2_) or h <= 0 or l <= 0 or h2_ <= 0 or l2_ <= 0:
            continue
        try:
            hl = (math.log(h) - math.log(l)) ** 2
            hl_next = (math.log(h2_) - math.log(l2_)) ** 2
            beta = hl + hl_next
            hh = max(h, h2_)
            ll = min(l, l2_)
            gamma = (math.log(hh) - math.log(ll)) ** 2
            alpha = (math.sqrt(2.0 * beta) - math.sqrt(beta)) / k - math.sqrt(gamma / k)
            s = 2.0 * (math.exp(alpha) - 1.0) / (1.0 + math.exp(alpha))
        except (ValueError, OverflowError):
            continue
        if s != s or s in (float("inf"), float("-inf")):
            continue
        raw[i] = min(max(s, 0.0), cap)
    sm = rolling_median(raw, window)
    # lag one bar: a decision on t must not see t+1's range
    return [sm[i - 1] if i > 0 else None for i in range(n)]


# ------------------------------------------------------------------------ panel
def load_panel():
    syms = {}
    try:
        files = sorted(f for f in os.listdir(DAILY) if f.endswith(".csv"))
    except OSError:
        return syms
    for fn in files:
        dates, opens, highs, lows, closes, amts = [], [], [], [], [], []
        try:
            with open(os.path.join(DAILY, fn), encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    d = r.get("date", "")
                    if d < FIRST:
                        continue
                    try:
                        o = float(r["open"])
                        c = float(r["close"])
                        hi = float(r["high"])
                        lo = float(r["low"])
                    except (TypeError, ValueError, KeyError):
                        continue
                    if o <= 0 or c <= 0 or hi <= 0 or lo <= 0:
                        continue
                    try:
                        a = float(r.get("amount") or 0.0)
                    except ValueError:
                        a = 0.0
                    dates.append(d)
                    opens.append(o)
                    highs.append(hi)
                    lows.append(lo)
                    closes.append(c)
                    amts.append(a)
        except OSError:
            continue
        if len(dates) < ADV_WIN + 2:
            continue
        spread = cs_spread(highs, lows)
        acc = [0.0]
        for a in amts:
            acc.append(acc[-1] + a)
        rng_bp = [abs(h - l) / c * 1e4 for h, l, c in zip(highs, lows, closes)
                  if c > 0 and l > 0][-250:]
        syms[fn] = {"dates": dates, "open": opens, "close": closes,
                    "amt": amts, "spread": spread, "acc": acc,
                    "med_range_bp": st.median(rng_bp) if rng_bp else 0.0}
    return syms


def sessions_of(syms):
    return sorted({d for v in syms.values() for d in v["dates"]})


def tier_series(syms, sessions, k=K, win=ADV_WIN):
    """Daily cross-sectional mean of (gap, cost_rt) for the causal ADV tier, keyed by weekday.

    cost_rt is per-session (fraction, round trip). None spreads are treated as missing and
    that name is left out of the cost average for the session (it still counts for the gap
    average -- the parent's tier is defined on gap, not on spread coverage).
    """
    by_prev = {}
    for i, d in enumerate(sessions):
        if i == 0:
            continue
        pw = dt.date.fromisoformat(sessions[i - 1]).weekday()
        picked = []
        for fn, v in syms.items():
            dates, opens, closes = v["dates"], v["open"], v["close"]
            j = bisect.bisect_left(dates, d)
            if j >= len(dates) or dates[j] != d or j < win:
                continue
            prev_close = closes[j - 1]
            g = opens[j] / prev_close - 1.0
            if abs(g) > FLIP_THR:
                continue
            acc = v["acc"]
            adv = (acc[j] - acc[j - win]) / float(win)
            picked.append((adv, g, v["spread"][j]))
        if not picked:
            continue
        picked.sort(key=lambda t: t[0], reverse=True)
        top = picked[:k]
        gap_mean = st.mean(g for _, g, _ in top)
        spreads = [sp for _, _, sp in top if sp is not None]
        cost_mean = None
        if spreads:
            cost_mean = st.mean(2.0 * (s / 2.0 + IMPACT_BP_SIDE * 1e-4) for s in spreads)
        by_prev.setdefault(pw, {})[d] = {"gap": gap_mean, "cost": cost_mean,
                                         "n_cost": len(spreads), "k": len(top)}
    return by_prev


def series_of(sink, w, field):
    return [r[field] for _d, r in sorted((sink.get(w) or {}).items()) if r.get(field) is not None]


def year_means(sink, w, field):
    out = {}
    for d, r in sorted((sink.get(w) or {}).items()):
        if r.get(field) is None:
            continue
        out.setdefault(d[:4], []).append(r[field])
    return {y: st.mean(v) for y, v in out.items()}


def flat_series(sink, w):
    """All-weekday gap series in session order plus the positions that fall on weekday w.

    Only the union of all weekdays supplies a null that can mean zero (r2457).
    """
    rows = sorted((d, wd, v["gap"]) for wd, m in sink.items() for d, v in m.items())
    full = [v for _d, _wd, v in rows]
    pos = [i for i, (_d, wd, _v) in enumerate(rows) if wd == w]
    return full, pos


def estimator_validity(syms, sessions):
    """Can this estimator certify a spread at all? (prereg addendum §7)

    A range-based estimator is only informative on instruments whose daily range is
    non-degenerate: money-market ETFs (511880/511990/511360) print a high==low bar most
    days, so Corwin-Schultz trivially reads ~0 and says nothing about whether it measures
    a spread. The gate therefore takes the most liquid **equity** names -- top
    `VALIDITY_TOP_N` by whole-window mean turnover among symbols whose median daily range
    clears `NON_DEGENERATE_RANGE_BP` -- and reads their median Corwin-Schultz spread. If
    that median is above `MAX_PLAUSIBLE_SPREAD_BP` the estimator is reading daily
    volatility, not the bid-ask, and the cost arm cannot decide.
    """
    amt_mean = {fn: (st.mean(v["amt"]) if v["amt"] else 0.0) for fn, v in syms.items()}
    ranged = {fn: amt_mean[fn] for fn, v in syms.items()
              if v["med_range_bp"] >= NON_DEGENERATE_RANGE_BP}
    top = sorted(ranged, key=lambda f: ranged[f], reverse=True)[:VALIDITY_TOP_N]
    per_name = {}
    for fn in top:
        sp = [x for x in syms[fn]["spread"][-250:] if x is not None]
        if sp:
            per_name[fn] = round(st.median(sp) * 1e4, 3)
    if not per_name:
        return {"valid": None, "why": "no non-degenerate liquid names to validate on",
                "per_name_bp": {}, "median_bp": None,
                "threshold_bp": MAX_PLAUSIBLE_SPREAD_BP,
                "excluded_degenerate_range_bp": NON_DEGENERATE_RANGE_BP}
    med = st.median(list(per_name.values()))
    valid = med <= MAX_PLAUSIBLE_SPREAD_BP
    return {
        "valid": valid,
        "median_bp": round(med, 3),
        "threshold_bp": MAX_PLAUSIBLE_SPREAD_BP,
        "per_name_bp": per_name,
        "why": ("the estimator reads a plausible bid-ask on the liquid names"
                if valid else
                "the estimator reads %.2f bp on the %d most liquid equity names -- a daily "
                "range, not a bid-ask; the cost arm cannot decide" % (med, len(per_name))),
    }


def build():
    syms = load_panel()
    sessions = sessions_of(syms)
    validity = estimator_validity(syms, sessions)
    tiers = tier_series(syms, sessions)
    w_thu = 3
    gap_ser = series_of(tiers, w_thu, "gap")
    cost_ser = series_of(tiers, w_thu, "cost")
    s = _cell.stats(gap_ser)
    cost_bp = round(st.mean(cost_ser) * 1e4, 4) if cost_ser else None
    full, pos = flat_series(tiers, w_thu)
    p, nperm = _cell.perm_p(full, pos)
    ym = year_means(tiers, w_thu, "gap")
    years = sorted(ym)
    neg_years = sum(1 for y in years if ym[y] < 0.0)
    net = (abs(s["mean_bp"]) - cost_bp) * 1e-4 * WEEKS_PER_YEAR * 100.0 if (
        s["mean_bp"] is not None and cost_bp is not None) else None
    read = {"weekday": WD[w_thu], "mean_bp": s["mean_bp"], "t": s["t"], "n": s["n"],
            "p_one_sided": p, "perm_n": nperm,
            "cost_rt_bp": cost_bp, "cost_n_sessions": len(cost_ser),
            "neg_years": neg_years, "years": len(years),
            "net_ann_pp": round(net, 3) if net is not None else None,
            "by_year_bp": {y: round(v * 1e4, 3) for y, v in sorted(ym.items())}}

    criteria = {"min_years": MIN_YEARS, "min_neg_years": MIN_NEG_YEARS,
                "max_t": MIN_T, "max_p": MAX_P, "min_net_pp": MIN_NET_PP,
                "cost_model": "measured Corwin-Schultz half-spread (%d-session rolling median, "
                              "lagged 1 bar, cap %.0f bp) + %.1f bp/side impact, x2 round trip"
                              % (CS_WINDOW, MAX_SPREAD * 1e4, IMPACT_BP_SIDE),
                "applies_to": "causal top-%d by trailing %d-session ADV, Thursday night only"
                              % (K, ADV_WIN)}
    verdict = "GO" if _cell.verdict_from(read, criteria) else "NO_EDGE"
    closed = (verdict == "NO_EDGE" and cost_bp is not None and cost_bp >= 3.0)
    # §7: a failing validity gate forbids any cost-based verdict. The statistical legs
    # still stand on their own (that is the parent's NO_EDGE); what cannot be said is
    # whether the measured cost kills the direction.
    if validity.get("valid") is False:
        verdict = "INDETERMINATE"
        closed = False
        verdict_note = ("INDETERMINATE_COST: the Corwin-Schultz estimator reads %.2f bp on the "
                        "%d most liquid names (a daily range, not a bid-ask), so the cost arm "
                        "cannot decide; the statistical legs (t/p) still read NO_EDGE, so the "
                        "direction stays open at the statistical boundary and is NOT closed"
                        % (validity["median_bp"], len(validity["per_name_bp"])))
    elif closed:
        verdict_note = ("NO_EDGE_CLOSED: the measured channel cost is at least the 3.0 bp the "
                        "parent assumed and the net falls under +2.0 pp/yr -> close the direction")
    elif verdict == "NO_EDGE":
        verdict_note = "NO_EDGE: the measured cost does not change the statistical read"
    else:
        verdict_note = "GO: the tape is cheaper than the 3.0 bp assumption and the four legs clear"


    parent = None
    if os.path.exists(PARENT_JSON):
        try:
            with open(PARENT_JSON, encoding="utf-8") as fh:
                pf = json.load(fh)
            pr = pf.get("thursday_read") or {}
            parent = {"path": "results/etf_top200_overnight_cell.json",
                      "verdict": pf.get("verdict"),
                      "mean_bp": pr.get("mean_bp"), "t": pr.get("t"),
                      "assumed_cost_bp": (pf.get("criteria") or {}).get("cost_round_trip_bp")}
        except (OSError, ValueError):
            parent = None

    prereg_sha = None
    prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_top200_overnight_cost_leg",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": max((d for m in tiers.values() for d in m), default=None),
        "prereg": {"path": "research/PREREG-20261204-ETF-TOP200-OVERNIGHT-COST.md",
                   "sha256": prereg_sha, "mtime": prereg_mtime},
        "parent_face": parent,
        "universe": {"symbols": len(syms), "sessions": len(sessions), "k": K, "adv_win": ADV_WIN},
        "thursday_read": read,
        "criteria": criteria,
        "estimator_validity": validity,
        "verdict": verdict,
        "verdict_note": verdict_note,
        "claim": ("confirmatory re-price of the r2457 cell: same tier, same four legs, only the "
                  "cost input changes from an assumption to a measurement"),
        "caveats": [
            "Corwin-Schultz is a proxy, not a quote tape; wide-range days read volatility as spread (p75 is the pessimistic bound, this cell uses the median).",
            "ETF pool is the symbols present in data/daily today (survivors); delisted funds are absent.",
            "impact stays the repo's 1.0 bp/side assumption, not measured from trade size (separate cell).",
            "|gap| > 0.35 dropped as a quote-face flip (same rule as the parent).",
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
    print("Thu night gap %.2f bp (t=%s) p=%s n=%d"
          % (r["mean_bp"] or 0.0, r["t"], r["p_one_sided"], r["n"]))
    print("measured cost %.2f bp/round-trip over %d sessions (parent assumed %s bp)"
          % (r["cost_rt_bp"] or 0.0, r["cost_n_sessions"],
             (face.get("parent_face") or {}).get("assumed_cost_bp")))
    print("net %.2f pp/yr, %d/%d negative years"
          % (r["net_ann_pp"] or 0.0, r["neg_years"], r["years"]))
    print("verdict:", face["verdict"], "->", face["verdict_note"])
    print("->", OUT_JSON)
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
        if r.get("cost_rt_bp") is None:
            probs.append("thursday read carries no measured cost")
        net = r.get("net_ann_pp")
        if net is None:
            probs.append("thursday read carries no net_ann_pp")
        elif r.get("cost_rt_bp") is not None:
            want = (abs(r.get("mean_bp") or 0.0) - r["cost_rt_bp"]) * 1e-4 * WEEKS_PER_YEAR * 100.0
            if abs(want - net) > 1e-3:
                probs.append("net_ann_pp %.4f != recomputed %.4f" % (net, want))
        want_v = "GO" if _cell.verdict_from(r, crit) else "NO_EDGE"
        ev = face.get("estimator_validity") or {}
        if ev.get("valid") is False:
            want_v = "INDETERMINATE"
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
    kind, why = _parent.freshness_read(face.get("evidence_cutoff"), *_parent.panel_tail_dates())
    if kind == "stale":
        print("check STALE:", why)
        return 2
    print("check ok: %s, Thu %.2f bp t=%s p=%s, cost %.2f bp, net %.2f pp/yr, %d/%d negative years (%s)"
          % (face.get("verdict"), r.get("mean_bp") or 0.0, r.get("t"), r.get("p_one_sided"),
             r.get("cost_rt_bp") or 0.0, r.get("net_ann_pp") or 0.0,
             r.get("neg_years") or 0, r.get("years") or 0, why))
    return 0


def selftest():
    legs = []

    def _check(name, ok, detail=""):
        legs.append((name, ok, detail))

    crit = {"min_years": MIN_YEARS, "min_neg_years": MIN_NEG_YEARS,
            "max_t": MIN_T, "max_p": MAX_P, "min_net_pp": MIN_NET_PP}

    # 1-4: the frozen predicate must answer both ways (it is the parent's, imported once).
    good = {"years": 7, "neg_years": 6, "t": -4.2, "p_one_sided": 0.001, "net_ann_pp": 4.7}
    _check("a clean pass reads GO", _cell.verdict_from(good, crit) is True)
    _check("a net under +2.0 pp must not pass even on a big t",
           _cell.verdict_from(dict(good, net_ann_pp=1.9), crit) is False)
    _check("p=0.20 must not pass even with t=-4.2",
           _cell.verdict_from(dict(good, p_one_sided=0.20), crit) is False)
    _check("3/7 negative years must not pass even with a big t",
           _cell.verdict_from(dict(good, neg_years=3), crit) is False)

    # 5: the Corwin-Schultz estimator must be able to say "zero" on a flat series and
    # positive on a wide-range series. A proxy that is always positive is not a spread.
    flat_sp = cs_spread([10.0] * 80, [10.0] * 80)
    _check("flat high==low series yields zero spread (or None), never a positive quote",
           all(v is None or v == 0.0 for v in flat_sp),
           "sample=%s" % [v for v in flat_sp[25:28]])

    # build a series whose high-low range is a known, constant relative width
    rng = random.Random(7)
    base = 10.0
    hi = [base * (1.0 + 0.002 + rng.random() * 0.0005) for _ in range(120)]
    lo = [base * (1.0 - 0.002 - rng.random() * 0.0005) for _ in range(120)]
    wide = cs_spread(hi, lo)
    good_wide = [v for v in wide if v is not None]
    _check("a ~40 bp high-low range reads a positive spread under the 100 bp cap",
           len(good_wide) > 10 and 0.0 < st.mean(good_wide) < MAX_SPREAD,
           "mean=%.6f n=%d" % (st.mean(good_wide) if good_wide else -1, len(good_wide)))

    # 5b: the estimator validity gate must be able to say both yes and no. A gate that
    # can only ever pass is not a gate (r1282).
    def _fake(spread_bp, n=VALIDITY_TOP_N):
        return {"sh%06d.csv" % i: {"amt": [1e8 - i * 1e6] * 30,
                                   "med_range_bp": 80.0,
                                   "spread": [spread_bp * 1e-4] * 250} for i in range(n)}

    v_ok = estimator_validity(_fake(1.0), [])
    v_bad = estimator_validity(_fake(12.0), [])
    _check("validity gate passes a thin-spread pool and rejects a volatility-dominated one",
           v_ok.get("valid") is True and v_bad.get("valid") is False,
           "ok=%s bad=%s" % (v_ok.get("median_bp"), v_bad.get("median_bp")))


    n = 40
    hh = [10.0] * n
    ll = [10.0] * n
    # inject a wide bar at index 20 only
    hh[20] = 10.2
    ll[20] = 9.8
    lagged = cs_spread(hh, ll)
    _check("the estimator is lagged: the injected wide bar surfaces at i+1, not i",
           (lagged[20] in (None, 0.0)) and (lagged[21] is not None),
           "i20=%s i21=%s" % (lagged[20], lagged[21]))

    # 7-9: the real check(), driven end to end on copies.
    real = OUT_JSON
    real_face = json.load(open(real, encoding="utf-8")) if os.path.exists(real) else None
    if real_face is None:
        _check("published face present to drive check()", False, real)
    else:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            panel = os.path.join(td, "daily")
            os.makedirs(panel)
            for i in range(4):
                with open(os.path.join(panel, "sh%06d.csv" % i), "w", encoding="utf-8") as fh:
                    fh.write("date,open,high,low,close,amount\n2026-12-02,1,1.001,0.999,1,1e6\n"
                             "2026-12-09,1,1.001,0.999,1,1e6\n")
            old_daily = _parent.DAILY
            _parent.DAILY = panel
            try:
                cases = [
                    ("drift", dict(real_face, evidence_cutoff="2026-12-01"), 2, "STALE"),
                    ("current", dict(real_face, evidence_cutoff="2026-12-09"), 0, "check ok"),
                    ("verdict flipped by hand",
                     dict(real_face, verdict="GO" if real_face.get("verdict") != "GO" else "NO_EDGE"),
                     3, "disagrees"),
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
        print(("  PASS " if ok else "  FAIL ") + name + (("  [" + detail + "]") if detail and not ok else ""))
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
