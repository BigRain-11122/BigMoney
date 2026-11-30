"""ETF composite factor portfolio -- does the IC edge survive construction and costs?

Signal at close of day t. Two execution bases are implemented:

  close     -- the book is set at that close and earns close-to-close returns from t
               (no lookahead). No open-fill model, so entry slippage is not represented;
               only turnover is charged. This is the original, pessimistic-free basis.
  next_open -- the decision made at the close of t is filled at the OPEN of the next
               trading bar. The overnight gap (close t -> open t+1) is earned by the OLD
               book, the weight change is charged at that open, and the NEW book earns
               open->close on the fill day and close->close afterwards. This is the
               honest same-day-mark basis a real order would see.

Use --basis=next_open to write results/etf_composite_pf_open.json (the default close
basis keeps writing results/etf_composite_pf.json, left byte-compatible).
Universe: ETFs with >=120 bars of history and 20d median (close*volume) >= 20M CNY.
Composite: cross-sectional rank-score of six factors, signs as in SIGNS.
Hold top-N equal weight, rebalance every R bars. Cost = 8bp per side on turnover.
--null=N adds a per-date permutation null (factor->return link destroyed) and writes
the real-vs-shuffled Sharpe p-value into the results JSON.

Outputs results/etf_composite_pf.json and a printed table (full / 2020-2023 / 2024+).
"""
import os
import sys
import json
import re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import pandas as pd

from tasks.backtest_task import _load_prices
from engine.factors import compute_all
from config import PATHS

SIGNS = {
    "mom_12_1": +1.0,
    "price_position": +1.0,
    "drawdown_60": +1.0,
    "adx_14": +1.0,
    "vol_60": -1.0,
    "intraday_range": -1.0,
}
COST = 0.0008           # per side
MIN_AMT = 20e6          # 20d median close*volume
MIN_HIST = 120
N_HOLD = 5
REBAL = (5, 20)


def _stem_key(stem):
    """data/daily holds each instrument under up to two file names: <code>.csv
    (the core48 face) and sh|sz<code>.csv (the full-history wide face). Keying
    the panel by file stem put the same ETF in the cross-section twice, and 22
    of 83 R20 decisions held one instrument in two of five slots (r1257)."""
    if stem[:2] in ("sh", "sz") and stem[2:8].isdigit():
        return stem[2:8]
    return stem


LIVE_STEM = re.compile(r"^(?:sh|sz)?\d{6}$")

# r2331: a frozen research slice is not a member. data/daily/510880_t73.csv is the
# T-73 history slice (2007-01-18..2026-09-22, same prices as sh510880 day for day);
# keyed by its own stem it sat in the cross-section beside its live twin, held two of
# five slots on 2021-08-25, and was priced at +0.35pp CAGR of aggregate (r2329 upper
# bound / r2330 double-weight impact). _stem_key keeps its own semantics for the audit
# tools that name such files, so the refusal lives here at the panel boundary, and it
# is recorded: r1243 -- a refusal nobody can read looks like a clean file.
REFUSED_MEMBERS = []


def _dedupe(prices):
    """Collapse bare/prefixed twins, preferring the prefixed wide face (the one
    the wide refresher maintains and that now carries the live tail). Stems that
    are not a live 6-digit instrument code are refused, not keyed."""
    out = {}
    for stem in sorted(prices, key=lambda s: (len(s), s)):
        if not LIVE_STEM.match(stem):
            REFUSED_MEMBERS.append(stem)
            continue
        out[_stem_key(stem)] = prices[stem]
    return out


COVERAGE_FLOOR = 0.5   # a trailing bar carrying less than half the reference coverage is not a bar

# r1243: the refusal has to be visible. A panel that ends one bar earlier than its source
# looks identical to a panel whose source lost a day -- the faces published on it said
# `last_bar` and nothing said "and one more row was refused". Every consumer that reports
# which panel it priced can now report the refused tail as well.
PANEL_TAIL = {}


def _record_tail(dropped, close, kept=None, rows=0, floor=COVERAGE_FLOOR,
                 lookback=20, ref=None):
    """Publish what the coverage gate did, so "no bar today" is never read as "no data"."""
    global PANEL_TAIL
    PANEL_TAIL = {
        "dropped": bool(dropped),
        "rows_refused": int(rows),
        "floor": float(floor),
        "lookback": int(lookback),
        "reference_coverage": None if ref is None or not np.isfinite(ref) else int(ref),
        "last_bar_named": (None if not len(close)
                           else str(pd.Timestamp(close.index[-1]).date())),
        "last_bar_kept": (None if kept is None
                          else str(pd.Timestamp(kept[-1]).date())),
    }
    return PANEL_TAIL


def drop_hollow_tail(close, floor=COVERAGE_FLOOR, lookback=20, record=True):
    """Refuse to price on a trailing bar the panel barely covers.

    r1241 live defect: on 2026-11-02 the shared panel carried 5 closes out of 1,613 --
    the five-member leg had advanced the index while the wide panel's owner (bm-c) had
    been heartbeat-silent for ~57h -- and every face downstream priced that row as if it
    were a session. The order ticket could not price a single leg and published
    "book 0 / cash 1,000,000" with weights that still summed to k; the card claimed a
    12-name book priced on a bar whose names had no prints.

    Reference coverage is the MAXIMUM over the last `lookback` rows, so one sparse day
    at the end of the file is dropped while interior holes (a symbol that did not
    trade) are left exactly as they are. A panel whose last `lookback` rows are all
    equally thin is left alone -- there is nothing to compare against, and guessing
    would delete real bars.

    Returns (frame, dropped_trailing_rows: bool).
    """
    def _none(ref=None):
        if record:
            _record_tail(False, close, floor=floor, lookback=lookback, ref=ref)
        return close, False

    if not len(close):
        return _none()
    cov = close.notna().sum(axis=1)
    ref = float(cov.iloc[-lookback:].max())
    if ref <= 0:
        return _none(ref)
    good = cov >= floor * ref
    if bool(good.iloc[-1]):
        return _none(ref)
    last_good = np.where(good.values)[0]
    if not len(last_good):
        return _none(ref)
    keep = close.index[: int(last_good[-1]) + 1]
    if record:
        _record_tail(True, close, kept=keep, rows=len(close) - len(keep),
                     floor=floor, lookback=lookback, ref=ref)
    return close.loc[keep], True


def build_panel():
    prices = _dedupe(_load_prices())
    bench = None
    bp = os.path.join(PATHS.basic_dir, "csi300.csv")
    if os.path.exists(bp):
        bench = pd.read_csv(bp, parse_dates=["date"]).set_index("date")["close"]
    close = pd.DataFrame({s: p["close"] for s, p in prices.items()}).sort_index()
    openp = pd.DataFrame({s: p["open"] for s, p in prices.items()}).sort_index()
    vol = pd.DataFrame({s: p["volume"] for s, p in prices.items()}).sort_index()
    close = close.replace(0.0, np.nan)
    close, dropped = drop_hollow_tail(close)
    if dropped:
        openp = openp.loc[close.index]
        vol = vol.loc[close.index]
    feats = compute_all(prices, bench)
    amt = (close * vol).rolling(20, min_periods=10).median()
    return close, openp, amt, feats


def zscore(df):
    r = df.rank(axis=1, pct=True)
    return (r - 0.5) * 2.0


def composite(feats, cols):
    parts = []
    for c in cols:
        f = feats.get(c)
        if f is None:
            continue
        parts.append(SIGNS[c] * zscore(f.reindex(columns=cols and f.columns)))
    if not parts:
        return None
    return sum(parts) / len(parts)


def build_score(close, amt, feats, min_amt=None, min_hist=None):
    min_amt = MIN_AMT if min_amt is None else min_amt
    min_hist = MIN_HIST if min_hist is None else min_hist
    idx = close.index
    hist = close.notna().cumsum()
    elig = (amt >= min_amt) & (hist >= min_hist)
    cols = close.columns
    parts = []
    for c, sgn in SIGNS.items():
        f = feats.get(c)
        if f is None:
            continue
        f = f.reindex(index=idx, columns=cols)
        parts.append(sgn * ((f.rank(axis=1, pct=True) - 0.5) * 2.0))
    score = sum(parts) / len(parts)
    score = score.where(elig)
    score.index = pd.to_datetime(score.index)
    return score


def run(close, openp, amt, feats, rebal, n_hold=N_HOLD, cost=COST, start="2020-01-01"):
    idx = close.index
    score = build_score(close, amt, feats)
    cols = close.columns

    px = close.reindex(columns=cols).ffill()
    op = openp.reindex(columns=cols)
    ret = px.pct_change()

    dates = [d for d in px.index if d >= pd.Timestamp(start)]
    rebal_days = set(dates[::rebal])

    equity = 1.0
    curve = []
    held = {}
    turnover_sum = 0.0
    n_rebal = 0
    for i, d in enumerate(dates[:-1]):
        if d in rebal_days:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                new = {p: 1.0 / n_hold for p in picks}
                turn = sum(abs(new.get(k, 0.0) - held.get(k, 0.0)) for k in set(new) | set(held))
                equity *= (1.0 - cost * turn)
                turnover_sum += turn
                n_rebal += 1
                held = new
        if held and i + 1 < len(dates):
            nd = dates[i + 1]
            r = 0.0
            for p, w in held.items():
                rp = ret.at[nd, p] if p in ret.columns else np.nan
                if np.isfinite(rp):
                    r += w * rp
            equity *= (1.0 + r)
        curve.append((d, equity))

    ser = pd.Series(dict(curve))
    return ser, (turnover_sum / n_rebal if n_rebal else 0.0)


def run_next_open(close, openp, amt, feats, rebal, n_hold=N_HOLD, cost=COST, start="2020-01-01",
                  min_amt=None, min_hist=None, score=None):
    """Same decision grid, but the fill happens at the OPEN of the next bar.

    Leg decomposition per bar d (prev = previous trading bar):
      overnight  : close(prev) -> open(d)      earned by the OLD book
      fill       : weight change charged at open(d), new book takes over
      intraday   : open(d) -> close(d)         earned by the NEW book
      plain day  : close(prev) -> close(d)     when no fill happens
    A missing open on a held symbol falls back to that bar's close and is counted
    in open_gapfill (book-relative only -- never the whole panel row).
    Weights are held flat inside a holding period (the same implicit daily
    weight-rebalance approximation the close basis already carries).
    """
    # `score` lets a caller (e.g. a permutation null) supply its own honest score face
    # and still ride this exact leg engine -- never re-implement the fill maths elsewhere.
    if score is None:
        score = build_score(close, amt, feats, min_amt=min_amt, min_hist=min_hist)

    # `cost` may also be a callable cost(prev_book, new_book, d) -> per-side rate.
    # A capacity run needs one rate per DECISION (each name carries its own ADV); the
    # charge stays `rate * turnover`, so the scalar path is bit-identical (pinned by
    # the selftest in scripts/etf_book_capacity.py).
    cost_fn = cost if callable(cost) else None
    cols = close.columns
    px = close.reindex(columns=cols).ffill()
    op = openp.reindex(columns=cols)

    dates = [d for d in px.index if d >= pd.Timestamp(start)]
    rebal_days = set(dates[::rebal])

    equity = 1.0
    curve = [(dates[0], equity)]
    held, pending = {}, None
    turnover_sum = 0.0
    n_rebal = 0
    open_gapfill = 0
    gaps = {"n": 0}

    def leg(book, a_ser, b_ser, gaps):
        """mean simple return over the book between two price faces.

        Cells that are not finite are skipped and counted in `gaps` -- the counter must
        only ever see prices the held book actually needed, never the whole panel row
        (most ETFs simply do not print an open on a given day).
        """
        out = []
        for p in book:
            a = a_ser.get(p, np.nan)
            b = b_ser.get(p, np.nan)
            if not np.isfinite(a) or not np.isfinite(b) or a <= 0:
                gaps["n"] += 1
                continue
            out.append(b / a - 1.0)
        return float(np.mean(out)) if out else None

    for i, d in enumerate(dates):
        if i > 0:
            prev = dates[i - 1]
            open_d = op.loc[d]
            raw_open = open_d
            open_d = open_d.where(np.isfinite(open_d), px.loc[d])
            # count fallbacks only for symbols the held book actually needed
            for p in held:
                if p in raw_open.index and not np.isfinite(raw_open.get(p, np.nan)):
                    open_gapfill += 1

            # 1) fill day: overnight gap belongs to the OLD book, then the weight
            #    change is charged at the open and only open->close is earned by the
            #    NEW book. Non-fill days: one plain close->close leg (the overnight
            #    part is already inside it -- never charge it separately).
            if pending is not None:
                if held:
                    r = leg(held, px.loc[prev], open_d, gaps)
                    if r is not None:
                        equity *= (1.0 + r)
                new, turn = pending
                rate = cost_fn(held, new, d) if cost_fn is not None else cost
                equity *= (1.0 - rate * turn)
                turnover_sum += turn
                n_rebal += 1
                held, pending = new, None
                r = leg(held, open_d, px.loc[d], gaps)
                if r is not None:
                    equity *= (1.0 + r)
            elif held:
                r = leg(held, px.loc[prev], px.loc[d], gaps)
                if r is not None:
                    equity *= (1.0 + r)

            curve.append((d, equity))

        # 3) decision at the close of d -> fills at the next open
        if d in rebal_days:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                new = {p: 1.0 / n_hold for p in picks}
                turn = sum(abs(new.get(k, 0.0) - held.get(k, 0.0)) for k in set(new) | set(held))
                pending = (new, turn)

    ser = pd.Series(dict(curve))
    return ser, (turnover_sum / n_rebal if n_rebal else 0.0), open_gapfill


def metrics(ser, label):
    ser = ser.dropna()
    if len(ser) < 30:
        return {"label": label, "bars": len(ser), "note": "too short"}
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    # Equity curves are running levels from the panel start: a sub-window slice
    # begins at whatever level the portfolio had reached, so growth must be
    # measured against the slice's own first level (renormalised), never against 1.0.
    growth = float(ser.iloc[-1]) / float(ser.iloc[0])
    cagr = growth ** (1 / yrs) - 1
    rets = ser.pct_change().dropna()
    vol = rets.std() * np.sqrt(252)
    sharpe = (rets.mean() * 252) / vol if vol > 0 else 0.0
    dd = (ser / ser.cummax() - 1).min()
    return {
        "label": label,
        "bars": len(ser),
        "years": round(yrs, 2),
        "start_level": round(float(ser.iloc[0]), 4),
        "total_ret": round(growth - 1, 4),
        "cagr": round(cagr, 4),
        "vol": round(vol, 4),
        "sharpe": round(sharpe, 3),
        "maxdd": round(dd, 4),
    }


def run_ew(close, amt, rebal, start="2020-01-01"):
    """Control: equal weight across the whole eligible universe, same rebalance cadence."""
    idx = close.index
    hist = close.notna().cumsum()
    elig = (amt >= MIN_AMT) & (hist >= MIN_HIST)
    px = close.ffill()
    ret = px.pct_change()
    dates = [d for d in px.index if d >= pd.Timestamp(start)]
    rebal_days = set(dates[::rebal])
    equity, held, curve = 1.0, [], []
    for i, d in enumerate(dates[:-1]):
        if d in rebal_days:
            cands = elig.loc[d][elig.loc[d]].index.tolist()
            held = cands
        if held and i + 1 < len(dates):
            nd = dates[i + 1]
            r = ret.loc[nd, held].mean() if len(held) else 0.0
            if np.isfinite(r):
                equity *= (1.0 + r)
        curve.append((d, equity))
    return pd.Series(dict(curve))


def today_picks(score, close, n_hold=N_HOLD):
    last = score.index[-1]
    s = score.loc[last].dropna()
    return last.strftime("%Y-%m-%d"), list(s.nlargest(n_hold).items())


def null_test(close, openp, amt, feats, rebal, n_iter=200, seed=7):
    """Permutation null, vectorised over rebalance periods.

    Each iteration shuffles every factor's cross-section date by date (killing the
    factor->return link, keeping the per-date rank distribution), rebuilds the
    composite, re-picks top-N and recomputes the period-by-period portfolio.
    """
    rng = np.random.default_rng(seed)
    idx = close.index
    hist = close.notna().cumsum()
    elig = ((amt >= MIN_AMT) & (hist >= MIN_HIST)).to_numpy()
    cols = close.columns
    px = close.reindex(columns=cols).ffill()
    R = px.pct_change().fillna(0.0).to_numpy()
    dates = [d for d in px.index if d >= pd.Timestamp("2020-01-01")]
    dpos = {d: i for i, d in enumerate(px.index)}
    ib = [dpos[d] for d in dates[::rebal]] + [dpos[dates[-1]]]

    growth = np.cumprod(1.0 + R, axis=0)
    period_ret = np.zeros((len(ib) - 1, len(cols)))
    for p in range(len(ib) - 1):
        a, b = ib[p] + 1, ib[p + 1] + 1
        period_ret[p] = growth[b - 1] / growth[a - 1] - 1.0

    base = []
    for c in SIGNS:
        f = feats.get(c)
        if f is not None:
            base.append((c, f.reindex(index=idx, columns=cols).rank(axis=1, pct=True).to_numpy()))

    def period_sharpe(score):
        pr = []
        prev = set()
        for p in range(len(ib) - 1):
            row = score[ib[p]]
            mask = elig[ib[p]] & np.isfinite(row)
            if mask.sum() < N_HOLD:
                pr.append(0.0)
                continue
            vals = np.where(mask, row, -np.inf)
            top = np.argpartition(-vals, N_HOLD - 1)[:N_HOLD]
            r = period_ret[p][top].mean()
            cur = set(top.tolist())
            turn = len(cur ^ prev) / N_HOLD
            prev = cur
            pr.append(r - COST * turn)
        pr = np.array(pr)
        sd = pr.std()
        per_year = 252.0 / rebal
        return (pr.mean() * per_year) / (sd * np.sqrt(per_year)) if sd > 0 else 0.0

    real_score = sum(s * z for c, arr in base for s in [SIGNS[c]] for z in [arr])
    real_score = real_score / len(base)
    real_sr = period_sharpe(np.where(elig, real_score, np.nan))

    sharpes = []
    for _ in range(n_iter):
        parts = []
        for c, arr in base:
            a = arr.copy()
            for i in range(a.shape[0]):
                rng.shuffle(a[i])
            parts.append(SIGNS[c] * a)
        sc = sum(parts) / len(parts)
        sharpes.append(period_sharpe(np.where(elig, sc, np.nan)))
    return real_sr, np.array(sharpes)


def bench_series(close, start):
    for sym in ("510300", "sh510300"):
        if sym in close.columns:
            s = close[sym].dropna()
            s = s[s.index >= pd.Timestamp(start)]
            return s / s.iloc[0]
    return None


def selftest():
    """Offline invariants for the next-open engine (no panel, no network).

    1) micro-fixture, hand computed: one symbol, three bars, one fill -- the equity
       path must equal the documented leg chain exactly. This is the leg-accounting
       test: the overnight gap on the fill bar is NOT earned (nothing was held), the
       weight change is charged at the open, and only open->close is earned.
    2) multi-symbol universe with real gaps: the two bases must differ (guards the
       silent "engine is a no-op wrapper" failure).
    3) a NaN open must be counted in open_gapfill and must not crash the run.
    """
    ok = True
    cost = COST

    # ---- 1) micro fixture (hand computed) -------------------------------------
    idx = pd.to_datetime(["2021-01-04", "2021-01-05", "2021-01-06"])
    close = pd.DataFrame({"AAA": [100.0, 110.0, 100.0]}, index=idx)
    openp = pd.DataFrame({"AAA": [100.0, 105.0, 99.0]}, index=idx)
    amt = pd.DataFrame(2e9, index=idx, columns=["AAA"])
    feats = {"mom_12_1": pd.DataFrame(1.0, index=idx, columns=["AAA"])}
    # start on bar 0 with rebal=2 -> decisions on bar0 only, filled at the bar1 open
    ser, turn, gap = run_next_open(close, openp, amt, feats, 2, n_hold=1,
                                   start="2021-01-04", cost=cost, min_amt=1e6, min_hist=1)
    expect_b1 = (1.0 - cost * 1.0) * (110.0 / 105.0)
    expect_b2 = expect_b1 * (100.0 / 110.0)
    got_b1, got_b2 = float(ser.loc[idx[1]]), float(ser.loc[idx[2]])
    print("leg1 fill-bar equity  got %.10f want %.10f" % (got_b1, expect_b1))
    print("leg1 next-bar equity  got %.10f want %.10f" % (got_b2, expect_b2))
    print("leg1 turnover=%.3f gapfill=%d" % (turn, gap))
    if not (abs(got_b1 - expect_b1) < 1e-12 and abs(got_b2 - expect_b2) < 1e-12
            and abs(turn - 1.0) < 1e-12 and gap == 0):
        ok = False
        print("  FAIL: leg chain does not match the hand-computed path")

    # ---- 2) divergence from the close basis on a real-gap panel --------------
    rng = np.random.default_rng(11)
    n = 240
    didx = pd.bdate_range("2021-01-01", periods=n)
    syms = ["AAA", "BBB", "CCC"]
    r = rng.normal(0, 0.01, (n, len(syms)))
    c3 = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=didx, columns=syms)
    g3 = rng.normal(0, 0.002, (n, len(syms)))
    o3 = c3.shift(1).fillna(c3.iloc[0]) * (1 + g3)
    a3 = pd.DataFrame(1e9, index=didx, columns=syms)
    f3 = {"mom_12_1": c3.pct_change(21)}
    s_close, _ = run(c3, o3, a3, f3, 20, n_hold=2, start="2021-02-01")
    s_open, turn3, gap3 = run_next_open(c3, o3, a3, f3, 20, n_hold=2, start="2021-02-01")
    d3 = float((s_close - s_open).abs().max())
    print("leg2 multi-symbol max|close-nextopen| = %.3e (turn %.3f)" % (d3, turn3))
    if not d3 > 1e-6:
        ok = False
        print("  FAIL: next-open engine did not diverge from the close basis")

    # ---- 3) NaN open is counted, not fatal -----------------------------------
    o_nan = o3.copy()
    o_nan.iloc[150, :] = np.nan   # whole row: the held book cannot dodge the gap
    _, _, g_gap = run_next_open(c3, o_nan, a3, f3, 20, n_hold=2, start="2021-02-01")
    print("leg3 open_gapfill with one NaN open = %d" % g_gap)
    if g_gap < 1:
        ok = False
        print("  FAIL: NaN open not counted")

    # ---- 4) a frozen slice is refused, its live twin is kept ------------------
    # r2331: the panel boundary must refuse stems that are not live codes. The
    # control checks both sides -- the slice stays out AND the live twin survives,
    # so "refuse everything" cannot pass this leg.
    del REFUSED_MEMBERS[:]
    toy = pd.DataFrame({"open": [1.0], "close": [1.0], "volume": [1.0]},
                       index=pd.to_datetime(["2021-01-04"]))
    got = _dedupe({"sh510880": toy, "510880_t73": toy, "510880": toy})
    print("leg4 keys=%s refused=%s" % (sorted(got), REFUSED_MEMBERS))
    if sorted(got) != ["510880"] or REFUSED_MEMBERS != ["510880_t73"]:
        ok = False
        print("  FAIL: frozen slice not refused, or live twin lost")

    print("selftest:", "PASS 4/4" if ok else "FAIL")
    return 0 if ok else 1


def main():
    basis = "close"
    for a in sys.argv:
        if a.startswith("--basis="):
            basis = a.split("=")[1]
    if basis not in ("close", "next_open"):
        raise SystemExit("unknown basis: %r" % basis)

    close, openp, amt, feats = build_panel()
    out = {"universe": int(close.shape[1]), "cost_per_side": COST, "basis": basis,
           "evidence_cutoff": str(pd.Timestamp(close.index[-1]).date()),
           "min_amt_cny": MIN_AMT, "n_hold": N_HOLD, "factors": {k: v for k, v in SIGNS.items()},
           "runs": []}
    for rebal in REBAL:
        if basis == "next_open":
            ser, turn, gap = run_next_open(close, openp, amt, feats, rebal)
            out["open_gapfill_cells_rebal%d" % rebal] = gap
            print("open_gapfill cells (rebal%d):" % rebal, gap)
        else:
            ser, turn = run(close, openp, amt, feats, rebal)
        for lbl, sl in (("full", ser), ("is_2020_2023", ser[ser.index <= "2023-12-31"]),
                        ("oos_2024_plus", ser[ser.index >= "2024-01-01"])):
            m = metrics(sl, "%srebal%d_%s" % ("nextopen_" if basis == "next_open" else "", rebal, lbl))
            m["turnover_per_rebal"] = round(turn, 3)
            out["runs"].append(m)
            print(m)

    bs = bench_series(close, "2020-01-01")
    if bs is not None:
        for lbl, sl in (("full", bs), ("is_2020_2023", bs[bs.index <= "2023-12-31"]),
                        ("oos_2024_plus", bs[bs.index >= "2024-01-01"])):
            m = metrics(sl, "bench510300_%s" % lbl)
            out["runs"].append(m)
            print(m)

    for rebal in REBAL:
        ew = run_ew(close, amt, rebal)
        for lbl, sl in (("full", ew), ("is_2020_2023", ew[ew.index <= "2023-12-31"]),
                        ("oos_2024_plus", ew[ew.index >= "2024-01-01"])):
            m = metrics(sl, "ew_universe_rebal%d_%s" % (rebal, lbl))
            out["runs"].append(m)
            print(m)

    score = build_score(close, amt, feats)
    d, picks = today_picks(score, close)
    out["live_picks"] = {"as_of": d,
                         "picks": [{"symbol": s, "score": round(float(v), 3)} for s, v in picks]}
    print("live picks as of", d, [(s, round(float(v), 3)) for s, v in picks])

    ser20 = run_next_open(close, openp, amt, feats, 20)[0] if basis == "next_open" \
        else run(close, openp, amt, feats, 20)[0]
    yr = ser20.groupby(ser20.index.year).apply(lambda s: round(s.iloc[-1] / s.iloc[0] - 1, 4))
    out["yearly_ret_rebal20"] = {int(k): float(v) for k, v in yr.items()}
    print("yearly (rebal20):", dict(yr))

    if any(a.startswith("--null") for a in sys.argv):
        if basis != "close":
            print("null test is only wired for the close basis; skipped")
            out["null_test"] = {"note": "not re-run on this basis"}
        else:
            n_iter = 200
            for a in sys.argv:
                if a.startswith("--null="):
                    n_iter = int(a.split("=")[1])
            print("null test: %d shuffles ..." % n_iter)
            real, ns = null_test(close, openp, amt, feats, 20, n_iter=n_iter)
            p = float((ns >= real).mean())
            out["null_test"] = {"iter": n_iter, "mean": round(float(ns.mean()), 3),
                                "p95": round(float(np.percentile(ns, 95)), 3),
                                "max": round(float(ns.max()), 3),
                                "real_sharpe": real, "p_value": round(p, 4)}
            print(out["null_test"])

    name = "etf_composite_pf_open.json" if basis == "next_open" else "etf_composite_pf.json"
    p = os.path.join(PATHS.results_dir, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", p)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    main()