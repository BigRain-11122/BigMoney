"""Lane source truth -- three faces of one lane, never merged into one number.

Why this exists (r2493, bm-c)
-----------------------------
`update_moneyflow.py` printed at 2026-12-06T02:19:

    no-op: panel fresh
    no_op_reason: panel cutoff 2026-11-20 covers complete-bar date 2026-11-20

while all 17 pages of `logs/moneyflow_refresh.log` ended in

    rank pass failed: page N: RemoteDisconnected ... -> exit 2 (nothing written)

The envelope certifies freshness **against its own cutoff**, so a source that
refuses this machine reads as "nothing to do". The chain then never pays a
refresh and the lane sits at 2026-11-20 while the panel's official trading day
is 2026-12-04 -- ten official days behind, reported as healthy.

This is the r1850 / r1935 / r2475 family: a face that re-computes only itself
can never say "I am behind". The outside ruler has to come from somewhere the
lane does not own.

Three faces (each read from a different place on purpose)
--------------------------------------------------------
  panel   newest bar date actually on disk (evenly spaced sample for big panels)
  status  what the collector's own status envelope claims (cutoff, no_op_reason)
  log     the terminal verb of the last refresh run (source failure vs quiet)

Verdicts
  PASS                 panel tail == official expected complete-bar date
  BEHIND               panel tail < expected, and the last run did not fail
  SOURCE_DOWN          the last run's terminal verbs are network failures
  SELF_CERTIFIED_FRESH status claims its own cutoff is complete while the
                       panel is behind -- the face has no outside ruler
  UNMEASURABLE         expected date cannot be read (no local calendar face)

`SOURCE_DOWN` is deliberately NOT spelled STALE: paying the collector again
cannot fix a source that closes every connection, so the chain must not
blindly retry it (r1850 says only STALE earns a paid re-derive).

Zero network. Read-only. Exit: 0 PASS/zero-defect, 3 defect, 2 mechanism fail.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# lane -> (panel glob, sample size, status file, log file)
LANES = {
    "moneyflow": ("data/moneyflow/per/*.csv", 40,
                  "results/moneyflow_update_status.json",
                  "logs/moneyflow_refresh.log"),
    "astock_daily": ("data/astock_daily/per/*.csv", 40,
                     "results/astock_daily_update_status.json",
                     "logs/astock_refresh.log"),
    "etf_panel": ("data/daily/sh*.csv", 40,
                  "results/etf_daily_pull_status.json",
                  "logs/etf_daily_refresh.log"),
}

# the outside ruler: the local ETF calendar face, which every collector in this
# repo already treats as the master completeness source (15:30 convention).
CALENDAR_GLOB = "data/daily/sh*.csv"

FAIL_WORDS = ("RemoteDisconnected", "TimeoutError", "ConnectionError",
              "ConnectionResetError", "fetch fail", "source-block")

DEFAULT_LOG_LINES = 40


def _tail_date(path):
    """Newest date column in a local OHLC csv, or None."""
    last = None
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.lower().startswith("date"):
                    continue
                last = line
    except OSError:
        return None
    if not last:
        return None
    return last.split(",")[0].strip() or None


def expected_bar_date(root=ROOT):
    """Latest complete bar date across the local calendar face (max of tails)."""
    tails = []
    for path in glob.glob(os.path.join(root, CALENDAR_GLOB)):
        d = _tail_date(path)
        if d:
            tails.append(d)
    if not tails:
        return None
    return max(tails)


def panel_tail(glob_pat, sample, root=ROOT):
    """Newest bar date over an evenly spaced sample; reports how many were read."""
    files = sorted(glob.glob(os.path.join(root, glob_pat)))
    if not files:
        return {"files": 0, "read": 0, "tail": None, "oldest_tail": None}
    n = len(files)
    if sample <= 0 or sample >= n:
        picks = files
    else:
        step = n / float(sample)
        picks = [files[int(i * step)] for i in range(sample)]
    tails = []
    for path in picks:
        d = _tail_date(path)
        if d:
            tails.append(d)
    if not tails:
        return {"files": n, "read": 0, "tail": None, "oldest_tail": None}
    return {"files": n, "read": len(tails), "tail": max(tails),
            "oldest_tail": min(tails)}


def read_status(path):
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def log_terminal(path, lines=DEFAULT_LOG_LINES):
    """Counts of source-failure verbs in the last `lines` of the refresh log."""
    if not path or not os.path.exists(path):
        return {"present": False, "lines": 0, "fail_verbs": 0,
                "last_line": None, "ok_verbs": 0}
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            tail = fh.readlines()[-lines:]
    except OSError:
        return {"present": False, "lines": 0, "fail_verbs": 0,
                "last_line": None, "ok_verbs": 0}
    tail = [ln.strip() for ln in tail if ln.strip()]
    fail = sum(1 for ln in tail if any(w in ln for w in FAIL_WORDS))
    ok = sum(1 for ln in tail if "written" in ln and "nothing written" not in ln)
    return {"present": True, "lines": len(tail), "fail_verbs": fail,
            "last_line": tail[-1] if tail else None, "ok_verbs": ok}


def verdict_for(lane, panel, status, log, expected):
    """One lane -> one verdict plus the words that justify it (pure function)."""
    if not expected:
        return {"verdict": "UNMEASURABLE",
                "why": "no local calendar face to say what 'complete' means"}
    if panel["read"] == 0:
        return {"verdict": "UNMEASURABLE",
                "why": "sampled %d file(s) but read no dated row" % panel["files"]}

    tail = panel["tail"]
    behind = tail < expected

    claims = {}
    if isinstance(status, dict):
        claims = {
            "status_cutoff": status.get("cutoff"),
            "status_no_op_reason": (status.get("no_op_reason")
                                    or status.get("mode")),
        }

    if not behind:
        scope = ("full" if panel["read"] >= panel["files"]
                 else "sample %d/%d" % (panel["read"], panel["files"]))
        return {"verdict": "PASS",
                "why": ("panel tail %s == expected %s read from %s; a sample "
                        "cannot speak for symbols it never opened -- the "
                        "whole-panel ruler is `data_lane_freshness.py certify`"
                        % (tail, expected, scope)),
                "claims": claims, "scope": scope}

    if log["present"] and log["fail_verbs"] > 0:
        return {"verdict": "SOURCE_DOWN",
                "why": ("panel tail %s < expected %s and %d of %d logged lines "
                        "are source-failure verbs" %
                        (tail, expected, log["fail_verbs"], log["lines"])),
                "claims": claims}

    reason = (claims.get("status_no_op_reason") or "").lower()
    status_cut = claims.get("status_cutoff")
    # phrase match, not substring: "refreshed" contains "fresh" and a run that
    # actually wrote rows must not be read as self-certifying (selftest leg 3).
    certifies = ("panel fresh" in reason
                 or "covers complete" in reason
                 or "covers expected" in reason)
    if status_cut == tail and certifies:
        return {"verdict": "SELF_CERTIFIED_FRESH",
                "why": ("status says its own cutoff %s is complete, so it reads "
                        "as 'nothing to do' while the official day is %s" %
                        (status_cut, expected)),
                "claims": claims}

    return {"verdict": "BEHIND",
            "why": "panel tail %s < expected %s, no source failure logged" %
                   (tail, expected),
            "claims": claims}


def probe_lane(lane, root=ROOT, log_lines=DEFAULT_LOG_LINES):
    pat, sample, status_path, log_path = LANES[lane]
    expected = expected_bar_date(root)
    panel = panel_tail(pat, sample, root)
    status = read_status(os.path.join(root, status_path))
    log = log_terminal(os.path.join(root, log_path), log_lines)
    res = verdict_for(lane, panel, status, log, expected)
    res.update({"lane": lane, "panel": panel, "log": log,
                "expected": expected})
    return res


# ---------------------------------------------------------------- selftest

def _selftest():
    """Negative controls first: a guard must be shown to speak (r1282)."""
    ok = []
    exp = "2026-12-04"

    # 1. behind + failing log => SOURCE_DOWN, not STALE
    v = verdict_for("x",
                    {"files": 40, "read": 40, "tail": "2026-11-20",
                     "oldest_tail": "2026-11-20"},
                    {"cutoff": "2026-11-20",
                     "no_op_reason": "panel cutoff 2026-11-20 covers "
                                     "complete-bar date 2026-11-20"},
                    {"present": True, "lines": 40, "fail_verbs": 17,
                     "last_line": "page 4: RemoteDisconnected", "ok_verbs": 0},
                    exp)
    ok.append(("source_down_not_stale", v["verdict"] == "SOURCE_DOWN",
               v["verdict"]))
    ok.append(("source_down_words_have_no_STALE",
               "STALE" not in json.dumps(v), v["why"]))

    # 2. behind + quiet log + self-certifying status => SELF_CERTIFIED_FRESH
    v = verdict_for("x",
                    {"files": 40, "read": 40, "tail": "2026-11-20",
                     "oldest_tail": "2026-11-20"},
                    {"cutoff": "2026-11-20",
                     "no_op_reason": "no-op: panel fresh"},
                    {"present": False, "lines": 0, "fail_verbs": 0,
                     "last_line": None, "ok_verbs": 0},
                    exp)
    ok.append(("self_certified", v["verdict"] == "SELF_CERTIFIED_FRESH",
               v["verdict"]))

    # 3. behind + quiet log + honest status => BEHIND
    v = verdict_for("x",
                    {"files": 40, "read": 40, "tail": "2026-12-03",
                     "oldest_tail": "2026-12-03"},
                    {"cutoff": "2026-12-03", "no_op_reason": "refreshed"},
                    {"present": True, "lines": 10, "fail_verbs": 0,
                     "last_line": "wrote 12 symbols", "ok_verbs": 1},
                    exp)
    ok.append(("behind", v["verdict"] == "BEHIND", v["verdict"]))

    # 4. on time => PASS even when the log is noisy
    v = verdict_for("x",
                    {"files": 40, "read": 40, "tail": exp,
                     "oldest_tail": "2026-12-01"},
                    None,
                    {"present": True, "lines": 5, "fail_verbs": 5,
                     "last_line": "page 1: TimeoutError", "ok_verbs": 0},
                    exp)
    ok.append(("on_time_is_pass", v["verdict"] == "PASS", v["verdict"]))

    # 5. no calendar => UNMEASURABLE, never a green
    v = verdict_for("x",
                    {"files": 40, "read": 40, "tail": "2026-11-20",
                     "oldest_tail": "2026-11-20"},
                    None, {"present": False, "lines": 0, "fail_verbs": 0,
                           "last_line": None, "ok_verbs": 0}, None)
    ok.append(("no_calendar_is_unmeasurable",
               v["verdict"] == "UNMEASURABLE", v["verdict"]))

    # 6. a sample that read nothing must not become PASS
    v = verdict_for("x",
                    {"files": 40, "read": 0, "tail": None, "oldest_tail": None},
                    None, {"present": False, "lines": 0, "fail_verbs": 0,
                           "last_line": None, "ok_verbs": 0}, exp)
    ok.append(("empty_sample_is_unmeasurable",
               v["verdict"] == "UNMEASURABLE", v["verdict"]))

    bad = [name for name, passed, _ in ok if not passed]
    for name, passed, detail in ok:
        print("%-34s %s  %s" % (name, "PASS" if passed else "FAIL", detail))
    print("selftest: %d/%d" % (len(ok) - len(bad), len(ok)))
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("lane", nargs="?", help="lane name, or omit for all")
    ap.add_argument("--check", action="store_true",
                    help="exit 3 on any defect, 0 when all PASS")
    ap.add_argument("--json", help="write the report here (relative to repo)")
    ap.add_argument("--log-lines", type=int, default=DEFAULT_LOG_LINES)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    lanes = [args.lane] if args.lane else sorted(LANES)
    unknown = [ln for ln in lanes if ln not in LANES]
    if unknown:
        print("unknown lane(s): %s (known: %s)" % (unknown, sorted(LANES)))
        return 2

    rows = [probe_lane(ln, log_lines=args.log_lines) for ln in lanes]
    for r in rows:
        print("%-14s %-22s panel_tail=%s expected=%s files=%d/%d log_fail=%d/%d"
              % (r["lane"], r["verdict"], r["panel"]["tail"], r["expected"],
                 r["panel"]["read"], r["panel"]["files"],
                 r["log"]["fail_verbs"], r["log"]["lines"]))
        print("               why: %s" % r["why"])

    if args.json:
        path = args.json if os.path.isabs(args.json) \
            else os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"rows": rows, "expected": rows[0]["expected"]},
                      fh, ensure_ascii=False, indent=2)
        print("wrote %s" % os.path.relpath(path, ROOT))

    defects = [r["lane"] for r in rows if r["verdict"] != "PASS"]
    if args.check:
        return 3 if defects else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
