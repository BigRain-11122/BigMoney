"""Does the per-class slot cap apply always, or only when the book is risk-on?

r2258 measured that a cap of 2 slots per asset class is free at the book's own volatility.
r2327 printed the one trade a holder must make to adopt it, and in doing so exposed the
question the pre-registration actually has to answer: at the latest bar the uncapped book is
100% defensive, so applying the cap there means *leaving defence* -- it deletes defensive
slots and buys one money fund and one equity fund. Nobody has priced the two possible rules.

This face prices them, on the same engine, the same score, the same classes, the same cost:

  A_plain         no cap (the published book)
  B_cap_always    cap 2 per class at every rebalance
  C_cap_risk_on   cap 2 per class only at rebalances whose uncapped pick list contains at
                  least one non-defensive name; on a fully defensive bar the cap is skipped
                  and the defensive list is kept as-is

Defensive is {bond, money}; unclassified counts as risk-on, so the cap applies there (the
conservative read) and the census prints how often that happened.

Both capped arms are judged twice, on purpose:

  * raw CAGR / vol / sharpe / drawdown / worst year -- what a holder actually lives through;
  * CAGR at the plain book's own realised volatility (constant leverage, no financing cost,
    no cap on k) -- so a lower raw CAGR that only reflects less risk is not read as a worse
    rule. Every omission in that rescaling flatters the arm being scaled.

Nothing here is a recommendation. The verdict names which rule the pre-registration should
write, and the census prints how much work that clause even does.

Usage:
    python scripts/etf_book_cap_policy_arms.py run
    python scripts/etf_book_cap_policy_arms.py check
    python scripts/etf_book_cap_policy_arms.py selftest
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import pandas as pd

import etf_book_effective_bets as M       # r2258: load() / make_select() / lever_cagr()
import etf_robust_pf as R                 # the engine this book has always run on

CAP = 2
DEFENSIVE = {"bond", "money"}
# frozen before any number was read
SAME_VOL_TOL = 0.002     # 0.2 pp of same-vol CAGR is not a rule difference
DD_TOL = 0.010           # 1.0 pp of drawdown is not a rule difference

OUT = os.path.join(ROOT, "results", "etf_book_cap_policy_arms.json")
DOC = os.path.join(ROOT, "research", "ETF_BOOK_CAP_POLICY_ARMS.md")
ANCHOR = os.path.join(ROOT, "data", "daily", "510300.csv")
BEGIN = "<!-- BEGIN GENERATED (scripts/etf_book_cap_policy_arms.py run) -->"
END = "<!-- END GENERATED -->"

ARMS = ("A_plain", "B_cap_always", "C_cap_risk_on")
RULE = {
    "A_plain": "no cap (published book)",
    "B_cap_always": "cap %d per class at every rebalance" % CAP,
    "C_cap_risk_on": "cap %d per class only when the uncapped picks are not all defensive"
                     % CAP,
}


# ------------------------------------------------------------------ policies

def policy_hook(cls_map, cap, risk_on_only, record=None):
    """One select_hook per policy. The plain and capped selectors are r2258's own."""
    plain = M.make_select(cls_map, None, None)
    capped = M.make_select(cls_map, cap, None) if cap is not None else None

    def hook(row, held, n_hold, d):
        a = plain(row, held, n_hold, d)
        cls_a = [cls_map.get(x, "unclassified") for x in a]
        all_def = bool(cls_a) and all(c in DEFENSIVE for c in cls_a)
        if capped is None:
            picks, applied = a, False
        elif risk_on_only and all_def:
            picks, applied = a, False
        else:
            picks, applied = capped(row, held, n_hold, d), True
        if record is not None:
            record.append({
                "date": str(pd.Timestamp(d).date()),
                "picks": list(picks),
                "uncapped": list(a),
                "classes": [cls_map.get(x, "unclassified") for x in picks],
                "uncapped_classes": cls_a,
                "cap_applied": bool(applied),
                "all_defensive": all_def,
                "changed": list(picks) != list(a),
                "unclassified_slots": sum(
                    1 for c in cls_a if c == "unclassified"),
            })
        return picks
    return hook


def run_arm(close, openp, amt, score, cls_series, cap, risk_on_only, record=None):
    cls_map = {c: str(v) for c, v in cls_series.items()}
    hook = policy_hook(cls_map, cap, risk_on_only, record)
    ser, turn = R.open_to_open_equity(close, openp, amt, score, M.REBAL, M.N_HOLD, M.COST,
                                     select_hook=hook)
    return ser, float(turn)


def census(recs):
    """What the defence clause actually does, counted at the decisions themselves."""
    n = len(recs)
    full_def = [r for r in recs if r["all_defensive"]]
    forced = [r for r in full_def if r["changed"]]
    w = 1.0 / M.N_HOLD
    forced_turn = [w * (len(set(r["uncapped"]) - set(r["picks"]))
                        + len(set(r["picks"]) - set(r["uncapped"]))) for r in forced]
    risk_on = [r for r in recs if not r["all_defensive"]]
    return {
        "n_rebalances": n,
        "n_full_defence_bars": len(full_def),
        "full_defence_share": round(len(full_def) / n, 4) if n else None,
        "n_bars_cap_changed_list_on_defence": len(forced),
        "forced_defence_turnover_mean": (round(sum(forced_turn) / len(forced_turn), 4)
                                         if forced_turn else 0.0),
        "forced_defence_turnover_total": round(sum(forced_turn), 4),
        "n_risk_on_bars_cap_applied": len(risk_on),
        "n_bars_cap_changed_list_total": sum(1 for r in recs if r["changed"]),
        "n_unclassified_slots_seen": sum(r["unclassified_slots"] for r in recs),
    }


def compare(a, b):
    """Pick lists per decision bar: how many differ, and where."""
    diff, bd = 0, []
    for ra, rb in zip(a, b):
        if ra["date"] != rb["date"]:
            return {"aligned": False, "why": "decision bars differ"}
        if ra["picks"] != rb["picks"]:
            diff += 1
            bd.append(ra["date"])
    return {"aligned": True, "n_differ": diff, "bars": bd[:12],
            "n_bars": len(a)}


# ------------------------------------------------------------------ readings

def read_arms(turns, sers):
    plain_vol = None
    out = {}
    for k in ARMS:
        st = M.stats_of(sers[k])
        sv, kk = (None, None)
        if plain_vol:
            sv, kk = M.lever_cagr(sers[k], plain_vol)
        row = dict(st)
        row["turnover"] = round(turns[k], 4)
        row["same_vol_cagr"] = None if sv is None or not math.isfinite(sv) else round(sv, 6)
        row["same_vol_k"] = None if kk is None or not math.isfinite(kk) else round(kk, 4)
        row["is"] = M.sub_stats(sers[k], hi=M.IS_END)
        row["oos"] = M.sub_stats(sers[k], lo=M.IS_END)
        row["rule"] = RULE[k]
        out[k] = row
        if k == "A_plain":
            plain_vol = st.get("vol")
            # A's own same-vol reading is itself by construction
            out[k]["same_vol_cagr"] = st.get("cagr")
            out[k]["same_vol_k"] = 1.0
    return out


def sub_period(sers):
    """The same-vol comparison inside each half: one era must not pass as a rule."""
    out = {}
    for label, lo, hi in (("is", None, M.IS_END), ("oos", M.IS_END, None)):
        plain = M.sub_stats(sers["A_plain"], lo=lo, hi=hi)
        vol, rows = plain.get("vol"), {}
        for k in ARMS:
            s = sers[k][sers[k].index >= pd.Timestamp(lo)] if lo else sers[k]
            st = M.sub_stats(s, lo=None, hi=hi)
            sv, kk = (None, None)
            if vol and st:
                sv, kk = M.lever_cagr(s, vol)
            st["same_vol_cagr"] = None if sv is None or not math.isfinite(sv) else round(sv, 6)
            st["same_vol_k"] = None if kk is None or not math.isfinite(kk) else round(kk, 4)
            rows[k] = st
        ab = rows["B_cap_always"].get("same_vol_cagr")
        ac = rows["C_cap_risk_on"].get("same_vol_cagr")
        out[label] = {
            "plain": plain, "rows": rows,
            "same_vol_B_minus_A": (None if ab is None or plain.get("cagr") is None
                                   else round(ab - plain["cagr"], 6)),
            "same_vol_C_minus_B": (None if ac is None or ab is None
                                   else round(ac - ab, 6)),
        }
    return out


def parity_with_upstream(arms):
    """r2258 published A_published and B_cap2; these two arms must reproduce them exactly."""
    p = os.path.join(ROOT, "results", "etf_book_effective_bets.json")
    keys = ("cagr", "vol", "sharpe", "maxdd", "worst_year", "turnover", "same_vol_cagr")
    if not os.path.exists(p):
        return {"claimed": False, "why": "upstream face missing"}
    up = json.load(open(p, encoding="utf-8"))
    rows, ok = {}, True
    for mine, theirs in (("A_plain", "A_published"), ("B_cap_always", "B_cap2")):
        u = (up.get("arms") or {}).get(theirs) or {}
        if not u:
            ok = False
            rows[mine] = {"theirs": theirs, "why": "arm missing upstream"}
            continue
        dev = {k: round(float(arms[mine][k]) - float(u[k]), 6) for k in keys
               if arms[mine].get(k) is not None and u.get(k) is not None}
        bad = {k: v for k, v in dev.items() if abs(v) > 1e-9}
        ok = ok and not bad
        rows[mine] = {"theirs": theirs, "dev": dev, "mismatch": bad}
    return {"claimed": ok, "upstream_cutoff": up.get("evidence_cutoff"), "rows": rows,
            "why": "both arms reproduce r2258 digit for digit" if ok
            else "an arm drifted from the published reading"}


def verdict_of(arms, cen):
    a, b, c = arms["A_plain"], arms["B_cap_always"], arms["C_cap_risk_on"]
    if not cen["n_bars_cap_changed_list_total"]:
        return "CAP_NEVER_BINDS", (
            "the cap did not change a single decision list in %d rebalances -- the two "
            "policies are the same rule on this book" % cen["n_rebalances"])
    dsame = (c["same_vol_cagr"] or 0.0) - (b["same_vol_cagr"] or 0.0)
    ddd = c["maxdd"] - b["maxdd"]
    base_same = (b["same_vol_cagr"] or 0.0) - a["cagr"]
    base_dd = b["maxdd"] - a["maxdd"]
    head = ("cap-always vs cap-only-when-risk-on: same-vol CAGR %+.2f pp, drawdown %+.2f pp, "
            "at %d of %d decisions where the uncapped book was fully defensive"
            % (dsame * 100, ddd * 100,
               cen["n_bars_cap_changed_list_on_defence"], cen["n_full_defence_bars"]))
    if abs(dsame) < SAME_VOL_TOL and abs(ddd) < DD_TOL:
        return "DEFENCE_CLAUSE_DOES_NOT_PAY", (
            head + " -- both inside the frozen tolerance, so the clause costing %d forced "
            "defence exits (mean turnover %.2f of the book each) buys nothing a holder can "
            "measure. Write the simpler rule (cap always) and spend the pre-registration on "
            "something that moves money." % (
                cen["n_bars_cap_changed_list_on_defence"],
                cen["forced_defence_turnover_mean"]))
    if dsame > 0:
        return "CAP_ONLY_ON_RISK_ON_BETTER", (
            head + " -- skipping the cap on defensive bars is the better rule, and the "
            "cap-always arm's own reading vs plain (same-vol %+.2f pp, drawdown %+.2f pp) is "
            "the price of ignoring that." % (base_same * 100, base_dd * 100))
    return "ALWAYS_CAP_BETTER", (
        head + " -- the forced defence exits are not a cost, they are the rule working: "
        "cap-always vs plain is same-vol %+.2f pp and drawdown %+.2f pp."
        % (base_same * 100, base_dd * 100))


def _tail_date(path):
    """Last date in a daily CSV, read from the file itself (external anchor)."""
    if not os.path.exists(path):
        return None
    last = None
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = fh.readline()
        for line in fh:
            if line.strip():
                last = line
    if not last:
        return None
    cell = last.split(",")[0].strip().strip('"')
    return cell[:10] if len(cell) >= 10 else None


def derive():
    close, openp, amt, score, cls, n_flip = M.load()
    recs, sers, turns = {}, {}, {}
    for k, cap, ro in (("A_plain", None, False),
                       ("B_cap_always", CAP, False),
                       ("C_cap_risk_on", CAP, True)):
        recs[k] = []
        sers[k], turns[k] = run_arm(close, openp, amt, score, cls, cap, ro, recs[k])
    arms = read_arms(turns, sers)
    cen = census(recs["B_cap_always"])
    cen_ro = census(recs["C_cap_risk_on"])
    for k in ARMS:
        s = sers[k]
        arms[k]["equity_first"] = round(float(s.iloc[0]), 8)
        arms[k]["equity_last"] = round(float(s.iloc[-1]), 8)
        arms[k]["first_bar"] = str(s.index[0].date())
        arms[k]["last_bar"] = str(s.index[-1].date())
    verdict = verdict_of(arms, cen)
    face = {
        "evidence_cutoff": str(close.index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "script": "scripts/etf_book_cap_policy_arms.py",
        "cell": {"rebal": M.REBAL, "n_hold": M.N_HOLD, "cap": CAP, "cost_per_side": M.COST,
                 "defensive_classes": sorted(DEFENSIVE),
                 "same_vol_tol": SAME_VOL_TOL, "dd_tol": DD_TOL},
        "flips_repaired": n_flip,
        "arms": arms,
        "sub_period": sub_period(sers),
        "parity": parity_with_upstream(arms),
        "census_cap_always": cen,
        "census_cap_risk_on": cen_ro,
        "policy_diff": {
            "plain_vs_always": compare(recs["A_plain"], recs["B_cap_always"]),
            "plain_vs_risk_on": compare(recs["A_plain"], recs["C_cap_risk_on"]),
            "always_vs_risk_on": compare(recs["B_cap_always"], recs["C_cap_risk_on"]),
        },
        "verdict": verdict[0],
        "verdict_reason": verdict[1],
        "anchor_tail_bar": _tail_date(ANCHOR),
    }
    json.dump(recs, open(os.path.join(ROOT, "results", "_etf_book_cap_policy_decisions.json"),
                         "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    return face


# ------------------------------------------------------------------ render

def render_block(f):
    a, b, c = f["arms"]["A_plain"], f["arms"]["B_cap_always"], f["arms"]["C_cap_risk_on"]
    cen, cen_ro = f["census_cap_always"], f["census_cap_risk_on"]
    L = []
    L.append("Book cutoff **%s**, %d / r%d / n%d, %.2f bp per side, cap = %d per class, "
             "defensive = %s. All three arms run the same engine and the same score; only "
             "the selection rule differs." % (
                 f["evidence_cutoff"], f["cell"]["rebal"], f["cell"]["rebal"],
                 f["cell"]["n_hold"], f["cell"]["cost_per_side"] * 1e4, f["cell"]["cap"],
                 " + ".join(f["cell"]["defensive_classes"])))
    L.append("")
    L.append("| arm | rule | cagr | vol | sharpe | maxdd | worst year | turnover | same-vol cagr (k) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for k in ARMS:
        r = f["arms"][k]
        sv = r.get("same_vol_cagr")
        kk = r.get("same_vol_k")
        svs = "%.2f%% (%.2fx)" % (sv * 100, kk) if sv is not None else "-"
        L.append("| %s | %s | %.2f%% | %.2f%% | %.3f | %.2f%% | %.2f%% | %.3f | %s |" % (
            k, r["rule"], r["cagr"] * 100, r["vol"] * 100, r["sharpe"],
            r["maxdd"] * 100, r["worst_year"] * 100, r["turnover"], svs))
    L.append("")
    L.append("### what the clause does")
    L.append("")
    L.append("| | decisions |")
    L.append("|---|---|")
    L.append("| rebalances | %d |" % cen["n_rebalances"])
    L.append("| bars where the uncapped book was fully defensive | %d (%.1f%%) |" % (
        cen["n_full_defence_bars"], (cen["full_defence_share"] or 0) * 100))
    L.append("| bars where the cap changed the list at all | %d |"
             % cen["n_bars_cap_changed_list_total"])
    L.append("| of those, bars where it changed a fully defensive list | %d |"
             % cen["n_bars_cap_changed_list_on_defence"])
    L.append("| turnover forced on those defence bars (mean / total) | %.2f / %.2f |" % (
        cen["forced_defence_turnover_mean"], cen["forced_defence_turnover_total"]))
    L.append("| bars where cap-always and cap-only-risk-on pick different lists | %d |"
             % f["policy_diff"]["always_vs_risk_on"]["n_differ"])
    L.append("| unclassified slots seen (counted as risk-on) | %d |"
             % cen["n_unclassified_slots_seen"])
    L.append("")
    L.append("### does the gap survive in both halves")
    L.append("")
    L.append("| half | plain cagr | cap-always at plain vol | cap-risk-on at plain vol | B-A | C-B |")
    L.append("|---|---|---|---|---|---|")
    for label in ("is", "oos"):
        sp = f["sub_period"][label]
        pr = sp["plain"]
        b = sp["rows"]["B_cap_always"]
        c = sp["rows"]["C_cap_risk_on"]
        L.append("| %s | %.2f%% | %.2f%% | %.2f%% | %+.2f pp | %+.2f pp |" % (
            label.upper(), pr["cagr"] * 100, b["same_vol_cagr"] * 100,
            c["same_vol_cagr"] * 100, sp["same_vol_B_minus_A"] * 100,
            sp["same_vol_C_minus_B"] * 100))
    L.append("")
    L.append("Each half is rescaled to that half's own plain-book volatility, so the two "
             "columns are not comparable across rows -- only left-to-right inside a row.")
    L.append("")
    L.append("### verdict")
    L.append("")
    L.append("`%s` -- %s" % (f["verdict"], f["verdict_reason"]))
    L.append("")
    par = f.get("parity") or {}
    L.append("**Parity with r2258**: %s (upstream face cutoff %s). This page reuses that "
             "face's engine, selector and panel, so the plain and cap-always arms must land "
             "on the published numbers digit for digit before either policy comparison above "
             "is readable." % ("CLAIMED -- both arms reproduce it exactly" if par.get("claimed")
                            else "NOT CLAIMED -- " + str(par.get("why")),
                            par.get("upstream_cutoff")))
    L.append("")
    L.append("Frozen tolerances: a same-vol CAGR gap under %.1f pp and a drawdown gap under "
             "%.1f pp are not a rule difference. Same-vol reads are constant-leverage "
             "rescalings with no financing cost and no cap on the multiplier -- every one of "
             "those omissions makes the rescaled arm look better, so a gap that survives is "
             "real." % (SAME_VOL_TOL * 100, DD_TOL * 100))
    return "\n".join(L)


def write_doc(face, path=None):
    path = path or DOC
    block = BEGIN + "\n" + render_block(face) + "\n" + END
    if os.path.exists(path):
        txt = open(path, encoding="utf-8").read()
        if BEGIN in txt and END in txt:
            txt = txt.split(BEGIN)[0] + block + txt.split(END)[1]
        else:
            txt = txt.rstrip() + "\n\n" + block + "\n"
    else:
        txt = ("# The cap's defence clause: price it before writing it\n\n"
               "r2327 showed that adopting the per-class cap at the latest bar means leaving "
               "a fully defensive book. This page prices the two candidate rules -- cap "
               "always, or cap only when the book is risk-on -- on the same engine, and "
               "counts how much work the clause actually does.\n\n" + block + "\n")
    open(path, "w", encoding="utf-8").write(txt)


# ------------------------------------------------------------------ check

def check(path=None, anchor=None):
    path = path or OUT
    if not os.path.exists(path):
        print("MISSING FACE -- face missing")
        return 3
    f = json.load(open(path, encoding="utf-8"))
    bad, stale = [], []
    for k in ARMS:
        r = (f.get("arms") or {}).get(k)
        if not r:
            bad.append("arm %s missing" % k)
            continue
        yrs = r.get("years")
        eq0, eq1 = r.get("equity_first"), r.get("equity_last")
        if yrs and eq0 and eq1:
            rec = (eq1 / eq0) ** (1.0 / yrs) - 1.0
            if abs(rec - r["cagr"]) > 1e-6:
                bad.append("%s cagr does not follow its own curve" % k)
    cen = f.get("census_cap_always") or {}
    if cen.get("n_bars_cap_changed_list_on_defence", 0) > cen.get("n_full_defence_bars", 0):
        bad.append("more defence-bar changes than defence bars")
    if cen.get("n_bars_cap_changed_list_total", 0) > cen.get("n_rebalances", 0):
        bad.append("more changed lists than decisions")
    pd_ = f.get("policy_diff") or {}
    if (pd_.get("always_vs_risk_on") or {}).get("n_differ") != \
            cen.get("n_bars_cap_changed_list_on_defence"):
        bad.append("policy-difference count does not equal the forced-defence bar count")
    par = f.get("parity") or {}
    if not par:
        bad.append("parity block missing -- the arms were never tied back to r2258")
    elif os.path.exists(os.path.join(ROOT, "results", "etf_book_effective_bets.json")) \
            and not par.get("claimed"):
        bad.append("parity NOT CLAIMED against an existing r2258 face: %s"
                   % {k: v.get("mismatch") for k, v in (par.get("rows") or {}).items()})
    for label in ("is", "oos"):
        sp = (f.get("sub_period") or {}).get(label) or {}
        if not sp.get("rows"):
            bad.append("sub_period %s missing" % label)
    # freshness against the daily lane, not against this face's own arithmetic (r1850)
    tail = _tail_date(anchor or ANCHOR)
    if tail is None:
        print("CHECK: anchor %s unreadable -- freshness UNMEASURABLE, not OK" % (anchor or ANCHOR))
        stale.append("anchor_unreadable")
    elif f.get("evidence_cutoff") and tail > f["evidence_cutoff"]:
        stale.append("panel %s behind daily lane %s" % (f["evidence_cutoff"], tail))
    if bad:
        for b in bad:
            print("CHECK FAILED: " + b)
        return 3
    if stale:
        print("STALE: " + "; ".join(stale) + " -- re-run derive()")
        return 3
    print("CHECK OK: %d arms, %d decisions, %d forced-defence bars, cutoff %s (anchor %s), verdict %s"
          % (len(ARMS), cen.get("n_rebalances"), cen.get("n_bars_cap_changed_list_on_defence"),
             f.get("evidence_cutoff"), tail, f.get("verdict")))
    return 0


# ------------------------------------------------------------------ selftest

def selftest():
    legs, fails = 0, []

    def leg(name, cond):
        nonlocal legs
        legs += 1
        if not cond:
            fails.append(name)

    cm = {"A": "bond", "B": "bond", "C": "bond", "D": "equity", "E": "money", "F": "commodity"}
    row = pd.Series({"A": 6.0, "B": 5.0, "C": 4.0, "D": 3.0, "E": 2.0, "F": 1.0})
    plain = M.make_select(cm, None, None)(row, {}, 5, "2026-11-27")
    leg("plain takes the top five regardless of class",
        plain == ["A", "B", "C", "D", "E"])

    # a fully defensive top-5 (F is commodity so use a defensive-only row)
    drow = pd.Series({"A": 6.0, "B": 5.0, "C": 4.0, "E": 2.0, "G": 1.0})
    dcm = {"A": "bond", "B": "bond", "C": "bond", "E": "money", "G": "bond"}
    rec_b = []
    picks_b = policy_hook(dcm, CAP, False, rec_b)(drow, {}, 5, "2026-11-27")
    plain_d = M.make_select(dcm, None, None)(drow, {}, 5, "2026-11-27")
    leg("cap-always applies on a fully defensive bar",
        picks_b == M.make_select(dcm, CAP, None)(drow, {}, 5, "2026-11-27") and picks_b != plain_d)
    leg("cap-always records the application", rec_b[0]["cap_applied"] is True)
    leg("cap-always records that the bar was fully defensive",
        rec_b[0]["all_defensive"] is True)

    rec_c = []
    picks_c = policy_hook(dcm, CAP, True, rec_c)(drow, {}, 5, "2026-11-27")
    leg("risk-on rule leaves a fully defensive bar alone",
        picks_c == M.make_select(dcm, None, None)(drow, {}, 5, "2026-11-27"))
    leg("risk-on rule records the skip", rec_c[0]["cap_applied"] is False)

    rec_d = []
    picks_d = policy_hook(cm, CAP, True, rec_d)(row, {}, 5, "2026-11-27")
    leg("risk-on rule applies when any pick is not defensive",
        rec_d[0]["cap_applied"] is True and rec_d[0]["all_defensive"] is False)
    cnt = {}
    for x in picks_d:
        cnt[cm[x]] = cnt.get(cm[x], 0) + 1
    leg("the risk-on list still obeys the cap", max(cnt.values()) <= CAP)

    rec_e = []
    policy_hook({"A": "unclassified", "B": "unclassified"}, CAP, True, rec_e)(
        pd.Series({"A": 2.0, "B": 1.0}), {}, 2, "2026-11-27")
    leg("unclassified slots count as risk-on", rec_e[0]["cap_applied"] is True
        and rec_e[0]["unclassified_slots"] == 2)

    cin = census([{"date": "d1", "picks": ["D", "E", "A", "B", "C"],
                   "uncapped": ["A", "B", "C", "E", "G"],
                   "classes": ["equity"], "uncapped_classes": ["bond"],
                   "cap_applied": True, "all_defensive": True, "changed": True,
                   "unclassified_slots": 0},
                  {"date": "d2", "picks": ["A"], "uncapped": ["A"],
                   "classes": ["bond"], "uncapped_classes": ["bond"],
                   "cap_applied": False, "all_defensive": True, "changed": False,
                   "unclassified_slots": 0}])
    leg("census counts the defence bar", cin["n_full_defence_bars"] == 2)
    leg("census counts only the changed defence bar",
        cin["n_bars_cap_changed_list_on_defence"] == 1)

    d = compare([{"date": "d1", "picks": ["A"]}], [{"date": "d1", "picks": ["A"]}])
    leg("compare reads identical lists as zero difference",
        d["aligned"] and d["n_differ"] == 0)
    d2 = compare([{"date": "d1", "picks": ["A"]}], [{"date": "d2", "picks": ["A"]}])
    leg("compare refuses misaligned decision bars", d2["aligned"] is False)

    import tempfile
    tmp = tempfile.mkdtemp()
    older = os.path.join(tmp, "a.csv")
    with open(older, "w", encoding="utf-8") as fh:
        fh.write("date,close\n2026-11-20,1.0\n")
    leg("anchor tail date is read from the file", _tail_date(older) == "2026-11-20")
    leg("missing anchor reads as None (unmeasurable, never OK)",
        _tail_date(os.path.join(tmp, "nope.csv")) is None)

    face = {"evidence_cutoff": "2026-11-20",
            "arms": {k: {"years": 1.0, "equity_first": 1.0, "equity_last": 1.1,
                         "cagr": 0.1} for k in ARMS},
            "census_cap_always": {"n_bars_cap_changed_list_on_defence": 0,
                                  "n_full_defence_bars": 0,
                                  "n_bars_cap_changed_list_total": 0,
                                  "n_rebalances": 1},
            "parity": {"claimed": True},
            "sub_period": {"is": {"rows": {k: {} for k in ARMS}},
                           "oos": {"rows": {k: {} for k in ARMS}}},
            "policy_diff": {"always_vs_risk_on": {"n_differ": 0}}}
    p = os.path.join(tmp, "face.json")
    json.dump(face, open(p, "w", encoding="utf-8"))
    leg("check passes on a self-consistent face with a fresh anchor",
        check(p, anchor=older) == 0)
    face["arms"]["A_plain"]["cagr"] = 0.2
    json.dump(face, open(p, "w", encoding="utf-8"))
    leg("check fails when a cagr does not follow its own curve", check(p, anchor=older) == 3)
    face["arms"]["A_plain"]["cagr"] = 0.1
    face["parity"] = {"claimed": False, "why": "test"}
    json.dump(face, open(p, "w", encoding="utf-8"))
    leg("check fails when parity against the published arms is not claimed",
        check(p, anchor=older) == 3)
    face["parity"] = {"claimed": True}
    json.dump(face, open(p, "w", encoding="utf-8"))
    newer = os.path.join(tmp, "b.csv")
    with open(newer, "w", encoding="utf-8") as fh:
        fh.write("date,close\n2026-11-27,1.0\n")
    leg("check reports STALE when the daily lane is ahead of the face",
        check(p, anchor=newer) == 3)

    up_p = os.path.join(ROOT, "results", "etf_book_effective_bets.json")
    if os.path.exists(up_p):
        up = json.load(open(up_p, encoding="utf-8"))
        pub_a = (up.get("arms") or {}).get("A_published") or {}
        pub_b = (up.get("arms") or {}).get("B_cap2") or {}
        if pub_a and pub_b:
            good = {"A_plain": dict(pub_a), "B_cap_always": dict(pub_b)}
            leg("parity claims when the arms equal the published ones",
                parity_with_upstream(good).get("claimed") is True)
            bad_arm = {"A_plain": dict(pub_a), "B_cap_always": dict(pub_b)}
            bad_arm["B_cap_always"]["cagr"] = float(pub_b["cagr"]) + 0.01
            leg("parity refuses an arm that drifted",
                parity_with_upstream(bad_arm).get("claimed") is False)

    if fails:
        print("SELFTEST %d/%d" % (legs - len(fails), legs))
        for f in fails:
            print("  FAIL " + f)
        return 1
    print("SELFTEST %d/%d" % (legs, legs))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "write":
        write_doc(json.load(open(OUT, encoding="utf-8")))
        print("page re-rendered")
        return 0
    face = derive()
    json.dump(face, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_doc(face)
    a = face["arms"]
    print("cutoff %s  A %.2f%%/%.3f/%.2f%%  B %.2f%%/%.3f/%.2f%%  C %.2f%%/%.3f/%.2f%%  "
          "forced %d  verdict %s" % (
              face["evidence_cutoff"],
              a["A_plain"]["cagr"] * 100, a["A_plain"]["sharpe"], a["A_plain"]["maxdd"] * 100,
              a["B_cap_always"]["cagr"] * 100, a["B_cap_always"]["sharpe"],
              a["B_cap_always"]["maxdd"] * 100,
              a["C_cap_risk_on"]["cagr"] * 100, a["C_cap_risk_on"]["sharpe"],
              a["C_cap_risk_on"]["maxdd"] * 100,
              face["census_cap_always"]["n_bars_cap_changed_list_on_defence"],
              face["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
