"""The ladder rung that carries 9.4M: what does the ticket actually cost? (r2705)

r2702 built the capacity ladder: blank the leg that binds the 5%-of-ADV ceiling,
let the engine refill the 12th seat, repeat. Rung 3 -- the FIRST rung that drops
a leg history actually held (159569, 1/84 in rung 2) -- carries 9,422,421 at
-0.02pp of flat-cost CAGR. r2704 put the year gate on the same books.

What none of them priced is the thing a holder signs: at 9.42M, buying the book
is an order whose size, per name, is a real fraction of that name's ADV, and
every 20-bar rebalance pays the square-root impact a flat 10bp rate does not
carry. The book's own cost model already exists (`etf_book_capacity.ImpactCost`:
base + k*sqrt(participation/1%)); this face rides it through the ladder's own
engine, so the reading is "this book, at this rung, priced the way the capacity
face prices order size" -- not a second engine, not a second ruler.

WHAT IT MEASURES (three readings, one book)
  * the one-off ticket: the rung book's own names, its own weights at the
    latest decision, each buy notional as a fraction of that name's ADV, the
    entry cost at k = 5/10/20 bp per sqrt(1%);
  * the ongoing toll: the same book replayed through `open_to_open_equity`
    with the impact cost in place of the flat rate, at the rung's OWN ceiling
    -- and the baseline book at ITS own ceiling, so the two executable tickets
    are compared on one ruler;
  * the money: the extra capital the rung carries, what it earns after impact,
    and how many trading days the one-off toll takes back.

VERDICT RULES (pre-declared; read before the numbers)
  * the rebuilt prefix does not reproduce the published ladder (ceiling/picks)
    -> LADDER_RUNG_NOT_REPRODUCED;
  * no rung in the prefix drops a leg the previous rung actually held
    -> NO_HELD_RUNG_IN_PREFIX;
  * the target book has a name without ADV -> TICKET_NOT_PRICED;
  * rung net CAGR minus baseline net CAGR >= -0.10pp at every k
    -> IMPACT_IS_SMALL_AT_THE_RUNG;
  * >= -0.50pp at every k -> RUNG_SURVIVES_IMPACT_AT_A_PRICE;
  * < -0.50pp at any k -> IMPACT_EATS_THE_RUNG;
  * the three k values do not agree -> K_DEPENDENT.
  The one-off toll carries its own frozen flag: payback <= 5 trading days
  ONE_OFF_IS_A_WEEK, <= 21 ONE_OFF_IS_A_MONTH, else ONE_OFF_IS_MATERIAL.

WHAT IT DOES NOT DO
  * it does not re-derive the engine, the ruler or the cost model: imports
    L._run_arm / S.book_in_force / S.ceilings_for / C.ImpactCost;
  * it does not call the rung reproducible because the count matches: the join
    compares ceilings (within the ruler's one-yuan tolerance) and picks;
  * it does not assume k; three values are printed and a split family is its
    own verdict (r2568's own rule).

Usage:
    python scripts/etf_book_ladder_ticket_impact.py run
    python scripts/etf_book_ladder_ticket_impact.py check
    python scripts/etf_book_ladder_ticket_impact.py selftest
    python scripts/etf_book_ladder_ticket_impact.py render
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

import etf_book_binding_leg_swap as S                  # noqa: E402  the ruler / book in force
import etf_book_capacity as C                          # noqa: E402  ImpactCost, adv_at
import etf_book_capacity_ladder as L                   # noqa: E402  the ladder's own loop pieces
import etf_book_production as P                        # noqa: E402  the card's own engine
import etf_robust_pf as R                              # noqa: E402  open_to_open_equity

SCHEMA = "etf-book-ladder-ticket-impact/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_ladder_ticket_impact.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_LADDER_TICKET_IMPACT.md")
LADDER = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")

MAX_PREFIX_RUNGS = 5           # rung 3 is the published first held rung; one spares
K_VALUES = (5.0, 10.0, 20.0)   # bp of impact at 1% participation
BASE_BP = P.COST * 1e4         # 10bp -- the rate the production card configures
DELTA_SMALL_PP = -0.10
DELTA_SURVIVE_PP = -0.50
PAYBACK_WEEK = 5.0
PAYBACK_MONTH = 21.0           # trading days
CEIL_TOL = S.DRIFT_ABS         # one whole yuan, the ruler's own tolerance

VERDICT_RULES = [
    "the rebuilt prefix does not reproduce the published ladder -> LADDER_RUNG_NOT_REPRODUCED",
    "no rung in the prefix drops a leg held by the previous rung -> NO_HELD_RUNG_IN_PREFIX",
    "a target-book name has no ADV on the pricing bar -> TICKET_NOT_PRICED",
    "delta (rung net - baseline net) >= -0.10pp at every k -> IMPACT_IS_SMALL_AT_THE_RUNG",
    "delta >= -0.50pp at every k -> RUNG_SURVIVES_IMPACT_AT_A_PRICE",
    "delta < -0.50pp at any k -> IMPACT_EATS_THE_RUNG",
    "the k family does not agree -> K_DEPENDENT",
    "one-off payback <= 5 td -> ONE_OFF_IS_A_WEEK / <= 21 td -> ONE_OFF_IS_A_MONTH / else ONE_OFF_IS_MATERIAL",
]


# ---------------------------------------------------------------- helpers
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


def _fmt(v):
    return "n/a" if v is None else f"{v:,.0f}"


def _r6(v):
    return None if v is None else round(float(v), 6)


def _turn(prev, new):
    """One-side notional fraction traded: the engine's own turn definition."""
    return sum(abs(new.get(k, 0.0) - prev.get(k, 0.0)) for k in set(prev) | set(new))


def impact_extra_bp(k_bp, participation):
    """The book's own square-root law, one side: k * sqrt(p / 1%)."""
    return float(k_bp) * math.sqrt(float(participation) / 0.01)


def one_off_rows(picks, scale, amt_row, nav):
    """Per-name buy rows for deploying `nav` into this book on one bar.

    `amt_row` is the ADV row as it was known at the decision (callers pick the
    bar; this function does not guess one). A name with no ADV keeps its row
    but is flagged -- the punitive rate is applied by the totals, never hidden.
    """
    n = max(1, len(picks))
    w = float(scale) / n
    rows = []
    for s in picks:
        notional = w * float(nav)
        adv = float(amt_row.get(s)) if s in amt_row.index else float("nan")
        ok = math.isfinite(adv) and adv > 0
        rows.append({"symbol": s, "weight": round(w, 10),
                     "notional_cny": round(notional, 2),
                     "adv_cny": round(adv, 1) if ok else None,
                     "participation": round(notional / adv, 8) if ok else None,
                     "missing_adv": not ok})
    return rows


def one_off_totals(rows, k_bp, base_bp=BASE_BP, punitive_bp=C.PUNITIVE_BP):
    """One-off cost in bp of the ticket and in CNY, at one k.

    extras are AVERAGED over traded notional (the same weighting ImpactCost
    uses per decision), so the number is directly comparable with the engine's
    per-side rate.
    """
    num_bp, den_cny, impact_num = 0.0, 0.0, 0.0
    for r in rows:
        notional = r["notional_cny"]
        if notional <= 0:
            continue
        if r["missing_adv"]:
            extra = punitive_bp
        else:
            extra = impact_extra_bp(k_bp, r["participation"])
        cost_bp = base_bp + extra
        num_bp += notional * cost_bp
        impact_num += notional * extra
        den_cny += notional
    if den_cny <= 0:
        return {"impact_bp_side_weighted": None, "cost_bp": None, "cost_cny": None}
    return {"impact_bp_side_weighted": round(impact_num / den_cny, 4),
            "cost_bp": round(num_bp / den_cny, 4),
            "cost_cny": round(den_cny * (num_bp / den_cny) / 1e4, 2)}


def retention_of(net, flat):
    if net is None or flat in (None, 0):
        return None
    return round(float(net) / float(flat), 6)


def payback_days(one_off_cny, annual_extra_cny):
    """Trading days the extra capital's net return takes to buy back the toll."""
    if one_off_cny is None or annual_extra_cny is None or annual_extra_cny <= 0:
        return None
    return round(float(one_off_cny) / (float(annual_extra_cny) / 252.0), 2)


def payback_flag(days):
    if days is None:
        return "NO_PAYBACK_FROM_RETURN"
    if days <= PAYBACK_WEEK:
        return "ONE_OFF_IS_A_WEEK"
    if days <= PAYBACK_MONTH:
        return "ONE_OFF_IS_A_MONTH"
    return "ONE_OFF_IS_MATERIAL"


def delta_words(deltas):
    """Per-k family: 'small' / 'price' / 'eats', frozen on the constants above."""
    words = []
    for d in deltas:
        if d is None:
            return None
        if d >= DELTA_SMALL_PP:
            words.append("small")
        elif d >= DELTA_SURVIVE_PP:
            words.append("price")
        else:
            words.append("eats")
    return words


def ticket_verdict(join_ok, held_rung_found, unmeasured, deltas):
    if not join_ok:
        return "LADDER_RUNG_NOT_REPRODUCED"
    if not held_rung_found:
        return "NO_HELD_RUNG_IN_PREFIX"
    if unmeasured:
        return "TICKET_NOT_PRICED"
    words = delta_words(deltas)
    if words is None:
        return "UNMEASURABLE"
    if len(set(words)) > 1:
        return "K_DEPENDENT"
    return {"small": "IMPACT_IS_SMALL_AT_THE_RUNG",
            "price": "RUNG_SURVIVES_IMPACT_AT_A_PRICE",
            "eats": "IMPACT_EATS_THE_RUNG"}[words[0]]


def advance_row(amt, dec, fresh):
    """The ADV row known when the book in force was decided.

    Fresh book (last bar IS the decision bar): the decision bar's own row --
    the fill is the next session, which the panel does not carry yet.
    Otherwise `dec` is the trade bar the engine already paid on, and the
    decision bar is one row before it (ImpactCost.adv_at's own convention).
    """
    if fresh:
        return amt.loc[dec]
    row = C.adv_at(amt, dec, back=1)
    return row if row is not None else amt.loc[dec]


# ---------------------------------------------------------------- engine arms
def cost_fn_for(amt, nav, k_bp, trace=False):
    """(cost_fn, ImpactCost instance) for one impact arm.

    cost_fn returns the TOTAL fraction charged on this decision: ImpactCost
    gives the per-side rate averaged over traded weight, the engine's scalar
    path charges rate x turn -- so the product is the same arithmetic the flat
    arm uses, with one cost rate replaced.
    """
    ic = C.ImpactCost(amt, nav, k_bp=k_bp, base_bp=BASE_BP, trace=trace)

    def fn(prev, new, d):
        return ic(prev, new, d) * _turn(prev, new)
    return fn, ic


def impact_arm(close, openp, amt, score, nav, k_bp, trace=False):
    fn, ic = cost_fn_for(amt, nav, k_bp, trace=trace)
    diag = []
    ser, turn = R.open_to_open_equity(close, openp, amt, score, L.REBAL, L.N_HOLD,
                                      L.COST, vol_target=L.TARGET_VOL, diag=diag,
                                      cost_fn=fn)
    stats = L._stats(ser, turn)
    return stats, ic.rows, diag


def arm_view(stats, rows):
    """Published per-arm reading: flat keys plus the impact aggregates."""
    out = {
        "cagr_full": _r6(stats["full"].get("cagr")),
        "cagr_oos": _r6(stats["oos"].get("cagr")),
        "maxdd_full": _r6(stats["full"].get("maxdd")),
        "sharpe_full": _r6(stats["full"].get("sharpe")),
        "turnover_per_decision": stats.get("turnover_per_decision"),
    }
    if rows:
        import numpy as np
        pmax = [r["participation_max"] for r in rows if r.get("participation_max") is not None]
        pmed = [r["participation_median"] for r in rows if r.get("participation_median") is not None]
        out.update({
            "n_decisions": len(rows),
            "impact_bp_side_mean": round(float(np.mean([r["rate_bp_per_side"] - BASE_BP
                                                        for r in rows])), 4),
            "impact_bp_side_p95": round(float(np.percentile([r["rate_bp_per_side"] - BASE_BP
                                                             for r in rows], 95)), 4),
            "participation_max": round(max(pmax), 8) if pmax else None,
            "participation_p95": round(float(np.percentile(pmax, 95)), 8) if pmax else None,
            "participation_median": round(float(np.median(pmed)), 8) if pmed else None,
            "missing_adv_decisions": sum(1 for r in rows if r.get("missing_adv_legs")),
        })
    return out


# ---------------------------------------------------------------- ladder prefix
def join_prefix(rebuilt, published, tol=CEIL_TOL):
    """Did the rebuilt rungs reproduce the published ones, rung for rung?"""
    pub = [r for r in (published or {}).get("rungs") or []]
    if not pub or len(pub) < len(rebuilt):
        return {"ok": False, "why": "published prefix shorter than rebuilt",
                "compared": 0}
    for a, b in zip(rebuilt, pub):
        ca, cb = a.get("strict_ceiling_cny"), b.get("strict_ceiling_cny")
        if ca is None or cb is None or abs(float(ca) - float(cb)) > tol:
            return {"ok": False, "why": "ceiling rung %s" % a.get("rung"),
                    "compared": int(a.get("rung") or 0)}
        if sorted(a.get("picks") or []) != sorted(b.get("picks") or []):
            return {"ok": False, "why": "picks rung %s" % a.get("rung"),
                    "compared": int(a.get("rung") or 0)}
    return {"ok": True, "why": None, "compared": len(rebuilt),
            "published_sha16": _sha16(LADDER),
            "max_abs_ceiling_gap_cny": max(abs(float(a["strict_ceiling_cny"])
                                              - float(b["strict_ceiling_cny"]))
                                           for a, b in zip(rebuilt, pub))}


def rebuild_prefix(panel=None):
    """The ladder's loop, stopped at the first rung that drops a held leg.

    Same helpers as L.build / the r2704 face; the addition is that the target
    rung's score, diag and stats are kept so the impact arms can ride the same
    counterfactual the flat reading came from.
    """
    if panel is None:
        close, openp, amt, score, cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score, cls = panel
        n_flip = None
    bar = str(close.index[-1].date())
    hist = close.notna().cumsum()
    elig = (amt >= P.E.MIN_AMT) & (hist >= P.E.MIN_HIST)

    stats_cur, diag_cur, ser_cur = L._run_arm(close, openp, amt, score)
    rungs, dropped = [], []
    score_cur, prev_held = score, None
    base = target = None
    stopped = "max_prefix"

    for k in range(0, MAX_PREFIX_RUNGS + 1):
        masked = score_cur.where(elig)
        picks, scale, dec, fresh = S.book_in_force(close, openp, amt, score_cur, masked,
                                                   diag=diag_cur)
        weights = [(s, scale / max(1, len(picks))) for s in picks]
        ceil, miss = S.ceilings_for(weights, bar)
        arm = S.arm_reading(ceil, miss, scale, stats_cur)
        arm.update({"rung": k, "picks": list(picks), "decided_bar": str(dec.date()),
                    "is_decision_bar": bool(fresh), "dropped": list(dropped),
                    "leg_dropped": dropped[-1] if k > 0 else None,
                    "leg_held_in_prev_rung": (prev_held or {}).get(dropped[-1], 0)
                    if k > 0 else None})
        held_now = L.held_counter(diag_cur)
        rungs.append(arm)
        here = {"score": score_cur, "stats": stats_cur, "diag": diag_cur,
                "picks": list(picks), "scale": float(scale), "dec": dec,
                "fresh": bool(fresh), "ceiling_cny": arm.get("strict_ceiling_cny"),
                "dropped": list(dropped), "leg": dropped[-1] if k > 0 else None,
                "arm": arm}
        if k == 0:
            base = here
            prev_held = held_now
        elif arm["leg_held_in_prev_rung"] > 0:
            target = here
            stopped = "held_rung_found"
            break
        elif arm.get("names_unmeasured"):
            stopped = "unmeasured"
            break
        elif (arm.get("strict_ceiling_cny") or 0) >= L.CAPITAL_TARGET:
            stopped = "target_reached"
            break
        elif k >= MAX_PREFIX_RUNGS:
            stopped = "max_prefix"
            break
        binding = arm.get("strict_ceiling_binding")
        if not binding or binding in dropped:
            stopped = "exclusion_did_not_take"
            break
        dropped = L.next_dropped(dropped, binding)
        score_cur = score.copy()
        for s in dropped:
            if s in score_cur.columns:
                score_cur[s] = float("nan")
        stats_cur, diag_cur, ser_cur = L._run_arm(close, openp, amt, score_cur)
        prev_held = held_now

    return {"bar": bar, "rungs": rungs, "stopped": stopped, "n_flip": n_flip,
            "base": base, "target": target, "panel": (close, openp, amt)}


# ---------------------------------------------------------------- build
def build(panel=None):
    t0 = datetime.now()
    pub = _read_json(LADDER) or {}
    r = rebuild_prefix(panel)
    join = join_prefix(r["rungs"], pub)
    target, base = r["target"], r["base"]
    close, openp, amt = r["panel"]

    deltas, target_arms, base_arms = [], [], []
    priced = bool(target and base and target.get("ceiling_cny") and base.get("ceiling_cny"))
    if priced:
        for k in K_VALUES:
            st, rows, _ = impact_arm(close, openp, amt, target["score"],
                                     target["ceiling_cny"], k, trace=(k == 10.0))
            v = arm_view(st, rows)
            v["k_bp"] = k
            v["retention_full"] = retention_of(v["cagr_full"], target["stats"]["full"].get("cagr"))
            v["delta_pp_vs_flat"] = (_r6((v["cagr_full"] - target["stats"]["full"]["cagr"]) * 100.0)
                                     if v["cagr_full"] is not None else None)
            target_arms.append(v)
            sb, rowsb, _ = impact_arm(close, openp, amt, base["score"],
                                      base["ceiling_cny"], k, trace=(k == 10.0))
            vb = arm_view(sb, rowsb)
            vb["k_bp"] = k
            vb["retention_full"] = retention_of(vb["cagr_full"], base["stats"]["full"].get("cagr"))
            vb["delta_pp_vs_flat"] = (_r6((vb["cagr_full"] - base["stats"]["full"]["cagr"]) * 100.0)
                                      if vb["cagr_full"] is not None else None)
            base_arms.append(vb)
            d = (v["cagr_full"] - vb["cagr_full"]) * 100.0 if (v["cagr_full"] is not None
                                                               and vb["cagr_full"] is not None) else None
            deltas.append(_r6(d))

    one_off = None
    money = None
    if priced:
        amt_row = advance_row(amt, target["dec"], target["fresh"])
        rows = one_off_rows(target["picks"], target["scale"], amt_row, target["ceiling_cny"])
        totals = {("k_%g" % k): one_off_totals(rows, k) for k in K_VALUES}
        invested = sum(x["notional_cny"] for x in rows)
        arm10 = next((a for a in target_arms if a["k_bp"] == 10.0), {})
        bas10 = next((a for a in base_arms if a["k_bp"] == 10.0), {})
        annual_t = (target["ceiling_cny"] * arm10["cagr_full"]
                    if arm10.get("cagr_full") is not None else None)
        annual_b = (base["ceiling_cny"] * bas10["cagr_full"]
                    if bas10.get("cagr_full") is not None else None)
        annual_extra = (annual_t - annual_b) if (annual_t is not None and annual_b is not None) else None
        pay = payback_days((totals.get("k_10") or {}).get("cost_cny"), annual_extra)
        one_off = {
            "priced_on_bar": str(target["dec"].date()),
            "is_decision_bar": target["fresh"],
            "nav_cny": target["ceiling_cny"],
            "invested_cny": round(invested, 2),
            "cash_cny": round(target["ceiling_cny"] - invested, 2),
            "rows": rows,
            "totals": totals,
            "leave_vs_baseline": sorted(set(base["picks"]) - set(target["picks"])),
            "enter_vs_baseline": sorted(set(target["picks"]) - set(base["picks"])),
            "payback_days_k10": pay,
            "payback_flag": payback_flag(pay),
        }
        money = {
            "nav_target_cny": target["ceiling_cny"],
            "nav_baseline_cny": base["ceiling_cny"],
            "extra_capital_cny": round(target["ceiling_cny"] - base["ceiling_cny"], 2),
            "annual_net_target_cny": round(annual_t, 2) if annual_t is not None else None,
            "annual_net_baseline_cny": round(annual_b, 2) if annual_b is not None else None,
            "annual_extra_cny": round(annual_extra, 2) if annual_extra is not None else None,
        }

    unmeasured = (bool((target or {}).get("arm", {}).get("names_unmeasured"))
                  or not priced) if target else False
    verdict = ticket_verdict(join["ok"], target is not None, unmeasured, deltas)

    payload = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": r["bar"],
        "source": {"engine": "etf_book_capacity_ladder._run_arm / etf_robust_pf.open_to_open_equity",
                   "ruler": "etf_book_binding_leg_swap.ceilings_for (5% of the thinnest of 120 sessions)",
                   "cost_model": "etf_book_capacity.ImpactCost (base + k*sqrt(participation/1%) per side)",
                   "ladder_sha16": _sha16(LADDER),
                   "panel_flips_repaired": r["n_flip"]},
        "criteria": {"base_bp_per_side": BASE_BP, "k_values": list(K_VALUES),
                     "rebal": L.REBAL, "n_hold": L.N_HOLD, "vol_target": L.TARGET_VOL,
                     "delta_small_pp": DELTA_SMALL_PP, "delta_survive_pp": DELTA_SURVIVE_PP,
                     "payback_week_td": PAYBACK_WEEK, "payback_month_td": PAYBACK_MONTH,
                     "ceiling_tol_cny": CEIL_TOL, "verdict_rules": VERDICT_RULES},
        "join": join,
        "rungs_prefix": [{"rung": x["rung"], "strict_ceiling_cny": x["strict_ceiling_cny"],
                          "leg_dropped": x.get("leg_dropped"),
                          "leg_held_in_prev_rung": x.get("leg_held_in_prev_rung"),
                          "picks": x["picks"]} for x in r["rungs"]],
        "target": ({"rung": target["arm"]["rung"], "leg": target["leg"],
                    "dropped": target["dropped"], "ceiling_cny": target["ceiling_cny"],
                    "multiple_vs_base": (_r6(target["ceiling_cny"] / base["ceiling_cny"])
                                         if base["ceiling_cny"] else None),
                    "picks": target["picks"], "scale": round(target["scale"], 6),
                    "decided_bar": str(target["dec"].date()),
                    "is_decision_bar": target["fresh"],
                    "flat": arm_view(target["stats"], []),
                    "impact": target_arms} if target else None),
        "baseline": ({"ceiling_cny": base["ceiling_cny"], "picks": base["picks"],
                      "scale": round(base["scale"], 6),
                      "decided_bar": str(base["dec"].date()),
                      "is_decision_bar": base["fresh"],
                      "flat": arm_view(base["stats"], []),
                      "impact": base_arms} if base else None),
        "deltas_pp_vs_baseline": dict(zip([("k_%g" % k) for k in K_VALUES], deltas)) if deltas else {},
        "one_off": one_off,
        "money": money,
        "verdict": verdict,
        "stop_reason": r["stopped"],
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1),
    }
    payload["sentences"] = sentences(payload)
    payload["sentence"] = payload["sentences"][0]
    return payload


# ---------------------------------------------------------------- render
def sentences(p):
    v = p.get("verdict")
    if v == "LADDER_RUNG_NOT_REPRODUCED":
        return ["重跑出来的梯子前缀和已发布的那张对不上（%s）——这条面量到的会是另一本书，不给票面读数。"
                % (p.get("join") or {}).get("why")]
    if v == "NO_HELD_RUNG_IN_PREFIX":
        return ["梯子前 %d 级里没有任何一级丢掉过上一级书真持过的腿：这条梯子上还没有「真实持有」的代价可量。"
                % MAX_PREFIX_RUNGS]
    if v == "TICKET_NOT_PRICED":
        return ["目标那一级的书里有名字在定价日没有成交额（%s）——票面按惩罚价或缺失处理，不给判词。"
                % "、".join((p.get("target") or {}).get("picks") or [])]
    t = p.get("target") or {}
    b = p.get("baseline") or {}
    m = p.get("money") or {}
    o = p.get("one_off") or {}
    a10 = next((a for a in t.get("impact") or [] if a.get("k_bp") == 10.0), {})
    d10 = (p.get("deltas_pp_vs_baseline") or {}).get("k_10")
    tot10 = (o.get("totals") or {}).get("k_10") or {}
    out = ["第 %d 级（丢 %s）自己的容量是 %s（%.2fx）；把这一级的书全买进去，一次性票面成本 %s bp（%s 元），"
           "按这一级的规模重放 84 次历史决策，冲击把全窗年化从 %.2f%% 压到 %.2f%%（%+.2fpp），"
           "在同一把尺子下与基线书差 %+.2fpp。"
           % (t.get("rung") or 0, t.get("leg") or "—", _fmt(t.get("ceiling_cny")),
              t.get("multiple_vs_base") or 0.0,
              "%.1f" % tot10["cost_bp"] if tot10.get("cost_bp") is not None else "n/a",
              _fmt(tot10.get("cost_cny")),
              (t.get("flat") or {}).get("cagr_full", 0) * 100.0,
              (a10.get("cagr_full") or 0) * 100.0,
              (a10.get("delta_pp_vs_flat") or 0.0), d10 or 0.0)]
    if v == "IMPACT_IS_SMALL_AT_THE_RUNG":
        out.append("冲击在这条梯子上是零钱：三档 k 下，大票面每元钱的净收益都没有被它拉低超过 0.10pp——"
                   "容量可以按这一级用，代价记在一次性票面上而不是年化里。")
    elif v == "RUNG_SURVIVES_IMPACT_AT_A_PRICE":
        out.append("这一级在冲击下还活着，但有价：%s。"
                   "一次性票面按 %s 天回本，之后多装的 %s 元每年多赚 %s 元。"
                   % ("年化相对基线让 %.2fpp" % abs(d10 or 0.0),
                      o.get("payback_days_k10"), _fmt(m.get("extra_capital_cny")),
                      _fmt(m.get("annual_extra_cny"))))
    elif v == "IMPACT_EATS_THE_RUNG":
        out.append("冲击把这一级的收益吃到比基线书还低 0.50pp 以上（k=10 时 %+.2fpp）："
                   "这一级能装下的钱，按真实冲击定价是贵的。" % (d10 or 0.0))
    elif v == "K_DEPENDENT":
        ks = "、".join("%s=%+.2fpp" % (k, d) for k, d in (p.get("deltas_pp_vs_baseline") or {}).items())
        out.append("三档 k 给出的方向不一致（%s）：冲击系数本机没有标定，这条面不挑一个好看的说。" % ks)
    if o.get("leave_vs_baseline") or o.get("enter_vs_baseline"):
        out.append("和基线书相比，这一级换掉的是 %s，顶上来的是 %s。"
                   % ("、".join(o.get("leave_vs_baseline") or []) or "无",
                      "、".join(o.get("enter_vs_baseline") or []) or "无"))
    return out


def render_md(p):
    t = p.get("target") or {}
    b = p.get("baseline") or {}
    o = p.get("one_off") or {}
    m = p.get("money") or {}
    lines = ["# ETF 书：梯子第 3 级那 942 万，票面换手与冲击到底多少钱（r2705）", "",
             "数据截面 %s ｜ 判词 **%s** ｜ 停止原因 `%s`"
             % (p.get("evidence_cutoff"), p.get("verdict"), p.get("stop_reason")), ""]
    for s in p.get("sentences") or []:
        lines.append(s)
        lines.append("")
    lines += ["## 两本可执行票面，一把尺子", "",
              "| 票面 | 容量（元） | 规模倍数 | 平成本年化 | k=5 净 | k=10 净 | k=20 净 | k=10 相对平成本 | k=10 冲击 bp/边 | 换手/决策 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for name, book in (("基线书 @ 自己的容量", b), ("第 %s 级 @ 自己的容量" % t.get("rung"), t)):
        if not book:
            continue
        arms = {x["k_bp"]: x for x in book.get("impact") or []}
        lines.append("| %s | %s | %.2f | %.2f%% | %s | %s | %s | %+.2fpp | %s | %s |"
                     % (name, _fmt(book.get("ceiling_cny")),
                        (t.get("multiple_vs_base") if name.startswith("第") else 1.0) or 1.0,
                        (book.get("flat") or {}).get("cagr_full", 0.0) * 100.0,
                        *["%.2f%%" % (arms[k]["cagr_full"] * 100.0) if arms.get(k, {}).get("cagr_full") is not None else "n/a"
                          for k in K_VALUES],
                        arms.get(10.0, {}).get("delta_pp_vs_flat") or 0.0,
                        "%.2f" % arms[10.0]["impact_bp_side_mean"] if arms.get(10.0, {}).get("impact_bp_side_mean") is not None else "n/a",
                        arms.get(10.0, {}).get("turnover_per_decision")))
    lines += ["", "## 一次性票面（第 %s 级 @ %s 元，%s 定价）"
              % (t.get("rung"), _fmt(o.get("nav_cny")), o.get("priced_on_bar")), "",
              "| 名字 | 权重 | 买入（元） | ADV（元） | 参与率 | 额外冲击(k=10) | 单边成本(k=10) |",
              "|---|---|---|---|---|---|---|"]
    base_bp = (p.get("criteria") or {}).get("base_bp_per_side") or 10.0
    for row in o.get("rows") or []:
        extra = (impact_extra_bp(10.0, row["participation"]) if not row.get("missing_adv")
                 else C.PUNITIVE_BP)
        lines.append("| %s | %.4f | %s | %s | %s | %.1fbp | %.1fbp |"
                     % (row["symbol"], row["weight"], _fmt(row["notional_cny"]),
                        _fmt(row.get("adv_cny")),
                        ("%.2f%%" % (row["participation"] * 100.0)) if row.get("participation") is not None else "缺失",
                        extra, base_bp + extra))
    tot = o.get("totals") or {}
    lines += ["",
              "- 合计：买入 %s 元（现金 %s 元）｜一次性成本 k=5 **%s bp / %s 元**、k=10 **%s bp / %s 元**、k=20 **%s bp / %s 元**"
              % (_fmt(o.get("invested_cny")), _fmt(o.get("cash_cny")),
                 (tot.get("k_5") or {}).get("cost_bp"), _fmt((tot.get("k_5") or {}).get("cost_cny")),
                 (tot.get("k_10") or {}).get("cost_bp"), _fmt((tot.get("k_10") or {}).get("cost_cny")),
                 (tot.get("k_20") or {}).get("cost_bp"), _fmt((tot.get("k_20") or {}).get("cost_cny"))),
              "- 回本：%s 个交易日（%s）；多装 %s 元，每年净多赚 %s 元。"
              % (o.get("payback_days_k10"), o.get("payback_flag"),
                 _fmt(m.get("extra_capital_cny")), _fmt(m.get("annual_extra_cny"))),
              "- 和基线书相比：换掉 %s，顶上来 %s。"
              % ("、".join(o.get("leave_vs_baseline") or []) or "无",
                 "、".join(o.get("enter_vs_baseline") or []) or "无")]
    lines += ["", "## 口径与复跑", "",
              "- 引擎=梯子自己的 `_run_arm`/`open_to_open_equity`（收盘决策→次日开盘成交，%dbp 每边底座，8%% 波动目标只降不升）；"
              % BASE_BP,
              "- 冲击=`etf_book_capacity.ImpactCost`：每边 base + k×sqrt(参与率/1%%)，参与率=名义金额/决策日已知 ADV；",
              "- 容量=5%% × 每只腿 120 日最薄成交额（与 r2696/r2702 同一把尺子）；k 未标定，三档 5/10/20 全部打印，"
              "方向不一致时判 `K_DEPENDENT`；",
              "- 一次性票面按「全仓买入这一级的书」定价，持仓来自 `book_in_force` 的最新决策；"
              "非决策日时成本按引擎已在成交日收过的那一档成本计，ADV 取决策日已知行；",
              "- 复跑：`python scripts/etf_book_ladder_ticket_impact.py run`；自检 `selftest`；核对 `check`。", ""]
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


# ---------------------------------------------------------------- check
def check_payload(p, ladder=None):
    errs = []
    if p.get("schema") != SCHEMA:
        errs.append("schema")
    t = p.get("target")
    if not t:
        if p.get("verdict") not in ("LADDER_RUNG_NOT_REPRODUCED", "NO_HELD_RUNG_IN_PREFIX"):
            errs.append("target missing without a refusal verdict")
        return errs
    # verdict recomputes from the printed deltas
    deltas = list((p.get("deltas_pp_vs_baseline") or {}).values())
    want = ticket_verdict(bool((p.get("join") or {}).get("ok")), True,
                          p.get("verdict") == "TICKET_NOT_PRICED", deltas)
    if want != p.get("verdict"):
        errs.append("verdict does not recompute (%s vs %s)" % (want, p.get("verdict")))
    # every impact arm recomputes its own retention and delta
    for book_key in ("target", "baseline"):
        book = p.get(book_key) or {}
        flat = (book.get("flat") or {}).get("cagr_full")
        for a in book.get("impact") or []:
            if retention_of(a.get("cagr_full"), flat) != a.get("retention_full"):
                errs.append("%s retention k=%s" % (book_key, a.get("k_bp")))
            if a.get("cagr_full") is not None and flat is not None:
                d = round((a["cagr_full"] - flat) * 100.0, 6)
                if d != a.get("delta_pp_vs_flat"):
                    errs.append("%s delta k=%s" % (book_key, a.get("k_bp")))
    # the one-off arithmetic recomputes from its own rows
    o = p.get("one_off") or {}
    rows = o.get("rows") or []
    invested = round(sum(r["notional_cny"] for r in rows), 2)
    if o.get("invested_cny") != invested:
        errs.append("invested sum")
    if rows and abs(invested + (o.get("cash_cny") or 0.0) - (o.get("nav_cny") or 0.0)) > 0.5:
        errs.append("nav split")
    for k in K_VALUES:
        key = "k_%g" % k
        got = one_off_totals(rows, k)
        published = (o.get("totals") or {}).get(key) or {}
        for f in ("impact_bp_side_weighted", "cost_bp", "cost_cny"):
            a, b = got.get(f), published.get(f)
            if (a is None) != (b is None):
                errs.append("one-off %s %s missing" % (key, f))
            elif a is not None and abs(a - b) > (1.0 if f == "cost_cny" else 1e-3):
                errs.append("one-off %s %s" % (key, f))
    # payback recomputes from money + one-off
    m = p.get("money") or {}
    pay = payback_days((o.get("totals") or {}).get("k_10", {}).get("cost_cny"),
                       m.get("annual_extra_cny"))
    if (pay is None) != (o.get("payback_days_k10") is None):
        errs.append("payback missing")
    elif pay is not None and abs(pay - o.get("payback_days_k10")) > 0.05:
        errs.append("payback arithmetic")
    if payback_flag(o.get("payback_days_k10")) != o.get("payback_flag"):
        errs.append("payback flag")
    # the join must still hold against the ladder on disk, and the ladder unchanged
    disksha = _sha16(LADDER)
    if (p.get("source") or {}).get("ladder_sha16") != disksha:
        errs.append("ladder moved (STALE)")
    pub = ladder if ladder is not None else _read_json(LADDER)
    prefix = [{"rung": x["rung"], "strict_ceiling_cny": x["strict_ceiling_cny"],
               "picks": x["picks"]} for x in p.get("rungs_prefix") or []]
    j = join_prefix(prefix, pub)
    if j.get("ok") != (p.get("join") or {}).get("ok"):
        errs.append("join drifted")
    if pub and p.get("evidence_cutoff") != str(pub.get("evidence_cutoff")):
        errs.append("cutoff vs ladder")
    return errs


def run():
    p = build()
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    print("verdict", p["verdict"], "| join", (p.get("join") or {}).get("ok"),
          "| rung", (p.get("target") or {}).get("rung"), "| %.1fs" % p["elapsed_sec"])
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
    t = p.get("target") or {}
    print("CHECK OK rung=%s ceiling=%s verdict=%s deltas=%s"
          % (t.get("rung"), _fmt(t.get("ceiling_cny")), p.get("verdict"),
             p.get("deltas_pp_vs_baseline")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    def leg(ok, msg):
        nonlocal legs
        legs += 1
        if not ok:
            raise AssertionError("L%d %s" % (legs, msg))

    import numpy as np
    import pandas as pd

    # L1 the sqrt law: 4x participation doubles the extra, exactly
    leg(abs(impact_extra_bp(10.0, 0.04) - 2.0 * impact_extra_bp(10.0, 0.01)) < 1e-12, "sqrt 4x")
    leg(abs(impact_extra_bp(10.0, 0.01) - 10.0) < 1e-12, "k at 1%")
    # L2 impact scales linearly in k
    leg(abs(impact_extra_bp(20.0, 0.02) - 2.0 * impact_extra_bp(10.0, 0.02)) < 1e-12, "k linear")
    # L3 participation is notional/ADV and rounds into the row
    amt_row = pd.Series({"a": 1_000_000.0, "b": 500_000.0})
    rows = one_off_rows(["a", "b"], 1.0, amt_row, 2_000_000.0)
    leg(abs(rows[0]["participation"] - 1.0) < 1e-12, "p = 2M/2 shares/1M")
    # L4 a name without ADV keeps its row, flagged, and totals charge punitive
    rows_m = one_off_rows(["a", "zz"], 1.0, amt_row, 2_000_000.0)
    leg(rows_m[1]["missing_adv"] is True and rows_m[1]["adv_cny"] is None, "missing adv row")
    tot_m = one_off_totals(rows_m, 10.0)
    leg(abs(tot_m["impact_bp_side_weighted"] - (impact_extra_bp(10.0, 1.0) + C.PUNITIVE_BP) / 2.0) < 1e-6,
        "punitive averaged in")
    # L5 zero turnover costs zero
    fn, ic = cost_fn_for(pd.DataFrame({"a": [1.0, 1.0], "b": [1.0, 1.0]},
                                      index=pd.date_range("2020-01-01", periods=2)),
                         1e6, 10.0)
    leg(fn({"a": 1.0}, {"a": 1.0}, pd.Timestamp("2020-01-01")) == 0.0, "no trade no toll")
    # L6 ticket sums to the NAV and the bp arithmetic is the engine's own
    tot = one_off_totals(rows, 10.0)
    leg(abs(sum(r["notional_cny"] for r in rows) - 2_000_000.0) < 1e-6, "notional sum")
    want_bp = (BASE_BP + impact_extra_bp(10.0, 1.0) + BASE_BP + impact_extra_bp(10.0, 2.0)) / 2.0
    leg(abs(tot["cost_bp"] - want_bp) < 1e-3, "cost bp")
    leg(abs(tot["cost_cny"] - 2_000_000.0 * want_bp / 1e4) < 0.01, "cost cny")
    # L7 retention is a ratio, not a difference
    leg(retention_of(1.08, 1.20) == 0.9, "retention")
    leg(retention_of(1.0, None) is None, "retention none")
    # L8 payback arithmetic and the frozen flags
    leg(abs(payback_days(10_000.0, 252_000.0) - 10.0) < 0.01, "payback 10 td")
    leg(payback_days(10_000.0, 0.0) is None, "no payback")
    leg(payback_flag(3.0) == "ONE_OFF_IS_A_WEEK", "week")
    leg(payback_flag(10.0) == "ONE_OFF_IS_A_MONTH", "month")
    leg(payback_flag(40.0) == "ONE_OFF_IS_MATERIAL", "material")
    # L9 verdict words are frozen on the constants
    leg(ticket_verdict(True, True, False, [-0.05, -0.08, -0.09])
        == "IMPACT_IS_SMALL_AT_THE_RUNG", "small family")
    leg(ticket_verdict(True, True, False, [-0.20, -0.30, -0.40])
        == "RUNG_SURVIVES_IMPACT_AT_A_PRICE", "price family")
    leg(ticket_verdict(True, True, False, [-0.60, -0.70, -0.90])
        == "IMPACT_EATS_THE_RUNG", "eats family")
    leg(ticket_verdict(True, True, False, [-0.05, -0.20, -0.60]) == "K_DEPENDENT", "k split")
    leg(ticket_verdict(False, True, False, [-0.05]) == "LADDER_RUNG_NOT_REPRODUCED", "join first")
    leg(ticket_verdict(True, False, False, [-0.05]) == "NO_HELD_RUNG_IN_PREFIX", "no held rung")
    leg(ticket_verdict(True, True, True, [-0.05]) == "TICKET_NOT_PRICED", "unmeasured")
    # L10 join tolerates the ruler's one yuan and nothing more; picks are part of it
    pub = {"rungs": [{"rung": 0, "strict_ceiling_cny": 1_000_000.0, "picks": ["a"]}]}
    leg(join_prefix([{"rung": 0, "strict_ceiling_cny": 1_000_001.0, "picks": ["a"]}], pub)["ok"],
        "1 yuan passes")
    leg(not join_prefix([{"rung": 0, "strict_ceiling_cny": 1_000_002.0, "picks": ["a"]}], pub)["ok"],
        "2 yuan fails")
    leg(not join_prefix([{"rung": 0, "strict_ceiling_cny": 1_000_000.0, "picks": ["b"]}], pub)["ok"],
        "picks join")
    # L11 the engine: a flat cost_fn is bit-identical to the scalar cost path
    idx = pd.date_range("2020-01-01", periods=400, freq="B")
    rng = np.random.RandomState(7)
    px = pd.DataFrame(100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.01, (len(idx), 8)), axis=0),
                      index=idx, columns=[f"S{i}" for i in range(8)])
    op = px.copy()
    amt = pd.DataFrame(500_000_000.0, index=idx, columns=px.columns)
    score = pd.DataFrame(rng.normal(size=(len(idx), 8)), index=idx, columns=px.columns)
    ser_a, _ = R.open_to_open_equity(px, op, amt, score, 5, 3, 0.001)
    fnb, _ = cost_fn_for(amt, 1_000_000.0, 0.0)
    ser_b, _ = R.open_to_open_equity(px, op, amt, score, 5, 3, 0.001, cost_fn=fnb)
    leg(float(np.max(np.abs((ser_a - ser_b).values))) < 1e-12, "flat cost_fn == scalar")
    # L12 with impact the same run ends lower, and 4x NAV ends lower still
    fn0, _ = cost_fn_for(amt, 1_000_000.0, 10.0)
    ser_c, _ = R.open_to_open_equity(px, op, amt, score, 5, 3, 0.001, cost_fn=fn0)
    fn4, _ = cost_fn_for(amt, 4_000_000.0, 10.0)
    ser_d, _ = R.open_to_open_equity(px, op, amt, score, 5, 3, 0.001, cost_fn=fn4)
    leg(ser_c.iloc[-1] < ser_a.iloc[-1], "impact costs something")
    leg(ser_d.iloc[-1] < ser_c.iloc[-1], "bigger NAV costs more")
    # L13 advance_row convention: fresh -> own row, paid -> one row back
    ok = pd.DataFrame({"a": [2.0, 4.0]}, index=pd.date_range("2020-01-01", periods=2))
    leg(float(advance_row(ok, pd.Timestamp("2020-01-02"), True)["a"]) == 4.0, "fresh own row")
    leg(float(advance_row(ok, pd.Timestamp("2020-01-02"), False)["a"]) == 2.0, "paid row back")

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "selftest", "render"))
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "render":
        return render_from_file()
    return run()


if __name__ == "__main__":
    sys.exit(main())
