#!/usr/bin/env python3
"""cb_dual_low_age_band.py — 券龄四档各自当一本书：段 beta 与段内排名 alpha

问题（r2791，承接 r2790 的券龄闸）：r2790 量到「剔掉上市不足 120 个交易日的券，
书掉 1.90pp/年（四相位全负）」，于是那段被读成「收益源」。但 r2790 的 only_lt_20
臂（+0.58%/年）其实是「双低 top20 在薄档里装不满就跳过调仓」的产物——分母里的
空转天数把收益压扁了，不能当成「那一档自己值多少钱」。

正确问法要拆成两层：
  ① **段 beta**：把这一档的券全部等权买下（`eq`，n_hold=1 + bench=True，
     档内只要有 1 只就调仓），这一档自己赚不赚钱？
    ② **段内排名 alpha**：在同一个档里，双低排名挑 1 只（`top1`，n_hold=1，
     容量前提与 eq 完全相同）比全档等权多赚多少？挑 3 只（`top3`）与主书的
     20 只（`top20`）作为可执行性读数（薄档会装不满，avg_holds 如实携带容量事实）。
两层都按相位 0..3 跑，判「不是一条决策网格的运气」。

口径（复用 services，不重写引擎）：
  * 引擎 = scripts/cb_dual_low.py 的 `_backtest` / `_eligible` / `_load_panel`；
    券龄 = scripts/cb_dual_low_seasoning.py 的 `add_age`（同一把尺子）。
  * 判据/成本/成交/清仓规则一字不动，只改「进池的券集合」与「买几只」。
  * 交叉读数：读 results/cb_dual_low_seasoning.json 的 excl_lt_60/excl_lt_120
    增量，把「这一段对主书的贡献」与「这一段自己当一本书」并排印在一页上。

冻结判据（CRITERION，跑之前写死，看结果不改线）：
  目标档 = 60~119 交易日（r2790 量到「剔掉它掉 1.4~1.9pp」的那一段）。
    ① 段内排名 alpha = top1 全窗净 CAGR − eq 全窗净 CAGR ≥ +0.57pp/年（本司采用线）；
    ② 相位 1..3 里 ≥3 个的 alpha 为正（与 r2790 同口径）。
  判词：
    alpha 过线 且 eq < +3.0%/年（CASH_LINE，类现金线）→ BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA
    alpha 过线 且 eq ≥ +3.0%/年                      → RANK_ALPHA_IN_A_LIVE_BAND
    alpha ≤ −0.57pp                                   → RANK_HURTS_IN_THE_BAND
    其余：eq < 3.0%/年 → TARGET_BAND_IS_NEAR_CASH；否则 BAND_IS_BETA_NOT_RANK

退出码：run/check 0=正常、2=机制故障、3=身份腿不符（面不自洽，禁采用）。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_age_band.json")
SEASONING_JSON = os.path.join(ROOT, "results", "cb_dual_low_seasoning.json")
PUBLISHED = os.path.join(ROOT, "results", "cb_dual_low.json")
SPEC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-AGE-BAND.md")

CMDS = ("run", "check", "selftest")

# ---- 冻结判据（改了要重新预注册） ----
LINE_PP = 0.57            # ① 段内排名 alpha 采用线（pp/年）
MIN_PHASES = 3            # ② 相位 1..3 里至少几个 alpha 为正
CASH_LINE = 0.03          # 类现金线：段自己年化低于 3% 视为「段不赚钱」
TARGET_BAND = "60_119"
BANDS = (
    ("lt20", 0, 20),
    ("20_59", 20, 60),
    ("60_119", 60, 120),
    ("ge120", 120, None),   # None = 无上界
)
ARMS = {
    "eq": dict(n_hold=1, bench=True),   # 全档等权（档内 ≥1 只就调仓）
    "top1": dict(n_hold=1),             # 双低第一名，容量前提与 eq 相同
    "top3": dict(n_hold=3),             # 可执行性读数（薄档装不满）
    "top20": dict(n_hold=20),           # 主书的挑法；薄档装不满（avg_holds 携带容量事实）
}
PHASES = (0, 1, 2, 3)
CELL = dict(rebal=20, cost_bp=10.0)
WALLET_CNY = 1_000_000.0   # 同 r2790 转债书口袋（results/cb_union_lens.json wallet_cny）


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


# ---------------------------------------------------------------- 切档

def slice_band(aged, lo, hi):
    """按券龄左闭右开切一档；hi=None 表示无上界。"""
    m = aged["age"] >= lo
    if hi is not None:
        m &= aged["age"] < hi
    return aged[m]


def band_counts(aged, engine, step=5):
    """每档每日「过价格/实值筛的池子」里有多少只券（容量事实，不是收益）。"""
    import collections
    acc = collections.defaultdict(list)
    dates = list(aged["date"].drop_duplicates().sort_values())
    for i, d in enumerate(dates):
        if i % step:
            continue
        g = aged[aged["date"] == d]
        pool = engine._eligible(g, 80.0, 200.0, None, 130.0, 1.0)
        if len(pool) < 5:
            continue
        for name, lo, hi in BANDS:
            m = pool["age"] >= lo
            if hi is not None:
                m &= pool["age"] < hi
            acc[name].append(int(m.sum()))
    out = {}
    for name, _lo, _hi in BANDS:
        v = sorted(acc.get(name) or [])
        n = len(v)
        if not n:
            out[name] = {"dates": 0}
            continue
        out[name] = {
            "dates": n,
            "median": v[n // 2],
            "p25": v[n // 4],
            "p75": v[3 * n // 4],
            "share_days_ge1": sum(1 for x in v if x >= 1) / n,
            "share_days_ge3": sum(1 for x in v if x >= 3) / n,
            "share_days_ge20": sum(1 for x in v if x >= 20) / n,
        }
    return out


# ---------------------------------------------------------------- 判定（纯函数）

def decide(band_cagr):
    """band_cagr: {band: {arm: {phase: cagr}}}。返回 (verdict, why, alpha_pp)。"""
    t = band_cagr.get(TARGET_BAND) or {}
    eq = (t.get("eq") or {})
    top = (t.get("top1") or {})
    if 0 not in eq or 0 not in top:
        return "UNMEASURED", "目标档缺相位 0 读数", None
    eq0, top0 = float(eq[0]), float(top[0])
    alpha0 = (top0 - eq0) * 100.0
    pos = sum(1 for p in (1, 2, 3)
              if p in eq and p in top and (float(top[p]) - float(eq[p])) * 100.0 > 0)
    if alpha0 >= LINE_PP and pos >= MIN_PHASES:
        if eq0 < CASH_LINE:
            return ("BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA",
                    f"这一段自己等权 {eq0*100:+.2f}%/年（低于类现金线 {CASH_LINE*100:.1f}%），"
                    f"但档内双低第一名 {top0*100:+.2f}%/年，alpha {alpha0:+.2f}pp、相位 {pos}/3 为正"
                    f" —— 钱在排名里，不在段里", alpha0)
        return ("RANK_ALPHA_IN_A_LIVE_BAND",
                f"这一段自己就赚 {eq0*100:+.2f}%/年，档内排名再添 {alpha0:+.2f}pp"
                f"（相位 {pos}/3 为正）—— 段是活的，排名是加的", alpha0)
    if alpha0 <= -LINE_PP:
        return ("RANK_HURTS_IN_THE_BAND",
                f"档内双低第一名比全档等权少 {abs(alpha0):.2f}pp（{top0*100:+.2f}% vs {eq0*100:+.2f}%）"
                f" —— 这一段里排名是负贡献", alpha0)
    if eq0 < CASH_LINE:
        return ("TARGET_BAND_IS_NEAR_CASH",
                f"这一段自己只有 {eq0*100:+.2f}%/年，排名也没造出 {LINE_PP:.2f}pp 的差"
                f"（alpha {alpha0:+.2f}pp）—— 这一段不赚钱，排名也救不了", alpha0)
    return ("BAND_IS_BETA_NOT_RANK",
            f"这一段自己 {eq0*100:+.2f}%/年，但档内排名只造出 {alpha0:+.2f}pp"
            f"（相位 {pos}/3）—— 钱是段给的，不是排名给的", alpha0)


def pp(a, b):
    return (a - b) * 100.0


# ---------------------------------------------------------------- run

def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cmd_run(args) -> int:
    import cb_dual_low as engine
    from cb_dual_low_seasoning import add_age

    quick = "--quick" in args
    phases = (0,) if quick else PHASES
    panel = engine._load_panel()
    aged = add_age(panel)
    cutoff = str(panel["date"].max().date())

    bands = {}
    for name, lo, hi in BANDS:
        sub = slice_band(aged, lo, hi)
        arms = {}
        for arm, kw in ARMS.items():
            per_phase = {}
            for ph in phases:
                m, _eq, _dt = engine._backtest(sub, phase=ph, **CELL, **kw)
                per_phase[str(ph)] = {
                    "cagr": float(m["cagr"]), "sharpe": float(m["sharpe"]),
                    "maxdd": float(m["maxdd"]), "vol": float(m["vol"]),
                    "annual_turnover": float(m.get("annual_turnover") or 0.0),
                    "avg_holds": float(m.get("avg_holds") or 0.0),
                    "first_bar": m["first_bar"], "last_bar": m["last_bar"],
                    "bars": int(m["bars"]),
                }
                print(f"  {name:7s} {arm:5s} phase={ph} CAGR {m['cagr']*100:7.2f}%  "
                      f"SR {m['sharpe']:6.3f}  MDD {m['maxdd']*100:8.2f}%  "
                      f"holds {m.get('avg_holds', 0):5.1f}", flush=True)
            arms[arm] = per_phase
        bands[name] = {"lo": lo, "hi": hi, "rows": int(len(sub)),
                       "codes": int(sub["code"].nunique()), "arms": arms}

    band_cagr = {b: {a: {int(p): v["cagr"] for p, v in arms.items()}
                     for a, arms in d["arms"].items()}
                 for b, d in bands.items()}
    if quick:
        verdict, why, alpha0 = "QUICK", "quick 模式只跑相位 0，不出判词", None
    else:
        verdict, why, alpha0 = decide(band_cagr)

    # 身份腿：全池 declared（n_hold=20, phase=0）必须逐位复现已发布 cb_dual_low.phases[0]
    m_all, _eq, _dt = engine._backtest(panel, phase=0, n_hold=20, rebal=CELL["rebal"],
                                       cost_bp=CELL["cost_bp"])
    pub = _load_json(PUBLISHED)
    pub0 = {p["phase"]: p for p in pub.get("phases", [])}.get(0, {})
    id_ok = (pub0.get("cagr") is not None
             and abs(pub0["cagr"] - m_all["cagr"]) < 1e-9
             and abs(pub0["sharpe"] - m_all["sharpe"]) < 1e-9
             and abs(pub0["maxdd"] - m_all["maxdd"]) < 1e-9)
    if not id_ok:
        print(f"[run] 身份腿 FAILED: declared={m_all['cagr']:.10f}/{m_all['sharpe']:.10f}/"
              f"{m_all['maxdd']:.10f} published={pub0.get('cagr')}/{pub0.get('sharpe')}/"
              f"{pub0.get('maxdd')}", flush=True)
        return 3

    cap = band_counts(aged, engine)
    money = (alpha0 or 0.0) / 100.0 * WALLET_CNY

    # 交叉读数：r2790 的剔除臂（这一段对主书的贡献，与「这一段自己当书」不同一件事）
    cross = {}
    try:
        s = _load_json(SEASONING_JSON)
        cross = {
            "source": "results/cb_dual_low_seasoning.json",
            "excl_lt_60_pp": {k: round(v, 4) for k, v in
                              (s.get("pp_vs_declared", {}).get("excl_lt_60") or {}).items()},
            "excl_lt_120_pp": {k: round(v, 4) for k, v in
                               (s.get("pp_vs_declared", {}).get("excl_lt_120") or {}).items()},
            "note": "剔除臂=这一段对主书的贡献（主书在那段只买 20 只）；本面=这一段自己当一本书。两件事不能相加。",
        }
    except Exception as e:  # noqa: BLE001
        cross = {"source": None, "note": f"上游面读不出：{e}"}

    out = {
        "face": "cb_dual_low_age_band",
        "script": "scripts/cb_dual_low_age_band.py",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "把转债按券龄分成 0-19 / 20-59 / 60-119 / 120+ 四档，每档自己当一本书："
                    "这一档整体（等权）赚不赚钱，档内的双低排名又能多赚多少？",
        "criterion": {
            "line_pp": LINE_PP, "min_phases": MIN_PHASES, "cash_line": CASH_LINE,
            "target_band": TARGET_BAND, "cell": CELL,
            "arms": {k: v for k, v in ARMS.items()}, "phases": list(phases),
            "frozen_before_run": True,
        },
        "age_proxy": "券龄=该券在面板里的第几根 bar（上市交易日数的下界：停牌日不进面板，只会低估）",
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()), "last_bar": cutoff},
        "bands": bands,
        "capacity": cap,
        "alpha_top1_vs_eq_pp": {b: {str(p): round(pp(d["arms"]["top1"][str(p)]["cagr"],
                                                      d["arms"]["eq"][str(p)]["cagr"]), 4)
                                    for p in phases} for b, d in bands.items()},
        "alpha_top3_vs_eq_pp": {b: {str(p): round(pp(d["arms"]["top3"][str(p)]["cagr"],
                                                      d["arms"]["eq"][str(p)]["cagr"]), 4)
                                    for p in phases} for b, d in bands.items()},
        "alpha_top20_vs_eq_pp": {b: {str(p): round(pp(d["arms"]["top20"][str(p)]["cagr"],
                                                      d["arms"]["eq"][str(p)]["cagr"]), 4)
                                     for p in phases} for b, d in bands.items()},
        "target_band": TARGET_BAND,
        "target_eq_cagr": bands[TARGET_BAND]["arms"]["eq"]["0"]["cagr"],
        "target_top1_cagr": bands[TARGET_BAND]["arms"]["top1"]["0"]["cagr"],
        "target_alpha_pp": alpha0,
        "money_cny_per_year_at_wallet": money,
        "wallet_cny": WALLET_CNY,
        "identity_leg": "全池 declared/phase0 == results/cb_dual_low.json phases[0]（cagr/sharpe/maxdd 各 1e-9）",
        "identity_check": {
            "declared_phase0": {"cagr": m_all["cagr"], "sharpe": m_all["sharpe"],
                                "maxdd": m_all["maxdd"]},
            "published_phase0": {"cagr": pub0.get("cagr"), "sharpe": pub0.get("sharpe"),
                                 "maxdd": pub0.get("maxdd")},
            "match": True,
        },
        "cross_r2790": cross,
        "caveats": [
            "eq 臂（n_hold=1+bench）在档内只有 1 只券时是单券满仓，与主书 1/20 权重的风险形态不同；回撤不可直接与主书比。",
            "top3 臂在薄档会装不满 3 只（引擎跳过调仓=持有上一期），avg_holds 如实携带容量事实。",
            "券龄是上市交易日数的下界（停牌日不进面板）；本面不含退市/强赎前的最后一段之外的生存偏差修正。",
        ],
        "verdict": verdict,
        "why": why,
        "sentence_short": {
            "BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA":
                "60~119 日这一段自己等权买是亏的（%.2f%%/年），钱全在双低排名挑出来的那几只里（+%.2fpp）。"
                % (bands[TARGET_BAND]["arms"]["eq"]["0"]["cagr"] * 100, alpha0),
            "RANK_ALPHA_IN_A_LIVE_BAND":
                "60~119 日这一段自己就赚 %.2f%%/年，档内排名再添 %.2fpp。"
                % (bands[TARGET_BAND]["arms"]["eq"]["0"]["cagr"] * 100, alpha0),
            "RANK_HURTS_IN_THE_BAND":
                "60~119 日这一段里双低排名是负贡献（%.2fpp）——不要在这一段挑券。" % alpha0,
            "TARGET_BAND_IS_NEAR_CASH":
                "60~119 日这一段自己只有 %.2f%%/年，排名也没造出差额（%.2fpp）。"
                % (bands[TARGET_BAND]["arms"]["eq"]["0"]["cagr"] * 100, alpha0),
            "BAND_IS_BETA_NOT_RANK":
                "60~119 日这一段的钱是段给的（%.2f%%/年），排名只添 %.2fpp。"
                % (bands[TARGET_BAND]["arms"]["eq"]["0"]["cagr"] * 100, alpha0),
        }.get(verdict, why),
    }
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"[run] verdict={verdict} alpha={alpha0 if alpha0 is None else round(alpha0, 3)}pp "
          f"eq={bands[TARGET_BAND]['arms']['eq']['0']['cagr']*100:.2f}% "
          f"top1={bands[TARGET_BAND]['arms']['top1']['0']['cagr']*100:.2f}%", flush=True)
    print(f"[run] face -> {RESULT_JSON}", flush=True)
    return 0


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    try:
        d = _load_json(RESULT_JSON)
    except FileNotFoundError:
        print("[check] 面不存在，先 run", flush=True)
        return 2
    except Exception as e:  # noqa: BLE001
        print(f"[check] 面读不出来: {e}", flush=True)
        return 2

    band_cagr = {b: {a: {int(p): v["cagr"] for p, v in arms.items()}
                     for a, arms in bd["arms"].items()}
                 for b, bd in d["bands"].items()}
    verdict, why, alpha0 = decide(band_cagr)
    problems = []
    if verdict != d.get("verdict"):
        problems.append(f"判词不可重推: 面={d.get('verdict')} 重算={verdict}")
    if str(d.get("evidence_cutoff")) != str(d["data"]["last_bar"]):
        problems.append("cutoff 与面板 last_bar 不一致")
    if d["target_band"] != TARGET_BAND:
        problems.append(f"目标档漂移: 面={d['target_band']} 代码={TARGET_BAND}")
    if alpha0 is not None and abs(alpha0 - float(d["target_alpha_pp"])) > 1e-6:
        problems.append(f"alpha 读数不一致: 面={d['target_alpha_pp']} 重算={alpha0}")
    # 四档并集必须等于全池（不重不漏）
    tot = sum(bd["rows"] for bd in d["bands"].values())
    if tot != d["data"]["rows"]:
        problems.append(f"四档行数不守恒: 档合计 {tot} vs 全池 {d['data']['rows']}")

    # 身份腿：面内记录的 declared/phase0 与已发布面逐位一致（1e-9）
    ic = d.get("identity_check") or {}
    dd = ic.get("declared_phase0") or {}
    pp0 = ic.get("published_phase0") or {}
    pub = _load_json(PUBLISHED)
    live0 = {p["phase"]: p for p in pub.get("phases", [])}.get(0, {})
    for key in ("cagr", "sharpe", "maxdd"):
        if dd.get(key) is None or pp0.get(key) is None:
            problems.append(f"身份腿缺读数: {key}")
            continue
        if abs(dd[key] - pp0[key]) > 1e-9:
            problems.append(f"身份腿不符（面内自洽）: {key} {dd[key]!r} vs {pp0[key]!r}")
        if live0.get(key) is None or abs(dd[key] - live0[key]) > 1e-9:
            problems.append(f"身份腿不符（对已发布面）: {key} {dd[key]!r} vs {live0.get(key)!r}")
    if not ic.get("match"):
        problems.append("身份腿 match 旗标非真")

    # 跨面恒等腿（r2790 面同尺证明）：ge120.top20 必须逐位等于 excl_lt_120，
    # lt20.top20 必须逐位等于 only_lt_20（切片定义等价）。cutoff 不同=不可比，
    # 只喊 STALE 不判失败（r1934 族）。
    try:
        s = _load_json(SEASONING_JSON)
        if str(s.get("evidence_cutoff")) != str(d.get("evidence_cutoff")):
            print(f"[check] STALE upstream: seasoning cutoff {s.get('evidence_cutoff')} "
                  f"vs {d.get('evidence_cutoff')} — 跨面恒等跳过", flush=True)
        else:
            for ph in ("0", "1", "2", "3"):
                pairs = (
                    ("ge120.top20", d["bands"]["ge120"]["arms"]["top20"][ph]["cagr"],
                     "excl_lt_120", s["arms"]["excl_lt_120"][ph]["cagr"]),
                    ("lt20.top20", d["bands"]["lt20"]["arms"]["top20"][ph]["cagr"],
                     "only_lt_20", s["arms"]["only_lt_20"][ph]["cagr"]),
                )
                for name_a, va, name_b, vb in pairs:
                    if abs(va - vb) > 1e-12:
                        problems.append(f"跨面恒等破: phase {ph} {name_a} {va!r} vs {name_b} {vb!r}")
    except FileNotFoundError:
        problems.append("上游面 results/cb_dual_low_seasoning.json 缺失，跨面恒等不能验")
    except Exception as e:  # noqa: BLE001
        problems.append(f"跨面恒等腿读面失败: {e}")

    if problems:
        print("[check] CHECK FAILED\n  " + "\n  ".join(problems), flush=True)
        return 3
    print(f"[check] CHECK OK verdict={verdict} alpha={alpha0:+.2f}pp "
          f"cutoff={d['evidence_cutoff']}", flush=True)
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

    # L1 切档边界：左闭右开，60 属于 60_119，120 属于 ge120
    grid = pd.DataFrame({"date": pd.to_datetime(["2020-01-02"] * 6),
                         "code": list("ABCDEF"), "age": [0, 19, 20, 59, 60, 120]})
    leg("L1 lt20 = age 0..19", slice_band(grid, 0, 20)["code"].tolist() == ["A", "B"])
    leg("L1b 20_59 = age 20..59", slice_band(grid, 20, 60)["code"].tolist() == ["C", "D"])
    leg("L1c 60_119 = age 60..119", slice_band(grid, 60, 120)["code"].tolist() == ["E"])
    leg("L1d ge120 = age>=120", slice_band(grid, 120, None)["code"].tolist() == ["F"])

    # L2 四档并集 = 全池（不重不漏）
    union = pd.concat([slice_band(grid, lo, hi) for _n, lo, hi in BANDS])
    leg("L2 四档并集不重不漏", len(union) == len(grid) and union["code"].nunique() == len(grid))

    # L3-L7 判词纯函数
    v, _w, a = decide({"60_119": {"eq": {0: -0.009, 1: -0.02, 2: 0.01, 3: -0.005},
                                  "top1": {0: 0.040, 1: 0.03, 2: 0.05, 3: 0.02}}})
    leg("L3 负 beta + 排名 alpha = BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA",
        v == "BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA" and abs(a - 4.9) < 1e-9, f"{v} {a}")

    v, _w, a = decide({"60_119": {"eq": {0: 0.06, 1: 0.05, 2: 0.07, 3: 0.06},
                                  "top1": {0: 0.08, 1: 0.07, 2: 0.09, 3: 0.08}}})
    leg("L4 活段 + alpha = RANK_ALPHA_IN_A_LIVE_BAND", v == "RANK_ALPHA_IN_A_LIVE_BAND", v)

    v, _w, a = decide({"60_119": {"eq": {0: 0.06, 1: 0.05, 2: 0.07, 3: 0.06},
                                  "top1": {0: 0.03, 1: 0.02, 2: 0.04, 3: 0.03}}})
    leg("L5 排名负贡献 = RANK_HURTS_IN_THE_BAND", v == "RANK_HURTS_IN_THE_BAND", v)

    v, _w, a = decide({"60_119": {"eq": {0: 0.01, 1: 0.0, 2: 0.02, 3: 0.01},
                                  "top1": {0: 0.015, 1: 0.005, 2: 0.025, 3: 0.015}}})
    leg("L6 段近现金且无 alpha = TARGET_BAND_IS_NEAR_CASH", v == "TARGET_BAND_IS_NEAR_CASH", v)

    v, _w, a = decide({"60_119": {"eq": {0: 0.06, 1: 0.05, 2: 0.07, 3: 0.06},
                                  "top1": {0: 0.062, 1: 0.052, 2: 0.072, 3: 0.062}}})
    leg("L7 段活着但排名无差 = BAND_IS_BETA_NOT_RANK", v == "BAND_IS_BETA_NOT_RANK", v)

    # L8 相位不足不算 alpha（相位 1..3 只有 2 个为正）
    v, _w, a = decide({"60_119": {"eq": {0: -0.01, 1: 0.02, 2: 0.02, 3: 0.02},
                                  "top1": {0: 0.05, 1: 0.001, 2: 0.001, 3: 0.001}}})
    leg("L8 相位 0 过线但相位 1..3 仅 0/3 正 = 不判 alpha",
        v not in ("BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA", "RANK_ALPHA_IN_A_LIVE_BAND"), v)

    # L9 边界：恰好压线（>= 采用）
    v, _w, a = decide({"60_119": {"eq": {0: 0.0, 1: 0.0, 2: 0.0, 3: 0.0},
                                  "top1": {0: 0.0057, 1: 0.001, 2: 0.001, 3: 0.001}}})
    leg("L9 恰好 +0.57pp 且相位 3/3 正 = 采用", v == "BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA", v)

    # L10 缺相位 0 = UNMEASURED（不猜）
    v, _w, a = decide({"60_119": {"eq": {1: 0.0}, "top1": {1: 0.0}}})
    leg("L10 缺相位 0 = UNMEASURED", v == "UNMEASURED", v)

    # L11 pp 换算
    leg("L11 1pp × 100 万 = 10,000 元/年",
        abs(pp(0.10, 0.09) - 1.0) < 1e-12 and abs(1.0 / 100 * 1_000_000 - 10000) < 1e-9)

    # L12 CMDS 白名单不含未知词（r2782 判例）
    leg("L12 CMDS 白名单不含未知词", "frobnicate" not in CMDS)

    print(f"cb_dual_low_age_band selftest {ok}/{ok + fail}", flush=True)
    return 0 if fail == 0 else 1


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in CMDS:
        print(f"usage: python scripts/cb_dual_low_age_band.py {{{'|'.join(CMDS)}}} [--quick]",
              flush=True)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "run":
        return cmd_run(rest)
    if cmd == "check":
        return cmd_check(rest)
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
