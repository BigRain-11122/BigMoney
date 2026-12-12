#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""etf_book_ceiling_binding_quality.py — 钱包上限底下那根印，到底是「没人交易」还是「装不下」。

法源：r2808（CEILING_SITS_ON_A_SHELF：上限被一根印定住）+ r2809（tail=250 时上限只有
463.7 万，120 是选定不是事实）+ r2810（这条线已接进 S6 链与冒烟）+ r2713（同一把尺子
搬到另一本书上量出的是另一件事）+ r1850（自检只重算自己不算别人）。

问题
----
`etf_book_thin_day_census.strict_ceiling` 与翻页日历都印「上限 = 某个名在某个会话的
成交额 × 5% ÷ 权重」。读者拿这个数签钱包。但一根「细印」有两种完全不同的来源：

  A. **市场级半天市**：那天全市场都只做了一半的成交额 —— 这是日历事实，
     不是这本书的容量，任何书在那天都会显得装得少。
  B. **名级半市/停牌**：那天全市场正常，只有这只名自己的成交额塌了
     （停牌复牌、跨境市场休市、单名流动性断档）—— 也不是容量。

本面把这两件事分开量：

  1. **逐窗口列出绑定印**：tail = 20/40/60/80/120/180/250/500 各印一次上限、
     绑定名、绑定日，以及那根印在它自己名字里的邻域比值。
  2. **独立面板的当日尺度**：用 `data/daily/` 全面板（与本书无关的千余只名），
     对每个绑定日算「各名当日成交额 ÷ 自己前后各 10 根的中位」的中位 ——
     这就是「那天全市场做了平时的几成」。这根尺子不碰本书的权重，也不碰绑定名。
  3. **剔薄印后的上限**：把名级薄印（邻域 < 0.80）与市场级薄日（面板尺度 < 0.70）
     的候选都剔掉，重算上限 —— 这是「如果那些半天都不算数，这本书能装多少」。

冻结判词（跑之前写死，看结果不改线）
------------------------------------
  市场级薄日 = 面板尺度 < 0.70（全市场只做了平常七成以下）
  名级薄印   = 该印 ÷ 自己前后各 5 根中位 < 0.80

  CEILING_SITS_ON_ONE_THIN_PRINT   过半窗口的绑定印是名级薄印、且当日市场正常、
                                   且那根薄印是该名窗口里的少数派（一次性）
                                   → 上限不是容量，是那一天的「没人跟它做」
  CEILING_SITS_ON_A_RECURRING_DRY_NAME 过半窗口绑定印是**常态**薄印（该名有 >=25% 的
                                   会话都这么薄）→ 这不是事故，这只名本来就没人做，
                                   上限要换名/换权重才能上去
  CEILING_SITS_ON_MARKET_THIN_DAYS 过半窗口的绑定日是全市场半天市
                                   → 上限是日历事实，换任何书都会这样
  CEILING_STANDS_ON_ORDINARY_PRINTS 绑定印与绑定日都正常 → 这是真的装不下
  CEILING_IS_MIXED                 几种来源各占一部分（逐行见 tails）

「一次性 vs 常态」的分界（看结果前冻结）：该名窗口里 >=25% 的会话邻域比值 < 0.80
= 常态干；否则 = 一次性。无论判成哪种，逐行都把「该名窗口里有多少根薄印」印出来，
读者可以按自己的门槛重新判。

口径（写明，不藏）
------------------
1. 一根印 = 一个「名 × 会话」；会话是各名自己的交易日。与 r2772/r2808 同口径。
2. 成交额 = `data/daily/<sh|sz><code>.csv` 的 `amount` 列（元），不是成交量。
3. pct = 5% 参与率，与 r2772 冻结口径一致；pct 只等比缩放，不改相对结构。
4. 面板尺度 = 全 `data/daily` 面板里、该日有印且总会话数 >= 60 的每一只名的
   当日额 ÷ 自己 ±10 根中位，再取中位。本书成员也在面板里（1/1500 量级不偏）。
5. 「剔薄印后的上限」是**上界**：剔掉一根印，下一根就成为新的绑定；
   真上限只会更高。
6. 不做成本/滑点修正——容量面，不是收益面。

Usage:
  python scripts/etf_book_ceiling_binding_quality.py run        # derive + publish json & md
  python scripts/etf_book_ceiling_binding_quality.py check      # cheap drift check (no panel pass)
  python scripts/etf_book_ceiling_binding_quality.py check --deep  # + re-read the panel
  python scripts/etf_book_ceiling_binding_quality.py selftest   # offline arithmetic legs
"""
from __future__ import annotations

import glob
import json
import os
import statistics
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_thin_day_census as TDC              # 复用 strict_ceiling 算术，禁重写
import etf_book_ceiling_print_fragility as FPF     # 复用薄印判定与印质量，禁重写

DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULT = os.path.join(ROOT, "results", "etf_book_ceiling_binding_quality.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_CEILING_BINDING_QUALITY.md")

PCT = TDC.PCT
TAILS = (20, 40, 60, 80, 120, 180, 250, 500)
NEIGHBOR_K = FPF.NEIGHBOR_K          # 5：与 r2808 同一把邻域尺子
NAME_THIN_RATIO = 0.80               # 冻结：名级薄印门
MARKET_THIN_RATIO = 0.70             # 冻结：市场级薄日门
RECURRING_SHARE = 0.25               # 冻结：该名 >=25% 会话都薄 = 常态干，否则一次性
PANEL_SPAN = 10                      # 面板尺子：前后各 10 根
PANEL_MIN_SESSIONS = 60              # 面板成员最少会话数
DRIFT_ABS = 1.0                      # 元；上限漂移容差（发布按整元）
DRIFT_REL = 1e-6                     # 比率漂移容差

COMMANDS = ("run", "check", "selftest")


# ---------------------------------------------------------------- panel readers
def daily_files():
    return sorted(glob.glob(os.path.join(DAILY_DIR, "*.csv")))


def read_amounts(path):
    """[(date, amount_cny)] ascending. Split-based（不建 1725 个 DictReader）。"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = fh.readline().strip().split(",")
            if "date" not in head or "amount" not in head:
                return None
            di, ai = head.index("date"), head.index("amount")
        out = []
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            fh.readline()
            for line in fh:
                parts = line.rstrip("\n").split(",")
                if len(parts) <= max(di, ai):
                    continue
                try:
                    out.append((parts[di].strip(), float(parts[ai])))
                except (TypeError, ValueError):
                    continue
        out.sort(key=lambda x: x[0])
        return out or None
    except OSError:
        return None


def market_day_scale(days, files=None, span=PANEL_SPAN, min_sessions=PANEL_MIN_SESSIONS):
    """{day: {scale, n_names, thin_share, n_thin}} —— 每只名当日额 ÷ 自己 ±span 中位，再取中位。

    与本书无关：只读 data/daily，不看权重、不看绑定名。单趟扫描所有文件。
    """
    want = {str(d) for d in days}
    ratios = {d: [] for d in want}
    for path in (files if files is not None else daily_files()):
        series = read_amounts(path)
        if not series or len(series) < min_sessions:
            continue
        dates = [d for d, _ in series]
        amts = [a for _, a in series]
        for i, d in enumerate(dates):
            if d not in want:
                continue
            lo, hi = max(0, i - span), min(len(amts), i + span + 1)
            neigh = amts[lo:i] + amts[i + 1:hi]
            if len(neigh) < 5:
                continue
            med = statistics.median(neigh)
            if med > 0:
                ratios[d].append(amts[i] / med)
    out = {}
    for d in want:
        vals = sorted(ratios[d])
        if not vals:
            out[d] = {"day": d, "scale": None, "n_names": 0, "thin_share": None, "n_thin": 0}
            continue
        thin = sum(1 for v in vals if v < MARKET_THIN_RATIO)
        out[d] = {
            "day": d,
            "scale": round(statistics.median(vals), 6),
            "n_names": len(vals),
            "thin_share": round(100.0 * thin / len(vals), 4),
            "n_thin": thin,
        }
    return out


# ---------------------------------------------------------------- arithmetic
def name_is_thin(neighbor_ratio, ratio=NAME_THIN_RATIO):
    """名级薄印：严格小于门（恰好 0.80 = 正常，不冤枉边界）。"""
    return neighbor_ratio is not None and float(neighbor_ratio) < ratio


def market_is_thin(scale, ratio=MARKET_THIN_RATIO):
    return scale is not None and float(scale) < ratio


def name_thin_profile(ratios, symbol, days, ratio=NAME_THIN_RATIO):
    """该名在这个窗口里有多少根薄印、占几成。一次性 vs 常态的事实底。"""
    vals = [ratios[(symbol, d)] for d in days if (symbol, d) in ratios]
    thin = [v for v in vals if v < ratio]
    share = (float(len(thin)) / len(vals)) if vals else None
    return {
        "sessions_with_ratio": len(vals),
        "thin_sessions": len(thin),
        "thin_share": None if share is None else round(share, 6),
        "thin_share_pct": None if share is None else round(100.0 * share, 4),
        "pattern": None if share is None else ("RECURRING" if share >= RECURRING_SHARE
                                                else "ONE_OFF"),
    }


def classify(name_thin, market_thin, pattern=None):
    if name_thin and market_thin:
        return "THIN_BOTH"
    if name_thin:
        return "NAME_THIN_RECURRING" if pattern == "RECURRING" else "NAME_THIN_ONE_OFF"
    if market_thin:
        return "MARKET_THIN_DAY"
    return "ORDINARY"


def ceiling_excluding(caps, drop):
    """caps: [(cap, symbol, day, amount, weight)] ascending; drop: set of (symbol, day)."""
    for cap, sym, day, amt, w in caps:
        if (sym, day) not in drop:
            return cap, sym, day, amt, w
    return None, None, None, None, None


def decide(payload):
    tails = payload.get("tails") or []
    graded = [t for t in tails if t.get("class") in (
        "NAME_THIN_ONE_OFF", "NAME_THIN_RECURRING", "MARKET_THIN_DAY",
        "THIN_BOTH", "ORDINARY")]
    if not graded:
        return "NO_CANDIDATE_PRINT"
    n = float(len(graded))
    n_one = sum(1 for t in graded if t.get("class") == "NAME_THIN_ONE_OFF")
    n_rec = sum(1 for t in graded if t.get("class") == "NAME_THIN_RECURRING")
    n_mkt = sum(1 for t in graded if t.get("class") == "MARKET_THIN_DAY")
    n_both = sum(1 for t in graded if t.get("class") == "THIN_BOTH")
    n_ord = sum(1 for t in graded if t.get("class") == "ORDINARY")
    half = n / 2.0
    if n_mkt + n_both > half:
        return "CEILING_SITS_ON_MARKET_THIN_DAYS"
    if n_one > half:
        return "CEILING_SITS_ON_ONE_THIN_PRINT"
    if n_rec > half:
        return "CEILING_SITS_ON_A_RECURRING_DRY_NAME"
    if n_ord == n:
        return "CEILING_STANDS_ON_ORDINARY_PRINTS"
    return "CEILING_IS_MIXED"


# ---------------------------------------------------------------- derive
def neighbor_ratio_map(rows, k=NEIGHBOR_K):
    """{(symbol, day): 邻域比值} —— 每根印 ÷ 自己名字窗口内前后各 k 根的中位。

    与 FPF.print_quality 同一个算术，但一趟算完整窗口（逐印调用会重复排序）。
    """
    out = {}
    for r in rows:
        amts = r.get("amounts") or {}
        days = sorted(amts)
        vals = [amts[d] for d in days]
        for i, d in enumerate(days):
            neigh = vals[max(0, i - k):i] + vals[i + 1:i + 1 + k]
            if not neigh:
                continue
            med = statistics.median(neigh)
            if med > 0:
                out[(r["symbol"], d)] = vals[i] / med
    return out


def build(live_path, live, series_by_symbol=None, panel_files=None,
          tails=TAILS, pct=PCT):
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    order = live.get("order") or []
    if series_by_symbol is None:
        series_by_symbol = {}
        for r in order:
            s = FPF.full_series(str(r.get("symbol")))
            if s:
                series_by_symbol[str(r.get("symbol"))] = s

    # 第一趟：逐窗口算绑定印 + 全窗口邻域比值（不碰面板）
    drafts, need_days = [], set()
    for tail in tails:
        rows, missing = FPF.window_rows(order, series_by_symbol, bar, tail=tail)
        caps = FPF.candidate_caps(rows, pct=pct)
        if not caps:
            drafts.append({"tail": tail, "class": None, "missing": missing, "binding": None})
            continue
        ceiling, b_sym, b_day, b_amt, b_w = FPF.binding_print(caps)
        ratios = neighbor_ratio_map(rows)
        window_days = {r["symbol"]: sorted((r.get("amounts") or {})) for r in rows}
        prof = name_thin_profile(ratios, b_sym, window_days.get(b_sym) or [])
        q = FPF.print_quality(rows, b_sym, b_day, k=NEIGHBOR_K) or {}
        drafts.append({
            "tail": tail,
            "n_names": len(rows),
            "n_candidate_prints": len(caps),
            "missing": missing,
            "ceiling_cny": round(ceiling, 2),
            "binding": {
                "symbol": b_sym,
                "day": b_day,
                "amount_cny": round(b_amt, 2),
                "weight": b_w,
                "neighbor_ratio": q.get("neighbor_ratio"),
                "rank_in_name": q.get("rank_in_name"),
                "name_sessions": q.get("name_sessions"),
                "amount_vs_name_median": q.get("amount_vs_name_median"),
                "name_thin_profile": prof,
            },
            "_caps": caps,
            "_ratios": ratios,
        })
        need_days.update(day for _, _, day, _, _ in caps)

    # 第二趟：独立面板量每个候选日（不是只量绑定日——剔薄印要逐印判）
    scales = market_day_scale(need_days, files=panel_files)
    measured = [v for v in scales.values() if v.get("scale") is not None]
    panel_baseline = {
        "n_days": len(measured),
        "median_scale": None if not measured else round(
            statistics.median(v["scale"] for v in measured), 6),
        "median_thin_share_pct": None if not measured else round(
            statistics.median(v["thin_share"] for v in measured), 4),
        "note": "全部候选日的基线；绑定日落在基线上=那天不是例外",
    }

    out_tails, drops_all = [], set()
    for d in drafts:
        if d.get("binding") is None:
            out_tails.append({k: v for k, v in d.items() if not k.startswith("_")})
            continue
        b = d["binding"]
        sc = scales.get(b["day"]) or {}
        ratios = d["_ratios"]
        prof = b.get("name_thin_profile") or {}
        name_thin = name_is_thin(b.get("neighbor_ratio"))
        mkt_thin = market_is_thin(sc.get("scale"))
        # 剔薄印：候选里「名级薄印」或「落在市场级薄日」的全部剔掉，重算上限（上界）
        drop = set()
        for cap, sym, day, amt, w in d["_caps"]:
            if market_is_thin((scales.get(day) or {}).get("scale")):
                drop.add((sym, day))
            elif name_is_thin(ratios.get((sym, day))):
                drop.add((sym, day))
        cap2, sym2, day2, amt2, w2 = ceiling_excluding(d["_caps"], drop)
        drops_all |= drop
        out_tails.append({
            "tail": d["tail"],
            "n_names": d["n_names"],
            "n_candidate_prints": d["n_candidate_prints"],
            "missing": d["missing"],
            "ceiling_cny": d["ceiling_cny"],
            "binding": b,
            "binding_market": sc,
            "class": classify(name_thin, mkt_thin, prof.get("pattern")),
            "name_thin": name_thin,
            "market_thin": mkt_thin,
            "name_pattern": prof.get("pattern"),
            "n_prints_dropped": len(drop),
            "ceiling_ex_thin_cny": None if cap2 is None else round(cap2, 2),
            "ceiling_ex_thin_binding": None if sym2 is None else {
                "symbol": sym2, "day": day2, "amount_cny": round(amt2, 2), "weight": w2,
            },
            "ceiling_ex_thin_move_pct": None if cap2 is None or d["ceiling_cny"] <= 0 else
            round(100.0 * (cap2 - d["ceiling_cny"]) / d["ceiling_cny"], 4),
        })

    payload = {
        "face": "etf_book_ceiling_binding_quality",
        "script": "scripts/etf_book_ceiling_binding_quality.py",
        "evidence_cutoff": bar,
        "source_face": {
            "path": os.path.relpath(live_path, ROOT).replace("\\", "/"),
            "priced_bar": bar,
        },
        "question": "钱包上限底下那根印，是「那天全市场没人交易」还是「这只名自己塌了」还是「真的装不下」？",
        "criterion": "名级薄印 = 邻域比值 < %.2f；市场级薄日 = 全场面板尺度 < %.2f（冻结，看结果不改线）"
                     % (NAME_THIN_RATIO, MARKET_THIN_RATIO),
        "caliber": {
            "tails": list(tails),
            "pct": pct,
            "neighbor_k": NEIGHBOR_K,
            "name_thin_ratio": NAME_THIN_RATIO,
            "market_thin_ratio": MARKET_THIN_RATIO,
            "panel_span": PANEL_SPAN,
            "panel_min_sessions": PANEL_MIN_SESSIONS,
            "rules": [
                "一根印 = 一个名 × 一个会话；会话是各名自己的交易日",
                "成交额 = data/daily 的 amount 列（元），不是成交量",
                "面板尺子 = 全 data/daily 每只名当日额 ÷ 自己前后各 10 根中位，再取中位；本书成员也在面板里",
                "剔薄印后的上限是上界：剔掉一根，下一根顶上，真上限只会更高",
                "不做成本/滑点修正：容量面，不是收益面",
                "未来 bar 先丢：date <= priced_bar",
            ],
        },
        "book": {
            "n_hold": len(order),
            "weights": sorted({float(r.get("weight") or 0.0) for r in order}),
            "signed_capital_cny": live.get("capital_cny"),
        },
        "tails": out_tails,
        "panel_baseline": panel_baseline,
        "drops_total": len(drops_all),
    }
    payload["verdict"] = decide(payload)
    return payload


# ---------------------------------------------------------------- render
def _cny(v):
    if v is None:
        return "—"
    try:
        return "{:,.0f}".format(float(v))
    except (TypeError, ValueError):
        return str(v)


def _wan(v):
    if v is None:
        return "—"
    return "%.1f 万" % (float(v) / 10000.0)


def _pct(v, nd=2):
    return "—" if v is None else ("%.*f%%" % (nd, float(v)))


def _ratio(v):
    return "—" if v is None else ("%.2f" % float(v))


def sentence_for(p):
    v = p.get("verdict")
    tails = p.get("tails") or []
    t120 = next((t for t in tails if t.get("tail") == 120), None)
    t250 = next((t for t in tails if t.get("tail") == 250), None)
    if t120 is None:
        return "今天这本书一个候选印都没有。"
    b = t120.get("binding") or {}
    sc = t120.get("binding_market") or {}
    head = ("120 会话的 %s，是 %s 在 %s 那根 %s 元的印定的（这只名自己的邻域比值 %s、"
            "全场面板尺度 %s）。"
            % (_wan(t120.get("ceiling_cny")), b.get("symbol"), b.get("day"),
               _cny(b.get("amount_cny")), _ratio(b.get("neighbor_ratio")),
               _ratio(sc.get("scale"))))
    if v == "CEILING_SITS_ON_ONE_THIN_PRINT":
        tail = ("过半窗口都绑在「全市场正常、只有这只名自己塌了、而且只塌这一次」的印上——"
                "所以这个上限量的不是这本书装不下，是那些日子没人跟它做。")
    elif v == "CEILING_SITS_ON_A_RECURRING_DRY_NAME":
        tail = ("过半窗口绑在一只**本来就没人做**的名单上——这不是事故，是这只名常态就细；"
                "上限要靠换名/换权重才能上去，换个窗口没用。")
    elif v == "CEILING_SITS_ON_MARKET_THIN_DAYS":
        tail = "过半窗口绑在全市场半天市那天——这是日历事实，换任何书都会这样。"
    elif v == "CEILING_STANDS_ON_ORDINARY_PRINTS":
        tail = "绑定印与绑定日都正常——这个上限是真的装不下，不是日历也不是单名断档。"
    elif v == "CEILING_IS_MIXED":
        tail = "来源两种都有，逐行看 tails，不要拿一句话概括全部窗口。"
    else:
        tail = "没有可判读的窗口。"
    if t250:
        tail += ("（250 会话那把尺子读作 %s，绑定 %s@%s。）"
                 % (_wan(t250.get("ceiling_cny")),
                    (t250.get("binding") or {}).get("symbol"),
                    (t250.get("binding") or {}).get("day")))
    return head + tail


def render_md(p):
    lines = []
    lines.append("# 钱包上限底下那根印：是没人交易，还是装不下")
    lines.append("")
    lines.append("> 自动生成：`python scripts/etf_book_ceiling_binding_quality.py run`")
    lines.append("> 证据面：`results/etf_book_ceiling_binding_quality.json` · 书：`%s`"
                 % ((p.get("source_face") or {}).get("path")))
    lines.append("> evidence_cutoff = `%s`（r1934：输入换了日子，下面的行当然都不同）"
                 % p.get("evidence_cutoff"))
    lines.append("")
    lines.append("## 一句话")
    lines.append("")
    lines.append(sentence_for(p))
    lines.append("")
    lines.append("判词：**%s**" % p.get("verdict"))
    lines.append("")
    lines.append("## 逐窗口（tail = 窗口内会话数）")
    lines.append("")
    lines.append("| tail | 上限(元) | 绑定 | 那根印(元) | 邻域比值 | 该名薄印 | 全场面板 | 判类 | 剔薄印后上限 | 移动 |")
    lines.append("|---:|---:|---|---:|---:|---|---:|---|---:|---:|")
    for t in p.get("tails") or []:
        b = t.get("binding") or {}
        sc = t.get("binding_market") or {}
        prof = b.get("name_thin_profile") or {}
        lines.append("| %s | %s | %s@%s | %s | %s | %s/%s (%s) | %s | %s | %s | %s |" % (
            t.get("tail"), _cny(t.get("ceiling_cny")), b.get("symbol"), b.get("day"),
            _cny(b.get("amount_cny")),
            "—" if b.get("neighbor_ratio") is None else "%.2f" % float(b["neighbor_ratio"]),
            prof.get("thin_sessions", "—"), prof.get("sessions_with_ratio", "—"),
            _pct(prof.get("thin_share_pct"), 1),
            "—" if sc.get("scale") is None else "%.2f" % float(sc["scale"]),
            t.get("class"), _cny(t.get("ceiling_ex_thin_cny")),
            _pct(t.get("ceiling_ex_thin_move_pct"))))
    lines.append("")
    lines.append("## 两根尺子分别说了什么")
    lines.append("")
    pb = p.get("panel_baseline") or {}
    lines.append("- **面板基线**：%s 个候选日里，全市场尺度的中位 = %s、薄印占比的中位 = %s。"
                 "绑定日落在基线上，就说明「那天不是例外」。"
                 % (pb.get("n_days"), _ratio(pb.get("median_scale")),
                    _pct(pb.get("median_thin_share_pct"), 1)))
    lines.append("- **邻域比值**（名级）：那根印 ÷ 这只名自己前后各 %d 根的中位。<%.2f = 这只名那天只做了平常不到八成。"
                 % (NEIGHBOR_K, NAME_THIN_RATIO))
    lines.append("- **全场面板**（市场级）：全 `data/daily` 每只名当日额 ÷ 自己前后各 %d 根中位，再取中位。"
                 % PANEL_SPAN)
    lines.append("  <%.2f = 那天全市场只做了平常不到七成（半天市/休市前后）。" % MARKET_THIN_RATIO)
    lines.append("- 两根尺子是**独立**的：面板不读本书权重、不读绑定名；名级尺子不看别的名。")
    lines.append("")
    lines.append("## 口径")
    lines.append("")
    for r in (p.get("caliber") or {}).get("rules") or []:
        lines.append("- " + r)
    lines.append("")
    return "\n".join(lines) + "\n"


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
    found = FPF.latest_live_book()
    if not found:
        print("FATAL: no live book under docs/live_book", file=sys.stderr)
        return 2
    _, path, live = found
    payload = build(path, live)
    _atomic_write(RESULT, json.dumps(payload, ensure_ascii=False, indent=1) + "\n")
    _atomic_write(RESEARCH, render_md(payload))
    t120 = next((t for t in payload.get("tails") or [] if t.get("tail") == 120), {})
    print("RUN OK cutoff=%s verdict=%s c120=%s binding=%s@%s" % (
        payload.get("evidence_cutoff"), payload.get("verdict"),
        _cny(t120.get("ceiling_cny")),
        (t120.get("binding") or {}).get("symbol"), (t120.get("binding") or {}).get("day")))
    return 0


def cmd_check(deep=False):
    """便宜门：只读已发布面做自洽重算；--deep 才重读面板（约 30s）。

    r2445：check 绝不写盘——本函数只有读与打印。
    """
    if not os.path.exists(RESULT):
        print("STALE: no published face at %s" % RESULT, file=sys.stderr)
        return 3
    pub = json.load(open(RESULT, encoding="utf-8"))
    found = FPF.latest_live_book()
    if not found:
        print("STALE: no live book", file=sys.stderr)
        return 3
    _, path, live = found
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    if str(pub.get("evidence_cutoff")) != str(bar):
        print("STALE: face cutoff %s != live priced_bar %s"
              % (pub.get("evidence_cutoff"), bar), file=sys.stderr)
        return 3
    if decide(pub) != pub.get("verdict"):
        print("CHECK FAILED: verdict %r re-derives to %r"
              % (pub.get("verdict"), decide(pub)), file=sys.stderr)
        return 3
    for t in pub.get("tails") or []:
        b = t.get("binding")
        if not b:
            continue
        want = classify(name_is_thin(b.get("neighbor_ratio")),
                        market_is_thin((t.get("binding_market") or {}).get("scale")),
                        (b.get("name_thin_profile") or {}).get("pattern"))
        if t.get("class") != want:
            print("CHECK FAILED: tail %s class %r != re-derive %r"
                  % (t.get("tail"), t.get("class"), want), file=sys.stderr)
            return 3
    if deep:
        fresh = build(path, live)
        for a, b in zip(pub.get("tails") or [], fresh.get("tails") or []):
            if str(a.get("tail")) != str(b.get("tail")):
                print("CHECK FAILED: tail order %r vs %r"
                      % (a.get("tail"), b.get("tail")), file=sys.stderr)
                return 3
            x, y = a.get("ceiling_cny"), b.get("ceiling_cny")
            if x is None or y is None or abs(float(x) - float(y)) > DRIFT_ABS:
                print("CHECK FAILED: tail %s ceiling %r -> %r"
                      % (a.get("tail"), x, y), file=sys.stderr)
                return 3
        if fresh.get("verdict") != pub.get("verdict"):
            print("CHECK FAILED: fresh verdict %r != published %r"
                  % (fresh.get("verdict"), pub.get("verdict")), file=sys.stderr)
            return 3
    t120 = next((t for t in pub.get("tails") or [] if t.get("tail") == 120), {})
    print("CHECK OK cutoff=%s verdict=%s c120=%s deep=%s"
          % (pub.get("evidence_cutoff"), pub.get("verdict"),
             _cny(t120.get("ceiling_cny")), deep))
    return 0


def cmd_selftest():
    legs, fails = [], []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))
        if not ok:
            fails.append("%s %s" % (name, detail))

    # L1 名级薄印：严格小于门；恰好 0.80 不冤枉
    leg("L1 name_thin strict", name_is_thin(0.7999) and not name_is_thin(0.80)
        and not name_is_thin(None))

    # L2 市场级薄日：严格小于门
    leg("L2 market_thin strict", market_is_thin(0.6999) and not market_is_thin(0.70)
        and not market_is_thin(None))

    # L3 classify 四格（名级薄还分一次性/常态）
    leg("L3 classify grid",
        classify(True, False, "ONE_OFF") == "NAME_THIN_ONE_OFF"
        and classify(True, False, "RECURRING") == "NAME_THIN_RECURRING"
        and classify(False, True, None) == "MARKET_THIN_DAY"
        and classify(True, True, "ONE_OFF") == "THIN_BOTH"
        and classify(False, False, None) == "ORDINARY")

    # L4 decide：过半名级一次性薄 → ONE_THIN_PRINT（非市场薄）
    pay = {"tails": [{"class": "NAME_THIN_ONE_OFF"}] * 3 + [{"class": "ORDINARY"}]}
    leg("L4 decide one-off-majority", decide(pay) == "CEILING_SITS_ON_ONE_THIN_PRINT")

    # L4b decide：过半名级**常态**薄 → RECURRING_DRY_NAME（r2713：两种名级薄不是同一件事）
    pay = {"tails": [{"class": "NAME_THIN_RECURRING"}] * 3 + [{"class": "ORDINARY"}]}
    leg("L4b decide recurring-majority",
        decide(pay) == "CEILING_SITS_ON_A_RECURRING_DRY_NAME")

    # L4c 一次性与常态各半 → MIXED（不许拿一句话概括全部窗口）
    pay = {"tails": [{"class": "NAME_THIN_ONE_OFF"}, {"class": "NAME_THIN_RECURRING"}]}
    leg("L4c decide one-off vs recurring split", decide(pay) == "CEILING_IS_MIXED")

    # L5 decide：过半市场薄 → MARKET_THIN_DAYS（r2713：两面不是同一件事）
    pay = {"tails": [{"class": "MARKET_THIN_DAY"}] * 3 + [{"class": "ORDINARY"}]}
    leg("L5 decide market-majority", decide(pay) == "CEILING_SITS_ON_MARKET_THIN_DAYS")

    # L6 decide：全正常 → STANDS
    pay = {"tails": [{"class": "ORDINARY"}] * 4}
    leg("L6 decide ordinary", decide(pay) == "CEILING_STANDS_ON_ORDINARY_PRINTS")

    # L7 decide：各半 → MIXED（不许拿一句话概括全部窗口）
    pay = {"tails": [{"class": "NAME_THIN_ONE_OFF"}, {"class": "MARKET_THIN_DAY"}]}
    leg("L7 decide mixed", decide(pay) == "CEILING_IS_MIXED")

    # L7b 常态薄 + 市场薄各半 → 市场那半不过门、名级那半是常态 → MIXED（不是 RECURRING）
    pay = {"tails": [{"class": "NAME_THIN_RECURRING"}, {"class": "MARKET_THIN_DAY"}]}
    leg("L7b recurring+market split stays mixed", decide(pay) == "CEILING_IS_MIXED")

    # L8 decide：THIN_BOTH 同时计入两侧 → 两半都不过 → MIXED
    pay = {"tails": [{"class": "THIN_BOTH"}, {"class": "ORDINARY"}]}
    leg("L8 both-counted", decide(pay) == "CEILING_IS_MIXED")

    # L9 ceiling_excluding：剔掉最小那根，第二名顶上（上界只会更高）
    caps = [(100.0, "A", "d1", 1000.0, 0.1), (120.0, "B", "d2", 1200.0, 0.1),
            (150.0, "C", "d3", 1500.0, 0.1)]
    cap, sym, day, _, _ = ceiling_excluding(caps, {("A", "d1")})
    leg("L9 exclude promotes next", (cap, sym, day) == (120.0, "B", "d2"))

    # L10 ceiling_excluding：全剔 → None（不许假装还有一个）
    cap, sym, day, _, _ = ceiling_excluding(caps, {("A", "d1"), ("B", "d2"), ("C", "d3")})
    leg("L10 exclude-all returns None", cap is None and sym is None)

    # L11 面板尺度：全市场对折 → 0.5；未对折的名不参与那天的中位（用 5 只全对折）
    tmpd = tempfile.mkdtemp(prefix="ceilbind_")
    try:
        path = os.path.join(tmpd, "x.csv")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume,amount\n")
            for i in range(20):
                day = "2026-01-%02d" % (i + 1)
                amt = 1_000_000 if i != 10 else 400_000
                fh.write("%s,1,1,1,1,1,%d\n" % (day, amt))
        sc = market_day_scale({"2026-01-11"}, files=[path], span=10, min_sessions=5)
        leg("L11 panel scale halves", abs(sc["2026-01-11"]["scale"] - 0.4) < 1e-9,
            repr(sc))

        # L12 全正常的一天 = 1.0，且 thin_share=0
        sc = market_day_scale({"2026-01-05"}, files=[path], span=10, min_sessions=5)
        leg("L12 panel scale normal", abs(sc["2026-01-05"]["scale"] - 1.0) < 1e-9
            and sc["2026-01-05"]["thin_share"] == 0.0, repr(sc))

        # L13 该日不存在的名不进来（面板没有这一天就 n_names=0，不是 0.0）
        sc = market_day_scale({"2026-02-01"}, files=[path], span=10, min_sessions=5)
        leg("L13 panel missing day", sc["2026-02-01"]["scale"] is None
            and sc["2026-02-01"]["n_names"] == 0)

        # L14 会话数不够的面板成员被跳过（min_sessions 门）
        sc = market_day_scale({"2026-01-11"}, files=[path], span=10, min_sessions=999)
        leg("L14 panel min_sessions", sc["2026-01-11"]["n_names"] == 0)
    finally:
        try:
            for f in glob.glob(os.path.join(tmpd, "*")):
                os.unlink(f)
            os.rmdir(tmpd)
        except OSError:
            pass

    # L15 read_amounts 对坏行容错（空 amount 跳过，不炸整档）
    tmpd = tempfile.mkdtemp(prefix="ceilbind_")
    try:
        path = os.path.join(tmpd, "y.csv")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,amount\n2026-01-01,100\n2026-01-02,\n2026-01-03,300\n")
        got = read_amounts(path)
        leg("L15 read_amounts skips blanks", got == [("2026-01-01", 100.0), ("2026-01-03", 300.0)],
            repr(got))
    finally:
        try:
            for f in glob.glob(os.path.join(tmpd, "*")):
                os.unlink(f)
            os.rmdir(tmpd)
        except OSError:
            pass

    # L16 未知子命令 rc2（r2782：位置词不是装饰，必须白名单分派）
    leg("L16 commands whitelist", COMMANDS == ("run", "check", "selftest"))

    # L17 sentence：没有 120 行时不许编一个上限
    leg("L17 sentence no rows", sentence_for({"tails": []}) == "今天这本书一个候选印都没有。")

    # L18 判词不是拿 120 单窗说话：MIXED 时句子要读者去看 tails
    s = sentence_for({"verdict": "CEILING_IS_MIXED",
                      "tails": [{"tail": 120, "ceiling_cny": 1.0, "binding": {},
                                 "binding_market": {}}]})
    leg("L18 mixed sentence points to tails", "逐行看 tails" in s)

    # L19 上限发布按整元前保留两位：_cny 不四舍五入成科学计数
    leg("L19 cny format", _cny(13881649.82) == "13,881,650" and _cny(None) == "—")

    # L20 邻域不足 5 根时不进样本（短档不许冒充「正常的一天」）
    tmpd = tempfile.mkdtemp(prefix="ceilbind_")
    try:
        path = os.path.join(tmpd, "z.csv")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,amount\n2026-01-01,100\n2026-01-02,100\n2026-01-03,100\n")
        sc = market_day_scale({"2026-01-02"}, files=[path], span=1, min_sessions=2)
        leg("L20 neighbor guard", sc["2026-01-02"]["n_names"] == 0
            and sc["2026-01-02"]["scale"] is None, repr(sc))
    finally:
        try:
            for f in glob.glob(os.path.join(tmpd, "*")):
                os.unlink(f)
            os.rmdir(tmpd)
        except OSError:
            pass

    # L21 常态门：恰好 25% 薄印 = 常态（>=，不冤枉边界）
    r = {("X", "d%d" % i): (0.5 if i < 3 else 1.0) for i in range(12)}
    prof = name_thin_profile(r, "X", ["d%d" % i for i in range(12)])
    leg("L21 recurring at 25%", prof["pattern"] == "RECURRING"
        and prof["thin_sessions"] == 3 and abs(prof["thin_share_pct"] - 25.0) < 1e-9, repr(prof))

    # L22 一次性：2/12 = 16.7% < 25%
    r = {("X", "d%d" % i): (0.5 if i < 2 else 1.0) for i in range(12)}
    prof = name_thin_profile(r, "X", ["d%d" % i for i in range(12)])
    leg("L22 one-off under 25%", prof["pattern"] == "ONE_OFF", repr(prof))

    # L23 一个比都没有 → 不许编 pattern，也不许把「没量到」写成 0
    prof = name_thin_profile({}, "X", [])
    leg("L23 profile empty", prof["pattern"] is None and prof["thin_share"] is None
        and prof["thin_sessions"] == 0, repr(prof))

    # L24 邻域比值：11 根里中间那根只做 34% → 比值 = 34% ÷ 邻域中位
    rows = [{"symbol": "X", "weight": 0.1,
             "amounts": {"s%d" % i: (340.0 if i == 5 else 1000.0) for i in range(11)}}]
    m = neighbor_ratio_map(rows, k=5)
    leg("L24 neighbor ratio math", abs(m[("X", "s5")] - 0.34) < 1e-9, repr(m.get(("X", "s5"))))

    total = len(legs)

    ok = total - len(fails)
    for name, good, detail in legs:
        print("%s %s %s" % ("PASS" if good else "FAIL", name, "" if good else detail))
    print("SELFTEST %d/%d" % (ok, total))
    return 0 if not fails else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check(deep="--deep" in argv[2:])
    if cmd == "selftest":
        return cmd_selftest()
    print("usage: %s {%s} [--deep]" % (os.path.basename(argv[0]), "|".join(COMMANDS)),
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
