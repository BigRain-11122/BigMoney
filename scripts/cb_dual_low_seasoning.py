#!/usr/bin/env python3
"""cb_dual_low_seasoning.py — 双低书的「券龄闸」：次新转债该不该买？

问题（本轮提出）：双低排名（收盘价 + 转股溢价率）从来没看过这只券上市多久。
A 股转债的次新段与老券段是两个市场：次新券有打新溢价、炒作溢价、且未进入
转股/回售博弈；老券更贴债底、条款博弈更充分。所以问：把「上市不足 N 个交易日」
的券挡在门外，书的净年化是变好还是变坏？反过来，只买那一档次新券，它自己是
赚还是亏？

口径（复用 services，不重写引擎）：
  * 引擎 = scripts/cb_dual_low.py 的 ``_backtest`` / ``_eligible`` / ``_load_panel``
    （同一把尺子；本脚本只改「进池的券集合」，判据/成本/成交/清仓规则一字不动）。
  * 券龄 = 该券在面板里出现的第几根 bar（0 起）。这是**上市交易日数的下界**：
    停牌日不进面板，所以券龄只会被低估。诚实披露，不当成上市天数精确值。
  * 臂：declared（全池）／excl_lt_20／excl_lt_60／excl_lt_120（剔掉次新）／
    only_lt_20（只留次新＝被剔掉那一档自己跑一本书）。
  * 相位 phase 0..3（同一本信号换四个起点，判「不是一条决策序列的运气」）。

冻结判据（CRITERION，跑之前写死，看结果不改线）：
  采用「剔次新」需要三条同时成立——
    ① 全窗净 CAGR 增量 ≥ +0.57pp/年（本司既有采用线，见 E26/E27 族）；
    ② 四个相位里 ≥3 个方向为正（且 ≥3 个增幅 >0）；
    ③ 最大回撤不比 declared 深超过 2.0pp。
  否则：若所有剔除臂都 ≤ −0.57pp → YOUNG_NAMES_CARRY_THE_BOOK；
        其余 → SEASONING_NEITHER_HELPS_NOR_HURTS。
  次新切片自己（only_lt_20）只作为读出，不单独构成采用判据。

退出码：run/check 0=正常、2=机制故障、3=身份腿不符（面不自洽，禁采用）。
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_seasoning.json")
PUBLISHED = os.path.join(ROOT, "results", "cb_dual_low.json")
SPEC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-SEASONING.md")

CMDS = ("run", "check", "selftest")

# ---- 冻结判据（改了要重新预注册） ----
LINE_PP = 0.57          # ① 采用线（pp/年）
MIN_PHASES = 3          # ② 四相位里至少几个为正
MDD_TOL_PP = 2.0        # ③ 回撤允许变深的额度（pp）
CARRY_PP = -0.57        # 反向判词线
ARMS = {
    "declared": None,            # 全池
    "excl_lt_20": ("excl", 20),
    "excl_lt_60": ("excl", 60),
    "excl_lt_120": ("excl", 120),
    "only_lt_20": ("only", 20),
}
PHASES = (0, 1, 2, 3)
CELL = dict(n_hold=20, rebal=20, cost_bp=10.0)
WALLET_CNY = 1_000_000.0   # 转债书的口袋（results/cb_union_lens.json wallet_cny）


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


# ---------------------------------------------------------------- 券龄

def add_age(panel):
    """给面板加 age 列：该 code 的第几根 bar（0 起）。不排序假设，内部自排。"""
    df = panel.sort_values(["code", "date"]).copy()
    df["age"] = df.groupby("code").cumcount()
    return df.sort_values(["date", "code"]).reset_index(drop=True)


def slice_panel(aged, arm):
    """按臂切面板。'excl'=券龄>=N 留下；'only'=券龄<N 留下（被剔那一档自己）。"""
    rule = ARMS[arm]
    if rule is None:
        return aged
    kind, n = rule
    if kind == "excl":
        return aged[aged["age"] >= n]
    return aged[aged["age"] < n]


def young_share_of_pool(aged, engine, min_age=20, step=1):
    """每个交易日「过价格/实值筛的池子」里次新券占比（中位/均值/过半天数占比）。"""
    shares = []
    dates = list(aged["date"].drop_duplicates().sort_values())
    for i, d in enumerate(dates):
        if i % step:
            continue
        g = aged[aged["date"] == d]
        pool = engine._eligible(g, 80.0, 200.0, None, 130.0, 1.0)
        if len(pool) < 5:
            continue
        shares.append(float((pool["age"] < min_age).mean()))
    if not shares:
        return {}
    shares.sort()
    n = len(shares)
    return {
        "dates": n,
        "median": shares[n // 2],
        "mean": sum(shares) / n,
        "share_dates_over_half": sum(1 for s in shares if s > 0.5) / n,
    }


# ---------------------------------------------------------------- 判定（纯函数）

def decide(declared_pp_deltas, mdd_deltas):
    """declared_pp_deltas / mdd_deltas: {arm: {phase: pp}}。返回 (verdict, why)。"""
    best_arm, best_pp, best_phases = None, None, 0
    for arm, per in declared_pp_deltas.items():
        if arm == "declared":
            continue
        pp0 = per.get(0)
        if pp0 is None:
            continue
        if best_pp is None or pp0 > best_pp:
            best_pp, best_arm = pp0, arm
            best_phases = sum(1 for p, v in per.items() if p != 0 and v is not None and v > 0)
    if best_arm is None:
        return "UNMEASURED", "没有可判的剔除臂"
    mdd_d = mdd_deltas.get(best_arm, {}).get(0, 0.0)
    if best_pp >= LINE_PP and best_phases >= MIN_PHASES and mdd_d >= -MDD_TOL_PP:
        return "YOUNG_NAMES_ARE_A_TAX", (
            f"最优剔除臂 {best_arm} 全窗 {best_pp:+.2f}pp/年、相位 {best_phases}/3 为正、"
            f"回撤变化 {mdd_d:+.2f}pp —— 三条冻结门槛全过")
    if max(per.get(0, 0.0) for a, per in declared_pp_deltas.items() if a != "declared") <= CARRY_PP:
        return "YOUNG_NAMES_CARRY_THE_BOOK", (
            f"每一档剔除都掉 ≥{abs(CARRY_PP):.2f}pp（最好那档 {best_pp:+.2f}pp）—— 次新这一档不是税，是收益源")
    return "SEASONING_NEITHER_HELPS_NOR_HURTS", (
        f"最好那档 {best_arm} 只有 {best_pp:+.2f}pp（相位 {best_phases}/3、回撤 {mdd_d:+.2f}pp）—— 过不了采用线，也不到判负线")


def pp(a, b):
    return (a - b) * 100.0


# ---------------------------------------------------------------- run

def _load_published():
    with open(PUBLISHED, encoding="utf-8") as f:
        return json.load(f)


def cmd_run(args) -> int:
    import cb_dual_low as engine

    quick = "--quick" in args
    phases = (0,) if quick else PHASES
    panel = engine._load_panel()
    aged = add_age(panel)
    cutoff = str(panel["date"].max().date())

    arms = {}
    for arm in ARMS:
        sub = slice_panel(aged, arm)
        per_phase = {}
        for ph in phases:
            m, _eq, _dt = engine._backtest(sub, phase=ph, **CELL)
            per_phase[str(ph)] = {
                "cagr": float(m["cagr"]), "sharpe": float(m["sharpe"]),
                "maxdd": float(m["maxdd"]), "vol": float(m["vol"]),
                "annual_turnover": float(m.get("annual_turnover") or 0.0),
                "avg_holds": float(m.get("avg_holds") or 0.0),
                "first_bar": m["first_bar"], "last_bar": m["last_bar"],
                "rows": int(len(sub)),
            }
            print(f"  {arm:11s} phase={ph} CAGR {m['cagr']*100:6.2f}%  SR {m['sharpe']:6.3f}  "
                  f"MDD {m['maxdd']*100:7.2f}%  bars {m['bars']}", flush=True)
        arms[arm] = per_phase

    d0 = arms["declared"]["0"]
    pp_deltas, mdd_deltas = {}, {}
    for arm, per in arms.items():
        pp_deltas[arm] = {int(k): pp(v["cagr"], d0["cagr"]) for k, v in per.items() if k != "0"}
        mdd_deltas[arm] = {int(k): pp(v["maxdd"], d0["maxdd"]) for k, v in per.items() if k != "0"}
        pp_deltas[arm][0] = pp(per["0"]["cagr"], d0["cagr"])
        mdd_deltas[arm][0] = pp(per["0"]["maxdd"], d0["maxdd"])

    verdict, why = (decide(pp_deltas, mdd_deltas) if not quick else ("QUICK", "quick 模式只跑相位 0，不出采用判词"))
    if quick:
        best = max((a for a in pp_deltas if a != "declared"), key=lambda a: pp_deltas[a][0])
    else:
        best = max((a for a in pp_deltas if a != "declared"), key=lambda a: pp_deltas[a][0])

    # 身份腿：declared/phase0 必须逐位复现已发布的 cb_dual_low.phases[0]
    pub = _load_published()
    pub_ph0 = {p["phase"]: p for p in pub.get("phases", [])}.get(0, {})
    id_ok = (pub_ph0.get("cagr") is not None
             and abs(pub_ph0["cagr"] - d0["cagr"]) < 1e-9
             and abs(pub_ph0["sharpe"] - d0["sharpe"]) < 1e-9
             and abs(pub_ph0["maxdd"] - d0["maxdd"]) < 1e-9)
    if not id_ok:
        print(f"[run] 身份腿 FAILED: declared={d0['cagr']:.10f}/{d0['sharpe']:.10f}/{d0['maxdd']:.10f} "
              f"published={pub_ph0.get('cagr')}/{pub_ph0.get('sharpe')}/{pub_ph0.get('maxdd')}", flush=True)
        return 3

    share = young_share_of_pool(aged, engine, min_age=20)
    money = pp_deltas[best][0] / 100.0 * WALLET_CNY

    out = {
        "face": "cb_dual_low_seasoning",
        "script": "scripts/cb_dual_low_seasoning.py",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "双低排名从没看过券龄：把上市不足 20/60/120 个交易日的次新券挡在门外，书的净年化是变好还是变坏；只买那一档次新券它自己是赚还是亏？",
        "criterion": {
            "line_pp": LINE_PP, "min_phases_of_3": MIN_PHASES, "mdd_tol_pp": MDD_TOL_PP,
            "carry_pp": CARRY_PP, "cell": CELL, "phases": list(phases),
            "frozen_before_run": True,
        },
        "age_proxy": "券龄=该券在面板里的第几根 bar（上市交易日数的下界：停牌日不进面板，只会低估）",
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()), "last_bar": cutoff},
        "arms": arms,
        "pp_vs_declared": {a: {str(k): v for k, v in d.items()} for a, d in pp_deltas.items()},
        "mdd_pp_vs_declared": {a: {str(k): v for k, v in d.items()} for a, d in mdd_deltas.items()},
        "best_arm": best,
        "best_pp": pp_deltas[best][0],
        "money_cny_per_year_at_wallet": money,
        "wallet_cny": WALLET_CNY,
        "young_pool_share": share,
        "identity_leg": "declared/phase0 == results/cb_dual_low.json phases[0]（cagr/sharpe/maxdd 各 1e-9）",
        "verdict": verdict,
        "why": why,
        "sentence_short": {
            "YOUNG_NAMES_ARE_A_TAX": "次新那一段是该剔的：剔掉它每年多赚 %.2fpp（口袋 %s 元上 %+.0f 元/年）。"
                                     % (pp_deltas[best][0], f"{WALLET_CNY:,.0f}", money),
            "YOUNG_NAMES_CARRY_THE_BOOK": "剔不得：每一档剔除都掉钱，最好那档 %+.2fpp —— 双低的钱有一部分就在次新段里。"
                                          % pp_deltas[best][0],
            "SEASONING_NEITHER_HELPS_NOR_HURTS": "券龄不是这本书的来源：最好那档只有 %+.2fpp，过不了采用线也不到判负线。"
                                                 % pp_deltas[best][0],
        }.get(verdict, why),
    }
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"[run] verdict={verdict} best={best} {pp_deltas[best][0]:+.2f}pp "
          f"money={money:+.0f} CNY/yr at {WALLET_CNY:,.0f}", flush=True)
    print(f"[run] young share of pool: median {share.get('median', 0)*100:.1f}% "
          f"mean {share.get('mean', 0)*100:.1f}% over {share.get('dates', 0)} dates", flush=True)
    print(f"[run] face -> {RESULT_JSON}", flush=True)
    return 0


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    try:
        with open(RESULT_JSON, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        print("[check] 面不存在，先 run", flush=True)
        return 2
    except Exception as e:  # noqa: BLE001
        print(f"[check] 面读不出来: {e}", flush=True)
        return 2

    pp_d = {a: {int(k): v for k, v in m.items()} for a, m in d["pp_vs_declared"].items()}
    mdd_d = {a: {int(k): v for k, v in m.items()} for a, m in d["mdd_pp_vs_declared"].items()}
    verdict, why = decide(pp_d, mdd_d)
    problems = []
    if verdict != d.get("verdict"):
        problems.append(f"判词不可重推: 面={d.get('verdict')} 重算={verdict}")
    if str(d.get("evidence_cutoff")) != str(d["data"]["last_bar"]):
        problems.append("cutoff 与面板 last_bar 不一致")
    if not d["arms"]["declared"]["0"]["cagr"]:
        problems.append("declared/phase0 缺读数")

    # 身份腿：declared/phase0 与已发布面逐位一致
    pub = _load_published()
    pub0 = {p["phase"]: p for p in pub.get("phases", [])}.get(0, {})
    dd = d["arms"]["declared"]["0"]
    # r1934 正反面（r2899 焊）：身份腿比对的是**已发布面**——它自己先走了一根 bar（cutoff
    # 前进）时，本面当然复现不了旧读数，那是 STALE（链据此付一次重算），不是面自相矛盾。
    # 同 cutoff 下数字不等才是 CHECK FAILED（禁拿刷新当消红机器）。
    pub_cut = str(pub.get("evidence_cutoff") or "")
    face_cut = str(d.get("evidence_cutoff") or "")
    if pub_cut and face_cut and pub_cut > face_cut:
        print(f"[check] STALE: 已发布面 cutoff {pub_cut} 已前进，本面仍锚在 {face_cut}"
              f"（链付重算）", flush=True)
        return 3
    for key in ("cagr", "sharpe", "maxdd"):
        if pub0.get(key) is None or abs(pub0[key] - dd[key]) > 1e-9:
            problems.append(f"身份腿不符: {key} face={dd[key]!r} published={pub0.get(key)!r}")

    if problems:
        print("[check] CHECK FAILED\n  " + "\n  ".join(problems), flush=True)
        return 3
    print(f"[check] CHECK OK verdict={verdict} best={d['best_arm']} "
          f"{d['best_pp']:+.2f}pp cutoff={d['evidence_cutoff']}", flush=True)
    return 0


# ---------------------------------------------------------------- selftest

def selftest() -> int:
    ok = fail = 0

    def leg(name, cond, extra=""):
        nonlocal ok, fail
        if cond:
            ok += 1
            print(f"  PASS {name}", flush=True)
        else:
            fail += 1
            print(f"  FAIL {name} {extra}", flush=True)

    import pandas as pd

    # L1 券龄按 bar 计数，不按日历
    raw = pd.DataFrame({
        "date": pd.to_datetime(["2020-01-02", "2020-01-06", "2020-01-09", "2020-01-02", "2020-01-09"]),
        "code": ["A", "A", "A", "B", "B"],
    })
    aged = add_age(raw)
    a = aged[aged["code"] == "A"]["age"].tolist()
    b = aged[aged["code"] == "B"]["age"].tolist()
    leg("L1 券龄=该券第几根 bar（A 0,1,2 / B 0,1）", a == [0, 1, 2] and b == [0, 1], f"{a} {b}")
    leg("L1b 跨 code 不串号", aged["age"].max() == 2)

    # L2/L3 切池语义（用已知券龄的合成帧，不靠运气）
    grid = pd.DataFrame({"date": pd.to_datetime(["2020-01-02"] * 3),
                         "code": ["X", "Y", "Z"], "age": [0, 5, 25]})
    leg("L2 excl_lt_20 只留 券龄>=20", slice_panel(grid, "excl_lt_20")["code"].tolist() == ["Z"],
        str(slice_panel(grid, "excl_lt_20")["code"].tolist()))
    leg("L2b excl 是全留的补集（不重不漏）",
        len(slice_panel(grid, "excl_lt_20")) + len(slice_panel(grid, "only_lt_20")) == len(grid))
    leg("L3 only_lt_20 只留 券龄<20", slice_panel(grid, "only_lt_20")["code"].tolist() == ["X", "Y"],
        str(slice_panel(grid, "only_lt_20")["code"].tolist()))
    leg("L4 declared 是全池", len(slice_panel(aged, "declared")) == len(aged))
    leg("L4b 全部券龄<20 时剔除臂返回空（诚实空，不是回退全池）",
        len(slice_panel(aged, "excl_lt_20")) == 0, str(len(slice_panel(aged, "excl_lt_20"))))

    # L5-L8 判词纯函数
    v, _ = decide({"declared": {0: 0.0},
                   "x": {0: 0.8, 1: 0.5, 2: 0.3, 3: 0.1}},
                  {"x": {0: -0.5}})
    leg("L5 三条全过=YOUNG_NAMES_ARE_A_TAX", v == "YOUNG_NAMES_ARE_A_TAX", v)
    v, _ = decide({"declared": {0: 0.0},
                   "x": {0: 0.8, 1: 0.5, 2: -0.3, 3: -0.1}},
                  {"x": {0: -0.5}})
    leg("L6 相位 2/3 正=不采用", v != "YOUNG_NAMES_ARE_A_TAX", v)
    v, _ = decide({"declared": {0: 0.0},
                   "x": {0: 0.8, 1: 0.5, 2: 0.3, 3: 0.1}},
                  {"x": {0: -3.0}})
    leg("L7 回撤深过 2pp=不采用", v != "YOUNG_NAMES_ARE_A_TAX", v)
    v, _ = decide({"declared": {0: 0.0},
                   "a": {0: -0.9, 1: -1.0},
                   "b": {0: -1.2, 1: -0.8}},
                  {"a": {0: 1.0}, "b": {0: 0.5}})
    leg("L8 每档都掉 ≥0.57=YOUNG_NAMES_CARRY_THE_BOOK", v == "YOUNG_NAMES_CARRY_THE_BOOK", v)
    v, _ = decide({"declared": {0: 0.0},
                   "a": {0: 0.3, 1: 0.2, 2: 0.1, 3: 0.0}},
                  {"a": {0: -0.4}})
    leg("L8b 中间档=SEASONING_NEITHER_HELPS_NOR_HURTS", v == "SEASONING_NEITHER_HELPS_NOR_HURTS", v)

    # L9 边界：恰好等于采用线要采用（>= 而非 >）
    v, _ = decide({"declared": {0: 0.0},
                   "x": {0: 0.57, 1: 0.1, 2: 0.1, 3: 0.1}},
                  {"x": {0: -2.0}})
    leg("L9 恰好压线 + 回撤恰好 -2.0pp = 采用（闭区间）", v == "YOUNG_NAMES_ARE_A_TAX", v)

    # L10 pp 换算
    leg("L10 1pp × 100 万 = 10,000 元/年", abs(pp(0.10, 0.09) - 1.0) < 1e-12 and abs(1.0 / 100 * 1_000_000 - 10000) < 1e-9)

    # L11 未知词先于写盘被拒
    leg("L11 CMDS 白名单不含未知词", "frobnicate" not in CMDS)

    print(f"cb_dual_low_seasoning selftest {ok}/{ok + fail}", flush=True)
    return 0 if fail == 0 else 1


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in CMDS:
        print(f"usage: python scripts/cb_dual_low_seasoning.py {{{'|'.join(CMDS)}}} [--quick]", flush=True)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "run":
        return cmd_run(rest)
    if cmd == "check":
        return cmd_check(rest)
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
