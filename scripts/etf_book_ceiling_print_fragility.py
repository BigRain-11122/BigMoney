#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""etf_book_ceiling_print_fragility.py — 钱包上限是被哪「一根印」定住的？

法源：r1850（自检只重算自己）+ r2694/r2772（thin-day census 的严格上限）+ r2605
（格子的个数不是证据的个数）+ gate-rigor（一个闸的标定依据是什么）。

问题
----
`etf_book_thin_day_census.strict_ceiling` 给出 13,881,650 元：

    ceiling = min_{name} ( pct * min_{session in 120} amount_name(session) / weight_name )

读者看到的是一个**点估计**，签的是钱包。但它其实是 **600 个候选值（5 名 × 120 根印）
里的最小值**——一个极端次序统计量。极端次序统计量没有「误差棒」，它有「替换者」：

  * 如果那根印是半个交易日（半天市 / 停牌复牌首日 / 一次错价），上限不是 1388 万，
    而是「第二细的那根印」给出的数；
  * 如果整个 120 窗里只有一根印贴着地板，那这个上限是**一根印**的事；
  * 如果底部是一片「架子」（很多根印都在同一高度），那这个上限才是这本书的容量。

本面不重算上限（那是 r2772 的面），只回答**这个数字有多稳**。

做法
----
1. 对每个持仓名，取 priced_bar 之前 120 个交易日的成交额（`data/daily/<sh|sz><code>.csv`
   的 `amount` 列），算出每个「名 × 会话」贡献的候选上限
   `cap_i(d) = pct * amount_i(d) / w_i`。
2. **绑定印**：600 个候选里的最小值 + 它落在自己那个名 120 根印里的名次。
3. **留一法**：剔掉这一根印，看下一个最小值是多少 → 上限移动多少 %。
4. **抗噪尺子**：把「最小值」换成 1%/2%/5%/10%/25%/50% 分位，看上限怎么爬。
   （min 是 0% 分位；一条陡的爬升曲线 = 一根印的事。）
5. **人群**：有多少根印落在上限的 1%/5%/10%/25% 之内。
6. **上限自己的路**：对最近 20 个 bar 各算一次 trailing-120 上限，看它这一路上
   上下摆了多少、绑定印换过几次。

冻结判词（跑之前写死，看结果不改线）
------------------------------------
  CEILING_IS_ONE_PRINT     留一法移动 >= 10% 且绑定印是它自己名字下最细的 <=5 根之一
  CEILING_SITS_ON_A_SHELF  其余（底部有架子）

口径（写明，不藏）
------------------
1. 一根印 = 一个「名 × 会话」。会话是各名自己的交易日，停牌日不约束（与 r2772 同）。
2. 成交额 = `amount` 列（元），不是成交量、不是成交笔数。
3. pct = 5% 参与率，与 r2772 冻结口径一致；改 pct 只等比缩放上限，不改相对结构。
4. **薄印剔除是阶梯不是阈值**：一根印低于邻域中位的 80%/70%/60%/50% 四档都印出来。
   真正的半天市只有邻域一半左右，而一个只是波动大的名字也会有一堆 0.8× 的日子——
   只报一档等于把「波动」冒充成「半天」（gate-rigor：阈值必须有标定依据）。
5. 不做任何成本/滑点修正——这是「能不能买进去」的容量面，不是收益面。
6. 未来 bar 一律先丢（`date <= priced_bar`）。

Usage:
  python scripts/etf_book_ceiling_print_fragility.py run        # derive + publish json & md
  python scripts/etf_book_ceiling_print_fragility.py check      # cheap drift check
  python scripts/etf_book_ceiling_print_fragility.py selftest   # offline arithmetic legs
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

import etf_book_thin_day_census as TDC   # 复用上限算术，禁重写（reuse, never re-type）

LIVE_DIR = os.path.join(ROOT, "docs", "live_book")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULT = os.path.join(ROOT, "results", "etf_book_ceiling_print_fragility.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_CEILING_PRINT_FRAGILITY.md")
CENSUS_FACE = os.path.join(ROOT, "results", "etf_book_thin_day_census.json")

TAIL = 120                                  # 与 r2772 冻结口径一致
PCT = 0.05                                  # 5% 参与率
RULER_QUANTILES = (0.0, 0.01, 0.02, 0.05, 0.10, 0.25, 0.50)
CROWD_TOLS = (0.01, 0.05, 0.10, 0.25)
PATH_BARS = 20                              # 上限自己的路：最近 20 个样本 bar
PATH_STRIDE = 20                            # 每 20 个会话取一个样本（120 窗重叠 100 根，逐点差不是独立观测）
DROP_ONE_MOVE = 0.10                        # 留一法移动 >=10% = 一根印的事
THIN_RANK_MAX = 5                           # 绑定印是自己名字下最细的 <=5 根之一
NEIGHBOR_K = 5                              # 邻域比值取前后各 5 根
# 「疑似半天」不是一个是非题，是一条阶梯：真正的半天市只有邻域的一半左右，而一个
# 只是「波动大」的名字也会有很多 0.8× 的日子。单报一个数会把波动冒充成半天（gate-rigor：
# 阈值必须有标定依据），所以这里把整条阶梯印出来，让读者自己看从哪一档开始变。
THIN_RATIOS = (0.80, 0.70, 0.60, 0.50)
DRIFT_ABS = 0.5                             # 与 r2772 发布面对账容差（整元）


# ---------------------------------------------------------------- inputs
def latest_live_book():
    """Newest LIVE-BOOK-*.json by evidence_cutoff (not by mtime)."""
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
    """{date: amount_cny} for every session on disk (no truncation). None if unusable."""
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
    out = {}
    for d, a in zip(df["date"].astype(str), df["amount"].astype(float)):
        out[d] = a
    return out


def window_rows(order, series_by_symbol, bar, tail=TAIL):
    """Build rows in TDC's shape using each name's own trailing `tail` sessions <= bar."""
    rows, missing = [], []
    for r in order:
        sym = str(r.get("symbol"))
        w = float(r.get("weight") or 0.0)
        s = series_by_symbol.get(sym)
        if not s:
            missing.append(sym)
            continue
        days = sorted(d for d in s if d <= bar)
        if len(days) < tail:
            missing.append(sym)
            continue
        days = days[-tail:]
        rows.append({"symbol": sym, "weight": w, "price": r.get("price"),
                     "amounts": {d: s[d] for d in days}})
    return rows, missing


# ---------------------------------------------------------------- core arithmetic
def quantile(vals, q):
    """Linear-interpolation quantile (pandas-compatible), same convention as TDC.p10."""
    xs = sorted(vals)
    if not xs:
        return None
    if q <= 0.0:
        return xs[0]
    if q >= 1.0:
        return xs[-1]
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def candidate_caps(rows, pct=PCT):
    """Every (name, session) as a capital ceiling: [(cap, symbol, day, amount, weight), ...]."""
    out = []
    for r in rows:
        w = r.get("weight") or 0.0
        if w <= 0:
            continue
        for d, amt in (r.get("amounts") or {}).items():
            if amt is None or amt <= 0:
                continue
            out.append((pct * amt / w, r["symbol"], d, amt, w))
    out.sort(key=lambda t: (t[0], t[1], t[2]))
    return out


def binding_print(caps):
    return caps[0] if caps else None


def leave_one_out(caps, symbol, day):
    for t in caps:
        if not (t[1] == symbol and t[2] == day):
            return t
    return None


def print_quality(rows, symbol, day, k=NEIGHBOR_K):
    """How thin is this print inside its own name's window, and vs its neighbours?"""
    for r in rows:
        if r["symbol"] != symbol:
            continue
        amts = r.get("amounts") or {}
        days = sorted(amts)
        if day not in amts:
            return None
        vals = [amts[d] for d in days]
        amount = amts[day]
        rank = sum(1 for v in vals if v < amount) + 1        # 1 = thinnest
        i = days.index(day)
        neigh = vals[max(0, i - k):i] + vals[i + 1:i + 1 + k]
        med = statistics.median(neigh) if neigh else None
        return {
            "symbol": symbol,
            "day": day,
            "amount_cny": round(amount, 2),
            "name_sessions": len(vals),
            "rank_in_name": rank,
            "rank_pct": round(100.0 * rank / len(vals), 4),
            "amount_vs_name_median": None if not statistics.median(vals) else round(amount / statistics.median(vals), 6),
            "amount_vs_name_p10": None if not quantile(vals, 0.10) else round(amount / quantile(vals, 0.10), 6),
            "neighbor_sessions": len(neigh),
            "neighbor_median_cny": None if med is None else round(med, 2),
            "neighbor_ratio": None if not med else round(amount / med, 6),
        }
    return None


def ruler_ladder(rows, pct=PCT, quantiles=RULER_QUANTILES):
    """Ceiling under a quantile-of-amounts ruler instead of the minimum."""
    out = []
    for q in quantiles:
        best, best_sym = None, None
        for r in rows:
            w = r.get("weight") or 0.0
            amts = r.get("amounts") or {}
            if w <= 0 or not amts:
                continue
            am = quantile(list(amts.values()), q)
            if am is None or am <= 0:
                continue
            cap = pct * am / w
            if best is None or cap < best:
                best, best_sym = cap, r["symbol"]
        out.append({"quantile": q,
                    "ceiling_cny": None if best is None else round(best, 0),
                    "symbol": best_sym})
    return out


def crowd(caps, ceiling, tols=CROWD_TOLS):
    """How many prints sit within each tolerance of the line?"""
    out = {}
    for tol in tols:
        line = ceiling * (1.0 + tol)
        out["within_%dpct" % int(round(tol * 100))] = sum(1 for t in caps if t[0] <= line)
    return out


def thin_print_suspects(rows, k=NEIGHBOR_K, ratio=0.80):
    """{(symbol, day)} whose amount is below `ratio` x its neighbours' median.

    A half day, a post-suspension first session or a truncated print all look like this --
    but so does an ordinary volatile name on a quiet day. That is exactly why the caller
    prints the whole ladder over THIN_RATIOS instead of picking one threshold.
    """
    out = set()
    for r in rows:
        amts = r.get("amounts") or {}
        days = sorted(amts)
        vals = [amts[d] for d in days]
        for i, d in enumerate(days):
            neigh = vals[max(0, i - k):i] + vals[i + 1:i + 1 + k]
            if not neigh:
                continue
            med = statistics.median(neigh)
            if med > 0 and vals[i] < ratio * med:
                out.add((r["symbol"], d))
    return out


def ceiling_ex_suspects(caps, suspects):
    """Ceiling with every suspect print dropped, and its binding print."""
    keep = [t for t in caps if (t[1], t[2]) not in suspects]
    return keep[0] if keep else None


def thin_filter_ladder(rows, caps, ceiling, ratios=THIN_RATIOS):
    """One row per ratio: how many prints get dropped and where the ceiling lands."""
    out = []
    for ratio in ratios:
        sus = thin_print_suspects(rows, ratio=ratio)
        ex = ceiling_ex_suspects(caps, sus)
        out.append({
            "ratio": ratio,
            "n_suspects": len(sus),
            "pct_suspects": round(100.0 * len(sus) / max(1, len(caps)), 4),
            "ceiling_cny": None if ex is None else round(ex[0], 0),
            "symbol": None if ex is None else ex[1],
            "day": None if ex is None else ex[2],
            "move_pct": None if (ex is None or ceiling <= 0)
                        else round(100.0 * (ex[0] - ceiling) / ceiling, 6),
        })
    return out


def sample_bars(all_days, n=PATH_BARS, stride=PATH_STRIDE):
    """Newest bar first, then every `stride` sessions back; returned ascending."""
    days = sorted(all_days)
    picked = days[::-1][::stride][:n]
    return sorted(picked)


def ceiling_path(order, series_by_symbol, bars, tail=TAIL, pct=PCT):
    """Ceiling recomputed at each of the last `bars` bar dates (trailing-120 each time).

    `n_names` is published per row because a bar where some names have no 120-session
    history is a DIFFERENT book (r2713: the same key on two books is two objects) -- its
    ceiling is not comparable with today's and path_stats must say so.
    """
    out = []
    for b in bars:
        rows, missing = window_rows(order, series_by_symbol, b, tail=tail)
        if not rows:
            out.append({"bar": b, "ceiling_cny": None, "symbol": None, "day": None,
                        "n_names": 0, "missing": missing})
            continue
        sc, sym, day = TDC.strict_ceiling(rows, pct=pct)
        out.append({"bar": b, "ceiling_cny": None if sc is None else round(sc, 0),
                    "symbol": sym, "day": day, "n_names": len(rows), "missing": missing})
    return out


def path_stats(path):
    """Stability of the ceiling along its own path.

    Two readings, both printed: `all` (every sampled bar) and `complete` (only bars where
    every name had a full 120-session window).  The complete reading is the comparable one;
    the all reading is what a reader would get if they did not check the book's identity.
    """
    if not path:
        return {"n": 0}
    max_names = max((p.get("n_names") or 0) for p in path)

    def _block(rows):
        vals = [p["ceiling_cny"] for p in rows if p["ceiling_cny"] is not None]
        if not vals:
            return {"n": 0}
        syms = [p["symbol"] for p in rows if p["symbol"]]
        days = [p["day"] for p in rows if p["day"]]
        med = statistics.median(vals)
        return {
            "n": len(vals),
            "min_cny": min(vals),
            "median_cny": round(med, 0),
            "max_cny": max(vals),
            "range_pct_of_median": round(100.0 * (max(vals) - min(vals)) / med, 4),
            "n_distinct_binding_symbol": len(set(syms)),
            "n_distinct_binding_day": len(set(days)),
            "n_bars_binding_changed": sum(1 for a, b in zip(syms, syms[1:]) if a != b),
            "latest_cny": vals[-1],
            "oldest_cny": vals[0],
        }

    out = {"max_names": max_names}
    out["all"] = _block(path)
    out["complete"] = _block([p for p in path if (p.get("n_names") or 0) == max_names])
    out.update(out["complete"] if out["all"].get("n") else {})
    return out


def decide(payload):
    """Pure function: verdict from the face's own published readings (r1934).

    A green light needs BOTH: dropping the single thinnest print moves the ceiling by
    >= DROP_ONE_MOVE, AND that print is one of the thinnest THIN_RANK_MAX inside its own
    name. Either alone is not a story -- a thin print that nobody else is near is still a
    shelf if the second print is just as thin (drop-one would not move it).
    """
    loo = payload.get("leave_one_out") or {}
    b = payload.get("binding") or {}
    move = loo.get("move_pct")
    rank = b.get("rank_in_name")
    if move is None or rank is None:
        return "CEILING_UNDERDETERMINED"
    if float(move) >= 100.0 * DROP_ONE_MOVE and int(rank) <= THIN_RANK_MAX:
        return "CEILING_IS_ONE_PRINT"
    return "CEILING_SITS_ON_A_SHELF"


# ---------------------------------------------------------------- build
def build(live_path, live, series_by_symbol=None, tail=TAIL, pct=PCT, path_bars=PATH_BARS):
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    order = live.get("order") or []
    if series_by_symbol is None:
        series_by_symbol = {}
        for r in order:
            s = full_series(str(r.get("symbol")))
            if s:
                series_by_symbol[str(r.get("symbol"))] = s

    rows, missing = window_rows(order, series_by_symbol, bar, tail=tail)
    caps = candidate_caps(rows, pct=pct)
    if not caps:
        return {"face": "etf_book_ceiling_print_fragility",
                "evidence_cutoff": bar, "verdict": "NO_CANDIDATE_PRINT",
                "missing": missing, "rows": []}

    ceiling, b_sym, b_day, b_amt, b_w = binding_print(caps)
    loo = leave_one_out(caps, b_sym, b_day)
    loo_cap = loo[0] if loo else None
    move_pct = None if loo_cap is None or ceiling <= 0 else 100.0 * (loo_cap - ceiling) / ceiling

    quality = print_quality(rows, b_sym, b_day)

    # union of session dates across names, for the path
    all_days = set()
    for s in series_by_symbol.values():
        all_days.update(d for d in s if d <= bar)
    bars = sample_bars(all_days)
    path = ceiling_path(order, series_by_symbol, bars, tail=tail, pct=pct)

    suspects = thin_print_suspects(rows)          # 供绑定印的邻域读数使用（阶梯见下）
    ladder = thin_filter_ladder(rows, caps, ceiling)

    payload = {
        "face": "etf_book_ceiling_print_fragility",
        "script": "scripts/etf_book_ceiling_print_fragility.py",
        "evidence_cutoff": bar,
        "source_face": {
            "path": os.path.relpath(live_path, ROOT).replace("\\", "/"),
            "priced_bar": bar,
        },
        "question": "13,881,650 元这个钱包上限，是被哪一根印定住的？剔掉它上限是多少？换抗噪尺子还站得住吗？",
        "criterion": "留一法移动 >= %.0f%% 且绑定印是自己名字下最细的 <=%d 根之一 = 一根印的事；"
                     "绝对额先舍到整元（r2697）；比率 1e-6。" % (100.0 * DROP_ONE_MOVE, THIN_RANK_MAX),
        "caliber": {
            "tail_sessions": tail,
            "pct": pct,
            "path_bars": path_bars,
            "path_stride": PATH_STRIDE,
            "thin_ratios": list(THIN_RATIOS),
            "ruler_quantiles": list(RULER_QUANTILES),
            "crowd_tolerances": list(CROWD_TOLS),
            "rules": [
                "一根印 = 一个名 × 一个会话；会话是各名自己的交易日，停牌日不约束",
                "成交额 = data/daily 的 amount 列（元），不是成交量",
                "pct 只等比缩放上限，不改相对结构",
                "不做成本/滑点修正：这是买不买得进的容量面，不是收益面",
                "未来 bar 先丢：date <= priced_bar",
                "路径的相邻样本重叠 %d 根（tail %d - stride %d），逐点差不是独立观测"
                % (tail - PATH_STRIDE, tail, PATH_STRIDE),
            ],
        },
        "book": {
            "n_hold": len(rows),
            "weights": sorted({r["weight"] for r in rows}),
            "signed_capital_cny": live.get("capital_cny"),
        },
        "n_candidate_prints": len(caps),
        "ceiling_cny": round(ceiling, 0),
        "binding": dict(quality or {}, symbol=b_sym, day=b_day,
                        amount_cny=round(b_amt, 2), weight=b_w,
                        cap_cny=round(ceiling, 0)),
        "leave_one_out": {
            "ceiling_cny": None if loo_cap is None else round(loo_cap, 0),
            "symbol": None if loo is None else loo[1],
            "day": None if loo is None else loo[2],
            "amount_cny": None if loo is None else round(loo[3], 2),
            "move_pct": None if move_pct is None else round(move_pct, 6),
        },
        "rulers": ruler_ladder(rows, pct=pct),
        "crowd": crowd(caps, ceiling),
        "half_day_suspects": {
            "binding_neighbor_ratio": (quality or {}).get("neighbor_ratio"),
            "pairs": ["%s@%s" % (s, d) for s, d in sorted(suspects)],
        },
        "thin_print_filter": ladder,
        "ceiling_path": path,
        "path_stats": path_stats(path),
        "missing": missing,
        "generated": None,   # 运行时元数据，不参与 check
    }
    payload["verdict"] = decide(payload)
    payload["sentence"] = sentence_for(payload)
    return payload


def sentence_for(p):
    b = p.get("binding") or {}
    loo = p.get("leave_one_out") or {}
    ps = p.get("path_stats") or {}
    v = p.get("verdict")
    if v == "NO_CANDIDATE_PRINT":
        return "没有任何候选印：持仓名没有可用成交额面板。"
    if v == "CEILING_UNDERDETERMINED":
        return "留一法或名次缺失，上限不稳定到无法判定。"
    head = ("上限 %s 元被 %s 在 %s 的一根印（成交额 %s 元，%s 名下第 %s 细）定住；"
            "剔掉它上限变成 %s 元（+%.2f%%）"
            % (_cny(p.get("ceiling_cny")), b.get("symbol"), b.get("day"), _cny(b.get("amount_cny")),
               b.get("symbol"), b.get("rank_in_name"), _cny(loo.get("ceiling_cny")),
               loo.get("move_pct") or 0.0))
    tail = ""
    if ps.get("n"):
        tail = ("；最近 %d 个 bar 上这条上限在 %s ~ %s 元之间摆（中位 %s），绑定名换过 %d 次。"
                % (ps["n"], _cny(ps.get("min_cny")), _cny(ps.get("max_cny")),
                   _cny(ps.get("median_cny")), ps.get("n_bars_binding_changed", 0)))
    lad = p.get("thin_print_filter") or []
    if lad:
        r = lad[0]
        tail += (" 按「< 邻域 %.0f%%」剔薄印：%d 根（%.1f%%）→ 上限 %s 元（+%.2f%%）。"
                 % (100.0 * r["ratio"], r["n_suspects"], r["pct_suspects"],
                    _cny(r["ceiling_cny"]), r["move_pct"] or 0.0))
    if v == "CEILING_IS_ONE_PRINT":
        return head + "→ 这是一根印的事，不是一个容量。" + tail
    return head + "→ 底部有架子，这个数不靠单根印。" + tail


def _cny(v):
    if v is None:
        return "—"
    return "{:,.0f}".format(float(v))


# ---------------------------------------------------------------- render
def render_md(p):
    b = p.get("binding") or {}
    loo = p.get("leave_one_out") or {}
    ps = p.get("path_stats") or {}
    L = []
    L.append("# 钱包上限是一根印的事吗？（%s）" % p.get("evidence_cutoff"))
    L.append("")
    L.append("> %s" % p.get("question"))
    L.append("")
    L.append("**判词：`%s`**" % p.get("verdict"))
    L.append("")
    L.append(p.get("sentence") or "")
    L.append("")
    L.append("## 1. 定住上限的那根印")
    L.append("")
    L.append("| 项 | 值 |")
    L.append("|---|---|")
    L.append("| 上限（严格容量） | **%s 元** |" % _cny(p.get("ceiling_cny")))
    L.append("| 绑定名 | %s |" % b.get("symbol"))
    L.append("| 绑定日 | %s |" % b.get("day"))
    L.append("| 当日成交额 | %s 元 |" % _cny(b.get("amount_cny")))
    L.append("| 权重 | %s |" % b.get("weight"))
    L.append("| 名下会话数 | %s |" % b.get("name_sessions"))
    L.append("| 名次（1=最细） | **%s / %s**（第 %.1f 百分位） |"
             % (b.get("rank_in_name"), b.get("name_sessions"), b.get("rank_pct") or 0.0))
    L.append("| 对名下中位 | %s× |" % b.get("amount_vs_name_median"))
    L.append("| 对名下 p10 | %s× |" % b.get("amount_vs_name_p10"))
    L.append("| 对邻域中位 | %s×（邻域 %s 根，中位 %s 元） |"
             % (b.get("neighbor_ratio"), b.get("neighbor_sessions"), _cny(b.get("neighbor_median_cny"))))
    L.append("")
    if b.get("neighbor_ratio") is not None and b["neighbor_ratio"] < THIN_RATIOS[0]:
        L.append("> ⚠ 绑定日成交额只有邻域中位的 **%.1f%%**——低于 %.0f%% 线，疑似半天市/停牌复牌首日/截断。"
                 % (100.0 * b["neighbor_ratio"], 100.0 * THIN_RATIOS[0]))
        L.append("")
    L.append("## 2. 留一法：剔掉这一根印")
    L.append("")
    L.append("| 项 | 值 |")
    L.append("|---|---|")
    L.append("| 下一个最小值 | **%s 元** |" % _cny(loo.get("ceiling_cny")))
    L.append("| 新绑定 | %s @ %s（成交额 %s 元） |"
             % (loo.get("symbol"), loo.get("day"), _cny(loo.get("amount_cny"))))
    L.append("| 上限移动 | **+%.2f%%** |" % (loo.get("move_pct") or 0.0))
    L.append("")
    ex = p.get("ex_halves_binding") or {}
    L.append("## 2b. 薄印剔除阶梯（一个阈值不是事实，是一条线）")
    L.append("")
    L.append("| 阈值（< 邻域中位） | 疑似印 | 占比 | 剔后上限（元） | 新绑定 | 相对全量 |")
    L.append("|---|---|---|---|---|---|")
    for r in p.get("thin_print_filter") or []:
        L.append("| %.0f%% | %d | %.1f%% | %s | %s @ %s | **+%.2f%%** |"
                 % (100.0 * r["ratio"], r["n_suspects"], r["pct_suspects"], _cny(r["ceiling_cny"]),
                    r["symbol"], r["day"], r["move_pct"] or 0.0))
    L.append("")
    L.append("> 真正的半天市只有邻域一半左右；一个只是波动大的名字也会有一堆 0.8× 的日子。"
             "阶梯陡说明「剔薄印」这件事本身有争议，阶梯平说明绑定印确实细。")
    L.append("")
    L.append("## 3. 抗噪尺子：把「最小值」换成分位")
    L.append("")
    L.append("| 分位 | 上限（元） | 绑定名 | 相对 min |")
    L.append("|---|---|---|---|")
    base = p.get("ceiling_cny") or 1.0
    for r in p.get("rulers") or []:
        v = r.get("ceiling_cny")
        L.append("| %.0f%% | %s | %s | %s |"
                 % (100.0 * r["quantile"], _cny(v), r.get("symbol"),
                    "—" if v is None else "%.2f×" % (v / base)))
    L.append("")
    L.append("一条陡的爬升曲线 = 一根印的事；一条平的路 = 底部有架子。")
    L.append("")
    L.append("## 4. 人群：多少根印贴着线")
    L.append("")
    L.append("| 容差 | 候选印数 |")
    L.append("|---|---|")
    for k, v in (p.get("crowd") or {}).items():
        L.append("| %s | %s |" % (k, v))
    L.append("")
    L.append("（候选印总数 %s。）" % p.get("n_candidate_prints"))
    L.append("")
    L.append("## 5. 上限自己的路（最近 %s 个 bar）" % (p.get("caliber") or {}).get("path_bars"))
    L.append("")
    ca = ps.get("complete") or {}
    aa = ps.get("all") or {}
    if ca.get("n"):
        L.append("**只算成分完整的 bar**（%d 个名都在）：min **%s** / 中位 **%s** / max **%s** 元"
                 "（摆幅 %.2f%% of 中位）；绑定名换过 **%d** 次、绑定日 **%d** 个不同。"
                 % (ps.get("max_names") or 0, _cny(ca.get("min_cny")), _cny(ca.get("median_cny")),
                    _cny(ca.get("max_cny")), ca.get("range_pct_of_median") or 0.0,
                    ca.get("n_bars_binding_changed") or 0, ca.get("n_distinct_binding_day") or 0))
    if aa.get("n") and aa.get("n") != ca.get("n"):
        L.append("")
        L.append("> 全样本（含成分不全的 bar）：min %s / 中位 %s / max %s 元，共 %d 个 bar。"
                 "成分不全的 bar 是**另一本书**（r2713），它的上限与今天不可比。"
                 % (_cny(aa.get("min_cny")), _cny(aa.get("median_cny")), _cny(aa.get("max_cny")),
                    aa.get("n")))
    L.append("")
    L.append("| bar | 名数 | 上限（元） | 绑定名 | 绑定日 |")
    L.append("|---|---|---|---|---|")
    for r in p.get("ceiling_path") or []:
        L.append("| %s | %s | %s | %s | %s |" % (r.get("bar"), r.get("n_names"),
                                                 _cny(r.get("ceiling_cny")),
                                                 r.get("symbol"), r.get("day")))
    L.append("")
    L.append("## 6. 口径与未做")
    L.append("")
    for rule in (p.get("caliber") or {}).get("rules") or []:
        L.append("- %s" % rule)
    L.append("- 未做：半天市日历核对（本面只给邻域比值，不自称知道哪一天是半天市）；")
    L.append("  未做：跨 pct 的敏感性（pct 只等比缩放，结构不变）；未做：收益面/成本面。")
    L.append("")
    if p.get("missing"):
        L.append("缺失名：%s" % ", ".join(p["missing"]))
        L.append("")
    L.append("---")
    L.append("")
    L.append("生成：`python scripts/etf_book_ceiling_print_fragility.py run`　·　"
             "结果面：`results/etf_book_ceiling_print_fragility.json`")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- write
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


def cmd_run():
    found = latest_live_book()
    if not found:
        print("no LIVE-BOOK-*.json under %s" % LIVE_DIR, file=sys.stderr)
        return 2
    _, path, live = found
    try:
        payload = build(path, live)
    except Exception as exc:                       # 机制故障原样上报
        print("build failed: %r" % (exc,), file=sys.stderr)
        return 2
    import datetime
    payload["generated"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    _atomic_write(RESULT, json.dumps(payload, ensure_ascii=False, indent=1) + "\n")
    _atomic_write(RESEARCH, render_md(payload))
    print("CEILING-PRINT-FRAGILITY %s cutoff=%s prints=%d"
          % (payload["verdict"], payload.get("evidence_cutoff"), payload.get("n_candidate_prints", 0)))
    print("  ceiling=%s  binding=%s@%s(rank %s/%s)  leave-one-out=%s (+%.2f%%)"
          % (_cny(payload.get("ceiling_cny")),
             (payload.get("binding") or {}).get("symbol"),
             (payload.get("binding") or {}).get("day"),
             (payload.get("binding") or {}).get("rank_in_name"),
             (payload.get("binding") or {}).get("name_sessions"),
             _cny((payload.get("leave_one_out") or {}).get("ceiling_cny")),
             (payload.get("leave_one_out") or {}).get("move_pct") or 0.0))
    ps = payload.get("path_stats") or {}
    if ps.get("n"):
        print("  path: %d bars, %s..%s (median %s), binding changed %d times"
              % (ps["n"], _cny(ps.get("min_cny")), _cny(ps.get("max_cny")),
                 _cny(ps.get("median_cny")), ps.get("n_bars_binding_changed") or 0))
    return 0


def cmd_check():
    """Cheap drift check: re-derive the ceiling and the verdict from the raw panel."""
    if not os.path.exists(RESULT):
        print("STALE: no published face at %s" % RESULT, file=sys.stderr)
        return 3
    pub = json.load(open(RESULT, encoding="utf-8"))
    found = latest_live_book()
    if not found:
        print("STALE: no live book", file=sys.stderr)
        return 3
    _, path, live = found
    bar = live.get("priced_bar") or live.get("evidence_cutoff")
    if str(pub.get("evidence_cutoff")) != str(bar):
        print("STALE: face cutoff %s != live priced_bar %s"
              % (pub.get("evidence_cutoff"), bar), file=sys.stderr)
        return 3                                   # r1934: 输入换了日子，下面的行当然都不同
    try:
        fresh = build(path, live)
    except Exception as exc:
        print("check build failed: %r" % (exc,), file=sys.stderr)
        return 2
    a, b = pub.get("ceiling_cny"), fresh.get("ceiling_cny")
    if a is None or b is None or abs(float(a) - float(b)) > DRIFT_ABS:
        print("CHECK FAILED: ceiling %r -> %r (tol %s)" % (a, b, DRIFT_ABS), file=sys.stderr)
        return 3
    loo_a = (pub.get("leave_one_out") or {}).get("move_pct")
    loo_b = (fresh.get("leave_one_out") or {}).get("move_pct")
    if loo_a is None or loo_b is None or abs(float(loo_a) - float(loo_b)) > 1e-4:
        print("CHECK FAILED: leave-one-out move %r -> %r" % (loo_a, loo_b), file=sys.stderr)
        return 3
    if decide(pub) != pub.get("verdict"):
        print("CHECK FAILED: verdict %r re-derives to %r"
              % (pub.get("verdict"), decide(pub)), file=sys.stderr)
        return 3
    if fresh.get("verdict") != pub.get("verdict"):
        print("CHECK FAILED: fresh verdict %r != published %r"
              % (fresh.get("verdict"), pub.get("verdict")), file=sys.stderr)
        return 3
    print("CHECK OK ceiling=%s move=%.2f%% verdict=%s"
          % (_cny(pub.get("ceiling_cny")), float(loo_a), pub.get("verdict")))
    return 0


# ---------------------------------------------------------------- selftest
def _rows(spec):
    """spec: [(symbol, weight, {day: amount})] -> TDC-shaped rows."""
    return [{"symbol": s, "weight": w, "amounts": dict(a)} for s, w, a in spec]


def cmd_selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    # L1 一个名一根印：上限 = pct*amt/w，名次 1/1
    rows = _rows([("A", 0.5, {"d1": 1000.0})])
    caps = candidate_caps(rows, pct=0.05)
    leg("L1 单印上限", abs(caps[0][0] - 100.0) < 1e-9 and caps[0][1] == "A" and caps[0][2] == "d1")

    # L2 权重 <= 0（现金腿）不产生候选
    rows = _rows([("CASH", 0.0, {"d1": 1e12}), ("A", 0.5, {"d1": 1000.0})])
    leg("L2 现金腿排除", len(candidate_caps(rows)) == 1)

    # L3 留一法：三根印，剔掉最细的那根
    rows = _rows([("A", 0.5, {"d1": 900.0, "d2": 1000.0}), ("B", 0.5, {"d1": 5000.0})])
    caps = candidate_caps(rows)
    b = binding_print(caps)
    loo = leave_one_out(caps, b[1], b[2])
    leg("L3 留一法", b[1] == "A" and b[2] == "d1" and loo[0] > b[0] and loo[1] == "A" and loo[2] == "d2")

    # L4 分位尺子：q=0 等于最小值，q=0.5 等于中位（线性插值）
    vals = [10.0, 20.0, 30.0, 40.0, 50.0]
    leg("L4 分位端点", quantile(vals, 0.0) == 10.0 and quantile(vals, 1.0) == 50.0
        and abs(quantile(vals, 0.5) - 30.0) < 1e-12)

    # L5 分位线性插值：p10 of 1..10 = 1.9（与 pandas 一致）
    leg("L5 分位插值", abs(quantile(list(range(1, 11)), 0.10) - 1.9) < 1e-12)

    # L6 名次：最细 = 1，并列时按严格小于计数（并列不抢名次）
    rows = _rows([("A", 0.5, {"d1": 10.0, "d2": 10.0, "d3": 30.0})])
    q = print_quality(rows, "A", "d1")
    leg("L6 名次并列", q["rank_in_name"] == 1 and q["name_sessions"] == 3)

    # L7 邻域比值：中间那根只有邻域一半 → 0.5
    rows = _rows([("A", 0.5, {"a": 100.0, "b": 100.0, "c": 50.0, "d": 100.0, "e": 100.0})])
    q = print_quality(rows, "A", "c", k=2)
    leg("L7 邻域比值", abs(q["neighbor_ratio"] - 0.5) < 1e-12)

    # L8 人群计数：上限 100，容忍 10% 时 100 与 110 都算贴上，111 不算
    rows = _rows([("A", 0.5, {"d1": 1000.0, "d2": 1100.0, "d3": 1110.0})])
    caps = candidate_caps(rows)
    c = crowd(caps, caps[0][0], tols=(0.10,))
    leg("L8 人群计数", c["within_10pct"] == 2)

    # L9 decide 纯函数三分支
    leg("L9 decide 分支",
        decide({"leave_one_out": {"move_pct": 50.0}, "binding": {"rank_in_name": 1}}) == "CEILING_IS_ONE_PRINT"
        and decide({"leave_one_out": {"move_pct": 1.0}, "binding": {"rank_in_name": 1}}) == "CEILING_SITS_ON_A_SHELF"
        and decide({"leave_one_out": {"move_pct": 50.0}, "binding": {"rank_in_name": 50}}) == "CEILING_SITS_ON_A_SHELF"
        and decide({}) == "CEILING_UNDERDETERMINED")

    # L10 边界：move 正好 10% 且名次正好 5 → 一根印（>= 与 <= 都是闭区间）
    leg("L10 判词闭区间",
        decide({"leave_one_out": {"move_pct": 10.0}, "binding": {"rank_in_name": 5}}) == "CEILING_IS_ONE_PRINT"
        and decide({"leave_one_out": {"move_pct": 9.9999}, "binding": {"rank_in_name": 5}}) == "CEILING_SITS_ON_A_SHELF")

    # L11 上限与 r2772 复用同一个算术：TDC.strict_ceiling 必须给同一个最小值
    rows = _rows([("A", 0.5, {"d1": 900.0, "d2": 1000.0}), ("B", 0.5, {"d1": 5000.0})])
    sc, sym, day = TDC.strict_ceiling(rows, pct=0.05)
    leg("L11 复用 r2772 算术", abs(sc - 90.0) < 1e-9 and sym == "A" and day == "d1")

    # L12 未来 bar 先丢：window_rows 只取 <= bar
    series = {"A": {"2026-01-01": 10.0, "2026-01-02": 20.0, "2026-01-03": 30.0}}
    rows, missing = window_rows([{"symbol": "A", "weight": 0.5}], series, "2026-01-02", tail=2)
    leg("L12 无未来 bar", not missing and sorted(rows[0]["amounts"]) == ["2026-01-01", "2026-01-02"])

    # L13 会话不足 tail 时诚实缺失，绝不补零（补零会把上限压成 0）
    rows, missing = window_rows([{"symbol": "A", "weight": 0.5}], series, "2026-01-03", tail=5)
    leg("L13 不足即缺失", rows == [] and missing == ["A"])

    # L14 缺面板的名如实计数（不静默丢）
    rows, missing = window_rows([{"symbol": "NOPANEL", "weight": 0.5}], {}, "2026-01-03", tail=2)
    leg("L14 缺面板计数", rows == [] and missing == ["NOPANEL"])

    # L15 数值为 None / 0 的成交额不产生候选（None 不是 0，r1850）
    rows = _rows([("A", 0.5, {"d1": None, "d2": 0.0, "d3": 100.0})])
    caps = candidate_caps(rows)
    leg("L15 非正值排除", len(caps) == 1 and caps[0][2] == "d3")

    # L16 路径统计报摆幅与换绑次数（不是只报最新一格）；成分不全的 bar 另计（r2713）
    path = [{"bar": "b1", "ceiling_cny": 100.0, "symbol": "A", "day": "d1", "n_names": 4},
            {"bar": "b2", "ceiling_cny": 200.0, "symbol": "B", "day": "d2", "n_names": 5},
            {"bar": "b3", "ceiling_cny": 300.0, "symbol": "B", "day": "d3", "n_names": 5}]
    ps = path_stats(path)
    leg("L16 路径统计", ps["all"]["n"] == 3 and ps["all"]["min_cny"] == 100.0
        and ps["complete"]["n"] == 2 and ps["complete"]["min_cny"] == 200.0
        and ps["complete"]["max_cny"] == 300.0 and ps["complete"]["n_bars_binding_changed"] == 0
        and ps["max_names"] == 5)

    # L17 薄印阶梯：中间那根是邻域 60% → 0.8/0.7 两档入疑似，0.6/0.5 档不入；上限随阶梯上移
    rows = _rows([("A", 0.5, {"a": 100.0, "b": 100.0, "c": 60.0, "d": 100.0, "e": 100.0})])
    caps = candidate_caps(rows)
    lad = thin_filter_ladder(rows, caps, caps[0][0])
    by = {r["ratio"]: r for r in lad}
    leg("L17 薄印阶梯", by[0.80]["n_suspects"] == 1 and by[0.80]["ceiling_cny"] == 10.0
        and by[0.70]["n_suspects"] == 1 and by[0.60]["n_suspects"] == 0
        and by[0.60]["ceiling_cny"] == 6.0)

    # L18 全疑似时诚实返回 None（禁把「没印了」当成 0）
    rows = _rows([("A", 0.5, {"a": 10.0})])
    leg("L18 全疑似", ceiling_ex_suspects(candidate_caps(rows), {("A", "a")}) is None)

    # L19 采样 bar：最新一根在最前，然后每 stride 根取一根，升序返回
    days = ["d%03d" % i for i in range(100)]
    bars = sample_bars(days, n=3, stride=20)
    leg("L19 采样 bar", bars == ["d059", "d079", "d099"])

    # L20 未知子命令 rc2（r2782）
    leg("L20 未知子命令 rc2", main(["x", "nonsense"]) == 2)

    ok = sum(1 for _, c in legs if c)
    for name, c in legs:
        print("%s %s" % ("PASS" if c else "FAIL", name))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check()
    if cmd == "selftest":
        return cmd_selftest()
    print("unknown command: %r (use run|check|selftest)" % cmd, file=sys.stderr)   # r2782: 未知词 rc2，先于任何写盘
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
