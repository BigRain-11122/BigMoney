# -*- coding: utf-8 -*-
"""etf_wide_gap_heal_plan.py -- will the wide ETF panel's own writer heal the
4-day gap on its next turn, or is the gate closed in front of it?

WHY (r2907, 2027-01-01): r2906's `etf_wide_lag_order_witness.py` proved the
chain's `cal_audit` red (panel_gap, expected 2026-12-31, coverage 2.8%) is a
READER_BEFORE_WRITER: the two legs that fill data/daily for the ~1,700 non-core
symbols (`update_etf_wide_quote` LEGS 128, `update_etf_wide` LEGS 129) stand
~120 legs AFTER the leg that complains. That explains why the red outlives its
healer -- it says nothing about whether the healer can DO the heal when its turn
comes. The writer's own last receipt says `noop_fresh` at 2026-12-26 with
panel_cutoff 2026-12-25 (its expected bar was 12-25 because the calendar then
ended at 12-25). Today the official calendar runs to 2027-12-31, so the same
gate reads a different expected bar. Two opposite worlds look identical on the
cal_audit red:

  GATE OPENS   cutoff_gate says `needs=True` (or the tail-retry branch fires)
               and the sweep/tail path will actually be attempted next turn.
  GATE CLOSED  the writer would answer `noop_fresh` again -> the laggards are
               stranded and the red is permanent until someone forces a sweep.

This witness answers WHICH world we are in, read-only:

1. Re-runs the writer's OWN gate functions (no re-implementation of a single
   rule): `scripts.update_etf_wide.universe / panel_cutoff / panel_coverage /
   coverage_closes_gate / should_tail_retry / carried_no_trade / load_wide_status`
   and `scripts.update_etf_daily.cutoff_gate / expected_latest_bar_date` -- the
   same calls `_run_impl` makes before it decides, stopping right before any
   write (it never touches data/daily or results/etf_wide_update_status.json).
2. Probes the source for a small deterministic sample of laggards (default 3,
   one request each, --no-net disables): the history face's own tail date and
   how many of the missing sessions it already carries, plus one batched quote
   request to see whether the same-evening quote face has the expected session
   (the r1634 tail path). A gate that opens onto a source that cannot answer is
   still a red tomorrow; this is the fact the gate alone cannot see.

Verdicts (one, on top):
  NO_GAP                        panel already at the expected bar -- nothing owed
  GATE_OPENS_HEAL_READY         writer would sweep/tail and the sampled laggards'
                                history tails already reach the expected bar
  GATE_OPENS_QUOTE_PATH_ONLY    history tails behind, but the quote face
                                carries the expected session (tail-path heal)
  GATE_OPENS_SOURCE_BEHIND      gate opens, source tail AND quote both behind
                                the expected bar -- heal will not happen today
  GATE_OPENS_SOURCE_UNREACHABLE gate opens, source probe failed (network)
  GATE_OPENS_SOURCE_NOT_PROBED  gate opens, --no-net
  GATE_CLOSED_LAGGARDS_STRANDED writer would answer noop_fresh while laggards
                                remain -- the stranded shape (r1634 family)

Exit: 0 = report written | 2 = mechanism failure (never swallowed).

Usage:
  python scripts/etf_wide_gap_heal_plan.py run [--no-net] [--sample 3]
  python scripts/etf_wide_gap_heal_plan.py selftest
"""
import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import scripts.update_etf_wide as W
import scripts.update_etf_daily as U

OUT_PATH = os.path.join(ROOT, "results", "etf_wide_gap_heal_plan.json")


# --------------------------------------------------------------------- pure
def decide_action(needs0, cov_pct, laggard_n, floor=W.COVERAGE_FLOOR):
    """The writer's gate, as three pure lines (mirrors _run_impl exactly).

    coverage_closes_gate: a sweep needs `needs` AND coverage below the floor.
    should_tail_retry: with the sweep closed, any laggard still buys the cheap
    batched-quote tail retry (the floor closes the sweep, never the tail).
    """
    closed_by_floor = bool(needs0) and (cov_pct is not None) \
        and (cov_pct >= floor * 100.0)
    needs = False if closed_by_floor else bool(needs0)
    tail_retry = W.should_tail_retry(needs, False, laggard_n)
    if needs:
        action = "sweep"
    elif tail_retry:
        action = "quote_only"
    else:
        action = "noop_fresh"
    return {"action": action, "needs": needs,
            "closed_by_coverage_floor": closed_by_floor,
            "tail_retry": bool(tail_retry)}


def verdict_of(action, cov_pct, laggards_n, probe):
    """One verdict from the gate action and the source probe (pure)."""
    if action == "noop_fresh":
        if laggards_n == 0 or cov_pct >= 100.0:
            return "NO_GAP"
        return "GATE_CLOSED_LAGGARDS_STRANDED"
    if probe is None:
        return "GATE_OPENS_SOURCE_NOT_PROBED"
    if probe.get("status") != "probed":
        return "GATE_OPENS_SOURCE_UNREACHABLE"
    if probe.get("source_ready_n", 0) > 0:
        return "GATE_OPENS_HEAL_READY"
    if probe.get("quote_ready_n", 0) > 0:
        return "GATE_OPENS_QUOTE_PATH_ONLY"
    return "GATE_OPENS_SOURCE_BEHIND"


# --------------------------------------------------------------------- reads
def _quiet_prev(prev, now):
    """Same quiet-stem carry the writer does (quiet_ts within 24h)."""
    quiet = set()
    qts = prev.get("source_quiet_ts")
    if qts:
        try:
            age_h = (now - dt.datetime.fromisoformat(qts)).total_seconds() / 3600.0
        except ValueError:
            age_h = 99.0
        if age_h <= W.QUIET_RECHECK_H:
            quiet = set(prev.get("source_quiet_stems") or [])
    return quiet


def gate_state(now=None):
    """Reproduce the writer's pre-write gate state from disk (read-only)."""
    now = now or W._now()
    dates = W.official_calendar()
    expected = U.expected_latest_bar_date(now, dates)
    uni, skipped = W.universe()
    prev = W.load_wide_status()
    ended = set(prev.get("source_ended_stems") or [])
    quiet_prev = _quiet_prev(prev, now)
    no_trade_prev = W.carried_no_trade(prev, expected)
    exclude = ended | set(skipped) | quiet_prev | no_trade_prev
    cut = W.panel_cutoff(exclude=exclude)
    needs0, expected2, reason = U.cutoff_gate(cut, now, dates)
    cov = W.panel_coverage(exclude=exclude, target=expected2)
    dec = decide_action(needs0, cov["pct"], cov["laggard_n"])
    return {
        "now": now.isoformat(timespec="seconds"),
        "expected_bar": expected2,
        "calendar_last_day": (dates[-1] if dates else None),
        "universe_n": len(uni),
        "skipped": skipped,
        "excluded_n": len(exclude),
        "excluded": sorted(exclude),
        "panel_cutoff_excl": cut,
        "cutoff_gate_needs": bool(needs0),
        "cutoff_gate_reason": reason,
        "coverage_pct": cov["pct"],
        "coverage_total": cov["total"],
        "coverage_floor_pct": W.COVERAGE_FLOOR * 100.0,
        "laggard_n": cov["laggard_n"],
        "laggard_sample": cov["laggards"][:20],
        "action": dec["action"],
        "decide": dec,
        "writer_receipt": prev,
        "_uni": uni,
    }


def _pick_sample(laggards, n):
    """Deterministic, spread across the laggard list (no RNG)."""
    if not laggards or n <= 0:
        return []
    if len(laggards) <= n:
        return list(laggards)
    idx = sorted({int(i * (len(laggards) - 1) / (n - 1)) for i in range(n)}) \
        if n > 1 else [0]
    return [laggards[i] for i in idx]


def probe_source(stems, expected, uni):
    """Read-only source probe on a few laggards: history tail + quote session."""
    sym_of = {stem: sym for stem, sym in uni}
    out = {"status": "probed", "expected": expected, "symbols": []}
    if not stems:
        out["status"] = "empty_sample"
        return out
    try:
        W._worker_init()
    except Exception as e:  # noqa: BLE001
        out["status"] = "unreachable"
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
        return out
    ready = 0
    for stem in stems:
        sym = sym_of.get(stem) or (stem if W.PREFIXED.match(stem) else None)
        rec = {"stem": stem, "sina": sym}
        if not sym:
            rec["status"] = "no_symbol"
            out["symbols"].append(rec)
            continue
        local_path = os.path.join(W.DATA_DIR, stem + ".csv")
        local_tail = W._tail_date(local_path)
        rec["local_tail"] = local_tail
        try:
            rows = W._fetch(sym)
            src_last = str(rows[-1]["date"]) if rows else None
            rec["source_last"] = src_last
            rec["source_rows"] = len(rows)
            rec["appendable_dates"] = [str(r["date"]) for r in rows
                                       if local_tail is None
                                       or str(r["date"]) > str(local_tail)][:12]
            rec["source_ready"] = bool(src_last and src_last >= expected)
            rec["status"] = "ok"
        except Exception as e:  # noqa: BLE001
            rec["status"] = "fetch_error"
            rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:160])
        out["symbols"].append(rec)
        if rec.get("source_ready"):
            ready += 1
    out["source_ready_n"] = ready
    # quote face: one batched request for the same sample
    quote_ready = 0
    syms = [r["sina"] for r in out["symbols"] if r.get("sina")]
    try:
        qf = W._quote_fields(syms) if syms else {}
    except Exception as e:  # noqa: BLE001
        qf = {}
        out["quote_error"] = "%s: %s" % (type(e).__name__, str(e)[:160])
    for rec in out["symbols"]:
        fields = qf.get(rec.get("sina") or "")
        if fields and len(fields) >= 32:
            qdate = fields[30].strip()
            rec["quote_date"] = qdate
            rec["quote_ready"] = qdate >= expected
            if rec["quote_ready"]:
                quote_ready += 1
    out["quote_ready_n"] = quote_ready
    if out["source_ready_n"] == 0 and not qf:
        # neither face answered anything: the probe itself failed
        out["status"] = "unreachable" if all(
            r["status"] in ("fetch_error", "no_symbol")
            for r in out["symbols"]) else "probed"
    return out


# --------------------------------------------------------------------- main
def run(no_net=False, sample_n=3):
    st = gate_state()
    uni = st.pop("_uni")
    laggards_all = None
    # pick sample stems from the laggard list, excluding carried exclusions
    excl = set(st["excluded"])
    stems = []
    if st["laggard_n"]:
        # rebuild full laggard list only if the 20-sample is not enough
        for fn in sorted(os.listdir(W.DATA_DIR)):
            if not fn.endswith(".csv"):
                continue
            stem = fn[:-4]
            if stem in excl:
                continue
            d = W._tail_date(os.path.join(W.DATA_DIR, fn))
            if d is not None and d < st["expected_bar"]:
                laggards_all = laggards_all or []
                laggards_all.append(stem)
        stems = _pick_sample(laggards_all or [], sample_n)
    probe = None if no_net else probe_source(stems, st["expected_bar"], uni)
    verdict = verdict_of(st["action"], st["coverage_pct"], st["laggard_n"], probe)
    doc = {
        "as_of": dt.datetime.now().isoformat(timespec="seconds"),
        "tool": "scripts/etf_wide_gap_heal_plan.py",
        "gate": st,
        "sample_stems": stems,
        "probe": probe,
        "verdict": verdict,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    tmp = OUT_PATH + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT_PATH)
    return doc


def selftest():
    ok = 0
    total = 0
    fails = []

    def chk(cond, name):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            fails.append(name)

    # L1: cutoff_gate needs=True and coverage far below floor -> sweep
    d = decide_action(True, 2.78, 1677)
    chk(d["action"] == "sweep" and d["needs"] is True, "L1_sweep_when_below_floor")
    # L2: coverage at/above floor closes the SWEEP, the tail retry survives
    d = decide_action(True, 96.0, 30)
    chk(d["action"] == "quote_only" and d["needs"] is False
        and d["closed_by_coverage_floor"] is True, "L2_floor_closes_sweep_not_tail")
    # L3: nothing needed, nothing lagging -> noop
    d = decide_action(False, 100.0, 0)
    chk(d["action"] == "noop_fresh", "L3_noop_when_fresh")
    # L4: sweep not needed but laggards remain -> tail retry, NOT noop (r1634)
    d = decide_action(False, 99.0, 3)
    chk(d["action"] == "quote_only", "L4_tail_retry_survives_floor")
    # L5: floor reached with zero laggards -> noop (no dangling retry)
    d = decide_action(True, 100.0, 0)
    chk(d["action"] == "noop_fresh", "L5_floor_no_laggards_noop")
    # L6: verdict taxonomy
    chk(verdict_of("noop_fresh", 100.0, 0, None) == "NO_GAP", "L6a_no_gap")
    chk(verdict_of("noop_fresh", 99.0, 5, None) == "GATE_CLOSED_LAGGARDS_STRANDED",
        "L6b_gate_closed_stranded")
    chk(verdict_of("sweep", 2.8, 1677, None) == "GATE_OPENS_SOURCE_NOT_PROBED",
        "L6c_not_probed")
    chk(verdict_of("sweep", 2.8, 1677, {"status": "unreachable"})
        == "GATE_OPENS_SOURCE_UNREACHABLE", "L6d_unreachable")
    chk(verdict_of("sweep", 2.8, 1677, {"status": "probed", "source_ready_n": 3})
        == "GATE_OPENS_HEAL_READY", "L6e_heal_ready")
    chk(verdict_of("sweep", 2.8, 1677,
                   {"status": "probed", "source_ready_n": 0, "quote_ready_n": 2})
        == "GATE_OPENS_QUOTE_PATH_ONLY", "L6f_quote_only")
    chk(verdict_of("sweep", 2.8, 1677,
                   {"status": "probed", "source_ready_n": 0, "quote_ready_n": 0})
        == "GATE_OPENS_SOURCE_BEHIND", "L6g_behind")
    # L7: sample picking is deterministic and spread
    s = _pick_sample(list("abcdefghij"), 3)
    chk(s == ["a", "e", "j"], "L7_sample_spread=first_mid_last")
    chk(_pick_sample(["x"], 3) == ["x"], "L7b_short_sample")
    chk(_pick_sample([], 3) == [], "L7c_empty_sample")
    # L8: decide_action mirrors the writer's own pure predicates
    for needs0 in (True, False):
        for pct in (0.0, 2.78, 94.9, 95.0, 100.0):
            for lag in (0, 1, 1677):
                dd = decide_action(needs0, pct, lag)
                closed = W.coverage_closes_gate(needs0, pct)
                n2 = False if closed else needs0
                tr = W.should_tail_retry(n2, False, lag)
                exp = "sweep" if n2 else ("quote_only" if tr else "noop_fresh")
                if dd["action"] != exp:
                    chk(False, "L8_mirror:%s/%s/%s" % (needs0, pct, lag))
                    break
            else:
                continue
            break
    chk(True, "L8_mirror_grid")
    return {"ok": ok, "fails": fails, "n": total}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "selftest"])
    ap.add_argument("--no-net", action="store_true")
    ap.add_argument("--sample", type=int, default=3)
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        r = selftest()
        print("selftest ok=%d fails=%s" % (r["ok"], r["fails"]))
        return 0 if not r["fails"] else 1
    try:
        doc = run(no_net=a.no_net, sample_n=a.sample)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("MECHANISM_FAILURE %s: %s\n"
                         % (type(e).__name__, str(e)[:300]))
        return 2
    g = doc["gate"]
    print("VERDICT %s | action=%s expected=%s coverage=%.2f%% laggards=%d "
          "cut=%s" % (doc["verdict"], g["action"], g["expected_bar"],
                      g["coverage_pct"], g["laggard_n"], g["panel_cutoff_excl"]))
    print("OUT %s" % OUT_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
