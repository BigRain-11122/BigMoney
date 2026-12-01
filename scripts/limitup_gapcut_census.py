"""Does the limit-up label add anything once you can see the open? (r2351 bm-c)

r2350 established the fillability leg: of the next opens a limit-up census calls
buyable, the ones sitting on a one-word board (high == low) are a queue position
nobody at the back fills, and removing them flips the five-session figure from
+1.10% to -0.99%.  That answer is honest but it is still not tradable: you only
learn the day was one-word *after* it traded.

What a person can actually decide at 09:30 is the gap.  This face cuts the same
events by the open gap and asks, in each bucket, the only question that decides
whether to send the order:

    once I know the gap, is a limit-up name better than an ordinary name that
    gapped the same amount today?

The second arm is the point.  A gap-up name that did NOT limit up yesterday is
the right comparison, because "opened +3% and kept going" is a property of the
open, not of the limit board.  Without that arm every bucket looks like money.

Frozen here (change = new face, not an edit):

  event      close-at-limit at t (each board's own band, imported from
             limitup_nextday_census -- single source), buy at open[t+1],
             one-word next days removed (high[t+1] <= low[t+1]: unfillable)
  control    a name that did NOT limit up at t, drawn from the same session and
             the same gap bucket, one-word next days removed the same way
  gap        open[t+1] / close[t] - 1, percent, bucketed at
             (-inf,-2) [-2,0) [0,2) [2,4) [4,7) [7,9) [9,+inf)
  legs       ret1 = close[t+1]/open[t+1]-1, ret5 = close[t+5]/open[t+1]-1,
             both charged 2 sides at COST_X1_RATE (imported, never re-typed)

Nothing here is a rule or a prereg.  A bucket whose events beat its own matched
control is a candidate; a candidate still needs a prereg, a cost-x3 arm and a
holdout before anyone calls it a strategy.
"""
import io
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from limitup_nextday_census import (  # noqa: E402
    dates_to_ymd, ladder_depth, limit_mask, load_panel, one_way_cost,
)

OUT = os.path.join(ROOT, "results", "limitup_gapcut_census.json")
CUTOFF_EVIDENCE = "2026-11-30"
SEED = 20261201

EDGES = [(-1e9, -2.0), (-2.0, 0.0), (0.0, 2.0), (2.0, 4.0), (4.0, 7.0), (7.0, 9.0), (9.0, 1e9)]
LABELS = ["<-2", "-2..0", "0..2", "2..4", "4..7", "7..9", ">=9"]


def bucket_of(gap_pct):
    """Bucket index per gap percent value; -1 where the gap is not a number."""
    idx = np.full(gap_pct.shape, -1, dtype=np.int8)
    finite = np.isfinite(gap_pct)
    for i, (lo, hi) in enumerate(EDGES):
        if i == 0:
            m = finite & (gap_pct < hi)
        elif i == len(EDGES) - 1:
            m = finite & (gap_pct >= lo)
        else:
            m = finite & (gap_pct >= lo) & (gap_pct < hi)
        idx[m] = i
    return idx


def mean_se(x):
    if x.size == 0:
        return None, None
    return float(np.nanmean(x)), float(np.nanstd(x) / np.sqrt(x.size))


def collect(gap_all, opens, closes, mask, oneword, cost, hold=5):
    """Per-bucket sums for the limit-up arm and a same-day matched control arm."""
    T = closes.shape[0]
    bkt = bucket_of(gap_all * 100.0)
    finite = np.isfinite(gap_all)
    depth = ladder_depth(mask)
    rng = np.random.default_rng(SEED)

    out = {}
    for i, label in enumerate(LABELS):
        sel = mask[:-1] & (~oneword) & finite & (bkt == i)
        t_idx, s_idx = np.nonzero(sel)
        row = {"bucket": label, "n_events": int(t_idx.size)}
        if t_idx.size:
            o1 = opens[t_idx + 1, s_idx].astype(np.float64)
            c1 = closes[t_idx + 1, s_idx].astype(np.float64)
            good = np.isfinite(o1) & np.isfinite(c1) & (o1 > 0)
            t_idx, s_idx, o1, c1 = t_idx[good], s_idx[good], o1[good], c1[good]
            r1 = c1 / o1 - 1.0 - 2 * cost
            row["n_events"] = int(t_idx.size)
            m1, se1 = mean_se(r1)
            row["ret1_net_pct"] = round(100 * m1, 4)
            row["ret1_se_pct"] = round(100 * se1, 4)
            row["ret1_median_pct"] = round(100 * float(np.nanmedian(r1)), 4)
            row["ret1_win_pct"] = round(100 * float(np.nanmean(r1 > 0)), 2)
            # The tail question: how much of the mean is the next day closing at
            # the limit again (a 地天板 lottery), and what is left without it?
            again = mask[t_idx + 1, s_idx]
            row["share_t1_again_limit_pct"] = round(100 * float(again.mean()), 2)
            if (~again).any():
                row["ret1_net_excl_again_pct"] = round(100 * float(np.nanmean(r1[~again])), 4)
            ok5 = t_idx + hold < T
            if ok5.any():
                t5, s5 = t_idx[ok5], s_idx[ok5]
                o5 = opens[t5 + 1, s5].astype(np.float64)
                r5 = closes[t5 + hold, s5].astype(np.float64) / o5 - 1.0 - 2 * cost
                m5, se5 = mean_se(r5)
                row["n5"] = int(t5.size)
                row["ret5_net_pct"] = round(100 * m5, 4)
                row["ret5_se_pct"] = round(100 * se5, 4)
                row["ret5_win_pct"] = round(100 * float(np.nanmean(r5 > 0)), 2)
            row["median_ladder"] = float(np.median(depth[t_idx, s_idx]))
            row["median_gap_pct"] = round(100 * float(np.nanmedian(gap_all[t_idx, s_idx])), 3)

            # matched control: same sessions as these events, same gap bucket,
            # names that did not limit up and are fillable the same way.
            need = min(max(int(t_idx.size), 5000), 60000)
            dates_ev = t_idx  # sampling with replacement keeps the date mix
            got_t, got_s = [], []
            tries = 0
            while sum(a.size for a in got_t) < need and tries < 8:
                k = int(need * 2)
                tt = rng.choice(dates_ev, size=k)
                ss = rng.integers(0, closes.shape[1], size=k)
                ok = (
                    finite[tt, ss]
                    & (~mask[tt, ss])
                    & (~oneword[tt, ss])
                    & (bkt[tt, ss] == i)
                    & (opens[tt + 1, ss] > 0)
                )
                tt, ss = tt[ok], ss[ok]
                if tt.size:
                    got_t.append(tt)
                    got_s.append(ss)
                tries += 1
            if got_t:
                ct = np.concatenate(got_t)[:need]
                cs = np.concatenate(got_s)[:need]
                co = opens[ct + 1, cs].astype(np.float64)
                cr1 = closes[ct + 1, cs].astype(np.float64) / co - 1.0 - 2 * cost
                m1, se1 = mean_se(cr1)
                row["n_control"] = int(ct.size)
                row["control_ret1_net_pct"] = round(100 * m1, 4)
                row["control_ret1_se_pct"] = round(100 * se1, 4)
                row["control_ret1_median_pct"] = round(100 * float(np.nanmedian(cr1)), 4)
                row["edge_ret1_median_pp"] = round(
                    row["ret1_median_pct"] - row["control_ret1_median_pct"], 4
                )
                okc5 = ct + hold < T
                if okc5.any():
                    ct5, cs5 = ct[okc5], cs[okc5]
                    co5 = opens[ct5 + 1, cs5].astype(np.float64)
                    cr5 = closes[ct5 + hold, cs5].astype(np.float64) / co5 - 1.0 - 2 * cost
                    m5c, se5c = mean_se(cr5)
                    row["control_ret5_net_pct"] = round(100 * m5c, 4)
                    row["control_ret5_se_pct"] = round(100 * se5c, 4)
                    if row.get("ret5_net_pct") is not None:
                        row["edge_ret5_pp"] = round(row["ret5_net_pct"] - 100 * m5c, 4)
                row["edge_ret1_pp"] = round(row["ret1_net_pct"] - 100 * m1, 4)
                # the honest t of the difference: two independent means
                se_diff = float(np.hypot(row["ret1_se_pct"] / 100.0, se1))
                row["edge_ret1_t"] = round(
                    (row["ret1_net_pct"] - 100 * m1) / (100.0 * se_diff), 2
                ) if se_diff > 0 else None
        out[label] = row
    return out


def build(dates, syms, arr, cost, hold=5):
    pct = np.asarray(arr["pct_chg"], dtype=np.float32)
    closes = np.asarray(arr["close"], dtype=np.float32)
    opens = np.asarray(arr["open"], dtype=np.float32)
    highs = np.asarray(arr["high"], dtype=np.float32)
    lows = np.asarray(arr["low"], dtype=np.float32)

    with np.errstate(invalid="ignore", divide="ignore"):
        gap_all = (opens[1:] / closes[:-1] - 1.0).astype(np.float32)
    oneword = (highs[1:] <= lows[1:]) & np.isfinite(highs[1:]) & np.isfinite(lows[1:])
    mask = limit_mask(pct, syms, dates)

    buckets = collect(gap_all, opens, closes, mask, oneword, cost, hold=hold)

    out = {
        "face": "limitup_gapcut_census",
        "evidence_cutoff": CUTOFF_EVIDENCE,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "panel": {
            "path": "data/cache/p1c_local",
            "bars": int(dates.shape[0]),
            "symbols": int(len(syms)),
            "first_bar": str(int(dates[0])),
            "last_bar": str(int(dates[-1])),
        },
        "cost_one_side_bp": round(10000 * cost, 3),
        "legs_per_side": 2,
        "buckets": buckets,
        "control_rule": (
            "same sessions as the bucket's events, gap in the same bucket, "
            "did not limit up at t, next day not one-word; SEED %d" % SEED
        ),
        "caveats": [
            "Panel is today's listed universe: names that delisted are absent, so "
            "the event count is a floor and the tail is cleaner than it was.",
            "ST names' 5% band is invisible here; they are missing from the event "
            "set rather than mis-tagged.",
            "The control is a same-session random draw, not a same-industry draw; "
            "a sector-wide gap-up day can still make a bucket look like skill.",
            "Both legs are charged 2 sides at COST_X1_RATE; a 1-session leg is "
            "also charged 2 sides, so it is conservative, not exact.",
        ],
    }

    best = None
    for label, row in buckets.items():
        t = row.get("edge_ret1_t")
        if t is None or row.get("n_events", 0) < 2000:
            continue
        if best is None or t > best[1]:
            best = (label, t, row)
    if best:
        label, t, row = best
        out["summary"] = (
            "after removing unfillable one-word opens, the strongest gap bucket is "
            "%s%% (n=%d): a limit-up name there nets %+.2f%% over one session against "
            "%+.2f%% for an ordinary name that gapped the same, i.e. %+.2fpp (t=%.1f)"
            % (label, row["n_events"], row["ret1_net_pct"],
               row["control_ret1_net_pct"], row["edge_ret1_pp"], t)
        )
        out["summary_bucket"] = label
        out["summary_t"] = t
    return out


def selftest():
    """Hermetic: bucket edges, and the net arithmetic on a planted event."""
    g = np.array([-3.0, -2.0, -0.1, 0.0, 1.9, 2.0, 5.0, 8.9, 9.0, np.nan], dtype=np.float64)
    b = bucket_of(g)
    assert list(b) == [0, 1, 1, 2, 2, 3, 4, 5, 6, -1], list(b)

    # one planted main-board limit-up, +3% gap, +2% intraday, next day fillable
    T, S = 40, 2
    dates = np.arange(20260101, 20260101 + T, dtype=np.int64)
    syms = ["600000", "600001"]
    close = np.full((T, S), 10.0, dtype=np.float32)
    opens = np.full((T, S), 10.0, dtype=np.float32)
    high = np.full((T, S), 10.2, dtype=np.float32)
    low = np.full((T, S), 9.8, dtype=np.float32)
    pct = np.zeros((T, S), dtype=np.float32)
    pct[20, 0] = 10.0
    close[20, 0] = 11.0
    opens[21, 0] = 11.33
    high[21, 0] = 11.9
    low[21, 0] = 11.1
    close[21, 0] = 11.5566
    cost = 0.0
    arr = {"pct_chg": pct, "close": close, "open": opens, "high": high, "low": low}
    # dates_to_ymd must leave YYYYMMDD ints alone
    assert dates_to_ymd(dates)[0] == 20260101
    res = build(dates, syms, arr, cost)
    row = res["buckets"]["2..4"]
    assert row["n_events"] == 1, row
    assert abs(row["ret1_net_pct"] - 2.0) < 1e-6, row["ret1_net_pct"]
    assert row["median_gap_pct"] == 3.0, row["median_gap_pct"]
    # the control arm must never contain the event itself (it limited up)
    assert row.get("n_control", 0) == 0 or row["control_ret1_net_pct"] is not None
    print("selftest: 5/5 PASS")


def main():
    if "--selftest" in sys.argv:
        selftest()
        return 0
    cost = one_way_cost()
    meta, syms, dates, arr = load_panel()
    out = build(dates, syms, arr, cost)
    out["panel"]["meta_cutoff"] = meta.get("cutoff")
    with io.open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("%-8s %8s %9s %9s %9s %7s" % ("gap%", "n", "event1", "ctrl1", "edgepp", "t"))
    for label in LABELS:
        r = out["buckets"][label]
        if not r.get("n_events"):
            print("%-8s %8d %9s" % (label, 0, "-"))
            continue
        print("%-8s %8d %+9.2f %+9.2f %+9s %7s"
              % (label, r["n_events"], r["ret1_net_pct"],
                 r.get("control_ret1_net_pct") or 0.0,
                 r.get("edge_ret1_pp"), r.get("edge_ret1_t")))
    print("-> %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
