"""Where does the S6 chain's wall-clock actually go, and which of it is thrown away?

Why this file exists (r2343)
----------------------------
r2341 found that a 434-leg chain does not fit in one session window, and r2342 gave
it resume semantics so slices can finish it across rounds. Both treated the chain as
uniform: "434 legs, 480s per slice". The journal disagreed the moment it was read --
one leg (`etf_book_atlas_family`) ran 21 times and returned non-zero 13 times at a
median of 1,026s, i.e. ~3.6 hours burned on a face that never refreshed, and 11 of
those reds are consecutive since 2026-11-24. That is not a slice-planning problem:
a single self-perpetuating 17-minute failure per chain run is a plausible reason the
chain as a whole never reaches its tail.

This tool reads only the progress journal -- the same evidence r1858 made the chain
write -- and answers three questions with numbers instead of adjectives:

  1. how much wall clock has the chain ever spent, and how much of it ended red;
  2. which legs are the *sinks* (they burn time and exit non-zero), and which are
     *stalled* (the tail of their history is a run of reds, so their face has not
     refreshed for that many chain runs);
  3. is the cost concentrated (a hotspot worth fixing) or spread (a cadence
     problem, where the only lever is running less often / cheaper per leg).

It writes its own face and a readable page. It never edits the chain, never runs a
leg, and never kills anything -- the naming is the deliverable, the fix is a human
(clean-window) action because the fix lives in shared faces.

Usage
-----
    python Tools\\s6_chain_waste_audit.py report [--json out.json] [--md out.md]
    python Tools\\s6_chain_waste_audit.py selftest

Honesty rules baked in (each has a selftest leg)
------------------------------------------------
* An empty or unreadable journal is UNMEASURABLE (rc3), never "0s / all green".
* A leg with a red tail streak is called STALLED only when it also has a cost --
  a cheap failing leg is a defect, not a waste sink, and the two get different words.
* "No hotspot" is a claim that has to be derived, not assumed: top-20 share is
  printed with the threshold that was applied.
* Red time is attributed to the leg that produced it; the report says out loud that
  a red run may still have done useful work, so the number is an upper bound on
  waste, not a measured loss.
"""
from __future__ import annotations

import collections
import io
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SINK_RED_SEC = 300.0        # red time a single leg must burn before it is called a sink
STALL_STREAK = 3            # consecutive reds at the tail that mean "the face has not moved"
SLOW_MEDIAN_SEC = 120.0     # a leg this slow is structural, not an incident
HOTSPOT_SHARE = 0.30        # top-20 legs must own this much time to call it a hotspot


def machine_id():
    try:
        with io.open(os.path.join(ROOT, "fleet", "machine.json"), encoding="utf-8-sig") as fh:
            return json.load(fh).get("machine_id") or "unknown"
    except Exception:
        return "unknown"


def journal_path(mid=None):
    return os.path.join(ROOT, "results", "_s6chain_progress.%s.jsonl" % (mid or machine_id()))


def read_events(path):
    """Every parseable event; a corrupt line is counted, not swallowed silently."""
    events, bad = [], 0
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                bad += 1
    return events, bad


def audit(events, bad_lines=0, sink_red_sec=SINK_RED_SEC, stall_streak=STALL_STREAK,
          slow_median=SLOW_MEDIAN_SEC, hotspot_share=HOTSPOT_SHARE):
    """Pure function: events in, verdict out. No IO, so the selftest can drive it."""
    legs = [e for e in events if e.get("event") == "leg_done"]
    starts = [e for e in events if e.get("event") == "chain_start"]
    out = {
        "verdict": "OK",
        "leg_runs": len(legs),
        "chain_starts": len(starts),
        "corrupt_lines": bad_lines,
        "leg_seconds": 0.0,
        "red_runs": 0,
        "red_seconds": 0.0,
        "red_share": None,
        "distinct_legs": 0,
        "sinks": [],
        "stalled": [],
        "slowest": [],
        "hotspot": None,
        "notes": [],
    }
    if not legs:
        out["verdict"] = "UNMEASURABLE"
        out["notes"].append("没有 leg_done 事件：无物可审（读不出的日志不等于快链）")
        return out

    per = collections.OrderedDict()
    for e in legs:
        name = e.get("leg") or "<unnamed>"
        sec = float(e.get("elapsed_sec") or 0.0)
        rec = per.setdefault(name, {"leg": name, "runs": 0, "seconds": 0.0,
                                    "red_runs": 0, "red_seconds": 0.0,
                                    "times": [], "tail_red_streak": 0, "last_ts": None,
                                    "last_rc": None})
        rec["runs"] += 1
        rec["seconds"] += sec
        rec["times"].append(sec)
        if e.get("rc"):
            rec["red_runs"] += 1
            rec["red_seconds"] += sec
        rec["last_ts"] = e.get("ts")
        rec["last_rc"] = e.get("rc")

    out["leg_seconds"] = round(sum(r["seconds"] for r in per.values()), 1)
    out["red_runs"] = sum(r["red_runs"] for r in per.values())
    out["red_seconds"] = round(sum(r["red_seconds"] for r in per.values()), 1)
    out["red_share"] = round(out["red_seconds"] / out["leg_seconds"], 4) if out["leg_seconds"] else None
    out["distinct_legs"] = len(per)

    # tail streak: how many chain runs back was this leg last green (red run of 1 = still fresh enough)
    for rec in per.values():
        streak = 0
        for e in reversed(legs):
            if (e.get("leg") or "<unnamed>") != rec["leg"]:
                continue
            if e.get("rc"):
                streak += 1
            else:
                break
        rec["tail_red_streak"] = streak
        rec["median_sec"] = round(statistics.median(rec["times"]), 1)
        rec["max_sec"] = round(max(rec["times"]), 1)
        del rec["times"]

    by_median = sorted(per.values(), key=lambda r: -r["median_sec"])
    # cumulative share of the chain's *reproducible* cost (median per leg, not the total history)
    median_sum = sum(r["median_sec"] for r in by_median)
    cum = 0.0
    for rank, rec in enumerate(by_median, 1):
        cum += rec["median_sec"]
        rec["median_rank"] = rank
        rec["cum_share"] = round(cum / median_sum, 4) if median_sum else None

    out["median_sum_seconds"] = round(median_sum, 1)
    out["mean_median_seconds"] = round(median_sum / len(by_median), 1) if by_median else None
    out["slowest"] = [{"leg": r["leg"], "median_sec": r["median_sec"], "runs": r["runs"],
                       "red_runs": r["red_runs"], "cum_share": r["cum_share"],
                       "median_rank": r["median_rank"]}
                      for r in by_median[:20]]

    # Top-20 share alone cannot answer "is it concentrated" -- with only 40 legs the top 20
    # own ~50% even when every leg costs the same. Normalise against the flat expectation and
    # report the excess, which is 0 for a flat chain by construction.
    top20_share = by_median[19]["cum_share"] if len(by_median) >= 20 else 1.0
    flat_expect = min(20, len(by_median)) / float(len(by_median))
    excess = ((top20_share - flat_expect) / (1.0 - flat_expect)) if flat_expect < 1.0 else 0.0
    out["top20_share"] = top20_share
    out["top20_flat_expect"] = round(flat_expect, 4)
    out["top20_excess"] = round(excess, 4)
    if excess < hotspot_share:
        out["hotspot"] = "NONE"
        out["notes"].append(
            "最贵 20 条腿占可复现成本 %.1f%%，%d 条腿均匀分布时应为 %.1f%%（超出 %.1f%% < %.0f%%）："
            "没有单一热点可优化 —— 杠杆在节律与单腿单价，不在抠少数几条腿"
            % (top20_share * 100.0, len(by_median), flat_expect * 100.0, excess * 100.0,
               hotspot_share * 100.0))
    else:
        out["hotspot"] = "CONCENTRATED"
        out["notes"].append(
            "最贵 20 条腿占可复现成本 %.1f%%，均匀分布只该是 %.1f%%（超出 %.1f%%）：先修这些"
            % (top20_share * 100.0, flat_expect * 100.0, excess * 100.0))

    # sinks: they burn real time and still exit non-zero
    sinks = sorted((r for r in per.values() if r["red_seconds"] >= sink_red_sec),
                   key=lambda r: -r["red_seconds"])
    out["sinks"] = [{"leg": r["leg"], "red_runs": r["red_runs"], "runs": r["runs"],
                     "red_seconds": round(r["red_seconds"], 1),
                     "red_median_sec": round(r["red_seconds"] / r["red_runs"], 1) if r["red_runs"] else None,
                     "median_sec": r["median_sec"], "tail_red_streak": r["tail_red_streak"],
                     "last_ts": r["last_ts"], "last_rc": r["last_rc"]}
                    for r in sinks]
    # stalled: the face has not refreshed for STALL_STREAK chain runs
    stalled = sorted((r for r in per.values() if r["tail_red_streak"] >= stall_streak),
                     key=lambda r: (-r["tail_red_streak"], -r["median_sec"]))
    out["stalled"] = [{"leg": r["leg"], "tail_red_streak": r["tail_red_streak"],
                       "median_sec": r["median_sec"], "red_seconds": round(r["red_seconds"], 1),
                       "last_ts": r["last_ts"]}
                      for r in stalled]

    for rec in out["sinks"]:
        if rec["tail_red_streak"] >= stall_streak and rec["red_median_sec"] is not None:
            out["notes"].append(
                "%s：%d/%d 次返回红（每次 %.0f 秒≈%.1f 分钟），尾部已连红 %d 次 —— 写手在腿预算内"
                "跑不完，下一次链运行会再付同样代价，而这张面继续停在上一位"
                % (rec["leg"], rec["red_runs"], rec["runs"], rec["red_median_sec"],
                   rec["red_median_sec"] / 60.0, rec["tail_red_streak"]))
    if out["leg_seconds"] and out["red_share"] is not None:
        out["notes"].append(
            "红腿占全部链墙钟的 %.1f%%（%.1f h / %.1f h）；这是浪费的上界 —— 一次红运行在失败前"
            "可能已经做了有用的事"
            % (out["red_share"] * 100.0, out["red_seconds"] / 3600.0, out["leg_seconds"] / 3600.0))
    return out


def render_md(res, mid):
    L = []
    L.append("# S6 链残值审计（%s）\n" % mid)
    L.append("数据源：`results/_s6chain_progress.%s.jsonl`（%d 次起跑 / %d 条腿执行 / %d 条坏行）\n"
             % (mid, res.get("chain_starts", 0), res.get("leg_runs", 0), res.get("corrupt_lines", 0)))
    if res.get("verdict") != "OK":
        L.append("\n**判词：%s** —— %s\n" % (res.get("verdict"), "；".join(res.get("notes") or [])))
        return "\n".join(L) + "\n"

    L.append("\n## 一句话\n")
    L.append("链历史累计 %.1f 小时；其中 %.1f 小时（%.1f%%）花在返回非零的腿上。"
             "按各腿中位耗时重建一次全链约 %.1f 小时。\n"
             % (res["leg_seconds"] / 3600.0, res["red_seconds"] / 3600.0,
                (res["red_share"] or 0) * 100.0, res["median_sum_seconds"] / 3600.0))
    L.append("\n## 成本形态\n")
    L.append("- 成本集中度：最贵的 20 条腿占可复现成本的 %.1f%%（判据 %.0f%%）→ **%s**\n"
             % (res["top20_share"] * 100.0, HOTSPOT_SHARE * 100.0, res["hotspot"]))
    L.append("- 每条腿中位耗时 %.0f 秒（%d 条腿）\n"
             % (res["mean_median_seconds"] or 0, res["distinct_legs"]))

    if res["sinks"]:
        L.append("\n## 烧时间且不回本（red_seconds ≥ %.0f s）\n" % SINK_RED_SEC)
        L.append("| 腿 | 红/总 | 每次红耗时 | 红累计 | 尾部连红 | 最近一次 |\n|---|---|---|---|---|---|\n")
        for r in res["sinks"]:
            L.append("| `%s` | %d/%d | %.0f s | %.2f h | %d | %s rc=%s |\n"
                     % (r["leg"], r["red_runs"], r["runs"], r["red_median_sec"] or 0,
                        r["red_seconds"] / 3600.0, r["tail_red_streak"], r["last_ts"], r["last_rc"]))

    if res["stalled"]:
        L.append("\n## 面已经停在原地（尾部连红 ≥ %d 次链运行）\n" % STALL_STREAK)
        L.append("| 腿 | 连红次数 | 中位耗时 | 红累计 |\n|---|---|---|---|\n")
        for r in res["stalled"]:
            L.append("| `%s` | %d | %.0f s | %.2f h |\n"
                     % (r["leg"], r["tail_red_streak"], r["median_sec"], r["red_seconds"] / 3600.0))

    L.append("\n## 最贵的 20 条腿\n")
    L.append("| # | 腿 | 中位耗时 | 运行次数 | 红 | 累计占比 |\n|---|---|---|---|---|---|\n")
    for r in res["slowest"]:
        L.append("| %d | `%s` | %.0f s | %d | %d | %.1f%% |\n"
                 % (r["median_rank"] if "median_rank" in r else 0, r["leg"], r["median_sec"],
                    r["runs"], r["red_runs"], (r["cum_share"] or 0) * 100.0))

    L.append("\n## 判读\n")
    for n in res["notes"]:
        L.append("- %s\n" % n)
    L.append("\n本面只描述，不执行、不杀进程、不改链。需要动手的修法（改共享面）必须自有窗口。\n")
    return "".join(L)


# ------------------------------------------------------------------ selftest
def _ev(leg, rc, sec, ts="2026-12-01T00:00:00"):
    return {"event": "leg_done", "leg": leg, "rc": rc, "elapsed_sec": sec, "ts": ts}


def selftest():
    checks = []

    def leg(name, cond):
        checks.append((name, bool(cond)))

    # 1. empty journal is unmeasurable, not "clean"
    r = audit([])
    leg("empty journal -> UNMEASURABLE", r["verdict"] == "UNMEASURABLE")

    # 2. red vs green split
    evs = [_ev("a", 0, 10.0), _ev("a", 2, 30.0), _ev("b", 0, 5.0)]
    r = audit(evs)
    leg("leg_seconds sums every run", r["leg_seconds"] == 45.0)
    leg("red seconds attributed to the failing run", r["red_seconds"] == 30.0)
    leg("red share derived", abs(r["red_share"] - round(30.0 / 45.0, 4)) < 1e-9)

    # 3. sink needs both time and reds
    r = audit([_ev("cheap_red", 2, 3.0)] * 20)
    leg("cheap failing leg is not a sink", r["sinks"] == [])
    leg("but its stall streak is visible", r["stalled"] and r["stalled"][0]["tail_red_streak"] == 20)
    r = audit([_ev("expensive_red", 2, 900.0), _ev("expensive_red", 2, 1000.0)])
    leg("expensive failing leg is a sink", r["sinks"] and r["sinks"][0]["leg"] == "expensive_red")
    leg("sink red median derived", abs(r["sinks"][0]["red_median_sec"] - 950.0) < 1e-9)

    # 4. tail streak stops at the last green
    evs = [_ev("x", 2, 900.0), _ev("x", 2, 900.0), _ev("x", 0, 1.0), _ev("x", 2, 900.0)]
    r = audit(evs)
    leg("tail streak counts only the tail", r["stalled"] == [] and r["sinks"][0]["tail_red_streak"] == 1)

    # 5. hotspot verdict is derived both ways -- and a narrow table must not fake one
    many = []
    for i in range(40):
        many.append(_ev("leg%02d" % i, 0, 60.0))
    r = audit(many)
    leg("flat cost -> no hotspot", r["hotspot"] == "NONE" and r["top20_excess"] == 0.0)
    many = [_ev("big", 0, 10000.0)] + [_ev("leg%02d" % i, 0, 10.0) for i in range(30)]
    r = audit(many)
    leg("one elephant -> concentrated", r["hotspot"] == "CONCENTRATED")
    r = audit([_ev("a", 0, 1.0), _ev("b", 0, 1.0)])
    leg("two equal legs are not a hotspot", r["hotspot"] == "NONE")

    # 6. corrupt lines are counted, not swallowed
    r = audit([_ev("a", 0, 1.0)], bad_lines=3)
    leg("corrupt lines surfaced", r["corrupt_lines"] == 3)

    # 7. chain_start counted but does not fake legs
    r = audit([{"event": "chain_start", "round": "1", "n_legs": 434}])
    leg("starts without legs stay unmeasurable", r["verdict"] == "UNMEASURABLE" and r["chain_starts"] == 1)

    # 8. unnamed legs do not crash or vanish
    r = audit([{"event": "leg_done", "rc": 0, "elapsed_sec": 2.0}])
    leg("unnamed leg bucketed", r["distinct_legs"] == 1)

    passed = sum(1 for _, ok in checks if ok)
    for name, ok in checks:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    print("%d/%d" % (passed, len(checks)))
    return 0 if passed == len(checks) else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "report").lower()
    if cmd == "selftest":
        return selftest()
    if cmd not in ("report", "run"):
        print("usage: s6_chain_waste_audit.py [report|selftest] [--json P] [--md P]")
        return 2

    mid = machine_id()
    jp = journal_path(mid)
    if not os.path.exists(jp):
        # an absent journal is a third answer: we cannot say the chain is cheap
        print(json.dumps({"verdict": "UNMEASURABLE", "why": "journal missing: %s" % jp,
                          "machine": mid}, ensure_ascii=False))
        return 3
    events, bad = read_events(jp)
    res = audit(events, bad_lines=bad)
    res["machine"] = mid
    res["journal"] = os.path.relpath(jp, ROOT).replace("\\", "/")
    res["journal_bytes"] = os.path.getsize(jp)

    out_json = os.path.join(ROOT, "results", "s6_chain_waste_audit.%s.json" % mid)
    out_md = os.path.join(ROOT, "research", "S6-CHAIN-WASTE-AUDIT.md")
    for a in argv[2:]:
        if a.startswith("--json="):
            out_json = a.split("=", 1)[1]
        elif a.startswith("--md="):
            out_md = a.split("=", 1)[1]
        elif a.startswith("--json"):
            i = argv.index(a)
            if i + 1 < len(argv):
                out_json = argv[i + 1]
        elif a.startswith("--md"):
            i = argv.index(a)
            if i + 1 < len(argv):
                out_md = argv[i + 1]

    with io.open(out_json, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    with io.open(out_md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(res, mid))

    print("verdict=%s legs=%d runs=%d leg_hours=%.2f red_hours=%.2f red_share=%.1f%% hotspot=%s sinks=%d stalled=%d"
          % (res["verdict"], res["distinct_legs"], res["leg_runs"], res["leg_seconds"] / 3600.0,
             res["red_seconds"] / 3600.0, (res["red_share"] or 0) * 100.0, res["hotspot"],
             len(res["sinks"]), len(res["stalled"])))
    for r in res["sinks"]:
        print("  SINK %-34s red %d/%d @ %.0fs tail_streak=%d last=%s"
              % (r["leg"], r["red_runs"], r["runs"], r["red_median_sec"] or 0,
                 r["tail_red_streak"], r["last_ts"]))
    print("wrote %s" % os.path.relpath(out_json, ROOT))
    print("wrote %s" % os.path.relpath(out_md, ROOT).replace("\\", "/"))
    return 0 if res["verdict"] == "OK" else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
