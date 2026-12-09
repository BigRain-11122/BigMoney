"""Is a published face stale because its panel moved *inside the same day*?

r2379 named the case for astock_resid_veto_layer: a date-only probe cannot tell
a finished panel from one that is 9% written, so the face grew a coverage face
and now says STALE.  book_mix_resid_placebo has the same shape of input but its
``check`` only compares the two cutoff *dates* -- when the panel fills further
under the same cutoff it re-derives a different Sharpe and prints
``CHECK FAILED`` where the honest word is ``STALE`` (r2611: the fingerprint and
the comparison have to use the same ruler).

This probe is read-only.  It compares the input snapshot a published face
carried against the input snapshot the upstream would produce right now, and
names the difference per key:

    UNMOVED              every compared key is identical
    SAME_DAY_MOVEMENT    cutoff dates identical, coverage/tail keys moved
    NEW_DAY              a cutoff date itself moved (an ordinary STALE)
    UPSTREAM_UNREADABLE  the upstream could not be re-read (not a verdict)

Usage:
    python Tools/same_day_panel_move_probe.py run
    python Tools/same_day_panel_move_probe.py selftest

Writes results/same_day_panel_move.bm-c.json.  Never touches a published face.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT = os.path.join(ROOT, "results", "same_day_panel_move.bm-c.json")
PLACEBO = os.path.join(ROOT, "results", "book_mix_resid_placebo.json")

# The keys the upstream snapshot already carries.  The date pair is what the
# placebo check compares today; the rest are the coverage ruler it ignores.
DATE_KEYS = ("resid_cutoff", "etf_cutoff")
COVERAGE_KEYS = ("resid_panel_tail", "etf_panel_tail", "etf_universe", "etf_flips_repaired")


def classify(mine: dict, now: dict) -> tuple[str, dict]:
    """Pure classifier -- no IO, so the selftest can pin every branch."""
    if not mine or not now:
        return "UPSTREAM_UNREADABLE", {"missing": "snapshot" if not now else "face inputs"}

    date_diff, cov_diff, same = {}, {}, {}
    for key in DATE_KEYS + COVERAGE_KEYS:
        a, b = mine.get(key), now.get(key)
        if key not in mine and key not in now:
            continue
        if a == b:
            same[key] = a
            continue
        if key in DATE_KEYS:
            date_diff[key] = {"face": a, "now": b}
        else:
            cov_diff[key] = {"face": a, "now": b}

    if date_diff:
        return "NEW_DAY", {"date_diff": date_diff, "coverage_diff": cov_diff, "same": same}
    if cov_diff:
        return "SAME_DAY_MOVEMENT", {"date_diff": {}, "coverage_diff": cov_diff, "same": same}
    return "UNMOVED", {"date_diff": {}, "coverage_diff": {}, "same": same}


def _now_inputs() -> dict:
    import book_mix_resid_etf as MIX  # one engine, not a second one

    _periods, _curve, inputs = MIX.load_pair()
    return inputs


def _resid_fingerprint() -> dict:
    """The ruler the input snapshot is missing.

    ``inputs.resid_cutoff`` is the *upstream face's* published cutoff, not the
    last period this face actually consumes -- on 2026-12-09 the cut was
    2026-12-08 while the 73-period window ended 2026-10-14.  Nothing in the
    snapshot describes those 73 numbers, so a panel backfill that rewrites
    history changes the re-derived Sharpe without moving a single key the
    ``check`` compares (r2611: same ruler both sides, or the red never clears).
    """
    import hashlib

    import book_mix_resid_etf as MIX

    periods, _panel_dates = MIX.resid_periods()
    if not periods:
        return {"n": 0, "sha256": None, "first": None, "last": None}
    blob = "\n".join("%s|%s|%.12f" % (p[0], p[1], float(p[2])) for p in periods)
    return {
        "n": len(periods),
        "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16],
        "first": str(periods[0][0]),
        "last": str(periods[-1][1]),
    }


def run() -> int:
    if not os.path.exists(PLACEBO):
        print("face absent: %s -- nothing to compare" % os.path.relpath(PLACEBO, ROOT))
        return 2
    with open(PLACEBO, encoding="utf-8") as fh:
        face = json.load(fh)
    mine = face.get("inputs") or {}
    try:
        now = _now_inputs()
        err = None
    except Exception as exc:  # surfaced, not swallowed
        now, err = {}, "%s: %s" % (type(exc).__name__, exc)

    try:
        resid_fp = _resid_fingerprint()
        fp_err = None
    except Exception as exc:  # surfaced, not swallowed
        resid_fp, fp_err = {}, "%s: %s" % (type(exc).__name__, exc)

    verdict, detail = classify(mine, now)
    # The published observed row is what the check compares against; if the
    # inputs snapshot is UNMOVED yet the face's own number no longer re-derives,
    # the snapshot is blind to an axis that moved -- name that, do not blame the
    # panel or the reader.
    observed = ((face.get("control") or {}).get("observed") or {}).get("best_mix_sharpe")
    blind_spot = None
    if verdict == "UNMOVED" and observed is not None and "resid_panel_tail" in mine:
        blind_spot = {
            "observed_on_face": observed,
            "snapshot_keys": sorted(mine.keys()),
            "missing_axis": "resid_periods (73 consumed periods; cutoff is the upstream face's, not this window's)",
            "resid_fingerprint_now": resid_fp,
            "how_to_tell": ("re-run this face's own check: if it still reports a different "
                            "observed value while this probe says UNMOVED, the difference "
                            "lives in the series, not in the cutoff pair"),
        }

    payload = {
        "schema": "same-day-panel-move/v1",
        "kind": "same_day_panel_move_probe",
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "face": os.path.relpath(PLACEBO, ROOT),
        "face_generated": face.get("generated"),
        "verdict": verdict,
        "detail": detail,
        "blind_spot": blind_spot,
        "resid_fingerprint": resid_fp,
        "resid_fingerprint_error": fp_err,
        "upstream_error": err,
        "method": ("compare the input snapshot the face carried against the snapshot the "
                   "upstream produces now; a cutoff date that did not move while the "
                   "coverage keys did means the panel filled inside the same day (r2379), "
                   "which is a STALE input, not a contradiction (r2611)"),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    print("verdict=%s" % verdict)
    for key, d in (detail.get("date_diff") or {}).items():
        print("  date     %-18s %s -> %s" % (key, d["face"], d["now"]))
    for key, d in (detail.get("coverage_diff") or {}).items():
        print("  coverage %-18s %s -> %s" % (key, d["face"], d["now"]))
    if verdict == "SAME_DAY_MOVEMENT":
        print("  => the honest word for this face is STALE; re-run publish, do not call it a contradiction")
    if blind_spot:
        print("  BLIND SPOT: snapshot UNMOVED but the face carries observed=%s" % blind_spot["observed_on_face"])
        print("    missing axis: %s" % blind_spot["missing_axis"])
        print("    resid fingerprint now: n=%s sha=%s last=%s"
              % (resid_fp.get("n"), resid_fp.get("sha256"), resid_fp.get("last")))
    if err:
        print("  upstream unreadable: %s" % err)
    if fp_err:
        print("  resid fingerprint unreadable: %s" % fp_err)
    return 0


def selftest() -> int:
    base = {"resid_cutoff": "2026-12-08", "etf_cutoff": "2026-12-08",
            "resid_panel_tail": "2026-12-08", "etf_panel_tail": "2026-12-08",
            "etf_universe": 1653, "etf_flips_repaired": 134}
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    leg("L1 identical snapshots -> UNMOVED", classify(base, dict(base))[0] == "UNMOVED")

    hard = dict(base)
    hard["etf_universe"] = 1657
    v, d = classify(base, hard)
    leg("L2 same cutoff, universe grew -> SAME_DAY_MOVEMENT",
        v == "SAME_DAY_MOVEMENT" and "etf_universe" in d["coverage_diff"],
        v)
    leg("L3 same-day movement names no date diff", d["date_diff"] == {})

    tail = dict(base)
    tail["etf_panel_tail"] = "2026-12-09"
    v, d = classify(base, tail)
    leg("L4 same cutoff, panel tail advanced -> SAME_DAY_MOVEMENT",
        v == "SAME_DAY_MOVEMENT" and "etf_panel_tail" in d["coverage_diff"], v)

    day = dict(base)
    day["etf_cutoff"] = "2026-12-09"
    day["etf_panel_tail"] = "2026-12-09"
    v, d = classify(base, day)
    leg("L5 cutoff moved -> NEW_DAY (an ordinary STALE)", v == "NEW_DAY", v)
    leg("L6 new day also reports the coverage it carried with it",
        "etf_panel_tail" in d["coverage_diff"])

    leg("L7 empty upstream -> UPSTREAM_UNREADABLE", classify(base, {})[0] == "UPSTREAM_UNREADABLE")
    leg("L8 empty face -> UPSTREAM_UNREADABLE", classify({}, base)[0] == "UPSTREAM_UNREADABLE")

    only_date = {"resid_cutoff": "2026-12-08", "etf_cutoff": "2026-12-08"}
    v, d = classify(only_date, dict(only_date))
    leg("L9 a face that carries no coverage keys is not called fresh-with-coverage",
        v == "UNMOVED" and d["coverage_diff"] == {})

    missing = {"resid_cutoff": "2026-12-08", "etf_cutoff": "2026-12-08"}
    v, d = classify(missing, base)
    leg("L10 coverage appearing on the upstream side is a movement, not silence",
        v == "SAME_DAY_MOVEMENT" and "etf_universe" in d["coverage_diff"], v)

    failed = [n for n, ok, _ in legs if not ok]
    for name, ok, detail in legs:
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, ("  <- " + detail) if not ok and detail else ""))
    print("selftest: %d/%d PASS" % (len(legs) - len(failed), len(legs)))
    return 0 if not failed else 1


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        return run()
    if cmd == "selftest":
        return selftest()
    print("usage: %s [run|selftest]" % os.path.basename(__file__))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
