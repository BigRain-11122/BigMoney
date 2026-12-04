"""ETF composite -- robustness grid + volatility targeting, open-to-open execution.

Execution model (no lookahead):
  decide at close of day t -> execute at OPEN of t+1 -> hold until the OPEN of the
  next rebalance. Daily P&L is open-to-open for whatever is held.

Robustness is reported as a GRID (rebalance x holdings x cost), not a single best cell:
a parameter set that only works in one corner is not stable profit.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
from config import PATHS

IS_END = "2023-12-31"
START = "2020-01-01"
TARGET_VOL = 0.08


def open_to_open_equity(close, openp, amt, score, rebal, n_hold, cost,
                        vol_target=None, start=START, vol_window=60,
                        vol_cap=1.0, vol_floor=0.0, diag=None, ratio_hook=None,
                        select_hook=None, weight_hook=None, scale_hook=None,
                        entry_lag=0, cost_fn=None):
    """vol_cap caps the sizing scale (1.0 = de-lever only, the published behaviour).
    vol_floor (default 0.0 = bit-identical to every published run) is a lower bound on the
    scale: the sizing rule may never take the book below this fraction. Without a floor a
    single noisy 60-bar window can park the book at half size through a whole recovery.
    diag, if a list, collects one {date, est_vol, scale, ratio} row per decision.

    ratio_hook(est_vol, date, picks) -> float optionally supplies the expected
    delivered/estimated vol ratio, dividing the denominator of the sizing rule
    (scale = min(cap, target / (est * ratio))). It must be causal -- it is called at the
    decision, so it may only use data up to that bar. None (default) means ratio 1.0, which
    is bit-identical to the published behaviour.

    select_hook(row, held_names, n_hold, d) -> list of exactly n_hold distinct names
    optionally replaces the plain `nlargest` selection (e.g. a hysteresis buffer that
    needs to see the incumbent book). It is called at the decision, so it may only use
    that bar's score row plus the names already held -- never future data. `None`
    (default) is the plain top-n rule and is bit-identical to the published behaviour; a
    hook that returns the wrong shape raises instead of silently falling back.

    weight_hook(picks, d) -> dict name -> weight optionally replaces the plain equal
    weighting of the selected names (the published `1/n_hold`). It is called at the
    decision, so it may only use data up to that bar. The returned weights must cover
    exactly `picks` and sum to 1.0 (the sizing overlay reads the book's own vol, so a
    book that is not fully invested would be silently re-levered). `None` (default) is
    bit-identical to the published behaviour.

    scale_hook(book, date, path, est_vol) -> float optionally replaces the vol-target
    sizing rule with an arbitrary de-risking RULE (drawdown brake, trend brake, a vol
    target that only applies in a loss regime). `path` is the book's own equity curve up
    to and including this bar (the caller must not look ahead; the hook is called at the
    decision), `est_vol` is the same 60-bar book vol the vol target would use (None when
    it cannot be estimated). The returned scale must be in [0, 1] -- a rule may de-lever
    and never lever up -- and anything else raises instead of being silently clamped.
    scale_hook and vol_target are alternatives: passing both raises. `None` (default) is
    bit-identical to the published behaviour.

    entry_lag selects the bar a NEW book starts accruing on. The decision uses bar d's
    close, so the earliest it can be owned is the open of d+1. entry_lag=0 (the published
    behaviour, kept bit-identical so every printed face stays reproducible) accrues the new
    book from bar d's OPEN -- that open happened before the close the picks were read from,
    i.e. one day of the move is booked before it could have been bought. entry_lag=1 gives
    that bar to the OLD book and starts the new one at the next open, which is what the
    module docstring promises. The difference is one bar per rebalance, so it grows with the
    rebalance frequency; ``scripts/etf_book_entry_lag.py`` measures both and the cost.

    cost_fn(prev_book, new_book, d) -> total cost fraction optionally replaces `cost * turn`
    at the fill. A per-name charge cannot be expressed as one book-wide bp rate: each name
    carries its own quotation grid, so the cost is a sum over traded names, not a rate times
    the turnover. The scalar path is untouched (cost_fn=None is bit-identical to every
    published run, pinned by ``scripts/etf_book_grid_floor.py selftest``). Not combinable with
    entry_lag: the fill bar moves, and the charge would then be computed on a book not yet owned.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]
    rebal_idx = list(range(0, len(dates) - 1, rebal))
    equity, held, daily, turns = 1.0, {}, [], []

    # realised vol of the current book, for the sizing overlay
    rets = op.pct_change()

    def book_vol(book, upto):
        if not book:
            return np.nan
        window = rets.loc[:upto].tail(vol_window)[list(book)]
        if window.shape[0] < 20:
            return np.nan
        w = np.array([book[k] for k in window.columns])
        cov = window.cov().to_numpy()
        return float(np.sqrt(w @ cov @ w) * np.sqrt(252))

    for i in range(len(dates) - 1):
        d = dates[i]
        pending = None
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                if select_hook is None:
                    picks = list(s.nlargest(n_hold).index)
                else:
                    picks = list(select_hook(s, list(held), n_hold, d))
                    if len(picks) != n_hold or len(set(picks)) != n_hold:
                        raise ValueError("select_hook returned %d names (%d unique), expected %d"
                                         % (len(picks), len(set(picks)), n_hold))
                w = {p: 1.0 / n_hold for p in picks}
                if weight_hook is not None:
                    w = dict(weight_hook(picks, d))
                    if set(w) != set(picks):
                        raise ValueError("weight_hook returned %d names, expected the %d picks"
                                         % (len(w), len(picks)))
                    tot = sum(w.values())
                    if not np.isfinite(tot) or abs(tot - 1.0) > 1e-6:
                        raise ValueError("weight_hook weights sum to %r, expected 1.0" % (tot,))
                    if any((not np.isfinite(v)) or v < 0 for v in w.values()):
                        raise ValueError("weight_hook returned a non-finite/negative weight")
                scale = 1.0
                est = None
                ratio = 1.0
                if scale_hook is not None:
                    if vol_target:
                        raise ValueError("scale_hook and vol_target are alternatives; pass one")
                    v = book_vol(w, d)
                    est = float(v) if np.isfinite(v) else None
                    sc = float(scale_hook(w, d, pd.Series(dict(daily)), est))
                    if (not np.isfinite(sc)) or sc < 0.0 or sc > 1.0:
                        raise ValueError("scale_hook returned %r at %s, expected a scale in "
                                         "[0, 1]" % (sc, d.date()))
                    scale = sc
                elif vol_target:
                    v = book_vol(w, d)
                    if np.isfinite(v) and v > 0:
                        est = float(v)
                        if ratio_hook is not None:
                            ratio = float(ratio_hook(est, d, picks))
                            if not np.isfinite(ratio) or ratio <= 0:
                                ratio = 1.0
                        scale = float(max(vol_floor, min(vol_cap, vol_target / (v * ratio))))
                w = {k: v * scale for k, v in w.items()}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                if entry_lag:
                    if cost_fn is not None:
                        raise ValueError("cost_fn needs entry_lag=0 (the fill bar moves the charge)")
                    pending = (w, turn)
                else:
                    equity *= (1.0 - (cost_fn(held, w, d) if cost_fn is not None else cost * turn))
                    turns.append(turn)
                    held = w
                if diag is not None:
                    diag.append({"date": str(d.date()), "est_vol": est, "scale": scale,
                                 "ratio": ratio, "book": list(picks),
                                 "rule": "hook" if scale_hook is not None
                                 else ("vol_target" if vol_target else "none")})
        nxt = dates[i + 1]
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        if entry_lag and pending is not None:
            w2, turn2 = pending
            pending = None
            equity *= (1.0 - cost * turn2)
            turns.append(turn2)
            held = w2
        daily.append((nxt, equity))
    ser = pd.Series(dict(daily)).sort_index()
    return ser, (float(np.mean(turns)) if turns else 0.0)


def stats(ser, label):
    ser = ser.dropna()
    if len(ser) < 40:
        return {"label": label, "note": "short"}
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    # Equity curves are running levels from the panel start, so a sub-window slice begins
    # at whatever level the book had reached. Growth must be measured against the slice's
    # own first level: `last ** (1/yrs) - 1` silently assumed start=1.0 and overstated
    # every IS/OOS CAGR (the 2026-10-25 OOS 26.5% was really 15.2%).
    growth = float(ser.iloc[-1]) / float(ser.iloc[0])
    r = ser.pct_change().dropna()
    vol = r.std() * np.sqrt(252)
    dd = (ser / ser.cummax() - 1)
    yearly = ser.groupby(ser.index.year).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1)
    monthly = ser.resample("ME").last().pct_change().dropna()
    cagr = growth ** (1 / yrs) - 1
    return {
        "label": label, "years": round(yrs, 2),
        "start_level": round(float(ser.iloc[0]), 4),
        "cagr": round(float(cagr), 4),
        "vol": round(float(vol), 4),
        "sharpe": round(float(r.mean() * 252 / vol), 3) if vol > 0 else 0.0,
        "maxdd": round(float(dd.min()), 4),
        "calmar": round(float(cagr / abs(dd.min())), 2) if dd.min() < 0 else None,
        "worst_year": round(float(yearly.min()), 4),
        "neg_years": int((yearly < 0).sum()),
        "worst_month": round(float(monthly.min()), 4),
        "pos_months_pct": round(float((monthly > 0).mean()), 3),
    }


def main(repair=False):
    """repair=True re-runs the identical grid on the split-print-repaired panel and
    writes a SEPARATE face (etf_robust_pf_repair.json). The published
    etf_robust_pf.json is never rewritten in place (E81 twin-face rule)."""
    close, openp, amt, feats = E.build_panel()
    n_flip = None
    if repair:
        import etf_equity_alpha as A
        close, openp, n_flip = A.repair_flips(close, openp)
        print("repaired flip cells:", n_flip, flush=True)
    score = E.build_score(close, amt, feats)
    print("universe", close.shape[1], flush=True)

    grid = []
    for n_hold in (3, 5, 8):
        for rebal in (10, 20, 40):
            for cost in (0.0005, 0.0010):
                ser, turn = open_to_open_equity(close, openp, amt, score, rebal, n_hold, cost)
                m = stats(ser, "N%d_R%d_%dbp" % (n_hold, rebal, cost * 1e4))
                m["turnover"] = round(turn, 2)
                for lbl, sl in (("is", ser[ser.index <= IS_END]), ("oos", ser[ser.index > IS_END])):
                    mm = stats(sl, m["label"] + "_" + lbl)
                    for k in ("cagr", "sharpe", "maxdd"):
                        m[k + "_" + lbl] = mm.get(k)
                grid.append(m)
                print(m, flush=True)

    df = pd.DataFrame(grid)
    print("\n=== grid, sorted by full Sharpe ===")
    cols = ["label", "cagr", "sharpe", "maxdd", "calmar", "worst_year",
            "worst_month", "pos_months_pct", "turnover", "cagr_is", "cagr_oos", "sharpe_oos"]
    print(df[cols].sort_values("sharpe", ascending=False).to_string(index=False))

    # volatility-targeted version of a mid-grid cell (not the best cell)
    base = "N5_R20_10bp"
    ser_base, _ = open_to_open_equity(close, openp, amt, score, 20, 5, 0.0010)
    ser_vt, _ = open_to_open_equity(close, openp, amt, score, 20, 5, 0.0010,
                                   vol_target=TARGET_VOL)
    print("\n=== vol target %.0f%% vs base (%s) ===" % (TARGET_VOL * 100, base))
    vt = []
    for lbl, s in (("base_full", ser_base), ("vt_full", ser_vt),
                   ("base_oos", ser_base[ser_base.index > IS_END]),
                   ("vt_oos", ser_vt[ser_vt.index > IS_END])):
        m = stats(s, lbl)
        vt.append(m)
        print(m)

    out = {"grid": grid, "vol_target": vt, "target_vol": TARGET_VOL,
           "execution": "decision at close t, execute at open t+1, hold to next open"}
    name = "etf_robust_pf.json"
    if repair:
        out["flips_repaired"] = n_flip
        out["panel"] = "split-print-repaired twin of etf_robust_pf.json (E81: published face untouched)"
        name = "etf_robust_pf_repair.json"
    p = os.path.join(PATHS.results_dir, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", p)


if __name__ == "__main__":
    main("--repair" in sys.argv[1:])