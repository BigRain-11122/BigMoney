"""Is the 12-name card tradeable at the 20M floor, measured on its OWN ruler? (r2747)

WHY THIS FACE EXISTS
--------------------
r2746 closed the supply red by writing down the question nobody had priced: the
delivery card is quoted at a 20,000,000 CNY floor, while the card's own published
capacity (5% of ADV) is 9,123,940 -- 45.6% of that floor. The card
(`research/WORK-BANK.json::card12_capacity_toll_at_floor`) asks three things in
one breath:

  * on the card's own ruler, does the single-name participation at 20M stay
    under 5% of ADV on EVERY decision day (not just the entry day)?
  * what is the annual square-root impact toll at k=5, in pp/year?
  * what is the card's own all-decisions minimum capacity ceiling?

Everything is measured on the card's own book -- 12 names, R20, vol target 8%,
flat 10bp/side -- not on a neighbour's. The card's judging notes forbid quoting
the 5-name frontier or the N35@20.8M width route as the answer: those are other
books at other widths.

WHAT THE RULER IS (and how it is joined)
----------------------------------------
The published ceiling 9,123,940 comes from `results/etf_capacity_frontier.json`
cell N12_R20, whose own rule line is
`aum = pct / p90(max_single_name_trade_weight / 20d traded value)` -- a **p90**
reading over decision days. The card asks for the same quantity at the wrong-
sided quantile: the MINIMUM over all decision days. Both are printed; the gap
between them is the finding.

Before either number is read, two joins must hold on the closed window:
* the flat card book must reproduce `results/etf_book_production/latest.json`
  `backtest.n12_vt08` (cagr / sharpe / turnover) at the published precision;
* the same ruler run on the UN-TARGETED 12-name book must reproduce the
  frontier's published aum_5pct (a relative tolerance, because that face was
  cut on an older panel and carries no evidence_cutoff of its own).
If a join fails the verdict is CARD_BOOK_NOT_REPRODUCED and no capacity reading
is published -- a ruler that cannot reproduce its own parent face is not a
ruler.

THE ANNUAL TOLL
---------------
`R.open_to_open_equity` is scale-free in capital, so the capital only enters
through the cost function. Two arms at the same decisions: flat 10bp/side (the
card's configured rate) and the card's own square-root impact model at k=5/10/20
(`C.ImpactCost` via `T.cost_fn_for`, the same ruler r2705-r2708 used). The delta
is the annual toll in pp/year, and `toll_cny = pp * capital`. k=5 is the card's
declared `impact_k`; the other two are printed because the coefficient is not
calibrated on this machine (K_DEPENDENT is a legal reading, not a failure).

The impact arm runs at entry_lag=0 because this engine refuses cost_fn with a
moved fill bar (its own documented incompatibility). Both arms therefore share
one convention, which is all a difference needs; the card's declared entry_lag=1
is carried in the payload as a caveat, never silently applied to one arm only.

WHAT IT DOES NOT DO
* it does not re-implement the engine, the impact model or the ADV reader:
  imports R.open_to_open_equity / T.cost_fn_for / C.ImpactCost / P.prep_panel;
* it does not price another book: no width route, no ladder rung, no 5-name
  frontier -- the card's own judging notes forbid those as answers;
* it does not claim a calibrated k: three are printed;
* it does not re-run the frontier: the published cell is quoted and joined.

Usage:
    python scripts/etf_book_card12_capacity_toll.py run
    python scripts/etf_book_card12_capacity_toll.py check
    python scripts/etf_book_card12_capacity_toll.py render
    python scripts/etf_book_card12_capacity_toll.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_capacity as C                    # noqa: E402  ImpactCost / adv_at
import etf_book_ladder_ticket_impact as T        # noqa: E402  cost_fn_for / frozen forms
import etf_book_production as P                  # noqa: E402  the card's own panel + engine
import etf_equity_alpha as A                     # noqa: E402  stats2
import etf_robust_pf as R                        # noqa: E402  open_to_open_equity

SCHEMA = "etf-book-card12-capacity-toll/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_card12_capacity_toll.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_CARD12_CAPACITY_TOLL.md")
BANK = os.path.join(ROOT, "research", "WORK-BANK.json")
PRODUCTION = os.path.join(ROOT, "results", "etf_book_production", "latest.json")
FRONTIER = os.path.join(ROOT, "results", "etf_capacity_frontier.json")

CARD_ID = "card12_capacity_toll_at_floor"
CELL = "N12_R20"
CAPS = (0.01, 0.05)
K_VALUES = (5.0, 10.0, 20.0)
PUB_TOL = 0.005          # relative drift allowed when joining a face this one reads
RULER_TOL = 0.05         # the frontier carries no cutoff; its panel has since grown
JINY = 1e-12


# ------------------------------------------------------------------ small io
def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _sha16(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except Exception:
        return None


def _r6(v):
    return None if v is None else round(float(v), 6)


def _fmt(v):
    return "n/a" if v is None else "{:,.0f}".format(float(v))


def _decimals(x):
    """How many decimals a published number was printed with (0.0957 -> 4)."""
    s = repr(float(x))
    if "e" in s or "E" in s or "." not in s:
        return 0
    return len(s.split(".")[1])


def pub_drift(a, b):
    """Relative drift read at the PUBLISHED precision (r2708's rule).

    The production card prints cagr to 4 decimals and turnover to 3; a rerun of
    0.09571 against a published 0.0957 is rounding, not drift. Gating on the raw
    ratio would red this face over its last printed digit.
    """
    if a is None or b in (None, 0):
        return None
    nd = _decimals(b)
    return round(abs(round(float(a), nd) - float(b)) / abs(float(b)), 8)


def card_spec(bank=None):
    """The queued card's own params and judging thresholds -- read, never hardcoded."""
    doc = bank if bank is not None else _read_json(BANK)
    if not isinstance(doc, dict):
        raise SystemExit("work bank unreadable")
    for c in doc.get("items") or []:
        if c.get("id") == CARD_ID:
            return c
    raise SystemExit("work bank does not carry card %s" % CARD_ID)


# ------------------------------------------------------------------ the ruler
def deltas_from_diag(diag):
    """Per-decision |dw| from the engine's own diag rows.

    The engine holds a frozen book between decisions and re-writes it only on a
    decision, so the trade at row i is exactly (weights of row i) - (weights of
    row i-1). Equal weight 1/n times the sizing scale, names dropped count as a
    full exit. The turnover recomputed here is asserted against the engine's own
    number by the caller -- if the two disagree, this reader is wrong.
    """
    prev, rows = {}, []
    for r in diag:
        picks = list(r.get("book") or [])
        if not picks:
            prev = {}
            continue
        n = max(1, len(picks))
        s = 1.0 if r.get("scale") is None else float(r["scale"])
        w = {k: s / n for k in picks}
        d = {k: abs(w.get(k, 0.0) - prev.get(k, 0.0)) for k in set(w) | set(prev)}
        d = {k: v for k, v in d.items() if v > JINY}
        rows.append({"date": str(r["date"]), "turnover": round(sum(d.values()), 8),
                     "delta": {k: round(v, 8) for k, v in d.items()},
                     "scale": round(s, 6), "n_names": n})
        prev = w
    return rows


def adv_ratios(trades, amt):
    """max over traded names of |dw| / ADV20, per decision, with missing legs flagged.

    ADV is the decision bar's own row -- the frontier pocket rule's convention
    (`amt.loc[d]`), so the two readings answer the same question.
    """
    rows, missing = [], 0
    for t in trades:
        d = pd.Timestamp(t["date"])
        if d not in amt.index:
            rows.append({"date": t["date"], "turnover": t["turnover"],
                         "max_dw_over_adv": None, "tightest_name": None,
                         "missing_legs": len(t["delta"]), "why": "no_adv_row"})
            missing += len(t["delta"])
            continue
        a = amt.loc[d]
        worst, tightest, miss = 0.0, None, 0
        for sym, dw in t["delta"].items():
            if dw <= 0:
                continue
            try:
                v = float(a.get(sym, float("nan")))
            except Exception:
                v = float("nan")
            if not math.isfinite(v) or v <= 0:
                miss += 1
                continue
            ratio = dw / v
            if ratio > worst:
                worst, tightest = ratio, sym
        rows.append({"date": t["date"], "turnover": t["turnover"],
                     "max_dw_over_adv": round(worst, 10),
                     "tightest_name": tightest, "missing_legs": miss})
        missing += miss
    return rows, missing


def ratios_of(rows):
    return [r["max_dw_over_adv"] for r in rows
            if r.get("max_dw_over_adv") is not None and r["max_dw_over_adv"] > 0]


def capacity_from_ratios(ratios, pct, agg="p90"):
    """CNY ceiling at one participation cap. `min` = the card's all-decisions ask."""
    vals = [float(v) for v in ratios if v is not None and float(v) > 0]
    if not vals:
        return None
    q = max(vals) if agg == "min" else float(np.percentile(vals, 90))
    if q <= 0:
        return None
    return round(float(pct) / q, 2)


def share_at_capital(ratios, capital):
    """Worst single-name participation (fraction of ADV) at a given capital."""
    vals = [float(v) for v in ratios if v is not None and float(v) > 0]
    if not vals or capital is None:
        return None
    return round(max(vals) * float(capital), 8)


def tightest(rows):
    """The decision that sets the all-days minimum, as a named reading."""
    best = None
    for r in rows:
        v = r.get("max_dw_over_adv")
        if v is None or v <= 0:
            continue
        if best is None or v > best["max_dw_over_adv"]:
            best = {"date": r["date"], "max_dw_over_adv": v,
                    "tightest_name": r.get("tightest_name"),
                    "turnover": r.get("turnover")}
    return best


# ------------------------------------------------------------------ verdict
def capacity_word(cap_min_5pct, floor_cny, published_cny):
    if cap_min_5pct is None:
        return "CARD_CAPACITY_NOT_MEASURED"
    if cap_min_5pct >= floor_cny:
        return "FLOOR_TRADES_ON_THE_CARDS_OWN_RULER"
    if published_cny and cap_min_5pct >= published_cny * (1.0 - 1e-9):
        return "PUBLISHED_CEILING_HOLDS_ON_EVERY_DECISION"
    return "FLOOR_BEYOND_THE_CARDS_OWN_RULER"


def published_ceiling_state(cap_min_5pct, cap_min_5pct_untargeted, published_cny):
    """Did the published 9.12M survive the harder (all-decisions) reading?

    The published number was cut on the UN-TARGETED 12-name book (the frontier's
    own weights), so the question is asked on that book: a p90 reading that fails
    the all-days minimum was a typical-day number all along. The card's own
    de-levered book is a different book and is reported beside it, never mixed in.
    """
    if cap_min_5pct is None:
        return None
    if published_cny and cap_min_5pct >= published_cny * (1.0 - 1e-9):
        return "PUBLISHED_CEILING_SURVIVES_THE_MIN_RULER"
    if cap_min_5pct_untargeted is not None and published_cny and \
            cap_min_5pct_untargeted < published_cny * (1.0 - 1e-9):
        return "PUBLISHED_CEILING_IS_A_P90_READING"
    return "PUBLISHED_CEILING_IS_NOT_A_P90_READING_EITHER"


def toll_state(pp, line_pp):
    if pp is None:
        return "TOLL_NOT_MEASURED"
    return ("TOLL_UNDER_THE_CARD_LINE" if abs(float(pp)) <= float(line_pp)
            else "TOLL_OVER_THE_CARD_LINE")


def line_straddled_by_k(k_pps, line_pp):
    """Is the card's toll line crossed by some k and not by others? Then the gate
    is a reading about an uncalibrated coefficient, not a verdict on the book."""
    ks = [v for v in k_pps if v is not None]
    if len(ks) < 2:
        return False
    return any(abs(float(v)) <= float(line_pp) for v in ks) and \
        any(abs(float(v)) > float(line_pp) for v in ks)


# ------------------------------------------------------------------ engine arms
def book_stats(ser, turn, n_hold, rebal, vol_target, cost_bp):
    out = {}
    for lbl, sl in (("full", ser), ("is", ser[ser.index <= P.IS_END]),
                    ("oos", ser[ser.index > P.IS_END])):
        m = A.stats2(sl, lbl)
        out[lbl] = {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}
    out["turnover_per_decision"] = round(turn, 3)
    out["n_hold"] = n_hold
    out["rebal"] = rebal
    out["vol_target"] = vol_target
    out["cost_bp"] = cost_bp
    return out


def arm(close, openp, amt, score, n_hold, rebal, cost, vol_target,
        nav=None, k_bp=None):
    """One engine run. nav+k_bp given -> square-root impact replaces the flat rate."""
    diag = []
    fn, ic = (T.cost_fn_for(amt, nav, k_bp, trace=True) if k_bp is not None else (None, None))
    ser, turn = R.open_to_open_equity(close, openp, amt, score, rebal, n_hold, cost,
                                      vol_target=vol_target, diag=diag, cost_fn=fn)
    st = book_stats(ser, turn, n_hold, rebal, vol_target, cost * 1e4)
    return st, diag, ic


# ------------------------------------------------------------------ build
def build(panel=None, spec=None):
    t0 = datetime.now()
    card = spec if spec is not None else card_spec()
    prm = card.get("params") or {}
    crit = card.get("crit") or {}

    n_hold = int(prm.get("n_hold") or 12)
    rebal = int(prm.get("rebal") or 20)
    vt = prm.get("vol_target")
    vt = None if vt is None else float(vt)
    cost_bp = float(prm.get("cost_bp_side") or 10.0)
    cost = cost_bp / 1e4
    floor_cny = float(crit.get("H1_capacity_all_decisions_cny_min") or 9_123_940.0)
    line_pp = float(crit.get("H2_toll_at_20m_pp_max") or 1.5)
    share_max = float(crit.get("H3_share_of_adv_max") or 0.05)
    capital_grid = [float(c) for c in (prm.get("capital_cny") or [20_000_000.0])]
    floor_20m = 20_000_000.0
    if capital_grid:
        floor_20m = max(capital_grid)

    if panel is None:
        close, openp, amt, score, _cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score, n_flip = panel[0], panel[1], panel[2], panel[3], None
    bar = str(close.index[-1].date())

    # ---- join 1: the flat card book vs the production face
    st_flat, diag_flat, _ = arm(close, openp, amt, score, n_hold, rebal, cost, vt)
    prod = _read_json(PRODUCTION) or {}
    pub_card = ((prod.get("backtest") or {}).get("n12_vt08") or {})
    pub_full = pub_card.get("full") or {}
    j_cagr = pub_drift(st_flat["full"].get("cagr"), pub_full.get("cagr"))
    j_sharpe = pub_drift(st_flat["full"].get("sharpe"), pub_full.get("sharpe"))
    j_turn = pub_drift(st_flat.get("turnover_per_decision"),
                       pub_card.get("turnover_per_decision"))
    join_card = {
        "ok": all(d is not None and d <= PUB_TOL for d in (j_cagr, j_sharpe, j_turn)),
        "source": "results/etf_book_production/latest.json::backtest.n12_vt08",
        "source_sha16": _sha16(PRODUCTION),
        "published": {"cagr": pub_full.get("cagr"), "sharpe": pub_full.get("sharpe"),
                      "turnover": pub_card.get("turnover_per_decision"),
                      "evidence_cutoff": prod.get("evidence_cutoff")},
        "rerun": {"cagr": _r6(st_flat["full"].get("cagr")),
                  "sharpe": _r6(st_flat["full"].get("sharpe")),
                  "turnover": st_flat.get("turnover_per_decision")},
        "pub_drift": {"cagr": j_cagr, "sharpe": j_sharpe, "turnover": j_turn},
        "gate": "relative drift at the published precision, tol %g" % PUB_TOL,
    }

    # ---- join 2: the same ruler on the UN-TARGETED 12-name book vs the frontier cell
    st_un, diag_un, _ = arm(close, openp, amt, score, n_hold, rebal, cost, None)
    trades_un = deltas_from_diag(diag_un)
    rows_un, miss_un = adv_ratios(trades_un, amt)
    ratios_un = ratios_of(rows_un)
    fr = _read_json(FRONTIER) or {}
    cell_pub = next((c for c in (fr.get("cells") or []) if c.get("cell") == CELL), None) or {}
    pub_aum5 = cell_pub.get("aum_5pct")
    ruler_p90_5pct = capacity_from_ratios(ratios_un, 0.05, "p90")
    ruler_drift = (None if (ruler_p90_5pct is None or pub_aum5 in (None, 0))
                   else round(abs(ruler_p90_5pct - float(pub_aum5)) / float(pub_aum5), 8))
    join_ruler = {
        "ok": ruler_drift is not None and ruler_drift <= RULER_TOL,
        "cell": CELL,
        "source": "results/etf_capacity_frontier.json::cells[%s]" % CELL,
        "source_sha16": _sha16(FRONTIER),
        "published_aum_5pct": pub_aum5,
        "rerun_p90_5pct": ruler_p90_5pct,
        "rel_drift": ruler_drift,
        "tol": RULER_TOL,
        "why_partial": ("this face carries no evidence_cutoff of its own and was cut on an "
                        "older panel; the join is a tolerance, not a bit-identity"),
        "untargeted_check": {"cagr_published": cell_pub.get("cagr"),
                             "cagr_rerun": _r6(st_un["full"].get("cagr")),
                             "turnover_published": cell_pub.get("turnover"),
                             "turnover_rerun": st_un.get("turnover_per_decision")},
    }

    # ---- the card's own book: per-decision trades, participation, capacity
    trades = deltas_from_diag(diag_flat)
    rows, missing = adv_ratios(trades, amt)
    ratios = ratios_of(rows)
    recomputed_turn = (round(float(np.mean([t["turnover"] for t in trades])), 3)
                       if trades else None)
    caps = {}
    for pct in CAPS:
        caps["%.0f%%" % (pct * 100)] = {
            "p90": capacity_from_ratios(ratios, pct, "p90"),
            "min": capacity_from_ratios(ratios, pct, "min"),
        }
    cap_min_5 = caps["5%"]["min"]
    cap_p90_5 = caps["5%"]["p90"]
    tight = tightest(rows)

    # the same ruler on the book the published 9.12M was actually cut on
    caps_un = {}
    for pct in CAPS:
        caps_un["%.0f%%" % (pct * 100)] = {
            "p90": capacity_from_ratios(ratios_un, pct, "p90"),
            "min": capacity_from_ratios(ratios_un, pct, "min"),
        }
    cap_min_5_un = caps_un["5%"]["min"]
    cap_p90_5_un = caps_un["5%"]["p90"]

    grid = {}
    for cap in sorted({floor_20m, floor_cny}):
        grid["%.0f" % cap] = {
            "share_worst": share_at_capital(ratios, cap),
            "share_p90_day": (round(float(np.percentile(ratios, 90)) * cap, 8)
                              if ratios else None),
            "share_cap": share_max,
            "legal": (share_at_capital(ratios, cap) is not None
                      and share_at_capital(ratios, cap) <= share_max),
        }

    # ---- impact arms at the floor (and at the card's published ceiling)
    arms, deltas_pp = [], []
    for nav in sorted({floor_20m, floor_cny}):
        base = st_flat["full"].get("cagr")
        for k in K_VALUES:
            st, _d, ic = arm(close, openp, amt, score, n_hold, rebal, cost, vt,
                             nav=nav, k_bp=k)
            pp = (None if (st["full"].get("cagr") is None or base is None)
                  else round((float(st["full"]["cagr"]) - float(base)) * 100.0, 6))
            row = {"capital_cny": round(float(nav), 2), "k_bp": k,
                   "cagr_full": _r6(st["full"].get("cagr")),
                   "cagr_oos": _r6(st["oos"].get("cagr")),
                   "cagr_is": _r6(st["is"].get("cagr")),
                   "sharpe_full": _r6(st["full"].get("sharpe")),
                   "maxdd_full": _r6(st["full"].get("maxdd")),
                   "delta_pp_vs_flat": pp,
                   "annual_toll_cny": (None if pp is None else round(pp / 100.0 * float(nav), 2)),
                   "retention_full": T.retention_of(st["full"].get("cagr"), base),
                   "participation_max": (max((x["participation_max"] for x in (ic.rows if ic else [])
                                              if x.get("participation_max") is not None),
                                             default=None)),
                   "n_decisions": len(ic.rows) if ic else 0,
                   "missing_adv_decisions": (sum(1 for x in (ic.rows or [])
                                                 if x.get("missing_adv_legs"))),
                   "entry_lag": 0}
            arms.append(row)
            if nav == floor_20m:
                deltas_pp.append(pp)

    at20 = [a for a in arms if a["capital_cny"] == round(floor_20m, 2)]
    k5 = next((a for a in at20 if a["k_bp"] == 5.0), {})
    k10 = next((a for a in at20 if a["k_bp"] == 10.0), {})
    k20 = next((a for a in at20 if a["k_bp"] == 20.0), {})
    words = T.delta_words([k5.get("delta_pp_vs_flat"), k10.get("delta_pp_vs_flat"),
                           k20.get("delta_pp_vs_flat")])

    measured = bool(cap_min_5 is not None and k5.get("delta_pp_vs_flat") is not None)
    if not (join_card["ok"] and join_ruler["ok"]):
        verdict = "CARD_BOOK_NOT_REPRODUCED"
    elif not measured or missing:
        verdict = "CARD_CAPACITY_NOT_MEASURED"
    else:
        verdict = capacity_word(cap_min_5, floor_20m, floor_cny)

    tol_state = toll_state(k5.get("delta_pp_vs_flat"), line_pp)
    cap_state = published_ceiling_state(cap_min_5, cap_min_5_un, floor_cny)
    line_straddled = line_straddled_by_k(
        [k5.get("delta_pp_vs_flat"), k10.get("delta_pp_vs_flat"), k20.get("delta_pp_vs_flat")],
        line_pp)

    hits = {
        "H1_capacity_all_decisions_cny_min": {
            "pass": bool(cap_min_5 is not None and cap_min_5 >= floor_cny),
            "reading": cap_min_5, "threshold": floor_cny},
        "H2_toll_at_20m_pp_max": {
            "pass": bool(k5.get("delta_pp_vs_flat") is not None
                         and abs(k5["delta_pp_vs_flat"]) <= line_pp),
            "reading": k5.get("delta_pp_vs_flat"), "threshold": -line_pp},
        "H3_share_of_adv_max": {
            "pass": bool(grid["%.0f" % floor_20m]["legal"]),
            "reading": grid["%.0f" % floor_20m]["share_worst"], "threshold": share_max},
        "H4_repro_tol_pp": {
            "pass": bool(join_card["ok"]), "reading": join_card["pub_drift"], "threshold": 0.05},
    }

    payload = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "script": "scripts/etf_book_card12_capacity_toll.py",
        "source": {"bank": "research/WORK-BANK.json", "bank_sha16": _sha16(BANK),
                   "production": "results/etf_book_production/latest.json",
                   "production_sha16": _sha16(PRODUCTION),
                   "frontier": "results/etf_capacity_frontier.json",
                   "frontier_sha16": _sha16(FRONTIER),
                   "engine": "R.open_to_open_equity + T.cost_fn_for/C.ImpactCost",
                   "panel_flips_repaired": n_flip},
        "card": {"id": card.get("id"), "question": card.get("question"),
                 "status": card.get("status"), "params": prm, "crit": crit,
                 "judging_notes": card.get("judging_notes")},
        "config": {"n_hold": n_hold, "rebal": rebal, "vol_target": vt,
                   "cost_bp_side": cost_bp, "caps": list(CAPS), "k_values": list(K_VALUES),
                   "capital_floor_cny": floor_20m, "published_ceiling_cny": floor_cny,
                   "ruler": ("max_single_name_trade_weight / 20d traded value, "
                             "aum = pct / quantile"),
                   "entry_lag_note": ("impact arms run at entry_lag=0: the engine refuses "
                                      "cost_fn with a moved fill bar, so both arms share one "
                                      "convention; the card declares entry_lag=1")},
        "join_card": join_card,
        "join_ruler": join_ruler,
        "book": {"flat": st_flat,
                 "n_decisions": len(trades),
                 "turnover_recomputed": recomputed_turn,
                 "turnover_engine": st_flat.get("turnover_per_decision"),
                 "turnover_identity": bool(recomputed_turn is not None
                                           and st_flat.get("turnover_per_decision") is not None
                                           and abs(recomputed_turn
                                                   - st_flat["turnover_per_decision"]) <= 1e-3),
                 "scale_range": (None if not trades else
                                 [min(t["scale"] for t in trades),
                                  max(t["scale"] for t in trades)])},
        "capacity": {"caps": caps,
                     "tightest_decision": tight,
                     "missing_adv_legs": missing,
                     "at_capital": grid,
                     "n_ratio_observations": len(ratios)},
        "capacity_untargeted": {
            "caps": caps_un,
            "note": ("the UN-targeted 12-name book -- the weights the published 9,123,940 "
                     "was cut on; kept as its own block so the two books are never averaged"),
            "published_aum_5pct": pub_aum5,
            "n_ratio_observations": len(ratios_un),
            "missing_adv_legs": miss_un},
        "arms": arms,
        "toll": {"primary_k": 5.0, "primary_pp": k5.get("delta_pp_vs_flat"),
                 "k_10_pp": k10.get("delta_pp_vs_flat"),
                 "k_20_pp": k20.get("delta_pp_vs_flat"),
                 "k_words": words, "line_pp": -line_pp, "state": tol_state,
                 "line_straddled_by_k": line_straddled,
                 "annual_toll_cny_at_20m": k5.get("annual_toll_cny")},
        "card_hits": hits,
        "capacity_state": cap_state,
        "verdict": verdict,
        "sensitivity": {"k_dependent": bool(words is None or len(set(words)) > 1)},
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1),
    }
    payload["sentences"] = sentences(payload)
    payload["sentence"] = payload["sentences"][0] if payload["sentences"] else None
    return payload


# ------------------------------------------------------------------ sentences
def sentences(p):
    out = []
    cap = p.get("capacity") or {}
    caps = cap.get("caps") or {}
    tight = cap.get("tightest_decision") or {}
    jr = p.get("join_ruler") or {}
    jc = p.get("join_card") or {}
    toll = p.get("toll") or {}
    cfg = p.get("config") or {}
    floor = cfg.get("capital_floor_cny")
    published = cfg.get("published_ceiling_cny")
    at20 = (cap.get("at_capital") or {}).get("%.0f" % (floor or 0), {})
    cap_un = (p.get("capacity_untargeted") or {}).get("caps") or {}

    if p.get("verdict") == "CARD_BOOK_NOT_REPRODUCED":
        out.append("先过复现门：12 名卡平成本重推 年化 %s / 夏普 %s / 换手 %s，对不上生产面"
                   "（%s / %s / %s）；尺子对不上自己的父面，不给容量读数。"
                   % (jc.get("rerun", {}).get("cagr"), jc.get("rerun", {}).get("sharpe"),
                      jc.get("rerun", {}).get("turnover"),
                      jc.get("published", {}).get("cagr"), jc.get("published", {}).get("sharpe"),
                      jc.get("published", {}).get("turnover")))
        out.append("同尺在无波动目标 12 名书上重推 p90 容量 %s 元，对已发布前沿 %s 元（相对差 %s，"
                   "容差 %.0f%%——该面无 cutoff 属容忍式对接）。"
                   % (_fmt(jr.get("rerun_p90_5pct")), _fmt(jr.get("published_aum_5pct")),
                      jr.get("rel_drift"), (jr.get("tol") or 0) * 100))
        return out

    if p.get("verdict") == "CARD_CAPACITY_NOT_MEASURED":
        out.append("有决策日的成交额缺 ADV（%s 条腿），容量读数不成立——缺的不是小数目，是"
                   "「那天这只名字有没有成交额」这类事实。" % cap.get("missing_adv_legs"))
        return out

    out.append("在卡自己的尺子上（12 名·R20·8%% 波动目标）重放 %s 个决策日，最紧的那天是 %s（%s），"
               "按 5%% 参与率闸换算，全决策日最低容量 %s 元 = 2,000 万地板的 %.1f%%；p90 口径是 %s 元。"
               % (cap.get("n_ratio_observations"), tight.get("date"), tight.get("tightest_name"),
                  _fmt(caps.get("5%", {}).get("min")),
                  100.0 * (caps.get("5%", {}).get("min") or 0) / float(floor or 1),
                  _fmt(caps.get("5%", {}).get("p90"))))
    out.append("已发布的 %s 元是在无波动目标的 12 名书上按 p90 切的；同一本书改成「全决策日最低」"
               "读出来是 %s 元（差 %+.1f%%）——两个数都对，问的是不同的问题，卡问的是后一个。"
               % (_fmt(published), _fmt(cap_un.get("5%", {}).get("min")),
                  100.0 * ((cap_un.get("5%", {}).get("min") or 0) / float(published or 1) - 1.0)))
    if at20:
        out.append("按 2,000 万下单，最紧单名参与率 %.2f%%（闸线 %.0f%%）→ %s；年度冲击成本 k=5 "
                   "%+.2fpp/年（%s 元），卡闸 %.1fpp → %s。k=10 %+.2fpp、k=20 %+.2fpp%s。"
                   % ((at20.get("share_worst") or 0) * 100.0,
                      (at20.get("share_cap") or 0) * 100.0,
                      "合法" if at20.get("legal") else "越线",
                      toll.get("primary_pp") or 0, _fmt(toll.get("annual_toll_cny_at_20m")),
                      abs(float(toll.get("line_pp") or 0)),
                      "过线" if toll.get("state") == "TOLL_UNDER_THE_CARD_LINE" else "超线",
                      toll.get("k_10_pp") or 0, toll.get("k_20_pp") or 0,
                      "——k=10 已越 1.5pp 线，卡闸在系数上不稳健" if toll.get("line_straddled_by_k") else ""))
    if p.get("verdict") == "FLOOR_TRADES_ON_THE_CARDS_OWN_RULER":
        out.append("结论：2,000 万在这本书自己的尺子上成交得动，LIVE 页与交付卡可继续按地板报价。")
    else:
        out.append("结论：2,000 万地板在这本书上不成立——LIVE 页与交付卡应按实测最低容量 %s 元报价，"
                   "20M 地板只能由宽度路线承担。"
                   % _fmt(caps.get("5%", {}).get("min")))
    if p.get("sensitivity", {}).get("k_dependent"):
        out.append("三档 k 落在不同档位：冲击系数本机没有标定，这条面不挑一个好看的说。")
    return out


# ------------------------------------------------------------------ render
def render_md(p):
    lines = []
    lines.append("# 12 名卡在 2,000 万地板上的容量与冲击费（r2747）\n")
    lines.append("**判词**：`%s` ｜ 容量状态 `%s` ｜ 冲击状态 `%s`\n"
                 % (p.get("verdict"), p.get("capacity_state"), (p.get("toll") or {}).get("state")))
    lines.append("盘面截止 %s ｜ 证据面 `results/etf_book_card12_capacity_toll.json`\n"
                 % p.get("evidence_cutoff"))
    lines.append("## 这张面问什么\n")
    card = p.get("card") or {}
    lines.append("> %s\n" % (card.get("question") or ""))
    lines.append("判据（卡自己写的）：H1 全决策日最低容量 ≥ %s 元；H2 2,000 万上年度冲击 ≤ %spp；"
                 "H3 单名参与率 ≤ %.0f%%；H4 复现容差 %spp。\n"
                 % (_fmt((p.get("config") or {}).get("published_ceiling_cny")),
                    (p.get("card_hits") or {}).get("H2_toll_at_20m_pp_max", {}).get("threshold", 0) * -1.0,
                    ((p.get("capacity") or {}).get("at_capital") or {})
                    .get("%.0f" % ((p.get("config") or {}).get("capital_floor_cny") or 0), {})
                    .get("share_cap", 0.05) * 100.0,
                    (p.get("card_hits") or {}).get("H4_repro_tol_pp", {}).get("threshold", 0.05)))
    lines.append("## 读数\n")
    lines.append("| 项 | 读数 | 闸线 | 过否 |")
    lines.append("|---|---|---|---|")
    for key, h in (p.get("card_hits") or {}).items():
        val = h.get("reading")
        if isinstance(val, dict):
            val = "cagr %s / sharpe %s / turn %s" % (
                val.get("cagr"), val.get("sharpe"), val.get("turnover"))
        lines.append("| %s | %s | %s | %s |"
                     % (key, val, h.get("threshold"), "PASS" if h.get("pass") else "FAIL"))
    lines.append("")
    cap = p.get("capacity") or {}
    caps = cap.get("caps") or {}
    for cap_key in sorted(caps):
        row = caps[cap_key]
        lines.append("* %s 参与率上限：p90 口径容量 %s 元 / 全决策日最低 %s 元"
                     % (cap_key, _fmt(row.get("p90")), _fmt(row.get("min"))))
    at = cap.get("at_capital") or {}
    for k in sorted(at):
        r = at[k]
        lines.append("* %s 元资本：最紧单名参与率 %.4f%%（p90 日 %.4f%%），闸 %.0f%%"
                     % (_fmt(k), (r.get("share_worst") or 0) * 100.0,
                        (r.get("share_p90_day") or 0) * 100.0, (r.get("share_cap") or 0) * 100.0))
    un = p.get("capacity_untargeted") or {}
    if un.get("caps"):
        lines.append("")
        lines.append("## 已发布 9,123,940 是哪一本书的哪个分位\n")
        for cap_key in sorted(un["caps"]):
            row = un["caps"][cap_key]
            lines.append("* 无波动目标 12 名书 %s：p90 %s 元 / 全决策日最低 %s 元"
                         % (cap_key, _fmt(row.get("p90")), _fmt(row.get("min"))))
        lines.append("* 前沿发布值 %s 元（该面不带 cutoff，本面按 %.0f%% 相对容差对接）"
                     % (_fmt(un.get("published_aum_5pct")),
                        ((p.get("join_ruler") or {}).get("tol") or 0) * 100))
    lines.append("")
    lines.append("## 冲击费（同决策两臂之差）\n")
    lines.append("| 资本 | k | 年化 | 对平成本 | 年费(元) | 保留率 |")
    lines.append("|---|---|---|---|---|---|")
    for a in p.get("arms") or []:
        lines.append("| %s | %g | %.2f%% | %+.2fpp | %s | %s |"
                     % (_fmt(a.get("capital_cny")), a.get("k_bp"),
                        (a.get("cagr_full") or 0) * 100.0, a.get("delta_pp_vs_flat") or 0,
                        _fmt(a.get("annual_toll_cny")), a.get("retention_full")))
    lines.append("")
    lines.append("## 复现门\n")
    jc = p.get("join_card") or {}
    jr = p.get("join_ruler") or {}
    lines.append("* 12 名卡 vs 生产面：%s（cagr 漂移 %s / sharpe %s / 换手 %s）"
                 % ("PASS" if jc.get("ok") else "FAIL",
                    (jc.get("pub_drift") or {}).get("cagr"),
                    (jc.get("pub_drift") or {}).get("sharpe"),
                    (jc.get("pub_drift") or {}).get("turnover")))
    lines.append("* 同尺 vs 前沿 N12_R20：%s（重推 p90 %s vs 发布 %s，相对差 %s，容差 %s）"
                 % ("PASS" if jr.get("ok") else "PARTIAL",
                    _fmt(jr.get("rerun_p90_5pct")), _fmt(jr.get("published_aum_5pct")),
                    jr.get("rel_drift"), jr.get("tol")))
    lines.append("")
    lines.append("## 口径披露\n")
    lines.append("* 冲击臂跑 entry_lag=0：引擎拒绝把 cost_fn 与移动的成交 bar 组合，两臂同口径才可比；"
                 "卡声明 entry_lag=1。\n")
    lines.append("* k=5 是卡声明的系数；k=10/20 一并印出，因为系数本机没有标定。\n")
    lines.append("* 容量取 `|Δw| / ADV20`（决策 bar 当日的成交额），与前沿簇的口径逐字一致。\n")
    lines.append("")
    return "\n".join(lines)


# ------------------------------------------------------------------ check
def _check_arith(p):
    """Every published number has to be re-derivable from what is in the payload."""
    bad = []
    cap = p.get("capacity") or {}
    caps = cap.get("caps") or {}
    for key, row in caps.items():
        pct = float(key.rstrip("%")) / 100.0
        for agg in ("p90", "min"):
            if row.get(agg) is None:
                bad.append("capacity %s %s missing" % (key, agg))
    ratios = cap.get("n_ratio_observations")
    if not ratios:
        bad.append("no ratio observations")
    at = cap.get("at_capital") or {}
    for k, row in at.items():
        if row.get("share_worst") is None:
            bad.append("share_worst missing at %s" % k)
        elif row.get("share_cap") is not None and row["share_worst"] > row["share_cap"] * 1.0000001 \
                and row.get("legal"):
            bad.append("share above cap but marked legal at %s" % k)
    for a in p.get("arms") or []:
        if a.get("cagr_full") is None:
            bad.append("arm %s k=%s has no cagr" % (a.get("capital_cny"), a.get("k_bp")))
    toll = p.get("toll") or {}
    if toll.get("primary_pp") is None:
        bad.append("primary toll missing")
    hits = p.get("card_hits") or {}
    if "H1_capacity_all_decisions_cny_min" not in hits:
        bad.append("card hits missing")
    # verdict must follow from the published threshold
    v = p.get("verdict")
    cap_min = (caps.get("5%") or {}).get("min")
    floor = (p.get("config") or {}).get("capital_floor_cny")
    if v in ("FLOOR_TRADES_ON_THE_CARDS_OWN_RULER", "FLOOR_BEYOND_THE_CARDS_OWN_RULER") \
            and cap_min is not None and floor:
        expect = "FLOOR_TRADES_ON_THE_CARDS_OWN_RULER" if cap_min >= floor \
            else "FLOOR_BEYOND_THE_CARDS_OWN_RULER"
        if v != expect:
            bad.append("verdict %s does not follow from cap_min %s vs floor %s"
                       % (v, cap_min, floor))
    return bad


def check():
    p = _read_json(RESULT)
    if not isinstance(p, dict):
        print("no face at %s -- run it first" % RESULT)
        return 2
    src = p.get("source") or {}
    moved = []
    for key, path in (("bank_sha16", BANK), ("production_sha16", PRODUCTION),
                      ("frontier_sha16", FRONTIER)):
        now = _sha16(path)
        if now and src.get(key) and now != src[key]:
            moved.append(key.replace("_sha16", ""))
    if moved:
        print("STALE: %s moved since the face was cut (the face is one generation old; "
              "the chain pays one rebuild)" % ",".join(moved))
        return 3
    bad = _check_arith(p)
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 1
    caps = (p.get("capacity") or {}).get("caps") or {}
    print("CHECK OK: verdict=%s cap_min_5pct=%s toll_k5=%s evidence_cutoff=%s"
          % (p.get("verdict"), (caps.get("5%") or {}).get("min"),
             (p.get("toll") or {}).get("primary_pp"), p.get("evidence_cutoff")))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    fails = []
    checks = 0

    def _chk(cond, name):
        nonlocal checks
        checks += 1
        if not cond:
            fails.append(name)

    # L1 the two quantiles are different questions, not two names for one
    ratios = [0.001 * i for i in range(1, 101)]      # 0.001 .. 0.100
    cap_min = capacity_from_ratios(ratios, 0.05, "min")
    cap_p90 = capacity_from_ratios(ratios, 0.05, "p90")
    _chk(abs(cap_min - 0.05 / 0.100) < 1e-6, "L1 min uses the largest ratio")
    _chk(cap_min < cap_p90, "L1 min capacity is below p90 capacity")

    # L2 deltas from a diag reproduce the engine's turnover, including scale moves
    diag = [{"date": "2020-01-02", "book": ["A", "B"], "scale": 1.0},
            {"date": "2020-02-03", "book": ["A", "B"], "scale": 1.0},
            {"date": "2020-03-02", "book": ["B", "C"], "scale": 0.5}]
    tr = deltas_from_diag(diag)
    _chk(abs(tr[0]["turnover"] - 1.0) < 1e-9, "L2 first build is a full turnover")
    _chk(tr[1]["turnover"] == 0.0, "L2 same book same scale is zero turnover")
    # 1/2 -> 1/4 each at scale 0.5: A exits 0.50, B cuts 0.25, C buys 0.25 = 1.00.
    # (first written as 0.50 -- the exit of a full-weight name still has to be paid)
    _chk(abs(tr[2]["turnover"] - 1.00) < 1e-9, "L2 de-lever plus swap counted as 1.00")

    # L3 a dropped name is a full exit, not a silent omission
    diag2 = [{"date": "d1", "book": ["A", "B"], "scale": 1.0},
             {"date": "d2", "book": ["A"], "scale": 1.0}]
    tr2 = deltas_from_diag(diag2)
    _chk(abs(tr2[1]["delta"].get("B") - 0.5) < 1e-9, "L3 dropped name counts its full weight")

    # L4 participation is linear in capital; halving scale doubles capacity
    rows = [{"date": "a", "max_dw_over_adv": 0.002, "turnover": 1.0},
            {"date": "b", "max_dw_over_adv": 0.004, "turnover": 1.0}]
    _chk(abs(share_at_capital(ratios_of(rows), 1e7) - 40000.0) < 1e-3, "L4 share = ratio x capital")
    half = deltas_from_diag([{"date": "d", "book": ["A", "B"], "scale": 0.5}])
    full = deltas_from_diag([{"date": "d", "book": ["A", "B"], "scale": 1.0}])
    _chk(abs(half[0]["turnover"] - 0.5 * full[0]["turnover"]) < 1e-12,
         "L4 half size is half the trade")

    # L5 the verdict follows from the capacity, not from the mood
    _chk(capacity_word(None, 2e7, 9e6) == "CARD_CAPACITY_NOT_MEASURED", "L5a unmeasured")
    _chk(capacity_word(2.5e7, 2e7, 9e6) == "FLOOR_TRADES_ON_THE_CARDS_OWN_RULER", "L5b above floor")
    _chk(capacity_word(9.5e6, 2e7, 9e6) == "PUBLISHED_CEILING_HOLDS_ON_EVERY_DECISION", "L5c published holds")
    _chk(capacity_word(6e6, 2e7, 9e6) == "FLOOR_BEYOND_THE_CARDS_OWN_RULER", "L5d below published")

    # L6 published-precision drift is not raw drift
    _chk(pub_drift(0.09571, 0.0957) == 0.0, "L6a rounding is not drift")
    _chk((pub_drift(0.0961, 0.0957) or 0) > 0.001, "L6b a printed digit that moves is drift")

    # L7 a missing ADV is flagged, never silently dropped
    amt = pd.DataFrame({"A": [1e8, 1e8]}, index=[pd.Timestamp("2020-01-02"),
                                                 pd.Timestamp("2020-02-03")])
    trades = [{"date": "2020-01-02", "turnover": 1.0, "delta": {"A": 1.0, "Z": 1.0}}]
    rows7, missing7 = adv_ratios(trades, amt)
    _chk(missing7 == 1, "L7 missing name counted")
    _chk(rows7[0]["missing_legs"] == 1, "L7 missing leg recorded on the row")

    # L8 the ceiling state names the p90 reading rather than inventing a cause
    _chk(published_ceiling_state(9.3e6, 6.9e6, 9.12394e6)
         == "PUBLISHED_CEILING_SURVIVES_THE_MIN_RULER", "L8a survives")
    _chk(published_ceiling_state(6.9e6, 6.9e6, 9.12394e6)
         == "PUBLISHED_CEILING_IS_A_P90_READING", "L8b p90 reading named")
    _chk(published_ceiling_state(6.9e6, None, 9.12394e6)
         == "PUBLISHED_CEILING_IS_NOT_A_P90_READING_EITHER", "L8b2 no untargeted reading")
    _chk(toll_state(-1.0, 1.5) == "TOLL_UNDER_THE_CARD_LINE", "L8c toll inside line")
    _chk(toll_state(-2.0, 1.5) == "TOLL_OVER_THE_CARD_LINE", "L8d toll outside line")

    # L9 a line that some k crosses and others do not is a reading about the
    # coefficient, not a verdict on the book
    _chk(line_straddled_by_k([-0.77, -1.53, -3.04], 1.5), "L9a straddle detected")
    _chk(not line_straddled_by_k([-0.2, -0.3], 1.5), "L9b all inside is no straddle")
    _chk(not line_straddled_by_k([-2.0, -3.0], 1.5), "L9c all outside is no straddle")
    _chk(not line_straddled_by_k([-0.2, None], 1.5), "L9d one reading cannot straddle")

    print("selftest %d/%d PASS" % (checks - len(fails), checks))
    for f in fails:
        print("FAIL:", f)
    return 0 if not fails else 1


# ------------------------------------------------------------------ run
def run():
    p = build()
    with open(RESULT, "w", encoding="utf-8") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
    with open(MD, "w", encoding="utf-8") as fh:
        fh.write(render_md(p))
    print(json.dumps({"verdict": p["verdict"],
                      "capacity_state": p["capacity_state"],
                      "toll": p["toll"],
                      "cap": p["capacity"]["caps"],
                      "at_capital": p["capacity"]["at_capital"],
                      "join_card": p["join_card"]["ok"],
                      "join_ruler": p["join_ruler"]["ok"],
                      "elapsed": p["elapsed_sec"]}, ensure_ascii=False, indent=1))
    for s in p["sentences"]:
        print(s)
    print("saved", RESULT)
    return 0


def render_from_file():
    p = _read_json(RESULT)
    if not isinstance(p, dict):
        print("no face at %s -- run it first" % RESULT)
        return 2
    with open(MD, "w", encoding="utf-8") as fh:
        fh.write(render_md(p))
    print("saved", MD)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "render", "selftest", "--selftest"))
    ap.add_argument("--selftest", action="store_true", help="offline self-test")
    a = ap.parse_args(argv)
    if a.selftest or a.cmd in ("selftest", "--selftest"):
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "render":
        return render_from_file()
    return run()


if __name__ == "__main__":
    sys.exit(main())
