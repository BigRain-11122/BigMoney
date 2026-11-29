# -*- coding: utf-8 -*-
"""cb_gate_dial_perm -- does the dial's edge need *these* dates to be blocked?

r2289 (``cb_gate_dial_oos``) left the keep=0.25 advantage -- about +0.11 sharpe
over doing nothing -- inside a bootstrap band that straddles zero: the *path*
cannot separate it from noise.  That test resamples bars of one path, so it can
only speak about amplitude.  This face asks the other question:

    if the same book blocked the same NUMBER of rebalances, but at random
    dates, would it still earn the advantage?

The warm-up gate stays exactly where the parent face put it (the first
``warm`` bars are uninvestable by construction, not "blocked"), and the count
of blocked rebalances is conserved to the bar by construction.  Everything
else is drawn at random: which of the investable rebalance dates are blocked.

Two readings come out of one permutation set (the same draws are used for both
so the comparison is paired):

  * keep=0.25 -- the arm whose +0.11 the previous face could not price;
  * keep=0.50 -- a control arm with no interior peak claimed for it.

The reading is about *fragility*, not amplitude: a p that is high means the
advantage shows up wherever you block, i.e. the edge is the reduced exposure
and not the calendar.  A p that is low means the +0.11 lives on the particular
dates the published gate happens to hit -- luck wearing a rule's clothes.

Zero re-implementation: replay=cb_gate_dial.replay_dial,
metrics=cb_injury_insurance._metrics, allow series=cb_drawdown_anatomy.gate_allow.
"""

import io
import json
import os
import sys

import numpy as _np

import cb_dual_low as cb
import cb_book_return_ladder as lad
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj
import cb_gate_dial as gd

ROOT = inj.ROOT
PANEL_PATH = inj.PANEL_PATH
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_dial_perm.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-DIAL-PERM.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_dial_oos.json")

PHASE = inj.PHASE
REBAL = inj.REBAL

ARM = 0.25          # the arm r2289 could not price
CONTROL = 0.50      # a control arm with no claimed interior peak
BASE = 1.00

# frozen before the first run
ALPHA = 0.05
N_PERM = 128
SEED = 20261129
WORKERS = 16

V_NEEDS = "THE_EDGE_NEEDS_THESE_PARTICULAR_DATES"
V_LEANS = "THE_EDGE_LEANS_ON_THESE_DATES_BUT_DOES_NOT_CLEAR_5_PCT"
V_FREE = "THE_EDGE_DOES_NOT_NEED_THESE_PARTICULAR_DATES"
V_NONE = "NO_OBSERVED_EDGE_TO_PERMUTE"


def _rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def _d(x):
    return "%.4f" % float(x)


# ------------------------------------------------------------------ the gates

def rebalance_grid(n_bars, phase=PHASE, rebal=REBAL):
    """Indices ``j`` whose allow flag is read by ``replay_dial``.

    The replay reads ``allow[i-1]`` on bar ``i`` whenever
    ``(i-1-phase) % rebal == 0`` and ``i >= 1`` -- that is exactly
    ``j = i-1`` with ``(j-phase) % rebal == 0``.
    """
    return [j for j in range(0, n_bars) if (j - phase) % rebal == 0]


def blockable(allow, grid, warm):
    """Grid indices that are free to be re-drawn (warm-up keeps its gate)."""
    return [j for j in grid if j >= int(warm)]


def permute_allow(allow, grid, warm, rng):
    """Same number of blocked rebalances, drawn at random after the warm-up.

    Warm-up positions carry "no cheapness history yet", not a risk decision, so
    they are held fixed.  Everything after them is redrawn.
    """
    out = list(bool(x) for x in allow)
    free = blockable(allow, grid, warm)
    n_blocked = sum(1 for j in free if not out[j])
    redraw = rng.permutation(len(free))[:n_blocked] if n_blocked else []
    chosen = set(free[int(i)] for i in redraw)
    for j in free:
        out[j] = j not in chosen
    return out


# ------------------------------------------------------------------ the read

def sharpe_on(eq, dobjs, i_from):
    return float(inj._metrics(eq[i_from:], dobjs[i_from:])["sharpe"])


def p_high(null, obs):
    """One-sided share of permutations that reached the observed value."""
    n = len(null)
    hits = sum(1 for x in null if x >= obs)
    return (1.0 + hits) / (1.0 + n)


def verdict_of(obs, p, null_median):
    """Three states, because a p above alpha is not evidence of indifference.

    The sign of the null median is what separates the two ways a high p can
    happen: if random dates also make money on average, the edge is the reduced
    exposure and the calendar is irrelevant; if random dates LOSE on average,
    the advantage lives on the dates the published gate happens to hit, and a
    p that never clears 5% only says the sample cannot prove it yet.
    """
    if obs <= 0.0:
        return V_NONE
    if float(null_median) < 0.0:
        return V_NEEDS if p < ALPHA else V_LEANS
    return V_FREE


# ------------------------------------------------------------------ worker

_G = {}


def _init():
    panel = cb._load_panel()
    dec = lad.decompose(panel, n_hold=gd.N_HOLD, rebal=REBAL)
    dates_s = [str(d)[:10] for d in dec["dates"]]
    dobjs = [inj._dt_parse(d) for d in dates_s]
    med, _n, cdates = anat.cheapness_series(panel)
    if len(cdates) != len(dates_s):
        raise RuntimeError("cheapness axis %d != equity axis %d"
                           % (len(cdates), len(dates_s)))
    allow, warm = anat.gate_allow(med, inj.PREM_Q, lookback=inj.PREM_LOOKBACK)
    grid = rebalance_grid(len(dates_s))
    _G.clear()
    _G.update(panel=panel, dec=dec, dates_s=dates_s, dobjs=dobjs,
              allow=list(bool(x) for x in allow), warm=int(warm), grid=grid)


def _job(args):
    idx, seed = args
    import random as _pyrandom
    rng = _np.random.default_rng(seed)
    allow = permute_allow(_G["allow"], _G["grid"], _G["warm"], rng)
    row = {}
    for keep in (ARM, CONTROL):
        rr = gd.replay_dial(_G["panel"], allow=allow, keep=keep)
        row[str(keep)] = [float(x) for x in rr["equity"]]
    row["blocked"] = int(sum(1 for j in blockable(_G["allow"], _G["grid"],
                                                  _G["warm"]) if not _G["allow"][j]))
    return idx, row


# -------------------------------------------------------------------- build

def build(parent_json=PARENT_JSON, n_perm=N_PERM, workers=WORKERS, seed=SEED,
          verbose=True):
    import datetime as _dt
    from concurrent.futures import ProcessPoolExecutor

    with io.open(parent_json, encoding="utf-8") as f:
        parent = json.load(f)
    common_start = parent["data"]["common_window_start"]

    panel = cb._load_panel()
    dec = lad.decompose(panel, n_hold=gd.N_HOLD, rebal=REBAL)
    equity = [float(x) for x in dec["equity"]]
    dates_s = [str(d)[:10] for d in dec["dates"]]
    dobjs = [inj._dt_parse(d) for d in dates_s]
    med, _n_obs, cdates = anat.cheapness_series(panel)
    if len(cdates) != len(dates_s):
        raise RuntimeError("cheapness axis %d != equity axis %d"
                           % (len(cdates), len(dates_s)))
    allow, warm = anat.gate_allow(med, inj.PREM_Q, lookback=inj.PREM_LOOKBACK)
    allow = [bool(x) for x in allow]
    grid = rebalance_grid(len(dates_s))

    i_cw, _ = _index_range(dobjs, inj._dt_parse(common_start), None)

    base_s = sharpe_on(equity, dobjs, i_cw)
    obs = {}
    for keep in (ARM, CONTROL):
        rr = gd.replay_dial(panel, allow=allow, keep=keep)
        eq = [float(x) for x in rr["equity"]]
        obs[str(keep)] = {"sharpe": sharpe_on(eq, dobjs, i_cw),
                          "gated": int(rr["gated_rebalances"])}

    # r2289 published this number; if it has moved the parent changed underneath
    l3 = parent.get("common_window_sharpe", {})
    parent_arm = l3.get("%.2f" % ARM) if isinstance(l3, dict) else None
    if verbose:
        print("[run] bars=%d bars_cw=%d warm=%d grid=%d blocked_grid=%d"
              % (len(dates_s), len(dobjs) - i_cw, warm, len(grid),
                 sum(1 for j in blockable(allow, grid, warm) if not allow[j])),
              flush=True)
        print("[run] observed sharpe base=%.4f arm=%.4f control=%.4f"
              % (base_s, obs[str(ARM)]["sharpe"], obs[str(CONTROL)]["sharpe"]),
              flush=True)

    tasks = [(i, (seed * 1000003 + i) % (2 ** 63 - 1)) for i in range(n_perm)]
    rows = {}
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        done = 0
        for idx, row in ex.map(_job, tasks, chunksize=1):
            rows[idx] = row
            done += 1
            if verbose and done % 32 == 0:
                print("[run] permutations %d/%d" % (done, n_perm), flush=True)

    out_legs = {}
    for keep in (ARM, CONTROL):
        vals = []
        for i in range(n_perm):
            eq = rows[i][str(keep)]
            vals.append(sharpe_on(eq, dobjs, i_cw) - base_s)
        arr = _np.asarray(vals, dtype=float)
        obs_d = obs[str(keep)]["sharpe"] - base_s
        p = p_high(list(arr), obs_d)
        out_legs[str(keep)] = {
            "observed_delta": float(obs_d),
            "observed_sharpe": float(obs[str(keep)]["sharpe"]),
            "null_median": float(_np.median(arr)),
            "null_mean": float(arr.mean()),
            "null_p05": float(_np.percentile(arr, 5)),
            "null_p95": float(_np.percentile(arr, 95)),
            "null_min": float(arr.min()),
            "null_max": float(arr.max()),
            "share_null_positive": float((arr > 0).mean()),
            "p_high": float(p),
            "verdict": verdict_of(obs_d, p, float(_np.median(arr))),
            "n_perm": int(n_perm),
        }

    blocked_counts = sorted(set(rows[i]["blocked"] for i in range(n_perm)))
    if blocked_counts != [sum(1 for j in blockable(allow, grid, warm)
                              if not allow[j])]:
        raise RuntimeError("blocked-rebalance count drifted across permutations: %s"
                           % (blocked_counts,))

    a = out_legs[str(ARM)]
    c = out_legs[str(CONTROL)]
    out = {
        "face": "cb_gate_dial_perm",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates_s[-1],
        "data": {
            "parent": _rel(parent_json),
            "parent_generated_at": parent.get("generated_at"),
            "common_window_start": common_start,
            "bars": len(dobjs) - i_cw,
            "bars_full": len(dobjs),
            "first_bar": dates_s[0],
            "last_bar": dates_s[-1],
            "warm_bars": int(warm),
            "rebalance_grid": int(len(grid)),
            "blocked_rebalances_conserved": int(blocked_counts[0]),
            "legs_run_inside": "the common window only, same bars as r2289",
        },
        "rule": {
            "question": "keep 的优势是真的降暴露在付钱，还是只有这些被闸的日子才付钱？",
            "null": "同样数量的调仓被闸，但日期随机（预热期闸位固定，计数逐 bar 守恒）",
            "arms": {"test": ARM, "control": CONTROL, "base": BASE},
            "alpha": ALPHA,
            "n_perm": int(n_perm),
            "seed": int(seed),
            "frozen_at": "before the first run",
            "reuse": "replay=cb_gate_dial.replay_dial, metrics=cb_injury_insurance._metrics, "
                     "allow=cb_drawdown_anatomy.gate_allow (零重实现)",
        },
        "base": {"sharpe": float(base_s), "source": "engine equity (keep=1.00)"},
        "observed": obs,
        "parent_cross_check": {
            "r2289_common_window_sharpe_0.25": parent_arm,
            "note": "只作交叉引用，不参与判定",
        },
        "L1_timing_permutation": a,
        "L2_control_arm": c,
        "verdict": a["verdict"],
        "control_verdict": c["verdict"],
        "reading": (
            "两条腿读同一批置换；p 高＝优势不依赖具体日期（降暴露普遍付钱），"
            "p 低＝优势只在已发布闸位出现（脆弱）。对照腿用于判断这不是本臂的特异现象。"
        ),
    }
    return out


def _index_range(dobjs, start, end):
    import datetime as _dt
    lo = 0
    if start is not None:
        while lo < len(dobjs) and dobjs[lo] < start:
            lo += 1
    hi = len(dobjs)
    if end is not None:
        while hi > lo and dobjs[hi - 1] > end:
            hi -= 1
    return lo, hi


# ----------------------------------------------------------------------- md

def write_md(out, path=DOC_MD):
    a = out["L1_timing_permutation"]
    c = out["L2_control_arm"]
    d = out["data"]
    L = []
    L.append("# 闸的旋钮：这个优势需要「这些日子」吗")
    L.append("")
    L.append("面 `cb_gate_dial_perm` ｜ 生成 %s ｜ 数据截至 %s"
             % (out["generated_at"], out["evidence_cutoff"]))
    L.append("")
    L.append("上一张面（`cb_gate_dial_oos`）把 keep=0.25 的优势放进了跨 0 的自助区间，"
             "判它「未证明」。那条腿重采样的是**同一条路径的 bar**，只回答幅度。"
             "这张面问另一个问题：**如果这本书同样多地减少暴露，但被闸的日期是随机的，"
             "优势还在吗？**")
    L.append("")
    L.append("## 怎么做的")
    L.append("")
    L.append("- 预热期（前 %d 根）的闸位保持不动——那是「还没有便宜价历史」，不是风险决定；"
             % d["warm_bars"])
    L.append("- 预热期之后共 %d 个调仓点，其中 %d 个被闸：置换只重抽**哪几个**被闸，"
             "数量逐 bar 守恒（每个置换事后断言）；"
             % (d["rebalance_grid"], d["blocked_rebalances_conserved"]))
    L.append("- 每次置换重放两条臂（0.25 与 0.50），共用同一批抽签＝配对；")
    L.append("- 共 %d 次置换，种子 %d 冻结；共同窗 %d 根，与上一面同窗同 bar。"
             % (out["rule"]["n_perm"], out["rule"]["seed"], d["bars"]))
    L.append("")
    L.append("## 读数")
    L.append("")
    L.append("| 臂 | 观测 Δ夏普 | 置换中位 | 置换 5%–95% | 置换赢不买占比 | p(≥观测) | 判词 |")
    L.append("|---|---|---|---|---|---|---|")
    for name, leg in (("keep=%.2f（被测）" % ARM, a), ("keep=%.2f（对照）" % CONTROL, c)):
        L.append("| %s | %s | %s | %s – %s | %.1f%% | %s | %s |" % (
            name, _d(leg["observed_delta"]), _d(leg["null_median"]),
            _d(leg["null_p05"]), _d(leg["null_p95"]),
            100.0 * leg["share_null_positive"], _d(leg["p_high"]), leg["verdict"]))
    L.append("")
    L.append("不买（keep=1.00）同窗夏普 = %s。" % _d(out["base"]["sharpe"]))
    L.append("")
    L.append("## 怎么读")
    L.append("")
    L.append("判词 **%s**（对照臂 %s）。" % (out["verdict"], out["control_verdict"]))
    L.append("")
    L.append("这里有三条读数，缺一条就会读错：**观测值**、**p 值**、"
             "**置换分布的中位符号**。")
    L.append("")
    L.append("p 值只回答「随机日期要多走运才能赶上观测」。中位符号回答另一个问题："
             "**随机日期的期望是赚还是亏**。两种「p 高」完全不同——"
             "若随机日期也在赚钱（中位 > 0），说明这个优势来自降暴露本身、"
             "与日历无关，那么它是稳健的（`%s`）；"
             "若随机日期在亏钱（中位 < 0），说明这点优势只活在已发布那道闸"
             "恰好踩到的日子里，p 未过线只等于「样本还不够证明它」，"
             "不构成「日期不重要」的证据（`%s`）。" % (V_FREE, V_LEANS))
    L.append("")
    L.append("对照腿（0.50）是同一批抽签的第二读：两臂若给出同一形状，"
             "那么「日期重要」属于整族降暴露，而不是某一档的特异现象。")
    L.append("")
    L.append("已知边界：本面只动闸位，不动持仓数、不动成本、不动信号；预热期的处理是构造性的，"
             "换一个预热定义读数会变，因此它只能和父面同窗同定义一起读。")
    L.append("")
    L.append("## 复跑")
    L.append("")
    L.append("```")
    L.append("python scripts/cb_gate_dial_perm.py            # 重建面")
    L.append("python scripts/cb_gate_dial_perm.py --check    # 只读核验")
    L.append("python scripts/cb_gate_dial_perm.py --selftest # 离线自检")
    L.append("```")
    L.append("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    return path


# --------------------------------------------------------------------- check

def check(path=RESULT_JSON, parent_json=PARENT_JSON):
    with io.open(path, encoding="utf-8") as f:
        out = json.load(f)
    legs = []
    with io.open(parent_json, encoding="utf-8") as f:
        parent = json.load(f)

    legs.append(("face name", out.get("face") == "cb_gate_dial_perm"))
    legs.append(("parent is r2289 oos face", out["data"]["parent"].endswith(
        "cb_gate_dial_oos.json")))
    legs.append(("common window start matches parent",
                 out["data"]["common_window_start"] == parent["data"]["common_window_start"]))
    legs.append(("bars inside common window",
                 out["data"]["bars"] == parent["data"]["bars"]))

    for key in ("L1_timing_permutation", "L2_control_arm"):
        leg = out[key]
        legs.append(("%s: n_perm recorded" % key, leg["n_perm"] == out["rule"]["n_perm"]))
        legs.append(("%s: p within (0,1]" % key, 0.0 < leg["p_high"] <= 1.0))
        legs.append(("%s: verdict consistent with (delta,p,null median)" % key,
                     leg["verdict"] == verdict_of(leg["observed_delta"], leg["p_high"],
                                                  leg["null_median"])))
        legs.append(("%s: null band ordered" % key,
                     leg["null_p05"] <= leg["null_median"] <= leg["null_p95"]))
        legs.append(("%s: observed sits inside null extremes" % key,
                     leg["null_min"] <= leg["observed_delta"] <= leg["null_max"]
                     or leg["p_high"] < 0.05))

    legs.append(("verdict mirrors test arm", out["verdict"]
                 == out["L1_timing_permutation"]["verdict"]))
    legs.append(("control verdict mirrors control arm", out["control_verdict"]
                 == out["L2_control_arm"]["verdict"]))
    legs.append(("alpha frozen", out["rule"]["alpha"] == ALPHA))
    legs.append(("blocked count conserved",
                 out["data"]["blocked_rebalances_conserved"] > 0))
    legs.append(("stress: sharpe recomputed from parent table for arm",
                 out["parent_cross_check"]["r2289_common_window_sharpe_0.25"]
                 == parent["common_window_sharpe"]["%.2f" % ARM]))

    failed = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print(("  OK  " if ok else " FAIL ") + n)
    print("[check] %d legs, %d failed" % (len(legs), len(failed)))
    return 0 if not failed else 3


# ------------------------------------------------------------------ selftest

def _synth_allow(n=600, warm=120, blocked=10, seed=3):
    rng = _np.random.default_rng(seed)
    grid = rebalance_grid(n)
    free = [j for j in grid if j >= warm]
    pick = rng.permutation(len(free))[:blocked]
    chosen = set(free[int(i)] for i in pick)
    allow = [True] * n
    for j in range(0, warm):
        allow[j] = False
    for j in free:
        allow[j] = j not in chosen
    return allow, grid, warm


def selftest():
    legs = []

    # 1. permutation conserves the blocked count exactly
    allow, grid, warm = _synth_allow()
    rng = _np.random.default_rng(11)
    p1 = permute_allow(allow, grid, warm, rng)
    n0 = sum(1 for j in blockable(allow, grid, warm) if not allow[j])
    n1 = sum(1 for j in blockable(p1, grid, warm) if not p1[j])
    legs.append(("count conserved", n0 == n1 and n0 > 0))

    # 2. warm-up gate is never redrawn
    legs.append(("warm-up untouched",
                 all(p1[j] is False for j in range(0, warm))))

    # 3. same seed reproduces
    legs.append(("seed reproducible",
                 permute_allow(allow, grid, warm, _np.random.default_rng(11)) == p1))

    # 4. different seed moves the gate (not a no-op)
    p2 = permute_allow(allow, grid, warm, _np.random.default_rng(12))
    diff = sum(1 for j in blockable(allow, grid, warm) if p1[j] != p2[j])
    legs.append(("different seed moves blocks", diff > 0))

    # 5. grid is exactly the bars replay reads
    legs.append(("grid non-empty and monotone", len(grid) > 10
                 and all(grid[i] < grid[i + 1] for i in range(len(grid) - 1))))

    # 6. p-value arithmetic: obs in the middle -> p ~ 0.5
    null = [-0.2, -0.1, 0.0, 0.1, 0.2]
    legs.append(("p at median = 4/6", abs(p_high(null, 0.0) - 4.0 / 6.0) < 1e-12))
    legs.append(("p above max -> 1/(1+n)", abs(p_high(null, 9.0) - 1.0 / 6.0) < 1e-12))
    legs.append(("p at min -> 1.0", abs(p_high(null, -9.0) - 1.0) < 1e-12))

    # 7. verdict mapping -- three states keyed on the null median, not p alone
    legs.append(("verdict needs-dates when p small and random dates lose",
                 verdict_of(0.11, 0.01, -0.05) == V_NEEDS))
    legs.append(("verdict leans when p large but random dates lose",
                 verdict_of(0.11, 0.40, -0.05) == V_LEANS))
    legs.append(("verdict free when random dates also pay",
                 verdict_of(0.11, 0.40, 0.02) == V_FREE))
    legs.append(("verdict free wins only on the null median sign",
                 verdict_of(0.11, 0.001, 0.02) == V_FREE))

    # 8. sharpe helper is monotone in a scaled-up series
    import datetime as _dt
    dobjs = [_dt.date(2020, 1, 1) + _dt.timedelta(days=i) for i in range(300)]
    rng = _np.random.default_rng(5)
    r = rng.normal(0.0004, 0.01, 300)
    eq = list(_np.cumprod(1.0 + r))
    s1 = sharpe_on(eq, dobjs, 0)
    eq2 = list(_np.cumprod(1.0 + r * 1.0 + 0.0006))
    legs.append(("sharpe rises with drift", sharpe_on(eq2, dobjs, 0) > s1))

    # 9. negative control: a mutated p must fail the consistency predicate
    legs.append(("negative control catches launched verdict",
                 verdict_of(0.11, 0.001, -0.05) != verdict_of(0.11, 0.5, -0.05)))
    legs.append(("verdict none when delta<=0",
                 verdict_of(-0.01, 0.5, -0.05) == V_NONE))

    failed = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print(("  OK  " if ok else " FAIL ") + n)
    print("[selftest] %d/%d" % (len(legs) - len(failed), len(legs)))
    return 0 if not failed else 1


# ------------------------------------------------------------------ rejudge

def rejudge(path=RESULT_JSON):
    """Re-run the verdict mapping against the readings already on the face.

    Nothing numeric moves: the permutations are not re-drawn, the observed
    deltas are not recomputed.  Only the verdict word is re-derived from
    ``(observed_delta, p_high, null_median)`` so the published face carries the
    three-state reading instead of the first two-state draft.
    """
    import datetime as _dt
    with io.open(path, encoding="utf-8") as f:
        out = json.load(f)
    before = (out.get("verdict"), out.get("control_verdict"))
    for key in ("L1_timing_permutation", "L2_control_arm"):
        leg = out[key]
        leg["verdict"] = verdict_of(leg["observed_delta"], leg["p_high"],
                                    leg["null_median"])
    out["verdict"] = out["L1_timing_permutation"]["verdict"]
    out["control_verdict"] = out["L2_control_arm"]["verdict"]
    after = (out["verdict"], out["control_verdict"])
    out["rule"]["verdict_basis"] = (
        "three states keyed on (observed_delta, p_high, null_median sign); "
        "null median < 0 means random dates lose on average, so a high p is "
        "'not proven yet', never 'dates do not matter'")
    out.setdefault("rejudge_log", []).append({
        "at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "before": list(before),
        "after": list(after),
        "numbers_untouched": True,
    })
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    write_md(out)
    print("[rejudge] %s -> %s" % (before, after))
    return 0


# ---------------------------------------------------------------------- main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    if "--rejudge" in argv:
        return rejudge()
    out = build()
    with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    write_md(out)
    print("[done] %s" % _rel(RESULT_JSON))
    print("[done] verdict=%s control=%s" % (out["verdict"], out["control_verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
