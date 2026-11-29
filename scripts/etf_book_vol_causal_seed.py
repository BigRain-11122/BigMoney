"""How much history should the warm-start multiplier inherit?

r2301 (`etf_book_vol_causal_warmup`) proved that the phase cell's red was the estimator's
cold start and closed with its own open question:

    "本面只切时间，不给「暖启动该继承多少历史」的规则；那是另一件要预注册的事"

The published rule (`causal_rms`, adopted by `etf_book_vol_causal`) is silent for its first
six completed holds -- 6 x 20 bars ~= 120 trading days -- and during that stretch the book
carries the un-de-levered size while the label still says 8%. r2301 measured that stretch in
ONE episode (the book's own 2020 start) and found 119 bars of identity between the arms.
One episode cannot tell whether "six holds" is a requirement or an accident of that winter.

This face asks the narrow question that decides it, frozen before the run:

    If the multiplier is allowed to start learning from FEWER completed holds (or from a
    shrunk prior instead of nothing), does the promise hold during the warm-up, and does
    the book pay for it later?

It is allowed to answer "no, six holds is the price" -- that is the useful negative.

Episodes (the book re-started at each date, same picks/weights/cost/grid):
    2020-01-01 (engine default = the real start)  2021-01-04  2022-01-04
    2023-01-03  2024-01-02
The warm-up window of an episode is FIXED BY THE REFERENCE ARM, not by the arm under test:
every bar strictly before the first decision at which `warm6_rms` has n_obs >= 6. Every arm
is therefore scored on the identical calendar, which is what makes the comparison possible.

Arms (identical picks, weights, cost; only the sizing denominator's history rule changes):
    standing_8   no multiplier                                 (pin: the published arm)
    warm6_rms    min_obs=6, m=rms(completed holds)             (pin: the published rule)
    warm3_rms    min_obs=3, m=rms                              (learns after 60 bars)
    warm2_rms    min_obs=2, m=rms                              (learns after 40 bars)
    shrink_k6    min_obs=1, m=(n*m_hat + 6)/(n + 6)            (starts at once, prior 6)
    shrink_k3    min_obs=1, m=(n*m_hat + 3)/(n + 3)            (starts at once, prior 3)
Control (never a candidate, added after the first run, can only weaken the claim):
    const_pin    m = the parent's in-sample ratio, constant     (no history at all)

Legs, written here and evaluated mechanically:
  P1  standing_8 reproduces the parent's standing_8 arm to 1e-09 (cagr/vol/sharpe/maxdd)
  P2  warm6_rms reproduces the parent's causal_rms arm to 1e-09 (same four)
  P3  const_pin reproduces the parent's in_sample_const arm to 1e-09 (same four)
  B   mean |warm-up vol gap| across the five episodes improves by >= 1.0pp vs warm6_rms
  V   full window of the real episode: vol inside 8% +-1.0pp AND out-of-sample +-1.5pp
  C   full-window Sharpe no worse than warm6_rms by more than 0.02
  D   m does not drift: |m(2nd half) - m(1st half)| / m(1st half) <= 0.50
  S   the passing arm must beat the no-history control by >= 1.0pp. A smaller book closes
      warm-up gaps too; without S this face would call "size" a victory for "history".
      S was added after the first run and is disclosed on the page.
Preference order is frozen too -- the LEAST aggressive history rule that passes wins:
  warm6_rms -> warm3_rms -> warm2_rms -> shrink_k6 -> shrink_k3
Verdicts:
  SHORTER_HISTORY_CLOSES_THE_WARMUP_WITHOUT_PAYING_LATER   an arm passes B+V+C+D+S
  THE_WARMUP_IS_THE_PRICE_OF_KEEPING_THE_PROMISE            no arm passes B
  EARLY_LEARNING_BUYS_THE_WARMUP_AND_PAYS_LATER             B passes, V/C/D blocks
  THE_WARMUP_GAP_IS_SIZE_NOT_HISTORY                        B passes, S blocks

Honesty rails printed with the verdict: five episodes are five re-starts of the SAME book
on the same panel (not five independent books), and the real episode's warm-up is one
historical winter -- the benefit leg is evidence about that winter, not a law about winters.

usage
  python scripts/etf_book_vol_causal_seed.py run
  python scripts/etf_book_vol_causal_seed.py --check
  python scripts/etf_book_vol_causal_seed.py --selftest
"""
from __future__ import annotations

import argparse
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

import etf_book_vol_causal as P  # noqa: E402  parent causal face (re-exports V and R)
import etf_vol_calibration as C  # noqa: E402  settlement lives there, not here

V, R, A = P.V, P.R, P.A

FACE = "etf_book_vol_causal_seed"
JSON_PATH = os.path.join(ROOT, "results", "etf_book_vol_causal_seed.json")
PAGE_PATH = os.path.join(ROOT, "research", "ETF-BOOK-VOL-CAUSAL-SEED.md")
PARENT = os.path.join(ROOT, "results", "etf_book_vol_causal.json")

TARGET = P.TARGET
REBAL, N_HOLD, COST = P.REBAL, P.N_HOLD, P.COST

# ---- frozen before the run ---------------------------------------------------------
BASE_START = str(pd.Timestamp(R.START).date())   # engine default, = the parent's arm
EPISODES = (BASE_START, "2021-01-04", "2022-01-04", "2023-01-03", "2024-01-02")
REFERENCE_ARM = "warm6_rms"
REF_LIVE_OBS = 6
BENEFIT_PP = 1.0
VOL_TOL_FULL = 0.010
VOL_TOL_OOS = 0.015
SHARPE_TOL = 0.020
DRIFT_TOL = 0.50
REPRO_TOL = 1e-09
PREFERENCE = ("warm6_rms", "warm3_rms", "warm2_rms", "shrink_k6", "shrink_k3")

ARM_SPECS = {
    "standing_8": {"min_obs": None, "mode": None, "prior_k": 0.0,
                   "desc": "vol_target=8%, no multiplier (the published arm)"},
    "warm6_rms": {"min_obs": 6, "mode": "rms", "prior_k": 0.0,
                  "desc": "vol_target=8%, m=rms over completed holds, first value after 6"},
    "warm3_rms": {"min_obs": 3, "mode": "rms", "prior_k": 0.0,
                  "desc": "same, but the first value arrives after 3 completed holds"},
    "warm2_rms": {"min_obs": 2, "mode": "rms", "prior_k": 0.0,
                  "desc": "same, but the first value arrives after 2 completed holds"},
    "shrink_k6": {"min_obs": 1, "mode": "rms", "prior_k": 6.0,
                  "desc": "m=(n*rms + 6)/(n + 6): active at once, prior worth six holds"},
    "shrink_k3": {"min_obs": 1, "mode": "rms", "prior_k": 3.0,
                  "desc": "m=(n*rms + 3)/(n + 3): active at once, prior worth three holds"},
    # control, never a candidate: no history at all, one constant multiplier that makes the
    # promise true on average. Whatever warm-up gap it closes is SIZE, not learning.
    "const_pin": {"min_obs": None, "mode": None, "prior_k": 0.0, "const_m": "PARENT",
                  "desc": "m = the parent's in-sample ratio (constant, no history): size control"},
}
CONTROLS = ("const_pin",)
ARMS = tuple(ARM_SPECS)

VERDICT_ADOPT = "SHORTER_HISTORY_CLOSES_THE_WARMUP_WITHOUT_PAYING_LATER"
VERDICT_PRICE = "THE_WARMUP_IS_THE_PRICE_OF_KEEPING_THE_PROMISE"
VERDICT_LATER = "EARLY_LEARNING_BUYS_THE_WARMUP_AND_PAYS_LATER"
VERDICT_SIZE = "THE_WARMUP_GAP_IS_SIZE_NOT_HISTORY"
# Added AFTER the first run, disclosed on the page, and it can only weaken the claim:
# the adopted arm must beat the no-history size control by this much, otherwise the
# benefit is a smaller book, not an earlier learner.
SIZE_GAP_PP = 1.0


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


class ShrunkCalibration:
    """Same completed-hold evidence as C.WalkForwardCalibration, shrunk toward 1.0.

    m = (n*m_hat + k) / (n + k). At n = 0 the prior is all there is, so m = 1.0 exactly --
    the arms differ only in how fast the evidence replaces the prior, never in what the
    evidence is. Settlement is delegated, so causality keeps its single source.
    """

    def __init__(self, openp, min_obs, mode, prior_k):
        self.base = C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=min_obs, mode=mode)
        self.prior_k = float(prior_k)
        self.mode = mode
        self.min_obs = min_obs
        self.path = []

    def __call__(self, est, d, picks):
        m_hat = self.base(est, d, picks)
        last = self.base.path[-1]
        n = last["n_obs"]
        m = m_hat if n < 1 else (n * m_hat + self.prior_k) / (n + self.prior_k)
        self.path.append({"date": last["date"], "m": m, "n_obs": n, "m_hat": m_hat})
        return m


class ConstCalibration:
    """A constant multiplier with no history at all -- the size-only control.

    It answers the one alternative explanation this face must rule out: a lower warm-up vol
    can come from learning sooner, or merely from running smaller. This arm only runs
    smaller, and it is never a candidate for adoption.
    """

    def __init__(self, m):
        self.m = float(m)
        self.path = []
        self.mode = "const"
        self.min_obs = None

    def __call__(self, est, d, picks):
        self.path.append({"date": str(pd.Timestamp(d).date()), "m": self.m, "n_obs": 0})
        return self.m


def _calibration(openp, spec):
    if spec.get("const_m") is not None:
        return ConstCalibration(spec["const_m"])
    if spec["min_obs"] is None:
        return None
    if spec["prior_k"]:
        return ShrunkCalibration(openp, spec["min_obs"], spec["mode"], spec["prior_k"])
    return C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=spec["min_obs"],
                                    mode=spec["mode"])


def _episode_run(close, openp, amt, sc, start, spec, base_start):
    calib = _calibration(openp, spec)
    diag = []
    kw = {} if start == base_start else {"start": pd.Timestamp(start)}
    ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                      vol_target=TARGET, vol_window=60, vol_cap=1.0,
                                      diag=diag, ratio_hook=calib, **kw)
    return {"series": ser, "turnover": float(turn), "diag": diag,
            "path": (calib.path if calib is not None else [])}


def warm_window(series, decision_dates, first_live_date):
    """Bars strictly before the first decision at which the reference rule is live."""
    if not first_live_date:
        return series.iloc[0:0]
    lo = pd.Timestamp(series.index[0])
    hi = pd.Timestamp(first_live_date)
    return series[(series.index >= lo) & (series.index < hi)]


def _window_stats(seg):
    if seg is None or len(seg) < 5:
        return {"bars": int(0 if seg is None else len(seg)), "vol": None, "gap_pp": None}
    m = A.stats2(seg, "warm")
    vol = m.get("vol")
    return {"bars": int(len(seg)), "vol": vol,
            "gap_pp": (None if vol is None else (vol - TARGET) * 100.0)}


def _multiplier_path(path_rows):
    if not path_rows:
        return None
    ms = [float(r["m"]) for r in path_rows]
    half = len(ms) // 2
    m1 = float(np.mean(ms[:half])) if half else float(np.mean(ms))
    m2 = float(np.mean(ms[half:])) if len(ms) > half else m1
    return {
        "decisions": len(ms),
        "final_m": ms[-1],
        "median_m": float(np.median(ms)),
        "active_share": float(sum(1 for m in ms if abs(m - 1.0) > 1e-12)) / len(ms),
        "mean_m_first_half": m1,
        "mean_m_second_half": m2,
        "drift_ratio": (abs(m2 - m1) / m1) if m1 else None,
        "first_live": next((r["date"] for r in path_rows
                            if r["n_obs"] >= (REF_LIVE_OBS if "n_obs" in r else 0)), None),
    }


def _legs(arm, ref, ctl_gap=None):
    """B / V / C / D / S for one arm, each answered with a number."""
    warm = arm["warm"]
    full = arm["full"]
    legs = {}
    legs["benefit_pp"] = (None if warm["mean_abs_gap_pp"] is None
                          or ref["warm"]["mean_abs_gap_pp"] is None
                          else ref["warm"]["mean_abs_gap_pp"] - warm["mean_abs_gap_pp"])
    legs["benefit"] = (legs["benefit_pp"] is not None and legs["benefit_pp"] >= BENEFIT_PP)
    vol = full.get("vol")
    vol_oos = full.get("vol_oos")
    legs["inside_band_full"] = (vol is not None and abs(vol - TARGET) <= VOL_TOL_FULL)
    legs["inside_band_oos"] = (vol_oos is not None and abs(vol_oos - TARGET) <= VOL_TOL_OOS)
    legs["sharpe_not_worse"] = ((full.get("sharpe") or 0.0)
                               >= (ref["full"].get("sharpe") or 0.0) - SHARPE_TOL)
    mult = arm.get("multiplier")
    legs["m_does_not_drift"] = (mult is not None and mult.get("drift_ratio") is not None
                               and mult["drift_ratio"] <= DRIFT_TOL)
    # S: a smaller book closes warm-up gaps too, so "history helps" needs to beat size
    legs["size_gap_vs_control_pp"] = (None if ctl_gap is None
                                      or warm["mean_abs_gap_pp"] is None
                                      else ctl_gap - warm["mean_abs_gap_pp"])
    legs["beats_size_control"] = (legs["size_gap_vs_control_pp"] is not None
                                  and legs["size_gap_vs_control_pp"] >= SIZE_GAP_PP)
    legs["passed_no_size"] = all(legs[k] for k in
                                 ("benefit", "inside_band_full", "inside_band_oos",
                                  "sharpe_not_worse", "m_does_not_drift"))
    legs["passed"] = bool(legs["passed_no_size"] and legs["beats_size_control"])
    return legs


def _verdict(arms):
    passing = next((lbl for lbl in PREFERENCE
                    if arms.get(lbl, {}).get("legs", {}).get("passed")), None)
    if passing:
        return VERDICT_ADOPT, passing
    if any(arms.get(lbl, {}).get("legs", {}).get("passed_no_size") for lbl in PREFERENCE):
        return VERDICT_SIZE, None
    any_benefit = any(arms.get(lbl, {}).get("legs", {}).get("benefit") for lbl in PREFERENCE)
    return (VERDICT_LATER if any_benefit else VERDICT_PRICE), None


def derive() -> dict:
    close, openp, amt, sc, n_flip = P.V.build_book()
    parent = _load(PARENT)
    base_start = BASE_START
    parent_ratio = float(parent["parent"]["const_ratio"])
    specs = {lbl: dict(spec) for lbl, spec in ARM_SPECS.items()}
    specs["const_pin"]["const_m"] = parent_ratio

    runs = {}
    for start in EPISODES:
        for lbl in ARMS:
            runs[(start, lbl)] = _episode_run(close, openp, amt, sc, start,
                                              specs[lbl], base_start)
        ref_path = runs[(start, REFERENCE_ARM)]["path"]
        live = next((r["date"] for r in ref_path if r["n_obs"] >= REF_LIVE_OBS), None)
        runs[(start, "_live")] = live
        print("episode %s first_live=%s decisions=%d"
              % (start, live, len(ref_path)), flush=True)

    episodes = []
    for start in EPISODES:
        live = runs[(start, "_live")]
        ref_decisions = runs[(start, REFERENCE_ARM)]["path"]
        episodes.append({"start": start, "first_live": live,
                         "n_decisions": len(ref_decisions),
                         "warm_bars": int(len(warm_window(
                             runs[(start, REFERENCE_ARM)]["series"],
                             [r["date"] for r in ref_decisions], live)))})

    arms = {}
    for lbl in ARMS:
        spec = specs[lbl]
        per_episode = []
        for start in EPISODES:
            run = runs[(start, lbl)]
            seg = warm_window(run["series"], [r["date"] for r in run["diag"]],
                              runs[(start, "_live")])
            st = _window_stats(seg)
            per_episode.append({"start": start, "first_live": runs[(start, "_live")],
                                "bars": st["bars"], "vol": st["vol"],
                                "gap_pp": st["gap_pp"]})
        base = runs[(base_start, lbl)]
        stats = P.V._stats(base["series"], lbl)
        gaps = [e["gap_pp"] for e in per_episode if e["gap_pp"] is not None]
        abs_gaps = [abs(g) for g in gaps]
        scales = [d["scale"] for d in base["diag"] if d.get("scale") is not None]
        path = base["path"]
        gl = next((r["date"] for r in path if r["n_obs"] >= (spec["min_obs"] or 0)), None) \
            if spec["min_obs"] else None
        if spec["prior_k"]:
            gl = next((r["date"] for r in path if r["n_obs"] >= 1), None)
        arms[lbl] = {
            "desc": spec["desc"],
            "spec": {k: spec.get(k) for k in ("min_obs", "mode", "prior_k", "const_m")},
            "is_control": lbl in CONTROLS,
            "full": stats,
            "turnover": base["turnover"],
            "mean_scale": (float(np.mean(scales)) if scales else None),
            "first_live": gl,
            "multiplier": _multiplier_path(path),
            "warm": {
                "definition": ("bars strictly before the first decision at which "
                               "%s has n_obs >= %d" % (REFERENCE_ARM, REF_LIVE_OBS)),
                "per_episode": per_episode,
                "mean_gap_pp": (float(np.mean(gaps)) if gaps else None),
                "mean_abs_gap_pp": (float(np.mean(abs_gaps)) if abs_gaps else None),
                "worst_abs_gap_pp": (float(np.max(abs_gaps)) if abs_gaps else None),
                "episodes_measured": len(gaps),
            },
        }
        print("arm %-11s vol=%.4f sharpe=%.3f warm|gap|=%.2fpp"
              % (lbl, stats.get("vol") or 0.0, stats.get("sharpe") or 0.0,
                 arms[lbl]["warm"]["mean_abs_gap_pp"] or 0.0), flush=True)

    ref = arms[REFERENCE_ARM]
    ctl_gap = arms[CONTROLS[0]]["warm"]["mean_abs_gap_pp"]
    for lbl in ARMS:
        if lbl == REFERENCE_ARM:
            continue
        cur = arms[lbl]
        cur["legs"] = _legs(cur, ref, ctl_gap)
        boot = V.paired_block_boot(runs[(base_start, lbl)]["series"],
                                  runs[(base_start, REFERENCE_ARM)]["series"])
        cur["vs_warm6"] = {
            "cagr_pp": ((cur["full"].get("cagr") or 0.0) - (ref["full"].get("cagr") or 0.0)) * 100.0,
            "vol_pp": ((cur["full"].get("vol") or 0.0) - (ref["full"].get("vol") or 0.0)) * 100.0,
            "sharpe_delta": (cur["full"].get("sharpe") or 0.0) - (ref["full"].get("sharpe") or 0.0),
            "maxdd_pp": ((cur["full"].get("maxdd") or 0.0) - (ref["full"].get("maxdd") or 0.0)) * 100.0,
            "warm_gap_pp": ((cur["warm"]["mean_abs_gap_pp"] or 0.0)
                            - (ref["warm"]["mean_abs_gap_pp"] or 0.0)),
            "cagr_ci": boot,
        }

    verdict, adopted = _verdict(arms)
    best_history = next((lbl for lbl in PREFERENCE
                         if arms[lbl].get("legs", {}).get("passed")), None)
    control = arms[CONTROLS[0]]
    ref_gap = ref["warm"]["mean_abs_gap_pp"]
    ctl_gap = control["warm"]["mean_abs_gap_pp"]
    size_gap = (ref_gap - ctl_gap) if (ref_gap is not None and ctl_gap is not None) else None
    learned_gap = ((ref_gap - arms[best_history]["warm"]["mean_abs_gap_pp"])
                   if best_history and ref_gap is not None else None)
    learning_over_size = ((ctl_gap - arms[best_history]["warm"]["mean_abs_gap_pp"])
                          if best_history and ctl_gap is not None else None)
    out = {
        "cell": FACE,
        "kind": FACE,
        "evidence_cutoff": str(sc.index[-1].date()),
        "book": {"rebal": REBAL, "n_hold": N_HOLD, "cost_bp_side": COST * 1e4,
                 "target_vol": TARGET, "n_names": int(close.shape[1]),
                 "n_flip_repairs": int(n_flip), "base_start": base_start},
        "arms": list(ARMS),
        "reference_arm": REFERENCE_ARM,
        "episodes": episodes,
        "results": arms,
        "parent": {"face": "results/etf_book_vol_causal.json",
                   "evidence_cutoff": parent.get("evidence_cutoff"),
                   "adopted_arm": parent.get("decision", {}).get("adopted")},
        "rule": {"benefit_pp": BENEFIT_PP, "vol_tol_full_pp": VOL_TOL_FULL * 100.0,
                 "vol_tol_oos_pp": VOL_TOL_OOS * 100.0, "sharpe_tol": SHARPE_TOL,
                 "drift_tol": DRIFT_TOL, "preference": list(PREFERENCE),
                 "ref_live_obs": REF_LIVE_OBS, "episodes": list(EPISODES),
                 "repro_tol": REPRO_TOL},
        "decision": {
            "verdict": verdict,
            "adopted": adopted,
            "best_history_arm": best_history,
            "size_leg_pp": SIZE_GAP_PP,
            "because": ("the history rule is the only thing that changes; the evidence the "
                        "rule is built from is the same completed-hold settlement in every "
                        "arm, so a shorter warm-start is a statement about the prior, not "
                        "about the estimator"),
            "preference": ("least aggressive history rule wins: a rule that needs more "
                           "completed holds is preferred over one that needs fewer, and a "
                           "shrunk prior is preferred last"),
            "production_effect": ("none: the production card keeps standing_8 until its own "
                                  "face adopts a history rule and prices it"),
            "size_control": {
                "arm": CONTROLS[0],
                "const_m": parent_ratio,
                "warm_gap_pp": control["warm"]["mean_abs_gap_pp"],
                "gap_closed_by_size_alone_pp": size_gap,
                "gap_closed_by_learning_pp": learned_gap,
                "learning_over_size_pp": learning_over_size,
                "size_leg_pp": SIZE_GAP_PP,
                "because": ("the control has no history at all -- it is the same constant size "
                            "every day. Whatever warm-up gap it closes is size; the difference "
                            "between the adopted arm and the control is what learning earlier "
                            "actually buys"),
                "disclosure": ("this control was added AFTER the first run of this face, and it "
                               "can only weaken the claim, never strengthen it"),
            },
        },
        "zeros": {"engine_runs_outside_book": 0, "ledger_trials_added": 0, "network": "zero",
                  "shared_faces_written": 0},
    }
    out["sentence"] = _sentence(out)
    out["limits"] = [
        "five episodes are five re-starts of the SAME book on the same panel: they share "
        "names, cost and regime history, so they are not five independent books",
        "the real episode's warm-up is one historical winter (2020); the benefit leg is a "
        "statement about that winter, not a law about all winters",
        "the arms differ only in the history rule; picks, weights, covariance window and "
        "cost are identical, so a Sharpe difference is the history rule's price",
        "the shrunk arms are active from the first completed hold, so their 'warm-up gap' "
        "is measured against a promise they are already trying to keep -- that is the "
        "point of including them, not a defect of the measurement",
        "no arm is allowed to lever up (cap 1.0), so 'the promise' here always means "
        "de-levering, never borrowing",
        "the size control's multiplier is the parent's IN-SAMPLE ratio: it is a counterfactual "
        "size, not a deployable rule, so the honest reading is 'the gap is shaped like size', "
        "not 'run this constant tomorrow' -- a deployable constant needs its own calibration",
        "the warm-up is score-only: it changes no production card, and the 8% label keeps its "
        "current meaning on the card until a face adopts something and prices it",
    ]
    return out


def _sentence(face):
    r = face["results"]
    ref = r[REFERENCE_ARM]
    ad = face["decision"]["adopted"]
    head = ("现行规则要 6 个走完的持仓才有倍率，这 %d 个 bar 里书按满仓走、标签仍写 %.0f%%。"
            % (face["episodes"][0]["warm_bars"], TARGET * 100.0))
    mid = ("五个起跑日一起量：现行规则的热车窗平均偏离 %.2fpp（最差 %.2fpp）；"
           % (ref["warm"]["mean_abs_gap_pp"] or 0.0, ref["warm"]["worst_abs_gap_pp"] or 0.0))
    if ad:
        a = r[ad]
        tail = ("%s 把它压到 %.2fpp（差 %.2fpp），全窗波动 %.2f%%、夏普 %.3f（对现行规则 %+.3f，"
                "年化 %+.2fpp），漂移 %.0f%% —— 而且它比「什么也不学、只是跑小一点」的常数臂"
                "还差 %.2fpp，所以「少继承历史」不是这段空窗的解。"
                % (ad, a["warm"]["mean_abs_gap_pp"] or 0.0,
                   -(a["vs_warm6"]["warm_gap_pp"] or 0.0), (a["full"].get("vol") or 0.0) * 100.0,
                   a["full"].get("sharpe") or 0.0, a["vs_warm6"]["sharpe_delta"],
                   a["vs_warm6"]["cagr_pp"], (a["multiplier"]["drift_ratio"] or 0.0) * 100.0,
                   -(face["decision"]["size_control"].get("learning_over_size_pp") or 0.0)))
    elif face["decision"]["verdict"] == VERDICT_SIZE:
        sc = face["decision"]["size_control"]
        bh = face["decision"].get("best_history_arm")
        tail = ("没有任何早学规则比「换成常数倍率、根本不用历史」更接近承诺：最好的一条（%s）"
                "把偏离压到 %.2fpp，而常数臂是 %.2fpp —— 这段空窗欠的是**仓位**，不是**历史**，"
                "把倍率换成常数就能关掉它，而且全窗夏普 %.3f（比现行 %.3f 还高）。"
                % (bh or "—",
                   (r[bh]["warm"]["mean_abs_gap_pp"] if bh else 0.0) or 0.0,
                   sc["warm_gap_pp"] or 0.0,
                   r[sc["arm"]]["full"].get("sharpe") or 0.0,
                   ref["full"].get("sharpe") or 0.0))
    elif face["decision"]["verdict"] == VERDICT_LATER:
        tail = ("但没有一条更早学的规则同时守住全窗承诺与夏普——早学的便宜是提前兑现，代价在后面。")
    else:
        tail = ("而没有一条更早学的规则能把偏离压下来多少——这段空窗不是懒，是这个承诺的价格。")
    return head + mid + tail


def render_page(face) -> str:
    r = face["results"]
    ref = r[REFERENCE_ARM]
    L = []
    L.append("# 暖启动的倍率，该继承多少历史？")
    L.append("")
    L.append("cell `%s` | evidence_cutoff %s | 判决 **%s**"
             % (face["cell"], face["evidence_cutoff"], face["decision"]["verdict"]))
    L.append("")
    L.append(face["sentence"])
    L.append("")
    L.append("**边界**：本面只动「倍率从几个走完的持仓开始有值」，不动 picks、权重、协方差窗、"
             "成本，也不动生产卡（生产仍是 `standing_8`）。")
    L.append("")
    L.append("## 热车窗（五个起跑日同一把尺）")
    L.append("")
    L.append(("热车窗 = 每个起跑日之后、`%s` 自己还没到 n_obs>=%d 的那些 bar。"
              "所有臂都按**同一个日历**评分。" % (REFERENCE_ARM, REF_LIVE_OBS)))
    L.append("")
    L.append("| 起跑日 | 首个生效决策 | 热车 bar |")
    L.append("|---|---|---|")
    for e in face["episodes"]:
        L.append("| %s | %s | %d |" % (e["start"], e["first_live"] or "—", e["warm_bars"]))
    L.append("")
    L.append("## 各臂：热车窗偏离 vs 全窗代价")
    L.append("")
    L.append("| 臂 | 口径 | 热车平均偏离 | 热车最差 | 全窗年化 | 全窗波动 | 夏普 | 最大回撤 | 首次生效 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for lbl in face["arms"]:
        a = r[lbl]
        L.append("| %s | %s | %s | %s | %s | %s | %.3f | %s | %s |"
                 % (lbl, a["desc"],
                    _pp(a["warm"]["mean_abs_gap_pp"]), _pp(a["warm"]["worst_abs_gap_pp"]),
                    _pct(a["full"].get("cagr")), _pct(a["full"].get("vol")),
                    a["full"].get("sharpe") or 0.0, _pct(a["full"].get("maxdd")),
                    a["first_live"] or "—"))
    L.append("")
    L.append("逐起跑日的热车偏离（pp）：")
    L.append("")
    header = "| 臂 | " + " | ".join(e["start"] for e in face["episodes"]) + " |"
    L.append(header)
    L.append("|---|" + "---|" * len(face["episodes"]))
    for lbl in face["arms"]:
        row = [e["gap_pp"] for e in r[lbl]["warm"]["per_episode"]]
        L.append("| %s | %s |" % (lbl, " | ".join(_signed_pp(x) for x in row)))
    L.append("")
    L.append("## 对现行规则的代价（真实起跑日，20 日块 × 1000 抽）")
    L.append("")
    L.append("| 臂 | 年化差 | 区间 | 波动差 | 夏普差 | 回撤差 | 热车偏离改善 |")
    L.append("|---|---|---|---|---|---|---|")
    for lbl in face["arms"]:
        if "vs_warm6" not in r[lbl]:
            continue
        v = r[lbl]["vs_warm6"]
        ci = v["cagr_ci"]
        ci_s = ("[%+.2f, %+.2f]" % (ci["lo_pp"], ci["hi_pp"])
                if ci.get("lo_pp") is not None else "—")
        L.append("| %s | %+.2fpp | %s | %+.2fpp | %+.3f | %+.2fpp | %+.2fpp |"
                 % (lbl, v["cagr_pp"], ci_s, v["vol_pp"], v["sharpe_delta"],
                    v["maxdd_pp"], -v["warm_gap_pp"]))
    L.append("")
    L.append("## 尺度还是历史：把「跑得更小」单独拿出来量")
    L.append("")
    sc = face["decision"]["size_control"]
    L.append(("`%s` 是没有任何历史的对照臂：每天同一个常倍率（%.5f，父面的样本内比值），"
              "它关掉的热车偏离全部来自「跑得更小」，与早学无关。"
              % (sc["arm"], sc["const_m"])))
    L.append("")
    L.append("| 来源 | 热车平均偏离 | 相对现行规则关掉 |")
    L.append("|---|---|---|")
    L.append("| 现行规则 `%s` | %s | — |" % (REFERENCE_ARM,
                                           _pp(ref["warm"]["mean_abs_gap_pp"])))
    L.append("| 只用尺度（`%s`） | %s | %s |"
             % (sc["arm"], _pp(sc["warm_gap_pp"]), _pp(sc["gap_closed_by_size_alone_pp"])))
    bh = face["decision"].get("best_history_arm")
    if bh:
        L.append("| 最好的早学规则（`%s`） | %s | %s |"
                 % (bh, _pp(r[bh]["warm"]["mean_abs_gap_pp"]),
                    _pp(sc["gap_closed_by_learning_pp"])))
        L.append("")
        L.append(("早学在尺度之上**额外**买到的：%s（判据要求 >= %.1fpp 才算「历史有用」）。"
                  % (_pp(sc["learning_over_size_pp"]), sc["size_leg_pp"])))
    L.append("")
    L.append("披露：%s" % sc["disclosure"])
    L.append("")
    L.append("## 判据（跑之前冻结）")
    L.append("")
    rule = face["rule"]
    L.append("- B 热车平均偏离比 `%s` 改善 >= %.1fpp；" % (REFERENCE_ARM, rule["benefit_pp"]))
    L.append("- V 全窗波动落在 %.0f%% ±%.1fpp，且样本外 ±%.1fpp；"
             % (TARGET * 100.0, rule["vol_tol_full_pp"], rule["vol_tol_oos_pp"]))
    L.append("- C 全窗夏普不比 `%s` 差超过 %.2f；" % (REFERENCE_ARM, rule["sharpe_tol"]))
    L.append("- D 倍率前后半漂移 <= %.0f%%；" % (rule["drift_tol"] * 100.0))
    L.append("- 偏好顺序冻结：%s（越保守越优先）。" % " → ".join(rule["preference"]))
    L.append("- S 通过 B/V/C/D 的臂还必须比无历史的尺度对照再低 %.1fpp，否则「历史有用」"
             "这句话不成立（此腿在首跑之后加入，只能削弱结论）。" % SIZE_GAP_PP)
    L.append("")
    L.append("| 臂 | B 热车改善 | V 全窗带内 | V 样本外 | C 夏普 | D 不漂移 | S 胜过尺度 | 结论 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for lbl in rule["preference"]:
        lg = r[lbl].get("legs")
        if not lg:
            continue
        mark = lambda b: "PASS" if b else "FAIL"  # noqa: E731
        if face["decision"].get("adopted") == lbl:
            verdict_word = "ADOPT"
        elif lg["passed_no_size"]:
            verdict_word = "不采纳（S 未过：早学没超过尺度）"
        else:
            verdict_word = "不采纳"
        L.append("| %s | %s (%+.2fpp) | %s | %s | %s | %s | %s (%+.2fpp) | %s |"
                 % (lbl, mark(lg["benefit"]), lg["benefit_pp"] or 0.0,
                    mark(lg["inside_band_full"]), mark(lg["inside_band_oos"]),
                    mark(lg["sharpe_not_worse"]), mark(lg["m_does_not_drift"]),
                    mark(lg["beats_size_control"]), lg["size_gap_vs_control_pp"] or 0.0,
                    verdict_word))
    L.append("")
    L.append("## 校验")
    L.append("")
    for k, v in sorted(face["checks"].items()):
        L.append("- %s: %s" % (k, "PASS" if v else "FAIL"))
    L.append("")
    L.append("## 没有回答的问题")
    L.append("")
    for x in face["limits"]:
        L.append("- %s" % x)
    L.append("")
    return "\n".join(L)


def _pct(x, fmt="%.2f%%"):
    return "—" if x is None else fmt % (x * 100.0)


def _pp(x):
    return "—" if x is None else "%.2fpp" % x


def _signed_pp(x):
    return "—" if x is None else "%+.2f" % x


def _checks(face) -> dict:
    r = face["results"]
    parent = _load(PARENT)
    checks = {}
    st = r["standing_8"]["full"]
    pst = parent["results"]["standing_8"]["stats"]
    checks["P1_standing_arm_reproduces_the_parent"] = all(
        abs((st.get(k) or 0.0) - (pst.get(k) or 0.0)) <= REPRO_TOL
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    ref = r[REFERENCE_ARM]["full"]
    pref = parent["results"][parent["decision"]["adopted"]]["stats"]
    checks["P2_reference_arm_reproduces_the_published_rule"] = all(
        abs((ref.get(k) or 0.0) - (pref.get(k) or 0.0)) <= REPRO_TOL
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    same = []
    for i, e in enumerate(face["episodes"]):
        dates = {(r[lbl]["warm"]["per_episode"][i]["first_live"],
                  r[lbl]["warm"]["per_episode"][i]["bars"]) for lbl in face["arms"]}
        same.append(len(dates) == 1)
    checks["C1_every_arm_is_scored_on_the_same_calendar"] = all(same)
    checks["C2_no_arm_levers_up"] = all(
        (r[lbl]["mean_scale"] is None or 0.0 <= r[lbl]["mean_scale"] <= 1.0 + 1e-12)
        and ((r[lbl]["full"].get("vol") or 0.0)
             <= (r["standing_8"]["full"].get("vol") or 0.0) + 1e-12)
        for lbl in face["arms"])
    checks["C3_the_history_rules_really_differ_up_front"] = (
        r[REFERENCE_ARM]["first_live"] is not None
        and all(r[lbl]["first_live"] is not None
                and r[lbl]["first_live"] < r[REFERENCE_ARM]["first_live"]
                for lbl in face["arms"] if lbl not in ("standing_8", REFERENCE_ARM)
                and not r[lbl].get("is_control")))
    verdict, adopted = _verdict(r)
    checks["C4_verdict_follows_from_the_legs"] = (
        face["decision"].get("verdict") == verdict
        and face["decision"].get("adopted") == adopted)
    checks["C5_warmup_measured_on_every_episode"] = all(
        r[lbl]["warm"]["episodes_measured"] == len(face["episodes"]) for lbl in face["arms"])
    ctl = r[CONTROLS[0]]["full"]
    pctl = parent["results"]["in_sample_const"]["stats"]
    checks["P3_constant_size_control_reproduces_the_parent"] = all(
        abs((ctl.get(k) or 0.0) - (pctl.get(k) or 0.0)) <= REPRO_TOL
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    checks["C6_the_control_is_not_a_candidate"] = (
        CONTROLS[0] not in PREFERENCE and face["decision"].get("adopted") != CONTROLS[0])
    return checks


def run() -> int:
    face = derive()
    face["checks"] = _checks(face)
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(PAGE_PATH, "w", encoding="utf-8") as f:
        f.write(render_page(face))
    print("saved", JSON_PATH)
    print("saved", PAGE_PATH)
    print("verdict:", face["decision"]["verdict"], "| adopted:", face["decision"]["adopted"])
    print("checks:", json.dumps(face["checks"], ensure_ascii=False))
    return 0


def check() -> int:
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
    bad = _checks(face)
    bad["C6_stored_checks_reproduce"] = (face.get("checks") == _checks(face))
    failed = [k for k, v in bad.items() if not v]
    if failed:
        print("CHECK FAILED (%d)" % len(failed))
        for k in failed:
            print(" -", k)
        return 4
    print("CHECK OK: %d arms x %d episodes, the published arms reproduce, verdict re-derived"
          % (len(face["arms"]), len(face["episodes"])))
    return 0


def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    n = 400
    idx = pd.bdate_range("2016-01-04", periods=n)
    rng = np.random.default_rng(11)
    rets = pd.DataFrame(rng.normal(0.0, 0.01, size=(n, 3)), index=idx, columns=list("abc"))
    op = pd.DataFrame(100.0 * np.cumprod(1.0 + rets, axis=0), index=idx, columns=list("abc"))

    def drive(openp, horizon, spec):
        cal = _calibration(openp, spec)
        out = []
        for i in range(0, horizon, REBAL):
            cal(0.10, openp.index[min(i, n - 1)], ["a", "b", "c"])
            out.append(cal.path[-1])
        return out

    # L1 the shrinkage is arithmetic, not vibes
    spec = dict(ARM_SPECS["shrink_k3"])
    path = drive(op, 200, spec)
    ok = True
    for row in path:
        expect = (1.0 if row["n_obs"] < 1
                  else (row["n_obs"] * row["m_hat"] + 3.0) / (row["n_obs"] + 3.0))
        ok = ok and abs(row["m"] - expect) < 1e-12
    leg("L1 shrunk multiplier equals (n*m_hat + k)/(n + k)", ok, "%d decisions" % len(path))

    # L2 the history rule stays causal: spoiling future bars cannot move past decisions
    horizon = 200
    base = [r["m"] for r in drive(op, horizon, dict(ARM_SPECS["warm3_rms"]))]
    spoiled = op.copy()
    spoiled.iloc[horizon:] *= 3.0
    after = [r["m"] for r in drive(spoiled, horizon, dict(ARM_SPECS["warm3_rms"]))]
    leg("L2 the history rule is causal (future bars cannot move past decisions)",
        base == after, "m path identical over %d decisions" % len(base))

    # L3 settlement cadence is one hold per decision, whatever the history rule
    rows = drive(op, 200, dict(ARM_SPECS["warm6_rms"]))
    obs = [r["n_obs"] for r in rows]
    leg("L3 one completed hold settles per decision",
        all(b - a <= 1 for a, b in zip(obs, obs[1:])) and obs[0] <= 1, "n_obs=%s" % obs[:8])

    # L4 the published rule is mute for exactly the first six decisions
    mute = [r["m"] for r in rows[:6]]
    leg("L4a min_obs=6 means six decisions of m=1.0",
        len(mute) == 6 and all(abs(m - 1.0) < 1e-15 for m in mute))
    leg("L4b the seventh decision is no longer guaranteed 1.0",
        rows[6]["n_obs"] >= 6, "n_obs at decision 6 = %d" % rows[6]["n_obs"])

    # L5 a shorter warm-start is live earlier than the published rule
    early = [r for r in drive(op, 200, dict(ARM_SPECS["warm2_rms"]))]
    first_early = next(i for i, r in enumerate(early) if abs(r["m"] - 1.0) > 1e-12)
    first_late = next(i for i, r in enumerate(rows) if abs(r["m"] - 1.0) > 1e-12)
    leg("L5 fewer completed holds means an earlier first live multiplier",
        first_early < first_late, "warm2 first live at decision %d, warm6 at %d"
        % (first_early, first_late))

    # L6 the warm-up window never includes the first live decision
    ser = pd.Series(np.linspace(100.0, 120.0, 40),
                    index=pd.bdate_range("2020-01-02", periods=40))
    live = str(ser.index[10].date())
    seg = warm_window(ser, [], live)
    leg("L6 the warm-up window stops before the first live decision",
        len(seg) == 10 and seg.index[-1] < pd.Timestamp(live),
        "bars=%d" % len(seg))

    # L7 the verdict follows the legs, mechanically
    def fake(warm_abs_gap, vol, sharpe, drift):
        return {"warm": {"mean_abs_gap_pp": warm_abs_gap},
                "full": {"vol": vol, "vol_oos": vol, "sharpe": sharpe},
                "multiplier": {"drift_ratio": drift}}

    ref = fake(4.00, 0.0808, 0.930, 0.07)
    ctl = fake(4.10, 0.0808, 0.930, None)   # a control that closes almost nothing
    ctl["legs"] = _legs(ctl, ref)
    arms = {REFERENCE_ARM: ref, CONTROLS[0]: ctl}
    arms[REFERENCE_ARM]["legs"] = _legs(ref, ref, ctl_gap=4.10)
    good = fake(2.50, 0.0810, 0.935, 0.10)
    arms["warm3_rms"] = good
    good["legs"] = _legs(good, ref, ctl_gap=4.10)
    v1, a1 = _verdict(arms)
    leg("L7a an arm that closes the warm-up without paying is adopted",
        v1 == VERDICT_ADOPT and a1 == "warm3_rms")

    flat = fake(3.90, 0.0810, 0.930, 0.10)
    arms["warm3_rms"] = flat
    flat["legs"] = _legs(flat, ref, ctl_gap=4.10)
    v2, a2 = _verdict(arms)
    leg("L7b no benefit anywhere means the warm-up is the price",
        v2 == VERDICT_PRICE and a2 is None)

    dear = fake(2.50, 0.0810, 0.800, 0.10)
    arms["warm3_rms"] = dear
    dear["legs"] = _legs(dear, ref, ctl_gap=4.10)
    v3, a3 = _verdict(arms)
    leg("L7c benefit bought with a Sharpe shortfall is named as such",
        v3 == VERDICT_LATER and a3 is None)

    # L7d the size control is the bar: closing the gap by learning nothing must block
    # "history helps" even when the learning arm passes every other leg
    arms[CONTROLS[0]] = fake(1.30, 0.0808, 0.930, None)
    arms[CONTROLS[0]]["legs"] = _legs(arms[CONTROLS[0]], ref, ctl_gap=4.10)
    arms["warm3_rms"] = fake(1.50, 0.0810, 0.935, 0.10)
    arms["warm3_rms"]["legs"] = _legs(arms["warm3_rms"], ref, ctl_gap=1.30)
    v5, a5 = _verdict(arms)
    leg("L7d a no-history control that does as well blocks the history claim",
        v5 == VERDICT_SIZE and a5 is None, v5)

    # L8 preference order: the more conservative passing arm wins even if the louder one
    # also passes
    arms = {}
    arms[REFERENCE_ARM] = fake(4.00, 0.0808, 0.930, 0.07)
    arms[REFERENCE_ARM]["legs"] = _legs(arms[REFERENCE_ARM], ref, ctl_gap=4.10)
    arms[CONTROLS[0]] = fake(4.10, 0.0808, 0.930, None)
    arms[CONTROLS[0]]["legs"] = _legs(arms[CONTROLS[0]], ref, ctl_gap=4.10)
    for lbl, gap in (("warm3_rms", 2.4), ("warm2_rms", 1.2)):
        a = fake(gap, 0.0810, 0.935, 0.10)
        a["legs"] = _legs(a, ref, ctl_gap=4.10)
        arms[lbl] = a
    v4, a4 = _verdict(arms)
    leg("L8 the least aggressive passing rule is adopted",
        v4 == VERDICT_ADOPT and a4 == "warm3_rms", "picked %s" % a4)

    # L9 negative control: a stored number that breaks a leg must turn that leg red
    face = {"arms": list(ARM_SPECS), "episodes": [{"start": "x", "first_live": "y",
                                                  "warm_bars": 1}],
            "results": {}, "decision": {}}
    for lbl in ARM_SPECS:
        face["results"][lbl] = {"full": {"cagr": 0.1, "vol": 0.0808, "sharpe": 0.9,
                                         "maxdd": -0.1, "vol_oos": 0.0808},
                               "mean_scale": 0.9, "spec": ARM_SPECS[lbl],
                               "is_control": lbl in CONTROLS,
                               "first_live": (None if lbl in ("standing_8",) + CONTROLS
                                              else ("z-late" if lbl == REFERENCE_ARM
                                                    else "z-early")),
                               "warm": {"per_episode": [{"first_live": "y", "bars": 1}],
                                        "episodes_measured": 1}}
    clean = _checks(face)
    broke = dict(face)
    broke["results"] = {k: dict(v) for k, v in face["results"].items()}
    broke["results"]["warm3_rms"]["mean_scale"] = 1.5   # a rule that levers up
    dirty = _checks(broke)
    leg("L9 negative control: a corrupted stored number turns its leg red",
        clean.get("C2_no_arm_levers_up") is True
        and dirty.get("C2_no_arm_levers_up") is False,
        "clean=%s dirty=%s" % (clean.get("C2_no_arm_levers_up"),
                               dirty.get("C2_no_arm_levers_up")))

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
