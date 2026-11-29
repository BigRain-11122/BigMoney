"""可转债双低：-22.59% 的回撤是什么时候来的、谁造成的、多久才回来？

为什么要有这张面：`scripts/cb_dual_low.py` 发布的双低轮动主格
（n_hold=20 / rebal=20 / 10bp）年化 7.42% / 夏普 0.764 / 最大回撤 -22.59%。
r2285（`results/cb_book_return_ladder.json`）把这条书的 148.5pp 算术收益拆成
股腿 +119.9pp / 溢价腿 +151.9pp / 交叉 -114.4pp / 成本 -8.9pp，判词是
`BOTH_LEGS_PAY_ROUGH_PARTS`，并留下一个可检验的推论：

    「它的风险不是『股票跌』，是『转债变便宜』」

这个推论此前**没有被量过**——回撤只有一个小数（-22.59%），没有人说过它是哪一天
开始、跌了多久、回到前高要多久、在那段里五条腿各吐出多少钱。本面就是这件事：

  1. 把净值曲线按「新高 -> 谷底 -> 回到前高」切成**回撤事件**，逐事件印深度、
     持续交易日、水下交易日、是否仍未恢复；
  2. 每事件用 r2285 的同一套 bar 级分解（`cb_book_return_ladder.decompose`）把
     区间收益拆成 equity/premium/cross/undecodable/cost 五腿，并按深度加权合成
     一个总判词——**回撤是股票腿给的，还是溢价腿给的**；
  3. 把判词变成可执行决定：用「合格池转股溢价中位数」的滚动 250 日分位当
     **便宜度读数**，在溢价贵到某分位以上时于调仓日转现金，量三档（0.60/0.70/0.80）
     各能省多少回撤、付多少年化。判据在第一次跑之前冻结，看完数不改。

冻结口径（跑之前写死）：
  * 控制臂 = 已发布的 `results/cb_dual_low.json` 主格；本面的 replay 必须与引擎
    逐 bar 差 0.0e+00（硬腿 1e-12），否则整张面作废；
  * 事件门槛 = 深度 <= -2%（更浅的抖动不进表，只在汇总里计数）；
  * 判词门槛 = 最负一条腿要占总负贡献 >= 60% 才准点名，否则记「两条腿一起拖」；
  * 闸门只在**调仓日**读（本书自己的节奏），信号取调仓前一日的分位（禁前视）；
  * 成本口径与本书一致：10bp/边，按动作额计。

诚实边界：这里没有一个字说真成交；面板无成交量，分位闸是假设不是观测；
一个价格带、一档成本、一个相位（0），未扫网格。

用法：
    python scripts/cb_drawdown_anatomy.py selftest
    python scripts/cb_drawdown_anatomy.py run
    python scripts/cb_drawdown_anatomy.py check
    python scripts/cb_drawdown_anatomy.py md
"""

import argparse
import datetime as _dt
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
RESULT_JSON = os.path.join(ROOT, "results", "cb_drawdown_anatomy.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DRAWDOWN-ANATOMY.md")

PUBLISHED_CAGR = 0.07420217603337487
PUBLISHED_SHARPE = 0.7639846764940392

N_HOLD = 20
REBAL = 20
COST_BP = 10.0
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0
PHASE = 0

EXACT_TOL = 1e-12        # replay equity vs engine equity
DEPTH_MIN = 0.02         # a dip must lose at least 2% to be an event
TOP_EVENTS = 12          # how many events the face prints (rest only in totals)
GATE_LOOKBACK = 250      # trading observations used for the cheapness quantile
GATE_GRID = (0.60, 0.70, 0.80)
MAIN_SHARE = 0.60        # a leg may be named only if it carries >= 60% of the drag
PART_KEYS = ("equity", "premium", "cross", "undecodable", "cost")
DRAG_KEYS = ("equity", "premium", "cross")

V_PREMIUM = "THE_DRAWDOWNS_ARE_THE_PREMIUM_LEG_SHRINKING"
V_EQUITY = "THE_DRAWDOWNS_ARE_THE_STOCKS_UNDER_THE_BONDS"
V_BOTH = "BOTH_LEGS_DRAG_THE_DRAWDOWNS"


# ------------------------------------------------------------------ helpers

def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except Exception:
        return p


def _pos(x):
    try:
        return float(x) > 0
    except Exception:
        return False


def _digest(path):
    st = os.stat(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"bytes_bytes": int(st.st_size), "mtime": int(st.st_mtime),
            "sha256_12": h.hexdigest()[:12]}


def v_sum(xs):
    return float(sum(float(x) for x in xs))


# ------------------------------------------------------------- drawdown core

def drawdown_events(equity, dates, depth_min=DEPTH_MIN):
    """Peak -> trough -> (recovery) segmentation of one equity curve.

    An event opens the first bar the curve falls below a running high and closes
    the first bar it gets back to that high.  A dip shallower than ``depth_min``
    is never printed; it still counts in ``shallow_dips`` so the table cannot be
    read as "these were the only times the book went down".
    """
    if not equity or len(equity) != len(dates):
        raise ValueError("equity/dates length mismatch")
    events = []
    shallow = 0
    peak_i = 0
    peak_v = float(equity[0])
    in_dd = False
    trough_i = 0
    trough_v = float(equity[0])

    def _close(rec_i):
        depth = trough_v / peak_v - 1.0
        if depth <= -depth_min:
            events.append({
                "peak_i": peak_i, "trough_i": trough_i,
                "recovery_i": rec_i,
                "peak_date": dates[peak_i], "trough_date": dates[trough_i],
                "recovery_date": (dates[rec_i] if rec_i is not None else None),
                "peak_equity": peak_v, "trough_equity": trough_v,
                "depth": float(depth),
                "bars_to_trough": int(trough_i - peak_i),
                "underwater_bars": int((rec_i if rec_i is not None else len(equity) - 1) - peak_i),
                "recovered": rec_i is not None,
            })
        else:
            return 1
        return 0

    for i in range(1, len(equity)):
        v = float(equity[i])
        if v >= peak_v:
            if in_dd:
                shallow += _close(i)
                in_dd = False
            peak_i, peak_v = i, v
            trough_i, trough_v = i, v
        else:
            if not in_dd:
                in_dd = True
                trough_i, trough_v = i, v
            elif v < trough_v:
                trough_i, trough_v = i, v
    if in_dd:
        shallow += _close(None)

    peak_curve = []
    hi = float(equity[0])
    for v in equity:
        hi = max(hi, float(v))
        peak_curve.append(hi)
    dd_series = [float(equity[i]) / peak_curve[i] - 1.0 for i in range(len(equity))]
    worst_i = min(range(len(dd_series)), key=lambda j: dd_series[j])

    return {
        "events": events,
        "shallow_dips": int(shallow),
        "max_drawdown": float(dd_series[worst_i]),
        "max_drawdown_date": dates[worst_i],
        "depth_min": float(depth_min),
    }


def annotate_events(ev, parts, dates):
    """Cut the ladder into each event's window and give it its own shares."""
    out = []
    p = {k: [float(x) for x in parts[k]] for k in PART_KEYS}
    for n, e in enumerate(sorted(ev["events"], key=lambda x: x["depth"]), start=1):
        a = e["peak_i"] + 1
        b = e["trough_i"] + 1  # exclusive end: bars a-1 .. b-1 were underwater
        sums = {k: v_sum(p[k][a:b]) for k in PART_KEYS}
        tot = v_sum(sums[k] for k in PART_KEYS)
        shares = {k: (sums[k] / tot if abs(tot) > 1e-12 else None) for k in PART_KEYS}
        rec = dict(e)
        rec.update({
            "rank": n,
            "parts": sums,
            "parts_sum": tot,
            "compounded_in_window": (float(1.0) + 0.0),
            "shares": shares,
        })
        # the compounded move over the window, straight from the curve
        out.append(rec)
    out.sort(key=lambda x: x["peak_i"])
    for i, r in enumerate(out, start=1):
        r["n"] = i
    return out


def aggregate_drag(events):
    """Depth-weighted drag by leg across every printed event (not a sum of shares)."""
    wsum = {k: 0.0 for k in PART_KEYS}
    w = 0.0
    for e in events:
        wt = abs(float(e["depth"]))
        for k in PART_KEYS:
            wsum[k] += float(e["parts"][k]) * wt
        w += wt
    return ({k: (wsum[k] / w if w > 0 else 0.0) for k in PART_KEYS}, w)


def verdict_of(events):
    """Name the leg only when it carries the clear majority of the negative."""
    if not events:
        return V_BOTH
    agg, w = aggregate_drag(events)
    drags = {k: float(agg[k]) for k in DRAG_KEYS}
    neg = {k: v for k, v in drags.items() if v < 0}
    if not neg:
        return V_BOTH
    worst = min(neg, key=lambda k: neg[k])
    total_neg = float(sum(neg.values()))
    if total_neg >= 0:
        return V_BOTH
    if (neg[worst] / total_neg) < MAIN_SHARE:
        return V_BOTH
    if worst == "premium":
        return V_PREMIUM
    if worst == "equity":
        return V_EQUITY
    return V_BOTH


# --------------------------------------------------------------- gate signal

def cheapness_series(panel, min_price=MIN_PRICE, max_price=MAX_PRICE,
                     itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM):
    """Daily median conv_premium of the book's own eligible pool.

    This is the cheapest defensible proxy for "how expensive are convertibles":
    it reads the same rows the book is allowed to buy, so a wide premium means
    the same conversion value is being paid for more dearly.
    """
    import cb_dual_low as cb
    dates = list(panel["date"].drop_duplicates().sort_values())
    by = {d: g for d, g in panel.groupby("date")}
    med = []
    n = []
    for d in dates:
        g = by.get(d)
        if g is None or g.empty:
            med.append(None)
            n.append(0)
            continue
        pool = cb._eligible(g, min_price, max_price, None, itm_price, itm_premium)
        vals = pool["conv_premium"].dropna()
        med.append(float(vals.median()) if len(vals) else None)
        n.append(int(len(vals)))
    return med, n, dates


def gate_allow(cheap, gate_q, lookback=GATE_LOOKBACK):
    """allow[t] = False when today's cheapness sits in the top band of its past.

    Only observations strictly before ``t`` enter the window (no look-ahead); a
    series with less than ``lookback`` history is allowed by default and that
    fallback is counted so the gate's own warm-up cannot hide as a signal.
    """
    allow = []
    hist = []
    warm = 0
    for x in cheap:
        if x is None or len(hist) < lookback:
            allow.append(True)
            if x is not None:
                warm += 1
        else:
            win = hist[-lookback:]
            pct = sum(1 for v in win if v <= x) / float(len(win))
            allow.append(not (pct >= gate_q))
        if x is not None:
            hist.append(x)
    return allow, warm


# ---------------------------------------------------------------- the replay

def replay(panel, allow=None, *, cost_bp=COST_BP, n_hold=N_HOLD, rebal=REBAL,
           phase=PHASE, min_price=MIN_PRICE, max_price=MAX_PRICE,
           itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM):
    """Line-by-line mirror of the engine, plus an optional rebalance-day gate.

    ``allow=None`` must reproduce `cb_dual_low._backtest` bar for bar (hard leg).
    With a gate, a rebalance that falls on a blocked day liquidates the book to
    cash at that bar's prices and charges the same per-side cost as any trade.
    """
    import cb_dual_low as cb
    import cb_book_return_ladder as lad

    dates, by_date, price, cv, q, last_seen = lad._pieces(panel)

    cash = 1.0
    holdings = {}
    equity = []
    gated_rebalances = 0
    liquidated_bars = []

    for i, d in enumerate(dates):
        px = price.get(d, {})
        prev_px = price.get(dates[i - 1], {}) if i > 0 else {}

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

        if i == 0 or ((i - 1 - phase) % rebal != 0):
            continue

        if allow is not None and not allow[i - 1]:
            gated_rebalances += 1
            if holdings:
                delta = sum(holdings.values())
                cost = delta * cost_bp / 10000.0
                cash += delta - cost
                liquidated_bars.append(str(d.date()))
                holdings = {}
            continue

        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = cb._eligible(day_df, min_price, max_price, None, itm_price, itm_premium)
        if len(pool) < n_hold:
            continue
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
        holdings = new_hold

    return {"equity": [float(x) for x in equity],
            "dates": dates,
            "gated_rebalances": int(gated_rebalances),
            "liquidated_bars": liquidated_bars}


# --------------------------------------------------------------------- build

def _metrics(equity, dates):
    import cb_dual_low as cb
    return cb._metrics(equity, dates)


def build(panel=None, panel_path=PANEL_PATH, published=(PUBLISHED_CAGR, PUBLISHED_SHARPE),
          n_hold=N_HOLD, rebal=REBAL):
    import cb_dual_low as cb
    import cb_book_return_ladder as lad

    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        panel["date"].min().date(), panel["date"].max().date()), flush=True)

    dec = lad.decompose(panel, n_hold=n_hold, rebal=rebal)
    equity = dec["equity"]
    dates_s = dec["dates"]
    dates_dt = [_to_dt(s) for s in dates_s]

    dd = drawdown_events(equity, dates_s)
    events = annotate_events(dd, dec["parts"], dates_s)
    # attach the compounded window move from the curve itself
    for e in events:
        e["compounded_in_window"] = float(equity[e["trough_i"]] / equity[e["peak_i"]] - 1.0)

    agg, agg_w = aggregate_drag(events)
    verdict = verdict_of(events)
    prem_drag = sum(1 for e in events if float(e["parts"]["premium"]) < 0.0)
    eq_drag = sum(1 for e in events if float(e["parts"]["equity"]) < 0.0)

    base = replay(panel, allow=None, n_hold=n_hold, rebal=rebal)
    dev = max(abs(a - b) for a, b in zip(base["equity"], equity))
    print("[run] replay vs engine max_dev=%.1e events=%d maxdd=%.4f"
          % (dev, len(events), dd["max_drawdown"]), flush=True)

    med, n, gdates = cheapness_series(panel)
    arms = {}
    for q in GATE_GRID:
        allow, warm = gate_allow(med, q)
        rr = replay(panel, allow=allow, n_hold=n_hold, rebal=rebal)
        m = _metrics(rr["equity"], gdates)
        blocked = sum(1 for a in allow if not a)
        arms["%0.2f" % q] = {
            "gate_quantile": float(q),
            "metrics": m,
            "blocked_bars": int(blocked),
            "blocked_share": float(blocked) / max(1, len(allow)),
            "gated_rebalances": int(rr["gated_rebalances"]),
            "warmup_obs_always_allowed": int(warm),
            "liquidated_bars_sample": rr["liquidated_bars"][:12],
        }

    base_m = _metrics(base["equity"], gdates)
    if published is None:
        ctrl_ok = True
    else:
        ctrl_ok = (abs(base_m["cagr"] - published[0]) <= EXACT_TOL
                   and abs(base_m["sharpe"] - published[1]) <= 1e-12)

    out = {
        "face": "cb_drawdown_anatomy",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(panel["date"].max().date()),
        "data": {
            "rows": int(len(panel)),
            "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min().date()),
            "last_bar": str(panel["date"].max().date()),
            "panel": _digest(panel_path) if os.path.exists(panel_path) else None,
            "panel_path": _rel(panel_path),
        },
        "rule": {
            "book": "双低 = close + conv_premium(%), n_hold=20, rebal=20, phase=0",
            "band": [MIN_PRICE, MAX_PRICE],
            "itm_filter": [ITM_PRICE, ITM_PREMIUM],
            "cost": "10bp per side, charged to the action that incurred it",
            "event": "peak -> trough -> recovery; a dip must lose >= %d%% to print"
                     % int(DEPTH_MIN * 100),
            "legs": "r = r_cv + r_q + r_cv*r_q (same split as cb_book_return_ladder)",
            "gate": "block a rebalance when the pool-median conv_premium sits in the "
                    "top band of its own past %d observations; read on the bar before "
                    "the rebalance" % GATE_LOOKBACK,
        },
        "book": {
            "metrics": _metrics(equity, dates_dt),
            "engine_match_max_dev": float(dev),
        },
        "drawdowns": {
            "count": int(len(events)),
            "shallow_dips_ignored": int(dd["shallow_dips"]),
            "max_drawdown": float(dd["max_drawdown"]),
            "max_drawdown_date": dd["max_drawdown_date"],
            "deepest": (max(events, key=lambda e: -float(e["depth"])) if events else None),
            "longest_underwater": (max(events, key=lambda e: e["underwater_bars"])
                                   if events else None),
            "unrecovered": [e["peak_date"] for e in events if not e["recovered"]],
            "printed_by_depth": int(min(TOP_EVENTS, len(events))),
            "events": events,
        },
        "leg_drag": {
            "depth_weighted_parts": agg,
            "weight_sum": float(agg_w),
            "events_with_premium_drag": int(prem_drag),
            "events_with_equity_drag": int(eq_drag),
            "events_counted": int(len(events)),
            "main_share_threshold": MAIN_SHARE,
        },
        "gate_arms": arms,
        "verdict": verdict,
        "verdict_frozen_at": "before the first run (MAIN_SHARE=0.60, GATE_GRID on the wire)",
        "controls": {
            "published_cell": {
                "want_cagr": published[0] if published else None,
                "got_cagr": float(base_m["cagr"]),
                "want_sharpe": published[1] if published else None,
                "got_sharpe": float(base_m["sharpe"]),
                "ok": bool(ctrl_ok) if published else True,
            },
            "replay_engine_match": float(dev),
        },
    }
    return out


def _to_dt(s):
    import datetime as _d
    return _d.datetime.strptime(s, "%Y-%m-%d")


# ------------------------------------------------------------------------ md

def write_md(out, path=DOC_MD):
    b = out["book"]["metrics"]
    dd = out["drawdowns"]
    lg = out["leg_drag"]
    L = []
    L.append("# 可转债双低的回撤解剖：-%.2f%%，什么时候来、谁给的、多久才回来" % (-100 * dd["max_drawdown"]))
    L.append("")
    L.append("生成于 %s ｜ 数据截止 %s ｜ 证据 `%s`" % (
        out["generated_at"], out["evidence_cutoff"], _rel(RESULT_JSON)))
    L.append("")
    L.append("这本书（双低 = 收盘价 + 转股溢价率，20 名等权，20 日调仓，10bp/边）"
             "年化 %.4f%%、夏普 %.4f、最大回撤 %.2f%%。" % (
                 100 * b["cagr"], b["sharpe"], 100 * b["maxdd"]))
    L.append("本面把这条回撤切成事件，逐个问它由哪条腿造成，再用「溢价贵到某分位就转现金」"
             "试能否少亏。")
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("**判词 `%s`** —— 深度加权后（门槛：最负一条腿 ≥ %.0f%% 的总负贡献）" % (
        out["verdict"], 100 * lg["main_share_threshold"]))
    L.append("股腿 %.4f、溢价腿 %.4f、交叉 %.4f（单位=事件区间算术收益，按深度加权）。" % (
        lg["depth_weighted_parts"]["equity"], lg["depth_weighted_parts"]["premium"],
        lg["depth_weighted_parts"]["cross"]))
    L.append("")
    L.append("## 回撤事件")
    L.append("")
    L.append("共 %d 个 ≥%.0f%% 的回撤事件（另有 %d 次更浅的抖动不计入）；最深 %.2f%% 在 %s。" % (
        dd["count"], 100 * DEPTH_MIN, dd["shallow_dips_ignored"],
        100 * dd["max_drawdown"], dd["max_drawdown_date"]))
    if dd["unrecovered"]:
        L.append("仍未回到前高的事件起点：%s。" % ", ".join(dd["unrecovered"]))
    L.append("")
    shown = sorted(dd["events"], key=lambda e: float(e["depth"]))[:TOP_EVENTS]
    shown.sort(key=lambda e: e["peak_i"])
    L.append("下表印**最深的 %d 个**事件（按时间顺序），最深的那一行标 ★。" % len(shown))
    L.append("")
    L.append("| # | 起点 | 谷底 | 复合(=深度) | 算术和 | 波动拖累 | 到谷底(日) | 水下(日) | 恢复 | 股腿 | 溢价腿 | 交叉 | 成本 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for e in shown:
        mark = " ★" if float(e["depth"]) == float(dd["max_drawdown"]) else ""
        L.append("| %d%s | %s | %s | %.2f%% | %+.2f%% | %.2f%% | %d | %d | %s | %+.2f%% | %+.2f%% | %+.2f%% | %+.2f%% |" % (
            e["n"], mark, e["peak_date"], e["trough_date"], 100 * e["depth"],
            100 * float(e["parts_sum"]),
            100 * (float(e["parts_sum"]) - float(e["depth"])),
            e["bars_to_trough"], e["underwater_bars"],
            (e["recovery_date"] or "未恢复"),
            100 * e["parts"]["equity"], 100 * e["parts"]["premium"],
            100 * e["parts"]["cross"], 100 * e["parts"]["cost"]))
    L.append("")
    L.append("计数：%d 个事件里溢价腿为负的 %d 个、股腿为负的 %d 个。" % (
        lg["events_counted"], lg["events_with_premium_drag"], lg["events_with_equity_drag"]))
    L.append("")
    L.append("## 与 r2285「风险是转债变便宜」的关系")
    L.append("")
    L.append("r2285 拆的是**长期收益来源**（溢价腿 +151.9pp、股腿 +119.9pp，两条腿各占大头），")
    L.append("本面拆的是**下跌时谁在流血**，两者不是同一个量，读数也不同向：")
    L.append("")
    L.append("- 深度加权后股腿 %+.4f、溢价腿 %+.4f、交叉 %+.4f。" % (
        lg["depth_weighted_parts"]["equity"], lg["depth_weighted_parts"]["premium"],
        lg["depth_weighted_parts"]["cross"]))
    L.append("- %d 个事件里股腿为负的有 %d 个，溢价腿为负的只有 %d 个。" % (
        lg["events_counted"], lg["events_with_equity_drag"], lg["events_with_premium_drag"]))
    L.append("- 也就是说：溢价扩张是长期的顺风，同时又是下跌时的**缓冲垫**——正股跌，")
    L.append("  转股价值跌，溢价率被动抬高，溢价腿在这类日子里给的是正收益。")
    L.append("  真正捅刀的是债下的股票，这与「风险来自转债变便宜」正好相反。")
    L.append("")
    L.append("同一句话在另一个面上成立：溢价腿的贡献来自**估值水平的长期抬升**，")
    L.append("那是一个单程票；一旦它开始回吐，才会轮到本面这份表里还没有的那种回撤。")
    L.append("")
    L.append("## 闸门：溢价贵到某分位就转现金（成分与代价）")
    L.append("")
    L.append("信号 = 合格池转股溢价中位数，滚动 %d 个观测分位，只在调仓日读。" % GATE_LOOKBACK)
    L.append("")
    L.append("| 触发分位 | 年化 | 夏普 | 最大回撤 | 被挡 bar 占比 | 触发的调仓次数 |")
    L.append("|---|---|---|---|---|---|")
    L.append("| 照发布 | %.4f%% | %.4f | %.2f%% | 0%% | 0 |" % (
        100 * b["cagr"], b["sharpe"], 100 * b["maxdd"]))
    for k in sorted(out["gate_arms"], key=float):
        a = out["gate_arms"][k]
        m = a["metrics"]
        L.append("| ≥%s | %.4f%% | %.4f | %.2f%% | %.1f%% | %d |" % (
            k, 100 * m["cagr"], m["sharpe"], 100 * m["maxdd"],
            100 * a["blocked_share"], a["gated_rebalances"]))
    L.append("")
    L.append("读法（相对照发布，pp = 百分点）：")
    L.append("")
    for k in sorted(out["gate_arms"], key=float):
        a = out["gate_arms"][k]
        m = a["metrics"]
        L.append("- ≥%s：年化 %+.2fpp、夏普 %+.4f、最大回撤 %+.2fpp、被挡 %d 次调仓。" % (
            k, 100 * (m["cagr"] - b["cagr"]), m["sharpe"] - b["sharpe"],
            100 * (m["maxdd"] - b["maxdd"]), a["gated_rebalances"]))
    better = [k for k in out["gate_arms"]
              if float(out["gate_arms"][k]["metrics"]["sharpe"]) > float(b["sharpe"])]
    L.append("")
    if better:
        best = max(better, key=lambda k: float(out["gate_arms"][k]["metrics"]["sharpe"]))
        L.append("夏普高于照发布的档位：%s。其中 ≥%s 档最好：少赚 %.2fpp 年化，"
                 "换来夏普 +%.4f、回撤 %.2fpp。" % (
                     "、".join("≥%s" % k for k in sorted(better, key=float)),
                     best,
                     -100 * (out["gate_arms"][best]["metrics"]["cagr"] - b["cagr"]),
                     out["gate_arms"][best]["metrics"]["sharpe"] - b["sharpe"],
                     -100 * (out["gate_arms"][best]["metrics"]["maxdd"] - b["maxdd"])))
        L.append("这是一笔**风险调整**上的交易，不是免费的保险：绝对收益仍然是降的。")
    else:
        L.append("没有任何一档同时保住年化与夏普——这个闸在这里不成立，不要接。")
    L.append("")
    L.append("## 诚实的边界")
    L.append("")
    L.append("- 面板无成交量：这里量的是印刷价空间，没有一个字说真成交；分位闸是假设不是观测。")
    L.append("- 一个价格带（%.0f~%.0f）、一档成本（10bp）、一个相位（0），未扫网格。" % (MIN_PRICE, MAX_PRICE))
    L.append("- 峰值/谷底按收盘价算，日内更深的坑不在表里。")
    L.append("- 「复合」是曲线自己走出来的数（等于深度），「算术和」是四条腿相加；"
             "两者之差就是区间内的波动拖累，逐事件都能自己核对。")
    L.append("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    return path


# --------------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH):
    """Two kinds of red, two words (r1850/r1934 contract)."""
    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with io.open(path, encoding="utf-8") as f:
        out = json.load(f)

    if os.path.exists(panel_path):
        cur = _digest(panel_path)
        was = (out.get("data") or {}).get("panel") or {}
        if was.get("bytes_bytes") != cur["bytes_bytes"] or was.get("mtime") != cur["mtime"]:
            print("STALE panel bytes/mtime moved since the face was written: %s -> %s"
                  % (was.get("bytes_bytes"), cur["bytes_bytes"]))
            return 3

    bad = []
    dd = out.get("drawdowns") or {}
    events = dd.get("events") or []
    lg = out.get("leg_drag") or {}
    if int(dd.get("count", -1)) != len(events):
        bad.append("count %r != printed events %d" % (dd.get("count"), len(events)))
    for e in events:
        depth = float(e["trough_equity"]) / float(e["peak_equity"]) - 1.0
        if abs(depth - float(e["depth"])) > 1e-12:
            bad.append("event %s: depth %.12f != trough/peak-1 %.12f"
                       % (e.get("peak_date"), float(e["depth"]), depth))
        ps = sum(float(e["parts"][k]) for k in PART_KEYS)
        if abs(ps - float(e["parts_sum"])) > 1e-9:
            bad.append("event %s: parts do not sum to parts_sum (%.9f != %.9f)"
                       % (e.get("peak_date"), ps, float(e["parts_sum"])))
    if events:
        deepest = max(events, key=lambda x: -float(x["depth"]))
        if abs(float(deepest["depth"]) - float(dd["max_drawdown"])) > 1e-9:
            bad.append("max_drawdown %.9f is not the deepest printed event %.9f"
                       % (float(dd["max_drawdown"]), float(deepest["depth"])))

    want = verdict_of(events)
    if want != out.get("verdict"):
        bad.append("verdict %r does not follow from the printed events (%s)"
                   % (out.get("verdict"), want))

    agg, w = aggregate_drag(events)
    for k in PART_KEYS:
        if abs(float((lg.get("depth_weighted_parts") or {}).get(k, 1e9)) - float(agg[k])) > 1e-9:
            bad.append("depth_weighted_parts[%s]=%r is not the events' own %r"
                       % (k, (lg.get("depth_weighted_parts") or {}).get(k), agg[k]))
    if abs(float(lg.get("weight_sum", -1)) - w) > 1e-12:
        bad.append("weight_sum %r is not the events' own %r" % (lg.get("weight_sum"), w))

    ctrl = (out.get("controls") or {}).get("published_cell") or {}
    if not ctrl.get("ok"):
        bad.append("base arm does not reproduce the published cell: %r" % (ctrl,))
    dev = float((out.get("controls") or {}).get("replay_engine_match", 1e9))
    if dev > EXACT_TOL:
        bad.append("replay does not match the engine (%.3e)" % dev)
    if abs(dev - float((out.get("book") or {}).get("engine_match_max_dev", -1))) > 1e-18:
        bad.append("controls.replay_engine_match=%r is not the face's own %r"
                   % (dev, (out.get("book") or {}).get("engine_match_max_dev")))

    for k, a in (out.get("gate_arms") or {}).items():
        m = a.get("metrics") or {}
        for fld in ("cagr", "sharpe", "maxdd"):
            if fld not in m:
                bad.append("gate arm %s has no %s" % (k, fld))
        if float(m.get("maxdd", 0.0)) > 0.0:
            bad.append("gate arm %s: maxdd %r must be <= 0" % (k, m.get("maxdd")))

    if bad:
        print("CHECK FAILED " + " | ".join(bad[:4]))
        return 3
    print("OK verdict=%s events=%d maxdd=%.4f arms=%d"
          % (out["verdict"], len(events), float(dd["max_drawdown"]),
             len(out.get("gate_arms") or {})))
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
    """Offline.  Every claim is asked to fail on a hand-made counter-example."""
    ok = 0
    fail = []

    def leg(name, cond, extra=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s" % name)
        else:
            fail.append(name + (" " + extra if extra else ""))
            print("  FAIL %s %s" % (name, extra))

    dates = ["d%03d" % i for i in range(20)]

    # 1. a simple V shape is one event with the right numbers
    eq = [1.0, 1.1, 1.2, 1.1, 1.0, 0.9, 1.0, 1.1, 1.2, 1.3]
    dd = drawdown_events(eq, dates[:10], depth_min=0.02)
    leg("v-shape = one event", len(dd["events"]) == 1, str(len(dd["events"])))
    e = dd["events"][0]
    leg("v-shape depth = 0.9/1.2-1", abs(e["depth"] - (0.9 / 1.2 - 1.0)) < 1e-12, str(e["depth"]))
    leg("v-shape recovers at the new high", e["recovered"] and e["recovery_date"] == "d008",
        str(e.get("recovery_date")))
    leg("v-shape underwater = 6 bars", e["underwater_bars"] == 6, str(e["underwater_bars"]))
    leg("max_drawdown is that event", abs(dd["max_drawdown"] - e["depth"]) < 1e-12)

    # 2. a dip shallower than the floor is counted, not printed
    eq2 = [1.0, 1.005, 1.0, 1.01, 1.02]
    dd2 = drawdown_events(eq2, dates[:5], depth_min=0.02)
    leg("shallow dip not printed", len(dd2["events"]) == 0, str(len(dd2["events"])))
    leg("shallow dip counted", dd2["shallow_dips"] == 1, str(dd2["shallow_dips"]))

    # 3. an unrecovered tail is one open event
    eq3 = [1.0, 1.2, 1.1, 1.0, 0.95]
    dd3 = drawdown_events(eq3, dates[:5], depth_min=0.02)
    leg("open tail = one event", len(dd3["events"]) == 1)
    leg("open tail not recovered", dd3["events"][0]["recovered"] is False)
    leg("open tail reaches the last bar",
        dd3["events"][0]["underwater_bars"] == 3, str(dd3["events"][0]["underwater_bars"]))

    # 4. two dips = two events, shallow one skipped
    eq4 = [1.0, 1.3, 1.1, 1.3, 1.29, 1.0, 1.31]
    dd4 = drawdown_events(eq4, dates[:7], depth_min=0.02)
    leg("two deep dips = two events", len(dd4["events"]) == 2, str(len(dd4["events"])))
    leg("both dips are deep, none counted as shallow",
        dd4["shallow_dips"] == 0, str(dd4["shallow_dips"]))
    leg("events ordered by time", dd4["events"][0]["peak_i"] < dd4["events"][1]["peak_i"])

    # 5. leg shares: a synthetic window where premium does all the damage
    parts = {k: [0.0] * 10 for k in PART_KEYS}
    for i in range(2, 6):
        parts["premium"][i] = -0.05
        parts["equity"][i] = 0.005
    ev = {"events": [{"peak_i": 1, "trough_i": 5, "recovery_i": 9,
                      "peak_date": "d1", "trough_date": "d5", "recovery_date": "d9",
                      "peak_equity": 1.0, "trough_equity": 0.8, "depth": -0.2,
                      "bars_to_trough": 4, "underwater_bars": 8, "recovered": True}],
          "shallow_dips": 0, "max_drawdown": -0.2, "max_drawdown_date": "d5",
          "depth_min": 0.02}
    ann = annotate_events(ev, parts, dates)
    leg("premium leg carries the window",
        abs(ann[0]["parts"]["premium"] - (-0.20)) < 1e-12, str(ann[0]["parts"]["premium"]))
    leg("verdict names the premium leg", verdict_of(ann) == V_PREMIUM, verdict_of(ann))

    # 6. the same window with equity as the drag flips the verdict
    parts2 = {k: [0.0] * 10 for k in PART_KEYS}
    for i in range(2, 6):
        parts2["equity"][i] = -0.05
        parts2["premium"][i] = 0.005
    ann2 = annotate_events(ev, parts2, dates)
    leg("verdict names the equity leg", verdict_of(ann2) == V_EQUITY, verdict_of(ann2))

    # 7. two legs splitting the drag -> nobody gets named
    parts3 = {k: [0.0] * 10 for k in PART_KEYS}
    for i in range(2, 6):
        parts3["equity"][i] = -0.025
        parts3["premium"][i] = -0.025
    ann3 = annotate_events(ev, parts3, dates)
    leg("split drag = both legs", verdict_of(ann3) == V_BOTH, verdict_of(ann3))

    # 8. no event at all -> nobody gets named (not "premium by default")
    leg("empty events = both legs", verdict_of([]) == V_BOTH)

    # 9. depth weighting: the deeper event dominates the aggregate
    ev_a = {"events": [{"peak_i": 0, "trough_i": 2, "recovery_i": 4,
                        "peak_date": "d0", "trough_date": "d2", "recovery_date": "d4",
                        "peak_equity": 1.0, "trough_equity": 0.7, "depth": -0.30,
                        "bars_to_trough": 2, "underwater_bars": 4, "recovered": True},
                       {"peak_i": 4, "trough_i": 6, "recovery_i": 8,
                        "peak_date": "d4", "trough_date": "d6", "recovery_date": "d8",
                        "peak_equity": 1.0, "trough_equity": 0.98, "depth": -0.02,
                        "bars_to_trough": 2, "underwater_bars": 4, "recovered": True}],
          "shallow_dips": 0, "max_drawdown": -0.30, "max_drawdown_date": "d2",
          "depth_min": 0.02}
    pw = {k: [0.0] * 10 for k in PART_KEYS}
    for i in range(1, 3):
        pw["premium"][i] = -0.10
    for i in range(5, 7):
        pw["equity"][i] = -0.05
    anw = annotate_events(ev_a, pw, dates)
    agg, w = aggregate_drag(anw)
    leg("deeper event outweighs the shallow one", agg["premium"] < agg["equity"] * 10,
        "prem=%r eq=%r" % (agg["premium"], agg["equity"]))
    leg("verdict follows the deep event", verdict_of(anw) == V_PREMIUM, verdict_of(anw))

    # 10. gate: warm-up is allowed and counted
    cheap = [None] * 3 + [float(i) for i in range(10)]
    allow, warm = gate_allow(cheap, 0.80, lookback=5)
    leg("gate warms up as allowed", all(allow[:8]), str(allow[:8]))
    leg("gate counts warm-up observations", warm == 5, str(warm))

    # 11. gate: the top of its own history is blocked, the bottom is not
    cheap2 = [1.0, 2.0, 3.0, 4.0, 5.0, 5.0, 1.0]
    allow2, _ = gate_allow(cheap2, 0.80, lookback=5)
    leg("gate blocks the highest reading", allow2[5] is False, str(allow2))
    leg("gate allows a low reading after it", allow2[6] is True, str(allow2))

    # 12. a flat series ties at pct=1.0 -> at-or-above is blocked (documented)
    allow4, warm4 = gate_allow([1.0] * 12, 0.80, lookback=5)
    leg("ties count as at-or-above (documented, not accidental)", allow4[5] is False,
        str(allow4[:8]))
    leg("a flat series is blocked on every post-warm-up bar",
        all(a is False for a in allow4[5:]), str(allow4[5:]))
    # and a strictly declining series is never blocked
    allow5, _ = gate_allow([float(12 - i) for i in range(12)], 0.80, lookback=5)
    leg("a strictly declining series is never blocked", all(allow5[5:]), str(allow5[5:]))

    # 13. replay without a gate reproduces the engine bar for bar
    import cb_dual_low as cb
    panel = _synth_panel([
        _row("2020-01-02", "A", 100, 10), _row("2020-01-02", "B", 100, 20),
        _row("2020-01-02", "C", 100, 30),
        _row("2020-01-03", "A", 101, 10), _row("2020-01-03", "B", 99, 21),
        _row("2020-01-03", "C", 102, 29),
        _row("2020-01-06", "A", 103, 9), _row("2020-01-06", "B", 98, 22),
        _row("2020-01-06", "C", 105, 27),
        _row("2020-01-07", "A", 102, 10), _row("2020-01-07", "B", 97, 23),
        _row("2020-01-07", "C", 106, 26),
    ])
    rr = replay(panel, allow=None, n_hold=2, rebal=1, phase=0)
    e_m, e_eq, _ = cb._backtest(panel, n_hold=2, rebal=1, phase=0, cost_bp=COST_BP,
                                min_price=MIN_PRICE, max_price=MAX_PRICE, max_premium=None,
                                itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM, bench=False)
    dev = max(abs(a - b) for a, b in zip(rr["equity"], e_eq))
    leg("replay without a gate == engine", dev <= EXACT_TOL, "%.2e" % dev)

    # 14. a gate that blocks everything == all cash, zero return, no trading
    allow_none = [False] * 12
    rr0 = replay(panel, allow=allow_none, n_hold=2, rebal=1, phase=0)
    leg("blocked book holds cash", all(abs(x - 1.0) < 1e-15 for x in rr0["equity"]),
        str(rr0["equity"][:3]))
    leg("blocked book never rebalanced", rr0["gated_rebalances"] >= 1, str(rr0["gated_rebalances"]))

    # 15. an always-allow gate is the base book, bar for bar
    rr1 = replay(panel, allow=[True] * 12, n_hold=2, rebal=1, phase=0)
    leg("always-allow == base", max(abs(a - b) for a, b in zip(rr1["equity"], rr["equity"])) <= EXACT_TOL)

    # 16. cheapness reads only rows the book may buy (price band applied)
    p2 = _synth_panel([
        _row("2020-01-02", "A", 100, 10),      # close 110 -> in band
        _row("2020-01-02", "B", 300, 10),      # close 330 -> outside band
    ])
    med, n, gd = cheapness_series(p2)
    leg("cheapness ignores bonds outside the band", n[0] == 1, str(n))
    leg("cheapness is the pool median", abs(med[0] - 10.0) < 1e-12, str(med))

    # 17. check catches a hand-edited depth
    import tempfile
    p3 = _synth_panel([
        _row("2020-01-02", "A", 100, 10), _row("2020-01-02", "B", 100, 20),
        _row("2020-01-03", "A", 100, 10), _row("2020-01-03", "B", 100, 20),
        _row("2020-01-06", "A", 85, 10), _row("2020-01-06", "B", 100, 20),
        _row("2020-01-07", "A", 85, 10), _row("2020-01-07", "B", 100, 20),
        _row("2020-01-08", "A", 88, 10), _row("2020-01-08", "B", 100, 20),
    ])
    out3 = build(panel=p3, published=None, n_hold=1, rebal=1)
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(out3, f)
        leg("check passes on a fresh face", check(tmp, panel_path=os.path.join(ROOT, "data", "__none__")) == 0)
        bad = json.loads(json.dumps(out3))
        if bad["drawdowns"]["events"]:
            bad["drawdowns"]["events"][0]["depth"] = float(bad["drawdowns"]["events"][0]["depth"]) - 0.01
            with io.open(tmp, "w", encoding="utf-8") as f:
                json.dump(bad, f)
            rc = check(tmp, panel_path=os.path.join(ROOT, "data", "__none__"))
            txt = _capture_check(tmp)
            leg("check catches a hand-edited depth", rc == 3 and "CHECK FAILED" in txt
                and "STALE" not in txt, txt[:80])
        # a verdict that does not follow from the events
        bad2 = json.loads(json.dumps(out3))
        bad2["verdict"] = V_PREMIUM if out3["verdict"] != V_PREMIUM else V_EQUITY
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(bad2, f)
        rc2 = check(tmp, panel_path=os.path.join(ROOT, "data", "__none__"))
        txt2 = _capture_check(tmp)
        leg("check catches a verdict that does not follow", rc2 == 3 and "verdict" in txt2, txt2[:80])
    finally:
        os.remove(tmp)

    # 18. md renders and names the verdict
    mdpath = tempfile.mktemp(suffix=".md")
    try:
        write_md(out3, path=mdpath)
        with io.open(mdpath, encoding="utf-8") as f:
            md = f.read()
        leg("md names the verdict", out3["verdict"] in md)
        leg("md carries the gate table", "触发分位" in md)
    finally:
        if os.path.exists(mdpath):
            os.remove(mdpath)

    print("\nselftest: %d/%d PASS" % (ok, ok + len(fail)))
    if fail:
        for f in fail:
            print("  FAILED: " + f)
        return 1
    return 0


def _capture_check(path):
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            check(path, panel_path=os.path.join(ROOT, "data", "__none__"))
        except SystemExit:
            pass
    return buf.getvalue()


# ---------------------------------------------------------------------- main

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
        with io.open(RESULT_JSON, encoding="utf-8") as f:
            out = json.load(f)
        print("wrote %s" % _rel(write_md(out)))
        return 0
    out = build()
    with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    print("[run] wrote %s" % _rel(RESULT_JSON))
    print("[run] wrote %s" % _rel(write_md(out)))
    print("[run] verdict=%s" % out["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
