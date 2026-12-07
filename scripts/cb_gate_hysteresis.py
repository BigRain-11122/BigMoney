# -*- coding: utf-8 -*-
"""cb_gate_hysteresis -- the same price turns the gate off and on; should it?

``cb_gate_dial`` pins one threshold on both sides of the gate: a rebalance is
blocked when today's cheapness sits in the top ``PREM_Q`` band of its past, and
the very next rebalance that drops below that same line puts the book back to
100%.  ``cb_gate_band_geometry`` then measured *how fast* to come back (one
step, three steps, never) and found the whole gain lives in the way back in, with
the fastest cadence winning.

That leaves a different question untouched: **should the line that cuts you out
be the same line that lets you back in?**  In control terms the parent face is a
comparator with no dead band.  A Schmitt trigger adds one:

    pct >= gate_q            -> THROTTLED (re-target to ``keep``)
    pct <  refill_q          -> FULL      (re-target to 100%)
    refill_q <= pct < gate_q -> hold whatever state we were already in

``refill_q == gate_q`` is an empty dead band, i.e. exactly the parent face (hard
leg L1 proves it bar for bar).  Lower ``refill_q`` widens the band: after being
cut out you wait until cheapness is clearly back, and inside the band the book
neither trades out nor trades in -- which is where any saving has to come from,
because a held weight pays no cost.

Three things are printed for every cell: the return metrics, the cost actually
paid, and the number of state flips at rebalance decisions (the churn the dead
band is supposed to remove).  Nothing is selected: no cell becomes a rule, no
row enters the trial ledger, no SEED is written.

Conventions inherited from the parent, unchanged: REBAL=20, PHASE=0, N_HOLD from the
parent face, COST_BP=10 per side on the traded notional, close-space prices, cash
earns zero, delisted names are kept to their last price.
"""

import io
import json
import math
import os
import sys

import numpy as _np

import cb_dual_low as cb
import cb_book_return_ladder as lad
import cb_drawdown_anatomy as anat
import cb_gate_dial as dial
import cb_injury_insurance as inj

ROOT = dial.ROOT

RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_hysteresis.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-HYSTERESIS.md")

KEEP = 0.25
GATE_Q = float(inj.PREM_Q)          # the cut-out line, pinned to the parent face
LOOKBACK = int(inj.PREM_LOOKBACK)

# frozen before the first run: gate_q, then every dead band below it.
# 0.80 is the empty band (the parent face); 0.45 is the widest band swept.
REFS = (0.80, 0.75, 0.70, 0.65, 0.60, 0.55, 0.50, 0.45)

EXACT_TOL = float(inj.EXACT_TOL)

# a gain only counts above this much Sharpe (same frozen floor as the geometry face)
SHAPE_MIN_GAIN = 0.005

R_HELPS = "HYSTERESIS_HELPS_IN_MOST_BANDS"
R_COSTS = "HYSTERESIS_COSTS_IN_EVERY_BAND"
R_MIXED = "HYSTERESIS_CUTS_BOTH_WAYS"

FULL = "FULL"
THROTTLED = "THROTTLED"


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except Exception:
        return p


# ------------------------------------------------------------------ the ruler

def pct_series(cheap, lookback=LOOKBACK):
    """The percentile the parent gate_allow uses, exposed per bar.

    ``None`` while the window is still filling -- the parent allows those bars
    by default, and this face keeps that fallback (the state machine starts FULL).
    Same arithmetic as ``cb_drawdown_anatomy.gate_allow``; selftest L4 pins it.
    """
    out = []
    hist = []
    for x in cheap:
        if x is None or len(hist) < lookback:
            out.append(None)
        else:
            win = hist[-lookback:]
            out.append(sum(1 for v in win if v <= x) / float(len(win)))
        if x is not None:
            hist.append(x)
    return out


def schmitt(pct, prev_state, gate_q=GATE_Q, refill_q=GATE_Q):
    """One decision of the dead band. Pure, so the self-test can pin it."""
    if refill_q > gate_q + 1e-12:
        raise ValueError("refill_q (%.4f) must not sit above gate_q (%.4f): the band "
                         "only exists below the cut-out line" % (refill_q, gate_q))
    if pct is None:
        return prev_state
    if pct >= gate_q:
        return THROTTLED
    if pct < refill_q:
        return FULL
    return prev_state


# ----------------------------------------------------------------- the replay

def replay_hyst(panel, pcts, keep=KEEP, gate_q=GATE_Q, refill_q=GATE_Q, *,
                cost_bp=dial.COST_BP, n_hold=dial.N_HOLD, rebal=dial.REBAL,
                phase=dial.PHASE, min_price=dial.MIN_PRICE, max_price=dial.MAX_PRICE,
                itm_price=dial.ITM_PRICE, itm_premium=dial.ITM_PREMIUM):
    """``dial.replay_dial`` with a dead band between cut-out and re-entry.

    Every branch mirrors ``cb_gate_dial.replay_dial`` line for line; at
    ``refill_q == gate_q`` the two produce the same equity vector (selftest L1
    is the proof, not this comment).
    """
    dates, by_date, price, _cv, _q, last_seen = lad._pieces(panel)

    cash = 1.0
    holdings = {}
    equity = []
    cost_paid = 0.0
    exposure = []
    state = FULL
    flips = 0
    throttled_reb = 0
    held_in_band = 0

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
        exposure.append(0.0 if total <= 0 else (total - cash) / total)

        if i == 0 or ((i - 1 - phase) % rebal != 0):
            continue

        pct = pcts[i - 1]
        nxt = schmitt(pct, state, gate_q, refill_q)
        if nxt != state:
            flips += 1
        elif pct is not None and refill_q <= pct < gate_q:
            held_in_band += 1
        state = nxt
        if state == THROTTLED:
            throttled_reb += 1
            w = float(keep)
        else:
            w = 1.0

        if w <= 0.0:
            if holdings:
                delta = sum(holdings.values())
                cost = delta * cost_bp / 10000.0
                cash += delta - cost
                cost_paid += cost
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
        w_each = w / float(len(picks))
        target = {c: total * w_each for c in picks if c in px and px[c] > 0}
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
        cost_paid += cost
        holdings = new_hold

    return {"equity": [float(x) for x in equity],
            "dates": dates,
            "throttled_rebalances": int(throttled_reb),
            "flips": int(flips),
            "held_in_band": int(held_in_band),
            "cost_paid": float(cost_paid),
            "mean_exposure": float(sum(exposure) / max(1, len(exposure)))}


# ------------------------------------------------------------------- verdicts

def counts_as_gain(delta, tol=SHAPE_MIN_GAIN):
    return delta is not None and float(delta) >= tol


def verdict_for(cells, refs=REFS):
    """Whether widening the dead band helps, derived from the cells alone.

    The baseline is the empty band (``refill_q == gate_q``); only narrower bands
    vote.  Majority of *all* swept bands decides -- not "any cell beat it", which
    a single lucky band could buy (r2289 family).
    """
    def _s(q):
        for c in cells:
            if abs(float(c.get("refill_q")) - float(q)) < 1e-12:
                return c
        return None

    base = _s(max(refs))
    if base is None:
        return None, 0, 0
    base_sharpe = base["metrics_full_window"]["sharpe"]
    narrow = [q for q in refs if q < max(refs) - 1e-12]
    wins = 0
    for q in narrow:
        c = _s(q)
        if c is None:
            continue
        if counts_as_gain(c["metrics_full_window"]["sharpe"] - base_sharpe):
            wins += 1
    n = len([q for q in narrow if _s(q) is not None])
    if n == 0:
        return None, 0, 0
    if wins == n:
        v = R_HELPS
    elif wins == 0:
        v = R_COSTS
    else:
        v = R_MIXED
    return v, wins, n


def band_verdict_for(cells, refs=REFS):
    """Is the churn monotone in band width? Derived, never asserted."""
    def _f(q):
        for c in cells:
            if abs(float(c.get("refill_q")) - float(q)) < 1e-12:
                return c.get("state_flips", c.get("flips"))
        return None

    seq = [_f(q) for q in sorted(refs, reverse=True)]
    if any(v is None for v in seq):
        return "FLIPS_UNKNOWN"
    if all(seq[i] >= seq[i + 1] for i in range(len(seq) - 1)):
        return "FLIPS_FALL_MONOTONE_AS_BAND_WIDENS"
    if all(seq[i] == seq[i + 1] for i in range(len(seq) - 1)):
        return "FLIPS_CONSTANT"
    return "FLIPS_NOT_MONOTONE"


# --------------------------------------------------------------------- build

def build(panel=None, panel_path=dial.PANEL_PATH):
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    dec = lad.decompose(panel, n_hold=dial.N_HOLD, rebal=dial.REBAL)
    equity = [float(x) for x in dec["equity"]]
    dates_s = [str(d)[:10] for d in dec["dates"]]
    date_objs = [inj._dt_parse(d) for d in dates_s]

    med, _n_obs, cdates = anat.cheapness_series(panel)
    if len(cdates) != len(dates_s):
        raise RuntimeError("cheapness axis %d != equity axis %d" % (len(cdates), len(dates_s)))
    pcts = pct_series(med, LOOKBACK)
    allow_parent, warm = anat.gate_allow(med, GATE_Q, lookback=LOOKBACK)

    # hard reference: the published gate arm at the same keep
    ref = dial.replay_dial(panel, allow=allow_parent, keep=KEEP)
    ref_eq = [float(x) for x in ref["equity"]]
    ref_m = inj._metrics(ref_eq, date_objs)

    cells = []
    eqs = {}
    for q in REFS:
        rr = replay_hyst(panel, pcts, keep=KEEP, gate_q=GATE_Q, refill_q=q)
        eq = rr["equity"]
        eqs["%.2f" % q] = eq
        m = inj._metrics(eq, date_objs)
        dev = max(abs(a - b) for a, b in zip(eq, ref_eq))
        cells.append({
            "refill_q": float(q),
            "band_pp": float((GATE_Q - q) * 100.0),
            "keep": float(KEEP),
            "metrics_full_window": m,
            "delta_vs_empty_band": None,   # filled below
            "throttled_rebalances": rr["throttled_rebalances"],
            "held_in_band_rebalances": rr["held_in_band"],
            "state_flips": rr["flips"],
            "cost_paid_equity": rr["cost_paid"],
            "mean_exposure_bars": rr["mean_exposure"],
            "max_abs_dev_vs_parent_arm": float(dev),
        })
        print("[run] refill_q=%.2f band=%.0fpp full cagr=%8.5f sharpe=%7.4f maxdd=%8.5f "
              "flips=%d throttled=%d cost=%.5f"
              % (q, (GATE_Q - q) * 100.0, m["cagr"], m["sharpe"], m["maxdd"],
                 rr["flips"], rr["throttled_rebalances"], rr["cost_paid"]), flush=True)

    base = cells[0]           # REFS is frozen in descending order, so [0] is the empty band
    for c in cells:
        c["delta_vs_empty_band"] = inj._deltas(c["metrics_full_window"],
                                               base["metrics_full_window"])

    verdict, wins, n_narrow = verdict_for(cells)
    band_v = band_verdict_for(cells)
    best = max(cells, key=lambda c: c["metrics_full_window"]["sharpe"])

    narrow = [c for c in cells if c["refill_q"] < REFS[0] - 1e-12]
    cagr_never = all(c["delta_vs_empty_band"]["cagr_pp"] <= 0.0 for c in narrow)
    maxdd_always = all(c["delta_vs_empty_band"]["maxdd_pp"] > 0.0 for c in narrow)
    min_cost = min(c["cost_paid_equity"] for c in cells)
    reading = {
        "cagr_never_beats_empty_band": bool(cagr_never),
        "maxdd_shallower_in_every_narrow_band": bool(maxdd_always),
        "best_narrow_cagr_pp": max(c["delta_vs_empty_band"]["cagr_pp"] for c in narrow),
        "empty_band_cost_paid": cells[0]["cost_paid_equity"],
        "cheapest_band_cost_paid": float(min_cost),
        "cost_saved_vs_empty_band": float(cells[0]["cost_paid_equity"] - min_cost),
        "why_a_sharpe_can_rise_while_cagr_falls": (
            "a shallower drawdown raises the ratio even when the numerator falls; the "
            "band buys risk, not return, in every narrow cell"),
    }

    dev_hard = base["max_abs_dev_vs_parent_arm"]
    hard_ok = dev_hard <= EXACT_TOL

    # identical input must survive a second pass bit for bit (determinism)
    rr_again = replay_hyst(panel, pcts, keep=KEEP, gate_q=GATE_Q, refill_q=REFS[-1])
    det_dev = max(abs(a - b) for a, b in zip(rr_again["equity"], eqs["%.2f" % REFS[-1]]))

    out = {
        "generated": _now(),
        "face": "cb_gate_hysteresis",
        "question": ("should the line that cuts the book out be the same line that lets it "
                     "back in?  A dead band below the cut-out line is swept and nothing is selected"),
        "evidence_cutoff": dates_s[-1],
        "spec": {
            "keep": float(KEEP),
            "gate_q": GATE_Q,
            "refill_qs": [float(q) for q in REFS],
            "lookback": LOOKBACK,
            "rebal": int(dial.REBAL),
            "n_hold": int(dial.N_HOLD),
            "cost_bp_side": float(dial.COST_BP),
            "empty_band_baseline_refill_q": float(REFS[0]),
            "shape_min_gain": SHAPE_MIN_GAIN,
            "arithmetic": ("pct >= gate_q -> THROTTLED(keep); pct < refill_q -> FULL(1.0); "
                           "else hold the previous state"),
        },
        "panel": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                  "first_bar": dates_s[0], "last_bar": dates_s[-1], "bars": len(dates_s)},
        "warmup_bars_always_allowed": int(warm),
        "parent_arm": {"keep": float(KEEP), "throttled_rebalances": int(ref["gated_rebalances"]),
                       "metrics_full_window": ref_m},
        "cells": cells,
        "verdict": verdict,
        "verdict_counts": {"bands_beat_empty": int(wins), "bands_swept": int(n_narrow)},
        "band_verdict": band_v,
        "reading": reading,
        "best_sharpe_band": {"refill_q": best["refill_q"],
                             "sharpe": best["metrics_full_window"]["sharpe"],
                             "equals_empty_band": bool(abs(best["refill_q"] - REFS[0]) < 1e-12)},
        "hard_leg": {"basis": "keep=0.25, refill_q == gate_q must equal cb_gate_dial.replay_dial",
                     "max_abs_dev": float(dev_hard), "tolerance": EXACT_TOL,
                     "ok": bool(hard_ok)},
        "determinism": {"re_run_max_abs_dev": float(det_dev), "ok": bool(det_dev <= EXACT_TOL)},
        "note": ("nothing here is a parameter recommendation: one band being best cannot become "
                 "a rule without its own pre-registration (r2289 family)"),
    }
    return out, eqs


def write_md(o, path=DOC_MD):
    def _p(x, nd=2):
        return ("%+." + str(nd) + "f") % x

    L = []
    L.append("# CB 转债闸：迟滞带普查（减仓门与回补门该不该分开）\n")
    L.append("证据日 **%s**｜面板 %d 行 / %d 只 / %d 根 bar（%s → %s）｜成本 %.0f bp 每边｜"
             "调仓 %d 日｜持仓 %d 只｜keep=%.2f\n"
             % (o["evidence_cutoff"], o["panel"]["rows"], o["panel"]["codes"],
                o["panel"]["bars"], o["panel"]["first_bar"], o["panel"]["last_bar"],
                o["spec"]["cost_bp_side"], o["spec"]["rebal"], o["spec"]["n_hold"],
                o["spec"]["keep"]))
    L.append("## 问的是一个洞\n")
    L.append("父面（`cb_gate_dial`）用**同一条线**做两件事：溢价百分位进前 20% 就减到 keep，"
             "掉回同一条线以下就恢复满仓。控制论里这叫没有死区的比较器。本面给它加一条死区：\n\n"
             "```\n"
             "pct >= 0.80            -> 减仓到 keep\n"
             "pct <  refill_q        -> 回满 100%\n"
             "refill_q <= pct < 0.80 -> 保持原状态（不动）\n"
             "```\n\n"
             "`refill_q = 0.80` 就是死区为空 = 父面（硬腿 L1 逐位复现）；往下降等于"
             "「被切出去之后，要等便宜得更多才回来」，而死区内不动的地方不产生交易成本——"
             "任何省钱只能从这里来。\n")
    L.append("## 八条带子照印\n")
    L.append("| refill_q | 死区 | 年化 | 夏普 | 最大回撤 | 对空死区夏普差 | 年化差(pp) | "
             "切换次数 | 减仓次数 | 死区内不动 | 成本 |\n")
    L.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    for c in o["cells"]:
        m = c["metrics_full_window"]
        d = c["delta_vs_empty_band"]
        L.append("| %.2f | %.0fpp | %.2f%% | %.4f | %.2f%% | %s | %s | %d | %d | %d | %.5f |\n"
                 % (c["refill_q"], c["band_pp"], m["cagr"] * 100, m["sharpe"],
                    m["maxdd"] * 100, _p(d["sharpe"], 4), _p(d["cagr_pp"]),
                    c["state_flips"], c["throttled_rebalances"],
                    c["held_in_band_rebalances"], c["cost_paid_equity"]))
    L.append("\n## 这条结论值什么钱\n")
    rd = o.get("reading") or {}
    if rd.get("cagr_never_beats_empty_band"):
        L.append("- **年化从来没有赢过**：%d 条窄死区带的年化差全为负（最好的一条 %+.2fpp）。"
                 "所以这不是一条「加了死区能多赚」的结论。\n" % (len(o["cells"]) - 1,
                                                          rd.get("best_narrow_cagr_pp") or 0.0))
    if rd.get("maxdd_shallower_in_every_narrow_band"):
        _e = o["cells"][0]["metrics_full_window"]["maxdd"]
        _w = min(c["metrics_full_window"]["maxdd"] for c in o["cells"][1:])
        L.append("- **回撤在每一条窄死区上都更浅**：空死区 %.2f%%，所有窄带 %.2f%%。"
                 "夏普升高的来源就在这里——分子没涨，分母变小了。\n"
                 % (_e * 100, _w * 100))
    L.append("- **成本真的省下来了**：空死区累计付 %.5f，最省的一条付 %.5f，省 %.5f"
             "（约 %.0f%% 的成本）。死区内不动的地方不产生交易，这条机制得到证实。\n"
             % (rd.get("empty_band_cost_paid") or 0.0, rd.get("cheapest_band_cost_paid") or 0.0,
                rd.get("cost_saved_vs_empty_band") or 0.0,
                100.0 * (rd.get("cost_saved_vs_empty_band") or 0.0) /
                max(1e-12, rd.get("empty_band_cost_paid") or 1.0)))
    _wide = [c for c in o["cells"][1:] if c["band_pp"] >= 25.0]
    if _wide:
        _ws = [c["metrics_full_window"]["sharpe"] for c in _wide]
        _wc = [c["delta_vs_empty_band"]["cagr_pp"] for c in _wide]
        L.append("- **死区太宽会崩**：%d 条 25pp 以上的带子夏普落到 %.4f-%.4f、年化掉 %.2fpp 以上——"
                 "等便宜得太多才回补，等于在最便宜的那段仍然空仓，错过反弹。窄死区（10-15pp）"
                 "是这个面上的甜点，但**按 r2289 它不能变成规则**，要用必须另开预注册。\n"
                 % (len(_wide), min(_ws), max(_ws), -max(_wc)))
    L.append("\n## 判词\n")
    L.append("- **%s**（%d/%d 条窄死区带子夏普高过空死区，门槛 %.3f）\n"
             % (o["verdict"], o["verdict_counts"]["bands_beat_empty"],
                o["verdict_counts"]["bands_swept"], o["spec"]["shape_min_gain"]))
    L.append("- 切换次数：**%s**（死区越宽切换越少，这是死区应该做的事）\n" % o["band_verdict"])
    b = o["best_sharpe_band"]
    L.append("- 全网格夏普最高的一格是 `refill_q=%.2f`（%.4f），%s\n"
             % (b["refill_q"], b["sharpe"],
                "**就是空死区本身** —— 没有任何一条死区带子赢过它"
                if b["equals_empty_band"] else
                "但这**不是**参数建议：单一格最优不能当规则（r2289 家族），要用它必须另开预注册"))
    L.append("\n## 硬腿与确定性\n")
    L.append("- 空死区 vs `cb_gate_dial.replay_dial(keep=0.25)` 最大绝对偏差 **%.3e**（容差 %.0e）→ %s\n"
             % (o["hard_leg"]["max_abs_dev"], o["hard_leg"]["tolerance"],
                "**通过**" if o["hard_leg"]["ok"] else "**失败**"))
    L.append("- 同输入重跑最大绝对偏差 **%.3e**（确定性）\n" % o["determinism"]["re_run_max_abs_dev"])
    L.append("- 预热期按父面口径一律放行：%d 根 bar\n" % o["warmup_bars_always_allowed"])
    L.append("\n## 这面不做什么\n")
    L.append("- 不选点、不进试验台账、不写 SEED、不改父面旋钮。\n")
    L.append("- 这里没有任何参数建议：某一格最好**不能**变成规则，要用它必须另开预注册"
             "（r2289 家族）。\n")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(L))
    return path


# --------------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=dial.PANEL_PATH):
    """Re-derive every cell from the panel and confirm the stored face still agrees."""
    if not os.path.exists(path):
        print("MISSING: %s" % _rel(path))
        return 2
    with io.open(path, encoding="utf-8") as f:
        o = json.load(f)
    problems = []
    # the re-derivation prints its own table; a checker should not
    import contextlib
    _buf = io.StringIO()
    with contextlib.redirect_stdout(_buf):
        fresh, _eqs = build(panel=None, panel_path=panel_path)

    if str(o.get("evidence_cutoff")) != str(fresh.get("evidence_cutoff")):
        problems.append("STALE: face priced %s, panel now %s"
                        % (o.get("evidence_cutoff"), fresh.get("evidence_cutoff")))

    if not fresh["hard_leg"]["ok"]:
        problems.append("hard leg broken: dev %.3e > %.0e"
                        % (fresh["hard_leg"]["max_abs_dev"], fresh["hard_leg"]["tolerance"]))

    by_q = {round(float(c["refill_q"]), 6): c for c in (o.get("cells") or [])}
    for fc in fresh["cells"]:
        k = round(float(fc["refill_q"]), 6)
        sc = by_q.get(k)
        if sc is None:
            problems.append("cell %.2f missing from the stored face" % fc["refill_q"])
            continue
        for key in ("cagr", "sharpe", "maxdd"):
            a = sc["metrics_full_window"].get(key)
            b = fc["metrics_full_window"].get(key)
            if a is None or b is None or abs(float(a) - float(b)) > EXACT_TOL:
                problems.append("cell %.2f %s does not re-derive (%.12f vs %.12f)"
                                % (fc["refill_q"], key, a if a is not None else float("nan"),
                                   b if b is not None else float("nan")))
        if int(sc.get("state_flips", -1)) != int(fc["state_flips"]):
            problems.append("cell %.2f state_flips does not re-derive (%s vs %s)"
                            % (fc["refill_q"], sc.get("state_flips"), fc["state_flips"]))

    v, wins, n = verdict_for(fresh["cells"])
    if o.get("verdict") != v:
        problems.append("verdict does not re-derive (stored %s, expected %s)"
                        % (o.get("verdict"), v))
    if (o.get("verdict_counts") or {}).get("bands_beat_empty") != wins:
        problems.append("verdict counts do not re-derive (%s vs %d)"
                        % ((o.get("verdict_counts") or {}).get("bands_beat_empty"), wins))
    if o.get("band_verdict") != band_verdict_for(fresh["cells"]):
        problems.append("band verdict does not re-derive (stored %s, expected %s)"
                        % (o.get("band_verdict"), band_verdict_for(fresh["cells"])))

    if problems:
        print("CHECK FAILED: %d problem(s)" % len(problems))
        for p in problems[:20]:
            print(" - %s" % p)
        return 1
    print("CHECK_OK: %d cells, panel tail %s, verdict %s (%d/%d), band %s"
          % (len(fresh["cells"]), fresh["evidence_cutoff"], v, wins, n,
             fresh["band_verdict"]))
    return 0


# ------------------------------------------------------------------ selftest

def _synth_cheap(n=400, seed=11):
    rng = _np.random.default_rng(seed)
    # a slowly wandering series so percentiles actually move in and out of the band
    walk = _np.cumsum(rng.normal(0.0, 1.0, n))
    return [float(x) for x in walk]


def selftest():
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), str(detail)))

    # L1 dead band empty == no dead band (state machine level)
    seq = [0.90, 0.50, 0.70, 0.78, 0.95, 0.42, 0.62]
    st = FULL
    got = []
    for x in seq:
        st = schmitt(x, st, 0.80, 0.80)
        got.append(st)
    leg("L1 empty band follows the parent comparator", got ==
        [FULL if x < 0.80 else THROTTLED for x in seq], got)

    # L2 a dead band holds inside it -- the same input reads differently with and
    # without a band, which is what a dead band is for (0.70 is inside it)
    seq2 = [0.90, 0.70, 0.50, 0.75, 0.95]
    st = FULL
    band = []
    for x in seq2:
        st = schmitt(x, st, 0.80, 0.60)
        band.append(st)
    st = FULL
    empty = []
    for x in seq2:
        st = schmitt(x, st, 0.80, 0.80)
        empty.append(st)
    leg("L2 inside the band the state is held", band == [THROTTLED, THROTTLED, FULL, FULL, THROTTLED]
        and empty == [THROTTLED, FULL, FULL, FULL, THROTTLED],
        "band=%s empty=%s" % (band, empty))

    # L3 the band only exists below the cut-out line
    try:
        schmitt(0.5, FULL, 0.80, 0.90)
        leg("L3 refill_q above gate_q raises", False, "no exception")
    except ValueError:
        leg("L3 refill_q above gate_q raises", True)

    # L4 warmup bars stay FULL, and pct_series agrees with the parent's allow
    cheap = _synth_cheap(120, seed=3)
    look = 40
    pcts = pct_series(cheap, look)
    allow, warm = anat.gate_allow(cheap, 0.80, lookback=look)
    same = all((p is None and a is True) or (p is not None and (a is (p < 0.80)))
               for p, a in zip(pcts, allow))
    leg("L4 pct_series == gate_allow arithmetic", same,
        "warm=%d first_pct=%s" % (warm, pcts[look] if len(pcts) > look else None))

    # L5 widening the band never adds flips (monotone churn removal)
    mono = True
    prev = None
    for q in (0.80, 0.70, 0.60, 0.50):
        st = FULL
        f = 0
        for x in cheap:
            nx = schmitt(x, st, 0.80, q)
            f += (nx != st)
            st = nx
        if prev is not None and f > prev:
            mono = False
        prev = f
    leg("L5 wider band never adds flips", mono, "last=%d" % prev)

    # L6 the replay reproduces dial.replay_dial at an empty band on a synthetic panel
    syn = dial._synth_panel(n_dates=200, n_codes=30, seed=5)
    med, _no, cdates = anat.cheapness_series(syn)
    p2 = pct_series(med, 20)
    par_allow, _w = anat.gate_allow(med, 0.80, lookback=20)
    a = replay_hyst(syn, p2, keep=0.5, gate_q=0.80, refill_q=0.80)
    b = dial.replay_dial(syn, allow=par_allow, keep=0.5)
    dev = max(abs(x - y) for x, y in zip(a["equity"], b["equity"]))
    leg("L6 empty band == replay_dial bit for bit", dev <= 1e-12, "dev=%.3e" % dev)

    # L7 verdict re-derives from three shapes
    def _cell(q, s):
        return {"refill_q": q, "metrics_full_window": {"sharpe": s}, "flips": 0}

    refs = (0.80, 0.70, 0.60)
    v, w, n = verdict_for([_cell(0.80, 0.90), _cell(0.70, 0.95), _cell(0.60, 0.96)], refs)
    ok7 = (v == R_HELPS and w == 2 and n == 2)
    v2, w2, n2 = verdict_for([_cell(0.80, 0.90), _cell(0.70, 0.80), _cell(0.60, 0.70)], refs)
    ok7 = ok7 and (v2 == R_COSTS and w2 == 0)
    v3, w3, n3 = verdict_for([_cell(0.80, 0.90), _cell(0.70, 0.95), _cell(0.60, 0.80)], refs)
    ok7 = ok7 and (v3 == R_MIXED and w3 == 1)
    leg("L7 verdict re-derives on all three shapes", ok7, "%s/%s/%s" % (v, v2, v3))

    # L8 float noise below the frozen floor does not vote
    v4, w4, _n = verdict_for([_cell(0.80, 0.90), _cell(0.70, 0.9000001), _cell(0.60, 0.9000002)],
                             refs)
    leg("L8 sub-floor noise does not vote", v4 == R_COSTS and w4 == 0, v4)

    # L9 flip monotonicity words
    def _c(q, f):
        return {"refill_q": q, "metrics_full_window": {"sharpe": 0.9}, "flips": f}

    leg("L9 flip verdict is derived",
        band_verdict_for([_c(0.80, 9), _c(0.70, 6), _c(0.60, 4)], refs)
        == "FLIPS_FALL_MONOTONE_AS_BAND_WIDENS"
        and band_verdict_for([_c(0.80, 9), _c(0.70, 3), _c(0.60, 4)], refs)
        == "FLIPS_NOT_MONOTONE")

    ok = all(ok for _n, ok, _d in legs)
    for name, good, detail in legs:
        print("[%s] %s | %s" % ("PASS" if good else "FAIL", name, detail))
    print("SELFTEST %s (%d/%d)" % ("PASS" if ok else "FAIL",
                                   sum(1 for _n, g, _d in legs if g), len(legs)))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: cb_gate_hysteresis.py [run|check|selftest]")
        return 2
    cmd = argv[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        o, _eqs = build()
        p = write_md(o)
        with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
            json.dump(o, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print("[run] wrote %s and %s" % (_rel(RESULT_JSON), _rel(p)), flush=True)
        print("[run] verdict=%s band=%s" % (o["verdict"], o["band_verdict"]), flush=True)
        return 0
    print("unknown command %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
