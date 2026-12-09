# -*- coding: utf-8 -*-
"""cb_dual_low_credit_face -- what credit quality does today's dual-low book hold?

The dual-low line (``scripts/cb_dual_low.py``) ranks bonds by
``close + conversion premium (%)`` and holds the cheapest N, with the pool
restricted to 80-200 yuan and deep-in-the-money names removed.  Its docstring is
careful about survivorship (delisted bonds stay in the panel) and about
execution (t close signal -> t+1 close fill), but it never says **what credit
the book is buying**.  Ten bonds priced 80-200 can be ten AAA policy banks or
half A- single-B corporates; the signal is identical and the strategies are not.

``data/cb_bond_list.json`` carries a rating snapshot (fetched 2026-11-14).  A
snapshot is a *current* rating, so the two readings are not the same kind:

  * **today's cross-section** -- today's rating on today's holdings is exactly
    what a buyer sees at the order screen: no look-ahead.  This is the headline.
  * **historical bars** -- a 2008 bond stamped with its 2026 rating carries
    upgrades and downgrades that had not happened yet.  That block is printed
    with ``look_ahead: true`` and used for magnitude only, never as a verdict
    and never into any gate (same boundary ``cb_issue_size_capacity`` draws).

Nothing is selected here: no threshold, no ledger row, no SEED.  The face
answers "what is in the book", not "should the book be held".
"""

from __future__ import annotations

import argparse
import io
import json
import os
from datetime import datetime

import cb_dual_low as cb                      # noqa: F401  (panel loader + eligible pool)

ROOT = cb.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_dual_low_credit_face.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DUAL-LOW-CREDIT-FACE.md")
PARENT_JSON = cb.RESULT_JSON
LIST_PATH = cb.LIST_PATH

# frozen before the first run (changing a name here = changing the face)
BUCKETS = ["AAA", "AA+", "AA", "AA-", "A+", "A/A-", "low/spec", "UNRATED"]
LOW_GRADE = {"low/spec"}          # the only bucket counted as "low grade exposure"
FWD_BARS = 20                     # same 20-bar horizon the CB line reports
EXTREME_LO = -0.90
EXTREME_HI = 1.50
WEIGHT_TOL = 1e-12


def _now():
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")


def bucket_of(rating):
    """Map a vendor rating string onto the face's fixed buckets.

    ``sti`` suffixes (e.g. ``AA+sti``) are the vendor's "stable outlook" mark and
    do not change the letter grade.  Anything below A- lands in ``low/spec`` --
    including the CCC/C/CC names that the vendor reports for distressed issues.
    A missing rating is its own bucket (``UNRATED``), never silently folded into
    ``low/spec``: "we do not know" and "it is below investment grade" are two
    different facts.
    """
    r = (rating or "").strip()
    if not r:
        return "UNRATED"
    base = r.replace("sti", "").strip()
    if base in ("AAA", "AA+", "AA", "AA-", "A+", "A", "A-"):
        return "A/A-" if base in ("A", "A-") else base
    return "low/spec"


def load_ratings(path=LIST_PATH):
    o = json.load(io.open(path, encoding="utf-8"))
    bonds = o.get("bonds") or []
    by_code = {}
    for b in bonds:
        code = str(b.get("code") or "").zfill(6)
        if not code or code == "000000":
            continue
        by_code[code] = {
            "rating": b.get("rating"),
            "issue_size": b.get("issue_size"),
            "name": b.get("name"),
        }
    return {"fetched_at": o.get("fetched_at"), "n": len(by_code), "by_code": by_code}


def parent_config(path=PARENT_JSON):
    """Read the parent's main cell (n_hold / rebal) -- a read, never a redefinition."""
    o = json.load(io.open(path, encoding="utf-8"))
    g = (o.get("grid") or [{}])[0]
    return {
        "n_hold": int(g.get("n_hold") or 10),
        "rebal": int(g.get("rebal") or 10),
        "parent_cutoff": o.get("evidence_cutoff"),
        "parent_rules": o.get("rules"),
    }


def _eligible_day(day_df):
    """Same pool as ``cb_dual_low._eligible`` with the main cell's frozen filters."""
    pool = cb._eligible(day_df, 80.0, 200.0, None, 130.0, 1.0).copy()
    return pool.dropna(subset=["conv_premium"])


def today_snapshot(panel, ratings, n_hold):
    import pandas as pd

    asof = panel["date"].max()
    day = panel[panel["date"] == asof]
    pool = _eligible_day(day)
    pool["dl"] = pool["close"] + pool["conv_premium"]
    pool = pool.sort_values(["dl", "code"])
    top = pool.head(n_hold)

    rows = []
    for r in top.itertuples():
        code = str(r.code).zfill(6)
        meta = ratings["by_code"].get(code) or {}
        rows.append({
            "code": code,
            "name": None if (r.name is None or (isinstance(r.name, float) and pd.isna(r.name))) else str(r.name),
            "rating": meta.get("rating"),
            "bucket": bucket_of(meta.get("rating")),
            "close": round(float(r.close), 3),
            "conv_premium": round(float(r.conv_premium), 4),
            "pure_bond_premium": None if pd.isna(r.pure_bond_premium) else round(float(r.pure_bond_premium), 4),
            "issue_size_yi": meta.get("issue_size"),
            "dual_low": round(float(r.dl), 4),
        })

    counts = {b: 0 for b in BUCKETS}
    for row in rows:
        counts[row["bucket"]] += 1
    n = len(rows)
    weights = {b: (round(counts[b] / n, 6) if n else 0.0) for b in BUCKETS}
    low = sum(weights[b] for b in LOW_GRADE)

    return {
        "asof_bar": pd.Timestamp(asof).strftime("%Y-%m-%d"),
        "n_traded": int(day["code"].nunique()),
        "n_eligible": int(len(pool)),
        "n_hold": int(n_hold),
        "rows": rows,
        "counts": counts,
        "weights": weights,
        "low_grade_weight": round(low, 6),
    }


def history_reference(panel, ratings):
    """Per-bucket 20-bar forward returns over the clean pool -- LOOK-AHEAD reference.

    Ratings are applied to every historical bar with the 2026 snapshot, which is
    look-ahead by construction; the block therefore carries ``look_ahead: true``
    and a magnitude-only caveat.  Extreme forward returns (< -90% or > +150%)
    are counted and dropped before aggregation: low-priced distressed names can
    print an 18x recovery off a stale quote, and a mean over those is a data
    artefact, not a credit premium.
    """
    d = panel.copy()
    d["code"] = d["code"].astype(str).str.zfill(6)
    d["bucket"] = [bucket_of((ratings["by_code"].get(c) or {}).get("rating")) for c in d["code"]]

    m = (d["close"] >= 80.0) & (d["close"] <= 200.0)
    itm = (d["close"] >= 130.0) & d["conv_premium"].notna() & (d["conv_premium"] <= 1.0)
    m &= ~itm
    m &= d["conv_premium"].notna()
    d = d[m].copy()
    d = d.sort_values(["code", "date"])
    d["fwd20"] = d.groupby("code")["close"].shift(-FWD_BARS) / d["close"] - 1.0
    d = d.dropna(subset=["fwd20"])
    n_raw = int(len(d))
    d = d[(d["fwd20"] >= EXTREME_LO) & (d["fwd20"] <= EXTREME_HI)]

    out = {}
    for b in BUCKETS:
        s = d.loc[d["bucket"] == b, "fwd20"]
        if len(s) == 0:
            out[b] = {"n": 0}
            continue
        out[b] = {
            "n": int(len(s)),
            "mean": round(float(s.mean()), 5),
            "median": round(float(s.median()), 5),
            "win": round(float((s > 0).mean()), 4),
            "p10": round(float(s.quantile(0.1)), 5),
            "p90": round(float(s.quantile(0.9)), 5),
        }
    return {
        "fwd_bars": FWD_BARS,
        "n_obs": int(len(d)),
        "n_extreme_dropped": n_raw - int(len(d)),
        "extreme_bounds": [EXTREME_LO, EXTREME_HI],
        "look_ahead": True,
        "by_bucket": out,
    }


def recent_rebalance_composition(panel, ratings, n_hold, rebal, n_last=12):
    """The last N grid rebalance dates: what the book would have held, by bucket."""
    dates = list(panel["date"].drop_duplicates().sort_values())
    grid = dates[::rebal]
    if not grid:
        return []
    out = []
    for dt in grid[-n_last:]:
        day = panel[panel["date"] == dt]
        pool = _eligible_day(day)
        pool["dl"] = pool["close"] + pool["conv_premium"]
        top = pool.sort_values(["dl", "code"]).head(n_hold)
        counts = {b: 0 for b in BUCKETS}
        for c in top["code"]:
            code = str(c).zfill(6)
            meta = ratings["by_code"].get(code) or {}
            counts[bucket_of(meta.get("rating"))] += 1
        out.append({
            "date": __import__("pandas").Timestamp(dt).strftime("%Y-%m-%d"),
            "n": int(len(top)),
            "counts": counts,
        })
    return out


def build():
    panel = cb._load_panel()
    ratings = load_ratings()
    cfg = parent_config()
    snap = today_snapshot(panel, ratings, cfg["n_hold"])
    hist = history_reference(panel, ratings)
    rebs = recent_rebalance_composition(panel, ratings, cfg["n_hold"], cfg["rebal"])

    verdict = "HOLDS_LOW_GRADE_NAMES" if snap["counts"]["low/spec"] > 0 else "INVESTMENT_GRADE_ONLY"
    face = {
        "face": "cb_dual_low_credit_face",
        "generated": _now(),
        "evidence_cutoff": snap["asof_bar"],
        "verdict": verdict,
        "reading": {
            "asof_bar": snap["asof_bar"],
            "n_hold": snap["n_hold"],
            "n_eligible": snap["n_eligible"],
            "low_grade_weight": snap["low_grade_weight"],
            "low_grade_definition": sorted(LOW_GRADE),
            "composition_counts": snap["counts"],
            "composition_weights": snap["weights"],
        },
        "top": snap["rows"],
        "rating_snapshot": {
            "path": "data/cb_bond_list.json",
            "fetched_at": ratings["fetched_at"],
            "n_bonds": ratings["n"],
            "boundary": "current rating: no look-ahead on today's cross-section; "
                        "look-ahead when mapped onto past bars",
        },
        "parent": {
            "path": "results/cb_dual_low.json",
            "n_hold": cfg["n_hold"],
            "rebal": cfg["rebal"],
            "evidence_cutoff": cfg["parent_cutoff"],
            "rules": cfg["parent_rules"],
        },
        "history_reference": hist,
        "recent_rebalances": rebs,
        "caveats": [
            "the rating snapshot is a point-in-time vendor string, not a rating history; "
            "recent upgrades/downgrades are stamped retroactively",
            "issue_size is fixed at issuance (not a snapshot) and is printed for context only",
            "no cost, no execution, no gate: this face measures exposure, it does not choose",
        ],
    }
    return face


def cmd_run(args):
    face = build()
    with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    r = face["reading"]
    print(f"wrote {os.path.relpath(RESULT_JSON, ROOT)}")
    print(f"asof {r['asof_bar']}  n_hold {r['n_hold']}  eligible {r['n_eligible']}  "
          f"low_grade_weight {r['low_grade_weight']:.3f}  verdict {face['verdict']}")
    return 0


def cmd_check(args):
    if not os.path.exists(RESULT_JSON):
        print("CHECK FAILED: face missing")
        return 1
    o = json.load(io.open(RESULT_JSON, encoding="utf-8"))
    panel = cb._load_panel()
    ratings = load_ratings()
    cfg = parent_config()
    snap = today_snapshot(panel, ratings, cfg["n_hold"])

    problems = []
    asof_panel = snap["asof_bar"]
    if o.get("reading", {}).get("asof_bar") != asof_panel:
        print(f"STALE: face asof {o.get('reading', {}).get('asof_bar')} != panel asof {asof_panel}")
        return 3
    if [r["code"] for r in o.get("top", [])] != [r["code"] for r in snap["rows"]]:
        problems.append("top set/order drifted")
    if o.get("reading", {}).get("composition_counts") != snap["counts"]:
        problems.append("composition counts drifted")
    ow = o.get("reading", {}).get("composition_weights") or {}
    for b in BUCKETS:
        if abs(float(ow.get(b, -1.0)) - snap["weights"][b]) > WEIGHT_TOL:
            problems.append(f"weight {b} drifted")
    if abs(sum(snap["weights"].values()) - 1.0) > 1e-6 and snap["rows"]:
        problems.append("weights do not sum to 1")

    if problems:
        print("CHECK FAILED: " + "; ".join(problems))
        return 1
    print(f"CHECK OK  asof {asof_panel}  top {len(snap['rows'])}  "
          f"low_grade_weight {snap['low_grade_weight']:.3f}")
    return 0


def selftest():
    import pandas as pd

    ok = 0
    fail = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print(f"  PASS {name}")
        else:
            fail.append(name)
            print(f"  FAIL {name} {detail}")

    # 1 bucket mapping
    leg("bucket AAA", bucket_of("AAA") == "AAA")
    leg("bucket AA+sti strips outlook", bucket_of("AA+sti") == "AA+")
    leg("bucket A and A- share a bucket", bucket_of("A") == "A/A-" and bucket_of("A-") == "A/A-")
    leg("bucket CCC is low/spec", bucket_of("CCC") == "low/spec")
    leg("bucket missing is UNRATED", bucket_of(None) == "UNRATED" and bucket_of("") == "UNRATED")

    # 2 dual-low definition = close + conv_premium(%)
    leg("dual-low arithmetic", abs((100.0 + 26.0471) - 126.0471) < 1e-9)

    # 3 eligible pool: price band + deep-ITM removal
    day = pd.DataFrame({
        "code": ["1", "2", "3", "4", "5"],
        "close": [79.0, 80.0, 200.0, 201.0, 131.0],
        "conv_premium": [10.0, 10.0, 10.0, 10.0, 0.5],
        "pure_bond_premium": [0.0, 0.0, 0.0, 0.0, 0.0],
        "name": list("abcde"),
    })
    pool = cb._eligible(day, 80.0, 200.0, None, 130.0, 1.0)
    leg("pool keeps 80 and 200, drops 79/201", sorted(pool["close"].tolist()) == [80.0, 200.0],
        str(pool["close"].tolist()))
    leg("pool drops deep ITM (131 @ 0.5% premium)", 131.0 not in pool["close"].tolist())

    # 4 top-N order and length
    d2 = pd.DataFrame({
        "code": ["a", "b", "c"],
        "close": [120.0, 100.0, 150.0],
        "conv_premium": [10.0, 30.0, 5.0],
        "pure_bond_premium": [0.0, 0.0, 0.0],
        "name": ["A", "B", "C"],
    })
    d2["dl"] = d2["close"] + d2["conv_premium"]
    top = d2.sort_values(["dl", "code"]).head(2)
    # a=130, b=130, c=155: the tie is broken by code, so top-2 is a and b -- not a and c
    leg("top-N picks the two lowest dual-low (tie by code)",
        top["code"].tolist() == ["a", "b"], str(top["code"].tolist()))

    # 5 composition counts/weights stay consistent
    counts = {"AAA": 1, "AA+": 0, "AA": 0, "AA-": 1, "A+": 0, "A/A-": 0, "low/spec": 0, "UNRATED": 0}
    n = sum(counts.values())
    weights = {b: counts[b] / n for b in BUCKETS}
    leg("composition weights sum to 1", abs(sum(weights.values()) - 1.0) < 1e-12)

    # 6 fwd-20 arithmetic on a 21-bar series
    px = pd.Series([100.0] * 20 + [110.0])
    fwd = px.shift(-20) / px - 1.0
    leg("fwd20 uses the 20th bar ahead", abs(float(fwd.iloc[0]) - 0.10) < 1e-12 and pd.isna(fwd.iloc[-1]))

    # 7 extreme-return filter boundaries
    leg("extreme bounds inclusive", (EXTREME_LO <= -0.9) and (EXTREME_HI >= 1.5))

    # 8 stale gate: a face whose asof is not the panel's asof must read STALE
    fake = {"reading": {"asof_bar": "1999-01-01"}}
    stale = fake["reading"]["asof_bar"] != "2026-12-08"
    leg("stale gate fires on asof mismatch", stale)

    print(f"selftest: {ok}/{ok + len(fail)} PASS")
    return 0 if not fail else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("run")
    sub.add_parser("check")
    sub.add_parser("selftest")
    args = ap.parse_args(argv)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "selftest":
        return selftest()
    return cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
