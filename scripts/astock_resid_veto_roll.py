#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Residual veto as a *stretch*: is 2026's weakness a trough, or a new level?

r2519-r2524 measured the residual-veto edge one calendar slice at a time and
found small-cap net B-A living at +0.32pp/period with 2026 the one year that
cannot be separated from zero (+0.1040pp gross, t=0.63; +0.0774pp net).
r2526 went upstream and found the ranking's own IC in the same trough
(-0.0112, t=-0.35) with the two halves nearly identical -- an oscillation.

Every one of those faces reports a *year*. "2026 is weak" is then a statement
about a calendar bucket whose length is an accident of the calendar, and the
reader's real question -- **is a stretch this weak normal, or is this the
weakest it has ever been?** -- has no year-shaped answer.

This face keeps the same grid (non-overlapping 20 days, small-cap tercile,
net of 2*8bp*turnover from ``astock_resid_veto_year_cost.build_series``) and
slides a window of W periods over it.  It answers three things:

  * where the CURRENT W-period stretch sits in the distribution of every
    comparable historical stretch of the same length (mid-rank percentile);
  * how long a stretch this weak has ever lasted before (longest run of
    consecutive W-period stretches at or below the current level);
  * what happened in the W periods *after* history's comparably weak
    stretches (thin, labelled with n -- a wait-or-drop hint, never a verdict).

Statistical honesty, stated before any number is read (r2520: overlapping
windows are not samples):

  * Percentiles are computed on **non-overlapping blocks** -- starts at
    multiples of W -- so each comparable stretch is a distinct set of periods.
  * A block that shares any period with the current window is **excluded** from
    the comparison (a stretch cannot be its own history).
  * Rolling (every start) statistics are reported alongside for shape, and are
    labelled ``basis: rolling`` so nobody reads a description as a p-value.

Judgement (frozen here), on the primary window (W = 6 periods, ~120 trading
days):

  * EDGE_CURRENTLY_NEGATIVE -- current window net B-A <= 0: the rule is losing
                               money right now, whatever history says.
  * UNUSUAL_WEAKNESS        -- current window > 0 but its mid-rank percentile
                               among comparable blocks is < 0.10: weaker than
                               90% of the history it can be compared against.
  * WITHIN_NORMAL_TROUGH    -- current window > 0 and percentile >= 0.10: a
                               stretch this weak has happened this often before.
  * INSUFFICIENT_HISTORY    -- fewer than MIN_BLOCKS comparable blocks: the
                               panel is too short to rank a stretch at all.

Usage
-----
    python scripts/astock_resid_veto_roll.py run
    python scripts/astock_resid_veto_roll.py check
    python scripts/astock_resid_veto_roll.py selftest
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from astock_resid_reversal_probe import load_panel  # noqa: E402
from astock_resid_veto_year_cost import (  # noqa: E402
    HOLD,
    STRIDE,
    _tstat,
    build_series,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_roll.json")
REF = os.path.join(ROOT, "results", "astock_resid_veto_year_cost.json")
WINDOW = 6           # primary stretch length, in 20-day periods (~120 sessions)
WINDOWS_ALT = (4, 10)
MIN_BLOCKS = 4       # fewer comparable blocks than this = cannot rank a stretch
MIN_PERIODS = 12
EPS = 1e-9


def block_starts(n: int, w: int):
    """Non-overlapping block starts -- every block owns exactly ``w`` periods."""
    return list(range(0, n - w + 1, w))


def comparable_blocks(means, n: int, w: int):
    """Block means that do not share a single period with the current window.

    The current window is ``rows[n-w:n]``.  A block ``[s, s+w)`` overlaps it iff
    ``s + w > n - w``.  Excluding the self-overlapping block is the difference
    between "how weak is this compared to history" and "how weak is this
    compared to itself" (r2520's phase family).
    """
    keep = []
    for k, s in enumerate(block_starts(n, w)):
        if s + w <= n - w:
            keep.append({"start": s, "end": s + w, "mean": means[k]})
    return keep


def rank_of(value: float, hist):
    """Mid-rank percentile: ties count half, so a flat panel ranks at 0.50."""
    vals = [h["mean"] for h in hist]
    if not vals:
        return None, 0, 0
    weaker = sum(1 for v in vals if v < value - EPS)
    tie = sum(1 for v in vals if abs(v - value) <= EPS)
    return (weaker + 0.5 * tie) / float(len(vals)), weaker, tie


def mean_t(vals):
    m, _se, t = _tstat(np.asarray(vals, dtype=np.float64))
    return m, t


def longest_run(values, threshold):
    """Longest run of consecutive entries <= threshold (strictly below by EPS)."""
    best = cur = 0
    for v in values:
        if v <= threshold - EPS:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def stretch_stats(rows, w: int):
    """Everything the reader needs for one window length."""
    n = len(rows)
    if n < w + w:  # need at least one comparable block besides the current
        return None
    net = [r["net_pp"] for r in rows]
    gross = [r["gross_pp"] for r in rows]
    starts = block_starts(n, w)
    block_means = [float(np.mean(net[s:s + w])) for s in starts]
    hist = comparable_blocks(block_means, n, w)
    cur_vals = net[n - w:]
    cur_mean, cur_t = mean_t(cur_vals)
    pct, weaker, tie = rank_of(cur_mean, hist)
    rolling = [float(np.mean(net[i:i + w])) for i in range(0, n - w + 1)]
    out = {
        "window": w,
        "current": {
            "first_date": rows[n - w]["date"],
            "last_date": rows[-1]["date"],
            "periods": w,
            "net_pp": cur_mean,
            "gross_pp": float(np.mean(gross[n - w:])),
            "t": cur_t,
        },
        "history": {
            "basis": "non_overlapping_blocks",
            "blocks_total": len(starts),
            "blocks_comparable": len(hist),
            "block_means": [h["mean"] for h in hist],
            "block_first_dates": [rows[h["start"]]["date"] for h in hist],
            "median": float(np.median([h["mean"] for h in hist])) if hist else None,
            "p10": float(np.percentile([h["mean"] for h in hist], 10)) if hist else None,
            "max": float(np.max([h["mean"] for h in hist])) if hist else None,
        },
        "rank": {"pct": pct, "weaker_blocks": weaker, "tie_blocks": tie},
        "streak": {
            "longest_weak_blocks": longest_run([h["mean"] for h in hist], cur_mean),
            "longest_negative_blocks": longest_run(
                [h["mean"] for h in hist], 0.0),
            "longest_weak_rolling": longest_run(rolling, cur_mean),
        },
        "rolling": {
            "basis": "every_start_overlapping",
            "n": len(rolling),
            "median": float(np.median(rolling)) if rolling else None,
            "min": float(np.min(rolling)) if rolling else None,
            "share_above_zero": float(np.mean([v > 0 for v in rolling]))
            if rolling else None,
        },
        "recovery_after_similar": recovery_after_similar(net, starts, w, cur_mean),
    }
    return out


def recovery_after_similar(net, starts, w, level):
    """What the NEXT w periods did after blocks at/below today's level.

    Explicitly thin and explicitly forward: n is printed next to the mean, and
    this number is never used by the verdict.
    """
    nxt = []
    for s in starts:
        if s + w > len(net) - w:
            continue  # no complete forward window available
        blk = float(np.mean(net[s:s + w]))
        if blk <= level - EPS or abs(blk - level) <= EPS:
            nxt.append(float(np.mean(net[s + w:s + 2 * w])))
    if not nxt:
        return {"n": 0, "mean_next_pp": None, "positive_share": None}
    return {
        "n": len(nxt),
        "mean_next_pp": float(np.mean(nxt)),
        "positive_share": float(np.mean([v > 0 for v in nxt])),
    }


def verdict(stats):
    """Frozen judgement on the primary window (never on the alt windows)."""
    if stats is None:
        return "INSUFFICIENT_HISTORY", {"reason": "panel shorter than two windows"}
    cur = stats["current"]["net_pp"]
    pct = stats["rank"]["pct"]
    nb = stats["history"]["blocks_comparable"]
    detail = {
        "window": stats["window"],
        "current_net_pp": cur,
        "current_t": stats["current"]["t"],
        "pct": pct,
        "blocks_comparable": nb,
        "streak_weak_blocks": stats["streak"]["longest_weak_blocks"],
    }
    if nb < MIN_BLOCKS:
        return "INSUFFICIENT_HISTORY", dict(detail, reason="too few comparable blocks")
    if cur is None or cur <= 0.0:
        return "EDGE_CURRENTLY_NEGATIVE", detail
    if pct is not None and pct < 0.10:
        return "UNUSUAL_WEAKNESS", detail
    return "WITHIN_NORMAL_TROUGH", detail


def reference_cutoff():
    """Cutoff of the upstream face this one extends (a JSON read, ~0s)."""
    try:
        with open(REF, "r", encoding="utf-8") as fh:
            return json.load(fh).get("evidence_cutoff")
    except (OSError, ValueError):
        return None


def load_face(path=None):
    with open(path or OUT, "r", encoding="utf-8") as fh:
        return json.load(fh)


def cmd_check() -> int:
    face = load_face()
    have = face.get("panel", {}).get("last")
    ref = reference_cutoff()
    if ref and have and have < ref:
        print("STALE face cutoff %s behind upstream reference %s -- rerun `run`"
              % (have, ref))
        return 3
    if not ref:
        print("freshness unjudged: upstream reference missing")
    d = face.get("verdict_detail", {}) or {}
    print("CHECK_OK verdict=%s W=%s net=%spp t=%s pct=%s blocks=%s streak=%s"
          % (face.get("verdict"), d.get("window"),
             "%.4f" % d["current_net_pp"] if d.get("current_net_pp") is not None else "n/a",
             "%.2f" % d["current_t"] if d.get("current_t") is not None else "n/a",
             "%.2f" % d["pct"] if d.get("pct") is not None else "n/a",
             d.get("blocks_comparable"),
             d.get("streak_weak_blocks")))
    return 0


# ---------------------------------------------------------------- selftest
def _rows_from(vals):
    return [{"date": "2021-%02d-01" % (i % 12 + 1), "gross_pp": v, "net_pp": v,
             "cost_pp": 0.0, "turnover_b": 0.5, "turnover_a": 0.5}
            for i, v in enumerate(vals)]


def selftest() -> int:
    ok = 0
    total = 0

    def chk(cond, name, detail=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("FAIL %s %s" % (name, detail))

    # L1 -- window counts: blocks are disjoint, rolling overlaps one per period
    chk(block_starts(20, 6) == [0, 6, 12], "L1 blocks only full, disjoint",
        str(block_starts(20, 6)))
    chk(len(range(0, 20 - 6 + 1)) == 15, "L1b rolling has n-w+1 starts")

    # L2 -- a flat panel ranks at the mid-rank, and t is None not inf (r2475)
    flat = _rows_from([0.30] * 36)
    s2 = stretch_stats(flat, 6)
    chk(abs(s2["rank"]["pct"] - 0.5) < 1e-12, "L2 flat panel -> pct 0.50",
        str(s2["rank"]["pct"]))
    chk(s2["current"]["t"] is None, "L2b zero variance -> t is None", str(s2["current"]["t"]))
    chk(verdict(s2)[0] == "WITHIN_NORMAL_TROUGH",
        "L2c flat positive -> WITHIN_NORMAL_TROUGH", verdict(s2)[0])

    # L3 -- the current block is excluded from its own comparison
    s3 = stretch_stats(_rows_from([0.3] * 18), 6)
    chk(s3["history"]["blocks_total"] == 3, "L3 three full blocks for n=18,w=6",
        str(s3["history"]["blocks_total"]))
    chk(s3["history"]["blocks_comparable"] == 2,
        "L3b self-overlapping block excluded from history",
        str(s3["history"]["blocks_comparable"]))

    # L4 -- a monotonically decaying edge: current stretch is the weakest ever
    #      (kept positive, so the percentile -- not the sign -- is what speaks)
    decay = _rows_from([0.60 - 0.01 * i for i in range(36)])
    v4, d4 = verdict(stretch_stats(decay, 6))
    chk(v4 == "UNUSUAL_WEAKNESS", "L4 straight decay -> UNUSUAL_WEAKNESS", v4)
    chk(d4["pct"] == 0.0, "L4b percentile 0 when nothing was ever weaker", str(d4["pct"]))

    # L5 -- current window non-positive outranks any percentile claim
    neg = _rows_from([0.4] * 30 + [-0.1] * 6)
    v5, _ = verdict(stretch_stats(neg, 6))
    chk(v5 == "EDGE_CURRENTLY_NEGATIVE", "L5 non-positive now -> EDGE_CURRENTLY_NEGATIVE", v5)

    # L6 -- two earlier stretches at today's level: still a normal trough
    mixed = _rows_from([0.4] * 6 + [0.05] * 12 + [0.4] * 12 + [0.05] * 6)
    v6, d6 = verdict(stretch_stats(mixed, 6))
    chk(v6 == "WITHIN_NORMAL_TROUGH", "L6 a single weak stretch is normal", v6)
    chk(d6["streak_weak_blocks"] >= 0, "L6b streak reported", str(d6["streak_weak_blocks"]))

    # L7 -- thin history cannot rank a stretch
    thin = _rows_from([0.3] * 12)
    v7, _ = verdict(stretch_stats(thin, 6))
    chk(v7 == "INSUFFICIENT_HISTORY", "L7 thin panel -> INSUFFICIENT_HISTORY", v7)

    # L8 -- longest_run counts consecutive, resets on a break
    chk(longest_run([0.1, 0.1, 0.9, 0.1], 0.2) == 2, "L8 run counting", "")
    chk(longest_run([0.5, 0.5], 0.2) == 0, "L8b nothing below threshold -> 0", "")

    # L9 -- recovery is measured only where a full forward window exists
    rec = recovery_after_similar([0.1] * 24, block_starts(24, 6), 6, 0.1)
    chk(rec["n"] == 3, "L9 forward window only where it exists", str(rec["n"]))

    # L10 -- a face older than its reference says STALE; missing ref is unjudged
    global OUT, REF
    import contextlib
    import io
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="vetoroll_")
    tmp = os.path.join(tmpdir, "face.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"panel": {"last": "2026-12-04"},
                   "verdict": "WITHIN_NORMAL_TROUGH",
                   "verdict_detail": {"window": 6, "current_net_pp": 0.1,
                                      "current_t": 1.0, "pct": 0.5,
                                      "blocks_comparable": 8,
                                      "streak_weak_blocks": 0}}, fh)
    newer = os.path.join(tmpdir, "ref.json")
    with open(newer, "w", encoding="utf-8") as fh:
        json.dump({"evidence_cutoff": "2026-12-05"}, fh)
    old_out, old_ref = OUT, REF
    try:
        OUT, REF = tmp, newer
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_check()
        chk(rc == 3 and "STALE" in buf.getvalue(),
            "L10 face behind reference prints STALE and returns 3")
        REF = os.path.join(tmpdir, "missing.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc2 = cmd_check()
        chk(rc2 == 0 and "unjudged" in buf.getvalue(),
            "L10b missing reference is unjudged (rc0 with the word)")
    finally:
        OUT, REF = old_out, old_ref

    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return cmd_check()

    dates, symbols, close, amount, shares = load_panel()
    rows = build_series(dates, symbols, close, amount, shares)
    if len(rows) < MIN_PERIODS:
        print("no rebalances -- panel empty or gates too tight")
        return 2

    primary = stretch_stats(rows, WINDOW)
    alt = {}
    for w in WINDOWS_ALT:
        st = stretch_stats(rows, w)
        if st is not None:
            alt[str(w)] = {"current_net_pp": st["current"]["net_pp"],
                           "t": st["current"]["t"],
                           "pct": st["rank"]["pct"],
                           "blocks_comparable": st["history"]["blocks_comparable"]}
    v, detail = verdict(primary)
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_roll",
        "spec": {
            "hold": HOLD,
            "stride": STRIDE,
            "window": WINDOW,
            "alt_windows": list(WINDOWS_ALT),
            "min_blocks": MIN_BLOCKS,
            "statistic": "net B-A per non-overlapping 20d rebalance, small-cap tercile",
            "percentile": "mid-rank over non-overlapping blocks that share no period "
                          "with the current window",
            "engine": "astock_resid_veto_year_cost.build_series (no re-implementation)",
        },
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1]},
        "rebalances": len(rows),
        "summary": {"primary": primary, "alt": alt},
        "series": [{"date": r["date"], "gross_pp": r["gross_pp"],
                    "net_pp": r["net_pp"], "turnover_b": r["turnover_b"]}
                   for r in rows],
        "verdict": v,
        "verdict_detail": detail,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    cur = primary["current"] if primary else None
    print("verdict=%s  W=%d  periods=%d  %s..%s" % (
        v, WINDOW, len(rows),
        rows[0]["date"], rows[-1]["date"]))
    if cur:
        print("  current stretch net %+.4fpp t=%s  pct=%.2f (blocks=%d, weaker=%d, tie=%d)"
              % (cur["net_pp"], "%.2f" % cur["t"] if cur["t"] is not None else "n/a",
                 primary["rank"]["pct"], primary["history"]["blocks_comparable"],
                 primary["rank"]["weaker_blocks"], primary["rank"]["tie_blocks"]))
        print("  history block median %+.4fpp  p10 %+.4fpp  max %+.4fpp"
              % (primary["history"]["median"] or 0.0,
                 primary["history"]["p10"] or 0.0,
                 primary["history"]["max"] or 0.0))
        print("  longest stretch at/below today: %d blocks (%d rolling windows)"
              % (primary["streak"]["longest_weak_blocks"],
                 primary["streak"]["longest_weak_rolling"]))
        rec = primary["recovery_after_similar"]
        print("  after similar stretches (n=%d): next %d periods %+.4fpp, positive %s"
              % (rec["n"], WINDOW,
                 rec["mean_next_pp"] if rec["mean_next_pp"] is not None else float("nan"),
                 "%.0f%%" % (100 * rec["positive_share"]) if rec["positive_share"] is not None else "n/a"))
    for w in sorted(alt, key=int):
        a = alt[w]
        print("  W=%-3s current %+.4fpp t=%-6s pct=%.2f" % (
            w, a["current_net_pp"] or 0.0,
            "%.2f" % a["t"] if a["t"] is not None else "n/a",
            a["pct"] if a["pct"] is not None else float("nan")))
    print("detail %s" % json.dumps(detail, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
