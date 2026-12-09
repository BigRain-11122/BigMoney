# -*- coding: utf-8 -*-
"""cb_dual_low_credit_proxy_floor -- 双低书最便宜的那一档，信用是不是也最差？

双低（``close + conv_premium``）按定义在挑「越便宜越好」，而可转债最便宜的一档
常常不是「期权还没被发现」，是市场已经在给还本打折。r2649 的信用照相面（
``cb_dual_low_credit_face``）用评级快照量过今天的书——干净；但它同时量出历史书上
低等级常在（12 次里 11 次至少一只），且评级快照是 2026-11-14 的**当前值**，拿它
回测历史就是前视。那面自己把边界画在那里：评级能读今天，读不了过去。

本面不借未来：它用**同一根 bar 上的纯债溢价**（``pure_bond_premium`` = 市价/纯债价值
−1，单位百分点）当信用的市场价格代理。跌破自己的纯债价值越多，市场越是相信它还不了本；
这个数每个交易日都在面板里，天然无前视。问题是它值不值得进规则——

    「在双低池里再加一道纯债溢价下限，书的收益/风险是变好还是只少了一堆名字？」

答案只量不裁：本面不改信号、不写台账、不动 SEED、不接任何门。臂与判词都印出来，
让下一轮的预注册决定要不要把下限写进策略。

对照臂（house law：每批回测同跑随机信号基线并记 N）：
  * ``bench_all_pool``  —— 全池等权（引擎自带，参 ``results/cb_dual_low.json``）
  * ``random_seed_{1,2,3}`` —— 同池同网格随机挑 20 只（可复现），答「收益有多少是排序给的」
成本对照：基线 10bp 之外，另跑基线/主力下限臂 30bp（成本×3），确认排序不是成本假象。

用法：
    python scripts/cb_dual_low_credit_proxy_floor.py run
    python scripts/cb_dual_low_credit_proxy_floor.py selftest
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import cb_dual_low as cb                       # noqa: E402  (面板 + 池 + 回测引擎)

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_credit_proxy_floor.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-CREDIT-PROXY-FLOOR.md")
PARENT_JSON = cb.RESULT_JSON

BASE_KW = {"n_hold": 20, "rebal": 20, "cost_bp": 10.0}

# 绝对下限（百分点）+ 相对尺（每次调仓砍掉池里最便宜的那一档）
ARMS = [
    ("baseline", {}),
    ("floor_pbp_0", {"pbp_floor": 0.0}),
    ("floor_pbp_5", {"pbp_floor": 5.0}),
    ("floor_pbp_10", {"pbp_floor": 10.0}),
    ("floor_pbp_15", {"pbp_floor": 15.0}),
    ("floor_pbp_20", {"pbp_floor": 20.0}),
    ("drop_bottom_decile", {"pbp_floor_quantile": 0.10}),
    ("drop_bottom_quintile", {"pbp_floor_quantile": 0.20}),
    ("random_seed_1", {"random_seed": 1}),
    ("random_seed_2", {"random_seed": 2}),
    ("random_seed_3", {"random_seed": 3}),
]
COST_CHECKS = [("baseline_x3", {}), ("floor_pbp_10_x3", {"pbp_floor": 10.0})]


def _arm_line(name: str, m: dict) -> dict:
    return {
        "arm": name,
        "cagr_pct": round(float(m["cagr"]) * 100.0, 4),
        "sharpe": round(float(m["sharpe"]), 4),
        "maxdd_pct": round(float(m["maxdd"]) * 100.0, 4),
        "vol_pct": round(float(m["vol"]) * 100.0, 4),
        "rebalances": int(m.get("rebalances") or 0),
        "avg_holds": round(float(m.get("avg_holds") or 0.0), 2),
        "annual_turnover": (None if m.get("annual_turnover") is None
                            else round(float(m["annual_turnover"]), 3)),
        "cost_bp": float(m.get("cost_bp") or 0.0),
        "pbp_floor": m.get("pbp_floor"),
        "pbp_floor_quantile": m.get("pbp_floor_quantile"),
        "random_seed": m.get("random_seed"),
        "yearly_pct": {str(y): round(float(v) * 100.0, 3)
                       for y, v in (m.get("yearly") or {}).items()},
    }


def _delta(arm: dict, base: dict) -> dict:
    """(臂 − 基线) 的三个主读数 + 逐年胜负。方向=正号更好，回撤取绝对值的差。"""
    ay, by = arm["yearly_pct"], base["yearly_pct"]
    common = sorted(set(ay) & set(by))
    won = sum(1 for y in common if ay[y] > by[y])
    return {
        "d_cagr_pp": round(arm["cagr_pct"] - base["cagr_pct"], 4),
        "d_sharpe": round(arm["sharpe"] - base["sharpe"], 4),
        "d_maxdd_pp": round(abs(arm["maxdd_pct"]) - abs(base["maxdd_pct"]), 4),
        "years_common": len(common),
        "years_won": won,
    }


def _verdict(family: list[dict], base: dict) -> tuple[str, str]:
    """四个词，全部从数字推出来，禁手写结论。

    * ``FLOOR_IMPROVES_BOTH``      —— 每一臂 Sharpe 更高、回撤更浅、且收益没掉
    * ``FLOOR_TRADES_RETURN_FOR_DRAWDOWN`` —— Sharpe 更高、回撤更浅，但收益更低
    * ``FLOOR_COSTS_BOTH``         —— Sharpe 与回撤都不如基线
    * ``NO_CLEAR_ORDER``           —— 其余（方向不一致）
    """
    if not family:
        return "NO_ARMS", "没有可判的臂。"
    sh_up = all(a["_delta"]["d_sharpe"] > 0 for a in family)
    sh_dn = all(a["_delta"]["d_sharpe"] < 0 for a in family)
    cagr_up = all(a["_delta"]["d_cagr_pp"] >= 0 for a in family)
    cagr_dn = all(a["_delta"]["d_cagr_pp"] < 0 for a in family)
    dd_up = all(a["_delta"]["d_maxdd_pp"] < 0 for a in family)
    dd_dn = all(a["_delta"]["d_maxdd_pp"] > 0 for a in family)
    dd_any_up = any(a["_delta"]["d_maxdd_pp"] < 0 for a in family)
    if sh_up and dd_up and cagr_up:
        return ("FLOOR_IMPROVES_BOTH",
                "所有下限臂同时改善夏普、回撤与收益——信用下限不只是保险。")
    if sh_up and dd_up:
        return ("FLOOR_TRADES_RETURN_FOR_DRAWDOWN",
                "所有下限臂夏普更高、回撤更浅，但代价是年化收益更低——它是保险，不是 alpha。")
    if sh_dn and dd_dn:
        return ("FLOOR_COSTS_BOTH",
                "下限臂夏普更低、回撤更深——被砍掉的那一档不是风险源，而是收益源。")
    if sh_dn and cagr_dn and dd_any_up:
        return ("FLOOR_COSTS_RETURN_CUTS_DRAWDOWN",
                "每一臂都掉收益、掉夏普，只有较深的下限才换来更浅的回撤——"
                "被砍掉的那一档主要是收益源，风险只被削薄了一点。")
    if sh_dn and cagr_dn:
        return ("FLOOR_COSTS_RETURN_DRAWDOWN_MIXED",
                "每一臂都掉收益、掉夏普，回撤方向不一致（有的更浅、有的更深）——"
                "下限不是在挑风险，是在挑收益。")
    return ("NO_CLEAR_ORDER",
            "各臂方向不一致：有的下限改善风险，有的相反，单靠这一面判不了。")


def _binding_today(panel: pd.DataFrame) -> dict:
    """今天这一格：池里有多少只落在各条下限之外、最便宜那只是什么信用。"""
    last = panel["date"].max()
    day = panel[panel["date"] == last]
    pool = cb._eligible(day, 80.0, 200.0, None, 130.0, 1.0)
    out = {"session": str(pd.Timestamp(last).date()), "pool_n": int(len(pool))}
    for floor in (0.0, 5.0, 10.0, 15.0, 20.0):
        if pool.empty:
            out["below_%g" % floor] = None
            continue
        out["below_%g" % floor] = int((pool["pure_bond_premium"] < floor).sum())
    if not pool.empty:
        worst = pool.nsmallest(1, "pure_bond_premium").iloc[0]
        out["cheapest_credit_name"] = {
            "code": str(worst["code"]), "name": str(worst.get("name") or ""),
            "close": float(worst["close"]),
            "pure_bond_premium_pct": round(float(worst["pure_bond_premium"]), 3),
        }
        out["pool_pbp_pct"] = {
            "p10": round(float(pool["pure_bond_premium"].quantile(0.10)), 3),
            "median": round(float(pool["pure_bond_premium"].median()), 3),
            "min": round(float(pool["pure_bond_premium"].min()), 3),
        }
    return out


def build() -> dict:
    panel = cb._load_panel()
    last_bar = str(panel["date"].max().date())
    arms = []
    total_trials = 0
    for name, kw in ARMS:
        m, _eq, _dt = cb._backtest(panel, **BASE_KW, **kw)
        arms.append(_arm_line(name, m))
        total_trials += 1
        print("  %-21s CAGR %6.2f%%  SR %.3f  MDD %6.1f%%  holds %.1f" % (
            name, arms[-1]["cagr_pct"], arms[-1]["sharpe"], arms[-1]["maxdd_pct"],
            arms[-1]["avg_holds"]), flush=True)
    bench_m, _eq, _dt = cb._backtest(panel, bench=True, rebal=20)
    bench = _arm_line("bench_all_pool", bench_m)
    total_trials += 1
    print("  %-21s CAGR %6.2f%%  SR %.3f  MDD %6.1f%%" % (
        bench["arm"], bench["cagr_pct"], bench["sharpe"], bench["maxdd_pct"]), flush=True)

    cost_rows = []
    for name, kw in COST_CHECKS:
        m, _eq, _dt = cb._backtest(panel, n_hold=20, rebal=20, cost_bp=30.0, **kw)
        cost_rows.append(_arm_line(name, m))
        total_trials += 1
        print("  %-21s CAGR %6.2f%%  SR %.3f  MDD %6.1f%%" % (
            name, cost_rows[-1]["cagr_pct"], cost_rows[-1]["sharpe"],
            cost_rows[-1]["maxdd_pct"]), flush=True)

    base = next(a for a in arms if a["arm"] == "baseline")
    for a in arms + cost_rows + [bench]:
        a["_delta"] = _delta(a, base) if a is not base else {
            "d_cagr_pp": 0.0, "d_sharpe": 0.0, "d_maxdd_pp": 0.0,
            "years_common": len(base["yearly_pct"]), "years_won": 0}
    family = [a for a in arms if a["arm"].startswith("floor_") or a["arm"].startswith("drop_")]
    verdict, reading = _verdict(family, base)

    rand = [a for a in arms if a["arm"].startswith("random_seed_")]
    rand_mean_sr = float(np.mean([a["sharpe"] for a in rand])) if rand else None
    rand_mean_cagr = float(np.mean([a["cagr_pct"] for a in rand])) if rand else None
    # 下限臂与随机基线的关系：下限把书拉到随机线以下，就说明它砍掉的正是排序的本事。
    fam_sr = [a["sharpe"] for a in family]
    vs_random = {
        "floor_mean_sharpe": round(float(np.mean(fam_sr)), 4) if fam_sr else None,
        "floor_mean_cagr_pct": round(float(np.mean([a["cagr_pct"] for a in family])), 4),
        "random_mean_sharpe": None if rand_mean_sr is None else round(rand_mean_sr, 4),
        "random_mean_cagr_pct": None if rand_mean_cagr is None else round(rand_mean_cagr, 4),
        "floor_arms_beating_random_sharpe": int(sum(1 for a in family
                                                   if rand_mean_sr is not None
                                                   and a["sharpe"] > rand_mean_sr)),
        "family_n": len(family),
        "reading": None,
    }
    base_sr = next(a["sharpe"] for a in arms if a["arm"] == "baseline")
    vs_random["baseline_sharpe"] = base_sr
    if rand_mean_sr is not None:
        edge = base_sr - rand_mean_sr                 # 排序本身给的那一截夏普
        kept = vs_random["floor_mean_sharpe"] - rand_mean_sr
        pct = None if abs(edge) < 1e-9 else 100.0 * kept / edge
        vs_random["ranking_edge_sharpe"] = round(edge, 4)
        vs_random["ranking_edge_retained_pct"] = None if pct is None else round(pct, 1)
        if pct is None:
            tail = "基线打不过随机，这一面没有可谈的排序本事"
        elif pct <= 25:
            tail = "下限只留下排序本事的 %.0f%%——它砍掉的主要是本事" % pct
        elif pct <= 60:
            tail = "下限留下排序本事的 %.0f%%——代价大于保险" % pct
        else:
            tail = "下限之后排序仍然留下本事（%.0f%%）" % pct
        vs_random["reading"] = (
            "基线夏普 %.3f · 下限家族均值 %.3f · 随机抽样 %.3f；%s"
            % (base_sr, vs_random["floor_mean_sharpe"], rand_mean_sr, tail))

    out = {
        "face": "cb_dual_low_credit_proxy_floor",
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": last_bar,
        "verdict": verdict,
        "reading": reading,
        "question": "在双低池里加一道纯债溢价下限，是改善风险还是只砍样本？",
        "proxy": {
            "field": "pure_bond_premium",
            "unit": "百分点（市价/纯债价值 − 1，×100）",
            "why_no_lookahead": "同一根 bar 上就有；不是评级快照，不带未来降级/上调",
            "not_a_rating": "它量的是市场愿意为还本付的价格，不是评级机构的意见",
            "boundary": "低于下限=市场已在给还本打折；下限砍掉的可能是错杀，也可能是真违约",
        },
        "config": {**BASE_KW, "filters": "价格 80~200；深度实值（价≥130 且溢价≤1%）剔除"},
        "trials_total": total_trials,
        "baseline": base,
        "arms": arms,
        "cost_x3": cost_rows,
        "bench": bench,
        "random_baseline": {
            "seeds": len(rand),
            "mean_sharpe": None if rand_mean_sr is None else round(rand_mean_sr, 4),
            "mean_cagr_pct": None if rand_mean_cagr is None else round(rand_mean_cagr, 4),
            "note": "同池同网格随机挑 20 只；它答的是「排序本身给了多少」",
        },
        "floor_vs_random": vs_random,
        "binding_today": _binding_today(panel),
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()), "last_bar": last_bar},
        "does_not": ["不改信号", "不写台账", "不开 SEED", "不接门"],
    }
    return out


def write_md(out: dict) -> None:
    L = []
    a = L.append
    b = out["baseline"]
    a("# 双低 × 信用代理下限：便宜的债，便宜的信用\n")
    a("> 面=`scripts/cb_dual_low_credit_proxy_floor.py` · 结果=`results/cb_dual_low_credit_proxy_floor.json` "
      "· 证据截止 **%s** · 判词 **`%s`**\n" % (out["evidence_cutoff"], out["verdict"]))
    a("## 一句话\n")
    a("%s\n" % out["reading"])
    a("## 为什么用纯债溢价而不是评级\n")
    a("评级快照只读今天（r2649 的边界）；纯债溢价每天都有，且它就是市场对「还不了本」的报价。"
      "下限的意思是：**不买市场已经在打折还本的那一档**。它不是评级的替代品，是同一件事的市场读数。\n")
    a("## 读数\n")
    a("| 臂 | 年化% | 夏普 | 回撤% | 再平衡 | 平均持仓 | Δ年化pp | Δ夏普 | Δ回撤pp | 逐年胜 |")
    a("|---|---|---|---|---|---|---|---|---|---|")
    for arm in [b] + out["arms"][1:] + out["cost_x3"] + [out["bench"]]:
        d = arm["_delta"]
        a("| %s | %.2f | %.3f | %.1f | %d | %.1f | %+.2f | %+.3f | %+.2f | %d/%d |" % (
            arm["arm"], arm["cagr_pct"], arm["sharpe"], arm["maxdd_pct"],
            arm["rebalances"], arm["avg_holds"], d["d_cagr_pp"], d["d_sharpe"],
            d["d_maxdd_pp"], d["years_won"], d["years_common"]))
    a("")
    r = out["random_baseline"]
    a("随机信号基线（%d 个种子）：夏普均值 %.3f · 年化均值 %.2f%% —— 排序若打不过这一行，"
      "收益就不是「挑得准」给的。\n" % (r["seeds"], r["mean_sharpe"], r["mean_cagr_pct"]))
    fr = out["floor_vs_random"]
    a("下限家族（%d 臂）平均夏普 **%.3f** · 平均年化 **%.2f%%**；"
      "跑赢随机夏普的臂 **%d/%d**。%s\n"
      % (fr["family_n"], fr["floor_mean_sharpe"], fr["floor_mean_cagr_pct"],
         fr["floor_arms_beating_random_sharpe"], fr["family_n"], fr["reading"] or ""))
    bt = out["binding_today"]
    a("## 今天这一格是不是被下限碰到\n")
    a("池子 **%d** 只（%s）；纯债溢价 p10 **%.2f%%** / 中位 **%.2f%%** / 最小 **%.2f%%**。"
      % (bt["pool_n"], bt["session"], bt["pool_pbp_pct"]["p10"],
         bt["pool_pbp_pct"]["median"], bt["pool_pbp_pct"]["min"]))
    a("落在下限之外的只数：0%% 档 **%d** · 5%% 档 **%d** · 10%% 档 **%d** · 15%% 档 **%d** · 20%% 档 **%d**。"
      % (bt["below_0"], bt["below_5"], bt["below_10"], bt["below_15"], bt["below_20"]))
    c = bt.get("cheapest_credit_name") or {}
    if c:
        a("今天最便宜的一只：**%s %s** 收 %.3f · 纯债溢价 **%.2f%%**。\n" % (
            c["code"], c["name"], c["close"], c["pure_bond_premium_pct"]))
    a("## 这一面不做什么\n")
    a("不改信号、不写台账、不开 SEED、不接门。要不要把下限写进策略，是下一轮预注册的事："
      "本面只回答「它有没有用」，不回答「它该不该上线」。\n")
    with io.open(DOC_MD, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join(L) + "\n")


def check() -> int:
    """面比面板旧就喊 STALE（r1934/r2475）——本面一轮约 40 秒，链腿付不起逐轮重算，
    所以这里只比「面看的那根 bar 与本仓双低发布面自己的尾 bar」：尾 bar 动了就是 STALE，
    退回写手重 derive；同一天不重算，数字由 run 的 selftest 与它自己的臂表负责。"""
    if not os.path.exists(RESULT_JSON):
        print("check: STALE -- face missing")
        return 3
    with io.open(RESULT_JSON, encoding="utf-8") as fh:
        pub = json.load(fh)
    got = (pub.get("data") or {}).get("last_bar")
    if not got:
        print("check: STALE -- face carries no last_bar")
        return 3
    last = cb.published_bar()          # 只读 json，不解压 25MB 面板
    if last and last != got:
        print("check: STALE -- the dual-low face now prices %s (this face saw %s)" % (last, got))
        return 3
    print("check ok (verdict=%s cutoff=%s arms=%d)" % (
        pub.get("verdict"), got, len(pub.get("arms") or [])))
    return 0


def run() -> int:
    out = build()
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with io.open(RESULT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    write_md(out)
    print("[run] verdict=%s trials=%d" % (out["verdict"], out["trials_total"]))
    print("[run] -> %s\n[run] -> %s" % (RESULT_JSON, DOC_MD))
    return 0


# ------------------------------------------------------------------ selftest
def _synthetic_panel(days: int = 90, codes: int = 30, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-01-05", periods=days)
    rows = []
    for i, d in enumerate(dates):
        for j in range(codes):
            base = 90.0 + 4.0 * j
            px = base * (1.0 + 0.02 * np.sin(0.3 * i + j) + 0.002 * rng.standard_normal())
            rows.append({
                "date": d, "code": "%06d" % (110000 + j), "name": "债%d" % j,
                "close": round(px, 3),
                "conv_value": round(px * 0.9, 3),
                "pure_bond_value": round(base * 0.85, 3),
                "conv_premium": round((px / (px * 0.9) - 1.0) * 100.0, 3),
                "pure_bond_premium": round((px / (base * 0.85) - 1.0) * 100.0, 3),
            })
    return pd.DataFrame(rows)


def selftest() -> int:
    ok = fail = 0

    def leg(name, cond, detail=""):
        nonlocal ok, fail
        if cond:
            ok += 1
            print("  PASS %s" % name, flush=True)
        else:
            fail += 1
            print("  FAIL %s %s" % (name, detail), flush=True)

    day = pd.DataFrame({
        "code": ["A", "B", "C", "D"],
        "close": [100.0, 101.0, 102.0, 103.0],
        "conv_premium": [10.0, 12.0, 14.0, 16.0],
        "pure_bond_premium": [-20.0, 0.0, 30.0, 40.0],
    })
    leg("L1 没有下限时池子原样（默认路径不动）",
        list(cb._eligible(day, 80, 200, None, 130, 1.0)["code"]) == ["A", "B", "C", "D"])
    leg("L2 绝对下限是闭区间",
        list(cb._eligible(day, 80, 200, None, 130, 1.0, pbp_floor=0.0)["code"]) == ["B", "C", "D"])
    day_nan = day.copy()
    day_nan.loc[2, "pure_bond_premium"] = None
    leg("L3 缺纯债价值的券判不了，开下限时出池",
        list(cb._eligible(day_nan, 80, 200, None, 130, 1.0, pbp_floor=0.0)["code"]) == ["B", "D"])
    kept = list(cb._eligible(day, 80, 200, None, 130, 1.0, pbp_floor_quantile=0.25)["code"])
    leg("L4 相对尺在筛过的池子上切分位（q25 of [-20,0,30,40] = -5）", kept == ["B", "C", "D"],
        "got %s" % kept)
    kept = list(cb._eligible(day, 80, 200, None, 130, 1.0, pbp_floor_quantile=0.60)["code"])
    leg("L5 分位尺的边界落在池内（q60 → 中位以上那半）", kept == ["C", "D"], "got %s" % kept)

    base = {"cagr_pct": 8.0, "sharpe": 0.80, "maxdd_pct": -25.0,
            "yearly_pct": {"2022": 1.0, "2023": 2.0}}
    arm = {"cagr_pct": 9.0, "sharpe": 0.90, "maxdd_pct": -20.0,
           "yearly_pct": {"2022": 0.5, "2023": 3.0}}
    d = _delta(arm, base)
    leg("L6 delta 三读数方向正确（回撤取绝对值再比，逐年胜负只数共同年）",
        round(d["d_cagr_pp"], 4) == 1.0 and round(d["d_sharpe"], 4) == 0.1
        and round(d["d_maxdd_pp"], 4) == -5.0 and d["years_won"] == 1
        and d["years_common"] == 2,
        "got %s" % d)
    legs = {
        "FLOOR_IMPROVES_BOTH": [{"_delta": {"d_sharpe": 0.1, "d_maxdd_pp": -1.0, "d_cagr_pp": 0.2}}],
        "FLOOR_TRADES_RETURN_FOR_DRAWDOWN": [{"_delta": {"d_sharpe": 0.1, "d_maxdd_pp": -1.0,
                                                        "d_cagr_pp": -0.2}}],
        "FLOOR_COSTS_RETURN_CUTS_DRAWDOWN": [
            {"_delta": {"d_sharpe": -0.1, "d_maxdd_pp": 1.0, "d_cagr_pp": -0.2}},
            {"_delta": {"d_sharpe": -0.2, "d_maxdd_pp": -1.0, "d_cagr_pp": -0.3}}],
        "FLOOR_COSTS_RETURN_DRAWDOWN_MIXED": [
            {"_delta": {"d_sharpe": -0.1, "d_maxdd_pp": 1.0, "d_cagr_pp": -0.2}},
            {"_delta": {"d_sharpe": -0.2, "d_maxdd_pp": 0.0, "d_cagr_pp": -0.3}}],
        "FLOOR_COSTS_BOTH": [{"_delta": {"d_sharpe": -0.1, "d_maxdd_pp": 1.0, "d_cagr_pp": -0.2}}],
        "NO_CLEAR_ORDER": [{"_delta": {"d_sharpe": 0.1, "d_maxdd_pp": 1.0, "d_cagr_pp": 0.0}}],
    }
    for i, (want, fam) in enumerate(legs.items()):
        got, _why = _verdict(fam, base)
        leg("L%d 判词可由数字推出：%s" % (7 + i, want), got == want, "got %s" % got)

    panel = _synthetic_panel()
    m1, _e1, _d1 = cb._backtest(panel, n_hold=5, rebal=10, random_seed=3)
    m1b, _e2, _d2 = cb._backtest(panel, n_hold=5, rebal=10, random_seed=3)
    leg("L11 随机基线与种子绑定：同种子同结果", m1["cagr"] == m1b["cagr"],
        "%r vs %r" % (m1["cagr"], m1b["cagr"]))
    m2, _e3, _d3 = cb._backtest(panel, n_hold=5, rebal=10, random_seed=4)
    leg("L12 换一个种子就换一条曲线（否则随机基线是摆设）", m1["cagr"] != m2["cagr"],
        "%r vs %r" % (m1["cagr"], m2["cagr"]))
    mf, _e4, _d4 = cb._backtest(panel, n_hold=5, rebal=10, pbp_floor=20.0)
    mb, _e5, _d5 = cb._backtest(panel, n_hold=5, rebal=10)
    leg("L13 池子被下限清空时引擎空仓不动、rebalances=0（空仓可辨，不是假绿）",
        mf.get("rebalances", 0) == 0 and mf["cagr"] == 0.0,
        "rebalances=%r cagr=%r" % (mf.get("rebalances"), mf["cagr"]))
    leg("L14 合成面板上基线与下限臂不是同一条曲线",
        mf["cagr"] != mb["cagr"], "%r vs %r" % (mf["cagr"], mb["cagr"]))

    print("cb_dual_low_credit_proxy_floor selftest %d/%d" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "selftest", "check"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
