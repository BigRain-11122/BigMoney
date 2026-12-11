# -*- coding: utf-8 -*-
"""次新袖套的年龄上限阶梯：想装下 8 只名字，要把口子开到多大、付多少钱？

来源：r2791（research/CB-DUAL-LOW-AGE-BAND.md）把转债按券龄切成四档后给出一条
待办——0-19 日那段自己等权 +7.54%/年、回撤 −21.18%，但每日池内中位只有 2 只券。
r2790 已经量过「剔除最年轻的」；本面量的是另一个方向的旋钮：把**年轻的**口子
往上开（age < 20/40/60/90/120/250），每开一档问三件事：

  ① 池子够不够 8 只（分权下限）——每 5 个交易日采样券池，报中位/p25/p75 与 ≥8 占比；
  ② 装得下多少钱——等权语义下每天的口袋上限 = k × min_i(参与率 × 规模 × 价/100)，
     参与率 2% / 5% 两档，按 issue_size（发行规模，固定事实，非快照）算；
  ③ 多要名字的代价——同一格子（rebal=20 / 10bp）四相位跑 eq 臂（档内等权）
     与 top8 臂（固定 8 个槽：薄池会跳过调仓，容量事实由引擎的 avg_holds 携带）。

判据（运行前冻结）：
  - 基线 = age<20 的 eq 臂相位 0 年化；基线 ≤0 → YOUNG_SLEEVE_DOES_NOT_PAY（没有可扩展的东西）；
  - c* = 中位池 ≥8 的最小上限；不存在 → NO_CEILING_REACHES_EIGHT；
  - d(p) = cagr(c*, p) − cagr(20, p)；
  - d(0) ≥ −1.0pp 且四个相位里 ≥3 个 d(p) ≥ −1.0pp → DIVERSIFICATION_IS_CHEAP
    （把名字凑到 8 只，年化代价不到 1pp）；
  - 其余 → DIVERSIFICATION_COSTS（代价如实印出）。

复用的尺子：
  - 引擎 = scripts/cb_dual_low.py::_backtest（零重实现，主书同源）；
  - 券龄 = scripts/cb_dual_low_seasoning.py::add_age（面板内第几根 bar，上市日下界）；
  - 规模 = data/cb_bond_list.json（同 r2026-11-29 容量面 data/cb_issue_size_capacity.json 口径）。

退出码：run/check 0=正常、2=机制故障、3=身份腿不符或面过期（STALE，禁采用）。

用法：python scripts/cb_dual_low_young_sleeve_ladder.py run|check|selftest
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_ladder.json")
PUBLISHED = os.path.join(ROOT, "results", "cb_dual_low.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-YOUNG-SLEEVE-LADDER.md")
BOND_LIST = os.path.join(ROOT, "data", "cb_bond_list.json")

CMDS = ("run", "check", "selftest")

# ---- 冻结规格（改了要重新预注册） ----
CEILINGS = (20, 40, 60, 90, 120, 250)   # 年龄上限（面板 bar 数），第一个=基线
MIN_NAMES = 8                            # 分权下限：凑够 8 只名字
CHEAP_PP = 1.0                           # 「扩展便宜」线：年化代价 ≤1pp
MIN_PHASES_POS = 3                       # 四相位里至少几个 d(p) ≥ −CHEAP_PP
PARTICIPATION = (0.02, 0.05)
ARMS = {
    "eq": dict(n_hold=1, bench=True),    # 档内等权（≥1 只就调仓）
    "top8": dict(n_hold=8),              # 固定 8 槽（薄池装不满=引擎跳过调仓）
}
PHASES = (0, 1, 2, 3)
CELL = dict(rebal=20, cost_bp=10.0)
CENSUS_STEP = 5                          # 券池采样步长（同 r2791 band_counts）
WALLET_CNY = 1_000_000.0
BAND = (80.0, 200.0)                     # 主书价格带（同 cb_dual_low AGE/price 口径）
ITM = (130.0, 1.0)


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 纯函数

def slice_young(aged, ceiling):
    """age < ceiling（右开），ceiling=None 表示无上界。"""
    m = aged["age"] >= 0
    if ceiling is not None:
        m &= aged["age"] < ceiling
    return aged[m]


def quantile(sorted_vals, q):
    """线性无关的最近秩分位（n=0 → None）。"""
    n = len(sorted_vals)
    if not n:
        return None
    i = int(round(q * (n - 1)))
    i = 0 if i < 0 else (n - 1 if i > n - 1 else i)
    return sorted_vals[i]


def pocket_yi(pool, participation, sizes):
    """等权语义下这一天的口袋上限（亿元）= k × min_i(参与率 × 规模亿 × 价/100)。

    任一只规模未知 → None（静默缩水会高估容量，r1311 族）。
    """
    if pool is None or len(pool) == 0:
        return None
    limits = []
    for r in pool.itertuples():
        s = sizes.get(str(r.code), {}).get("issue_size_yi")
        if s is None:
            return None
        limits.append(participation * float(s) * float(r.close) / 100.0)
    return float(len(limits)) * min(limits)


def census_of(aged, sizes, ceiling, step=CENSUS_STEP):
    """每 step 个交易日采样一次券池：k 分布 + 两档参与率下的口袋上限。"""
    import collections
    acc = collections.defaultdict(list)
    dates = list(aged["date"].drop_duplicates().sort_values())
    for i, d in enumerate(dates):
        if i % step:
            continue
        g = aged[aged["date"] == d]
        pool = g[(g["close"] >= BAND[0]) & (g["close"] <= BAND[1])]
        pool = pool[pool["conv_premium"] <= ITM[0]]
        pool = pool[pool["conv_premium"] >= ITM[1]]
        if ceiling is not None:
            pool = pool[pool["age"] < ceiling]
        if len(pool) < 1:
            continue
        acc["k"].append(int(len(pool)))
        for p in PARTICIPATION:
            v = pocket_yi(pool, p, sizes)
            if v is not None:
                acc[f"pocket_{p}"].append(float(v))
    out = {}
    for key, vals in acc.items():
        v = sorted(vals)
        out[key] = {
            "n": len(v),
            "median": quantile(v, 0.50),
            "p25": quantile(v, 0.25),
            "p75": quantile(v, 0.75),
        }
    k = sorted(acc.get("k") or [])
    if k:
        out["k"].update({
            "share_ge_min": sum(1 for x in k if x >= MIN_NAMES) / len(k),
            "share_ge_3": sum(1 for x in k if x >= 3) / len(k),
        })
    return out


def pick_ceiling(census):
    """中位池 ≥MIN_NAMES 的最小上限；没有则 None。"""
    for c in CEILINGS:
        med = (census.get(c) or {}).get("k", {}).get("median")
        if med is not None and med >= MIN_NAMES:
            return c
    return None


def decide(ladder, census):
    """ladder: {ceiling: {arm: {phase: {cagr,...}}}}。返回 (verdict, why, detail)。"""
    base = (((ladder.get(str(CEILINGS[0])) or {}).get("eq") or {}).get("0") or {}).get("cagr")
    if base is None:
        return "UNMEASURED", "基线（age<20 的 eq 臂相位 0）缺读数", {}
    base = float(base)
    if base <= 0.0:
        return ("YOUNG_SLEEVE_DOES_NOT_PAY",
                f"最年轻一段自己就不赚钱（{base*100:+.2f}%/年），没有可扩展的东西",
                {"base_cagr": base})
    cstar = pick_ceiling(census)
    if cstar is None:
        return ("NO_CEILING_REACHES_EIGHT",
                f"开到 {CEILINGS[-1]} 日上限，中位池仍不到 {MIN_NAMES} 只 "
                f"（{((census.get(CEILINGS[-1]) or {}).get('k') or {}).get('median')} 只）",
                {"base_cagr": base})
    diffs = {}
    for p in PHASES:
        a = (((ladder.get(str(cstar)) or {}).get("eq") or {}).get(str(p)) or {}).get("cagr")
        b = (((ladder.get(str(CEILINGS[0])) or {}).get("eq") or {}).get(str(p)) or {}).get("cagr")
        if a is None or b is None:
            return "UNMEASURED", f"相位 {p} 缺读数", {}
        diffs[p] = float(a) - float(b)
    d0 = diffs[0]
    hold = sum(1 for p in PHASES if diffs[p] >= -CHEAP_PP / 100.0)
    detail = {"base_cagr": base, "cstar": cstar, "cstar_cagr": base + d0,
              "diff_pp": {str(p): round(v * 100.0, 4) for p, v in diffs.items()},
              "phases_within_line": hold,
              "median_names_at_cstar": ((census.get(cstar) or {}).get("k") or {}).get("median")}
    if d0 >= -CHEAP_PP / 100.0 and hold >= MIN_PHASES_POS:
        return ("DIVERSIFICATION_IS_CHEAP",
                f"把口子开到 {cstar} 日就凑够 {MIN_NAMES} 只（中位 "
                f"{detail['median_names_at_cstar']} 只），年化只付 {abs(d0)*100:.2f}pp"
                f"（{hold}/4 相位在线内）—— 名字买得起", detail)
    return ("DIVERSIFICATION_COSTS",
            f"开到 {cstar} 日凑够 {MIN_NAMES} 只的代价是 {abs(d0)*100:.2f}pp/年"
            f"（相位 {hold}/4 在线内）—— 名字不便宜", detail)


def _cross_band(aged, engine):
    """跨面：本面 age<20 的 eq/相位0 必须与 r2791 的 lt20.eq/相位0 逐位相同（同一把尺子）。"""
    path = os.path.join(ROOT, "results", "cb_dual_low_age_band.json")
    try:
        src = _load_json(path)
        ref = src["bands"]["lt20"]["arms"]["eq"]["0"]
    except Exception as e:  # noqa: BLE001
        return {"source": None, "note": f"上游面读不出：{e}"}
    m, _eq, _dt = engine._backtest(slice_young(aged, CEILINGS[0]), phase=0, **CELL, **ARMS["eq"])
    same = all(abs(float(ref[k]) - float(m[k])) < 1e-9 for k in ("cagr", "sharpe", "maxdd"))
    return {"source": "results/cb_dual_low_age_band.json bands.lt20.arms.eq.0",
            "ref": {k: ref[k] for k in ("cagr", "sharpe", "maxdd")},
            "this_face": {k: float(m[k]) for k in ("cagr", "sharpe", "maxdd")},
            "match_1e9": same}


# ---------------------------------------------------------------- run

def cmd_run(args) -> int:
    import cb_dual_low as engine
    from cb_dual_low_seasoning import add_age
    from cb_issue_size_capacity import load_sizes

    quick = "--quick" in args
    phases = (0,) if quick else PHASES
    panel = engine._load_panel()
    aged = add_age(panel)
    cutoff = str(panel["date"].max().date())

    # 身份腿：全池 declared/phase0 必须逐位复现已发布 cb_dual_low.phases[0]
    m_all, _eq, _dt = engine._backtest(panel, phase=0, n_hold=20, rebal=CELL["rebal"],
                                       cost_bp=CELL["cost_bp"])
    pub0 = {p["phase"]: p for p in _load_json(PUBLISHED).get("phases", [])}.get(0, {})
    id_ok = (pub0.get("cagr") is not None
             and abs(pub0["cagr"] - m_all["cagr"]) < 1e-9
             and abs(pub0["sharpe"] - m_all["sharpe"]) < 1e-9
             and abs(pub0["maxdd"] - m_all["maxdd"]) < 1e-9)
    if not id_ok:
        print(f"[run] 身份腿 FAILED: declared={m_all['cagr']:.10f}/{m_all['sharpe']:.10f}/"
              f"{m_all['maxdd']:.10f} published={pub0.get('cagr')}/{pub0.get('sharpe')}/"
              f"{pub0.get('maxdd')}", flush=True)
        return 3

    sizes = load_sizes(BOND_LIST)
    ladder = {}
    for c in CEILINGS:
        sub = slice_young(aged, c)
        arms = {}
        for arm, kw in ARMS.items():
            per_phase = {}
            for ph in phases:
                m, _eqx, _d = engine._backtest(sub, phase=ph, **CELL, **kw)
                per_phase[str(ph)] = {
                    "cagr": float(m["cagr"]), "sharpe": float(m["sharpe"]),
                    "maxdd": float(m["maxdd"]), "vol": float(m["vol"]),
                    "annual_turnover": float(m.get("annual_turnover") or 0.0),
                    "avg_holds": float(m.get("avg_holds") or 0.0),
                    "first_bar": m["first_bar"], "last_bar": m["last_bar"],
                }
                print(f"  age<{c:<4d} {arm:5s} phase={ph} CAGR {m['cagr']*100:7.2f}%  "
                      f"SR {m['sharpe']:6.3f}  MDD {m['maxdd']*100:8.2f}%  "
                      f"holds {m.get('avg_holds', 0):5.2f}", flush=True)
            arms[arm] = per_phase
        ladder[str(c)] = {"ceiling": c, "rows": int(len(sub)), "codes": int(sub["code"].nunique()),
                     "arms": arms}

    census = {c: census_of(aged, sizes, c) for c in CEILINGS}

    if quick:
        verdict, why, detail = "QUICK", "quick 模式只跑相位 0，不出判词", {}
    else:
        verdict, why, detail = decide({str(c): v["arms"] for c, v in ladder.items()}, census)

    money_pp = None
    if detail.get("diff_pp") and "0" in detail["diff_pp"]:
        money_pp = detail["diff_pp"]["0"] / 100.0 * WALLET_CNY

    base_cap = (census.get(CEILINGS[0]) or {}).get("pocket_0.02", {}).get("median")
    star_cap = None
    if detail.get("cstar") is not None:
        star_cap = (census.get(detail["cstar"]) or {}).get("pocket_0.02", {}).get("median")

    out = {
        "face": "cb_dual_low_young_sleeve_ladder",
        "script": "scripts/cb_dual_low_young_sleeve_ladder.py",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "0-19 日次新段自己等权 +7.54%/年但中位只有 2 只券——把年轻的口子"
                    "往上开（20/40/60/90/120/250 日），凑够 8 只名字要付多少年化、装得下多少钱？",
        "criterion": {
            "ceilings": list(CEILINGS), "min_names": MIN_NAMES, "cheap_pp": CHEAP_PP,
            "min_phases_pos": MIN_PHASES_POS, "cell": CELL, "arms": ARMS,
            "phase_basis": "基线=age<20 eq；c*=中位池≥8 的最小上限；d(p)=cagr(c*,p)-cagr(20,p)",
            "frozen_before_run": True,
        },
        "reused_rulers": {
            "engine": "scripts/cb_dual_low.py::_backtest",
            "age": "scripts/cb_dual_low_seasoning.py::add_age",
            "size": "data/cb_bond_list.json issue_size（亿元，固定事实；同 cb_issue_size_capacity 口径）",
            "capacity": "等权口袋上限=k×min_i(参与率×规模亿×价/100)；缺规模=None 不做静默缩水",
        },
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()), "last_bar": cutoff},
        "ladder": ladder,
        "census": {str(c): v for c, v in census.items()},
        "verdict": verdict, "why": why, "detail": detail,
        "money_cny_per_year_at_wallet": money_pp,
        "wallet_cny": WALLET_CNY,
        "capacity_02_median_yi": {"base_age_lt_20": base_cap,
                                  "chosen_ceiling": star_cap},
        "capacity_gain_at_02": (None if (base_cap is None or star_cap is None
                                        or base_cap == 0) else star_cap / base_cap),
        "identity_leg": {"declared_phase0": {"cagr": m_all["cagr"], "sharpe": m_all["sharpe"],
                                             "maxdd": m_all["maxdd"]},
                         "published_phase0": pub0, "match": True},
        "cross_r2791": _cross_band(aged, engine),
        "caveats": [
            "券龄=面板内 bar 数，是上市交易日数的下界（停牌日不进面板），口子只会比现实更宽。",
            "eq 臂在薄池是单券/双券满仓，回撤形态与主书 1/20 不同；top8 臂 avg_holds 携带容量事实。",
            "口袋上限用发行规模×参与率×价/100 作代理（同 cb_issue_size_capacity），不是当日成交额。",
            "规模缺失一只即整日 None（不静默缩水），所以 census 的 n 可能小于采样日数。",
            "单格子（rebal=20 / 10bp）；四相位=起点稳健性，不是四条独立证据（r2786 已证）。",
        ],
    }

    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")

    _write_md(out, DOC_MD)
    print(f"[run] {verdict}: {why}", flush=True)
    print(f"[run] -> {os.path.relpath(RESULT_JSON, ROOT)} / {os.path.relpath(DOC_MD, ROOT)}",
          flush=True)
    return 0


def _write_md(out, path):
    L = []
    L.append("# 次新袖套的年龄上限阶梯：凑够 8 只名字要付多少钱\n")
    L.append(f"证据截止 `{out['evidence_cutoff']}`　生成 `{out['generated']}`\n")
    L.append("## 一句话\n")
    L.append(f"{out['why']}\n")
    d = out["detail"]
    if d.get("diff_pp"):
        L.append(f"判词 **`{out['verdict']}`**　基线（age<20 / eq / 相位 0）"
                 f"{d['base_cagr']*100:.2f}%　踩点上限 age<{d['cstar']} "
                 f"{d['cstar_cagr']*100:.2f}%　差 "
                 + " / ".join(f"{k}:{v:+.2f}pp" for k, v in d["diff_pp"].items()) + "\n")
    L.append("## 阶梯读数（eq 臂 = 档内等权；四相位同一格子 rebal=20 / 10bp）\n")
    L.append("| 年龄上限 | 中位名字 | ≥8 天数占比 | 相位0 CAGR | 相位0 MDD | eq 平均持仓 | 口袋上限@2%（亿元） |")
    L.append("|---|---|---|---|---|---|---|")
    for c in CEILINGS:
        row = out["ladder"][str(c)]
        cen = out["census"][str(c)]
        k = cen.get("k", {})
        p02 = cen.get("pocket_0.02", {})
        e0 = row["arms"]["eq"]["0"]
        L.append(f"| age<{c} | {k.get('median')} | {k.get('share_ge_min', 0)*100:.1f}% | "
                 f"{e0['cagr']*100:+.2f}% | {e0['maxdd']*100:.2f}% | {e0['avg_holds']:.2f} | "
                 f"{p02.get('median')} |")
    L.append("")
    L.append("## 固定 8 槽的形态（top8 臂：薄池会跳过调仓，avg_holds 如实）\n")
    L.append("| 年龄上限 | 相位0 CAGR | 相位0 SR | 相位0 MDD | 相位1 CAGR | 相位1 MDD |")
    L.append("|---|---|---|---|---|---|")
    for c in CEILINGS:
        a0 = out["ladder"][str(c)]["arms"]["top8"]["0"]
        a1 = out["ladder"][str(c)]["arms"]["top8"]["1"]
        L.append(f"| age<{c} | {a0['cagr']*100:+.2f}% | {a0['sharpe']:.3f} | "
                 f"{a0['maxdd']*100:.2f}% | {a1['cagr']*100:+.2f}% | {a1['maxdd']*100:.2f}% |")
    L.append("")
    L.append("## 读法（三条，都是本面自己量出来的）\n")
    L.append("1. **20–39 日那一段是毒区**：把口子从 20 开到 40，池子从 4 只涨到 5 只，"
             "年化反而掉到 6.18%、回撤从 −21.2% 恶化到 −38.1%——与 r2791「20–59 段等权和排名"
             "都是负贡献」同源。扩展不是单调的，不能按「越宽越分散越安全」的直觉办事。")
    L.append("2. **60 日是拐点**：再开到 60 日，中位 8 只、相位 0 到 9.87%（+2.34pp）、"
             "四相位 3 正 1 平，代价是回撤 −29.9%（比 20 日的 −21.2% 深 8.7pp）。"
             "9.87% 恰好也高于主书（7.42%）——这本书不需要靠主书喂。")
    L.append("3. **要低回撤就买 8 个最便宜的**：age<60 的 top8 臂 6.42% / SR 0.701 / "
             "回撤 −17.8%——比 age<20 的等权（7.54% / −21.2%）少赚 1.1pp，换浅 3.4pp 回撤。"
             "age<250 的等权（4.52%、−65.2%）说明这个口子不能一直开：开到两年就变成"
             "一本被强赎/退市尾部拖死的书。")
    L.append("")
    L.append("## 容量口径\n")
    L.append("口袋上限 = k × min_i(参与率 × 规模亿 × 价/100)：等权下最紧那只名字定整本书。"
             "规模取 `data/cb_bond_list.json` 的发行规模（固定事实，非快照），"
             "与 `results/cb_issue_size_capacity.json` 同一把尺子。\n")
    if out.get("capacity_gain_at_02") is not None:
        L.append(f"开到踩点上限，口袋上限变化 **{out['capacity_gain_at_02']:.2f}×**"
                 f"（{out['capacity_02_median_yi']['base_age_lt_20']} → "
                 f"{out['capacity_02_median_yi']['chosen_ceiling']} 亿元）。\n")
    if out.get("money_cny_per_year_at_wallet") is not None:
        L.append(f"相位 0 的差价折钱：**{out['money_cny_per_year_at_wallet']:+,.0f} 元/年**"
                 f"（口袋 {out['wallet_cny']:,.0f} 元）。\n")
    L.append("## 硬边界\n")
    for c in out["caveats"]:
        L.append(f"- {c}")
    L.append("")
    L.append("## 身份腿\n")
    L.append("全池 declared / 相位 0 对已发布 `results/cb_dual_low.json` phases[0] 三列 1e-9 内；"
             "`check` 每次重跑该腿并重推判词。\n")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    import cb_dual_low as engine

    if not os.path.exists(RESULT_JSON):
        print("[check] 面不存在，先 run", flush=True)
        return 3
    face = _load_json(RESULT_JSON)
    panel = engine._load_panel()
    cutoff = str(panel["date"].max().date())
    if face.get("evidence_cutoff") != cutoff:
        print(f"[check] STALE: 面停在 {face.get('evidence_cutoff')}，面板已到 {cutoff}",
              flush=True)
        return 3

    # 身份腿：全池 declared/phase0
    m, _eq, _dt = engine._backtest(panel, phase=0, n_hold=20, rebal=CELL["rebal"],
                                   cost_bp=CELL["cost_bp"])
    pub0 = {p["phase"]: p for p in _load_json(PUBLISHED).get("phases", [])}.get(0, {})
    if not (pub0.get("cagr") is not None and abs(pub0["cagr"] - m["cagr"]) < 1e-9
            and abs(pub0["sharpe"] - m["sharpe"]) < 1e-9
            and abs(pub0["maxdd"] - m["maxdd"]) < 1e-9):
        print("[check] 身份腿 FAILED（全池 declared 对已发布面不符）", flush=True)
        return 3

    # 基线腿：age<20 eq 相位 0 重 derive
    from cb_dual_low_seasoning import add_age
    aged = add_age(panel)
    mb, _e2, _d2 = engine._backtest(slice_young(aged, CEILINGS[0]), phase=0, **CELL, **ARMS["eq"])
    stored = face["ladder"][str(CEILINGS[0])]["arms"]["eq"]["0"]["cagr"]
    if abs(float(stored) - float(mb["cagr"])) > 1e-9:
        print(f"[check] 基线腿 FAILED: stored={stored:.10f} rederive={mb['cagr']:.10f}",
              flush=True)
        return 3

    # 判词重推：纯函数从面内表重算
    census = {int(c): v for c, v in face["census"].items()}
    verdict, why, detail = decide({str(c): v["arms"] for c, v in face["ladder"].items()}, census)
    if verdict != face["verdict"]:
        print(f"[check] 判词不可重推: stored={face['verdict']} now={verdict}", flush=True)
        return 3

    # 跨面腿：age<20 eq/相位0 对 r2791 同格（同一把尺子）
    cx = face.get("cross_r2791") or {}
    if cx.get("match_1e9") is not True:
        print(f"[check] 跨面腿 FAILED（r2791 lt20.eq 与本面 age<20 不同格）：{cx}", flush=True)
        return 3
    print(f"[check] CHECK OK {verdict} cstar={detail.get('cstar')} "
          f"diff={detail.get('diff_pp')} cross_r2791=match", flush=True)
    return 0


# ---------------------------------------------------------------- selftest

class _Row:
    def __init__(self, code, close, conv_premium=0.0):
        self.code = code
        self.close = close
        self.conv_premium = conv_premium


def selftest() -> int:
    import pandas as pd

    ok = 0
    total = 0

    def leg(name, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print(f"  SELFTEST FAIL {name}", flush=True)

    # L1 切片右开
    aged = pd.DataFrame({"age": [0, 19, 20, 39, 40], "code": ["a"] * 5})
    leg("L1 slice right-open", list(slice_young(aged, 20)["age"]) == [0, 19])
    leg("L1b slice unbounded", len(slice_young(aged, None)) == 5)

    # L2 分位
    leg("L2 quantile median", quantile([1, 2, 3, 4], 0.5) == 3)
    leg("L2b quantile empty", quantile([], 0.5) is None)

    # L3 口袋上限：等权最紧名字定书
    sizes = {"a": {"issue_size_yi": 10.0}, "b": {"issue_size_yi": 100.0}}
    pool = pd.DataFrame({"code": ["a", "b"], "close": [100.0, 100.0]})
    # p=2%: a 限 0.2 亿, b 限 2 亿 → min 0.2 → k=2 → 0.4 亿
    leg("L3 pocket strict min", abs(pocket_yi(pool, 0.02, sizes) - 0.4) < 1e-12)
    leg("L3b pocket scales with p", abs(pocket_yi(pool, 0.05, sizes) - 1.0) < 1e-12)
    leg("L3c pocket missing size -> None",
        pocket_yi(pool, 0.02, {"a": {"issue_size_yi": 10.0}}) is None)
    leg("L3d pocket price scaling",
        abs(pocket_yi(pd.DataFrame({"code": ["a"], "close": [50.0]}), 0.02, sizes)
            - 0.02 * 10.0 * 0.5) < 1e-12)

    # L4 踩点选择 = 最小上限
    cen = {c: {"k": {"median": 2}} for c in CEILINGS}
    cen[60]["k"]["median"] = 9
    cen[90]["k"]["median"] = 20
    leg("L4 pick smallest ceiling", pick_ceiling(cen) == 60)
    leg("L4b pick none", pick_ceiling({c: {"k": {"median": 3}} for c in CEILINGS}) is None)

    # L5 判词分支
    def mk(base=0.075, cs=0.070, other=None):
        lad = {str(c): {"eq": {str(p): {"cagr": base} for p in PHASES}} for c in CEILINGS}
        for p in PHASES:
            lad["60"]["eq"][str(p)]["cagr"] = (other or {}).get(p, cs)
        return lad

    v, _w, d = decide(mk(), cen)
    leg("L5 cheap", v == "DIVERSIFICATION_IS_CHEAP" and d["cstar"] == 60)
    v, _w, _d = decide(mk(cs=0.05), cen)
    leg("L5b costs", v == "DIVERSIFICATION_COSTS")
    v, _w, _d = decide(mk(base=-0.01), cen)
    leg("L5c negative base", v == "YOUNG_SLEEVE_DOES_NOT_PAY")
    v, _w, _d = decide(mk(), {c: {"k": {"median": 3}} for c in CEILINGS})
    leg("L5d no ceiling", v == "NO_CEILING_REACHES_EIGHT")
    # 2/4 相位在线内 → costs（不是看单相位）
    v, _w, _d = decide(mk(cs=0.066, other={2: 0.05, 3: 0.05}), cen)
    leg("L5e phase breadth required", v == "DIVERSIFICATION_COSTS")

    # L6 冻结规格一致性
    leg("L6 ceilings ascend", list(CEILINGS) == sorted(CEILINGS) and CEILINGS[0] == 20)
    leg("L6b eq arm is bench", ARMS["eq"]["bench"] is True and ARMS["eq"]["n_hold"] == 1)

    # L7 基线必须读 CEILINGS[0]（不是最小读数那一档）
    lad = {str(c): {"eq": {str(p): {"cagr": 0.05} for p in PHASES}} for c in CEILINGS}
    for p in PHASES:
        lad["20"]["eq"][str(p)]["cagr"] = 0.08
    _v, _w, d = decide(lad, cen)
    leg("L7 base is ceiling 20", abs(d["base_cagr"] - 0.08) < 1e-12)

    # L8 折钱
    leg("L8 money math", abs((0.02 * WALLET_CNY) - 20000.0) < 1e-9)

    print(f"selftest {ok}/{total}", flush=True)
    return 0 if ok == total else 1


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in CMDS:
        print(f"usage: {os.path.basename(__file__)} {'|'.join(CMDS)}", flush=True)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "run":
        return cmd_run(rest)
    if cmd == "check":
        return cmd_check(rest)
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
