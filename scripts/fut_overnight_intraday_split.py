"""FUTURES OVERNIGHT / INTRADAY SPLIT (new face, bm-c r2378).

Question this face answers, in one line: on the 10-product futures panel, is the
money earned OVERNIGHT (close_t -> open_t+1) or INTRADAY (open_t+1 -> close_t+1),
and can either half be traded on its own after turnover cost?

Why it is not a repeat: scripts/overnight_gap_census.py answers the same split for
the *A-share* panel. This one is the futures panel and it adds the part that makes
a split actionable -- a segmented strategy has to flatten every single day, so it
pays 2 sides/day no matter what the signal does, while the continuous book only
pays when the signal flips. That cost line is the reason a split can be true and
still untradeable, and it is printed next to every gross number here.

Roll handling: the panel is a main-continuous series, so a contract roll shows up
as a (large) overnight gap that nobody could have earned. bench_core's roll mask
(|close-to-close| >= max(ROLL_SCALE*median, ROLL_FLOOR)) is applied to BOTH legs
of that day and the count of touched bars is printed, not silently absorbed.

Usage:
  python scripts/fut_overnight_intraday_split.py run       -> results/fut_overnight_intraday_split.json
  python scripts/fut_overnight_intraday_split.py selftest  -> offline engineering gates
"""

import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from bench_core import FUTURES, roll_adjusted_returns, TRADING_DAYS  # noqa: E402

DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "results", "fut_overnight_intraday_split.json")

MOM_LOOKBACK = 20          # tsmom signal: sign(adjusted_close_t - adjusted_close_t-20)
COST_BP = [1.5, 4.5]       # per-side cost ladder (x1 / x3)
SIDES_PER_SEGMENTED_DAY = 2  # flatten + re-open every day
MIN_BARS = 500


def load_panel(products=None):
    """{code: DataFrame(index=date, open/close/volume)} directly from the CSV.

    bench_core.load_futures_products drops open/oi; the split needs open.
    """
    products = products or FUTURES
    out = {}
    for code in products:
        path = os.path.join(DATA, "futures_daily", code + ".csv")
        if not os.path.exists(path):
            continue
        df = pd.read_csv(path)
        if df.empty or "close" not in df or "open" not in df:
            continue
        df["date"] = pd.to_datetime(df["date"])
        df = df.drop_duplicates("date").set_index("date").sort_index()
        keep = [c for c in ("open", "close", "volume") if c in df.columns]
        df = df[keep].astype(float)
        df = df[(df["close"] > 0) & (df["open"] > 0)]
        if len(df) >= MIN_BARS:
            out[code] = df
    return out


def split_legs(df):
    """Overnight / intraday legs with roll bars zeroed on both legs.

    Returns (gap, intra, mask, n_roll) as float arrays on df's own index.
    Identity: (1+gap)*(1+intra) == 1+tot on every non-roll bar, where tot is the
    close-to-close return bench_core would use.
    """
    close = df["close"].to_numpy(dtype=float)
    open_ = df["open"].to_numpy(dtype=float)
    n = len(close)
    gap = np.zeros(n)
    intra = np.zeros(n)
    if n > 1:
        gap[1:] = open_[1:] / close[:-1] - 1.0
        intra[1:] = close[1:] / open_[1:] - 1.0
    tot = np.zeros(n)
    if n > 1:
        tot[1:] = close[1:] / close[:-1] - 1.0
    # roll mask reuses the shared definition so this face cannot drift from the book
    _, mask = roll_adjusted_returns(close)
    mask = np.asarray(mask, dtype=bool)
    gap = np.where(mask, 0.0, gap)
    intra = np.where(mask, 0.0, intra)
    tot = np.where(mask, 0.0, tot)
    bad = ~np.isfinite(gap) | ~np.isfinite(intra)
    gap = np.where(bad, 0.0, gap)
    intra = np.where(bad, 0.0, intra)
    return gap, intra, tot, mask, int(np.sum(mask))


def ann_t(ret):
    """Annualised geometric return (pct), daily-mean t-stat, n."""
    r = np.asarray(ret, dtype=float)
    r = np.where(np.isfinite(r), r, 0.0)
    n = len(r)
    if n < 60:
        return None, None, n
    eq = float(np.prod(1.0 + r))
    ann = (eq ** (TRADING_DAYS / n) - 1.0) * 100.0 if eq > 0 else -100.0
    sd = float(np.std(r, ddof=1))
    t = float(np.mean(r)) / (sd / math.sqrt(n)) if sd > 0 else 0.0
    return round(ann, 4), round(t, 3), n


def yearly(ret, index):
    """Compounded return per calendar year (pct), for 'is this one year?' checks."""
    r = np.asarray(ret, dtype=float)
    r = np.where(np.isfinite(r), r, 0.0)
    df = pd.DataFrame({"r": r}, index=index)
    out = {}
    for y, g in df.groupby(df.index.year):
        out[str(int(y))] = round((float(np.prod(1.0 + g["r"].to_numpy())) - 1.0) * 100.0, 3)
    return out


def segmented_cost_ann(cost_bp_per_side):
    """Annual drag (pct) of flattening every day: 2 sides/day."""
    return SIDES_PER_SEGMENTED_DAY * cost_bp_per_side / 1e4 * TRADING_DAYS * 100.0


def one_product(code, df):
    gap, intra, tot, mask, n_roll = split_legs(df)
    close = df["close"].to_numpy(dtype=float)
    r_all, _ = roll_adjusted_returns(close)
    adj = np.cumprod(1.0 + np.where(np.isfinite(r_all), r_all, 0.0))

    # signal at t is known at t's close; legs are consumed on t+1
    sig = np.zeros(len(adj))
    if len(adj) > MOM_LOOKBACK:
        m = adj[MOM_LOOKBACK:] - adj[:-MOM_LOOKBACK]
        sig[MOM_LOOKBACK:] = np.sign(np.where(np.isfinite(m), m, 0.0))
    s = np.roll(sig, 1)
    s[0] = 0.0

    g_raw = s * gap
    i_raw = s * intra
    c_raw = s * tot

    rows = {}
    for name, r in (("overnight_gross", g_raw), ("intraday_gross", i_raw), ("continuous_gross", c_raw)):
        ann, t, n = ann_t(r)
        rows[name] = {"ann_pct": ann, "t": t, "n": n}

    # segmented (overnight-only / intraday-only) must flatten daily: 2 sides/day,
    # paid only on days the book is actually held (|s|==1)
    held = float(np.mean(np.abs(s) > 0))
    costs = []
    for cbp in COST_BP:
        drag = segmented_cost_ann(cbp) * held
        costs.append({
            "cost_bp_per_side": cbp,
            "overnight_net_ann_pct": round(rows["overnight_gross"]["ann_pct"] - drag, 4),
            "intraday_net_ann_pct": round(rows["intraday_gross"]["ann_pct"] - drag, 4),
            "drag_ann_pct": round(drag, 4),
        })

    # continuous book: pays only when the signal flips
    flips = int(np.sum(np.abs(np.diff(s)) > 0))
    flip_rate = flips / max(len(s) - 1, 1)
    cont_costs = []
    for cbp in COST_BP:
        drag = 2 * cbp / 1e4 * TRADING_DAYS * 100.0 * flip_rate
        cont_costs.append({
            "cost_bp_per_side": cbp,
            "continuous_net_ann_pct": round(rows["continuous_gross"]["ann_pct"] - drag, 4),
            "drag_ann_pct": round(drag, 4),
        })

    # unconditional split (no signal): the unconditional fact, for comparison
    ug_ann, ug_t, _ = ann_t(gap)
    ui_ann, ui_t, _ = ann_t(intra)

    return {
        "code": code,
        "bars": int(len(df)),
        "first_bar": str(df.index[0].date()),
        "last_bar": str(df.index[-1].date()),
        "roll_bars_zeroed": n_roll,
        "held_share": round(held, 4),
        "sig_flip_rate": round(flip_rate, 4),
        "unconditional": {
            "overnight_ann_pct": ug_ann, "overnight_t": ug_t,
            "intraday_ann_pct": ui_ann, "intraday_t": ui_t,
        },
        "unconditional_yearly": {
            "overnight": yearly(gap, df.index),
            "intraday": yearly(intra, df.index),
        },
        "tsmom20": rows,
        "segmented_cost": costs,
        "continuous_cost": cont_costs,
    }


def pool_legs(panel):
    """Cross-product equal-weight pool of the three legs, on each day's available set."""
    acc = {"gap": {}, "intra": {}, "tot": {}}
    for code, df in panel.items():
        gap, intra, tot, mask, _ = split_legs(df)
        close = df["close"].to_numpy(dtype=float)
        r_all, _ = roll_adjusted_returns(close)
        adj = np.cumprod(1.0 + np.where(np.isfinite(r_all), r_all, 0.0))
        sig = np.zeros(len(adj))
        if len(adj) > MOM_LOOKBACK:
            m = adj[MOM_LOOKBACK:] - adj[:-MOM_LOOKBACK]
            sig[MOM_LOOKBACK:] = np.sign(np.where(np.isfinite(m), m, 0.0))
        s = np.roll(sig, 1)
        s[0] = 0.0
        for i, d in enumerate(df.index):
            acc["gap"].setdefault(d, []).append(s[i] * gap[i])
            acc["intra"].setdefault(d, []).append(s[i] * intra[i])
            acc["tot"].setdefault(d, []).append(s[i] * tot[i])
    out = {}
    for k in acc:
        dates = sorted(acc[k])
        r = np.array([float(np.mean(acc[k][d])) for d in dates])
        out[k] = {"ann_pct": ann_t(r)[0], "t": ann_t(r)[1], "n": ann_t(r)[2],
                  "first": str(dates[0].date()) if dates else None,
                  "last": str(dates[-1].date()) if dates else None,
                  "width_median": int(np.median([len(acc[k][d]) for d in dates])) if dates else 0,
                  "yearly": yearly(r, pd.DatetimeIndex(dates)) if dates else {}}
    return out


def cross_check_etf(code, path):
    """Same split on the cash wrapper, so a futures-only pattern cannot be mistaken
    for an asset-class one. No rolls here; the mask instead catches ex-dividend
    gaps, which are disclosed by count rather than hidden."""
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path)
    if df.empty or "close" not in df or "open" not in df:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates("date").set_index("date").sort_index()
    df = df[["open", "close"]].astype(float)
    df = df[(df["close"] > 0) & (df["open"] > 0)]
    if len(df) < MIN_BARS:
        return None
    gap, intra, tot, mask, n_ev = split_legs(df)
    return {
        "code": code,
        "source": os.path.relpath(path, ROOT).replace("\\", "/"),
        "bars": int(len(df)),
        "first_bar": str(df.index[0].date()),
        "last_bar": str(df.index[-1].date()),
        "mask_bars_zeroed": n_ev,
        "overnight_ann_pct": ann_t(gap)[0], "overnight_t": ann_t(gap)[1],
        "intraday_ann_pct": ann_t(intra)[0], "intraday_t": ann_t(intra)[1],
        "total_ann_pct": ann_t(tot)[0],
        "yearly_intraday": yearly(intra, df.index),
    }


def spread_probe(fut, etf):
    """Mechanism probe, not a verdict: if the futures leg and its cash wrapper split
    with OPPOSITE signs on the same clock, the difference is the basis change by
    session. A negative intraday spread (futures weaker than cash during the day)
    plus a positive overnight spread means the discount widens intraday and closes
    overnight -- the basis-reversion timing story. Printed as a probe so nobody
    reads it as a tested rule."""
    j = pd.DataFrame({
        "fo": fut["open"], "fc": fut["close"],
        "eo": etf["open"], "ec": etf["close"],
    }).dropna()
    if len(j) < 250:
        return None
    _, mask = roll_adjusted_returns(j["fc"].to_numpy(dtype=float))
    j = j[~mask]
    fg = (j["fo"] / j["fc"].shift(1) - 1.0).fillna(0.0)
    fe = (j["fc"] / j["fo"] - 1.0).fillna(0.0)
    eg = (j["eo"] / j["ec"].shift(1) - 1.0).fillna(0.0)
    ei = (j["ec"] / j["eo"] - 1.0).fillna(0.0)
    dg, di = fg - eg, fe - ei
    return {
        "aligned_bars": int(len(j)),
        "first": str(j.index[0].date()), "last": str(j.index[-1].date()),
        "overnight_spread_ann_pct": ann_t(dg)[0], "overnight_spread_t": ann_t(dg)[1],
        "intraday_spread_ann_pct": ann_t(di)[0], "intraday_spread_t": ann_t(di)[1],
        "note": "futures minus cash, same clock; roll bars dropped",
    }


def run():
    panel = load_panel()
    if len(panel) < 5:
        print("FATAL: futures panel missing (need >=5 products)")
        return 2
    per = [one_product(c, df) for c, df in sorted(panel.items())]
    pool = pool_legs(panel)
    cross = [x for x in (
        cross_check_etf("518880", os.path.join(DATA, "daily", "sh518880.csv")),
        cross_check_etf("510300", os.path.join(DATA, "daily", "sh510300.csv")),
    ) if x]

    probes = {}
    for fcode, ecode, epath in (("IF", "510300", "sh510300.csv"),
                                ("AU", "518880", "sh518880.csv")):
        if fcode not in panel:
            continue
        ep = os.path.join(DATA, "daily", epath)
        if not os.path.exists(ep):
            continue
        edf = pd.read_csv(ep)
        edf["date"] = pd.to_datetime(edf["date"])
        edf = edf.drop_duplicates("date").set_index("date").sort_index()
        edf = edf[["open", "close"]].astype(float)
        p = spread_probe(panel[fcode], edf)
        if p:
            probes[f"{fcode}_vs_{ecode}"] = p
    last_bars = [p["last_bar"] for p in per]
    cutoff = max(last_bars)

    # verdict: gross split first, then the cost line
    g, i = pool["gap"]["ann_pct"], pool["intra"]["ann_pct"]
    gn = pool["gap"]["ann_pct"] - segmented_cost_ann(COST_BP[0])
    inn = pool["intra"]["ann_pct"] - segmented_cost_ann(COST_BP[0])
    if g is None or i is None:
        verdict = "NOT_ENOUGH_BARS"
    elif gn < 0 and inn < 0:
        verdict = "NO_HALF_SURVIVES_THE_DAILY_FLATTEN"
    elif g > i and gn > 0:
        verdict = "OVERNIGHT_HALF_SURVIVES"
    elif i > g and inn > 0:
        verdict = "INTRADAY_HALF_SURVIVES"
    else:
        verdict = "SPLIT_NOT_SEPARABLE"

    doc = {
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "machine": "bm-c",
        "kind": "pricing",
        "evidence_cutoff": cutoff,
        "question": "futures money: overnight vs intraday, and can either half pay for its own daily flatten",
        "not_a_repeat_of": "scripts/overnight_gap_census.py (A-share panel; no futures, no segmented cost)",
        "mom_lookback": MOM_LOOKBACK,
        "cost_ladder_bp_per_side": COST_BP,
        "sides_per_segmented_day": SIDES_PER_SEGMENTED_DAY,
        "segmented_drag_ann_pct": {str(c): round(segmented_cost_ann(c), 3) for c in COST_BP},
        "products": per,
        "pool": pool,
        "cross_check_cash_wrappers": cross,
        "spread_probes": probes,
        "reading_warnings": [
            "A futures leg and its cash wrapper split with OPPOSITE signs because the two instruments carry the same information on different clocks (AU trades a 21:00 night open; 518880 opens 09:30), not because one of them is wrong.",
            "The IF-vs-510300 spread is a ~6bp/day sawtooth: futures gain ~6bp overnight and give ~6bp back intraday, netting ~0. Read it as where the discount sits inside the day; do NOT read either leg's annualised number as that instrument's own drift.",
            "510300's intraday +18.2%/yr is a property of the ETF price path (open auction vs 15:00 close), not of the index: index_daily/sh000300.csv carries close only, so the index cannot be split here and nobody should quote the ETF number as index drift.",
        ],
        "verdict": verdict,
        "cutoff_per_product": {p["code"]: p["last_bar"] for p in per},
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"products={len(per)} cutoff={cutoff} verdict={verdict}")
    print(f"pool gross: overnight {g}% (t={pool['gap']['t']}) | intraday {i}% (t={pool['intra']['t']}) | continuous {pool['tot']['ann_pct']}%")
    print(f"segmented drag x1 = {segmented_cost_ann(COST_BP[0]):.2f}%/yr -> net overnight {gn:.2f}% / intraday {inn:.2f}%")
    print(f"wrote {OUT}")
    return 0


def selftest():
    ok = []
    # 1. decomposition identity on synthetic bars (incl. a roll bar)
    close = np.array([100.0, 102.0, 101.0, 130.0, 129.0])
    open_ = np.array([100.0, 101.5, 102.5, 104.0, 128.5])
    df = pd.DataFrame({"open": open_, "close": close},
                      index=pd.date_range("2020-01-01", periods=5, freq="D"))
    gap, intra, tot, mask, n_roll = split_legs(df)
    lhs = (1.0 + gap) * (1.0 + intra)
    rhs = 1.0 + tot
    ok.append(("identity", bool(np.allclose(lhs, rhs, rtol=1e-12, atol=1e-12))))
    ok.append(("roll detected", n_roll == 1 and bool(mask[3]) and gap[3] == 0.0))
    # the untouched bars still decompose exactly
    ok.append(("non-roll bars intact", bool(np.isclose(gap[1] * 0 + (open_[1] / close[0] - 1), gap[1], rtol=1e-12))))
    # 2. cost arithmetic: 2 sides/day at 1.5bp; anchor on the shared calendar
    #    constant so this leg cannot drift if TRADING_DAYS changes
    drag = segmented_cost_ann(1.5)
    expect = 2 * 1.5 / 1e4 * TRADING_DAYS * 100.0
    ok.append(("drag 1.5bp", abs(drag - expect) < 1e-9 and abs(expect - 7.32) < 1e-9))
    # 3. ann_t sanity: a flat zero series has t==0 and ann==0
    a, t, n = ann_t(np.zeros(300))
    ok.append(("flat zero", a == 0.0 and t == 0.0 and n == 300))
    # 4. signal is causal: sig at t uses only bars <= t, so shifting by one leaves the
    #    first MOM_LOOKBACK+1 legs untouched by future data
    rng = np.random.default_rng(7)
    r = rng.normal(0, 0.01, 400)
    adj = np.cumprod(1.0 + r)
    sig = np.zeros(len(adj))
    m = adj[MOM_LOOKBACK:] - adj[:-MOM_LOOKBACK]
    sig[MOM_LOOKBACK:] = np.sign(np.where(np.isfinite(m), m, 0.0))
    s = np.roll(sig, 1)
    s[0] = 0.0
    truncated = adj[:250]
    m2 = truncated[MOM_LOOKBACK:] - truncated[:-MOM_LOOKBACK]
    sig2 = np.zeros(len(truncated))
    sig2[MOM_LOOKBACK:] = np.sign(np.where(np.isfinite(m2), m2, 0.0))
    ok.append(("causal signal", bool(np.allclose(sig[:250], sig2, rtol=0, atol=0))))

    bad = [k for k, v in ok if not v]
    for k, v in ok:
        print(f"  [{'PASS' if v else 'FAIL'}] {k}")
    print(f"selftest {len(ok) - len(bad)}/{len(ok)}")
    return 0 if not bad else 3


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    sys.exit(run())
