# -*- coding: utf-8 -*-
"""data_lane_freshness.py -- one board: which forward data lanes are behind.

WHY (r1156): exchange_calendar_audit (r1286) gave ONE panel an independent
reference and a verdict. Every other forward-accumulation lane still decides
"am I late?" from its own bytes, so a lane that stops produces no error at all:
it simply stops writing files and every caller keeps reading yesterday's tail.
The 2026-10-30 measurement is the proof -- popularity (heat) last wrote
2026-10-20, moneyflow stopped 2026-10-19 at a source block, options at
2026-09-30, while every S6 leg returned rc=0 and no page mentioned any of it.
A heat day is not recoverable: the rank list is live and rolling.

So: one registry, one rule (the official trading calendar is the reference, the
lane's own tail is the measurement), one page. The board never fixes a lane and
never invents a number -- a lane with no artifact reads `absent`, not 0.

Design notes:
  - the calendar and the 15:30 expectation boundary are IMPORTED from
    exchange_calendar_audit, never re-derived (r1290 class: two faces, one rule)
  - a lane is described by a declarative entry, not by per-lane code, so adding
    a lane is one dict; `kind` selects the tail extractor
  - `external` lanes carry the verdict of the face that already audits them and
    the board re-judges the same tail anyway; disagreement is printed rather
    than averaged away
  - exit 0 = board computed (even when lanes are behind: this is a descriptive
    face, the attention signal lives in the JSON verdict + dashboard row),
    exit 2 = mechanism failure (no calendar / unreadable registry artifact)
"""
import argparse
import datetime as dt
import fnmatch
import importlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.exchange_calendar_audit import (  # noqa: E402
    CAL_PATH, CLOSE_ACCEPT_TIME, load_calendar, expected_last_day)

try:                                     # whose lane is it (single source, R31)
    from config.lane_io import lane_host as _lane_host, machine_id as _machine_id
except Exception:                        # pragma: no cover - fail-open, disclosed
    _lane_host = None
    _machine_id = lambda: "unknown"      # noqa: E731

OUT_PATH = os.path.join(ROOT, "results", "data_lane_freshness.json")
MD_PATH = os.path.join(ROOT, "docs", "data_lanes", "FRESHNESS.md")
MACHINES_DIR = os.path.join(ROOT, "fleet", "machines")
# A lane can only be certified by a host that is still reporting. The loop runs
# every few minutes, so two hours of silence on the owning machine means nobody
# is collecting, not that the copy on this disk is authoritative.
HOST_DOWN_H = 2.0
# D-20261108-14: the certification line (2h) and the silence alarm (24h) answer
# different questions. 2h = "can this host vouch for the row it wrote?"; 24h =
# "has the owner stopped reporting at all?" -- reported separately.
HOST_SILENT_H = 24.0
# r1732: how many members of a stale cohort the page spells out before "..." --
# the full list stays in the audited face, the page has to stay readable.
STALE_COHORT_SHOW = 8

DAY8_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})\.json$")
# envelope keys that name the machine whose data the number describes
REPORTER_KEYS = ("machine", "lane_machine", "reporter", "writer")

# ---------------------------------------------------------------- registry
# kind:
#   day_files  `dir` holds one file per trading day named YYYYMMDD.json
#   zt_days    data/zt_pool/collected_days.json ({face: [iso days]})
#   status     one status envelope with a dotted date key
#   external   a lane audited by another face: tail_key is read from it, and
#              its own verdict travels as `cited_verdict` for cross-checking
LANES = [
    {"lane": "heat", "dept": "data", "owner": "bm-a", "writer": "update_heat",
     "kind": "status", "path": "results/heat_update_status.json",
     "key": "latest_snapshot",
     "fallback_day_files": "data/heat/popularity",
     "fatal_loss": "a missed day is permanent: the guba rank is a live rolling "
                   "list with no retrievable history (HEAT_ATTENTION_SPEC §1)"},
    {"lane": "zt_pool", "dept": "data", "owner": "bm-a",
     "writer": "update_zt_pool", "kind": "zt_days",
     "path": "data/zt_pool/collected_days.json",
     "fatal_loss": "pool day slices are terminal at the close; no superset arrives later"},
    {"lane": "lhb", "dept": "data", "owner": "bm-a", "writer": "update_lhb",
     "kind": "status", "path": "results/lhb_update_status.json", "key": "cutoff"},
    {"lane": "lhb_inst", "dept": "data", "owner": "bm-c",
     "writer": "update_lhb_inst", "kind": "status",
     "path": "results/lhb_inst_update_status.json", "key": "cutoff",
     "fatal_loss": "vendor re-serves the range on later pulls, so a missed month is recoverable by moving FIRST_DATE; the panel is append-only by key"},
    {"lane": "futures", "dept": "data", "owner": "bm-a", "writer": "update_futures",
     "kind": "status", "path": "results/futures_update_status.json", "key": "data_cutoff",
     "panel_csv": {"dir": "data/futures_daily", "pattern": "*.csv"}},
    {"lane": "repo", "dept": "data", "owner": "bm-a", "writer": "update_repo",
     "kind": "status", "path": "results/repo_update_status.json", "key": "data_cutoff",
     "panel_csv": {"dir": "data/repo_daily", "pattern": "*.csv"},
     "arrival_face": "results/repo_quote_arrival.json"},
    {"lane": "moneyflow", "dept": "data", "owner": "bm-a",
     "writer": "update_moneyflow", "kind": "status",
     "path": "results/moneyflow_update_status.json", "key": "panel.cutoff",
     # r1566: the same declaration sina_mf carries. update_moneyflow's own gate is "panel
     # complete AND its cutoff no more than 20 trading days behind" -> no-op, so a panel one
     # session behind is the lane working as designed. Judged against every official day
     # since its tail, this row printed `behind_1d` every single day -- a flag nobody can
     # act on, printed beside flags that do need an action (E318 family).
     "window_trading_days": 20,
     "window_basis": "采集器自己的 no-op 规则：只有面板尾部落后超过 20 个交易日才刷新",
     "panel_csv": {"dir": "data/moneyflow/per", "pattern": "*.csv"}},
    {"lane": "astock_daily", "dept": "data", "owner": "bm-b",
     "writer": "update_astock_daily", "kind": "status",
     "path": "results/astock_daily_update_status.json", "key": "panel.cutoff",
     "panel_csv": {"dir": "data/astock_daily/per", "pattern": "*.csv"}},
    {"lane": "options", "dept": "data", "owner": "bm-a", "writer": "update_options",
     "kind": "status", "path": "results/options_update_status.json",
     "key": "panel.max_collected",
     # the chain's own stdout says this face is closed: "options face closed per
     # O-20261009-1105 (consumer audit: historical wave-2 batch only, zero
     # forward)". Without this line the board cries wolf on a face that was
     # deliberately stopped -- and a false alarm is what makes an alert useless.
     "retired": "O-20261009-1105 -- the options face is closed; the panel is a "
                "historical wave-2 batch with no forward accumulation"},
    {"lane": "etf_panel", "dept": "data", "owner": "bm-a",
     "writer": "update_etf_daily", "kind": "external",
     "path": "results/data_lag_audit.json", "tail_key": "panel.effective_cutoff",
     "verdict_key": "verdict", "audited_by": "exchange_calendar_audit (E136)"},
    # r1266: this row said `writer: None`, so the board's hostage section told
    # readers "the row reads another face rather than a collector of its own, so
    # there is nothing to reassign" about a lane whose collector shipped a
    # declared-takeover path back at r1101. A capability the board cannot see is
    # a sentence telling the reader to give up. The collector now names itself.
    {"lane": "marks", "dept": "data", "owner": "bm-b",
     "writer": "update_intraday_marks",
     "kind": "external",
     "path": "results/marks_coverage.json", "tail_key": "last_captured",
     "fatal_loss": "an intraday tick capture: a day with no marks file cannot be "
                   "rebuilt by any machine -- the file is append-only and the "
                   "ticks it would have held are gone",
     "audited_by": "marks_coverage (the paper marks lane keeps its own hole "
                   "counters; this row reads its last captured day and its "
                   "per-hole causes)"},
    # 2026-11-23 (bm-c r1978): the convertible-bond lane had a collector, a panel
    # and a reader page, and no row here -- so `data/cb_panel.csv.gz` sat on
    # 2026-11-13 for nine days and the only thing that noticed was the block
    # board's 200h threshold, by accident. The panel dir is per-bond CSVs whose
    # sampled max is the lane's true tail; 728 of the 1051 files are delisted
    # bonds that will never move again, which the sample tolerates (it needs one
    # live bond, and 323 of 1051 are live).
    {"lane": "cb_panel", "dept": "data", "owner": "bm-c", "writer": "cb_dual_low",
     "kind": "panel_csv", "dir": "data/cb_daily", "pattern": "*.csv",
     # the panel sits on this disk, so the reading is this disk's, not a claim
     # about a writer that happens to be silent (r1316 / L44).
     "machine_local": True,
     "fatal_loss": "vendor re-serves each bond's full history by code, so a "
                   "missed day is recoverable; the failure mode here is silent "
                   "staleness -- fetch used to skip every bond whose file "
                   "existed, so the panel could not move without --tail-after"},
]


# --------------------------------------------- coverage: the map, not the list
# D-20261108-14 (group, 12:00 batch): the coverage contract is
# `config/lane_hosts.json` UNION the lanes this board already reads. Measured
# 2026-11-08: the map declared nine lanes owned by a machine that had been
# silent for 194h, and none of them had a row here -- so "the lane produces
# nothing" and "nobody is looking at the lane" printed as the same blank space.
# A lane declared by the map but missing from this file is now a ROW, not a
# silent omission: the map says it exists, so the board has to say either what
# it reads or that it has no reader for it.
#
# `window_trading_days` marks a lane whose own contract is a rolling window
# (sina money flow keeps a rolling 250-trading-day window and refreshes only
# when the tail is 20 days stale). Judging such a lane against "every official
# day since the tail" would print a permanent false alarm; the window is the
# lane's declared promise, so the window is the measurement (r1201 class: judge
# a lane by its own contract, never by another lane's).
WRITER_FACES = [
    {"lane": "ah_panel", "dept": "data", "writer": "ah_panel_puller",
     "kind": "status", "path": "results/ah_panel_status.json", "key": "cutoff",
     "panel_csv": {"dir": "data/ah_panel/per", "pattern": "*.csv"},
     "machine_local": True,
     "fatal_loss": "溢价的配对只在当天收盘价上才报得出来——那一天缺了，这一天就没有可报价的价"},
    {"lane": "minute_feed", "dept": "data", "writer": "update_minute_feed",
     "kind": "panel_csv", "dir": "data/minute_feed", "pattern": "*.csv",
     "machine_local": True,
     "fatal_loss": "a minute bar outside the source's rolling window is gone"},
    {"lane": "sina_mf", "dept": "data", "writer": "update_sina_mf",
     "kind": "status", "path": "results/sina_mf_update_status.json",
     "key": "panel.cutoff", "window_trading_days": 20,
     "window_basis": "采集器自己的 no-op 规则：只有面板尾部落后超过 20 个交易日才刷新"},
    {"lane": "ths_panel", "dept": "data", "writer": "update_ths_panel",
     "kind": "status", "path": "data/ths_ggzjl/status.json", "key": "cutoff"},
    {"lane": "cb_panel", "dept": "data", "writer": "cb_dual_low",
     "kind": "panel_csv", "dir": "data/cb_daily", "pattern": "*.csv",
     "machine_local": True,
     "fatal_loss": "recoverable by code from the vendor; the risk is a stale "
                   "panel that nobody names"},
]


def collector_cause(spec, root=None):
    """Why the lane's own writer last stood down (r1575).

    `behind_1d` and `stalled` are the same word for two different jobs: the source
    refused us, or nobody ran the lane. The collector already writes which one
    (`last_refresh_exit` plus a `*_error`), and re-diagnosing it by hand every round
    is exactly the r1102 / E318 pattern -- a red flag nobody can act on. Read the
    envelope; print what it says; invent nothing when it says nothing.
    """
    root = root or ROOT
    path = spec.get("path")
    if not path:
        return None
    try:
        with open(os.path.join(root, path), encoding="utf-8") as f:
            doc = json.load(f)
    except Exception:                                   # noqa: BLE001
        return None
    if not isinstance(doc, dict):
        return None
    out = {}
    for k in ("last_refresh_exit", "exit", "last_spawn_attempt", "ts",
              "run_target", "cutoff"):
        if doc.get(k) not in (None, ""):
            out[k] = doc.get(k)
    errs = {k: doc[k] for k in doc
            if isinstance(k, str) and k.endswith("error") and doc[k]}
    if errs:
        out["errors"] = errs
    # A no-op lane that is simply waiting for today's bar is not a failure; only
    # a non-zero exit or a recorded error makes this a cause.
    if not errs and str(out.get("last_refresh_exit", out.get("exit", 0))) in ("0", "None"):
        return None
    return out or None


def arrival_clock(spec, missing_days=0, root=None):
    """Does this lane's own gap fit inside the clock it always lands on? (r1881)

    A writer that commits after midnight reads `behind_1d` every ordinary
    afternoon -- r1880 measured that for the repo lane (median 1 day, p90 5,
    67.7% next-day-or-later, bulk imports excluded). That is a schedule, not a
    missing bar, and the two need opposite responses. This reads the arrival
    face's lag distribution and answers one question per row; when the face is
    absent it returns None so the row prints nothing rather than a default.
    """
    root = root or ROOT
    path = spec.get("arrival_face")
    if not path:
        return None
    try:
        with open(os.path.join(root, path), encoding="utf-8") as f:
            doc = json.load(f)
    except Exception:                                   # noqa: BLE001
        return None
    if not isinstance(doc, dict):
        return None
    lag = doc.get("lag_days")
    if not isinstance(lag, dict) or not lag.get("n"):
        return None
    p90 = lag.get("p90")
    out = {"median": lag.get("median"), "p90": p90,
           "max": lag.get("max"), "n": lag.get("n"),
           "share_next_day_or_later": lag.get(
               "share_next_day_or_later", doc.get("share_next_day_or_later")),
           "generated": doc.get("generated"),
           "evidence_cutoff": doc.get("evidence_cutoff"),
           "gap_days": int(missing_days or 0)}
    # Nothing missing makes no claim; a gap at or below p90 is the clock itself.
    out["within_clock"] = (not missing_days) or (
        isinstance(p90, (int, float)) and missing_days <= p90)
    return out


def declared_lane_hosts(root=ROOT):
    """{writer: host} exactly as the collector family resolves it (single source)."""
    try:
        with open(os.path.join(root, "config", "lane_hosts.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
    except Exception:                                   # noqa: BLE001
        return {}
    hosts = doc.get("lane_hosts") if isinstance(doc, dict) else None
    return hosts if isinstance(hosts, dict) else {}


def board_lanes(root=ROOT):
    """LANES + every writer the map declares that this file still has no row for.

    Returned rows carry `origin`: "registry" for the hand-written entries and
    "lane_hosts_union" for the map-derived ones, so a reader can tell a lane
    somebody measured from a lane the coverage rule just caught. An unmapped
    writer becomes an `undeclared` row with its own verdict -- never dropped.
    """
    out = [dict(s) for s in LANES]
    covered = {s.get("writer") for s in LANES + PERIOD_LANES if s.get("writer")}
    by_writer = {s["writer"]: s for s in WRITER_FACES}
    for writer in sorted(declared_lane_hosts(root)):
        if writer in covered:
            continue
        spec = by_writer.get(writer)
        if spec is None:
            out.append({"lane": writer, "writer": writer, "kind": "undeclared",
                        "origin": "lane_hosts_union"})
        else:
            out.append(dict(spec, origin="lane_hosts_union"))
    for s in out:
        s.setdefault("origin", "registry")
    return out


# ------------------------------------------------------------ takeover face
# A frozen lane is stuck in one of two ways, and they call for opposite
# responses: "wait for the owner to come back" and "no machine is allowed to
# move this lane at all". The second one is a decision, not patience -- so the
# board has to say which it is looking at instead of printing one word for
# both.
#
# Capability is read out of the writer's own source: every declared-takeover
# implementation prints this phrase at the moment it takes over, so a lane
# whose writer cannot print it has no takeover path. A list kept beside the
# code would drift the day somebody transplants the mechanism, and then the
# board would keep telling readers to wait for a lane two machines could
# already move.
TAKEOVER_MARKER = "TAKEOVER: declared stale takeover of"


def takeover_capable(writer, root=ROOT):
    """True when this lane's own writer can declare a stand-in."""
    if not writer:
        return False
    path = os.path.join(root, "scripts", writer + ".py")
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return TAKEOVER_MARKER in fh.read()
    except OSError:
        return False


# ---------------------------------------------------------------- extractors

def _get(doc, dotted):
    cur = doc
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _as_date(value):
    """ISO date/datetime string -> 'YYYY-MM-DD', anything else -> None.

    A lane that stores a timestamp must not be rounded into a "fresh" day, and
    a lane that stores prose must read as absent rather than raising.
    """
    if not isinstance(value, str):
        return None
    s = value.strip()[:10]
    try:
        return dt.date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def tail_day_files(dirpath, pattern=DAY8_RE):
    """Newest YYYYMMDD.json in a directory -> ISO date or None."""
    if not os.path.isdir(dirpath):
        return None, {"files": 0}
    days = []
    for name in os.listdir(dirpath):
        m = pattern.match(name)
        if m:
            days.append(f"{m.group(1)}-{m.group(2)}-{m.group(3)}")
    if not days:
        return None, {"files": 0}
    return max(days), {"files": len(days), "first": min(days)}


def _panel_names(dirpath, pattern="*.csv"):
    """Sorted file names in a panel dir, or None when the dir is absent."""
    if not os.path.isdir(dirpath):
        return None
    return sorted(n for n in os.listdir(dirpath) if fnmatch.fnmatch(n, pattern))


def _tail_day(p):
    """Last date in a CSV whose first column is YYYY-MM-DD -> date|None."""
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 4096))
            tail = f.read().decode("utf-8", "replace").strip().splitlines()
    except OSError:
        return None
    for line in reversed(tail):
        day = _as_date(line.split(",")[0])
        if day:
            return day
    return None


def _tails(dirpath, names):
    """{file name: last date} for the readable files in `names`."""
    out = {}
    for name in names:
        day = _tail_day(os.path.join(dirpath, name))
        if day:
            out[name] = day
    return out


def panel_tail_csv(dirpath, pattern="*.csv", max_files=40):
    """Newest YYYY-MM-DD first column across a CSV panel -> (date|None, info).

    r1255: a status envelope is a committed file, so a rebase/branch switch can
    restore an OLDER copy of it while the panel on disk is newer. The panel is
    the measurement (this module's own rule); the envelope is a report about it.
    Cheap by design: 9-11 small CSVs, last line only.

    r1259: the same cross-check now runs on the per-symbol panels (moneyflow and
    astock_daily hold 5,222 files each). Reading all of them every few minutes is
    not a measurement, it is a disk sweep -- so above max_files the panel is read
    through an evenly spaced deterministic sample and `sampled` is published
    beside the number. A sample can miss one laggard symbol; it cannot miss a
    panel that stopped a month ago, which is the case this face exists to catch.
    """
    names = _panel_names(dirpath, pattern)
    if names is None:
        return None, {"files": 0}
    total = len(names)
    sampled = total > max_files
    if sampled:
        step = (total - 1) / float(max_files - 1) if max_files > 1 else 0.0
        idx, seen = [], set()
        for i in range(max_files):
            j = int(round(i * step))
            if j not in seen:
                seen.add(j)
                idx.append(j)
        names = [names[j] for j in idx]
    tails = _tails(dirpath, names)
    if not tails:
        return None, {"files": total, "sampled": sampled,
                      "per_file": 0}
    info = {"files": total, "per_file": len(tails)}
    if sampled:
        info["sampled"] = True
    return max(tails.values()), info


def panel_tail_csv_full(dirpath, pattern="*.csv", laggard_cap=25):
    """Every file of a panel, no sample -> (date|None, info with laggards).

    r1261: `panel_tail_csv` makes a claim about a 5,222-file panel by reading
    forty of them. That is the right cost for a board that refreshes every few
    minutes, but it is a claim, not a measurement -- and the only way to know
    whether a one-symbol laggard exists at all is to read the rest. This does,
    and it names the symbols whose last bar sits behind the panel's newest one,
    because "the panel is current" and "every symbol in it is current" are two
    different sentences and only this one can tell them apart.
    """
    names = _panel_names(dirpath, pattern)
    if names is None:
        return None, {"files": 0}
    tails = _tails(dirpath, names)
    if not tails:
        return None, {"files": len(names), "per_file": 0}
    newest = max(tails.values())
    behind = sorted(n for n, d in tails.items() if d < newest)
    return newest, {"files": len(names), "per_file": len(tails),
                    "unread": len(names) - len(tails),
                    "oldest": min(tails.values()),
                    "n_laggards": len(behind),
                    "laggards": behind[:laggard_cap],
                    "laggards_truncated": len(behind) > laggard_cap}


def tail_zt_days(path):
    """{face: [days]} -> (newest day across faces, per-face tails)."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    faces = {}
    for face, days in doc.items():
        if isinstance(days, list) and days:
            faces[face] = max(_as_date(d) or "" for d in days)
    faces = {k: v for k, v in faces.items() if v}
    return (max(faces.values()) if faces else None), faces


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- judgement

def judge(tail, days, now):
    """(verdict, missing_days, expected). One rule for every lane.

    expected = last official day whose data must exist by `now` (15:30
    boundary, imported from the calendar audit). Anything the lane has not
    reached is missing; the verdict says whether that is publication lag
    (today, or one day) or a stopped feed.
    """
    exp, _past = expected_last_day(days, now)
    if not exp:
        return "unknown", [], None
    if tail is None:
        return "absent", [], exp
    missing = [d for d in days if tail < d <= exp]
    if not missing:
        return "in_sync", [], exp
    today = now.date().isoformat()
    if missing == [exp] and exp == today:
        return "today_pending", missing, exp
    if len(missing) == 1:
        return "behind_1d", missing, exp
    return "stalled", missing, exp


def _host_health(host, now, machines_dir=None):
    """How long ago the lane's host last wrote its heartbeat.

    Measured 2026-10-30: the board printed seven `unverifiable` lanes and named
    no culprit, so a reader could not tell a dead lane from a dead machine. The
    host's own heartbeat answers that. `alive=None` means no usable heartbeat
    file: unknown, never "dead" (an absent file is not evidence of a crash)."""
    out = {"last_seen": None, "age_h": None, "alive": None}
    if not host:
        return out
    p = os.path.join(machines_dir or MACHINES_DIR, f"{host}.json")
    try:
        d = read_json(p)
    except Exception:
        return out
    raw = d.get("clock_read") or d.get("last_seen") or d.get("ts")
    if not isinstance(raw, str) or not raw:
        return out
    try:
        when = dt.datetime.fromisoformat(raw)
    except Exception:
        return out
    if when.tzinfo is not None:
        # heartbeat timestamps carry the machine's own UTC offset; `now` is the
        # same wall clock without one, so borrow the offset instead of guessing
        when = when.replace(tzinfo=None)
    out["last_seen"] = raw
    out["age_h"] = round((now - when).total_seconds() / 3600.0, 2)
    out["alive"] = out["age_h"] <= HOST_DOWN_H
    return out


def audit(days, now, lanes=None, root=ROOT, machines_dir=None):
    rows = []
    here = _machine_id() or "unknown"
    specs = list(lanes) if lanes is not None else board_lanes(root)
    for spec in specs:
        row = {"lane": spec["lane"], "dept": spec.get("dept"),
               "owner": spec.get("owner"), "writer": spec.get("writer"),
               "kind": spec["kind"], "origin": spec.get("origin", "registry")}
        if spec.get("window_trading_days"):
            row["window_trading_days"] = spec["window_trading_days"]
            row["window_basis"] = spec.get("window_basis")
        if spec["kind"] == "undeclared":
            # the map declares this lane and this board has no reader for it:
            # that is a coverage gap with a name, not an empty space
            row.update({"tail": None, "expected": None, "missing_days": [],
                        "n_missing": 0, "verdict": "unmeasured",
                        "why": ("declared in config/lane_hosts.json but this "
                                "board has no reader for the lane -- nobody is "
                                "measuring it (D-20261108-14 union rule)")})
            rows.append(row)
            continue
        tail, extra = None, {}
        try:
            if spec["kind"] == "day_files":
                tail, extra = tail_day_files(os.path.join(root, spec["dir"]))
            elif spec["kind"] == "panel_csv":
                # the panel IS the measurement here: a status envelope whose
                # only date field is a run timestamp (minute_feed publishes
                # last_success_ts) cannot say which bar day exists
                tail, extra = panel_tail_csv(
                    os.path.join(root, spec["dir"]),
                    spec.get("pattern", "*.csv"))
                extra["tail_source"] = "panel_csv"
                # a panel on THIS disk is this machine's own archive, so the
                # reading is attributable to `here` even though no envelope says
                # it -- the data is the evidence
                if spec.get("machine_local"):
                    extra["reported_by"] = here
                    extra["data_scope"] = "machine_local"
            elif spec["kind"] == "zt_days":
                tail, faces = tail_zt_days(os.path.join(root, spec["path"]))
                extra["faces"] = faces   # nested: a face name is not a lane key
            elif spec["kind"] in ("status", "external"):
                path = os.path.join(root, spec["path"])
                if os.path.exists(path):
                    doc = read_json(path)
                    key = spec.get("key") or spec.get("tail_key")
                    tail = _as_date(_get(doc, key))
                    extra["reported_by"] = next(
                        (doc[k] for k in REPORTER_KEYS
                         if isinstance(doc.get(k), str)), None)
                    # declared takeover (T25, r1161): the rows are machine-local,
                    # so a takeover re-declares the writer instead of moving
                    # them -- the envelope carries that declaration.
                    auth_blk = doc.get("authority")
                    if isinstance(auth_blk, dict):
                        extra["data_face_machine"] = auth_blk.get(
                            "data_face_machine")
                        extra["declared_takeover_by"] = auth_blk.get(
                            "took_over_by")
                        # r1256: an envelope that carries the canonical authority
                        # block already names its writer there, so an absent
                        # top-level reporter key must not read as "somebody
                        # anonymous wrote this". Live 2026-11-07: astock_daily
                        # held authority.took_over_by=bm-a and still printed
                        # `unverifiable / the envelope does not name the machine
                        # whose data it describes`, on a panel this host was
                        # building at that minute.
                        if extra["reported_by"] is None and isinstance(
                                auth_blk.get("writer_machine"), str):
                            extra["reported_by"] = auth_blk["writer_machine"]
                    # r1257: a stand-in recorded ONLY in the older top-level
                    # `takeover{}` shape is a declaration no reader can see.
                    # Live 2026-11-07: update_zt_pool had published
                    # `takeover{by:bm-a}` every run since 10-29 and this board
                    # still printed the lane `unverifiable` for nine days. The
                    # board must name that half-shape instead of shrugging at it.
                    raw_tk = doc.get("takeover")
                    if (isinstance(raw_tk, dict) and raw_tk.get("by")
                            and not (isinstance(auth_blk, dict)
                                     and auth_blk.get("took_over_by"))):
                        extra["unread_takeover_by"] = raw_tk["by"]
                        extra["unread_takeover_lag"] = (
                            "the envelope declares a stand-in in `takeover{}` "
                            "but publishes no `authority.took_over_by`; "
                            "readers cannot see it (writer must call "
                            "update_etf_daily.authority_block)")
                    if tail is None and spec.get("fallback_day_files"):
                        # the lane publishes no tail yet: read the copy on this
                        # disk, say so, and let the authority layer refuse to
                        # certify it (r1156 first live case: heat)
                        tail, fb = tail_day_files(
                            os.path.join(root, spec["fallback_day_files"]))
                        extra.update(fb)
                        extra["tail_source"] = "local_copy_fallback"
                        extra["reported_by"] = None
                    if spec["kind"] == "external":
                        extra["audited_by"] = spec.get("audited_by")
                        if spec.get("verdict_key"):
                            extra["cited_verdict"] = _get(doc, spec["verdict_key"])
                        # r1732: the auditing face names the members outside its
                        # active cohort, and each name carries the reason its own
                        # lane gave. "2 files are outside the cohort" cannot tell
                        # a pinned member from a feed that died -- and only the
                        # second one needs somebody to act -- so the names travel
                        # with the verdict instead of staying in the JSON.
                        _pnl = doc.get("panel") if isinstance(doc, dict) else None
                        if isinstance(_pnl, dict) and _pnl.get("stale_cohort_names"):
                            extra["stale_cohort"] = {
                                "names": _pnl["stale_cohort_names"],
                                "unexplained": _pnl.get("stale_cohort_unexplained") or [],
                                "truncated": bool(_pnl.get("stale_cohort_truncated")),
                                "audited_by": spec.get("audited_by"),
                            }
                        # r1266: when the auditing face keeps a per-hole cause
                        # table, carry it. "6 days missing" is one number for
                        # two very different histories -- days when a stand-in
                        # was awake inside the window and did not capture, and
                        # days when nobody could have.
                        if isinstance(doc.get("holes_by_cause"), dict):
                            extra["holes_by_cause"] = doc["holes_by_cause"]
                    # r2905: the collector's own envelope can say the panel is
                    # NOT fully loaded -- a partial refresh leaves the newest bar
                    # in a minority of symbols (astock_daily 2026-12-27: 1,346 of
                    # 5,221 names at 2026-12-25, the rest at 2026-12-11) while
                    # `panel.cutoff` still equals the official day. The board read
                    # the tail and called it in_sync. The producer already said
                    # `complete: false` with `coverage_pct` / `coverage_90`; carry
                    # those words instead of dropping them.
                    _pnl_decl = doc.get("panel") if isinstance(doc, dict) else None
                    if isinstance(_pnl_decl, dict) and _pnl_decl.get("complete") is False:
                        # only the collector's own coverage contract counts: a
                        # panel that is incomplete because a handful of symbols
                        # failed (sina_mf 29 of 5,230 on 2026-12-26) publishes no
                        # coverage_pct and keeps its tail -- `complete: false`
                        # alone is not a coverage shortfall.
                        _cov = _pnl_decl.get("coverage_pct")
                        _floor = _pnl_decl.get("coverage_floor_pct")
                        if (isinstance(_cov, (int, float))
                                and isinstance(_floor, (int, float))
                                and _cov < _floor):
                            extra["panel_incomplete"] = {
                                "coverage_pct": _cov,
                                "coverage_floor_pct": _floor,
                                "coverage_90": _pnl_decl.get("coverage_90"),
                            }
                else:
                    extra["missing_artifact"] = spec["path"]
                # r1255: the envelope is a report ABOUT the panel, so when this
                # host can read the panel itself the panel wins. A committed
                # envelope restored by a rebase is how a healthy lane reads
                # "stalled" (live 2026-11-07: futures envelope said 11-05 while
                # data/futures_daily held 11-06).
                if spec.get("panel_csv") and tail is not None:
                    spec_dir = spec["panel_csv"]
                    _pdir = os.path.join(root, spec_dir["dir"])
                    _pat = spec_dir.get("pattern", "*.csv")
                    ptail, pinfo = panel_tail_csv(_pdir, _pat)
                    # r1844: a sample answers "did this panel move", not "did
                    # every symbol in it move". For a panel small enough to
                    # read whole, the cheap read IS the full read, so take it
                    # and name the symbols that stopped. Live 2026-11-19: the
                    # futures row printed `in_sync` off IF/IH/IM while IC and
                    # TF sat one session behind (r1843 found it by hand).
                    _pnames = _panel_names(_pdir, _pat)
                    if _pnames and 1 < len(_pnames) <= 40:
                        fptail, fpinfo = panel_tail_csv_full(_pdir, _pat)
                        if fptail:
                            ptail, pinfo = fptail, fpinfo
                    extra["panel_read"] = pinfo
                    if pinfo.get("n_laggards"):
                        extra["panel_uneven"] = True
                    if ptail:
                        extra["panel_tail"] = ptail
                        if ptail != tail:
                            extra["envelope_tail"] = tail
                            extra["envelope_stale"] = ptail > tail
                            lag = [d for d in days if tail < d <= ptail]
                            extra["envelope_lag_until"] = ptail
                            # a panel can hold a bar the calendar has not been
                            # extended to; count only days the calendar knows,
                            # and say so instead of printing a silent 0
                            beyond = bool(days) and ptail > max(days)
                            extra["envelope_lag_days"] = (
                                len(lag) if not beyond else None)
                            extra["envelope_lag_beyond_calendar"] = beyond
                        if ptail > tail:
                            tail = ptail   # the panel is the measurement
                        elif ptail < tail:
                            # r1259: the opposite gap has to be said out loud
                            # too. The envelope is what some machine claims; the
                            # panel is what is actually on this disk. A lane
                            # whose envelope names a day the local copy has not
                            # reached is not current here, whatever the envelope
                            # says (live: moneyflow envelope 2026-10-19 against a
                            # copy holding 2026-10-13).
                            extra["panel_behind_envelope"] = tail
                            back = [d for d in days if ptail < d <= tail]
                            extra["panel_behind_days"] = len(back)
            else:
                raise ValueError(f"unknown lane kind {spec['kind']!r}")
        except Exception as ex:  # noqa: BLE001
            row.update({"tail": None, "verdict": "unreadable",
                        "error": f"{type(ex).__name__}: {str(ex)[:160]}"})
            row.update(extra)
            rows.append(row)
            continue
        verdict, missing, exp = judge(tail, days, now)
        row.update({"tail": tail, "expected": exp, "missing_days": missing,
                    "n_missing": len(missing), "verdict": verdict})
        # a rolling-window lane is late only past its own declared window; inside
        # it the gap is the design, and the number still travels (days_behind)
        win = spec.get("window_trading_days")
        if win and verdict in ("behind_1d", "stalled") and len(missing) <= win:
            row["verdict"] = "in_sync"
            row["within_window"] = True
            row["days_behind"] = len(missing)
        row.update(extra)
        # r2905: a tail that reaches the official day is not a current panel when
        # the collector's own envelope says the panel is incomplete.
        if row.get("verdict") == "in_sync" and isinstance(
                extra.get("panel_incomplete"), dict):
            row["verdict"] = "partial_panel"
        # r1575: a late lane and a lane whose source refused are two different jobs.
        if row.get("verdict") in ("behind_1d", "stalled"):
            _cc = collector_cause(spec)
            if _cc:
                row["collector_cause"] = _cc
        # r1881: a gap the lane's own arrival clock always produces is not a
        # missing bar -- carry the distribution so the page can say which one.
        # Only when there IS a gap: a lane in sync needs no excuse printed beside
        # it every round (noise is where the next real warning hides).
        if spec.get("arrival_face") and (row.get("n_missing") or 0) > 0:
            _ac = arrival_clock(spec, row.get("n_missing") or 0)
            if _ac:
                row["arrival_clock"] = _ac
        if spec.get("fatal_loss"):
            row["loss_mode"] = spec["fatal_loss"]
        if extra.get("cited_verdict") and verdict != "today_pending":
            # two faces, one rule: if the auditing face says in_sync and the
            # board re-judges the same tail as late, print it rather than pick.
            row["face_disagreement"] = (
                extra["cited_verdict"] == "in_sync" and verdict != "in_sync")
        if spec["kind"] in ("day_files", "zt_days"):
            extra["reported_by"] = here
            extra["data_scope"] = "machine_local"
        rows.append(row)

    # ---- authority: whose number is this?
    # A status envelope is committed by whichever machine happened to run the
    # leg, and every machine also keeps its own gitignored copy of the data dir.
    # So "tail = 2026-10-20" can describe a dead lane OR a stale copy of a lane
    # that is alive on its host. Measured 2026-10-30: heat / repo / moneyflow /
    # options are ALL hosted by bm-b (config/lane_io), and this board was
    # reading bm-a's leftover copies as if they were the authority. The board
    # now says which it is instead of publishing a verdict it cannot stand
    # behind: the computed reading survives as `copy_verdict`, the verdict
    # itself becomes `unverifiable` unless a host's own face vouches for it.
    for r in rows:
        spec = next((s for s in specs if s["lane"] == r["lane"]), {})
        host = None
        if _lane_host is not None and spec.get("writer"):
            try:
                host = _lane_host(spec["writer"], None)
            except Exception:
                host = None
        host = host or spec.get("owner")
        r["owner"] = r.get("owner") or spec.get("owner")
        rep = r.get("reported_by")
        if r["kind"] in ("day_files", "zt_days"):
            # a day-file dir is always somebody's local copy -- this machine's
            rep = rep or here
            auth = "host_copy" if (host and rep == host) else "non_host_copy"
        elif spec.get("machine_local"):
            # same rule for a lane whose data lives in a local panel dir: the
            # panel is the machine's own archive, so it is a host copy on the
            # host and somebody else's copy anywhere else
            rep = rep or here
            auth = "host_copy" if (host and rep == host) else "non_host_copy"
        elif rep is None:
            auth = "unattributed"
        elif rep == host:
            auth = "host_envelope"
        else:
            auth = "non_host_envelope"
        # A declared takeover (T25, r1161) IS the authority for its rows: the
        # envelope names the taker as the data face, so its own tail is
        # meaningful. An anonymous "somebody else wrote this" stays refused.
        decl = r.get("declared_takeover_by")
        if auth == "non_host_envelope" and decl and decl == rep:
            auth = "declared_takeover"
        r["lane_host"] = host
        r["takeover_capable"] = takeover_capable(spec.get("writer"), root)
        if host:
            # one truth: config/lane_hosts.json beats the hardcoded fallback
            # (measured 2026-10-30: heat printed owner bm-a, lane_host bm-b)
            r["owner"] = host
        r["authority"] = auth
        r["auditable"] = auth in ("host_copy", "host_envelope",
                                  "declared_takeover")
        if spec.get("retired"):
            # a closed face is neither fresh nor late: it is retired, and it
            # may not enter the attention count (false alarms kill alerts)
            r["copy_verdict"] = r.get("copy_verdict") or r["verdict"]
            r["verdict"] = "retired"
            r["retired_reason"] = spec["retired"]
            continue
        if not r["auditable"] and r["verdict"] not in ("absent", "unreadable",
                                                     "unmeasured"):
            r["copy_verdict"] = r["verdict"]
            r["verdict"] = "unverifiable"
            r["why"] = (
                "the lane publishes no tail and this reading is this machine's "
                "local copy; it is hosted by " + str(host)
                if r.get("tail_source") == "local_copy_fallback" else
                {
                    "non_host_copy": f"read from this machine's local copy; the "
                                     f"lane is hosted by {host}",
                    "non_host_envelope": f"the envelope was written by {rep}, not "
                                         f"by the lane host {host}",
                    "unattributed": "the envelope does not name the machine whose "
                                    "data it describes",
                }.get(auth, auth))
            if r.get("unread_takeover_by"):
                # r1257: put the actionable half first -- "who declared what,
                # and why you cannot read it" beats "somebody wrote this".
                r["why"] = (
                    f"{r['unread_takeover_by']} declared a stand-in in "
                    "`takeover{}` but published no `authority.took_over_by` "
                    f"-- {r['why']}")
    rows.sort(key=lambda r: (-r.get("n_missing", 0), r["lane"]))
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    stale = [r for r in rows if r["verdict"] in ("stalled", "behind_1d",
                                                 "unreadable", "absent")]
    uncertified = [r for r in rows if r["verdict"] == "unverifiable"]
    # ---- who is supposed to vouch for the lanes nobody could certify
    hosts = {}
    for r in rows:
        host = r.get("lane_host")
        hh = _host_health(host, now, machines_dir)
        r["host_last_seen"] = hh["last_seen"]
        r["host_age_h"] = hh["age_h"]
        r["host_alive"] = hh["alive"]
        if not host or r["verdict"] == "retired":
            continue
        h = hosts.setdefault(host, {"host": host, "lanes": [],
                                    "lanes_unverifiable": [], "last_seen": None,
                                    "age_h": None, "alive": None,
                                    "lanes_taken_over": {}})
        h["lanes"].append(r["lane"])
        # D-20261108-14 follow-up: a lane already being run by a declared
        # stand-in is a different situation from one waiting for its owner.
        # Measured 2026-11-08: astock_daily published authority.took_over_by=bm-c
        # every day, yet the board printed "bm-b silent 222h owns astock_daily"
        # -- a sentence that tells a reader to wait for a machine that is not
        # needed. Silence stays a fact; who is covering it is the actionable half.
        standin = r.get("declared_takeover_by")
        if standin and standin != host:
            h["lanes_taken_over"][r["lane"]] = standin
        if r["verdict"] == "unverifiable":
            h["lanes_unverifiable"].append(r["lane"])
        if hh["last_seen"] is not None:
            h["last_seen"], h["age_h"], h["alive"] = (
                hh["last_seen"], hh["age_h"], hh["alive"])
    # D-20261108-14: "the lane stopped producing" and "the owner stopped
    # reporting" are two different alarms and must not collapse into one flag.
    # A lane can be in_sync while its owner is silent (the file on this disk was
    # written days ago and still covers the window), and a host can be silent
    # with every lane still fresh (it wrote everything before going quiet). So
    # silence is its own block, its own window (24h, not the 2h certification
    # line), and its own verdict word.
    hosts_silent = []
    for h in hosts.values():
        if not h["lanes"]:
            continue
        age = h.get("age_h")
        silent = age is not None and age > HOST_SILENT_H
        h["silent"] = silent
        if silent:
            h["silent_lanes"] = sorted(h["lanes"])
            over = h.get("lanes_taken_over") or {}
            h["silent_taken_over"] = {k: over[k] for k in sorted(over)}
            h["silent_waiting"] = [l for l in h["silent_lanes"] if l not in over]
            hosts_silent.append(h["host"])
    hosts_silent.sort()
    # a lane nobody can certify AND whose host stopped reporting is not an open
    # question any more -- it is an outage with a name on it
    hosts_down = sorted(h["host"] for h in hosts.values()
                        if h["alive"] is False and h["lanes_unverifiable"])
    lanes_hostage = sorted(r["lane"] for r in rows
                           if r["verdict"] == "unverifiable"
                           and r.get("host_alive") is False)
    # the harder half of the same question: unverifiable + host silent + the
    # writer has no way to declare a stand-in. Waiting cannot fix these.
    frozen = sorted(r["lane"] for r in rows
                    if r["verdict"] == "unverifiable"
                    and r.get("host_alive") is False
                    and not r.get("takeover_capable"))
    # a board that reads green because it could not certify anything would be
    # the very failure it exists to catch: 'uncertified' is its own verdict.
    verdict = ("attention" if stale else
               ("host_down" if hosts_down else
                ("uncertified" if uncertified else "all_fresh")))
    live = [r for r in rows if r["verdict"] != "retired"]
    # "worst" must be a lane that is actually late: a rolling-window lane can
    # carry nine missing calendar days by design and still be in_sync
    late = [r for r in live if r["verdict"] != "in_sync"]
    worst_row = max(late, key=lambda r: r.get("n_missing", 0)) if late else None
    exp = rows[0].get("expected") if rows else None
    return {
        "schema": "data-lane-freshness/v1",
        "as_of": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "close_accept_time": CLOSE_ACCEPT_TIME.strftime("%H:%M"),
        "calendar_path": os.path.relpath(CAL_PATH, ROOT).replace("\\", "/"),
        "calendar_days": len(days),
        "expected_last_official_day": exp,
        "counts": counts,
        "n_lanes": len(rows),
        "n_auditable": sum(1 for r in rows if r.get("auditable")),
        "unverifiable_lanes": [r["lane"] for r in uncertified],
        "verdict": verdict,
        "hosts": {k: v for k, v in sorted(hosts.items())},
        "hosts_down": hosts_down,
        "hosts_silent": hosts_silent,
        "host_silent_hours": HOST_SILENT_H,
        "silence_verdict": ("hosts_silent" if hosts_silent else "none"),
        "unmeasured_lanes": [r["lane"] for r in rows
                             if r["verdict"] == "unmeasured"],
        "coverage": {
            "registry_lanes": len([r for r in rows
                                   if r.get("origin") == "registry"]),
            "lane_hosts_union_lanes": len([r for r in rows
                                           if r.get("origin")
                                           == "lane_hosts_union"]),
            "declared_writers": len(declared_lane_hosts(root)),
            "rule": "config/lane_hosts.json owners UNION the lanes this board "
                    "reads; a declared lane with no reader is `unmeasured`, "
                    "never absent (D-20261108-14)",
        },
        "lanes_hostage": lanes_hostage,
        "frozen_without_takeover": frozen,
        "host_down_hours": HOST_DOWN_H,
        "worst": (worst_row["lane"] if (stale or uncertified) and worst_row
                  and worst_row.get("n_missing") else None),
        "disk": disk_face(rows, hosts),
        "local_replicas": replica_face(rows),
        "note": ("Descriptive face, one rule per lane: the official calendar is "
                 "the reference, the lane's own tail is the measurement. A lane "
                 "with no artifact reads absent, never 0. A lane whose only "
                 "evidence was written by another machine's copy reads "
                 "unverifiable -- `copy_verdict` keeps what that copy said."),
        "lanes": rows,
    }


# ------------------------------------------------------- whose disk (r1162)
AUTHORITY_LABEL = {
    "host_envelope": "宿主自己写的封套",
    "host_copy": "宿主本机副本",
    "declared_takeover": "申报接管",
    "non_host_envelope": "他机写的封套",
    "non_host_copy": "他机本地副本",
    "unattributed": "无主封套",
}
HERE_AUTHORITY = ("host_envelope", "host_copy")


def _data_face(r):
    """The machine whose DISK holds this lane's rows (r1162).

    A declared takeover names its own data face; otherwise the lane host owns
    the data dir. A foreign machine that merely wrote the envelope did not move
    anybody's rows, so `reported_by` is the last resort, not the first."""
    return (r.get("data_face_machine") or r.get("lane_host")
            or r.get("reported_by") or "unknown")


def disk_face(rows, hosts=None, here=None):
    """Whose disk each lane's number lives on, in one sentence (r1162).

    The board can already say a reading is not auditable HERE -- but that is a
    fact about our copy, not about the company's data, and a reader who stops
    there learns nothing actionable. The next sentence is the useful one: the
    rows are on machine X's disk, X is (or is not) still reporting, and how many
    of the lanes that ARE on this disk we can actually vouch for.

    Two different questions, kept apart: `on this disk` (where the bytes are)
    and `auditable` (whether anybody signed for them). A lane whose envelope is
    unsigned but whose bytes sit here is on our disk and still uncertified --
    collapsing the two is how "seven lanes unverifiable" became unreadable.
    Retired faces are excluded: a closed lane owes nobody a bar.
    """
    hosts = hosts or {}
    here = here if here is not None else _machine_id()
    live = [r for r in (rows or ()) if r.get("verdict") != "retired"]
    away = [r for r in live if _data_face(r) != here
            and r.get("authority") not in HERE_AUTHORITY]
    groups = {}
    for r in away:
        groups.setdefault(_data_face(r), []).append(r.get("lane"))
    out_groups = []
    for m, lanes in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        h = hosts.get(m) or {}
        out_groups.append({"machine": m, "lanes": sorted(lanes),
                           "n": len(lanes), "alive": h.get("alive"),
                           "age_h": h.get("age_h"),
                           "last_seen": h.get("last_seen")})
    n_offhost = sum(g["n"] for g in out_groups)
    on_here = [r for r in live if r not in away]
    n_here = len(on_here)
    n_aud = len([r for r in on_here if r.get("auditable")])
    n_unsigned = len([r for r in on_here if not r.get("auditable")])
    if not live:
        sentence = "本机没有任何在役车道的读数——板面为空，归属无从谈起。"
    elif not out_groups:
        sentence = (f"{len(live)} 条在役车道的数字全都落在本机盘上，"
                    f"其中 {n_aud} 条有署名可核实"
                    + (f"、{n_unsigned} 条没有署名" if n_unsigned else "")
                    + "。")
    else:
        parts = []
        for g in out_groups:
            if g["machine"] == "unknown":
                parts.append(f"{g['n']} 条没有谁署名")
            elif g["alive"] is False:
                age = (f"{g['age_h']}h 未报到" if g["age_h"] is not None
                       else "无心跳")
                parts.append(f"{g['n']} 条在 {g['machine']} 的盘上（{age}）")
            else:
                parts.append(f"{g['n']} 条在 {g['machine']} 的盘上（心跳 {g['age_h']}h 前）"
                             if g.get("age_h") is not None
                             else f"{g['n']} 条在 {g['machine']} 的盘上")
        sentence = (f"{len(live)} 条在役车道里有 {n_offhost} 条的数字不在本机盘上："
                    + "、".join(parts)
                    + f"；留在本机盘上的 {n_here} 条里 {n_aud} 条可核实"
                    + (f"，{n_unsigned} 条连署名都没有" if n_unsigned else "")
                    + "。")
    # r1380: "本机" is a fact about the observer, and this file is rewritten by
    # whichever machine ran the chain. Two boards an hour apart can say "6 off
    # this disk" and "9 off this disk" and both be right; a reader with only the
    # sentence cannot tell which disk was meant, and a gate that compared the two
    # read a host difference as a contradiction. So the observer says its name.
    if here and here != "unknown":
        sentence = f"以本机 {here} 的盘为基准：{sentence}"
    return {"here": here, "observer": here,
            "n_lanes": len(live), "n_offhost": n_offhost,
            "n_here": n_here, "n_auditable_here": n_aud,
            "n_unsigned_here": n_unsigned, "groups": out_groups,
            "offhost_lanes": sorted(r["lane"] for r in away),
            "sentence": sentence,
            "labels": {r["lane"]: AUTHORITY_LABEL.get(r.get("authority"),
                                                    r.get("authority"))
                       for r in live}}


def disk_counts_verdict(report_block, board_disk, board_as_of=None):
    """Can a dated report's off-host count be compared with the live board's?

    r1537: the gate answered "yes" unconditionally and so read a snapshot as a
    contradiction.  REPORT-2026-11-10 was written at 21:27 with one lane off
    this disk (bm-b silent, 272.7h); by 05:53 next morning bm-a had gone quiet
    too and the board said two.  Both sentences are true about their own minute,
    and the gate turned red on the pair -- the r1380 mistake one level down
    (there two observers, here two moments behind one observer). A count is a
    statistic OF A MOMENT; comparing across moments measures the clock.

    Returns (judged, agree, why):
      judged=True  -- same moment; `agree` is the answer the gate should use.
      judged=False -- different moments (or observers); `why` says which, and a
                      gate must disclose instead of judging.
      judged=None  -- a side cannot be dated; `why` names the missing field.
                      Callers treat this as a finding, never as a pass.
    """
    rb, bd = report_block or {}, board_disk or {}
    if rb.get("n_offhost") is None or bd.get("n_offhost") is None:
        return None, None, "one side carries no off-host count"
    r_obs, b_obs = rb.get("observer"), bd.get("observer")
    if not r_obs:
        return None, None, "report block carries no observer tag"
    if b_obs and r_obs != b_obs:
        return False, None, (f"observers differ (report={r_obs} board={b_obs}) "
                             f"-- attributable, not a contradiction")
    r_as = rb.get("as_of")
    if not r_as:
        return None, None, "report block carries no as_of -- it cannot be dated"
    b_as = board_as_of or bd.get("as_of")
    if b_as and str(r_as) != str(b_as):
        return False, None, (f"report as_of={r_as}, board as_of={b_as} -- two "
                             f"moments, counts not comparable "
                             f"(report {rb.get('n_offhost')} vs board "
                             f"{bd.get('n_offhost')})")
    agree = rb.get("n_offhost") == bd.get("n_offhost")
    return True, agree, f"same moment ({r_as})"


def replica_face(rows):
    """Lanes whose copy ON THIS DISK is behind the tail the lane certifies (r1273).

    The board certifies a lane from its envelope, and the envelope comes from
    whichever machine owns the lane. That makes `in_sync` a statement about the
    company's data, not about the bytes in this checkout -- and a research run
    started here reads the bytes. Measured 2026-11-09: moneyflow read `in_sync`
    at 2026-11-06 while `data/moneyflow/per/` on this box ended 2026-10-13
    (18 official days), and no human face said so; the page claimed every lane
    was in step with the calendar.

    Kept as its own face rather than folded into the verdict, because the two
    readings are both true: the lane is alive elsewhere and this copy is old.
    """
    live = [r for r in (rows or ()) if r.get("verdict") != "retired"]
    lagging = []
    for r in live:
        n = r.get("panel_behind_days")
        if not n or not r.get("panel_behind_envelope"):
            continue
        lagging.append({"lane": r.get("lane"),
                        "local_tail": r.get("panel_tail"),
                        "certified_tail": r.get("panel_behind_envelope"),
                        "behind_days": n,
                        "host": _data_face(r),
                        "authority": r.get("authority")})
    lagging.sort(key=lambda d: (-d["behind_days"], d["lane"]))
    addressed = [r for r in live if (r.get("panel_read") or {}).get("files")]
    if not addressed:
        sentence = "本机没有可读的数据面板副本，谈不上落后。"
    elif not lagging:
        sentence = (f"本机可读的 {len(addressed)} 条面板副本都追上了各自车道认证的尾日"
                    + "（研究可以直接读本机盘）。")
    else:
        parts = [f"{d['lane']} 差 {d['behind_days']} 个交易日"
                 f"（本盘 {d['local_tail'] or '无'} / 车道 {d['certified_tail']}"
                 + (f"，数据在 {d['host']} 盘上" if d["host"] else "") + "）"
                 for d in lagging]
        sentence = (f"本机副本落后：{len(addressed)} 条可读面板里有 {len(lagging)} 条"
                    "读到的不是车道认证的那一天的数："
                    + "；".join(parts)
                    + "。本机发起的研究要用这些车道的数据，读的是旧盘。")
    return {"n_lagging": len(lagging), "n_readable": len(addressed),
            "lanes": lagging, "sentence": sentence}


def read_certification(path=None):
    """The last full-scan certification, or None if it has never been run.

    The board's per-symbol rows are read through a sample, so the holder count
    of the newest bar can only come from the full scan. Returning None (rather
    than an empty truth) keeps a missing certification readable as "unknown"
    instead of being folded into "every symbol holds it".
    """
    try:
        with open(path or CERT_PATH, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    rows = {r.get("lane"): r for r in (d.get("lanes") or []) if r.get("lane")}
    return {"as_of": d.get("as_of"), "rows": rows, "verdict": d.get("verdict"),
            "machine": d.get("machine")}


def cert_row_state(cert_row, board_row, cert_machine=None, here=None):
    """(state, full_tail, board_tail) -- is this certification usable for THIS row?

    r1494: the page and the smoke gates each had their own answer to this
    question, and the gate's was stricter than the page's: it demanded exact
    equality with the board tail, so a certification that predated one panel
    advance turned the gate red forever -- and the cheapest way out of a
    permanently red gate is to loosen it (r1135). One predicate, five states:
    * "current"      -- the scan read the same tail this row prints; quote counts.
    * "stale"        -- any other tail; its counts describe another panel state
                        and must not be quoted, but it must be named.
    * "foreign"      -- the scan describes a disk other than the one this row's
                        tail comes from. r1290: this
                        file is shared across the fleet and every machine reads
                        it as its own; on 2026-11-12 this machine's ah_panel held
                        186 files ending 2026-10-16 while the certification (run
                        on a host whose copy reached 2026-11-12) said 187 of 187
                        symbols held the newest bar -- printed here as `current`
                        with 100% coverage over a copy 19 sessions behind.
    * "unattributed" -- no machine is named, so nobody can say whose disk it read.
    * "missing"      -- no scan covers this lane.

    The tail test is symmetric on purpose: the old one only caught a scan that
    was OLDER than the row (`full_tail < board_tail`), so a scan that was NEWER
    -- exactly the shape a shared certification takes on a machine with a
    staler copy -- fell through to "current".
    """
    board_tail = (board_row or {}).get("panel_tail") or (board_row or {}).get("tail")
    if not cert_row:
        return "missing", None, board_tail
    full_tail = cert_row.get("full_tail")
    if cert_machine is None:
        return "unattributed", full_tail, board_tail
    # r1316: "is this scan usable for THIS row" was answered against the machine
    # doing the asking, and this row is committed to a shared path -- so the same
    # bytes read `current` on the machine that certified them and `foreign` on
    # every other one, and a gate that recomputes here went red on both. The
    # question has an answer that does not depend on the reader: does the scan
    # describe the disk this row's tail comes from? Rows name that disk
    # (`data_face_machine` = whose envelope the tail is, else `lane_host` /
    # `owner`); when a row names none (fixtures, ad-hoc reads) the reader stands
    # in, which is the pre-r1316 behaviour.
    disk = (board_row or {}).get("data_face_machine") \
        or (board_row or {}).get("lane_host") \
        or (board_row or {}).get("owner") \
        or here
    if disk is not None and str(cert_machine) != str(disk):
        return "foreign", full_tail, board_tail
    if full_tail and board_tail and str(full_tail) != str(board_tail):
        return "stale", full_tail, board_tail
    return "current", full_tail, board_tail


# r1578: how many official sessions a row may print a tail no full scan has
# read. One generation of lag is the normal case -- a background refresh writes
# a bar after this round's certify leg ran -- and it is disclosed, not failed.
# An unbounded lag is the thing worth a red: the page would be quoting an
# uncertified number for as long as nobody looked.
CERT_MAX_STALE_SESSIONS = 5


def cert_lag_sessions(full_tail, board_tail, days):
    """Official sessions between the scanned tail and the tail the row prints.

    r1290: this used to be signed (`board - full`), so a certification that read
    a NEWER tail than the row printed a negative number and nothing on the face
    said which side was behind. The distance is now non-negative and the side is
    a separate word (`cert_tail_direction`).
    """
    if not full_tail or not board_tail or not days:
        return None
    try:
        return abs(days.index(str(board_tail)) - days.index(str(full_tail)))
    except ValueError:
        return None


def cert_tail_direction(full_tail, board_tail):
    """"same" / "board_ahead" / "board_behind" -- which tail is the newer one."""
    if not full_tail or not board_tail:
        return None
    f, b = str(full_tail), str(board_tail)
    if f == b:
        return "same"
    return "board_ahead" if b > f else "board_behind"


def attach_cert(report, days=None, cert=None, here=None):
    """Publish, on every sampled row, which full scan backs the tail it prints.

    r1578: the certification state existed only as a sentence inside the
    markdown's "Tails read from a sample" section, so the JSON face -- the one
    the dashboard and the gates read -- printed `panel_tail` with no record of
    whether a full scan had ever read it. A sample tail is a claim about
    thousands of files; a reader who cannot see its backing reads it as
    certified. Counts (holders / files / share) are published ONLY when the scan
    read the same tail this row prints on THIS machine's disk; every other state
    names the tails and the machine instead (r1494: its counts describe another
    panel state; r1290: another machine's disk).
    """
    if cert is None:
        cert = read_certification()
    rows = (cert or {}).get("rows") or {}
    as_of = (cert or {}).get("as_of")
    cert_machine = (cert or {}).get("machine")
    here = here if here is not None else (_machine_id() or "unknown")
    n = 0
    for r in report.get("lanes") or []:
        if not (r.get("panel_read") or {}).get("files"):
            continue
        cr = rows.get(r["lane"])
        state, full_tail, board_tail = cert_row_state(
            cr, r, cert_machine=cert_machine, here=here)
        blk = {"state": state, "machine": cert_machine,
               "judged_disk": ((r.get("data_face_machine") or r.get("lane_host")
                                or r.get("owner"))),
               "full_tail": full_tail, "board_tail": board_tail,
               "direction": cert_tail_direction(full_tail, board_tail),
               "certified_as_of": as_of,
               "lag_sessions": cert_lag_sessions(full_tail, board_tail, days),
               "max_stale_sessions": CERT_MAX_STALE_SESSIONS}
        if state == "current" and cr:
            blk.update({"holders": cr.get("tail_holders"),
                        "files": cr.get("files"),
                        "tail_holder_share": cr.get("tail_holder_share"),
                        "thin_tail": bool(cr.get("thin_tail"))})
        r["cert"] = blk
        n += 1
    return n


def _holder_sentence(row, cert_row, cert_as_of, cert_machine=None, here=None):
    """One row's holder facts, or the honest reason they are not printed.

    r1290: when the row already carries its own certification block (attach_cert
    ran before the page was rendered) the block's state is the answer -- the
    page must not recompute a second verdict from the same bytes, or a "foreign"
    row would print as "stale" on the markdown and "foreign" in the JSON.
    """
    blk = row.get("cert") if isinstance(row.get("cert"), dict) else None
    if blk and blk.get("state"):
        state = blk["state"]
        full_tail, board_tail = blk.get("full_tail"), blk.get("board_tail")
        cert_machine = blk.get("machine", cert_machine)
    else:
        state, full_tail, board_tail = cert_row_state(
            cert_row, row, cert_machine=cert_machine, here=here)
    if state == "missing":
        return " (holder share unknown -- run `certify`)"
    if state == "unattributed":
        return (" (this certification does not name the machine whose disk it "
                "read -- run `certify` here to certify this copy)")
    if state == "foreign":
        _disk = (blk or {}).get("judged_disk")
        if _disk:
            return (f" (this certification describes **{cert_machine}**'s disk, "
                    f"while this row prints **{_disk}**'s tail -- certify where "
                    f"the panel lives)")
        return (f" (this certification describes **{cert_machine}**'s disk, not "
                f"this machine's -- run `certify` here to certify this copy)")
    if state == "stale":
        # The scan that counted holders read a different tail than this row:
        # its counts describe another panel state and must not be quoted.
        dirn = cert_tail_direction(full_tail, board_tail)
        side = ("this row is ahead of it" if dirn == "board_ahead"
                else "this row is behind it")
        return (f" (certification read {full_tail}, this row reads "
                f"{board_tail} -- {side}, so its counts are not quoted here)")
    txt = ""
    share = cert_row.get("tail_holder_share")
    holders = cert_row.get("tail_holders")
    files = cert_row.get("files")
    if holders is not None and files:
        pct = f"{share * 100:.2f}%" if share is not None else "?"
        txt += f"; the full scan holds it in {holders:,} of {files:,} symbols ({pct})"
    if cert_row.get("thin_tail"):
        txt += (" -- **thin tail**: that is a handful of symbols' bar, not the "
                "panel's state")
    if cert_as_of:
        txt += f" (certified {cert_as_of})"
    return txt


# --------------------------------------------------- statutory-clock lanes (r1265)
# The rest of this board answers "which official TRADING day should exist". These
# lanes answer a different question -- "which REPORT PERIOD is the statute asking
# for" -- so they cannot be judged by judge() at all. They used to be absent from
# the board, which is why a missed quarterly deadline stayed invisible: r1263 had
# to run the collector by hand to discover the 2026Q3 gap.
PERIOD_LANES = [
    {"lane": "fund_statements", "writer": "update_fund_statements",
     "unit": "statutory report period (quarter-end + statutory deadline)",
     "loss_mode": "a period is only late, never lost: EM returns the whole "
                  "history per period, so a late fill is still complete"},
]


def audit_period_lanes(now, lanes=None, root=ROOT, machines_dir=None):
    """Judge statutory-clock lanes against their own clock, never the calendar.

    The expected period set and the panel reading are imported from the lane's
    own writer (single source), so the board cannot drift from the collector:
    the writer owns the statute table and the panel-bytes derivation.
    """
    rows = []
    for spec in (lanes if lanes is not None else PERIOD_LANES):
        writer = spec.get("writer")
        row = {"lane": spec["lane"], "kind": "period_status",
               "writer": writer, "unit": spec.get("unit"),
               # r1320: the facts below come off THIS machine's panel copy, and the page
               # already knows how to say "read from X's disk" -- it just never had the
               # name. Without it a row written where the period exists and read where it
               # does not are indistinguishable, and every downstream check re-derives
               # one machine's row against another machine's disk.
               "machine": _machine_id(),
               "loss_mode": spec.get("loss_mode")}
        try:
            mod = importlib.import_module(writer)
        except Exception as ex:                       # noqa: BLE001
            row.update({"verdict": "unreadable",
                        "why": f"writer {writer} not importable: "
                               f"{type(ex).__name__}: {str(ex)[:120]}"})
            rows.append(row)
            continue
        try:
            facts = mod.panel_period_facts(now)
        except Exception as ex:                       # noqa: BLE001
            row.update({"verdict": "unreadable",
                        "why": f"panel_period_facts failed: "
                               f"{type(ex).__name__}: {str(ex)[:120]}"})
            rows.append(row)
            continue
        row.update(facts)
        missing = facts.get("missing_periods") or []
        row["verdict"] = ("period_missing" if missing
                          else ("in_sync" if facts.get("n_present")
                                else "absent"))
        if missing:
            row["why"] = (f"the statute demanded {facts['expected_latest']} from "
                          f"{facts['expected_deadline']}; the panel on this disk "
                          f"stops at {facts.get('cutoff')} "
                          f"({len(missing)} period(s) missing)")
        host = None
        if _lane_host is not None and writer:
            try:
                host = _lane_host(writer, None)
            except Exception:
                host = None
        row["lane_host"] = host or spec.get("owner")
        if missing and row["machine"] and row["lane_host"] \
                and row["machine"] != row["lane_host"]:
            # the reader must not take this for the lane's state: the period exists on
            # the host's disk (that is why the lane is not stalled), this row is what
            # this machine's copy looks like
            row["why"] += (f" -- this is {row['machine']}'s copy; lane host is "
                           f"{row['lane_host']}")
        hh = _host_health(row["lane_host"], now, machines_dir)
        row["host_last_seen"] = hh["last_seen"]
        row["host_age_h"] = hh["age_h"]
        row["host_alive"] = hh["alive"]
        row["takeover_capable"] = takeover_capable(writer, root)
        if missing and row["host_alive"] is False and not row["takeover_capable"]:
            # the r1258 split, applied to a clock the board could not previously
            # measure at all: waiting is not a plan when nobody may act
            row["frozen_without_takeover"] = True
        rows.append(row)
    return rows


def render_period_md(rows):
    if not rows:
        return ""
    out = ("\n## Lanes whose clock is the statute, not the trading calendar\n\n"
           "A quarterly report period cannot be judged by an official trading "
           "day: the unit is the period and the deadline is statutory."
           + (f" The `panel cutoff` cell is read from **{rows[0].get('machine')}**'s "
              f"disk." if rows and rows[0].get("machine") else "")
           + "\n\n"
           "| lane | host | panel cutoff | statute demands | missing | verdict "
           "| takeover path |\n|---|---|---|---|---|---|---|\n")
    for r in rows:
        out += (f"| `{r['lane']}` | {r.get('lane_host') or '--'} | "
                f"{r.get('cutoff') or '--'} | "
                f"{r.get('expected_latest') or '--'} "
                f"(due {r.get('expected_deadline') or '--'}) | "
                f"{len(r.get('missing_periods') or [])} | {r.get('verdict')} | "
                f"{'yes' if r.get('takeover_capable') else 'no'} |\n")
    for r in rows:
        if r.get("why"):
            out += f"\n- `{r['lane']}`: {r['why']}"
            if r.get("host_age_h") is not None:
                out += (f" -- host `{r.get('lane_host')}` silent "
                        f"{r['host_age_h']}h")
            if r.get("frozen_without_takeover"):
                out += (" -- **and the writer cannot declare a stand-in**, so "
                        "waiting for the host cannot fix this")
            out += "\n"
    return out + "\n"


def window_rows(report):
    """r1519: the rolling-window contract behind an `in_sync` verdict, as data.

    r1517 rendered this contract inside the board's own markdown only. Every
    other reader (the CEO report, the dashboard) loads
    results/data_lane_freshness.json, so the same row has to travel there as
    fields -- a sentence spelled in one renderer and re-derived in another is a
    second implementation of `window - behind + 1`, and the two drift the first
    time a lane changes its window (E289).

    Only lanes whose green verdict actually came from a window are returned: a
    lane with no window, or one already past it, must never be printed in
    window language (L29b -- the same rule the board's own markdown leg pins).
    """
    out = []
    shown = set()
    for r in (report or {}).get("lanes") or []:
        if not r.get("within_window"):
            continue
        win = int(r["window_trading_days"])
        behind = int(r.get("days_behind") or 0)
        basis = r.get("window_basis")
        # r1639: the same window rule belongs to several lanes, so printing its
        # basis on every lane row put one sentence on the CEO page twice -- the
        # two copies read as two independent pieces of evidence (the r1638 class,
        # caught here by Tools/page_repeat_guard.py). The rule is stated once and
        # later rows point back at it; the structured `basis` stays on every row.
        repeat = bool(basis) and (basis, win) in shown
        shown.add((basis, win))
        out.append({"lane": r.get("lane"),
                    "host": r.get("lane_host"),
                    "tail": r.get("tail"),
                    "days_behind": behind,
                    "window_trading_days": win,
                    "sessions_left": win - behind + 1,
                    "verdict": r.get("verdict"),
                    "basis": basis,
                    "basis_repeat": repeat})
    return out


def window_sentence(row):
    """One human line for a windowed lane; every number is derived, never typed.

    r1594: this line lands on the Chinese CEO page and the board, so it speaks that
    page's language. The numbers are unchanged -- only the prose moved.
    """
    tail = ("`%s`：尾部 %s，落后官方日历 **%d** 个交易日，滚动窗 **%d** 个交易日 "
            "→ 还可再走 **%d** 个交易日才欠一次刷新（差距超过 %d 即读 `stalled`）"
            % (row["lane"], row.get("tail") or "--", row["days_behind"],
               row["window_trading_days"], row["sessions_left"],
               row["window_trading_days"]))
    if row.get("basis"):
        tail += ("。依据同上（本节首行）" if row.get("basis_repeat")
                 else "。依据：%s" % row["basis"])
    return tail


def render_md(report, cert="auto"):
    head = (f"# Data lane freshness -- {report['as_of'][:10]}\n\n"
            f"Official reference: last day that must exist by "
            f"{report['close_accept_time']} = **{report['expected_last_official_day']}** "
            f"({report['calendar_days']} calendar days loaded).\n\n"
            f"Verdict: **{report['verdict']}** -- "
            f"{report['counts'].get('in_sync', 0)}/{report['n_lanes']} lanes in sync, "
            f"{report.get('n_auditable', 0)}/{report['n_lanes']} auditable from this "
            f"machine"
            + (f", worst = `{report['worst']}`" if report["worst"] else "") + ".\n\n"
            + (f"Built on **{report['machine']}** at {report['as_of']}: every tail "
               f"and period below is a reading of that machine's disk. A copy of "
               f"this file on another machine says nothing about that machine's "
               f"panels -- run the board there to read its own bytes.\n\n"
               if report.get("machine") else ""))
    cols = ("| lane | host | tail | missing (official days) | verdict | authority |\n"
            "|---|---|---|---|---|---|\n")
    body = ""
    for r in report["lanes"]:
        miss = r.get("missing_days") or []
        miss_s = f"{len(miss)}" + (f": {', '.join(miss[:6])}" +
                                   (" …" if len(miss) > 6 else "") if miss else "")
        verdict = r["verdict"]
        if r.get("within_window"):
            # r1517: this cell used to print `11 missing` beside `in_sync` with
            # nothing saying why -- the contract that made the lane green was
            # stored on the row and never rendered, so the two columns read as a
            # contradiction the reader cannot act on. The window rides in the
            # cell it explains.
            verdict += (f" (own window {r.get('days_behind')}/"
                        f"{r.get('window_trading_days')})")
        if r.get("copy_verdict"):
            verdict += f" (copy said `{r['copy_verdict']}`)"
        if r.get("panel_incomplete"):
            _pi = r["panel_incomplete"]
            verdict += (f"; panel incomplete: coverage {_pi.get('coverage_pct')}% "
                        f"< floor {_pi.get('coverage_floor_pct')}% "
                        f"(90% of symbols end {_pi.get('coverage_90')})")
        if r.get("panel_uneven"):
            # r1844: a green row over an uneven panel is the sentence this
            # board exists to refuse. Name the count and the oldest bar.
            _pr = r.get("panel_read") or {}
            verdict += (f"; {_pr.get('n_laggards')} of "
                        f"{_pr.get('per_file') or _pr.get('files')} symbols "
                        f"stop at {_pr.get('oldest')}")
        body += (f"| `{r['lane']}` | {r.get('lane_host')} | {r.get('tail') or '--'} | "
                 f"{miss_s} | {verdict} | {r.get('authority')} |\n")
    tailnote = ""
    fatal = [r for r in report["lanes"] if r.get("loss_mode")
             and r.get("copy_verdict", r["verdict"]) in ("stalled", "behind_1d")]
    if fatal:
        tailnote = "\n## Lanes where a missed day cannot be recovered\n\n"
        for r in fatal:
            tailnote += f"- `{r['lane']}`: {r['loss_mode']}\n"
    uneven = [r for r in report["lanes"] if r.get("panel_uneven")]
    if uneven:
        # r1844: the panel reached the day; some of its symbols did not. The
        # table says how many, this says which -- "2 of 10 symbols behind" is
        # actionable only once a reader can see whether their book reads one of
        # them (the futures roll book picks contracts out of this panel).
        tailnote += ("\n## Panels where not every symbol is current\n\n"
                     "Each lane below has reached the official day, so its row "
                     "is not late -- but some of the symbols inside it stop "
                     "earlier. A reader who only watches the lane's tail reads "
                     "a green row and trades one of these names at an older "
                     "bar.\n\n")
        for r in uneven:
            _pr = r.get("panel_read") or {}
            _lg = ", ".join(_pr.get("laggards") or [])
            _more = " …" if _pr.get("laggards_truncated") else ""
            tailnote += (f"- `{r['lane']}`: newest {r.get('panel_tail')}, "
                         f"oldest {_pr.get('oldest')} -- "
                         f"{_pr.get('n_laggards')} laggard(s): {_lg}{_more}\n")
    # r1575: a lane behind its own promise has one of two problems -- the source
    # refused us, or nobody ran it. The collector records which; print its words
    # rather than leaving the reader to re-diagnose the same red row every round.
    caused = [r for r in report["lanes"] if r.get("collector_cause")]
    if caused:
        tailnote += ("\n## Why the late lanes stopped\n\n"
                     "The collector's own last words, quoted rather than re-derived. "
                     "An empty cause means the lane was simply never run on this host.\n\n")
        for r in caused:
            cc = r["collector_cause"]
            bits = []
            _ex = cc.get("last_refresh_exit", cc.get("exit"))
            if _ex is not None:
                bits.append("last exit %s" % _ex)
            if cc.get("run_target"):
                bits.append("target %s" % cc["run_target"])
            if cc.get("last_spawn_attempt"):
                bits.append("attempt %s" % cc["last_spawn_attempt"])
            for _k, _v in sorted((cc.get("errors") or {}).items()):
                bits.append("%s: %s" % (_k, str(_v)[:140]))
            tailnote += "- `%s`: %s\n" % (r["lane"],
                                          " | ".join(bits) or "no cause published")
    # r1881: "behind by a day" and "a bar nobody fetched" are the same column and
    # different jobs. A lane whose writer lands after midnight carries that clock
    # in its own history; print the distribution and let the reader see whether
    # this gap is inside it (schedule) or past it (a bar that never arrived).
    clocked = [r for r in report["lanes"] if r.get("arrival_clock")]
    if clocked:
        tailnote += ("\n## Whose clock is the gap on\n\n"
                     "A lane that lands its bars after midnight reads `behind_1d` "
                     "every ordinary afternoon. The arrival face measures that "
                     "clock (days from a session to the commit that carries it, "
                     "bulk imports excluded); a gap inside it is the writer's own "
                     "schedule, and only a gap past it is a bar nobody fetched.\n\n")
        for r in clocked:
            ac = r["arrival_clock"]
            _sh = ac.get("share_next_day_or_later")
            _shp = ("%s%%" % round(float(_sh) * 100.0, 1)
                    if isinstance(_sh, (int, float)) else "?")
            tailnote += ("- `%s`: verdict `%s`, gap %s day(s) vs the collector's "
                         "own clock (median %s / p90 %s day(s), %s next-day-or-"
                         "later, n=%s, face built %s) -- %s the clock\n"
                         % (r["lane"], r.get("verdict"), ac.get("gap_days"),
                            ac.get("median"), ac.get("p90"), _shp, ac.get("n"),
                            str(ac.get("generated") or "?")[:16],
                            "inside" if ac.get("within_clock") else "PAST"))
    # r1517: a rolling-window lane owes nothing inside its window, so the table
    # can print "11 missing" next to "in_sync" -- true, and useless. This
    # section prints the contract that produced the green verdict and the
    # number of sessions left before the collector has to fire, so the reader
    # knows whether to act today (0 left) or not at all.
    windowed = window_rows(report)
    if windowed:
        tailnote += ("\n## Lanes judged against their own window\n\n"
                     "These lanes do not owe every official day: their collector "
                     "refreshes on a rolling window of trading days, so a gap "
                     "inside that window is the design and the verdict is "
                     "`in_sync`. The row's `missing` column counts official days "
                     "since the tail; the window below is the lane's own promise, "
                     "and the sessions-left number says when that promise runs "
                     "out.\n\n")
        for r in windowed:
            tailnote += "- " + window_sentence(r) + "\n"
    # r1266: a hole count hides which holes were somebody's decision. The
    # auditing face already sorts every past hole by cause; print the split so a
    # reader stops waiting for a stand-in to fill days that are simply gone.
    bycause = [r for r in report["lanes"]
               if isinstance(r.get("holes_by_cause"), dict)
               and r["holes_by_cause"]]
    if bycause:
        tailnote += ("\n## Who was awake on the days that are missing\n\n"
                     "Each missing day below is classified by its own collector. "
                     "`takeover_possible` means another machine was awake inside "
                     "the capture window and nobody declared a stand-in: that day "
                     "was movable *at the time*. Every other cause means no "
                     "machine was sampling. Either way the day is behind us -- a "
                     "takeover declared today starts capturing today.\n\n")
        for r in bycause:
            parts = ", ".join(f"{k} {v}" for k, v in
                              sorted(r["holes_by_cause"].items()))
            # The collector's ledger covers the whole lane history; this row's
            # `missing` only counts days after the lane's last captured day.
            # Printing one number over the other's breakdown would be a count
            # that does not match its parts, so both are named.
            holes_total = sum(int(v) for v in r["holes_by_cause"].values()
                              if isinstance(v, int))
            tail_gap = (f"{r.get('n_missing')} missing day(s) after the lane's "
                        f"last captured day")
            if holes_total == r.get("n_missing"):
                scope = tail_gap
            else:
                scope = (f"{tail_gap}, out of {holes_total} hole(s) recorded "
                         f"since the lane started")
            tailnote += f"- `{r['lane']}`: {scope} ({parts})\n"
    why = [r for r in report["lanes"] if r.get("why")]
    disk = report.get("disk") or {}
    disks = ""
    if disk.get("sentence"):
        disks = ("\n## Whose disk these numbers are on\n\n"
                 f"{disk['sentence']}\n\n")
        for g in disk.get("groups") or []:
            disks += (f"- `{g['machine']}`: {', '.join(g.get('lanes') or [])}"
                      f"{'' if g.get('alive') is not False else ' (host down)'}\n")
    if report.get("hosts_down"):
        tailnote += ("\n## Hosts that stopped reporting\n\n"
                     "These lanes cannot be certified here and the machine that "
                     "is supposed to collect them has not written a heartbeat "
                     f"for more than {report.get('host_down_hours')}h. Until it "
                     "comes back the numbers below are this machine's stale "
                     "copies, not the company's data.\n\n")
        for host in report["hosts_down"]:
            h = (report.get("hosts") or {}).get(host) or {}
            age = h.get("age_h")
            tailnote += (f"- `{host}`: last seen {h.get('last_seen')}"
                         + (f" ({age}h ago)" if age is not None else "")
                         + f" -- holding back {', '.join(h.get('lanes_unverifiable') or [])}\n")
    if report.get("hosts_silent"):
        # D-20261108-14: its own section -- a silent owner is not the same alarm
        # as a lane that stopped, and merging the two hid nine lanes for 194h
        tailnote += ("\n## Owners that stopped reporting\n\n"
                     "A different question from the section above: these "
                     "machines have written no heartbeat for more than "
                     f"{report.get('host_silent_hours')}h, so the lanes they own "
                     "are being judged from whatever was last committed. A lane "
                     "here can still read `in_sync` -- the number is old, the "
                     "owner is gone, and nobody would notice the day the file "
                     "stops being written.\n\n")
        for host in report["hosts_silent"]:
            h = (report.get("hosts") or {}).get(host) or {}
            age = h.get("age_h")
            tailnote += (f"- `{host}`: last seen {h.get('last_seen')}"
                         + (f" ({age}h ago)" if age is not None else "")
                         + f" -- owns {', '.join(h.get('silent_lanes') or [])}\n")
            over = h.get("silent_taken_over") or {}
            if over:
                tailnote += ("  - already covered by a declared stand-in: "
                             + ", ".join(f"{l} <- {b}" for l, b in over.items())
                             + " (nothing to wait for)\n")
            waiting = h.get("silent_waiting") or []
            if waiting:
                tailnote += ("  - nobody is covering these: "
                             + ", ".join(waiting) + "\n")
    unm = report.get("unmeasured_lanes") or []
    if unm:
        tailnote += ("\n## Lanes the coverage rule caught, with no reader\n\n"
                     "`config/lane_hosts.json` declares these lanes; this board "
                     "has no extractor for them, so nothing is measuring them. "
                     "They are listed instead of omitted -- a lane nobody reads "
                     "and a lane that produces nothing must not look the same.\n\n")
        for name in unm:
            tailnote += f"- `{name}`: declared by the map, unmeasured here\n"
    frozen = report.get("frozen_without_takeover") or []
    if frozen:
        tailnote += ("\n## Lanes nobody can pick up while the host is away\n\n"
                     "These are not waiting on patience. The host is silent and "
                     "the collector has no declared-takeover path, so **no "
                     "machine is allowed to move them** -- the last written "
                     "envelope stays the newest number the company has, and "
                     "each day that passes is gone for good where the face is "
                     "forward-accumulation only. Unblocking one is a decision "
                     "(reassign the lane, or give its collector the same "
                     "stale-takeover rule the other eight lanes already have), "
                     "not a retry.\n\n")
        for name in frozen:
            row = next((r for r in report["lanes"] if r["lane"] == name), {})
            w = row.get("writer")
            tailnote += (f"- `{name}`: "
                         + (f"writer `{w}` has no `{TAKEOVER_MARKER}` path\n"
                            if w else
                            "the row reads another face rather than a collector "
                            "of its own, so there is nothing to reassign\n"))
    if why:
        tailnote += ("\n## Why some lanes cannot be certified here\n\n"
                     "A status envelope is committed by whichever machine ran the "
                     "leg, and every machine also keeps its own gitignored copy of "
                     "the data. Neither names its writer, so a tail that reads "
                     "late can be a dead lane or a stale copy of a live one.\n\n")
        for r in why:
            tailnote += f"- `{r['lane']}`: {r['why']}\n"
    stale_env = [r for r in report["lanes"] if r.get("envelope_stale")]
    if stale_env:
        tailnote += ("\n## Envelopes older than the panel they describe\n\n"
                     "A status envelope is a committed file, so a branch switch or "
                     "a rebase can restore an older copy of it. Where this host can "
                     "read the panel itself the panel is the measurement: the "
                     "staleness is printed here instead of being read as a stall.\n\n")
        for r in stale_env:
            lag = r.get("envelope_lag_days")
            tailnote += (f"- `{r['lane']}`: envelope says {r['envelope_tail']}, "
                         f"panel holds {r['panel_tail']}"
                         + (f" ({lag} official days behind)" if lag is not None
                            else " (past the calendar, day count N/A)")
                         + "\n")
    cohort = [r for r in report["lanes"] if r.get("stale_cohort")]
    if cohort:
        tailnote += ("\n## Members sitting outside the active cohort\n\n"
                     "These are named by the face that audits the panel, with the "
                     "reason the lane's own receipt gives. A pinned member and a "
                     "source that ended are decisions already taken; a member with "
                     "**no declaration** is a feed that stopped, and that is the "
                     "only line here that needs somebody to act.\n\n")
        for r in cohort:
            sc = r["stale_cohort"]
            shown = sc["names"][:STALE_COHORT_SHOW]
            tailnote += (f"- `{r['lane']}`: " + ", ".join(
                f"`{c.get('stem')}` ({c.get('reason') or '**no declaration**'}@"
                f"{c.get('tail_bar')})" for c in shown)
                + (" ..." if len(sc["names"]) > len(shown) or sc.get("truncated") else "")
                + (f" -- {len(sc['unexplained'])} undeclared"
                   if sc.get("unexplained") else " -- all declared")
                + f" (audited by {sc.get('audited_by') or 'an unnamed face'})\n")
    # r1927: a row can carry a certification without being a sampled per-symbol
    # panel (repo/futures read 10-11 files whole). That scan can still be older
    # than the tail the row prints, and the gate demands the page NAME that
    # certified tail -- the row was carrying the disclosure in JSON only, so a
    # reader of the markdown saw "tail 11-20" with no sign the last full scan
    # read 11-19. Include every certified row; the row says which unit it read.
    sampled = [r for r in report["lanes"]
               if (r.get("panel_read") or {}).get("sampled")
               or isinstance(r.get("cert"), dict)]
    behind = [r for r in report["lanes"] if r.get("panel_behind_envelope")]
    repl = report.get("local_replicas") or {}
    if behind:
        # r1273: the per-lane list below answers "which lane, how far". It never
        # answered "so what" -- whether the bytes a research run HERE would read
        # are the certified ones. The summary sentence is derived once and rides
        # above its own detail rather than as a second section (one rule, one
        # implementation: replica_face).
        tailnote += ("\n## Copies that hold less than their envelope claims\n\n"
                     + ((repl.get("sentence") + "\n\n")
                        if repl.get("sentence") else "")
                     + "The envelope is what some machine says it collected; the "
                     "panel is what is on this disk. Where the copy is behind "
                     "its own envelope the row cannot be read as current here, "
                     "even though the lane itself may be alive elsewhere.\n\n")
        for r in behind:
            n = r.get("panel_behind_days")
            tailnote += (f"- `{r['lane']}`: envelope says "
                         f"{r['panel_behind_envelope']}, this copy holds "
                         f"{r.get('panel_tail')}"
                         + (f" ({n} official days behind)" if n else "")
                         + "\n")
    if sampled:
        tailnote += ("\n## Tails read from a sample\n\n"
                     "The per-symbol panels hold thousands of files, so their "
                     "tail is read through an evenly spaced sample rather than a "
                     "full sweep. A sample can miss a single laggard symbol; it "
                     "cannot miss a panel that stopped weeks ago. Each row below "
                     "says how many symbols were read out of how many. Small "
                     "panels read whole (marked `files`) are listed too whenever a "
                     "full-scan certification exists for them: that scan can be "
                     "older than the tail this board prints, and this section is "
                     "where that older tail is named.\n\n")
        cert_rows = {}
        cert_as_of = None
        cert_machine = None
        # r1578: when the rows carry their own certification (attach_cert in
        # run()), the page quotes THAT one -- re-reading the file here would
        # describe a scan the row was never checked against, which is the
        # second-copy defect the row block exists to close.
        _row_cert = {r["lane"]: r["cert"] for r in sampled
                     if isinstance(r.get("cert"), dict)}
        if _row_cert:
            for _lane, _b in _row_cert.items():
                cert_rows[_lane] = {
                    "full_tail": _b.get("full_tail"),
                    "tail_holders": _b.get("holders"),
                    "files": _b.get("files"),
                    "tail_holder_share": _b.get("tail_holder_share"),
                    "thin_tail": _b.get("thin_tail")}
            cert_as_of = next(iter(_row_cert.values())).get("certified_as_of")
            cert_machine = next(iter(_row_cert.values())).get("machine")
        else:
            if cert == "auto":
                cert = read_certification()
            if isinstance(cert, dict):
                cert_rows = cert.get("rows") or {}
                cert_as_of = cert.get("as_of")
                cert_machine = cert.get("machine")
        for r in sampled:
            pr = r["panel_read"]
            _unit = "symbols" if pr.get("sampled") else "files"
            tailnote += (f"- `{r['lane']}`: {pr.get('per_file')} of "
                         f"{pr.get('files')} {_unit} read, tail "
                         f"{r.get('panel_tail') or r.get('tail')}"
                         + _holder_sentence(r, cert_rows.get(r["lane"]),
                                            cert_as_of, cert_machine)
                         + "\n")
        # r1261: the sample is certified against a full scan, and that scan also
        # says how many symbols hold the newest bar -- a tail held by two files
        # is one symbol's bar, not the panel's.
        tailnote += ("\nFull-scan certification of exactly these rows: "
                     "`scripts/data_lane_freshness.py certify` -> "
                     "`docs/data_lanes/TAIL_CERTIFICATION.md` "
                     "(it re-reads every file and names the symbols that sit "
                     "behind the newest bar).\n")
    return (head + disks + cols + body + tailnote
            + render_period_md(report.get("period_lanes")))


# ---------------------------------------------------------------- selftest

def selftest():
    """Hermetic legs: no network, tmpdir fixtures, calendar is synthetic."""
    import tempfile
    days = ["2026-10-20", "2026-10-21", "2026-10-22", "2026-10-23",
            "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29"]
    now = dt.datetime(2026, 10, 29, 20, 0)     # after the close on 10-29

    def run_lane(spec, root):
        rep = audit(days, now, lanes=[spec], root=root)
        return rep["lanes"][0]

    # L1 the reference boundary: before 15:30 today is not expected yet
    v_pre, _, exp_pre = judge(None, days, dt.datetime(2026, 10, 29, 9, 0))
    assert exp_pre == "2026-10-28", exp_pre
    print("[PASS] L1 before 15:30 today's bar is not expected", flush=True)

    # L2 day_files: newest file wins, and the count is the file count
    with tempfile.TemporaryDirectory() as td:
        d = os.path.join(td, "heat")
        os.makedirs(d)
        for name in ("20261027.json", "20261020.json", "notes.txt"):
            open(os.path.join(d, name), "w").close()
        row = run_lane({"lane": "heat", "kind": "day_files", "dir": "heat"}, td)
        assert row["tail"] == "2026-10-27", row
        assert row["missing_days"] == ["2026-10-28", "2026-10-29"], row
        # no host is named for this fixture, so the reading survives as
        # copy_verdict and the verdict itself refuses to certify it
        assert row["verdict"] == "unverifiable", row
        assert row["copy_verdict"] == "stalled", row
        print("[PASS] L2 day_files tail + 2 missing official days", flush=True)

    # L3 a lane with no artifact is absent, never zero/in_sync
    with tempfile.TemporaryDirectory() as td:
        row = run_lane({"lane": "x", "kind": "day_files", "dir": "nope"}, td)
        assert row["tail"] is None and row["verdict"] == "absent", row
        row = run_lane({"lane": "y", "kind": "status", "path": "nope.json",
                        "key": "cutoff"}, td)
        assert row["verdict"] == "absent" and row.get("missing_artifact"), row
        print("[PASS] L3 absent lanes read absent (never 0 / never in_sync)",
              flush=True)

    # L4 in_sync, today_pending, behind_1d, stalled are four distinct verdicts
    cases = [("2026-10-29", "in_sync", 0),
             ("2026-10-28", "today_pending", 1),
             ("2026-10-27", "stalled", 2),
             ("2026-10-20", "stalled", 7)]
    for tail, want, n in cases:
        v, miss, _ = judge(tail, days, now)
        assert v == want, (tail, v, want)
        assert len(miss) == n, (tail, miss)
        print(f"[PASS] L4 {tail} -> {want} ({n} missing)", flush=True)

    # L4b behind_1d only exists when the expectation is an OLDER day: a
    # Monday-morning run cannot expect Monday's bar, so one day behind is 10-23
    v, miss, exp = judge("2026-10-22", days, dt.datetime(2026, 10, 26, 10, 0))
    assert (v, miss, exp) == ("behind_1d", ["2026-10-23"], "2026-10-23"), (v, miss, exp)
    print("[PASS] L4b one older day behind -> behind_1d (not today_pending)", flush=True)

    # L5 four minutes past the close today IS expected (the 15:30 line)
    v, miss, exp = judge("2026-10-28", days, dt.datetime(2026, 10, 29, 15, 34))
    assert exp == "2026-10-29" and v == "today_pending" and \
        miss == ["2026-10-29"], (exp, v, miss)
    print("[PASS] L5 15:34 today is expected -> today_pending", flush=True)

    # L6 status lanes read the dotted key and refuse a prose value
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "s.json")
        json.dump({"panel": {"cutoff": "2026-10-28"}, "note": "x"}, open(p, "w"))
        row = run_lane({"lane": "mf", "kind": "status", "path": "s.json",
                        "key": "panel.cutoff"}, td)
        assert row["tail"] == "2026-10-28", row
        assert row["copy_verdict"] == "today_pending", row
        # now the envelope names its writer AND the writer is the lane host
        json.dump({"panel": {"cutoff": "2026-10-28"}, "machine": "bm-a"},
                  open(p, "w"))
        row = run_lane({"lane": "mf", "kind": "status", "path": "s.json",
                        "key": "panel.cutoff", "owner": "bm-a"}, td)
        assert row["authority"] == "host_envelope" and row["auditable"], row
        assert row["verdict"] == "today_pending", row
        print("[PASS] L6b an envelope that names its own host is certifiable",
              flush=True)
        json.dump({"panel": {"cutoff": "panel 2026-10-14 (bars due)"}}, open(p, "w"))
        row = run_lane({"lane": "mf", "kind": "status", "path": "s.json",
                        "key": "panel.cutoff"}, td)
        assert row["tail"] is None and row["verdict"] == "absent", row
        print("[PASS] L6 status lane reads dates, refuses prose", flush=True)

    # L7 zt_days: the tail is the newest across faces, per-face tails kept
    with tempfile.TemporaryDirectory() as td:
        json.dump({"zt": ["2026-10-20", "2026-10-21"],
                   "strong": ["2026-10-22"]},
                  open(os.path.join(td, "cd.json"), "w"))
        row = run_lane({"lane": "zt", "kind": "zt_days", "path": "cd.json"}, td)
        assert row["tail"] == "2026-10-22" and row["n_missing"] == 5, row
        assert row["faces"] == {"zt": "2026-10-21", "strong": "2026-10-22"}, row
        print("[PASS] L7 zt_days tail is newest across faces", flush=True)

    # L8 external lane: cited verdict travels, and disagreement is printed
    with tempfile.TemporaryDirectory() as td:
        json.dump({"panel": {"effective_cutoff": "2026-10-20"},
                   "verdict": "in_sync"}, open(os.path.join(td, "e.json"), "w"))
        row = run_lane({"lane": "etf", "kind": "external", "path": "e.json",
                        "tail_key": "panel.effective_cutoff",
                        "verdict_key": "verdict"}, td)
        assert row["copy_verdict"] == "stalled" and row["cited_verdict"] == "in_sync"
        assert row["face_disagreement"] is True, row
        print("[PASS] L8 external lane flags a disagreeing face", flush=True)

    # L9 one unreadable lane must not take the board down
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "bad.json"), "w").write("{not json")
        rep = audit(days, now, lanes=[
            {"lane": "bad", "kind": "status", "path": "bad.json", "key": "x"},
            {"lane": "good", "kind": "status", "path": "bad.json", "key": "x"}],
            root=td)
        assert rep["counts"].get("unreadable") == 2, rep["counts"]
        assert rep["verdict"] == "attention"
        print("[PASS] L9 unreadable lanes are reported, not raised", flush=True)

    # L9b a closed face is retired, not late -- and it may not enter `worst`
    with tempfile.TemporaryDirectory() as td:
        json.dump({"panel": {"max_collected": "2026-09-30"}, "machine": "bm-a"},
                  open(os.path.join(td, "o.json"), "w"))
        rep = audit(days, now, root=td, lanes=[
            {"lane": "options", "kind": "status", "path": "o.json",
             "key": "panel.max_collected", "owner": "bm-a",
             "retired": "O-20261009-1105 closed this face"},
            {"lane": "live", "kind": "status", "path": "o.json",
             "key": "panel.max_collected", "owner": "bm-a"}])
        _o = {r["lane"]: r for r in rep["lanes"]}
        assert _o["options"]["verdict"] == "retired", _o["options"]
        assert _o["options"]["copy_verdict"] == "stalled", _o["options"]
        assert rep["worst"] == "live", rep["worst"]
        assert rep["counts"] == {"retired": 1, "stalled": 1}, rep["counts"]
        print("[PASS] L9b a retired face is not counted as a stall", flush=True)

    # L10 the markdown carries every lane and the fatal-loss section
    rep = {"as_of": "2026-10-29T20:00:00", "close_accept_time": "15:30",
           "expected_last_official_day": "2026-10-29", "calendar_days": 8,
           "verdict": "attention", "counts": {"stalled": 1}, "n_lanes": 1,
           "worst": "heat",
           "lanes": [{"lane": "heat", "lane_host": "bm-a", "owner": "bm-a",
                      "tail": "2026-10-20",
                      "missing_days": ["2026-10-21"], "verdict": "stalled",
                      "authority": "host_copy",
                      "loss_mode": "no history upstream"}]}
    md = render_md(rep)
    assert "| `heat` | bm-a | 2026-10-20 |" in md and "cannot be recovered" in md
    print("[PASS] L10 markdown names every lane + loss mode", flush=True)

    # L11 a lane nobody can certify whose host stopped reporting is an outage
    # with a name on it, not an open question (2026-10-30: seven unverifiable
    # lanes and no culprit printed -- the reader could not act on the board)
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"clock_read": "2026-10-29T04:18:13+08:00"},
                  open(os.path.join(td, "m", "bm-b.json"), "w"))
        json.dump({"clock_read": "2026-10-29T19:50:00+08:00"},
                  open(os.path.join(td, "m", "bm-c.json"), "w"))
        json.dump({"panel": {"cut": "2026-10-20"}, "machine": "bm-a"},
                  open(os.path.join(td, "mf.json"), "w"))
        json.dump({"panel": {"cut": "2026-10-29"}, "machine": "bm-c"},
                  open(os.path.join(td, "ok.json"), "w"))
        rep = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                    lanes=[
                        {"lane": "moneyflow", "kind": "status",
                         "path": "mf.json", "key": "panel.cut", "owner": "bm-b"},
                        {"lane": "marks", "kind": "status", "path": "ok.json",
                         "key": "panel.cut", "owner": "bm-c"}])
        _o = {r["lane"]: r for r in rep["lanes"]}
        assert _o["moneyflow"]["verdict"] == "unverifiable", _o["moneyflow"]
        assert _o["moneyflow"]["host_alive"] is False, _o["moneyflow"]
        assert _o["moneyflow"]["host_age_h"] > HOST_DOWN_H, _o["moneyflow"]
        assert _o["marks"]["host_alive"] is True, _o["marks"]
        assert rep["hosts_down"] == ["bm-b"], rep["hosts_down"]
        assert rep["lanes_hostage"] == ["moneyflow"], rep["lanes_hostage"]
        assert rep["verdict"] == "host_down", rep["verdict"]
        md = render_md(rep)
        assert "`bm-b`" in md and "holding back moneyflow" in md, md
        print("[PASS] L11 a dead host is named and its hostage lanes listed",
              flush=True)

    # L12 an absent heartbeat is unknown, never "dead" (fail-open, no libel)
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"panel": {"cut": "2026-10-20"}, "machine": "bm-a"},
                  open(os.path.join(td, "mf.json"), "w"))
        rep = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                    lanes=[{"lane": "heat", "kind": "status", "path": "mf.json",
                            "key": "panel.cut", "owner": "bm-b"}])
        r = rep["lanes"][0]
        assert r["verdict"] == "unverifiable" and r["host_alive"] is None, r
        assert rep["hosts_down"] == [] and rep["verdict"] == "uncertified", rep
        print("[PASS] L12 no heartbeat file reads unknown, not dead", flush=True)

    # L13 a DECLARED takeover is the authority; an anonymous foreign writer
    # is not (T25, r1161: the heat rows are machine-local, so the only thing a
    # takeover can move is the declaration -- and that must be honoured)
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"heartbeat_epoch_utc": int(dt.datetime.now().timestamp())},
                  open(os.path.join(td, "m", "bm-a.json"), "w"))
        spec = [{"lane": "heat", "kind": "status", "path": "h.json",
                 "key": "latest_snapshot", "owner": "bm-b"}]
        json.dump({"machine": "bm-a", "latest_snapshot": "2026-10-20",
                   "authority": {"lane_owner": "bm-b", "writer_machine": "bm-a",
                                 "data_face_machine": "bm-a",
                                 "declared_takeover": True,
                                 "took_over_by": "bm-a"}},
                  open(os.path.join(td, "h.json"), "w"))
        r = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                  lanes=spec)["lanes"][0]
        assert r["authority"] == "declared_takeover", r
        assert r["verdict"] != "unverifiable", r
        assert r["data_face_machine"] == "bm-a", r
        assert r["owner"] == "bm-b" and r["lane_host"] == "bm-b", r
        json.dump({"machine": "bm-a", "latest_snapshot": "2026-10-20"},
                  open(os.path.join(td, "h.json"), "w"))
        r2 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                   lanes=spec)["lanes"][0]
        assert r2["authority"] == "non_host_envelope", r2
        assert r2["verdict"] == "unverifiable", r2
        print("[PASS] L13 a declared takeover is auditable, an undeclared "
              "foreign envelope is not", flush=True)

        # L19 (r1256) the canonical authority block IS an attribution: an
        # envelope that names its writer only there must not read as "somebody
        # anonymous wrote this". Live 2026-11-07: update_astock_daily declared
        # its takeover and the board still refused to certify a panel this very
        # host was building.
        json.dump({"latest_snapshot": "2026-10-20",
                   "authority": {"lane_owner": "bm-b", "writer_machine": "bm-a",
                                 "data_face_machine": "bm-a",
                                 "declared_takeover": True,
                                 "took_over_by": "bm-a"}},
                  open(os.path.join(td, "h.json"), "w"))
        r3 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                   lanes=spec)["lanes"][0]
        assert r3["reported_by"] == "bm-a", r3
        assert r3["authority"] == "declared_takeover", r3
        assert r3["verdict"] != "unverifiable", r3
        print("[PASS] L19 an authority block attributes the writer, so a "
              "declared stand-in is not read as an anonymous foreign write",
              flush=True)

        # L20 (r1257) the older half-shape must be named, not shrugged at: a
        # takeover in `takeover{}` with no `authority.took_over_by` is a
        # declaration no reader can see. Live 2026-11-07: update_zt_pool had
        # published it every run since 10-29 and this board printed the lane
        # `unverifiable` for nine days without saying why.
        json.dump({"machine": "bm-a", "latest_snapshot": "2026-10-20",
                   "takeover": {"owner": "bm-b", "by": "bm-a",
                                "reason": "owner bm-b silent 191.3h >= 120min",
                                "ts": "2026-11-07T11:57:00"}},
                  open(os.path.join(td, "h.json"), "w"))
        r4 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                   lanes=spec)["lanes"][0]
        assert r4["verdict"] == "unverifiable", r4
        assert r4.get("unread_takeover_by") == "bm-a", r4
        assert "takeover{}" in (r4.get("why") or ""), r4
        assert r4["why"].startswith("bm-a declared a stand-in"), r4["why"]
        print("[PASS] L20 a stand-in declared in the old shape is named as "
              "unreadable, not left as an anonymous write", flush=True)

    # L14 whose disk: a lane this machine cannot certify is not a gap on this
    # machine -- it is somebody else's disk, and the sentence must name it
    # (r1162: r1159 named the dead host, but the two human faces still only
    # printed "cannot certify here", which is a fact about our copy)
    rows = [
        {"lane": "heat", "verdict": "unverifiable", "authority": "non_host_copy",
         "lane_host": "bm-b"},
        {"lane": "repo", "verdict": "unverifiable",
         "authority": "non_host_envelope", "reported_by": "bm-a",
         "lane_host": "bm-b"},
        {"lane": "futures", "verdict": "in_sync", "authority": "host_envelope",
         "reported_by": "bm-a", "lane_host": "bm-a", "auditable": True},
        {"lane": "options", "verdict": "retired", "authority": "unattributed"},
    ]
    d = disk_face(rows, {"bm-b": {"alive": False, "age_h": 11.8,
                                  "last_seen": "2026-10-29T18:18:13+08:00"}},
                  here="bm-a")
    assert d["n_lanes"] == 3 and d["n_offhost"] == 2 and d["n_here"] == 1, d
    assert [g["machine"] for g in d["groups"]] == ["bm-b"], d
    assert d["groups"][0]["n"] == 2 and d["groups"][0]["alive"] is False, d
    assert "bm-b" in d["sentence"] and "11.8h" in d["sentence"], d["sentence"]
    assert "本机盘上的 1 条里 1 条可核实" in d["sentence"], d["sentence"]
    assert "options" not in d["offhost_lanes"], d          # retired owes nothing
    print("[PASS] L14 a lane on somebody else's disk is named, per machine, "
          "and a retired face is not a gap", flush=True)

    # L15 the honest poles: all-ours, ours-but-unsigned, and empty. An unsigned
    # envelope whose bytes sit here is ON this disk and still uncertified -- the
    # two questions must not collapse into one (live case: etf_panel)
    d2 = disk_face([{"lane": "lhb", "verdict": "in_sync",
                     "authority": "host_envelope", "reported_by": "bm-a",
                     "auditable": True}], here="bm-a")
    assert d2["n_offhost"] == 0 and d2["groups"] == [], d2
    assert "全都落在本机盘上" in d2["sentence"], d2["sentence"]
    assert "1 条有署名可核实" in d2["sentence"], d2["sentence"]
    d2b = disk_face([{"lane": "etf_panel", "verdict": "unverifiable",
                      "authority": "unattributed", "lane_host": "bm-a",
                      "auditable": False}], here="bm-a")
    assert d2b["n_offhost"] == 0 and d2b["n_here"] == 1, d2b
    assert "1 条连署名都没有" in d2b["sentence"] or "没有署名" in d2b["sentence"], \
        d2b["sentence"]
    d3 = disk_face([])
    assert d3["n_lanes"] == 0 and "无从谈起" in d3["sentence"], d3
    print("[PASS] L15 all-ours and empty boards read honestly, not as a "
          "zero-row gap", flush=True)

    # L16 (r1380) the sentence must name the OBSERVER. One shared file, rewritten
    # by whichever machine ran the chain, and "本机" means a different disk on each
    # of them -- an unnamed sentence is a sentence about nobody, and the same rows
    # read from two hosts must not produce two identical sentences.
    _rows = [{"lane": "heat", "verdict": "unverifiable",
              "authority": "non_host_copy", "lane_host": "bm-b"}]
    _hc = {"bm-b": {"alive": True, "age_h": 0.4}}
    a_side = disk_face(_rows, _hc, here="bm-a")
    c_side = disk_face(_rows, _hc, here="bm-c")
    assert a_side["n_offhost"] == c_side["n_offhost"] == 1, (a_side, c_side)
    assert "bm-a" in a_side["sentence"] and "bm-c" in c_side["sentence"], \
        (a_side["sentence"], c_side["sentence"])
    assert a_side["sentence"] != c_side["sentence"], "observer is not named"
    assert a_side["observer"] == "bm-a", a_side
    # an unknown observer is not a name: it must not print "本机 unknown"
    _u = disk_face(_rows, _hc, here="unknown")
    assert "unknown" not in _u["sentence"], _u["sentence"]
    print("[PASS] L16 the disk sentence names its observer, so the same rows "
          "read from two hosts are attributable, not contradictory", flush=True)

    # L17 (r1255) the envelope is a report about the panel, never a substitute
    # for it: an OLDER committed envelope (restored by a rebase) must not make a
    # lane that already holds newer bars read as stalled.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        os.makedirs(os.path.join(td, "px"))
        json.dump({"heartbeat_epoch_utc": int(dt.datetime.now().timestamp())},
                  open(os.path.join(td, "m", "bm-a.json"), "w"))
        json.dump({"machine": "bm-a", "data_cutoff": "2026-10-30"},
                  open(os.path.join(td, "s.json"), "w"))
        for name, day in (("IF.csv", "2026-11-06"), ("AU.csv", "2026-11-06")):
            with open(os.path.join(td, "px", name), "w") as f:
                f.write("2026-10-30,1,2,3,4\n" + day + ",9,9,9,9\n")
        spec = [{"lane": "futures", "kind": "status", "path": "s.json",
                 "key": "data_cutoff", "owner": "bm-a",
                 "panel_csv": {"dir": "px", "pattern": "*.csv"}}]
        r = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                  lanes=spec)["lanes"][0]
        assert r["tail"] == "2026-11-06", r          # the panel wins
        assert r["verdict"] == "in_sync", r
        assert r["envelope_stale"] is True, r
        assert r["envelope_tail"] == "2026-10-30", r
        assert r["envelope_lag_days"] is None and \
            r["envelope_lag_beyond_calendar"] is True, r
        assert r["panel_tail"] == "2026-11-06", r

        # L18 the opposite direction is NOT a licence to borrow: a panel that
        # lags its own envelope must not heal the verdict.
        json.dump({"machine": "bm-a", "data_cutoff": "2026-11-06"},
                  open(os.path.join(td, "s.json"), "w"))
        for name in ("IF.csv", "AU.csv"):
            with open(os.path.join(td, "px", name), "w") as f:
                f.write("2026-10-20,1,2,3,4\n")
        r2 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                   lanes=spec)["lanes"][0]
        assert r2["tail"] == "2026-11-06", r2         # envelope still governs
        assert r2["envelope_stale"] is False, r2
        # r1259: and the gap is named rather than left to the reader
        assert r2["panel_behind_envelope"] == "2026-11-06", r2
        assert r2["panel_behind_days"] >= 1, r2
        assert r2["verdict"] in ("in_sync", "today_pending"), r2
    print("[PASS] L17/L18 an older envelope cannot stall a lane that holds "
          "newer bars, and a lagging panel cannot heal a lagging envelope",
          flush=True)

    # L22 the per-symbol panels (5,222 files each) are read through a
    # deterministic sample, and that sample has to reach the END of the
    # alphabet -- a first-N read would call a panel current whether the tail
    # symbols had stopped or not, which is the failure this cross-check is for.
    with tempfile.TemporaryDirectory() as td:
        pdir = os.path.join(td, "per")
        os.makedirs(pdir)
        for i in range(200):
            day = "2026-11-06" if i == 199 else "2026-10-20"
            with open(os.path.join(pdir, "%06d.csv" % i), "w") as fh:
                fh.write("date,close\n%s,1.0\n" % day)
        t22, i22 = panel_tail_csv(pdir)
        assert t22 == "2026-11-06", (t22, i22)   # the last symbol, not the first 40
        assert i22.get("sampled") is True and i22["files"] == 200, i22
        assert i22["per_file"] == 40, i22        # one sampled file per slot
        # a real panel with 9 symbols is NOT sampled: the count is exact
        for i in range(200, 209):
            with open(os.path.join(pdir, "%06d.csv" % i), "w") as fh:
                fh.write("date,close\n2026-11-06,1.0\n")
        t9, i9 = panel_tail_csv(pdir, max_files=40)
        assert i9["files"] == 209 and i9["per_file"] == 40, i9
        with tempfile.TemporaryDirectory() as td2:
            os.makedirs(os.path.join(td2, "per"))
            for i in range(5):
                with open(os.path.join(td2, "per", "%06d.csv" % i), "w") as fh:
                    fh.write("date,close\n2026-11-03,1.0\n")
            _, i5 = panel_tail_csv(os.path.join(td2, "per"))
            assert i5 == {"files": 5, "per_file": 5}, i5   # no `sampled` when exact
    print("[PASS] L22 a 5,222-file panel is read by an evenly spaced sample "
          "that reaches the last symbol, and the sample is disclosed", flush=True)

    # L21 a lane whose host is silent splits in two: the ones a healthy machine
    # may declare a stand-in for, and the ones nobody is allowed to move at all.
    # Capability is read from the writer's own source, so transplanting the
    # takeover rule into that writer flips the reading without anyone editing a
    # list next to it.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        os.makedirs(os.path.join(td, "scripts"))
        json.dump({"clock_read": "2026-10-29T04:18:13+08:00"},
                  open(os.path.join(td, "m", "bm-b.json"), "w"))
        for lane, writer, body in (
                ("plain_lane", "w_plain", "print('no-op')\n"),
                ("take_lane", "w_take",
                 f"print('{TAKEOVER_MARKER} bm-b heat lane')\n")):
            with open(os.path.join(td, "scripts", writer + ".py"), "w") as fh:
                fh.write(body)
            json.dump({"machine": "bm-a", "panel": {"cut": "2026-10-20"}},
                      open(os.path.join(td, lane + ".json"), "w"))
        spec = [{"lane": ln, "kind": "status", "path": ln + ".json",
                 "key": "panel.cut", "owner": "bm-b", "writer": w}
                for ln, w in (("plain_lane", "w_plain"), ("take_lane", "w_take"))]
        rep = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                    lanes=spec)
        _o = {r["lane"]: r for r in rep["lanes"]}
        assert _o["plain_lane"]["verdict"] == "unverifiable", _o["plain_lane"]
        assert _o["plain_lane"]["host_alive"] is False, _o["plain_lane"]
        assert _o["plain_lane"]["takeover_capable"] is False, _o["plain_lane"]
        assert _o["take_lane"]["takeover_capable"] is True, _o["take_lane"]
        assert rep["frozen_without_takeover"] == ["plain_lane"], \
            rep["frozen_without_takeover"]
        md = render_md(rep)
        assert "Lanes nobody can pick up" in md, md
        _sect = md.split("Lanes nobody can pick up")[1].split("\n## ")[0]
        assert "`plain_lane`" in _sect, _sect
        assert "`w_take`" not in _sect, _sect
        # transplant the rule -> the same lane stops being a decision
        with open(os.path.join(td, "scripts", "w_plain.py"), "a") as fh:
            fh.write(f"print('{TAKEOVER_MARKER} bm-b plain lane')\n")
        rep2 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                     lanes=spec)
        assert rep2["frozen_without_takeover"] == [], \
            rep2["frozen_without_takeover"]
    print("[PASS] L21 a silent host's frozen lanes are split by whether the "
          "writer can declare a stand-in, read out of that writer", flush=True)

    # L23 the forty-file sample is a claim about a 5,222-file panel; the full
    # read is the measurement. The fixture puts the newest bar on an interior
    # symbol the sample never opens, so the two disagree -- and the certification
    # has to say so, name the lane, and count the symbols sitting behind it.
    with tempfile.TemporaryDirectory() as td:
        pdir = os.path.join(td, "per")
        os.makedirs(pdir)
        for i in range(300):
            day = "2026-11-06" if i == 150 else "2026-10-20"
            with open(os.path.join(pdir, "%06d.csv" % i), "w") as fh:
                fh.write("date,close\n%s,1.0\n" % day)
        samp23, _ = panel_tail_csv(pdir)
        full23, fin23 = panel_tail_csv_full(pdir)
        assert samp23 == _as_date("2026-10-20"), samp23   # the sample never opens 150
        assert full23 == _as_date("2026-11-06"), full23    # the full read does
        assert fin23["n_laggards"] == 299, fin23
        assert fin23["files"] == 300 and fin23["per_file"] == 300, fin23
        spec23 = [{"lane": "cert_lane", "panel_csv": {"dir": "per",
                                                      "pattern": "*.csv"}}]
        rows23, verdict23 = certify_rows(spec23, root=td)
        assert verdict23 == "sample_understated", (verdict23, rows23)
        assert rows23[0]["agree"] is False, rows23
        assert rows23[0]["full_tail"] == "2026-11-06", rows23
        assert rows23[0]["sample_tail"] == "2026-10-20", rows23
        assert rows23[0]["direction"] == "sample_understated", rows23
        # one of 300 symbols holds the newest bar -> the number travels alone
        assert rows23[0]["tail_holders"] == 1 and rows23[0]["thin_tail"] is True, rows23
        # every symbol carries the newest bar -> certified, and nothing is named
        for i in range(300):
            with open(os.path.join(pdir, "%06d.csv" % i), "w") as fh:
                fh.write("date,close\n2026-11-06,1.0\n")
        rows24, verdict24 = certify_rows(spec23, root=td)
        assert verdict24 == "certified", (verdict24, rows24)
        assert rows24[0]["n_laggards"] == 0 and rows24[0]["laggards"] == [], rows24
        assert rows24[0]["thin_tail"] is False, rows24
        assert rows24[0]["tail_holder_share"] == 1.0, rows24
        # three symbols stopped a day early: certified tail, but named laggards
        for i in (7, 88, 299):
            with open(os.path.join(pdir, "%06d.csv" % i), "w") as fh:
                fh.write("date,close\n2026-11-05,1.0\n")
        rows25, verdict25 = certify_rows(spec23, root=td)
        assert verdict25 == "certified", verdict25      # the tail is still 11-06
        assert rows25[0]["n_laggards"] == 3, rows25
        assert rows25[0]["laggards"] == ["000007.csv", "000088.csv", "000299.csv"], rows25
        # 297 of 300 hold the tail -> a laggard list, not a thin tail
        assert rows25[0]["thin_tail"] is False, rows25
    print("[PASS] L23 a panel tail read by sample is certified against a full "
          "scan, and the symbols sitting behind the newest bar are named", flush=True)

    # L24 the human row has to carry the holder count, or the board keeps
    # quoting "the panel's tail" for a bar two symbols hold. Three branches:
    # a matching certification is quoted; a missing one is printed as unknown
    # (never as "all symbols"); an older certification is refused against a
    # newer board tail instead of lending it numbers it never measured.
    rep24 = {"as_of": "2026-11-07T14:00:00", "verdict": "host_down",
             "counts": {"in_sync": 0}, "n_lanes": 1, "n_auditable": 0,
             "worst": None,
             "lanes": [{"lane": "per_lane", "lane_host": "bm-b",
                        "tail": "2026-10-19", "panel_tail": "2026-10-19",
                        "panel_read": {"files": 5222, "per_file": 40,
                                       "sampled": True},
                        "verdict": "unverifiable", "authority": None}],
             "expected_last_official_day": "2026-11-06",
             "calendar_days": 100, "close_accept_time": "15:30"}
    md24 = render_md(rep24, cert={
        "as_of": "2026-11-07T13:47:58", "machine": "bm-b",
        "rows": {"per_lane": {"lane": "per_lane", "full_tail": "2026-10-19",
                              "tail_holders": 2, "tail_holder_share": 0.0004,
                              "files": 5222, "thin_tail": True}}})
    sect24 = md24.split("Tails read from a sample")[1]
    assert "2 of 5,222 symbols (0.04%)" in sect24, sect24
    assert "thin tail" in sect24, sect24
    md24b = render_md(rep24, cert=None)
    assert "holder share unknown" in md24b, md24b
    md24c = render_md(rep24, cert={
        "as_of": "2026-11-06T10:00:00", "machine": "bm-b",
        "rows": {"per_lane": {"lane": "per_lane", "full_tail": "2026-10-13",
                              "tail_holders": 1, "tail_holder_share": 0.0002,
                              "files": 5222, "thin_tail": True}}})
    sect24c = md24c.split("Tails read from a sample")[1].split(
        "Full-scan certification")[0]
    assert "certification read 2026-10-13, this row reads 2026-10-19" in sect24c, sect24c
    assert "thin tail" not in sect24c, sect24c
    print("[PASS] L24 the human row quotes the full scan's holder count, says "
          "unknown when it was never certified, and refuses a stale "
          "certification", flush=True)

    # L25 (r1265) a lane whose clock is the statute must be judged on that clock
    # -- the whole board above cannot see it, which is how the 2026Q3 deadline
    # passed unnoticed (r1263 had to run the collector by hand to find it).
    _prow = audit_period_lanes(dt.datetime(2026, 11, 7, 12, 0))[0]
    assert _prow["lane"] == "fund_statements", _prow
    assert _prow["expected_latest"] == "20260930", _prow
    assert _prow["expected_deadline"] == "2026-10-31", _prow
    assert _prow["verdict"] in ("period_missing", "in_sync"), _prow["verdict"]
    # the verdict has to follow the missing list, in both directions
    assert (_prow["verdict"] == "period_missing") == bool(
        _prow.get("missing_periods")), _prow
    # and this round's fix is visible to the same reader the board uses
    assert _prow["takeover_capable"] is True, _prow
    # r1320: every statutory row must name the disk its facts came off, or a row
    # written where the period exists cannot be told from one written here
    assert _prow.get("machine") == _machine_id(), _prow.get("machine")
    _pmd = render_period_md([_prow])
    assert "fund_statements" in _pmd and "takeover path" in _pmd, _pmd
    assert "disk" in _pmd.splitlines()[2] or "disk" in _pmd, _pmd[:400]
    # a lane with a missing period whose host is silent AND whose writer cannot
    # declare a stand-in is a decision, not a wait (r1258 split, new clock)
    _froz = dict(_prow, takeover_capable=False, host_alive=False)
    assert _froz.get("takeover_capable") is False
    print("[PASS] L25 a statutory-clock lane is judged on the statute, and its "
          "takeover path is read off the writer", flush=True)

    # L26 a lane whose row did not name its collector reads as "nothing to
    # reassign" -- a sentence that tells the reader to give up on a lane two
    # machines could already move. Live 2026-11-07: `marks` had `writer: None`
    # while update_intraday_marks had shipped the takeover rule at r1101, so the
    # board printed that give-up sentence about the only intraday evidence face.
    # The fixture asserts both halves: an undeclared collector reads frozen with
    # the give-up wording, and declaring it flips the reading and the sentence.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        os.makedirs(os.path.join(td, "scripts"))
        json.dump({"clock_read": "2026-10-29T04:18:13+08:00"},
                  open(os.path.join(td, "m", "bm-b.json"), "w"))
        with open(os.path.join(td, "scripts", "w_coll.py"), "w") as fh:
            fh.write(f"print('{TAKEOVER_MARKER} bm-b marks lane')\n")
        json.dump({"last_captured": "2026-10-20"},
                  open(os.path.join(td, "cov.json"), "w"))
        undeclared = [{"lane": "marksx", "kind": "external", "path": "cov.json",
                       "tail_key": "last_captured", "owner": "bm-b",
                       "writer": None}]
        rep26a = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=undeclared)
        assert rep26a["frozen_without_takeover"] == ["marksx"], rep26a
        md26a = render_md(rep26a)
        _s26a = md26a.split("Lanes nobody can pick up")[1].split("\n## ")[0]
        assert "nothing to reassign" in _s26a, _s26a
        declared = [dict(undeclared[0], writer="w_coll")]
        rep26b = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=declared)
        assert rep26b["lanes"][0]["takeover_capable"] is True, rep26b["lanes"][0]
        assert rep26b["frozen_without_takeover"] == [], rep26b
        _md26b = render_md(rep26b)
        assert "Lanes nobody can pick up" not in _md26b, _md26b
        # declaring a writer whose collector has no path still names the reason
        with open(os.path.join(td, "scripts", "w_dumb.py"), "w") as fh:
            fh.write("print('no-op')\n")
        rep26c = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=[dict(undeclared[0], writer="w_dumb")])
        _s26c = (render_md(rep26c).split("Lanes nobody can pick up")[1]
                 .split("\n## ")[0])
        assert "`w_dumb` has no" in _s26c and "nothing to reassign" not in _s26c, _s26c
    print("[PASS] L26 an undeclared collector is not the same as a collector "
          "with no takeover path -- and only the second is a decision", flush=True)

    # L27 a hole count hides who could have acted. The auditing face already
    # classifies every past hole by cause; the board has to carry that split to
    # the human page, or "6 days missing" keeps reading as "6 days a stand-in
    # will soon fill". Both halves are asserted: the split is printed, and the
    # sentence says a takeover starts today rather than backfilling.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"machine": "bm-b", "last_captured": "2026-10-20",
                   "holes_by_cause": {"host_down": 2, "takeover_possible": 2,
                                      "host_offhours": 1}},
                  open(os.path.join(td, "cov.json"), "w"))
        spec27 = [{"lane": "hole_lane", "kind": "external", "path": "cov.json",
                   "tail_key": "last_captured", "owner": "bm-b", "writer": None}]
        rep27 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                      lanes=spec27)
        _r27 = rep27["lanes"][0]
        assert _r27["holes_by_cause"]["takeover_possible"] == 2, _r27
        md27 = render_md(rep27)
        assert "Who was awake on the days that are missing" in md27, md27
        _s27 = md27.split("Who was awake on the days that are missing")[1]
        assert "takeover_possible 2" in _s27, _s27
        assert f"{_r27['n_missing']} missing day(s)" in _s27, _s27
        assert "starts capturing today" in _s27, _s27
        # the collector's ledger covers the lane's whole history while this row
        # counts only days after the last capture: the two numbers must both be
        # named, or the line reads as a count that contradicts its own breakdown
        assert "out of 5 hole(s) recorded since the lane started" in _s27, _s27
        # when the two agree, the extra clause is not printed
        json.dump({"last_captured": "2026-10-20",
                   "holes_by_cause": {"host_down": _r27["n_missing"]}},
                  open(os.path.join(td, "same.json"), "w"))
        rep27c = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=[dict(spec27[0], path="same.json")])
        _s27c = (render_md(rep27c)
                 .split("Who was awake on the days that are missing")[1])
        assert "out of" not in _s27c, _s27c
        # a lane whose auditing face keeps no cause table does not get a section
        json.dump({"machine": "bm-b", "last_captured": "2026-10-20"},
                  open(os.path.join(td, "nocause.json"), "w"))
        rep27b = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=[dict(spec27[0], path="nocause.json")])
        assert "Who was awake" not in render_md(rep27b), rep27b
    print("[PASS] L27 a missing day is printed with who could have captured it, "
          "and a takeover is not sold as backfill", flush=True)

    # L28 (D-20261108-14) the coverage contract is the MAP, not the hand list.
    # Measured 2026-11-08: nine lanes were declared in config/lane_hosts.json
    # under a machine silent for 194h and none of them had a row here, so "the
    # lane produces nothing" and "nobody is looking" printed as the same blank.
    # Both halves are asserted: a mapped writer this file can read becomes a
    # row with its own tail, and a mapped writer it cannot read becomes an
    # `unmeasured` row -- never a silent omission and never `absent`.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "config"))
        os.makedirs(os.path.join(td, "results"))
        os.makedirs(os.path.join(td, "m"))
        json.dump({"lane_hosts": {"update_sina_mf": "bm-c",
                                  "update_heat": "bm-c",
                                  "some_unmapped_puller": "bm-b"}},
                  open(os.path.join(td, "config", "lane_hosts.json"), "w"))
        json.dump({"machine": "bm-c", "panel": {"cutoff": "2026-10-20"}},
                  open(os.path.join(td, "results",
                                    "sina_mf_update_status.json"), "w"))
        _b28 = {s["lane"]: s for s in board_lanes(td)}
        assert _b28["some_unmapped_puller"]["kind"] == "undeclared", _b28.keys()
        assert _b28["sina_mf"]["kind"] == "status", _b28["sina_mf"]
        # update_heat already has a registry row: the union must not duplicate it
        assert [s["lane"] for s in board_lanes(td)].count("heat") == 1, _b28
        _union = [s for s in board_lanes(td)
                  if s.get("origin") == "lane_hosts_union"]
        assert {s["lane"] for s in _union} == {"sina_mf",
                                               "some_unmapped_puller"}, _union
        rep28 = audit(days, now, root=td,
                      machines_dir=os.path.join(td, "m"), lanes=_union)
        _o28 = {r["lane"]: r for r in rep28["lanes"]}
        assert _o28["sina_mf"]["verdict"] == "in_sync", _o28["sina_mf"]
        assert _o28["sina_mf"]["days_behind"] == 7, _o28["sina_mf"]
        assert _o28["some_unmapped_puller"]["verdict"] == "unmeasured", _o28
        assert rep28["unmeasured_lanes"] == ["some_unmapped_puller"], rep28
        assert rep28["counts"].get("absent", 0) == 0, rep28["counts"]
        assert rep28["coverage"]["lane_hosts_union_lanes"] == 2, rep28["coverage"]
        assert "Lanes the coverage rule caught" in render_md(rep28)
    print("[PASS] L28 a lane the map declares but this file cannot read is "
          "`unmeasured`, and a readable one joins the board instead of hiding",
          flush=True)

    # L29 a rolling-window lane is late only past its own window. Judging it by
    # "every official day since the tail" would print a permanent false alarm on
    # a lane whose contract is a 20-trading-day window -- and a false alarm is
    # how an alert becomes noise (r1201 class).
    with tempfile.TemporaryDirectory() as td:
        json.dump({"machine": "bm-c", "panel": {"cutoff": "2026-10-20"}},
                  open(os.path.join(td, "p.json"), "w"))
        _base = {"kind": "status", "path": "p.json", "key": "panel.cutoff",
                 "writer": "update_sina_mf", "owner": "bm-c"}
        spec29 = [dict(_base, lane="w_window", window_trading_days=20),
                  dict(_base, lane="w_plain")]
        rep29 = audit(days, now, root=td, lanes=spec29)
        _o29 = {r["lane"]: r for r in rep29["lanes"]}
        assert _o29["w_window"]["verdict"] == "in_sync", _o29["w_window"]
        assert _o29["w_window"]["days_behind"] == 7, _o29["w_window"]
        assert _o29["w_window"]["n_missing"] == 7, _o29["w_window"]
        assert _o29["w_plain"]["verdict"] == "stalled", _o29["w_plain"]
        # the window lane carries nine calendar days of gap and still may not be
        # published as the worst lane: it is inside its own contract
        assert rep29["worst"] == "w_plain", rep29["worst"]
    print("[PASS] L29 a rolling-window lane is judged by its window and never "
          "quoted as the worst lane", flush=True)

    # L29b (r1517) the window that produced the green verdict has to reach the
    # reader. A bare "11 missing / in_sync" is a contradiction, not a reading:
    # the cell now names the window it sits in, and the section says how many
    # sessions are left before the collector must fire. The negative half is as
    # important -- a lane with no window, or one past its window, must not be
    # dressed up in window language.
    with tempfile.TemporaryDirectory() as td:
        json.dump({"machine": "bm-c", "panel": {"cutoff": "2026-10-20"}},
                  open(os.path.join(td, "p.json"), "w"))
        json.dump({"machine": "bm-c", "panel": {"cutoff": "2026-09-30"}},
                  open(os.path.join(td, "q.json"), "w"))
        _b29 = {"kind": "status", "key": "panel.cutoff",
                "writer": "update_sina_mf", "owner": "bm-c",
                "window_trading_days": 20,
                "window_basis": "the collector's own no-op rule"}
        spec29b = [dict(_b29, lane="w_in", path="p.json"),
                   # same 8-day gap, a window it has already blown through
                   dict(_b29, lane="w_out", path="q.json",
                        window_trading_days=3),
                   dict(_b29, lane="w_none", path="p.json",
                        window_trading_days=None)]
        rep29b = audit(days, now, root=td, lanes=spec29b)
        _o29b = {r["lane"]: r for r in rep29b["lanes"]}
        md = render_md(rep29b)
        assert _o29b["w_in"]["within_window"] is True, _o29b["w_in"]
        assert _o29b["w_out"].get("within_window") is None, _o29b["w_out"]
        assert _o29b["w_out"]["verdict"] == "stalled", _o29b["w_out"]
        # the cell carries the window it sits in, and only for the inside lane
        assert "| in_sync (own window 7/20) |" in md, md[:2000]
        assert "w_none" in md
        # the section names the days left, derived from the row (not typed)
        behind = _o29b["w_in"]["days_behind"]
        assert f"还可再走 **{20 - behind + 1}** 个交易日" in md, md
        assert "Lanes judged against their own window" in md
        # a lane that is inside no window must not appear in that section
        sect = md.split("Lanes judged against their own window")[1]
        assert "`w_in`" in sect and "`w_none`" not in sect, sect[:800]
        # and with no windowed lane at all the section disappears entirely
        rep29c = audit(days, now, root=td, lanes=[spec29b[1]])
        assert "Lanes judged against their own window" not in render_md(rep29c)
    print("[PASS] L29b a window-judged lane prints the window and the sessions "
          "left, and a lane outside any window is never dressed in window "
          "language", flush=True)

    # L29c (r1566) the window has to live on the REGISTRY row, not only in a fixture.
    # Measured 2026-11-12: moneyflow printed `behind_1d` every day for a panel whose own
    # gate calls it fresh until 20 trading days behind -- a permanent flag beside real
    # ones, which is how a board stops being read. Asserting it here means a later edit
    # that drops the declaration fails a leg instead of quietly re-arming the alarm.
    _reg29c = {s["lane"]: s for s in LANES}
    assert _reg29c["moneyflow"].get("window_trading_days") == 20, _reg29c["moneyflow"]
    assert _reg29c["moneyflow"].get("window_basis"), _reg29c["moneyflow"]
    _win29c = {s["lane"]: s for s in WRITER_FACES}
    assert _win29c["sina_mf"].get("window_trading_days") == 20, _win29c["sina_mf"]
    print("[PASS] L29c the rolling-window collectors carry their own window on the "
          "registry row", flush=True)

    # L30 (D-20261108-14) "the lane stopped" and "the owner stopped reporting"
    # are two alarms. A lane whose file was written before the host went quiet
    # can still cover the window -- the number is in_sync and the machine is
    # gone, and nothing would notice the day the file stops being written.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"machine": "bm-b", "cutoff": "2026-10-29"},
                  open(os.path.join(td, "f.json"), "w"))
        spec30 = [{"lane": "fresh_lane", "kind": "status", "path": "f.json",
                   "key": "cutoff", "owner": "bm-b", "writer": None}]
        json.dump({"clock_read": "2026-10-28T10:00:00+08:00"},
                  open(os.path.join(td, "m", "bm-b.json"), "w"))
        rep30 = audit(days, now, root=td,
                      machines_dir=os.path.join(td, "m"), lanes=spec30)
        assert rep30["lanes"][0]["verdict"] == "in_sync", rep30["lanes"][0]
        assert rep30["verdict"] == "all_fresh", rep30["verdict"]
        assert rep30["hosts_silent"] == ["bm-b"], rep30["hosts_silent"]
        assert rep30["silence_verdict"] == "hosts_silent", rep30
        assert rep30["hosts"]["bm-b"]["silent_lanes"] == ["fresh_lane"], rep30
        _md30 = render_md(rep30)
        assert "Owners that stopped reporting" in _md30, _md30
        assert "`bm-b`" in _md30.split("Owners that stopped reporting")[1], _md30
        # a host inside the 24h window is not silent, and the section disappears
        json.dump({"clock_read": "2026-10-29T17:00:00+08:00"},
                  open(os.path.join(td, "m", "bm-b.json"), "w"))
        rep30b = audit(days, now, root=td,
                       machines_dir=os.path.join(td, "m"), lanes=spec30)
        assert rep30b["hosts_silent"] == [], rep30b["hosts_silent"]
        assert rep30b["silence_verdict"] == "none", rep30b
        assert "Owners that stopped reporting" not in render_md(rep30b), rep30b
    print("[PASS] L30 a silent owner is its own alarm -- a fresh-looking lane "
          "does not clear it, and 3h of silence does not raise it", flush=True)

    # L31 (D-20261108-14 follow-up) a silent owner is a fact; "who is covering
    # its lanes" is the actionable half. Measured 2026-11-08: astock_daily
    # published authority.took_over_by=bm-c every run, yet the board said
    # "bm-b silent 222h owns astock_daily" -- telling a reader to wait for a
    # machine nobody needs. Silence stays printed; the two situations separate.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"machine": "bm-c", "cutoff": "2026-11-06",
                   "authority": {"lane_owner": "bm-b", "writer_machine": "bm-c",
                                 "data_face_machine": "bm-c",
                                 "declared_takeover": True,
                                 "took_over_by": "bm-c"}},
                  open(os.path.join(td, "covered.json"), "w"))
        json.dump({"machine": "bm-b", "cutoff": "2026-11-06"},
                  open(os.path.join(td, "orphan.json"), "w"))
        spec31 = [{"lane": "covered_lane", "kind": "status",
                   "path": "covered.json", "key": "cutoff",
                   "owner": "bm-b", "writer": None},
                  {"lane": "orphan_lane", "kind": "status",
                   "path": "orphan.json", "key": "cutoff",
                   "owner": "bm-b", "writer": None}]
        json.dump({"clock_read": "2026-10-28T10:00:00+08:00"},
                  open(os.path.join(td, "m", "bm-b.json"), "w"))
        rep31 = audit(days, now, root=td,
                      machines_dir=os.path.join(td, "m"), lanes=spec31)
        hb = rep31["hosts"]["bm-b"]
        assert hb["silent_lanes"] == ["covered_lane", "orphan_lane"], hb
        assert hb["silent_taken_over"] == {"covered_lane": "bm-c"}, hb
        assert hb["silent_waiting"] == ["orphan_lane"], hb
        sec31 = render_md(rep31).split("Owners that stopped reporting")[1]
        assert "covered_lane <- bm-c" in sec31, sec31
        assert "nobody is covering these: orphan_lane" in sec31, sec31
    print("[PASS] L31 a lane a stand-in already runs is not printed as waiting "
          "for its silent owner", flush=True)

    # L32 (r1273) `in_sync` is a statement about the company's data, not about
    # the bytes in this checkout. A lane certified at 2026-11-06 whose copy here
    # ends 2026-10-13 must be NAMED, with the gap, or a research run started on
    # this machine reads an eighteen-day-old panel under a green board.
    _lag = [{"lane": "moneyflow", "verdict": "in_sync",
             "authority": "host_envelope", "data_face_machine": "bm-c",
             "panel_read": {"files": 5222, "per_file": 40, "sampled": True},
             "panel_tail": "2026-10-13",
             "panel_behind_envelope": "2026-11-06", "panel_behind_days": 18}]
    _ok = [{"lane": "repo", "verdict": "in_sync", "authority": "host_envelope",
            "panel_read": {"files": 11, "per_file": 11, "sampled": False},
            "panel_tail": "2026-11-06",
            "panel_behind_envelope": None, "panel_behind_days": None}]
    _rep = replica_face(_lag + _ok)
    assert _rep["n_lagging"] == 1 and _rep["n_readable"] == 2, _rep
    _row = _rep["lanes"][0]
    assert _row["lane"] == "moneyflow" and _row["behind_days"] == 18, _row
    assert _row["host"] == "bm-c", _row
    assert "moneyflow" in _rep["sentence"] and "18" in _rep["sentence"], _rep
    assert "repo" not in _rep["sentence"], _rep["sentence"]
    # a lane with no readable panel is not "in step" -- it is unmeasured, and
    # the denominator must not swallow it (r1261: an empty measurement is not a
    # good reading)
    _none = replica_face([{"lane": "options", "verdict": "retired"}])
    assert _none["n_lagging"] == 0 and _none["n_readable"] == 0, _none
    assert "谈不上落后" in _none["sentence"], _none
    # r1273: the summary has to reach the page that people actually open. A
    # sentence nobody prints is the r1290 defect (a measured red with no reader),
    # so the leg renders the md and demands the exact string inside it.
    _md = render_md({"as_of": "2026-11-09T10:00:00",
                     "close_accept_time": "15:30",
                     "expected_last_official_day": "2026-11-06",
                     "calendar_days": 3, "verdict": "attention",
                     "counts": {"in_sync": 1}, "n_lanes": 2, "n_auditable": 2,
                     "worst": None, "lanes": _lag + _ok,
                     "local_replicas": _rep})
    assert _rep["sentence"] in _md, _md[:400]
    print("[PASS] L32 a copy that lags the tail its own lane certifies is named "
          "with the gap, instead of hiding under in_sync", flush=True)

    # L33 (r1494) the certification now has a producer, so it is run every round;
    # that is only affordable if an unchanged panel is not re-read. A carried row
    # must keep its own scan time (as_of keeps meaning "when files were read"),
    # and a panel that gained a bar must be re-read, not carried.
    with tempfile.TemporaryDirectory() as td:
        pdir = os.path.join(td, "per")
        os.makedirs(pdir)
        for i in range(60):
            with open(os.path.join(pdir, "%06d.csv" % i), "w") as fh:
                fh.write("date,close\n2026-11-06,1.0\n")
        spec33 = [{"lane": "cert_lane", "panel_csv": {"dir": "per",
                                                      "pattern": "*.csv"}}]
        r33, _v33 = certify_rows(spec33, root=td)
        assert r33[0]["reused"] is False and r33[0]["panel_fingerprint"], r33
        fp33 = r33[0]["panel_fingerprint"]
        prev33 = {"cert_lane": r33[0]}
        r33b, _v = certify_rows(spec33, root=td, reuse=prev33)
        assert r33b[0]["reused"] is True, r33b
        assert r33b[0]["scanned_at"] == r33[0]["scanned_at"], r33b
        assert r33b[0]["full_tail"] == "2026-11-06", r33b
        # a bar lands on one symbol -> the fingerprint moves and the row is re-read
        with open(os.path.join(pdir, "000007.csv"), "w") as fh:
            fh.write("date,close\n2026-11-06,1.0\n2026-11-09,1.0\n")
        prev33 = {"cert_lane": r33b[0]}
        r33c, _v = certify_rows(spec33, root=td, reuse=prev33)
        assert r33c[0]["reused"] is False, r33c
        assert r33c[0]["full_tail"] == "2026-11-09", r33c
        assert panel_fingerprint(pdir) != fp33
    print("[PASS] L33 an unchanged panel is carried forward with its own scan "
          "time, and a panel that gained a bar is re-read", flush=True)

    # L34 (r1494) one predicate answers "is this certification usable for this
    # row" for both the page and the gates. The two used to disagree: the page
    # disclosed a stale certification while the smoke leg demanded equality and
    # stayed red forever -- and a permanently red gate gets loosened (r1135).
    _cur = cert_row_state({"full_tail": "2026-11-09"}, {"panel_tail": "2026-11-09"},
                          cert_machine="bm-x", here="bm-x")
    _old = cert_row_state({"full_tail": "2026-11-06"}, {"panel_tail": "2026-11-09"},
                          cert_machine="bm-x", here="bm-x")
    _none = cert_row_state(None, {"panel_tail": "2026-11-09"})
    assert _cur[0] == "current", _cur
    assert _old[0] == "stale", _old
    assert _none[0] == "missing", _none
    assert _holder_sentence({"panel_tail": "2026-11-09"},
                            {"full_tail": "2026-11-09", "tail_holders": 3,
                             "files": 10, "tail_holder_share": 0.3,
                             "thin_tail": False}, None,
                            cert_machine="bm-x", here="bm-x").startswith(
        "; the full scan holds it in 3 of 10"), "_holder_sentence"
    print("[PASS] L34 the page and the gates share one certification predicate "
          "(current / stale / missing)", flush=True)

    # L38 (r1578) the row publishes its own certification, and a stale scan
    # never lends its counts to a tail it did not read. Before this leg the
    # state existed only as a sentence in the markdown, so every JSON reader
    # (dashboard, gates) saw a sampled tail that looked certified.
    _days36 = ["2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10",
               "2026-11-11", "2026-11-12"]
    _rep36 = {"lanes": [
        {"lane": "cur_lane", "panel_tail": "2026-11-11",
         "panel_read": {"files": 10, "per_file": 4, "sampled": True}},
        {"lane": "old_lane", "panel_tail": "2026-11-12",
         "panel_read": {"files": 10, "per_file": 4, "sampled": True}},
        {"lane": "noread_lane", "tail": "2026-11-12"}]}
    _cert36 = {"as_of": "2026-11-12T10:00:00", "machine": "bm-fix",
               "rows": {
        "cur_lane": {"full_tail": "2026-11-11", "tail_holders": 7, "files": 10,
                     "tail_holder_share": 0.7, "thin_tail": False},
        "old_lane": {"full_tail": "2026-11-06", "tail_holders": 9, "files": 10,
                     "tail_holder_share": 0.9, "thin_tail": False}}}
    _n36 = attach_cert(_rep36, _days36, _cert36, here="bm-fix")
    _cur36 = _rep36["lanes"][0]["cert"]
    _old36 = _rep36["lanes"][1]["cert"]
    assert _n36 == 2, _n36                              # the unread row gets none
    assert "cert" not in _rep36["lanes"][2], _rep36
    assert _cur36["state"] == "current" and _cur36["holders"] == 7, _cur36
    assert _cur36["lag_sessions"] == 0, _cur36
    assert _cur36["direction"] == "same", _cur36
    assert _cur36["machine"] == "bm-fix", _cur36
    assert _old36["state"] == "stale", _old36
    assert "holders" not in _old36 and "files" not in _old36, _old36
    assert (_old36["full_tail"], _old36["board_tail"]) == ("2026-11-06",
                                                           "2026-11-12"), _old36
    assert _old36["lag_sessions"] == 4, _old36          # 11-06 -> 11-12
    assert _old36["direction"] == "board_ahead", _old36
    assert _old36["max_stale_sessions"] == CERT_MAX_STALE_SESSIONS, _old36
    assert _cur36.get("certified_as_of") == "2026-11-12T10:00:00", _cur36
    assert cert_lag_sessions("2026-11-06", "2026-99-99", _days36) is None
    assert cert_lag_sessions(None, "2026-11-12", _days36) is None
    print("[PASS] L38 a row publishes the scan that backs its tail, and a stale "
          "scan names both tails instead of quoting its counts", flush=True)

    # L39 (r1290) the certification is a shared file but a single-machine scan.
    # On 2026-11-12 this machine's ah_panel held 186 files whose newest bar was
    # 2026-10-16, while the committed certification (read on a host whose copy
    # reached 2026-11-12) said "187 of 187 symbols hold the newest bar". The
    # state printed `current`, 100% coverage, over a copy 19 sessions behind --
    # because the tail test only caught a scan OLDER than the row. Three things
    # are pinned here: the symmetric tail test, the machine test, and the
    # refusal to quote a foreign scan's counts.
    _days39 = _days36
    _rep39 = {"lanes": [
        {"lane": "behind_lane", "panel_tail": "2026-10-16",
         "panel_read": {"files": 186, "per_file": 40, "sampled": True}},
        {"lane": "ahead_lane", "panel_tail": "2026-11-12",
         "panel_read": {"files": 10, "per_file": 40, "sampled": True}}]}
    _cert39 = {"as_of": "2026-11-12T19:06:05", "machine": "bm-other", "rows": {
        "behind_lane": {"full_tail": "2026-11-12", "tail_holders": 187,
                        "files": 187, "tail_holder_share": 1.0,
                        "thin_tail": False},
        "ahead_lane": {"full_tail": "2026-11-06", "tail_holders": 9,
                       "files": 10, "tail_holder_share": 0.9,
                       "thin_tail": False}}}
    attach_cert(_rep39, _days39, _cert39, here="bm-here")
    for _r in _rep39["lanes"]:
        _c = _r["cert"]
        assert _c["state"] == "foreign", _c
        assert _c["machine"] == "bm-other", _c
        assert "holders" not in _c and "tail_holder_share" not in _c, _c
        assert "bm-other" in _holder_sentence(
            _r, _cert39["rows"][_r["lane"]], _cert39["as_of"], "bm-other",
            "bm-here"), _r["lane"]
    # the symmetric tail test: same machine, scan NEWER than the row -> stale
    _same39 = {"as_of": "2026-11-12T19:06:05", "machine": "bm-here", "rows": {
        "behind_lane": {"full_tail": "2026-11-12", "tail_holders": 187,
                        "files": 187, "tail_holder_share": 1.0,
                        "thin_tail": False}}}
    attach_cert(_rep39, _days39, _same39, here="bm-here")
    _b39 = _rep39["lanes"][0]["cert"]
    assert _b39["state"] == "stale", _b39
    assert "holders" not in _b39, _b39
    assert (_b39["board_tail"], _b39["direction"]) == ("2026-10-16",
                                                       "board_behind"), _b39
    # a tail outside the calendar this run was handed is honestly "not counted"
    assert _b39["lag_sessions"] is None, _b39
    _rep39b = {"lanes": [{"lane": "near_lane", "panel_tail": "2026-11-06",
                          "panel_read": {"files": 10, "per_file": 40,
                                         "sampled": True}}]}
    attach_cert(_rep39b, _days39, {"as_of": "2026-11-12T19:06:05",
                                   "machine": "bm-here",
                                   "rows": {"near_lane": {"full_tail": "2026-11-12",
                                                          "tail_holders": 10,
                                                          "files": 10,
                                                          "tail_holder_share": 1.0,
                                                          "thin_tail": False}}},
                here="bm-here")
    _n39 = _rep39b["lanes"][0]["cert"]
    assert (_n39["state"], _n39["lag_sessions"], _n39["direction"]) == (
        "stale", 4, "board_behind"), _n39
    # no machine named -> nobody can say whose disk it read; still no counts
    _anon39 = {"as_of": "2026-11-12T19:06:05", "rows": dict(_same39["rows"])}
    attach_cert(_rep39, _days39, _anon39, here="bm-here")
    _a39 = _rep39["lanes"][0]["cert"]
    assert _a39["state"] == "unattributed", _a39
    assert "holders" not in _a39, _a39
    print("[PASS] L39 a shared certification names its machine and a newer scan "
          "no longer stamps a stale local copy as current", flush=True)

    # L40 (r1290) the certification PAGE carries the machine too -- the JSON is
    # not the only face a reader opens, and a page that says "read on an unnamed
    # machine" is how a shared file turns into a claim about every disk.
    _md40 = render_cert_md({"as_of": "2026-11-12T21:17:13", "machine": "bm-x",
                            "verdict": "certified",
                            "counts": {"lanes": 0, "files_scanned": 0},
                            "lanes": []})
    assert "Read on **bm-x**" in _md40, _md40
    _md40b = render_cert_md({"as_of": "2026-11-12T21:17:13",
                             "verdict": "certified",
                             "counts": {"lanes": 0, "files_scanned": 0},
                             "lanes": []})
    assert "an unnamed machine" in _md40b, _md40b
    print("[PASS] L40 the certification page says which machine's disk it read",
          flush=True)

    # L35 (r1519) the window contract travels as DATA now (CEO report / dashboard
    # read it), so the row and the board's markdown must come from one
    # derivation: the sentence rendered in the page has to be window_sentence()
    # of the row the ledger publishes, and "sessions left" is derived, not typed.
    _w_in = {"lane": "lane_in", "lane_host": "bm-c", "tail": "2026-10-26",
             "verdict": "in_sync", "within_window": True,
             "window_trading_days": 20, "days_behind": 7,
             "window_basis": "collector no-op rule"}
    _w_broken = {"lane": "lane_broken", "lane_host": "bm-c", "tail": "2026-09-01",
                 "verdict": "stalled", "within_window": False,
                 "window_trading_days": 20, "days_behind": 40}
    _w_none = {"lane": "lane_none", "lane_host": "bm-c", "tail": "2026-11-09",
               "verdict": "in_sync"}
    _rep35 = {"as_of": "2026-11-10T00:00:00", "close_accept_time": "15:30",
              "expected_last_official_day": "2026-11-10", "calendar_days": 1,
              "verdict": "attention", "n_lanes": 3, "n_auditable": 3,
              "worst": "lane_broken", "counts": {"in_sync": 2, "stalled": 1},
              "lanes": [_w_in, _w_broken, _w_none], "cert": None}
    _rows35 = window_rows(_rep35)
    assert [r["lane"] for r in _rows35] == ["lane_in"], _rows35
    assert _rows35[0]["sessions_left"] == 20 - 7 + 1, _rows35
    _sent35 = window_sentence(_rows35[0])
    assert "**14** 个交易日" in _sent35 and "**7** 个交易日" in _sent35, \
        _sent35
    _md35 = render_md(_rep35, cert=False)
    assert _sent35 in _md35, "the board's markdown does not print the producer's row"
    for _gone in ("lane_broken", "lane_none"):
        assert _gone not in "".join(
            window_sentence(r) for r in window_rows(_rep35)), _gone
    print("[PASS] L35 the window contract is one row (sessions left derived) and "
          "the page prints it verbatim; lanes outside a window never enter it",
          flush=True)
    # L35b (r1639) the same rule governs several lanes, and printing its basis under
    # every one put a single sentence on the CEO page twice -- two copies read as
    # two independent pieces of evidence (the r1638 class; page_repeat_guard now
    # catches it). The rule is stated once, later rows point back, and every lane
    # keeps its own numbers. Two lanes with a DIFFERENT window must each state
    # theirs: (basis, window) is the key, not basis alone.
    _w_dup_a = {"lane": "lane_dup_a", "lane_host": "bm-c", "tail": "2026-10-26",
                "verdict": "in_sync", "within_window": True,
                "window_trading_days": 20, "days_behind": 3,
                "window_basis": "collector no-op rule"}
    _w_dup_b = dict(_w_dup_a, lane="lane_dup_b", days_behind=5)
    _w_win40 = dict(_w_dup_a, lane="lane_win40", window_trading_days=40)
    _dup_rows = window_rows(
        {"lanes": [_w_dup_a, _w_dup_b, _w_win40]})
    _dup_sents = [window_sentence(r) for r in _dup_rows]
    assert len(_dup_sents) == 3, _dup_sents
    assert _dup_sents[1].count("依据同上") == 1, _dup_sents[1]
    assert "collector no-op rule" not in _dup_sents[1], \
        "the second row must point back, not restate the same rule: %r" % _dup_sents[1]
    assert "collector no-op rule" in _dup_sents[2], \
        "a DIFFERENT window is a different promise and must state its own rule " \
        "-- (basis, window), not basis alone: %r" % _dup_sents[2]
    assert all("尾部" in s for s in _dup_sents), \
        "pointing back must not eat the lane's own row: %r" % (_dup_sents,)
    print("[PASS] L35b one collector rule is said once across lanes that share it, "
          "a different window still states its own, and every lane keeps its numbers",
          flush=True)

    # L36 (r1537) two faces' off-host counts answer a gate only when they
    # describe the same moment. The fixture is the live case: a report written
    # at 21:27 said one, the board at 05:53 said two, both true about their own
    # minute. Same moment + different count must still be red (a real
    # disagreement has to stay visible); no as_of must be a finding, not a pass.
    _rb36 = {"observer": "bm-c", "n_offhost": 1, "as_of": "2026-11-10T21:27:21"}
    _bd36 = {"observer": "bm-c", "n_offhost": 2}
    _v36 = disk_counts_verdict(_rb36, _bd36, board_as_of="2026-11-11T05:53:12")
    assert _v36[0] is False and _v36[1] is None, _v36
    assert "two moments" in _v36[2], _v36
    _v36b = disk_counts_verdict(_rb36, _bd36, board_as_of="2026-11-10T21:27:21")
    assert _v36b[0] is True and _v36b[1] is False, _v36b
    _v36c = disk_counts_verdict({k: v for k, v in _rb36.items() if k != "as_of"},
                                _bd36, board_as_of="2026-11-11T05:53:12")
    assert _v36c[0] is None and "as_of" in _v36c[2], _v36c
    _v36d = disk_counts_verdict(dict(_rb36, n_offhost=2), _bd36,
                                board_as_of="2026-11-10T21:27:21")
    assert _v36d[0] is True and _v36d[1] is True, _v36d
    _v36e = disk_counts_verdict(dict(_rb36, observer="bm-a"), _bd36,
                                board_as_of="2026-11-10T21:27:21")
    assert _v36e[0] is False and "observers differ" in _v36e[2], _v36e
    print("[PASS] L36 two faces' off-host counts are judged only when they "
          "describe the same moment (an undated block is a finding, not a "
          "pass, and same-moment disagreement is still red)", flush=True)

    # L37 r1575: `behind_1d` and `stalled` are one word for two jobs -- the source
    # refused us, or nobody ran the lane. The collector's own last words are quoted
    # onto the row, and a lane that merely waited for today's bar is never dressed
    # as a failure (measured 2026-11-12: ah_panel read behind_1d while its envelope
    # said last_refresh_exit=2 / EM RemoteDisconnected since 06:39).
    import shutil as _sh37
    import tempfile as _tf37
    _cd37 = _tf37.mkdtemp()
    try:
        _p37 = os.path.join(_cd37, "st.json")
        with open(_p37, "w", encoding="utf-8") as _f37:
            json.dump({"last_refresh_exit": 2, "run_target": "2026-11-11",
                       "last_spawn_attempt": "2026-11-12 06:39:58",
                       "mapping_error": "em page 1: RemoteDisconnected"}, _f37)
        _c37 = collector_cause({"lane": "x", "path": _p37})
        assert _c37 and _c37.get("last_refresh_exit") == 2 \
            and (_c37.get("errors") or {}).get("mapping_error"), _c37
        print("[PASS] L37a a late lane carries the collector's own exit and error",
              flush=True)
        with open(_p37, "w", encoding="utf-8") as _f37:
            json.dump({"last_refresh_exit": 0, "cutoff": "2026-11-11"}, _f37)
        assert collector_cause({"lane": "x", "path": _p37}) is None
        print("[PASS] L37b a lane that only waited for today's bar is not dressed as "
              "a failure", flush=True)
        assert collector_cause({"lane": "x",
                                "path": os.path.join(_cd37, "none.json")}) is None
        print("[PASS] L37c a missing envelope invents no cause", flush=True)
    finally:
        _sh37.rmtree(_cd37, ignore_errors=True)

    # L38 (r1881) the gap a lane always lands on is a clock, and only a gap past
    # it is a missing bar. Three assertions: inside reads inside, past reads PAST
    # (the reader can move in both directions), and a lane with no arrival face
    # or an empty distribution gets no sentence rather than a default verdict.
    import tempfile as _tf38
    with _tf38.TemporaryDirectory() as _td38:
        _p38 = os.path.join(_td38, "arr.json")
        with open(_p38, "w", encoding="utf-8") as _f38:
            json.dump({"generated": "2026-11-20T14:01:36+08:00",
                       "evidence_cutoff": "2026-11-19",
                       "lag_days": {"median": 1, "p90": 5, "max": 26, "n": 34,
                                    "share_next_day_or_later": 0.6765}}, _f38)
        _a38 = arrival_clock({"lane": "repo", "arrival_face": "arr.json"},
                             missing_days=2, root=_td38)
        assert _a38 and _a38["within_clock"] is True and _a38["p90"] == 5, _a38
        print("[PASS] L38a a gap inside the lane's own arrival clock reads inside",
              flush=True)
        _a38b = arrival_clock({"lane": "repo", "arrival_face": "arr.json"},
                              missing_days=9, root=_td38)
        assert _a38b and _a38b["within_clock"] is False, _a38b
        print("[PASS] L38b a gap past p90 is not excused by the clock", flush=True)
        _a38c = arrival_clock({"lane": "repo"}, missing_days=2, root=_td38)
        assert _a38c is None, _a38c
        with open(_p38, "w", encoding="utf-8") as _f38:
            json.dump({"lag_days": {"n": 0}}, _f38)
        assert arrival_clock({"lane": "repo", "arrival_face": "arr.json"},
                             missing_days=2, root=_td38) is None
        print("[PASS] L38c no arrival face, or an empty distribution, prints nothing",
              flush=True)

    # L41 (r1732) a stale member named by the auditing face rides into the row
    # WITH its reason, and the page separates "declared" from "nobody declared"
    with tempfile.TemporaryDirectory() as td:
        json.dump({"panel": {"effective_cutoff": "2026-10-28",
                             "stale_cohort_names": [
                                 {"stem": "510880_t73", "tail_bar": "2026-09-22",
                                  "reason": "declared_out_of_scope"},
                                 {"stem": "sh512390", "tail_bar": "2026-09-04",
                                  "reason": None}],
                             "stale_cohort_unexplained": ["sh512390"],
                             "stale_cohort_truncated": False},
                   "verdict": "in_sync"},
                  open(os.path.join(td, "e.json"), "w"))
        _spec = {"lane": "etf", "kind": "external", "path": "e.json",
                 "tail_key": "panel.effective_cutoff", "verdict_key": "verdict",
                 "audited_by": "exchange_calendar_audit"}
        row = run_lane(_spec, td)
        assert row["stale_cohort"]["names"][0]["reason"] == "declared_out_of_scope", row
        assert row["stale_cohort"]["unexplained"] == ["sh512390"], row
        rep = audit(days, now, lanes=[_spec], root=td)
        _md = render_md(rep, cert=None)
        assert "outside the active cohort" in _md, _md[-900:]
        assert "sh512390` (**no declaration**" in _md, _md[-900:]
        assert "1 undeclared" in _md, _md[-900:]
        print("[PASS] L41 a named stale cohort reaches the page with its reasons",
              flush=True)

    # L42 a face that publishes only a COUNT of its stale members must not read
    # as if the members were known -- the row carries no cohort at all
    with tempfile.TemporaryDirectory() as td:
        json.dump({"panel": {"effective_cutoff": "2026-10-28",
                             "n_stale_cohort": 2}, "verdict": "in_sync"},
                  open(os.path.join(td, "e.json"), "w"))
        row = run_lane({"lane": "etf", "kind": "external", "path": "e.json",
                        "tail_key": "panel.effective_cutoff",
                        "verdict_key": "verdict"}, td)
        assert "stale_cohort" not in row, row
        print("[PASS] L42 a bare stale count is not dressed as a roster", flush=True)

    # L43 (r1779) the board is committed and read fleet-wide, so it must name the
    # disk it read: a pulled copy's tails are evidence about the machine that
    # built it, never about the reader's. Two numbers that both look right -- the
    # pulled board said "86 of 87 periods" while this disk held 87 -- are only
    # distinguishable by that name.
    with tempfile.TemporaryDirectory() as td:
        _spec43 = {"lane": "etf", "kind": "external", "path": "e.json",
                   "tail_key": "panel.effective_cutoff", "verdict_key": "verdict"}
        json.dump({"panel": {"effective_cutoff": "2026-10-28"},
                   "verdict": "in_sync"},
                  open(os.path.join(td, "e.json"), "w"))
        _rep43 = audit(days, now, lanes=[_spec43], root=td)
        _rep43["machine"] = "bm-x"
        _rep43["period_lanes"] = [{"lane": "stat", "machine": "bm-x",
                                   "cutoff": "20260630", "verdict": "in_sync"}]
        _md43 = render_md(_rep43, cert=None)
        assert "Built on **bm-x**" in _md43, _md43[:600]
        assert "read from **bm-x**'s disk" in _md43, _md43[-900:]
        # and an unnamed board must not print an empty claim instead
        _rep43.pop("machine")
        _rep43["period_lanes"] = []
        assert "Built on **" not in render_md(_rep43, cert=None)
        print("[PASS] L43 the board names the machine whose disk it read",
              flush=True)

    # L44 (r1316) the state a row publishes must not depend on who reads it. The
    # row is committed to a shared path, so "current on the machine that certified
    # it, foreign on every other one" is red on both sides of the same file and a
    # permanent red gets read as background noise (r1789). The row names the disk
    # its tail comes from; that disk decides, and only a row naming none falls
    # back to the reader.
    _row44 = {"panel_tail": "2026-11-17", "data_face_machine": "bm-c"}
    _same44 = cert_row_state({"full_tail": "2026-11-17"}, _row44,
                             cert_machine="bm-c", here="bm-a")
    _self44 = cert_row_state({"full_tail": "2026-11-17"}, _row44,
                             cert_machine="bm-c", here="bm-c")
    assert _same44[0] == _self44[0] == "current", (_same44, _self44)
    _other44 = cert_row_state({"full_tail": "2026-10-19"}, _row44,
                              cert_machine="bm-a", here="bm-a")
    assert _other44[0] == "foreign", _other44
    _bare44 = cert_row_state({"full_tail": "2026-11-17"},
                             {"panel_tail": "2026-11-17"},
                             cert_machine="bm-c", here="bm-a")
    assert _bare44[0] == "foreign", _bare44
    print("[PASS] L44 a certification is judged against the row's own disk, "
          "not against whoever reads it", flush=True)

    # NB: this counter is typed, not derived. It was 40/40 with 41 legs running
    # (L35b added in r1639) -- a suite that prints a smaller number than it ran
    # reads as "the new leg never executed". Bump it with every leg added.
    # L45 (r1844): a panel that reached the day while two of its symbols stopped
    # earlier must not read as a plain green row -- name the count, the oldest
    # bar and the symbols, in the row and in the page.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        os.makedirs(os.path.join(td, "px"))
        json.dump({"heartbeat_epoch_utc": int(dt.datetime.now().timestamp())},
                  open(os.path.join(td, "m", "bm-a.json"), "w"))
        json.dump({"machine": "bm-a", "data_cutoff": "2026-10-29"},
                  open(os.path.join(td, "s.json"), "w"))
        for name, day in (("IF.csv", "2026-10-29"), ("IH.csv", "2026-10-29"),
                          ("IC.csv", "2026-10-28"), ("TF.csv", "2026-10-28")):
            with open(os.path.join(td, "px", name), "w") as f:
                f.write("2026-10-26,1,2,3,4\n" + day + ",9,9,9,9\n")
        _spec45 = [{"lane": "futures", "kind": "status", "path": "s.json",
                    "key": "data_cutoff", "owner": "bm-a",
                    "panel_csv": {"dir": "px", "pattern": "*.csv"}}]
        _rep45 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=_spec45)
        _r45 = _rep45["lanes"][0]
        assert _r45["panel_tail"] == "2026-10-29", _r45      # the panel reached it
        assert _r45["verdict"] == "in_sync", _r45
        assert _r45["panel_uneven"] is True, _r45
        assert _r45["panel_read"]["n_laggards"] == 2, _r45
        assert _r45["panel_read"]["oldest"] == "2026-10-28", _r45
        assert sorted(_r45["panel_read"]["laggards"]) == ["IC.csv", "TF.csv"], _r45
        _md45 = render_md(dict(_rep45, counts=_rep45["counts"]))
        assert "2 of 4 symbols stop at 2026-10-28" in _md45, _md45[:1200]
        assert "IC.csv, TF.csv" in _md45, _md45[:1200]

        # L46 (r1844): the same rule must not invent a laggard on a uniform
        # panel, and a panel too large to read whole must still say `sampled`
        # instead of claiming every symbol is current.
        for name in ("IC.csv", "TF.csv"):
            with open(os.path.join(td, "px", name), "w") as f:
                f.write("2026-10-26,1,2,3,4\n2026-10-29,9,9,9,9\n")
        _r46 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                     lanes=_spec45)["lanes"][0]
        assert "panel_uneven" not in _r46, _r46
        _big = os.path.join(td, "big")
        os.makedirs(_big)
        for i in range(60):
            with open(os.path.join(_big, "s%02d.csv" % i), "w") as f:
                f.write("2026-10-29,1,2,3,4\n")
        _tail46, _info46 = panel_tail_csv(_big)
        assert _tail46 == "2026-10-29" and _info46.get("sampled") is True, _info46
        assert "n_laggards" not in _info46, _info46
        print("[PASS] L45/L46 an uneven panel names its laggards; a uniform or "
              "sampled one does not pretend it read them all", flush=True)

    # L47 (r1927): a panel small enough to read whole (repo: 11 files) carries a
    # certification just like a sampled one, and that scan can be older than the
    # tail the board prints. The row published the older tail in JSON only, so
    # the page said "tail 2026-11-20" while the last full scan had read
    # 2026-11-19 -- the smoke gate demanded the page name it and the page had no
    # line for it. The section lists every certified row, and says which unit it
    # read, so a whole-read panel is not printed as "symbols".
    _rep47 = {"as_of": "2026-10-29T20:00:00", "close_accept_time": "15:30",
              "expected_last_official_day": "2026-10-29", "calendar_days": 8,
              "counts": {"in_sync": 1}, "verdict": "attention", "worst": None,
              "n_lanes": 1, "n_auditable": 1, "unverifiable_lanes": [],
              "lanes": [{"lane": "repo", "kind": "status", "tail": "2026-10-29",
                         "panel_tail": "2026-10-29", "verdict": "in_sync",
                         "panel_read": {"files": 11, "per_file": 11},
                         "lane_host": "bm-a",
                         "cert": {"state": "stale", "machine": "bm-a",
                                  "full_tail": "2026-10-28",
                                  "board_tail": "2026-10-29",
                                  "certified_as_of": "2026-10-29T09:00:00",
                                  "lag_sessions": 1, "max_stale_sessions": 5}}],
              "period_lanes": []}
    _sec47 = render_md(_rep47, cert=None).split("Tails read from a sample")[1]
    assert "`repo`" in _sec47, _sec47[:600]
    assert "certification read 2026-10-28" in _sec47, _sec47[:600]
    assert "11 of 11 files read" in _sec47, _sec47[:600]
    assert "says how many symbols" in _sec47          # the intro still stands
    print("[PASS] L47 a whole-read panel's older certified tail reaches the page",
          flush=True)

    # L48 (r2905): a panel whose tail reaches the official day is not current
    # when the collector's own envelope says its coverage is below its own floor
    # (astock_daily 2026-12-27: 25.8% of 5,221 symbols at 2026-12-25, the rest
    # ten sessions behind, board read `in_sync`). The producer's coverage words
    # travel; `complete: false` without a coverage figure (sina_mf's handful of
    # failed symbols) is not a coverage shortfall and stays in_sync.
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "m"))
        json.dump({"heartbeat_epoch_utc": int(dt.datetime.now().timestamp())},
                  open(os.path.join(td, "m", "bm-a.json"), "w"))
        json.dump({"ts": "2026-10-29T20:00:00", "machine": "bm-a",
                   "panel": {"complete": False, "cutoff": "2026-10-29",
                             "coverage_pct": 25.8, "coverage_floor_pct": 90,
                             "coverage_90": "2026-10-15"}},
                  open(os.path.join(td, "s.json"), "w"))
        _spec48 = [{"lane": "astock_daily", "kind": "status", "path": "s.json",
                    "key": "panel.cutoff", "owner": "bm-a"}]
        _rep48 = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                       lanes=_spec48)
        _r48 = _rep48["lanes"][0]
        assert _r48["verdict"] == "partial_panel", _r48
        assert _r48["panel_incomplete"]["coverage_pct"] == 25.8, _r48
        _md48 = render_md(dict(_rep48, counts=_rep48["counts"]))
        assert "panel incomplete: coverage 25.8% < floor 90%" in _md48, _md48[:1200]
        json.dump({"ts": "2026-10-29T20:00:00", "machine": "bm-a",
                   "panel": {"complete": False, "cutoff": "2026-10-29"}},
                  open(os.path.join(td, "s.json"), "w"))
        _r48b = audit(days, now, root=td, machines_dir=os.path.join(td, "m"),
                      lanes=_spec48)["lanes"][0]
        assert _r48b["verdict"] == "in_sync", _r48b
    print("[PASS] L48 an incomplete panel's own coverage words reach the board "
          "and stop a green row", flush=True)

    print("selftest: 49/49 PASS", flush=True)
    return 0


CERT_PATH = os.path.join(ROOT, "results", "data_lane_tail_certification.json")
CERT_MD_PATH = os.path.join(ROOT, "docs", "data_lanes", "TAIL_CERTIFICATION.md")
# Below this share of a panel, the newest bar is one symbol's bar quoted as the
# panel's: name it instead of letting the number travel alone.
THIN_TAIL_SHARE = 0.10


def panel_fingerprint(dirpath, pattern="*.csv"):
    """Cheap stand-in for "have these bytes moved" -- (files, max mtime, bytes).

    Not a digest: it is a reason to rescan, so it may be over-eager (a touched
    file costs one full read) but must never say "unchanged" after the panel
    advanced. Every collector appends by rewriting files, so both mtime and size
    move whenever a bar lands.
    """
    names = _panel_names(dirpath, pattern)
    if names is None:
        return {"files": 0, "max_mtime": 0.0, "bytes": 0}
    mx, total = 0.0, 0
    for name in names:
        try:
            st = os.stat(os.path.join(dirpath, name))
        except OSError:
            continue
        mx = max(mx, st.st_mtime)
        total += st.st_size
    return {"files": len(names), "max_mtime": round(mx, 3), "bytes": total}


def certify_rows(lanes=None, root=ROOT, laggard_cap=25, reuse=None):
    """(rows, verdict) -- read every declared panel in full, then ask the sample.

    Two questions per lane, and they are not the same question:
      * did the forty-file sample pick the same tail the full read picks? (`agree`)
      * is the panel's newest bar shared by every symbol?      (`n_laggards`)
    A sample that agrees is certified. A panel whose newest bar belongs to a
    handful of symbols is a separate, human-actionable fact that no 40-of-5222
    read would ever surface -- and the board's tail number is exactly what the
    frozen-lineage docs quote, so it has to be checkable.

    r1494: two fixes, both about this face having a producer.
      * the lane set is `board_lanes()` -- the same registry the board reads --
        not the hand-written LANES table. ah_panel is a map-declared lane, so the
        page told the reader "run `certify`" for a lane this command skipped.
      * `reuse` carries a row forward when the panel's bytes are unchanged since
        it was scanned (r1381 no-op gate): a 5,226-file full read is paid only
        when a bar lands, so the leg can ride every round and the certification
        is never older than the board it certifies.
    """
    rows = []
    # r1290: a full scan describes ONE machine's disk. This report is committed
    # to the shared tree, so without a name every other machine reads it as its
    # own -- on 2026-11-12 that turned "187 of 187 symbols hold 2026-11-12" into
    # a `current` stamp on a local copy whose newest file ended 2026-10-16.
    here = _machine_id() or "unknown"
    for spec in (lanes if lanes is not None else board_lanes(root=root)):
        pc = spec.get("panel_csv")
        if not pc:
            continue
        d = os.path.join(root, pc["dir"])
        pattern = pc.get("pattern", "*.csv")
        fp = panel_fingerprint(d, pattern)
        prev = (reuse or {}).get(spec["lane"])
        if (prev and prev.get("panel_fingerprint") == fp
                and prev.get("sample_tail")):
            row = dict(prev)
            row["reused"] = True
            row["machine"] = here
            rows.append(row)
            continue
        t0 = dt.datetime.now()
        full, finfo = panel_tail_csv_full(d, pattern, laggard_cap=laggard_cap)
        sample, sinfo = panel_tail_csv(d, pattern)
        rows.append({
            "lane": spec["lane"],
            "machine": here,
            "dir": pc["dir"],
            "scanned_at": t0.isoformat(timespec="seconds"),
            "panel_fingerprint": fp,
            "full_tail": str(full) if full else None,
            "sample_tail": str(sample) if sample else None,
            "agree": bool(full == sample),
            # The sample is a subset, so full >= sample always: a sample can
            # only ever be too pessimistic, never too optimistic. Both facts are
            # published anyway, because "the reader was told 10-13" and "the file
            # says 10-19" are two different sentences even when the second one
            # is the more flattering of the two.
            "direction": ("agree" if full == sample else
                          ("sample_understated" if full and sample and full > sample
                           else "sample_overstated")),
            "files": finfo.get("files", 0),
            "files_read": finfo.get("per_file", 0),
            "files_read_by_sample": sinfo.get("per_file", 0),
            "sample_disclosed": bool(sinfo.get("sampled")),
            "unread": finfo.get("unread", 0),
            "n_laggards": finfo.get("n_laggards", 0),
            # How many symbols actually carry the newest bar. A tail held by two
            # of 5,222 files is not a statement about the panel.
            "tail_holders": finfo.get("per_file", 0) - finfo.get("n_laggards", 0),
            "tail_holder_share": (round((finfo.get("per_file", 0)
                                         - finfo.get("n_laggards", 0))
                                        / float(finfo.get("per_file", 1)), 4)
                                  if finfo.get("per_file") else None),
            "laggards": finfo.get("laggards", []),
            "laggards_truncated": finfo.get("laggards_truncated", False),
            "reused": False,
            "elapsed_sec": round((dt.datetime.now() - t0).total_seconds(), 2),
        })
        # A tail held by under a tenth of the panel is quoted in the docs as
        # "the panel's tail", so it has to be flagged where the number is made.
        _share = rows[-1]["tail_holder_share"]
        rows[-1]["thin_tail"] = bool(_share is not None and _share < THIN_TAIL_SHARE)
    disagreed = [r["lane"] for r in rows if not r["agree"]]
    if not rows:
        verdict = "no_panels_declared"
    elif any(r["direction"] == "sample_overstated" for r in rows):
        verdict = "sample_overstated"
    elif disagreed:
        verdict = "sample_understated"
    else:
        verdict = "certified"
    return rows, verdict


def render_cert_md(report):
    out = ["# Panel tail certification", "",
           f"As of {report['as_of']}. The board reads the big per-symbol panels "
           "through a 40-file sample; this reads every file and says whether the "
           "sample got the same answer — and how many symbols actually hold the "
           "newest bar.", "",
           # r1290: the file is committed to the shared tree but describes ONE
           # machine's disk, so the page has to say which one.
           f"Read on **{report.get('machine') or 'an unnamed machine'}**'s disk — "
           "another machine's board reads this as a foreign scan and will not "
           "quote these counts against its own copy.", "",
           f"Verdict: **{report['verdict']}** — "
           f"{report['counts']['lanes']} panel(s), "
           f"{report['counts']['files_scanned']} file(s) scanned.", "",
           "| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |",
           "|---|---|---|---|---|---|"]
    for r in report["lanes"]:
        out.append("| {lane} | {full} | {sample} | {agree} | {read}/{files} | {hold} ({share}) |".format(
            lane=r["lane"], full=r["full_tail"] or "--",
            sample=r["sample_tail"] or "--",
            agree="yes" if r["agree"] else "**no** (%s)" % r["direction"],
            read=r["files_read"], files=r["files"],
            hold=r["tail_holders"],
            share=("--" if r["tail_holder_share"] is None
                   else "%.2f%%" % (100.0 * r["tail_holder_share"]))))
    thin = [r for r in report["lanes"] if r.get("thin_tail")]
    out.append("")
    carried = [r for r in report["lanes"] if r.get("reused")]
    if carried:
        out.append(f"## {len(carried)} row(s) carried forward")
        out.append("")
        out.append("A lane whose panel bytes are unchanged since it was last "
                   "scanned is not re-read; its numbers stand as of that scan "
                   "(the `as_of` above is the newest full read, not this run).")
        out.append("")
        for r in carried:
            out.append(f"- **{r['lane']}**: carried from `{r.get('scanned_at')}` "
                       f"({r['files_read']}/{r['files']} files unchanged)")
        out.append("")
    if thin:
        out.append("## The newest bar is held by a handful of symbols")
        out.append("")
        out.append("A tail that only a few files reach is not a statement about the "
                   "panel; it is one symbol's last bar quoted as the panel's.")
        out.append("")
        for r in thin:
            out.append(f"- **{r['lane']}**: `{r['full_tail']}` is held by "
                       f"{r['tail_holders']} of {r['files']} symbols "
                       f"({100.0 * r['tail_holder_share']:.2f}%); "
                       f"{r['n_laggards']} sit behind it.")
    behind = [r for r in report["lanes"] if r["n_laggards"]]
    out.append("")
    if behind:
        out.append("## Symbols whose last bar is behind the panel's newest bar")
        out.append("")
        for r in behind:
            names = ", ".join(r["laggards"])
            more = " …" if r["laggards_truncated"] else ""
            out.append(f"- **{r['lane']}** ({r['n_laggards']} of {r['files']}): {names}{more}")
    else:
        out.append("Every declared panel has one tail shared by all of its symbols.")
    out.append("")
    return "\n".join(out)


def certify(now=None, lanes=None, root=ROOT, write=True, reuse=True):
    """Full-scan certification, with a no-op gate.

    r1494: this face had no producer in the chain, so it went stale the moment a
    panel advanced and the smoke reds about it came back every round -- the same
    r1471 "read but never written" shape. It now runs with the S6 chain, and pays
    the 10,470-file read only when a panel's bytes actually moved: a run where
    every lane is carried forward writes NOTHING (so `as_of` keeps meaning "when
    the files were read", not "when the tool was last invoked") and exits 0.
    """
    now = now or dt.datetime.now()
    prev = read_json(CERT_PATH) if os.path.exists(CERT_PATH) else None
    prev_rows = {r.get("lane"): r for r in ((prev or {}).get("lanes") or [])
                 if r.get("lane")}
    rows, verdict = certify_rows(lanes, root,
                                 reuse=prev_rows if reuse else None)
    fresh = [r for r in rows if not r.get("reused")]
    report = {
        "as_of": now.isoformat(timespec="seconds"),
        # r1290: whose disk this scan read. Committed to the shared tree, read
        # by every machine -- see cert_row_state()'s "foreign" state.
        "machine": _machine_id() or "unknown",
        "verdict": verdict,
        "thin_tail_share": THIN_TAIL_SHARE,
        "counts": {
            "lanes": len(rows),
            "lanes_reused": len(rows) - len(fresh),
            "files_scanned": sum(r["files"] for r in rows),
            "sample_disagreed": len([r for r in rows if not r["agree"]]),
            "lanes_with_laggards": len([r for r in rows if r["n_laggards"]]),
            "thin_tails": len([r for r in rows if r["thin_tail"]]),
        },
        "lanes": rows,
    }
    for r in rows:
        print(f"{'certified' if r['agree'] else 'UNDERSTATED':>10}  "
              f"{r['lane']:<14} "
              f"full={r['full_tail'] or '--':<11} "
              f"sample={r['sample_tail'] or '--':<11} "
              f"files={r['files_read']}/{r['files']} "
              f"holders={r['tail_holders']} laggards={r['n_laggards']}"
              f"{' THIN' if r['thin_tail'] else ''}"
              f"{' (carried, scanned ' + str(r.get('scanned_at')) + ')' if r.get('reused') else ''}",
              flush=True)
    print(f"verdict={verdict} counts={report['counts']}", flush=True)
    if write and not fresh and prev:
        # Nothing to say that is not already said: the previous report described
        # exactly these bytes, and re-stamping `as_of` would publish a scan that
        # never happened.
        print(f"no-op: every panel's bytes are unchanged since {prev.get('as_of')} "
              f"-- {len(rows)} certification row(s) carried, nothing rewritten",
              flush=True)
        return 0 if verdict in ("certified", "no_panels_declared") else 3
    if write:
        os.makedirs(os.path.dirname(CERT_PATH), exist_ok=True)
        tmp = CERT_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CERT_PATH)
        os.makedirs(os.path.dirname(CERT_MD_PATH), exist_ok=True)
        with open(CERT_MD_PATH, "w", encoding="utf-8") as f:
            f.write(render_cert_md(report))
    return 0 if verdict in ("certified", "no_panels_declared") else 3


def run(now=None, allow_network=False):
    days = load_calendar(CAL_PATH)
    if not days:
        print("MECHANISM FAIL: no official calendar at "
              f"{os.path.relpath(CAL_PATH, ROOT)}", flush=True)
        return 2
    now = now or dt.datetime.now()
    report = audit(days, now)
    # r1265: every lane above is judged on the official TRADING calendar. A lane
    # whose unit is a statutory REPORT PERIOD therefore has no row here at all,
    # so on 2026-11-07 the 2026Q3 disclosure deadline had been missed for a week
    # and the board was silent about it -- that debt was visible only to whoever
    # happened to run the collector by hand (r1263).
    report["period_lanes"] = audit_period_lanes(now)
    # r1779: every tail and every period below is a reading of ONE disk, and this
    # board is committed and read by the whole fleet -- so it has to say whose
    # disk it read. Measured 2026-11-16: the pulled copy said fund_statements was
    # missing 20260930 (86 of 87 periods, cutoff 20260630) while this machine's
    # panel held all 87; both numbers were true, about two different machines.
    report["machine"] = _machine_id() or "unknown"
    for _pr in report["period_lanes"]:
        _pr["machine"] = report["machine"]
    # r1578: the row's certification travels with the row. Attached before the
    # JSON and the markdown are written, so both faces quote one derivation.
    attach_cert(report, days)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    tmp = OUT_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT_PATH)
    os.makedirs(os.path.dirname(MD_PATH), exist_ok=True)
    with open(MD_PATH, "w", encoding="utf-8") as f:
        f.write(render_md(report))
    for r in report["lanes"]:
        print(f"{r['verdict']:>14}  {r['lane']:<14} tail={r.get('tail') or '--':<10} "
              f"missing={r.get('n_missing', 0)}", flush=True)
    # D-20261108-14 acceptance: the printed face itself must carry the union
    # width and the silent owners, not only the JSON/MD. A board whose stdout
    # says "15 lanes" without saying 11 registry + 4 map-only lets a reader
    # believe the map was read when it was not.
    cov = report.get("coverage") or {}
    print(f"lanes={report.get('n_lanes')} "
          f"(registry={cov.get('registry_lanes')} "
          f"+lane_hosts_union={cov.get('lane_hosts_union_lanes')} "
          f"declared_writers={cov.get('declared_writers')})", flush=True)
    for host in report.get("hosts_down") or []:
        h = (report.get("hosts") or {}).get(host) or {}
        print(f"SILENT-HOST-DOWN {host} age_h={h.get('age_h')} "
              f"unverifiable="
              f"{','.join(h.get('lanes_unverifiable') or []) or '-'}", flush=True)
    for host in report.get("hosts_silent") or []:
        h = (report.get("hosts") or {}).get(host) or {}
        over = h.get("silent_taken_over") or {}
        print(f"SILENT-OWNER {host} age_h={h.get('age_h')} "
              f"lanes={','.join(h.get('silent_lanes') or []) or '-'} "
              f"waiting={','.join(h.get('silent_waiting') or []) or '-'} "
              f"taken_over="
              f"{','.join(f'{l}<-{b}' for l, b in over.items()) or '-'}",
              flush=True)
    # r1273: `in_sync` is a statement about the company's data, not about the
    # bytes in this checkout -- a research run started here reads the bytes.
    repl = report.get("local_replicas") or {}
    if repl.get("sentence"):
        print(f"LOCAL-COPY {repl['sentence']}", flush=True)
    print(f"verdict={report['verdict']} counts={report['counts']} "
          f"worst={report['worst']}", flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "selftest", "show", "certify"])
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "certify":
        return certify()
    if a.cmd == "show":
        if not os.path.exists(OUT_PATH):
            print("no board yet -- run it first", flush=True)
            return 2
        doc = read_json(OUT_PATH)
        print(json.dumps({k: doc[k] for k in
                          ("as_of", "verdict", "counts", "worst", "expected_last_official_day")},
                         ensure_ascii=False, indent=1))
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main())