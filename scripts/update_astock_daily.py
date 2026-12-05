"""A-share per-stock daily-bar forward collector (T-2026-09-26-87 supply lane, bm-b).

Ticket/lane: fleet/tasks/T-2026-09-26-87.json progress_r279_bmb (bm-b supply
claim, opens r280); consumption = T-87 REV_OSC_STOCK_P1 stock sleeve forward
leg + O-20260926-2335 refine-furnace stock mirror. Lane owner = bm-b (R31
family); data dept supply lane.

Step-0 probe (r280, THIS machine): results/_r280bmb_probe_akshare_daily.py ->
results/_r280bmb_probe_akshare_daily.json -- ak.stock_zh_a_daily (sina, qfq)
ALIVE 4/4 incl bj face, schema = date,open,high,low,close,volume,amount,
outstanding_share,turnover; ak.stock_zh_a_hist (EM) 0/4 ConnectionError from
this machine = channel decision sina-only, EM face honest-disclosed dead.

Storage (gitignored, regenerable):
  data/astock_daily/per/<code>.csv   per-symbol daily rows (qfq face)
  data/astock_daily/_progress.json  checkpoint {attempts:{}} + bookkeeping
  data/astock_daily/_refresh.lock   {pid, ts} while refresh runs
Status (tracked): results/astock_daily_update_status.json

Semantics (update_sina_mf / update_futures family):
- frozen schema = 9 raw source fields verbatim, no renaming, no derived faces
  (R258 law: outstanding_share is a current-section ffilled proxy -- source
  stored as-is, consumers own its semantics)
- continuation todo is FILE-DERIVED (per-symbol tail date < expected latest
  complete bar date), never a done-set churn face -- the R235 defect-1/2
  family lessons taken at design time: zero-symbol rounds cannot stall,
  universe growth self-heals (missing file -> todo)
- qfq continuity law (deviation from family not-touched law, disclosed):
  overlap mismatch on close within the continuation window = corporate-action
  qfq rewrite signal -> that symbol gets a full re-pull + atomic replace
  (counted `readjusted`); a qfq panel must track the source's adjusted truth,
  freezing pre-dividend bytes would poison every downstream mark/backtest
- sanity: OHLC order (high >= max(o,c), low <= min(o,c), high >= low),
  volume/amount >= 0; rows dated today persist only after 15:30 local
  (family completeness guard, local ETF calendar primary)
- unit anchor (r262 lore-vs-cache law): amount/volume ~= close vwap face is
  MEASURED and recorded in status as a diagnostic (probe 000001:
  1186736896/104381872 = 11.36 vs close 11.3); volume = true-share face
- universe = data/fundamental/eligibility.csv 6-digit codes; market 6->sh,
  0/3->sz; B-shares (2xxxxx sz, 9xxxxx sh) + bj-nt (4/8xxxxx, 920xxx)
  honestly skipped with per-bucket counts (update_sina_mf precedent; bj
  probe-alive evidence recorded -- extension = future signed decision)
- throttle 2.5s/request; fuse = 5 consecutive fetch failures -> stop,
  checkpoint preserved; conn-level 3 consecutive -> source-block stop;
  symbol failing >= 3 cumulative refreshes quarantined
- suspended-settle face (r305 law): fetch-SUCCESS-but-no-new-bar symbols
  (suspended/halted: source returns rows but none at/after the expected
  cutoff, so append=0 and the tail lags forever) settle after >=3
  consecutive such cycles at the SAME expected cutoff -> leave continuation
  todo (disclosed settled_n); attempts.pop on fetch-success means quarantine
  can never catch them and complete was structurally unreachable; a NEW
  expected cutoff (next bar day) re-arms every settled symbol -- a resumed
  stock is fetched again (self-heal law preserved)
- gate (daily-forward face): panel complete AND cutoff >= expected latest
complete bar date -> zero-network no-op; incomplete/first-pull -> spawn
detached full-universe refresh; complete but cutoff lagging > 20td ->
refresh-repull (all symbols); 30-min spawn throttle; lock-alive no-op;
disk-truth guard: a "complete" verdict is verified against per/*.csv on
disk -- the tracked status face alone cannot no-op (P0 r834-kin: tree
deletion destroyed gitignored per files, git restore revived the status
face only -> gate would no-op forever on a dead panel)
- lane guard: gate acts only on bm-b (R31); other machines stdout-only no-op

Exit codes (gate):    0 = ok/no-op/spawned/in-progress; 2 = machinery failure
Exit codes (refresh): 0 = todo exhausted (universe complete, readjustments
                          resolved); 2 = not complete (fuse/source-block/
                          failures remain -- checkpoint preserved, gate
                          self-heals after the 30-min throttle)
"""
from __future__ import annotations

import csv as _csv
import datetime as dt
import glob as _glob
import io
import json
import os
import re
import subprocess
import sys
import threading
import time

import akshare as ak

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data", "astock_daily")
PER_DIR = os.path.join(DATA_DIR, "per")
PROGRESS = os.path.join(DATA_DIR, "_progress.json")
LOCK = os.path.join(DATA_DIR, "_refresh.lock")
STATUS = os.path.join(ROOT, "results", "astock_daily_update_status.json")
LOG = os.path.join(ROOT, "logs", "astock_daily_refresh.log")
ELIG = os.path.join(ROOT, "data", "fundamental", "eligibility.csv")
PROBE_REF = "results/_r280bmb_probe_akshare_daily.json"

LANE_OWNER = "bm-b"          # T-87 progress_r279_bmb lane claim (R31 family)
TAKEOVER_STALE_MIN = 120     # owner heartbeat silence legalising a takeover

if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
# single source: the r1100 cure's pure decision, never a second implementation
from update_etf_daily import _owner_stale_min, takeover_decision  # noqa: E402

# r1156: the status envelope must name the machine that wrote it, or a reader
# cannot tell a dead lane from its own stale copy (data_lane_freshness board)
try:
    from config.lane_io import stamp_envelope  # noqa: E402
except Exception:                                # pragma: no cover - fail-safe
    def stamp_envelope(payload, writer=None):
        return payload

DATE_KEY = "date"
BAR_COLS = ["open", "high", "low", "close", "volume", "amount",
            "outstanding_share", "turnover"]
PRIMARY = "close"
PRIMARY_TOL = 1e-6           # qfq prices: exact-decimal source face
WRITTEN_LAW_TOL = 1e-8        # %.10g written-face relative bound (family law)
OVERLAP_BUFFER_D = 40         # calendar days of tail overlap canary window

SLEEP_S = 2.5
FUSE_LIMIT = 5
CONN_STOP = 3
QUARANTINE_AT = 3
FETCH_TIMEOUT_S = 45           # hang-shield deadline (r445: 5h dead-socket recv)
SETTLE_AT = 3                 # suspended-settle cycles at same expected cutoff
MIN_SPAWN_S = 30 * 60
MIN_RESPAWN_S = 2 * 60        # dead-writer retry floor (r2481)
STALE_TD = 20                 # structural-repull trigger (collector down long)
MIN_UNIVERSE = 100
COMPLETE_HOUR = dt.time(15, 30)
COVERAGE_FLOOR_PCT = 90      # "fresh" needs the day carried, not just reached (r2479)

CONN_MARKERS = ("ConnectionError", "Timeout", "RemoteDisconnected",
                "ChunkedEncodingError", "ProtocolError", "MaxRetryError",
                "URLError", "HTTPError", "SSLError")


# ------------------------------------------------------------- calendar gates

_DATES_CACHE = None


def _load_trading_dates():
    """Local ETF trading-day calendar (update_lhb/update_futures family:
    data/daily 510300.csv primary, glob fallback, None -> weekday approx)."""
    global _DATES_CACHE
    if _DATES_CACHE is not None:
        return _DATES_CACHE
    cands = [os.path.join(ROOT, "data", "daily", "510300.csv")]
    cands += [p for p in sorted(_glob.glob(os.path.join(ROOT, "data", "daily", "*.csv")))
              if p != cands[0]]
    dates = None
    for p in dict.fromkeys(cands):
        try:
            with io.open(p, "r", encoding="utf-8") as f:
                rd = _csv.reader(f)
                head = next(rd, None)
                if not head:
                    continue
                di = 0
                for i, h in enumerate(head):
                    if "date" in h.lower() or "日期" in h:
                        di = i
                        break
                ds = set()
                for row in rd:
                    if len(row) > di and re.match(r"^\d{4}-\d{2}-\d{2}$", row[di].strip()[:10]):
                        ds.add(row[di].strip()[:10])
                if len(ds) >= 200:
                    dates = sorted(ds)
                    break
        except Exception:
            continue
    _DATES_CACHE = dates
    return dates


def expected_latest_bar_date(now, dates=None):
    """Latest date whose daily bar is expected COMPLETE on the local panel:
    today >= 15:30 -> today if a trading day else last trading day before;
    today < 15:30 -> last trading day strictly before today (family law)."""
    dates = dates if dates is not None else _load_trading_dates()
    t = now.date().isoformat()
    if dates:
        if now.time() >= COMPLETE_HOUR:
            return t if t in dates else max((d for d in dates if d <= t), default=None)
        return max((d for d in dates if d < t), default=None)
    # weekday approximation (no calendar file)
    d = now.date()
    if now.time() < COMPLETE_HOUR:
        d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def stale_gate(panel_cutoff, now, dates=None, max_age_td=STALE_TD,
               observed_cutoff=None, observed_coverage=None):
    """(needs, reason) -- panel lags the expected complete bar date.

    ``panel_cutoff`` is the cutoff the panel can be CALLED (None until a cycle
    reports complete). ``observed_cutoff`` is the max tail actually on disk --
    it must not change the verdict, only the reason, because "no panel cutoff
    (first pull / empty panel)" printed on a 99.9%-covered panel is the same
    class of lie as a max date read as coverage (E102): the operator reads
    "empty" and goes looking for a missing pull that was never missing (r1305).
    """
    dates = dates if dates is not None else _load_trading_dates()
    exp = expected_latest_bar_date(now, dates)
    if exp is None:
        return False, "no calendar anchor"
    if panel_cutoff is None:
        if observed_cutoff:
            return True, (f"panel incomplete at cutoff {observed_cutoff} "
                          f"(coverage {observed_coverage}%, expected {exp}) -> "
                          f"continuation refresh, not a first pull")
        return True, "no panel cutoff (first pull / empty panel)"
    if panel_cutoff >= exp:
        # r2479: "reaches the date" is not "carries the date".  The cutoff is a
        # MAX tail, so one name at the expected bar made a panel where a quarter
        # of 5,221 names still ended the session before read "fresh" -- and the
        # gate is the only thing that resumes an interrupted refresh (12-04
        # 16:37 spawned todo=5,221 continuation; the run was killed at 23:07
        # with 3,854 written).  A half-written cross-section then froze for
        # good, because every later gate no-op'd on the one file that reached
        # the date (E102/r2324 family: present != current).  The floor is the
        # same 90% the coverage face publishes, so the verdict cannot disagree
        # with the number printed beside it.
        if observed_coverage is None:
            return False, (f"panel reaches {panel_cutoff} >= expected {exp}, "
                           f"coverage UNMEASURED -- not a freshness claim")
        floor = COVERAGE_FLOOR_PCT
        if observed_coverage < floor:
            return True, (f"panel reaches {panel_cutoff} but only "
                          f"{observed_coverage}% of names carry it "
                          f"(floor {floor}%) -> continuation refresh, "
                          f"not fresh")
        return False, (f"panel fresh (cutoff {panel_cutoff} >= expected {exp}, "
                       f"coverage {observed_coverage}% >= {floor}%)")
    # structural-staleness check: how many trading days behind
    if dates:
        behind = [d for d in dates if panel_cutoff < d <= exp]
        if len(behind) > max_age_td:
            return True, (f"structural stale: cutoff {panel_cutoff} lags "
                          f"{len(behind)}td > {max_age_td} -> repull")
    return True, f"panel lags expected bar date ({panel_cutoff} < {exp})"


# ------------------------------------------------------- universe + markets

def market_of(code):
    """6-digit eligibility code -> sina symbol prefix. None = skipped face."""
    if re.match(r"^6\d{5}$", code):
        return "sh"
    if re.match(r"^[03]\d{5}$", code):
        return "sz"
    return None


def universe_codes(elig_path=None):
    """Pull universe + honest per-bucket skip counts (family face)."""
    elig_path = elig_path or ELIG
    codes, seen = [], set()
    buckets = {}
    with io.open(elig_path, "r", encoding="utf-8-sig") as f:
        rd = _csv.DictReader(f)
        for row in rd:
            c = str(row.get("code", "")).strip()
            if not c:
                continue
            b = c[0]
            buckets[b] = buckets.get(b, 0) + 1
            if market_of(c) and c not in seen:
                seen.add(c)
                codes.append(c)
    codes.sort()
    return codes, buckets


# ------------------------------------------------------------ fetch + parse

def fetch_one(code, market, timeout_s=FETCH_TIMEOUT_S):
    """One request: full-history qfq daily bars (akshare filters client-side).
    Hang-shield (r445): akshare's sina fetch carries no timeout -- one dead
    socket (CLOSE_WAIT recv, live-fire 09-29 20:38 spawn parked 5h at
    [1500/5217] zero-CPU, invisible to the conn-fuse because a hang never
    raises). Fetch runs in a daemon worker under a hard join deadline; a
    timed-out worker's socket is orphaned but the loop survives and the
    TimeoutError rides the existing CONN_MARKERS fuse path."""
    box = {}

    def _work():
        try:
            box["df"] = ak.stock_zh_a_daily(symbol=f"{market}{code}",
                                            adjust="qfq")
        except BaseException as e:    # relay verbatim to the caller
            box["err"] = e

    t = threading.Thread(target=_work, daemon=True)
    t.start()
    t.join(timeout_s)
    if t.is_alive():
        raise TimeoutError(f"fetch_one hang-shield: {timeout_s}s deadline "
                           f"exceeded ({market}{code}, dead-socket recv)")
    if "err" in box:
        raise box["err"]
    df = box["df"]
    rows = []
    for _, r in df.iterrows():
        row = {DATE_KEY: str(r["date"])[:10]}
        for col in BAR_COLS:
            v = r.get(col)
            try:
                row[col] = None if v is None or v != v else float(v)
            except (TypeError, ValueError):
                row[col] = None
        rows.append(row)
    return rows


def completeness_filter(rows, now=None):
    """Family guard: rows dated today persist only after 15:30 local."""
    now = now or dt.datetime.now()
    if now.time() >= COMPLETE_HOUR:
        return rows, 0
    today = now.date().isoformat()
    kept = [r for r in rows if str(r[DATE_KEY]) < today]
    return kept, len(rows) - len(kept)


BRACKET_TOL = 0.01


def _bracket_excess(o, h, l, c):
    """Relative distance by which close sits outside [low, high] (0 = inside)."""
    c = abs(float(c)) or 1.0
    hi_gap = max(0.0, float(max(o, c)) - float(h))
    lo_gap = max(0.0, float(l) - float(min(o, c)))
    inner = max(0.0, float(l) - float(h))
    return max(hi_gap, lo_gap, inner) / c


def validate_rows(rows, stats=None):
    """OHLC sanity; return None if clean else a short defect string.

    Two source encodings are tolerated (counted into `stats` so receipts stay
    honest instead of silently dropping whole symbols):
      - suspension shape: volume==0 and open==high==low==0 -- sina carries the
        carried-forward close with a zeroed OHLC block on suspended days
        (e.g. 688143/688173/688089 on 2024-11-06);
      - bracket rounding: close outside [low, high] by <= BRACKET_TOL relative
        on pre-1993 fraction-quoted history (000019 1992-11-30, 0.53%).

    r1044 bm-b: before this, a single suspension row quarantined a symbol
    forever (3 attempts -> isolation -> excluded from todo -> panel could
    never complete).
    """
    bad = suspended = tolerated = 0
    for r in rows:
        o, h, l, c = (r.get(k) for k in ("open", "high", "low", "close"))
        v, a = r.get("volume"), r.get("amount")
        if None in (o, h, l, c):
            bad += 1
            continue
        if v == 0 and o == 0 and h == 0 and l == 0:
            suspended += 1
            continue
        if not (h >= max(o, c) - 1e-9 and l <= min(o, c) + 1e-9
                and h >= l - 1e-9):
            if _bracket_excess(o, h, l, c) <= BRACKET_TOL:
                tolerated += 1
            else:
                bad += 1
            continue
        if (v is not None and v < 0) or (a is not None and a < 0):
            bad += 1
    if stats is not None:
        stats["suspended_rows"] = suspended
        stats["bracket_tolerated_rows"] = tolerated
        stats["defect_rows"] = bad
    if bad:
        return f"sanity_defects={bad}/{len(rows)}"
    return None


def vwap_anchor(rows, tail_n=5):
    """r262 unit anchor: |amount/volume - close|/close on the tail rows
    (suspension rows volume=0 are skipped). Diagnostic only, never a gate."""
    face = []
    for r in rows[-tail_n:]:
        v, a, c = r.get("volume"), r.get("amount"), r.get("close")
        if v and a and c:
            face.append(abs(a / v - c) / c)
    if not face:
        return None
    return round(max(face), 6)


def _overlap_tol(lv, sv, tol=PRIMARY_TOL):
    return max(tol, WRITTEN_LAW_TOL * max(abs(float(lv)), abs(float(sv))))


def merge_incremental(local_rows, source_rows, primary=PRIMARY, tol=PRIMARY_TOL):
    """Append-only merge with tail-overlap canary. Mismatch -> (merged=False,
    mismatch=date, rewrite=True hint): caller runs the qfq readjust path."""
    local_by_date = {str(r[DATE_KEY]): r for r in local_rows}
    mismatch, overlap = None, 0
    for r in source_rows:
        d = str(r[DATE_KEY])
        loc = local_by_date.get(d)
        if loc is None:
            continue
        overlap += 1
        lv, sv = loc.get(primary), r.get(primary)
        if lv is None and sv is None:
            continue
        if lv is None or sv is None or \
                abs(float(lv) - float(sv)) > _overlap_tol(lv, sv, tol):
            mismatch = d
            break
    if mismatch:
        return {"appended": 0, "overlap": overlap, "mismatch": mismatch,
                "merged": False, "merged_rows": None}
    new_rows = [r for r in source_rows if str(r[DATE_KEY]) not in local_by_date]
    merged = list(local_rows) + new_rows
    merged.sort(key=lambda r: str(r[DATE_KEY]))
    return {"appended": len(new_rows), "overlap": overlap, "mismatch": None,
            "merged": True, "merged_rows": merged}


# --------------------------------------------------------------- csv + state

def rows_to_csv_text(rows):
    buf = io.StringIO()
    w = _csv.writer(buf, lineterminator="\n")
    w.writerow([DATE_KEY] + BAR_COLS)
    for r in rows:
        out = [str(r[DATE_KEY])]
        for col in BAR_COLS:
            v = r.get(col)
            out.append("" if v is None or v != v else f"{float(v):.10g}")
        w.writerow(out)
    return buf.getvalue()


def read_local_csv(path):
    if not os.path.exists(path):
        return []
    with io.open(path, "r", encoding="utf-8") as f:
        rd = _csv.DictReader(f)
        rows = []
        for x in rd:
            r = {DATE_KEY: x[DATE_KEY]}
            for col in BAR_COLS:
                v = x.get(col, "")
                try:
                    r[col] = float(v) if v not in ("", None) else None
                except (TypeError, ValueError):
                    r[col] = None
            rows.append(r)
        return rows


def atomic_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def load_status():
    if os.path.exists(STATUS):
        try:
            with io.open(STATUS, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def write_status(payload):
    payload = stamp_envelope(payload, "update_astock_daily")
    atomic_write(STATUS, json.dumps(payload, ensure_ascii=False, indent=2))


def load_progress():
    if os.path.exists(PROGRESS):
        try:
            with io.open(PROGRESS, "r", encoding="utf-8") as f:
                p = json.load(f)
            out = {"attempts": {k: int(v)
                                for k, v in p.get("attempts", {}).items()}}
            # settled_no_new is carried, not normalized: the settle counter
            # must survive cycles (r305 bug: whitelist load reset n to 1
            # every cycle, settle never reached SETTLE_AT)
            if isinstance(p.get("settled_no_new"), dict):
                out["settled_no_new"] = p["settled_no_new"]
            return out
        except Exception:
            pass
    return {"attempts": {}}


def save_progress(prog):
    atomic_write(PROGRESS, json.dumps(prog, ensure_ascii=False))


def _write_lock():
    os.makedirs(DATA_DIR, exist_ok=True)
    atomic_write(LOCK, json.dumps({"pid": os.getpid(),
                                   "ts": dt.datetime.now().isoformat(timespec="seconds")}))


def _clear_lock():
    try:
        os.remove(LOCK)
    except FileNotFoundError:
        pass


def _pid_alive(pid):
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV"],
                             capture_output=True, timeout=15)
        return f'"{pid}"' in out.stdout.decode("utf-8", errors="replace")
    except Exception:
        return False


def _lock_alive():
    if not os.path.exists(LOCK):
        return False
    try:
        with io.open(LOCK, "r", encoding="utf-8") as f:
            pid = int(json.load(f).get("pid", 0))
        return _pid_alive(pid)
    except Exception:
        return False


def _local_last_date(code, per_dir=None):
    """Per-symbol tail date (bytes tail-read, family pattern). None=no file."""
    p = os.path.join(per_dir or PER_DIR, code + ".csv")
    if not os.path.exists(p):
        return None
    try:
        with io.open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 256))
            tail = f.read().decode("utf-8", errors="replace")
        lines = [ln for ln in tail.strip().splitlines() if ln.strip()]
        if not lines:
            return None
        d = lines[-1].split(",", 1)[0]
        return d if re.match(r"^\d{4}-\d{2}-\d{2}$", d) else None
    except Exception:
        return None


def _panel_cutoff_from_bytes(per_dir=None):
    per_dir = per_dir or PER_DIR
    best = None
    for p in _glob.glob(os.path.join(per_dir, "*.csv")):
        d = _local_last_date(os.path.splitext(os.path.basename(p))[0], per_dir)
        if d and (best is None or d > best):
            best = d
    return best


def _panel_coverage_from_bytes(per_dir=None, floor=0.90):
    """How much of the panel is actually at the max tail date.

    ``_panel_cutoff_from_bytes`` returns a MAX, which on a panel mid-refresh is
    a promise about one file, not about the universe -- a face that says
    "cutoff 2026-10-26" while 60% of the names stop at 2026-10-20 reads as a
    current panel to every consumer that only looks at the date. Report the
    share beside the date, plus the date at which ``floor`` of the universe is
    covered (E136 coverage rule), so "current" and "widely current" cannot be
    confused.
    """
    per_dir = per_dir or PER_DIR
    tails = {}
    counts = {}
    for p in _glob.glob(os.path.join(per_dir, "*.csv")):
        d = _local_last_date(os.path.splitext(os.path.basename(p))[0], per_dir)
        if not d:
            continue
        tails[d] = tails.get(d, 0) + 1
    total = sum(tails.values())
    if not total:
        return {"n": 0, "coverage_pct": None, "coverage_90": None,
                "dates_tail": []}
    best = max(tails)
    at_or_after = sum(n for d, n in tails.items() if d >= best)
    cum = 0
    cover = None
    for d in sorted(tails, reverse=True):
        cum += tails[d]
        if cum / total >= floor:
            cover = d
            break
    return {"n": total,
            "coverage_pct": round(at_or_after / total * 100, 1),
            "coverage_90": cover,
            "cutoff_max": best,
            "floor_pct": int(round(floor * 100)),
            "dates_tail": [[d, tails[d]] for d in sorted(tails, reverse=True)][:6]}


def _panel_with_coverage(panel_in, cov, complete=None, universe_n=None):
    """Build a status panel that always carries the disk-truth coverage face.

    Inheritance is how a face loses its coverage forever: when a run started
    from an older code build wrote a panel without ``coverage_pct``, every
    later run that merely merged into that dict republished the same
    coverage-less face (r1173: the 08:55 refresh-start write dropped it and
    the next reader saw ``cutoff 2026-10-26`` with no share beside it).
    """
    panel = dict(panel_in or {})
    if complete is not None:
        panel["complete"] = bool(complete)
    if universe_n is not None:
        panel["universe_n"] = int(universe_n)
    if cov.get("n"):
        # The face DECLARES cutoff_is = "max tail across all per/*.csv", so the
        # value has to be that max. Mid-refresh it was not: `cutoff` was
        # inherited from the running cycle (built when fewer names had landed)
        # while the coverage face was re-derived from bytes now, and the pair
        # inverted -- r1232 caught status "cutoff 2026-10-27" beside "90% date
        # 2026-10-28", two clocks in one dict. Publish the cycle's own date
        # under its own key instead of letting it wear the cutoff label.
        _cmax = cov.get("cutoff_max")
        if _cmax and panel.get("cutoff") and _cmax > panel["cutoff"]:
            panel["cycle_cutoff"] = panel["cutoff"]
            panel["cycle_cutoff_is"] = (
                "the cutoff the last completed refresh cycle built its todo "
                "against -- always <= cutoff (cutoff is the disk max tail)")
            panel["cutoff"] = _cmax
        elif not panel.get("cutoff") and _cmax:
            panel["cutoff"] = _cmax
        panel.update({
            "cutoff_is": "max tail across all per/*.csv -- read "
                         "coverage_pct/coverage_90 before calling "
                         "the panel current",
            "coverage_pct": cov["coverage_pct"],
            "coverage_90": cov["coverage_90"],
            "coverage_floor_pct": cov.get("floor_pct"),
            "dates_tail": cov["dates_tail"],
        })
    return panel


def _is_conn_error(ename, emsg=""):
    return any(m in ename or m in str(emsg)[:200] for m in CONN_MARKERS)


def _todo_for(codes, expected_cutoff, repull=False, quarantine=None,
              settled=None):
    """File-derived todo (design note in header): repull -> all
    non-quarantined; continuation -> symbols whose tail date lags the
    expected complete bar date (missing file counts as lagging), minus
    quarantined and settled faces."""
    quarantine = quarantine or set()
    settled = settled or set()
    if repull:
        return [c for c in codes if c not in quarantine]
    if expected_cutoff is None:
        return [c for c in codes if c not in quarantine]
    return [c for c in codes
            if c not in quarantine and c not in settled
            and (_local_last_date(c) or "") < expected_cutoff]


def _settled_valid(settled_no_new, expected_cutoff):
    """Symbols settled at THIS expected cutoff (>=SETTLE_AT consecutive
    fetch-success-but-no-new-bar cycles, header law). A different/newer
    expected cutoff invalidates the settle: resumed stocks re-enter todo."""
    out = set()
    for c, rec in (settled_no_new or {}).items():
        if (isinstance(rec, dict) and rec.get("exp") == expected_cutoff
                and int(rec.get("n", 0)) >= SETTLE_AT):
            out.add(c)
    return out


def _settle_bookkeep(prog, code, expected, progressed, last):
    """In-place settle counter for one fetch-success (header law).

    progressed = corporate-action readjust or appended>0 (data moved);
    no-progress + tail still lagging = suspension face -> count; anything
    else (progress, or tail reached the expected cutoff) -> pop."""
    s = prog.setdefault("settled_no_new", {})
    if not progressed and (last or "") < expected:
        rec = s.get(code)
        if not isinstance(rec, dict) or rec.get("exp") != expected:
            rec = {"exp": expected, "n": 0}
        rec["n"] = int(rec.get("n", 0)) + 1
        s[code] = rec
    else:
        s.pop(code, None)


# ------------------------------------------------------------------ refresh

def refresh(limit=None, repull=False):
    """Long-running full-universe pull. Checkpointed + fused; detached-safe."""
    codes, buckets = universe_codes()
    if len(codes) < MIN_UNIVERSE:
        print(f"universe unavailable ({len(codes)} codes from {ELIG}) -- "
              f"refusing honest exit 2")
        return 2
    _write_lock()
    try:
        prog = load_progress()
        prog.setdefault("settled_no_new", {})
        quarantine = {c for c, n in prog["attempts"].items() if n >= QUARANTINE_AT}
        expected = expected_latest_bar_date(dt.datetime.now())
        settled_valid = _settled_valid(prog.get("settled_no_new"), expected)
        todo = _todo_for(codes, expected, repull=repull, quarantine=quarantine,
                         settled=settled_valid)
        if limit is not None:
            todo = todo[:int(limit)]
        now0 = dt.datetime.now()
        st = load_status()
        st.update({
            "ts": now0.isoformat(timespec="seconds"),
            "mode": (f"refresh in progress (todo={len(todo)}/{len(codes)}, "
                     f"quarantined={len(quarantine)}, settled={len(settled_valid)}"
                     + (", repull=all-symbols" if repull else "") + ")"),
            "panel": _panel_with_coverage(st.get("panel"),
                                          _panel_coverage_from_bytes(),
                                          complete=False,
                                          universe_n=len(codes)),
            "claim": "T-2026-09-26-87-bm-b-astock-daily-collector",
            "probe_ref": PROBE_REF,
        })
        st.setdefault("universe_skip_buckets", buckets)
        write_status(st)

        consec_fail, consec_conn = 0, 0
        appended_total = readjusted_n = fetched_n = 0
        val_tally = {"suspended_rows": 0, "bracket_tolerated_rows": 0,
                     "defect_rows": 0}
        failures, readjusted = [], []
        conn_stopped = False
        panel_cutoff = None
        vwap_faces = []
        t_start = time.time()
        for i, code in enumerate(todo):
            try:
                rows = fetch_one(code, market_of(code))
                fetched_n += 1
                rows, _dropped_today = completeness_filter(rows)
                _vstats = {}
                err = validate_rows(rows, _vstats)
                for _k in val_tally:
                    val_tally[_k] += int(_vstats.get(_k) or 0)
                if err:
                    raise RuntimeError(f"validation_fail:{err}")
                face = vwap_anchor(rows)
                if face is not None:
                    vwap_faces.append(face)
                p = os.path.join(PER_DIR, code + ".csv")
                local = read_local_csv(p)
                res = merge_incremental(local, rows)
                if not res["merged"]:
                    # qfq corporate-action rewrite: full re-pull + replace
                    full = fetch_one(code, market_of(code))
                    full, _ = completeness_filter(full)
                    err2 = validate_rows(full)
                    if err2:
                        raise RuntimeError(f"readjust_validation_fail:{err2}")
                    atomic_write(p, rows_to_csv_text(full))
                    readjusted_n += 1
                    readjusted.append(f"{code}@{res['mismatch']}")
                    last = str(full[-1][DATE_KEY]) if full else None
                else:
                    atomic_write(p, rows_to_csv_text(res["merged_rows"]))
                    appended_total += res["appended"]
                    last = (str(res["merged_rows"][-1][DATE_KEY])
                            if res["merged_rows"] else None)
                if last and (panel_cutoff is None or last > panel_cutoff):
                    panel_cutoff = last
                progressed = (not res["merged"]) or res["appended"] > 0
                _settle_bookkeep(prog, code, expected, progressed, last)
                prog["attempts"].pop(code, None)
                consec_fail = 0
                consec_conn = 0
            except Exception as e:
                ename, emsg = type(e).__name__, str(e)
                if _is_conn_error(ename, emsg):
                    consec_conn += 1
                    failures.append(f"{code}:conn:{ename}")
                    if consec_conn >= CONN_STOP:
                        conn_stopped = True
                        print(f"source-level block suspected ({consec_conn} "
                              f"consecutive connection failures) -- stopping, "
                              f"checkpoint intact, gate retries after throttle")
                        break
                else:
                    consec_fail += 1
                    prog["attempts"][code] = prog["attempts"].get(code, 0) + 1
                    failures.append(f"{code}:{ename}:{emsg[:80]}")
                    if consec_fail >= FUSE_LIMIT:
                        print(f"fuse: {consec_fail} consecutive fetch failures "
                              f"-- stopping, checkpoint intact")
                        break
            if (i + 1) % 50 == 0:
                save_progress(prog)
                print(f"  [{i + 1}/{len(todo)}] appended={appended_total} "
                      f"readjusted={readjusted_n} fails={len(failures)} "
                      f"elapsed={(time.time() - t_start) / 60:.1f}min",
                      flush=True)
            time.sleep(SLEEP_S)

        save_progress(prog)
        quarantine = {c for c, n in prog["attempts"].items() if n >= QUARANTINE_AT}
        settled_valid = _settled_valid(prog.get("settled_no_new"), expected)
        remaining = _todo_for(codes, expected, repull=False,
                              quarantine=quarantine, settled=settled_valid)
        complete = (not conn_stopped and not remaining
                    and not [f for f in failures if ":conn:" not in f]) \
            if not repull else (not conn_stopped and not remaining)
        # bytes derive is the authoritative panel cutoff (max tail across
        # ALL files); the cycle-scope fetch max is only a fallback -- a
        # settle-cycle that fetched only suspended short-tails would else
        # stamp a lagging cutoff and keep the gate spawning forever (r305)
        #
        # r1139: cutoff and coverage MUST come from the same read. They were
        # two separate disk probes taken seconds apart, and during a live
        # refresh the max tail moves between them -- the published face read
        # `cutoff 2026-10-27` beside `dates_tail [[2026-10-28, 4878] ...]`,
        # i.e. the face contradicted itself (smoke 'astock panel states its
        # coverage'). One read, one truth: the cutoff IS the max of the tail
        # histogram the coverage block publishes.
        cov = _panel_coverage_from_bytes()
        tails = cov.get("dates_tail") or []
        cutoff = (tails[0][0] if tails else None) or _panel_cutoff_from_bytes() \
            or panel_cutoff
        st.update({
            "ts": dt.datetime.now().isoformat(timespec="seconds"),
            "mode": ("refresh complete" if complete
                     else "refresh incomplete (checkpoint preserved)"),
            "panel": {"complete": bool(complete), "cutoff": cutoff,
                      "cutoff_is": "max tail across all per/*.csv -- read "
                                   "coverage_pct/coverage_90 before calling "
                                   "the panel current",
                      "coverage_pct": cov["coverage_pct"],
                      "coverage_90": cov["coverage_90"],
                      "coverage_floor_pct": cov.get("floor_pct"),
                      "dates_tail": cov["dates_tail"],
                      "universe_n": len(codes),
                      "per_files": len(_glob.glob(os.path.join(PER_DIR, "*.csv")))},
            "last_refresh": {"todo": len(todo), "fetched": fetched_n,
                             "appended": appended_total,
                             "readjusted": readjusted_n,
                             "readjusted_tail": readjusted[-8:],
                             "failures_tail": failures[-12:],
                             "failures_n": len(failures),
                             "conn_stopped": bool(conn_stopped),
                             "elapsed_min": round((time.time() - t_start) / 60, 1),
                             "vwap_anchor_max": (max(vwap_faces) if vwap_faces
                                                 else None),
                             "repull": bool(repull)},
            "validation": dict(val_tally),
            "quarantined_n": len(quarantine),
            # r1727: a count cannot be acted on -- a quarantined symbol never
            # comes back on its own, so the names are published, not just n.
            "quarantined": sorted(quarantine),
            "settled_n": len(settled_valid),
            "settled": sorted(settled_valid),
        })
        write_status(st)
        print(f"refresh done: todo={len(todo)} fetched={fetched_n} "
              f"appended={appended_total} readjusted={readjusted_n} "
              f"failures={len(failures)} complete={complete} "
              f"quarantined={len(quarantine)} settled={len(settled_valid)} "
              f"cutoff={cutoff}")
        return 0 if complete else 2
    finally:
        _clear_lock()


# -------------------------------------------------------------------- gate

def _lane_owner_id():
    try:
        with io.open(os.path.join(ROOT, "fleet", "machine.json"),
                     "r", encoding="utf-8-sig") as f:
            return str(json.load(f).get("machine_id", ""))
    except Exception:
        return ""


def spawn_detached(arg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
             | subprocess.CREATE_NO_WINDOW)
    with io.open(LOG, "a", encoding="utf-8") as lf:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), arg],
                         stdout=lf, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=flags,
                         close_fds=True)


def _count_per_files(retries=3, delay=1.0):
    """Count per/*.csv, retrying briefly on zero: a running refresh stages
    the per dir by atomic swap, so a gate firing mid-swap reads 0 and must
    not launch a redundant full rebuild (r1047 live: status 5221 vs disk 0)."""
    pat = os.path.join(PER_DIR, "*.csv")
    n = len(_glob.glob(pat))
    for _ in range(retries):
        if n:
            break
        time.sleep(delay)
        n = len(_glob.glob(pat))
    return n


def refresh_stop_kind(path=LOG, tail_bytes=8192):
    """Why did the last detached refresh end?

    -> 'source-block' | 'fuse' | 'finished' | 'finished-incomplete' | 'unknown'

    r2481: a writer that stops ITSELF (connection fuse, exhausted todo) is
    source pressure and keeps the 30-min floor. A writer killed from outside
    -- live 2026-12-05, the 21:35 continuation died with its session job
    object -- leaves no verdict line at all, and that is the only case where
    the floor should collapse.
    """
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - tail_bytes))
            text = fh.read()
    except Exception:
        return "unknown"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "unknown"
    verdicts = [i for i, ln in enumerate(lines) if ln.startswith("refresh done:")]
    live = lines[(verdicts[-1] + 1):] if verdicts else lines

    def _kind(seg):
        body = "\n".join(seg)
        if "source-level block suspected" in body:
            return "source-block"
        if "\nfuse:" in body or body.startswith("fuse:"):
            return "fuse"
        return None

    if live:                       # prints that belong to a run still un-verdicted
        return _kind(live) or "unknown"
    if not verdicts:               # no run has ever finished in this buffer
        return _kind(lines) or "unknown"
    tail_from = (verdicts[-2] + 1) if len(verdicts) >= 2 else 0
    return (_kind(lines[tail_from:verdicts[-1]]) or
            ("finished" if "complete=True" in lines[verdicts[-1]]
             else "finished-incomplete"))


def spawn_throttle_decision(last_attempt, now, lock_alive, self_stopped=False,
                            wall_s=MIN_SPAWN_S, retry_s=MIN_RESPAWN_S):
    """May this gate spawn a refresh now?  -> (allowed, why)

    r2481: the 30-min floor used to be a blind clock -- it counted a spawn
    whose writer was already dead. Live 2026-12-05: the 21:35 continuation
    refresh was killed with its session job object, and the 22:00 gate
    answered "last spawn 21:35:22 (28.0min ago) < 30min -> no-op" while
    nothing at all was writing; at a 10-minute loop that parks the lane for
    three rounds and the 12-04 cross-section stays at 75.2% forever. So the
    floor now asks what ended the last run: a self-stopped writer (fuse)
    keeps the full wall, a killed one only has to clear the window in which
    a newborn child has not written its lock yet.
    """
    if lock_alive:
        return False, "a refresh writer holds the lock"
    if not last_attempt:
        return True, "no prior spawn on record"
    try:
        age = (now - dt.datetime.fromisoformat(last_attempt)).total_seconds()
    except Exception:
        return True, f"unreadable last_spawn_attempt {last_attempt!r}"
    if age >= wall_s:
        return True, (f"last spawn {age / 60:.1f}min ago >= "
                      f"{wall_s // 60}min floor")
    if self_stopped:
        return False, (f"last refresh stopped itself {age / 60:.1f}min ago "
                       f"(source pressure, not a lost writer) < "
                       f"{wall_s // 60}min floor")
    if age >= retry_s:
        return True, (f"previous writer was killed, not self-stopped; the "
                      f"{retry_s}s respawn floor is met ({age:.0f}s ago)")
    return False, (f"last spawn was {age:.0f}s ago, under the {retry_s}s "
                   f"respawn floor for a killed writer")


def _disk_truth_override(complete, panel, per_on_disk):
    """P0 r834-kin guard: gitignored per/*.csv are un-restorable from git,
    so a tracked status face may keep claiming a complete panel that no
    longer exists on disk. Disk face wins."""
    if not complete:
        return False
    claimed = int(panel.get("per_files") or 0)
    return per_on_disk == 0 or per_on_disk < claimed


def _authority_block(takeover):
    """Who owns this lane, who wrote this reading, whether a stand-in is in force.

    r1256: the takeover below was already declared, but only in the top-level
    `takeover{}` shape. The two readers that decide whether a lane's number may
    be trusted (data_lane_freshness, lane_ownership_declaration) read
    `authority.took_over_by`, so a legal, disclosed takeover still surfaced as
    "written by bm-a, not the lane host bm-b" -> verdict `unverifiable` on a
    panel bm-a was building at that very minute (live 2026-11-07). Same cure as
    r1253 on update_repo: the writer publishes the key the readers read.

    r1257: the shape now lives in update_etf_daily.authority_block -- one
    implementation for every writer that declares a stand-in (r1375: a second
    copy of a defect is a second defect).
    """
    from update_etf_daily import authority_block
    return authority_block(takeover, LANE_OWNER, _lane_owner_id())


def gate():
    """S6 step: freshness verdict -> detached spawn (daily-forward face)."""
    st = load_status()
    now = dt.datetime.now()
    owner = _lane_owner_id()
    takeover = None
    if owner != LANE_OWNER:
        ok, why = takeover_decision("--takeover" in sys.argv[1:],
                                    _owner_stale_min(LANE_OWNER),
                                    lane_owner=LANE_OWNER)
        if not ok:
            print(f"no-op: astock_daily lane owned by {LANE_OWNER}, "
                  f"not this machine ({owner or '?'}); takeover refused: {why}")
            return 0
        takeover = {"owner": LANE_OWNER, "by": owner, "reason": why,
                    "ts": now.isoformat(timespec="seconds")}
        print(f"TAKEOVER: declared stale takeover of {LANE_OWNER} lane by "
              f"{owner} -- {why}")
    # the coverage face is a disk-truth statement, so it is refreshed on every
    # gate cycle rather than inherited from whatever the last writer said
    panel = _panel_with_coverage(st.get("panel"),
                                 _panel_coverage_from_bytes())
    complete = bool(panel.get("complete"))
    cutoff = panel.get("cutoff") if complete else None
    per_on_disk = _count_per_files()
    st["per_files_on_disk"] = per_on_disk
    if _disk_truth_override(complete, panel, per_on_disk):
        st["disk_truth_override"] = (
            f"status claims complete panel but per files on disk = "
            f"{per_on_disk} (status {panel.get('per_files')}) -> disk face "
            f"wins, rebuild (P0 r834-kin guard)")
        complete = False
        cutoff = None
    else:
        # a healed panel must not keep reporting an old rebuild verdict
        st.pop("disk_truth_override", None)
    if takeover:
        st["takeover"] = takeover
    else:
        st.pop("takeover", None)
    st["authority"] = _authority_block(takeover)
    needs, reason = stale_gate(cutoff, now,
                               observed_cutoff=panel.get("cutoff"),
                               observed_coverage=panel.get("coverage_pct"))
    if not needs:
        st["ts"] = now.isoformat(timespec="seconds")
        st["mode"] = "no-op: panel fresh"
        st["no_op_reason"] = reason
        st["panel"] = panel
        st.pop("spawn_reason", None)
        st.pop("spawn_mode", None)
        write_status(st)
        print(f"no-op: {reason} -> zero network")
        return 0
    # r2481: lock first, clock second. The 30-min floor is a source-pressure
    # budget, and a writer that is already dead exerts none -- see
    # spawn_throttle_decision() for the live case that made this order wrong.
    _stop = refresh_stop_kind()
    allowed, why = spawn_throttle_decision(
        st.get("last_spawn_attempt"), now, _lock_alive(),
        self_stopped=_stop != "unknown")
    if not allowed and not why.startswith("a refresh writer holds the lock"):
        print(f"throttle: {why} -> no-op")
        return 0
    if not allowed:
        st["ts"] = now.isoformat(timespec="seconds")
        st["mode"] = "refresh in progress (lock alive)"
        st["panel"] = panel
        # the gate just decided the panel lags; saying so here too keeps the
        # freshness line from contradicting the verdict it superseded. An
        # incomplete panel still HAS a cutoff -- reporting "no panel cutoff"
        # while 60% of the names sit four sessions back is the misreading this
        # face exists to prevent (bm-a MSG-20261027-0400).
        st["spawn_reason"] = (
            reason if complete or not panel.get("cutoff") else
            f"refresh in progress: panel incomplete at cutoff "
            f"{panel.get('cutoff')} (coverage {panel.get('coverage_pct')}%, "
            f"90% date {panel.get('coverage_90')})")
        st.pop("no_op_reason", None)
        write_status(st)
        print("refresh already in progress (lock alive) -> no-op")
        return 0
    _clear_lock()  # stale lock from a dead run
    repull = "structural stale" in reason
    st["last_spawn_attempt"] = now.isoformat(timespec="seconds")
    st["mode"] = "spawn: detached refresh"
    st["spawn_reason"] = reason
    st["spawn_mode"] = ("re-pull (all symbols)" if repull else
                        "continuation" if panel.get("cutoff") else "first-pull")
    # symmetric pop: the no-op branch clears spawn_*; a spawn must clear the
    # previous run's freshness line or the status face contradicts itself
    # (r1161: "spawned ... no panel cutoff" sat beside a stale "panel fresh
    # (cutoff 2026-10-23 >= expected 2026-10-23)" from the prior day)
    st.pop("no_op_reason", None)
    write_status(st)
    spawn_detached("refresh-repull" if repull else "refresh")
    print(f"spawned detached refresh: {reason} "
          f"(mode={'re-pull' if repull else 'continuation/first-pull'})")
    return 0


def status_cmd():
    st = load_status()
    print(json.dumps(st, ensure_ascii=False, indent=2)[:3000])
    return 0


# ----------------------------------------------------------------- selftest

def _selftest():
    import tempfile
    now = dt.datetime(2026, 9, 26, 10, 0)   # Saturday: expected bar 09-24
    # calendar gates
    dates = ["2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24"]
    assert expected_latest_bar_date(dt.datetime(2026, 9, 25, 9, 0), dates) == "2026-09-24"
    assert expected_latest_bar_date(dt.datetime(2026, 9, 25, 16, 0), dates) == "2026-09-24"
    exp = expected_latest_bar_date(now, dates)
    assert exp == "2026-09-24", exp
    needs, reason = stale_gate("2026-09-24", now, dates)
    assert not needs, reason
    needs, _ = stale_gate("2026-09-22", now, dates)
    assert needs and "lags" in reason or "lags" in _, _
    # structural-stale fixture must span > STALE_TD trading days (r263 law:
    # fixture periods must clear family thresholds)
    long_dates = [(dt.date(2026, 8, 1) + dt.timedelta(days=k)).isoformat()
                  for k in range(0, 40)]
    long_dates = [d for d in long_dates
                  if dt.date.fromisoformat(d).weekday() < 5]
    needs, reason2 = stale_gate("2026-08-01", dt.datetime(2026, 9, 26, 10, 0),
                               long_dates)
    assert needs and "structural stale" in reason2, reason2
    needs, _ = stale_gate(None, now, dates)
    assert needs and "first pull" in _
    # r1305: the same verdict must not be described as an empty panel when the
    # disk face actually carries 99.9% coverage at the expected bar (the live
    # 10-27 face said "first pull / empty panel" every round).
    needs, r = stale_gate(None, now, dates, observed_cutoff="2026-09-24",
                          observed_coverage=99.9)
    assert needs and "incomplete at cutoff 2026-09-24" in r and "empty panel" not in r, r
    needs, r = stale_gate(None, now, dates)
    assert needs and r == "no panel cutoff (first pull / empty panel)", r
    # r2479: a panel that REACHES the expected bar while a quarter of its names
    # still end the session before is NOT fresh (live 2026-12-04: cutoff 12-04
    # with coverage 74.5% after the continuation refresh was killed at 23:07).
    needs, r = stale_gate("2026-09-24", now, dates, observed_coverage=74.5)
    assert needs and "only 74.5% of names carry it" in r, r
    needs, r = stale_gate("2026-09-24", now, dates,
                          observed_coverage=COVERAGE_FLOOR_PCT - 0.1)
    assert needs and "continuation refresh" in r, r
    # the floor itself must pass, or the guard eats a healthy panel
    needs, r = stale_gate("2026-09-24", now, dates, observed_coverage=99.5)
    assert not needs and "coverage 99.5%" in r, r
    needs, r = stale_gate("2026-09-24", now, dates,
                          observed_coverage=float(COVERAGE_FLOOR_PCT))
    assert not needs, r
    # a caller that passes no coverage keeps the old cutoff-only verdict, but the
    # reason says it never read coverage (silence would read as measured)
    needs, r = stale_gate("2026-09-24", now, dates)
    assert not needs and "UNMEASURED" in r, r
    # r2481: the spawn floor must not count a writer that is already dead
    _now = dt.datetime(2026, 12, 5, 22, 0, 0)
    _ok, _why = spawn_throttle_decision(None, _now, False)
    assert _ok and "no prior" in _why, _why
    _ok, _why = spawn_throttle_decision("2026-12-05T21:35:22", _now, True)
    assert not _ok and "holds the lock" in _why, _why
    # the live case: spawn 24.6min ago, writer KILLED (no verdict line) -> allowed
    _ok, _why = spawn_throttle_decision("2026-12-05T21:35:22", _now, False)
    assert _ok and "killed, not self-stopped" in _why, _why
    # ...but a writer that stopped ITSELF (conn fuse) keeps the full wall
    _ok, _why = spawn_throttle_decision("2026-12-05T21:35:22", _now, False,
                                        self_stopped=True)
    assert not _ok and "stopped itself" in _why, _why
    _ok, _why = spawn_throttle_decision("2026-12-05T21:00:00", _now, False,
                                        self_stopped=True)
    assert _ok and ">= 30min floor" in _why, _why
    # a child that has not yet written its lock is not a licence to twin it
    _ok, _why = spawn_throttle_decision("2026-12-05T21:59:30", _now, False)
    assert not _ok and "respawn floor" in _why, _why
    _ok, _why = spawn_throttle_decision("garbage", _now, False)
    assert _ok and "unreadable" in _why, _why
    # stop-kind classification: the words that separate pressure from a kill
    with tempfile.TemporaryDirectory() as td:
        _lg = os.path.join(td, "r.log")
        cases = [
            ("refresh done: todo=3 fetched=3 complete=False\n", "finished-incomplete"),
            ("refresh done: todo=0 fetched=50 complete=True\n", "finished"),
            ("source-level block suspected (3 consecutive connection failures)"
             " -- stopping\nrefresh done: todo=9 fetched=0 complete=False\n",
             "source-block"),
            ("fuse: 5 consecutive fetch failures -- stopping\n"
             "refresh done: todo=9 fetched=0 complete=False\n", "fuse"),
            ("  [50/5221] appended=49 fails=0 elapsed=1.0min\n", "unknown"),
        ]
        for body, want in cases:
            atomic_write(_lg, body)
            got = refresh_stop_kind(_lg)
            assert got == want, (got, want, body[:40])
        # the marker must be read from THIS run, not inherited from the last one
        atomic_write(_lg, "source-level block suspected (3 consecutive connection"
                          " failures) -- stopping\n"
                          "refresh done: todo=9 fetched=0 complete=False\n"
                          "  [50/5221] appended=50 fails=0 elapsed=1.0min\n")
        assert refresh_stop_kind(_lg) == "unknown", refresh_stop_kind(_lg)
        assert refresh_stop_kind(os.path.join(td, "absent.log")) == "unknown"
    # disk-truth override (P0 r834-kin guard): tracked status claiming a
    # complete panel cannot no-op when the gitignored per/*.csv face is
    # gone / partially deleted -- disk face wins, rebuild spawns
    assert _disk_truth_override(True, {"per_files": 5217}, 0)
    assert _disk_truth_override(True, {"per_files": 5217}, 4000)
    assert _disk_truth_override(True, {}, 0)          # legacy status shape
    assert not _disk_truth_override(True, {"per_files": 5217}, 5217)
    assert not _disk_truth_override(True, {"per_files": 5217}, 5300)
    assert not _disk_truth_override(False, {"per_files": 5217}, 0)
    # r1232: the panel DECLARES cutoff_is = "max tail across all per/*.csv", so a
    # coverage face re-derived from bytes must not sit beside a staler inherited
    # cutoff -- the live 02:33 face read "cutoff 2026-10-27" next to "90% date
    # 2026-10-28" (two clocks in one dict) and smoke caught it.
    _cov = {"n": 100, "coverage_pct": 90.1, "coverage_90": "2026-09-24",
            "cutoff_max": "2026-09-24", "floor_pct": 90, "dates_tail": []}
    _p = _panel_with_coverage({"cutoff": "2026-09-23", "complete": False}, _cov)
    assert _p["cutoff"] == "2026-09-24", _p
    assert _p["cycle_cutoff"] == "2026-09-23", _p
    assert _p["coverage_90"] <= _p["cutoff"], _p
    _p2 = _panel_with_coverage({"cutoff": "2026-09-24", "complete": False}, _cov)
    assert _p2["cutoff"] == "2026-09-24" and "cycle_cutoff" not in _p2, _p2
    _p3 = _panel_with_coverage({"complete": False}, _cov)
    assert _p3["cutoff"] == "2026-09-24", _p3
    # stale-takeover gate (r1101 family): a non-owner may only refresh with an
    # explicit flag AND a silent owner -- either alone is a silent-rot hazard.
    assert takeover_decision(False, 10_000)[0] is False
    assert takeover_decision(True, None)[0] is False
    assert takeover_decision(True, TAKEOVER_STALE_MIN - 1)[0] is False
    _ok, _why = takeover_decision(True, TAKEOVER_STALE_MIN)
    assert _ok is True and "silent" in _why, _why
    assert takeover_decision(False, TAKEOVER_STALE_MIN)[0] is False
    # completeness guard (family S1)
    rows = [{DATE_KEY: "2026-09-24", PRIMARY: 1.0},
            {DATE_KEY: "2026-09-25", PRIMARY: 2.0}]
    kept, dropped = completeness_filter(rows, now=dt.datetime(2026, 9, 25, 9, 0))
    assert len(kept) == 1 and dropped == 1
    kept, dropped = completeness_filter(rows, now=dt.datetime(2026, 9, 25, 15, 31))
    assert len(kept) == 2 and dropped == 0
    # market derivation + skip buckets
    assert market_of("600519") == "sh"
    assert market_of("688111") == "sh"
    assert market_of("000001") == "sz"
    assert market_of("300750") == "sz"
    assert market_of("301111") == "sz"
    assert market_of("200002") is None      # sz B-share skipped
    assert market_of("900901") is None       # sh B-share skipped
    assert market_of("920000") is None       # bj-nt skipped
    assert market_of("830001") is None
    assert market_of("430001") is None
    assert market_of("12345") is None       # malformed
    # validate: OHLC sanity
    good = [{DATE_KEY: "2026-09-24", "open": 10.0, "high": 11.0, "low": 9.5,
             "close": 10.5, "volume": 100.0, "amount": 1050.0,
             "outstanding_share": 1e9, "turnover": 1e-7}]
    assert validate_rows(good) is None
    bad = [dict(good[0], high=9.0)]        # high < close
    assert validate_rows(bad) is not None
    bad = [dict(good[0], volume=-1.0)]
    assert validate_rows(bad) is not None
    # r1044: source encodings tolerated, counts surfaced (never silent)
    susp = [dict(good[0], open=0.0, high=0.0, low=0.0, volume=0.0,
                 amount=0.0)]
    vs = {}
    assert validate_rows(susp, vs) is None and vs["suspended_rows"] == 1
    frac = [dict(good[0], open=10.6, low=10.6, close=10.5)]   # 0.95% overshoot
    vs = {}
    assert validate_rows(frac, vs) is None and vs["bracket_tolerated_rows"] == 1
    wild = [dict(good[0], low=20.0, close=10.5)]   # 90% overshoot -> defect
    vs = {}
    assert validate_rows(wild, vs) is not None and vs["defect_rows"] == 1
    # vwap anchor (r262 unit-anchor diagnostic)
    assert abs(vwap_anchor(good) - abs(1050.0 / 100.0 - 10.5) / 10.5) < 1e-12
    assert vwap_anchor([dict(good[0], volume=0.0, amount=0.0)]) is None
    # merge: append-only
    local = [{DATE_KEY: "2026-09-23", PRIMARY: 10.0},
             {DATE_KEY: "2026-09-24", PRIMARY: 11.0}]
    src = [{DATE_KEY: "2026-09-24", PRIMARY: 11.0},
           {DATE_KEY: "2026-09-25", PRIMARY: 12.0}]
    res = merge_incremental(local, src)
    assert res["merged"] and res["appended"] == 1 and res["overlap"] == 1
    # merge: qfq rewrite -> mismatch -> caller readjust path
    src2 = [{DATE_KEY: "2026-09-24", PRIMARY: 10.95},   # dividend shift
            {DATE_KEY: "2026-09-25", PRIMARY: 12.0}]
    res2 = merge_incremental(local, src2)
    assert (not res2["merged"]) and res2["mismatch"] == "2026-09-24"
    # csv roundtrip + written-face tolerance
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "000001.csv")
        atomic_write(p, rows_to_csv_text(src))
        back = read_local_csv(p)
        assert [r[DATE_KEY] for r in back] == ["2026-09-24", "2026-09-25"]
        assert abs(back[0][PRIMARY] - 11.0) < 1e-12
    # panel cutoff from bytes (family defect-1 fixture shape, isolated dir:
    # the roundtrip file above carries 09-25 and must not pollute the max)
    with tempfile.TemporaryDirectory() as td:
        atomic_write(os.path.join(td, "600519.csv"),
                     rows_to_csv_text([{DATE_KEY: "2026-09-20", PRIMARY: 1.0},
                                       {DATE_KEY: "2026-09-24", PRIMARY: 2.0}]))
        atomic_write(os.path.join(td, "000002.csv"),
                     rows_to_csv_text([{DATE_KEY: "2026-09-22", PRIMARY: 3.0}]))
        atomic_write(os.path.join(td, "badtail.csv"), "date,close\njunk\n")
        atomic_write(os.path.join(td, "headeronly.csv"), "date,close\n")
        io.open(os.path.join(td, "_progress.json"), "w",
                encoding="utf-8").write("{}")
        assert _panel_cutoff_from_bytes(td) == "2026-09-24"
        # E102: the cutoff is a MAX, so it must never be read as coverage --
        # two names, one at the max tail, is a 50%-covered panel wearing a
        # current-looking date.
        cov = _panel_coverage_from_bytes(td)
        assert cov["n"] == 2, cov
        assert cov["coverage_pct"] == 50.0, cov
        assert cov["coverage_90"] == "2026-09-22", cov
        assert cov["coverage_90"] != _panel_cutoff_from_bytes(td), \
            "on a mixed panel the 90% date must not equal the max date"
        atomic_write(os.path.join(td, "600000.csv"),
                     rows_to_csv_text([{DATE_KEY: "2026-09-24", PRIMARY: 5.0}]))
        cov2 = _panel_coverage_from_bytes(td)
        assert cov2["n"] == 3 and cov2["coverage_pct"] == 66.7, cov2
        assert cov2["coverage_90"] == "2026-09-22", cov2
        # r1139: the published cutoff IS the max of the histogram the coverage
        # block prints -- if those two disagree the face contradicts itself
        # (live case: cutoff 2026-10-27 beside dates_tail [[2026-10-28, 4878]]).
        for _cov in (cov, cov2):
            assert _cov["dates_tail"][0][0] == _panel_cutoff_from_bytes(td), \
                "cutoff must be the histogram's own max tail"
        assert _local_last_date("nonexistent") is None
    with tempfile.TemporaryDirectory() as td:
        # an empty panel states nothing rather than claiming 0%
        cov0 = _panel_coverage_from_bytes(td)
        assert cov0["n"] == 0 and cov0["coverage_pct"] is None \
            and cov0["coverage_90"] is None, cov0
    # panel face builder: inheritance must not preserve a coverage-less panel
    # (r1173 -- a run started by an older build wrote a panel without the
    # coverage keys and every later merge republished that blind face)
    _covp = {"n": 3, "coverage_pct": 66.7, "coverage_90": "2026-09-22",
             "floor_pct": 90, "dates_tail": [["2026-09-24", 2]]}
    blind = _panel_with_coverage({"complete": False, "cutoff": "2026-09-24",
                                  "per_files": 3}, _covp, complete=False)
    assert blind["coverage_pct"] == 66.7 and blind["coverage_90"] == "2026-09-22", blind
    assert blind["dates_tail"] == [["2026-09-24", 2]], blind
    assert blind["complete"] is False and blind["cutoff"] == "2026-09-24", blind
    # stale coverage is replaced by the disk truth, not merged over it
    stale = _panel_with_coverage({"coverage_pct": 10.0, "coverage_90": "2026-09-01"},
                                 _covp)
    assert stale["coverage_pct"] == 66.7 and stale["coverage_90"] == "2026-09-22", stale
    # an unreadable panel makes no coverage claim and keeps what it had
    empty = _panel_with_coverage({"per_files": 0},
                                 {"n": 0, "coverage_pct": None,
                                  "coverage_90": None, "dates_tail": []})
    assert "coverage_pct" not in empty and empty["per_files"] == 0, empty
    assert _panel_with_coverage({"coverage_pct": 50.0},
                                {"n": 0, "coverage_pct": None})["coverage_pct"] == 50.0
    # todo: file-derived continuation
    with tempfile.TemporaryDirectory() as td:
        global PER_DIR
        orig = PER_DIR
        PER_DIR = td
        try:
            atomic_write(os.path.join(td, "600519.csv"),
                         rows_to_csv_text([{DATE_KEY: "2026-09-24", PRIMARY: 1.0}]))
            atomic_write(os.path.join(td, "000001.csv"),
                         rows_to_csv_text([{DATE_KEY: "2026-09-22", PRIMARY: 1.0}]))
            todo = _todo_for(["600519", "000001", "300750"], "2026-09-24")
            assert todo == ["000001", "300750"], todo
            todo = _todo_for(["600519", "000001"], "2026-09-24",
                             quarantine={"000001"})
            assert todo == [], todo
            todo = _todo_for(["600519", "000001"], "2026-09-24", repull=True)
            assert todo == ["600519", "000001"]
            todo = _todo_for(["600519"], None)
            assert todo == ["600519"]
            # swap-window guard (r1047): a zero read retries instead of
            # declaring the panel missing on a healthy disk face
            assert _count_per_files(retries=2, delay=0) == 2
            # settled face (r305 law): excluded from continuation, INCLUDED
            # in repull; settle only valid at the SAME expected cutoff
            todo = _todo_for(["600519", "000001", "300750"], "2026-09-24",
                             settled={"000001"})
            assert todo == ["300750"], todo
            todo = _todo_for(["600519", "000001"], "2026-09-24", repull=True,
                             settled={"000001"})
            assert todo == ["600519", "000001"], todo
            sv = _settled_valid({"000001": {"exp": "2026-09-24", "n": 3},
                                 "000002": {"exp": "2026-09-24", "n": 2},
                                 "600519": {"exp": "2026-09-23", "n": 9}},
                                "2026-09-24")
            assert sv == {"000001"}, sv
            # settle bookkeeping: no-progress lags count; progress/caught-up
            # pops; new expected cutoff restarts the count (resume re-arms)
            prog = {"attempts": {}}
            _settle_bookkeep(prog, "000019", "2026-09-24", False, "2026-09-03")
            _settle_bookkeep(prog, "000019", "2026-09-24", False, "2026-09-03")
            _settle_bookkeep(prog, "000019", "2026-09-24", False, "2026-09-03")
            assert prog["settled_no_new"]["000019"] == {"exp": "2026-09-24",
                                                       "n": 3}
            _settle_bookkeep(prog, "000019", "2026-09-28", False, "2026-09-03")
            assert prog["settled_no_new"]["000019"] == {"exp": "2026-09-28",
                                                       "n": 1}
            _settle_bookkeep(prog, "000019", "2026-09-28", True, "2026-09-28")
            assert "000019" not in prog["settled_no_new"]
            _settle_bookkeep(prog, "300750", "2026-09-28", False, "2026-09-27")
            assert prog["settled_no_new"]["300750"]["n"] == 1
        finally:
            PER_DIR = orig
    # progress roundtrip
    with tempfile.TemporaryDirectory() as td:
        global PROGRESS
        orig = PROGRESS
        PROGRESS = os.path.join(td, "_progress.json")
        try:
            save_progress({"attempts": {"300750": 2}})
            assert load_progress() == {"attempts": {"300750": 2}}
            # settled_no_new survives the load whitelist (r305 settle law)
            save_progress({"attempts": {"300750": 2},
                           "settled_no_new": {"000019": {"exp": "2026-09-24",
                                                         "n": 3}}})
            assert load_progress()["settled_no_new"] == {
                "000019": {"exp": "2026-09-24", "n": 3}}
        finally:
            PROGRESS = orig
    # r1256: a declared takeover must be published in the shape the authority
    # readers read, otherwise a legal stand-in still reads as a foreign writer.
    ab = _authority_block({"owner": LANE_OWNER, "by": "bm-a",
                           "reason": "owner silent", "ts": "2026-11-07T10:36:24"})
    assert ab["lane_owner"] == LANE_OWNER and ab["declared_takeover"] is True, ab
    assert ab["took_over_by"] == "bm-a" and ab["took_over_at"] == "2026-11-07T10:36:24", ab
    assert ab["data_face_machine"] == _lane_owner_id(), ab
    ab0 = _authority_block(None)
    assert ab0["declared_takeover"] is False and ab0["took_over_by"] is None, ab0
    print("selftest: all guard cases PASS")
    return 0


def main(argv):
    # --takeover is a flag, not a subcommand (r1276: passing it used to fall
    # through to "unknown subcommand: --takeover", so the stale-takeover gate was
    # unreachable from the CLI even though gate() already honoured the flag).
    words = [a for a in argv[1:] if not a.startswith("--")]
    cmd = words[0] if words else "gate"
    if cmd == "gate":
        return gate()
    if cmd == "refresh":
        limit = words[1] if len(words) > 1 else None
        return refresh(limit=limit)
    if cmd == "refresh-repull":
        return refresh(limit=None, repull=True)
    if cmd == "status":
        return status_cmd()
    if cmd == "selftest":
        return _selftest()
    print(f"unknown subcommand: {cmd} (gate|refresh|status|selftest) "
          f"[--takeover is a flag, not a subcommand]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
