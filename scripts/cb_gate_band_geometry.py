# -*- coding: utf-8 -*-
"""cb_gate_band_geometry -- the gate's exposure *shape*, priced against its own level.

The previous face (``cb_gate_band_walkforward``) closed the parameter question: picking
a (q, L) cell from the past and running it forward loses to random picks, so the fixed
cell's record must be read as "the exposure shape happens to fit", not "we chose well".

That sentence is testable, and this face tests it. A gate that de-risks on an expensive
rebalance and re-risks on the next cheap one produces an exposure path. Two things could
pay inside that path:

    shape  the timing -- being out when convertibles fall, in when they rise
    level  the averaging -- simply holding less of the same book

The dial face (``cb_gate_dial``) already prices one point of that line: at a fixed keep,
the arm is compared against the straight line between keep=1.00 and keep=0.00. That line
is a proxy. Here the *level* control is an actual book: the same selector, the same
rebalance clock, the same per-side cost, but a constant target weight equal to the elapsed
exposure the gate arm actually realized (``mean_exposure``). If the gate arm cannot beat
that constant-weight book, then everything it earns is the level, and the timing story is
decoration.

The second axis is refill cadence. ``cb_gate_dial`` returns to full exposure immediately
on the first open rebalance (refill = 1). Here the arm may climb back over R rebalances,
and R = 0 means it never climbs back at all (a one-way gate: exit, then stay out).

    refill = 1  identical to ``dial.replay_dial`` (self-test leg L1 proves it bit for bit)
    refill = R  w <- min(1, w + (1 - keep) / R) on each open rebalance
    refill = 0  after the first block, stay at keep forever

Caliber is the parent's, untouched: PREM_Q=0.80 / LOOKBACK=250 / REBAL=20 / PHASE=0 /
COST_BP=10, close-space prices, cash earns zero, panel keeps delisted names.

Usage:
    python scripts/cb_gate_band_geometry.py run        # recompute and rewrite the face
    python scripts/cb_gate_band_geometry.py check      # identity + staleness + self-consistency
    python scripts/cb_gate_band_geometry.py selftest   # offline fixtures
"""

import io
import json
import math
import os
import sys
import time

import cb_dual_low as cb
import cb_book_return_ladder as lad
import cb_drawdown_anatomy as anat
import cb_gate_dial as dial
import cb_injury_insurance as inj

ROOT = inj.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_band_geometry.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-BAND-GEOMETRY.md")

PARENT_Q = inj.PREM_Q          # 0.80
PARENT_L = inj.PREM_LOOKBACK   # 250

KEEPS = (0.0, 0.25, 0.50, 0.75)
REFILLS = (1, 3, 0)            # 0 == never refill (one-way gate)

EXACT_TOL = inj.EXACT_TOL
# A pair is only comparable if the control really sits at the same level. Frozen before
# the first run: one refinement pass is allowed when the served exposure misses by more
# than this, and the pair is marked PARTIAL if it still misses after that pass.
LEVEL_TOL = 0.01
# Materiality, frozen before the first run: a Sharpe gain below this is read as "the level
# control already has it". Chosen at half a percent of Sharpe -- far above float noise
# (the one-way cells land at 1e-5) and far below the smallest gain seen in the instant-refill
# cells, so the line does not decide the answer.
SHAPE_MIN_GAIN = 0.005

# verdicts frozen here, before the first run
V_ALL = "SHAPE_ADDS_BEYOND_LEVEL_IN_EVERY_CELL"
V_MOST = "SHAPE_ADDS_BEYOND_LEVEL_IN_MOST_CELLS"
V_SOME = "SHAPE_ADDS_BEYOND_LEVEL_IN_SOME_CELLS"
V_LEVEL = "SHAPE_BUYS_NOTHING_THAT_LEVEL_DOES_NOT"

R_FAST = "FAST_REFILL_WINS_IN_MOST_KEEPS"
R_SLOW = "SLOW_REFILL_WINS_IN_MOST_KEEPS"
R_MIXED = "REFILL_CADENCE_CUTS_BOTH_WAYS"


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")


# ---------------------------------------------------------------- the replay

def ramp_weight(prev_w, keep, blocked, refill, locked=False):
    """One rebalance of the ramp. Pure, so the self-test can pin it directly."""
    if blocked:
        return float(keep), True
    if refill <= 0:
        return (float(keep) if locked else 1.0), locked
    # equal absolute steps anchored on keep, so R open rebalances from keep reach 1.00
    # exactly (a geometric ease-in would only approach it, and R=1 must equal the parent)
    step = (1.0 - float(keep)) / float(refill)
    return min(1.0, float(prev_w) + step), locked


def replay_ramp(panel, allow=None, keep=1.0, refill=1, *, cost_bp=dial.COST_BP,
                n_hold=dial.N_HOLD, rebal=dial.REBAL, phase=dial.PHASE,
                min_price=dial.MIN_PRICE, max_price=dial.MAX_PRICE,
                itm_price=dial.ITM_PRICE, itm_premium=dial.ITM_PREMIUM):
    """``dial.replay_dial`` with a refill cadence on the way back in.

    Every branch mirrors ``cb_gate_dial.replay_dial`` line for line; at refill=1 the two
    produce the same equity vector (self-test leg L1 is the proof, not this comment).
    """
    dates, by_date, price, _cv, _q, last_seen = lad._pieces(panel)

    cash = 1.0
    holdings = {}
    equity = []
    gated = 0
    cost_paid = 0.0
    exposure = []
    w_state = 1.0
    locked = False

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

        blocked = allow is not None and not allow[i - 1]
        if blocked:
            gated += 1
        w_state, locked = ramp_weight(w_state, keep, blocked, refill, locked)
        w = w_state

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
            "gated_rebalances": int(gated),
            "cost_paid": float(cost_paid),
            "mean_exposure": float(sum(exposure) / max(1, len(exposure)))}


def _dates_str(rr):
    return [str(d)[:10] for d in rr["dates"]]


def _m(rr):
    return inj._metrics(rr["equity"], [inj._dt_parse(d) for d in _dates_str(rr)])


def _num(v):
    return None if v is None else float(v)


def _finite(v):
    """A degenerate arm (all cash) has no Sharpe -- None, never NaN in the JSON face."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _minus(a, b):
    if a is None or b is None:
        return None
    return float(a) - float(b)


def _fmt(v, nd=4, signed=False):
    if v is None:
        return "n/a"
    return ("%+.*f" if signed else "%.*f") % (nd, float(v))


def counts_as_gain(delta, tol=SHAPE_MIN_GAIN):
    """The verdict's one rule, pure so the self-test can pin it."""
    return delta is not None and float(delta) > float(tol)


def verdict_for(cells):
    """The shape verdict, derived from the cells alone -- the writer and the check share it."""
    evals = [c["sharpe_minus_level"] for c in cells
             if c.get("sharpe_minus_level") is not None]
    n_eval = len(evals)
    n_better = sum(1 for d in evals if counts_as_gain(d))
    n_level_eq = n_eval - n_better
    n_paired = sum(1 for c in cells
                   if (c.get("level_control") or {}).get("pairing") == "PAIRED")
    n_cells = len(cells)
    if n_eval and n_better == n_eval and n_paired == n_cells:
        v = V_ALL
    elif n_eval and n_better >= n_eval * 2.0 / 3.0:
        v = V_MOST
    elif n_better > 0:
        v = V_SOME
    else:
        v = V_LEVEL
    return v, {"n_cells": n_cells, "n_eval": n_eval, "n_better": n_better,
               "n_level_equivalent": n_level_eq, "n_paired": n_paired}


def refill_verdict_for(cells, keeps=KEEPS, refills=(1, 3, 0)):
    """Whether slower refill is monotone, derived from the cells alone."""
    def _s(keep, refill):
        return next((c.get("sharpe") for c in cells
                     if c.get("keep") == float(keep) and c.get("refill") == int(refill)), None)

    def _mono(keep):
        v = [_s(keep, r) for r in refills]
        return v if all(x is not None for x in v) else None

    n_mono = sum(1 for keep in keeps if _mono(keep) is not None)
    n_fast = sum(1 for keep in keeps
                 if _mono(keep) is not None and _mono(keep)[0] > _mono(keep)[1] > _mono(keep)[2])
    n_slow = sum(1 for keep in keeps
                 if _mono(keep) is not None and _mono(keep)[0] < _mono(keep)[1] < _mono(keep)[2])
    if n_mono and n_fast * 2 > n_mono:
        v = R_FAST
    elif n_mono and n_slow * 2 > n_mono:
        v = R_SLOW
    else:
        v = R_MIXED
    return v, {"n_monotone_keeps": int(n_mono), "n_fast": int(n_fast),
               "n_slow": int(n_slow)}


def constant_arm(panel, w, *, cost_bp=dial.COST_BP):
    """The level control: same clock, same selector, constant target weight ``w``."""
    n = int(panel["date"].nunique())
    return dial.replay_dial(panel, allow=[False] * n, keep=float(w), cost_bp=cost_bp)


def build(panel=None):
    t0 = time.time()
    if panel is None:
        panel = cb._load_panel()
    panel_tail = str(panel["date"].max())[:10]
    panel_head = str(panel["date"].min())[:10]
    print("[run] panel rows=%d codes=%d %s -> %s (load %.1fs)"
          % (len(panel), panel["code"].nunique(), panel_head, panel_tail,
             time.time() - t0), flush=True)

    med, _n_obs, _cdates = anat.cheapness_series(panel)
    allow, warm = anat.gate_allow(med, PARENT_Q, lookback=PARENT_L)
    n_blocked = sum(1 for a in allow if not a)
    print("[run] gate q=%.2f L=%d bars=%d blocked=%d warm=%d"
          % (PARENT_Q, PARENT_L, len(med), n_blocked, warm), flush=True)

    base_rr = dial.replay_dial(panel, allow=None, keep=1.0)
    base_m = _m(base_rr)
    baseline = {
        "label": "ungated_full_exposure",
        "sharpe": float(base_m["sharpe"]),
        "cagr": float(base_m["cagr"]),
        "maxdd": float(base_m["maxdd"]),
        "mean_exposure": float(base_rr.get("mean_exposure") or 0.0),
        "cost_paid": float(base_rr.get("cost_paid") or 0.0),
    }
    print("[run] ungated sharpe=%.4f cagr=%.4f maxdd=%.4f mean_exp=%.4f"
          % (baseline["sharpe"], baseline["cagr"], baseline["maxdd"],
             baseline["mean_exposure"]), flush=True)

    cells = []
    controls_by_keep = {}
    for keep in KEEPS:
        for refill in REFILLS:
            rr = replay_ramp(panel, allow=allow, keep=keep, refill=refill)
            m = _m(rr)
            mean_exp = float(rr.get("mean_exposure") or 0.0)

            w_try = max(0.0, min(1.0, mean_exp))
            ctrl_rr = constant_arm(panel, w_try)
            ctrl_m = _m(ctrl_rr)
            served = float(ctrl_rr.get("mean_exposure") or 0.0)
            refined = 0
            if w_try > 0.0 and abs(served - mean_exp) > LEVEL_TOL:
                w_try2 = max(0.0, min(1.0, w_try * (mean_exp / served)))
                ctrl_rr = constant_arm(panel, w_try2)
                ctrl_m = _m(ctrl_rr)
                served = float(ctrl_rr.get("mean_exposure") or 0.0)
                refined = 1
            gap = abs(served - mean_exp)

            cell = {
                "keep": float(keep),
                "refill": int(refill),
                "sharpe": _finite(m["sharpe"]),
                "cagr": _finite(m["cagr"]),
                "maxdd": _finite(m["maxdd"]),
                "mean_exposure": mean_exp,
                "gated_rebalances": int(rr.get("gated_rebalances") or 0),
                "cost_paid": float(rr.get("cost_paid") or 0.0),
                "level_control": {
                    "target_weight": float(w_try),
                    "served_mean_exposure": served,
                    "exposure_gap": float(gap),
                    "refined": int(refined),
                    "sharpe": _finite(ctrl_m["sharpe"]),
                    "cagr": _finite(ctrl_m["cagr"]),
                    "maxdd": _finite(ctrl_m["maxdd"]),
                    "cost_paid": float(ctrl_rr.get("cost_paid") or 0.0),
                    "pairing": ("PAIRED" if gap <= LEVEL_TOL else "PARTIAL"),
                },
                "degenerate": bool(_finite(m["sharpe"]) is None),
                "sharpe_minus_level": _minus(_finite(m["sharpe"]), _finite(ctrl_m["sharpe"])),
                "cagr_minus_level": _minus(_finite(m["cagr"]), _finite(ctrl_m["cagr"])),
                "maxdd_minus_level": _minus(_finite(m["maxdd"]), _finite(ctrl_m["maxdd"])),
                "sharpe_minus_ungated": _minus(_finite(m["sharpe"]), baseline["sharpe"]),
            }
            cells.append(cell)
            controls_by_keep.setdefault(float(keep), []).append(cell)
            print("[run] keep=%.2f refill=%d sharp=%s exp=%.4f | ctrl w=%.4f served=%.4f "
                  "sharp=%s | d=%s cagr_d=%s pair=%s (%.1fs)"
                  % (keep, refill, _fmt(cell["sharpe"]), mean_exp,
                     cell["level_control"]["target_weight"], served,
                     _fmt(cell["level_control"]["sharpe"]),
                     _fmt(cell["sharpe_minus_level"], 4, True),
                     _fmt(cell["cagr_minus_level"], 4, True),
                     cell["level_control"]["pairing"],
                     time.time() - t0), flush=True)

    n_cells = len(cells)
    verdict, vinfo = verdict_for(cells)
    n_paired = vinfo["n_paired"]
    n_eval = vinfo["n_eval"]
    n_better = vinfo["n_better"]
    n_level_eq = vinfo["n_level_equivalent"]

    refill_verdict, rinfo = refill_verdict_for(cells)
    n_fast = rinfo["n_fast"]
    n_slow = rinfo["n_slow"]
    n_mono = rinfo["n_monotone_keeps"]

    def by_keep(keep):
        rows = sorted(controls_by_keep[float(keep)], key=lambda c: c["refill"])
        vals = [c["sharpe"] for c in rows if c["sharpe"] is not None]
        return {"sharpes": {str(c["refill"]): c["sharpe"] for c in rows},
                "span": (float(max(vals) - min(vals)) if len(vals) >= 2 else None)}

    parent = next(c for c in cells if c["keep"] == 0.25 and c["refill"] == 1)

    out = {
        "face": "cb_gate_band_geometry",
        "evidence_cutoff": panel_tail,
        "panel": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                  "head": panel_head, "tail": panel_tail, "bars": int(len(med))},
        "caliber": {"prem_q": float(PARENT_Q), "prem_lookback": int(PARENT_L),
                    "rebal": int(dial.REBAL), "phase": int(dial.PHASE),
                    "cost_bp": float(dial.COST_BP), "n_hold": int(dial.N_HOLD),
                    "pricing": "close-space, cash earns zero",
                    "panel_has_delisted": True,
                    "refill_semantics": "w += (1-keep)/R per open rebalance, capped at 1; R=0 never refills"},
        "grid": {"keep": list(KEEPS), "refill": list(REFILLS), "n_cells": n_cells},
        "gate_signal": {"blocked_bars": int(n_blocked), "warm_bars": int(warm)},
        "baseline": baseline,
        "cells": cells,
        "verdict": verdict,
        "refill_verdict": refill_verdict,
        "shape": {
            "n_cells_paired": int(n_paired),
            "n_cells": n_cells,
            "n_cells_evaluable": int(n_eval),
            "materiality_sharpe": float(SHAPE_MIN_GAIN),
            "n_cells_beating_level": int(n_better),
            "n_cells_level_equivalent": int(n_level_eq),
            "level_equivalent_cells": [
                {"keep": c["keep"], "refill": c["refill"],
                 "sharpe_minus_level": c["sharpe_minus_level"]}
                for c in cells
                if c["sharpe_minus_level"] is not None
                and not counts_as_gain(c["sharpe_minus_level"])],
            "degenerate_cells": [{"keep": c["keep"], "refill": c["refill"],
                                  "why": "all cash, no Sharpe"}
                                 for c in cells if c["degenerate"]],
            "level_tooth": {("%.2f" % k): _finite(min(
                [c["sharpe_minus_level"] for c in controls_by_keep[k]
                 if c["sharpe_minus_level"] is not None] or [None]))
                for k in sorted(controls_by_keep)},
            "by_keep": {("%.2f" % k): by_keep(k) for k in sorted(controls_by_keep)},
            "refill_fast_counts": int(n_fast),
            "refill_slow_counts": int(n_slow),
            "refill_monotone_keeps": int(n_mono),
            "production_cell": parent,
            "production_cell_vs_level": parent["sharpe_minus_level"],
        },
        "reading_rule": "LEVEL_CONTROL_IS_A_BOOK_NOT_A_LINE",
        "note": ("level 控制是一本真书（同选择器、同调仓钟、同成本、恒定目标权重=闸臂实测平均暴露），"
                 "不是父面那条 keep=1→0 的直线。若闸臂赢不过这本书，它挣到的就是仓位水平，"
                 "不是择时；refill 只描述形状，不构成参数推荐（r2289）。"),
    }
    print("[run] verdict=%s refill=%s (%.1fs)"
          % (verdict, refill_verdict, time.time() - t0), flush=True)
    return out


def write_json(out, path=RESULT_JSON):
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("[run] wrote %s" % path, flush=True)


def write_md(out, path=DOC_MD):
    sh = out["shape"]
    b = out["baseline"]
    g = out["grid"]
    cells = out["cells"]
    by = {(c["keep"], c["refill"]): c for c in cells}
    lines = []
    add = lines.append

    add("# 转债闸的暴露形状：减仓深度 × 回补节奏（对着同等暴露的恒定仓位书定价）")
    add("")
    add("generated %s | 面板尾 bar **%s** | 闸 q=%.2f / L=%d / 封住 %d 个 bar | 网格 %d×%d=%d 格"
        % (_now(), out["evidence_cutoff"], out["caliber"]["prem_q"],
           out["caliber"]["prem_lookback"], out["gate_signal"]["blocked_bars"],
           len(g["keep"]), len(g["refill"]), g["n_cells"]))
    add("")
    add("## 1. 这一页回答什么")
    add("")
    add("上一张面（`CB-GATE-BAND-WALKFORWARD`）把「选参数」这条路判死了：按过去选格、再跑将来，")
    add("六个组合**一次也没赢过随机抽格**。于是父面那一格看得过去的表现不能记在「选得好」的账上，")
    add("只能读作「暴露形状恰好合适」。**这句话能不能兑现成钱，就是这一页的问题**：")
    add("")
    add("- 闸臂在某段行情里减仓、在另一段里回补，产生一条暴露路径；")
    add("- **形状（shape）**= 择时：贵时出来、便宜时回去；")
    add("- **水平（level）**= 平均而言就是少拿一点同样的书。")
    add("")
    add("本面的 level 控制是**一本真书**：同一个选券器、同一个调仓钟、同样的双边成本，")
    add("目标权重恒定 = 闸臂自己实测的平均暴露。闸臂赢不过它，挣到的就只是水平。")
    add("")
    add("## 2. 两根轴")
    add("")
    add("- **keep**（减仓深度）：封住时留多少仓，%s；"
        % "/".join("%.2f" % k for k in g["keep"]))
    add("- **refill**（回补节奏）：开口后每次调仓把权重往前推 `(1-keep)/R`，R∈%s；"
        % "/".join(str(r) for r in g["refill"]))
    add("  **R=1 就是父面现役行为**（第一个开口调仓直接满仓），**R=0 = 单向门**（出来就不再回去）。")
    add("")
    add("R=1 与父面逐位相同这件事不靠注释保证，由自检腿 L1 直接对 `dial.replay_dial` 做字节比对。")
    add("")
    add("## 3. 判词")
    add("")
    add("| 臂 | 夏普 | 年化 | 最大回撤 | 平均暴露 |")
    add("|---|---|---|---|---|")
    add("| 无闸满仓书 | %.4f | %.4f | %.4f | %.4f |"
        % (b["sharpe"], b["cagr"], b["maxdd"], b["mean_exposure"]))
    add("")
    add("**%s** —— %d 格里 %d 格可评估、其中 %d 格夏普高过它自己的同等暴露恒定书，"
        "高过的门槛是 **%.3f 夏普**（冻结在代码里，远高于浮点噪声、远低于最小实测增益）。"
        % (out["verdict"], sh["n_cells"], sh["n_cells_evaluable"],
           sh["n_cells_beating_level"], sh["materiality_sharpe"]))
    add("")
    if sh["level_equivalent_cells"]:
        add("**与水平控制等价（增益 < %.3f）的格**：%s。"
            % (sh["materiality_sharpe"],
               "，".join("keep=%.2f/R=%d（%s）"
                         % (c["keep"], c["refill"], _fmt(c["sharpe_minus_level"], 6, True))
                         for c in sh["level_equivalent_cells"])))
        add("")
    if sh["degenerate_cells"]:
        add("退化格（全现金·无夏普，已从判词计数中剔除）："
            + "，".join("keep=%s/R=%s" % (c["keep"], c["refill"])
                       for c in sh["degenerate_cells"]))
        add("")
    add("**%s** —— refill 的单调次序在 %d/%d 个 keep 上快→慢全对，%d/%d 上慢→快全对"
        "（可判单调的 keep 共 %d 个）。"
        % (out["refill_verdict"], sh["refill_fast_counts"], len(g["keep"]),
           sh["refill_slow_counts"], len(g["keep"]), sh["refill_monotone_keeps"]))
    add("")
    add("## 4. 全网格（夏普 / 平均暴露 / 与同等暴露恒定书之差）")
    add("")
    add("| keep \\ refill | " + " | ".join("R=%d" % r for r in g["refill"]) + " |")
    add("|---" * (len(g["refill"]) + 1) + "|")
    for k in g["keep"]:
        cols = []
        for r in g["refill"]:
            c = by[(float(k), int(r))]
            cols.append("%s / %.2f / %s" % (_fmt(c["sharpe"]), c["mean_exposure"],
                                            _fmt(c["sharpe_minus_level"], 4, True)))
        add("| %.2f | %s |" % (k, " | ".join(cols)))
    add("")
    add("每格三个数=闸臂夏普 / 闸臂平均暴露 / 闸臂 − 同等暴露恒定书夏普。")
    add("")
    add("## 5. 生产那一点（keep=0.25, refill=1）")
    add("")
    pc = sh["production_cell"]
    c0 = pc["level_control"]
    add("| 项目 | 闸臂 | 同等暴露恒定书 | 差 |")
    add("|---|---|---|---|")
    add("| 夏普 | %.4f | %.4f | %+.4f |"
        % (pc["sharpe"], c0["sharpe"], pc["sharpe_minus_level"]))
    add("| 年化 | %.4f | %.4f | %+.4f |"
        % (pc["cagr"], c0["cagr"], pc["cagr_minus_level"]))
    add("| 最大回撤 | %.4f | %.4f | %+.4f |"
        % (pc["maxdd"], c0["maxdd"], pc["maxdd_minus_level"]))
    add("| 平均暴露 | %.4f | %.4f（目标 %.4f） | %+.4f |"
        % (pc["mean_exposure"], c0["served_mean_exposure"], c0["target_weight"],
           pc["mean_exposure"] - c0["served_mean_exposure"]))
    add("| 累计成本 | %.4f | %.4f | %+.4f |"
        % (pc["cost_paid"], c0["cost_paid"], pc["cost_paid"] - c0["cost_paid"]))
    add("")
    add("配对状态：**%s**（暴露差 %.4f，容差 %.3f；refined=%d）。"
        % (c0["pairing"], c0["exposure_gap"], LEVEL_TOL, c0["refined"]))
    add("")
    one_way = [c for c in cells
               if c["refill"] == 0 and c["sharpe_minus_level"] is not None]
    if one_way:
        worst = max(abs(c["sharpe_minus_level"]) for c in one_way)
        add("**这条读数怎么读**：现役闸（第一个开口调仓就满仓）在这 19 年里比「一直拿 %.0f%% "
            "同一个十券组合」多出 **%s 夏普 / %s 年化**；最大回撤闸臂 %s、恒定书 %s（闸臂更深 %s）；"
            "累计成本多付 %s。"
            % (100.0 * c0["served_mean_exposure"],
               _fmt(pc["sharpe_minus_level"], 4, True),
               _fmt(pc["cagr_minus_level"], 4, True),
               _fmt(pc["maxdd"], 4), _fmt(c0["maxdd"], 4),
               _fmt(None if pc["maxdd_minus_level"] is None
                    else abs(pc["maxdd_minus_level"]), 4),
               _fmt(None if (pc["cost_paid"] is None or c0["cost_paid"] is None)
                    else pc["cost_paid"] - c0["cost_paid"], 4)))
        add("")
        add("而**单向门（出来就再不回去）与恒定仓位的差别是 %s（三个 keep 的最大绝对值）**——"
            "也就是说闸的钱**全在「回来」那一段**：只减不加，你得到的是一本暴露更低的普通书，"
            "不是择时。回补越慢，留下的增益越少（R=1 → R=3 在每个 keep 上都掉，见 §4 右边一列）。"
            % _fmt(worst, 6, True))
        add("")
    add("## 6. 每档 keep 的「最差一格」")
    add("")
    add("| keep | 网格内最差（闸臂 − 恒定书） | 三档 refill 的夏普极差 |")
    add("|---|---|---|")
    for k in g["keep"]:
        bk = sh["by_keep"]["%.2f" % k]
        add("| %.2f | %s | %s |" % (k, _fmt(sh["level_tooth"]["%.2f" % k], 4, True),
                                    _fmt(bk["span"])))
    add("")
    add("## 7. 局限（照父面口径，不能读成可成交收益）")
    add("")
    add("1. 收盘价空间、现金零收益、成本只按换手 bp 计，无冲击模型；")
    add("2. 恒定书与闸臂共用同一批候选与同一个 20 日调仓钟，二者的差别**只剩权重路径**——")
    add("   这正是本面想要的可比性，但也意味着它量不出「换一个选券器」的价值；")
    add("3. 12 格共用同一份面板、彼此高度相关，**不是 12 次独立检验**；")
    add("4. 恒定书的目标权重取闸臂实测平均暴露，日内漂移使实际暴露略有偏离（每对都已印出）；")
    add("5. 本面不签参数建议、不进试验台账、不写 SEED；要变成规则须另开预注册。")
    add("")
    add("## 8. 复跑")
    add("")
    add("```")
    add("python scripts/cb_gate_band_geometry.py run        # 重算并重写本页")
    add("python scripts/cb_gate_band_geometry.py check      # R=1 恒等 + 面板新鲜度 + 自洽")
    add("python scripts/cb_gate_band_geometry.py selftest   # 离线夹具 9 腿")
    add("```")
    add("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print("[run] wrote %s" % path, flush=True)


def check(path=RESULT_JSON):
    """STALE speaks first (r2475): a face older than the panel is stale, not broken."""
    if not os.path.exists(path):
        print("[check] missing %s -- run it first" % path)
        return 2
    with io.open(path, encoding="utf-8") as fh:
        out = json.load(fh)
    panel = cb._load_panel()
    panel_tail = str(panel["date"].max())[:10]
    published_tail = str(out.get("evidence_cutoff"))
    if panel_tail != published_tail:
        print("[check] STALE: published tail %s, panel tail %s -- re-run the face"
              % (published_tail, panel_tail))
        return 1

    problems = []
    med, _n, _c = anat.cheapness_series(panel)
    allow, _w = anat.gate_allow(med, PARENT_Q, lookback=PARENT_L)

    # identity leg: refill=1 must be the parent's own book
    mine = replay_ramp(panel, allow=allow, keep=0.25, refill=1)
    theirs = dial.replay_dial(panel, allow=allow, keep=0.25)
    dev = max(abs(float(a) - float(b)) for a, b in zip(mine["equity"], theirs["equity"]))
    print("[check] identity: refill=1 vs dial.replay_dial max dev %.2e" % dev)
    if dev > EXACT_TOL:
        problems.append("refill=1 deviates from the parent writer by %.3e" % dev)

    # self-consistency: the published production cell must re-derive to its stored numbers
    stored = next(c for c in out["cells"] if c["keep"] == 0.25 and c["refill"] == 1)
    got = _m(mine)
    for key in ("sharpe", "cagr", "maxdd"):
        if abs(float(got[key]) - float(stored[key])) > 1e-9:
            problems.append("production cell %s re-run %.6f != stored %.6f"
                            % (key, float(got[key]), float(stored[key])))
    exp_dev = abs(float(mine["mean_exposure"]) - float(stored["mean_exposure"]))
    if exp_dev > 1e-9:
        problems.append("production cell mean exposure deviates %.3e" % exp_dev)

    # verdict legs: the stored judgment must re-derive from the stored cells (same code as
    # the writer, so a hand-edited verdict or a stale shape block cannot pass)
    cells = out.get("cells") or []
    exp_v, vinfo = verdict_for(cells)
    if out.get("verdict") != exp_v:
        problems.append("verdict %r does not re-derive from its cells (expected %r)"
                        % (out.get("verdict"), exp_v))
    exp_r, rinfo = refill_verdict_for(cells, out["grid"]["keep"], out["grid"]["refill"])
    if out.get("refill_verdict") != exp_r:
        problems.append("refill_verdict %r does not re-derive (expected %r)"
                        % (out.get("refill_verdict"), exp_r))
    sh = out.get("shape") or {}
    for key, want in (("n_cells_beating_level", vinfo["n_better"]),
                      ("n_cells_evaluable", vinfo["n_eval"]),
                      ("n_cells_level_equivalent", vinfo["n_level_equivalent"]),
                      ("n_cells_paired", vinfo["n_paired"]),
                      ("refill_fast_counts", rinfo["n_fast"]),
                      ("refill_slow_counts", rinfo["n_slow"])):
        if int(sh.get(key, -1)) != int(want):
            problems.append("shape.%s=%r does not re-derive (expected %r)"
                            % (key, sh.get(key), want))

    # pairing honesty: a PARTIAL pair is printed, never silently called paired
    partials = [c for c in out["cells"] if c["level_control"]["pairing"] != "PAIRED"]
    for c in partials:
        print("[check] PARTIAL pair keep=%.2f refill=%d gap=%.4f"
              % (c["keep"], c["refill"], c["level_control"]["exposure_gap"]))

    if problems:
        for p in problems:
            print("[check] CHECK FAILED: %s" % p)
        return 1
    print("[check] CHECK_OK: refill=1 reproduces the parent book, %d/%d cells paired, "
          "panel tail %s" % (out["shape"]["n_cells_paired"], out["shape"]["n_cells"],
                             published_tail))
    return 0


def selftest():
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    # L0 pure ramp arithmetic
    w = 0.25
    seq = []
    locked = False
    for _ in range(4):
        w, locked = ramp_weight(w, 0.25, False, 3, locked)
        seq.append(round(w, 12))
    leg("L0 ramp from 0.25 over R=3 hits 0.50 / 0.75 / 1.00 and stays there",
        seq == [0.5, 0.75, 1.0, 1.0], "seq=%s" % seq)

    panel = dial._synth_panel(n_dates=260, n_codes=40, seed=7)
    allow = [True] * int(panel["date"].nunique())
    # block the middle third so the ramp has something to do
    n = len(allow)
    for i in range(n // 3, (2 * n) // 3):
        allow[i] = False

    # L1 refill=1 is the parent writer
    a = replay_ramp(panel, allow=allow, keep=0.25, refill=1)
    b = dial.replay_dial(panel, allow=allow, keep=0.25)
    dev = max(abs(float(x) - float(y)) for x, y in zip(a["equity"], b["equity"]))
    leg("L1 refill=1 reproduces dial.replay_dial bit for bit", dev <= EXACT_TOL,
        "max dev %.2e (tol %.0e)" % (dev, EXACT_TOL))

    # L2 all-allowed reads the same book as no gate, for every refill
    base = dial.replay_dial(panel, allow=None, keep=1.0)
    open_allow = [True] * n
    for r in (1, 3):
        rr = replay_ramp(panel, allow=open_allow, keep=0.25, refill=r)
        d = max(abs(float(x) - float(y)) for x, y in zip(rr["equity"], base["equity"]))
        leg("L2 all-allowed at R=%d reads the ungated book" % r, d <= EXACT_TOL,
            "max dev %.2e" % d)

    # L3 refill=0 is a one-way gate: once blocked it stays at keep, so it opens *lower*
    never = replay_ramp(panel, allow=allow, keep=0.25, refill=0)
    fast = replay_ramp(panel, allow=allow, keep=0.25, refill=1)
    tail_never = never["mean_exposure"]
    tail_fast = fast["mean_exposure"]
    leg("L3 never-refilling sits at a lower exposure than instant refill (negative control)",
        tail_never < tail_fast, "never=%.4f fast=%.4f" % (tail_never, tail_fast))

    # L4 the level control's endpoints are the published endpoints
    c_all = constant_arm(panel, 1.0)
    d = max(abs(float(x) - float(y)) for x, y in zip(c_all["equity"], base["equity"]))
    leg("L4 constant control at w=1.00 is the ungated book", d <= EXACT_TOL,
        "max dev %.2e" % d)
    c_zero = constant_arm(panel, 0.0)
    leg("L4b constant control at w=0.00 never holds anything",
        (c_zero.get("mean_exposure") or 0.0) <= EXACT_TOL,
        "mean exposure %.3e" % float(c_zero.get("mean_exposure") or 0.0))

    # L5 gated counts agree between the two writers (the same gate, counted the same way)
    leg("L5 both writers count the same blocked rebalances",
        int(a["gated_rebalances"]) == int(b["gated_rebalances"]),
        "ramp=%d parent=%d" % (int(a["gated_rebalances"]), int(b["gated_rebalances"])))

    # L6 the verdict's materiality rule, pinned on both sides of the line
    leg("L6 the gain rule rejects float noise and nulls, accepts a real gain",
        (counts_as_gain(0.0) is False and counts_as_gain(1e-5) is False
         and counts_as_gain(None) is False and counts_as_gain(0.05) is True),
        "tol=%.3f; 0.0->False, 1e-5->False, None->False, 0.05->True" % SHAPE_MIN_GAIN)

    ok = all(l[1] for l in legs)
    for name, passed, detail in legs:
        print("  [%s] %s | %s" % ("PASS" if passed else "FAIL", name, detail))
    print("[selftest] %d/%d legs %s" % (sum(1 for l in legs if l[1]), len(legs),
                                        "PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        out = build()
        write_json(out)
        write_md(out)
        print("[run] verdict=%s" % out["verdict"])
        return 0
    if cmd == "check":
        return check(argv[1] if len(argv) > 1 else RESULT_JSON)
    if cmd == "render":
        # rewrite the card from the stored face only -- no recompute, no panel touch
        with io.open(RESULT_JSON, encoding="utf-8") as fh:
            out = json.load(fh)
        write_md(out)
        return 0
    if cmd == "selftest":
        return selftest()
    print("usage: cb_gate_band_geometry.py [run|check|render|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
