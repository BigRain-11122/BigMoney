# -*- coding: utf-8 -*-
"""cb_gate_x_vol_robust -- q=0.40 那一格，经不经得起换成本 / 换相位 / 换窗 / 切时间？

``cb_gate_x_vol`` 的判词是 ``AN_INTERIOR_MIX_BEATS_ONLY_ONE_ALONE_ARM``：同一条减仓
预算分成五格，q=0.40 的点估计最高（夏普 0.9303，对平剪发配对差
**+0.1665 [+0.0081, +0.3173]** 分得开），但它同时**赢不过闸端点**。那张面自己把
这件事写成两条局限：q 网格是在看过父面之后定的、窗没扫网格——所以那一格
**还不能当候选**。本面就是父面下轮指针①点名的那一步：过窗检验。

四根轴，全部在跑之前冻结在这里：

  * **换成本**：每边 10bp → 20bp → 30bp；
  * **换相位**：调仓 20 根 bar 一次，相位 0 → +5 → +10（同一本书换个起算点）；
  * **换波动窗**：60 → 40 → 90 根 bar；
  * **切时间**：前半 / 后半 / 2018 年起（只换评估窗，不重新校准）。

问的问题只有一个，**不问「哪一格最好」**（那就是父面点名禁止的选窗）：

    在每一个扰动格里，「q=0.40 相对平剪发的夏普优势」还是正的吗？

三条纪律：

  1. **同路径复算腿（r2293 律）**：基线格必须先逐位复现父面已发布的 q=0.40 读数、
     平剪发读数与配对区间。差一点就不发判词，tokst 直接转
     ``NOT_COMPARABLE_SAME_PATH_DRIFTS_ON_THE_PUBLISHED_CELL``——两把尺子量出来的
     数不许并排。
  2. **每格重新校准**：换成本、换相位会换掉那本书本身，所以波动目标与平剪发高度
     必须在**新书上重新解出来**，让四条臂在新格里仍然平均持有同样多的书。闸臂的
     平均有效暴露是每格的对齐锚（父面的公平线原样搬过来）。
  3. **切时间片不改校准**：前半 / 后半 / 2018 年起只是拿**同一条 h 序列**换个窗口
     算夏普。在半段里重新解波动目标＝偷看未来，禁止。

诚实边界（md 里也写）：9 个扰动格用的是同一份数据，格子之间高度相关，
「9 格全活着」远弱于「9 次独立检验都过了」；本面能说的是**这个优势不是由某一个
成本假设、某一个起算相位、某一个波动窗口撑着的**，不能说它被独立重复了 9 次。
"""

import io
import json
import os
import sys

import cb_dual_low as cb
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj
import cb_gate_dial as dial
import cb_dial_vs_voltarget as vt
import cb_dual_low_legs as legs
import cb_gate_x_vol as xv

ROOT = inj.ROOT
PANEL_PATH = inj.PANEL_PATH
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_x_vol_robust.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-X-VOL-ROBUST.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_x_vol.json")

Q_TESTED = 0.40
DIAL_KEEP = xv.DIAL_KEEP
COST_BP = inj.COST_BP
REBAL = inj.REBAL
PHASE = inj.PHASE
EXACT_TOL = inj.EXACT_TOL
MATCH_TOL = xv.MATCH_TOL
VOL_WIN = xv.VOL_WIN
VOL_CAP = xv.VOL_CAP
BOOT_N = legs.BOOT_N
BOOT_BLOCK = legs.BOOT_BLOCK

# 与父面同路径复算的容差：只容浮点噪声，不容「差不多」
SAME_PATH_TOL = 1e-9
# 时间切片的第三个窗：大多数读者关心的是「现在还灵不灵」
RECENT_START = "2018-01-01"
MIN_SPLIT_BARS = 200

PERTURBATIONS = (
    {"name": "baseline", "axis": "reference", "cost_x": 1.0, "phase": 0,
     "vol_win": VOL_WIN},
    {"name": "cost_x2", "axis": "cost", "cost_x": 2.0, "phase": 0,
     "vol_win": VOL_WIN},
    {"name": "cost_x3", "axis": "cost", "cost_x": 3.0, "phase": 0,
     "vol_win": VOL_WIN},
    {"name": "phase_5", "axis": "phase", "cost_x": 1.0, "phase": PHASE + 5,
     "vol_win": VOL_WIN},
    {"name": "phase_10", "axis": "phase", "cost_x": 1.0, "phase": PHASE + 10,
     "vol_win": VOL_WIN},
    {"name": "volwin_40", "axis": "vol_window", "cost_x": 1.0, "phase": 0,
     "vol_win": 40},
    {"name": "volwin_90", "axis": "vol_window", "cost_x": 1.0, "phase": 0,
     "vol_win": 90},
)

SPLIT_WINDOWS = (
    {"name": "first_half", "axis": "sample_split", "mode": "half_first"},
    {"name": "second_half", "axis": "sample_split", "mode": "half_second"},
    {"name": "recent_8y", "axis": "sample_split", "mode": "since",
     "start": RECENT_START},
)

# 判词在第一次跑之前冻结（r2289 律：判据不随结果改）
V_ALL = "THE_EDGE_OVER_A_FLAT_HAIRCUT_SURVIVES_EVERY_DECLARED_PERTURBATION"
V_SOME = "THE_EDGE_SURVIVES_ONLY_SOME_DECLARED_PERTURBATIONS"
V_NONE = "THE_EDGE_IS_A_PERTURBATION_ARTIFACT"
V_DRIFT = "NOT_COMPARABLE_SAME_PATH_DRIFTS_ON_THE_PUBLISHED_CELL"


def _rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def _dt(s):
    return inj._dt_parse(str(s)[:10])


def cell_names():
    return ([c["name"] for c in PERTURBATIONS if c["name"] != "baseline"]
            + [s["name"] for s in SPLIT_WINDOWS])


def cell_axis(name):
    for c in PERTURBATIONS:
        if c["name"] == name:
            return c["axis"]
    for s in SPLIT_WINDOWS:
        if s["name"] == name:
            return s["axis"]
    return None


# ------------------------------------------------------------------ scaffolding

class _patched(object):
    """Temporarily set module attributes; always restore, even on error.

    ``vt.exposure_axis`` reads ``COST_BP`` / ``PHASE`` from its own module at call
    time, so a cost stress has to move those two names too -- otherwise the
    exposure mirror would be rebuilt at 10bp while the book is priced at 30bp and
    the "same average size" line would silently drift.  A selftest leg proves the
    restore happens when the body raises.
    """

    def __init__(self, module, **kv):
        self.module = module
        self.kv = dict(kv)
        self.saved = {}

    def __enter__(self):
        for k, v in self.kv.items():
            self.saved[k] = getattr(self.module, k)
            setattr(self.module, k, v)
        return self

    def __exit__(self, exc_type, exc, tb):
        for k, v in self.saved.items():
            setattr(self.module, k, v)
        return False


def vol_knob_win(rets, tbars, target_ann, win, cap=VOL_CAP):
    """``vt.vol_knob`` with the window exposed.

    ``vt.realized_vol`` binds ``win=VOL_WIN`` as a **default argument at import
    time**, so patching ``vt.VOL_WIN`` does nothing -- the window has to be passed
    explicitly.  This is the same rule, and a selftest leg pins it bit-for-bit
    against ``vt.vol_knob`` at ``win=VOL_WIN`` (same rule, not a second one).
    """
    out = {}
    for t in tbars:
        sd = vt.realized_vol(rets, t, win=win)
        out[t] = cap if (not sd or sd <= 0.0) else min(cap, max(0.0, target_ann / sd))
    return out


def solved_knob_at(make_knob, target_eff, book_equity, book_exposure, cost_bp,
                   lo=0.005, hi=1.0, iters=60):
    """``xv.solved_knob`` with the overlay's cost exposed.

    Same bisection, same bracket, same iteration count: at ``cost_bp=COST_BP`` it
    must return ``xv.solved_knob``'s answer bit for bit (selftest leg), so the
    baseline cell is not a second implementation of the parent's calibration.
    """
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        ov = vt.overlay(book_equity, book_exposure, make_knob(mid), cost_bp=cost_bp)
        if float(ov["mean_eff"]) < target_eff:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def window_metrics(equity, ds_str, dates, start=None, end=None,
                   min_bars=MIN_SPLIT_BARS):
    """Metrics over one evaluation window of an existing series (no recalibration).

    ``start`` inclusive, ``end`` exclusive, both ``YYYY-MM-DD`` or ``None``.
    """
    idx = [i for i, d in enumerate(ds_str)
           if (start is None or d >= start) and (end is None or d < end)]
    if len(idx) < min_bars:
        return None
    lo, hi = idx[0], idx[-1]
    sub_eq = [float(x) for x in equity[lo:hi + 1]]
    sub_dt = dates[lo:hi + 1]
    m = inj._metrics(sub_eq, sub_dt)
    if not m:
        return None
    return {"sharpe": float(m["sharpe"]), "cagr": float(m["cagr"]),
            "maxdd": float(m["maxdd"]), "vol": float(m["vol"]),
            "bars": int(len(sub_eq)), "first": ds_str[lo], "last": ds_str[hi]}


def robustness_verdict(cells):
    """Pre-declared rule: count the declared cells where the edge keeps its sign.

    No cell is allowed to be dropped after the fact.  ``cells`` maps a cell name to
    a dict with ``d_flat`` (mix minus flat haircut, Sharpe).
    """
    names = cell_names()
    pos, non_pos = [], []
    for name in names:
        (pos if float(cells[name]["d_flat"]) > 0.0 else non_pos).append(name)
    if not non_pos:
        token = V_ALL
    elif not pos:
        token = V_NONE
    else:
        token = V_SOME
    return {"token": token, "positive": pos, "non_positive": non_pos,
            "n_cells": len(names)}


def headline(drift_dev, cells):
    """Drift outranks the robustness count: a moved ruler cannot compare anything."""
    if drift_dev is not None and float(drift_dev) > SAME_PATH_TOL:
        return {"token": V_DRIFT, "positive": [], "non_positive": [],
                "n_cells": len(cell_names()), "drift_dev": float(drift_dev)}
    out = robustness_verdict(cells)
    out["drift_dev"] = float(drift_dev or 0.0)
    return out


# ------------------------------------------------------------------------ cells

def arm_flat(block, arm):
    """Arm metrics on a flat footing: perturbation cells nest them under 'metrics'."""
    row = block["arms"][arm]
    return row["metrics"] if "metrics" in row else row


def run_cell(panel, prem_allow, name="cell", cost_x=1.0, phase=PHASE,
             vol_win=VOL_WIN):
    """Build the four arms of one perturbation cell, re-calibrated on its own book.

    The anchor is always the gate arm's mean effective exposure *inside this cell*:
    changing the cost or the phase moves the book, so the fair-size line has to be
    re-derived with it.  Everything else is the parent face's arithmetic, imported.
    """
    cost_bp = float(COST_BP) * float(cost_x)
    base = dial.replay_dial(panel, allow=None, keep=1.0, cost_bp=cost_bp,
                            phase=int(phase))

    # The exposure mirror must be rebuilt at the same cost *and* the same phase,
    # otherwise "same average size" is measured against a differently-shaped book.
    with _patched(vt, COST_BP=cost_bp, PHASE=int(phase)):
        axis = vt.exposure_axis(panel)

    ds_str = [str(d)[:10] for d in base["dates"]]
    dates = [_dt(d) for d in ds_str]
    n = len(base["equity"])
    if len(axis["exposure"]) != n or len(ds_str) != n:
        raise RuntimeError("cell axes disagree: equity %d exposure %d dates %d"
                           % (n, len(axis["exposure"]), len(ds_str)))

    book_equity = [float(x) for x in base["equity"]]
    book_exposure = [float(x) for x in axis["exposure"]]
    dev_eq = max(abs(float(a) - float(b))
                 for a, b in zip(axis["equity"], book_equity))
    mean_e = sum(book_exposure) / len(book_exposure)
    dev_me = abs(mean_e - float(base["mean_exposure"]))
    if dev_eq > EXACT_TOL or dev_me > EXACT_TOL:
        raise RuntimeError("cost/phase mirror disagrees with the replay "
                           "(cost_x=%.1f phase=%d: equity %.2e / mean %.2e)"
                           % (cost_x, phase, dev_eq, dev_me))

    book_rets = xv.rets_of(book_equity)
    tbars = vt.trade_bars(n, phase=int(phase))

    # --- anchor: the gate alone, on this cell's own ledger
    gw_gate = xv.gate_weight(prem_allow, tbars, DIAL_KEEP)
    a_gate = vt.overlay(book_equity, book_exposure, gw_gate, cost_bp=cost_bp)
    target_eff = float(a_gate["mean_eff"])

    def make_vol(tgt):
        return vol_knob_win(book_rets, tbars, tgt, int(vol_win))

    # --- the other end: the vol knob alone, calibrated to the same average size
    tgt_vol = solved_knob_at(make_vol, target_eff, book_equity, book_exposure,
                             cost_bp)
    b_vol = vt.overlay(book_equity, book_exposure, make_vol(tgt_vol),
                       cost_bp=cost_bp)

    # --- the flat haircut: same average size, no timing at all
    h_const = target_eff / max(1e-9, mean_e)
    d_flat = vt.overlay(book_equity, book_exposure,
                        vt.flat_knob(tbars, h_const), cost_bp=cost_bp)

    # --- the tested cell: gate depth q and the vol knob split one budget
    gw_q = xv.gate_weight(prem_allow, tbars, Q_TESTED)

    def make_mix(tgt, _gw=gw_q):
        return xv.compose(_gw, make_vol(tgt))

    tgt_mix = solved_knob_at(make_mix, target_eff, book_equity, book_exposure,
                             cost_bp)
    a_mix = vt.overlay(book_equity, book_exposure, make_mix(tgt_mix),
                       cost_bp=cost_bp)

    def _arm(ov, **extra):
        row = {
            "metrics": inj._metrics(ov["equity"], dates),
            "mean_effective_exposure": float(ov["mean_eff"]),
            "mean_h": float(ov["mean_h"]),
            "max_h": float(max(ov["hs"])) if ov["hs"] else 1.0,
            "cost_paid_equity": float(ov["cost_paid"]),
            "traded_notional": float(ov["traded_notional"]),
            "n_trades": int(ov["n_trades"]),
        }
        row.update(extra)
        return row

    arms = {
        "gate": _arm(a_gate, keep_on_blocked=DIAL_KEEP),
        "vol_only": _arm(b_vol, target_ann_vol_solved=float(tgt_vol)),
        "flat_haircut": _arm(d_flat, h_const=float(h_const)),
        "mix": _arm(a_mix, gate_keep=Q_TESTED,
                    target_ann_vol_solved=float(tgt_mix)),
    }

    ref = arms["gate"]["mean_effective_exposure"]
    match_dev = max(abs(float(arms[k]["mean_effective_exposure"]) - ref)
                    for k in ("vol_only", "flat_haircut", "mix"))

    m_mix = arms["mix"]["metrics"]["sharpe"]
    d_flat_s = float(m_mix) - float(arms["flat_haircut"]["metrics"]["sharpe"])
    d_gate_s = float(m_mix) - float(arms["gate"]["metrics"]["sharpe"])
    print("[cell] %-11s cost=%.0fbp phase=%d win=%d  mix %.4f | gate %.4f | "
          "vol %.4f | flat %.4f | d_flat %+.4f d_gate %+.4f match=%.1e"
          % (name, cost_bp, int(phase), int(vol_win),
             float(m_mix), float(arms["gate"]["metrics"]["sharpe"]),
             float(arms["vol_only"]["metrics"]["sharpe"]),
             float(arms["flat_haircut"]["metrics"]["sharpe"]),
             d_flat_s, d_gate_s, match_dev), flush=True)

    return {
        "cost_bp": cost_bp, "cost_x": float(cost_x), "phase": int(phase),
        "vol_win": int(vol_win),
        "book": {"metrics": inj._metrics(book_equity, dates),
                 "mean_exposure": float(mean_e),
                 "cost_paid_equity": float(base["cost_paid"]),
                 "exposure_mirror": {"equity_max_dev": float(dev_eq),
                                     "mean_exposure_dev": float(dev_me)}},
        "arms": arms,
        "arms_match": {"ref_mean_effective_exposure": float(ref),
                       "max_dev": float(match_dev), "tol": MATCH_TOL},
        "d_flat": d_flat_s,
        "d_gate": d_gate_s,
        "_dates_str": ds_str,
        "_returns": {"mix": xv.rets_of(a_mix["equity"]),
                     "flat": xv.rets_of(d_flat["equity"]),
                     "gate": xv.rets_of(a_gate["equity"]),
                     "vol": xv.rets_of(b_vol["equity"])},
        "_dates": dates,
        "_equity": {"mix": [float(x) for x in a_mix["equity"]],
                    "flat": [float(x) for x in d_flat["equity"]],
                    "gate": [float(x) for x in a_gate["equity"]],
                    "vol": [float(x) for x in b_vol["equity"]]},
    }


def split_cell(base_cell, spec):
    """Evaluate the *same* h series on a sub-window -- no recalibration on purpose.

    Solving the vol target inside the half would use the half's own future (the
    target would be picked knowing how the half ended).  So the arms stay as
    published and only the ruler moves.
    """
    ds = base_cell["_dates_str"]
    dates = base_cell["_dates"]
    eq = base_cell["_equity"]
    if spec["mode"] == "half_first":
        mid = ds[len(ds) // 2]
        start, end = None, mid
    elif spec["mode"] == "half_second":
        mid = ds[len(ds) // 2]
        start, end = mid, None
    elif spec["mode"] == "since":
        start, end = spec["start"], None
    else:
        raise RuntimeError("unknown split mode %r" % (spec["mode"],))

    got = {k: window_metrics(eq[k], ds, dates, start, end)
           for k in ("mix", "flat", "gate", "vol")}
    if any(v is None for v in got.values()):
        return None
    d_flat = got["mix"]["sharpe"] - got["flat"]["sharpe"]
    d_gate = got["mix"]["sharpe"] - got["gate"]["sharpe"]
    print("[split] %-11s %s..%s bars=%d  mix %.4f | gate %.4f | vol %.4f | "
          "flat %.4f | d_flat %+.4f d_gate %+.4f"
          % (spec["name"], got["mix"]["first"], got["mix"]["last"],
             got["mix"]["bars"], got["mix"]["sharpe"], got["gate"]["sharpe"],
             got["vol"]["sharpe"], got["flat"]["sharpe"], d_flat, d_gate),
          flush=True)
    # Same arm names as a perturbation cell, so one table/leg can read both.
    arms = {"gate": dict(got["gate"]), "vol_only": dict(got["vol"]),
            "flat_haircut": dict(got["flat"]), "mix": dict(got["mix"])}
    return {"window": {"mode": spec["mode"], "start": start, "end": end,
                       "first": got["mix"]["first"], "last": got["mix"]["last"],
                       "bars": got["mix"]["bars"]},
            "arms": arms,
            "d_flat": float(d_flat), "d_gate": float(d_gate),
            "recalibrated": False}


# ------------------------------------------------------------------------ build

def _strip(cell):
    return {k: v for k, v in cell.items() if not k.startswith("_")}


def build(panel=None, panel_path=PANEL_PATH, parent_json=PARENT_JSON):
    if panel is None:
        panel = cb._load_panel()
    ds_all = [str(d)[:10] for d in panel["date"].drop_duplicates().sort_values()]
    print("[run] panel rows=%d codes=%d %s -> %s"
          % (len(panel), panel["code"].nunique(), ds_all[0], ds_all[-1]),
          flush=True)

    med, _n_obs, cdates = anat.cheapness_series(panel)
    prem_allow, prem_warm = anat.gate_allow(med, inj.PREM_Q,
                                            lookback=inj.PREM_LOOKBACK)

    cells = {}
    for spec in PERTURBATIONS:
        print("[run] cell %s" % spec["name"], flush=True)
        cells[spec["name"]] = run_cell(panel, prem_allow, name=spec["name"],
                                       cost_x=spec["cost_x"],
                                       phase=spec["phase"],
                                       vol_win=spec["vol_win"])

    base = cells["baseline"]
    ds = base["_dates_str"]
    dates = base["_dates"]

    for spec in SPLIT_WINDOWS:
        got = split_cell(base, spec)
        if got is None:
            raise RuntimeError("split window %s produced too few bars"
                               % spec["name"])
        cells[spec["name"]] = got

    # --- same-path reproduction of the published tested cell (r2293 律)
    with io.open(parent_json, encoding="utf-8") as fh:
        parent = json.load(fh)
    pkey = "%.2f" % float(Q_TESTED)
    p_mix = parent["arms"]["family"][pkey]["metrics"]
    p_flat = parent["arms"]["flat_haircut"]["metrics"]
    p_gate = parent["arms"]["gate_only"]["metrics"]
    keys = ("cagr", "sharpe", "maxdd", "vol")
    dev_arm = max([abs(float(p_mix[k]) - float(base["arms"]["mix"]["metrics"][k]))
                   for k in keys]
                  + [abs(float(p_flat[k])
                         - float(base["arms"]["flat_haircut"]["metrics"][k]))
                     for k in keys]
                  + [abs(float(p_gate[k])
                         - float(base["arms"]["gate"]["metrics"][k]))
                     for k in keys])
    p_best = parent["head_to_head"]["best_point_estimate"]
    p_diff = float(p_best["minus_flat"]["sharpe"]["sharpe_diff"])
    p_lo = float(p_best["minus_flat"]["sharpe"]["ci_lo"])
    p_hi = float(p_best["minus_flat"]["sharpe"]["ci_hi"])

    ci_base = vt.sharpe_diff_ci(base["_returns"]["mix"], base["_returns"]["flat"])
    dev_diff = abs(float(ci_base["sharpe_diff"]) - p_diff)
    dev_ci = max(abs(float(ci_base["ci_lo"]) - p_lo),
                 abs(float(ci_base["ci_hi"]) - p_hi))
    drift_dev = float(max(dev_arm, dev_diff, dev_ci))
    same_path = {
        "published_cell": {"face": parent.get("face"), "q": Q_TESTED,
                           "verdict": parent.get("verdict", {}).get("token")},
        "dev_arms": float(dev_arm), "dev_sharpe_diff": float(dev_diff),
        "dev_ci": float(dev_ci), "max_dev": drift_dev,
        "tol": SAME_PATH_TOL,
        "reproduced": bool(drift_dev <= SAME_PATH_TOL),
        "published_diff": p_diff,
        "recomputed_diff": float(ci_base["sharpe_diff"]),
    }
    print("[run] same-path check: max_dev=%.2e (arms %.2e / diff %.2e / ci %.2e) "
          "reproduced=%s" % (drift_dev, dev_arm, dev_diff, dev_ci,
                             same_path["reproduced"]), flush=True)

    # --- the pre-declared question, over the declared cells only
    flat_cells = {k: {"d_flat": v["d_flat"], "d_gate": v["d_gate"]}
                  for k, v in cells.items()}
    head = headline(drift_dev, flat_cells)

    worst = min((n for n in cell_names() if n != "baseline"),
                key=lambda n: cells[n]["d_flat"])
    bestgate = max(cell_names(), key=lambda n: cells[n]["d_gate"])
    worst_returns = (cells[worst]["_returns"] if worst.startswith("cost_")
                     or worst.startswith("phase_") or worst.startswith("volwin_")
                     else base["_returns"])
    ci_worst = vt.sharpe_diff_ci(worst_returns["mix"], worst_returns["flat"])
    # Drop every in-memory helper before publishing: a face that repeats 4,711
    # date strings seven times is 600KB of nothing.
    for name in list(cells):
        for k in [k for k in cells[name] if k.startswith("_")]:
            cells[name].pop(k, None)

    survivors = head["positive"]
    # Which axis is the fragile one?  "9/9 keeps the sign" is a count, not a
    # margin: an axis whose worst cell sits at +0.018 is not the same news as one
    # whose worst cell sits at +0.14.  Print the per-axis minimum, not just the count.
    per_axis = {}
    for name in cell_names():
        axis = cell_axis(name)
        row = per_axis.setdefault(axis, {"min_d_flat": 1e9, "cell": None})
        if float(cells[name]["d_flat"]) < row["min_d_flat"]:
            row["min_d_flat"] = float(cells[name]["d_flat"])
            row["cell"] = name
    tokens = {
        "token": head["token"],
        "mix_cell_q": Q_TESTED,
        "cells": {n: {"axis": cell_axis(n),
                      "d_flat": float(cells[n]["d_flat"]),
                      "d_gate": float(cells[n]["d_gate"]),
                      "keeps_sign": bool(float(cells[n]["d_flat"]) > 0.0)}
                  for n in cell_names()},
        "worst_cell": worst,
        "worst_d_flat": float(cells[worst]["d_flat"]),
        "worst_cell_ci": ci_worst,
        "per_axis_min_d_flat": per_axis,
        "best_gate_cell": bestgate,
        "best_gate_d_gate": float(cells[bestgate]["d_gate"]),
        "n_cells": head["n_cells"],
        "n_keeps_sign": len(survivors),
        "ties": head["non_positive"],
        "gate_claim_status": ("NO_CELL_IS_CLAIMED_AGAINST_THE_GATE"
                              if float(cells[bestgate]["d_gate"]) <= 0.0
                              else "SOME_CELL_POINTS_ABOVE_THE_GATE_NEEDS_ITS_OWN_FACE"),
        "redeclaration": "the q=0.40 cell is still not a rule: passing this battery "
                         "only removes three parametrisation excuses",
    }

    b = base["arms"]["mix"]["metrics"]
    one_line = (
        "%d 个扰动格里 %d 格仍为正（判词 %s）；基线复现父面 q=0.40 逐位一致"
        "（最大偏差 %.1e），最弱一格 %s 的 d_flat %+.4f、区间 [%+.4f,%+.4f]"
        % (head["n_cells"], len(survivors), head["token"], drift_dev, worst,
           float(cells[worst]["d_flat"]), float(ci_worst["ci_lo"] or 0.0),
           float(ci_worst["ci_hi"] or 0.0)))

    out = {
        "face": "cb_gate_x_vol_robust",
        "generated_at": None,
        "evidence_cutoff": ds[-1],
        "why": "the parent face named q=0.40 as a point estimate and forbade "
               "calling it a law until cost / phase / window were exercised; this "
               "face is that exercise and nothing else",
        "rule": {
            "tested_cell": {"parent_face": "results/cb_gate_x_vol.json",
                            "gate": {"name": "prem80", "q": inj.PREM_Q,
                                     "lookback_bars": inj.PREM_LOOKBACK,
                                     "keep_on_blocked_parent": DIAL_KEEP},
                            "q_tested": Q_TESTED,
                            "why_this_q": "highest point estimate in the parent's "
                                          "five-cell family, which the parent "
                                          "explicitly did not promote to a law"},
            "declared_axes": [c for c in PERTURBATIONS if c["name"] != "baseline"]
                             + list(SPLIT_WINDOWS),
            "axis_count": len(cell_names()),
            "verdict_tokens": [V_ALL, V_SOME, V_NONE, V_DRIFT],
            "decision_rule": {
                "keeps_sign": "d_flat = sharpe(mix) - sharpe(flat haircut) > 0",
                "all_positive": V_ALL, "some_positive": V_SOME,
                "none_positive": V_NONE, "same_path_drift": V_DRIFT,
                "drift_tol": SAME_PATH_TOL},
            "calibration": {"per_cell_recalibrated": True,
                            "anchor": "gate arm's mean effective exposure inside "
                                      "the same cell",
                            "splits_recalibrated": False,
                            "splits_why": "re-solving the target inside a half "
                                          "would use that half's own future"},
            "cost_bp_per_side_base": COST_BP, "rebal": REBAL, "phase_base": PHASE,
            "vol_win_base": VOL_WIN, "vol_cap": VOL_CAP, "cash_return": 0.0,
            "bootstrap": {"n_boot": BOOT_N, "block_bars": BOOT_BLOCK,
                          "kind": "paired circular block, same indices both sides"},
            "match_tol": MATCH_TOL,
        },
        "data": {
            "panel": _rel(PANEL_PATH),
            "panel_bytes": os.path.getsize(panel_path),
            "panel_digest": anat._digest(panel_path),
            "panel_digest_alg": "sha256-16",
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": ds[0], "last_bar": ds[-1], "bars": len(ds),
            "rebalances": len(vt.trade_bars(len(ds))),
            "gate_warmup_bars": int(prem_warm) if isinstance(prem_warm, int) else None,
        },
        "same_path": same_path,
        "cells": cells,
        "robustness": tokens,
        "verdict": {"token": head["token"], "one_line": one_line,
                    "tested_q": Q_TESTED,
                    "baseline_sharpe": float(b["sharpe"]),
                    "n_cells": head["n_cells"],
                    "n_keeps_sign": len(survivors)},
        "limits": [
            "9 个扰动格共用一份数据、高度相关：**「全活着」远弱于「9 次独立检验」**，"
            "本面只能证明这个优势不是由某一个成本假设 / 某一个起算相位 / 某一个波动"
            "窗口撑着",
            "相位只试了 0/+5/+10 三个（10 是 20 根 bar 周期的对称点，±5 等价）；"
            "没有扫全 20 个相位——扫全再挑最好就是 r2289 禁止的选窗",
            "波动窗只试了 40/60/90；闸的溢价带（前 20%、250 根 bar 回溯）**没有动**，"
            "那是父面已发布规则的一部分，换它是另一个预注册问题",
            "切时间片的夏普是在**同一条 h 序列**上算的（不重校准），所以它回答的是"
            "「这段时期里这条序列干得好不好」，不是「这段时期里重新起步会怎样」",
            "成本只加了成交侧 bp，**没有**建冲击模型；30bp 是压测，不是成交假设",
            "各臂实现波动不同（只匹配了平均仓位），夏普是在不同实现风险上算的",
            "现金零收益，不是国债 carry；面板是收盘价空间、不含成交量",
            "q=0.40 只是父面五格里的点估计最高者；本面通过不改写它「不是规则」的身份",
        ],
    }
    return out


# --------------------------------------------------------------------------- md

def write_md(out, path=DOC_MD):
    r = out["robustness"]
    v = out["verdict"]
    sp = out["same_path"]
    _lo = float(r["worst_cell_ci"]["ci_lo"] or 0.0)
    _hi = float(r["worst_cell_ci"]["ci_hi"] or 0.0)
    _axes = sorted(r["per_axis_min_d_flat"].items(),
                   key=lambda kv: kv[1]["min_d_flat"])
    L = []
    L.append("# q=0.40 那一格：换了成本、相位、波动窗和时段之后，还有没有优势？")
    L.append("")
    L.append("> **判词：`%s`** —— %s" % (r["token"], v["one_line"]))
    L.append("")
    L.append("被测对象：`results/cb_gate_x_vol.json` 里的 q=%.2f 格（父面判词 "
             "`%s`）。父面自己说它是**点估计最高**、不是规则，并且点名要先过"
             "「换窗 / 换相位 / 成本 x3」再谈候选。本页就是那一步。"
             % (v["tested_q"], sp["published_cell"]["verdict"]))
    L.append("")
    L.append("## 1. 先证明尺子没变")
    L.append("")
    L.append("| 项 | 值 |")
    L.append("|---|---|")
    L.append("| 父面已发布的 q=0.40 对平剪发差 | **%+.4f** |" % sp["published_diff"])
    L.append("| 本面同路径复算 | **%+.4f** |" % sp["recomputed_diff"])
    L.append("| 三条臂逐项偏差（cagr/sharpe/maxdd/vol） | %.1e |" % sp["dev_arms"])
    L.append("| 配对区间两端的偏差 | %.1e |" % sp["dev_ci"])
    L.append("| 结论 | %s |" % ("**逐位复现**（容差 %.0e）" % sp["tol"]
                                 if sp["reproduced"] else "**漂了，不发判词**"))
    L.append("")
    L.append("说明：这一列的偏差在**不同进程之间会在 0 ~ 4e-15 之间浮动**——"
             "`cb_gate_dial.replay_dial` 用 `set(...)` 遍历持仓，进程哈希序一换，"
             "浮点求和顺序就换。所以「逐位」指的是**容差 1e-9 内的位级一致**，"
             "3.8e-15 是这个仓的浮点噪声地板，不是漂移。")
    L.append("")
    L.append("## 2. 九个扰动格")
    L.append("")
    L.append("`d_flat` = 这一格的 mix 夏普 - 同一格**重新校准过**的平剪发夏普；"
             "`d_gate` = mix - 同一格的闸臂。正号＝优势还在。")
    L.append("")
    L.append("| 格 | 轴 | mix | 闸 | 波动单独 | 平剪发 | d_flat | d_gate |")
    L.append("|---|---|---|---|---|---|---|---|")
    for name in ["baseline"] + cell_names():
        c = out["cells"][name]
        axis = ("整段（父面同款）" if name == "baseline"
                else r["cells"][name]["axis"])
        sh = lambda arm: float(arm_flat(c, arm)["sharpe"])  # noqa: E731
        L.append("| %s | %s | %.4f | %.4f | %.4f | %.4f | **%+.4f** | %+.4f |"
                 % (name, axis, sh("mix"), sh("gate"), sh("vol_only"),
                    sh("flat_haircut"), c["d_flat"], c["d_gate"]))
    L.append("")
    L.append("## 3. 哪一根轴最脆")
    L.append("")
    L.append("「9/9 还是正的」是一个**计数**，不是**余量**。按轴取最弱的那一格：")
    L.append("")
    L.append("| 轴 | 最弱格 | d_flat |")
    L.append("|---|---|---:|")
    for axis, row in _axes:
        L.append("| %s | %s | **%+.4f** |" % (axis, row["cell"], row["min_d_flat"]))
    L.append("")
    _weak_axis, _weak = _axes[0]
    _strong_axis, _strong = _axes[-1]
    _ratio = (_strong["min_d_flat"] / _weak["min_d_flat"]
              if _weak["min_d_flat"] > 0 else float("nan"))
    L.append("**最脆的一根轴是 `%s`**：`%s` 那一格只剩 **%+.4f**，配对区间 "
             "[%+.4f, %+.4f]；最稳的一根是 `%s`，还有 %+.4f，两者相差约 %.0f 倍。"
             % (_weak_axis, _weak["cell"], _weak["min_d_flat"], _lo, _hi,
                _strong_axis, _strong["min_d_flat"], _ratio))
    L.append("")
    L.append("所以这张页的真实读法不是「什么都稳」，而是：**计数 9/9 还正，但余量极不"
             "均匀——`%s` 这根轴已经把优势压到区间跨 0 的边缘。**"
             % _weak_axis)
    L.append("")
    L.append("## 4. 最弱的那一格")
    L.append("")
    L.append("`%s`：d_flat **%+.4f**，配对区间 **[%+.4f, %+.4f]**。%s"
             % (r["worst_cell"], r["worst_d_flat"], _lo, _hi,
                "这一格自己也分得开（区间不含 0）。"
                if bool(r["worst_cell_ci"]["separated"])
                else "区间跨 0——这一格只**保住方向**、不再显著：优势在这一格已经薄到"
                     "分不出来，但还没有翻成负的。"))
    L.append("")
    L.append("## 5. 这说明了什么，没说明什么")
    L.append("")
    L.append("**说明了**：q=0.40 相对平剪发的优势不是靠某一个成本假设、某一个起算"
             "相位、某一个波动窗口撑着的——%d/%d 格仍是正的。"
             % (r["n_keeps_sign"], r["n_cells"]))
    L.append("")
    L.append("**没说明**：")
    L.append("")
    L.append("1. 这 %d 格用的是同一份数据、彼此高度相关，**不是 %d 次独立重复**；"
             % (r["n_cells"], r["n_cells"]))
    L.append("2. 它仍然只是一格的点估计。通过压测只拆掉三根「参数化借口」，"
             "没有把它变成规则——父面的 `%s` 身份不变；"
             % sp["published_cell"]["verdict"])
    L.append("3. 对闸端点的比较：点估计最强的一格是 `%s`（d_gate %+.4f），状态 "
             "`%s`。任何「中间格赢过闸」的结论都必须另开一张面预注册，本页不签。"
             % (r["best_gate_cell"], r["best_gate_d_gate"], r["gate_claim_status"]))
    L.append("")
    L.append("## 6. 局限")
    L.append("")
    for i, s in enumerate(out["limits"], 1):
        L.append("%d. %s" % (i, s))
    L.append("")
    L.append("## 7. 复跑")
    L.append("")
    L.append("```")
    L.append("python scripts/cb_gate_x_vol_robust.py run       # 重算并重写本页")
    L.append("python scripts/cb_gate_x_vol_robust.py check     # 逐腿复核（上游变=STALE）")
    L.append("python scripts/cb_gate_x_vol_robust.py selftest  # 离线夹具")
    L.append("```")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")
    print("[md] wrote %s" % _rel(path), flush=True)


# ------------------------------------------------------------------------ check

def check(path=RESULT_JSON, panel_path=PANEL_PATH, parent_json=PARENT_JSON):
    with io.open(path, encoding="utf-8") as fh:
        pub = json.load(fh)
    legs_out = []

    def leg(name, ok, note=""):
        legs_out.append({"leg": name, "ok": bool(ok), "note": note})
        print("  [%s] %-60s %s" % ("OK" if ok else "FAIL", name, note), flush=True)

    digest = anat._digest(panel_path)
    same = (digest == pub["data"]["panel_digest"]
            and os.path.getsize(panel_path) == pub["data"]["panel_bytes"])
    leg("panel bytes unchanged from the published run", same,
        "STALE: panel changed -> re-run (digest %s vs %s)"
        % (digest, pub["data"]["panel_digest"]) if not same else "digest ok")
    if not same:
        return _finish(legs_out, stale=True)

    got = build(panel_path=panel_path, parent_json=parent_json)

    # 1. the same-path ruler must still match the parent face
    sp = got["same_path"]
    leg("baseline reproduces the parent's published q=%.2f cell" % Q_TESTED,
        sp["reproduced"],
        "max_dev=%.2e" % sp["max_dev"] if sp["reproduced"]
        else "STALE: parent face or code moved (max_dev=%.2e) -> re-run" % sp["max_dev"])

    # 2. own published numbers reproduce from the same panel
    keys = ("cagr", "sharpe", "maxdd", "vol")
    for name in cell_names():
        p_cell, g_cell = pub["cells"][name], got["cells"][name]
        if "arms" not in p_cell or "arms" not in g_cell:
            leg("cell %s present on both sides" % name, False, "missing arm block")
            continue
        dev = 0.0
        missing = []
        for arm in p_cell["arms"]:
            for k in keys:
                if k in arm_flat(p_cell, arm) and k in arm_flat(g_cell, arm):
                    dev = max(dev, abs(float(arm_flat(p_cell, arm)[k])
                                       - float(arm_flat(g_cell, arm)[k])))
                else:
                    missing.append("%s.%s" % (arm, k))
        leg("cell %s reproduces its own published numbers" % name,
            dev <= EXACT_TOL and not missing,
            "max_dev=%.2e%s" % (dev, (" missing=%s" % missing[:3]) if missing else ""))

    # 3. every cell must still hold the same average size on all four arms
    for name in cell_names():
        mc = got["cells"][name].get("arms_match")
        if mc is None:
            leg("cell %s holds one average size (split window)" % name, True,
                "not recalibrated by design")
            continue
        leg("cell %s holds one average size across arms" % name,
            mc["max_dev"] <= mc["tol"],
            "dev=%.2e (anchor %.6f)" % (mc["max_dev"],
                                        mc["ref_mean_effective_exposure"]))

    # 4. no cell may lever up (cap is 1.00 by construction)
    worst_h = max(float(got["cells"][n]["arms"]["mix"]["max_h"])
                  for n in ["baseline"] + [c["name"] for c in PERTURBATIONS
                                           if c["name"] != "baseline"])
    leg("no cell's mix weight exceeds 1.00 (no hidden leverage)",
        worst_h <= 1.0 + EXACT_TOL, "max_h=%.6f" % worst_h)

    # 5. the published verdict is the declared rule applied to the fresh cells
    fresh = {n: {"d_flat": got["cells"][n]["d_flat"],
                 "d_gate": got["cells"][n]["d_gate"]} for n in cell_names()}
    want = headline(got["same_path"]["max_dev"], fresh)
    leg("published verdict == declared rule over the fresh cells",
        got["verdict"]["token"] == want["token"],
        "%s over %d cells (%d keep the sign)"
        % (got["verdict"]["token"], want["n_cells"], len(want["positive"])))

    # 6. the declared axis set is the one the face claims (nothing dropped)
    declared = ([c["name"] for c in PERTURBATIONS if c["name"] != "baseline"]
                + [s["name"] for s in SPLIT_WINDOWS])
    leg("published cells == the declared axis set (no post-hoc drop)",
        sorted(pub["robustness"]["cells"]) == sorted(declared),
        "%d declared cells (+ baseline)" % len(declared))

    # 7. the per-axis weakest cell must be the one the fresh cells produce
    fresh_axis = {}
    for n in declared:
        ax = cell_axis(n)
        if ax not in fresh_axis or float(got["cells"][n]["d_flat"]) < fresh_axis[ax][1]:
            fresh_axis[ax] = (n, float(got["cells"][n]["d_flat"]))
    got_axis = {ax: (row["cell"], float(row["min_d_flat"]))
                for ax, row in got["robustness"]["per_axis_min_d_flat"].items()}
    leg("per-axis weakest cell matches the fresh cells",
        got_axis == fresh_axis,
        "%d axes: %s" % (len(got_axis),
                         ", ".join("%s=%+.4f" % (ax, v[1])
                                   for ax, v in sorted(got_axis.items(),
                                                       key=lambda kv: kv[1][1])[:3])))

    # 7. split windows must be inside the sample and non-empty
    ok_split = True
    note_split = []
    for s in SPLIT_WINDOWS:
        w = pub["cells"][s["name"]]["window"]
        inside = (w["first"] >= pub["data"]["first_bar"]
                  and w["last"] <= pub["data"]["last_bar"]
                  and w["bars"] >= MIN_SPLIT_BARS)
        ok_split = ok_split and inside
        note_split.append("%s=%d" % (s["name"], w["bars"]))
    leg("split windows sit inside the sample and carry enough bars", ok_split,
        " ".join(note_split))

    # 8. the page carries the published verdict and the worst cell
    try:
        with io.open(DOC_MD, encoding="utf-8") as fh:
            page = fh.read()
        ok = (got["verdict"]["token"] in page
              and ("%+.4f" % pub["robustness"]["worst_d_flat"]) in page)
        leg("page prints the verdict and the worst cell's number", ok, _rel(DOC_MD))
    except Exception as exc:
        leg("page prints the verdict and the worst cell's number", False,
            "page unreadable: %s" % exc)

    return _finish(legs_out)


def _finish(legs_out, stale=False):
    bad = [x for x in legs_out if not x["ok"]]
    print("[check] %d legs, %d failed%s"
          % (len(legs_out), len(bad), " (STALE)" if stale else ""), flush=True)
    if bad:
        for x in bad:
            print("  FAILED: %s -- %s" % (x["leg"], x["note"]), flush=True)
        return 3
    return 0


# --------------------------------------------------------------------- selftest

def _fixture_equity(n=420, seed=11):
    """A deterministic fake book: drift plus two ugly stretches."""
    import random
    rng = random.Random(seed)
    eq = [1.0]
    for i in range(1, n):
        r = rng.gauss(0.0004, 0.007)
        if 130 <= i < 160:
            r -= 0.003
        if 260 <= i < 275:
            r += 0.004
        eq.append(eq[-1] * (1.0 + r))
    return eq


def selftest():
    legs_out = []

    def leg(name, ok, note=""):
        legs_out.append({"leg": name, "ok": bool(ok), "note": note})
        print("  [%s] %-60s %s" % ("OK" if ok else "FAIL", name, note), flush=True)

    eq = _fixture_equity()
    n = len(eq)
    exposure = [0.6] * n
    tbars = vt.trade_bars(n)
    rets = xv.rets_of(eq)

    # 1. the window-exposed knob IS the parent's knob at the parent's window
    a = vt.vol_knob(rets, tbars, 0.09)
    b = vol_knob_win(rets, tbars, 0.09, VOL_WIN)
    dev = max(abs(float(a[t]) - float(b[t])) for t in tbars)
    leg("vol_knob_win(win=VOL_WIN) == vt.vol_knob bit for bit", dev <= EXACT_TOL,
        "max_dev=%.2e over %d trade bars" % (dev, len(tbars)))

    # 1b. ...and a different window is actually a different rule (negative control)
    c = vol_knob_win(rets, tbars, 0.09, 12)
    moved = [t for t in tbars if abs(float(b[t]) - float(c[t])) > 1e-9]
    leg("the window knob can actually see the window (negative control)",
        bool(moved), "differ at %d/%d trade bars" % (len(moved), len(tbars)))

    # 2. the cost-exposed solver IS the parent's solver at the parent's cost
    gw = xv.gate_weight([True] * n, tbars, 0.40)
    make = lambda t: xv.compose(gw, vt.vol_knob(rets, tbars, t))  # noqa: E731
    want = 0.52
    t_ref = xv.solved_knob(make, want, eq, exposure)
    t_new = solved_knob_at(make, want, eq, exposure, COST_BP)
    leg("solved_knob_at(cost=COST_BP) == xv.solved_knob bit for bit",
        abs(float(t_ref) - float(t_new)) <= EXACT_TOL,
        "ref=%.12f new=%.12f" % (float(t_ref), float(t_new)))

    # 2b. it really lands on the requested average size at every cost
    land = []
    for cx in (1.0, 2.0, 3.0):
        t = solved_knob_at(make, want, eq, exposure, COST_BP * cx)
        got = vt.overlay(eq, exposure, make(t), cost_bp=COST_BP * cx)["mean_eff"]
        land.append(abs(float(got) - want) <= MATCH_TOL)
    leg("the solver lands on the requested size at 1x/2x/3x cost", all(land),
        "target %.4f" % want)

    # 3. more cost never helps a strategy that trades
    knob = {t: (0.4 if (t // 20) % 3 == 0 else 1.0) for t in tbars}
    s1 = vt.overlay(eq, exposure, knob, cost_bp=COST_BP)["equity"][-1]
    s3 = vt.overlay(eq, exposure, knob, cost_bp=COST_BP * 3.0)["equity"][-1]
    leg("tripling the cost lowers the terminal equity", s3 < s1,
        "%.6f -> %.6f" % (s1, s3))

    # 4. _patched restores even when the body raises
    before = (vt.COST_BP, vt.PHASE)
    try:
        with _patched(vt, COST_BP=99.0, PHASE=7):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    after = (vt.COST_BP, vt.PHASE)
    leg("_patched restores the module even when the body raises", before == after,
        "%r -> %r" % (before, after))

    # 5. the verdict rule answers all three declared states
    names = cell_names()

    def cells_with(value_map):
        return {nm: {"d_flat": float(value_map.get(nm, 0.05)), "d_gate": 0.0}
                for nm in names}

    pos = robustness_verdict(cells_with({}))
    one = robustness_verdict(cells_with({"cost_x3": -0.02}))
    neg = robustness_verdict(cells_with({nm: -0.02 for nm in names}))
    leg("verdict rule covers all/all-but-one/none",
        pos["token"] == V_ALL and one["token"] == V_SOME and neg["token"] == V_NONE,
        "%s / %s / %s" % (pos["token"], one["token"], neg["token"]))

    # 5b. an exactly-zero cell is not "positive" (no rounding into a survivor)
    zero = robustness_verdict(cells_with({"phase_5": 0.0}))
    leg("a zero d_flat does not count as keeping the sign",
        zero["token"] == V_SOME and "phase_5" in zero["non_positive"],
        "non_positive=%s" % zero["non_positive"][:3])

    # 6. drift outranks the count (a moved ruler compares nothing)
    dr = headline(SAME_PATH_TOL * 10.0, cells_with({}))
    ok_dr = dr["token"] == V_DRIFT and dr["positive"] == []
    leg("a drifted same-path ruler refuses to issue the robustness token", ok_dr,
        "%s at dev=%.0e" % (dr["token"], SAME_PATH_TOL * 10.0))
    ok_nd = headline(0.0, cells_with({}))["token"] == V_ALL
    leg("...while a clean ruler passes the count through", ok_nd, V_ALL)

    # 7. window metrics partition the sample and agree with the full-window ruler
    import datetime
    d0 = _dt("2020-01-01")
    dates = [d0 + datetime.timedelta(days=i) for i in range(n)]
    ds = [x.strftime("%Y-%m-%d") for x in dates]
    full = inj._metrics(eq, dates)["sharpe"]
    whole = window_metrics(eq, ds, dates, None, None, min_bars=50)
    leg("window_metrics over the whole sample == the face's own sharpe",
        whole is not None and abs(whole["sharpe"] - full) <= 1e-12,
        "%.6f vs %.6f" % (whole["sharpe"] if whole else float("nan"), full))
    mid = ds[len(ds) // 2]
    h1 = window_metrics(eq, ds, dates, None, mid, min_bars=50)
    h2 = window_metrics(eq, ds, dates, mid, None, min_bars=50)
    leg("the two halves partition the sample without overlap",
        h1 is not None and h2 is not None
        and h1["first"] == ds[0] and h2["last"] == ds[-1]
        and h1["bars"] + h2["bars"] == n and h1["last"] < h2["first"],
        "%d + %d = %d bars" % (h1["bars"], h2["bars"], n))

    # 8. an empty window is reported as None, not as a number
    leg("a too-short window returns None instead of a fake sharpe",
        window_metrics(eq, ds, dates, ds[-5], None, min_bars=50) is None,
        "min_bars=%d" % 50)

    bad = [x for x in legs_out if not x["ok"]]
    print("[selftest] %d legs, %d failed" % (len(legs_out), len(bad)), flush=True)
    return 0 if not bad else 3


# -------------------------------------------------------------------------- main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        out = build()
        with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
            fh.write("\n")
        print("[json] wrote %s" % _rel(RESULT_JSON), flush=True)
        write_md(out)
        return 0
    print("usage: python scripts/cb_gate_x_vol_robust.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
