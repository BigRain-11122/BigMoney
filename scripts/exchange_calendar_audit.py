# -*- coding: utf-8 -*-
"""exchange_calendar_audit.py -- official exchange calendar + panel lag audit.

WHY (r1286): every data leg in this repo decides "is there anything to do?" by
comparing the panel against an *expected complete bar date* that it derives from
the panel itself (or from a calendar built out of the panel). That face cannot
tell a market holiday from a dead feed: on 2026-10-26 -- an official trading day
-- the ETF feed had no bar at 16:45, update_daily printed "probe_no_new", the
forward ledger printed "NO-OP last_bar=2026-10-23", and all 42 S6 legs returned
rc=0. The round's product (the first real forward mark) therefore looked like a
quiet no-op instead of a feed lag. The audit below adds the missing independent
reference: the official trading-day list, which no row of ours can produce.

Two faces, one pass:
  data/exchange_calendar.csv    official trading days (sina calendar, one request)
  results/data_lag_audit.json   official days the local panel is missing,
                                with a verdict: in_sync / source_lag / panel_gap

Refresh gate (zero network on the steady state): the calendar is refetched only
when coverage ends inside COVERAGE_MIN_DAYS or the last attempt is older than
FETCH_TTL_H. The sina calendar carries the full year, so after one fetch the
following rounds are pure local computation. The artifact is written as a UNION
with whatever is already on disk -- the calendar is history and can never shrink.

Verdicts (parsed by the round report, not by a hidden heuristic):
  in_sync     panel has every official day it should by now
  source_lag  only the most recent official day is missing and that day is today,
              i.e. the market closed and the feed has not published yet
  panel_gap   an older official day is missing -> the panel is behind the market,
              not merely behind today's publication
  calendar_too_short  the calendar's last published day is behind today, so no bar
              can be called due and the panel cannot be judged (r2818: before this
              verdict existed, that state read `in_sync` -- a dead panel and a live
              one were the same word from the first session of the new year)

Exit codes: run 0 = in_sync/source_lag, 1 = panel_gap or calendar_too_short (needs
attention, never silenced), 2 = mechanism failure (no calendar at all, unreadable
panel).
selftest 0 = pass / 1 = fail (hermetic tmp sandbox, zero network).

Usage:
    python scripts/exchange_calendar_audit.py run
    python scripts/exchange_calendar_audit.py run --no-network
    python scripts/exchange_calendar_audit.py selftest
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAL_PATH = os.path.join(ROOT, "data", "exchange_calendar.csv")
FETCH_STAMP = os.path.join(ROOT, "data", "exchange_calendar._fetch.json")
OUT_PATH = os.path.join(ROOT, "results", "data_lag_audit.json")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
LEDGER = os.path.join(ROOT, "results", "etf_book_forward", "LEDGER.json")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOSE_ACCEPT_TIME = dt.time(15, 30)   # same convention as update_daily/update_etf_daily
COVERAGE_MIN_DAYS = 30                # refetch when the calendar ends sooner than this
FETCH_TTL_H = 6.0                     # ... or when the last attempt is older than this
MISSING_WINDOW = 10                   # audit window: last N official days


# ------------------------------------------------------------------ calendar

def parse_calendar_text(text):
    """Rows -> sorted unique date strings. Raises ValueError on any bad row.

    The artifact is deliberately stricter than "month approximations": a
    malformed or duplicate row is a mechanism failure, not a data note, because
    every consumer of this file treats membership as exchange-open evidence.
    """
    days = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        d = s.split(",")[0].strip()
        if d == "date":          # header tolerated on hand-edited files
            continue
        if not DATE_RE.match(d):
            raise ValueError(f"row {i}: not a YYYY-MM-DD date: {s!r}")
        dt.date.fromisoformat(d)  # calendar-valid (rejects 2026-02-30)
        days.append(d)
    if len(set(days)) != len(days):
        raise ValueError("duplicate dates in calendar")
    return sorted(set(days))


def load_calendar(path=CAL_PATH):
    if not os.path.exists(path):
        return []
    with io.open(path, "r", encoding="utf-8") as f:
        return parse_calendar_text(f.read())


def merge_calendar(current, fetched):
    """Union, never truncation: the calendar is history (r1286 rule)."""
    return sorted(set(current) | set(fetched))


def write_calendar(days, path=CAL_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = "date\n" + "".join(d + "\n" for d in days)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    os.replace(tmp, path)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class ShortCalendarError(ValueError):
    """The source returned a calendar that does not reach the audit window.

    r2818: the source publishes a year at a time, so in the last month of the year
    the list legitimately ends before `today + COVERAGE_MIN_DAYS`. Merging it
    silently kept the last row as the answer for every later day; rejecting it
    silently would poll the source every round. So the fetch records the short
    answer in its stamp (`short: true` + the day it needed) and the gate reads the
    stamp to say WHY it cannot judge -- and the TTL stops the network loop.
    """

    def __init__(self, last_day, needed_day, rows):
        self.last_day = last_day
        self.needed_day = needed_day
        self.rows = rows
        super().__init__("calendar ends %s, needs to reach %s (%d rows)"
                         % (last_day, needed_day, rows))


def assert_calendar_covers(days, now):
    """Raise ShortCalendarError when `days` cannot judge the panel a month out (pure)."""
    needed = (now.date() + dt.timedelta(days=COVERAGE_MIN_DAYS)).isoformat()
    last = days[-1] if days else None
    if last is None or last < needed:
        raise ShortCalendarError(last, needed, len(days))
    return True


def fetch_official(now=None):
    """Official SSE/SZSE trading days via sina (akshare wrapper, one request).

    Sina is the source this lane can reach; the EM endpoints are dead on this
    host (results/_r280bmb_probe_akshare_daily.json). Returns YYYY-MM-DD list.
    """
    import akshare as ak
    import pandas as pd
    df = ak.tool_trade_date_hist_sina()
    col = "trade_date" if "trade_date" in df.columns else df.columns[0]
    days = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d").tolist()
    days = parse_calendar_text("\n".join(days))
    assert_calendar_covers(days, now or dt.datetime.now())
    return days


def fetch_stamp():
    try:
        with io.open(FETCH_STAMP, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _write_stamp(now, doc):
    os.makedirs(os.path.dirname(FETCH_STAMP), exist_ok=True)
    with io.open(FETCH_STAMP, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)


def needs_fetch(days, now):
    stamp = fetch_stamp()
    age_h = None
    if stamp.get("ts"):
        try:
            age_h = (now - dt.datetime.fromisoformat(stamp["ts"])).total_seconds() / 3600.0
        except Exception:
            age_h = None
    # r2818: the TTL covers the coverage alarm too. A source that has already
    # said "this is all I have published" must not be polled every round, or a
    # year-at-a-time feed turns into a 10-minute network loop in December.
    if stamp.get("short") and age_h is not None and age_h < FETCH_TTL_H:
        return False
    if not days:
        return True
    last = dt.date.fromisoformat(days[-1])
    if (last - now.date()).days < COVERAGE_MIN_DAYS:
        return True
    return age_h is None or age_h >= FETCH_TTL_H


def refresh(now, allow_network=True):
    """Returns (days, info). Network failures degrade to the local artifact."""
    days = load_calendar()
    info = {"fetched": False, "reason": None, "error": None}
    if not needs_fetch(days, now):
        stamp = fetch_stamp()
        if stamp.get("short"):
            info.update(reason="source_known_short_recently_probed", short=True,
                        last_day=stamp.get("last_day"),
                        needed_day=stamp.get("needed_day"))
        else:
            info["reason"] = "coverage_and_ttl_ok"
        return days, info
    if not allow_network:
        info["reason"] = "network_disabled"
        return days, info
    try:
        fresh = fetch_official(now)
    except ShortCalendarError as e:
        # r2818: keep the local artefact (history never shrinks) and record that
        # the source answered short. The face then reads calendar_too_short with
        # this stamp as its evidence instead of pretending coverage.
        info.update(reason="fetched_but_short", short=True, fetched_rows=e.rows,
                    last_day=e.last_day, needed_day=e.needed_day)
        _write_stamp(now, {"ts": now.isoformat(timespec="seconds"),
                           "source": "akshare.tool_trade_date_hist_sina",
                           "rows": len(days), "short": True,
                           "last_day": e.last_day, "needed_day": e.needed_day})
        return days, info
    except Exception as e:                                  # noqa: BLE001
        info["error"] = f"{type(e).__name__}: {e}"
        info["reason"] = "fetch_failed_local_only"
        return days, info
    merged = merge_calendar(days, fresh)
    sha = write_calendar(merged)
    info.update(fetched=True, reason="refreshed", rows_before=len(days),
                rows_after=len(merged), sha256=sha)
    _write_stamp(now, {"ts": now.isoformat(timespec="seconds"),
                       "source": "akshare.tool_trade_date_hist_sina",
                       "rows": len(merged), "sha256": sha})
    return merged, info


# ------------------------------------------------------------------- panel

def panel_tails(daily_dir=DAILY_DIR):
    """{symbol: last bar date} for every CSV on the panel; dense tail read only."""
    tails = {}
    if not os.path.isdir(daily_dir):
        return tails
    for name in sorted(os.listdir(daily_dir)):
        if not name.endswith(".csv"):
            continue
        path = os.path.join(daily_dir, name)
        last = None
        try:
            with io.open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    s = line.strip()
                    if s and DATE_RE.match(s.split(",")[0].strip()):
                        last = s.split(",")[0].strip()
        except OSError:
            continue
        if last:
            tails[name[:-4]] = last
    return tails


# ---------------------------------------- who declared a stale member stale
# r1732: `n_stale_cohort` was a NUMBER. On 2026-11-15 this panel held 1,725
# files with exactly two outside the active cohort, and the lane's own receipt
# named both -- under two different keys, for two different reasons
# (`skipped: [510880_t73]`, the pinned stem the 48-lock invariant moved out;
# `source_ended_stems: [sh512390]`, a source that stopped serving it). Both were
# honest, and a reader could not tell them apart. The third class -- a member
# that stopped and that nobody declared -- is the only one that needs an action,
# and inside the number 2 it was invisible. So the cohort is now named, and
# every name carries the reason its own lane gave, or None, which is a fact too.
#
# The KEY says what the list is: a member roster must never be read as an
# exclusion list (r1731 L22). Order is priority -- a symbol both
# `source_ended` and `no_trade` is reported as ended, the stronger statement.
DECLARED_SCOPE_KEYS = [
    ("skipped", "declared_out_of_scope"),
    ("excluded", "declared_out_of_scope"),
    ("ignored", "declared_out_of_scope"),
    ("held", "declared_out_of_scope"),
    ("source_ended", "source_ended"),
    ("unsupported", "unsupported"),
    ("no_trade", "no_trade"),
]
STALE_NAMES_CAP = 25
STALE_EXAMPLE_CAP = 6


def scope_from_doc(doc):
    """{stem: reason} from a lane receipt's own exclusion lists (pure).

    Only string lists whose key matches a phrase in DECLARED_SCOPE_KEYS are
    read, so a member roster cannot be mistaken for an exclusion list. An
    empty result is a real answer: nobody declared anything.
    """
    if not isinstance(doc, dict):
        return {}
    out = {}
    for phrase, reason in DECLARED_SCOPE_KEYS:
        for key, val in doc.items():
            if not isinstance(val, list) or phrase not in str(key).lower():
                continue
            for item in val:
                if isinstance(item, str) and item and item not in out:
                    out[item] = reason
    return out


def declared_stale_scope(daily_dir=DAILY_DIR):
    """-> ({stem: reason}, info) for the lane that maintains `daily_dir`.

    The receipt is only read for the panel it actually describes; given any
    other dir (a selftest sandbox), nothing is declared and every stale member
    is reported unexplained rather than silently explained.
    """
    info = {"receipt": None, "declared": 0, "by_reason": {}, "error": None}
    if os.path.abspath(daily_dir) != os.path.abspath(DAILY_DIR):
        info["error"] = "panel_is_not_the_default_one_so_no_receipt_applies"
        return {}, info
    path = os.path.join(ROOT, "results", "etf_wide_update_status.json")
    info["receipt"] = os.path.relpath(path, ROOT).replace("\\", "/")
    try:
        with io.open(path, "r", encoding="utf-8-sig") as f:
            doc = json.load(f)
    except Exception as e:                                  # noqa: BLE001
        info["error"] = f"{type(e).__name__}: {e}"
        return {}, info
    scope = scope_from_doc(doc)
    counts = {}
    for reason in scope.values():
        counts[reason] = counts.get(reason, 0) + 1
    info.update(declared=len(scope), by_reason=counts)
    return scope, info


def _stale_note(cohort, unexplained):
    """One sentence naming the stale cohort and who (if anyone) declared it."""
    if not cohort:
        return ""
    shown = cohort[:STALE_EXAMPLE_CAP]
    bits = ", ".join(
        "%s (%s; last bar %s)" % (c["stem"], c["reason"] or "no declaration",
                                  c["tail_bar"]) for c in shown)
    more = " ..." if len(cohort) > len(shown) else ""
    note = f"{len(cohort)} file(s) sit outside the active cohort: {bits}{more}"
    if unexplained:
        note += (" -- %d of them are declared by nobody (%s), so that is a member "
                 "that stopped, not a pin"
                 % (len(unexplained), ", ".join(unexplained[:STALE_EXAMPLE_CAP])))
    else:
        note += " -- every one of them is declared by the lane's own receipt"
    return note


def calendar_shortfall(days, now):
    """Weekdays the calendar is missing between its last row and `now` (0 = covers today).

    r2818: the calendar is a published artefact and it ends where the exchange has
    announced its holidays. `expected_last_day` used to answer "the last row" for
    every date past it, so a panel that died on the last row and a panel refreshed
    every session read the SAME word (`in_sync`) from the first session of the new
    year -- the gate that exists to notice a dead feed could not say "I don't know".
    Weekdays are the only notion available past the last published day, so an
    unannounced holiday counts as "cannot answer", which is the honest reading: the
    calendar cannot tell a holiday from a feed that stopped.
    """
    if not days or now is None:
        return 0
    last = dt.date.fromisoformat(days[-1])
    d = last + dt.timedelta(days=1)
    n = 0
    while d <= now.date():
        if d.weekday() < 5:
            n += 1
        d += dt.timedelta(days=1)
    return n


def expected_last_day(days, now):
    """Last official day whose bar must exist by `now`; None when the calendar cannot answer.

    Before the 15:30 accept time today's bar is not expected yet -- the exact
    boundary update_daily uses. Getting this wrong produces a false 'lag' alert
    every morning, so it is pinned by a selftest leg.

    r2818: a calendar whose last row is already behind `now` cannot name the bar
    that must exist, and it now says so (None) instead of freezing time on its last
    row. Every consumer in this repo already prints unknown / "cannot judge" on
    None, so the honest answer is also the compatible one.
    """
    if not days or now is None:
        return None, []
    if calendar_shortfall(days, now) > 0:
        return None, [d for d in days if d < now.date().isoformat()]
    today = now.date().isoformat()
    past = [d for d in days if d < today]
    if now.time() >= CLOSE_ACCEPT_TIME:
        upto = [d for d in days if d <= today]
    else:
        upto = past
    return upto[-1] if upto else None, past


def is_source_lag(lag_sessions, expected, now):
    """True when the ONLY missing bar is today's own.

    r2615: a panel whose producer publishes in the evening (the whole-universe ETF
    daily pull paces at 2.5s per symbol, the premium snapshot lands after 20:00) is
    one session behind between the 15:30 accept time and the evening delivery --
    that is the source not having published yet, not a face that needs a rebuild.
    Two things keep this from swallowing a real outage: the lag must be exactly one
    session (a feed that stopped shows two or more by the next accept time), and the
    missing bar must be the calendar's own today (E136: a face may not adjudicate
    its own freshness -- the calendar says which bar is due). Same word the panel
    audit above already prints for this exact situation, so one situation keeps one
    name.
    """
    if lag_sessions != 1 or not expected or now is None:
        return False
    return str(expected) == now.date().isoformat()


def audit(days, tails, now, missing_window=MISSING_WINDOW,
          active_lag_days=5, coverage_share=0.90, stale_scope=None):
    """Judge the panel by its MAINTAINED cohort, not by its oldest file.

    data/daily holds 1,725 CSVs; 1,671 of them stopped at 2026-09-22 when the
    one-shot wide pull finished (r1106 disclosed that cohort), while the core
    panel has been refreshed every session since. Taking min() across every file
    therefore reports a 10-day "gap" on a day where the maintained panel was in
    fact lagging by one publication, which is exactly the false alarm that makes
    an alert useless. So: the ACTIVE cohort = symbols whose tail sits within
    `active_lag_days` official days of the newest tail; the cohort's effective
    cutoff = the newest official day covered by >= `coverage_share` of it. The
    frozen cohort is disclosed, never silently averaged in.
    """
    exp, _past = expected_last_day(days, now)
    short = calendar_shortfall(days, now)
    if short > 0:
        # r2818: the calendar ends before today, so no bar can be called due and
        # the panel cannot be judged. Answering in_sync here was the silent hole:
        # the one independent reference in the repo rubber-stamped exactly the
        # outage it exists to catch. "Cannot answer" is now a verdict of its own.
        return {
            "expected_last_official_day": None,
            "calendar_shortfall": {"last_published_day": days[-1],
                                   "weekdays_missing": short},
            "panel": {"n_symbols": len(tails),
                      "cutoff_min": min(tails.values()) if tails else None,
                      "cutoff_max": max(tails.values()) if tails else None,
                      "n_active": 0, "n_stale_cohort": 0,
                      "stale_cohort_names": [], "stale_cohort_truncated": False,
                      "stale_cohort_unexplained": []},
            "missing_official_days": [],
            "verdict": "calendar_too_short",
            "detail": ("the official calendar ends %s and has not been published for "
                       "%d weekday(s) since -- no bar can be called due, so the panel "
                       "cannot be judged (this is not `in_sync`: 'cannot answer' is "
                       "not 'all good')" % (days[-1], short)),
        }
    if not tails or not days or not exp:
        return {
            "expected_last_official_day": exp,
            "panel": {"n_symbols": len(tails), "cutoff_min": None,
                      "cutoff_max": None, "n_active": 0, "n_stale_cohort": len(tails),
                      "stale_cohort_names": [], "stale_cohort_truncated": False,
                      "stale_cohort_unexplained": []},
            "missing_official_days": [],
            "verdict": "in_sync" if not tails else "in_sync",
            "detail": "empty panel face -- nothing to audit",
        }
    cutoff_max = max(tails.values())
    recent = [d for d in days if d <= cutoff_max][-active_lag_days:]
    floor = recent[0] if recent else cutoff_max
    active = {s: t for s, t in tails.items() if t >= floor}
    stale = len(tails) - len(active)
    # r1732: the cohort is named, and each name carries its own lane's reason
    # (None = nobody declared it). A bare count cannot tell a pin from a feed
    # that died, and only the second one needs somebody to act.
    scope = stale_scope or {}
    cohort = [{"stem": s, "tail_bar": t, "reason": scope.get(s)}
              for s, t in sorted(tails.items()) if t < floor]
    unexplained = [c["stem"] for c in cohort if not c["reason"]]
    stale_block = {
        "stale_cohort_names": cohort[:STALE_NAMES_CAP],
        "stale_cohort_truncated": len(cohort) > STALE_NAMES_CAP,
        "stale_cohort_unexplained": unexplained,
    }
    note = _stale_note(cohort, unexplained)
    window = [d for d in days if d <= exp][-missing_window:]
    covered = []
    for d in window:
        n = sum(1 for t in active.values() if t >= d)
        covered.append((d, n / float(len(active)) if active else 0.0))
    effective = None
    for d, share in covered:
        if share >= coverage_share:
            effective = d
    missing = [d for d in window if effective is None or d > effective]
    lagging = []
    if effective:
        lagging = sorted(s for s, t in active.items() if t < effective)[:20]
    if not missing:
        verdict = "in_sync"
        detail = "the maintained panel covers every official trading day it should by now"
    elif len(missing) == 1 and missing[0] == exp == now.date().isoformat():
        verdict = "source_lag"
        close = dt.datetime.combine(now.date(), CLOSE_ACCEPT_TIME)
        lag_h = max(0.0, (now - close).total_seconds() / 3600.0)
        detail = (f"{exp} is an official trading day; the market closed {lag_h:.1f}h "
                  f"ago and no bar has been published to this panel yet")
    else:
        verdict = "panel_gap"
        detail = (f"the maintained panel is behind the market by {len(missing)} "
                  f"official day(s): {', '.join(missing)} -- a feed that stopped "
                  f"publishing, not merely a publication delay")
    if note:
        detail = f"{detail}; {note}"
    return {
        "expected_last_official_day": exp,
        "panel": {"n_symbols": len(tails), "cutoff_min": min(tails.values()),
                  "cutoff_max": cutoff_max, "n_active": len(active),
                  "n_stale_cohort": stale, "active_floor": floor,
                  "effective_cutoff": effective, "lagging_active_sample": lagging,
                  **stale_block},
        "missing_official_days": missing,
        "coverage_by_day": {d: round(s, 4) for d, s in covered},
        "verdict": verdict,
        "detail": detail,
    }


def ticket_feed_status(days, ticket_bar, expected_bar, verdict):
    """How far behind the official calendar is the bar a ticket was priced on.

    r1287: the audit above answers this for the *panel*, but the artefact a human
    acts on is priced at its own cutoff and carried no such field. Its own staleness
    leg could not cover it either -- `staleness_stats` counts symbols that were stale
    *within* the panel, so a panel that is uniformly days old scores a spotless 0/N
    and reads identical to a fresh one (measured: 0/415 on a ticket one day behind).
    A ticket therefore has to answer "is this priced off a current bar?" by itself.

    lag_days counts OFFICIAL trading days strictly after the ticket bar up to the
    last day whose bar must already exist, so a weekend costs nothing and 0 means
    current. verdict=panel_gap means an older official day never arrived at all --
    a stopped feed rather than a publication delay -- and outranks the plain lag.
    """
    def _iso(x):
        if x is None:
            return None
        return x.date().isoformat() if hasattr(x, "date") else str(x)[:10]

    tb, eb = _iso(ticket_bar), _iso(expected_bar)
    out = {"ticket_bar": tb, "expected_bar": eb, "lag_days": None,
           "status": "unknown", "detail": ""}
    if eb is None or tb is None:
        if verdict == "calendar_too_short":
            # r2818: the calendar is on disk but stops before today. That is not
            # "no calendar", and it is not "current" either -- it is a gate that
            # cannot judge, so the ticket must carry that word.
            out["status"] = "unjudgeable"
            out["detail"] = ("the official calendar ends before today, so no bar is due "
                             "-- freshness cannot be judged; do not read this ticket "
                             "as current")
        else:
            out["detail"] = ("no official calendar loaded -- freshness cannot be judged; "
                             "do not read this ticket as current")
        return out
    lag = sum(1 for d in days if tb < str(d)[:10] <= eb)
    out["lag_days"] = int(lag)
    if verdict == "panel_gap":
        out["status"] = "feed_broken"
        out["detail"] = ("the maintained panel is missing an official trading day that "
                         "should already be published -- a stopped feed, not a delay")
    elif lag > 0:
        out["status"] = "stale_feed"
        out["detail"] = ("the bar this ticket is priced on is %d official day(s) behind "
                         "the market; the signal is that old" % lag)
    else:
        out["status"] = "current"
        out["detail"] = "the ticket is priced on the newest official bar that must exist"
    return out


def live_ticket_feed_status(ticket_bar, now=None, cal_path=CAL_PATH, daily_dir=DAILY_DIR):
    """ticket_feed_status() against the on-disk calendar and the live panel tails."""
    now = now or dt.datetime.now()
    try:
        days = load_calendar(cal_path)
        rep = audit(days, panel_tails(daily_dir), now)
    except Exception as exc:                                  # noqa: BLE001
        return {"ticket_bar": str(ticket_bar), "expected_bar": None, "lag_days": None,
                "status": "unknown", "detail": "freshness audit unavailable: %s" % exc}
    return ticket_feed_status(days, ticket_bar, rep.get("expected_last_official_day"),
                              rep.get("verdict"))


def forward_impact():
    """What the lag costs the one face a human reads: the forward ledger."""
    try:
        with io.open(LEDGER, "r", encoding="utf-8") as f:
            led = json.load(f)
        last = (led.get("bars") or [{}])[-1].get("bar")
        return {"ledger_last_bar": last,
                "blocked": (led.get("status") == "live"),
                "note": ("one mark per new panel bar; a lagging feed pauses accrual "
                         "without any error")}
    except Exception:                                        # noqa: BLE001
        return {"ledger_last_bar": None, "blocked": None, "note": "ledger absent"}


def _this_machine():
    """machine_id of this node, or None (never a guess)."""
    try:
        with io.open(os.path.join(ROOT, "fleet", "machine.json"),
                     encoding="utf-8-sig") as f:
            return str(json.load(f).get("machine_id") or "") or None
    except Exception:                                        # noqa: BLE001
        return None


def run(now=None, allow_network=True, cal_path=CAL_PATH, daily_dir=DAILY_DIR,
        out_path=OUT_PATH, write=True):
    now = now or dt.datetime.now()
    days, info = refresh(now, allow_network=allow_network) if cal_path == CAL_PATH else (
        load_calendar(cal_path), {"fetched": False, "reason": "explicit_path"})
    if not days:
        print("exchange_calendar_audit: no calendar available "
              f"({info.get('reason')} {info.get('error') or ''})".strip())
        return {"schema": "data-lag-audit/v1", "verdict": "mechanism_failure",
                "error": info.get("error") or info.get("reason")}
    tails = panel_tails(daily_dir)
    scope, scope_info = declared_stale_scope(daily_dir)
    body = audit(days, tails, now, stale_scope=scope)
    face = {
        "schema": "data-lag-audit/v1",
        "as_of": now.isoformat(timespec="seconds"),
        # r1257: an envelope that does not name the machine that produced it
        # cannot be certified by anybody (live 2026-11-07: the etf_panel lane
        # read `unverifiable / does not name the machine whose data it
        # describes` for a panel it was refreshing that very morning). The
        # writer signs its own reading instead of leaving it anonymous.
        "machine": _this_machine(),
        "calendar": {
            "path": os.path.relpath(cal_path, ROOT).replace("\\", "/"),
            "rows": len(days), "scope_start": days[0], "scope_end": days[-1],
            "refresh": info,
        },
        "forward_impact": forward_impact(),
        "stale_scope": scope_info,
        **body,
        "note": ("Descriptive face. The calendar is the independent reference; the "
                 "panel is ours. source_lag is a publication delay (self-heals), "
                 "panel_gap is a stopped feed (needs a human/lane owner)."),
    }
    if write:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        tmp = out_path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(face, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, out_path)
    print(f"data_lag_audit: {face['verdict']} | calendar {days[0]}..{days[-1]} "
          f"({len(days)}d) | expected {face['expected_last_official_day']} | "
          f"active {face['panel'].get('n_active')}/{face['panel'].get('n_symbols')} syms "
          f"effective {face['panel'].get('effective_cutoff')} | missing "
          f"{face['missing_official_days'] or 'none'} | stale cohort "
          f"{face['panel'].get('n_stale_cohort')} "
          f"(undeclared {len(face['panel'].get('stale_cohort_unexplained') or [])})")
    return face


# ----------------------------------------------------------------- selftest

def _sandbox_case(name, calendar_days, tails, now, want_verdict, extra=None):
    """One audit scenario on in-memory faces -- no disk, no network."""
    res = audit(calendar_days, tails, now)
    ok = res["verdict"] == want_verdict
    if extra:
        for k, v in extra.items():
            ok = ok and (res.get(k) == v)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: verdict={res['verdict']} "
          f"missing={res['missing_official_days']}")
    return ok


def selftest():
    print("exchange_calendar_audit selftest")
    ok = True
    # a small official calendar: Thu 10-22, Fri 10-23, Mon 10-26 (weekend absent)
    days = ["2026-10-22", "2026-10-23", "2026-10-26", "2026-10-27"]
    mon_close = dt.datetime(2026, 10, 26, 16, 45)
    mon_morning = dt.datetime(2026, 10, 26, 10, 0)

    # L1 in_sync: panel has the Monday bar
    ok &= _sandbox_case("L1 in_sync", days,
                        {"sh510300": "2026-10-26", "sh510050": "2026-10-26"},
                        mon_close, "in_sync")
    # L2 source_lag: Monday closed, feed has not published
    ok &= _sandbox_case("L2 source_lag (today, after close)", days,
                        {"sh510300": "2026-10-23", "sh510050": "2026-10-23"},
                        mon_close, "source_lag")
    # L3 panel_gap: an OLDER official day is missing -> a stopped feed
    ok &= _sandbox_case("L3 panel_gap (older day missing)", days,
                        {"sh510300": "2026-10-22", "sh510050": "2026-10-22"},
                        mon_close, "panel_gap")
    # L4 the morning boundary: before 15:30 Monday is not expected yet, so a
    # panel ending Friday is perfectly in sync (the false-alert guard)
    ok &= _sandbox_case("L4 before 15:30 boundary", days,
                        {"sh510300": "2026-10-23", "sh510050": "2026-10-23"},
                        mon_morning, "in_sync",
                        extra={"expected_last_official_day": "2026-10-23"})
    # L5 union never truncates history
    merged = merge_calendar(["2026-10-22", "2026-10-23"], ["2026-10-23", "2026-10-26"])
    l5 = merged == ["2026-10-22", "2026-10-23", "2026-10-26"]
    print(f"  [{'PASS' if l5 else 'FAIL'}] L5 calendar union keeps history: {merged}")
    ok &= l5
    # L6 a malformed / duplicated calendar row is a mechanism failure
    l6 = True
    for bad in ("2026-13-01", "2026-02-30", "26-10-26"):
        try:
            parse_calendar_text(bad)
            l6 = False
        except ValueError:
            pass
    try:
        parse_calendar_text("2026-10-23\n2026-10-23")
        l6 = False
    except ValueError:
        pass
    print(f"  [{'PASS' if l6 else 'FAIL'}] L6 bad calendar rows rejected")
    ok &= l6
    # L7 the artifact write is byte-idempotent and the parse round-trips
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "cal.csv")
        s1 = write_calendar(days, p)
        s2 = write_calendar(days, p)
        m = {d: "2026-10-26" for d in ("a", "b")}
        a1 = json.dumps(audit(days, m, mon_close), sort_keys=True)
        a2 = json.dumps(audit(days, m, mon_close), sort_keys=True)
        l7 = (s1 == s2) and load_calendar(p) == days and a1 == a2
        print(f"  [{'PASS' if l7 else 'FAIL'}] L7 idempotent artifact + audit")
        ok &= l7
    # L8 one laggard inside the maintained cohort must not flip the verdict
    # (coverage_share law); it is disclosed in lagging_active_sample instead
    bulk = {f"s{i:02d}": "2026-10-26" for i in range(19)}
    bulk["s19"] = "2026-10-22"
    res = audit(days, bulk, mon_close)
    l8 = (res["verdict"] == "in_sync"
          and res["panel"]["lagging_active_sample"] == ["s19"])
    print(f"  [{'PASS' if l8 else 'FAIL'}] L8 single laggard disclosed, not fatal: "
          f"verdict={res['verdict']} lagging={res['panel']['lagging_active_sample']}")
    ok &= l8
    # L9 the frozen wide cohort (1,671 files stopped at 2026-09-22, r1106) must
    # not masquerade as a 10-day panel outage: judge the maintained cohort only
    frozen = {f"f{i:03d}": "2026-09-22" for i in range(100)}
    frozen.update({"c1": "2026-10-23", "c2": "2026-10-23", "c3": "2026-10-23"})
    res = audit(days, frozen, mon_close)
    l9 = (res["verdict"] == "source_lag" and res["panel"]["n_active"] == 3
          and res["panel"]["n_stale_cohort"] == 100)
    print(f"  [{'PASS' if l9 else 'FAIL'}] L9 frozen cohort separated: "
          f"verdict={res['verdict']} active={res['panel']['n_active']} "
          f"stale={res['panel']['n_stale_cohort']}")
    ok &= l9

    # L10 a stale member the lane's receipt declares is named AND carries the
    # reason -- not lumped into a count, and not counted as unexplained
    base = {f"a{i:02d}": "2026-10-26" for i in range(8)}
    base["510880_t73"] = "2026-09-22"
    res = audit(days, base, mon_close,
                stale_scope={"510880_t73": "declared_out_of_scope"})
    l10 = (res["panel"]["stale_cohort_names"]
           == [{"stem": "510880_t73", "tail_bar": "2026-09-22",
                "reason": "declared_out_of_scope"}]
           and res["panel"]["stale_cohort_unexplained"] == []
           and "every one of them is declared" in res["detail"])
    print(f"  [{'PASS' if l10 else 'FAIL'}] L10 declared stale member named: "
          f"{res['panel']['stale_cohort_names']}")
    ok &= l10
    # L11 the same panel with NO declaration must say so -- an undeclared member
    # is a feed that stopped, and silence about it is the defect this leg pins
    res = audit(days, base, mon_close)
    l11 = (res["panel"]["stale_cohort_unexplained"] == ["510880_t73"]
           and "no declaration" in res["detail"]
           and "not a pin" in res["detail"])
    print(f"  [{'PASS' if l11 else 'FAIL'}] L11 undeclared stale member surfaced: "
          f"{res['panel']['stale_cohort_unexplained']}")
    ok &= l11
    # L12 a long stale cohort is capped and says it is capped
    wide = {f"w{i:02d}": "2026-10-26" for i in range(5)}
    wide.update({f"old{i:02d}": "2026-09-22" for i in range(30)})
    res = audit(days, wide, mon_close)
    l12 = (len(res["panel"]["stale_cohort_names"]) == STALE_NAMES_CAP
           and res["panel"]["stale_cohort_truncated"] is True
           and res["panel"]["n_stale_cohort"] == 30
           and len(res["panel"]["stale_cohort_unexplained"]) == 30)
    print(f"  [{'PASS' if l12 else 'FAIL'}] L12 cohort capped at {STALE_NAMES_CAP} "
          f"with truncated={res['panel']['stale_cohort_truncated']}")
    ok &= l12
    # L13 the receipt reader must not read a member roster as an exclusion list,
    # and must prefer the stronger reason when a symbol appears in two lists
    s13 = scope_from_doc({"universe": ["sh510300", "sh510050"],
                          "skipped": ["510880_t73"],
                          "source_ended_stems": ["sh512390"],
                          "source_no_trade_stems": ["sh512390", "sh510090"]})
    l13 = s13 == {"510880_t73": "declared_out_of_scope",
                  "sh512390": "source_ended", "sh510090": "no_trade"}
    print(f"  [{'PASS' if l13 else 'FAIL'}] L13 roster unread, reason precedence: {s13}")
    ok &= l13

    # L14 r2818: INSIDE the calendar the yardstick is unchanged -- the out-of-range
    # branch must not move the answer it was added to protect.
    exp14, _ = expected_last_day(days, mon_close)
    l14 = exp14 == "2026-10-26" and calendar_shortfall(days, mon_close) == 0
    print(f"  [{'PASS' if l14 else 'FAIL'}] L14 inside the calendar: {exp14} "
          f"(shortfall={calendar_shortfall(days, mon_close)})")
    ok &= l14

    # L15 r2818: past the last published day the gate must say it cannot answer --
    # a live panel (tail = probe day) and a dead panel (tail = calendar end) both
    # read `calendar_too_short`, and neither reads `in_sync`. That convergence is
    # the point: the two are indistinguishable, and now the word says so.
    after = dt.datetime(2027, 1, 4, 16, 0)
    exp15, _ = expected_last_day(days, after)
    live15 = audit(days, {"sh510300": "2027-01-04", "sh510050": "2027-01-04"}, after)
    dead15 = audit(days, {"sh510300": "2026-10-27", "sh510050": "2026-10-27"}, after)
    l15 = (exp15 is None
           and live15["verdict"] == dead15["verdict"] == "calendar_too_short"
           and "not `in_sync`" in live15["detail"]
           and live15["calendar_shortfall"]["last_published_day"] == "2026-10-27")
    print(f"  [{'PASS' if l15 else 'FAIL'}] L15 past the end: expected={exp15} "
          f"live={live15['verdict']} dead={dead15['verdict']}")
    ok &= l15

    # L16 a calendar that ends on a Friday is not short on the weekend (the false
    # alarm that would make the new branch noisy enough to be switched off)
    fri = ["2026-12-24", "2026-12-25"]
    sat = dt.datetime(2026, 12, 26, 16, 0)
    l16 = (calendar_shortfall(fri, sat) == 0
           and expected_last_day(fri, sat)[0] == "2026-12-25")
    print(f"  [{'PASS' if l16 else 'FAIL'}] L16 weekend is not a shortfall "
          f"(sat shortfall={calendar_shortfall(fri, sat)})")
    ok &= l16

    # L17 the fetch side rejects a list that cannot judge the audit window, and the
    # rejection carries the day it needed -- pure, no network
    l17 = False
    try:
        assert_calendar_covers(["2026-12-30", "2026-12-31"],
                               dt.datetime(2026, 12, 12, 16, 0))
    except ShortCalendarError as e:
        l17 = (e.last_day == "2026-12-31" and e.needed_day == "2027-01-11")
    try:
        l17 = l17 and assert_calendar_covers(["2027-01-11"], dt.datetime(2026, 12, 12, 16, 0))
    except ShortCalendarError:
        l17 = False
    print(f"  [{'PASS' if l17 else 'FAIL'}] L17 short fetch rejected with its needed day")
    ok &= l17

    # L18 the ticket carries the word through instead of inventing "current"
    t18 = ticket_feed_status(days, "2026-10-27", None, "calendar_too_short")
    l18 = t18["status"] == "unjudgeable" and "cannot be judged" in t18["detail"]
    print(f"  [{'PASS' if l18 else 'FAIL'}] L18 ticket word: {t18['status']}")
    ok &= l18

    print(f"selftest: {'PASS' if ok else 'FAIL'} (18 legs)")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "selftest"], nargs="?", default="run")
    ap.add_argument("--no-network", action="store_true")
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    face = run(allow_network=not a.no_network)
    if face.get("verdict") == "mechanism_failure":
        return 2
    if face.get("verdict") in ("panel_gap", "calendar_too_short"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())