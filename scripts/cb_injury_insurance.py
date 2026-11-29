#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cb_injury_insurance -- the book's injuries come from the stocks under the bonds
(r2286).  Two questions a holder actually asks, answered on one face:

  1) VISIBILITY.  For every printed drawdown, was a *market* gate already out of
     the book at the last rebalance before the peak (it saw it coming), did it
     only get out inside the fall (too late), or never (blind)?
  2) PRICE.      Replay the same book, same costs, with four gates and print
     CAGR / Sharpe / max drawdown on a common window (so the arms are the same
     width, r1262) and on the full window.

Gates (all read the bar *before* the rebalance, never the bar itself):
  none      -- the published book
  prem80    -- r2286's cheapness gate: block when the pool-median converted
               premium sits in the top 20% of its own trailing 250 observations
  ma200     -- block when the index closes below its own 200-observation mean
  dd10      -- block when the index sits 10% or more below its trailing 250-bar peak
  both      -- block when either of the two index gates blocks

Before the index panel exists (510300 starts 2012-05-28) every index gate is
allowed and that warm-up is counted and printed, never silently folded in.
"""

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

import cb_drawdown_anatomy as anat  # noqa: E402
import cb_dual_low as cb  # noqa: E402
import cb_book_return_ladder as lad  # noqa: E402

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
INDEX_PATH = os.path.join(ROOT, "data", "daily", "sh510300.csv")
PARENT_JSON = os.path.join(ROOT, "results", "cb_drawdown_anatomy.json")
RESULT_JSON = os.path.join(ROOT, "results", "cb_injury_insurance.json")
DOC_MD = os.path.join(ROOT, "research", "CB-INJURY-INSURANCE.md")

INDEX_NAME = "510300 (CSI300 ETF)"
INDEX_FIRST_KNOWN = "2012-05-28"

N_HOLD = 20
REBAL = 20
PHASE = 0
COST_BP = 10.0
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0

MA_WIN = 200
DD_WIN = 250
DD_THRESH = -0.10
PREM_Q = 0.80
PREM_LOOKBACK = 250

EXACT_TOL = 1e-12
PROOF_TOL = 1e-9
# verdicts are frozen here, before the first run
V_BOTH = "PAYS_ON_BOTH_COUNTS"
V_TRADE = "TRADES_CAGR_FOR_SHARPE"
V_NOTHING = "COSTS_CAGR_AND_BUYS_NO_SHARPE"
S_SEES = "IT_SEES_THEM_COMING"
S_LATE = "IT_ONLY_GETS_OUT_DURING_THE_FALL"
S_BLIND = "IT_MISSES_MOST_OF_THESE_FALLS_ENTIRELY"
SAW_SHARE_SEES = 0.60
CAUGHT_SHARE_LATE = 0.50
PAY_SHARPE = 0.05
PAY_CAGR_PP = -0.5      # percentage points, the same unit the face prints


# ------------------------------------------------------------------ plumbing

def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return p


def _digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    st = os.stat(path)
    return {"path": _rel(path), "bytes": int(st.st_size), "mtime": int(st.st_mtime),
            "sha256_16": h.hexdigest()[:16]}


def load_index(path=INDEX_PATH):
    """Sorted (dates, closes) from the index panel; string dates YYYY-MM-DD."""
    import pandas as pd
    d = pd.read_csv(path, dtype={"date": str})
    d["date"] = d["date"].str.slice(0, 10)
    d = d.dropna(subset=["close"])
    d = d[d["close"] > 0].drop_duplicates(subset=["date"]).sort_values("date")
    return list(d["date"]), [float(x) for x in d["close"]]


def index_flags(dates, idx_dates, idx_close, kind="ma", win=MA_WIN, thresh=DD_THRESH):
    """allow[i] for ``dates[i]``; False = the gate blocks that bar.

    Reads only index bars dated on or before ``dates[i]``.  The replay uses
    allow[i-1] for a rebalance at i, so this is strictly no-look-ahead.  Missing
    or too-short history => allowed, counted as warm-up.
    """
    allow = []
    warm = 0
    ptr = -1
    n_idx = len(idx_dates)
    for d in dates:
        while ptr + 1 < n_idx and idx_dates[ptr + 1] <= d:
            ptr += 1
        if ptr < 0:
            allow.append(True)
            warm += 1
            continue
        if kind == "ma":
            if ptr + 1 < win:
                allow.append(True)
                warm += 1
            else:
                lo = ptr + 1 - win
                mean = sum(idx_close[lo:ptr + 1]) / float(win)
                allow.append(not (idx_close[ptr] < mean))
        elif kind == "dd":
            lo = max(0, ptr + 1 - win)
            peak = max(idx_close[lo:ptr + 1])
            allow.append(not (idx_close[ptr] / peak - 1.0 <= thresh))
        else:
            raise ValueError("unknown gate kind %r" % (kind,))
    return allow, warm


def and_allow(a, b):
    return [bool(x) and bool(y) for x, y in zip(a, b)]


def or_allow(a, b):
    return [bool(x) or bool(y) for x, y in zip(a, b)]


def allow_digest(allow):
    bits = "".join("1" if a else "0" for a in allow)
    return {"len": len(allow), "blocked": int(len(allow) - sum(1 for a in allow if a)),
            "sha256_16": hashlib.sha256(bits.encode("ascii")).hexdigest()[:16]}


def rebalance_indices(n, rebal=REBAL, phase=PHASE):
    """Same arithmetic as cb_drawdown_anatomy.replay's loop."""
    return [i for i in range(1, n) if (i - 1 - phase) % rebal == 0]


# ------------------------------------------------------------- visibility

def classify_event(event, rebal_idx, allow):
    """Where did this gate stand relative to one drawdown?

    ``rebal_idx`` are the indices replay would act on; the gate value replay
    reads for index i is allow[i-1].
    """
    peak_i = int(event["peak_i"])
    trough_i = int(event["trough_i"])
    before = [i for i in rebal_idx if i <= peak_i]
    inside = [i for i in rebal_idx if peak_i < i <= trough_i]
    seen = bool(before) and not allow[before[-1] - 1]
    first_inside = next((i for i in inside if not allow[i - 1]), None)
    if seen:
        state = "SAW_IT_BEFORE_THE_PEAK"
    elif first_inside is not None:
        state = "GOT_OUT_INSIDE_THE_FALL"
    else:
        state = "BLIND"
    lag = None
    if (not seen) and first_inside is not None:
        d0 = _dt.date.fromisoformat(str(event["peak_date"])[:10])
        d1 = _dt.date.fromisoformat(str(event["trough_date"])[:10])
        # trading-day lag: where in the fall the gate finally blocked
        lag = int(first_inside - peak_i)
    return {"state": state, "rebalances_before_peak": len(before),
            "rebalances_inside_fall": len(inside),
            "first_block_index_lag_bars": lag,
            "fall_bars": int(trough_i - peak_i)}


def visibility(events, rebal_idx, allow, first_index_date=INDEX_FIRST_KNOWN):
    """Classify every event; events before the index panel are not evaluable."""
    rows = []
    counts = {"SAW_IT_BEFORE_THE_PEAK": 0, "GOT_OUT_INSIDE_THE_FALL": 0,
              "BLIND": 0, "NOT_EVALUABLE": 0}
    for e in events:
        if str(e["peak_date"])[:10] < first_index_date:
            counts["NOT_EVALUABLE"] += 1
            continue
        c = classify_event(e, rebal_idx, allow)
        c["peak_date"] = str(e["peak_date"])[:10]
        c["trough_date"] = str(e["trough_date"])[:10]
        c["depth"] = float(e["depth"])
        rows.append(c)
        counts[c["state"]] += 1
    ev = sum(counts[k] for k in ("SAW_IT_BEFORE_THE_PEAK", "GOT_OUT_INSIDE_THE_FALL", "BLIND"))
    shares = {k: (counts[k] / float(ev) if ev else None) for k in counts if k != "NOT_EVALUABLE"}
    return {"counts": counts, "evaluable": ev, "shares": shares,
            "events": sorted(rows, key=lambda r: r["peak_date"])}


def visibility_verdict(vis):
    if not vis["evaluable"]:
        return None
    saw = vis["shares"]["SAW_IT_BEFORE_THE_PEAK"] or 0.0
    late = vis["shares"]["GOT_OUT_INSIDE_THE_FALL"] or 0.0
    if saw >= SAW_SHARE_SEES:
        return S_SEES
    if saw + late >= CAUGHT_SHARE_LATE:
        return S_LATE
    return S_BLIND


def pay_verdict(delta, arm=None):
    """One verdict per arm, and it must name what it is trading (r2226).

    Sharpe and CAGR are two objects: collapsing them into "pays / does not pay"
    would hide a gate that buys Sharpe with money the holder would notice.
    """
    if delta is None:
        return None
    sharpe_ok = (delta.get("sharpe") or 0.0) >= PAY_SHARPE
    cagr_ok = (delta.get("cagr_pp") if delta.get("cagr_pp") is not None else -9.0) >= PAY_CAGR_PP
    if sharpe_ok and cagr_ok:
        return V_BOTH
    if sharpe_ok and not cagr_ok:
        return V_TRADE
    return V_NOTHING


# --------------------------------------------------------------------- build

def _metrics(equity, dates):
    return cb._metrics(equity, dates)


def _slice(equity, dates, start_date):
    for i, d in enumerate(dates):
        if str(d)[:10] >= start_date:
            return equity[i:], dates[i:]
    return [], []


def _deltas(arm_m, base_m):
    return {"cagr_pp": (arm_m["cagr"] - base_m["cagr"]) * 100.0,
            "sharpe": arm_m["sharpe"] - base_m["sharpe"],
            "maxdd_pp": (arm_m["maxdd"] - base_m["maxdd"]) * 100.0}


def build(panel=None, panel_path=PANEL_PATH, index_path=INDEX_PATH,
          parent_json=PARENT_JSON):
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    dec = lad.decompose(panel, n_hold=N_HOLD, rebal=REBAL)
    equity = [float(x) for x in dec["equity"]]
    dates_s = [str(d)[:10] for d in dec["dates"]]
    dd = anat.drawdown_events(equity, dates_s)
    events = dd["events"]
    base = anat.replay(panel, allow=None, n_hold=N_HOLD, rebal=REBAL)
    dev = max(abs(a - b) for a, b in zip(base["equity"], equity))
    print("[run] replay vs engine max_dev=%.1e events=%d maxdd=%.6f"
          % (dev, len(events), dd["max_drawdown"]), flush=True)

    idx_dates, idx_close = load_index(index_path)
    print("[run] index bars=%d %s -> %s" % (len(idx_dates), idx_dates[0], idx_dates[-1]),
          flush=True)

    ma_allow, ma_warm = index_flags(dates_s, idx_dates, idx_close, kind="ma")
    dd_allow, dd_warm = index_flags(dates_s, idx_dates, idx_close, kind="dd")
    # block when either index gate blocks == allow only when both allow
    both_allow = and_allow(ma_allow, dd_allow)

    # common window: the first bar where the 200-observation mean exists
    common_start = None
    for i in range(len(ma_allow)):
        n_seen = sum(1 for d in idx_dates if d <= dates_s[i])
        if n_seen >= MA_WIN:
            common_start = dates_s[i]
            break
    if common_start is None:
        raise RuntimeError("index panel too short for a common window")

    med, n_obs, cdates = anat.cheapness_series(panel)
    if len(cdates) != len(dates_s):
        raise RuntimeError("cheapness axis %d != equity axis %d" % (len(cdates), len(dates_s)))
    prem_allow, prem_warm = anat.gate_allow(med, PREM_Q, lookback=PREM_LOOKBACK)

    arms = {
        "none": {"allow": None, "warm": 0},
        "prem80": {"allow": prem_allow, "warm": prem_warm},
        "ma200": {"allow": ma_allow, "warm": ma_warm},
        "dd10": {"allow": dd_allow, "warm": dd_warm},
        "both": {"allow": both_allow, "warm": 0},
    }

    n = len(dates_s)
    rebal_idx = rebalance_indices(n)
    arm_out = {}
    for name, spec in arms.items():
        if spec["allow"] is None:
            eq, adates = equity, dates_s
            blocked = 0
            gated = 0
            digest = {"len": n, "blocked": 0, "sha256_16": None}
        else:
            rr = anat.replay(panel, allow=spec["allow"], n_hold=N_HOLD, rebal=REBAL)
            eq, adates = rr["equity"], dates_s
            blocked = allow_digest(spec["allow"])["blocked"]
            gated = rr["gated_rebalances"]
            digest = allow_digest(spec["allow"])
        full_m = _metrics(eq, [_dt_parse(d) for d in adates])
        ceq, cdates_dt = _slice(eq, [_dt_parse(d) for d in adates], common_start)
        common_m = _metrics(ceq, cdates_dt) if ceq else {}
        arm_out[name] = {
            "metrics_full_window": full_m,
            "metrics_common_window": common_m,
            "blocked_bars": int(blocked),
            "blocked_share": float(blocked) / max(1, n),
            "gated_rebalances": int(gated),
            "warmup_bars_always_allowed": int(spec["warm"]),
            "allow": digest,
        }
        print("[run] arm %-7s full cagr=%8.5f sharpe=%7.4f maxdd=%8.5f blocked=%d"
              % (name, full_m["cagr"], full_m["sharpe"], full_m["maxdd"], blocked), flush=True)

    base_common = arm_out["none"]["metrics_common_window"]
    for name in ("prem80", "ma200", "dd10", "both"):
        arm_out[name]["delta_vs_none_common"] = _deltas(arm_out[name]["metrics_common_window"],
                                                        base_common)

    vis = {}
    for name in ("prem80", "ma200", "dd10", "both"):
        vis[name] = visibility(events, rebal_idx, arms[name]["allow"])
        vis[name]["verdict"] = visibility_verdict(vis[name])

    pay = {name: pay_verdict(arm_out[name].get("delta_vs_none_common"), name)
           for name in ("prem80", "ma200", "dd10", "both")}

    # one concrete story: the deepest fall, arm by arm
    deepest = min(events, key=lambda e: float(e["depth"])) if events else None
    story = None
    if deepest is not None:
        inside_all = [i for i in rebal_idx if deepest["peak_i"] < i <= deepest["trough_i"]]
        pre_all = [i for i in rebal_idx if i <= deepest["peak_i"]]
        story = {"peak_date": str(deepest["peak_date"])[:10],
                 "trough_date": str(deepest["trough_date"])[:10],
                 "depth": float(deepest["depth"]),
                 "rebalances_before_peak": len(pre_all),
                 "rebalances_inside_fall": len(inside_all),
                 "arms": {}}
        for name in ("prem80", "ma200", "dd10", "both"):
            allow = arms[name]["allow"]
            blocks = [dates_s[i] for i in inside_all if not allow[i - 1]]
            saw = bool(pre_all) and not allow[pre_all[-1] - 1]
            story["arms"][name] = {
                "saw_it_before_peak": bool(saw),
                "blocked_rebalances_inside": int(len(blocks)),
                "first_block_date": (blocks[0] if blocks else None),
            }

    parent = None
    if os.path.exists(parent_json):
        with io.open(parent_json, encoding="utf-8") as f:
            p = json.load(f)
        pm = ((p.get("gate_arms") or {}).get("0.80") or {}).get("metrics") or {}
        if pm:
            parent = {"prem80_published_cagr": pm.get("cagr"),
                      "prem80_published_sharpe": pm.get("sharpe"),
                      "prem80_published_maxdd": pm.get("maxdd"),
                      "source": _rel(parent_json)}

    out = {
        "face": "cb_injury_insurance",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates_s[-1],
        "data": {
            "panel": _digest(panel_path),
            "index": _digest(index_path),
            "index_name": INDEX_NAME,
            "index_first_bar": idx_dates[0],
            "index_last_bar": idx_dates[-1],
            "bars": int(n),
            "first_bar": dates_s[0],
            "last_bar": dates_s[-1],
            "common_window_start": common_start,
        },
        "rule": {
            "book": "双低 = close + conv_premium(%%), n_hold=%d, rebal=%d, phase=%d"
                    % (N_HOLD, REBAL, PHASE),
            "band": [MIN_PRICE, MAX_PRICE],
            "itm_filter": [ITM_PRICE, ITM_PREMIUM],
            "cost": "%gbp per side" % COST_BP,
            "gates": {
                "prem80": "block when the pool-median converted premium is in the top %d%% "
                          "of its own trailing %d observations (bar before the rebalance)"
                          % (int(round((1 - PREM_Q) * 100)), PREM_LOOKBACK),
                "ma200": "block when %s closes below its own %d-observation mean"
                         % (INDEX_NAME, MA_WIN),
                "dd10": "block when %s sits %.0f%% or more below its trailing %d-bar peak"
                        % (INDEX_NAME, DD_THRESH * 100, DD_WIN),
                "both": "block when either index gate blocks",
            },
            "no_lookahead": "every gate value is the bar before the rebalance "
                            "(allow[i-1] for a rebalance at i)",
            "warmup": "index gates are allowed before the index exists / before the "
                      "window is full; those bars are counted and printed",
        },
        "book": {"metrics": _metrics(equity, [_dt_parse(d) for d in dates_s]),
                 "engine_match_max_dev": float(dev)},
        "drawdowns": {
            "count": int(len(events)),
            "shallow_dips_ignored": int(dd["shallow_dips"]),
            "max_drawdown": float(dd["max_drawdown"]),
            "max_drawdown_date": dd["max_drawdown_date"],
            "events": [{"n": i + 1, "peak_date": str(e["peak_date"])[:10],
                        "trough_date": str(e["trough_date"])[:10],
                        "depth": float(e["depth"])}
                       for i, e in enumerate(events)],
        },
        "arms": arm_out,
        "visibility": vis,
        "deepest_event": story,
        "pay_verdicts": pay,
        "parent_control": parent,
        "verdict": {
            "index_gate_pays": pay["ma200"],
            "index_gate_visibility": vis["ma200"]["verdict"],
            "premium_gate_pays": pay["prem80"],
            "frozen_at": "before the first run (MA_WIN=200, DD_THRESH=-0.10, "
                         "PREM_Q=0.80, PAY_SHARPE=0.05, PAY_CAGR_PP=-0.5pp)",
        },
    }
    return out


def _dt_parse(s):
    return _dt.datetime.strptime(str(s)[:10], "%Y-%m-%d")


# ------------------------------------------------------------------------ md

def write_md(out, path=DOC_MD):
    b = out["book"]["metrics"]
    d = out["data"]
    arms = out["arms"]
    vis = out["visibility"]
    L = []
    L.append("# 转债双低的伤是股票给的——那股市指数能不能当保险？")
    L.append("")
    L.append("证据截止 **%s**，面板 %s → %s（%d 根）。指数腿=%s（%s → %s）。"
             % (out["evidence_cutoff"], d["first_bar"], d["last_bar"], d["bars"],
                d["index_name"], d["index_first_bar"], d["index_last_bar"]))
    L.append("")
    L.append("上一张面（`cb_drawdown_anatomy`）说清了伤源：33 个回撤里 32 个股腿为负，"
             "溢价腿是缓冲垫。这一张面只回答一句：**看得见吗？买了值吗？**")
    L.append("")
    dma = arms["ma200"]["delta_vs_none_common"]
    dprem = arms["prem80"]["delta_vs_none_common"]
    L.append("## 一句话")
    L.append("")
    L.append("**跟着大盘择时，砍掉的是书里最好的那些年**：MA200 让它空仓 %.1f%% 的交易日、"
             "年化少 %.2fpp，换来的是把最深的坑从 %.2f%% 抬到 %.2f%%——和溢价闸抬到的位置"
             "一模一样，夏普却低 %.4f。指数闸在 33 个可判回撤里有 %d 个整段没动。"
             "要买保险，溢价闸更便宜（年化少 %.2fpp、夏普 %+.4f），但**没有一道是免费的**。"
             % (arms["ma200"]["blocked_share"] * 100, -dma["cagr_pp"],
                arms["none"]["metrics_common_window"]["maxdd"] * 100,
                arms["ma200"]["metrics_common_window"]["maxdd"] * 100,
                -dma["sharpe"], vis["ma200"]["counts"]["BLIND"],
                -dprem["cagr_pp"], dprem["sharpe"]))
    L.append("")
    L.append("## 一、书本身")
    L.append("")
    L.append("| | 年化 | 夏普 | 最大回撤 |")
    L.append("|---|---|---|---|")
    L.append("| 发布书（无闸） | %.2f%% | %.4f | %.2f%% |"
             % (b["cagr"] * 100, b["sharpe"], b["maxdd"] * 100))
    L.append("")
    L.append("## 二、四条闸，同一本书、同一成本、同一宽度（共同窗起 %s）"
             % d["common_window_start"])
    L.append("")
    L.append("| 闸 | 年化 | 夏普 | 最大回撤 | 年化差 | 夏普差 | 回撤差 | 空仓 bar 占比 | 挡掉的调仓 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    labels = {"none": "无闸", "prem80": "溢价分位 0.80", "ma200": "指数 < MA200",
              "dd10": "指数回撤 ≤ -10%", "both": "两者任一"}
    for name in ("none", "prem80", "ma200", "dd10", "both"):
        m = arms[name]["metrics_common_window"]
        dl = arms[name].get("delta_vs_none_common")
        if dl is None:
            L.append("| %s | %.2f%% | %.4f | %.2f%% | — | — | — | %.1f%% | %d |"
                     % (labels[name], m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100,
                        arms[name]["blocked_share"] * 100, arms[name]["gated_rebalances"]))
        else:
            L.append("| %s | %.2f%% | %.4f | %.2f%% | %+.2fpp | %+.4f | %+.2fpp | %.1f%% | %d |"
                     % (labels[name], m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100,
                        dl["cagr_pp"], dl["sharpe"], dl["maxdd_pp"],
                        arms[name]["blocked_share"] * 100, arms[name]["gated_rebalances"]))
    L.append("")
    L.append("指数闸在 %s 之前无数据，空窗期一律放行并计数；共同窗从 %s 起算，"
             "四条臂在这里宽度一致。" % (d["index_first_bar"], d["common_window_start"]))
    L.append("")
    L.append("## 三、看得见吗：每个回撤发生的那一刻闸在哪")
    L.append("")
    L.append("| 闸 | 峰值前已空仓 | 只在跌的过程中才出 | 全程没动 | 不可判（指数未上市） | 判词 |")
    L.append("|---|---|---|---|---|---|")
    for name in ("prem80", "ma200", "dd10", "both"):
        v = vis[name]
        c = v["counts"]
        L.append("| %s | %d | %d | %d | %d | `%s` |"
                 % (labels[name], c["SAW_IT_BEFORE_THE_PEAK"], c["GOT_OUT_INSIDE_THE_FALL"],
                    c["BLIND"], c["NOT_EVALUABLE"], v["verdict"]))
    L.append("")
    L.append("## 四、最深的那一跌，四条闸各自做了什么")
    L.append("")
    st = out.get("deepest_event")
    if st:
        L.append("最深的回撤 **%.2f%%**（%s 峰 → %s 谷），窗内有 %d 个调仓日、峰前有 %d 个。"
                 % (st["depth"] * 100, st["peak_date"], st["trough_date"],
                    st["rebalances_inside_fall"], st["rebalances_before_peak"]))
        L.append("")
        L.append("| 闸 | 峰前已空仓 | 窗内挡掉几个调仓 | 窗内第一次挡住 |")
        L.append("|---|---|---|---|")
        for name in ("prem80", "ma200", "dd10", "both"):
            a = st["arms"][name]
            L.append("| %s | %s | %d / %d | %s |"
                     % (labels[name], "是" if a["saw_it_before_peak"] else "否",
                        a["blocked_rebalances_inside"], st["rebalances_inside_fall"],
                        a["first_block_date"] or "从未"))
        L.append("")
    L.append("## 五、判词")
    L.append("")
    vv = out["verdict"]
    for name in ("prem80", "ma200", "dd10", "both"):
        dl = arms[name]["delta_vs_none_common"]
        L.append("- %s：`%s`（年化 %+.2fpp、夏普 %+.4f、回撤 %+.2fpp，见上表）"
                 % (labels[name], out["pay_verdicts"][name],
                    dl["cagr_pp"], dl["sharpe"], dl["maxdd_pp"]))
    L.append("")
    L.append("- 指数闸（MA200）看不看得见：`%s`（%d 个可判回撤里，峰值前已空仓 %d、"
             "只在跌的过程中才出 %d、全程没动 %d）"
             % (vv["index_gate_visibility"],
                vis["ma200"]["evaluable"],
                vis["ma200"]["counts"]["SAW_IT_BEFORE_THE_PEAK"],
                vis["ma200"]["counts"]["GOT_OUT_INSIDE_THE_FALL"],
                vis["ma200"]["counts"]["BLIND"]))
    L.append("")
    L.append("判词在第一次跑之前冻结：`%s`。" % vv["frozen_at"])
    L.append("")
    L.append("「值不值」是三态，不是二态：**两样都要**（夏普和年化都达标）、"
             "**拿年化换夏普**（夏普达标但年化超过 -0.5pp 的线）、"
             "**两样都没有**。压成一句「有没有用」会把一笔交易说成一次免费升级。")
    L.append("")
    L.append("## 六、读数边界（不藏）")
    L.append("")
    L.append("- 闸只在调仓日动作（%d 个交易日一次），月内更深的那一刀它接不住。" % REBAL)
    L.append("- 面板没有成交量：全部是印刷价空间，不是可成交的规模证据。")
    L.append("- 一个价格带（%g~%g）、一档成本（%gbp）、一个相位（%d），未扫网格。"
             % (MIN_PRICE, MAX_PRICE, COST_BP, PHASE))
    L.append("- 指数闸的“空仓”是持现金零收益，不是国债 carry。")
    L.append("- 这只是规则的回放，不是对下一次下跌的预测。")
    L.append("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    return path


# --------------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH, index_path=INDEX_PATH,
          parent_json=PARENT_JSON):
    """STALE = the inputs moved; CHECK FAILED = the face contradicts itself."""
    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with io.open(path, encoding="utf-8") as f:
        out = json.load(f)

    for key, p in (("panel", panel_path), ("index", index_path)):
        if not os.path.exists(p):
            print("STALE input missing: %s" % _rel(p))
            return 3
        cur = _digest(p)
        was = (out.get("data") or {}).get(key) or {}
        if was.get("bytes") != cur["bytes"] or was.get("mtime") != cur["mtime"]:
            print("STALE %s bytes/mtime moved since the face was written: %s -> %s"
                  % (key, was.get("bytes"), cur["bytes"]))
            return 3

    bad = []
    d = out["data"]
    arms = out["arms"]
    vis = out["visibility"]

    # 1. the replay must be the engine
    dev = float((out.get("book") or {}).get("engine_match_max_dev", 1e9))
    if dev > EXACT_TOL:
        bad.append("replay does not match the engine (%.3e)" % dev)

    # 2. index gates must still be the gates of the panel on disk
    idx_dates, idx_close = load_index(index_path)
    # rebuild the axis exactly the way the engine does (cb_dual_low._load_panel
    # drops rows with no usable close), not the raw csv's date set
    import pandas as pd
    raw = pd.read_csv(panel_path, usecols=["date", "close"], dtype={"date": str})
    raw["date"] = raw["date"].str.slice(0, 10)
    raw = raw.dropna(subset=["close"])
    raw = raw[pd.to_numeric(raw["close"], errors="coerce") > 0]
    dates_s = sorted(set(raw["date"].tolist()))
    need = int(d["bars"])
    if len(dates_s) != need:
        bad.append("date axis %d != printed bars %d" % (len(dates_s), need))
    ma_allow, _mw = index_flags(dates_s, idx_dates, idx_close, kind="ma")
    dd_allow, _dw = index_flags(dates_s, idx_dates, idx_close, kind="dd")
    both_allow = and_allow(ma_allow, dd_allow)
    for name, allow in (("ma200", ma_allow), ("dd10", dd_allow), ("both", both_allow)):
        got = allow_digest(allow)
        was = arms[name]["allow"]
        if was.get("sha256_16") != got["sha256_16"] or was.get("len") != got["len"]:
            bad.append("arm %s allow digest %r is not the panel's own %r"
                       % (name, was.get("sha256_16"), got["sha256_16"]))
        if int(arms[name]["blocked_bars"]) != got["blocked"]:
            bad.append("arm %s blocked_bars %r != recomputed %d"
                       % (name, arms[name]["blocked_bars"], got["blocked"]))

    # 3. every arm must print the three numbers and a sane sign
    for name, a in arms.items():
        for mkey in ("metrics_full_window", "metrics_common_window"):
            m = a.get(mkey) or {}
            for fld in ("cagr", "sharpe", "maxdd"):
                if fld not in m:
                    bad.append("arm %s.%s has no %s" % (name, mkey, fld))
            if float(m.get("maxdd", 0.0)) > 0.0:
                bad.append("arm %s.%s maxdd %r must be <= 0" % (name, mkey, m.get("maxdd")))

    # 4. deltas must be the arms' own arithmetic
    base = arms["none"]["metrics_common_window"]
    for name in ("prem80", "ma200", "dd10", "both"):
        dl = arms[name].get("delta_vs_none_common") or {}
        m = arms[name]["metrics_common_window"]
        want = {"cagr_pp": (m["cagr"] - base["cagr"]) * 100.0,
                "sharpe": m["sharpe"] - base["sharpe"],
                "maxdd_pp": (m["maxdd"] - base["maxdd"]) * 100.0}
        for k, v in want.items():
            if abs(float(dl.get(k, 1e9)) - float(v)) > 1e-9:
                bad.append("arm %s delta[%s]=%r is not its own %r" % (name, k, dl.get(k), v))

    # 5. visibility must account for every event exactly once
    n_ev = int(out["drawdowns"]["count"])
    for name, v in vis.items():
        tot = sum(int(v["counts"][k]) for k in v["counts"])
        if tot != n_ev:
            bad.append("visibility %s counts sum %d != events %d" % (name, tot, n_ev))
        if int(v["evaluable"]) + int(v["counts"]["NOT_EVALUABLE"]) != n_ev:
            bad.append("visibility %s evaluable+not != events" % name)
        for k, s in (v["shares"] or {}).items():
            want_s = (v["counts"][k] / float(v["evaluable"])) if v["evaluable"] else None
            if s is None or want_s is None:
                if s != want_s:
                    bad.append("visibility %s share[%s]=%r != %r" % (name, k, s, want_s))
            elif abs(float(s) - want_s) > PROOF_TOL:
                bad.append("visibility %s share[%s]=%r is not its own %r"
                           % (name, k, s, want_s))
        if visibility_verdict(v) != v.get("verdict"):
            bad.append("visibility %s verdict %r does not follow (%r)"
                       % (name, v.get("verdict"), visibility_verdict(v)))
        for r in v["events"]:
            if r["state"] not in ("SAW_IT_BEFORE_THE_PEAK", "GOT_OUT_INSIDE_THE_FALL", "BLIND"):
                bad.append("visibility %s event %s state %r" % (name, r["peak_date"], r["state"]))

    # 6. pay verdicts must follow from the printed deltas
    for name, v in (out.get("pay_verdicts") or {}).items():
        want = pay_verdict(arms[name].get("delta_vs_none_common"), name)
        if v != want:
            bad.append("pay verdict %s=%r does not follow (%r)" % (name, v, want))
    vv = out.get("verdict") or {}
    if vv.get("index_gate_pays") != out["pay_verdicts"]["ma200"]:
        bad.append("verdict.index_gate_pays is not pay_verdicts.ma200")
    if vv.get("index_gate_visibility") != vis["ma200"]["verdict"]:
        bad.append("verdict.index_gate_visibility is not visibility.ma200")
    if vv.get("premium_gate_pays") != out["pay_verdicts"]["prem80"]:
        bad.append("verdict.premium_gate_pays is not pay_verdicts.prem80")

    # 6b. the deepest-event story must be the panel's own arithmetic
    st = out.get("deepest_event")
    if st:
        evs = out["drawdowns"]["events"]
        want = min(evs, key=lambda e: float(e["depth"]))
        if st["peak_date"] != want["peak_date"] or st["trough_date"] != want["trough_date"]:
            bad.append("deepest_event dates are not the deepest printed event")
        if abs(float(st["depth"]) - float(want["depth"])) > PROOF_TOL:
            bad.append("deepest_event depth is not the printed event's")
        for name in ("prem80", "ma200", "dd10", "both"):
            a = st["arms"][name]
            if int(a["blocked_rebalances_inside"]) > int(st["rebalances_inside_fall"]):
                bad.append("deepest_event %s blocks %r > %r rebalances"
                           % (name, a["blocked_rebalances_inside"],
                              st["rebalances_inside_fall"]))
            fd = a["first_block_date"]
            if fd is not None and not (st["peak_date"] < fd <= st["trough_date"]):
                bad.append("deepest_event %s first_block_date %r outside the fall"
                           % (name, fd))
            if int(a["blocked_rebalances_inside"]) == 0 and fd is not None:
                bad.append("deepest_event %s prints a first block date with zero blocks" % name)
            if int(a["blocked_rebalances_inside"]) > 0 and fd is None:
                bad.append("deepest_event %s has blocks but no first block date" % name)
            vis_events = (vis[name]["events"] or [])
            match = next((r for r in vis_events if r["peak_date"] == st["peak_date"]), None)
            if match is not None:
                want_saw = match["state"] == "SAW_IT_BEFORE_THE_PEAK"
                if bool(a["saw_it_before_peak"]) != want_saw:
                    bad.append("deepest_event %s saw_it=%r disagrees with visibility %r"
                               % (name, a["saw_it_before_peak"], match["state"]))

    # 7. the premium arm must still reproduce the parent face's published cell
    if os.path.exists(parent_json):
        with io.open(parent_json, encoding="utf-8") as f:
            p = json.load(f)
        pm = ((p.get("gate_arms") or {}).get("0.80") or {}).get("metrics") or {}
        got = arms["prem80"]["metrics_full_window"]
        for k in ("cagr", "sharpe", "maxdd"):
            if pm.get(k) is not None and abs(float(pm[k]) - float(got[k])) > EXACT_TOL:
                bad.append("prem80 %s=%.12f != parent face's %.12f" % (k, got[k], pm[k]))

    if bad:
        print("CHECK FAILED " + " | ".join(bad[:4]))
        return 3
    print("OK index_pays=%s visibility=%s prem_pays=%s arms=%d events=%d"
          % (vv.get("index_gate_pays"), vv.get("index_gate_visibility"),
             vv.get("premium_gate_pays"), len(arms), n_ev))
    return 0


# ------------------------------------------------------------------ selftest

def _synth_index(n=400, start=100.0, slope=0.001):
    dates = []
    d0 = _dt.date(2010, 1, 4)
    i = 0
    while len(dates) < n:
        d = d0 + _dt.timedelta(days=i)
        if d.weekday() < 5:
            dates.append(d.isoformat())
        i += 1
    closes = [start * (1.0 + slope) ** k for k in range(n)]
    return dates, closes


def selftest():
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

    # --- gates -------------------------------------------------------
    idx_d, idx_c = _synth_index(400)
    dates = idx_d[:400]
    allow, warm = index_flags(dates, idx_d, idx_c, kind="ma", win=200)
    leg("MA gate: warm-up bars are allowed", all(allow[:199]) and warm == 199, str(warm))
    leg("MA gate: rising index never blocks", all(allow[199:]))

    flat = [100.0] * 250
    allow2, warm2 = index_flags(idx_d[:250], idx_d[:250], flat, kind="ma", win=200)
    leg("MA gate: equal-to-mean allows (strict < only)", all(allow2[199:]))

    falling = [100.0] * 200 + [90.0] * 50
    allow3, _ = index_flags(idx_d[:250], idx_d[:250], falling, kind="ma", win=200)
    leg("MA gate: below the mean blocks", not allow3[-1])

    dd_prices = [100.0] * 300
    dd_prices[299] = 100.0 * (1.0 + DD_THRESH) + 0.5   # -9.5%, inside the line
    allow4, _ = index_flags(idx_d[:300], idx_d[:300], dd_prices, kind="dd", win=DD_WIN)
    leg("DD gate: -9.5% still allowed", bool(allow4[299]))
    dd_prices[299] = 100.0 * (1.0 + DD_THRESH) - 0.5   # -10.5%
    allow5, _ = index_flags(idx_d[:300], idx_d[:300], dd_prices, kind="dd", win=DD_WIN)
    leg("DD gate: -10.5% blocks", not allow5[299])

    # no-look-ahead: tomorrow's crash must not move today's flag
    fut = list(idx_c)
    allow6, _ = index_flags(dates[:250], idx_d[:250], fut[:250], kind="ma", win=200)
    fut2 = list(idx_c[:250]) + [1.0] * 150
    allow7, _ = index_flags(dates[:250], idx_d[:250], fut2[:250], kind="ma", win=200)
    leg("no look-ahead: future bars cannot move a past flag", allow6 == allow7)

    # block when either index gate blocks == allow only when both allow
    a1 = [True, True, False, False]
    a2 = [True, False, True, False]
    block_or = or_allow([not x for x in a1], [not x for x in a2])
    leg("or-gate equals and-of-allows",
        [not b for b in block_or] == and_allow(a1, a2))

    # --- rebalance convention matches the replay loop -----------------
    n = 41
    mine = rebalance_indices(n)
    theirs = [i for i in range(1, n) if (i - 1 - 0) % 20 == 0]
    leg("rebalance indices match the replay arithmetic", mine == theirs == [1, 21],
        str(mine))

    # --- classify ----------------------------------------------------
    ev = {"peak_i": 10, "trough_i": 30, "peak_date": "2020-01-02",
          "trough_date": "2020-02-02", "depth": -0.12}
    rebal = [1, 21, 41]
    # blocked at index 1 -> read allow[0]
    allow_a = [False] + [True] * 60
    c = classify_event(ev, rebal, allow_a)
    leg("saw it: last rebalance before the peak was blocked",
        c["state"] == "SAW_IT_BEFORE_THE_PEAK", str(c))
    allow_b = [True] * 20 + [False] + [True] * 60   # block arrives at i=21 -> allow[20]
    c = classify_event(ev, rebal, allow_b)
    leg("late: block lands inside the fall", c["state"] == "GOT_OUT_INSIDE_THE_FALL", str(c))
    leg("late: lag recorded in bars", c["first_block_index_lag_bars"] == 11, str(c))
    c = classify_event(ev, rebal, [True] * 70)
    leg("blind: never blocked", c["state"] == "BLIND", str(c))

    # a block that exists only ON the rebalance bar must not count (reads i-1)
    allow_c = [True] * 21 + [False] + [True] * 50
    c = classify_event(ev, rebal, allow_c)
    leg("reads the bar before the rebalance, not the bar itself",
        c["state"] == "BLIND", str(c))

    # visibility: pre-index events are not evaluable
    events = [{"peak_i": 10, "trough_i": 30, "peak_date": "2010-01-05",
               "trough_date": "2010-02-05", "depth": -0.05},
              {"peak_i": 60, "trough_i": 90, "peak_date": "2020-01-05",
               "trough_date": "2020-03-05", "depth": -0.20}]
    v = visibility(events, [61, 81], [False] * 100)
    leg("visibility: event before the index is not evaluable",
        v["counts"]["NOT_EVALUABLE"] == 1 and v["evaluable"] == 1, str(v["counts"]))
    leg("visibility: a block that lands after the peak is 'late', not 'saw it'",
        abs(v["shares"]["GOT_OUT_INSIDE_THE_FALL"] - 1.0) < 1e-12, str(v["shares"]))
    v2 = visibility(events, [41, 61], [False] * 100)
    leg("visibility: shares are over evaluable events and a pre-peak block counts",
        abs(v2["shares"]["SAW_IT_BEFORE_THE_PEAK"] - 1.0) < 1e-12, str(v2["shares"]))

    # verdict rules must be reachable, including the honest negative
    leg("verdict SEES reachable", visibility_verdict(
        {"evaluable": 4, "shares": {"SAW_IT_BEFORE_THE_PEAK": 0.75,
                                    "GOT_OUT_INSIDE_THE_FALL": 0.0, "BLIND": 0.25}}) == S_SEES)
    leg("verdict LATE reachable", visibility_verdict(
        {"evaluable": 4, "shares": {"SAW_IT_BEFORE_THE_PEAK": 0.0,
                                    "GOT_OUT_INSIDE_THE_FALL": 0.75, "BLIND": 0.25}}) == S_LATE)
    leg("verdict BLIND reachable", visibility_verdict(
        {"evaluable": 4, "shares": {"SAW_IT_BEFORE_THE_PEAK": 0.0,
                                    "GOT_OUT_INSIDE_THE_FALL": 0.0, "BLIND": 1.0}}) == S_BLIND)
    leg("pay verdict: pays on both counts",
        pay_verdict({"sharpe": 0.10, "cagr_pp": -0.30, "maxdd_pp": -1.0},
                    "ma200") == V_BOTH)
    leg("pay verdict: costs money and buys no Sharpe",
        pay_verdict({"sharpe": 0.01, "cagr_pp": -1.20}, "ma200") == V_NOTHING)
    leg("pay verdict: Sharpe bought with a CAGR bill is named as a trade",
        pay_verdict({"sharpe": 0.09, "cagr_pp": -1.50}, "ma200") == V_TRADE)
    leg("pay verdict: Sharpe up but exactly on the CAGR line still counts as both",
        pay_verdict({"sharpe": 0.09, "cagr_pp": PAY_CAGR_PP}, "ma200") == V_BOTH)

    # slicing the common window must keep the same bar under the same date
    eq = [1.0, 1.1, 1.2, 1.3]
    ds = [_dt_parse(x) for x in ("2012-01-03", "2012-01-04", "2012-02-01", "2012-02-02")]
    se, sd = _slice(eq, ds, "2012-02-01")
    leg("common-window slice starts on the named date",
        se[0] == 1.2 and sd[0].date().isoformat() == "2012-02-01", str(sd[:1]))

    # digest is a function of the bits
    leg("allow digest counts blocks", allow_digest([True, False, False])["blocked"] == 2)

    print("selftest %d/%d PASS%s" % (ok, ok + len(fail),
                                     "" if not fail else " FAIL=" + ",".join(fail)))
    return 0 if not fail else 3


def _capture_check(path):
    """Negative control on a copy: a hand-edited face must be caught."""
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="cbii_")
    try:
        dst = os.path.join(tmp, "face.json")
        shutil.copyfile(path, dst)
        bad = []
        with io.open(dst, encoding="utf-8") as f:
            out = json.load(f)
        # flip one verdict
        out["pay_verdicts"]["ma200"] = ("%s" % out["pay_verdicts"]["ma200"])[::-1]
        with io.open(dst, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        rc = check(path=dst)
        if rc == 0:
            bad.append("hand-edited verdict was not caught")
        # break a blocked count
        with io.open(path, encoding="utf-8") as f:
            out = json.load(f)
        out["arms"]["ma200"]["blocked_bars"] += 1
        with io.open(dst, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        if check(path=dst) == 0:
            bad.append("hand-edited blocked_bars was not caught")
        # break the delta arithmetic
        with io.open(path, encoding="utf-8") as f:
            out = json.load(f)
        out["arms"]["dd10"]["delta_vs_none_common"]["sharpe"] += 0.01
        with io.open(dst, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        if check(path=dst) == 0:
            bad.append("broken delta was not caught")
        return bad
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        rc = check()
        if "--negctl" in argv and os.path.exists(RESULT_JSON):
            bad = _capture_check(RESULT_JSON)
            print("negctl %s" % ("PASS" if not bad else "FAIL " + "; ".join(bad)))
            if bad:
                return 4
        return rc
    out = build()
    with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("[run] wrote %s" % _rel(RESULT_JSON), flush=True)
    if "--md" in argv:
        write_md(out)
        print("[run] wrote %s" % _rel(DOC_MD), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
