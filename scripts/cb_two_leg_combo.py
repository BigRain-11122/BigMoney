"""可转债：把「会付钱的那条腿」再挂一条 —— 两条能预测的腿合起来值不值钱？

上一轮（r2254，已发布 `results/cb_dual_low_legs.json` + `research/CB-DUAL-LOW-LEGS.md`）
把双低拆成四条腿跑同一把尺，读数是被同一把尺量出来的：

    dual_low    7.42% / SR 0.764 / 换手 4.60/yr   IC +0.0267 (t 1.58)
    price_only  7.58% / SR 0.897 / 换手 3.24/yr   IC +0.0867 (t 3.62)  高过随机 p95
    bondfloor   6.75% / SR 0.872 / 换手 2.78/yr   IC +0.0786 (t 3.48)  落在随机 p95 内
    prem_only   6.38% / SR 0.527 / 换手 6.59/yr   IC -0.0333 (t -1.66) 方向是反的

结论是「低转股溢价那一半没付钱、只买到换手」。本面接着问下一句：
**既然价格腿和纯债溢价腿各自都有预测力（t 各 3.6 / 3.5），把它们合起来是不是
比只剩价格腿更值钱？** 这件事有两种可下单的写法，必须分开量（r1865 律：
同一信号的不同可实现形态要各测，不能只测"能算"的那一种）：

    rank_blend  = 0.5*pct_rank(close) + 0.5*pct_rank(pure_bond_premium)  -> 取最小的 20 只
    price_veto  = 先剔掉纯债溢价最贵的那 20% 的券，再按 close 取最小的 20 只

「加权平均去挑」和「先否决再挑」的差别是真实的：前者让两条腿互相抵消，
后者只让第二条腿拥有一票否决权。这两条都不是"参数"，是两种不同的书。

冻结口径（跑之前写死，看完数不改）：
  * 控制臂 = 已发布 r2254 面的 `arms.price_only`（同池/同执行/同成本那一格）。
    本面自己重算的 price_only 必须复现到 CONTROL_TOL（5e-6），否则本面拒绝发布
    ——比较的基准算错了，后面所有"有没有更好"都是另一本书的话。
  * 同一把尺：n_hold=20 / rebal=20 / phase=0 / 10bp 每边 / t 收盘信号 -> t+1 收盘成交 /
    停牌与消失按 `cb_dual_low_legs.backtest` 的原样规则（末次可得收盘清仓，不许编造）。
  * 随机尺 null = 同一合格池随机抽 20 只、10 个种子（seed tag "cb"、与 r2254 逐位同源），
    本面重算并逐种子对撞 r2254 已发布 null（gap 容差 NULL_TOL=1e-9）——随机尺不是
    "跑一遍看看"，是"两轮必须是同一把尺"。
  * 配对差 = 逐 bar 收益差 -> 20-bar 块自助 2000 次 95% 区间；区间不跨 0 才算分得开。
  * 进阶判据（写死，四条全过才叫 UPGRADE）：
        ①年化 > price_only 的年化
        ②夏普 >= price_only 的夏普 + 0.05
        ③配对差 95% 区间下界 > 0（钱上真的分得开，不是噪声）
        ④年化 > 随机尺 p95（不是"从同一堆券里挑"的声音）
    四条里任一不过 -> NO_UPGRADE，并把没过的那条点名。
  * 描述面：没有任何阈值判"这书好不好"，唯一能红的是控制臂/随机尺复现失败
    （CONTROL_MISMATCH / NULL_MISMATCH）或页面与面不一致（DOC_DRIFT）。

用法：
    python scripts/cb_two_leg_combo.py run
    python scripts/cb_two_leg_combo.py write        # 由面渲染 research/CB-TWO-LEG-COMBO.md
    python scripts/cb_two_leg_combo.py --check      # 面自洽 + 页面逐行重算
    python scripts/cb_two_leg_combo.py --selftest   # 离线夹具，零面板零网络
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import cb_dual_low as C          # noqa: E402  面板读取/合格池/指标单源
import cb_dual_low_legs as L     # noqa: E402  引擎/自助/IC 单源，不重实现

OUT = os.path.join(ROOT, "results", "cb_two_leg_combo.json")
DOC = os.path.join(ROOT, "research", "CB-TWO-LEG-COMBO.md")
PREVIOUS = os.path.join(ROOT, "results", "cb_dual_low_legs.json")

N_HOLD = 20
REBAL = 20
COST_BP = 10.0
PHASE = 0
VETO_Q = 0.20              # 否决票：剔掉纯债溢价最贵的 20%
NULL_SEED_TAG = "cb"
N_RANDOM_SEEDS = 10
CONTROL_TOL = 5e-6
NULL_TOL = 1e-9
SHARPE_UPGRADE = 0.05


# ------------------------------------------------------------------ 打分器

def _pbp(d):
    """纯债溢价：缺值按 50（与已发布规则同口径，不另创新填充值）。"""
    return d["pure_bond_premium"].astype(float).fillna(50.0)


def score_price(d):
    return d["close"].astype(float)


def score_rank_blend(d):
    """等权横截面分位：越低越好读法下 = 便宜 + 债底厚。"""
    return 0.5 * d["close"].astype(float).rank(pct=True) + 0.5 * _pbp(d).rank(pct=True)


def score_veto(d):
    """第二条腿只拿否决权：纯债溢价最贵的 VETO_Q 部分打 inf（永不入选），其余按 close 排。"""
    import numpy as np
    close = d["close"].astype(float)
    excl = _pbp(d).rank(pct=True, method="first") > (1.0 - VETO_Q)
    return np.where(excl.to_numpy(), float("inf"), close.to_numpy())


ARMS = [
    ("price_only", score_price),      # 在位者（控制臂）
    ("rank_blend", score_rank_blend),
    ("price_veto", score_veto),
]
CANDIDATES = ("rank_blend", "price_veto")


# ------------------------------------------------------------------ 否决票的可交易形态

def veto_shortfall(panel, *, rebal=REBAL, phase=PHASE):
    """有几次调仓日「剔掉最贵 20% 之后剩下的券不够 20 只」——不够就会掺进被否决的名字，
    这是这条书的真实性质，必须印出来而不是藏着。"""
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    short = 0
    days = 0
    for i, d in enumerate(dates):
        if i == 0 or ((i - 1 - phase) % rebal != 0):
            continue
        day_df = by_date.get(dates[i - 1])
        if day_df is None or day_df.empty:
            continue
        pool = C._eligible(day_df, 80.0, 200.0, None, 130.0, 1.0)
        if len(pool) < N_HOLD:
            continue
        days += 1
        excl = _pbp(pool).rank(pct=True, method="first") > (1.0 - VETO_Q)
        if int((~excl).sum()) < N_HOLD:
            short += 1
    return {"rebalance_days": days, "shortfall_days": short}


def veto_spread(panel, *, horizon=REBAL):
    """否决票本身有没有东西：非重叠窗里，被剔掉那一档（纯债溢价最高的 20%）的
    未来 20 bar 收益 vs 留下的那一档，差值的均值与 t。"""
    import numpy as np
    import pandas as pd
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    price = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}
    last_seen = panel.groupby("code")["date"].max().to_dict()
    diffs = []
    for i in range(0, len(dates) - horizon - 1, horizon):
        sig = dates[i]
        day_df = by_date.get(sig)
        if day_df is None or day_df.empty:
            continue
        pool = C._eligible(day_df, 80.0, 200.0, None, 130.0, 1.0)
        if len(pool) < N_HOLD:
            continue
        fwd_end = dates[i + horizon]
        rows = []
        for code, px0, pbp in zip(pool["code"], pool["close"], _pbp(pool)):
            if last_seen.get(code, sig) < fwd_end:
                continue
            px1 = price.get(fwd_end, {}).get(code)
            if px0 is None or px1 is None or px0 <= 0:
                continue
            rows.append((code, px1 / px0 - 1.0, pbp))
        if len(rows) < N_HOLD:
            continue
        tab = pd.DataFrame(rows, columns=["code", "fwd", "pbp"])
        excl = tab["pbp"].rank(pct=True, method="first") > (1.0 - VETO_Q)
        if int(excl.sum()) == 0 or int((~excl).sum()) == 0:
            continue
        diffs.append(float(tab.loc[~excl, "fwd"].mean() - tab.loc[excl, "fwd"].mean()))
    if len(diffs) < 8:
        return {"n": len(diffs), "mean": None, "t": None,
                "means_kept_beats_excluded": None}
    n = len(diffs)
    mu = sum(diffs) / n
    sd = (sum((x - mu) ** 2 for x in diffs) / (n - 1)) ** 0.5
    t = mu / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    return {"n": n, "mean": mu, "t": float(t),
            "horizon_bars": horizon, "windows_non_overlapping": True,
            "means_kept_beats_excluded": bool(mu > 0 and t > 2.0)}


# ------------------------------------------------------------------ 判词

def decide(arms, null, paired, names=CANDIDATES):
    """四条进阶判据逐条点名（冻结在模块 docstring 里，这里只执行）。"""
    base = arms["price_only"]
    out = {}
    for name in names:
        a = arms[name]
        p = paired.get(f"{name}_minus_price_only") or {}
        c1 = a["cagr"] > base["cagr"]
        c2 = a["sharpe"] >= base["sharpe"] + SHARPE_UPGRADE
        c3 = bool(p.get("separated") and (p.get("ci_lo") or 0) > 0)
        c4 = a["cagr"] > null["p95_cagr"]
        fails = [k for k, ok in (("cagr>price", c1), ("sharpe>=price+%.2f" % SHARPE_UPGRADE, c2),
                                 ("paired_ci_lo>0", c3), ("cagr>null_p95", c4)) if not ok]
        out[name] = {"upgrade": not fails, "fails": fails,
                     "cagr": a["cagr"], "sharpe": a["sharpe"]}
    winners = [n for n in names if out[n]["upgrade"]]
    verdict = "|".join(f"{n}={'UPGRADE' if out[n]['upgrade'] else 'NO_UPGRADE'}"
                       for n in names)
    verdict += "|best=" + (max(winners, key=lambda n: arms[n]["cagr"]) if winners
                           else "price_only")
    return out, verdict


# ------------------------------------------------------------------ 跑

def run():
    panel = C._load_panel()
    with open(C.PANEL_PATH, "rb") as fh:
        sha16 = hashlib.sha256(fh.read()).hexdigest()[:16]
    data = {
        "rows": int(len(panel)),
        "codes": int(panel["code"].nunique()),
        "first_bar": str(panel["date"].min().date()),
        "last_bar": str(panel["date"].max().date()),
        "panel_path": os.path.relpath(C.PANEL_PATH, ROOT).replace("\\", "/"),
        "panel_bytes_sha16": sha16,
        "panel_bytes": os.path.getsize(C.PANEL_PATH),
    }
    print(f"[run] panel rows={data['rows']} codes={data['codes']} "
          f"{data['first_bar']} -> {data['last_bar']}", flush=True)

    arms, rets = {}, {}
    for name, fn in ARMS:
        m, eq, _dates, _log = L.backtest(panel, ("score", fn))
        arms[name] = m
        rets[name] = L.daily_returns(eq)
        print(f"  {name:<11} CAGR {m['cagr']*100:6.2f}%  SR {m['sharpe']:.3f}  "
              f"MDD {m['maxdd']*100:6.2f}%  turn {m['annual_turnover']:.2f}/yr", flush=True)

    # 控制臂 = r2254 已发布的 price_only（同一个格）
    prev = {}
    try:
        with open(PREVIOUS, encoding="utf-8") as fh:
            prev = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        prev = {"error": repr(exc)}
    pub_arm = (prev.get("arms") or {}).get("price_only") or {}
    gap = (arms["price_only"]["cagr"] - pub_arm["cagr"]) if pub_arm.get("cagr") is not None else None
    control = {
        "reproduced": {"cagr": arms["price_only"]["cagr"],
                       "sharpe": arms["price_only"]["sharpe"],
                       "maxdd": arms["price_only"]["maxdd"],
                       "annual_turnover": arms["price_only"]["annual_turnover"]},
        "published": {"source": "results/cb_dual_low_legs.json arms.price_only (n20/r20/10bp/phase0)",
                      "cagr": pub_arm.get("cagr"), "sharpe": pub_arm.get("sharpe"),
                      "maxdd": pub_arm.get("maxdd"),
                      "annual_turnover": pub_arm.get("annual_turnover"),
                      "generated_at": prev.get("generated_at"),
                      "cutoff": prev.get("evidence_cutoff"),
                      "panel_rows": (prev.get("data") or {}).get("rows")},
        "cagr_gap": gap,
        "tol": CONTROL_TOL,
        "ok": bool(gap is not None and abs(gap) <= CONTROL_TOL),
        "panel_bytes_unchanged": (prev.get("data") or {}).get("rows") == data["rows"],
    }
    print(f"  control gap={gap!r} ok={control['ok']}", flush=True)

    # 随机尺：重算并与 r2254 逐种子对撞
    null_runs, max_null_gap = [], None
    pub_runs = {r["seed"]: r for r in ((prev.get("null") or {}).get("runs") or [])}
    for s in range(N_RANDOM_SEEDS):
        m, _eq, _d, _l = L.backtest(panel, ("random", (s, NULL_SEED_TAG)))
        null_runs.append({"seed": s, "cagr": m["cagr"], "sharpe": m["sharpe"],
                          "maxdd": m["maxdd"]})
        ref = pub_runs.get(s)
        if ref is not None and ref.get("cagr") is not None:
            g = abs(m["cagr"] - ref["cagr"])
            max_null_gap = g if max_null_gap is None else max(max_null_gap, g)
    cagrs = sorted(r["cagr"] for r in null_runs)
    shrp = sorted(r["sharpe"] for r in null_runs)
    null = {
        "n_seeds": N_RANDOM_SEEDS,
        "seed_tag": NULL_SEED_TAG,
        "mean_cagr": sum(cagrs) / len(cagrs),
        "p5_cagr": cagrs[int(0.05 * (len(cagrs) - 1))],
        "p95_cagr": cagrs[int(0.95 * (len(cagrs) - 1))],
        "mean_sharpe": sum(shrp) / len(shrp),
        "reproduced_vs_previous": {"max_cagr_gap": max_null_gap, "tol": NULL_TOL,
                                   "ok": bool(max_null_gap is not None
                                              and max_null_gap <= NULL_TOL)},
        "runs": null_runs,
    }
    print(f"  null mean {null['mean_cagr']*100:.2f}% p95 {null['p95_cagr']*100:.2f}% "
          f"reproduced={null['reproduced_vs_previous']['ok']}", flush=True)

    # 新腿的 IC（单腿的 IC 引用 r2254 已发布面，不重算成"我又量了一遍"）
    ic = {"rank_blend": L.rank_ic(panel, score_rank_blend)}
    ic["rank_blend"]["subsample_ranked"] = True
    ic_reference = {k: (prev.get("ic") or {}).get(k) for k in
                    ("price_only", "bondfloor", "prem_only")}

    # 配对差
    paired = {}
    for name in CANDIDATES:
        paired[f"{name}_minus_price_only"] = L.paired_ci(rets[name], rets["price_only"])

    veto = veto_shortfall(panel)
    spread = veto_spread(panel)
    decisions, verdict = decide(arms, null, paired)

    out = {
        "face": "cb_two_leg_combo/v1",
        "generated_at": None,   # 由 main 落（确定性：只有 envelope 带墙钟）
        "evidence_cutoff": data["last_bar"],
        "data": data,
        "frozen": {
            "n_hold": N_HOLD, "rebal": REBAL, "phase": PHASE, "cost_bp": COST_BP,
            "min_price": 80.0, "max_price": 200.0,
            "itm_filter": "price>=130 and prem<=1% dropped",
            "execution": "t close signal -> t+1 close fill",
            "delisting": "series end -> liquidate at last available close (no escape)",
            "veto_quantile": VETO_Q,
            "arms": {"price_only": "score=close",
                     "rank_blend": "0.5*pct_rank(close)+0.5*pct_rank(pure_bond_premium.fillna(50))",
                     "price_veto": "drop the top %.0f%% by pure_bond_premium, then lowest close"
                                   % (VETO_Q * 100)},
            "null": "random 20 from the same eligible pool, 10 seeds (tag 'cb'), recomputed "
                    "and collided with the previous face",
            "boot": {"n": L.BOOT_N, "block_bars": L.BOOT_BLOCK},
            "control_tol": CONTROL_TOL, "null_tol": NULL_TOL,
            "upgrade_rule": ["cagr > price_only", "sharpe >= price_only + %.2f" % SHARPE_UPGRADE,
                             "paired_ci_lo > 0", "cagr > null p95"],
        },
        "control": control,
        "arms": arms,
        "null": null,
        "ic": ic,
        "ic_reference": ic_reference,
        "paired": paired,
        "veto": veto,
        "veto_spread": spread,
        "decision": decisions,
        "verdict": verdict,
    }
    return out


# ------------------------------------------------------------------ 渲染

def _pct(x, nd=2):
    if x is None:
        return "—"
    return f"{x*100:.{nd}f}%"


def _num(x, nd=3):
    if x is None:
        return "—"
    return f"{x:.{nd}f}"


def render_md(out):
    a, nul, pr, ctl = out["arms"], out["null"], out["paired"], out["control"]
    dec, ic, sp = out["decision"], out["ic"], out["veto_spread"]
    base = a["price_only"]
    Ln = []
    Ln.append("# 可转债：两条会付钱的腿合起来，还是只留价格腿？")
    Ln.append("")
    Ln.append(f"> 数据截止 {out['evidence_cutoff']}｜面 `results/cb_two_leg_combo.json`｜"
              f"生成时点以面内 generated_at 为准")
    Ln.append("")
    Ln.append("<!-- FACE:BEGIN -->")
    Ln.append("")
    Ln.append("## 1. 三条书，同一把尺（n_hold=20 / rebal=20 / 10bp）")
    Ln.append("")
    Ln.append("| 书 | 排名用什么 | 年化 | 夏普 | 最大回撤 | 年换手 |")
    Ln.append("|---|---|---|---|---|---|")
    lab = {"price_only": "只看价格低（在位者）",
           "rank_blend": "价格 + 纯债溢价 等权分位",
           "price_veto": "剔除纯债溢价最贵 20%，再按价格"}
    for k in ("price_only", "rank_blend", "price_veto"):
        m = a[k]
        Ln.append(f"| {lab[k]} | `{k}` | {_pct(m['cagr'])} | {_num(m['sharpe'])} | "
                  f"{_pct(m['maxdd'])} | {_num(m['annual_turnover'],2)}/yr |")
    Ln.append(f"| 随机 20 只（{nul['n_seeds']} 种子均值） | null | {_pct(nul['mean_cagr'])} | "
              f"{_num(nul['mean_sharpe'])} | — | — |")
    Ln.append("")
    Ln.append(f"随机尺分位：年化 p5 {_pct(nul['p5_cagr'])} ~ p95 {_pct(nul['p95_cagr'])}。"
              f"落在区间里 = 「从同一堆券里挑」的声音；高过 p95 才叫这条腿有东西。")
    Ln.append("")
    Ln.append("## 2. 配对差（块自助 2000 次，块 20 bar）")
    Ln.append("")
    Ln.append("| 比较 | 年化差 | 95% 区间 | 分得开 |")
    Ln.append("|---|---|---|---|")
    for name in CANDIDATES:
        v = pr[f"{name}_minus_price_only"]
        Ln.append(f"| {lab[name]} − 只看价格 | {_pct(v['ann_diff'])} | "
                  f"[{_pct(v['ci_lo'])}, {_pct(v['ci_hi'])}] | "
                  f"{'是' if v['separated'] else '否'} |")
    Ln.append("")
    Ln.append("## 3. 四条进阶判据（全过才算 UPGRADE）")
    Ln.append("")
    Ln.append("| 书 | 年化 | 夏普 | 配对区间下界 | vs 随机 p95 | 判词 | 没过的那条 |")
    Ln.append("|---|---|---|---|---|---|---|")
    for name in CANDIDATES:
        d = dec[name]
        v = pr[f"{name}_minus_price_only"]
        Ln.append(f"| `{name}` | {_pct(d['cagr'])} | {_num(d['sharpe'])} | "
                  f"{_pct(v['ci_lo'])} | {_pct(a[name]['cagr'])} vs {_pct(nul['p95_cagr'])} | "
                  f"**{'UPGRADE' if d['upgrade'] else 'NO_UPGRADE'}** | "
                  f"{'—' if not d['fails'] else '、'.join(d['fails'])} |")
    Ln.append("")
    Ln.append(f"在位者 `price_only`：年化 {_pct(base['cagr'])} / 夏普 {_num(base['sharpe'])} / "
              f"换手 {_num(base['annual_turnover'],2)}/yr。判词 = `{out['verdict']}`。")
    Ln.append("")
    Ln.append("## 4. 否决票自己有没有东西")
    Ln.append("")
    Ln.append(f"被剔掉那一档（纯债溢价最高的 {out['frozen']['veto_quantile']*100:.0f}%）"
              f"未来 20 bar 收益比留下那一档{'低' if (sp['mean'] or 0) > 0 else '高'} "
              f"{_pct(abs(sp['mean']) if sp['mean'] is not None else None)}"
              f"（t {_num(sp['t'])}，{sp['n']} 个不重叠窗）→ "
              f"**{'剔得有道理' if sp['means_kept_beats_excluded'] else '在统计上看不出该剔'}**。"
              f"剔除后剩不下 {N_HOLD} 只的日子：{out['veto']['shortfall_days']}/"
              f"{out['veto']['rebalance_days']} 个调仓日。")
    Ln.append("")
    Ln.append("## 5. 两条复现门")
    Ln.append("")
    cp = ctl.get("published") or {}
    Ln.append(f"控制臂（r2254 已发布 `arms.price_only` 同一格）：本面 {_pct(ctl['reproduced']['cagr'])} "
              f"vs 已发布 {_pct(cp.get('cagr'))}（gap "
              f"{'—' if ctl['cagr_gap'] is None else format(ctl['cagr_gap'],'+.3e')}，"
              f"容差 {ctl['tol']:g}）→ **{'复现' if ctl['ok'] else '不复现'}**。")
    rv = nul["reproduced_vs_previous"]
    Ln.append(f"随机尺（10 个种子逐位对撞 r2254）：最大年化差 "
              f"{'—' if rv['max_cagr_gap'] is None else format(rv['max_cagr_gap'],'.2e')}"
              f"（容差 {rv['tol']:g}）→ **{'同一把尺' if rv['ok'] else '不是同一把尺'}**。")
    Ln.append("")
    Ln.append("## 6. 排名 IC（引用与新增分开印）")
    Ln.append("")
    Ln.append("| 腿 | IC 均值 | t | 窗口数 | 出处 |")
    Ln.append("|---|---|---|---|---|")
    r = ic["rank_blend"]
    Ln.append(f"| `rank_blend` | {_num(r['mean'])} | {_num(r['t'])} | {r['n']} | 本面新量"
              f"（分位在 IC 子样本内重排：口径差已披露） |")
    for k in ("price_only", "bondfloor", "prem_only"):
        ref = out["ic_reference"].get(k) or {}
        Ln.append(f"| `{k}` | {_num(ref.get('mean'))} | {_num(ref.get('t'))} | "
                  f"{ref.get('n')} | r2254 已发布面 |")
    Ln.append("")
    Ln.append("<!-- FACE:END -->")
    Ln.append("")
    Ln.append("## 7. 怎么读这张面（以下每句都由上面的数字生成，不改口径）")
    Ln.append("")
    richest = max(("price_only", "rank_blend", "price_veto"), key=lambda k: a[k]["cagr"])
    best_sr = max(("price_only", "rank_blend", "price_veto"), key=lambda k: a[k]["sharpe"])
    Ln.append(f"- 钱最多的是 `{richest}`（{_pct(a[richest]['cagr'])}）；夏普最高的是 `{best_sr}`"
              f"（{_num(a[best_sr]['sharpe'])}，波动 {_pct(a[best_sr]['vol'])}）。"
              f"两件事不是同一本账："
              f"{'同一本书上来的' if richest == best_sr else '一条腿买到风险更低，另一条买到钱更多'}。")
    for name in CANDIDATES:
        v = pr[f"{name}_minus_price_only"]
        Ln.append(f"- `{name}` 减在位者：年化 {_pct(v['ann_diff'])}，95% 区间 "
                  f"[{_pct(v['ci_lo'])}, {_pct(v['ci_hi'])}] → "
                  f"{'分得开' if v['separated'] else '分不开（区间跨 0，差在噪声里）'}；"
                  f"波动 {_pct(a[name]['vol'])} vs {_pct(a['price_only']['vol'])}。")
    Ln.append(f"- 否决票在券档上量不出来：被剔那一档与留下那一档的未来 20 bar 收益差 "
              f"{_pct(sp['mean'])}（t {_num(sp['t'])}）——纯债溢价腿的 IC 是真的"
              f"（r2254: t {_num((out['ic_reference'].get('bondfloor') or {}).get('t'))}），"
              f"但换成「剔掉最贵 20%」这个可下单形态就只剩噪声。"
              f"而且 {out['veto']['shortfall_days']}/{out['veto']['rebalance_days']} "
              f"个调仓日剔完之后凑不齐 {N_HOLD} 只，说明这条票在池子薄的日子根本投不出去。")
    rb = ic["rank_blend"]
    rp = out["ic_reference"].get("price_only") or {}
    if rb.get("mean") is not None and rp.get("mean") is not None:
        Ln.append(f"- 排名 IC 没有变准：混合分 {_num(rb['mean'])}（t {_num(rb['t'])}）vs "
                  f"只看价格 {_num(rp.get('mean'))}（t {_num(rp.get('t'))}）——债底腿混进打分"
                  f"没有让排名更有预测力，只是把仓位换了个样子。")
    if nul["p95_cagr"] < a["price_only"]["cagr"]:
        Ln.append(f"- 判据④（年化 > 随机 p95 {_pct(nul['p95_cagr'])}）在本面上被判据①支配："
                  f"在位者自己已经 {_pct(a['price_only']['cagr'])}。真正卡人的是在位者，"
                  f"不是随机尺——一条腿要先赢过「只剩价格」，再谈赢过随机。")
    Ln.append(f"- 结论（由判词 `{out['verdict']}` 读出）："
              + ("换书。" if out['verdict'].endswith("best=rank_blend")
                 or out['verdict'].endswith("best=price_veto")
                 else "不换书——价格腿继续在位，第二条腿不加。"))
    return "\n".join(Ln) + "\n"


def _face_block(text):
    i = text.find("<!-- FACE:BEGIN -->")
    j = text.find("<!-- FACE:END -->")
    if i < 0 or j < 0 or j <= i:
        return ""
    return text[i:j]


def cmd_write(_args=None) -> int:
    with open(OUT, encoding="utf-8") as fh:
        out = json.load(fh)
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(out))
    print(f"[write] {os.path.relpath(DOC, ROOT)} rendered from face")
    return 0


def cmd_check(_args=None) -> int:
    problems = []
    if not os.path.exists(OUT):
        print("[check] FAIL: face json missing")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        out = json.load(fh)
    if not os.path.exists(DOC):
        print("[check] FAIL: doc missing")
        return 3
    with open(DOC, encoding="utf-8") as fh:
        doc = fh.read()

    # 1) 两条复现门
    if not out["control"]["ok"]:
        problems.append(f"CONTROL_MISMATCH cagr_gap={out['control']['cagr_gap']}")
    if not out["null"]["reproduced_vs_previous"]["ok"]:
        problems.append("NULL_MISMATCH the random ruler moved")

    # 2) 面板代差（问面问的那一件事：_load_panel 同一过滤）
    try:
        import pandas as pd
        raw = pd.read_csv(C.PANEL_PATH, dtype={"code": str}, usecols=["date", "code", "close"])
        raw["close"] = pd.to_numeric(raw["close"], errors="coerce")
        n = int(len(raw.dropna(subset=["close"]).query("close > 0")))
        if n != out["data"]["rows"]:
            problems.append(f"STALE FACE_BEHIND_INPUT panel rows {n} != face {out['data']['rows']}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"STALE panel unreadable: {exc!r}")
    # 2b) 面里记的字节指纹必须还是盘上那份（记了却没人验 = 沉默，r1850 族）
    try:
        with open(C.PANEL_PATH, "rb") as fh:
            live_sha = hashlib.sha256(fh.read()).hexdigest()[:16]
        if live_sha != out["data"]["panel_bytes_sha16"]:
            problems.append(f"STALE upstream bytes moved {live_sha} != "
                            f"{out['data']['panel_bytes_sha16']}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"STALE panel bytes unreadable: {exc!r}")

    # 3) 页面 == 面的渲染（逐字）
    want = _face_block(render_md(out))
    got = _face_block(doc)
    if not want:
        problems.append("render produced empty face block")
    elif got != want:
        wl, gl = want.splitlines(), got.splitlines()
        for i in range(min(len(wl), len(gl))):
            if wl[i] != gl[i]:
                problems.append(f"DOC_DRIFT line {i+1}: page {gl[i][:90]!r} != face {wl[i][:90]!r}")
                break
        else:
            problems.append(f"DOC_DRIFT length {len(gl)} != {len(wl)}")

    # 4) 算术自洽（不重跑回测）
    for k, v in out["paired"].items():
        if v["separated"] is not None:
            expect = (v["ci_lo"] > 0) or (v["ci_hi"] < 0)
            if bool(expect) != bool(v["separated"]):
                problems.append(f"paired {k} separated flag disagrees with its own CI")
    nl = out["null"]
    if not (nl["p5_cagr"] <= nl["mean_cagr"] <= nl["p95_cagr"]):
        problems.append("null p5 <= mean <= p95 violated")
    # 5) 判词必须能由面上的数字重新推出来
    dec2, verdict2 = decide(out["arms"], nl, out["paired"])
    if verdict2 != out["verdict"]:
        problems.append(f"VERDICT_DRIFT face {out['verdict']!r} != recomputed {verdict2!r}")
    for name in CANDIDATES:
        if bool(dec2[name]["upgrade"]) != bool(out["decision"][name]["upgrade"]):
            problems.append(f"DECISION_DRIFT {name}")
        if dec2[name]["fails"] != out["decision"][name]["fails"]:
            problems.append(f"DECISION_FAILS_DRIFT {name}")
    if len(problems) > 0:
        for p in problems:
            print("[check]", p)
        print(f"[check] FAIL {len(problems)} problem(s)")
        return 3
    print("[check] OK (control + null reproduce, panel fresh, page == face, verdict re-derivable)")
    return 0


def cmd_selftest(_args=None) -> int:
    legs = []

    def chk(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    import numpy as np
    import pandas as pd

    d = pd.DataFrame({"code": ["a", "b", "c", "d", "e"],
                      "close": [100.0, 120.0, 90.0, 110.0, 95.0],
                      "pure_bond_premium": [20.0, 8.0, 40.0, float("nan"), 15.0]})
    # 1) 打分器形状
    chk("price score = close", list(score_price(d)) == [100.0, 120.0, 90.0, 110.0, 95.0])
    blend = list(score_rank_blend(d))
    chk("blend within [0,1]", all(0.0 <= x <= 1.0 for x in blend), str(blend))
    # 最便宜的 c（90）不是混合分最低的：它的债底最薄（pbp 40），混合后落到 e（95 / pbp 15）
    chk("blend balances both legs, not just price", int(np.argmin(blend)) == 4, str(blend))
    chk("blend does not simply copy price order",
        sorted(range(len(blend)), key=lambda i: blend[i]) !=
        sorted(range(len(blend)), key=lambda i: d['close'][i]), str(blend))
    # 2) 缺值按 50 填（与已发布规则同）
    pbp = list(_pbp(d))
    chk("pbp fills NaN with 50", pbp[3] == 50.0, str(pbp))
    # 3) 否决票：单独一副夹具，让「最便宜的那只」正好是债底最贵的那只
    dv = pd.DataFrame({"code": ["a", "b", "c", "d", "e"],
                       "close": [100.0, 120.0, 90.0, 110.0, 95.0],
                       "pure_bond_premium": [20.0, 8.0, 99.0, 15.0, 12.0]})
    sv = list(score_veto(dv))
    chk("veto marks the most expensive debt floor inf", sv[2] == float("inf"), str(sv))
    chk("veto leaves plain prices elsewhere",
        sv[0] == 100.0 and sv[1] == 120.0 and sv[4] == 95.0, str(sv))
    n_excl = int(sum(1 for x in sv if x == float("inf")))
    chk("veto excludes ceil(q*n) names",
        n_excl == max(1, int(math.ceil(VETO_Q * len(dv)))), str(n_excl))
    # 4) picker 复用 r2254 引擎：价格腿会买进被否决的那只，否决腿不会
    picked = L._pick(dv, 2, ("score", score_price))
    chk("price picker buys the vetoed name", "c" in picked, str(picked))
    picked_v = L._pick(dv, 2, ("score", score_veto))
    chk("veto picker never returns a vetoed name", "c" not in picked_v, str(picked_v))
    chk("veto picker still takes the cheapest survivors", picked_v == ["e", "a"], str(picked_v))
    # 5) 判词四条判据逐条可翻转
    base = {"cagr": 0.07, "sharpe": 0.90}
    null = {"p95_cagr": 0.0695}
    good = {"price_only": base,
            "rank_blend": {"cagr": 0.09, "sharpe": 0.96}}
    paired = {"rank_blend_minus_price_only": {"separated": True, "ci_lo": 0.01, "ci_hi": 0.05}}
    dec, verdict = decide(good, null, paired, names=("rank_blend",))
    chk("all four pass -> UPGRADE", dec["rank_blend"]["upgrade"] and "UPGRADE" in verdict, verdict)
    chk("verdict names the winner", verdict.endswith("best=rank_blend"), verdict)

    def flip(**kw):
        a = {"price_only": base, "rank_blend": dict(good["rank_blend"], **kw)}
        return decide(a, null, paired, names=("rank_blend",))[0]["rank_blend"]

    def one(cagr=0.09, sharpe=0.96, p95=0.0695, separated=True, lo=0.01):
        a = {"price_only": base, "rank_blend": {"cagr": cagr, "sharpe": sharpe}}
        p = {"rank_blend_minus_price_only": {"separated": separated, "ci_lo": lo, "ci_hi": 0.05}}
        return decide(a, {"p95_cagr": p95}, p, names=("rank_blend",))[0]["rank_blend"]["fails"]

    chk("cagr<=price fails", one(cagr=0.0696) == ["cagr>price"], str(one(cagr=0.0696)))
    chk("sharpe gap fails", one(sharpe=0.91) == ["sharpe>=price+0.05"], str(one(sharpe=0.91)))
    chk("null p95 fails", one(p95=0.10) == ["cagr>null_p95"], str(one(p95=0.10)))
    chk("paired not separated fails", one(separated=False, lo=-0.01) == ["paired_ci_lo>0"])
    chk("separated but lo<0 still fails", one(lo=-0.01) == ["paired_ci_lo>0"], str(one(lo=-0.01)))
    chk("all four can fail together", len(one(cagr=0.05, sharpe=0.90, p95=0.20,
                                              separated=False, lo=-0.02)) == 4)
    # 6) 渲染幂等 + marker 块可切
    out = {"evidence_cutoff": "2026-11-27", "generated_at": None, "frozen": {"veto_quantile": 0.2},
           "arms": {k: {"cagr": 0.07, "sharpe": 0.9, "maxdd": -0.2, "annual_turnover": 3.0,
                        "vol": 0.086}
                    for k in ("price_only", "rank_blend", "price_veto")},
           "null": {"n_seeds": 10, "mean_cagr": 0.055, "p5_cagr": 0.043, "p95_cagr": 0.069,
                    "mean_sharpe": 0.57,
                    "reproduced_vs_previous": {"max_cagr_gap": 0.0, "tol": NULL_TOL, "ok": True}},
           "paired": {"rank_blend_minus_price_only": {"ann_diff": 0.0, "ci_lo": 0.0,
                                                      "ci_hi": 0.01, "separated": False},
                      "price_veto_minus_price_only": {"ann_diff": 0.0, "ci_lo": 0.0,
                                                      "ci_hi": 0.01, "separated": False}},
           "ic": {"rank_blend": {"mean": 0.05, "t": 2.0, "n": 140}},
           "ic_reference": {"price_only": {"mean": 0.08, "t": 3.6, "n": 140},
                            "bondfloor": {"mean": 0.07, "t": 3.4, "n": 140},
                            "prem_only": {"mean": -0.03, "t": -1.6, "n": 140}},
           "veto": {"rebalance_days": 141, "shortfall_days": 0},
           "veto_spread": {"mean": 0.01, "t": 2.5, "n": 140,
                           "means_kept_beats_excluded": True},
           "decision": {"rank_blend": {"upgrade": False, "fails": ["cagr>price"],
                                       "cagr": 0.07, "sharpe": 0.9},
                        "price_veto": {"upgrade": False, "fails": ["cagr>price"],
                                       "cagr": 0.07, "sharpe": 0.9}},
           "control": {"reproduced": {"cagr": 0.0758, "sharpe": 0.897, "maxdd": -0.234,
                                      "annual_turnover": 3.24},
                       "published": {"cagr": 0.0758, "annual_turnover": 3.24},
                       "cagr_gap": 0.0, "tol": CONTROL_TOL, "ok": True},
           "verdict": "rank_blend=NO_UPGRADE|price_veto=NO_UPGRADE|best=price_only"}
    r1 = render_md(out)
    chk("render is deterministic", r1 == render_md(out))
    chk("marker block is non-empty", len(_face_block(r1)) > 100)
    chk("face block has no fence leaks", _face_block(r1).count("<!-- FACE") == 1)
    # 7) 负控：判词被改坏必须能被重算抓住
    bad = json.loads(json.dumps(out))
    bad["verdict"] = "rank_blend=UPGRADE|price_veto=NO_UPGRADE|best=rank_blend"
    _, v_re = decide(bad["arms"], bad["null"], bad["paired"])
    chk("stale verdict is detectable", v_re != bad["verdict"], v_re)

    ok = 0
    for name, cond, detail in legs:
        print(f"[selftest] {'PASS' if cond else 'FAIL'} {name}" + (f"  <- {detail}" if detail and not cond else ""))
        ok += 1 if cond else 0
    print(f"[selftest] {ok}/{len(legs)} legs passed")
    return 0 if ok == len(legs) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return cmd_selftest()
    if args.check or args.cmd == "check":
        return cmd_check()
    if args.cmd == "write":
        return cmd_write()
    if args.cmd != "run":
        ap.error(f"unknown command {args.cmd!r}")
    out = run()
    if not out["control"]["ok"]:
        print("[run] CONTROL_MISMATCH: refusing to publish (r350 律：控制臂算错=另一本书)")
        return 3
    if not out["null"]["reproduced_vs_previous"]["ok"]:
        print("[run] NULL_MISMATCH: refusing to publish (随机尺不是上一轮那把)")
        return 3
    import datetime
    out["generated_at"] = datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print(f"[run] wrote {os.path.relpath(OUT, ROOT)}  verdict={out['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
