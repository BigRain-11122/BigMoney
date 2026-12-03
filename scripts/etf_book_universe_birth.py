"""ETF book -- does the headline need products that did not exist when you started?

Question this answers: the production candidate (bond-free universe + 8% vol target,
11.48%/yr) is priced off a panel that only holds ETFs still listed today. Two different
"this number is not yours to earn" stories hide in that sentence:

  (1) NEW-PRODUCT dependence: names that first printed a bar *after* 2020-01-01. An
      investor standing in 2020 could not have bought them on day one, but could have
      bought them later -- so this is not survivorship bias, it is a question about
      whether the rule needs a growing menu to work.
  (2) FEW-NAME dependence: if a handful of names keep filling the five slots, then the
      headline is a few good picks, and a reader re-running it in a different year may
      never see the same book.

What this face cannot answer, and says so: funds that were listed in 2020 and later
died are absent from the panel entirely, so no arm here can subtract them. That bias is
unmeasurable from this data and is reported as such rather than dressed up.

Method (same leg chain as every published arm, `etf_robust_pf.open_to_open_equity`):
  * arm `all_vt08`        = the production candidate (cross-check against 11.48%)
  * arm `existed_at_start`= only names priced on the window's first bar (a book you
                            could have run in 2020 with the menu visible then)
  * arm `born_after_start`= the complement (the growing menu alone)
  * arm `all_minus_top3`  = production rule with the three most-picked names banned
    (the ban list comes from a pick census of the production rule, no sizing)

Outputs results/etf_book_universe_birth.json; `check` re-derives the partition and the
verdict from the artifact without recomputing the engine, and asks the panel directory
whether the face is behind the newest bar (r1850: a check that only re-reads itself can
never say it is stale).
"""
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_cohort_age as C
from config import PATHS

ST = R.START
IS_END = "2023-12-31"
REBAL, N_HOLD, COST, VT = 20, 5, 0.0010, 0.08
WANT = ("equity", "commodity", "convertible")
TOP_K = 3
OUT = os.path.join(PATHS.results_dir, "etf_book_universe_birth.json")

ARMS = ("all_vt08", "existed_at_start", "born_after_start", "all_minus_top3")


def first_bar(close):
    """First bar each column is priced on (NaT when the name is never priced)."""
    return pd.Series({c: close[c].first_valid_index() for c in close.columns})


def birth_split(close, start=ST):
    """(existed, born): names priced on or before `start`, and the rest.

    Purely causal -- the split only reads each name's own first bar, which is known
    before the first decision.
    """
    fb = first_bar(close)
    t0 = pd.Timestamp(start)
    existed, born = [], []
    for c, d in fb.items():
        if pd.isna(d):
            continue
        (existed if d <= t0 else born).append(c)
    return existed, born


def ban_columns(amt, banned):
    """Narrow the eligibility face: a banned name leaves the universe on every bar."""
    m = pd.DataFrame(True, index=amt.index, columns=amt.columns)
    for c in banned:
        if c in m.columns:
            m[c] = False
    return amt.where(m)


def pick_counts(close, amt, feats):
    """How many of the production rule's five slots each name won (no sizing)."""
    sc = E.build_score(close, amt, feats)
    elig = (amt >= E.MIN_AMT) & (close.notna().cumsum() >= E.MIN_HIST)
    sc = sc.where(elig)
    dates = [d for d in close.index if d >= pd.Timestamp(ST)]
    counts, n_pick = {}, 0
    for i in range(0, len(dates) - 1, REBAL):
        s = sc.loc[dates[i]].dropna()
        if len(s) < N_HOLD:
            continue
        for name in s.nlargest(N_HOLD).index:
            k = str(name)
            counts[k] = counts.get(k, 0) + 1
            n_pick += 1
    return counts, n_pick


def top_k_names(counts, k=TOP_K):
    """The k most-picked names; ties broken by name so the ban list is deterministic."""
    return [n for n, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


def report(ser, label, out, n_names=None):
    m = A.stats2(ser, label)
    for lbl, sl in (("is", ser[ser.index <= IS_END]), ("oos", ser[ser.index > IS_END])):
        mm = A.stats2(sl, label + "_" + lbl)
        for k in ("cagr", "sharpe", "maxdd"):
            m[k + "_" + lbl] = mm.get(k)
    if n_names is not None:
        m["n_names"] = n_names
    out.append(m)
    print(m, flush=True)
    return m


def run_arm(close, openp, amt, feats, label, vt=VT):
    sc = E.build_score(close, amt, feats)
    kw = {"vol_target": vt} if vt else {}
    ser, turn = R.open_to_open_equity(close, openp, amt, sc, rebal=REBAL,
                                      n_hold=N_HOLD, cost=COST, **kw)
    return ser, turn, int(sc.notna().any(axis=0).sum())


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT]
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)
    close, openp, amt = close[cols], openp[cols], amt[cols]

    existed, born = birth_split(close)
    print("existed at %s: %d, born after: %d" % (ST, len(existed), len(born)), flush=True)

    out = {"cell": "N%d_R%d_%dbp" % (N_HOLD, REBAL, COST * 1e4),
           "execution": "decision at close t, execute at open t+1, hold to next open",
           "vol_target": VT, "universe": "bond-free (equity/commodity/convertible)",
           "n_universe": len(cols), "flips_repaired": int(n_flip),
           "window_start": ST, "arms": [],
           "cannot_measure": "funds listed before the window that later died are absent "
                             "from this panel, so no arm here subtracts their losses"}

    ser, turn, n_names = run_arm(close, openp, amt, feats, "all_vt08")
    report(ser, "all_vt08", out["arms"], n_names=n_names)
    out["arms"][-1]["turnover_per_rebal"] = round(float(turn), 4)

    amt_e = ban_columns(amt, [c for c in close.columns if c not in set(existed)])
    ser, turn, n_names = run_arm(close, openp, amt_e, feats, "existed_at_start")
    report(ser, "existed_at_start", out["arms"], n_names=n_names)
    out["arms"][-1]["turnover_per_rebal"] = round(float(turn), 4)

    amt_b = ban_columns(amt, [c for c in close.columns if c not in set(born)])
    ser, turn, n_names = run_arm(close, openp, amt_b, feats, "born_after_start")
    report(ser, "born_after_start", out["arms"], n_names=n_names)
    out["arms"][-1]["turnover_per_rebal"] = round(float(turn), 4)

    counts, n_pick = pick_counts(close, amt, feats)
    banned = top_k_names(counts)
    out["pick_census"] = {"n_picks": int(n_pick), "distinct_names": len(counts),
                          "top3_names": banned,
                          "top3_slot_share": round(
                              sum(counts.get(n, 0) for n in banned) / max(1, n_pick), 4),
                          "counts_head": {n: counts[n] for n in banned}}
    ser, turn, n_names = run_arm(close, openp, ban_columns(amt, banned), feats,
                                "all_minus_top3")
    report(ser, "all_minus_top3", out["arms"], n_names=n_names)
    out["arms"][-1]["turnover_per_rebal"] = round(float(turn), 4)
    out["arms"][-1]["banned"] = banned

    by = {m["label"]: m for m in out["arms"]}
    a, e, b, t3 = by["all_vt08"], by["existed_at_start"], by["born_after_start"], by["all_minus_top3"]
    out["existed_gap_pp"] = round((e["cagr"] - a["cagr"]) * 100.0, 4)
    out["born_share_of_cagr"] = round(b["cagr"] / a["cagr"], 4) if a["cagr"] else None
    out["top3_gap_pp"] = round((t3["cagr"] - a["cagr"]) * 100.0, 4)

    def band(gap):
        if gap >= -1.0:
            return "INDEPENDENT"
        if gap <= -4.0:
            return "DEPENDENT"
        return "PARTIAL"

    v_menu = "NO_NEW_PRODUCT_EFFECT" if band(out["existed_gap_pp"]) == "INDEPENDENT" else (
        "LEANS_ON_NEW_LISTINGS" if band(out["existed_gap_pp"]) == "DEPENDENT"
        else "PARTIAL_NEW_PRODUCT")
    v_names = "SPREAD_ACROSS_NAMES" if band(out["top3_gap_pp"]) == "INDEPENDENT" else (
        "LEANS_ON_FEW_NAMES" if band(out["top3_gap_pp"]) == "DEPENDENT"
        else "PARTIAL_CONCENTRATION")
    out["verdict"] = v_menu + " | " + v_names
    out["reads"] = {
        "existed_at_start": "the same rule on the menu visible on the window's first bar",
        "born_after_start": "the growing menu alone; not a return a 2020 reader could "
                            "have booked on day one",
        "all_minus_top3": "the production rule with its three most-picked names banned",
        "top3_slot_share": "share of all five-slot picks that went to those three names",
        "cannot_measure": "delisted funds are simply not in the panel",
    }
    out["panel"] = {"last_bar": str(close.index[-1].date()), "n_names": len(cols)}
    out["generated"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("verdict", out["verdict"], "->", OUT, flush=True)
    print(json.dumps({"existed_gap_pp": out["existed_gap_pp"],
                      "top3_gap_pp": out["top3_gap_pp"],
                      "top3_slot_share": out["pick_census"]["top3_slot_share"]},
                     ensure_ascii=False), flush=True)
    return 0


def check():
    """Re-derive the partition and the verdict from the artifact; never recompute."""
    if not os.path.exists(OUT):
        print("CHECK FAILED: face missing")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    face_bar = (d.get("panel") or {}).get("last_bar")
    panel_bar = C.panel_last_bar_probe()
    stale = C.is_stale(face_bar, panel_bar)
    if stale is True:
        print("STALE: the face was priced on %s, the panel now prices %s"
              % (face_bar, panel_bar))
        return 3
    if stale is None:
        print("PANEL TAIL UNMEASURABLE: face=%s probe=%s -- freshness not asserted"
              % (face_bar, panel_bar))
    bad = []
    arms = {m.get("label"): m for m in d.get("arms") or []}
    if set(arms) != set(ARMS):
        bad.append("arms=%s expected %s" % (sorted(arms), sorted(ARMS)))
    for key in ("n_universe", "verdict", "pick_census", "cannot_measure",
                "existed_gap_pp", "top3_gap_pp"):
        if d.get(key) in (None, ""):
            bad.append("missing %s" % key)
    if set(arms) == set(ARMS):
        a, e, b, t3 = arms["all_vt08"], arms["existed_at_start"], \
            arms["born_after_start"], arms["all_minus_top3"]
        if e["n_names"] + b["n_names"] != a["n_names"]:
            bad.append("the birth split is not a partition: %s + %s != %s"
                       % (e["n_names"], b["n_names"], a["n_names"]))
        if not t3["n_names"] < a["n_names"]:
            bad.append("the ban arm does not remove names: %s vs %s"
                       % (t3["n_names"], a["n_names"]))
        gap_e = round((e["cagr"] - a["cagr"]) * 100.0, 4)
        if d.get("existed_gap_pp") is None or abs(gap_e - d["existed_gap_pp"]) > 0.001:
            bad.append("existed_gap_pp=%s is not e-a" % d.get("existed_gap_pp"))
        gap_t = round((t3["cagr"] - a["cagr"]) * 100.0, 4)
        if d.get("top3_gap_pp") is None or abs(gap_t - d["top3_gap_pp"]) > 0.001:
            bad.append("top3_gap_pp=%s is not t3-a" % d.get("top3_gap_pp"))
    pc = d.get("pick_census") or {}
    if len(pc.get("top3_names") or []) != TOP_K:
        bad.append("top3_names has %d entries" % len(pc.get("top3_names") or []))
    sh = pc.get("top3_slot_share")
    if sh is not None and not (0.0 <= sh <= 1.0):
        bad.append("top3_slot_share=%s is not a share" % sh)
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 3
    print("CHECK OK arms=%d universe=%d verdict=%s existed_gap=%spp top3_gap=%spp"
          % (len(arms), d["n_universe"], d["verdict"], d["existed_gap_pp"],
             d["top3_gap_pp"]))
    return 0


def selftest():
    """Show each gate speaks on a synthetic panel; no repo writes."""
    idx = pd.to_datetime(["2018-01-01", "2019-01-01", "2020-01-02", "2021-01-01"])
    close = pd.DataFrame({"old": [1.0] * 4, "young": [1.0] * 4,
                          "never": [np.nan] * 4}, index=idx)
    close.loc[idx[:2], "young"] = np.nan      # first bar 2020-01-02, i.e. born after
    existed, born = birth_split(close, start="2020-01-01")
    ok = []
    ok.append(("the split separates old from later listings",
               existed == ["old"] and born == ["young"]))
    ok.append(("a name with no price is in neither side",
               "never" not in existed and "never" not in born))
    ok.append(("the two sides are disjoint and complete",
               not set(existed) & set(born) and len(existed) + len(born) == 2))
    amt = pd.DataFrame(1e9, index=idx, columns=close.columns)
    n_old = ban_columns(amt, [c for c in amt.columns if c not in set(existed)])
    ok.append(("banning the born names empties only the born column",
               np.isnan(n_old.at[idx[-1], "young"]) and np.isfinite(n_old.at[idx[-1], "old"])))
    n_born = ban_columns(amt, [c for c in amt.columns if c not in set(born)])
    ok.append(("banning the old names empties only the old column",
               np.isnan(n_born.at[idx[-1], "old"]) and np.isfinite(n_born.at[idx[-1], "young"])))
    counts = {"a": 5, "b": 3, "c": 3, "d": 1}
    ok.append(("the ban list takes the most-picked, ties by name",
               top_k_names(counts, 3) == ["a", "b", "c"]))
    ok.append(("a shorter census still returns k names when it can",
               top_k_names({"x": 1}, 3) == ["x"]))
    n_ban = ban_columns(amt, ["old"])
    ok.append(("the ban list actually narrows the face",
               np.isnan(n_ban.at[idx[-1], "old"])))
    ok.append(("stale is a comparison and unmeasurable is not fresh",
               C.is_stale("2026-12-02", "2026-12-03") is True
               and C.is_stale("2026-12-03", "2026-12-03") is False
               and C.is_stale(None, "2026-12-03") is None))
    for label, good in ok:
        print(("PASS " if good else "FAIL ") + label)
    n_bad = sum(1 for _, g in ok if not g)
    print("SELFTEST %d/%d %s" % (len(ok) - n_bad, len(ok), "PASS" if not n_bad else "FAIL"))
    return 0 if not n_bad else 1


if __name__ == "__main__":
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "run").lower()
    if cmd == "check":
        sys.exit(check())
    if cmd == "selftest":
        sys.exit(selftest())
    sys.exit(main())
