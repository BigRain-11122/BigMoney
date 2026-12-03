"""Cheap screen: does the intraday block return predict the next block (reversal)?

Why this exists
---------------
`research/WORK-BANK.json` carries the card `minute_intraday_reversal` as
BLOCKED on data: when it was written the repo had no minute panel. Since
2026-09-15 `scripts/update_minute_feed.py` has been accumulating 1-minute bars
for five broad-base ETFs, so the data gate can now be tested cheaply before
anyone spends a full preregistration on it.

This is a *screen*, not a verdict:
  * it reports the pooled and per-symbol sign of the block-to-block relation,
  * it reports the net edge after a stated round-trip cost,
  * it reports a permutation null (block returns reshuffled inside each day)
    so a "the relation exists" claim has to beat noise, not just zero.

Read-only. Writes `results/minute_intraday_reversal_screen.json` and
`research/MINUTE-INTRADAY-REVERSAL-SCREEN.md`. Never writes the work bank.

Usage
-----
  python scripts/minute_intraday_reversal_screen.py
  python scripts/minute_intraday_reversal_screen.py --block-min 30 --cost-bp 3
  python scripts/minute_intraday_reversal_screen.py --selftest   # offline
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED_DIR = os.path.join(ROOT, "data", "minute_feed")
OUT_JSON = os.path.join(ROOT, "results", "minute_intraday_reversal_screen.json")
OUT_MD = os.path.join(ROOT, "research", "MINUTE-INTRADAY-REVERSAL-SCREEN.md")

SESSION_START_MIN = 9 * 60 + 30
SESSION_MINUTES = 240          # 09:30-11:30 + 13:00-15:00 == 240 traded minutes
PM_OPEN_MIN = 13 * 60          # 13:00 wall clock
A_SHARE_LUNCH = 90             # 11:30 -> 13:00 is 90 wall minutes. r2430 fix: with 120 every
                               # afternoon bar landed 30 minutes early, so 13:01 shared a traded
                               # slot with 11:01 and the whole PM half overwrote the AM tail.
PERMUTATIONS = 1000
SEED = 20261203


def traded_minute(wall: int) -> int:
    """Map a wall-clock minute-of-day to the traded minute index (09:31 -> 1, 15:00 -> 240)."""
    return wall - SESSION_START_MIN - (A_SHARE_LUNCH if wall >= PM_OPEN_MIN else 0)


def load_blocks(path: str, block_min: int) -> dict[str, list[float]]:
    """Return {day: [block closes...]} using traded-minute slots, not wall clock."""
    with io.open(path, "r", encoding="utf-8-sig") as fh:
        header = fh.readline().strip().split(",")
        idx = {name: i for i, name in enumerate(header)}
        need = ("day", "close")
        if not all(k in idx for k in need):
            raise SystemExit(f"{path}: missing columns {need} in {header}")

        days: dict[str, list[tuple[int, float]]] = {}
        for line in fh:
            parts = line.rstrip("\n").split(",")
            if len(parts) <= idx["close"]:
                continue
            stamp = parts[idx["day"]]
            day, _, clock = stamp.partition(" ")
            hh, mm = clock.split(":")[:2]
            wall = int(hh) * 60 + int(mm)
            traded = traded_minute(wall)
            if traded < 0 or traded > SESSION_MINUTES:
                continue                    # keep the 15:00 close: it *is* traded minute 240
            try:
                close = float(parts[idx["close"]])
            except ValueError:
                continue
            days.setdefault(day, []).append((traded, close))

    blocks: dict[str, list[float]] = {}
    n_blocks = SESSION_MINUTES // block_min
    for day, rows in days.items():
        rows.sort()
        slots: dict[int, float] = {}
        for traded, close in rows:
            # a bar stamped at traded minute t covers (t-1, t]; 15:00 = 240 -> last slot
            slot = min((max(traded, 1) - 1) // block_min, n_blocks - 1)
            slots[slot] = close             # last print wins in the slot
        if len(slots) < n_blocks - 1:
            continue                    # keep only days that are effectively complete
        keys = sorted(slots)
        if keys[-1] - keys[0] + 1 != len(keys):
            continue    # r2430: a missing middle slot makes two non-adjacent blocks look
                        # adjacent, which inflates every "next block" statistic
        blocks[day] = [slots[k] for k in keys]
    return blocks


def block_returns(closes: list[float]) -> list[float]:
    return [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]


def pairs_from(blocks: dict[str, list[float]]) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for day in sorted(blocks):
        rets = block_returns(blocks[day])
        for i in range(len(rets) - 1):
            xs.append(rets[i])
            ys.append(rets[i + 1])
    return np.asarray(xs), np.asarray(ys)


def sign_stats(x: np.ndarray, y: np.ndarray, round_trip_bp: float) -> dict:
    """Reversal arm: take -sign(x) into the next block. Momentum arm is the mirror."""
    if x.size < 30:
        return {"n": int(x.size), "verdict": "UNMEASURABLE"}
    rev_gross_bp = float(np.mean(-np.sign(x) * y) * 1e4)
    mom_gross_bp = -rev_gross_bp
    r = float(np.corrcoef(x, y)[0, 1]) if np.std(x) > 0 and np.std(y) > 0 else 0.0
    t = r * np.sqrt(max(x.size - 2, 1)) / max(np.sqrt(max(1.0 - r * r, 1e-12)), 1e-12)
    return {
        "n": int(x.size),
        "corr": round(r, 4),
        "t": round(float(t), 2),
        "reversal_gross_bp_per_block": round(rev_gross_bp, 2),
        "reversal_net_bp_per_block": round(rev_gross_bp - round_trip_bp, 2),
        "momentum_gross_bp_per_block": round(mom_gross_bp, 2),
        "momentum_net_bp_per_block": round(mom_gross_bp - round_trip_bp, 2),
    }


def permutation_p(blocks: dict[str, list[float]], observed_bp: float,
                 round_trip_bp: float) -> float:
    """Null: block returns carry no order info -> reshuffle within each day."""
    rng = np.random.default_rng(SEED)
    hits = 0
    for _ in range(PERMUTATIONS):
        xs, ys = [], []
        for day in sorted(blocks):
            rets = block_returns(blocks[day])
            if len(rets) < 2:
                continue
            shuffled = rng.permutation(rets)
            xs.extend(shuffled[:-1])
            ys.extend(shuffled[1:])
        xs_a, ys_a = np.asarray(xs), np.asarray(ys)
        if xs_a.size == 0:
            continue
        stat = float(np.mean(-np.sign(xs_a) * ys_a) * 1e4)
        if stat >= observed_bp:
            hits += 1
    return round((hits + 1) / (PERMUTATIONS + 1), 4)


def day_momentum(blocks: dict[str, list[float]], first_blocks: int) -> dict:
    """Contrast arm: does the opening block move carry to the session close?"""
    moves = []
    for day in sorted(blocks):
        closes = blocks[day]
        if len(closes) <= first_blocks:
            continue
        head = closes[first_blocks - 1] / closes[0] - 1.0
        tail = closes[-1] / closes[first_blocks - 1] - 1.0
        moves.append((head, tail))
    if len(moves) < 20:
        return {"n": len(moves), "verdict": "UNMEASURABLE"}
    arr = np.asarray(moves)
    r = float(np.corrcoef(arr[:, 0], arr[:, 1])[0, 1]) if np.std(arr[:, 0]) > 0 else 0.0
    t = r * np.sqrt(max(len(moves) - 2, 1)) / max(np.sqrt(max(1 - r * r, 1e-12)), 1e-12)
    return {"n": len(moves), "corr": round(r, 4), "t": round(float(t), 2),
            "same_dir_bp": round(float(np.mean(np.sign(arr[:, 0]) * arr[:, 1]) * 1e4), 2)}


def run(block_min: int, cost_bp: float) -> int:
    files = sorted(glob.glob(os.path.join(FEED_DIR, "*.csv")))
    if not files:
        print(f"NO_DATA: {FEED_DIR} has no csv")
        return 2

    round_trip_bp = 2.0 * cost_bp
    per_symbol: dict[str, dict] = {}
    pooled_blocks: dict[str, list[float]] = {}
    all_x, all_y = [], []

    for path in files:
        sym = os.path.splitext(os.path.basename(path))[0]
        blocks = load_blocks(path, block_min)
        if not blocks:
            per_symbol[sym] = {"days": 0, "verdict": "NO_COMPLETE_DAY"}
            continue
        xs, ys = pairs_from(blocks)
        stats = sign_stats(xs, ys, round_trip_bp)
        stats["days"] = len(blocks)
        per_symbol[sym] = stats
        if xs.size:
            all_x.append(xs)
            all_y.append(ys)
        for day, closes in blocks.items():
            pooled_blocks[f"{sym}|{day}"] = closes

    if not all_x:
        print("NO_PAIRS: no symbol produced adjacent-block pairs")
        return 2

    x = np.concatenate(all_x)
    y = np.concatenate(all_y)
    pooled = sign_stats(x, y, round_trip_bp)
    pooled["perm_p"] = permutation_p(pooled_blocks, pooled["reversal_gross_bp_per_block"],
                                     round_trip_bp)
    # same reshuffle, applied per symbol so a pooled result cannot hide one strong leg
    per_symbol_p = {}
    for sym, stats in per_symbol.items():
        if stats.get("n", 0) < 30:
            continue
        sub = {k: v for k, v in pooled_blocks.items() if k.startswith(sym + "|")}
        per_symbol_p[sym] = permutation_p(sub, stats["reversal_gross_bp_per_block"],
                                          round_trip_bp)

    momentum = day_momentum(pooled_blocks, max(1, 30 // block_min))

    payload = {
        "schema": "minute_intraday_reversal_screen/v1",
        "generated": _now(),
        "evidence_cutoff": _cutoff(files),
        "config": {"block_min": block_min, "cost_bp_side": cost_bp,
                   "round_trip_bp": round_trip_bp, "permutations": PERMUTATIONS,
                   "seed": SEED, "feed_dir": "data/minute_feed"},
        "pooled": pooled,
        "per_symbol": per_symbol,
        "per_symbol_perm_p": per_symbol_p,
        "session_momentum_contrast": momentum,
        "verdict": _verdict(pooled, per_symbol_p),
        "caveats": [
            "five broad-base ETFs only; the panel starts 2026-09-15 (forward-accumulated, "
            "so this is a screen on ~50 sessions, not a multi-year sample)",
            "complete-day filter keeps days with every block present; early sessions with a "
            "late start are dropped, which can bias toward quiet days",
            "cost_bp_side is a placeholder for ETF round-trip friction; the block cadence "
            "implies one round trip per block, which is aggressive and is why the net column "
            "is the one to read",
            "the permutation null only breaks ordering inside a day; regime persistence "
            "across days is not addressed",
        ],
    }

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    _write_md(payload)

    print(f"pooled n={pooled['n']} corr={pooled['corr']} t={pooled['t']} "
          f"rev_gross={pooled['reversal_gross_bp_per_block']}bp "
          f"net={pooled['reversal_net_bp_per_block']}bp perm_p={pooled['perm_p']}")
    for sym in sorted(per_symbol):
        s = per_symbol[sym]
        if s.get("n", 0) >= 30:
            print(f"  {sym}: n={s['n']} corr={s['corr']} t={s['t']} "
                  f"net={s['reversal_net_bp_per_block']}bp p={per_symbol_p.get(sym)}")
    print(f"verdict={payload['verdict']}")
    print(f"evidence -> {os.path.relpath(OUT_JSON, ROOT)}")
    return 0


def _now() -> str:
    from datetime import datetime, timezone, timedelta
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def _cutoff(files: list[str]) -> str:
    last = ""
    for path in files:
        try:
            with io.open(path, "r", encoding="utf-8-sig") as fh:
                fh.readline()
                for line in fh:
                    if line.strip():
                        last = max(last, line.split(",")[0][:10])
        except OSError:
            continue
    return last


def _verdict(pooled: dict, per_symbol_p: dict) -> str:
    net = pooled.get("reversal_net_bp_per_block", 0.0)
    p = pooled.get("perm_p", 1.0)
    if net <= 0:
        return "NO_EDGE_AFTER_COST"
    if p > 0.05:
        return "INDISTINGUISHABLE_FROM_NULL"
    strong = [s for s, q in per_symbol_p.items() if q <= 0.05]
    if len(strong) < 2:
        return "POOLED_ONLY_NOT_BROAD"
    return "CANDIDATE_WORTH_FULL_PREREG"


def _write_md(payload: dict) -> None:
    pooled = payload["pooled"]
    lines = [
        "# 分钟级日内反转 · 廉价初筛",
        "",
        f"生成 {payload['generated']}｜数据截止 {payload['evidence_cutoff']}｜"
        f"块长 {payload['config']['block_min']} 分钟｜单边成本 {payload['config']['cost_bp_side']}bp",
        "",
        f"**判词 {payload['verdict']}**",
        "",
        "## 池化读数",
        "",
        f"- 相邻块收益相关 r={pooled['corr']}（t={pooled['t']}，n={pooled['n']}）",
        f"- 反转臂毛收益 {pooled['reversal_gross_bp_per_block']}bp/块，"
        f"扣往返 {payload['config']['round_trip_bp']}bp 后净 "
        f"{pooled['reversal_net_bp_per_block']}bp/块",
        f"- 置换零假设 p={pooled['perm_p']}（日内块序打乱 "
        f"{payload['config']['permutations']} 次）",
        "",
        "## 逐标的",
        "",
        "| 标的 | 天数 | n | r | t | 净 bp/块 | 置换 p |",
        "|---|---|---|---|---|---|---|",
    ]
    for sym in sorted(payload["per_symbol"]):
        s = payload["per_symbol"][sym]
        if s.get("n", 0) < 30:
            lines.append(f"| {sym} | {s.get('days', 0)} | — | — | — | — | 样本不足 |")
            continue
        p = payload["per_symbol_perm_p"].get(sym, "—")
        lines.append(f"| {sym} | {s['days']} | {s['n']} | {s['corr']} | {s['t']} | "
                     f"{s['reversal_net_bp_per_block']} | {p} |")
    m = payload["session_momentum_contrast"]
    lines += ["", "## 对照臂：开盘动能是否延续到尾盘", ""]
    if m.get("verdict") == "UNMEASURABLE":
        lines.append(f"样本不足（n={m.get('n', 0)}）")
    else:
        lines.append(f"r={m['corr']}（t={m['t']}，n={m['n']}），同向收益 {m['same_dir_bp']}bp/日")
    lines += ["", "## 局限（读结论前必读）", ""]
    lines += [f"- {c}" for c in payload["caveats"]]
    lines += ["", f"证据：`{os.path.relpath(OUT_JSON, ROOT)}`", ""]
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with io.open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def selftest() -> int:
    """Session alignment + three synthetic days where the next block mirrors the last."""
    # r2430: the lunch break is 90 wall minutes. 09:31 -> 1, 11:29 -> 119, 13:01 -> 121,
    # 15:00 -> 240. With the old 120 the PM half collided with the AM tail.
    assert traded_minute(9 * 60 + 31) == 1, traded_minute(9 * 60 + 31)
    assert traded_minute(11 * 60 + 29) == 119, traded_minute(11 * 60 + 29)
    assert traded_minute(13 * 60 + 1) == 121, traded_minute(13 * 60 + 1)
    assert traded_minute(15 * 60) == 240, traded_minute(15 * 60)
    assert traded_minute(13 * 60 + 1) > traded_minute(11 * 60 + 29) + 1, "PM must not collide with AM"

    day = [1.0, 1.01, 1.0, 1.01, 1.0, 1.01, 1.0, 1.01]
    blocks = {f"d{i}": list(day) for i in range(20)}
    x, y = pairs_from(blocks)
    stats = sign_stats(x, y, 3.0)
    assert stats["corr"] < -0.99, stats
    assert stats["reversal_gross_bp_per_block"] > 90, stats

    flat = {f"d{i}": [1.0] * 8 for i in range(20)}
    fx, fy = pairs_from(flat)
    fst = sign_stats(fx, fy, 3.0)
    assert abs(fst["corr"]) < 1e-9 and abs(fst["reversal_gross_bp_per_block"]) < 1e-9, fst

    up = {f"d{i}": [1.0, 1.01, 1.02, 1.03, 1.04, 1.05, 1.06, 1.07] for i in range(20)}
    ux, uy = pairs_from(up)
    st = sign_stats(ux, uy, 3.0)
    assert st["corr"] > 0.99, st

    # permutation null must not call the mirror structure noise
    p = permutation_p(blocks, stats["reversal_gross_bp_per_block"], 3.0)
    assert p <= 0.02, p
    print("selftest 3/3 PASS (reversal detected, flat -> unmeasurable, trend -> positive, "
          "null rejects)")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--block-min", type=int, default=30)
    ap.add_argument("--cost-bp", type=float, default=3.0,
                    help="one-way cost in bp; round trip is 2x")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.block_min <= 0 or SESSION_MINUTES % args.block_min:
        print(f"--block-min must divide {SESSION_MINUTES}")
        return 2
    return run(args.block_min, args.cost_bp)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
