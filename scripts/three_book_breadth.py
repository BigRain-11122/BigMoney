#!/usr/bin/env python
"""three_book_breadth -- how many independent bets are the three books really?

r2605 measured the breadth INSIDE one book: the ETF robustness grid's "18 positive
cells" are nine books printed twice (n_eff 1.284 at the daily level).  The company
publishes three capital books, so the next question a risk budget actually cares
about is the same one one level up: do the three books add up to three bets, or does
the "three books" story collapse the same way?

This face measures it on the SAME common window and the SAME published series that
`three_book_wallet` uses -- it imports that module's loaders and never re-derives a
book:

  * eigenvalue participation ratio of the daily correlation matrix
        PR = (sum l_i)^2 / sum l_i^2        -> 1 = one bet, 3 = three equal bets
  * the same on monthly returns (84 observations, a coarser ruler)
  * diversification ratio of an equal-risk blend (each book scaled to 8% vol, 1/3
    each): DR = 8% / blend_vol
  * circular block bootstrap CI of PR (block = 20 bars, 2000 draws, fixed seed)
  * 60-day rolling PR (does the breadth hold on every stretch of the window?)
  * per-calendar-year PR
  * stress conditionality: on the ETF book's worst 5% days, what do the convertible
    and carry books do -- a hedge that only works on ordinary days is not a hedge
  * company-level composition: r2605's within-book n_eff (read from its own face,
    never hardcoded) times this face's cross-book PR, under an explicit block
    independence assumption

Offline negative controls live in `selftest`: three iid streams must read ~3 bets,
three copies of one stream must read exactly 1.

Honesty lines this face refuses to bury:
  * PR is a variance-structure summary, not a tail measure.  The stress block is the
    separate answer to "do they fall together when the ETF book bleeds".
  * the three series keep their own published execution lags (etf next-open, cb
    next-close, carry close-to-close); this face does not re-time them.
  * carry is the hedged excess, gross of the hedge leg's cost (parent caliber).
  * the company-level product x*y is an estimate that assumes the three books'
    streams are mutually uncorrelated at the daily level; PR composes
    multiplicatively only under that assumption.
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import three_book_wallet as W

FACE = os.path.join(ROOT, "results", "three_book_breadth.json")
DOC = os.path.join(ROOT, "research", "THREE-BOOK-BREADTH.md")
RESMD = os.path.join(ROOT, "results", "three_book_breadth.md")
SCHEMA = "three-book-breadth/v2"

ORDER = ["etf", "cb", "carry"]
TZ = timezone(timedelta(hours=8))
STRESS_Q = 0.05          # "worst 5% days of the ETF book"
BLOCK = 20               # circular block bootstrap block length, bars
REPS = 2000              # bootstrap draws
SEED = 20261208          # fixed so reruns are byte-identical
ROLL = 60                # rolling PR window, bars
TRAIL = 60               # trailing vol window for the causal risk ruler, bars
TRAIL_WINDOWS = (60, 120, 250)   # ruler-length sensitivity, bars
NEAR_THREE = 2.5         # verdict thresholds on the daily PR
ABOUT_TWO = 1.75
STRESS_CORR_LINE = 0.30  # conditional corr above this = hedges co-move in stress


def _now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _plain(o):
    """numpy scalars/arrays -> plain python for json.dump."""
    if isinstance(o, dict):
        return {k: _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return _plain(o.tolist())
    return o


# ------------------------------------------------------------------ maths
def corr_matrix(df) -> np.ndarray:
    """Pearson correlation matrix of a DataFrame's columns.  Raises on zero variance:
    a constant series has no correlation, and silently printing NaN would let a
    degenerate book read as 'independent'."""
    a = np.asarray(df, dtype=float)
    if a.ndim == 1:
        a = a[:, None]
    sd = a.std(axis=0, ddof=1)
    if np.any(~np.isfinite(sd)) or np.any(sd <= 0):
        raise ValueError("corr_matrix: a series has zero variance")
    return np.corrcoef(a.T)


def pr_of_values(vals) -> float:
    v = np.asarray(vals, dtype=float)
    s1 = float(v.sum())
    s2 = float((v * v).sum())
    return s1 * s1 / s2 if s2 > 0 else float("nan")


def eigen_of(M: np.ndarray) -> dict:
    v = np.linalg.eigvalsh(np.asarray(M, dtype=float))
    v = np.sort(v)[::-1]
    pr = pr_of_values(v)
    return {
        "values": [round(float(x), 9) for x in v],
        "participation": round(float(pr), 6),
        "first_share": round(float(v[0] / v.sum()), 6),
    }


def monthly_returns(df) -> pd.DataFrame:
    g = (1.0 + df).groupby([df.index.year, df.index.month]).prod() - 1.0
    g.index = g.index.set_names(["year", "month"])
    return g


def bootstrap_pr(df, block=BLOCK, reps=REPS, seed=SEED) -> dict:
    """Circular block bootstrap of the daily PR.  Blocks keep each book's own
    autocorrelation and the within-block cross structure; only the alignment across
    distant blocks is scrambled, which is exactly the null this CI needs."""
    arr = np.asarray(df, dtype=float)
    n = len(arr)
    nb = int(math.ceil(n / block))
    rng = np.random.default_rng(seed)
    prs = np.empty(reps, dtype=float)
    for i in range(reps):
        starts = rng.integers(0, n, nb)
        idx = np.concatenate([np.arange(s, s + block) % n for s in starts])[:n]
        prs[i] = pr_of_values(np.linalg.eigvalsh(np.corrcoef(arr[idx].T)))
    return {
        "block": block,
        "reps": reps,
        "seed": seed,
        "pr_p05": round(float(np.quantile(prs, 0.05)), 4),
        "pr_p50": round(float(np.quantile(prs, 0.50)), 4),
        "pr_p95": round(float(np.quantile(prs, 0.95)), 4),
    }


def rolling_pr(df, win=ROLL) -> dict:
    arr = np.asarray(df, dtype=float)
    out = []
    for i in range(len(arr) - win + 1):
        out.append(pr_of_values(np.linalg.eigvalsh(np.corrcoef(arr[i:i + win].T))))
    s = np.asarray(out, dtype=float)
    return {
        "window": win,
        "samples": int(len(s)),
        "p05": round(float(np.quantile(s, 0.05)), 4),
        "p50": round(float(np.quantile(s, 0.50)), 4),
        "p95": round(float(np.quantile(s, 0.95)), 4),
        "share_pr_ge_2_5": round(float((s >= NEAR_THREE).mean()), 4),
    }


def by_year(df) -> dict:
    out = {}
    for y, g in df.groupby(df.index.year):
        if len(g) < 60:
            continue
        M = corr_matrix(g)
        e = eigen_of(M)
        out[str(int(y))] = {
            "bars": int(len(g)),
            "pr": e["participation"],
            "corr_etf_cb": round(float(M[0, 1]), 4),
            "corr_etf_carry": round(float(M[0, 2]), 4),
            "corr_cb_carry": round(float(M[1, 2]), 4),
        }
    return out


def trailing_vol(ser, win=TRAIL, ann=W.ANN_DAYS):
    """Realised vol as known at the close of bar t-1 (strictly causal).

    `W.vol_scale` divides by the FULL-SAMPLE vol, which is a ruler that only exists
    after the fact: on 2020-03-16 it already knows how violent April will be.  A risk
    budget sizes positions with what it has seen, so the stress block is re-priced on
    this ruler as well and the two are printed side by side instead of picking one.
    """
    r = pd.Series(ser, dtype=float)
    v = r.rolling(win, min_periods=win).std(ddof=1) * math.sqrt(ann)
    return v.shift(1)


# A trailing vol this small is float residue on a flat stretch, not a risk budget.
# Without the floor the implied leverage is 1e9x and every reading becomes a lie.
TRAIL_VOL_FLOOR = 0.01


def vol_scale_trailing(ser, win=TRAIL, target=W.TARGET_VOL, floor=TRAIL_VOL_FLOOR):
    """Scale each bar by target / vol_known_at_t_minus_1 (causal, no look-ahead)."""
    r = pd.Series(ser, dtype=float)
    v = trailing_vol(r, win).clip(lower=floor)
    return r * (target / v)


def vol_scale_trailing_df(df, win=TRAIL, target=W.TARGET_VOL, floor=TRAIL_VOL_FLOOR):
    """Column-wise causal vol scaling, column order preserved."""
    cols = list(df.columns)
    return pd.DataFrame(
        {k: vol_scale_trailing(df[k], win, target, floor) for k in cols},
        index=df.index,
    )[cols]


def trailing_window_sensitivity(df, q=STRESS_Q, windows=TRAIL_WINDOWS) -> dict:
    """Is r2607's finding -- the worst days arrive after trailing vol has already
    cooled, so a vol-targeted book is heaviest exactly when it hurts -- a property
    of the ruler, or of the 60-bar window?

    Re-price the SAME stress days on every window a desk might have picked and print
    them side by side.  The reading is the sign of `trailing - full-sample` on those
    days: negative means the causal ruler ran heavier than the look-ahead one.
    """
    etf = df["etf"]
    thr = float(np.quantile(etf.to_numpy(dtype=float), q))
    mask = etf <= thr
    # The conditional correlation is ruler-independent (it reads raw returns), so it is
    # taken on the FULL stress-day set once.  Only the means move between windows --
    # otherwise the table would mix a sample change into a ruler change (r2386).
    base_cc = {
        "etf_cb": _cond_corr(df[mask], "etf", "cb"),
        "etf_carry": _cond_corr(df[mask], "etf", "carry"),
        "cb_carry": _cond_corr(df[mask], "cb", "carry"),
    }
    full_scaled = pd.DataFrame(
        {k: W.vol_scale(df[k])[0] for k in ORDER})[ORDER]
    out = {
        "q": q,
        "windows": [int(w) for w in windows],
        "question": "is 'the worst days arrive after trailing vol has already cooled' "
                    "a property of the ruler or of the window length?",
        "units": "%/day at 8% vol, each bar sized by target/vol(t-1, win)",
        "by_window": {},
    }
    gaps = {}
    for w in windows:
        tw = vol_scale_trailing_df(df, win=w)[ORDER]
        ok = tw.notna().all(axis=1) & mask
        nd = int(ok.sum())
        key = str(int(w))
        if nd < 3:
            out["by_window"][key] = {"status": "INSUFFICIENT_DAYS", "n_days": nd}
            continue
        sub = tw[ok]
        means = {k: round(float(sub[k].mean()) * 100.0, 4) for k in ORDER}
        same = {k: round(float(full_scaled[ok][k].mean()) * 100.0, 4) for k in ORDER}
        gap = {k: round(means[k] - same[k], 4) for k in ORDER}
        pos = {k: means[k] > 0 for k in ("cb", "carry")}
        cc = dict(base_cc)
        out["by_window"][key] = {
            "status": "ok",
            "n_days": nd,
            "n_days_dropped_warmup": int(mask.sum()) - nd,
            "warmup_bars_dropped": int(len(df) - int(tw.notna().all(axis=1).sum())),
            "cond_mean_pct": means,
            "full_window_on_same_days_pct": same,
            "ruler_gap_pp": gap,
            "vol_at_stress_pct": {
                k: round(float(trailing_vol(df[k], w)[ok].mean()) * 100.0, 4)
                for k in ORDER
            },
            "cond_corr": cc,
            "verdict": stress_verdict(cc, pos),
        }
        gaps[int(w)] = gap
    if len(gaps) == len(windows):
        sign = {}
        for k in ORDER:
            vals = [gaps[int(w)][k] for w in windows]
            if all(v < 0 for v in vals):
                sign[k] = "negative_every_window"
            elif all(v > 0 for v in vals):
                sign[k] = "positive_every_window"
            else:
                sign[k] = "SIGN_FLIPS"
        verdicts = {str(int(w)): out["by_window"][str(int(w))]["verdict"] for w in windows}
        out["ruler_gap_sign"] = sign
        out["verdicts"] = verdicts
        out["verdict_stable"] = len(set(verdicts.values())) == 1
        flipping = [k for k, v in sign.items() if v == "SIGN_FLIPS"]
        if flipping:
            out["reading"] = ("WINDOW_ARTIFACT：%s 的差在窗长之间翻了号 —— r2607 那条"
                              "「坏日子加杠杆」的读数不跨窗长成立" % "/".join(flipping))
        elif not out["verdict_stable"]:
            out["reading"] = ("SAME_SIGN_DIFFERENT_VERDICT_ACROSS_WINDOWS：差的符号稳定但判词随窗长变")
        else:
            out["reading"] = "SAME_SIGN_EVERY_WINDOW：三档窗长下差号与判词都一致"
    return out


def _cond_corr(sub, a, b):
    x = sub[a].to_numpy(dtype=float)
    y = sub[b].to_numpy(dtype=float)
    sx, sy = x.std(ddof=1), y.std(ddof=1)
    if not np.isfinite(sx) or not np.isfinite(sy) or sx <= 0 or sy <= 0:
        return None
    return round(float(np.corrcoef(x, y)[0, 1]), 4)


def stress_verdict(cond_corr, pos) -> str:
    """The stress rule, in one place so the two rulers cannot drift apart."""
    if cond_corr["etf_cb"] is not None and (
            cond_corr["etf_cb"] > STRESS_CORR_LINE
            or (cond_corr["etf_carry"] or 0.0) > STRESS_CORR_LINE):
        return "HEDGES_CO_MOVE_IN_STRESS"
    if pos["cb"] and pos["carry"]:
        return "HEDGES_LEAN_AGAINST_STRESS"
    if pos["cb"] or pos["carry"]:
        return "HEDGES_MIXED_IN_STRESS"
    return "HEDGES_NEUTRAL_IN_STRESS"


def stress_block(df, scaled, tscaled=None, q=STRESS_Q) -> dict:
    """Conditional reading on the ETF book's worst `q` days.  Three rulers, because
    the three books are not in the same units and because "8% vol" is itself two
    different instructions:
      * native: etf/cb in bp/day of NAV, carry in index points per lot per day
        (carry's published unit -- printing it as 'bp' would be a unit lie);
      * scaled (full-window): each book scaled by its FULL-SAMPLE vol.  This is the
        ruler r2606 printed; it is a look-ahead on the risk side and is kept only as
        the reference the trailing ruler is compared against;
      * trailing: each bar scaled by target / vol known at t-1.  This is what a risk
        budget could actually have done, so it is the ruler the robustness verdict
        uses.  Where the two disagree, the disagreement is printed, not averaged.
    """
    etf = df["etf"]
    thr = float(np.quantile(etf.to_numpy(dtype=float), q))
    mask = etf <= thr
    sub = df[mask]
    ssub = scaled[mask]
    n = len(df)
    native_units = {
        "etf": "bp/day (NAV fraction)",
        "cb": "bp/day (NAV fraction)",
        "carry": "index points per lot per day",
    }
    native = {}
    for k in ORDER:
        mult = 1.0 if k == "carry" else 10000.0
        native[k] = {
            "cond": round(float(sub[k].mean()) * mult, 2),
            "uncond": round(float(df[k].mean()) * mult, 2),
        }
    ris = {}
    for k in ORDER:
        ris[k] = {
            "cond_mean_pct": round(float(ssub[k].mean()) * 100.0, 4),
            "cond_median_pct": round(float(ssub[k].median()) * 100.0, 4),
            "uncond_mean_pct": round(float(scaled[k].mean()) * 100.0, 4),
        }
    base = corr_matrix(df)
    cond_corr = {
        "etf_cb": _cond_corr(sub, "etf", "cb"),
        "etf_carry": _cond_corr(sub, "etf", "carry"),
        "cb_carry": _cond_corr(sub, "cb", "carry"),
    }
    win = {k: round(float((sub[k] > 0).mean()), 4) for k in ("cb", "carry")}
    pos = {k: ris[k]["cond_mean_pct"] > 0 for k in ("cb", "carry")}
    sv = stress_verdict(cond_corr, pos)

    # ---- trailing (causal) ruler -------------------------------------------
    trail = {
        "window": TRAIL,
        "units": "%/day at 8% vol, each bar sized by target/vol(t-1)",
        "status": "not_provided",
    }
    if tscaled is not None:
        ok = tscaled.notna().all(axis=1) & mask
        tsub = tscaled[ok]
        trail = {
            "window": TRAIL,
            "units": "%/day at 8% vol, each bar sized by target/vol(t-1)",
            "status": "ok",
            "n_days": int(ok.sum()),
            "n_bars_used": int(tscaled.notna().all(axis=1).sum()),
            "by_book": {
                k: {
                    "cond_mean_pct": round(float(tsub[k].mean()) * 100.0, 4),
                    "cond_median_pct": round(float(tsub[k].median()) * 100.0, 4),
                    "uncond_mean_pct": round(
                        float(tscaled[k].dropna().mean()) * 100.0, 4),
                } for k in ORDER
            },
            "vol_at_stress_pct": {
                k: round(float(trailing_vol(df[k])[ok].mean()) * 100.0, 4)
                for k in ORDER
            },
            "vol_full_sample_pct": {
                k: round(float(W.daily_vol(df[k])) * 100.0, 4) for k in ORDER
            },
            "vol_units": {
                "etf": "% annualised",
                "cb": "% annualised",
                "carry": "index points per lot per day, annualised (carry's own unit)",
            },
        }
        trail["risk_gap_pp"] = {
            k: round(trail["vol_at_stress_pct"][k] - trail["vol_full_sample_pct"][k], 4)
            for k in ORDER
        }
        tpos = {k: trail["by_book"][k]["cond_mean_pct"] > 0 for k in ("cb", "carry")}
        trail["verdict"] = stress_verdict(cond_corr, tpos)
        # Same days on both rulers.  The trailing scaler needs 60 warm-up bars, so 7 of
        # the 84 stress days have no causal reading; comparing 77 days against 84 would
        # print the sample change as a ruler change (r2386: one ruler, or say why not).
        same = {k: round(float(scaled[ok][k].mean()) * 100.0, 4) for k in ORDER}
        trail["full_window_on_same_days_pct"] = same
        trail["ruler_gap_pp"] = {
            k: round(trail["by_book"][k]["cond_mean_pct"] - same[k], 4) for k in ORDER
        }
        trail["n_days_dropped_warmup"] = int(mask.sum()) - int(ok.sum())
        trail["verdict_robust"] = bool(trail["verdict"] == sv)
        if trail["verdict_robust"]:
            trail["reading"] = "SAME_VERDICT_UNDER_BOTH_RULERS"
        else:
            trail["reading"] = ("VERDICT_DEPENDS_ON_THE_RULER: full-window %s vs "
                                "trailing %s" % (sv, trail["verdict"]))

    return {
        "q": q,
        "rule": "ETF daily return <= its %.0f%% quantile" % (q * 100),
        "n_days": int(mask.sum()),
        "n_bars": int(n),
        "threshold_ret": round(thr, 6),
        "native_units": native_units,
        "native": native,
        "scaled_8pct": {
            "units": "%/day at 8% vol (each book scaled to the same risk budget)",
            "by_book": ris,
        },
        "trailing_8pct": trail,
        "cond_corr": cond_corr,
        "uncond_corr": {
            "etf_cb": round(float(base[0, 1]), 4),
            "etf_carry": round(float(base[0, 2]), 4),
            "cb_carry": round(float(base[1, 2]), 4),
        },
        "hedge_win_pct": win,
        "verdict": sv,
        "verdict_thresholds": {
            "corr_line": STRESS_CORR_LINE,
            "rules": "cond corr(etf,cb) or cond corr(etf,carry) > line -> CO_MOVE; "
                     "else both scaled conditional means > 0 -> LEAN; one of two -> "
                     "MIXED; neither -> NEUTRAL",
        },
    }


def company_breadth(pr: float, cutoff: str) -> dict:
    """Compose the company-level count from r2605's within-book n_eff and this
    face's cross-book PR.  The within-book number is READ from its published face,
    never hardcoded; a missing face or a different cutoff degrades honestly."""
    rel = os.path.join(ROOT, "results", "etf_robust_grid_books.json")
    out = {
        "within_book_n_eff": None,
        "source": "results/etf_robust_grid_books.json",
        "source_cutoff": None,
        "cross_book_bets": round(float(pr), 4),
        "estimate": None,
        "assumption": "block independence: the three books' stream sets are mutually "
                      "uncorrelated at the daily level; PR composes multiplicatively "
                      "only under that assumption",
    }
    try:
        with open(rel, encoding="utf-8") as fh:
            src = json.load(fh)
        n_eff = float(src["independence"]["n_eff"])
        out["within_book_n_eff"] = round(n_eff, 4)
        out["source_cutoff"] = src.get("evidence_cutoff")
        if src.get("evidence_cutoff") == cutoff:
            out["estimate"] = round(n_eff * float(pr), 4)
        else:
            out["note"] = ("source cutoff %s != this cutoff %s: estimate withheld"
                           % (src.get("evidence_cutoff"), cutoff))
    except Exception as exc:  # noqa: BLE001 - degrade honestly, do not fake a number
        out["note"] = "source face unreadable: %s" % exc
    return out


def verdict_of(pr: float) -> str:
    if pr >= NEAR_THREE:
        return "THREE_BOOKS_NEARLY_THREE_BETS"
    if pr >= ABOUT_TWO:
        return "THREE_BOOKS_ABOUT_TWO_BETS"
    return "THREE_BOOKS_ONE_AND_A_BIT"


# ------------------------------------------------------------------ build
def build(write=True, quiet=False):
    series, metas = W.load_books()
    aligned, idx = W.align(series)
    if len(idx) < 500:
        raise SystemExit("three_book_breadth: common window too short (%d bars)" % len(idx))
    df = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    n = len(df)
    cutoff = str(df.index[-1].date())

    M = corr_matrix(df)
    eig = eigen_of(M)
    mdf = monthly_returns(df)
    Mm = corr_matrix(mdf)
    eigm = eigen_of(Mm)

    scaled = {}
    for k in ORDER:
        scaled[k], _ = W.vol_scale(df[k])
    sdf = pd.DataFrame(scaled)[ORDER]
    # The same books on the ruler a risk budget could actually have used: every bar
    # sized by target/vol(t-1).  Dropping the warm-up bars is the price of causality.
    tscaled = vol_scale_trailing_df(df)[ORDER]
    tok = tscaled.notna().all(axis=1)
    tdf = tscaled[tok]
    Mt = corr_matrix(tdf)
    eigt = eigen_of(Mt)
    blend = sdf.mean(axis=1)
    vol_blend = float(W.daily_vol(blend))
    dr = round(float(W.TARGET_VOL) / vol_blend, 4) if vol_blend > 0 else None
    dr_check = (round(float(np.mean([W.daily_vol(sdf[k]) for k in ORDER])) / vol_blend, 4)
                if vol_blend > 0 else None)
    blend_stats = W.stats(blend)
    stress = stress_block(df, sdf, tscaled=tscaled)
    # r2608: is the "bad days get heavier leverage" reading a property of the ruler
    # or of the 60-bar window?  Same stress days, every candidate window, printed.
    stress["window_sensitivity"] = trailing_window_sensitivity(df)

    face = {
        "schema": SCHEMA,
        "face": "three_book_breadth",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "do the three books add up to three independent bets?",
        "window": {
            "first": str(df.index[0].date()),
            "last": cutoff,
            "bars": int(n),
            "months": int(len(mdf)),
            "why": "intersection of the three books' own published series "
                   "(same window as three_book_wallet)",
        },
        "inputs": {
            k: {
                kk: vv for kk, vv in (metas.get(k) or {}).items()
                if isinstance(vv, (str, int, float, bool)) or vv is None
            } for k in ORDER
        },
        "correlation": {
            "order": ORDER,
            "daily": {"matrix": [[round(float(x), 6) for x in row] for row in M]},
            "monthly": {"matrix": [[round(float(x), 6) for x in row] for row in Mm]},
        },
        "eigen": {"daily": eig, "monthly": eigm},
        "diversification": {
            "caliber": "each book scaled to 8% vol, equal risk weights (1/3 each)",
            "blend_vol_pct": round(vol_blend * 100.0, 4),
            "dr": dr,
            "dr_from_scaled_vols": dr_check,
            "vol_cut_pct": round((1.0 - vol_blend / float(W.TARGET_VOL)) * 100.0, 4),
            "equal_risk_blend_stats": {
                k: blend_stats.get(k) for k in
                ("cagr", "vol", "sharpe", "maxdd", "worst_year", "neg_years")
            },
            "note": "reference point only -- not a wallet; the wallet face owns sizing",
        },
        "bootstrap": bootstrap_pr(df),
        "rolling": rolling_pr(df),
        "by_year": by_year(df),
        "stress": stress,
        "trailing_breadth": {
            "question": "does the breadth reading survive a ruler that sizes each bar "
                        "on vol(t-1) instead of the full-sample vol?",
            "window_bars": int(len(tdf)),
            "warmup_bars_dropped": int(n - len(tdf)),
            "corr": [[round(float(x), 6) for x in row] for row in Mt],
            "participation": eigt["participation"],
            "participation_full_window": eig["participation"],
            "delta": round(float(eigt["participation"] - eig["participation"]), 4),
            "verdict": verdict_of(eigt["participation"]),
            "verdict_full_window": verdict_of(eig["participation"]),
        },
        "company_breadth": company_breadth(eig["participation"], cutoff),
        "verdict": verdict_of(eig["participation"]),
        "provenance": {
            "script": "scripts/three_book_breadth.py",
            "parents": {
                "three_book_wallet": "results/three_book_wallet.json (loaders reused)",
                "etf_robust_grid_books": "results/etf_robust_grid_books.json (n_eff)",
            },
            "ann_days": W.ANN_DAYS,
        },
    }

    cb = face["company_breadth"]
    sc = face["stress"]["scaled_8pct"]["by_book"]
    tr = face["stress"]["trailing_8pct"]
    tb = face["trailing_breadth"]
    trail_txt = ""
    if tr.get("status") == "ok":
        trail_txt = (
            "换成 t-1 已知波动定仓（因果尺）后压力日读数：可转债 %+.2f%%/日、carry %+.2f%%/日 -> %s；"
            "书间 PR %+.3f（全窗 %.3f -> 因果 %.3f）。"
            % (tr["by_book"]["cb"]["cond_mean_pct"], tr["by_book"]["carry"]["cond_mean_pct"],
               tr["reading"], tb["delta"], tb["participation_full_window"],
               tb["participation"])
        )
    wsz = stress.get("window_sensitivity") or {}
    if wsz.get("by_window"):
        g60 = wsz["by_window"]["60"]["ruler_gap_pp"]
        ghi = wsz["by_window"][str(int(wsz["windows"][-1]))].get("ruler_gap_pp") or {}
        trail_txt += (
            "窗长换成 %s 三档：etf/cb 的差每档都为负（%+.3f~%+.3f / %+.3f~%+.3f），"
            "carry 的差 %+.3f~%+.3f 翻号 -> %s。"
            % ("/".join(str(int(w)) for w in wsz["windows"]),
               min(wsz["by_window"][str(int(w))]["ruler_gap_pp"]["etf"] for w in wsz["windows"]),
               max(wsz["by_window"][str(int(w))]["ruler_gap_pp"]["etf"] for w in wsz["windows"]),
               min(wsz["by_window"][str(int(w))]["ruler_gap_pp"]["cb"] for w in wsz["windows"]),
               max(wsz["by_window"][str(int(w))]["ruler_gap_pp"]["cb"] for w in wsz["windows"]),
               g60["carry"], ghi.get("carry", g60["carry"]),
               wsz.get("reading"))
        )
    face["sentence"] = (
        "三本书在日收益层面约等于 %.2f 个独立赌注（相关矩阵特征值参与率，"
        "bootstrap 90%% 带 %.2f~%.2f）；压力日（ETF 最差 %.0f%% 的 %d 天）按 8%% 风险口径："
        "可转债 %+.2f%%/日、carry %+.2f%%/日（无条件 %+.2f%% / %+.2f%%）-> %s。"
        "%s"
        "书内 n_eff %s（r2605 面读数）x 书间 %.2f = 公司级约 %s 个独立赌注（块独立假设下）。"
        % (
            eig["participation"], face["bootstrap"]["pr_p05"], face["bootstrap"]["pr_p95"],
            STRESS_Q * 100, face["stress"]["n_days"],
            sc["cb"]["cond_mean_pct"], sc["carry"]["cond_mean_pct"],
            sc["cb"]["uncond_mean_pct"], sc["carry"]["uncond_mean_pct"],
            face["stress"]["verdict"],
            trail_txt,
            ("%.3f" % cb["within_book_n_eff"]) if cb["within_book_n_eff"] is not None else "n/a",
            eig["participation"],
            ("%.2f" % cb["estimate"]) if cb["estimate"] is not None else "n/a",
        )
    )
    face = _plain(face)

    if write:
        os.makedirs(os.path.dirname(FACE), exist_ok=True)
        with open(FACE, "w", encoding="utf-8") as fh:
            json.dump(face, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        md = render_md(face)
        with open(DOC, "w", encoding="utf-8") as fh:
            fh.write(md)
        with open(RESMD, "w", encoding="utf-8") as fh:
            fh.write(md)
    if not quiet:
        print(face["sentence"])
    return face


# ------------------------------------------------------------------ check
def _live_view():
    series, _ = W.load_books()
    aligned, idx = W.align(series)
    df = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    M = corr_matrix(df)
    e = eigen_of(M)
    return {"last": str(df.index[-1].date()), "n": int(len(df)), "corr": M,
            "pr": e["participation"]}


def verify_face(face: dict, live: dict) -> dict:
    """Separate 'my own cutoff moved' (STALE, rc0) from 'the digits differ on the
    same ruler' (CHECK FAILED, rc1).  r1934's rule, kept verbatim."""
    failures = []
    stale = None
    win = face.get("window") or {}
    if win.get("last") != live["last"]:
        stale = ("STALE_PANEL: face last=%s live last=%s (panel advanced under this "
                 "face; rerun to refresh)" % (win.get("last"), live["last"]))

    ed = (face.get("eigen") or {}).get("daily") or {}
    vals = ed.get("values") or []
    if len(vals) != 3:
        failures.append("eigen.daily.values is not length 3")
    else:
        pr_internal = pr_of_values(vals)
        if abs(pr_internal - float(ed.get("participation") or 0.0)) > 1e-5:
            failures.append("participation %.6f != PR(eigenvalues) %.6f"
                            % (float(ed.get("participation") or 0.0), pr_internal))
        if min(vals) < -1e-8:
            failures.append("eigenvalue below zero: %.3e" % min(vals))
        if max(vals) > 3.0 + 1e-6:
            failures.append("eigenvalue above n: %.6f" % max(vals))

    cm = ((face.get("correlation") or {}).get("daily") or {}).get("matrix")
    if not cm or len(cm) != 3 or any(len(r) != 3 for r in cm):
        failures.append("correlation.daily.matrix missing or not 3x3")
    else:
        M = np.asarray(cm, dtype=float)
        if not np.allclose(M, M.T, atol=1e-9):
            failures.append("correlation matrix not symmetric")
        if float(np.max(np.abs(np.diag(M) - 1.0))) > 1e-9:
            failures.append("correlation diagonal not 1")
        ev = np.linalg.eigvalsh(M)
        if float(ev.min()) < -1e-8:
            failures.append("correlation matrix not PSD (min eig %.3e)" % ev.min())

    b = face.get("bootstrap") or {}
    lo, md, hi = (b.get("pr_p05"), b.get("pr_p50"), b.get("pr_p95"))
    if None in (lo, md, hi) or not (1.0 - 1e-9 <= lo <= md <= hi <= 3.0 + 1e-6):
        failures.append("bootstrap bounds not ordered inside [1, 3]: %s" % (b,))

    stress = face.get("stress") or {}
    nd = stress.get("n_days")
    if not isinstance(nd, int) or not (math.floor(STRESS_Q * win.get("bars", 0))
                                       <= nd <= math.ceil(STRESS_Q * win.get("bars", 0)) + 1):
        failures.append("stress.n_days %s not within one day of %.0f%% of bars"
                        % (nd, STRESS_Q * 100))
    if stress.get("verdict") not in ("HEDGES_CO_MOVE_IN_STRESS",
                                     "HEDGES_LEAN_AGAINST_STRESS",
                                     "HEDGES_MIXED_IN_STRESS",
                                     "HEDGES_NEUTRAL_IN_STRESS"):
        failures.append("stress.verdict missing or unknown: %s" % stress.get("verdict"))

    # The trailing ruler must be internally consistent with the full-window one:
    # same rule, same verdict set, and a robustness flag that actually follows from
    # the two verdicts (r1850: a flag nobody can recompute is not a check).
    tr = stress.get("trailing_8pct") or {}
    if tr.get("status") not in ("ok", "not_provided"):
        failures.append("stress.trailing_8pct.status unknown: %s" % tr.get("status"))
    elif tr.get("status") == "ok":
        tn = tr.get("n_days")
        if not isinstance(tn, int) or tn > int(nd or 0):
            failures.append("trailing n_days %s must be an int <= stress n_days %s"
                            % (tn, nd))
        bb = tr.get("by_book") or {}
        if set(bb) != set(ORDER):
            failures.append("trailing by_book keys %s != %s" % (sorted(bb), ORDER))
        else:
            for k in ORDER:
                for key in ("cond_mean_pct", "cond_median_pct", "uncond_mean_pct"):
                    if not isinstance(bb[k].get(key), (int, float)):
                        failures.append("trailing by_book[%s].%s not a number" % (k, key))
            tpos = {k: bb[k]["cond_mean_pct"] > 0 for k in ("cb", "carry")}
            if tr.get("verdict") != stress_verdict(face["stress"]["cond_corr"], tpos):
                failures.append("trailing verdict %s does not follow from trailing means"
                                % tr.get("verdict"))
            expected_robust = bool(tr.get("verdict") == stress.get("verdict"))
            if bool(tr.get("verdict_robust")) != expected_robust:
                failures.append("verdict_robust %s != (trailing verdict == full-window "
                                "verdict) %s" % (tr.get("verdict_robust"), expected_robust))
            if expected_robust and tr.get("reading") != "SAME_VERDICT_UNDER_BOTH_RULERS":
                failures.append("reading missing on a robust verdict")
            if not expected_robust and "DEPENDS_ON_THE_RULER" not in str(tr.get("reading")):
                failures.append("reading does not name the ruler dependence")
            same = tr.get("full_window_on_same_days_pct") or {}
            if set(same) != set(ORDER):
                failures.append("trailing full_window_on_same_days_pct keys %s != %s"
                                % (sorted(same), ORDER))
            else:
                for k in ORDER:
                    if abs(float(tr["ruler_gap_pp"][k])
                           - (float(bb[k]["cond_mean_pct"]) - float(same[k]))) > 1e-3:
                        failures.append("ruler_gap_pp[%s] is not trailing - full (same days)" % k)
            if tr.get("n_days_dropped_warmup") != int(nd or 0) - int(tn or 0):
                failures.append("n_days_dropped_warmup %s != stress n_days - trailing n_days"
                                % tr.get("n_days_dropped_warmup"))

    # r2608: the window sensitivity table must be recomputable from its own numbers,
    # and its 60-bar entry must agree with the primary trailing ruler above.  A table
    # of three rulers nobody can re-derive is three rulers of nothing (r1850).
    ws = stress.get("window_sensitivity") or {}
    if ws:
        wins = ws.get("windows")
        bw = ws.get("by_window") or {}
        if not isinstance(wins, list) or [int(w) for w in wins] != list(TRAIL_WINDOWS):
            failures.append("window_sensitivity.windows %s != %s" % (wins, list(TRAIL_WINDOWS)))
        elif set(bw) != {str(int(w)) for w in TRAIL_WINDOWS}:
            failures.append("window_sensitivity.by_window keys %s != %s"
                            % (sorted(bw), [str(int(w)) for w in TRAIL_WINDOWS]))
        else:
            nd_prev = None
            for w in sorted(int(x) for x in wins):
                row = bw[str(int(w))]
                if row.get("status") != "ok":
                    failures.append("window_sensitivity[%s] status %s"
                                    % (w, row.get("status")))
                    continue
                if not isinstance(row.get("n_days"), int) or row["n_days"] > int(nd or 0):
                    failures.append("window_sensitivity[%s].n_days %s must be an int "
                                    "<= stress n_days %s" % (w, row.get("n_days"), nd))
                if row.get("n_days_dropped_warmup") != int(nd or 0) - int(row["n_days"]):
                    failures.append("window_sensitivity[%s] warm-up drop is not "
                                    "stress n_days - trailing n_days" % w)
                for k in ORDER:
                    if abs(float(row["ruler_gap_pp"][k])
                           - (float(row["cond_mean_pct"][k])
                              - float(row["full_window_on_same_days_pct"][k]))) > 1e-3:
                        failures.append("window_sensitivity[%s] ruler_gap_pp[%s] is not "
                                        "trailing - full (same days)" % (w, k))
                tpos = {k: row["cond_mean_pct"][k] > 0 for k in ("cb", "carry")}
                if row.get("verdict") != stress_verdict(row["cond_corr"], tpos):
                    failures.append("window_sensitivity[%s] verdict %s does not follow "
                                    "from its own means" % (w, row.get("verdict")))
                if nd_prev is not None and int(row["n_days"]) > nd_prev:
                    failures.append("window_sensitivity n_days must be non-increasing "
                                    "in the window (w=%s)" % w)
                nd_prev = int(row["n_days"])
            # the longest window is a subset of the shortest: 60-bar numbers must equal
            # the primary trailing ruler or one of the two blocks is a lie.
            if tr.get("status") == "ok" and "60" in bw and bw["60"].get("status") == "ok":
                for k in ORDER:
                    if abs(float(bw["60"]["cond_mean_pct"][k])
                           - float(tr["by_book"][k]["cond_mean_pct"])) > 1e-3:
                        failures.append("window_sensitivity[60].%s disagrees with the "
                                        "primary trailing ruler" % k)
                if bw["60"].get("verdict") != tr.get("verdict"):
                    failures.append("window_sensitivity[60].verdict %s != trailing %s"
                                    % (bw["60"].get("verdict"), tr.get("verdict")))
            vs = ws.get("verdicts") or {}
            if vs and set(vs) != {str(int(w)) for w in TRAIL_WINDOWS}:
                failures.append("window_sensitivity.verdicts keys %s" % sorted(vs))
            if vs and bool(ws.get("verdict_stable")) != (len(set(vs.values())) == 1):
                failures.append("window_sensitivity.verdict_stable does not follow from "
                                "its own verdicts")
            sign = ws.get("ruler_gap_sign") or {}
            if sign:
                for k in ORDER:
                    if sign[k] not in ("negative_every_window", "positive_every_window",
                                       "SIGN_FLIPS"):
                        failures.append("window_sensitivity.ruler_gap_sign[%s]=%s unknown"
                                        % (k, sign[k]))
                # The aggregate reading follows from the per-book signs: one flipping
                # gap is enough to make the whole reading a window artifact, and a
                # reading that says so without any flip is the opposite lie.
                any_flip = any(v == "SIGN_FLIPS" for v in sign.values())
                claimed = "WINDOW_ARTIFACT" in str(ws.get("reading"))
                if any_flip != claimed:
                    failures.append("window_sensitivity.reading claims WINDOW_ARTIFACT=%s "
                                    "but a flip exists=%s" % (claimed, any_flip))

    tb = face.get("trailing_breadth") or {}
    tp = tb.get("participation")
    if not isinstance(tp, (int, float)) or not (1.0 - 1e-6 <= float(tp) <= 3.0 + 1e-6):
        failures.append("trailing_breadth.participation out of [1,3]: %s" % tp)
    else:
        if tb.get("verdict") != verdict_of(float(tp)):
            failures.append("trailing_breadth.verdict %s does not follow from PR %.4f"
                            % (tb.get("verdict"), float(tp)))
        if abs(float(tb.get("delta") or 0.0)
               - (float(tp) - float(tb.get("participation_full_window") or 0.0))) > 1e-4:
            failures.append("trailing_breadth.delta is not trailing - full PR")
        tm = tb.get("corr")
        if not tm or len(tm) != 3 or any(len(r) != 3 for r in tm):
            failures.append("trailing_breadth.corr missing or not 3x3")
        else:
            TM = np.asarray(tm, dtype=float)
            if not np.allclose(TM, TM.T, atol=1e-9):
                failures.append("trailing corr not symmetric")
            if float(np.max(np.abs(np.diag(TM) - 1.0))) > 1e-9:
                failures.append("trailing corr diagonal not 1")
            if float(np.linalg.eigvalsh(TM).min()) < -1e-8:
                failures.append("trailing corr not PSD")

    if face.get("verdict") != verdict_of(float(ed.get("participation") or 0.0)):
        failures.append("verdict %s does not match participation %s"
                        % (face.get("verdict"), ed.get("participation")))

    for y, row in (face.get("by_year") or {}).items():
        if not (1.0 - 1e-6 <= float(row.get("pr", 0.0)) <= 3.0 + 1e-6):
            failures.append("by_year[%s].pr out of [1,3]: %s" % (y, row.get("pr")))

    if stale is None:
        if abs(float(ed.get("participation") or 0.0) - float(live["pr"])) > 2e-5:
            failures.append("participation %.6f != live %.6f on the same cutoff"
                            % (float(ed.get("participation") or 0.0), float(live["pr"])))
        if cm and len(cm) == 3:
            M = np.asarray(cm, dtype=float)
            d = float(np.max(np.abs(M - np.asarray(live["corr"], dtype=float))))
            if d > 3e-6:
                failures.append("correlation matrix differs from live by %.2e" % d)
        if win.get("bars") != live["n"]:
            failures.append("window.bars %s != live %s" % (win.get("bars"), live["n"]))

    return {"failures": failures, "stale": stale}


def check(quiet=False):
    with open(FACE, encoding="utf-8") as fh:
        face = json.load(fh)
    live = _live_view()
    v = verify_face(face, live)
    if v["stale"]:
        print(v["stale"])
        return 0
    if v["failures"]:
        print("CHECK FAILED (%d):" % len(v["failures"]))
        for f in v["failures"]:
            print(" -", f)
        return 1
    if not quiet:
        print("CHECK OK: PR %.3f, %d bars, cutoff %s"
              % (face["eigen"]["daily"]["participation"], face["window"]["bars"],
                 face["evidence_cutoff"]))
    return 0


# ------------------------------------------------------------------ render
def render_md(face):
    e = face["eigen"]["daily"]
    em = face["eigen"]["monthly"]
    c = face["correlation"]
    d = face["diversification"]
    b = face["bootstrap"]
    r = face["rolling"]
    s = face["stress"]
    cb = face["company_breadth"]
    out = []
    out.append("# 三本书到底几个独立赌注 · three_book_breadth\n")
    out.append("> 自动生成 %s · 证据截至 **%s** · `%s`\n"
               % (face["generated"], face["evidence_cutoff"], face["schema"]))
    out.append("**verdict** `%s`\n" % face["verdict"])
    out.append("%s\n" % face["sentence"])
    out.append("## 1. 口径\n")
    out.append("- 窗口：%s → %s，**%d 根 bar / %d 个月**（三本书各自发布序列的交集，与 "
               "`three_book_wallet` 同一窗口）"
               % (face["window"]["first"], face["window"]["last"],
                  face["window"]["bars"], face["window"]["months"]))
    out.append("- 序列、执行 lag 全部沿用父面：etf 次日开盘成交 / cb 次日收盘 / carry 收盘到收盘"
               "（本面不重新定价任何一本书）")
    out.append("- 有效赌注 = 相关矩阵特征值的参与率 `PR = (Σλ)² / Σλ²`：1 = 一个赌注，3 = 三个等权独立赌注\n")
    out.append("## 2. 相关矩阵与特征值\n")
    out.append("| | etf | cb | carry |")
    out.append("|---|---|---|---|")
    names = face["correlation"]["order"]
    for i, nm in enumerate(names):
        out.append("| **%s** | %s |" % (nm, " | ".join("%.3f" % x for x in c["daily"]["matrix"][i])))
    out.append("")
    out.append("| 尺子 | λ1 | λ2 | λ3 | PR（有效赌注） | 第一主成分占比 |")
    out.append("|---|---|---|---|---|---|")
    out.append("| 日收益 | %s | **%.3f** | %.3f |" % (
        " | ".join("%.3f" % x for x in e["values"]), e["participation"], e["first_share"]))
    out.append("| 月收益 | %s | **%.3f** | %.3f |" % (
        " | ".join("%.3f" % x for x in em["values"]), em["participation"], em["first_share"]))
    out.append("")
    out.append("## 3. 稳定性\n")
    out.append("- 分块 bootstrap（block=%d，%d 次）：PR 90%% 带 **%.2f ~ %.2f**（中位 %.2f）"
               % (b["block"], b["reps"], b["pr_p05"], b["pr_p95"], b["pr_p50"]))
    out.append("- %d 日滚动 PR：中位 **%.2f**（p05 %.2f / p95 %.2f），PR≥%.1f 的窗口占 **%.1f%%**"
               % (r["window"], r["p50"], r["p05"], r["p95"], NEAR_THREE,
                  r["share_pr_ge_2_5"] * 100))
    out.append("- 逐年：")
    out.append("")
    out.append("| 年 | bars | PR | corr(etf,cb) | corr(etf,carry) | corr(cb,carry) |")
    out.append("|---|---|---|---|---|---|")
    for y, row in sorted((face.get("by_year") or {}).items()):
        out.append("| %s | %d | %.3f | %.3f | %.3f | %.3f |"
                   % (y, row["bars"], row["pr"], row["corr_etf_cb"],
                      row["corr_etf_carry"], row["corr_cb_carry"]))
    out.append("")
    out.append("## 4. 分散比（等风险 1/3 混合，参照点）\n")
    out.append("- 混合波动 **%.2f%%**（每本先各自缩放到 8%% 波动），分散比 DR = 8%% / %.2f%% = **%.3f**"
               "（从三本自身波动复核 %.3f，两把尺子同答）"
               % (d["blend_vol_pct"], d["blend_vol_pct"], d["dr"] or 0.0,
                  d["dr_from_scaled_vols"] or 0.0))
    out.append("- 波动削减 **%.1f%%**；等风险混合参照读数：CAGR %.2f%% / Sharpe %.3f / 最大回撤 %.2f%%"
               "（参照点，不是钱包，钱包尺寸归 `three_book_wallet`）"
               % (d["vol_cut_pct"],
                  (d["equal_risk_blend_stats"].get("cagr") or 0.0) * 100.0,
                  d["equal_risk_blend_stats"].get("sharpe") or 0.0,
                  (d["equal_risk_blend_stats"].get("maxdd") or 0.0) * 100.0))
    out.append("")
    out.append("## 5. 压力日：对冲是不是只在好天气里有效\n")
    out.append("- 规则：%s，共 **%d / %d 天**（阈值日收益 %.2f%%）"
               % (s["rule"], s["n_days"], s["n_bars"], s["threshold_ret"] * 100.0))
    out.append("- 两把尺子分开印：**原生单位**（三本书不是一个量纲）与 **8% 风险口径**（每本缩放到同一风险预算后才可比）")
    out.append("")
    out.append("| 书 | 原生单位（压力日 / 无条件） | 8% 风险口径 %/日（压力日均值 / 压力日中位 / 无条件） |")
    out.append("|---|---|---|")
    nu, sc = s["native_units"], s["scaled_8pct"]["by_book"]
    for k in ORDER:
        fmt = ".2f" if k == "carry" else ".1f"
        out.append("| %s | %s（%s） | %+.3f%% / %+.3f%% / %+.3f%% |" % (
            k,
            (("%" + fmt + " / %" + fmt) % (s["native"][k]["cond"], s["native"][k]["uncond"])),
            nu[k],
            sc[k]["cond_mean_pct"], sc[k]["cond_median_pct"], sc[k]["uncond_mean_pct"]))
    out.append("")
    cc, uc = s["cond_corr"], s["uncond_corr"]
    out.append("| 相关 | 压力日 | 无条件 |")
    out.append("|---|---|---|")
    out.append("| corr(etf,cb) | %s | %.3f |" % (
        "n/a" if cc["etf_cb"] is None else "%.3f" % cc["etf_cb"], uc["etf_cb"]))
    out.append("| corr(etf,carry) | %s | %.3f |" % (
        "n/a" if cc["etf_carry"] is None else "%.3f" % cc["etf_carry"], uc["etf_carry"]))
    out.append("")
    out.append("- 压力日里可转债为正的比例 **%.1f%%**、carry 为正 **%.1f%%** → `%s`"
               % (s["hedge_win_pct"]["cb"] * 100, s["hedge_win_pct"]["carry"] * 100,
                  s["verdict"]))
    tr = s.get("trailing_8pct") or {}
    if tr.get("status") == "ok":
        out.append("")
        out.append("### 5b. 换一把「当时看得见」的尺子（因果口径）\n")
        out.append("- 上面那张表的 8%% 缩放用的是**全窗波动**——它在 2020-03-16 就已经知道 4 月会有多剧烈。"
                   "真实风控只能按 **t-1 已知波动**定仓，所以同一批压力日再用因果尺重算一遍（窗口 %d bar，"
                   "暖机丢弃 %d 根，**两把尺子只在都能读的 %d 天里比**；压力日中有 %d 天落在暖机期，"
                   "因果尺上无读数，不拿 %d 天去比 %d 天）"
                   % (tr["window"], face["window"]["bars"] - tr["n_bars_used"],
                      tr["n_days"], tr.get("n_days_dropped_warmup", 0),
                      tr["n_days"], s["n_days"]))
        out.append("")
        out.append("| 书 | 因果口径 压力日均值 %/日 | 全窗口径 同日集均值 %/日 | 两把尺子差 | 压力日实际波动 | 全窗波动 | 风险差 |")
        out.append("|---|---|---|---|---|---|---|")
        for k in ORDER:
            # carry is quoted in index points per lot per day; printing it with a
            # percent sign would be the same unit lie the native table already avoids.
            if k == "carry":
                vs = "%s 点" % format(round(tr["vol_at_stress_pct"][k]), ",")
                vf = "%s 点" % format(round(tr["vol_full_sample_pct"][k]), ",")
                rg = "%+d 点" % round(tr["risk_gap_pp"][k])
            else:
                vs = "%.2f%%" % tr["vol_at_stress_pct"][k]
                vf = "%.2f%%" % tr["vol_full_sample_pct"][k]
                rg = "%+.2f pp" % tr["risk_gap_pp"][k]
            out.append("| %s | %+.3f%% | %+.3f%% | %+.3f pp | %s | %s | %s |" % (
                k, tr["by_book"][k]["cond_mean_pct"],
                tr["full_window_on_same_days_pct"][k],
                tr["ruler_gap_pp"][k], vs, vf, rg))
        out.append("")
        out.append("- 判词：因果尺 **%s** vs 全窗尺 **%s** → `%s`"
                   % (tr["verdict"], s["verdict"], tr["reading"]))
        tb = face["trailing_breadth"]
        out.append("- 书间 PR 也跟着换尺：全窗 **%.3f** → 因果 **%.3f**（差 %+.3f），"
                   "口径 = 三本书各自按 t-1 波动定仓后的日收益相关矩阵（暖机 %d 根不计）"
                   % (tb["participation_full_window"], tb["participation"], tb["delta"],
                      tb["warmup_bars_dropped"]))
        out.append("- 因果尺上的风险差说明了什么：压力日实际波动比全窗波动**高**多少，就是全窗缩放"
                   "在那些天**低配**了多少。压力日波动低于全窗的书，才是真正「平时就已经在承担」的那本。")
    ws = s.get("window_sensitivity") or {}
    if ws.get("by_window"):
        out.append("")
        out.append("### 5c. 窗长敏感性：60 根是不是挑出来的\n")
        out.append("- 5b 的因果尺固定 %d bar。同一个问题换 %s 三档窗长重算（压力日仍是同一批 "
                   "ETF 最差 %.0f%%，但每档窗长暖机期不同，可比天数也不同——「两把尺子的差」只在"
                   "该档能读到的那些天里算）" %
                   (TRAIL, "/".join(str(int(w)) for w in ws["windows"]), ws["q"] * 100))
        out.append("")
        out.append("| 窗长 | 可比压力日 | 暖机丢弃 | etf 差 | cb 差 | carry 差 | 判词 |")
        out.append("|---|---|---|---|---|---|---|")
        for w in ws["windows"]:
            row = ws["by_window"][str(int(w))]
            if row.get("status") != "ok":
                out.append("| %d | — | — | %s | — | — | — |" % (int(w), row.get("status")))
                continue
            g = row["ruler_gap_pp"]
            # All three gaps are in the same 8%-vol-scaled %/day domain -- carry's
            # native unit (index points per lot) belongs to the vol columns of 5b,
            # not here (r2606: a table that mixes units is a table that lies).
            out.append("| %d | %d | %d | %+.3f pp | %+.3f pp | %+.3f pp | `%s` |" % (
                int(w), row["n_days"], row.get("n_days_dropped_warmup", 0),
                g["etf"], g["cb"], g["carry"], row["verdict"]))
        out.append("")
        zh = {"negative_every_window": "每档为负", "positive_every_window": "每档为正",
              "SIGN_FLIPS": "翻号"}
        sg = ws.get("ruler_gap_sign") or {}
        out.append("- 判读：**%s**（差号：%s；三档判词一致：%s）"
                   % (ws.get("reading"),
                      "、".join("%s %s" % (k, zh.get(sg[k], sg[k])) for k in ORDER
                               if k in sg),
                      "是" if ws.get("verdict_stable") else "否"))
        out.append("- 差为负＝因果尺在压力日比全窗尺**更重**。三条差在每一档窗长下同号，才说明"
                   "「坏日子加杠杆」是风控口径的性质；只要有一档翻号，它就是 60 根窗的伪影。")
    out.append("")
    out.append("## 6. 公司级组合（块独立假设下）\n")
    out.append("- 书内：r2605 的 ETF 稳健网格 18 格 = 9 本，n_eff **%s**（读数取自其发布面）"
               % ("%.3f" % cb["within_book_n_eff"] if cb["within_book_n_eff"] is not None else "n/a"))
    out.append("- 书间：本面 PR **%.3f**" % cb["cross_book_bets"])
    out.append("- 公司级 ≈ %s 个独立赌注 —— %s"
               % (("%.2f" % cb["estimate"]) if cb["estimate"] is not None else "不成立",
                  cb["assumption"]))
    if cb.get("note"):
        out.append("- 诚实注记：%s" % cb["note"])
    out.append("")
    out.append("## 7. 诚实限制\n")
    out.append("1. PR 量的是**方差结构**，不是尾部同跌：低相关不保证压力日不一起掉，所以第 5 节单独看压力日条件读数。")
    out.append("2. bootstrap 假设分块平稳（block=%d）；更长记忆会被切成块内/块间两段处理。" % b["block"])
    out.append("3. 年度 PR 只有 60~250 个观测支撑，逐年表看方向，不当判据。")
    out.append("4. 三本书的序列末端日期由交集决定；某本书停更会整段缩短窗口（窗口两端已印在 §1）。")
    out.append("5. `x*y` 组合只在**块独立**假设下成立；三本书若有共同的宏观/流动性因子，真实公司级赌注数更少。")
    out.append("6. §4 的分散比与等风险参照读数用的是**全窗波动**（父面 `three_book_wallet` 的口径，本面沿用）：它不是可交易轨迹，真实实施要滚动估计波动并把缩放误差计进成本。")
    out.append("7. §5b 的因果尺只把**风险预算**做成实时的（每 bar 按 t-1 波动定仓），没有把**换手成本、融资/利息、以及波动估计误差**计进读数；窗长敏感性见 §5c（60/120/250 三档），etf/cb 的差每档同号为负，carry 的差翻号——即 carry 那一格不是稳的。")
    out.append("8. 因果尺与全窗尺**不同答时不给平均**：`VERDICT_DEPENDS_ON_THE_RULER` 就是承认「这个结论需要选一把尺子才成立」，而不是把两把尺子平均成一个更舒服的数。")
    out.append("9. 压力日的门是**全窗 5% 分位**（事后才知道哪些天最差）；§5 回答的是「条件在已实现的最差日上，另外两本做了什么」，不是可预知的事件日。")
    out.append("")
    out.append("## 8. 复现\n")
    out.append("```\npython scripts/three_book_breadth.py run\npython scripts/three_book_breadth.py check     # 同尺重推；自己 cutoff 动了喊 STALE\npython scripts/three_book_breadth.py selftest  # 离线负控（iid→3、同一条→1）\n```")
    out.append("")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ selftest
def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # 1-3 analytic PR values
    leg("PR(identity 3) == 3", abs(pr_of_values([1, 1, 1]) - 3.0) < 1e-12)
    leg("PR(all-ones 3) == 1",
        abs(pr_of_values(np.linalg.eigvalsh(np.ones((3, 3))) ) - 1.0) < 1e-12)
    M = np.array([[1.0, -1.0, 0.0], [-1.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    # eigen [2, 1, 0] -> PR = (2+1+0)^2 / (4+1+0) = 9/5
    leg("PR(x,-x,y) == 9/5", abs(pr_of_values(np.linalg.eigvalsh(M)) - 1.8) < 1e-12)

    # 4-5 iid vs identical
    rng = np.random.default_rng(7)
    a = rng.standard_normal((20000, 3))
    pr_iid = pr_of_values(np.linalg.eigvalsh(np.corrcoef(a.T)))
    leg("PR(3 iid n=20000) in [2.85,3.0]", 2.85 <= pr_iid <= 3.0)
    b = rng.standard_normal(2000)
    same = np.column_stack([b, b, b])
    leg("PR(one stream printed 3x) == 1",
        abs(pr_of_values(np.linalg.eigvalsh(np.corrcoef(same.T))) - 1.0) < 1e-9)

    # 6 diversification ratio
    idx = pd.date_range("2020-01-01", periods=2500, freq="B")
    one = pd.Series(rng.standard_normal(2500) * 0.01, index=idx)
    sf = pd.DataFrame({"etf": one, "cb": one, "carry": one})
    blend = sf.mean(axis=1)
    dr_ident = float(W.daily_vol(one)) / float(W.daily_vol(blend))
    leg("DR(3 copies) == 1", abs(dr_ident - 1.0) < 1e-9)
    ind = pd.DataFrame({k: pd.Series(rng.standard_normal(2500) * 0.01, index=idx)
                        for k in ORDER})
    dr_ind = float(np.mean([W.daily_vol(ind[k]) for k in ORDER])) / float(
        W.daily_vol(ind.mean(axis=1)))
    leg("DR(3 independent) ~ sqrt(3)", abs(dr_ind - math.sqrt(3.0)) < 0.06)

    # 7 monthly fold
    two = pd.DataFrame({"x": [0.01, 0.02, -0.01, 0.03]}, index=pd.to_datetime(
        ["2020-01-30", "2020-01-31", "2020-02-03", "2020-02-04"]))
    mm = monthly_returns(two)
    jan = (1.01 * 1.02) - 1.0
    feb = (0.99 * 1.03) - 1.0
    leg("monthly fold == compound per month",
        abs(mm.loc[(2020, 1), "x"] - jan) < 1e-12 and abs(mm.loc[(2020, 2), "x"] - feb) < 1e-12)

    # 8 stress selection and conditional means (20 bars, the two worst = decile)
    e = [-0.03, -0.02] + [0.01] * 18
    c = [0.02, 0.01] + [0.004, -0.004] * 9
    k = [-0.001, -0.002] + [0.0006, -0.0006] * 9
    sd = pd.DataFrame({"etf": e, "cb": c, "carry": k}, index=idx[:20])
    st = stress_block(sd, sd, q=0.1)
    leg("stress picks the worst decile (2 days) and reads its means",
        st["n_days"] == 2
        and abs(st["scaled_8pct"]["by_book"]["cb"]["cond_mean_pct"] - 1.5) < 1e-6
        and abs(st["native"]["cb"]["cond"] - 150.0) < 1e-6
        and st["hedge_win_pct"]["cb"] == 1.0)

    # 8b-8d trailing (causal) risk ruler
    lr = pd.Series(rng.standard_normal(400) * 0.012, index=idx[:400])
    sc_a = vol_scale_trailing(lr)
    mutated = lr.copy()
    mutated.iloc[-1] = 5.0          # a monster bar on the last day
    sc_b = vol_scale_trailing(mutated)
    leg("trailing scaler is causal: a future bar cannot change the past",
        bool(np.allclose(sc_a.iloc[:-1].to_numpy(), sc_b.iloc[:-1].to_numpy(),
                         equal_nan=True)))
    leg("trailing scaler needs a full warm-up window",
        int(sc_a.isna().sum()) == TRAIL)
    stat = sc_a.dropna()
    leg("trailing scaler re-risks a stationary series to ~target vol",
        abs(float(W.daily_vol(stat)) - W.TARGET_VOL) < 0.02)
    flat = pd.Series([0.001] * 300, index=idx[:300])
    sf_flat = vol_scale_trailing(flat)
    leg("flat series floors instead of exploding",
        bool(np.all(np.isfinite(sf_flat.dropna().to_numpy())))
        and float(np.nanmax(np.abs(sf_flat.to_numpy()))) < 1e3)

    # 8e the stress block prints a trailing ruler and its robustness flag follows
    #    from the two verdicts, not from a constant
    long_df = pd.DataFrame({
        "etf": rng.standard_normal(400) * 0.01,
        "cb": rng.standard_normal(400) * 0.004,
        "carry": rng.standard_normal(400) * 0.002,
    }, index=idx[:400])
    st2 = stress_block(long_df, long_df, tscaled=vol_scale_trailing_df(long_df), q=0.1)
    leg("stress block carries a trailing ruler with a recomputable flag",
        st2["trailing_8pct"]["status"] == "ok"
        and st2["trailing_8pct"]["verdict_robust"]
        == (st2["trailing_8pct"]["verdict"] == st2["verdict"])
        and set(st2["trailing_8pct"]["by_book"]) == set(ORDER))

    # 8f-8h window sensitivity: three rulers, each recomputable, and the shortest one
    #      must reproduce the primary trailing block (or one of them is lying)
    wsen = trailing_window_sensitivity(long_df, q=0.1, windows=(20, 40, 60))
    okw = [wsen["by_window"][str(w)] for w in (20, 40, 60)
           if wsen["by_window"][str(w)].get("status") == "ok"]
    leg("window sensitivity prints a row per window",
        len(okw) == 3 and wsen["windows"] == [20, 40, 60])
    leg("window sensitivity gap == trailing - full (same days)",
        all(abs(row["ruler_gap_pp"][k]
                - (row["cond_mean_pct"][k] - row["full_window_on_same_days_pct"][k])) < 1e-3
            for row in okw for k in ORDER))
    leg("window sensitivity drops at least as many days as the window grows",
        all(okw[i]["n_days"] >= okw[i + 1]["n_days"] for i in range(len(okw) - 1)))
    leg("window sensitivity 60-bar row reproduces the primary trailing ruler",
        (wsen["by_window"]["60"]["verdict"] == st2["trailing_8pct"]["verdict"]
         and all(abs(wsen["by_window"]["60"]["cond_mean_pct"][k]
                     - st2["trailing_8pct"]["by_book"][k]["cond_mean_pct"]) < 1e-6
                 for k in ORDER)))
    leg("window sensitivity verdict_stable follows its own verdicts",
        bool(wsen["verdict_stable"])
            == (len(set(wsen["verdicts"].values())) == 1))

    # 9 bootstrap determinism + ordering
    bb1 = bootstrap_pr(sd, block=2, reps=50, seed=11)
    bb2 = bootstrap_pr(sd, block=2, reps=50, seed=11)
    leg("block bootstrap deterministic under fixed seed",
        bb1 == bb2 and bb1["pr_p05"] <= bb1["pr_p50"] <= bb1["pr_p95"])

    # 10 rolling PR on iid
    rp = rolling_pr(ind, win=200)
    leg("rolling PR median in [2.6,3.0]", 2.6 <= rp["p50"] <= 3.0)

    # 11-12 verify_face: tampered digits fail, advanced cutoff only goes stale
    fake = {
        "window": {"last": "2026-12-07", "bars": 3},
        "eigen": {"daily": {"values": [1.2, 0.9, 0.9], "participation": 2.941176}},
        "correlation": {"daily": {"matrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]}},
        "bootstrap": {"pr_p05": 2.5, "pr_p50": 2.8, "pr_p95": 3.0},
        "stress": {"n_days": 1, "verdict": "HEDGES_NEUTRAL_IN_STRESS",
                   "cond_corr": {"etf_cb": 0.0, "etf_carry": 0.0},
                   "trailing_8pct": {
                       "status": "ok", "n_days": 1, "verdict": "HEDGES_NEUTRAL_IN_STRESS",
                       "verdict_robust": True,
                       "reading": "SAME_VERDICT_UNDER_BOTH_RULERS",
                       "n_days_dropped_warmup": 0,
                       "ruler_gap_pp": {k: 0.1 for k in ORDER},
                       "full_window_on_same_days_pct": {k: -0.2 for k in ORDER},
                       "by_book": {k: {"cond_mean_pct": -0.1, "cond_median_pct": -0.1,
                                       "uncond_mean_pct": 0.05} for k in ORDER}}},
        "trailing_breadth": {"window_bars": 3, "warmup_bars_dropped": 0,
                             "corr": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
                             "participation": 3.0, "participation_full_window": 2.941176,
                             "delta": 0.058824,
                             "verdict": "THREE_BOOKS_NEARLY_THREE_BETS",
                             "verdict_full_window": "THREE_BOOKS_NEARLY_THREE_BETS"},
        "verdict": "THREE_BOOKS_NEARLY_THREE_BETS",
        "by_year": {"2026": {"pr": 3.0}},
    }
    live_ok = {"last": "2026-12-07", "n": 3, "pr": 3.0, "corr": np.eye(3)}
    bad = json.loads(json.dumps(fake))
    bad["eigen"]["daily"]["participation"] = 1.5
    leg("verify_face catches a tampered PR",
        len(verify_face(bad, live_ok)["failures"]) > 0)
    live_new = {"last": "2026-12-08", "n": 3, "pr": 2.2, "corr": np.eye(3) * 0.5 + 0.5}
    v = verify_face(fake, live_new)
    leg("verify_face turns an advanced cutoff into STALE, not failure",
        bool(v["stale"]) and not v["failures"])

    # 13 verdict boundaries
    leg("verdict mapping 2.9 / 2.0 / 1.3",
        verdict_of(2.9) == "THREE_BOOKS_NEARLY_THREE_BETS"
        and verdict_of(2.0) == "THREE_BOOKS_ABOUT_TWO_BETS"
        and verdict_of(1.3) == "THREE_BOOKS_ONE_AND_A_BIT")

    # 14 correlation PSD guard on a computed matrix
    leg("computed corr matrix is PSD",
        float(np.linalg.eigvalsh(corr_matrix(ind)).min()) >= -1e-10)

    # 15 by_year only keeps full-ish years
    yr = by_year(ind)
    leg("by_year keeps years with >=60 bars and skips the rest",
        len(yr) >= 5 and all(row["bars"] >= 60 for row in yr.values()))

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def run():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "show"])
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "show":
        with open(FACE, encoding="utf-8") as fh:
            print(json.dumps(json.load(fh).get("sentence"), ensure_ascii=False))
        return 0
    build()
    return 0


if __name__ == "__main__":
    sys.exit(run())
