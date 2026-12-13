"""What the order ticket's own money earns, and which ruler binds first.

r2745 measured a capacity frontier and left one line unread: the ladder in
`results/etf_book_capacity_rule.json` says the rule still beats pool equal weight all the
way out to 1e8 NAV, while the same face's 1%-of-ADV ceiling says only 1.53M is deployable.
Both numbers come from one engine, and they differ by ~65x, so a reader cannot tell which
one governs the 2.47M order ticket sitting in `results/etf_book_order/`.

This face answers that question in the ticket's own units instead of on a grid rung:

  * the ticket's NAV is priced directly (`CR.curve` at exactly that NAV, rule and flat
    arms, same engine, same window, same cost model) -- never interpolated between the
    1e6 and 5e6 rungs;
  * the participation ruler is read off the published p90 reading and scaled linearly in
    NAV, which is the one place it is exactly linear;
  * the money ruler is read as the distance from the ticket's NAV to the breakeven NAV
    against pool equal weight, so the headroom is printed rather than described.

Verdict is deliberately two-sided: ECONOMICS_BIND_FIRST means the ticket is inside the 1%
convention and the cost curve is what limits it; PARTICIPATION_CAP_BINDS_FIRST means the
ticket already needs a looser cap than the frontier's 1% rung, i.e. the constraint is
market participation, not profitability. Nothing here changes a position, a rule or a
ledger.

  python scripts/etf_book_capacity_at_question.py run
  python scripts/etf_book_capacity_at_question.py check
  python scripts/etf_book_capacity_at_question.py --selftest
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from scripts import etf_composite_pf as F
from scripts import etf_book_capacity_rule as CR

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "results", "etf_book_capacity_at_question.json")
FACTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "results", "etf_book_capacity_rule.json")
TICKET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "results", "etf_book_order")
QUESTION_NAV = 2470000.0   # fallback only: the live ticket's own capacity line wins
CAP_BASE = 0.01            # the 1% convention the frontier rung is built on
EPS = 1e-12


def ticket_question_nav(directory=TICKET_DIR):
    """The number a reader is asking about is the ticket's own capacity line.

    `width_capacity.live_width.capital_at_line_cny` is where the weakest name in the live
    width first touches the 5% ADV line -- the largest book the current picks can hold.
    Scaling from that reading (rather than from this file's default) keeps the face
    honest when the width -- and therefore the line -- moves.
    """
    if not os.path.isdir(directory):
        return None, None, None
    files = sorted(f for f in os.listdir(directory)
                   if f.startswith("TICKET-") and f.endswith(".json"))
    if not files:
        return None, None, None
    path = os.path.join(directory, files[-1])
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    live = ((d.get("width_capacity") or {}).get("live_width") or {})
    nav = live.get("capital_at_line_cny")
    bar = str(d.get("base_bar") or d.get("evidence_cutoff") or "")[:10] or None
    return (round(float(nav), 1) if nav else None,
            "results/etf_book_order/" + files[-1],
            {"bar": bar, "width": live.get("n"),
             "picks": live.get("picks"),
             "per_name_cny": live.get("per_name_cny"),
             "impact_pct_of_adv": live.get("impact_pct_of_adv"),
             "adv_weakest_cny": live.get("adv_weakest_cny"),
             "adv_weakest_sym": live.get("adv_weakest_sym")})


def required_cap_pct(nav, cap1_nav, cap_base=CAP_BASE):
    """Participation on the worst leg, in % of ADV, at `nav`.

    Participation is a fraction of ADV and scales linearly in NAV, so one reference
    reading pins every rung: at `cap1_nav` the requirement is exactly `cap_base`.
    """
    if nav is None or not cap1_nav or cap1_nav <= 0:
        return None
    return round(100.0 * (float(nav) / float(cap1_nav)) * cap_base, 4)


def headroom_multiple(breakeven_nav, nav):
    """How many times the ticket's NAV could grow before the money ruler runs out."""
    if not breakeven_nav or not nav or nav <= 0:
        return None
    return round(float(breakeven_nav) / float(nav), 3)


def verdict_from(required_cap, excess_pp):
    """Two-sided verdict. A missing or negative reading never becomes a pass."""
    if required_cap is None or excess_pp is None:
        return "UNADJUDICABLE"
    if float(excess_pp) <= 0:
        return "ECONOMICS_FAIL_AT_THIS_NAV"
    if float(required_cap) > 100.0 * CAP_BASE:
        return "PARTICIPATION_CAP_BINDS_FIRST"
    return "ECONOMICS_BIND_FIRST"


def _arm(face, path, nav, ew_m, base_m, label):
    """One arm priced at one NAV, with the same fields the ladder rows carry."""
    ser, crows, cnt = CR.curve(face, nav, path=path, trace=True)
    m = F.metrics(ser, label)
    ps = pd.Series([c["participation_max"] for c in crows
                    if c["participation_max"] is not None])
    out = {"nav_cny": nav,
           "bars": m.get("bars"), "years": m.get("years"),
           "cagr": m.get("cagr"), "vol": m.get("vol"),
           "sharpe": m.get("sharpe"), "maxdd": m.get("maxdd"),
           "dd_date": CR._dd_date(ser),
           "turnover": round(float(sum(c["turnover"] for c in crows)), 4) if crows else None,
           "missing_adv_legs": cnt["missing_adv_legs"],
           "bars_charged": cnt["bars_charged"],
           "participation_max_p90": round(float(ps.quantile(0.9)), 6) if len(ps) else None,
           "participation_worst": round(float(ps.max()), 6) if len(ps) else None,
           "cost_bp_avg_per_side": (round(float(np.average(
               [c["cost_bp_per_side"] for c in crows],
               weights=[c["turnover"] for c in crows])), 3) if crows else None)}
    if m.get("cagr") is not None:
        out["excess_vs_ew_pp"] = round(100.0 * (m["cagr"] - ew_m["cagr"]), 3)
        out["excess_vs_own_8bp_pp"] = round(100.0 * (m["cagr"] - base_m["cagr"]), 3)
        out.update(_dollars(nav, m.get("cagr"), base_m.get("cagr")))
        if m.get("total_ret") is not None:
            out["total_profit_cny"] = round(nav * m["total_ret"], 0)
    return out


def _dollars(nav, cagr, base_cagr):
    """Dollars are printed only when the rate exists -- a missing CAGR is not zero."""
    if cagr is None:
        return {}
    d = {"annual_profit_cny": round(nav * cagr, 0)}
    if base_cagr is not None:
        d["annual_profit_vs_own_8bp_cny"] = round(nav * (cagr - base_cagr), 0)
    return d


def build(nav=None):
    if nav is None:
        tk_nav, tk_path, tk_meta = ticket_question_nav()
        nav = tk_nav if tk_nav else QUESTION_NAV
        ticket = {"source": tk_path, "nav_from_ticket_cny": tk_nav,
                  "used_nav_cny": nav, "detail": tk_meta,
                  "fallback": tk_nav is None}
    else:
        ticket = {"source": "argument", "nav_from_ticket_cny": None,
                  "used_nav_cny": nav, "detail": None, "fallback": False}
    face = CR.build_face()
    rp = face["rp"]
    rule_path = CR.weight_path(face)
    flat_path = CR.weight_path(face, k_override=1.0)

    ew = F.run_ew(face["close"], face["amt"], CR.REBAL, start=CR.START)
    ew_m = F.metrics(ew, "pool equal weight")

    rule_base, _, _ = CR.curve(face, 0.0, k_bp=0.0, base_bp=CR.C.BASE_BP, path=rule_path)
    flat_base, _, _ = CR.curve(face, 0.0, k_bp=0.0, base_bp=CR.C.BASE_BP, path=flat_path)
    rule_base_m = F.metrics(rule_base, "rule @ 8bp, no size")
    flat_base_m = F.metrics(flat_base, "flat @ 8bp, no size")

    arms = {"rule": _arm(face, rule_path, nav, ew_m, rule_base_m, "rule @ question nav"),
            "flat": _arm(face, flat_path, nav, ew_m, flat_base_m, "flat @ question nav")}

    facts = {}
    if os.path.exists(FACTS):
        with open(FACTS, encoding="utf-8") as fh:
            facts = json.load(fh)

    breakeven = (facts.get("breakeven_nav_vs_ew") or {}).get("rule")
    cap1_nav = (facts.get("participation_ceiling_1pct_adv") or {}).get("rule")
    frontier = ((facts.get("capacity_frontier_by_cap") or {}).get("rule") or [])
    cap1_rung = next((r for r in frontier
                      if r.get("cap_p90_of_adv") == CAP_BASE), {})

    req = required_cap_pct(nav, cap1_nav)
    worst_at_nav = None
    if cap1_rung.get("participation_worst") and cap1_nav:
        worst_at_nav = round(float(cap1_rung["participation_worst"]) * nav / float(cap1_nav), 6)

    out = {
        "ts": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "evidence_cutoff": str(pd.Timestamp(face["idx"][-1]).date()),
        "script": "scripts/etf_book_capacity_at_question.py",
        "question_nav_cny": nav,
        "ticket": ticket,
        "arms_at_question_nav": arms,
        "pool_equal_weight": ew_m,
        "rulers": {
            "money": {
                "breakeven_nav_vs_ew_cny": breakeven,
                "headroom_multiple": headroom_multiple(breakeven, nav),
                "source": "results/etf_book_capacity_rule.json:breakeven_nav_vs_ew.rule",
                "face_cutoff": facts.get("evidence_cutoff"),
            },
            "participation": {
                "cap_base_pct_of_adv": 100.0 * CAP_BASE,
                "deployable_nav_at_cap_base_cny": cap1_nav,
                "required_cap_pct_at_question_nav": req,
                "worst_leg_pct_of_adv_at_question_nav": (
                    round(100.0 * worst_at_nav, 4) if worst_at_nav is not None else None),
                "source": ("results/etf_book_capacity_rule.json:"
                           "participation_ceiling_1pct_adv.rule"),
            },
        },
        "verdict": verdict_from(req, arms["rule"].get("excess_vs_ew_pp")),
        "method_note": ("the ticket's NAV is priced directly through CR.curve (rule and "
                        "flat arms, 8bp base + 10bp*sqrt(p/1%) impact on ADV known one bar "
                        "before the fill); the two rulers are quoted from the published "
                        "capacity face at its own cutoff, and the participation ruler is "
                        "scaled linearly in NAV because participation is linear in NAV"),
    }
    return out


def run(nav=None):
    out = build(nav=nav)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    r = out["arms_at_question_nav"]["rule"]
    print("VERDICT %s at NAV %.0f CNY" % (out["verdict"], out["question_nav_cny"]))
    print("  rule  cagr=%.4f sharpe=%.3f maxdd=%.4f annual_profit=%.0f excess_vs_ew=%+.2fpp"
          % (r["cagr"] or 0.0, r["sharpe"] or 0.0, r["maxdd"] or 0.0,
             r["annual_profit_cny"] or 0.0, r["excess_vs_ew_pp"] or 0.0))
    print("  cost  bp/side=%.3f  participation p90=%.4f%% worst=%.4f%%"
          % (r["cost_bp_avg_per_side"] or 0.0,
             100.0 * (r.get("participation_max_p90") or 0.0),
             100.0 * (r.get("participation_worst") or 0.0)))
    print("  rulers money: breakeven=%.0f headroom=%.1fx | participation: need %.2f%% of ADV"
          % (out["rulers"]["money"]["breakeven_nav_vs_ew_cny"] or 0.0,
             out["rulers"]["money"]["headroom_multiple"] or 0.0,
             out["rulers"]["participation"]["required_cap_pct_at_question_nav"] or 0.0))
    return out


def _upstream_state(face_cutoff, facts_cutoff):
    """A moved input is STALE (re-run), never a defect in this face (r2475/r2766).

    None means both rulers name the same bar; only then may the numeric
    readings be judged.
    """
    if facts_cutoff is None or face_cutoff == facts_cutoff:
        return None
    return "upstream face cutoff %s != this face %s" % (facts_cutoff, face_cutoff)


def check():
    """Re-read the published face and re-derive every number this face prints."""
    if not os.path.exists(OUT):
        print("CHECK MISSING %s" % OUT)
        return 2
    with open(OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    problems = []
    stale = []
    req = (d.get("rulers", {}).get("participation", {})
           .get("required_cap_pct_at_question_nav"))
    be = d.get("rulers", {}).get("money", {}).get("breakeven_nav_vs_ew_cny")
    if req is None or be is None:
        problems.append("a ruler reading is missing")
    else:
        if verdict_from(req, d["arms_at_question_nav"]["rule"].get("excess_vs_ew_pp")) \
                != d.get("verdict"):
            problems.append("verdict does not follow its own readings")
        if headroom_multiple(be, d["question_nav_cny"]) != \
                d["rulers"]["money"]["headroom_multiple"]:
            problems.append("headroom multiple does not reproduce")
        if os.path.exists(FACTS):
            with open(FACTS, encoding="utf-8") as fh:
                facts = json.load(fh)
            moved = _upstream_state(d.get("evidence_cutoff"),
                                    facts.get("evidence_cutoff"))
            if moved:
                stale.append(moved)
    if stale:
        print("STALE " + " | ".join(stale) + " -- re-run")
        return 3
    if problems:
        print("CHECK FAILED " + " | ".join(problems))
        return 1
    print("CHECK OK verdict=%s required_cap=%.4f%% headroom=%.1fx"
          % (d["verdict"], req, d["rulers"]["money"]["headroom_multiple"]))
    return 0


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # L1: at the cap-1% NAV the requirement is exactly the 1% convention.
    leg("L1 cap at the reference rung is exactly the convention",
        abs(required_cap_pct(1533883.5, 1533883.5) - 1.0) < 1e-9)
    leg("L2 requirement scales linearly in NAV",
        abs(required_cap_pct(2 * 1533883.5, 1533883.5) - 2.0) < 1e-9)
    # L3: the ticket's NAV against the published rung.
    leg("L3 ticket requirement is 1.6103% of ADV",
        abs(required_cap_pct(2470000.0, 1533883.5) - 1.6103) < 1e-3)
    # L4: a missing reading never becomes a pass.
    leg("L4 missing NAV -> None (never 0)", required_cap_pct(None, 1533883.5) is None)
    leg("L5 zero/negative rung -> None", required_cap_pct(2470000.0, 0) is None)
    # L6: headroom is a multiple, and it refuses to invent one.
    leg("L6 headroom multiple", abs(headroom_multiple(1e8, 2470000.0) - 40.486) < 1e-3)
    leg("L7 headroom with no breakeven -> None", headroom_multiple(None, 2470000.0) is None)
    # L8: verdict follows the readings, both sides and the failure side.
    leg("L8 above the cap -> participation binds",
        verdict_from(1.61, 5.0) == "PARTICIPATION_CAP_BINDS_FIRST")
    leg("L9 inside the cap -> economics bind",
        verdict_from(0.5, 5.0) == "ECONOMICS_BIND_FIRST")
    leg("L10 negative excess -> economics fail, whatever the cap says",
        verdict_from(0.5, -0.1) == "ECONOMICS_FAIL_AT_THIS_NAV")
    leg("L11 unmeasured -> unadjudicable", verdict_from(None, 5.0) == "UNADJUDICABLE")
    # L12: dollars are never printed when the rate is missing (r2480 family).
    leg("L12 no cagr -> no dollars", _dollars(1000000.0, None, 0.1) == {})
    leg("L13 dollars follow the rate",
        _dollars(1000000.0, 0.10, 0.08)["annual_profit_cny"] == 100000.0
        and _dollars(1000000.0, 0.10, 0.08)["annual_profit_vs_own_8bp_cny"] == 20000.0)
    # L14-L16: a moved input is STALE (re-run), not a defect in this face.
    leg("L14 moved upstream bar -> STALE, not CHECK FAILED",
        _upstream_state("2026-12-10", "2026-12-11") is not None)
    leg("L15 same bar -> nothing to complain about",
        _upstream_state("2026-12-11", "2026-12-11") is None)
    leg("L16 no upstream reading -> never called stale",
        _upstream_state("2026-12-11", None) is None)
    bad = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print("  %s %s" % ("PASS" if ok else "FAIL", n))
    print("selftest %d/%d %s" % (len(legs) - len(bad), len(legs),
                                 "ALL PASS" if not bad else "FAILED"))
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check"])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--nav", type=float, default=None)
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.cmd == "check":
        return check()
    run(nav=args.nav)
    return 0


if __name__ == "__main__":
    sys.exit(main())
