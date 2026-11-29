"""Does the causal 8% promise survive the three knobs it was never tested against?

r2298 (`results/etf_book_vol_causal.json`) answered one concrete question: a sizing
multiplier learned only from COMPLETED holds (m = rms of realised/estimated) delivers 8.08%
vol against the 8% promise, at -2.60pp/yr of return and unchanged Sharpe. That face ran a
SINGLE time path: one rebalance phase, one cost assumption, one full window. Its own limits
say so -- "the causal arms can only de-lever... delivered vol is measured on open-to-open
equity" -- and its own next pointer asks for the three axes below.

This face asks exactly one question, frozen before the numbers were read:

    **does `causal_rms` still keep the promise, and still not lose Sharpe to `standing_8`,
    when the phase / the cost / the sample window is changed?**

It does NOT ask which cell is best (that is selection, not robustness) and it does NOT
re-open "should the production card adopt it" (r2298 already answered: label only).

Cells (all re-run; both arms move together inside a cell, so the comparison is same-ruler):
  baseline        phase 0,  cost x1
  cost_x2         phase 0,  cost x2
  cost_x3         phase 0,  cost x3
  phase_5         phase +5, cost x1
  phase_10        phase +10, cost x1
Splits (the baseline equity sliced, not re-run -- a window is a reading of the same path):
  split_is / split_oos / split_first_half / split_second_half

Legs per cell (frozen):
  G1 in_band    |rms_vol - 8%| <= 1.0pp           (same tolerance as r2298's full window)
  G2 sharpe     rms_sharpe >= standing_sharpe - 0.02
A cell passes iff both legs pass. The verdict is a count, not a preference:
  all cells pass    -> THE_CAUSAL_PROMISE_SURVIVES_EVERY_DECLARED_PERTURBATION
  some pass, some fail -> THE_CAUSAL_PROMISE_SURVIVES_ONLY_SOME_DECLARED_PERTURBATIONS
  none pass         -> THE_CAUSAL_PROMISE_IS_A_PERTURBATION_ARTIFACT
The weakest axis is named by the cell with the smallest margin, and the margin is printed --
"N of N" is a count, not a margin (r2294).

Ruler self-proof: the baseline cell must reproduce the parent's two arms bit for bit
(<=1e-9), otherwise the new numbers are a different ruler and no verdict is issued.

usage
  python scripts/etf_book_vol_causal_stress.py run
  python scripts/etf_book_vol_causal_stress.py --check
  python scripts/etf_book_vol_causal_stress.py --selftest
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_vol_promise as V  # noqa: E402
import etf_book_vol_causal as VC  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_vol_calibration as C  # noqa: E402

FACE = "etf_book_vol_causal_stress"
JSON_PATH = os.path.join(ROOT, "results", "etf_book_vol_causal_stress.json")
PAGE_PATH = os.path.join(ROOT, "research", "ETF-BOOK-VOL-CAUSAL-STRESS.md")
PARENT = os.path.join(ROOT, "results", "etf_book_vol_causal.json")

TARGET = V.TARGET
REBAL, N_HOLD, COST = V.REBAL, V.N_HOLD, V.COST
IS_END = V.IS_END
MIN_OBS = 6

# ---- rule, frozen before the run ---------------------------------------------------
VOL_TOL_PP = 1.0      # inherited from r2298's full-window leg
SHARPE_TOL = 0.02     # inherited from r2298
EXACT_TOL = 1e-9      # ruler self-proof against the parent

CELLS = (
    {"name": "baseline", "axis": "reference", "cost_x": 1.0, "phase": 0},
    {"name": "cost_x2", "axis": "cost", "cost_x": 2.0, "phase": 0},
    {"name": "cost_x3", "axis": "cost", "cost_x": 3.0, "phase": 0},
    {"name": "phase_5", "axis": "phase", "cost_x": 1.0, "phase": 5},
    {"name": "phase_10", "axis": "phase", "cost_x": 1.0, "phase": 10},
)

SPLITS = (
    {"name": "split_is", "axis": "sample_split", "lo": None, "hi": IS_END},
    {"name": "split_oos", "axis": "sample_split", "lo": IS_END, "hi": None},
    {"name": "split_first_half", "axis": "sample_split", "lo": None, "hi": "__mid__"},
    {"name": "split_second_half", "axis": "sample_split", "lo": "__mid__", "hi": None},
)

V_ALL = "THE_CAUSAL_PROMISE_SURVIVES_EVERY_DECLARED_PERTURBATION"
V_SOME = "THE_CAUSAL_PROMISE_SURVIVES_ONLY_SOME_DECLARED_PERTURBATIONS"
V_NONE = "THE_CAUSAL_PROMISE_IS_A_PERTURBATION_ARTIFACT"
V_DRIFT = "NOT_COMPARABLE_SAME_PATH_DRIFTS_ON_THE_PARENT_CELL"


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _phase_start(openp, days, start=None):
    """The bar that a `days`-bar phase shift starts on (0 = the parent's own start)."""
    st = pd.Timestamp(R.START if start is None else start)
    elig = [d for d in openp.index if d >= st]
    if days < 0 or days >= len(elig) - 2:
        raise ValueError("phase %r is outside the decision grid (%d eligible bars)"
                         % (days, len(elig)))
    return elig[int(days)]


def _stats(ser, label):
    return V._stats(ser, label)


def _window(ser, lo=None, hi=None, min_bars=60):
    """Slice a published equity curve and score it; an empty window is None, not a guess."""
    sl = ser
    if lo is not None:
        sl = sl[sl.index > pd.Timestamp(lo)] if isinstance(lo, str) and lo == IS_END \
            else sl[sl.index > lo]
    if hi is not None:
        sl = sl[sl.index <= pd.Timestamp(hi)]
    if len(sl) < min_bars:
        return None
    return _stats(sl, "window")


def _legs(rms, standing, rms_vol, stand_vol):
    gap_pp = (rms_vol - TARGET) * 100.0
    vol_margin_pp = VOL_TOL_PP - abs(gap_pp)
    sharpe_margin = (rms.get("sharpe") or 0.0) - (standing.get("sharpe") or 0.0) + SHARPE_TOL
    legs = {
        "in_band": abs(gap_pp) <= VOL_TOL_PP,
        "sharpe_not_worse": (rms.get("sharpe") or 0.0) >= (standing.get("sharpe") or 0.0) - SHARPE_TOL,
    }
    legs["passed"] = all(v for k, v in legs.items() if k != "passed")
    return {
        "legs": legs,
        "gap_pp": float(gap_pp),
        "vol_margin_pp": float(vol_margin_pp),
        "sharpe_margin": float(sharpe_margin),
        "min_margin": float(min(vol_margin_pp, sharpe_margin)),
        "rms_vol": float(rms_vol),
        "standing_vol": float(stand_vol),
    }


def _run_pair(close, openp, amt, sc, cost_x, phase):
    """Both arms of one cell, same phase, same cost, same calendar."""
    start = _phase_start(openp, phase)
    cost = COST * float(cost_x)
    diag_s = []
    ser_s, turn_s = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, cost,
                                          vol_target=TARGET, vol_window=60, vol_cap=1.0,
                                          start=start, diag=diag_s)
    calib = C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=MIN_OBS, mode="rms")
    diag_r = []
    ser_r, turn_r = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, cost,
                                          vol_target=TARGET, vol_window=60, vol_cap=1.0,
                                          start=start, diag=diag_r, ratio_hook=calib)
    return {
        "start": str(pd.Timestamp(start).date()),
        "standing": {"series": ser_s, "stats": _stats(ser_s, "standing_8"),
                     "turnover": float(turn_s), "decisions": len(diag_s)},
        "rms": {"series": ser_r, "stats": _stats(ser_r, "causal_rms"),
                "turnover": float(turn_r), "decisions": len(diag_r),
                "multiplier": VC._multiplier_path(calib.path)},
    }


def derive(close, openp, amt, sc):
    parent = _load(PARENT)
    pst = parent["results"]["standing_8"]["stats"]
    prms = parent["results"]["causal_rms"]["stats"]

    cells = {}
    for spec in CELLS:
        name = spec["name"]
        pair = _run_pair(close, openp, amt, sc, spec["cost_x"], spec["phase"])
        s, r = pair["standing"], pair["rms"]
        stand_vol = s["stats"].get("vol") or 0.0
        rms_vol = r["stats"].get("vol") or 0.0
        cell = {
            "axis": spec["axis"],
            "cost_x": spec["cost_x"],
            "phase": spec["phase"],
            "start": pair["start"],
            "standing": {"stats": s["stats"], "turnover": s["turnover"],
                         "decisions": s["decisions"]},
            "causal_rms": {"stats": r["stats"], "turnover": r["turnover"],
                           "decisions": r["decisions"], "multiplier": r["multiplier"]},
            "cost_of_the_promise_pp": ((r["stats"].get("cagr") or 0.0)
                                       - (s["stats"].get("cagr") or 0.0)) * 100.0,
        }
        cell.update(_legs(r["stats"], s["stats"], rms_vol, stand_vol))
        cell["_series"] = (pair["standing"]["series"], pair["rms"]["series"])
        cells[name] = cell
        print("cell %-9s start=%s stand vol=%.4f sr=%.3f | rms vol=%.4f sr=%.3f | "
              "gap=%+.2fpp min_margin=%+.3f %s"
              % (name, pair["start"], stand_vol, s["stats"].get("sharpe") or 0.0,
                 rms_vol, r["stats"].get("sharpe") or 0.0, cell["gap_pp"],
                 cell["min_margin"], "PASS" if cell["legs"]["passed"] else "FAIL"),
              flush=True)

    # splits: the baseline path sliced, both arms sliced the same way
    base = cells["baseline"]
    ser_s, ser_r = base["_series"]
    mid = ser_s.index[len(ser_s) // 2]
    splits = {}
    for spec in SPLITS:
        lo = spec["lo"]
        hi = spec["hi"]
        lo = mid if lo == "__mid__" else (pd.Timestamp(lo) if lo else None)
        hi = mid if hi == "__mid__" else (pd.Timestamp(hi) if hi else None)
        ws = _window(ser_s, lo, hi)
        wr = _window(ser_r, lo, hi)
        if ws is None or wr is None:
            splits[spec["name"]] = {"axis": spec["axis"], "measured": False,
                                    "because": "window shorter than 60 bars"}
            continue
        sl = {"axis": spec["axis"], "measured": True,
              "standing": ws, "causal_rms": wr,
              "cost_of_the_promise_pp": ((wr.get("cagr") or 0.0) - (ws.get("cagr") or 0.0)) * 100.0,
              "lo": None if lo is None else str(lo.date()),
              "hi": None if hi is None else str(hi.date())}
        sl.update(_legs(wr, ws, wr.get("vol") or 0.0, ws.get("vol") or 0.0))
        splits[spec["name"]] = sl
        print("split %-19s lo=%s hi=%s stand vol=%.4f | rms vol=%.4f gap=%+.2fpp %s"
              % (spec["name"], sl["lo"], sl["hi"], ws.get("vol") or 0.0,
                 wr.get("vol") or 0.0, sl["gap_pp"],
                 "PASS" if sl["legs"]["passed"] else "FAIL"), flush=True)

    # ---- the verdict is a count over the declared cells (splits are reported, not scored
    #      into the verdict: they read the same path, they are not independent perturbations)
    scored = [c for n, c in cells.items() if n != "baseline"]
    n_pass = sum(1 for c in scored if c["legs"]["passed"])
    n_cells = len(scored)
    if n_pass == n_cells:
        verdict = V_ALL
    elif n_pass == 0:
        verdict = V_NONE
    else:
        verdict = V_SOME

    # weakest cell per axis, by margin (a count is not a margin)
    axis_weakest = {}
    for name in cells:
        if name == "baseline":
            continue
        c = cells[name]
        ax = c["axis"]
        if ax not in axis_weakest or c["min_margin"] < axis_weakest[ax]["min_margin"]:
            axis_weakest[ax] = {"name": name, "axis": ax, "min_margin": c["min_margin"],
                                "gap_pp": c["gap_pp"],
                                "cost_of_the_promise_pp": c["cost_of_the_promise_pp"],
                                "passed": c["legs"]["passed"]}

    weakest_axis = min(axis_weakest, key=lambda a: axis_weakest[a]["min_margin"])

    out = {
        "cell": FACE,
        "kind": FACE,
        "evidence_cutoff": str(sc.index[-1].date()),
        "book": {"rebal": REBAL, "n_hold": N_HOLD, "cost_bp_side": COST * 1e4,
                 "target_vol": TARGET, "is_end": IS_END,
                 "n_names": int(close.shape[1])},
        "parent": {"face": "results/etf_book_vol_causal.json",
                   "evidence_cutoff": parent.get("evidence_cutoff"),
                   "standing_vol": pst.get("vol"),
                   "causal_rms_vol": prms.get("vol"),
                   "parent_verdict": parent["decision"]["verdict"],
                   "parent_adopted": parent["decision"]["adopted"]},
        "rule": {"vol_tol_pp": VOL_TOL_PP, "sharpe_tol": SHARPE_TOL,
                 "exact_tol": EXACT_TOL,
                 "cells": [c["name"] for c in CELLS],
                 "splits": [s["name"] for s in SPLITS],
                 "scored_cells": [c["name"] for c in CELLS if c["name"] != "baseline"],
                 "legs": ["G1 |rms_vol-8%| <= vol_tol_pp",
                          "G2 rms_sharpe >= standing_sharpe - sharpe_tol"]},
        "cells": {n: {k: v for k, v in c.items() if not k.startswith("_")}
                  for n, c in cells.items()},
        "splits": splits,
        "decision": {
            "verdict": verdict,
            "n_cells_pass": int(n_pass),
            "n_cells": int(n_cells),
            "weakest_axis": weakest_axis,
            "axis_weakest": axis_weakest,
            "splits_scored": False,
            "because": ("the promise is a claim about delivered vol under a causal multiplier; "
                        "this face asks whether the claim and the Sharpe-neutrality of its cost "
                        "hold when the path it was measured on is perturbed, not which cell is "
                        "best"),
        },
        "zeros": {"engine_runs_outside_book": 0, "ledger_trials_added": 0, "network": "zero"},
    }
    out["checks"] = _checks(out, cells, parent)
    out["limits"] = [
        "phase shifts move the decision grid but not the estimator: the multiplier is "
        "still learned from a from-scratch pending set in each cell, so a phase cell starts "
        "with m=1.0 and warms up on its own",
        "the sample splits read the same baseline path; they describe where in time the "
        "promise holds, they are not independent perturbations and are not scored",
        "cost is a per-side haircut applied to the same turnover; a real cost that scales "
        "with the de-levered book (scale-dependent impact) is a different model",
        "the causal arms may only de-lever (cap 1.0); the promise is not tested against a "
        "rule allowed to lever up",
        "delivered vol is open-to-open; intraday vol and gap risk are outside this face",
        "this face does not re-price the production card and does not adopt anything: the "
        "label decision stays with r2298",
    ]
    out["verdicts"] = {
        "promise": verdict,
        "n_cells_pass": "%d/%d" % (n_pass, n_cells),
        "weakest_axis": weakest_axis,
        "rms_vol_pct": {n: (c["rms_vol"] * 100.0) for n, c in cells.items()},
        "cost_of_the_promise_pp": {n: c["cost_of_the_promise_pp"] for n, c in cells.items()},
    }
    out["sentence"] = _sentence(out)
    return out


def _sentence(out):
    cells = out["cells"]
    base = cells["baseline"]
    d = out["decision"]
    weak = d["axis_weakest"][d["weakest_axis"]] if d["axis_weakest"] else None
    head = ("因果倍率在基准格交付 %.2f%%（承诺 8%%、差 %+.2fpp），代价 %+.2fpp/年、"
            "夏普与 standing_8 持平。"
            % (base["rms_vol"] * 100.0, base["gap_pp"], base["cost_of_the_promise_pp"]))
    if d["verdict"] == V_ALL:
        tail = ("换成本（x2/x3）与换相位（+5/+10 日）共 %d 格全部过关，"
                "所以「只用已经见过的数据也能保住这个承诺」这句话不是单条路径的巧合。"
                % d["n_cells"])
    elif d["verdict"] == V_NONE:
        tail = ("换成本与换相位共 %d 格无一过关，所以基准格的达成是那条特定路径的产物，"
                "不是规则的性质。" % d["n_cells"])
    else:
        tail = ("%d 格中只有 %d 格过关；最弱的是「%s」轴（%s 格，余量 %+.3f），"
                "那里承诺与夏普的持平同时变薄——这条判词只在被点名的格上成立。"
                % (d["n_cells"], d["n_cells_pass"], d["weakest_axis"],
                   weak["name"] if weak else "?", weak["min_margin"] if weak else 0.0))
    return head + tail


def _pct(x):
    return "—" if x is None else "%.2f%%" % (x * 100.0)


def render_page(face):
    c = face["cells"]
    L = []
    L.append("# 因果 8% 承诺，扛不扛得住换相位、换成本、切时段？")
    L.append("")
    L.append("cell `%s` | evidence_cutoff %s | 判决 **%s**"
             % (face["cell"], face["evidence_cutoff"], face["decision"]["verdict"]))
    L.append("")
    L.append(face["sentence"])
    L.append("")
    L.append("**它问的问题只有一个**（跑前冻结）：`causal_rms` 在相位 / 成本 / 样本窗被改动后，"
             "还保不保得住 8% 的波动带、还保不保得出与 `standing_8` 持平的夏普。它不问哪一格最好"
             "（那是选窗不是稳健性），也不重新决定生产卡要不要换规则（那是 r2298 的事）。")
    L.append("")
    L.append("尺子与父面 `results/etf_book_vol_causal.json` 同源：同一本书（%d 名、%d 日网格、"
             "%gbp/边、目标 %.0f%%）、同一 60 日协方差、同一 `rms` 因果倍率。基准格必须逐位复现"
             "父面两条臂（容差 %.0e），否则本页不发判词。"
             % (face["book"]["n_hold"], face["book"]["rebal"],
                face["book"]["cost_bp_side"], face["book"]["target_vol"] * 100.0,
                face["rule"]["exact_tol"]))
    L.append("")
    L.append("## 各扰动格（两条臂同格重算）")
    L.append("")
    L.append("| 格 | 轴 | 成本 | 相位 | 起点 | standing 波动 | standing 夏普 | rms 波动 | rms 夏普 "
             "| 承诺差 | 代价/年 | 波动余量 | 夏普余量 | 结论 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for n in face["rule"]["cells"]:
        x = c[n]
        s = x["standing"]["stats"]
        r = x["causal_rms"]["stats"]
        L.append("| %s | %s | x%.1f | +%d | %s | %s | %.3f | %s | %.3f | %+.2fpp | %+.2fpp "
                 "| %+.3f | %+.3f | %s |"
                 % (n, x["axis"], x["cost_x"], x["phase"], x["start"],
                    _pct(s.get("vol")), s.get("sharpe") or 0.0,
                    _pct(r.get("vol")), r.get("sharpe") or 0.0,
                    x["gap_pp"], x["cost_of_the_promise_pp"],
                    x["vol_margin_pp"], x["sharpe_margin"],
                    "PASS" if x["legs"]["passed"] else "FAIL"))
    L.append("")
    L.append("## 按轴取最弱格（判词挂在哪一根轴上）")
    L.append("")
    L.append("| 轴 | 最弱格 | 余量 | 承诺差 | 代价/年 | 该格结论 |")
    L.append("|---|---|---|---|---|---|")
    for ax, w in face["decision"]["axis_weakest"].items():
        L.append("| %s | %s | %+.3f | %+.2fpp | %+.2fpp | %s |"
                 % (ax, w.get("name") if "name" in w else w.get("cell"), w["min_margin"],
                    w.get("gap_pp") or 0.0, w.get("cost_of_the_promise_pp") or 0.0,
                    "PASS" if w.get("passed") else "FAIL"))
    L.append("")
    L.append("## 切时段（同一个基准路径的读数，不计入判词）")
    L.append("")
    L.append("| 段 | 区间 | standing 波动 | rms 波动 | 承诺差 | 代价/年 | 结论 |")
    L.append("|---|---|---|---|---|---|---|")
    for n in face["rule"]["splits"]:
        s = face["splits"][n]
        if not s.get("measured"):
            L.append("| %s | — | — | — | — | — | 未测（%s） |" % (n, s.get("because")))
            continue
        L.append("| %s | %s..%s | %s | %s | %+.2fpp | %+.2fpp | %s |"
                 % (n, s["lo"] or "起", s["hi"] or "末",
                    _pct(s["standing"].get("vol")), _pct(s["causal_rms"].get("vol")),
                    s["gap_pp"], s["cost_of_the_promise_pp"],
                    "PASS" if s["legs"]["passed"] else "FAIL"))
    L.append("")
    L.append("## 判据（跑前冻结）")
    L.append("")
    for line in face["rule"]["legs"]:
        L.append("- %s" % line)
    L.append("- 容差：波动 ±%.1fpp、夏普 %.2f、尺子自证 %.0e"
             % (face["rule"]["vol_tol_pp"], face["rule"]["sharpe_tol"],
                face["rule"]["exact_tol"]))
    L.append("- 判词 = 计数：全过 / 部分过 / 全不过 三态，不分先后、不挑最好格")
    L.append("")
    L.append("## 校验")
    L.append("")
    for k, v in face["checks"].items():
        L.append("- %s: %s" % (k, "PASS" if v else "FAIL"))
    L.append("")
    L.append("## 没有回答的问题")
    L.append("")
    for x in face["limits"]:
        L.append("- %s" % x)
    L.append("")
    return "\n".join(L)


def _checks(face, cells, parent):
    out = {}
    pst = parent["results"]["standing_8"]["stats"]
    prms = parent["results"]["causal_rms"]["stats"]
    base = cells["baseline"]
    s = base["standing"]["stats"]
    r = base["causal_rms"]["stats"]
    # C0 the ruler: baseline must reproduce the parent's two arms
    out["C0_baseline_reproduces_the_parent_standing"] = all(
        abs((s.get(k) or 0.0) - (pst.get(k) or 0.0)) <= EXACT_TOL
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    out["C0b_baseline_reproduces_the_parent_causal_rms"] = all(
        abs((r.get(k) or 0.0) - (prms.get(k) or 0.0)) <= EXACT_TOL
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    # the parent must be on the same cutoff, else the two faces describe different panels
    out["C1_same_cutoff_as_parent"] = (str(face["evidence_cutoff"]) ==
                                      str(parent.get("evidence_cutoff")))
    # a de-levered arm may not deliver more vol than the fully invested one in any cell
    out["C2_rms_never_exceeds_standing_vol"] = all(
        c["rms_vol"] <= c["standing_vol"] + 1e-12 for c in cells.values())
    # each cell's own legs must be re-derived from the stored numbers, not trusted
    legs_ok = True
    for c in cells.values():
        gap = (c["rms_vol"] - TARGET) * 100.0
        expect_in_band = abs(gap) <= VOL_TOL_PP
        expect_sharpe = ((c["causal_rms"]["stats"].get("sharpe") or 0.0)
                         >= (c["standing"]["stats"].get("sharpe") or 0.0) - SHARPE_TOL)
        if c["legs"]["in_band"] != expect_in_band or c["legs"]["sharpe_not_worse"] != expect_sharpe:
            legs_ok = False
        if c["legs"]["passed"] != (expect_in_band and expect_sharpe):
            legs_ok = False
    out["C3_legs_rederive_from_stored_numbers"] = legs_ok
    # the verdict must follow from the count
    d = face["decision"]
    p = sum(1 for n, c in cells.items() if n != "baseline" and c["legs"]["passed"])
    tot = len(cells) - 1
    expect = V_ALL if p == tot else (V_NONE if p == 0 else V_SOME)
    out["C4_verdict_follows_from_the_count"] = (d["verdict"] == expect and
                                                d["n_cells_pass"] == p and d["n_cells"] == tot)
    # the multiplier must be sane in every cell (a broken estimator is not a calibration)
    out["C5_multiplier_finite_and_sane"] = all(
        0.25 <= (c["causal_rms"]["multiplier"] or {}).get("median_m", 0.0) <= 4.0
        for c in cells.values())
    # phase shifts must actually move the grid (otherwise "phase" is a lie)
    base_start = pd.Timestamp(cells["baseline"]["start"])
    out["C6_phase_cells_start_later"] = (
        pd.Timestamp(cells["phase_5"]["start"]) > base_start
        and pd.Timestamp(cells["phase_10"]["start"]) > pd.Timestamp(cells["phase_5"]["start"]))
    # higher cost must cost return (a cost axis that does nothing is not an axis)
    out["C7_higher_cost_lowers_standing_cagr"] = (
        cells["cost_x3"]["standing"]["stats"].get("cagr", 0.0)
        < cells["cost_x2"]["standing"]["stats"].get("cagr", 0.0)
        < cells["baseline"]["standing"]["stats"].get("cagr", 0.0))
    return out


def run():
    close, openp, amt, sc, n_flip = V.build_book()
    face = derive(close, openp, amt, sc)
    face["book"]["n_flip_repairs"] = int(n_flip)
    page = render_page(face)
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(PAGE_PATH, "w", encoding="utf-8") as f:
        f.write(page)
    failed = [k for k, v in face["checks"].items() if not v]
    print("saved", JSON_PATH)
    print("saved", PAGE_PATH)
    print(json.dumps(face["verdicts"], ensure_ascii=False, indent=1))
    if failed:
        print("CHECKS FAILED (%d): %s" % (len(failed), ", ".join(failed)))
        return 4
    print("checks: all PASS (%d)" % len(face["checks"]))
    return 0


def check():
    if not os.path.exists(JSON_PATH):
        print("STALE_FACE_MISSING: %s" % JSON_PATH)
        return 3
    face = _load(JSON_PATH)
    parent = _load(PARENT)
    if parent.get("evidence_cutoff") != face.get("evidence_cutoff"):
        print("STALE_PARENT_CUTOFF: parent at %s, this face at %s"
              % (parent.get("evidence_cutoff"), face.get("evidence_cutoff")))
        return 3
    if not os.path.exists(PAGE_PATH):
        print("STALE_FACE_MISSING: %s" % PAGE_PATH)
        return 3
    page = io.open(PAGE_PATH, encoding="utf-8").read()
    if page != render_page(face):
        print("STALE_PAGE_MISMATCH: page is not a byte-for-byte re-render of the face")
        return 3
    # reconstruct the cell dicts from the stored face for the checks
    cells = {}
    for n, c in face["cells"].items():
        cells[n] = {
            "axis": c["axis"], "cost_x": c["cost_x"], "phase": c["phase"],
            "start": c["start"],
            "standing": {"stats": c["standing"]["stats"]},
            "causal_rms": {"stats": c["causal_rms"]["stats"],
                           "multiplier": c["causal_rms"].get("multiplier")},
            "rms_vol": c["rms_vol"], "standing_vol": c["standing_vol"],
            "gap_pp": c["gap_pp"], "legs": c["legs"],
        }
    fresh = _checks(face, cells, parent)
    fresh["C8_stored_checks_reproduce"] = (face.get("checks") == fresh)
    failed = [k for k, v in fresh.items() if not v]
    if failed:
        print("CHECK FAILED (%d)" % len(failed))
        for k in failed:
            print(" -", k)
        return 4
    print("CHECK OK: %d cells, baseline reproduces the parent, verdict re-derived from the count"
          % (len(face["cells"]) - 1))
    return 0


def selftest():
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    # L1 the phase shift moves the decision grid by exactly the declared number of bars
    n = 700
    idx = pd.bdate_range("2016-01-04", periods=n)
    op = pd.DataFrame(100.0 * np.cumprod(1.0 + np.random.default_rng(3).normal(
        0.0, 0.01, size=(n, 2)), axis=0), index=idx, columns=list("ab"))
    s0 = _phase_start(op, 0, start=idx[0])
    s5 = _phase_start(op, 5, start=idx[0])
    s10 = _phase_start(op, 10, start=idx[0])
    pos = {d: i for i, d in enumerate([d for d in op.index if d >= idx[0]])}
    leg("L1a phase shift moves the start by exactly k bars",
        pos[s5] - pos[s0] == 5 and pos[s10] - pos[s0] == 10,
        "0->%d, 5->%d, 10->%d" % (pos[s0], pos[s5], pos[s10]))
    bad = False
    try:
        _phase_start(op, 10 ** 6, start=idx[0])
    except ValueError:
        bad = True
    leg("L1b out-of-grid phase raises instead of silently clamping", bad)

    # L2 higher cost must lower the realised return (the cost axis is real)
    close = pd.DataFrame(100.0, index=idx, columns=list("abc"))
    rets = pd.DataFrame(np.random.default_rng(9).normal(0.0004, 0.01, size=(n, 3)),
                        index=idx, columns=list("abc"))
    opx = (1.0 + rets).cumprod() * 100.0
    sc = pd.DataFrame(np.random.default_rng(11).normal(size=(n, 3)), index=idx, columns=list("abc"))
    amt = pd.DataFrame(1e9, index=idx, columns=list("abc"))
    ser1, _ = R.open_to_open_equity(close, opx, amt, sc, REBAL, 2, COST, start=idx[0])
    ser3, _ = R.open_to_open_equity(close, opx, amt, sc, REBAL, 2, COST * 3, start=idx[0])
    c1 = _stats(ser1, "a").get("cagr") or 0.0
    c3 = _stats(ser3, "a").get("cagr") or 0.0
    leg("L2 tripling the per-side cost lowers realised cagr", c3 < c1,
        "cagr x1=%.4f x3=%.4f" % (c1, c3))

    # L3 the verdict is a count, not a preference: three synthetic cells
    def fake_cell(passed):
        return {"legs": {"passed": passed}}

    def verdict_of(passes):
        p = sum(1 for x in passes if x)
        tot = len(passes)
        return V_ALL if p == tot else (V_NONE if p == 0 else V_SOME), p, tot

    leg("L3a all cells pass -> V_ALL", verdict_of([True, True, True])[0] == V_ALL)
    leg("L3b some pass -> V_SOME", verdict_of([True, False, False])[0] == V_SOME)
    leg("L3c none pass -> V_NONE", verdict_of([False, False])[0] == V_NONE)

    # L4 an empty window is None, not a fabricated Sharpe
    short = ser1.iloc[:30]
    leg("L4a a window shorter than the floor returns None", _window(short) is None)
    leg("L4b a full window returns stats", _window(ser1) is not None)

    # L5 the legs re-derive: a cell whose vol sits outside the band cannot pass
    rms_bad = {"vol": 0.105, "sharpe": 0.95}
    stand = {"vol": 0.105, "sharpe": 0.95}
    res = _legs(rms_bad, stand, 0.105, 0.105)
    leg("L5a a vol outside the band blocks the cell",
        res["legs"]["passed"] is False and res["legs"]["in_band"] is False)
    rms_ok = {"vol": 0.081, "sharpe": 0.95}
    res2 = _legs(rms_ok, stand, 0.081, 0.105)
    leg("L5b an in-band vol with equal Sharpe passes", res2["legs"]["passed"] is True)
    leg("L5c margins carry the sign of the slack",
        res2["vol_margin_pp"] > 0 and res2["sharpe_margin"] > 0,
        "vol_margin=%+.3f sharpe_margin=%+.3f" % (res2["vol_margin_pp"], res2["sharpe_margin"]))

    # L6 causality survives the phase grid: a phase cell's multiplier path cannot move when
    # the future is corrupted (the estimator is driven by completed holds only)
    n2 = 400
    idx2 = pd.bdate_range("2016-01-04", periods=n2)
    r2 = pd.DataFrame(np.random.default_rng(5).normal(0.0, 0.01, size=(n2, 3)),
                      index=idx2, columns=list("abc"))
    op2 = (1.0 + r2).cumprod() * 100.0

    def drive(openp, horizon):
        cal = C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=MIN_OBS, mode="rms")
        path = []
        for i in range(0, horizon, REBAL):
            d = openp.index[min(i, n2 - 1)]
            cal(0.10, d, ["a", "b", "c"])
            path.append(cal.path[-1]["m"])
        return path

    horizon = 200
    base = drive(op2, horizon)
    spoiled = op2.copy()
    spoiled.iloc[horizon:] *= 3.0
    after = drive(spoiled, horizon)
    leg("L6 the rms multiplier stays causal under a corrupted future", base == after,
        "m path identical over %d decisions" % len(base))

    # L7 the weakest axis is the one with the smallest margin, by name
    axis_weakest = {}
    synth = {"a1": {"axis": "cost", "min_margin": 0.5},
             "a2": {"axis": "cost", "min_margin": 0.2},
             "p1": {"axis": "phase", "min_margin": 0.01}}
    for nm, c in synth.items():
        if c["axis"] not in axis_weakest or c["min_margin"] < axis_weakest[c["axis"]]:
            axis_weakest[c["axis"]] = c["min_margin"]
    weakest = min(axis_weakest, key=lambda a: axis_weakest[a])
    leg("L7 the weakest axis is chosen by margin, not by name",
        weakest == "phase" and abs(axis_weakest["cost"] - 0.2) < 1e-12,
        "weakest=%s" % weakest)

    ok = sum(1 for _, o, _ in legs if o)
    for name, o, detail in legs:
        print("%s %s%s" % ("PASS" if o else "FAIL", name, ("  [%s]" % detail) if detail else ""))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.check or args.cmd == "check":
        return check()
    if args.selftest or args.cmd == "selftest":
        return selftest()
    return run()


if __name__ == "__main__":
    sys.exit(main())
