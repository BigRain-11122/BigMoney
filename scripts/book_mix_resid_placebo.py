#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Would any sleeve with these stats lift the ETF book the same way?

r2530 printed the two-book account: the A-share residual-veto sleeve (17.58% /
0.671 / -29.12%) beside the bond-free ETF composite (12.62% / 1.132 / -7.77%),
and a 20% allocation lifted Sharpe 1.132 -> 1.241.  The face itself discloses
the awkward part: 73 periods, a Sharpe standard error of about +-0.12, and the
gain being judged (0.109) is *smaller than one standard error*.  So the honest
next question is not "is 1.241 good" but:

    is +0.109 evidence that these two books align well, or is it the
    arithmetic that any high-return, high-vol, low-correlation sleeve
    would hand you?

That question has an exact answer here, because a 73-period series has 72
circular rotations and nothing else is needed: rotating ``ra`` keeps its
marginal distribution bit-for-bit (so the sleeve's own Sharpe, CAGR, vol and
drawdown are unchanged) and keeps its own serial structure, while destroying
every bit of its alignment with the ETF book.  If the real pairing is worth
something, its best-mix Sharpe should sit above almost every rotation.  If it
sits in the middle of them, the mix gain is diversification arithmetic and
should be described as such -- not sold as a second book's contribution.

What is printed
---------------
  * the observed best-mix Sharpe (re-derived, not copied)
  * its rank among the 72 rotations, and the one-sided p-value
  * the rotation distribution of the mix gain (best mix - better single book)
  * the same for the drawdown side (did the mix really de-risk, or would any
    rotation have done it?)
  * a closed-form sanity leg: in *every* rotation the realised grid maximum
    must not exceed the two-asset closed form (r2530's own control, now run 72
    more times)

Frozen judgement (declared before the number is read):

  * MIX_GAIN_IS_ARITHMETIC      -- p >= PLACEBO_ALPHA: any rotation of the
                                   sleeve buys about the same Sharpe.  The
                                   gain is the mixing arithmetic, not timing.
  * MIX_GAIN_NEEDS_ALIGNMENT    -- p <  PLACEBO_ALPHA: the actual pairing sits
                                   above nearly every rotation, so there is
                                   something to lose if alignment breaks.
  * INSUFFICIENT_PERIODS        -- fewer than MIN_PERIODS common periods.

Both verdicts are worth publishing; neither is a promotion decision.

Usage
-----
    python scripts/book_mix_resid_placebo.py run
    python scripts/book_mix_resid_placebo.py check
    python scripts/book_mix_resid_placebo.py selftest
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import book_mix_resid_etf as MIX  # noqa: E402  (one engine, not a second one)

OUT = os.path.join(ROOT, "results", "book_mix_resid_placebo.json")
REF = os.path.join(ROOT, "results", "book_mix_resid_etf.json")

MIN_PERIODS = MIX.MIN_PERIODS
GRID = MIX.GRID
PLACEBO_ALPHA = 0.05
TOL = 1e-12


# --------------------------------------------------------------------------
# pure helpers (selftest covers each one)
# --------------------------------------------------------------------------
def rotations(v):
    """Every proper circular rotation of ``v`` (n of them, none equal to ``v``)."""
    a = MIX._as_array(v)
    n = len(a)
    return [np.roll(a, k) for k in range(1, n)]


def best_mix_grid(ra, rb, grid=GRID):
    """(best weight, best Sharpe) of the fixed-weight grid -- same rule as r2530."""
    best_w, best = None, None
    for w in grid:
        s = MIX._stats(MIX._mix(ra, rb, w))
        sh = s.get("sharpe")
        if sh is None or not np.isfinite(sh):
            continue
        if best is None or sh > best:
            best_w, best = w, sh
    return best_w, best


def mix_dd(ra, rb, w):
    s = MIX._stats(MIX._mix(ra, rb, w))
    return s.get("max_dd")


def one_sided_p(observed, samples, tol=TOL):
    """Share of placebo samples that reach the observed value."""
    vals = np.asarray([v for v in samples if v is not None and np.isfinite(v)], dtype=float)
    if vals.size == 0 or observed is None or not np.isfinite(observed):
        return None, 0
    return float(np.mean(vals >= observed - tol)), int(vals.size)


def quantiles(vals, probs=(0.05, 0.25, 0.5, 0.75, 0.95)):
    v = np.asarray([x for x in vals if x is not None and np.isfinite(x)], dtype=float)
    if v.size == 0:
        return {}
    out = {}
    for p in probs:
        out["p%02d" % int(round(100 * p))] = round(float(np.quantile(v, p)), 6)
    out["min"] = round(float(v.min()), 6)
    out["max"] = round(float(v.max()), 6)
    out["mean"] = round(float(v.mean()), 6)
    out["n"] = int(v.size)
    return out


def judge(p_value, n_samples):
    if p_value is None or n_samples < 10:
        return "INSUFFICIENT_PERIODS", {"p_value": p_value, "samples": n_samples}
    if p_value >= PLACEBO_ALPHA:
        return "MIX_GAIN_IS_ARITHMETIC", {"p_value": p_value, "samples": n_samples,
                                          "alpha": PLACEBO_ALPHA}
    return "MIX_GAIN_NEEDS_ALIGNMENT", {"p_value": p_value, "samples": n_samples,
                                        "alpha": PLACEBO_ALPHA}


def placebo_table(dates, ra, rb, grid=GRID):
    """Run the whole rotation placebo and return the raw face payload."""
    n = len(ra)
    sa, sb = MIX._stats(ra), MIX._stats(rb)
    _, better_single = MIX._best_single(sa, sb)

    obs_w, obs_best = best_mix_grid(ra, rb, grid)
    obs_dd = mix_dd(ra, rb, obs_w) if obs_w is not None else None
    obs_rho = MIX._pearson(ra, rb)

    rows = []
    for k, rot in enumerate(rotations(ra), start=1):
        w, best = best_mix_grid(rot, rb, grid)
        rho = MIX._pearson(rot, rb)
        closed = MIX._portfolio_sharpe(sa.get("sharpe"), sb.get("sharpe"), rho)
        rows.append({
            "shift": k,
            "rho": None if rho is None else round(float(rho), 6),
            "best_w": w,
            "best_mix_sharpe": None if best is None else round(float(best), 6),
            "gain_over_better_single": (None if best is None or better_single is None
                                        else round(float(best - better_single), 6)),
            "mix_max_dd": (None if w is None else
                           (None if mix_dd(rot, rb, w) is None
                            else round(float(mix_dd(rot, rb, w)), 6))),
            "max_dd_gain": (None if w is None else
                            (None if mix_dd(rot, rb, w) is None or sa.get("max_dd") is None
                             else round(float(MIX._stats(MIX._mix(rot, rb, w))["max_dd"])
                                        - float(MIX._stats(ra)["max_dd"]), 6))),
            "closed_form": None if closed is None else round(float(closed), 6),
            "grid_within_closed_form": (None if best is None or closed is None
                                        else bool(best <= closed + 1e-9)),
        })

    p_hi, nsamp = one_sided_p(obs_best, [r["best_mix_sharpe"] for r in rows])
    gain_hi, _ = one_sided_p(
        None if obs_best is None or better_single is None else obs_best - better_single,
        [r["gain_over_better_single"] for r in rows])
    observed_dd_gain = (None if obs_dd is None or sa.get("max_dd") is None
                        else float(obs_dd) - float(sa["max_dd"]))
    dd_low, _ = one_sided_p(observed_dd_gain, [r["max_dd_gain"] for r in rows])

    verdict, detail = judge(p_hi, nsamp)

    closed_ok = [r["grid_within_closed_form"] for r in rows if r["grid_within_closed_form"] is not None]

    return {
        "periods": n,
        "first": str(dates[0]),
        "last": str(dates[-1]),
        "better_single_sharpe": None if better_single is None else round(float(better_single), 6),
        "observed": {
            "best_w": obs_w,
            "best_mix_sharpe": None if obs_best is None else round(float(obs_best), 6),
            "max_dd": None if obs_dd is None else round(float(obs_dd), 6),
            "gain_over_better_single": (None if obs_best is None or better_single is None
                                        else round(float(obs_best - better_single), 6)),
            "rho": None if obs_rho is None else round(float(obs_rho), 6),
        },
        "placebo": {
            "method": ("every proper circular rotation of the sleeve's period returns: "
                       "marginal distribution and own serial structure kept, alignment "
                       "with the ETF book destroyed"),
            "samples": nsamp,
            "p_value_sharpe": p_hi,
            "p_value_gain": gain_hi,
            "p_value_drawdown": dd_low,
            "sharpe_distribution": quantiles([r["best_mix_sharpe"] for r in rows]),
            "gain_distribution": quantiles([r["gain_over_better_single"] for r in rows]),
            "dd_gain_distribution": quantiles([r["max_dd_gain"] for r in rows]),
            "best_w_values": sorted({r["best_w"] for r in rows if r["best_w"] is not None}),
            "grid_within_closed_form_share": (None if not closed_ok
                                              else round(float(np.mean(closed_ok)), 6)),
        },
        "verdict": verdict,
        "verdict_detail": detail,
        "rows": rows,
    }


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def _series():
    periods, curve, inputs = MIX.load_pair()
    rows = MIX.align(periods, curve)
    dates = [r[0] for r in rows]
    ra = [r[1] for r in rows]
    rb = [r[2] for r in rows]
    return dates, ra, rb, inputs


def series_fingerprint(dates, ra, rb):
    """The ruler the ``inputs`` snapshot is blind to.

    ``inputs.resid_cutoff``/``etf_cutoff`` are the two upstream faces' published
    cutoffs, not the numbers this face consumes: on 2026-12-09 a panel backfill
    rewrote bars inside the same cutoff pair, so the re-derived best-mix Sharpe
    moved 1.240447 -> 1.240835 while every compared key stayed identical and
    the check printed ``CHECK FAILED`` where the honest word is ``STALE``
    (r2611: the fingerprint and the comparison must use the same ruler).  The
    fingerprint below covers the aligned series this face actually prices --
    dates, sleeve returns, book returns -- normalized so a rewrite of the same
    numbers is not a movement.
    """
    import hashlib

    blob = "\n".join("%s|%.12f|%.12f" % (str(d), float(a), float(b))
                     for d, a, b in zip(dates, ra, rb))
    return {
        "n": len(dates),
        "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16],
        "first": str(dates[0]) if dates else None,
        "last": str(dates[-1]) if dates else None,
    }


def series_moved(recorded, now):
    """Pure classifier: did the priced series change since the face read it?"""
    if not recorded or not now:
        return False, ""
    if recorded.get("sha256") == now.get("sha256"):
        return False, ""
    return True, ("the resid series moved under the same cutoffs "
                  "(n %s -> %s, %s -> %s, sha %s -> %s)"
                  % (recorded.get("n"), now.get("n"),
                     recorded.get("first"), now.get("first"),
                     recorded.get("sha256"), now.get("sha256")))


def run() -> int:
    dates, ra, rb, inputs = _series()
    if len(ra) < MIN_PERIODS:
        print("only %d common periods -- cannot run a placebo" % len(ra))
        return 2

    table = placebo_table(dates, ra, rb)

    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(dates[-1]),
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "book_mix_resid_placebo",
        "spec": {
            "hold": MIX.RB.HOLD,
            "grid": list(GRID),
            "placebo": "all proper circular rotations of the sleeve's period returns",
            "statistic": "best fixed-weight mix Sharpe on the shared 20-day grid",
            "alpha": PLACEBO_ALPHA,
            "upstream_face": "results/book_mix_resid_etf.json",
        },
        "inputs": inputs,
        "series_fingerprint": series_fingerprint(dates, ra, rb),
        "control": table,
        "verdict": table["verdict"],
        "verdict_detail": table["verdict_detail"],
        "bias": ("the placebo answers 'would another alignment do as well', not 'is the "
                  "sleeve's own edge real'; it keeps the sleeve's realised return path, so "
                  "it cannot repair the survivorship bias both upstream panels carry"),
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)

    p = table["placebo"]
    o = table["observed"]
    print("verdict=%s   (placebo over %d rotations, %d periods %s..%s)"
          % (table["verdict"], p["samples"], table["periods"],
             table["first"], table["last"]))
    print("  observed best mix: w=%s  Sharpe %s  (better single %s, gain %s)"
          % (o["best_w"], o["best_mix_sharpe"], table["better_single_sharpe"],
             o["gain_over_better_single"]))
    print("  placebo Sharpe: median %s  p95 %s  max %s"
          % (p["sharpe_distribution"].get("p50"), p["sharpe_distribution"].get("p95"),
             p["sharpe_distribution"].get("max")))
    print("  one-sided p(Sharpe)=%s  p(gain)=%s  p(drawdown)=%s  alpha=%.2f"
          % (p["p_value_sharpe"], p["p_value_gain"], p["p_value_drawdown"], PLACEBO_ALPHA))
    print("  gain placebo: median %s  min %s  max %s"
          % (p["gain_distribution"].get("p50"), p["gain_distribution"].get("min"),
             p["gain_distribution"].get("max")))
    print("  grid within closed form in %s of rotations"
          % p["grid_within_closed_form_share"])
    return 0


def _load(path=OUT):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def cmd_check() -> int:
    if not os.path.exists(OUT):
        print("CHECK FAILED: placebo face absent -- run it first")
        return 1
    face = _load()

    # 1. upstream must not have moved since this face read it
    stale = []
    try:
        mix_face = _load(REF)
        up = mix_face.get("inputs") or {}
        mine = face.get("inputs") or {}
        for key in ("resid_cutoff", "etf_cutoff"):
            if up and mine and (up.get(key) != mine.get(key)):
                stale.append("%s %s -> %s" % (key, mine.get(key), up.get(key)))
    except Exception as exc:  # pragma: no cover - surfaced, not swallowed
        print("CHECK FAILED: cannot read upstream face: %s" % exc)
        return 1
    if stale:
        print("check STALE: " + "; ".join(stale))
        return 3

    # 2. the observed row must re-derive from the same series.  A series that
    #    moved under the same cutoffs is STALE (re-run the writer), never a
    #    contradiction: the numbers on disk describe the series as it was read.
    try:
        dates, ra, rb, _ = _series()
    except Exception as exc:  # pragma: no cover
        print("CHECK FAILED: cannot re-derive series: %s" % exc)
        return 1
    moved, why = series_moved(face.get("series_fingerprint"),
                              series_fingerprint(dates, ra, rb))
    if moved:
        print("check STALE: %s (re-run the face)" % why)
        return 3
    check_tbl = placebo_table(dates, ra, rb)
    o_disk = (face.get("control") or {}).get("observed") or {}
    o_now = check_tbl["observed"]
    for key in ("best_w", "best_mix_sharpe", "gain_over_better_single"):
        a, b = o_disk.get(key), o_now.get(key)
        if a is None or b is None:
            continue
        if abs(float(a) - float(b)) > 1e-6:
            print("CHECK FAILED: observed %s %s != re-derived %s" % (key, a, b))
            return 1

    # 3. degradation guard: if upstream's best-mix Sharpe itself has moved, the
    #    p-value this face printed no longer describes the current pair
    try:
        v_disk = (face.get("verdict") or "")
        v_now = check_tbl["verdict"]
        if v_disk != v_now:
            print("check STALE: verdict moved %s -> %s (re-run the face)" % (v_disk, v_now))
            return 3
    except Exception as exc:  # pragma: no cover
        print("CHECK FAILED: %s" % exc)
        return 1

    print("check OK: verdict=%s p=%s rotations=%d"
          % (face.get("verdict"),
             ((face.get("control") or {}).get("placebo") or {}).get("p_value_sharpe"),
             ((face.get("control") or {}).get("placebo") or {}).get("samples")))
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def selftest() -> int:
    fails = 0

    def leg(name, ok, detail=""):
        nonlocal fails
        print("  %-58s %s%s" % (name, "PASS" if ok else "FAIL",
                                "" if ok else "  <- " + str(detail)))
        if not ok:
            fails += 1

    # 1. rotations: n of them, each a permutation, none equal to the input
    v = list(range(7))
    rots = rotations(v)
    leg("rotations count == len-1", len(rots) == len(v) - 1, len(rots))
    leg("every rotation is a permutation", all(sorted(r) == sorted(v) for r in rots))
    leg("no rotation equals the original", all(list(r) != v for r in rots))
    leg("rotation keeps the multiset exactly", all(np.bincount(np.asarray(r, int)).tolist()
                                                  == np.bincount(np.asarray(v, int)).tolist()
                                                  for r in rots))

    # 2. a rotation of a series against itself: rho can only be < 1, and the
    #    stats of the rotated series are unchanged (marginal preserved)
    rng = np.random.default_rng(0)
    x = rng.normal(0.01, 0.05, 40)
    leg("rotation preserves the series' own Sharpe",
        abs(MIX._stats(x)["sharpe"] - MIX._stats(np.roll(x, 3))["sharpe"]) < 1e-12)

    # 3. identical series -> rho == 1 and closed form == single Sharpe
    leg("identical series rho == 1", abs(MIX._pearson(x, x) - 1.0) < 1e-12)
    leg("closed form at rho=1 collapses to the single Sharpe",
        abs(MIX._portfolio_sharpe(0.9, 0.9, 1.0) - 0.9) < 1e-9)

    # 4. best_mix_grid must beat (or equal) both endpoints, never below them
    a = rng.normal(0.02, 0.06, 60)
    b = rng.normal(0.01, 0.02, 60)
    w, best = best_mix_grid(a, b)
    sa, sb = MIX._stats(a)["sharpe"], MIX._stats(b)["sharpe"]
    leg("grid max >= both endpoints", best >= max(sa, sb) - 1e-9, (best, sa, sb))
    leg("grid max <= closed form (two-asset bound)",
        best <= MIX._portfolio_sharpe(sa, sb, MIX._pearson(a, b)) + 1e-9)

    # 5. a known-arithmetic case: two independent arms -> observed should NOT
    #    stand out from its own rotations
    da = rng.normal(0.02, 0.06, 400)
    db = rng.normal(0.01, 0.02, 400)
    t = placebo_table([str(i) for i in range(len(da))], list(da), list(db))
    leg("independent arms read as arithmetic", t["verdict"] == "MIX_GAIN_IS_ARITHMETIC",
        t["verdict"])

    # 6. p-value bookkeeping: observed equal to every sample -> p == 1
    p, n = one_sided_p(0.5, [0.5] * 12)
    leg("p==1 when observed ties every sample", abs(p - 1.0) < 1e-12 and n == 12)
    p, n = one_sided_p(0.5, [0.1] * 12)
    leg("p==0 when observed beats every sample", abs(p) < 1e-12 and n == 12)
    p, n = one_sided_p(None, [0.1] * 12)
    leg("missing observed -> p None", p is None and n == 0, (p, n))

    # 7. judge thresholds
    leg("judge arithmetic at alpha", judge(0.05, 72)[0] == "MIX_GAIN_IS_ARITHMETIC")
    leg("judge alignment just below alpha", judge(0.0, 72)[0] == "MIX_GAIN_NEEDS_ALIGNMENT")
    leg("judge insufficient with few samples", judge(0.0, 3)[0] == "INSUFFICIENT_PERIODS")

    # 8. quantiles shape on a known vector
    q = quantiles(list(range(101)))
    leg("quantiles p50 of 0..100 is 50", abs(q["p50"] - 50.0) < 1e-9, q.get("p50"))
    leg("quantiles count", q["n"] == 101)
    leg("quantiles of empty dict", quantiles([]) == {})

    # 9. the two-sided sanity: a strict copy of the sleeve against itself
    #    (rho=1) cannot show a gain, so the verdict must not be alignment
    z = rng.normal(0.01, 0.03, 200)
    tz = placebo_table([str(i) for i in range(len(z))], list(z), list(z))
    leg("self-pairing shows no alignment gain", tz["verdict"] != "MIX_GAIN_NEEDS_ALIGNMENT",
        tz["verdict"])

    # 10. the series fingerprint: same numbers -> same ruler, a restated bar or
    #     an appended one -> a movement.  This is the axis the cutoff snapshot
    #     could not see (r2611), so it gets its own legs.
    dts = ["2026-01-%02d" % (i + 1) for i in range(30)]
    fa = list(rng.normal(0.001, 0.01, 30))
    fb = list(rng.normal(0.0005, 0.008, 30))
    fp0 = series_fingerprint(dts, fa, fb)
    leg("fingerprint is stable for the same series",
        series_fingerprint(dts, list(fa), list(fb))["sha256"] == fp0["sha256"])
    restated = list(fa)
    restated[7] = restated[7] + 1e-6
    fp1 = series_fingerprint(dts, restated, fb)
    leg("fingerprint moves when one bar is restated",
        fp1["sha256"] != fp0["sha256"] and fp1["n"] == fp0["n"])
    fp2 = series_fingerprint(dts + ["2026-01-31"], fa + [0.0], fb + [0.0])
    leg("fingerprint moves when a bar is appended", fp2["sha256"] != fp0["sha256"])
    leg("series_moved: identical -> False", series_moved(fp0, dict(fp0))[0] is False)
    leg("series_moved: restated -> True and names the movement",
        series_moved(fp0, fp1)[0] is True and "moved" in series_moved(fp0, fp1)[1])
    leg("series_moved: absent fingerprint -> not called a movement",
        series_moved(None, fp0)[0] is False and series_moved(fp0, None)[0] is False)

    total = 25
    print("selftest: %d/%d PASS" % (total - fails, total))
    return 0 if fails == 0 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return cmd_check()
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
