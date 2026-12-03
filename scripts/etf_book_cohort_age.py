"""ETF book -- does the edge need young listings?

Question this answers: the production candidate (bond-free universe + 8% vol target,
11.49%/yr) is selected from a panel that only contains ETFs still listed today. If the
money is concentrated in funds that had a short history when they were bought, then the
headline is partly a young-listing effect (new funds arrive in hot themes, get bid up,
and the weak ones die before they ever enter this panel) rather than stock-picking skill.

Method (no reimplementation of the fill maths -- every arm is the same leg chain,
`etf_robust_pf.open_to_open_equity`, with the tradable universe narrowed):
  * first_bar(c) = the first bar the panel prices c; age(d, c) = (d - first_bar)/365.25y
  * arm `all_vt08`       = the production candidate (all ages, bond-free, 8% vol target)
  * arm `mature1_vt08`   = only names with >= 1 year of panel history at the decision
  * arm `mature3_vt08`   = only names with >= 3 years (a book you could have run in 2020
                           with funds that already existed then)
  * arm `young_only_vt08`= only names with < 3 years (the complement: if this arm alone
                           carries the headline, the headline is a young-listing effect)
  * pick census: for the production rule, the age bucket of each of the five picks at
    every rebalance -- the share of slots that went to a <1y name

The universe narrowing is causal: a name is dropped from the eligibility mask on every
bar where its age is below the arm's cut, using only the panel's own first bar.

Outputs results/etf_book_cohort_age.json; `check` re-derives the arm table from the
artifact (no recomputation) and refuses a face whose arms are not monotone in the
narrowing (the same rule on a smaller universe may earn less, but the printed `n_names`
and `cagr` must come from the same run).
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
from config import PATHS

IS_END = "2023-12-31"
REBAL, N_HOLD, COST = 20, 5, 0.0010
VT = 0.08
WANT = ("equity", "commodity", "convertible")  # bond-free, the production candidate
OUT = os.path.join(PATHS.results_dir, "etf_book_cohort_age.json")

# r2444: a fixed sample of large, always-traded names, so `check` can ask the panel
# directory "which bar can you price today" without loading 1.7k files (~0.1s).
PROBE_NAMES = ("510300", "510050", "510500", "512100", "588000", "518880", "511010",
               "159915", "512880", "511990", "159919", "512760", "516160", "512480",
               "512690", "515000", "512170", "159949", "159995", "512580",
               "515790", "515880", "159740", "513100")


ARMS = (
    ("all_vt08", None, None),
    ("mature1_vt08", 1.0, None),
    ("mature3_vt08", 3.0, None),
    ("young_only_vt08", None, 3.0),
    ("all_noVT", None, None),
    ("mature3_noVT", 3.0, None),
)


def first_bar(close):
    """First bar each column is priced on. A column with no price at all gets NaT."""
    out = {}
    for c in close.columns:
        s = close[c].first_valid_index()
        out[c] = s
    return pd.Series(out)


def age_years(close, fb=None):
    """Age of every name on every bar, in years, from the panel's own first bar."""
    fb = first_bar(close) if fb is None else fb
    age = pd.DataFrame(index=close.index, columns=close.columns, dtype=float)
    for c in close.columns:
        t0 = fb.get(c)
        if t0 is None or pd.isna(t0):
            age[c] = np.nan
            continue
        age[c] = (close.index - t0).days / 365.25
    return age


def restrict_amt(amt, age, min_years=None, max_years=None):
    """Narrow the eligibility face causally: a name leaves the universe on bars where its
    age is outside [min_years, max_years). amt NaN -> `build_score` marks it ineligible."""
    m = pd.DataFrame(True, index=amt.index, columns=amt.columns)
    if min_years is not None:
        m &= age >= min_years
    if max_years is not None:
        m &= age < max_years
    return amt.where(m)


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


def pick_census(close, amt, feats, age):
    """Age bucket of each of the five picks under the production rule, no sizing."""
    sc = E.build_score(close, amt, feats)
    dates = [d for d in close.index if d >= pd.Timestamp("2020-01-01")]
    rows = []
    for i in range(0, len(dates) - 1, REBAL):
        d = dates[i]
        s = sc.loc[d].dropna()
        if len(s) < N_HOLD:
            continue
        for name in s.nlargest(N_HOLD).index:
            a = age.at[d, name]
            if not np.isfinite(a):
                bucket = "unknown"
            elif a < 1.0:
                bucket = "<1y"
            elif a < 3.0:
                bucket = "1-3y"
            else:
                bucket = ">=3y"
            rows.append({"date": str(d.date()), "name": str(name), "age_years": float(a)
                         if np.isfinite(a) else None, "bucket": bucket})
    if not rows:
        return {"n_picks": 0, "buckets": {}}
    df = pd.DataFrame(rows)
    share = (df["bucket"].value_counts(normalize=True)).round(4).to_dict()
    return {"n_picks": int(len(df)), "buckets": share,
            "by_year": (df.assign(year=df["date"].str[:4])
                        .groupby(["year", "bucket"]).size().unstack(fill_value=0)
                        .to_dict(orient="index"))}


def run_arm(close, openp, amt, feats, label, min_years, max_years, vt):
    amt_i = restrict_amt(amt, age_years(close), min_years, max_years)
    sc = E.build_score(close, amt_i, feats)
    kw = {"vol_target": vt} if vt else {}
    ser, turn = R.open_to_open_equity(close, openp, amt_i, sc, rebal=REBAL,
                                      n_hold=N_HOLD, cost=COST, **kw)
    n_names = int(sc.notna().any(axis=0).sum())
    return ser, turn, n_names


def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT]
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)

    close, openp, amt = close[cols], openp[cols], amt[cols]
    age = age_years(close)

    out = {"cell": "N%d_R%d_%dbp" % (N_HOLD, REBAL, COST * 1e4),
           "execution": "decision at close t, execute at open t+1, hold to next open",
           "vol_target": VT, "universe": "bond-free (equity/commodity/convertible)",
           "n_universe": len(cols), "flips_repaired": int(n_flip),
           "arms": [], "pick_census": None}

    for label, lo, hi in ARMS:
        vt = None if label.endswith("noVT") else VT
        ser, turn, n_names = run_arm(close, openp, amt, feats, label, lo, hi, vt)
        report(ser, label, out["arms"], n_names=n_names)
        out["arms"][-1]["turnover_per_rebal"] = round(float(turn), 4)

    out["pick_census"] = pick_census(close, amt, feats, age)

    # The verdict is arithmetic on the printed arms, never a new measurement.
    by = {m["label"]: m for m in out["arms"]}
    a, m1, m3, yo = (by.get("all_vt08"), by.get("mature1_vt08"),
                     by.get("mature3_vt08"), by.get("young_only_vt08"))
    verdict = "UNMEASURED"
    if a and m3 and a.get("cagr") is not None and m3.get("cagr") is not None:
        gap = (m3["cagr"] - a["cagr"]) * 100.0
        out["mature3_gap_pp"] = round(gap, 4)
        out["mature1_gap_pp"] = round((m1["cagr"] - a["cagr"]) * 100.0, 4) \
            if m1 and m1.get("cagr") is not None else None
        out["young_only_cagr"] = round(yo["cagr"], 6) if yo and yo.get("cagr") else None
        if a["cagr"] <= 0:
            verdict = "NO_BASE_EDGE"
        elif gap >= -1.0:
            verdict = "SURVIVES_HISTORY_CUT"
        elif gap <= -4.0:
            verdict = "LEANS_ON_YOUNG_LISTINGS"
        else:
            verdict = "PARTIAL"
    out["verdict"] = verdict
    out["reads"] = {
        "all_vt08": "the production candidate, re-derived (should match the published 11.49%)",
        "mature3_vt08": "the same rule, only names that already had 3y of history",
        "young_only_vt08": "the complement; if this arm alone carries the headline, "
                           "the headline is a young-listing effect",
        "pick_census": "share of the five slots that went to each age bucket, production rule",
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    out["panel"] = {"last_bar": str(close.index[-1].date()), "n_names": len(cols)}
    out["generated"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("verdict", verdict, "->", OUT, flush=True)
    print(json.dumps({"mature3_gap_pp": out.get("mature3_gap_pp"),
                      "pick_buckets": out["pick_census"]["buckets"]}, ensure_ascii=False),
          flush=True)
    return 0


def panel_last_bar_probe(names=PROBE_NAMES, min_share=0.5, root=None):
    """The panel's effective last bar, read from a sample instead of the whole panel.

    Mirrors the shape of `etf_composite_pf.drop_hollow_tail`: a trailing bar is only a
    session when a majority of the sample prints on it, so a sparse half-day at the end
    of one file cannot move the answer. Returns None when no sample file can be read --
    the caller must treat that as unmeasurable, never as fresh (r2324).
    """
    root = root or PATHS.daily_dir
    seen = {}
    for n in names:
        p = os.path.join(root, n + ".csv")
        if not os.path.exists(p):
            continue
        try:
            df = pd.read_csv(p, usecols=["date"])
        except Exception:
            continue
        if df.empty:
            continue
        for d in df["date"].tail(5):
            k = str(d)[:10]
            seen[k] = seen.get(k, 0) + 1
    if not seen:
        return None
    need = max(1, int(len(names) * min_share))
    good = [d for d, n in seen.items() if n >= need]
    return max(good) if good else None


def is_stale(face_bar, panel_bar):
    """True = the face sits on an older bar than the panel can price.

    None = unmeasurable (no face stamp, or the probe could not read the panel): a third
    answer, not a pass (r2324: a guard that cannot read its source may not call it fresh).
    """
    if not face_bar or not panel_bar:
        return None
    return str(panel_bar) > str(face_bar)


def check():
    """Re-derive the arm table from the artifact. No recomputation of the engine."""
    if not os.path.exists(OUT):
        print("CHECK FAILED: face missing")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    # r2444: the check used to only re-read its own JSON, so it could never say it was
    # behind the panel (r1850) -- and `run_leg` only pays a refresh when the text says
    # STALE or "face missing". Ask the panel directory, not the face.
    face_bar = (d.get("panel") or {}).get("last_bar")
    panel_bar = panel_last_bar_probe()
    stale = is_stale(face_bar, panel_bar)
    if stale is True:
        print("STALE: the face was priced on %s, the panel now prices %s"
              % (face_bar, panel_bar))
        return 3
    if stale is None:
        print("PANEL TAIL UNMEASURABLE: face=%s probe=%s -- freshness not asserted"
              % (face_bar, panel_bar))
    bad = []
    arms = {m.get("label"): m for m in d.get("arms") or []}
    if len(arms) != len(ARMS):
        bad.append("arms=%d expected %d" % (len(arms), len(ARMS)))
    for key in ("n_universe", "verdict", "pick_census"):
        if key not in d:
            bad.append("missing %s" % key)
    a, m1, m3 = arms.get("all_vt08"), arms.get("mature1_vt08"), arms.get("mature3_vt08")
    if not (a and m1 and m3):
        bad.append("the three narrowing arms are not all printed")
    else:
        for m in (a, m1, m3):
            if m.get("n_names") is None:
                bad.append("%s has no n_names" % m.get("label"))
        if not (m3["n_names"] <= m1["n_names"] <= a["n_names"]):
            bad.append("n_names not monotone in the cut: all=%s m1=%s m3=%s"
                       % (a["n_names"], m1["n_names"], m3["n_names"]))
        gap = round((m3["cagr"] - a["cagr"]) * 100.0, 4)
        if d.get("mature3_gap_pp") is None or abs(gap - d["mature3_gap_pp"]) > 0.001:
            bad.append("mature3_gap_pp=%s is not m3-a" % d.get("mature3_gap_pp"))
    cb = (d.get("pick_census") or {}).get("buckets") or {}
    if cb and abs(sum(cb.values()) - 1.0) > 0.005:
        bad.append("pick buckets do not sum to 1: %s" % cb)
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 3
    print("CHECK OK arms=%d universe=%d verdict=%s mature3_gap=%spp"
          % (len(arms), d["n_universe"], d["verdict"], d.get("mature3_gap_pp")))
    return 0


def selftest():
    """The gate must be shown to speak: the two pure helpers on a synthetic panel."""
    idx = pd.to_datetime(["2018-01-01", "2019-01-01", "2020-01-01", "2021-01-01"])
    close = pd.DataFrame({"a": [1.0] * 4, "b": [1.0] * 4}, index=idx)
    close.loc[idx[:2], "b"] = np.nan      # b starts on 2020-01-01 (2y after a)
    fb = first_bar(close)
    ok = []
    ok.append(("first_bar skips the empty head", fb["b"] == idx[2]))
    age = age_years(close, fb)
    ok.append(("age is measured from each name's own first bar",
               abs(age.at[idx[-1], "b"] - 1.0) < 0.01
               and abs(age.at[idx[-1], "a"] - 3.0) < 0.01))
    amt = pd.DataFrame(1e9, index=idx, columns=["a", "b"])
    r1 = restrict_amt(amt, age, min_years=1.5)
    ok.append(("a 1.5y cut drops the young name and keeps the old one",
               np.isnan(r1.at[idx[-1], "b"]) and np.isfinite(r1.at[idx[-1], "a"])))
    r2 = restrict_amt(amt, age, max_years=1.5)
    ok.append(("the complement keeps the young name",
               np.isfinite(r2.at[idx[-1], "b"]) and np.isnan(r2.at[idx[-1], "a"])))
    r3 = restrict_amt(amt, age)
    ok.append(("no cut keeps everything", bool(r3.notna().all().all())))
    # A name whose age cannot be measured (no price at all) must stay out of every arm.
    close2 = close.copy()
    close2["c"] = np.nan
    age2 = age_years(close2)
    ok.append(("an unpriced name has no age (never eligible by age)",
               not np.isfinite(age2["c"]).any()))
    # r2444: the staleness probe must be shown to speak, and to say "unmeasurable"
    # rather than "fresh" when it cannot read the panel.
    import shutil
    import tempfile
    td = tempfile.mkdtemp(prefix="cohort_probe_")
    names = ["A", "B", "C", "D"]
    days = ["2026-12-01", "2026-12-02", "2026-12-03"]
    try:
        for i, n in enumerate(names):
            rows = days if i < 3 else days[:2]   # three print 12-03, one stops at 12-02
            with open(os.path.join(td, n + ".csv"), "w", encoding="utf-8") as fh:
                fh.write("date,close\n")
                for d in rows:
                    fh.write("%s,1.0\n" % d)
        ok.append(("the probe takes the majority bar, not one file's extra day",
                   panel_last_bar_probe(tuple(names), root=td) == "2026-12-03"))
        sparse = tempfile.mkdtemp(prefix="cohort_sparse_")
        try:
            with open(os.path.join(sparse, "A.csv"), "w", encoding="utf-8") as fh:
                fh.write("date,close\n2026-12-03,1.0\n")
            ok.append(("one name out of four is not a session (sparse tail dropped)",
                       panel_last_bar_probe(("A", "B", "C", "D"), root=sparse) is None))
        finally:
            shutil.rmtree(sparse, ignore_errors=True)
    finally:
        shutil.rmtree(td, ignore_errors=True)
    ok.append(("stale is a comparison, and unmeasurable is not fresh",
               is_stale("2026-12-02", "2026-12-03") is True
               and is_stale("2026-12-03", "2026-12-03") is False
               and is_stale(None, "2026-12-03") is None))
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
