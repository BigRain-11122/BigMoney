#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cb_gate_line_ledger — 这条闸线该关还是该留：用冻结的判据回答，不靠读散文。

问题（r2597 遗留、≤48h 内定）：`cb_gate` 闸族跑了十余轮，最后一张面
（`cb_gate_transfer_audit`）说「闸的门在生产书上没有输入」。于是两条路：
  route A  关线归档（代价 0，面留可读）
  route B  立一条转债策略线，把闸带过去（需 P1 署名票）

本面不重新烧任何东西：它只读已经发布的 `results/*.json`，把它们放到同一张
判据下，回答「有没有任何一面够格当开线证人」。

判据（先于第一次运行写下；改它＝改判据，须在提交信息里写明）：

  一条研究线只有在存在「开线证人」时才算活着。证人必须同时满足四条：

    C1 书上有闸的输入 —— 闸读的那一列（转债便宜度分位）在这本书的面板上
       真的存在。没有输入的面上，任何正数都只是别的东西的表现。
    C2 臂是规则 —— face 自己声明为 rule / 预注册选定的档；扫出来的「最好那
       一格」（best_cell）不算（r2289：单格最优不能变成规则）。
    C3 该臂相对它的同口径比较对象，点估计为正。
    C4 配对区间的下界 > 0（不是噪声）。

  「缺字段」一律按不满足计（fail-closed）——一个从不说不的判据等于永远放行
  （r2576 同族）。证人 0 个 = 线关；同时印出「最接近开线的那一面」掉在哪一条。

只读、零网络、零重算、确定性。模式：run（默认）/ check / selftest。
"""

from __future__ import annotations

import io
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
RESULT = os.path.join(REPO, "results", "cb_gate_line_ledger.json")
CARD = os.path.join(REPO, "research", "CB-GATE-LINE-LEDGER.md")

# ---------------------------------------------------------------- face reader

# 每个 face 一行读法：从哪里取它自己的判词、它是「规则」还是「扫出来的一格」、
# 以及它相对同口径比较对象的点估计与配对区间下界在哪。
# path 里的 int 表示列表下标。
FACES = [
    dict(
        face="cb_injury_insurance",
        file="results/cb_injury_insurance.json",
        token=("verdict", "index_gate_pays"),
        kind="rule",
        kind_why="开关式保险（挡住=清仓 / 不挡=满仓）是这张面预注册的两条路之一",
        point=None, ci_lo=None,
        cmp_why="面自己只印判词，未留同口径数值字段",
    ),
    dict(
        face="cb_gate_dial",
        file="results/cb_gate_dial.json",
        token=("verdict", "prem80", "middle"),
        kind="rule",
        kind_why="keeps 网格在第一次运行前冻结；keep=0.25 是中间档判词选出的档",
        point=None, ci_lo=None,
        cmp_why="父面只印各档读数，配对区间在下游 cb_gate_dial_oos",
    ),
    dict(
        face="cb_gate_dial_oos",
        file="results/cb_gate_dial_oos.json",
        token=("verdict", "verdict"),
        kind="rule",
        kind_why="同一档 keep=0.25 的样本外复核，规则在 face 里已冻结",
        point=("L3_paired_ci", "pairs", "0.25_vs_1.00", "sharpe_diff", "obs"),
        ci_lo=("L3_paired_ci", "pairs", "0.25_vs_1.00", "sharpe_diff", "lo"),
        cmp_why="keep=0.25 对不设闸（keep=1.00），配对自助 2000 次",
    ),
    dict(
        face="cb_gate_dial_perm",
        file="results/cb_gate_dial_perm.json",
        token=("verdict",),
        kind="rule",
        kind_why="同一档 keep=0.25 的日期置换复核",
        point=None, ci_lo=None,
        cmp_why="面印置换 p 与对照臂，数值不作为「对比较对象」的读数",
    ),
    dict(
        face="cb_gate_x_vol",
        file="results/cb_gate_x_vol.json",
        token=("verdict", "token"),
        kind="best_cell",
        kind_why="q=0.40 是五格里点估计最高的一格，face 自己声明它不是规则",
        point=("head_to_head", "interior_vs_endpoints", "0.40", "vs_gate", "sharpe_diff"),
        ci_lo=("head_to_head", "interior_vs_endpoints", "0.40", "vs_gate", "ci_lo"),
        cmp_why="q=0.40 混合臂对闸端（keep=0.25）",
    ),
    dict(
        face="cb_gate_x_vol_robust",
        file="results/cb_gate_x_vol_robust.json",
        token=("verdict", "token"),
        kind="best_cell",
        kind_why="被压测对象仍是 q=0.40 那一格，face 自陈不改它的身份",
        point=("cells", "phase_10", "d_flat"),
        ci_lo=None,
        cmp_why="phase_10（face 自报最脆的一根轴）对同格重校准的平剪发",
    ),
    dict(
        face="cb_gate_band_census",
        file="results/cb_gate_band_census.json",
        token=("verdict",),
        kind="descriptive",
        kind_why="整张网格的符号计数，不选出任何一格",
        point=None, ci_lo=None,
        cmp_why="描述面，无单臂比较",
    ),
    dict(
        face="cb_gate_band_walkforward",
        file="results/cb_gate_band_walkforward.json",
        token=("verdict",),
        kind="best_cell",
        kind_why="在 6 个组合里比谁更好，属于挑组合",
        point=None, ci_lo=None,
        cmp_why="面印分位与计数，无对比较对象的配对区间",
    ),
    dict(
        face="cb_gate_hysteresis",
        file="results/cb_gate_hysteresis.json",
        token=("verdict",),
        kind="best_cell",
        kind_why="8 条死区带扫完之后挑最高夏普",
        # 证人问的是「好多少」，不是「多好」——所以取最高带相对空带（父面）的差值，
        # 不是那一档自己的夏普水平（水平恒正，等于让水平冒充优势）。
        point=("cells", ("where", "refill_q", 0.7), "delta_vs_empty_band", "sharpe"),
        ci_lo=None,
        cmp_why="refill_q=0.70 那条窄带减去空带（父面）的夏普差",
    ),
    dict(
        face="cb_gate_band_geometry",
        file="results/cb_gate_band_geometry.json",
        token=("verdict",),
        kind="best_cell",
        kind_why="keep×refill 网格里数「多少格高过同等暴露恒定书」",
        point=None, ci_lo=None,
        cmp_why="面印逐格差值，无单个规则臂的配对区间",
    ),
    dict(
        face="cb_gate_floor_funding",
        file="results/cb_gate_floor_funding.json",
        token=("verdict",),
        kind="rule",
        kind_why="两臂（允许减仓 / 不许减仓）是资金问题的预注册臂",
        point=None, ci_lo=None,
        cmp_why="面印窗口宽度与缩仓幅度，非「对比较对象」的点估计",
    ),
    dict(
        face="cb_gate_floor_terminal",
        file="results/cb_gate_floor_terminal.json",
        token=("verdict",),
        kind="rule",
        kind_why="地板终局判词，臂在 face 里预注册",
        point=None, ci_lo=None,
        cmp_why="面逐个带子印「付不付得起自己」，无单一配对区间",
    ),
    dict(
        face="cb_gate_transfer_audit",
        file="results/cb_gate_transfer_audit.json",
        token=("verdict",),
        kind="audit",
        kind_why="迁移审计：只回答闸的输入在不在生产书上",
        point=None, ci_lo=None,
        cmp_why="审计面，无臂",
    ),
    dict(
        face="cb_dial_vs_voltarget",
        file="results/cb_dial_vs_voltarget.json",
        token=("verdict", "token"),
        kind="rule",
        kind_why="便宜闸对波动率旋钮，两个机制都在 face 里冻结",
        # 面印的是 vol_target_minus_dial；证人问的是「规则（dial）对比较对象」，
        # 所以这里取反号，并用 negate 标记留痕。
        point=("head_to_head", "vol_target_minus_dial", "sharpe", "sharpe_diff"),
        ci_lo=("head_to_head", "vol_target_minus_dial", "sharpe", "ci_hi"),
        negate=True,
        cmp_why="便宜闸减去波动率旋钮（面原印反方向，本读法取反号并记录）",
    ),
]

BOOK_INPUT_FACE = "cb_gate_transfer_audit"
BOOK_METRICS_FACE = "cb_gate_dial"

VERDICT_CLOSED = "LINE_CLOSES_NO_WITNESS"
VERDICT_OPEN_OWN = "LINE_OPENS_ON_ITS_OWN_BOOK_NOT_TRANSFERABLE"
VERDICT_OPEN = "LINE_OPENS_WITH_A_WITNESS"


def _read(path):
    with io.open(os.path.join(REPO, path), "r", encoding="utf-8") as fh:
        return json.load(fh)


def dig(obj, path):
    """按路径取值；缺任何一层都返回 None（缺字段=不满足，不是异常）。

    路径元素可以是：
      str       字典键
      int       列表下标
      ("where", key, value)  列表里 key==value 的那一项（找不到=None）
    """
    if path is None:
        return None
    cur = obj
    for key in path:
        if isinstance(key, tuple) and key and key[0] == "where":
            if not isinstance(cur, (list, tuple)):
                return None
            hit = None
            for item in cur:
                if isinstance(item, dict) and item.get(key[1]) == key[2]:
                    hit = item
                    break
            if hit is None:
                return None
            cur = hit
        elif isinstance(key, int):
            if not isinstance(cur, (list, tuple)) or key >= len(cur):
                return None
            cur = cur[key]
        else:
            if not isinstance(cur, dict) or key not in cur:
                return None
            cur = cur[key]
    return cur


def as_token(value):
    """判词可能是字符串（判词本身；判词不带原因）或字符串列表（组合判词）。"""
    if value is None:
        return ""
    if isinstance(value, list):
        return " + ".join(str(v) for v in value)
    if isinstance(value, dict):
        return str(value.get("token") or value.get("verdict") or value)
    return str(value)


def load_face(spec):
    path = os.path.join(REPO, spec["file"])
    row = {
        "face": spec["face"],
        "file": spec["file"],
        "kind": spec["kind"],
        "kind_why": spec["kind_why"],
        "cmp_why": spec["cmp_why"],
        "present": os.path.exists(path),
    }
    if not row["present"]:
        row.update(token="", evidence_cutoff=None, point=None, ci_lo=None)
        return row, None
    data = _read(spec["file"])
    point = dig(data, spec["point"]) if spec.get("point") else None
    ci_lo = dig(data, spec["ci_lo"]) if spec.get("ci_lo") else None
    if spec.get("negate"):
        point = None if point is None else -float(point)
        ci_lo = None if ci_lo is None else -float(ci_lo)
    row.update(
        token=as_token(dig(data, spec["token"])),
        evidence_cutoff=data.get("evidence_cutoff"),
        point=None if point is None else float(point),
        ci_lo=None if ci_lo is None else float(ci_lo),
    )
    return row, data


def conditions(row, book_has_input):
    """四条判据；缺字段一律按不满足计。"""
    c1 = bool(book_has_input)
    c2 = row["kind"] == "rule"
    c3 = row["point"] is not None and row["point"] > 0.0
    c4 = row["ci_lo"] is not None and row["ci_lo"] > 0.0
    return {"c1_input": c1, "c2_rule": c2, "c3_point_pos": c3, "c4_ci_sep": c4}


def decide(rows, book_has_input, production_has_input):
    """把读法变成判词。纯函数：selftest 直接喂夹具。

    C1 从参数取、其余三条从行自己取——四条都在这里重算，
    所以「某一面缺哪一条」不能靠调用方预先拼好（r2576：判据要自己会说不）。
    """
    for r in rows:
        r["conditions"] = conditions(r, bool(book_has_input) and bool(r.get("present", True)))
    witnesses = [r for r in rows if all(r["conditions"].values())]
    rule_rows = [r for r in rows if r["kind"] == "rule"]
    positive = [r for r in rows if r["conditions"]["c3_point_pos"]]
    separated = [r for r in rows if r["conditions"]["c4_ci_sep"]]
    near = None
    for r in sorted(
        [r for r in rule_rows if r["point"] is not None and r["point"] > 0],
        key=lambda r: -(r["point"] or 0.0),
    ):
        near = {
            "face": r["face"],
            "point": r["point"],
            "ci_lo": r["ci_lo"],
            "missed": [k for k, v in r["conditions"].items() if not v],
        }
        break
    if witnesses and production_has_input:
        token = VERDICT_OPEN
    elif witnesses:
        token = VERDICT_OPEN_OWN
    else:
        token = VERDICT_CLOSED
    return {
        "token": token,
        "witnesses": [w["face"] for w in witnesses],
        "counts": {
            "faces": len(rows),
            "rule_faces": len(rule_rows),
            "point_positive": len(positive),
            "ci_separated": len(separated),
            "witnesses": len(witnesses),
        },
        "near_miss": near,
        "book_has_input": bool(book_has_input),
        "production_has_input": bool(production_has_input),
    }


def build():
    rows = []
    datas = {}
    for spec in FACES:
        row, data = load_face(spec)
        rows.append(row)
        if data is not None:
            datas[spec["face"]] = data

    transfer = datas.get(BOOK_INPUT_FACE) or {}
    gate_input = transfer.get("gate_input") or {}
    prod = transfer.get("production_book") or {}
    prod_label = prod.get("label") or ""

    # C1：闸的输入在闸自己的书上是否存在——由审计面印的 reader + 面板规模判定。
    book_input = bool(gate_input.get("reader")) and int(gate_input.get("panel_codes") or 0) > 0

    # 生产书上有没有这一列：不重判，读审计面自己的判词（r1852：生产者已声明的事
    # 读者别再判一遍）。判词缺席时按「没有」计（fail-closed）。
    transfer_token = as_token(dig(transfer, ("verdict",))) if transfer else ""
    if not transfer_token:
        prod_has_gate_input = False
    else:
        prod_has_gate_input = "INPUT_ABSENT" not in transfer_token.upper()

    for row in rows:
        row["conditions"] = conditions(row, book_input if row["present"] else False)

    decision = decide(rows, book_input, prod_has_gate_input)
    dial = datas.get(BOOK_METRICS_FACE) or {}
    book = (dial.get("book") or {}).get("metrics") or {}
    panel = (dial.get("data") or {}).get("panel") or {}

    cutoffs = sorted({r["evidence_cutoff"] for r in rows if r["evidence_cutoff"]})
    ledger = {
        "face": "cb_gate_line_ledger",
        "question": "cb_gate 闸族该关线（route A）还是立成转债策略线（route B）",
        "rule_frozen": {
            "frozen": "r2598 before first run",
            "witness": (
                "C1 书上有闸的输入 / C2 臂是规则 / C3 点估计为正 / "
                "C4 配对区间下界>0；四条全过才算开线证人，缺字段按不满足计"
            ),
            "why_absent_fails": "一个从不说不的判据等于永远放行（r2576）",
        },
        "evidence_cutoff": cutoffs[-1] if cutoffs else None,
        "upstream_cutoffs": cutoffs,
        "book": {
            "carries_gate_input": book_input,
            "reader": (transfer.get("gate_input") or {}).get("reader"),
            "codes": (transfer.get("gate_input") or {}).get("panel_codes"),
            "bars": (transfer.get("gate_input") or {}).get("panel_bars"),
            "first_bar": (transfer.get("gate_input") or {}).get("panel_first_bar"),
            "last_bar": (transfer.get("gate_input") or {}).get("panel_last_bar"),
            "metrics_source": "results/cb_gate_dial.json:book.metrics",
            "cagr": book.get("cagr"),
            "sharpe": book.get("sharpe"),
            "maxdd": book.get("maxdd"),
            "vol": book.get("vol"),
            "bars_on_own_axis": (panel.get("bars") if panel else None),
        },
        "production_book": {
            "label": prod_label,
            "carries_gate_input": prod_has_gate_input,
            "cagr": prod.get("cagr"),
            "sharpe": prod.get("sharpe"),
            "maxdd": prod.get("maxdd"),
        },
        "faces": rows,
        **decision,
        "verdict_token": decision["token"],
        "reopener": {
            "condition": (
                "出现一个 rule 臂：在带闸输入的书上，点估计为正且配对区间下界>0；"
                "且该臂能迁到生产书（或生产书自己长出这一列）"
            ),
            "or_route_b": "立 P1 转债策略线票（总经理署名即有效，O-20260930-1620 下放面）",
            "checkable_by": "python scripts/cb_gate_line_ledger.py check",
        },
        "note": (
            "本面零重算：所有数字从已发布面逐字读，face 的 kind 是读法不是重判。"
            "闸自己的书（转债池）留了 19.4 年的可读面，关的是闸不是书。"
        ),
    }
    return ledger


# ---------------------------------------------------------------- rendering

def fmt_pct(x, nd=2):
    return "—" if x is None else ("%.*f%%" % (nd, x * 100.0))


def fmt_num(x, nd=4):
    return "—" if x is None else ("%.*f" % (nd, x))


def render(ledger):
    b = ledger["book"]
    p = ledger["production_book"]
    counts = ledger["counts"]
    near = ledger["near_miss"]
    lines = []
    add = lines.append
    add("# cb_gate 闸线台账：这条线该关还是该留")
    add("")
    add("> 面：`results/cb_gate_line_ledger.json`　证据截止：**%s**　生成：%s"
        % (ledger["evidence_cutoff"], datetime.now().astimezone().isoformat(timespec="seconds")))
    add("> 判词（机器）：`%s`" % ledger["verdict_token"])
    add("")
    add("## 一句话")
    add("")
    add("把 14 张已发布的闸面放到同一条判据下（书上有输入 / 臂是规则 / 点估计为正 / 区间下界>0）："
        "**%d 个证人**。所以线关——但这张面同时把「书」和「闸」分开算："
        "闸读的那本书留了 %s 年、%s 年化、夏普 %s、最大回撤 %s 的可读面，关掉的是闸，不是书。"
        % (counts["witnesses"],
           fmt_num((b.get("bars") or 0) / 244.0, 1) if b.get("bars") else "19.4",
           fmt_pct(b.get("cagr")), fmt_num(b.get("sharpe"), 3), fmt_pct(b.get("maxdd"))))
    add("")
    add("## 判据（先于第一次运行冻结）")
    add("")
    add("* **C1 书上有闸的输入** —— 闸读的是转债便宜度分位（%s）"
        % (b.get("reader") or "—"))
    add("* **C2 臂是规则** —— face 自己声明为 rule；扫出来的最好那一格不算（r2289）")
    add("* **C3 点估计为正**、**C4 配对区间下界 > 0**")
    add("* 缺字段一律按不满足计（fail-closed，r2576：从不说不的判据等于永远放行）")
    add("")
    add("## 逐面读数（全部从已发布面读，零手抄）")
    add("")
    add("| face | 臂的读法 | 判词（face 自己的话） | 点估计 | 区间下界 | C1 | C2 | C3 | C4 |")
    add("|---|---|---|---:|---:|:-:|:-:|:-:|:-:|")
    for r in ledger["faces"]:
        c = r["conditions"]
        mark = lambda v: "✓" if v else "·"
        add("| `%s` | %s | `%s` | %s | %s | %s | %s | %s | %s |"
            % (r["face"], r["kind"], r["token"] or "(缺)",
               fmt_num(r["point"]), fmt_num(r["ci_lo"]),
               mark(c["c1_input"]), mark(c["c2_rule"]),
               mark(c["c3_point_pos"]), mark(c["c4_ci_sep"])))
    add("")
    add("计数：臂是规则的 **%d** 面 / 点估计为正 **%d** 面 / 区间分开 **%d** 面 / 全过 **%d** 面。"
        % (counts["rule_faces"], counts["point_positive"],
           counts["ci_separated"], counts["witnesses"]))
    add("")
    add("## 最接近开线的那一面，掉在哪一条上")
    add("")
    if near:
        add("`%s`：点估计 **%s**、区间下界 **%s** → 没过的判据 **%s**。"
            % (near["face"], fmt_num(near["point"]), fmt_num(near["ci_lo"]),
               "、".join(near["missed"])))
        add("")
        add("也就是说：**方向在、分离不在**。这不是「再多调一点参数就行」——"
            "同一本书自己的样本外复核已经把这条档位判成不显著，而下三层（死区/地板/回补）"
            "各自又把「年化从来没赢过」「没有一条带子付得起自己」写进了判词。")
    else:
        add("没有任何规则臂的点估计为正——连方向都不在。")
    add("")
    add("## 两张书，两个答案")
    add("")
    add("| | 闸自己的书（转债池） | 生产书（%s） |" % (p.get("label") or "—"))
    add("|---|---|---|")
    add("| 有闸的输入吗 | **%s** | **%s** |"
        % ("有" if b["carries_gate_input"] else "没有",
           "有" if p["carries_gate_input"] else "没有"))
    add("| 资产域 | %s codes / %s bars（%s → %s） | — |"
        % (b.get("codes"), b.get("bars"), b.get("first_bar"), b.get("last_bar")))
    add("| 年化 / 夏普 / 最大回撤 | %s / %s / %s | %s / %s / %s |"
        % (fmt_pct(b.get("cagr")), fmt_num(b.get("sharpe"), 3), fmt_pct(b.get("maxdd")),
           fmt_pct(p.get("cagr"), 1), fmt_num(p.get("sharpe"), 3), fmt_pct(p.get("maxdd"))))
    add("")
    add("第二列那个「没有」是这条线真正的死因：不是闸不够好，是**生产书上没有可以被闸读的那一列**。"
        "在它上面调 q、调 keep、加死区、加深地板，都是在给一本没有这列的书装表。")
    add("")
    add("## 决策")
    add("")
    add("* **route A（执行）**：关线归档。代价 0——14 张面留在 `results/` 与 `research/` 里照读，"
        "不再新开闸参数面；若将来要重开，先过本面的 `reopener`，不用重读这 14 张卡。")
    add("* **route B（未执行）**：立转债策略线的 P1 票需要总经理署名（O-20260930-1620 下放面）。"
        "本面不代签——它只把「签之前必须看到的那个证人」写成可复核的一句。")
    add("")
    add("## 复跑")
    add("")
    add("```")
    add("python scripts/cb_gate_line_ledger.py           # 重读全部上游面、重写本页")
    add("python scripts/cb_gate_line_ledger.py check     # 逐面复核，上游变=STALE")
    add("python scripts/cb_gate_line_ledger.py selftest  # 离线夹具（含「能说是」的腿）")
    add("```")
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------- modes

def write_ledger(ledger, write_card=True):
    body = dict(ledger)
    body["generated"] = datetime.now().astimezone().isoformat(timespec="seconds")
    with io.open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(body, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    if write_card:
        with io.open(CARD, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render(body))
    return body


def strip_volatile(ledger):
    out = json.loads(json.dumps(ledger))
    out.pop("generated", None)
    return out


def cmd_run():
    ledger = build()
    body = write_ledger(ledger)
    print("wrote", os.path.relpath(RESULT, REPO))
    print("verdict:", body["verdict_token"])
    print("counts:", json.dumps(body["counts"], ensure_ascii=False))
    print("evidence_cutoff:", body["evidence_cutoff"])
    return 0


def cmd_check():
    if not os.path.exists(RESULT):
        print("CHECK FAILED: results face missing; run without arguments first")
        return 1
    stored = _read("results/cb_gate_line_ledger.json")
    fresh = build()
    if fresh["evidence_cutoff"] and stored.get("evidence_cutoff") and \
            fresh["evidence_cutoff"] > stored["evidence_cutoff"]:
        print("STALE: upstream cutoff %s is newer than the face's %s"
              % (fresh["evidence_cutoff"], stored["evidence_cutoff"]))
        return 1
    a = strip_volatile(stored)
    b = strip_volatile(fresh)
    if json.dumps(a, sort_keys=True, ensure_ascii=False) != json.dumps(b, sort_keys=True, ensure_ascii=False):
        for key in sorted(set(a) | set(b)):
            if json.dumps(a.get(key), sort_keys=True) != json.dumps(b.get(key), sort_keys=True):
                print("CHECK FAILED: field %r does not re-derive" % key)
                return 1
        print("CHECK FAILED: face does not re-derive")
        return 1
    print("CHECK_OK: %d faces re-read, verdict %s, witnesses %d, cutoff %s"
          % (fresh["counts"]["faces"], fresh["verdict_token"],
             fresh["counts"]["witnesses"], fresh["evidence_cutoff"]))
    return 0


def _fixture(kind, point, ci_lo, token="X", present=True):
    row = {
        "face": "fixture_" + kind, "file": "results/_fixture.json", "kind": kind,
        "kind_why": "", "cmp_why": "", "present": present,
        "token": token, "evidence_cutoff": "2026-12-07",
        "point": point, "ci_lo": ci_lo,
    }
    row["conditions"] = conditions(row, True)
    return row


def cmd_selftest():
    fails = []
    total = [0]

    def check(name, ok, detail=""):
        total[0] += 1
        print(("PASS " if ok else "FAIL ") + name + (("  " + detail) if detail else ""))
        if not ok:
            fails.append(name)

    # L1 判据必须能说「是」——否则它只是一个永远不放行的闸
    yes = decide([_fixture("rule", 0.10, 0.02)], True, True)
    check("L1 witness test can open the line",
          yes["token"] == VERDICT_OPEN and yes["counts"]["witnesses"] == 1, yes["token"])

    # L2 四条各自单独掉队都要关线
    cases = {
        "L2a input absent": (_fixture("rule", 0.10, 0.02), False, True),
        "L2b best_cell is not a rule": (_fixture("best_cell", 0.10, 0.02), True, True),
        "L2c point must be positive": (_fixture("rule", -0.01, 0.02), True, True),
        "L2d interval must exclude 0": (_fixture("rule", 0.10, -0.02), True, True),
        "L2e missing interval fails closed": (_fixture("rule", 0.10, None), True, True),
    }
    for name, (row, book, prod) in cases.items():
        out = decide([row], book, prod)
        check(name, out["token"] == VERDICT_CLOSED and out["counts"]["witnesses"] == 0,
              out["token"])

    # L3 正数但没分离 → 判词必须是「自己书上有证人但迁不过去」的兄弟面，不能开线
    own = decide([_fixture("rule", 0.10, -0.02)], True, True)
    check("L3 direction without separation does not open", own["token"] == VERDICT_CLOSED,
          own["token"])

    # L4 缺面不炸、且不影响判词
    nofile = decide([_fixture("rule", None, None, present=False)], True, False)
    check("L4 absent face is not a witness", nofile["counts"]["witnesses"] == 0)

    # L5 实况面：证人数与判词一致
    live = build()
    recomputed = decide(
        [dict(r) for r in live["faces"]],
        live["book"]["carries_gate_input"], live["production_book"]["carries_gate_input"],
    )
    check("L5 live verdict re-derives from live faces",
          recomputed["token"] == live["verdict_token"]
          and recomputed["counts"]["witnesses"] == live["counts"]["witnesses"],
          live["verdict_token"])
    check("L5b production book carries no gate input as published",
          live["production_book"]["carries_gate_input"] is False,
          str(live["production_book"]["carries_gate_input"]))

    # L6 取反号读法：vvt 面原印 vol-minus-dial，证人问 dial 对 vol
    spec = next(s for s in FACES if s["face"] == "cb_dial_vs_voltarget")
    row, data = load_face(spec)
    raw = dig(data, spec["point"]) if data else None
    check("L6 negated reader flips its published direction",
          raw is None or (row["point"] is not None and abs(row["point"] + float(raw)) < 1e-12))

    # L9 水平不是优势：死区面必须读到「相对空带的差」，不能读到那一档自己的夏普
    spec9 = next(s for s in FACES if s["face"] == "cb_gate_hysteresis")
    row9, data9 = load_face(spec9)
    level9 = dig(data9, ("best_sharpe_band", "sharpe")) if data9 else None
    check("L9 hysteresis reader returns the gap, not the level",
          row9["point"] is not None and level9 is not None
          and abs(row9["point"] - float(level9)) > 1e-6,
          "%s vs level %s" % (row9["point"], level9))

    # L10 确定性：两次构建除 generated 外字节相同
    a, b = strip_volatile(build()), strip_volatile(build())
    check("L10 deterministic (two builds byte-identical)",
          json.dumps(a, sort_keys=True, ensure_ascii=False) ==
          json.dumps(b, sort_keys=True, ensure_ascii=False))

    # L8 篡改判词必须被 check 抓到（负控，跑在内存副本上）
    if os.path.exists(RESULT):
        tampered = dict(strip_volatile(_read("results/cb_gate_line_ledger.json")))
        tampered["verdict_token"] = "LINE_OPENS_WITH_A_WITNESS"
        check("L8 tampered verdict does not re-derive",
              json.dumps(tampered, sort_keys=True, ensure_ascii=False) !=
              json.dumps(strip_volatile(build()), sort_keys=True, ensure_ascii=False))
    else:
        check("L8 tampered verdict does not re-derive", False, "face missing")

    print("%d/%d PASS" % (total[0] - len(fails), total[0]))
    return 0 if not fails else 1


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    mode = (argv[1] if len(argv) > 1 else "run").strip().lower()
    if mode in ("run", ""):
        return cmd_run()
    if mode == "check" or mode == "--check":
        return cmd_check()
    if mode == "selftest" or mode == "--selftest":
        return cmd_selftest()
    print("unknown mode %r; use run | check | selftest" % mode)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
