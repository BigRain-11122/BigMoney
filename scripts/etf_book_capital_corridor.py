"""Same grid, three wallet sizes: what does 10M / 20M / 30M actually buy?

r2690 priced one wallet -- exactly the 20,000,000 one-day capacity floor -- and named
the money cell there. That answered "at the floor", not "as the wallet grows", and the
two are different questions because a cell can be *priced* at any capital while only a
smaller set of cells can *carry* it: `annual_profit_cny = capital x cagr` is arithmetic,
but `carries_floor = aum_5pct >= capital` is liquidity. Above a cell's own 5%-of-ADV
capacity the arithmetic keeps printing a bigger number that cannot be bought.

This face walks the corridor a reader is actually choosing between -- 10M, 20M and 30M --
and prints, per level, only what is *realisable*:

  * the money cell among the cells that can carry that wallet (not among all cells);
  * the profit it earns at that wallet, and the drawdown that comes with it;
  * the same wallet read on all cells, so the gap between "quoted" and "buyable" is a
    printed number instead of a silent promotion of an unbuyable cell;
  * the capacity staircase: each cell's own 5%-of-ADV ceiling, descending, and where a
    rising wallet pushes it out of the corridor.

Nothing is re-priced here. Cells, CAGRs, drawdowns and 5%-ADV capacities are read from
`etf_book_floor_funding_ladder.build(capital=...)`, which in turn reads the published
frontier and admission receipts. The 20M level therefore has to reproduce that face's
own money cell -- a selftest leg fails the run if two faces disagree at the same wallet.

Verdicts (composed):
  * MONEY_RISES_WITH_CAPITAL / MONEY_STOPS_RISING / MONEY_FALLS_AS_CAPITAL_RISES
  * CEILING_IS_ONE_CELL / CEILING_IS_A_PLATEAU / NO_CELL_CARRIES_THE_LARGEST_WALLET
  * QUOTED_PROFIT_IS_UNBUYABLE_AT_THIS_WALLET (money over all cells != money over carriers)

Usage:
  python scripts/etf_book_capital_corridor.py run
  python scripts/etf_book_capital_corridor.py check
  python scripts/etf_book_capital_corridor.py selftest
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import etf_book_floor_funding_ladder as L  # noqa: E402

OUT = os.path.join(ROOT, "results", "etf_book_capital_corridor.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_CAPITAL_CORRIDOR.md")

# The wallets a reader chooses between. Frozen here, not fitted: these are the three
# sizes the milestone asked for (1000万 / 2000万 / 3000万).
CAPITALS = (10_000_000.0, 20_000_000.0, 30_000_000.0)
PROFIT_TOL_CNY = 0.5          # stored cents; a different cent is a different number
CARRIER_TOL_CNY = 0.5


# ---------------------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------------------
def level(capital: float) -> dict:
    """One wallet size, read through the floor ladder's own builder."""
    d = L.build(capital=capital)
    if d.get("verdict") == "INPUT_DRIFT":
        raise ValueError("inputs no longer reproduce: %s" % "; ".join(d.get("problems") or []))
    rows = d["cells"]
    carriers = [r for r in rows if r["carries_floor"]]
    quoted = max(rows, key=lambda r: r["annual_profit_cny"])
    real = max(carriers, key=lambda r: r["annual_profit_cny"]) if carriers else None
    # The same wallet on every cell is arithmetic, not a claim: it is printed so the
    # reader can see how far the quoted number runs ahead of what can be bought.
    return {
        "capital_cny": round(capital, 2),
        "n_cells": len(rows),
        "n_carriers": len(carriers),
        "carriers": sorted(r["cell"] for r in carriers),
        "quoted_money_cell": quoted["cell"],
        "quoted_money_profit_cny": quoted["annual_profit_cny"],
        "quoted_money_carries": bool(quoted["carries_floor"]),
        "realisable_money_cell": (real["cell"] if real else None),
        "realisable_money_cagr_pct": (real["cagr_pct"] if real else None),
        "realisable_money_profit_cny": (real["annual_profit_cny"] if real else None),
        "realisable_money_drawdown_cny": (real["drawdown_cny"] if real else None),
        "realisable_money_maxdd_pct": (real["maxdd_pct"] if real else None),
        "realisable_money_utilization": (real["utilization"] if real else None),
        "realisable_money_headroom_cny": (real["headroom_cny"] if real else None),
        "unbuyable_profit_cny": (round(quoted["annual_profit_cny"] - real["annual_profit_cny"], 2)
                                 if real else None),
        # the widest cell that can still carry this wallet (liquidity headroom, not profit)
        "widest_carrier": (max(carriers, key=lambda r: r["aum_5pct"])["cell"] if carriers else None),
        "widest_carrier_aum_5pct": (max(r["aum_5pct"] for r in carriers) if carriers else None),
    }


def staircase(capital: float) -> dict:
    """Which cells this wallet pushes out, and by how much room it misses them by."""
    d = L.build(capital=capital)
    rows = d["cells"]
    ordered = sorted(rows, key=lambda r: (-r["aum_5pct"], r["cell"]))
    out = [{
        "cell": r["cell"],
        "aum_5pct": r["aum_5pct"],
        "carries": bool(r["carries_floor"]),
        "short_by_cny": (None if r["carries_floor"] else round(capital - r["aum_5pct"], 2)),
        "utilization": r["utilization"],
        "cagr_pct": r["cagr_pct"],
        "annual_profit_cny": r["annual_profit_cny"],
    } for r in ordered]
    return {"capital_cny": round(capital, 2), "cells": out}


def ceiling(capital: float) -> dict:
    """The largest wallet any single cell can carry, and the cell that carries it."""
    rows = L.build(capital=capital)["cells"]
    top = max(rows, key=lambda r: r["aum_5pct"])
    return {
        "cell": top["cell"],
        "aum_5pct": top["aum_5pct"],
        "carries_largest_wallet": bool(top["aum_5pct"] >= capital),
        "cagr_pct": top["cagr_pct"],
        "maxdd_pct": top["maxdd_pct"],
        # what this cell would earn if it could carry the largest wallet (it cannot, when
        # carries_largest_wallet is false -- printed only to size the gap)
        "profit_at_largest_wallet_cny": (round(capital * (top["cagr_pct"] / 100.0), 2)),
    }


def corridor_words(levels: list[dict]) -> dict:
    real = [(lv["capital_cny"], lv["realisable_money_profit_cny"]) for lv in levels]
    if any(v is None for _, v in real):
        money = "NO_CELL_CARRIES_THE_LARGEST_WALLET"
    else:
        vals = [v for _, v in real]
        if all(b >= a for a, b in zip(vals, vals[1:])):
            money = ("MONEY_RISES_WITH_CAPITAL" if vals[-1] > vals[0] else "MONEY_STOPS_RISING")
        elif vals[-1] < vals[-2]:
            money = "MONEY_FALLS_AS_CAPITAL_RISES"
        else:
            money = "MONEY_STOPS_RISING"
    n_carriers = [lv["n_carriers"] for lv in levels]
    if n_carriers[-1] == 0:
        ceiling_word = "NO_CELL_CARRIES_THE_LARGEST_WALLET"
    elif n_carriers[-1] == 1:
        ceiling_word = "CEILING_IS_ONE_CELL"
    else:
        ceiling_word = "CEILING_IS_A_PLATEAU"
    quoted_ahead = [lv for lv in levels
                    if lv["realisable_money_cell"] is not None
                    and lv["quoted_money_cell"] != lv["realisable_money_cell"]]
    return {
        "money": money,
        "ceiling": ceiling_word,
        "quoting": ("QUOTED_PROFIT_IS_UNBUYABLE_AT_THIS_WALLET" if quoted_ahead
                    else "QUOTED_MONEY_CELL_IS_BUYABLE_AT_EVERY_LEVEL"),
        "n_levels_quoting_ahead": len(quoted_ahead),
    }


# ---------------------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------------------
def build() -> dict:
    t0 = time.time()
    try:
        levels = [level(c) for c in CAPITALS]
        stairs = staircase(CAPITALS[0])
        ceil = ceiling(CAPITALS[-1])
    except ValueError as exc:
        return {"artifact": "results/etf_book_capital_corridor.json",
                "verdict": "INPUT_DRIFT", "problems": [str(exc)],
                "elapsed_sec": round(time.time() - t0, 3)}
    src = L.build(capital=CAPITALS[0])
    words = corridor_words(levels)
    out = {
        "artifact": "results/etf_book_capital_corridor.json",
        "question": ("Walking 10M -> 20M -> 30M: which cell can carry each wallet, what does "
                     "the buyable money cell earn at that wallet, and where does the corridor end?"),
        "evidence_cutoff": src.get("evidence_cutoff"),
        "tape_bar": src.get("tape_bar"),
        "sources": {
            "ladder": {"path": "results/etf_book_floor_funding_ladder.json",
                       "builder": "scripts/etf_book_floor_funding_ladder.py::build(capital=)",
                       "cutoff": src.get("evidence_cutoff"),
                       "verdict": src.get("verdict")},
        },
        "rule": {
            "capitals_cny": list(CAPITALS),
            "realisable_money_cell": ("max annual_profit_cny over cells whose aum_5pct >= capital; "
                                      "an unbuyable cell's profit is not a choice"),
            "quoted_money_cell": ("max annual_profit_cny over every cell at this capital "
                                  "(the r2690 reading); printed for the gap only"),
        },
        "levels": levels,
        "staircase": stairs,
        "ceiling": ceil,
        "words": words,
        "honest": [
            "profit and drawdown at a wallet are paper readings of the published equity curve "
            "scaled to that wallet; they are not a capital claim and not a promise.",
            "a cell above its own 5%-of-ADV capacity is not a choice: its quoted profit is "
            "arithmetic (capital x cagr), not something the market lets you buy.",
            "this face holds ONE cell per wallet. Splitting one wallet across several cells is a "
            "different question (capacity allocation) and is not priced here.",
            "every level reads the same frozen grid; the corridor compares wallets at one cutoff, "
            "not one book over time.",
            "no threshold is fitted here: the grid, CAGRs and capacities are imported from "
            "scripts/etf_book_floor_funding_ladder.py, itself reading the published receipts.",
        ],
        "repro": {"status": "OK", "problems": [],
                  "profit_tol_cny": PROFIT_TOL_CNY, "carrier_tol_cny": CARRIER_TOL_CNY},
        "elapsed_sec": round(time.time() - t0, 3),
    }
    out["verdict"] = "%s|%s|%s" % (words["money"], words["ceiling"], words["quoting"])
    return out


# ---------------------------------------------------------------------------------------
# page (Chinese, CEO face)
# ---------------------------------------------------------------------------------------
def _m(cny: float) -> str:
    return "%.0f 万" % (cny / 1e4)


def render_page(d: dict) -> str:
    lines = []
    lines.append("# ETF 复合书 · 资金走廊表（1000万 / 2000万 / 3000万）")
    lines.append("")
    lines.append("数据截止 %s，价格行 %s。全部读数来自已发布的对账单，本页不重算价格。"
                 % (d.get("evidence_cutoff"), d.get("tape_bar")))
    lines.append("")
    lines.append("## 一张表")
    lines.append("")
    lines.append("| 本金 | 装得下的格子 | 能买的钱格子 | 年毛利 | 年最大回撤 | 用掉容量 | 账面上更好的那个 |")
    lines.append("|---|---|---|---|---|---|---|")
    for lv in d["levels"]:
        cap = lv["capital_cny"]
        real = lv["realisable_money_cell"] or "没有格子装得下"
        prof = _m(lv["realisable_money_profit_cny"]) if lv["realisable_money_profit_cny"] is not None else "—"
        dd = _m(lv["realisable_money_drawdown_cny"]) if lv["realisable_money_drawdown_cny"] is not None else "—"
        util = ("%.1f%%" % (lv["realisable_money_utilization"] * 100.0)
                if lv["realisable_money_utilization"] is not None else "—")
        if lv["quoted_money_cell"] != real:
            quoted = "%s（%s，装不下）" % (lv["quoted_money_cell"], _m(lv["quoted_money_profit_cny"]))
        else:
            quoted = "同一个"
        lines.append("| %s | %d / %d | %s | %s | %s | %s | %s |"
                     % (_m(cap), lv["n_carriers"], lv["n_cells"], real, prof, dd, util, quoted))
    lines.append("")
    words = d["words"]
    lines.append("## 三句话")
    lines.append("")
    if words["money"] == "MONEY_FALLS_AS_CAPITAL_RISES":
        lines.append("1. **钱多了反而赚得少。** 本金从 2000 万加到 3000 万，能装下这笔钱的格子"
                     "只剩低波动那一个，年毛利比 2000 万档少。")
    elif words["money"] == "MONEY_RISES_WITH_CAPITAL":
        lines.append("1. 每一档本金增加，能买的格子年毛利都跟着增加。")
    elif words["money"] == "NO_CELL_CARRIES_THE_LARGEST_WALLET":
        lines.append("1. 最大那档本金没有任何一个格子装得下。")
    else:
        lines.append("1. 本金继续增加，能买的格子年毛利不再增加。")
    ceil = d["ceiling"]
    lines.append("2. **天花板在 %s。** 单格按 5%% 成交量口径，容量最大的格子是 %s，"
                 "最多能装 %s。再往上，要么换成收益更低的格子，要么把钱拆到多个格子里（本页不算）。"
                 % (_m(ceil["aum_5pct"]), ceil["cell"], _m(ceil["aum_5pct"])))
    if words["quoting"] == "QUOTED_PROFIT_IS_UNBUYABLE_AT_THIS_WALLET":
        lines.append("3. **账面上更好看的格子有 %d 档其实买不进。** 那些数字是本钱乘收益率算出来的，"
                     "不是市场上真能成交的钱；本页把它们单列，不当作选择。" % words["n_levels_quoting_ahead"])
    else:
        lines.append("3. 每一档账面最好的格子都装得下这笔钱，账面与可买一致。")
    lines.append("")
    lines.append("## 容量楼梯（1000 万档，按单格容量从大到小）")
    lines.append("")
    lines.append("| 格子 | 最多装 | 1000 万装得下 | 装不下差多少 | 年化 |")
    lines.append("|---|---|---|---|---|")
    for r in d["staircase"]["cells"]:
        short = "—" if r["short_by_cny"] is None else _m(r["short_by_cny"])
        lines.append("| %s | %s | %s | %s | %.2f%% |"
                     % (r["cell"], _m(r["aum_5pct"]), "是" if r["carries"] else "否",
                        short, r["cagr_pct"]))
    lines.append("")
    lines.append("## 口径与诚实边界")
    lines.append("")
    for h in d["honest"]:
        zh = {
            "profit and drawdown at a wallet are paper readings of the published equity curve "
            "scaled to that wallet; they are not a capital claim and not a promise.":
                "年毛利/回撤是按本金线性放大的纸面读数，不是资金承诺，也不是保证。",
            "a cell above its own 5%-of-ADV capacity is not a choice: its quoted profit is "
            "arithmetic (capital x cagr), not something the market lets you buy.":
                "超过格子自身容量的本金买不进去；那种格子印出的利润只是乘法，不是能成交的钱。",
            "this face holds ONE cell per wallet. Splitting one wallet across several cells is a "
            "different question (capacity allocation) and is not priced here.":
                "本页一笔钱只买一个格子；把钱拆到多个格子是另一个问题（容量分配），这里不报价。",
            "every level reads the same frozen grid; the corridor compares wallets at one cutoff, "
            "not one book over time.":
                "所有档位读的是同一张冻结网格；走廊比较的是同一时点的不同本金，不是同一本书的历史。",
            "no threshold is fitted here: the grid, CAGRs and capacities are imported from "
            "scripts/etf_book_floor_funding_ladder.py, itself reading the published receipts.":
                "本页没有拟合任何阈值：网格、年化和容量都从资金阶梯面导入，而那面读的是已发布对账单。",
        }.get(h)
        lines.append("- " + (zh if zh else h))
    lines.append("")
    lines.append("复现：`python scripts/etf_book_capital_corridor.py run` / `check` / `selftest`。")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------
# run / check
# ---------------------------------------------------------------------------------------
def run() -> int:
    out = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    if out.get("verdict") != "INPUT_DRIFT":
        page = render_page(out)
        ptmp = PAGE + ".tmp"
        with io.open(ptmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(page)
        os.replace(ptmp, PAGE)
    print(json.dumps({
        "verdict": out.get("verdict"),
        "levels": [{"capital": lv["capital_cny"],
                    "carriers": lv["n_carriers"],
                    "realisable": lv["realisable_money_cell"],
                    "profit_cny": lv["realisable_money_profit_cny"]}
                   for lv in out.get("levels") or []],
        "ceiling": out.get("ceiling"),
        "elapsed_sec": out.get("elapsed_sec"),
    }, ensure_ascii=False))
    return 0 if out.get("verdict") != "INPUT_DRIFT" else 1


def check() -> int:
    if not os.path.exists(OUT):
        print("CHECK FAILED: receipt missing %s" % OUT)
        return 1
    with io.open(OUT, encoding="utf-8") as f:
        d = json.load(f)
    fresh = build()
    if fresh.get("verdict") == "INPUT_DRIFT":
        print("CHECK FAILED: inputs no longer reproduce (%s)" % "; ".join(fresh["problems"][:3]))
        return 1
    if fresh.get("evidence_cutoff") != d.get("evidence_cutoff") \
            or fresh.get("tape_bar") != d.get("tape_bar"):
        print("STALE: inputs moved (stored %r/%r, now %r/%r)"
              % (d.get("evidence_cutoff"), d.get("tape_bar"),
                 fresh.get("evidence_cutoff"), fresh.get("tape_bar")))
        return 1
    fails = []
    stored = {lv["capital_cny"]: lv for lv in (d.get("levels") or [])}
    for lv in fresh["levels"]:
        s = stored.get(lv["capital_cny"])
        if not s:
            fails.append("level %.2f missing" % lv["capital_cny"])
            continue
        for key in ("n_carriers", "carriers", "quoted_money_cell", "realisable_money_cell",
                    "realisable_money_cagr_pct", "realisable_money_utilization",
                    "widest_carrier"):
            if s.get(key) != lv.get(key):
                fails.append("level %.0f %s stale (%r vs %r)"
                             % (lv["capital_cny"], key, s.get(key), lv.get(key)))
        for key, tol in (("quoted_money_profit_cny", PROFIT_TOL_CNY),
                         ("realisable_money_profit_cny", PROFIT_TOL_CNY),
                         ("realisable_money_drawdown_cny", PROFIT_TOL_CNY),
                         ("unbuyable_profit_cny", PROFIT_TOL_CNY)):
            a, b = s.get(key), lv.get(key)
            if (a is None) != (b is None):
                fails.append("level %.0f %s presence (%r vs %r)" % (lv["capital_cny"], key, a, b))
            elif a is not None and abs(a - b) > tol:
                fails.append("level %.0f %s stale (%.2f vs %.2f)" % (lv["capital_cny"], key, a, b))
    if json.dumps(fresh.get("words"), sort_keys=True) != json.dumps(d.get("words"), sort_keys=True):
        fails.append("words drift (%r vs %r)" % (d.get("words"), fresh.get("words")))
    if json.dumps(fresh.get("ceiling"), sort_keys=True) != json.dumps(d.get("ceiling"), sort_keys=True):
        fails.append("ceiling drift")
    if json.dumps(fresh.get("staircase"), sort_keys=True) != json.dumps(d.get("staircase"), sort_keys=True):
        fails.append("staircase drift")
    if fails:
        print("CHECK FAILED: %d issue(s)" % len(fails))
        for f_ in fails[:8]:
            print("  - " + f_)
        return 1
    if not os.path.exists(PAGE):
        print("CHECK FAILED: page missing %s" % PAGE)
        return 1
    print("CHECK OK levels=%d carriers=%s ceiling=%s"
          % (len(fresh["levels"]),
             [lv["n_carriers"] for lv in fresh["levels"]],
             fresh["ceiling"]["cell"]))
    return 0


# ---------------------------------------------------------------------------------------
# selftest
# ---------------------------------------------------------------------------------------
def _synth_cells(spec):
    """Minimal frontier/admission payloads: spec = [(cell, aum_5pct, cagr_frac, maxdd_frac)].

    The two producers are joined by the ladder's own verify_join: cagr must agree to
    0.005pp and throughput_cny must equal aum_5pct x cagr to 1 CNY, or the face reads
    INPUT_DRIFT before any wallet is priced.
    """
    fc, ac = {}, {}
    for cell, aum, cagr, maxdd in spec:
        fc[cell] = {"n_hold": 35, "vol_target": None, "cagr": cagr, "maxdd": maxdd,
                    "aum_5pct": aum, "aum_1pct": aum * 5, "throughput_cny": aum * cagr,
                    "year_metrics": {"worst": -8.0, "top2_share": 0.6}}
        ac[cell] = {"cagr_pct": cagr * 100.0, "aum_5pct": aum,
                    "decision": {"verdict": "ADMIT", "veto_rulers": []},
                    "year_axis": {"verdict": "OK"}}
    return {"evidence_cutoff": "2026-12-09", "verdict": "SYNTH"}, fc, \
           {"tape_bar": "2026-12-09", "verdict": "SYNTH"}, ac


def selftest() -> int:
    legs = []
    bad = []

    def chk(name, cond, detail=""):
        legs.append((name, bool(cond), detail))
        if not cond:
            bad.append(name)

    # L1: realisable profit can never exceed the quoted profit at the same wallet.
    d = level(20_000_000.0)
    chk("L1 realisable <= quoted at the same wallet",
        d["realisable_money_profit_cny"] <= d["quoted_money_profit_cny"] + 1e-9,
        "%r vs %r" % (d["realisable_money_profit_cny"], d["quoted_money_profit_cny"]))

    # L2: the realisable cell must actually carry the wallet.
    rows = L.build(capital=20_000_000.0)["cells"]
    byc = {r["cell"]: r for r in rows}
    chk("L2 the realisable money cell carries the wallet",
        bool(byc[d["realisable_money_cell"]]["carries_floor"]),
        d["realisable_money_cell"])

    # L3: at the floor the corridor must repeat the ladder's own money cell.
    lad = L.build(capital=L.FLOOR_CNY)
    ladder_money = max(lad["cells"], key=lambda r: r["annual_profit_cny"])["cell"]
    same = level(L.FLOOR_CNY)
    chk("L3 20M level reproduces the ladder's quoted money cell",
        same["quoted_money_cell"] == ladder_money,
        "%s vs %s" % (same["quoted_money_cell"], ladder_money))

    # L4: a wallet larger than every cell must read None, never 0 (r2571: zero != unmeasured).
    synth = _synth_cells([("A", 8e6, 0.10, -0.20), ("B", 12e6, 0.09, -0.18)])
    saved = (L.load_inputs, L.build)
    try:
        def fake_load(frontier_path=None, admission_path=None):
            return synth[0], synth[2], synth[1], synth[3]
        L.load_inputs = fake_load
        fake = level(20_000_000.0)
        chk("L4 a wallet above every ceiling reads None, not zero",
            fake["realisable_money_cell"] is None and fake["realisable_money_profit_cny"] is None
            and fake["unbuyable_profit_cny"] is None and fake["n_carriers"] == 0,
            "%r / %r" % (fake["realisable_money_cell"], fake["realisable_money_profit_cny"]))

        # L5: rising capital can never raise the carrier count.
        lv_small = level(6_000_000.0)
        chk("L5 carrier count is non-increasing in the wallet",
            lv_small["n_carriers"] >= fake["n_carriers"] and fake["n_carriers"] == 0,
            "%d vs %d" % (lv_small["n_carriers"], fake["n_carriers"]))

        # L6: words follow the numbers -- a fall in money must be named as a fall.
        falling = [{"capital_cny": 1e7, "n_carriers": 5, "realisable_money_cell": "A",
                    "realisable_money_profit_cny": 100.0, "quoted_money_cell": "A"},
                   {"capital_cny": 3e7, "n_carriers": 1, "realisable_money_cell": "B",
                    "realisable_money_profit_cny": 40.0, "quoted_money_cell": "A"}]
        w = corridor_words(falling)
        chk("L6 money falling is named, not smoothed",
            w["money"] == "MONEY_FALLS_AS_CAPITAL_RISES" and w["ceiling"] == "CEILING_IS_ONE_CELL"
            and w["quoting"] == "QUOTED_PROFIT_IS_UNBUYABLE_AT_THIS_WALLET", str(w))

        # L7: a corridor whose quoted cell is always buyable must not claim otherwise.
        flat = [{"capital_cny": 1e7, "n_carriers": 5, "realisable_money_cell": "A",
                 "realisable_money_profit_cny": 100.0, "quoted_money_cell": "A"},
                {"capital_cny": 2e7, "n_carriers": 3, "realisable_money_cell": "A",
                 "realisable_money_profit_cny": 200.0, "quoted_money_cell": "A"}]
        w2 = corridor_words(flat)
        chk("L7 quoting word is earned, not assumed",
            w2["quoting"] == "QUOTED_MONEY_CELL_IS_BUYABLE_AT_EVERY_LEVEL"
            and w2["money"] == "MONEY_RISES_WITH_CAPITAL", str(w2))

        # L8: staircase is ordered by capacity, descending.
        st = staircase(10_000_000.0)
        aums = [c["aum_5pct"] for c in st["cells"]]
        chk("L8 staircase descends by capacity",
            all(a >= b for a, b in zip(aums, aums[1:])) and len(aums) == 2, str(aums))

        # L9: the page renders Chinese prose and the two wallet numbers.
        page = render_page({"evidence_cutoff": "2026-12-09", "tape_bar": "2026-12-09",
                            "levels": [fake, lv_small], "words": w, "ceiling": ceiling(20_000_000.0),
                            "staircase": st, "honest": []})
        chk("L9 page carries the wallet numbers and Chinese prose",
            "本金" in page and "装得下" in page and ("2000 万" in page or "1000 万" in page),
            page[:120])

        # L10: the ceiling cell is the widest one, and its profit claim is sized on the
        # largest wallet (so a reader can see the gap even when it cannot be bought).
        ce = ceiling(20_000_000.0)
        chk("L10 ceiling names the widest cell and sizes the gap on the largest wallet",
            ce["cell"] == "B" and abs(ce["profit_at_largest_wallet_cny"] - 20_000_000.0 * 0.09) < 1.0
            and ce["carries_largest_wallet"] is False, str(ce))
    finally:
        L.load_inputs, L.build = saved

    # L11: the live face agrees with itself (re-run is byte-stable after elapsed_sec).
    a = build()
    b = build()
    for x in (a, b):
        x.pop("elapsed_sec", None)
    chk("L11 two runs are byte-identical after elapsed_sec",
        json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True))

    ok = len(legs) - len(bad)
    for name, cond, detail in legs:
        print("%s %s%s" % ("PASS" if cond else "FAIL", name, (" :: " + detail) if not cond else ""))
    print("SELFTEST %d/%d %s" % (ok, len(legs), "ALL PASS" if not bad else "FAILED: " + ",".join(bad)))
    return 0 if not bad else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
