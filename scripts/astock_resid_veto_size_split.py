"""Residual veto layer -- is the edge a small-cap bet?

Runs the same three-way comparison as ``astock_resid_veto_layer`` (A = whole
eligible pool, B = pool minus the top-20% residual names) but splits the pool
into size terciles *before* the veto, so two different questions get answered:

  (1) WHERE the vetoed names live -- if the residual-top-20% is 90% micro caps,
      the layer is a small-cap bet no matter what the total says.
  (2) Whether the veto still pays INSIDE each tercile -- a mandate that can only
      trade the largest third can harvest the edge only if (2) holds there.

Total-edge decomposition: with equal weights the pool edge is the
size-weighted average of the within-tercile edges, so
``sum_k w_k * diff_k == diff_total`` exactly (selftest L1).  A reader that
reports only the total cannot tell a uniform rule from a micro-cap bet.

Judgement (frozen here, before any number is read):
  * VETO_WORKS_EVERYWHERE -- diff > 0 at t>=2 in all three terciles.
  * VETO_LIVES_IN_SMALL_CAP -- t>=2 in small, t<2 in large.
  * VETO_BARELY_TOUCHES_LARGE_CAP -- <10% of vetoed names are large caps.
  * VETO_NOT_SEPARABLE -- no tercile reaches t=2.
  * INSUFFICIENT_PERIODS -- fewer than 12 rebalances with a full split.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from astock_resid_reversal_probe import (  # noqa: E402
    COST_ONE_SIDE,
    FIRST_DATE,
    compound,
    daily_returns,
    load_panel,
    market_return,
)
from astock_resid_veto_layer import (  # noqa: E402
    HOLD,
    panel_frontier,
    score_slice,
)

OUT = os.path.join(ROOT, "results", "astock_resid_veto_size_split.json")
TERCILES = ("small", "mid", "large")
VETO_Q = 4              # top residual quintile == the vetoed names
MIN_TERCILE = 60        # a tercile thinner than this is not a tercile
MIN_PERIODS = 12


def _turnover(cur: set, prev) -> float:
    if prev is None:
        return 1.0
    if not cur:
        return 0.0
    return 1.0 - len(cur & prev) / float(len(cur))


def split_period(idx, resid, q, fwd, logsize):
    """One rebalance, split into size terciles; A=all, B=drop top-20% residual."""
    order = np.argsort(logsize, kind="mergesort")
    n = len(order)
    bounds = [int(round(n * k / 3.0)) for k in range(4)]
    vetoed = q >= VETO_Q
    out = {}
    for k, name in enumerate(TERCILES):
        sel = order[bounds[k]:bounds[k + 1]]
        if len(sel) < MIN_TERCILE:
            continue
        keep = ~vetoed[sel]
        if not keep.any():
            continue
        out[name] = {
            "n": int(len(sel)),
            "n_keep": int(keep.sum()),
            "n_vetoed": int((~keep).sum()),
            "gross_A": float(np.mean(fwd[sel])),
            "gross_B": float(np.mean(fwd[sel][keep])),
            "keep_idx": idx[sel][keep],
            "all_idx": idx[sel],
            "max_logsize": float(logsize[sel].max()),
            "min_logsize": float(logsize[sel].min()),
        }
    return out


def run(dates, symbols, close, amount, shares, stride: int = HOLD):
    rets = daily_returns(close)
    mkt = market_return(rets)

    start = 0
    while start < len(dates) and dates[start] < FIRST_DATE:
        start += 1
    start = max(start, 200)

    prev = {}
    rows = []
    t = start
    while t + HOLD < len(dates):
        idx, resid, q, fwd = score_slice(t, close, amount, shares, rets, mkt)
        if resid is None:
            t += stride
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            logsize = np.log(np.maximum(close[t][idx] * shares[t][idx], 1.0))
        if not np.all(np.isfinite(logsize)):
            t += stride
            continue
        parts = split_period(idx, resid, q, fwd, logsize)
        if len(parts) < len(TERCILES):
            t += stride
            continue
        row = {"date": dates[t], "parts": {}}
        for name, p in parts.items():
            turb_a = _turnover(set(p["all_idx"].tolist()), prev.get((name, "A")))
            turb_b = _turnover(set(p["keep_idx"].tolist()), prev.get((name, "B")))
            prev[(name, "A")] = set(p["all_idx"].tolist())
            prev[(name, "B")] = set(p["keep_idx"].tolist())
            row["parts"][name] = {
                "n": p["n"],
                "n_keep": int(len(p["keep_idx"])),
                "n_vetoed": p["n_vetoed"],
                "gross_A": p["gross_A"],
                "gross_B": p["gross_B"],
                "net_A": p["gross_A"] - 2.0 * COST_ONE_SIDE * turb_a,
                "net_B": p["gross_B"] - 2.0 * COST_ONE_SIDE * turb_b,
                "logsize_mid": 0.5 * (p["max_logsize"] + p["min_logsize"]),
            }
        rows.append(row)
        t += stride
    return rows


def _paired(rows, name):
    d = np.array([r["parts"][name]["net_B"] - r["parts"][name]["net_A"] for r in rows], dtype=np.float64)
    d = d[np.isfinite(d)]
    if len(d) < 3:
        return {"periods": int(len(d)), "mean_pp": None, "se_pp": None, "t": None}
    mean = float(d.mean())
    se = float(d.std(ddof=1) / math.sqrt(len(d)))
    # a constant difference has no standard error -- 1e-17 of float dust must not
    # be divided into a t of 8e15 (r2475 family: a flat constant is not evidence)
    zero_var = se <= 1e-12 * max(1.0, abs(mean))
    return {"periods": int(len(d)), "mean_pp": mean * 100.0, "se_pp": se * 100.0,
            "t": (mean / se) if (se > 0 and not zero_var) else None,
            "zero_variance": bool(zero_var)}


def summarise(rows):
    out = {}
    for name in TERCILES:
        nets_a = [r["parts"][name]["net_A"] for r in rows if name in r["parts"]]
        nets_b = [r["parts"][name]["net_B"] for r in rows if name in r["parts"]]
        gross_a = [r["parts"][name]["gross_A"] for r in rows if name in r["parts"]]
        gross_b = [r["parts"][name]["gross_B"] for r in rows if name in r["parts"]]
        out[name] = {
            "periods": len(nets_a),
            "cagr_net_A": compound(nets_a),
            "cagr_net_B": compound(nets_b),
            "cagr_gross_A": compound(gross_a),
            "cagr_gross_B": compound(gross_b),
            "mean_A_pp": float(np.mean(gross_a)) * 100.0 if gross_a else None,
            "mean_B_pp": float(np.mean(gross_b)) * 100.0 if gross_b else None,
            "paired": _paired(rows, name),
        }
    # where do the vetoed names live?
    tot = sum(sum(r["parts"][k]["n_vetoed"] for r in rows if k in r["parts"]) for k in TERCILES)
    where = {}
    for k in TERCILES:
        cnt = sum(r["parts"][k]["n_vetoed"] for r in rows if k in r["parts"])
        where[k] = {"vetoed": int(cnt), "share": (cnt / tot) if tot else None}
    # Total-edge decomposition, done on the SAME (net) leg it claims to split.
    # Equal weight inside every tercile, so for one rebalance
    #   net_B_pooled - net_A_pooled
    #     = sum_k [ (n_keep_k/n_keep) * net_B_k - (n_k/n) * net_A_k ]
    # i.e. each tercile is paid its weight in the new book times its net return,
    # minus its weight in the old book times its net return.  A tercile that
    # shrinks is charged for the names it gave up, not for the names it keeps.
    weights, keep_weights = {}, {}
    for k in TERCILES:
        n_k = sum(r["parts"][k]["n"] for r in rows if k in r["parts"])
        n_keep = sum(r["parts"][k]["n_keep"] for r in rows if k in r["parts"])
        n_all = sum(sum(p["n"] for p in r["parts"].values()) for r in rows)
        n_all_keep = sum(sum(p["n_keep"] for p in r["parts"].values()) for r in rows)
        weights[k] = n_k / n_all if n_all else None
        keep_weights[k] = n_keep / n_all_keep if n_all_keep else None

    contrib_periods = {k: [] for k in TERCILES}
    edge_periods = []
    for r in rows:
        parts = r["parts"]
        if len(parts) < len(TERCILES):
            continue
        n_keep = sum(p["n_keep"] for p in parts.values())
        n_all = sum(p["n"] for p in parts.values())
        pooled_b = sum(p["n_keep"] * p["net_B"] for p in parts.values()) / n_keep
        pooled_a = sum(p["n"] * p["net_A"] for p in parts.values()) / n_all
        edge_periods.append(pooled_b - pooled_a)
        for k in TERCILES:
            contrib_periods[k].append(
                (parts[k]["n_keep"] / n_keep) * parts[k]["net_B"]
                - (parts[k]["n"] / n_all) * parts[k]["net_A"])
    contrib = {k: (float(np.mean(v)) * 100.0 if v else None) for k, v in contrib_periods.items()}
    total = float(np.mean(edge_periods)) * 100.0 if edge_periods else None
    # selftest L1 pins this identity: sum(contrib) == total on the same leg.
    return {"terciles": out, "where_vetoed": where, "weights": weights,
            "keep_weights": keep_weights, "edge_contrib_pct": contrib,
            "edge_total_pct_per_rebalance": total}


def verdict(s: dict) -> tuple[str, dict]:
    t = {k: (s["terciles"][k]["paired"]["t"] or 0.0) for k in TERCILES}
    periods = min(s["terciles"][k]["periods"] for k in TERCILES)
    big_share = s["where_vetoed"]["large"]["share"] or 0.0
    detail = {"t": t, "large_veto_share": big_share, "periods": periods}
    if periods < MIN_PERIODS:
        return "INSUFFICIENT_PERIODS", detail
    means = {k: (s["terciles"][k]["paired"]["mean_pp"] or 0.0) for k in TERCILES}
    zero_var = all(s["terciles"][k]["paired"].get("zero_variance") for k in TERCILES)
    if zero_var and all(m > 0 for m in means.values()):
        return "EDGE_ZERO_VARIANCE", detail
    if t["small"] >= 2.0 and t["mid"] >= 2.0 and t["large"] >= 2.0:
        return "VETO_WORKS_EVERYWHERE", detail
    if t["small"] >= 2.0 and t["large"] < 2.0:
        return "VETO_LIVES_IN_SMALL_CAP", detail
    if big_share < 0.10:
        return "VETO_BARELY_TOUCHES_LARGE_CAP", detail
    return "VETO_NOT_SEPARABLE", detail


def load_face():
    with open(OUT, "r", encoding="utf-8") as fh:
        return json.load(fh)


def cmd_check() -> int:
    face = load_face()
    frontier, sampled, share = panel_frontier()
    exp = frontier
    have = face.get("panel", {}).get("last")
    if exp and have and exp > have:
        print("STALE face cutoff %s behind panel frontier %s -- rerun `run`" % (have, exp))
        return 3
    print("CHECK_OK verdict=%s periods=%s edge=%.4fpp" % (
        face.get("verdict"), face.get("rebalances"),
        face.get("summary", {}).get("edge_total_pct_per_rebalance", float("nan"))))
    return 0


def selftest() -> int:
    ok = 0
    total = 0
    rng = np.random.default_rng(7)

    def chk(cond, name):
        nonlocal ok, total
        total += 1
        print(("PASS " if cond else "FAIL ") + name)
        ok += int(bool(cond))

    # L1 -- the pooled edge is the size-weighted average of within-tercile edges
    n = 900
    logsize = rng.normal(0, 1, n)
    resid = rng.normal(0, 1, n)
    fwd = rng.normal(0, 1, n) * 0.01
    q = np.clip((np.argsort(np.argsort(resid)) * 5 / n).astype(int), 0, 4)
    idx = np.arange(n)
    parts = split_period(idx, resid, q, fwd, logsize)
    for k in parts:
        parts[k]["net_A"] = parts[k]["gross_A"]
        parts[k]["net_B"] = parts[k]["gross_B"]
    s0 = summarise([{"date": "2020-01-%02d" % (i + 1), "parts": parts} for i in range(3)])
    pooled = float(np.mean(fwd[~ (q >= VETO_Q)])) - float(np.mean(fwd))
    chk(abs(s0["edge_total_pct_per_rebalance"] / 100.0 - pooled) < 1e-12,
        "L1 pooled net edge equals new-weight x return minus old-weight x return")
    chk(abs(sum(s0["edge_contrib_pct"].values()) - s0["edge_total_pct_per_rebalance"]) < 1e-12,
        "L1b the three tercile contributions add up to the pooled edge")

    # L2 -- a residual with no information gives ~zero diffs everywhere
    resid0 = rng.normal(0, 1, n)
    q0 = np.clip((np.argsort(np.argsort(resid0)) * 5 / n).astype(int), 0, 4)
    parts0 = split_period(idx, resid0, q0, rng.normal(0, 1, n) * 0.01, logsize)
    chk(all(abs(parts0[k]["gross_B"] - parts0[k]["gross_A"]) < 0.05 for k in parts0),
        "L2 uninformative residual keeps every tercile diff small")

    # L3 -- a residual that only exists in small caps is read as such
    small = logsize < np.quantile(logsize, 1 / 3.0)
    fwd3 = np.where(small & (q >= VETO_Q), -0.05, 0.0)
    parts3 = split_period(idx, resid, q, fwd3, logsize)
    chk(parts3["small"]["gross_B"] - parts3["small"]["gross_A"] > 0.004, "L3 small-cap-only signal shows up in the small tercile")
    chk(abs(parts3["large"]["gross_B"] - parts3["large"]["gross_A"]) < 1e-12, "L4 large tercile is untouched by a small-cap-only signal")

    # L5 -- vetoed-name shares add to one
    s = summarise([{"date": "2020-01-%02d" % (i + 1), "parts": {
        k: {"n": 100, "n_keep": 80, "n_vetoed": 20, "gross_A": 0.0, "gross_B": 0.0,
            "net_A": 0.0, "net_B": 0.001, "logsize_mid": 0.0} for k in TERCILES}}
        for i in range(14)])
    chk(abs(sum(s["where_vetoed"][k]["share"] for k in TERCILES) - 1.0) < 1e-12, "L5 vetoed-name shares add to one")
    chk(abs(sum(s["weights"][k] for k in TERCILES) - 1.0) < 1e-12, "L6 tercile weights add to one")

    # L7 -- verdict vocabulary matches the shapes it claims to describe
    chk(verdict(s)[0] == "EDGE_ZERO_VARIANCE", "L7 a constant difference is not sold as a t-statistic")
    s2 = json.loads(json.dumps(s))
    for k in TERCILES:
        s2["terciles"][k]["paired"]["t"] = 3.0
        s2["terciles"][k]["paired"]["zero_variance"] = False
    chk(verdict(s2)[0] == "VETO_WORKS_EVERYWHERE", "L8 all-three-tercile t>=2 -> works everywhere")

    # L9 -- turnover of an unchanged book is zero (cost leg is live)
    chk(_turnover({1, 2, 3}, {1, 2, 3}) == 0.0 and _turnover({1}, None) == 1.0, "L9 turnover: unchanged=0, first period=1")

    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--stride", type=int, default=HOLD)
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return cmd_check()

    dates, symbols, close, amount, shares = load_panel()
    rows = run(dates, symbols, close, amount, shares, stride=args.stride)
    if not rows:
        print("no rebalances -- panel empty or gates too tight")
        return 2
    summary = summarise(rows)
    v, detail = verdict(summary)
    frontier, sampled, share = panel_frontier()
    face = {
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates[-1],
        "machine": os.environ.get("COMPUTERNAME", "bm-c").lower().replace(" ", "-"),
        "kind": "astock_resid_veto_size_split",
        "spec": {"hold": HOLD, "stride": args.stride, "cost_one_side": COST_ONE_SIDE,
                 "veto_quantile": VETO_Q, "terciles": list(TERCILES)},
        "panel": {"dates": len(dates), "symbols": len(symbols),
                  "first": dates[0], "last": dates[-1],
                  "frontier": frontier, "frontier_sampled": sampled,
                  "frontier_share": share},
        "rebalances": len(rows),
        "summary": summary,
        "verdict": v,
        "verdict_detail": detail,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, OUT)
    print("verdict=%s periods=%d edge=%.4fpp/period" % (
        v, len(rows), summary["edge_total_pct_per_rebalance"]))
    for k in TERCILES:
        t = summary["terciles"][k]
        print("  %-5s periods=%.0f  A=%.2f%%  B=%.2f%%  diff=%.3fpp t=%s  contrib=%.3fpp  vetoed_share=%.1f%%" % (
            k, t["periods"], t["cagr_net_A"] * 100, t["cagr_net_B"] * 100,
            t["paired"]["mean_pp"] or 0.0,
            "%.2f" % t["paired"]["t"] if t["paired"]["t"] is not None else "n/a",
            summary["edge_contrib_pct"][k] or 0.0,
            100.0 * (summary["where_vetoed"][k]["share"] or 0.0)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
