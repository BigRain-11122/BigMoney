"""Does the lever die at a cost this book could ever pay?

`etf_book_concentration_levers` found one knob that clears the year gate: rebal 20 -> 10
days (+1.26 pp/yr, top-2 share 0.6568).  It then doubled the charge to 20 bp/side, the arm
went back to CONDITIONAL, and the face printed the caveat "the pass depends on the cost
assumption, not only on the lever".

That caveat is only an objection if 20 bp is a price this book could actually pay.  Two
faces already know something about that, and neither of them is this one:

  * `etf_book_cost_tape` measured the traded names' own effective spreads for the n12 card
    (5.81 bp/side equivalent, 9.05 bp at each name's 75th percentile) -- so on that book the
    flat 10 bp over-charges;
  * `etf_spread_calibration` showed the daily high/low reading is ~2.4x the instrument's own
    tick resolution, i.e. the CS number is an upper reading, not a quote.

What neither face answers is the question the caveat actually poses: **what does the
rebal=10 arm pay, and at what cost does its gate really flip?**  This face answers both,
on the bond-free book the lever is proposed on.

Nothing is re-implemented.  The panel is built by the same calls
`etf_book_concentration_levers.run` makes, the engine is
`etf_robust_pf.open_to_open_equity`, the tape is `etf_book_cost_tape.tape_spreads` /
`measure` / `equivalent_cost`, the gate is `etf_book_concentration_levers.gate_of`
(which imports `candidate_year_gate`).  Before any lever is priced, the control arm must
reproduce the published `nobond_vt08` book to 0.05 pp CAGR and 0.01 pp on every calendar
year; if it does not, this face prints no verdict at all.

  python scripts/etf_book_lever_cost_truth.py run|check|--selftest
"""
import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_cost_tape as CT
import etf_book_concentration_levers as L

OUT_JSON = os.path.join(ROOT, "results", "etf_book_lever_cost_truth.json")
OUT_MD = os.path.join(ROOT, "research", "ETF-BOOK-LEVER-COST-TRUTH.md")
SCHEMA = "etf_book_lever_cost_truth/v1"

N_HOLD = 5                 # the bond-free control book's own width (levers CONTROL)
REBAL_CONTROL = 20
REBAL_LEVER = 10
COST_ASSUMED = 0.0010      # the card's charge, and the cost the lever was priced at
TARGET_VOL = 0.08
COST_STRESS_BP = 20.0      # the number the caveat in the levers face was made with
MIN_COVER = CT.MIN_COVER   # a decision is priced only if enough of its traded weight has a tape
CAGR_TOL_PP = 0.05         # L.CONTROL_CAGR_TOL, restated in pp for the reader
YEAR_TOL_PP = 0.01

COARSE_BP = [5.0, 8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 40.0]
BISECT_STEPS = 6           # 40/2**6 = 0.63 bp resolution on the bracket

CRITERIA = {
    "book": "bond-free (equity + commodity + convertible), n_hold=5, vol_target=0.08",
    "control_must_reproduce": "results/etf_nobond_vt.json label=nobond_vt08, and every "
                              "published calendar year, before any lever is priced",
    "control_cagr_tol_pp": CAGR_TOL_PP,
    "control_year_tol_pp": YEAR_TOL_PP,
    "gate": "candidate_year_gate, the same frozen checks the levers face uses",
    "pass_state": "ADMIT",
    "breakpoint": "smallest cost (bp/side) at which the rebal=10 arm stops being ADMIT",
    "min_coverage": MIN_COVER,
    "cost_stress_bp_frozen": COST_STRESS_BP,
    "survives_margin": "measured cost must sit below the breakpoint by >= 1.5x",
    "frozen": "written before the first run; the tape and the gate are not tuned here",
}
SURVIVE_MARGIN = 1.5


# --------------------------------------------------------------------------- helpers
def _bp(x):
    return None if x is None else round(float(x) * 1e4, 2)


def const_frame(per_name, index, key):
    """One spread frame per name, held at that name's own percentile all the way through.

    Feeding this to `cost_tape.measure` reuses the money/turnover arithmetic instead of
    re-weighting percentiles by hand a second time (the r1450 class of drift).
    """
    cols = {s: np.full(len(index), float(v[key])) for s, v in per_name.items()}
    if not cols:
        return pd.DataFrame(index=index)
    return pd.DataFrame(cols, index=index)


def tape_cost_bp(close, openp, amt, score, spreads, rebal):
    """Turnover-weighted equivalent cost this arm would pay on the tape, plus coverage."""
    rows, _sp = CT.measure(close, openp, amt, score, spreads, cost=COST_ASSUMED,
                           target=TARGET_VOL, n_hold=N_HOLD, rebal=rebal)
    usable = [r for r in rows if r["turn"] > 0 and r["coverage"] >= MIN_COVER]
    dropped = [r for r in rows if r["turn"] > 0 and r["coverage"] < MIN_COVER]
    eq = CT.equivalent_cost(usable)
    traded = set()
    for r in usable:
        traded |= set(r["dws"])
    return {"eq": eq, "usable": len(usable), "dropped": len(dropped),
            "traded": traded,
            "decisions": len(rows),
            "min_coverage": (min([r["coverage"] for r in usable]) if usable else None)}


def price_arm(close, openp, amt, score, rebal, cost, control_cagr):
    ser, turn = R.open_to_open_equity(close, openp, amt, score, rebal, N_HOLD, cost,
                                      vol_target=TARGET_VOL)
    r = L.row_result("rebal=%d@%.1fbp" % (rebal, cost * 1e4), "rebal", rebal, ser, turn,
                     control_cagr)
    r["cost_bp"] = _bp(cost)
    r["passes"] = (r["verdict"] == "ADMIT")
    r["top2_share"] = r["year_metrics"].get("top2_share")
    return r


def first_failure(ladder):
    """The first row in a cost ladder that is not ADMIT, with the row before it."""
    prev = None
    for r in ladder:
        if not r["passes"]:
            return prev, r
        prev = r
    return prev, None


def monotone(ladder):
    """A passing row after a failing row means the gate is not monotone in cost."""
    seen_fail = False
    for r in ladder:
        if not r["passes"]:
            seen_fail = True
        elif seen_fail:
            return False
    return True


# --------------------------------------------------------------------------- run
def run():
    t0 = time.time()
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    print("bond-free universe %d (flips repaired %d, bars %d)"
          % (len(cols), n_flip, close.shape[0]), flush=True)
    cl, op, am = close[cols], openp[cols], amt[cols]

    # ---- control must reproduce the published book before anything is claimed
    control = price_arm(cl, op, am, sc, REBAL_CONTROL, COST_ASSUMED, float("nan"))
    published_cagr = None
    if os.path.exists(L.CONTROL_RECEIPT):
        with io.open(L.CONTROL_RECEIPT, encoding="utf-8") as f:
            rec = json.load(f)
        for r in rec.get("runs", []):
            if r.get("label") == "nobond_vt08":
                published_cagr = float(r["cagr"]) * 100.0
                break
    gaps = {}
    pub_years = L.published_yearly_rows() or {}
    for y, want_pct in pub_years.items():
        got = next((r["net_pct"] for r in control["years"] if r["year"] == y), None)
        if got is None or abs(got - want_pct) > YEAR_TOL_PP:
            gaps[y] = None if got is None else round(got - want_pct, 4)
    reproduces = bool(published_cagr is not None
                      and abs(control["cagr_pct"] - published_cagr) <= CAGR_TOL_PP
                      and pub_years and not gaps)
    print("control cagr %.4f vs published %r year_gaps=%s reproduces=%s"
          % (control["cagr_pct"], published_cagr, gaps, reproduces), flush=True)
    if not reproduces:
        print("[ABORT] control does not reproduce nobond_vt08 -- no verdict printed",
              flush=True)
        return 2

    # ---- the tape
    prices = E._dedupe(E._load_prices())
    spreads = CT.tape_spreads(prices, cols)
    if spreads.empty:
        print("[ABORT] no tape: bond-free columns carry no high/low", flush=True)
        return 2
    print("tape symbols %d of %d" % (spreads.shape[1], len(cols)), flush=True)

    by_rebal = {}
    traded_by_rebal = {}
    for rebal in (REBAL_CONTROL, REBAL_LEVER):
        d = tape_cost_bp(cl, op, am, sc, spreads, rebal)
        traded_by_rebal[rebal] = d["traded"]
        eq = d["eq"]
        by_rebal[rebal] = {
            "rebal": rebal,
            "equivalent_cost_bp": _bp(eq["equivalent_cost"]),
            "turnover_total": round(float(eq["turnover"]), 4),
            "cost_money_total": round(float(eq["money"]), 6),
            "decisions": d["decisions"], "priced": d["usable"],
            "dropped_low_coverage": d["dropped"],
            "min_coverage": (None if d["min_coverage"] is None
                             else round(float(d["min_coverage"]), 4)),
            "traded_names": len(d["traded"]),
        }
        print("  rebal %2d equivalent %.2f bp (turn %.2f, priced %d/%d, names %d)"
              % (rebal, by_rebal[rebal]["equivalent_cost_bp"] or 0.0,
                 by_rebal[rebal]["turnover_total"], d["usable"], d["decisions"],
                 len(d["traded"])), flush=True)

    meas_bp = by_rebal[REBAL_LEVER]["equivalent_cost_bp"]
    if not meas_bp or meas_bp <= 0:
        print("[ABORT] the lever arm cannot be priced on the tape", flush=True)
        return 2

    # the same arm with every name at its own 75th percentile instead of its median reading
    per_name = CT.name_percentiles(spreads, traded_by_rebal[REBAL_LEVER])
    upper = None
    upper_bp = None
    if per_name:
        frame = const_frame(per_name, cl.index, "p75")
        d_up = tape_cost_bp(cl, op, am, sc, frame, REBAL_LEVER)
        upper_bp = _bp(d_up["eq"]["equivalent_cost"])
        upper = {"equivalent_cost_bp": upper_bp,
                 "priced": d_up["usable"], "names": len(per_name)}
        print("  rebal %2d at every name's p75: %.2f bp" % (REBAL_LEVER, upper_bp or 0.0),
              flush=True)

    # ---- the ladder: what the gate says at each cost, and where it flips
    ladder = [price_arm(cl, op, am, sc, REBAL_LEVER, b / 1e4, control["cagr_pct"])
              for b in COARSE_BP]
    for r in ladder:
        print("  %6.1f bp  cagr %7.4f  sharpe %5.3f  top2 %.4f  %s"
              % (r["cost_bp"], r["cagr_pct"], r["sharpe"], r["top2_share"], r["verdict"]),
              flush=True)
    mono = monotone(ladder)
    prev_ok, first_bad = first_failure(ladder)

    breakpoint = None
    bracket = None
    if prev_ok is not None and first_bad is not None:
        lo, hi = prev_ok["cost_bp"], first_bad["cost_bp"]
        for _ in range(BISECT_STEPS):
            mid = (lo + hi) / 2.0
            r = price_arm(cl, op, am, sc, REBAL_LEVER, mid / 1e4, control["cagr_pct"])
            if r["passes"]:
                lo = mid
            else:
                hi = mid
        breakpoint = {"last_pass_bp": round(lo, 2), "first_fail_bp": round(hi, 2),
                      "resolution_bp": round(hi - lo, 2)}
        bracket = [lo, hi]
        print("  breakpoint: passes at %.2f bp, fails at %.2f bp"
              % (lo, hi), flush=True)
    elif prev_ok is not None and first_bad is None:
        breakpoint = {"last_pass_bp": prev_ok["cost_bp"], "first_fail_bp": None,
                      "resolution_bp": None, "note": "still ADMIT at the top of the ladder"}
    else:
        breakpoint = {"last_pass_bp": None, "first_fail_bp": (first_bad or {}).get("cost_bp"),
                      "resolution_bp": None, "note": "not ADMIT even at the bottom of the ladder"}

    at_measured = price_arm(cl, op, am, sc, REBAL_LEVER, meas_bp / 1e4, control["cagr_pct"])
    at_upper = (price_arm(cl, op, am, sc, REBAL_LEVER, upper_bp / 1e4, control["cagr_pct"])
                if upper_bp else None)
    at_stress = next((r for r in ladder if r["cost_bp"] == COST_STRESS_BP), None)

    bp_pass = breakpoint.get("last_pass_bp")
    if bp_pass is None:
        verdict = "LEVER_NEVER_PASSES_ON_THIS_TAPE"
    elif meas_bp >= bp_pass:
        verdict = "LEVER_IS_COST_FRAGILE_AT_REAL_PRICES"
    elif meas_bp * SURVIVE_MARGIN <= bp_pass:
        verdict = "LEVER_SURVIVES_THE_TAPE_WITH_MARGIN"
    else:
        verdict = "LEVER_PASSES_AT_MEASURED_COST_BUT_THIN"

    payload = {
        "schema": SCHEMA,
        "script": "scripts/etf_book_lever_cost_truth.py",
        "face": "results/etf_book_lever_cost_truth.json",
        "evidence_cutoff": str(close.index[-1].date()),
        "question": ("the levers face rejected rebal=10 at a made-up 20 bp/side -- what does"
                     " that arm pay on its own tape, and at what cost does its gate flip?"),
        "engine": ("etf_composite_pf.build_panel/build_score + etf_equity_alpha.repair_flips"
                   " + etf_robust_pf.open_to_open_equity, the calls"
                   " etf_book_concentration_levers.run makes; gate = its gate_of()"),
        "estimator": "etf_book_cost_tape Corwin-Schultz tape, turnover-weighted, 60% coverage floor",
        "criteria": CRITERIA,
        "panel": {"symbols": int(len(cols)), "bars": int(close.shape[0]),
                  "flip_prints_repaired": int(n_flip or 0),
                  "tape_symbols": int(spreads.shape[1]),
                  "last_bar": str(close.index[-1].date())},
        "control": {"cagr_pct": control["cagr_pct"], "sharpe": control["sharpe"],
                    "verdict": control["verdict"],
                    "published_cagr_pct": (None if published_cagr is None
                                           else round(published_cagr, 4)),
                    "cagr_gap_pp": (None if published_cagr is None
                                    else round(control["cagr_pct"] - published_cagr, 4)),
                    "year_gaps_pp": gaps, "reproduces_published": reproduces,
                    "tolerance_pp": {"cagr": CAGR_TOL_PP, "year": YEAR_TOL_PP}},
        "tape_cost": {str(k): v for k, v in by_rebal.items()},
        "upper_p75": upper,
        "ladder": [{k: r[k] for k in ("arm", "cost_bp", "cagr_pct", "sharpe", "maxdd_pct",
                                      "turnover", "top2_share", "verdict")}
                   for r in ladder],
        "ladder_monotone_in_cost": mono,
        "breakpoint": breakpoint,
        "at_measured_cost": {k: at_measured[k] for k in ("cost_bp", "cagr_pct", "sharpe",
                                                         "maxdd_pct", "turnover",
                                                         "top2_share", "verdict")},
        "at_upper_p75": (None if at_upper is None else
                         {k: at_upper[k] for k in ("cost_bp", "cagr_pct", "sharpe",
                                                   "maxdd_pct", "top2_share", "verdict")}),
        "at_frozen_stress_20bp": (None if at_stress is None else
                                  {k: at_stress[k] for k in ("cost_bp", "cagr_pct",
                                                             "sharpe", "top2_share",
                                                             "verdict")}),
        "stress_multiple_of_measured": (None if not meas_bp else
                                        round(COST_STRESS_BP / meas_bp, 2)),
        "verdict": verdict,
        "honest": [
            "the tape is a high/low estimator, not a quote tape: it is an upper reading of "
            "the effective spread (etf_spread_calibration measured ~2.4x for the daily reading), "
            "so a measured cost above the breakpoint would be strong evidence, and a measured "
            "cost below it is the weaker claim this face makes",
            "the gate is one frozen rule (candidate_year_gate) on one book; a different "
            "safer gate would move the breakpoint and this face does not re-tune it",
            "the breakpoint is located by bisection, which assumes the gate is monotone in "
            "cost between the bracket endpoints; the coarse ladder is printed so a reader can "
            "see whether that assumption held across the whole range",
        ],
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    payload["sentence"] = sentence(payload)
    write_json(payload)
    write_md(payload)
    print(payload["verdict"], flush=True)
    print(payload["sentence"], flush=True)
    return 0


def sentence(p):
    """中文一句话：面是给中文 CEO 页读的（r1582）。"""
    b = p["breakpoint"]
    meas = p["tape_cost"][str(REBAL_LEVER)]["equivalent_cost_bp"]
    up = (p.get("upper_p75") or {}).get("equivalent_cost_bp")
    last = b.get("last_pass_bp")
    first = b.get("first_fail_bp")
    head = ("rebal=10 这条臂在它自己成交的那些名字上，按各名高低价量出来的成本是 %.2f bp/边"
            "（每名取自己 p75 的上界口径 %s bp），"
            % (meas or 0.0, ("%.2f" % up) if up else "不可测"))
    if last is None:
        return head + "而它在整段成本阶梯上都不是 ADMIT。"
    if first is None:
        return (head + "阶梯顶端 %.1f bp 处它仍然是 ADMIT——破门点在这条阶梯之外。"
                % last)
    tail = ("它的门在 %.2f 与 %.2f bp/边 之间翻转，所以当时那个 20 bp 压力测试"
            "相当于实测成本的 %.1f 倍"
            % (last, first, (p.get("stress_multiple_of_measured") or 0)))
    if p["verdict"] == "LEVER_SURVIVES_THE_TAPE_WITH_MARGIN":
        return (head + tail + "——实测离破门点还有 %.2f 倍余量，"
                "「过门取决于成本假设」这句话加上价格刻度后不成立。"
                % ((last or 0) / (meas or 1)))
    if p["verdict"] == "LEVER_PASSES_AT_MEASURED_COST_BUT_THIN":
        return (head + tail + "——实测成本过得去，但余量不到 %.1f 倍。" % SURVIVE_MARGIN)
    return head + tail + "——这条杠杆活不过磁带上量到的价格。"


# --------------------------------------------------------------------------- io
def write_json(p):
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(p, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")


def write_md(p):
    rows = []
    for r in p["ladder"]:
        rows.append("| %.1f | %+.2f%% | %.3f | %s | %s |"
                    % (r["cost_bp"], r["cagr_pct"], r["sharpe"],
                       ("%.4f" % r["top2_share"]) if r["top2_share"] is not None else "—",
                       r["verdict"]))
    b = p["breakpoint"]
    am = p["at_measured_cost"]
    lines = [
        "# 那条杠杆死在 20bp，可这个本子真的付得起 20bp 吗",
        "",
        "> 面：`results/etf_book_lever_cost_truth.json`（`evidence_cutoff=%s`）· 工具："
        "`scripts/etf_book_lever_cost_truth.py`（run / check / selftest）"
        % p["evidence_cutoff"],
        "> 上游：`etf_book_concentration_levers`（判决留了一句「过门取决于成本假设」）"
        "× `etf_book_cost_tape` / `etf_spread_calibration`（价差是量出来的，不是假设的）",
        "",
        "## 一句话",
        "",
        p["sentence"],
        "",
        "## 为什么这一格之前没人答",
        "",
        "杠杆面做成本压力测试时把收费翻倍到 20 bp/边，臂就掉回 CONDITIONAL，于是它在判决里写下"
        "「过门取决于成本假设」。可**「20bp」本身从来没被量过**——那是把假设值乘二，"
        "不是这本子真会付的钱。价差面已经给出了答案的另一半（n12 卡实测 5.81 bp/边、"
        "各名 p75 口径 9.05 bp），但那是另一本书。这一格把两件事接上：**这条臂自己成交的那些名字，"
        "按它们自己的高低价算，付多少；它的门又在多少 bp 处才真的翻。**",
        "",
        "## 读数",
        "",
        "| 口径 | rebal=20（对照） | rebal=10（杠杆臂） |",
        "|---|---|---|",
        "| 等效成本（量出来的，bp/边） | %s | %s |"
        % ("%.2f" % (p["tape_cost"]["20"]["equivalent_cost_bp"] or 0),
           "%.2f" % (p["tape_cost"]["10"]["equivalent_cost_bp"] or 0)),
        "| 定价到的决策数 / 总决策 | %d / %d | %d / %d |"
        % (p["tape_cost"]["20"]["priced"], p["tape_cost"]["20"]["decisions"],
           p["tape_cost"]["10"]["priced"], p["tape_cost"]["10"]["decisions"]),
        "| 累计换手 | %.2f | %.2f |"
        % (p["tape_cost"]["20"]["turnover_total"], p["tape_cost"]["10"]["turnover_total"]),
        "| 成交过的名字数 | %d | %d |"
        % (p["tape_cost"]["20"]["traded_names"], p["tape_cost"]["10"]["traded_names"]),
        "",
        "杠杆臂在**实测成本 %s bp** 上的判决：CAGR %+.2f%% / 夏普 %.3f / 最大回撤 %.2f%% / "
        "top-2 %.4f / **%s**。"
        % ("%.2f" % (am["cost_bp"] or 0), am["cagr_pct"], am["sharpe"], am["maxdd_pct"],
           am["top2_share"] or 0.0, am["verdict"]),
        "",
        "成本阶梯（同一条臂，只换收费）：",
        "",
        "| bp/边 | CAGR | 夏普 | top-2 | 判词 |",
        "|---|---|---|---|---|",
    ] + rows + [
        "",
        "**破门点**：最后一次 ADMIT 在 **%s bp**，第一次非 ADMIT 在 **%s bp**"
        "（二分分辨率 %s bp；阶梯全程单调=%s）。"
        % (b.get("last_pass_bp"), b.get("first_fail_bp"),
           b.get("resolution_bp"), p.get("ladder_monotone_in_cost")),
        "",
        "## 怎么读这张表",
        "",
        "- **「取决于成本假设」这句话本身要有一个价格刻度。** 20 bp 是实测成本的 "
        "**%s 倍**；如果这个倍数不在真实价格里出现，那么「成本一翻就掉门」不是风险，"
        "是压力测试的写法。" % (p.get("stress_multiple_of_measured") or 0),
        "- **实测成本是上界，不是下界。** 高低价估计把当日波动也算进价差，"
        "`etf_spread_calibration` 量过日线读数是工具自己刻度的 ~2.4 倍。所以「实测 < 破门点」"
        "是一个**偏保守**的结论，而「实测 > 破门点」才是硬证据。",
        "- **换手翻倍不等于成本翻倍。** 10 日调仓换手总量比 20 日高多少，看表里两列的换手，"
        "不要用「调仓次数 ×2」推。",
        "",
        "## 未验证（如实）",
        "",
    ] + ["- " + h for h in p["honest"]] + [
        "",
        "## 判负/重开条件",
        "",
        "这条杠杆若要在生产上被采纳，还须过：①集中度门之外的年门（本面直接用的是同一冻结门）；"
        "②容量面（12 只 / 2,000 万本金口径）；③实盘前的人工终审。任一不成立，保持 CONDITIONAL。",
        "",
    ]
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


# --------------------------------------------------------------------------- check
def check():
    if not os.path.exists(OUT_JSON):
        print("CHECK MISSING face")
        return 1
    with io.open(OUT_JSON, encoding="utf-8") as f:
        p = json.load(f)
    bad = 0
    if not p.get("control", {}).get("reproduces_published"):
        print("CHECK FAILED control did not reproduce the published book")
        bad += 1
    if p.get("evidence_cutoff") is None:
        print("CHECK FAILED face carries no evidence_cutoff")
        bad += 1
    b = p.get("breakpoint") or {}
    if b.get("last_pass_bp") is not None and b.get("first_fail_bp") is not None:
        if not (b["first_fail_bp"] > b["last_pass_bp"]):
            print("CHECK FAILED breakpoint bracket is inverted")
            bad += 1
    if not p.get("verdict"):
        print("CHECK FAILED no verdict")
        bad += 1
    print("CHECK OK" if bad == 0 else "CHECK %d problem(s)" % bad)
    return 0 if bad == 0 else 1


# --------------------------------------------------------------------------- selftest
def selftest():
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, ""))
        except AssertionError as exc:
            legs.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001 - a broken leg is the point
            legs.append((name, False, "%s: %s" % (type(exc).__name__, exc)))

    def l1():
        # zero turnover cannot be priced: printing 0.0 would read as "free"
        assert CT.equivalent_cost([])["equivalent_cost"] is None
        assert CT.equivalent_cost([{"turn": 0.0, "money": 0.0, "covered": 0.0}])[
            "equivalent_cost"] is None

    def l2():
        eq = CT.equivalent_cost([{"turn": 2.0, "money": 1.0, "covered": 2.0}])
        assert abs(eq["equivalent_cost"] - 0.5) < 1e-12, eq

    def l3():
        # the CS estimator reads a range, not a quote: a 1% band must read positive,
        # a flat line must read zero
        idx = pd.bdate_range("2026-01-01", periods=80)
        base = pd.Series(np.linspace(10.0, 10.8, 80), index=idx)
        wide = CT.cs_spread(base * 1.005, base * 0.995)
        flat = CT.cs_spread(base, base)
        assert float(wide.dropna().iloc[-1]) > 0.0
        assert abs(float(flat.dropna().iloc[-1])) < 1e-12

    def l4():
        # a symbol without high/low contributes nothing rather than a fake zero
        prices = {"A": pd.DataFrame({"close": [1.0, 1.1]})}
        out = CT.tape_spreads(prices, ["A"])
        assert out.empty, out.shape

    def l5():
        # the breakpoint search must return the bracket whose upper end fails
        fake = [{"cost_bp": c, "passes": c < 13.0} for c in COARSE_BP]
        prev, bad = first_failure(fake)
        assert prev["cost_bp"] == 12.0 and bad["cost_bp"] == 15.0, (prev, bad)
        assert monotone(fake)

    def l6():
        # a passing row after a failing row is not monotone and must be caught
        fake = [{"cost_bp": 5.0, "passes": True}, {"cost_bp": 8.0, "passes": False},
                {"cost_bp": 10.0, "passes": True}]
        assert not monotone(fake)
        prev, bad = first_failure(fake)
        assert bad["cost_bp"] == 8.0

    def l7():
        # the constant frame holds each name at its own percentile, on the panel's index
        idx = pd.bdate_range("2026-01-01", periods=3)
        f = const_frame({"A": {"p75": 0.002}, "B": {"p75": 0.001}}, idx, "p75")
        assert list(f.columns) == ["A", "B"]
        assert np.allclose(f["A"].to_numpy(), 0.002) and len(f) == 3
        assert const_frame({}, idx, "p75").empty

    def l8():
        # the frozen stress multiple is at least the assumed charge -- a sanity read
        assert COST_STRESS_BP >= COST_ASSUMED * 1e4
        assert SURVIVE_MARGIN > 1.0

    for name, fn in [
        ("equivalent cost refuses to price zero turnover", l1),
        ("equivalent cost is money over turnover", l2),
        ("CS tape reads a band as positive and a flat line as zero", l3),
        ("a symbol with no high/low adds no column", l4),
        ("the first failure is the bracket's upper end", l5),
        ("a pass after a fail is flagged non-monotone", l6),
        ("the constant frame is per name, on the panel index", l7),
        ("the frozen ladder/bracket constants are self-consistent", l8),
    ]:
        leg(name, fn)

    ok = sum(1 for _n, p, _e in legs if p)
    for name, passed, err in legs:
        print("%s  %s%s" % ("PASS" if passed else "FAIL", name,
                            "" if passed else " -- " + err))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = (argv[0] if argv else "run").lstrip("-")
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd != "run":
        print(__doc__)
        return 2
    return run()


if __name__ == "__main__":
    sys.exit(main())
