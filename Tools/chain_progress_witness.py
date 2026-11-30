"""Chain progress witness — 把「链跑没跑」从猜测变成判词。

来历（r2157 bm-c 实锚）：一次 `Get-ChildItem results\\_s6chain*` 的空结果被读成「链没跑」，
真相是本轮 64/388 腿被杀——「一次都没跑」与「跑了一半死掉」在**汇总件层面长得一模一样**，
只在进度 jsonl 里分得开。本工具只读进度面，输出四种判决之一，并逐条点名 rc!=0 的腿。

判决（verdict）：
  NEVER_RAN        进度面不存在或无任何 chain_start 行
  IN_FLIGHT        最后一次 chain_start 之后没有 chain_done，且最后事件在新鲜窗内（默认 30 分钟）
  DIED_MIDWAY      最后一次 chain_start 之后没有 chain_done，且最后事件已过新鲜窗
  COMPLETED        最后一次 chain_start 之后出现 chain_done
  UNREADABLE       进度面存在但一行都解析不出（禁止把读不懂读成没跑）

用法：
  python Tools/chain_progress_witness.py [--machine bm-c] [--fresh-min 30] [--json PATH]
  python Tools/chain_progress_witness.py --selftest
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

DEFAULT_MACHINES = ("bm-a", "bm-b", "bm-c")


def _parse_ts(s):
    if not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def read_events(path):
    """逐行解析进度 jsonl；坏行计入 bad_lines 但不静默丢弃计数。"""
    events, bad = [], 0
    if not os.path.exists(path):
        return events, bad, "missing"
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln:
                continue
            try:
                d = json.loads(ln)
            except Exception:
                bad += 1
                continue
            if isinstance(d, dict):
                events.append(d)
            else:
                bad += 1
    return events, bad, "ok"


def last_chain(events):
    """取最后一次 chain_start 起的切片（链按轮次串行跑，旧轮行只是历史）。"""
    start = None
    for i, e in enumerate(events):
        if e.get("event") == "chain_start":
            start = i
    if start is None:
        return None, []
    return events[start], events[start:]


def witness(events, bad_lines, face_state, now, fresh_min=30):
    tail_start, tail = last_chain(events)
    out = {
        "progress_face": face_state,
        "events_total": len(events),
        "bad_lines": bad_lines,
        "round": None,
        "verdict": "UNREADABLE" if (face_state == "ok" and not events) else None,
        "n_legs_declared": None,
        "legs_done": 0,
        "failed_legs": [],
        "last_event_ts": None,
        "stale_min": None,
    }
    if face_state == "missing":
        out["verdict"] = "NEVER_RAN"
        return out
    if tail_start is None:
        out["verdict"] = "NEVER_RAN"
        return out

    out["round"] = tail_start.get("round")
    out["n_legs_declared"] = tail_start.get("n_legs")
    out["only"] = tail_start.get("only")

    done_ts = None
    for e in tail:
        ev = e.get("event")
        if ev == "leg_done":
            out["legs_done"] += 1
            rc = e.get("rc")
            if rc not in (0, None):
                out["failed_legs"].append(
                    {"i": e.get("i"), "leg": e.get("leg"), "rc": rc,
                     "elapsed_sec": e.get("elapsed_sec"), "ts": e.get("ts")}
                )
        if ev == "chain_done":
            done_ts = _parse_ts(e.get("ts")) or "unknown"
        ts = _parse_ts(e.get("ts"))
        if ts is not None and (out["last_event_ts"] is None or e.get("ts") > out["last_event_ts"]):
            out["last_event_ts"] = e.get("ts")

    last_ts = _parse_ts(out["last_event_ts"])
    if now is not None and last_ts is not None:
        out["stale_min"] = round((now - last_ts).total_seconds() / 60.0, 1)

    if done_ts is not None:
        out["verdict"] = "COMPLETED"
        out["chain_done_ts"] = done_ts if isinstance(done_ts, str) else str(done_ts)
    elif out["stale_min"] is not None and out["stale_min"] <= fresh_min:
        out["verdict"] = "IN_FLIGHT"
    elif out["stale_min"] is not None:
        out["verdict"] = "DIED_MIDWAY"
    else:
        # 时间戳读不出→不许猜，按未定判
        out["verdict"] = "UNREADABLE"
    return out


def summarize_path(machine, fresh_min, now, results_dir="results"):
    path = os.path.join(results_dir, f"_s6chain_progress.{machine}.jsonl")
    events, bad, state = read_events(path)
    w = witness(events, bad, state, now, fresh_min)
    w["machine"] = machine
    w["path"] = path.replace("\\", "/")
    return w


SENTENCE = {
    "NEVER_RAN": "链从未启动（进度面无 chain_start）",
    "IN_FLIGHT": "链在飞",
    "DIED_MIDWAY": "链跑到一半死了（有 start 无 done 且已过新鲜窗）",
    "COMPLETED": "链已收口（有 chain_done）",
    "UNREADABLE": "进度面读不懂（禁读成没跑）",
}


def headline(w):
    if w["verdict"] == "NEVER_RAN":
        return f"{w['machine']}: {SENTENCE['NEVER_RAN']}"
    if w["verdict"] == "UNREADABLE":
        return f"{w['machine']}: {SENTENCE['UNREADABLE']}（{w['path']}）"
    n = w["n_legs_declared"] or "?"
    head = f"{w['machine']}: {SENTENCE[w['verdict']]} — 轮 {w['round']} {w['legs_done']}/{n} 腿"
    if w.get("stale_min") is not None:
        head += f"，最后事件 {w['stale_min']} 分钟前"
    if w["failed_legs"]:
        names = ", ".join(str(f["leg"]) for f in w["failed_legs"][:5])
        head += f"，rc!=0 腿 {len(w['failed_legs'])} 条：{names}"
    else:
        head += "，rc!=0 腿 0 条"
    return head


def selftest():
    """守卫必须被证明会说话（r1282）：四种判决各造一次输入，断言判词翻面对。"""
    now = datetime(2026, 11, 30, 16, 0, 0)
    legs = []
    checks = []

    def ev(ts, event, **kw):
        d = {"ts": ts, "event": event, "round": "9999"}
        d.update(kw)
        return d

    # 1) NEVER_RAN：面缺失
    w = witness([], 0, "missing", now)
    checks.append(("missing->NEVER_RAN", w["verdict"] == "NEVER_RAN", w["verdict"]))
    # 2) NEVER_RAN：有行但无 chain_start
    w = witness([ev("2026-11-30T15:00:00", "leg_done", i=1, n=10, leg="x", rc=0)], 0, "ok", now)
    checks.append(("no-start->NEVER_RAN", w["verdict"] == "NEVER_RAN", w["verdict"]))
    # 3) IN_FLIGHT：start + 刚刚的 leg_done，无 done
    evs = [ev("2026-11-30T15:40:00", "chain_start", n_legs=429),
           ev("2026-11-30T15:58:00", "leg_done", i=158, n=429, leg="a", rc=0)]
    w = witness(evs, 0, "ok", now, 30)
    checks.append(("fresh-no-done->IN_FLIGHT", w["verdict"] == "IN_FLIGHT", w["verdict"]))
    # 4) DIED_MIDWAY：同上但过了新鲜窗
    evs2 = [ev("2026-11-30T14:00:00", "chain_start", n_legs=429),
            ev("2026-11-30T14:05:00", "leg_done", i=64, n=429, leg="a", rc=0)]
    w = witness(evs2, 0, "ok", now, 30)
    checks.append(("stale-no-done->DIED_MIDWAY", w["verdict"] == "DIED_MIDWAY", w["verdict"]))
    # 5) COMPLETED
    evs3 = evs2 + [ev("2026-11-30T14:30:00", "chain_done", n_legs=429)]
    w = witness(evs3, 0, "ok", now, 30)
    checks.append(("done->COMPLETED", w["verdict"] == "COMPLETED", w["verdict"]))
    # 6) 失败腿点名：rc!=0 必须被数出来，且 rc=None 不算失败
    evs4 = [ev("2026-11-30T15:50:00", "chain_start", n_legs=3),
            ev("2026-11-30T15:55:00", "leg_done", i=1, n=3, leg="ok_leg", rc=0),
            ev("2026-11-30T15:56:00", "leg_done", i=2, n=3, leg="bad_leg", rc=3),
            ev("2026-11-30T15:57:00", "leg_done", i=3, n=3, leg="unknown_rc", rc=None)]
    w = witness(evs4, 0, "ok", now, 30)
    checks.append(("failed named", len(w["failed_legs"]) == 1 and w["failed_legs"][0]["leg"] == "bad_leg",
                   str(w["failed_legs"])))
    # 7) 坏行不让整体读崩，但计入 bad_lines
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "prog.jsonl")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write('{"ts":"2026-11-30T15:50:00","event":"chain_start","round":"1","n_legs":2}\n')
            fh.write("{not json}\n")
        events, bad, state = read_events(p)
        checks.append(("bad line counted", bad == 1 and len(events) == 1, f"bad={bad} ok={len(events)}"))
    # 8) 本轮实测面（若在盘上）：判决必须是四种之一，不许 None
    live = summarize_path("bm-c", 30, now)
    checks.append(("live verdict in vocab", live["verdict"] in SENTENCE, live["verdict"]))

    ok = all(c[1] for c in checks)
    for name, passed, got in checks:
        print(f"  {'PASS' if passed else 'FAIL'} {name} -> {got}")
    print(f"{len(checks) - sum(1 for c in checks if not c[1])}/{len(checks)} PASS")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--machine", default=None, help="机器 id（默认按 --all 或 bm-c）")
    ap.add_argument("--all", action="store_true", help="三机全扫")
    ap.add_argument("--fresh-min", type=float, default=30.0)
    ap.add_argument("--json", default=None)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    now = datetime.now()
    machines = list(DEFAULT_MACHINES) if args.all else [args.machine or "bm-c"]
    faces = [summarize_path(m, args.fresh_min, now) for m in machines]
    for w in faces:
        print(headline(w))

    if args.json:
        payload = {"generated": now.isoformat(timespec="seconds"), "fresh_min": args.fresh_min,
                   "faces": faces}
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        print(f"evidence -> {args.json}")

    # rc: 0 健康（在飞/收口/从未启动都算健康态陈述）；3 = 跑到一半死了；4 = 读不懂
    worst = [w["verdict"] for w in faces]
    if "UNREADABLE" in worst:
        return 4
    if "DIED_MIDWAY" in worst:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
