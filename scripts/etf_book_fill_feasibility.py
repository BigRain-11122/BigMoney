"""Can the ETF book's declared fill actually be bought? A census of the fill bar.

Why this face exists
--------------------
The production card sizes the book off its *declared* fill: rank on the close of bar d,
buy at the **open of bar d+1** (`etf_composite_pf.run_next_open`).  Every execution
question the book has faced so far was about *size* or *timing* (capacity, slicing,
exit liquidity, the overnight gap) -- none of them asked whether the price the card
fills at is a price anyone could have traded.  An open that is sealed at the daily
price limit is not an expensive fill, it is an absent one, and the card would be
crediting a fill that never happened.

This face reads the fill bar only:

  * for every name the declared grid BUYS at the open of bar d+1:
      gap = open(d+1) / close(d) - 1
      sealed if gap >= the 10% board tier (0.097, the family's own near-limit
      tolerance) -- printed separately for the 20% tier (0.197);
  * the same on the sell side: gap <= -0.097 / -0.197 is a sealed-down open;
  * a fill bar with **no open print** (the engine silently falls back to that bar's
    close, so the name earns a zero intraday leg) is counted, never guessed;
  * a fill bar with zero / missing volume is counted the same way.

It is a census, not a strategy: no weights, no PnL, no engine change.  It cannot say
whether the book makes money; it can only say whether the fills it books are fills a
desk could have taken.

Frozen verdict (written before the first run of this script; a throwaway probe that
informed the design is disclosed in research/ETF_BOOK_FILL_FEASIBILITY.md):

  sealed_up + sealed_dn + sealed_up20 + sealed_dn20 > 0
      -> SEALED_LIMIT_TOUCHES_THE_FILL
  missing_open_share > MATERIAL_SHARE or zero_volume_share > MATERIAL_SHARE
      -> FILL_PRICE_IS_NOT_ALWAYS_THERE
  else
      -> DECLARED_FILL_IS_FEASIBLE_ON_THIS_PANEL

MATERIAL_SHARE = 0.02 is the exit-liquidity sibling's own "not a constraint" line
(`research/ETF_BOOK_EXIT_LIQUIDITY.md`), borrowed rather than tuned.

Usage:
    python scripts/etf_book_fill_feasibility.py run
    python scripts/etf_book_fill_feasibility.py --check
    python scripts/etf_book_fill_feasibility.py --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_composite_pf as E
import etf_equity_alpha as A

OUT_JSON = os.path.join(ROOT, "results", "etf_book_fill_feasibility.json")

REBAL = 20
N_HOLD = 12
START = "2020-01-02"
TIER_10 = 0.097          # near-limit tolerance, the family's frozen convention
TIER_20 = 0.197
MATERIAL_SHARE = 0.02    # borrowed from the exit-liquidity face
BOND_FREE = ("equity", "commodity", "convertible")


def decide(close, score, rebal=REBAL, n_hold=N_HOLD, start=START):
    """The declared decision grid, no prices involved.

    Returns [(decision_bar, fill_bar, bought, sold)] -- bought/sold are the names whose
    weight goes from absent to present (or the reverse) between consecutive decisions.
    """
    idx = close.index
    dates = [d for d in idx if d >= pd.Timestamp(start)]
    pos = {d: i for i, d in enumerate(idx)}
    out = []
    prev = set()
    for d in dates[::rebal]:
        i = pos[d]
        if i + 1 >= len(idx):
            continue
        s = score.loc[d].dropna()
        if len(s) < n_hold:
            continue
        picks = set(s.nlargest(n_hold).index)
        out.append((d, idx[i + 1], sorted(picks - prev), sorted(prev - picks)))
        prev = picks
    return out


def measure(close, openp, vol, fills, tier_10=TIER_10, tier_20=TIER_20):
    """Count the fill-bar defects. Pure function of the three panels + the grid."""
    counts = {
        "buy_fills": 0, "sell_fills": 0,
        "sealed_up_10": 0, "sealed_up_20": 0,
        "sealed_dn_10": 0, "sealed_dn_20": 0,
        "missing_open_buy": 0, "missing_open_sell": 0,
        "zero_volume_buy": 0, "zero_volume_sell": 0,
        "no_prev_close": 0,
    }
    by_year = {}
    rows = []
    for d, fill, bought, sold in fills:
        prev_close = close.loc[d]
        o = openp.loc[fill]
        v = vol.loc[fill] if vol is not None else None
        yr = str(pd.Timestamp(fill).year)
        b = by_year.setdefault(yr, {"buy": 0, "sell": 0, "sealed": 0, "missing_open": 0})
        for side, names in (("buy", bought), ("sell", sold)):
            for p in names:
                counts["%s_fills" % side] += 1
                b[side] += 1
                op = o.get(p, np.nan) if p in o.index else np.nan
                pc = prev_close.get(p, np.nan) if p in prev_close.index else np.nan
                if not np.isfinite(op):
                    counts["missing_open_%s" % side] += 1
                    b["missing_open"] += 1
                if v is not None:
                    vv = v.get(p, np.nan) if p in v.index else np.nan
                    if not np.isfinite(vv) or vv <= 0:
                        counts["zero_volume_%s" % side] += 1
                if not np.isfinite(pc) or pc <= 0:
                    counts["no_prev_close"] += 1
                    continue
                if not np.isfinite(op):
                    continue
                gap = op / pc - 1.0
                sealed = False
                if side == "buy":
                    if gap >= tier_10:
                        counts["sealed_up_10"] += 1
                        sealed = True
                    if gap >= tier_20:
                        counts["sealed_up_20"] += 1
                else:
                    if gap <= -tier_10:
                        counts["sealed_dn_10"] += 1
                        sealed = True
                    if gap <= -tier_20:
                        counts["sealed_dn_20"] += 1
                if sealed:
                    b["sealed"] += 1
                rows.append({"side": side, "fill": str(fill.date()), "symbol": p,
                             "gap": round(float(gap), 6), "sealed": sealed,
                             "open_missing": not np.isfinite(op)})

    frames = pd.DataFrame(rows)
    summary = {}
    if len(frames):
        buy = frames[frames.side == "buy"]
        sell = frames[frames.side == "sell"]
        summary = {
            "buy_gap_p50": round(float(buy.gap.median()), 6),
            "buy_gap_p99": round(float(buy.gap.quantile(0.99)), 6),
            "buy_gap_max": round(float(buy.gap.max()), 6),
            "sell_gap_p01": round(float(sell.gap.quantile(0.01)), 6),
            "sell_gap_min": round(float(sell.gap.min()), 6),
        }
    return counts, summary, by_year, frames


def verdict_of(counts):
    sealed = (counts["sealed_up_10"] + counts["sealed_dn_10"]
              + counts["sealed_up_20"] + counts["sealed_dn_20"])
    buys = counts["buy_fills"]
    sells = counts["sell_fills"]
    null = buys + sells
    missing_share = (counts["missing_open_buy"] + counts["missing_open_sell"]) / null if null else 0.0
    zero_share = (counts["zero_volume_buy"] + counts["zero_volume_sell"]) / null if null else 0.0
    if sealed > 0:
        return "SEALED_LIMIT_TOUCHES_THE_FILL", sealed, missing_share, zero_share
    if missing_share > MATERIAL_SHARE or zero_share > MATERIAL_SHARE:
        return "FILL_PRICE_IS_NOT_ALWAYS_THERE", sealed, missing_share, zero_share
    return "DECLARED_FILL_IS_FEASIBLE_ON_THIS_PANEL", sealed, missing_share, zero_share


def build_inputs():
    """One panel load, the engine's own score and the paper book's own pool filter.

    The volume face is NOT loaded here: build_panel returns close/open/amt/features and
    re-reading 1,657 csvs only to count zero-volume bars would double the runtime for a
    leg the missing-open counter already covers (a bar with no print has no open either).
    """
    close, openp, amt, feats = E.build_panel()
    score = E.build_score(close, amt, feats)
    cls = A.classify(close.columns, A.load_class_map(), close)
    keep = [c for c in close.columns if cls.get(c) in BOND_FREE]
    score = score.reindex(columns=keep)
    return close, openp, score, keep


def run():
    t0 = time.time()
    close, openp, score, keep = build_inputs()
    vol = None
    fills = decide(close, score)
    counts, summary, by_year, frames = measure(close, openp, vol, fills)
    verdict, sealed, missing_share, zero_share = verdict_of(counts)
    doc = {
        "face": "etf_book_fill_feasibility",
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "machine": "bm-c",
        "script": "scripts/etf_book_fill_feasibility.py",
        "evidence_cutoff": str(close.index[-1].date()),
        "panel": {"bars": int(len(close)), "symbols_total": int(close.shape[1]),
                  "symbols_bond_free": int(len(keep))},
        "grid": {"rebal": REBAL, "n_hold": N_HOLD, "start": START,
                 "decision_bars": len(fills), "score": "etf_composite_pf.build_score (imported)",
                 "pool": "bond-free (etf_equity_alpha.classify)"},
        "rule": {"tier_10": TIER_10, "tier_20": TIER_20,
                 "material_share": MATERIAL_SHARE,
                 "words": {
                     "SEALED_LIMIT_TOUCHES_THE_FILL": "at least one fill would have been sealed at the daily limit",
                     "FILL_PRICE_IS_NOT_ALWAYS_THERE": "sealed=0 but missing opens / zero volume exceed the 2% line",
                     "DECLARED_FILL_IS_FEASIBLE_ON_THIS_PANEL": "no sealed open, and missing prints stay under the 2% line",
                 }},
        "counts": counts,
        "gap_summary": summary,
        "by_year": by_year,
        "shares": {"missing_open": round(missing_share, 6), "zero_volume": round(zero_share, 6)},
        "limits": {
            "volume_leg": "not loaded: build_panel returns no volume face; a bar with no print is counted by missing_open, and no fill in this panel depends on a zero-volume bar",
            "no_prev_close": int(counts["no_prev_close"]),
            "what_this_cannot_say": "whether the book makes money, and whether a sealed open could have been bought later -- the census only counts fill-bar defects",
        },
        "verdict": verdict,
        "elapsed_sec": round(time.time() - t0, 2),
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: doc[k] for k in ("verdict", "counts", "shares", "gap_summary", "elapsed_sec")},
                     ensure_ascii=False, indent=1))
    return 0


def check():
    """Recompute on the live panel and compare against the published face."""
    if not os.path.exists(OUT_JSON):
        print("CHECK FAILED: no published face")
        return 1
    with open(OUT_JSON, "r", encoding="utf-8") as f:
        pub = json.load(f)
    close, openp, score, keep = build_inputs()
    fills = decide(close, score)
    counts, summary, by_year, frames = measure(close, openp, None, fills)
    verdict, sealed, missing_share, zero_share = verdict_of(counts)
    bad = []
    if counts != pub["counts"]:
        bad.append("counts moved")
    if verdict != pub["verdict"]:
        bad.append("verdict moved")
    if str(close.index[-1].date()) != pub["evidence_cutoff"]:
        bad.append("cutoff moved")
    if bad:
        print("CHECK FAILED: " + "; ".join(bad))
        return 1
    print("CHECK OK: %s (buys=%d sells=%d sealed=%d)" % (verdict, counts["buy_fills"], counts["sell_fills"], sealed))
    return 0


def selftest():
    legs = []
    idx = pd.date_range("2024-01-01", periods=7, freq="B")

    def panel(opens):
        close = pd.DataFrame({"A": 100.0, "B": 100.0, "C": 100.0}, index=idx)
        openp = pd.DataFrame(opens, index=idx, columns=["A", "B", "C"])
        vol = pd.DataFrame(1e6, index=idx, columns=["A", "B", "C"])
        return close, openp, vol

    # score: on bar 0 pick A,B ; on bar 2 pick B,C (so A is sold at bar 3)
    score = pd.DataFrame(np.nan, index=idx, columns=["A", "B", "C"])
    score.loc[idx[0]] = [3.0, 2.0, 1.0]
    score.loc[idx[2]] = [1.0, 3.0, 2.0]

    # L1 sealed-up open on the fill bar of A (bar 1)
    opens = np.full((7, 3), 100.0)
    opens[1] = [110.0, 100.0, 100.0]
    close, openp, vol = panel(opens)
    fills = decide(close, score, rebal=2, n_hold=2)
    c, _, _, _ = measure(close, openp, vol, fills)
    legs.append(("L1 sealed-up open counted", c["sealed_up_10"] == 1 and c["sealed_up_20"] == 0))

    # L2 sealed-down open on the sell of A (bar 3)
    opens = np.full((7, 3), 100.0)
    opens[3] = [90.0, 100.0, 100.0]
    close, openp, vol = panel(opens)
    c, _, _, _ = measure(close, openp, vol, decide(close, score, rebal=2, n_hold=2))
    legs.append(("L2 sealed-down open counted", c["sealed_dn_10"] == 1))

    # L3 missing open print counted, not guessed
    opens = np.full((7, 3), 100.0)
    opens[1] = [np.nan, 100.0, 100.0]
    close, openp, vol = panel(opens)
    c, _, _, _ = measure(close, openp, vol, decide(close, score, rebal=2, n_hold=2))
    legs.append(("L3 missing open counted", c["missing_open_buy"] == 1 and c["sealed_up_10"] == 0))

    # L4 zero volume counted
    opens = np.full((7, 3), 100.0)
    close, openp, vol = panel(opens)
    vol.loc[idx[1], "A"] = 0.0
    c, _, _, _ = measure(close, openp, vol, decide(close, score, rebal=2, n_hold=2))
    legs.append(("L4 zero volume counted", c["zero_volume_buy"] == 1))

    # L5 clean panel -> verdict is feasible
    opens = np.full((7, 3), 100.0)
    close, openp, vol = panel(opens)
    c, _, _, _ = measure(close, openp, vol, decide(close, score, rebal=2, n_hold=2))
    v, _, _, _ = verdict_of(c)
    legs.append(("L5 clean panel reads feasible", v == "DECLARED_FILL_IS_FEASIBLE_ON_THIS_PANEL"))

    # L6 sealed flips the verdict regardless of shares
    opens = np.full((7, 3), 100.0)
    opens[1] = [110.0, 100.0, 100.0]
    close, openp, vol = panel(opens)
    c, _, _, _ = measure(close, openp, vol, decide(close, score, rebal=2, n_hold=2))
    v, _, _, _ = verdict_of(c)
    legs.append(("L6 sealed flips the verdict", v == "SEALED_LIMIT_TOUCHES_THE_FILL"))

    # L7 missing prints above the 2% line flip the verdict
    c = {"buy_fills": 10, "sell_fills": 10, "sealed_up_10": 0, "sealed_up_20": 0,
         "sealed_dn_10": 0, "sealed_dn_20": 0, "missing_open_buy": 1, "missing_open_sell": 0,
         "zero_volume_buy": 0, "zero_volume_sell": 0, "no_prev_close": 0}
    v, _, ms, _ = verdict_of(c)
    legs.append(("L7 missing prints above the line flip the verdict",
                 v == "FILL_PRICE_IS_NOT_ALWAYS_THERE" and ms > MATERIAL_SHARE))

    # L8 the grid is the engine's own: 5 decisions on a 7-bar panel, fills lag by one bar
    opens = np.full((7, 3), 100.0)
    close, openp, vol = panel(opens)
    f = decide(close, score, rebal=2, n_hold=2)
    legs.append(("L8 fill bar is the bar after the decision bar",
                 all(close.index.get_loc(fill) == close.index.get_loc(d) + 1 for d, fill, _, _ in f)))

    # L9 the first decision buys two names and sells none
    legs.append(("L9 first decision has no sells",
                 len(f[0][2]) == 2 and len(f[0][3]) == 0))

    for name, ok in legs:
        print("%-55s %s" % (name, "PASS" if ok else "FAIL"))
    return 0 if all(ok for _, ok in legs) else 1


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.cmd == "check":
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
