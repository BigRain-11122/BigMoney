#!/usr/bin/env python3
"""etf_book_rulers_after_livebook.py — re-check the three independent money rulers
after the live-book writer, so a new bar no longer leaves them a bar behind.

Why this leg exists (r2903)
---------------------------
The three independent rulers (`etf_book_ceiling_independent_ruler`,
`etf_book_kallow_independent_ruler`, `etf_book_thin_day_census`) read the newest
`docs/live_book/LIVE-BOOK-*.json`, which is written by `etf_book_ceo_page` — leg
287 of the chain. Their own legs sit at 19-21 because later legs (order capacity
gate, ceiling print fragility) quote the census face. So on the pass where the
live book advances one bar:

  * the early ruler legs see the previous live book (checks pass, nothing refreshes),
  * `etf_book_ceo_page` then publishes the new bar,
  * `etf_book_money_face_witness` (leg 572) finds the newest bar without the
    second/third voices and goes red `SIGNED_MONEY_FIELD_UNWITNESSED` — the
    r2901/r2902 red that had to be healed by hand with `--only`.

This leg sits immediately after `etf_book_ceo_page` (r2766 producer-before-
consumer). It runs each ruler's own `check` through the chain's `run_leg`
contract; a check that says STALE (non-zero + the word) pays the ruler's own
`run` refresh. Same-bar drift or an inconsistent face keeps its non-zero exit
and is reported, never hidden.

Exit codes: 0 = all three current (refreshed if needed); 1 = at least one
ruler check still non-zero after the catch-up (rc printed as-is).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def ruler_specs(py=None):
    """(name, check argv, refresh argv) for the three money rulers."""
    py = py or sys.executable
    names = (
        "etf_book_ceiling_independent_ruler",
        "etf_book_kallow_independent_ruler",
        "etf_book_thin_day_census",
    )
    out = []
    for n in names:
        script = os.path.join(ROOT, "scripts", n + ".py")
        out.append((n, [py, script, "check"], [py, script, "run"]))
    return out


def main():
    from Tools import s6_chain_bmc as C

    recs = []
    for name, check, refresh in ruler_specs():
        rec = C.run_leg(name, check, refresh)
        recs.append(rec)
    bad = [r for r in recs if r.get("rc") != 0]
    refreshed = [r["leg"] for r in recs if r.get("refreshed")]
    print("RULERS_AFTER_LIVEBOOK %d/%d rc0 refreshed=%s"
          % (len(recs) - len(bad), len(recs), ",".join(refreshed) or "none"))
    return 0 if not bad else 1


def selftest():
    """Offline: the leg's shape and the stale-pays/red-stays contract it reuses."""
    ok = 0
    fail = 0

    def leg(name, cond, detail=""):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL", name, detail, flush=True)

    specs = ruler_specs()
    leg("L1 three rulers in order",
        [s[0] for s in specs] == ["etf_book_ceiling_independent_ruler",
                                  "etf_book_kallow_independent_ruler",
                                  "etf_book_thin_day_census"],
        "%r" % ([s[0] for s in specs],))
    leg("L2 every ruler script exists and check precedes run",
        all(os.path.exists(s[1][1]) and s[1][2:] == ["check"] and s[2][2:] == ["run"]
            for s in specs),
        "%r" % (specs,))

    from Tools import s6_chain_bmc as C
    import tempfile
    py = sys.executable
    with tempfile.TemporaryDirectory() as td:
        flag = os.path.join(td, "refreshed.flag")
        probe = [py, "-c",
                 "import os,sys;print('ok' if os.path.exists(r'%s') else "
                 "'STALE: live book moved');sys.exit(0 if os.path.exists(r'%s') else 2)"
                 % (flag, flag)]
        refresh = [py, "-c", "open(r'%s','w').write('1')" % flag]
        rec = C.run_leg("fixture_ruler", probe, refresh, quiet=True)
        leg("L3 a STALE ruler pays its own refresh and returns 0",
            rec["rc"] == 0 and rec.get("refreshed", {}).get("rc") == 0, "%r" % (rec,))

        flag2 = os.path.join(td, "drift.flag")
        bad_probe = [py, "-c",
                     "import sys;print('CHECK FAILED: reading moved on the same bar');"
                     "sys.exit(3)"]
        bad_refresh = [py, "-c", "open(r'%s','w').write('1')" % flag2]
        rec2 = C.run_leg("fixture_drift", bad_probe, bad_refresh, quiet=True)
        leg("L4 same-bar drift stays red with the refresh unspent",
            rec2["rc"] == 3 and "refreshed" not in rec2 and not os.path.exists(flag2),
            "%r spent=%r" % (rec2, os.path.exists(flag2)))

    print("selftest: %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(selftest())
    sys.exit(main())
