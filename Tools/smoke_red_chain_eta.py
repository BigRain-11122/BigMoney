"""Which of the smoke suite's reds are owned by a chain leg that has not run yet.

Why this exists (r2648)
-----------------------
The 09:15 suite said five reds and every one of them was a "published face
re-derives" red.  All five faces are written by legs of the S6 chain that was
running at that moment (round 2647, 513 legs, i=211 at 09:26) -- so the next
round's first question is not "how do we fix them" but "has the writer even
run".  Getting that wrong is expensive in both directions: a round that
"fixes" a face the chain is about to rewrite burns a contention window, and a
round that waits on a writer that already ran lets a real defect sit.

This tool answers only that question, with positions instead of adjectives:

* it reads the red rows from the latest smoke transcript (`results/_smoke_*.out.txt`),
* it reads the chain's leg order from `Tools/s6_chain_bmc.py` (AST, via
  `s6_red_attrib.parse_legs` -- same parser, not a copy),
* it reads `results/_s6chain_progress.<machine>.jsonl` for the running round's
  per-leg completion index and timestamps,
* and for each red it maps the face to the leg(s) that write it, then says one
  of: WAITING_ON_CHAIN (with an ETA), WRITER_RAN_AFTER_SMOKE (re-ask the leg),
  SURVIVED_WRITER (the face stayed red through its own writer -- a defect),
  CHAIN_NOT_MOVING (writers pending but the chain has gone quiet), or UNMAPPED.

The mapping table below is explicit and short; anything not in it falls back to
a longest-name match against the chain's own leg names, and anything still
unmatched is reported UNMAPPED rather than guessed into a bucket.

Usage
-----
    python Tools\\smoke_red_chain_eta.py run
    python Tools\\smoke_red_chain_eta.py run --json results/smoke_red_chain_eta.bm-c.json
    python Tools\\smoke_red_chain_eta.py check
    python Tools\\smoke_red_chain_eta.py selftest

Exit codes: 0 = every red attributed, 1 = at least one red survives its writer
or cannot be mapped ("someone must look"), 2 = inputs unreadable, 3 = usage.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

PROGRESS_FMT = os.path.join(ROOT, "results", "_s6chain_progress.%s.jsonl")
SMOKE_GLOB = os.path.join(ROOT, "results", "_smoke_*.out.txt")
OUT_DEFAULT = os.path.join(ROOT, "results", "smoke_red_chain_eta.%s.json")

# A chain leg at 0-based table index N reports `i = N + 1` when it finishes.
ALIVE_SEC = 600
ETA_WINDOW = 60

# face -> (writer legs, why).  Kept short on purpose: a red that is not here
# falls back to matching the chain's leg names, then to UNMAPPED.
RULES = [
    ("CEO one-pager",
     ["daily_report", "etf_book_ceo_page"],
     "the parity counterpart is today's daily report section 9; the page itself "
     "is redrawn by etf_book_ceo_page"),
    ("data lane freshness board",
     ["data_lane_freshness_close", "data_lane_freshness"],
     "the board is re-derived at the close leg, after the lane update legs have run"),
    ("capital_union_decision",
     ["capital_union_decision"],
     "the face's own leg checks, then republishes when the union moved"),
    ("book_mix_resid_placebo",
     ["book_mix_resid_placebo"],
     "the published placebo is re-derived by its own leg"),
    ("etf_book_brake_sensitivity",
     ["etf_book_brake_sensitivity"],
     "the arms are re-derived by their own leg"),
]


def machine_id() -> str:
    try:
        with open(os.path.join(ROOT, "fleet", "machine.json"), encoding="utf-8") as fh:
            return json.load(fh).get("machine_id") or "unknown"
    except Exception:
        return "unknown"


def latest_smoke():
    hits = glob.glob(SMOKE_GLOB)
    if not hits:
        return None
    return max(hits, key=lambda p: os.path.getmtime(p))


def parse_reds(text: str):
    """`[FAIL] <subject> | exit=<rc> | <detail>` rows from a suite transcript."""
    rows = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("[FAIL]"):
            continue
        body = line[len("[FAIL]"):].strip()
        parts = [p.strip() for p in body.split("|")]
        subject = parts[0]
        rc = ""
        detail = ""
        for p in parts[1:]:
            if p.startswith("exit="):
                rc = p.split("=", 1)[1]
            elif p and not detail:
                detail = p
        if not detail and len(parts) > 2:
            detail = " | ".join(parts[2:])
        rows.append({"subject": subject, "exit": rc, "detail": detail})
    return rows


def parse_progress(text: str):
    """Leg-done events of the latest round, in file order."""
    evs = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        evs.append(e)
    starts = [e for e in evs if e.get("event") == "chain_start" and e.get("round")]
    if not starts:
        return None, []
    rnd = starts[-1].get("round")
    start_idx = evs.index(starts[-1])
    legs = [e for e in evs[start_idx:]
            if e.get("event") == "leg_done" and str(e.get("round")) == str(rnd)]
    return str(rnd), legs


def chain_state(round_no, leg_events, now_ts):
    if not leg_events:
        return {"round": round_no, "done": 0, "n": None, "running": False,
                "last_ts": None, "mean_sec": None, "quiet_sec": None}
    last = leg_events[-1]
    window = [e.get("elapsed_sec") for e in leg_events[-ETA_WINDOW:]
              if isinstance(e.get("elapsed_sec"), (int, float))]
    mean = (sum(window) / len(window)) if window else None
    last_ts = last.get("ts")
    quiet = None
    try:
        quiet = max(0.0, now_ts - time.mktime(time.strptime(last_ts, "%Y-%m-%dT%H:%M:%S")))
    except Exception:
        quiet = None
    return {"round": round_no, "done": int(last.get("i") or 0),
            "n": int(last.get("n") or 0), "last_ts": last_ts,
            "mean_sec": round(mean, 2) if mean else None,
            "quiet_sec": round(quiet, 1) if quiet is not None else None,
            "running": bool(quiet is not None and quiet <= ALIVE_SEC)}


def map_writers(subject: str, order):
    hits = [name for name in order if name and name in subject]
    if hits:
        hits.sort(key=len, reverse=True)
        return hits, "name-match"
    return [], "no rule, no name match"


def _rule_writers(subject: str, order):
    for key, legs, why in RULES:
        if key in subject:
            present = [n for n in legs if n in order]
            missing = [n for n in legs if n not in order]
            return present, why + ((" [absent from LEGS: %s]" % ",".join(missing))
                                   if missing else "")
    return None, None


def attribute(reds, order, leg_events, smoke_ts, now_ts, round_no=None):
    """Pure core: reds + chain order + progress -> per-red verdicts."""
    cs = chain_state(round_no, leg_events, now_ts)
    done_i = cs["done"]
    index_of = {name: i + 1 for i, name in enumerate(order)}
    done_at = {}
    for e in leg_events:
        done_at[str(e.get("leg"))] = e

    rows = []
    for red in reds:
        writers, why = _rule_writers(red["subject"], order)
        if writers is None:
            writers, why = map_writers(red["subject"], order)
        wrows = []
        for name in writers:
            idx = index_of.get(name)
            ev = done_at.get(name)
            if ev is not None:
                wrows.append({"leg": name, "order": idx, "status": "done",
                              "done_ts": ev.get("ts"), "rc": ev.get("rc"),
                              "eta_min": 0.0})
            elif idx is not None and idx <= done_i:
                wrows.append({"leg": name, "order": idx, "status": "missed",
                              "done_ts": None, "rc": None, "eta_min": None})
            else:
                remain = (idx - done_i) if idx is not None else None
                eta = (round(remain * cs["mean_sec"] / 60.0, 1)
                       if (remain is not None and cs["mean_sec"]) else None)
                wrows.append({"leg": name, "order": idx, "status": "pending",
                              "done_ts": None, "rc": None, "eta_min": eta})

        pend = [w for w in wrows if w["status"] == "pending"]
        missed = [w for w in wrows if w["status"] == "missed"]
        after = []
        for w in wrows:
            if w["status"] != "done" or not w.get("done_ts"):
                continue
            try:
                t = time.mktime(time.strptime(w["done_ts"], "%Y-%m-%dT%H:%M:%S"))
            except Exception:
                continue
            if smoke_ts is not None and t > smoke_ts:
                after.append(w)

        if not wrows:
            verdict = "UNMAPPED"
        elif missed:
            verdict = "WRITER_MISSED_IN_CHAIN"
        elif pend:
            verdict = ("WAITING_ON_CHAIN" if cs["running"]
                       else "CHAIN_NOT_MOVING")
        elif after:
            verdict = "WRITER_RAN_AFTER_SMOKE"
        else:
            verdict = "SURVIVED_WRITER"

        eta_vals = [w["eta_min"] for w in pend if w.get("eta_min") is not None]
        rows.append({
            "red": red["subject"],
            "exit": red.get("exit"),
            "detail": (red.get("detail") or "")[:300],
            "why": why,
            "writers": wrows,
            "verdict": verdict,
            "eta_min": max(eta_vals) if eta_vals else None,
        })
    return cs, rows


def summarize(rows):
    if not rows:
        return "CLEAR", 0
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    if all(r["verdict"] == "WAITING_ON_CHAIN" for r in rows):
        return "ALL_WAITING_ON_CHAIN", 0
    if any(r["verdict"] in ("SURVIVED_WRITER", "WRITER_MISSED_IN_CHAIN", "UNMAPPED")
           for r in rows):
        return "SOME_NEED_A_LOOK", 1
    if any(r["verdict"] == "CHAIN_NOT_MOVING" for r in rows):
        return "CHAIN_NOT_MOVING", 1
    if any(r["verdict"] == "WAITING_ON_CHAIN" for r in rows):
        return "SOME_WAITING_SOME_MOVED", 0
    return "ALL_WRITERS_MOVED_AFTER_SMOKE", 0


def build(json_path=None):
    import s6_red_attrib as sibling  # same LEGS parser, not a copy
    mid = machine_id()
    smoke = latest_smoke()
    prog = PROGRESS_FMT % mid
    if not smoke or not os.path.exists(prog):
        print("missing input: smoke=%s progress=%s" % (smoke, prog))
        return 2, None
    with open(smoke, encoding="utf-8", errors="replace") as fh:
        reds = parse_reds(fh.read())
    smoke_ts = os.path.getmtime(smoke)
    with open(prog, encoding="utf-8", errors="replace") as fh:
        round_no, leg_events = parse_progress(fh.read())
    legs = sibling.parse_legs()
    order = list(legs.keys())
    cs, rows = attribute(reds, order, leg_events, smoke_ts, time.time(),
                         round_no=round_no)
    verdict, need_look = summarize(rows)

    eta_finish = None
    if cs.get("mean_sec") and cs.get("n"):
        eta_finish = round((cs["n"] - cs["done"]) * cs["mean_sec"] / 60.0, 1)
    face = {
        "schema": "smoke-red-chain-eta/v1",
        "machine": mid,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdict": verdict,
        "smoke": {"path": os.path.relpath(smoke, ROOT).replace("\\", "/"),
                  "mtime": time.strftime("%Y-%m-%dT%H:%M:%S",
                                         time.localtime(smoke_ts)),
                  "fail_rows": len(reds)},
        "chain": {**cs, "eta_finish_min": eta_finish},
        "counts": {v: sum(1 for r in rows if r["verdict"] == v)
                   for v in sorted({r["verdict"] for r in rows})},
        "rows": rows,
        "note": ("位置取自链自己的 progress.jsonl（i=N+1 完成序）与 LEGS 表"
                 "（AST·同一解析器）；ETA=剩余腿数×最近 %d 腿均值，墙钟会漂；"
                 "WAITING_ON_CHAIN 不是缺陷，是还没轮到" % ETA_WINDOW),
    }
    path = json_path or (OUT_DEFAULT % mid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    print("smoke=%s (%d red rows) chain round=%s done=%s/%s running=%s"
          % (face["smoke"]["path"], len(reds), cs.get("round"), cs.get("done"),
             cs.get("n"), cs.get("running")))
    print("verdict=%s" % verdict)
    for r in rows:
        pos = ", ".join("%s@%s(%s)" % (w["leg"], w.get("order"),
                                       w["status"] + ("+%smin" % w["eta_min"]
                                                      if w.get("status") == "pending"
                                                      and w.get("eta_min") is not None else ""))
                        for w in r["writers"]) or "-"
        print("  %-14s %s" % (r["verdict"], r["red"][:88]))
        print("      writers: %s%s" % (pos,
                                       "" if r["eta_min"] is None
                                       else "  (eta %s min)" % r["eta_min"]))
    print("face -> %s" % path)
    return (0 if not need_look else 1), face


def _staleness(face, smoke_path, smoke_mtime, round_no, done_i):
    problems, stales = [], []
    if not face:
        return ["no face"], stales
    if face.get("machine") != machine_id():
        problems.append("face is for %s, this host is %s"
                        % (face.get("machine"), machine_id()))
    sm = face.get("smoke") or {}
    if smoke_path and sm.get("path") and sm["path"] != os.path.relpath(
            smoke_path, ROOT).replace("\\", "/"):
        stales.append("smoke transcript moved to %s" % sm["path"])
    if smoke_mtime is not None and sm.get("mtime"):
        now_s = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(smoke_mtime))
        if now_s != sm["mtime"]:
            stales.append("smoke transcript rewritten at %s (face saw %s)"
                          % (now_s, sm["mtime"]))
    ch = face.get("chain") or {}
    if round_no is not None and str(ch.get("round")) != str(round_no):
        stales.append("chain moved to round %s (face saw %s)"
                      % (round_no, ch.get("round")))
    if done_i is not None and ch.get("done") != done_i:
        stales.append("chain advanced to %s (face saw %s)"
                      % (done_i, ch.get("done")))
    for r in face.get("rows") or []:
        ws = r.get("writers") or []
        pend = any(w.get("status") == "pending" for w in ws)
        if r.get("verdict") == "WAITING_ON_CHAIN" and not pend:
            problems.append("WAITING_ON_CHAIN row has no pending writer: %s"
                            % r.get("red"))
        if r.get("verdict") == "SURVIVED_WRITER" and pend:
            problems.append("SURVIVED_WRITER row still has a pending writer: %s"
                            % r.get("red"))
    return problems, stales


def check(json_path=None):
    mid = machine_id()
    path = json_path or (OUT_DEFAULT % mid)
    if not os.path.exists(path):
        print("no face at %s" % path)
        return 1
    with open(path, encoding="utf-8") as fh:
        face = json.load(fh)
    smoke = latest_smoke()
    smoke_mtime = os.path.getmtime(smoke) if smoke else None
    prog = PROGRESS_FMT % mid
    round_no, leg_events = (None, [])
    if os.path.exists(prog):
        with open(prog, encoding="utf-8", errors="replace") as fh:
            round_no, leg_events = parse_progress(fh.read())
    done_i = None
    if leg_events:
        done_i = int(leg_events[-1].get("i") or 0)
    problems, stales = _staleness(face, smoke, smoke_mtime, round_no, done_i)
    if problems:
        print("CHECK FAILED:")
        for p in problems:
            print("  - " + p)
        return 1
    if stales:
        print("STALE: " + "; ".join(stales))
        return 0
    print("CHECK OK: %s (%d rows, verdict=%s)"
          % (path, len(face.get("rows") or []), face.get("verdict")))
    return 0


def selftest():
    failures = []
    total = [0]

    def leg(name, cond, detail=""):
        total[0] += 1
        if cond:
            print("PASS %s" % name)
        else:
            print("FAIL %s %s" % (name, detail))
            failures.append(name)

    txt = ("[PASS] product: a | exit=0 | ok\n"
           "[FAIL] product: capital_union_decision (published union re-derives) "
           "| exit=3 | STALE face drifted: union, carry_book -- rerun to republish\n"
           "[FAIL] product: data lane freshness board agrees with the lanes and the calendar "
           "| exit=1 | heat=2026-12-07==2026-12-08 verdict=attention\n"
           "[SKIP] nothing\n")
    reds = parse_reds(txt)
    leg("L1 only FAIL rows are reds", len(reds) == 2, str(len(reds)))
    leg("L1b exit and detail are split",
        reds[0]["exit"] == "3" and reds[0]["detail"].startswith("STALE"),
        json.dumps(reds[0], ensure_ascii=False))

    order = ["update_zt_pool", "data_lane_freshness", "capital_union_decision",
             "data_lane_freshness_close", "daily_report", "etf_book_ceo_page"]
    now = time.mktime(time.strptime("2026-12-09T09:30:00", "%Y-%m-%dT%H:%M:%S"))
    smoke_ts = time.mktime(time.strptime("2026-12-09T09:15:39", "%Y-%m-%dT%H:%M:%S"))

    def ev(name, i, ts, rc=0, sec=10.0):
        return {"event": "leg_done", "leg": name, "i": i, "n": 6,
                "ts": ts, "rc": rc, "elapsed_sec": sec}

    waiting = [ev("update_zt_pool", 1, "2026-12-09T09:25:00"),
               ev("data_lane_freshness", 2, "2026-12-09T09:29:00")]
    cs, rows = attribute([{"subject": "product: capital_union_decision (x)",
                           "exit": "3", "detail": ""}],
                         order, waiting, smoke_ts, now)
    leg("L2 pending writer -> WAITING_ON_CHAIN", rows[0]["verdict"] == "WAITING_ON_CHAIN",
        rows[0]["verdict"])
    leg("L2b eta is remaining legs x mean",
        rows[0]["eta_min"] == round((3 - 2) * 10.0 / 60.0, 1), str(rows[0]["eta_min"]))
    leg("L2c chain came back running", cs["running"] is True)

    early = [ev("capital_union_decision", 3, "2026-12-09T09:00:00")] + waiting
    _, rows = attribute([{"subject": "product: capital_union_decision (x)",
                          "exit": "3", "detail": ""}],
                        order, early, smoke_ts, now)
    leg("L3 writer done before smoke -> SURVIVED_WRITER",
        rows[0]["verdict"] == "SURVIVED_WRITER", rows[0]["verdict"])

    late = [ev("capital_union_decision", 3, "2026-12-09T09:20:00")] + waiting
    _, rows = attribute([{"subject": "product: capital_union_decision (x)",
                          "exit": "3", "detail": ""}],
                        order, late, smoke_ts, now)
    leg("L4 writer done after smoke -> WRITER_RAN_AFTER_SMOKE",
        rows[0]["verdict"] == "WRITER_RAN_AFTER_SMOKE", rows[0]["verdict"])

    quiet_now = now + 3600
    _, rows = attribute([{"subject": "product: capital_union_decision (x)",
                          "exit": "3", "detail": ""}],
                        order, waiting, smoke_ts, quiet_now)
    leg("L5 quiet chain -> CHAIN_NOT_MOVING",
        rows[0]["verdict"] == "CHAIN_NOT_MOVING", rows[0]["verdict"])

    _, rows = attribute([{"subject": "product: something unknown", "exit": "1",
                          "detail": ""}], order, waiting, smoke_ts, now)
    leg("L6 unknown red -> UNMAPPED", rows[0]["verdict"] == "UNMAPPED",
        rows[0]["verdict"])
    leg("L6b unmapped makes the summary ask for a look",
        summarize(rows)[0] == "SOME_NEED_A_LOOK")

    _, rows = attribute([{"subject": "product: data lane freshness board agrees",
                          "exit": "1", "detail": ""}], order, waiting, smoke_ts, now)
    leg("L7 rule table maps the freshness red to the close leg first",
        rows[0]["writers"][0]["leg"] == "data_lane_freshness_close",
        json.dumps(rows[0]["writers"], ensure_ascii=False))

    _, rows = attribute([{"subject": "product: unknown but names daily_report",
                          "exit": "1", "detail": ""}], order, waiting, smoke_ts, now)
    leg("L8 name fallback finds the chain leg",
        rows[0]["writers"] and rows[0]["writers"][0]["leg"] == "daily_report",
        json.dumps(rows[0]["writers"], ensure_ascii=False))

    leg("L9 no reds -> CLEAR", summarize([])[0] == "CLEAR")

    summed = summarize([{"verdict": "WAITING_ON_CHAIN"},
                        {"verdict": "WAITING_ON_CHAIN"}])
    leg("L10 all waiting -> ALL_WAITING_ON_CHAIN rc0", summed == ("ALL_WAITING_ON_CHAIN", 0),
        str(summed))
    mixed = summarize([{"verdict": "WAITING_ON_CHAIN"},
                       {"verdict": "WRITER_RAN_AFTER_SMOKE"}])
    leg("L10b mixed waiting/moved is its own label, rc0",
        mixed == ("SOME_WAITING_SOME_MOVED", 0), str(mixed))

    # L11: a face whose rows contradict their own writers must be CHECK FAILED,
    # while a face older than its inputs must only say STALE (r2475 contract:
    # staleness is the chain's to heal, self-contradiction is ours).
    face = {"machine": machine_id(), "smoke": {"path": "results/_smoke_x.out.txt",
                                               "mtime": "2026-12-09T09:15:39"},
            "chain": {"round": "2647", "done": 211},
            "rows": [{"red": "x", "verdict": "WAITING_ON_CHAIN",
                      "writers": [{"leg": "l", "status": "done"}]}]}
    probs, stales = _staleness(face, os.path.join(ROOT, "results", "_smoke_x.out.txt"),
                               smoke_ts, "2647", 211)
    leg("L11 contradiction -> problem", bool(probs), str(probs))
    face["rows"][0]["verdict"] = "WRITER_RAN_AFTER_SMOKE"
    probs, stales = _staleness(face, os.path.join(ROOT, "results", "_smoke_x.out.txt"),
                               smoke_ts, "2647", 211)
    leg("L11b same face, inputs unmoved -> clean", not probs and not stales,
        str(probs) + str(stales))
    probs, stales = _staleness(face, os.path.join(ROOT, "results", "_smoke_x.out.txt"),
                               smoke_ts, "2647", 260)
    leg("L11c progress moved -> STALE, not CHECK FAILED",
        not probs and bool(stales), str(probs) + str(stales))

    # L12: the real chain table still parses, and the parser keeps its order.
    import s6_red_attrib as sibling
    real = list(sibling.parse_legs().keys())
    leg("L12 real LEGS table parses in order",
        len(real) > 400 and real[0] != "" and
        ("capital_union_decision" in real) and
        real.index("data_lane_freshness") < real.index("data_lane_freshness_close"),
        "n=%d" % len(real))

    print()
    if failures:
        print("SELFTEST FAILED %d/%d" % (len(failures), total[0]))
        return 1
    print("SELFTEST PASS %d/%d" % (total[0], total[0]))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    json_path = None
    for i, a in enumerate(argv):
        if a == "--json" and i + 1 < len(argv):
            json_path = argv[i + 1]
    if cmd == "run":
        rc, _ = build(json_path)
        return rc
    if cmd == "check":
        return check(json_path)
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv))
