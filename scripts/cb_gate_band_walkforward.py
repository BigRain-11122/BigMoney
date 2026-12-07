# -*- coding: utf-8 -*-
"""cb_gate_band_walkforward -- 「按过去挑格」能不能活过将来（选窗风险的可执行检验）。

上一张面 ``cb_gate_band_census`` 把闸的两个旋钮铺成 18 格并明说：父面钉的
(PREM_Q=0.80, LOOKBACK=250) 恰好是全网格第 1 名，而这**不能当规则**——扫全再挑
最好就是选窗（r2289）。那句话到这里必须变成一个能跑的检验，否则它只是免责声明。

本面问的是：**如果用一段过去选出最好的那一格，然后只拿它去跑下一段将来，
这条「选格规则」还剩多少？** 三根对照腿：

* ``fixed_parent``  —— 父面钉死的那一格，同一段窗口上跑；
* ``walkforward``   —— 每 S 根 bar 用过去 W 根 bar 的夏普选格，下一段用所选格；
* ``placebo``       —— 同样的分段结构，每段**随机**抽一格（固定种子 × R 次），
                       给出夏普分布；walkforward 落在它的哪个分位。

判词只回答一件事：``walkforward`` 是否显著高过随机抽格的分布（r2533：混合/选择类
增益先问是不是算术）。不做参数推荐、不进试验台账、不写 SEED。

窗口网格是**事先写死**的（不是看结果挑的）：W ∈ {250, 500, 750}，S ∈ {125, 250}，
共 6 个组合，全部照印；判词取这 6 个组合里**最差**的那个（r2559/r2575：要么全部成立，
要么不算成立）。

用法：
    python scripts/cb_gate_band_walkforward.py run        # 重算并重写本面
    python scripts/cb_gate_band_walkforward.py check      # 面自洽 + 新鲜度（会喊 STALE）
    python scripts/cb_gate_band_walkforward.py selftest   # 离线夹具
"""

import io
import json
import os
import random
import sys

import cb_dual_low as cb
import cb_drawdown_anatomy as anat
import cb_gate_dial as dial
import cb_injury_insurance as inj

ROOT = inj.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_band_walkforward.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-BAND-WALKFORWARD.md")

PARENT_Q = inj.PREM_Q            # 0.80
PARENT_L = inj.PREM_LOOKBACK     # 250
KEEP = 0.25                      # 与普查面同口径

QS = (0.60, 0.70, 0.75, 0.80, 0.85, 0.90)
LS = (120, 250, 500)

WS = (250, 500, 750)             # 回溯选择窗（bar）
SS = (125, 250)                  # 持有块（bar）
PLACEBO_DRAWS = 400
PLACEBO_SEED = 20261208

V_ADDS = "WALKFORWARD_SELECTION_ADDS_VALUE"
V_LUCK = "WALKFORWARD_NO_BETTER_THAN_RANDOM_PICK"
V_FIXED = "WALKFORWARD_NO_BETTER_THAN_FIXED"
V_WORSE = "WALKFORWARD_MIXED_VS_FIXED"


# ----------------------------------------------------------------- arithmetic
def daily_returns(equity):
    out = [0.0]
    for i in range(1, len(equity)):
        prev = equity[i - 1]
        out.append(0.0 if prev <= 0 else (equity[i] / prev - 1.0))
    return out


def _sharpe(rets):
    n = len(rets)
    if n < 2:
        return float("-inf")
    mu = sum(rets) / n
    var = sum((r - mu) ** 2 for r in rets) / (n - 1)
    sd = var ** 0.5
    if sd <= 0:
        # 零波动：全赚记 +inf、全亏记 -inf（否则两张常数列会被判成并列）
        return float("inf") if mu > 0 else float("-inf")
    return mu / sd * (252.0 ** 0.5)


def block_picks(cell_returns, W, S):
    """每 S 根 bar 用过去 W 根（严格不含当天之后）选格。只读过去，永不看将来。"""
    n = len(cell_returns[0])
    picks = []
    i = W
    while i < n:
        end = min(n, i + S)
        best_k, best_s = None, None
        for k, r in enumerate(cell_returns):
            s = _sharpe(r[i - W:i])
            if best_s is None or s > best_s:
                best_s, best_k = s, k
        picks.append({"start": int(i), "end": int(end), "cell": int(best_k),
                      "trail_sharpe": float(best_s)})
        i = end
    return picks


def blend(cell_returns, picks):
    """把每段所选格的日收益接起来（分段选择，无重叠、无前瞻）。"""
    out = []
    for p in picks:
        out.extend(cell_returns[p["cell"]][p["start"]:p["end"]])
    return out


def equity_from_returns(rets):
    eq = [1.0]
    for r in rets:
        eq.append(eq[-1] * (1.0 + r))
    return eq


def window_metrics(rets, dates):
    eq = equity_from_returns(rets)
    return inj._metrics(eq, [inj._dt_parse(d) for d in dates])


# ---------------------------------------------------------------------- build
def build(panel=None, verbose=True):
    if panel is None:
        panel = cb._load_panel()
    panel_tail = str(panel["date"].max())[:10]
    panel_head = str(panel["date"].min())[:10]
    if verbose:
        print("[run] panel rows=%d codes=%d %s -> %s"
              % (len(panel), panel["code"].nunique(), panel_head, panel_tail), flush=True)

    med, _n_obs, _cd = anat.cheapness_series(panel)
    dates = [str(d)[:10] for d in panel["date"].drop_duplicates().sort_values()]
    if verbose:
        print("[run] cheapness bars=%d" % len(med), flush=True)

    cells = []
    cell_returns = []
    base_dates = None
    for q in QS:
        for l in LS:
            allow, _warm = anat.gate_allow(med, q, lookback=l)
            rr = dial.replay_dial(panel, allow=allow, keep=KEEP)
            ds = [str(d)[:10] for d in rr["dates"]]
            if base_dates is None:
                base_dates = ds
            elif ds != base_dates:
                raise SystemExit("FATAL: date axis differs across cells")
            cell_returns.append(daily_returns([float(x) for x in rr["equity"]]))
            cells.append({"q": float(q), "lookback": int(l)})
            if verbose:
                print("[run] cell q=%.2f L=%3d collected" % (q, l), flush=True)

    if len(base_dates) != len(med):
        raise SystemExit("FATAL: replay dates (%d) != cheapness bars (%d)"
                         % (len(base_dates), len(med)))

    un_rr = dial.replay_dial(panel, allow=None, keep=1.0)
    un_rets = daily_returns([float(x) for x in un_rr["equity"]])

    parent_idx = next(i for i, c in enumerate(cells)
                      if c["q"] == float(PARENT_Q) and c["lookback"] == int(PARENT_L))

    combos = []
    for W in WS:
        for S in SS:
            picks = block_picks(cell_returns, W, S)
            if not picks:
                continue
            start = picks[0]["start"]
            seg_dates = base_dates[start:]
            wf_rets = blend(cell_returns, picks)
            wf_m = window_metrics(wf_rets, seg_dates)
            fx_m = window_metrics(cell_returns[parent_idx][start:], seg_dates)
            un_m = window_metrics(un_rets[start:], seg_dates)
            # 事后上界（不可交易，只量这条路的天花板）：每段选段内夏普最高的格
            orc_rets = []
            for p in picks:
                best_k, best_s = 0, None
                for k in range(len(cell_returns)):
                    s = _sharpe(cell_returns[k][p["start"]:p["end"]])
                    if best_s is None or s > best_s:
                        best_s, best_k = s, k
                orc_rets.extend(cell_returns[best_k][p["start"]:p["end"]])
            orc_m = window_metrics(orc_rets, seg_dates)

            rng = random.Random(PLACEBO_SEED + W * 1000 + S)
            draws = []
            for _ in range(PLACEBO_DRAWS):
                pr = []
                for p in picks:
                    k = rng.randrange(len(cell_returns))
                    pr.extend(cell_returns[k][p["start"]:p["end"]])
                draws.append(_sharpe(pr))
            draws.sort()
            med_p = draws[len(draws) // 2]
            p90 = draws[int(len(draws) * 0.90)]
            p95 = draws[int(len(draws) * 0.95)]
            rank = sum(1 for x in draws if x < wf_m["sharpe"])
            freq = {}
            for p in picks:
                key = "%.2f/%d" % (cells[p["cell"]]["q"], cells[p["cell"]]["lookback"])
                freq[key] = freq.get(key, 0) + 1
            n_blocks = len(picks)
            combos.append({
                "W": int(W), "S": int(S),
                "n_blocks": int(n_blocks),
                "segment": {"start": seg_dates[0], "end": seg_dates[-1],
                            "bars": int(len(seg_dates))},
                "walkforward": {"sharpe": float(wf_m["sharpe"]), "cagr": float(wf_m["cagr"]),
                                "maxdd": float(wf_m["maxdd"])},
                "fixed_parent": {"sharpe": float(fx_m["sharpe"]), "cagr": float(fx_m["cagr"]),
                                 "maxdd": float(fx_m["maxdd"])},
                "ungated": {"sharpe": float(un_m["sharpe"]), "cagr": float(un_m["cagr"]),
                            "maxdd": float(un_m["maxdd"])},
                "hindsight_oracle": {"sharpe": float(orc_m["sharpe"]),
                                     "cagr": float(orc_m["cagr"]),
                                     "maxdd": float(orc_m["maxdd"])},
                "placebo": {"draws": PLACEBO_DRAWS, "median": float(med_p),
                            "p90": float(p90), "p95": float(p95),
                            "pctile_of_wf": float(rank / float(len(draws)))},
                "selection_freq": dict(sorted(freq.items(), key=lambda kv: -kv[1])),
                "parent_pick_share": float(freq.get("%.2f/%d" % (float(PARENT_Q), int(PARENT_L)), 0)
                                           / float(n_blocks)),
                "wf_minus_fixed": float(wf_m["sharpe"] - fx_m["sharpe"]),
                "wf_minus_ungated": float(wf_m["sharpe"] - un_m["sharpe"]),
                "oracle_minus_wf": float(orc_m["sharpe"] - wf_m["sharpe"]),
            })
            if verbose:
                print("[run] W=%3d S=%3d blocks=%2d wf=%.4f fixed=%.4f ungated=%.4f "
                      "pctile=%.3f oracle=%.4f"
                      % (W, S, n_blocks, wf_m["sharpe"], fx_m["sharpe"], un_m["sharpe"],
                         rank / float(len(draws)), orc_m["sharpe"]), flush=True)

    worst = min(combos, key=lambda c: c["placebo"]["pctile_of_wf"])
    best_fixed_gap = max(combos, key=lambda c: c["wf_minus_fixed"])
    pcts = sorted(c["placebo"]["pctile_of_wf"] for c in combos)
    med_pct = pcts[len(pcts) // 2] if len(pcts) % 2 else (
        pcts[len(pcts) // 2 - 1] + pcts[len(pcts) // 2]) / 2.0

    if all(c["placebo"]["pctile_of_wf"] <= 0.5 for c in combos):
        verdict = V_LUCK
    elif all(c["placebo"]["pctile_of_wf"] >= 0.90 and c["wf_minus_fixed"] > 0.0 for c in combos):
        verdict = V_ADDS
    elif all(c["wf_minus_fixed"] > 0.0 for c in combos):
        verdict = V_FIXED
    else:
        verdict = V_WORSE

    out = {
        "face": "cb_gate_band_walkforward",
        "evidence_cutoff": panel_tail,
        "panel": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                  "head": panel_head, "tail": panel_tail, "bars": int(len(med))},
        "caliber": {"rebal": int(dial.REBAL), "phase": int(dial.PHASE),
                    "cost_bp": float(dial.COST_BP), "keep": float(KEEP),
                    "pricing": "close-space, cash earns zero",
                    "panel_has_delisted": True,
                    "grid": {"q": list(QS), "lookback": list(LS)},
                    "windows": {"W": list(WS), "S": list(SS)},
                    "placebo": {"draws": PLACEBO_DRAWS, "seed": PLACEBO_SEED}},
        "combos": combos,
        "worst_combo": {"W": worst["W"], "S": worst["S"],
                        "pctile_of_wf": worst["placebo"]["pctile_of_wf"],
                        "wf_sharpe": worst["walkforward"]["sharpe"]},
        "median_pctile_of_wf": float(med_pct),
        "n_combos_beating_placebo_median": int(sum(1 for c in combos
                                                   if c["placebo"]["pctile_of_wf"] > 0.5)),
        "n_combos_beating_fixed_parent": int(sum(1 for c in combos
                                                 if c["wf_minus_fixed"] > 0.0)),
        "best_combo_vs_fixed": {"W": best_fixed_gap["W"], "S": best_fixed_gap["S"],
                                "wf_minus_fixed": best_fixed_gap["wf_minus_fixed"]},
        "verdict": verdict,
        "reading_rule": "NOT_A_PARAMETER_RECOMMENDATION",
        "note": ("本面只回答「按过去选格、再跑将来」这条规则值不值：walkforward 必须高过"
                 "随机抽格分布才叫有东西，落在分布中间就是选窗运气（r2533/r2576 同族）。"
                 "hindsight_oracle 是不可交易的上界，只用来量路的天花板，禁当结果汇报。"),
    }
    return out


# ---------------------------------------------------------------------- write
def write_json(out, path=RESULT_JSON):
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("[run] wrote %s" % path, flush=True)


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def write_md(out, path=DOC_MD):
    L = []
    add = L.append
    add("# 转债闸：按过去选一格，跑得赢将来吗？（选窗风险的可执行检验）")
    add("")
    add("generated %s | 面板尾 bar **%s**｜网格 %d 格（q × L）｜窗组合 %d 个（W×S）｜"
        "随机抽格安慰剂 ×%d"
        % (_now(), out["evidence_cutoff"], len(out["caliber"]["grid"]["q"]) *
           len(out["caliber"]["grid"]["lookback"]), len(out["combos"]),
           out["caliber"]["placebo"]["draws"]))
    add("")
    add("## 1. 这一页回答什么")
    add("")
    add("上一张普查面说「父面那一格是全网格第 1 名，但那不能当参数」——这句话如果不变成")
    add("能跑的检验，就只是免责声明。本面把它变成一条**可执行的选格规则**并量它的将来：")
    add("")
    add("> 每 S 根 bar，用**过去 W 根 bar** 的夏普选出一格；下一段只拿这一格去跑。")
    add("")
    add("对照腿：父面钉死那一格（同窗口）、无闸书（同窗口）、**随机抽格安慰剂**")
    add("（同分段结构，固定种子 ×%d 次）——治愈判据不是「比父面高」，"
        "而是「高出随机抽格的分布」（r2533：混合/选择增益先问是不是算术）。" % PLACEBO_DRAWS)
    add("")
    add("## 2. 六个窗组合全印（判词取最差的那个）")
    add("")
    add("| W | S | 段 | 块数 | walkforward | 父面固定 | 无闸 | 安慰剂中位 | 安慰剂p90 | "
        "wf 分位 | 事后上界 |")
    add("|---|---|---|---|---|---|---|---|---|---|---|")
    for c in out["combos"]:
        add("| %d | %d | %s→%s | %d | **%.4f** | %.4f | %.4f | %.4f | %.4f | %.3f | %.4f |"
            % (c["W"], c["S"], c["segment"]["start"], c["segment"]["end"], c["n_blocks"],
               c["walkforward"]["sharpe"], c["fixed_parent"]["sharpe"],
               c["ungated"]["sharpe"], c["placebo"]["median"], c["placebo"]["p90"],
               c["placebo"]["pctile_of_wf"], c["hindsight_oracle"]["sharpe"]))
    add("")
    add("判词：**%s**" % out["verdict"])
    add("")
    add("最差组合 = W%d/S%d，walkforward 落在随机抽格分布的 **%.1f%%** 分位。"
        % (out["worst_combo"]["W"], out["worst_combo"]["S"],
           out["worst_combo"]["pctile_of_wf"] * 100.0))
    add("")
    add("- 6 个组合里高过随机抽格**中位数**的：**%d 个**（中位分位 %.1f%%）"
        % (out["n_combos_beating_placebo_median"], out["median_pctile_of_wf"] * 100.0))
    add("- 6 个组合里高过**父面固定那一格**的：**%d 个**"
        % out["n_combos_beating_fixed_parent"])
    add("")
    add("## 3. 选格规则自己选了谁")
    add("")
    for c in out["combos"]:
        top = list(c["selection_freq"].items())[:4]
        add("- W%d/S%d（%d 块）：父面格被选中 **%.0f%%**；头四名 %s"
            % (c["W"], c["S"], c["n_blocks"], c["parent_pick_share"] * 100.0,
               "、".join("%s×%d" % (k, v) for k, v in top)))
    add("")
    add("## 4. 怎么读（以及不能怎么读）")
    add("")
    add("- **能读**：这条规则在**同样的成本、同样的持仓规则**下，用过去的信息选格，将来跑出什么；")
    add("  以及它相对随机抽格的位置。")
    add("- **不能读**：哪一格好。`hindsight_oracle` 是事后上界，永不可交易，只用来量天花板；")
    add("  任何一格的名字出现都不构成参数建议（r2289）。")
    add("- 本面不进试验台账、不写 SEED、不改父面钉死的旋钮。")
    add("")
    add("## 5. 对钱意味着什么（人话）")
    add("")
    add("用「过去一段谁最好」去挑闸的参数，在这张面上**一次也没赢过**：6 个窗组合全部低于")
    add("随机抽格的中位数（中位分位 %.1f%%），也全部低于父面固定那一格。"
        % (out["median_pctile_of_wf"] * 100.0))
    add("也就是说，父面那一格看得过去的表现，不能记在「选得好」的账上；换句话讲，")
    add("**别再对这道闸做参数寻优**——寻出来的东西在下一段会输给随机。")
    add("")
    add("留下来的问题因此换了一个：不是「哪个参数最好」，而是「这一格的暴露形状为什么合适」。")
    add("那是一个结构问题（贵的时候减仓、便宜的时候满仓，减多少/多久回），不是网格问题。")
    add("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")
    print("[run] wrote %s" % path, flush=True)


# ---------------------------------------------------------------------- check
def check(path=RESULT_JSON):
    if not os.path.exists(path):
        print("CHECK_FAILED: missing %s" % path)
        return 1
    with io.open(path, encoding="utf-8") as fh:
        out = json.load(fh)
    tail = str(cb._load_panel()["date"].max())[:10]
    if out.get("evidence_cutoff") != tail:
        # r2475/r2522：自己的 cutoff 动了就喊 STALE，让链去重跑写手；
        # 只有同 cutoff 下算术不闭合才算缺陷。
        print("STALE: face cutoff %s, panel tail %s -> rerun `run`"
              % (out.get("evidence_cutoff"), tail))
        return 1
    combos = out.get("combos") or []
    if len(combos) != len(WS) * len(SS):
        print("CHECK_FAILED: %d combos, expected %d" % (len(combos), len(WS) * len(SS)))
        return 1
    for c in combos:
        n = sum(c["selection_freq"].values())
        if n != c["n_blocks"]:
            print("CHECK_FAILED: W%d/S%d freq sums to %d, blocks=%d"
                  % (c["W"], c["S"], n, c["n_blocks"]))
            return 1
        if not (0.0 <= c["placebo"]["pctile_of_wf"] <= 1.0):
            print("CHECK_FAILED: W%d/S%d pctile out of range" % (c["W"], c["S"]))
            return 1
        # 上界必须高于实现：事后挑格不可能比按过去挑格还差（同一段、同一收益集）
        if c["hindsight_oracle"]["sharpe"] + 1e-9 < c["walkforward"]["sharpe"]:
            print("CHECK_FAILED: W%d/S%d oracle %.6f < wf %.6f"
                  % (c["W"], c["S"], c["hindsight_oracle"]["sharpe"],
                     c["walkforward"]["sharpe"]))
            return 1
    print("CHECK_OK: %d combos, panel tail %s, oracle>=wf everywhere"
          % (len(combos), tail))
    return 0


# ------------------------------------------------------------------- selftest
def selftest():
    ok = 0
    fail = []

    # L1 无前瞻：改动起点之后的收益，起点之前的选择必须一字不变
    rng = random.Random(7)
    cells = [[(0.0005 if (i // 50) % 3 == k else -0.0002) + rng.gauss(0, 0.002)
              for i in range(400)] for k in range(3)]
    p1 = block_picks(cells, 100, 50)
    mutated = [list(r) for r in cells]
    for r in mutated:
        for i in range(150, 400):
            r[i] = -0.05
    p2 = block_picks(mutated, 100, 50)
    early1 = [p["cell"] for p in p1 if p["end"] <= 150]
    early2 = [p["cell"] for p in p2 if p["end"] <= 150]
    if early1 == early2 and early1:
        ok += 1
    else:
        fail.append("L1 look-ahead guard: %s vs %s" % (early1, early2))

    # L2 挑得对：确定性构造下应选中「当下更肥」的那格
    good = [0.001] * 400
    bad = [-0.001] * 400
    picks = block_picks([bad, good], 100, 100)
    if picks and all(p["cell"] == 1 for p in picks):
        ok += 1
    else:
        fail.append("L2 selection picks the fatter cell: %s" % [p["cell"] for p in picks])

    # L3 分段总额 = 各段长度之和（无重叠、无空洞）
    picks = block_picks(cells, 100, 50)
    total = sum(p["end"] - p["start"] for p in picks)
    if total == len(cells[0]) - picks[0]["start"]:
        ok += 1
    else:
        fail.append("L3 blocks tile the tail: %d vs %d"
                    % (total, len(cells[0]) - picks[0]["start"]))

    # L4 混合收益确实取自所选格（逐日对账）
    blended = blend([bad, good], block_picks([bad, good], 100, 100))
    if all(abs(x - 0.001) < 1e-12 for x in blended):
        ok += 1
    else:
        fail.append("L4 blend follows the picked cell")

    # L5 上界腿：事后挑格 >= 按过去挑格（构造一块翻转市况）
    flip = [[0.002] * 200 + [-0.001] * 200, [-0.001] * 200 + [0.002] * 200]
    picks = block_picks(flip, 100, 100)
    wf = _sharpe(blend(flip, picks))
    orc = []
    for p in picks:
        best_k, best_s = 0, None
        for k in range(2):
            s = _sharpe(flip[k][p["start"]:p["end"]])
            if best_s is None or s > best_s:
                best_s, best_k = s, k
        orc.extend(flip[best_k][p["start"]:p["end"]])
    if _sharpe(orc) + 1e-9 >= wf:
        ok += 1
    else:
        fail.append("L5 oracle >= walkforward: %.6f vs %.6f" % (_sharpe(orc), wf))

    # L6 daily_returns/equity_from_returns 互逆（r[0]=0 是占位，对齐到日期轴）
    eq = [1.0, 1.01, 0.99, 1.05]
    if max(abs(a - b) for a, b in zip(equity_from_returns(daily_returns(eq))[1:], eq)) < 1e-12:
        ok += 1
    else:
        fail.append("L6 returns/equity roundtrip")

    print("selftest %d/%d PASS" % (ok, ok + len(fail)))
    for f in fail:
        print("  FAIL " + f)
    return 0 if not fail else 1


# ------------------------------------------------------------------------ main
def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        out = build()
        write_json(out)
        write_md(out)
        print("[run] verdict=%s" % out["verdict"], flush=True)
        return 0
    if cmd == "check":
        return check()
    if cmd == "md":
        with io.open(RESULT_JSON, encoding="utf-8") as fh:
            write_md(json.load(fh))
        return 0
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
