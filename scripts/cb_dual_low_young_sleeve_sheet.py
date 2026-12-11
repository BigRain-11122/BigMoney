# -*- coding: utf-8 -*-
"""次新袖套的上线就绪单：这张单子今天能不能真的下出去？

来源：r2793 把年龄上限选到 60 日（中位 8 只、相位 0 9.87%），r2795 给了风控条款
（回撤比违约早顶住 2.4 倍）。两面都是「这本书在引擎里长什么样」，没有一面回答
运算符真正要问的三件事：

  ① 今天这一格**到底有没有 8 只**？薄池时引擎的 top8 臂会**跳过整个调仓**
     （r2793 已量到中位池 8 只、p25 只有 3 只），所以「有这本书」不等于「今天有单」；
  ② 一手是 10 张 = 1000 元面值，整手约束下**最小的钱包**是多少？小账户会不会
     连一只手都凑不齐 8 个名字？
  ③ 反过来，钱包能开多大？等权 2% 参与率下最紧那只名字定整本书的上限——
     与 r2793/r2795 同一把尺子（口袋 = k × min_i(参与率 × 规模亿 × 价/100)）。

本面不改判据、不重跑引擎：它只把已发布的两面当**上游**（年龄上限从阶梯面读，
规模从 cb_bond_list 读），在面板尾 bar 上把上面三问答出来，并给出
**换手单**（与 20 bar 前那一格相比，卖谁、买谁）。

判据（运行前冻结；判词只看三件实测事实）：
  - k = 尾 bar 合格池只数（价格 80~200、非深度实值、券龄 < 上限）；
  - lo = 8 个名字各买 1 手所需的最小钱包（元）；
  - hi = 等权 2% 参与率下这本书的口袋上限（元）；
  - k < 8                      → THIN_POOL_NO_TRADE（按被回测过的规则，本轮不出单）；
  - k ≥ 8 且 lo > hi            → NO_WALLET_FITS（两个门之间没有可行钱包）；
  - 其余                        → EXECUTABLE_IN_WALLET_BAND（可执行钱包带 [lo, hi]）。

退出码：run/check 0=正常、2=机制故障、3=上游面过期/不符或面过期（STALE，禁采用）。

用法：python scripts/cb_dual_low_young_sleeve_sheet.py run|check|selftest
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_sheet.json")
LADDER_JSON = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_ladder.json")
PUBLISHED = os.path.join(ROOT, "results", "cb_dual_low.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-YOUNG-SLEEVE-SHEET.md")
BOND_LIST = os.path.join(ROOT, "data", "cb_bond_list.json")

CMDS = ("run", "check", "selftest")

# ---- 冻结规格（改了要重新预注册） ----
N_HOLD = 8                     # 分权下限 / top8 槽位（r2793 冻结）
CYCLE = 20                     # 调仓周期（bar），与 r2793 同一格子
PARTICIPATION = 0.02           # 参与率（同 r2793/r2795 口袋尺）
BAND = (80.0, 200.0)           # 主书价格带
ITM = (130.0, 1.0)             # 深度实值剔除（强赎高危）
PREMIUM_FILL = 50.0            # 溢价缺失时的评分填充（引擎逐字同源）
FACE_VALUE_PER_LOT = 10 * 100.0  # 1 手 = 10 张 × 100 元面值
REF_WALLET = 1_000_000.0
WALLET_GRID = (10_000.0, 20_000.0, 50_000.0, 100_000.0, 500_000.0,
               1_000_000.0, 5_000_000.0, 20_000_000.0, 50_000_000.0)
CENSUS_CYCLES = 24             # 薄池普查窗（24 个 20 bar 周期 ≈ 两年）
EXPECTED_LADDER_VERDICT = "DIVERSIFICATION_IS_CHEAP"


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 纯函数

def score_of(pool):
    """双低评分 = 收盘价 + 转股溢价率（百分点），与引擎 nsmallest 的列逐字同源。"""
    return pool["close"] + pool["conv_premium"].fillna(PREMIUM_FILL)


def pick_top(pool, n=N_HOLD):
    """按评分升序取前 n 个代码；同分按代码定序（可复现，禁集合顺序）。"""
    s = pool.assign(score=score_of(pool))
    s = s.sort_values(["score", "code"], kind="mergesort")
    return list(s.head(n)["code"])


def lot_cny(close):
    """一手成本（元）：期货式按面值报的转债价 × 10 张。"""
    return float(close) * FACE_VALUE_PER_LOT / 100.0


def lots_for(notional_cny, close):
    """整手可买手数（向下取整；不够一手 = 0）。"""
    unit = lot_cny(close)
    if unit <= 0:
        return 0
    return int(float(notional_cny) // unit + 1e-9)


def participation(notional_cny, size_yi, close):
    """参与率 = 名义市值 ÷ (发行规模面值 × 价/100)。与 r2793 口袋尺同一把尺子。"""
    if size_yi is None or size_yi <= 0:
        return None
    traded = float(size_yi) * 1e8 * float(close) / 100.0
    return float(notional_cny) / traded


def pocket_cny(picks, sizes, participation_rate=PARTICIPATION):
    """等权口袋上限（元）= k × min_i(参与率 × 规模亿 × 价/100 × 1e8)。

    缺规模 → None（不静默缩水，r1311 族）。
    """
    caps = []
    for row in picks:
        s = (sizes.get(str(row["code"])) or {}).get("issue_size_yi")
        if s is None:
            return None
        caps.append(participation_rate * float(s) * 1e8 * float(row["close"]) / 100.0)
    return float(len(caps)) * min(caps) if caps else None


def lot_floor_cny(picks):
    """8 个名字**各含一手**所需的最小钱包（元）。

    等权语义下每名分到 W/k，要每名都买得进一手，必须 W/k ≥ 最贵那只的一手成本
    —— 所以地板 = k × max_i(手成本)，不是 Σ 手成本（r2796 自捕：后者会低估地板，
    在 W=Σ 时每名只分到均价，最贵的几只仍是 0 手）。
    """
    if not picks:
        return 0.0
    return float(len(picks)) * max(lot_cny(r["close"]) for r in picks)


def decide(k, lo, hi):
    """判词只看三件实测事实（见模块 docstring 的冻结判据）。"""
    if k < N_HOLD:
        return "THIN_POOL_NO_TRADE", {"k": k}
    if hi is None:
        return "UNMEASURED", {"k": k, "why": "口袋上限缺规模读数"}
    if lo > hi:
        return "NO_WALLET_FITS", {"k": k, "lot_floor_cny": lo, "pocket_cny": hi}
    return "EXECUTABLE_IN_WALLET_BAND", {"k": k, "lot_floor_cny": lo, "pocket_cny": hi}


def sheet_at(picks, wallet):
    """按等权把钱分下去，逐名取整手；返回行表与残留现金。"""
    k = len(picks)
    per = float(wallet) / k if k else 0.0
    rows, invested = [], 0.0
    for r in picks:
        lots = lots_for(per, r["close"])
        cny = lots * lot_cny(r["close"])
        invested += cny
        rows.append({
            "code": str(r["code"]), "name": r.get("name"),
            "close": float(r["close"]), "lots": lots,
            "cny": cny, "notional_target_cny": per,
            "participation": participation(cny, r.get("issue_size_yi"), r["close"]),
        })
    return {"wallet_cny": float(wallet), "per_name_cny": per, "rows": rows,
            "invested_cny": invested, "cash_left_cny": float(wallet) - invested,
            "cash_drag_pct": (float(wallet) - invested) / float(wallet) if wallet else None,
            "all_names_have_a_lot": all(x["lots"] > 0 for x in rows)}


def rotate(now_codes, prev_codes):
    """换手单：与上一格相比谁留下、谁新进、谁出局（保持评分序）。"""
    now, prev = list(now_codes), list(prev_codes)
    kept = [c for c in now if c in set(prev)]
    added = [c for c in now if c not in set(prev)]
    dropped = [c for c in prev if c not in set(now)]
    return {"kept": kept, "added": added, "dropped": dropped,
            "n_kept": len(kept), "n_added": len(added), "n_dropped": len(dropped)}


def census_ks(ks, min_names=N_HOLD):
    """薄池普查：k 序列里有多少格够 8 只。"""
    ks = [int(x) for x in ks]
    if not ks:
        return {"n": 0, "share_ge_min": None, "min": None, "median": None}
    s = sorted(ks)
    return {"n": len(ks), "share_ge_min": sum(1 for x in s if x >= min_names) / len(s),
            "min": s[0], "median": s[len(s) // 2], "ks": ks}


def read_ceiling(face):
    """年龄上限只从已发布的阶梯面读（禁在本脚本里再写死一个数）。"""
    d = face.get("detail") or {}
    return d.get("cstar")


# ---------------------------------------------------------------- run

def _pool_on(panel, aged, day, ceiling, sizes):
    import cb_dual_low as engine
    day_df = panel[panel["date"] == day]
    if day_df.empty:
        return []
    el = engine._eligible(day_df, BAND[0], BAND[1], None, ITM[0], ITM[1])
    today = aged[aged["date"] == day]
    age_map = dict(zip(today["code"].astype(str), today["age"]))
    young = {c for c, a in age_map.items() if a < ceiling}
    el = el[el["code"].isin(young)]
    el = el.assign(score=score_of(el)).sort_values(["score", "code"], kind="mergesort")
    out = []
    for r in el.itertuples():
        out.append({"code": str(r.code), "name": getattr(r, "name", None),
                    "close": float(r.close),
                    "conv_premium": (None if r.conv_premium != r.conv_premium
                                     else float(r.conv_premium)),
                    "age": int(age_map[str(r.code)]),
                    "score": float(r.score),
                    "issue_size_yi": (sizes.get(str(r.code)) or {}).get("issue_size_yi")})
    return out


def cmd_run(args) -> int:
    import cb_dual_low as engine
    from cb_dual_low_seasoning import add_age
    from cb_issue_size_capacity import load_sizes

    panel = engine._load_panel()
    aged = add_age(panel)
    cutoff = str(panel["date"].max().date())
    dates = list(panel["date"].drop_duplicates().sort_values())

    # 上游 1：阶梯面（年龄上限的唯一来源）
    if not os.path.exists(LADDER_JSON):
        print("[run] 上游阶梯面不存在，先跑 r2793", flush=True)
        return 3
    ladder = _load_json(LADDER_JSON)
    if ladder.get("evidence_cutoff") != cutoff:
        print(f"[run] STALE: 阶梯面停在 {ladder.get('evidence_cutoff')}，面板已到 {cutoff}",
              flush=True)
        return 3
    if ladder.get("verdict") != EXPECTED_LADDER_VERDICT:
        print(f"[run] 上游判词不是 {EXPECTED_LADDER_VERDICT}（{ladder.get('verdict')}），"
              f"没有选定的年龄上限", flush=True)
        return 3
    ceiling = read_ceiling(ladder)
    if ceiling is None:
        print("[run] 上游面缺 detail.cstar", flush=True)
        return 3

    # 身份腿：全池 declared 相位 0 必须逐位复现已发布主书
    m_all, _eq, _dt = engine._backtest(panel, phase=0, n_hold=20, rebal=CYCLE, cost_bp=10.0)
    pub0 = {p["phase"]: p for p in _load_json(PUBLISHED).get("phases", [])}.get(0, {})
    if not (pub0.get("cagr") is not None
            and abs(pub0["cagr"] - m_all["cagr"]) < 1e-9
            and abs(pub0["sharpe"] - m_all["sharpe"]) < 1e-9
            and abs(pub0["maxdd"] - m_all["maxdd"]) < 1e-9):
        print("[run] 身份腿 FAILED（全池 declared 对已发布面不符）", flush=True)
        return 3

    sizes = load_sizes(BOND_LIST)
    pool = _pool_on(panel, aged, dates[-1], ceiling, sizes)
    picks = pool[:N_HOLD]
    k = len(pool)

    lo = lot_floor_cny(picks) if picks else None
    hi = pocket_cny(picks, sizes) if picks else None
    verdict, detail = decide(k, lo, hi)
    detail.update({"lot_floor_cny": lo, "pocket_cny": hi,
                   "band_cny": ([lo, hi] if (lo is not None and hi is not None) else None)})

    grid = [sheet_at(picks, w) for w in WALLET_GRID] if picks else []
    ref = sheet_at(picks, REF_WALLET) if picks else None

    # 换手单：上一格（20 bar 前）
    prev_day = dates[-1 - CYCLE] if len(dates) > CYCLE else None
    prev_pool = _pool_on(panel, aged, prev_day, ceiling, sizes) if prev_day is not None else []
    prev_picks = prev_pool[:N_HOLD]
    rot = rotate([p["code"] for p in picks], [p["code"] for p in prev_picks])
    rot.update({"now_day": cutoff,
                "prev_day": (str(prev_day.date()) if prev_day is not None else None),
                "now_codes": [p["code"] for p in picks],
                "prev_codes": [p["code"] for p in prev_picks],
                "added_names": {c: next((p.get("name") for p in picks if p["code"] == c), None)
                                for c in rot["added"]},
                "dropped_names": {p["code"]: p.get("name") for p in prev_picks
                                  if p["code"] in set(rot["dropped"])}})

    # 薄池普查：近 CENSUS_CYCLES 个周期，每 CYCLE bar 采样一格
    ks = []
    for j in range(CENSUS_CYCLES):
        i = len(dates) - 1 - j * CYCLE
        if i < 0:
            break
        ks.append(len(_pool_on(panel, aged, dates[i], ceiling, sizes)))
    cen = census_ks(ks)

    out = {
        "face": "cb_dual_low_young_sleeve_sheet",
        "script": "scripts/cb_dual_low_young_sleeve_sheet.py",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "次新袖套（券龄<上限、top8、20 bar 调仓）在今天这一格能不能真的下出去——"
                    "有没有 8 只、最小钱包多少、最大钱包多少、与上一格换谁？",
        "criterion": {
            "n_hold": N_HOLD, "cycle_bars": CYCLE, "participation": PARTICIPATION,
            "band": list(BAND), "itm": list(ITM), "ref_wallet_cny": REF_WALLET,
            "wallet_grid_cny": list(WALLET_GRID),
            "lot": "1 手 = 10 张 × 100 元面值；手数 = floor(每名名义 / (价×10))",
            "lot_floor": "lo = k × max_i(一手成本)（等权下每名只分到 W/k；Σ 一手会低估地板）",
            "pocket": "hi = k × min_i(参与率 × 规模亿 × 价/100 × 1e8)（与 r2793/r2795 同尺）",
            "verdicts": ["THIN_POOL_NO_TRADE", "NO_WALLET_FITS", "EXECUTABLE_IN_WALLET_BAND"],
            "frozen_before_run": True,
        },
        "upstream": {
            "ladder_face": "results/cb_dual_low_young_sleeve_ladder.json",
            "ladder_verdict": ladder.get("verdict"),
            "ceiling_days": ceiling,
            "ceiling_source": "ladder.detail.cstar（禁在本脚本里写死）",
            "size_source": "data/cb_bond_list.json issue_size（固定事实）",
        },
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()), "last_bar": cutoff,
                 "pool_k": k},
        "picks": picks,
        "verdict": verdict,
        "detail": detail,
        "wallet_grid": grid,
        "reference_sheet": ref,
        "rotation": rot,
        "thin_pool_census": cen,
        "identity_leg": {"declared_phase0": {"cagr": m_all["cagr"], "sharpe": m_all["sharpe"],
                                             "maxdd": m_all["maxdd"]},
                         "published_phase0": pub0, "match": True},
        "caveats": [
            "本面是研究态决策单，不是委托：不写注册件、不碰纸盘账户、不改引擎。",
            "成交价用尾 bar 收盘做名义估算；真实下单是下一交易日，价格会变（票面只给手数与门限）。",
            "券龄=面板内 bar 数（上市交易日下界），口子比现实更宽；薄池跳过调仓是被回测过的规则，"
            "本面不给「装不满也照样买」的替代打法（那会是与回测不同的书）。",
            "参与率用发行规模×价/100 作成交额代理（同 r2793 口径），不是当日成交额；"
            "转债 T+0、无涨跌停之外的流动性还受盘口深度约束。",
            "限价/滑点未建模：价差按 0 计，实际成本高于面内读数。",
            "薄池普查窗=近 24 个 20 bar 周期（同期采样）；r2793 阶梯面是全史每 5 日采样，"
            "两个中位数不是同一批格子，不能互相当校验。",
        ],
    }

    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    _write_md(out, DOC_MD)

    print(f"[run] {verdict}: k={k} lo={lo} hi={hi} ceiling={ceiling} "
          f"rot=+{rot['n_added']}/-{rot['n_dropped']}", flush=True)
    print(f"[run] -> {os.path.relpath(RESULT_JSON, ROOT)} / {os.path.relpath(DOC_MD, ROOT)}",
          flush=True)
    return 0


def _cn(x):
    return "—" if x is None else f"{x:,.0f}"


def _write_md(out, path):
    L = []
    d = out["detail"]
    L.append("# 次新袖套的上线就绪单：这一格能不能真的下出去\n")
    L.append(f"证据截止 `{out['evidence_cutoff']}`　生成 `{out['generated']}`　"
             f"年龄上限 age<{out['upstream']['ceiling_days']}（取自阶梯面）\n")
    L.append("## 一句话\n")
    if out["verdict"] == "EXECUTABLE_IN_WALLET_BAND":
        L.append(f"**能下**：今天合格池 **{d['k']}** 只（top8 够装），可执行钱包带 "
                 f"**{_cn(d['lot_floor_cny'])} ~ {_cn(d['pocket_cny'])} 元**——"
                 f"下限是「8 个名字各买一手」的硬地板，上限是 2% 参与率下最紧那只名字定的帽子。\n")
    elif out["verdict"] == "THIN_POOL_NO_TRADE":
        L.append(f"**今天的单出不来**：合格池只有 **{d['k']}** 只，不够 {N_HOLD} 个槽位；"
                 f"按被回测过的规则（薄池跳过调仓）本轮不出单，下面给的是观察名单。\n")
    elif out["verdict"] == "NO_WALLET_FITS":
        L.append(f"**没有可行钱包**：8 个名字各一手要 {_cn(d['lot_floor_cny'])} 元，"
                 f"而 2% 参与率只允许 {_cn(d['pocket_cny'])} 元——两个门之间是空的。\n")
    else:
        L.append(f"**量不出来**：{d.get('why')}\n")

    L.append(f"## 今日票面（{out['evidence_cutoff']} 收盘，下一交易日按此手数下单）\n")
    L.append("| # | 代码 | 名称 | 收盘 | 转股溢价% | 券龄(bar) | 双低分 | 1 手成本(元) | 参考钱包手数 | 参与率@参考 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    ref_rows = {r["code"]: r for r in ((out.get("reference_sheet") or {}).get("rows") or [])}
    for i, p in enumerate(out["picks"], 1):
        rr = ref_rows.get(p["code"], {})
        part = rr.get("participation")
        prem = "—" if p["conv_premium"] is None else f"{p['conv_premium']:.2f}"
        part_s = "—" if part is None else f"{part*100:.3f}%"
        L.append(f"| {i} | {p['code']} | {p['name'] or '—'} | {p['close']:.3f} | "
                 f"{prem} | {p['age']} | {p['score']:.2f} | {lot_cny(p['close']):,.0f} | "
                 f"{rr.get('lots', 0)} | {part_s} |")
    if out["picks"]:
        L.append("")
        if out["reference_sheet"]:
            rs = out["reference_sheet"]
            L.append(f"参考钱包 **{_cn(rs['wallet_cny'])} 元**：每名目标 {_cn(rs['per_name_cny'])} 元，"
                     f"实投 **{_cn(rs['invested_cny'])} 元**，整手残留现金 **{_cn(rs['cash_left_cny'])} 元**"
                     f"（{rs['cash_left_cny']/rs['wallet_cny']*100:.1f}%）。\n")

    L.append("## 钱包网格（等权、整手向下取整）\n")
    L.append("| 钱包(元) | 每名目标(元) | 手数(最少~最多) | 实投(元) | 残留现金 | 现金拖累 | 每名都有 1 手 | 最大参与率 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for g in out["wallet_grid"]:
        lots = [r["lots"] for r in g["rows"]]
        parts = [r["participation"] for r in g["rows"] if r["participation"] is not None]
        L.append(f"| {_cn(g['wallet_cny'])} | {_cn(g['per_name_cny'])} | "
                 f"{min(lots) if lots else 0}~{max(lots) if lots else 0} | "
                 f"{_cn(g['invested_cny'])} | {_cn(g['cash_left_cny'])} | "
                 f"{(g.get('cash_drag_pct') or 0)*100:.1f}% | "
                 f"{'是' if g['all_names_have_a_lot'] else '**否**'} | "
                 f"{'—' if not parts else f'{max(parts)*100:.3f}%'} |")
    L.append("")
    drag = {int(g["wallet_cny"]): g for g in out["wallet_grid"] if g.get("cash_drag_pct") is not None}
    if out["picks"] and drag:
        pts = [(w, drag[w]["cash_drag_pct"], drag[w]["all_names_have_a_lot"])
               for w in (10_000, 20_000, 50_000, 100_000) if w in drag]
        if pts:
            body = "；".join(
                (f"{_cn(w)} 元 每名一手、留 {p*100:.1f}% 现金" if ok else
                 f"{_cn(w)} 元 只买得进 {sum(1 for r in drag[w]['rows'] if r['lots'] > 0)} 只、"
                 f"留 {p*100:.1f}% 现金")
                for w, p, ok in pts)
            L.append(f"**整手取整自己是一道门**：{body}。"
                     f"地板 {_cn(out['detail']['lot_floor_cny'])} 元才是「每名各一手」的下限；"
                     f"小账户读这本书，先看这条再谈年化。\n")

    r = out["rotation"]
    L.append("## 换手单（与 20 bar 前那一格相比）\n")
    L.append(f"`{r['prev_day']}` → `{r['now_day']}`：留下 **{r['n_kept']}** / "
             f"新进 **{r['n_added']}** / 出局 **{r['n_dropped']}**\n")
    if r["added"]:
        L.append("- 买：" + "、".join(f"{c}({r['added_names'].get(c) or '—'})" for c in r["added"]))
    if r["dropped"]:
        L.append("- 卖：" + "、".join(f"{c}({r['dropped_names'].get(c) or '—'})" for c in r["dropped"]))
    if not r["added"] and not r["dropped"]:
        L.append("- 这一格没有换手。")
    L.append("")

    cen = out["thin_pool_census"]
    L.append("## 薄池普查（近 %d 个 20 bar 周期，同期采样）\n" % cen.get("n", 0))
    if cen.get("n"):
        L.append(f"近 {cen['n']} 格：最少 **{cen['min']}** 只、中位 **{cen['median']}** 只、"
                 f"够 8 只的占 **{cen['share_ge_min']*100:.0f}%**；逐格 k = "
                 + "、".join(str(x) for x in cen["ks"]) + "\n")
        thin = [i for i, x in enumerate(cen["ks"]) if x < N_HOLD]
        if thin:
            L.append(f"其中 **{len(thin)}** 格是薄池（k<{N_HOLD}）→ 按被回测过的规则那些周期不出单。"
                     f"这就是「书上一直在跑」与「单子天天有」之间的差额。\n")
    else:
        L.append("窗内没有可采样的格。\n")

    L.append("## 硬边界\n")
    for c in out["caveats"]:
        L.append(f"- {c}")
    L.append("")
    L.append("## 身份腿\n")
    L.append("全池 declared / 相位 0 对已发布 `results/cb_dual_low.json` phases[0] 三列 1e-9 内；"
             "年龄上限只从 `results/cb_dual_low_young_sleeve_ladder.json` 的 `detail.cstar` 读；"
             "`check` 每次重跑身份腿、票面重推与判词重推。\n")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    import cb_dual_low as engine
    from cb_dual_low_seasoning import add_age
    from cb_issue_size_capacity import load_sizes

    if not os.path.exists(RESULT_JSON):
        print("[check] 面不存在，先 run", flush=True)
        return 3
    face = _load_json(RESULT_JSON)
    panel = engine._load_panel()
    aged = add_age(panel)
    cutoff = str(panel["date"].max().date())
    dates = list(panel["date"].drop_duplicates().sort_values())
    if face.get("evidence_cutoff") != cutoff:
        print(f"[check] STALE: 面停在 {face.get('evidence_cutoff')}，面板已到 {cutoff}", flush=True)
        return 3

    # 上游腿：阶梯面未动、上限一致
    if not os.path.exists(LADDER_JSON):
        print("[check] 上游阶梯面缺失", flush=True)
        return 3
    ladder = _load_json(LADDER_JSON)
    if ladder.get("evidence_cutoff") != cutoff:
        print(f"[check] STALE: 阶梯面停在 {ladder.get('evidence_cutoff')}", flush=True)
        return 3
    ceiling = read_ceiling(ladder)
    if ladder.get("verdict") != EXPECTED_LADDER_VERDICT or ceiling != face["upstream"]["ceiling_days"]:
        print(f"[check] 上游腿 FAILED: ladder={ladder.get('verdict')} cstar={ceiling} "
              f"face={face['upstream']['ceiling_days']}", flush=True)
        return 3

    # 身份腿：全池 declared 相位 0
    m_all, _eq, _dt = engine._backtest(panel, phase=0, n_hold=20, rebal=CYCLE, cost_bp=10.0)
    pub0 = {p["phase"]: p for p in _load_json(PUBLISHED).get("phases", [])}.get(0, {})
    if not (pub0.get("cagr") is not None and abs(pub0["cagr"] - m_all["cagr"]) < 1e-9
            and abs(pub0["sharpe"] - m_all["sharpe"]) < 1e-9
            and abs(pub0["maxdd"] - m_all["maxdd"]) < 1e-9):
        print("[check] 身份腿 FAILED（全池 declared 对已发布面不符）", flush=True)
        return 3

    sizes = load_sizes(BOND_LIST)
    pool = _pool_on(panel, aged, dates[-1], ceiling, sizes)
    picks = pool[:N_HOLD]
    if [p["code"] for p in picks] != [p["code"] for p in face["picks"]]:
        print(f"[check] 票面腿 FAILED: rederive={[p['code'] for p in picks]} "
              f"stored={[p['code'] for p in face['picks']]}", flush=True)
        return 3

    lo = lot_floor_cny(picks) if picks else None
    hi = pocket_cny(picks, sizes) if picks else None
    verdict, detail = decide(len(pool), lo, hi)
    if verdict != face["verdict"]:
        print(f"[check] 判词不可重推: stored={face['verdict']} now={verdict}", flush=True)
        return 3

    # 手数腿：参考钱包逐名重算
    ref = sheet_at(picks, REF_WALLET) if picks else None
    if ref is not None:
        stored = {r["code"]: r["lots"] for r in face["reference_sheet"]["rows"]}
        now = {r["code"]: r["lots"] for r in ref["rows"]}
        if stored != now:
            print(f"[check] 手数腿 FAILED: stored={stored} rederive={now}", flush=True)
            return 3
        if abs(ref["invested_cny"] + ref["cash_left_cny"] - REF_WALLET) > 1e-6:
            print("[check] 手数腿 FAILED：实投+残留≠钱包", flush=True)
            return 3

    # 换手腿：上一格重推
    prev_day = dates[-1 - CYCLE] if len(dates) > CYCLE else None
    if prev_day is not None:
        prev = _pool_on(panel, aged, prev_day, ceiling, sizes)[:N_HOLD]
        rot = rotate([p["code"] for p in picks], [p["code"] for p in prev])
        if (rot["kept"], rot["added"], rot["dropped"]) != (
                face["rotation"]["kept"], face["rotation"]["added"], face["rotation"]["dropped"]):
            print(f"[check] 换手腿 FAILED: rederive={rot} stored={face['rotation']}", flush=True)
            return 3

    print(f"[check] CHECK OK {verdict} k={len(pool)} lo={lo:.0f} hi={hi:.0f} "
          f"ceiling={ceiling} rot=+{face['rotation']['n_added']}/-{face['rotation']['n_dropped']}",
          flush=True)
    return 0


# ---------------------------------------------------------------- selftest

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

    # L1 评分：溢价缺失填 50（引擎逐字同源），不因 NaN 排到最前
    p = pd.DataFrame({"code": ["a", "b"], "close": [100.0, 90.0],
                      "conv_premium": [float("nan"), 10.0]})
    s = score_of(p)
    leg("L1 premium nan fills 50", abs(float(s.iloc[0]) - 150.0) < 1e-12)

    # L2 取前 n 升序 + 同分按代码定序
    p2 = pd.DataFrame({"code": ["b", "a", "c"], "close": [100.0, 100.0, 50.0],
                       "conv_premium": [10.0, 10.0, 99.0]})
    leg("L2 pick smallest", pick_top(p2, 2) == ["a", "b"])
    leg("L2b tie broken by code deterministic", pick_top(p2, 1) == ["a"])

    # L3 整手：170 元的券一手 1700 元
    leg("L3 lot cost", abs(lot_cny(170.0) - 1700.0) < 1e-9)
    leg("L3b lots floor", lots_for(3400.0, 170.0) == 2)
    leg("L3c lots partial is floor", lots_for(3399.0, 170.0) == 1)
    leg("L3d not enough for one lot", lots_for(1699.0, 170.0) == 0)

    # L4 参与率与 r2793 口袋尺同源：k=2, 规模各 10 亿, 价 100, 2% → 0.4 亿
    picks = [{"code": "a", "close": 100.0}, {"code": "b", "close": 100.0}]
    sizes = {"a": {"issue_size_yi": 10.0}, "b": {"issue_size_yi": 10.0}}
    leg("L4 pocket matches r2793 ruler", abs(pocket_cny(picks, sizes) - 0.4e8) < 1e-6)
    leg("L4b pocket missing size -> None", pocket_cny(picks, {"a": {"issue_size_yi": 10.0}}) is None)
    leg("L4c participation 2%", abs(participation(2e7, 10.0, 100.0) - 0.02) < 1e-12)

    # L5 手数地板 = k × 最贵那只的一手（不是 Σ 一手：等权下每名只分到 W/k）
    leg("L5 lot floor uses max not sum",
        abs(lot_floor_cny([{"code": "a", "close": 100.0}, {"code": "b", "close": 200.0}]) - 4000.0) < 1e-9)
    leg("L5b floor wallet buys one lot each",
        all(r["lots"] >= 1 for r in sheet_at(
            [{"code": "a", "close": 100.0}, {"code": "b", "close": 200.0}],
            lot_floor_cny([{"code": "a", "close": 100.0}, {"code": "b", "close": 200.0}]))["rows"]))
    leg("L5c sum-of-lots would not (guards the old bug)",
        not all(r["lots"] >= 1 for r in sheet_at(
            [{"code": "a", "close": 100.0}, {"code": "b", "close": 200.0}], 3000.0)["rows"]))

    # L6 判词三分支 + hi 缺失
    leg("L6 thin pool", decide(7, 2000.0, 4e7)[0] == "THIN_POOL_NO_TRADE")
    leg("L6b band ok", decide(8, 2000.0, 4e7)[0] == "EXECUTABLE_IN_WALLET_BAND")
    leg("L6c empty band", decide(8, 5e7, 4e7)[0] == "NO_WALLET_FITS")
    leg("L6d pocket missing", decide(8, 2000.0, None)[0] == "UNMEASURED")

    # L7 票面：实投 + 残留 = 钱包；名额都有手（1 万 8 名 @170 不可能）
    pk = [{"code": str(i), "close": 170.0, "name": str(i)} for i in range(8)]
    s1 = sheet_at(pk, 100_000.0)
    leg("L7 sheet conserves cash",
        abs(s1["invested_cny"] + s1["cash_left_cny"] - 100_000.0) < 1e-9)
    leg("L7b 1e5 buys 7 lots each", all(r["lots"] == 7 for r in s1["rows"]))
    s2 = sheet_at(pk, 10_000.0)
    leg("L7c 1e4 cannot buy all eight", s2["all_names_have_a_lot"] is False and
        s2["rows"][0]["lots"] == 0)

    # L8 换手单
    r = rotate(["a", "b", "c"], ["b", "c", "d"])
    leg("L8 rotation math", r["kept"] == ["b", "c"] and r["added"] == ["a"] and r["dropped"] == ["d"])

    # L9 薄池普查
    c = census_ks([16, 7, 8, 5])
    leg("L9 census share", abs(c["share_ge_min"] - 0.5) < 1e-12 and c["min"] == 5)
    leg("L9b census empty", census_ks([])["share_ge_min"] is None)

    # L10 年龄上限只认上游面
    leg("L10 ceiling from face", read_ceiling({"detail": {"cstar": 40}}) == 40)
    leg("L10b ceiling missing", read_ceiling({"detail": {}}) is None)

    # L11 冻结规格一致性
    leg("L11 grid ascends", list(WALLET_GRID) == sorted(WALLET_GRID) and REF_WALLET in WALLET_GRID)
    leg("L11b lot convention", FACE_VALUE_PER_LOT == 1000.0)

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
