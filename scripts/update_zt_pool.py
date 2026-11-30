"""ZT-pool daily snapshot collector gate (O-20261001-2103 R2 data face,
bm-a lane, S5-01 GO landing; OSS harvest ledger section-7 pointer).

Pure data engineering: zero IC, zero engine runs, ledger N untouched.
Source = akshare EM zt-pool family (probe-verified locally, akshare
1.18.96, vibe-probe-20261008.json + OSS_HARVEST_LEDGER.md L130):
  zt    = stock_zt_pool_em       (涨停股池, carries 连板数 ladder)
  zbgc  = stock_zt_pool_zbgc_em  (炸板股池, 分歧轴)
  dtgc  = stock_zt_pool_dtgc_em  (跌停股池, 亏钱效应轴)
  strong= stock_zt_pool_strong_em(强势股池)
Each endpoint is fetched per-trading-day (single call, day-slice API).

Panel layout (forward-accrual, minute_feed family law):
  data/zt_pool/<key>.parquet        -- all days concatenated, 日期 col first
  data/zt_pool/collected_days.json  -- per-endpoint day ledger (the
                                       completeness face: a zero-row day is
                                       ledgered without parquet rows)

Guards (bigmoney-data-gate-wiring contract):
  - 15:30 no-op window is TRANSITIVE via the trading calendar: only days
    whose bar has LANDED in data/daily (update_daily, post-close only)
    are collectable -- bar-未落禁拉 in its purest form, stricter than a
    wall-clock 15:30 check (sina-late bar defers this gate a few hours,
    self-healing, update_lhb documented caveat same law).
  - forward accrual: FIRST_DATE clamp -- no history backfill from the
    gate (store backfill stays a GM-lane decision, lhb store-absent law);
    T-67 §2 freeze law: forward history >= 12 months before any prereg.
  - overlap row-level check: before appending, the latest collected day
    per endpoint is re-fetched and compared (code set + 涨跌幅 row-wise,
    NaN==NaN); mismatch = source restated -> write NOTHING, exit 3.
    No late-disclosure superset acceptance here (unlike LHB r280): pool
    day-slices are final at close; benign-completion amendment = a later
    round with evidence, not a silent accept.
  - conn-fuse: 3 consecutive connection-level failures abort the pass
    (per-day writes already landed stay; next pass resumes from ledger).
  - 30-min min-attempt throttle, attempt recorded BEFORE network (r18).
  - lane guard (R31): bm-a only; other machines stdout-only honest no-op,
    zero shared-state writes (R65).
  - shape gate: invariant columns per endpoint checked on every fetch;
    missing = blocked flag + exit 3 awaiting manual ruling (ths precedent).
  - atomic writes: .tmp + os.replace everywhere; 代码 row-shell defense
    (R58): rows with empty code never land.

Exit codes: 0 = normal/no-op; 2 = source fail / conn-fuse abort;
3 = overlap mismatch (source restated, local untouched) or shape drift
(blocked, awaiting manual ruling). Never masked, never re-mapped.
"""
import json
import os
import sys
import time

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_DIR = os.path.join(ROOT, "data", "zt_pool")
LEDGER = os.path.join(PANEL_DIR, "collected_days.json")
STATUS = os.path.join(ROOT, "results", "zt_pool_update_status.json")
sys.path.insert(0, ROOT)
from config.lane_io import write_lane, lane_host# noqa: E402 -- after ROOT pin
DAILY_DIR = os.path.join(ROOT, "data", "daily")
CORE_CALENDAR_FILE = os.path.join(DAILY_DIR, "510300.csv")

LANE_OWNER = lane_host("update_zt_pool", "bm-a")           # R31 lane-ownership precedent (claim line)
TOL = 1e-6
MIN_ATTEMPT_INTERVAL = 30 * 60   # min seconds between network attempts
CONN_FUSE = 3                    # consecutive connection failures -> abort
RATE_SLEEP = 2.5                 # seconds between source calls (citizenship)
FIRST_DATE = "2026-10-08"        # forward-accrual start (no gate backfill)

# key -> (akshare fn name, invariant columns that must exist every fetch)
ENDPOINTS = {
    "zt":     ("stock_zt_pool_em",        ["代码", "名称", "涨跌幅", "连板数"]),
    "zbgc":   ("stock_zt_pool_zbgc_em",  ["代码", "名称", "涨跌幅"]),
    "dtgc":   ("stock_zt_pool_dtgc_em",   ["代码", "名称", "涨跌幅"]),
    "strong": ("stock_zt_pool_strong_em", ["代码", "名称", "涨跌幅"]),
}
NUM_COMPARE_COL = "涨跌幅"       # row-level overlap comparison column
_TAKEOVER = None                 # declared stand-in for this run (save_status)


def save_status(payload):
    payload["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    # r1257: publish the authority block in the shape the readers read
    # (data_lane_freshness / lane_ownership_declaration look at
    # `authority.took_over_by`). Every write point goes through here, so the
    # no-op/throttle branches carry it too -- r1253's second bug was a fresh
    # branch that never rewrote the keys a stale branch had already set.
    if not isinstance(payload.get("authority"), dict):
        try:
            from update_etf_daily import authority_block
            payload["authority"] = authority_block(
                _TAKEOVER or payload.get("takeover"), LANE_OWNER,
                _lane_owner_id())
        except Exception as ex:            # never break the run for a label
            print(f"WARN: authority block unavailable "
                  f"({type(ex).__name__}: {str(ex)[:60]})", file=sys.stderr,
                  flush=True)
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    tmp = STATUS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    os.replace(tmp, STATUS)
    # own-machine lane mirror, fail-soft never breaks the run
    write_lane("zt_pool_update_status", payload)


def load_status():
    if os.path.exists(STATUS):
        try:
            with open(STATUS, encoding="utf-8") as f:
                return json.load(f)
        except Exception as ex:
            print(f"WARN: zt_pool status unreadable "
                  f"({type(ex).__name__}: {str(ex)[:80]}); "
                  "starting from empty status", file=sys.stderr, flush=True)
    return {}


def _lane_owner_id():
    try:
        with open(os.path.join(ROOT, "fleet", "machine.json"),
                  encoding="utf-8-sig") as f:
            return str(json.load(f).get("machine_id", ""))
    except Exception:
        return ""


# ---------------------------------------------------------------- calendar
_DATES_CACHE = "unset"


def trading_dates_from(official_days, expected, fallback_days):
    """The collectable day list, decided by the OFFICIAL calendar (r1279).

    Pure function so the rule can be pinned offline. `fallback_days` (the local
    bar copy) is only used when the official calendar is unavailable. Until
    r1279 the local bar copy WAS the window, so a machine whose own bars were
    stale computed "panel covers all bar-landed trading days" forever and the
    panel rotted one session at a time while every round printed an honest
    no-op -- the gate was measuring its own input (E136/E138 class)."""
    if official_days and expected:
        return [d for d in official_days if d <= expected]
    return list(fallback_days or [])


def _fallback_dates():
    """Local-bar calendar: the old rule, used only when the official calendar
    file is missing (a fresh node with no calendar yet)."""
    path = CORE_CALENDAR_FILE
    if not os.path.exists(path):
        import glob as _glob
        cands = sorted(_glob.glob(os.path.join(DAILY_DIR, "*.csv")))
        path = cands[0] if cands else None
    dates = None
    if path:
        try:
            df = pd.read_csv(path, usecols=[0])
            ds = pd.to_datetime(df[df.columns[0]], errors="coerce")
            ds = sorted(ds.dropna().dt.normalize().unique())
            if len(ds):
                dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in ds]
        except Exception:
            dates = None
    if dates is None:
        # weekday approximation (old lhb behavior: harmless direction,
        # only extra throttled attempts on holidays)
        d0 = pd.Timestamp("2026-09-01")
        dates = [d.strftime("%Y-%m-%d") for d in
                pd.date_range(d0, pd.Timestamp.now().normalize())
                if d.weekday() < 5]
    return dates


def _load_trading_dates():
    """SSE sessions up to the last day whose bar must exist by now (r1279).

    The boundary comes from exchange_calendar_audit -- the independent official
    calendar update_daily itself trusts -- never from this machine's own bar
    copy (see trading_dates_from)."""
    global _DATES_CACHE
    if _DATES_CACHE != "unset":
        return _DATES_CACHE
    official, expected = [], None
    try:
        import sys as _sys
        _here = os.path.dirname(os.path.abspath(__file__))
        if _here not in _sys.path:
            _sys.path.insert(0, _here)
        from exchange_calendar_audit import load_calendar, expected_last_day
        official = load_calendar()
        expected, _past = expected_last_day(
            official, pd.Timestamp.now().to_pydatetime())
    except Exception as ex:                                    # noqa: BLE001
        print("WARN: official calendar unavailable (%s: %s) -- falling back "
              "to the local bar copy" % (type(ex).__name__, str(ex)[:60]),
              file=sys.stderr, flush=True)
    dates = trading_dates_from(official, expected, _fallback_dates())
    if not dates:
        dates = _fallback_dates()
    _DATES_CACHE = dates
    return dates


def missing_days(collected, calendar):
    """Sorted collectable days for one endpoint: calendar days at/after
    FIRST_DATE that are beyond the latest collected day (fresh panel =
    every forward day missing). Bounded by the latest bar-landed
    calendar day. Pure function."""
    last = collected[-1] if collected else None
    return [d for d in calendar
            if d >= FIRST_DATE and (last is None or d > last)]


# ------------------------------------------------------------------ ledger
def load_ledger():
    if os.path.exists(LEDGER):
        try:
            with open(LEDGER, encoding="utf-8") as f:
                d = json.load(f)
            return {k: sorted(v) for k, v in d.items()
                    if k in ENDPOINTS and isinstance(v, list)}
        except Exception as ex:
            print(f"WARN: day ledger unreadable ({ex}); refusing to "
                  "collect (fail-closed, manual ruling)", file=sys.stderr,
                  flush=True)
            return None
    return {k: [] for k in ENDPOINTS}


def rows_face(ledger):
    """Per-face: the newest day that actually holds rows, and the days the
    exchange was asked about and answered with nothing.

    The day ledger says "asked"; the parquet says "holds". They are two
    different calibers and the panel's `cutoff` has always meant the first one
    -- so `dtgc` printed `cutoff 2026-11-11` while its rows stopped at 11-09,
    and every reader downstream (freshness boards, the CEO one-pager, the
    `kill_day` reading) had to rediscover the gap by itself and had no way to
    tell "no limit-down that day" from "nobody collected it".  Derived from the
    two files on disk, so there is no third account to drift.
    """
    out = {}
    for key in ENDPOINTS:
        days = set()
        path = os.path.join(PANEL_DIR, f"{key}.parquet")
        if os.path.exists(path):
            try:
                df = pd.read_parquet(path)
                if "日期" in getattr(df, "columns", []):
                    days = {str(v)[:10] for v in df["日期"]}
            except Exception as ex:                      # noqa: BLE001
                print(f"WARN: {key} panel unreadable for rows face "
                      f"({type(ex).__name__}: {str(ex)[:60]})",
                      file=sys.stderr, flush=True)
                days = set()
        asked = list(ledger.get(key) or [])
        empty = [d for d in asked if d not in days]
        out[key] = {
            "rows_cutoff": (max(days) if days else None),
            "asked_through": (asked[-1] if asked else None),
            "empty_days": empty[-5:],
            "empty_days_count": len(empty),
        }
    return out


def _atomic_json_write(obj, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def atomic_parquet_write(df, path):
    tmp = path + ".tmp"
    df.to_parquet(tmp, index=False)
    back = pd.read_parquet(tmp)
    if len(back) != len(df):
        raise RuntimeError(f"atomic write verify failed for {path}: "
                           f"wrote {len(df)} rows, tmp holds {len(back)}")
    os.replace(tmp, path)


def append_day(key, date, df_day):
    """Append one day's rows to the endpoint panel; dedupe by (日期,代码);
    zero-row day = panel untouched (ledgered upstream). Atomic."""
    path = os.path.join(PANEL_DIR, f"{key}.parquet")
    if df_day is None or len(df_day) == 0:
        return 0
    rows = df_day.copy()
    rows.insert(0, "日期", date)
    rows["代码"] = rows["代码"].astype(str)
    if os.path.exists(path):
        old = pd.read_parquet(path)
        old["代码"] = old["代码"].astype(str)
        rows = pd.concat([old, rows], ignore_index=True)
        rows = rows.drop_duplicates(subset=["日期", "代码"], keep="first")
    os.makedirs(PANEL_DIR, exist_ok=True)
    atomic_parquet_write(rows, path)
    return len(rows)


def _nan_sk(v):
    nan = v != v
    return (bool(nan), 0.0 if nan else float(v))


def day_rows_match(old_day, new_day):
    """Row-level overlap verdict for one collected day: same code
    multiset with per-code 涨跌幅 lists equal (NaN==NaN), order-free
    (source may shuffle row order between calls). Pure addition /
    removal / mutation -> False (keep blocking)."""
    if len(old_day) == 0 or len(new_day) == 0:
        return len(old_day) == len(new_day)

    def _keyed(frame):
        codes = frame["代码"].astype(str).tolist()
        vals = pd.to_numeric(frame[NUM_COMPARE_COL],
                             errors="coerce").tolist()
        keyed = {}
        for c, v in zip(codes, vals):
            keyed.setdefault(c, []).append(v)
        return keyed

    om, nm = _keyed(old_day), _keyed(new_day)
    if set(om) != set(nm):
        return False
    for c in sorted(om):
        if len(om[c]) != len(nm[c]):
            return False
        for a, b in zip(sorted(om[c], key=_nan_sk),
                        sorted(nm[c], key=_nan_sk)):
            an, bn = a != a, b != b
            if an != bn:
                return False
            if not an and abs(a - b) > max(TOL, abs(a) * 1e-9):
                return False
    return True


def reference_rows_consistent(df):
    """Is this pull usable as an overlap reference?  -> (ok, dup_rows, dup_codes)

    EM intermittently answers with the right row count but repeats codes inside one
    reply. Live 2026-12-01, three pulls of 2026-11-27: 417 rows / 332 unique codes
    (85 rows repeated a code, and the repeats carried a *different* 涨跌幅), then
    417/417 clean, then 417/273. The gate read the garbled reply as "the source
    restated 11-27" and refused every endpoint on every run -- so the panel could
    never advance to 11-30, which the source was serving cleanly (226 rows / 226
    codes) the whole time. A reply that contradicts itself says nothing about the
    panel: retry it, and if it stays garbled report a SOURCE failure (exit 2) --
    never a restatement (exit 3), which is reserved for a reply that is internally
    sound and still disagrees with what we stored.
    """
    if df is None or len(df) == 0:
        return True, 0, 0
    codes = df["代码"].astype(str)
    dup = codes.duplicated(keep=False)
    n_dup_rows = int(dup.sum())
    if not n_dup_rows:
        return True, 0, 0
    return False, n_dup_rows, int(codes[dup].nunique())


def day_rows_diff(old_day, new_day):
    """Name what a blocked day actually disagreed about (counts, not a verdict)."""
    if len(old_day) == 0 or len(new_day) == 0:
        return {"only_local": int(len(old_day)), "only_source": int(len(new_day)),
                "membership_same": False}
    oc = set(old_day["代码"].astype(str))
    nc = set(new_day["代码"].astype(str))
    return {"only_local": len(oc - nc), "only_source": len(nc - oc),
            "membership_same": bool(oc == nc)}


def fetch_day(ak_fn, date_compact, invariant_cols):
    """One source call. Returns (df, shape_ok). Connection-level
    exceptions propagate to the caller's fuse; shape drift -> shape_ok
    False (blocked path, never masked)."""
    df = ak_fn(date=date_compact)
    if df is None:
        df = pd.DataFrame()
    if len(df):
        missing = [c for c in invariant_cols if c not in df.columns]
        if missing:
            return df, False
        # R58 row-shell defense: empty/NaN codes never land
        df = df[df["代码"].notna() & (df["代码"].astype(str).str.strip() != "")]
    return df, True


def main():
    t0 = time.time()
    owner = _lane_owner_id()
    takeover = None
    if owner != LANE_OWNER:
        # R31 lane guard + R65 zero-shared-state law: stdout-only no-op,
        # except a DECLARED stale takeover (r1101): explicit --takeover AND
        # an owner heartbeat >= TAKEOVER_STALE_MIN stale -- reuse the pure
        # decision from update_etf_daily, never a second implementation.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from update_etf_daily import (TAKEOVER_STALE_MIN, _owner_stale_min,
                                      takeover_decision)
        ok, why = takeover_decision("--takeover" in sys.argv[1:],
                                    _owner_stale_min(LANE_OWNER),
                                    lane_owner=LANE_OWNER)
        if not ok:
            print(f"no-op: zt_pool lane owned by {LANE_OWNER}, "
                  f"not this machine ({owner or '?'}); takeover refused: "
                  f"{why}", flush=True)
            return 0
        takeover = {"owner": LANE_OWNER, "by": owner, "reason": why,
                    "ts": pd.Timestamp.now().isoformat()}
        globals()["_TAKEOVER"] = takeover
        print(f"TAKEOVER: declared stale takeover of {LANE_OWNER} zt_pool "
              f"lane by {owner} -- {why}", flush=True)

    st = load_status()
    if st.get("blocked"):
        print(f"blocked: {st.get('block_reason', 'shape drift')} "
              "(exit 3, awaiting manual ruling)", flush=True)
        return 3

    ledger = load_ledger()
    if ledger is None:
        print("day ledger unreadable -> fail-closed exit 2", flush=True)
        return 2
    calendar = _load_trading_dates()
    todo = {k: missing_days(ledger[k], calendar) for k in ENDPOINTS}
    n_missing = sum(len(v) for v in todo.values())
    if n_missing == 0:
        cutoffs = {k: (ledger[k][-1] if ledger[k] else None)
                   for k in ENDPOINTS}
        rows = rows_face(ledger)
        save_status({"cutoffs": cutoffs, "new_rows": 0,
                     "row_cutoffs": {k: v["rows_cutoff"]
                                     for k, v in rows.items()},
                     "empty_days": {k: v["empty_days"]
                                    for k, v in rows.items()
                                    if v["empty_days"]},
                     "verdict":
                     "no-op: panel covers all bar-landed trading days",
                     "last_attempt": st.get("last_attempt")})
        lag = {k: v["rows_cutoff"] for k, v in rows.items()
               if v["rows_cutoff"] != cutoffs.get(k)}
        if lag:
            print(f"no-op: panel covers all bar-landed trading days; rows "
                  f"trail the ledger {lag} (days asked and empty, not "
                  "missing)", flush=True)
        else:
            print("no-op: panel covers all bar-landed trading days",
                  flush=True)
        return 0

    now = pd.Timestamp.now()
    last_attempt = st.get("last_attempt")
    if isinstance(last_attempt, str):
        try:
            last_attempt = pd.Timestamp(last_attempt)
        except Exception:
            last_attempt = None
    if (last_attempt is not None
            and (now - last_attempt).total_seconds() < MIN_ATTEMPT_INTERVAL):
        save_status({"verdict": f"no-op: <{MIN_ATTEMPT_INTERVAL // 60}min "
                                "since last attempt (min-interval guard)",
                     "last_attempt": st.get("last_attempt"),
                     "pending_days": n_missing})
        print(f"throttle: last attempt {last_attempt} < 30min -> no-op "
              f"({n_missing} days pending)", flush=True)
        return 0

    # record the attempt BEFORE the network: crash mid-fetch still
    # throttles the next round (r18 law)
    save_status({"verdict": "fetching", "pending_days": n_missing,
                 "last_attempt": now.isoformat(timespec="seconds")})

    # r806 bounded-fetch jacket: requests has no default timeout
    import requests as _rq
    _rq_request_orig = _rq.Session.request

    def _jacket_request(self, *args, **kwargs):
        kwargs.setdefault("timeout", 45)
        return _rq_request_orig(self, *args, **kwargs)

    _rq.Session.request = _jacket_request

    import akshare as ak

    # ---- overlap check: latest collected day per endpoint (1 call each)
    for key, (fn_name, inv) in ENDPOINTS.items():
        if not ledger[key]:
            continue
        day = ledger[key][-1]
        try:
            df_ref, shape_ok = fetch_day(getattr(ak, fn_name),
                                         day.replace("-", ""), inv)
        except Exception as ex:
            save_status({"verdict": f"overlap refetch fail "
                                     f"{type(ex).__name__}: {str(ex)[:100]}",
                         "last_attempt": now.isoformat(timespec="seconds")})
            print(f"OVERLAP REFETCH FAIL {key} {day} "
                  f"{type(ex).__name__}: {str(ex)[:100]}", flush=True)
            return 2
        if not shape_ok:
            save_status({"blocked": True, "block_reason":
                         f"shape drift on {key} refetch (invariant col "
                         f"missing: {inv})", "last_attempt":
                         now.isoformat(timespec="seconds")})
            print(f"SHAPE DRIFT {key} ({fn_name}) invariant cols missing "
                  "-- blocked, exit 3", flush=True)
            return 3
        # a self-contradicting reply is not evidence about the panel (r2349):
        # retry it twice, then call it a source failure instead of a restatement
        ref_ok, ref_dup, ref_dup_codes = reference_rows_consistent(df_ref)
        ref_tries = 1
        while not ref_ok and ref_tries < 3:
            time.sleep(2.5)
            try:
                df_ref, shape_ok = fetch_day(getattr(ak, fn_name),
                                             day.replace("-", ""), inv)
            except Exception:                                  # noqa: BLE001
                break
            ref_tries += 1
            if not shape_ok:
                break
            ref_ok, ref_dup, ref_dup_codes = reference_rows_consistent(df_ref)
        if not ref_ok:
            save_status({"verdict": f"overlap reference garbled {key} {day}: "
                                     f"{ref_dup} row(s) repeat a code inside one "
                                     "reply (source failure, panel untouched)",
                         "last_attempt": now.isoformat(timespec="seconds")})
            print(f"OVERLAP REFERENCE GARBLED {key} {day}: {ref_dup} of "
                  f"{len(df_ref)} row(s) repeat one of {ref_dup_codes} code(s) "
                  f"after {ref_tries} pull(s) -- source failure, panel "
                  "untouched, exit 2", flush=True)
            return 2
        path = os.path.join(PANEL_DIR, f"{key}.parquet")
        if os.path.exists(path):
            old = pd.read_parquet(path)
            old_day = old[old["日期"] == day] if "日期" in old.columns \
                else old.iloc[0:0]
            if not day_rows_match(old_day, df_ref):
                _d = day_rows_diff(old_day, df_ref)
                save_status({"verdict": "overlap_mismatch: source restated "
                                         f"{key} {day}, local untouched",
                             "overlap_detail": {"key": key, "day": day, **_d},
                             "last_attempt":
                             now.isoformat(timespec="seconds")})
                print(f"OVERLAP MISMATCH {key} {day} - kept local, no write "
                      f"(only_local={_d['only_local']} "
                      f"only_source={_d['only_source']}"
                      + ("; same codes, values restated"
                         if _d["membership_same"] else "") + ")", flush=True)
                return 3

    # ---- collect missing days (per-day checkpoint: each landed day
    #      persists in panel+ledger before the next call)
    fuse = 0
    total_new = 0
    for key, (fn_name, inv) in ENDPOINTS.items():
        ak_fn = getattr(ak, fn_name)
        for day in todo[key]:
            try:
                df_day, shape_ok = fetch_day(ak_fn, day.replace("-", ""), inv)
            except Exception as ex:
                fuse += 1
                print(f"FETCH FAIL {key} {day} {type(ex).__name__}: "
                      f"{str(ex)[:100]} (fuse {fuse}/{CONN_FUSE})", flush=True)
                if fuse >= CONN_FUSE:
                    save_status({"verdict": f"conn-fuse {CONN_FUSE} "
                                             "consecutive failures, pass "
                                             "aborted (landed days kept)",
                                 "last_attempt":
                                 now.isoformat(timespec="seconds")})
                    print(f"conn-fuse tripped after {fuse} failures -> "
                          "exit 2", flush=True)
                    return 2
                time.sleep(RATE_SLEEP)
                continue
            fuse = 0
            if not shape_ok:
                save_status({"blocked": True, "block_reason":
                             f"shape drift on {key} {day} (invariant col "
                             f"missing: {inv})", "last_attempt":
                             now.isoformat(timespec="seconds")})
                print(f"SHAPE DRIFT {key} {day} -- blocked, exit 3",
                      flush=True)
                return 3
            n_new = append_day(key, day, df_day)
            if len(df_day) and n_new == 0:
                # the exchange handed us rows and the panel holds none for
                # that day = a write that silently dropped them. Ledgering the
                # day anyway is how a hole becomes invisible forever.
                landed = True
                path = os.path.join(PANEL_DIR, f"{key}.parquet")
                if os.path.exists(path):
                    _p = pd.read_parquet(path)
                    landed = "日期" in _p.columns and bool(
                        (_p["日期"].astype(str).str[:10] == day).any())
                if not landed:
                    save_status({"blocked": True, "block_reason":
                                 f"silent drop: fetched {len(df_day)} rows for "
                                 f"{key} {day} but the panel holds none",
                                 "last_attempt":
                                 now.isoformat(timespec="seconds")})
                    print(f"SILENT DROP {key} {day}: fetched "
                          f"{len(df_day)} rows, panel holds none -- blocked, "
                          "exit 3", flush=True)
                    return 3
            ledger[key] = sorted(set(ledger[key]) | {day})
            _atomic_json_write({k: sorted(v) for k, v in ledger.items()},
                               LEDGER)
            total_new += n_new
            print(f"collected {key} {day}: {len(df_day)} rows "
                  f"(panel {n_new})", flush=True)
            time.sleep(RATE_SLEEP)

    cutoffs = {k: (ledger[k][-1] if ledger[k] else None) for k in ENDPOINTS}
    rows = rows_face(ledger)
    payload = {"cutoffs": cutoffs, "new_rows": int(total_new),
               "row_cutoffs": {k: v["rows_cutoff"] for k, v in rows.items()},
               "empty_days": {k: v["empty_days"] for k, v in rows.items()
                              if v["empty_days"]},
               "verdict": "updated",
               "last_attempt": now.isoformat(timespec="seconds")}
    if takeover:
        payload["takeover"] = takeover
    save_status(payload)
    print(f"updated: +{total_new} rows, cutoffs {cutoffs} "
          f"({time.time() - t0:.0f}s)", flush=True)
    return 0


def selftest():
    """Offline guard tests: calendar window, FIRST_DATE clamp, overlap
    comparator, ledger/append idempotence, atomic writes, throttle.
    Zero network, zero writes outside a temp sandbox."""
    ts = pd.Timestamp

    # ---- missing_days: fresh panel clamps to FIRST_DATE
    cal = ["2026-09-28", "2026-09-29", "2026-09-30",
           "2026-10-08", "2026-10-09"]
    got = missing_days([], cal)
    assert got == ["2026-10-08", "2026-10-09"], got
    print("[PASS] missing_days fresh panel -> FIRST_DATE clamp", flush=True)
    got = missing_days(["2026-10-08"], cal)
    assert got == ["2026-10-09"], got
    print("[PASS] missing_days partial collected -> only later days",
          flush=True)
    got = missing_days(["2026-10-09"], cal)
    assert got == [], got
    print("[PASS] missing_days caught up -> empty", flush=True)
    got = missing_days(["2026-09-30"], cal)
    assert got == ["2026-10-08", "2026-10-09"], got
    print("[PASS] missing_days pre-FIRST cutoff -> clamped start",
          flush=True)

    # ---- holiday gap: golden-week style hole never yields a collect day
    cal_gap = ["2026-09-29", "2026-09-30", "2026-10-08"]
    got = missing_days(["2026-09-30"], cal_gap)
    assert got == ["2026-10-08"], got
    print("[PASS] missing_days holiday gap -> skips non-calendar days",
          flush=True)

    # ---- r1279: the window is the official calendar, not this machine's bar
    # copy.  A stale local copy used to close the gate forever ("panel covers
    # all bar-landed days") while the panel rotted -- pin both directions.
    _off = ["2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02"]
    _stale_bars = ["2026-10-28", "2026-10-29"]
    _w = trading_dates_from(_off, "2026-11-02", _stale_bars)
    assert _w == _off, _w
    assert missing_days(["2026-10-29"], _w) == ["2026-10-30", "2026-11-02"], _w
    print("[PASS] trading_dates_from: a stale bar copy cannot close the gate",
          flush=True)
    assert trading_dates_from(_off, "2026-10-30", _stale_bars) == _off[:3], \
        "the official expected day still bounds the window"
    assert trading_dates_from([], None, _stale_bars) == _stale_bars, \
        "a missing official calendar falls back to the bar copy"
    print("[PASS] trading_dates_from: expected day bounds it; empty official "
          "calendar falls back", flush=True)

    # ---- day_rows_match (overlap comparator)
    def _mk(rows):
        return pd.DataFrame({
            "代码": [r[0] for r in rows],
            "名称": ["x"] * len(rows),
            "涨跌幅": [r[1] for r in rows],
        })

    base = [("000513", 10.03), ("000560", 9.98)]
    assert day_rows_match(_mk(base), _mk(base)) is True
    print("[PASS] day_rows_match identical -> True", flush=True)
    assert day_rows_match(_mk(base), _mk(base + [("300999", 20.0)])) is False
    print("[PASS] day_rows_match pure addition -> blocked (pool day "
          "slices are final; amendment = manual ruling)", flush=True)
    mut = [("000513", 9.99), ("000560", 9.98)]
    assert day_rows_match(_mk(base), _mk(mut)) is False
    print("[PASS] day_rows_match value mutated -> blocked", flush=True)
    swapped = [("000560", 9.98), ("000513", 10.03)]
    assert day_rows_match(_mk(base), _mk(swapped)) is True
    print("[PASS] day_rows_match row order shuffle -> True (sorted keys)",
          flush=True)
    nan_pair = [("000002", float("nan")), ("000003", 5.55)]
    assert day_rows_match(_mk(nan_pair), _mk(nan_pair)) is True
    assert day_rows_match(_mk(nan_pair),
                          _mk([("000002", 0.0), ("000003", 5.55)])) is False
    print("[PASS] day_rows_match NaN identity NaN==NaN only", flush=True)
    empty = _mk(base).iloc[0:0]
    assert day_rows_match(empty, _mk(base).iloc[0:0]) is True
    assert day_rows_match(empty, _mk(base)) is False
    assert day_rows_match(_mk(base), empty) is False
    print("[PASS] day_rows_match empty-vs-rows -> blocked both ways",
          flush=True)

    # ---- panel append + ledger + idempotence, in a temp sandbox
    import tempfile
    global PANEL_DIR, LEDGER
    with tempfile.TemporaryDirectory() as td:
        real_panel, real_ledger = PANEL_DIR, LEDGER
        PANEL_DIR = os.path.join(td, "zt_pool")
        LEDGER = os.path.join(PANEL_DIR, "collected_days.json")
        try:
            os.makedirs(PANEL_DIR)
            _atomic_json_write({"zt": []}, LEDGER)
            day_df = _mk(base)
            n1 = append_day("zt", "2026-10-08", day_df)
            assert n1 == 2, n1
            # same-day re-append must not duplicate (dedupe gate)
            n2 = append_day("zt", "2026-10-08", day_df)
            assert n2 == 2, n2
            back = pd.read_parquet(os.path.join(PANEL_DIR, "zt.parquet"))
            assert len(back) == 2 and list(back["日期"]) == ["2026-10-08"] * 2
            print("[PASS] append_day dedupe + 日期 stamp roundtrip",
                  flush=True)
            # zero-row day: panel untouched, caller ledgers it
            n3 = append_day("zt", "2026-10-09", _mk(base).iloc[0:0])
            assert n3 == 0
            back = pd.read_parquet(os.path.join(PANEL_DIR, "zt.parquet"))
            assert len(back) == 2
            print("[PASS] append_day zero-row day -> panel untouched",
                  flush=True)
            # next day lands
            n4 = append_day("zt", "2026-10-09", _mk([("600001", -4.44)]))
            assert n4 == 3, n4
            back = pd.read_parquet(os.path.join(PANEL_DIR, "zt.parquet"))
            assert len(back) == 3 and not os.path.exists(
                os.path.join(PANEL_DIR, "zt.parquet.tmp"))
            print("[PASS] append_day next-day append + tmp cleanup",
                  flush=True)
            # ledger roundtrip via load_ledger
            _atomic_json_write({"zt": ["2026-10-08", "2026-10-09"],
                                "foreign": ["x"]}, LEDGER)
            led = load_ledger()
            assert led == {"zt": ["2026-10-08", "2026-10-09"]}, led
            print("[PASS] load_ledger filters foreign keys + sorts",
                  flush=True)
        finally:
            PANEL_DIR, LEDGER = real_panel, real_ledger

    # ---- rows vs ledger: "asked" and "holds" are two calibers (r1579)
    with tempfile.TemporaryDirectory() as td:
        real_panel, real_ledger = PANEL_DIR, LEDGER
        PANEL_DIR = os.path.join(td, "zt_pool")
        LEDGER = os.path.join(PANEL_DIR, "collected_days.json")
        try:
            os.makedirs(PANEL_DIR)
            append_day("dtgc", "2026-10-08", _mk(base))
            append_day("dtgc", "2026-10-09", _mk([("600001", -9.98)]))
            append_day("dtgc", "2026-10-11", _mk(base))   # 10-10 never asked
            led = {"dtgc": ["2026-10-08", "2026-10-09", "2026-10-10",
                            "2026-10-11", "2026-10-12", "2026-10-13"]}
            f = rows_face(led)["dtgc"]
            assert f["rows_cutoff"] == "2026-10-11", f
            assert f["asked_through"] == "2026-10-13", f
            # asked-and-empty days are named (10-13 falls outside the last-5
            # window? no: 10-10/10-12/10-13 = 3 entries, all inside)
            assert f["empty_days"] == ["2026-10-10", "2026-10-12",
                                       "2026-10-13"], f
            assert f["empty_days_count"] == 3, f
            # a face with no parquet at all: nothing held, asked days empty
            f2 = rows_face({"strong": ["2026-10-13"]})["strong"]
            assert f2["rows_cutoff"] is None and f2["empty_days"] == [
                "2026-10-13"], f2
            print("[PASS] rows_face: rows cutoff != ledger cutoff, empty days "
                  "named (r1579)", flush=True)
        finally:
            PANEL_DIR, LEDGER = real_panel, real_ledger

    # ---- min-interval throttle arithmetic (mirror of lhb gate law)
    now = ts("2026-10-09 16:00")
    assert (now - ts("2026-10-09 15:50")).total_seconds() \
        < MIN_ATTEMPT_INTERVAL          # 10min -> throttled
    assert (now - ts("2026-10-09 10:00")).total_seconds() \
        >= MIN_ATTEMPT_INTERVAL         # 6h -> fresh attempt ok
    print("[PASS] min-interval throttle arithmetic", flush=True)

    # ---- lane guard: owner id resolution never guesses (r98 face)
    assert isinstance(_lane_owner_id(), str)
    print("[PASS] lane_owner_id returns str (no guess)", flush=True)

    # ---- r1101: stale-takeover gate (flag XOR stale never enough)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from update_etf_daily import TAKEOVER_STALE_MIN, takeover_decision
    assert takeover_decision(False, 10_000)[0] is False
    assert takeover_decision(True, None)[0] is False
    assert takeover_decision(True, TAKEOVER_STALE_MIN - 1)[0] is False
    assert takeover_decision(True, TAKEOVER_STALE_MIN)[0] is True
    print("[PASS] stale-takeover gate: flag AND stale required", flush=True)

    # ---- r1257: every write point publishes the authority block. save_status
    # is the single choke point, so a declared stand-in reaches the readers
    # (data_lane_freshness reads `authority.took_over_by`) instead of dying in
    # the older `takeover{}` shape -- live 2026-11-07: nine days of a legal
    # takeover printed as `unverifiable`.
    global _TAKEOVER
    _saved_status, _saved_takeover = STATUS, _TAKEOVER
    _saved_write_lane = write_lane
    try:
        import tempfile
        globals()["write_lane"] = lambda *a, **k: None   # no lane mirror
        with tempfile.TemporaryDirectory() as td:
            globals()["STATUS"] = os.path.join(td, "st.json")
            globals()["_TAKEOVER"] = {"owner": LANE_OWNER, "by": "bm-a",
                                      "reason": "owner bm-b silent 191.3h "
                                                ">= 120min",
                                      "ts": "2026-11-07T12:00:00"}
            save_status({"verdict": "probe"})
            with open(globals()["STATUS"], encoding="utf-8") as f:
                _st = json.load(f)
            _ab = _st.get("authority") or {}
            assert _ab.get("took_over_by") == "bm-a", _ab
            assert _ab.get("declared_takeover") is True, _ab
            assert _ab.get("lane_owner") == LANE_OWNER, _ab
            # no takeover -> the block still names the writer (that is how a
            # non-host copy stops reading as an anonymous write)
            globals()["_TAKEOVER"] = None
            save_status({"verdict": "probe2"})
            with open(globals()["STATUS"], encoding="utf-8") as f:
                _ab0 = (json.load(f).get("authority") or {})
            assert _ab0.get("declared_takeover") is False, _ab0
            assert _ab0.get("took_over_by") is None, _ab0
            assert isinstance(_ab0.get("writer_machine"), str), _ab0
        print("[PASS] authority block lands on every status write", flush=True)
    finally:
        globals()["STATUS"], globals()["_TAKEOVER"] = _saved_status, _saved_takeover
        globals()["write_lane"] = _saved_write_lane

    # ---- endpoints registry sanity: akshare import-time presence
    try:
        import akshare as ak
        for key, (fn_name, inv) in ENDPOINTS.items():
            assert hasattr(ak, fn_name), f"akshare missing {fn_name}"
            assert all(isinstance(c, str) for c in inv)
        print("[PASS] ENDPOINTS akshare fn presence x"
              f"{len(ENDPOINTS)}", flush=True)
    except ImportError:
        print("[SKIP] akshare absent on this node -- ENDPOINTS check "
              "skipped (import-time only, no network)", flush=True)

    # ---- r2349: a reply that repeats a code inside one pull is not evidence
    # about the panel. Live 2026-12-01 all three pulls of 2026-11-27 disagreed
    # with each other (417/332, 417/417, 417/273) while the gate kept calling it
    # a restatement and refused every endpoint -- 11-30, served cleanly, could
    # never land. Garbled -> retry -> exit 2; a sound reply that disagrees -> 3.
    _garbled = pd.DataFrame({"代码": ["000001", "000001", "000002"],
                             NUM_COMPARE_COL: [10.0, 3.5, 9.9]})
    _clean = pd.DataFrame({"代码": ["000001", "000002"],
                           NUM_COMPARE_COL: [10.0, 9.9]})
    _ok_g, _dup_g, _cd_g = reference_rows_consistent(_garbled)
    _ok_c, _dup_c, _cd_c = reference_rows_consistent(_clean)
    assert _ok_g is False and _dup_g == 2 and _cd_g == 1, (_ok_g, _dup_g, _cd_g)
    assert _ok_c is True and _dup_c == 0 and _cd_c == 0, (_ok_c, _dup_c, _cd_c)
    assert reference_rows_consistent(pd.DataFrame()) == (True, 0, 0)
    # the negative control for the verdict itself: the SAME garbled frame must
    # also fail the row matcher, so "garbled" and "restated" are two readings of
    # one frame -- the fix is which exit code and which word, not which pass
    assert day_rows_match(_clean, _garbled) is False
    _d = day_rows_diff(_clean, _garbled)
    assert _d["membership_same"] is True and _d["only_local"] == 0, _d
    print("[PASS] garbled reference is named, retried and left as a source "
          "failure (controls: clean reply passes; sound restatement still blocks)",
          flush=True)

    print("selftest: all guard cases PASS", flush=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(selftest())
    sys.exit(main())
