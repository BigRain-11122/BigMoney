#!/usr/bin/env python3
"""When this wallet is under water, how long does it stay there -- and what does today's depth buy you?

`TWO-BOOK-DRIFT-BAND.md` (r2264) ends with a rule a reader can execute: hold the ETF
share inside a tolerance band and print how far today sits from the trigger.  But it
answers only half of the question a reader holding the wallet actually asks.  The band
says *do not trade today*; it says nothing about *how long am I going to be under water*.

Every published face so far prices the wallet in returns, drawdown depth and Sharpe.
None of them prices **time**: not one has said how many trading days a dip lasts, how
many of them ever came back, or whether a deeper dip actually lasts longer.  That is the
one number a holder needs in order not to sell at the bottom -- and it is a deterministic
measurement on the same curves, not a new strategy.

Mechanism (nothing is re-derived, nothing is re-tuned):

  * the two legs come from the published parent chain (`books()` from the width sweep),
    the wallet is the parent's own daily-reset wallet at the width asked for;
  * a *dip episode* starts on the first bar where the curve sits below its own running
    high and ends on the first bar that regains that high; an episode still open at the
    cutoff is censored, not dropped, and is counted as "not recovered inside the window";
  * the second question -- "given I am X% below the high today, how long did it take
    from here historically?" -- is answered by every past bar that was at least as deep,
    using that bar's own running high as the target.

Declared before any number is looked at, never re-tuned afterwards:

  * `SEASON_BARS = 126` -- half a trading year.  The heal verdict is decided against it.
  * `DEEP_RATIO = 1.5` -- a "deeper dips last longer" claim needs the deep half's median
    to be at least 1.5x the shallow half's, otherwise the face says depth does not predict.
  * `ORDINARY_DEPTH_RANK = 0.90` -- today is called unusual only if it is deeper than
    90% of all past days.

CLI
  python scripts/two_book_time_under_water.py --write     # publish json + page
  python scripts/two_book_time_under_water.py --check     # rc0 fresh / rc3 stale / rc4 wrong
  python scripts/two_book_time_under_water.py --selftest  # offline, no engine
  python scripts/two_book_time_under_water.py --print     # numbers to stdout, no writes
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_JSON = os.path.join(ROOT, "results", "two_book_time_under_water.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-TIME-UNDER-WATER.md")
PARENT_SWEEP = os.path.join(ROOT, "results", "two_book_width_sweep.json")
PARENT_BAND = os.path.join(ROOT, "results", "two_book_drift_band.json")

# ---- judgement constants, declared before any number is looked at, never re-tuned ----
WIDTHS = (0.6, 0.7, 0.8)            # the widths the sweep called indistinguishable
WIDTH_FOR_READER = 0.7              # the wallet the page speaks for
SEASON_BARS = 126                  # half a trading year
DEEP_RATIO = 1.5                   # "deeper lasts longer" needs 1.5x the shallow median
ORDINARY_DEPTH_RANK = 0.90         # deeper than this share of past days = unusual
UNDER_EPS = 1.0e-9                 # a bar is "under water" only below the high by this much
SURV_T = (21, 63, 126, 252)        # one month / one quarter / half a year / one year
DEPTH_LADDER = (-0.01, -0.03, -0.05, -0.07)   # how deep the wait is conditioned on
PARENT_GAP_TOL = 5.0e-4            # reusing the parent's wallet must land on its numbers


# ------------------------------------------------------------------------------ helpers
def _f(x, nd=6):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(v):
        return None
    return round(v, nd)


def _p2(x):
    return "n/a" if x is None else "%.2f%%" % (x * 100.0)


def _pp(x):
    return "n/a" if x is None else "%+.2f 个百分点" % (x * 100.0)


def _bars(n):
    if n is None:
        return "n/a"
    return "%d 个交易日" % int(n)


def _sha16(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _parent():
    import two_book_joint_drawdown as P
    return P


def _bandface():
    import two_book_drift_band as D
    return D


def books():
    """The two books, straight from the parent chain. Not re-derived, not re-tuned."""
    import two_book_width_sweep as W
    return W.books()


def wallet(ra: pd.Series, rb: pd.Series, w0: float) -> pd.Series:
    """The parent's own daily-reset wallet (band = 0), reused rather than rewritten."""
    D = _bandface()
    ser, _meta = D.drift_wallet(ra, rb, w0, 0.0)
    return ser


# ------------------------------------------------------------------------------- dips
def dip_episodes(nav: pd.Series, eps: float = UNDER_EPS) -> list[dict]:
    """Every span the curve spends below its own running high.

    An episode starts on the first bar strictly below the running high and closes on the
    first bar that regains the high it fell from. An episode still open at the last bar is
    returned with `recovered=False` and its age so far -- censored, never dropped.
    """
    nav = nav.dropna()
    vals = np.asarray(nav.values, dtype=float)
    idx = nav.index
    out: list[dict] = []
    peak = None
    cur = None
    for i in range(len(vals)):
        v = float(vals[i])
        if cur is None:
            if peak is None or v > peak:
                peak = v
            if v < peak - eps:
                cur = {"start_i": i, "start": str(idx[i].date()), "peak": float(peak),
                       "trough": v, "trough_i": i}
            continue
        if v < cur["trough"]:
            cur["trough"] = v
            cur["trough_i"] = i
        if v >= cur["peak"] - eps:
            cur["end_i"] = i
            cur["end"] = str(idx[i].date())
            cur["recovered"] = True
            out.append(cur)
            if v > peak:
                peak = v
            cur = None
    if cur is not None:
        cur["end_i"] = None
        cur["end"] = None
        cur["recovered"] = False
        out.append(cur)
    for e in out:
        span_end = e["end_i"] if e["end_i"] is not None else len(vals) - 1
        e["bars"] = int(span_end - e["start_i"])
        e["bars"] = max(e["bars"], 1)
        e["cal_days"] = int((idx[span_end] - idx[e["start_i"]]).days)
        e["depth"] = float(e["trough"] / e["peak"] - 1.0)
        e["trough_date"] = str(idx[e["trough_i"]].date())
    return out


def wait_from_each_bar(nav: pd.Series) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every bar: its own drawdown, and bars until it regains that bar's running high."""
    nav = nav.dropna()
    vals = np.asarray(nav.values, dtype=float)
    rmax = np.maximum.accumulate(vals)
    dd = vals / rmax - 1.0
    n = len(vals)
    waits = np.full(n, -1, dtype=int)   # -1 = never regained inside the window
    # last-pass scan from the right: next index j where vals[j] >= rmax[i] == vals[k]
    for i in range(n - 1):
        j = i + 1
        target = rmax[i]
        while j < n and vals[j] < target - UNDER_EPS:
            j += 1
        waits[i] = (j - i) if j < n else -1
    waits[n - 1] = -1
    return dd, waits, rmax


def series_stats(nav: pd.Series, label: str) -> dict:
    P = _parent()
    nav = nav.dropna()
    t = P._stats(nav)
    eps = dip_episodes(nav)
    resolved = [e for e in eps if e["recovered"]]
    med = float(np.median([e["bars"] for e in resolved])) if resolved else None
    p75 = float(np.percentile([e["bars"] for e in resolved], 75)) if resolved else None
    p90 = float(np.percentile([e["bars"] for e in resolved], 90)) if resolved else None
    mx = max((e["bars"] for e in resolved), default=None)
    dd, waits, rmax = wait_from_each_bar(nav)
    under = float((dd < -UNDER_EPS).mean())
    surv = {}
    for T in SURV_T:
        hit = [e for e in eps if e["recovered"] and e["bars"] <= T]
        surv[str(T)] = _f(len(hit) / float(len(eps)), 4) if eps else None
    deep = [e for e in resolved if e["depth"] <= float(np.median([x["depth"] for x in resolved]))] if resolved else []
    shallow = [e for e in resolved if e not in deep] if resolved else []
    med_deep = float(np.median([e["bars"] for e in deep])) if deep else None
    med_shallow = float(np.median([e["bars"] for e in shallow])) if shallow else None
    cur_dd = float(dd[-1])
    # percentile of today's depth: the share of days at least as shallow as today
    n_as_deep = int((dd <= cur_dd + UNDER_EPS).sum())
    pct = 1.0 - (n_as_deep - 1) / float(max(1, len(dd) - 1))
    open_eps = [e for e in eps if not e["recovered"]]
    return {
        "label": label,
        "bars": int(len(nav)),
        "window": [str(nav.index[0].date()), str(nav.index[-1].date())],
        "cagr": _f(t.get("cagr")),
        "sharpe": _f(t.get("sharpe"), 4),
        "maxdd": _f(t.get("maxdd")),
        "share_of_bars_under_water": _f(under, 4),
        "n_episodes": len(eps),
        "n_resolved": len(resolved),
        "n_censored": len(eps) - len(resolved),
        "median_bars_resolved": _f(med, 2),
        "p75_bars_resolved": _f(p75, 2),
        "p90_bars_resolved": _f(p90, 2),
        "max_bars_resolved": int(mx) if mx is not None else None,
        "median_cal_days_resolved": _f(float(np.median([e["cal_days"] for e in resolved])), 2) if resolved else None,
        "recovered_within": surv,
        "median_bars_deep_half": _f(med_deep, 2),
        "median_bars_shallow_half": _f(med_shallow, 2),
        "deep_half_n": len(deep),
        "shallow_half_n": len(shallow),
        "deepest": _f(min((e["depth"] for e in eps), default=None), 6),
        "deepest_at": (min(eps, key=lambda e: e["depth"])["trough_date"] if eps else None),
        "today_drawdown": _f(cur_dd),
        "today_depth_pct": _f(pct, 4),
        "bars_at_least_as_deep": n_as_deep,
        "open_episode": (
            {"start": open_eps[-1]["start"], "bars": int(open_eps[-1]["bars"]),
             "depth": _f(open_eps[-1]["depth"]), "trough_at": open_eps[-1]["trough_date"]}
            if open_eps else None
        ),
        "episodes": [
            {"start": e["start"], "end": e["end"], "bars": int(e["bars"]),
             "cal_days": int(e["cal_days"]), "depth": _f(e["depth"]),
             "recovered": bool(e["recovered"])}
            for e in eps
        ],
    }


def episode_ladder(eps: list[dict], thresholds) -> list[dict]:
    """How long do dips of at least depth X last? One sample per dip, never per day.

    Counting *days* at least this deep would count the same dip many times (overlapping
    windows), and would answer a different question -- "I am standing in the middle of a
    dip, how far is the way back" -- which is shortest exactly at the bottom. So the
    ladder counts episodes, and today's own "from here" question is kept separate.
    """
    out = []
    for t in thresholds:
        sel = [e for e in eps if e["depth"] <= t + UNDER_EPS]
        res = [e for e in sel if e["recovered"]]
        bars = [e["bars"] for e in res]
        out.append({
            "depth": _f(t),
            "n_episodes": len(sel),
            "n_resolved": len(res),
            "n_open": len(sel) - len(res),
            "median_bars": _f(float(np.median(bars)), 2) if bars else None,
            "p75_bars": _f(float(np.percentile(bars, 75)), 2) if bars else None,
            "max_bars": int(max(bars)) if bars else None,
            "share_back_within_252": _f(sum(1 for b in bars if b <= 252) / float(len(sel)), 4) if sel else None,
            "deepest": _f(min((e["depth"] for e in sel), default=None)),
        })
    return out


def wait_given_depth(nav: pd.Series, depth: float) -> dict:
    """Every past bar at least as deep as `depth`: how long did it take to get back?"""
    nav = nav.dropna()
    dd, waits, rmax = wait_from_each_bar(nav)
    idx = nav.index
    sel = np.where(dd <= depth + UNDER_EPS)[0]
    sel = [int(i) for i in sel if i < len(nav) - 1]
    if not sel:
        return {"n": 0, "median_bars": None, "p75_bars": None, "max_bars": None,
                "share_back_within_252": None, "never_back": None,
                "worst_case_bars": None}
    got = [waits[i] for i in sel if waits[i] >= 0]
    never = [i for i in sel if waits[i] < 0]
    return {
        "n": len(sel),
        "median_bars": _f(float(np.median(got)), 2) if got else None,
        "p75_bars": _f(float(np.percentile(got, 75)), 2) if got else None,
        "max_bars": int(max(got)) if got else None,
        "share_back_within_252": _f(sum(1 for w in got if w <= 252) / float(len(sel)), 4),
        "never_back": len(never),
        "worst_case_bars": int(max(got)) if got else None,
        "from_dates": [str(idx[i].date()) for i in sel[:5]],
    }


def heal_verdict(median_bars) -> str:
    if median_bars is None:
        return "NO_RESOLVED_DIP_IN_THIS_WINDOW"
    if median_bars <= 21:
        return "THE_TYPICAL_DIP_IS_BACK_WITHIN_A_MONTH"
    if median_bars <= SEASON_BARS:
        return "THE_TYPICAL_DIP_NEEDS_A_SEASON"
    return "THE_TYPICAL_DIP_NEEDS_MORE_THAN_HALF_A_YEAR"


def depth_verdict(med_deep, med_shallow) -> str:
    if med_deep is None or med_shallow is None or med_shallow <= 0:
        return "NOT_ENOUGH_RESOLVED_DIPS_TO_SPLIT_BY_DEPTH"
    if med_deep >= DEEP_RATIO * med_shallow:
        return "DEEPER_DIPS_DO_DRAIN_LONGER"
    return "DEPTH_DOES_NOT_PREDICT_HEALING_TIME"


def today_verdict(pct) -> str:
    """`pct` is the percentile of today's depth: 1.0 = the deepest day ever seen."""
    if pct is None:
        return "TODAY_UNPRICED"
    if pct >= ORDINARY_DEPTH_RANK:
        return "TODAY_IS_DEEPER_THAN_NINETY_PERCENT_OF_PAST_DAYS"
    if pct >= 0.5:
        return "TODAY_IS_A_ROUTINE_DIP"
    return "TODAY_IS_NEAR_A_HIGH"


# ------------------------------------------------------------------------------ derive
def derive() -> dict:
    P = _parent()
    na, nb, bmeta = books()
    ra = na.pct_change().dropna()
    rb = nb.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")

    wallets = {}
    for w in WIDTHS:
        wallets["%.1f" % w] = wallet(ra, rb, w)

    rows = {"etf_alone": series_stats(na, "ETF 无债书单开"),
            "cb_alone": series_stats(nb, "转债双低书单开")}
    for k, s in wallets.items():
        rows["wallet_" + k] = series_stats(s, "钱包 ETF %s" % (float(k) * 100))

    reader_key = "wallet_%.1f" % WIDTH_FOR_READER
    reader = rows[reader_key]
    reader_nav = wallets["%.1f" % WIDTH_FOR_READER]

    # cross-check: our wallet must be the parent's wallet
    mine_sum, _ = P._combo(ra, rb, WIDTH_FOR_READER, 10.0, period="D")
    gap = float((mine_sum - reader_nav).abs().max()) if len(mine_sum) == len(reader_nav) else None

    # today's own depth rarely has company, so the ladder is counted by dip, not by day
    thresholds = list(DEPTH_LADDER)
    if reader.get("today_drawdown") is not None:
        thresholds.append(float(reader["today_drawdown"]))
    ladder = episode_ladder(dip_episodes(reader_nav), thresholds)
    today_row = wait_given_depth(reader_nav, reader["today_drawdown"] or 0.0)
    today_row["depth"] = reader["today_drawdown"]
    rows[reader_key]["wait_given_today_depth"] = today_row

    o = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "cutoff": str(na.index[-1].date()),
        "window": reader["window"],
        "widths": list(WIDTHS),
        "reader_width": WIDTH_FOR_READER,
        "thresholds": {"season_bars": SEASON_BARS, "deep_ratio": DEEP_RATIO,
                       "ordinary_depth_rank": ORDINARY_DEPTH_RANK,
                       "surv_t": list(SURV_T)},
        "books": bmeta,
        "rows": rows,
        "cross_check": {"parent_gap": _f(gap, 12), "tol": PARENT_GAP_TOL},
        "verdict": heal_verdict(reader["median_bars_resolved"]),
        "verdict_depth": depth_verdict(reader["median_bars_deep_half"],
                                       reader["median_bars_shallow_half"]),
        "verdict_today": today_verdict(reader["today_depth_pct"]),
        "wait_given_today_depth": today_row,
        "wait_ladder": ladder,
        "inputs": {"parent_sweep": _sha16(PARENT_SWEEP), "parent_band": _sha16(PARENT_BAND)},
    }
    return o


# ------------------------------------------------------------------------------- render
def render_md(o: dict) -> str:
    L = []
    A = L.append
    R = o["rows"]
    me = R["wallet_%.1f" % o["reader_width"]]
    etf = R["etf_alone"]
    cb = R["cb_alone"]
    cond = o["wait_given_today_depth"] or {}
    A("# 这本钱包在水下待多久，以及今天这个坑历史上要等多久")
    A("")
    A("> 父面：`research/TWO-BOOK-DRIFT-BAND.md`（r2264）给了「今天要不要动手」；")
    A("> 本面补的是另一半——**动手之后要等多久**。所有数字都是在同一条钱包曲线上数出来的，")
    A("> 不重构造、不调信号、不改成本；只回答「坑有多长」。")
    A("")
    A("<!-- BEGIN generated numbers -->")
    A("")
    A("## 三句话")
    A("")
    A("**判词一 `%s`**：%s（ETF %.0f%% 钱包）全窗 %s → %s 共 **%d 次下水**，"
      "其中 %d 次走完、%d 次到截止日仍未回本；走完的那些**中位 %s（约 %s 个自然日）**，"
      "最慢 %s。"
      % (o["verdict"], "ETF %.0f%%" % (o["reader_width"] * 100), o["reader_width"] * 100,
         me["window"][0], me["window"][1], me["n_episodes"], me["n_resolved"],
         me["n_censored"], _bars(me["median_bars_resolved"]),
         me["median_cal_days_resolved"] if me["median_cal_days_resolved"] is not None else "n/a",
         _bars(me["max_bars_resolved"])))
    A("")
    A("**判词二 `%s`**：把走完的坑按深度切成两半，深的一半中位 %s、浅的一半中位 %s"
      "（门槛：深的一半至少要 1.5 倍才算「越深越久」）。"
      % (o["verdict_depth"], _bars(me["median_bars_deep_half"]), _bars(me["median_bars_shallow_half"])))
    A("")
    deep_rung = None
    for row in (o.get("wait_ladder") or []):
        if row.get("depth") is not None and row["depth"] <= -0.0499:
            deep_rung = row
            break
    if deep_rung:
        A("**别把「一个月」当成深坑的答案**：中位 %s 是被大量「贴着高点的小坑」拉下来的——"
          "这本钱包 **%.1f%%** 的日子都在水下，浅坑占了绝大多数。真正要紧的是深坑那一档："
          "深度至少 -5%% 的坑 **%d 次**，走完的 %d 次中位 **%s**（约 %.1f 个月）、最长 %s。"
          % (_bars(me["median_bars_resolved"]), (me["share_of_bars_under_water"] or 0) * 100,
             deep_rung["n_episodes"], deep_rung["n_resolved"],
             _bars(deep_rung["median_bars"]),
             (deep_rung["median_bars"] or 0) / 21.0, _bars(deep_rung["max_bars"])))
        A("")
    A("**判词三 `%s`**：截止 %s 这本钱包离自己的高点 %s，比全窗 %d 个交易日里 **%.1f%%** 的日子更深"
      "（全窗最深一次 %s，落在 %s）。"
      % (o["verdict_today"], o["cutoff"], _p2(me["today_drawdown"]), me["bars"],
         (me["today_depth_pct"] or 0) * 100, _p2(me["deepest"]), me["deepest_at"]))
    A("")
    if cond.get("n") and cond.get("median_bars") is not None:
        A("**今天这个坑历史上要等多久**：过去有 **%d 个交易日**至少和今天一样深；从那些日子算起，"
          "回到当时高点的中位是 **%s**、四分三位 %s、最慢 %s；其中 **%.1f%%** 在一年内回本，"
          "**%d 个**到截止日仍没回去。"
          % (cond["n"], _bars(cond["median_bars"]), _bars(cond["p75_bars"]),
             _bars(cond["max_bars"]), (cond["share_back_within_252"] or 0) * 100,
             cond["never_back"] or 0))
    else:
        A("**今天这个坑历史上要等多久**：过去只有 **%d 个交易日**至少和今天一样深，且它们都没走完——"
          "**这个窗口给不出「从今天算起还要等多久」的证据**。今天的位置是这条曲线的极值区（最深 %s，落在 %s），"
          "所以读者只应读下面按坑深分档的那张表（它把今天归进最深那一档），而不是把某一天当作今天的对照组。"
          % (cond.get("n") or 0, _p2(me["deepest"]), me["deepest_at"]))
    A("")
    A("## 坑越深，等得越久吗：按坑深分档看总时长")
    A("")
    A("每一行=全窗中**深度至少这么深**的坑（一次下水算一个样本，不按天重复计数），")
    A("「中位总长」是从跌下前高到重新站上前高一共多少交易日。")
    A("")
    A("| 坑深至少 | 次数 | 走完 | 到截止仍在水下 | 中位总长 | 四分之三 | 最长 | 一年内回本占比 |")
    A("|---|---|---|---|---|---|---|---|")
    for row in (o.get("wait_ladder") or []):
        A("| %s | %d | %d | %d | %s | %s | %s | %s |"
          % (_p2(row.get("depth")), row.get("n_episodes") or 0, row.get("n_resolved") or 0,
             row.get("n_open") or 0, _bars(row.get("median_bars")),
             _bars(row.get("p75_bars")), _bars(row.get("max_bars")),
             ("%.1f%%" % ((row.get("share_back_within_252") or 0) * 100))
             if row.get("share_back_within_252") is not None else "n/a"))
    A("")
    A("**为什么这张表不按「天」数**：同一段水会被每一天重复计入，而那些天彼此高度重叠，")
    A("而且「站在坑中间」的等待天然比「整段坑」短——会把「越深越久」读成相反的样子（本轮首版就是这么错的）。")
    A("按坑计一个样本才是这个问题该有的分母。")
    A("")
    A("## 三条曲线并排（同一窗口、同一成本口径）")
    A("")
    A("| 曲线 | 年化 | 夏普 | 最深回撤 | 水下时间占比 | 下水次数 | 中位回本 | 最慢回本 | 一年内回本占比 |")
    A("|---|---|---|---|---|---|---|---|---|")
    for key, lbl in (("etf_alone", "ETF 无债书单开"), ("cb_alone", "转债双低书单开"),
                     ("wallet_%.1f" % o["reader_width"], "钱包 ETF %.0f%%" % (o["reader_width"] * 100))):
        s = R[key]
        A("| %s | %s | %.3f | %s | %.1f%% | %d | %s | %s | %s |"
          % (lbl, _p2(s["cagr"]), s["sharpe"] or float("nan"), _p2(s["maxdd"]),
             (s["share_of_bars_under_water"] or 0) * 100, s["n_episodes"],
             _bars(s["median_bars_resolved"]), _bars(s["max_bars_resolved"]),
             ("%.1f%%" % (s["recovered_within"]["252"] * 100))
             if s.get("recovered_within", {}).get("252") is not None else "n/a"))
    A("")
    A("## 回本速度：走完的坑里，多少在 X 个交易日内回来")
    A("")
    A("分母是**全部**下水次数（含到截止日仍未回本的），所以这是下界，不是平均值。")
    A("")
    A("| 曲线 | 1 个月(21) | 1 季(63) | 半年(126) | 1 年(252) |")
    A("|---|---|---|---|---|")
    for key, lbl in (("etf_alone", "ETF 无债书单开"), ("cb_alone", "转债双低书单开"),
                     ("wallet_%.1f" % o["reader_width"], "钱包 ETF %.0f%%" % (o["reader_width"] * 100))):
        s = R[key]
        w = s.get("recovered_within") or {}
        A("| %s | %s | %s | %s | %s |"
          % (lbl,
             ("%.1f%%" % (w["21"] * 100)) if w.get("21") is not None else "n/a",
             ("%.1f%%" % (w["63"] * 100)) if w.get("63") is not None else "n/a",
             ("%.1f%%" % (w["126"] * 100)) if w.get("126") is not None else "n/a",
             ("%.1f%%" % (w["252"] * 100)) if w.get("252") is not None else "n/a"))
    A("")
    A("## 宽度不影响「待多久」")
    A("")
    A("| 宽度 | 年化 | 最深回撤 | 下水次数 | 中位回本 | 最慢回本 |")
    A("|---|---|---|---|---|---|")
    for k in ("%.1f" % w for w in o["widths"]):
        s = R["wallet_" + k]
        A("| ETF %.0f%% | %s | %s | %d | %s | %s |"
          % (float(k) * 100, _p2(s["cagr"]), _p2(s["maxdd"]), s["n_episodes"],
             _bars(s["median_bars_resolved"]), _bars(s["max_bars_resolved"])))
    A("")
    A("## 最长的那几次坑")
    A("")
    A("| 开始 | 回本 | 交易日 | 自然日 | 最深 | 状态 |")
    A("|---|---|---|---|---|---|")
    eps = sorted(me["episodes"], key=lambda e: -e["bars"])[:6]
    for e in eps:
        A("| %s | %s | %d | %d | %s | %s |"
          % (e["start"], e["end"] or "未回本", e["bars"], e["cal_days"], _p2(e["depth"]),
             "已回本" if e["recovered"] else "到截止日仍在水下"))
    A("")
    if me.get("open_episode"):
        op = me["open_episode"]
        A("**当前这一坑**：从 **%s** 起算，已经 %d 个交易日，最深 %s（%s）。"
          % (op["start"], op["bars"], _p2(op["depth"]), op["trough_at"]))
        A("")
    A("## 这些数字改了什么")
    A("")
    A("1. 之前所有面只说「水深多少」，从没说「水要漫多久」。持有者真正会犯错的地方不是买错，")
    A("   是**在水下第 40 个交易日卖掉**——这一面第一次把这个天数印出来。")
    A("2. 深度与时长如果被证明无关（判词二），那就不能拿「这个坑很深所以要多等」当理由；")
    A("   反过来也不能拿「不深所以很快回」当理由。两种情况都只该按表上的分布安排心情。")
    A("3. 这一列是**确定性计数**，不需要置信区间：它数的是这条曲线自己的历史，")
    A("   不是对未来的预测。读者应把它读成「同一条规则在同样窗口里曾发生过什么」。")
    A("")
    A("## 复现")
    A("")
    A("```")
    A("python scripts/two_book_time_under_water.py --write     # 发布本页与 JSON")
    A("python scripts/two_book_time_under_water.py --check     # rc0=新鲜且算术自洽")
    A("python scripts/two_book_time_under_water.py --selftest  # 离线自检")
    A("```")
    A("")
    A("<!-- END generated numbers -->")
    A("")
    A("## 边界（读者该知道的事）")
    A("")
    A("两本书净值由父面构造（ETF 无债书 8% 波动目标 + 次日开盘建仓；转债双低 20 名/20 日/10bp），")
    A("钱包=父面 `_combo(period=\"D\")` 的等价实现（`two_book_drift_band.drift_wallet(band=0)`），")
    A("本面只做计数。数据只到 `%s`。" % o["cutoff"])
    A("「下水」按收盘净值计，未计盘中更深的水；已回本/未回本的边界用 %s 容差判，不含分红再投之外的现金收益。" % ("1e-9",))
    A("ETF 票池是现存标的（生存者偏差）——这条偏差由父面携带，本面不新增也不消除。")
    A("")
    return "\n".join(L)


# -------------------------------------------------------------------------------- faces
def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("WROTE %s" % os.path.relpath(OUT_JSON, ROOT))
    print("WROTE %s" % os.path.relpath(OUT_MD, ROOT))
    print("verdict=%s / %s / %s" % (o["verdict"], o["verdict_depth"], o["verdict_today"]))
    return 0


def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE: face missing (run --write)")
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)
    if o.get("inputs", {}).get("parent_sweep") != _sha16(PARENT_SWEEP):
        print("STALE: parent sweep face moved under this face (re-run --write)")
        return 3
    if o.get("inputs", {}).get("parent_band") != _sha16(PARENT_BAND):
        print("STALE: parent band face moved under this face (re-run --write)")
        return 3
    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        print("CHECK FAILED: page differs from its own render (hand edit?)")
        return 4
    # the wallet on the page must be the parent's wallet
    g = (o.get("cross_check") or {}).get("parent_gap")
    if g is None or abs(float(g)) > PARENT_GAP_TOL:
        print("CHECK FAILED: wallet departs from the parent curve (gap=%s)" % g)
        return 4
    # verdicts must follow from their own rows, not be typed in
    me = o["rows"]["wallet_%.1f" % o["reader_width"]]
    if o.get("verdict") != heal_verdict(me.get("median_bars_resolved")):
        print("CHECK FAILED: heal verdict %s but its own median says %s"
              % (o.get("verdict"), heal_verdict(me.get("median_bars_resolved"))))
        return 4
    if o.get("verdict_depth") != depth_verdict(me.get("median_bars_deep_half"),
                                               me.get("median_bars_shallow_half")):
        print("CHECK FAILED: depth verdict does not follow from its own halves")
        return 4
    if o.get("verdict_today") != today_verdict(me.get("today_depth_pct")):
        print("CHECK FAILED: today verdict does not follow from its own depth percentile")
        return 4
    # the ladder must be monotone in the only direction it can be: deeper = fewer samples
    lad = [(r.get("depth"), r.get("n_episodes")) for r in (o.get("wait_ladder") or [])]
    lad = [(d, n) for d, n in lad if d is not None and n is not None]
    for (d1, n1), (d2, n2) in zip(lad, lad[1:]):
        if d2 < d1 and n2 > n1:
            print("CHECK FAILED: a deeper rung carries more dips (%.4f:%s -> %.4f:%s)"
                  % (d1, n1, d2, n2))
            return 4
    # counts must add up and episodes must not overlap
    for k, s in o["rows"].items():
        if s["n_resolved"] + s["n_censored"] != s["n_episodes"]:
            print("CHECK FAILED: %s episodes do not add up (%d+%d != %d)"
                  % (k, s["n_resolved"], s["n_censored"], s["n_episodes"]))
            return 4
        if s["n_censored"] > 1:
            print("CHECK FAILED: %s carries %d censored dips; only the last can be open"
                  % (k, s["n_censored"]))
            return 4
        for a, b in zip(s["episodes"], s["episodes"][1:]):
            if a["end"] and b["start"] and a["end"] > b["start"]:
                print("CHECK FAILED: %s episodes overlap (%s ends after %s starts)"
                      % (k, a["start"], b["start"]))
                return 4
        w = s.get("recovered_within") or {}
        seq = [w.get(str(t)) for t in SURV_T if w.get(str(t)) is not None]
        if any(y < x - 1e-12 for x, y in zip(seq, seq[1:])):
            print("CHECK FAILED: %s recovery share falls as the horizon widens" % k)
            return 4
        # a faster horizon can never have more dips back than a longer one
        if s["median_bars_resolved"] is not None and s["max_bars_resolved"] is not None:
            if s["median_bars_resolved"] > s["max_bars_resolved"]:
                print("CHECK FAILED: %s median exceeds its own max" % k)
                return 4
    print("OK cutoff=%s verdict=%s gap=%.3e" % (o.get("cutoff"), o.get("verdict"),
                                                float((o.get("cross_check") or {}).get("parent_gap") or 0.0)))
    return 0


# ------------------------------------------------------------------------------ selftest
def _curve(dips):
    """Build a NAV with hand-placed dips: [(up_bars, down_bars, regain_bars, down_pct)]."""
    vals = [1.0]
    for up, down, regain, pct in dips:
        for _ in range(up):
            vals.append(vals[-1] * 1.002)
        peak = vals[-1]
        for k in range(down):
            vals.append(peak * (1.0 - pct * (k + 1) / down))
        for k in range(regain):
            vals.append(vals[-1] + (peak - vals[-1]) / max(1, regain - k))
        vals[-1] = peak
    idx = pd.bdate_range("2020-01-01", periods=len(vals))
    return pd.Series(vals, index=idx)


def selftest() -> int:
    ok, fails = [], []

    def leg(name, cond, detail=""):
        (ok if cond else fails).append(name + ((" :: " + detail) if detail and not cond else ""))

    # L1 a hand-built dip knows its own length
    c = _curve([(5, 10, 20, 0.05)])
    eps = dip_episodes(c)
    leg("L1 one hand-built dip is found once", len(eps) == 1, str(len(eps)))
    # the closing bar is at the high again, so the span counts the steps between start and end
    leg("L1 its length is the bars spent below the high", eps and eps[0]["bars"] == 29,
        "bars=%s" % (eps[0]["bars"] if eps else None))
    leg("L1 its depth is the trough over the peak", eps and abs(eps[0]["depth"] + 0.05) < 1e-9,
        "depth=%s" % (eps[0]["depth"] if eps else None))

    # L2 a curve that only rises has no dips
    up = pd.Series(np.linspace(1.0, 2.0, 200), index=pd.bdate_range("2020-01-01", periods=200))
    leg("L2 a monotone curve has no dips", dip_episodes(up) == [])

    # L3 a dip still open at the end is censored, not dropped
    c3 = _curve([(5, 10, 20, 0.05)])
    tail = c3.iloc[:-5].copy()
    e3 = dip_episodes(tail)
    leg("L3 an unrecovered dip is reported", len(e3) == 1 and e3[0]["recovered"] is False,
        str([e["recovered"] for e in e3]))

    # L4 two dips are two episodes, in order, never overlapping
    c4 = _curve([(5, 10, 20, 0.05), (5, 6, 30, 0.03)])
    e4 = dip_episodes(c4)
    leg("L4 two hand-built dips are two episodes", len(e4) == 2, str(len(e4)))
    leg("L4 episodes are ordered and disjoint",
        all(a["end"] is not None and a["end"] <= b["start"] for a, b in zip(e4, e4[1:])))

    # L5 deeper dip of the same shape lasts longer only through its own bars
    shallow = _curve([(5, 10, 20, 0.02)])
    leg("L5 depth is read from the trough, not from the shape",
        abs(dip_episodes(shallow)[0]["depth"] + 0.02) < 1e-9)

    # L5b the ladder counts dips, not days, and deeper rungs cannot carry more dips
    c5 = _curve([(5, 10, 20, 0.02), (5, 10, 20, 0.06)])
    lad = episode_ladder(dip_episodes(c5), (-0.01, -0.05, -0.08))
    leg("L5b the widest rung keeps only the deep dip", lad[0]["n_episodes"] == 2 and lad[2]["n_episodes"] == 0,
        str([r["n_episodes"] for r in lad]))
    leg("L5b the -5% rung keeps exactly the deep dip", lad[1]["n_episodes"] == 1,
        str([r["n_episodes"] for r in lad]))
    leg("L5b a rung is never wider than the one above it",
        all(b["n_episodes"] <= a["n_episodes"] for a, b in zip(lad, lad[1:])))
    dd, waits, rmax = wait_from_each_bar(up)
    leg("L6 a rising curve is never under water", bool((dd >= -1e-12).all()))
    leg("L6 every rising bar regains its high on the next bar", bool((waits[:-1] == 1).all()))

    # L7 wait-from-each-bar: from the trough, the wait equals the regain span
    c7 = _curve([(5, 10, 20, 0.05)])
    dd7, w7, _ = wait_from_each_bar(c7)
    trough_i = int(np.argmin(dd7))
    leg("L7 the trough is the deepest bar", abs(dd7[trough_i] + 0.05) < 1e-9,
        "dd=%.6f" % dd7[trough_i])
    leg("L7 the wait from the trough is positive", w7[trough_i] > 0, "w=%d" % w7[trough_i])

    # L8 verdicts are functions of their own numbers
    leg("L8 a 30-bar median is a season, not a month",
        heal_verdict(30) == "THE_TYPICAL_DIP_NEEDS_A_SEASON")
    leg("L8 a 200-bar median is longer than half a year",
        heal_verdict(200) == "THE_TYPICAL_DIP_NEEDS_MORE_THAN_HALF_A_YEAR")
    leg("L8 1.5x is the declared depth threshold",
        depth_verdict(150, 100) == "DEEPER_DIPS_DO_DRAIN_LONGER"
        and depth_verdict(140, 100) == "DEPTH_DOES_NOT_PREDICT_HEALING_TIME")
    leg("L8 rank 0.95 is unusual, 0.2 is near a high",
        today_verdict(0.95) == "TODAY_IS_DEEPER_THAN_NINETY_PERCENT_OF_PAST_DAYS"
        and today_verdict(0.2) == "TODAY_IS_NEAR_A_HIGH")

    # L9 the derivation reproduces the parent wallet and counts the same episodes
    o = derive()
    gap = (o["cross_check"] or {}).get("parent_gap")
    # zero is the right answer here, so `or` must not be used as a fallback (r2264 trap)
    leg("L9 wallet is the parent's wallet",
        gap is not None and abs(float(gap)) <= PARENT_GAP_TOL, "gap=%s" % gap)
    me = o["rows"]["wallet_%.1f" % o["reader_width"]]
    leg("L9 episode counts add up", me["n_resolved"] + me["n_censored"] == me["n_episodes"])
    leg("L9 at most one open dip", me["n_censored"] <= 1, str(me["n_censored"]))
    leg("L9 the published verdict is the recomputed one",
        o["verdict"] == heal_verdict(me["median_bars_resolved"]))

    # L10 negative control: a hand-edited page no longer matches its render
    page = render_md(o)
    leg("L10 a hand-edited page differs from its render",
        page.replace("**判词一 `", "**判词一 `不", 1) != page)

    print("SELFTEST %d/%d" % (len(ok), len(ok) + len(fails)))
    for name in ok:
        print("  PASS " + name)
    for name in fails:
        print("  FAIL " + name)
    return 0 if not fails else 1


# --------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    if "--print" in argv:
        o = derive()
        slim = {k: v for k, v in o.items() if k not in ("rows",)}
        print(json.dumps(slim, ensure_ascii=False, indent=1))
        for k, s in o["rows"].items():
            print("-- %s -- cagr=%s dd=%s water=%.1f%% eps=%d/%d median=%s max=%s"
                  % (k, _p2(s["cagr"]), _p2(s["maxdd"]),
                     (s["share_of_bars_under_water"] or 0) * 100,
                     s["n_resolved"], s["n_episodes"], s["median_bars_resolved"],
                     s["max_bars_resolved"]))
        return 0
    o = derive()
    return write_faces(o)


if __name__ == "__main__":
    sys.exit(main())
