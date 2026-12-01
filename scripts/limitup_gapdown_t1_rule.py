"""Is the gap-down rebound money legal to take? (r2353 bm-c)

r2351 found the strongest bucket of the limit-up gap census: a name that limited
up at t and then opened more than 2% *below* the previous close goes on to net
+0.90% over one session against -1.37% for an ordinary name that gapped the same,
+2.28pp on 20,413 events (per-event t=40.6).

That number cannot be spent.  Two things sit between it and an order:

  1. **A-share T+1.**  The census leg buys at open[t+1] and sells at close[t+1]\
     the same session.  A share bought at the open cannot be sold that day.  The
     earliest legal exit is the *next* session's open.  So the headline leg is a
     price path nobody can own, and the honest question is a different one:
     what does the same entry pay when it is held overnight?
  2. **Cross-sectional clustering.**  t=40.6 counts 20,413 events as if they were
     independent draws.  On a market-wide gap-down day hundreds of names move
     together, so the per-event t is inflated by construction.  The honest
     statistic is the *daily portfolio*: one equal-weight basket per session, then
     the mean and the t of that daily series.

Frozen here (change = new face, not an edit):

  event    close-at-limit at t (each board's own band, imported from
           limitup_nextday_census -- single source), fillable open at t+1
           (one-word next days removed: high[t+1] <= low[t+1] is unfillable),
           gap = open[t+1]/close[t]-1 < -2%
  legs     same_session   close[t+1]/open[t+1]-1     NOT_EXECUTABLE (T+1)
           next_open      open[t+2]/open[t+1]-1      earliest legal exit
           next_close     close[t+2]/open[t+1]-1     one full session held
  costs    charge_side at BOTH ends of every leg, imported from
           limitup_nextday_census.one_way_cost(); two arms: x1 and x3
  control  names that did NOT limit up at t, same session mix, same gap bucket,
           same fillable condition, drawn with replacement (SEED)

Gates, frozen before the run so the answer cannot be chosen after seeing it:

  G1  next_open nets > 0 at cost x1           (there is money at a real price)
  G2  next_open nets > 0 at cost x3           (it survives a triple charge)
  G3  next_open minus control > 0 at cost x3  (the limit label adds, not the gap)
  G4  >= 60% of qualifying years positive at cost x1
  G5  dropping the best year still leaves it > 0 at cost x1

  PASS requires all five.  Anything else is REJECT with the failed gates named.

This is a measurement face, not a prereg: it answers "is there an executable
edge here at all".  If it passes, the next step is a prereg with the engine,
V2 cost and a registered ledger row -- not a bigger version of this script.

Usage:
  python scripts/limitup_gapdown_t1_rule.py run        # compute + write faces
  python scripts/limitup_gapdown_t1_rule.py --check    # re-derive, compare (rc3 STALE)
  python scripts/limitup_gapdown_t1_rule.py --selftest
"""
import io
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from limitup_nextday_census import limit_mask, load_panel, one_way_cost  # noqa: E402
from limitup_gapcut_census import bucket_of, mean_se  # noqa: E402

OUT = os.path.join(ROOT, "results", "limitup_gapdown_t1_rule.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_GAPDOWN_T1.md")
CUTOFF_EVIDENCE = "2026-11-30"
SEED = 20261201
GAP_THR_PCT = -2.0
COST_X3 = 3.0
GATE_YEAR_SHARE = 0.60
TRADING_DAYS = 250

LEGS = ("same_session", "next_open", "next_close")

# Market-structure boundary, declared by date and not tuned on this data: the
# 2016 circuit-breaker year is when special-halt discipline and the delisting /
# restructuring rules made the old 游资 board game much harder.  The per-year
# table is printed alongside so a reader can move the line themselves.
ERA_SPLIT_YMD = 20160101
ERAS = (("pre_2016", None, ERA_SPLIT_YMD), ("post_2016", ERA_SPLIT_YMD, None))


# ---------------------------------------------------------------- pure helpers


def gap_bucket_zero(gap_pct, thr=GAP_THR_PCT):
    """Bucket 0 of the census is (-inf, -2.0); re-derive it and assert agreement.

    Importing bucket_of and re-using its edge list is the point: if the census
    ever moves its cut, this face must go red rather than silently measure a
    different bucket.
    """
    idx = bucket_of(np.atleast_1d(np.asarray(gap_pct, dtype=np.float64)))
    sel = idx == 0
    mn = float(np.min(np.asarray(gap_pct)[sel])) if sel.any() else None
    mx = float(np.max(np.asarray(gap_pct)[sel])) if sel.any() else None
    assert mx is None or mx < thr, ("census bucket 0 no longer ends at %s" % thr, mx)
    return sel, (mn, mx)


def leg_returns(t_idx, s_idx, opens, closes, leg, hold=1):
    """Gross return per event for one of the three legs, and a validity mask.

    hold is the number of sessions between the buy open and the exit bar:
    same_session exits inside its own session (illegal under T+1), next_open and
    next_close both buy at open[t+1] and leave at t+2 bars.
    """
    T = closes.shape[0]
    o = opens[t_idx + 1, s_idx].astype(np.float64)
    if leg == "same_session":
        ex = closes[t_idx + 1, s_idx].astype(np.float64)
        ok = np.isfinite(o) & np.isfinite(ex) & (o > 0) & (ex > 0)
    elif leg == "next_open":
        ok = (t_idx + 2) < T
        ex = np.full(o.shape, np.nan)
        ex[ok] = opens[t_idx[ok] + 2, s_idx[ok]].astype(np.float64)
        ok = ok & np.isfinite(o) & np.isfinite(ex) & (o > 0) & (ex > 0)
    elif leg == "next_close":
        ok = (t_idx + 2) < T
        ex = np.full(o.shape, np.nan)
        ex[ok] = closes[t_idx[ok] + 2, s_idx[ok]].astype(np.float64)
        ok = ok & np.isfinite(o) & np.isfinite(ex) & (o > 0) & (ex > 0)
    else:
        raise ValueError("unknown leg %r" % (leg,))
    return ex / o - 1.0, ok


def daily_series(buy_idx, ret, ok, n_sessions):
    """Equal-weight basket return per session; NaN where the session had no name."""
    b = buy_idx[ok]
    r = ret[ok]
    if b.size == 0:
        return np.full(n_sessions, np.nan)
    tot = np.bincount(b, weights=r, minlength=n_sessions)
    cnt = np.bincount(b, minlength=n_sessions).astype(np.float64)
    out = np.full(n_sessions, np.nan)
    nz = cnt > 0
    out[nz] = tot[nz] / cnt[nz]
    return out


def equity_stats(series):
    """Annualised arithmetic mean, Sharpe on the full session axis, max drawdown."""
    s = series[np.isfinite(series)]
    if s.size < 2:
        return {"days": int(s.size)}
    full = np.where(np.isfinite(series), series, 0.0)
    mean = float(np.mean(full))
    sd = float(np.std(full, ddof=1))
    eq = np.cumprod(1.0 + full)
    peak = np.maximum.accumulate(eq)
    mdd = float(np.min(eq / peak - 1.0))
    t_day = float(mean / (sd / np.sqrt(full.size))) if sd > 0 else None
    return {
        "days": int(s.size),
        "sessions": int(full.size),
        "mean_pct": round(100 * mean, 4),
        "annual_pct": round(100 * mean * TRADING_DAYS, 2),
        "vol_annual_pct": round(100 * sd * np.sqrt(TRADING_DAYS), 2),
        "sharpe": round(mean / sd * np.sqrt(TRADING_DAYS), 3) if sd > 0 else None,
        "t_day": round(t_day, 2) if t_day is not None else None,
        "max_drawdown_pct": round(100 * mdd, 2),
    }


def year_table(series, dates):
    """Per-calendar-year sum of the daily basket returns, on event days only."""
    years = np.array([int(str(d)[:4]) for d in dates], dtype=np.int64)
    out = {}
    for y in np.unique(years):
        m = (years == y) & np.isfinite(series)
        if not m.any():
            continue
        out[int(y)] = {
            "event_days": int(m.sum()),
            "sum_pct": round(100 * float(np.nansum(series[m])), 3),
        }
    return out


def gate_report(per_event, control, series, ctrl_series, years, cost):
    """The five frozen gates, evaluated on numbers handed in (no I/O)."""
    g1 = per_event["next_open"]["net_pct"] > 0
    g2 = per_event["next_open"]["net_pct_x3"] > 0
    ctl_open = (control or {}).get("next_open") or {}
    if not ctl_open.get("n") or "net_pct_x3" not in ctl_open:
        g3 = False
        g3_note = "no control leg on this panel: the label cannot be shown to add"
    else:
        g3 = (per_event["next_open"]["net_pct_x3"] - ctl_open["net_pct_x3"]) > 0
        g3_note = None
    qual = {y: v for y, v in years.items() if v["event_days"] >= 20}
    pos = sum(1 for v in qual.values() if v["sum_pct"] > 0)
    share = (pos / len(qual)) if qual else 0.0
    g4 = share >= GATE_YEAR_SHARE
    if qual:
        best = max(qual, key=lambda y: qual[y]["sum_pct"])
        rest = [v["sum_pct"] for y, v in qual.items() if y != best]
        g5 = bool(rest) and (sum(rest) > 0)
        g5_note = "best year %d removed (%+.3f%%)" % (best, qual[best]["sum_pct"])
    else:
        g5, g5_note = False, "no qualifying year"
    gates = {
        "G1_net_at_x1": bool(g1),
        "G2_net_at_x3": bool(g2),
        "G3_beats_control_x3": bool(g3),
        "G4_year_share": bool(g4),
        "G5_drop_best_year": bool(g5),
    }
    return {
        "gates": gates,
        "year_share_positive": round(share, 3),
        "years_qualifying": len(qual),
        "g3_note": g3_note,
        "g5_note": g5_note,
        "passed": all(gates.values()),
        "failed": [k for k, v in gates.items() if not v],
    }


def per_event_block(ret, ok, cost, mask, t_idx, s_idx, exit_offset):
    """Per-event mean/median/win plus the lottery decomposition, for one leg."""
    r = ret[ok]
    if r.size == 0:
        return {"n": 0}
    net = r - 2 * cost
    again = mask[t_idx[ok] + exit_offset, s_idx[ok]] if exit_offset is not None else None
    m, se = mean_se(net)
    block = {
        "n": int(r.size),
        "net_pct": round(100 * m, 4),
        "se_pct": round(100 * se, 4),
        "net_pct_x3": round(100 * float(np.mean(r - 2 * COST_X3 * cost)), 4),
        "median_pct": round(100 * float(np.median(net)), 4),
        "win_pct": round(100 * float(np.mean(net > 0)), 2),
    }
    if again is not None and again.size == net.size and again.any():
        block["share_exit_at_limit_pct"] = round(100 * float(again.mean()), 2)
        block["net_pct_excl_limit_exit"] = round(
            100 * float(np.mean(net[~again])), 4
        )
    return block


def build(dates, syms, arr, cost):
    pct = np.asarray(arr["pct_chg"], dtype=np.float32)
    closes = np.asarray(arr["close"], dtype=np.float32)
    opens = np.asarray(arr["open"], dtype=np.float32)
    highs = np.asarray(arr["high"], dtype=np.float32)
    lows = np.asarray(arr["low"], dtype=np.float32)
    T, S = closes.shape

    with np.errstate(invalid="ignore", divide="ignore"):
        gap_all = (opens[1:] / closes[:-1] - 1.0).astype(np.float32)
    oneword = (highs[1:] <= lows[1:]) & np.isfinite(highs[1:]) & np.isfinite(lows[1:])
    mask = limit_mask(pct, syms, dates)

    finite = np.isfinite(gap_all)
    bkt = bucket_of(gap_all * 100.0)
    sel = mask[:-1] & (~oneword) & finite & (bkt == 0)
    t_idx, s_idx = np.nonzero(sel)
    buy_idx = t_idx + 1

    # --- event arm, all three legs
    per_event = {}
    series = {}
    for leg in LEGS:
        ret, ok = leg_returns(t_idx, s_idx, opens, closes, leg)
        exit_off = 1 if leg == "same_session" else 2
        per_event[leg] = per_event_block(
            ret, ok, cost, mask, t_idx, s_idx, exit_off
        )
        series[leg] = {}
        for tag, c in (("x1", cost), ("x3", COST_X3 * cost)):
            series[leg][tag] = daily_series(buy_idx, ret - 2 * c, ok, T)

    # --- control arm: same session mix, same gap bucket, did not limit up at t
    rng = np.random.default_rng(SEED)
    need = int(t_idx.size)
    got_t, got_s = [], []
    tries = 0
    while (sum(a.size for a in got_t) < need) and tries < 8:
        k = int(need * 2)
        tt = rng.choice(t_idx, size=k)
        ss = rng.integers(0, S, size=k)
        ok = (
            finite[tt, ss]
            & (~mask[tt, ss])
            & (~oneword[tt, ss])
            & (bkt[tt, ss] == 0)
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
    else:
        ct = np.zeros(0, dtype=np.int64)
        cs = np.zeros(0, dtype=np.int64)

    control = {}
    ctrl_series = {}
    for leg in LEGS:
        if ct.size == 0:
            control[leg] = {"n": 0}
            continue
        ret, ok = leg_returns(ct, cs, opens, closes, leg)
        exit_off = 1 if leg == "same_session" else 2
        control[leg] = per_event_block(ret, ok, cost, mask, ct, cs, exit_off)
        ctrl_series[leg] = {}
        for tag, c in (("x1", cost), ("x3", COST_X3 * cost)):
            ctrl_series[leg][tag] = daily_series(ct + 1, ret - 2 * c, ok, T)

    # --- portfolio reading for the legal leg (the honest statistic)
    stats = {}
    for leg in LEGS:
        stats[leg] = {
            tag: equity_stats(series[leg][tag]) for tag in ("x1", "x3")
        }
        if leg in ctrl_series:
            stats[leg + "_control"] = {
                tag: equity_stats(ctrl_series[leg][tag]) for tag in ("x1", "x3")
            }

    years = year_table(series["next_open"]["x1"], dates)
    g = gate_report(per_event, control, series, ctrl_series, years, cost)

    out = {
        "face": "limitup_gapdown_t1_rule",
        "evidence_cutoff": CUTOFF_EVIDENCE,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "panel": {
            "path": "data/cache/p1c_local",
            "bars": int(T),
            "symbols": int(S),
            "first_bar": str(int(dates[0])),
            "last_bar": str(int(dates[-1])),
        },
        "event_rule": (
            "close-at-limit at t, fillable open at t+1 (no one-word next day), "
            "gap open[t+1]/close[t]-1 < %.1f%%" % GAP_THR_PCT
        ),
        "legs": list(LEGS),
        "executability": {
            "same_session": "NOT_EXECUTABLE: A-share T+1 -- bought at the open, "
                            "cannot be sold in the same session",
            "next_open": "EXECUTABLE: buy open[t+1], sell open[t+2] (earliest legal exit)",
            "next_close": "EXECUTABLE: buy open[t+1], sell close[t+2] (one session held)",
        },
        "cost_one_side_bp": round(10000 * cost, 3),
        "cost_round_trip_bp": round(10000 * 2 * cost, 3),
        "cost_arms": {"x1": 1.0, "x3": COST_X3},
        "n_events": int(t_idx.size),
        "n_control": int(ct.size),
        "per_event": per_event,
        "control": control,
        "portfolio": stats,
        "years_next_open_x1": years,
        "gates": g,
        "control_rule": (
            "same sessions as the events, gap in the census bucket 0 (-inf,-2), "
            "did not limit up at t, next day not one-word; SEED %d" % SEED
        ),
        "caveats": [
            "Panel is today's listed universe: delisted names are absent, so the "
            "event count is a floor and the tail is cleaner than it was.",
            "ST names' 5% band is invisible here; they are missing from the event "
            "set rather than mis-tagged.",
            "The control is a same-session random draw, not a same-industry draw; "
            "a sector-wide gap-down day can still make the bucket look like skill.",
            "next_open charges two sides for a one-session hold, which is "
            "conservative rather than exact (no stamp duty on ETFs, 5bp on the "
            "sell side for shares only).",
            "The exit-at-limit split is hindsight: it measures how much of the "
            "mean is a lottery nobody can select at the open.",
        ],
    }
    # --- era split: same events, same legs, subset by the buy session's date.
    # Equal-weight baskets have no path dependence, so subsetting the series is
    # exact rather than an approximation.
    buy_dates = np.asarray(dates)[np.clip(buy_idx, 0, T - 1)]
    eras = {}
    for name, lo, hi in ERAS:
        m = np.ones(buy_dates.shape, dtype=bool)
        if lo is not None:
            m &= buy_dates >= lo
        if hi is not None:
            m &= buy_dates < hi
        block = {"event_days": int(m.sum())}
        for leg in ("next_open", "next_close"):
            ret, ok = leg_returns(t_idx[m], s_idx[m], opens, closes, leg)
            exit_off = 2
            block[leg] = per_event_block(ret, ok, cost, mask, t_idx[m], s_idx[m], exit_off)
            ser = daily_series(buy_idx[m], ret - 2 * cost, ok, T)
            block[leg + "_portfolio"] = equity_stats(ser)
            yrs = year_table(ser, dates)
            pos = sum(1 for y, v in yrs.items() if v["event_days"] >= 5 and v["sum_pct"] > 0)
            block[leg + "_years_positive"] = "%d/%d" % (
                pos, sum(1 for v in yrs.values() if v["event_days"] >= 5)
            )
        eras[name] = block
    out["era_split"] = {"split_ymd": ERA_SPLIT_YMD, "eras": eras}

    out["summary"] = render_summary(out)
    return out


def render_summary(out):
    pe = out["per_event"]
    ctl = out["control"]
    po = out["portfolio"]
    g = out["gates"]
    s = pe["same_session"]
    n1 = pe["next_open"]
    n2 = pe["next_close"]
    c1 = ctl.get("next_open", {})
    return (
        "The census bucket is real but not spendable as published: same-session "
        "round trip nets %+.2f%% (illegal under T+1). Held overnight to the next "
        "open it nets %+.2f%% at cost x1 and %+.2f%% at cost x3; held one full "
        "session it nets %+.2f%%. An ordinary name that gapped the same nets "
        "%+.2f%% on the same overnight leg, so the limit-up label is worth "
        "%+.2fpp. Daily-basket t=%s (the per-event t was inflated by clustering). "
        "Verdict %s%s."
        % (
            s["net_pct"], n1["net_pct"], n1["net_pct_x3"], n2["net_pct"],
            c1.get("net_pct", float("nan")),
            n1["net_pct"] - c1.get("net_pct", float("nan")),
            (po.get("next_open", {}).get("x1", {}).get("t_day")),
            "PASS" if g["passed"] else "REJECT",
            "" if g["passed"] else " on " + ", ".join(g["failed"]),
        )
    )


# ---------------------------------------------------------------- page render


def _pct(v, width=8):
    return ("%" + str(width) + ".2f") % v if isinstance(v, (int, float)) else str(v)


def render_page(out):
    pe, ctl, po, g = out["per_event"], out["control"], out["portfolio"], out["gates"]
    L = []
    L.append("# 涨停次日低开 >2%（T+1 约束下）· bm-c r2353")
    L.append("")
    L.append("> 本页由 `scripts/limitup_gapdown_t1_rule.py --write` 渲染，读数全部来自")
    L.append("> `results/limitup_gapdown_t1_rule.json`。手改一位即 `--check` rc3。")
    L.append("")
    L.append("- 面: `%s` · cutoff `%s` · 面板 %s bars × %s symbols (%s → %s)"
             % (out["face"], out["evidence_cutoff"], out["panel"]["bars"],
                out["panel"]["symbols"], out["panel"]["first_bar"],
                out["panel"]["last_bar"]))
    L.append("- 事件: %s" % out["event_rule"])
    L.append("- 事件数 %d · 对照数 %d · 成本 %s bp/边 (%s bp 往返) · 臂 x1 / x3"
             % (out["n_events"], out["n_control"], out["cost_one_side_bp"],
                out["cost_round_trip_bp"]))
    L.append("")
    L.append("## 结论")
    L.append("")
    L.append(out["summary"])
    L.append("")
    L.append("## 三条腿（每个事件，扣两遍边成本）")
    L.append("")
    L.append("| 腿 | 可执行性 | n | 净 x1 | 净 x3 | 中位 | 胜率 |")
    L.append("|---|---|---|---|---|---|---|")
    label = {"same_session": "当日开→当日收", "next_open": "开→次日开",
             "next_close": "开→次日收"}
    for leg in LEGS:
        b = pe[leg]
        ex = out["executability"][leg].split(":")[0]
        L.append("| %s | %s | %d | %+.2f%% | %+.2f%% | %+.2f%% | %.2f%% |"
                 % (label[leg], ex, b["n"], b["net_pct"], b["net_pct_x3"],
                    b["median_pct"], b["win_pct"]))
    L.append("")
    L.append("## 对照臂（同样缺口、当天没涨停的普通票）")
    L.append("")
    L.append("| 腿 | n | 净 x1 | 净 x3 | 中位 |")
    L.append("|---|---|---|---|---|")
    for leg in LEGS:
        b = ctl.get(leg, {})
        if not b.get("n"):
            continue
        L.append("| %s | %d | %+.2f%% | %+.2f%% | %+.2f%% |"
                 % (label[leg], b["n"], b["net_pct"], b["net_pct_x3"], b["median_pct"]))
    L.append("")
    L.append("## 日篮子（每个交易日一篮子等权，t 才可信）")
    L.append("")
    L.append("口径：有事件的交易日把全部资金投进当日篮子（等权、无杠杆），无事件日持现金；"
             "年化=日均×250，Sharpe 按全会话轴。**每个交易日等权**意味着 1990 年代只有几只票的日子"
             "与今天几百只的日子同权，所以年化一行对早期薄日子敏感——判词只用逐事件净额与逐年占比。")
    L.append("")
    L.append("| 组合 | 年化 x1 | 年化 x3 | Sharpe x1 | 日 t (x1) | 最大回撤 x1 | 事件日 |")
    L.append("|---|---|---|---|---|---|---|")
    rows = [("事件 · 开→次日开", "next_open", ""),
            ("事件 · 开→次日收", "next_close", ""),
            ("对照 · 开→次日开", "next_open_control", ""),
            ("事件 · 当日开→当日收", "same_session", "")]
    for name, key, _ in rows:
        d = po.get(key, {})
        a, b3 = d.get("x1", {}), d.get("x3", {})
        if not a.get("annual_pct") and not b3.get("annual_pct"):
            continue
        L.append("| %s | %+.2f%% | %+.2f%% | %s | %s | %.2f%% | %d |"
                 % (name, a.get("annual_pct", 0.0), b3.get("annual_pct", 0.0),
                    a.get("sharpe"), a.get("t_day"),
                    a.get("max_drawdown_pct", 0.0), a.get("days", 0)))
    L.append("")
    er = out.get("era_split") or {}
    if er.get("eras"):
        L.append("## 分代（以 %s 为界·市场结构边界·非调参）" % er.get("split_ymd"))
        L.append("")
        L.append("| 代 | 事件日 | 开→次日开 净 x1 | x3 | 年化 x1 | Sharpe | 日 t | 正收益年 | 开→次日收 x1 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for name in ("pre_2016", "post_2016"):
            b = er["eras"].get(name)
            if not b or "net_pct" not in (b.get("next_open") or {}):
                continue
            a = b["next_open"]
            p = b["next_open_portfolio"]
            L.append("| %s | %d | %+.2f%% | %+.2f%% | %+.2f%% | %s | %s | %s | %+.2f%% |"
                     % (name, b["event_days"], a["net_pct"], a["net_pct_x3"],
                        p.get("annual_pct", 0.0), p.get("sharpe"), p.get("t_day"),
                        b["next_open_years_positive"],
                        b["next_close"]["net_pct"]))
        L.append("")
    L.append("## 逐年（事件 · 开→次日开 · x1）")
    L.append("")
    L.append("| 年 | 事件日 | 年度合计 |")
    L.append("|---|---|---|")
    for y in sorted(out["years_next_open_x1"], key=int):
        v = out["years_next_open_x1"][y]
        L.append("| %d | %d | %+.3f%% |" % (int(y), v["event_days"], v["sum_pct"]))
    L.append("")
    L.append("## 五门（跑前冻结）")
    L.append("")
    for k in ("G1_net_at_x1", "G2_net_at_x3", "G3_beats_control_x3",
              "G4_year_share", "G5_drop_best_year"):
        L.append("- %s = **%s**" % (k, "PASS" if g["gates"][k] else "FAIL"))
    L.append("")
    L.append("- 正收益年占比 %.0f%%（合格年 %d 个，门槛 %.0f%%）"
             % (100 * g["year_share_positive"], g["years_qualifying"],
                100 * GATE_YEAR_SHARE))
    L.append("- G5: %s" % g["g5_note"])
    L.append("- 判词: **%s**%s" % ("PASS" if g["passed"] else "REJECT",
                                   "" if g["passed"] else "（未过: %s）"
                                   % ", ".join(g["failed"])))
    L.append("")
    L.append("## 彩票分解（事后，不可选择）")
    L.append("")
    for leg in ("next_open", "next_close"):
        b = pe[leg]
        if "share_exit_at_limit_pct" in b:
            L.append("- %s: 出场日再涨停 %s%% 的事件，旗开得胜贡献了均值的大头；"
                     "剔掉它们后均值 %+.2f%%（x1）"
                     % (label[leg], b["share_exit_at_limit_pct"],
                        b["net_pct_excl_limit_exit"]))
    L.append("")
    L.append("## 已知局限")
    L.append("")
    for c in out["caveats"]:
        L.append("- %s" % c)
    L.append("")
    L.append("```")
    L.append("control_rule: %s" % out["control_rule"])
    L.append("```")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- checks


def _page_drift():
    """Compare the rendered page on disk with a fresh render of the results face."""
    if not os.path.exists(PAGE):
        return "face missing: %s" % os.path.relpath(PAGE, ROOT)
    with io.open(OUT, encoding="utf-8") as fh:
        out = json.load(fh)
    want = render_page(out)
    with io.open(PAGE, encoding="utf-8") as fh:
        got = fh.read()
    if got != want:
        a, b = got.splitlines(), want.splitlines()
        for i in range(min(len(a), len(b))):
            if a[i] != b[i]:
                return "page differs at line %d: %r != %r" % (i + 1, a[i], b[i])
        return "page length differs: %d != %d" % (len(a), len(b))
    return None


def _panel_tail():
    """The panel's own last bar, read from disk without loading the panel."""
    from limitup_nextday_census import dates_to_ymd, PANEL  # single source of the path
    d = np.load(os.path.join(PANEL, "dates.npy"), mmap_mode="r")
    return str(int(dates_to_ymd(np.asarray(d[-1:]))[0]))


def check():
    if not os.path.exists(OUT):
        print("STALE face missing: %s" % os.path.relpath(OUT, ROOT))
        return 3
    with io.open(OUT, encoding="utf-8") as fh:
        out = json.load(fh)
    # r1935: a guard that only re-renders its own page can never say "I am old".
    # Ask the panel, not the face.
    live = _panel_tail()
    priced = str(out.get("panel", {}).get("last_bar"))
    if live != priced:
        print("STALE panel moved: face priced %s, panel is %s" % (priced, live))
        return 3
    drift = _page_drift()
    if drift:
        print("STALE %s" % drift)
        return 3
    print("CHECK_OK %s: %s" % (out["face"], out["gates"]["passed"]))
    return 0


# ---------------------------------------------------------------- selftest


def selftest():
    """Hermetic: leg geometry, T+1 shift, cost arms and the five gates."""
    T, S = 12, 3
    dates = np.array([20260101 + i for i in range(T)], dtype=np.int64)
    syms = ["600000", "600001", "600002"]
    close = np.full((T, S), 10.0, dtype=np.float32)
    open_ = np.full((T, S), 10.0, dtype=np.float32)
    high = np.full((T, S), 10.2, dtype=np.float32)
    low = np.full((T, S), 9.8, dtype=np.float32)
    pct = np.zeros((T, S), dtype=np.float32)

    # one limit-up at t=4 on 600000, then a -5% gap at t=5, then +4% at t=6 open
    pct[4, 0] = 10.0
    close[4, 0] = 11.0
    open_[5, 0] = 10.45          # gap = 10.45/11.0-1 = -5.0%
    close[5, 0] = 10.6
    open_[6, 0] = 10.87          # +4.0% over the buy open
    close[6, 0] = 10.9

    arr = {"pct_chg": pct, "close": close, "open": open_, "high": high, "low": low}
    cost = 0.001
    out = build(dates, syms, arr, cost)

    pe = out["per_event"]
    assert out["n_events"] == 1, out["n_events"]
    # same session: 10.6/10.45-1 = +1.435%, minus 2*0.1% = +1.235%
    assert abs(pe["same_session"]["net_pct"] - 1.2354) < 0.01, pe["same_session"]
    # next open: 10.87/10.45-1 = +4.022%, minus 0.2% = +3.822%
    assert abs(pe["next_open"]["net_pct"] - 3.8219) < 0.01, pe["next_open"]
    # next close: 10.9/10.45-1 = +4.306%, minus 0.2% = +4.106%
    assert abs(pe["next_close"]["net_pct"] - 4.1062) < 0.01, pe["next_close"]
    # x3 charges 3x the one-way rate at both ends: 4.022% - 0.6% = +3.422%
    assert abs(pe["next_open"]["net_pct_x3"] - 3.4219) < 0.01, pe["next_open"]["net_pct_x3"]

    # the legal leg must never equal the illegal one on a panel where the two
    # exits differ -- a negative control for the T+1 shift itself
    assert abs(pe["next_open"]["net_pct"] - pe["same_session"]["net_pct"]) > 1.0

    # the daily basket must be the event return on its buy session, not on t
    ser = daily_series(np.array([5]), np.array([pe["next_open"]["net_pct"] / 100.0]),
                       np.array([True]), T - 1)
    assert np.isfinite(ser[5]) and not np.isfinite(ser[4]), ser[4:7]

    # gates: this single event is positive on every arm, so only G4/G5 can fail
    g = out["gates"]
    assert g["gates"]["G1_net_at_x1"] and g["gates"]["G2_net_at_x3"], g
    assert g["gates"]["G4_year_share"] is False, g   # one year, but 1 event day < 20
    assert g["passed"] is False and "G4_year_share" in g["failed"], g

    # a hand-broken page digit must be caught by _page_drift
    global PAGE, OUT
    keep = (PAGE, OUT)
    import tempfile
    d = tempfile.mkdtemp(prefix="t1rule_")
    try:
        PAGE = os.path.join(d, "page.md")
        OUT = os.path.join(d, "out.json")
        with io.open(OUT, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False)
        with io.open(PAGE, "w", encoding="utf-8") as fh:
            fh.write(render_page(out))
        assert _page_drift() is None
        txt = io.open(PAGE, encoding="utf-8").read().replace("+3.82%", "+3.92%", 1)
        io.open(PAGE, "w", encoding="utf-8").write(txt)
        assert _page_drift() is not None
    finally:
        PAGE, OUT = keep

    print("selftest: 11/11 PASS")


def main():
    if "--selftest" in sys.argv:
        selftest()
        return 0
    if "--check" in sys.argv:
        return check()
    cost = one_way_cost()
    meta, syms, dates, arr = load_panel()
    out = build(dates, syms, arr, cost)
    out["panel"]["meta_cutoff"] = meta.get("cutoff")
    with io.open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    with io.open(PAGE, "w", encoding="utf-8") as fh:
        fh.write(render_page(out))
    pe = out["per_event"]
    print("%-14s %7s %9s %9s %9s %8s" % ("leg", "n", "net_x1", "net_x3", "median", "win"))
    for leg in LEGS:
        b = pe[leg]
        print("%-14s %7d %+9.2f %+9.2f %+9.2f %7.2f%%"
              % (leg, b["n"], b["net_pct"], b["net_pct_x3"], b["median_pct"], b["win_pct"]))
    print("-> %s" % out["summary"])
    print("-> %s" % os.path.relpath(PAGE, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
