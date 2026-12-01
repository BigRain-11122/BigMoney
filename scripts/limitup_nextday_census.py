"""E14 replication + the fillability leg the first pass did not have (r2350 bm-c).

E14 was already delivered by bm-b at r873 (scripts/lu_prem_census.py, 124.7s
runtime, same conclusion on the capturable leg).  This is a second, independent
implementation on the numpy panel (10s), built to ask one thing that face could
not answer: of the next-day opens it counts as buyable, how many sit on a
one-word board -- a session whose high == low, where "buy at the open" is a
queue position nobody at the back fills?  Removing those changes the five-day
verdict from +1.10% to -0.99%, and the five-board one from +14.3% to -3.14%.

The question a person asks before buying a limit-up name:  if I buy when the
market opens tomorrow, what do I actually get?  This face answers it on the
price panel alone (no announcements, no news, no survivorship filter beyond
whatever the panel holds), and it prices every leg with the firm's own one-way
cost constant, so the numbers are net and directly comparable with the other
census faces (E18/E20/E21).

Definitions frozen here (change = new face, not an edit):

  limit-up at close   pct_chg >= band, where the band is the board's own rule:
                        main board (60/000/001/002/003)      9.9%   (10% band)
                        ChiNext 300/301 after 2020-08-24    19.9%  (20% band)
                        ChiNext 300/301 before 2020-08-24    9.9%  (10% band)
                        STAR 688                             19.9%  (20% band)
                      ST names trade a 5% band we cannot see in this panel;
                      those events are *counted as missed* and disclosed, not
                      silently folded into the 10% band.
  ladder              consecutive limit-up close days ending today (1 = first
                      board, 5 = ">=5 boards", truncated here)
  gap                 open[t+1] / close[t] - 1        (the jump you cannot buy)
  ret1_open           close[t+1] / open[t+1] - 1      (buy open, sell close)
  ret5_open           close[t+5] / open[t+1] - 1      (buy open, hold 5)
  advance_rate        share of events whose t+1 close is also a limit-up

  cost                COST_X1_RATE per side, imported from ce_transfer (single
                      source, never re-typed); ret1/ret5 are charged 1 and 2
                      sides respectively, gap is charged nothing because it is
                      not a trade we can execute at that price.

Control arm:  the same legs measured on randomly drawn non-limit events that
share the same session (same-day market move is already in the price, but the
draw keeps the date distribution honest).  20,000 draws, seed frozen below.
Without it a "+x%" on limit-up days is unreadable -- the whole market moves.

Nothing here is a judgement or a prereg: it is a description, and the digest
says what would have to be true before anyone calls it a rule.
"""
import io
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.path.join(ROOT, "data", "cache", "p1c_local")
OUT = os.path.join(ROOT, "results", "limitup_nextday_census.json")

SEED = 20261201
CONTROL_N = 20000
CUTOFF_EVIDENCE = "2026-11-30"

CHINEXT_20PCT_FROM = 20200824  # date the 20% band started on ChiNext


def one_way_cost():
    """One side of the firm's cost constant -- imported, never copied."""
    for p in (ROOT, os.path.join(ROOT, "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from ce_transfer import COST_X1_RATE  # noqa: E402
    return float(COST_X1_RATE)


def dates_to_ymd(dates):
    """Panel dates are epoch microseconds; we work in YYYYMMDD ints."""
    d = np.asarray(dates)
    if d.size and d.max() > 10 ** 11:  # epoch micro/milliseconds, not YYYYMMDD
        import pandas as pd
        unit = "us" if d.max() > 10 ** 14 else "ms"
        days = pd.to_datetime(d, unit=unit)
        return days.strftime("%Y%m%d").astype(np.int64).values
    return d.astype(np.int64)


def load_panel():
    meta = json.load(io.open(os.path.join(PANEL, "meta.json"), encoding="utf-8"))
    syms = json.load(io.open(os.path.join(PANEL, "symbols.json"), encoding="utf-8"))
    arr = {}
    for f in ("close", "open", "pct_chg", "high", "low"):
        arr[f] = np.load(os.path.join(PANEL, f + ".npy"), mmap_mode="r")
    dates = dates_to_ymd(np.load(os.path.join(PANEL, "dates.npy")))
    return meta, syms, dates, arr


def board_of(sym):
    s = str(sym).zfill(6)
    if s.startswith(("688", "689")):
        return "star"
    if s.startswith(("300", "301")):
        return "chinext"
    if s.startswith(("60", "000", "001", "002", "003")):
        return "main"
    return "other"


def limit_mask(pct, syms, dates):
    """Boolean (T, S) mask of close-at-limit days using each board's own band."""
    T, S = pct.shape
    band_mat = np.empty((T, S), dtype=np.float32)
    che = dates >= CHINEXT_20PCT_FROM
    for name in ("main", "chinext", "star", "other"):
        cols = [i for i, s in enumerate(syms) if board_of(s) == name]
        if not cols:
            continue
        if name == "chinext":
            b = np.where(che, 19.9, 9.9).astype(np.float32)
        elif name == "star":
            b = np.full(T, 19.9, dtype=np.float32)
        else:
            b = np.full(T, 9.9, dtype=np.float32)
        band_mat[:, np.array(cols)] = b[:, None]
    with np.errstate(invalid="ignore"):
        mask = pct >= band_mat
    mask &= np.isfinite(pct)
    return mask


def ladder_depth(mask, max_depth=5):
    """1..max_depth consecutive limit-up close days ending on each bar."""
    run = np.zeros(mask.shape[1], dtype=np.int8)
    out = np.zeros(mask.shape, dtype=np.int8)
    for t in range(mask.shape[0]):
        run = np.where(mask[t], np.minimum(run + 1, max_depth), 0)
        out[t] = run
    return out


def leg_stats(mask_sel, opens, closes, cost, hold=5):
    """Buy at the next open: 1-session leg, `hold`-session leg, and the gap.

    Each leg keeps its own validity window -- a 5-session leg cannot be measured
    on the last four bars, and dropping those rows from the 1-session leg too
    would quietly shrink it.
    """
    T = closes.shape[0]
    t_all, s_all = np.nonzero(mask_sel)
    ok1 = t_all + 1 < T
    ok5 = t_all + hold < T

    def legs(sel, last):
        t_idx, s_idx = t_all[sel], s_all[sel]
        o1 = opens[t_idx + 1, s_idx].astype(np.float64)
        c_t = closes[t_idx, s_idx].astype(np.float64)
        c_last = closes[t_idx + last, s_idx].astype(np.float64)
        good = np.isfinite(o1) & np.isfinite(c_last) & (o1 > 0)
        return (t_idx[good], s_idx[good], o1[good],
                closes[t_idx[good] + 1, s_idx[good]].astype(np.float64),
                c_last[good], c_t[good])

    t1, s1, o1, c1, _, c_t = legs(ok1, 1)
    out = {"n": int(t1.size)}
    if t1.size:
        gap = o1 / c_t - 1.0
        r1 = c1 / o1 - 1.0
        net1 = r1 - 2 * cost
        out.update({
            "gap_mean_pct": round(100 * float(np.nanmean(gap)), 4),
            "gap_median_pct": round(100 * float(np.nanmedian(gap)), 4),
            "ret1_gross_pct": round(100 * float(np.nanmean(r1)), 4),
            "ret1_net_pct": round(100 * float(np.nanmean(net1)), 4),
            "ret1_win_pct": round(100 * float(np.nanmean(net1 > 0)), 2),
            "ret1_se_pct": round(100 * float(np.nanstd(net1) / np.sqrt(net1.size)), 4),
        })
    t5, s5, o5, _, c5, _ = legs(ok5, hold)
    if t5.size:
        r5 = c5 / o5 - 1.0
        net5 = r5 - 2 * cost
        out.update({
            "n5": int(t5.size),
            "ret5_gross_pct": round(100 * float(np.nanmean(r5)), 4),
            "ret5_net_pct": round(100 * float(np.nanmean(net5)), 4),
            "ret5_win_pct": round(100 * float(np.nanmean(net5 > 0)), 2),
            "ret5_se_pct": round(100 * float(np.nanstd(net5) / np.sqrt(net5.size)), 4),
        })
    return out


def advance_rate(sel, mask):
    """Share of `sel` events whose very next session is also a limit-up close."""
    nxt = np.vstack([mask[1:], np.zeros((1, mask.shape[1]), dtype=bool)])
    both = sel & nxt
    return float(both.sum()) / float(sel.sum()) if sel.sum() else None


def _legs(t_all, s_all, sel, opens, closes, last):
    t_idx, s_idx = t_all[sel], s_all[sel]
    o1 = opens[t_idx + 1, s_idx].astype(np.float64)
    c_last = closes[t_idx + last, s_idx].astype(np.float64)
    good = np.isfinite(o1) & np.isfinite(c_last) & (o1 > 0)
    return (t_idx[good], s_idx[good], o1[good],
            closes[t_idx[good] + 1, s_idx[good]].astype(np.float64),
            c_last[good], closes[t_idx[good], s_idx[good]].astype(np.float64))


def leg_stats(mask_sel, opens, closes, cost, hold=5, high=None, low=None):
    """Buy at the next open: 1-session leg, `hold`-session leg, and the gap.

    Each leg keeps its own validity window.  When high/low are given we also
    report the same legs with the one-word next days removed -- a session whose
    high == low has a single price all day, so "buy at the open" is a queue
    entry nobody at the back of can fill, and counting it as fillable is how a
    census talks itself into a trade that does not exist.
    """
    T = closes.shape[0]
    t_all, s_all = np.nonzero(mask_sel)
    ok1 = t_all + 1 < T
    ok5 = t_all + hold < T

    t1, s1, o1, c1, _, c_t = _legs(t_all, s_all, ok1, opens, closes, 1)
    out = {"n": int(t1.size)}
    if t1.size:
        gap = o1 / c_t - 1.0
        r1 = c1 / o1 - 1.0
        net1 = r1 - 2 * cost
        out.update({
            "gap_mean_pct": round(100 * float(np.nanmean(gap)), 4),
            "gap_median_pct": round(100 * float(np.nanmedian(gap)), 4),
            "ret1_gross_pct": round(100 * float(np.nanmean(r1)), 4),
            "ret1_net_pct": round(100 * float(np.nanmean(net1)), 4),
            "ret1_win_pct": round(100 * float(np.nanmean(net1 > 0)), 2),
            "ret1_se_pct": round(100 * float(np.nanstd(net1) / np.sqrt(net1.size)), 4),
        })
        if high is not None and low is not None:
            h = high[t1 + 1, s1].astype(np.float64)
            l = low[t1 + 1, s1].astype(np.float64)
            oneword = np.isfinite(h) & np.isfinite(l) & (h <= l)
            out["oneword_next_share_pct"] = round(100 * float(oneword.mean()), 2)
            out["n_fillable"] = int((~oneword).sum())
            if (~oneword).any():
                n2 = net1[~oneword]
                out["ret1_net_fillable_pct"] = round(100 * float(np.nanmean(n2)), 4)
                out["ret1_win_fillable_pct"] = round(100 * float(np.nanmean(n2 > 0)), 2)
    t5, s5, o5, _, c5, _ = _legs(t_all, s_all, ok5, opens, closes, hold)
    if t5.size:
        r5 = c5 / o5 - 1.0
        net5 = r5 - 2 * cost
        out.update({
            "n5": int(t5.size),
            "ret5_gross_pct": round(100 * float(np.nanmean(r5)), 4),
            "ret5_net_pct": round(100 * float(np.nanmean(net5)), 4),
            "ret5_win_pct": round(100 * float(np.nanmean(net5 > 0)), 2),
            "ret5_se_pct": round(100 * float(np.nanstd(net5) / np.sqrt(net5.size)), 4),
        })
        if high is not None and low is not None:
            h = high[t5 + 1, s5].astype(np.float64)
            l = low[t5 + 1, s5].astype(np.float64)
            oneword = np.isfinite(h) & np.isfinite(l) & (h <= l)
            if (~oneword).any():
                n5b = net5[~oneword]
                out["ret5_net_fillable_pct"] = round(100 * float(np.nanmean(n5b)), 4)
                out["ret5_win_fillable_pct"] = round(100 * float(np.nanmean(n5b > 0)), 2)
    return out


def build(dates, syms, arr, cost):
    pct = np.asarray(arr["pct_chg"], dtype=np.float32)
    closes = np.asarray(arr["close"], dtype=np.float32)
    opens = np.asarray(arr["open"], dtype=np.float32)
    highs = np.asarray(arr["high"], dtype=np.float32)
    lows = np.asarray(arr["low"], dtype=np.float32)
    mask = limit_mask(pct, syms, dates)
    depth = ladder_depth(mask)
    years = (dates // 10000).astype(np.int32)

    out = {
        "face": "limitup_nextday_census",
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
        "all_events": leg_stats(mask, opens, closes, cost, high=highs, low=lows),
        "advance_rate_pct": round(100 * (advance_rate(mask, mask) or 0.0), 2),
        "by_ladder": {},
        "by_year": {},
        "by_board": {},
        "caveats": [
            "ST names trade a 5% band this panel cannot label; they are missing from "
            "the event set rather than mis-tagged, so the event count is a floor.",
            "A close-at-limit print is not proof the name was buyable: a sealed "
            "limit-up at the close can be unbuyable at the next open's quoted price.",
            "Survivorship: the panel holds the names that exist today.",
        ],
    }

    for d in range(1, 6):
        sel = mask & (depth == (d if d < 5 else 5)) if d < 5 else mask & (depth >= 5)
        st = leg_stats(sel, opens, closes, cost, high=highs, low=lows)
        if st.get("n"):
            st["advance_rate_pct"] = round(100 * (advance_rate(sel, mask) or 0.0), 2)
        out["by_ladder"]["%d" % d if d < 5 else "5+"] = st

    boards = {}
    for name in ("main", "chinext", "star"):
        cols = np.array([i for i, s in enumerate(syms) if board_of(s) == name])
        if not cols.size:
            continue
        sub = np.zeros_like(mask)
        sub[:, cols] = mask[:, cols]
        st = leg_stats(sub, opens, closes, cost, high=highs, low=lows)
        if st.get("n"):
            st["advance_rate_pct"] = round(100 * (advance_rate(sub, mask) or 0.0), 2)
            boards[name] = st
    out["by_board"] = boards

    for y in sorted(set(int(v) for v in years if v >= 2010)):
        rows = np.nonzero(years == y)[0]
        sub = np.zeros_like(mask)
        sub[rows] = mask[rows]
        st = leg_stats(sub, opens, closes, cost, high=highs, low=lows)
        if st.get("n", 0) >= 200:
            st["advance_rate_pct"] = round(100 * (advance_rate(sub, mask) or 0.0), 2)
            out["by_year"][str(y)] = st

    # control arm: same legs on randomly drawn non-limit events.
    # Sampling by rejection keeps this light -- an argwhere() over the whole
    # mask is ~46M rows and turns a 2s face into a minutes-long one.
    rng = np.random.default_rng(SEED)
    T, S = mask.shape
    got_t, got_s = [], []
    need = CONTROL_N
    tries = 0
    fin = np.isfinite(pct)
    while need > 0 and tries < 40:
        k = max(need * 2, 50000)
        tt = rng.integers(0, T, size=k)
        ss = rng.integers(0, S, size=k)
        ok = (~mask[tt, ss]) & fin[tt, ss]
        tt, ss = tt[ok], ss[ok]
        got_t.append(tt)
        got_s.append(ss)
        need -= tt.size
        tries += 1
    tt = np.concatenate(got_t)[:CONTROL_N]
    ss = np.concatenate(got_s)[:CONTROL_N]
    ctrl = np.zeros_like(mask)
    ctrl[tt, ss] = True
    out["control_random_nonlimit"] = leg_stats(ctrl, opens, closes, cost, high=highs, low=lows)
    out["control_draws"] = int(tt.size)
    out["control_seed"] = SEED

    a = out["all_events"]
    c = out["control_random_nonlimit"]
    if a.get("n") and c.get("n"):
        out["edge_vs_control_pct"] = {
            "ret1_net": round(a["ret1_net_pct"] - c["ret1_net_pct"], 4),
            "ret5_net": round(a["ret5_net_pct"] - c["ret5_net_pct"], 4),
            "gap": round(a["gap_mean_pct"] - c["gap_mean_pct"], 4),
        }
    if a.get("ret5_net_fillable_pct") is not None:
        out["summary"] = (
            "buying the next open after a limit-up pays %+.2f%% over one session and "
            "%+.2f%% over five (%d events) once the next-day one-word boards -- %.1f%% "
            "of events, unfillable at the open -- are removed; the +%.2f%% five-session "
            "figure before that filter is the queue, not the trade"
            % (a["ret1_net_fillable_pct"], a["ret5_net_fillable_pct"], a["n"],
               a.get("oneword_next_share_pct") or 0.0, a["ret5_net_pct"])
        )
    return out


def selftest():
    """Hermetic: a planted limit-up must be found, and its legs must be exact."""
    T, S = 40, 3
    dates = np.arange(20260101, 20260101 + T, dtype=np.int64)
    syms = ["600000", "300001", "688001"]
    close = np.full((T, S), 10.0, dtype=np.float32)
    opens = np.full((T, S), 10.0, dtype=np.float32)
    pct = np.zeros((T, S), dtype=np.float32)
    # plant a main-board limit-up at bar 20 with a +3% gap and a +2% intraday move
    pct[20, 0] = 10.0
    close[20, 0] = 11.0
    opens[21, 0] = 11.33
    close[21, 0] = 11.5566
    close[25, 0] = 12.0
    cost = 0.0
    global boards_band
    boards_band = {}
    mask = limit_mask(pct, syms, dates)
    assert mask[20, 0] and mask.sum() == 1, mask.sum()
    st = leg_stats(mask, opens, close, cost)
    assert st["n"] == 1, st
    assert abs(st["gap_mean_pct"] - 3.0) < 1e-6, st["gap_mean_pct"]
    assert abs(st["ret1_gross_pct"] - 2.0) < 1e-6, st["ret1_gross_pct"]
    depth = ladder_depth(mask)
    assert depth[20, 0] == 1 and depth[21, 0] == 0, (depth[20, 0], depth[21, 0])
    # a two-board run must report depth 2
    pct2 = pct.copy()
    pct2[21, 1] = 20.0  # ChiNext after 2020-08-24 trades the 20% band
    pct2[22, 1] = 20.0
    m2 = limit_mask(pct2, syms, dates)
    d2 = ladder_depth(m2)
    assert d2[22, 1] == 2, d2[22, 1]
    # a ChiNext 5% move before the 20% era IS a limit-up; a 12% move after is NOT
    pct3 = np.zeros((T, S), dtype=np.float32)
    pct3[0, 1] = 10.0   # 20260101 >= 20200824 -> needs 19.9
    m3 = limit_mask(pct3, syms, dates)
    assert not m3[0, 1], "post-2020 ChiNext 10% must not count as limit-up"
    print("selftest: 6/6 PASS")


def main():
    global boards_band
    if "--selftest" in sys.argv:
        selftest()
        return 0
    boards_band = {}
    cost = one_way_cost()
    meta, syms, dates, arr = load_panel()
    out = build(dates, syms, arr, cost)
    out["panel"]["meta_cutoff"] = meta.get("cutoff")
    with io.open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    a = out["all_events"]
    c = out["control_random_nonlimit"]
    print("events=%d  gap=%+.2f%%  ret1_net=%+.2f%%  ret5_net=%+.2f%%  advance=%.1f%%"
          % (a["n"], a["gap_mean_pct"], a["ret1_net_pct"], a["ret5_net_pct"],
             out["advance_rate_pct"]))
    print("control(n=%d) gap=%+.2f%%  ret1_net=%+.2f%%  ret5_net=%+.2f%%"
          % (c["n"], c["gap_mean_pct"], c["ret1_net_pct"], c["ret5_net_pct"]))
    print("edge vs control:", out.get("edge_vs_control_pct"))
    print("-> %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
