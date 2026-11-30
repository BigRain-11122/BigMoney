#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Does the basis-timing GO survive the two cost items every face so far left out?

Every published number for basis timing (``results/bench_basis_timing_size.json``,
IC +10.25%/yr weighted vs IM +9.60%) is quoted gross of two things the page itself
lists as unanswered: ``没有建模保证金占用与资金成本`` (funding) and the impact curve
(``research/BENCH-IMPACT-CURVE.md``, which prices a *roll*, not the strategy's
turnover).  So the GO is a GO before the costs that a real order pays.

This face charges both and asks the work-bank card's three questions
(``research/WORK-BANK-PROPOSAL-bm-c-r2238.json`` item ``basis_timing_funding_impact``):

  H1  net weighted carry still >= 5.0 pp/yr (the card's own target_edge_pp)
  H2  net carry still > 0
  H3  funding + impact take <= 50% of the gross carry

Reuse, not re-implement (r1375): the weight / spread / roll series come from
``bench_basis_timing_size`` (its ``weights`` / ``basis_face`` imports), the per-edge
impact price from ``results/bench_impact_curve.json`` (k=0.3, 1M book), the repo tape
from ``data/repo_daily/GC001.csv``.  No second ruler is invented here, and the control
leg re-derives the *published* weighted carry to prove the series is the same one.

Funding is quoted pp of notional so it can be subtracted from a carry that is also
quoted pp of notional: posted margin = ``MARGIN_RATE * notional * weight`` stops
earning repo while the lot is on, which costs ``MARGIN_RATE * repo_rate`` per year of
notional whether the margin cash is yours (opportunity) or borrowed (interest).

Three things this face refuses to do:
  * call the exchange margin a capital ruler -- one sigma of a day's variation margin
    is printed next to it, because that is the number that would stop you out;
  * quietly repeal the capital ladder's first rung -- both rulers are printed, and the
    face says which one decides and why;
  * print a single k -- k=.1/.3/.5 are all printed, the card asks about scale-free
    costs and the literature does not agree on k.

usage: python scripts/idx_fut_basis_funding_gap.py [run|check|selftest]
"""
import io
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import bench_core as bc          # noqa: E402
import bench_basis_timing_size as bts  # noqa: E402
import bench_power as bp        # noqa: E402
import idx_fut_basis as base     # noqa: E402

FACE = "idx_fut_basis_funding_gap"
JSON_PATH = os.path.join(ROOT, "results", FACE + ".json")
DOC_PATH = os.path.join(ROOT, "research", "IDX-FUT-BASIS-FUNDING.md")
REPO_PATH = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")
IMPACT_PATH = os.path.join(ROOT, "results", "bench_impact_curve.json")
CAPITAL_PATH = os.path.join(ROOT, "results", "idx_fut_carry_open_capital.json")
SIZE_PATH = os.path.join(ROOT, "results", "bench_basis_timing_size.json")

MARGIN_RATE = 0.12             # the card's param (research/WORK-BANK-PROPOSAL-bm-c-r2238.json)
K_MID = 0.3
K_GRID = (0.1, 0.3, 0.5)
CARD_TARGET_PP = 5.0           # H1
CARD_SHARE_LIMIT = 50.0        # H3
REPRO_TOL_PP = 0.02            # my series vs the published weighted carry

BEGIN, END = "<!-- IDX-FUT-BASIS-FUNDING:BEGIN -->", "<!-- IDX-FUT-BASIS-FUNDING:END -->"


# ---------------------------------------------------------------- inputs
def load_repo(path=REPO_PATH):
    """GC001 daily tape as {iso date: annualised percent close}."""
    rows = base.read_csv_rows(path)
    out = {}
    for r in rows:
        try:
            v = float(r["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if v >= 0:
            out[str(r["date"])[:10]] = v
    if not out:
        raise RuntimeError("repo tape is empty: %s" % path)
    return out


def repo_on(dates, repo):
    """Repo rate for each date, carried forward; a date before the tape starts is None.

    A missing day is *unmeasured*, never 0% -- a 0 would silently under-price funding
    exactly on the days the squeezes happen (r98 family).
    """
    first = min(repo)
    out, last = [], None
    for d in dates:
        if d in repo:
            last = repo[d]
        out.append(last if (last is not None and d >= first) else None)
    return out


def series_for(code, repo):
    """The published strategy's own daily series plus the repo tape on the same days."""
    pair = base.PAIRS.get(code)
    if not pair:
        return {"state": "NO_PAIR"}
    fut = {}
    path = os.path.join(bc.DATA, "futures_daily", code + ".csv")
    if not os.path.exists(path):
        return {"state": "NO_FUTURES_PANEL"}
    for r in base.read_csv_rows(path):
        try:
            v = float(r["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if v > 0:
            fut[str(r["date"])[:10]] = v
    idx = base.load_index(pair[0])
    if not idx:
        return {"state": "NO_INDEX_PANEL"}
    dates, f, i = base.aligned(fut, idx)
    if len(dates) < 400:
        return {"state": "NOT_ENOUGH_BARS", "bars": len(dates)}
    basis, spread, roll = base.basis_face(f, i, dates)
    d1 = dates[1:]
    w_next = bts.weights(basis)[:-1]      # weight known at k drives day k+1 (same as the bench)
    return {"state": "ok", "dates": d1, "spread": spread, "roll": roll,
            "w_next": w_next, "repo": repo_on(d1, repo)}


# ---------------------------------------------------------------- charging
def carry_series(ser):
    """Gross carry and |dw| per day, exactly as the bench charges them."""
    w, spread, roll = ser["w_next"], ser["spread"], ser["roll"]
    gross, turn = [], []
    prev = 0.0
    for k in range(len(spread)):
        wk = w[k] if k < len(w) else 0.0
        gross.append(0.0 if roll[k] else wk * spread[k])
        turn.append(abs(wk - prev))
        prev = wk
    return gross, turn


def funding_series(ser, margin_rate=MARGIN_RATE):
    """Daily funding cost as a return on notional; None where the repo tape has no reading."""
    out = []
    for k, r in enumerate(ser["repo"]):
        wk = ser["w_next"][k] if k < len(ser["w_next"]) else 0.0
        if r is None:
            out.append(None)
        else:
            out.append(wk * margin_rate * r / 100.0 / 365.0)
    return out


def funding_series_full_notional(ser):
    """The other reading of the same words: finance the whole notional at repo.

    The card says ``margin_rate 0.12 + funding_rate_source GC001``, which reads as
    "interest on the posted margin".  A reader may instead mean "this book borrows its
    notional at repo".  Both are printed so neither side can claim the other's number;
    the strict one is what the headline is checked against.
    """
    return [None if r is None else
            (ser["w_next"][k] if k < len(ser["w_next"]) else 0.0) * r / 100.0 / 365.0
            for k, r in enumerate(ser["repo"])]


def impact_series(turn, total_bp):
    """Per-edge impact+spread charge already priced by the impact face, in return units."""
    return [t * total_bp / 1e4 for t in turn]


def net_series(gross, funding, impact):
    """gross - funding - impact, dropping the days funding could not be measured."""
    nf = [k for k in range(len(funding)) if funding[k] is None]
    return [gross[k] - (funding[k] or 0.0) - impact[k] for k in range(len(gross))], nf


def annualise(vals):
    return bts.annualise(vals)


def per_year_pp(vals):
    """A cost series summed over the sample, expressed pp per year (no compounding)."""
    if not vals:
        return None
    yrs = len(vals) / bc.TRADING_DAYS
    if yrs <= 0:
        return None
    return round(sum(vals) / yrs * 100.0, 4)


def repo_stats(repo_used):
    v = sorted(x for x in repo_used if x is not None)
    if not v:
        return {"n": 0}
    n = len(v)
    return {"n": n, "mean_pct": round(sum(v) / n, 4), "median_pct": round(v[n // 2], 4),
            "p90_pct": round(v[min(n - 1, int(n * 0.9))], 4), "max_pct": round(v[-1], 4),
            "days_unmeasured": sum(1 for x in repo_used if x is None)}


def price_product(code, ser, impact):
    """Charge funding + impact on the published strategy and judge the card's three tests."""
    gross, turn = carry_series(ser)
    funding = funding_series(ser)
    pub_cost = [abs(t) * bts.COST_BP_SIDE / 1e4 for t in turn]
    out = {"bars": len(gross), "first": ser["dates"][0], "last": ser["dates"][-1],
           "full_years": round(len(gross) / bc.TRADING_DAYS, 2),
           "avg_weight": round(sum(ser["w_next"]) / max(len(ser["w_next"]), 1), 4),
           "turnover_per_year": round(sum(turn) * bc.TRADING_DAYS / max(len(turn), 1), 2),
           "repo": repo_stats(ser["repo"])}
    out["gross_carry_ann_pct"] = annualise(gross)
    out["published_assumption_ann_pct"] = annualise(
        [gross[k] - pub_cost[k] for k in range(len(gross))])
    out["funding_pp"] = per_year_pp([x or 0.0 for x in funding])
    out["commission_pp"] = per_year_pp(pub_cost)

    rows = {}
    full_funding = funding_series_full_notional(ser)
    for k in K_GRID:
        tag = "k" + str(k).replace(".", "")
        total_bp = impact["edge_total_bp"].get(tag)
        if total_bp is None:
            continue
        imp = impact_series(turn, total_bp)
        net, unmeasured = net_series(gross, funding, imp)
        net_full, _ = net_series(gross, full_funding, imp)
        if abs(k - K_MID) < 1e-12:
            out["net_vol_ann_pct"] = round(statistics.stdev(net) * (bc.TRADING_DAYS ** 0.5) * 100.0, 3) \
                if len(net) > 2 else None
        rows[tag] = {"edge_total_bp": total_bp,
                     "impact_pp": per_year_pp(imp),
                     "net_ann_pct": annualise(net),
                     "net_ann_full_notional_funding_pct": annualise(net_full),
                     "days_funding_unmeasured": len(unmeasured)}
    out["readings"] = rows
    out["funding_full_notional_pp"] = per_year_pp([x or 0.0 for x in full_funding])
    yrs = out["full_years"]
    out["mde_pp"] = (round(bp.mde(out.get("net_vol_ann_pct"), yrs), 3)
                     if out.get("net_vol_ann_pct") else None)
    out["target_above_mde"] = bool(out["mde_pp"] is not None and CARD_TARGET_PP >= out["mde_pp"])
    mid = rows.get("k" + str(K_MID).replace(".", ""))
    if mid:
        share = None
        if out["gross_carry_ann_pct"]:
            tot = (mid["impact_pp"] or 0.0) + (out["funding_pp"] or 0.0)
            share = round(100.0 * tot / out["gross_carry_ann_pct"], 2)
        out["cost_share_of_gross_pct"] = share
        out["checks"] = {
            "H1_net_weighted_pp": bool(mid["net_ann_pct"] is not None
                                       and mid["net_ann_pct"] >= CARD_TARGET_PP),
            "H2_net_positive": bool(mid["net_ann_pct"] is not None and mid["net_ann_pct"] > 0),
            "H3_cost_share_le_limit": bool(share is not None and share <= CARD_SHARE_LIMIT),
        }
        out["verdict"] = ("GO_SURVIVES_FUNDING_AND_IMPACT"
                          if all(out["checks"].values()) else
                          ("SURVIVES_BELOW_TARGET" if out["checks"]["H2_net_positive"]
                           else "KILLED_BY_COSTS"))
    else:
        out["checks"] = {}
        out["verdict"] = "UNMEASURED_IMPACT_FACE"
    return out


def capital_block(code, impact, capital_face):
    """Both rulers, side by side, plus the number that actually stops you out."""
    notional = impact.get("notional_cny_per_contract")
    sigma_bp = impact.get("sigma_daily_bp") or impact.get("sigma_clean_daily_bp")
    acct = (capital_face.get("accounts") or {}).get(code) or {}
    capital = acct.get("capital_cny")
    rung = (acct.get("funding") or {}).get("first_rung_cny")
    blk = {"notional_cny_per_contract": notional, "capital_cny": capital,
           "ladder_first_rung_cny": rung, "margin_rate": MARGIN_RATE}
    if notional:
        margin = MARGIN_RATE * notional
        blk["margin_per_lot_cny"] = round(margin, 2)
        blk["ladder_over_margin"] = (round(rung / margin, 2) if rung and margin else None)
        if capital and margin:
            lots = capital / margin
            blk["lots_postable_by_margin_on_capital"] = round(lots, 2)
            if sigma_bp:
                one_sigma_cny = notional * sigma_bp / 1e4
                blk["one_sigma_day_cny_per_lot"] = round(one_sigma_cny, 2)
                blk["one_sigma_day_pct_of_capital_at_that_many_lots"] = round(
                    100.0 * one_sigma_cny * lots / capital, 2)
        if rung and capital:
            blk["ladder_gap_cny"] = round(rung - capital, 2)
            blk["ladder_gap_pct_of_capital"] = round(100.0 * (rung - capital) / capital, 4)
    return blk


def cost_block(p):
    """The cost rate in the shape a guard can read and in the units a reader needs.

    ``scripts/block_board.py::cost_stamp_problem`` accepts a ``cost`` block whose ``basis``
    names its unit.  This face charges three different things, and only one of them is a
    fixed per-side bp (the commission the published GO was already charged).  So the block
    names that unit honestly and prints the funding and impact lines beside it instead of
    dressing them up as bp -- the row was red for a year because the number existed one
    level down and no reader could find it (r1782 family).
    """
    per = {}
    for code, v in (p.get("products") or {}).items():
        if not v.get("readings"):
            continue
        mid = v["readings"].get("k" + str(K_MID).replace(".", "")) or {}
        com, fund, imp = v.get("commission_pp"), v.get("funding_pp"), mid.get("impact_pp")
        per[code] = {"commission_pp": com, "funding_pp": fund,
                     "impact_pp_at_k_mid": imp,
                     "total_pp": (round((com or 0.0) + (fund or 0.0) + (imp or 0.0), 4)
                                  if com is not None and imp is not None else None),
                     "share_of_gross_pct": v.get("cost_share_of_gross_pct")}
    return {"basis": "per_side_bp",
            "side_bp": float(bts.COST_BP_SIDE),
            "side_bp_source": "bench_basis_timing_size.COST_BP_SIDE -- the rate the published "
                              "GO was charged (cell card cost_bp_side = 1.5)",
            "per_product": per,
            "measured_here": {"funding": "margin_rate x GC001 x weight, pp of notional per year",
                              "impact": "bench_impact_curve per-edge bp x this strategy's own "
                                        "turnover, pp of notional per year"},
            "not_in_side_bp": "the three lines are different units that all reduce to pp of "
                              "notional per year, so total_pp may add them and side_bp may not"}


# ---------------------------------------------------------------- rendering
def pct(x, nd=2):
    return "—" if x is None else ("%+." + str(nd) + "f%%") % x


def render(p):
    # r2315: this page is the reader face of work-bank row `basis_timing_funding_impact`.
    # The row used to read "unrun" because that audit looks for a cutoff+verdict line,
    # and this page printed neither in one place -- the answer existed and could not be
    # found (r98).  The verdict below is the face's own top-level word, not a new one.
    card_line = ("cell `basis_timing_funding_impact` · type `futures` · rule "
                 "`basis_timing_net_costs` · cutoff %s · **%s**"
                 % (p.get("evidence_cutoff") or "—", p.get("verdict") or "—"))
    L = [BEGIN, "", "> 工作银行行：%s" % card_line, "", "## 一句话", "", p["headline"], "",
         "## 1. 逐品种：毛 carry → 扣资金 → 扣冲击", "",
         "| 品种 | 毛 carry/年 | 按 1.5bp/边（已发布口径） | 资金成本 | 冲击成本(k=%.1f) | **净 carry** | 成本吃掉的毛收成 | 判决 |"
         % K_MID,
         "|---|---|---|---|---|---|---|---|"]
    for code, v in p["products"].items():
        if "readings" not in v:
            L.append("| %s | 数据不足 | — | — | — | — | — | %s |" % (code, v.get("state", "—")))
            continue
        mid = v["readings"].get("k" + str(K_MID).replace(".", "")) or {}
        L.append("| %s | %s | %s | %s | %s | **%s** | %s | **%s** |"
                 % (code, pct(v["gross_carry_ann_pct"]), pct(v["published_assumption_ann_pct"]),
                    pct(-(v["funding_pp"] or 0.0), 3), pct(-(mid.get("impact_pp") or 0.0), 3),
                    pct(mid.get("net_ann_pct")), pct_plain(v.get("cost_share_of_gross_pct")),
                    v["verdict"]))
    L += ["", "读法：资金成本按 `保证金率 × GC001 年化 × 持仓权重` 计，口径是**占名义的 pp/年**，"
              "所以能和同样按名义计的 carry 直接相减；冲击成本用 `results/bench_impact_curve.json` "
              "已在 1M 书上定好价的每边 bp（半价差+冲击），乘以本策略自己的年换手。", ""]
    cost = p.get("cost") or {}
    bits = ["%s %s／%s／%s → %s" % (
                code, pct(-(v.get("commission_pp") or 0.0), 3),
                pct(-(v.get("funding_pp") or 0.0), 3),
                pct(-(v.get("impact_pp_at_k_mid") or 0.0), 3), pct(-(v.get("total_pp") or 0.0), 3))
            for code, v in (cost.get("per_product") or {}).items()]
    if bits:
        L += ["**成本率**（佣金／资金／冲击，pp·年⁻¹）：%s。佣金侧 %.1f bp/边，来源 `%s`。"
              % ("；".join(bits), cost.get("side_bp") or 0.0, cost.get("side_bp_source") or "—"), ""]
    L += ["## 2. 每边的钱到底花在哪（k 的三档全印）", "",
          "| 品种 | k | 每边总成本 bp | 冲击 pp/年 | 净 carry（保证金口径） | 净 carry（整额口径） | 资金未测日 |",
          "|---|---|---|---|---|---|---|"]
    for code, v in p["products"].items():
        if "readings" not in v:
            continue
        for tag in ("k01", "k03", "k05"):
            r = v["readings"].get(tag)
            if not r:
                continue
            L.append("| %s | %s | %.3f | %s | %s | %s | %d |"
                     % (code, tag, r["edge_total_bp"], pct(-(r["impact_pp"] or 0.0), 3),
                        pct(r["net_ann_pct"]), pct(r.get("net_ann_full_notional_funding_pct")),
                        r["days_funding_unmeasured"]))
    L += ["", "两种资金口径差在「借多少」：保证金口径只算被冻结的 %d%% 名义停止生息，整额口径按借满名义计息"
              "（更严的读法）。资金项读数：保证金口径 %s / 整额口径 %s（占名义 pp/年）——两者都印，不替读者选。"
          % (int(round(MARGIN_RATE * 100)), p["funding_pp_text"], p["funding_full_text"]), ""]
    L += ["", "## 3. 两把尺子：交易所保证金 vs 资本阶梯", "",
          "| 品种 | 一手名义 | 保证金(12%) | 阶梯首档 | 阶梯/保证金 | 一手 1σ 日变动 | 阶梯缺口 |",
          "|---|---|---|---|---|---|---|"]
    for code, v in p["capital"].items():
        L.append("| %s | %s | %s | %s | %s× | %s | %s |"
                 % (code, cny(v.get("notional_cny_per_contract")),
                    cny(v.get("margin_per_lot_cny")),
                    cny(v.get("ladder_first_rung_cny")),
                    ("%.2f" % v["ladder_over_margin"]) if v.get("ladder_over_margin") else "—",
                    cny(v.get("one_sigma_day_cny_per_lot")),
                    cny(v.get("ladder_gap_cny"))))
    L += ["", p["ruler_note"], "",
          "## 4. 判据（卡上写的三条，原样用）", "",
          "| 判据 | 线 | 读数 | 过否 |", "|---|---|---|---|"]
    for code, v in p["products"].items():
        if not v.get("checks"):
            continue
        mid = v["readings"].get("k" + str(K_MID).replace(".", "")) or {}
        L.append("| %s H1 净加权 carry | ≥ %.1f pp/年 | %s | %s |"
                 % (code, CARD_TARGET_PP, pct(mid.get("net_ann_pct")),
                    "过" if v["checks"]["H1_net_weighted_pp"] else "不过"))
        L.append("| %s H2 净值仍为正 | > 0 | %s | %s |"
                 % (code, pct(mid.get("net_ann_pct")),
                    "过" if v["checks"]["H2_net_positive"] else "不过"))
        L.append("| %s H3 成本占毛收成 | ≤ %.0f%% | %s | %s |"
                 % (code, CARD_SHARE_LIMIT, pct_plain(v.get("cost_share_of_gross_pct")),
                    "过" if v["checks"]["H3_cost_share_le_limit"] else "不过"))
    L += ["", p["power_note"], "",
          "## 5. 对账（这条序列就是已发布那一本）", "",
          "| 品种 | 本面复算（1.5bp/边） | 已发布面 | 差 | 样本年 | 平均权重 | 年换手 |",
          "|---|---|---|---|---|---|---|"]
    for code, v in p["products"].items():
        if "readings" not in v:
            continue
        pub = (p["published"].get(code) or {}).get("weighted") or {}
        L.append("| %s | %s | %s | %s | %.2f | %.3f | %.2f |"
                 % (code, pct(v["published_assumption_ann_pct"]), pct(pub.get("carry_ann_pct")),
                    pct((v["published_assumption_ann_pct"] or 0.0) - (pub.get("carry_ann_pct") or 0.0), 2)
                    if pub.get("carry_ann_pct") is not None else "—",
                    v["full_years"], v["avg_weight"], v["turnover_per_year"]))
    L += ["", "## 6. 没有回答的问题", ""] + ["- " + s for s in p["limits"]] + ["", END, ""]
    return "\n".join(L)


def pct_plain(x, nd=1):
    return "—" if x is None else ("%." + str(nd) + "f%%") % x


def cny(x):
    return "—" if x is None else "{:,.0f}".format(x)


def doc_prologue():
    return ("# 基差择时的 GO，扣掉资金和冲击之后还在不在\n\n"
            f"面：`results/{FACE}.json` · 脚本：`scripts/{FACE}.py` · "
            "页面数字由数据渲染，`--check` 逐字比对\n\n"
            "> 已发布的两张面各说了一半：`bench_basis_timing_size` 给出 IC +10.25%/年、IM +9.60%/年"
            "的**毛** carry（页面自己在「没有回答的问题」里写着「没有建模保证金占用与资金成本」）；"
            "`bench_impact_curve` 把每边的冲击成本定价了，但它定的是**换月**，不是策略自己的年换手。"
            "本条把两项都计进去，回答工作银行第 21 张卡"
            "（`research/WORK-BANK-PROPOSAL-bm-c-r2238.json`）问的那句话："
            "**扣掉这两项之后，这张 GO 票还能不能直接下单。**\n\n"
            "## 0. 为什么这不是「加了个成本就变差」的又一次悲观复读\n\n"
            "两项成本都取自盘上已发布的面，不新造尺子：资金成本用 `data/repo_daily/GC001.csv` "
            "真实报价与卡上冻结的 12% 保证金率；冲击成本用冲击面已经在 1M 书上定好的每边 bp。"
            "同时，控制腿必须把已发布的加权 carry 复算到 "
            f"{REPRO_TOL_PP}pp 以内（见第 5 节）——如果这条序列不是已发布那一本，下面所有数字都不作数。\n")


# ---------------------------------------------------------------- run / check
def power_note(p):
    """A 5 pp target is only meaningful if the sample can resolve 5 pp (gate-rigor)."""
    bits = []
    for code, v in p["products"].items():
        if not v.get("mde_pp"):
            continue
        bits.append("%s 净序列年化波动 %.2fpp / 样本 %.2f 年 → MDE %.2fpp（%s）"
                    % (code, v["net_vol_ann_pct"], v["full_years"], v["mde_pp"],
                       "卡上 5.0pp 在分辨率之上" if v.get("target_above_mde")
                       else "卡上 5.0pp 低于本段分辨率"))
    if not bits:
        return "功效：净序列不足，未测。"
    return ("功效（同一个 `bench_power.mde`，不另造尺子）：" + "；".join(bits)
            + "。这条不是可选项——一张目标边际低于自己 MDE 的卡是永远开不了火的卡。")


def pooled_verdict(products):
    usable = {k: v for k, v in products.items() if v.get("checks")}
    if not usable:
        return "DATA_BLOCKED"
    if all(v["verdict"] == "GO_SURVIVES_FUNDING_AND_IMPACT" for v in usable.values()):
        return "GO_SURVIVES_THE_TWO_COSTS"
    if all(v["checks"]["H2_net_positive"] for v in usable.values()):
        return "SURVIVES_BUT_BELOW_TARGET"
    return "KILLED_BY_COSTS"


def build(write=True):
    repo = load_repo()
    with io.open(IMPACT_PATH, encoding="utf-8") as fh:
        impact_face = json.load(fh)
    with io.open(CAPITAL_PATH, encoding="utf-8") as fh:
        capital_face = json.load(fh)
    with io.open(SIZE_PATH, encoding="utf-8") as fh:
        published = json.load(fh)

    payload = {"face": FACE,
               "why": "the published basis-timing GO is gross of funding and of the strategy's own turnover",
               "card": "research/WORK-BANK-PROPOSAL-bm-c-r2238.json#basis_timing_funding_impact",
               "inputs": {"repo": "data/repo_daily/GC001.csv",
                          "impact": "results/bench_impact_curve.json",
                          "capital": "results/idx_fut_carry_open_capital.json",
                          "published": "results/bench_basis_timing_size.json",
                          "futures": "data/futures_daily/<code>.csv"},
               "config": {"margin_rate": MARGIN_RATE, "k_mid": K_MID, "k_grid": list(K_GRID),
                          "card_target_pp": CARD_TARGET_PP, "card_share_limit_pct": CARD_SHARE_LIMIT},
               "products": {}, "capital": {}}
    prods = impact_face.get("products") or {}
    for code in ("IC", "IM"):
        ser = series_for(code, repo)
        if ser.get("state") != "ok":
            payload["products"][code] = {"state": ser.get("state", "UNKNOWN"),
                                         "bars": ser.get("bars")}
            continue
        ip = prods.get(code) or {}
        # price at the size this strategy actually trades: the impact face's own 1,000,000
        # CNY row (0.79/0.84 lots per leg).  one_lot is a *bigger* per-edge charge, so it is
        # only a fallback: using it by default would over-charge the book silently.
        book = {}
        for row in (ip.get("by_size") or []):
            if abs(float(row.get("book_cny") or 0) - 1000000.0) < 1.0:
                book = row
                break
        edge = {"edge_total_bp": {},
                "size_source": "by_size@1M" if book else "half_spread+one_lot"}
        for k in K_GRID:
            tag = "k" + str(k).replace(".", "")
            if book.get("total_bp_" + tag) is not None:
                edge["edge_total_bp"][tag] = round(book["total_bp_" + tag], 4)
            else:
                edge["edge_total_bp"][tag] = round(
                    (ip.get("half_spread_bp") or 0.0)
                    + (ip.get("one_lot", {}).get("impact_bp_" + tag) or 0.0), 4)
        payload["products"][code] = price_product(code, ser, edge)
        payload["capital"][code] = capital_block(code, ip, capital_face)

    usable = {k: v for k, v in payload["products"].items() if v.get("checks")}
    payload["verdict"] = pooled_verdict(payload["products"])
    payload["published"] = {k: {"weighted": (v or {}).get("weighted")}
                            for k, v in (published.get("products") or {}).items()}
    payload["reconciliation_pp"] = {}
    for code, v in payload["products"].items():
        pub = (payload["published"].get(code) or {}).get("weighted") or {}
        if v.get("published_assumption_ann_pct") is not None and pub.get("carry_ann_pct") is not None:
            payload["reconciliation_pp"][code] = round(
                v["published_assumption_ann_pct"] - pub["carry_ann_pct"], 4)
    payload["evidence_cutoff"] = max((v.get("last") for v in payload["products"].values()
                                      if v.get("last")), default="n/a")
    payload["ruler_note"] = ruler_note(payload)
    payload["power_note"] = power_note(payload)
    payload["limits"] = [
        "保证金率 12% 是卡上冻结的值，不是交易所当期公告值——它只影响资金项的尺度，不影响「谁在起决定作用」。",
        "资金成本只算保证金那一块停止生息：一手全额现金抵押的打法（资本阶梯的口径）不会有更大的资金项，"
        "反过来若按保证金口径上杠杆，变动保证金才是真正的约束，本面用 1σ 日变动把它印出来。",
        "冲击面在 1M 书上定价（每腿 0.79/0.84 手），更大规模的成本不会线性放大（平方根律），本面不复述它的规模表。",
        "GC001 是隔夜，本面按年化/365 摊到每个交易日；节假日的实际占用久期会让资金项略高。",
        "carry 是期货减指数，beta 与分红都不计入——这条与已发布面同口径，没有改进。",
        "IF/IH 没有跑：它们的贴水更薄，规则是否适用是另一格（已发布面同样列着）。",
    ]
    payload["headline"] = headline(payload)
    payload["cost"] = cost_block(payload)
    ic = payload["products"].get("IC") or {}
    payload["funding_pp_text"] = pct(-(ic.get("funding_pp") or 0.0), 3)
    payload["funding_full_text"] = pct(-(ic.get("funding_full_notional_pp") or 0.0), 3)
    if write:
        os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
        with io.open(JSON_PATH, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.makedirs(os.path.dirname(DOC_PATH), exist_ok=True)
        with io.open(DOC_PATH, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(doc_prologue() + "\n" + render(payload))
    return payload


def headline(p):
    bits = []
    for code, v in p["products"].items():
        if not v.get("readings"):
            continue
        mid = v["readings"].get("k" + str(K_MID).replace(".", "")) or {}
        bits.append("%s 毛 %s → 净 %s（资金 %s / 冲击 %s）"
                    % (code, pct(v["gross_carry_ann_pct"]), pct(mid.get("net_ann_pct")),
                       pct(-(v["funding_pp"] or 0.0), 3), pct(-(mid.get("impact_pp") or 0.0), 3)))
    if not bits:
        return "**数据不足**：没有一条腿能测。"
    mid_v = next((v for v in p["products"].values() if v.get("readings")), None)
    share = mid_v.get("cost_share_of_gross_pct") if mid_v else None
    tail = ("两项成本合计只吃掉毛收成的 %s——**卡住的不是成本，是资本**："
            "100 万离 IC 首档 %s 元还差 %s 元。"
            % (pct(share, 1), cny((p["capital"].get("IC") or {}).get("ladder_first_rung_cny")),
               cny((p["capital"].get("IC") or {}).get("ladder_gap_cny")))
            if share is not None and share <= CARD_SHARE_LIMIT else
            "成本吃掉的比例已过卡上的半数线，说明这条 GO 的厚度不足以再叠成本。")
    return ("扣掉保证金资金成本（GC001，12% 保证金率）与本策略自己的年换手冲击之后："
            + "；".join(bits) + "。" + tail)


def ruler_note(p):
    ic = p["capital"].get("IC") or {}
    lots = ic.get("lots_postable_by_margin_on_capital")
    sig = ic.get("one_sigma_day_pct_of_capital_at_that_many_lots")
    rung = ic.get("ladder_first_rung_cny")
    margin = ic.get("margin_per_lot_cny")
    if not lots or not margin or not rung:
        return "两把尺子缺数，本面不判谁起决定作用。"
    return ("两把尺子答的不是同一个问题，本面都印出来、不互相顶掉："
            "**交易所保证金**（一手 %s 元）只回答「你的钱够不够被冻结」——按它算，100 万可以挂 %s 手 IC；"
            "**资本阶梯**（首档 %s 元）回答「一天之内不会被变动保证金打出去」，是风险缓冲口径。"
            "一眼可见的岔口在这里：真按 %s 手上满，一个 1σ 的交易日就是资本的 %s%%——"
            "所以**起决定作用的是阶梯（风险缓冲），不是保证金**；保证金口径不是资本尺子，"
            "本面不据此翻案已发布的「差 %s 元到首档」。"
            % (cny(margin), lots, cny(rung), lots, sig, cny(ic.get("ladder_gap_cny"))))


def run():
    payload = build(write=True)
    print("wrote", JSON_PATH, "and", DOC_PATH, flush=True)
    print("verdict", payload["verdict"], "| recon", payload["reconciliation_pp"], flush=True)
    for code, v in payload["products"].items():
        if not v.get("readings"):
            print(" ", code, v.get("state"))
            continue
        mid = v["readings"].get("k" + str(K_MID).replace(".", "")) or {}
        print("  %s gross %s funding %s impact %s net %s share %s %s"
              % (code, v["gross_carry_ann_pct"], v["funding_pp"], mid.get("impact_pp"),
                 mid.get("net_ann_pct"), v.get("cost_share_of_gross_pct"), v["verdict"]),
              flush=True)
    return 0


def check():
    if not os.path.exists(JSON_PATH):
        print("STALE face missing:", JSON_PATH)
        return 3
    if not os.path.exists(DOC_PATH):
        print("STALE doc missing:", DOC_PATH)
        return 3
    with io.open(JSON_PATH, encoding="utf-8") as fh:
        p = json.load(fh)
    cur = io.open(DOC_PATH, encoding="utf-8").read()
    want = doc_prologue() + "\n" + render(p)
    if cur.strip() != want.strip():
        i = next((k for k in range(min(len(cur), len(want))) if cur[k] != want[k]),
                 min(len(cur), len(want)))
        print("CHECK FAILED: page text differs from data at char", i)
        print("have:", cur[max(0, i - 80):i + 80].replace("\n", "\\n"))
        print("want:", want[max(0, i - 80):i + 80].replace("\n", "\\n"))
        return 4
    # the cost rate must sit where the block board reads it, and its total must be exactly
    # the sum of the lines it claims: a named unit with a number the parts do not add up to
    # is worse than the red it replaces (r2157 family -- the verdict and the arithmetic)
    cb = p.get("cost") or {}
    if not isinstance(cb.get("side_bp"), (int, float)) or isinstance(cb.get("side_bp"), bool):
        print("CHECK FAILED: cost block has no numeric side_bp")
        return 4
    for code, v in (cb.get("per_product") or {}).items():
        parts = [v.get("commission_pp"), v.get("funding_pp"), v.get("impact_pp_at_k_mid")]
        if v.get("total_pp") is None or any(x is None for x in parts):
            print("CHECK FAILED: %s cost lines incomplete (%r)" % (code, parts))
            return 4
        if abs(v["total_pp"] - sum(parts)) > 1e-4:
            print("CHECK FAILED: %s cost total %.4f != sum of parts %.4f"
                  % (code, v["total_pp"], sum(parts)))
            return 4
    # the series must still be the published one: re-derive and compare, and a cost can
    # only ever subtract from the gross -- both directions are asserted here, not in prose
    live = build(write=False)
    for code, v in live["products"].items():
        if not v.get("readings"):
            continue
        rec = live["reconciliation_pp"].get(code)
        if rec is None or abs(rec) > REPRO_TOL_PP:
            print("CHECK FAILED: %s does not reconcile to the published face (%.4f pp)"
                  % (code, rec if rec is not None else float("nan")))
            return 4
        mid = v["readings"].get("k" + str(K_MID).replace(".", "")) or {}
        if mid.get("net_ann_pct") is None or mid["net_ann_pct"] > v["gross_carry_ann_pct"] + 1e-9:
            print("CHECK FAILED: %s net carry exceeds gross -- a cost added value" % code)
            return 4
        if p["products"][code].get("readings", {}).get("k03", {}).get("net_ann_pct") != mid["net_ann_pct"]:
            print("STALE face: %s k=0.3 net moved (disk %s, live %s)"
                  % (code, p["products"][code].get("readings", {}).get("k03", {}).get("net_ann_pct"),
                     mid["net_ann_pct"]))
            return 3
    print("OK %s %s | cutoff %s | recon %s"
          % (p["face"], p["verdict"], p["evidence_cutoff"], p["reconciliation_pp"]))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok, fails = 0, []

    def leg(cond, msg):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(msg)

    # 1 a flat carry tape annualises to exactly zero (the ruler is not biased)
    leg(annualise([0.0] * 244) == 0.0, "zero tape did not annualise to zero")

    # 2 funding arithmetic: w=1, 12% margin, 3.65%/yr repo, one year of days
    ser = {"w_next": [1.0] * 365, "repo": [3.65] * 365}
    f = funding_series(ser)
    leg(abs(sum(f) - 0.12 * 0.0365) < 1e-12,
        "funding of a fully invested lot is not margin_rate * repo_rate")

    # 3 funding is linear in the margin rate and zero when flat -- the device cannot
    #    invent a cost on a day the book is not in the market
    ser_flat = {"w_next": [0.0] * 30, "repo": [20.0] * 30}
    leg(abs(sum(funding_series(ser_flat))) < 1e-15, "flat book was charged funding")
    ser_dbl = {"w_next": [1.0] * 30, "repo": [2.0] * 30}
    a = sum(funding_series(ser_dbl, margin_rate=0.12))
    b = sum(funding_series(ser_dbl, margin_rate=0.24))
    leg(abs(b - 2 * a) < 1e-15, "funding is not linear in the margin rate")

    # 4 an unmeasured repo day stays unmeasured (never a silent 0%)
    ser_gap = {"w_next": [1.0] * 3, "repo": [2.0, None, 2.0]}
    leg(funding_series(ser_gap)[1] is None, "a missing repo day was priced as 0%")
    leg(repo_on(["2011-01-01", "2011-05-16"], {"2011-05-13": 2.0})[0] is None,
        "a date before the tape started got a rate")

    # 5 the carry/cost series direction: adding a cost can only lower the net
    gross = [0.001] * 244
    imp = impact_series([1.0] * 244, 3.0)
    fund = [0.0] * 244
    net, _ = net_series(gross, fund, imp)
    leg(annualise(net) < annualise(gross), "a cost lowered nothing")

    # 6 H3 must be able to fail: a cost that eats 60% of the gross is refused, 40% passes
    e = {"edge_total_bp": {"k01": 0.3, "k03": 0.3, "k05": 0.3}}
    ser_ok = {"dates": ["d"] * 244, "spread": [0.0005] * 244, "roll": [False] * 244,
              "w_next": [1.0] * 244, "repo": [0.0] * 244}
    v_ok = price_product("X", ser_ok, {"edge_total_bp": {"k01": 0.0, "k03": 0.0, "k05": 0.0}})
    leg(v_ok["checks"]["H3_cost_share_le_limit"], "zero cost was charged a share")
    ser_bad = dict({k: v for k, v in ser_ok.items() if k != "spread"},
                    spread=[0.0002] * 244, repo=[40.0] * 244)   # 12% margin at 40% repo ~ 3.3 pp on a 4.9 pp gross
    v_bad = price_product("X", ser_bad, {"edge_total_bp": {"k01": 0.0, "k03": 0.0, "k05": 0.0}})
    leg(v_bad["funding_pp"] > v_ok["funding_pp"], "a 30% repo tape did not cost more than 0%")
    leg(v_bad["checks"]["H3_cost_share_le_limit"] is False,
        "a funding charge near two thirds of the gross did not cross the 50% share line")

    # 7 H1 is judged at the card's own 5.0 pp line, both sides of it
    fine = price_product("X", {"dates": ["d"] * 244, "spread": [5.2 / 100.0 / 244.0] * 244,
                               "roll": [False] * 244, "w_next": [1.0] * 244,
                               "repo": [0.0] * 244},
                         {"edge_total_bp": {"k01": 0.0, "k03": 0.0, "k05": 0.0}})
    thin = price_product("X", {"dates": ["d"] * 244, "spread": [4.0 / 100.0 / 244.0] * 244,
                               "roll": [False] * 244, "w_next": [1.0] * 244,
                               "repo": [0.0] * 244},
                         {"edge_total_bp": {"k01": 0.0, "k03": 0.0, "k05": 0.0}})
    leg(fine["readings"]["k03"]["net_ann_pct"] >= CARD_TARGET_PP
        and fine["checks"]["H1_net_weighted_pp"], "a 5.2 pp carry failed the 5.0 pp line")
    leg(not thin["checks"]["H1_net_weighted_pp"], "a 4.0 pp carry passed the 5.0 pp line")

    # 8 a family with no measurable leg is DATA_BLOCKED, never "survives"; and the
    #    pooled verdict must be able to say KILLED, not only good news
    leg(pooled_verdict({"IC": {"state": "NO_INDEX_PANEL"}}) == "DATA_BLOCKED",
        "an unmeasured family was not reported as data blocked")
    leg(pooled_verdict({"IC": {"checks": {"H2_net_positive": False},
                               "verdict": "KILLED_BY_COSTS"}}) == "KILLED_BY_COSTS",
        "a killed leg still pooled to a survive")

    # 9 the two funding readings must differ by exactly the margin rate (12%), and the
    #    full-notional one must be the stricter -- a reader cannot be handed the cheaper
    #    of two readings by accident
    ser_two = {"w_next": [1.0] * 30, "repo": [2.0] * 30}
    leg(abs(sum(funding_series_full_notional(ser_two))
            - sum(funding_series(ser_two)) / MARGIN_RATE) < 1e-15,
        "full-notional funding is not exactly repo / margin_rate of the posted-margin one")

    # 10 the cost block must name its unit, carry the published per-side rate (not a
    #    number invented for the guard), and add up to its own three lines
    vx = price_product("X", ser_ok, {"edge_total_bp": {"k01": 0.0, "k03": 0.0, "k05": 0.0}})
    cb = cost_block({"products": {"X": vx}})
    leg(cb["basis"] == "per_side_bp" and abs(cb["side_bp"] - bts.COST_BP_SIDE) < 1e-12,
        "cost block does not carry the published per-side rate")
    px = cb["per_product"]["X"]
    leg(px["total_pp"] is not None
        and abs(px["total_pp"] - (px["commission_pp"] + px["funding_pp"]
                                  + px["impact_pp_at_k_mid"])) < 1e-4,
        "cost total is not the sum of its own three lines")
    leg(px["commission_pp"] is not None and px["commission_pp"] > 0,
        "commission was never charged on a book that turns over")
    leg(px["share_of_gross_pct"] == vx.get("cost_share_of_gross_pct"),
        "the block's share line drifted from the face's own reading")

    total = ok + len(fails)
    print("selftest %d/%d" % (ok, total))
    for f in fails:
        print(" FAIL:", f)
    return 0 if not fails else 4


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(run())
    if cmd == "check":
        sys.exit(check())
    if cmd == "selftest":
        sys.exit(selftest())
    print("usage: run|check|selftest")
    sys.exit(2)
