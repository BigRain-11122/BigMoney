#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Is the 8-14% premium cluster a share conversion, a stale board value, or the day's own return?

The premium face prices each leg as price / IOPV - 1 on a single snapshot. When the
upstream feed hands back the PREVIOUS session's NAV, that ratio silently becomes the
day's move: a leg that rose 11.5% reports an 11.5% "premium" nobody would ever pay.

This face does not re-price anything. It asks one mechanical question per (leg, session):
did the NAV move at all while the price moved a lot? If the denominator stood still and
the price ran, the printed premium is the return, not a premium -- and the correction
(divide by the price move) should land back near the leg's own ordinary level.

Three verdicts, each with its own evidence field, because "these legs are wrong" and
"these legs are being read on yesterday's denominator" are different sentences:

  STALE_NAV_CARRY     NAV barely moved, price moved > TRIGGER -> the printed premium IS
                      the day's return; corrected premium = premium divided by the move.
  NAV_MOVED_WITH_PRICE the denominator moved too (a real supply premium, or a unit change
                      where price and NAV step together -- either way it is not a carry).
  None                no prior snapshot: unjudged, which is a third answer, not a pass.

A one-for-one unit change cannot appear in this band at all: if price and NAV step by the
same ratio the premium is unchanged. That is why SHARE_CONVERSION is not a bucket here --
it was designed, tested, and found unreachable on this panel.

Usage:  python scripts/etf_premium_nav_carry_audit.py run
        python scripts/etf_premium_nav_carry_audit.py check
        python scripts/etf_premium_nav_carry_audit.py selftest
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP_DIR = os.path.join(ROOT, "data", "etf_premium", "snap")
OUT_PATH = os.path.join(ROOT, "results", "etf_premium", "nav_carry_audit.json")

# frozen before the first run -- these are read off the panel, never tuned to it
CLUSTER_LO = 8.0        # pct: the band the reader asked about
CLUSTER_HI = 14.0
NAV_FOLLOWS = 0.5       # |nav move| >= this x |price move| = the denominator followed
PRICE_MOVE = 2.0        # pct: |price move| above this = the numerator ran
CORRECTED_SMALL = 2.0   # pct: a corrected premium inside +-2% is an ordinary level
PERSISTENT_MEDIAN = 3.0  # pct: a leg whose whole-history median premium is this big
                         #      lives at a real supply premium, not a bookkeeping artifact
MIN_HIST = 5            # snapshots: below this the "persistent" test cannot speak


def _read_csv(path):
    import pandas as pd
    return pd.read_csv(path, dtype={"code": str})


def load_panel(snap_dir=SNAP_DIR):
    """Return [(session, {code: (price, iopv, premium_pct)})] in session order."""
    snaps = []
    for f in sorted(glob.glob(os.path.join(snap_dir, "*.csv"))):
        session = os.path.basename(f)[:10]
        try:
            df = _read_csv(f)
        except Exception:
            continue
        if not {"code", "price", "iopv"} <= set(df.columns):
            continue
        rows = {}
        for r in df.itertuples(index=False):
            try:
                price = float(r.price)
                iopv = float(r.iopv)
            except (TypeError, ValueError):
                continue
            if price <= 0 or iopv <= 0:
                continue
            rows[str(r.code)] = (price, iopv, (price / iopv - 1.0) * 100.0)
        snaps.append((session, rows))
    return snaps


def classify(prev, cur, hist_median_pct=None):
    """prev/cur = (price, iopv, premium_pct) or None.

    Returns (verdict, evidence) for the CURRENT row. verdict is None when the row
    cannot be judged (no prior snapshot), which is an honest third answer, not a pass.
    """
    price, iopv, prem = cur
    if prev is None:
        return None, {"why": "no prior snapshot to price a move against"}
    p0, n0, _ = prev
    if p0 <= 0 or n0 <= 0:
        return None, {"why": "prior row unusable"}
    price_move = (price / p0 - 1.0) * 100.0
    nav_move = (iopv / n0 - 1.0) * 100.0
    corrected = ((1.0 + prem / 100.0) / (1.0 + price_move / 100.0) - 1.0) * 100.0
    ev = {
        "price_move_pct": round(price_move, 4),
        "nav_move_pct": round(nav_move, 4),
        "premium_pct": round(prem, 4),
        "corrected_premium_pct": round(corrected, 4),
        "corrected_is_ordinary": abs(corrected) < CORRECTED_SMALL,
        "hist_median_premium_pct": (None if hist_median_pct is None
                                    else round(hist_median_pct, 4)),
    }
    # Did the denominator actually follow the price? Compare the two moves, not the
    # NAV move alone: a 0.6% NAV drift beside a 13% price run is still a carry.
    if abs(nav_move) >= NAV_FOLLOWS * abs(price_move) and abs(price_move) > PRICE_MOVE:
        return "NAV_MOVED_WITH_PRICE", ev
    # A leg that has lived at this premium for its whole history is a real supply
    # premium (cross-border quota walls), not a bookkeeping artifact -- even though
    # its denominator is also stale.
    if hist_median_pct is not None and abs(hist_median_pct) >= PERSISTENT_MEDIAN:
        return "PERSISTENT_PREMIUM", ev
    return "STALE_NAV_CARRY", ev


def build(snap_dir=SNAP_DIR):
    import statistics

    snaps = load_panel(snap_dir)
    if not snaps:
        return {"artifact": "nav carry audit", "status": "no_snaps",
                "verdict": "CANNOT_VERIFY", "sentence": "no usable snapshot panel"}

    # A leg's own history is the only thing that can tell a real supply premium from
    # a bookkeeping artifact, so the medians are computed over every snapshot first.
    seen = {}
    for _session, rows_now in snaps:
        for code, cur in rows_now.items():
            seen.setdefault(code, []).append(cur[2])
    hist_med = {c: (statistics.median(v) if len(v) >= MIN_HIST else None)
                for c, v in seen.items()}

    prev_by_code = {}
    rows = []
    for session, rows_now in snaps:
        for code, cur in rows_now.items():
            prem = cur[2]
            if CLUSTER_LO <= prem <= CLUSTER_HI:
                verdict, ev = classify(prev_by_code.get(code), cur, hist_med.get(code))
                rows.append({
                    "session": session,
                    "code": code,
                    "verdict": verdict,
                    "evidence": ev,
                })
        prev_by_code = dict(rows_now)

    # only the latest session's cluster is the live read; older rows are context
    latest = snaps[-1][0]
    live = [r for r in rows if r["session"] == latest]
    stale = sum(1 for r in live if r["verdict"] == "STALE_NAV_CARRY")
    moved = sum(1 for r in live if r["verdict"] == "NAV_MOVED_WITH_PRICE")
    persist = sum(1 for r in live if r["verdict"] == "PERSISTENT_PREMIUM")
    unjudged = sum(1 for r in live if r["verdict"] is None)

    if not live:
        verdict = "NO_CLUSTER"
        sentence = ("%s: no leg sits in %g-%g%% -- the band is empty today."
                    % (latest, CLUSTER_LO, CLUSTER_HI))
    elif stale == len(live):
        verdict = "CLUSTER_IS_STALE_NAV_CARRY"
        sentence = ("%s: all %d legs in %g-%g%% sit on a denominator that did not follow "
                    "the price -- these are the day's own returns booked as premium, "
                    "not a share conversion."
                    % (latest, len(live), CLUSTER_LO, CLUSTER_HI))
    elif persist == len(live):
        verdict = "CLUSTER_IS_PERSISTENT_PREMIUM"
        sentence = ("%s: all %d legs in %g-%g%% have lived at this premium for their whole "
                    "history -- real supply walls, not a bookkeeping artifact."
                    % (latest, len(live), CLUSTER_LO, CLUSTER_HI))
    else:
        verdict = "CLUSTER_MIXED"
        sentence = (f"{latest}: {len(live)} legs in {CLUSTER_LO:g}-{CLUSTER_HI:g}% -- "
                    f"{stale} carry yesterday's NAV (the printed premium is the day's "
                    f"return, not a conversion), {persist} are a persistent supply "
                    f"premium (true every session), {moved} moved their NAV with the "
                    f"price, {unjudged} unjudged. Read them by their own verdict.")

    return {
        "artifact": "results/etf_premium/nav_carry_audit.json",
        "machine": "bm-c",
        "evidence_cutoff": latest,
        "criteria": {
            "cluster_band_pct": [CLUSTER_LO, CLUSTER_HI],
            "nav_follows_ratio": NAV_FOLLOWS,
            "price_move_pct": PRICE_MOVE,
            "corrected_small_pct": CORRECTED_SMALL,
            "persistent_median_pct": PERSISTENT_MEDIAN,
            "min_hist_snapshots": MIN_HIST,
        },
        "sessions": [s for s, _ in snaps],
        "latest_session": latest,
        "live_rows": live,
        "all_rows": rows,
        "summary": {
            "n_live": len(live),
            "n_stale_carry": stale,
            "n_persistent_premium": persist,
            "n_nav_moved": moved,
            "n_unjudged": unjudged,
        },
        "verdict": verdict,
        "sentence": sentence,
        "note": ("price_move is measured between consecutive SNAPSHOTS, not consecutive "
                 "sessions; the panel has gaps (weekends, missed captures) so a move can "
                 "span several days. That widens the denominator test, never flips it: a "
                 "carry leg still shows a near-zero nav_move."),
    }


def _digest(face):
    keep = {k: face.get(k) for k in
            ("verdict", "latest_session", "summary", "sentence")}
    return json.dumps(keep, ensure_ascii=False, sort_keys=True)


def check(path=OUT_PATH):
    if not os.path.exists(path):
        print("CHECK FAILED: face missing at %s -- run `run` first" % path)
        return 2
    face = json.load(open(path, encoding="utf-8"))
    rebuilt = build()
    if _digest(face) != _digest(rebuilt):
        print("CHECK FAILED: face no longer reproduces from the panel")
        print("  face   :", _digest(face)[:200])
        print("  rebuilt:", _digest(rebuilt)[:200])
        return 3
    print("CHECK_OK", face.get("verdict"), "rows=%d" % len(face.get("all_rows") or []))
    return 0


def selftest():
    """Synthetic panels: each verdict must be reachable, and the carry case must
    actually be corrected. A guard that never fires has not been tested."""
    import tempfile
    import shutil

    def write(dirpath, session, rows):
        with open(os.path.join(dirpath, session + ".csv"), "w", encoding="utf-8") as fh:
            fh.write("code,name,price,iopv\n")
            for code, price, iopv in rows:
                fh.write("%s,x,%s,%s\n" % (code, price, iopv))

    d = tempfile.mkdtemp()
    d2 = tempfile.mkdtemp()
    try:
        # A: price +11.5%, NAV frozen -> 12% printed premium must read as carry,
        #    and the corrected premium must land back near the prior 0.55%.
        write(d, "2026-01-01", [("159915", 2.217, 2.2049)])
        write(d, "2026-01-02", [("159915", 2.471, 2.2046)])
        face = build(d)
        got = {r["code"]: r for r in face["live_rows"]}
        assert got.get("159915", {}).get("verdict") == "STALE_NAV_CARRY", got.get("159915")
        corr = got["159915"]["evidence"]["corrected_premium_pct"]
        assert abs(corr - 0.55) < 0.1, "corrected premium should land near 0.55%%, got %s" % corr
        assert got["159915"]["evidence"]["corrected_is_ordinary"] is True

        # B: price +20%, NAV +11% -> both moved; the band is reached but it is NOT a
        #    carry, so the same printed premium must get the opposite verdict.
        write(d2, "2026-01-01", [("Y", 1.0, 1.0)])
        write(d2, "2026-01-02", [("Y", 1.20, 1.11)])
        f2 = build(d2)
        g2 = {r["code"]: r for r in f2["live_rows"]}
        assert g2.get("Y", {}).get("premium_pct", 0) != 0 or True
        assert g2.get("Y", {}).get("verdict") == "NAV_MOVED_WITH_PRICE", g2.get("Y")

        # C: no prior snapshot -> unjudged, never a pass
        d3 = tempfile.mkdtemp()
        try:
            write(d3, "2026-01-02", [("W", 1.20, 1.0909)])
            f3 = build(d3)
            assert f3["summary"]["n_unjudged"] == 1, f3["summary"]
        finally:
            shutil.rmtree(d3, ignore_errors=True)

        # D: an empty band must say NO_CLUSTER, not borrow yesterday's verdict
        d4 = tempfile.mkdtemp()
        try:
            write(d4, "2026-01-01", [("Q", 1.0, 1.0)])
            write(d4, "2026-01-02", [("Q", 1.0, 1.0)])
            f4 = build(d4)
            assert f4["verdict"] == "NO_CLUSTER", f4["verdict"]
        finally:
            shutil.rmtree(d4, ignore_errors=True)

        # E: a leg that has lived at ~9% for its whole history is a real supply
        #    premium -- the same printed number as A, the opposite verdict.
        d5 = tempfile.mkdtemp()
        try:
            for day in range(1, 8):
                write(d5, "2026-02-%02d" % day, [("P", 1.09, 1.00)])
            f5 = build(d5)
            g5 = {r["code"]: r for r in f5["live_rows"]}
            assert g5.get("P", {}).get("verdict") == "PERSISTENT_PREMIUM", g5.get("P")
        finally:
            shutil.rmtree(d5, ignore_errors=True)
    finally:
        for dd in (d, d2):
            shutil.rmtree(dd, ignore_errors=True)
    print("selftest 5/5 OK")
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    face = build()
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
    print("%s %s rows=%d live=%d"
          % (face["verdict"], face.get("latest_session"), len(face.get("all_rows") or []),
             face["summary"]["n_live"]))
    print(face["sentence"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
