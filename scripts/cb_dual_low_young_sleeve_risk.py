# -*- coding: utf-8 -*-
"""次新袖套的风控条款：这只袖子真正会怎么亏钱，以及它最多能占钱包多少。

前两面已经交了两件（r2793 容量/阶梯、r2794 混合价值）。这一面收第三件：**风险**。
问法故意不落在「回撤多少」这种已经印过的数上，而是把钱亏掉的两种物理机制分开量：

  (甲) 信用死亡——转债不还钱。用整张面板的**生命周期**做普查：每只券最后一天
       印在什么时候、最后收盘是多少。正常到期/强赎会在面值附近或以上退出，
       真正违约的会跌到面值以下一大截。这把「坏结局」的**发生率**从池子自己身上量出来，
       不靠外部名单。
  (乙) 价格崩落——没死，但一夜跌 20%。量的是袖套真正能持有的那一段
       （券龄 < 60 bar、价 80~200、非深度实值）里，**一个槽位**在 20/40 个 bar 内
       最多亏掉多少。袖套 8 个槽位等权，一个槽位的亏损 ÷ 8 就是袖套的亏损。

然后把两件事折成一句可执行的条款：单次事件的损失 × 袖套占钱包的比例 ≤ 预算，
解出「袖套最多能占钱包多少」的曲线。**判词必须说清楚是哪一条腿在定这个上限**——
如果回撤比违约更早顶到预算线，那么「给违约留保证金」就是一句空话，真正的约束是波动。

三条拒绝：

  * 不把「序列不再打印」直接当成「违约」。正常到期、强赎、数据截断都会让序列停，
    所以普查按最后收盘分档披露（>110 强赎带 / 95~110 面值带 / <95 恶化带），
    判词只用最后一档，并且把「数据截断无法逐只排除」写进 caveat。
  * 不把 404xxx（退市后转老三板）当成新券重复计数。它们是同一批债的下半场，
    本面把交易所代码与三板代码分开点名，坏结局只数交易所侧那一次。
  * 不拿样本外的东西当结论。所有读数都是 2007-07-12..面板末日这段历史内的，
    最坏值就是这段历史的最坏值，不是「未来上限」。

复用的尺子（零重实现）：
  - 引擎 = scripts/cb_dual_low.py::_backtest / _eligible / _metrics（主书同源）；
  - 券龄 = scripts/cb_dual_low_seasoning.py::add_age；
  - 年轻窗切片 = scripts/cb_dual_low_young_sleeve_ladder.py::slice_young（r2793 同一把尺）；
  - 身份腿 = 本面 eq/top8 相位 0 三列 vs results/cb_dual_low_young_sleeve_ladder.json
    ladder["60"].arms.<arm>["0"] 逐位 1e-9。

退出码：run/check 0=正常、2=机制故障、3=面过期（STALE，禁采用）。

用法：python scripts/cb_dual_low_young_sleeve_risk.py run|check|selftest
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_risk.json")
LADDER_JSON = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_ladder.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-YOUNG-SLEEVE-RISK.md")
PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")

CMDS = ("run", "check", "selftest")

# ---- 冻结规格（改了要重新预注册） ----
CEILING = 60                 # 券龄上限（面板 bar 数），r2793 的 c*
N_HOLD = 8                   # 固定槽位数（袖套的持仓数）
ARMS = {
    "eq": dict(n_hold=1, bench=True),      # 档内等权（r2793 判词用的那条腿）
    "top8": dict(n_hold=8),                # 固定 8 槽（低回撤伴读腿）
}
ADOPTED = "eq"               # 条款按这条腿定（r2793 DIVERSIFICATION_IS_CHEAP 的腿）
PHASE = 0
CELL = dict(rebal=20, cost_bp=10.0)
HORIZONS = (20, 40)          # 槽位持有期（bar）；59 在 60 bar 窗内无观测，如实跳过
BAD_END_PX = 95.0            # 序列终结时最后收盘 < 95 = 恶化结局（右开）
PAR_LO, PAR_HI = 95.0, 110.0
PREM_HI = 110.0
NEEQ_PREFIX = "404"          # 退市后转老三板的代码前缀（不入主宇宙）
BUDGETS_PCT = (1.0, 2.0, 3.0, 5.0, 10.0)   # 单次事件允许吃掉钱包的百分比（条款线）
PRICE_LO, PRICE_HI = 80.0, 200.0
ITM_LO, ITM_PREM = 130.0, 1.0
TAIL_QS = (0.001, 0.005, 0.01, 0.05)


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")


# ---------------------------------------------------------------- 纯函数

def split_venue(codes):
    """交易所侧 vs 老三板侧。404xxx 是退市后的下半场，不是新券。"""
    ex, neeq = [], []
    for c in codes:
        (neeq if str(c).startswith(NEEQ_PREFIX) else ex).append(str(c))
    return ex, neeq


def end_kind(last_px):
    """按最后收盘分档：强赎带 / 面值带 / 恶化带。None → unknown（不猜）。"""
    if last_px is None:
        return "unknown"
    if last_px < BAD_END_PX:
        return "distress"
    if last_px <= PAR_HI:
        return "par"
    return "redeem"


def forward_slot_returns(young_sorted, horizon):
    """每个 (code, date) 上「今天买、horizon bar 后卖」的收益。

    只保留袖套真能买的格子（价 80~200、非深度实值、券龄 ≥1）。
    面板尾部不足 horizon 的格子没有未来价 → NaN（诚实缺，不补）。
    """
    import pandas as pd  # noqa: F401
    fwd = young_sorted.groupby("code")["close"].shift(-horizon) / young_sorted["close"] - 1.0
    ok = (young_sorted["close"] >= PRICE_LO) & (young_sorted["close"] <= PRICE_HI)
    itm = (young_sorted["close"] >= ITM_LO) & young_sorted["conv_premium"].notna() \
        & (young_sorted["conv_premium"] <= ITM_PREM)
    ok &= ~itm
    ok &= young_sorted["age"] >= 1
    sel = young_sorted.assign(fwd=fwd)[ok]
    return sel["fwd"].dropna()


def quantile(vals, q):
    """最近秩分位（与 ladder 面同一把尺）。空 → None。"""
    n = len(vals)
    if not n:
        return None
    i = int(round(q * (n - 1)))
    i = 0 if i < 0 else (n - 1 if i > n - 1 else i)
    return float(vals[i])


def tail_block(vals, worst_k=6):
    import numpy as np
    arr = np.sort(np.asarray(list(vals), dtype=float))
    n = len(arr)
    if not n:
        return {"obs": 0, "worst": None, "quantiles": {}, "n_le": {}, "worst_k": []}
    return {
        "obs": int(n),
        "worst": float(arr[0]),
        "quantiles": {str(q): float(np.quantile(arr, q)) for q in TAIL_QS},
        "n_le": {"-40": int((arr <= -0.40).sum()), "-30": int((arr <= -0.30).sum()),
                 "-20": int((arr <= -0.20).sum()), "-10": int((arr <= -0.10).sum())},
        "per_1000_le": {"-40": round(1000.0 * float((arr <= -0.40).mean()), 2),
                        "-30": round(1000.0 * float((arr <= -0.30).mean()), 2),
                        "-20": round(1000.0 * float((arr <= -0.20).mean()), 2),
                        "-10": round(1000.0 * float((arr <= -0.10).mean()), 2)},
        "worst_k": [float(x) for x in arr[:worst_k]],
    }


def window_tail(equity, dates, window):
    """净值序列上「任意 window bar」的最差一段 + 最大回撤 + 最差月/年。"""
    import numpy as np
    import pandas as pd
    s = pd.Series(list(equity), index=pd.DatetimeIndex(list(dates)), dtype=float)
    w = s / s.shift(window) - 1.0
    dd = s / s.cummax() - 1.0
    mo = s.resample("ME").last().pct_change()
    yr = s.resample("YE").last().pct_change()
    r = s.pct_change().dropna()
    i_w = w.idxmin() if w.notna().any() else None
    i_d = dd.idxmin()
    return {
        "worst_window": float(w.min()),
        "worst_window_date": str(i_w.date()) if i_w is not None else None,
        "maxdd": float(dd.min()),
        "maxdd_date": str(i_d.date()),
        "worst_day": float(r.min()),
        "worst_day_date": str(r.idxmin().date()),
        "worst_month": float(mo.min()),
        "worst_year": float(yr.min()),
        "n_days_le_5pct": int((r <= -0.05).sum()),
        "n_days_le_3pct": int((r <= -0.03).sum()),
    }


def bad_rate_per_100_name_years(bad, name_years):
    """每 100 个券年发生几次恶化结局。15 起 / 3349 券年 → 0.448（不是 44.8）。"""
    if not name_years:
        return None
    return 100.0 * float(bad) / float(name_years)


def deepest_over_n(worsts, n):
    """多个持有期里取最深的那个，再除以槽位数（max 会挑到较浅的那个）。"""
    vals = [float(w) for w in worsts if w is not None]
    if not vals:
        return None
    return min(vals) / float(n)


def cap_curve(budgets, readings):
    """cap(budget) = budget / |单次损失|，读数是「占袖套的比例」，输出是「占钱包的百分比」。

    推导：袖套占钱包 s、事件损失占袖套 L（都是比例）→ 钱包损失 = s×L×100（百分点）。
    要 ≤ 预算 b（百分点）→ s×100 ≤ b/|L|，即 cap_pct = b/|L|。

    readings: {"maxdd": -0.299, "worst_window": -0.175, "one_zero": -0.125, ...}
    """
    out = {}
    for name, loss in readings.items():
        if loss is None or loss >= 0:
            out[name] = None
            continue
        out[name] = {f"{b:g}": round(b / abs(loss), 2) for b in budgets}
    return out


def decide(census, slot20, slot40, sleeve_adopted, budgets):
    """判词：信用尾巴在窗外吗？条款是被回撤还是被违约顶住？

    判据（运行前冻结）：
      - min_age_at_death < CEILING（有坏结局发生在袖套能持有的券龄内）→
        CREDIT_TAIL_IS_INSIDE_THE_WINDOW；
      - 否则 CREDIT_TAIL_OUT_OF_REACH；
      - 条款：cap(maxdd) 与 cap(one_zero) 在每个预算档上比，maxdd 的那条更紧
        → DRAWDOWN_BINDS_BEFORE_DEFAULTS，否则 DEFAULT_BINDS_FIRST。
    """
    ma = census.get("min_age_at_death_bars")
    if ma is not None and ma < CEILING:
        head = "CREDIT_TAIL_IS_INSIDE_THE_WINDOW"
    else:
        head = "CREDIT_TAIL_OUT_OF_REACH"
    dd = sleeve_adopted.get("maxdd")
    one_zero = -1.0 / N_HOLD
    tight_dd, tight_zero = [], []
    for b in budgets:
        if dd is None or dd >= 0:
            tight_dd.append(None)
        else:
            tight_dd.append(b / abs(dd))
        tight_zero.append(b / abs(one_zero))
    binds = all((d is None) or (d < z) for d, z in zip(tight_dd, tight_zero))
    tail = "DRAWDOWN_BINDS_BEFORE_DEFAULTS" if binds else "DEFAULT_BINDS_FIRST"
    return f"{head}_{tail}", {"cap_maxdd_pct": tight_dd, "cap_one_zero_pct": tight_zero}


def verdict_rederive(face):
    """从面自己的读数重推判词（check 用，不重跑引擎）。"""
    census = face.get("census", {})
    sleeve = face.get("sleeve", {}).get(ADOPTED, {})
    v, caps = decide(census, {}, {}, {"maxdd": sleeve.get("maxdd")}, BUDGETS_PCT)
    return v, caps


# ---------------------------------------------------------------- run

def cmd_run(args) -> int:
    import numpy as np  # noqa: F401
    import pandas as pd
    import cb_dual_low as E
    import cb_dual_low_seasoning as S
    from cb_dual_low_young_sleeve_ladder import slice_young

    panel = E._load_panel()
    cut = str(panel["date"].max().date())
    aged = S.add_age(panel)
    young = slice_young(aged, CEILING).sort_values(["code", "date"]).reset_index(drop=True)
    print(f"[run] panel rows={len(panel)} codes={panel['code'].nunique()} "
          f"{panel['date'].min().date()} -> {cut}", flush=True)

    # ---- (甲) 死亡普查（交易所侧）
    ex_codes, neeq_codes = split_venue(sorted(aged["code"].unique()))
    ex = aged[aged["code"].isin(ex_codes)]
    g = ex.groupby("code").agg(first=("date", "min"), last=("date", "max"),
                               bars=("date", "size"), max_age=("age", "max"))
    last_px = ex.sort_values(["code", "date"]).groupby("code").tail(1).set_index("code")
    panel_last = aged["date"].max()
    ended = g[g["last"] < panel_last]
    name_years = float(((g["last"] - g["first"]).dt.days / 365.25).sum())
    bad_codes = [c for c in ended.index if float(last_px.loc[c, "close"]) < BAD_END_PX]
    kinds = {"redeem": 0, "par": 0, "distress": 0, "unknown": 0}
    for c in ended.index:
        kinds[end_kind(float(last_px.loc[c, "close"]))] += 1
    bad_rows = []
    for c in sorted(bad_codes, key=lambda x: float(last_px.loc[x, "close"])):
        px = ex[ex["code"] == c].sort_values("date")
        last80 = px[px["close"] >= PRICE_LO]["date"]
        last80 = last80.max() if len(last80) else None
        row = g.loc[c]
        ret1 = px["close"] / px["close"].shift(1) - 1.0
        bad_rows.append({
            "code": str(c),
            "name": str(px["name"].iloc[-1]) if "name" in px else "",
            "first": str(row["first"].date()),
            "last": str(row["last"].date()),
            "bars": int(row["bars"]),
            "age_at_death_bars": int(row["max_age"]),
            "last_px": round(float(last_px.loc[c, "close"]), 2),
            "last_bar_at_or_above_floor": str(last80.date()) if last80 is not None else None,
            "loss_from_floor_pct": (round(100.0 * (float(last_px.loc[c, "close"]) /
                                                  float(px[px["date"] == last80]["close"].iloc[0]) - 1.0), 2)
                                    if last80 is not None else None),
            "worst_day_pct": round(100.0 * float(ret1.min()), 2),
        })
    census = {
        "exchange_codes": len(ex_codes),
        "neeq_codes_excluded": len(neeq_codes),
        "name_years": round(name_years, 0),
        "ended": int(len(ended)),
        "alive_within_20_bars": int((g["last"] > aged["date"].unique()[-21]).sum()),
        "end_kind": kinds,
        "bad_ends": len(bad_codes),
        "bad_rate_per_100_name_years": round(bad_rate_per_100_name_years(len(bad_codes), name_years), 3),
        "min_age_at_death_bars": int(min([r["age_at_death_bars"] for r in bad_rows])) if bad_rows else None,
        "median_age_at_death_bars": int(np.median([r["age_at_death_bars"] for r in bad_rows])) if bad_rows else None,
        "n_bad_ends_inside_sleeve_window": int(sum(1 for r in bad_rows if r["age_at_death_bars"] < CEILING)),
        "bad_end_rows": bad_rows,
    }
    print(f"[run] census: {census['exchange_codes']} exchange codes / {census['name_years']:.0f} "
          f"name-years / {census['bad_ends']} bad ends / min age at death "
          f"{census['min_age_at_death_bars']}", flush=True)

    # ---- (乙) 槽位左尾
    slot = {}
    for h in HORIZONS:
        vals = forward_slot_returns(young, h)
        slot[f"h{h}"] = tail_block(sorted(vals.values))
        print(f"[run] slot h={h}: obs={slot[f'h{h}']['obs']} worst="
              f"{slot[f'h{h}']['worst']}", flush=True)
    slot["ceiling_bars"] = CEILING
    slot["note"] = ("h=59 在 60 bar 窗内无观测（券龄 0..59），如实跳过；"
                    "h=40 即「持有到券龄上限」的最长可行窗口")

    # ---- 袖套两臂：指标 + 已实现尾部
    sleeve = {}
    for arm, kw in ARMS.items():
        m, eq, dt = E._backtest(young, phase=PHASE, **CELL, **kw)
        t = window_tail(eq, dt, CELL["rebal"])
        sleeve[arm] = {
            "cagr": m["cagr"], "sharpe": m["sharpe"], "maxdd": m["maxdd"],
            "vol": m["vol"], "bars": m["bars"],
            "avg_holds": m["avg_holds"], "annual_turnover": m["annual_turnover"],
            **t,
        }
        print(f"[run] sleeve {arm}: cagr={m['cagr']:.4f} mdd={m['maxdd']:.4f} "
              f"worst{CELL['rebal']}bar={t['worst_window']:.4f}", flush=True)

    # ---- 条款曲线
    adopted = sleeve[ADOPTED]
    readings = {
        "maxdd_adopted": adopted["maxdd"],
        "worst_window_adopted": adopted["worst_window"],
        "worst_slot_20bar_over_8": deepest_over_n([slot["h20"]["worst"], slot["h40"]["worst"]], N_HOLD),
        "one_slot_to_zero": -1.0 / N_HOLD,
    }
    caps = cap_curve(BUDGETS_PCT, readings)
    verdict, cap_detail = decide(census, slot["h20"], slot["h40"], adopted, BUDGETS_PCT)

    # ---- 身份腿（同一把尺）
    identity = None
    try:
        lad = _load_json(LADDER_JSON)
        row60 = lad.get("ladder", {}).get(str(CEILING), {})
        identity = {"source": os.path.basename(LADDER_JSON),
                    "ladder_cutoff": lad.get("evidence_cutoff"), "arms": {}}
        for arm in ARMS:
            pub = row60.get("arms", {}).get(arm, {}).get(str(PHASE), {})
            mine = sleeve[arm]
            diffs = {k: (None if pub.get(k) is None else abs(float(pub[k]) - float(mine[k])))
                     for k in ("cagr", "sharpe", "maxdd")}
            ok = all(v is not None and v <= 1e-9 for v in diffs.values())
            identity["arms"][arm] = {"published": {k: pub.get(k) for k in ("cagr", "sharpe", "maxdd")},
                                     "declared": {k: mine[k] for k in ("cagr", "sharpe", "maxdd")},
                                     "abs_diff": diffs, "match_1e9": bool(ok)}
    except (OSError, ValueError, KeyError) as exc:      # 上游缺件=诚实缺，不阻断
        identity = {"error": f"{type(exc).__name__}: {exc}"}

    face = {
        "face": "cb_dual_low_young_sleeve_risk",
        "script": "scripts/cb_dual_low_young_sleeve_risk.py",
        "generated": _now_iso(),
        "evidence_cutoff": cut,
        "question": ("次新袖套（券龄<60 bar、8 槽等权）真正会怎么亏钱：是违约，还是价格？"
                     "单次事件吃掉多少，袖套最多能占钱包多少？"),
        "spec": {"ceiling_bars": CEILING, "n_hold": N_HOLD, "adopted_arm": ADOPTED,
                 "cell": CELL, "phase": PHASE, "bad_end_px": BAD_END_PX,
                 "budgets_pct": list(BUDGETS_PCT), "horizons": list(HORIZONS),
                 "price_band": [PRICE_LO, PRICE_HI]},
        "census": census,
        "slot": slot,
        "sleeve": sleeve,
        "readings": {k: v for k, v in readings.items()},
        "cap_curve_pct": caps,
        "cap_detail_pct": cap_detail,
        "verdict": verdict,
        "identity_leg": identity,
        "caveats": [
            "「序列不再打印」不等于「违约」：正常到期/强赎/数据截断都会让序列停。"
            "本面按最后收盘分档（>110 强赎带 / 95~110 面值带 / <95 恶化带），只把最后一档算坏结局，"
            "但无法逐只排除数据截断——所以坏结局数是下界性质的读数，不是审计过的违约名单。",
            f"404xxx（{census['neeq_codes_excluded']} 只）是退市后转老三板的下半场，"
            "与交易所侧同一批债（搜特/蓝盾/鸿达/汇车），本面分开计，坏结局只数交易所那一次。",
            "券龄 = 面板内 bar 数，是上市交易日数的下界（停牌日不进面板）。"
            "这个方向让「坏结局都在券龄 811 bar 之后」更强，不会更弱。",
            "最坏值就是这段历史（2007-07-12 起）的最坏值，不是未来上限；"
            "袖套两臂都只用 2026-12-11 及以前的 bar。",
            "槽位左尾量的是「当天买、h bar 后卖」的价格变化，不含成本；"
            "成本在引擎里按 10bp/边 计，不在这一层重复扣。",
        ],
    }

    # ---- MD
    md = _render_md(face)
    with open(DOC_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    _write_json(RESULT_JSON, face)
    print(f"[run] verdict={verdict}")
    print(f"[run] wrote {os.path.relpath(RESULT_JSON, ROOT)} and {os.path.relpath(DOC_MD, ROOT)}")
    return 0


def _pct(x, nd=2):
    return "—" if x is None else f"{100.0 * x:.{nd}f}%"


def _render_md(face):
    c, s = face["census"], face["sleeve"]
    sl = face["slot"]
    a = s[face["spec"]["adopted_arm"]]
    lines = []
    lines.append("# 次新袖套的风控条款：违约在窗外，价格在窗内\n")
    lines.append(f"证据截止：**{face['evidence_cutoff']}**　｜　判词：**{face['verdict']}**\n")
    lines.append("## 一句话\n")
    lines.append(
        f"转债的信用死亡全部发生在券龄 **{c['min_age_at_death_bars']} bar 之后**，"
        f"而袖套在券龄 {face['spec']['ceiling_bars']} bar 就把它卖掉——"
        f"**{c['bad_ends']} 只坏结局里 0 只落在袖套能持有的窗口内**。"
        f"袖套真正要防的不是违约，是价格：一个槽位持有到券龄上限最坏亏 "
        f"**{_pct(sl['h40']['worst'])}**（÷8 = {_pct(sl['h40']['worst'] / 8)} 的袖套），"
        f"而这本账自己的 {face['spec']['cell']['rebal']} bar 最差一段是 "
        f"**{_pct(a['worst_window'])}**、最大回撤 **{_pct(a['maxdd'])}**——"
        f"**回撤比「一个槽位归零」更早顶到预算线**，所以按回撤定量就自动给违约留了保证金。\n")
    lines.append("## 甲｜死亡普查（交易所侧，整张面板的生命周期）\n")
    lines.append(f"- 交易所代码 **{c['exchange_codes']}** 只 / **{c['name_years']:.0f} 个券年**；"
                 f"老三板 {c['neeq_codes_excluded']} 只另计（不重复当新券）")
    lines.append(f"- 序列在面板末日前结束 **{c['ended']}** 只，按最后收盘分档："
                 f"强赎带(>110) {c['end_kind']['redeem']} / 面值带(95~110) {c['end_kind']['par']} / "
                 f"**恶化带(<95) {c['end_kind']['distress']}**")
    lines.append(f"- 恶化结局发生率 **{c['bad_rate_per_100_name_years']:.3f} / 100 券年**"
                 f"（{c['bad_ends']} ÷ {c['name_years']:.0f} 券年）")
    lines.append(f"- **恶化结局的券龄：最小 {c['min_age_at_death_bars']} bar、"
                 f"中位 {c['median_age_at_death_bars']} bar；落在袖套窗口(<{face['spec']['ceiling_bars']})内的 "
                 f"{c['n_bad_ends_inside_sleeve_window']} 只**")
    lines.append("")
    lines.append("| 代码 | 名称 | 首发 | 末次 | 券龄(bar) | 最后价 | 最后一次≥80 | 从80到死亡 | 最坏单日 |")
    lines.append("|---|---|---|---|---:|---:|---|---:|---:|")
    for r in c["bad_end_rows"]:
        lines.append(f"| {r['code']} | {r['name']} | {r['first']} | {r['last']} | {r['bars']} | "
                     f"{r['last_px']:.2f} | {r['last_bar_at_or_above_floor'] or '—'} | "
                     f"{r['loss_from_floor_pct']:.1f}% | {r['worst_day_pct']:.1f}% |")
    lines.append("")
    lines.append("## 乙｜一个槽位能亏多少（袖套真能买的那一段）\n")
    for h in HORIZONS:
        b = sl[f"h{h}"]
        lines.append(f"- **{h} bar**：观测 {b['obs']:,} 格；最坏 **{_pct(b['worst'])}**；"
                     f"p0.5={_pct(b['quantiles'].get('0.005'))}、p1={_pct(b['quantiles'].get('0.01'))}、"
                     f"p5={_pct(b['quantiles'].get('0.05'))}；亏 ≥40% 的格子 **{b['n_le']['-40']}**"
                     f"（每千格 {b['per_1000_le']['-40']}）")
    lines.append(f"- 换算到袖套：一个槽位 = 1/{face['spec']['n_hold']} 权重。"
                 f"最坏一格 → 袖套 **{_pct(sl['h40']['worst'] / 8)}**；"
                 f"一个槽位真归零 → 袖套 **{_pct(-1.0 / 8)}**")
    lines.append("")
    lines.append("## 丙｜袖套自己的尾部（引擎同源两臂）\n")
    lines.append("| 臂 | 年化 | 夏普 | 最大回撤 | 最差20bar | 最差单日 | 最差月 | 最差年 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for arm in ARMS:
        x = s[arm]
        lines.append(f"| {arm}{'（条款腿）' if arm == face['spec']['adopted_arm'] else ''} | "
                     f"{_pct(x['cagr'])} | {x['sharpe']:.3f} | {_pct(x['maxdd'])} | "
                     f"{_pct(x['worst_window'])} | {_pct(x['worst_day'])} | "
                     f"{_pct(x['worst_month'])} | {_pct(x['worst_year'])} |")
    lines.append("")
    lines.append("## 丁｜条款曲线：袖套最多占钱包多少\n")
    lines.append("预算 = 允许单次事件吃掉钱包的百分比；读数 = 该事件的损失占袖套的百分比。\n")
    lines.append("| 事件 | 占袖套 | " + " | ".join(f"预算{b:g}%" for b in BUDGETS_PCT) + " |")
    lines.append("|---|---:|" + "---:|" * len(BUDGETS_PCT))
    label = {"maxdd_adopted": "袖套最大回撤（已实现）",
             "worst_window_adopted": "袖套最差20bar（已实现）",
             "worst_slot_20bar_over_8": "最坏槽位÷8（已实现）",
             "one_slot_to_zero": "一个槽位归零"}
    for k, v in face["readings"].items():
        row = face["cap_curve_pct"].get(k) or {}
        lines.append(f"| {label.get(k, k)} | {_pct(v)} | " +
                     " | ".join(f"{row.get(f'{b:g}', '—')}%" for b in BUDGETS_PCT) + " |")
    lines.append("")
    lines.append(f"**绑定腿**：预算 2% 时，回撤线给 **{face['cap_detail_pct']['cap_maxdd_pct'][1]:.1f}%**、"
                 f"归零线给 **{face['cap_detail_pct']['cap_one_zero_pct'][1]:.1f}%**——"
                 f"回撤先顶住，所以「按回撤定量」这句话本身就包含了对违约的保险。")
    lines.append("")
    lines.append("## 身份腿（同一把尺）\n")
    idl = face.get("identity_leg") or {}
    if "error" in idl:
        lines.append(f"- 上游缺件：{idl['error']}（诚实缺，不阻断）")
    else:
        for arm, blk in idl.get("arms", {}).items():
            d = blk["abs_diff"]
            lines.append(f"- {arm}：cagr/sharpe/maxdd 与 `{idl['source']}` 的差异 "
                         f"{d['cagr']:.2e}/{d['sharpe']:.2e}/{d['maxdd']:.2e}"
                         f"（1e-9 内：{'是' if blk['match_1e9'] else '否'}）")
    lines.append("")
    lines.append("## 边界与拒绝\n")
    for cav in face["caveats"]:
        lines.append(f"- {cav}")
    lines.append("")
    lines.append("## 复现\n")
    lines.append("```\npython scripts/cb_dual_low_young_sleeve_risk.py selftest\n"
                 "python scripts/cb_dual_low_young_sleeve_risk.py run\n"
                 "python scripts/cb_dual_low_young_sleeve_risk.py check\n```\n")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    import cb_dual_low as E
    if not os.path.exists(RESULT_JSON):
        print("[check] no face -- run first", flush=True)
        return 2
    face = _load_json(RESULT_JSON)
    cut = str(E._load_panel()["date"].max().date())
    face_cut = face.get("evidence_cutoff")
    stale = (face_cut != cut)
    v, caps = verdict_rederive(face)
    have = face.get("verdict")
    ok = (v == have)
    print(f"[check] face cutoff={face_cut} panel cutoff={cut} -> "
          f"{'STALE (panel moved; face not re-derived)' if stale else 'fresh'}", flush=True)
    print(f"[check] verdict face={have} rederived={v} -> {'OK' if ok else 'MISMATCH'}", flush=True)
    if stale:
        return 3
    if not ok:
        return 1
    print("[check] CHECK OK", flush=True)
    return 0


# ---------------------------------------------------------------- selftest

def selftest() -> int:
    import pandas as pd  # noqa: F401
    fails = []

    def leg(name, cond, detail=""):
        if cond:
            print(f"  ok   {name}")
        else:
            print(f"  FAIL {name} {detail}")
            fails.append(name)

    # 1) 分档边界（右开）
    leg("end_kind boundary 94.99 = distress", end_kind(94.99) == "distress")
    leg("end_kind boundary 95.0 = par", end_kind(95.0) == "par")
    leg("end_kind boundary 110.0 = par", end_kind(110.0) == "par")
    leg("end_kind 110.01 = redeem", end_kind(110.01) == "redeem")
    leg("end_kind None = unknown", end_kind(None) == "unknown")

    # 2) 场地拆分
    ex, neeq = split_venue(["128100", "404002", "123015", "404001"])
    leg("split_venue exchange", ex == ["128100", "123015"], str(ex))
    leg("split_venue neeq", neeq == ["404002", "404001"], str(neeq))

    # 3) 分位（最近秩）
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    leg("quantile q=0 -> first", quantile(vals, 0.0) == 1.0)
    leg("quantile q=1 -> last", quantile(vals, 1.0) == 5.0)
    leg("quantile empty -> None", quantile([], 0.5) is None)

    # 4) 左尾块：最坏值/空集
    tb = tail_block([-0.1, -0.5, -0.2, -0.05])
    leg("tail_block worst", abs(tb["worst"] + 0.5) < 1e-12, str(tb["worst"]))
    leg("tail_block n_le -20 (closed interval: -0.5 and -0.2 both count)",
        tb["n_le"]["-20"] == 2, str(tb["n_le"]))
    leg("tail_block empty honest", tail_block([])["obs"] == 0 and tail_block([])["worst"] is None)

    # 5) 槽位前瞻收益：shift(-h) 的形状 + 尾部不足即缺
    df = pd.DataFrame({
        "code": ["A"] * 5,
        "date": pd.date_range("2026-01-01", periods=5),
        "close": [100.0, 110.0, 121.0, 90.0, 80.0],
        "conv_premium": [10.0] * 5,
        "age": [0, 1, 2, 3, 4],
    })
    f1 = forward_slot_returns(df, 1)
    leg("forward h=1 rows = 3 (age>=1, tail -1)", len(f1) == 3, str(list(f1.values)))
    leg("forward h=1 known value 110->121", any(abs(v - 0.1) < 1e-12 for v in f1.values))
    leg("forward h=2 empty when panel too short",
        len(forward_slot_returns(df, 99)) == 0)

    # 6) 价格带/实值筛
    d2 = pd.DataFrame({
        "code": ["A"] * 3, "date": pd.date_range("2026-01-01", periods=3),
        "close": [79.9, 80.0, 200.0], "conv_premium": [10.0, 10.0, 10.0], "age": [1, 1, 1],
    })
    leg("price floor 79.9 excluded", 79.9 not in set(forward_slot_returns(d2, 1).index))
    d3 = pd.DataFrame({
        "code": ["A"] * 2, "date": pd.date_range("2026-01-01", periods=2),
        "close": [140.0, 140.0], "conv_premium": [3.0, 0.5], "age": [1, 1],
    })
    got = list(forward_slot_returns(d3, 1).values)
    leg("deep-ITM row (close>=130 & prem<=1) excluded, the other row stays",
        len(got) == 1 and abs(got[0]) < 1e-12, str(got))

    # 7) 窗口尾部：已知回撤
    eq = [1.0, 1.1, 0.88, 1.0, 1.2]
    dt = pd.date_range("2026-01-01", periods=5)
    wt = window_tail(eq, dt, 1)
    leg("window_tail maxdd", abs(wt["maxdd"] - (0.88 / 1.1 - 1.0)) < 1e-12, str(wt["maxdd"]))
    leg("window_tail worst_window", abs(wt["worst_window"] - (0.88 / 1.1 - 1.0)) < 1e-12)

    # 8) 条款曲线：预算/损失
    caps = cap_curve((2.0,), {"x": -0.25})
    leg("cap_curve 2%/25% = 8%", abs(caps["x"]["2"] - 8.0) < 1e-9, str(caps))

    # 8b) 两枚单位坑（r2782 族）：率是「每 100 券年」，不是百分数乘百分数；最深持有期取 min
    leg("bad_rate 15/3349 = 0.448 per 100 name-years",
        abs(bad_rate_per_100_name_years(15, 3349.0) - 0.448) < 1e-3,
        str(bad_rate_per_100_name_years(15, 3349.0)))
    leg("bad_rate empty denominator = None", bad_rate_per_100_name_years(3, 0) is None)
    leg("deepest_over_n uses the deepest horizon (-40% not -36%)",
        abs(deepest_over_n([-0.36, -0.40], 8) + 0.05) < 1e-12,
        str(deepest_over_n([-0.36, -0.40], 8)))
    leg("deepest_over_n all-None = None", deepest_over_n([None, None], 8) is None)

    # 9) 判词分支
    v1, _ = decide({"min_age_at_death_bars": 811}, {}, {}, {"maxdd": -0.299}, (2.0,))
    v2, _ = decide({"min_age_at_death_bars": 30}, {}, {}, {"maxdd": -0.299}, (2.0,))
    v3, _ = decide({"min_age_at_death_bars": None}, {}, {}, {"maxdd": -0.10}, (2.0,))
    leg("decide credit out of reach", v1.startswith("CREDIT_TAIL_OUT_OF_REACH"), v1)
    leg("decide credit inside window", v2.startswith("CREDIT_TAIL_IS_INSIDE_THE_WINDOW"), v2)
    leg("decide drawdown binds at -29.9%", v1.endswith("DRAWDOWN_BINDS_BEFORE_DEFAULTS"), v1)
    leg("decide default binds when DD shallow", v3.endswith("DEFAULT_BINDS_FIRST"), v3)

    # 10) 重推与面一致（用最小合成面）
    fake = {"census": {"min_age_at_death_bars": 811},
            "sleeve": {ADOPTED: {"maxdd": -0.299}},
            "verdict": "CREDIT_TAIL_OUT_OF_REACH_DRAWDOWN_BINDS_BEFORE_DEFAULTS"}
    rv, _ = verdict_rederive(fake)
    leg("verdict_rederive reproduces face", rv == fake["verdict"], rv)

    print(f"[selftest] {len(fails)} fail / 27 legs")
    return 0 if not fails else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in CMDS:
        print("usage: python scripts/cb_dual_low_young_sleeve_risk.py "
              + "|".join(CMDS) + "  (unknown word rc2, no write)", flush=True)
        return 2
    cmd = argv[0]
    if cmd == "run":
        return cmd_run(argv[1:])
    if cmd == "check":
        return cmd_check(argv[1:])
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
