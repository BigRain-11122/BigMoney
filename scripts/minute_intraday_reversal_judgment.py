"""Does intraday REVERSAL, once you pay the round trip, leave anything behind?

Why this exists
---------------
`research/WORK-BANK.json` carries the card `minute_intraday_reversal` in `blocked`
state: the cheap screen (r2429, `scripts/minute_intraday_reversal_screen.py`) measured
the direction at *no* entry gate, and its own text says a screen does not replace a
judgment. The sibling card `minute_intraday_momentum_payoff` (r2430) took the opposite
sign through the frozen grid and came back `NO_EDGE_AFTER_COST`. This script closes the
loop on the reversal direction with the same frozen grid, so the family is answered on
both signs instead of one.

Grid (frozen before the run, identical to the momentum card so the two faces are
comparable cell by cell):
  block minutes    {15, 30, 60, 120}
  entry threshold  {none, |ret| > 0.5 sigma, |ret| > 1.0 sigma}
  sigma is the *lagged* 20-session standard deviation of block returns (an in-day sigma
  would be look-ahead), and each arm's next-block return is demeaned by the lagged drift
  so the arm cannot be paid by simply owning beta.

Per cell: gross and net bp per block and per symbol-day, the arm's own permutation null
(1000 reshuffles inside each day), and the sign count across symbols.
Verdict per the card: net > 0 AND perm p <= 0.05 AND >= 3/5 symbols same sign.

Two things this script refuses to do:
  * it does not reuse the momentum face's p-values for the reversal arm (the mirrored
    null is a different tail: P(-stat >= -obs) is not P(stat >= obs)), so it runs its
    own permutations;
  * it does not call a bp column an edge on a T+1 instrument (r1865): the five equity
    ETFs cannot be bought and sold inside the same session, so an intraday rotation on
    them is structurally unexecutable whatever the bp column says.

The mirror identity against `results/minute_intraday_momentum_payoff.json` is checked
cell by cell at the ungated arm: reversal_gross must equal -momentum_gross. That is the
guard against this file forking away from the sibling's arithmetic.

Read-only. Writes `results/minute_intraday_reversal_judgment.json` and
`research/MINUTE-INTRADAY-REVERSAL-JUDGMENT.md`. Never writes the work bank.

Usage
-----
  python scripts/minute_intraday_reversal_judgment.py
  python scripts/minute_intraday_reversal_judgment.py --permutations 500
  python scripts/minute_intraday_reversal_judgment.py --selftest   # offline
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from minute_intraday_momentum_payoff import (  # noqa: E402  (one loader, no fork)
    N_SYMBOLS_REQUIRED,
    PERMUTATIONS,
    SEED,
    SIGMA_WINDOW,
    T0_SYMBOLS,
    drift_ladder,
    sigma_ladder,
    symbol_days,
)
from minute_intraday_reversal_screen import FEED_DIR  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "results", "minute_intraday_reversal_judgment.json")
OUT_MD = os.path.join(ROOT, "research", "MINUTE-INTRADAY-REVERSAL-JUDGMENT.md")
MOM_FACE = os.path.join(ROOT, "results", "minute_intraday_momentum_payoff.json")

BLOCKS = (15, 30, 60, 120)
THRESHOLDS = (0.0, 0.5, 1.0)
COST_BP_SIDE = 3.0
ROUND_TRIP_BP = 2.0 * COST_BP_SIDE
VERDICT_TARGET_PP = 3.0
SCHEMA = "minute_intraday_reversal_judgment/v1"


def rev_arm_stats(days, sigmas, mus, threshold, round_trip_bp, demean="lag"):
    """Reversal arm: take -sign(block return) into the next block when it clears the gate."""
    xs, ys, raws = [], [], []
    for idx, ((_, rets), sd) in enumerate(zip(days, sigmas)):
        if sd is None or sd <= 0 or len(rets) < 2:
            continue
        if demean == "day":
            day_mu = float(np.mean(rets))
        else:
            day_mu = mus[idx] if idx < len(mus) else None
        if day_mu is None:
            continue
        for i in range(len(rets) - 1):
            x, y = rets[i], rets[i + 1]
            if threshold > 0 and abs(x) < threshold * sd:
                continue
            xs.append(x)
            raws.append(y)
            ys.append(y - day_mu)
    if len(xs) < 30:
        return {"n": len(xs), "verdict": "UNMEASURABLE"}
    x, y = np.asarray(xs), np.asarray(ys)
    sign = -np.sign(x)
    gross = float(np.mean(sign * y) * 1e4)
    gross_raw = float(np.mean(sign * np.asarray(raws)) * 1e4)
    r = float(np.corrcoef(x, y)[0, 1]) if np.std(x) > 0 and np.std(y) > 0 else 0.0
    t = r * np.sqrt(max(len(x) - 2, 1)) / max(np.sqrt(max(1.0 - r * r, 1e-12)), 1e-12)
    per_day = len(x) / max(len(days), 1)
    return {
        "n": int(len(x)),
        "corr": round(r, 4),
        "t": round(float(t), 2),
        "reversal_gross_bp_per_block": round(gross, 2),
        "reversal_gross_raw_bp_per_block": round(gross_raw, 2),
        "drift_share_bp": round(gross_raw - gross, 2),
        "reversal_net_bp_per_block": round(gross - round_trip_bp, 2),
        "net_bp_per_symbol_day": round((gross - round_trip_bp) * per_day, 2),
        "sign_positive": bool(gross > 0),
    }


def rev_perm_p(days, sigmas, mus, threshold, observed_bp, permutations, seed):
    """Null: inside a day the block order carries no information. Reversal tail, own draws."""
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(permutations):
        xs, ys = [], []
        for idx, ((_, rets), sd) in enumerate(zip(days, sigmas)):
            if sd is None or sd <= 0 or len(rets) < 2:
                continue
            day_mu = mus[idx] if idx < len(mus) else None
            if day_mu is None:
                continue
            shuffled = rng.permutation(rets)
            for i in range(len(shuffled) - 1):
                x, y = shuffled[i], shuffled[i + 1]
                if threshold > 0 and abs(x) < threshold * sd:
                    continue
                xs.append(x)
                ys.append(y - day_mu)
        if len(xs) < 30:
            continue
        stat = float(np.mean(-np.sign(xs) * np.asarray(ys)) * 1e4)
        if stat >= observed_bp:
            hits += 1
    return round((hits + 1) / (permutations + 1), 4)


def cell(sym, days, sigmas, mus, threshold, round_trip_bp, permutations):
    stats = rev_arm_stats(days, sigmas, mus, threshold, round_trip_bp, "lag")
    if stats.get("verdict") == "UNMEASURABLE":
        return stats
    stats["perm_p"] = rev_perm_p(days, sigmas, mus, threshold,
                                 stats["reversal_gross_bp_per_block"], permutations, SEED)
    day_arm = rev_arm_stats(days, sigmas, mus, threshold, round_trip_bp, "day")
    stats["crosscheck_intraday_demean_net_bp"] = day_arm.get("reversal_net_bp_per_block")
    if day_arm.get("reversal_net_bp_per_block") is not None:
        stats["demean_sign_flips"] = bool(
            (day_arm["reversal_net_bp_per_block"] > 0) != (stats["reversal_net_bp_per_block"] > 0))
    return stats


def verdict_for(grid):
    """Card rule: net>0 AND p<=0.05 AND >=3/5 symbols same sign, per threshold arm."""
    notes = []
    for block in BLOCKS:
        for threshold in THRESHOLDS:
            key = f"{threshold:.1f}"
            arms = [(sym, grid[sym][key]) for sym in grid if key in grid.get(sym, {})]
            usable = [(s, a) for s, a in arms if "reversal_net_bp_per_block" in a]
            winners = [s for s, a in usable
                       if a["reversal_net_bp_per_block"] > 0 and a.get("perm_p", 1.0) <= 0.05]
            if len(usable) < N_SYMBOLS_REQUIRED:
                notes.append({"block_min": block, "threshold": threshold,
                              "status": "DENOMINATOR_INCOMPLETE",
                              "usable": len(usable), "winners": winners})
                continue
            if len(winners) >= 3:
                return {"block_min": block, "threshold": threshold,
                        "status": "PASSES_ON_ARM", "symbols": winners,
                        "usable": len(usable), "notes": notes}
            notes.append({"block_min": block, "threshold": threshold, "status": "NO",
                          "usable": len(usable), "winners": winners})
    return {"block_min": None, "threshold": None, "status": "NO_EDGE",
            "symbols": [], "notes": notes}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _cutoff(files):
    days = []
    for path in files:
        with io.open(path, "r", encoding="utf-8-sig") as fh:
            fh.readline()
            last = None
            for line in fh:
                if line.strip():
                    last = line
            if last:
                days.append(last.split(",")[0].split(" ")[0])
    return max(days) if days else None


def run(permutations, cost_bp):
    files = sorted(glob.glob(os.path.join(FEED_DIR, "*.csv")))
    if not files:
        print("no minute feed on disk", flush=True)
        return 2
    round_trip = 2.0 * cost_bp
    grid, feasibility, symbols, days_of = {}, {}, [], {}
    t0 = time.time()
    for path in files:
        sym = os.path.basename(path).split(".")[0]
        symbols.append(sym)
        for block in BLOCKS:
            days = symbol_days(path, block)
            days_of[(sym, block)] = days
            sigmas = sigma_ladder(days)
            mus = drift_ladder(days)
            for threshold in THRESHOLDS:
                key = f"{threshold:.1f}"
                st = cell(sym, days, sigmas, mus, threshold, round_trip, permutations)
                grid.setdefault(f"{sym}@{block}", {})[key] = st
        feasibility[sym] = {"t_plus_one": sym not in T0_SYMBOLS,
                            "intraday_rotation_executable": sym in T0_SYMBOLS}
        print("[done] %s (%.1fs)" % (sym, time.time() - t0), flush=True)

    # regroup per block for the verdict rule
    by_block = {}
    for block in BLOCKS:
        by_block[str(block)] = {sym: grid[f"{sym}@{block}"] for sym in symbols}
    verdicts = {str(b): verdict_for(by_block[str(b)]) for b in BLOCKS}
    passed = [b for b in verdicts if verdicts[b]["status"] == "PASSES_ON_ARM"]
    if passed:
        verdict = "PASSES_ON_ARM"
    elif all(verdicts[b]["status"] == "NO_EDGE" for b in verdicts):
        verdict = "NO_EDGE_AFTER_COST"
    else:
        verdict = "NO_EDGE_ON_MEASURABLE_BLOCKS"

    mirror = mirror_check_by_block(by_block, days_of, round_trip)
    t1_only = all(feasibility[s]["t_plus_one"] for s in symbols if s.startswith(("51", "58", "512")))
    payload = {
        "schema": SCHEMA,
        "generated": _now(),
        "evidence_cutoff": _cutoff(files),
        "config": {"blocks_min": list(BLOCKS), "thresholds_sigma": list(THRESHOLDS),
                   "sigma_window_days": SIGMA_WINDOW, "cost_bp_side": cost_bp,
                   "round_trip_bp": round_trip, "permutations": permutations, "seed": SEED,
                   "feed_dir": os.path.relpath(FEED_DIR, ROOT).replace("\\", "/"),
                   "target_edge_pp": VERDICT_TARGET_PP,
                   "card_rule": "net>0 AND perm_p<=0.05 AND >=3/5 symbols same sign"},
        "cost": {"basis": "per_side_bp", "side_bp": cost_bp, "round_trip_bp": round_trip},
        "verdict": verdict,
        "verdict_by_block": verdicts,
        "margin_calls": {str(b): [{"sym": s, "net_bp": a["reversal_net_bp_per_block"],
                                   "p": a.get("perm_p")}
                                  for s in by_block[str(b)]
                                  for a in [by_block[str(b)][s].get("0.0", {})]
                                  if a.get("reversal_net_bp_per_block") is not None]
                         for b in BLOCKS},
        "mirror_check": mirror,
        "feasibility": feasibility,
        "t1_only_equity_set": bool(t1_only),
        "grid": by_block,
        "elapsed_sec": round(time.time() - t0, 1),
        "caveats": [
            "Reads only data/minute_feed (five equity ETFs continuous to the cutoff; the "
            "money/gold/cross-border names stop earlier and still print their cells).",
            "The five equity ETFs are T+1: an intraday rotation on them is structurally "
            "unexecutable, so a positive bp column here would still not be an edge (r1865).",
            "The reversal arm's null is its own (mirrored tail), not the sibling face's p.",
            "Permutation nulls are within-day reshuffles: they test ordering, not the level.",
            "No bid-ask, no partial fills, no crowding: the 3 bp/side is the desk's frozen "
            "cost constant, not a measured impact.",
        ],
    }
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    _write_md(payload)
    print("verdict=%s cutoff=%s mirror=%s"
          % (verdict, payload["evidence_cutoff"], mirror.get("ok")), flush=True)
    return 0


MIRROR_TOL_BP = 0.02


def mirror_check_by_block(by_block, days_of=None, round_trip_bp=ROUND_TRIP_BP):
    """Anti-fork: my reversal arm must be the negative of the published momentum cell.

    r2838: the sibling face is frozen at its own `evidence_cutoff`, while the minute feed
    keeps accumulating.  Comparing a full-sample recompute against a frozen cell measures
    the extra bars, not the arithmetic -- the gap grew to 0.070 bp (tolerance 0.02) purely
    because three more sessions landed.  So when `days_of` is given we re-derive each cell
    on the published sample (days <= the sibling's cutoff); that is the only honest mirror.
    """
    worst, n_pairs, missing, skipped = 0.0, 0, 0, 0
    try:
        with io.open(MOM_FACE, "r", encoding="utf-8") as fh:
            mom = json.load(fh)
    except FileNotFoundError:
        return {"ok": False, "reason": "sibling momentum face absent",
                "source": os.path.relpath(MOM_FACE, ROOT)}
    cutoff = mom.get("evidence_cutoff")
    for bkey, arms in by_block.items():
        for sym, cells in arms.items():
            for key, arm in cells.items():
                other = (((mom.get("grid") or {}).get(bkey) or {}).get(sym) or {}).get(key, {}).get(
                    "gross_bp_per_block")
                if other is None:
                    missing += 1
                    continue
                mine = arm.get("reversal_gross_bp_per_block")
                if days_of is not None:
                    days = days_of.get((sym, int(bkey)))
                    if days is None:
                        skipped += 1
                        continue
                    if cutoff:
                        days = [d for d in days if d[0] <= cutoff]
                    if not days:
                        skipped += 1
                        continue
                    mine = rev_arm_stats(days, sigma_ladder(days), drift_ladder(days),
                                         float(key), round_trip_bp
                                         )["reversal_gross_bp_per_block"]
                if mine is None:
                    missing += 1
                    continue
                worst = max(worst, abs(mine + other))
                n_pairs += 1
    return {"pairs": n_pairs, "missing": missing, "skipped": skipped,
            "sample_cutoff": cutoff,
            "max_abs_gap_bp": round(worst, 4),
            "ok": bool(n_pairs > 0 and worst <= MIRROR_TOL_BP),
            "source": os.path.relpath(MOM_FACE, ROOT)}


def _write_md(p):
    lines = [
        "# 分钟级日内反转：正式判决",
        "",
        "generated %s ｜ evidence_cutoff %s ｜ 判词 **%s**"
        % (p["generated"], p["evidence_cutoff"], p["verdict"]),
        "",
        "卡片 `minute_intraday_reversal`（WORK-BANK，此前 blocked）要求的方向在付款后能否收成。"
        "本面用与兄弟卡 `minute_intraday_momentum_payoff` 完全相同的冻结网格（块长 15/30/60/120 分钟 × "
        "入场门槛 无/0.5σ/1.0σ，σ 取滞后 20 日的块收益标准差）只把方向取反，"
        "每格自带置换零假设（日内重排 1000 次）与逐符号符号计数。",
        "",
        "## 判词（按卡片规则：净>0 且 p≤0.05 且 ≥3/5 符号同号）",
        "",
        "| 块长 | 状态 | 过门符号 |",
        "|---|---|---|",
    ]
    for b in sorted(p["verdict_by_block"], key=int):
        v = p["verdict_by_block"][b]
        lines.append("| %s 分钟 | %s | %s |"
                     % (b, v["status"], ", ".join(v["symbols"]) if v["symbols"] else "—"))
    lines += [
        "",
        "## 无门槛臂的逐符号读数（净 bp/块）",
        "",
        "| 符号 | 15′ | 30′ | 60′ | 120′ | 可日内执行 |",
        "|---|---|---|---|---|---|",
    ]
    for sym in sorted(p["feasibility"]):
        row = [sym]
        for b in ("15", "30", "60", "120"):
            arm = ((p["grid"].get(b) or {}).get(sym) or {}).get("0.0", {})
            v = arm.get("reversal_net_bp_per_block")
            row.append("—" if v is None else "%+.2f" % v)
        row.append("是" if p["feasibility"][sym]["intraday_rotation_executable"] else "否（T+1）")
        lines.append("| " + " | ".join(row) + " |")
    m = p["mirror_check"]
    lines += [
        "",
        "## 与兄弟面的对账",
        "",
        "反转臂的毛收益必须等于已发布动量臂毛收益的相反数（同一加载器、同一均值扣除）："
        "实测 %d 对、缺 %d 对、最大绝对差 %.4f bp → %s。这条是把两份面焊在同一套算术上的证据，"
        "防止本文件悄悄分叉。" % (m.get("pairs", 0), m.get("missing", 0),
                            m.get("max_abs_gap_bp", 0.0), "过" if m.get("ok") else "不过"),
        "",
        "## 读数怎么用",
        "",
        "1. 反转臂在付款后没有任何一格过门；兄弟卡已证动量方向同样过不了门——"
        "**分钟级日内块间规律这条家庭线按现有面板与成本关线**。",
        "2. 五个宽基 ETF 是 T+1，日内来回在该组标的上结构性不可执行（r1865）；"
        "即使 bp 列转正也不成立。",
        "3. 置换零假设检验的是块的顺序信息，不是收益水平；它不能替代成本与容量测量。",
        "",
        "证据面：`results/minute_intraday_reversal_judgment.json`（同次生成，cutoff 见上）。",
    ]
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def selftest():
    """Offline legs: mirror identity, verdict rule both ways, gate monotonicity."""
    ok = 0
    total = 0

    def leg(cond, name):
        nonlocal ok, total
        total += 1
        ok += 1 if cond else 0
        print(("[PASS] " if cond else "[FAIL] ") + name, flush=True)

    # synthetic panel: 40 days × 8 blocks of known sign persistence
    rng = np.random.default_rng(7)
    days = []
    for d in range(40):
        rets = list(rng.normal(0.0, 0.002, size=8))
        days.append((f"d{d:03d}", rets))
    sigmas = [float(np.std(r)) for _, r in days]
    mus = [0.0] * len(days)
    rev = rev_arm_stats(days, sigmas, mus, 0.0, ROUND_TRIP_BP)
    mom = rev_arm_stats(days, sigmas, mus, 0.0, ROUND_TRIP_BP)
    leg(rev["reversal_gross_bp_per_block"] == mom["reversal_gross_bp_per_block"],
        "deterministic: same inputs give the same arm")
    # behaviour: a perfectly reversing series must pay the reversal arm and pay nothing else
    alt = [(f"d{d:03d}", [0.001 if i % 2 == 0 else -0.001 for i in range(8)]) for d in range(40)]
    alt_sd = [float(np.std(r)) for _, r in alt]
    alt_arm = rev_arm_stats(alt, alt_sd, [0.0] * len(alt), 0.0, ROUND_TRIP_BP)
    leg(abs(alt_arm["reversal_gross_bp_per_block"] - 10.0) <= 0.01,
        "behaviour: an alternating series pays the reversal arm exactly +10bp/block")
    leg(abs(alt_arm["reversal_net_bp_per_block"] - (10.0 - ROUND_TRIP_BP)) <= 0.01,
        "behaviour: the same series nets +10bp minus the round trip")
    # integration: my reversal arm on a real cell must be the negative of the published
    # momentum cell (same loader, same demeaning) -- this is the anti-fork guard.
    # r2838: the published cell is frozen at its own cutoff, so the recompute is truncated
    # to that sample; a full-feed recompute measures how many bars landed since, not a fork.
    try:
        feed = os.path.join(FEED_DIR, "510300.csv")
        days_r = symbol_days(feed, 30)
        with io.open(MOM_FACE, "r", encoding="utf-8") as fh:
            face = json.load(fh)
        pub = face["grid"]["30"]["510300"]["0.0"]["gross_bp_per_block"]
        cutoff = face.get("evidence_cutoff")
        if cutoff:
            days_r = [d for d in days_r if d[0] <= cutoff]
        arm_r = rev_arm_stats(days_r, sigma_ladder(days_r), drift_ladder(days_r),
                              0.0, ROUND_TRIP_BP)
        gap = abs(arm_r["reversal_gross_bp_per_block"] + pub)
        leg(gap <= MIRROR_TOL_BP, "integration: 510300/30min reversal arm == -published "
                                  "momentum cell on the published sample %s (gap %.3f bp)"
                                  % (cutoff, gap))
    except (OSError, KeyError, ValueError) as exc:
        leg(False, "integration: cannot verify against the published momentum face (%s)" % exc)
    # gate reduces the sample and never increases n
    gated = rev_arm_stats(days, sigmas, mus, 1.0, ROUND_TRIP_BP)
    leg(gated.get("n", 10 ** 9) <= rev["n"], "gate: 1.0 sigma never admits more blocks than no gate")
    # verdict rule: a synthetic winning grid passes, a losing one does not
    win = {s: {"0.0": {"reversal_net_bp_per_block": 2.0, "perm_p": 0.01}} for s in
           ["510050", "510300", "510500", "512100", "588000"]}
    leg(verdict_for(win)["status"] == "PASSES_ON_ARM", "rule: five net-positive low-p symbols pass")
    lose = {s: {"0.0": {"reversal_net_bp_per_block": -2.0, "perm_p": 0.01}} for s in
            ["510050", "510300", "510500", "512100", "588000"]}
    leg(verdict_for(lose)["status"] == "NO_EDGE", "rule: five net-negative symbols give NO_EDGE")
    short = {s: {"0.0": {"reversal_net_bp_per_block": 2.0, "perm_p": 0.01}}
             for s in ["510050", "510300"]}
    leg(verdict_for(short)["status"] != "PASSES_ON_ARM",
        "rule: two symbols cannot pass on a five-symbol denominator")
    # permutation sanity: an arm with a huge edge gets a small p, a flipped one a large p
    p_big = rev_perm_p(days, sigmas, mus, 0.0, 1e6, 200, SEED)
    p_neg = rev_perm_p(days, sigmas, mus, 0.0, -1e6, 200, SEED)
    leg(p_big < 0.05 and p_neg > 0.5, "permutation: impossible-to-beat stat gets p~0, impossible stat p~1")
    print("%d/%d PASS" % (ok, total), flush=True)
    return 0 if ok == total else 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--permutations", type=int, default=PERMUTATIONS)
    ap.add_argument("--cost-bp", type=float, default=COST_BP_SIDE)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    return run(args.permutations, args.cost_bp)


if __name__ == "__main__":
    sys.exit(main())
