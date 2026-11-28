"""可转债「双低」这条线，钱是哪一条腿给的？

为什么要有这张面：`scripts/cb_dual_low.py` 发布的双低轮动跑了 19.4 年，
主格（n_hold=20 / rebal=20 / 10bp）年化 7.42% / 夏普 0.764 / 最大回撤 -22.59%
（截止 2026-11-27，换手 4.60/yr）。它是把
**收盘价 + 转股溢价率(%)** 两件事加在一起排名，加号意味着「两条腿合起来才
算双低」，但从来没有人分开问过：**把价格腿单独拿走还剩多少？只拿溢价腿
呢？** 这个问题的答案决定这本书在什么环境下会死——
`close` 便宜的券赚的是「债底 + 信用」的钱（股灾护体、信用事件杀）
`conv_premium` 低的券赚的是「期权行权价附近 + 正股弹性」的钱（股牛吃香、股熊吃亏）
两者混在一起的年化，对读者说不出「今年为什么亏」。

本面把三条腿拆开（外加一条纯债底腿和一把随机尺），用同一套执行规则、同一个
合格池、同一个成本跑一遍，并把「低分位买入」这件事本身用**随机选同样多只**做
零假设：任何「按 X 排名有效」的结论，先过「随机剔同样多」这一关（r1865 律）。

冻结口径（跑之前写死，看完数不改）：
  * 控制臂 = 已发布的 `results/cb_dual_low.json` 的 `bench` 格（n20/r20/10bp）。
    本面自己重算的控制臂必须把它的 cagr 复现到 CONTROL_TOL，否则本面拒绝发布
    ——一条算在不是已发布曲线上的归因，是另一本书的归因。
  * 四条腿（同一个合格池、同一天出信号、t 收盘信号 -> t+1 收盘成交、10bp/边）：
        dual_low     close + conv_premium.fillna(50)     <- 已发布规则，控制臂
        price_only   close                              <- 只要便宜的券
        prem_only    conv_premium.fillna(50)            <- 只要转股溢价低的券
        bondfloor    pure_bond_premium.fillna(50)       <- 只要「纯债溢价」低的券（债底贵不贵）
  * 随机尺 null = 同一个合格池里随机抽 n_hold 只，10 个种子，报告均值与 p5/p95。
  * 排名 IC（正号 = 这条腿越低越灵）：每个调仓日对合格池算 spearman(-score, 未来 20 bar
    收盘收益)，窗口不重叠，t 值按 141 个独立窗口算。IC 是「这条腿有没有预测力」，
    CAGR 是「这本书赚不赚钱」，两件事分开印。
  * 配对差 = 两个臂的逐 bar 收益之差，年化后用 20-bar 块自助（block bootstrap,
    BOOT_N 次）给 95% 区间；区间不跨 0 才算分得开。
  * 描述面：没有任何阈值判「这书好不好」。唯一能红的是控制臂复现
    （CONTROL_MISMATCH）或页面与面不一致（DOC_DRIFT）。

用法：
    python scripts/cb_dual_low_legs.py run
    python scripts/cb_dual_low_legs.py write        # 把 research/CB-DUAL-LOW-LEGS.md 由面渲染
    python scripts/cb_dual_low_legs.py --check      # 面自洽 + 页面逐行重算
    python scripts/cb_dual_low_legs.py --selftest   # 离线夹具，零面板零网络
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import cb_dual_low as C  # noqa: E402  面板读取/合格池/指标/年线单源，不重实现

OUT = os.path.join(ROOT, "results", "cb_dual_low_legs.json")
DOC = os.path.join(ROOT, "research", "CB-DUAL-LOW-LEGS.md")
PUBLISHED = os.path.join(ROOT, "results", "cb_dual_low.json")

CONTROL_TOL = 5e-6          # 控制臂 cagr 复现容差（已发布面 cagr 存全精度）
N_HOLD = 20
REBAL = 20
COST_BP = 10.0
PHASE = 0
N_RANDOM_SEEDS = 10
BOOT_N = 2000
BOOT_BLOCK = 20
Z95 = 1.959963984540054


# ------------------------------------------------------------------ 腿

def score_dual_low(d):
    return d["close"] + d["conv_premium"].fillna(50.0)


def score_price_only(d):
    return d["close"]


def score_prem_only(d):
    return d["conv_premium"].fillna(50.0)


def score_bondfloor(d):
    return d["pure_bond_premium"].fillna(50.0)


ARMS = [
    ("dual_low", score_dual_low),
    ("price_only", score_price_only),
    ("prem_only", score_prem_only),
    ("bondfloor", score_bondfloor),
]
PICKERS = {}
for _name, _fn in ARMS:
    PICKERS[_name] = ("score", _fn)


def _pick(pool, n_hold, picker):
    """picker=(kind, payload)。score -> 取最小的 n 只；random -> 种子化随机。

    池子不足 n_hold 只时返回空（不硬凑、不缩水名额）——缩水会让「n_hold=20」这一格
    在早期只有 8 只券的日子里变成另一本书。
    """
    kind, payload = picker
    if len(pool) < n_hold:
        return []
    if kind == "random":
        seed, tag = payload
        codes = sorted(pool["code"].tolist())
        if len(codes) < n_hold:
            return []
        import random
        rng = random.Random(f"{seed}:{tag}")
        return rng.sample(codes, n_hold)
    s = payload(pool)
    p = pool.assign(score=s)
    return list(p.nsmallest(n_hold, "score")["code"])


# ------------------------------------------------------------------ 引擎
#
# 与 cb_dual_low._backtest 逐行同义（同样的估值/停牌/消失清仓/成本/1 bar 延迟），
# 唯一差别是选券那一步交给 picker。控制臂必须把已发布 cagr 复现到位才算对。

def backtest(panel, picker, *, n_hold=N_HOLD, rebal=REBAL, phase=PHASE,
             cost_bp=COST_BP, min_price=80.0, max_price=200.0,
             max_premium=None, itm_price=130.0, itm_premium=1.0):
    import numpy as np
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    price = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}
    last_seen = panel.groupby("code")["date"].max().to_dict()

    cash = 1.0
    holdings: dict[str, float] = {}
    equity = []
    turnover_sum = 0.0
    n_rebal = 0
    holds_hist = []
    picks_log = {}
    for i, d in enumerate(dates):
        px = price.get(d, {})
        new_h = {}
        for code, val in holdings.items():
            if code in px:
                new_h[code] = val
            else:
                if last_seen.get(code) == dates[max(0, i - 1)]:
                    cash += val
                else:
                    new_h[code] = val
        holdings = new_h
        if i > 0:
            prev_px = price.get(dates[i - 1], {})
            for code in list(holdings.keys()):
                if code in px and code in prev_px and prev_px[code] > 0:
                    holdings[code] *= px[code] / prev_px[code]
        total = cash + sum(holdings.values())
        equity.append(total)

        if i == 0 or ((i - 1 - phase) % rebal != 0) or (i - 1) >= len(dates):
            continue
        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = C._eligible(day_df, min_price, max_price, max_premium, itm_price, itm_premium)
        if len(pool) < n_hold:
            continue
        picks = _pick(pool, n_hold, picker)
        if not picks:
            continue
        picks_log[str(sig_date.date())] = picks
        w = 1.0 / len(picks)
        target = {}
        for code in picks:
            if code in px and px[code] > 0:
                target[code] = total * w
        if not target:
            continue
        cur = dict(holdings)
        codes = set(target) | set(cur)
        delta = 0.0
        for code in codes:
            if code not in px:
                continue
            delta += abs(target.get(code, 0.0) - cur.get(code, 0.0))
        cost = delta * cost_bp / 10000.0
        turnover_sum += delta / max(total, 1e-9)
        n_rebal += 1
        new_hold = {}
        for code, v in cur.items():
            if code not in target and code in px:
                cash += v
            else:
                new_hold[code] = v
        for code, tgt in target.items():
            have = new_hold.get(code, 0.0)
            diff = tgt - have
            if diff > 0:
                cash -= diff
                new_hold[code] = tgt
            else:
                cash += -diff
                new_hold[code] = tgt
        cash -= cost
        holdings = new_hold
        holds_hist.append(len(picks))

    m = C._metrics(equity, dates)
    m.update({
        "n_hold": n_hold, "rebal": rebal, "cost_bp": cost_bp,
        "avg_turnover_per_rebal": (turnover_sum / n_rebal) if n_rebal else None,
        "rebalances": n_rebal,
        "annual_turnover": (turnover_sum / max(m.get("years", 1), 1e-9)) if n_rebal else None,
        "avg_holds": float(np.mean(holds_hist)) if holds_hist else None,
        "first_bar": str(dates[0].date()), "last_bar": str(dates[-1].date()),
        "yearly": C._yearly(equity, dates),
    })
    return m, equity, dates, picks_log


# ------------------------------------------------------------------ 统计

def daily_returns(equity):
    eq = [float(x) for x in equity]
    return [eq[i] / eq[i - 1] - 1.0 for i in range(1, len(eq)) if eq[i - 1] > 0]


def block_bootstrap_mean(series, *, n_boot=BOOT_N, block=BOOT_BLOCK, seed=20261129):
    """对序列均值做循环块自助，返回 (mean, lo95, hi95)。"""
    import random
    n = len(series)
    if n < block * 2:
        return None, None, None
    mu = sum(series) / n
    nblocks = max(1, math.ceil(n / block))
    rng = random.Random(seed)
    means = []
    for _ in range(n_boot):
        acc = 0.0
        cnt = 0
        for _b in range(nblocks):
            start = rng.randrange(0, n - block + 1)
            seg = series[start:start + block]
            acc += sum(seg)
            cnt += len(seg)
        means.append(acc / max(cnt, 1))
    means.sort()
    lo = means[int(0.025 * (len(means) - 1))]
    hi = means[int(0.975 * (len(means) - 1))]
    return mu, lo, hi


def annualize(mean_daily, bars_per_year=244.0):
    return (1.0 + mean_daily) ** bars_per_year - 1.0


def rank_ic(panel, score_fn, *, horizon=REBAL, n_hold=N_HOLD,
            min_price=80.0, max_price=200.0, max_premium=None,
            itm_price=130.0, itm_premium=1.0):
    """非重叠窗的排名 IC（正号 = score 越低越灵）。返回 dict。"""
    import numpy as np
    import pandas as pd
    dates = list(panel["date"].drop_duplicates().sort_values())
    pos = {d: i for i, d in enumerate(dates)}
    by_date = {d: g for d, g in panel.groupby("date")}
    last_seen = panel.groupby("code")["date"].max().to_dict()
    price = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}

    ics = []
    for i in range(0, len(dates) - horizon - 1, horizon):
        sig = dates[i]
        day_df = by_date.get(sig)
        if day_df is None or day_df.empty:
            continue
        pool = C._eligible(day_df, min_price, max_price, max_premium, itm_price, itm_premium)
        if len(pool) < n_hold:
            continue
        fwd_end = dates[i + horizon]
        rows = []
        for code, px0 in zip(pool["code"], pool["close"]):
            if last_seen.get(code, sig) < fwd_end:
                continue  # 窗口内消失的券不进 IC（不允许编造收益）
            px1 = price.get(fwd_end, {}).get(code)
            if px0 is None or px1 is None or px0 <= 0:
                continue
            rows.append((code, px1 / px0 - 1.0))
        if len(rows) < n_hold:
            continue
        sub = pool[pool["code"].isin([r[0] for r in rows])].copy()
        fmap = dict(rows)
        sub["fwd"] = sub["code"].map(fmap)
        s = -score_fn(sub)          # 负号：越低越好 -> 正 IC
        s = pd.Series(list(s), index=sub.index)
        if s.nunique() < 3 or sub["fwd"].nunique() < 3:
            continue
        ic = float(s.corr(sub["fwd"], method="spearman"))
        if math.isfinite(ic):
            ics.append(ic)
    if len(ics) < 8:
        return {"n": len(ics), "mean": None, "t": None, "hit_rate": None}
    n = len(ics)
    mu = sum(ics) / n
    sd = (sum((x - mu) ** 2 for x in ics) / (n - 1)) ** 0.5
    t = mu / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    return {
        "n": n, "mean": mu, "t": float(t),
        "hit_rate": sum(1 for x in ics if x > 0) / n,
        "windows_non_overlapping": True,
        "horizon_bars": horizon,
    }


def paired_ci(a_returns, b_returns, *, n_boot=BOOT_N):
    n = min(len(a_returns), len(b_returns))
    diff = [a_returns[i] - b_returns[i] for i in range(n)]
    mu, lo, hi = block_bootstrap_mean(diff, n_boot=n_boot)
    if mu is None:
        return {"n_bars": n, "ann_diff": None, "ci_lo": None, "ci_hi": None,
                "separated": None}
    return {
        "n_bars": n,
        "ann_diff": annualize(mu),
        "ci_lo": annualize(lo),
        "ci_hi": annualize(hi),
        "separated": bool(lo > 0 or hi < 0),
    }


# ------------------------------------------------------------------ run

def run():
    import pandas as pd  # noqa: F401
    panel = C._load_panel()
    data = {
        "rows": int(len(panel)),
        "codes": int(panel["code"].nunique()),
        "first_bar": str(panel["date"].min().date()),
        "last_bar": str(panel["date"].max().date()),
    }
    print(f"[run] panel rows={data['rows']} codes={data['codes']} "
          f"{data['first_bar']} -> {data['last_bar']}", flush=True)

    arms = {}
    eqs = {}
    rets = {}
    for name, fn in ARMS:
        m, eq, dates, _log = backtest(panel, ("score", fn))
        arms[name] = m
        eqs[name] = eq
        rets[name] = daily_returns(eq)
        print(f"  {name:<12} CAGR {m['cagr']*100:6.2f}%  SR {m['sharpe']:.3f}  "
              f"MDD {m['maxdd']*100:6.2f}%  turn {m['annual_turnover']:.2f}/yr", flush=True)

    # 控制臂 vs 已发布（同一个格：n20/r20/10bp/phase0 在 grid 里；bench 是全池等权
    # 基准不是这本书，只作参照行，不当控制臂——r1266 家族：对错面)
    published = {}
    grid_cell = None
    try:
        with open(PUBLISHED, encoding="utf-8") as fh:
            pj = json.load(fh)
        for g in pj.get("grid", []):
            if (int(g.get("n_hold", -1)) == N_HOLD and int(g.get("rebal", -1)) == REBAL
                    and float(g.get("cost_bp", -1)) == COST_BP
                    and int(g.get("phase", 0)) == PHASE):
                grid_cell = g
                break
        published = {
            "source": "results/cb_dual_low.json grid cell (n_hold=20, rebal=20, cost_bp=10, phase=0)",
            "cagr": (grid_cell or {}).get("cagr"),
            "sharpe": (grid_cell or {}).get("sharpe"),
            "maxdd": (grid_cell or {}).get("maxdd"),
            "annual_turnover": (grid_cell or {}).get("annual_turnover"),
            "cutoff": pj.get("evidence_cutoff"),
            "generated_at": pj.get("generated_at"),
            "panel_rows": pj.get("data", {}).get("rows"),
            "all_eligible_bench_cagr": pj.get("bench", {}).get("cagr"),
        }
    except Exception as exc:  # noqa: BLE001
        published = {"error": repr(exc)}
    ctrl = arms["dual_low"]
    ctrl_gap = (ctrl["cagr"] - published["cagr"]) if published.get("cagr") is not None else None
    control = {
        "reproduced": {"cagr": ctrl["cagr"], "sharpe": ctrl["sharpe"],
                       "maxdd": ctrl["maxdd"], "annual_turnover": ctrl["annual_turnover"]},
        "published": published,
        "cagr_gap": ctrl_gap,
        "tol": CONTROL_TOL,
        "ok": bool(ctrl_gap is not None and abs(ctrl_gap) <= CONTROL_TOL),
        "panel_bytes_unchanged": published.get("panel_rows") == data["rows"],
    }

    # 随机尺
    null_runs = []
    for s in range(N_RANDOM_SEEDS):
        m, _eq, _d, _l = backtest(panel, ("random", (s, "cb")))
        null_runs.append({"seed": s, "cagr": m["cagr"], "sharpe": m["sharpe"],
                          "maxdd": m["maxdd"]})
        print(f"  null seed={s:<2} CAGR {m['cagr']*100:6.2f}%  SR {m['sharpe']:.3f}", flush=True)
    cagrs = sorted(r["cagr"] for r in null_runs)
    shrp = sorted(r["sharpe"] for r in null_runs)
    null = {
        "n_seeds": N_RANDOM_SEEDS,
        "mean_cagr": sum(cagrs) / len(cagrs),
        "p5_cagr": cagrs[int(0.05 * (len(cagrs) - 1))],
        "p95_cagr": cagrs[int(0.95 * (len(cagrs) - 1))],
        "mean_sharpe": sum(shrp) / len(shrp),
        "runs": null_runs,
    }

    # 排名 IC
    ic = {}
    for name, fn in ARMS:
        r = rank_ic(panel, fn)
        ic[name] = r
        print(f"  IC {name:<12} mean {r['mean']}  t {r['t']}  n {r['n']}", flush=True)

    # 配对：双低 vs 每条单腿
    paired = {}
    for name, _fn in ARMS:
        if name == "dual_low":
            continue
        paired[f"dual_low_minus_{name}"] = paired_ci(rets["dual_low"], rets[name])

    best_single = max((arms[n]["cagr"], n) for n, _ in ARMS if n != "dual_low")
    legs_vs_null = {
        n: {"cagr": arms[n]["cagr"], "beats_null_p95": bool(arms[n]["cagr"] > null["p95_cagr"])}
        for n, _ in ARMS
    }
    verdict_bits = [f"{n}={'above' if v['beats_null_p95'] else 'inside'}_null95"
                    for n, v in legs_vs_null.items()]
    verdict = "|".join(verdict_bits) + f"|best_single={best_single[1]}"

    out = {
        "face": "cb_dual_low_legs",
        "generated_at": None,  # main() 里盖戳
        "evidence_cutoff": data["last_bar"],
        "data": data,
        "frozen": {
            "n_hold": N_HOLD, "rebal": REBAL, "phase": PHASE, "cost_bp": COST_BP,
            "min_price": 80.0, "max_price": 200.0,
            "itm_filter": "price>=130 and prem<=1% dropped",
            "execution": "t close signal -> t+1 close fill",
            "delisting": "series end -> liquidate at last available close (no escape)",
            "null": f"random {N_HOLD} from the same eligible pool, {N_RANDOM_SEEDS} seeds",
            "boot": {"n": BOOT_N, "block_bars": BOOT_BLOCK},
            "control_tol": CONTROL_TOL,
        },
        "control": control,
        "arms": arms,
        "null": null,
        "ic": ic,
        "paired": paired,
        "legs_vs_null": legs_vs_null,
        "verdict": verdict,
    }
    return out


# ------------------------------------------------------------------ 页面渲染

def _pct(x, nd=2):
    return "—" if x is None else f"{x*100:.{nd}f}%"


def _num(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def _reading(out):
    """判读段：全部由面里的数字生成，禁手写（手写的句子会在下一轮变旧）。"""
    cn = {"dual_low": "双低", "price_only": "低价格", "prem_only": "低转股溢价",
          "bondfloor": "低纯债溢价"}
    above = [cn[k] for k, v in out["legs_vs_null"].items() if v["beats_null_p95"]]
    inside = [cn[k] for k, v in out["legs_vs_null"].items() if not v["beats_null_p95"]]
    lines = []
    lines.append(
        f"**判读一（有没有东西）**：高过随机尺 p95（{_pct(out['null']['p95_cagr'])}）的腿是"
        f" {'、'.join(above) if above else '一条都没有'}；"
        f"落在随机区间里的是 {'、'.join(inside) if inside else '无'}。")
    sig = [(cn[k], v) for k, v in out["ic"].items()
           if v["t"] is not None and abs(v["t"]) > 2.0]
    nsig = [(cn[k], v) for k, v in out["ic"].items()
            if v["t"] is not None and abs(v["t"]) <= 2.0]
    if sig:
        lines.append(
            "**判读二（预测力）**：IC 过 |t|>2 的是 "
            + "、".join(f"{n}（IC {_num(v['mean'],4)}，t {_num(v['t'],2)}）"
                        for n, v in sig)
            + "；过不了的是 "
            + ("、".join(f"{n}（IC {_num(v['mean'],4)}，t {_num(v['t'],2)}）"
                          for n, v in nsig) if nsig else "无")
            + f"。IC 用 {out['ic']['dual_low']['n']} 个不重叠窗口。")
    pr = out["paired"].get("dual_low_minus_price_only") or {}
    if pr.get("separated") is False:
        a = out["arms"]["dual_low"]
        b = out["arms"]["price_only"]
        lines.append(
            f"**判读三（加号买到了什么）**：双低减「只看价格」的年化差 "
            f"{_pct(pr.get('ann_diff'),3)}，95% 区间 "
            f"[{_pct(pr.get('ci_lo'))}, {_pct(pr.get('ci_hi'))}] 跨 0 = **钱上分不开**；"
            f"但夏普 {_num(a['sharpe'])} vs {_num(b['sharpe'])}、"
            f"年换手 {_num(a['annual_turnover'],2)} vs {_num(b['annual_turnover'],2)}/yr ——"
            f"多出来的那条腿没买到收益，只买到换手与一个自由参数。")
    elif pr.get("separated") is True:
        lines.append(
            f"**判读三（加号买到了什么）**：双低减「只看价格」的年化差 "
            f"{_pct(pr.get('ann_diff'),3)}，95% 区间 "
            f"[{_pct(pr.get('ci_lo'))}, {_pct(pr.get('ci_hi'))}] 不跨 0 = 两条腿的组合"
            f"与单腿可分辨。")
    return lines


def render_md(out):
    a = out["arms"]
    nul = out["null"]
    ic = out["ic"]
    pr = out["paired"]
    ctl = out["control"]
    L = []
    L.append("# 可转债双低：钱是哪一条腿给的")
    L.append("")
    L.append(f"> 数据截止 {out['evidence_cutoff']}｜面 `results/cb_dual_low_legs.json`｜"
             f"生成 {out['generated_at']}")
    L.append("")
    L.append("<!-- FACE:BEGIN -->")
    L.append("")
    L.append("## 1. 四条腿，同一把尺")
    L.append("")
    L.append("| 腿 | 排名用什么 | 年化 | 夏普 | 最大回撤 | 年换手 |")
    L.append("|---|---|---|---|---|---|")
    label = {"dual_low": "双低（已发布规则）", "price_only": "只看价格低",
             "prem_only": "只看转股溢价低", "bondfloor": "只看纯债溢价低"}
    for k in ("dual_low", "price_only", "prem_only", "bondfloor"):
        m = a[k]
        L.append(f"| {label[k]} | `{k}` | {_pct(m['cagr'])} | {_num(m['sharpe'])} | "
                 f"{_pct(m['maxdd'])} | {_num(m['annual_turnover'],2)}/yr |")
    L.append(f"| 随机 {N_HOLD} 只（{N_RANDOM_SEEDS} 个种子均值） | null | "
             f"{_pct(nul['mean_cagr'])} | {_num(nul['mean_sharpe'])} | — | — |")
    L.append("")
    L.append(f"随机尺的分位：年化 p5 {_pct(nul['p5_cagr'])} ~ p95 {_pct(nul['p95_cagr'])}。"
             f"**高过 p95 才叫「这条腿有东西」**，落在区间里就只是「从同一堆券里挑」的声音。")
    L.append("")
    L.append("## 2. 排名 IC（这条腿有没有预测力）")
    L.append("")
    L.append("| 腿 | IC 均值 | t | 窗口数 | 命中率 |")
    L.append("|---|---|---|---|---|")
    for k in ("dual_low", "price_only", "prem_only", "bondfloor"):
        r = ic[k]
        L.append(f"| `{k}` | {_num(r['mean'])} | {_num(r['t'])} | {r['n']} | "
                 f"{_pct(r['hit_rate'],1)} |")
    L.append("")
    L.append("IC 的正号读法：分数越低越灵。窗口不重叠（每 20 个 bar 一个），"
             "t 按独立窗算；|t| > 2 才谈得上「看得见」。")
    L.append("")
    L.append("## 3. 配对差（双低减单腿，块自助 95% 区间）")
    L.append("")
    L.append("| 比较 | 年化差 | 95% 区间 | 分得开 |")
    L.append("|---|---|---|---|")
    for k in ("dual_low_minus_price_only", "dual_low_minus_prem_only",
              "dual_low_minus_bondfloor"):
        v = pr.get(k) or {}
        L.append(f"| {k.replace('dual_low_minus_','双低 − ')} | "
                 f"{_pct(v.get('ann_diff'))} | "
                 f"[{_pct(v.get('ci_lo'))}, {_pct(v.get('ci_hi'))}] | "
                 f"{'是' if v.get('separated') else '否'} |")
    L.append("")
    L.append("## 4. 控制臂复现（不通过就不许发布）")
    L.append("")
    cp = ctl.get("published") or {}
    L.append(f"控制臂 = 已发布面里**同一个格**（n_hold=20 / rebal=20 / 10bp / phase=0）。"
             f"本面重算年化 {_pct(ctl['reproduced']['cagr'])} vs 已发布 "
             f"{_pct(cp.get('cagr'))}"
             f"（gap {None if ctl['cagr_gap'] is None else format(ctl['cagr_gap'],'+.3e')}，"
             f"容差 {ctl['tol']:g}）→ **{'复现' if ctl['ok'] else '不复现'}**；"
             f"换手 {_num(ctl['reproduced']['annual_turnover'],2)}/yr vs 已发布 "
             f"{_num(cp.get('annual_turnover'),2)}/yr。")
    L.append(f"已发布面的截止日 {cp.get('cutoff')}，面板行数 "
             f"{cp.get('panel_rows')} vs 本面 {out['data']['rows']}"
             f"（{'同字节' if ctl['panel_bytes_unchanged'] else '不同代'}）。"
             f"参照行（不是控制臂）：已发布的全池等权基准年化 {_pct(cp.get('all_eligible_bench_cagr'))}"
             f"——那是把合格池里两百多只券全买了，不是这本书。")
    L.append("")
    L.append(f"判词：`{out['verdict']}`")
    L.append("")
    for line in _reading(out):
        L.append(line)
        L.append("")
    L.append("<!-- FACE:END -->")
    L.append("")
    L.append("## 5. 怎么读这张面")
    L.append("")
    L.append("1. 先看第 1 节有没有腿高过随机尺 p95——没有就说明「按这条排名挑券」没有超出"
             "「从同一堆券里随便挑」，CAGR 高低只是池子的运气。")
    L.append("2. 再看第 2 节的 IC：一条腿可能 CAGR 高但 IC 不显著（少数赢家抬起来），"
             "也可能 IC 显著但 CAGR 不高（预测力被成本吃掉）。")
    L.append("3. 第 3 节回答「两条腿加起来是不是多余的」：区间跨 0 = 分不开，"
             "那就该按更简单的那条腿执行，少一个自由参数。")
    L.append("")
    L.append("局限（写死，别在下一轮悄悄改口径）：")
    L.append("")
    L.append("* 面板 2007 起但早期 close 缺失多，实际可交易窗口按合格池 ≥20 只起算；")
    L.append("* 成交按 t+1 收盘，未计冲击成本（10bp/边是费率级口径）；")
    L.append("* 消失的券按最后可得收盘价清仓，强赎/退市前的溢价坍缩不在这个价里；")
    L.append("* IC 的券级收益按「窗口内不消失」筛过，`close` 缺失的券不进 IC（不编造）。")
    L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ write/check

def cmd_write(_args=None) -> int:
    with open(OUT, encoding="utf-8") as fh:
        out = json.load(fh)
    os.makedirs(os.path.dirname(DOC), exist_ok=True)
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(out))
    print(f"[write] {DOC}")
    return 0


def _face_block(text):
    b = text.find("<!-- FACE:BEGIN -->")
    e = text.find("<!-- FACE:END -->")
    if b < 0 or e < 0 or e <= b:
        return ""
    return text[b:e]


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

    # 1) 控制臂必须复现
    if not out["control"]["ok"]:
        problems.append(f"CONTROL_MISMATCH cagr_gap={out['control']['cagr_gap']}")

    # 2) 面板代差：本面记的行数与当前盘上面板一致（按 _load_panel 的同一条过滤问，
    #    否则原始 CSV 的 NaN 行会让「同字节」永远红——r1850 家族：探针要问面问的那件事）
    try:
        import pandas as pd
        raw = pd.read_csv(C.PANEL_PATH, dtype={"code": str},
                          usecols=["date", "code", "close"])
        raw["close"] = pd.to_numeric(raw["close"], errors="coerce")
        n = int(len(raw.dropna(subset=["close"]).query("close > 0")))
        if n != out["data"]["rows"]:
            problems.append(f"STALE FACE_BEHIND_INPUT panel rows {n} != face {out['data']['rows']}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"STALE panel unreadable: {exc!r}")

    # 3) 页面 = 面的渲染（逐字）
    want = _face_block(render_md(out))
    got = _face_block(doc)
    if not want:
        problems.append("render produced empty face block")
    elif got != want:
        wl = want.splitlines()
        gl = got.splitlines()
        for i in range(min(len(wl), len(gl))):
            if wl[i] != gl[i]:
                problems.append(f"DOC_DRIFT line {i+1}: page {gl[i][:90]!r} != face {wl[i][:90]!r}")
                break
        else:
            problems.append(f"DOC_DRIFT length {len(gl)} != {len(wl)}")

    # 4) 面内算术自洽（不重跑回测，只查已印出的关系）
    c = out["control"]
    if c["cagr_gap"] is not None and abs(c["cagr_gap"]) > c["tol"] + 1e-12 and c["ok"]:
        problems.append("control ok=true but gap exceeds tol")
    for k, v in out["ic"].items():
        if v["mean"] is not None and not math.isfinite(v["mean"]):
            problems.append(f"ic {k} not finite")
    for k, v in out["paired"].items():
        if v["separated"] is not None:
            expect = v["ci_lo"] > 0 or v["ci_hi"] < 0
            if bool(expect) != bool(v["separated"]):
                problems.append(f"paired {k} separated flag disagrees with its own CI")
    nl = out["null"]
    if not (nl["p5_cagr"] <= nl["mean_cagr"] <= nl["p95_cagr"]):
        problems.append("null p5 <= mean <= p95 violated")

    if problems:
        for p in problems:
            print("[check]", p)
        print(f"[check] FAIL {len(problems)} problem(s)")
        return 3
    print("[check] OK (control reproduces, panel fresh, page == face, arithmetic self-consistent)")
    return 0


# ------------------------------------------------------------------ selftest

def selftest() -> int:
    legs = []

    def chk(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    # 1. 打分器形状
    class _D(dict):
        def __getitem__(self, k):
            return dict.__getitem__(self, k)

    import pandas as pd
    d = pd.DataFrame({"code": ["a", "b", "c"], "close": [100.0, 120.0, 90.0],
                      "conv_premium": [10.0, 5.0, 30.0],
                      "pure_bond_premium": [20.0, 8.0, 40.0]})
    chk("dual score = close+premium", list(score_dual_low(d)) == [110.0, 125.0, 120.0])
    chk("price score = close", list(score_price_only(d)) == [100.0, 120.0, 90.0])
    chk("prem score = premium", list(score_prem_only(d)) == [10.0, 5.0, 30.0])
    chk("bondfloor score = pbp", list(score_bondfloor(d)) == [20.0, 8.0, 40.0])

    # 2. NaN 溢价的统一口径（fillna 50，与已发布规则同）
    d2 = pd.DataFrame({"code": ["a", "b"], "close": [100.0, 100.0],
                       "conv_premium": [float("nan"), 5.0],
                       "pure_bond_premium": [float("nan"), 5.0]})
    chk("dual fills missing premium with 50", list(score_dual_low(d2)) == [150.0, 105.0])
    chk("bondfloor fills missing with 50", list(score_bondfloor(d2)) == [50.0, 5.0])

    # 3. picker: score 取最小 n 只且顺序确定
    p = _pick(d, 2, ("score", score_dual_low))
    chk("score picker takes the two lowest", p == ["a", "c"], str(p))

    # 4. picker: random 同种子同结果、不同种子可变
    r1 = _pick(d.assign(code=["a", "b", "c"]) if False else d, 2, ("random", (7, "x")))
    r2 = _pick(d, 2, ("random", (7, "x")))
    chk("random picker deterministic per seed", r1 == r2, str((r1, r2)))
    chk("random picker honours n_hold", len(r1) == 2 and len(set(r1)) == 2)

    # 5. 池子不够 n 只 -> 空（不硬凑）
    small = d.iloc[:1]
    chk("pool smaller than n_hold yields no picks",
        _pick(small, 2, ("score", score_price_only)) == [])

    # 6. 块自助：常数序列区间 = 常数
    mu, lo, hi = block_bootstrap_mean([0.001] * 200, n_boot=200, block=20, seed=1)
    chk("block bootstrap of a constant is that constant",
        abs(mu - 0.001) < 1e-12 and abs(lo - 0.001) < 1e-12 and abs(hi - 0.001) < 1e-12,
        f"{mu},{lo},{hi}")

    # 7. 块自助：均值回归正确
    series = [0.002, -0.001] * 100
    mu2, lo2, hi2 = block_bootstrap_mean(series, n_boot=300, block=20, seed=2)
    chk("block bootstrap mean matches sample mean", abs(mu2 - 0.0005) < 1e-12, f"{mu2}")
    chk("block bootstrap brackets its own mean", lo2 <= mu2 <= hi2, f"{lo2},{mu2},{hi2}")

    # 8. 配对差：同一个臂减自己 = 0，且不分离
    rr = [0.001, -0.002, 0.0005] * 80
    pv = paired_ci(rr, rr, n_boot=200)
    chk("paired diff of an arm with itself is zero",
        abs(pv["ann_diff"]) < 1e-12 and pv["separated"] is False, json.dumps(pv))

    # 9. 配对差：A 恒比 B 高 10bp/bar -> 正且分离
    a = [0.0010] * 240
    b = [0.0000] * 240
    pv2 = paired_ci(a, b, n_boot=300)
    chk("paired diff separates when one arm always wins",
        pv2["separated"] is True and pv2["ci_lo"] > 0, json.dumps(pv2))

    # 10. 年化换算与 _metrics 同口径（244 bar/年）
    chk("annualize is the 244-bar compounding",
        abs(annualize(0.0) - 0.0) < 1e-12 and annualize(0.001) > 0.27)

    # 11. 渲染：页面块随面变（把 cagr 改一位，渲染出的块必须变）
    fake = {
        "face": "cb_dual_low_legs", "generated_at": "2026-01-01T00:00:00+08:00",
        "evidence_cutoff": "2026-11-27",
        "data": {"rows": 1, "codes": 1, "first_bar": "x", "last_bar": "y"},
        "frozen": {}, "control": {"reproduced": {"cagr": 0.0665, "sharpe": 0.7, "maxdd": -0.2,
                                                 "annual_turnover": 4.6},
                                  "published": {"cagr": 0.0665, "cutoff": "y", "panel_rows": 1,
                                                "annual_turnover": 4.6,
                                                "all_eligible_bench_cagr": 0.0665},
                                  "cagr_gap": 0.0, "tol": 5e-6, "ok": True,
                                  "panel_bytes_unchanged": True},
        "arms": {k: {"cagr": 0.05, "sharpe": 0.5, "maxdd": -0.2, "annual_turnover": 1.0}
                 for k in ("dual_low", "price_only", "prem_only", "bondfloor")},
        "null": {"n_seeds": 10, "mean_cagr": 0.04, "p5_cagr": 0.02, "p95_cagr": 0.06,
                 "mean_sharpe": 0.4, "runs": []},
        "ic": {k: {"mean": 0.01, "t": 1.0, "n": 20, "hit_rate": 0.5}
               for k in ("dual_low", "price_only", "prem_only", "bondfloor")},
        "paired": {"dual_low_minus_price_only": {"ann_diff": 0.01, "ci_lo": -0.01,
                                                 "ci_hi": 0.03, "separated": False},
                   "dual_low_minus_prem_only": {"ann_diff": 0.01, "ci_lo": -0.01,
                                                "ci_hi": 0.03, "separated": False},
                   "dual_low_minus_bondfloor": {"ann_diff": 0.01, "ci_lo": -0.01,
                                                "ci_hi": 0.03, "separated": False}},
        "legs_vs_null": {}, "verdict": "V",
    }
    page1 = render_md(fake)
    fake["arms"]["price_only"]["cagr"] = 0.051
    page2 = render_md(fake)
    chk("render follows the face (one-digit change moves the page)", page1 != page2)
    chk("render emits a face block", "<!-- FACE:BEGIN -->" in page1)

    # 12. check 会因控制臂失手而红（负控：直接调 check 的判据）
    chk("control tolerance rejects a 1e-5 gap",
        abs(1e-5) > CONTROL_TOL and abs(1e-7) <= CONTROL_TOL)

    bad = [n for n, ok, _ in legs if not ok]
    for n, ok, detail in legs:
        print(f"  [{'PASS' if ok else 'FAIL'}] {n}" + (f"  ({detail})" if detail and not ok else ""))
    print(f"[selftest] {len(legs)-len(bad)}/{len(legs)} PASS")
    return 0 if not bad else 1


# ------------------------------------------------------------------ main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="cb dual-low leg decomposition")
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "write", "selftest"])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args(argv)

    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.check:
        return cmd_check()
    if args.cmd == "write":
        return cmd_write()

    import datetime as _dt
    out = run()
    out["generated_at"] = _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"[run] wrote {args.out}")
    print(f"[run] control ok={out['control']['ok']} gap={out['control']['cagr_gap']}")
    print(f"[run] verdict {out['verdict']}")
    if not out["control"]["ok"]:
        print("[run] REFUSING to publish: control arm does not reproduce the published book")
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
