"""cb_book_return_ladder.py -- where does the double-low book's money come from?

WHY THIS FACE EXISTS
  r2278-r2284 counted prints, exits, instruments, sizes.  None of them moved a
  single yuan into a *reason*.  The published book compounds 7.42%/yr over 19.4
  years; a holder is entitled to ask which of two very different things paid:

    (a) the stocks under the bonds went up        -> carry/equity beta, repeatable
    (b) the bonds became more expensive            -> a valuation re-rating,
                                                      i.e. the crowd paying more
                                                      for the same conversion value

  The panel answers this exactly, because it carries the three numbers that are
  not independent of each other:

      close  ==  conv_value  x  (1 + conv_premium / 100)

  Checked on every one of the 788,085 panel rows that carry both fields, the
  largest deviation from that identity is 6.1e-12.  So each price move splits
  into a conversion-value leg, a premium leg, and the cross term between them --
  and the three parts add up to the book's own return with no residual.

WHAT IS MEASURED
  The engine is replayed exactly as `cb_dual_low._backtest` runs it (same grid,
  same weights, same delisting-by-last-print, same cost on turnover), and the
  replay's equity curve is asserted against the engine's to 1e-12.  On top of
  that replay each held name-day is split:

      r  =  p_t/p_{t-1} - 1  =  r_cv + r_q + r_cv*r_q     (q = 1+premium/100)

  weighted by the position's share of the book the day before.  Name-days where
  the panel carries no conv_value / conv_premium are NOT filled with zero: they
  are counted and their own return goes into an `undecodable` bucket, so the
  parts still sum to the book (a zero-fill would quietly move their money into
  the equity leg).

  Three books, all on the published grid (n_hold=20, rebal=20, phase 0):
    A  as published, 10bp/side  -- must reproduce results/cb_dual_low.json phase 0
    B  same book, 0bp          -- the gross ladder, so the cost is a visible part
    C  the whole eligible pool equal weight, 0bp -- the same ladder with no
       selection, which is what tells the reader whether a premium leg is the
       book's own doing or the market's.

WHAT IS *NOT* MEASURED (printed, not left to the reader)
  * conv_premium is the panel's own print of (close/conv_value - 1); this face
    does not re-derive the underlying stock price, so it says nothing about
    whether the premium is "fair".
  * no coupon accrual is in the price series: the premium leg is a price effect,
    not carry; a bond that pays interest still shows it in close only on the
    ex-coupon drop.  Coupon income is therefore NOT in any part of this ladder.
  * one band, one cost cell, phase 0, one sizing; the grid is not swept.
  * the panel has no volume/amount: everything here is print space.
"""
from __future__ import absolute_import

import argparse
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
RESULT_JSON = os.path.join(ROOT, "results", "cb_book_return_ladder.json")
DOC_MD = os.path.join(ROOT, "research", "CB-BOOK-RETURN-LADDER.md")

# the published cell this face must reproduce (results/cb_dual_low.json phases[0])
PUBLISHED_CAGR = 0.07420217603337487
PUBLISHED_SHARPE = 0.7639846764940392

N_HOLD = 20
REBAL = 20
COST_BP = 10.0
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0

EXACT_TOL = 1e-12          # replay equity vs engine equity
PARTS_TOL = 1e-9           # sum of parts vs the book's own return
IDENTITY_TOL = 1e-6        # close == conv_value * (1+premium/100)

# frozen before the first run: what "this leg paid" means on this face
LADDER_SHARE = 0.60
PART_KEYS = ("equity", "premium", "cross", "undecodable", "cost")

V_PREMIUM = "THE_MONEY_COMES_FROM_A_RICHER_CONVERTIBLE_VALUATION"
V_EQUITY = "THE_MONEY_COMES_FROM_THE_STOCKS_UNDER_THE_BONDS"
V_BOTH = "BOTH_LEGS_PAY_ROUGH_PARTS"


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.basename(p)


def _pos(x):
    """A usable positive float.  NaN is *missing*, not a number (r2285 selftest)."""
    if x is None:
        return False
    try:
        if x != x:
            return False
        return float(x) > 0.0
    except (TypeError, ValueError):
        return False


def _digest(path):
    import hashlib
    st = os.stat(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"bytes_bytes": int(st.st_size), "mtime": int(st.st_mtime),
            "sha256_12": h.hexdigest()[:12]}


def identity_census(panel):
    """The arithmetic this whole face rests on, measured on the real panel."""
    import numpy as np
    m = panel.dropna(subset=["conv_value", "conv_premium"]).copy()
    m = m[(m["conv_value"] > 0)]
    q = 1.0 + m["conv_premium"] / 100.0
    m = m[q > 0]
    q = q[q > 0]
    dev = (m["close"] / (m["conv_value"] * q) - 1.0).abs()
    return {
        "rows_panel": int(len(panel)),
        "rows_with_both": int(len(m)),
        "rows_missing_conv_value_or_premium": int(len(panel) - len(panel.dropna(subset=["conv_value", "conv_premium"]))),
        "max_abs_dev": float(dev.max()) if len(dev) else 0.0,
        "rows_beyond_tol": int((dev > IDENTITY_TOL).sum()),
        "tolerance": IDENTITY_TOL,
        "ok": bool(len(dev) and float(dev.max()) <= IDENTITY_TOL),
    }


def _pieces(panel):
    """(price, conv_value, q) maps by date, plus the engine's own bookkeeping."""
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    price = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}
    cv = {d: dict(zip(g["code"], g["conv_value"])) for d, g in by_date.items()}
    q = {d: dict(zip(g["code"], (1.0 + g["conv_premium"] / 100.0)))
         for d, g in by_date.items()}
    last_seen = panel.groupby("code")["date"].max().to_dict()
    return dates, by_date, price, cv, q, last_seen


def decompose(panel, *, cost_bp=COST_BP, bench=False,
              n_hold=N_HOLD, rebal=REBAL, phase=0,
              min_price=MIN_PRICE, max_price=MAX_PRICE,
              itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM):
    """Replay the published engine and split every name-day into the ladder.

    The loop is a line-by-line mirror of `cb_dual_low._backtest` (valuation ->
    delisting-to-cash -> rebalance with cost); the only additions are the parts.
    A 1e-12 assertion against the engine's own equity curve is what keeps this
    from drifting away from the book it claims to explain.
    """
    import cb_dual_low as cb
    import numpy as np

    dates, by_date, price, cv, q, last_seen = _pieces(panel)

    cash = 1.0
    holdings = {}
    equity = []
    parts = {k: [] for k in PART_KEYS}
    part_total = []
    undecodable_days = []
    pending_cost = 0.0
    turnover_sum = 0.0
    n_rebal = 0

    for i, d in enumerate(dates):
        px = price.get(d, {})
        prev_total = equity[-1] if equity else None
        prev_hold = dict(holdings)
        prev_px = price.get(dates[i - 1], {}) if i > 0 else {}

        # -- parts for this bar, on yesterday's weights (nothing else moved money)
        if i > 0 and prev_total and prev_total > 0:
            p_eq = p_prem = p_cross = p_und = 0.0
            n_und = 0
            for code, val in prev_hold.items():
                if val <= 0 or code not in px or code not in prev_px:
                    continue
                p0, p1 = prev_px[code], px[code]
                if not (_pos(p0) and _pos(p1)):
                    continue
                w = val / prev_total
                r_tot = p1 / p0 - 1.0
                c0, c1 = cv.get(dates[i - 1], {}).get(code), cv.get(d, {}).get(code)
                q0, q1 = q.get(dates[i - 1], {}).get(code), q.get(d, {}).get(code)
                if not (_pos(c0) and _pos(c1) and _pos(q0) and _pos(q1)):
                    p_und += w * r_tot          # never zero-filled
                    n_und += 1
                    continue
                r_cv = c1 / c0 - 1.0
                r_q = q1 / q0 - 1.0
                got = (1.0 + r_cv) * (1.0 + r_q) - 1.0
                if abs(got - r_tot) > 1e-6:
                    # identity broken on this row: treat as undecodable, never guess
                    p_und += w * r_tot
                    n_und += 1
                    continue
                p_eq += w * r_cv
                p_prem += w * r_q
                p_cross += w * r_cv * r_q
            p_cost = -pending_cost / prev_total if pending_cost else 0.0
            pending_cost = 0.0
            parts["equity"].append(p_eq)
            parts["premium"].append(p_prem)
            parts["cross"].append(p_cross)
            parts["undecodable"].append(p_und)
            parts["cost"].append(p_cost)
            part_total.append(p_eq + p_prem + p_cross + p_und + p_cost)
            if n_und:
                undecodable_days.append({"bar": str(d.date()), "name_days": int(n_und)})
        else:
            for k in PART_KEYS:
                parts[k].append(0.0)
            part_total.append(0.0)

        # -- valuation (mirror of the engine)
        new_h = {}
        for code, val in holdings.items():
            if code in px:
                new_h[code] = val
            else:
                if last_seen.get(code) == dates[max(0, i - 1)]:
                    cash += val
                else:
                    new_h[code] = val
        holdings = new_h
        if i > 0:
            for code in list(holdings.keys()):
                if code in px and code in prev_px and prev_px[code] > 0:
                    holdings[code] *= px[code] / prev_px[code]
        total = cash + sum(holdings.values())
        equity.append(total)

        # -- rebalance (mirror of the engine)
        if i == 0 or ((i - 1 - phase) % rebal != 0) or (i - 1) >= len(dates):
            continue
        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = cb._eligible(day_df, min_price, max_price, None, itm_price, itm_premium)
        if len(pool) < n_hold:
            continue
        if bench:
            picks = list(pool["code"])
        else:
            pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
            picks = list(pool.nsmallest(n_hold, "score")["code"])
        w = 1.0 / len(picks)
        target = {c: total * w for c in picks if c in px and px[c] > 0}
        if not target:
            continue
        cur = dict(holdings)
        delta = 0.0
        for code in set(target) | set(cur):
            if code not in px:
                continue
            delta += abs(target.get(code, 0.0) - cur.get(code, 0.0))
        cost = delta * cost_bp / 10000.0
        turnover_sum += delta / max(total, 1e-9)
        n_rebal += 1
        new_hold = {}
        for code, v in cur.items():
            if code not in target and code in px:
                cash += v
            else:
                new_hold[code] = v
        for code, tgt in target.items():
            have = new_hold.get(code, 0.0)
            diff = tgt - have
            if diff > 0:
                cash -= diff
            else:
                cash += -diff
            new_hold[code] = tgt
        cash -= cost
        pending_cost += cost
        holdings = new_hold

    m = cb._metrics(equity, dates)
    m.update({
        "cost_bp": cost_bp, "bench": bool(bench), "n_hold": n_hold,
        "rebal": rebal, "phase": phase,
        "avg_turnover_per_rebal": (turnover_sum / n_rebal) if n_rebal else None,
        "rebalances": n_rebal,
    })
    eq = [float(x) for x in equity]
    r = [eq[i] / eq[i - 1] - 1.0 for i in range(1, len(eq))]
    return {
        "metrics": m,
        "equity": eq,
        "dates": [str(x.date()) for x in dates],
        "parts": {k: [float(x) for x in v] for k, v in parts.items()},
        "parts_sum": float(sum(part_total)),
        "returns_sum": float(sum(r)),
        "vol_drag": (eq[-1] / eq[0] - 1.0) - float(sum(r)),
        "undecodable_days": undecodable_days,
        "undecodable_name_days": int(sum(x["name_days"] for x in undecodable_days)),
    }


def shares(parts):
    """Each leg's fraction of the book's own arithmetic return (signed)."""
    tot = sum(parts[k] for k in PART_KEYS)
    if abs(tot) < 1e-12:
        return {k: None for k in PART_KEYS}
    return {k: (parts[k] / tot) for k in PART_KEYS}


def verdict_of(book_parts):
    """Frozen words.  Reads only the ladder it is handed.

    A leg can only be *named* when it is the ONE leg above the threshold: with a
    large negative cross term both legs can clear LADDER_SHARE at once (r2285
    first run: equity 0.807, premium 1.023), and naming whichever one is tested
    first would be a coin toss dressed up as a finding.
    """
    s = shares(book_parts)
    eq, pr = s.get("equity"), s.get("premium")
    if eq is None or pr is None:
        return V_BOTH
    eq_up = eq >= LADDER_SHARE
    pr_up = pr >= LADDER_SHARE
    if eq_up and pr_up:
        return V_BOTH
    if pr_up:
        return V_PREMIUM
    if eq_up:
        return V_EQUITY
    return V_BOTH


def by_year(decomp):
    """Same parts, cut by the calendar year of the bar they were earned on."""
    dates = decomp["dates"]
    out = {}
    for i, d in enumerate(dates):
        y = d[:4]
        row = out.setdefault(y, {"book_return": 0.0, "equity": 0.0, "premium": 0.0,
                                 "cross": 0.0, "undecodable": 0.0, "cost": 0.0})
        row["book_return"] += decomp["parts"]["equity"][i] + decomp["parts"]["premium"][i] \
            + decomp["parts"]["cross"][i] + decomp["parts"]["undecodable"][i] \
            + decomp["parts"]["cost"][i]
        for k in ("equity", "premium", "cross", "undecodable", "cost"):
            row[k] += decomp["parts"][k][i]
    return {y: {k: float(v) for k, v in row.items()} for y, row in sorted(out.items())}


# ------------------------------------------------------------------ build

def build(panel=None, panel_path=PANEL_PATH, published=(PUBLISHED_CAGR, PUBLISHED_SHARPE),
          n_hold=N_HOLD, rebal=REBAL):
    import cb_dual_low as cb

    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        panel["date"].min().date(), panel["date"].max().date()), flush=True)

    ident = identity_census(panel)
    print("[run] identity close==cv*(1+prem): rows=%d max_dev=%.2e beyond_tol=%d"
          % (ident["rows_with_both"], ident["max_abs_dev"], ident["rows_beyond_tol"]),
          flush=True)

    books = {}
    for key, kw in (("as_published", dict(cost_bp=COST_BP, bench=False)),
                    ("gross", dict(cost_bp=0.0, bench=False)),
                    ("universe_gross", dict(cost_bp=0.0, bench=True))):
        d = decompose(panel, n_hold=n_hold, rebal=rebal, **kw)
        eng_m, eng_eq, _ = cb._backtest(panel, n_hold=n_hold, rebal=rebal, phase=0,
                                        cost_bp=kw["cost_bp"], min_price=MIN_PRICE,
                                        max_price=MAX_PRICE, max_premium=None,
                                        itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM,
                                        bench=kw["bench"])
        dev = max(abs(a - b) for a, b in zip(eng_eq, d["equity"]))
        residual = d["parts_sum"] - d["returns_sum"]
        books[key] = {
            "metrics": d["metrics"],
            "parts": {k: v_sum(d["parts"][k]) for k in PART_KEYS},
            "shares": shares({k: v_sum(d["parts"][k]) for k in PART_KEYS}),
            "parts_sum": d["parts_sum"],
            "returns_sum": d["returns_sum"],
            "compounded": (d["equity"][-1] / d["equity"][0] - 1.0),
            "vol_drag": d["vol_drag"],
            "undecodable_name_days": d["undecodable_name_days"],
            "undecodable_days": d["undecodable_days"][:20],
            "engine_match_max_dev": float(dev),
            "parts_residual": float(residual),
            "by_year": by_year(d),
        }
        print("[run] %-15s cagr=%.9f sharpe=%.6f engine_dev=%.1e residual=%.1e und=%d"
              % (key, d["metrics"]["cagr"], d["metrics"]["sharpe"], dev, residual,
                 d["undecodable_name_days"]), flush=True)

    a = books["as_published"]
    if published is None:
        ctrl = {"ok": True, "synthetic": True,
                "why": "synthetic panel -- the published cell is a real-panel fact"}
    else:
        ctrl_ok = (abs(a["metrics"]["cagr"] - published[0]) <= EXACT_TOL
                   and abs(a["metrics"]["sharpe"] - published[1]) <= 1e-12)
        ctrl = {"want_cagr": published[0], "got_cagr": a["metrics"]["cagr"],
                "want_sharpe": published[1], "got_sharpe": a["metrics"]["sharpe"],
                "ok": bool(ctrl_ok)}

    out = {
        "face": "cb_book_return_ladder",
        "generated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(panel["date"].max().date()),
        "data": {
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min().date()),
            "last_bar": str(panel["date"].max().date()),
            "panel": _digest(panel_path) if os.path.exists(panel_path) else None,
            "panel_path": _rel(panel_path),
        },
        "identity": ident,
        "rule": {
            "book": "双低 = close + conv_premium(%), n_hold=20, rebal=20, phase=0",
            "band": [MIN_PRICE, MAX_PRICE],
            "itm_filter": [ITM_PRICE, ITM_PREMIUM],
            "split": "r = (1+r_cv)(1+r_q) - 1 = r_cv + r_q + r_cv*r_q, q = 1 + conv_premium/100",
            "weights": "position value / book value on the bar before the move",
            "cost": "charged to the day after the rebalance that incurred it",
        },
        "books": books,
        "verdict": verdict_of({k: books["as_published"]["parts"][k] for k in PART_KEYS}),
        "verdict_frozen_at": "before the first run (LADDER_SHARE=0.60)",
        "controls": {
            "published_cell": ctrl,
            "engine_match": {k: books[k]["engine_match_max_dev"] for k in books},
            "parts_residual": {k: books[k]["parts_residual"] for k in books},
        },
    }
    return out


def v_sum(xs):
    return float(sum(xs))


# ------------------------------------------------------------------ md

def write_md(out, path=DOC_MD):
    b = out["books"]
    a, g, u = b["as_published"], b["gross"], b["universe_gross"]
    pa, pg, pu = a["parts"], g["parts"], u["parts"]
    sa = a["shares"]
    ident = out["identity"]
    L = []
    L.append("# 转债双低这本书赚的钱，多少是股涨的、多少是转债自己变贵的\n")
    L.append("证据截止 `%s`　生成 `%s`\n" % (out["evidence_cutoff"], out["generated_at"]))
    L.append("## 一句话\n")
    if out["verdict"] == V_PREMIUM:
        L.append("这本书的算术收益里，**转股溢价那一腿**单独过线：%+.1fpp（占净值 %.1f%%），"
                 "股腿 %+.1fpp（%.1f%%）、交叉 %+.1fpp——钱主要是同一份转股价值被市场标得更贵。\n"
                 % (pa["premium"] * 100, 100 * (sa.get("premium") or 0),
                    pa["equity"] * 100, 100 * (sa.get("equity") or 0), pa["cross"] * 100))
    elif out["verdict"] == V_EQUITY:
        L.append("这本书的算术收益里，**底下的股票那一腿**单独过线：%+.1fpp（占净值 %.1f%%），"
                 "溢价腿 %+.1fpp（%.1f%%）、交叉 %+.1fpp——选券买到的是股票的方向。\n"
                 % (pa["equity"] * 100, 100 * (sa.get("equity") or 0),
                    pa["premium"] * 100, 100 * (sa.get("premium") or 0), pa["cross"] * 100))
    else:
        L.append("**没有一条腿能单独认领这本书的年化**：股腿 %+.1fpp、转股溢价腿 %+.1fpp、"
                 "交叉项 %+.1fpp、成本 %+.1fpp，净值 %+.1fpp——两条腿都很大、而且被交叉项抵掉一大截。"
                 "\n" % (pa["equity"] * 100, pa["premium"] * 100, pa["cross"] * 100,
                        pa["cost"] * 100, a["parts_sum"] * 100))
        L.append("\n真正分开它的是**和全池比**：全池等权把 %+.0fpp 赚在股票腿、只 %+.0fpp 赚在溢价腿；"
                 "这本书把股票腿砍到 %+.0fpp，把溢价腿抬到 %+.0fpp（差 %+.0fpp / %+.0fpp）。"
                 "换句话说，双低筛出来的不是「会涨的股票」，是「便宜的估值」——它是一笔**估值交易**，"
                 "不是一笔**选股交易**。\n"
                 % (pu["equity"] * 100, pu["premium"] * 100, pa["equity"] * 100,
                    pa["premium"] * 100, (pa["equity"] - pu["equity"]) * 100,
                    (pa["premium"] - pu["premium"]) * 100))

    L.append("\n## 0. 这张面靠的那条算术\n")
    L.append("面板里三列不是独立的：`close == conv_value x (1 + conv_premium/100)`。"
             "带了这两个字段的 **%d** 行里，最大偏离 **%.1e**（容差 %.0e），越界 **%d** 行。"
             "缺字段 %d 行（%.2f%%）——这些行不做 0 填充，单列进「不可分解」桶。\n"
             % (ident["rows_with_both"], ident["max_abs_dev"], ident["tolerance"],
                ident["rows_beyond_tol"], ident["rows_missing_conv_value_or_premium"],
                100.0 * ident["rows_missing_conv_value_or_premium"] / max(ident["rows_panel"], 1)))

    L.append("\n## 1. 三本书，同一把梯子\n")
    L.append("同带（80~200、剔深实值）、同 20 名、同 20 日网格、相位 0；A 是已发布的那本，"
             "B 把成本关掉看毛收益，C 是全池等权（不做选股）的毛收益。\n")
    L.append("| 书 | 年化 | 夏普 | 最大回撤 | 毛合计(算术) | 复利合计 | 波动拖累 |")
    L.append("|---|---|---|---|---|---|---|")
    for k, lab in (("as_published", "A 照发布 10bp"), ("gross", "B 同书 0bp"),
                   ("universe_gross", "C 全池等权 0bp")):
        m = b[k]["metrics"]
        L.append("| %s | %.2f%% | %.3f | %.2f%% | %.1fpp | %.1fpp | %.1fpp |"
                 % (lab, m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100,
                    b[k]["parts_sum"] * 100, b[k]["compounded"] * 100,
                    b[k]["vol_drag"] * 100))
    L.append("\n控制腿：A 复现已发布格 `phase 0` 年化 %.9f（要求 %.9f，差 %.1e）；"
             "三本书的回放净值与引擎逐 bar 最大差 %.1e；分解各部分之和与书自身收益之和的残差 %.1e。\n"
             % (a["metrics"]["cagr"], PUBLISHED_CAGR,
                abs(a["metrics"]["cagr"] - PUBLISHED_CAGR),
                max(b[k]["engine_match_max_dev"] for k in b),
                max(abs(b[k]["parts_residual"]) for k in b)))

    L.append("\n## 2. 梯子（pp，算术口径）\n")
    L.append("| 书 | 股腿(cv) | 转股溢价腿(q) | 交叉项 | 不可分解 | 成本 | 合计 |")
    L.append("|---|---|---|---|---|---|---|")
    for k, lab in (("as_published", "A 照发布 10bp"), ("gross", "B 同书 0bp"),
                   ("universe_gross", "C 全池等权 0bp")):
        p = b[k]["parts"]
        L.append("| %s | %+.1f | %+.1f | %+.1f | %+.1f | %+.1f | %.1f |"
                 % (lab, p["equity"] * 100, p["premium"] * 100, p["cross"] * 100,
                    p["undecodable"] * 100, p["cost"] * 100, b[k]["parts_sum"] * 100))

    L.append("\n## 3. 选股买到的是什么（这本书 vs 全池）\n")
    L.append("C 列把「不做选股」的同一把梯子摆在旁边，两列一减才是这本书自己的东西。\n")
    L.append("| 腿 | A 这本书 (10bp) | C 全池等权 (0bp) | A − C |")
    L.append("|---|---|---|---|")
    for leg in ("equity", "premium", "cross", "undecodable", "cost"):
        L.append("| %s | %+.1fpp | %+.1fpp | %+.1fpp |"
                 % (leg, pa[leg] * 100, pu[leg] * 100, (pa[leg] - pu[leg]) * 100))

    L.append("\n## 4. 逐年（A 照发布 10bp，pp）\n")
    L.append("| 年 | 这本书 | 股腿 | 溢价腿 | 交叉 | 不可分解 | 成本 |")
    L.append("|---|---|---|---|---|---|---|")
    for y, row in a["by_year"].items():
        L.append("| %s | %+.1f | %+.1f | %+.1f | %+.1f | %+.1f | %+.1f |"
                 % (y, row["book_return"] * 100, row["equity"] * 100,
                    row["premium"] * 100, row["cross"] * 100,
                    row["undecodable"] * 100, row["cost"] * 100))

    L.append("\n## 5. 没测到的（写出来，不留给读者猜）\n")
    L.append("* 溢价腿是**价格效应**，不是 carry：票息不在任何一腿里（只在除息日的价格里出现一次）。")
    L.append("* 不重新推导正股价格，所以这里没有一个字说溢价「合理」或「贵」。")
    L.append("* 一个价格带、一档成本、相位 0、一种选券法；网格没扫。")
    L.append("* 面板无成交量/成交额：全是印刷价空间，不是成交价空间。")
    L.append("* 缺失字段的名字（%d 个名字-日）单列进不可分解桶——把它们的收益塞进股腿会让股腿虚高。"
             % a["undecodable_name_days"])
    txt = "\n".join(L) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    return path


# ------------------------------------------------------------------ check

def check(path=RESULT_JSON, panel_path=PANEL_PATH):
    """Two kinds of red, two words (r1850/r1934 contract)."""
    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with open(path, encoding="utf-8") as f:
        out = json.load(f)

    if os.path.exists(panel_path):
        cur = _digest(panel_path)
        was = (out.get("data") or {}).get("panel") or {}
        if was.get("bytes_bytes") != cur["bytes_bytes"] or was.get("mtime") != cur["mtime"]:
            print("STALE panel bytes/mtime moved since the face was written: %s -> %s"
                  % (was.get("bytes_bytes"), cur["bytes_bytes"]))
            return 3

    bad = []
    books = out.get("books") or {}
    for k in ("as_published", "gross", "universe_gross"):
        if k not in books:
            bad.append("book %s missing" % k)
    if not bad:
        for k, bk in books.items():
            ps = sum(float(bk["parts"][leg]) for leg in PART_KEYS)
            if abs(ps - float(bk["parts_sum"])) > 1e-9:
                bad.append("%s: parts do not sum to parts_sum (%.9f != %.9f)"
                           % (k, ps, float(bk["parts_sum"])))
            if abs(float(bk["parts_residual"])) > PARTS_TOL:
                bad.append("%s: parts residual %.3e beyond %.0e"
                           % (k, float(bk["parts_residual"]), PARTS_TOL))
            if float(bk["engine_match_max_dev"]) > EXACT_TOL:
                bad.append("%s: replay does not match the engine (%.3e)"
                           % (k, float(bk["engine_match_max_dev"])))
            if k == "as_published":
                want = verdict_of({leg: float(bk["parts"][leg]) for leg in PART_KEYS})
                if want != out.get("verdict"):
                    bad.append("%s: verdict %r does not follow from its ladder (%s)"
                               % (k, out.get("verdict"), want))
        ctrl = (out.get("controls") or {}).get("published_cell") or {}
        if not ctrl.get("ok"):
            bad.append("as-published arm does not reproduce the published cell: %r" % (ctrl,))
        # the mirrors in `controls` must be the same numbers the books carry (r2217)
        mirrors = out.get("controls") or {}
        for key, field in (("engine_match", "engine_match_max_dev"),
                           ("parts_residual", "parts_residual")):
            got = mirrors.get(key) or {}
            for k, bk in books.items():
                if k not in got:
                    bad.append("controls.%s has no entry for %s" % (key, k))
                elif abs(float(got[k]) - float(bk[field])) > 1e-15:
                    bad.append("controls.%s[%s]=%r is not the book's own %s=%r"
                               % (key, k, got[k], field, bk[field]))
        ident = out.get("identity") or {}
        if not ident.get("ok"):
            bad.append("panel identity close==cv*(1+prem) does not hold: %r"
                       % (ident.get("max_abs_dev"),))

    if bad:
        print("CHECK FAILED " + " | ".join(bad[:4]))
        return 3
    a = books["as_published"]
    print("OK verdict=%s equity_share=%.3f premium_share=%.3f cagr=%.9f"
          % (out["verdict"], a["shares"]["equity"] or 0.0,
             a["shares"]["premium"] or 0.0, a["metrics"]["cagr"]))
    return 0


# ------------------------------------------------------------------ selftest

def _synth_panel(rows):
    import pandas as pd
    df = pd.DataFrame(rows, columns=["date", "code", "close", "conv_value",
                                     "pure_bond_value", "conv_premium",
                                     "pure_bond_premium", "swap_price", "name"])
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values(["date", "code"]).reset_index(drop=True)


def _row(d, code, cv, prem, name="T"):
    close = cv * (1.0 + prem / 100.0)
    return (d, code, close, cv, cv * 0.9, prem, 0.0, 10.0, name)


def selftest():
    """Offline.  Every leg that matters is asked to fail first."""
    import cb_dual_low as cb
    ok = 0
    fail = []

    def leg(name, cond, extra=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s" % name)
        else:
            fail.append(name)
            print("  FAIL %s %s" % (name, extra))

    # -- 1. identity census: a panel whose premium contradicts its own close
    clean = _synth_panel([_row("2020-01-0%d" % (i + 1), "110001", 100.0, 10.0)
                          for i in range(4)])
    ic = identity_census(clean)
    leg("identity: consistent panel passes", ic["ok"] and ic["rows_beyond_tol"] == 0, str(ic))
    broken = clean.copy()
    broken.loc[broken.index[1], "conv_premium"] = 25.0
    ic2 = identity_census(broken)
    leg("identity: one contradicting row is caught", (not ic2["ok"]) and ic2["rows_beyond_tol"] >= 1, str(ic2))
    # a missing field must count as missing, not as a zero-deviation row
    holey = clean.copy()
    holey.loc[holey.index[0], "conv_premium"] = None
    ic3 = identity_census(holey)
    leg("identity: missing field counted as missing",
        ic3["rows_missing_conv_value_or_premium"] == 1, str(ic3))

    # -- 2. equity-only ladder: cv doubles, premium untouched
    dates = ["2020-01-%02d" % (i + 1) for i in range(1, 9)]
    rows = []
    for i, d in enumerate(dates):
        for n, code in enumerate(("110001", "110002", "110003", "110004")):
            cv = 100.0 * (2.0 ** (i / 7.0)) if n == 0 else 100.0
            rows.append(_row(d, code, cv, 10.0))
    p = _synth_panel(rows)
    d1 = decompose(p, cost_bp=0.0, n_hold=2, rebal=2)
    eng, eng_eq, _ = cb._backtest(p, cost_bp=0.0, n_hold=2, rebal=2)
    leg("equity-only: replay matches engine",
        max(abs(x - y) for x, y in zip(d1["equity"], eng_eq)) <= 1e-12)
    psum = v_sum(d1["parts"]["equity"])
    leg("equity-only: the equity leg carries everything",
        psum > 0.05 and abs(v_sum(d1["parts"]["premium"])) < 1e-12, "eq=%.6f" % psum)
    leg("equity-only: parts sum equals the book's own returns",
        abs(d1["parts_sum"] - d1["returns_sum"]) <= 1e-12)

    # -- 3. premium-only ladder: price rises with cv flat
    rows = []
    for i, d in enumerate(dates):
        for code in ("110001", "110002", "110003", "110004"):
            prem = 5.0 * (1.25 ** i)
            rows.append(_row(d, code, 100.0, prem))
    p2 = _synth_panel(rows)
    d2 = decompose(p2, cost_bp=0.0, n_hold=2, rebal=2)
    leg("premium-only: the premium leg carries everything",
        v_sum(d2["parts"]["premium"]) > 0.05 and abs(v_sum(d2["parts"]["equity"])) < 1e-12,
        "pr=%.6f" % v_sum(d2["parts"]["premium"]))
    leg("premium-only: cross term is zero when cv does not move",
        abs(v_sum(d2["parts"]["cross"])) < 1e-12)

    # -- 4. missing conv_value must not be zero-filled into the equity leg
    #     (punch the hole on the two names the book actually holds, not just
    #      "the last four rows" -- a hole nobody held proves nothing)
    p3 = p2.copy()
    hole = (p3["code"].isin(["110001", "110002"])) & (p3["date"] >= p3["date"].unique()[-2])
    leg("missing cv: the punched hole is on held names",
        int(hole.sum()) >= 4, "holes=%d" % int(hole.sum()))
    p3.loc[hole, "conv_value"] = None
    p3.loc[hole, "conv_premium"] = None
    d3 = decompose(p3, cost_bp=0.0, n_hold=2, rebal=2)
    leg("missing cv: name-days land in the undecodable bucket",
        d3["undecodable_name_days"] > 0 and abs(v_sum(d3["parts"]["undecodable"])) > 0,
        "und=%d" % d3["undecodable_name_days"])
    leg("missing cv: parts still sum to the book (no money created or lost)",
        abs(d3["parts_sum"] - d3["returns_sum"]) <= 1e-9,
        "res=%.3e" % (d3["parts_sum"] - d3["returns_sum"]))
    leg("missing cv: the equity leg is not inflated by the missing rows",
        abs(v_sum(d3["parts"]["equity"]) - v_sum(d2["parts"]["equity"])) < 1e-12)

    # -- 5. cost is its own visible, negative part
    d4 = decompose(p2, cost_bp=50.0, n_hold=2, rebal=2)
    eng4, eng_eq4, _ = cb._backtest(p2, cost_bp=50.0, n_hold=2, rebal=2)
    leg("cost: replay matches engine at 50bp",
        max(abs(x - y) for x, y in zip(d4["equity"], eng_eq4)) <= 1e-12)
    leg("cost: the cost part is negative and the ladder still closes",
        v_sum(d4["parts"]["cost"]) < 0 and abs(d4["parts_sum"] - d4["returns_sum"]) <= 1e-9,
        "cost=%.6f" % v_sum(d4["parts"]["cost"]))

    # -- 6. delisting: a name whose series ends is booked at its last print
    rows = []
    for i, d in enumerate(dates):
        for code in ("110001", "110002"):
            rows.append(_row(d, code, 100.0, 10.0) if i < 4 or code == "110001"
                        else _row(d, code, 300.0, 10.0))
    p5 = _synth_panel([r for r in rows if not (r[1] == "110002" and r[0] > "2020-01-04")])
    d5 = decompose(p5, cost_bp=0.0, n_hold=2, rebal=2)
    leg("delisting: vanished name goes to cash, ladder still closes",
        abs(d5["parts_sum"] - d5["returns_sum"]) <= 1e-9, "res=%.2e" % (d5["parts_sum"] - d5["returns_sum"]))
    leg("delisting: no phantom return from the last print",
        all(abs(x) < 1e-12 for x in list(d5["parts"]["premium"]) + list(d5["parts"]["equity"])))

    # -- 7. verdict words: three branches and both ends of the threshold
    leg("verdict: equity pays", verdict_of({"equity": 10.0, "premium": 1.0, "cross": 0.1,
                                            "undecodable": 0.0, "cost": -0.1}) == V_EQUITY)
    leg("verdict: premium pays", verdict_of({"equity": 1.0, "premium": 10.0, "cross": 0.1,
                                             "undecodable": 0.0, "cost": -0.1}) == V_PREMIUM)
    leg("verdict: split", verdict_of({"equity": 5.0, "premium": 5.0, "cross": 0.1,
                                      "undecodable": 0.0, "cost": -0.1}) == V_BOTH)
    # a big negative cross term lets BOTH legs clear the threshold at once; naming
    # whichever is tested first would be a coin toss, so the honest word is "both"
    leg("verdict: both legs above the threshold is not a single payer",
        verdict_of({"equity": 8.0, "premium": 7.0, "cross": -5.0,
                    "undecodable": 0.0, "cost": 0.0}) == V_BOTH)
    leg("verdict: exactly at the threshold counts as that leg",
        verdict_of({"equity": 6.0, "premium": 4.0, "cross": 0.0,
                    "undecodable": 0.0, "cost": 0.0}) == V_EQUITY)
    leg("verdict: empty ladder cannot name a payer",
        verdict_of({"equity": 0.0, "premium": 0.0, "cross": 0.0,
                    "undecodable": 0.0, "cost": 0.0}) == V_BOTH)

    # -- 8. shares are signed and add to 1
    sh = shares({"equity": 3.0, "premium": -1.0, "cross": 0.5,
                 "undecodable": 0.0, "cost": -0.5})
    leg("shares: signed parts add to 1", abs(sum(sh.values()) - 1.0) < 1e-12, str(sh))

    # -- 9. check: clean face is not red; four tampered faces are, with the right word
    tmpd = tempfile.mkdtemp(prefix="cbladder_")
    try:
        pp = os.path.join(tmpd, "panel.csv.gz")
        import shutil as _sh
        _sh.copyfile(PANEL_PATH, pp) if os.path.exists(PANEL_PATH) else None
        rows = []
        dd = ["2020-01-%02d" % (i + 1) for i in range(1, 13)]
        for i, d in enumerate(dd):
            for n in range(24):
                rows.append(_row(d, "1100%02d" % n, 100.0 + n + i, 5.0 + n * 0.1))
        ppanel = _synth_panel(rows)
        tmp_panel = os.path.join(tmpd, "p.csv.gz")
        ppanel.to_csv(tmp_panel, index=False, compression="gzip")
        out = build(panel=ppanel, panel_path=tmp_panel, published=None,
                    n_hold=4, rebal=2)
        good = os.path.join(tmpd, "good.json")
        with open(good, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        rc = check(good, tmp_panel)
        leg("check: clean face is green", rc == 0, "rc=%d" % rc)

        bad1 = json.loads(json.dumps(out))
        bad1["books"]["as_published"]["parts"]["equity"] = 9.99
        p1 = os.path.join(tmpd, "b1.json")
        with open(p1, "w", encoding="utf-8") as f:
            json.dump(bad1, f)
        msg1 = _capture(check, p1, tmp_panel)
        leg("check: tampered equity leg -> CHECK FAILED, no STALE word",
            msg1[0] == 3 and "CHECK FAILED" in msg1[1] and "STALE" not in msg1[1], str(msg1))

        bad2 = json.loads(json.dumps(out))
        bad2["data"]["panel"]["bytes_bytes"] = int(bad2["data"]["panel"]["bytes_bytes"]) + 1
        p2f = os.path.join(tmpd, "b2.json")
        with open(p2f, "w", encoding="utf-8") as f:
            json.dump(bad2, f)
        msg2 = _capture(check, p2f, tmp_panel)
        leg("check: moved panel -> STALE, no CHECK FAILED word",
            msg2[0] == 3 and "STALE" in msg2[1] and "CHECK FAILED" not in msg2[1], str(msg2))

        bad3 = json.loads(json.dumps(out))
        bad3["verdict"] = V_PREMIUM if out["verdict"] != V_PREMIUM else V_EQUITY
        p3f = os.path.join(tmpd, "b3.json")
        with open(p3f, "w", encoding="utf-8") as f:
            json.dump(bad3, f)
        msg3 = _capture(check, p3f, tmp_panel)
        leg("check: verdict that does not follow from the ladder is red",
            msg3[0] == 3 and "CHECK FAILED" in msg3[1], str(msg3))

        bad4 = json.loads(json.dumps(out))
        bad4["controls"]["published_cell"]["ok"] = False
        p4f = os.path.join(tmpd, "b4.json")
        with open(p4f, "w", encoding="utf-8") as f:
            json.dump(bad4, f)
        msg4 = _capture(check, p4f, tmp_panel)
        leg("check: broken control leg is red", msg4[0] == 3 and "CHECK FAILED" in msg4[1], str(msg4))

        msg5 = _capture(check, os.path.join(tmpd, "nope.json"), tmp_panel)
        leg("check: missing face says STALE", msg5[0] == 3 and "STALE" in msg5[1], str(msg5))

        bad5 = json.loads(json.dumps(out))
        bad5["controls"]["engine_match"]["as_published"] = 1e-6
        p5f = os.path.join(tmpd, "b5.json")
        with open(p5f, "w", encoding="utf-8") as f:
            json.dump(bad5, f)
        msg6 = _capture(check, p5f, tmp_panel)
        leg("check: a controls mirror that drifted from the book is red",
            msg6[0] == 3 and "is not the book's own" in msg6[1], str(msg6))
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)

    print("\n%d/%d legs PASS" % (ok, ok + len(fail)))
    if fail:
        print("FAILED: %s" % ", ".join(fail))
    return 0 if not fail else 1


def _capture(fn, *a, **kw):
    import io as _io
    import contextlib
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a, **kw)
    return rc, buf.getvalue()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "md"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    if args.cmd == "md":
        with open(RESULT_JSON, encoding="utf-8") as f:
            out = json.load(f)
        print("wrote %s" % _rel(write_md(out)))
        return 0
    out = build()
    with open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    print("[run] wrote %s" % _rel(RESULT_JSON))
    print("[run] wrote %s" % _rel(write_md(out)))
    print("[run] verdict=%s" % out["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
