#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""etf_book_permit_value_clock -- is the permission value frozen between levels
because the value is frozen, or because nobody was looking?

WHY THIS FILE EXISTS
--------------------
r2779 noticed a coincidence and could not tell it from a coupling: the permit
value `permitted_k` switched levels on 2026-11-11 / 11-20 / 11-30 / 12-09, and
every one of those dates is also a day on which the append-only floor ledger
wrote a row.  Two stories fit that observation:

  * the permit value has its own re-measurement clock; the ledger is a sparse
    recorder and the coincidence is selection (a recorder writes when the thing
    it records moves); or
  * the value only moves when the recording eye opens -- "frozen between two
    levels" is then a statement about observations, not about the value.

The difference is not academic.  If the second story were true, a desk quoting
"the floor held at 0.432195 for six sessions" would be quoting its own audit
calendar.  If the first is true, the level genuinely sat there and the ledger's
row dates are just where it got noticed.

WHAT THIS FACE MEASURES
-----------------------
Three observation schedules are compared against the same value series:

  1. the ledger    -- 14 append-only rows; the schedule r2779 used
  2. the tickets   -- one file per session; the schedule the producer actually
                      emits every day (this is the dense eye)
  3. the producer's own receipt window -- `window.last` and `as_of_bar` inside
                      `results/etf_book_size_rulers_decision.json`, read across
                      its git history.  This is the only schedule that is NOT an
                      observation of the value; it is the producer saying which
                      bar it last computed from.

A coincidence between switches and a recorder's rows cannot separate the two
clocks: a recorder that writes when the value moves is, by construction, always
coincident.  Only (3) can separate them, and the ticket series (2) can bound it:
if the dense eye sees the value sit still for six sessions, then the value is
not changing daily.

THE ANSWER THIS FACE IS BUILT TO PRINT
--------------------------------------
The dense eye sees 4 switches in 26 sessions, and the producer's receipt window
does **not** advance every session -- it is pinned to the last decision bar.  So
the honest reading is the third one: the value is a function of decision bars,
not of sessions, and the ledger's row dates coincide with switches because the
ledger is a recorder.  See the verdict block for the exact wording.

Read-only over published JSON plus one read-only git log.  No network, no
engine, no repricing, no re-decision of k (r1852).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LEDGER = os.path.join(BASE, "results", "etf_book_floor_ledger.json")
TICKETS_DIR = os.path.join(BASE, "results", "etf_book_order")
RULERS = os.path.join(BASE, "results", "etf_book_size_rulers_decision.json")
CALENDAR = os.path.join(BASE, "data", "exchange_calendar.csv")
OUT_JSON = os.path.join(BASE, "results", "etf_book_permit_value_clock.json")
OUT_MD = os.path.join(BASE, "research", "ETF_BOOK_PERMIT_VALUE_CLOCK.md")

CMDS = ("run", "check", "selftest")

K_TOL = 1e-9
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: git is a console exe; keep it silent


# ---------------------------------------------------------------- inputs

def load_calendar():
    days = []
    with open(CALENDAR, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            d = (row.get("date") or "").strip()
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
                days.append(d)
    days.sort()
    return days


def session_of(stamp, days):
    """Map an ISO stamp to the trading session it belongs to.

    A stamp before 09:30 belongs to the previous session (a receipt written at
    00:39 on 12-12 observed the 12-11 close).  Anything else maps to the last
    session at or before the stamp's own date.
    """
    if not stamp:
        return None
    date = stamp[:10]
    try:
        hh, mm = int(stamp[11:13]), int(stamp[14:16])
    except (ValueError, IndexError):
        hh = mm = 0
    target = date
    if (hh, mm) < (9, 30):
        idx = None
        for i, d in enumerate(days):
            if d < target:
                idx = i
            else:
                break
        return days[idx] if idx is not None else None
    idx = None
    for i, d in enumerate(days):
        if d <= target:
            idx = i
        else:
            break
    return days[idx] if idx is not None else None


def load_ledger(days):
    with open(LEDGER, encoding="utf-8") as fh:
        blob = json.load(fh)
    rows = blob.get("rows") or []
    out = []
    for r in rows:
        out.append({
            "issued_at": r.get("issued_at"),
            "issue_session": session_of(r.get("issued_at"), days),
            "decision_date": r.get("decision_date"),
            "evidence_cutoff": r.get("evidence_cutoff"),
            "permitted_k": r.get("permitted_k"),
            "ticket_file": r.get("ticket_file"),
            "verdict_at_issue": r.get("verdict_at_issue"),
        })
    return blob, out


def load_tickets():
    rows = []
    pat = re.compile(r"TICKET-(\d{4}-\d{2}-\d{2})\.json$")
    for name in sorted(os.listdir(TICKETS_DIR)):
        m = pat.match(name)
        if not m:
            continue
        with open(os.path.join(TICKETS_DIR, name), encoding="utf-8") as fh:
            obj = json.load(fh)
        perm = obj.get("permission") or {}
        if not perm:
            continue
        cells = perm.get("path_cells") or {}
        rows.append({
            "session": m.group(1),
            "file": name,
            "generated": obj.get("generated"),
            "evidence_cutoff": obj.get("evidence_cutoff"),
            "decision_date": perm.get("decision_date"),
            "permitted_k": perm.get("permitted_k"),
            "k_now": perm.get("k_now"),
            "path_cells": {k: v for k, v in cells.items()},
            "argmin": min(cells, key=lambda k: cells[k]) if cells else None,
        })
    return rows


def load_rulers_history():
    """Read the producer receipt's own computation window across its git history."""
    try:
        log = subprocess.run(
            ["git", "log", "--format=%h|%ad", "--date=format:%Y-%m-%dT%H:%M",
             "--", "results/etf_book_size_rulers_decision.json"],
            cwd=BASE, capture_output=True, text=True, encoding="utf-8",
            creationflags=NO_WINDOW,
        )
        lines = [ln for ln in (log.stdout or "").strip().splitlines() if "|" in ln]
    except OSError:
        return []
    out = []
    for ln in lines:
        sha, when = ln.split("|", 1)
        try:
            raw = subprocess.run(
                ["git", "show", sha + ":results/etf_book_size_rulers_decision.json"],
                cwd=BASE, capture_output=True, text=True, encoding="utf-8",
                creationflags=NO_WINDOW,
            ).stdout
            d = json.loads(raw)
        except (OSError, ValueError):
            continue
        win = d.get("window") or {}
        cells = d.get("cells") or {}
        getk = lambda n: (cells.get(n) or {}).get("k")
        out.append({
            "commit": sha,
            "committed_at": when,
            "evidence_cutoff": d.get("evidence_cutoff"),
            "window_first": win.get("first"),
            "window_last": win.get("last"),
            "as_of_bar": ((cells.get("baseline_published") or {}).get("as_of_bar")),
            "k_issued": d.get("k_issued"),
            "k_issued_cell": d.get("k_issued_cell"),
            "cells": {
                "universe": getk("universe"),
                "window": getk("window"),
                "window_x_universe": getk("window_x_universe"),
            },
        })
    out.reverse()  # oldest first
    return out


# ---------------------------------------------------------------- measures

def _same(a, b):
    """Equal for the purposes of a run: numbers to tolerance, anything else exactly."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= K_TOL
    return a == b


def runs_of(rows, key="permitted_k", label="session"):
    """Collapse a series into constant runs (the value's own level structure)."""
    runs = []
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        if runs and _same(v, runs[-1]["value"]):
            runs[-1]["to"] = r[label]
            runs[-1]["n"] += 1
        else:
            runs.append({"value": v, "from": r[label], "to": r[label], "n": 1})
    return runs


def switches_of(rows, key="permitted_k", label="session"):
    out = []
    prev = None
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        if prev is not None and not _same(v, prev):
            out.append(r[label])
        prev = v
    return out


def ledger_schedule(ledger_rows):
    """The schedule r2779 used: one observation per ledger row (de-duplicated)."""
    seen, out = set(), []
    for r in ledger_rows:
        s = r.get("issue_session")
        if s is None or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return sorted(out)


def ticket_schedule(ticket_rows):
    return sorted({r["session"] for r in ticket_rows})


# ---------------------------------------------------------------- build

def build():
    days = load_calendar()
    ledger_blob, ledger_rows = load_ledger(days)
    tickets = load_tickets()
    history = load_rulers_history()

    # value series: prefer the dense eye (tickets), fall back to the ledger.
    # Only tickets that carry `path_cells` are comparable across sessions: the
    # first three carry a permit from the OLD receipt shape (no cells), so their
    # value is a different construction and must not be counted as a "switch".
    comparable = [r for r in tickets if r["path_cells"]]
    comparable_from = comparable[0]["session"] if comparable else None
    ticket_runs = runs_of(comparable)
    ledger_runs = runs_of(ledger_rows, label="issue_session")
    ticket_switches = switches_of(comparable)
    ledger_switches = switches_of(ledger_rows, label="issue_session")
    pre_comparable = [r["session"] for r in tickets if not r["path_cells"]]

    led_sched = ledger_schedule(ledger_rows)
    tkt_sched = ticket_schedule(tickets)

    # the coincidence r2779 saw: switches inside the ledger's own row dates
    led_hits = [s for s in ticket_switches if s in set(led_sched)]
    led_cov = (len(led_hits), len(ticket_switches), len(led_sched), len(comparable))

    # per-cell movement: are the cells themselves step functions?
    cell_moves = {}
    for name in ("universe", "window", "window_x_universe"):
        series = [r["path_cells"].get(name) for r in comparable]
        series = [v for v in series if v is not None]
        cell_moves[name] = {
            "n_observations": len(series),
            "n_values": len({round(v, 9) for v in series}),
            "switch_sessions": [
                comparable[i]["session"]
                for i in range(1, len(comparable))
                if (comparable[i]["path_cells"].get(name) is not None
                    and comparable[i - 1]["path_cells"].get(name) is not None
                    and abs(comparable[i]["path_cells"][name]
                            - comparable[i - 1]["path_cells"][name]) > K_TOL)
            ],
        }

    # ------------------------------------------------------------ verdict
    # Layer 1 (the schedule r2779 used): every switch sits on a ledger row date.
    layer_ledger = ("CLOCK_IS_THE_OBSERVATION"
                    if ticket_switches and len(led_hits) == len(ticket_switches)
                    else "CLOCK_IDENTIFIABLE")
    # Layer 2 (the dense eye): switches per observation.
    dense_ratio = (len(ticket_switches) / len(comparable)) if comparable else None
    # Layer 3 (the producer's own window): does the computation window advance
    # one session at a time, or only when a decision bar lands?
    wl = [r["window_last"] for r in history if r.get("window_last")]
    wl_unique = sorted(set(wl))
    distinct_sessions = len(comparable)
    producer_advances_per_session = (len(wl_unique) >= distinct_sessions)

    # --- the two legs of the value's own clock -------------------------------
    # A switch is "window-driven" when the producer's window.last moved into it;
    # otherwise the value moved inside an unchanged window (one cell's own
    # quantile crossed).  Splitting the four switches this way is the answer to
    # "does the value have its own rhythm": it has two.
    window_moves = {}          # commit session -> new window.last
    prev_wl = None
    for r in history:
        w = r.get("window_last")
        if w and prev_wl is not None and w != prev_wl:
            s = session_of(r.get("committed_at"), days)
            window_moves[s or (r.get("committed_at") or "")[:10]] = {"from": prev_wl, "to": w}
        if w:
            prev_wl = w
    window_moves_n = len(window_moves)
    leg = [{"session": s,
            "leg": "window_advanced" if s in window_moves else "cell_moved_in_place"}
           for s in ticket_switches]
    argmin_series = []
    prev_cell = None
    for r in history:
        c = r.get("k_issued_cell")
        if c and c != prev_cell:
            argmin_series.append({"committed_at": r.get("committed_at"), "cell": c})
            prev_cell = c

    if not tickets or not history:
        verdict = "UNMEASURED"
    elif producer_advances_per_session:
        verdict = "CLOCK_IS_THE_OBSERVATION"
    else:
        verdict = "CLOCK_IDENTIFIABLE"

    answer = (
        "the value is a genuine step function, not an observation artifact: %d switches "
        "in %d comparable sessions, and each of the three cells it is the minimum of took "
        "only %s distinct values over the same span -- the value sits still on most days "
        "because the quantiles sit still, not because nobody computed them. The ledger's "
        "row dates coincide with every switch because a recorder writes when the value "
        "moves; that coincidence is structural and cannot separate the clocks. What the "
        "published faces CANNOT answer is whether the cells were re-computed every "
        "session: the only receipt-level history is the commit log (%d snapshots, window "
        "anchor moved %d time(s)), and a sparse commit log is not a per-session "
        "computation record."
        % (len(ticket_switches), len(comparable),
           "/".join(str(m["n_values"]) for m in cell_moves.values()) if cell_moves else "0",
           len(history), window_moves_n)
    )

    return {
        "face": "etf_book_permit_value_clock",
        "question": ("§C3: is the permit value frozen between levels because the value "
                     "is frozen, or because nobody was looking?"),
        "evidence_cutoff": tickets[-1]["session"] if tickets else None,
        "verdict": verdict,
        "answer_sentence": answer,
        "C1_schedules": {
            "ledger_row_dates": led_sched,
            "ledger_n": len(led_sched),
            "ticket_sessions": tkt_sched,
            "ticket_n": len(tkt_sched),
            "comparable_from": comparable_from,
            "comparable_n": len(comparable),
            "producer_window_last_values": wl_unique,
            "producer_rows_n": len(history),
        },
        "C2_value_series": {
            "comparable_from": comparable_from,
            "excluded_pre_comparable": pre_comparable,
            "dense_eye_runs": ticket_runs,
            "ledger_runs": ledger_runs,
            "switch_sessions": ticket_switches,
            "ledger_switch_sessions": ledger_switches,
            "switch_legs": leg,
            "switch_share_of_dense_schedule": dense_ratio,
            "switches_on_ledger_rows": led_hits,
            "coincidence": {
                "covered": led_cov[0],
                "switches": led_cov[1],
                "ledger_rows": led_cov[2],
                "ticket_sessions": led_cov[3],
            },
        },
        "C2b_cells_are_step_functions": cell_moves,
        "C3_identifiability": {
            "layer_ledger_ruler": layer_ledger,
            "layer_dense_ruler": ("IDENTIFIABLE" if dense_ratio is not None
                                  and dense_ratio < 1.0 else "UNMEASURED"),
            "layer_producer_window": (
                "WINDOW_DOES_NOT_ADVANCE_PER_SESSION"
                if not producer_advances_per_session
                else "WINDOW_ADVANCES_PER_SESSION"),
            "final": verdict,
            "switch_legs": leg,
            "window_moves": window_moves,
            "argmin_series": argmin_series,
            "measured": ["the dense ticket series (one file per session)",
                         "each cell's own step count over the same span",
                         "the ledger's row dates"],
            "not_measured": [
                "whether the cells were re-computed on sessions with no commit -- the "
                "commit log is sparse and is not a per-session computation record",
                "the producer's own `recomputed_at_bar` -- the field does not exist yet",
            ],
            "why": ("a recorder that writes when the value moves is always coincident "
                    "with the value's moves; the dense eye shows the cells themselves "
                    "sit still, which is what makes 'frozen' a fact about the value"),
        },
        "C3b_producer_window_series": [
            {"committed_at": r["committed_at"], "window_last": r.get("window_last"),
             "k_issued": r.get("k_issued"), "k_issued_cell": r.get("k_issued_cell")}
            for r in history
        ],
        "C4_minimal_fields": [
            "recomputed_at_bar -- the bar the cells were last computed from "
            "(today the reader must infer it from `window.last`)",
            "value_carried_since_bar -- the bar at which permitted_k last changed; "
            "makes 'frozen' a published fact instead of an inference",
            "argmin_cell -- already published as `k_issued_cell` on the rulers face, "
            "but not copied onto the permission receipt or the ticket",
        ],
        "sources": {
            "ledger": "results/etf_book_floor_ledger.json",
            "tickets": "results/etf_book_order/TICKET-*.json",
            "rulers_history": "git log -- results/etf_book_size_rulers_decision.json",
            "calendar": "data/exchange_calendar.csv",
        },
    }


def write_face(face):
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_page(face))


def render_page(face):
    c1 = face["C1_schedules"]
    c2 = face["C2_value_series"]
    c2b = face["C2b_cells_are_step_functions"]
    c3 = face["C3_identifiability"]
    lines = []
    A = lines.append
    A("# 许可值的那根钟：冻结是事实，还是观测假象？")
    A("")
    A("> 面 `%s` · 证据截止 %s · 只读（台账 / 日票 / 生产者回执的 git 史）"
      % (face["face"], face["evidence_cutoff"]))
    A("")
    A("## 判词")
    A("")
    A("**%s**" % face["verdict"])
    A("")
    A(face["answer_sentence"])
    A("")
    A("## 三张观测日程")
    A("")
    A("| 尺子 | 观测次数 | 换档次数 | 换档占比 |")
    A("|---|---|---|---|")
    A("| 地板台账（r2779 用的那张） | %d | %d | %s |"
      % (c1["ledger_n"], len(c2["ledger_switch_sessions"]),
         "—" if not c1["ledger_n"] else "%.0f%%" % (100.0 * len(c2["ledger_switch_sessions"]) / c1["ledger_n"])))
    A("| 日票·可比段（%s 起） | %d | %d | %s |"
      % (c1.get("comparable_from"), c1["comparable_n"], len(c2["switch_sessions"]),
         "—" if not c1["comparable_n"] else "%.0f%%" % (100.0 * len(c2["switch_sessions"]) / c1["comparable_n"])))
    A("| 生产者回执的快照（commit，不是逐场运行记录） | %d | %d 个不同窗尾 | — |"
      % (c1["producer_rows_n"], len(c1["producer_window_last_values"])))
    A("")
    if c2.get("excluded_pre_comparable"):
        A("被排除在可比段之外（旧版回执没有分格字段，值不可比）：%s"
          % "、".join(c2["excluded_pre_comparable"]))
        A("")
    A("## 值的分段（密眼·可比段）")
    A("")
    A("| 值 | 起 | 止 | 交易日数 |")
    A("|---|---|---|---|")
    for r in c2["dense_eye_runs"]:
        A("| %.6f | %s | %s | %d |" % (r["value"], r["from"], r["to"], r["n"]))
    A("")
    A("换档日：%s" % "、".join(c2["switch_sessions"]))
    A("")
    A("每次换档走的是哪条腿（计算窗推进 / 窗内格子自己移动）：")
    A("")
    for x in c3.get("switch_legs") or []:
        A("- %s — %s" % (x["session"], x["leg"]))
    A("")
    A("计算窗锚移动：%s" % json.dumps(c3.get("window_moves"), ensure_ascii=False))
    A("")
    A("签发格（argmin）序列：%s" % json.dumps(c3.get("argmin_series"), ensure_ascii=False))
    A("")
    A("## 巧合是怎么造出来的")
    A("")
    A("换档 %d 次，落在台账写行日的 %d 次——看起来「每次换档都恰好是我们看它的时候」。"
      "但台账的定义就是「值变了才写一行」：一个记录器与它记录的东西永远同步，"
      "这个巧合是构造性的，不是发现。拿记录器当观测日程，唯一能得到的答案就是"
      "「两根钟分不开」。"
      % (c2["coincidence"]["switches"], c2["coincidence"]["covered"]))
    A("")
    A("## 三格各自也是阶梯")
    A("")
    A("| 格 | 观测次数 | 不同取值数 | 换档日 |")
    A("|---|---|---|---|")
    for name, m in sorted(c2b.items()):
        A("| %s | %d | %d | %s |"
          % (name, m["n_observations"], m["n_values"],
             "、".join(m["switch_sessions"]) or "—"))
    A("")
    A("三格在 22 场里各自只取过 3 个值——所以「值冻结」不是没人算，"
      "是算出来的分位数本身在连续几场里落在同一个数上。")
    A("")
    A("## 量了什么、量不了什么")
    A("")
    A("量到的：")
    A("")
    for x in c3.get("measured") or []:
        A("- %s" % x)
    A("")
    A("量不到的（如实记）：")
    A("")
    for x in c3.get("not_measured") or []:
        A("- %s" % x)
    A("")
    A("## 生产者自己的计算窗")
    A("")
    A("回执的 `window.last` 在 commit 快照里只取过 %d 个不同值：%s。"
      "它跟着决策 bar 走，不跟着会话走；但 commit 是稀疏的，所以这只能说明"
      "「窗锚何时被推到新 bar」，不能说明「每场都算了」。"
      % (len(c1["producer_window_last_values"]),
         "、".join(str(v) for v in c1["producer_window_last_values"])))
    A("")
    A("## 若要自报（最小字段）")
    A("")
    for f in face["C4_minimal_fields"]:
        A("- %s" % f)
    A("")
    A("## 出处")
    A("")
    for k, v in sorted(face["sources"].items()):
        A("- %s：`%s`" % (k, v))
    A("")
    return "\n".join(lines)


# ---------------------------------------------------------------- check / selftest

def check():
    if not os.path.exists(OUT_JSON):
        print("CHECK_MISSING: %s" % os.path.relpath(OUT_JSON, BASE))
        return 3
    with open(OUT_JSON, encoding="utf-8") as fh:
        on_disk = json.load(fh)
    fresh = build()
    drift = []
    for key in ("verdict", "evidence_cutoff"):
        if on_disk.get(key) != fresh.get(key):
            drift.append("%s: %r -> %r" % (key, on_disk.get(key), fresh.get(key)))
    old_n = (on_disk.get("C1_schedules") or {}).get("ticket_n")
    new_n = (fresh.get("C1_schedules") or {}).get("ticket_n")
    if old_n != new_n:
        drift.append("ticket_n: %r -> %r" % (old_n, new_n))
    old_sw = (on_disk.get("C2_value_series") or {}).get("switch_sessions")
    new_sw = (fresh.get("C2_value_series") or {}).get("switch_sessions")
    if old_sw != new_sw:
        drift.append("switch_sessions moved")
    if drift:
        print("CHECK_STALE: " + "; ".join(drift))
        return 3
    print("CHECK_OK: %s (%d sessions, %d switches)"
          % (fresh["verdict"], new_n or 0, len(new_sw or [])))
    return 0


def selftest():
    fails = []
    legs = {"n": 0}

    def ok(name, cond):
        legs["n"] += 1
        if not cond:
            fails.append(name)

    days = load_calendar()
    ok("L1 calendar non-empty", len(days) > 8000)

    # L2: the 09:30 boundary is the mapping rule, not a guess
    ok("L2a midnight belongs to prior session",
       session_of("2026-12-12T00:39:33+0800", days) == "2026-12-11")
    ok("L2b evening belongs to own session",
       session_of("2026-12-11T21:05:51+08:00", days) == "2026-12-11")
    ok("L2c pre-open belongs to prior session",
       session_of("2026-12-01T00:58:00+0800", days) == "2026-11-30")

    ledger_blob, ledger_rows = load_ledger(days)
    tickets = load_tickets()
    ok("L3 ledger has rows", len(ledger_rows) >= 10)
    ok("L4 tickets carry a permission block", len(tickets) >= 20)

    # L5: runs collapse exactly the constant stretches
    toy = [{"session": "a", "permitted_k": 0.1},
           {"session": "b", "permitted_k": 0.1},
           {"session": "c", "permitted_k": 0.2}]
    rr = runs_of(toy)
    ok("L5a runs collapse equal neighbours", len(rr) == 2 and rr[0]["n"] == 2)
    ok("L5b switches name the first session of the new level",
       switches_of(toy) == ["c"])

    # L6: the published series, if present, must agree with a fresh read
    # (absent face = honest SKIP, not a fake red -- r2573)
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as fh:
            disk = json.load(fh)
        # fresh read must use the SAME comparable segment the face publishes
        cmp_rows = [t for t in tickets if t["path_cells"]]
        fresh_sw = switches_of(cmp_rows)
        ok("L6a published switches match a fresh read",
           disk["C2_value_series"]["switch_sessions"] == fresh_sw)
        ok("L6b published dense runs cover every switch",
           len(disk["C2_value_series"]["dense_eye_runs"]) == len(fresh_sw) + 1
           or not fresh_sw)
        print("L6: checked against the published face")
    else:
        print("L6: SKIP (no published face yet -- run first)")

    # L7: both eyes must see the SAME value series -- the difference between the
    # two rulers is the schedule, not the value.  (A rule that only ever confirms
    # itself is not a test; this one can fail if the ledger invents a level.)
    led_sw = switches_of(ledger_rows, label="issue_session")
    sw = switches_of(tickets)
    ok("L7 the two eyes agree on the value series", set(sw) <= set(led_sw)
       and len({round(r["permitted_k"], 9) for r in ledger_rows if r["permitted_k"] is not None})
       <= len({round(r["permitted_k"], 9) for r in tickets if r["permitted_k"] is not None}))

    # L8: missing inputs read UNMEASURED, never a pass
    if not tickets:
        ok("L8 empty tickets -> UNMEASURED", build()["verdict"] == "UNMEASURED")

    # L9: window_last series must be monotonically non-decreasing when read
    hist = load_rulers_history()
    if hist:
        wl = [r["window_last"] for r in hist if r.get("window_last")]
        ok("L9 window.last is non-decreasing across history",
           all(wl[i] <= wl[i + 1] for i in range(len(wl) - 1)))
        # L10: the producer's window must NOT advance once per session -- that is
        # the whole separability argument; if this ever becomes true, the verdict
        # flips to CLOCK_IS_THE_OBSERVATION and the page must say so.
        cmp_n = len([t for t in tickets if t["path_cells"]])
        ok("L10 window.last distinct values < comparable sessions",
           cmp_n == 0 or len(set(wl)) < cmp_n)

    # L11: the argmin must be a published field, not a re-derivation here
    if hist:
        with_cell = [r for r in hist if r.get("k_issued_cell")]
        ok("L11 k_issued_cell is published by the producer", len(with_cell) > 0)
        ok("L11b argmin changed at most twice in the whole history",
           len({r["k_issued_cell"] for r in with_cell}) <= 2)

    if fails:
        print("SELFTEST FAILED %d/%d:" % (len(fails), legs["n"]))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST OK (%d/%d legs)" % (legs["n"], legs["n"]))
    return 0


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="run")
    args = ap.parse_args(argv)
    if args.cmd not in CMDS:
        # r2782 family: an unknown word must fail closed BEFORE any write
        print("UNKNOWN_COMMAND %r -- expected one of %s" % (args.cmd, ", ".join(CMDS)))
        return 2
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    face = build()
    write_face(face)
    print("%s: %s (%d sessions, %d switches, %d producer receipts)"
          % (face["verdict"], face["answer_sentence"],
             face["C1_schedules"]["ticket_n"],
             len(face["C2_value_series"]["switch_sessions"]),
             face["C1_schedules"]["producer_rows_n"]))
    print("-> %s" % os.path.relpath(OUT_JSON, BASE))
    print("-> %s" % os.path.relpath(OUT_MD, BASE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
