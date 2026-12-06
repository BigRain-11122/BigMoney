"""Daily forward-collection gate for the PARALLEL money-flow panel (r2509, bm-c).

Why this file exists
--------------------
`scripts/update_moneyflow_dc.py` (r2507) can fetch one cross-section and can
judge whether the panel is behind (`check`, r1850 wording), but nothing decides
*whether today should be fetched at all*, and nothing remembers that the last
attempts failed.  Without that, the parallel panel only grows when a human or a
chain leg happens to call `snapshot` -- and if the source goes down, every call
walks into the same dead endpoint and reports the same failure.

What it decides (pure function, so it can be tested offline)
------------------------------------------------------------
    cutoff >= expected            -> NO_OP_ALREADY_COLLECTED   (idempotent)
    consecutive_failures >= 3     -> NO_OP_FUSE_OPEN           (stop walking a dead source)
    last failure < 30 min ago     -> NO_OP_THROTTLED           (30-min retry floor)
    otherwise                     -> FETCH

`expected` is `update_moneyflow.expected_latest_bar_date(now)`: the 15:30
completeness convention plus the local trading calendar, i.e. the same ruler the
primary lane and every other gate in this repo uses.  On a weekend or before the
bar exists it returns the previous complete bar, so a gate that keeps no-op-ing
until 15:30 is behaving correctly, not stuck.

Why the panel is still parallel (not spliced into data/moneyflow/per)
--------------------------------------------------------------------
Unchanged from r2507/r2508: this face is a one-day cross-section report, the
2026-11-21..2026-12-04 hole is not backfillable from here, and
`_panel_cutoff_from_bytes()` reads the MAX tail date across files -- appending
2026-12-04 into the primary directory would drag its cutoff past nine missing
sessions and turn `lane_source_truth` green over a hole.  Keeping the gate on the
parallel directory is what makes it safe to run unattended.

Usage:
    python scripts/moneyflow_dc_daily.py gate [--dry-run]
    python scripts/moneyflow_dc_daily.py status
    python scripts/moneyflow_dc_daily.py selftest
"""
import datetime as dt
import json
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "results", "moneyflow_dc_gate.json")

THROTTLE_SEC = 30 * 60
FUSE_N = 3

FETCH = "FETCH"
NO_OP_ALREADY = "NO_OP_ALREADY_COLLECTED"
NO_OP_FUSE = "NO_OP_FUSE_OPEN"
NO_OP_THROTTLED = "NO_OP_THROTTLED"


def load_state(path=None):
    path = path or GATE
    if not os.path.exists(path):
        return {"attempt_ts": None, "consecutive_failures": 0,
                "last_success_day": None, "clean_success_streak": 0}
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {"attempt_ts": None, "consecutive_failures": 0,
                "last_success_day": None, "clean_success_streak": 0}
    for k, v in (("attempt_ts", None), ("consecutive_failures", 0),
                 ("last_success_day", None), ("clean_success_streak", 0)):
        d.setdefault(k, v)
    return d


def decide(now, cutoff, expected, state,
           throttle_sec=THROTTLE_SEC, fuse_n=FUSE_N):
    """(verdict, detail). Deterministic: no clock read, no disk read."""
    if cutoff is not None and expected is not None and cutoff >= expected:
        return NO_OP_ALREADY, ("panel cutoff %s already covers complete bar %s"
                               % (cutoff, expected))
    fails = int(state.get("consecutive_failures") or 0)
    if fails >= fuse_n:
        return NO_OP_FUSE, ("%d consecutive failures (>=%d); source treated as "
                            "down until a manual or scheduled retry clears it"
                            % (fails, fuse_n))
    ts = state.get("attempt_ts")
    if ts:
        try:
            last = dt.datetime.fromisoformat(str(ts))
        except ValueError:
            last = None
        if last is not None:
            if last.tzinfo is not None:
                last = last.replace(tzinfo=None)
            now_cmp = now if now.tzinfo is None else now.replace(tzinfo=None)
            age = (now_cmp - last).total_seconds()
            if -60 <= age < throttle_sec:
                return NO_OP_THROTTLED, ("last attempt %.0fs ago (<%ds floor)"
                                         % (age, throttle_sec))
    return FETCH, ("panel cutoff %s behind complete bar %s; fetching"
                   % (cutoff, expected))


def _save_state(state, path=None, verdict=None, extra=None):
    path = path or GATE
    out = dict(state)
    out["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out["machine"] = "bm-c"
    out["gate_file"] = os.path.relpath(path, ROOT).replace("\\", "/")
    if verdict:
        out["verdict"] = verdict
    if extra:
        out.update(extra)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    return out


def gate(dry_run=False, now=None):
    from update_moneyflow import expected_latest_bar_date
    from update_moneyflow_dc import PANEL, panel_cutoff, snapshot

    now = now or dt.datetime.now()
    expected = expected_latest_bar_date(now)
    cutoff, n_files = panel_cutoff()
    state = load_state()
    verdict, detail = decide(now, cutoff, expected, state)

    if dry_run:
        print("DRY-RUN verdict=%s cutoff=%s expected=%s files=%d :: %s"
              % (verdict, cutoff, expected, n_files, detail))
        return 0

    if verdict != FETCH:
        # a no-op still records that we looked, so `status` can tell "not due"
        # from "nobody has run this in a week"
        _save_state(state, verdict=verdict, extra={
            "panel_cutoff": cutoff, "expected_bar": expected,
            "files": n_files, "detail": detail, "fetched": False})
        print("%s :: %s" % (verdict, detail))
        return 0

    state["attempt_ts"] = now.isoformat(timespec="seconds")
    try:
        rc = snapshot()
    except Exception as exc:  # noqa: BLE001 - every failure kind is reported
        state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
        state["clean_success_streak"] = 0
        cutoff2, files2 = panel_cutoff()
        _save_state(state, verdict="FETCH_FAILED", extra={
            "panel_cutoff": cutoff2, "expected_bar": expected, "files": files2,
            "fetched": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:300])})
        print("FETCH_FAILED (%d in a row) :: %s: %s"
              % (state["consecutive_failures"], type(exc).__name__, str(exc)[:200]))
        return 2

    cutoff2, files2 = panel_cutoff()
    covered = cutoff2 is not None and cutoff2 >= expected
    state["consecutive_failures"] = 0
    state["clean_success_streak"] = int(state.get("clean_success_streak") or 0) + 1
    if covered:
        state["last_success_day"] = cutoff2
    _save_state(state, verdict="FETCHED", extra={
        "panel_cutoff": cutoff2, "expected_bar": expected, "files": files2,
        "fetched": True, "snapshot_rc": rc,
        "covers_expected_bar": covered})
    print("FETCHED rc=%d cutoff=%s expected=%s files=%d covered=%s"
          % (rc, cutoff2, expected, files2, covered))
    return 0


def status():
    from update_moneyflow import expected_latest_bar_date
    from update_moneyflow_dc import panel_cutoff

    now = dt.datetime.now()
    expected = expected_latest_bar_date(now)
    cutoff, n_files = panel_cutoff()
    state = load_state()
    verdict, detail = decide(now, cutoff, expected, state)
    print(json.dumps({
        "now": now.isoformat(timespec="seconds"),
        "expected_bar": expected,
        "panel_cutoff": cutoff,
        "files": n_files,
        "next_decision": verdict,
        "detail": detail,
        "consecutive_failures": state.get("consecutive_failures"),
        "fuse_open": int(state.get("consecutive_failures") or 0) >= FUSE_N,
        "last_success_day": state.get("last_success_day"),
        "attempt_ts": state.get("attempt_ts"),
    }, ensure_ascii=False, indent=1))
    return 0


def selftest():
    ok = 0
    base = dt.datetime(2026, 12, 6, 16, 0)
    clean = {"attempt_ts": None, "consecutive_failures": 0,
             "last_success_day": None, "clean_success_streak": 0}

    # 1. already collected -> no-op (the idempotent arm)
    v, d = decide(base, "2026-12-04", "2026-12-04", dict(clean))
    assert v == NO_OP_ALREADY and "already covers" in d, (v, d)
    ok += 1

    # 2. behind on a clean state -> fetch
    v, d = decide(base, "2026-12-03", "2026-12-04", dict(clean))
    assert v == FETCH and "fetching" in d, (v, d)
    ok += 1

    # 3. fuse open after three failures
    st = dict(clean, consecutive_failures=3)
    v, d = decide(base, "2026-12-03", "2026-12-04", st)
    assert v == NO_OP_FUSE and "consecutive failures" in d, (v, d)
    ok += 1

    # 4. inside the 30-min floor
    st = dict(clean, attempt_ts=(base - dt.timedelta(minutes=10)).isoformat())
    v, d = decide(base, "2026-12-03", "2026-12-04", st)
    assert v == NO_OP_THROTTLED and "floor" in d, (v, d)
    ok += 1

    # 5. past the floor -> retry
    st = dict(clean, attempt_ts=(base - dt.timedelta(minutes=31)).isoformat())
    v, d = decide(base, "2026-12-03", "2026-12-04", st)
    assert v == FETCH, (v, d)
    ok += 1

    # 6. a tz-aware attempt_ts must not crash the comparison (naive subtraction
    #    raises TypeError -> the gate would die instead of deciding)
    st = dict(clean, attempt_ts=(base - dt.timedelta(minutes=5)).isoformat() + "+08:00")
    v, d = decide(base, "2026-12-03", "2026-12-04", st)
    assert v == NO_OP_THROTTLED, (v, d)
    ok += 1

    # 7. absent panel is not "fresh": None cutoff must still ask for a fetch
    v, d = decide(base, None, "2026-12-04", dict(clean))
    assert v == FETCH, (v, d)
    ok += 1

    # 8. state file round-trip (write -> read) keeps the fuse counter
    tmp = os.path.join(ROOT, "results", "_selftest_moneyflow_dc_gate.json")
    try:
        _save_state(dict(clean, consecutive_failures=2), path=tmp,
                    verdict="SELFTEST", extra={"detail": "rt"})
        back = load_state(tmp)
        assert back["consecutive_failures"] == 2 and back["verdict"] == "SELFTEST", back
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    ok += 1

    print("selftest %d/8 legs pass" % ok)
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "status":
        return status()
    if cmd == "gate":
        return gate(dry_run="--dry-run" in argv)
    print("unknown command", cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
