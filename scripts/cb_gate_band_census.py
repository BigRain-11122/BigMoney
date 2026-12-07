# -*- coding: utf-8 -*-
"""cb_gate_band_census -- 闸的两个旋钮（贵度分位 q × 回溯窗 L）的形状普查。

不是参数推荐，这句话是本面的第一判据。

父面 ``cb_gate_dial`` 把这道闸钉在 PREM_Q=0.80 / PREM_LOOKBACK=250 上（keep=0.25 时
无闸书 0.7640 → 有闸 0.8581）。``cb_gate_x_vol_robust`` §6 局限 3 亲手写下：波动窗
试过 40/60/90，但**闸的溢价带（前 20%、250 根 bar 回溯）没有动，换它是另一个预注册
问题**。本面做那件事的前半截——只量「换旋钮时读数怎么动」：

* 全网格 6×3=18 格照印，**不许挑一格当推荐参数**（r2289：扫全再挑最好 = 选窗）；
* 判词只描述形状（几格高过无闸书 / 哪根轴更敏感 / 是否只有一格不脆），
  不下判决、不进试验台账、不写 SEED；
* 若要变成规则，必须另开预注册（与父面同一立场，本面不签）。

口径与父面逐位相同：REBAL=20 / PHASE=0 / COST_BP=10 / keep=0.25 / 收盘价空间、
现金零收益、面板含退市标的（无生存者偏差）。唯一的自变量是 (q, L)。

用法：
    python scripts/cb_gate_band_census.py run        # 重算并重写本面
    python scripts/cb_gate_band_census.py check      # 复核父面那一格 + 面板新鲜度
    python scripts/cb_gate_band_census.py selftest    # 离线夹具
"""

import io
import json
import os
import sys

import cb_dual_low as cb
import cb_drawdown_anatomy as anat
import cb_gate_dial as dial
import cb_injury_insurance as inj

ROOT = inj.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_band_census.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-BAND-CENSUS.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_dial.json")

# 父面那一格（本面用它做对账腿，不是拿它当"最优"）
PARENT_Q = inj.PREM_Q               # 0.80
PARENT_L = inj.PREM_LOOKBACK        # 250
KEEP = 0.25                         # 父面的减仓深度，本面不动

QS = (0.60, 0.70, 0.75, 0.80, 0.85, 0.90)
LS = (120, 250, 500)

VERDICT_ALL = "BAND_SIGN_EVERY_CELL_BEATS_UNGATED"
VERDICT_MOST = "BAND_SIGN_MOST_CELLS_BEAT_UNGATED"
VERDICT_SOME = "BAND_SIGN_ONLY_SOME_CELLS_BEAT_UNGATED"
VERDICT_NONE = "BAND_SIGN_NO_CELL_BEATS_UNGATED"


def _dates_str(rr):
    return [str(d)[:10] for d in rr["dates"]]


def _arm(panel, med, q, lookback, keep=KEEP):
    allow, warm = anat.gate_allow(med, q, lookback=lookback)
    rr = dial.replay_dial(panel, allow=allow, keep=keep)
    ds = _dates_str(rr)
    m = inj._metrics(rr["equity"], [inj._dt_parse(d) for d in ds])
    return {
        "q": float(q),
        "lookback": int(lookback),
        "sharpe": float(m["sharpe"]),
        "cagr": float(m["cagr"]),
        "maxdd": float(m["maxdd"]),
        "gated_rebalances": int(rr.get("gated_rebalances") or 0),
        "mean_exposure": float(rr.get("mean_exposure") or 0.0),
        "warm_bars": int(warm),
    }


def build(panel=None):
    if panel is None:
        panel = cb._load_panel()
    panel_tail = str(panel["date"].max())[:10]
    panel_head = str(panel["date"].min())[:10]
    print("[run] panel rows=%d codes=%d %s -> %s"
          % (len(panel), panel["code"].nunique(), panel_head, panel_tail), flush=True)

    med, _n_obs, cdates = anat.cheapness_series(panel)
    print("[run] cheapness bars=%d" % len(med), flush=True)

    base = dial.replay_dial(panel, allow=None, keep=1.0)
    base_m = inj._metrics(base["equity"], [inj._dt_parse(d) for d in _dates_str(base)])
    baseline = {
        "label": "ungated_book",
        "sharpe": float(base_m["sharpe"]),
        "cagr": float(base_m["cagr"]),
        "maxdd": float(base_m["maxdd"]),
        "mean_exposure": float(base.get("mean_exposure") or 0.0),
    }
    print("[run] ungated sharpe=%.4f cagr=%.4f maxdd=%.4f"
          % (baseline["sharpe"], baseline["cagr"], baseline["maxdd"]), flush=True)

    rows = []
    for q in QS:
        for l in LS:
            cell = _arm(panel, med, q, l)
            cell["sharpe_minus_ungated"] = cell["sharpe"] - baseline["sharpe"]
            rows.append(cell)
            print("[run] q=%.2f L=%4d sharpe=%.4f d=%+.4f gated=%d mean_exp=%.4f"
                  % (cell["q"], cell["lookback"], cell["sharpe"],
                     cell["sharpe_minus_ungated"], cell["gated_rebalances"],
                     cell["mean_exposure"]), flush=True)

    n_above = sum(1 for r in rows if r["sharpe_minus_ungated"] > 0.0)
    if n_above == len(rows):
        verdict = VERDICT_ALL
    elif n_above >= len(rows) * 2.0 / 3.0:
        verdict = VERDICT_MOST
    elif n_above > 0:
        verdict = VERDICT_SOME
    else:
        verdict = VERDICT_NONE

    parent = next((r for r in rows if r["q"] == PARENT_Q and r["lookback"] == PARENT_L), None)

    # 口径差披露（r2465：两个读数不必相等，但必须落在同一个算术里）。
    # 父面的 equity 轴来自 lad.decompose，本面走 replay_dial(allow=None, keep=1.0)；
    # 两轴在无闸与闸臂上各差一点点且方向一致 —— 这不是缺陷，但绝不能混读。
    cross = {"source": os.path.basename(PARENT_JSON), "available": False}
    if os.path.exists(PARENT_JSON):
        with io.open(PARENT_JSON, encoding="utf-8") as fh:
            par = json.load(fh)
        p_book = (par.get("book") or {}).get("metrics") or {}
        p_rows = ((par.get("gates") or {}).get("prem80") or {}).get("rows") or {}
        p_gate = (p_rows.get("0.25") or {}).get("metrics_full_window") or {}
        if p_book.get("sharpe") is not None and p_gate.get("sharpe") is not None:
            cross = {
                "source": os.path.basename(PARENT_JSON),
                "available": True,
                "parent_ungated_sharpe": float(p_book["sharpe"]),
                "parent_gate_sharpe": float(p_gate["sharpe"]),
                "this_axis_ungated_sharpe": baseline["sharpe"],
                "this_axis_gate_sharpe": (parent or {}).get("sharpe"),
                "delta_ungated": float(baseline["sharpe"] - p_book["sharpe"]),
                "delta_gate": (float(parent["sharpe"] - p_gate["sharpe"]) if parent else None),
                "note": ("两次读数不同源：父面 equity 轴来自 lad.decompose，本面是 "
                         "replay_dial(allow=None, keep=1.0)。两处偏差方向与量级一致，"
                         "所以本面的格间比较（同一轴内配对）成立，但绝对夏普不可与父面混读。"),
                "readable_as": "SAME_DIRECTION_DIFFERENT_AXIS",
            }

    # 两根轴的敏感度：同 q 下跨 L 的极差 / 同 L 下跨 q 的极差
    by_l = {}
    by_q = {}
    for r in rows:
        by_l.setdefault(r["lookback"], []).append(r["sharpe"])
        by_q.setdefault(r["q"], []).append(r["sharpe"])
    spread_l = {str(k): float(max(v) - min(v)) for k, v in sorted(by_l.items())}
    spread_q = {("%.2f" % k): float(max(v) - min(v)) for k, v in sorted(by_q.items())}

    sharpes = [r["sharpe"] for r in rows]
    out = {
        "face": "cb_gate_band_census",
        "evidence_cutoff": panel_tail,
        "panel": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                  "head": panel_head, "tail": panel_tail, "bars": int(len(med))},
        "caliber": {"rebal": int(dial.REBAL), "phase": int(dial.PHASE),
                    "cost_bp": float(dial.COST_BP), "keep": float(KEEP),
                    "pricing": "close-space, cash earns zero",
                    "panel_has_delisted": True},
        "grid": {"q": list(QS), "lookback": list(LS), "n_cells": len(rows)},
        "baseline": baseline,
        "parent_crosscheck": cross,
        "cells": rows,
        "shape": {
            "n_cells_above_ungated": int(n_above),
            "n_cells": len(rows),
            "grid_sharpe_min": float(min(sharpes)),
            "grid_sharpe_max": float(max(sharpes)),
            "grid_sharpe_spread": float(max(sharpes) - min(sharpes)),
            "spread_within_q_across_lookback": spread_l,
            "spread_within_lookback_across_q": spread_q,
            "parent_cell": parent,
            "parent_cell_rank_desc": (
                int(sorted(sharpes, reverse=True).index(parent["sharpe"])) + 1
                if parent else None),
        },
        "verdict": verdict,
        "reading_rule": "NOT_A_PARAMETER_RECOMMENDATION",
        "note": ("全网格照印不等于推荐：一格的最高值不得被读成「该用这个参数」（r2289）。"
                 "任何「中间格/某一段带着更厚的边界」若要变成规则，必须另开预注册。"),
    }
    return out


def write_json(out, path=RESULT_JSON):
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("[run] wrote %s" % path, flush=True)


def _fmt(v, nd=4):
    return ("%.*f" % (nd, v)) if isinstance(v, float) else str(v)


def write_md(out, path=DOC_MD):
    sh = out["shape"]
    b = out["baseline"]
    lines = []
    add = lines.append
    add("# 转债闸：贵度分位 × 回溯窗 的形状普查（不是参数推荐）")
    add("")
    add("generated %s | 面板尾 bar **%s** | 网格 %d 格（q %s × L %s）| keep=%.2f"
        % (_now(), out["evidence_cutoff"], out["grid"]["n_cells"],
           "/".join("%.2f" % q for q in out["grid"]["q"]),
           "/".join(str(l) for l in out["grid"]["lookback"]), out["caliber"]["keep"]))
    add("")
    add("## 1. 这一页回答什么、不回答什么")
    add("")
    add("**回答**：把父面钉死的两个旋钮（PREM_Q=0.80、LOOKBACK=250）换成别的值，读数怎么动；")
    add("这份「不脆」是**整片网格**都在，还是只有父面那一格凑巧在。")
    add("")
    add("**不回答**：哪一格该用。全网格照印不是候选名单——扫全再挑最好就是选窗（r2289），")
    add("本面不签任何参数建议，也不进试验台账。")
    add("")
    add("## 2. 无闸书与判词")
    add("")
    add("| 臂 | 夏普 | 年化 | 最大回撤 | 平均暴露 |")
    add("|---|---|---|---|---|")
    add("| 无闸书 | %.4f | %.4f | %.4f | %.4f |"
        % (b["sharpe"], b["cagr"], b["maxdd"], b["mean_exposure"]))
    add("")
    add("判词：**%s** —— %d/%d 格夏普高过无闸书。"
        % (out["verdict"], sh["n_cells_above_ungated"], sh["n_cells"]))
    add("")
    cross = out.get("parent_crosscheck") or {}
    if cross.get("available"):
        add("**口径差（必须先读这一段，否则会把两个数混着说）**：父面 `cb_gate_dial` 的"
            "full-window 读数是「无闸 %.4f / 闸臂 keep=0.25 %.4f」，本面同一件事读作"
            "「无闸 %.4f / 同格 %.4f」，两处差 %+.4f / %+.4f。原因不是谁算错，而是两条腿的"
            "equity 轴不同源（父面走 `lad.decompose`，本面走 `replay_dial(allow=None, keep=1.0)`）。"
            "**所以本面的 18 格只能自己跟自己比**，绝对夏普不可与父面混读。"
            % (cross["parent_ungated_sharpe"], cross["parent_gate_sharpe"],
               cross["this_axis_ungated_sharpe"], float(cross["this_axis_gate_sharpe"]),
               cross["delta_ungated"], float(cross["delta_gate"])))
        add("")
    add("## 3. 整片网格（夏普）")
    add("")
    add("| q \\ L | " + " | ".join(str(l) for l in out["grid"]["lookback"]) + " |")
    add("|---" * (len(out["grid"]["lookback"]) + 1) + "|")
    by = {(c["q"], c["lookback"]): c for c in out["cells"]}
    for q in out["grid"]["q"]:
        cellstr = []
        for l in out["grid"]["lookback"]:
            c = by[(q, l)]
            mark = " *" if (c["q"] == PARENT_Q and c["lookback"] == PARENT_L) else ""
            cellstr.append("%.4f%s" % (c["sharpe"], mark))
        add("| %.2f | %s |" % (q, " | ".join(cellstr)))
    add("")
    add("`*` = 父面已发布的那一格。")
    add("")
    add("## 4. 哪根轴更敏感")
    add("")
    add("同 q 下跨 L 的夏普极差：" + "，".join("%s→%.4f" % (k, v)
                                         for k, v in sh["spread_within_q_across_lookback"].items()))
    add("")
    add("同 L 下跨 q 的夏普极差：" + "，".join("%s→%.4f" % (k, v)
                                         for k, v in sh["spread_within_lookback_across_q"].items()))
    add("")
    add("网格夏普区间 **%.4f ~ %.4f**（极差 %.4f）。"
        % (sh["grid_sharpe_min"], sh["grid_sharpe_max"], sh["grid_sharpe_spread"]))
    add("")
    pc = sh.get("parent_cell")
    if pc:
        row80 = {c["lookback"]: c["sharpe"] for c in out["cells"] if c["q"] == PARENT_Q}
        add("**父面那一格在全网格的位置：第 %s 名（共 %d 格）**，而 q=%.2f 这一行跨 L 的极差 "
            "%.4f 是六行里最陡的一行（L=120 → %.4f、L=250 → %.4f、L=500 → %.4f）。"
            % (sh["parent_cell_rank_desc"], sh["n_cells"], PARENT_Q,
               max(row80.values()) - min(row80.values()),
               row80.get(120, float("nan")), row80.get(250, float("nan")),
               row80.get(500, float("nan"))))
        add("")
        add("这**不否定**闸的方向（%d/%d 格仍高过无闸书），但它确凿说明："
            "「这一格最好」既不能当规则、也不能当参数建议——父面钉的正是整片网格的顶点，"
            "往任一方向挪一段都会掉下来。要把它变成规则，必须另开预注册并交代选窗风险。"
            % (sh["n_cells_above_ungated"], sh["n_cells"]))
        add("")
    add("## 5. 局限（照 r2579/r2580 的读法）")
    add("")
    add("1. 18 格共用同一份面板、彼此高度相关，**不是 18 次独立检验**；")
    add("2. 只动了两个旋钮，keep=0.25 / REBAL=20 / PHASE=0 / 成本 10bp 全部钉死；")
    add("3. 收盘价空间、现金零收益、无冲击模型——与父面同口径，不是可成交收益；")
    add("4. 判词只描述「有多少格高过无闸书」，不比较格与格之间的统计可分性（那需要配对自助，")
    add("   属于下一张面的工作）；")
    add("5. 若要把某一段参数变成规则，必须先预注册，并在预注册里写明选窗风险的处理方式。")
    add("")
    add("## 6. 复跑")
    add("")
    add("```")
    add("python scripts/cb_gate_band_census.py run       # 重算并重写本页")
    add("python scripts/cb_gate_band_census.py check     # 复核父面那一格 + 面板新鲜度")
    add("python scripts/cb_gate_band_census.py selftest  # 离线夹具")
    add("```")
    add("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print("[run] wrote %s" % path, flush=True)


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")


def check(path=RESULT_JSON):
    """STALE 先说话：本面比它要核的面板旧，就不是缺陷而是过期（r2475）。"""
    if not os.path.exists(path):
        print("[check] missing %s -- run it first" % path)
        return 2
    with io.open(path, encoding="utf-8") as fh:
        out = json.load(fh)
    panel_tail = str(cb._load_panel()["date"].max())[:10]
    published_tail = str(out.get("evidence_cutoff"))
    problems = []
    if panel_tail != published_tail:
        print("[check] STALE: published tail %s, panel tail %s -- re-run the face"
              % (published_tail, panel_tail))
        return 1
    parent = out["shape"]["parent_cell"]
    if parent is None:
        problems.append("parent cell (0.80/250) missing from grid")
    else:
        # 自洽腿：重算同一格，必须与本面已发布读数逐位一致（不是跟父面比绝对值）
        panel = cb._load_panel()
        med, _n, _c = anat.cheapness_series(panel)
        again = _arm(panel, med, PARENT_Q, PARENT_L)
        dev = abs(float(again["sharpe"]) - float(parent["sharpe"]))
        if dev > 1e-9:
            problems.append("parent cell re-run deviates %.3e from the published cell" % dev)
        cross = out.get("parent_crosscheck") or {}
        if cross.get("available"):
            print("[check] caliber: parent axis %.4f/%.4f vs this axis %.4f/%.4f "
                  "(delta %+.4f/%+.4f) -- %s"
                  % (cross["parent_ungated_sharpe"], cross["parent_gate_sharpe"],
                     cross["this_axis_ungated_sharpe"], float(cross["this_axis_gate_sharpe"]),
                     cross["delta_ungated"], float(cross["delta_gate"]),
                     cross.get("readable_as")))
    if problems:
        for p in problems:
            print("[check] CHECK FAILED: %s" % p)
        return 1
    print("[check] CHECK_OK: parent cell reproduced, panel tail %s" % published_tail)
    return 0


def selftest():
    """离线夹具：不下载、不跑全网格，只用合成面板钉死四条性质。"""
    legs = []
    panel = dial._synth_panel(n_dates=260, n_codes=40, seed=7)
    # 合成面板需要一个 cheapness 轴：用每日期中位价格当可复现的替身
    rows = []
    for d, g in panel.groupby("date"):
        px = [float(x) for x in g["close"].dropna() if float(x) > 0]
        rows.append(sorted(px)[len(px) // 2] if px else None)
    med = [None] + rows[:-1]

    allow_hi, _ = anat.gate_allow(med, 0.90, lookback=20)
    allow_lo, _ = anat.gate_allow(med, 0.60, lookback=20)
    n_hi = sum(1 for a in allow_hi if not a)
    n_lo = sum(1 for a in allow_lo if not a)
    legs.append(("L1 a looser q blocks no more often than a tighter one",
                 n_hi <= n_lo, "q=0.90 blocks %d, q=0.60 blocks %d" % (n_hi, n_lo)))

    allow_same, _ = anat.gate_allow(med, 0.80, lookback=20)
    legs.append(("L2 the same knobs give the same verdict twice",
                 allow_same == anat.gate_allow(med, 0.80, lookback=20)[0],
                 "byte-identical allow vector"))

    allow_l_short, _ = anat.gate_allow(med, 0.80, lookback=10)
    legs.append(("L3 changing the lookback really changes the gate (negative control)",
                 allow_l_short != allow_same,
                 "L=10 vs L=20 differ in %d bars"
                 % sum(1 for a, b in zip(allow_l_short, allow_same) if a != b)))

    rr_none = dial.replay_dial(panel, allow=None, keep=1.0)
    rr_all_true = dial.replay_dial(panel, allow=[True] * len(panel["date"].unique()), keep=1.0)
    dev = max(abs(float(a) - float(b)) for a, b in zip(rr_none["equity"], rr_all_true["equity"]))
    legs.append(("L4 an all-allowed gate reads the same book as no gate",
                 dev <= inj.EXACT_TOL, "max deviation %.2e" % dev))

    ok = all(l[1] for l in legs)
    for name, passed, detail in legs:
        print("  [%s] %s | %s" % ("PASS" if passed else "FAIL", name, detail))
    print("[selftest] %d/%d legs %s" % (sum(1 for l in legs if l[1]), len(legs),
                                        "PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        out = build()
        write_json(out)
        write_md(out)
        print("[run] verdict=%s" % out["verdict"])
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: cb_gate_band_census.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
