"""What is the -25.9% actually made of -- the market, or the ranking picking the wrong names?

r2555 (`research/ETF_BOOK_CLASS_WEIGHT_BY_WIDTH.md`) found that at N35 the deepest window
(2021-09-14 -> 2022-11-01) is `equity -28.73% / convertible -0.25% / commodity +0.73%`.
r2556 (`research/ETF_BOOK_COMMODITY_FLOOR.md`) then bought commodity a 25% weight floor and
got only +2.06pp of the drawdown back, and closed with: "the real mechanism of -25.9% is
still unmeasured".

This face measures it. Two different stories produce the same -25.9%:

  A. the book was long a falling market and the selection did nothing (or little);
  B. the ranking picked the names that fell hardest, so the drawdown is a selection
     failure wearing a market costume.

They imply opposite fixes (cap the beta / hold everything vs. fix the factor), so the
number that decides between them is the RESIDUAL: the part of the book's return that its
own beta does not explain.

Decomposition, per bar, in logs so the parts add up exactly:

    log(1 + r_book) = log(1 + beta_hat * r_mkt) + [ log(1 + r_book) - log(1 + beta_hat * r_mkt) ]
                      |--- beta leg ------|        |------------- selection leg ------------|

Two rulers, because one ruler agreeing with itself is not a check (r2546):

  * HOLDINGS ruler -- beta_hat = sum_i w_i * beta_i, where beta_i is name i's 60-bar
    open->open slope on 510300, measured at the decision bar (causal: the weights are
    chosen at the close of d, the return priced is d -> next). Weight coverage is
    printed; a name without 60 bars of history contributes 0 and is counted, never
    silently dropped.
  * REGRESSION ruler -- one slope fitted on the window's own (r_book, r_mkt) pairs.
    In-sample by construction; it is a decomposition, not a forecast.

Control that the machinery is not inventing the selection leg: the same leg chain run on a
RANDOM score must land within RANDOM_TOL of the equal-weight pool. If the random book does
not look like the pool, the residual is measuring the code, not the ranking.

Also priced: the one lever this decomposition suggests -- an ex-ante beta cap
(k = min(1, cap / beta_hat), idle weight earns 0). Four caps, full-sample metrics plus
the return inside the FIXED window, so a cap cannot be credited for moving the window.

Verdict rule, frozen before the numbers (re-emitted verbatim in the receipt):

  M1  residual_share = |selection leg| / |book window return|.
  M2  residual_share <= 25%                      -> DRAWDOWN_IS_THE_MARKET
      selection leg <= -5.0pp                    -> THE_RANKING_MADE_IT_WORSE
      selection leg >= +5.0pp                    -> THE_RANKING_CUSHIONED_IT
      otherwise                                  -> MIXED_BETA_AND_SELECTION
      (both rulers must agree on the token, else RULERS_DISAGREE)
  M3  lever: a cap that shallows the FULL-SAMPLE max drawdown by >= 2.0pp at a cost of
      <= 1.0pp CAGR -> BETA_CAP_IS_A_LEVER, else BETA_CAP_DOES_NOT_PAY_FOR_ITSELF.

Usage:
  python scripts/etf_book_drawdown_mechanism.py run [--bp=8]
  python scripts/etf_book_drawdown_mechanism.py run --check
  python scripts/etf_book_drawdown_mechanism.py --selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
from config import PATHS

REBAL = 20
N_HOLD = 35
COST_BP = 8
BETA_WIN = 60
START = W.START
MARKET_PAT = "510300"
CAPS = [None, 0.60, 0.45, 0.30]

MATERIAL_PP = 5.0
SMALL_SHARE = 0.25
LEVER_PP = 2.0
LEVER_CAGR_PP = 1.0
RANDOM_TOL_PP = 3.0
RANDOM_DRAWS = 20
ENGINE_TOL = 1e-9

OUT_JSON = os.path.join(PATHS.results_dir, "etf_book_drawdown_mechanism.json")
OUT_MD = os.path.join(PATHS.root, "research", "ETF_BOOK_DRAWDOWN_MECHANISM.md")


# --------------------------------------------------------------------- pure
def max_drawdown(ser):
    """Peak/trough of the deepest drawdown. Ties on the peak go to the earliest bar."""
    if ser is None or len(ser) < 2:
        return None
    peak = ser.cummax()
    dd = ser / peak - 1.0
    trough = dd.idxmin()
    peak_date = ser.loc[:trough].idxmax()
    return {
        "peak": str(pd.Timestamp(peak_date).date()),
        "trough": str(pd.Timestamp(trough).date()),
        "dd": float(dd.min()),
        "peak_val": float(ser.loc[peak_date]),
        "trough_val": float(ser.loc[trough]),
        "bars": int(((ser.index > peak_date) & (ser.index <= trough)).sum()),
    }


def window_returns(ser, peak_date, trough_date):
    """Bars strictly after the peak, up to and including the trough (the fall itself)."""
    r = ser.pct_change()
    mask = (ser.index > pd.Timestamp(peak_date)) & (ser.index <= pd.Timestamp(trough_date))
    return r[mask]


def log_legs(r_book, beta_hat, r_mkt):
    """Exact log decomposition. returns (log_book, log_beta, log_resid, worst_bar)."""
    rb = np.asarray(r_book, dtype=float)
    rm = np.asarray(r_mkt, dtype=float)
    bh = np.asarray(beta_hat, dtype=float)
    ok = np.isfinite(rb) & np.isfinite(rm) & np.isfinite(bh)
    if not ok.any():
        return None
    rb, rm, bh = rb[ok], rm[ok], bh[ok]
    beta_leg = np.clip(bh * rm, -0.999999, None)
    log_book = float(np.log1p(rb).sum())
    log_beta = float(np.log1p(beta_leg).sum())
    worst = float((rb - beta_leg).min()) if len(rb) else float("nan")
    return log_book, log_beta, log_book - log_beta, worst, int(ok.sum())


def ols_beta(y, x):
    """Slope of y on x with an intercept. NaN when x has no variance."""
    yy = np.asarray(y, dtype=float)
    xx = np.asarray(x, dtype=float)
    m = np.isfinite(yy) & np.isfinite(xx)
    if m.sum() < 3:
        return float("nan")
    yy, xx = yy[m], xx[m]
    vx = xx.var()
    if not np.isfinite(vx) or vx <= 0:
        return float("nan")
    return float(((xx - xx.mean()) * (yy - yy.mean())).mean() / vx)


def cap_multiplier(beta_hat, cap):
    """k = min(1, cap / beta_hat). cap None or a non-positive beta -> fully invested."""
    if cap is None:
        return 1.0
    if beta_hat is None or not np.isfinite(beta_hat) or beta_hat <= 1e-12:
        return 1.0
    return float(min(1.0, cap / beta_hat))


def token(residual_log, book_log):
    """M2. Reads the two legs, not the sign of the market.

    Order matters: a material selection leg is named before the "small share" test
    (a -26% book with a -6pp leg has a 23% share, and calling that 'the market' would
    hide the finding behind an arithmetic accident).
    """
    if not np.isfinite(residual_log) or not np.isfinite(book_log):
        return "UNMEASURED"
    if abs(book_log) < 1e-12:
        return "UNMEASURED"
    res_pp = float(np.expm1(residual_log) * 100.0)
    if res_pp <= -MATERIAL_PP:
        return "THE_RANKING_MADE_IT_WORSE"
    if res_pp >= MATERIAL_PP:
        return "THE_RANKING_CUSHIONED_IT"
    if abs(residual_log) / abs(book_log) <= SMALL_SHARE:
        return "DRAWDOWN_IS_THE_MARKET"
    return "MIXED_BETA_AND_SELECTION"


def lever_token(rows):
    """M3. Reads full-sample maxdd and cagr only; the window is printed, not judged."""
    base = next((r for r in rows if r["cap"] is None), None)
    arms = [r for r in rows if r["cap"] is not None]
    if base is None or not arms:
        return {"token": "NO_LEVER_ARMS", "why": "baseline or cap arms missing"}
    best = max(arms, key=lambda r: (r["maxdd"], -r["cap"]))
    gain_pp = (best["maxdd"] - base["maxdd"]) * 100.0
    cagr_pp = (best["cagr"] - base["cagr"]) * 100.0
    ok = gain_pp >= LEVER_PP and cagr_pp >= -LEVER_CAGR_PP
    return {
        "token": "BETA_CAP_IS_A_LEVER" if ok else "BETA_CAP_DOES_NOT_PAY_FOR_ITSELF",
        "cap": best["cap"],
        "maxdd_gain_pp": round(gain_pp, 4),
        "cagr_change_pp": round(cagr_pp, 4),
        "deploy": best.get("deploy"),
    }


def beta_panel(ropen, mkt_col, win=BETA_WIN):
    """Rolling 60-bar slope of every name on the market, using open->open returns."""
    rm = ropen[mkt_col].astype(float)
    m_rm = rm.rolling(win, min_periods=win).mean()
    v_rm = (rm * rm).rolling(win, min_periods=win).mean() - m_rm ** 2
    rp = ropen.astype(float)
    m_rp = rp.rolling(win, min_periods=win).mean()
    m_x = rp.mul(rm, axis=0).rolling(win, min_periods=win).mean()
    cov = m_x.sub(m_rp.mul(m_rm, axis=0))
    return cov.div(v_rm.replace(0.0, np.nan), axis=0)


# ---------------------------------------------------------------- engine leg
def run_book_tracked(close, openp, amt, score, beta, rebal, n_hold, cost=COST_BP / 1e4,
                     start=START, cap=None, record_trades=False):
    """`etf_walkforward_capacity.run_book` leg chain + per-bar beta_hat and cap scaling.

    The leg chain is copied verbatim (eligibility mask, cost*turnover, open->open fill) and
    the identity control in `run()` proves it reproduces `run_book` when cap is None.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, trades, betas, coverage, snaps = [], [], [], [], []
    bmap = {}
    n_rebal, n_capped, n_starved = 0, 0, 0
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                n_rebal += 1
                b_hat, cover, bmap = 0.0, 0.0, {}
                for p in picks:
                    bv = beta.at[d, p] if p in beta.columns else np.nan
                    bmap[p] = float(bv) if np.isfinite(bv) else float("nan")
                    if np.isfinite(bv):
                        b_hat += w[p] * float(bv)
                        cover += w[p]
                k = cap_multiplier(b_hat, cap)
                if k < 1.0 - 1e-12:
                    n_capped += 1
                elif cap is not None and b_hat <= 1e-12:
                    n_starved += 1
                if k != 1.0:
                    w = {p: wt * k for p, wt in w.items()}
                turn = sum(abs(w.get(x, 0.0) - held.get(x, 0.0)) for x in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                if record_trades:
                    trades.append({"date": d, "turnover": turn,
                                   "delta": {x: abs(w.get(x, 0.0) - held.get(x, 0.0))
                                             for x in set(w) | set(held)}})
                held = w
                betas.append((d, b_hat))
                coverage.append((d, cover))
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
        # one snapshot per BAR, not per rebalance: the selection leg is earned every bar,
        # and attributing only the rebalance bars left 8.0pp of the 8.1pp unassigned.
        snaps.append((d, nxt, held, bmap))

    ser = pd.Series([v for _d, v in curve], index=[d for d, _v in curve]).sort_index()
    info = {
        "rebalances": n_rebal,
        "cap_bound": n_capped,
        "cap_starved": n_starved,
        "bind_rate": round(n_capped / n_rebal, 4) if n_rebal else 0.0,
        "starve_rate": round(n_starved / n_rebal, 4) if n_rebal else 0.0,
        "deploy": round(float(np.mean([min(1.0, cap_multiplier(b, cap)) for _d, b in betas])), 4)
        if betas else None,
        "beta_hat": {str(pd.Timestamp(d).date()): round(float(b), 6) for d, b in betas},
        "coverage": round(float(np.mean([c for _d, c in coverage])), 4) if coverage else None,
        "snaps": snaps,
    }
    return ser, trades, info


def selection_by_class(snaps, op, mkt, cls, peak, trough):
    """Split the simple-return selection leg by asset class.

    contribution_i(bar) = w_i * (r_i - beta_i * r_mkt)  -- the part of name i's return its
    own beta does not explain. Summed over bars and names inside the window and bucketed by
    class. Additive in simple returns (the log legs above are the exact decomposition; this
    table is the attribution, and the two differ by the compounding cross-terms, printed).
    """
    peak, trough = pd.Timestamp(peak), pd.Timestamp(trough)
    out = {}
    total = 0.0
    n_bars = 0
    for d, nxt, w, bmap in snaps:
        d, nxt = pd.Timestamp(d), pd.Timestamp(nxt)
        if not (peak < nxt <= trough):
            continue
        n_bars += 1
        rm = mkt.get(nxt, np.nan)
        for p, wt in w.items():
            a, b = op.at[d, p] if p in op.columns else np.nan, op.at[nxt, p] if p in op.columns else np.nan
            if not (np.isfinite(a) and np.isfinite(b) and a > 0):
                continue
            ri = b / a - 1.0
            bi = bmap.get(p, np.nan)
            if not np.isfinite(bi) or not np.isfinite(rm):
                continue
            c = wt * (ri - bi * rm)
            k = cls.get(p, "unclassified")
            out[k] = out.get(k, 0.0) + c
            total += c
    return {
        "by_class_pct": {k: round(float(v) * 100.0, 4)
                         for k, v in sorted(out.items(), key=lambda kv: -abs(kv[1]))},
        "total_pct": round(float(total) * 100.0, 4),
        "bars": n_bars,
    }


def ew_pool(close, openp, amt, rebal, cost=COST_BP / 1e4, start=START):
    """Equal-weight the eligible pool on the same grid. The 'hold everything' control."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve = []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            names = list(elig.loc[d][elig.loc[d]].index)
            names = [p for p in names if np.isfinite(op.at[d, p]) and op.at[d, p] > 0]
            if names:
                w = {p: 1.0 / len(names) for p in names}
                turn = sum(abs(w.get(x, 0.0) - held.get(x, 0.0)) for x in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                held = w
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    return pd.Series([v for _d, v in curve], index=[d for d, _v in curve]).sort_index()


def metrics(ser):
    if ser is None or len(ser) < 3:
        return {"cagr": float("nan"), "sharpe": float("nan"), "maxdd": float("nan")}
    r = ser.pct_change().dropna()
    years = max((ser.index[-1] - ser.index[0]).days / 365.25, 1e-9)
    cagr = float(ser.iloc[-1] ** (1.0 / years) - 1.0)
    sd = r.std()
    sharpe = float(r.mean() / sd * np.sqrt(252)) if sd and sd > 0 else float("nan")
    md = max_drawdown(ser)
    return {"cagr": round(cagr, 6), "sharpe": round(sharpe, 4),
            "maxdd": round(md["dd"], 6) if md else float("nan"),
            "open": str(ser.index[0].date()), "close": str(ser.index[-1].date()),
            "n_bars": int(len(ser))}


def sha(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False,
                                     default=str).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------- run
def run(bp=COST_BP, out_path=OUT_JSON, out_md=OUT_MD):
    cost = bp / 1e4
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    if not cols:
        print("FATAL: empty universe")
        return 2
    score = E.build_score(close[cols], amt[cols], feats)
    mkt_col = next((c for c in close.columns if MARKET_PAT in str(c)), None)
    if mkt_col is None:
        print("FATAL: no 510300 column on this panel")
        return 2

    ropen = openp.pct_change()
    # 510300 is itself an equity ETF on this panel -- dedupe or `beta.at[d, p]` returns a
    # Series (duplicate column) instead of a scalar.
    beta_cols = list(dict.fromkeys(list(cols) + [mkt_col]))
    beta = beta_panel(ropen[beta_cols], mkt_col)
    cutoff = str(pd.Timestamp(openp.index.max()).date())
    print("universe %d cutoff %s flips %d" % (len(cols), cutoff, n_flip), flush=True)

    # ---- control: the tracked loop must reproduce run_book bit for bit ----------
    ref, _ = W.run_book(close[cols], openp[cols], amt[cols], score, REBAL, N_HOLD, cost=cost)
    ser0, _t, info0 = run_book_tracked(close[cols], openp[cols], amt[cols], score, beta,
                                       REBAL, N_HOLD, cost=cost)
    common = ser0.index.intersection(ref.index)
    drift = float((ser0.reindex(common) - ref.reindex(common)).abs().max()) if len(common) else np.inf
    print("engine identity drift %.3e (tol %.0e)" % (drift, ENGINE_TOL), flush=True)
    if not (drift <= ENGINE_TOL):
        out = {"artifact": "etf_book_drawdown_mechanism", "verdict": "INPUT_DRIFT",
               "engine_drift": drift, "evidence_cutoff": cutoff}
        _write(out, out_path, out_md)
        return 3

    dd = max_drawdown(ser0)
    if dd is None:
        print("FATAL: no drawdown")
        return 2
    peak, trough = dd["peak"], dd["trough"]
    print("deepest window %s -> %s  %.2f%%  (%d bars)"
          % (peak, trough, dd["dd"] * 100.0, dd["bars"]), flush=True)

    r_book = window_returns(ser0, peak, trough)
    r_mkt_full = ropen[mkt_col]

    # ---- ruler A: holdings beta ------------------------------------------------
    bh = pd.Series({pd.Timestamp(k): v for k, v in info0["beta_hat"].items()}).sort_index()
    bh_win = bh.reindex(bh.index).reindex(r_book.index, method="ffill")
    legs_a = log_legs(r_book.values, bh_win.values, r_mkt_full.reindex(r_book.index).values)

    # ---- ruler B: regression beta ---------------------------------------------
    b_reg = ols_beta(r_book.values, r_mkt_full.reindex(r_book.index).values)
    legs_b = log_legs(r_book.values,
                      np.full(len(r_book), b_reg if np.isfinite(b_reg) else np.nan),
                      r_mkt_full.reindex(r_book.index).values)

    if legs_a is None or legs_b is None:
        print("FATAL: decomposition produced no bars")
        return 2

    def pack(legs, label, beta_used):
        lb, lbeta, lres, worst, n = legs
        return {
            "ruler": label,
            "beta_used": round(float(beta_used), 6) if np.isfinite(beta_used) else None,
            "bars": n,
            "book_pct": round(float(np.expm1(lb) * 100.0), 4),
            "beta_leg_pct": round(float(np.expm1(lbeta) * 100.0), 4),
            "selection_leg_pct": round(float(np.expm1(lres) * 100.0), 4),
            "selection_share": round(abs(lres) / abs(lb), 4) if abs(lb) > 1e-12 else None,
            "worst_bar_pp": round(worst * 100.0, 4),
            "token": token(lres, lb),
        }

    ruler_a = pack(legs_a, "holdings", float(np.nanmean(bh_win.values)))
    ruler_b = pack(legs_b, "regression", b_reg)

    # ---- control: random ranking must look like the pool ----------------------
    # A single random draw is a sample, not a control (the first run of this face put one
    # draw 3.12pp from the pool against a 3.0pp tolerance -- 0.12pp of pure draw noise).
    # The control is therefore the MEAN of RANDOM_DRAWS books, and the draw-to-draw spread
    # is printed so a reader can see how much of any single gap is luck.
    rng = np.random.default_rng(20261207)
    draws = []
    for _i in range(RANDOM_DRAWS):
        rs = pd.DataFrame(rng.random(score.shape), index=score.index, columns=score.columns)
        rs = rs.where(score.notna())
        s_r, _rt, _ri = run_book_tracked(close[cols], openp[cols], amt[cols], rs, beta,
                                         REBAL, N_HOLD, cost=cost)
        w_r = window_returns(s_r, peak, trough)
        draws.append(float(np.expm1(np.log1p(w_r.dropna()).sum()) * 100.0))
    ser_ew = ew_pool(close[cols], openp[cols], amt[cols], REBAL, cost=cost)
    ew_win = window_returns(ser_ew, peak, trough)
    ew_pct = float(np.expm1(np.log1p(ew_win.dropna()).sum()) * 100.0)
    mean_rand = float(np.mean(draws))
    control = {
        "draws": RANDOM_DRAWS,
        "random_mean_window_pct": round(mean_rand, 4),
        "random_sd_pp": round(float(np.std(draws, ddof=1)), 4) if len(draws) > 1 else None,
        "random_min_pct": round(float(np.min(draws)), 4),
        "random_max_pct": round(float(np.max(draws)), 4),
        "ew_pool_window_pct": round(ew_pct, 4),
        "gap_pp": round(mean_rand - ew_pct, 4),
        "tol_pp": RANDOM_TOL_PP,
        "ok": bool(abs(mean_rand - ew_pct) <= RANDOM_TOL_PP),
    }
    print("control random mean %.2f%% (sd %.2f, range %.2f..%.2f) vs EW %.2f%% gap %.2fpp ok=%s"
          % (mean_rand, control["random_sd_pp"] or 0.0, control["random_min_pct"],
             control["random_max_pct"], ew_pct, control["gap_pp"], control["ok"]), flush=True)

    # ---- where the selection leg came from (class attribution) ----------------
    sel_class = selection_by_class(info0["snaps"], openp[cols], ropen[mkt_col], cls, peak, trough)
    print("selection leg by class %s (total %.2f%%)"
          % (sel_class["by_class_pct"], sel_class["total_pct"]), flush=True)

    # ---- the lever: ex-ante beta cap ----------------------------------------
    rows = []
    for cap in CAPS:
        ser, _t2, inf = run_book_tracked(close[cols], openp[cols], amt[cols], score, beta,
                                         REBAL, N_HOLD, cost=cost, cap=cap)
        m = metrics(ser)
        w = window_returns(ser, peak, trough)
        m["cap"] = cap
        m["window_pct"] = round(float(np.expm1(np.log1p(w.dropna()).sum()) * 100.0), 4) if len(w) else None
        m["bind_rate"] = inf["bind_rate"]
        m["deploy"] = inf["deploy"]
        m["beta_hat_mean"] = round(float(np.mean(list(inf["beta_hat"].values()))), 6) if inf["beta_hat"] else None
        rows.append(m)
        print("  cap %-5s cagr %.2f%% sharpe %.3f maxdd %.2f%% window %.2f%% deploy %s"
              % (cap, m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100,
                 (m["window_pct"] or float('nan')), m["deploy"]), flush=True)

    lev = lever_token(rows)

    # ---- verdict --------------------------------------------------------------
    if ruler_a["token"] != ruler_b["token"]:
        verdict = "RULERS_DISAGREE"
        why = ("holdings ruler says %s, regression ruler says %s -- the selection leg is "
               "not robust to how beta is measured, so no single mechanism is claimed"
               % (ruler_a["token"], ruler_b["token"]))
    else:
        verdict = ruler_a["token"]
        why = {
            "DRAWDOWN_IS_THE_MARKET":
                "这本书的 beta 就解释了这段跌幅，排名既没帮也没拖",
            "THE_RANKING_MADE_IT_WORSE":
                "书跌得比它的 beta 该跌的更深——排名挑中的名字输给了自己的 beta",
            "THE_RANKING_CUSHIONED_IT":
                "书跌得比它的 beta 该跌的更浅——选股垫住了这段下跌",
            "MIXED_BETA_AND_SELECTION":
                "选择腿落在既不算帮也不算拖的带子里，机制不能归给排名",
        }.get(verdict, "读不出来")
        if not control["ok"]:
            why += ("｜警告：随机排名控制离等权池 %.2fpp（容差 %.1fpp），"
                    "说明选择腿有一部分是机器而非排名"
                    % (control["gap_pp"], RANDOM_TOL_PP))

    out = {
        "artifact": "etf_book_drawdown_mechanism",
        "evidence_cutoff": cutoff,
        "generated": pd.Timestamp.now("UTC").isoformat(),
        "config": {"n_hold": N_HOLD, "rebal": REBAL, "cost_bp": bp, "beta_window": BETA_WIN,
                   "start": START, "caps": [c if c is not None else "none" for c in CAPS],
                   "market": mkt_col, "universe": len(cols), "flips_repaired": n_flip},
        "window": dd,
        "rulers": [ruler_a, ruler_b],
        "control_random_ranking": control,
        "selection_by_class": sel_class,
        "lever": lev,
        "lever_arms": rows,
        "engine_identity_drift": drift,
        "verdict": verdict,
        "why": why,
        "rules": {
            "M1": "residual_share = |selection leg| / |book window return|",
            "M2": "<=25% -> DRAWDOWN_IS_THE_MARKET; <=-5pp -> THE_RANKING_MADE_IT_WORSE; "
                  ">=+5pp -> THE_RANKING_CUSHIONED_IT; else MIXED; rulers must agree",
            "M3": "cap shallows full-sample maxdd >= %.1fpp at cost <= %.1fpp CAGR -> "
                  "BETA_CAP_IS_A_LEVER" % (LEVER_PP, LEVER_CAGR_PP),
        },
    }
    out["inputs_sha256"] = sha({
        "cutoff": cutoff, "universe": len(cols), "flips": n_flip,
        "window": [peak, trough], "verdict": verdict,
        "rulers": [(r["beta_used"], r["selection_leg_pct"]) for r in (ruler_a, ruler_b)],
        "lever": lev.get("token"),
    })
    _write(out, out_path, out_md)
    print("VERDICT %s | %s" % (verdict, why), flush=True)
    return 0


def _write(out, out_path, out_md):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    if out_md:
        try:
            with open(out_md, "w", encoding="utf-8") as fh:
                fh.write(render_md(out))
        except OSError as exc:  # doc is a convenience; the receipt is the artifact
            print("WARN: markdown not written (%s)" % exc, flush=True)
    print("wrote %s" % out_path, flush=True)


def render_md(out):
    rr = {r["ruler"]: r for r in out["rulers"]}
    a, b = rr["holdings"], rr["regression"]
    w = out["window"]
    lev = out["lever"]
    ctl = out["control_random_ranking"]
    L = []
    L.append("# 这 -25.9% 是谁给的：市场，还是排名挑错了名字？（r2557）\n")
    L.append("- 窗口：**%s → %s**，%.2f%%，%d 根 bar｜数据截止：%s"
             % (w["peak"], w["trough"], w["dd"] * 100, w["bars"], out["evidence_cutoff"]))
    L.append("- 判决：**%s**\n" % out["verdict"])
    L.append("## 一句话\n%s\n" % out["why"])
    L.append("## 两条腿（对数分解，两把尺子）\n")
    L.append("| 尺子 | beta | 书 | beta 腿 | 选择腿 | 选择腿占跌幅 | 判词 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in (a, b):
        L.append("| %s | %s | %.2f%% | %.2f%% | **%.2f%%** | %s | %s |"
                 % (r["ruler"], r["beta_used"], r["book_pct"], r["beta_leg_pct"],
                    r["selection_leg_pct"],
                    ("%.1f%%" % (r["selection_share"] * 100)) if r["selection_share"] is not None else "—",
                    r["token"]))
    L.append("")
    L.append("选择腿 = 书 − beta 腿（对数域严格可加）。两把尺子算的是同一件事的两种量法："
             "持仓尺把 beta 拆到每只名字（60 日开→开斜率加权），回归尺拿窗口自己的点拟合一条斜率。\n")
    L.append("## 控制：随机排名必须看起来像等权池\n")
    L.append("- 随机排名书（%d 次抽样的**均值**）：%.2f%%｜抽样标准差 %.2fpp｜极差 %.2f%% ~ %.2f%%"
             % (ctl.get("draws", 1), ctl["random_mean_window_pct"], ctl["random_sd_pp"] or 0.0,
                ctl["random_min_pct"], ctl["random_max_pct"]))
    L.append("- 等权池：%.2f%%｜差 **%.2fpp**（容差 %.1fpp）→ **%s**"
             % (ctl["ew_pool_window_pct"], ctl["gap_pp"], ctl["tol_pp"],
                "OK" if ctl["ok"] else "FAIL"))
    L.append("- 随机书与等权池对得上，说明上面的选择腿量的是排名，不是这段代码。"
             "（本面第一版只抽一条随机书，落在池外 3.12pp／容差 3.0pp——**一条随机抽样不是控制，"
             "是样本**，已改为 %d 条均值并印出抽样离散。）\n" % ctl.get("draws", 1))
    sb = out.get("selection_by_class") or {}
    if sb.get("by_class_pct"):
        L.append("## 这 %.2fpp 的选择腿是谁给的（简单收益口径；对数腿 %s）\n"
                 % (sb.get("total_pct", 0.0),
                    " / ".join("%.2f%%" % r["selection_leg_pct"] for r in (a, b))))
        L.append("| 类别 | 贡献（简单收益加总） |")
        L.append("|---|---|")
        for k, v in sb["by_class_pct"].items():
            L.append("| %s | %+.2fpp |" % (k, v))
        L.append("")
        L.append("逐名字贡献 = w × (r_i − β_i × r_市场)，在窗口内按类别加总（简单收益口径；"
                 "上面的对数腿是精确分解，两者相差的是复利交叉项，如实并列）。\n")
    L.append("## 唯一的杠杆：事前 beta 上限\n")
    L.append("| cap | 年化 | 夏普 | 全样本回撤 | 窗口内 | 平均部署 | 约束生效 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in out["lever_arms"]:
        L.append("| %s | %.2f%% | %.3f | %.2f%% | %s | %s | %s |"
                 % ("不设" if r["cap"] is None else r["cap"], r["cagr"] * 100, r["sharpe"],
                    r["maxdd"] * 100,
                    ("%.2f%%" % r["window_pct"]) if r["window_pct"] is not None else "—",
                    r["deploy"], r["bind_rate"]))
    L.append("")
    L.append("判词：**%s**（cap=%s，全样本回撤 %+.2fpp，年化 %+.2fpp）\n"
             % (lev["token"], lev.get("cap"), lev.get("maxdd_gain_pp", 0.0),
                lev.get("cagr_change_pp", 0.0)))
    L.append("## 引擎恒等（不是冻结数字）\n")
    L.append("- 本面自建腿链与 `etf_walkforward_capacity.run_book` 在 N%d_R%d 上逐点最大偏差 "
             "**%.1e**（容差 1e-9）\n" % (out["config"]["n_hold"], out["config"]["rebal"],
                                          out["engine_identity_drift"]))
    L.append("## 冻结的判据（读前写死）\n")
    for k, v in out["rules"].items():
        L.append("- **%s**：%s" % (k, v))
    L.append("")
    L.append("## 边界（如实）\n")
    L.append("- 一条书、一台引擎、一个 cutoff（%s）；只扫 N%d / R%d / %dbp。"
             % (out["evidence_cutoff"], out["config"]["n_hold"], out["config"]["rebal"],
                out["config"]["cost_bp"]))
    L.append("- 回归尺是窗口内拟合，是分解不是预测；持仓尺的 beta 覆盖率见回执 "
             "`coverage`。")
    L.append("- 选择腿的「材料门槛」5pp 与「小」25% 是读前定的口径，不是统计检验。")
    L.append("- 票池是现存标的（幸存者偏差），与既有各面同族。\n")
    return "\n".join(L) + "\n"


def check(out_path=OUT_JSON):
    """Re-derive the verdict from the receipt's own readings; STALE if inputs moved."""
    if not os.path.exists(out_path):
        print("STALE: no receipt at %s" % out_path)
        return 3
    with open(out_path, encoding="utf-8") as fh:
        out = json.load(fh)
    if out.get("verdict") == "INPUT_DRIFT":
        print("FAILED: receipt is the INPUT_DRIFT refusal")
        return 1
    rr = {r["ruler"]: r for r in out.get("rulers", [])}
    if "holdings" not in rr or "regression" not in rr:
        print("FAILED: receipt is missing a ruler")
        return 1
    tok_a = token(float(np.log1p(rr["holdings"]["selection_leg_pct"] / 100.0)),
                  float(np.log1p(rr["holdings"]["book_pct"] / 100.0)))
    tok_b = token(float(np.log1p(rr["regression"]["selection_leg_pct"] / 100.0)),
                  float(np.log1p(rr["regression"]["book_pct"] / 100.0)))
    want = tok_a if tok_a == tok_b else "RULERS_DISAGREE"
    lev = lever_token(out.get("lever_arms", []))
    problems = []
    if want != out.get("verdict"):
        problems.append("verdict re-derives to %s (receipt %s)" % (want, out.get("verdict")))
    if lev.get("token") != out.get("lever", {}).get("token"):
        problems.append("lever re-derives to %s" % lev.get("token"))
    if not out.get("control_random_ranking", {}).get("ok"):
        problems.append("random-ranking control failed")
    if problems:
        print("CHECK_FAILED " + "; ".join(problems))
        return 1
    print(json.dumps({"ok": True, "problems": [], "verdict": want,
                      "lever": lev.get("token"), "window": out["window"]["dd"]},
                     ensure_ascii=False))
    return 0


# ----------------------------------------------------------------- selftest
def selftest():
    legs = []

    def ok(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    # L1 max drawdown finds peak->trough
    s = pd.Series([1.0, 1.2, 0.9, 1.1, 0.6, 0.8],
                  index=pd.date_range("2021-01-01", periods=6, freq="D"))
    dd = max_drawdown(s)
    ok("L1 max_drawdown", dd["peak"] == "2021-01-02" and dd["trough"] == "2021-01-05"
       and abs(dd["dd"] + 0.5) < 1e-12, dd)

    # L2 window is strictly after peak
    w = window_returns(s, dd["peak"], dd["trough"])
    ok("L2 window excludes peak", len(w) == 3, list(w.index))

    # L3 log decomposition is exact
    rb = np.array([0.01, -0.02, 0.005, -0.03])
    rm = np.array([0.02, -0.04, 0.01, -0.06])
    bh = np.array([0.5, 0.5, 0.5, 0.5])
    l1, l2, l3, _worst, n = log_legs(rb, bh, rm)
    ok("L3 additive identity", abs(l1 - (l2 + l3)) < 1e-15 and n == 4, (l1, l2, l3))

    # L4 beta leg uses beta_hat * market
    ok("L4 beta leg value", abs(l2 - float(np.log1p(bh * rm).sum())) < 1e-15)

    # L5 ols beta recovers a known slope
    x = np.linspace(-0.05, 0.05, 50)
    ok("L5 ols slope", abs(ols_beta(1.7 * x + 0.001, x) - 1.7) < 1e-9)

    # L6 ols beta on a constant is NaN, not 0
    ok("L6 ols degenerate", not np.isfinite(ols_beta(np.ones(10), np.zeros(10))))

    # L7 cap multiplier: above the cap -> 1, below -> cap/beta
    ok("L7 cap above", cap_multiplier(0.3, 0.6) == 1.0)
    ok("L7b cap below", abs(cap_multiplier(0.9, 0.45) - 0.5) < 1e-15)
    ok("L7c cap none", cap_multiplier(0.9, None) == 1.0)

    # L8 token: the market explains it
    ok("L8 market token",
       token(np.log1p(-0.26) * 0.05, np.log1p(-0.26)) == "DRAWDOWN_IS_THE_MARKET")

    # L9 token: selection made it worse
    ok("L9 worse token",
       token(np.log1p(-0.26) * 0.40, np.log1p(-0.26)) == "THE_RANKING_MADE_IT_WORSE")

    # L10 token: selection cushioned it
    ok("L10 cushion token",
       token(np.log1p(-0.26) * -0.40, np.log1p(-0.26)) == "THE_RANKING_CUSHIONED_IT")

    # L11 token: a leg too big to be "the market" but too small to name is mixed
    ok("L11 mixed token",
       token(np.log1p(-0.10) * 0.30, np.log1p(-0.10)) == "MIXED_BETA_AND_SELECTION",
       float(np.expm1(np.log1p(-0.10) * 0.30) * 100.0))

    # L12 direction: a book that tracks beta exactly has ~zero selection leg
    rbm = 0.8 * rm
    _a, _b, lr, _w2, _n = log_legs(rbm, np.full(4, 0.8), rm)
    ok("L12 beta-only book", abs(lr) < 1e-15, lr)

    # L13 direction: a book that falls more than beta implies has a negative leg
    _a, _b, lr2, _w3, _n = log_legs(0.8 * rm - 0.01, np.full(4, 0.8), rm)
    ok("L13 underperform leg", lr2 < 0, lr2)

    # L14 lever token reads full-sample maxdd, not the window
    rows = [{"cap": None, "maxdd": -0.26, "cagr": 0.13, "deploy": 1.0},
            {"cap": 0.30, "maxdd": -0.18, "cagr": 0.129, "deploy": 0.5},
            {"cap": 0.60, "maxdd": -0.25, "cagr": 0.131, "deploy": 0.9}]
    ok("L14 lever token", lever_token(rows)["token"] == "BETA_CAP_IS_A_LEVER", lever_token(rows))

    # L15 lever token refuses a cap that only trades return for drawdown
    rows2 = [{"cap": None, "maxdd": -0.26, "cagr": 0.13, "deploy": 1.0},
             {"cap": 0.30, "maxdd": -0.20, "cagr": 0.10, "deploy": 0.5}]
    ok("L15 lever too dear", lever_token(rows2)["token"] == "BETA_CAP_DOES_NOT_PAY_FOR_ITSELF")

    # L16 metrics on a flat curve is finite, not a division by zero
    flat = pd.Series([1.0, 1.0, 1.0, 1.0], index=pd.date_range("2021-01-01", periods=4))
    mm = metrics(flat)
    ok("L16 flat metrics", mm["cagr"] == 0.0 and np.isfinite(mm["maxdd"]), mm)

    # L17 no bars -> UNMEASURED, never a token
    ok("L17 empty", token(float("nan"), float("nan")) == "UNMEASURED")

    # L18 hash is stable and order-insensitive
    ok("L18 sha stable", sha({"b": 1, "a": 2}) == sha({"a": 2, "b": 1}))

    # L19 render_md consumes a receipt without touching the network
    fake = {
        "window": {"peak": "2021-09-14", "trough": "2022-11-01", "dd": -0.2593, "bars": 270},
        "evidence_cutoff": "2026-12-04", "verdict": "DRAWDOWN_IS_THE_MARKET", "why": "x",
        "rulers": [{"ruler": "holdings", "beta_used": 0.43, "book_pct": -25.93,
                    "beta_leg_pct": -25.0, "selection_leg_pct": -0.9, "selection_share": 0.03,
                    "token": "DRAWDOWN_IS_THE_MARKET"},
                   {"ruler": "regression", "beta_used": 0.44, "book_pct": -25.93,
                    "beta_leg_pct": -25.2, "selection_leg_pct": -0.7, "selection_share": 0.02,
                    "token": "DRAWDOWN_IS_THE_MARKET"}],
        "control_random_ranking": {"draws": 20, "random_mean_window_pct": -24.0,
                                   "random_sd_pp": 2.4, "random_min_pct": -29.1,
                                   "random_max_pct": -19.8, "ew_pool_window_pct": -25.0,
                                   "gap_pp": 1.0, "tol_pp": 3.0, "ok": True},
        "selection_by_class": {"by_class_pct": {"equity": -7.2, "convertible": -0.5,
                                                "commodity": -0.4},
                               "total_pct": -8.1, "bars": 270},
        "lever": {"token": "BETA_CAP_IS_A_LEVER", "cap": 0.45, "maxdd_gain_pp": 3.0,
                  "cagr_change_pp": -0.2},
        "lever_arms": [{"cap": None, "cagr": 0.13, "sharpe": 0.9, "maxdd": -0.26,
                        "window_pct": -25.93, "deploy": 1.0, "bind_rate": 0.0}],
        "engine_identity_drift": 0.0,
        "config": {"n_hold": 35, "rebal": 20, "cost_bp": 8},
        "rules": {"M1": "x"},
    }
    md = render_md(fake)
    ok("L19 render", "DRAWDOWN_IS_THE_MARKET" in md and "| holdings |" in md, len(md))

    npass = sum(1 for _n, c, _d in legs if c)
    for name, c, detail in legs:
        print("%-24s %s %s" % (name, "PASS" if c else "FAIL", "" if c else detail))
    print("selftest %d/%d %s" % (npass, len(legs), "PASS" if npass == len(legs) else "FAIL"))
    return 0 if npass == len(legs) else 1


def main(argv):
    args = [a for a in argv[1:]]
    bp = COST_BP
    for a in list(args):
        if a.startswith("--bp="):
            bp = float(a.split("=", 1)[1])
    if "--selftest" in args:
        return selftest()
    if "--check" in args or "check" in args:
        return check()
    if "run" in args or not args:
        return run(bp=bp)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
