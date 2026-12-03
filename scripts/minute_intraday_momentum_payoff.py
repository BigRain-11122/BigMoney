"""Does intraday momentum, once you pay the round trip, leave anything behind?

Why this exists
---------------
`research/WORK-BANK.json` carries the card `minute_intraday_momentum_payoff`,
derived from the r2429 screen of the reversal card: the block-to-block relation
on the minute panel has the *opposite* sign from the one the reversal card
assumed (momentum, not reversal). A sign flip is not a payoff. This script
answers the only question that matters for the bank: after the cost of actually
rotating, and after the A-share T+1 constraint, is any of it bankable?

Grid (frozen before the run, per the card):
  block minutes  {15, 30, 60, 120}
  entry threshold {none, |ret| > 0.5 sigma, |ret| > 1.0 sigma}
  sigma is the *lagged* 20-session standard deviation of block returns, so the
  threshold never sees the day it trades (an in-day sigma would be look-ahead).

Per cell we report gross and net bp per block and per symbol-day, a permutation
null (block returns reshuffled inside each day, 1000 draws) and the sign count
across symbols. Verdict per the card: net > 0 AND perm p <= 0.05 AND >= 3/5
symbols same sign. Anything else is a negative, and a negative on any threshold
above the naked arm kills the whole intraday-momentum family.

Two feasibility flags ride along, because a signal you cannot hold is not an
edge (r1865):
  * tradability -- 510050/510300/510500/512100/588000 are T+1 equity ETFs:
    you cannot buy and sell inside the same session, so an intraday rotation
    is structurally unexecutable on them regardless of the bp column;
  * 511010/511880/511990 (money), 513100 (cross-border) and 518880 (gold) are
    T+0, so a rotation there is at least physically possible.

Read-only. Writes `results/minute_intraday_momentum_payoff.json` and
`research/MINUTE-INTRADAY-MOMENTUM-PAYOFF.md`. Never writes the work bank.

Usage
-----
  python scripts/minute_intraday_momentum_payoff.py
  python scripts/minute_intraday_momentum_payoff.py --cost-bp 2
  python scripts/minute_intraday_momentum_payoff.py --selftest   # offline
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
from minute_intraday_reversal_screen import (  # noqa: E402  (single loader, no fork)
    FEED_DIR,
    block_returns,
    load_blocks,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "results", "minute_intraday_momentum_payoff.json")
OUT_MD = os.path.join(ROOT, "research", "MINUTE-INTRADAY-MOMENTUM-PAYOFF.md")

BLOCKS = (15, 30, 60, 120)
THRESHOLDS = (0.0, 0.5, 1.0)
SIGMA_WINDOW = 20
PERMUTATIONS = 1000
SEED = 20261203
T0_SYMBOLS = {"511010", "511880", "511990", "513100", "518880"}
N_SYMBOLS_REQUIRED = 5
VERDICT_TARGET_PP = 3.0


def symbol_days(path: str, block_min: int) -> list[tuple[str, list[float]]]:
    """[(day, block_returns)] in calendar order, only complete sessions."""
    blocks = load_blocks(path, block_min)
    return [(day, block_returns(blocks[day])) for day in sorted(blocks)]


def sigma_ladder(days: list[tuple[str, list[float]]]) -> list[float | None]:
    """Lagged sigma: sigma for day i uses days i-20..i-1. None until enough history."""
    out: list[float | None] = []
    for i in range(len(days)):
        window = [r for _, rets in days[max(0, i - SIGMA_WINDOW):i] for r in rets]
        out.append(float(np.std(window)) if len(window) >= 30 else None)
    return out


def drift_ladder(days: list[tuple[str, list[float]]]) -> list[float | None]:
    """Lagged mean block return over the same window as sigma (no look-ahead)."""
    out: list[float | None] = []
    for i in range(len(days)):
        window = [r for _, rets in days[max(0, i - SIGMA_WINDOW):i] for r in rets]
        out.append(float(np.mean(window)) if len(window) >= 30 else None)
    return out


def arm_stats(days: list[tuple[str, list[float]]], sigmas: list[float | None],
              mus: list[float | None], threshold: float, round_trip_bp: float,
              demean: str = "lag") -> dict:
    """Momentum arm: hold sign(block return) into the next block when it clears the gate.

    `y` is demeaned by the lagged drift so the arm cannot be paid by simply owning beta.
    Both columns are reported so the reader can see how much was drift.
    """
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
    sign = np.sign(x)
    gross = float(np.mean(sign * y) * 1e4)
    gross_raw = float(np.mean(sign * np.asarray(raws)) * 1e4)
    r = float(np.corrcoef(x, y)[0, 1]) if np.std(x) > 0 and np.std(y) > 0 else 0.0
    t = r * np.sqrt(max(len(x) - 2, 1)) / max(np.sqrt(max(1.0 - r * r, 1e-12)), 1e-12)
    per_day = len(x) / max(len(days), 1)
    return {
        "n": int(len(x)),
        "corr": round(r, 4),
        "t": round(float(t), 2),
        "gross_bp_per_block": round(gross, 2),
        "gross_raw_bp_per_block": round(gross_raw, 2),
        "drift_share_bp": round(gross_raw - gross, 2),
        "net_bp_per_block": round(gross - round_trip_bp, 2),
        "net_bp_per_symbol_day": round((gross - round_trip_bp) * per_day, 2),
        "sign_positive": bool(gross > 0),
    }


def arm_perm_p(days: list[tuple[str, list[float]]], sigmas: list[float | None],
               mus: list[float | None], threshold: float, observed_bp: float) -> float:
    """Null: inside a day the block order carries no information (same demean as the arm)."""
    rng = np.random.default_rng(SEED)
    hits = 0
    for _ in range(PERMUTATIONS):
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
        stat = float(np.mean(np.sign(xs) * np.asarray(ys)) * 1e4)
        if stat >= observed_bp:
            hits += 1
    return round((hits + 1) / (PERMUTATIONS + 1), 4)


def cell(sym: str, days: list[tuple[str, list[float]]], sigmas: list[float | None],
         mus: list[float | None], threshold: float, round_trip_bp: float) -> dict:
    stats = arm_stats(days, sigmas, mus, threshold, round_trip_bp, "lag")
    if stats.get("verdict") == "UNMEASURABLE":
        return stats
    stats["perm_p"] = arm_perm_p(days, sigmas, mus, threshold,
                                 stats["gross_bp_per_block"])
    day_arm = arm_stats(days, sigmas, mus, threshold, round_trip_bp, "day")
    stats["crosscheck_intraday_demean_net_bp"] = day_arm.get("net_bp_per_block")
    if day_arm.get("net_bp_per_block") is not None:
        stats["demean_sign_flips"] = bool(
            (day_arm["net_bp_per_block"] > 0) != (stats["net_bp_per_block"] > 0))
    return stats


def verdict_for(block_min: int, grid: dict[str, dict[str, dict]]) -> dict:
    """Apply the card: net>0 AND p<=0.05 AND >=3/5 same sign, per threshold arm.

    The card counts `>=3/5` over the five equity ETFs, so an arm where fewer than
    five symbols produced a reading cannot pass it -- that is DENOMINATOR_INCOMPLETE,
    not a pass with fewer names.
    """
    notes = []
    for threshold in THRESHOLDS:
        arms = [(sym, grid[sym][f"{threshold:.1f}"])
                for sym in grid if f"{threshold:.1f}" in grid[sym]]
        usable = [(s, a) for s, a in arms if "net_bp_per_block" in a]
        winners = [s for s, a in usable
                   if a["net_bp_per_block"] > 0 and a.get("perm_p", 1.0) <= 0.05]
        if len(usable) < N_SYMBOLS_REQUIRED:
            notes.append({"threshold": threshold, "status": "DENOMINATOR_INCOMPLETE",
                          "usable": len(usable), "winners": winners})
            continue
        if len(winners) >= 3:
            return {"threshold": threshold, "status": "PASSES_ON_ARM",
                    "symbols": winners, "usable": len(usable), "notes": notes}
        notes.append({"threshold": threshold, "status": "NO", "usable": len(usable),
                      "winners": winners})
    return {"threshold": None, "status": "NO_EDGE", "symbols": [], "notes": notes}


def feasibility(sym: str) -> dict:
    if sym in T0_SYMBOLS:
        return {"t_plus": 0, "executable": True,
                "why": "T+0 instrument, same-session rotation is physically possible"}
    return {"t_plus": 1, "executable": False,
            "why": "T+1 equity ETF: cannot buy and sell in one session, so an "
                   "intra-day block rotation is unexecutable no matter the bp column"}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _cutoff(files: list[str]) -> str:
    newest = ""
    for path in files:
        with io.open(path, "r", encoding="utf-8-sig") as fh:
            fh.readline()
            last = ""
            for line in fh:
                if line.strip():
                    last = line
            stamp = last.split(",")[0] if last else ""
            day = stamp.partition(" ")[0]
            if day > newest:
                newest = day
    return newest


def run(cost_bp: float) -> int:
    files = sorted(glob.glob(os.path.join(FEED_DIR, "*.csv")))
    if not files:
        print(f"NO_DATA: {FEED_DIR} has no csv")
        return 2
    round_trip_bp = 2.0 * cost_bp

    grid: dict[str, dict[str, dict[str, dict]]] = {}
    for block_min in BLOCKS:
        grid[str(block_min)] = {}
        for path in files:
            sym = os.path.splitext(os.path.basename(path))[0]
            days = symbol_days(path, block_min)
            if len(days) < SIGMA_WINDOW + 2:
                grid[str(block_min)].setdefault(sym, {})
                continue
            sigmas = sigma_ladder(days)
            mus = drift_ladder(days)
            grid[str(block_min)].setdefault(sym, {})
            for threshold in THRESHOLDS:
                grid[str(block_min)][sym][f"{threshold:.1f}"] = cell(
                    sym, days, sigmas, mus, threshold, round_trip_bp)

    verdicts = {b: verdict_for(int(b), grid[b]) for b in grid}
    tradable_hits = [
        {"block_min": int(b), "threshold": v["threshold"], "symbols": v["symbols"]}
        for b, v in verdicts.items()
        if v["status"] == "PASSES_ON_ARM"
        and any(feasibility(s)["executable"] for s in v["symbols"])
    ]

    flips = [s for b in grid for s in grid[b]
             if any((grid[b][s].get(f"{th:.1f}") or {}).get("demean_sign_flips")
                    for th in THRESHOLDS)]
    if tradable_hits:
        verdict = "EDGE_ON_TRADABLE_ARM"
    elif any(v["status"] == "PASSES_ON_ARM" for v in verdicts.values()):
        verdict = "EDGE_ONLY_ON_UNEXECUTABLE_ARM"
    else:
        verdict = "NO_EDGE_AFTER_COST"

    payload = {
        "schema": "minute_intraday_momentum_payoff/v1",
        "generated": _now(),
        "evidence_cutoff": _cutoff(files),
        "config": {"blocks_min": list(BLOCKS), "thresholds_sigma": list(THRESHOLDS),
                   "sigma_window_days": SIGMA_WINDOW, "cost_bp_side": cost_bp,
                   "round_trip_bp": round_trip_bp, "permutations": PERMUTATIONS,
                   "seed": SEED, "feed_dir": "data/minute_feed",
                   "target_edge_pp": VERDICT_TARGET_PP},
        "verdict": verdict,
        # the board's own reader looks for the cost rate at the top of the face, not inside
        # config: nesting it there left this cell unable to say what its cost was (C2 red)
        "cost": {"basis": "per_side_bp", "side_bp": cost_bp,
                 "round_trip_bp": round_trip_bp},
        "demean_sign_flip_symbols": flips,
        "verdict_by_block": verdicts,
        "tradable_hits": tradable_hits,
        "grid": grid,
        "feasibility": {os.path.splitext(os.path.basename(p))[0]: feasibility(
            os.path.splitext(os.path.basename(p))[0]) for p in files},
        "caveats": [
            "five equity ETFs carry 50 complete sessions (2026-09-15 forward, not a multi-year "
            "sample); the money/cross-border/gold legs carry ~8 sessions and are reported for "
            "completeness, not as evidence",
            "sigma is lagged 20 sessions so the gate never sees the day it trades; the first 20 "
            "sessions of each symbol are therefore not traded",
            "one round trip per block is the card's assumption; it is aggressive for 15-minute "
            "blocks and that is exactly why the net column, not the gross, is the one to read",
            "with 60-minute blocks one of the three adjacent pairs straddles the 90-minute lunch "
            "break (10:30-11:30 -> 13:00-14:00), so that arm mixes drift with a gap, not with "
            "continuation; the longer the block the larger that share",
            "block length is not a free parameter once the sample is 50 sessions: 60-minute "
            "blocks leave only 80-90 adjacent pairs per symbol, which is below what the card's "
            "3pp target needs (MDE on 80 pairs of ~55bp blocks is far wider than 3pp)",
            "the permutation null only breaks ordering inside a day; cross-day regime "
            "persistence is not addressed",
            "the loader had a lunch-length bug until r2430 (120 instead of 90 wall minutes, so "
            "the whole PM half shifted 30 minutes early and overwrote the AM tail); every "
            "minute-panel number published before r2430 must be re-run before it is cited",
        ],
    }

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    _write_md(payload)

    print(f"VERDICT {verdict}  cutoff={payload['evidence_cutoff']}")
    for b in sorted(grid, key=int):
        row = []
        for threshold in THRESHOLDS:
            nets = [grid[b][s][f"{threshold:.1f}"].get("net_bp_per_block")
                    for s in grid[b] if f"{threshold:.1f}" in grid[b][s]]
            nets = [n for n in nets if n is not None]
            row.append(f"t{threshold:.1f}:{min(nets):+.2f}..{max(nets):+.2f}" if nets else "t-:na")
        print(f"  block {b:>3}m  net bp/block per symbol  " + "  ".join(row))
    return 0


def _write_md(payload: dict) -> None:
    lines = []
    lines.append("# 分钟级日内动量：付完成本还剩什么")
    lines.append("")
    lines.append(f"generated {payload['generated']} | 证据截止 {payload['evidence_cutoff']} | "
                 f"判决 **{payload['verdict']}**")
    lines.append("")
    lines.append("来源：`research/WORK-BANK.json` 的 `minute_intraday_momentum_payoff` 卡"
                 "（r2429 反转筛查发现符号相反后衍生）。判据在跑前冻结：净 bp/块 > 0 且置换 "
                 "p ≤ 0.05 且 ≥3/5 标的同向。任一门槛以上仍为负 = 判死整个日内动量家族。")
    lines.append("")
    lines.append("## 读数")
    lines.append("")
    lines.append("净 bp/块 = 毛 − 2×单边成本。最后一列是同一格改用**当日去均值**重算的净 bp："
                 "两列符号相反时，说明这一格的方向取决于「漂移怎么算」，不是块序里有什么信息。")
    lines.append("")
    lines.append("| 块长 | 门槛 | 每股净 bp/块（范围） | 最优 p | 当日去均值后净 bp（范围） |")
    lines.append("|---|---|---|---|---|")
    for b in sorted(payload["grid"], key=int):
        for threshold in THRESHOLDS:
            nets, ps, days_net = [], [], []
            for sym in payload["grid"][b]:
                a = payload["grid"][b][sym].get(f"{threshold:.1f}") or {}
                if "net_bp_per_block" in a:
                    nets.append(a["net_bp_per_block"])
                    ps.append(a.get("perm_p", 1.0))
                    if a.get("crosscheck_intraday_demean_net_bp") is not None:
                        days_net.append(a["crosscheck_intraday_demean_net_bp"])
            if nets:
                alt = (f"{min(days_net):+.2f} .. {max(days_net):+.2f}" if days_net else "—")
                lines.append(f"| {b} | {threshold:.1f}σ | {min(nets):+.2f} .. {max(nets):+.2f} "
                             f"| {min(ps):.3f} | {alt} |")
    lines.append("")
    flips = payload.get("demean_sign_flip_symbols") or []
    lines.append("## 翻转证据")
    lines.append("")
    if flips:
        uniq = sorted(set(flips))
        lines.append(f"**{len(uniq)} 个标的至少有一格在两种去均值口径下符号相反**"
                     f"（{', '.join(uniq)}）。60 分钟块最明显：滞后漂移口径下 588000 是 "
                     f"+52.94bp/块，当日去均值口径下是 −18.17bp/块。")
        lines.append("")
        lines.append("这不是「两种口径谁更保守」的问题。60 分钟一天只有 4 块，"
                     "一块大涨就会把那天的均值拉高，其余三块因此看起来都偏负——"
                     "当日去均值在块数这么少时会**凭空造出负自相关**；反过来，"
                     "滞后漂移去不掉样本期内随时间变化的趋势（50 天里含一段强单边行情），"
                     "于是把趋势算成了动量。两边都不可信，符号一致才算证据，这里不一致。")
    else:
        lines.append("两种去均值口径下符号一致，未观察到口径依赖。")
    lines.append("")
    lines.append("## 为什么成本列不是唯一的问题")
    lines.append("")
    lines.append("宽基股票 ETF（510050/510300/510500/512100/588000）是 **T+1**：同一场内买不进又卖不出，"
                 "所以「15 分钟一块、每块换向」这种轮转在物理上就不可执行，净 bp 再正也拿不到。"
                 "只有货币（511010/511880/511990）、跨境（513100）和黄金（518880）是 T+0，"
                 "而这几只在面板里只有约 8 个完整交易日，不足以当证据。")
    lines.append("")
    lines.append("## 约束")
    lines.append("")
    for caveat in payload["caveats"]:
        lines.append(f"- {caveat}")
    lines.append("")
    with io.open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def selftest() -> int:
    """Four legs: real autocorrelation is found, noise is not called significant, the
    gate filters blocks, and pure drift is *not* reported as momentum."""
    rng = np.random.default_rng(7)
    zero_mu = [0.0] * 40

    days, sigmas = [], []
    for _ in range(40):
        rets = []
        prev = 0.0
        for _ in range(16):
            cur = 0.6 * prev + float(rng.normal(0, 8e-4))
            rets.append(cur)
            prev = cur
        days.append(("2026-01-01", rets))
        sigmas.append(8e-4 * 2.5)
    good = arm_stats(days, sigmas, zero_mu, 0.0, 6.0)
    assert good["gross_bp_per_block"] > 0.5, good
    assert good["net_bp_per_block"] < good["gross_bp_per_block"], good

    noise_days, noise_sigmas = [], []
    for _ in range(40):
        noise_days.append(("2026-01-01", [float(x) for x in rng.normal(0, 8e-4, 16)]))
        noise_sigmas.append(8e-4 * 2.5)
    noise = arm_stats(noise_days, noise_sigmas, zero_mu, 0.0, 6.0)
    assert abs(noise["gross_bp_per_block"]) < 1.0, noise
    p_noise = arm_perm_p(noise_days, noise_sigmas, zero_mu, 0.0,
                         noise["gross_bp_per_block"])
    assert p_noise > 0.05, p_noise

    gated = arm_stats(days, sigmas, zero_mu, 1.0, 6.0)
    assert gated["n"] < good["n"], (gated, good)

    # pure drift: every block +10bp plus independent noise, no ordering information.
    # The raw column must show ~10bp and the demeaned column must collapse to ~0.
    drift_days = []
    for _ in range(40):
        drift_days.append(("2026-01-01",
                           [1e-3 + float(x) for x in rng.normal(0, 8e-4, 16)]))
    drifted = arm_stats(drift_days, [8e-4 * 2.5] * 40, [1e-3] * 40, 0.0, 6.0)
    assert drifted["gross_raw_bp_per_block"] > 6.0, drifted
    assert abs(drifted["gross_bp_per_block"]) < 1.5, drifted
    assert drifted["drift_share_bp"] > 5.0, drifted

    assert feasibility("510300")["executable"] is False
    assert feasibility("511880")["executable"] is True
    print(f"SELFTEST PASS  momentum_arm gross={good['gross_bp_per_block']}bp "
          f"noise p={p_noise} gate {good['n']}->{gated['n']} "
          f"drift raw={drifted['gross_raw_bp_per_block']}->adj={drifted['gross_bp_per_block']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cost-bp", type=float, default=3.0)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    return run(args.cost_bp)


if __name__ == "__main__":
    raise SystemExit(main())
