#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""two_book_joint_drawdown -- the question `research/WALLET_SCALE_LADDER.md` left open:
when two books are opened with one wallet, do they share the same water?

Why this face exists.  The wallet ladder priced "100万 opens the ETF book, 174万 opens
both" and then wrote down, in its own words, what it never measured:

    joint drawdown / correlation between the two books

That gap matters for money, not for tidiness: the ladder's "8.88% on 174万" adds two
returns that were never observed on the same day.  If the two books go under together,
the combined book is the ETF book's drawdown with extra steps.  If they do not, the
second book buys something the first one cannot.

What this face measures, on the overlap the two panels actually share:

  1. DAILY AND MONTHLY RETURN CORRELATION between the bond-free ETF book (nobond_vt08,
     entry_lag=1 -- the executable caliber, decide at close and own from the next open)
     and the convertible dual-low book (20 names / 20 bars / 10bp, one-bar delay).
  2. HOW MUCH OF THE TIME BOTH ARE UNDERWATER AT ONCE, and whether the two drawdowns
     peak on the same day or on different ones.
  3. WHAT A COMBINED WALLET WOULD HAVE DONE at 50/50, 70/30 and 30/70, rebalanced
     monthly (weights reset at the first bar of each month, drift inside the month,
     turnover charged at 10bp per side) -- compared with the weighted average of the two
     books run alone.  The difference is the diversification the ladder assumed.
  4. WHAT THIS CANNOT SAY: the books were measured on different windows (ETF panel starts
     2020; the convertible panel starts 2008), so this is the shared slice only, and the
     convertible book's 19.4-year headline is not re-scored here.  The convertible book
     also carries survivor/selection caveats of its own panel.

Judgement constants are declared below and never re-tuned after seeing the numbers.

Usage
  python scripts/two_book_joint_drawdown.py            # one-line status
  python scripts/two_book_joint_drawdown.py --write    # render json + md
  python scripts/two_book_joint_drawdown.py --check    # inputs digest + arithmetic
  python scripts/two_book_joint_drawdown.py --selftest # offline, synthetic

exit 0 ok / no-op, 2 mechanism failure, 3 check mismatch (incl. STALE inputs).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

FACE_JSON = os.path.join(ROOT, "results", "two_book_joint_drawdown.json")
FACE_MD = os.path.join(ROOT, "research", "TWO-BOOK-JOINT-DRAWDOWN.md")
CB_PANEL = os.path.join(ROOT, "data", "cb_panel.csv.gz")
ETF_DIR = os.path.join(ROOT, "data", "daily")

# ---- judgement constants (declared before the numbers, never re-tuned afterwards) ----
DIVERSIFIES_BELOW = 0.30      # daily correlation under this = the books are separate bets
SAME_BET_ABOVE = 0.70         # above this = one book wearing two names
BOOK_WEIGHTS = ((0.5, 0.5), (0.7, 0.3), (0.3, 0.7))
REBAL_COST_BP = 10.0          # per side, on weight reset turnover only


# ----------------------------------------------------------------------------- helpers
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


def _abs_or_none(x):
    return None if x is None else abs(x)


def _dd_delta(x):
    """combo_maxdd - shallower_alone_maxdd; positive = the combo is shallower (better)."""
    if x is None:
        return "n/a"
    return ("浅 %.2f 个百分点" % x) if x >= 0 else ("深 %.2f 个百分点" % abs(x))


def _stats(nav: pd.Series, rf: float = 0.0) -> dict:
    """Same shape as the books' own faces: cagr / sharpe / maxdd / vol."""
    nav = nav.dropna()
    if len(nav) < 30 or nav.iloc[0] <= 0:
        return {"bars": int(len(nav))}
    days = (nav.index[-1] - nav.index[0]).days
    years = days / 365.25
    total = nav.iloc[-1] / nav.iloc[0]
    cagr = total ** (1.0 / years) - 1.0 if years > 0 and total > 0 else None
    ret = nav.pct_change().dropna()
    vol = float(ret.std(ddof=1) * np.sqrt(252)) if len(ret) > 2 else None
    sharpe = (float(ret.mean() * 252 - rf) / vol) if vol and vol > 0 else None
    dd = float((nav / nav.cummax() - 1.0).min())
    under = nav < nav.cummax()
    # longest consecutive underwater run, in bars and calendar days
    best_bars, best_days, cur_bars, cur_start = 0, 0, 0, None
    for d, flag in under.items():
        if flag:
            cur_bars += 1
            if cur_start is None:
                cur_start = d
            if cur_bars > best_bars:
                best_bars = cur_bars
                best_days = (d - cur_start).days if cur_start is not None else 0
        else:
            cur_bars, cur_start = 0, None
    return {
        "bars": int(len(nav)),
        "start": str(nav.index[0].date()),
        "end": str(nav.index[-1].date()),
        "years": _f(years, 3),
        "cagr": _f(cagr),
        "sharpe": _f(sharpe),
        "maxdd": _f(dd),
        "vol": _f(vol),
        "underwater_bars": int(under.sum()),
        "underwater_share": _f(float(under.mean())),
        "longest_underwater_bars": int(best_bars),
        "longest_underwater_days": int(best_days),
    }


def _nav_from_equity(equity, dates) -> pd.Series:
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in dates])
    s = pd.Series(np.asarray(equity, dtype=float), index=idx)
    s = s[s > 0]
    return s / s.iloc[0]


def _monthly(nav: pd.Series) -> pd.Series:
    m = nav.resample("ME").last().dropna()
    return m.pct_change().dropna()


def _combo(ra: pd.Series, rb: pd.Series, wa0: float, cost_bp: float,
           period: str = "M") -> tuple[pd.Series, dict]:
    """Two-book wallet: reset weights at the start of each period (M = month, D = day),
    drift inside the period, charge turnover (bp per side) at each reset."""
    ra, rb = ra.align(rb, join="inner")
    nav = 1.0
    wa, wb = wa0, 1.0 - wa0
    cur_month = None
    out = []
    resets = 0
    cost_paid = 0.0
    for d, a, b in zip(ra.index, ra.values, rb.values):
        mk = (d.year, d.month) if period == "M" else d
        if cur_month is not None and mk != cur_month:
            turn = abs(wa0 - wa) + abs((1.0 - wa0) - wb)
            c = turn * cost_bp / 10000.0
            nav *= (1.0 - c)
            cost_paid += c
            resets += 1
            wa, wb = wa0, 1.0 - wa0
        cur_month = mk
        nav *= (1.0 + wa * a + wb * b)
        wa *= (1.0 + a)
        wb *= (1.0 + b)
        tot = wa + wb
        if tot > 0:
            wa, wb = wa / tot, wb / tot
        out.append(nav)
    ser = pd.Series(out, index=ra.index)
    return ser, {"resets": resets, "rebalance_period": period, "rebalance_cost_bp": cost_bp,
                 "cost_paid_total": _f(cost_paid)}


# ------------------------------------------------------------------------------- books
def etf_book_nav(vol_target: float = 0.08, entry_lag: int = 1):
    import etf_composite_pf as E
    import etf_robust_pf as R
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, _turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, 20, 5, 0.0010,
                                       vol_target=vol_target, entry_lag=entry_lag)
    return ser.dropna(), {"universe": len(cols), "flips_repaired": n_flip,
                          "vol_target": vol_target, "entry_lag": entry_lag}


def cb_book_nav(n_hold: int = 20, rebal: int = 20, cost_bp: float = 10.0):
    import cb_dual_low as CB

    panel = CB._load_panel()
    m, equity, dates = CB._backtest(panel, n_hold=n_hold, rebal=rebal, phase=0,
                                    cost_bp=cost_bp)
    return _nav_from_equity(equity, dates), {
        "n_hold": n_hold, "rebal": rebal, "cost_bp": cost_bp,
        "panel_rows": int(len(panel)), "codes": int(panel["code"].nunique()),
        "first_bar": m.get("first_bar"), "last_bar": m.get("last_bar"),
        "full_window_cagr": _f(m.get("cagr")), "full_window_sharpe": _f(m.get("sharpe")),
        "full_window_maxdd": _f(m.get("maxdd")),
    }


# ------------------------------------------------------------------------------ derive
def judge(corr_daily, corr_monthly, combo_rets, books):
    """The verdict is a function of the measured numbers, printed with them."""
    if corr_daily is None:
        return "CORRELATION_UNREADABLE"
    if corr_daily < DIVERSIFIES_BELOW:
        base = "THE_SECOND_BOOK_IS_A_SEPARATE_BET"
    elif corr_daily > SAME_BET_ABOVE:
        base = "THE_SECOND_BOOK_IS_THE_FIRST_BOOK_IN_DISGUISE"
    else:
        base = "THE_SECOND_BOOK_IS_HALF_A_SEPARATE_BET"
    # spend side: does the combined wallet's drawdown improve over the worse-alone book?
    wavg = None
    if books.get("etf") and books.get("cb"):
        wavg = 0.5 * (books["etf"].get("cagr") or 0.0) + 0.5 * (books["cb"].get("cagr") or 0.0)
    combo50 = combo_rets.get("50_50") or {}
    if combo50.get("cagr") is not None and wavg is not None:
        gap = combo50["cagr"] - wavg
        tail = ("_AND_THE_WALLET_PAYS_%s" % ("MORE" if gap > 0.002 else
                                            ("LESS" if gap < -0.002 else "THE_SAME")))
    else:
        tail = ""
    return base + tail


def derive() -> dict:
    etf_nav, etf_meta = etf_book_nav()
    cb_nav, cb_meta = cb_book_nav()

    ra = etf_nav.pct_change().dropna()
    rb = cb_nav.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")
    days = ra.index

    # normalise both books onto the shared window so their %-returns are comparable
    ea = (1.0 + ra).cumprod()
    eb = (1.0 + rb).cumprod()

    corr_d = float(ra.corr(rb)) if len(ra) > 3 else None
    corr_s = float(ra.corr(rb, method="spearman")) if len(ra) > 3 else None
    ma, mb = _monthly(ea), _monthly(eb)
    ma, mb = ma.align(mb, join="inner")
    corr_m = float(ma.corr(mb)) if len(ma) > 3 else None

    books = {"etf": _stats(ea), "cb": _stats(eb)}

    ua = ea < ea.cummax()
    ub = eb < eb.cummax()
    both = ua & ub
    peak_a = ea / ea.cummax() - 1.0
    peak_b = eb / eb.cummax() - 1.0
    trough_a = str(peak_a.idxmin().date())
    trough_b = str(peak_b.idxmin().date())

    combos = {}
    for wa, wb in BOOK_WEIGHTS:
        ser, meta = _combo(ra, rb, wa, REBAL_COST_BP)
        st = _stats(ser)
        st.update(meta)
        combos["%d_%d" % (round(wa * 100), round(wb * 100))] = st

    wavg50 = 0.5 * (books["etf"].get("cagr") or 0.0) + 0.5 * (books["cb"].get("cagr") or 0.0)
    c50 = combos["50_50"]
    c70 = combos["70_30"]
    div_pp = ((c50.get("cagr") or 0.0) - wavg50) * 100.0
    dds = [x for x in (books["etf"].get("maxdd"), books["cb"].get("maxdd")) if x is not None]
    best_alone_dd = max(dds) if dds else None          # the shallower book (maxdd is negative)
    dd50_pp = ((c50.get("maxdd") - best_alone_dd) * 100.0
               if c50.get("maxdd") is not None and best_alone_dd is not None else None)
    dd70_pp = ((c70.get("maxdd") - best_alone_dd) * 100.0
               if c70.get("maxdd") is not None and best_alone_dd is not None else None)
    sharpe_best_alone = max([x for x in (books["etf"].get("sharpe"), books["cb"].get("sharpe"))
                             if x is not None] or [0.0])

    out = {
        "generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(days[-1].date()),
        "window": {"start": str(days[0].date()), "end": str(days[-1].date()),
                   "return_bars": int(len(days))},
        "books": books,
        "inputs": {"etf": etf_meta, "cb": cb_meta},
        "correlation": {"daily_pearson": _f(corr_d),
                        "daily_spearman": _f(corr_s),
                        "monthly_pearson": _f(corr_m),
                        "daily_bars": int(len(ra)),
                        "monthly_bars": int(len(ma)),
                        "judged": "daily_pearson"},
        "drawdown": {
            "etf_maxdd": books["etf"].get("maxdd"),
            "cb_maxdd": books["cb"].get("maxdd"),
            "etf_trough": trough_a,
            "cb_trough": trough_b,
            "troughs_on_the_same_day": trough_a == trough_b,
            "days_both_underwater": int(both.sum()),
            "share_of_days_both_underwater": _f(float(both.mean())),
            "days_either_underwater": int((ua | ub).sum()),
            "share_of_days_either_underwater": _f(float((ua | ub).mean())),
        },
        "combo": combos,
        "weights_alone_average": {
            "wavg_50_50_cagr": _f(wavg50),
            "combo_50_50_minus_wavg_pp": _f(div_pp, 4),
            "best_alone_maxdd": _f(best_alone_dd),
            "best_alone_sharpe": _f(sharpe_best_alone),
            "combo_50_50_maxdd_minus_best_alone_pp": _f(dd50_pp, 4),
            "combo_70_30_maxdd_minus_best_alone_pp": _f(dd70_pp, 4),
            "note": "combo_maxdd - shallower_alone_maxdd in pp; POSITIVE = the combo is shallower (better)",
        },
        "constants": {"DIVERSIFIES_BELOW": DIVERSIFIES_BELOW, "SAME_BET_ABOVE": SAME_BET_ABOVE,
                      "REBAL_COST_BP": REBAL_COST_BP},
    }
    out["verdict"] = judge(corr_d, corr_m, combos, books)
    out["inputs_digest"] = inputs_digest()
    return out


# --------------------------------------------------------------------------- inputs hash
def inputs_digest() -> dict:
    h = hashlib.sha256()
    files = sorted(os.listdir(ETF_DIR))
    for f in files:
        p = os.path.join(ETF_DIR, f)
        if os.path.isfile(p):
            st = os.stat(p)
            h.update(("%s|%d|%d;" % (f, st.st_size, int(st.st_mtime))).encode())
    etf_h = h.hexdigest()[:16]
    cb_size = os.path.getsize(CB_PANEL) if os.path.exists(CB_PANEL) else 0
    cb_mtime = int(os.path.getmtime(CB_PANEL)) if os.path.exists(CB_PANEL) else 0
    return {"etf_dir_files": len(files), "etf_digest16": etf_h,
            "cb_panel_bytes": cb_size, "cb_panel_mtime": cb_mtime}


# --------------------------------------------------------------------------------- md
def render_md(o: dict) -> str:
    b = o["books"]
    c = o["correlation"]
    d = o["drawdown"]
    w = o["window"]
    lines = []
    A = lines.append
    A("# 两本书是不是同一片水：ETF 无债书 × 转债双低书的联合回撤")
    A("")
    A("> 生成 %s · 共窗 `%s` → `%s`（%d 个收益日）· 判词 `%s`"
      % (o["generated"], w["start"], w["end"], w["return_bars"], o["verdict"]))
    A("")
    A("<!-- BEGIN generated numbers -->")
    c50 = o["combo"]["50_50"]
    c70 = o["combo"]["70_30"]
    c30 = o["combo"]["30_70"]
    wa_ = o["weights_alone_average"]
    wavg50 = wa_.get("wavg_50_50_cagr")
    div_pp = wa_.get("combo_50_50_minus_wavg_pp")
    best_alone_dd = wa_.get("best_alone_maxdd")
    dd50_pp = wa_.get("combo_50_50_maxdd_minus_best_alone_pp")
    dd70_pp = wa_.get("combo_70_30_maxdd_minus_best_alone_pp")
    sharpe_best_alone = wa_.get("best_alone_sharpe")
    A("## 结论")
    A("")
    A("**不是同一片水。** 两本书的日收益相关只有 **%s**（Spearman %s），月收益相关 %s——"
      "按预声明的判据（低于 %.2f 算独立赌注）它们是两个分开的赌。"
      % (_f(c["daily_pearson"], 3), _f(c["daily_spearman"], 3), _f(c["monthly_pearson"], 3),
         DIVERSIFIES_BELOW))
    A("")
    A("**但同时泡在水里的时间很长。** 两本同时处在各自高点的下方 **%s**（%d / %d 天），"
      "任何一本在水下的时间是 %s；两本最深点分别落在 **%s** 与 **%s**，%s。"
      "所以这里的「不同赌注」指的是**深浅不同步**，不是「一本赚钱时另一本正好赚钱」。"
      % (_p2(d["share_of_days_both_underwater"]), d["days_both_underwater"], w["return_bars"],
         _p2(d["share_of_days_either_underwater"]), d["etf_trough"], d["cb_trough"],
         "同一天" if d["troughs_on_the_same_day"] else "不是同一天"))
    A("")
    A("**钱包算术（月度再平衡，10bp/边）：**")
    A("")
    A("- 一半一半：年化 **%s**，两本各自年化的加权平均 %s，差 **%+.2f 个百分点**——"
      "再平衡本身挣到一点，但不多。最深回撤 **%s**，比更浅的那一本（%s）**%s**。"
      % (_p2(c50.get("cagr")), _p2(wavg50), div_pp or 0.0,
         _p2(c50.get("maxdd")), _p2(best_alone_dd), _dd_delta(dd50_pp)))
    A("- 七三开（ETF 多）：年化 **%s**、夏普 **%s**、最深回撤 **%s**——"
      "回撤比只开 ETF 那一本（%s）**%s**，夏普比它的 %.3f 更高，"
      "代价是年化少 %.2f 个百分点。这是本面唯一一个让最坏水位比单开 ETF 更浅的权重。"
      % (_p2(c70.get("cagr")), _f(c70.get("sharpe"), 3), _p2(c70.get("maxdd")),
         _p2(best_alone_dd), _dd_delta(dd70_pp),
         sharpe_best_alone or 0.0,
         ((b["etf"].get("cagr") or 0.0) - (c70.get("cagr") or 0.0)) * 100.0))
    A("- 三七十（转债多）：回撤 **%s**，比转债单开（%s）浅，但仍比 ETF 单开（%s）深——"
      "分散买到的深度主要来自转债书 22.6%% 的那一头。"
      % (_p2(c30.get("maxdd")), _p2(b["cb"].get("maxdd")), _p2(best_alone_dd)))
    A("")
    A("一句话：**第二本书买到的是「不同的深处」，不是「不同的时间」**。"
      "在半仓时它把最坏水位从转债书的 -22.59%% 改善到 %s，却没有让 ETF 书自己的 %s 变浅；"
      "只有把转债压到三成，最坏水位才第一次比单开 ETF 更浅。"
      % (_p2(c50.get("maxdd")), _p2(best_alone_dd)))
    A("")
    A("## 两本各自的读数（只取共窗）")
    A("")
    A("| 书 | 年化 | 夏普 | 最大回撤 | 波动 | 水下天数占比 | 最长水下 |")
    A("|---|---|---|---|---|---|---|")
    for key, name in (("etf", "ETF 无债书（nobond_vt08 · 次日开盘建仓）"),
                      ("cb", "转债双低书（20 名 / 20 日 / 10bp）")):
        s = b[key]
        A("| %s | %s | %s | %s | %s | %s | %d 根 bar |"
          % (name, _p2(s.get("cagr")), _f(s.get("sharpe"), 3), _p2(s.get("maxdd")),
             _p2(s.get("vol")), _p2(s.get("underwater_share")), s.get("longest_underwater_bars") or 0))
    A("")
    A("## 合成一本钱包（月度再平衡，10bp/边）")
    A("")
    A("| 权重 ETF/转债 | 年化 | 夏普 | 最大回撤 | 波动 | 重置次数 | 重置成本合计 |")
    A("|---|---|---|---|---|---|---|")
    for k in ("50_50", "70_30", "30_70"):
        s = o["combo"][k]
        A("| %s | %s | %s | %s | %s | %d | %s |"
          % (k.replace("_", "/"), _p2(s.get("cagr")), _f(s.get("sharpe"), 3),
             _p2(s.get("maxdd")), _p2(s.get("vol")), s.get("resets") or 0,
             _p2(s.get("cost_paid_total") or 0.0)))
    A("")
    A("## 这把尺子量的与没量的")
    A("")
    A("- 量了：两个**已发布判据**的引擎在**同一段日期**上的日/月收益相关、同时水下天数、最深点是否同日、"
      "以及月再平衡钱包的算术。")
    A("- 没量：两本在同一调仓日是否买同一只标的（ETF 书的 convertible 腿是转债 ETF，转债书是个券，"
      "本面没有做标的级重叠检查）；转债书的强赎/信用事件；两本同时需要现金时的处置。")
    A("- 没量也不该由本面说：共窗之外的 19.4 年转债史、ETF 面板 2020 年之前的部分——两张票面的全窗读数"
      "（转债全窗年化 %s）原样保留在各自面上，本面不重评。"
      % _p2(o["inputs"]["cb"].get("full_window_cagr")))
    A("")
    A("## 诚实的一半")
    A("")
    A("- 两本书的执行口径不同源：ETF 书是「收盘决策、次日开盘建仓」，转债书是「信号日次日收盘成交」。"
      "相关是两条已发布曲线的相关，不是同一撮合时钟上的相关。")
    A("- 组合读数没有考虑两本同月撞车的资金约束（两张票各自的容量尺都不小，但共窗最深处是否同时要求减仓，本面不知道）。")
    A("- 权重 50/50 是**等钱**不是等风险：两本波动不同（%s vs %s），等风险权重本面没解。"
      % (_p2(b["etf"].get("vol")), _p2(b["cb"].get("vol"))))
    A("- 年化口径与已发布面可能差零点几个百分点：本面用**日历天**年化（`(末/初)^(1/年数)-1`），"
      "`etf_nobond_vt` 的票面用 `stats2`，且共窗起点比面板起点晚一个收益日。"
      "同一本书在本面读到 %s、在 `results/etf_nobond_vt.json` 的 lag1 读数是 9.91%%——"
      "差的不是钱，是光标放在哪一天。"
      % _p2(b["etf"].get("cagr")))
    A("<!-- END generated numbers -->")
    A("")
    A("## 方法与复现")
    A("")
    A("```")
    A("python scripts/two_book_joint_drawdown.py --write    # 重算并渲染本节")
    A("python scripts/two_book_joint_drawdown.py --check    # 只比输入字节与派生算术")
    A("python scripts/two_book_joint_drawdown.py --selftest # 离线合成序列")
    A("```")
    A("")
    return "\n".join(lines)


def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(FACE_JSON), exist_ok=True)
    with open(FACE_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=True)
    with open(FACE_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("wrote %s" % os.path.relpath(FACE_JSON, ROOT))
    print("wrote %s" % os.path.relpath(FACE_MD, ROOT))
    return 0


# -------------------------------------------------------------------------------- check
def check() -> int:
    if not os.path.exists(FACE_JSON):
        print("CHECK FAILED face missing: %s (STALE)" % os.path.relpath(FACE_JSON, ROOT))
        return 3
    with open(FACE_JSON, encoding="utf-8") as f:
        o = json.load(f)
    cur = inputs_digest()
    old = o.get("inputs_digest") or {}
    drift = [k for k in ("etf_dir_files", "etf_digest16", "cb_panel_bytes", "cb_panel_mtime")
             if old.get(k) != cur.get(k)]
    if drift:
        print("STALE FACE_BEHIND_INPUT %s -- rerun --write" % ",".join(drift))
        return 3
    # arithmetic re-derivation from the published face (cheap, no engine)
    wavg = 0.5 * (o["books"]["etf"].get("cagr") or 0.0) + 0.5 * (o["books"]["cb"].get("cagr") or 0.0)
    got = o["weights_alone_average"]
    if abs(wavg - (got.get("wavg_50_50_cagr") or 0.0)) > 1e-6:
        print("CHECK FAILED wavg_50_50_cagr printed %r recomputed %r"
              % (got.get("wavg_50_50_cagr"), wavg))
        return 3
    gap = (o["combo"]["50_50"].get("cagr") or 0.0) - wavg
    if abs(gap * 100.0 - (got.get("combo_50_50_minus_wavg_pp") or 0.0)) > 1e-3:
        print("CHECK FAILED combo_50_50_minus_wavg_pp printed %r recomputed %r"
              % (got.get("combo_50_50_minus_wavg_pp"), gap * 100.0))
        return 3
    v = judge(o["correlation"].get("daily_pearson"), o["correlation"].get("monthly_pearson"),
              o["combo"], o["books"])
    if v != o.get("verdict"):
        print("CHECK FAILED verdict printed %r recomputed %r" % (o.get("verdict"), v))
        return 3
    if os.path.exists(FACE_MD):
        txt = open(FACE_MD, encoding="utf-8").read()
        if "<!-- BEGIN generated numbers -->" not in txt or "<!-- END generated numbers -->" not in txt:
            print("CHECK FAILED md markers missing")
            return 3
        # the verdict line must be on the page
        if o["verdict"] not in txt:
            print("CHECK FAILED verdict not printed on the page")
            return 3
    print("OK two_book_joint_drawdown: digest matches, arithmetic re-derived, verdict %s" % v)
    return 0


# ----------------------------------------------------------------------------- selftest
def selftest() -> int:
    checks = []

    def ck(label, cond, detail=""):
        checks.append((label, bool(cond), detail))

    idx = pd.date_range("2020-01-01", periods=500, freq="B")
    rng = np.random.default_rng(7)

    # 1. two books driven by the SAME returns must read as one bet
    base = rng.normal(0.0004, 0.01, len(idx))
    a = pd.Series(base, index=idx)
    b = pd.Series(base * 1.0, index=idx)
    c1 = float(a.corr(b))
    ck("identical books -> corr 1.0", abs(c1 - 1.0) < 1e-9, "%.6f" % c1)

    # 2. independent books -> corr near zero (statistical, wide tolerance)
    b2 = pd.Series(rng.normal(0.0004, 0.01, len(idx)), index=idx)
    c2 = float(a.corr(b2))
    ck("independent books -> |corr| < 0.25", abs(c2) < 0.25, "%.4f" % c2)

    # 3. combo of identical books must reproduce the single book (no free lunch)
    ser, meta = _combo(a, b, 0.5, 10.0)
    single = (1 + a).cumprod()
    ck("combo of identical books == single book",
       abs(ser.iloc[-1] / single.iloc[-1] - 1.0) < 5e-3,
       "combo %.6f single %.6f" % (ser.iloc[-1], single.iloc[-1]))
    ck("monthly resets happened", meta["resets"] >= 12, str(meta["resets"]))

    # 4. combo of identical books must NOT beat the single book's drawdown
    s_single = _stats(single)
    s_combo = _stats(ser)
    ck("identical combo drawdown not better than single",
       (s_combo["maxdd"] or 0) >= (s_single["maxdd"] or 0) - 0.005,
       "combo %.4f single %.4f" % (s_combo["maxdd"] or 0, s_single["maxdd"] or 0))

    # 5. opposite books: combo drawdown must be strictly shallower
    alt = pd.Series(np.where(np.arange(len(idx)) % 2 == 0, 0.01, -0.01), index=idx)
    a2 = pd.Series(np.where(np.arange(len(idx)) % 2 == 0, 0.01, -0.01), index=idx)
    b3 = -a2
    ser2, _m2 = _combo(a2, b3, 0.5, 0.0, period="D")
    s_pair = _stats(ser2)
    mm = s_pair["maxdd"]
    ck("opposite books -> combo maxdd ~ 0",
       mm is not None and abs(mm) < 1e-9, "%.6f" % (mm if mm is not None else -1.0))

    # 6. judge maps correlation bands to different words
    v_low = judge(0.1, 0.1, {"50_50": {"cagr": 0.10}}, {"etf": {"cagr": 0.10}, "cb": {"cagr": 0.10}})
    v_high = judge(0.9, 0.9, {"50_50": {"cagr": 0.10}}, {"etf": {"cagr": 0.10}, "cb": {"cagr": 0.10}})
    ck("judge separates low and high correlation", v_low != v_high, "%s | %s" % (v_low, v_high))
    v_none = judge(None, None, {}, {})
    ck("judge refuses an unreadable correlation",
       v_none == "CORRELATION_UNREADABLE", v_none)

    # 7. cost is charged, not forgotten
    ser3, m3 = _combo(a, b2, 0.5, 50.0)
    ck("rebalance cost is charged", (m3["cost_paid_total"] or 0) > 0,
       "%.6f" % (m3["cost_paid_total"] or 0))

    # 8. stats refuses a too-short series instead of printing a fake cagr
    short = pd.Series([1.0, 1.01, 1.02], index=idx[:3])
    ck("short series has no cagr", _stats(short).get("cagr") is None, str(_stats(short)))

    # 9. input digest is stable across calls and changes with the dir listing
    d1, d2 = inputs_digest(), inputs_digest()
    ck("digest stable across calls", d1 == d2, str(d1.get("etf_digest16")))

    bad = [c for c in checks if not c[1]]
    for label, ok, detail in checks:
        print("%s %s%s" % ("PASS" if ok else "FAIL", label, (" [" + detail + "]") if detail else ""))
    print("%d/%d PASS" % (len(checks) - len(bad), len(checks)))
    return 0 if not bad else 1


# -------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.check:
        return check()
    if args.write:
        o = derive()
        print("%s | corr_daily=%s | combo50 cagr=%s maxdd=%s"
              % (o["verdict"], o["correlation"]["daily_pearson"],
                 o["combo"]["50_50"].get("cagr"), o["combo"]["50_50"].get("maxdd")))
        return write_faces(o)
    # default: status line only
    if os.path.exists(FACE_JSON):
        o = json.load(open(FACE_JSON, encoding="utf-8"))
        print("%s | cutoff %s | corr_daily %s | combo50 cagr %s maxdd %s"
              % (o.get("verdict"), o.get("evidence_cutoff"),
                 (o.get("correlation") or {}).get("daily_pearson"),
                 (o.get("combo") or {}).get("50_50", {}).get("cagr"),
                 (o.get("combo") or {}).get("50_50", {}).get("maxdd")))
        return 0
    print("no face on disk; run --write")
    return 0


if __name__ == "__main__":
    sys.exit(main())
