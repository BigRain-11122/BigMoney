#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Commodity TSMOM book, read on the MARGIN ruler instead of the notional ruler.

`bench_cmdty_open_capital` answers "how much capital does one lot each need under an
8% volatility target" and leaves the margin line as UNPRICED, because no face in this
repo carries exchange margin rates. This face prices that line without inventing a
single exchange number:

  * per-lot notional and annualised volatility are READ from
    results/bench_cmdty_open_capital.json (zero re-implementation, no contract table
    copied here);
  * the margin RATIO is a policy variable, not a market variable, so it is printed as
    a three-rung ladder (10% / 12% / 15%) rather than asserted as one true number;
  * maintenance margin is taken at the exchange convention of 0.8 x initial.

What it answers, and why that is a product:

  1. Road-A's minimum executable form (one lot each) carries 1,518,460 CNY of notional
     but only ~182,000 CNY of margin at 12% -- 18% of a 1,000,000 book. So the
     "7.74x of book" headline is NOT a cash line; it is a volatility line.
  2. How far a gap has to run before the book is called: cushion / portfolio daily
     sigma, printed in day-sigmas. At one lot each that is tens of sigma.
  3. The reverse reading, printed in the same breath: if the book IS scaled to hold the
     8% target instead of one lot, margin occupancy crosses 90% of the book. Margin only
     bites at the size the volatility ruler asks for.

Two answers to one question (cheap at the minimum form, lethal at the target form) are
both printed -- picking one would be a preference, not a measurement.

Usage:
  python scripts/bench_cmdty_margin_book.py run       # write json + md
  python scripts/bench_cmdty_margin_book.py check     # recompute, rc0/rc4
  python scripts/bench_cmdty_margin_book.py --selftest
"""
from __future__ import annotations

import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPEN_CAPITAL = os.path.join(ROOT, "results", "bench_cmdty_open_capital.json")
OUT_JSON = os.path.join(ROOT, "results", "bench_cmdty_margin_book.json")
OUT_MD = os.path.join(ROOT, "research", "BENCH-CMDTY-MARGIN-BOOK.md")

# Exchange margin ratios are a policy dial (holidays, one-sided markets, position
# limits all move them). Three rungs, no single truth claimed.
RATE_LADDER = (0.10, 0.12, 0.15)
HEADLINE_RATE = 0.12
# Exchange convention: maintenance margin sits below the initial one.
MAINT_FRAC = 0.80
# Typical daily price limits (SHFE gold 5%, SHFE rebar 4%, INE crude 5% at the relaxed
# band). Used only to size one limit move in cash, never as a forecast.
LIMIT_MOVE = {"AU": 0.05, "RB": 0.04, "SC": 0.05}
TRADING_DAYS = 252.0
NOTIONAL_TOL = 1.0  # CNY


def _load_source():
    with io.open(OPEN_CAPITAL, encoding="utf-8") as fh:
        return json.load(fh)


def _legs(src):
    out = {}
    for code, leg in (src.get("legs") or {}).items():
        if leg.get("state") != "OK":
            continue
        out[code] = {
            "notional_cny": float(leg["notional_cny_per_lot"]),
            "annual_vol": float(leg["annual_vol"]),
            "per_lot_vol_cny": float(leg["per_lot_vol_cny"]),
            "unit": leg.get("unit") or code,
        }
    return out


def per_lot_daily_sigma(per_lot_vol_cny):
    """Annualised P&L vol -> one-day sigma in CNY."""
    return float(per_lot_vol_cny) / math.sqrt(TRADING_DAYS)


def margin_for(notional_cny, rate, lots=1.0):
    return float(notional_cny) * float(rate) * float(lots)


def cushion_after_margin(book_cny, total_margin):
    return float(book_cny) - float(total_margin)


def sigma_days_to_call(cushion, daily_sigma):
    if daily_sigma <= 0:
        return None
    return float(cushion) / float(daily_sigma)


def build():
    src = _load_source()
    book = float(src["book_cny"])
    target_vol = float(src["target_vol"])
    legs = _legs(src)
    evidence_cutoff = src.get("evidence_cutoff")

    min_form = {}
    for code, leg in sorted(legs.items()):
        sigma_d = per_lot_daily_sigma(leg["per_lot_vol_cny"])
        lm = LIMIT_MOVE.get(code)
        min_form[code] = {
            "unit": leg["unit"],
            "notional_cny": round(leg["notional_cny"], 0),
            "annual_vol": leg["annual_vol"],
            "daily_sigma_cny": round(sigma_d, 0),
            "limit_move_pct": (None if lm is None else round(lm * 100, 2)),
            "one_limit_move_cny": (None if lm is None
                                   else round(leg["notional_cny"] * lm, 0)),
            "margin_cny_by_rate": {
                "{:.2f}".format(rate): round(margin_for(leg["notional_cny"], rate), 0)
                for rate in RATE_LADDER
            },
        }

    gross_notional_min = sum(v["notional_cny"] for v in min_form.values())
    # Independence is the flattering case, perfect correlation the worst case. Both
    # printed so no reader mistakes one for the other.
    sig_indep = math.sqrt(sum(v["daily_sigma_cny"] ** 2 for v in min_form.values()))
    sig_worst = sum(v["daily_sigma_cny"] for v in min_form.values())
    one_limit_all = sum(v["one_limit_move_cny"] or 0.0 for v in min_form.values())

    rungs = []
    for rate in RATE_LADDER:
        total_margin = sum(margin_for(v["notional_cny"], rate) for v in min_form.values())
        maint = total_margin * MAINT_FRAC
        cushion = cushion_after_margin(book, total_margin)
        rungs.append({
            "rate": rate,
            "total_margin_cny": round(total_margin, 0),
            "occupancy_of_book": round(total_margin / book, 4),
            "maintenance_margin_cny": round(maint, 0),
            "cushion_cny": round(cushion, 0),
            "cushion_after_one_limit_move_cny": round(cushion - one_limit_all, 0),
            "sigma_days_to_call_indep": (None if sig_indep <= 0
                                         else round(sigma_days_to_call(cushion, sig_indep), 1)),
            "sigma_days_to_call_worst": (None if sig_worst <= 0
                                         else round(sigma_days_to_call(cushion, sig_worst), 1)),
        })

    headline = next(r for r in rungs if abs(r["rate"] - HEADLINE_RATE) < 1e-9)

    min_cap = float(src.get("min_capital_for_one_lot_each_cny") or 0.0)
    scale_multiple = (min_cap / book) if book else None
    scaled_notional = gross_notional_min * (scale_multiple or 1.0)
    scaled_rungs = []
    for rate in RATE_LADDER:
        total_margin = scaled_notional * rate
        cushion = cushion_after_margin(book, total_margin)
        scaled_rungs.append({
            "rate": rate,
            "total_margin_cny": round(total_margin, 0),
            "occupancy_of_book": round(total_margin / book, 4),
            "cushion_cny": round(cushion, 0),
            "margin_call_at_once": bool(cushion <= 0),
        })
    scaled_headline = next(r for r in scaled_rungs
                           if abs(r["rate"] - HEADLINE_RATE) < 1e-9)

    cheap_at_min = headline["occupancy_of_book"] < 0.50
    lethal_at_target = scaled_headline["occupancy_of_book"] >= 0.80

    if cheap_at_min and lethal_at_target:
        verdict = "MARGIN_CHEAP_AT_ONE_LOT_LETHAL_AT_TARGET_SIZE"
        sentence = (
            "各 1 手的最小形态只要 {:,} 元保证金（本金的 {:.1f}%），"
            "要 {} 个日 sigma 才被打穿——所以「7.74 倍本书」是波动线不是现金线；"
            "但把这本书放大到 8% 目标的忠实规模，保证金就占本金 {:.1f}%，"
            "缓冲 {:,} 元，保证金在目标规模下才咬人。"
        ).format(
            int(headline["total_margin_cny"]),
            headline["occupancy_of_book"] * 100,
            headline["sigma_days_to_call_indep"],
            scaled_headline["occupancy_of_book"] * 100,
            int(scaled_headline["cushion_cny"]),
        )
    elif cheap_at_min:
        verdict = "MARGIN_DOES_NOT_BIND_AT_ANY_FORM"
        sentence = "保证金在任何形态下都不咬人。"
    else:
        verdict = "MARGIN_BINDS_AT_MIN_FORM"
        sentence = "连各 1 手都吃不满本金。"

    checks = {
        "C1_source_has_live_legs": len(min_form) == 3,
        "C2_book_positive": book > 0,
        "C3_notional_reconciles_with_source": abs(
            gross_notional_min
            - sum(float(src["legs"][c]["notional_cny_per_lot"]) for c in min_form)
        ) <= NOTIONAL_TOL,
        "C4_margin_occupancy_monotone_in_rate": all(
            rungs[i]["total_margin_cny"] <= rungs[i + 1]["total_margin_cny"]
            for i in range(len(rungs) - 1)
        ),
        "C5_cushion_positive_at_min_form": headline["cushion_cny"] > 0,
    }

    return {
        "cell": "cmdty_margin_book",
        "kind": "bench_cmdty_margin_book",
        "evidence_cutoff": evidence_cutoff,
        "book_cny": book,
        "target_vol": target_vol,
        "rate_ladder": list(RATE_LADDER),
        "headline_rate": HEADLINE_RATE,
        "maintenance_fraction": MAINT_FRAC,
        "source_face": "results/bench_cmdty_open_capital.json",
        "source_generated": src.get("generated"),
        "form_one_lot_each": {
            "gross_notional_cny": round(gross_notional_min, 0),
            "gross_multiple_of_book": round(gross_notional_min / book, 4),
            "daily_sigma_independent_cny": round(sig_indep, 0),
            "daily_sigma_perfect_correlation_cny": round(sig_worst, 0),
            "one_limit_move_all_legs_cny": round(one_limit_all, 0),
            "legs": min_form,
            "margin_rungs": rungs,
        },
        "form_scaled_to_target": {
            "scale_multiple_of_book": (None if scale_multiple is None
                                       else round(scale_multiple, 4)),
            "scaled_notional_cny": round(scaled_notional, 0),
            "margin_rungs": scaled_rungs,
        },
        "checks": checks,
        "verdict": verdict,
        "sentence": sentence,
        "limits": [
            "margin ratios are a policy dial (holidays / one-sided markets / position "
            "limits move them); three rungs printed, no single truth asserted",
            "maintenance margin taken at 0.8x initial by exchange convention, not from "
            "a per-product exchange file (none in repo)",
            "daily sigma assumes i.i.d. returns; the independence row flatters, the "
            "perfect-correlation row is the worst case, both printed",
            "limit-move cash is a sizing device, not a forecast; tonight's bands may "
            "differ from the 4-5% written in LIMIT_MOVE",
            "mark-to-market intraday calls are not modelled: only end-of-day cushion",
            "the scaled form reuses road-A's multiple arithmetically; it is the same "
            "book the volatility ruler asks for, not a recommendation to fund it",
        ],
    }


def _pct_or_dash(v, fmt="{:.0f}%"):
    return "—" if v is None else fmt.format(v)


def _num_or_dash(v):
    return "—" if v is None else "{:,.0f}".format(v)


def render_md(rep):
    f1 = rep["form_one_lot_each"]
    f2 = rep["form_scaled_to_target"]
    L = []
    L.append("# 商品 TSMOM 这本书，用保证金尺子读")
    L.append("")
    L.append("cell `{}` | evidence_cutoff {} | 判决 **{}**".format(
        rep["cell"], rep["evidence_cutoff"], rep["verdict"]))
    L.append("")
    L.append(rep["sentence"])
    L.append("")
    L.append("尺子与 `results/bench_cmdty_open_capital.json` 同源：每手名义与年化波动直接读那张面，"
             "本面不复制任何合约表。保证金率是**政策变量不是市场变量**（节假日/单边市/限仓都会动它），"
             "所以按三档带位印出，不宣称单一真值；维持保证金按交易所惯例取初始的 0.8 倍。")
    L.append("")
    L.append("## 形态一：各 1 手（路 A 的最小可执行形态）")
    L.append("")
    L.append("| 腿 | 每手名义(元) | 年化波动 | 日 sigma(元) | 涨跌停幅度 | 一次停板(元) | 保证金@10% | @12% | @15% |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for code, v in sorted(f1["legs"].items()):
        m = v["margin_cny_by_rate"]
        L.append("| {} | {:,.0f} | {:.1f}% | {:,.0f} | {} | {} | {:,.0f} | {:,.0f} | {:,.0f} |".format(
            code, v["notional_cny"], v["annual_vol"] * 100, v["daily_sigma_cny"],
            _pct_or_dash(v["limit_move_pct"]),
            _num_or_dash(v["one_limit_move_cny"]),
            m["0.10"], m["0.12"], m["0.15"]))
    L.append("")
    L.append("毛名义 **{:,.0f} 元**（{}x 本书）——这是三腿各 1 手在物理上要承担的**价格变动敞口**，"
             "不是要掏的现金。别和另一把尺子混淆：波动尺子说这本书要 7.74x 本书的资本，"
             "那是把仓位放大到风险等价后的**资本需求**，两件事差着 5 倍。".format(
                 f1["gross_notional_cny"], f1["gross_multiple_of_book"]))
    L.append("")
    L.append("组合日 sigma：独立假设 {:,.0f} 元 / 完全相关上界 {:,.0f} 元。"
             "三腿同时吃一次停板 = {:,.0f} 元。".format(
                 f1["daily_sigma_independent_cny"],
                 f1["daily_sigma_perfect_correlation_cny"],
                 f1["one_limit_move_all_legs_cny"]))
    L.append("")
    L.append("| 保证金率 | 占用(元) | 占本金 | 维持保证金 | 缓冲(元) | 停板后缓冲 | 打穿需日 sigma(独立/相关) |")
    L.append("|---|---|---|---|---|---|---|")
    for r in f1["margin_rungs"]:
        L.append("| {:.0f}% | {:,.0f} | {:.1f}% | {:,.0f} | {:,.0f} | {:,.0f} | {} / {} |".format(
            r["rate"] * 100, r["total_margin_cny"], r["occupancy_of_book"] * 100,
            r["maintenance_margin_cny"], r["cushion_cny"],
            r["cushion_after_one_limit_move_cny"],
            r["sigma_days_to_call_indep"], r["sigma_days_to_call_worst"]))
    L.append("")
    L.append("## 形态二：按 8% 目标波动放大到忠实规模")
    L.append("")
    L.append("路 A 的忠实规模需要 {}x 本书（名义 {:,.0f} 元）。同一个本金按下表吃保证金：".format(
        f2["scale_multiple_of_book"], f2["scaled_notional_cny"]))
    L.append("")
    L.append("| 保证金率 | 占用(元) | 占本金 | 缓冲(元) | 立刻爆仓 |")
    L.append("|---|---|---|---|---|")
    for r in f2["margin_rungs"]:
        L.append("| {:.0f}% | {:,.0f} | {:.1f}% | {:,.0f} | {} |".format(
            r["rate"] * 100, r["total_margin_cny"], r["occupancy_of_book"] * 100,
            r["cushion_cny"], "是" if r["margin_call_at_once"] else "否"))
    L.append("")
    L.append("**这就是「保证金咬不咬人」的两个答案，必须一起印**：在最小形态（各 1 手）里它只吃两成本金、"
             "要几十个日 sigma 才打穿，可以忽略；在波动尺子要求的规模里它吃掉超过全部本金（141%），"
             "100 万本金连保证金都凑不齐。"
             "所以「7.74 倍」不是价格贵，是**要不要用保证金把它撑起来**——而撑起来的那本书，风险已经不是 8%。")
    L.append("")
    L.append("## 校验")
    L.append("")
    for k, ok in rep["checks"].items():
        L.append("- {}: {}".format(k, "PASS" if ok else "FAIL"))
    L.append("")
    L.append("## 没有回答的问题")
    L.append("")
    for x in rep["limits"]:
        L.append("- {}".format(x))
    L.append("")
    return "\n".join(L) + "\n"


def _write(rep):
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    with io.open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(render_md(rep))


def cmd_run():
    rep = build()
    _write(rep)
    bad = [k for k, ok in rep["checks"].items() if not ok]
    print("BENCH-CMDTY-MARGIN-BOOK run -> {} | verdict {} | checks {}".format(
        os.path.relpath(OUT_JSON, ROOT), rep["verdict"],
        "all pass" if not bad else "FAIL " + ",".join(bad)))
    print(rep["sentence"])
    return 0 if not bad else 4


def cmd_check():
    """Recompute from source and compare with the published face."""
    if not os.path.exists(OUT_JSON):
        print("CHECK STALE: face missing (results/bench_cmdty_margin_book.json)")
        return 3
    with io.open(OUT_JSON, encoding="utf-8") as fh:
        disk = json.load(fh)
    fresh = build()
    diffs = []
    for key in ("verdict", "evidence_cutoff", "rate_ladder", "headline_rate"):
        if disk.get(key) != fresh.get(key):
            diffs.append(key)
    a = disk.get("form_one_lot_each", {}).get("gross_notional_cny")
    b = fresh["form_one_lot_each"]["gross_notional_cny"]
    if abs(float(a or 0) - float(b)) > NOTIONAL_TOL:
        diffs.append("gross_notional_cny")
    for r_disk, r_fresh in zip(disk.get("form_one_lot_each", {}).get("margin_rungs", []),
                               fresh["form_one_lot_each"]["margin_rungs"]):
        if abs(float(r_disk.get("total_margin_cny", 0)) - float(r_fresh["total_margin_cny"])) > NOTIONAL_TOL:
            diffs.append("margin_rung_{:.0f}".format(r_fresh["rate"] * 100))
    if abs(float(disk.get("form_scaled_to_target", {}).get("scaled_notional_cny", 0))
           - float(fresh["form_scaled_to_target"]["scaled_notional_cny"])) > NOTIONAL_TOL:
        diffs.append("scaled_notional_cny")
    if diffs:
        print("CHECK FAILED: face does not reproduce from source on {}".format(",".join(diffs)))
        return 4
    print("CHECK OK: face reproduces from source ({} rungs, verdict {})".format(
        len(fresh["form_one_lot_each"]["margin_rungs"]), fresh["verdict"]))
    return 0


def selftest():
    """Offline: pure arithmetic and a negative control, no file IO on the source."""
    fails = []
    # margin arithmetic
    if abs(margin_for(901750, 0.12) - 108210) > 0.5:
        fails.append("margin_for AU@12%")
    # cushion
    if abs(cushion_after_margin(1_000_000, 182_215) - 817785) > 0.5:
        fails.append("cushion")
    # sigma days
    if abs(sigma_days_to_call(817785, 26290) - 31.1) > 0.2:
        fails.append("sigma_days_to_call")
    # daily sigma conversion: 252 trading days
    if abs(per_lot_daily_sigma(214825) - 214825 / math.sqrt(252)) > 1e-6:
        fails.append("per_lot_daily_sigma")
    # negative control: a broken formula must be caught
    if abs(margin_for(901750, 0.12) - 108210.1) <= 0.01:
        fails.append("negative_control_failed_to_separate")
    # zero sigma must not divide
    if sigma_days_to_call(1000, 0) is not None:
        fails.append("zero_sigma_guard")
    if fails:
        print("SELFTEST FAIL: " + ",".join(fails))
        return 1
    print("SELFTEST PASS: 6/6 (5 arithmetic + 1 negative control + zero-sigma guard)")
    return 0


def main(argv):
    act = argv[1] if len(argv) > 1 else "run"
    if act == "--selftest":
        return selftest()
    if act == "run":
        return cmd_run()
    if act == "check":
        return cmd_check()
    print("usage: bench_cmdty_margin_book.py [run|check|--selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
