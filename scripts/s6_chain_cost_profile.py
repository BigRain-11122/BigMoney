"""S6 chain cost profile -- where the 505-leg chain spends its minutes.

Why this face exists
--------------------
`results/_s6chain_progress.<machine>.jsonl` records `elapsed_sec` for every leg the
S6 chain finishes, but nothing ever reads those numbers.  So the chain is described
in rounds as "still in flight at 115/505", "still in flight at 257/505" -- i.e. we
know it does not finish inside a round, and we never knew *which* legs make that so.
A chain that cannot finish inside its own cadence is a throughput defect, and the
first thing a defect needs is a bill of materials.

What it reads (read-only)
-------------------------
* the progress ledger (one JSON per line: `chain_start` / `leg_done` / `chain_done`)
* `Tools/s6_chain_bmc.py`'s `LEGS` table, to turn a leg name into the script that
  actually runs -- because the actionable unit is the script, not the leg name
  (several legs are the same script in a different mode).

What it writes
--------------
`results/s6_chain_cost_profile.json` and, on `run`, nothing else.  Deterministic:
two runs on the same ledger bytes produce the same numbers (only `generated` moves).

Usage
-----
    python scripts/s6_chain_cost_profile.py run            # rewrite the face
    python scripts/s6_chain_cost_profile.py --check        # rc0 = face is current
    python scripts/s6_chain_cost_profile.py --selftest     # offline fixtures

Exit codes: 0 ok / 1 check failed / 2 mechanism fault (ledger unreadable).
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import statistics
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MACHINE = os.environ.get("BIGMONEY_MACHINE_ID") or "bm-c"
LEDGER = os.path.join(ROOT, "results", f"_s6chain_progress.{MACHINE}.jsonl")
CHAIN = os.path.join(ROOT, "Tools", "s6_chain_bmc.py")
FACE = os.path.join(ROOT, "results", "s6_chain_cost_profile.json")

# A "full chain" round is one whose chain_start declared at least this many legs.
# `--only=<family>` runs are single-leg rounds and would otherwise dominate the
# per-leg medians with their (much cheaper, warm) repeats.
FULL_CHAIN_MIN_LEGS = 100


def read_ledger(path=LEDGER):
    """Return (events, bad_lines). Never raises on a truncated last line."""
    events, bad = [], 0
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                bad += 1
    return events, bad


def read_legs(path=CHAIN):
    """Parse LEGS = [("name", ["python", "scripts/x.py", ...]), ...] -> {leg: [script, mode]}."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        src = fh.read()
    start = src.find("LEGS = [")
    if start < 0:
        raise ValueError("no LEGS table in chain script")
    # Bracket counting is not safe here: leg argv strings contain brackets of their
    # own. The table ends on the first line that is just "]" at column 0.
    lines = src[start:].splitlines()
    block = []
    for line in lines:
        block.append(line)
        if len(block) > 1 and line.strip() == "]":
            break
    table = ast.literal_eval("\n".join(block).split("=", 1)[1].strip())
    legs = {}
    for row in table:
        name, cmd = row[0], list(row[1])
        script = cmd[1] if len(cmd) > 1 else ""
        mode = next((c for c in cmd[2:] if not c.startswith("-")), "")
        legs[name] = {"script": script.replace("\\", "/"), "mode": mode, "argv": cmd}
    return legs


def _rel(p):
    """Repo-relative when we can, absolute otherwise (selftest ledgers live on C:)."""
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return os.path.abspath(p).replace("\\", "/")


def _sec(e):
    v = e.get("elapsed_sec")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def full_min(legs_meta):
    """Leg count that makes a `chain_start` a *full* chain.

    Absolute floor of 100 for the real 500-leg table (a round that declares 100 of
    505 legs is a slice, not the chain), but never more legs than the table has --
    otherwise a fixture table could never qualify.
    """
    return min(FULL_CHAIN_MIN_LEGS, max(1, len(legs_meta)))


def profile(events, legs_meta):
    """Aggregate per-leg and per-script cost from leg_done events."""
    per_leg = {}
    need = full_min(legs_meta)
    full_rounds = {}
    for e in events:
        if e.get("event") == "chain_start":
            rnd = str(e.get("round"))
            full_rounds[rnd] = int(e.get("n_legs") or 0) >= need
            continue
        if e.get("event") != "leg_done":
            continue
        sec = _sec(e)
        if sec is None:
            continue
        leg = str(e.get("leg") or "")
        d = per_leg.setdefault(leg, {"samples": [], "nonzero": 0, "last_round": None})
        d["samples"].append(sec)
        if e.get("rc") not in (0, "0", None):
            d["nonzero"] += 1
        d["last_round"] = str(e.get("round"))

    rows = []
    for leg, d in per_leg.items():
        s = sorted(d["samples"])
        meta = legs_meta.get(leg, {})
        rows.append({
            "leg": leg,
            "script": meta.get("script", "?"),
            "mode": meta.get("mode", ""),
            "runs": len(s),
            "nonzero_runs": d["nonzero"],
            "median_sec": round(statistics.median(s), 1),
            "p90_sec": round(s[min(len(s) - 1, int(round(0.9 * (len(s) - 1))))], 1),
            "max_sec": round(s[-1], 1),
            "total_sec": round(sum(s), 1),
            "last_round": d["last_round"],
        })
    rows.sort(key=lambda r: (-r["total_sec"], r["leg"]))

    by_script = {}
    for r in rows:
        b = by_script.setdefault(r["script"], {"legs": 0, "total_sec": 0.0, "runs": 0,
                                               "max_median_sec": 0.0})
        b["legs"] += 1
        b["total_sec"] += r["total_sec"]
        b["runs"] += r["runs"]
        b["max_median_sec"] = max(b["max_median_sec"], r["median_sec"])
    script_rows = [dict(script=k, **v) for k, v in by_script.items()]
    for r in script_rows:
        r["total_sec"] = round(r["total_sec"], 1)
        r["legs"] = r["legs"]
    script_rows.sort(key=lambda r: (-r["total_sec"], r["script"]))
    return rows, script_rows, full_rounds


def latest_chain(events, legs_meta):
    """The most recent *full* chain_start and how far it got.

    A `--only=<family>` run re-enters the same round number with n_legs=1; taking it
    as "the chain" would report a 273-leg chain as 273/1. Only full rounds count.
    """
    last, last_only = None, None
    for e in events:
        if e.get("event") != "chain_start":
            continue
        if int(e.get("n_legs") or 0) >= full_min(legs_meta):
            last = e
        else:
            last_only = e
    if not last:
        return None
    rnd = str(last.get("round"))
    done = {}
    for e in events:
        if e.get("event") == "leg_done" and str(e.get("round")) == rnd:
            done[str(e.get("leg"))] = _sec(e)
    return {
        "round": rnd,
        "n_legs": int(last.get("n_legs") or 0),
        "only": last.get("only"),
        "started": last.get("ts"),
        "legs_done": len(done),
        "elapsed_sec_done": round(sum(v for v in done.values() if v is not None), 1),
        "last_partial_run": ({"round": str(last_only.get("round")),
                              "only": last_only.get("only"),
                              "started": last_only.get("ts")} if last_only else None),
        "_done": done,
    }


def project_chain(rows, chain, legs_meta):
    """Estimate the full-chain wall time using each leg's own median."""
    if not chain or not chain["n_legs"]:
        return None
    med = {r["leg"]: r["median_sec"] for r in rows}
    missing = [leg for leg in legs_meta if leg not in chain["_done"]]
    resid = sum(med.get(leg, 0.0) for leg in missing)
    return {
        "n_legs": chain["n_legs"],
        "legs_done": chain["legs_done"],
        "legs_remaining": max(0, chain["n_legs"] - chain["legs_done"]),
        "residual_sec_est": round(resid, 1),
        "full_chain_sec_est": round(chain["elapsed_sec_done"] + resid, 1),
        "unpriced_legs": len([leg for leg in missing if leg not in med]),
    }


def verdict(rows, script_rows, proj):
    if not rows:
        return "NO_TIMING_ON_RECORD", "the ledger carries no leg_done elapsed_sec"
    total = sum(r["total_sec"] for r in rows) or 1.0
    top10 = sum(r["total_sec"] for r in rows[:10])
    share = 100.0 * top10 / total
    if proj is None:
        return "NO_CHAIN_ON_RECORD", "no chain_start in the ledger"
    minutes = proj["full_chain_sec_est"] / 60.0
    per_round = 10.0
    if minutes <= per_round:
        v = "CHAIN_FITS_INSIDE_ONE_ROUND"
        s = f"a full chain costs ~{minutes:.1f} min, inside one {per_round:.0f}-min round"
    elif minutes <= 3 * per_round:
        v = "CHAIN_NEEDS_MULTIPLE_ROUNDS"
        s = (f"a full chain costs ~{minutes:.1f} min -- {minutes / per_round:.1f}x a round, "
             f"so the top-10 legs ({share:.0f}% of all chain time) decide whether it lands today")
    else:
        v = "CHAIN_TAIL_IS_THE_BOTTLENECK"
        s = (f"a full chain costs ~{minutes:.0f} min ({minutes / 60.0:.1f}h, "
             f"{minutes / per_round:.0f}x a round); the top-10 legs own {share:.0f}% of all "
             f"chain time, so the chain is bounded by a handful of scripts, not by 505 formulas")
    return v, s


def build(ledger=LEDGER, chain_path=CHAIN):
    events, bad = read_ledger(ledger)
    legs_meta = read_legs(chain_path)
    rows, script_rows, full_rounds = profile(events, legs_meta)
    chain = latest_chain(events, legs_meta)
    proj = project_chain(rows, chain, legs_meta)
    v, sentence = verdict(rows, script_rows, proj)
    full_legs = [ln for ln, full in full_rounds.items() if full]
    total_leg_sec = round(sum(r["total_sec"] for r in rows), 1)
    # science_gates C2 wants a top-level evidence_cutoff on every new results face.
    # Here the "data" is the chain's own timing ledger, so the cutoff is the day the
    # newest timed leg was recorded -- not today's wall clock.
    last_ts = ""
    for e in events:
        if e.get("event") == "leg_done" and e.get("ts"):
            last_ts = str(e["ts"])
    face = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": last_ts[:10],
        "machine": MACHINE,
        "ledger": _rel(ledger),
        "ledger_lines_bad": bad,
        "legs_in_table": len(legs_meta),
        "legs_with_timing": len(rows),
        "legs_in_table_never_timed": sorted(set(legs_meta) - {r["leg"] for r in rows}),
        "legs_in_ledger_not_in_table": sorted({r["leg"] for r in rows} - set(legs_meta)),
        "rounds_on_record": len(full_rounds),
        "full_chain_rounds": len(full_legs),
        "total_leg_seconds_logged": total_leg_sec,
        "top10_share_pct": round(
            100.0 * sum(r["total_sec"] for r in rows[:10]) / total_leg_sec, 1) if rows else 0.0,
        "legs": rows,
        "scripts": script_rows,
        "latest_chain": {k: v for k, v in (chain or {}).items() if not k.startswith("_")},
        "projection": proj,
        "verdict": v,
        "sentence": sentence,
    }
    return face


def write_face(face, path=FACE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    return path


def check(path=FACE, ledger=LEDGER, chain_path=CHAIN):
    if not os.path.exists(path):
        print("CHECK FAILED: face missing (run)")
        return 1
    with open(path, encoding="utf-8") as fh:
        old = json.load(fh)
    if os.path.getmtime(ledger) > os.path.getmtime(path):
        print("CHECK FAILED: STALE -- the ledger moved after this face was written (run)")
        return 1
    new = build(ledger=ledger, chain_path=chain_path)
    for k in ("legs_with_timing", "legs_in_table", "verdict", "total_leg_seconds_logged"):
        if old.get(k) != new.get(k):
            print(f"CHECK FAILED: {k} {old.get(k)!r} != {new.get(k)!r}")
            return 1
    print(f"CHECK ok: legs={old['legs_with_timing']}/{old['legs_in_table']} "
          f"verdict={old['verdict']}")
    return 0


SELFTEST_LEDGER = [
    {"ts": "2026-12-01T10:00:00", "event": "chain_start", "round": "100", "n_legs": 4},
    {"ts": "2026-12-01T10:00:05", "event": "leg_done", "round": "100", "i": 1, "n": 4,
     "leg": "a", "rc": 0, "elapsed_sec": 5.0},
    {"ts": "2026-12-01T10:05:05", "event": "leg_done", "round": "100", "i": 2, "n": 4,
     "leg": "b", "rc": 0, "elapsed_sec": 300.0},
    {"ts": "2026-12-01T10:05:06", "event": "leg_done", "round": "100", "i": 3, "n": 4,
     "leg": "c", "rc": 1, "elapsed_sec": 1.0},
    {"ts": "2026-12-01T10:05:07", "event": "leg_done", "round": "100", "i": 4, "n": 4,
     "leg": "d", "rc": 0, "elapsed_sec": 1.0},
    {"ts": "2026-12-01T10:05:07", "event": "chain_done", "round": "100", "n_legs": 4},
]
SELFTEST_CHAIN = (
    "LEGS = [\n"
    "    (\"a\", [\"python\", \"scripts/x.py\", \"run\"]),\n"
    "    (\"b\", [\"python\", \"scripts/y.py\"]),\n"
    "    (\"c\", [\"python\", \"scripts/x.py\", \"check\"]),\n"
    "    (\"d\", [\"python\", \"scripts/z.py\"]),\n"
    "]\n"
)


def selftest():
    passed, failed = 0, []

    def leg(name, cond):
        nonlocal passed
        if cond:
            passed += 1
        else:
            failed.append(name)

    with tempfile.TemporaryDirectory() as td:
        led = os.path.join(td, "p.jsonl")
        with open(led, "w", encoding="utf-8", newline="\n") as fh:
            for e in SELFTEST_LEDGER:
                fh.write(json.dumps(e) + "\n")
            fh.write('{"event": "leg_done", "round": "100", "leg": "trunc')  # torn tail
        ch = os.path.join(td, "chain.py")
        with open(ch, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(SELFTEST_CHAIN)

        face = build(ledger=led, chain_path=ch)
        leg("bad line tolerated", face["ledger_lines_bad"] == 1)
        leg("legs with timing = 4", face["legs_with_timing"] == 4)
        leg("legs never timed empty", face["legs_in_table_never_timed"] == [])
        leg("table has 4 legs", face["legs_in_table"] == 4)
        by = {r["leg"]: r for r in face["legs"]}
        leg("costliest leg is b", face["legs"][0]["leg"] == "b")
        leg("b median 300", by["b"]["median_sec"] == 300.0)
        leg("nonzero counted", by["c"]["nonzero_runs"] == 1)
        leg("script mapping x.py has 2 legs",
            [s for s in face["scripts"] if s["script"] == "scripts/x.py"][0]["legs"] == 2)
        leg("latest chain 4/4", face["latest_chain"]["legs_done"] == 4)
        leg("residual 0 when all done", face["projection"]["residual_sec_est"] == 0.0)
        leg("full chain est = 307s", face["projection"]["full_chain_sec_est"] == 307.0)
        # 307s = 5.1 min: inside one round, so the band must say so -- not "multi-round"
        leg("verdict band = fits", face["verdict"] == "CHAIN_FITS_INSIDE_ONE_ROUND")

        # partial chain with full history: chain 200 stops after 2 legs, and the
        # residual for c+d must come from the medians the *history* established (1+1)
        led2 = os.path.join(td, "p2.jsonl")
        with open(led2, "w", encoding="utf-8", newline="\n") as fh:
            for e in SELFTEST_LEDGER:
                fh.write(json.dumps(e) + "\n")
            fh.write(json.dumps({"event": "chain_start", "round": "200", "n_legs": 4}) + "\n")
            for i, leg_name in ((1, "a"), (2, "b")):
                fh.write(json.dumps({"event": "leg_done", "round": "200", "i": i, "n": 4,
                                     "leg": leg_name, "rc": 0,
                                     "elapsed_sec": 5.0 if leg_name == "a" else 300.0}) + "\n")
        f2 = build(ledger=led2, chain_path=ch)
        leg("partial: 2 done", f2["latest_chain"]["legs_done"] == 2)
        leg("partial: 2 remaining", f2["projection"]["legs_remaining"] == 2)
        leg("partial: residual = 1+1", abs(f2["projection"]["residual_sec_est"] - 2.0) < 1e-9)
        leg("partial: nothing unpriced", f2["projection"]["unpriced_legs"] == 0)

        # no history at all for a leg -> it is reported as unpriced, not silently 0
        led2b = os.path.join(td, "p2b.jsonl")
        with open(led2b, "w", encoding="utf-8", newline="\n") as fh:
            for e in SELFTEST_LEDGER[:3]:
                fh.write(json.dumps(e) + "\n")
        f2b = build(ledger=led2b, chain_path=ch)
        leg("unpriced legs named", f2b["projection"]["unpriced_legs"] == 2)

        # an `--only` round must not be mistaken for a full chain
        led3 = os.path.join(td, "p3.jsonl")
        with open(led3, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"event": "chain_start", "round": "200", "n_legs": 1,
                                 "only": "a"}) + "\n")
            fh.write(json.dumps({"event": "leg_done", "round": "200", "n": 1, "leg": "a",
                                 "rc": 0, "elapsed_sec": 2.0}) + "\n")
        f3 = build(ledger=led3, chain_path=ch)
        leg("only-round not counted as full", f3["full_chain_rounds"] == 0)

        # empty ledger -> explicit no-timing verdict, not a crash
        led4 = os.path.join(td, "p4.jsonl")
        open(led4, "w").close()
        f4 = build(ledger=led4, chain_path=ch)
        leg("empty ledger verdict", f4["verdict"] == "NO_TIMING_ON_RECORD")

        # check(): a face older than the ledger must say STALE, not PASS
        fp = os.path.join(td, "face.json")
        write_face(face, fp)
        os.utime(fp, (1, 1))
        rc = check(path=fp, ledger=led, chain_path=ch)
        leg("stale face -> rc1", rc == 1)

        # check(): mismatched numbers under the same ruler -> rc1 with the key named
        face2 = dict(face)
        face2["legs_with_timing"] = 99
        fp2 = os.path.join(td, "face2.json")
        write_face(face2, fp2)
        os.utime(fp2, (os.path.getmtime(led) + 10,) * 2)
        rc2 = check(path=fp2, ledger=led, chain_path=ch)
        leg("drifted face -> rc1", rc2 == 1)

        # check(): untouched face -> rc0
        fp3 = os.path.join(td, "face3.json")
        write_face(face, fp3)
        os.utime(fp3, (os.path.getmtime(led) + 10,) * 2)
        leg("current face -> rc0", check(path=fp3, ledger=led, chain_path=ch) == 0)

    total = passed + len(failed)
    print(f"SELFTEST {passed}/{total} PASS")
    for f in failed:
        print(f"  FAIL: {f}")
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.check or args.cmd == "check":
        return check()
    if not os.path.exists(LEDGER):
        print(f"FATAL: no ledger at {LEDGER}")
        return 2
    try:
        face = build()
    except Exception as exc:  # mechanism fault, reported not swallowed
        print(f"FATAL: {exc}")
        return 2
    write_face(face)
    print(f"COST-PROFILE legs={face['legs_with_timing']}/{face['legs_in_table']} "
          f"rounds={face['rounds_on_record']} "
          f"chain={face['latest_chain']['legs_done']}/{face['latest_chain']['n_legs']} "
          f"verdict={face['verdict']}")
    print("  " + face["sentence"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
