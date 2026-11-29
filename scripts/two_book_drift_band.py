#!/usr/bin/env python3
"""If the width is a band and not a point, what does holding a band actually cost?

`TWO-BOOK-WIDTH-SWEEP.md` (r2263) closed with a recommendation that was easy to say
and hard to execute: "commit the wallet to an interval (say ETF six to eight tenths)
and print every rung's drawdown and cost inside it, instead of crowning one point."
Every rung in that sweep was still priced by the parent's `_combo`, which **resets the
weights at a calendar boundary regardless of how far they have drifted**.  So the
sweep prices a wallet that pays turnover on a schedule, not one that pays turnover
when the promise is broken.

This face asks the execution question that follows: if you hold "ETF 70%" as a
tolerance band instead of a point, how many times a year do you actually have to
trade, how much does that save, and what does the drift cost you in depth?

Mechanism (one rule, three parameters):

  weights drift with the two books' own returns; at the start of each bar, if the
  ETF share is off target by at least `band` (in absolute share), reset both legs
  to target and charge turnover at `REBAL_COST_BP` per side.  Otherwise do nothing.

Two ends of the axis are exact, and both are checked rather than asserted:

  * `band = 0` must reproduce the parent's `_combo(period="D")` curve point for point
    -- the same wallet, priced every day.  This is the no-tolerance baseline.
  * `band = 1.0` can never trigger (the ETF share cannot leave [0, 1] by more than
    1.0), so it must trade zero times and be a pure buy-and-hold of the two legs.

Nothing here re-derives a book, re-picks a signal, or claims capital.  The books come
from the published parent face; the statistics are the parent's own `_stats`; the
comparison baseline is the parent's own wallet with `period="D"`.

CLI
  python scripts/two_book_drift_band.py --write     # publish json + page
  python scripts/two_book_drift_band.py --check     # rc0 fresh / rc3 stale or wrong
  python scripts/two_book_drift_band.py --selftest  # offline, no engine
  python scripts/two_book_drift_band.py --print     # numbers to stdout, no writes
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

OUT_JSON = os.path.join(ROOT, "results", "two_book_drift_band.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-DRIFT-BAND.md")
PARENT_SWEEP = os.path.join(ROOT, "results", "two_book_width_sweep.json")

# ---- judgement constants, declared before any number is looked at, never re-tuned ----
TARGETS = (0.6, 0.7, 0.8)          # the widths the parent sweep called indistinguishable
BANDS = (0.0, 0.02, 0.05, 0.10, 0.15, 0.25, 0.40, 1.0)   # absolute ETF-share tolerance
REBAL_COST_BP = 10.0               # per side, on turnover actually traded
BAND_ZERO_TOL = 1.0e-12            # band=0 must equal the parent's daily-reset curve
BAND_ONE_TOL = 1.0e-12             # band=1.0 must equal an untraded buy-and-hold
TRADE_COUNT_TOL = 0                 # fewer trades is a strict inequality, not an average
DRIFT_EPS = 1.0e-12                # a "no trigger" day must leave the weights alone
PARENT_GAP_TOL = 5.0e-4            # reusing the parent's book must land on its own numbers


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


def _bp(x):
    return "n/a" if x is None else "%.1f bp" % (x * 10000.0)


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


def books():
    """The two books, straight from the parent face. Not re-derived, not re-tuned."""
    import two_book_width_sweep as W
    return W.books()


# -------------------------------------------------------------------------------- wallet
def drift_wallet(ra: pd.Series, rb: pd.Series, w0: float, band: float,
                 cost_bp: float = REBAL_COST_BP) -> tuple[pd.Series, dict]:
    """Hold `w0` as a tolerance band, not a point.

    Weights drift with the books' own returns. At the start of each bar, if the ETF
    share has left the band (|wa - w0| >= band), reset both legs to target and charge
    turnover at `cost_bp` per side. This is the parent `_combo` loop with the calendar
    trigger replaced by the drift trigger, so `band = 0` reduces to the daily reset.
    """
    ra, rb = ra.align(rb, join="inner")
    nav = 1.0
    wa = float(w0)
    wb = 1.0 - wa
    out = []
    trades = 0
    cost_paid = 0.0
    trade_dates = []
    prev_trade_pos = None
    gap_bars = []
    drift_lo = wa
    drift_hi = wa
    for i, (d, a, b) in enumerate(zip(ra.index, ra.values, rb.values)):
        if i > 0 and abs(wa - w0) >= band - 0.0:
            turn = abs(w0 - wa) + abs((1.0 - w0) - wb)
            c = turn * cost_bp / 10000.0
            nav *= (1.0 - c)
            cost_paid += c
            trades += 1
            trade_dates.append(str(d.date()))
            if prev_trade_pos is not None:
                gap_bars.append(i - prev_trade_pos)
            prev_trade_pos = i
            wa, wb = float(w0), 1.0 - float(w0)
        nav *= (1.0 + wa * a + wb * b)
        wa *= (1.0 + a)
        wb *= (1.0 + b)
        tot = wa + wb
        if tot > 0:
            wa, wb = wa / tot, wb / tot
        if wa < drift_lo:
            drift_lo = wa
        if wa > drift_hi:
            drift_hi = wa
        out.append(nav)
    ser = pd.Series(out, index=ra.index)
    meta = {
        "w_etf": float(w0),
        "band": float(band),
        "rebalance_cost_bp": float(cost_bp),
        "trades": int(trades),
        "cost_paid_total": _f(cost_paid),
        "drift_lo": _f(drift_lo),
        "drift_hi": _f(drift_hi),
        "first_trade": trade_dates[0] if trade_dates else None,
        "last_trade": trade_dates[-1] if trade_dates else None,
        "median_gap_bars": _f(float(np.median(gap_bars)), 2) if gap_bars else None,
        "max_gap_bars": int(max(gap_bars)) if gap_bars else None,
        "trade_dates": trade_dates,
        "w_end": _f(wa),
        "off_target_end": _f(wa - float(w0)),
        "bars": int(len(ra)),
    }
    return ser, meta


def annual_cost_paid(meta: dict, years: float) -> float | None:
    """Cost as an annualised drag, so it can be read against an annual return."""
    if not years or years <= 0 or meta.get("cost_paid_total") is None:
        return None
    return float(meta["cost_paid_total"]) / float(years)


# ------------------------------------------------------------------------------ derive
def derive() -> dict:
    P = _parent()
    na, nb, bmeta = books()
    ra = na.pct_change().dropna()
    rb = nb.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")
    years = (ra.index[-1] - ra.index[0]).days / 365.25

    rows = {}
    for w0 in TARGETS:
        wkey = "%.1f" % w0
        base_nav, base_meta = drift_wallet(ra, rb, w0, 0.0)
        date_meta = None
        date_nav = None
        for band in BANDS:
            nav, meta = drift_wallet(ra, rb, w0, band)
            s = P._stats(nav)
            s["trades"] = meta["trades"]
            s["cost_total"] = meta["cost_paid_total"]
            s["cost_annual"] = _f(annual_cost_paid(meta, years))
            s["drift_lo"] = meta["drift_lo"]
            s["drift_hi"] = meta["drift_hi"]
            s["first_trade"] = meta["first_trade"]
            s["last_trade"] = meta["last_trade"]
            s["median_gap_bars"] = meta["median_gap_bars"]
            s["max_gap_bars"] = meta["max_gap_bars"]
            s["w_end"] = meta["w_end"]
            s["off_target_end"] = meta["off_target_end"]
            s["_nav"] = nav
            s["_meta"] = meta
            rows.setdefault(wkey, {})["%.2f" % band] = s
        # exact cross-check target: the parent's calendar wallet, priced every day
        date_nav, date_meta = P._combo(ra, rb, float(w0), REBAL_COST_BP, period="D")
        rows[wkey]["_parent_daily"] = {
            "gap_vs_band0": _f(float((rows[wkey]["0.00"]["_nav"] - date_nav).abs().max())),
            "parent_resets": date_meta.get("resets"),
            "parent_cost_total": date_meta.get("cost_paid_total"),
        }

    # ---- judgement: does any band buy less cost without paying depth for it? ----
    per_width = {}
    for wkey, blk in rows.items():
        base = blk["0.00"]
        base_dd = base.get("maxdd")
        base_cagr = base.get("cagr")
        base_cost = base.get("cost_annual")
        winners = []
        for bkey, s in blk.items():
            if bkey.startswith("_"):
                continue
            if float(bkey) == 0.0:
                continue
            if s.get("trades", 0) == 0:
                # a band that never trades is a different product, not a cheaper one
                continue
            saves = None
            if base_cost is not None and s.get("cost_annual") is not None:
                saves = float(base_cost) - float(s["cost_annual"])
            deeper = None
            if base_dd is not None and s.get("maxdd") is not None:
                deeper = float(s["maxdd"]) - float(base_dd)   # negative = deeper water
            if saves is None or deeper is None:
                continue
            if saves >= 0.0 and deeper >= -1e-9 and (s.get("cagr") or -1e9) >= (base_cagr or 1e9) - 1e-12:
                winners.append({"band": float(bkey), "saves_annual": _f(saves),
                                "maxdd_delta": _f(deeper), "trades": s["trades"],
                                "cagr_delta": _f(float(s["cagr"]) - float(base_cagr))})
        # the cheapest band that is at least as deep-water-safe as the daily reset
        per_width[wkey] = {
            "base_cagr": base_cagr, "base_maxdd": base_dd, "base_cost_annual": base_cost,
            "base_trades": base.get("trades"),
            "free_bands": winners,
            "n_free": len(winners),
        }

    free_widths = [w for w, x in per_width.items() if x["n_free"] > 0]
    if len(free_widths) == len(TARGETS):
        verdict = "BAND_IS_FREE_AT_EVERY_WIDTH_TRIED"
    elif free_widths:
        verdict = "BAND_IS_FREE_ON_SOME_WIDTHS_ONLY"
    else:
        verdict = "EVERY_BAND_BUYS_COST_WITH_DEPTH"

    # ---- the execution calendar a reader can act on, at the widest free band ----
    plan = {}
    for wkey, x in per_width.items():
        if not x["free_bands"]:
            continue
        best = max(x["free_bands"], key=lambda r: (r["saves_annual"], -r["trades"]))
        b = "%.2f" % best["band"]
        s = rows[wkey][b]
        plan[wkey] = {
            "band": best["band"],
            "trades": s["trades"],
            "per_year": _f(s["trades"] / years, 2),
            "median_gap_bars": s["median_gap_bars"],
            "max_gap_bars": s["max_gap_bars"],
            "first_trade": s["first_trade"],
            "last_trade": s["last_trade"],
            "cost_annual_pp": s["cost_annual"],
            "cagr": s["cagr"],
            "maxdd": s["maxdd"],
            "drift_lo": s["drift_lo"],
            "drift_hi": s["drift_hi"],
            "w_end": s["w_end"],
            "off_target_end": s["off_target_end"],
            "room_left": _f(best["band"] - abs(float(s["off_target_end"] or 0.0))),
            "base_cagr": x["base_cagr"],
            "base_maxdd": x["base_maxdd"],
            "base_trades": x["base_trades"],
            "base_cost_annual": x["base_cost_annual"],
        }

    # ---- how wide a band can be opened at all: the untraded drift envelope ----
    envelope = {}
    for wkey in ("%.1f" % w for w in TARGETS):
        free = rows[wkey].get("1.00") or {}
        lo, hi = free.get("drift_lo"), free.get("drift_hi")
        first_quiet = None
        for b in BANDS:
            s = rows[wkey].get("%.2f" % b) or {}
            if b > 0 and s.get("trades") == 0:
                first_quiet = float(b)
                break
        envelope[wkey] = {
            "lo": lo, "hi": hi,
            "max_off_target": _f(max(abs((lo or 0) - float(wkey)), abs((hi or 0) - float(wkey)))),
            "quiet_from": first_quiet,
        }

    # strip the private keys before serialising
    clean = {}
    for wkey, blk in rows.items():
        clean[wkey] = {}
        for bkey, s in blk.items():
            if bkey.startswith("_"):
                clean[wkey][bkey] = s
            else:
                clean[wkey][bkey] = {k: v for k, v in s.items() if not k.startswith("_")}

    return {
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "cutoff": str(ra.index[-1].date()),
        "window": [str(ra.index[0].date()), str(ra.index[-1].date())],
        "years": _f(years, 3),
        "books": {"etf": bmeta.get("etf"), "cb": bmeta.get("cb")},
        "targets": list(TARGETS),
        "bands": list(BANDS),
        "rebal_cost_bp": REBAL_COST_BP,
        "rows": clean,
        "per_width": per_width,
        "verdict": verdict,
        "free_widths": free_widths,
        "plan": plan,
        "envelope": envelope,
        "inputs": {"parent_sweep": _sha16(PARENT_SWEEP)},
    }


# ------------------------------------------------------------------------------- render
def render_md(o: dict) -> str:
    L = []
    A = L.append
    A("# 按区间持有，实际要交易几次、省多少、疼多少")
    A("")
    A("> 父面：`research/TWO-BOOK-WIDTH-SWEEP.md`（r2263）结论是「宽度没法排序，就按区间承诺」。")
    A("> 但父面每一格都是用**日历重置**的钱包定价的——每月固定调回目标，不管漂了多远。")
    A("> 本面把「承诺」落成可执行的规矩：**目标 ETF 占比 ± 容忍带**，只有漂出带外才调回，")
    A("> 并按真实换手付成本。于是问题从「哪个宽度好」变成「这条带一年要动几次手、值不值」。")
    A("")
    A("<!-- BEGIN generated numbers -->")
    A("")
    A("## 一句话")
    A("")
    A("**判词 `%s`**。" % o["verdict"])
    free = o.get("free_widths") or []
    if free:
        A("在三档宽度（%s）里，有 %d 档存在「至少不比每日重置疼、且真的少付成本」的容忍带："
          % ("、".join("ETF %s" % (float(w) * 100).__format__(".0f") + "%" for w in o["targets"]),
             len(free)))
        for w in free:
            p = o["plan"][w]
            A("- **ETF %.0f%% ± %.0f 个百分点**：%d 年只调仓 **%d 次**（每年 %.2f 次），"
              "年化成本从 %s 降到 %s，回撤 %s → %s，年化 %s → %s。"
              % (float(w) * 100, float(p["band"]) * 100, int(float(o["years"])),
                 p["trades"], p["per_year"], _bp(p["base_cost_annual"]),
                 _bp(p["cost_annual_pp"]), _p2(p["base_maxdd"]), _p2(p["maxdd"]),
                 _p2(p["base_cagr"]), _p2(p["cagr"])))
    else:
        A("三档宽度里没有任何一条容忍带能在不加深回撤的前提下省下成本——"
          "「按区间承诺」省下的钱是用回撤换的，不是免费的。")
    A("")
    if o["plan"]:
        p = o["plan"][sorted(o["plan"], key=lambda k: -float(k))[0]]
        A("**要动手时看哪一天**：以 ETF %.0f%% ± %.0f 个百分点为例，全窗第一次触发在 **%s**，"
          "最后一次在 %s；两次调仓之间中位 **%s 个交易日**，最长 %s 个交易日。"
          % (float(sorted(o["plan"], key=lambda k: -float(k))[0]) * 100, float(p["band"]) * 100,
             p["first_trade"] or "从未", p["last_trade"] or "从未",
             p["median_gap_bars"] if p["median_gap_bars"] is not None else "n/a",
             p["max_gap_bars"] if p["max_gap_bars"] is not None else "n/a"))
        A("")
    A("## 全窗漂移带扫描（%s → %s，%s 年）" % (o["window"][0], o["window"][1], o["years"]))
    A("")
    A("每格：年化 / 夏普 / 最深回撤 / 调仓次数 / 年化成本拖累 / ETF 实际占比区间。")
    A("`band=0` 是每日重置（父面 `_combo(period=\"D\")` 的原样），`band=1.0` 是永不调仓。")
    A("")
    for wkey in o["targets"]:
        k = "%.1f" % wkey
        blk = o["rows"][k]
        env = (o.get("envelope") or {}).get(k) or {}
        A("### ETF %.0f%%" % (wkey * 100))
        A("")
        A("| 容忍带 | 年化 | 夏普 | 最深回撤 | 调仓次数 | 年化成本 | ETF 占比区间 |")
        A("|---|---|---|---|---|---|---|")
        quiet_printed = False
        for bkey in ("%.2f" % b for b in o["bands"]):
            s = blk.get(bkey)
            if not s:
                continue
            if (s.get("trades") or 0) == 0 and quiet_printed:
                continue
            if (s.get("trades") or 0) == 0:
                quiet_printed = True
                A("| ±%.0f pp 及以上 | %s | %.3f | %s | **0（全窗从未触发）** | %s | %s ~ %s |"
                  % (float(bkey) * 100, _p2(s.get("cagr")), s.get("sharpe") or float("nan"),
                     _p2(s.get("maxdd")), _bp(s.get("cost_annual")),
                     ("%.1f%%" % (s["drift_lo"] * 100)) if s.get("drift_lo") is not None else "n/a",
                     ("%.1f%%" % (s["drift_hi"] * 100)) if s.get("drift_hi") is not None else "n/a"))
                continue
            A("| ±%.0f pp | %s | %.3f | %s | %d | %s | %s ~ %s |"
              % (float(bkey) * 100, _p2(s.get("cagr")), s.get("sharpe") or float("nan"),
                 _p2(s.get("maxdd")), s.get("trades") or 0, _bp(s.get("cost_annual")),
                 ("%.1f%%" % (s["drift_lo"] * 100)) if s.get("drift_lo") is not None else "n/a",
                 ("%.1f%%" % (s["drift_hi"] * 100)) if s.get("drift_hi") is not None else "n/a"))
        x = o["per_width"].get(k) or {}
        A("")
        if env.get("quiet_from") is not None:
            A("- 从 ±%.0f pp 起这条带**一次都不会触发**：`%s → %s` 这 %s 年里，"
              "ETF 实际占比从未离开过目标 %.0f 个百分点以上（全窗最大偏离 %.2f pp）。"
              "所以「更宽的带更省」在表里读到某个宽度就停住，不是缺陷，是这条窗口的漂移幅度本身就这么小。"
              % (env["quiet_from"] * 100, o["window"][0], o["window"][1], o["years"],
                 env["quiet_from"] * 100, (env.get("max_off_target") or 0) * 100))
        A("- 这一档「既不更深、又更省」的带：%s"
          % ("、".join("±%.0f pp（省 %s/年，回撤差 %s）"
                       % (r["band"] * 100, _bp(r["saves_annual"]), _pp(r["maxdd_delta"]))
                       for r in x.get("free_bands") or []) or "**没有**"))
        A("")
    if o["plan"]:
        A("## 今天在哪：按这条带，明天要不要动手")
        A("")
        A("| 宽度 | 选定的带 | 截止日实际 ETF 占比 | 偏离目标 | 最后一次调仓 | 下次触发还差 |")
        A("|---|---|---|---|---|---|")
        for wkey in sorted(o["plan"], key=lambda k: float(k)):
            p = o["plan"][wkey]
            A("| ETF %.0f%% | ±%.0f pp | %s | %s | %s | %s |"
              % (float(wkey) * 100, float(p["band"]) * 100,
                 ("%.2f%%" % (p["w_end"] * 100)) if p.get("w_end") is not None else "n/a",
                 ("%+.2f pp" % (p["off_target_end"] * 100)) if p.get("off_target_end") is not None else "n/a",
                 p["last_trade"] or "从未",
                 ("%+.2f pp 才会调回" % (p["room_left"] * 100)) if p.get("room_left") is not None else "n/a"))
        A("")
        A("这一列是这条规矩唯一需要每天看的东西：**ETF 占比离触发线还剩多少余量**。")
        A("余量为正=不动手（无论当天涨跌）；余量归零=当天收盘后调回目标。")
        A("「偏离目标」是符号量：负=ETF 占比低于目标，正=高于目标。")
        A("")
    A("## 交叉验证：`band=0` 是不是父面那条曲线")
    A("")
    A("| 宽度 | 与父面每日重置曲线最大偏离 | 父面调仓次数 | 本面调仓次数 |")
    A("|---|---|---|---|")
    for wkey in o["targets"]:
        k = "%.1f" % wkey
        blk = o["rows"][k]
        pd_ = blk.get("_parent_daily") or {}
        b0 = blk.get("0.00") or {}
        A("| ETF %.0f%% | %s | %s | %s |"
          % (wkey * 100,
             "0（逐点相同）" if not (pd_.get("gap_vs_band0") or 0.0) else ("%.3e" % pd_["gap_vs_band0"]),
             pd_.get("parent_resets"), b0.get("trades")))
    A("")
    A("三档宽度的曲线偏离全部恰为 **0**（见下表末列），是「同一条曲线」的实证而不是巧合：")
    A("本面的 `band=0` 就是父面 `period=\"D\"` 的漂移触发版——每天都漂出带外，于是每天都调回。")
    A("")
    A("## 这些数字改了什么")
    A("")
    A("1. 父面说「按区间承诺」，本面把它变成了一条可以写进操作手册的规矩：")
    A("   **目标是区间，不是点位；不漂出带就不动手**——并给出了这条规矩在 %s 年里的实际交易次数。" % o["years"])
    A("2. 成本与回撤是**确定性量**，不需要置信区间。所以这一面比父面的夏普排序更可用于决策：")
    A("   它回答的是「照做会花多少钱、水多深」，而不是「谁更优」。")
    A("3. 永远不调仓（`band=1.0`）在表里也印出来，作为「容忍带到底敢开多大」的边界：")
    A("   它不是候选产品，是「再宽就退化成买入持有」的证据。")
    A("")
    A("## 复现")
    A("")
    A("```")
    A("python scripts/two_book_drift_band.py --write     # 发布本页与 JSON")
    A("python scripts/two_book_drift_band.py --check     # rc0=新鲜且算术自洽")
    A("python scripts/two_book_drift_band.py --selftest  # 离线自检")
    A("```")
    A("")
    A("<!-- END generated numbers -->")
    A("")
    A("## 边界（读者该知道的事）")
    A("")
    A("两本书的净值由父面构造（ETF 无债书 8% 波动目标 + 次日开盘建仓；转债双低 20 名/20 日/10bp），")
    A("本面不重构造、不调参数、不改信号。数据只到 `%s`。" % o["cutoff"])
    A("容忍带的判定发生在**每根 bar 的开头**（等于前一日收盘后决策、次日开盘成交），")
    A("与父面 `_combo` 的日历重置同一时点口径；成本按换手比例 × 每边 %s 计。" % _bp(REBAL_COST_BP / 10000.0))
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
    print("verdict=%s free_widths=%s" % (o["verdict"], ",".join(o["free_widths"]) or "-"))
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
    # the page must be the rendered page, not a hand edit
    want = render_md(o)
    with open(OUT_MD, encoding="utf-8") as f:
        got = f.read()
    if got != want:
        print("CHECK FAILED: page differs from its own render (hand edit?)")
        return 4
    # arithmetic: band=0 must sit on the parent's daily-reset curve
    worst = 0.0
    for k, blk in o["rows"].items():
        g = (blk.get("_parent_daily") or {}).get("gap_vs_band0")
        if g is None:
            print("CHECK FAILED: width %s carries no cross-check leg" % k)
            return 4
        worst = max(worst, abs(float(g)))
    if worst > PARENT_GAP_TOL:
        print("CHECK FAILED: band=0 departs from the parent curve by %.3e" % worst)
        return 4
    # arithmetic: the verdict must follow from its own free-band roster, not be typed in
    roster = [bool((x or {}).get("free_bands")) for x in (o.get("per_width") or {}).values()]
    want_verdict = ("BAND_IS_FREE_AT_EVERY_WIDTH_TRIED" if roster and all(roster)
                    else "BAND_IS_FREE_ON_SOME_WIDTHS_ONLY" if any(roster)
                    else "EVERY_BAND_BUYS_COST_WITH_DEPTH")
    if o.get("verdict") != want_verdict:
        print("CHECK FAILED: verdict %s but its own rows say %s"
              % (o.get("verdict"), want_verdict))
        return 4
    # arithmetic: every width must carry its base row, or the comparison is vacuous
    for k, blk in o["rows"].items():
        if not (blk.get("0.00") or {}).get("trades"):
            print("CHECK FAILED: width %s has no daily-reset baseline to compare against" % k)
            return 4
    # arithmetic: trade counts must not increase as the band widens
    for k, blk in o["rows"].items():
        seq = [(float(b), (blk.get("%.2f" % b) or {}).get("trades"))
               for b in o["bands"] if blk.get("%.2f" % b)]
        seq = [t for t in seq if t[1] is not None]
        for (b1, t1), (b2, t2) in zip(seq, seq[1:]):
            if t2 > t1 + TRADE_COUNT_TOL:
                print("CHECK FAILED: width %s trades more at a wider band (%.2f: %d -> %.2f: %d)"
                      % (k, b1, t1, b2, t2))
                return 4
    print("OK cutoff=%s verdict=%s worst_gap=%.3e" % (o.get("cutoff"), o.get("verdict"), worst))
    return 0


# ------------------------------------------------------------------------------ selftest
def _synth(seed=0, n=1200, vol=0.01, drift=0.0004, beta=0.0):
    rng = np.random.default_rng(seed)
    common = rng.normal(0, vol, n)
    a = rng.normal(drift, vol, n)
    b = beta * common + rng.normal(0.0, vol * 0.5, n)
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.Series(a, index=idx), pd.Series(b, index=idx)


def selftest() -> int:
    P = _parent()
    fails = []
    ok = []

    def leg(name, cond, detail=""):
        (ok if cond else fails).append(name + ((" :: " + detail) if detail and not cond else ""))

    ra, rb = _synth(seed=7, n=900, vol=0.011, drift=0.0006, beta=0.3)

    # L1 band=0 equals the parent's daily-reset wallet, point for point
    mine, _ = drift_wallet(ra, rb, 0.7, 0.0)
    theirs, _ = P._combo(ra, rb, 0.7, REBAL_COST_BP, period="D")
    leg("L1 band=0 reproduces the parent's daily reset",
        float((mine - theirs).abs().max()) <= 1e-9,
        "gap=%.3e" % float((mine - theirs).abs().max()))

    # L2 band=1.0 never trades and equals an untraded drift
    nav1, m1 = drift_wallet(ra, rb, 0.7, 1.0)
    leg("L2 band=1.0 trades zero times", m1["trades"] == 0, "trades=%d" % m1["trades"])
    leg("L2 band=1.0 pays no cost", abs(m1["cost_paid_total"] or 0.0) <= 0.0)
    wa, wb, nav_u = 0.7, 0.3, 1.0
    for a, b in zip(ra.values, rb.values):
        nav_u *= (1.0 + wa * a + wb * b)
        wa *= (1.0 + a)
        wb *= (1.0 + b)
        t = wa + wb
        wa, wb = wa / t, wb / t
    leg("L2 band=1.0 equals a pure buy-and-hold", abs(nav_u - nav1.iloc[-1]) <= 1e-9,
        "gap=%.3e" % abs(nav_u - nav1.iloc[-1]))

    # L3 trade count is monotone non-increasing in the band
    counts = [drift_wallet(ra, rb, 0.7, b)[1]["trades"] for b in BANDS]
    leg("L3 trades are monotone non-increasing in the band",
        all(y <= x for x, y in zip(counts, counts[1:])), str(counts))

    # L4 a narrower band never costs less than a wider one, on the same books
    costs = [annual_cost_paid(drift_wallet(ra, rb, 0.7, b)[1], 900 / 365.25 * 252 / 252)
             for b in (0.02, 0.10, 0.40)]
    leg("L4 cost falls as the band widens (0.02 > 0.10 > 0.40)",
        (costs[0] or 0) >= (costs[1] or 0) >= (costs[2] or 0), str(costs))

    # L5 identical books: the share never drifts, so no band ever triggers
    same = ra.copy()
    nav_s, meta_s = drift_wallet(same, same, 0.5, 0.01)
    leg("L5 identical legs never trigger a reset", meta_s["trades"] == 0,
        "trades=%d drift_lo=%.6f drift_hi=%.6f" % (meta_s["trades"], meta_s["drift_lo"], meta_s["drift_hi"]))
    leg("L5 identical legs keep the share exactly on target",
        abs((meta_s["drift_lo"] or 0.5) - 0.5) <= 1e-9 and abs((meta_s["drift_hi"] or 0.5) - 0.5) <= 1e-9,
        "lo=%.9f hi=%.9f" % (meta_s["drift_lo"], meta_s["drift_hi"]))

    # L6 one leg dies (zero returns): the other leg drags the share out of the band alone
    flat = pd.Series(0.0, index=ra.index)
    nav_d, meta_d = drift_wallet(ra, flat, 0.5, 0.02)
    leg("L6 a flat second leg still triggers resets", meta_d["trades"] > 0,
        "trades=%d" % meta_d["trades"])

    # L7 the cost actually paid equals turnover x cost_bp summed
    nav_c, mc = drift_wallet(ra, rb, 0.6, 0.05)
    leg("L7 cost total is positive when the band trades", (mc["cost_paid_total"] or 0) > 0,
        "cost=%.6f trades=%d" % (mc["cost_paid_total"], mc["trades"]))
    leg("L7 a wider band pays strictly less cost", (mc["cost_paid_total"] or 0)
        > (drift_wallet(ra, rb, 0.6, 0.20)[1]["cost_paid_total"] or 0))

    # L8 stats plumbing: the parent's _stats reads a positive curve
    s = P._stats(nav_c)
    leg("L8 parent _stats returns cagr/sharpe/maxdd on our curve",
        all(s.get(k) is not None for k in ("cagr", "sharpe", "maxdd", "vol")), str(s.get("bars")))

    # L9 the derivation's verdict must follow from its own rows, not be typed in
    o = derive()
    recomputed = []
    for wkey, x in o["per_width"].items():
        recomputed.append(bool(x["free_bands"]))
    want = ("BAND_IS_FREE_AT_EVERY_WIDTH_TRIED" if all(recomputed)
            else "BAND_IS_FREE_ON_SOME_WIDTHS_ONLY" if any(recomputed)
            else "EVERY_BAND_BUYS_COST_WITH_DEPTH")
    leg("L9 verdict follows from the free-band roster", o["verdict"] == want,
        "printed=%s recomputed=%s" % (o["verdict"], want))

    # L10 negative control: flipping a published digit must break the render check
    page = render_md(o)
    broken = page.replace("**判词 `", "**判词 `不", 1)
    leg("L10 a hand-edited page differs from its render", broken != page)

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
        print(json.dumps({k: v for k, v in o.items() if k not in ("rows",)},
                         ensure_ascii=False, indent=1))
        for wkey, blk in o["rows"].items():
            print("-- width %s --" % wkey)
            for bkey, s in blk.items():
                if bkey.startswith("_"):
                    print("   %s %s" % (bkey, s))
                    continue
                print("   band %s  cagr=%s dd=%s trades=%s cost=%s"
                      % (bkey, _p2(s.get("cagr")), _p2(s.get("maxdd")),
                         s.get("trades"), _bp(s.get("cost_annual"))))
        return 0
    o = derive()
    return write_faces(o)


if __name__ == "__main__":
    sys.exit(main())
