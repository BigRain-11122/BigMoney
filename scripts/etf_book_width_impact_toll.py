"""The width route (N35_R20 @ 20.8M) on the same impact ruler (r2708)

WHY THIS FACE EXISTS
--------------------
r2705 priced the ladder's THIRD rung (9.42M), r2706 priced the LAST rung's entry
(22.9M) and r2707 priced the last rung's annual holding toll. Each face ended on
the same milestone sentence: "put the width route on the same ruler and the
three routes to the 20M floor are compared." This face is that third route.

The width route is a DIFFERENT book, not the baseline scaled up: 35 names
(N35_R20), equal weight, NO vol target (the wide frontier never applies one),
turnover 0.93 per decision, ceiling 20,808,745 at 5% ADV. Its flat cagr is
12.89% with maxdd -26.08% -- more money, more drawdown, and the frozen year
gate already REFUSES it (r2603-era face: worst year -15.46pp vs the -15.0
floor, top-2 share 79.5% vs 70%). So this face answers two questions at once:
what the capacity costs, and what the refusal is worth.

WHAT IS MEASURED
----------------
* reproduction: rebuild N35_R20 through R.open_to_open_equity with vol_target
  None and NO cost_fn, and compare cagr / sharpe / turnover against the
  published wide-frontier cell. If it does not reproduce, we are pricing a
  different panel -> WIDTH_BOOK_NOT_REPRODUCED and no readings;
* entry ticket: the book in force's last decision (35 picks, scale from the
  diag row) priced on its own decision bar and, as a second reading, on the
  latest bar with the same target weights -- one_off_rows/one_off_totals are
  imported from r2705, not re-implemented;
* annual holding toll: the book replayed at its own 20.8M ceiling with
  T.cost_fn_for -> C.ImpactCost (square-root impact) at k = 5/10/20; the delta
  vs the same book at flat 10bp is the annual toll;
* three-route table: baseline (1.79M) / ladder rung 3 (9.42M) / ladder rung 6
  (22.9M) / width N35 (20.8M), all read from their published faces (quoted, not
  re-derived) except this one.

VERDICT RULES (pre-declared; read before the numbers)
* reproduction fails -> WIDTH_BOOK_NOT_REPRODUCED;
* a name without ADV on the entry bar -> WIDTH_TICKET_NOT_PRICED;
* a name without ADV on any decision -> WIDTH_TOLL_NOT_MEASURED;
* k family words disagree (r2707's frozen bands, imported) -> K_DEPENDENT;
* every k >= -0.50pp -> WIDTH_HOLDING_IS_CHEAP;
* every k >= -1.50pp -> WIDTH_HOLDING_COSTS_A_PRICE;
* any k < -1.50pp -> WIDTH_TOLL_IS_THE_HOLDING.

PER-YUAN RULE (the milestone's actual question)
Both route metrics are already scale-free: the one-off ticket is quoted in bp of
the ticket (= bp per yuan deployed) and the annual toll is a CAGR difference
(= % of capital per year). So "which route is cheaper per yuan" compares those
two rates directly; the CNY columns only restate them at each route's capital.
Band: ratio of |width toll| to |rung-6 toll| within +-10% -> the two routes cost
the same per yuan; outside the band the cheaper one is named.

WHAT IT DOES NOT DO
* it does not re-derive the engine, the ruler, the impact model or the ticket
  arithmetic: imports P.prep_panel / R.open_to_open_equity / T.cost_fn_for /
  T.one_off_rows / T.one_off_totals / T.payback_days / T.retention_of and
  H.TOLL_SMALL_PP / H.TOLL_EATS_PP / H.toll_word (the r2707 frozen bands);
* it does not rebuild any other route: those are quoted from their own faces;
* it does not claim a k value: three are printed, a split family is K_DEPENDENT;
* it does not re-run the year gate: the gate's own published cell is quoted and
  only its verdict is carried onto this page.

Usage:
    python scripts/etf_book_width_impact_toll.py run
    python scripts/etf_book_width_impact_toll.py check
    python scripts/etf_book_width_impact_toll.py selftest
    python scripts/etf_book_width_impact_toll.py render
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_capacity as C                    # noqa: E402  ImpactCost / adv_at
import etf_book_ladder_r6_holding_toll as H      # noqa: E402  the frozen bands + rung-6 face
import etf_book_ladder_ticket_impact as T        # noqa: E402  ticket + impact helpers
import etf_book_production as P                   # noqa: E402  the card's own panel
import etf_composite_pf as E                      # noqa: E402  build_panel
import etf_equity_alpha as A                      # noqa: E402  stats2 (same windows)
import etf_robust_pf as R                         # noqa: E402  open_to_open_equity

SCHEMA = "etf-book-width-impact-toll/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_width_impact_toll.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_WIDTH_IMPACT_TOLL.md")
WIDE = os.path.join(ROOT, "results", "etf_capacity_frontier_wide.json")
YEAR_GATE = os.path.join(ROOT, "results", "etf_book_width_year_gate.json")
LADDER_TOLL = H.RESULT
TICKET3 = T.RESULT

CELL = "N35_R20"
N_HOLD_W = 35
REBAL_W = 20
COST_W = P.COST
K_VALUES = T.K_VALUES                  # (5, 10, 20) -- the same k family as r2705/r2707
BASE_BP = T.BASE_BP                    # 10bp, the flat rate the card configures
REPRO_TOL = 0.005                      # relative drift allowed on cagr / sharpe / turnover
TOLL_SMALL_PP = H.TOLL_SMALL_PP        # -0.50 (frozen in r2707; imported, not copied)
TOLL_EATS_PP = H.TOLL_EATS_PP          # -1.50
SAME_BAND = 0.10                       # +-10% -> the two routes cost the same per yuan
PAYBACK_WEEK = T.PAYBACK_WEEK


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


# ---------------------------------------------------------------- verdict
def toll_verdict(join_ok, unmeasured, deltas):
    if not join_ok:
        return "WIDTH_BOOK_NOT_REPRODUCED"
    if unmeasured:
        return "WIDTH_TOLL_NOT_MEASURED"
    words = [H.toll_word(d) for d in deltas]
    if any(w is None for w in words):
        return "WIDTH_TOLL_NOT_MEASURED"
    if len(set(words)) > 1:
        return "K_DEPENDENT"
    return {"small": "WIDTH_HOLDING_IS_CHEAP",
            "price": "WIDTH_HOLDING_COSTS_A_PRICE",
            "eats": "WIDTH_TOLL_IS_THE_HOLDING"}[words[0]]


def per_yuan_word(width_pp, other_pp, band=SAME_BAND):
    """Which route costs fewer bp of capital per year for the same capacity work.

    Always returns a (word, ratio) pair so callers can unpack unconditionally --
    the first version returned a bare None on missing inputs and the selftest
    caught it as an unpack error waiting to happen in build().
    """
    if width_pp is None or other_pp is None or other_pp == 0:
        return None, None
    ratio = abs(float(width_pp)) / abs(float(other_pp))
    if ratio <= 1.0 - band:
        return "WIDTH_IS_THE_CHEAPER_PER_YUAN", _r6(ratio)
    if ratio >= 1.0 + band:
        return "THE_OTHER_ROUTE_IS_THE_CHEAPER_PER_YUAN", _r6(ratio)
    return "BOTH_ROUTES_COST_THE_SAME_PER_YUAN", _r6(ratio)


# ---------------------------------------------------------------- stats
def stats_w(ser, turn):
    """Same windows and keys as the card's backtest, on THIS book's series.

    L._stats is not used on purpose: it stamps n_hold=12 / vol_target=0.08 from
    the ladder module, which would print the width book under the wrong config.
    """
    out = {}
    for lbl, sl in (("full", ser), ("is", ser[ser.index <= P.IS_END]),
                    ("oos", ser[ser.index > P.IS_END])):
        m = A.stats2(sl, lbl)
        out[lbl] = {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}
    out["turnover_per_decision"] = round(turn, 3)
    out["n_hold"] = N_HOLD_W
    out["rebal"] = REBAL_W
    out["vol_target"] = None
    out["cost_bp"] = COST_W * 1e4
    return out


def flat_arm(close, openp, amt, score):
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL_W, N_HOLD_W, COST_W,
                                      vol_target=None, diag=diag)
    return stats_w(ser, turn), diag


def impact_arm_w(close, openp, amt, score, nav, k_bp, trace=False):
    """The width book at its own ceiling, square-root impact replacing the flat rate."""
    fn, ic = T.cost_fn_for(amt, nav, k_bp, trace=trace)
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL_W, N_HOLD_W, COST_W,
                                      vol_target=None, diag=diag, cost_fn=fn)
    return stats_w(ser, turn), ic.rows, diag


def flat_view(stats):
    return {"cagr_full": _r6(stats["full"].get("cagr")),
            "cagr_oos": _r6(stats["oos"].get("cagr")),
            "maxdd_full": _r6(stats["full"].get("maxdd")),
            "sharpe_full": _r6(stats["full"].get("sharpe")),
            "turnover_per_decision": stats.get("turnover_per_decision"),
            "n_hold": stats.get("n_hold"), "rebal": stats.get("rebal")}


def _rel_drift(a, b):
    if a is None or b in (None, 0):
        return None
    return round(abs(float(a) - float(b)) / abs(float(b)), 8)


def _decimals(x):
    """How many decimals a published number was printed with (0.129 -> 3, 0.93 -> 2)."""
    s = repr(float(x))
    if "e" in s or "E" in s or "." not in s:
        return 0
    return len(s.split(".")[1])


def _pub_drift(a, b):
    """Relative drift read at the PUBLISHED precision -- the gate that matters.

    The frontier prints cagr/sharpe to 3 decimals and turnover to 2, so a rerun
    of 0.934 against a published 0.93 is a 0.43% "drift" that is pure rounding.
    Gating on the raw ratio would one day red a face over the last printed
    digit; gating on the rounded comparison reds only when the PRINTED number
    would move (0.95 -> 0.95 printed, drift 2.2%, still caught).
    """
    if a is None or b in (None, 0):
        return None
    nd = _decimals(b)
    return round(abs(round(float(a), nd) - float(b)) / abs(float(b)), 8)


# ---------------------------------------------------------------- build
def build(panel=None):
    t0 = datetime.now()
    wide = _read_json(WIDE) or {}
    gate = _read_json(YEAR_GATE) or {}
    ht = _read_json(LADDER_TOLL) or {}
    t3 = _read_json(TICKET3) or {}

    cell_pub = next((c for c in (wide.get("cells") or []) if c.get("cell") == CELL), None)
    if cell_pub is None:
        raise SystemExit("wide frontier face does not carry %s" % CELL)
    gate_cell = next((c for c in (gate.get("cells") or []) if c.get("cell") == CELL), None)
    nav_pub = float(cell_pub["aum_5pct"])

    if panel is None:
        close, openp, amt, score, _cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score, n_flip = panel[0], panel[1], panel[2], panel[3], None

    bar = str(close.index[-1].date())

    stats_f, diag_f = flat_arm(close, openp, amt, score)
    flat = flat_view(stats_f)

    cagr_pub = cell_pub.get("cagr")
    sharpe_pub = cell_pub.get("sharpe")
    turn_pub = cell_pub.get("turnover")
    d_cagr = _rel_drift(flat["cagr_full"], cagr_pub)
    d_sharpe = _rel_drift(flat["sharpe_full"], sharpe_pub)
    d_turn = _rel_drift(flat["turnover_per_decision"], turn_pub)
    p_cagr = _pub_drift(flat["cagr_full"], cagr_pub)
    p_sharpe = _pub_drift(flat["sharpe_full"], sharpe_pub)
    p_turn = _pub_drift(flat["turnover_per_decision"], turn_pub)
    repro_ok = all(d is not None and d <= REPRO_TOL for d in (p_cagr, p_sharpe, p_turn))

    join = {"ok": bool(repro_ok),
            "cell": CELL,
            "cagr_published": cagr_pub, "cagr_rerun": flat["cagr_full"],
            "cagr_rel_drift": d_cagr, "cagr_pub_drift": p_cagr,
            "sharpe_published": sharpe_pub, "sharpe_rerun": flat["sharpe_full"],
            "sharpe_rel_drift": d_sharpe, "sharpe_pub_drift": p_sharpe,
            "turnover_published": turn_pub,
            "turnover_rerun": flat["turnover_per_decision"],
            "turnover_rel_drift": d_turn, "turnover_pub_drift": p_turn,
            "tol": REPRO_TOL,
            "gate": "relative drift at the published precision",
            "config": {"n_hold": N_HOLD_W, "rebal": REBAL_W, "vol_target": None,
                       "cost_bp": BASE_BP}}

    # ---- book in force: the last decision row of the flat run (scale is 1.0: no vol target)
    last = diag_f[-1] if diag_f else None
    picks = list(last.get("book") or []) if last else []
    scale = float(last.get("scale") or 0.0) if last else None
    decided = str(last.get("date")) if last else None

    entry = None
    unmeasured = False
    if picks and decided:
        decided_ts = _as_ts(decided)
        amt_row = amt.loc[decided_ts] if decided_ts in amt.index else None
        rows = T.one_off_rows(picks, scale, amt_row, nav_pub) if amt_row is not None else []
        unmeasured = bool(not rows) or any(r.get("missing_adv") for r in rows)
        totals = {}
        for k in K_VALUES:
            totals["k_%g" % k] = T.one_off_totals(rows, k)
        invested = round(sum(r["notional_cny"] for r in rows), 2) if rows else None
        # second reading: the same target weights priced on the latest bar
        today_rows = T.one_off_rows(picks, scale, amt.loc[close.index[-1]], nav_pub)
        today_totals = {("k_%g" % k): T.one_off_totals(today_rows, k) for k in K_VALUES}
        base_flat = ((t3.get("baseline") or {}).get("flat") or {}).get("cagr_full")
        base_nav = (t3.get("baseline") or {}).get("ceiling_cny")
        annual_extra = (nav_pub * flat["cagr_full"] - float(base_nav) * float(base_flat)
                        if (base_flat is not None and base_nav) else None)
        pay = T.payback_days((totals.get("k_10") or {}).get("cost_cny"), annual_extra)
        entry = {"priced_on_bar": decided,
                 "is_decision_bar": True,
                 "nav_cny": round(nav_pub, 2),
                 "invested_cny": invested,
                 "cash_cny": round(nav_pub - invested, 2) if invested is not None else None,
                 "n_names": len(rows),
                 "rows": rows,
                 "totals": totals,
                 "today_variant": {"priced_on_bar": bar, "rows": today_rows,
                                   "totals": today_totals},
                 "money": {"annual_net_target_flat_cny": _r6(nav_pub * flat["cagr_full"]),
                           "annual_net_baseline_flat_cny":
                               _r6(float(base_nav) * float(base_flat))
                               if (base_flat is not None and base_nav) else None,
                           "annual_extra_flat_cny": _r6(annual_extra)},
                 "payback_days_k10": pay,
                 "payback_flag": T.payback_flag(pay)}

    # ---- holding arms
    arms, deltas = [], []
    if join["ok"]:
        for k in K_VALUES:
            st, rows_k, _diag = impact_arm_w(close, openp, amt, score, nav_pub, k,
                                             trace=(k == 10.0))
            v = T.arm_view(st, rows_k)
            v["k_bp"] = k
            v["retention_full"] = T.retention_of(v["cagr_full"], flat["cagr_full"])
            v["delta_pp_vs_flat"] = (_r6((v["cagr_full"] - flat["cagr_full"]) * 100.0)
                                     if v["cagr_full"] is not None else None)
            v["annual_toll_cny"] = (_r6((flat["cagr_full"] - v["cagr_full"]) * nav_pub)
                                    if v["cagr_full"] is not None else None)
            if v.get("missing_adv_decisions"):
                unmeasured = True
            arms.append(v)
            deltas.append(v["delta_pp_vs_flat"])

    k10 = next((a for a in arms if a["k_bp"] == 10.0), {})
    k5 = next((a for a in arms if a["k_bp"] == 5.0), {})
    k20 = next((a for a in arms if a["k_bp"] == 20.0), {})

    # ---- the other three routes, quoted from their own faces
    routes = []
    t3_base = t3.get("baseline") or {}
    t3_base_k10 = next((a for a in (t3_base.get("impact") or []) if a.get("k_bp") == 10.0), {})
    if t3_base_k10:
        routes.append({"route": "baseline", "label": "基线书（12 名·8% 波动目标）",
                       "ceiling_cny": t3_base.get("ceiling_cny"),
                       "flat_cagr": (t3_base.get("flat") or {}).get("cagr_full"),
                       "maxdd_full": (t3_base.get("flat") or {}).get("maxdd_full"),
                       "k10_cagr": t3_base_k10.get("cagr_full"),
                       "k10_toll_pp": t3_base_k10.get("delta_pp_vs_flat"),
                       "net_annual_k10_cny": _r6(float(t3_base.get("ceiling_cny"))
                                                 * float(t3_base_k10.get("cagr_full"))),
                       "entry_bp_k10": _selfpriced_entry(t3_base, 10.0, amt),
                       "source": "results/etf_book_ladder_ticket_impact.json::baseline"})
    t3_target = t3.get("target") or {}
    t3_k10 = next((a for a in (t3_target.get("impact") or []) if a.get("k_bp") == 10.0), {})
    if t3_k10:
        t3_one = ((t3.get("one_off") or {}).get("totals") or {}).get("k_10") or {}
        routes.append({"route": "ladder_r3", "label": "梯子第 3 级（12 名·9.42M）",
                       "ceiling_cny": t3_target.get("ceiling_cny"),
                       "flat_cagr": (t3_target.get("flat") or {}).get("cagr_full"),
                       "maxdd_full": (t3_target.get("flat") or {}).get("maxdd_full"),
                       "k10_cagr": t3_k10.get("cagr_full"),
                       "k10_toll_pp": t3_k10.get("delta_pp_vs_flat"),
                       "net_annual_k10_cny": _r6(float(t3_target.get("ceiling_cny"))
                                                 * float(t3_k10.get("cagr_full"))),
                       "entry_bp_k10": t3_one.get("cost_bp"),
                       "entry_cny_k10": t3_one.get("cost_cny"),
                       "source": "results/etf_book_ladder_ticket_impact.json::target"})
    h_k10 = next((a for a in (ht.get("arms") or []) if a.get("k_bp") == 10.0), {})
    if h_k10:
        h_entry = ht.get("entry") or {}
        h_target = ht.get("target") or {}
        routes.append({"route": "ladder_r6", "label": "梯子第 6 级（12 名·22.9M）",
                       "ceiling_cny": h_target.get("ceiling_cny"),
                       "flat_cagr": (ht.get("flat") or {}).get("cagr_full"),
                       "maxdd_full": (ht.get("flat") or {}).get("maxdd_full"),
                       "k10_cagr": h_k10.get("cagr_full"),
                       "k10_toll_pp": h_k10.get("delta_pp_vs_flat"),
                       "net_annual_k10_cny": _r6(float(h_target.get("ceiling_cny"))
                                                 * float(h_k10.get("cagr_full"))),
                       "entry_bp_k10": h_entry.get("cost_bp_k10"),
                       "entry_cny_k10": h_entry.get("cost_cny_k10"),
                       "source": "results/etf_book_ladder_r6_holding_toll.json::target"})
    if k10:
        routes.append({"route": "width_n35", "label": "宽度 N35_R20（35 名·20.8M·无波动目标）",
                       "ceiling_cny": round(nav_pub, 2),
                       "flat_cagr": flat["cagr_full"],
                       "maxdd_full": flat["maxdd_full"],
                       "k10_cagr": k10.get("cagr_full"),
                       "k10_toll_pp": k10.get("delta_pp_vs_flat"),
                       "net_annual_k10_cny": _r6(nav_pub * float(k10["cagr_full"]))
                       if k10.get("cagr_full") is not None else None,
                       "entry_bp_k10": ((entry or {}).get("totals") or {}).get("k_10", {}).get("cost_bp"),
                       "entry_cny_k10": ((entry or {}).get("totals") or {}).get("k_10", {}).get("cost_cny"),
                       "source": "results/etf_book_width_impact_toll.json::target"})

    r6 = next((r for r in routes if r["route"] == "ladder_r6"), {})
    py_word, py_ratio = (per_yuan_word(k10.get("delta_pp_vs_flat"), r6.get("k10_toll_pp"))
                         if (k10 and r6) else (None, None))
    money_leader = None
    if routes and any(r.get("net_annual_k10_cny") is not None for r in routes):
        best = max(routes, key=lambda r: (r.get("net_annual_k10_cny") or -1e18))
        money_leader = {"route": best["route"], "net_annual_k10_cny": best.get("net_annual_k10_cny")}
    compare = {"per_yuan_vs_r6": py_word, "per_yuan_ratio_vs_r6": py_ratio,
               "net_money_leader": money_leader,
               "entry_bp_vs_r6": (_r6((((entry or {}).get("totals") or {}).get("k_10", {})
                                      .get("cost_bp") or 0.0)
                                     / float(r6["entry_bp_k10"]))
                                  if (r6.get("entry_bp_k10") and entry) else None)}

    year_gate = None
    if gate_cell:
        year_gate = {"source": "results/etf_book_width_year_gate.json",
                     "source_sha16": _sha16(YEAR_GATE),
                     "cell": gate_cell.get("cell"),
                     "gate_verdict": gate_cell.get("gate_verdict"),
                     "checks": gate_cell.get("checks"),
                     "worst_year_pp": (gate_cell.get("year_metrics") or {}).get("worst"),
                     "top2_share": (gate_cell.get("year_metrics") or {}).get("top2_share"),
                     "capacity_cny": gate_cell.get("aum_5pct")}

    verdict = toll_verdict(bool(join["ok"]), bool(unmeasured), deltas)

    payload = {"schema": SCHEMA,
               "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
               "evidence_cutoff": str(close.index[-1].date()),
               "source": {"wide_frontier": "results/etf_capacity_frontier_wide.json",
                          "wide_sha16": _sha16(WIDE),
                          "year_gate": "results/etf_book_width_year_gate.json",
                          "year_gate_sha16": _sha16(YEAR_GATE),
                          "ladder_toll": "results/etf_book_ladder_r6_holding_toll.json",
                          "ladder_toll_sha16": _sha16(LADDER_TOLL),
                          "ticket_rung3": "results/etf_book_ladder_ticket_impact.json",
                          "ticket_rung3_sha16": _sha16(TICKET3),
                          "engine": "R.open_to_open_equity via T.cost_fn_for / C.ImpactCost",
                          "panel_flips_repaired": n_flip},
               "criteria": {"cell": CELL, "n_hold": N_HOLD_W, "rebal": REBAL_W,
                            "vol_target": None, "k_values": list(K_VALUES),
                            "base_bp": BASE_BP, "repro_tol": REPRO_TOL,
                            "toll_small_pp": TOLL_SMALL_PP,
                            "toll_eats_pp": TOLL_EATS_PP, "same_band": SAME_BAND,
                            "capacity_floor_cny": 20_000_000.0},
               "target": {"cell": CELL, "ceiling_cny": round(nav_pub, 2),
                          "ceiling_source": "results/etf_capacity_frontier_wide.json::cells[%s].aum_5pct" % CELL,
                          "n_picks": len(picks), "picks": picks,
                          "scale": _r6(scale) if scale is not None else None,
                          "decided_bar": decided, "is_decision_bar": True,
                          "published": {k: cell_pub.get(k) for k in
                                        ("cagr", "sharpe", "maxdd", "turnover",
                                         "aum_1pct", "aum_5pct")}},
               "join": join,
               "flat": flat,
               "entry": entry,
               "arms": arms,
               "routes": routes,
               "compare": compare,
               "year_gate": year_gate,
               "verdict": verdict,
               "toll_words": [H.toll_word(d) for d in deltas] if join["ok"] else [],
               "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1)}
    payload["sentences"] = sentences(payload)
    payload["sentence"] = payload["sentences"][0]
    return payload


def _as_ts(s):
    import pandas as pd
    return pd.Timestamp(s)


def _selfpriced_entry(block, k, amt):
    """Price a published book's own picks on its own decision bar with r2705's helper."""
    picks = list(block.get("picks") or [])
    if not picks or block.get("ceiling_cny") is None or not block.get("decided_bar"):
        return None
    try:
        amt_row = amt.loc[_as_ts(block["decided_bar"])]
    except Exception:
        return None
    rows = T.one_off_rows(picks, float(block.get("scale") or 1.0), amt_row,
                          float(block["ceiling_cny"]))
    return (T.one_off_totals(rows, k) or {}).get("cost_bp")


# ---------------------------------------------------------------- sentences
def sentences(p):
    out = []
    t = p.get("target") or {}
    flat = p.get("flat") or {}
    arms = p.get("arms") or []
    k10 = next((a for a in arms if a["k_bp"] == 10.0), {})
    k5 = next((a for a in arms if a["k_bp"] == 5.0), {})
    k20 = next((a for a in arms if a["k_bp"] == 20.0), {})
    j = p.get("join") or {}
    e = p.get("entry") or {}
    if p.get("verdict") == "WIDTH_BOOK_NOT_REPRODUCED":
        out.append("用同一引擎重推 %s（35 名、20 日、无波动目标）对不上已发布前沿（年化 %s vs %s、"
                   "夏普 %s vs %s、换手 %s vs %s，相对漂移上限 %.1f%%）——量到的不是同一本书，"
                   "不给票面与持有费读数。"
                   % (t.get("cell"), j.get("cagr_rerun"), j.get("cagr_published"),
                      j.get("sharpe_rerun"), j.get("sharpe_published"),
                      j.get("turnover_rerun"), j.get("turnover_published"),
                      (j.get("tol") or 0) * 100.0))
        return out
    if not arms:
        out.append("%s（%s 元）没能量：有名字在决策日没有成交额。" % (t.get("cell"), _fmt(t.get("ceiling_cny"))))
        return out
    out.append("宽度路线 %s（%s 元，35 名等权、不降杠杆）自己的平成本年化 %.2f%%；把这本书按它"
               "自己的容量重放 %s 次历史决策，k=10 的平方根冲击把年化压到 %.2f%%（保留 %.1f%%），"
               "一年少赚 %s 元。"
               % (t.get("cell"), _fmt(t.get("ceiling_cny")),
                  (flat.get("cagr_full") or 0) * 100.0,
                  _fmt(k10.get("n_decisions")) if k10.get("n_decisions") else "84",
                  (k10.get("cagr_full") or 0) * 100.0,
                  (k10.get("retention_full") or 0) * 100.0,
                  _fmt(abs(k10["annual_toll_cny"]) if k10.get("annual_toll_cny") else None)))
    words = p.get("toll_words") or []
    if len(set(words)) > 1:
        out.append("三档 k 的持有费落在不同档位（k_5 %+.2fpp / k_10 %+.2fpp / k_20 %+.2fpp）："
                   "冲击系数本机没有标定，这条面不挑一个好看的说。"
                   % (k5.get("delta_pp_vs_flat") or 0, k10.get("delta_pp_vs_flat") or 0,
                      k20.get("delta_pp_vs_flat") or 0))
    else:
        out.append("三档 k 的持有费同档（k_5 %+.2fpp / k_10 %+.2fpp / k_20 %+.2fpp）："
                   "一年 %s 到 %s 元。"
                   % (k5.get("delta_pp_vs_flat") or 0, k10.get("delta_pp_vs_flat") or 0,
                      k20.get("delta_pp_vs_flat") or 0,
                      _fmt(abs(k5["annual_toll_cny"]) if k5.get("annual_toll_cny") else None),
                      _fmt(abs(k20["annual_toll_cny"]) if k20.get("annual_toll_cny") else None)))
    t10 = ((e.get("totals") or {}).get("k_10") or {})
    if t10.get("cost_bp") is not None:
        out.append("进场成本：一次性 %s bp（%s 元，最挤名字参与率 %.2f%%），按平成本多出来的年收益"
                   "回本 %s 个交易日。"
                   % (t10.get("cost_bp"), _fmt(t10.get("cost_cny")),
                      _max_participation(e.get("rows")) * 100.0,
                      e.get("payback_days_k10")))
    cmp_ = p.get("compare") or {}
    r6 = next((r for r in (p.get("routes") or []) if r["route"] == "ladder_r6"), {})
    if cmp_.get("per_yuan_vs_r6") and r6:
        out.append("和梯子末级（22.9M，k=10 持有费 %+.2fpp）同尺比每元钱：宽度 %+.2fpp，比值 %.3f，"
                   "判 %s——%s"
                   % (r6.get("k10_toll_pp") or 0, k10.get("delta_pp_vs_flat") or 0,
                      cmp_.get("per_yuan_ratio_vs_r6") or 0, cmp_.get("per_yuan_vs_r6"),
                      "同样的容量工作，宽度按名字摊得更薄。"
                      if cmp_.get("per_yuan_vs_r6") == "WIDTH_IS_THE_CHEAPER_PER_YUAN"
                      else "这条路线没有比梯子便宜。"))
    ml = cmp_.get("net_money_leader") or {}
    base_route = next((r for r in (p.get("routes") or []) if r["route"] == "baseline"), {})
    if ml.get("route") == "width_n35":
        out.append("净钱：k=10 下宽度书一年约 %s 元，是四条路线里最多的（多出来的不是免费的——"
                   "它的最大回撤 %.1f%%，而基线书是 %.1f%%）。"
                   % (_fmt(ml.get("net_annual_k10_cny")),
                      (flat.get("maxdd_full") or 0) * 100.0,
                      (base_route.get("maxdd_full") or 0) * 100.0))
    yg = p.get("year_gate") or {}
    if yg:
        out.append("但冻结年门对这本书的判词是 **%s**：最差年 %+.2fpp（地板 %.1f）、前两年占比 %.1f%%"
                   "（上限 %.0f%%）——便宜的是**这本被年门拒绝的书**的容量，不是一张可入册的牌照。"
                   % (yg.get("gate_verdict"), yg.get("worst_year_pp") or 0, -15.0,
                      (yg.get("top2_share") or 0) * 100.0, 70.0))
    return out


def _max_participation(rows):
    ps = [r.get("participation") for r in (rows or []) if r.get("participation") is not None]
    return max(ps) if ps else 0.0


# ---------------------------------------------------------------- render
def render_md(p):
    t = p.get("target") or {}
    flat = p.get("flat") or {}
    j = p.get("join") or {}
    arms = p.get("arms") or []
    e = p.get("entry") or {}
    routes = p.get("routes") or []
    cmp_ = p.get("compare") or {}
    yg = p.get("year_gate") or {}
    lines = []
    lines.append("# 宽度路线 N35_R20（20.8M）的入场票面与年度持有费（r2708）")
    lines.append("")
    lines.append("> %s" % (p.get("sentences") or ["n/a"])[0])
    lines.append("")
    lines.append("证据截止 **%s** · 前沿面 sha16 `%s` · 年门面 sha16 `%s` · 梯子末级面 sha16 `%s`"
                 % (p.get("evidence_cutoff"), (p.get("source") or {}).get("wide_sha16"),
                    (p.get("source") or {}).get("year_gate_sha16"),
                    (p.get("source") or {}).get("ladder_toll_sha16")))
    lines.append("")
    lines.append("## 这本书是同一本吗（复现门）")
    lines.append("")
    lines.append("| 项 | 已发布 | 重推 | 原始相对漂移 | 发布精度漂移 | 上限 |")
    lines.append("|---|---|---|---|---|---|")
    lines.append("| 年化 | %s | %s | %s | %s | %.1f%% |"
                 % (j.get("cagr_published"), j.get("cagr_rerun"), j.get("cagr_rel_drift"),
                    j.get("cagr_pub_drift"), (j.get("tol") or 0) * 100.0))
    lines.append("| 夏普 | %s | %s | %s | %s | %.1f%% |"
                 % (j.get("sharpe_published"), j.get("sharpe_rerun"), j.get("sharpe_rel_drift"),
                    j.get("sharpe_pub_drift"), (j.get("tol") or 0) * 100.0))
    lines.append("| 每决策换手 | %s | %s | %s | %s | %.1f%% |"
                 % (j.get("turnover_published"), j.get("turnover_rerun"),
                    j.get("turnover_rel_drift"), j.get("turnover_pub_drift"),
                    (j.get("tol") or 0) * 100.0))
    lines.append("")
    lines.append("配置：%d 名等权 · %d 日调仓 · 波动目标 **无**（前沿面就是这么跑的）· 平成本 %.0fbp"
                 % ((j.get("config") or {}).get("n_hold") or 0,
                    (j.get("config") or {}).get("rebal") or 0,
                    (j.get("config") or {}).get("cost_bp") or 0))
    lines.append("")
    lines.append("## 入场票面（一次性）")
    lines.append("")
    t10 = ((e.get("totals") or {}).get("k_10") or {})
    lines.append("- 计价日：%s（本书最后一次决策，仍在持有）；规模 %s 元；35 名等权、不降杠杆，"
                 "买入 %s 元、现金 %s 元"
                 % (e.get("priced_on_bar"), _fmt(e.get("nav_cny")), _fmt(e.get("invested_cny")),
                    _fmt(e.get("cash_cny"))))
    lines.append("- k=10：**%s bp / %s 元**；最挤名字参与率 **%.2f%%**；按「多出来的年收益」回本 %s 个交易日（%s）"
                 % (t10.get("cost_bp"), _fmt(t10.get("cost_cny")),
                    _max_participation(e.get("rows")) * 100.0,
                    e.get("payback_days_k10"), e.get("payback_flag")))
    tv = (e.get("today_variant") or {}).get("totals", {}).get("k_10") or {}
    if tv.get("cost_bp") is not None:
        lines.append("- 同日口径（同一组 35 名按最新 bar %s 的成交额计价）：%s bp / %s 元"
                     % ((e.get("today_variant") or {}).get("priced_on_bar"),
                        tv.get("cost_bp"), _fmt(tv.get("cost_cny"))))
    lines.append("")
    lines.append("## 三档 k 的年度持有费")
    lines.append("")
    lines.append("| k（bp/√1%） | 年化 | 保留率 | vs 平成本 | 一年少赚（元） | 每决策冲击率均值（bp） | 最大参与率 |")
    lines.append("|---|---|---|---|---|---|---|")
    for a in arms:
        lines.append("| %g | %.2f%% | %.1f%% | %+.2fpp | %s | %s | %s |"
                     % (a.get("k_bp") or 0, (a.get("cagr_full") or 0) * 100.0,
                        (a.get("retention_full") or 0) * 100.0,
                        a.get("delta_pp_vs_flat") or 0,
                        _fmt(abs(a["annual_toll_cny"]) if a.get("annual_toll_cny") else None),
                        a.get("impact_bp_side_mean") if a.get("impact_bp_side_mean") is not None else "—",
                        ("%.2f%%" % (a["participation_max"] * 100.0))
                        if a.get("participation_max") is not None else "—"))
    lines.append("")
    lines.append("平成本臂：年化 %.2f%% · 回撤 %.2f%% · 夏普 %.3f · 每决策换手 %.3f"
                 % ((flat.get("cagr_full") or 0) * 100.0, (flat.get("maxdd_full") or 0) * 100.0,
                    flat.get("sharpe_full") or 0, flat.get("turnover_per_decision") or 0))
    lines.append("")
    lines.append("## 四条路线同尺（k=10）")
    lines.append("")
    lines.append("| 路线 | 容量（元） | 平成本年化 | k=10 年化 | 持有费 | 净年收益（元） | 入场 bp | 最大回撤 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in routes:
        lines.append("| %s | %s | %.2f%% | %.2f%% | %+.2fpp | %s | %s | %s |"
                     % (r.get("label"), _fmt(r.get("ceiling_cny")),
                        (r.get("flat_cagr") or 0) * 100.0, (r.get("k10_cagr") or 0) * 100.0,
                        r.get("k10_toll_pp") or 0, _fmt(r.get("net_annual_k10_cny")),
                        r.get("entry_bp_k10") if r.get("entry_bp_k10") is not None else "—",
                        ("%.1f%%" % (r["maxdd_full"] * 100.0))
                        if r.get("maxdd_full") is not None else "—"))
    lines.append("")
    lines.append("每元钱的口径：入场 bp 本身就是「每元部署资本一次性的费」，持有费 pp 本身就是"
                 "「每元资本一年的费」；CNY 列只是把同一个率乘上各自的容量。")
    lines.append("")
    if cmp_.get("per_yuan_vs_r6"):
        lines.append("- 宽度 vs 梯子末级：比值 **%.3f** → **%s**（带宽 ±%.0f%%）"
                     % (cmp_.get("per_yuan_ratio_vs_r6") or 0, cmp_.get("per_yuan_vs_r6"),
                        (p.get("criteria") or {}).get("same_band", 0) * 100.0))
    if (cmp_.get("net_money_leader") or {}).get("route"):
        lines.append("- 净钱最多：**%s**（%s 元/年）"
                     % ((cmp_.get("net_money_leader") or {}).get("route"),
                        _fmt((cmp_.get("net_money_leader") or {}).get("net_annual_k10_cny"))))
    lines.append("")
    if yg:
        lines.append("## 同一条路线的年门判词（引用，不重跑）")
        lines.append("")
        lines.append("- 判词 **%s**：最差年 %+.2fpp（地板 %.1f）、前两年占比 %.1f%%（上限 %.0f%%）、"
                     "容量检查 %s"
                     % (yg.get("gate_verdict"), yg.get("worst_year_pp") or 0, -15.0,
                        (yg.get("top2_share") or 0) * 100.0, 70.0,
                        "过" if (yg.get("checks") or {}).get("C1_capacity") else "不过"))
        lines.append("- 所以：**便宜的是这本被年门拒绝的书的容量**——容量账与入册账是两本账，"
                     "这条面只结容量这一本。")
        lines.append("")
    lines.append("## 未做（如实记）")
    lines.append("")
    lines.append("1. k 未标定，三档给的是区间不是点；判词按冻结档位读。")
    lines.append("2. 84 次决策是同一段历史重放，不是未来承诺；面板截止 %s。" % p.get("evidence_cutoff"))
    lines.append("3. 宽度书**不是基线书的放大**：35 名、不降杠杆、最大回撤 %.1f%%（基线书 -11.3%%），"
                 "所以「净钱更多」里有一部分是「更敢满仓」，不是纯容量红利。"
                 % ((flat.get("maxdd_full") or 0) * 100.0))
    lines.append("4. 入场票面按最后一次决策日（%s）计价，买入的是那一刻的目标权重；今天真买会带着"
                 "这段时间的权重漂移，第二行「同日口径」只是同一组名字换最新成交额的参照。"
                 % e.get("priced_on_bar"))
    lines.append("5. 冲击模型用决策日已知 20 日成交额中位数，不含税、不含日内路径依赖、不含从基线书过渡的换手。")
    lines.append("6. 其它三条路线的入场 bp 中，基线书一行是用它已发布的 picks/scale 在本机重新定价的"
                 "（r2705 当时没给基线定价），其余全部引用各自发布面，未重跑。")
    lines.append("")
    lines.append("判词：**%s**（%s）" % (p.get("verdict"), p.get("generated")))
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------- check
def check_payload(p, wide=None, gate=None):
    errs = []
    if p.get("schema") != SCHEMA:
        errs.append("schema")
    j = p.get("join") or {}
    if j.get("ok"):
        for key in ("cagr", "sharpe", "turnover"):
            raw = j.get("%s_rel_drift" % key)
            gat = j.get("%s_pub_drift" % key)
            pub, run_ = j.get("%s_published" % key), j.get("%s_rerun" % key)
            if raw is None or gat is None:
                errs.append("join drift missing %s" % key)
                continue
            want_raw = _rel_drift(run_, pub)
            want_gat = _pub_drift(run_, pub)
            if want_raw is None or abs(want_raw - raw) > 1e-9:
                errs.append("join raw drift %s does not recompute" % key)
            if want_gat is None or abs(want_gat - gat) > 1e-9:
                errs.append("join published-precision drift %s does not recompute" % key)
            if want_gat is not None and want_gat > float(j.get("tol") or 0):
                errs.append("join ok past tolerance %s" % key)
        if (j.get("config") or {}).get("vol_target") is not None:
            errs.append("width book must be vol_target None")
    flat = p.get("flat") or {}
    arms = p.get("arms") or []
    nav = float((p.get("target") or {}).get("ceiling_cny") or 0)
    for a in arms:
        if a.get("cagr_full") is None or flat.get("cagr_full") is None:
            errs.append("arm missing cagr")
            continue
        want = _r6((a["cagr_full"] - flat["cagr_full"]) * 100.0)
        if a.get("delta_pp_vs_flat") != want:
            errs.append("delta k=%s does not recompute" % a.get("k_bp"))
        want_toll = _r6((flat["cagr_full"] - a["cagr_full"]) * nav)
        if (a.get("annual_toll_cny") is None) != (want_toll is None):
            errs.append("annual toll missing k=%s" % a.get("k_bp"))
        elif want_toll is not None and abs(a["annual_toll_cny"] - want_toll) > 1.0:
            errs.append("annual toll k=%s" % a.get("k_bp"))
        if a.get("turnover_per_decision") != flat.get("turnover_per_decision"):
            errs.append("turnover moved k=%s" % a.get("k_bp"))
        if a.get("k_bp") == 10.0 and a.get("missing_adv_decisions"):
            errs.append("missing ADV decisions")
    want = toll_verdict(bool(j.get("ok")),
                        any((a.get("missing_adv_decisions") or 0) for a in arms) or not arms,
                        [a.get("delta_pp_vs_flat") for a in arms])
    if want != p.get("verdict"):
        errs.append("verdict does not recompute (%s vs %s)" % (want, p.get("verdict")))
    if [H.toll_word(a.get("delta_pp_vs_flat")) for a in arms] != (p.get("toll_words") or []):
        errs.append("toll words")
    # entry: totals must recompute from their own rows and sum to the stated nav
    e = p.get("entry") or {}
    if e and not e.get("rows"):
        errs.append("entry without rows")
    if e and e.get("rows"):
        inv = round(sum(r["notional_cny"] for r in e["rows"]), 2)
        if e.get("invested_cny") != inv:
            errs.append("invested does not sum")
        if abs(inv + float(e.get("cash_cny") or 0.0) - float(e.get("nav_cny") or 0.0)) > 0.5:
            errs.append("invested + cash != nav")
        for k in K_VALUES:
            got = (e.get("totals") or {}).get("k_%g" % k) or {}
            want_t = T.one_off_totals(e["rows"], k)
            if got.get("cost_bp") != want_t.get("cost_bp"):
                errs.append("entry cost bp k=%g does not recompute" % k)
            if got.get("cost_cny") != want_t.get("cost_cny"):
                errs.append("entry cost cny k=%g does not recompute" % k)
        k10t = (e.get("totals") or {}).get("k_10") or {}
        pay = T.payback_days(k10t.get("cost_cny"),
                             (e.get("money") or {}).get("annual_extra_flat_cny"))
        if (pay is None) != (e.get("payback_days_k10") is None):
            errs.append("payback missing")
        elif pay is not None and abs(pay - float(e["payback_days_k10"])) > 0.05:
            errs.append("payback does not recompute")
        if T.payback_flag(e.get("payback_days_k10")) != e.get("payback_flag"):
            errs.append("payback flag")
    # routes: net = ceiling x cagr, and the width row is this run's own numbers
    k10 = next((a for a in arms if a["k_bp"] == 10.0), {})
    for r in p.get("routes") or []:
        if r.get("net_annual_k10_cny") is not None and r.get("k10_cagr") is not None:
            want_net = _r6(float(r["ceiling_cny"]) * float(r["k10_cagr"]))
            if want_net != r["net_annual_k10_cny"]:
                errs.append("route net %s does not recompute" % r.get("route"))
    wr = next((r for r in (p.get("routes") or []) if r.get("route") == "width_n35"), None)
    if wr is None:
        errs.append("width route row missing")
    elif k10 and (wr.get("k10_cagr") != k10.get("cagr_full")
                  or wr.get("k10_toll_pp") != k10.get("delta_pp_vs_flat")):
        errs.append("width route row does not carry this run's numbers")
    # per-yuan word recomputes from the two printed rates
    r6 = next((r for r in (p.get("routes") or []) if r.get("route") == "ladder_r6"), {})
    if (p.get("compare") or {}).get("per_yuan_vs_r6") and r6:
        w, ratio = per_yuan_word(k10.get("delta_pp_vs_flat"), r6.get("k10_toll_pp"))
        if w != p["compare"]["per_yuan_vs_r6"] or ratio != p["compare"].get("per_yuan_ratio_vs_r6"):
            errs.append("per-yuan comparison does not recompute")
    # stale guards
    disk_wide = _sha16(WIDE)
    if (p.get("source") or {}).get("wide_sha16") != disk_wide:
        errs.append("wide frontier moved (STALE)")
    pub = wide if wide is not None else _read_json(WIDE)
    if pub and p.get("target", {}).get("ceiling_cny") is not None:
        cell = next((c for c in (pub.get("cells") or []) if c.get("cell") == CELL), None)
        if cell is None or abs(float(cell["aum_5pct"]) - float(p["target"]["ceiling_cny"])) > 0.5:
            errs.append("ceiling moved vs wide frontier")
    disk_gate = _sha16(YEAR_GATE)
    if (p.get("source") or {}).get("year_gate_sha16") != disk_gate:
        errs.append("year gate moved (STALE)")
    gp = gate if gate is not None else _read_json(YEAR_GATE)
    if gp and (p.get("year_gate") or {}).get("gate_verdict"):
        cell = next((c for c in (gp.get("cells") or []) if c.get("cell") == CELL), {})
        if cell.get("gate_verdict") != p["year_gate"]["gate_verdict"]:
            errs.append("year gate verdict moved")
    if (p.get("source") or {}).get("ladder_toll_sha16") != _sha16(LADDER_TOLL):
        errs.append("ladder toll moved (STALE)")
    if (p.get("source") or {}).get("ticket_rung3_sha16") != _sha16(TICKET3):
        errs.append("rung-3 ticket moved (STALE)")
    ht = _read_json(LADDER_TOLL) or {}
    if ht and p.get("evidence_cutoff") != ht.get("evidence_cutoff"):
        errs.append("cutoff vs ladder face")
    if pub and p.get("evidence_cutoff") and not str(p["evidence_cutoff"]):
        errs.append("cutoff empty")
    return errs


def run():
    p = build()
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    k10 = next((a for a in (p.get("arms") or []) if a["k_bp"] == 10.0), {})
    t10 = (((p.get("entry") or {}).get("totals") or {}).get("k_10") or {})
    print("verdict", p["verdict"], "| k10_delta", k10.get("delta_pp_vs_flat"),
          "| entry_bp", t10.get("cost_bp"),
          "| per_yuan", (p.get("compare") or {}).get("per_yuan_vs_r6"),
          "| %.1fs" % p["elapsed_sec"])
    return 0


def render_from_file():
    p = _read_json(RESULT)
    if not p:
        print("no result face to render")
        return 1
    p["sentences"] = sentences(p)
    p["sentence"] = p["sentences"][0]
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    return 0


def check():
    p = _read_json(RESULT)
    if not p:
        print("CHECK FAILED: no result face")
        return 1
    errs = check_payload(p)
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    k10 = next((a for a in (p.get("arms") or []) if a["k_bp"] == 10.0), {})
    t10 = (((p.get("entry") or {}).get("totals") or {}).get("k_10") or {})
    print("CHECK OK cell=%s ceiling=%s k10_delta=%spp entry_bp=%s verdict=%s per_yuan=%s"
          % ((p.get("target") or {}).get("cell"),
             _fmt((p.get("target") or {}).get("ceiling_cny")),
             k10.get("delta_pp_vs_flat"), t10.get("cost_bp"), p.get("verdict"),
             (p.get("compare") or {}).get("per_yuan_vs_r6")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    def leg(ok, msg):
        nonlocal legs
        legs += 1
        if not ok:
            raise AssertionError("L%d %s" % (legs, msg))

    # L1 the toll is a difference of two printed CAGRs, in pp
    leg(abs((0.1289 - 0.1157) * 100.0 - 1.32) < 1e-9, "toll is a difference")
    # L2 the money: 1pp a year on 20,808,745 is 208,087 yuan
    leg(abs((0.1289 - 0.1189) * 20_808_745.0 - 208_087.45) < 0.02, "1pp on 20.8M")
    # L3 frozen bands come from r2707, boundary included
    leg(H.TOLL_SMALL_PP == -0.50 and H.TOLL_EATS_PP == -1.50, "bands imported, not copied")
    leg(H.toll_word(-0.50) == "small" and H.toll_word(-0.51) == "price", "band boundary")
    leg(H.toll_word(-1.50) == "price" and H.toll_word(-1.51) == "eats", "eats boundary")
    # L4 verdict ladder order: join first, then unmeasured, then the words
    leg(toll_verdict(False, True, [None, None, None]) == "WIDTH_BOOK_NOT_REPRODUCED", "join first")
    leg(toll_verdict(True, True, [None, None, None]) == "WIDTH_TOLL_NOT_MEASURED", "unmeasured")
    leg(toll_verdict(True, False, [-0.10, -0.20, -0.30]) == "WIDTH_HOLDING_IS_CHEAP", "all small")
    leg(toll_verdict(True, False, [-0.6, -0.9, -1.2]) == "WIDTH_HOLDING_COSTS_A_PRICE", "all price")
    leg(toll_verdict(True, False, [-0.4, -1.6, -2.2]) == "K_DEPENDENT", "split family")
    # L5 per-yuan: band edges are decided by the ratio, not by the sign
    w, r = per_yuan_word(-0.80, -1.60)
    leg(w == "WIDTH_IS_THE_CHEAPER_PER_YUAN" and abs(r - 0.5) < 1e-9, "half the toll is cheaper")
    w, r = per_yuan_word(-1.60, -0.80)
    leg(w == "THE_OTHER_ROUTE_IS_THE_CHEAPER_PER_YUAN" and abs(r - 2.0) < 1e-9, "double is dearer")
    w, r = per_yuan_word(-1.05, -1.00)
    leg(w == "BOTH_ROUTES_COST_THE_SAME_PER_YUAN", "inside the band is a tie")
    leg(per_yuan_word(-1.0, None) == (None, None), "no number no word")
    # L6 a relative drift is symmetric and zero on identical numbers
    leg(_rel_drift(0.1289, 0.129) < 0.005, "3-decimal publish fits the tolerance")
    leg(_rel_drift(0.1289, 0.1289) == 0.0, "identical is zero")
    leg(abs(_rel_drift(0.9, 1.0) - 0.1) < 1e-9, "drift is relative to the published one")
    # L6b the reproduction gate reads drift at the PUBLISHED precision: 0.934 vs 0.93
    # is the same printed number, while 0.95 vs 0.93 is a real move
    leg(_decimals(0.93) == 2 and _decimals(0.129) == 3, "published decimals are read")
    leg(_pub_drift(0.934, 0.93) == 0.0 and _rel_drift(0.934, 0.93) > REPRO_TOL / 1.5,
        "rounding is not drift")
    leg(_pub_drift(0.95, 0.93) > REPRO_TOL, "a move that would reprint is still caught")
    # L7 the ticket arithmetic is r2705's, on a synthetic two-name bar
    import pandas as pd
    amt_row = pd.Series({"A": 100_000_000.0, "B": 50_000_000.0})
    rows = T.one_off_rows(["A", "B"], 1.0, amt_row, 10_000_000.0)
    leg(abs(rows[0]["notional_cny"] - 5_000_000.0) < 1e-6, "equal weight notional")
    leg(abs(rows[0]["participation"] - 0.05) < 1e-9, "A participates 5%")
    tot = T.one_off_totals(rows, 10.0)
    # A: 10 + 10*sqrt(5) = 32.3607bp ; B: 10 + 10*sqrt(10) = 41.6228bp ; equal notional -> mean
    want = (10.0 + 10.0 * math.sqrt(5.0) + 10.0 + 10.0 * math.sqrt(10.0)) / 2.0
    leg(abs(tot["cost_bp"] - want) < 1e-4, "weighted ticket rate")
    leg(abs(tot["cost_cny"] - 10_000_000.0 * want / 1e4) < 1.0, "ticket CNY = nav x rate")
    # L8 a missing ADV is priced punitively, never hidden
    rows2 = T.one_off_rows(["A", "Z"], 1.0, amt_row, 10_000_000.0)
    leg(rows2[1]["missing_adv"] is True and rows2[1]["participation"] is None, "missing ADV flagged")
    tot2 = T.one_off_totals(rows2, 10.0)
    leg(tot2["cost_bp"] > tot["cost_bp"], "punitive rate is above the priced one")
    # L9 payback needs a positive annual extra, else it is None (not zero)
    leg(T.payback_days(10_000.0, 252_000.0) == 10.0, "payback 10 td")
    leg(T.payback_days(10_000.0, 0.0) is None, "no payback from nothing")
    # L10 an empty book prices to nothing, not to a divide-by-zero
    leg(T.one_off_totals([], 10.0)["cost_bp"] is None, "empty book has no rate")
    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest", "render"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    if a.cmd == "selftest":
        return selftest()
    return render_from_file()


if __name__ == "__main__":
    sys.exit(main())
