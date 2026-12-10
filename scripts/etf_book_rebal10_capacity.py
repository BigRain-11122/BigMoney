"""Can the rebal=10 arm be bought at 2,000 万 / 5,000 万, or does the gate eat it?

r2726 wrote a preregistration card (`rebal10_capacity_at_capital`) and nobody
consumed it: `research/WORK-BANK.json` never grew a 29th item, so the supply face
keeps printing W1 RED ("no open question left") while the question sits on disk.
The card's own cost leg is already closed by `etf_book_lever_cost_truth` (rebal=10
pays 5.29 bp/side on its own tape, gate flips at 16.33 bp = 3.09x margin), so the
only arm still able to fail is capacity. This face buys that arm.

Question (verbatim from the card): at 2,000 万 and 5,000 万 of capital, with a
per-name single-order cap of 5% of that name's 20-day median traded value, does the
rebal=10 arm still earn at least the control arm (rebal=20) and at least 5% a year?

Mechanics (no second engine):

    cap(d)   = min_n amt_n(d) * pct / |dw_n|        P.rebalance_capacity
    scale(d) = cap(d) / gate  when cap < gate       the share of every intended
                                                    delta the gate actually bears
    held     <- held + scale * (target - held)      r2572 partial-fill book
    cost     = arm's own measured tape cost         rebal=20 -> 4.59 bp,
                                                    rebal=10 -> 5.29 bp
                                                    (etf_book_lever_cost_truth)

`amt` is already the 20-day median traded value (`P.build_universe`), so
`adv_window=20` is a property of the imported panel, not a choice made here.

Pre-declared criteria (frozen before the first run; a single failed leg closes the
arm honestly, it is not re-tuned):

    H1  cagr(rebal=10 | gate) >= cagr(rebal=20 | gate)     same capital, same gate
    H2  cagr(rebal=10 | gate) >= 5.0 %                     absolute floor
    H3  max per-name share of that name's ADV <= 5.0 %     construction, asserted
    H4  median fill days (1/scale) <= 3.0                  a lever that needs a month
                                                           is a brake, not a fill
    H5  paired daily-return difference, Newey-West t,
        two-sided p <= 0.05                                the gap is not noise

Verdict vocabulary (per capital, then combined):
    per capital:
        SURVIVES       H1..H5 all hold
        UNDECIDABLE    H1..H4 hold (point estimate beats the control) but H5 cannot
                       separate the two arms from noise
        FAILS          at least one of H1..H4 fails
    combined (the worse capital decides, but the 20M rung is the one the card is
    about, so a 20M UNDECIDABLE is never upgraded to a pass by 50M):
        ARM_SURVIVES_AT_BOTH_CAPITALS   20M SURVIVES, 50M SURVIVES
        ARM_SURVIVES_AT_20M_ONLY        20M SURVIVES, 50M FAILS
        ARM_UNDECIDABLE_AT_20M          20M UNDECIDABLE (50M reported alongside)
        ARM_DOES_NOT_SURVIVE            20M FAILS

Exploratory: one panel, one cutoff, N5 on R20, no adoption, not investment advice.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_walkforward_capacity as W
import etf_book_top5_pricing as P
import etf_book_capacity_partial_fill as PF

OUT_JSON = os.path.join(ROOT, "results", "etf_book_rebal10_capacity.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_REBAL10_CAPACITY.md")
SCHEMA = "etf_book_rebal10_capacity/v1"

N_HOLD = 5
CAPITALS = (2.0e7, 5.0e7)
PCT_ADV = 0.05                    # the card's max_share_of_adv
START = W.START
ARMS = (
    # (rebal, label, measured tape cost bp/side) -- etf_book_lever_cost_truth
    (20, "rebal20", 4.59),
    (10, "rebal10", 5.29),
)
CONTROL = "rebal20"
TREATED = "rebal10"
MIN_CAGR_PCT = 5.0
MAX_FILL_DAYS = 3.0
ALPHA = 0.05
NW_LAGS = 20
EPS = 1e-12

CRITERIA = {
    "card": "research/WORK-BANK-PROPOSAL-bm-c-r2726.json::rebal10_capacity_at_capital",
    "book": "bond-free (equity + commodity + convertible), n_hold=5, vol_target=0.08",
    "engine": "etf_walkforward_capacity.run_book (control) + "
              "etf_book_capacity_partial_fill.run_book_partial (gated), no re-implementation",
    "ruler": "P.rebalance_capacity on amt = 20-day median traded value; pct = %.2f" % PCT_ADV,
    "capitals_cny": list(CAPITALS),
    "cost_bp_side": {lbl: bp for _r, lbl, bp in ARMS},
    "H1_cagr_vs_control_pp": 0.0,
    "H2_min_cagr_pct": MIN_CAGR_PCT,
    "H3_share_of_adv_max": PCT_ADV,
    "H4_fill_days_max": MAX_FILL_DAYS,
    "H5_p": ALPHA,
    "H5_test": "paired daily return difference, Newey-West (lags=%d), two-sided" % NW_LAGS,
    "frozen": "written before the first run; the tape, the capital ladder and the "
              "charge are not tuned here",
}


# --------------------------------------------------------------------------- panel
def load_book():
    """Exactly `P.build_universe` -- the r2557/r2558/r2559 call chain, imported."""
    return P.build_universe()


# --------------------------------------------------------------------------- core
def run_arm(close, openp, amt, score, rebal, cost_bp, gate, pct=PCT_ADV,
            record=False):
    """Plain book when `gate` is 0, partial-fill book otherwise (r2572 engine)."""
    cost = float(cost_bp) / 1e4
    if not gate:
        c, t = W.run_book(close, openp, amt, score, rebal, N_HOLD, cost=cost,
                          start=START, record_trades=record)
        return c, t, []
    return PF.run_book_partial(close, openp, amt, score, rebal, N_HOLD, float(gate),
                               pct, cost=cost, start=START, record_trades=record)


def fill_days(partials):
    """1/scale = how many rebalances' worth of intended delta the gate bears per day."""
    ds = sorted(1.0 / p["scale"] for p in partials if p["scale"] > 0)
    if not ds:
        return {"n": 0, "median": 0.0, "p90": 0.0, "max": 0.0}
    a = np.asarray(ds, dtype=float)
    return {"n": int(a.size), "median": float(np.median(a)),
            "p90": float(np.quantile(a, 0.90)), "max": float(a.max())}


def max_name_share(close, openp, amt, score, rebal, gate, pct=PCT_ADV, nav_days=1):
    """Assertion leg for H3: the largest per-name order as a fraction of its own ADV.

    Replays the same gate decision list and checks `cap * delta_n / amt_n <= pct`
    for every name the rebalance actually trades, on every gate-binding bar.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    scored = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(START)]

    held = {}
    worst = 0.0
    worst_name = None
    worst_day = None
    n_binding_bars = 0
    for i in range(len(dates) - 1):
        d = dates[i]
        if i % rebal:
            continue
        s = scored.loc[d].dropna()
        if len(s) < N_HOLD:
            continue
        picks = list(s.nlargest(N_HOLD).index)
        w = {p: 1.0 / N_HOLD for p in picks}
        delta = {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                 for k in set(w) | set(held)}
        if d not in amt.index:
            held = dict(w)
            continue
        cap, binder = P.rebalance_capacity(amt.loc[d], delta, pct)
        if cap is None or cap >= gate:
            held = dict(w)
            continue
        n_binding_bars += 1
        scale = float(cap / gate)
        for k, dn in delta.items():
            if dn <= 1e-9:
                continue
            a = amt.at[d, k] if k in amt.columns else np.nan
            if not np.isfinite(a) or a <= 0:
                continue
            share = (gate * scale * dn) / a
            if share > worst:
                worst, worst_name, worst_day = float(share), str(k), str(pd.Timestamp(d).date())
        held = {k: held.get(k, 0.0) + scale * (w.get(k, 0.0) - held.get(k, 0.0))
                for k in set(w) | set(held)}
        held = {k: v for k, v in held.items() if abs(v) > 1e-12}
    return {"max_share": worst, "name": worst_name, "day": worst_day,
            "binding_bars": n_binding_bars}


def newey_west_p(diff, lags=NW_LAGS):
    """Two-sided p for mean(diff) != 0 with Bartlett kernel and lag truncation."""
    x = np.asarray(diff, dtype=float)
    x = x[np.isfinite(x)]
    n = x.size
    if n < max(10, lags + 2):
        return {"n": int(n), "mean": None, "t": None, "p": None}
    mu = float(x.mean())
    e = x - mu
    s2 = float((e * e).sum()) / n
    var = s2
    for L in range(1, int(lags) + 1):
        w = 1.0 - L / (lags + 1.0)
        var += 2.0 * w * float((e[L:] * e[:-L]).sum()) / n
    if var <= 0:
        return {"n": int(n), "mean": mu, "t": None, "p": None}
    se = np.sqrt(var / n)
    t = mu / se
    # normal approximation is honest at n ~ 1.6k
    from math import erfc, sqrt
    p = erfc(abs(t) / sqrt(2.0))
    return {"n": int(n), "mean": mu, "t": float(t), "p": float(p)}


def cagr_pct(curve):
    st = A.stats2(curve, "x")
    v = st.get("cagr")
    return None if v is None else float(v) * 100.0


def curve_diff(a, b):
    """Paired daily differences on the common index (a - b)."""
    j = a.index.intersection(b.index)
    return (a.reindex(j).pct_change() - b.reindex(j).pct_change()).dropna()


# --------------------------------------------------------------------------- selftest
def _synth(n_names=8, n_bars=260):
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    cols = ["S%02d" % i for i in range(n_names)]
    ret = rng.normal(0.0004, 0.012, size=(n_bars, n_names))
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + ret, axis=0), index=idx, columns=cols)
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(np.full((n_bars, n_names), 2.0e8), index=idx, columns=cols)
    score = pd.DataFrame(rng.normal(size=(n_bars, n_names)), index=idx, columns=cols)
    return close, openp, amt, score


def selftest():
    fails = []

    def ok(cond, name):
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    # L1: gate=0 must reproduce the plain book bit for bit (r2572 identity)
    close, openp, amt, score = _synth()
    c0, t0 = W.run_book(close, openp, amt, score, 20, N_HOLD, cost=0.000459,
                        start=START, record_trades=True)
    cp0, tp0, pp0 = run_arm(close, openp, amt, score, 20, 4.59, 0.0)
    ok(float((c0 - cp0).abs().max()) == 0.0, "L1 gate=0 equals the plain engine")

    # L2: an unattainable gate must leave a visible cash weight (not silently invested)
    cp1, tp1, pp1 = run_arm(close, openp, amt, score, 20, 4.59, 1.0e8, record=True)
    cash = [t["cash_w"] for t in tp1] or [0.0]
    ok(max(cash) > 0.0, "L2 gated arm carries cash")

    # L3: a gate small enough to be met must be a no-op (partials empty)
    cp2, tp2, pp2 = run_arm(close, openp, amt, score, 20, 4.59, 1.0e5)
    ok(len(pp2) == 0, "L3 gate below capacity binds nothing")
    ok(float((c0 - cp2).abs().max()) == 0.0, "L3b gate below capacity equals plain")

    # L4: fill_days is the reciprocal of scale, and a full fill reads 1 day
    ok(abs(fill_days([])["median"] - 0.0) < EPS, "L4 empty partials -> 0 days")
    ok(abs(fill_days([{"scale": 0.5}])["median"] - 2.0) < 1e-12,
       "L4b scale 0.5 -> 2 days")

    # L5: H3 arithmetic -- cap*pct/delta is the binding share by construction
    row = pd.Series({"A": 1.0e8, "B": 2.0e8})
    cap, binder = P.rebalance_capacity(row, {"A": 0.1, "B": 0.1}, 0.05)
    ok(abs(cap - 5.0e7) < 1.0, "L5 capacity = amt*pct/delta, binder is the tighter name")
    ok(binder == "A", "L5b binder is the tight name")

    # L6: Newey-West p is ~1 on white noise and tiny on a constant shift
    rng = np.random.default_rng(11)
    nw0 = newey_west_p(rng.normal(0.0, 0.01, size=2000))
    nw1 = newey_west_p(np.full(2000, 0.001))
    ok(nw0["p"] is not None and nw0["p"] > 0.05, "L6 white noise not significant")
    ok(nw1["p"] is not None and nw1["p"] < 1e-6, "L6b constant shift significant")

    # L7: curve_diff is a difference of returns, not of levels
    idx = pd.bdate_range("2021-01-01", periods=5)
    a = pd.Series([1.0, 1.1, 1.21, 1.331, 1.4641], index=idx)
    b = pd.Series([1.0, 1.0, 1.0, 1.0, 1.0], index=idx)
    d = curve_diff(a, b)
    ok(len(d) == 4 and abs(d.iloc[0] - 0.1) < 1e-12, "L7 diff is return arithmetic")

    # L8: cagr_pct reads percent, not a fraction (r1292 unit family)
    idx8 = pd.bdate_range("2022-01-03", periods=253)
    growth = 1.1 ** (1.0 / 252.0) - 1.0
    known = pd.Series(100.0 * (1.0 + growth) ** np.arange(253), index=idx8)
    days8 = (idx8[-1] - idx8[0]).days
    want8 = (1.1 ** (365.25 / days8) - 1) * 100.0
    ok(abs(cagr_pct(known) - want8) < 0.01, "L8 cagr reads percent, not a fraction")

    # L9: a stricter ruler (smaller pct) can never raise capacity
    c5, _ = P.rebalance_capacity(row, {"A": 0.1, "B": 0.1}, 0.05)
    c1, _ = P.rebalance_capacity(row, {"A": 0.1, "B": 0.1}, 0.01)
    ok(c1 < c5, "L9 tighter participation lowers capacity")

    # L10: verdict ladder is monotone in capital (surviving 50M implies 20M)
    ok(_verdict(True, True) == "ARM_SURVIVES_AT_BOTH_CAPITALS", "L10 verdict both")
    ok(_verdict(True, False) == "ARM_SURVIVES_AT_20M_ONLY", "L10b verdict 20M only")
    ok(_verdict(False, False) == "ARM_DOES_NOT_SURVIVE", "L10c verdict fails")
    ok(_verdict(False, False, True) == "ARM_UNDECIDABLE_AT_20M",
       "L10d a 20M undecidable is never upgraded by 50M")

    total = 17
    if fails:
        print("\nselftest FAILURES %d/%d: %s" % (len(fails), total, fails))
        return 1
    print("\nselftest %d/%d PASS" % (total, total))
    return 0


def _verdict(ok20, ok50, undecidable20=False):
    if ok20 and ok50:
        return "ARM_SURVIVES_AT_BOTH_CAPITALS"
    if ok20 and not ok50:
        return "ARM_SURVIVES_AT_20M_ONLY"
    if undecidable20:
        return "ARM_UNDECIDABLE_AT_20M"
    return "ARM_DOES_NOT_SURVIVE"


# --------------------------------------------------------------------------- build
def build(curves=None):
    t0 = time.time()
    if curves is None:
        close, openp, amt, score, n_flip = load_book()
        panel = {"symbols": int(close.shape[1]), "bars": int(close.shape[0]),
                 "flip_prints_repaired": int(n_flip),
                 "last_bar": str(pd.Timestamp(close.index.max()).date())}
    else:
        close, openp, amt, score = curves
        panel = {"symbols": int(close.shape[1]), "bars": int(close.shape[0]),
                 "flip_prints_repaired": 0,
                 "last_bar": str(pd.Timestamp(close.index.max()).date())}
    cutoff = panel["last_bar"]

    # plain (no gate) reference per arm -- every retention is read against its own arm
    plain = {}
    for rebal, label, bp in ARMS:
        c, _t, _p = run_arm(close, openp, amt, score, rebal, bp, 0.0)
        plain[label] = {"cagr_pct": cagr_pct(c), "curve": c}
        print("%s plain cagr %.4f%%" % (label, plain[label]["cagr_pct"] or 0.0), flush=True)

    # gated ladders
    gated = {}
    for rebal, label, bp in ARMS:
        rows = []
        for cap_cny in CAPITALS:
            c, t, part = run_arm(close, openp, amt, score, rebal, bp, cap_cny,
                                 record=True)
            st = A.stats2(c, "%s_%g" % (label, cap_cny))
            cash = [x["cash_w"] for x in t] or [0.0]
            rows.append({
                "capital_cny": float(cap_cny),
                "cagr_pct": cagr_pct(c),
                "sharpe": st.get("sharpe"),
                "maxdd_pct": None if st.get("maxdd") is None else float(st["maxdd"]) * 100.0,
                "retention_vs_plain": (cagr_pct(c) / plain[label]["cagr_pct"])
                if plain[label]["cagr_pct"] else None,
                "n_partial_rebalances": len(part),
                "avg_cash_w": float(np.mean(cash)),
                "max_cash_w": float(np.max(cash)),
                "fill_days": fill_days(part),
                "curve": c,
            })
            print("%s @ %s: cagr %.4f%% partials %d fill_days(med) %.2f"
                  % (label, cap_cny, rows[-1]["cagr_pct"] or 0.0, len(part),
                     rows[-1]["fill_days"]["median"]), flush=True)
        gated[label] = rows

    # H3 assertion leg on the treated arm (the one being admitted)
    h3 = {}
    for cap_cny in CAPITALS:
        h3["%g" % cap_cny] = max_name_share(
            close, openp, amt, score, dict((l, r) for r, l, _ in ARMS)[TREATED], cap_cny)

    # per-capital judgement
    judgement = []
    for i, cap_cny in enumerate(CAPITALS):
        a = gated[TREATED][i]
        b = gated[CONTROL][i]
        diff = curve_diff(a["curve"], b["curve"])
        nw = newey_west_p(diff)
        leg = {
            "capital_cny": float(cap_cny),
            "cagr_treated_pct": a["cagr_pct"],
            "cagr_control_pct": b["cagr_pct"],
            "H1_gap_pp": (a["cagr_pct"] - b["cagr_pct"])
            if (a["cagr_pct"] is not None and b["cagr_pct"] is not None) else None,
            "H1_pass": bool(a["cagr_pct"] is not None and b["cagr_pct"] is not None
                            and a["cagr_pct"] >= b["cagr_pct"]),
            "H2_pass": bool(a["cagr_pct"] is not None and a["cagr_pct"] >= MIN_CAGR_PCT),
            "H3_max_share": h3["%g" % cap_cny]["max_share"],
            "H3_pass": bool(h3["%g" % cap_cny]["max_share"] <= PCT_ADV + 1e-9),
            "H4_median_fill_days": a["fill_days"]["median"],
            "H4_pass": bool(a["fill_days"]["median"] <= MAX_FILL_DAYS),
            "H5": nw,
            "H5_pass": bool(nw["p"] is not None and nw["p"] <= ALPHA),
            "retention_treated": a["retention_vs_plain"],
            "retention_control": b["retention_vs_plain"],
            "avg_cash_treated": a["avg_cash_w"],
            "avg_cash_control": b["avg_cash_w"],
        }
        leg["pass"] = all(leg[k] for k in
                          ("H1_pass", "H2_pass", "H3_pass", "H4_pass", "H5_pass"))
        leg["point_estimate_ok"] = all(leg[k] for k in
                                       ("H1_pass", "H2_pass", "H3_pass", "H4_pass"))
        leg["capital_verdict"] = ("SURVIVES" if leg["pass"] else
                                  ("UNDECIDABLE" if leg["point_estimate_ok"] else "FAILS"))
        judgement.append(leg)

    ok20 = judgement[0]["pass"]
    ok50 = judgement[1]["pass"]
    und20 = judgement[0]["capital_verdict"] == "UNDECIDABLE"
    verdict = _verdict(ok20, ok50, und20)

    # strip curves from the published copy
    for label in gated:
        for row in gated[label]:
            row.pop("curve", None)
    for label in plain:
        plain[label].pop("curve", None)

    out = {
        "schema": SCHEMA,
        "script": "scripts/etf_book_rebal10_capacity.py",
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": cutoff,
        "machine": "bm-c",
        "criteria": CRITERIA,
        "panel": panel,
        "plain": plain,
        "gated": gated,
        "H3_assertion": h3,
        "judgement": judgement,
        "verdict": verdict,
        "honest": [
            "one panel, one cutoff, N5 on R20 -- not a family sweep",
            "the gate is modeled as a proportional partial fill (r2572); a real desk "
            "may cross, work the order, or pay impact instead",
            "cost is each arm's own measured tape cost, not a stress multiple",
            "H5 tests whether the two arms differ at all; a significant gap does not "
            "say which one is right for the desk",
            "no ticket, no adoption, not investment advice",
        ],
        "elapsed_sec": round(time.time() - t0, 1),
    }
    return out


# --------------------------------------------------------------------------- render
def render(out):
    j = out["judgement"]
    lines = []
    lines.append("# rebal=10 这条臂买得进 2,000 万 / 5,000 万吗（r2735）")
    lines.append("")
    lines.append("证据截止 **%s** · 生成 %s · 判词 **%s**"
                 % (out["evidence_cutoff"], out["generated"], out["verdict"]))
    lines.append("")
    lines.append("## 为什么量这个")
    lines.append("")
    lines.append("r2726 写下这张预注册卡后没人消费（`research/WORK-BANK.json` 至今 28 张），"
                 "供给面因此一直红着「无题可取」。成本那条腿已经结案：rebal=10 在"
                 "自己的磁带上付 **5.29 bp/边**，门要 **16.33 bp** 才翻，余量 3.09 倍。"
                 "剩下唯一能失败的是容量。")
    lines.append("")
    lines.append("## 读数（同池等权无关，比较的是两臂自己）")
    lines.append("")
    lines.append("| 本金 | rebal=10 净年化 | rebal=20 控制臂 | 差 (pp) | 现金权重 | 中位成交天数 |")
    lines.append("|---|---|---|---|---|---|")
    for row in j:
        gap = row["H1_gap_pp"]
        lines.append("| %s | %.2f%% | %.2f%% | %+.2f | %.1f%% | %.2f |"
                     % (_cny(row["capital_cny"]),
                        row["cagr_treated_pct"] or 0.0,
                        row["cagr_control_pct"] or 0.0,
                        gap if gap is not None else 0.0,
                        row["avg_cash_treated"] * 100.0,
                        row["H4_median_fill_days"]))
    lines.append("")
    lines.append("## 五条判据逐条")
    lines.append("")
    lines.append("| 本金 | H1 不输控制臂 | H2 ≥5% | H3 单名≤5% ADV | H4 中位≤3天 | H5 差异非噪声 | 结论 |")
    lines.append("|---|---|---|---|---|---|---|")
    for row in j:
        lines.append("| %s | %s | %s | %s (%.3f%%) | %s | %s (p=%.3f) | %s |"
                     % (_cny(row["capital_cny"]),
                        _tick(row["H1_pass"]), _tick(row["H2_pass"]),
                        _tick(row["H3_pass"]), row["H3_max_share"] * 100.0,
                        _tick(row["H4_pass"]),
                        _tick(row["H5_pass"]),
                        (row["H5"]["p"] if row["H5"]["p"] is not None else float("nan")),
                        "过" if row["pass"] else "不过"))
    lines.append("")
    lines.append("## 限制（照实写）")
    lines.append("")
    for h in out["honest"]:
        lines.append("- %s" % h)
    lines.append("")
    return "\n".join(lines)


def _cny(x):
    return "%.0f 万" % (float(x) / 1e4)


def _tick(b):
    return "✅" if b else "❌"


# --------------------------------------------------------------------------- check
def check(path=OUT_JSON):
    if not os.path.exists(path):
        print("STALE: no published face at %s" % path)
        return 1
    pub = json.load(open(path, encoding="utf-8"))
    close, openp, amt, score, _n = load_book()
    cutoff = str(pd.Timestamp(close.index.max()).date())
    if pub.get("evidence_cutoff") != cutoff:
        print("STALE: face cutoff %s, panel %s" % (pub.get("evidence_cutoff"), cutoff))
        return 1
    fresh = build(curves=(close, openp, amt, score))
    worst = 0.0
    for a, b in zip(fresh["judgement"], pub.get("judgement") or []):
        for k in ("cagr_treated_pct", "cagr_control_pct", "H1_gap_pp",
                  "H4_median_fill_days", "H3_max_share"):
            if a.get(k) is None or b.get(k) is None:
                continue
            worst = max(worst, abs(float(a[k]) - float(b[k])))
    if fresh["verdict"] != pub.get("verdict"):
        print("CHECK FAILED: verdict %s -> %s" % (pub.get("verdict"), fresh["verdict"]))
        return 1
    if worst > 0.01:
        print("CHECK FAILED: drift %.6f > 0.01" % worst)
        return 1
    print("CHECK OK verdict=%s worst_drift=%.6f cutoff=%s"
          % (fresh["verdict"], worst, cutoff))
    return 0


# --------------------------------------------------------------------------- main
def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv:
        return check()
    out = build()
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(render(out))
    print("verdict %s -> %s" % (out["verdict"], OUT_JSON))
    return 0


if __name__ == "__main__":
    sys.exit(main())
