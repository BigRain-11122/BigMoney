# -*- coding: utf-8 -*-
"""Daily battle report -- T-75 (O-20260926-0940): ONE page + JSON twin, five faces + token line.

Faces (aggregation ONLY, zero new metrics/judgments invented; missing faces get honest labels):
  (a) COMBAT: paper-account scoreboard across families (6 in-register traders via
      results/paper_export/latest.json; AGGR-* via results/aggr_paper/*_paper.json;
      ALLOC-* via results/alloc_paper/*.json; CN-* when live) + market-clock current call
      (results/market_clock/call_latest.json) + guard face (per-trader regime_guard).
  (a2) CEO LIVE (T-105 v1.3): embedded live-usage section -- reads today's
      docs/live_usage/LIVE-<day>.json twin (sibling ceo_live_usage.py leg),
      renders state/rung/cap/heat/clock row + direct link; missing twin = honest label.
  (b) R&D: 24h throughput (commits, verdict/result JSONs landed, research digests, prereg files)
      + in-flight batch watermark (results/watermark.jsonl tail, local file) + compute audit
      latest (results/compute_audit.json).
  (c) DECISION: tail of firm/DECISIONS.md (canon T-75).
  (d) TOMORROW: fleet/tasks tickets status open|claimed with owner line.
  (e) ENGINE-WAVE (r594 bm-b, J10 line): perpetual N1 candidate-production
      chain face -- chain head / merged-pool K / recent waves / seat state,
      SINGLE-SOURCE reuse of monitor.build_status._engine_wave_state()
      (r593 law: N1_BANDS registry + shard products + finalize ledger +
      seat MSGs; honest degrade, never fabricated, zero re-derivation).
  token line (T-77 slice-d): results/token_usage.json local/api estimates.

Output: docs/daily_report/REPORT-YYYYMMDD.md + REPORT-YYYYMMDD.json (today by wall clock;
same-day rerun regenerates in place, other days never touched -- append-only across days).
Idempotent per day EXCEPT generated_at audit field.

Usage:
  python scripts/daily_report.py run        # generate/refresh today's report
  python scripts/daily_report.py selftest   # hermetic offline self-check

Exit codes: 0 = written/selftest pass; 2 = mechanism failure (honest, report as-is).
"""
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "docs", "daily_report")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import merge_lane_views as lane_views
# r1580: the report's 十二 prints the EXECUTABLE sheet while the CEO page's ⑥
# prints the forward LEDGER -- two books, one name.  Both faces now quote the
# same identity implementation instead of each describing its own book.
import etf_book_identity as book_identity
from etf_book_ceo_page import day_word


def _lane_view(face):
    """A-family lane-merged view (D-20260928-03 batch-1 consumer switch):
    deterministic union of per-machine lane files + the legacy shared file
    (conflict-resolver laws on the read side, scripts/merge_lane_views.py).
    No sources at all = {} (honest not-yet); identity contradictions fail
    closed (r98)."""
    sources = lane_views.load_sources(face)
    if not sources:
        return {}
    merged, _notes = lane_views.merge_face(face, sources)
    return merged


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


# ---------------------------------------------------------------- combat face
def _combat_face():
    px = _read_json(os.path.join(ROOT, "results", "paper_export", "latest.json")) or {}
    traders = []
    for t in px.get("traders", []):
        traders.append({
            "trader": t.get("trader"),
            "capital_cny": t.get("capital_cny"),
            "positions": t.get("positions_count"),
            "dd": (t.get("metrics") or {}).get("current_dd"),
            "guard": t.get("regime_guard"),
        })
    fams = []
    for f in sorted(glob.glob(os.path.join(ROOT, "results", "aggr_paper", "*_paper.json"))):
        d = _read_json(f) or {}
        eq = d.get("equity_cny") or (d.get("marks") or {}).get("equity_cny")
        fams.append({"family": "AGGR", "account": d.get("account") or os.path.basename(f),
                     "equity_cny": eq, "state_label": d.get("status") or d.get("guard")})
    for f in sorted(glob.glob(os.path.join(ROOT, "results", "alloc_paper", "ALLOC-*.json"))):
        d = _read_json(f) or {}
        eq = d.get("equity_cny") or (d.get("marks") or {}).get("equity_cny")
        fams.append({"family": "ALLOC", "account": d.get("account") or os.path.basename(f),
                     "equity_cny": eq, "state_label": d.get("status") or d.get("mode")})
    clock = _read_json(os.path.join(ROOT, "results", "market_clock", "call_latest.json")) or {}
    return {
        "paper_summary": px.get("summary"),
        "traders": traders,
        "account_families": fams,
        "market_clock": {k: clock.get(k) for k in
                         ("asof", "clock_cell", "position_cap_ladder", "active_sleeves")},
        "marks_asof": px.get("export_date") or px.get("evidence_cutoff"),
    }


# ---------------------------------------------------------------- R&D face
FLAG_CN = {
    "pool_starvation": "池饿",
    "supply_floor": "供给地板",
    "gpu_unauthorized": "GPU 越权",
    "zombies": "僵尸进程",
    "single_core_hog": "单核独占",
    "parallel_efficiency_low": "并行效率低",
}


def audit_sentence(block):
    """The compute audit in Chinese prose -- flags by name, never the raw JSON.

    r1594: this line used to inline a 160-char JSON dump on a Chinese page, so the
    prose census read it as new English text (r1582) and a reader got keys instead
    of a verdict. Numbers stay derived; only the words are local.
    """
    if not block:
        return "未读到"
    flags = [FLAG_CN.get(f, f) for f in (block.get("flags") or [])]
    head = "%s 采样 · 本方 py %s%%" % (str(block.get("ts") or "--")[11:16],
                                    block.get("py_cpu_pct"))
    if flags:
        return "%s · 旗 %d 条（%s）" % (head, len(flags),
                                    "、".join(str(f) for f in flags))
    return "%s · 无旗" % head


def _rd_face(now):
    cutoff = now - timedelta(hours=24)
    since = cutoff.strftime("%Y-%m-%d %H:%M:%S")
    try:
        n_commits = int(subprocess.run(
            ["git", "log", "--since=" + since, "--oneline"], capture_output=True, text=True,
            cwd=ROOT, encoding="utf-8", errors="replace").stdout.count("\n"))
    except Exception:
        n_commits = None
    def _mtime_recent(pat):
        return [f for f in glob.glob(pat)
                if os.path.getmtime(f) >= cutoff.timestamp()]
    verdicts = _mtime_recent(os.path.join(ROOT, "results", "*.json"))
    digests = _mtime_recent(os.path.join(ROOT, "research", "digests", "*.md"))
    preregs = _mtime_recent(os.path.join(ROOT, "research", "*.md"))
    audit = _lane_view("compute_audit") or {}
    latest_audit = audit.get("latest") or {}
    wm = None
    try:
        with open(os.path.join(ROOT, "results", "watermark.jsonl"), encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
        if lines:
            wm = json.loads(lines[-1])
    except Exception:
        pass
    pool = _lane_view("runnable_pool") or {}
    return {
        "commits_24h": n_commits,
        "result_jsons_landed_24h": len(verdicts),
        "digests_landed_24h": len(digests),
        "prereg_md_touched_24h": len(preregs),
        "compute_audit_latest": {k: latest_audit.get(k) for k in
                                 ("ts", "cpu_pct", "py_cpu_pct", "flags", "verdict")
                                 if k in latest_audit} or latest_audit and {"keys": list(latest_audit)[:8]},
        "watermark_verdict": (wm or {}).get("verdict"),
        "pool_keys_n": len(pool) if isinstance(pool, dict) else None,
        "batch_in_flight": (wm or {}).get("local_batch_running"),
    }


# ---------------------------------------------------------------- decision + queue faces
def _decision_face(n=6):
    p = os.path.join(ROOT, "firm", "DECISIONS.md")
    try:
        lines = open(p, encoding="utf-8").read().splitlines()
    except Exception:
        return ["DECISIONS.md missing (honest label)"]
    return [ln for ln in lines if ln.startswith("- 2026")][-n:]


def _queue_face():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "fleet", "tasks", "T-*.json"))):
        d = _read_json(f)
        if not d or d.get("status") not in ("open", "claimed", "in_progress"):
            continue
        out.append({"id": d.get("id"), "status": d.get("status"),
                    "type": d.get("type"), "immediate": bool(d.get("immediate")),
                    "owner": (d.get("claimed_by") or "")[:40]})
    return out


def _token_face():
    t = _read_json(os.path.join(ROOT, "results", "token_usage.json")) or {}
    return {k: t.get(k) for k in
            ("total_state_tokens_est", "total_report_tokens_est", "delta_vs_prev", "method")}


# ---------------------------------------------------------------- live face (T-105)
def _live_face(day):
    """CEO live-usage embedded section (T-105 v1.3 wiring): reads today's
    docs/live_usage/LIVE-<day>.json twin (same-day, produced by the sibling
    ceo_live_usage.py leg in the same S6 chain).  Aggregation-only linkout;
    missing twin -> honest label, never fabricated."""
    d = _read_json(os.path.join(ROOT, "docs", "live_usage",
                                f"LIVE-{day}.json"))
    if not d:
        return {"status": "missing",
                "note": "LIVE-{}.json 未生成（ceo_live_usage.py 腿未跑或"
                        "机制故障）——如实标注，禁编数".format(day)}
    m = d.get("market") or {}
    ldr = d.get("ladder") or {}
    return {
        "status": "ok",
        "day": d.get("day"),
        "state": m.get("state"),
        "rung": ldr.get("current_state"),
        "cap": ldr.get("current_cap"),
        "heat": m.get("heat"),
        "clock_cell": m.get("clock_cell"),
        "members": len(d.get("members") or []),
        "md_link": f"../live_usage/LIVE-{day}.md",
    }


# ---------------------------------------------------- utilization face (T-107)
def _own_samples(hist, mid):
    """Rows of a lane history that are attributable to `mid`.

    The lane file is written as "the shared history plus this machine's one
    row" (config.lane_io.write_lane), so its history also holds samples other
    machines took. Printing that history as this machine's series quotes
    another machine's reading under its name (r1293 live case: bm-c's 12-row
    tail carried 11 rows taken by bm-a). A row belongs to this machine only
    when the row says so; an unsigned row belongs to nobody and is counted,
    never handed back as this machine's reading (r1290 / r98 family).

    Returns (own_rows, unsigned_n)."""
    own, unsigned = [], 0
    for s in hist or []:
        m = s.get("machine")
        if not m:
            unsigned += 1
        elif m == mid:
            own.append(s)
    return own, unsigned


def _utilization_face(now):
    """O-20260928-1614 sec.6 CEO-visible utilization section (T-107 face,
    SATURATION_DESIGN D6 baseline): per-machine py series + supply-floor
    compliance + ignition-SLA violation counts + latest audit verdict,
    aggregated from the per-machine compute_audit lane files (D-03(1)
    machine-suffixed lanes, single-writer per machine). Aggregation only,
    zero new metrics; missing samples = honest labels. Fill-ladder ledger
    direction = T-107/T-108 pending slices, never fabricated.

    r1293: every row is attributed by its own machine stamp before it is
    printed (see _own_samples); a machine with no attributable reading says
    so instead of inheriting the neighbouring series."""
    machines = {}
    for mid in ("bm-a", "bm-b", "bm-c"):
        d = _read_json(os.path.join(ROOT, "results",
                                    f"compute_audit.{mid}.json"))
        hist_all = (d or {}).get("history") or []
        hist, unsigned_n = _own_samples(hist_all, mid)
        latest = (d or {}).get("latest") or (hist[-1] if hist else {})
        series = [(str(s.get("ts", ""))[11:16], s.get("py_cpu_pct"))
                  for s in hist[-12:] if s.get("ts")]
        today = now.strftime("%Y-%m-%d")
        th = [s for s in hist if str(s.get("ts", "")).startswith(today)]
        floor_ok = sum(1 for s in th
                       if (s.get("supply_floor") or {}).get("breach") is False)
        sla_n = sum(1 for s in th if "ignition_sla" in (s.get("flags") or []))
        gap_n = sum(1 for s in th if "supply_gap" in (s.get("flags") or []))
        machines[mid] = {
            "latest_ts": latest.get("ts"),
            "py_pct": latest.get("py_cpu_pct"),
            "cpu_pct": latest.get("cpu_total_pct"),
            "ready": latest.get("pool_ready_count"),
            "streak_min": latest.get("supply_family_streak_min"),
            "verdict": latest.get("verdict"),
            "py_series_tail": series,
            "today_samples": len(th),
            "today_floor_ok": floor_ok,
            "today_sla_flags": sla_n,
            "today_supply_gap_flags": gap_n,
            # r1293: how many rows of this lane are provably this machine's,
            # and how many carry no machine stamp at all (never counted as its).
            "own_samples": len(hist),
            "unattributed_samples": unsigned_n,
            "latest_attributed": latest.get("machine") == mid,
            "lane_machine": (d or {}).get("lane_machine"),
            # r1657: the floor flag has been red for 12.3 days and the page
            # printed only the numbers. Carry the cause the audit now publishes
            # (ready/floor/breach + why) so the CEO-visible row says what the
            # red means and whether waiting can heal it.
            "supply_why": (latest.get("supply_floor") or {}).get("why"),
        }
    return {"machines": machines,
            "fill_ledger": "T-107 slice-2 / T-108 D4 (catalog generator) "
                           "pending -- honest label",
            "canon": "O-20260928-1614 sec.6 + O-20260928-1630 D6 "
                     "(two-pool sovereignty face merges when D7 lands)"}


# ------------------------------------------------- core-spread face (T-134 s4)
def _core_spread_face(day):
    """T-134 s4 (CEO order O-2026-09-30-2355) three-machine core-spread +
    parallel-efficiency comparison row: per-machine judged batches,
    weighted effective cores (core-seconds / wall-seconds), single-core
    red-flag counts -- aggregated from results/pool_core_samples.jsonl
    rows dated <day> (    law-2 launch sampler, Tools/core_sampler.py; rows
    propagate per machine via git).  Aggregation only; machines without
    samples today get honest zero rows, never fabricated.
    r503 merge (T-134 s4 follow-up, r502 next-pointer): each machine's
    latest per-machine compute_audit lane (results/compute_audit.<mid>.json
    -> latest.parallel_efficiency, 60-min trailing window, readable flag)
    is joined as audit_window -- so a zero-sample machine renders its
    sampler-health state (zero launches vs unreadable sampler) instead of
    a bare N/A that reads like a data gap."""
    per = {mid: {"batches_judged": 0, "core_seconds": 0.0, "wall_seconds": 0.0,
                 "effective_cores": None, "single_core_burn": 0,
                 "multicore_burn": 0, "too_short": 0, "last_ts": None,
                 "batches": []}
           for mid in ("bm-a", "bm-b", "bm-c")}
    path = os.path.join(ROOT, "results", "pool_core_samples.jsonl")
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception:
        return {"day": day, "machines": per,
                "note": "pool_core_samples.jsonl 未读出——如实标注，禁编数"}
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
        if not str(r.get("ts", "")).startswith(day):
            continue
        mid = r.get("machine_id")
        if mid not in per:
            continue
        d = per[mid]
        d["last_ts"] = str(r.get("ts"))
        v = r.get("verdict")
        if v == "too_short_to_sample":
            d["too_short"] += 1
            continue
        if v in ("multicore_burn", "single_core_burn"):
            d["batches_judged"] += 1
            d[v] += 1
            d["core_seconds"] += float(r.get("cpu_s") or 0.0)
            d["wall_seconds"] += float(r.get("wall_s") or 0.0)
            d["batches"].append({
                "entry": r.get("entry"), "shard": r.get("shard"),
                "core_s": round(float(r.get("cpu_s") or 0.0), 1),
                "ts": str(r.get("ts")), "verdict": v})
    for d in per.values():
        d["core_hours"] = round(d["core_seconds"] / 3600.0, 3)
        if d["wall_seconds"] > 0:
            d["effective_cores"] = round(d["core_seconds"] / d["wall_seconds"], 2)
        d["core_seconds"] = round(d["core_seconds"], 1)
        d["wall_seconds"] = round(d["wall_seconds"], 1)
    # O-20261102-2015 §2 acceptance: every CPU-hour line must be traceable to
    # a file. The sampler row carries the pool entry id; the pool carries the
    # deliverable path. Missing on either side prints an honest reason -- never
    # an empty string that reads as "nothing to show".
    deliverable = {}
    pool = _read_json(os.path.join(ROOT, "results", "runnable_pool.json")) or {}
    for e in pool.get("entries") or []:
        if isinstance(e, dict) and e.get("id"):
            deliverable[str(e["id"])] = e.get("deliverable")
    fleet = {"core_hours": 0.0, "batches_judged": 0}
    for mid, d in per.items():
        for b in d["batches"]:
            path = deliverable.get(str(b.get("entry")))
            b["deliverable"] = path
            b["deliverable_exists"] = (
                bool(path) and os.path.exists(os.path.join(ROOT, str(path)))
                if path else None)
            b["core_hours"] = round(b["core_s"] / 3600.0, 3)
        fleet["core_hours"] = round(fleet["core_hours"] + d["core_hours"], 3)
        fleet["batches_judged"] += d["batches_judged"]
    # trailing 7-day rollup on the same rows face, so a reader opening the
    # report minutes after midnight sees a week rather than an empty day.
    try:
        since = (datetime.strptime(day, "%Y-%m-%d")
                 - timedelta(days=6)).strftime("%Y-%m-%d")
    except Exception:
        since = day
    week = {"since": since, "until": day, "core_hours": 0.0, "batches": 0,
            "traced": 0, "unresolved": 0}
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if not isinstance(r, dict):
            continue
        ts = str(r.get("ts", ""))
        if not (since <= ts[:10] <= day):
            continue
        if r.get("verdict") not in ("multicore_burn", "single_core_burn"):
            continue
        week["batches"] += 1
        week["core_hours"] += float(r.get("cpu_s") or 0.0) / 3600.0
        p = deliverable.get(str(r.get("entry")))
        if p:
            week["traced"] += 1
        else:
            week["unresolved"] += 1
    week["core_hours"] = round(week["core_hours"], 3)
    fleet["week"] = week
    for mid, d in per.items():
        aud = _read_json(os.path.join(ROOT, "results",
                                      f"compute_audit.{mid}.json")) or {}
        latest_aud = aud.get("latest") or {}
        pe = latest_aud.get("parallel_efficiency") or {}
        d["audit_window"] = {
            "readable": pe.get("readable"),
            "window_min": pe.get("window_min"),
            "audit_batches": pe.get("batches_judged"),
            "audit_ts": latest_aud.get("ts"),
        }
    return {"day": day, "machines": per, "fleet": fleet,
            "canon": "T-134 s4 (O-2026-09-30-2355) -- law-2 sampler rows "
                     "results/pool_core_samples.jsonl + per-machine "
                     "compute_audit parallel_efficiency window merge (r503); "
                     "core-hours + per-batch file trace joined from "
                     "results/runnable_pool.json (O-20261102-2015 §2)"}


# --------------------------------------- PnL attribution face (A2 / G4)
def _series_tail_delta(series):
    """Day-over-day tail delta from an account's own daily series.
    Aggregation only (zero new judgments): accepts dict mark rows
    ({date, equity_cny[, daily_ret]}) or [date, nav] pairs; honest degrade
    (no_data / first_day) when the series cannot yield a delta."""
    rows = []
    last_dict = None
    for r in series or []:
        if isinstance(r, dict):
            d, v = r.get("date"), r.get("equity_cny")
            if d is not None and v is not None:
                rows.append((str(d), float(v)))
                last_dict = r
        elif isinstance(r, (list, tuple)) and len(r) >= 2:
            d, v = r[0], r[1]
            if d is not None and v is not None:
                rows.append((str(d), float(v)))
    if not rows:
        return {"status": "no_data"}
    asof, eq = rows[-1]
    if len(rows) < 2:
        return {"status": "first_day", "asof": asof, "prior": None,
                "day_pnl_cny": None, "day_ret": None,
                "equity_cny": round(eq, 2)}
    pasof, peq = rows[-2]
    day_ret = None
    if isinstance(last_dict, dict) and last_dict.get("daily_ret") is not None:
        day_ret = last_dict.get("daily_ret")
    elif peq:
        day_ret = eq / peq - 1.0
    return {"status": "ok", "asof": asof, "prior": pasof,
            "day_pnl_cny": round(eq - peq, 2),
            "day_ret": (round(float(day_ret), 6)
                        if day_ret is not None else None),
            "equity_cny": round(eq, 2)}


def _top_position(t):
    """Top |unrealized PnL| open position (existing cumulative face,
    since-entry -- explicitly NOT a daily figure)."""
    best = None
    for p in t.get("open_positions") or []:
        u = p.get("unrealized_pnl_cny")
        if u is None:
            continue
        if best is None or abs(float(u)) > abs(float(best[1])):
            best = (p.get("symbol"), float(u))
    if best is None:
        return None
    return {"symbol": best[0], "unrealized_pnl_cny": round(best[1], 2)}


_P6_STATUS_LABEL = {"first_day": "首日无前值", "no_data": "缺数据",
                    "no_prior_export": "前值 export 件缺", "no_equity": "权益面缺"}


def _paper6_attribution():
    """Six in-register paper traders (one trader = one leg): day-over-day
    equity delta from the dated export chain results/paper_export/export-*
    .json (T-35 d3 daily twins); honest degrade when the chain is absent."""
    files = sorted(glob.glob(os.path.join(
        ROOT, "results", "paper_export", "export-*.json")))
    if not files:
        d = _read_json(os.path.join(
            ROOT, "results", "paper_export", "latest.json")) or {}
        rows = [{"trader": t.get("trader"),
                 "equity_cny": ((t.get("capital_cny") or {}).get("equity")),
                 "day_pnl_cny": None, "day_ret": None, "status": "no_prior_export",
                 "top_position": _top_position(t)}
                for t in d.get("traders", [])]
        return {"rows": rows, "asof": d.get("export_date") or d.get("evidence_cutoff"),
                "prior": None, "family_day_pnl_cny": None,
                "note": "无逐日 export 件——前值面缺，如实标注"}
    latest = _read_json(files[-1]) or {}
    prior = _read_json(files[-2]) if len(files) >= 2 else None
    prior_eq = {}
    if prior:
        for t in prior.get("traders", []):
            prior_eq[t.get("trader")] = (t.get("capital_cny") or {}).get("equity")
    asof = latest.get("export_date") or os.path.basename(files[-1])[7:-5]
    rows, total = [], 0.0
    for t in latest.get("traders", []):
        name = t.get("trader")
        eq = (t.get("capital_cny") or {}).get("equity")
        pe = prior_eq.get(name)
        if eq is None:
            rows.append({"trader": name, "status": "no_equity",
                         "status_label": _P6_STATUS_LABEL["no_equity"]})
            continue
        if pe is None:
            rows.append({"trader": name, "equity_cny": round(float(eq), 2),
                         "day_pnl_cny": None, "day_ret": None,
                         "status": "no_prior_export",
                         "status_label": _P6_STATUS_LABEL["no_prior_export"],
                         "top_position": _top_position(t)})
            continue
        pnl = float(eq) - float(pe)
        total += pnl
        rows.append({"trader": name, "equity_cny": round(float(eq), 2),
                     "day_pnl_cny": round(pnl, 2),
                     "day_ret": (round(float(eq) / float(pe) - 1.0, 6)
                                 if pe else None),
                     "status": "ok", "top_position": _top_position(t)})
    return {"rows": rows, "asof": str(asof),
            "prior": (prior or {}).get("export_date"),
            "family_day_pnl_cny": (round(total, 2) if prior else None)}


def _marks_family(pattern, family, label):
    """One account = one leg: per-account day delta from each account file's
    own marks/nav series; SYSV1 rows additionally carry the frozen route
    weight face (rev_osc/trend/lowvol/cash) + state from the last mark."""
    rows, total, asof, missing = [], 0.0, None, 0
    for f in sorted(glob.glob(pattern)):
        d = _read_json(f) or {}
        account = d.get("account") or os.path.basename(f)
        series = d.get("marks")
        if series is None:
            series = d.get("nav_series")
        info = _series_tail_delta(series)
        info["account"] = account
        if family == "SYSV1":
            last = None
            for r in (d.get("marks") or []):
                if isinstance(r, dict):
                    last = r
            if last:
                info["state"] = last.get("state")
                info["route"] = last.get("route")
                info["w_eff"] = last.get("w_eff")
                info["pure_sleeve"] = bool(
                    last.get("ret") is not None
                    and last.get("series") is not None
                    and abs(float(last.get("ret")) - float(last.get("series"))) < 1e-12)
        if info.get("status") != "ok":
            missing += 1
        else:
            total += info["day_pnl_cny"]
            if asof is None or str(info.get("asof")) > asof:
                asof = str(info.get("asof"))
        rows.append(info)
    return {"family": family, "label": label, "n": len(rows), "rows": rows,
            "asof": asof, "family_day_pnl_cny": (round(total, 2)
                                                 if any(r.get("status") == "ok"
                                                        for r in rows) else None),
            "missing_n": missing}


def _attribution_face(now):
    """G4 daily PnL attribution ledger (AUTOMATION-LINE-PLAN-v1 batch A2):
    which leg made/lost money today. Aggregation only -- day-over-day deltas
    come from each face's own series (paper-6 export chain, AGGR/GRID/SYSV1
    marks, ALLOC nav_series); missing data gets honest labels, never
    fabricated. Marks asof is data-driven (pre-15:30 = prior trading day)."""
    p6 = _paper6_attribution()
    families = [
        _marks_family(os.path.join(ROOT, "results", "aggr_paper", "*_paper.json"),
                      "AGGR", "进攻族"),
        _marks_family(os.path.join(ROOT, "results", "alloc_paper", "ALLOC-*.json"),
                      "ALLOC", "配置族"),
        _marks_family(os.path.join(ROOT, "results", "grid_paper", "*.json"),
                      "GRID", "网格族"),
        _marks_family(os.path.join(ROOT, "results", "system_v1_paper", "*_paper.json"),
                      "SYSV1", "路由族"),
    ]
    grand, n_ok, n_missing = 0.0, 0, 0
    if p6.get("family_day_pnl_cny") is not None:
        grand += p6["family_day_pnl_cny"]
    n_ok += sum(1 for r in p6.get("rows", []) if r.get("status") == "ok")
    n_missing += sum(1 for r in p6.get("rows", []) if r.get("status") != "ok")
    asof = p6.get("asof")
    for fam in families:
        if fam.get("family_day_pnl_cny") is not None:
            grand += fam["family_day_pnl_cny"]
        n_ok += sum(1 for r in fam.get("rows", []) if r.get("status") == "ok")
        n_missing += fam.get("missing_n") or 0
        if fam.get("asof") and (asof is None or str(fam["asof"]) > str(asof)):
            asof = fam["asof"]
    today = now.strftime("%Y-%m-%d")
    return {
        "status": "ok" if (p6.get("rows") or any(f.get("rows") for f in families)) else "no_data",
        "asof": asof, "report_day": today,
        "asof_note": (None if asof == today else
                      "面板 marks asof=%s（当日 bar 未出=前交易日口径，如实标注）" % asof),
        "paper6": p6,
        "families": families,
        "grand_day_pnl_cny": round(grand, 2),
        "accounts_attributed": n_ok,
        "accounts_missing": n_missing,
        "method_note": "日对日差分=各面自带序列尾两行/六员逐日 export 链（聚合面零新判据）",
        "leg_note": "六员=一员一腿；AGGR/ALLOC/GRID=一账户一腿；SYSV1=route 腿权重面"
                    "（rev_osc/trend/lowvol/cash·逐腿收益序列未单列=如实标注）；"
                    "持仓浮盈 top=自入场累计（非当日）",
        "canon": "research/AUTOMATION-LINE-PLAN-v1.md batch A2 (G4) · "
                 "acceptance V2: REPORT 归因节连续 ≥5 交易日（缺数据如实标注合法）",
    }


# ------------------------------------------------ engine-wave face (r594 bm-b)
def _engine_wave_face():
    """Perpetual N1 engine-wave chain face (J10 line, r594 bm-b): the main
    candidate production line wired into the CEO daily report.  SINGLE
    SOURCE reuse -- monitor.build_status._engine_wave_state() (r593): the
    derivation reads only N1_BANDS registry + shard products + finalize
    ledger + seat MSGs.  Missing sources degrade to honest labels."""
    try:
        from monitor.build_status import _engine_wave_state
        st = _engine_wave_state()
    except Exception:
        return {"present": False,
                "note": "常青波链面派生不可用（monitor.build_status 导入失败）"
                        "——如实标注，禁编数"}
    return st


# ------------------------------------- stage x style matrix face (r1088 bm-b)
def _stage_style_face():
    """Stage x style combo face (CEO order O-20261019-2230 sec.2.4, due 2026-10-26).

    Pure aggregation of the two frozen readout faces -- the P4 verdict from
    FINALIZE-SSCOMBO-P1.json and the descriptive stage x style matrix.  No new
    judgment line, no ledger booking, no threshold invented here: the pass/fail
    reading is carried verbatim from the batch finalize face.
    Missing sources degrade to an honest label (never fabricated numbers)."""
    base = os.path.join(ROOT, "results", "stagestyle_combo_p1")
    fin = _read_json(os.path.join(base, "FINALIZE-SSCOMBO-P1.json"))
    mat = _read_json(os.path.join(base, "STAGE-STYLE-MATRIX-v1.json"))
    if not fin or not mat:
        return {"present": False,
                "note": "阶段×风格面未产出（readout 件缺）——如实标注，禁编数"}
    v = fin.get("verdict") or {}
    cells = list(mat.get("cells") or [])
    states = ("BEAR", "GRIND", "CHOP", "SUPPORT", "BULL")
    best_by_state = {}
    for st in states:
        cand = [(c, ((mat.get("matrix") or {}).get(c) or {}).get(st) or {})
                for c in cells]
        cand = [(c, d) for c, d in cand if isinstance(d.get("sharpe_ann"), (int, float))]
        if not cand:
            continue
        c, d = max(cand, key=lambda kv: kv[1]["sharpe_ann"])
        best_by_state[st] = {"cell": c, "sharpe": round(d["sharpe_ann"], 4),
                             "n_days": d.get("n_days")}
    return {
        "present": True,
        "cutoff": fin.get("evidence_cutoff") or mat.get("source_evidence_cutoff"),
        "window": fin.get("window") or mat.get("window"),
        "reading": v.get("reading"),
        "rule": v.get("rule"),
        "best_combo": v.get("best_combo"),
        "best_unconditional": v.get("best_unconditional"),
        "margin": v.get("margin"),
        "attribution": v.get("attribution"),
        "cells": cells,
        "state_days": mat.get("state_days"),
        "best_by_state": best_by_state,
        "source": "results/stagestyle_combo_p1/{FINALIZE-SSCOMBO-P1,STAGE-STYLE-MATRIX-v1}.json",
    }


# ------------------------------------- market risk tape (r1153 bm-a)
ZT_PANEL_LABELS = {"zt": "涨停池", "zbgc": "炸板池", "dtgc": "跌停池",
                   "strong": "强势池"}
ZT_DATE_COL = "日期"
ZT_NAME_COL = "名称"
ZT_STREAK_COL = "连板数"
ZT_SERIES_DAYS = 10   # r1154: how many tracked bars the tape shows as a trajectory


def _zt_day_ledger(key, root=None):
    """The collector's day ledger for one panel: the days it asked about.

    Two calibers live on this lane -- `asked` (the ledger) and `holds` (the
    parquet). The panel's cutoff has always been the first one, so a day the
    exchange answered with an empty page makes the rows stop while the ledger
    moves on. Reading only the rows leaves the page saying "四面板截止日不一致
    （如实标注）" with no cause; reading both lets it say whether nobody
    collected that day or whether nothing happened on it."""
    root = root or ROOT
    path = os.path.join(root, "data", "zt_pool", "collected_days.json")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        v = d.get(key)
        return sorted(str(x)[:10] for x in v) if isinstance(v, list) else None
    except Exception:                                       # noqa: BLE001
        return None


def _zt_panel_day(key, root=None):
    """One forward-accumulated zt-pool panel: the last two bar dates and their
    row counts (a row IS a member, so the count is the member count).

    Forward panels (O-20261001-2103): a trading day either got captured or it is
    permanently gone -- so an absent panel or a missing day must read as absent,
    never as 0 members (r1149 marks-coverage law)."""
    root = root or ROOT
    path = os.path.join(root, "data", "zt_pool", f"{key}.parquet")
    if not os.path.exists(path):
        return {"key": key, "label": ZT_PANEL_LABELS[key], "status": "absent"}
    try:
        import pandas as pd
        df = pd.read_parquet(path)
    except Exception as exc:                                  # noqa: BLE001
        return {"key": key, "label": ZT_PANEL_LABELS[key],
                "status": "unreadable", "detail": str(exc)[:120]}
    if df is None or len(df) == 0 or ZT_DATE_COL not in df.columns:
        return {"key": key, "label": ZT_PANEL_LABELS[key], "status": "empty"}
    days = df[ZT_DATE_COL].map(lambda v: str(v)[:10])
    counts = {d: int(n) for d, n in days.value_counts().items()}
    order = sorted(counts)
    cutoff = order[-1]
    prev = order[-2] if len(order) > 1 else None
    out = {"key": key, "label": ZT_PANEL_LABELS[key], "status": "ok",
           "cutoff": cutoff, "count": counts[cutoff],
           "prev_cutoff": prev, "prev_count": counts[prev] if prev else None,
           "days_tracked": len(order),
           "series": {d: counts[d] for d in order[-ZT_SERIES_DAYS:]}}
    # asked-vs-holds (r1579): a day the collector logged and the panel does
    # not hold is a day the exchange answered empty -- name it, so a lagging
    # panel stops reading like a lane nobody tends.
    asked = _zt_day_ledger(key, root)
    if asked:
        empty = [d for d in asked if d not in counts]
        out["asked_through"] = asked[-1]
        out["empty_days"] = empty[-5:]
        out["empty_days_count"] = len(empty)
        # r2349: a day the collector asked about and the exchange answered with
        # zero rows is a measured zero, not a gap. dtgc on 2026-11-30 had no
        # limit-downs, and the page kept printing 11-26's 5 as the newest reading,
        # so 涨停(11-30) vs 跌停(11-26) fell through to "两池不同日, 未判" on a bar
        # whose answer was sitting in the ledger. Only days the ledger asked for
        # may carry a zero (r1149: an uncollected day is never 0 members).
        tail = [d for d in asked if d > cutoff]
        if tail and all(d in empty for d in tail):
            newest = max(tail)
            prev_asked = max([d for d in asked if d < newest], default=None)
            out["prev_cutoff"] = prev_asked
            out["prev_count"] = counts.get(prev_asked, 0) if prev_asked else None
            out["cutoff"], out["count"] = newest, 0
            out["zero_row_day"] = True
            out["zero_row_note"] = f"{newest} 已问、源返回 0 行（不是没人采集）"
            merged = dict(out["series"])
            merged[newest] = 0
            out["series"] = {d: merged[d]
                             for d in sorted(merged)[-ZT_SERIES_DAYS:]}
    if key == "zt":
        row = df[days == cutoff]
        ladder = {}
        if ZT_STREAK_COL in row.columns:
            for v in row[ZT_STREAK_COL]:
                try:
                    k = int(v)
                except (TypeError, ValueError):
                    continue
                ladder[k] = ladder.get(k, 0) + 1
        out["ladder"] = {str(k): ladder[k] for k in sorted(ladder)}
        if ladder and ZT_NAME_COL in row.columns:
            top_k = max(ladder)
            names = [str(n) for n, v in zip(row[ZT_NAME_COL], row[ZT_STREAK_COL])
                     if str(v).strip().split(".")[0] == str(top_k)]
            out["top_streak"] = {"streak": top_k, "n": ladder[top_k],
                                 "names": names[:5]}
    return out


ZT_FRESH_OK = "current"
ZT_FRESH_STALE = "stale"
ZT_FRESH_UNKNOWN = "unknown"


def _zt_tape_freshness(cutoff, days=None, now=None):
    """How old the copy of the tape is, judged from the official calendar (r1279).

    The four panels are a forward lane owned by one machine, so every other
    machine reads a replica -- and a replica that stopped advancing used to
    print exactly like a fresh one ("status": "ok" plus last month's counts),
    which is the one thing a risk tape must never do (E256: whose disk, and how
    stale).  The expected day comes from exchange_calendar_audit, the same
    independent source update_daily uses -- never from this panel's own tail
    (E136: a panel cannot judge whether today should have a bar).  `days`/`now`
    are injectable so the selftest leg is hermetic."""
    if not cutoff:
        return {"status": ZT_FRESH_UNKNOWN, "note": "无截止日——新旧无法判断"}
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    for p in (scripts_dir, os.path.dirname(scripts_dir)):
        if p not in sys.path:
            sys.path.insert(0, p)
    try:
        from exchange_calendar_audit import load_calendar, expected_last_day
        if days is None:
            days = load_calendar()
        exp, _past = expected_last_day(days, now or datetime.now())
    except Exception as exc:                                   # noqa: BLE001
        return {"status": ZT_FRESH_UNKNOWN,
                "note": "日历不可用，新旧无法判断：%s" % str(exc)[:120]}
    if not exp:
        return {"status": ZT_FRESH_UNKNOWN, "note": "日历为空——新旧无法判断"}
    try:
        from config.lane_io import lane_host, machine_id
        owner, here = lane_host("update_zt_pool", "bm-a"), machine_id()
    except Exception:                                          # noqa: BLE001
        owner, here = None, None
    behind = [d for d in days if cutoff < d <= exp]
    out = {"status": ZT_FRESH_OK if not behind else ZT_FRESH_STALE,
           "expected_last_bar_day": exp, "behind_days": len(behind),
           "behind": behind[-5:], "lane_owner": owner, "read_on": here}
    if behind:
        out["note"] = ("读到的是 %s 的副本：最后采集日 %s，比应有最新 bar 日 %s "
                       "落后 %d 个交易日（车道宿主 %s）"
                       % (cutoff, cutoff, exp, len(behind), owner or "未知"))
    return out


def _zt_risk_face(day=None, root=None):
    """Market risk tape from the four forward zt-pool panels.

    Aggregation only: member counts on each panel's newest bar, the same number
    on the bar before it (direction), the sealed rate = 涨停/(涨停+炸板), and the
    streak ladder carried straight out of the panel's 连板数 column.  The two
    reading rules are mechanical and printed on the page, so nothing here is a
    hidden threshold."""
    panels = {k: _zt_panel_day(k, root) for k in ZT_PANEL_LABELS}
    ok = {k: v for k, v in panels.items() if v.get("status") == "ok"}
    if not ok:
        return {"present": False, "panels": panels,
                "note": "四面板全缺——前向池未采（缺面禁读成 0）"}
    cutoffs = sorted({v["cutoff"] for v in ok.values()})
    face = {"present": True, "panels": panels, "cutoff": cutoffs[-1],
            "cutoffs": cutoffs,
            "aligned": len(cutoffs) == 1 and len(ok) == len(panels),
            # r1279: the age of the copy, so a replica that stopped advancing
            # cannot print as today's tape.
            "freshness": _zt_tape_freshness(cutoffs[-1])}
    up = ok.get("zt", {}).get("count")
    dn = ok.get("dtgc", {}).get("count")
    broke = ok.get("zbgc", {}).get("count")
    if up is not None and broke is not None and (up + broke) > 0:
        face["seal_rate"] = round(up / float(up + broke), 4)
    if isinstance(up, int) and isinstance(dn, int):
        zt_cut = ok.get("zt", {}).get("cutoff")
        dt_cut = ok.get("dtgc", {}).get("cutoff")
        if zt_cut and dt_cut and zt_cut != dt_cut:
            # r1579: this reading is a comparison between two panels ON THE
            # SAME DAY. With 涨停 on 11-11 and 跌停 on 11-09 it printed "今日
            # 否" -- a verdict built from two different sessions, which is
            # worse than no verdict. The count still publishes; the rule does
            # not run (E213 family: a reading must name the day it compares).
            face["down_over_up"] = None
            face["kill_day"] = None
            face["kill_day_unavailable"] = {
                "zt_cutoff": zt_cut, "dtgc_cutoff": dt_cut,
                "note": ("两池不在同一交易日（涨停池 %s、跌停池 %s）——"
                         "杀跌日读法今日不判" % (zt_cut, dt_cut))}
        else:
            face["down_over_up"] = round(dn / float(up), 3) if up else None
            face["kill_day"] = dn >= up
    if ok.get("zt", {}).get("ladder"):
        face["ladder"] = ok["zt"]["ladder"]
        face["top_streak"] = ok["zt"].get("top_streak")
    # r1154 trajectory: a single bar's counts say nothing about direction, and a page
    # that only ever shows one bar hides a regime. Union of the dates each panel
    # actually captured (a day missing from a panel stays None = absent, never 0), and
    # the seal rate is re-derived per day from that day's own two counts, not carried.
    dates = sorted({d for v in ok.values() for d in (v.get("series") or {})})
    dates = dates[-ZT_SERIES_DAYS:]
    series = []
    for d in dates:
        row = {"date": d}
        for k in ("zt", "zbgc", "dtgc"):
            s = (ok.get(k) or {}).get("series") or {}
            row[k] = s.get(d)
        if isinstance(row["zt"], int) and isinstance(row["zbgc"], int) \
                and (row["zt"] + row["zbgc"]) > 0:
            row["seal_rate"] = round(row["zt"] / float(row["zt"] + row["zbgc"]), 4)
        series.append(row)
    if series:
        face["series"] = series
    return face


# --------------------------------- data-lane authorship (r1162 bm-a)
def _lane_authority_face(root=None):
    """Whose disk the forward data lanes' numbers are on (r1162).

    Aggregation only. The board (scripts/data_lane_freshness.py) derives the
    sentence once from each lane's own `authority` field, and this face prints
    it verbatim: re-judging authorship here would be a second implementation of
    the same rule, and the two would drift the first time a lane changed host.
    """
    root = root or ROOT
    doc = _read_json(os.path.join(root, "results",
                                  "data_lane_freshness.json")) or {}
    if not doc:
        return {"present": False,
                "note": "车道归属面未产出（results/data_lane_freshness.json 缺件）——如实标注"}
    disk = doc.get("disk") or {}
    if not disk.get("sentence"):
        return {"present": False, "as_of": doc.get("as_of"),
                "note": "板面存在但未带归属块（旧版本）——如实标注"}
    return {"present": True, "as_of": doc.get("as_of"),
            "verdict": doc.get("verdict"),
            "observer": disk.get("observer") or disk.get("here"),
            "sentence": disk.get("sentence"),
            "n_lanes": disk.get("n_lanes"),
            "n_offhost": disk.get("n_offhost"),
            "n_here": disk.get("n_here"),
            "n_auditable_here": disk.get("n_auditable_here"),
            "n_unsigned_here": disk.get("n_unsigned_here"),
            "groups": [{"machine": g.get("machine"),
                        "lanes": g.get("lanes") or [], "n": g.get("n"),
                        "alive": g.get("alive"), "age_h": g.get("age_h"),
                        "last_seen": g.get("last_seen")}
                       for g in (disk.get("groups") or [])],
            "offhost_lanes": disk.get("offhost_lanes") or [],
            # r1273: in_sync certifies the company's data; this is about the
            # bytes HERE. Printed verbatim from the board's own derivation.
            "local_replicas": doc.get("local_replicas") or {},
            "labels": disk.get("labels") or {}}


def _lane_window_face(root=None):
    """Which lanes are green because a rolling window still covers them (r1519).

    r1517 rendered this contract on the board's own markdown; the CEO report
    reads that board's JSON and printed nothing, so an `in_sync` lane showing 11
    official days missing read as a board that cannot count -- two true numbers
    with no line explaining which one is the promise. The row and its sentence
    belong to the producer (data_lane_freshness.window_rows/window_sentence);
    this face never re-derives `window - behind + 1` (E289), and an absent board
    reads absent rather than 'no lane has a window'.
    """
    root = root or ROOT
    doc = _read_json(os.path.join(root, "results",
                                  "data_lane_freshness.json")) or {}
    if not doc:
        return {"present": False,
                "note": "车道新鲜度板未产出（results/data_lane_freshness.json 缺件）——如实标注"}
    if not doc.get("lanes"):
        return {"present": False, "as_of": doc.get("as_of"),
                "note": "板面存在但没有车道行——如实标注"}
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import data_lane_freshness as _dlf
    except Exception as exc:                                       # noqa: BLE001
        return {"present": False, "as_of": doc.get("as_of"),
                "note": "滚动窗合同不可用：%s" % str(exc)[:120]}
    try:
        rows = _dlf.window_rows(doc)
        windows = [dict(r, sentence=_dlf.window_sentence(r)) for r in rows]
    except Exception as exc:                                       # noqa: BLE001
        return {"present": False, "as_of": doc.get("as_of"),
                "note": "滚动窗行不可读：%s" % str(exc)[:120]}
    return {"present": True, "as_of": doc.get("as_of"),
            "n": len(windows), "windows": windows}


def _lane_silence_face():
    """How long was this machine's round line silent, and when (r1205/r1206).
    Every other freshness face here reads the INSTANT, so a stall followed by
    one heartbeat reads green and the stall leaves no trace.  Single reader
    (`lane_silence_audit.read_published`): the sentence is generated once by
    the producer, and an absent artifact reads absent -- never 'the line was
    fine'."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import lane_silence_audit as _lsa
    except Exception as exc:                                       # noqa: BLE001
        return {"present": False, "note": "静默史面不可用：%s" % str(exc)[:120]}
    try:
        return dict(_lsa.read_published())
    except Exception as exc:                                       # noqa: BLE001
        return {"present": False, "note": "静默史面不可读：%s" % str(exc)[:120]}


def _cap_vs_book_face():
    """The cap sec.1 prints and the paper money sec.1 also prints, now compared.

    Single implementation (r1290): the reader lives in the producer
    (`scripts/regime_cap_vs_book.py`), which is also what the CEO one-pager
    calls -- so the report and the page cannot drift into two sentences about
    one number.  An absent artifact reads absent, never "inside the cap"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import regime_cap_vs_book as _rcvb
    except Exception as exc:                                   # noqa: BLE001
        return {"status": "unavailable", "detail": str(exc)[:160]}
    try:
        return dict(_rcvb.read_published())
    except Exception as exc:                                   # noqa: BLE001
        return {"status": "unreadable", "detail": str(exc)[:160]}


def _patience_face():
    """What the reader's OWN stop-loss costs (r2350), read through the CEO page's loader.

    Section 十二 answers "hold what, expect what" out of the book's own path -- a holder
    who never reacts.  A follower whose rule is "redeem once I am 10% below MY high"
    is not on that path, because he entered late and his high is not the book's high.
    The CEO page's ⑩d already prices that; this report quoted nothing, so a reader who
    only opens the report got the free-stop-loss impression.

    Same loader, not a second set of field picks on one JSON (r1911).  A face that
    cannot be read prints a reason -- never the words "stop-loss is free" (r98)."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    _path = "results/etf_book_holder_patience.json"
    try:
        import ceo_live_usage as _live
        return _live.holder_patience_face()
    except Exception as exc:                                   # noqa: BLE001
        return {"present": False, "path": _path,
                "note": "持仓耐心面读取失败（%s）——读不到就不印数，"
                        "别把「没读到」当成「止损不花钱」" % str(exc)[:120]}


def _etf_book_face():
    """The ETF book, carried into the report by the producer that prices it.

    Single implementation (r1290/r1319 family, fourth face): every number here
    comes out of `etf_book_ceo_page.build()` -- the same payload
    docs/live_book/LIVE-BOOK-*.md is rendered from.  The report does not
    re-price the book and does not re-read the bootstrap artifacts, so the two
    faces cannot drift into two sentences about one number.  A face that is
    absent in the payload stays absent (None), never 0 and never "fine"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_ceo_page as _page
    except Exception as exc:                                   # noqa: BLE001
        return {"status": "unavailable", "detail": str(exc)[:160]}
    try:
        payload, _md = _page.build()
    except Exception as exc:                                   # noqa: BLE001
        return {"status": "unreadable", "detail": str(exc)[:160]}
    env = payload.get("envelope") or {}
    br = payload.get("band_ruler") or {}
    return {
        "status": "ok",
        "priced_bar": payload.get("priced_bar"),
        "book_decided_at": payload.get("book_decided_at"),
        "next_rebalance_date": payload.get("next_rebalance_date"),
        "capital_cny": payload.get("capital_cny"),
        "book_amount_cny": payload.get("book_amount_cny"),
        "cash_amount_cny": payload.get("cash_amount_cny"),
        "n_hold": payload.get("n_hold"),
        "k_now": payload.get("k_now"),
        "today_action": payload.get("today_action"),
        "forward": payload.get("forward"),
        "vs_basket": payload.get("vs_basket"),
        "envelope": ({
            "status": env.get("status"),
            "evidence_cutoff": env.get("evidence_cutoff"),
            "bars": env.get("bars"),
            "block": env.get("block"),
            "n_resamples": env.get("n_resamples"),
            "cagr": env.get("cagr"),
            "maxdd": env.get("maxdd"),
            "point_pctile": env.get("point_pctile"),
            "shares": env.get("shares"),
            "reconciliation": env.get("reconciliation"),
        } if env else None),
        "band_ruler": ({
            "status": br.get("status"),
            "verdict": br.get("verdict"),
        } if br else None),
        # r1823: the page's ⑥ has said since r1820 what part of the build order is paid
        # ABOVE NAV; the reader who opens the daily report instead of the page still saw
        # only prices.  Same shape as r1782 -- research-readable is not reader-readable.
        # Read through the payload (one price source), and carry the face's own ticket
        # name so the report can refuse to quote a premium priced off a different sheet.
        "premium": _premium_passthrough(payload),
        # r1823: the premium line says "这张执行单" -- a reader holding only the report had
        # no way to see WHICH five codes it means (r1784's question: "what does follow this
        # mean on my own account").  Rows come from the same payload as the price.
        "order": [{"symbol": str(o.get("symbol") or ""),
                   "class_zh": o.get("class_zh"),
                   "lots": o.get("lots"),
                   "amount_cny": o.get("amount_cny"),
                   "price": o.get("price")}
                  for o in (payload.get("order") or [])],
        "feed_status": payload.get("feed_status"),
        "feed_lag_days": payload.get("feed_lag_days"),
        # r2350: 十二 tells the reader what to hold; this is what his own rule would
        # cost him if he cannot hold it.  Loader shared with the CEO page's ⑩d.
        "holder_patience": _patience_face(),
    }


def _pct_given(v, nd=2):
    """A number that is ALREADY a percentage, formatted as one.

    r1775's live case: `premium_pct=7.5155` means 7.5155%, and multiplying by 100 printed
    a plausible-looking 751%.  This report's `_pc()` (inside the envelope block) converts
    fractions; this one must never do that, and the two must not be swapped."""
    if v is None:
        return "—"
    return f"{float(v):.{nd}f}%"


def _premium_passthrough(payload):
    """The premium-leak block as the payload reads it, plus its own ticket identity.

    Three rules, all of them someone else's hard-won one:

    * a face that is absent stays absent (`None`), never 0 and never "fine" (r98);
    * the block names the ticket it priced AND the ticket this report is printing, and
      the two are compared by NAME -- r1820's live case was two files with identical
      fields written on different trips, so equal numbers are not equal tickets;
    * `premium_pct` / `*_pct` in that face are already percentages (r1775's 100x trap)."""
    prem = payload.get("premium_leak") or {}
    if not prem:
        return None
    src = (payload.get("sources") or {})
    sheet = os.path.basename(str(src.get("ticket") or "").replace("\\", "/"))
    priced = os.path.basename(str(prem.get("ticket") or "").replace("\\", "/"))
    return {
        "status": prem.get("status"),
        "artifact": prem.get("artifact"),
        "ticket": priced or None,
        "sheet_ticket": sheet or None,
        "ticket_matches_sheet": bool(priced and sheet and priced == sheet),
        "session": prem.get("session"),
        "ticket_session": prem.get("ticket_session"),
        "session_match": prem.get("session_match"),
        "verdict": prem.get("verdict"),
        "verdict_reason": prem.get("verdict_reason"),
        "totals": prem.get("totals") or {},
        "own": prem.get("own_ruler_summary") or {},
        "stress": prem.get("stress") or {},
        "names": [{"symbol": str(n.get("symbol") or ""),
                   "premium_pct": n.get("premium_pct"),
                   "premium_paid_cny": n.get("premium_paid_cny"),
                   "market_pctile": n.get("market_pctile"),
                   "status": n.get("status")}
                  for n in (prem.get("names") or [])],
    }


def build_report(now):
    return {
        "report_date": now.strftime("%Y-%m-%d"),
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "combat": _combat_face(),
        "live_usage": _live_face(now.strftime("%Y-%m-%d")),
        "rd": _rd_face(now),
        "decisions_tail": _decision_face(),
        "tomorrow_queue": _queue_face(),
        "token_line": _token_face(),
        "utilization": _utilization_face(now),
        "core_spread": _core_spread_face(now.strftime("%Y-%m-%d")),
        "pnl_attribution": _attribution_face(now),
        "engine_wave": _engine_wave_face(),
        "stage_style": _stage_style_face(),
        "market_risk": _zt_risk_face(now.strftime("%Y-%m-%d")),
        "lane_authority": _lane_authority_face(),
        "lane_window": _lane_window_face(),
        "lane_silence": _lane_silence_face(),
        "cap_vs_book": _cap_vs_book_face(),
        "etf_book": _etf_book_face(),
        "canon_refs": ["T-75 ticket (O-20260926-0940)", "results/paper_export/latest.json",
                       "results/market_clock/call_latest.json", "results/token_usage.json",
                       "T-105 v1.3 live-usage embedded section (docs/live_usage/)",
                       "O-20260928-1614 sec.6 utilization face (T-107)",
                       "T-134 s4 core-spread/parallel-efficiency row (O-2026-09-30-2355)",
                       "perpetual N1 engine-wave chain face (J10 r593/r594, monitor/build_status._engine_wave_state)",
                       "G4 PnL-attribution daily ledger (AUTOMATION-LINE-PLAN-v1 batch A2, <=10-23)",
                       "stage x style combo face (O-20261019-2230 sec.2.4, due 2026-10-26)"],
    }


def render_md(rep):
    L = [f"# 每日战报 — {rep['report_date']}", ""]
    L.append(f"> 生成 {rep['generated_at']} · 聚合面零新判据 · 缺面如实标注")
    c = rep["combat"]
    L.append("")
    L.append("## 一、实战面")
    mc = c.get("market_clock") or {}
    L.append(f"- **市场时钟**：`{mc.get('clock_cell')}`（asof {mc.get('asof')}）· 仓位阶梯帽 {mc.get('position_cap_ladder')}")
    cvb = rep.get("cap_vs_book") or {}
    if cvb.get("status") == "ok":
        L.append(f"- **这个帽子和账面仓位对过账**：{cvb['sentence']}")
    else:
        L.append(f"- 帽子 vs 账面仓位：{cvb.get('detail') or '对账面未产出（缺面不读合规）'}")
    L.append(f"- **激活袖**：{'；'.join(mc.get('active_sleeves') or ['N/A'])}")
    ps = c.get("paper_summary") or {}
    L.append(f"- **在册交易员**（{ps.get('traders')} 员 · marks {c.get('marks_asof')}）：总权益 "
             f"{ps.get('total_equity_cny')} CNY · 总持仓 {ps.get('total_positions')} · 当日入场 {ps.get('entries_today')} / 出场 {ps.get('exits_today')}")
    for t in c.get("traders", []):
        L.append(f"  - {t.get('trader')}: 资本 {t.get('capital_cny')} · 持仓 {t.get('positions')} · dd {t.get('dd')} · 守卫 {t.get('guard')}")
    fams = c.get("account_families") or []
    L.append(f"- **实验账户族**（{len(fams)} 个：AGGR/ALLOC/CN 纸盘）：")
    for fam in fams[:24]:
        L.append(f"  - [{fam['family']}] {fam.get('account')}: equity {fam.get('equity_cny') or 'N/A(面未产出)'} · {fam.get('state_label') or ''}")
    if not fams:
        L.append("  - （无在飞账户族，如实标注）")
    L.append("")
    L.append("## 二、CEO 实盘使用面（T-105 直达）")
    lv = rep.get("live_usage") or {}
    if lv.get("status") == "ok":
        L.append(f"- **[实盘一页纸直达]({lv.get('md_link')})**（"
                 f"LIVE-{lv.get('day')}）：政体态 **{lv.get('state')}** · "
                 f"有效档位 **{lv.get('rung')}** → 股票敞口总帽 "
                 f"{lv.get('cap'):.0%} · 温度计 {lv.get('heat')} · "
                 f"市场时钟 `{lv.get('clock_cell')}` · 六员 "
                 f"{lv.get('members')} 员持仓见一页纸")
    else:
        L.append(f"- {lv.get('note')}")
    L.append("")
    L.append("## 三、研发面（24h）")
    r = rep["rd"]
    L.append(f"- 提交 {r.get('commits_24h')} · 判定/结果件落地 {r.get('result_jsons_landed_24h')} · "
             f"调研 digest {r.get('digests_landed_24h')} · 预注册/正典触碰 {r.get('prereg_md_touched_24h')}")
    L.append(f"- 在飞批：{'是' if r.get('batch_in_flight') else '否'} · 水位判定 `{r.get('watermark_verdict')}` · "
             f"算力审计 {audit_sentence(r.get('compute_audit_latest'))}")
    ew = rep.get("engine_wave") or {}
    if ew.get("present"):
        waves = " | ".join(
            "W{w} {o} {d}/{t} {fin}".format(
                w=w.get("wave"), o=w.get("owner") or "?",
                d=w.get("shards_done") if w.get("shards_done") is not None else "?",
                t=w.get("shards_total") if w.get("shards_total") is not None else "?",
                fin="账落" if w.get("finalize_landed") else "账待落")
            for w in (ew.get("waves") or [])) or "（零注册波，如实标注）"
        seats = "、".join("W{s}（{m}）".format(s=s.get("wave"), m=s.get("machine"))
                         for s in (ew.get("seats") or [])) or "无"
        L.append(f"- **候选产线 · 常青 N1 波链**：链头 {ew.get('chain_head')} runs · "
                 f"合并池 K {ew.get('k')} · 注册尾 W{ew.get('last_registered')}"
                 f"（{ew.get('last_owner')}）· 下一注册 W{ew.get('next_registration')}")
        L.append(f"  - 近波：{waves}")
        L.append(f"  - 席位：已占席 {seats} · 下一可席 W{ew.get('next_seatable')}")
    else:
        L.append(f"- 候选产线 · 常青 N1 波链：{ew.get('note') or '面未产出——如实标注'}")
    L.append("")
    # r1674: 「今日 GM 自主决策日志尾」 printed 今日 over a log whose last entry was 2026-09-26.
    # A heading that says 今日 about a stale log is the same borrowed day as a sentence, so the
    # heading now names the last entry it actually shows.
    _dtail = rep.get("decisions_tail") or []
    _dm = re.match(r"^-\s*(20\d{2}-\d{2}-\d{2})", str(_dtail[0])) if _dtail else None
    L.append("## 四、决策面（GM 自主决策日志尾 · 最后一条 %s）"
             % (_dm.group(1) if _dm else "无在册条目"))
    for ln in rep.get("decisions_tail", []):
        L.append(f"- {ln[2:]}")
    L.append("")
    L.append("## 五、明日队列（公司自排优先级）")
    for q in rep.get("tomorrow_queue", [])[:12]:
        imm = " [immediate]" if q.get("immediate") else ""
        L.append(f"- {q['id']}({q['status']}{imm}) {q.get('type')} ← {q.get('owner') or '无人认领'}")
    L.append("")
    L.append("## 六、算力利用率（O-1614 满载机制 · T-107 面）")
    u = rep.get("utilization") or {}
    _why_printed = None
    _cap_printed = None
    for mid, m in (u.get("machines") or {}).items():
        series = " ".join(f"{t}={p}%" for t, p in (m.get("py_series_tail") or [])
                          if p is not None)
        L.append(f"- **{mid}**：py {m.get('py_pct')}%（总机 {m.get('cpu_pct')}% · {m.get('latest_ts')}）"
                 f"· 池 ready {m.get('ready')} · 今日底线合规 {m.get('today_floor_ok')}/{m.get('today_samples')}"
                 f"· SLA 旗 {m.get('today_sla_flags')} · 供给缺口旗 {m.get('today_supply_gap_flags')}"
                 f"· 家族旗龄 {m.get('streak_min')}min · `{m.get('verdict')}`")
        own_n = m.get("own_samples")
        un_n = m.get("unattributed_samples") or 0
        why = m.get("supply_why") or {}
        # r1928: the audit's sentence now opens with a measurement ("not the phase
        # set") and appends a second one (the cost ladder). Matching the whole string
        # exactly turned both into "无法判断等什么才有用", so the map is prefix-based.
        _mover_cn = [("not the phase set", "相位集的切法（已实测：加深相位只会更糟）"),
                     ("a deeper phase set", "更深的相位集（还不够）"),
                     ("the phase set", "相位集的切法"),
                     ("more years of evidence", "更多年的证据")]
        if why.get("candidates") is not None:
            # This page is a Chinese CEO face: build the sentence from the
            # structured cause, never by pasting the audit's English prose
            # (r1582 leg: `the Chinese CEO pages carry no new English prose`).
            _cands = why.get("candidates") or []
            _spread = [c for c in _cands
                       if c.get("undecidable_because") == "phase_spread_wider_than_margin"]
            _disagree = [c for c in _cands
                         if c.get("undecidable_because") == "phases_disagree_on_verdict"]
            _other = [c for c in _cands if not c.get("undecidable_because")]
            bits = []
            if _spread:
                bits.append("%d 个卡在相位噪声宽于到线距离（%s）" % (
                    len(_spread), "、".join(c.get("candidate") or "?" for c in _spread)))
            if _disagree:
                bits.append("%d 个卡在相位之间判决不一致（%s）" % (
                    len(_disagree), "、".join(c.get("candidate") or "?" for c in _disagree)))
            if _other:
                bits.append("%d 个只是没过单相位的年限检查（%s）" % (
                    len(_other), "、".join(c.get("candidate") or "?" for c in _other)))
            _ww = why.get("what_would_move_it") or ""
            mover = next((cn for key, cn in _mover_cn if _ww.startswith(key)), None)
            tail = ("要动的是%s（再等一天不会变）" % mover if mover
                    else "无法判断等什么才有用")
            # r1928: "a sizing lever can buy the gate" was the last open hope; the
            # ladder priced every line-clearing arm and they all flipped at 20bp.
            # Printed as its own Chinese clause with the ladder's own margins, never
            # by pasting the audit's English prose (r1582 leg).
            _ld = why.get("cost_ladder_measured") or {}
            if _ld.get("verdict") == "PASS_IS_A_COST_ASSUMPTION" and _ld.get("margins"):
                tail += ("；杠杆也试过：10bp 下过线的 %d 个臂在 20bp 全翻（余量只有 %s 个百分点），"
                         "换参数解决不了" % (int(_ld.get("n_flips") or 0), _ld.get("margins")))
            # r2550: "the phases disagree, so wait for the phase set" was the last open
            # door on the calendar list; the elected-ruler receipt re-read the same books
            # on the ruler the admission election chose and every phase refused. Built
            # from the structured field, never by pasting the audit's English prose
            # (r1582 leg). Only books whose own counts say every phase refused speak
            # here -- a verdict word over uncounted phases says nothing.
            _ps = why.get("phase_stability_measured") or {}
            _stable = [b for b in (_ps.get("books") or [])
                       if b.get("verdict") == "REFUSAL_IS_PHASE_STABLE"
                       and b.get("phases") and b.get("refuse_n") == b.get("phases")
                       and not b.get("admit_n")]
            if _stable:
                _names = "、".join(str(b.get("candidate") or "?") for b in _stable)
                _nph = "、".join(sorted({str(int(b.get("phases"))) for b in _stable}))
                tail += ("；相位也量过了：按换届尺子 `%s`（线 %s）重读，%s 在 %s 个相位上"
                         "全部拒、一次也没录取——同一本书换个起跑日照样说同样的话，"
                         "动作是换书不是等相位"
                         % (_ps.get("ruler") or "?", _ps.get("line"), _names, _nph))
                _flip = [b for b in _stable
                         if (b.get("printed_reason_verdict") or "") not in
                         ("", "REFUSAL_IS_PHASE_STABLE")]
                if _flip:
                    tail += ("（页面印的 `%s` 只让其中 %d 本看着像运气：%s）"
                             % (_ps.get("printed_reason_ruler") or "?", len(_flip),
                                "、".join(str(b.get("candidate") or "?") for b in _flip)))
            # r1307: two machine rows quote the SAME cause face word for word, and
            # this page is one sheet -- printing it twice reads as two independent
            # measurements of one number (the same defect class r1290 fixed for the
            # utilisation series). The second row points at the first instead.
            _sig = (why.get("cause"), why.get("shortfall"),
                    tuple(sorted(c.get("candidate") or "" for c in _cands)),
                    why.get("what_would_move_it"))
            if _sig == _why_printed:
                L.append("  - 供给底线为什么红：与上一行同因（`%s`，缺口 %s）——同一张成因面，不重复印"
                         % (why.get("cause"), why.get("shortfall")))
            else:
                _why_printed = _sig
                L.append("  - 供给底线为什么红：%d 个候选全被自己的日历拒 —— %s；%s"
                         "（成因 `%s`，缺口 %s）"
                         % (len(_cands), "；".join(bits) or "成因面没给出可分类的候选",
                            tail, why.get("cause"), why.get("shortfall")))
                # r1308: "the phase set has to move" / "more years of evidence"
                # and "the top priced width is 69% of the floor" are different
                # orders. The second is carried verbatim from the face that
                # read the capacity receipt; re-deriving it here would be a
                # second place deciding the same level.
                if why.get("capacity_sentence"):
                    # The sentence quotes one book-level receipt (the ceiling
                    # priced against the floor), so two lanes carrying it read
                    # as two measurements of one level -- the same defect
                    # class the cause line above already dedupes. The second
                    # lane points at the first instead of reprinting it.
                    if why["capacity_sentence"] == _cap_printed:
                        L.append("  - 而且日历过了也不够：与上一处同一条能力回执"
                                 "（同一张 priced 面，不重复印）")
                    else:
                        _cap_printed = why["capacity_sentence"]
                        L.append("  - 而且日历过了也不够：%s"
                                 % why["capacity_sentence"])
        elif "supply_floor" in str(m.get("verdict") or ""):
            # Honest label: a lane written before r1657 has the flag but no
            # cause. Printing nothing would read as "no cause exists"; printing
            # the same sentence for two machines reads as one number twice, so
            # the row names its own machine.
            L.append("  - 供给底线为什么红：**%s** 这条 lane 是旧世代写面，"
                     "还没有成因字段（成因字段自 r1657 起由本机写入）" % mid)
        if series:
            note = f"近 {len(m.get('py_series_tail') or [])} 采样"
            if own_n:
                note += f"·本机署名 {own_n} 条"
                if un_n:
                    note += f"（lane 另有 {un_n} 条无署名样本，不计入本机）"
            L.append(f"  - py 序列（{note}）：{series}")
        elif own_n == 0 and un_n:
            # r1293: the lane's rows predate the machine stamp, so no row can be
            # attributed to this machine. Printing them as its series is how
            # bm-a's readings appeared under bm-c's name for a whole morning.
            L.append(f"  - py 序列：**无法归属**——本 lane 的 {un_n} 条样本都没有机器署名"
                     f"（署名自 2026-11-13 r1293 起才写入）；lane 由 {m.get('lane_machine') or '?'}"
                     f" 最后写于 {m.get('latest_ts')}，不借他机序列")
    L.append(f"- 填充台账：{u.get('fill_ledger')}")
    cs = rep.get("core_spread") or {}
    parts = []
    for mid, m in (cs.get("machines") or {}).items():
        eff = m.get("effective_cores")
        seg = (f"**{mid}** 有效核 {eff if eff is not None else 'N/A'}"
               f"（判 {m.get('batches_judged')} 批 · 多核达标 {m.get('multicore_burn')}"
               f" · 单核红牌 {m.get('single_core_burn')} · 短跑不计 {m.get('too_short')}）")
        if eff is None:
            aw = m.get("audit_window") or {}
            if aw.get("readable"):
                wm = aw.get("window_min")
                wm_s = f"{wm:g}" if isinstance(wm, (int, float)) else "?"
                seg += (f"——当日零发射·采样器健康"
                        f"（近{wm_s}min窗 {aw.get('audit_batches')} 批）")
            elif aw:
                seg += "——采样器读出不可用（compute_audit 面如实标注）"
        parts.append(seg)
    if parts:
        L.append(f"- **核分布/并行效率三机对照（T-134 s4 · {cs.get('day')}）**：" + "；".join(parts))
    if cs.get("note"):
        L.append(f"  - {cs.get('note')}")
    # O-20261102-2015 sec.2 acceptance face: CPU effective work-hours, one row
    # per judged batch, each row naming the file it produced.
    fl = cs.get("fleet") or {}
    if fl.get("batches_judged"):
        L.append(f"- **CPU 有效工时（可逐条追到文件）**：机队 {fl.get('core_hours')} 核时"
                 f" / {fl.get('batches_judged')} 判定批（{cs.get('day')}）")
        for mid, m in (cs.get("machines") or {}).items():
            for b in m.get("batches") or []:
                path = b.get("deliverable")
                if not path:
                    where = "产物未在池台账声明（entry 无对应 runnable_pool 条目）"
                elif b.get("deliverable_exists"):
                    where = f"`{path}`"
                else:
                    where = f"`{path}` **文件不在盘**"
                L.append(f"  - {mid} · {b.get('entry')} · {b.get('shard')}"
                         f" · {b.get('core_hours')} 核时 · {where}")
    else:
        L.append(f"- **CPU 有效工时（{cs.get('day')}）**：当日零判定批——如实标注，禁编数")
    wk = fl.get("week") or {}
    if wk.get("batches"):
        L.append(f"- **近 7 日 CPU 有效工时**（{wk.get('since')}..{wk.get('until')}）："
                 f"{wk.get('core_hours')} 核时 / {wk.get('batches')} 批"
                 f" · 追到产物 {wk.get('traced')} 批 · 池台账无产物声明 {wk.get('unresolved')} 批")
    # ---- section 7: PnL attribution daily ledger (A2 / G4)
    at = rep.get("pnl_attribution") or {}

    def _fm(v):
        return f"{v:,.2f}" if isinstance(v, (int, float)) else "N/A(缺数据)"

    def _fr(v):
        return f"{v:+.4%}" if isinstance(v, (int, float)) else "N/A"

    L.append("")
    L.append("## 七、盈亏归因日账（A2 · G4 · 按 sleeve/腿）")
    if at.get("status") != "ok":
        L.append(f"- 归因面未产出：{at.get('asof_note') or '数据面缺——如实标注，禁编数'}")
    else:
        if at.get("asof_note"):
            L.append(f"- **口径**：{at.get('method_note')} · {at.get('asof_note')}")
        else:
            L.append(f"- **口径**：{at.get('method_note')}")
        p6 = at.get("paper6") or {}
        if p6.get("rows"):
            seg6 = (f"- **纸盘六员**（asof {p6.get('asof')} · 前值 {p6.get('prior') or '—'}）："
                    f"日 PnL 合计 {_fm(p6.get('family_day_pnl_cny'))} CNY")
            note6 = p6.get("note")
            L.append(seg6 + (f" · {note6}" if note6 else ""))
            for r in p6.get("rows", []):
                seg = (f"  - {r.get('trader')}: 日 PnL {_fm(r.get('day_pnl_cny'))}"
                       f"（{_fr(r.get('day_ret'))}）· 权益 {_fm(r.get('equity_cny'))}")
                tp = r.get("top_position") or {}
                if tp.get("symbol"):
                    seg += (f" · 持仓浮盈 top {tp.get('symbol')} "
                            f"{_fm(tp.get('unrealized_pnl_cny'))}（自入场累计）")
                if r.get("status") != "ok":
                    seg += f" · {r.get('status_label') or '前值缺'}"
                L.append(seg)
        for fam in at.get("families") or []:
            if not fam.get("rows"):
                continue
            segf = (f"- **{fam.get('family')} {fam.get('label')}**（{fam.get('n')} 账户 · "
                    f"asof {fam.get('asof') or '—'}）：日 PnL 合计 "
                    f"{_fm(fam.get('family_day_pnl_cny'))} CNY")
            if fam.get("missing_n"):
                segf += f" · 缺数据 {fam.get('missing_n')} 账户"
            L.append(segf)
            for r in fam.get("rows", []):
                seg = (f"  - {r.get('account')}: 日 PnL {_fm(r.get('day_pnl_cny'))}"
                       f"（{_fr(r.get('day_ret'))}）· 权益 {_fm(r.get('equity_cny'))}")
                if r.get("status") != "ok":
                    seg += " · 首日无前值" if r.get("status") == "first_day" else " · 缺数据"
                if fam.get("family") == "SYSV1" and r.get("status") == "ok":
                    rt = r.get("route") or {}
                    legs = "/".join(f"{k} {v:.0%}" for k, v in rt.items()
                                    if isinstance(v, (int, float)))
                    seg += f" · 政体 {r.get('state')} · 路由 {legs}"
                    if r.get("pure_sleeve"):
                        seg += "（纯 rev_osc 袖：ret=series）"
                    if r.get("w_eff") is not None:
                        seg += f" · w_eff {r.get('w_eff')}"
                L.append(seg)
        L.append(f"- **跨族日 PnL 总计**：{_fm(at.get('grand_day_pnl_cny'))} CNY"
                 f"（可归因账户 {at.get('accounts_attributed')} · 缺数据 {at.get('accounts_missing')}）")
        if at.get("leg_note"):
            L.append(f"- 腿级注记：{at.get('leg_note')}")
    # ---- section 8: stage x style combo face (O-20261019-2230 sec.2.4)
    ss = rep.get("stage_style") or {}
    L.append("")
    L.append("## 八、阶段×风格组合面（CEO 终面 2026-10-26 交付面）")
    if not ss.get("present"):
        L.append(f"- {ss.get('note') or '面未产出——如实标注'}")
    else:
        L.append(f"- **证据截止** {ss.get('cutoff')} · 窗 {(ss.get('window') or {}).get('lo')}"
                 f"..{(ss.get('window') or {}).get('hi')}（{(ss.get('window') or {}).get('bars')} bar）"
                 f" · 纯描述读出面（零新判据 · 禁在此改判线）")
        bc = ss.get("best_combo") or {}
        bu = ss.get("best_unconditional") or {}
        L.append(f"- **判决（P4 原判据）**：{ss.get('reading')} — 最佳组合 "
                 f"{bc.get('cell')} sharpe {bc.get('sharpe_x1')} vs 无条件 "
                 f"{bu.get('face')} {bu.get('sharpe_x1')}"
                 f"（margin {ss.get('margin'):+.4f}）" if isinstance(ss.get("margin"), (int, float))
                 else f"- **判决（P4 原判据）**：{ss.get('reading')}")
        L.append(f"  - 判据：{ss.get('rule')}")
        if ss.get("attribution"):
            L.append(f"  - 归因：{ss.get('attribution')}")
        bbs = ss.get("best_by_state") or {}
        sd = ss.get("state_days") or {}
        seg = " · ".join(
            f"{st} **{d.get('cell')}** {d.get('sharpe'):+.2f}（{sd.get(st, d.get('n_days'))}d）"
            for st, d in bbs.items() if isinstance(d.get("sharpe"), (int, float)))
        if seg:
            L.append(f"- **各阶段态最优袖**（state 内 sharpe 排序，{len(ss.get('cells') or [])} 袖面）：{seg}")
    L.append("")
    L.append("## 九、市场风险面（涨跌停/炸板/连板梯队 · 前向池四面板）")
    mr = rep.get("market_risk") or {}
    if not mr.get("present"):
        L.append(f"- {mr.get('note') or '风险面未产出——如实标注'}")
        absent = [v.get("label") for v in (mr.get("panels") or {}).values()
                  if v.get("status") != "ok"]
        if absent:
            L.append(f"  - 缺面：{'、'.join(str(a) for a in absent)}（缺面禁读成 0）")
    else:
        pn = mr.get("panels") or {}

        def _cnt(k):
            v = pn.get(k) or {}
            if v.get("status") != "ok":
                return f"{v.get('label')}=缺面"
            seg = f"**{v.get('label')} {v.get('count')}**"
            if v.get("prev_count") is not None:
                seg += f"（前 {v.get('prev_cutoff')} {v.get('prev_count')}，{v.get('count') - v.get('prev_count'):+d}）"
            else:
                seg += "（无前一日对照）"
            return seg

        L.append("- 截止日：" + (
            f"四面同为 **{mr.get('cutoff')}**"
            if mr.get("aligned") else
            "各面板不一致（" + "、".join(f"{k}={v.get('cutoff')}"
                                       for k, v in pn.items() if v.get("status") == "ok")
            + "）——如实标注"))
        fr = mr.get("freshness") or {}
        if fr.get("status") == ZT_FRESH_STALE:
            L.append(f"- **⚠ 读数陈旧**：{fr.get('note')}——下面的数不是今天的盘面")
        elif fr.get("status") == ZT_FRESH_UNKNOWN:
            L.append(f"- 新旧未验：{fr.get('note') or '日历不可用'}")
        L.append("- " + " · ".join(_cnt(k) for k in ("zt", "dtgc", "zbgc", "strong")))
        if mr.get("seal_rate") is not None:
            L.append(f"- **封板率 {mr.get('seal_rate'):.1%}**（涨停/(涨停+炸板)，机械口径）")
        lad = mr.get("ladder") or {}
        if lad:
            seg = " / ".join(f"{k} 板 {v}" for k, v in lad.items())
            L.append(f"- 连板梯队：{seg}")
        top = mr.get("top_streak") or {}
        if top.get("streak"):
            names = "、".join(top.get("names") or []) or "（名册缺）"
            L.append(f"- 最高 **{top.get('streak')} 连板**（{top.get('n')} 只）：{names}")
        if mr.get("down_over_up") is not None:
            L.append(f"- 跌停/涨停 = **{mr.get('down_over_up')}**")
        if mr.get("kill_day") is not None:
            # r1674: this sentence printed 「今日 否」 on a Saturday while the four panels it
            # reads were the 2026-11-13 close -- the reader's day had no session. Naming the
            # bar costs one word and is true every day; the word 今日 never is (r1664 family).
            _cut = str(mr.get("cutoff") or "")[:10]
            _head = f"（bar {_cut}）" if _cut else "；"
            L.append("- 读法（机械口径，不含判据）：跌停数 ≥ 涨停数 → 记为**杀跌日**"
                     f"{_head}{'是' if mr.get('kill_day') else '否'}")
        elif (mr.get("kill_day_unavailable") or {}).get("note"):
            L.append("- 读法（机械口径，不含判据）：跌停数 ≥ 涨停数 → 记为**杀跌日**"
                     "（两池不同日，**未判**）—— " + mr["kill_day_unavailable"]["note"])
        ser = mr.get("series") or []
        if len(ser) > 1:
            L.append("")
            L.append(f"- **近 {len(ser)} 个采集日轨迹**（一格一日；缺面记 — 不记 0）：")
            L.append("")
            L.append("  | 日期 | 涨停 | 炸板 | 跌停 | 封板率 |")
            L.append("  |---|---|---|---|---|")

            def _cell(v):
                return "—" if v is None else str(v)

            for r in ser:
                sr = r.get("seal_rate")
                L.append(f"  | {r.get('date')} | {_cell(r.get('zt'))} | {_cell(r.get('zbgc'))} "
                         f"| {_cell(r.get('dtgc'))} | {'—' if sr is None else f'{sr:.1%}'} |")
            ups = [r["zt"] for r in ser if isinstance(r.get("zt"), int)]
            srs = [r["seal_rate"] for r in ser if r.get("seal_rate") is not None]
            if len(ups) > 1:
                lo, hi = min(ups), max(ups)
                lo_d = [r["date"][5:] for r in ser if r.get("zt") == lo]
                hi_d = [r["date"][5:] for r in ser if r.get("zt") == hi]
                L.append(f"  - 本窗涨停数 {lo}~{hi}，中位 {statistics.median(ups):g}"
                         f"（低 {'/'.join(lo_d)} · 高 {'/'.join(hi_d)}）；"
                         f"封板率中位 {'—' if not srs else f'{statistics.median(srs):.1%}'}")
            L.append("")
        L.append("- 口径：前向积累制（2026-10-08 起），日账只有真正采到的日子——"
                 "缺日不补、不记 0；面板由宿主采集，他机接管时在 results/zt_pool_update_status.json 留痕")
    L.append("")
    L.append("## 十、数据的盘上归属（这批数字在谁的盘上）")
    la = rep.get("lane_authority") or {}
    if not la.get("present"):
        L.append(f"- {la.get('note') or '归属面未产出——如实标注'}")
    else:
        L.append(f"- **{la.get('sentence')}**")
        for g in la.get("groups") or []:
            down = "（已停报）" if g.get("alive") is False else ""
            age = (f" · 心跳 {g.get('age_h')}h 前"
                   if g.get("alive") is not False and g.get("age_h") is not None
                   else "")
            L.append(f"  - `{g.get('machine')}`{down}{age}: "
                     f"{', '.join(g.get('lanes') or []) or '—'}")
        if la.get("n_unsigned_here"):
            L.append(f"- 本机盘上有 {la.get('n_unsigned_here')} 条封套没有署名——"
                     "读到的是本机副本，不是有作者的权威面（缺面禁读成 0/禁读成绿）")
        L.append(f"- 判据=板面逐车道 authority（宿主封套/宿主本机副本/他机封套/"
                 f"他机副本/申报接管/无主）· 板面 {la.get('as_of')} · "
                 f"verdict `{la.get('verdict')}` · 本行零重判")
        # r1273: the line above is about the COMPANY's numbers; this one is
        # about the bytes in this checkout. A research run started here reads
        # these bytes, so a copy that lags its own lane is a fact the reader
        # needs -- sentence derived once by data_lane_freshness.replica_face.
        lr = la.get("local_replicas") or {}
        if lr.get("sentence"):
            L.append(f"- **{lr.get('sentence')}**")
    # r1519: an `in_sync` lane with 11 official days missing is not a counting
    # error -- its collector promises a rolling window. The board derives the
    # contract (window_rows/window_sentence); this page prints it, and keeps
    # "no lane uses a window" distinct from "the board is missing".
    lw = rep.get("lane_window") or {}
    if lw.get("present") and lw.get("windows"):
        L.append("- **这些车道的 `in_sync` 是滚动窗合同给的，不是「官方日一条不缺」**：")
        for w in lw["windows"]:
            L.append(f"  - {w.get('sentence')}")
    elif lw.get("present"):
        L.append("- 本板上没有以滚动窗判绿的车道（每条 `in_sync` 都意味着官方日一条不缺）")
    else:
        L.append(f"- {lw.get('note') or '滚动窗面未产出——如实标注'}")
    L.append("")
    L.append("## 十一、车道的静默史（线停了多久、什么时候停的）")
    ls = rep.get("lane_silence") or {}
    if not ls.get("present"):
        L.append(f"- {ls.get('note') or '静默史面未产出——如实标注'}")
    else:
        L.append(f"- **{ls.get('sentence')}**")
        L.append(f"- 判据=本机轮账本相邻两轮的空档（模糊时间戳按区间放宽，只在悲观端越阈才判）"
                 f"· 扣除本机申报的静默窗 · 阈值 {ls.get('threshold_min')} 分钟 · "
                 f"面 {ls.get('generated')} · verdict `{ls.get('verdict')}` · 本行零重判")
        if (ls.get("open_gap") or {}).get("since"):
            og = ls["open_gap"]
            L.append(f"- 此刻仍开着的空档：自 {og.get('since')} 起 {og.get('unexplained_low_min')}"
                     f"–{og.get('unexplained_high_min')} 分钟未解释（含已声明静默窗的扣除）")
    L.append("")
    # r1674: 「今天该不该动」 in a title asks the reader's day; on a Saturday the answer can only
    # be about the last bar. The question is the same one, asked without borrowing a day.
    L.append("## 十二、ETF 那本账（纸盘：现在该不该动、能期待什么）")
    eb = rep.get("etf_book") or {}
    if eb.get("status") != "ok":
        L.append(f"- 账本面{'读不出' if eb.get('status') == 'unreadable' else '未产出'}"
                 f"（{eb.get('detail') or '无载荷'}）——无法核验，不是「没问题」")
    else:
        L.append(f"- **定价日 {eb.get('priced_bar')}**（决策 {eb.get('book_decided_at')}）· "
                 f"下一次调仓 {eb.get('next_rebalance_date')} · "
                 f"盘面 {eb.get('feed_status')}（滞后 {eb.get('feed_lag_days')} 天）")
        L.append(f"- **账本 {eb.get('n_hold')} 名 · 持仓 {eb.get('book_amount_cny')} CNY"
                 f"（k={eb.get('k_now')}）· 现金 {eb.get('cash_amount_cny')} CNY · "
                 f"本金 {eb.get('capital_cny')} CNY**")
        # r1580: the line above is the EXECUTABLE sheet (5 names, k~0.43); the
        # forward block below is the 12-name ledger (k~0.91).  Printed without
        # a sentence they read as one book, so a reader following either face
        # bought a portfolio the other never described.
        L.extend(book_identity.lines(book_identity.face()))
        # r1823: the premium sentence below says "这张执行单"; without the rows a reader
        # holding only this report cannot tell which five codes that is.
        _ordr = eb.get("order") or []
        if _ordr:
            L.append("- **这张执行单买的是这 {} 只**（合计 ￥{:,.2f} · 留现金 ￥{:,.2f}）：{}".format(
                len(_ordr),
                round(sum(float(r.get("amount_cny") or 0) for r in _ordr), 2),
                round(float(eb.get("cash_amount_cny") or 0), 2),
                "、".join("**{}（{} 手 · ￥{:,.0f}）**".format(
                    r.get("symbol"), r.get("lots"), float(r.get("amount_cny") or 0))
                    for r in _ordr)))
        # r1823: the price lines above are what the reader pays; this is how much of it
        # is paid above the funds' own NAV.  Refuses to print the number off another sheet.
        pr = eb.get("premium") or {}
        _ptot = pr.get("totals") or {}
        if pr.get("status") == "ok" and pr.get("ticket_matches_sheet"):
            _paid = _ptot.get("premium_paid_cny")
            if _paid is None:
                L.append("- 溢价面这次没有可核验的合计（%d 名里核到 %d 名）——不印数，"
                         "缺面禁读成 0" % (_ptot.get("n_names") or 0,
                                          _ptot.get("n_verified") or 0))
            else:
                # r2350 live case (2026-12-01): the total was -918.56 (the ticket was
                # bought at a DISCOUNT) and the sentence still said "有 ￥-918.56 是高于
                # 基金净值付出去的" -- a sign printed as a claim.  Say which way it went.
                if float(_paid) < 0:
                    L.append(
                        "- **这张执行单买入时，比基金净值少付了 ￥{:,}**（折价买入：买入金额的 {} · "
                        "本金的 {}）——溢价面 `{}` 判 `{}`".format(
                            round(-float(_paid), 2),
                            _pct_given(_ptot.get("premium_share_of_order_pct")),
                            _pct_given(_ptot.get("premium_share_of_nav_pct")),
                            pr.get("artifact"), pr.get("verdict")))
                else:
                    L.append(
                        "- **这张执行单买入时，有 ￥{:,} 是高于基金净值付出去的**"
                        "（买入金额的 {} · 本金的 {}）——溢价面 `{}` 判 `{}`".format(
                            round(float(_paid), 2),
                            _pct_given(_ptot.get("premium_share_of_order_pct")),
                            _pct_given(_ptot.get("premium_share_of_nav_pct")),
                            pr.get("artifact"), pr.get("verdict")))
                _rows = [n for n in (pr.get("names") or [])
                         if n.get("premium_pct") is not None]
                _dear = [n for n in _rows if float(n["premium_pct"]) > 0]
                _cheap = [n for n in _rows if float(n["premium_pct"]) <= 0]
                if _dear:
                    L.append("  - 贵在谁头上："
                             + "、".join(
                                 "**{}({:+.2f}%，￥{:,.2f}，它自己近一年 {} 分位)**".format(
                                     n["symbol"], float(n["premium_pct"]),
                                     round(float(n.get("premium_paid_cny") or 0), 2),
                                     _pct_given(n.get("market_pctile")))
                                 for n in _dear))
                if _cheap:
                    L.append("  - 折价买到的 {} 只合计 **-￥{:,.2f}**（比净值便宜）".format(
                        len(_cheap),
                        round(-sum(float(n.get("premium_paid_cny") or 0)
                                   for n in _cheap), 2)))
                _st = pr.get("stress") or {}
                _own = pr.get("own") or {}
                if _st or _own:
                    _bits = []
                    # r2350: the face's value IS the signed P&L effect; the old "-￥" prefix
                    # negated it a second time ("溢价归零 -￥-918.56" live 2026-12-01).
                    if _st.get("if_premium_reverts_to_zero_cny") is not None:
                        _bits.append("溢价归零 **￥{:+,.2f}**".format(
                            round(float(_st["if_premium_reverts_to_zero_cny"]), 2)))
                    if _st.get("if_premium_reverts_to_own_median_cny") is not None:
                        _bits.append("回落到各自中位 **￥{:+,.2f}**（只吐中位以上那段）".format(
                            round(float(_st["if_premium_reverts_to_own_median_cny"]), 2)))
                    if _bits:
                        L.append("  - 压力读数（是压力，不是预测）：" + "；".join(_bits))
                _yrs = _ptot.get("years_of_backtest_return_paid")
                _cagr = _ptot.get("book_cagr_pct")
                if _yrs is not None and _cagr is not None and float(_paid) > 0:
                    L.append("  - 白话：￥{:,.0f} ≈ 这本书 {}% 年化产出的 {} 年——**先垫出去的钱**，"
                             "不是手续费；票面与净值同为 {} 那天".format(
                                 round(float(_paid), 0), _cagr, _yrs,
                                 pr.get("session") or "—"))
        elif pr.get("status") == "ok":
            # The face is fine; the ticket is not this report's ticket. Quoting it would
            # price a premium the reader is not paying (r1820 live case).
            L.append("- 溢价面这次价的是另一张票（`{}`），本报告的执行单是 `{}`"
                     "——**不是同一张，今天不印这个数**".format(
                         pr.get("ticket") or "无署名", pr.get("sheet_ticket") or "无"))
        elif pr:
            L.append("- 溢价面（这份价买得比净值贵多少）**{}**——不印数，缺面禁读成 0".format(
                pr.get("status") or "无载荷"))
        ta = eb.get("today_action") or {}
        # r1674: 「今天：不动」 was the reader's day over Friday's bar. Same one-word fix as the
        # kill-day line above, through the one implementation of the word (etf_book_ceo_page
        # .day_word) rather than a fourth copy of the same three lines.
        _word = day_word(rep.get("report_date"), ta.get("priced_bar"))
        _when = "今天" if _word == "今天" else "在 %s 那根 bar 上" % _word
        if ta.get("mode") == "hold":
            L.append(f"- {_when}：**不动**（继续持有到 {ta.get('next_trade_date')}）；"
                     f"现在换一次书=年化让出 {ta.get('cost_if_retraded_pct_per_year')}%")
        elif ta.get("mode"):
            L.append(f"- {_when}：{'**换书**' if ta.get('mode') == 'trade' else ta.get('mode')}")
        fw = eb.get("forward") or {}
        if fw.get("as_of"):
            L.append(f"- 前向账本 {fw.get('bars')} 根 bar（{fw.get('inception')}→{fw.get('as_of')}）："
                     f"NAV {fw.get('nav')} · 累计 {fw.get('since_inception_pct')}%")
        vb = eb.get("vs_basket") or {}
        if vb.get("excess_pp") is not None:
            hz = (vb.get("horizon") or {}).get("min_detectable_edge_pp") or {}
            L.append(f"- 对「四只等权」{vb.get('excess_pp')} pp（bar {vb.get('bar')}）"
                     + (f"；这个账本 6 个月能分辨的最小边际 {hz.get('6m')} pp/年"
                        "——此数只作健康检查，不构成判决" if hz.get("6m") is not None else ""))
        # r2350: every number above is a holder who never reacts.  The reader's own rule
        # ("redeem once I am X% below MY high") rides a different path -- he entered
        # late, so his high is not the book's high.  Asked here because this is the
        # section that answers "现在该不该动"; no number at all when the face is
        # missing (a missing face is not a free stop-loss, r98).
        hp = eb.get("holder_patience") or {}
        if not hp.get("present"):
            L.append("- **如果你拿不住**（自己的规则：跌到我自己的高水位就赎回）："
                     f"{hp.get('note') or '持仓耐心面未产出'}（指针 `{hp.get('path')}`）"
                     "——**读不到就不印数；别把「没读到」当成「止损不花钱」**")
        else:
            _l0p = hp.get("lag0") or {}
            _l1p = hp.get("lag1") or {}
            _prep = hp.get("pre2020") or {}

            def _hpp(v, nd=2):
                return "?" if v is None else f"{float(v):+.{nd}f}pp"

            if _l0p.get("hold_cagr") is not None:
                _stops = hp.get("grid_size") or 0
                _nrul = _l0p.get("n_rules") or 0
                L.append(
                    "- **如果你拿不住**（一套「跌到我自己的高水位 X% 就赎回」的规则：{} 档止损 × "
                    "{} 种回来方式）：一直拿住是 **{:.2f}%**/年、回撤 **{:.2f}%**（{} 根 bar）；"
                    "同一段路径上 **{} 条里触发了 {} 条，没有一条赚回来**（判词 `{}`）".format(
                        _stops, (_nrul // _stops) if _stops else 0,
                        100 * float(_l0p["hold_cagr"]),
                        100 * float(_l0p.get("hold_maxdd") or 0),
                        _l0p.get("bars") if _l0p.get("bars") is not None else "?",
                        _nrul, _l0p.get("n_fired") or 0, _l0p.get("verdict") or "?"))
                _lightp = _l0p.get("light") or {}
                _worstp = _l0p.get("worst") or {}
                if _lightp.get("rule") and _worstp.get("rule"):
                    L.append("  - 扣得最轻 `{}` **{}**/年；扣得最重 `{}` **{}**/年{}".format(
                        _lightp["rule"], _hpp(_lightp.get("gap_pp")),
                        _worstp["rule"], _hpp(_worstp.get("gap_pp")),
                        "——它 {:.1f}% 的时间在场外，那不是「止损」，是「清仓不回来」".format(
                            float(_worstp["share_out_pct"]))
                        if (_worstp.get("share_out_pct") or 0) > 90 else ""))
                _deepp = _l0p.get("deepest_follower") or {}
                if _deepp.get("rule") and _l0p.get("hold_maxdd") is not None:
                    L.append("  - **止损不一定把坑填浅**：`{}` 的读者回撤 **{:.2f}%**，比一直持有的 "
                             "{:.2f}% 更深（它在坑底换成了现金，没赶上回来的那段）".format(
                                 _deepp["rule"], 100 * float(_deepp.get("follower_maxdd") or 0),
                                 100 * float(_l0p["hold_maxdd"])))
            if _l1p.get("hold_cagr") is not None:
                L.append("  - 换成能成交的口径（次日开盘）：拿住 **{:.2f}%**/年、回撤 **{:.2f}%**，"
                         "触发的那 **{}** 条照样全部扣钱".format(
                             100 * float(_l1p["hold_cagr"]),
                             100 * float(_l1p.get("hold_maxdd") or 0),
                             _l1p.get("n_fired") or 0))
            if _prep.get("hold_cagr") is not None:
                L.append("  - **买止损本来是为了 2018 那种年份**：把同一张网放到 2020 年前那条路上"
                         "重放（{}~{}，{} 年）——拿住 **{:.2f}%**/年、回撤 **{:.2f}%**，{} 条里 "
                         "{} 条触发，只有一条赚回来且只有 **{}**/年（`{}`），最重的 `{}` 仍扣 "
                         "**{}**/年".format(
                             _prep.get("start"), _prep.get("end"), _prep.get("years"),
                             100 * float(_prep["hold_cagr"]),
                             100 * float(_prep.get("hold_maxdd") or 0),
                             _prep.get("n_rules") or 0, _prep.get("n_fired") or 0,
                             _hpp(_prep.get("best_gap_pp")), _prep.get("best_rule"),
                             _prep.get("worst_rule"), _hpp(_prep.get("worst_gap_pp"))))
            else:
                L.append("  - 买止损本来是为了 2018 那种年份：2020 年前那条路径的面没产出，"
                         "这一问不印数（缺面不读 0）")
            L.append("  - 为什么书上的「标准止损一次没触发」不能当免费通行证：那个数量的是"
                     "**书的高水位**，你的止损量的是**你的入场价**——晚入场的人比书更深，"
                     "规则会在书自己没触发的价位上把他打出去")
            # r2452: a grid that prices rules is not advice about them.  The reader who
            # came for "hold what" must not walk away thinking this face told him never
            # to stop out -- entry price, tax and stomach are not on this table.
            L.append("  - **这不是「别止损」的建议**：它量的是规则在这条冻结路径上的价钱，"
                     "不是替你做决定——你的入场价、你的税、你的心理承受都不在这张表上；"
                     "真要认亏离场，那是你自己规则的事，本面不给建议也不设线")
            L.append("  - 出处：`{}`｜cutoff {}｜generated {}".format(
                hp.get("path"), hp.get("cutoff"), hp.get("generated")))
        env = eb.get("envelope") or {}
        if env.get("status") == "ok":
            cg, md_, sh = env.get("cagr") or {}, env.get("maxdd") or {}, env.get("shares") or {}

            def _pc(v):
                return "—" if v is None else f"{float(v) * 100:.2f}%"

            L.append(f"- **运气分布**（{env.get('bars')} 根 bar × {env.get('block')} 块重抽 "
                     f"{env.get('n_resamples')} 次，截止 {env.get('evidence_cutoff')}）："
                     f"年化 p5 **{_pc(cg.get('5'))}** / p50 **{_pc(cg.get('50'))}** / "
                     f"p95 **{_pc(cg.get('95'))}**；"
                     f"最大回撤 p5 **{_pc(md_.get('5'))}** / p50 **{_pc(md_.get('50'))}**")
            if sh:
                pp = env.get("point_pctile") or {}
                L.append(f"  - 重抽里亏钱（年化≤0）的份额 {_pc(sh.get('cagr_le_zero'))} · "
                         f"跌破 -20% 的份额 {_pc(sh.get('maxdd_le_line'))} · "
                         f"点估计落在年化 {pp.get('cagr')} 分位 / 回撤 {pp.get('maxdd')} 分位")
        elif env.get("status"):
            L.append(f"- 运气分布面 {env.get('status')}——不印数（缺面禁读成 0）")
        rec = env.get("reconciliation")
        if rec:
            L.append(f"- 分布描述的是哪本书：`{rec if isinstance(rec, str) else rec.get('verdict')}`")
        br = eb.get("band_ruler") or {}
        if br.get("verdict"):
            v = br.get("verdict") or {}
            L.append(f"- 回测表三行的尺子：`{v.get('state')}`"
                     + (f"——动它的旋钮 {', '.join(v.get('dials_that_move') or [])}" if v.get("dials_that_move") else "")
                     + "（跨行比较无效，只能同列比）")
    L.append("")
    L.append("## Token 行（T-77 · L1 本地零 token/L3 云端该用就用）")
    t = rep.get("token_line") or {}
    L.append(f"- 状态面估计 {t.get('total_state_tokens_est')} · 报告面估计 {t.get('total_report_tokens_est')} · "
             f"增量 {json.dumps(t.get('delta_vs_prev'), ensure_ascii=False)[:120]} · 口径 {t.get('method')}")
    L.append("")
    L.append("> 判负与缺口照报不粉饰；三态标注（立法/生效/验收）见各票。")
    return "\n".join(L)


def run():
    os.makedirs(OUT_DIR, exist_ok=True)
    now = datetime.now()
    rep = build_report(now)
    day = rep["report_date"]
    with open(os.path.join(OUT_DIR, f"REPORT-{day}.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, default=str)
    with open(os.path.join(OUT_DIR, f"REPORT-{day}.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_md(rep))
    print(f"daily report written: REPORT-{day}.md/.json faces=5 token=1")
    return 0


def selftest():
    """Hermetic: synthetic faces -> page renders with all five faces + token line."""
    global _combat_face, _rd_face, _decision_face, _queue_face, _token_face
    global _utilization_face, _live_face, _core_spread_face, _engine_wave_face
    global _attribution_face, _stage_style_face, _zt_risk_face
    global _lane_authority_face, _lane_silence_face, _etf_book_face
    global _lane_window_face
    # ---- r1293 attribution legs: a lane history is "shared + this machine's
    # row", so a reader that prints all of it quotes other machines' samples
    # under one name (live case: bm-c's 12-row tail held 11 rows bm-a took).
    own, un = _own_samples([{"ts": "2026-11-13 07:26:07", "py_cpu_pct": 5.8,
                             "machine": "bm-c"},
                            {"ts": "2026-11-13 06:45:00", "py_cpu_pct": 4.9},
                            {"ts": "2026-11-13 05:16:00", "py_cpu_pct": 0.3,
                             "machine": "bm-a"}], "bm-c")
    assert len(own) == 1 and own[0]["py_cpu_pct"] == 5.8, own
    assert un == 1, un                       # the unsigned row belongs to nobody
    assert [s["machine"] for s in own] == ["bm-c"], own   # bm-a's row never leaks in
    own0, un0 = _own_samples([{"ts": "x", "py_cpu_pct": 1.0}], "bm-c")
    assert own0 == [] and un0 == 1, (own0, un0)   # no stamp -> empty, not "borrowed"
    assert _own_samples([], "bm-c") == ([], 0), "empty history is empty, not an error"
    # ---- A2/G4 helper legs (series tail delta, honest degrade paths)
    d = _series_tail_delta([{"date": "2026-09-01", "equity_cny": 100.0},
                            {"date": "2026-09-02", "equity_cny": 101.0}])
    assert d["status"] == "ok" and abs(d["day_pnl_cny"] - 1.0) < 1e-9, d
    assert d["prior"] == "2026-09-01" and d["asof"] == "2026-09-02"
    d2 = _series_tail_delta([["2026-09-01", 200.0], ["2026-09-02", 198.0]])
    assert d2["status"] == "ok" and abs(d2["day_pnl_cny"] - (-2.0)) < 1e-9, d2
    d3 = _series_tail_delta([{"date": "2026-09-01", "equity_cny": 100.0}])
    assert d3["status"] == "first_day" and d3["day_pnl_cny"] is None, d3
    d4 = _series_tail_delta([])
    assert d4["status"] == "no_data", d4
    d5 = _series_tail_delta([{"date": "2026-09-02", "equity_cny": 101.0,
                              "daily_ret": 0.01},
                             {"date": "2026-09-03", "equity_cny": 102.0,
                              "daily_ret": 0.0099}])
    assert abs(d5["day_ret"] - 0.0099) < 1e-9, d5  # stored face preferred
    # ---- r1153 market risk tape legs: real parquet fixture, counts + direction +
    # ladder + the honest absence path (an uncaptured forward day is not "0 members")
    import tempfile
    import pandas as pd
    tmp = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp, "data", "zt_pool"), exist_ok=True)

    def _mk(key, rows):
        pd.DataFrame(rows).to_parquet(
            os.path.join(tmp, "data", "zt_pool", f"{key}.parquet"), index=False)

    _mk("zt", [{"日期": "2026-10-28", "名称": "A", "连板数": 1},
               {"日期": "2026-10-29", "名称": "B", "连板数": 1},
               {"日期": "2026-10-29", "名称": "C", "连板数": 3},
               {"日期": "2026-10-29", "名称": "D", "连板数": 2}])
    _mk("zbgc", [{"日期": "2026-10-28"}, {"日期": "2026-10-29"},
                 {"日期": "2026-10-29"}])
    _mk("dtgc", [{"日期": "2026-10-29"}])
    f = _zt_risk_face(root=tmp)
    assert f["present"] and f["cutoff"] == "2026-10-29", f
    assert f["panels"]["zt"]["count"] == 3, f          # rows are members
    assert f["panels"]["zt"]["prev_count"] == 1, f     # direction needs the prior bar
    assert f["panels"]["strong"]["status"] == "absent", f
    assert "count" not in f["panels"]["strong"], f     # absence is never 0 members
    assert f["aligned"] is False, f                    # one panel missing = not aligned
    assert f["ladder"] == {"1": 1, "2": 1, "3": 1}, f
    assert f["top_streak"]["streak"] == 3 and f["top_streak"]["names"] == ["C"], f
    assert abs(f["seal_rate"] - 3 / 5.0) < 1e-9, f      # 涨停/(涨停+炸板)
    assert f["kill_day"] is False, f                   # 1 跌停 vs 3 涨停
    assert abs(f["down_over_up"] - 1 / 3.0) < 1e-3, f
    # ---- r1579: the kill-day rule compares two panels ON ONE SESSION, and a
    # panel whose rows stop short of its ledger must say why (asked and empty).
    _tmp2 = tempfile.mkdtemp()
    os.makedirs(os.path.join(_tmp2, "data", "zt_pool"), exist_ok=True)

    def _mk2(key, rows):
        pd.DataFrame(rows).to_parquet(
            os.path.join(_tmp2, "data", "zt_pool", f"{key}.parquet"), index=False)

    _mk2("zt", [{"日期": "2026-11-11", "名称": "A", "连板数": 2},
                {"日期": "2026-11-11", "名称": "B", "连板数": 1}])
    _mk2("zbgc", [{"日期": "2026-11-11"}])
    _mk2("dtgc", [{"日期": "2026-11-09"}])
    with open(os.path.join(_tmp2, "data", "zt_pool",
                           "collected_days.json"), "w", encoding="utf-8") as _f:
        json.dump({"zt": ["2026-11-09", "2026-11-10", "2026-11-11"],
                   "dtgc": ["2026-11-09", "2026-11-10"]}, _f)
    f2 = _zt_risk_face(root=_tmp2)
    assert f2["kill_day"] is None, f2                  # two days, no verdict
    assert f2["kill_day_unavailable"]["dtgc_cutoff"] == "2026-11-10", f2
    assert f2["panels"]["dtgc"]["asked_through"] == "2026-11-10", f2
    assert f2["panels"]["dtgc"]["empty_days"] == ["2026-11-10"], f2
    assert f2["panels"]["zbgc"].get("empty_days") is None, f2   # no ledger row
    # ---- r2349: a day the exchange ANSWERED with zero rows is a measured zero,
    # not a gap -- and it belongs to that day. Live 2026-12-01 the CEO page kept
    # printing dtgc 11-26's 5 as the newest reading while the ledger said 11-30
    # was asked and answered zero, so 涨停(11-30) vs 跌停(11-26) read "未判" on a
    # bar whose answer was already in the ledger. The two legs below pin both
    # sides: asked-and-empty moves the cutoff and carries a named 0; unasked
    # (the leg above) stays a gap and still blocks the comparison.
    with open(os.path.join(_tmp2, "data", "zt_pool",
                           "collected_days.json"), "w", encoding="utf-8") as _f:
        json.dump({"zt": ["2026-11-09", "2026-11-10", "2026-11-11"],
                   "dtgc": ["2026-11-09", "2026-11-10", "2026-11-11"]}, _f)
    f2z = _zt_risk_face(root=_tmp2)
    _dz = f2z["panels"]["dtgc"]
    assert _dz["cutoff"] == "2026-11-11" and _dz["count"] == 0, _dz
    assert _dz.get("zero_row_day") is True and _dz.get("zero_row_note"), _dz
    assert _dz["prev_cutoff"] == "2026-11-10", _dz        # the day before it, asked
    assert f2z["cutoffs"] == ["2026-11-11"], f2z        # all captured panels, one day
    assert f2z["kill_day"] is False, f2z                  # 0 跌停 vs 2 涨停
    _mk2("dtgc", [{"日期": "2026-11-11"}])              # same session again
    f3 = _zt_risk_face(root=_tmp2)
    assert f3["kill_day"] is False and "kill_day_unavailable" not in f3, f3
    assert f3["panels"]["dtgc"].get("zero_row_day") is None, f3   # real rows, no note
    # ---- r1279 freshness leg: a replica that stopped advancing must read stale,
    # not "ok".  Hermetic calendar injected (days/now), so the leg pins the rule
    # rather than today's date; emptiness/doubt reads unknown, never "current".
    _cal = ["2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02", "2026-11-03"]
    _now = datetime(2026, 11, 3, 16, 0)
    _fr_stale = _zt_tape_freshness("2026-10-29", days=_cal, now=_now)
    assert _fr_stale["status"] == ZT_FRESH_STALE, _fr_stale
    assert _fr_stale["behind_days"] == 3, _fr_stale
    assert _fr_stale["expected_last_bar_day"] == "2026-11-03", _fr_stale
    _fr_ok = _zt_tape_freshness("2026-11-03", days=_cal, now=_now)
    assert _fr_ok["status"] == ZT_FRESH_OK and _fr_ok["behind_days"] == 0, _fr_ok
    assert _zt_tape_freshness(None)["status"] == ZT_FRESH_UNKNOWN
    assert _zt_tape_freshness("2026-11-03", days=[], now=_now)["status"] \
        == ZT_FRESH_UNKNOWN, "an empty calendar is doubt, not 'up to date'"
    # ---- r1154 trajectory legs: one bar is a level, two bars are not a trend; the
    # series is the union of captured dates with per-day seal rates re-derived, and a
    # day one panel never captured stays None instead of becoming a 0
    ser = f.get("series") or []
    assert [r["date"] for r in ser] == ["2026-10-28", "2026-10-29"], ser
    assert ser[0]["zt"] == 1 and ser[0]["zbgc"] == 1 and ser[0]["dtgc"] is None, ser
    assert abs(ser[0]["seal_rate"] - 0.5) < 1e-9, ser[0]
    assert ser[1]["zt"] == 3 and ser[1]["zbgc"] == 2 and ser[1]["dtgc"] == 1, ser[1]
    assert abs(ser[1]["seal_rate"] - 3 / 5.0) < 1e-9, ser[1]
    _mk("zt", [{"日期": f"2026-09-{d:02d}", "名称": f"N{d}", "连板数": 1}
               for d in range(1, 15)])
    _p = _zt_panel_day("zt", root=tmp)
    assert len(_p["series"]) == ZT_SERIES_DAYS, _p["series"]   # window capped
    assert max(_p["series"]) == "2026-09-14", _p["series"]     # newest kept
    long_s = (_zt_risk_face(root=tmp).get("series") or [])
    assert len(long_s) == ZT_SERIES_DAYS, long_s               # union capped too
    assert long_s[-1]["date"] == "2026-10-29", long_s          # other panels' newest wins
    _mk("zt", [{"日期": "2026-10-28", "名称": "A", "连板数": 1},
               {"日期": "2026-10-29", "名称": "B", "连板数": 1},
               {"日期": "2026-10-29", "名称": "C", "连板数": 3},
               {"日期": "2026-10-29", "名称": "D", "连板数": 2}])
    assert _zt_risk_face(root=os.path.join(tmp, "nope")).get("series") is None
    empty = _zt_risk_face(root=os.path.join(tmp, "nope"))
    assert empty["present"] is False and "缺" in empty["note"], empty
    _combat_face = lambda: {
        "paper_summary": {"traders": 1, "total_equity_cny": 100, "total_positions": 2,
                          "entries_today": 2, "exits_today": 0},
        "traders": [{"trader": "T1", "capital_cny": 1000000, "positions": 2, "dd": -0.01, "guard": "shadow"}],
        "account_families": [{"family": "AGGR", "account": "AGGR-X", "equity_cny": 1000001, "state_label": "ok"}],
        "market_clock": {"asof": "2026-09-24", "clock_cell": "ORANGE_COOL",
                         "position_cap_ladder": 0.5, "active_sleeves": ["chop-corps on duty"]},
        "marks_asof": "2026-09-24",
    }
    _rd_face = lambda now: {"commits_24h": 3, "result_jsons_landed_24h": 5, "digests_landed_24h": 1,
                            "prereg_md_touched_24h": 2, "compute_audit_latest": {"cpu_pct": 90},
                            "watermark_verdict": "loaded_ok", "pool_keys_n": 2, "batch_in_flight": True}
    _decision_face = lambda n=6: ["- 2026-09-26 09:47 · test-decision · reason · ptr"]
    _queue_face = lambda: [{"id": "T-X", "status": "open", "type": "t", "immediate": True, "owner": ""}]
    _token_face = lambda: {"total_state_tokens_est": 1000, "total_report_tokens_est": 500,
                           "delta_vs_prev": {}, "method": "bytes/3.5 est"}
    _utilization_face = lambda now: {
        "machines": {"bm-c": {"latest_ts": "2026-09-26 10:00:00",
                              "py_pct": 4.2, "cpu_pct": 23.0, "ready": 2,
                              "streak_min": None, "verdict": "FLAG:supply_floor",
                              "py_series_tail": [("10:00", 4.2), ("09:50", 3.1)],
                              "today_samples": 2, "today_floor_ok": 0,
                              "today_sla_flags": 0, "today_supply_gap_flags": 0}},
        "fill_ledger": "T-107 slice-2 pending -- honest label",
        "canon": "O-20260928-1614 sec.6"}
    _live_face = lambda day: {
        "status": "ok", "day": "2026-09-26", "state": "ORANGE",
        "rung": "ORANGE", "cap": 0.5, "heat": "COOL",
        "clock_cell": "ORANGE_COOL", "members": 6,
        "md_link": f"../live_usage/LIVE-2026-09-26.md"}
    _core_spread_face = lambda day: {
        "day": "2026-09-26",
        "machines": {"bm-a": {"batches_judged": 2, "core_seconds": 330.0,
                              "wall_seconds": 60.0, "effective_cores": 5.5,
                              "single_core_burn": 1, "multicore_burn": 1,
                              "too_short": 0, "last_ts": "x"},
                     "bm-b": {"batches_judged": 0, "core_seconds": 0.0,
                              "wall_seconds": 0.0, "effective_cores": None,
                              "single_core_burn": 0, "multicore_burn": 0,
                              "too_short": 0, "last_ts": None,
                              "audit_window": {"readable": True, "window_min": 60.0,
                                               "audit_batches": 0,
                                               "audit_ts": "2026-09-26 09:00:00"}},
                     "bm-c": {"batches_judged": 0, "core_seconds": 0.0,
                              "wall_seconds": 0.0, "effective_cores": None,
                              "single_core_burn": 0, "multicore_burn": 0,
                              "too_short": 0, "last_ts": None,
                              "audit_window": {"readable": False, "window_min": 60.0,
                                               "audit_batches": 0,
                                               "audit_ts": None}}},
        "canon": "T-134 s4"}
    _engine_wave_face = lambda: {
        "present": True, "last_registered": 113, "last_owner": "bm-c",
        "next_registration": 114, "next_seatable": 115,
        "chain_head": 610948, "k": 244320,
        "waves": [{"wave": 111, "owner": "bm-b", "a": None, "b_exit": None,
                   "shards_done": 12, "shards_total": 12,
                   "finalize_landed": True, "ledger_total": 610348,
                   "merged_mu": -0.0927, "merged_sigma": 0.2448, "k": 244200},
                  {"wave": 112, "owner": "bm-a", "a": None, "b_exit": None,
                   "shards_done": 12, "shards_total": 12,
                   "finalize_landed": True, "ledger_total": 610948,
                   "merged_mu": -0.0928, "merged_sigma": 0.2449, "k": 244320},
                  {"wave": 113, "owner": "bm-c", "a": None, "b_exit": None,
                   "shards_done": 12, "shards_total": 12,
                   "finalize_landed": False}],
        "seats": [{"wave": 114, "machine": "bm-a"}]}
    _attribution_face = lambda now: {
        "status": "ok", "asof": "2026-09-26", "report_day": "2026-09-26",
        "asof_note": "面板 marks asof=2026-09-26（当日 bar 未出=前交易日口径，如实标注）",
        "paper6": {"rows": [
            {"trader": "T1", "equity_cny": 1001000.0, "day_pnl_cny": 1000.0,
             "day_ret": 0.001, "status": "ok",
             "top_position": {"symbol": "511010", "unrealized_pnl_cny": 390.31}},
            {"trader": "T2", "equity_cny": 999000.0, "day_pnl_cny": None,
             "day_ret": None, "status": "no_prior_export",
             "status_label": "前值 export 件缺"}],
            "asof": "2026-09-26", "prior": "2026-09-25",
            "family_day_pnl_cny": 1000.0},
        "families": [
            {"family": "AGGR", "label": "进攻族", "n": 2, "asof": "2026-09-26",
             "family_day_pnl_cny": -500.0, "missing_n": 1, "rows": [
                 {"account": "AGGR-X", "status": "ok", "asof": "2026-09-26",
                  "prior": "2026-09-25", "day_pnl_cny": -500.0, "day_ret": -0.005,
                  "equity_cny": 995000.0},
                 {"account": "AGGR-Y", "status": "first_day", "asof": "2026-09-26",
                  "prior": None, "day_pnl_cny": None, "day_ret": None,
                  "equity_cny": 1000000.0}]},
            {"family": "SYSV1", "label": "路由族", "n": 1, "asof": "2026-09-26",
             "family_day_pnl_cny": 117.0, "missing_n": 0, "rows": [
                 {"account": "SYSTEM-V1", "status": "ok", "asof": "2026-09-26",
                  "prior": "2026-09-25", "day_pnl_cny": 117.0, "day_ret": 0.000117,
                  "equity_cny": 1000117.0, "state": "ORANGE", "w_eff": 0.3,
                  "pure_sleeve": False,
                  "route": {"rev_osc": 0.3, "trend": 0.1, "lowvol": 0.1, "cash": 0.5}}]},
            {"family": "ALLOC", "label": "配置族", "n": 0, "asof": None,
             "family_day_pnl_cny": None, "missing_n": 0, "rows": []}],
        "grand_day_pnl_cny": 617.0, "accounts_attributed": 3,
        "accounts_missing": 2,
        "method_note": "日对日差分=各面自带序列尾两行/六员逐日 export 链（聚合面零新判据）",
        "leg_note": "六员=一员一腿；AGGR/ALLOC/GRID=一账户一腿；SYSV1=route 腿权重面",
    }
    _zt_risk_face = lambda day=None, root=None: {
        "present": True, "cutoff": "2026-09-26", "cutoffs": ["2026-09-26"],
        "aligned": True,
        "panels": {
            "zt": {"label": "涨停池", "status": "ok", "count": 39,
                   "prev_cutoff": "2026-09-25", "prev_count": 44},
            "dtgc": {"label": "跌停池", "status": "ok", "count": 141,
                     "prev_cutoff": "2026-09-25", "prev_count": 35},
            "zbgc": {"label": "炸板池", "status": "ok", "count": 25,
                     "prev_cutoff": "2026-09-25", "prev_count": 20},
            "strong": {"label": "强势池", "status": "ok", "count": 119,
                       "prev_cutoff": "2026-09-25", "prev_count": 100}},
        "seal_rate": 0.6094, "down_over_up": 3.615, "kill_day": True,
        "ladder": {"1": 33, "2": 4, "3": 1, "4": 1},
        "top_streak": {"streak": 4, "n": 1, "names": ["TEST股份"]},
    }
    _stage_style_face = lambda: {
        "present": True, "cutoff": "2026-10-19",
        "window": {"lo": "2013-04-01", "hi": "2026-10-19", "bars": 3290},
        "reading": "UNSUPPORTED (honest negative)",
        "rule": "prereg sec.3/4 P4: best combo sharpe >= U-divlowvol + 0.10",
        "best_combo": {"cell": "C1", "sharpe_x1": 1.082985},
        "best_unconditional": {"face": "U-divlowvol", "sharpe_x1": 1.208542},
        "margin": -0.125557,
        "attribution": "combo gains trace to the divlowvol sleeve it already holds",
        "cells": ["C1", "C2", "U-divlowvol"],
        "state_days": {"BEAR": 786, "BULL": 201},
        "best_by_state": {"BEAR": {"cell": "U-EW", "sharpe": 0.11, "n_days": 786},
                          "BULL": {"cell": "C1", "sharpe": 2.98, "n_days": 201}},
    }
    _lane_authority_face = lambda root=None: {
        "present": True, "as_of": "2026-09-26T10:00:00", "verdict": "host_down",
        "sentence": "9 条在役车道里有 6 条的数字不在本机盘上：6 条在 bm-b 的盘上"
                    "（12.3h 未报到）；留在本机盘上的 3 条里 2 条可核实，1 条连署名都没有。",
        "n_lanes": 9, "n_offhost": 6, "n_here": 3, "n_auditable_here": 2,
        "n_unsigned_here": 1,
        "groups": [{"machine": "bm-b", "lanes": ["heat", "repo"], "n": 2,
                    "alive": False, "age_h": 12.3,
                    "last_seen": "2026-09-25T22:00:00+08:00"}],
        "offhost_lanes": ["heat", "repo"], "labels": {"heat": "他机本地副本"},
        # r1273 fixture: a copy on this disk that lags the lane's own tail
        "local_replicas": {
            "n_lagging": 1, "n_readable": 2,
            "lanes": [{"lane": "moneyflow", "local_tail": "2026-10-13",
                       "certified_tail": "2026-11-06", "behind_days": 18}],
            "sentence": "本机副本落后：5 条可读面板里有 1 条读到的不是车道认证的那一天的数"}}
    # r1519: the window row's sentence must come from the producer -- a fixture
    # that spells its own wording would keep passing after the two drifted.
    import data_lane_freshness as _dlf_self
    _win_row = {"lane": "sina_mf", "tail": "2026-10-26", "days_behind": 11,
                "window_trading_days": 20, "sessions_left": 10,
                "verdict": "in_sync"}
    _lane_window_face = lambda root=None: {
        "present": True, "as_of": "2026-09-26T10:00:00", "n": 1,
        "windows": [dict(_win_row,
                         sentence=_dlf_self.window_sentence(_win_row))]}
    rep = build_report(datetime(2026, 9, 26, 10, 0, 0))
    md = render_md(rep)
    for marker in ("一、实战面", "二、CEO 实盘使用面（T-105 直达）", "三、研发面",
                   "四、决策面", "五、明日队列", "Token 行", "ORANGE_COOL",
                   "六、算力利用率", "T-107 slice-2 pending", "FLAG:supply_floor",
                   "实盘一页纸直达", "核分布/并行效率三机对照（T-134 s4",
                   "有效核 5.5", "单核红牌 1", "有效核 N/A",
                   "当日零发射·采样器健康（近60min窗 0 批）",
                   "采样器读出不可用（compute_audit 面如实标注）",
                   "候选产线 · 常青 N1 波链", "链头 610948 runs",
                   "合并池 K 244320", "注册尾 W113（bm-c）",
                   "W111 bm-b 12/12 账落", "W113 bm-c 12/12 账待落",
                   "已占席 W114（bm-a）", "下一可席 W115",
                   "七、盈亏归因日账（A2 · G4 · 按 sleeve/腿）",
                   "面板 marks asof=2026-09-26（当日 bar 未出=前交易日口径，如实标注）",
                   "纸盘六员", "日 PnL 合计 1,000.00 CNY",
                   "T1: 日 PnL 1,000.00（+0.1000%）",
                   "持仓浮盈 top 511010 390.31（自入场累计）",
                   "前值 export 件缺",
                   "AGGR 进攻族", "AGGR-X: 日 PnL -500.00（-0.5000%）",
                   "AGGR-Y: 日 PnL N/A(缺数据)", "首日无前值", "缺数据 1 账户",
                   "SYSV1 路由族", "SYSTEM-V1: 日 PnL 117.00",
                   "路由 rev_osc 30%/trend 10%/lowvol 10%/cash 50%",
                   "w_eff 0.3", "跨族日 PnL 总计", "617.00 CNY",
                   "可归因账户 3 · 缺数据 2", "腿级注记",
                   "八、阶段×风格组合面", "UNSUPPORTED (honest negative)",
                   "C1 sharpe 1.082985 vs 无条件 U-divlowvol 1.208542",
                   "margin -0.1256", "各阶段态最优袖", "BULL **C1** +2.98（201d）",
                   "九、市场风险面", "四面同为 **2026-09-26**",
                   "**涨停池 39**（前 2026-09-25 44，-5）",
                   "**跌停池 141**（前 2026-09-25 35，+106）",
                   "封板率 60.9%", "连板梯队：1 板 33 / 2 板 4 / 3 板 1 / 4 板 1",
                   "最高 **4 连板**（1 只）：TEST股份", "跌停/涨停 = **3.615**",
                   "记为**杀跌日**（bar 2026-09-26）是"):
        assert marker in md, marker
    # r1162: the authorship section must print the board's OWN sentence, and an
    # absent/garbled board must read absent -- never an empty attribution table
    assert rep["lane_authority"]["sentence"] in md
    # r1273: the copy on THIS disk is a second question from whose disk the
    # numbers are on, and the report must print the board's own sentence for it.
    assert (rep["lane_authority"].get("local_replicas") or {}).get("sentence") in md, \
        "local-copy lag sentence not printed"
    assert "本机副本落后" in md, "local-copy section missing"
    # r1519: the contract that makes an `in_sync` lane green while 11 official
    # days are missing must reach this page, printed from the producer.
    assert _dlf_self.window_sentence(_win_row) in md, \
        "window contract sentence not printed"
    assert "滚动窗合同" in md, "window section header missing"
    _saved_lw = _lane_window_face
    _lane_window_face = lambda root=None: {"present": True, "windows": [], "n": 0}
    _md_nw = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _lane_window_face = lambda root=None: {
        "present": False, "note": "车道新鲜度板未产出（fixture）——如实标注"}
    _md_lw_absent = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _lane_window_face = _saved_lw
    assert "没有以滚动窗判绿的车道" in _md_nw, \
        "an empty window set must be stated, not left blank"
    assert "滚动窗合同" not in _md_nw, \
        "empty window set still printed the window section"
    assert "车道新鲜度板未产出（fixture）" in _md_lw_absent, \
        "absent board was not printed"
    assert "滚动窗合同" not in _md_lw_absent, \
        "absent board leaked a window section"
    _saved_la = _lane_authority_face
    _lane_authority_face = lambda root=None: {
        "present": False, "note": "车道归属面未产出（fixture）——如实标注"}
    _md_absent = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _lane_authority_face = _saved_la
    assert "车道归属面未产出（fixture）" in _md_absent, "absent authorship not printed"
    assert "6 条在 bm-b" not in _md_absent, "absent board leaked a stale sentence"
    # r1206: the silence section prints the producer's OWN sentence, and an
    # absent face reads absent -- a missing history must not read as "no stall"
    _saved_ls = _lane_silence_face
    _lane_silence_face = lambda: {
        "present": True, "verdict": "OPEN_SILENCE", "threshold_min": 90,
        "generated": "2026-11-01T12:48:00",
        "sentence": "bm-a: 86 rounds in 3d, median gap 10.0 min, 8 unexplained "
                    "gap(s) over 90 min; still open since 2026-11-01T08:00.",
        "open_gap": {"since": "2026-11-01T08:00", "unexplained_low_min": 279.0,
                     "unexplained_high_min": 288.0}}
    _md_ls = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _lane_silence_face = lambda: {
        "present": False, "note": "静默史面未产出（fixture）——如实标注"}
    _md_ls_absent = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _lane_silence_face = _saved_ls
    assert "still open since 2026-11-01T08:00" in _md_ls, \
        "present silence face did not reach the report"
    assert "279.0–288.0" in _md_ls, "the open gap was not priced in the report"
    assert "静默史面未产出（fixture）" in _md_ls_absent, \
        "absent silence face was not printed"
    assert "still open since" not in _md_ls_absent, \
        "absent face leaked a stale sentence"
    # r1218: the ETF book reaches the report through the payload the CEO page is
    # rendered from (one price source). A face that is missing from that payload
    # must read "cannot verify" -- never a stale number, never 0.
    _saved_eb = _etf_book_face
    _etf_book_face = lambda: {
        "status": "ok", "priced_bar": "2026-10-30", "book_decided_at": "2026-10-14",
        "next_rebalance_date": "2026-11-11", "capital_cny": 1000000.0,
        "book_amount_cny": 470208.47, "cash_amount_cny": 529791.53, "n_hold": 5,
        "k_now": 0.47149,
        "today_action": {"mode": "hold", "next_trade_date": "2026-11-11",
                         "cost_if_retraded_pct_per_year": 18.86},
        "forward": {"bars": 6, "inception": "2026-10-23", "as_of": "2026-10-30",
                    "nav": 1.0086, "since_inception_pct": 0.8599},
        "vs_basket": {"bar": "2026-10-30", "excess_pp": 1.8541,
                      "horizon": {"min_detectable_edge_pp": {"6m": 33.5}}},
        "envelope": {"status": "ok", "bars": 1652, "block": 20, "n_resamples": 2000,
                     "evidence_cutoff": "2026-10-30",
                     "cagr": {"5": 0.0315, "50": 0.0956, "95": 0.1633},
                     "maxdd": {"5": -0.2095, "50": -0.1323},
                     "shares": {"cagr_le_zero": 0.004, "maxdd_le_line": 0.064},
                     "point_pctile": {"cagr": 50.3, "maxdd": 66.1},
                     "reconciliation": "same_object"},
        "band_ruler": {"status": "ok", "verdict": {
            "state": "ROWS_NOT_COMPARABLE",
            "dials_that_move": ["ordering", "universe", "window"]}},
        "feed_status": "current", "feed_lag_days": 0}
    _md_eb = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    for _m in ("## 十二、ETF 那本账", "定价日 2026-10-30", "下一次调仓 2026-11-11",
               "今天：**不动**", "470208.47", "运气分布", "9.56%", "0.40%",
               "`ROWS_NOT_COMPARABLE`", "`same_object`"):
        assert _m in _md_eb, _m
    # ---- r2350 patience legs: 十二 tells the reader what to hold, so it must also say
    # what his OWN rule costs.  Three legs: numbers when the face is there; a reason
    # (never the words "stop-loss is free") when it is not; and the pre-2020 half must
    # not borrow the post-2020 verdict when it has not been computed.
    _hp_present = {
        "present": True, "path": "results/etf_book_holder_patience.json",
        "generated": "2026-12-01T04:11:29+08:00", "cutoff": "2026-11-30", "grid_size": 5,
        "lag0": {"verdict": "EVERY_RULE_IN_THE_GRID_COSTS", "hold_cagr": 0.113747,
                 "hold_maxdd": -0.102129, "bars": 1673, "n_rules": 20, "n_fired": 8,
                 "light": {"rule": "stop10_cool21", "gap_pp": -0.42},
                 "worst": {"rule": "stop5_never", "gap_pp": -12.4, "share_out_pct": 99.1},
                 "deepest_follower": {"rule": "stop8_never", "follower_maxdd": -0.153}},
        "lag1": {"hold_cagr": 0.1102, "hold_maxdd": -0.1035, "n_fired": 8},
        "pre2020": {"start": "2015-01-06", "end": "2019-12-31", "years": 5.0,
                    "hold_cagr": 0.059787, "hold_maxdd": -0.14, "n_rules": 20,
                    "n_fired": 16, "best_rule": "stop10_cool63", "best_gap_pp": 0.4813,
                    "worst_rule": "stop12_never", "worst_gap_pp": -6.1751},
        "pre2020_present": True}
    _eb_base = _etf_book_face()
    _etf_book_face = lambda: dict(_eb_base, holder_patience=_hp_present)
    _md_hp = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    assert "如果你拿不住" in _md_hp, "the report never told the reader what his own rule costs"
    assert "20 条里触发了 8 条，没有一条赚回来" in _md_hp, _md_hp[:600]
    assert "11.37%" in _md_hp and "10.21%" in _md_hp, "the hold baseline was dropped"
    assert "`stop5_never` **-12.40pp**/年" in _md_hp, "the worst rule's cost was dropped"
    assert "`stop8_never` 的读者回撤 **-15.30%**" in _md_hp, "the deeper-hole reading was dropped"
    assert "2015-01-06~2019-12-31" in _md_hp, "the pre-2020 window was dropped"
    assert "`stop12_never` 仍扣 " in _md_hp, "the pre-2020 worst rule was dropped"
    assert "书的高水位" in _md_hp and "你的入场价" in _md_hp, \
        "the report dropped the reason a 'never fired' backtest stop is not free"
    # r2452: a grid that prices stop rules must say it is not advice about them.  The
    # qualifier rides WITH the verdict, and an absent face prints no such advice at all
    # (a face that could not be read must not tell the reader "don't stop out").
    assert "这不是「别止损」的建议" in _md_hp, \
        "the report priced stop rules without saying it is not advice to never stop out"
    # a missing face prints a reason -- and never a number about stop-losses
    _etf_book_face = lambda: dict(_eb_base, holder_patience={
        "present": False, "path": "results/etf_book_holder_patience.json",
        "note": "持仓耐心面未产出（缺面不读 0）"})
    _md_hp_absent = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    assert "止损不花钱" in _md_hp_absent and "未产出" in _md_hp_absent, \
        "an absent patience face was not labelled"
    assert "没有一条赚回来" not in _md_hp_absent, "an absent patience face printed a verdict"
    assert "-12.40pp" not in _md_hp_absent, "an absent patience face leaked a number"
    assert "这不是「别止损」的建议" not in _md_hp_absent, \
        "an absent patience face still gave advice about stopping out"
    # pre-2020 half missing: that question prints no number, and does not borrow the
    # post-2020 verdict for itself
    _etf_book_face = lambda: dict(_eb_base, holder_patience=dict(
        _hp_present, pre2020=None, pre2020_present=False))
    _md_hp_nopre = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    assert "2020 年前那条路径的面没产出" in _md_hp_nopre, "the missing pre-2020 half was silent"
    assert "6.1751" not in _md_hp_nopre and "0.4813" not in _md_hp_nopre, \
        "the missing pre-2020 half printed numbers anyway"
    assert "没有一条赚回来" in _md_hp_nopre, "the post-2020 reading vanished with the pre-2020 half"
    # ---- r1823 premium legs: the reader's report says how much of the price is paid
    # above NAV, in percent-not-fraction, and refuses to quote a premium the payload
    # priced off a different ticket (r1820: equal fields, different trip).
    _prem_ok = {
        "status": "ok", "artifact": "results/etf_book_premium_leak.json",
        "ticket": "TICKET-2026-10-30.json", "sheet_ticket": "TICKET-2026-10-30.json",
        "ticket_matches_sheet": True, "session": "2026-10-30",
        "ticket_session": "2026-10-30", "session_match": True,
        "verdict": "ENTRY_PREMIUM_WARN",
        "totals": {"n_names": 5, "n_verified": 5, "premium_paid_cny": 5215.43,
                   "premium_share_of_order_pct": 1.2076,
                   "premium_share_of_nav_pct": 0.5215,
                   "book_cagr_pct": 12.45, "years_of_backtest_return_paid": 0.1},
        "own": {"revert_to_own_median_cny": 4183.31},
        "stress": {"if_premium_reverts_to_zero_cny": -5215.43,
                   "if_premium_reverts_to_own_median_cny": -4183.31},
        "names": [{"symbol": "159655", "premium_pct": 7.5155,
                   "premium_paid_cny": 6038.84, "market_pctile": 98.78,
                   "status": "OK"},
                  {"symbol": "510760", "premium_pct": -0.2562,
                   "premium_paid_cny": -221.76, "market_pctile": 22.13,
                   "status": "OK"},
                  {"symbol": "512040", "premium_pct": -0.0414,
                   "premium_paid_cny": -35.80, "market_pctile": 63.84,
                   "status": "OK"},
                  {"symbol": "513690", "premium_pct": -0.3735,
                   "premium_paid_cny": -323.79, "market_pctile": 9.94,
                   "status": "OK"},
                  {"symbol": "159519", "premium_pct": -0.1379,
                   "premium_paid_cny": -242.06, "market_pctile": 31.42,
                   "status": "OK"}]}
    _eb_prem = {"status": "ok", "priced_bar": "2026-10-30", "n_hold": 5,
                "book_amount_cny": 470208.47, "capital_cny": 1000000.0,
                "cash_amount_cny": 529791.53,
                "order": [{"symbol": "159655", "lots": 446, "amount_cny": 86390.2,
                           "price": 1.937, "class_zh": "跨境"},
                          {"symbol": "510760", "lots": 693, "amount_cny": 86347.8,
                           "price": 1.246, "class_zh": "A股"}],
                "premium": _prem_ok}
    _etf_book_face = lambda: _eb_prem
    _md_p = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    # r1784 shape: "这张执行单" needs a referent the report itself prints
    assert "446 手" in _md_p and "159655" in _md_p, "the sheet's own rows never reached the report"
    assert "5,215.43" in _md_p, "the premium the reader pays never reached the report"
    # 7.5155 is 7.5155%, not 751.55% (r1775) and not "1.21%%" (double-formatted)
    assert "1.21%" in _md_p and "121.0%" not in _md_p and "1.21%%" not in _md_p, _md_p[:400]
    assert "7.52%" in _md_p and "751.5%" not in _md_p, "the premium face's percent was scaled"
    assert "823.41" in _md_p, "the offsetting discounts were dropped"
    assert "4,183.31" in _md_p, "the own-median stress read was dropped"
    # a face priced off another ticket prints the refusal, never the number
    _eb_prem2 = dict(_eb_prem)
    _eb_prem2["premium"] = dict(_prem_ok, ticket="TICKET-2026-10-29.json",
                                ticket_matches_sheet=False)
    _etf_book_face = lambda: _eb_prem2
    _md_p2 = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    assert "不是同一张" in _md_p2, "two different tickets read as one sheet"
    assert "5,215.43" not in _md_p2, "a premium priced off another ticket leaked a number"
    # a face with no verifiable total prints a reason, never 0
    _eb_prem3 = dict(_eb_prem)
    _eb_prem3["premium"] = dict(_prem_ok,
                                totals={"n_names": 5, "n_verified": 0,
                                        "premium_paid_cny": None})
    _etf_book_face = lambda: _eb_prem3
    _md_p3 = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    assert "不印数" in _md_p3 and "5,215.43" not in _md_p3, "an unverified premium read as fine"
    # r2350: a ticket bought at a DISCOUNT is not "paid above NAV". Live 2026-12-01 the
    # total was -918.56 and the page said "有 ￥-918.56 是高于基金净值付出去的", then
    # negated the stress lines a second time ("-￥-918.56"). Both are sign claims.
    _prem_disc = dict(_prem_ok,
                      totals={"n_names": 5, "n_verified": 5, "premium_paid_cny": -918.56,
                              "premium_share_of_order_pct": -0.21,
                              "premium_share_of_nav_pct": -0.09,
                              "book_cagr_pct": 12.14, "years_of_backtest_return_paid": -0.02},
                      stress={"if_premium_reverts_to_zero_cny": 918.56,
                              "if_premium_reverts_to_own_median_cny": 946.70})
    _etf_book_face = lambda: dict(_eb_prem, premium=_prem_disc)
    _md_disc = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    assert "比基金净值少付了 ￥918.56" in _md_disc, "a discount was printed as an overpay"
    assert "高于基金净值付出去" not in _md_disc, "a discount still read as paid above NAV"
    assert "-￥-" not in _md_disc, "the stress lines were negated twice"
    assert "溢价归零 **￥+918.56**" in _md_disc, "the signed stress reading was dropped"
    assert "先垫出去的钱" not in _md_disc, "a discount was called money paid up front"
    _etf_book_face = _saved_eb
    _etf_book_face = lambda: {"status": "unreadable", "detail": "boom"}
    _md_eb_bad = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _etf_book_face = _saved_eb
    assert "无法核验" in _md_eb_bad, "an unreadable book face read as fine"
    assert "470208.47" not in _md_eb_bad, "an unreadable book face leaked a number"
    # the absent sub-face must not print a zero where the producer had none
    _etf_book_face = lambda: {"status": "ok", "priced_bar": "2026-10-30"}
    _md_eb_none = render_md(build_report(datetime(2026, 9, 26, 10, 0, 0)))
    _etf_book_face = _saved_eb
    assert "运气分布面 None" not in _md_eb_none, "absent envelope printed as a value"
    assert "NAV None" not in _md_eb_none, "absent forward ledger printed as a value"
    assert rep["combat"]["traders"][0]["trader"] == "T1"
    assert rep["report_date"] == "2026-09-26"
    assert rep["live_usage"]["status"] == "ok"
    assert rep["pnl_attribution"]["grand_day_pnl_cny"] == 617.0
    print("daily_report selftest: PASS (5 faces + token line + clock cell "
          "+ A2/G4 attribution ledger legs + r1823 premium-to-reader legs "
          "+ r2350 patience legs)")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "run":
        sys.exit(run())
    print("usage: run | selftest", file=sys.stderr)
    sys.exit(2)
