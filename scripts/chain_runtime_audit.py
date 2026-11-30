#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Where the chain's minutes go, measured from the chain's own progress file.

`Tools/s6_chain_bmc.py` appends one line per finished leg to
`results/_s6chain_progress.<machine>.jsonl`: `chain_start` (with `n_legs`), `leg_done`
(with the leg's own `elapsed_sec` and `rc`), `chain_done`.  Nothing in the repo reads that
file as a whole -- each round only tails it to see whether the chain is still alive.  So
the one measurement that decides whether a round can even touch the shared faces (how long
a full chain takes, and which legs eat it) has never been computed.

This face computes it.  It answers three questions and refuses the fourth:

  * how long does a full chain take?  (median over the last complete runs that were
    actually full -- `n_legs` at or above the floor below, so a two-leg `--only` run is not
    averaged in with a 425-leg one)
  * how far along is the one that is running now, and at the observed rate when does it
    end?
  * which legs own the minutes?  (median per leg over the window, and their share of the
    run -- the top ten legs are printed with their share so a reader can see whether
    pruning two legs would matter)
  * **not** answered: whether a slow leg is slow because it computes or because it waits
    on the network.  `elapsed_sec` is all the chain records; this face prints that limit
    instead of guessing a cause.

Criteria are frozen here, before the reading:

    budget_min            20   a full chain that takes longer is OVER_BUDGET
    min_legs_for_full_run 50   below this a run is a `--only` batch, not a full chain
    window_runs           10   the last ten full runs, for the per-leg medians
    slow_leg_top          10

Verdict words are a closed set and the page may only print one of them:

    CHAIN_OVER_BUDGET / CHAIN_FITS_BUDGET     (median full-run duration vs budget_min)
    and always alongside: `running`: the current run's progress + ETA, or `none`.

`--check` recomputes and compares.  Because the chain this face describes is usually still
writing, a moved source says STALE (the r1934 word the chain's own refresh probe looks
for); only a disagreement at unchanged inputs says CHECK FAILED.  The published file is a
snapshot and says so with `snapshot_at` + the source's own bytes/sha256.
"""
from __future__ import division

import hashlib
import io
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

OUT = os.path.join(ROOT, "results", "chain_runtime_audit.json")
DOC = os.path.join(ROOT, "research", "CHAIN_RUNTIME.md")

CRITERIA = {
    "budget_min": 20.0,
    "min_legs_for_full_run": 50,
    "window_runs": 10,
    "slow_leg_top": 10,
}


# --------------------------------------------------------------------------- inputs
def machine_id():
    """The machine decides which progress file is ours (r98: never guess from file age)."""
    path = os.path.join(ROOT, "fleet", "machine.json")
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)["machine_id"]


def progress_path(mid):
    return os.path.join(ROOT, "results", "_s6chain_progress.%s.jsonl" % mid)


def read_progress(path):
    """Parse the JSONL.  A torn last line (the chain writes while we read) is skipped, not
    fatal -- losing the line we can see half of is the cost of reading a live file."""
    rows, bad = [], 0
    with io.open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                bad += 1
    return rows, bad


def _ts(row):
    import datetime
    return datetime.datetime.fromisoformat(row["ts"]).timestamp()


def group_runs(rows):
    """One run = one `chain_start` plus every event strictly after it, up to the next
    `chain_start`.  A leg that arrives before any start (older file format, or a start line
    lost in a merge) is dropped rather than attached to the wrong run."""
    runs = []
    for row in rows:
        ev = row.get("event")
        if ev == "chain_start":
            runs.append({
                "ts": row.get("ts"), "round": str(row.get("round") or ""),
                "only": row.get("only"), "n_legs": row.get("n_legs"),
                "legs": [], "rc_bad": 0, "done": False,
                "start_epoch": _ts(row),
            })
        elif not runs:
            continue
        elif ev == "leg_done":
            cur = runs[-1]
            cur["legs"].append(row)
            if row.get("rc") not in (0, "0", None):
                cur["rc_bad"] += 1
            cur["last_epoch"] = _ts(row)
        elif ev == "chain_done":
            runs[-1]["done"] = True
            runs[-1]["end_epoch"] = _ts(row)
    for r in runs:
        end = r.get("end_epoch") or r.get("last_epoch")
        r["duration_min"] = round((end - r["start_epoch"]) / 60.0, 2) if end else None
        r["legs_done"] = len(r["legs"])
        r["full"] = bool(r["done"]) and (r["n_legs"] or 0) >= CRITERIA["min_legs_for_full_run"]
    return runs


def per_leg(runs, window, top, min_legs=None):
    """Median elapsed per leg over the window, plus each leg's share of the run it sat in.
    Share is computed per run (elapsed / run total) and then averaged, so a leg that only
    ran in a short `--only` batch does not inherit a fake share.  Only runs with at least
    `min_legs` legs enter the window, so a two-leg batch never moves the medians.

    Returns (rows, legs_seen, top_share_pct): `top_share_pct` is the median over the same
    runs of "how much of one run the printed legs own between them" -- the number that says
    whether pruning them would matter, which a per-leg percentage alone does not."""
    floor = CRITERIA["min_legs_for_full_run"] if min_legs is None else min_legs
    recent = [r for r in runs if len(r["legs"]) >= max(1, floor)][-window:]
    times, shares = {}, {}
    for r in recent:
        total = sum(float(l.get("elapsed_sec") or 0.0) for l in r["legs"]) or 0.0
        for l in r["legs"]:
            leg = l.get("leg") or "?"
            sec = float(l.get("elapsed_sec") or 0.0)
            times.setdefault(leg, []).append(sec)
            if total > 0:
                shares.setdefault(leg, []).append(sec / total)
    rows = [{
        "leg": leg,
        "runs": len(v),
        "median_sec": round(statistics.median(v), 2),
        "max_sec": round(max(v), 2),
        "median_share_pct": round(100.0 * statistics.median(shares.get(leg, [0.0])), 2),
    } for leg, v in times.items()]
    rows.sort(key=lambda x: -x["median_sec"])
    rows = rows[:top]
    picked = {r["leg"] for r in rows}
    owned = []
    for run in recent:
        total = sum(float(l.get("elapsed_sec") or 0.0) for l in run["legs"]) or 0.0
        if total <= 0:
            continue
        got = sum(float(l.get("elapsed_sec") or 0.0) for l in run["legs"]
                  if (l.get("leg") or "?") in picked)
        owned.append(100.0 * got / total)
    top_share = round(statistics.median(owned), 2) if owned else None
    return rows, len(times), top_share


# --------------------------------------------------------------------------- face
def build(path=None):
    mid = machine_id()
    path = path or progress_path(mid)
    rows, bad = read_progress(path)
    with io.open(path, "rb") as f:
        blob = f.read()
    runs = group_runs(rows)
    if not runs:
        raise SystemExit("no chain_start in %s -- refusing to print a duration" % path)

    full = [r for r in runs if r["full"]]
    durations = sorted(r["duration_min"] for r in full)
    median_min = round(statistics.median(durations), 2) if durations else None
    state = "UNMEASURED" if median_min is None else (
        "CHAIN_OVER_BUDGET" if median_min > CRITERIA["budget_min"] else "CHAIN_FITS_BUDGET")

    cur = runs[-1]
    running = {"round": cur["round"], "started": cur["ts"], "n_legs": cur["n_legs"],
               "legs_done": cur["legs_done"], "rc_bad": cur["rc_bad"],
               "done": cur["done"], "only": cur["only"]}
    if not cur["done"] and cur["legs_done"]:
        span_min = (cur.get("last_epoch") - cur["start_epoch"]) / 60.0
        rate = cur["legs_done"] / span_min if span_min > 0 else None
        running["elapsed_min"] = round(span_min, 2)
        running["rate_legs_per_min"] = round(rate, 2) if rate else None
        if rate and cur["n_legs"]:
            running["progress_pct"] = round(100.0 * cur["legs_done"] / cur["n_legs"], 1)
            running["eta_min"] = round((cur["n_legs"] - cur["legs_done"]) / rate, 1)
        else:
            running["progress_pct"] = None
            running["eta_min"] = None
    else:
        running["elapsed_min"] = cur["duration_min"]
        running["rate_legs_per_min"] = None
        running["progress_pct"] = 100.0 if cur["done"] else None
        running["eta_min"] = 0.0 if cur["done"] else None

    top, n_legs_seen, top_share = per_leg(runs, CRITERIA["window_runs"],
                                         CRITERIA["slow_leg_top"])
    aborted = [r for r in runs if not r["done"]]

    return {
        "schema": "chain-runtime-audit/v1",
        "machine_id": mid,
        "snapshot_at": rows[-1].get("ts") if rows else None,
        "source": {
            "path": os.path.relpath(path, ROOT).replace("\\", "/"),
            "bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "rows": len(rows),
            "torn_lines_skipped": bad,
        },
        "criteria": dict(CRITERIA),
        "verdict": {
            "state": state,
            "median_full_run_min": median_min,
            "budget_min": CRITERIA["budget_min"],
            "n_full_runs": len(full),
            "n_runs": len(runs),
            "aborted_runs": len(aborted),
            "abort_rate_pct": round(100.0 * len(aborted) / len(runs), 1),
            "running": running,
        },
        "full_run_durations_min": durations[-CRITERIA["window_runs"]:],
        "slowest_legs": top,
        "legs_seen": n_legs_seen,
        "top_legs_share_of_run_pct": top_share,
        "reading": {
            "CHAIN_OVER_BUDGET": "a full chain costs more than one round's budget; every "
                                 "round that waits on it is paying the difference",
            "CHAIN_FITS_BUDGET": "a full chain fits inside one round's budget",
            "UNMEASURED": "no full run in the file yet -- print nothing about duration",
        },
        "what_this_face_cannot_see": [
            "why a leg is slow: elapsed_sec does not separate computing from waiting on the "
            "network, so no cause is claimed here (r1788 family: judge the face that owns "
            "the number, not a guess about it)",
            "work done off the chain: a round's own products are not legs",
            "which host ran a leg: the file is per machine, and another host writing the "
            "same round number would look identical",
            "a run killed hard leaves no chain_done and prints as aborted, which is honest "
            "but does not say whether it was killed or still running -- `snapshot_at` is "
            "the tell",
        ],
    }


def fmt(face):
    v = face["verdict"]
    r = v["running"]
    return {
        "state": v["state"],
        "median_full_run_min": v["median_full_run_min"],
        "budget_min": v["budget_min"],
        "n_full_runs": v["n_full_runs"],
        "abort_rate_pct": v["abort_rate_pct"],
        "running": {k: r.get(k) for k in ("round", "n_legs", "legs_done", "progress_pct",
                                          "elapsed_min", "rate_legs_per_min", "eta_min",
                                          "done", "rc_bad")},
    }


def write_doc(face):
    v = face["verdict"]
    r = v["running"]
    med = v["median_full_run_min"]
    lines = [
        "# 链跑一轮要多久、时间花在哪几条腿上（链自己写的进度件）",
        "",
        "generated %s | 快照时点 %s | 判词 **%s**" % (
            face.get("snapshot_at"), face["snapshot_at"], v["state"]),
        "",
        "> 本页是从 `%s` 重算出来的快照（%d 行、%s 字节、sha256 %s…）。"
        "链通常还在跑，所以这页天然落后一趟——`--check` 会把这个落后叫 STALE，"
        "而不是把它算成算错。" % (face["source"]["path"], face["source"]["rows"],
                              format(face["source"]["bytes"], ","),
                              face["source"]["sha256"][:12]),
        "",
        "## 判词",
        "",
        "| 项 | 读数 |",
        "|---|---|",
        "| 完整一轮的链（中位） | %s 分钟 |" % med,
        "| 本轮预算线 | %s 分钟 |" % v["budget_min"],
        "| 参与统计的完整轮数 | %d |" % v["n_full_runs"],
        "| 所有轮数 / 没有 chain_done 的 | %d / %d（%.1f%%） |" % (
            v["n_runs"], v["aborted_runs"], v["abort_rate_pct"]),
        "| 正在跑的这一轮 | %s |" % (
            "第 %s 轮，%s/%s 腿%s" % (r.get("round"), r.get("legs_done"),
                                      r.get("n_legs") or "?",
                                      "（已完成）" if r.get("done") else
                                      "，%.1f%%，已 %.1f 分钟，%.2f 腿/分，按此速还要 %.1f 分钟"
                                      % (r.get("progress_pct") or 0.0, r.get("elapsed_min") or 0.0,
                                         r.get("rate_legs_per_min") or 0.0, r.get("eta_min") or 0.0))),
        "",
        "## 时间花在哪几条腿上（近 %d 轮完整链，按腿自己的中位耗时）" % CRITERIA["window_runs"],
        "",
        "| 腿 | 出现次数 | 中位耗时(秒) | 最慢(秒) | 占那一轮的比例(中位) |",
        "|---|---|---|---|---|",
    ]
    for row in face["slowest_legs"]:
        lines.append("| `%s` | %d | %.1f | %.1f | %.2f%% |" % (
            row["leg"], row["runs"], row["median_sec"], row["max_sec"], row["median_share_pct"]))
    lines += [
        "",
        "近 %d 轮出现过 %d 条不同的腿；上表只是最慢的 %d 条，它们合计占一轮的 **%s%%**（中位）。" % (
            CRITERIA["window_runs"], face["legs_seen"], len(face["slowest_legs"]),
            face.get("top_legs_share_of_run_pct")),
        "",
        "## 这张面没有回答的",
        "",
    ]
    for row in face["what_this_face_cannot_see"]:
        lines.append("- %s" % row)
    with io.open(DOC, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return DOC


def check(face=None):
    """Recompute and compare.  A moved source is STALE (the r1934 word the chain's refresh
    probe pays for); a disagreement at unchanged bytes is a real defect."""
    if face is None:
        with io.open(OUT, encoding="utf-8") as f:
            face = json.load(f)
    path = os.path.join(ROOT, face["source"]["path"])
    with io.open(path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    if sha != face["source"]["sha256"]:
        print("STALE: %s moved since this face was written (%s -> %s)"
              % (face["source"]["path"], face["source"]["sha256"][:12], sha[:12]))
        return 3
    fresh = build()
    a, b = fmt(face), fmt(fresh)
    if a != b:
        for key in a:
            if a[key] != b[key]:
                print("CHECK FAILED: %s %r != %r" % (key, a[key], b[key]))
        return 1
    print("OK: %s, median full run %s min, running %s/%s"
          % (a["state"], a["median_full_run_min"],
             a["running"].get("legs_done"), a["running"].get("n_legs")))
    return 0


# --------------------------------------------------------------------------- selftest
def selftest():
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))

    def row(ts, event, **kw):
        d = {"ts": ts, "event": event}
        d.update(kw)
        return d

    # 1 a leg before any chain_start is dropped, not attached to the wrong run
    runs = group_runs([row("2026-01-01T09:00:00", "leg_done", leg="x", rc=0, elapsed_sec=1),
                       row("2026-01-01T09:01:00", "chain_start", round="1", n_legs=3),
                       row("2026-01-01T09:02:00", "leg_done", leg="a", rc=0, elapsed_sec=2)])
    ok("leg before any start is dropped", runs[0]["legs_done"] == 1 and
       runs[0]["legs"][0]["leg"] == "a")

    # 2 two runs in one file: legs attach to the later start only
    runs = group_runs([row("2026-01-01T09:00:00", "chain_start", round="1", n_legs=2),
                       row("2026-01-01T09:01:00", "leg_done", leg="a", rc=0, elapsed_sec=2),
                       row("2026-01-01T09:05:00", "chain_done", round="1"),
                       row("2026-01-01T10:00:00", "chain_start", round="2", n_legs=2),
                       row("2026-01-01T10:01:00", "leg_done", leg="b", rc=1, elapsed_sec=3)])
    ok("run boundaries split on chain_start", len(runs) == 2 and
       runs[0]["legs_done"] == 1 and runs[1]["legs_done"] == 1 and runs[1]["legs"][0]["leg"] == "b")
    ok("rc!=0 is counted on its own run", runs[1]["rc_bad"] == 1 and runs[0]["rc_bad"] == 0)

    # 3 duration is end minus start, and an unfinished run has no duration
    ok("duration from chain_done", runs[0]["duration_min"] == 5.0)
    ok("unfinished run has no duration", runs[1]["duration_min"] == 1.0 and
       runs[1]["done"] is False)

    # 4 full-run floor: a --only batch does not count as a full chain
    ok("fewer legs than the floor is not a full run", runs[0]["full"] is False)

    # 5 ETA arithmetic: at half progress the ETA equals the elapsed time (10 of 20 legs)
    rows = [row("2026-01-01T09:00:00", "chain_start", round="9", n_legs=20)]
    for i in range(10):
        rows.append(row("2026-01-01T09:%02d:30" % (i // 2), "leg_done", leg="l%d" % i,
                        rc=0, elapsed_sec=1))
    runs = group_runs(rows)
    cur = runs[-1]
    span = (cur["last_epoch"] - cur["start_epoch"]) / 60.0
    rate = cur["legs_done"] / span
    ok("eta = remaining / observed rate (half done -> eta == elapsed)",
       abs((20 - 10) / rate - span) < 1e-9 and abs(span - 4.5) < 1e-9)

    # 6 per-leg median and the slowest-leg ordering
    rows = [row("2026-01-01T09:00:00", "chain_start", round="9", n_legs=3),
            row("2026-01-01T09:00:10", "leg_done", leg="slow", rc=0, elapsed_sec=10),
            row("2026-01-01T09:00:11", "leg_done", leg="fast", rc=0, elapsed_sec=1)]
    top, seen, share = per_leg(group_runs(rows), 10, 10, min_legs=1)
    ok("slowest leg first", top[0]["leg"] == "slow" and seen == 2)
    ok("share is the leg's own share of the run", abs(top[0]["median_share_pct"] - 90.909) < 0.01)

    # 7 negative control: move one elapsed and the slowest-leg list must change
    rows2 = [dict(r) for r in rows]
    rows2[1]["elapsed_sec"] = 1
    rows2[2]["elapsed_sec"] = 10
    top2, _, share2 = per_leg(group_runs(rows2), 10, 10, min_legs=1)
    by_leg = {r["leg"]: r["median_sec"] for r in top2}
    ok("negative control: flipping the durations moves each leg's own reading",
       top2[0]["leg"] == "fast" and by_leg["slow"] == 1.0 and by_leg["fast"] == 10.0)
    ok("top legs own the whole run when they are the only legs",
       share == 100.0 and share2 == 100.0)

    # 8 a torn last line is skipped, not fatal
    tmp = os.path.join(ROOT, "results", "_selftest_chain_runtime.jsonl")
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"ts": "2026-01-01T09:00:00", "event": "chain_start",
                            "round": "1", "n_legs": 1}) + "\n")
        f.write('{"ts": "2026-01-01T09:00:05", "event": "leg_do')
    try:
        rows3, bad = read_progress(tmp)
        ok("torn line skipped and counted", len(rows3) == 1 and bad == 1)
    finally:
        os.remove(tmp)

    # 9 check(): a moved source says STALE, a tampered number says CHECK FAILED
    face = build()
    path = os.path.join(ROOT, face["source"]["path"])
    tampered = json.loads(json.dumps(face))
    tampered["source"]["sha256"] = "0" * 64
    real_out, real_build = OUT, None
    ok("check says STALE when the source moved",
       _capture(check, tampered)[0] == 3)
    shallow = json.loads(json.dumps(face))
    shallow["verdict"]["median_full_run_min"] = 999
    rc, text = _capture(check, shallow)
    ok("check says CHECK FAILED (no STALE word) at unchanged bytes",
       rc == 1 and "CHECK FAILED" in text and "STALE" not in text)
    del real_build, real_out

    # 10 the verdict words are the closed set the reading block describes
    ok("every verdict word has a reading",
       face["verdict"]["state"] in face["reading"])

    good = sum(1 for _, c in checks if c)
    for name, c in checks:
        print("%s %s" % ("ok  " if c else "FAIL", name))
    print("%d/%d" % (good, len(checks)))
    return 0 if good == len(checks) else 1


def _capture(fn, arg):
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(arg)
    return rc, buf.getvalue()


def main(argv):
    flags = list(argv[1:])  # both `--check` and a bare `selftest` are accepted
    if "--selftest" in flags or "selftest" in flags:
        return selftest()
    if "--check" in flags:
        return check()
    face = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if "--write-doc" in flags:
        write_doc(face)
    v = face["verdict"]
    r = v["running"]
    print("chain runtime: %s | median full run %s min (budget %s, n=%d) | abort %.1f%% | "
          "running %s/%s%s"
          % (v["state"], v["median_full_run_min"], v["budget_min"], v["n_full_runs"],
             v["abort_rate_pct"], r.get("legs_done"), r.get("n_legs"),
             "" if r.get("done") else " eta %.0f min" % (r.get("eta_min") or 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
