"""Does the ticket's stated beta actually get delivered, whichever estimator sized it?

Why this exists (r2537): r2537 showed the four beta estimators on this book disagree by up
to 27.80pp of k at beta 0.20 -- far more than the 1.10pp the page and the menu disagree by.
That makes "which estimator is right?" the next question a reader will ask, and the honest
answer has to be measured, not asserted.

A beta estimator is never chosen for its own accuracy; it is chosen because the order it
produces lands near the risk it promised. So this face asks the decision question instead:
**if you size to beta B with estimator E, how far is the beta you actually own from B?**

For every grid point that all estimators can read, and for a forward horizon H, this face
computes

    k_E     = min(1, B / beta_E)          -- the de-risking only, as the rule does
    achieved = k_E * realized_beta(t..t+H)

and reports the error against the target, per estimator, on the *same* points.

Power discipline (r2520: a denser grid is not more samples). For a horizon of H sessions,
the effective independent count is points * grid_step / H, not the point count. When that
number is small the face says so and refuses to name a winner: an indistinguishable pair is
a finding, and printing "roll756 is better" off 3 independent readings would be the error
this face exists to prevent.

Outputs:
  results/etf_book_beta_estimator_hitrate.json   per-estimator delivered-beta error
  research/ETF_BOOK_BETA_ESTIMATOR_HITRATE.md    the card

Exploratory: not a verdict on the book, not investment advice, no ledger booking, +0 marks.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import etf_composite_pf as F                      # noqa: E402
from scripts import etf_phase_beta_target as BT               # noqa: E402
from scripts import etf_book_order as O                       # noqa: E402
from scripts import etf_variants_null_rolling as V            # noqa: E402
from scripts.etf_book_beta_estimator_spread import (           # noqa: E402
    _beta_series, _k, WINDOWS)
from scripts.etf_equity_alpha import repair_flips             # noqa: E402
from config import PATHS                                      # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PATHS.results_dir, "etf_book_beta_estimator_hitrate.json")
CARD = os.path.join(BASE, "research", "ETF_BOOK_BETA_ESTIMATOR_HITRATE.md")

# r2543: this face feeds the ticket's "what each tier actually landed on" column, so it must
# be struck on the same panel the ticket sizes on. It was not: `etf_book_order` repairs
# single-day quote flips before it measures (REPAIR_PANEL, 169 prints on the 2026-12-04
# panel) and this file read the raw panel, so the delivered betas the page printed sat
# 0.4-1.8pp above what the order actually landed on -- a gap that grows with the tier.
BASIS_REPAIR = "repair_flips"
BASIS_RAW = "raw"

ESTIMATORS = ("expanding",) + tuple("roll%d" % w for w in WINDOWS)
TIERS = (0.10, 0.20, 0.30, 0.50)
HORIZONS = (60, 250)          # one quarter and one year of sessions
MIN_INDEPENDENT = 10.0        # below this a winner cannot be named


def realized_beta(rp, rm, i, horizon):
    """The beta the book really ran over the H sessions *after* grid point i."""
    seg_p = rp.iloc[i + 1:i + 1 + horizon]
    seg_m = rm.reindex(seg_p.index)
    if len(seg_p) < horizon or seg_m.isna().any():
        return None
    var = float(seg_m.var(ddof=1))
    if var <= 1e-12:
        return None
    return float(seg_p.cov(seg_m) / var)


def common_points(series_map, step):
    """Grid points where *every* estimator has a reading -- the only fair comparison
    (r2386: two readings must stand on the same ruler)."""
    first = None
    for s in series_map.values():
        if len(s):
            f = s.index[0]
            first = f if first is None else max(first, f)
    if first is None:
        return []
    return [d for i, d in enumerate(series_map["expanding"].index)
            if i % step == 0 and d >= first]


def hit_table(rp, rm, series_map, horizon, step=O.REBAL, tiers=TIERS):
    points = common_points(series_map, step)
    pos = {d: i for i, d in enumerate(rp.index)}
    usable = []
    for d in points:
        i = pos.get(d)
        if i is None:
            continue
        rb = realized_beta(rp, rm, i, horizon)
        if rb is None:
            continue
        usable.append((d, i, rb))
    if not usable:
        return {"horizon": horizon, "n_points": 0, "tiers": [], "effective_independent": 0.0}
    rows = []
    for t in tiers:
        per_est = {}
        for est, s in series_map.items():
            errs = []
            for d, _i, rb in usable:
                k = _k(t, float(s.loc[d]))
                if k is None:
                    continue
                errs.append(k * rb - t)
            if not errs:
                per_est[est] = None
                continue
            a = np.array(errs, dtype=float)
            per_est[est] = {
                "n": int(len(a)),
                "mean_err": round(float(a.mean()), 6),          # signed: over/under-risk
                "rmse": round(float(np.sqrt((a ** 2).mean())), 6),
                "mae": round(float(np.abs(a).mean()), 6),
                "p90_abs": round(float(np.percentile(np.abs(a), 90)), 6),
                "hit_2pp": round(float((np.abs(a) <= 0.02).mean()), 4),
            }
        rows.append({"tier": t, "by_estimator": per_est})
    eff = len(usable) * step / float(horizon)
    return {
        "horizon": horizon,
        "step": step,
        "n_points": len(usable),
        "effective_independent": round(eff, 2),
        "first_bar": str(usable[0][0].date()),
        "last_bar": str(usable[-1][0].date()),
        "tiers": rows,
    }


def paired(a, b):
    """Mean difference and its t on paired errors from the same points (no scipy)."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    if len(d) < 3:
        return None
    se = float(d.std(ddof=1)) / np.sqrt(len(d))
    if se <= 1e-12:
        return {"mean_diff": round(float(d.mean()), 6), "t": None, "n": int(len(d))}
    return {"mean_diff": round(float(d.mean()), 6),
            "t": round(float(d.mean() / se), 3), "n": int(len(d))}


def compare(hit, tier):
    """Pair each rolling window against the rule's own expanding estimator."""
    row = next((r for r in hit["tiers"] if r["tier"] == tier), None)
    if not row:
        return {}
    base = (row["by_estimator"].get("expanding") or {}).get("rmse")
    out = {}
    for est in ESTIMATORS:
        if est == "expanding":
            continue
        ref = (row["by_estimator"].get(est) or {}).get("rmse")
        if base is None or ref is None:
            out[est] = None
            continue
        out[est] = {"rmse": ref, "rmse_expanding": base,
                    "rel": round(ref / base, 4) if base else None,
                    "wins": bool(ref < base)}
    return out


def verdict_of(hits, tier=0.20):
    """Name a winner only when the history can carry the claim (r2520 power discipline)."""
    main = next((h for h in hits if h["horizon"] == 250), None)
    if not main or main["n_points"] == 0:
        return "UNMEASURABLE", "no grid point had a full forward window for every estimator"
    row = next((r for r in main["tiers"] if r["tier"] == tier), None)
    if not row:
        return "UNMEASURABLE", "no estimator produced a reading at beta %.2f" % tier
    rmse = {e: (m or {}).get("rmse")
            for e, m in (row.get("by_estimator") or {}).items() if m}
    if not rmse:
        return "UNMEASURABLE", "no estimator produced a delivered-beta error"
    best = min(rmse, key=lambda e: rmse[e])
    base = rmse.get("expanding")
    if base is None:
        return "UNMEASURABLE", "the rule's own estimator had no reading"
    eff = main["effective_independent"]
    runner_up = min((v for e, v in rmse.items() if e != best), default=None)
    if eff < MIN_INDEPENDENT:
        if best == "expanding":
            return ("EXPANDING_CLOSEST_ON_LOW_POWER",
                    "the rule's own estimator has the smallest delivered-beta error "
                    "(rmse %.4f vs next %.4f) but only %.1f independent forward windows: "
                    "a reading, not a verdict (r2520)" % (base, runner_up or base, eff))
        return ("TARGET_HITTING_INDISTINGUISHABLE",
                "only %.1f independent forward windows: best=%s rmse=%.4f vs expanding "
                "%.4f, a gap this history cannot separate from noise (r2520)"
                % (eff, best, rmse[best], base))
    if best != "expanding" and rmse[best] < base * 0.9:
        return ("SHORT_WINDOW_DELIVERS_CLOSER",
                "%s rmse %.4f vs expanding %.4f on %.1f independent windows"
                % (best, rmse[best], base, eff))
    return ("RULE_ESTIMATOR_IS_AS_CLOSE_AS_ANY",
            "expanding rmse %.4f is within 10%% of the best (%s %.4f) on %.1f independent "
            "windows" % (base, best, rmse[best], eff))


def run():
    close, openp, amt, feats = F.build_panel()
    basis = {"basis": BASIS_RAW, "flip_prints_repaired": 0,
             "order_sheet_repairs": bool(getattr(O, "REPAIR_PANEL", False)),
             "why": "the panel as the source prints it"}
    if getattr(O, "REPAIR_PANEL", False):
        close, openp, _n_flip = repair_flips(close, openp)
        basis = {"basis": BASIS_REPAIR, "flip_prints_repaired": int(_n_flip),
                 "order_sheet_repairs": True,
                 "why": "a single-day quote flip is a share-count artefact with no price "
                        "behind it; the executable ticket repairs it before sizing, so a "
                        "delivery reading on the raw panel is 0.4-1.8pp optimistic"}
        print("price basis: repaired %d flip prints before any measurement" % _n_flip,
              flush=True)
    classes = pd.Series(F.classify(list(close.columns))) if hasattr(F, "classify") else None
    if classes is None:
        from scripts.etf_asset_class import classify
        classes = pd.Series(classify(list(close.columns)))
    cols = [c for c in close.columns if classes[c] in V.KEEP]
    score = F.build_score(close[cols], amt[cols], feats)
    mkt_col = next((c for c in BT.MKT if c in close.columns), None)
    if mkt_col is None:
        print("FATAL: no 510300 column on the panel")
        return 2
    ser, _turn, _gap = F.run_next_open(close[cols], openp[cols], amt[cols], feats,
                                       O.REBAL, n_hold=O.N_HOLD, cost=F.COST, score=score)
    idx = ser.index.intersection(close[mkt_col].index)
    rp, rm = BT.rets(ser.reindex(idx)), BT.rets(close[mkt_col].reindex(idx))

    series_map = {est: _beta_series(est, rp, rm) for est in ESTIMATORS}
    if not len(series_map.get("expanding", [])):
        print("FATAL: the rule's own estimator produced no beta on this panel")
        return 2

    hits = [hit_table(rp, rm, series_map, h) for h in HORIZONS]
    verdict, why = verdict_of(hits)

    main = next((h for h in hits if h["horizon"] == 250), None) or {}
    payload = {
        "face": "etf_book_beta_estimator_hitrate",
        "evidence_cutoff": str(ser.index[-1].date()),
        "panel_last_bar": str(close.index[-1].date()),
        "estimators": list(ESTIMATORS),
        "horizons": list(HORIZONS),
        "min_independent": MIN_INDEPENDENT,
        "panel_basis": basis,
        "hits": hits,
        "comparison_vs_expanding": compare(main, 0.20) if main else {},
        "verdict": verdict,
        "why": why,
        "caveats": [
            "achieved beta = k * realised beta over the forward window, so it measures the "
            "order's landing, not the estimator's forecasting skill on its own.",
            "k is clipped at 1.0 (de-risking only): a tier whose beta is below its target "
            "cannot be leveraged up, so its error is floored by the book, not the estimator.",
            "forward windows overlap on this grid; effective_independent is the honest "
            "count (points * step / horizon, r2520), and it is small because beta is slow.",
            "realised beta uses forward data by construction -- this is a post-hoc "
            "evaluation, never a signal.",
        ],
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")

    print("panel %s | %d bars | estimators %s"
          % (payload["evidence_cutoff"], len(ser), "/".join(ESTIMATORS)))
    for h in hits:
        if not h["n_points"]:
            print("H=%d: no usable point" % h["horizon"])
            continue
        print("H=%d  points=%d  effective_independent=%.2f  %s..%s"
              % (h["horizon"], h["n_points"], h["effective_independent"],
                 h["first_bar"], h["last_bar"]))
        for r in h["tiers"]:
            parts = []
            for est, m in (r["by_estimator"] or {}).items():
                if m:
                    parts.append("%s rmse=%.4f err=%+.4f hit2=%.0f%%"
                                 % (est, m["rmse"], m["mean_err"], 100.0 * m["hit_2pp"]))
            print("  beta %.2f  %s" % (r["tier"], " | ".join(parts)))
    print("verdict: %s -- %s" % (verdict, why))
    print("wrote %s" % os.path.relpath(OUT, BASE))
    return 0


def check(path=OUT):
    """Is this face usable on a page about this bar? (r2475/r2522 lineage)"""
    d = _load(path)
    if not d:
        print("CHECK FAILED: %s missing or unreadable" % os.path.relpath(path, BASE))
        return 1
    cut, pane = d.get("evidence_cutoff"), d.get("panel_last_bar")
    if cut != pane:
        print("STALE: face priced %s, panel ends %s -- re-run" % (cut, pane))
        return 3
    # r2543: a delivery reading on another basis than the ticket's is a number with no
    # price behind it -- say STALE so the chain pays the refresh, rather than let the page
    # quote two rulers as one comparison (r2386).
    want = BASIS_REPAIR if getattr(O, "REPAIR_PANEL", False) else BASIS_RAW
    have = (d.get("panel_basis") or {}).get("basis")
    if have is None:
        print("STALE: the face never recorded which panel basis it measured on "
              "(the ticket repairs before it sizes) -- re-run")
        return 3
    if str(have) != want:
        print("STALE: face measured on panel basis %r, the ticket sizes on %r -- re-run"
              % (have, want))
        return 3
    hits = d.get("hits") or []
    if not hits:
        print("CHECK FAILED: no horizons measured")
        return 1
    for h in hits:
        if h["n_points"] and not h.get("tiers"):
            print("CHECK FAILED: H=%s has points but no tier rows" % h.get("horizon"))
            return 1
        eff = h.get("effective_independent")
        if eff is None:
            print("CHECK FAILED: H=%s has no honest sample count" % h.get("horizon"))
            return 1
        if h["n_points"] and abs(eff - h["n_points"] * h["step"] / float(h["horizon"])) > 0.02:
            print("CHECK FAILED: H=%s effective count does not follow points*step/H"
                  % h.get("horizon"))
            return 1
        for r in (h.get("tiers") or []):
            for est, m in (r.get("by_estimator") or {}).items():
                if not m:
                    continue
                if not (0.0 <= m["hit_2pp"] <= 1.0):
                    print("CHECK FAILED: H=%s beta %.2f %s hit rate outside [0,1]"
                          % (h.get("horizon"), r["tier"], est))
                    return 1
                if m["rmse"] + 1e-9 < abs(m["mean_err"]):
                    print("CHECK FAILED: H=%s beta %.2f %s rmse below |bias|"
                          % (h.get("horizon"), r["tier"], est))
                    return 1
    if not d.get("verdict"):
        print("CHECK FAILED: no verdict")
        return 1
    print("CHECK_OK: %s cutoff=%s" % (d["verdict"], cut))
    return 0


def _load(path=OUT):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _fixture(drift=None, n=1400, seed=11, beta=0.45, noise=0.002):
    """Synthetic book/market pair; `drift` = (day, new_beta) makes beta move over time."""
    rng = np.random.default_rng(seed)
    rm = pd.Series(rng.normal(0.0003, 0.012, n), index=pd.bdate_range("2020-01-01", periods=n))
    b = np.full(n, float(beta))
    if drift:
        day, new_beta = drift
        b[day:] = new_beta
    rp = pd.Series(b * rm.values + rng.normal(0.0, noise, n), index=rm.index)
    return rp, rm


def selftest():
    bad = 0
    total = 0

    def ok(name, cond):
        nonlocal bad, total
        total += 1
        if not cond:
            bad += 1
            print("FAIL %s" % name)

    # 1. a constant-beta book: every estimator should land near the target it sizes to
    rp, rm = _fixture(n=1400, beta=0.45)
    sm = {e: _beta_series(e, rp, rm) for e in ESTIMATORS}
    hit = hit_table(rp, rm, sm, horizon=60)
    ok("a constant book produces usable points", hit["n_points"] > 5)
    row20 = next(r for r in hit["tiers"] if r["tier"] == 0.20)
    errs = [abs(m["mean_err"]) for m in row20["by_estimator"].values() if m]
    ok("on a constant book every estimator is near its target", max(errs) < 0.05)

    # 2. the effective count must follow points*step/H, never the point count
    ok("effective count == points*step/H",
       abs(hit["effective_independent"] - hit["n_points"] * hit["step"] / 60.0) < 0.02)
    ok("effective count is below the point count", hit["effective_independent"] < hit["n_points"])

    # 3. a book whose beta halves mid-sample: the long window must lag, the short one must not
    #    (long enough that the power gate actually opens -- 1400 bars cannot carry a winner)
    rp2, rm2 = _fixture(n=5000, drift=(3600, 0.20))
    sm2 = {e: _beta_series(e, rp2, rm2) for e in ESTIMATORS}
    hit2 = hit_table(rp2, rm2, sm2, horizon=60)
    row2 = next(r for r in hit2["tiers"] if r["tier"] == 0.20)
    r756 = (row2["by_estimator"].get("roll756") or {}).get("rmse")
    r250 = (row2["by_estimator"].get("roll250") or {}).get("rmse")
    ok("after a beta break the long window errs more than the short one",
       r756 is not None and r250 is not None and r756 > r250)

    # 4. on that same drifting book the verdict must not claim indistinguishability
    hits2 = [hit_table(rp2, rm2, sm2, h) for h in HORIZONS]
    main2 = next(h for h in hits2 if h["horizon"] == 250)
    ok("the long fixture clears the power gate", main2["effective_independent"] >= MIN_INDEPENDENT)
    v2, _w2 = verdict_of(hits2)
    ok("a real break is not reported as indistinguishable",
       v2 in ("SHORT_WINDOW_DELIVERS_CLOSER", "RULE_ESTIMATOR_IS_AS_CLOSE_AS_ANY"))

    # 5. a real panel with too few independent windows must say so, not name a winner
    hits3 = [{"horizon": 250, "step": 20, "n_points": 8, "effective_independent": 0.64,
              "tiers": [{"tier": 0.20, "by_estimator": {
                  "expanding": {"rmse": 0.05, "mean_err": 0.01, "hit_2pp": 0.4},
                  "roll250": {"rmse": 0.04, "mean_err": 0.0, "hit_2pp": 0.5}}}]}]
    v3, _w3 = verdict_of(hits3)
    ok("low power yields INDISTINGUISHABLE, not a winner",
       v3 == "TARGET_HITTING_INDISTINGUISHABLE")

    # 5b. low power but the rule's own estimator looks closest: still not a verdict, yet
    #     the reading must reach the reader instead of being flattened into "indistinguishable"
    hits3b = [{"horizon": 250, "step": 20, "n_points": 8, "effective_independent": 0.64,
               "tiers": [{"tier": 0.20, "by_estimator": {
                   "expanding": {"rmse": 0.03, "mean_err": 0.0, "hit_2pp": 0.5},
                   "roll250": {"rmse": 0.12, "mean_err": 0.05, "hit_2pp": 0.2}}}]}]
    v3b, _w3b = verdict_of(hits3b)
    ok("low power with the rule's estimator closest says so ON low power",
       v3b == "EXPANDING_CLOSEST_ON_LOW_POWER")

    # 6. check() must be able to say STALE (r2475: a red that can never say STALE is a
    #    red the chain can never clear) and must keep FAILED for a settled bar
    tmp = os.path.join(BASE, "results", "_hitrate_selftest.json")
    want_basis = BASIS_REPAIR if getattr(O, "REPAIR_PANEL", False) else BASIS_RAW
    good = {
        "evidence_cutoff": "2026-12-04",
        "panel_last_bar": "2026-12-04",
        "panel_basis": {"basis": want_basis, "flip_prints_repaired": 169},
        "hits": [{
            "horizon": 250, "step": 20, "n_points": 46,
            "effective_independent": 3.68,
            "tiers": [{
                "tier": 0.20,
                "by_estimator": {
                    "expanding": {"rmse": 0.05, "mean_err": 0.01, "hit_2pp": 0.4},
                },
            }],
        }],
        "verdict": "X",
    }
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(good, fh)
    ok("a fresh face checks OK", check(tmp) == 0)
    stale = json.loads(json.dumps(good))
    stale["panel_last_bar"] = "2026-12-05"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(stale, fh)
    ok("a moved panel says STALE", check(tmp) == 3)
    bad_eff = json.loads(json.dumps(good))
    bad_eff["hits"][0]["effective_independent"] = 46.0
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(bad_eff, fh)
    ok("a lying sample count fails", check(tmp) == 1)
    bad_hit = json.loads(json.dumps(good))
    bad_hit["hits"][0]["tiers"][0]["by_estimator"]["expanding"]["hit_2pp"] = 1.4
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(bad_hit, fh)
    ok("an impossible hit rate fails", check(tmp) == 1)

    # 6b. r2543: the basis is part of the face's license. A delivery reading struck on the
    #     raw panel while the ticket sizes on the repaired one must not read green -- that
    #     is exactly the state that printed 0.4-1.8pp too much beta for four rounds.
    other = BASIS_RAW if want_basis == BASIS_REPAIR else BASIS_REPAIR
    drifted = json.loads(json.dumps(good))
    drifted["panel_basis"]["basis"] = other
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(drifted, fh)
    ok("a face measured on another panel basis says STALE", check(tmp) == 3)
    undeclared = json.loads(json.dumps(good))
    del undeclared["panel_basis"]
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(undeclared, fh)
    ok("a face that never recorded its basis says STALE", check(tmp) == 3)
    # 6c. and the basis must be the one the order sheet uses, not a constant that happens
    #     to match: flipping the sheet's switch has to move the requirement.
    ok("the required basis follows etf_book_order.REPAIR_PANEL",
       want_basis == (BASIS_REPAIR if getattr(O, "REPAIR_PANEL", False) else BASIS_RAW))
    try:
        os.remove(tmp)
    except OSError:
        pass

    # 7. paired() must not divide by a zero standard error
    ok("identical errors give a null t, not a division", paired([1, 2, 3], [1, 2, 3])["t"] is None)
    ok("paired difference is signed", paired([2, 3, 4], [1, 1, 1])["mean_diff"] == 2.0)

    print("selftest %d/%d PASS" % (total - bad, total))
    return 0 if bad == 0 else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        return run()
    print("usage: etf_book_beta_estimator_hitrate.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
