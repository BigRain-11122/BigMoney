"""Can the book keep its own 8% promise with information it had already seen?

r2299's parent face (`results/etf_book_vol_promise.json`) established two things and left
one door open:

  * the book delivers 10.51% vol against an 8% promise (1.31x);
  * the estimate itself is calibrated (median realised/estimated ~1.0), so the miss is a
    definition gap, not a broken estimator;
  * the only sizing rule that lands inside the promise band in that face is
    `standing_calibrated`, and its target is fitted IN SAMPLE -- the parent flags it as a
    counterfactual and explicitly refuses to write it on the card.

The open question is therefore concrete: **is the promise keepable by a rule that only
knows what it had already lived through?** A causal multiplier -- m = median/mrs of
(realised vol / estimated vol) over holds that have ALREADY closed, sizing
scale = min(1, 8% / (est * m)) -- is the cheapest possible answer. `scripts/
etf_vol_calibration.py` (r1273) asked this for the 12-name sleeve and answered "no: it
moves 10.18% -> 9.91%, costs 0.03 Sharpe, not adopted". This face asks the same question
for the COMPOSITE book (5 names, 20-bar grid, 10bp/side, the production candidate), where
the gap is 2.5pp wide instead of 2.2pp, and it reuses that script's settlement code so the
causality argument is inherited, not re-argued.

Arms (identical picks, weights, cost and calendar; only the sizing denominator changes):
  reference_no_target   vol_target=None              the un-de-levered book
  standing_8            vol_target=8%, 60-bar        the published behaviour
  causal_median         vol_target=8%, m=median(...)  causal, cap 1.0 (can only de-lever)
  causal_rms            vol_target=8%, m=rms(...)     causal, the algebra-correct multiplier
  in_sample_const       vol_target=8%, m=1.31375      pin: must reproduce the parent's
                                                      in-sample calibrated arm

The multiplier is applied through the engine's own `ratio_hook(est, date, picks)`, which
divides the sizing denominator at the decision bar -- the hook only ever sees completed
holds (settlement happens when the interval closes), so no future bar enters sizing.

Adoption rule -- written here, evaluated mechanically, before the numbers were read:
  (1) delivered vol within 1.0pp of 8% in the full window AND within 1.5pp out of sample;
  (2) full-window Sharpe no worse than `standing_8` by more than 0.02;
  (3) the multiplier is actually active for >= 50% of decisions;
  (4) m does not drift: |m(second half) - m(first half)| / m(first half) <= 0.50.
Order of preference is frozen too: rms before median (rms is what a mixture-variance
target needs; median is the "typical hold" reading). Failing any leg on every causal arm
leaves the label honest-but-wrong and names the failed legs -- it does not get adopted.

usage
  python scripts/etf_book_vol_causal.py run
  python scripts/etf_book_vol_causal.py --check
  python scripts/etf_book_vol_causal.py --selftest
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
import etf_equity_alpha as A  # noqa: E402
import etf_robust_pf as R  # noqa: E402

FACE = "etf_book_vol_causal"
JSON_PATH = os.path.join(ROOT, "results", "etf_book_vol_causal.json")
PAGE_PATH = os.path.join(ROOT, "research", "ETF-BOOK-VOL-CAUSAL.md")
PARENT = os.path.join(ROOT, "results", "etf_book_vol_promise.json")

TARGET = V.TARGET
IS_END = V.IS_END
REBAL, N_HOLD, COST = V.REBAL, V.N_HOLD, V.COST

# ---- adoption rule, frozen before the run ------------------------------------------
VOL_TOL_FULL = 0.010
VOL_TOL_OOS = 0.015
SHARPE_TOL = 0.020
ACTIVE_SHARE = 0.50
DRIFT_TOL = 0.50
PREFERENCE = ("causal_rms", "causal_median")
MIN_OBS = 6  # inherited from etf_vol_calibration.WalkForwardCalibration's default


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _const_ratio(m):
    def hook(est, d, picks):
        return float(m)
    return hook


def _walk_forward(openp, mode):
    """Settlement borrowed from r1273's sleeve face, so causality is the same code path."""
    import etf_vol_calibration as C

    return C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=MIN_OBS, mode=mode)


def _arm(close, openp, amt, sc, label, vol_target, hook=None):
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                      vol_target=vol_target, vol_window=60, vol_cap=1.0,
                                      diag=diag, ratio_hook=hook)
    return {"label": label, "series": ser, "turnover": float(turn), "diag": diag}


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
        "first_obs_at_decision": next((i for i, r in enumerate(path_rows) if r["n_obs"] > 0), None),
        "active_share": float(sum(1 for m in ms if abs(m - 1.0) > 1e-12)) / len(ms),
        "mean_m_first_half": m1,
        "mean_m_second_half": m2,
        "drift_ratio": (abs(m2 - m1) / m1) if m1 else None,
        "implied_target": TARGET / float(np.median(ms)),
    }


def _legs(cur, ref, mult):
    """The four adoption legs, each answered with numbers rather than adjectives."""
    legs = {}
    full_gap_pp = (cur["stats"]["vol"] - TARGET) * 100.0
    oos_vol = cur["stats"].get("vol_oos")
    oos_gap_pp = None if oos_vol is None else (oos_vol - TARGET) * 100.0
    legs["inside_the_band_full"] = abs(full_gap_pp) <= VOL_TOL_FULL * 100.0
    legs["inside_the_band_oos"] = (oos_gap_pp is not None
                                  and abs(oos_gap_pp) <= VOL_TOL_OOS * 100.0)
    legs["sharpe_not_worse"] = ((cur["stats"]["sharpe"] or 0.0)
                                >= (ref["stats"]["sharpe"] or 0.0) - SHARPE_TOL)
    legs["active_enough"] = (mult is not None and mult["active_share"] >= ACTIVE_SHARE)
    legs["m_does_not_drift"] = (mult is not None and mult["drift_ratio"] is not None
                                and mult["drift_ratio"] <= DRIFT_TOL)
    legs["passed"] = all(legs[k] for k in legs)
    return legs


def derive() -> dict:
    close, openp, amt, sc, n_flip = V.build_book()
    rets = openp.pct_change()
    parent = _load(PARENT)
    parent_ratio = TARGET / float(parent["calibrated_target"])

    specs = [
        ("reference_no_target", None, None, "vol_target=None, the un-de-levered book"),
        ("standing_8", TARGET, None, "vol_target=8%, 60-bar covariance (published)"),
        ("causal_median", TARGET, ("causal", "median"),
         "vol_target=8%, m = median(realised/estimated) over COMPLETED holds"),
        ("causal_rms", TARGET, ("causal", "rms"),
         "vol_target=8%, m = rms(realised/estimated) over COMPLETED holds"),
        ("in_sample_const", TARGET, ("const", parent_ratio),
         "vol_target=8 pct, m = %.6f (the parent's own in-sample ratio; pin, not a rule)"
         % parent_ratio),
    ]

    arms = {}
    for label, vt, hook_spec, desc in specs:
        hook = None
        calib = None
        if hook_spec and hook_spec[0] == "causal":
            calib = _walk_forward(openp, hook_spec[1])
            hook = calib
        elif hook_spec and hook_spec[0] == "const":
            hook = _const_ratio(hook_spec[1])
        raw = _arm(close, openp, amt, sc, label, vt, hook)
        stats = V._stats(raw["series"], label)
        mult = _multiplier_path(calib.path) if calib is not None else None
        arms[label] = {
            "desc": desc,
            "stats": stats,
            "turnover": raw["turnover"],
            "delivered_over_target": (stats.get("vol") / TARGET) if stats.get("vol") else None,
            "gap_pp": ((stats.get("vol") or 0.0) - TARGET) * 100.0,
            "mean_scale": (float(np.mean([d["scale"] for d in raw["diag"]
                                         if d.get("scale") is not None]))
                           if raw["diag"] else None),
            "multiplier": mult,
            "series": raw["series"],
        }
        print("arm %-20s cagr=%.4f vol=%.4f sharpe=%.3f"
              % (label, stats.get("cagr") or 0.0, stats.get("vol") or 0.0,
                 stats.get("sharpe") or 0.0), flush=True)

    ref = arms["standing_8"]
    for label in arms:
        if label in ("standing_8", "reference_no_target"):
            continue
        cur = arms[label]
        boot = V.paired_block_boot(cur["series"], ref["series"])
        cur["legs"] = _legs(cur, ref, cur["multiplier"])
        cur["vs_standing"] = {
            "cagr_pp": ((cur["stats"].get("cagr") or 0.0) - (ref["stats"].get("cagr") or 0.0)) * 100.0,
            "vol_pp": ((cur["stats"].get("vol") or 0.0) - (ref["stats"].get("vol") or 0.0)) * 100.0,
            "sharpe_delta": (cur["stats"].get("sharpe") or 0.0) - (ref["stats"].get("sharpe") or 0.0),
            "maxdd_pp": ((cur["stats"].get("maxdd") or 0.0) - (ref["stats"].get("maxdd") or 0.0)) * 100.0,
            "cagr_ci": boot,
        }

    adopted = next((lbl for lbl in PREFERENCE if arms[lbl].get("legs", {}).get("passed")), None)
    if adopted:
        verdict = "THE_RULE_CAN_KEEP_ITS_OWN_PROMISE_CAUSALLY"
    else:
        closest = min(PREFERENCE, key=lambda lbl: abs(arms[lbl]["gap_pp"]))
        verdict = ("CALIBRATION_MOVES_THE_NUMBER_BUT_NOT_INTO_THE_BAND")

    out = {
        "cell": FACE,
        "kind": FACE,
        "evidence_cutoff": str(sc.index[-1].date()),
        "book": {"rebal": REBAL, "n_hold": N_HOLD, "cost_bp_side": COST * 1e4,
                 "target_vol": TARGET, "is_end": IS_END, "n_names": int(close.shape[1]),
                 "n_flip_repairs": int(n_flip)},
        "arms": [s[0] for s in specs],
        "results": {lbl: {k: v for k, v in arms[lbl].items() if k != "series"}
                    for lbl in arms},
        "parent": {"face": "results/etf_book_vol_promise.json",
                   "calibrated_target": parent["calibrated_target"],
                   "const_ratio": parent_ratio,
                   "standing_60_vol": parent["standing_60"]["stats"]["vol"],
                   "standing_calibrated_vol": parent["standing_calibrated"]["stats"]["vol"]},
        "rule": {"vol_tol_full_pp": VOL_TOL_FULL * 100.0, "vol_tol_oos_pp": VOL_TOL_OOS * 100.0,
                 "sharpe_tol": SHARPE_TOL, "active_share": ACTIVE_SHARE,
                 "drift_tol": DRIFT_TOL, "min_obs": MIN_OBS, "preference": list(PREFERENCE)},
        "decision": {
            "verdict": verdict,
            "adopted": adopted,
            "because": ("a causal multiplier (rms/median of realised/estimated over completed "
                        "holds) is the only sizing change that could keep the label true "
                        "without fitting; it is adopted only if all four legs pass"),
            "failed_legs": {lbl: [k for k in arms[lbl]["legs"] if k != "passed" and not arms[lbl]["legs"][k]]
                            for lbl in PREFERENCE},
            "production_effect": ("none: the production card's sizing stays standing_8 until its own "
                                  "face adopts the change and prices it; this face answers only whether "
                                  "the label can be made true without fitting"),
        },
        "zeros": {"engine_runs_outside_book": 0, "ledger_trials_added": 0, "network": "zero"},
    }
    out["verdicts"] = {
        "promise": verdict,
        "adopted_arm": adopted,
        "delivered_vol_pct": {lbl: (arms[lbl]["stats"].get("vol") or 0.0) * 100.0 for lbl in arms},
        "standing_costs_pp": (arms["causal_rms"]["vs_standing"]["cagr_pp"]
                              if "vs_standing" in arms["causal_rms"] else None),
    }
    out["sentence"] = _sentence(out, arms)
    return out


def _sentence(out, arms):
    st = arms["standing_8"]["stats"]
    rms = arms["causal_rms"]
    med = arms["causal_median"]
    adopted = out["decision"]["adopted"]
    head = ("这本书承诺 8%% 波动、交付 %.2f%%。" % ((st.get("vol") or 0.0) * 100.0))
    mid = ("只用「已经走完的持仓」学到倍率后，rms 臂交付 %.2f%%（差 %.2fpp），median 臂交付 "
           "%.2f%%（差 %.2fpp）" % ((rms["stats"].get("vol") or 0.0) * 100.0, rms["gap_pp"],
                                     (med["stats"].get("vol") or 0.0) * 100.0, med["gap_pp"]))
    if adopted:
        tail = ("——%s 四条腿全过，年化代价 %+.2fpp（对 standing_8），所以标签可以改成真话。"
                % (adopted, arms[adopted]["vs_standing"]["cagr_pp"]))
    else:
        fails = out["decision"]["failed_legs"]
        tail = ("——没有一条因果臂四条腿全过（rms 未过 %s；median 未过 %s），所以卡片继续报真话里"
                "的坏消息：规则用它自己见过的数据也保不住这个承诺。"
                % (", ".join(fails.get("causal_rms") or []) or "无",
                   ", ".join(fails.get("causal_median") or []) or "无"))
    return head + mid + tail


def _pct(x, fmt="%.2f%%"):
    return "—" if x is None else fmt % (x * 100.0)


def render_page(face: dict) -> str:
    r = face["results"]
    st = r["standing_8"]["stats"]
    L = []
    L.append("# 8% 的承诺，能不能只用「已经见过的数据」保住？")
    L.append("")
    L.append("cell `%s` | evidence_cutoff %s | 判决 **%s**"
             % (face["cell"], face["evidence_cutoff"], face["decision"]["verdict"]))
    L.append("")
    L.append(face["sentence"])
    L.append("")
    L.append("**边界**：这里的「采纳」只关于标签能不能变成真话。生产卡的定仓规则仍是 `standing_8`，"
             "换规则是另一件有各自代价与批准面的决定——本面只回答「不靠拟合、只靠已经见过的数据，"
             "这个承诺能不能保住、代价多少」。")
    L.append("")
    L.append("尺子与父面 `results/etf_book_vol_promise.json` 同源：同一本书（%d 名、%d 日网格、"
             "%gbp/边、目标 %.0f%%），同一 60 日协方差估计；唯一变化是分母里的倍率 m。"
             % (face["book"]["n_hold"], face["book"]["rebal"], face["book"]["cost_bp_side"],
                face["book"]["target_vol"] * 100.0))
    L.append("")
    L.append("## 四条臂")
    L.append("")
    L.append("| 臂 | 说明 | 年化 | 波动 | 夏普 | 最大回撤 | 交付/承诺 |")
    L.append("|---|---|---|---|---|---|---|")
    for lbl in face["arms"]:
        a = r[lbl]
        s = a["stats"]
        L.append("| %s | %s | %s | %s | %.3f | %s | %.2fx |"
                 % (lbl, a["desc"], _pct(s.get("cagr")), _pct(s.get("vol")),
                    s.get("sharpe") or 0.0, _pct(s.get("maxdd")),
                    a["delivered_over_target"] or 0.0))
    L.append("")
    L.append("## 因果倍率学到了什么")
    L.append("")
    L.append("| 臂 | 决策数 | 最终 m | 中位 m | 活跃占比 | 前半 m | 后半 m | 漂移 | 隐含目标 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for lbl in ("causal_median", "causal_rms"):
        m = r[lbl]["multiplier"]
        if not m:
            continue
        L.append("| %s | %d | %.3f | %.3f | %.1f%% | %.3f | %.3f | %.1f%% | %s |"
                 % (lbl, m["decisions"], m["final_m"], m["median_m"],
                    m["active_share"] * 100.0, m["mean_m_first_half"], m["mean_m_second_half"],
                    (m["drift_ratio"] or 0.0) * 100.0, _pct(m["implied_target"])))
    L.append("")
    L.append("## 对 standing_8 的代价（配对块 bootstrap，20 日块 × 1000 抽）")
    L.append("")
    L.append("| 臂 | 年化差 | 区间 | 波动差 | 夏普差 | 回撤差 |")
    L.append("|---|---|---|---|---|---|")
    for lbl in face["arms"]:
        if "vs_standing" not in r[lbl]:
            continue
        v = r[lbl]["vs_standing"]
        ci = v["cagr_ci"]
        L.append("| %s | %+.2fpp | [%+.2f, %+.2f] | %+.2fpp | %+.3f | %+.2fpp |"
                 % (lbl, v["cagr_pp"], ci["lo_pp"], ci["hi_pp"], v["vol_pp"],
                    v["sharpe_delta"], v["maxdd_pp"]))
    L.append("")
    L.append("## 采纳规则（跑之前冻结）")
    L.append("")
    rule = face["rule"]
    L.append("- 全窗交付波动落在 8%% ±%.0fpp，且样本外落在 ±%.0fpp；"
             % (rule["vol_tol_full_pp"], rule["vol_tol_oos_pp"]))
    L.append("- 全窗夏普不比 standing_8 差超过 %.2f；" % rule["sharpe_tol"])
    L.append("- 倍率真正生效的决策占比 ≥ %.0f%%；" % (rule["active_share"] * 100.0))
    L.append("- m 前后半漂移 ≤ %.0f%%；" % (rule["drift_tol"] * 100.0))
    L.append("- 偏好顺序固定：%s。" % " → ".join(rule["preference"]))
    L.append("")
    L.append("逐臂逐腿：")
    L.append("")
    L.append("| 臂 | 全窗带内 | 样本外带内 | 夏普不更差 | 活跃够 | 不漂移 | 结论 |")
    L.append("|---|---|---|---|---|---|---|")
    for lbl in rule["preference"]:
        lg = r[lbl].get("legs")
        if not lg:
            continue
        mark = lambda b: "PASS" if b else "FAIL"  # noqa: E731
        L.append("| %s | %s | %s | %s | %s | %s | %s |"
                 % (lbl, mark(lg["inside_the_band_full"]), mark(lg["inside_the_band_oos"]),
                    mark(lg["sharpe_not_worse"]), mark(lg["active_enough"]),
                    mark(lg["m_does_not_drift"]), "ADOPT" if lg["passed"] else "不采纳"))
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


def _checks(face: dict) -> dict:
    r = face["results"]
    parent = _load(PARENT)
    checks = {}
    # the reuse gate: the standing arm must still be the parent's published arm, bit for bit
    st = r["standing_8"]["stats"]
    pst = parent["standing_60"]["stats"]
    checks["C1_standing_arm_reproduces_the_parent"] = all(
        abs((st.get(k) or 0.0) - (pst.get(k) or 0.0)) <= 1e-9
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    # the wiring pin: a constant ratio must reproduce the parent's in-sample calibrated arm
    pin = r["in_sample_const"]["stats"]
    pcal = parent["standing_calibrated"]["stats"]
    checks["C2_const_ratio_pin_reproduces_the_parent_calibrated_arm"] = all(
        abs((pin.get(k) or 0.0) - (pcal.get(k) or 0.0)) <= 1e-6
        for k in ("cagr", "vol", "sharpe", "maxdd"))
    # a de-levering rule may never take the book above full size
    checks["C3_no_arm_levers_up"] = all(
        (r[lbl]["mean_scale"] is None or 0.0 <= r[lbl]["mean_scale"] <= 1.0)
        for lbl in face["arms"])
    # the multiplier must stay in a sane band (a ratio of 10x would be a broken estimator,
    # not a calibration) -- and it must exist for both causal arms
    checks["C4_multiplier_is_finite_and_sane"] = all(
        r[lbl]["multiplier"] is not None
        and 0.25 <= r[lbl]["multiplier"]["median_m"] <= 4.0
        for lbl in ("causal_median", "causal_rms"))
    # each causal arm must actually deliver less vol than standing (de-lever, not noise)
    checks["C5_causal_arms_shrink_the_book"] = all(
        (r[lbl]["stats"].get("vol") or 1.0) <= (r["standing_8"]["stats"].get("vol") or 0.0) + 1e-12
        for lbl in ("causal_median", "causal_rms"))
    # verdict tokens must be the ones the numbers imply
    expected = ("THE_RULE_CAN_KEEP_ITS_OWN_PROMISE_CAUSALLY" if face["decision"]["adopted"]
                else "CALIBRATION_MOVES_THE_NUMBER_BUT_NOT_INTO_THE_BAND")
    checks["C6_verdict_follows_from_the_legs"] = (face["decision"]["verdict"] == expected)
    return checks


def run() -> int:
    face = derive()
    face["checks"] = _checks(face)
    face["limits"] = [
        "the multiplier is learned from completed holds only; it cannot see the hold it is "
        "sizing, so it lags a regime break by one settlement interval",
        "m is estimated on the equal-weight book the engine actually holds; a weight scheme "
        "that changes mid-hold would need its own settlement logic",
        "the causal arms can only de-lever (cap 1.0); a rule allowed to lever up is a "
        "different, unpriced risk",
        "delivered vol is measured on open-to-open equity; intraday vol is not in this face",
        "the parent's in-sample arm is reproduced only as a pin -- it remains a counterfactual, "
        "never a target to run blind",
    ]
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(PAGE_PATH, "w", encoding="utf-8") as f:
        f.write(render_page(face))
    print("saved", JSON_PATH)
    print("saved", PAGE_PATH)
    print(json.dumps(face["verdicts"], ensure_ascii=False, indent=1))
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
    page = io.open(PAGE_PATH, encoding="utf-8").read() if os.path.exists(PAGE_PATH) else None
    if page is None:
        print("STALE_FACE_MISSING: %s" % PAGE_PATH)
        return 3
    if page != render_page(face):
        print("STALE_PAGE_MISMATCH: page is not a byte-for-byte re-render of the face")
        return 3
    bad = _checks(face)
    bad["C7_stored_checks_reproduce"] = (face.get("checks") == _checks(face))
    failed = [k for k, v in bad.items() if not v]
    if failed:
        print("CHECK FAILED (%d)" % len(failed))
        for k in failed:
            print(" -", k)
        return 4
    print("CHECK OK: %d arms, standings reproduce the parent, verdict re-derived"
          % len(face["arms"]))
    return 0


def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    # L1 the multiplier is causal: corrupting the future must not move past decisions
    n = 400
    idx = pd.bdate_range("2016-01-04", periods=n)
    rng = np.random.default_rng(5)
    rets = pd.DataFrame(rng.normal(0.0, 0.01, size=(n, 3)), index=idx, columns=list("abc"))
    op = 100.0 * np.cumprod(1.0 + rets, axis=0)
    op = pd.DataFrame(op, index=idx, columns=list("abc"))
    import etf_vol_calibration as C

    def drive(openp, horizon):
        cal = C.WalkForwardCalibration(openp, rebal=REBAL, min_obs=MIN_OBS, mode="median")
        path = []
        for i in range(0, horizon, REBAL):
            d = openp.index[min(i, n - 1)]
            cal(0.10, d, ["a", "b", "c"])
            path.append(cal.path[-1]["m"])
        return path

    horizon = 200
    base = drive(op, horizon)
    spoiled = op.copy()
    spoiled.iloc[horizon:] *= 3.0
    after = drive(spoiled, horizon)
    leg("L1 multiplier is causal (future bars cannot move past decisions)", base == after,
        "m path identical over %d decisions" % len(base))

    # L2 with no completed hold the multiplier is exactly 1.0 (published behaviour)
    cal = C.WalkForwardCalibration(op, rebal=REBAL, min_obs=MIN_OBS, mode="median")
    first = cal(0.10, op.index[0], ["a"])
    leg("L2 no history means m = 1.0", abs(first - 1.0) < 1e-15, "m=%.6f" % first)

    # L3 a persistent 2x under-estimate must be learned (m settles above 1.5)
    cal = C.WalkForwardCalibration(op, rebal=REBAL, min_obs=MIN_OBS, mode="median")
    for i in range(0, n - 1, REBAL):
        cal(0.05, op.index[i], ["a", "b", "c"])  # est is half the true 10% vol
    m = cal.path[-1]["m"]
    leg("L3 a 2x under-estimate is learned", m > 1.5, "final m=%.3f" % m)

    # L4 the decision rule is mechanical: a passing arm is adopted, one failed leg is not
    def fake(vol, sharpe, active, drift):
        hist = {"stats": {"vol": 0.105, "sharpe": 0.93},
                "multiplier": {"active_share": active, "drift_ratio": drift}}
        return {"stats": {"vol": vol, "vol_oos": vol, "sharpe": sharpe},
                "multiplier": {"active_share": active, "drift_ratio": drift}}, hist

    good, ref = fake(0.083, 0.92, 0.80, 0.10)
    good["legs"] = _legs(good, ref, good["multiplier"])
    leg("L4a all four legs pass -> adopted", good["legs"]["passed"] is True)
    poor, _ = fake(0.104, 0.92, 0.80, 0.10)
    poor["legs"] = _legs(poor, ref, poor["multiplier"])
    leg("L4b a vol outside the band blocks adoption",
        poor["legs"]["passed"] is False and poor["legs"]["inside_the_band_full"] is False)
    soft, _ = fake(0.083, 0.60, 0.80, 0.10)
    soft["legs"] = _legs(soft, ref, soft["multiplier"])
    leg("L4c a Sharpe shortfall blocks adoption",
        soft["legs"]["passed"] is False and soft["legs"]["sharpe_not_worse"] is False)

    # L5 the drift leg has a floor: a multiplier that halves is not a stable calibration
    drift, _ = fake(0.083, 0.92, 0.80, 0.90)
    drift["legs"] = _legs(drift, ref, drift["multiplier"])
    leg("L5 drift beyond tolerance blocks adoption",
        drift["legs"]["passed"] is False and drift["legs"]["m_does_not_drift"] is False)

    # L6 _multiplier_path arithmetic on a hand-built path
    rows = [{"m": 1.0, "n_obs": 0}, {"m": 2.0, "n_obs": 1},
            {"m": 1.0, "n_obs": 2}, {"m": 2.0, "n_obs": 3}]
    mp = _multiplier_path(rows)
    leg("L6 multiplier path statistics",
        abs(mp["median_m"] - 1.5) < 1e-12 and abs(mp["active_share"] - 50.0 / 100.0) < 1e-12
        and abs(mp["implied_target"] - TARGET / 1.5) < 1e-12,
        "median=%.3f active=%.2f" % (mp["median_m"], mp["active_share"]))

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
