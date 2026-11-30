"""Does one non-live file in data/daily actually change the book's picks -- and its money?

r2329 named the defect: `_stem_key` collapses `sh|sz<code>` twins but leaves any other
stem as its own key, so the dated slice `510880_t73.csv` enters the cross-section as a
second instrument next to the live `sh510880.csv`. That audit could only print an UPPER
BOUND -- "this file could have been ranked on N days", not "it was, and here is what it
cost". A count of days is not a number a holder can act on.

This face prices the seat. Same engine (`etf_robust_pf.open_to_open_equity`), same score
(`etf_composite_pf.build_score`), same cell (20-bar rebalance / 5 slots / 8 bp per side),
two panels that differ in exactly one thing:

  A_as_shipped  the panel exactly as `etf_composite_pf.build_panel()` builds it -- every
                key `_stem_key` produces, dated slices included
  B_live_only   the same price files with every key that is not a live six-digit code
                dropped before the panel is built

Then it counts what a count alone cannot answer:
  * how many rebalances held the fake seat at all, and how many held it ALONGSIDE its
    live twin (the book paying 2/5 of its weight to one ETF);
  * the CAGR / vol / sharpe / drawdown difference between the two arms -- in both halves
    of the sample, so a gap that only lives in one regime is not read as a law;
  * at the latest bar, whether a name that is past both gates but priced on a STALE bar
    (`sz159650`, 2 sessions behind) is actually in the published book.

Honesty rails:
  * the fake's bars stop at its own tail, so it drops out of the cross-section once its
    amount gate sees no print -- this face therefore separates "could be double-counted"
    from "was held twice" instead of quoting the audit's upper bound as a fact;
  * features are computed once on the superset panel and reindexed to the live-only
    columns; `column_independence_proof()` recomputes them on a random sub-panel and
    asserts the frames agree, so the saving cannot silently change the second arm;
  * a laggard is named by its own last bar versus the panel tail, never by "is it in the
    book today" (r1850 family) -- and being selected is printed separately from being stale.

Usage:
    python scripts/etf_book_universe_leg_impact.py run
    python scripts/etf_book_universe_leg_impact.py check
    python scripts/etf_book_universe_leg_impact.py selftest
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E          # noqa: E402
import etf_robust_pf as R             # noqa: E402
import etf_equity_alpha as A          # noqa: E402
from engine.factors import compute_all  # noqa: E402

REBAL = 20
N_HOLD = 5
COST = E.COST
LIVE = re.compile(r"^\d{6}$")
MATERIAL_PP = 0.0020        # 0.2 pp of CAGR is the smallest "the money moved" line, frozen
                            # before any number was read
HALF_SPLIT = "2024-01-01"

OUT = os.path.join(ROOT, "results", "etf_book_universe_leg_impact.json")
DOC = os.path.join(ROOT, "research", "ETF_BOOK_UNIVERSE_LEG_IMPACT.md")
ANCHOR = os.path.join(ROOT, "data", "daily", "510300.csv")
BEGIN = "<!-- BEGIN GENERATED (scripts/etf_book_universe_leg_impact.py run) -->"
END = "<!-- END GENERATED -->"

ARMS = ("A_as_shipped", "B_live_only")
RULE = {
    "A_as_shipped": "panel as build_panel() builds it (non-live stems keep their own key)",
    "B_live_only": "same prices, every key that is not a live six-digit code dropped",
}


# ------------------------------------------------------------------ panel

def clean_dedupe(prices):
    """`E._dedupe`'s rule, then drop every key that is not a live six-digit code.

    Kept next to the loader's own key function on purpose: the defect is not that
    `_stem_key` is wrong for twins, it is that it has no opinion about a stem that is
    neither a bare code nor a prefixed one.
    """
    out = {}
    for key, frame in E._dedupe(prices).items():
        if LIVE.fullmatch(key):
            out[key] = frame
    return out


def panel_from(prices, bench=None, feats=None):
    """`E.build_panel()`'s body over a caller-supplied prices dict.

    `feats` lets a second arm reuse the superset features; the column-independence proof
    in derive() is what makes that reuse honest instead of convenient.
    """
    close = pd.DataFrame({s: p["close"] for s, p in prices.items()}).sort_index()
    openp = pd.DataFrame({s: p["open"] for s, p in prices.items()}).sort_index()
    vol = pd.DataFrame({s: p["volume"] for s, p in prices.items()}).sort_index()
    close = close.replace(0.0, np.nan)
    close, dropped = E.drop_hollow_tail(close)
    if dropped:
        openp = openp.loc[close.index]
        vol = vol.loc[close.index]
    if feats is None:
        feats = compute_all(prices, bench)
    else:
        feats = {k: f.reindex(columns=close.columns) for k, f in feats.items()}
    amt = (close * vol).rolling(20, min_periods=10).median()
    return close, openp, amt, feats


def read_bench():
    bp = os.path.join(E.PATHS.basic_dir, "csi300.csv")
    if not os.path.exists(bp):
        return None
    return pd.read_csv(bp, parse_dates=["date"]).set_index("date")["close"]


def column_independence_proof(prices, feats, cols, n=40, seed=11):
    """Recompute the six ranked factors on a random sub-panel and compare frames.

    Every body in engine/factors.py is a per-symbol time-series operator, so a factor
    frame computed on the superset must equal the one computed on a subset, column for
    column. This proves it on real files instead of asserting it in prose.
    """
    cols = [c for c in cols if c in prices]
    if len(cols) <= n:
        sample = cols
    else:
        rng = np.random.RandomState(seed)
        sample = list(rng.choice(cols, size=n, replace=False))
    sub = {c: prices[c] for c in sample}
    sub_feats = compute_all(sub, None)
    worst, checked = 0.0, 0
    for k in E.SIGNS:
        a = feats.get(k)
        b = sub_feats.get(k)
        if a is None or b is None:
            continue
        a = a.reindex(columns=sample)
        b = b.reindex(columns=sample)
        diff = (a - b).abs()
        m = float(np.nanmax(diff.values)) if diff.size else 0.0
        worst = max(worst, 0.0 if not np.isfinite(m) else m)
        checked += 1
    return {"factors_checked": checked, "columns_sampled": len(sample),
            "max_abs_diff": worst, "identical": bool(worst <= 1e-12)}


# ------------------------------------------------------------------ arms

def record_hook(rec):
    """Plain top-n selection, recorded -- bit-identical to the engine's default rule."""
    def hook(row, held, n_hold, d):
        s = row.dropna().sort_values(ascending=False)
        picks = list(s.index[:n_hold])
        rec.append({"date": str(pd.Timestamp(d).date()), "picks": picks})
        return picks
    return hook


def run_arm(close, openp, amt, feats):
    score = E.build_score(close, amt, feats)
    close, openp, n_flip = A.repair_flips(close, openp)
    close = close.dropna(how="all")
    openp = openp.reindex(columns=close.columns)
    amt = amt.reindex(columns=close.columns)
    score = score.reindex(columns=close.columns)
    rec = []
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                      select_hook=record_hook(rec))
    return ser, float(turn), rec, int(n_flip), close


def census(rec, fake_keys, live_of):
    """What the fake seat actually did inside THIS arm's decisions."""
    n_fake = n_double = n_fake_only = 0
    double_dates = []
    for r in rec:
        picks = set(r["picks"])
        hit = picks & fake_keys
        if not hit:
            continue
        n_fake += 1
        twins = any(live_of.get(f) in picks for f in hit if live_of.get(f))
        if twins:
            n_double += 1
            double_dates.append(r["date"])
        else:
            n_fake_only += 1
    return {
        "n_decisions": len(rec),
        "n_with_fake": n_fake,
        "n_double_seat": n_double,
        "n_fake_without_twin": n_fake_only,
        "first_double": double_dates[0] if double_dates else None,
        "last_double": double_dates[-1] if double_dates else None,
        "double_weight_share": (2.0 / N_HOLD) if n_double else 0.0,
    }


def stale_selectable(close, picks):
    """Names in this list whose own last bar sits behind the panel's last bar."""
    tail = close.index[-1]
    out = []
    for name in picks:
        if name not in close.columns:
            out.append({"name": name, "last_bar": None, "sessions_behind": None})
            continue
        last = close[name].last_valid_index()
        if last is None:
            continue
        behind = int((close.index > last).sum())
        if behind > 0:
            out.append({"name": name, "last_bar": str(pd.Timestamp(last).date()),
                        "sessions_behind": behind, "panel_tail": str(pd.Timestamp(tail).date())})
    return out


def list_diff(ra, rb):
    """Where the two arms actually decide differently.

    A list that holds the same names in another order is the same decision -- ties in the
    score are broken by whatever order the panel carries. Counting it as a difference
    would inflate "the defect changed N decisions" with bookkeeping (r1788 family: the
    ruler has to measure the thing the sentence claims).
    """
    by_b = {r["date"]: r["picks"] for r in rb}
    n_comp, n_names, n_order = 0, 0, 0
    dates = []
    for r in ra:
        other = by_b.get(r["date"])
        if other is None:
            continue
        sa, sb = set(r["picks"]), set(other)
        if sa != sb:
            n_comp += 1
            n_names += len(sa ^ sb)
            dates.append({"date": r["date"], "as_shipped": list(r["picks"]),
                          "live_only": list(other),
                          "only_as_shipped": sorted(sa - sb),
                          "only_live_only": sorted(sb - sa)})
        elif list(r["picks"]) != list(other):
            n_order += 1
    return {"n_dates_differ": n_comp, "n_names_differ_total": n_names,
            "n_dates_order_only": n_order, "dates": dates}


def twin_price_check(as_is, fake, live):
    """Is the non-live file the same price series as the live ETF it copies?

    If the two closes agree on their shared dates, the defect is purely a double weight.
    If they differ, the book was also priced on a differently-adjusted series -- a
    different (and worse) problem, so the two must not share one sentence.
    """
    if not fake or not live or fake not in as_is or live not in as_is:
        return None
    a = as_is[fake]["close"].dropna()
    b = as_is[live]["close"].dropna()
    common = a.index.intersection(b.index)
    if not len(common):
        return {"n_common": 0, "identical": None}
    rel = (a.loc[common] / b.loc[common] - 1.0).abs()
    return {"n_common": int(len(common)), "max_abs_rel_diff": float(rel.max()),
            "median_abs_rel_diff": float(rel.median()),
            "first_common": str(pd.Timestamp(common[0]).date()),
            "last_common": str(pd.Timestamp(common[-1]).date()),
            "identical": bool(float(rel.max()) <= 1e-9)}


def verdict_of(arms, cen, material_pp=MATERIAL_PP):
    gap = arms["A_as_shipped"]["cagr"] - arms["B_live_only"]["cagr"]
    dd_gap = arms["A_as_shipped"]["maxdd"] - arms["B_live_only"]["maxdd"]
    if cen["n_double_seat"] > 0 and abs(gap) >= material_pp:
        return ("DOUBLE_SEAT_MOVED_MONEY",
                "the book held the fake seat next to its live twin on %d rebalance(s) "
                "(%s..%s, 2 of %d slots on one ETF) and the CAGR gap vs the live-only "
                "panel is %+.2f pp with a %+.2f pp drawdown difference"
                % (cen["n_double_seat"], cen["first_double"], cen["last_double"],
                   N_HOLD, gap * 100, dd_gap * 100))
    if cen["n_double_seat"] > 0:
        return ("DOUBLE_SEAT_MONEY_UNMOVED",
                "the book held the fake seat next to its live twin on %d rebalance(s) "
                "but the CAGR gap is only %+.2f pp (< %.1f pp), so the defect is a "
                "concentration/legibility risk here, not a return leak"
                % (cen["n_double_seat"], gap * 100, material_pp * 100))
    if cen["n_with_fake"] > 0:
        return ("FAKE_SEATED_WITHOUT_ITS_TWIN",
                "the fake seat was picked on %d rebalance(s) but never alongside its live "
                "twin; the duplicate ranking exists, the double weight does not"
                % cen["n_with_fake"])
    return ("FAKE_NEVER_SEATED",
            "no rebalance in this arm's window ever picked a non-live key; the defect is "
            "structural (it can be ranked) rather than realised")


def derive():
    prices = E._load_prices()
    bench = read_bench()
    as_is = E._dedupe(prices)
    clean = clean_dedupe(prices)
    dropped = sorted(set(as_is) - set(clean))
    # the fake -> live twin map, for the census (510880_t73 -> 510880)
    live_of = {}
    for stem in dropped:
        code = stem[:6]
        live_of[stem] = code if LIVE.fullmatch(code) and code in clean else None

    feats_all = compute_all(as_is, bench)
    sig_feats = {k: feats_all[k] for k in E.SIGNS if k in feats_all}
    proof = column_independence_proof(as_is, sig_feats, list(clean), n=40)
    del feats_all

    ser = {}
    rec = {}
    turn = {}
    flips = {}
    close_of = {}
    eligible = {}
    for arm, px in (("A_as_shipped", as_is), ("B_live_only", clean)):
        close, openp, amt, feats = panel_from(px, bench=bench, feats=sig_feats)
        if arm == "A_as_shipped":
            hist = close.notna().cumsum()
            for k in dropped:
                if k not in amt.columns:
                    continue
                gate = (amt[k] >= E.MIN_AMT) & (hist[k] >= E.MIN_HIST)
                eligible[k] = int(gate.fillna(False).sum())
        ser[arm], turn[arm], rec[arm], flips[arm], close_a = run_arm(close, openp, amt, feats)
        close_of[arm] = close_a
        del close, openp, amt, feats

    arms = {}
    for arm in ARMS:
        st = E_metrics(ser[arm])
        st.update({"rule": RULE[arm], "turnover": round(turn[arm], 4),
                   "equity_first": round(float(ser[arm].iloc[0]), 8),
                   "equity_last": round(float(ser[arm].iloc[-1]), 8),
                   "first_bar": str(ser[arm].index[0].date()),
                   "last_bar": str(ser[arm].index[-1].date()),
                   "keys": len(close_of[arm].columns)})
        arms[arm] = st

    fake_keys = set(dropped)
    cen_a = census(rec["A_as_shipped"], fake_keys, live_of)
    cen_b = census(rec["B_live_only"], fake_keys, live_of)

    # what the book actually holds at its last rebalance, and whether any held name is
    # priced on a stale bar (named by its own tail, never by "is it in the book")
    latest = {}
    for arm in ARMS:
        cl = close_of[arm]
        picks = rec[arm][-1]["picks"] if rec[arm] else []
        latest[arm] = {
            "panel_tail": str(pd.Timestamp(cl.index[-1]).date()),
            "last_rebalance_date": rec[arm][-1]["date"] if rec[arm] else None,
            "picks": picks,
            "own_last_bar": {p: (str(pd.Timestamp(cl[p].last_valid_index()).date())
                                 if p in cl.columns and cl[p].last_valid_index() is not None
                                 else None) for p in picks},
            "stale_in_book": stale_selectable(cl, picks),
        }

    halves = {}
    for label, lo, hi in (("is", None, HALF_SPLIT), ("oos", HALF_SPLIT, None)):
        halves[label] = {}
        for arm in ARMS:
            s = ser[arm]
            if lo:
                s = s[s.index >= lo]
            if hi:
                s = s[s.index < hi]
            halves[label][arm] = E_metrics(s)

    gap = {label: halves[label]["A_as_shipped"]["cagr"] - halves[label]["B_live_only"]["cagr"]
           for label in halves}
    comp = list_diff(rec["A_as_shipped"], rec["B_live_only"])
    twin = twin_price_check(as_is, dropped[0] if dropped else None,
                            (live_of.get(dropped[0]) if dropped else None))
    verdict = verdict_of(arms, cen_a)

    face = {
        "evidence_cutoff": str(close_of["B_live_only"].index[-1].date()),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "script": "scripts/etf_book_universe_leg_impact.py",
        "cell": {"rebal": REBAL, "n_hold": N_HOLD, "cost_per_side": COST,
                 "start": R.START, "half_split": HALF_SPLIT,
                 "material_pp": MATERIAL_PP},
        "universe": {"n_files_loaded": len(prices), "n_keys_as_shipped": len(as_is),
                     "n_keys_live_only": len(clean), "dropped": dropped,
                     "live_of": live_of,
                     "dropped_bars": {k: int(as_is[k]["close"].notna().sum())
                                      for k in dropped},
                     "dropped_eligible_bars": eligible,
                     "dropped_first_last": {
                         k: [str(pd.Timestamp(as_is[k].index[0]).date()),
                             str(pd.Timestamp(as_is[k].index[-1]).date())]
                         for k in dropped}},
        "column_independence": proof,
        "twin_price_check": twin,
        "arms": arms,
        "census_as_shipped": cen_a,
        "census_live_only": cen_b,
        "list_diff": comp,
        "halves": halves,
        "cagr_gap_pp": {k: round(v * 100, 4) for k, v in gap.items()},
        "gap_pp": round((arms["A_as_shipped"]["cagr"] - arms["B_live_only"]["cagr"]) * 100, 4),
        "dd_gap_pp": round((arms["A_as_shipped"]["maxdd"] - arms["B_live_only"]["maxdd"]) * 100, 4),
        "turnover_gap": round(turn["A_as_shipped"] - turn["B_live_only"], 4),
        "latest": latest,
        "flips_repaired": int(flips["B_live_only"]),
        "verdict": verdict[0],
        "verdict_reason": verdict[1],
        "anchor_tail_bar": _tail_date(ANCHOR),
    }
    json.dump(face, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return face


def E_metrics(ser):
    """Shared stats (cagr/vol/sharpe/maxdd/worst_year/bars) -- never re-implement."""
    import etf_book_effective_bets as M
    return M.stats_of(ser)


def _tail_date(path):
    """Last date in a daily CSV, read from the file itself (external anchor, r1850)."""
    if not os.path.exists(path):
        return None
    last = None
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        fh.readline()
        for line in fh:
            if line.strip():
                last = line
    if not last:
        return None
    cell = last.split(",")[0].strip().strip('"')
    return cell[:10] if len(cell) >= 10 else None


# ------------------------------------------------------------------ render

def render_block(f):
    a, b = f["arms"]["A_as_shipped"], f["arms"]["B_live_only"]
    u, cen = f["universe"], f["census_as_shipped"]
    L = []
    L.append("Book cutoff **%s**, r%d / n%d, %.2f bp per side. The two panels hold the "
             "same price files; B drops %d key(s) whose stem is not a live six-digit code "
             "(%s). %d keys as shipped -> %d live keys." % (
                 f["evidence_cutoff"], f["cell"]["rebal"], f["cell"]["n_hold"],
                 f["cell"]["cost_per_side"] * 1e4, len(u["dropped"]),
                 ", ".join("`%s`" % k for k in u["dropped"]) or "none",
                 u["n_keys_as_shipped"], u["n_keys_live_only"]))
    elig = u.get("dropped_eligible_bars") or {}
    if elig:
        L.append("")
        L.append("The dropped file(s) cleared both gates (>= %d bars, >= %.0fM 20d amount) on "
                 "%s bar(s); the census below is how many of those the book actually spent a "
                 "slot on. Rankable and held are different quantities (r2329's upper bound)."
                 % (E.MIN_HIST, E.MIN_AMT / 1e6,
                    " / ".join("`%s`: %d" % (k, v) for k, v in sorted(elig.items()))))
    L.append("")
    L.append("| arm | cagr | vol | sharpe | maxdd | worst year | turnover |")
    L.append("|---|---|---|---|---|---|---|")
    for arm in ARMS:
        r = f["arms"][arm]
        L.append("| %s | %.2f%% | %.2f%% | %.3f | %.2f%% | %.2f%% | %.3f |" % (
            arm, r["cagr"] * 100, r["vol"] * 100, r["sharpe"], r["maxdd"] * 100,
            r["worst_year"] * 100, r["turnover"]))
    L.append("")
    L.append("Gap (as shipped minus live-only): **%+.2f pp** CAGR, **%+.2f pp** drawdown, "
             "turnover %+.3f. The materiality line was fixed before the run at %.1f pp."
             % (f["gap_pp"], f["dd_gap_pp"], f["turnover_gap"],
                f["cell"]["material_pp"] * 100))
    L.append("")
    L.append("### what the extra seat actually did")
    L.append("")
    L.append("| | as shipped | live only |")
    L.append("|---|---|---|")
    L.append("| decisions | %d | %d |" % (cen["n_decisions"], f["census_live_only"]["n_decisions"]))
    L.append("| decisions holding a non-live key | %d | %d |"
             % (cen["n_with_fake"], f["census_live_only"]["n_with_fake"]))
    L.append("| of those, held next to its own live twin (2/5 of the book on one ETF) | %d | %d |"
             % (cen["n_double_seat"], f["census_live_only"]["n_double_seat"]))
    L.append("| of those, held without its twin | %d | %d |"
             % (cen["n_fake_without_twin"], f["census_live_only"]["n_fake_without_twin"]))
    L.append("| first / last double-held bar | %s / %s | %s / %s |" % (
        cen["first_double"], cen["last_double"],
        f["census_live_only"]["first_double"], f["census_live_only"]["last_double"]))
    L.append("| decision bars whose composition differs between the arms | %d (%d name-slot(s)) | |"
             % (f["list_diff"]["n_dates_differ"], f["list_diff"]["n_names_differ_total"]))
    L.append("| decision bars that differ only in name ORDER (same five names) | %d | |"
             % f["list_diff"]["n_dates_order_only"])
    L.append("")
    tw = f.get("twin_price_check")
    if tw and tw.get("n_common"):
        L.append("The file is priced %s the live ETF: %d shared date(s) (%s..%s), max "
                 "relative close difference **%.3g**, so %s" % (
                     "identically to" if tw.get("identical") else "DIFFERENTLY from",
                     tw["n_common"], tw["first_common"], tw["last_common"],
                     tw["max_abs_rel_diff"],
                     "the defect is a double WEIGHT, not a differently adjusted series."
                     if tw.get("identical") else
                     "the book could also have been priced on a differently adjusted "
                     "series -- a separate defect from the double weight."))
        L.append("")
    for row in f["list_diff"].get("dates") or []:
        L.append("| %s | %s | %s |" % (row["date"], ", ".join(row["as_shipped"]),
                                       ", ".join(row["live_only"])))
    if f["list_diff"].get("dates"):
        L.append("")
        L.append("(above, each row: decision date | as-shipped book | live-only book)")
    L.append("")
    L.append("### does the gap live in both halves")
    L.append("")
    L.append("| half | as shipped cagr | live only cagr | gap |")
    L.append("|---|---|---|---|")
    for label in ("is", "oos"):
        h = f["halves"][label]
        L.append("| %s | %.2f%% | %.2f%% | %+.2f pp |" % (
            label.upper(), h["A_as_shipped"]["cagr"] * 100,
            h["B_live_only"]["cagr"] * 100, f["cagr_gap_pp"][label]))
    L.append("")
    L.append("### the book at its last rebalance")
    L.append("")
    lv = f["latest"]["B_live_only"]
    L.append("Last rebalance **%s** on a panel whose tail bar is %s. Live-only book: %s." % (
        lv["last_rebalance_date"], lv["panel_tail"],
        ", ".join("`%s`" % p for p in lv["picks"]) or "none"))
    st = lv["stale_in_book"]
    if st:
        L.append("")
        L.append("Held but priced on a stale bar: %s." % "; ".join(
            "`%s` last bar %s, %d session(s) behind the panel tail %s"
            % (x["name"], x["last_bar"], x["sessions_behind"], x["panel_tail"]) for x in st))
    else:
        L.append("")
        L.append("No held name is priced on a stale bar at this rebalance.")
    L.append("")
    L.append("### how the second arm was allowed to reuse the first arm's features")
    L.append("")
    cip = f["column_independence"]
    L.append("Features are computed once on the superset panel and reindexed. "
             "`column_independence_proof()` recomputed %d ranked factor(s) on a random "
             "%d-column sub-panel: max absolute difference **%.3g** (%s)."
             % (cip["factors_checked"], cip["columns_sampled"], cip["max_abs_diff"],
                "bit-identical" if cip["identical"] else "NOT identical -- the second arm is invalid"))
    L.append("")
    L.append("### verdict")
    L.append("")
    L.append("`%s` -- %s" % (f["verdict"], f["verdict_reason"]))
    return "\n".join(L)


def write_doc(face, path=None):
    path = path or DOC
    block = BEGIN + "\n" + render_block(face) + "\n" + END
    if os.path.exists(path):
        txt = io.open(path, encoding="utf-8").read()
        if BEGIN in txt and END in txt:
            txt = txt.split(BEGIN)[0] + block + txt.split(END)[1]
        else:
            txt = txt.rstrip() + "\n\n" + block + "\n"
    else:
        txt = ("# One file that is not an instrument\n\n"
               "r2329 counted days on which a non-live stem in `data/daily` could be ranked "
               "next to the live ETF it copies. This page prices that seat: the same engine "
               "and score on the panel as shipped and on the panel with every non-live key "
               "dropped, plus what the book actually held.\n\n" + block + "\n")
    io.open(path, "w", encoding="utf-8").write(txt)


# ------------------------------------------------------------------ check

def check(path=None, anchor=None):
    path = path or OUT
    if not os.path.exists(path):
        print("MISSING FACE -- face missing")
        return 3
    f = json.load(io.open(path, encoding="utf-8"))
    bad, stale = [], []
    for arm in ARMS:
        r = (f.get("arms") or {}).get(arm)
        if not r:
            bad.append("arm %s missing" % arm)
            continue
        yrs, eq0, eq1 = r.get("years"), r.get("equity_first"), r.get("equity_last")
        if yrs and eq0 and eq1:
            rec = (eq1 / eq0) ** (1.0 / yrs) - 1.0
            if abs(rec - r["cagr"]) > 1e-6:
                bad.append("%s cagr does not follow its own curve" % arm)
    u = f.get("universe") or {}
    if (u.get("n_keys_as_shipped", 0) - u.get("n_keys_live_only", 0)) != len(u.get("dropped") or []):
        bad.append("key-count difference does not equal the dropped list")
    cen = f.get("census_as_shipped") or {}
    if cen.get("n_double_seat", 0) > cen.get("n_with_fake", 0):
        bad.append("more double-held bars than bars holding a non-live key at all")
    if cen.get("n_with_fake", 0) > cen.get("n_decisions", 0):
        bad.append("more fake-held bars than decisions")
    if (f.get("census_live_only") or {}).get("n_with_fake", 0) != 0:
        bad.append("the live-only arm still holds a non-live key")
    cip = f.get("column_independence") or {}
    if not cip.get("identical"):
        bad.append("the second arm reused features that are NOT column-independent "
                   "(max diff %r)" % cip.get("max_abs_diff"))
    gap = (f.get("arms", {}).get("A_as_shipped", {}).get("cagr", 0.0)
           - f.get("arms", {}).get("B_live_only", {}).get("cagr", 0.0))
    if abs(gap * 100 - f.get("gap_pp", 0.0)) > 1e-3:
        bad.append("the printed gap does not follow the two arms")
    ld = f.get("list_diff") or {}
    if ld.get("n_dates_differ", 0) == 0 and abs(gap) > 1e-12:
        bad.append("the arms never pick a different composition yet the curve moved -- "
                   "one of the two arms is not the panel it claims to be")
    if len(ld.get("dates") or []) != ld.get("n_dates_differ", -1):
        bad.append("the printed differing dates do not match the counter")
    tail = _tail_date(anchor or ANCHOR)
    if tail is None:
        print("CHECK: anchor %s unreadable -- freshness UNMEASURABLE, not OK"
              % (anchor or ANCHOR))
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
    print("CHECK OK: %d keys -> %d live, %d decisions, %d double-held, gap %+.2f pp, "
          "cutoff %s (anchor %s), verdict %s"
          % (u.get("n_keys_as_shipped"), u.get("n_keys_live_only"),
             cen.get("n_decisions"), cen.get("n_double_seat"), f.get("gap_pp"),
             f.get("evidence_cutoff"), tail, f.get("verdict")))
    return 0


# ------------------------------------------------------------------ selftest

def _frame(dates, closes):
    idx = pd.to_datetime(dates)
    return pd.DataFrame({"open": closes, "high": closes, "low": closes,
                         "close": closes, "volume": 1e6}, index=idx)


def selftest():
    legs, fails = 0, []

    def leg(name, cond):
        nonlocal legs
        legs += 1
        if not cond:
            fails.append(name)

    dates = ["2026-01-05", "2026-01-06", "2026-01-07"]
    px = {
        "sh510880": _frame(dates, [3.0, 3.1, 3.2]),
        "510880": _frame(dates, [3.0, 3.1, 3.2]),
        "510880_t73": _frame(dates, [2.0, 2.05, 2.1]),
        "sz159650": _frame(dates, [100.0, 100.5, 101.0]),
    }
    as_is = E._dedupe(px)
    clean = clean_dedupe(px)

    leg("the loader's rule keeps a dated slice as its own key",
        "510880_t73" in as_is and "510880" in as_is)
    leg("clean_dedupe drops the dated slice and keeps the live code",
        "510880_t73" not in clean and "510880" in clean)
    leg("clean_dedupe collapses the prefixed twin onto the live code",
        len([k for k in clean if k.endswith("510880")]) == 1 and "159650" in clean)
    leg("clean_dedupe agrees with _dedupe on every live key",
        all(k in as_is for k in clean))
    leg("a bare six-digit code is live, a suffixed stem is not",
        bool(LIVE.fullmatch("510880")) and not LIVE.fullmatch("510880_t73")
        and not LIVE.fullmatch("sh510880"))

    # census: one arm holds fake+twin, another holds the fake alone
    rec_double = [{"date": "d1", "picks": ["510880_t73", "510880", "A", "B", "C"]},
                  {"date": "d2", "picks": ["A", "B", "C", "D", "E"]},
                  {"date": "d3", "picks": ["510880_t73", "A", "B", "C", "D"]}]
    cen = census(rec_double, {"510880_t73"}, {"510880_t73": "510880"})
    leg("census counts the double-held bar", cen["n_double_seat"] == 1)
    leg("census counts the fake-only bar separately", cen["n_fake_without_twin"] == 1)
    leg("census reports the double weight as 2/n_hold", abs(cen["double_weight_share"] - 0.4) < 1e-12)

    arms_moved = {"A_as_shipped": {"cagr": 0.10, "maxdd": -0.20},
                  "B_live_only": {"cagr": 0.08, "maxdd": -0.18}}
    arms_same = {"A_as_shipped": {"cagr": 0.10, "maxdd": -0.20},
                 "B_live_only": {"cagr": 0.0999, "maxdd": -0.20}}
    legs_v = verdict_of(arms_moved, {"n_double_seat": 3, "n_with_fake": 5,
                                     "first_double": "d1", "last_double": "d3"})
    leg("verdict calls a >= material gap MOVED_MONEY", legs_v[0] == "DOUBLE_SEAT_MOVED_MONEY")
    leg("verdict calls a sub-material gap MONEY_UNMOVED",
        verdict_of(arms_same, {"n_double_seat": 3, "n_with_fake": 3})[0]
        == "DOUBLE_SEAT_MONEY_UNMOVED")
    leg("verdict calls a never-seated fake NEVER_SEATED",
        verdict_of(arms_moved, {"n_double_seat": 0, "n_with_fake": 0})[0]
        == "FAKE_NEVER_SEATED")

    # stale-selectable names are named by their own tail, not by "is it picked"
    d2 = ["2026-01-05", "2026-01-06", "2026-01-07"]
    cl = pd.DataFrame({"sh510880": [3.0, 3.1, 3.2], "sz159650": [100.0, 100.5, np.nan]},
                      index=pd.to_datetime(d2))
    st = stale_selectable(cl, ["sh510880", "sz159650"])
    leg("a name whose own bar stops early is named stale with its gap",
        len(st) == 1 and st[0]["name"] == "sz159650" and st[0]["sessions_behind"] == 1)
    leg("a name printing on the panel tail is not stale",
        not any(x["name"] == "sh510880" for x in st))

    # an order-only difference is not a decision difference
    d_ra = [{"date": "d1", "picks": ["A", "B", "C", "D", "E"]},
            {"date": "d2", "picks": ["A", "B", "C", "D", "E"]}]
    d_rb = [{"date": "d1", "picks": ["B", "A", "C", "D", "E"]},
            {"date": "d2", "picks": ["A", "B", "C", "D", "F"]}]
    dd = list_diff(d_ra, d_rb)
    leg("list_diff counts an order-only change as no decision change",
        dd["n_dates_differ"] == 1 and dd["n_dates_order_only"] == 1)
    leg("list_diff names the swapped name", dd["dates"][0]["only_live_only"] == ["F"])

    tw = twin_price_check(
        {"510880_t73": _frame(dates, [2.0, 2.05, 2.1]),
         "510880": _frame(dates, [2.0, 2.05, 2.1])}, "510880_t73", "510880")
    leg("twin_price_check calls identical closes identical",
        tw["identical"] is True and tw["n_common"] == 3)
    tw2 = twin_price_check(
        {"510880_t73": _frame(dates, [2.0, 2.05, 2.1]),
         "510880": _frame(dates, [3.0, 3.1, 3.2])}, "510880_t73", "510880")
    leg("twin_price_check does not call a different series identical", tw2["identical"] is False)

    # behaviour legs for check(): a tampered number is a CHECK FAILED, never a STALE
    face = {"evidence_cutoff": "2026-01-07", "gap_pp": 2.0,
            "arms": {"A_as_shipped": {"cagr": 0.10, "years": 2.0,
                                      "equity_first": 1.0, "equity_last": 1.21},
                     "B_live_only": {"cagr": 0.08, "years": 2.0,
                                     "equity_first": 1.0, "equity_last": 1.1664}},
            "universe": {"n_keys_as_shipped": 3, "n_keys_live_only": 2,
                         "dropped": ["510880_t73"]},
            "census_as_shipped": {"n_decisions": 10, "n_with_fake": 2, "n_double_seat": 1},
            "census_live_only": {"n_with_fake": 0},
            "list_diff": {"n_dates_differ": 1, "n_names_differ_total": 2,
                          "n_dates_order_only": 0,
                          "dates": [{"date": "2026-01-05", "as_shipped": ["510880_t73"],
                                     "live_only": ["510880"]}]},
            "column_independence": {"identical": True, "max_abs_diff": 0.0}}
    tmp = os.path.join(ROOT, "results", "_selftest_universe_leg_impact.json")
    anchor_tmp = os.path.join(ROOT, "results", "_selftest_anchor.csv")
    try:
        io.open(anchor_tmp, "w", encoding="utf-8").write("date,close\n2026-01-07,1.0\n")
        json.dump(face, io.open(tmp, "w", encoding="utf-8"))
        leg("check passes on a self-consistent face", check(tmp, anchor_tmp) == 0)
        bad = json.loads(json.dumps(face))
        bad["arms"]["A_as_shipped"]["cagr"] = 0.11     # curve no longer agrees
        json.dump(bad, io.open(tmp, "w", encoding="utf-8"))
        rc = check(tmp, anchor_tmp)
        leg("check fails a face whose cagr left its own curve", rc == 3)
        bad2 = json.loads(json.dumps(face))
        bad2["census_live_only"]["n_with_fake"] = 1
        json.dump(bad2, io.open(tmp, "w", encoding="utf-8"))
        leg("check fails when the live-only arm holds a fake key", check(tmp, anchor_tmp) == 3)
        io.open(anchor_tmp, "w", encoding="utf-8").write("date,close\n2026-01-09,1.0\n")
        leg("check goes STALE when the daily lane moved past the panel",
            check(tmp, anchor_tmp) == 3)
    finally:
        for p in (tmp, anchor_tmp):
            if os.path.exists(p):
                os.remove(p)

    ok = legs - len(fails)
    for name in fails:
        print("[FAIL] %s" % name)
    print("selftest: %d/%d PASS" % (ok, legs))
    return 0 if ok == legs else 1


# ------------------------------------------------------------------ main

def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="selftest",
                    choices=["run", "check", "selftest"])
    a = ap.parse_args(argv)
    if a.cmd == "run":
        face = derive()
        write_doc(face)
        print("RUN OK cutoff=%s keys %d->%d double=%d gap=%+.2fpp verdict=%s"
              % (face["evidence_cutoff"], face["universe"]["n_keys_as_shipped"],
                 face["universe"]["n_keys_live_only"],
                 face["census_as_shipped"]["n_double_seat"], face["gap_pp"],
                 face["verdict"]))
        return 0
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
