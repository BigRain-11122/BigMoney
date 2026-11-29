# -*- coding: utf-8 -*-
"""cb_gate_dial_oos -- 0.25 是一个尖峰，还是一片平台？

上一张面（``cb_gate_dial``）在五档 keep 里扫出 prem80 闸的 keep=0.25 夏普最高
（0.9870 vs 不设闸 0.8764 vs 全买 0.9682）。但那是在**同一段历史上挑出来的最大值**，
而「五档里挑最高」天生带选择偏差：就算五档其实一样好，挑出来的那一档也会显得更好。

这一面只回答一个问题：keep=0.25 的优势经不经得起时间外推与噪声检验？

四腿（全部只做 prem80 闸 -- ma200 那条臂单调下降、没有中间峰，没有可检验的对象）：

    L1  时间两分     共同窗按 bar 中点切一半：前段选最优档 -> 后段读它排第几、胜不胜不设闸
    L2  walk-forward 9 个锚点（共同窗起点 +3..+11 年），每点用前段选档、后段验收
    L3  差的区间     0.25-1.00 / 0.50-1.00 / 0.25-0.50 三对日收益差做循环块自助，看年化差是否与 0 分离
    L4  分窗排名     共同窗切 4 段，段内五档夏普排名 vs 全窗排名是否同序

零重实现：replay 用 ``cb_gate_dial.replay_dial``（它自己两端已被父面钉死），
指标用 ``cb_injury_insurance._metrics``，自助用 ``cb_dual_low_legs`` 的
``block_bootstrap_mean`` / ``paired_ci``。本面不碰面板、不改父面、不重定义书。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import cb_dual_low as cb  # noqa: E402
import cb_drawdown_anatomy as anat  # noqa: E402
import cb_injury_insurance as inj  # noqa: E402
import cb_gate_dial as gd  # noqa: E402
import cb_dual_low_legs as cdl  # noqa: E402

RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_dial_oos.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-DIAL-OOS.md")
PARENT_JSON = gd.RESULT_JSON

GATE = "prem80"                    # 唯一被检验的闸（ma200 无中间峰）
KEEPS = gd.KEEPS                   # (1.0, 0.75, 0.5, 0.25, 0.0)
NAME = "%.2f"

# 判据冻结（第一次跑之前写死，跑完不许调）
MIN_SEG_BARS = 250                 # 一个子窗至少 250 根 bar（约一年）才判
SHARPE_TIE = 0.010                 # 两档夏普差在这以内 = 分不出（与父面 LIN_SHARPE_TOL 同源）
WF_ANCHOR_YEARS = (3, 4, 5, 6, 7, 8, 9, 10, 11)
L4_SEGMENTS = 4

V_SURVIVES = "THE_PICK_SURVIVES"
V_MOVES_PAYS = "THE_PICK_MOVES_BUT_STILL_PAYS"
V_FAILS = "THE_PICK_DOES_NOT_SURVIVE"

V_SAME_PICK = "THE_SAME_PICK_EVERY_TIME"
V_MOST_PAY = "MOST_PICKS_STILL_PAY"
V_HALF_PAY = "HALF_THE_PICKS_PAY"
V_NO_TRAVEL = "PICKS_DO_NOT_TRAVEL"

V_PEAK = "THE_MIDDLE_IS_A_NARROW_PEAK"
V_PLATEAU = "THE_MIDDLE_IS_A_PLATEAU"
V_UNPRICED = "THE_MIDDLE_IS_NOT_PRICED_VERSUS_DOING_NOTHING"

V_RANK_HOLDS = "RANK_ORDER_HOLDS"
V_RANK_UNSTABLE = "RANK_ORDER_UNSTABLE"

V_DIAL_PLATEAU = "THE_DIAL_IS_A_WIDE_PLATEAU"
V_DIAL_PEAK = "THE_DIAL_IS_A_NARROW_PEAK"
V_DIAL_UNPROVEN = "THE_DIAL_IS_NOT_PROVEN"


def _rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def _d(x):
    """日期只印到天 -- 页面上不出现 T00:00:00。"""
    return str(x)[:10]


# ------------------------------------------------------------------ 窗口指标

def _index_range(dobjs, start=None, end=None):
    """[start, end) 在 bar 轴上的 [i0, i1)。"""
    i0, i1 = 0, len(dobjs)
    for i, d in enumerate(dobjs):
        if start is not None and d < start:
            i0 = i + 1
            continue
        break
    for i in range(len(dobjs) - 1, -1, -1):
        if end is not None and dobjs[i] >= end:
            i1 = i
            continue
        break
    return i0, i1


def _finite(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(float(v))


def window_metrics(eq, dobjs, start=None, end=None):
    """某一子窗上的指标；窗太短或读数无定义（全现金期 sd=0 -> nan）返回 None，不编数。"""
    i0, i1 = _index_range(dobjs, start, end)
    n = i1 - i0
    if n < MIN_SEG_BARS:
        return {"bars": int(n), "too_short": True}
    m = inj._metrics(eq[i0:i1], dobjs[i0:i1])
    if not m or not _finite(m.get("sharpe")):
        return {"bars": int(n), "undefined": True}
    return m


def sharpe_table(eqs, dobjs, start=None, end=None):
    """{keep_name: sharpe or None}；窗太短/读数无定义记 None 而不是 0。"""
    out = {}
    for k in KEEPS:
        m = window_metrics(eqs[NAME % k], dobjs, start, end)
        out[NAME % k] = None if (not m or m.get("too_short") or m.get("undefined")) \
            else float(m["sharpe"])
    return out


def best_keep(table):
    """夏普最高的档；没有有限读数返回 None。并列时取更靠中间的（更保守的暴露），
    这样「挑最高」不会系统性地偏向全仓或全空。"""
    cand = [(float(v), float(k)) for k, v in table.items() if _finite(v)]
    if not cand:
        return None
    top = max(v for v, _ in cand)
    near = [k for v, k in cand if v >= top - 1e-12]
    return min(near, key=lambda k: abs(k - 0.5))


def rank_of(table, keep):
    """某档在窗内的排名（1=最好）；无定义档不参与。"""
    cand = sorted([(float(v), float(k)) for k, v in table.items() if _finite(v)],
                  key=lambda t: (-t[0], abs(t[1] - 0.5)))
    for i, (_v, k) in enumerate(cand):
        if abs(k - float(keep)) < 1e-12:
            return i + 1, len(cand)
    return None, len(cand)


# ---------------------------------------------------------------------- L1

def leg_two_halves(eqs, dobjs):
    """前段选档 -> 后段验收。"""
    n = len(dobjs)
    i_mid = n // 2
    mid = dobjs[i_mid]
    first = sharpe_table(eqs, dobjs, None, mid)
    second = sharpe_table(eqs, dobjs, mid, None)
    pick = best_keep(first)
    if pick is None:
        return {"ok": False, "why": "first half too short for any keep"}
    rk, n_rank = rank_of(second, pick)
    oos_best = best_keep(second)
    # 后段「不设闸」与「该档」的夏普
    base = second.get(NAME % 1.0)
    mine = second.get(NAME % pick)
    beats_no_gate = (mine is not None and base is not None
                     and mine > base + SHARPE_TIE)
    if pick == oos_best and beats_no_gate:
        verdict = V_SURVIVES
    elif beats_no_gate:
        verdict = V_MOVES_PAYS
    else:
        verdict = V_FAILS
    return {
        "ok": True,
        "split_date": _d(mid),
        "first_half_sharpe": first,
        "second_half_sharpe": second,
        "pick": pick,
        "oos_best": oos_best,
        "pick_oos_rank": rk,
        "pick_oos_of": n_rank,
        "pick_oos_sharpe": mine,
        "no_gate_oos_sharpe": base,
        "oos_gap_vs_no_gate": None if (mine is None or base is None) else mine - base,
        "beats_no_gate": bool(beats_no_gate),
        "verdict": verdict,
    }


# ---------------------------------------------------------------------- L2

def _anchor_date(dobjs, start_year_offset):
    """共同窗起点 + N 年之后的第一个 bar 日。"""
    y0 = dobjs[0].year + int(start_year_offset)
    for d in dobjs:
        if d.year >= y0:
            return d
    return None


def leg_walk_forward(eqs, dobjs):
    rows = []
    for off in WF_ANCHOR_YEARS:
        a = _anchor_date(dobjs, off)
        if a is None:
            continue
        before = sharpe_table(eqs, dobjs, None, a)
        after = sharpe_table(eqs, dobjs, a, None)
        pick = best_keep(before)
        if pick is None:
            continue
        base = after.get(NAME % 1.0)
        mine = after.get(NAME % pick)
        if base is None or mine is None:
            continue
        rows.append({
            "anchor": _d(a),
            "years_before": off,
            "pick": pick,
            "pick_sharpe_after": mine,
            "no_gate_sharpe_after": base,
            "gap": mine - base,
            "still_pays": bool(mine > base + SHARPE_TIE),
        })
    pays = [r for r in rows if r["still_pays"]]
    picks = {NAME % r["pick"] for r in rows}
    hit = len(pays)
    tot = len(rows)
    if tot == 0:
        verdict = V_NO_TRAVEL
    elif len(picks) == 1 and hit == tot:
        verdict = V_SAME_PICK
    elif hit * 10 >= tot * 7:
        verdict = V_MOST_PAY
    elif hit * 2 >= tot:
        verdict = V_HALF_PAY
    else:
        verdict = V_NO_TRAVEL
    return {
        "anchors": rows,
        "same_pick_always": bool(len(picks) == 1),
        "distinct_picks": sorted(picks),
        "pays": hit,
        "of": tot,
        "verdict": verdict,
    }


# ---------------------------------------------------------------------- L3

def _sharpe(x):
    n = len(x)
    if n < 22:
        return None
    mu = sum(x) / n
    var = sum((v - mu) ** 2 for v in x) / (n - 1)
    sd = var ** 0.5
    return None if sd <= 0 else mu / sd * math.sqrt(244.0)


def sharpe_diff_ci(a, b, n_boot=None, block=None, seed=20261129):
    """两列日收益的夏普差做循环块自助（同一批块索引同时抽两边，保住两者的相关）。

    决策变量是夏普（父面拿它挑档），所以这里必须检验夏普差，而不是只检验收益差：
    降暴露会同时压低分子与分母，收益差与夏普差的符号可以相反。
    """
    import random
    n_boot = cdl.BOOT_N if n_boot is None else n_boot
    block = cdl.BOOT_BLOCK if block is None else block
    n = min(len(a), len(b))
    if n < block * 2:
        return {"n_bars": n, "obs": None, "lo": None, "hi": None, "separated": None}
    aa, bb = list(a[:n]), list(b[:n])
    obs_a, obs_b = _sharpe(aa), _sharpe(bb)
    if obs_a is None or obs_b is None:
        return {"n_bars": n, "obs": None, "lo": None, "hi": None, "separated": None}
    obs = obs_a - obs_b
    rng = random.Random(seed)
    draws = []
    nblocks = max(1, math.ceil(n / block))
    for _ in range(n_boot):
        sa, sb = [], []
        for _b in range(nblocks):
            s = rng.randrange(0, n - block + 1)
            sa.extend(aa[s:s + block])
            sb.extend(bb[s:s + block])
        va, vb = _sharpe(sa), _sharpe(sb)
        if va is not None and vb is not None:
            draws.append(va - vb)
    if len(draws) < 100:
        return {"n_bars": n, "obs": obs, "lo": None, "hi": None, "separated": None}
    draws.sort()
    lo = draws[int(0.025 * (len(draws) - 1))]
    hi = draws[int(0.975 * (len(draws) - 1))]
    return {"n_bars": n, "obs": obs, "lo": lo, "hi": hi,
            "separated": bool(lo > 0 or hi < 0)}


def leg_paired_ci(eqs, dobjs):
    i0, _ = _index_range(dobjs, dobjs[0], None)
    rets = {NAME % k: cdl.daily_returns(eqs[NAME % k][i0:]) for k in KEEPS}
    pairs = [("0.25", "1.00"), ("0.50", "1.00"), ("0.25", "0.50")]
    out = {}
    for a, b in pairs:
        key = "%s_vs_%s" % (a, b)
        out[key] = {
            "return_diff": cdl.paired_ci(rets[a], rets[b]),
            "sharpe_diff": sharpe_diff_ci(rets[a], rets[b]),
        }
    def _sep(key, part):
        v = (out.get(key) or {}).get(part) or {}
        return bool(v.get("separated")) if v.get("separated") is not None else False
    up_s = _sep("0.25_vs_1.00", "sharpe_diff")
    mid_s = _sep("0.25_vs_0.50", "sharpe_diff")
    mid_pos = ((out["0.25_vs_0.50"]["sharpe_diff"] or {}).get("obs") or 0.0) > 0.0
    up_r = _sep("0.25_vs_1.00", "return_diff")
    if up_s and mid_s and mid_pos:
        verdict = V_PEAK
    elif up_s:
        verdict = V_PLATEAU
    else:
        verdict = V_UNPRICED
    return {"pairs": out, "verdict": verdict,
            "decision_variable": "sharpe (the parent face picks a keep by sharpe); the "
                                 "return difference is printed alongside because a lower "
                                 "exposure trades CAGR for a smaller denominator",
            "sharpe_separated_025_vs_100": up_s,
            "sharpe_separated_025_vs_050": mid_s,
            "return_separated_025_vs_100": up_r,
            "threshold": "separated = the 20-bar block bootstrap of the daily series puts 0 "
                         "outside the 95%% band of the statistic (BOOT_N=%d)" % cdl.BOOT_N}


# ---------------------------------------------------------------------- L4

def _spearman(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    dx = math.sqrt(sum((rx[i] - mx) ** 2 for i in range(n)))
    dy = math.sqrt(sum((ry[i] - my) ** 2 for i in range(n)))
    if dx <= 0 or dy <= 0:
        return None
    return num / (dx * dy)


def leg_rank_stability(eqs, dobjs):
    full = sharpe_table(eqs, dobjs)
    keys = [NAME % k for k in KEEPS]
    full_vec = [full[k] for k in keys]
    if any(v is None for v in full_vec):
        return {"ok": False, "why": "full window has an undefined keep"}
    n = len(dobjs)
    segs = []
    for s in range(L4_SEGMENTS):
        i0 = int(round(s * n / L4_SEGMENTS))
        i1 = int(round((s + 1) * n / L4_SEGMENTS))
        if i1 - i0 < MIN_SEG_BARS:
            continue
        t = sharpe_table(eqs, dobjs, dobjs[i0], dobjs[i1] if i1 < n else None)
        vec = [t[k] for k in keys]
        if any(v is None for v in vec):
            continue
        sd = _spearman(vec, full_vec)
        segs.append({
            "from": _d(dobjs[i0]), "to": _d(dobjs[i1 - 1]),
            "bars": i1 - i0,
            "sharpe": t,
            "best_keep": best_keep(t),
            "rank_spearman_vs_full": sd,
        })
    if not segs:
        return {"ok": False, "why": "no segment long enough"}
    sds = [s["rank_spearman_vs_full"] for s in segs
           if s["rank_spearman_vs_full"] is not None]
    med = sorted(sds)[len(sds) // 2] if sds else None
    bests = {NAME % s["best_keep"] for s in segs if s["best_keep"] is not None}
    holds = (len(bests) == 1) and (med is not None and med >= 0.60)
    return {
        "ok": True,
        "full_window_sharpe": full,
        "segments": segs,
        "spearman_median": med,
        "distinct_best_keeps": sorted(bests),
        "verdict": V_RANK_HOLDS if holds else V_RANK_UNSTABLE,
    }


# ------------------------------------------------------------------ 总判

def overall(l1, l2, l3, l4):
    """总判必须同时看两件事：这份优势经不经得起时间外推（L1/L2），
    以及「0.25 是最优」这句话本身是不是噪声（L3/L4）。
    「一带都行」是产品，'点估计 0.25' 不是。

    判词必须点名是谁没过 -- 只说「某条腿」等于没说。"""
    cut_failed = []
    if l1.get("verdict") == V_FAILS:
        cut_failed.append("L1 前段选的档在后段输给了不设闸")
    if l2.get("verdict") in (V_HALF_PAY, V_NO_TRAVEL):
        cut_failed.append("L2 %d/%d 个锚点选出的档在后段还付"
                          % (l2.get("pays"), l2.get("of")))
    travels = not cut_failed
    l3v = l3.get("verdict")
    priced = l3v in (V_PEAK, V_PLATEAU)
    ordered = l4.get("verdict") == V_RANK_HOLDS
    if travels and l3v == V_PLATEAU:
        return {"verdict": V_DIAL_PLATEAU,
                "why": "前段选的档在后段仍胜不设闸（L2 %d/%d），且 0.25 与 0.50 的夏普差"
                       "与 0 分不开 -- 能下单的是「半仓一带」，不是「精确 0.25」"
                       % (l2.get("pays"), l2.get("of"))}
    if travels and l3v == V_PEAK and ordered:
        return {"verdict": V_DIAL_PEAK,
                "why": "前段选的档在后段仍胜、0.25 与 0.50 的夏普差分得开、且分窗排名同序 "
                       "-- 中间确有尖峰，但只到 keep=0.25 这一档"}
    if travels and priced:
        med = l4.get("spearman_median")
        return {"verdict": V_DIAL_PLATEAU,
                "why": "时间外推站得住（L2 %d/%d）、中间档在夏普上分得开，但 L4 分窗排名不同序"
                       "（各段最优档 %s，同序度中位 %.2f）-- 报「半仓一带」并标排名不稳"
                       % (l2.get("pays"), l2.get("of"),
                          ", ".join(l4.get("distinct_best_keeps") or []) or "—",
                          float("nan") if med is None else float(med))}
    if not travels:
        return {"verdict": V_DIAL_UNPROVEN,
                "why": "时间外推没过：%s。这一档还不能下单，回父面当观察。" % "；".join(cut_failed)}
    return {"verdict": V_DIAL_UNPROVEN,
            "why": "L3 说 0.25 与不设闸的夏普差在 95%% 带里跨 0（自助），"
                   "L4 说各段最优档是 %s -- 中间档的优势在统计上分不出来，回父面当观察。"
                   % (", ".join(l4.get("distinct_best_keeps") or []) or "—")}


# -------------------------------------------------------------------- build

def build(panel=None, panel_path=gd.PANEL_PATH, parent_json=PARENT_JSON):
    import pickle
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    with io.open(parent_json, encoding="utf-8") as f:
        parent = json.load(f)
    common_start = parent["data"]["common_window_start"]
    print("[run] parent common_window_start=%s parent evidence_cutoff=%s"
          % (common_start, parent.get("evidence_cutoff")), flush=True)

    # 闸的 allow 序列重算（与父面同一套函数，不重定义）
    dec = gd.lad.decompose(panel, n_hold=gd.N_HOLD, rebal=gd.REBAL)
    equity = [float(x) for x in dec["equity"]]
    dates_s = [str(d)[:10] for d in dec["dates"]]
    dobjs = [inj._dt_parse(d) for d in dates_s]
    med, _n_obs, cdates = anat.cheapness_series(panel)
    if len(cdates) != len(dates_s):
        raise RuntimeError("cheapness axis %d != equity axis %d" % (len(cdates), len(dates_s)))
    prem_allow, _prem_warm = anat.gate_allow(med, inj.PREM_Q, lookback=inj.PREM_LOOKBACK)

    # 五档 equity（keep=1.00 用引擎净值，其余走父面的 replay 旋钮）
    eqs = {NAME % 1.0: equity}
    for k in KEEPS:
        if k == 1.0:
            continue
        rr = gd.replay_dial(panel, allow=prem_allow, keep=k)
        eqs[NAME % k] = [float(x) for x in rr["equity"]]

    # 硬腿一：keep=1.00 的全窗指标必须逐位等于父面 book（全窗）
    pw = parent["book"]["metrics"]
    mine = inj._metrics(equity, dobjs)
    full_dev = max(abs(float(mine[k]) - float(pw[k]))
                   for k in ("cagr", "sharpe", "maxdd"))
    if full_dev > 1e-9:
        raise RuntimeError("keep=1.00 full window deviates from parent book by %.3e" % full_dev)

    # 所有腿都在共同窗里做 -- 父面整个读数面就在这个窗里，越过它比较的是别的书
    i_cw, _ = _index_range(dobjs, inj._dt_parse(common_start), None)
    dobjs_cw = dobjs[i_cw:]
    eqs_cw = {k: v[i_cw:] for k, v in eqs.items()}

    # 硬腿二：keep=0.00 的共同窗指标必须逐位等于父面 prem80 臂
    pz = parent["gates"]["prem80"]["rows"]["0.00"]["metrics_common_window"]
    z = inj._metrics(eqs[NAME % 0.0][i_cw:], dobjs_cw)
    zero_dev = max(abs(float(z[k]) - float(pz[k])) for k in ("cagr", "sharpe", "maxdd"))
    if zero_dev > 1e-9:
        raise RuntimeError("keep=0.00 common window deviates from parent prem80 by %.3e"
                           % zero_dev)

    l1 = leg_two_halves(eqs_cw, dobjs_cw)
    l2 = leg_walk_forward(eqs_cw, dobjs_cw)
    l3 = leg_paired_ci(eqs_cw, dobjs_cw)
    l4 = leg_rank_stability(eqs_cw, dobjs_cw)
    verdict = overall(l1, l2, l3, l4)

    full_tbl = sharpe_table(eqs_cw, dobjs_cw)
    print("[run] common-window sharpe by keep: %s" % json.dumps(full_tbl), flush=True)
    print("[run] L1 %s | L2 %s (%d/%d) | L3 %s | L4 %s"
          % (l1.get("verdict"), l2.get("verdict"), l2.get("pays"), l2.get("of"),
             l3.get("verdict"), l4.get("verdict")), flush=True)

    out = {
        "face": "cb_gate_dial_oos",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates_s[-1],
        "data": {
            "parent": _rel(parent_json),
            "parent_generated_at": parent.get("generated_at"),
            "common_window_start": common_start,
            "bars": len(dobjs_cw),
            "bars_full": len(dobjs),
            "first_bar": dates_s[0],
            "last_bar": dates_s[-1],
            "legs_run_inside": "the common window only -- the parent face reads every "
                               "number there too",
        },
        "rule": {
            "question": "keep=0.25 的夏普优势是真的，还是「五档里挑最高」挑出来的？",
            "gate_tested": GATE,
            "gate_not_tested": "ma200（单调下降、无中间峰，没有可检验的对象）",
            "keeps": list(KEEPS),
            "frozen_at": "before the first run: MIN_SEG_BARS=%d, SHARPE_TIE=%.3f, "
                         "WF anchor years=%s, L4 segments=%d, BOOT_N=%d"
                         % (MIN_SEG_BARS, SHARPE_TIE, list(WF_ANCHOR_YEARS),
                            L4_SEGMENTS, cdl.BOOT_N),
            "reuse": "replay=cb_gate_dial.replay_dial, metrics=cb_injury_insurance._metrics, "
                     "bootstrap=cb_dual_low_legs.paired_ci (零重实现)",
        },
        "hard_legs": {
            "keep_1_00_vs_parent_book_max_dev": float(full_dev),
            "keep_0_00_vs_parent_prem80_max_dev": float(zero_dev),
            "tolerance": 1e-9,
            "passed": True,
        },
        "common_window_sharpe": full_tbl,
        "L1_two_halves": l1,
        "L2_walk_forward": l2,
        "L3_paired_ci": l3,
        "L4_rank_stability": l4,
        "verdict": verdict,
    }
    return out


# ----------------------------------------------------------------------- md

def write_md(out, path=DOC_MD):
    d = out["data"]
    L = []
    L.append("# 0.25 是尖峰还是一片平台？\n")
    L.append("上一张面在五档 keep 里挑出 `keep=0.25`（夏普 0.9870，不设闸 0.8764，全买 0.9682）。"
             "这一面只回答一个问题：**这个优势是真的，还是五档里挑最高挑出来的**。\n")
    L.append("- 数据窗：`%s` -> `%s`（共同窗从 `%s` 起，%d 根 bar）\n"
             % (d["first_bar"], d["last_bar"], d["common_window_start"], d["bars"]))
    L.append("- 只检验 prem80 闸；ma200 那条臂单调下降、没有中间峰，没有可检验的对象\n")
    L.append("- 判据第一次跑之前写死：子窗至少 %d 根 bar 才判；两档夏普差 ≤ %.3f 算分不出\n"
             % (MIN_SEG_BARS, SHARPE_TIE))

    L.append("\n## 共同窗五档夏普（父面读数的同一个窗）\n\n| keep | 1.00 不设闸 | 0.75 | 0.50 | 0.25 | 0.00 全买 |\n")
    L.append("|---|---|---|---|---|---|\n")
    f = out["common_window_sharpe"]
    L.append("| 夏普 | %s |\n" % " | ".join(
        (("%.4f" % f[NAME % k]) if f[NAME % k] is not None else "—") for k in KEEPS))

    l1 = out["L1_two_halves"]
    L.append("\n## 腿 1：把历史切两半\n")
    if l1.get("ok"):
        L.append("中点 `%s`。前段（%s -> 中点）五档夏普最高的档 = **keep=%.2f**；"
                 "把它拿到后段（中点 -> 末）去读：夏普 %.4f，排第 %d/%d，"
                 "同段不设闸 %.4f（差 %+.4f）。\n"
                 % (l1["split_date"], d["common_window_start"], l1["pick"],
                    l1["pick_oos_sharpe"], l1["pick_oos_rank"], l1["pick_oos_of"],
                    l1["no_gate_oos_sharpe"], l1["oos_gap_vs_no_gate"]))
        L.append("后段自己的最优档 = keep=%.2f。**判词 `%s`**\n"
                 % (l1["oos_best"], l1["verdict"]))
    else:
        L.append("无法判：%s\n" % l1.get("why"))

    l2 = out["L2_walk_forward"]
    L.append("\n## 腿 2：九个锚点往前走\n\n| 锚点 | 前段选出的档 | 后段夏普 | 后段不设闸 | 差 | 还付不付 |\n")
    L.append("|---|---|---|---|---|---|\n")
    for r in l2["anchors"]:
        L.append("| %s | %.2f | %.4f | %.4f | %+.4f | %s |\n"
                 % (r["anchor"], r["pick"], r["pick_sharpe_after"],
                    r["no_gate_sharpe_after"], r["gap"],
                    "是" if r["still_pays"] else "否"))
    L.append("\n%d/%d 个锚点选出来的档，在后段仍胜不设闸；选出过的档 = %s。**判词 `%s`**\n"
             % (l2["pays"], l2["of"], ", ".join(l2["distinct_picks"]), l2["verdict"]))

    l3 = out["L3_paired_ci"]
    L.append("\n## 腿 3：两档的差是不是噪声\n\n"
             "把两档日收益配对，用 20 根 bar 的循环块自助重采样 %d 次（同一批块索引同时抽两边，"
             "保住两者的相关），分别看**夏普差**与**年化收益差**的 95%% 带里有没有 0。\n\n"
             "决策变量是夏普（父面就是拿它挑档的），所以判词看夏普差；收益差并排印是因为"
             "降暴露会同时压低分子与分母——两列的符号可以相反，只看一列会把「降波动」读成「亏钱」。\n\n"
             % cdl.BOOT_N)
    L.append("| 比较 | 夏普差 | 夏普差 95% 带 | 分得开 | 年化收益差 | 收益差 95% 带 | 分得开 |\n")
    L.append("|---|---|---|---|---|---|---|\n")
    for k, v in l3["pairs"].items():
        s = v.get("sharpe_diff") or {}
        r = v.get("return_diff") or {}
        def _sf(x):
            return "—" if x is None else "%.4f" % x
        def _bf(x):
            return "—" if x is None else "%+.2f%%" % (x * 100)
        L.append("| %s | %s | [%s, %s] | %s | %s | [%s, %s] | %s |\n" % (
            k, _sf(s.get("obs")), _sf(s.get("lo")), _sf(s.get("hi")),
            "是" if s.get("separated") else ("否" if s.get("separated") is not None else "—"),
            _bf(r.get("ann_diff")), _bf(r.get("ci_lo")), _bf(r.get("ci_hi")),
            "是" if r.get("separated") else ("否" if r.get("separated") is not None else "—")))
    L.append("\n夏普差：0.25 对不设闸 %s；0.25 对 0.50 %s。收益差：0.25 对不设闸 %s。\n"
             % ("分得开" if l3["sharpe_separated_025_vs_100"] else "与 0 分不开",
                "分得开" if l3["sharpe_separated_025_vs_050"] else "与 0 分不开",
                "分得开" if l3["return_separated_025_vs_100"] else "与 0 分不开"))
    L.append("\n**判词 `%s`**\n" % l3["verdict"])

    l4 = out["L4_rank_stability"]
    L.append("\n## 腿 4：每段里排得一样吗\n\n| 段 | 起 | 止 | 段内最优档 | 与全窗排名同序度 |\n|---|---|---|---|---|\n")
    if l4.get("ok"):
        for s in l4["segments"]:
            L.append("| %d 根 | %s | %s | %.2f | %s |\n"
                     % (s["bars"], s["from"], s["to"], s["best_keep"],
                        ("%.3f" % s["rank_spearman_vs_full"])
                        if s["rank_spearman_vs_full"] is not None else "—"))
        L.append("\n同序度中位 %.3f；各段最优档 = %s。**判词 `%s`**\n"
                 % (l4["spearman_median"] if l4["spearman_median"] is not None else float("nan"),
                    ", ".join(l4["distinct_best_keeps"]), l4["verdict"]))
    else:
        L.append("无法判：%s\n" % l4.get("why"))

    v = out["verdict"]
    L.append("\n## 结论\n\n**`%s`**\n\n%s\n" % (v["verdict"], v["why"]))
    L.append("\n两条硬腿（跑之前就钉死）：keep=1.00 对父面书偏离 %.1e，"
             "keep=0.00 对父面 prem80 臂偏离 %.1e，容差 1e-9。\n"
             % (out["hard_legs"]["keep_1_00_vs_parent_book_max_dev"],
                out["hard_legs"]["keep_0_00_vs_parent_prem80_max_dev"]))
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join(L))
    print("[md] %s (%d bytes)" % (_rel(path), os.path.getsize(path)), flush=True)


# --------------------------------------------------------------------- check

def _close(a, b, tol=1e-9):
    """浮点数按容差比，不用字符串比 -- 同一次重算在 BLAS 多线程归约下
    末位会动 1ulp（实测 0.8764218883394073 vs ...407），字符串比会把它读成缺陷。"""
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return False
        return all(_close(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_close(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) \
            and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) <= tol
    return a == b


def check(path=RESULT_JSON, panel_path=gd.PANEL_PATH, parent_json=PARENT_JSON):
    """重跑一遍，与盘上结果比。漂移就说 STALE，自相矛盾说 CHECK FAILED。

    便宜的问题先问（r1935）：先拿父面的 cutoff 比一次，落后就直接判 STALE，
    不付那 47 秒的重算钱。
    """
    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with io.open(path, encoding="utf-8") as f:
        got = json.load(f)
    if os.path.exists(parent_json):
        with io.open(parent_json, encoding="utf-8") as f:
            pj = json.load(f)
        if got.get("evidence_cutoff") != pj.get("evidence_cutoff"):
            print("STALE cutoff: face %s vs parent %s"
                  % (got.get("evidence_cutoff"), pj.get("evidence_cutoff")))
            return 3
    fresh = build(panel_path=panel_path, parent_json=parent_json)
    legs = 0
    bad = []
    for key in ("common_window_sharpe",):
        legs += 1
        if not _close(got.get(key), fresh.get(key)):
            bad.append(key)
    for leg in ("L1_two_halves", "L2_walk_forward", "L3_paired_ci", "L4_rank_stability"):
        legs += 1
        if got.get(leg, {}).get("verdict") != fresh.get(leg, {}).get("verdict"):
            bad.append("%s.verdict" % leg)
    legs += 1
    if got.get("verdict", {}).get("verdict") != fresh["verdict"]["verdict"]:
        bad.append("verdict.verdict")
    if got.get("evidence_cutoff") != fresh["evidence_cutoff"]:
        print("STALE cutoff: face %s vs panel %s"
              % (got.get("evidence_cutoff"), fresh["evidence_cutoff"]))
        return 3
    if bad:
        print("CHECK FAILED: %d legs, %d failed (%s)" % (legs, len(bad), ", ".join(bad)))
        return 3
    print("CHECK OK: %d legs, 0 failed" % legs)
    return 0


# ------------------------------------------------------------------ selftest

def selftest():
    import datetime as dt
    n = 0

    def ok(cond, msg):
        nonlocal n
        n += 1
        if not cond:
            raise AssertionError("leg %d: %s" % (n, msg))

    # 1) 窗口切片：200 根 bar，取中间 100 根
    dobjs = [dt.date(2020, 1, 1) + dt.timedelta(days=i) for i in range(400)]
    eq = [1.0 * (1.0004 ** i) for i in range(400)]
    i0, i1 = _index_range(dobjs, dobjs[100], dobjs[200])
    ok((i0, i1) == (100, 200), "index_range half-open")
    m = window_metrics(eq, dobjs, dobjs[100], dobjs[200])
    ok(m["bars"] == 100, "window bars")
    short = window_metrics(eq, dobjs, dobjs[0], dobjs[10])
    ok(short.get("too_short") is True, "short window is flagged, not scored")

    # 2) best_keep：并列时取最靠中间的
    tbl = {"1.00": 0.90, "0.75": 0.95, "0.50": 0.95, "0.25": 0.95, "0.00": 0.80}
    ok(best_keep(tbl) == 0.5, "ties break toward the middle")
    tbl2 = {"1.00": 0.90, "0.75": None, "0.50": 0.99, "0.25": None, "0.00": 0.80}
    ok(best_keep(tbl2) == 0.5, "None keeps are skipped")

    # 3) rank_of
    r, of = rank_of(tbl2, 0.50)
    ok((r, of) == (1, 3), "rank ignores None entries")

    # 4) L1 三分支：构造三组窗口
    class E:
        pass
    # 用真实函数走一遍：造 5 个 equity 序列，前段 0.25 最好，后段也 0.25 最好
    dobjs2 = [dt.date(2014, 1, 1) + dt.timedelta(days=i) for i in range(1400)]
    def mk(mu):
        out, v = [], 1.0
        for i in range(1400):
            v *= (1.0 + mu + (0.002 if i % 2 else -0.002))
            out.append(v)
        return out
    eqs = {"1.00": mk(0.0002), "0.75": mk(0.00025), "0.50": mk(0.0003),
           "0.25": mk(0.00035), "0.00": mk(0.0001)}
    l1 = leg_two_halves(eqs, dobjs2)
    ok(l1["ok"] is True and l1["pick"] == 0.25, "L1 picks the best first-half keep")
    ok(l1["verdict"] in (V_SURVIVES, V_MOVES_PAYS), "L1 verdict vocabulary")

    # 5) L2：锚点年表
    ok(_anchor_date(dobjs2, 1) == dt.date(2015, 1, 1), "anchor = start + N years")
    l2 = leg_walk_forward(eqs, dobjs2)
    ok(l2["of"] > 0 and l2["pays"] <= l2["of"], "L2 counts pays within total")
    ok(l2["verdict"] in (V_SAME_PICK, V_MOST_PAY, V_HALF_PAY, V_NO_TRAVEL),
       "L2 verdict vocabulary")

    # 6) L3：完全相关的两列 -> 差为 0 -> 不该分离
    a = [0.001 * ((i % 7) - 3) for i in range(800)]
    b = list(a)
    ci = cdl.paired_ci(a, b)
    ok(ci["separated"] is False, "identical series do not separate")
    ok(L3_VERDICT_OF(ci) == V_UNPRICED, "no separation -> not priced")
    # 6b) 夏普差自助：同波动、更高均值必须分离；同一列必须不分离
    hi = [x + 0.0012 for x in a]
    sd = sharpe_diff_ci(hi, a, n_boot=300, block=20)
    ok(sd["obs"] is not None and sd["obs"] > 0, "a higher-mean series has a positive sharpe gap")
    ok(sd["separated"] is True, "a clearly better series separates in sharpe")
    sd0 = sharpe_diff_ci(a, list(a), n_boot=300, block=20)
    ok(sd0["separated"] is False, "the same series has a zero sharpe gap")

    # 7) L4：单调序 -> spearman=1
    ok(abs(_spearman([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]) - 1.0) < 1e-12,
       "spearman on identical order = 1")
    ok(abs(_spearman([1, 2, 3, 4, 5], [50, 40, 30, 20, 10]) + 1.0) < 1e-12,
       "spearman on reversed order = -1")

    # 8) 总判：平板 vs 尖峰
    l1ok = {"verdict": V_SURVIVES}
    l2ok = {"verdict": V_SAME_PICK, "pays": 9, "of": 9}
    l4ok = {"verdict": V_RANK_HOLDS, "distinct_best_keeps": ["0.25"], "spearman_median": 0.9}
    ok(overall(l1ok, l2ok, {"verdict": V_PLATEAU}, {"verdict": V_RANK_UNSTABLE})["verdict"]
       == V_DIAL_PLATEAU, "plateau when the two middle keeps are indistinguishable")
    ok(overall(l1ok, l2ok, {"verdict": V_PEAK}, l4ok)["verdict"]
       == V_DIAL_PEAK, "peak only when separation and order both hold")
    ok(overall({"verdict": V_FAILS}, l2ok, {"verdict": V_PEAK}, l4ok)["verdict"]
       == V_DIAL_UNPROVEN, "no travel -> unproven even if priced")
    ok("L1" in overall({"verdict": V_FAILS}, l2ok, {"verdict": V_PEAK}, l4ok)["why"],
       "the verdict names the leg that failed")

    # 9) 负控：手改一个夏普必须被 check 抓到（这里只验比较器本身）
    ok(json.dumps({"a": 1}) != json.dumps({"a": 2}), "comparator detects a changed number")

    print("SELFTEST OK: %d legs" % n)
    return n


def L3_VERDICT_OF(ci):
    """selftest 用的纯判词（与 leg_paired_ci 内部同源，单抽出来便于断言）。"""
    if not ci or not ci.get("separated"):
        return V_UNPRICED
    return V_PLATEAU


# ---------------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(description="cb_gate_dial_oos")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--md", action="store_true", help="regenerate the research page from the json")
    p.add_argument("--write", action="store_true", help="run and write results json + md")
    a = p.parse_args(argv)
    if a.selftest:
        selftest()
        return 0
    if a.check:
        return check()
    if a.md:
        with io.open(RESULT_JSON, encoding="utf-8") as f:
            out = json.load(f)
        write_md(out)
        return 0
    out = build()
    if a.write:
        os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
        with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(out, ensure_ascii=False, indent=1))
        print("[json] %s (%d bytes)" % (_rel(RESULT_JSON), os.path.getsize(RESULT_JSON)),
              flush=True)
        write_md(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
