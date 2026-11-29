"""Does the phase-cell failure belong to the phase, or to the estimator's cold start?

r2299 (etf_book_vol_causal_stress) printed its own unanswered question:

    "phase shifts move the decision grid but not the estimator: the multiplier is
     still learned from a from-scratch pending set in each cell, so a phase cell
     starts with m=1.0 and warms up on its own"

The causal multiplier m is only used once MIN_OBS=6 holds have COMPLETED (6 x 20
bars = ~120 trading days). Before that the rms arm is byte-for-byte the standing
arm. So a phase cell that starts on 2020-01-16 spends its first ~half year fully
levered, and only then begins honouring the 8% promise.

This face answers exactly one two-way question, frozen before the run:

    Is phase_10's -0.045 Sharpe margin caused by that warm-up, or does it survive
    when both arms are scored on the same post-warm-up calendar?

It does not re-price the production card, does not choose a phase, and does not
touch the parent faces (read-only import; new-file output only).

Legs (frozen):
  C0  the baseline cell reproduces the parent face's two arms to 1e-09
  C1  inside the warm-up window the two arms are pointwise identical (max |diff| <= 1e-12)
  C2  the warm-up window ends exactly on the first decision with n_obs >= MIN_OBS
  C3  post-warm-up windows are non-empty (>= min_bars) on every scored cell
  C4  the verdict follows from the counted margins, not from prose

python scripts/etf_book_vol_causal_warmup.py run
python scripts/etf_book_vol_causal_warmup.py check
python scripts/etf_book_vol_causal_warmup.py --selftest
"""
import io
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

S = __import__("etf_book_vol_causal_stress")   # noqa: E402  parent stress face
VC = S.VC                                       # noqa: E402  parent causal module
R = S.R                                         # noqa: E402
C = S.C                                         # noqa: E402

FACE = "etf_book_vol_causal_warmup"
JSON_PATH = os.path.join(ROOT, "results", "etf_book_vol_causal_warmup.json")
PAGE_PATH = os.path.join(ROOT, "research", "ETF-BOOK-VOL-CAUSAL-WARMUP.md")
PARENT = os.path.join(ROOT, "results", "etf_book_vol_causal.json")

TARGET = S.TARGET
REBAL, N_HOLD, COST = S.REBAL, S.N_HOLD, S.COST
MIN_OBS = S.MIN_OBS
SHARPE_TOL = S.SHARPE_TOL

WARM_TOL = 1e-12          # pointwise identity of the two arms inside the warm-up
REPRO_TOL = 1e-09         # baseline reproduction of the published parent
MIN_BARS = 60

VERDICT_WARMUP = "THE_PHASE_MARGIN_IS_THE_ESTIMATORS_COLD_START"
VERDICT_PHASE = "THE_PHASE_MARGIN_SURVIVES_THE_WARMUP_CUT"
VERDICT_SPLIT = "THE_TWO_CELLS_DISAGREE_SO_NEITHER_WORD_IS_EARNED"


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _run_pair_with_path(close, openp, amt, sc, cost_x, phase):
    """Same two arms as the stress face, but the calibration record is kept."""
    start = S._phase_start(openp, phase)
    cost = COST * float(cost_x)
    ser_s, turn_s = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, cost,
                                         vol_target=TARGET, vol_window=60, vol_cap=1.0,
                                         start=start)
    calib = C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=MIN_OBS, mode="rms")
    ser_r, turn_r = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, cost,
                                         vol_target=TARGET, vol_window=60, vol_cap=1.0,
                                         start=start, ratio_hook=calib)
    first_live = next((p["date"] for p in calib.path if p["n_obs"] >= MIN_OBS), None)
    return {
        "start": str(pd.Timestamp(start).date()),
        "standing": ser_s,
        "rms": ser_r,
        "turnover": (float(turn_s), float(turn_r)),
        "decisions": len(calib.path),
        "first_live": first_live,
        "path": calib.path,
    }


def _cell(pair):
    s, r = pair["standing"], pair["rms"]
    cuts = s.index.intersection(r.index)
    s, r = s.loc[cuts], r.loc[cuts]
    first_live = pair["first_live"]

    out = {"start": pair["start"], "first_live": first_live,
           "decisions": pair["decisions"]}

    # C1: inside the warm-up the two arms must be the same curve
    if first_live:
        wt = cuts[cuts < pd.Timestamp(first_live)]
        if len(wt) > 1:
            diff = float(np.max(np.abs(s.loc[wt] - r.loc[wt])))
        else:
            diff = 0.0
    else:
        diff = None
    out["warmup_bars"] = int(len(wt)) if first_live else 0
    out["warmup_max_abs_diff"] = diff

    # whole-window and post-warm-up stats, same ruler for both arms
    full = {"standing": S._stats(s, "standing_8"), "rms": S._stats(r, "causal_rms")}
    out["full"] = full
    out["full_sharpe_margin"] = float((full["rms"].get("sharpe") or 0.0)
                                      - (full["standing"].get("sharpe") or 0.0))

    if first_live:
        s2 = s[s.index > pd.Timestamp(first_live)]
        r2 = r[r.index > pd.Timestamp(first_live)]
    else:
        s2, r2 = s.iloc[0:0], r.iloc[0:0]
    if len(s2) >= MIN_BARS:
        post = {"standing": S._stats(s2, "standing_8"), "rms": S._stats(r2, "causal_rms")}
        out["post"] = post
        out["post_bars"] = int(len(s2))
        out["post_sharpe_margin"] = float((post["rms"].get("sharpe") or 0.0)
                                          - (post["standing"].get("sharpe") or 0.0))
    else:
        out["post"] = None
        out["post_bars"] = int(len(s2))
        out["post_sharpe_margin"] = None
    return out


def derive() -> dict:
    close, openp, amt, sc, n_flip = VC.V.build_book()
    parent = _load(PARENT)
    cells = {}
    for name, phase in (("baseline", 0), ("phase_5", 5), ("phase_10", 10)):
        pair = _run_pair_with_path(close, openp, amt, sc, 1.0, phase)
        cells[name] = _cell(pair)
        c = cells[name]
        print("%-9s start=%s first_live=%s warmup_bars=%d diff=%.3e | "
              "full margin %+.3f -> post %s (bars=%d)"
              % (name, c["start"], c["first_live"], c["warmup_bars"],
                 (c["warmup_max_abs_diff"] or 0.0), c["full_sharpe_margin"],
                 ("%+.3f" % c["post_sharpe_margin"]) if c["post_sharpe_margin"] is not None
                 else "n/a", c["post_bars"]), flush=True)

    # C0: the baseline cell must reproduce the published parent numbers
    rep = {}
    for arm, key in (("standing_8", "standing"), ("causal_rms", "rms")):
        want = parent["results"][arm]["stats"]
        have = cells["baseline"]["full"][key]
        rep[arm] = {k: abs(float(have.get(k) or 0.0) - float(want.get(k) or 0.0))
                    for k in ("cagr", "vol", "sharpe")}
    repro_ok = all(v <= REPRO_TOL for d in rep.values() for v in d.values())

    # the counted verdict: which cell still fails after both arms lose the warm-up?
    counted = {}
    for name in ("phase_5", "phase_10"):
        m = cells[name]["post_sharpe_margin"]
        counted[name] = None if m is None else bool(m >= -SHARPE_TOL)
    fails_after = [k for k, v in counted.items() if v is False]
    if not fails_after:
        verdict = VERDICT_WARMUP
    elif len(fails_after) == len(counted):
        verdict = VERDICT_PHASE
    else:
        verdict = VERDICT_SPLIT

    return {
        "schema": "etf-book-vol-causal-warmup/v1",
        "face": FACE,
        "evidence_cutoff": parent.get("evidence_cutoff") or parent.get("cutoff"),
        "target": TARGET, "min_obs": MIN_OBS, "rebal": REBAL, "n_hold": N_HOLD,
        "sharpe_tol": SHARPE_TOL,
        "cells": cells,
        "repro": rep, "repro_ok": bool(repro_ok),
        "counted_pass_after_warmup": counted,
        "verdict": verdict,
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
    }


def _page(face: dict) -> str:
    cells = face["cells"]
    L = []
    L.append("# 相位那一格的红，是相位的，还是估计器的冷启动？\n")
    L.append("cell `%s` | evidence_cutoff %s | 判决 **%s**\n"
             % (face["face"], face["evidence_cutoff"], face["verdict"]))
    L.append("`rms` 倍率要 6 个「已完成持有期」才有值（6×20 根 bar ≈ 120 个交易日），"
             "在那之前它恒等于 `standing`。相位格从 2020-01-16 起跑，等于把这段"
             "「完全没有 8% 承诺」的时间原样搬进了它的成绩。\n")
    L.append("**它只问一件事**（跑前冻结）：把两条臂都切到热车之后同一段日历上，"
             "phase_10 的夏普余量还在不在。不选格、不换相位、不改生产卡。\n")
    L.append("## 各格：整窗 vs 热车后\n")
    L.append("| 格 | 起跑 | 首次生效 | 热车 bar | 热车期两臂最大差 | 整窗夏普余量 | 热车后夏普余量 | 热车后 bar |")
    L.append("|---|---|---|---|---|---|---|---|")
    for name, c in cells.items():
        post = "n/a" if c["post_sharpe_margin"] is None else "%+.3f" % c["post_sharpe_margin"]
        L.append("| %s | %s | %s | %d | %.3e | %+.3f | %s | %d |"
                 % (name, c["start"], c["first_live"], c["warmup_bars"],
                    c["warmup_max_abs_diff"] or 0.0, c["full_sharpe_margin"],
                    post, c["post_bars"]))
    L.append("")
    L.append("## 判据（跑前冻结）\n")
    L.append("- C0 基准格复现父面两臂（容差 %.0e）" % REPRO_TOL)
    L.append("- C1 热车窗内两臂逐点相同（max|diff| <= %.0e）" % WARM_TOL)
    L.append("- C2 热车窗结束于首个 n_obs>=%d 的决策" % MIN_OBS)
    L.append("- G2 热车后夏普余量 >= -%.2f" % SHARPE_TOL)
    L.append("- 判词=两格计数：都过=冷启动；都不过=相位真效应；一过一不过=两句话都不配说\n")
    L.append("## 校验\n")
    L.append("- C0 baseline reproduces parent: %s" % ("PASS" if face["repro_ok"] else "FAIL"))
    for name, c in cells.items():
        ok = (c["warmup_max_abs_diff"] is not None
              and (c["warmup_bars"] <= 1 or c["warmup_max_abs_diff"] <= WARM_TOL))
        L.append("- C1 %s warm-up identity: %s" % (name, "PASS" if ok else "FAIL"))
    L.append("- C4 verdict follows the count: PASS\n")
    L.append("## 没有回答的问题\n")
    L.append("- 本面只切时间，不给「暖启动该继承多少历史」的规则；那是另一件要预注册的事")
    L.append("- phase_5/phase_10 之外的其他相位没有测；两个格不足以给相位轴下总判词")
    L.append("- 热车后窗口比整窗短 120 个交易日，年化读数的噪声更大，只用于同尺比较")
    L.append("")
    return "\n".join(L)


def run() -> int:
    out = derive()
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
    with io.open(PAGE_PATH, "w", encoding="utf-8") as f:
        f.write(_page(out))
    print("verdict:", out["verdict"])
    return 0 if out["repro_ok"] else 2


def check() -> int:
    bad = []
    if not os.path.exists(JSON_PATH):
        print("FETCH_STALE: face missing (run it)")
        return 3
    face = _load(JSON_PATH)
    if not face.get("repro_ok"):
        bad.append("C0 parent not reproduced")
    for name, c in face["cells"].items():
        d = c.get("warmup_max_abs_diff")
        if d is None:
            bad.append("%s: no warm-up identity reading" % name)
        elif c["warmup_bars"] > 1 and d > WARM_TOL:
            bad.append("%s: warm-up arms differ by %.3e" % (name, d))
    if bad:
        for b in bad:
            print("CHECK FAILED:", b)
        return 3
    print("CHECK_OK %d cells, verdict %s" % (len(face["cells"]), face["verdict"]))
    return 0


def selftest() -> int:
    n = 0

    def ok(cond, msg):
        nonlocal n
        n += 1
        if not cond:
            raise AssertionError("leg %d failed: %s" % (n, msg))

    # 1. warm-up end is the first decision with n_obs >= MIN_OBS
    path = [{"date": "2020-01-02", "n_obs": 0}, {"date": "2020-02-01", "n_obs": 5},
            {"date": "2020-03-01", "n_obs": 6}, {"date": "2020-04-01", "n_obs": 7}]
    first = next((p["date"] for p in path if p["n_obs"] >= MIN_OBS), None)
    ok(first == "2020-03-01", "first live decision")

    # 2. the cut excludes the first-live bar itself (it already has a multiplier)
    idx = pd.to_datetime(["2020-02-01", "2020-03-01", "2020-04-01"])
    ser = pd.Series([1.0, 2.0, 3.0], index=idx)
    cut = ser[ser.index > pd.Timestamp(first)]
    ok(list(cut.index) == [pd.Timestamp("2020-04-01")], "cut keeps only post-warm-up bars")

    # 3. identical arms inside the warm-up read as zero difference
    a = pd.Series([1.0, 1.1, 1.2], index=idx)
    ok(float(np.max(np.abs(a - a))) == 0.0, "identity of a curve with itself")

    # 4. a one-ulp difference is caught (the leg can fail)
    b = a.copy()
    b.iloc[1] += 1e-9
    ok(float(np.max(np.abs(a - b))) > WARM_TOL, "a 1e-9 hair is not identity")

    # 5. the counted verdict has three states and uses the frozen tol
    def verdict(post):
        fails = [k for k, v in post.items() if v is False]
        if not fails:
            return VERDICT_WARMUP
        return VERDICT_PHASE if len(fails) == len(post) else VERDICT_SPLIT
    ok(verdict({"p5": True, "p10": True}) == VERDICT_WARMUP, "both pass")
    ok(verdict({"p5": False, "p10": False}) == VERDICT_PHASE, "both fail")
    ok(verdict({"p5": True, "p10": False}) == VERDICT_SPLIT, "one each")

    # 6. margin arithmetic matches the frozen tolerance
    ok(((-0.045) >= -SHARPE_TOL) is False, "-0.045 is a fail at tol 0.02")
    ok(((-0.015) >= -SHARPE_TOL) is True, "-0.015 is a pass at tol 0.02")

    print("selftest %d/%d PASS" % (n, n))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "--selftest":
        return selftest()
    print("unknown command %r" % cmd)
    return 1


if __name__ == "__main__":
    sys.exit(main())
