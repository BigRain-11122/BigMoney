"""Is a per-name panel still being written, or has its collection settled?

Why this exists (r2479): the smoke leg "astock_resid_veto_layer (published
cutoff still matches the panel frontier)" went red with

    STALE panel moved within the same day: face recorded 0.451 of names at
    2026-12-04, sample now says 0.725

and every reader of that line would do the same thing -- rebuild the face.  The
panel was mid-collection (update_astock_daily.py refresh alive, 117 of 5,221
files written in the last ten minutes), so a rebuild would have published a veto
layer priced on three quarters of the names, and the next pass would have paid
for the same rebuild again.  r2379 already knew a panel can reach today's date
and still be half written; what was missing is the cheap question "is the writer
still running", so a stale face and a moving panel get different verbs.

This tool answers that question from the panel itself, without asking the
collector: the last bar of *every* file (tail read, no sampling -- the sampling
belongs to the face, which must also publish its own coverage), plus how many
files were written inside the recency window.

Verdicts (one word, and only one of them means "do not judge a face priced on
this panel"):

  WRITING      a file was written inside the window: the cross-section is moving
  QUIET_THIN   nothing written inside the window, but the modal bar covers <95%
               of names -- frozen but incomplete, a real defect / a thin day
  QUIET_FULL   nothing written inside the window and the modal bar covers >=95%
  UNMEASURABLE no files, or more than a tenth of them unreadable

Read-only: writes only the evidence file (default
results/panel_write_state.<machine>.json) and never touches the panel.
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PANEL = os.path.join("data", "astock_daily", "per")

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

FULL_SHARE = 0.95
MAX_UNREADABLE = 0.10


def machine_id() -> str:
    mid = os.environ.get("BIGMONEY_MACHINE")
    if mid:
        return mid
    try:
        with io.open(os.path.join(ROOT, "fleet", "machine.json"),
                     encoding="utf-8") as fh:
            return json.load(fh).get("machine_id") or "unknown"
    except (OSError, ValueError):
        return "unknown"


def last_bar(path: str, tail_bytes: int = 512):
    """First comma field of the last non-empty line, read from the tail only.

    Two things this has to get right, both caught by the selftest: a tail read
    can begin in the middle of a line (so the *last* split element is the answer,
    never the first, and one lone element means "grow the window and look
    again"), and a file that only holds a header must read as unreadable rather
    than as a bar literally called "date".
    """
    size = os.path.getsize(path)
    want = tail_bytes
    while True:
        start = max(0, size - want)
        with open(path, "rb") as fh:
            fh.seek(start)
            chunk = fh.read()
        lines = [l for l in chunk.decode("utf-8", "replace").splitlines()
                 if l.strip()]
        if not lines:
            return None
        if start > 0 and len(lines) == 1:
            if want >= size:
                return None
            want = min(size, want * 8)
            continue
        head = lines[-1].split(",")[0].strip()
        return head if _DATE.match(head) else None


def scan(panel: str, window_min: int = 10, now: float | None = None,
         tail_bytes: int = 512) -> dict:
    now = time.time() if now is None else now
    paths = sorted(glob.glob(os.path.join(panel, "*.csv")))
    counts: dict[str, int] = {}
    unreadable = 0
    ages: list[float] = []
    for p in paths:
        try:
            bar = last_bar(p, tail_bytes)
            age = now - os.path.getmtime(p)
        except OSError:
            unreadable += 1
            continue
        ages.append(age)
        if bar is None:
            unreadable += 1
            continue
        counts[bar] = counts.get(bar, 0) + 1

    names = len(paths)
    window_s = window_min * 60.0
    written_window = sum(1 for a in ages if a <= window_s)
    written_hour = sum(1 for a in ages if a <= 3600.0)
    newest = min(ages) if ages else None

    try:
        label = os.path.relpath(os.path.abspath(panel), ROOT)
    except ValueError:  # a temp panel on another drive: keep it absolute
        label = os.path.abspath(panel)
    out = {
        "panel": label.replace("\\", "/"),
        "names": names,
        "unreadable": unreadable,
        "cutoffs": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
        "window_min": window_min,
        "newest_write_age_s": None if newest is None else round(newest, 1),
        "written_in_window": written_window,
        "written_last_hour": written_hour,
        "write_rate_per_min": round(written_hour / 60.0, 2),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
    }
    readable = names - unreadable
    if not names or readable <= 0 or unreadable > MAX_UNREADABLE * names:
        out["verdict"] = "UNMEASURABLE"
        out["reason"] = ("no files under the panel" if not names else
                         "%d of %d names unreadable" % (unreadable, names))
        out["modal_bar"] = None
        out["share_at_modal"] = None
        out["missing_at_modal"] = None
        out["eta_min"] = None
        return out

    modal, modal_n = max(counts.items(), key=lambda kv: kv[1])
    share = modal_n / readable
    missing = readable - modal_n
    out["modal_bar"] = modal
    out["share_at_modal"] = round(share, 4)
    out["missing_at_modal"] = missing
    rate = written_hour / 60.0
    out["eta_min"] = (round(missing / rate, 1)
                      if missing and rate > 0 else (None if not missing else None))

    if written_window > 0:
        out["verdict"] = "WRITING"
        out["reason"] = ("%d file(s) written in the last %d min (newest %.0fs "
                         "ago); %s covers %.1f%% of %d names"
                         % (written_window, window_min, newest or 0.0, modal,
                            100.0 * share, readable))
        return out
    if share >= FULL_SHARE:
        out["verdict"] = "QUIET_FULL"
        out["reason"] = ("nothing written in the last %d min; %s covers %.1f%% "
                         "of %d names" % (window_min, modal, 100.0 * share, readable))
        return out
    out["verdict"] = "QUIET_THIN"
    out["reason"] = ("nothing written in the last %d min and %s covers only "
                     "%.1f%% of %d names" % (window_min, modal, 100.0 * share,
                                             readable))
    return out


# ------------------------------------------------------------------ selftest
def _mkpanel(root: str, days: list[str], age_s: list[float], now: float,
             long_tail: bool = False) -> str:
    d = os.path.join(root, "per")
    os.makedirs(d, exist_ok=True)
    for i, day in enumerate(days):
        p = os.path.join(d, "%06d.csv" % (i + 1))
        pad = "x" * 600 if long_tail else "y"
        with io.open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write("date,open,high,low,close,volume,amount\n")
            fh.write("2026-01-02,1,1,1,1,1,%s\n" % pad)
            fh.write("%s,1,1,1,1,1,%s\n" % (day, pad))
        t = now - age_s[i]
        os.utime(p, (t, t))
    return d


def selftest() -> int:
    fails: list[str] = []

    def check(name, cond, detail=""):
        if not cond:
            fails.append("%s %s" % (name, detail))

    now = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        # L1: a file written inside the window -> WRITING, even when the modal
        # bar already covers everything (a rewrite pass still means "moving").
        full = ["2026-12-04"] * 20
        ages = [7200.0] * 19 + [30.0]
        d = _mkpanel(os.path.join(tmp, "l1"), full, ages, now)
        r = scan(d, window_min=10, now=now)
        check("L1 fresh write -> WRITING", r["verdict"] == "WRITING", r["verdict"])
        check("L1b full coverage named", abs(r["share_at_modal"] - 1.0) < 1e-9,
              r["share_at_modal"])
        check("L1c no eta when nothing is missing", r["eta_min"] is None, r["eta_min"])

        # L2: quiet and complete -> QUIET_FULL
        d = _mkpanel(os.path.join(tmp, "l2"), full, [3600.0] * 20, now)
        r = scan(d, window_min=10, now=now)
        check("L2 quiet+full -> QUIET_FULL", r["verdict"] == "QUIET_FULL", r["verdict"])

        # L3: quiet but half the names stop a day earlier -> QUIET_THIN
        half = ["2026-12-04"] * 10 + ["2026-12-03"] * 10
        d = _mkpanel(os.path.join(tmp, "l3"), half, [3600.0] * 20, now)
        r = scan(d, window_min=10, now=now)
        check("L3 quiet+thin -> QUIET_THIN", r["verdict"] == "QUIET_THIN", r["verdict"])
        check("L3b share counted on the modal bar",
              abs(r["share_at_modal"] - 0.5) < 1e-9, r["share_at_modal"])
        check("L3c missing counts the laggards", r["missing_at_modal"] == 10,
              r["missing_at_modal"])

        # L3d: WRITING + a thin cross-section gives an ETA, and the ETA is the
        # missing names over the observed write rate (12/min here).
        d = _mkpanel(os.path.join(tmp, "l3d"), half, [600.0] * 20, now)
        r = scan(d, window_min=10, now=now)
        check("L3d writing+thin -> WRITING", r["verdict"] == "WRITING", r["verdict"])
        check("L3e eta = missing / rate", r["eta_min"] is not None and
              abs(r["eta_min"] - 10 / (20 / 60.0)) < 1e-6, r["eta_min"])

        # L4: empty panel -> UNMEASURABLE, never a zero share
        empty = os.path.join(tmp, "l4")
        os.makedirs(empty, exist_ok=True)
        r = scan(empty, now=now)
        check("L4 empty -> UNMEASURABLE", r["verdict"] == "UNMEASURABLE", r["verdict"])
        check("L4b no share is invented", r["share_at_modal"] is None, r["share_at_modal"])

        # L5: a panel of header-only files is unreadable, not "0% thin"
        d = _mkpanel(os.path.join(tmp, "l5"), ["2026-12-04"] * 12, [60.0] * 12, now)
        for p in glob.glob(os.path.join(d, "*.csv"))[:6]:
            with io.open(p, "w", encoding="utf-8") as fh:
                fh.write("date,open,high,low,close\n")
        r = scan(d, window_min=10, now=now)
        check("L5 half unreadable -> UNMEASURABLE",
              r["verdict"] == "UNMEASURABLE", r["verdict"])

        # L6: the tail read starts mid-line and must still return the last bar
        d = _mkpanel(os.path.join(tmp, "l6"), ["2026-12-04"] * 5, [3600.0] * 5, now,
                     long_tail=True)
        p = sorted(glob.glob(os.path.join(d, "*.csv")))[0]
        check("L6 long last line still parsed", last_bar(p, 512) == "2026-12-04",
              last_bar(p, 512))
        r = scan(d, window_min=10, now=now)
        check("L6b long lines do not read as unreadable", r["unreadable"] == 0,
              r["unreadable"])

        # L7: the window is the caller's, not a constant -- the same panel is
        # WRITING at 10 min and QUIET_FULL at 0 min.
        d = _mkpanel(os.path.join(tmp, "l7"), full, [7200.0] * 19 + [30.0], now)
        check("L7 window 0 -> not writing",
              scan(d, window_min=0, now=now)["verdict"] == "QUIET_FULL",
              scan(d, window_min=0, now=now)["verdict"])

    total = 18
    if fails:
        print("SELFTEST FAILED %d/%d" % (len(fails), total))
        for f in fails:
            print("  FAIL %s" % f)
        return 1
    print("SELFTEST PASS %d/%d" % (total, total))
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv or "selftest" in argv:
        return selftest()

    panel = DEFAULT_PANEL
    window = 10
    dst = os.path.join(ROOT, "results",
                       "panel_write_state.%s.json" % machine_id())
    for a in argv:
        if a.startswith("--panel="):
            panel = a.split("=", 1)[1]
        elif a.startswith("--window-min="):
            window = int(a.split("=", 1)[1])
        elif a.startswith("--json="):
            dst = os.path.join(ROOT, a.split("=", 1)[1])

    if not os.path.isabs(panel):
        panel = os.path.join(ROOT, panel)
    if not os.path.isdir(panel):
        print("UNMEASURABLE no such panel directory: %s" % panel)
        return 2

    r = scan(panel, window_min=window)
    r["machine"] = machine_id()
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with io.open(dst, "w", encoding="utf-8") as fh:
        json.dump(r, fh, ensure_ascii=False, indent=1)
    print("PANEL-WRITE-STATE %s names=%d modal=%s share=%.3f written_%dmin=%d "
          "eta_min=%s -> %s"
          % (r["verdict"], r["names"], r["modal_bar"],
             r["share_at_modal"] or 0.0, window, r["written_in_window"],
             r["eta_min"], os.path.relpath(dst, ROOT)))
    print("  " + r["reason"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
