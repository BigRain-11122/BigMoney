"""How wide is one price tick on this book, and does that alone eat the Thursday-night edge?

Why: `etf_spread_calibration` (r2459) closed the top-200 Thursday-night direction with a shrink
factor calibrated on **five broad-index ETFs**. Its own caveat says that is not the book. This cell
pays that debt with a quantity that needs no estimator at all: the quotation grid.

Every ETF price moves in 0.001 CNY steps. `tick_bp = 0.001 / price` is therefore a hard **lower
bound** on the whole spread, and `tick_bp + 2 x impact` is the most optimistic round-trip cost the
book can ever pay. Set that against each name's own Thursday-night gross edge and the question
"is this tradable?" stops being a modelling argument:

  * names priced near 1 CNY have a 10 bp grid -- one tick alone is wider than the ~9 bp edge;
  * names priced near 100 CNY have a 0.1 bp grid, but their edge is not the same edge.

So the cell measures the grid per name, buckets by price (the frozen boundaries in the prereg), and
prints, side by side, the edge and the floor. If no bucket clears the +2.0 pp gate even at a
one-tick spread, the direction is closed for a reason that survives any cost model.

Usage:
  python scripts/etf_top200_tick_floor.py run        # rebuild results/etf_top200_tick_floor.json
  python scripts/etf_top200_tick_floor.py check      # exit 0 ok / 3 drift (STALE) / 4 real mismatch
  python scripts/etf_top200_tick_floor.py selftest
"""
from __future__ import annotations

import bisect
import datetime as dt
import hashlib
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_top200_overnight_cost_leg as _cost   # noqa: E402  (panel loader, tier selector constants)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_top200_tick_floor.json")
PREREG = os.path.join(ROOT, "research", "PREREG-20261204-ETF-TOP200-TICK-FLOOR.md")
DAILY = os.path.join(ROOT, "data", "daily")

IMPACT_BP_SIDE = _cost.IMPACT_BP_SIDE
K = _cost.K
ADV_WIN = _cost.ADV_WIN
FLIP_THR = _cost.FLIP_THR
WD_THU = 3

WEEKS_PER_YEAR = 52.0
MIN_NET_PP = 2.0
MIN_OBS = 100            # Thursday sessions a name must have to be quoted
MIN_NAMES = 30           # fewer usable names = the floor is not measurable, never zero
MIN_BUCKETS = 4          # a "book" needs at least this many populated price buckets
MIN_PER_BUCKET = 5
TICK_WINDOW = 250        # last N daily closes for the grid read

BUCKETS = ((0.0, 0.8), (0.8, 1.2), (1.2, 2.0), (2.0, 3.0), (3.0, 4.0), (4.0, 20.0), (20.0, float("inf")))


# ------------------------------------------------------------------ estimators
def tick_of(prices):
    """Smallest positive gap between distinct observed prices = the price grid step.

    The grid is a decimal quantity (0.001), so the difference has to be read back with a decimal
    rounding: 0.001 arithmetically comes out as 0.001000000000000334 and would then be quoted as a
    slightly-too-wide tick. r2459 caught this the same way.
    """
    vals = sorted({round(float(p), 6) for p in prices if p is not None and float(p) > 0.0})
    best = None
    for a, b in zip(vals, vals[1:]):
        d = round(b - a, 9)
        if d > 1e-9 and (best is None or d < best):
            best = d
    return best


def tick_bp_of(tick, price):
    """One grid step expressed in bp of that name's own price. Smaller price -> wider tick."""
    if not tick or not price or tick <= 0 or price <= 0:
        return None
    return tick / price * 1e4


def floor_rt_bp(tick_bp, impact=IMPACT_BP_SIDE):
    """Round-trip cost floor: one full tick of spread + two impact charges."""
    if tick_bp is None:
        return None
    return tick_bp + 2.0 * impact


def net_pp(gross_bp, rt_bp):
    """Annualised net, same units convention as the parent tier and the calibration cell."""
    if gross_bp is None or rt_bp is None:
        return None
    return round((abs(gross_bp) - rt_bp) * 1e-4 * WEEKS_PER_YEAR * 100.0, 3)


def bucket_of(price):
    for i, (lo, hi) in enumerate(BUCKETS):
        if lo <= price < hi:
            return i
    return None


# ------------------------------------------------------------------ per-name read
def per_name(syms, sessions):
    """Causal top-K membership per session -> per-name Thursday edge, price and grid step.

    The selection function is the parent's, unchanged: rank by 60-day average amount on the session
    itself, drop names whose open/prev-close gap exceeds 35%, take the first K. No future data is
    touched (`close[prev]` and `open[curr]` only).
    """
    book = {}
    for i, d in enumerate(sessions):
        if i == 0:
            continue
        wd = dt.date.fromisoformat(sessions[i - 1]).weekday()
        picked = []
        for fn, v in syms.items():
            dates, opens, closes = v["dates"], v["open"], v["close"]
            j = bisect.bisect_left(dates, d)
            if j >= len(dates) or dates[j] != d or j < ADV_WIN:
                continue
            g = opens[j] / closes[j - 1] - 1.0
            if abs(g) > FLIP_THR:
                continue
            acc = v["acc"]
            adv = (acc[j] - acc[j - ADV_WIN]) / float(ADV_WIN)
            picked.append((adv, fn, g, closes[j]))
        if not picked:
            continue
        picked.sort(key=lambda t: t[0], reverse=True)
        for _adv, fn, g, px in picked[:K]:
            row = book.setdefault(fn, {"thu": [], "prices": [], "last_price": px})
            row["prices"].append(px)
            row["last_price"] = px
            if wd == WD_THU:
                row["thu"].append(g)
    return book


def rows_of(book, syms):
    """Names with enough Thursday history, each carrying its own grid width in bp."""
    rows = []
    for fn, r in book.items():
        if len(r["thu"]) < MIN_OBS:
            continue
        v = syms.get(fn) or {}
        closes = [c for c in (v.get("close") or []) if c and c > 0]
        tick = tick_of(closes[-TICK_WINDOW:])
        price = r["last_price"]
        tb = tick_bp_of(tick, price)
        rows.append({"file": fn, "obs_thu": len(r["thu"]),
                     "gross_bp": round(st.mean(r["thu"]) * 1e4, 4),
                     "last_price": round(price, 4), "tick": tick,
                     "tick_bp": round(tb, 4) if tb is not None else None,
                     "bucket": bucket_of(price)})
    rows.sort(key=lambda x: x["file"])
    return rows


def bucket_table(rows):
    """Edge next to its own floor, frozen bucket boundaries (prereg §5).

    The verdict is taken at ONE tick (the floor). The two- and three-tick columns are transparency
    only: they answer "how much of the pass is the assumption that the spread is a single tick",
    which is the first thing a reader should ask of any bucket that clears.
    """
    out = []
    for i, (lo, hi) in enumerate(BUCKETS):
        sub = [r for r in rows if r["bucket"] == i and r["tick_bp"] is not None]
        if not sub:
            continue
        gross = st.mean([r["gross_bp"] for r in sub])
        tb = st.mean([r["tick_bp"] for r in sub])
        rt = floor_rt_bp(tb)
        out.append({"bucket": i, "lo": lo, "hi": (hi if hi < 1e8 else None),
                    "n_names": len(sub), "gross_bp": round(gross, 3),
                    "tick_bp_mean": round(tb, 3), "floor_rt_bp": round(rt, 3),
                    "net_pp": net_pp(gross, rt),
                    "net_pp_at_2ticks": net_pp(gross, 2.0 * tb + 2.0 * IMPACT_BP_SIDE),
                    "net_pp_at_3ticks": net_pp(gross, 3.0 * tb + 2.0 * IMPACT_BP_SIDE),
                    "clears": bool(net_pp(gross, rt) is not None and net_pp(gross, rt) >= MIN_NET_PP),
                    "price_median": round(st.median([r["last_price"] for r in sub]), 4),
                    "tick_grid": sorted({r["tick"] for r in sub})})
    return out


def verdict_of(rows, buckets):
    """Frozen in prereg §4; no threshold moves after the read."""
    usable = [r for r in rows if r["tick_bp"] is not None]
    populated = [b for b in buckets if b["n_names"] >= MIN_PER_BUCKET]
    if len(usable) < MIN_NAMES or len(populated) < MIN_BUCKETS:
        return "INDETERMINATE_FLOOR"
    clearing = [b for b in buckets if b["clears"]]
    return "OPEN_IN_BUCKET" if clearing else "CLOSE_LINE_NO_REACHABLE_BUCKET"


def _note(verdict, buckets, book):
    if verdict == "INDETERMINATE_FLOOR":
        return ("INDETERMINATE_FLOOR: fewer than %d usable names or fewer than %d populated price "
                "buckets, so the book's own grid cannot be quoted; no cost verdict is taken"
                % (MIN_NAMES, MIN_BUCKETS))
    best = max(buckets, key=lambda b: (b["net_pp"] if b["net_pp"] is not None else -1e9))
    head = ("one tick on this book is %.2f bp at the mean name (median %.2f bp) -> floor round trip "
            "%.2f bp against a %.2f bp gross edge"
            % (book["tick_bp_mean"], book["tick_bp_median"], book["floor_rt_bp"], book["gross_bp"]))
    if verdict == "CLOSE_LINE_NO_REACHABLE_BUCKET":
        return (head + "; the best price bucket anywhere reaches only %+.2f pp/yr (bucket %d, "
                "%.1f-%.1f CNY) -> CLOSE_LINE_NO_REACHABLE_BUCKET: no slice of the book can pay one "
                "tick and still clear the +%.1f pp gate"
                % (best["net_pp"], best["bucket"], best["lo"], best["hi"] or 999.0, MIN_NET_PP))
    return (head + "; bucket %d (%.1f-%.1f CNY) reaches %+.2f pp/yr at a one-tick spread but only "
            "%+.2f pp at two ticks -> the direction survives only as a HYPOTHESIS about that price "
            "band and that spread assumption, and needs its own frozen prereg before any "
            "tradability claim" % (best["bucket"], best["lo"], best["hi"] or 999.0,
                                   best["net_pp"], best["net_pp_at_2ticks"] or 0.0))


# ------------------------------------------------------------------ build
def _next_step(syms, sessions, buckets, verdict):
    """If a bucket cleared the economic gate, quote its own frozen-style legs as a POINTER.

    Deliberately outside the verdict: prereg §4.3 says the clearing bucket needs its own prereg
    before any tradability claim, so these numbers are printed to be frozen later, never read as
    a judgement here.
    """
    if verdict != "OPEN_IN_BUCKET":
        return {"state": "not_applicable", "why": "no bucket cleared the one-tick economic gate"}
    out = []
    for b in buckets:
        if not b["clears"]:
            continue
        lo, hi = b["lo"], (b["hi"] if b["hi"] is not None else float("inf"))
        sink = bucket_series(syms, sessions, lo, hi)
        thu = sorted((d, v) for d, v in (sink.get(WD_THU) or {}).items())
        if not thu:
            continue
        ser = [v for _d, v in thu]
        mean = st.mean(ser) * 1e4
        t = mean / (st.stdev(ser) * 1e4 / len(ser) ** 0.5) if len(ser) > 1 else None
        yrs = {}
        for d, v in thu:
            yrs.setdefault(d[:4], []).append(v)
        ym = {y: st.mean(v) * 1e4 for y, v in yrs.items()}
        full = [v for wd, m in sorted(sink.items()) for _d, v in sorted(m.items())]
        pos = [i for i, (wd, m) in enumerate(sorted(sink.items())) for _d in sorted(m) if wd == WD_THU]
        p_perm = None
        try:
            import etf_top200_overnight_cell as _cell
            p_perm, _n = _cell.perm_p(full, pos)
        except Exception:      # noqa: BLE001
            pass
        out.append({"bucket": b["bucket"], "price_band": [lo, b["hi"]],
                    "thu_obs": len(ser), "mean_bp": round(mean, 3),
                    "t": round(t, 3) if t is not None else None,
                    "perm_p": round(p_perm, 4) if p_perm is not None else None,
                    "neg_years": sum(1 for y in ym if ym[y] < 0), "years": len(ym),
                    "year_means_bp": {y: round(ym[y], 2) for y in sorted(ym)}})
    return {"state": "advisory_only_not_a_gate",
            "why": ("prereg §4.3: a clearing bucket must freeze its own statistical legs before any "
                    "tradability claim; these are that bucket's legs, printed to be frozen later"),
            "clearing_bucket_legs": out}


def build():
    syms = _cost.load_panel()
    sessions = _cost.sessions_of(syms)
    book = per_name(syms, sessions)
    rows = rows_of(book, syms)
    buckets = bucket_table(rows)

    usable = [r for r in rows if r["tick_bp"] is not None]
    tb_mean = st.mean([r["tick_bp"] for r in usable]) if usable else None
    tb_med = st.median([r["tick_bp"] for r in usable]) if usable else None
    gross_book = st.mean([r["gross_bp"] for r in usable]) if usable else None
    rt_mean = floor_rt_bp(tb_mean)
    rt_med = floor_rt_bp(tb_med)
    prices = [r["last_price"] for r in usable]
    grid_values = sorted({r["tick"] for r in usable if r["tick"]})

    book = {"n_names": len(usable), "tick_bp_mean": round(tb_mean, 3) if tb_mean else None,
            "tick_bp_median": round(tb_med, 3) if tb_med else None,
            "floor_rt_bp": round(rt_mean, 3) if rt_mean else None,
            "floor_rt_bp_median": round(rt_med, 3) if rt_med else None,
            "gross_bp": round(gross_book, 3) if gross_book is not None else None,
            "net_pp": net_pp(gross_book, rt_mean),
            "net_pp_median": net_pp(gross_book, rt_med),
            "grid_values": grid_values,
            "price_quantiles": {q: round(st.quantiles(prices, n=10)[i - 1], 4)
                                for q, i in (("p10", 1), ("p25", 3), ("p50", 5), ("p75", 7), ("p90", 9))}
                                if len(prices) >= 10 else {}}

    verdict = verdict_of(rows, buckets)
    clearing = [b["bucket"] for b in buckets if b["clears"]]
    next_step = _next_step(syms, sessions, buckets, verdict)

    prereg_sha = prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_top200_tick_floor",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": sessions[-1] if sessions else None,
        "prereg": {"path": PREREG.replace(os.sep, "/"), "sha256": prereg_sha, "mtime": prereg_mtime},
        "parents": [
            {"path": "results/etf_top200_overnight_cell.json", "verdict": "NO_EDGE"},
            {"path": "results/etf_top200_overnight_cost_leg.json", "verdict": "INDETERMINATE"},
            {"path": "results/etf_spread_calibration.json", "verdict": "CLOSE_LINE"},
        ],
        "universe": {"daily_symbols": len(syms), "sessions": len(sessions),
                     "names_with_history": len(rows), "names_usable": len(usable),
                     "min_obs_thu": MIN_OBS, "tick_window": TICK_WINDOW, "k": K, "adv_win": ADV_WIN},
        "book": book,
        "buckets": buckets,
        "clearing_buckets": clearing,
        "next_step": next_step,
        "per_name": rows,
        "criteria": {"min_net_pp": MIN_NET_PP, "min_obs": MIN_OBS, "min_names": MIN_NAMES,
                     "min_buckets": MIN_BUCKETS, "min_per_bucket": MIN_PER_BUCKET,
                     "impact_bp_side": IMPACT_BP_SIDE, "weeks_per_year": WEEKS_PER_YEAR,
                     "buckets": [[lo, (hi if hi < 1e8 else None)] for lo, hi in BUCKETS]},
        "verdict": verdict,
        "verdict_note": _note(verdict, buckets, book),
        "claim": ("the round-trip cost floor implied by the quotation grid (one tick + two impacts) is "
                  "quoted per price bucket of the causal top-200 book, so a cost verdict does not "
                  "depend on any range-based spread estimator"),
        "caveats": [
            "one tick is a LOWER bound on the spread and real books cross several ticks; every net figure here is optimistic.",
            "bucket edges are frozen in the prereg and are a monotone function of the grid width, not of any read.",
            "name-level Thursday means are averaged inside a bucket (equal weight per name); bucket sizes differ 9..56.",
            "a name is bucketed by its latest selected price, so the bucket is the name's typical price level, not a daily attribution.",
            "impact stays the repo's 1.0 bp/side assumption.",
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return face


# ------------------------------------------------------------------ check
def _upstream_newer(generated):
    try:
        gen = dt.datetime.fromisoformat(generated)
    except (TypeError, ValueError):
        return False
    for p in os.listdir(DAILY) if os.path.isdir(DAILY) else []:
        if p.endswith(".csv"):
            q = os.path.join(DAILY, p)
            if dt.datetime.fromtimestamp(os.path.getmtime(q)) > gen:
                return True
    return False


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_top200_tick_floor.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = []
    for key, path in (("tick_bp_mean", ("book", "tick_bp_mean")),
                      ("floor_rt_bp", ("book", "floor_rt_bp")),
                      ("gross_bp", ("book", "gross_bp")),
                      ("net_pp", ("book", "net_pp"))):
        a, b = face, fresh
        for step in path:
            a = (a or {}).get(step) if isinstance(a, dict) else None
            b = (b or {}).get(step) if isinstance(b, dict) else None
        if (a is None) != (b is None):
            diffs.append("%s: face=%r recomputed=%r" % (key, a, b))
        elif a is not None and abs(float(a) - float(b)) > 1e-6:
            diffs.append("%s: face=%r recomputed=%r" % (key, a, b))
    if [b.get("bucket") for b in face.get("buckets") or []] != [b.get("bucket") for b in fresh.get("buckets") or []]:
        diffs.append("buckets: set of populated buckets changed")
    if face.get("verdict") != fresh.get("verdict"):
        diffs.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    if not diffs:
        bk = face["book"]
        print("CHECK OK: one tick %.2f bp (median %.2f) floor %.2f bp vs gross %.2f bp -> net %.2f pp "
              "verdict=%s (panel %s == face %s)"
              % (bk["tick_bp_mean"], bk["tick_bp_median"], bk["floor_rt_bp"], bk["gross_bp"],
                 bk["net_pp"] or 0.0, face["verdict"],
                 face.get("evidence_cutoff"), face.get("evidence_cutoff")))
        return 0
    if _upstream_newer(face.get("generated", "")):
        print("STALE: daily bars moved after this face was built (re-run `run` to re-derive)")
        for d in diffs:
            print("  " + d)
        return 3
    print("CHECK FAILED: recomputation disagrees with the face on unchanged inputs")
    for d in diffs:
        print("  " + d)
    return 4


# ------------------------------------------------------------------ advisory (no verdict)
def bucket_series(syms, sessions, lo, hi):
    """Per-session mean overnight gap of the top-K names priced inside [lo, hi) that day.

    ADVISORY ONLY. The prereg (§4.3) says a clearing bucket must freeze its own statistical legs
    before any tradability claim, so this helper feeds a printed pointer and never the verdict.
    """
    sink = {}
    for i, d in enumerate(sessions):
        if i == 0:
            continue
        wd = dt.date.fromisoformat(sessions[i - 1]).weekday()
        picked = []
        for fn, v in syms.items():
            dates, opens, closes = v["dates"], v["open"], v["close"]
            j = bisect.bisect_left(dates, d)
            if j >= len(dates) or dates[j] != d or j < ADV_WIN:
                continue
            g = opens[j] / closes[j - 1] - 1.0
            if abs(g) > FLIP_THR:
                continue
            acc = v["acc"]
            adv = (acc[j] - acc[j - ADV_WIN]) / float(ADV_WIN)
            picked.append((adv, g, closes[j]))
        if not picked:
            continue
        picked.sort(key=lambda t: t[0], reverse=True)
        sub = [g for _a, g, px in picked[:K] if lo <= px < hi]
        if sub:
            sink.setdefault(wd, {})[d] = st.mean(sub)
    return sink


def advisory(lo, hi):
    syms = _cost.load_panel()
    sessions = _cost.sessions_of(syms)
    sink = bucket_series(syms, sessions, lo, hi)
    thu = sorted((d, v) for d, v in (sink.get(WD_THU) or {}).items())
    if not thu:
        print("no Thursday observations in [%.2f, %.2f)" % (lo, hi))
        return 2
    ser = [v for _d, v in thu]
    mean = st.mean(ser) * 1e4
    t = mean / (st.stdev(ser) * 1e4 / len(ser) ** 0.5) if len(ser) > 1 else None
    yrs = {}
    for d, v in thu:
        yrs.setdefault(d[:4], []).append(v)
    ym = {y: st.mean(v) * 1e4 for y, v in yrs.items()}
    full = [v for wd, m in sorted(sink.items()) for _d, v in sorted(m.items())]
    pos = [i for i, (wd, m) in enumerate(sorted(sink.items())) for _d in sorted(m) if wd == WD_THU]
    p_perm = None
    try:
        import etf_top200_overnight_cell as _cell
        p_perm, nperm = _cell.perm_p(full, pos)
    except Exception:      # noqa: BLE001  (advisory helper must never break the round)
        pass
    print("ADVISORY (no verdict) price band [%.2f, %.2f) CNY, causal top-%d per session" % (lo, hi, K))
    print("  thursdays=%d mean %.2f bp t %.2f perm_p %s" % (
        len(ser), mean, t if t is not None else float("nan"),
        ("%.3f" % p_perm) if p_perm is not None else "n/a"))
    print("  negative years %d/%d: %s" % (
        sum(1 for y in ym if ym[y] < 0), len(ym),
        ", ".join("%s %+.2f" % (y, ym[y]) for y in sorted(ym))))
    print("  not a judgement: freeze these legs in a prereg before quoting a tradable edge")
    return 0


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

    # 1/2/3. the grid detector: clean decimal, degenerate, irregular
    leg("tick(decimal grid)", tick_of([4.137, 4.138, 4.139]) == 0.001, repr(tick_of([4.137, 4.138, 4.139])))
    leg("tick(flat->None)", tick_of([100.0, 100.0, 100.0]) is None, repr(tick_of([100.0] * 3)))
    leg("tick(irregular min)", tick_of([100.0, 100.001, 100.004]) == 0.001,
        repr(tick_of([100.0, 100.001, 100.004])))

    # 4. binary float trap: 0.001 must survive as 0.001, not 0.001000000000000334
    leg("tick(no float dust)", tick_of([0.999, 1.0]) == 0.001, repr(tick_of([0.999, 1.0])))

    # 5. unit leg: one tick at 4.138 is 2.42 bp, not 0.001
    leg("tick_bp unit", abs((tick_bp_of(0.001, 4.138) or 0.0) - 2.4166) < 0.01,
        "%.4f" % (tick_bp_of(0.001, 4.138) or 0.0))

    # 6. the core direction leg: the same tick narrows as price rises, so net must rise
    tg, rt = -9.0, None
    nets = []
    for px in (0.5, 1.0, 2.0, 10.0, 100.0):
        rt = floor_rt_bp(tick_bp_of(0.001, px))
        nets.append(net_pp(tg, rt))
    leg("direction(tick narrows with price)", all(a < b for a, b in zip(nets, nets[1:])), str(nets))
    leg("direction(1 CNY one tick kills 9 bp)", nets[1] < 0.0, "%.2f pp" % nets[1])

    # 7. floor arithmetic: 1 tick spread + 2 x 1.0 bp impact
    leg("floor(1 tick + 2 impact)", abs((floor_rt_bp(3.0) or 0.0) - 5.0) < 1e-12, repr(floor_rt_bp(3.0)))
    leg("floor(missing->None)", floor_rt_bp(None) is None, "")

    # 8. bucket lookup is closed on the frozen edges and monotone
    leg("bucket(edges)", (bucket_of(0.0), bucket_of(0.7999), bucket_of(0.8), bucket_of(1e9)) == (0, 0, 1, 6),
        repr((bucket_of(0.0), bucket_of(0.8), bucket_of(1e9))))
    legs = [bucket_of(p) for p in (0.5, 1.0, 1.5, 2.5, 3.5, 10.0, 100.0)]
    leg("bucket(monotone)", all(a < b for a, b in zip(legs, legs[1:])), str(legs))

    # 9. verdict predicate, both directions on synthetic rows
    rows_ok = [{"tick_bp": 2.0, "tick": 0.001, "gross_bp": -12.0, "bucket": i,
                "last_price": 1.0} for i in (1, 2, 3, 4, 5) for _ in range(10)]
    bk_ok = bucket_table(rows_ok)
    leg("verdict(clearable->OPEN)", verdict_of(rows_ok, bk_ok) == "OPEN_IN_BUCKET",
        "%s %s" % (verdict_of(rows_ok, bk_ok), [b["net_pp"] for b in bk_ok]))
    rows_no = [{**r, "tick_bp": 10.0} for r in rows_ok]
    leg("verdict(floor eats edge->CLOSE)", verdict_of(rows_no, bucket_table(rows_no))
        == "CLOSE_LINE_NO_REACHABLE_BUCKET", "")
    leg("verdict(too few names->INDET)", verdict_of(rows_ok[:5], bucket_table(rows_ok[:5]))
        == "INDETERMINATE_FLOOR", "")

    # 10/11. drive the real check(): pristine -> rc0, one field moved -> rc3 with STALE wording
    if os.path.exists(OUT):
        rc = check()
        leg("check(pristine rc0)", rc == 0, "rc=%d" % rc)
        saved = open(OUT, encoding="utf-8").read()
        try:
            import contextlib
            import io
            tface = json.loads(saved)
            tface["book"]["net_pp"] = (tface["book"]["net_pp"] or 0.0) + 7.0
            tface["generated"] = "2000-01-01T00:00:00"      # make every input look newer
            with open(OUT, "w", encoding="utf-8") as fh:
                json.dump(tface, fh, ensure_ascii=False, indent=1)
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
        bk = face["book"]
        print("built %s cutoff=%s names=%d tick %.2f bp (median %.2f) floor %.2f bp gross %.2f bp net %.2f pp"
              % (OUT, face["evidence_cutoff"], bk["n_names"], bk["tick_bp_mean"], bk["tick_bp_median"],
                 bk["floor_rt_bp"], bk["gross_bp"], bk["net_pp"] or 0.0))
        for b in face["buckets"]:
            print("  bucket %d  %6.2f-%7.2f CNY  n=%2d  gross %7.2f bp  floor %6.2f bp  net %+7.2f pp%s"
                  % (b["bucket"], b["lo"], b["hi"] or 999.0, b["n_names"], b["gross_bp"],
                     b["floor_rt_bp"], b["net_pp"], "  <-- CLEARS" if b["clears"] else ""))
        print("verdict %s" % face["verdict"])
        print(face["verdict_note"])
        return 0
    if cmd == "check":
        return check()
    if cmd == "advisory":
        lo = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
        hi = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0
        return advisory(lo, hi)
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
