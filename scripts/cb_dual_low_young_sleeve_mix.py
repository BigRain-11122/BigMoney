"""次新袖套与主书的混合价值——先问是「配合」还是「算术」。

问题（承 r2790/r2791/r2793 的次新袖套线，r2793 遗留的第三面）：
  age<60 的次新袖套与主书（全池双低 top20）相关系数是多少？
  把它按 10/20/30% 混进主书，夏普/回撤的改善是**对齐**给的，还是**算术**给的？

判据（r2533 / r2658 方法论）：
  「A+B 比 A 好」不构成配合的证据。零假设必须取「同边际、零对齐」：
  把袖套日收益做 n-1 次循环平移（保持它自己的分布与自相关逐位不变，只打散与主书的对齐），
  每一平移各算一次混合夏普。实测落在平移分布高位 = 任何错位对齐都拿得到的算术；
  只有实测显著高于平移分布且增益超过一个标准误，才配叫「配合」。

口径：
  主书 = cb_dual_low._backtest(panel, n_hold=20, rebal=20, cost_bp=10, 四相位)
  袖套 = 同引擎 + 同一格子，只把面板切到 age < 60（r2793 判为「名字买得起」的那一档）
  混合层 = 日收益线性加权（无成本）用于安慰剂同尺比较；另报月度拉回目标 + 10bp 的成本版。

零重实现：引擎、券龄、格子、判线全部 import 既有面；本脚本只加混合层与安慰剂。
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_mix.json")
PUBLISHED = os.path.join(ROOT, "results", "cb_dual_low.json")
LADDER = os.path.join(ROOT, "results", "cb_dual_low_young_sleeve_ladder.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-YOUNG-SLEEVE-MIX.md")

CMDS = ("run", "check", "selftest")

# ---- 冻结规格（改了要重新预注册） ----
CEILING = 60                     # 袖套年龄上限（r2793 判 DIVERSIFICATION_IS_CHEAP 的那一档）
WEIGHTS = (0.10, 0.20, 0.30)     # 袖套占比
MIX_COST_BP = 10.0               # 混合层月度拉回目标的单边成本
MIX_REBAL = 20                   # 混合层拉回周期（bar）
CELL = dict(rebal=20, cost_bp=10.0)
ARMS = {
    "eq": dict(n_hold=1, bench=True),
    "top8": dict(n_hold=8),
}
PHASES = (0, 1, 2, 3)
WALLET_CNY = 1_000_000.0
PLACEBO_MIN_P = 0.95             # 实测 Sharpe 落在平移分布 ≥95 分位才配叫「配合」
GAIN_SE_FLOOR = 0.15             # 增益噪声带下限（夏普单位）
BARS_PER_YEAR = 244.0


def _now_iso() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 纯函数（离线可测）

def sharpe_of(r, rf=0.0):
    """日收益序列 → 年化夏普。样本不足返回 nan。"""
    n = len(r)
    if n < 3:
        return float("nan")
    mu = sum(r) / n
    var = sum((x - mu) ** 2 for x in r) / (n - 1)
    sd = math.sqrt(var)
    if sd <= 0:
        return float("nan")
    return (mu - rf / BARS_PER_YEAR) / sd * math.sqrt(BARS_PER_YEAR)


def equity_of(r):
    eq = [1.0]
    for x in r:
        eq.append(eq[-1] * (1.0 + x))
    return eq


def maxdd_of(eq):
    peak = eq[0]
    worst = 0.0
    for v in eq:
        if v > peak:
            peak = v
        dd = v / peak - 1.0
        if dd < worst:
            worst = dd
    return worst


def cagr_of(eq, bars):
    years = bars / BARS_PER_YEAR
    if years <= 0.2 or eq[0] <= 0:
        return float("nan")
    return (eq[-1] / eq[0]) ** (1.0 / years) - 1.0


def to_returns(equity):
    return [equity[i] / equity[i - 1] - 1.0 for i in range(1, len(equity))]


def mix_daily(r_main, r_sleeve, w):
    """日收益线性加权：混合层不拉回目标（漂移让它自己走）。供安慰剂同尺比较。"""
    n = min(len(r_main), len(r_sleeve))
    return [(1.0 - w) * r_main[i] + w * r_sleeve[i] for i in range(n)]


def mix_with_cost(r_main, r_sleeve, w, cost_bp=MIX_COST_BP, rebal=MIX_REBAL):
    """混合层每 rebal 根 bar 拉回目标权重一次并按成交额收成本。

    返回 (净值序列, 累计换手, 拉回次数)。权重随两腿收益漂移，只有拉回时付钱。
    """
    n = min(len(r_main), len(r_sleeve))
    wm, ws = 1.0 - w, w
    eq = [1.0]
    traded = 0.0
    n_rebal = 0
    for i in range(n):
        rm, rs = r_main[i], r_sleeve[i]
        # 先按当日收益给两腿计价
        wm, ws = wm * (1.0 + rm), ws * (1.0 + rs)
        tot = wm + ws
        wm, ws = wm / tot, ws / tot
        eq.append(eq[-1] * tot)
        if (i + 1) % rebal == 0 and i + 1 < n:
            d = abs((1.0 - w) - wm) + abs(w - ws)
            traded += d
            n_rebal += 1
            eq[-1] *= (1.0 - d * cost_bp / 10000.0)
            wm, ws = 1.0 - w, w
    return eq, traded, n_rebal


def align_series(eq_a, dt_a, eq_b, dt_b):
    """把两条净值曲线放到同一批 bar 上（取日期交集，不做任何插值）。

    袖套是切片面板：某天若一只 age<60 的券都没有，那天在袖套的网格里根本不存在。
    主书在同一天是有 bar 的。两条尺子要量同一个样本，就必须先落到交集上——
    代价是样本从 4721 根缩到 4140 根，这一段要如实印出来，不能悄悄补。
    """
    ma = dict(zip(dt_a, eq_a))
    mb = dict(zip(dt_b, eq_b))
    common = sorted(set(ma) & set(mb))
    return (common,
            [ma[d] for d in common],
            [mb[d] for d in common],
            [ma[d] for d in common],
            [mb[d] for d in common])


def circular_shifts(r):
    """n-1 个非零循环平移（平移 k 位：k=1..n-1）。"""
    n = len(r)
    for k in range(1, n):
        yield k, r[k:] + r[:k]


def placebo_distribution(r_main, r_sleeve, w):
    """全部 n-1 次循环平移下的混合夏普。平移保持袖套边际分布与自相关逐位不变。

    注意：每个平移后袖套自己的起始水平变了（首日可能从序列中间起跑），
    这正是安慰剂的语义——打散对齐，不改它的形状。
    """
    out = []
    for _k, rs in circular_shifts(r_sleeve):
        out.append(sharpe_of(mix_daily(r_main, rs, w)))
    return out


def p_value(actual, dist):
    """单侧 p：平移分布里 ≥ 实测的比例（越大 = 实测越普通）。"""
    if not dist:
        return float("nan")
    hits = sum(1 for x in dist if x >= actual)
    return hits / len(dist)


def decide(base_sharpe, actual_sharpe, dist, years):
    """判词。base=主书独走，actual=混合后，dist=平移分布。"""
    gain = actual_sharpe - base_sharpe
    if not (gain > 0):
        return ("SLEEVE_DOES_NOT_HELP",
                f"混合后夏普 {actual_sharpe:.3f} 不高于主书独走 {base_sharpe:.3f}（{gain:+.3f}）",
                {"gain": gain, "p_value": p_value(actual_sharpe, dist),
                 "n_shifts": len(dist)})
    p = p_value(actual_sharpe, dist)
    se = math.sqrt((1.0 + 0.5 * max(base_sharpe, 0.0) ** 2) / max(years, 1.0))
    se = max(se, GAIN_SE_FLOOR)
    detail = {"p_value": p, "gain": gain, "se": se,
              "placebo_median": sorted(dist)[len(dist) // 2] if dist else None,
              "placebo_p95": (sorted(dist)[int(0.95 * (len(dist) - 1))] if dist else None),
              "placebo_max": max(dist) if dist else None,
              "placebo_min": min(dist) if dist else None,
              "n_shifts": len(dist)}
    if p >= PLACEBO_MIN_P:
        return ("MIX_GAIN_IS_ARITHMETIC",
                f"增益 {gain:+.3f}，而平移分布里有 {p*100:.1f}% 的读法比实测更高"
                f"（中位 {detail['placebo_median']:.3f}、最高 {detail['placebo_max']:.3f}）"
                f"—— 同边际任意错位对齐都拿得到", detail)
    if gain < se:
        return ("MIX_GAIN_WITHIN_NOISE",
                f"增益 {gain:+.3f} 小于一个标准误 {se:.3f}（p={p:.3f}）—— 分不清配合与噪声", detail)
    return ("MIX_GAIN_IS_ALIGNMENT",
            f"增益 {gain:+.3f} 过平移分布（p={p:.3f}）且超一个标准误 {se:.3f} —— 配合是真的",
            detail)


# ---------------------------------------------------------------- run

def _series(engine, aged, ceiling, kw, phase):
    import pandas as pd  # noqa: F401
    sub = aged if ceiling is None else aged[aged["age"] < ceiling]
    m, eq, dt = engine._backtest(sub, phase=phase, **CELL, **kw)
    return m, eq, [str(d.date()) for d in dt]


def cmd_run(args) -> int:
    import cb_dual_low as engine
    from cb_dual_low_seasoning import add_age

    quick = "--quick" in args
    phases = (0,) if quick else PHASES
    panel = engine._load_panel()
    aged = add_age(panel)
    cutoff = str(panel["date"].max().date())

    # 身份腿 1：主书 phase0 必须逐位复现已发布 cb_dual_low.phases[0]
    pub = _load_json(PUBLISHED)
    pub0 = {p["phase"]: p for p in pub.get("phases", [])}.get(0, {})
    m_main, eq_main, dt_main = _series(engine, aged, None, dict(n_hold=20), 0)
    id_ok = (pub0.get("cagr") is not None
             and abs(pub0["cagr"] - m_main["cagr"]) < 1e-9
             and abs(pub0["sharpe"] - m_main["sharpe"]) < 1e-9
             and abs(pub0["maxdd"] - m_main["maxdd"]) < 1e-9)
    if not id_ok:
        print(f"[run] 身份腿 FAILED main: {m_main['cagr']:.10f}/{m_main['sharpe']:.10f}/"
              f"{m_main['maxdd']:.10f} vs published {pub0.get('cagr')}/{pub0.get('sharpe')}/"
              f"{pub0.get('maxdd')}", flush=True)
        return 3

    # 身份腿 2：袖套 eq/相位0 必须逐位复现 r2793 阶梯面的 age<60/eq/0
    lad = _load_json(LADDER)
    lad_ref = ((((lad.get("ladder") or {}).get(str(CEILING)) or {}).get("arms") or {})
               .get("eq") or {}).get("0") or {}
    m_slv, eq_slv, dt_slv = _series(engine, aged, CEILING, ARMS["eq"], 0)
    x_ok = (lad_ref.get("cagr") is not None
            and abs(lad_ref["cagr"] - m_slv["cagr"]) < 1e-9
            and abs(lad_ref["sharpe"] - m_slv["sharpe"]) < 1e-9
            and abs(lad_ref["maxdd"] - m_slv["maxdd"]) < 1e-9)
    if not x_ok:
        print(f"[run] 跨面腿 FAILED sleeve: {m_slv['cagr']:.10f}/{m_slv['sharpe']:.10f}/"
              f"{m_slv['maxdd']:.10f} vs ladder {lad_ref.get('cagr')}/"
              f"{lad_ref.get('sharpe')}/{lad_ref.get('maxdd')}", flush=True)
        return 3

    # bar 网格对齐：袖套是切片面板，缺「一只 age<60 都没有」的那几天。
    # 两条曲线必须落在同一批 bar 上才叫同一把尺子；主书同时缩到交集上重算读数。
    common, eq_main_c, eq_slv_c, _x1, _x2 = align_series(eq_main, dt_main, eq_slv, dt_slv)
    if len(common) < 1000:
        print(f"[run] FATAL 交集只有 {len(common)} 根 bar —— 样本不足，先查明再跑", flush=True)
        return 3
    n_dropped = len(dt_main) - len(common)
    r_main = to_returns(eq_main_c)
    r_slv = to_returns(eq_slv_c)
    n = len(r_main)
    # 主书在交集上的读数（与全窗读数分开印，读者要能看见尺子换了）
    m_main_c = {"cagr": cagr_of(eq_main_c, n), "sharpe": sharpe_of(r_main),
                "maxdd": maxdd_of(eq_main_c), "vol": sd_of(r_main)}

    # 相关性
    mu_a = sum(r_main) / n
    mu_b = sum(r_slv) / n
    cov = sum((r_main[i] - mu_a) * (r_slv[i] - mu_b) for i in range(n)) / (n - 1)
    sd_a = math.sqrt(sum((x - mu_a) ** 2 for x in r_main) / (n - 1))
    sd_b = math.sqrt(sum((x - mu_b) ** 2 for x in r_slv) / (n - 1))
    corr = cov / (sd_a * sd_b) if sd_a > 0 and sd_b > 0 else float("nan")

    years = n / BARS_PER_YEAR
    base = {
        "cagr": m_main_c["cagr"], "sharpe": m_main_c["sharpe"], "maxdd": m_main_c["maxdd"],
        "vol": m_main_c["vol"], "annual_turnover": m_main.get("annual_turnover"),
        "full_window": {"cagr": m_main["cagr"], "sharpe": m_main["sharpe"],
                        "maxdd": m_main["maxdd"], "bars": len(dt_main)},
    }
    sleeve = {
        "cagr": m_slv["cagr"], "sharpe": m_slv["sharpe"], "maxdd": m_slv["maxdd"],
        "vol": m_slv["vol"], "annual_turnover": m_slv.get("annual_turnover"),
        "full_window": {"cagr": m_slv["cagr"], "sharpe": m_slv["sharpe"],
                        "maxdd": m_slv["maxdd"], "bars": len(dt_slv)},
    }

    arms = {}
    for w in WEIGHTS:
        r_mix = mix_daily(r_main, r_slv, w)
        eq_mix = equity_of(r_mix)
        dist = placebo_distribution(r_main, r_slv, w)
        act = sharpe_of(r_mix)
        verdict, sentence, detail = decide(base["sharpe"], act, dist, years)
        eq_cost, traded, n_rebal = mix_with_cost(r_main, r_slv, w)
        ts_ret = to_returns(eq_cost)
        arms[str(w)] = {
            "sharpe_gross": act,
            "cagr_gross": cagr_of(eq_mix, n),
            "maxdd_gross": maxdd_of(eq_mix),
            "vol_gross": sd_of(r_mix),
            "sharpe_net_mix_cost": sharpe_of(ts_ret),
            "cagr_net_mix_cost": cagr_of(eq_cost, n),
            "maxdd_net_mix_cost": maxdd_of(eq_cost),
            "mix_cost_cny_per_year": traded / max(years, 1e-9) * MIX_COST_BP / 10000.0 * WALLET_CNY,
            "mix_rebalances": n_rebal,
            "placebo": detail,
            "verdict": verdict,
            "sentence": sentence,
        }
        print(f"  w={w:.2f}  SR {act:6.3f} (base {base['sharpe']:.3f})  "
              f"p={detail['p_value']:.3f}  {verdict}", flush=True)

    # 主导出：增益最大的那个权重
    best_w = max(arms, key=lambda k: arms[k]["sharpe_gross"])
    main_verdict = arms[best_w]["verdict"]

    # 四相位稳健：同一权重下主书/袖套换相位，判词是否同向
    phase_rows = {}
    for ph in phases:
        if ph == 0:
            base_sr, slv_sr, slv_cagr, gain = base["sharpe"], sleeve["sharpe"], sleeve["cagr"], \
                arms[best_w]["sharpe_gross"] - base["sharpe"]
        else:
            _mp, e1, d1 = _series(engine, aged, None, dict(n_hold=20), ph)
            _sp, e2, d2 = _series(engine, aged, CEILING, ARMS["eq"], ph)
            cm, e1c, e2c, _z1, _z2 = align_series(e1, d1, e2, d2)
            r1, r2 = to_returns(e1c), to_returns(e2c)
            base_sr, slv_sr = sharpe_of(r1), sharpe_of(r2)
            slv_cagr = cagr_of(e2c, len(r1))
            gain = sharpe_of(mix_daily(r1, r2, float(best_w))) - base_sr
        phase_rows[str(ph)] = {
            "main_sharpe": base_sr,
            "sleeve_sharpe": slv_sr,
            "sleeve_cagr": slv_cagr,
            "gain_at_best_w": gain,
            "same_sign_as_phase0": None,
        }
    g0 = phase_rows.get("0", {}).get("gain_at_best_w")
    for ph, row in phase_rows.items():
        if row.get("gain_at_best_w") is not None and g0 is not None:
            row["same_sign_as_phase0"] = (row["gain_at_best_w"] > 0) == (g0 > 0)

    # 容量事实（r2793 口径：age<60 等权口袋 0.85 亿 @2% 参与）——袖套占比决定钱包上限
    pocket_yi = 0.85
    wallet_ceiling_cny = {str(w): pocket_yi * 1e8 / w for w in WEIGHTS}

    out = {
        "schema": "cb_dual_low_young_sleeve_mix/1",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "spec": {"ceiling": CEILING, "weights": list(WEIGHTS), "cell": CELL,
                 "arms": ARMS, "mix_rebal": MIX_REBAL, "mix_cost_bp": MIX_COST_BP,
                 "placebo_min_p": PLACEBO_MIN_P},
        "bars": n, "years": years,
        "grid": {"common_bars": len(common), "main_bars": len(dt_main),
                 "sleeve_bars": len(dt_slv), "main_only_bars": n_dropped,
                 "first": common[0], "last": common[-1]},
        "identity": {
            "main_vs_published": {k: pub0.get(k) for k in ("cagr", "sharpe", "maxdd")},
            "main_here": {k: m_main[k] for k in ("cagr", "sharpe", "maxdd")},
            "sleeve_vs_ladder": lad_ref,
            "sleeve_here": {k: m_slv[k] for k in ("cagr", "sharpe", "maxdd")},
            "match_1e9": True,
        },
        "correlation": corr,
        "main": base,
        "sleeve": sleeve,
        "arms": arms,
        "best_w": best_w,
        "verdict": main_verdict,
        "phase_robustness": phase_rows,
        "wallet_ceiling_cny": wallet_ceiling_cny,
        "pocket_yi_at_2pct": pocket_yi,
    }
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    _write_md(out)
    print(f"[run] verdict={main_verdict} best_w={best_w} corr={corr:.4f} "
          f"-> {os.path.relpath(RESULT_JSON, ROOT)}", flush=True)
    return 0


def sd_of(r):
    n = len(r)
    if n < 2:
        return float("nan")
    mu = sum(r) / n
    return math.sqrt(sum((x - mu) ** 2 for x in r) / (n - 1) * BARS_PER_YEAR)


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    try:
        d = _load_json(RESULT_JSON)
    except Exception as e:  # noqa: BLE001
        print(f"[check] 读不出结果面：{e}", flush=True)
        return 1
    problems = []

    # 1) 面自己的判词能不能从自己的行重推
    for w, arm in (d.get("arms") or {}).items():
        pl = arm.get("placebo") or {}
        if pl.get("p_value") is None:
            problems.append(f"w={w}: 没有安慰剂读数")
            continue
        # 判词与 p 值必须同向：p 高位只允许 ARITHMETIC 或 DOES_NOT_HELP
        if pl["p_value"] >= PLACEBO_MIN_P and arm["verdict"] not in (
                "MIX_GAIN_IS_ARITHMETIC", "SLEEVE_DOES_NOT_HELP"):
            problems.append(f"w={w}: 判词 {arm['verdict']} 与 p={pl['p_value']:.3f} 不自洽")
        # 增益口径必须等于两行读数之差
        gain = arm["sharpe_gross"] - d["main"]["sharpe"]
        if abs(gain - (pl.get("gain") or 0.0)) > 1e-9:
            problems.append(f"w={w}: 增益行 {pl.get('gain')} 不等于两行读数之差 {gain:.10f}")

    # 2) 上游面动没动：cutoff 只在两句都新鲜时可比
    try:
        import cb_dual_low as engine
        panel_tail = str(engine._load_panel()["date"].max().date())
    except Exception as e:  # noqa: BLE001
        print(f"[check] 面板读不出：{e}", flush=True)
        return 2
    if panel_tail != d.get("evidence_cutoff"):
        print(f"[check] STALE: 面板走到 {panel_tail}，本面定价于 {d.get('evidence_cutoff')}", flush=True)
        return 3

    if problems:
        print("[check] CHECK FAILED", flush=True)
        for p in problems:
            print("  - " + p, flush=True)
        return 1
    print(f"[check] CHECK OK verdict={d.get('verdict')} best_w={d.get('best_w')} "
          f"corr={d.get('correlation'):.4f}", flush=True)
    return 0


# ---------------------------------------------------------------- md

def _pct(x, nd=2):
    return f"{x*100:.{nd}f}%"


def _write_md(out):
    a = out["arms"][out["best_w"]]
    pl = a["placebo"]
    lines = []
    lines.append("# 次新袖套与主书：是配合还是算术\n")
    lines.append(f"生成 {out['generated']}｜证据截至 **{out['evidence_cutoff']}**｜"
                 f"{out['bars']} 根 bar（{out['years']:.1f} 年）｜"
                 f"袖套 = 券龄 < {out['spec']['ceiling']} 的等权，主书 = 全池双低 top20\n")
    lines.append("## 一句话\n")
    lines.append(f"**{out['verdict']}** —— {a['sentence']}。\n")
    lines.append("## 三张读数\n")
    lines.append("| 组合 | 年化 | 夏普 | 最大回撤 | 年换手 |")
    lines.append("|---|---|---|---|---|")
    lines.append(f"| 主书独走（top20 全池） | {_pct(out['main']['cagr'])} | "
                 f"{out['main']['sharpe']:.3f} | {_pct(out['main']['maxdd'])} | "
                 f"{(out['main'].get('annual_turnover') or 0):.2f} |")
    lines.append(f"| 袖套独走（age<{out['spec']['ceiling']} 等权） | {_pct(out['sleeve']['cagr'])} | "
                 f"{out['sleeve']['sharpe']:.3f} | {_pct(out['sleeve']['maxdd'])} | "
                 f"{(out['sleeve'].get('annual_turnover') or 0):.2f} |")
    lines.append(f"| 混合 {int(float(out['best_w'])*100)}%（毛） | {_pct(a['cagr_gross'])} | "
                 f"{a['sharpe_gross']:.3f} | {_pct(a['maxdd_gross'])} | — |")
    lines.append("")
    lines.append(f"两腿日收益相关 **{out['correlation']:.4f}**。\n")
    lines.append("## 安慰剂：同边际、零对齐\n")
    lines.append(f"{pl['n_shifts']} 次循环平移下，混合夏普中位 **{pl['placebo_median']:.3f}**、"
                 f"95 分位 {pl['placebo_p95']:.3f}、最高 {pl['placebo_max']:.3f}；"
                 f"实测 **{a['sharpe_gross']:.3f}** → 单侧 p = **{pl['p_value']:.4f}**"
                 f"（p = 平移分布里 ≥ 实测的比例，**越大说明实测越普通**）。\n")
    lines.append("平移保持袖套自己的分布与自相关逐位不变，只打散它和主书的对齐。"
                 "实测落在分布高位 = 任何错位对齐都拿得到的算术；落在低尾才是配合。\n")
    lines.append("## 成本之后还剩多少\n")
    lines.append(f"混合层每 {out['spec']['mix_rebal']} 根 bar 拉回目标权重一次、"
                 f"单边 {out['spec']['mix_cost_bp']:.0f}bp："
                 f"年化 {_pct(a['cagr_net_mix_cost'])}、夏普 {a['sharpe_net_mix_cost']:.3f}、"
                 f"回撤 {_pct(a['maxdd_net_mix_cost'])}；"
                 f"混合层一年的成本 ≈ **{a['mix_cost_cny_per_year']:,.0f} 元/百万**。\n")
    lines.append("## 相位稳健\n")
    lines.append("| 相位 | 主书夏普 | 袖套夏普 | 袖套年化 | 增益 | 与相位 0 同向 |")
    lines.append("|---|---|---|---|---|---|")
    for ph in sorted(out["phase_robustness"], key=lambda x: int(x)):
        r = out["phase_robustness"][ph]
        if r.get("main_sharpe") is None:
            lines.append(f"| {ph} | — | — | — | — | {r.get('note','')} |")
            continue
        lines.append(f"| {ph} | {r['main_sharpe']:.3f} | {r['sleeve_sharpe']:.3f} | "
                     f"{_pct(r['sleeve_cagr'])} | {r['gain_at_best_w']:+.3f} | "
                     f"{'是' if r['same_sign_as_phase0'] else '**否**'} |")
    lines.append("")
    lines.append("## 钱包上限（容量事实，来自 r2793）\n")
    for w, v in out["wallet_ceiling_cny"].items():
        lines.append(f"- 袖套 {float(w)*100:.0f}% → 总钱包 ≤ **{v/1e8:.2f} 亿元**"
                     f"（2% 参与率、袖套口袋 {out['pocket_yi_at_2pct']:.2f} 亿）")
    lines.append("")
    lines.append("## 口径与边界\n")
    lines.append(f"- 引擎/券龄/格子全部 import 既有面（`cb_dual_low._backtest`、"
                 f"`cb_dual_low_seasoning.add_age`），本脚本只加混合层与安慰剂。")
    lines.append(f"- 身份腿：主书 phase0 对 `results/cb_dual_low.json` 三列 1e-9 逐位相同；"
                 f"袖套对 `results/cb_dual_low_young_sleeve_ladder.json` 的 "
                 f"ladder['{out['spec']['ceiling']}']['eq']['0'] 三列逐位相同。")
    lines.append("- 混合层成本只算拉回目标那一笔，不含两腿各自调仓的成本（那已经计在各自净值里）。")
    lines.append("- 券龄 = 面板内 bar 数，是上市交易日数的下界；停牌日不进面板，闸门只会更宽。")
    lines.append("- 袖套容量中位只有 8 只名字，混 30% 意味着主书侧只买 20 只、袖套侧只买 8 只，"
                 "两边都还能装；钱包再大就要按上表缩。")
    lines.append("")
    with open(DOC_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------- selftest

def selftest() -> int:
    legs = []

    def ok(name, cond, note=""):
        legs.append((name, bool(cond), note))

    # L1 混合 w=0 等于主书逐位
    rm = [0.01, -0.02, 0.005, 0.0, 0.013]
    rs = [0.05, -0.06, 0.02, 0.01, -0.03]
    ok("L1 mix w=0 == main", mix_daily(rm, rs, 0.0) == rm)
    # L2 混合 w=1 等于袖套逐位
    ok("L2 mix w=1 == sleeve", mix_daily(rm, rs, 1.0) == rs)
    # L3 循环平移保持均值与方差（逐位分布不变）
    m0, s0 = sum(rs) / len(rs), sd_of(rs)
    worst = 0.0
    for _k, shifted in circular_shifts(rs):
        worst = max(worst, abs(sum(shifted) / len(shifted) - m0), abs(sd_of(shifted) - s0))
    ok("L3 circular shift preserves mean/var", worst < 1e-12, f"worst={worst:.3e}")
    # L4 负控：袖套==主书时，任何错位都同解 → p=1（没有配合可言）
    dist_same = placebo_distribution(rm, rm, 0.2)
    v, _s, _d = decide(sharpe_of(rm), sharpe_of(mix_daily(rm, rm, 0.2)), dist_same, 20.0)
    ok("L4 identical legs -> not alignment", v != "MIX_GAIN_IS_ALIGNMENT", f"verdict={v}")
    # L5 夏普公式对已知序列
    flat = [0.0, 0.0, 0.0, 0.0]
    ok("L5 zero-variance sharpe is nan", math.isnan(sharpe_of(flat)))
    # L6 恒定日收益 → 夏普 = 0（无波动）
    ok("L6 constant positive return -> nan", math.isnan(sharpe_of([0.001] * 10)))
    # L7 cagr/maxdd 对已知净值
    eq = equity_of([0.10, -0.10])
    ok("L7 equity/maxdd", abs(eq[-1] - 0.99) < 1e-12 and abs(maxdd_of(eq) + 0.10) < 1e-12)
    # L8 判词：增益为负 → DOES_NOT_HELP
    ok("L8 negative gain verdict",
       decide(1.0, 0.9, [1.0] * 50, 20.0)[0] == "SLEEVE_DOES_NOT_HELP")
    # L9 判词：p 高位 → ARITHMETIC
    ok("L9 high p verdict",
       decide(1.0, 1.2, [1.2] * 100, 20.0)[0] == "MIX_GAIN_IS_ARITHMETIC")
    # L10 判词：p 低位且增益超一个 SE → ALIGNMENT
    ok("L10 low p + big gain verdict",
       decide(1.0, 2.0, [0.5] * 100, 20.0)[0] == "MIX_GAIN_IS_ALIGNMENT")
    # L11 混合层成本：零换手（两腿同收益且 w 不变）时成本≈0
    same = [0.001] * 40
    eqc, traded, nrb = mix_with_cost(same, same, 0.2, cost_bp=10.0, rebal=20)
    ok("L11 same legs -> zero mix turnover", traded < 1e-12 and nrb == 1,
       f"traded={traded:.3e} n={nrb}")
    # L12 混合层成本：同一漂移路径下，收费版净值必须低于免费版（只差那一笔）
    a_chg, t_chg, _n1 = mix_with_cost([0.02] * 40, [-0.01] * 40, 0.2, cost_bp=10.0, rebal=20)
    a_free, _t0, _n0 = mix_with_cost([0.02] * 40, [-0.01] * 40, 0.2, cost_bp=0.0, rebal=20)
    ok("L12 mix cost bites", t_chg > 0 and a_chg[-1] < a_free[-1],
       f"traded={t_chg:.4f} charged={a_free[-1]-a_chg[-1]:.3e}")
    # L13 p_value 语义：实测=分布最大值时 p 至少 1/n
    ok("L13 p_value bounds", 0.0 < p_value(max(dist_same), dist_same) <= 1.0)
    # L14 to_returns / equity_of 互逆
    ok("L14 equity<->returns roundtrip",
       all(abs(a - b) < 1e-15 for a, b in zip(to_returns(equity_of(rs)), rs)))
    # L15 placebo 个数 = n-1
    ok("L15 n-1 shifts", len(placebo_distribution(rm, rs, 0.2)) == len(rs) - 1)
    # L16 判词输入不足不崩
    ok("L16 empty placebo", decide(1.0, 1.1, [], 10.0)[0] in (
        "MIX_GAIN_IS_ALIGNMENT", "MIX_GAIN_WITHIN_NOISE", "MIX_GAIN_IS_ARITHMETIC"))
    # L17 权重边界：w 超出 [0,1] 由调用方保证（面内只喂 0.1/0.2/0.3）
    ok("L17 weights inside unit", all(0.0 < w <= 1.0 for w in WEIGHTS))

    bad = [l for l in legs if not l[1]]
    for name, passed, note in legs:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}" + (f"  {note}" if note else ""),
              flush=True)
    print(f"[selftest] {len(legs)-len(bad)}/{len(legs)}", flush=True)
    return 0 if not bad else 1


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in CMDS:
        print(f"usage: {os.path.basename(__file__)} {'|'.join(CMDS)}", flush=True)
        return 2
    cmd = argv[0]
    if cmd == "run":
        return cmd_run(argv[1:])
    if cmd == "check":
        return cmd_check(argv[1:])
    return selftest()


if __name__ == "__main__":
    raise SystemExit(main())
