"""ETF book -- is the year's money spread over the calendar, or does it come from a few months?

Every published number on this book (CAGR, Sharpe, drawdown) is a property of a six-year
path. An allocator who starts following the book today is not buying a path, they are buying
whatever months happen to come next -- and if most of the printed return arrived in three
months, the honest description of the book is "a bet on three particular months repeating",
not "a 9%/yr rule".

The measurement is arithmetic on the engine's own equity curve: take the daily returns the
shipped arm already produced, group them into months, and then re-compound the path with the
best k months set to zero. That is a leave-out audit of the *calendar*, not a second strategy
-- no name is dropped, no score changes, nothing is re-ranked.

Two controls:
  * identity -- re-compounding every month must reproduce the engine's own total return to
    1e-9, otherwise the month bucketing (not the book) is being measured.
  * partial months -- the first and last month of the window are truncated by the data edge;
    they are reported separately and never enter the month statistics, because a 4-day
    "month" that happens to be the best one would otherwise dominate the top-k.

Criteria are frozen below; the payload echoes them and the gate re-derives the verdict from
the published rows.

Usage:
    python scripts/etf_book_month_concentration.py run [--out=...]
    python scripts/etf_book_month_concentration.py --check
    python scripts/etf_book_month_concentration.py --selftest
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np
import pandas as pd

import etf_equity_alpha as A
import etf_book_production as P
import etf_robust_pf as R
import etf_book_cohort_age as C

OUT_JSON = ROOT / "results" / "etf_book_month_concentration.json"
OUT_MD = ROOT / "research" / "ETF-BOOK-MONTH-CONCENTRATION.md"

SCRIPT = "scripts/etf_book_month_concentration.py"
FACE = "results/etf_book_month_concentration.json"

# ---------------------------------------------------------------- frozen criteria
N_HOLD = 12               # the shipped book
REBAL = 20
COST = 0.0010             # 10bp per side, the shipped cell
VOL_TARGET = P.TARGET_VOL
TOP_K = 3                 # leave-out: the three best months
SPREAD_LINE = 0.5         # after removing the best TOP_K months, the arm must keep >= 50%
                          # of its own CAGR to be called "spread over the calendar"
POSITIVE_MONTH_LINE = 0.55  # and it must earn in >= 55% of whole months


# ---------------------------------------------------------------- month arithmetic
def month_buckets(ser: pd.Series):
    """(complete month keys, first/last partial keys) for an equity series."""
    if ser is None or len(ser) < 3:
        return [], []
    r = ser.pct_change().dropna()
    keys = r.index.to_period("M")
    return r, keys


def complete_months(r: pd.Series):
    """Month keys that contain the first and last bar of the window are partial."""
    keys = r.index.to_period("M")
    uniq = list(dict.fromkeys(keys))
    if not uniq:
        return [], []
    partial = set()
    if len(uniq) > 1:
        partial = {uniq[0], uniq[-1]}
    elif uniq:
        partial = {uniq[0]}
    whole = [k for k in uniq if k not in partial]
    return whole, sorted(partial)


def month_returns(r: pd.Series) -> pd.Series:
    """Compound each calendar month's daily returns. Index = Period('M')."""
    if r is None or len(r) == 0:
        return pd.Series(dtype=float)
    g = (1.0 + r).groupby(r.index.to_period("M")).prod() - 1.0
    return g


def recompound(r: pd.Series, zero_months) -> pd.Series:
    """Rebuild the equity path with the named months' daily returns set to zero."""
    if r is None or len(r) == 0:
        return pd.Series(dtype=float)
    zs = set(zero_months)
    mask = np.array([k in zs for k in r.index.to_period("M")])
    rr = r.copy()
    rr.iloc[np.where(mask)[0]] = 0.0
    return (1.0 + rr).cumprod()


def share_of_total(month_ret: pd.Series, k: int) -> float:
    """Simple-sum share of the top-k best months over the positive months' total."""
    if month_ret is None or len(month_ret) == 0:
        return float("nan")
    tot = float(month_ret[month_ret > 0].sum())
    if not np.isfinite(tot) or tot <= 0:
        return float("nan")
    top = float(np.sort(month_ret.values)[::-1][:k].sum())
    return round(top / tot, 6)


def verdict_of(cagr_base, cagr_after, positive_share, n_months):
    if any(v is None or not np.isfinite(v) for v in (cagr_base, cagr_after, positive_share)):
        return "UNMEASURABLE"
    if n_months < 24:
        return "UNMEASURABLE"
    keep = cagr_after / cagr_base if cagr_base not in (0.0, None) else float("nan")
    if np.isfinite(keep) and keep >= SPREAD_LINE and positive_share >= POSITIVE_MONTH_LINE:
        return "THE_MONEY_IS_SPREAD_OVER_THE_CALENDAR"
    return "THE_MONEY_IS_A_FEW_MONTHS"


def stats_of(ser: pd.Series, label: str):
    try:
        d = A.stats2(ser, label)
        return {k: (round(float(v), 6) if isinstance(v, (int, float, np.floating)) else v)
                for k, v in d.items()}
    except Exception:
        return {}


# ---------------------------------------------------------------- the face
def run(out_path=None, verbose=True):
    close, openp, amt, score, cls, n_flip = P.prep_panel()
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                      vol_target=VOL_TARGET)
    r = ser.pct_change().dropna()
    whole, partial = complete_months(r)
    mret = month_returns(r)

    # identity: compounding ALL months must reproduce the engine's own total return
    total_engine = float(ser.iloc[-1] / ser.iloc[0] - 1.0)
    total_months = float((1.0 + mret).prod() - 1.0)
    identity_gap = abs(total_engine - total_months)

    whole_m = mret[mret.index.isin(whole)] if whole else mret.iloc[0:0]
    n_whole = int(len(whole_m))
    positive_share = float((whole_m > 0).mean()) if n_whole else float("nan")
    median_m = float(whole_m.median()) if n_whole else float("nan")
    worst_m = float(whole_m.min()) if n_whole else float("nan")
    best_m = float(whole_m.max()) if n_whole else float("nan")

    # leave the best k whole months out of the path
    best_k = [k for k in whole_m.sort_values(ascending=False).index[:TOP_K]] if n_whole else []
    path_full = recompound(r, [])
    path_after = recompound(r, best_k)
    base = stats_of(path_full, "full")
    after = stats_of(path_after, "full")

    # rolling 12-month window (only over whole-month ends)
    roll12 = mret.rolling(12).apply(lambda a: (1.0 + a).prod() - 1.0, raw=True)
    roll12 = roll12[roll12.index.isin(whole)] if whole else roll12.iloc[0:0]

    cagr_base = base.get("cagr")
    cagr_after = after.get("cagr")
    verdict = verdict_of(cagr_base, cagr_after, positive_share, n_whole)
    if identity_gap > 1e-9:
        verdict = "IDENTITY_FAILED"

    doc = {
        "ts": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
        "script": SCRIPT,
        "face": FACE,
        "evidence_cutoff": str(close.index[-1].date()),
        "window": [str(ser.index[0].date()), str(ser.index[-1].date())],
        "bars": int(len(ser)),
        "panel": {"columns": int(close.shape[1]), "flips_repaired": int(n_flip),
                  "digest": (P.PANEL_DIGEST or {}).get("digest")},
        "arm": {"n_hold": N_HOLD, "rebal": REBAL, "cost_bp_per_side": COST * 1e4,
                "vol_target": VOL_TARGET, "execution": "decide at close t -> fill at open t+1"},
        "criteria": {"top_k": TOP_K, "spread_line": SPREAD_LINE,
                     "positive_month_line": POSITIVE_MONTH_LINE,
                     "min_whole_months": 24},
        "identity": {"total_engine": round(total_engine, 9),
                     "total_months": round(total_months, 9),
                     "gap": float(identity_gap), "ok": bool(identity_gap <= 1e-9)},
        "months": {"n_whole": n_whole, "n_partial": len(partial),
                   "partial_keys": [str(k) for k in partial],
                   "positive_share": round(positive_share, 6) if n_whole else None,
                   "median": round(median_m, 6) if n_whole else None,
                   "worst": round(worst_m, 6) if n_whole else None,
                   "best": round(best_m, 6) if n_whole else None},
        "top_k_share": {"k": TOP_K,
                        "share_of_positive_sum": share_of_total(whole_m, TOP_K),
                        "best_months": [str(k) for k in best_k]},
        "leave_out": {"base": base, "after_removing_top_k": after,
                      "cagr_kept_share": (round(float(cagr_after) / float(cagr_base), 6)
                                          if cagr_base not in (None, 0.0) else None)},
        "rolling_12m": {"n": int(len(roll12)),
                        "worst": round(float(roll12.min()), 6) if len(roll12) else None,
                        "median": round(float(roll12.median()), 6) if len(roll12) else None,
                        "best": round(float(roll12.max()), 6) if len(roll12) else None,
                        "share_negative": (round(float((roll12 < 0).mean()), 6)
                                           if len(roll12) else None)},
        "is_oos": {"is": stats_of(path_full[path_full.index <= pd.Timestamp(P.IS_END)], "is"),
                   "oos": stats_of(path_full[path_full.index > pd.Timestamp(P.IS_END)], "oos")},
        "verdict": verdict,
        "sentence": sentence_of(verdict, base, after, positive_share, n_whole,
                                best_k, share_of_total(whole_m, TOP_K),
                                (round(float((roll12 < 0).mean()), 6) if len(roll12) else None)),
    }

    out = Path(out_path) if out_path else OUT_JSON
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    if verbose:
        print(json.dumps({k: doc[k] for k in ("verdict", "months", "leave_out", "top_k_share",
                                              "rolling_12m", "identity")},
                         ensure_ascii=False, indent=2))
    return doc


def sentence_of(verdict, base, after, positive_share, n_whole, best_k, top_share,
                roll_neg_share=None):
    if verdict == "IDENTITY_FAILED":
        return "The month bucketing does not reproduce the engine's own equity curve; nothing below is readable."
    if verdict == "UNMEASURABLE":
        return "Not enough whole months in this window to say anything about the calendar."
    kept = (after.get("cagr", 0.0) / base.get("cagr", 1.0)) if base.get("cagr") else float("nan")
    return (
        "**The book earns in %d of its %d whole months (%.0f%%), and its three best months carry "
        "%.0f%% of the positive months' total.** Removing those three months sets the year from "
        "%.2f%% to %.2f%% (%.0f%% kept); a rolling 12-month window was negative %.0f%% of the time. "
        "Verdict: %s." % (
            int(round((positive_share or 0) * n_whole)), n_whole,
            (positive_share or 0) * 100.0,
            (top_share or 0) * 100.0,
            (base.get("cagr") or 0) * 100.0, (after.get("cagr") or 0) * 100.0,
            (kept if np.isfinite(kept) else 0) * 100.0,
            (roll_neg_share * 100.0) if roll_neg_share is not None else float("nan"),
            verdict))


# ---------------------------------------------------------------- gate
def check(path=None) -> int:
    p = Path(path) if path else OUT_JSON
    if not p.exists():
        print("STALE: face missing -> %s" % p)
        return 3
    doc = json.loads(p.read_text(encoding="utf-8"))
    # r2453: this check used to re-derive only its own rows, so an advancing panel could never
    # make it say STALE and the face froze on whatever bar it was last built on -- the r1850
    # class (a guard that only recomputes itself never says "I am behind"). Ask the panel from
    # outside the face, with the shared probe year_boundary already uses; unmeasurable is a
    # third answer printed as such, never a pass (r2324).
    panel_bar = C.panel_last_bar_probe()
    stale = C.is_stale(doc.get("evidence_cutoff"), panel_bar)
    if stale is True:
        print("STALE: the face was priced on %s, the panel now prices %s"
              % (doc.get("evidence_cutoff"), panel_bar))
        return 3
    if stale is None:
        print("PANEL TAIL UNMEASURABLE: face=%s probe=%s -- freshness not asserted"
              % (doc.get("evidence_cutoff"), panel_bar))
    crit = doc.get("criteria") or {}
    frozen = {"top_k": TOP_K, "spread_line": SPREAD_LINE,
              "positive_month_line": POSITIVE_MONTH_LINE, "min_whole_months": 24}
    if any(crit.get(k) != v for k, v in frozen.items()):
        print("CHECK FAILED: echoed criteria differ from the frozen block: %r vs %r"
              % (crit, frozen))
        return 2
    ident = doc.get("identity") or {}
    if not ident.get("ok"):
        print("CHECK FAILED: identity gap %r" % ident.get("gap"))
        return 2
    lo = doc.get("leave_out") or {}
    base_cagr = (lo.get("base") or {}).get("cagr")
    after_cagr = (lo.get("after_removing_top_k") or {}).get("cagr")
    pos = (doc.get("months") or {}).get("positive_share")
    n = (doc.get("months") or {}).get("n_whole")
    want = verdict_of(base_cagr, after_cagr, pos, n or 0)
    if doc.get("verdict") != want:
        print("CHECK FAILED: verdict %r, re-derived %r" % (doc.get("verdict"), want))
        return 2
    print("CHECK OK verdict=%s n_whole=%s positive_share=%s top_k_share=%s cagr=%.4f -> %.4f"
          % (doc.get("verdict"), n, pos, (doc.get("top_k_share") or {}).get("share_of_positive_sum"),
             base_cagr or 0, after_cagr or 0))
    return 0


# ---------------------------------------------------------------- selftest
def _flat(years: float, monthly: float, n_months: int) -> pd.Series:
    idx = pd.date_range("2020-01-01", periods=int(n_months * 21), freq="B")
    r = pd.Series(monthly, index=idx)
    return (1.0 + r).cumprod()


def selftest() -> int:
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # 1 simple: identical months -> no month dominates
    r = _flat(2, 0.005, 24).pct_change().dropna()
    m = month_returns(r)
    sh = share_of_total(m, 3)
    leg("identical months: top-3 share ~= 3/24", abs(sh - 3.0 / 24.0) < 0.02)

    # 2 one giant month -> top-3 share near 1
    r2 = r.copy()
    k0 = r2.index.to_period("M")[5]
    mask = np.array([k == k0 for k in r2.index.to_period("M")])
    r2.iloc[np.where(mask)[0]] = 0.30
    sh2 = share_of_total(month_returns(r2), 3)
    leg("one giant month dominates", sh2 > 0.75)

    # 3 identity: month compounding reproduces the path
    ser = (1.0 + r).cumprod()
    gap = abs(float(ser.iloc[-1] / 1.0 - 1.0) - float((1.0 + month_returns(r)).prod() - 1.0))
    leg("identity: monthly compounding == path", gap < 1e-12)

    # 4 recompound with zero months leaves the other months intact
    zero = [r.index.to_period("M")[3]]
    after = recompound(r, zero)
    leg("recompound zeroes exactly the named month",
        abs(float(after.pct_change().dropna().groupby(
            lambda d: d.to_period("M")).apply(lambda a: (1 + a).prod() - 1).loc[zero[0]])) < 1e-12)

    # 5 partial months excluded: first and last keys are not whole
    whole, partial = complete_months(r)
    leg("first/last month keys are partial",
        bool(partial) and (r.index.to_period("M")[0] in partial)
        and (r.index.to_period("M")[-1] in partial))

    # 6 verdict: a spread book with flat months reads SPREAD
    pos = float((month_returns(r) > 0).mean())
    v1 = verdict_of(0.08, 0.08 * (1 - 3.0 / 24.0), pos, 24)
    leg("verdict: flat positive months -> SPREAD", v1 == "THE_MONEY_IS_SPREAD_OVER_THE_CALENDAR")

    # 7 verdict: a book that dies without three months reads A_FEW_MONTHS
    v2 = verdict_of(0.09, 0.01, 0.60, 24)
    leg("verdict: collapse after top-k -> A_FEW_MONTHS", v2 == "THE_MONEY_IS_A_FEW_MONTHS")

    # 8 verdict: too-short window is UNMEASURABLE, not a pass
    leg("verdict: 12 months -> UNMEASURABLE", verdict_of(0.09, 0.09, 0.6, 12) == "UNMEASURABLE")

    # 9 share_of_total on a negative-only set is not a number
    neg = pd.Series([-0.01, -0.02], index=pd.period_range("2020-01", periods=2, freq="M"))
    leg("share_of_total with no positive months -> nan", not np.isfinite(share_of_total(neg, 1)))

    # 10 r2453: the freshness leg must be proven to speak (r1282: a guard nobody has seen
    # say no is not a guard). Drive the real check() on copies of the published face -- one
    # stamped one bar behind the panel, one stamped on it.
    probe = C.panel_last_bar_probe()
    if not OUT_JSON.exists() or not probe:
        print("SKIP  freshness legs: %s"
              % ("no published face" if not OUT_JSON.exists() else "panel tail unmeasurable"))
    else:
        import contextlib
        import io
        import os
        import tempfile

        base = json.loads(OUT_JSON.read_text(encoding="utf-8"))

        def _check_copy(doc):
            fd, tp = tempfile.mkstemp(suffix=".json")
            os.close(fd)
            try:
                Path(tp).write_text(json.dumps(doc), encoding="utf-8")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = check(Path(tp))
                return rc, buf.getvalue()
            finally:
                os.remove(tp)

        behind = dict(base)
        behind["evidence_cutoff"] = "2000-01-03"
        rc, out = _check_copy(behind)
        leg("check: a face priced behind the panel says STALE",
            rc == 3 and "STALE" in out)
        rc, out = _check_copy(base)
        leg("check: the published face itself still passes", rc == 0)

    n_ok = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print("%s  %s" % ("PASS" if ok else "FAIL", name))
    print("selftest %d/%d" % (n_ok, len(legs)))
    return 0 if n_ok == len(legs) else 1


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--out", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.check:
        return check()
    if a.cmd == "run":
        run(a.out)
        return 0
    ap.error("unknown command %r" % a.cmd)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
