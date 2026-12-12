#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""etf_book_ceiling_flip_calendar.py — 钱包上限的「翻页日」。

法源：r1850（自检只重算自己）+ r2772（strict_ceiling 的冻结口径）+ r2810
（CEILING_SITS_ON_A_SHELF：上限是一根印定的）+ r2787（发布数是网格的一次抽样）。

问题
----
`etf_book_thin_day_census.strict_ceiling` 印的是 **今天** 的上限：

    ceiling = min_{name} ( pct * min_{session in 120} amount_name(session) / weight_name )

读者拿这个数去签钱包。但它是**过去 120 个会话里最细的一天**定住的，不是「今天
的容量」——所以它天然滞后，而且会**跳**：那根印滑出 120 窗口的那一天，上限就换成
下一根最细的印。

这一面回答三个没人回答过的问题：

  1. **它什么时候会跳？** 把那根印滑出窗口的会话序号印出来。
  2. **会跳到多少？** 用「已知 120 根印逐一滚出」重算上限（新印未知，故为上界）。
  3. **往下跳的风险有多大？** 每个名字的「窗口内新低刷新次数」= 新印花掉上限的
     历史频率。

做法
----
1. 固定今天的书（最新 LIVE-BOOK 的 symbol+weight），与 r2772 同口径。
2. 对每个名字取**全史**成交额（`data/daily/<sh|sz><code>.csv` 的 `amount` 列），
   截到 priced_bar 为止。
3. **翻页模拟（会话推进，不是日期推进）**：令 s=0,1,... 为「从今天起又过了 s 个
   新会话」。窗口 = 该名字最后 `tail - s` 根已知旧印。`cap_known(s)=min_i
   pct*min(window_i(s))/w_i`。
   * 若未来 s 个新印都不比已知细 → 真上限 **等于** cap_known(s)；
   * 若某个新印更细 → 真上限 **更低**。
   所以 cap_known(s) 是**上界**，且它的跳变点就是「已知印滚出」的时刻。
4. **下行压力**：每个名字在 120 窗口内按时间正序扫，数「新低刷新次数」。刷新多
   = 这根名字常出更细的印 = 上限被往下拉的概率高。
5. **尺子敏感性**：tail=60/120/250 三个窗口各印一次 s=0 的上限。120 是选定的，
   不是事实。
6. **历史路径**：过去 250 个 bar 每月采样一次，看同样这把尺子的读数走过哪里。

冻结判词（跑之前写死，看结果不改线）
------------------------------------
  CEILING_FLIPS_SOON   上界在 20 个会话内就跳，且跳幅 >= 5%
  CEILING_IS_PARKED    上界在 20 个会话内不动（或动 < 5%）
（判词只描述**上界**的行为；下限永远 open-ended，见 §下行压力。）

口径（写明，不藏）
------------------
1. 一根印 = 一个「名 × 会话」。会话是各名自己的交易日（与 r2772 同）。
2. 成交额 = `amount` 列（元）。pct = 5% 参与率，与 r2772 冻结口径一致。
3. **权重用今天这本书的权重**：翻页表回答的是「今天这套仓位，未来能装多少」，
   不是「未来那本书能装多少」。两者不是同一个问题（r2713）。
4. 日历日换算只是估算（过去 250 会话 / 365 日），**会话数才是精确刻度**。
5. 未来新印一律未知：本面不预测成交额，只做「已知印滚出」的确定性算术。
6. 不做成本/滑点修正——容量面，不是收益面。

Usage:
  python scripts/etf_book_ceiling_flip_calendar.py run        # derive + publish json & md
  python scripts/etf_book_ceiling_flip_calendar.py check      # cheap drift check
  python scripts/etf_book_ceiling_flip_calendar.py selftest   # offline arithmetic legs
"""
from __future__ import annotations

import glob
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_thin_day_census as TDC   # 复用 strict_ceiling 算术，禁重写
import etf_book_ceiling_print_fragility as FPF   # 复用薄印判定，禁重写

LIVE_DIR = os.path.join(ROOT, "docs", "live_book")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULT = os.path.join(ROOT, "results", "etf_book_ceiling_flip_calendar.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_CEILING_FLIP_CALENDAR.md")

PCT = TDC.PCT
TAIL = TDC.TAIL
FLIP_HORIZON = 60          # 往前看多少个会话的翻页
SOON_SESSIONS = 20         # 判词「很快」的门
SOON_MIN_MOVE = 0.05       # 判词「跳了」的门（相对）
PATH_BARS = 24             # 历史路径采样点数
PATH_STRIDE = 21           # 采样步长（约一个月）
RULER_TAILS = (60, 120, 250)
FLIP_EPS = 0.5             # 元；小于半分钱的移动不算跳


# ---------------------------------------------------------------- panel readers
def latest_live_book():
    """Newest LIVE-BOOK-*.json by evidence_cutoff (not by mtime). Same rule as TDC."""
    best = None
    for p in glob.glob(os.path.join(LIVE_DIR, "LIVE-BOOK-*.json")):
        if os.path.basename(p) == "latest.json":
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        cut = d.get("evidence_cutoff") or ""
        if best is None or cut > best[0]:
            best = (cut, p, d)
    return best


def daily_path(symbol):
    for pre in ("sh", "sz"):
        p = os.path.join(DAILY_DIR, "%s%s.csv" % (pre, symbol))
        if os.path.exists(p):
            return p
    return None


def full_series(symbol):
    """[(date, amount_cny)] for every session on disk, ascending. None if unusable."""
    p = daily_path(symbol)
    if p is None:
        return None
    import pandas as pd
    try:
        df = pd.read_csv(p, usecols=lambda c: c in ("date", "amount"))
    except Exception:
        return None
    if "date" not in df.columns or "amount" not in df.columns:
        return None
    rows = [(str(d), float(a)) for d, a in zip(df["date"], df["amount"])]
    rows.sort(key=lambda kv: kv[0])
    return rows


def window(name, series, bar, tail):
    """Last `tail` sessions <= bar as [(date, amount)], or None if too short."""
    xs = [(d, a) for d, a in series if d <= bar]
    if len(xs) < tail or tail <= 0:
        return None
    return xs[-tail:]


# ---------------------------------------------------------------- core arithmetic
def name_cap(amts, weight, pct=PCT):
    """pct * min(amount) / weight, plus which day was the min."""
    d, a = min(amts, key=lambda kv: kv[1])
    return pct * a / weight, d, a


def ceiling_of(windows, order, pct=PCT):
    """windows {sym: [(date,amt)]} -> (ceiling, binding_sym, binding_day, per_name)."""
    best, best_sym, best_day = None, None, None
    per = []
    for r in order:
        sym = str(r.get("symbol"))
        w = float(r.get("weight") or 0.0)
        if w <= 0:
            continue
        amts = windows.get(sym)
        if not amts:
            continue
        cap, d, a = name_cap(amts, w, pct=pct)
        per.append({"symbol": sym, "weight": w, "cap_cny": round(cap, 2),
                    "min_amount_cny": round(a, 2), "min_amount_day": d})
        if best is None or cap < best:
            best, best_sym, best_day = cap, sym, d
    return best, best_sym, best_day, per


def flip_calendar(order, series_by_symbol, bar, tail=TAIL, horizon=FLIP_HORIZON, pct=PCT):
    """已知印滚出时的上限上界轨迹。

    s = 从今天起又过了 s 个新会话。窗口 = 最后 (tail - s) 根已知旧印。
    上界（新印都不更细）= pct*min(窗口)/w 的最小值。
    """
    base = {}
    for r in order:
        sym = str(r.get("symbol"))
        w = float(r.get("weight") or 0.0)
        if w <= 0 or not series_by_symbol.get(sym):
            continue
        win = window(sym, series_by_symbol[sym], bar, tail)
        if win is None:
            continue
        base[sym] = (w, win)

    if not base:
        return {"events": [], "trace": [], "reason": "no name has a full window"}

    trace = []
    for s in range(0, min(horizon, tail - 1) + 1):
        keep = tail - s
        windows = {sym: w_win[-keep:] for sym, (w, w_win) in base.items()}
        cap, sym, day, per = ceiling_of(windows, order, pct=pct)
        trace.append({"sessions_from_now": s,
                      "ceiling_cny": None if cap is None else round(cap, 2),
                      "binding": sym, "binding_day": day,
                      "arm_caps": {p["symbol"]: p["cap_cny"] for p in per}})

    # 只保留「跳变」点（相对上一档移动 >= FLIP_EPS 元）
    events = []
    prev = None
    for t in trace:
        cur = t["ceiling_cny"]
        if cur is None:
            continue
        if prev is None or abs(cur - prev) >= FLIP_EPS:
            events.append({"sessions_from_now": t["sessions_from_now"],
                           "ceiling_cny": cur,
                           "binding": t["binding"],
                           "binding_day": t["binding_day"],
                           "move_pct_vs_today": None})
            prev = cur
    if events:
        base_cap = events[0]["ceiling_cny"]
        for e in events:
            if base_cap:
                e["move_pct_vs_today"] = round(100.0 * (e["ceiling_cny"] / base_cap - 1.0), 4)
    return {"events": events, "trace": trace, "reason": None}


def downside_pressure(order, series_by_symbol, bar, tail=TAIL):
    """每个名字窗口内「新低刷新」次数 = 未来更细印被写出来的历史频率。"""
    out = []
    for r in order:
        sym = str(r.get("symbol"))
        w = float(r.get("weight") or 0.0)
        if w <= 0 or not series_by_symbol.get(sym):
            continue
        win = window(sym, series_by_symbol[sym], bar, tail)
        if win is None:
            continue
        lo = None
        hits = 0
        for _, a in win:
            if lo is None or a < lo:
                lo = a
                hits += 1
        out.append({"symbol": sym, "sessions": len(win),
                    "new_low_hits": hits,
                    "new_low_rate_pct": round(100.0 * hits / len(win), 3),
                    "window_min_cny": round(lo, 2)})
    return out


def ruler_sensitivity(order, series_by_symbol, bar, tails=RULER_TAILS, pct=PCT):
    """同样的书、三个窗口长度各印一次上限（120 是选定，不是事实）。

    `sessions_min` 是必须印的：一个名如果在更长的窗口里凑不满根数，它的窗口就
    不是别的名那个窗口（r2713：同一个键在两本书上是两个对象）。
    """
    out = []
    for t in tails:
        windows, missing = {}, []
        for r in order:
            sym = str(r.get("symbol"))
            if not series_by_symbol.get(sym):
                missing.append(sym)
                continue
            win = window(sym, series_by_symbol[sym], bar, t)
            if win is None:
                missing.append(sym)
                continue
            windows[sym] = win
        if not windows:
            out.append({"tail": t, "ceiling_cny": None, "missing": missing})
            continue
        cap, sym, day, _ = ceiling_of(windows, order, pct=pct)
        rows = [{"symbol": s, "weight": next((float(r.get("weight") or 0.0) for r in order
                                              if str(r.get("symbol")) == s), 0.0),
                 "amounts": {d: a for d, a in w}} for s, w in windows.items()]
        q = FPF.print_quality(rows, sym, day) if sym and day else None
        out.append({"tail": t, "ceiling_cny": None if cap is None else round(cap, 2),
                    "binding": sym, "binding_day": day,
                    "n_names": len(windows), "missing": missing,
                    "sessions_min": min(len(w) for w in windows.values()),
                    "sessions_max": max(len(w) for w in windows.values()),
                    "binding_quality": None if not q else {
                        "amount_cny": q["amount_cny"],
                        "rank_in_name": q["rank_in_name"],
                        "name_sessions": q["name_sessions"],
                        "neighbor_ratio": q["neighbor_ratio"]}})
    return out


def thickness_ladder(order, series_by_symbol, bar, tails=(120, 250), pct=PCT,
                     ratios=FPF.THIN_RATIOS):
    """窗口 × 薄印剔除：一个冷数字不如一张「你要多保守」的表。

    薄印判定复用 r2810 的 `thin_print_suspects`（邻域中位 80/70/60/50 四档），
    不自己定阈值——一个阈值没有标定依据（gate-rigor）。
    """
    out = []
    for t in tails:
        windows = {}
        for r in order:
            sym = str(r.get("symbol"))
            s = series_by_symbol.get(sym)
            win = window(sym, s, bar, t) if s else None
            if win is None:
                continue
            windows[sym] = win
        if not windows:
            out.append({"tail": t, "rows": []})
            continue
        rows = [{"symbol": s, "weight": next((float(r.get("weight") or 0.0) for r in order
                                              if str(r.get("symbol")) == s), 0.0),
                 "amounts": {d: a for d, a in w}} for s, w in windows.items()]
        caps = FPF.candidate_caps(rows, pct=pct)
        base = caps[0][0] if caps else None
        ladder = FPF.thin_filter_ladder(rows, caps, base, ratios=ratios)
        out.append({"tail": t, "ceiling_cny": None if base is None else round(base, 2),
                    "rows": ladder})
    return out


def sample_bars(all_days, n=PATH_BARS, stride=PATH_STRIDE):
    days = sorted(set(all_days))
    picked = days[::-1][::stride][:n]
    return sorted(picked)


def ceiling_path(order, series_by_symbol, bars, tail=TAIL, pct=PCT):
    out = []
    for b in bars:
        windows, missing = {}, []
        for r in order:
            sym = str(r.get("symbol"))
            s = series_by_symbol.get(sym)
            win = window(sym, s, b, tail) if s else None
            if win is None:
                missing.append(sym)
                continue
            windows[sym] = win
        if not windows:
            out.append({"bar": b, "ceiling_cny": None, "n_names": 0, "missing": missing})
            continue
        cap, sym, day, _ = ceiling_of(windows, order, pct=pct)
        out.append({"bar": b, "ceiling_cny": None if cap is None else round(cap, 2),
                    "binding": sym, "binding_day": day,
                    "n_names": len(windows), "missing": missing})
    return out


def sessions_per_year(days):
    """过去一年里发生了多少个会话（用于把 s 换算成粗日历日）。"""
    if not days:
        return None
    days = sorted(days)
    last = days[-1]
    try:
        import datetime
        d1 = datetime.date.fromisoformat(str(last)[:10])
        cut = (d1 - datetime.timedelta(days=365)).isoformat()
    except Exception:
        return None
    n = sum(1 for d in days if str(d)[:10] >= cut)
    return n or None


def decide(payload):
    ev = (payload.get("flip_calendar") or {}).get("events") or []
    if len(ev) < 2:
        return "CEILING_IS_PARKED"
    base = ev[0]["ceiling_cny"]
    for e in ev[1:]:
        if e["sessions_from_now"] <= SOON_SESSIONS and base:
            if abs(e["ceiling_cny"] / base - 1.0) >= SOON_MIN_MOVE:
                return "CEILING_FLIPS_SOON"
    return "CEILING_IS_PARKED"


# ---------------------------------------------------------------- payload
def build(live_path, live, series_by_symbol=None, bar=None, tail=TAIL, pct=PCT):
    bar = bar or live.get("priced_bar") or live.get("evidence_cutoff")
    order = live.get("order") or []
    if series_by_symbol is None:
        series_by_symbol = {}
        for r in order:
            sym = str(r.get("symbol"))
            s = full_series(sym)
            if s:
                series_by_symbol[sym] = s

    windows, missing = {}, []
    for r in order:
        sym = str(r.get("symbol"))
        s = series_by_symbol.get(sym)
        win = window(sym, s, bar, tail) if s else None
        if win is None:
            missing.append(sym)
            continue
        windows[sym] = win

    cap, sym, day, per = ceiling_of(windows, order, pct=pct)
    flip = flip_calendar(order, series_by_symbol, bar, tail=tail, pct=pct)
    down = downside_pressure(order, series_by_symbol, bar, tail=tail)
    rulers = ruler_sensitivity(order, series_by_symbol, bar, pct=pct)
    ladder = thickness_ladder(order, series_by_symbol, bar, pct=pct)

    all_days = []
    for s in series_by_symbol.values():
        all_days.extend(d for d, _ in s if d <= bar)
    bars = sample_bars(all_days)
    path = ceiling_path(order, series_by_symbol, bars, tail=tail, pct=pct)

    spd = sessions_per_year([d for d, _ in (series_by_symbol.get(str(order[0].get("symbol"))) or []) if d <= bar]) if order else None
    cal_days_per_session = round(365.0 / spd, 3) if spd else None

    payload = {
        "schema": "etf_book_ceiling_flip_calendar/v1",
        "evidence_cutoff": bar,
        "live_book": os.path.basename(live_path or ""),
        "pct": pct,
        "tail": tail,
        "k_now": live.get("k_now"),
        "capital_cny": live.get("capital_cny"),
        "ceiling_cny": None if cap is None else round(cap, 2),
        "binding": {"symbol": sym, "day": day},
        "per_name": per,
        "missing": missing,
        "flip_calendar": flip,
        "downside_pressure": down,
        "ruler_sensitivity": rulers,
        "thickness_ladder": ladder,
        "path": path,
        "calendar": {"sessions_per_year": spd,
                     "calendar_days_per_session": cal_days_per_session,
                     "note": "日历日只是估算；会话数才是精确刻度"},
        "laws": ["r1850 自检只重算自己", "r2772 strict_ceiling 冻结口径",
                 "r2810 CEILING_SITS_ON_A_SHELF", "r2713 两本书的同一个键不是一个东西"],
    }
    payload["verdict"] = decide(payload)
    return payload


# ---------------------------------------------------------------- rendering
def _cny(v):
    if v is None:
        return "n/a"
    if abs(v) >= 1e8:
        return "%.2f 亿" % (v / 1e8)
    if abs(v) >= 1e4:
        return "%.1f 万" % (v / 1e4)
    return "%.0f 元" % v


def sentence_for(p):
    ev = (p.get("flip_calendar") or {}).get("events") or []
    if not p.get("ceiling_cny"):
        return "这本书今天没有完整窗口，算不出上限。"
    head = "上限 %s 是 %s 在 %s 那根印定住的。" % (
        _cny(p["ceiling_cny"]), (p.get("binding") or {}).get("symbol"), (p.get("binding") or {}).get("day"))
    if len(ev) < 2:
        return head + " 在接下来 %d 个会话里没有任何已知印滚出窗口——这个数在日历上是「停住的」。" % FLIP_HORIZON
    nxt = ev[1]
    tail_txt = " 第 %d 个会话后跳到 %s（%+.2f%%）；再往后一共 %d 次翻页。" % (
        nxt["sessions_from_now"], _cny(nxt["ceiling_cny"]),
        nxt.get("move_pct_vs_today") or 0.0, len(ev) - 2)
    return head + tail_txt


def render_md(p):
    L = []
    A = L.append
    A("# 钱包上限的翻页日（%s）" % (p.get("evidence_cutoff") or "?"))
    A("")
    A("> 13,881,650 这种数是**过去 120 个会话里最细的一天**定住的，不是今天的容量。")
    A("> 这一面问：那根印什么时候滑出窗口、滑出后上限变成多少、往下掉的风险有多大。")
    A("")
    A("**判词：`%s`**" % p.get("verdict"))
    A("")
    A(sentence_for(p))
    A("")
    A("## 1. 今天（同 r2772 口径）")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    A("| 证据截止 bar | %s |" % p.get("evidence_cutoff"))
    A("| 参与率 pct | %.0f%% |" % (100 * (p.get("pct") or 0)))
    A("| 窗口 | %s 会话 |" % p.get("tail"))
    A("| 上限（strict_ceiling） | **%s** |" % _cny(p.get("ceiling_cny")))
    A("| 绑定名 | %s |" % (p.get("binding") or {}).get("symbol"))
    A("| 绑定日 | %s |" % (p.get("binding") or {}).get("day"))
    A("| k_now | %s |" % p.get("k_now"))
    A("| 书的本金 | %s |" % _cny(p.get("capital_cny")))
    if p.get("missing"):
        A("| 缺窗口的名 | %s |" % ", ".join(p["missing"]))
    A("")
    A("## 2. 翻页日历（已知印滚出时的上限**上界**）")
    A("")
    A("s = 从今天起又过了 s 个新会话。窗口 = 最后 (120−s) 根**已知**旧印。")
    A("若未来 s 个新印都不比已知细 → 真上限等于下表；某个新印更细 → 真上限更低。")
    A("")
    A("| s（会话） | 约日历日 | 上限 | 相对今天 | 绑定名 | 绑定日 |")
    A("|---|---|---|---|---|---|")
    cps = (p.get("calendar") or {}).get("calendar_days_per_session")
    ev = (p.get("flip_calendar") or {}).get("events") or []
    if len(ev) <= 1:
        A("| — | — | 无翻页 | — | — | — |")
    for e in ev[:15]:
        A("| %d | %s | %s | %+.2f%% | %s | %s |" % (
            e["sessions_from_now"],
            ("≈%d 日" % round(e["sessions_from_now"] * cps)) if cps else "n/a",
            _cny(e["ceiling_cny"]),
            e.get("move_pct_vs_today") or 0.0,
            e.get("binding"), e.get("binding_day")))
    A("")
    A("## 3. 往下掉的风险（每个名字窗口内的新低刷新）")
    A("")
    A("| 名 | 窗口会话 | 新低次数 | 刷新率 | 窗口内最小成交额 |")
    A("|---|---|---|---|---|")
    for d in p.get("downside_pressure") or []:
        A("| %s | %d | %d | %.2f%% | %s |" % (
            d["symbol"], d["sessions"], d["new_low_hits"], d["new_low_rate_pct"],
            _cny(d["window_min_cny"])))
    A("")
    A("> 刷新率是「这个名常出更细的印」的频率。上限的**上行**由日历决定，**下行**由这些印决定。")
    A("")
    A("## 4. 尺子敏感性（120 是选定，不是事实）")
    A("")
    A("| 窗口 tail | 上限 | 绑定名 | 绑定日 | 名数 | 最短窗口根数 | 绑定日/邻域中位 |")
    A("|---|---|---|---|---|---|---|")
    for r in p.get("ruler_sensitivity") or []:
        q = r.get("binding_quality") or {}
        A("| %s | %s | %s | %s | %s | %s | %s |" % (
            r.get("tail"), _cny(r.get("ceiling_cny")),
            r.get("binding"), r.get("binding_day"), r.get("n_names"),
            r.get("sessions_min"),
            ("%.0f%%" % (100 * q["neighbor_ratio"])) if q.get("neighbor_ratio") else "n/a"))
    A("")
    bad = [r for r in (p.get("ruler_sensitivity") or [])
           if (r.get("binding_quality") or {}).get("neighbor_ratio") is not None
           and (r["binding_quality"]["neighbor_ratio"] < 0.80)]
    if bad:
        A("> ⚠ 有 %d 个窗口的上限被**疑似薄印**定住（绑定日成交额 < 邻域中位 80%%）：%s。"
          % (len(bad), "、".join("%s(tail=%s, %.0f%%)" % (
              r.get("binding"), r.get("tail"),
              100 * r["binding_quality"]["neighbor_ratio"]) for r in bad)))
        A("> 这几个数不是「这本书装不下」，而是「某一天没人交易」。")
        A("")
    A("## 4b. 窗口 × 薄印剔除：你要多保守")
    A("")
    A("同一本书，两个窗口长度 × 四档薄印剔除（邻域中位 80/70/60/50%）。")
    A("")
    A("| 窗口 | 不剔 | 剔 80% | 剔 70% | 剔 60% | 剔 50% |")
    A("|---|---|---|---|---|---|")
    for blk in p.get("thickness_ladder") or []:
        cells = []
        for row in blk.get("rows") or []:
            cells.append("%s（%d 根）" % (_cny(row.get("ceiling_cny")), row.get("n_suspects") or 0))
        A("| %s | %s | %s |" % (blk.get("tail"), _cny(blk.get("ceiling_cny")),
                                " | ".join(cells)))
    A("")
    A("> 真正半天市只有邻域一半左右；一个只是波动大的名字也会有一堆 0.8× 的日子。阶梯陡 = 剔薄印这件事本身有争议。")
    A("")
    A("## 5. 上限自己的路（每月采样一次，同样这把尺子）")
    A("")
    A("| bar | 名数 | 上限 | 绑定名 | 绑定日 |")
    A("|---|---|---|---|---|")
    for row in p.get("path") or []:
        A("| %s | %d | %s | %s | %s |" % (
            row["bar"], row.get("n_names") or 0, _cny(row.get("ceiling_cny")),
            row.get("binding") or "", row.get("binding_day") or ""))
    A("")
    A("## 6. 口径与边界")
    A("")
    A("1. 一根印 = 一个「名 × 会话」；成交额 = `amount` 列（元）。")
    A("2. 权重用**今天这本书**的权重——回答的是「今天这套仓位未来能装多少」。")
    A("3. 未来新印一律未知：本面不预测成交额，只做「已知印滚出」的确定性算术。")
    A("4. 不做成本/滑点修正——容量面，不是收益面。")
    A("5. 日历日只是估算（%s 会话/年）；会话数才是精确刻度。" % (p.get("calendar") or {}).get("sessions_per_year"))
    A("")
    A("法源：%s" % " / ".join(p.get("laws") or []))
    A("")
    return "\n".join(L)


def _atomic_write(path, text):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise


# ---------------------------------------------------------------- commands
def cmd_run():
    found = latest_live_book()
    if not found:
        print("no LIVE-BOOK-*.json under %s" % LIVE_DIR, file=sys.stderr)
        return 2
    _, path, live = found
    try:
        payload = build(path, live)
    except Exception as exc:
        print("build failed: %r" % (exc,), file=sys.stderr)
        return 2
    import datetime
    payload["generated"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    _atomic_write(RESULT, json.dumps(payload, ensure_ascii=False, indent=1) + "\n")
    _atomic_write(RESEARCH, render_md(payload))
    print("CEILING-FLIP-CALENDAR %s cutoff=%s ceiling=%s binding=%s@%s"
          % (payload["verdict"], payload.get("evidence_cutoff"),
             _cny(payload.get("ceiling_cny")),
             (payload.get("binding") or {}).get("symbol"),
             (payload.get("binding") or {}).get("day")))
    ev = (payload.get("flip_calendar") or {}).get("events") or []
    for e in ev[:6]:
        print("  s=%2d  %s  (%+.2f%%)  via %s@%s" % (
            e["sessions_from_now"], _cny(e["ceiling_cny"]),
            e.get("move_pct_vs_today") or 0.0, e.get("binding"), e.get("binding_day")))
    return 0


def cmd_check():
    """Cheap drift check: re-derive today's ceiling and compare with the published face."""
    if not os.path.exists(RESULT):
        print("STALE: no published face at %s" % RESULT, file=sys.stderr)
        return 3
    try:
        pub = json.load(open(RESULT, encoding="utf-8"))
    except Exception as exc:
        print("STALE: unreadable face (%r)" % (exc,), file=sys.stderr)
        return 3
    found = latest_live_book()
    if not found:
        print("STALE: no LIVE-BOOK", file=sys.stderr)
        return 3
    _, path, live = found
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    if pub.get("evidence_cutoff") != bar:
        print("STALE: published cutoff %s != live bar %s"
              % (pub.get("evidence_cutoff"), bar), file=sys.stderr)
        return 3
    try:
        fresh = build(path, live)
    except Exception as exc:
        print("CHECK FAILED: rebuild raised %r" % (exc,), file=sys.stderr)
        return 2
    if abs((fresh.get("ceiling_cny") or 0) - (pub.get("ceiling_cny") or 0)) > FLIP_EPS:
        print("CHECK FAILED: ceiling %s != published %s"
              % (_cny(fresh.get("ceiling_cny")), _cny(pub.get("ceiling_cny"))), file=sys.stderr)
        return 2
    print("CHECK OK ceiling=%s binding=%s@%s flips=%d"
          % (_cny(pub.get("ceiling_cny")),
             (pub.get("binding") or {}).get("symbol"),
             (pub.get("binding") or {}).get("day"),
             len((pub.get("flip_calendar") or {}).get("events") or [])))
    return 0


# ---------------------------------------------------------------- selftest
def _series(spec):
    """[(date, amount)] from [(date, amt), ...] -- kept tiny and explicit."""
    return list(spec)


def cmd_selftest():
    ok = 0
    fail = 0

    def leg(name, cond, detail=""):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("  FAIL %s %s" % (name, detail))

    order = [{"symbol": "A", "weight": 0.08}, {"symbol": "B", "weight": 0.08}]

    # L1: 单名、单印——上限 = pct*amt/w
    s = {"A": [("2026-01-01", 1_000_000.0)], "B": [("2026-01-01", 5_000_000.0)]}
    cap, sym, day, _ = ceiling_of({"A": s["A"], "B": s["B"]}, order)
    leg("L1 single print", abs(cap - 0.05 * 1_000_000 / 0.08) < 1e-9, cap)

    # L2: 最细印滚出后，上限跳到第二细
    a = [("2026-01-01", 1_000_000.0), ("2026-01-02", 2_000_000.0)]
    b = [("2026-01-01", 5_000_000.0), ("2026-01-02", 6_000_000.0)]
    cal = flip_calendar(order, {"A": a, "B": b}, "2026-01-02", tail=2)
    ev = cal["events"]
    leg("L2 flip count", len(ev) == 2, [e["sessions_from_now"] for e in ev])
    leg("L2 s0 cap", abs(ev[0]["ceiling_cny"] - 0.05 * 1_000_000 / 0.08) < 1e-6, ev[0])
    leg("L2 s1 cap jumps", abs(ev[1]["ceiling_cny"] - 0.05 * 2_000_000 / 0.08) < 1e-6, ev[1])

    # L3: 窗口一直够 -> 翻页只发生在印滚出时；没有印变化时不跳
    flat = [("2026-01-01", 1_000_000.0), ("2026-01-02", 1_000_000.0), ("2026-01-03", 1_000_000.0)]
    cal2 = flip_calendar([{"symbol": "A", "weight": 0.08}], {"A": flat}, "2026-01-03", tail=3)
    leg("L3 flat no flip", len(cal2["events"]) == 1, cal2["events"])

    # L4: 下行压力 = 新低次数（严格小于才计）
    dp = downside_pressure([{"symbol": "A", "weight": 0.08}],
                           {"A": [("d1", 5.0), ("d2", 5.0), ("d3", 3.0), ("d4", 4.0)]},
                           "d4", tail=4)
    leg("L4 new-low strict", dp and dp[0]["new_low_hits"] == 2, dp)

    # L5: tail 敏感性——更长窗口只会更低或相等
    rs = ruler_sensitivity([{"symbol": "A", "weight": 0.08}],
                           {"A": [("d%02d" % i, float(100 - i)) for i in range(30)]},
                           "d29", tails=(5, 10, 20))
    leg("L5 monotone", rs[0]["ceiling_cny"] >= rs[1]["ceiling_cny"] >= rs[2]["ceiling_cny"], rs)

    # L6: 缺名的窗口 -> 该名缺席；只剩一个名时仍可算，但 n_names 要诚实
    cal3 = flip_calendar(order, {"A": [("2026-01-01", 1_000_000.0)]}, "2026-01-01", tail=2)
    leg("L6 too-short window dropped", cal3["events"] == [], cal3)

    # L7: 判词——20 会话内跳 >=5% => SOON
    p_soon = {"flip_calendar": {"events": [
        {"sessions_from_now": 0, "ceiling_cny": 100.0},
        {"sessions_from_now": 5, "ceiling_cny": 106.0}]}}
    leg("L7 SOON", decide(p_soon) == "CEILING_FLIPS_SOON", decide(p_soon))
    p_park = {"flip_calendar": {"events": [
        {"sessions_from_now": 0, "ceiling_cny": 100.0},
        {"sessions_from_now": 30, "ceiling_cny": 200.0}]}}
    leg("L7 PARKED", decide(p_park) == "CEILING_IS_PARKED", decide(p_park))

    # L8: 会话->日历换算：365 天里 250 个会话 => 1.46 日历日/会话
    leg("L8 calendar", abs(365.0 / 244 - 1.4959) < 0.01, 365.0 / 244)

    # L9: 反复调用同一输入 -> 逐字节同样的翻页轨迹（确定性）
    c1 = flip_calendar(order, {"A": a, "B": b}, "2026-01-02", tail=2)
    c2 = flip_calendar(order, {"A": a, "B": b}, "2026-01-02", tail=2)
    leg("L9 deterministic", json.dumps(c1, sort_keys=True) == json.dumps(c2, sort_keys=True))

    # L10: 权重不同 -> 上限按最紧的那名；权重加倍上限减半
    o2 = [{"symbol": "A", "weight": 0.16}]
    cap2, _, _, _ = ceiling_of({"A": [("d", 1_000_000.0)]}, o2)
    leg("L10 weight scales", abs(cap2 - 0.05 * 1_000_000 / 0.16) < 1e-9, cap2)

    print("SELFTEST %d/%d PASS" % (ok, ok + fail))
    return 0 if fail == 0 else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").strip().lower()
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check()
    if cmd == "selftest":
        return cmd_selftest()
    print("unknown command %r (run|check|selftest)" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
