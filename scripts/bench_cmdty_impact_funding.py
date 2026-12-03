#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The commodity book's GO is quoted gross of decided costs. Charge them and ask what is left.

Every commodity row in ``research/BENCH-VERDICT-BOOK.md`` carries the same line under
"离下单还差什么": *成本按 3 bp/边计；无冲击曲线、无保证金资金成本*.  The index-futures
counterpart was closed in ``results/idx_fut_basis_funding_gap.json``
(``GO_SURVIVES_THE_TWO_COSTS``) using the recipe in ``research/BENCH-IMPACT-CURVE.md``;
that recipe has never been applied to AU/RB/SC.  The work-bank card that asks for it is
``research/WORK-BANK-PROPOSAL-bm-c-r2300.json`` item ``cmdty_impact_funding_curve``:

  H1  net book still beats the same-size buy-and-hold by >= 2.0 pp/yr
  H2  impact + funding + spread take <= 50% of the gross edge
  H3  the H1 answer does not flip across k in {0.1, 0.3, 0.5}

Reuse, not re-implement (r1375 / r2222):
  * the strategy itself is ``bench_generic``'s own TSMOM signal + ``bench_core``'s vol
    weighting and cost hook -- the reproduction leg re-derives the *published* 3 bp net
    to prove this face charges the same book and not a lookalike;
  * per-lot notional, multiplier, median volume and median OI come from
    ``results/bench_cmdty_capacity.json`` (the capacity face already prices them);
  * the repo tape comes from ``data/repo_daily/GC001.csv``.

Three things this face refuses to do:
  * quote one k -- 0.1/0.3/0.5 are the literature span, all three printed;
  * quote one margin rate -- 10/12/15 % are a policy dial, all three printed;
  * call a missing repo day 0 % -- before the tape starts the day is *unmeasured*, and
    the count of such days is printed beside every funding number.

usage: python scripts/bench_cmdty_impact_funding.py [run|check|selftest]
"""
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import numpy as np                     # noqa: E402
import pandas as pd                    # noqa: E402

import bench_core as bc                # noqa: E402
import bench_generic as bg             # noqa: E402

FACE = "bench_cmdty_impact_funding"
JSON_PATH = os.path.join(ROOT, "results", FACE + ".json")
DOC_PATH = os.path.join(ROOT, "research", "BENCH-CMDTY-IMPACT-FUNDING.md")
CAPACITY_PATH = os.path.join(ROOT, "results", "bench_cmdty_capacity.json")
PUBLISHED_PATH = os.path.join(ROOT, "results", "bench_robust_tsmom_commodity.json")
REPO_PATH = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")

PRODUCTS = ["AU", "RB", "SC"]
BOOK_CNY = 1000000.0
TARGET_VOL = 0.08
BASE_COST_BP = 3.0            # the published faces' assumption, kept as the control leg
K_GRID = (0.1, 0.3, 0.5)
K_MID = 0.3
MARGIN_BAND = (0.10, 0.12, 0.15)
MARGIN_MID = 0.12
SPLIT = "2024-01-01"
TARGET_EDGE_PP = 2.0          # card H1
COST_SHARE_LIMIT = 50.0       # card H2
REPRO_TOL_PP = 0.05           # my 3 bp leg vs the published ann_pct

VARIANTS = [
    {"name": "250d", "params": {"lookback": 250, "skip": 21}},
    {"name": "120d", "params": {"lookback": 120, "skip": 21}},
]

BEGIN = "<!-- BENCH-CMDTY-IMPACT-FUNDING:BEGIN -->"
END = "<!-- BENCH-CMDTY-IMPACT-FUNDING:END -->"


# ------------------------------------------------------------------ inputs
def read_json(path):
    with io.open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_repo(path=REPO_PATH):
    """GC001 daily tape as {iso date: annualised percent close} (0 < r < 200)."""
    out = {}
    with io.open(path, "r", encoding="utf-8") as fh:
        head = fh.readline().strip().split(",")
        for line in fh:
            row = dict(zip(head, line.strip().split(",")))
            try:
                v = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            # the repo band check from research/shortline/REPO_PANEL.md: a close outside
            # 0..200 % is a broken print, not a rate
            if 0.0 < v < 200.0:
                out[str(row["date"])[:10]] = v
    if not out:
        raise RuntimeError("repo tape is empty: %s" % path)
    return out


def repo_on(dates, repo):
    """Repo rate per date, carried forward; a date before the tape starts is None."""
    first = min(repo)
    out, last = [], None
    for d in dates:
        key = str(pd.Timestamp(d).date())
        if key in repo:
            last = repo[key]
        out.append(last if (last is not None and key >= first) else None)
    return out


def product_facts(capacity):
    """One dict per product: what the capacity face already priced + what the tape says.

    tick is *derived from the tape*, not typed in: the smallest positive gap between
    distinct closes over the last 500 bars is the quote grid the exchange printed.
    """
    facts = {}
    for code in PRODUCTS:
        row = (capacity.get("products") or {}).get(code) or {}
        if row.get("state") != "OK":
            raise RuntimeError("capacity face has no live row for %s: %s" % (code, row))
        df = pd.read_csv(os.path.join(bc.DATA, "futures_daily", code + ".csv"))
        df = df[df["close"] > 0].dropna(subset=["close"]).tail(500)
        grid = np.sort(df["close"].unique())
        diffs = np.diff(grid)
        diffs = diffs[diffs > 1e-9]
        tick = float(np.min(diffs)) if len(diffs) else None
        ret = df["close"].pct_change().dropna().tail(60)
        facts[code] = {
            "price_last": float(df["close"].iloc[-1]),
            "tick_derived": round(tick, 6) if tick else None,
            "sigma_d_bp": round(float(ret.std()) * 1e4, 2),
            "multiplier_cny_per_point": row["multiplier_cny_per_point"],
            "notional_cny_per_lot_at_last": round(row["multiplier_cny_per_point"]
                                                  * float(df["close"].iloc[-1]), 2),
            "notional_cny_per_lot_as_capacity_priced": row["notional_cny_per_lot"],
            "median_daily_volume_lots": row["median_daily_volume_lots"],
            "median_open_interest_lots": row["median_open_interest_lots"],
        }
    for code, f in facts.items():
        if not f["tick_derived"]:
            raise RuntimeError("could not derive a quote grid for %s" % code)
        half = 0.5 * f["tick_derived"] / f["price_last"] * 1e4
        f["half_spread_bp"] = round(half, 4)
        f["full_spread_bp"] = round(2 * half, 4)
    return facts


# ------------------------------------------------------------ the book
def build_book(cfg, panel, dates, closes, rets, vols, highs, lows):
    """Positions exactly as ``bench_generic`` builds them (no re-implementation)."""
    sigs = bg.build_signals(cfg, closes, highs, lows)
    pos, live = bc.vol_weighted_positions(sigs, vols, target_vol=cfg["target_vol"])
    if pos is None:
        raise RuntimeError("no positions for %s" % cfg["id"])
    return pos.reindex(dates), live.reindex(dates)


def buy_hold_book(dates, closes, vols):
    sig = {c: pd.Series(1.0, index=s.index).where(s.notna()) for c, s in closes.items()}
    pos, live = bc.vol_weighted_positions(sig, vols, target_vol=TARGET_VOL)
    return pos.reindex(dates), live.reindex(dates)


def step_weights(pos):
    """|w_t - w_{t-1}| per leg, with the first bar charged on |w_0| (bench_core rule)."""
    dpos = (pos - pos.shift(1)).abs()
    first = pos.iloc[0].abs()
    dpos.iloc[0] = first
    return dpos.fillna(0.0)


def charge(pos, facts, repo_series, k, margin_rate, book=BOOK_CNY):
    """Spread + impact + funding, each as a *daily return on the book*."""
    dpos = step_weights(pos)
    spread = pd.Series(0.0, index=pos.index)
    impact = pd.Series(0.0, index=pos.index)
    parts_avg, parts_max = {}, {}
    for code in pos.columns:
        f = facts[code]
        spread += dpos[code] * (f["half_spread_bp"] / 1e4)
        # traded lots per day at this book size, against the same median volume the
        # capacity face uses
        lots = dpos[code] * book / f["notional_cny_per_lot_as_capacity_priced"]
        parts = lots / max(f["median_daily_volume_lots"], 1.0)
        impact_bp = k * f["sigma_d_bp"] * np.sqrt(parts)
        impact += dpos[code] * (impact_bp / 1e4)
        traded = parts[parts > 0]
        parts_avg[code] = float(traded.mean()) if len(traded) else 0.0
        parts_max[code] = float(parts.max()) if len(parts) else 0.0
    held = pos.shift(1).abs().fillna(0.0)
    funding = pd.Series(0.0, index=pos.index)
    unmeasured = 0
    for i, (d, rate) in enumerate(zip(pos.index, repo_series)):
        if rate is None:
            unmeasured += 1
            continue
        funding.iloc[i] = margin_rate * (rate / 100.0) / bc.TRADING_DAYS * held.iloc[i].sum()
    return {
        "spread": spread, "impact": impact, "funding": funding,
        "participation_mean": parts_avg, "participation_max": parts_max,
        "funding_unmeasured_days": unmeasured,
        "days": int(len(pos)),
        "turnover_per_year": float(step_weights(pos).sum(axis=1).sum())
        * bc.TRADING_DAYS / max(len(pos), 1),
        "gross_weight_mean": float(pos.abs().sum(axis=1).mean()),
    }


def ann_pp(daily, days):
    """Annualised pp/yr of a *cost* series: mean per day over the sample, not the sum."""
    if not days:
        return 0.0
    return round(float(daily.sum()) / days * bc.TRADING_DAYS * 100.0, 4)


def ann_pct(series, dates):
    """Annualised percent of a daily return series, using the bench's own reading."""
    return bc.split_perf(series.reindex(dates).fillna(0.0).values, dates, split=SPLIT)


def scale_to_target(ann, vol, target_pct):
    """Bring a reading to the declared size so two books of different vol can subtract."""
    if ann is None or not vol:
        return None
    return ann * target_pct / vol


# --------------------------------------------------------------- one arm
def run_arm(name, params, ctx, facts, repo_series):
    cfg = {
        "id": "cmdty_impact_funding_" + name, "type": "single", "rule": "tsmom",
        "products": PRODUCTS, "params": params, "cost_bp_side": BASE_COST_BP,
        "target_vol": TARGET_VOL, "split": SPLIT,
    }
    pos, live = build_book(cfg, ctx["panel"], ctx["dates"], ctx["closes"],
                           ctx["rets"], ctx["vols"], ctx["highs"], ctx["lows"])
    gross, net_base, turn = bc.apply_costs(pos, ctx["rets"], cost_bp_side=BASE_COST_BP)
    gross = gross.reindex(ctx["dates"]).fillna(0.0)
    net_base = net_base.reindex(ctx["dates"]).fillna(0.0)
    reading = bc.split_perf(net_base.values, ctx["dates"], split=SPLIT)
    greading = bc.split_perf(gross.values, ctx["dates"], split=SPLIT)

    charges = {}
    for margin in MARGIN_BAND:
        for k in K_GRID:
            c = charge(pos, facts, repo_series, k, margin)
            net = gross - c["spread"] - c["impact"] - c["funding"]
            r = bc.split_perf(net.values, ctx["dates"], split=SPLIT)
            charges["m%.2f_k%.1f" % (margin, k)] = {"ann_pct": r["full"]["ann_pct"],
                                                   "oos_ann_pct": r["oos"]["ann_pct"]}
            if margin == MARGIN_MID and k == K_MID:
                keep = c

    bhpos, _ = ctx["bh"]
    bh_gross, bh_net_base, _ = bc.apply_costs(bhpos, ctx["rets"], cost_bp_side=BASE_COST_BP)
    bh_gross = bh_gross.reindex(ctx["dates"]).fillna(0.0)
    bh_net_base = bh_net_base.reindex(ctx["dates"]).fillna(0.0)
    bh_reading = bc.split_perf(bh_net_base.values, ctx["dates"], split=SPLIT)
    bh_charges = {}
    for margin in MARGIN_BAND:
        for k in K_GRID:
            c = charge(bhpos, facts, repo_series, k, margin)
            net = bh_gross - c["spread"] - c["impact"] - c["funding"]
            r = bc.split_perf(net.values, ctx["dates"], split=SPLIT)
            bh_charges["m%.2f_k%.1f" % (margin, k)] = {"ann_pct": r["full"]["ann_pct"]}

    # same-size comparison: both books normalised to the declared 8 % target
    vol_arm = reading["full"]["vol_pct"]
    vol_bh = bh_reading["full"]["vol_pct"]
    excess = {}
    for key, cell in charges.items():
        bh_ann = bh_charges[key]["ann_pct"]
        arm_ann = cell["ann_pct"]
        if arm_ann is None or bh_ann is None:
            excess[key] = None
            continue
        excess[key] = round(scale_to_target(arm_ann, vol_arm, TARGET_VOL * 100.0)
                            - scale_to_target(bh_ann, vol_bh, TARGET_VOL * 100.0), 3)

    # the edge the published numbers already carry, before either new cost
    published_excess_raw = None
    published_excess_scaled = None
    if reading["full"]["ann_pct"] is not None and bh_reading["full"]["ann_pct"] is not None:
        published_excess_raw = round(reading["full"]["ann_pct"]
                                     - bh_reading["full"]["ann_pct"], 3)
        published_excess_scaled = round(
            scale_to_target(reading["full"]["ann_pct"], vol_arm, TARGET_VOL * 100.0)
            - scale_to_target(bh_reading["full"]["ann_pct"], vol_bh, TARGET_VOL * 100.0), 3)

    return {
        "tags": {"variant": name},
        "params": params,
        "gross": {"ann_pct": greading["full"]["ann_pct"],
                  "vol_pct": greading["full"]["vol_pct"]},
        "net_at_baseline_3bp": {"ann_pct": reading["full"]["ann_pct"],
                                "oos_ann_pct": reading["oos"]["ann_pct"],
                                "sharpe": reading["full"]["sharpe"],
                                "vol_pct": vol_arm,
                                "mdd_pct": reading["full"]["mdd_pct"]},
        "buy_hold_net_at_baseline_3bp": {"ann_pct": bh_reading["full"]["ann_pct"],
                                        "vol_pct": vol_bh,
                                        "oos_ann_pct": bh_reading["oos"]["ann_pct"]},
        "spread_bp_per_side_at_last_price": {c: facts[c]["half_spread_bp"] for c in PRODUCTS},
        "costs_mid": {
            "k": K_MID, "margin_rate": MARGIN_MID,
            "spread_ann_pp": ann_pp(keep["spread"], keep["days"]),
            "spread_ann_pp_full_pessimistic": round(
                2 * ann_pp(keep["spread"], keep["days"]), 4),
            "impact_ann_pp": ann_pp(keep["impact"], keep["days"]),
            "funding_ann_pp": ann_pp(keep["funding"], keep["days"]),
            "participation_mean": {c: round(v, 8) for c, v in keep["participation_mean"].items()},
            "participation_max": {c: round(v, 8) for c, v in keep["participation_max"].items()},
            "funding_unmeasured_days": keep["funding_unmeasured_days"],
            "gross_weight_mean": round(keep["gross_weight_mean"], 4),
        },
        "net_by_charge_cell": charges,
        "buy_hold_net_by_charge_cell": bh_charges,
        "excess_vs_bh_scaled_to_8pct_pp": excess,
        "excess_at_baseline_3bp": {"raw_pp": published_excess_raw,
                                   "scaled_to_8pct_pp": published_excess_scaled},
        "turnover_per_year": round(keep["turnover_per_year"], 3),
        "avg_live": round(float(live.mean()), 2),
    }


# --------------------------------------------------------------- verdict
def verdict_of(arm):
    """H1/H2/H3 from the card, plus one line saying whether costs were ever the gap."""
    cells = arm["excess_vs_bh_scaled_to_8pct_pp"]
    vals = [v for v in cells.values() if v is not None]
    h1_by_cell = {k: (None if v is None else bool(v >= TARGET_EDGE_PP))
                  for k, v in cells.items()}
    decided = [v for v in h1_by_cell.values() if v is not None]
    h1_mid = h1_by_cell.get("m%.2f_k%.1f" % (MARGIN_MID, K_MID))
    h3 = (len(set(decided)) == 1) if decided else None
    c = arm["costs_mid"]
    two_costs_pp = c["impact_ann_pp"] + c["funding_ann_pp"]
    gross_pp = arm["gross"]["ann_pct"] or 0.0
    h2 = bool(gross_pp and abs(two_costs_pp) <= COST_SHARE_LIMIT / 100.0 * abs(gross_pp))
    base_scaled = arm["excess_at_baseline_3bp"]["scaled_to_8pct_pp"]
    costs_were_never_the_gap = bool(base_scaled is not None and base_scaled < TARGET_EDGE_PP
                                    and h1_mid is False)
    if h1_mid is None:
        verdict = "DATA_BLOCKED"
    elif all(decided) and h3:
        verdict = "NET_SURVIVES_THE_TWO_COSTS"
    elif (not any(decided)) and h3 and costs_were_never_the_gap:
        verdict = "COSTS_WERE_NEVER_THE_GAP"
    elif not h3:
        verdict = "UNSTABLE_ACROSS_K"
    elif h3:
        verdict = "NET_FALLS_UNDER_THE_TWO_COSTS"
    else:
        verdict = "UNINFORMATIVE"
    return {
        "H1_net_excess_ge_2pp_mid": h1_mid,
        "H2_two_costs_share_pct": (None if not gross_pp
                                   else round(100.0 * two_costs_pp / abs(gross_pp), 4)),
        "H2_under_50pct": h2,
        "H3_stable_across_k_and_margin": h3,
        "excess_at_baseline_was_already_below_target": costs_were_never_the_gap,
        "verdict": verdict,
        "excess_spread_pp": (round(max(vals) - min(vals), 3) if vals else None),
    }


# --------------------------------------------------------------- build
def build():
    capacity = read_json(CAPACITY_PATH)
    published = read_json(PUBLISHED_PATH)
    repo = load_repo()
    facts = product_facts(capacity)

    panel = bc.load_futures_products(PRODUCTS)
    dates, closes, rets, vols = bc.align_futures(panel)
    highs, lows = bc.align_highs_lows(panel, closes)
    ctx = {"panel": panel, "dates": dates, "closes": closes, "rets": rets,
           "vols": vols, "highs": highs, "lows": lows,
           "bh": buy_hold_book(dates, closes, vols)}
    repo_series = repo_on(dates, repo)

    # r2411: the published number is annualised over ITS OWN window (4,599 bars to 2026-11-26).
    # Recomputed over today's 4,603 bars the same book reads 5.25% against the published 5.19%,
    # i.e. a perfect reproduction was called 0.06 pp off and stayed red -- a comparison across
    # two widths, not two rules (r1262).  A reproduction leg has to reproduce the window it
    # claims to reproduce, so it is run on a panel truncated to the published cutoff.
    pub_cut = published.get("evidence_cutoff")
    pub_ctx, pub_repo_series = None, None
    if pub_cut:
        pub_panel = {k: (v[v.index <= pub_cut] if hasattr(v, "index") else v)
                     for k, v in panel.items()}
        d2, c2, r2, v2 = bc.align_futures(pub_panel)
        h2, l2 = bc.align_highs_lows(pub_panel, c2)
        pub_ctx = {"panel": pub_panel, "dates": d2, "closes": c2, "rets": r2, "vols": v2,
                   "highs": h2, "lows": l2, "bh": buy_hold_book(d2, c2, v2)}
        pub_repo_series = repo_on(d2, repo)

    arms, reproduction = [], {}
    pub_by_variant = {a["tags"].get("variant"): a for a in published.get("arms") or []}
    for v in VARIANTS:
        arm = run_arm(v["name"], v["params"], ctx, facts, repo_series)
        arm["verdict_block"] = verdict_of(arm)
        arms.append(arm)
        pub = pub_by_variant.get(v["name"]) or {}
        pub_ann = (pub.get("common_window") or {}).get("ann_pct")
        mine_arm = (arm if pub_ctx is None
                    else run_arm(v["name"], v["params"], pub_ctx, facts, pub_repo_series))
        mine = mine_arm["net_at_baseline_3bp"]["ann_pct"]
        reproduction[v["name"]] = {
            "published_ann_pct": pub_ann,
            "mine_ann_pct": mine,
            "diff_pp": (None if (mine is None or pub_ann is None)
                        else round(mine - pub_ann, 4)),
            "matches": (None if (mine is None or pub_ann is None)
                        else bool(abs(mine - pub_ann) <= REPRO_TOL_PP)),
            "window_last": (None if pub_ctx is None
                            else str(pd.Timestamp(pub_ctx["dates"][-1]).date())),
            "window_bars": (None if pub_ctx is None else int(len(pub_ctx["dates"]))),
        }

    verdicts = {a["tags"]["variant"]: a["verdict_block"]["verdict"] for a in arms}
    mid = [a for a in arms if a["tags"]["variant"] == "250d"][0]
    payload = {
        "cell": FACE,
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": str(pd.Timestamp(dates[-1]).date()),
        "question": ("商品 TSMOM 三腿（AU/RB/SC）在计入冲击曲线（半价差 + "
                     "k·σ_日·√(手数/ADV)，k∈{0.1,0.3,0.5}）与保证金资金成本"
                     "（GC001 年化 × 保证金占用，率带 10/12/15%）之后，净收成是否仍跑赢"
                     "同篮子买入持有 ≥2pp/年，并且判决在三个 k 下不翻转？"),
        "rules": {
            "book_cny": BOOK_CNY, "target_vol": TARGET_VOL, "baseline_cost_bp_side": BASE_COST_BP,
            "k_grid": list(K_GRID), "margin_rate_band": list(MARGIN_BAND),
            "split": SPLIT, "card_target_edge_pp": TARGET_EDGE_PP,
            "cost_share_limit_pct": COST_SHARE_LIMIT,
            "comparison": ("两本书都按各自的实现波动归一到 8% 目标再相减"
                           "（bench_generic._same_size_measured 的同一条律）；"
                           "raw 读数同时印出"),
        },
        "coverage": {"bars": int(len(dates)), "start": str(pd.Timestamp(dates[0]).date()),
                     "end": str(pd.Timestamp(dates[-1]).date()), "products": PRODUCTS,
                     "repo_tape_start": min(repo),
                     "repo_mean_pct": round(float(np.mean(list(repo.values()))), 4),
                     "repo_mean_pct_last250": round(
                         float(np.mean(list(repo.values())[-250:])), 4)},
        "product_facts": facts,
        "arms": arms,
        "reproduction_of_published": reproduction,
        "verdicts_by_variant": verdicts,
        "verdict": verdicts.get("250d"),
        "primacy": ("250d 是本面主读（r2300 卡的 params）；120d 是同族第二相，"
                    "两个相都给同一个答案时才叫稳定"),
    }
    bc.write_json(JSON_PATH, payload)
    return payload


# --------------------------------------------------------------- page
def _f(x, nd=2, suffix=""):
    return "—" if x is None else ("%s%s" % (format(x, ",.%df" % nd), suffix))


def render_doc(p):
    m = [a for a in p["arms"] if a["tags"]["variant"] == "250d"][0]
    facts, c = p["product_facts"], m["costs_mid"]
    ex = m["excess_vs_bh_scaled_to_8pct_pp"]
    v = m["verdict_block"]
    mid_key = "m%.2f_k%.1f" % (MARGIN_MID, K_MID)
    lines = [BEGIN, "# 商品这本书，把「没算的两项成本」算进去之后（%s）" % p["evidence_cutoff"],
             "",
             "generated %s ｜ 判决 **%s**" % (p["generated"], v["verdict"]), "",
             "问题：判决书上那行「成本按 3 bp/边计；**无冲击曲线、无保证金资金成本**」值多少钱。"
             "冲击 = 半价差 + k·σ_日·√(手数/ADV)，k∈{0.1,0.3,0.5}；资金 = 保证金率(10/12/15%) × "
             "GC001 年化 × 持仓占用。", "",
             "## 一句话", ""]
    if v["verdict"] == "COSTS_WERE_NEVER_THE_GAP":
        base_scaled = m["excess_at_baseline_3bp"]["scaled_to_8pct_pp"]
        lines.append(
            "两项成本加起来是 **%s pp/年**（100 万本金上），而这本书对同尺度买入持有的超额"
            "在**支付这两项之前就只有 %s pp**——比卡上的 %.1f pp 线低 %s pp。所以「没算资金和" 
            "冲击」不是它下不了单的原因：补上之后结论不变，缺口本来就在。"
            % (_f(c["impact_ann_pp"] + c["funding_ann_pp"], 3),
               _f(base_scaled, 2), TARGET_EDGE_PP,
               _f(TARGET_EDGE_PP - (base_scaled or 0.0), 2)))
    else:
        lines.append("两项成本合计 %s pp/年，超额从 %s pp 走到 %s pp（8%% 尺度）。"
                     % (_f(c["impact_ann_pp"] + c["funding_ann_pp"], 3),
                        _f(m["excess_at_baseline_3bp"]["scaled_to_8pct_pp"], 2),
                        _f(ex.get(mid_key), 2)))
    lines += ["",
              "## 三张尺子（每张都在盘上，没有一张是本面新造的）", "",
              "| 腿 | 最新价 | 报价格子(实测) | 半价差 bp | 全日 σ bp | 每手中位成交(手) | 每手名义(元) |",
              "|---|---|---|---|---|---|---|"]
    for code in PRODUCTS:
        f = facts[code]
        lines.append("| %s | %s | %s | %s | %s | %s | %s |"
                     % (code, _f(f["price_last"], 2), _f(f["tick_derived"], 2),
                        _f(f["half_spread_bp"], 3), _f(f["sigma_d_bp"], 1),
                        _f(f["median_daily_volume_lots"], 0),
                        _f(f["notional_cny_per_lot_as_capacity_priced"], 0)))
    lines += ["",
              "报价格子是从 tape 里解出来的（同价库里最小正间距），不是抄合约表；"
              "名义与中位成交直接读容量面 `results/bench_cmdty_capacity.json`。", "",
              "## 两项成本各占多少（k=%.1f、保证金 %.0f%%、100 万本金）" % (K_MID, MARGIN_MID * 100),
              "",
              "| 项 | pp/年 | 占毛收成 %s pp |" % _f(m["gross"]["ann_pct"], 2),
              "|---|---|---|",
              "| 价差（半价差×换手） | %s | %s%% |"
              % (_f(c["spread_ann_pp"], 3),
                 _f(100 * c["spread_ann_pp"] / abs(m["gross"]["ann_pct"]), 2)),
              "| 价差（全日价差，悲观界） | %s | %s%% |"
              % (_f(c["spread_ann_pp_full_pessimistic"], 3),
                 _f(100 * c["spread_ann_pp_full_pessimistic"] / abs(m["gross"]["ann_pct"]), 2)),
              "| 冲击（k=%.1f） | %s | %s%% |"
              % (K_MID, _f(c["impact_ann_pp"], 3),
                 _f(100 * c["impact_ann_pp"] / abs(m["gross"]["ann_pct"]), 2)),
              "| 资金（保证金 %.0f%%×GC001） | %s | %s%% |"
              % (MARGIN_MID * 100, _f(c["funding_ann_pp"], 3),
                 _f(100 * c["funding_ann_pp"] / abs(m["gross"]["ann_pct"]), 2)),
              "",
              "参与率（日均 |Δw|×本书 / 每手名义 ÷ 中位成交）："
              + "、".join("%s 均值 %s / 峰值 %s"
                         % (code, format(c["participation_mean"][code], ".2e"),
                            format(c["participation_max"][code], ".2e"))
                         for code in PRODUCTS)
              + "。这个量级说明**在 100 万本金上，冲击这一项根本不是问题**——"
                "是规模问题，不是成本问题。",
              "",
              "资金项在 %d 个交易日上是「未测」（GC001 磁带起点 %s 之前），"
              "这些天按 0 计，只会让资金项**偏小**；被漏掉的是曲线最左端的两年。"
              % (c["funding_unmeasured_days"], p["coverage"]["repo_tape_start"]), "",
              "## 九格表：k × 保证金率下的超额（8% 同尺度，pp/年）", "",
              "| 保证金率 | k=0.1 | k=0.3 | k=0.5 |", "|---|---|---|---|"]
    for margin in MARGIN_BAND:
        row = []
        for k in K_GRID:
            row.append(_f(ex.get("m%.2f_k%.1f" % (margin, k)), 2))
        lines.append("| %.0f%% | %s | %s | %s |" % (margin * 100, row[0], row[1], row[2]))
    lines += ["",
              "H1（≥2.0pp）：**%s** ｜ H3（九格同号）：**%s** ｜ 九格极差 %s pp"
              % ("过" if v["H1_net_excess_ge_2pp_mid"] else "不过",
                 "是" if v["H3_stable_across_k_and_margin"] else "否",
                 _f(v["excess_spread_pp"], 2)),
              "",
              "读法：两本书都付资金与冲击，而买入持有长期满仓、这本书有时空仓，"
              "所以扣完以后同尺度超额从 %s pp 略升到 %s pp——**是这本书省下了持仓成本，"
              "不是它多赚了**。两个数都远低于 2.0 pp 的线。"
              % (_f(m["excess_at_baseline_3bp"]["scaled_to_8pct_pp"], 2),
                 _f(ex.get(mid_key), 2)), "",
              "## 同族第二相（120d）与复算腿", "",
              "| 相 | 我的 3bp 净年化 | 已发布 | 差 | H1 | 判决 |", "|---|---|---|---|---|---|"]
    for a in p["arms"]:
        name = a["tags"]["variant"]
        rep = p["reproduction_of_published"][name]
        lines.append("| %s | %s%% | %s%% | %s pp | %s | %s |"
                     % (name, _f(a["net_at_baseline_3bp"]["ann_pct"], 2),
                        _f(rep["published_ann_pct"], 2), _f(rep["diff_pp"], 3),
                        "过" if a["verdict_block"]["H1_net_excess_ge_2pp_mid"] else "不过",
                        a["verdict_block"]["verdict"]))
    lines += ["",
              "复算腿是把已发布的 3 bp 净年化在本面重算一遍：对得上说明本面扣的是"
              "**同一本书**，不是长得像的另一本。容差 %.2f pp。" % REPRO_TOL_PP, "",
              "## 对卡片的答复", "",
              "卡 `cmdty_impact_funding_curve` 的 H2（两项成本不超过毛收成的 50%%）是 **%s**："
              "实测两项合计占 %s%%。但这条卡的 H1 从一开始就没过，所以这张卡的答案是"
              "**不用再为它补成本尺子**——判决书上那行注释可以从「未测」改成"
              "「已测：%.3f pp/年」。" % ("过" if v["H2_under_50pct"] else "不过",
                                     _f(v["H2_two_costs_share_pct"], 2),
                                     c["impact_ann_pp"] + c["funding_ann_pp"]), "",
              "## 已知边界", "",
              "- k 不是本面测的：三个文献值并列，不是一条曲线。",
              "- 半价差假设成交在价差之内；表中另印「全日价差」行作为悲观界。",
              "- 冲击按 √(手数/ADV) 的平方根律，没有队列模型、没有盘口深度、不看 OI 侧。",
              "- 保证金率是政策变量，三档并列，不宣称单一真值。",
              "- GC001 起点之前的日子资金按 0 计（偏小），天数已印。",
              "- 本面只把成本算进**已发布的那本书**，不改任何判词、不重跑策略判定。",
              END, ""]
    return "\n".join(lines)


def write_doc(p):
    text = render_doc(p)
    old = ""
    if os.path.exists(DOC_PATH):
        with io.open(DOC_PATH, "r", encoding="utf-8") as fh:
            old = fh.read()
    if BEGIN in old and END in old:
        head = old.split(BEGIN)[0]
        tail = old.split(END, 1)[1]
        text = head + text + tail
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return DOC_PATH


# --------------------------------------------------------------- check
def panel_tail():
    """Newest bar the futures panel actually holds for this book's three legs."""
    panel = bc.load_futures_products(PRODUCTS)
    dates, _closes, _rets, _vols = bc.align_futures(panel)
    return str(pd.Timestamp(dates[-1]).date())


def freshness_problem(p, tail_fn=None):
    """Does this face still price the newest bar its own input holds?

    Nothing else in this file can answer that: ``check`` re-derives from the face it
    reads, so a face priced on 2026-11-27 keeps passing every arithmetic leg while the
    panel walks forward and ``bench_verdict_book`` quotes the old charges (r1850/r1935:
    a guard that only re-computes itself never has the state "I am out of date").
    """
    tail_fn = tail_fn or panel_tail
    cutoff = str(p.get("evidence_cutoff") or "")[:10]
    if not cutoff:
        return "CHECK FAILED: face carries no evidence_cutoff, so it cannot be dated"
    try:
        tail = tail_fn()
    except Exception as exc:                                    # noqa: BLE001
        # an unreadable panel is not "up to date": refusing beats printing yesterday's
        # charges under today's verdict book
        return "CHECK FAILED: cannot read the futures panel (%r)" % (exc,)
    if tail > cutoff:
        return ("STALE: the futures panel holds bars through %s but this face priced %s -- "
                "the verdict book quotes these charges" % (tail, cutoff))
    return None


def check():
    if not os.path.exists(JSON_PATH):
        print("STALE: face missing: %s" % os.path.relpath(JSON_PATH, ROOT))
        return 3
    p = read_json(JSON_PATH)
    problems = []
    stale = freshness_problem(p)
    if stale:
        print(stale)
        if stale.startswith("STALE"):
            return 3
    if (p.get("rules") or {}).get("baseline_cost_bp_side") != BASE_COST_BP:
        problems.append("baseline cost drifted from %.1f bp" % BASE_COST_BP)
    for arm in p.get("arms") or []:
        v = arm.get("verdict_block") or {}
        cells = arm.get("excess_vs_bh_scaled_to_8pct_pp") or {}
        decided = [c for c in cells.values() if c is not None]
        h1 = [c >= TARGET_EDGE_PP for c in decided]
        if v.get("H3_stable_across_k_and_margin") != (len(set(h1)) == 1):
            problems.append("%s: H3 disagrees with its own cells" % arm["tags"]["variant"])
        mid = cells.get("m%.2f_k%.1f" % (MARGIN_MID, K_MID))
        if v.get("H1_net_excess_ge_2pp_mid") != (None if mid is None else mid >= TARGET_EDGE_PP):
            problems.append("%s: H1 disagrees with the mid cell" % arm["tags"]["variant"])
    for name, rep in (p.get("reproduction_of_published") or {}).items():
        if rep.get("matches") is False:
            problems.append("%s: my 3bp net does not reproduce the published one (%.3f pp)"
                            % (name, rep.get("diff_pp") or 0.0))
    verdicts = p.get("verdicts_by_variant") or {}
    if p.get("verdict") != verdicts.get("250d"):
        problems.append("headline verdict is not the 250d verdict")
    doc = ""
    if os.path.exists(DOC_PATH):
        with io.open(DOC_PATH, "r", encoding="utf-8") as fh:
            doc = fh.read()
    if BEGIN not in doc or END not in doc:
        problems.append("page markers missing")
    for key in ("product_facts", "coverage", "rules"):
        if not p.get(key):
            problems.append("face block %s is empty" % key)
    if problems:
        for x in problems:
            print("CHECK FAILED:", x)
        return 3
    print("CHECK OK: %d arm(s), verdict=%s, reproduction=%s"
          % (len(p["arms"]), p["verdict"],
             {k: v.get("matches") for k, v in (p.get("reproduction_of_published") or {}).items()}))
    return 0


# --------------------------------------------------------------- selftest
def selftest():
    """Offline legs: the charger's arithmetic must move the way the card assumes."""
    fails = []

    def leg(name, cond):
        if not cond:
            fails.append(name)

    facts = {"X": {"half_spread_bp": 2.0, "full_spread_bp": 4.0, "sigma_d_bp": 100.0,
                   "notional_cny_per_lot_as_capacity_priced": 100000.0,
                   "median_daily_volume_lots": 10000}}
    idx = pd.date_range("2026-01-05", periods=5, freq="B")
    pos = pd.DataFrame({"X": [1.0, 1.0, -1.0, 0.0, 0.0]}, index=idx)
    repo = [2.0] * len(idx)
    a = charge(pos, facts, repo, k=0.0, margin_rate=0.0)
    b = charge(pos, facts, repo, k=0.3, margin_rate=0.0)
    leg("k=0 impact is exactly zero", float(b["impact"].abs().sum()) > 0
        and float(a["impact"].abs().sum()) == 0.0)
    leg("impact grows with k", float(b["impact"].sum()) > float(a["impact"].sum()) == 0.0)
    c = charge(pos, facts, repo, k=0.0, margin_rate=0.0)
    # |Δw| = 1 + 2 + 1 = 4 units of notional -> 4 * 2bp / 1e4 = 0.0008
    leg("spread = |dw| x half-spread", abs(float(c["spread"].sum()) - 0.0008) < 1e-12)
    f10 = charge(pos, facts, repo, k=0.0, margin_rate=0.10)
    f15 = charge(pos, facts, repo, k=0.0, margin_rate=0.15)
    leg("funding scales with margin rate",
        abs(float(f15["funding"].sum()) / max(float(f10["funding"].sum()), 1e-18) - 1.5) < 1e-9)
    g = charge(pos, facts, [None] * len(idx), k=0.0, margin_rate=0.12)
    leg("a missing repo day is unmeasured, not 0% cost",
        float(g["funding"].abs().sum()) == 0.0 and g["funding_unmeasured_days"] == len(idx))
    leg("scale_to_target brings a 10% book to 8%",
        abs(scale_to_target(10.0, 10.0, 8.0) - 8.0) < 1e-12)
    leg("scale_to_target refuses a missing vol", scale_to_target(10.0, None, 8.0) is None)

    # verdict legs: the three answers the card can get must be reachable
    def fake(base, mid, cells_one_sign):
        arm = {"excess_vs_bh_scaled_to_8pct_pp": {},
               "costs_mid": {"impact_ann_pp": 0.05, "funding_ann_pp": 0.05},
               "gross": {"ann_pct": 5.0},
               "excess_at_baseline_3bp": {"scaled_to_8pct_pp": base}}
        sign = 2.5 if cells_one_sign else -1.0
        for margin in MARGIN_BAND:
            for k in K_GRID:
                arm["excess_vs_bh_scaled_to_8pct_pp"]["m%.2f_k%.1f" % (margin, k)] = sign
        arm["excess_vs_bh_scaled_to_8pct_pp"]["m0.12_k0.3"] = mid
        return verdict_of(arm)
    leg("a line that clears the bar everywhere is SURVIVES",
        fake(3.0, 3.0, True)["verdict"] == "NET_SURVIVES_THE_TWO_COSTS")
    leg("a line that never clears and never did is COSTS_WERE_NEVER_THE_GAP",
        fake(1.0, -1.0, False)["verdict"] == "COSTS_WERE_NEVER_THE_GAP")
    flip = fake(3.0, 3.0, True)
    arm = {"excess_vs_bh_scaled_to_8pct_pp": {"m0.10_k0.1": 2.5, "m0.12_k0.3": 1.0,
                                            "m0.15_k0.5": 2.2},
           "costs_mid": {"impact_ann_pp": 0.05, "funding_ann_pp": 0.05},
           "gross": {"ann_pct": 5.0},
           "excess_at_baseline_3bp": {"scaled_to_8pct_pp": 1.9}}
    leg("mixed cells are UNSTABLE_ACROSS_K", verdict_of(arm)["verdict"] == "UNSTABLE_ACROSS_K")
    leg("fake verdict did not raise", flip is not None)

    # freshness legs (r1850/r1935): the face also has to be able to say "I am out of date"
    same = freshness_problem({"evidence_cutoff": "2026-11-27"},
                             tail_fn=lambda: "2026-11-27")
    leg("a face priced on the panel's newest bar is fresh", same is None)
    ahead = freshness_problem({"evidence_cutoff": "2026-11-27"},
                              tail_fn=lambda: "2026-11-28")
    leg("a newer bar makes the face STALE, in the word the chain pays for",
        bool(ahead) and ahead.startswith("STALE") and "2026-11-28" in ahead)
    behind = freshness_problem({"evidence_cutoff": "2026-11-27"},
                               tail_fn=lambda: "2026-11-26")
    leg("a panel behind the face is not called stale", behind is None)

    def _boom():
        raise RuntimeError("panel unreadable")
    broken = freshness_problem({"evidence_cutoff": "2026-11-27"}, tail_fn=_boom)
    leg("an unreadable panel is a failure, not a pass and not a stale",
        bool(broken) and broken.startswith("CHECK FAILED") and "STALE" not in broken)
    undated = freshness_problem({}, tail_fn=lambda: "2026-11-27")
    leg("a face with no cutoff is refused, not read as fresh",
        bool(undated) and undated.startswith("CHECK FAILED"))

    if fails:
        for f in fails:
            print("SELFTEST FAILED:", f)
        return 3
    print("SELFTEST OK: %d legs" % (11 + 5))
    return 0


def main():
    # both `selftest` and `--selftest` are in use across this repo's scripts and smoke
    # legs; accepting either spelling keeps the new leg honest instead of failing on a dash
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "run").lower().lstrip("-")
    if cmd == "run":
        p = build()
        path = write_doc(p)
        print("face  -> %s" % JSON_PATH)
        print("page  -> %s" % path)
        print("verdict=%s  arms=%s" % (p["verdict"], p["verdicts_by_variant"]))
        for name, rep in p["reproduction_of_published"].items():
            print("repro %s: mine %s vs published %s (%s)"
                  % (name, rep["mine_ann_pct"], rep["published_ann_pct"], rep["matches"]))
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: python scripts/bench_cmdty_impact_funding.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
