"""How precisely is the dollar value of "beta 0.20" actually known?

Why this exists (r2537): r2536 narrowed the page-vs-menu disagreement on the same ticket
from 3.6pp of k to 1.10pp and stopped there. That comparison treats one of the two numbers
as the truth. But both are `target / beta_hat`, and beta_hat is *one* estimator: the
expanding OLS slope of the book on the market from the panel start (r1254). Nobody has
asked the prior question -- how far apart do beta estimators land on this same book?

If rolling-window estimators disagree by more than the two faces do, then 1.10pp is a
rounding argument inside a much wider band, and the ticket is quoting a precision it does
not have. If they agree tightly, then the 1.10pp is a real difference between two books
and the page owes the reader an explanation of which book it priced.

Reads the panel exactly the way the menu does (same class filter, same score, same 20-bar
grid, same cost), so the tiers here are the tiers on the ticket. Reads -- never recomputes
-- the published k on both faces, and says None when a face is missing instead of
inventing it.

Outputs:
  results/etf_book_beta_estimator_spread.json     the band, the tiers, the money
  research/ETF_BOOK_BETA_ESTIMATOR_SPREAD.md      the card

Exploratory: not a verdict on the book, not investment advice, no ledger booking, +0 marks.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import etf_composite_pf as F            # noqa: E402
from scripts import etf_phase_beta_target as BT     # noqa: E402
from scripts import etf_book_order as O             # noqa: E402
from scripts import etf_variants_null_rolling as V  # noqa: E402
from scripts.etf_equity_alpha import repair_flips   # noqa: E402
from config import PATHS                            # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PATHS.results_dir, "etf_book_beta_estimator_spread.json")
MENU_DIR = os.path.join(PATHS.results_dir, "etf_book_beta_menu")
CARD = os.path.join(BASE, "research", "ETF_BOOK_BETA_ESTIMATOR_SPREAD.md")

# r2545: the ticket repairs single-day quote flips before it sizes (etf_book_order
# REPAIR_PANEL), and r2543 moved the delivery column onto that same basis. This face was
# still struck on the raw panel, so its beta band described a book nobody can order --
# a band and a ticket quoted on two rulers (r2386). Same basis, declared on the face.
BASIS_REPAIR = "repair_flips"
BASIS_RAW = "raw"

# windows in sessions; 250 ~ 1 trading year, 500 ~ 2y, 756 ~ 3y. The expanding one carries
# min_periods=MIN_HIST so it is the rule's own estimator (r1254), not a second guess.
WINDOWS = (250, 500, 756)
TIERS = (0.10, 0.20, 0.30, 0.50)


def _beta_series(est, rp, rm):
    """The whole path of one estimator, so the band can be read at every grid point."""
    if est == "expanding":
        var = rm.expanding(min_periods=O.MIN_HIST).var()
        cov = rp.expanding(min_periods=O.MIN_HIST).cov(rm)
        return (cov / var).dropna()
    w = int(est.replace("roll", ""))
    var = rm.rolling(w, min_periods=w).var()
    cov = rp.rolling(w, min_periods=w).cov(rm)
    return (cov / var).dropna()


def _beta(est, rp, rm):
    """(beta, n_obs) at the last bar of `rp` for one estimator name."""
    b = _beta_series(est, rp, rm)
    return (float(b.iloc[-1]) if len(b) else None), int(len(b))


def band_history(rp, rm, tier=0.20, step=O.REBAL, other="roll756", lookback=48):
    """Was the band always this wide, or did it open up recently? (every `step` bars)

    `lookback` is in grid points (48 * 20 bars ~ 4 years), so the reader can see whether a
    wide band is chronic book behaviour or one regime's reading.
    """
    a = _beta_series("expanding", rp, rm)
    b = _beta_series(other, rp, rm)
    dates = [d for i, d in enumerate(rp.index) if i % step == 0]
    pts, wide = [], 0
    for d in dates:
        if d not in a.index or d not in b.index:
            continue
        ka, kb = _k(tier, float(a.loc[d])), _k(tier, float(b.loc[d]))
        if ka is None or kb is None:
            continue
        band = round(100.0 * abs(ka - kb), 4)
        pts.append({"bar": str(d.date()), "k_rule": round(ka, 6),
                    "k_%s" % other: round(kb, 6), "band_pp": band})
        if band > 5.0:
            wide += 1
    tail = pts[-lookback:] if lookback else pts
    return {
        "tier": tier,
        "other": other,
        "points": len(tail),
        "share_band_gt_5pp": (round(wide / len(tail), 4) if tail else None),
        "n_band_gt_5pp": wide,
        "max_band_pp": (max(p["band_pp"] for p in tail) if tail else None),
        "max_band_bar": (max(tail, key=lambda p: p["band_pp"])["bar"] if tail else None),
        "first_bar": tail[0]["bar"] if tail else None,
        "last_bar": tail[-1]["bar"] if tail else None,
        "tail": tail[-12:],
    }


def _k(target, beta):
    if beta is None or not np.isfinite(beta) or beta <= 1e-6:
        return None
    return float(min(1.0, max(0.0, target / beta)))


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _latest_menu():
    if not os.path.isdir(MENU_DIR):
        return None, None
    hits = sorted(f for f in os.listdir(MENU_DIR)
                  if f.startswith("MENU-") and f.endswith(".json"))
    if not hits:
        return None, None
    p = os.path.join(MENU_DIR, hits[-1])
    return _load(p), p


def faces(payload, _path=None):
    """What k the two published faces imply for one tier, and the beta each implies."""
    recon = (payload or {}).get("ceo_page_recon") or {}
    tier = recon.get("matched_beta")
    page_k = recon.get("page_k")
    menu_k = recon.get("matched_k")
    out = {"tier": tier, "page_k": page_k, "menu_k": menu_k,
           "page_beta_implied": None, "menu_beta_implied": None,
           "gap_pp": None}
    if tier and page_k:
        out["page_beta_implied"] = round(float(tier) / float(page_k), 6)
    if tier and menu_k:
        out["menu_beta_implied"] = round(float(tier) / float(menu_k), 6)
    if page_k and menu_k:
        out["gap_pp"] = round(100.0 * (float(menu_k) - float(page_k)), 4)
    return out


def spread_table(betas, tiers=TIERS, nav=1_000_000.0):
    """For each tier: k under every estimator, the band, and what the band is worth."""
    rows = []
    for t in tiers:
        ks = {e: _k(t, b) for e, b in betas.items()}
        vals = [v for v in ks.values() if v is not None]
        if not vals:
            rows.append({"tier": t, "k_by_estimator": ks, "k_min": None,
                         "k_max": None, "k_spread_pp": None, "book_spread_cny": None})
            continue
        lo, hi = min(vals), max(vals)
        rows.append({
            "tier": t,
            "k_by_estimator": ks,
            "k_min": lo,
            "k_max": hi,
            "k_spread_pp": round(100.0 * (hi - lo), 4),
            "k_spread_rel_pct": round(100.0 * (hi - lo) / lo, 2) if lo else None,
            # the two ends of the band are two different orders for the same stated risk
            "book_spread_cny": round((hi - lo) * nav, 2),
        })
    return rows


def delivered_beta(k_used, beta_true):
    """If you size with one beta and the world runs on another, what beta do you own?"""
    if k_used is None or beta_true is None:
        return None
    return round(float(k_used) * float(beta_true), 6)


def verdict_of(spread_pp, agree_pp):
    if spread_pp is None:
        return "UNMEASURABLE", "no estimator produced a beta on this panel"
    if agree_pp is None:
        return "NO_FACE_TO_COMPARE", "no published ticket to compare the band against"
    # r2545: once the delivery column moved onto the ticket's own basis (r2543), page and
    # menu can print the same k from the same function. A zero disagreement is not two
    # faces agreeing -- it is one ruler read twice, so it cannot certify the band.
    if abs(float(agree_pp)) < 0.005:
        return ("FACES_ARE_THE_SAME_RULER",
                "page and menu now print the same k (gap 0.00pp): they read one panel "
                "through one function, so their agreement is not evidence. The band of "
                "%.2fpp stands on the estimators' own disagreement alone" % spread_pp)
    if spread_pp > agree_pp:
        return ("BETA_POINT_IS_COARSER_THAN_THE_DISAGREEMENT",
                "estimator band %.2fpp > face disagreement %.2fpp: the ticket is quoting "
                "a point where it owns a band" % (spread_pp, agree_pp))
    return ("FACE_DISAGREEMENT_IS_THE_BIGGER_ERROR",
            "estimator band %.2fpp <= face disagreement %.2fpp: the two books really do "
            "differ and the page owes the reader which one it priced"
            % (spread_pp, agree_pp))


def decompose(rp, rm, window=None):
    """Why two betas differ: is it the book's own vol, or its correlation to the market?

    beta = corr * sigma_book / sigma_market. Without this split a reader cannot tell a
    book that got quieter from a book that stopped following the index.
    """
    if window:
        p, m = rp.tail(window), rm.reindex(rp.tail(window).index)
    else:
        p, m = rp, rm.reindex(rp.index)
    if len(p) < 3:
        return None
    sp, sm = float(p.std(ddof=1)), float(m.std(ddof=1))
    corr = float(p.corr(m))
    return {"n": int(len(p)),
            "sigma_book_pct": round(100.0 * sp, 4),
            "sigma_market_pct": round(100.0 * sm, 4),
            "corr": round(corr, 4),
            "sigma_ratio": round(sp / sm, 4) if sm else None,
            "beta_from_parts": round(corr * sp / sm, 6) if sm else None}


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
                        "beta band struck on the raw panel describes a book nobody orders"}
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

    betas, nobs = {}, {}
    for est in ("expanding",) + tuple("roll%d" % w for w in WINDOWS):
        b, n = _beta(est, rp, rm)
        betas[est] = b
        nobs[est] = n
    if betas.get("expanding") is None:
        print("FATAL: the rule's own estimator produced no beta on this panel")
        return 2

    rows = spread_table(betas)
    widest = max((r for r in rows if r["k_spread_pp"] is not None),
                 key=lambda r: r["k_spread_pp"], default=None)

    payload_menu, menu_path = _latest_menu()
    fc = faces(payload_menu)

    # the money on the table at the tier the two faces were compared on
    tier = fc.get("tier") or 0.20
    k_from_band = next((r for r in rows if r["tier"] == tier), None)
    deliver = None
    if k_from_band and fc.get("page_k") and fc.get("page_beta_implied"):
        # size with the rule's own beta, let the world run on the page's beta
        deliver = delivered_beta(_k(tier, betas.get("expanding")),
                                 fc["page_beta_implied"])

    spread_pp = k_from_band["k_spread_pp"] if k_from_band else None
    verdict, why = verdict_of(spread_pp, fc.get("gap_pp"))
    hist = band_history(rp, rm, tier=tier)

    payload = {
        "face": "etf_book_beta_estimator_spread",
        "evidence_cutoff": str(ser.index[-1].date()),
        "panel_last_bar": str(close.index[-1].date()),
        "panel_basis": basis,
        "windows": list(WINDOWS),
        "estimator_beta": {k: (None if v is None else round(v, 6)) for k, v in betas.items()},
        "estimator_n_obs": nobs,
        "beta_band": (None if not betas else {
            "min": round(min(v for v in betas.values() if v is not None), 6),
            "max": round(max(v for v in betas.values() if v is not None), 6),
            "spread": round(max(v for v in betas.values() if v is not None)
                            - min(v for v in betas.values() if v is not None), 6),
        }),
        "tiers": rows,
        "widest_tier": widest,
        "band_history": hist,
        "why_the_band": {"expanding_full_sample": decompose(rp, rm),
                         "last_756_sessions": decompose(rp, rm, 756),
                         "last_250_sessions": decompose(rp, rm, 250)},
        "faces_compared": dict(fc, menu=os.path.relpath(menu_path, BASE) if menu_path else None),
        "delivered_beta_if_sized_by_rule": deliver,
        "verdict": verdict,
        "why": why,
        "caveats": [
            "beta_hat here is a slope on total returns of the book the MENU builds (same "
            "class filter / score / 20-bar grid / cost as the ticket), not the forward "
            "account's own realised path -- the two are the r2536 question, not this one.",
            "rolling windows are sessions, not calendar days; 250/500/756 are about 1/2/3 "
            "trading years on this panel.",
            "a band across estimators is not a confidence interval: the estimators share "
            "the same sample, so they are correlated readings, not independent draws.",
            "k is clipped to [0,1] (de-risking only), so a tier whose beta_hat is below "
            "its target shows k=1.0 under every estimator and a zero-width band.",
        ],
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")

    print("panel %s | book from 2020 grid, %d bars | basis %s"
          % (payload["evidence_cutoff"], len(ser), basis["basis"]))
    print("beta by estimator: %s" % ", ".join(
        "%s=%.4f" % (k, v) for k, v in betas.items() if v is not None))
    for r in rows:
        if r["k_spread_pp"] is None:
            print("  beta %.2f: no reading" % r["tier"])
            continue
        print("  beta %.2f  k %.4f..%.4f (band %.2fpp, book %.0f CNY)  %s"
              % (r["tier"], r["k_min"], r["k_max"], r["k_spread_pp"], r["book_spread_cny"],
                 "/".join("%.4f" % v for v in r["k_by_estimator"].values() if v is not None)))
    if fc.get("gap_pp") is not None:
        print("faces: page k_rule=%.6f (beta %.6f) vs menu k=%.6f (beta %.6f) -> %.2fpp"
              % (fc["page_k"], fc["page_beta_implied"] or 0.0,
                 fc["menu_k"], fc["menu_beta_implied"] or 0.0, fc["gap_pp"]))
    if hist.get("points"):
        print("band vs %s on beta %.2f: %.0f%% of the last %d grid points exceeded 5pp "
              "(max %.2fpp at %s)"
              % (hist["other"], hist["tier"], 100.0 * (hist["share_band_gt_5pp"] or 0.0),
                 hist["points"], hist["max_band_pp"] or 0.0, hist["max_band_bar"]))
    print("verdict: %s -- %s" % (verdict, why))
    print("wrote %s" % os.path.relpath(OUT, BASE))
    return 0


def check(path=OUT):
    """Is the published face usable on a page about this bar? (r2475/r2522 lineage)"""
    d = _load(path)
    if not d:
        print("CHECK FAILED: %s missing or unreadable" % os.path.relpath(path, BASE))
        return 1
    cut, pane = d.get("evidence_cutoff"), d.get("panel_last_bar")
    if cut != pane:
        # our own input moved after we priced it: the level is stale, not wrong
        print("STALE: face priced %s, panel now ends %s -- re-run" % (cut, pane))
        return 3
    # r2545: a band struck on another basis than the ticket sizes on is not this book's
    # band -- say STALE so the chain pays the refresh instead of the page quoting two
    # rulers as one comparison (r2386/r2543).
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
    rows = d.get("tiers") or []
    tiers = [round(float(r["tier"]), 4) for r in rows]
    if tiers != [round(t, 4) for t in TIERS]:
        print("CHECK FAILED: tiers %s != %s" % (tiers, list(TIERS)))
        return 1
    for r in rows:
        ks = r.get("k_by_estimator") or {}
        vals = [v for v in ks.values() if v is not None]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        if r.get("k_spread_pp") is None or abs(r["k_spread_pp"] - 100.0 * (hi - lo)) > 0.01:
            print("CHECK FAILED: beta %.2f band does not match its own estimators" % r["tier"])
            return 1
        if any(v < 0.0 or v > 1.0 + 1e-12 for v in vals):
            print("CHECK FAILED: beta %.2f has a k outside [0,1] (leverage)" % r["tier"])
            return 1
    if not d.get("verdict"):
        print("CHECK FAILED: no verdict")
        return 1
    print("CHECK_OK: %s cutoff=%s band=%.4fpp" % (d["verdict"], cut,
                                                  (d.get("beta_band") or {}).get("spread") or 0.0))
    return 0


def _fixture(beta_true=0.45, n=900, seed=7, target=0.20):
    rng = np.random.default_rng(seed)
    rm = pd.Series(rng.normal(0.0004, 0.012, n),
                   index=pd.bdate_range("2020-01-01", periods=n))
    rp = beta_true * rm + pd.Series(rng.normal(0.0, 0.002, n), index=rm.index)
    return rp, rm


def selftest():
    bad = 0
    total = 0

    def ok(name, cond):
        nonlocal bad, total
        total += 1
        if not cond:
            bad += 1
            print("  FAIL %s" % name)

    # 1. an estimator recovers the beta it was built with, on both shapes
    rp, rm = _fixture(0.45)
    b_exp, n_exp = _beta("expanding", rp, rm)
    ok("expanding recovers 0.45", b_exp is not None and abs(b_exp - 0.45) < 0.02)
    ok("expanding n_obs is the usable sample", n_exp > 700)
    b_250, _ = _beta("roll250", rp, rm)
    ok("roll250 recovers 0.45", b_250 is not None and abs(b_250 - 0.45) < 0.06)
    # roll756 needs 756 bars; a 900-bar series leaves 144 readings, not 900
    ok("rolling window trims the sample", _beta("roll756", rp, rm)[1] <= 900 - 756 + 1)

    # 2. the band is the widest-read minus the tightest, and it is zero when the
    #    estimators agree (no fake width)
    same = {"a": 0.45, "b": 0.45, "c": 0.45}
    t = spread_table(same, tiers=(0.20,))
    ok("flat estimators give a zero band", t[0]["k_spread_pp"] == 0.0)
    ok("flat band costs nothing", t[0]["book_spread_cny"] == 0.0)
    wide = {"a": 0.40, "b": 0.50, "c": 0.45}
    t = spread_table(wide, tiers=(0.20,))
    ok("band is max k minus min k", abs(t[0]["k_spread_pp"]
                                       - 100.0 * (0.20 / 0.40 - 0.20 / 0.50)) < 0.01)
    ok("band is priced in book CNY", t[0]["book_spread_cny"] > 0)

    # 3. de-risking only: a book safer than the target clips to k=1.0, zero width
    t = spread_table({"a": 0.05, "b": 0.05}, tiers=(0.50,))
    ok("safer-than-target clips to k=1", abs(t[0]["k_max"] - 1.0) < 1e-12)
    ok("clipped tier has no width", t[0]["k_spread_pp"] == 0.0)

    # 4. the money: sizing with one beta while another holds is a beta error, not a
    #    style choice -- and it is linear in the disagreement
    ok("delivered beta = k * true beta", abs(delivered_beta(0.467638, 0.437993) - 0.20482) < 1e-4)
    ok("no k means no reading", delivered_beta(None, 0.44) is None)
    ok("no beta means no reading", delivered_beta(0.5, None) is None)

    # 5. verdict branches both exist and cannot be reached by accident
    ok("wide band beats the disagreement",
       verdict_of(5.0, 1.1)[0] == "BETA_POINT_IS_COARSER_THAN_THE_DISAGREEMENT")
    ok("narrow band loses to it",
       verdict_of(0.5, 1.1)[0] == "FACE_DISAGREEMENT_IS_THE_BIGGER_ERROR")
    ok("a tie goes to the disagreement branch", verdict_of(1.1, 1.1)[0]
       == "FACE_DISAGREEMENT_IS_THE_BIGGER_ERROR")
    ok("no band is unmeasurable", verdict_of(None, 1.1)[0] == "UNMEASURABLE")
    ok("no face is named", verdict_of(2.0, None)[0] == "NO_FACE_TO_COMPARE")
    # r2545: two faces printing the same k are one ruler read twice, not a cross-check
    ok("a zero gap is not an agreement", verdict_of(0.5, 0.0)[0]
       == "FACES_ARE_THE_SAME_RULER")
    ok("a zero gap says the agreement is not evidence",
       "not evidence" in verdict_of(0.5, 0.0)[1])

    # 6. faces(): the implied beta is target/k, and a missing face yields None not 0
    f = faces({"ceo_page_recon": {"matched_beta": 0.2, "page_k": 0.45663, "matched_k": 0.467638}})
    ok("page beta implied by its k", abs(f["page_beta_implied"] - 0.437993) < 1e-5)
    ok("menu beta implied by its k", abs(f["menu_beta_implied"] - 0.42768) < 1e-5)
    ok("gap is menu minus page in pp", abs(f["gap_pp"] - 1.1008) < 0.01)
    f0 = faces(None)
    ok("missing face gives None", f0["page_beta_implied"] is None and f0["gap_pp"] is None)

    # 7. check() must be able to say STALE (r2475: a red that can never say STALE is a
    #    red the chain can never clear)
    import tempfile
    tmp = os.path.join(tempfile.gettempdir(), "_spread_selftest.json")
    want = BASIS_REPAIR if getattr(O, "REPAIR_PANEL", False) else BASIS_RAW
    good = {"evidence_cutoff": "2026-12-04", "panel_last_bar": "2026-12-04",
            "panel_basis": {"basis": want, "flip_prints_repaired": 169},
            "tiers": [{"tier": t, "k_by_estimator": {"expanding": 0.4}, "k_spread_pp": 0.0}
                      for t in TIERS], "verdict": "X", "beta_band": {"spread": 0.0}}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(good, fh)
    ok("a fresh face checks OK", check(tmp) == 0)
    stale = dict(good, panel_last_bar="2026-12-05")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(stale, fh)
    ok("a moved panel says STALE", check(tmp) == 3)
    # r2545: the basis is part of the reading, and an older face that never recorded one
    # is not assumed to be on the ticket's ruler
    undeclared = {k: v for k, v in good.items() if k != "panel_basis"}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(undeclared, fh)
    ok("a face with no basis says STALE", check(tmp) == 3)
    other = dict(good, panel_basis={"basis": BASIS_RAW if want != BASIS_RAW else BASIS_REPAIR})
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(other, fh)
    ok("a face on the other basis says STALE", check(tmp) == 3)
    broken = dict(good, evidence_cutoff="2026-12-04", panel_last_bar="2026-12-04",
                  tiers=[{"tier": 0.2, "k_by_estimator": {"expanding": 0.4},
                          "k_spread_pp": 3.0}])
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(broken, fh)
    ok("a band that lies about its estimators fails", check(tmp) == 1)
    lev = dict(good, tiers=[{"tier": TIERS[0], "k_by_estimator": {"expanding": 1.4},
                             "k_spread_pp": 0.0}] + good["tiers"][1:])
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(lev, fh)
    ok("leverage fails", check(tmp) == 1)
    try:
        os.remove(tmp)
    except OSError:
        pass

    print("selftest %d/%d PASS" % (total - bad, total))
    return 0 if bad == 0 else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: etf_book_beta_estimator_spread.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
