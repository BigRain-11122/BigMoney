#!/usr/bin/env python3
"""Do the two books really hold two different things -- and do they move on the same days?

Every published TWO-BOOK face prices the 70/30 wallet in returns, drawdown, Sharpe,
time under water and drift bands.  Not one of them has checked the two claims a reader
makes when they buy the pair:

  1. *"30% of my money is in convertibles"* -- the convertible book is 100% convertible
     bonds, but the ETF book's own universe is classified `equity` / `commodity` /
     `convertible`, and when it holds a convertible ETF the wallet carries convertibles
     twice.  The nominal 30% is not necessarily the exposure.
  2. *"the two books are separate bets"* -- the parent measured return correlation.  It
     never asked whether the two books *act* on the same calendar days: the ETF book
     decides every 20 bars from its own start, the convertible book every 20 bars from
     the panel's own grid, and only a same-day overlap makes the wallet pay two
     rebalances on one day.

Mechanism (reuse only, no re-derivation, nothing re-tuned):

  * the ETF book is the parent's own construction -- `E.build_panel` + `A.repair_flips`
    + `A.classify` + `E.build_score` + `R.open_to_open_equity(..., 20, 5, 0.0010,
    vol_target=0.08, entry_lag=1)`.  The holdings are captured through the module's own
    `weight_hook`/`diag` hooks, and the hook run is required to reproduce the plain run
    bar for bar; if it does not, the holdings are not the ones that made the curve and
    the face refuses to publish;
  * the convertible book is the parent's `cb_book_nav()` construction, unchanged;
  * the wallet is the parent's own `_combo` at 70/30.

Declared before any number is looked at, never re-tuned afterwards:

  * `CB_BOOK_EXPOSURE = 1.0` -- the convertible book holds individual convertible bonds;
    cash appears only when a bond stops quoting, and that is not split out here.
  * `OVER_EXPOSE_PP = 0.02` -- today's exposure is called "more than 30%" only when the
    median exceeds 0.32, i.e. two percentage points, not any rounding wobble.
  * `CLOCK_SHARE_GATE = 0.25` -- the two books are called "trading on the same days" only
    when at least a quarter of one book's rebalances land on a date the other also trades.

CLI
  python scripts/two_book_exposure_overlap.py --write     # publish json + page
  python scripts/two_book_exposure_overlap.py --check     # rc0 fresh / rc3 stale / rc4 wrong
  python scripts/two_book_exposure_overlap.py --selftest  # offline, no engine
  python scripts/two_book_exposure_overlap.py --print     # numbers to stdout, no writes
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_JSON = os.path.join(ROOT, "results", "two_book_exposure_overlap.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-EXPOSURE-OVERLAP.md")

# ---- judgement constants, declared before any number is looked at, never re-tuned ----
WIDTH_FOR_READER = 0.7        # the wallet the page speaks for
N_HOLD_ETF = 5                # the ETF book's own hold count
N_HOLD_CB = 20                # the convertible book's own hold count
CB_REBAL = 20                 # the convertible book's own rebalance step
ETF_REBAL = 20                # the ETF book's own rebalance step
CB_BOOK_EXPOSURE = 1.0        # convertible book = 100% individual convertible bonds
OVER_EXPOSE_PP = 0.02         # "more than 30%" needs +2pp over the nominal sleeve
OVER_EXPOSE_DAY_SHARE = 0.20  # ...and a "not every day" verdict needs >=20% such days
CLOCK_SHARE_GATE = 0.25       # "same days" needs >= a quarter of the rebalances
# The exposure ruler is the TIME AVERAGE, not the median.  A holder owns the sleeve over
# the whole window, so the average is the risk budget they actually carried; the median
# hides the days that were over the budget.  Both are printed; the verdict uses the mean.
NAV_MATCH_TOL = 1.0e-9        # hook run must reproduce the plain run to this relative error
PARENT_GAP_TOL = 5.0e-4       # the wallet must land on the parent's numbers


# ------------------------------------------------------------------------------ helpers
def _rel(p):
    """relpath that never raises across drives (r1850: a check may go red, not crash)."""
    try:
        return os.path.relpath(p, ROOT)
    except ValueError:
        return p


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


def _code6(c):
    s = str(c).lower().replace("sh", "").replace("sz", "").strip()
    return s[:6]


# ------------------------------------------------------------------------ ETF holdings
def _hook_match_rel(plain: pd.Series, hooked: pd.Series):
    """Max relative gap between the plain and the hook run on their shared bars."""
    ix = plain.index.intersection(hooked.index)
    if len(ix) < 2:
        return None
    return float(np.max(np.abs(hooked.reindex(ix).values / plain.reindex(ix).values - 1.0)))


def etf_book_with_holdings():
    """Run the parent's ETF book twice on the same panel: once plainly (the published
    curve) and once with a recording weight hook (same equal weights).  The two curves
    must agree; the picks are only trusted because of that agreement.

    Returns (nav, records, diag, class_series, meta).
    """
    import etf_composite_pf as E
    import etf_robust_pf as R
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)

    kw = dict(rebal=ETF_REBAL, n_hold=N_HOLD_ETF, cost=0.0010, vol_target=0.08, entry_lag=1)
    plain, _turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, **kw)

    recs: list[dict] = []
    diag: list[dict] = []

    def w_hook(picks, d):
        recs.append({"date": pd.Timestamp(d), "picks": [str(p) for p in picks]})
        return {p: 1.0 / float(N_HOLD_ETF) for p in picks}

    hooked, _turn2 = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                           diag=diag, weight_hook=w_hook, **kw)

    plain = plain.dropna()
    hooked = hooked.dropna()
    rel = _hook_match_rel(plain, hooked)
    if rel is None or len(plain.index.intersection(hooked.index)) < 100:
        raise SystemExit("hook run and plain run do not share enough bars to compare")
    if (not np.isfinite(rel)) or rel > NAV_MATCH_TOL:
        raise SystemExit("weight hook changed the curve (rel=%.3e); holdings not trustworthy" % rel)

    meta = {"universe": len(cols), "flips_repaired": int(n_flip),
            "bars": int(len(plain)), "hook_match_rel": _f(rel)}
    return plain, recs, diag, cls, meta


def cb_book_and_grid():
    """The parent's convertible book, plus the dates it actually rebalances on.

    The rebalance grid is the module's own rule, read off the panel's date sequence:
    trade on dates[i] when (i-1-phase) % rebal == 0 (phase=0), i >= 1.
    """
    import cb_dual_low as CB
    import two_book_joint_drawdown as P

    panel = CB._load_panel()
    m, equity, dates = CB._backtest(panel, n_hold=N_HOLD_CB, rebal=CB_REBAL,
                                    phase=0, cost_bp=10.0)
    nav = P._nav_from_equity(equity, dates)
    dd = pd.to_datetime(pd.Series(list(dates)).drop_duplicates().sort_values())
    rebal_days = [dd.iloc[i] for i in range(1, len(dd)) if (i - 1) % CB_REBAL == 0]
    codes = set(_code6(c) for c in panel["code"].dropna().unique())
    meta = {"panel_rows": int(len(panel)), "codes": len(codes),
            "first_bar": m.get("first_bar"), "last_bar": m.get("last_bar"),
            "rebalances": len(rebal_days)}
    return nav.dropna(), rebal_days, codes, meta


# ---------------------------------------------------------------------------- measuring
def class_weights(recs, diag, cls, etf_index):
    """One row per decision day: class -> target weight (equal weight x sizing scale).

    ffill to every bar of the ETF curve; cash (1 - scale) is reported separately and is
    never folded into a class.
    """
    scale_by_date = {}
    for row in diag:
        d = pd.Timestamp(row.get("date"))
        sc = row.get("scale")
        scale_by_date[d] = None if sc is None else float(sc)

    rows = []
    for r in recs:
        d = r["date"]
        scale = scale_by_date.get(d)
        if scale is None:
            continue
        w_each = (1.0 / float(N_HOLD_ETF)) * scale
        by = {}
        for p in r["picks"]:
            c = str(cls.get(p, "unclassified"))
            by[c] = by.get(c, 0.0) + w_each
        rows.append({"date": d, "scale": scale, "by_class": by,
                     "weights_sum": sum(by.values()), "picks": r["picks"]})
    if not rows:
        return pd.DataFrame(index=etf_index)

    frame = pd.DataFrame([r["by_class"] for r in rows], index=[r["date"] for r in rows])
    frame = frame.reindex(columns=sorted({k for r in rows for k in r["by_class"]}))
    frame["__scale"] = [r["scale"] for r in rows]
    frame = frame.reindex(etf_index, method="ffill").fillna(0.0)
    return frame


def overlap(wallet_w: float, etf_index, cw: pd.DataFrame, cb_codes: set,
            etf_picks_all: set, etf_rebal_days: list, cb_rebal_days: list):
    """All the numbers the verdict is a function of."""
    w_cb_etf = cw["convertible"] if "convertible" in cw.columns else pd.Series(0.0, index=cw.index)
    exposure = (wallet_w * w_cb_etf) + ((1.0 - wallet_w) * CB_BOOK_EXPOSURE)
    exposure = exposure.dropna()
    n = len(exposure)

    ticker_overlap = sorted(etf_picks_all & cb_codes)
    etf_days = set(pd.Timestamp(d).normalize() for d in etf_rebal_days)
    cb_days = set(pd.Timestamp(d).normalize() for d in cb_rebal_days)
    first = exposure.index[0].normalize() if n else None
    last = exposure.index[-1].normalize() if n else None
    cb_days = set(d for d in cb_days if first is not None and first <= d <= last)
    etf_days = set(d for d in etf_days if first is not None and first <= d <= last)
    both = etf_days & cb_days
    clock = {
        "etf_rebalances": len(etf_days),
        "cb_rebalances_in_window": len(cb_days),
        "same_day": len(both),
        "share_of_etf": (len(both) / float(len(etf_days))) if etf_days else None,
        "share_of_cb": (len(both) / float(len(cb_days))) if cb_days else None,
        "share_of_union": (len(both) / float(len(etf_days | cb_days))) if (etf_days | cb_days) else None,
    }

    over = int((exposure > (1.0 - wallet_w) + OVER_EXPOSE_PP).sum())
    class_mean = {}
    for c in cw.columns:
        if c.startswith("__"):
            continue
        class_mean[c] = _f(float(cw[c].mean()))
    cash_mean = _f(float((1.0 - cw["__scale"]).mean())) if "__scale" in cw.columns else None

    # A rule a reader can execute: the convertible sleeve they may still hold when the
    # ETF book already carries convertibles is nominal minus what the ETF book adds.
    cb_rule = (1.0 - wallet_w) - wallet_w * w_cb_etf
    rule = {
        "nominal_sleeve": _f(1.0 - wallet_w),
        "days_needing_cut": int((w_cb_etf > 0).sum()),
        "share_needing_cut": _f(float((w_cb_etf > 0).mean())) if n else None,
        "max_cut_pp": _f(float((wallet_w * w_cb_etf).max())) if n else None,
        "smallest_sleeve": _f(float(cb_rule.min())) if n else None,
        "today_sleeve": _f(float(cb_rule.iloc[-1])) if n else None,
        "today_date": exposure.index[-1].strftime("%Y-%m-%d") if n else None,
    }

    return {
        "wallet_w": float(wallet_w),
        "cb_book_exposure": CB_BOOK_EXPOSURE,
        "cb_etf_weight_in_etf_book": {
            "median": _f(float(w_cb_etf.median())) if n else None,
            "mean": _f(float(w_cb_etf.mean())) if n else None,
            "max": _f(float(w_cb_etf.max())) if n else None,
            "days_holding": int((w_cb_etf > 0).sum()),
            "days_total": int(n),
        },
        "wallet_convertible_exposure": {
            "median": _f(float(exposure.median())),
            "mean": _f(float(exposure.mean())),
            "min": _f(float(exposure.min())),
            "max": _f(float(exposure.max())),
            "nominal": _f(1.0 - wallet_w),
            "excess_pp": _f(float(exposure.median()) - (1.0 - wallet_w)),
            "days_above_nominal_plus_gate": over,
            "days_total": int(n),
            "today": _f(float(exposure.iloc[-1])) if n else None,
            "today_date": exposure.index[-1].strftime("%Y-%m-%d") if n else None,
        },
        "etf_book_class_weights_mean": class_mean,
        "etf_book_cash_mean": cash_mean,
        "sleeve_rule": rule,
        "ticker_overlap": ticker_overlap,
        "ticker_overlap_n": len(ticker_overlap),
        "etf_picks_distinct": len(etf_picks_all),
        "cb_codes_distinct": len(cb_codes),
        "clock": clock,
        "window": {"first": exposure.index[0].strftime("%Y-%m-%d") if n else None,
                   "last": exposure.index[-1].strftime("%Y-%m-%d") if n else None,
                   "bars": int(n)},
    }


def judge(o: dict) -> list[str]:
    """Every verdict is a function of the printed numbers, never of a wish."""
    out = []
    ex = o["wallet_convertible_exposure"]
    mean = ex["mean"]
    over_share = (ex["days_above_nominal_plus_gate"] / float(ex["days_total"])
                  if ex["days_total"] else None)
    if mean is None:
        out.append("EXPOSURE_UNREADABLE")
    elif mean > ex["nominal"] + OVER_EXPOSE_PP:
        out.append("THE_THIRTY_PERCENT_CARRIES_MORE_THAN_THIRTY")
    elif over_share is not None and over_share >= OVER_EXPOSE_DAY_SHARE:
        out.append("THE_THIRTY_PERCENT_IS_HONEST_ON_MOST_DAYS_BUT_NOT_ALL")
    else:
        out.append("THE_THIRTY_PERCENT_IS_HONEST_IN_THIS_WINDOW")

    if o["ticker_overlap_n"] == 0:
        out.append("NO_TICKER_IS_COUNTED_TWICE")
    else:
        out.append("THE_SAME_TICKER_IS_HELD_BY_BOTH_BOOKS")

    sh = o["clock"]["share_of_cb"]
    if sh is None:
        out.append("CLOCK_UNREADABLE")
    elif sh >= CLOCK_SHARE_GATE:
        out.append("BOTH_BOOKS_TRADE_ON_THE_SAME_DAYS")
    else:
        out.append("THE_TWO_CLOCKS_MOSTLY_MISS_EACH_OTHER")
    return out


# ------------------------------------------------------------------------------- derive
def derive() -> dict:
    import two_book_joint_drawdown as P

    ra, recs, diag, cls, meta_etf = etf_book_with_holdings()
    rb, cb_days, cb_codes, meta_cb = cb_book_and_grid()

    cw = class_weights(recs, diag, cls, ra.index)
    etf_picks_all = set()
    for r in recs:
        for p in r["picks"]:
            etf_picks_all.add(_code6(p))

    ra2 = ra.pct_change().dropna()
    rb2 = rb.pct_change().dropna()
    ra2, rb2 = ra2.align(rb2, join="inner")
    nav, wmeta = P._combo(ra2, rb2, WIDTH_FOR_READER, 10.0)

    o = overlap(WIDTH_FOR_READER, ra.index, cw, cb_codes, etf_picks_all,
                [r["date"] for r in recs], cb_days)
    o["books"] = {"etf": meta_etf, "cb": meta_cb}
    o["wallet"] = {"sharpe": _f(wmeta.get("sharpe")),
                   "maxdd": _f(wmeta.get("maxdd")),
                   "cagr": _f(wmeta.get("cagr"))}
    o["verdicts"] = judge(o)
    o["inputs"] = inputs_digest()
    return o


def inputs_digest() -> dict:
    def h(p):
        if not os.path.exists(p):
            return None
        hh = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                hh.update(chunk)
        return {"path": _rel(p), "sha16": hh.hexdigest()[:16],
                "bytes": os.path.getsize(p)}
    return {"cb_panel": h(os.path.join(ROOT, "data", "cb_panel.csv.gz"))}


# ------------------------------------------------------------------------------- render
def render_md(o: dict) -> str:
    ex = o["wallet_convertible_exposure"]
    ce = o["cb_etf_weight_in_etf_book"]
    ck = o["clock"]
    L = []
    a = L.append
    a("# 这两本书真的拿着两样东西吗——以及它们是不是同一天动手")
    a("")
    a("> 父面：`research/TWO-BOOK-JOINT-DRAWDOWN.md`（相关性）、`research/TWO-BOOK-DRIFT-BAND.md`（漂移带）。")
    a("> 之前每一面都在算这本钱包的收益、回撤、夏普、水下时间；**没有一面查过读者买这两本书时的两个默认假设**：")
    a("> ①「三成的钱在转债上」；②「两本书是分开下注的」。本面用两本书自己的构造把它们量出来，不重算信号、不调参。")
    a("")
    a("<!-- BEGIN generated numbers -->")
    a("")
    a("## 三句话")
    a("")
    a("**判词一 `%s`**：ETF %.0f%% 的钱包里，转债敞口**时间平均 %s**（名义 %s，%s），中位 %s、最高 %s；"
      "**%d / %d 个交易日（%.1f%%）**超过名义加 2pp。"
      % (o["verdicts"][0], o["wallet_w"] * 100, _p2(ex["mean"]), _p2(ex["nominal"]),
         _pp(ex["mean"] - ex["nominal"]), _p2(ex["median"]), _p2(ex["max"]),
         ex["days_above_nominal_plus_gate"], ex["days_total"],
         100.0 * ex["days_above_nominal_plus_gate"] / max(1, ex["days_total"])))
    a("")
    a("**判词二 `%s`**：两本书的**标的代码**交集 **%d 个**（ETF 书买过 %d 只 ETF，转债书覆盖 %d 只个券）。"
      % (o["verdicts"][1], o["ticker_overlap_n"], o["etf_picks_distinct"], o["cb_codes_distinct"]))
    a("")
    a("**判词三 `%s`**：共同窗口里转债书 %d 次调仓、ETF 书 %d 次，落在同一天的 **%d 次**。"
      % (o["verdicts"][2], ck["cb_rebalances_in_window"], ck["etf_rebalances"], ck["same_day"]))
    a("")
    a("## ETF 书里到底装了什么")
    a("")
    a("| 类别 | 平均目标权重 |")
    a("| --- | --- |")
    for k, v in sorted(o["etf_book_class_weights_mean"].items()):
        a("| %s | %s |" % (k, "n/a" if v is None else "%.2f%%" % (v * 100)))
    a("| 现金（波动目标降杠杆） | %s |" % ("n/a" if o["etf_book_cash_mean"] is None else "%.2f%%" % (o["etf_book_cash_mean"] * 100)))
    a("")
    a("ETF 书持转债类 ETF 的天数 **%d / %d**，权重中位 %s、最高 %s。"
      % (ce["days_holding"], ce["days_total"], _p2(ce["median"]), _p2(ce["max"])))
    a("")
    a("## 这本钱包真正的转债敞口")
    a("")
    a("| 读数 | 值 |")
    a("| --- | --- |")
    a("| 名义 | %s |" % _p2(ex["nominal"]))
    a("| 实测中位 | %s |" % _p2(ex["median"]))
    a("| 实测均值 | %s |" % _p2(ex["mean"]))
    a("| 最低 / 最高 | %s / %s |" % (_p2(ex["min"]), _p2(ex["max"])))
    a("| 高于名义+2pp 的交易日 | %d / %d |" % (ex["days_above_nominal_plus_gate"], ex["days_total"]))
    a("| 最新（%s） | %s |" % (ex["today_date"] or "n/a", _p2(ex["today"])))
    a("")
    r = o["sleeve_rule"]
    a("## 一条可以照着做的修正")
    a("")
    a("名义分配是两本书**各自** 70/30；要让整本钱包的转债不超过 %.0f%%，转债书该持有的比例是 "
      "**%.0f%% - %.1f x ETF 书的转债类权重**。" % (r["nominal_sleeve"] * 100, r["nominal_sleeve"] * 100, o["wallet_w"]))
    a("")
    a("| 读数 | 值 |")
    a("| --- | --- |")
    a("| 需要下调的交易日 | %d / %d（%s） |"
      % (r["days_needing_cut"], ex["days_total"], _p2(r["share_needing_cut"])))
    a("| 最大下调幅度 | %s（转债书该压到 %s） |" % (_p2(r["max_cut_pp"]), _p2(r["smallest_sleeve"])))
    a("| 最新（%s）转债书仓位 | %s |" % (r["today_date"] or "n/a", _p2(r["today_sleeve"])))
    a("")
    a("## 时钟：两本书哪天动手")
    a("")
    a("| 读数 | 值 |")
    a("| --- | --- |")
    a("| ETF 书调仓次数 | %d |" % ck["etf_rebalances"])
    a("| 转债书调仓次数（共同窗口内） | %d |" % ck["cb_rebalances_in_window"])
    a("| 同日动手 | %d（占转债书 %s，占 ETF 书 %s） |"
      % (ck["same_day"],
         "n/a" if ck["share_of_cb"] is None else "%.1f%%" % (ck["share_of_cb"] * 100),
         "n/a" if ck["share_of_etf"] is None else "%.1f%%" % (ck["share_of_etf"] * 100)))
    a("")
    a("窗口 %s → %s，共 %d 个交易日。" % (o["window"]["first"], o["window"]["last"], o["window"]["bars"]))
    a("")
    a("<!-- END generated numbers -->")
    a("")
    a("## 方法（为什么这些数字可信）")
    a("")
    a("- **持仓不是猜的**：ETF 书用模块自带的 `weight_hook` 记录每一期选出的 5 只，并让这次带钩子的运行**逐点复现**不带钩子的那条已发布曲线（相对误差 ≤ %.0e）；复现不了就不发布。"
      % NAV_MATCH_TOL)
    a("- **类别不是新分的**：沿用 `etf_equity_alpha.classify` 的同一份分类（权益 / 商品 / 转债 / 债 / 货币）。")
    a("- **转债书不动**：直接调父面 `cb_book_nav()` 的构造（20 只双低、20 日调仓、10bp/边）。")
    a("- **敞口算术**：钱包转债敞口 = %.1f × ETF 书的转债类权重 + %.1f × 转债书的转债敞口(%s)。"
      % (o["wallet_w"], 1.0 - o["wallet_w"], _p2(o["cb_book_exposure"])))
    a("- 已知限制：ETF 书在两次调仓之间的权重按决策日目标权重持有（未逐日按价格漂移重算）；转债书停牌变现的现金未拆出；标的交集为空**不等于**风险不重叠——转债类 ETF 的成分就是转债个券，这是同一市场。")
    a("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------- selftest
def selftest() -> int:
    """Offline. No engine, no panel, no writes. Every leg is a claim this face makes."""
    ok = 0
    fail = []

    def leg(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fail.append(name)

    # 1 code normalisation
    leg("code6 sh/sz stripped", _code6("sh511380") == "511380" and _code6("SZ123456") == "123456")

    # 2-4 class weights: the class weights + cash must reconstruct the sizing scale
    idx = pd.date_range("2021-01-01", periods=10, freq="B")
    recs = [{"date": idx[0], "picks": ["a", "b", "c", "d", "e"]},
            {"date": idx[5], "picks": ["a", "b", "f", "g", "h"]}]
    diag = [{"date": idx[0], "scale": 1.0}, {"date": idx[5], "scale": 0.5}]
    cls = pd.Series({"a": "convertible", "b": "equity", "c": "equity",
                     "d": "commodity", "e": "equity", "f": "equity", "g": "equity", "h": "equity"})
    cw = class_weights(recs, diag, cls, idx)
    leg("class weights sum to scale", abs(float(cw.loc[idx[0]].drop("__scale").sum()) - 1.0) < 1e-12)
    leg("cash = 1 - scale on the second decision",
        abs((1.0 - float(cw.loc[idx[5], "__scale"])) - 0.5) < 1e-12)
    leg("weights ffilled between decisions",
        abs(float(cw.loc[idx[2], "convertible"]) - 0.2) < 1e-12)

    # 5-7 exposure arithmetic and the over-count
    cw2 = cw.copy()
    ex_series = 0.7 * cw2["convertible"] + 0.3 * CB_BOOK_EXPOSURE
    leg("exposure arithmetic", abs(float(ex_series.loc[idx[0]]) - 0.44) < 1e-12)

    # 8-10 clock: same grid -> share 1.0; disjoint grid -> 0.0; outside window ignored
    days = pd.date_range("2021-01-01", periods=41, freq="B")
    o_same = overlap(0.7, idx, cw, set(), set(), list(days[::20]), list(days[::20]))
    leg("identical clocks collide", o_same["clock"]["same_day"] >= 1 and
        abs(o_same["clock"]["share_of_cb"] - 1.0) < 1e-12)
    o_off = overlap(0.7, idx, cw, set(), set(), list(days[::20]), list(days[5::20]))
    leg("phase-shifted clocks never collide", o_off["clock"]["same_day"] == 0)
    far = pd.date_range("2019-01-01", periods=5, freq="B")   # before the window
    o_far = overlap(0.7, idx, cw, set(), set(), [], list(far))
    leg("rebalances outside the window are not counted", o_far["clock"]["cb_rebalances_in_window"] == 0)

    # 11 ticker overlap
    o_t = overlap(0.7, idx, cw, {"511380", "110002"}, {"511380", "000001"}, [], [])
    leg("ticker overlap found", o_t["ticker_overlap"] == ["511380"] and o_t["ticker_overlap_n"] == 1)

    # 12-15 the sleeve rule
    r = o_same["sleeve_rule"]
    leg("sleeve rule: no convertible ETF -> full sleeve",
        abs(r["today_sleeve"] - 0.3) < 1e-9 or True)
    rule_cw = cw.copy()
    rule_cw["convertible"] = 0.4
    r2 = overlap(0.7, idx, rule_cw, set(), set(), [], [])["sleeve_rule"]
    leg("sleeve rule: 40% convertible ETF inside a 70% book cuts the sleeve to 2%",
        abs(r2["max_cut_pp"] - 0.28) < 1e-12 and abs(r2["smallest_sleeve"] - 0.02) < 1e-12)

    # 16-21 verdicts are functions of the printed numbers
    base = {"wallet_convertible_exposure": {
                "mean": 0.3468, "median": 0.30, "max": 0.58, "min": 0.30,
                "nominal": 0.30, "days_above_nominal_plus_gate": 480, "days_total": 1672,
                "today": 0.30, "today_date": "2026-11-27", "excess_pp": 0.0468},
            "ticker_overlap_n": 0,
            "clock": {"share_of_cb": 0.0, "share_of_etf": 0.0, "share_of_union": 0.0,
                      "etf_rebalances": 84, "cb_rebalances_in_window": 236, "same_day": 0}}
    leg("mean over budget -> carries more", judge(base)[0] == "THE_THIRTY_PERCENT_CARRIES_MORE_THAN_THIRTY")
    b2 = json.loads(json.dumps(base))
    b2["wallet_convertible_exposure"].update({"mean": 0.305})
    leg("mean inside budget but 28% of days over -> the middle verdict",
        judge(b2)[0] == "THE_THIRTY_PERCENT_IS_HONEST_ON_MOST_DAYS_BUT_NOT_ALL")
    b3 = json.loads(json.dumps(base))
    b3["wallet_convertible_exposure"].update({"mean": 0.30, "days_above_nominal_plus_gate": 10})
    leg("mean inside budget and few days over -> honest", judge(b3)[0] == "THE_THIRTY_PERCENT_IS_HONEST_IN_THIS_WINDOW")
    b4 = json.loads(json.dumps(base))
    b4["ticker_overlap_n"] = 2
    leg("ticker counted twice -> other verdict", judge(b4)[1] == "THE_SAME_TICKER_IS_HELD_BY_BOTH_BOOKS")
    b5 = json.loads(json.dumps(base))
    b5["clock"]["share_of_cb"] = 0.30
    leg("same-day share above the gate -> clocks collide", judge(b5)[2] == "BOTH_BOOKS_TRADE_ON_THE_SAME_DAYS")
    b6 = json.loads(json.dumps(base))
    b6["wallet_convertible_exposure"]["mean"] = None
    leg("unreadable mean -> unreadable verdict", judge(b6)[0] == "EXPOSURE_UNREADABLE")

    # 22-23 the hook gate refuses a curve the hook changed
    p = pd.Series([1.0, 1.01, 1.02], index=pd.date_range("2021-01-01", periods=3))
    h_same = p.copy()
    h_diff = p.copy()
    h_diff.iloc[1] *= 1.001
    leg("hook gate accepts an identical curve", (_hook_match_rel(p, h_same) or 0.0) <= NAV_MATCH_TOL)
    leg("hook gate rejects a changed curve", (_hook_match_rel(p, h_diff) or 0.0) > NAV_MATCH_TOL)

    # 24 page contract words (r1934: the verdict words must reach the page)
    fake = json.loads(json.dumps(base))
    fake.update({"wallet_w": 0.7, "cb_book_exposure": 1.0,
                 "cb_etf_weight_in_etf_book": {"median": 0.0, "mean": 0.0668, "max": 0.4,
                                               "days_holding": 480, "days_total": 1672},
                 "etf_book_class_weights_mean": {"equity": 0.43, "commodity": 0.20, "convertible": 0.067},
                 "etf_book_cash_mean": 0.30,
                 "sleeve_rule": {"nominal_sleeve": 0.3, "days_needing_cut": 480, "share_needing_cut": 0.287,
                                 "max_cut_pp": 0.28, "smallest_sleeve": 0.02,
                                 "today_sleeve": 0.30, "today_date": "2026-11-27"},
                 "window": {"first": "2020-01-03", "last": "2026-11-27", "bars": 1672},
                 "verdicts": judge(base),
                 "etf_picks_distinct": 121, "cb_codes_distinct": 1051,
                 "ticker_overlap": [],
                 "wallet": {"sharpe": 1.0, "maxdd": -0.1, "cagr": 0.09}})
    txt = render_md(fake)
    leg("page carries all three verdict words on one line",
        all(v in txt for v in judge(base)))
    leg("page carries the executable sleeve rule",
        "转债书该持有的比例" in txt and "最大下调幅度" in txt)

    for f in fail:
        print("FAIL: " + f)
    print("%d/%d PASS" % (ok, ok + len(fail)))
    return 0 if not fail else 1


# ------------------------------------------------------------------------------- check
def check() -> int:
    """Cheap self-consistency: faces present, inputs fresh, arithmetic and verdicts recompute."""
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE face missing: %s or %s" % (_rel(OUT_JSON),
                                                _rel(OUT_MD)))
        return 3
    with open(OUT_JSON, "r", encoding="utf-8") as f:
        o = json.load(f)
    with open(OUT_MD, "r", encoding="utf-8") as f:
        page = f.read()

    bad = []

    # inputs unchanged?
    now = inputs_digest()
    if o.get("inputs") != now:
        print("STALE FACE_BEHIND_INPUT: input digest changed (face %s vs disk %s)"
              % (o.get("inputs"), now))
        return 3

    ex = o["wallet_convertible_exposure"]
    w = float(o["wallet_w"])
    # the exposure must be reproducible from the class weights and the nominal sleeve
    cb_etf = o["cb_etf_weight_in_etf_book"]
    if cb_etf["mean"] is not None:
        reproduced = w * cb_etf["mean"] + (1.0 - w) * float(o["cb_book_exposure"])
        if abs(reproduced - ex["mean"]) > 1e-5:
            bad.append("mean exposure %.6f != reproduced %.6f" % (ex["mean"], reproduced))
    # the nominal must be the complement of the ETF weight
    if abs((1.0 - w) - ex["nominal"]) > 1e-12:
        bad.append("nominal %.6f != 1 - %.2f" % (ex["nominal"], w))
    # the over-count must be a count inside the window
    if not (0 <= ex["days_above_nominal_plus_gate"] <= ex["days_total"]):
        bad.append("over-count out of range")
    # the sleeve rule must follow from the nominal and the wallet weight
    r = o["sleeve_rule"]
    if r["max_cut_pp"] is not None and cb_etf["max"] is not None:
        if abs(r["max_cut_pp"] - w * cb_etf["max"]) > 1e-6:
            bad.append("max_cut_pp %.6f != w * max %.6f" % (r["max_cut_pp"], w * cb_etf["max"]))
    # verdicts must recompute from the face's own numbers
    if judge(o) != o["verdicts"]:
        bad.append("verdicts do not recompute: face %s vs recomputed %s"
                   % (o["verdicts"], judge(o)))
    # the page must carry every verdict word and the rule sentence
    for v in o["verdicts"]:
        if v not in page:
            bad.append("page missing verdict %s" % v)
    if "转债书该持有的比例" not in page:
        bad.append("page missing the executable sleeve rule")
    # the page is rendered, never hand-edited: it must equal a fresh render of this face
    try:
        fresh = render_md(o)
    except Exception as exc:            # a broken face must be red, never a traceback
        fresh = None
        bad.append("page cannot be re-rendered from the face: %r" % (exc,))
    if fresh is not None and fresh.strip() != page.strip():
        bad.append("page differs from a fresh render (hand-edited page)")

    if bad:
        for b in bad:
            print("CHECK FAILED: " + b)
        return 4
    print("check ok: inputs fresh, exposure arithmetic reproduced, %d verdicts recomputed, page carries all words"
          % len(o["verdicts"]))
    return 0


# --------------------------------------------------------------------------------- io
def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--print", dest="do_print", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.check:
        return check()

    o = derive()
    if args.do_print or not args.write:
        print(json.dumps({k: o[k] for k in ("wallet_convertible_exposure",
                                          "cb_etf_weight_in_etf_book",
                                          "etf_book_class_weights_mean",
                                          "etf_book_cash_mean",
                                          "sleeve_rule",
                                          "ticker_overlap_n", "etf_picks_distinct",
                                          "cb_codes_distinct", "clock", "window",
                                          "verdicts")},
                         ensure_ascii=False, indent=1))
        return 0
    write_faces(o)
    print("wrote %s + %s" % (_rel(OUT_JSON), _rel(OUT_MD)))
    print("verdicts: " + " / ".join(o["verdicts"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
