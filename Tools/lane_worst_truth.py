#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""lane_worst_truth.py -- 板报的 "worst" 是不是真的最差的那条车道？

WHY (r2629)
-----------
`data_lane_freshness` 的 worst 只从 `verdict != "in_sync"` 的车道里选
（脚本自己写着：rolling-window 车道可以带着缺失的日历日仍然 in_sync）。
2026-12-08 那张板上：

    moneyflow   in_sync   落后 12 个交易日   (window 20)
    sina_mf     in_sync   落后 10 个交易日   (window 20)
    ah_panel    stalled   落后  2 个交易日   (window None)
    -> worst = ah_panel

读者看到 "worst=ah_panel" 会以为最坏只差两天，而最大的缺口（12 天）因为
容差判据连排序都进不去。容差还是**被审计对象自己的规则**——
window_basis 逐字写的是"采集器自己的 no-op 规则"。拿它当判据，就等于让
采集器说"我还不用动"，板就说"那你不算晚"（r1850「自检只重算自己」的姊妹面：
一个永远不会说"这张最差"的排位，等于没有排位）。

本面只做一件事：把「板报的 worst」与「全表按 n_missing 排的真 worst」并排，
把被容差挡在门外的车道列出来，并算清容差还剩几天。**不改板、不重算任何
车道、不替采集器决定要不要跑。**

用法
----
    python Tools/lane_worst_truth.py run      # 写 results/lane_worst_truth.<机>.json
    python Tools/lane_worst_truth.py check    # 复问：面自洽吗？活板动过吗？
    python Tools/lane_worst_truth.py selftest # 离线自检

退出码
------
run      : 0 面已写 / 2 机制故障（板缺失或不可解析）
check    : 0 面自洽（可能带一行 STALE；陈旧交给链自愈）/ 1 面自相矛盾 / 2 面缺失
selftest : 0 全过
"""

from __future__ import absolute_import

import io
import json
import os
import socket
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(ROOT, "results", "data_lane_freshness.json")

SCHEMA = "lane-worst-truth/v1"
EVIDENCE_CUTOFF = "2026-12-08"

VERDICT_HID = "WORST_HID_BEHIND_TOLERANCE"
VERDICT_AGREE = "WORST_AGREES"
VERDICT_NO_WORST = "NO_WORST_REPORTED"
VERDICT_UNADJ = "UNADJUDICABLE"


def machine_id():
    try:
        with io.open(os.path.join(ROOT, "fleet", "machine.json"), "r",
                     encoding="utf-8") as f:
            mid = (json.load(f) or {}).get("machine_id")
        if mid:
            return str(mid)
    except Exception:
        pass
    try:
        return socket.gethostname().split(".")[0].lower() or "unknown"
    except Exception:
        return "unknown"


def out_path():
    return os.path.join(ROOT, "results",
                        "lane_worst_truth.%s.json" % machine_id())


def read_json(path):
    with io.open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# --- 核心算术（纯函数：输入就是面里存的那张证人表） -------------------------

def witness_rows(board):
    """把板里的车道压成重算所需的最小证人行（r2603：面自带输入）。

    retired 车道的缺口是历史，不是当下欠账——单列但不进排位。
    """
    rows = []
    for r in (board.get("lanes") or []):
        if not isinstance(r, dict):
            continue
        try:
            nmis = int(r.get("n_missing") or 0)
        except (TypeError, ValueError):
            nmis = 0
        win = r.get("window_trading_days")
        try:
            win = int(win) if win is not None else None
        except (TypeError, ValueError):
            win = None
        rows.append({
            "lane": r.get("lane"),
            "verdict": r.get("verdict"),
            "n_missing": nmis,
            "window_trading_days": win,
            "tail": r.get("tail"),
            "expected": r.get("expected"),
        })
    return rows


def analyse(board):
    """(verdict, detail)。detail 里的每个数字都能从 rows 重算出来。"""
    rows = witness_rows(board)
    live = [r for r in rows if r["verdict"] != "retired"]
    retired = [r for r in rows if r["verdict"] == "retired"]
    if not live:
        return VERDICT_UNADJ, {
            "why": "板上没有任何非 retired 车道——没有可排位的东西",
            "rows": rows,
        }

    board_worst = board.get("worst")
    bw_row = next((r for r in live if r["lane"] == board_worst), None)
    bw_missing = bw_row["n_missing"] if bw_row else 0

    tw_row = max(live, key=lambda r: r["n_missing"])
    tw = tw_row["lane"]
    tw_missing = tw_row["n_missing"]

    # 被排除在排位之外的：判 in_sync 但其缺口比板报的 worst 更深的
    hidden = [r for r in live
              if r["verdict"] == "in_sync" and r["n_missing"] > bw_missing]
    hidden.sort(key=lambda r: -r["n_missing"])
    hidden_days = sum(r["n_missing"] for r in hidden)

    # 容差面：只有声明了 window 的车道才有余量，无 window 的一律 None 不编造
    tol = []
    for r in live:
        if r.get("window_trading_days") is None:
            continue
        tol.append({
            "lane": r["lane"],
            "missing": r["n_missing"],
            "window": r["window_trading_days"],
            "headroom": r["window_trading_days"] - r["n_missing"],
            "tail": r["tail"],
        })
    tol.sort(key=lambda x: x["headroom"])
    first_exhaust = tol[0] if tol else None

    if board_worst is None:
        verdict = VERDICT_NO_WORST
    elif tw_missing > bw_missing:
        verdict = VERDICT_HID
    else:
        verdict = VERDICT_AGREE

    detail = {
        "why": (
            "板报 worst=%s（%d 天），全表最大缺口是 %s（%d 天）；"
            "%d 条 in_sync 车道带着合计 %d 天缺口被挡在排位之外"
            % (board_worst, bw_missing, tw, tw_missing, len(hidden), hidden_days)
            if verdict == VERDICT_HID else
            "板报 worst 就是全表最大缺口（%s，%d 天）" % (tw, tw_missing)
            if verdict == VERDICT_AGREE else
            "板没有报 worst——排位面缺这一格，读者只能自己数"
        ),
        "board_worst": board_worst,
        "board_worst_missing": bw_missing,
        "true_worst": tw,
        "true_worst_missing": tw_missing,
        "hidden_lanes": [r["lane"] for r in hidden],
        "hidden_days_total": hidden_days,
        "tolerance": tol,
        "first_tolerance_exhaustion": (
            {"lane": first_exhaust["lane"],
             "headroom": first_exhaust["headroom"],
             "window": first_exhaust["window"],
             "missing": first_exhaust["missing"]}
            if first_exhaust else None),
        "retired_lanes": [r["lane"] for r in retired],
        "rows": rows,
    }
    return verdict, detail


def build(board):
    verdict, detail = analyse(board)
    return {
        "schema": SCHEMA,
        "evidence_cutoff": EVIDENCE_CUTOFF,
        "machine": machine_id(),
        "board_path": os.path.relpath(BOARD, ROOT).replace("\\", "/"),
        "board_as_of": board.get("as_of"),
        "board_verdict": board.get("verdict"),
        "board_counts": board.get("counts"),
        "verdict": verdict,
        "detail": detail,
        "note": ("只读面：不重算任何车道、不改板。容差是采集器自己的 no-op 规则"
                 "（window_basis 逐字），本面把它当**读数**，不当判据。"),
    }


# --- 入口 ------------------------------------------------------------------

def run():
    if not os.path.exists(BOARD):
        print("absent: %s 不存在——没有任何东西可排位"
              % os.path.relpath(BOARD, ROOT), flush=True)
        return 2
    try:
        board = read_json(BOARD)
    except Exception as exc:
        print("mechanism: 板不可解析: %s: %s" % (type(exc).__name__, exc),
              flush=True)
        return 2
    doc = build(board)
    path = out_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    d = doc["detail"]
    print("verdict=%s" % doc["verdict"], flush=True)
    print("  board worst     : %s (%d 天)" % (d["board_worst"], d["board_worst_missing"]), flush=True)
    print("  true worst      : %s (%d 天)" % (d["true_worst"], d["true_worst_missing"]), flush=True)
    print("  hidden behind   : %s (合计 %d 天)" % (d["hidden_lanes"], d["hidden_days_total"]), flush=True)
    fe = d["first_tolerance_exhaustion"]
    if fe:
        print("  first to exhaust: %s 还差 %d 个交易日（%d/%d）"
              % (fe["lane"], fe["headroom"], fe["missing"], fe["window"]), flush=True)
    print("  -> %s" % os.path.relpath(path, ROOT), flush=True)
    print("  %s" % d["why"], flush=True)
    return 0


def check():
    path = out_path()
    if not os.path.exists(path):
        print("absent: 面还没生成（先跑 run）", flush=True)
        return 2
    try:
        doc = read_json(path)
    except Exception as exc:
        print("CHECK FAILED: 面不可解析: %s: %s" % (type(exc).__name__, exc),
              flush=True)
        return 1

    # ① 面自洽：面里存的证人行必须重算出面里写的判词
    board_like = {
        "worst": (doc.get("detail") or {}).get("board_worst"),
        "lanes": (doc.get("detail") or {}).get("rows") or [],
    }
    re_verdict, re_detail = analyse(board_like)
    if re_verdict != doc.get("verdict"):
        print("CHECK FAILED: 面写 %s，用面自己的证人行重算得 %s"
              % (doc.get("verdict"), re_verdict), flush=True)
        return 1
    if re_detail.get("hidden_lanes") != (doc.get("detail") or {}).get("hidden_lanes"):
        print("CHECK FAILED: hidden_lanes 与证人行重算不符: %s vs %s"
              % (re_detail.get("hidden_lanes"),
                 (doc.get("detail") or {}).get("hidden_lanes")), flush=True)
        return 1
    if re_detail.get("true_worst_missing") != (doc.get("detail") or {}).get("true_worst_missing"):
        print("CHECK FAILED: true_worst_missing 与证人行重算不符", flush=True)
        return 1

    # ② 活板动过 -> 喊一行 STALE（r2475：真判词与退出码不变，陈旧交给链自愈）
    stale = False
    stale_why = None
    if os.path.exists(BOARD):
        try:
            live_board = read_json(BOARD)
            if live_board.get("as_of") != doc.get("board_as_of"):
                stale = True
                stale_why = ("活板 as_of=%s，面记的是 %s"
                             % (live_board.get("as_of"), doc.get("board_as_of")))
        except Exception as exc:
            stale = True
            stale_why = "活板不可解析: %s" % type(exc).__name__

    if stale:
        print("STALE: %s —— 重跑 run 让面追上活板" % stale_why, flush=True)

    print("CHECK OK: %s (board worst=%s %d 天 / true worst=%s %d 天 / hidden=%d)"
          % (doc.get("verdict"),
             (doc.get("detail") or {}).get("board_worst"),
             (doc.get("detail") or {}).get("board_worst_missing") or 0,
             (doc.get("detail") or {}).get("true_worst"),
             (doc.get("detail") or {}).get("true_worst_missing") or 0,
             len((doc.get("detail") or {}).get("hidden_lanes") or [])),
          flush=True)
    return 0


# --- 自检 ------------------------------------------------------------------

def _mk(lanes, worst):
    return {"as_of": "2026-12-08T17:15:46", "worst": worst, "lanes": lanes}


def _lane(name, verdict, nmis, window=None):
    return {"lane": name, "verdict": verdict, "n_missing": nmis,
            "window_trading_days": window}


def selftest():
    fails = []
    total = [0]

    def leg(name, cond, extra=""):
        total[0] += 1
        if cond:
            print("[PASS] %s" % name, flush=True)
        else:
            print("[FAIL] %s %s" % (name, extra), flush=True)
            fails.append(name)

    # L1 现状复现：板 worst=ah_panel(2)，真 worst=moneyflow(12)
    board = _mk([
        _lane("options", "retired", 44),
        _lane("moneyflow", "in_sync", 12, 20),
        _lane("sina_mf", "in_sync", 10, 20),
        _lane("ah_panel", "stalled", 2),
        _lane("etf_panel", "in_sync", 0),
    ], "ah_panel")
    v, d = analyse(board)
    leg("L1 现状：12 天缺口被容差挡掉，判 WORST_HID", v == VERDICT_HID, v)
    leg("L1b 真 worst 是 moneyflow 12 天",
        d["true_worst"] == "moneyflow" and d["true_worst_missing"] == 12,
        "%s/%s" % (d["true_worst"], d["true_worst_missing"]))
    leg("L1c 板报 worst 就是 2 天",
        d["board_worst"] == "ah_panel" and d["board_worst_missing"] == 2)

    # L2 hidden 名单必须含 moneyflow 与 sina_mf，不含 etf_panel(0)
    leg("L2 hidden 名单=moneyflow,sina_mf",
        d["hidden_lanes"] == ["moneyflow", "sina_mf"], str(d["hidden_lanes"]))
    leg("L2b hidden 天数合计 22", d["hidden_days_total"] == 22,
        str(d["hidden_days_total"]))

    # L3 容差余量与最先耗尽者
    leg("L3 最先耗尽=moneyflow 余 8 天",
        d["first_tolerance_exhaustion"]["lane"] == "moneyflow"
        and d["first_tolerance_exhaustion"]["headroom"] == 8,
        str(d["first_tolerance_exhaustion"]))

    # L4 retired 的 44 天不许进排位（历史不是当下欠账）
    leg("L4 retired 不进真 worst", d["true_worst"] != "options")

    # L5 板报就是最大：必须 WORST_AGREES（负控）
    board2 = _mk([_lane("a", "in_sync", 12, 20), _lane("b", "stalled", 2)], "a")
    v2, d2 = analyse(board2)
    leg("L5 负控：worst 就是最大时判 AGREE", v2 == VERDICT_AGREE, v2)
    leg("L5b 负控：hidden 为空", d2["hidden_lanes"] == [], str(d2["hidden_lanes"]))

    # L6 板没报 worst -> 单列，不冒充 AGREE
    board3 = _mk([_lane("a", "in_sync", 12, 20)], None)
    v3, _ = analyse(board3)
    leg("L6 无 worst 字段判 NO_WORST", v3 == VERDICT_NO_WORST, v3)

    # L7 空板 -> UNADJUDICABLE（不编造）
    v4, _ = analyse({"lanes": []})
    leg("L7 空板判 UNADJUDICABLE", v4 == VERDICT_UNADJ, v4)

    # L8 只有 retired -> UNADJUDICABLE
    v5, _ = analyse({"worst": "options", "lanes": [_lane("options", "retired", 44)]})
    leg("L8 全 retired 判 UNADJUDICABLE", v5 == VERDICT_UNADJ, v5)

    # L9 无 window 的车道不许有 headroom（不编造）
    board6 = _mk([_lane("x", "stalled", 5)], "x")
    _, d6 = analyse(board6)
    leg("L9 无容差车道 headroom 面为空", d6["tolerance"] == [],
        str(d6["tolerance"]))

    # L10 判词不能比数据更强：缺口同深时不许说 HID
    board7 = _mk([_lane("a", "in_sync", 3, 20), _lane("b", "stalled", 3)], "b")
    v7, _ = analyse(board7)
    leg("L10 同深不判 HID", v7 == VERDICT_AGREE, v7)

    # L11 面的 build 产物带 evidence_cutoff 与 machine
    doc = build(board)
    leg("L11 面带 evidence_cutoff/machine",
        doc.get("evidence_cutoff") == EVIDENCE_CUTOFF and doc.get("machine"),
        str(doc.get("evidence_cutoff")))

    print("selftest: %d/%d PASS" % (total[0] - len(fails), total[0]), flush=True)
    return 0 if not fails else 1


def main():
    argv = [a for a in sys.argv[1:]]
    cmd = argv[0] if argv else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        return run()
    print("unknown command: %s (run|check|selftest)" % cmd, flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())
