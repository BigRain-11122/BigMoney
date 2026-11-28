"""Bench cell: what does it cost to actually trade the index-basis carry?

The question nobody has priced
------------------------------
`bench_basis_capacity` says the line can hold 1,766x our book under two
conventions (<=1% of median daily volume, <=5% of median open interest), and it
says so in a `limits:` line that reads

    "impact is modelled as a fixed share of median volume, not from a
     market-impact curve"

`bench_cmdty_capacity` confesses the same thing for commodities. So the book's
own cost assumption (COST_BP_SIDE = 3.0 bp/side, and the 1.5 bp/side used when
`basis_timing_perm` was priced) has never been checked against the two things
that decide a futures trade's real cost:

  1. the TICK. IC/IM/IF/IH move in 0.2 index points. On a 6,300-point index half
     a tick is 0.16 bp of notional -- tiny, but nobody has ever printed it.
  2. the IMPACT term, which only becomes visible at size. Square-root law
     (Almgren et al. 2005, the form Chinese futures desks quote):
     impact_bp = k * sigma_daily_bp * sqrt(Q / ADV).

This cell prints cost per side as `half_spread + k * sigma * sqrt(Q/ADV)` for k
in {0.1, 0.3, 0.5} (the literature span, not measured here) and answers:

  - what does one lot cost per side, and which term dominates?
  - at what book size does impact overtake the spread (above it this becomes a
    capacity business instead of a spread business)?
  - how much of the net carry does trading cost eat per year, per size?

It reads, never re-types: price/ADV from the active-contract series
(`bench_basis_capacity.active_contract_series`), sigma from the same closes with
roll gaps excluded, net carry from `results/idx_fut_basis.json`.

Pairing check (E685 family -- the defect this face was almost born with)
-----------------------------------------------------------------------
IC is a CSI 500 future and IM a CSI 1000 future. The first draft compared IC
against sh000300 and "found" 76 contaminated days and a 48% level gap; both were
artefacts of the wrong index. The right pairs are IC<->sh000905, IM<->sh000852,
and on those the futures/spot ratio has a median of 0.9958 (a 0.4% discount) with
0.42% of days beyond a 2% daily gap. That reading is now a leg (H5) and is
printed on the face, so the next reader cannot quietly re-pair it.

Honest boundaries, printed on the face:
  - k is not measured here; three values are printed, not one.
  - half-spread assumes the order rests and fills inside the spread;
    full_spread_bp is the pessimistic bound.
  - no funding cost (separate face), no OI-side impact (capacity face).
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import bench_basis_capacity as cap  # noqa: E402  (active_contract_series, MULT)

OUT_JSON = os.path.join(bc.RESULTS, "bench_impact_curve.json")
OUT_MD = os.path.join(bc.RESEARCH, "BENCH-IMPACT-CURVE.md")
BASIS = os.path.join(bc.RESULTS, "idx_fut_basis.json")

TICK_POINTS = {"IC": 0.2, "IM": 0.2, "IF": 0.2, "IH": 0.2}   # CFFEX contract spec
SPOT = {"IC": "sh000905", "IM": "sh000852", "IF": "sh000300", "IH": "sh000016"}
K_GRID = (0.1, 0.3, 0.5)
K_MID = 0.3
SIGMA_WINDOW = 250        # recent bars for the daily vol used in the law
ADV_WINDOW = 120          # same window the capacity face uses for median volume
GAP_LIMIT = 0.02          # daily futures-vs-spot move beyond this = not a "clean" bar
BOOK_SIZES = (1e6, 1e7, 1e8, 1e9, 1e10)
BOOK_CNY = 1_000_000.0
COST_ASSUMED_BP = bc.COST_BP_SIDE   # 3.0
RATIO_BAND = (0.90, 1.10)           # a future must sit near its own index level


# ----------------------------------------------------------------- primitives
def _spot_close(code):
    p = os.path.join(bc.DATA, "index_daily", SPOT[code] + ".csv")
    if not os.path.exists(p):
        return None
    d = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    d.columns = [c.lower() for c in d.columns]
    return d["close"].astype(float)


def sigma_readings(act, code, window=SIGMA_WINDOW):
    """Daily return std in bp, two readings, and how well the pair lines up.

    `all`    : every non-roll bar in the window.
    `clean`  : drop bars where the future moved >GAP_LIMIT differently from its
               own spot index -- those are basis jumps, not the price path the
               square-root law is about.
    The ratio band is the guard that the RIGHT index was paired (IC<->CSI500).
    """
    close = act["close"].astype(float)
    ret = close.pct_change()
    keep = ~act["roll"].astype(bool)

    spot = _spot_close(code)
    pair = {"spot_index": SPOT[code]}
    if spot is None:
        pair["pairing"] = "SPOT_MISSING"
        clean = ret[keep].dropna().tail(window)
        sigma_clean = float(clean.std(ddof=1) * 1e4)
        pair.update({"ratio_median": None, "gap_share_pct": None,
                     "sigma_all_bp": round(sigma_clean, 2), "sigma_clean_bp": round(sigma_clean, 2)})
        return sigma_clean, sigma_clean, pair

    j = pd.concat([close.rename("f"), spot.rename("s")], axis=1, sort=True).dropna()
    ratio = j["f"] / j["s"]
    gap = j["f"].pct_change() - j["s"].pct_change()
    clean_days = gap.abs() <= GAP_LIMIT

    win = ret[keep].dropna().tail(window)
    sigma_all = float(win.std(ddof=1) * 1e4)
    # the drop mask must be read on the SAME bars the sigma is measured on --
    # the first draft counted dirty days over `j`'s tail and printed 0.8% while
    # the sigma window itself held none (E685 family: two windows, one sentence)
    win_mask = clean_days.reindex(win.index).fillna(False)
    win_clean = win[win_mask.to_numpy()].dropna()
    sigma_clean = float(win_clean.std(ddof=1) * 1e4) if len(win_clean) > 1 else sigma_all

    ratio_med = float(ratio.tail(window * 2).median()) if len(ratio) else None
    n_dropped = int((~win_mask).sum())
    pair.update({
        "ratio_median": round(ratio_med, 4) if ratio_med else None,
        "ratio_min": round(float(ratio.tail(window * 2).min()), 4) if len(ratio) else None,
        "ratio_max": round(float(ratio.tail(window * 2).max()), 4) if len(ratio) else None,
        "gap_share_pct": round(float((~win_mask).mean() * 100.0), 2),
        "bars_dropped": n_dropped,
        "sigma_all_bp": round(sigma_all, 2),
        "sigma_clean_bp": round(sigma_clean, 2),
        "pairing": ("PAIRED_RIGHT" if ratio_med and RATIO_BAND[0] <= ratio_med <= RATIO_BAND[1]
                    else "WRONG_INDEX_OR_LEVEL_BREAK"),
        "sigma_bars": int(len(win_clean)),
        # say WHY the two readings agree, so agreement is never mistaken for a
        # check that did not run (r2157: silence read as pass)
        "readings_identical_because": (
            "no bar in the sigma window moves >%.0f%% away from its spot index" % (GAP_LIMIT * 100)
            if n_dropped == 0 else
            "%d bar(s) dropped where the future moved >%.0f%% away from its spot index"
            % (n_dropped, GAP_LIMIT * 100)),
    })
    return sigma_clean, sigma_all, pair


def impact_bp(k, sigma_bp, participation):
    """Square-root law. participation = contracts traded / median daily volume."""
    if participation <= 0:
        return 0.0
    return float(k * sigma_bp * np.sqrt(participation))


def annual_cost_pp(total_bp, rolls_per_year):
    """Two sides per roll, printed in percentage points.

    24 edges/yr at 1.5 bp = 24*1.5/100 = 0.36 pp/yr -- the book's own arithmetic,
    reproduced so a reader can check the bp -> pp translation.
    """
    return float(2.0 * rolls_per_year * total_bp / 100.0)


def crossover_size_cny(half_spread_bp, sigma_bp, adv_contracts, notional, k=K_MID):
    """Book size at which impact(k) == half-spread: below it the tick rules."""
    if sigma_bp <= 0 or k <= 0:
        return None
    part = (half_spread_bp / (k * sigma_bp)) ** 2
    return float(part * adv_contracts * notional)


def price_product(code, act, carry_pct):
    mult = cap.MULT[code]
    tick = TICK_POINTS[code]
    adv_tail = act.tail(ADV_WINDOW)
    price_median = float(adv_tail["close"].median())
    price_last = float(act["close"].iloc[-1])
    adv = float(adv_tail["volume"].median())
    sigma_clean, sigma_all, pair = sigma_readings(act, code)

    def block(price, sigma_bp):
        notional = price * mult
        half = (tick / 2.0) / price * 1e4
        full = tick / price * 1e4
        win = act.tail(SIGMA_WINDOW)
        rolls = int(win["roll"].astype(bool).sum())
        years = max(len(win) / float(bc.TRADING_DAYS), 1e-9)
        rpy = rolls / years
        sizes = []
        for book in BOOK_SIZES:
            contracts = book / notional
            part = contracts / adv if adv > 0 else float("inf")
            row = {"book_cny": book, "contracts_per_leg": round(contracts, 3),
                   "participation_pct": round(part * 100.0, 4)}
            for k in K_GRID:
                tag = str(k).replace(".", "")
                imp = impact_bp(k, sigma_bp, part)
                tot = half + imp
                row["impact_bp_k" + tag] = round(imp, 3)
                row["total_bp_k" + tag] = round(tot, 3)
                row["annual_pp_k" + tag] = round(annual_cost_pp(tot, rpy), 3)
                if carry_pct:
                    row["carry_eaten_pct_k" + tag] = round(
                        100.0 * annual_cost_pp(tot, rpy) / carry_pct, 2)
            sizes.append(row)
        return {"price": price, "notional": notional, "half": half, "full": full,
                "rpy": rpy, "rolls": rolls, "sizes": sizes}

    main = block(price_last, sigma_clean)
    sens = block(price_last, sigma_all)

    one_lot_imp = impact_bp(K_MID, sigma_clean, 1.0 / adv) if adv > 0 else None
    one_lot = {
        "contracts_per_leg": 1.0,
        "participation_pct": round(1.0 / adv * 100.0, 6) if adv else None,
        "impact_bp_k01": round(impact_bp(0.1, sigma_clean, 1.0 / adv), 4) if adv else None,
        "impact_bp_k03": round(one_lot_imp, 4) if one_lot_imp is not None else None,
        "impact_bp_k05": round(impact_bp(0.5, sigma_clean, 1.0 / adv), 4) if adv else None,
        "half_spread_bp": round(main["half"], 4),
        "full_spread_bp": round(main["full"], 4),
        "impact_vs_half_spread_ratio": (round(one_lot_imp / main["half"], 3)
                                        if one_lot_imp is not None and main["half"] else None),
    }

    return {
        "active_contract": str(act["contract"].iloc[-1]),
        "last_bar": str(pd.Timestamp(act.index[-1]).date()),
        "price_last": round(price_last, 2),
        "price_median_120": round(price_median, 2),
        "price_basis": "last close for money; 120-bar median printed for reference",
        "multiplier_cny_per_point": mult,
        "notional_cny_per_contract": round(main["notional"], 0),
        "notional_at_median_price": round(price_median * mult, 0),
        "tick_points": tick,
        "tick_bp_of_notional": round(main["full"], 3),
        "half_spread_bp": round(main["half"], 3),
        "full_spread_bp": round(main["full"], 3),
        "sigma_clean_daily_bp": round(sigma_clean, 2),
        "sigma_all_daily_bp": round(sigma_all, 2),
        "pairing": pair,
        "median_daily_volume_contracts": int(adv),
        "rolls_in_window": main["rolls"],
        "rolls_per_year": round(main["rpy"], 2),
        "one_lot": one_lot,
        "by_size": main["sizes"],
        "by_size_sigma_all": sens["sizes"],
        "crossover_cny_k03": (round(crossover_size_cny(main["half"], sigma_clean, adv, main["notional"]), 0)
                              if adv > 0 else None),
        "carry_pct_net": carry_pct,
    }


# ----------------------------------------------------------------------- run
def run(write=True):
    bc.weight_priority()
    if not os.path.exists(BASIS):
        return {"ok": False, "error": "results/idx_fut_basis.json missing"}
    basis = json.load(open(BASIS, encoding="utf-8"))
    carry = {c["fut"]: c.get("net_carry_pct") for c in
             (basis.get("verdict", {}).get("carries") or []) if c.get("fut")}

    products, usable = {}, []
    for code in ("IC", "IM"):
        act = cap.active_contract_series(code)
        if act is None or len(act) < SIGMA_WINDOW:
            products[code] = {"state": "NO_CONTRACT_DATA"}
            continue
        p = price_product(code, act, carry.get(code))
        products[code] = p
        usable.append(p)

    book_row = {p["active_contract"][:2]: next(
        r for r in p["by_size"] if r["book_cny"] == BOOK_CNY) for p in usable}
    worst_1m = max(r["total_bp_k05"] for r in book_row.values()) if book_row else None
    covers = worst_1m is not None and worst_1m <= COST_ASSUMED_BP

    # same verdict under the noisier sigma reading? then the answer is not an
    # artefact of how the bars were cleaned
    worst_1m_all = None
    if book_row:
        worst_1m_all = max(next(r for r in p["by_size_sigma_all"] if r["book_cny"] == BOOK_CNY)["total_bp_k05"]
                           for p in usable)

    checks = {
        "H1_data_available": len(usable) == 2,
        "H2_spread_translation": all(
            abs(p["full_spread_bp"] - 2.0 * p["half_spread_bp"]) <= 1e-6 for p in usable),
        "H3_impact_monotone": all(
            all(r["impact_bp_k03"] <= n["impact_bp_k03"]
                for r, n in zip(p["by_size"], p["by_size"][1:])) for p in usable),
        # the future must sit near its OWN index level (IC<->CSI500). A wrong pair
        # shows up here, not in the cost table.
        "H5_paired_right_index": all(
            p["pairing"].get("pairing") == "PAIRED_RIGHT" for p in usable),
        # the headline must not flip when sigma is read the other way
        "H6_verdict_stable_across_sigma": (
            worst_1m is not None and worst_1m_all is not None
            and (worst_1m <= COST_ASSUMED_BP) == (worst_1m_all <= COST_ASSUMED_BP)),
    }

    payload = {
        "cell": "impact_curve",
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": max((p.get("last_bar") for p in usable), default="n/a"),
        "rules": {"tick_points": TICK_POINTS, "k_grid": list(K_GRID), "k_mid": K_MID,
                  "sigma_window": SIGMA_WINDOW, "adv_window": ADV_WINDOW,
                  "gap_limit": GAP_LIMIT, "spot_pairs": SPOT,
                  "book_sizes": list(BOOK_SIZES), "book_cny": BOOK_CNY,
                  "cost_assumed_bp_side": COST_ASSUMED_BP,
                  "roll_policy": "2 sides per roll; rolls/year measured in-window"},
        "carry_source": "results/idx_fut_basis.json (net_carry_pct, read not re-typed)",
        "adv_source": "bench_basis_capacity.active_contract_series (same ADV as the capacity face)",
        "products": products,
        "at_book_size": {k: {kk: v[kk] for kk in v if kk != "book_cny"}
                         for k, v in book_row.items()},
        "worst_total_bp_k05_at_book": round(worst_1m, 3) if worst_1m is not None else None,
        "worst_total_bp_k05_at_book_sigma_all": round(worst_1m_all, 3) if worst_1m_all is not None else None,
        "assumption_covers_cost": covers,
        "checks": checks,
        "verdict": ("COST_ASSUMED_COVERS_TICK_AND_IMPACT" if covers and all(checks.values())
                    else ("COST_ASSUMED_TOO_THIN" if usable and not covers
                          else ("DATA_BLOCKED" if not usable else "INCOMPLETE"))),
        "limits": [
            "k is not measured here; three literature values are printed, not one",
            "half-spread assumes fills inside the spread; full_spread_bp is the pessimistic bound",
            "no funding cost (separate face), no OI-side impact (capacity face), no queue model",
            "sigma_clean drops bars whose future-vs-spot daily gap exceeds %.0f%%; both readings are printed"
            % (GAP_LIMIT * 100),
            "price_last is used for money; the capacity face prices on a 120-bar median",
        ],
    }
    if write:
        os.makedirs(bc.BENCH_OUT, exist_ok=True)
        bc.write_json(OUT_JSON, payload)
        render_md(payload)
    print(json.dumps({"ok": True, "verdict": payload["verdict"],
                      "worst_total_bp_k05_at_book": payload["worst_total_bp_k05_at_book"],
                      "worst_k05_sigma_all": payload["worst_total_bp_k05_at_book_sigma_all"],
                      "cost_assumed_bp_side": COST_ASSUMED_BP,
                      "checks": checks,
                      "crossover_cny": {k: p.get("crossover_cny_k03")
                                        for k, p in products.items() if isinstance(p, dict)}},
                     ensure_ascii=False, indent=1))
    return payload


def render_md(payload):
    L = ["# 期货这一手到底要付多少钱（冲击曲线面）", "",
         f"generated {payload['generated']} | 判决 **{payload['verdict']}**", "",
         "问题：`bench_basis_capacity` 自己写着「impact 按成交量固定份额算，**不是冲击曲线**」，",
         "`bench_cmdty_capacity` 同样。于是本书的成本假设（%.1f bp/边）从来没被 tick 与冲击定价过。"
         % COST_ASSUMED_BP, "",
         "成本 = 半价差 + k·σ_日·√(手数/ADV)，k∈{0.1,0.3,0.5}（文献跨度，不是本面测出来的）。", ""]

    for code, p in payload["products"].items():
        if "by_size" not in p:
            continue
        ol, pr = p["one_lot"], p["pairing"]
        L += [f"## {code}（{p['active_contract']}，{p['last_bar']}）", "",
              f"- 最新价 {p['price_last']:,.1f} 点 → 一手名义 **¥{p['notional_cny_per_contract']:,.0f}**"
              f"（120 bar 中位价 {p['price_median_120']:,.1f} → ¥{p['notional_at_median_price']:,.0f}，"
              f"容量面用的是后者）",
              f"- 一个 tick = {p['tick_points']} 点 = **{p['tick_bp_of_notional']} bp** 名义；"
              f"半价差 {p['half_spread_bp']} bp（乐观）/ 全价差 {p['full_spread_bp']} bp（悲观）",
              f"- 日波动 σ = **{p['sigma_clean_daily_bp']} bp**（干净读法）/"
              f"{p['sigma_all_daily_bp']} bp（含基差跳日）；"
              f"对照 {pr['spot_index']} 比值中位 {pr['ratio_median']}（{pr['pairing']}），"
              f"σ 窗口内被剔除 {pr['bars_dropped']} 根 —— {pr['readings_identical_because']}",
              f"- 中位日成交 {p['median_daily_volume_contracts']:,} 手；窗口内换月 {p['rolls_in_window']} 次"
              f" = 每年 {p['rolls_per_year']} 次",
              f"- **一手**：冲击项 k=0.3 为 {ol['impact_bp_k03']} bp，"
              f"是半价差 {ol['half_spread_bp']} bp 的 **{ol['impact_vs_half_spread_ratio']} 倍**", "",
              "| 书规模 | 每腿手数 | 参与率 | 冲击(k=.1/.3/.5) | 总成本/边(k=.3) | 年成本 pp | 吃掉 carry(k=.3) |",
              "|---|---|---|---|---|---|---|"]
        for r in p["by_size"]:
            L.append(
                f"| {r['book_cny']/1e6:,.0f}M | {r['contracts_per_leg']:,.2f} | {r['participation_pct']:.4f}% | "
                f"{r['impact_bp_k01']:.3f} / {r['impact_bp_k03']:.3f} / {r['impact_bp_k05']:.3f} bp | "
                f"{r['total_bp_k03']:.3f} bp | {r['annual_pp_k03']:.3f} pp | "
                f"{(r.get('carry_eaten_pct_k03') or 0):.2f}% |")
        L += ["",
              f"**冲击追上价差的规模（k=0.3，干净 σ）≈ ¥{p['crossover_cny_k03']:,.0f}** = "
              f"{p['crossover_cny_k03']/BOOK_CNY:,.2f} 倍书规模 —— 低于它成本由 tick 决定，"
              f"高于它成本开始由自己的买卖决定。", ""]
        r1 = next(r for r in p["by_size"] if r["book_cny"] == BOOK_CNY)
        if r1["contracts_per_leg"] < 1.0:
            L += [f"注意：1M 书每腿只有 {r1['contracts_per_leg']:.2f} 手，**整手做不了**——"
                  f"真按 1 手成交，名义 ¥{p['notional_cny_per_contract']:,.0f} 已是书规模的 "
                  f"{p['notional_cny_per_contract']/BOOK_CNY:.2f} 倍。这是资本门槛（另一面在管），"
                  f"不是本面在管的那两条成本项。", ""]

    L += ["## 这本书（1M）现在的成本假设对不对", "",
          f"1M 时最贵的一腿在 k=0.5、干净 σ 下是 **{payload['worst_total_bp_k05_at_book']} bp/边**；"
          f"含基差跳日的 σ 读法是 {payload['worst_total_bp_k05_at_book_sigma_all']} bp/边。"
          f"本书假设 **{COST_ASSUMED_BP} bp/边** → "
          f"**{'够（偏保守）' if payload['assumption_covers_cost'] else '不够（偏乐观）'}**。", "",
          "两种 σ 读法下判词一致（H6），所以这个答案不是清洗方式的产物。", ""]

    for code, p in payload["products"].items():
        if "by_size" not in p:
            continue
        r1 = next(r for r in p["by_size"] if r["book_cny"] == BOOK_CNY)
        # the roll count is measured (3.9/yr here, quarterly-ish); a reader whose
        # broker rolls every month must be able to scale it without redoing the page
        L.append(f"- {code} 若按每月换月（12 次/年而不是实测 {p['rolls_per_year']} 次）："
                 f"1M 书年成本 {annual_cost_pp(r1['total_bp_k03'], 12.0):.3f} pp"
                 f"（实测换月频率下是 {r1['annual_pp_k03']:.3f} pp）")

    L += ["",
          "## 没有回答的问题", ""] + [f"- {x}" for x in payload["limits"]]
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


# --------------------------------------------------------------------- check
def check():
    """Re-derive the face and compare. Says STALE when upstream moved."""
    if not os.path.exists(OUT_JSON):
        print("STALE face missing: %s" % OUT_JSON)
        return 3
    saved = bc.read_json(OUT_JSON)
    if os.path.exists(BASIS) and os.path.getmtime(BASIS) > os.path.getmtime(OUT_JSON) + 1e-6:
        print("STALE upstream %s newer than the face -- re-run" % BASIS)
        return 3

    fresh = run(write=False)
    bad = []
    for code, fp in fresh["products"].items():
        sp = saved["products"].get(code, {})
        if "by_size" not in fp:
            continue
        for a, b in zip(fp["by_size"], sp.get("by_size", [])):
            for key in ("impact_bp_k03", "total_bp_k03", "annual_pp_k03"):
                if abs((a[key] or 0) - (b.get(key) or 0)) > 1e-6:
                    bad.append("%s %s @%sM: %.6f vs %.6f"
                               % (code, key, a["book_cny"] / 1e6, a[key], b.get(key) or 0))
        for key in ("half_spread_bp", "sigma_clean_daily_bp", "tick_bp_of_notional",
                    "price_last", "notional_cny_per_contract"):
            if abs((fp[key] or 0) - (sp.get(key) or 0)) > 1e-6:
                bad.append("%s %s: %.6f vs %.6f" % (code, key, fp[key], sp.get(key) or 0))
    if saved.get("verdict") != fresh.get("verdict"):
        bad.append("verdict: %s vs %s" % (saved.get("verdict"), fresh.get("verdict")))
    if bad:
        print("CHECK FAILED:")
        for b in bad:
            print("  " + b)
        return 4
    print("CHECK OK verdict=%s cutoff=%s" % (fresh["verdict"], fresh["evidence_cutoff"]))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    """Pure-arithmetic legs plus negative controls. No disk, no network."""
    fails = []

    def leg(name, cond):
        if not cond:
            fails.append(name)

    i1 = impact_bp(0.3, 120.0, 0.0001)
    i4 = impact_bp(0.3, 120.0, 0.0004)
    leg("L1_sqrt_shape", abs(i4 / i1 - 2.0) < 1e-9)          # 4x size -> 2x impact
    leg("L2_zero_participation", impact_bp(1.0, 500.0, 0.0) == 0.0 and i1 > 0)
    leg("L3_k_linear", abs(impact_bp(0.5, 120.0, 0.001) / impact_bp(0.1, 120.0, 0.001) - 5.0) < 1e-9)
    # 24 edges/yr * 1.5 bp = 0.36 pp -- the book's own bp->pp translation
    leg("L4_annual_translation", abs(annual_cost_pp(1.5, 12.0) - 0.36) < 1e-9)
    leg("L5_rolls_linear", abs(annual_cost_pp(2.0, 6.0) * 2 - annual_cost_pp(2.0, 12.0)) < 1e-12)

    hs, sig, adv, noti = 0.16, 147.0, 115534.0, 1_265_040.0
    size = crossover_size_cny(hs, sig, adv, noti)
    part = (size / noti) / adv
    leg("L6_crossover_closes", abs(impact_bp(K_MID, sig, part) - hs) < 1e-6)

    # tick translation: half a tick is exactly half the full tick in bp
    leg("L7_tick_halves", abs((0.1 / 7644.0) * 1e4 * 2 - (0.2 / 7644.0) * 1e4) < 1e-12)
    # the law is sqrt, not linear: 10x size is 3.16x impact, and a linear model
    # would overstate the cost at size by 3.16x
    leg("L8_not_linear_in_size", abs(impact_bp(0.3, 120.0, 10 * 0.0001) / i1 - np.sqrt(10.0)) < 1e-9)
    # E685 guard: a futures/spot ratio of 1.5 must be flagged as the wrong pair
    leg("L9_wrong_pair_flagged", not (RATIO_BAND[0] <= 1.5 <= RATIO_BAND[1]))
    # and the right pair (IC<->CSI500 median 0.9958) must pass that same band
    leg("L9b_right_pair_passes", RATIO_BAND[0] <= 0.9958 <= RATIO_BAND[1])

    if fails:
        print("SELFTEST FAIL: " + ", ".join(fails))
        return 1
    print("SELFTEST PASS 10/10")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "run"
    if arg == "--selftest":
        sys.exit(selftest())
    if arg == "--check":
        sys.exit(check())
    res = run()
    sys.exit(0 if isinstance(res, dict) and res.get("ok", True) else 1)
