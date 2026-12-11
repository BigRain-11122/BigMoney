"""Does the daily re-anchor keep paying when the book is bigger?

r2738 priced three holding conventions on the production candidate (8% vol
target, ~40% mean gross): published engine, daily-anchored constant weights,
drifting real book -- all paying 10bp per side. Its card wrote the boundary
down: *"the daily re-anchor is cheap because the book sits at 40%; a fully
invested book must be repriced"*. This face reprices it. The knob that sets how
much of the wallet is at work is the vol target, so the same three arms are
laddered across 4/8/12/16/24%.

Per rung:

    mean_gross          time-average scale the sizing rule hands the book
    free_pp             engine net - daily-anchored net   (what the published
                        curve gets that a real account does not)
    paid_pp             daily-anchored net - drifting-book net   (what doing
                        the work is worth AFTER paying for it)
    turnover_per_year   for the anchored arm (how much work that is)

Pre-declared verdict rule (file head, never edited after the first run):

    r(g) = paid_pp(g) / mean_gross(g)
    every rung paid_pp > 0 and max(r)/min(r) <= 1.30
        -> REANCHOR_NET_SCALES_WITH_GROSS
    any rung paid_pp <= 0
        -> REANCHOR_STOPS_PAYING_AT_SOME_GROSS
    otherwise
        -> REANCHOR_VALUE_IS_NOT_PROPORTIONAL

Invariants this face may lean on, all printed on the face:

    * at the published rung (8%) the three nets reproduce r2738 digit for digit
      (checked only when both faces share one evidence_cutoff; otherwise the
      comparison is declared skipped, not silently dropped)
    * cost=0 engine == cost=0 daily anchor, pointwise (same book, same path)
    * cost=0 real book != cost=0 anchor (drift is a different path, not a fee)
    * replay engine == engine curve, gross and net, at every rung

usage:
    python scripts/etf_book_reanchor_cost_by_gross.py run
    python scripts/etf_book_reanchor_cost_by_gross.py check
    python scripts/etf_book_reanchor_cost_by_gross.py --selftest
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_rebalance_cost_price as C

OUT = os.path.join(ROOT, "results", "etf_book_reanchor_cost_by_gross.json")
PEER = os.path.join(ROOT, "results", "etf_book_rebalance_cost_price.json")
VTS = [0.04, 0.08, 0.12, 0.16, 0.24]
PUBLISHED_VT = 0.08
CAPITAL = C.CAPITAL
REL_BAND = 1.30


def verdict_of(ladder):
    """Pre-declared rule. ladder rows carry mean_gross and paid_pp."""
    if not ladder:
        return "NO_LADDER"
    if any(r["paid_pp"] <= 0.0 for r in ladder):
        return "REANCHOR_STOPS_PAYING_AT_SOME_GROSS"
    ratios = [r["paid_pp"] / r["mean_gross"] for r in ladder if r["mean_gross"] > 0]
    if not ratios:
        return "NO_LADDER"
    if max(ratios) / min(ratios) <= REL_BAND:
        return "REANCHOR_NET_SCALES_WITH_GROSS"
    return "REANCHOR_VALUE_IS_NOT_PROPORTIONAL"


def _fit(xs, ys):
    """Least-squares slope + R^2 of paid_pp on mean gross. -1.0 slope sentinel."""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    if len(xs) < 2 or float(np.ptp(xs)) == 0.0:
        return {"slope_pp_per_unit_gross": None, "r2": None}
    m, b = np.polyfit(xs, ys, 1)
    pred = m * xs + b
    ss_res = float(np.sum((ys - pred) ** 2))
    ss_tot = float(np.sum((ys - np.mean(ys)) ** 2))
    return {"slope_pp_per_unit_gross": round(float(m), 4),
            "r2": (None if ss_tot == 0 else round(1.0 - ss_res / ss_tot, 4))}


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    op = openp[cols]
    dates = C._dates(op)

    ladder = []
    for vt in VTS:
        diag = []
        gross_pub, _ = R.open_to_open_equity(
            close[cols], openp[cols], amt[cols], sc, C.REBAL, C.N_HOLD, 0.0,
            vol_target=vt, entry_lag=1, diag=diag)
        net_pub, _ = R.open_to_open_equity(
            close[cols], openp[cols], amt[cols], sc, C.REBAL, C.N_HOLD, C.COST,
            vol_target=vt, entry_lag=1)
        decisions = C.build_decisions(diag)
        if not decisions:
            raise SystemExit("no decisions at vol_target=%r" % vt)
        mean_gross = round(float(np.mean([r["scale"] for r in decisions])), 6)

        eng_gross, _ = C.replay(decisions, dates, op, cost=0.0, mode="engine")
        eng_net, eng_turns = C.replay(decisions, dates, op, cost=C.COST, mode="engine")
        da_gross, _ = C.replay(decisions, dates, op, cost=0.0, mode="daily")
        da_net, da_turns = C.replay(decisions, dates, op, cost=C.COST, mode="daily")
        rb_gross, _ = C.replay(decisions, dates, op, cost=0.0, mode="real")
        rb_net, rb_turns = C.replay(decisions, dates, op, cost=C.COST, mode="real")

        common = eng_gross.index.intersection(gross_pub.index)
        gap_g = float(np.max(np.abs(eng_gross[common].values / gross_pub[common].values - 1.0)))
        common2 = eng_net.index.intersection(net_pub.index)
        gap_n = float(np.max(np.abs(eng_net[common2].values / net_pub[common2].values - 1.0)))
        if gap_g > 1e-9 or gap_n > 1e-9:
            raise SystemExit("REPLAY MISMATCH at vt=%r (gross %.3e net %.3e)" % (vt, gap_g, gap_n))

        # same book, same path: with no fee, "re-anchor every bar" IS the engine
        id_gap = float(np.max(np.abs(da_gross.values / eng_gross.values - 1.0)))
        if id_gap > 1e-12:
            raise SystemExit("anchor identity broken at vt=%r (%.3e)" % (vt, id_gap))
        drift_gap = float(np.max(np.abs(rb_gross.values / eng_gross.values - 1.0)))

        years = (eng_gross.index[-1] - eng_gross.index[0]).days / 365.25
        a_eng = C._arm(eng_gross, eng_net, eng_turns, years)
        a_da = C._arm(da_gross, da_net, da_turns, years)
        a_rb = C._arm(rb_gross, rb_net, rb_turns, years)
        free_pp = round((a_eng["net"]["cagr"] - a_da["net"]["cagr"]) * 100.0, 4)
        paid_pp = round((a_da["net"]["cagr"] - a_rb["net"]["cagr"]) * 100.0, 4)
        gap_pp = round((a_eng["net"]["cagr"] - a_rb["net"]["cagr"]) * 100.0, 4)
        ladder.append({
            "vol_target": vt,
            "mean_gross": mean_gross,
            "net_cagr": {"engine": a_eng["net"]["cagr"], "anchored": a_da["net"]["cagr"],
                         "real_book": a_rb["net"]["cagr"]},
            "free_pp": free_pp,
            "paid_pp": paid_pp,
            "published_minus_real_pp": gap_pp,
            "paid_cny_per_year": round(paid_pp / 100.0 * CAPITAL, 0),
            "free_cny_per_year": round(free_pp / 100.0 * CAPITAL, 0),
            "turnover_per_year": {"anchored": a_da["turnover_per_year"],
                                  "real_book": a_rb["turnover_per_year"]},
            "cost_drag_pp": {"engine": a_eng["cost_drag_pp_per_year"],
                             "anchored": a_da["cost_drag_pp_per_year"],
                             "real_book": a_rb["cost_drag_pp_per_year"]},
            "trades_per_year": {"anchored": a_da["trades_per_year"],
                                "real_book": a_rb["trades_per_year"]},
            "replay_engine_max_rel_gap": {"gross": gap_g, "net": gap_n},
            "anchor_identity_max_rel_gap_gross": id_gap,
            "drift_vs_engine_max_rel_gap_gross": drift_gap,
        })

    grosses = [r["mean_gross"] for r in ladder]
    paids = [r["paid_pp"] for r in ladder]
    freebie = [r["free_pp"] for r in ladder]
    fit_paid = _fit(grosses, paids)
    fit_free = _fit(grosses, freebie)

    peer = None
    if os.path.exists(PEER):
        pf = json.load(open(PEER, encoding="utf-8"))
        if pf.get("evidence_cutoff") == str(close.index[-1].date()):
            pub = [r for r in ladder if r["vol_target"] == PUBLISHED_VT][0]
            want = {"engine": pf["arms"]["published_engine"]["net"]["cagr"],
                    "anchored": pf["arms"]["const_daily_anchor"]["net"]["cagr"],
                    "real_book": pf["arms"]["real_book"]["net"]["cagr"]}
            diffs = {k: round(abs(pub["net_cagr"][k] - want[k]), 9) for k in want}
            peer = {"status": "COMPARED", "face": "etf_book_rebalance_cost_price",
                    "cutoff": pf["evidence_cutoff"], "abs_diff": diffs,
                    "max_abs_diff": max(diffs.values())}
        else:
            peer = {"status": "SKIPPED_CUTOFF_MOVED",
                    "face": "etf_book_rebalance_cost_price",
                    "peer_cutoff": pf.get("evidence_cutoff"),
                    "this_cutoff": str(close.index[-1].date())}

    face = {
        "schema": "etf-book-reanchor-cost-by-gross/v1",
        "evidence_cutoff": str(close.index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {"rebal": C.REBAL, "n_hold": C.N_HOLD, "entry_lag": 1,
                   "cost_per_side": C.COST, "capital_cny": CAPITAL,
                   "vol_targets": VTS, "published_vol_target": PUBLISHED_VT,
                   "members": len(cols), "flips_repaired": int(n_flip),
                   "rel_band": REL_BAND},
        "ladder": ladder,
        "fit": {"paid_pp_vs_gross": fit_paid, "free_pp_vs_gross": fit_free},
        "verdict": verdict_of(ladder),
        "peer_crosscheck": peer,
        "read": ("One decision table per rung, one open-to-open channel, one 10bp per side; "
                 "the arms differ only in what they hold between decisions and therefore "
                 "in what they must trade. mean_gross is the time-average scale the sizing "
                 "rule hands the book, so the rung with the highest mean_gross is the "
                 "closest thing this book has to 'fully invested'."),
        "sources": ["scripts/etf_book_rebalance_cost_price.py::replay/_arm (single source, imported)",
                    "scripts/etf_robust_pf.py::open_to_open_equity",
                    "scripts/etf_composite_pf.py::build_panel/build_score"],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print(json.dumps({"verdict": face["verdict"], "ladder": [
        {k: r[k] for k in ("vol_target", "mean_gross", "free_pp", "paid_pp",
                           "paid_cny_per_year", "net_cagr")} for r in ladder],
        "fit": face["fit"], "peer": peer}, ensure_ascii=False, indent=1))
    print("face -> %s" % OUT)
    return 0


def check():
    if not os.path.exists(OUT):
        print("STALE: no published face")
        return 1
    face = json.load(open(OUT, encoding="utf-8"))
    ladder = face["ladder"]
    problems = []
    if verdict_of(ladder) != face["verdict"]:
        problems.append("CHECK FAILED: verdict %r != rule %r"
                        % (face["verdict"], verdict_of(ladder)))
    for r in ladder:
        nc = r["net_cagr"]
        if nc["engine"] < nc["anchored"] - 1e-9:
            problems.append("CHECK FAILED: vt=%r anchored net above the engine" % r["vol_target"])
        if any(v < 0 for v in r["cost_drag_pp"].values()):
            problems.append("CHECK FAILED: vt=%r pays a negative cost" % r["vol_target"])
        if max(r["replay_engine_max_rel_gap"].values()) > 1e-9:
            problems.append("CHECK FAILED: vt=%r replay never proved equal to the engine"
                            % r["vol_target"])
        if r["anchor_identity_max_rel_gap_gross"] > 1e-12:
            problems.append("CHECK FAILED: vt=%r cost=0 anchor is not the same path"
                            % r["vol_target"])
        # three readings rounded to 4dp each: the arithmetic is exact, the printed
        # forms carry up to 1.5e-4 of rounding, so the tolerance is the print step
        if abs(r["free_pp"] + r["paid_pp"] - r["published_minus_real_pp"]) > 5e-4:
            problems.append("CHECK FAILED: vt=%r free+paid != published-minus-real (%+.4f%+.4f vs %+.4f)"
                            % (r["vol_target"], r["free_pp"], r["paid_pp"],
                               r["published_minus_real_pp"]))
        if r["turnover_per_year"]["anchored"] is None:
            problems.append("CHECK FAILED: vt=%r anchored arm carries no turnover" % r["vol_target"])
    g = [r["mean_gross"] for r in ladder]
    if any(b < a - 1e-9 for a, b in zip(g, g[1:])):
        problems.append("CHECK FAILED: mean gross not monotone in the vol target")
    peer = face.get("peer_crosscheck") or {}
    if peer.get("status") == "COMPARED" and peer.get("max_abs_diff", 1.0) > 1e-6:
        problems.append("CHECK FAILED: published rung disagrees with r2738 by %r"
                        % peer.get("max_abs_diff"))
    if problems:
        for p in problems:
            print(p)
        return 1
    print("check OK: verdict=%s rungs=%d gross %.2f..%.2f paid_pp %+.4f..%+.4f "
          "free_pp %+.4f..%+.4f peer=%s"
          % (face["verdict"], len(ladder), g[0], g[-1],
             min(r["paid_pp"] for r in ladder), max(r["paid_pp"] for r in ladder),
             min(r["free_pp"] for r in ladder), max(r["free_pp"] for r in ladder),
             peer.get("status", "ABSENT")))
    return 0


def selftest():
    ok = 0
    fail = []
    decisions, dates, op = C._synthetic("ramp")

    # L1: with no fee, "re-anchor every bar" and "re-anchor at decisions" are the
    # same path -- if these ever diverge the three arms are not one book.
    eng_g, _ = C.replay(decisions, dates, op, cost=0.0, mode="engine")
    da_g, _ = C.replay(decisions, dates, op, cost=0.0, mode="daily")
    if float(np.max(np.abs(da_g.values / eng_g.values - 1.0))) < 1e-12:
        ok += 1
    else:
        fail.append("L1 cost=0 anchor is not the engine path")

    # L2: the drifting book is a different path even with no fee -- the arms differ
    # because of what they hold, not only because of what they pay.
    rb_g, _ = C.replay(decisions, dates, op, cost=0.0, mode="real")
    if float(np.max(np.abs(rb_g.values / eng_g.values - 1.0))) > 1e-9:
        ok += 1
    else:
        fail.append("L2 drift path identical to the anchored path at cost=0")

    # L3: free + paid == published - real, on synthetic numbers (one arithmetic).
    eng_n, _ = C.replay(decisions, dates, op, cost=C.COST, mode="engine")
    da_n, _ = C.replay(decisions, dates, op, cost=C.COST, mode="daily")
    rb_n, _ = C.replay(decisions, dates, op, cost=C.COST, mode="real")
    f = float(eng_n.iloc[-1] / da_n.iloc[-1] - 1.0)
    p = float(da_n.iloc[-1] / rb_n.iloc[-1] - 1.0)
    tot = float(eng_n.iloc[-1] / rb_n.iloc[-1] - 1.0)
    if abs((1.0 + f) * (1.0 + p) - (1.0 + tot)) < 1e-12:
        ok += 1
    else:
        fail.append("L3 free/paid do not multiply to published-minus-real")

    # L4: verdict arms -- all four branches incl. the band edge.
    base = [{"mean_gross": 0.4, "paid_pp": 0.07}, {"mean_gross": 0.8, "paid_pp": 0.14}]
    if verdict_of(base) == "REANCHOR_NET_SCALES_WITH_GROSS":
        ok += 1
    else:
        fail.append("L4a proportional ladder not recognised")
    if verdict_of([{"mean_gross": 0.4, "paid_pp": 0.07},
                   {"mean_gross": 0.8, "paid_pp": -0.01}]) == "REANCHOR_STOPS_PAYING_AT_SOME_GROSS":
        ok += 1
    else:
        fail.append("L4b negative rung not recognised")
    if verdict_of([{"mean_gross": 0.4, "paid_pp": 0.07},
                   {"mean_gross": 0.8, "paid_pp": 0.35}]) == "REANCHOR_VALUE_IS_NOT_PROPORTIONAL":
        ok += 1
    else:
        fail.append("L4c out-of-band ratio not recognised")
    if verdict_of([]) == "NO_LADDER":
        ok += 1
    else:
        fail.append("L4d empty ladder not flagged")

    # L5: the fit reads a known line exactly, and refuses a degenerate ladder.
    fit = _fit([0.4, 0.8], [0.07, 0.14])
    if fit["slope_pp_per_unit_gross"] == 0.175 and fit["r2"] == 1.0:
        ok += 1
    else:
        fail.append("L5a fit read %r" % (fit,))
    if _fit([0.5, 0.5], [0.1, 0.2])["slope_pp_per_unit_gross"] is not None:
        fail.append("L5b degenerate ladder produced a slope")
    else:
        ok += 1

    # L6: a half-size book pays half the entry fee -- the scale the ladder keys on
    # is really the size of the cheque, not a label.
    half = [dict(x, scale=0.5) for x in decisions]
    _h_g, h_t = C.replay(half, dates, op, cost=C.COST, mode="engine")
    _f_g, f_t = C.replay(decisions, dates, op, cost=C.COST, mode="engine")
    if abs(h_t[0] - 0.5) < 1e-12 and abs(f_t[0] - 1.0) < 1e-12:
        ok += 1
    else:
        fail.append("L6 entry fee does not follow the scale (%r/%r)" % (h_t[0], f_t[0]))

    # L7: money conversion is the face's own arithmetic, not a second convention.
    v = 0.25
    if abs(round(v / 100.0 * 20_000_000.0, 0) - 50_000.0) < 1e-9:
        ok += 1
    else:
        fail.append("L7 money conversion off")

    # Л8: the ladder key must be monotone in a constructed ladder, and the check
    # must catch one that is not.
    mono = [{"mean_gross": 0.2}, {"mean_gross": 0.4}, {"mean_gross": 0.6}]
    bad = [{"mean_gross": 0.2}, {"mean_gross": 0.6}, {"mean_gross": 0.4}]
    good = all(b["mean_gross"] >= a["mean_gross"] for a, b in zip(mono, mono[1:]))
    caught = any(b["mean_gross"] < a["mean_gross"] for a, b in zip(bad, bad[1:]))
    if good and caught:
        ok += 1
    else:
        fail.append("L8 monotone guard is blind")

    print("selftest %d/%d PASS" % (ok, ok + len(fail)))
    for f_ in fail:
        print(" FAIL", f_)
    return 0 if not fail else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "--selftest":
        return selftest()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    print("usage: run | check | --selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
