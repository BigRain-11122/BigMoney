"""Does a no-trade band (hysteresis) on the ETF book's top-5 rule buy back its own cost?

WHY THIS FACE EXISTS
--------------------
The production candidate trades 5 names every 20 bars and pays 10bp per unit of turnover.
The classic answer to "my top-n rule churns at the rank boundary" is a no-trade band: keep
an incumbent unless a challenger is *clearly* better, i.e. unless the incumbent has fallen
below rank `n_hold + slack`. The engine already exposes `select_hook(row, held, n, d)` for
exactly this ("a hysteresis buffer that needs to see the incumbent book"), so this face is
purely additive: no engine edit, no shared-face edit.

WHAT IS FROZEN BEFORE THE RUN (declared, not fitted)
----------------------------------------------------
book        : bond-free universe (equity + commodity + convertible), the nobond production
              candidate's own universe and score (etf_composite_pf.build_score), n_hold=5,
              rebal=20, cost=10bp, vol_target=0.08, entry_lag=1 (the delivery caliber).
arms        : slack in {0,1,2,3,5,8} -- keep an incumbent while its rank < n_hold + slack.
decision line (frozen, closed intervals):
              BAND_PAYS  iff turnover cut >= 20.0%  AND full-window CAGR is not worse by
                         more than 0.10pp AND OOS (2024+) CAGR is not worse by more than
                         0.25pp.
              BAND_COSTS otherwise, when the band moved at least 5% of turnover.
              BAND_TOO_SMALL if it did not even move 5% of turnover.
identity leg: slack=0 must reproduce select_hook=None bit-for-bit (the hook plumbing must
              not move the book). Asserted, not assumed.

HONEST LIMITS: turnover is the engine's own mean per rebalance; the band cannot be tested
on the 2020-2023 phase alone as a stand-alone book; and a band that keeps a name through a
collapse shows up as a worse maxdd, which is printed, not argued away.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

IS_END = "2023-12-31"
START = "2020-01-01"
REBAL, N_HOLD, COST, VOL_TARGET = 20, 5, 0.0010, 0.08
SLACKS = (0, 1, 2, 3, 5, 8)
TURN_CUT_LINE = 0.20          # frozen adoption line
CAGR_GIVE_FULL = 0.10         # pp the band may cost on the full window
CAGR_GIVE_OOS = 0.25          # pp the band may cost out of sample
TOO_SMALL = 0.05              # below this turnover cut the band is a naming change
OUT = os.path.join("results", "etf_book_no_trade_band.json")


def rank_band(slack):
    """Keep incumbents while their rank < n_hold + slack; fill the rest from the top."""
    if slack < 0:
        raise ValueError("slack must be >= 0")

    def hook(row, held_names, n_hold, d):
        order = list(row.sort_values(ascending=False).index)
        if len(order) < n_hold:
            raise ValueError("rank_band got %d eligible names, needs %d" % (len(order), n_hold))
        rank = {s: i for i, s in enumerate(order)}
        keep = [s for s in held_names if s in rank and rank[s] < n_hold + slack]
        keep = sorted(keep, key=lambda s: rank[s])[:n_hold]
        fill = [s for s in order if s not in keep][: n_hold - len(keep)]
        picks = keep + fill
        if len(picks) != n_hold or len(set(picks)) != n_hold:
            raise ValueError("rank_band returned %d names (%d unique)" % (len(picks), len(set(picks))))
        return picks

    return hook


def band_verdict(turn_cut, cagr_give_full_pp, cagr_give_oos_pp):
    """Frozen decision line. Closed intervals; nothing but these three numbers decides."""
    if turn_cut < TOO_SMALL:
        return "BAND_TOO_SMALL"
    if cagr_give_full_pp > CAGR_GIVE_FULL or cagr_give_oos_pp > CAGR_GIVE_OOS:
        return "BAND_COSTS"
    if turn_cut >= TURN_CUT_LINE:
        return "BAND_PAYS"
    return "BAND_MOVES_TURNOVER_BUT_UNDER_LINE"


def cost_pp_per_year(turnover):
    """Per-year cost in pp: mean turnover x cost x (252/rebal) bars."""
    return turnover * COST * (252.0 / REBAL) * 100.0


def run_book(close, openp, amt, sc, hook, entry_lag=1):
    ser, turn = R.open_to_open_equity(close, openp, amt, sc, REBAL, N_HOLD, COST,
                                      vol_target=VOL_TARGET, entry_lag=entry_lag,
                                      select_hook=hook)
    return ser, float(turn)


def year_table(ser):
    out = {}
    for y, sl in ser.groupby(ser.index.year):
        if len(sl) < 20:
            continue
        out[int(y)] = round(float(sl.iloc[-1] / sl.iloc[0] - 1.0) * 100.0, 2)
    return out


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)
    sc = E.build_score(close[cols], amt[cols], feats)
    c, o, a = close[cols], openp[cols], amt[cols]

    base_ser, base_turn = run_book(c, o, a, sc, None)
    # every cut/pp printed below is derived from the PUBLISHED precision (6dp), so the
    # check leg can re-derive it from the face alone (r2708: read drift at the published
    # precision, do not let rounding look like a real move)
    base_turn = round(base_turn, 6)
    base = A.stats2(base_ser, "band_base")
    base_is = A.stats2(base_ser[base_ser.index <= IS_END], "band_base_is")
    base_oos = A.stats2(base_ser[base_ser.index > IS_END], "band_base_oos")
    print("base cagr=%.4f turn=%.3f" % (base.get("cagr") or 0.0, base_turn), flush=True)

    arms, identity = [], None
    for slack in SLACKS:
        ser, turn = run_book(c, o, a, sc, rank_band(slack))
        turn = round(turn, 6)
        m = A.stats2(ser, "band_slack%d" % slack)
        is_ = A.stats2(ser[ser.index <= IS_END], "band_slack%d_is" % slack)
        oos = A.stats2(ser[ser.index > IS_END], "band_slack%d_oos" % slack)
        turn_cut = 1.0 - (turn / base_turn) if base_turn else 0.0
        give_full = ((base.get("cagr") or 0.0) - (m.get("cagr") or 0.0)) * 100.0
        give_oos = ((base_oos.get("cagr") or 0.0) - (oos.get("cagr") or 0.0)) * 100.0
        row = {
            "slack": slack,
            "cagr": m.get("cagr"), "sharpe": m.get("sharpe"), "maxdd": m.get("maxdd"),
            "is": {"cagr": is_.get("cagr"), "sharpe": is_.get("sharpe"), "maxdd": is_.get("maxdd")},
            "oos": {"cagr": oos.get("cagr"), "sharpe": oos.get("sharpe"), "maxdd": oos.get("maxdd")},
            "turnover": round(turn, 6),
            "turnover_cut": round(turn_cut, 6),
            "cost_pp_yr": round(cost_pp_per_year(turn), 3),
            "cost_saved_pp_yr": round(cost_pp_per_year(base_turn) - cost_pp_per_year(turn), 3),
            "cagr_give_full_pp": round(give_full, 4),
            "cagr_give_oos_pp": round(give_oos, 4),
            "money_forgone_at_1m_cny_yr": round(give_full * 10000.0, 2),
            "verdict": band_verdict(turn_cut, give_full, give_oos),
            "years": year_table(ser),
        }
        arms.append(row)
        if slack == 0:
            same = bool(np.allclose(base_ser.to_numpy(), ser.to_numpy(), rtol=0, atol=1e-12))
            identity = {"slack0_equals_plain_top5": same,
                        "max_abs_diff": float(np.max(np.abs(base_ser.to_numpy() - ser.to_numpy())))
                        if len(ser) == len(base_ser) else None}
            if not same:
                raise SystemExit("IDENTITY FAIL: slack=0 hook moved the book")
        print("%-11s cagr=%7.4f shp=%5.3f mdd=%7.4f turn=%.3f cut=%5.1f%% give=%6.2fpp %s"
              % ("slack=%d" % slack, m.get("cagr") or 0.0, m.get("sharpe") or 0.0,
                 m.get("maxdd") or 0.0, turn, turn_cut * 100.0, give_full, row["verdict"]),
              flush=True)

    paying = [r for r in arms if r["verdict"] == "BAND_PAYS"]
    best = min(arms, key=lambda r: r["cagr_give_full_pp"]) if arms else None
    overall = "NO_TRADE_BAND_PAYS" if paying else "NO_TRADE_BAND_DOES_NOT_PAY"
    best_pay = max(paying, key=lambda r: r["turnover_cut"]) if paying else None

    live = sc.index[-1]
    s = sc.loc[live].dropna()
    live_picks = [(sym, round(float(v), 3)) for sym, v in s.nlargest(N_HOLD).items()]

    face = {
        "face": "etf_book_no_trade_band",
        "generated_by": "scripts/etf_book_no_trade_band.py",
        "machine": "bm-c",
        "evidence_cutoff": str(close.index[-1].date()),
        "panel_first_bar": str(close.index[0].date()),
        "universe": {"name": "bond-free (equity+commodity+convertible)",
                     "names": len(cols), "cls_counts": {k: sum(1 for x in cols if cls[x] == k)
                                                       for k in want}},
        "engine": "etf_robust_pf.open_to_open_equity (select_hook path; no engine edit)",
        "caliber": {"rebal": REBAL, "n_hold": N_HOLD, "cost_side": COST, "vol_target": VOL_TARGET,
                    "entry_lag": 1, "execution": "decision on close, held from next open"},
        "prereg": {"frozen_arms": list(SLACKS), "turnover_cut_line": TURN_CUT_LINE,
                   "cagr_give_full_pp": CAGR_GIVE_FULL, "cagr_give_oos_pp": CAGR_GIVE_OOS,
                   "too_small": TOO_SMALL,
                   "statement": "arms and the three-gate line were fixed before the run; "
                                "no reading of sharpe moves the verdict"},
        "baseline": {"label": "band_base", "cagr": base.get("cagr"), "sharpe": base.get("sharpe"),
                     "maxdd": base.get("maxdd"), "turnover": round(base_turn, 6),
                     "cost_pp_yr": round(cost_pp_per_year(base_turn), 3),
                     "is": {"cagr": base_is.get("cagr"), "sharpe": base_is.get("sharpe"),
                            "maxdd": base_is.get("maxdd")},
                     "oos": {"cagr": base_oos.get("cagr"), "sharpe": base_oos.get("sharpe"),
                             "maxdd": base_oos.get("maxdd")},
                     "years": year_table(base_ser)},
        "arms": arms,
        "identity": identity,
        "verdict": overall,
        "paying_arms": [r["slack"] for r in paying],
        "best_paying_arm": best_pay,
        "cheapest_cagr_arm": best,
        "live_picks": live_picks,
        "live_date": str(live.date()),
        "notes": [
            "turnover is the engine's own mean per rebalance (one-sided weight change)",
            "cost_pp_yr converts that turnover into pp per year at the declared cost side",
            "a band that keeps a name through a collapse shows up in maxdd, printed per arm",
        ],
    }
    os.makedirs("results", exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    print("VERDICT", overall, "paying", face["paying_arms"],
          "best", best_pay["slack"] if best_pay else None, flush=True)
    print("wrote", OUT, flush=True)


# ---------------------------------------------------------------- selftest / check
def selftest():
    legs = []

    def ok(name, cond):
        legs.append((name, bool(cond)))
        print("%-52s %s" % (name, "PASS" if cond else "FAIL"), flush=True)

    row = pd.Series({"A": 9.0, "B": 8.0, "C": 7.0, "D": 6.0, "E": 5.0, "F": 4.5, "G": 4.0})
    ok("L1 slack0 == plain top5", rank_band(0)(row, [], 5, None) == ["A", "B", "C", "D", "E"])
    # the hook must ALWAYS return n_hold names: kept incumbents first, then the best
    # non-incumbents fill the rest (weights are equal, so the order is cosmetic)
    ok("L2 slack0 keeps incumbents ranked<=5 and fills the slots",
       rank_band(0)(row, ["A", "C", "E"], 5, None) == ["A", "C", "E", "B", "D"])
    # an incumbent ranked 6th survives a slack=1 band, a slack=0 band must drop it
    ok("L3a slack0 drops the 6th-ranked incumbent",
       rank_band(0)(row, ["A", "B", "C", "D", "F"], 5, None) == ["A", "B", "C", "D", "E"])
    ok("L3b slack1 keeps the 6th-ranked incumbent",
       rank_band(1)(row, ["A", "B", "C", "D", "F"], 5, None) == ["A", "B", "C", "D", "F"])
    ok("L3c slack2 keeps the 7th-ranked incumbent",
       sorted(rank_band(2)(row, ["B", "C", "D", "E", "G"], 5, None)) == ["B", "C", "D", "E", "G"])
    ok("L4 a name absent from the row is not kept",
       rank_band(9)(row, ["ZZ"], 5, None) == ["A", "B", "C", "D", "E"])
    # a name whose score went NaN is not in `row` at all -> same path as L4
    ok("L5 keep is capped at n_hold (never grows the book)",
       rank_band(99)(row, ["A", "B", "C", "D", "E", "F", "G"], 5, None) == ["A", "B", "C", "D", "E"])
    ok("L6 ties break deterministically (index order)",
       rank_band(0)(pd.Series({"X": 5.0, "Y": 5.0, "Z": 5.0}), [], 2, None) == ["X", "Y"])
    ok("L7 negative slack refused", _raises(lambda: rank_band(-1)))
    ok("L8 too few names refused",
       _raises(lambda: rank_band(0)(pd.Series({"A": 1.0}), [], 5, None)))

    # decision line, closed at both ends
    ok("L9 cut 0.1999 under the line -> not PAYS", band_verdict(0.1999, 0.0, 0.0)
       == "BAND_MOVES_TURNOVER_BUT_UNDER_LINE")
    ok("L10 cut exactly 0.20 -> PAYS", band_verdict(0.20, 0.0, 0.0) == "BAND_PAYS")
    ok("L11 full-window give exactly 0.10pp -> PAYS", band_verdict(0.5, 0.10, 0.0) == "BAND_PAYS")
    ok("L12 full-window give 0.1001pp -> COSTS", band_verdict(0.5, 0.1001, 0.0) == "BAND_COSTS")
    ok("L13 OOS give exactly 0.25pp -> PAYS", band_verdict(0.5, 0.0, 0.25) == "BAND_PAYS")
    ok("L14 OOS give 0.2501pp -> COSTS", band_verdict(0.5, 0.0, 0.2501) == "BAND_COSTS")
    ok("L15 cut 0.049 -> TOO_SMALL", band_verdict(0.049, 0.0, 0.0) == "BAND_TOO_SMALL")
    ok("L16 cut 0.05 not too small",
       band_verdict(0.05, 0.0, 0.0) == "BAND_MOVES_TURNOVER_BUT_UNDER_LINE")

    # cost arithmetic on a hand fixture: turn 1.0, 10bp, 12.6 rebalances/yr
    ok("L17 cost pp/yr fixture", abs(cost_pp_per_year(1.0) - 1.0 * 0.0010 * 12.6 * 100.0) < 1e-9)
    ok("L18 cost is linear in turnover", abs(cost_pp_per_year(0.5) * 2 - cost_pp_per_year(1.0)) < 1e-9)

    n_ok = sum(1 for _, v in legs if v)
    print("SELFTEST %d/%d" % (n_ok, len(legs)), flush=True)
    return 0 if n_ok == len(legs) else 1


def _raises(fn):
    try:
        fn()
    except Exception:
        return True
    return False


def check():
    if not os.path.exists(OUT):
        print("CHECK FAILED: no face at", OUT, flush=True)
        return 1
    with open(OUT, encoding="utf-8") as f:
        face = json.load(f)
    bad = []
    if not face.get("evidence_cutoff"):
        bad.append("evidence_cutoff missing")
    ident = face.get("identity") or {}
    if not ident.get("slack0_equals_plain_top5"):
        bad.append("identity leg missing/false")
    base = face.get("baseline") or {}
    bt = base.get("turnover") or 0.0
    if not bt:
        bad.append("baseline turnover missing")
    seen = set()
    for r in face.get("arms", []):
        seen.add(r["slack"])
        cut = 1.0 - (r["turnover"] / bt) if bt else 0.0
        if abs(cut - r["turnover_cut"]) > 1e-5:
            bad.append("slack %d turnover_cut does not derive" % r["slack"])
        give_full = ((base.get("cagr") or 0.0) - (r.get("cagr") or 0.0)) * 100.0
        if abs(give_full - r["cagr_give_full_pp"]) > 1e-3:
            bad.append("slack %d cagr_give_full does not derive" % r["slack"])
        want = band_verdict(r["turnover_cut"], r["cagr_give_full_pp"], r["cagr_give_oos_pp"])
        if want != r["verdict"]:
            bad.append("slack %d verdict %s != re-derived %s" % (r["slack"], r["verdict"], want))
    if seen != set(face.get("prereg", {}).get("frozen_arms", [])):
        bad.append("arm set differs from the frozen arm set")
    if face.get("verdict", "").startswith("NO_TRADE_BAND_PAYS") and not face.get("paying_arms"):
        bad.append("verdict says PAYS but no paying arm")
    if face.get("paying_arms") and face.get("verdict") != "NO_TRADE_BAND_PAYS":
        bad.append("paying arms present but verdict says not")
    if bad:
        print("CHECK FAILED:", "; ".join(bad), flush=True)
        return 1
    print("CHECK OK arms=%d verdict=%s cutoff=%s"
          % (len(face["arms"]), face["verdict"], face["evidence_cutoff"]), flush=True)
    return 0


CMDS = {"run": main, "selftest": selftest, "check": check}

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in CMDS:
        print("usage: etf_book_no_trade_band.py {%s}" % "|".join(sorted(CMDS)), flush=True)
        sys.exit(2)
    sys.exit(CMDS[cmd]() or 0)
