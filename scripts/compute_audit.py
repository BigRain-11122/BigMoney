"""Compute auditor (CEO order O-20260923-1810, charter research/COMPUTE_AUDIT.md).

Samples CPU / python-process load / GPU / batch-output freshness / fleet open
tasks / runnable-pool ready count each loop round (S6 tail). Flags:
blind_burn, idle_with_work, cap_violation, gpu_unauthorized, zombie_process,
single_core_hog, pool_starvation (seventh flag, COMPUTE_AUDIT v2.2 /
O-20260925-1137: ready-batches==0 AND py<70% sustained ~30min -- closes the
"empty pool = structurally green while CPUs idle" loophole).
v2.3 (O-20260926-2320, CEO 24h-saturation order): the starvation flag fires
on ANY calendar day -- the weekend/legal-idle whitelist exemption is
ABOLISHED; the only legal convergence is feeding the pool with real
historical batches. Quiet exit 0
unless flags fire; history appended to results/compute_audit.json for
two-source (sample+history) judgment.
v2.4 (O-20260928-1614 sec.5 + O-20260928-1625 P0 correction, standing
SATURATION MECHANISM law): supply-family legs --
  * supply_gap (eighth flag, the O-1625 miss-face): py<70% WITH claimable
    pool work (ready>0) sustained >=15min = flagged state; the 15:40 live
    case (py 11.6%, ready=1, verdict CLEAN) is the named leak this closes.
  * starvation sustained window tightened 30min -> 15min (O-1614 sec.5).
  * supply_floor (sec.1): pool ready below floor 3 while NOT burning.
  * ignition_sla (sec.2): a ready entry unclaimed (no shard owner) past
    60s = SLA breach (enforcement = any-machine force-claim). Line
    tightened 10min -> 1min in T-107 slice-3 (r179 bm-c): the D2
    resident dispatcher landed r175 (30s detect + 15s spacing + ~15s
    tick) and the r179 ladder-adoption slice closed the supply loop;
    the autofill C8 10-min tick remains as the backstop lane only.
  * supply_family_streak_min: escalation metadata (flag family unconverged
    15min -> auto-escalate to GM dispatch face).
O-20260928-1630/O-1640 architecture layer (T-108 D1-D7) complements this
mechanism layer; the two-pool sovereignty face (quant HIGH vs scavenger)
reports through the T-107 utilization face (daily_report).

Subcommands:
    (no args)  live sample
    selftest   hermetic offline scenarios for the starvation flag (exit 0/1)
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "compute_audit.json")
sys.path.insert(0, ROOT)
from config.lane_io import (mirror_shared_if_changed,  # noqa: E402
                           write_lane)  # D-03(1) batch-1
SAMPLE_WINDOW_S = 3
CAP_POLICY = 0.80            # O-20260923-1738
CAP_TOLERANCE = 1.06         # 85% trip line
BLIND_BURN_PY_CPU = 60.0     # % of machine capacity
BLIND_BURN_STALE_MIN = 15.0
IDLE_CPU = 20.0
GPU_UTIL_TRIP = 10.0
ZOMBIE_AGE_MIN = 45.0
STARVATION_PY_CPU = 70.0     # O-20260925-1137 py line
STARVATION_SUSTAIN_MIN = 15.0   # v2.4: 30->15min tightened per O-1614 sec.5
STARVATION_MIN_SAMPLES = 3
SUPPLY_FLOOR_READY = 3        # O-20260928-1614 sec.1 supply floor
IGNITION_SLA_MIN = 1.0        # O-20260928-1614 sec.2 acceptance line:
                              # <=60s ignition once D2 went live (T-108
                              # r175) and the r179 ladder-adoption slice
                              # closed the supply loop; the autofill C8
                              # 10-min tick stays as the backstop lane
SUPPLY_GAP_SUSTAIN_MIN = 15.0  # O-20260928-1614 sec.5 P0 window
SUPPLY_FAMILY_FLAGS = ("supply_gap", "pool_starvation", "supply_floor",
                       "ignition_sla", "supply_unstartable")
OWNER_SILENT_MIN = 120.0      # r1100/r1101 takeover gate: an owner heartbeat
                              # this stale makes its ready work un-ignitable
                              # (reported, not auto-claimed, by the audit)
POOL_CLAIM_STALE_MIN = 20.0   # fleet law = Tools/pool_worker.STALE_MIN (a claim
                              # whose heartbeat is older than this is takeable)
AUDIT_VERSION = "v2.4.3"     # v2.4 standing saturation mechanism;
                              # v2.4.1 r179 bm-c: ignition_sla 10min -> 60s
                              # acceptance line (D2 live r175 + ladder
                              # adoption slice r179; charter synced);
                              # v2.4.2 T-134 s4: parallel-efficiency row
                              # (core-seconds/wall-seconds per batch, law-2
                              # sampler aggregate -- observational, no flag);
                              # v2.4.3 r1181 bm-a: the supply face reads the
                              # CLAIM-BY-FILE truth (a burning unit is not
                              # unclaimed supply)


_POOL_WORKER = None


def _pool_worker():
    """The claim-by-file protocol's OWN reader (Tools/pool_worker.py).

    Single implementation on purpose: "which claim files count" must have one
    answer. A second copy inside the audit would let the reader that claims
    and the reader that reports drift apart (r1375 family)."""
    global _POOL_WORKER
    if _POOL_WORKER is None:
        import importlib.util as _ilu
        spec = _ilu.spec_from_file_location(
            "_bigmoney_pool_worker",
            os.path.join(ROOT, "Tools", "pool_worker.py"))
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _POOL_WORKER = mod
    return _POOL_WORKER


def claim_by_file_face(entries):
    """{entry_id: {"age_min", "live", "shards"}} for claim-by-file claims.

    O-20260928-2210: a worker claims by writing
    results/pool_claims/<entry>/<shard>.<machine>.json. It never touches the
    pool entry's `shards[].owner` (that field belongs to the fleet autofill
    path), so a unit being burned by pool_worker is invisible to every reader
    that only looks at the pool JSON.

    2026-10-31 live case (r1180/r1181 bm-a): the ATLAS-ARMS-ONEWORLD unit was
    claimed and burning from 04:42 while the next audit sample published
    pool_ready_unclaimed=1, ready_ignitable=1 and a supply-floor breach over
    it -- the board said a machine could still start work that was already
    running. A stale claim (> POOL_CLAIM_STALE_MIN) is NOT liveness: it is
    takeable, and it reports live=False.

    Returns {} for an unreadable pool (None != empty; never accuse).
    """
    if entries is None:
        return {}
    try:
        pw = _pool_worker()
    except Exception:
        return {}
    out = {}
    for e in entries:
        if e.get("status") != "ready":
            continue
        eid = e.get("id")
        ages = []
        shards = 0
        for s in (e.get("shards") or []):
            key = s.get("key")
            if not key:
                continue
            shards += 1
            try:
                age = pw._shard_claim_age_min(eid, key)
            except Exception:
                age = None
            if age is not None:
                ages.append(age)
        if not ages:
            continue
        best = min(ages)
        out[eid] = {"age_min": round(best, 1), "shards": shards,
                    "live": best <= POOL_CLAIM_STALE_MIN}
    return out


def cpu_total():
    import csv as _csv
    import io
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "(Get-CimInstance Win32_Processor | Measure-Object "
         "-Property LoadPercentage -Average).Average"],
        capture_output=True, text=True, timeout=30)
    try:
        return float(out.stdout.strip())
    except Exception:
        return None


def core_count():
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "(Get-CimInstance Win32_Processor | Measure-Object "
         "-Property NumberOfLogicalProcessors -Sum).Sum"],
        capture_output=True, text=True, timeout=30)
    try:
        return int(out.stdout.strip())
    except Exception:
        return 8


def python_procs():
    """[(pid, name, cpu_seconds, age_min)] snapshot for python/pythonw/codely."""
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-Process | Where-Object { $_.Name -match 'python|codely' } | "
         "Select-Object Id,Name,CPU,StartTime | "
         "ConvertTo-Json -Compress"],
        capture_output=True, text=True, timeout=30)
    try:
        rows = json.loads(out.stdout)
    except Exception:
        return []
    if isinstance(rows, dict):
        rows = [rows]
    procs = []
    now = time.time()
    for r in rows:
        try:
            cpu_s = float(r.get("CPU") or 0)
            st = r.get("StartTime")
            age = None
            if st:
                try:
                    st = st.replace("Z", "UTC") if isinstance(st, str) else st
                    age = (now - time.mktime(time.strptime(
                        str(st)[:19], "%Y-%m-%dT%H:%M:%S"))) / 60.0
                except Exception:
                    age = None
            procs.append((int(r["Id"]), str(r["Name"]), cpu_s, age))
        except Exception:
            continue
    return procs


def gpu_sample():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15)
        if out.returncode != 0 or not out.stdout.strip():
            return {"present": False}
        util, mem = [x.strip() for x in out.stdout.strip().split(",")[:2]]
        info = {"present": True, "util_pct": float(util),
                "mem_used_mb": float(mem)}
        # compute apps: whitelist ollama (authorized standing J13 service)
        apps = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,process_name",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=15)
        names = []
        for line in apps.stdout.strip().splitlines():
            if "," in line:
                names.append(line.split(",", 1)[1].strip().lower())
        info["compute_apps_count"] = len(names)
        # rogue = OUR batch processes touching GPU (python*) — desktop apps
        # and whitelisted services (ollama) are other tenants, out of scope.
        # TENANT_PY_PATHS: other-tenant standing services that happen to be
        # python.exe -- the user's ComfyUI mini-game asset production line
        # (machine-level standing authorization, same class as the ollama
        # whitelist; inert on machines without it).
        tenant_py = ("comfyui", "python_embeded")
        info["rogue_apps"] = [n for n in names
                              if "python" in n
                              and not any(t in n for t in tenant_py)]
        return info
    except Exception:
        return {"present": False}


def newest_result_age_min():
    newest, now = 0.0, time.time()
    for p in glob.glob(os.path.join(ROOT, "results", "*.json")):
        m = os.path.getmtime(p)
        if m > newest:
            newest = m
    return (now - newest) / 60.0 if newest else None


def fleet_open_tasks(tasks_dir=None):
    """Open (unclaimed) ticket count -- claimed_by set (any machine) =
    claim lock per fleet/README sec.4, NOT an open work candidate (r528
    family residual: 18:51 audit flagged idle_with_work on the single
    open+claimed ticket while the watermark probe correctly said
    board-clear; r330 fix mirrors py_watermark._scan_tickets)."""
    if tasks_dir is None:
        tasks_dir = os.path.join(ROOT, "fleet", "tasks")
    n = 0
    for p in glob.glob(os.path.join(tasks_dir, "*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("status") == "open" and not d.get("claimed_by"):
                n += 1
        except Exception:
            pass
    return n


def _merged_pool(rdir):
    """T-116 s3 wave-1 flip (D-20260928-03(1) structural end-state): the
    audit's pool samples read the lane-merged view (shared + per-machine
    lanes, same merger recipes the S6 settle writes) -- dual-run zero-
    drift evidence 3/3/8 all-green 2026-09-29. Returns (view, None) or
    (None, reason) on read faults (fail-closed r98: corrupt source /
    identity contradiction -> unknown, never a silent bare read)."""
    try:
        sdir = os.path.join(ROOT, "scripts")
        if sdir not in sys.path:
            sys.path.insert(0, sdir)
        import merge_lane_views as _mlv
        shared = os.path.join(rdir, "runnable_pool.json")
        lanes = [os.path.join(rdir, "runnable_pool.%s.json" % m)
                 for m in _mlv.MACHINES]
        if not any(os.path.exists(p) for p in [shared] + lanes):
            return None, "missing everywhere (pre-flip missing-shared parity)"
        view = _mlv.face_view("runnable_pool", results_dir=rdir)
        return (view or {}).get("entries") or [], None
    except (Exception, SystemExit) as ex:
        return None, str(ex)


def pool_ready_count():
    """ready entries across the lane-merged pool view; None = unreadable.

    None (unknown) is deliberately distinct from 0 (known-empty): the
    starvation flag must not fire on a pool we could not read.
    """
    entries, _why = _merged_pool(os.path.join(ROOT, "results"))
    if entries is None:
        return None
    return sum(1 for e in entries if e.get("status") == "ready")


def supply_candidates_face(path=None):
    """Summary of the published supply-candidate face, or None if unpublished.

    An empty pool has two causes that need opposite responses (enqueue vs
    generate a topic). The audit reports the floor; this face answers why.
    Absent artifact -> None (unknown), never AGENDA_DEBT by default.
    """
    path = path or os.path.join(ROOT, "results", "supply_candidates.json")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return {k: d.get(k) for k in ("verdict", "pool_ready", "tickets_unclaimed",
                                  "startable_now", "shortfall", "floor",
                                  # r1421: agenda debt split one layer further
                                  # (mechanism / calendar / no_topics / unknown)
                                  "agenda_cause", "calendar",
                                  # r1308: the level under the calendar -- a
                                  # calendar sentence invites waiting; this one
                                  # says whether waiting can reach the floor.
                                  "capacity", "capacity_sentence")}


SUPPLY_FLOOR_ACTIONS = {
    "calendar": "the gap is a book's own calendar, not a missing topic: the "
                "candidates named here were judged and refused",
    "mechanism": "startable work exists and is not in the pool -- enqueue it",
    "no_topics": "nothing to enqueue and nothing refused by a calendar: "
                 "write a topic",
    "unknown": "nothing to enqueue, and the calendar reading could not be made "
               "-- unknown is not 'no topics' (r98)",
}


def supply_floor_why(sc, breach):
    """Why the floor is red, in the words a reader can act on (r1657).

    The flag itself is three numbers (ready / floor / breach) and had been red
    for 12.3 days; every round that printed it printed the same silence. The
    cause was already published one layer down (supply_candidate_face ->
    agenda_cause -> calendar), so this block only CARRIES it: no re-derivation,
    no new verdict, and `None` when the candidate face was unreadable (unknown).

    `wait_heals` is derived from the calendar rows' own words. A candidate that
    cannot be adjudicated because its phase spread is wider than the margin is
    not waiting for tomorrow's data: the same book, re-read on another day, sits
    inside the same noise. One that cannot be adjudicated because its phases
    disagree is waiting for the phase set to move. Those are two different
    orders for the desk, and before r1657 they printed the same word.
    """
    if not breach:
        return None
    if not isinstance(sc, dict):
        return {"cause": "unknown", "action": SUPPLY_FLOOR_ACTIONS["unknown"],
                "what_would_move_it": None, "candidates": []}
    cause = sc.get("agenda_cause") or "unknown"
    cal = sc.get("calendar") or {}
    rows = [{"candidate": c.get("candidate"), "state": c.get("state"),
             "undecidable_because": c.get("undecidable_because"),
             "failing_checks": c.get("failing_checks"),
             # r1836: carried, not decided here -- a column the receipt never
             # measured is not a pass (the year receipt's own words).
             "unchecked_checks": c.get("unchecked_checks"),
             # r1837: the readings the calendar merge discarded, with their own
             # words. This block used to inherit only the winner, so a book the
             # year receipt ADMITs read here as "every candidate was refused".
             "superseded_words": c.get("superseded_words")}
            for c in (cal.get("candidates") or [])]
    out = {"cause": cause,
           "action": SUPPLY_FLOOR_ACTIONS.get(cause, SUPPLY_FLOOR_ACTIONS["unknown"]),
           "shortfall": sc.get("shortfall"),
           "candidates": rows}
    if cause == "calendar":
        spread = [r for r in rows
                  if r.get("undecidable_because") == "phase_spread_wider_than_margin"]
        disagree = [r for r in rows
                    if r.get("undecidable_because") == "phases_disagree_on_verdict"]
        # Not a boolean: "waiting" is not one thing. A book whose phases
        # disagree is waiting for the phase set to move; one whose noise is wider
        # than its margin is waiting for more years of evidence. Neither is
        # waiting for tomorrow (the same rows would be re-read).
        out["what_would_move_it"] = (
            "the phase set" if disagree
            else "more years of evidence" if spread else "unknown")
        # r1921: "the phase set" was a hypothesis until results/etf_book_phase_depth.json
        # measured it. Deepening the gate's own generator from 5 to 40 weekly starts GROWS
        # the spread 6-9x (12.33->117.65pp, 21.87->134.42pp, 15.73->125.59pp) while the
        # margin stays 10-14pp, so for those books "wait for the phase set to move" sends
        # the reader to a door that does not open. Carried, not re-decided: the trend word
        # is read off the depth receipt (single owner scripts/etf_book_phase_depth.py).
        try:
            _depth_arms = _depth_trends()
        except (OSError, ValueError):
            _depth_arms = {}
        _tested = [(r["candidate"], _depth_arms[r["candidate"]])
                   for r in rows if r["candidate"] in _depth_arms]
        if _tested:
            _ns = [(c, a) for c, a in _tested
                   if a.get("trend") == "SAMPLING_IS_NOT_THE_LIMIT"]
            _narrow = [(c, a) for c, a in _tested
                       if a.get("trend") == "DEPTH_NARROWS_NOT_ENOUGH"]
            if _ns:
                _d5 = _ns[0][1]["depths"]["5"]
                _d40 = _ns[0][1]["depths"]["40"]
                out["depth_measured"] = {
                    "receipt": "results/etf_book_phase_depth.json",
                    "trend": "SAMPLING_IS_NOT_THE_LIMIT",
                    "names": [c for c, _a in _ns],
                    "spread_d5_pp": _d5.get("spread_pp"),
                    "spread_d40_pp": _d40.get("spread_pp"),
                    "margin_d40_pp": _d40.get("margin_pp"),
                }
                out["what_would_move_it"] = (
                    "not the phase set: this face already deepened the same generator to "
                    "40 weekly starts and the spread grew (%s at depth 5 -> %s at depth 40, "
                    "margin %s) -- see results/etf_book_phase_depth.json"
                    % (_fmt_pp(_d5.get("spread_pp")), _fmt_pp(_d40.get("spread_pp")),
                       _fmt_pp(_d40.get("margin_pp"))))
            elif _narrow:
                out["depth_measured"] = {
                    "receipt": "results/etf_book_phase_depth.json",
                    "trend": "DEPTH_NARROWS_NOT_ENOUGH",
                    "names": [c for c, _a in _narrow],
                }
                out["what_would_move_it"] = (
                    "a deeper phase set, but not yet enough: the depth face measured the "
                    "spread narrowing without fitting the margin "
                    "(results/etf_book_phase_depth.json)")
        # r1928: "a sizing lever can buy the gate" was the next untested claim. The ladder
        # priced every line-clearing arm at 10/20/30bp and they all flipped at 20bp, so the
        # sentence must stop sending the reader to a knob that has now been measured too.
        try:
            _ladder = _admit_cost_ladder()
        except (OSError, ValueError):
            _ladder = None
        if _ladder:
            out["cost_ladder_measured"] = _ladder
            # only when the candidates on the calendar are this ladder's own book: a
            # ladder about the nobond levers says nothing about a different book, and the
            # older words above belong to that other book (selftest keeps both paths).
            _fam = _ladder.get("book_family")
            _applies = bool(_fam) and any(_fam in (r.get("candidate") or "") for r in rows)
            if _applies and _ladder.get("verdict") == "PASS_IS_A_COST_ASSUMPTION" and _ladder.get("flips"):
                _clause = ("not a sizing lever either: every arm that clears the top-2 line at "
                           "10bp/side flips at 20bp (%s), on margins of %s pp -- the pass belongs "
                           "to the 10bp cost assumption, not to the knob"
                           % (_ladder["flips"], _ladder["margins"]))
                _had = out.get("what_would_move_it") or ""
                out["what_would_move_it"] = (_had + "; and " + _clause
                                             if _had.startswith(("not the phase set",
                                                                 "a deeper phase set"))
                                             else _clause)
            elif _applies and _ladder.get("verdict") == "ADOPTABLE_AT_20BP":
                _clause = ("a sizing lever, and it was measured: %s still passes at 20bp/side"
                           % ", ".join(_ladder["survivors_20bp"]))
                _had = out.get("what_would_move_it") or ""
                out["what_would_move_it"] = (_had + "; and " + _clause if _had else _clause)
        # r1836: the old sentence counted the two kinds of "cannot be judged"
        # and stopped -- a candidate that WAS adjudicated (and came out
        # CONDITIONAL on one check) simply fell out of the arithmetic, so
        # "4 candidates ... 3 spread + 0 disagree" left one book unexplained and
        # the phrase "none reads ADMIT" standing over rows nobody re-read here.
        # Every candidate is now accounted for in the same sentence.
        judged = [r for r in rows if not r.get("undecidable_because")]
        parts = ["%d candidate(s) in the calendar reading" % len(rows)]
        if spread or disagree:
            bits = []
            if spread:
                bits.append("%d cannot be judged because the phase spread is "
                            "wider than the distance to the line (%s)"
                            % (len(spread),
                               ", ".join(r["candidate"] for r in spread)))
            if disagree:
                bits.append("%d because the phases disagree (%s)"
                            % (len(disagree),
                               ", ".join(r["candidate"] for r in disagree)))
            parts.append("; ".join(bits))
        if judged:
            # r1837: when another receipt's word was dropped by the merge, this
            # "none reads ADMIT" is about the KEPT readings only -- the
            # discarded clause below says so too, and the two must not be read
            # as contradicting each other.
            kept = "none of the kept readings reads ADMIT"\
                if any(r.get("superseded_words") for r in rows) else "none reads ADMIT"
            parts.append(
                "%d %s judged and %s (%s)"
                % (len(judged), "was" if len(judged) == 1 else "were", kept,
                   ", ".join("%s: %s via %s" % (
                       r["candidate"], r.get("state"),
                       ", ".join(r.get("failing_checks") or []) or "no named check")
                       for r in judged)))
        unmeasured = [r for r in rows if r.get("unchecked_checks")]
        if unmeasured:
            # not a verdict, a missing measurement: an unchecked column has
            # always meant "nobody looked", and the year receipt says so itself
            parts.append(
                "columns nobody measured: %s"
                % ", ".join("%s: %s" % (r["candidate"],
                                        ", ".join(r["unchecked_checks"]))
                            for r in unmeasured))
        # r1837: a candidate can carry two words from the same day -- the merge
        # keeps one and drops the other, and the dropped one had only ever been
        # a path here. "None reads ADMIT" is true of the kept words; printing
        # the discarded ones beside it is what makes that sentence a statement
        # about the merge rather than about the books.
        discarded = [r for r in rows if r.get("superseded_words")]
        if discarded:
            parts.append(
                "readings the merge discarded: %s"
                % ", ".join("%s: %s" % (r["candidate"],
                                        "; ".join(r["superseded_words"]))
                            for r in discarded))
            out["superseded_words"] = {r["candidate"]: list(r["superseded_words"])
                                       for r in discarded}
        adm = cal.get("superseded_admissions") or []
        if adm:
            out["superseded_admissions"] = list(adm)
        # r2550: "the phases disagree, so wait for the phase set" was the last door on
        # the calendar list. r2548 re-read the same books on the ruler the admission
        # election chose and every phase refused, so the calendar's phase-disagreement
        # is a reading about the printed Y4, not about the book. CARRIED, never
        # re-decided: the words belong to scripts/etf_book_elected_ruler_phases.py.
        try:
            _stab = _phase_stability()
        except (OSError, ValueError, TypeError):
            _stab = {}
        _stab_books = (_stab.get("books") or {}) if isinstance(_stab, dict) else {}
        _stab_rows = [(r["candidate"], _stab_books[r["candidate"]])
                      for r in rows if r.get("candidate") in _stab_books]
        if _stab_rows:
            out["phase_stability_measured"] = {
                "receipt": _stab.get("receipt"),
                "ruler": _stab.get("ruler"),
                "line": _stab.get("line"),
                "printed_reason_ruler": _stab.get("printed_reason_ruler"),
                "books": [{"candidate": c, "verdict": b.get("verdict"),
                           "printed_reason_verdict": b.get("printed_reason_verdict"),
                           "phases": b.get("phases"), "refuse_n": b.get("refuse_n"),
                           "admit_n": b.get("admit_n")}
                          for c, b in _stab_rows],
            }
        # a refusal only counts as stable here if the receipt's own counts say every
        # phase it read refused and none admitted; the verdict word alone would let a
        # hand-written receipt speak for phases nobody counted.
        _stable = [(c, b) for c, b in _stab_rows
                   if b.get("verdict") == "REFUSAL_IS_PHASE_STABLE"
                   and b.get("phases") and b.get("refuse_n") == b.get("phases")
                   and not b.get("admit_n")]
        if _stable:
            _nph = "/".join(sorted({str(int(b.get("phases"))) for _c, b in _stable}))
            _names = ", ".join(c for c, _b in _stable)
            _had = out.get("what_would_move_it") or ""
            if _had.startswith("not the phase set"):
                # the depth receipt already closed this door; this one only confirms it
                _clause = ("the elected ruler says the same on every phase it read: %s "
                           "refuse %s/%s phase(s) under %s (line %s), 0 admit"
                           % (_names, _stable[0][1].get("refuse_n"), _nph,
                              _stab.get("ruler") or "the elected ruler", _stab.get("line")))
            else:
                _clause = ("not the phase set either: on the ruler the election chose "
                           "(%s, line %s) %s refuse on all %s phase(s) it read, so the "
                           "same book re-read on another start day says the same thing"
                           % (_stab.get("ruler") or "the elected ruler",
                              _stab.get("line"), _names, _nph))
            _flip = [(c, b) for c, b in _stable
                     if (b.get("printed_reason_verdict") or "") not in
                     ("", "REFUSAL_IS_PHASE_STABLE", None)]
            if _flip:
                _clause += (" -- the phase-luck reading belongs to the printed %s, "
                            "not to these books"
                            % (_stab.get("printed_reason_ruler") or "reason field"))
            if _had == "the phase set":
                out["what_would_move_it"] = _clause
            elif _had:
                out["what_would_move_it"] = _had + "; and " + _clause
            else:
                out["what_would_move_it"] = _clause
            parts.append("phase stability on the elected ruler: %s"
                         % ", ".join("%s %s (%s/%s refuse)"
                                     % (c, b.get("verdict"), b.get("refuse_n"),
                                        b.get("phases"))
                                     for c, b in _stab_rows))
        out["sentence"] = "; ".join(parts)
        # r1308: the calendar sentence alone reads as "keep waiting". The
        # capacity sentence is CARRIED verbatim (single owner
        # supply_candidate_face, which reads the capacity receipt) because
        # re-deriving the level here would be a second place deciding it.
        cs = sc.get("capacity_sentence")
        if cs:
            out["capacity_sentence"] = cs
            out["sentence"] = out["sentence"] + "。" + cs
    else:
        out["what_would_move_it"] = None
        out["sentence"] = SUPPLY_FLOOR_ACTIONS.get(
            cause, SUPPLY_FLOOR_ACTIONS["unknown"])
    return out


def _fmt_pp(v):
    """A percentage-point reading for a sentence; a missing reading stays 'n/a'."""
    return "n/a" if v is None else "%.2fpp" % float(v)


def _depth_trends(path=None):
    """{arm: depth blob} from the phase-depth receipt (r1921); {} when unreadable.

    Single owner of the reading is scripts/etf_book_phase_depth.py -- this audit CARRIES
    its trend word so "wait for the phase set" cannot be printed over a measurement that
    already deepened the phase set and watched the spread grow.
    """
    p = path or os.path.join(ROOT, "results", "etf_book_phase_depth.json")
    with open(p, encoding="utf-8") as fh:
        doc = json.load(fh)
    arms = doc.get("arms") or {}
    if not isinstance(arms, dict):
        return {}
    return {k: v for k, v in arms.items() if isinstance(v, dict)}


def _phase_stability(path=None):
    """The elected-ruler phase receipt (r2548) trimmed; {} when unreadable.

    Single owner of the reading is scripts/etf_book_elected_ruler_phases.py -- this
    audit CARRIES its verdict word so "the phases disagree, so wait" cannot be printed
    over a receipt that re-read the same books on the ruler the admission election chose
    and watched every phase say REFUSE. The printed-reason word travels beside it: the
    two rulers disagree on two of the three books, and which of them said what is the
    part a reader needs to pick an action.
    """
    p = path or os.path.join(ROOT, "results", "etf_book_elected_ruler_phases.json")
    with open(p, encoding="utf-8") as fh:
        doc = json.load(fh)
    books = doc.get("books")
    if not isinstance(books, list):
        return {}
    out_books = {}
    for b in books:
        if not isinstance(b, dict) or not b.get("book"):
            continue
        out_books[b["book"]] = {
            "verdict": b.get("verdict"),
            "printed_reason_verdict": b.get("printed_reason_verdict"),
            "phases": b.get("phases"),
            "refuse_n": b.get("refuse_n"),
            "admit_n": b.get("admit_n"),
            "degenerate_n": b.get("degenerate_n"),
        }
    return {"books": out_books,
            "receipt": "results/etf_book_elected_ruler_phases.json",
            "ruler": (doc.get("ruler") or {}).get("caliber"),
            "line": (doc.get("ruler") or {}).get("line"),
            "printed_reason_ruler": (doc.get("printed_reason_ruler") or {}).get("caliber")}


def _admit_cost_ladder(path=None):
    """The gate's line-clearing arms priced on a cost ladder (r1928); None when unreadable.

    Single owner of the reading is scripts/etf_book_admit_cost_ladder.py -- this audit
    CARRIES its verdict so "a lever can buy the gate" cannot be printed over a measurement
    that priced every line-clearing arm and watched them all flip at 20bp/side.
    """
    p = path or os.path.join(ROOT, "results", "etf_book_admit_cost_ladder.json")
    with open(p, encoding="utf-8") as fh:
        doc = json.load(fh)
    s = doc.get("summary") or {}
    if not s.get("verdict"):
        return None
    top2_line = (doc.get("rule") or {}).get("top2_share_max")
    if top2_line is None:
        top2_line = 0.70          # the gate's own line; absent only on a hand-written receipt
    arms = s.get("arms") or []
    flips = [a for a in arms
             if a.get("top2_at_10bp") is not None and a.get("top2_at_20bp") is not None
             and a["top2_at_10bp"] <= top2_line and a["top2_at_20bp"] > top2_line]
    return {
        "verdict": s["verdict"],
        "book_family": doc.get("book_family"),
        "evidence_cutoff": doc.get("evidence_cutoff"),
        "n_arms": s.get("n_arms"),
        "survivors_20bp": s.get("survivors_20bp") or [],
        "n_flips": len(flips),
        "flips": ", ".join("%s %.4f -> %.4f" % (a["arm"], a["top2_at_10bp"], a["top2_at_20bp"])
                           for a in flips),
        "margins": ", ".join("%.2f" % ((top2_line - a["top2_at_10bp"]) * 100.0) for a in flips),
    }


def _ts_age_min(stamp, now_epoch=None):
    """Minutes since an ISO-8601 / 'YYYY-MM-DD HH:MM:SS' stamp; None if
    unparseable (honest unknown, never 0)."""
    if not stamp or not isinstance(stamp, str):
        return None
    now_epoch = time.time() if now_epoch is None else now_epoch
    try:
        import datetime as _dt
        s = stamp.strip().replace("Z", "+00:00")
        try:
            dt = _dt.datetime.fromisoformat(s)
        except ValueError:
            dt = _dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
        if dt.tzinfo is None:
            return (now_epoch - time.mktime(dt.timetuple())) / 60.0
        return (now_epoch - dt.timestamp()) / 60.0
    except Exception:
        return None


def heartbeat_silence(machines_dir=None, now_epoch=None):
    """{machine_id: silence_min or None} from fleet/machines/<id>.json.

    None = heartbeat exists but carries no parseable stamp (unknown age, NOT
    proven stale). A machine with no heartbeat file at all is absent from the
    map -- also unknown. Failure to list the directory returns {} (every
    owner unknown) rather than pretending everyone is alive (r98 law)."""
    mdir = machines_dir or os.path.join(ROOT, "fleet", "machines")
    out = {}
    try:
        paths = sorted(glob.glob(os.path.join(mdir, "*.json")))
    except (Exception, SystemExit):
        return out
    for p in paths:
        mid = os.path.basename(p)[:-5]
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (Exception, SystemExit):
            out[mid] = None
            continue
        if not isinstance(d, dict):
            out[mid] = None
            continue
        out[d.get("machine_id") or mid] = _ts_age_min(
            d.get("last_seen") or d.get("ts"), now_epoch)
    return out


def _missing_runner(entry, root):
    """The repo-relative runner path a ready entry promises, if that file is absent.

    Deliberately narrow: only a bare `scripts/...py` or `Tools/...py` path is treated as a
    launchable promise. Anything else (a mode string, a tool name, a URL) says nothing
    about whether the batch can be started, so it is left alone rather than guessed at.
    """
    m = re.search(r"((?:scripts|Tools)[/\\][A-Za-z0-9_.\-]+\.py)", str(entry.get("target") or ""))
    if not m:
        return None
    rel = m.group(1).replace("\\", "/")
    return None if os.path.exists(os.path.join(root, rel)) else rel


def _unsharded(entry):
    """True when a READY entry carries no shard for any launcher to claim.

    2026-10-30 bm-c live: the floor read ready=3 / floor=3 / breach=false over
    E243-ADDITIVITY-OUT-OF-SAMPLE (whose import chain names a module that is in
    no commit) plus two atlas rows with no `shards` array -- `Tools/autofill.py
    tick` answered `ghost_ready_no_shards` for all three while py sat at 0.1%.
    The shard is the claim unit (r301 submit law, r1353 ghost naming), so an
    entry without one is a PROPOSAL exactly like a runner path that does not
    exist; counting it as supply greens the floor over work no executor takes.
    """
    return not (entry.get("shards") or [])


def _unresolved_dep(entry, root):
    """The first repo-owning module a ready entry's runner imports that is absent.

    Deliberately narrow, like _missing_runner: only `import eNNN_*` / `from eNNN_*`
    names are treated as promises, because that is this repo's own script naming.
    A third-party or stdlib name is left alone rather than guessed at.

    2026-10-30 live case: E243's runner imports e235_charge_granularity, which
    imports e230_hysteresis_toll -- a file that has never been in any commit
    (only its digest landed), so a row published as ready supply cannot start on
    any clean checkout. The publishing machine held the file untracked locally,
    which is why the pool has to check the tree rather than trust the author.
    """
    m = re.search(r"((?:scripts|Tools)[/\\][A-Za-z0-9_.\-]+\.py)", str(entry.get("runner") or ""))
    if not m:
        return None
    rel = m.group(1).replace("\\", "/")
    path = os.path.join(root, rel)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
    except OSError:
        return None
    here = os.path.dirname(path)
    for name in re.findall(r"^\s*(?:import|from)\s+(e\d{3}_[A-Za-z0-9_]+)", src, re.M):
        if not os.path.exists(os.path.join(here, name + ".py")):
            return {"entry": entry.get("id"), "runner": rel, "missing_module": name}
    return None


def ignitable_face(entries, silence, machine_id, silent_min=None, repo_root=None,
                   claims=None):
    """Split READY pool work by whether a live machine can actually ignite it.

    ready_total is the v2.4 supply-floor reading (status==ready, any owner).
    A ready entry is IGNITABLE only when lane_owner is null/empty/ANY, is this
    machine, or belongs to a machine whose heartbeat is fresher than
    OWNER_SILENT_MIN. Work owned by a silent machine is structurally
    un-ignitable: the 2026-10-24 live case read ready=3 / floor=3 /
    breach=false while all three entries were bm-b's and bm-b had been silent
    31.7h -- a green floor over a pool nobody could claim (the r1100/r1101
    single-host silence family, fourth instance, and the SLI-RECONCILE
    "structural wait != ignitable work" lesson).

    takeover_candidate_ids lists ready entries whose owner is PROVEN silent
    (>= silent_min, default OWNER_SILENT_MIN) -- the r1100/r1101 takeover gate
    condition; unknown-age owners are reported separately and never counted as
    takeover candidates. Returns None when entries is None (unreadable pool).
    """
    if entries is None:
        return None
    silent_min = OWNER_SILENT_MIN if silent_min is None else silent_min
    root = os.path.abspath(repo_root or ROOT)
    silence = silence or {}
    ready = [e for e in entries if e.get("status") == "ready"]
    if claims is None:
        claims = claim_by_file_face(entries)
    ignitable, foreign_silent, foreign_alive, owner_unknown = 0, 0, 0, 0
    takeover, silent_owners, unknown_owners = [], {}, set()
    runner_missing, runner_missing_paths = [], {}
    unclaimable, dep_broken = [], []
    claimed_ids, claimed_ages = [], {}
    launchable = 0
    for e in ready:
        # r1181: a unit somebody is already burning is not supply you can
        # start -- the claim-by-file heartbeat is the second claim face.
        _c = claims.get(e.get("id")) or {}
        if _c.get("live"):
            claimed_ids.append(e.get("id"))
            claimed_ages[e.get("id")] = _c.get("age_min")
            continue
        # a ready entry whose runner does not exist yet is a PROPOSAL, not supply.
        # 2026-10-29 live case: E228 sat in the pool as "scripts/e228_matched_exposure.py
        # (new runner)" with no such file, so the floor read one ignitable batch on a
        # script nobody could launch (the r1135 "assert the deployment layout" family).
        miss = _missing_runner(e, root)
        if miss:
            runner_missing.append(e.get("id"))
            runner_missing_paths[e.get("id")] = miss
            continue
        # r1360: the question the LAUNCHER asks, kept SEPARATE from ready_ignitable
        # ("would a live machine be allowed to take it") so the published owner-law
        # number keeps its history. r1353/r1360 live: three ready rows, none
        # startable, floor read breach=false while py sat at 0.1%.
        structurally_ok = True
        if _unsharded(e):
            unclaimable.append(e.get("id"))
            structurally_ok = False
        else:
            dep = _unresolved_dep(e, root)
            if dep:
                dep_broken.append(dep)
                structurally_ok = False
        owner = e.get("lane_owner")
        if owner in (None, "", "ANY", "any") or owner == machine_id:
            ignitable += 1
            if structurally_ok:
                launchable += 1
            continue
        age = silence.get(owner)
        if age is None:
            owner_unknown += 1
            unknown_owners.add(owner)
            continue
        if age >= silent_min:
            foreign_silent += 1
            takeover.append(e.get("id"))
            silent_owners[owner] = round(age, 1)
        else:
            foreign_alive += 1
    return {
        "ready_total": len(ready),
        "ready_ignitable": ignitable,
        "ready_claimed_by_file": len(claimed_ids),
        "claimed_by_file_ids": claimed_ids,
        "claimed_by_file_ages_min": claimed_ages,
        "claim_stale_min": POOL_CLAIM_STALE_MIN,
        "ready_foreign_alive": foreign_alive,
        "ready_foreign_silent": foreign_silent,
        "ready_owner_unknown": owner_unknown,
        "ready_runner_missing": len(runner_missing),
        "runner_missing_ids": runner_missing,
        "runner_missing_paths": runner_missing_paths,
        "ready_unclaimable": len(unclaimable),
        "unclaimable_ids": unclaimable,
        "ready_dep_broken": len(dep_broken),
        "dep_broken": dep_broken,
        "ready_launchable": launchable,
        "takeover_candidate_ids": takeover,
        "takeover_needs_corroboration": True,
        "silent_owners": silent_owners,
        "unknown_owners": sorted(unknown_owners),
        "owner_silent_min": silent_min,
        "self": machine_id,
        "corroboration_note": (
            "heartbeat silence is NOT machine death: 2026-10-24 live case had "
            "bm-b's heartbeat 31.8h stale while its zt_pool panel was written "
            "4.5h earlier. Takeover of a lane or batch needs independent "
            "liveness evidence (lane file mtimes, commit activity) before the "
            "r1100/r1101 gate is satisfied -- these ids are candidates, not "
            "permits."),
    }


def _self_machine_id():
    try:
        with open(os.path.join(ROOT, "fleet", "machine.json"),
                  encoding="utf-8") as f:
            return json.load(f).get("machine_id", "?")
    except (Exception, SystemExit):
        return "?"


def load_state(py_cpu_pct, ready):
    """Per-sample load taxonomy (COMPUTE_AUDIT v2.2, T-55): burning-healthy /
    idle-starvation / pool-supply-gap / unknown."""
    if ready is None or py_cpu_pct is None:
        return "unknown"
    if py_cpu_pct >= STARVATION_PY_CPU:
        return "burning-healthy"
    return "idle-starvation" if ready == 0 else "pool-supply-gap"


def starvation_decision(hist, now_epoch, cur_py, cur_ready, cur_ts):
    """Seventh-flag sustained-window decision (pure function, T-55).

    Candidate = current sample in idle-starvation state. Full flag requires
    the trailing run of qualifying samples (py<70 AND ready==0) to span
    >= STARVATION_SUSTAIN_MIN with >= STARVATION_MIN_SAMPLES samples.
    History samples missing pool_ready_count (pre-v2.2 legacy) cannot
    credit the window -- the run stops there (honest insufficient history).
    Returns (candidate, flag_fired, detail).
    """
    if cur_ready is None or cur_py is None:
        return False, False, {"reason": "unknown_pool_or_py"}
    candidate = cur_py < STARVATION_PY_CPU and cur_ready == 0
    if not candidate:
        return False, False, {"reason": load_state(cur_py, cur_ready)}
    run = [cur_ts]
    for s in reversed(hist):
        py, rd = s.get("py_cpu_pct"), s.get("pool_ready_count")
        if py is None or rd is None:
            break
        if py < STARVATION_PY_CPU and rd == 0:
            run.append(s.get("ts"))
        else:
            break
    span_min = None
    if len(run) >= STARVATION_MIN_SAMPLES:
        try:
            oldest = time.mktime(time.strptime(run[-1], "%Y-%m-%d %H:%M:%S"))
            span_min = (now_epoch - oldest) / 60.0
        except Exception:
            span_min = None
        if span_min is not None and span_min >= STARVATION_SUSTAIN_MIN:
            return True, True, {"run_samples": len(run),
                                "span_min": round(span_min, 1)}
    return True, False, {"run_samples": len(run), "span_min": span_min}


def supply_gap_decision(hist, now_epoch, cur_py, cur_ready, cur_ts):
    """v2.4 eighth flag (O-20260928-1614 sec.5 / O-20260928-1625 miss-face).

    Candidate = current sample py<70% WITH claimable pool work (ready>0).
    Full flag requires the trailing run of qualifying samples to span
    >= SUPPLY_GAP_SUSTAIN_MIN with >= STARVATION_MIN_SAMPLES samples --
    the pool-supply-gap load_state that previously audited verdict CLEAN
    (live case 2026-09-28 15:40: py 11.6%, ready=1, CLEAN = named leak).
    Returns (candidate, flag_fired, detail)."""
    if cur_ready is None or cur_py is None:
        return False, False, {"reason": "unknown_pool_or_py"}
    candidate = cur_py < STARVATION_PY_CPU and cur_ready > 0
    if not candidate:
        return False, False, {"reason": load_state(cur_py, cur_ready)}
    run = [cur_ts]
    for s in reversed(hist):
        py, rd = s.get("py_cpu_pct"), s.get("pool_ready_count")
        if py is None or rd is None:
            break
        if py < STARVATION_PY_CPU and rd > 0:
            run.append(s.get("ts"))
        else:
            break
    span_min = None
    if len(run) >= STARVATION_MIN_SAMPLES:
        try:
            oldest = time.mktime(time.strptime(run[-1], "%Y-%m-%d %H:%M:%S"))
            span_min = (now_epoch - oldest) / 60.0
        except Exception:
            span_min = None
        if span_min is not None and span_min >= SUPPLY_GAP_SUSTAIN_MIN:
            return True, True, {"run_samples": len(run),
                                "span_min": round(span_min, 1)}
    return True, False, {"run_samples": len(run), "span_min": span_min}


def pool_ready_entries(entries=None, claims=None):
    """[(id, ready_since, claimed)] for status==ready entries; None =
    unreadable pool (r98 unknown-law: None != empty, never flag on None).
    ready_since = armed_at (r391 arming precedent) else entered_at.

    claimed = the unit is already being executed, read on BOTH faces:
      * a shard carries a non-null owner (fleet autofill claim), or
      * a fresh claim-by-file heartbeat exists (Tools/pool_worker path).
    Reading only the pool face made a burning unit look claimable (r1181).
    T-116 s3 wave-1: reads the lane-merged view (see _merged_pool)."""
    if entries is None:
        entries, _why = _merged_pool(os.path.join(ROOT, "results"))
    if entries is None:
        return None
    if claims is None:
        claims = claim_by_file_face(entries)
    out = []
    for e in entries:
        if e.get("status") != "ready":
            continue
        since = e.get("armed_at") or e.get("entered_at")
        claimed = any(s.get("owner") for s in (e.get("shards") or []))
        if not claimed:
            c = claims.get(e.get("id")) or {}
            claimed = bool(c.get("live"))
        out.append((e.get("id"), since, claimed))
    return out


def ignition_sla_breaches(ready_entries, now_epoch):
    """v2.4 (O-20260928-1614 sec.2): a ready entry with no shard owner past
    IGNITION_SLA_MIN from ready-since = SLA breach. Unreadable pool (None)
    or missing timestamps never breach (honest unknown)."""
    if not ready_entries:
        return []
    out = []
    for eid, since, claimed in ready_entries:
        if claimed or not since:
            continue
        try:
            age_min = (now_epoch - time.mktime(time.strptime(
                since, "%Y-%m-%d %H:%M:%S"))) / 60.0
        except Exception:
            continue
        if age_min > IGNITION_SLA_MIN:
            out.append(eid)
    return out


def supply_family_streak_min(hist, cur_flags, now_epoch):
    """v2.4 escalation metadata (O-20260928-1614 sec.5): minutes the
    supply-family flags have fired in one continuous trailing run; the
    15min-unconverged auto-escalation to GM dispatch reads this face."""
    if not any(f in cur_flags for f in SUPPLY_FAMILY_FLAGS):
        return None
    run_ts = [time.strftime("%Y-%m-%d %H:%M:%S")]
    for s in reversed(hist):
        sflags = s.get("flags") or []
        if any(f in sflags for f in SUPPLY_FAMILY_FLAGS) and s.get("ts"):
            run_ts.append(s.get("ts"))
        else:
            break
    try:
        oldest = time.mktime(time.strptime(run_ts[-1], "%Y-%m-%d %H:%M:%S"))
        return round((now_epoch - oldest) / 60.0, 1)
    except Exception:
        return None


# ------------------------------------------------- s4 efficiency face (T-134)
CORE_SAMPLES_PATH = os.path.join(ROOT, "results", "pool_core_samples.jsonl")
PAR_EFF_WINDOW_MIN = 60.0    # trailing window for the per-batch aggregate


def parallel_efficiency_row(now_epoch, samples_path=None):
    """T-134 s4 (CEO order O-2026-09-30-2355): parallel-efficiency face =
    core-seconds / wall-seconds per batch, aggregated over the trailing
    window from the law-2 launch sampler (Tools/core_sampler.py ->
    results/pool_core_samples.jsonl, per-batch rows with verdicts).
    Pure aggregation, observational -- no new flag; missing/unreadable
    file -> honest zero-batch row (readable=False; the sampler fleet
    landed r496, per-machine lanes accrue as their launchers sample)."""
    path = samples_path or CORE_SAMPLES_PATH
    row = {"window_min": PAR_EFF_WINDOW_MIN, "batches_judged": 0,
           "core_seconds": 0.0, "wall_seconds": 0.0,
           "effective_cores": None, "multicore_burn": 0,
           "single_core_burn": 0, "too_short_to_sample": 0}
    if not os.path.exists(path):
        row["readable"] = False
        return row
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:
        row["readable"] = False
        return row
    cut = time.strftime("%Y-%m-%dT%H:%M",
                        time.localtime(now_epoch - PAR_EFF_WINDOW_MIN * 60))
    cpu_sum = wall_sum = 0.0
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if not isinstance(r, dict):
            continue   # junk/non-dict line (r570 blob-face): never fatal
        if str(r.get("ts", ""))[:16] < cut:   # ISO prefix compare, minute precision
            continue
        v = r.get("verdict")
        if v == "too_short_to_sample":
            row["too_short_to_sample"] += 1
            continue
        if v in ("multicore_burn", "single_core_burn"):
            row["batches_judged"] += 1
            row[v] += 1
            cpu_sum += float(r.get("cpu_s") or 0.0)
            wall_sum += float(r.get("wall_s") or 0.0)
    row["core_seconds"] = round(cpu_sum, 2)
    row["wall_seconds"] = round(wall_sum, 2)
    if wall_sum > 0:
        row["effective_cores"] = round(cpu_sum / wall_sum, 2)
    row["readable"] = True
    return row


def main():
    cores = core_count()
    p1 = {pid: (name, cpu_s, age) for pid, name, cpu_s, age in python_procs()}
    cpu_a = cpu_total()
    time.sleep(SAMPLE_WINDOW_S)
    p2 = {pid: (name, cpu_s, age) for pid, name, cpu_s, age in python_procs()}
    cpu_b = cpu_total()

    delta_total = 0.0
    zombies = []
    for pid, (name, cpu2, age) in p2.items():
        cpu1 = p1.get(pid, (name, 0.0, age))[1]
        d = max(0.0, cpu2 - cpu1)
        delta_total += d
        if name.startswith("python") and age is not None and age > ZOMBIE_AGE_MIN:
            zombies.append({"pid": pid, "age_min": round(age, 1)})
    py_cpu_pct = round(min(100.0, (delta_total / (SAMPLE_WINDOW_S * cores))
                           * 100), 1)
    cpu_now = cpu_b if cpu_b is not None else cpu_a
    stale = newest_result_age_min()
    open_tasks = fleet_open_tasks()
    ready = pool_ready_count()
    gpu = gpu_sample()

    # sixth flag candidate (O-20260924-2130 s1.3): single-core hog on a
    # multi-core machine -- ONE python process burning ~1 core while the
    # rest of the py load is idle. Shape candidate now; the FLAG requires
    # the previous audit sample (>=10min old) to carry the same candidate
    # (sustained window; class verification/disposal = watchdog C7 lanes).
    hog = None
    if cores >= 8:
        dom_pid, dom_d = None, 0.0
        for pid, (name, cpu2, age) in p2.items():
            cpu1 = p1.get(pid, (name, 0.0, age))[1]
            d = max(0.0, cpu2 - cpu1)
            if d > dom_d:
                dom_pid, dom_d = pid, d
        if (dom_d >= 0.8 and dom_d <= 1.5
                and delta_total <= dom_d * 1.7 and dom_pid is not None):
            hog = {"pid": dom_pid, "cores_used": round(dom_d, 2)}
    hog_candidate = hog is not None

    # history is read BEFORE flagging (sustained-window check needs it)
    hist = []
    if os.path.exists(OUT):
        try:
            with open(OUT, encoding="utf-8") as f:
                raw_hist = json.load(f).get("history", [])
            # r717 heal: cross-machine drift once delivered double-encoded entries
            # (history items as JSON strings). Normalize on read so the rolling
            # window stays all-dicts; a raw str would crash the sustained-window
            # check below (prev.get on str) and re-serialize into merged faces.
            for e in raw_hist[-200:]:
                if isinstance(e, str):
                    try:
                        e = json.loads(e)
                    except Exception:
                        continue
                if isinstance(e, dict) and "ts" in e:
                    hist.append(e)
        except Exception:
            hist = []

    flags = []
    if py_cpu_pct > BLIND_BURN_PY_CPU and (stale is None or
                                           stale > BLIND_BURN_STALE_MIN):
        flags.append("blind_burn")
    if open_tasks > 0 and cpu_now is not None and cpu_now < IDLE_CPU:
        flags.append("idle_with_work")
    if cpu_now is not None and cpu_now > CAP_POLICY * 100 * CAP_TOLERANCE:
        flags.append("cap_violation")
    if gpu.get("present") and gpu.get("rogue_apps"):
        flags.append("gpu_unauthorized")
    if zombies:
        flags.append("zombie_process")
    if hog_candidate:
        prev = hist[-1] if hist else None
        prev_cand = bool(prev and prev.get("single_core_hog_candidate"))
        prev_age_min = None
        if prev:
            try:
                prev_age_min = (time.time() - time.mktime(time.strptime(
                    prev["ts"], "%Y-%m-%d %H:%M:%S"))) / 60.0
            except Exception:
                prev_age_min = None
        if prev_cand and prev_age_min is not None and prev_age_min >= 10:
            flags.append("single_core_hog")

    # seventh flag (O-20260925-1137 / COMPUTE_AUDIT v2.2): pool starvation.
    # Fires when ready==0 AND py<70% sustained ~30min -- the empty-pool
    # loophole in the red-card condition ("has runnable batch AND py<70%")
    # let idle CPUs audit green; this flag makes 池饿 a visible violation
    # state. Response is SUPPLY (real batches), never fabricated burn.
    starve_cand, starve_flag, starve_detail = starvation_decision(
        hist, time.time(), py_cpu_pct, ready,
        time.strftime("%Y-%m-%d %H:%M:%S"))
    if starve_flag:
        flags.append("pool_starvation")

    # eighth flag + v2.4 supply-family legs (O-20260928-1614 sec.1/2/5):
    # supply_gap never-CLEAN family, supply floor, ignition SLA.
    gap_cand, gap_flag, gap_detail = supply_gap_decision(
        hist, time.time(), py_cpu_pct, ready,
        time.strftime("%Y-%m-%d %H:%M:%S"))
    if gap_flag:
        flags.append("supply_gap")
    _entries, _ = _merged_pool(os.path.join(ROOT, "results"))
    claims = claim_by_file_face(_entries)   # r1181: claim-by-file truth face
    ready_entries = pool_ready_entries(_entries, claims)
    sla_ids = ignition_sla_breaches(ready_entries, time.time())
    if sla_ids:
        flags.append("ignition_sla")
    floor_breach = ready is not None and ready < SUPPLY_FLOOR_READY
    if floor_breach and py_cpu_pct is not None \
            and py_cpu_pct < STARVATION_PY_CPU:
        flags.append("supply_floor")
    # r1114 ignitable face: a floor read over work nobody alive can claim is a
    # false green (2026-10-24: ready 3 / floor 3 / breach false, all three
    # owned by a bm-b silent 31.7h). Reported beside the raw reading; the
    # distinct flag fires only when ready work exists and NONE of it is
    # ignitable, so the raw floor semantics stay readable for old consumers.
    _entries2, _ = _merged_pool(os.path.join(ROOT, "results"))
    ignitable = ignitable_face(_entries2 if _entries2 is not None else _entries,
                               heartbeat_silence(), _self_machine_id(),
                               claims=claims)
    if ignitable and ignitable.get("ready_runner_missing"):
        # distinct from owner-silence: the pool holds a promise, not a batch
        flags.append("supply_runner_missing")
    # r1181: a unit already burning is neither silent-owned nor startable --
    # it leaves the denominator before the "nobody can take it" verdict, or
    # the cure would manufacture a red of its own class.
    _live_open = ((ignitable or {}).get("ready_total", 0)
                  - (ignitable or {}).get("ready_runner_missing", 0)
                  - (ignitable or {}).get("ready_claimed_by_file", 0))
    if ignitable and _live_open > 0 \
            and ignitable["ready_ignitable"] == 0:
        flags.append("supply_owner_silent")
    # r1360 supply_unstartable: allowed-to-take and able-to-start are different
    # questions. 2026-10-30 bm-c live: ready=3/floor=3/breach=false looked fine
    # to every owner-law reader while the launcher answered
    # `ghost_ready_no_shards` for all three (two atlas rows with no shard, one
    # runner whose import chain names a module absent from every commit) and py
    # sat at 0.1%. The floor is only green over work that can be launched.
    unstartable_face = bool(
        ignitable and ignitable.get("ready_ignitable")
        and ignitable.get("ready_launchable") == 0
        and py_cpu_pct is not None and py_cpu_pct < STARVATION_PY_CPU)
    if unstartable_face:
        flags.append("supply_unstartable")
    streak_min = supply_family_streak_min(hist, flags, time.time())
    # r1657: read the candidate face once and keep the same dict in both places
    # (the floor's `why` and the `supply_candidates` block must describe one
    # reading, not two reads a second apart -- r1290/r1655 family).
    _sc_face = supply_candidates_face()

    record = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        # r1293: the lane file is "the shared history plus this machine's one
        # row", so a reader that prints the whole history as this machine's
        # series quotes other machines' samples under its name (bm-c's 12-row
        # tail carried 11 rows written by bm-a). Stamp the writer on every row
        # so a reader can attribute a sample without guessing (r1290 family).
        "machine": _self_machine_id(),
        "audit_version": AUDIT_VERSION,
        "cpu_total_pct": cpu_now,
        "py_cpu_pct": py_cpu_pct,
        "cores": cores,
        "py_procs": len(p2),
        "result_stale_min": None if stale is None else round(stale, 1),
        "fleet_open_tasks": open_tasks,
        "pool_ready_count": ready,
        "pool_ready_unclaimed": (None if ready_entries is None else
                                 sum(1 for _, _, c in ready_entries if not c)),
        "pool_claim_by_file": {
            "ids": sorted(i for i, c in (claims or {}).items() if c.get("live")),
            "ages_min": {i: c.get("age_min") for i, c in (claims or {}).items()
                         if c.get("live")},
            "stale_ids": sorted(i for i, c in (claims or {}).items()
                                if not c.get("live")),
            "stale_min": POOL_CLAIM_STALE_MIN,
            "note": ("claim-by-file (results/pool_claims/) is a second claim "
                     "face; the pool shard owner is written only by the fleet "
                     "autofill path -- reading one without the other makes a "
                     "burning unit look claimable (r1181)"),
        },
        "load_state": load_state(py_cpu_pct, ready),
        "pool_starvation_candidate": starve_cand,
        "pool_starvation_detail": starve_detail,
        "supply_gap_candidate": gap_cand,
        "supply_gap_detail": gap_detail,
        "supply_floor": {"ready": ready, "floor": SUPPLY_FLOOR_READY,
                         "breach": floor_breach,
                         "ready_launchable": (None if ignitable is None else
                                              ignitable.get("ready_launchable")),
                         "breach_launchable": (None if ignitable is None else
                                               (ignitable.get("ready_launchable") or 0)
                                               < SUPPLY_FLOOR_READY),
                         "ready_ignitable": (None if ignitable is None else
                                             ignitable["ready_ignitable"]),
                         "breach_ignitable": (None if ignitable is None else
                                              ignitable["ready_ignitable"]
                                              < SUPPLY_FLOOR_READY),
                         # r1657: the flag is a number; the operator needs the
                         # cause. Carried from the candidate face, never
                         # re-derived here; None while the floor is green.
                         "why": supply_floor_why(_sc_face, floor_breach)},
        "pool_ignitable": ignitable,
        # r1199: the floor flag says the pool is empty; it cannot say whether
        # there was anything to put in it. Read the published candidate face
        # (scripts/supply_candidate_face.py owns that reader) rather than
        # re-deriving it here -- a missing/unreadable artifact stays None.
        "supply_candidates": _sc_face,
        "ignition_sla_breach_ids": sla_ids,
        "supply_family_streak_min": streak_min,
        "gpu": gpu,
        "zombies": zombies,
        "single_core_hog_candidate": hog_candidate,
        "single_core_hog_detail": hog,
        "parallel_efficiency": parallel_efficiency_row(time.time()),
        "flags": flags,
        "verdict": "CLEAN" if not flags else "FLAG:" + ",".join(flags),
    }

    hist.append(record)
    payload = {"latest": record, "history": hist}
    # newline="" keeps the face LF on Windows: in text mode the platform
    # default turns every write into a CRLF whole-file rewrite, so a 13.8k-line
    # face showed up as a 27.7k-line diff on every single round (r1167).
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    # D-20260928-03(1) batch-1 writer dual-track: own lane alongside the
    # shared face (compat window -- shared stays authoritative; the
    # lane write never changes the audit exit contract).
    write_lane("compute_audit", payload, indent=2)
    # D-03(1) batch-1 scattered-writer faces: gate_attrition /
    # post_review_criteria writers are one-off batch runners (~40 live
    # sites and new ones appear with every prereg wave), so per-site
    # wiring decays structurally -- this every-round audit leg maintains
    # both lanes via churn-free mirrors instead (any snapshot ever
    # captured is lossless under merger union semantics).
    for _face in ("gate_attrition", "post_review_criteria"):
        mirror_shared_if_changed(_face)
    # runnable_pool leaves the one-way mirror family (debt-③ slice-5,
    # r385): the pool is the ONE face with BOTH a tick dual-track writer
    # (claim/keepalive/done write shared + own lane) and free-form
    # session writers (defer/flip one-off scripts touch ONLY the shared
    # file, r378 catch #4), so a shared->lane byte mirror is the r381
    # audit-③ stale-shared rollback shape in waiting -- the day the
    # tick goes lane-primary it would swallow a lane-only keepalive
    # (r288 double-burn family).  Merged-sync settles BOTH sides to
    # the same marker-law union consumers read, churn-free.
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from merge_lane_views import sync_face
        _sync = sync_face("runnable_pool")
        if _sync.get("status") not in ("settled", "unchanged"):
            print(f"compute_audit: runnable_pool merged-sync "
                  f"{_sync.get('status')} -- neither side written "
                  f"({_sync.get('notes')})", file=sys.stderr)
        elif _sync.get("status") == "settled":
            print("compute_audit: runnable_pool merged-sync settled "
                  + json.dumps({k: _sync.get(k) for k in
                                ("wrote_shared", "wrote_lane")},
                               ensure_ascii=False), file=sys.stderr)
    except (Exception, SystemExit) as _ex:
        print(f"compute_audit: runnable_pool merged-sync fault: {_ex} "
              "(fail-soft, mirrors stay authoritative)",
              file=sys.stderr)

    print(json.dumps(record, ensure_ascii=False))
    # exit 0 always: audit is observational; loop reports flags only
    return 0


def _selftest():
    """Hermetic offline scenarios for the seventh flag (T-55 acceptance a/b).

    Pure-function level: the production decision path
    (starvation_decision/load_state) is exercised directly with synthetic
    samples; no PS sampling, no writes, no network.
    """
    now = time.time()

    def ts_ago(min_ago):
        return time.strftime("%Y-%m-%d %H:%M:%S",
                            time.localtime(now - min_ago * 60))

    def sample(min_ago, py, ready):
        return {"ts": ts_ago(min_ago), "py_cpu_pct": py,
                "pool_ready_count": ready}

    cases = []

    def check(name, got, want):
        cases.append((name, got == want, got, want))

    # (a) injected starvation: ready=0 + synthetic py<70% series over ~30min
    # -> candidate AND full flag fire
    hist = [sample(30, 1.9, 0), sample(20, 3.1, 0), sample(10, 2.4, 0)]
    cand, flag, det = starvation_decision(
        hist, now, 1.9, 0, ts_ago(0))
    check("starvation sustained -> flag", (cand, flag), (True, True))
    # (b) healthy burning at the 95%-core-hour state -> no flag, no candidate
    cand, flag, _ = starvation_decision(hist, now, 85.0, 0, ts_ago(0))
    check("burning-healthy no flag", (cand, flag), (False, False))
    # (b2) pool-fed idle: ready>0, py low -> supply-gap state, no starvation
    hist_fed = [sample(30, 2.0, 3), sample(20, 2.0, 2), sample(10, 2.0, 1)]
    cand, flag, _ = starvation_decision(hist_fed, now, 1.9, 2, ts_ago(0))
    check("pool-fed no starvation flag", (cand, flag), (False, False))
    check("pool-fed state", load_state(1.9, 2), "pool-supply-gap")
    # (c) legacy history (pre-v2.2 samples lack pool_ready_count) cannot
    # credit the window -> candidate only, honest no-flag
    hist_legacy = [
        {"ts": ts_ago(30), "py_cpu_pct": 2.0},
        {"ts": ts_ago(20), "py_cpu_pct": 2.0},
        {"ts": ts_ago(10), "py_cpu_pct": 2.0},
    ]
    cand, flag, _ = starvation_decision(hist_legacy, now, 1.9, 0, ts_ago(0))
    check("legacy history -> candidate only", (cand, flag), (True, False))
    # (d) insufficient span (2 samples, ~10min) -> candidate only
    hist_short = [sample(10, 1.9, 0)]
    cand, flag, _ = starvation_decision(hist_short, now, 1.9, 0, ts_ago(0))
    check("short span -> candidate only", (cand, flag), (True, False))
    # (e) pool unreadable -> unknown, never flags
    cand, flag, _ = starvation_decision(hist, now, 1.9, None, ts_ago(0))
    check("unreadable pool -> no candidate", (cand, flag), (False, False))
    check("unreadable pool state", load_state(1.9, None), "unknown")
    # (f) a fed sample inside the window breaks the trailing run -> no flag
    hist_break = [sample(30, 1.9, 0), sample(20, 2.0, 4), sample(10, 1.9, 0)]
    cand, flag, _ = starvation_decision(hist_break, now, 1.9, 0, ts_ago(0))
    check("fed sample breaks run", (cand, flag), (True, False))
    # (g) v2.3 any-calendar-day law (O-20260926-2320): Saturday timestamps
    # (2026-09-26 is a Saturday) with a sustained starved window still fire
    # the flag -- weekend exemption abolished; any future weekday branch
    # added to the decision path must turn this case red first.
    sat_now = time.mktime(time.strptime("2026-09-26 23:00:00",
                                        "%Y-%m-%d %H:%M:%S"))
    sat_hist = [
        {"ts": "2026-09-26 22:20:00", "py_cpu_pct": 0.2,
         "pool_ready_count": 0},
        {"ts": "2026-09-26 22:40:00", "py_cpu_pct": 8.0,
         "pool_ready_count": 0},
        {"ts": "2026-09-26 22:50:00", "py_cpu_pct": 0.2,
         "pool_ready_count": 0},
    ]
    import datetime as _dt
    check("2026-09-26 is Saturday (fixture validity)",
          _dt.date(2026, 9, 26).weekday(), 5)
    cand, flag, det = starvation_decision(
        sat_hist, sat_now, 0.2, 0, "2026-09-26 23:00:00")
    check("saturday starvation -> flag (v2.3 anyday)",
          (cand, flag), (True, True))
    # taxonomy sanity
    check("burning state", load_state(85.0, 0), "burning-healthy")
    check("starvation state", load_state(1.9, 0), "idle-starvation")

    # ---- v2.4 legs (O-20260928-1614 sec.1/2/5) ----
    # (h) supply_gap sustained: py<70 + ready>0 over ~30min -> candidate+flag
    hist_gap = [sample(30, 11.6, 1), sample(20, 9.0, 1), sample(10, 11.0, 1)]
    cand, flag, det = supply_gap_decision(
        hist_gap, now, 11.6, 1, ts_ago(0))
    check("v2.4 supply_gap sustained -> flag (15:40 miss-face closed)",
          (cand, flag), (True, True))
    # (h2) short span -> candidate only (SLA/fill window still open)
    cand, flag, _ = supply_gap_decision(
        [sample(10, 11.6, 1)], now, 11.6, 1, ts_ago(0))
    check("v2.4 supply_gap short span -> candidate only",
          (cand, flag), (True, False))
    # (h3) burning -> no candidate (healthy saturation)
    cand, flag, _ = supply_gap_decision(hist_gap, now, 85.0, 1, ts_ago(0))
    check("v2.4 supply_gap burning -> none", (cand, flag), (False, False))
    # (h4) ready==0 falls to starvation family, not gap
    cand, flag, _ = supply_gap_decision(hist, now, 1.9, 0, ts_ago(0))
    check("v2.4 ready==0 -> not gap (starvation owns)", (cand, flag),
          (False, False))
    # (i) ignition SLA: unclaimed past 10min = breach; claimed/fresh = none
    def _ts(min_ago):
        return time.strftime("%Y-%m-%d %H:%M:%S",
                             time.localtime(now - min_ago * 60))
    check("v2.4.1 sla unclaimed 12min -> breach",
          ignition_sla_breaches([("E-X", _ts(12), False)], now), ["E-X"])
    check("v2.4.1 sla claimed -> no breach",
          ignition_sla_breaches([("E-X", _ts(12), True)], now), [])
    check("v2.4.1 sla fresh 30s -> no breach",
          ignition_sla_breaches([("E-X", _ts(0.5), False)], now), [])
    check("v2.4.1 sla 5min unclaimed -> breach (line 60s, r179)",
          ignition_sla_breaches([("E-X", _ts(5), False)], now), ["E-X"])
    check("v2.4.1 sla unreadable pool -> never breach",
          ignition_sla_breaches(None, now), [])
    # (j) supply floor: below 3 while NOT burning = flag condition
    check("v2.4 floor breach recorded (ready 2 < 3)", (2 < SUPPLY_FLOOR_READY),
          True)
    check("v2.4 floor ok at 3", (3 < SUPPLY_FLOOR_READY), False)
    # (k) escalation streak: trailing family run spans from oldest carry
    streak = supply_family_streak_min(
        [{"ts": ts_ago(20), "flags": ["supply_gap"]},
         {"ts": ts_ago(10), "flags": ["supply_gap"]}], ["supply_gap"], now)
    check("v2.4 streak >= 20min from trailing run", streak is not None
          and streak >= 20.0, True)
    check("v2.4 no family flags -> streak None",
          supply_family_streak_min([], ["zombie_process"], now), None)

    # ---- T-134 s4 legs (O-2026-09-30-2355) ----
    # (l) parallel-efficiency aggregation: hermetic temp jsonl, window filter
    #     + weighted effective cores + verdict-class counts
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "cores.jsonl")
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
        rows = [
            {"ts": now_iso, "machine_id": "bm-a", "entry": "A", "shard": "1",
             "wall_s": 30.0, "cpu_s": 300.0, "effective_cores": 10.0,
             "verdict": "multicore_burn"},
            {"ts": now_iso, "machine_id": "bm-a", "entry": "B", "shard": "2",
             "wall_s": 30.0, "cpu_s": 30.0, "effective_cores": 1.0,
             "verdict": "single_core_burn"},
            {"ts": now_iso, "machine_id": "bm-a", "entry": "C", "shard": "3",
             "wall_s": 5.0, "cpu_s": 4.0, "effective_cores": 0.8,
             "verdict": "too_short_to_sample"},
            {"ts": "2026-09-30T00:00:00", "machine_id": "bm-a",
             "entry": "OLD", "shard": "4", "wall_s": 30.0, "cpu_s": 300.0,
             "effective_cores": 10.0, "verdict": "multicore_burn"},
        ]
        with open(p, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
        pe = parallel_efficiency_row(now, samples_path=p)
    check("s4 window filter keeps 2 judged", pe["batches_judged"], 2)
    check("s4 weighted cores 330/60=5.5", pe["effective_cores"], 5.5)
    check("s4 single_core count", pe["single_core_burn"], 1)
    check("s4 multicore count", pe["multicore_burn"], 1)
    check("s4 too_short counted not judged", pe["too_short_to_sample"], 1)
    check("s4 missing file -> unreadable",
          parallel_efficiency_row(
              now, samples_path=os.path.join("Z:\\no", "such.jsonl"))
          .get("readable"), False)

    # ---- r330 leg: fleet_open_tasks claim-lock exclusion (r528 family) --
    import tempfile
    with tempfile.TemporaryDirectory() as tmpd:
        td = os.path.join(tmpd, "tasks")
        os.makedirs(td)
        for tid, st_ in (("T-1", "open"), ("T-2", "done"),
                         ("T-3", "open"), ("T-4", "open")):
            d = {"id": tid, "status": st_}
            if tid == "T-4":
                # mirrors the live T-141 shape: status=open but claimed
                # by another machine -> claim lock, not open work (r528)
                d["claimed_by"] = "bm-b"
            with open(os.path.join(td, tid + ".json"), "w",
                      encoding="utf-8") as f:
                json.dump(d, f)
        check("fleet_open_tasks open+unclaimed only",
              fleet_open_tasks(td), 2)
        with open(os.path.join(td, "bad.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        check("fleet_open_tasks tolerates corrupt",
              fleet_open_tasks(td), 2)

    # ---- r1114 legs: ignitable pool face (dead-owner false green) ----
    _ready = [{"id": "A", "status": "ready", "lane_owner": "bm-b"},
              {"id": "B", "status": "ready", "lane_owner": None},
              {"id": "C", "status": "ready", "lane_owner": "ANY"},
              {"id": "D", "status": "ready", "lane_owner": "bm-a"},
              {"id": "E", "status": "ready", "lane_owner": "bm-c"},
              {"id": "F", "status": "done", "lane_owner": "bm-b"}]
    ig = ignitable_face(_ready, {"bm-b": 1900.0, "bm-c": 5.0}, "bm-a")
    check("r1114 ready_total counts only ready", ig["ready_total"], 5)
    check("r1114 null/ANY/self are ignitable", ig["ready_ignitable"], 3)
    check("r1114 dead owner split out", ig["ready_foreign_silent"], 1)
    check("r1114 live owner stays ignitable-ish (alive bucket)",
          ig["ready_foreign_alive"], 1)
    check("r1114 takeover ids = proven-silent owners only",
          ig["takeover_candidate_ids"], ["A"])
    check("r1114 silent owner age recorded", ig["silent_owners"], {"bm-b": 1900.0})
    ig_unk = ignitable_face(_ready, {"bm-c": 5.0}, "bm-a")
    check("r1114 missing heartbeat = unknown, never ignitable",
          (ig_unk["ready_owner_unknown"], ig_unk["takeover_candidate_ids"]), (1, []))
    check("r1114 unreadable pool -> None (r98)",
          ignitable_face(None, {}, "bm-a"), None)
    check("r1114 all dead-owned = zero ignitable (the live 10-24 shape)",
          ignitable_face([{"id": "X", "status": "ready", "lane_owner": "bm-b"},
                          {"id": "Y", "status": "ready", "lane_owner": "bm-b"}],
                         {"bm-b": 1902.0}, "bm-a")["ready_ignitable"], 0)

    # ---- r1147 legs: a ready entry with no runner is a proposal, not supply ----
    import tempfile as _tf
    with _tf.TemporaryDirectory() as _rd:
        os.makedirs(os.path.join(_rd, "scripts"), exist_ok=True)
        with open(os.path.join(_rd, "scripts", "real_runner.py"), "w",
                  encoding="utf-8") as f:
            f.write("# present\n")
        _mix = [{"id": "P", "status": "ready", "lane_owner": None,
                 "target": "scripts/real_runner.py"},
                {"id": "Q", "status": "ready", "lane_owner": None,
                 "target": "scripts/ghost_runner.py (new runner)"},
                {"id": "R", "status": "ready", "lane_owner": "bm-a",
                 "target": "Tools\\ghost_tool.py"},
                {"id": "S", "status": "ready", "lane_owner": None,
                 "target": "some mode string, no path"}]
        _ig = ignitable_face(_mix, {}, "bm-a", repo_root=_rd)
        check("r1147 ready entry with a missing runner is not ignitable",
              (_ig["ready_ignitable"], _ig["ready_runner_missing"]), (2, 2))
        check("r1147 the two promise-only ids are named, with their paths",
              (_ig["runner_missing_ids"], _ig["runner_missing_paths"].get("Q"),
               _ig["runner_missing_paths"].get("R")),
              (["Q", "R"], "scripts/ghost_runner.py", "Tools/ghost_tool.py"))
        check("r1147 a present runner still counts (the fix must not hide real supply)",
              _ig["ready_ignitable"], 2)
        check("r1147 a target with no path is untouched by the runner check",
              "S" in _ig["runner_missing_ids"], False)
        _all_ghost = ignitable_face([{"id": "G", "status": "ready", "lane_owner": None,
                                     "target": "scripts/ghost_runner.py"}],
                                    {}, "bm-a", repo_root=_rd)
        check("r1147 an all-ghost pool reads zero ignitable (no false floor)",
              (_all_ghost["ready_ignitable"], _all_ghost["ready_runner_missing"]), (0, 1))

    # ---- r1360 legs: launchable != ignitable (shardless rows, broken imports) ----
    with _tf.TemporaryDirectory() as _ld:
        os.makedirs(os.path.join(_ld, "scripts"), exist_ok=True)
        with open(os.path.join(_ld, "scripts", "e999_ok.py"), "w", encoding="utf-8") as f:
            f.write("import e998_present\n")
        with open(os.path.join(_ld, "scripts", "e998_present.py"), "w", encoding="utf-8") as f:
            f.write("# fine\n")
        with open(os.path.join(_ld, "scripts", "e997_broken.py"), "w", encoding="utf-8") as f:
            f.write("import e996_absent_core\n")
        _shard = [{"key": "s0", "status": "open"}]
        _lp = [{"id": "OK", "status": "ready", "lane_owner": None,
                "runner": "scripts/e999_ok.py", "shards": _shard},
               {"id": "NOSHARD", "status": "ready", "lane_owner": None,
                "runner": "scripts/e999_ok.py"},
               {"id": "DELIB", "status": "ready", "lane_owner": None,
                "runner": "scripts/e997_broken.py", "shards": _shard}]
        _l = ignitable_face(_lp, {}, "bm-a", repo_root=_ld)
        check("r1360 owner law unchanged: all three allowed to be taken",
              _l["ready_ignitable"], 3)
        check("r1360 shardless ready row is unclaimable, named",
              (_l["ready_unclaimable"], _l["unclaimable_ids"]), (1, ["NOSHARD"]))
        check("r1360 runner importing a module absent from the tree is named",
              (_l["ready_dep_broken"],
               ([(d["entry"], d["missing_module"]) for d in _l["dep_broken"]])),
              (1, [("DELIB", "e996_absent_core")]))
        check("r1360 launchable counts only rows that can actually start",
              _l["ready_launchable"], 1)
        _all_un = ignitable_face([{"id": "N1", "status": "ready", "lane_owner": None,
                                  "runner": "scripts/e999_ok.py"},
                                 {"id": "N2", "status": "ready", "lane_owner": None,
                                  "runner": "scripts/e999_ok.py"}],
                                 {}, "bm-a", repo_root=_ld)
        check("r1360 the live 10-30 shape: ignitable 2 but launchable 0",
              (_all_un["ready_ignitable"], _all_un["ready_launchable"]), (2, 0))
        # cross-face parity: the launcher's own ghost rule must name the same rows.
        try:
            import importlib.util as _ilu
            _spec = _ilu.spec_from_file_location(
                "_bigmoney_autofill", os.path.join(ROOT, "Tools", "autofill.py"))
            _af = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_af)
            _pool = {"entries": _lp}
            _ghost = sorted(_af.unclaimable_ready_ids(_pool, "bm-a"))
            check("r1360 launcher ghost list == audit unclaimable ids (one rule, two readers)",
                  (_ghost, sorted(_l["unclaimable_ids"])), (["NOSHARD"], ["NOSHARD"]))
        except Exception as _e:  # pragma: no cover - launcher absent is a real skip
            check("r1360 launcher parity leg ran (Tools/autofill.py importable)",
                  "skip:" + type(_e).__name__, "ran")
    # r1181: the supply face must read the claim-by-file truth. Hermetic: the
    # claims directory is redirected into a temp dir, so nothing on disk leaks
    # into the verdict.
    import tempfile
    with tempfile.TemporaryDirectory() as cdir:
        try:
            _pw = _pool_worker()
            _saved_claims = _pw.CLAIMS
        except Exception:  # pragma: no cover
            _pw, _saved_claims = None, None
        if _pw is not None:
            _pw.CLAIMS = cdir
            try:
                def _claim(eid, shard, mins_ago, machine="bm-a", state="running"):
                    d = os.path.join(cdir, eid)
                    os.makedirs(d, exist_ok=True)
                    with open(os.path.join(d, "%s.%s.json" % (shard, machine)),
                              "w", encoding="utf-8") as f:
                        json.dump({"machine_id": machine, "state": state,
                                   "heartbeat": _ts(mins_ago)}, f)

                _ce = [{"id": "LIVE", "status": "ready", "entered_at": _ts(60),
                        "lane_owner": None, "runner": "scripts/e999_ok.py",
                        "shards": [{"key": "live-0of1"}]},
                       {"id": "STALE", "status": "ready", "entered_at": _ts(60),
                        "lane_owner": None, "runner": "scripts/e999_ok.py",
                        "shards": [{"key": "stale-0of1"}]},
                       {"id": "FREE", "status": "ready", "entered_at": _ts(60),
                        "lane_owner": None, "runner": "scripts/e999_ok.py",
                        "shards": [{"key": "free-0of1"}]}]
                _claim("LIVE", "live-0of1", 2)
                _claim("STALE", "stale-0of1", 40)      # > POOL_CLAIM_STALE_MIN
                _claim("FREE", "free-0of1", 3, state="failed")  # fail frees
                _cf = claim_by_file_face(_ce)
                check("r1181 a fresh claim-by-file heartbeat is liveness",
                      (_cf.get("LIVE", {}).get("live"), _cf.get("STALE", {}).get("live")),
                      (True, False))
                check("r1181 a failed claim frees the shard (not accused)",
                      "FREE" in _cf, False)
                _re = pool_ready_entries(_ce, _cf)
                check("r1181 ready entry claimed on the file face reads claimed",
                      [(i, c) for i, _, c in _re], [("LIVE", True),
                                                    ("STALE", False), ("FREE", False)])
                _ig = ignitable_face(_ce, {}, "bm-z", repo_root=_ld, claims=_cf)
                check("r1181 a burning unit is not counted as ignitable supply",
                      (_ig["ready_total"], _ig["ready_ignitable"],
                       _ig["ready_claimed_by_file"], _ig["claimed_by_file_ids"]),
                      (3, 2, 1, ["LIVE"]))
                check("r1181 the claim face publishes its own age",
                      _ig["claimed_by_file_ages_min"], {"LIVE": 2.0})
                check("r1181 stale claim replays as takeable, not silent-owner",
                      _ig["ready_owner_unknown"], 0)
            finally:
                _pw.CLAIMS = _saved_claims
    # absent claims dir = no claim face at all (never accuse from absence)
    with tempfile.TemporaryDirectory() as edir:
        if _pw is not None:
            _saved = _pw.CLAIMS
            _pw.CLAIMS = os.path.join(edir, "nope")
            try:
                check("r1181 absent claims dir reads no claim (not a fault)",
                      claim_by_file_face([{"id": "X", "status": "ready",
                                           "shards": [{"key": "x-0of1"}]}]),
                      {})
            finally:
                _pw.CLAIMS = _saved
    # heartbeat_silence reads a real directory (hermetic temp dir)
    import tempfile
    with tempfile.TemporaryDirectory() as hdir:
        doc = {"machine_id": "bm-z", "last_seen": _ts(30)}
        with open(os.path.join(hdir, "bm-z.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        with open(os.path.join(hdir, "bm-y.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        sil = heartbeat_silence(hdir, now)
        check("r1114 heartbeat silence parsed (30min +/- 1)",
              sil.get("bm-z") is not None and abs(sil["bm-z"] - 30.0) <= 1.0,
              True)
        check("r1114 corrupt heartbeat -> unknown age None",
              sil.get("bm-y", "absent"), None)
        check("r1114 absent dir -> empty map",
              heartbeat_silence(os.path.join(hdir, "nope"), now), {})

    # r1199 supply candidate face: the reader is a thin, fail-open read of a
    # published artifact. It must never invent a verdict from a missing file
    # (an absent face is unknown, not "no work").
    _scd = tempfile.mkdtemp(prefix="audit-sc-")
    _scp = os.path.join(_scd, "supply_candidates.json")
    check("r1199 absent supply face -> None",
          supply_candidates_face(os.path.join(_scd, "nope.json")), None)
    with open(_scp, "w", encoding="utf-8") as f:
        f.write("{broken")
    check("r1199 corrupt supply face -> None", supply_candidates_face(_scp), None)
    with open(_scp, "w", encoding="utf-8") as f:
        json.dump({"verdict": "AGENDA_DEBT", "pool_ready": 0,
                   "tickets_unclaimed": 0, "startable_now": 0,
                   "shortfall": 3, "floor": 3,
                   # r1421 added this pair to the published face; the whitelist
                   # leg was never widened, so it read red from r1421 to r1293
                   # (an aged assertion is still a red -- unnamed keys must be
                   # dropped, not the published ones).
                   "agenda_cause": "calendar", "calendar": {"verdict": "X"},
                   "extra": "dropped"}, f)
    _sc = supply_candidates_face(_scp)
    check("r1199 supply face verdict read", _sc.get("verdict"), "AGENDA_DEBT")
    check("r1199 supply face exposes only the published keys",
          sorted(_sc), ["agenda_cause", "calendar", "capacity",
                        "capacity_sentence", "floor", "pool_ready",
                        "shortfall", "startable_now", "tickets_unclaimed",
                        "verdict"])
    check("r1199/r1421 named extra key is dropped, named published keys survive",
          _sc.get("extra", "absent"), "absent")

    # ---- r1657 legs: the floor flag must carry its cause ----------------
    check("r1657 a green floor says nothing",
          supply_floor_why({"agenda_cause": "calendar"}, False), None)
    check("r1657 unreadable candidate face -> unknown, not 'no topics'",
          (supply_floor_why(None, True) or {}).get("cause"), "unknown")
    _cal_spread = {"agenda_cause": "calendar", "shortfall": 3, "calendar": {
        "candidates": [
            {"candidate": "A", "state": "UNADJUDICABLE_PHASE",
             "undecidable_because": "phase_spread_wider_than_margin"},
            {"candidate": "B", "state": "UNADJUDICABLE_PHASE",
             "undecidable_because": "phase_spread_wider_than_margin"}]}}
    _w = supply_floor_why(_cal_spread, True)
    check("r1657 noise-only refusals -> more years of evidence",
          _w.get("what_would_move_it"), "more years of evidence")
    check("r1657 the sentence names the candidate",
          "A" in (_w.get("sentence") or ""), True)
    check("r1657 both candidates are counted",
          "2 candidate(s) in the calendar reading" in (_w.get("sentence") or ""), True)
    # ---- r1836 legs: every candidate is accounted for, and a column nobody
    # measured is named instead of being read as a pass ------------------
    _cal_mixed = {"agenda_cause": "calendar", "shortfall": 3, "calendar": {
        "candidates": [
            {"candidate": "A", "state": "UNADJUDICABLE_PHASE",
             "undecidable_because": "phase_spread_wider_than_margin"},
            {"candidate": "B", "state": "CONDITIONAL",
             "undecidable_because": None,
             "failing_checks": ["Y4_top2_share"]}]}}
    _wm = supply_floor_why(_cal_mixed, True)
    check("r1836 a judged candidate is not dropped from the arithmetic",
          "1 was judged and none reads ADMIT (B: CONDITIONAL via Y4_top2_share)"
          in (_wm.get("sentence") or ""), True)
    check("r1836 the sentence accounts for all candidates, not just the spread ones",
          "2 candidate(s) in the calendar reading" in (_wm.get("sentence") or ""), True)
    check("r1836 no unchecked clause when every column was measured",
          "nobody measured" in (_wm.get("sentence") or ""), False)
    _cal_unchecked = {"agenda_cause": "calendar", "shortfall": 3, "calendar": {
        "candidates": [
            {"candidate": "B", "state": "ADMIT", "undecidable_because": None,
             "failing_checks": [], "unchecked_checks": ["C1_capacity"]}]}}
    _wu = supply_floor_why(_cal_unchecked, True)
    check("r1836 a column nobody measured is named, not read as a pass",
          "columns nobody measured: B: C1_capacity" in (_wu.get("sentence") or ""), True)
    check("r1836 the unchecked row still carries its own list upward",
          [r["unchecked_checks"] for r in _wu["candidates"]], [["C1_capacity"]])
    _cal_mix = {"agenda_cause": "calendar", "shortfall": 3, "calendar": {
        "candidates": [{"candidate": "A", "state": "UNADJUDICABLE_PHASE",
                        "undecidable_because": "phases_disagree_on_verdict"}]}}
    check("r1657 disagreeing phases -> the phase set has to move",
          supply_floor_why(_cal_mix, True).get("what_would_move_it"), "the phase set")
    # ---- r1837 legs: the reading the merge discarded is printed, and the
    # sentence says whose "none reads ADMIT" it is ----------------------
    _cal_disc = {"agenda_cause": "calendar", "shortfall": 3, "calendar": {
        "candidates": [
            {"candidate": "nobond_base", "state": "UNADJUDICABLE_PHASE",
             "undecidable_because": "phase_spread_wider_than_margin",
             "superseded_words": ["ADMIT [single_phase · results/year.json]"]},
            {"candidate": "plain", "state": "CONDITIONAL",
             "undecidable_because": None, "failing_checks": ["Y4_top2_share"],
             "superseded_words": []}],
        "superseded_admissions": [
            {"candidate": "nobond_base", "reading": "single_phase",
             "receipt": "results/year.json"}]}}
    _wd = supply_floor_why(_cal_disc, True)
    check("r1837 the discarded ADMIT is named in the sentence",
          "readings the merge discarded: nobond_base: ADMIT [single_phase"
          in (_wd.get("sentence") or ""), True)
    check("r1837 the kept-word sentence is still there",
          "1 cannot be judged because the phase spread is wider" in (_wd.get("sentence") or ""),
          True)
    check("r1837 a candidate with nothing discarded adds no clause",
          "plain" in (_wd.get("sentence") or "").split("merge discarded: ", 1)[-1],
          False)
    check("r1837 the discarded readings travel as data, per candidate",
          _wd.get("superseded_words"),
          {"nobond_base": ["ADMIT [single_phase · results/year.json]"]})
    check("r1837 admissions are carried verbatim, not re-decided",
          [a["candidate"] for a in (_wd.get("superseded_admissions") or [])],
          ["nobond_base"])
    check("r1837 a face with no discarded reading says nothing about them",
          "merge discarded" in (supply_floor_why(_cal_mixed, True).get("sentence") or ""),
          False)
    check("r1837 the block still refuses to make it a pass",
          _wd.get("cause"), "calendar")
    check("r1837 'none reads ADMIT' is scoped to the kept readings once a word was dropped",
          "1 was judged and none of the kept readings reads ADMIT"
          in (_wd.get("sentence") or ""), True)
    check("r1837 the unscoped wording is untouched when nothing was dropped",
          "none reads ADMIT (B: CONDITIONAL via Y4_top2_share)"
          in (_wm.get("sentence") or ""), True)
    check("r1657 mechanism cause is not read as a calendar cause",
          supply_floor_why({"agenda_cause": "mechanism"}, True).get("what_would_move_it"),
          None)
    check("r1657 a green floor never carries a cause",
          supply_floor_why(_cal_mix, False), None)

    # ---- r1308 legs: the level under the calendar ------------------------
    _cal_cap = dict(_cal_spread)
    _cal_cap["capacity_sentence"] = "CAP-SENTENCE"
    _wc = supply_floor_why(_cal_cap, True)
    check("r1308 the capacity sentence is carried verbatim",
          _wc.get("capacity_sentence"), "CAP-SENTENCE")
    check("r1308 it is appended, not substituted for the calendar sentence",
          (_wc.get("sentence") or "").endswith("CAP-SENTENCE"), True)
    check("r1308 the calendar sentence still names its candidates",
          "A" in (_wc.get("sentence") or ""), True)
    check("r1308 no capacity sentence -> no capacity key",
          "capacity_sentence" in supply_floor_why(_cal_spread, True), False)

    # ---- r1921 legs: the phase-depth face turns "wait for the phase set" into a
    # measurement. The audit CARRIES the depth receipt's trend word, so the hypothesis
    # sentence cannot be printed over a face that already deepened the set.
    _orig_depth = _depth_trends
    try:
        globals()["_depth_trends"] = lambda: {
            "A": {"trend": "SAMPLING_IS_NOT_THE_LIMIT",
                  "depths": {"5": {"spread_pp": 12.33},
                             "40": {"spread_pp": 117.65, "margin_pp": 9.79}}}}
        _wd = supply_floor_why(_cal_spread, True)
        check("r1921 a measured depth trend replaces the hypothesis",
              (_wd.get("what_would_move_it") or "").startswith("not the phase set"), True)
        check("r1921 both spreads travel with the sentence",
              ((_wd.get("depth_measured") or {}).get("spread_d5_pp"),
               (_wd.get("depth_measured") or {}).get("spread_d40_pp")), (12.33, 117.65))
        globals()["_depth_trends"] = lambda: {
            "A": {"trend": "DEPTH_NARROWS_NOT_ENOUGH",
                  "depths": {"5": {"spread_pp": 20.0},
                             "40": {"spread_pp": 12.0, "margin_pp": 9.0}}}}
        _wn = supply_floor_why(_cal_spread, True)
        check("r1921 a narrowing-but-unfit depth says exactly that",
              (_wn.get("what_would_move_it") or "").startswith("a deeper phase set, but not yet"),
              True)
        globals()["_depth_trends"] = lambda: {}
        _wo = supply_floor_why(_cal_spread, True)
        check("r1921 no depth receipt -> the old hypothesis stands unchanged",
              _wo.get("what_would_move_it"), "more years of evidence")
        check("r1921 no depth receipt -> no depth key",
              "depth_measured" in _wo, False)
    finally:
        globals()["_depth_trends"] = _orig_depth

    # ---- r1928 legs: the cost ladder turns "a sizing lever can buy the gate" into a
    # measurement, and must only speak for the book it priced.
    _orig_ladder = _admit_cost_ladder
    _orig_depth2 = _depth_trends
    try:
        globals()["_admit_cost_ladder"] = lambda: {
            "verdict": "PASS_IS_A_COST_ASSUMPTION", "book_family": "nobond_vt08",
            "evidence_cutoff": "2026-11-20", "n_arms": 4, "survivors_20bp": [],
            "flips": "rebal=10 0.6968 -> 0.7835", "margins": "0.32"}
        _cal_nobond = {"agenda_cause": "calendar", "shortfall": 3, "calendar": {
            "candidates": [{"candidate": "nobond_vt08_adopted", "state": "UNADJUDICABLE_PHASE",
                            "undecidable_because": "phase_spread_wider_than_margin"}]}}
        _wl = supply_floor_why(_cal_nobond, True)
        check("r1928 a measured cost ladder is appended to the hypothesis",
              "not a sizing lever either" in (_wl.get("what_would_move_it") or ""), True)
        check("r1928 the ladder's own numbers travel",
              (_wl.get("cost_ladder_measured") or {}).get("margins"), "0.32")
        _wother = supply_floor_why(_cal_spread, True)     # candidates are named A/B
        check("r1928 a ladder about another book does not speak for this one",
              "not a sizing lever" in (_wother.get("what_would_move_it") or ""), False)
        globals()["_depth_trends"] = lambda: {
            "nobond_vt08_adopted": {"trend": "SAMPLING_IS_NOT_THE_LIMIT",
                                    "depths": {"5": {"spread_pp": 12.33},
                                               "40": {"spread_pp": 117.65, "margin_pp": 9.79}}}}
        _wboth = supply_floor_why(_cal_nobond, True)
        check("r1928 the depth word keeps its opening and the ladder is appended",
              ((_wboth.get("what_would_move_it") or "").startswith("not the phase set")
               and "not a sizing lever" in (_wboth.get("what_would_move_it") or "")), True)
    finally:
        globals()["_admit_cost_ladder"] = _orig_ladder
        globals()["_depth_trends"] = _orig_depth2

    # ---- r2550 legs: "the phases disagree, so wait for the phase set" was the last
    # door on the calendar list; the elected-ruler receipt re-read the same books on the
    # ruler the admission election chose. The audit CARRIES that word, and only when the
    # receipt's own counts say every phase refused (a verdict word over uncounted
    # phases does not speak here).
    _orig_stab = _phase_stability
    _orig_depth3 = _depth_trends
    _stab_meta = {"books": {"A": {"verdict": "REFUSAL_IS_PHASE_STABLE",
                                  "printed_reason_verdict": "REFUSAL_IS_PHASE_LUCK",
                                  "phases": 5, "refuse_n": 5, "admit_n": 0,
                                  "degenerate_n": 0}},
                  "receipt": "results/etf_book_elected_ruler_phases.json",
                  "ruler": "years_for_half", "line": 3,
                  "printed_reason_ruler": "net_top2_share"}
    try:
        globals()["_depth_trends"] = lambda: {}
        globals()["_phase_stability"] = lambda: _stab_meta
        _wstab = supply_floor_why(_cal_mix, True)      # A: phases disagree
        check("r2550 a stable refusal replaces 'the phase set'",
              (_wstab.get("what_would_move_it") or "").startswith("not the phase set either"),
              True)
        check("r2550 the receipt's own counts travel with the clause",
              [((_wstab.get("phase_stability_measured") or {}).get("books") or [{}])[0]
               .get("refuse_n"),
               ((_wstab.get("phase_stability_measured") or {}).get("books") or [{}])[0]
               .get("phases")], [5, 5])
        check("r2550 both rulers are named, so a reader can tell them apart",
              ((_wstab.get("phase_stability_measured") or {}).get("ruler"),
               (_wstab.get("phase_stability_measured") or {}).get("printed_reason_ruler")),
              ("years_for_half", "net_top2_share"))
        check("r2550 the side-mixed printed ruler is named in the same sentence",
              "phase-luck reading belongs to the printed net_top2_share"
              in (_wstab.get("what_would_move_it") or ""), True)
        check("r2550 the machine sentence carries the stability block",
              "phase stability on the elected ruler" in (_wstab.get("sentence") or ""), True)
        # negative control: the word alone is not a measurement
        globals()["_phase_stability"] = lambda: {
            "books": {"A": {"verdict": "REFUSAL_IS_PHASE_STABLE",
                            "printed_reason_verdict": "REFUSAL_IS_PHASE_STABLE",
                            "phases": 5, "refuse_n": 3, "admit_n": 0}},
            "ruler": "years_for_half", "line": 3,
            "printed_reason_ruler": "net_top2_share",
            "receipt": "x"}
        _wpart = supply_floor_why(_cal_mix, True)
        check("r2550 a verdict word over uncounted phases does not move the sentence",
              _wpart.get("what_would_move_it"), "the phase set")
        check("r2550 ...but the reading still travels as data",
              ((_wpart.get("phase_stability_measured") or {}).get("books") or [{}])[0]
              .get("refuse_n"), 3)
        # a book the receipt does not cover must not be spoken for
        globals()["_phase_stability"] = lambda: _stab_meta
        _wother2 = supply_floor_why(_cal_spread, True)   # candidates are A/B -> covered
        check("r2550 a covered book speaks, an uncovered one is not invented",
              ("phase_stability_measured" in supply_floor_why(
                  {"agenda_cause": "calendar", "shortfall": 1, "calendar": {
                      "candidates": [{"candidate": "Z", "state": "UNADJUDICABLE_PHASE",
                                      "undecidable_because": "phases_disagree_on_verdict"}]}},
                  True)), False)
        # when the depth receipt already closed the door, stability confirms rather than
        # printing a second negation
        globals()["_depth_trends"] = lambda: {
            "A": {"trend": "SAMPLING_IS_NOT_THE_LIMIT",
                  "depths": {"5": {"spread_pp": 12.33},
                             "40": {"spread_pp": 117.65, "margin_pp": 9.79}}}}
        _wconf = supply_floor_why(_cal_mix, True)
        _ww = _wconf.get("what_would_move_it") or ""
        check("r2550 with a depth word already closing it, stability confirms",
              ("not the phase set" in _ww) and ("says the same on every phase" in _ww)
              and (_ww.count("not the phase set") == 1), True)
        globals()["_phase_stability"] = lambda: {}
        globals()["_depth_trends"] = lambda: {}
        _wnone = supply_floor_why(_cal_mix, True)
        check("r2550 no receipt -> the old hypothesis stands and no key is added",
              (_wnone.get("what_would_move_it"), "phase_stability_measured" in _wnone),
              ("the phase set", False))
        check("r2550 an unreadable receipt is not an error",
              supply_floor_why(_cal_mix, False), None)
    finally:
        globals()["_phase_stability"] = _orig_stab
        globals()["_depth_trends"] = _orig_depth3

    n_pass = sum(1 for _, ok, _, _ in cases if ok)
    print(f"compute_audit selftest: {n_pass}/{len(cases)} PASS")
    for name, ok, got, want in cases:
        if not ok:
            print(f"  FAIL {name}: got={got} want={want}")
    return 0 if n_pass == len(cases) else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(_selftest())
    sys.exit(main())
