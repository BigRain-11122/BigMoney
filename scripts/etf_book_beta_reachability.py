"""Can the ticket's four beta tiers still be BOUGHT? -- reachability, not delivery.

r2537 measured how much beta was delivered, r2538 asked whether the permission policy
caused the shortfall (it did not), r2539 printed both on the ticket. All three assumed
the tier ladder is walkable at all. It is not, and the arithmetic that says so is the
sizing rule's own:

    k = min(1, target / beta_hat)          (etf_book_order.k_schedule: de-risking only)

Two separate walls stand between a printed target and an owned one, and they must not be
confused (r2386: one ruler per comparison):

  wall A -- the k cap. When `target / beta_hat > 1` the rule clips k to 1.0 and the tier
            is simply not orderable at any size; you own beta_hat, whatever the paper says.
  wall B -- the book itself. Even at k = 1.0 you own the book's *realised* beta, and that
            has fallen from ~0.44 to ~0.27 over this panel (r2537). A tier you can order
            at k = 0.7 still lands far below target if the book is now more bond than equity.

So this face asks, per tier and per grid point, on one ruler:

    k_rule   = min(1, target / beta_hat)        what the rule may order
    k_needed = target / realised_beta           what would have actually delivered it
    short    = k_needed - k_rule                the leverage the paper never mentions

and reports, per tier: the share of points where k_rule was clipped by the cap (wall A),
the median/p90 k_needed (wall B, expressed as the leverage a 0.50 tier would require),
and how those shares move when the cap is raised to 1.25 / 1.50 / 2.00 -- which is the
quantitative price of "let the book use leverage" as a way out.

Power discipline (r2520): H = 250 sessions on 20-day grid, so the effective independent
count is points * 20 / 250. Reported with every table; below MIN_INDEPENDENT the face says
"reading, not verdict".

Outputs:
  results/etf_book_beta_reachability.json    per-tier walls, per-cap shares
  research/ETF_BOOK_BETA_REACHABILITY.md     the card

Exploratory: not a verdict on the book, not investment advice, no ledger booking, +0 marks.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scripts import etf_composite_pf as F                      # noqa: E402
from scripts import etf_phase_beta_target as BT               # noqa: E402
from scripts import etf_book_order as O                       # noqa: E402
from scripts import etf_variants_null_rolling as V            # noqa: E402
from scripts.etf_book_beta_estimator_hitrate import (          # noqa: E402
    common_points, realized_beta)
from scripts.etf_book_beta_estimator_spread import _beta_series  # noqa: E402
from scripts.etf_equity_alpha import repair_flips             # noqa: E402
from config import PATHS                                      # noqa: E402

OUT = os.path.join(PATHS.results_dir, "etf_book_beta_reachability.json")
CARD = os.path.join(BASE, "research", "ETF_BOOK_BETA_REACHABILITY.md")
HITRATE_JSON = os.path.join(PATHS.results_dir, "etf_book_beta_estimator_hitrate.json")

# r2545: same basis as the ticket. The walls this face measures are walls of the book the
# order sheet actually sizes on (REPAIR_PANEL repairs 169 flip prints before sizing), so a
# reach table struck on raw prices answers a question about an unorderable book. The quoted
# hitrate column is cross-checked too: a quoted number from another panel is two rulers.
BASIS_REPAIR = "repair_flips"
BASIS_RAW = "raw"

TIERS = (0.10, 0.20, 0.30, 0.50)
CAPS = (1.00, 1.25, 1.50, 2.00)      # the k ceiling each policy would allow
HORIZON = 250                         # one forward year of sessions
MIN_INDEPENDENT = 10.0
GRID_STEP = O.REBAL


def _finite(x):
    return x is not None and np.isfinite(x)


def reach_table(rp, rm, points, horizon=HORIZON, tiers=TIERS, caps=CAPS):
    """Per tier: how often the cap bites, and how much k the target really needs."""
    pos = {d: i for i, d in enumerate(rp.index)}
    usable = []
    for d in points:
        i = pos.get(d)
        if i is None:
            continue
        rb = realized_beta(rp, rm, i, horizon)
        if rb is None:
            continue
        bh = _beta_at(rp, rm, d)
        if not _finite(bh) or bh <= 1e-6:
            continue
        usable.append((d, float(bh), float(rb)))
    if not usable:
        return {"horizon": horizon, "n_points": 0, "tiers": [], "effective_independent": 0.0}

    out = []
    for t in tiers:
        k_rule, k_need, capped = [], [], 0
        for _d, bh, rb in usable:
            kr = min(1.0, max(0.0, t / bh))
            k_rule.append(kr)
            if t / bh > 1.0 + 1e-12:
                capped += 1
            if rb > 1e-6:
                k_need.append(t / rb)
        cap_share = capped / float(len(usable))
        kn = np.array(k_need, dtype=float) if k_need else np.array([], dtype=float)
        kr = np.array(k_rule, dtype=float)
        by_cap = {}
        for cap in caps:
            hit = sum(1 for _d, bh, rb in usable
                      if rb > 1e-6 and t / rb > cap + 1e-12)
            # a tier reaches the cap on k_rule too: it cannot be ordered even at cap
            clipped = sum(1 for _d, bh, rb in usable if t / bh > cap + 1e-12)
            by_cap["%.2f" % cap] = {
                "k_rule_clipped_share": round(clipped / float(len(usable)), 4),
                "needs_leverage_above_cap_share": round(hit / float(len(usable)), 4),
            }
        out.append({
            "tier": float(t),
            "n": len(usable),
            "k_cap_share": round(cap_share, 4),
            "k_rule_median": round(float(np.median(kr)), 6),
            "k_rule_max": round(float(kr.max()), 6),
            "k_needed_median": None if not len(kn) else round(float(np.median(kn)), 6),
            "k_needed_p90": None if not len(kn) else round(float(np.percentile(kn, 90)), 6),
            "k_needed_max": None if not len(kn) else round(float(kn.max()), 6),
            "by_cap": by_cap,
        })
    return {
        "horizon": horizon,
        "n_points": len(usable),
        "step": GRID_STEP,
        "effective_independent": round(len(usable) * GRID_STEP / float(horizon), 2),
        "tiers": out,
    }


def _beta_at(rp, rm, d):
    """The rule's own estimator, read exactly at the grid point (no look-ahead)."""
    s = _beta_series("expanding", rp, rm)
    if d not in s.index:
        return None
    return float(s.loc[d])


def verdict_of(table):
    """Name what the walls are, in the order a reader would hit them.

    Judged on the SHARE of points a tier cannot be delivered on, not on the median
    k_needed: realised beta is right-skewed (a few points run near zero beta), so a
    median divides by a number the reader never sees (r2386 one-ruler rule).
    """
    if not table or not table.get("tiers"):
        return "UNMEASURABLE", "no grid point carried both a beta reading and a forward window"
    rows = {r["tier"]: r for r in table["tiers"]}
    top = rows.get(0.50) or {}
    mid = rows.get(0.30) or {}
    eff = table.get("effective_independent") or 0.0
    if not top or not top.get("by_cap"):
        return "UNMEASURABLE", "the top tier has no k readings"

    def share(row, cap):
        return (row.get("by_cap") or {}).get(cap, {}).get("needs_leverage_above_cap_share")

    s50_1, s50_15 = share(top, "1.00"), share(top, "1.50")
    s30_1 = share(mid, "1.00")
    if s50_1 is None or s50_15 is None:
        return "UNMEASURABLE", "the top tier's leverage shares are missing"
    cap50 = top.get("k_cap_share") or 0.0
    if s50_1 >= 0.5 and s50_15 >= 0.3:
        v, why = ("TOP_TIER_NEEDS_MORE_THAN_HALF_AGAIN_LEVERAGE",
                  "beta 0.50 could not be delivered on %.0f%% of the grid points without "
                  "leveraging past 1.00, and %.0f%% of them still fall short at 1.50 -- "
                  "raising the ceiling is not a way out; the shortfall is the book's own "
                  "beta (only %.0f%% of points were ever clipped by the k cap itself)"
                  % (s50_1 * 100, s50_15 * 100, cap50 * 100))
    elif s50_1 > 0.0 or cap50 > 0.0:
        v, why = ("TOP_TIER_OUT_OF_REACH_WITHOUT_LEVERAGE",
                  "beta 0.50 needed leverage above 1.00 on %.0f%% of the grid points and was "
                  "clipped by the k cap on %.0f%%: the top rung is not orderable as printed"
                  % (s50_1 * 100, cap50 * 100))
    else:
        v, why = ("ALL_TIERS_ORDERABLE",
                  "no tier needed leverage above 1.00 on any grid point: the ladder is "
                  "walkable on this panel")
    if s30_1 is not None:
        why += " (beta 0.30: %.0f%% of points short at k<=1.00)" % (s30_1 * 100)
    if eff < MIN_INDEPENDENT:
        why += (" -- but only %.2f independent forward windows, so this is a reading, not a "
                "verdict (r2520)" % eff)
    return v, why


def _quoted_hitrate():
    """Quote r2537's delivered-beta numbers instead of recomputing them (one ruler)."""
    try:
        with open(HITRATE_JSON, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return None
    h = next((x for x in (d.get("hits") or []) if x.get("horizon") == HORIZON), None)
    if not h:
        return None
    rows = []
    for r in (h.get("tiers") or []):
        m = (r.get("by_estimator") or {}).get("expanding")
        if m:
            rows.append({"tier": r["tier"], "mean_err": m.get("mean_err"),
                         "hit_2pp": m.get("hit_2pp"), "n": m.get("n")})
    return {"evidence_cutoff": d.get("evidence_cutoff"), "rows": rows,
            "panel_basis": (d.get("panel_basis") or {}).get("basis")}


def run():
    close, openp, amt, feats = F.build_panel()
    basis = {"basis": BASIS_RAW, "flip_prints_repaired": 0,
             "order_sheet_repairs": bool(getattr(O, "REPAIR_PANEL", False)),
             "why": "the panel as the source prints it"}
    if getattr(O, "REPAIR_PANEL", False):
        close, openp, _n_flip = repair_flips(close, openp)
        basis = {"basis": BASIS_REPAIR, "flip_prints_repaired": int(_n_flip),
                 "order_sheet_repairs": True,
                 "why": "the walls this face measures are walls of the book the order sheet "
                        "sizes on; that sheet repairs single-day quote flips first"}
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

    series_map = {est: _beta_series(est, rp, rm)
                  for est in ("expanding",) + tuple("roll%d" % w for w in (250, 500, 756))}
    if not len(series_map["expanding"]):
        print("FATAL: the rule's own estimator produced no beta on this panel")
        return 2
    points = common_points(series_map, GRID_STEP)
    table = reach_table(rp, rm, points)
    verdict, why = verdict_of(table)
    quoted = _quoted_hitrate()

    beta_now = {est: (round(float(s.iloc[-1]), 6) if len(s) else None)
                for est, s in series_map.items()}
    payload = {
        "face": "etf_book_beta_reachability",
        "evidence_cutoff": str(ser.index[-1].date()),
        "panel_last_bar": str(close.index[-1].date()),
        "panel_basis": basis,
        "horizon": HORIZON,
        "min_independent": MIN_INDEPENDENT,
        "caps": list(CAPS),
        "beta_now": beta_now,
        "reach": table,
        "delivered_quoted_from_hitrate": quoted,
        "verdict": verdict,
        "why": why,
        "caveats": [
            "k_rule follows etf_book_order.k_schedule verbatim: min(1, target/beta_hat), "
            "de-risking only; a tier whose target/beta_hat exceeds 1.00 cannot be ordered "
            "at any size under this rule",
            "k_needed = target / realised_beta over the same forward window, so it carries "
            "the book's own beta drift (r2537: expanding 0.4269 -> roll756 0.2731); it is "
            "what the paper would have required, not what any policy permits",
            "raising the cap is a leverage decision, not a measurement: by_cap prints what "
            "each ceiling would allow, it does not endorse one",
            "the panel classifies QDII inside equity (r2433 family); at k = 1.00 the owned "
            "beta is the book's, whatever the sleeve labels say",
            "exploratory face: +0 marks, no ledger booking, not investment advice",
        ],
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("wrote %s" % os.path.relpath(OUT, BASE))
    print("basis=%s (repaired %d flip prints)" % (basis["basis"],
                                                  basis["flip_prints_repaired"]))
    print("verdict=%s" % verdict)
    print(why)
    for r in table["tiers"]:
        print("tier %.2f  cap_share=%.2f  k_rule med=%.3f  k_needed med=%s p90=%s"
              % (r["tier"], r["k_cap_share"], r["k_rule_median"],
                 r["k_needed_median"], r["k_needed_p90"]))
    return 0


def check(path=OUT):
    """Is this face usable on a page about this bar? (r2475/r2522 lineage)"""
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        print("CHECK FAILED: %s missing or unreadable" % os.path.relpath(path, BASE))
        return 1
    cut, pane = d.get("evidence_cutoff"), d.get("panel_last_bar")
    if cut != pane:
        print("STALE: face priced %s, panel ends %s -- re-run" % (cut, pane))
        return 3
    # r2545: measure the book the ticket sizes on, and never quote a column from another
    # panel as if it were this one (r2386 one ruler per comparison).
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
    quoted = d.get("delivered_quoted_from_hitrate") or {}
    if quoted:
        qb = quoted.get("panel_basis")
        if qb is None:
            print("STALE: the quoted delivered-beta column has no recorded basis -- re-run")
            return 3
        if str(qb) != want:
            print("STALE: quoted column came from panel basis %r, this face reads %r -- re-run"
                  % (qb, want))
            return 3
    t = d.get("reach") or {}
    if not t.get("tiers"):
        print("CHECK FAILED: no tier rows")
        return 1
    eff = t.get("effective_independent")
    if eff is None:
        print("CHECK FAILED: no honest sample count")
        return 1
    if t.get("n_points") and abs(eff - t["n_points"] * t.get("step", GRID_STEP) / float(t["horizon"])) > 0.02:
        print("CHECK FAILED: effective count does not follow points*step/H")
        return 1
    for r in t["tiers"]:
        if not (0.0 <= r["k_cap_share"] <= 1.0):
            print("CHECK FAILED: tier %.2f cap share outside [0,1]" % r["tier"])
            return 1
        if r["k_rule_max"] > 1.0 + 1e-9:
            print("CHECK FAILED: tier %.2f ordered k above the never-leverage cap" % r["tier"])
            return 1
        for cap, m in (r.get("by_cap") or {}).items():
            if not (0.0 <= m["needs_leverage_above_cap_share"] <= 1.0):
                print("CHECK FAILED: tier %.2f cap %s share outside [0,1]" % (r["tier"], cap))
                return 1
    print("CHECK OK: %d tiers, H=%s, %s points, eff=%.2f"
          % (len(t["tiers"]), t.get("horizon"), t.get("n_points"), eff))
    return 0


def _fixture(beta=0.45, n=900, seed=7, target=0.20):
    """A book that is exactly `beta` times the market, plus tiny noise."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2020-01-01", periods=n, freq="B")
    rm = pd.Series(rng.normal(0.0002, 0.011, n), index=idx)
    rp = beta * rm + pd.Series(rng.normal(0, 0.0006, n), index=idx)
    return rp, rm


def selftest():
    ok = []

    def chk(name, cond):
        ok.append((name, bool(cond)))
        if not cond:
            print("FAIL %s" % name)

    rp, rm = _fixture()
    bh = _beta_at(rp, rm, rp.index[400])
    chk("L01 beta_hat lands near the fixture's true beta", bh is not None and abs(bh - 0.45) < 0.06)

    tbl = reach_table(rp, rm, list(rp.index[100::20]))
    chk("L02 table carries all four tiers", len(tbl["tiers"]) == 4)
    rows = {r["tier"]: r for r in tbl["tiers"]}

    chk("L03 k_rule never exceeds the never-leverage cap",
        all(r["k_rule_max"] <= 1.0 + 1e-9 for r in tbl["tiers"]))
    chk("L04 the 0.10 tier is orderable without the cap",
        rows[0.10]["k_cap_share"] == 0.0)
    chk("L05 the 0.50 tier is clipped by the cap on every point (beta 0.45)",
        rows[0.50]["k_cap_share"] == 1.0)
    chk("L06 cap share is monotone in the target",
        [rows[t]["k_cap_share"] for t in TIERS] == sorted(rows[t]["k_cap_share"] for t in TIERS))
    chk("L07 effective independent count follows points*step/H",
        abs(tbl["effective_independent"] - tbl["n_points"] * GRID_STEP / float(HORIZON)) <= 0.02)

    # raising the ceiling can only make a tier easier to reach, never harder
    for t in TIERS:
        prev = 1.1
        for cap in ("1.00", "1.25", "1.50", "2.00"):
            cur = rows[t]["by_cap"][cap]["k_rule_clipped_share"]
            chk("L08 tier %.2f clipped share falls as the cap rises (%s)" % (t, cap), cur <= prev + 1e-9)
            prev = cur

    # a book that is exactly beta=1.0 of the market needs no leverage for beta 0.50
    rp1, rm1 = _fixture(beta=1.0, seed=3)
    tbl1 = reach_table(rp1, rm1, list(rp1.index[100::20]))
    r1 = {r["tier"]: r for r in tbl1["tiers"]}
    chk("L09 a market-beta book needs k<=1 for every tier", r1[0.50]["k_cap_share"] == 0.0)

    # a nearly-flat book (beta ~ 0.05) cannot reach even 0.10
    rp2, rm2 = _fixture(beta=0.05, seed=5)
    tbl2 = reach_table(rp2, rm2, list(rp2.index[100::20]))
    r2 = {r["tier"]: r for r in tbl2["tiers"]}
    chk("L10 a 0.05 book clips even the lowest tier", r2[0.10]["k_cap_share"] == 1.0)

    # verdict vocabulary -- judged on the share of un-deliverable points, not on a median
    def _row(tier, s1, s15, cap=0.0):
        return {"tier": tier, "k_cap_share": cap, "by_cap": {
            "1.00": {"k_rule_clipped_share": cap, "needs_leverage_above_cap_share": s1},
            "1.50": {"k_rule_clipped_share": 0.0, "needs_leverage_above_cap_share": s15}}}

    v_hi, why_hi = verdict_of({"tiers": [_row(0.50, 0.79, 0.59, cap=0.41), _row(0.30, 0.59, 0.44)],
                               "effective_independent": 12.0})
    chk("L11 a leveraged-out ladder is named", v_hi == "TOP_TIER_NEEDS_MORE_THAN_HALF_AGAIN_LEVERAGE")
    chk("L12 the verdict quotes the share that survives a higher ceiling", "still fall short at 1.50" in why_hi)
    v_ok, why_ok = verdict_of({"tiers": [_row(0.50, 0.0, 0.0), _row(0.30, 0.0, 0.0)],
                               "effective_independent": 12.0})
    chk("L13 an orderable ladder is named", v_ok == "ALL_TIERS_ORDERABLE")
    v_mid, _ = verdict_of({"tiers": [_row(0.50, 0.2, 0.05), _row(0.30, 0.1, 0.0)],
                           "effective_independent": 12.0})
    chk("L14 a partly reachable top tier is not overclaimed",
        v_mid == "TOP_TIER_OUT_OF_REACH_WITHOUT_LEVERAGE")
    v_low, why_low = verdict_of({"tiers": [_row(0.50, 0.79, 0.59, cap=0.41), _row(0.30, 0.59, 0.44)],
                                 "effective_independent": 2.7})
    chk("L15 low power is disclosed in the why-line", "reading, not a verdict" in why_low)
    chk("L16 the same table with power does not carry that caveat",
        "reading, not a verdict" not in why_hi)

    # r2545: the basis gate must be able to say STALE itself (r2475), and a quoted column
    # from another panel must not pass as this face's own reading (r2386).
    import tempfile
    want = BASIS_REPAIR if getattr(O, "REPAIR_PANEL", False) else BASIS_RAW
    good = {"evidence_cutoff": "2026-12-04", "panel_last_bar": "2026-12-04",
            "panel_basis": {"basis": want},
            "reach": {"tiers": [{"tier": t, "k_cap_share": 0.0, "k_rule_max": 0.5,
                                 "by_cap": {"1.00": {"needs_leverage_above_cap_share": 0.0}}}
                                for t in TIERS],
                      "n_points": 0, "step": GRID_STEP, "horizon": HORIZON,
                      "effective_independent": 0.0},
            "delivered_quoted_from_hitrate": {"panel_basis": want}}
    tmp = os.path.join(tempfile.gettempdir(), "_reach_selftest.json")

    def _write(obj):
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh)

    _write(good)
    chk("L17 a fresh face checks OK", check(tmp) == 0)
    _write({k: v for k, v in good.items() if k != "panel_basis"})
    chk("L18 a face with no basis says STALE", check(tmp) == 3)
    _write(dict(good, panel_basis={"basis": BASIS_RAW if want != BASIS_RAW else BASIS_REPAIR}))
    chk("L19 a face on the other basis says STALE", check(tmp) == 3)
    _write(dict(good, delivered_quoted_from_hitrate={"panel_basis": None}))
    chk("L20 a quoted column with no basis says STALE", check(tmp) == 3)
    _write(dict(good, delivered_quoted_from_hitrate={
        "panel_basis": BASIS_RAW if want != BASIS_RAW else BASIS_REPAIR}))
    chk("L21 a quoted column from another basis says STALE", check(tmp) == 3)
    try:
        os.remove(tmp)
    except OSError:
        pass

    passed = sum(1 for _n, c in ok if c)
    print("selftest %d/%d PASS" % (passed, len(ok)))
    return 0 if passed == len(ok) else 1

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: etf_book_beta_reachability.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
