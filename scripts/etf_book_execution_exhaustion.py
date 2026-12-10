#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""etf_book_execution_exhaustion.py — 执行细节杠杆穷尽判决面

问句：给定 ETF 复合书，改变「何时买 / 持多久 / 怎么卖」这些**执行细节**，
还能不能多赚一点？把执行细节族各面的判决汇总成一个停止信号，免得继续
为已经穷尽的维度烧算力（意义门第②条：判负真关线禁保载续烧）。

本面不重算任何执行维度，只做**汇总判决**：
- 任一面有可采纳杠杆（admissible_arms 非空，或判决是正向 EDGE/ADMIT/LEVER）
  -> EXECUTION_LEVER_AVAILABLE（还有钱可赚，去做那一面）
- 所有已知面都无杠杆（NO_*_EDGE / *_IMMATERIAL / IRRECOVERABLE / MIXED_ACROSS_PHASES
  / 跳过退出亏钱 COSTS_MONEY）-> EXECUTION_LAYER_EXHAUSTED（执行层穷尽）
- 一个面都读不到 -> NO_DATA

每个面按自己的 schema 读（执行细节族结构不统一），统一到
(state, best_arm, best_gained_pp, admissible_arms) 四元组。

用法:
  python scripts/etf_book_execution_exhaustion.py run       # 生成 results/etf_book_execution_exhaustion.json
  python scripts/etf_book_execution_exhaustion.py check     # 校验面是否最新/一致
  python scripts/etf_book_execution_exhaustion.py selftest  # 离线自检（不读盘）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "etf_book_execution_exhaustion.json"

# 执行细节族：每面回答「改变买/持/卖的时机或方式能不能改进这本书」的一个维度。
# (face_key, result_filename, dimension_zh)
FACES = [
    ("open_slicing", "etf_book_open_slicing.json", "何时买：把开盘拆成几段成交"),
    ("overnight_gap", "etf_book_overnight_gap.json", "持多久：隔夜跳空择时"),
    ("forced_hold", "etf_book_forced_hold.json", "持多久：强制持有到期的尾部审查"),
    ("exit_liquidity", "etf_book_exit_liquidity.json", "怎么卖：退出时撞上流动性门槛的等待"),
    ("skip_the_exit", "etf_book_skip_the_exit.json", "怎么卖：跳过退出"),
    ("causal_rebuild", "etf_book_causal_rebuild.json", "怎么重建：因果结构平滑"),
]

# 判决里出现这些词 = 该维度无杠杆（负结论 / 混合 / 可忽略）
NO_LEVER_TOKENS = (
    "NO_SLICING_EDGE",
    "NO_GAP_EDGE",
    "NO_EDGE",
    "IMMATERIAL",
    "IRRECOVERABLE",
    "MIXED_ACROSS_PHASES",
    "COSTS_MONEY",  # 跳过退出反而亏钱 = 正常退出是对的
)
# 判决里出现这些词 = 有杠杆（正向）
LEVER_TOKENS = ("LEVER_AVAILABLE", "ADMIT", "EDGE_AVAILABLE")


def _extract_verdict(face_json: dict):
    """从任意执行面的 JSON 里抽 (state, best_arm, best_gained_pp, admissible_arms)。

    执行细节族结构不统一：有的用顶层 verdict 对象，有的用 summary.verdict 字符串。
    这里按优先级提取，抽不到就返回 None，不猜。
    """
    v = face_json.get("verdict")
    summ = face_json.get("summary")

    state = None
    best_arm = None
    best_gain = None
    adm: list = []

    if isinstance(v, str):
        state = v
    elif isinstance(v, dict):
        state = v.get("state")
        best_arm = v.get("best_arm")
        best_gain = v.get("best_gained_pp")
        adm = list(v.get("admissible_arms") or [])
    # summary 兜底（forced_hold / exit_liquidity 走这条）
    if state is None and isinstance(summ, dict):
        state = summ.get("verdict")
        if best_gain is None:
            best_gain = summ.get("pp_per_year_mean")

    return state, best_arm, best_gain, adm


def _classify(state, adm):
    """返回 True=无杠杆 / False=有杠杆 / None=未知。"""
    if adm:  # 有可采纳臂 -> 一定有杠杆
        return False
    if state is None:
        return None
    s = str(state).upper()
    if any(t in s for t in LEVER_TOKENS):
        return False
    if any(t in s for t in NO_LEVER_TOKENS):
        return True
    return None  # 判决语没命中任何已知词 -> 未知，不猜


def _collect():
    """逐面读盘，返回行列表。"""
    rows = []
    for key, fname, dim in FACES:
        p = RESULTS / fname
        if not p.exists():
            rows.append(
                {"face": key, "dimension": dim, "status": "MISSING", "no_lever": None}
            )
            continue
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            rows.append(
                {
                    "face": key,
                    "dimension": dim,
                    "status": f"PARSE_FAIL: {exc}",
                    "no_lever": None,
                }
            )
            continue
        state, best_arm, best_gain, adm = _extract_verdict(j)
        rows.append(
            {
                "face": key,
                "dimension": dim,
                "status": "OK",
                "state": state,
                "best_arm": best_arm,
                "best_gained_pp": best_gain,
                "admissible_arms": adm,
                "no_lever": _classify(state, adm),
                "evidence_cutoff": j.get("evidence_cutoff"),
            }
        )
    return rows


def _judge(rows):
    """汇总判决。"""
    known = [r for r in rows if r.get("no_lever") is not None]
    if not known:
        return "NO_DATA", []
    with_lever = [r["face"] for r in known if r["no_lever"] is False]
    if with_lever:
        return "EXECUTION_LEVER_AVAILABLE", with_lever
    return "EXECUTION_LAYER_EXHAUSTED", []


def run():
    rows = _collect()
    verdict, with_lever = _judge(rows)
    cutoffs = sorted(
        {r["evidence_cutoff"] for r in rows if r.get("evidence_cutoff")}
    )
    face_cutoff = cutoffs[-1] if cutoffs else None
    out = {
        "schema": "etf_book_execution_exhaustion/v1",
        "question": (
            "给定 ETF 复合书，改变「何时买/持多久/怎么卖」这些执行细节，"
            "还能不能多赚一点？本面汇总执行细节族各面的判决成一个停止信号。"
        ),
        "evidence_cutoff": face_cutoff,
        "verdict": verdict,
        "with_lever_faces": with_lever,
        "n_faces_total": len(rows),
        "n_faces_known": sum(1 for r in rows if r.get("no_lever") is not None),
        "n_faces_exhausted": sum(1 for r in rows if r.get("no_lever") is True),
        "rows": rows,
        "reading_law": (
            "本面只做汇总判决，不重算任何执行维度；每个面按自己 schema 读。"
            "任一可采纳臂 = 有杠杆；全部无杠杆 = 执行层穷尽。"
        ),
        "what_this_is_not": (
            "这不是投资建议；判负的维度可以因数据/成本/相位变化重开，"
            "但重开须有新的预注册，不得只是「再试一次」。"
        ),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"[run] {verdict} | faces {out['n_faces_known']}/{out['n_faces_total']} known"
        f" | exhausted {out['n_faces_exhausted']} | cutoff {face_cutoff}"
    )
    if with_lever:
        print(f"[run] levers: {', '.join(with_lever)}")
    return 0


def check():
    """校验面存在且判决与行一致。"""
    if not OUT.exists():
        print("[check] FAIL: result face missing, run first")
        return 1
    out = json.loads(OUT.read_text(encoding="utf-8"))
    expected, with_lever = _judge(out.get("rows", []))
    problems = []
    if out.get("verdict") != expected:
        problems.append(f"verdict {out.get('verdict')} != {expected}")
    if sorted(out.get("with_lever_faces", [])) != sorted(with_lever):
        problems.append("with_lever_faces mismatch")
    if problems:
        print("[check] FAIL: " + "; ".join(problems))
        return 1
    print(f"[check] CHECK_OK {out.get('verdict')} cutoff={out.get('evidence_cutoff')}")
    return 0


def _selftest():
    """离线自检：不读盘，只验提取/分类/判决逻辑。"""
    cases = []
    # 1. verdict dict, NO_SLICING_EDGE, 空 admissible -> 无杠杆
    cases.append(
        (
            {"verdict": {"state": "NO_SLICING_EDGE", "best_arm": "k5",
                         "best_gained_pp": 0.05, "admissible_arms": []}},
            "NO_SLICING_EDGE", "k5", 0.05, [],
        )
    )
    # 2. verdict str 正向
    cases.append(
        ({"verdict": "LEVER_AVAILABLE"}, "LEVER_AVAILABLE", None, None, [])
    )
    # 3. summary.verdict 兜底（forced_hold 形态）
    cases.append(
        (
            {"summary": {"verdict": "CENSORED_TAIL_IS_IMMATERIAL",
                         "pp_per_year_mean": 0.0408}},
            "CENSORED_TAIL_IS_IMMATERIAL", None, 0.0408, [],
        )
    )
    legs = 0
    for payload, exp_state, exp_arm, exp_gain, exp_adm in cases:
        st, arm, gain, adm = _extract_verdict(payload)
        assert st == exp_state, f"state {st} != {exp_state}"
        assert arm == exp_arm, f"arm {arm} != {exp_arm}"
        assert gain == exp_gain, f"gain {gain} != {exp_gain}"
        assert adm == exp_adm, f"adm {adm} != {exp_adm}"
        legs += 1

    # 4. 分类：无杠杆
    assert _classify("NO_GAP_EDGE", []) is True
    legs += 1
    # 5. 分类：有杠杆（admissible 非空）
    assert _classify("MIXED_ACROSS_PHASES", ["k2"]) is False
    legs += 1
    # 6. 分类：未知判决 -> None（不猜）
    assert _classify("SOMETHING_NEW", []) is None
    legs += 1
    # 7. 分类：None state -> None
    assert _classify(None, []) is None
    legs += 1
    # 8. 判决：全无杠杆 -> EXHAUSTED
    v, w = _judge(
        [{"face": "a", "no_lever": True}, {"face": "b", "no_lever": True}]
    )
    assert v == "EXECUTION_LAYER_EXHAUSTED" and w == [], (v, w)
    legs += 1
    # 9. 判决：有杠杆 -> AVAILABLE
    v, w = _judge(
        [{"face": "a", "no_lever": True}, {"face": "b", "no_lever": False}]
    )
    assert v == "EXECUTION_LEVER_AVAILABLE" and w == ["b"], (v, w)
    legs += 1
    # 10. 判决：全未知 -> NO_DATA
    v, w = _judge([{"face": "a", "no_lever": None}])
    assert v == "NO_DATA" and w == [], (v, w)
    legs += 1
    # 11. 负控：MISSING 面不能把有杠杆的面盖掉
    v, w = _judge(
        [{"face": "a", "no_lever": False}, {"face": "b", "no_lever": None}]
    )
    assert v == "EXECUTION_LEVER_AVAILABLE" and w == ["a"], (v, w)
    legs += 1

    print(f"[selftest] {legs}/{legs} PASS")
    return 0


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return _selftest()
    print(f"unknown command: {cmd}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
