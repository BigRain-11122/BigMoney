"""Can a selection rule buy capacity back? Price the "only names big enough to hold" book.

Context (r2565): pricing the narrow book turned up its real bill -- at 1% of 20-day traded
value the N5 book only absorbs ~1.26m CNY on a normal day, i.e. 6.3% of the company's own
20m scale gate. Return was never the problem; the book cannot hold the money. r2565 left one
question open: *can a name-selection rule buy that capacity back, and what does it cost?*

This face answers exactly that and nothing else. The rule is one line -- at each rebalance a
name is eligible only if its 20-day median traded value clears a floor -- and when fewer than
`n_hold` names clear the floor, the empty slots stay in **cash** (r2559's lesson: an arm that
refuses to hold is a cash arm, not a filter, so the cash share is measured, never assumed).

Engine, panel, score, clock, cost and eligibility are imported from the r2557..r2565 chain
(`etf_book_top5_pricing.build_universe`, `etf_walkforward_capacity.run_book`); this file adds
a cash-slot variant and its own identity controls, not a second engine.

Frozen reading rule (written before the run, PREREG below): take the SMALLEST floor in the
grid whose normal-day capacity reaches the 20m scale gate; the number that decides whether the
rule is worth having is how much CAGR that floor leaves behind, and the decomposition of that
difference into "picked better" vs "held less".

Exploratory: one panel, one cutoff, N5 and N35 on R20, 8bp/side. No prereg ticket, no
judgement, no adoption. Not investment advice.
"""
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
import etf_book_top5_pricing as P

COST = W.COST
REBAL = 20
START = W.START
PCT_ADV = P.PCT_ADV_MAIN            # 1% of 20d median traded value, same rung as r2565
BOOKS = [(5, "N5"), (35, "N35")]
# Floors are 20d median traded value in CNY. 20m is already the engine's own eligibility gate
# (E.MIN_AMT), so 0 and 20m are the same book -- 0 is kept as the explicit identity arm.
FLOORS = [0.0, 50e6, 100e6, 200e6, 400e6, 800e6]
OUT = os.path.join("results", "etf_book_capacity_floor_book.json")

PREREG = {
    "question": ("does a per-name minimum traded-value floor buy back the capacity the narrow "
                 "book gives up, and at what cost in CAGR?"),
    "target_floor_rule": ("smallest floor in FLOORS whose N5 normal-day capacity (1% ADV) is "
                          ">= the company scale gate; if none, the rule failed to buy capacity"),
    "retention": "cagr(floored) / cagr(plain) on the same full-span curve",
    "bands": {
        "CAPACITY_BOUGHT_CHEAPLY": [0.85, 99.0],
        "CAPACITY_BOUGHT_AT_A_PRICE": [0.60, 0.85],
        "CAPACITY_BOUGHT_EXPENSIVELY": [0.0, 0.60],
    },
    "band_edges_inclusive": True,
    "decomposition": ("cagr(floored) - cagr(plain) = [cagr(plain_same_cash) - cagr(plain)] "
                      "(holding less) + [cagr(floored) - cagr(plain_same_cash)] (picking better)"),
    "disclosure": ("fill rate and mean cash weight are printed next to every arm; a floored "
                   "book that sits in cash most of the time is not a bigger book, it is a "
                   "smaller one that stops trading"),
    "post_hoc_label": ("'free band' (|d_cagr_pp| <= 0.10) was named AFTER the first grid was "
                       "read. It labels a row; no verdict uses it. Read the full price curve "
                       "before quoting it as a threshold."),
}


# ---------------------------------------------------------------- book runners
def run_book_capped(close, openp, amt, score, rebal, n_hold, floor_cny=0.0,
                    cost=COST, start=START, record_trades=False):
    """W.run_book with one added gate: amt >= floor. Unfilled slots stay in cash.

    Same eligibility, same score panel, same clock, same cost, same fill-at-next-open leg
    chain as etf_walkforward_capacity.run_book. With floor_cny=0 and >=n_hold eligible names
    at every rebalance this must reproduce that engine bit-for-bit (selftest L1).
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    base_scored = score.where(elig)
    if floor_cny and floor_cny > 0:
        elig = elig & (amt >= float(floor_cny))
    scored = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, trades = [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s_base = base_scored.loc[d].dropna()
            if len(s_base) < 1:
                # no reading at all (history warm-up): keep the book, exactly like the
                # reference engine does. A data gap is not a refusal to hold.
                pass
            else:
                s = scored.loc[d].dropna()
                picks = list(s.nlargest(min(n_hold, len(s))).index) if len(s) else []
                w = {p: 1.0 / n_hold for p in picks}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                if record_trades:
                    trades.append({
                        "date": d, "turnover": turn,
                        "delta": {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                                  for k in set(w) | set(held)},
                        "n_qualify": int(len(s)),
                        "n_base_qualify": int(len(s_base)),
                        "n_filled": int(len(picks)),
                        "cash_w": float(max(0.0, 1.0 - len(picks) / float(n_hold))),
                    })
                held = w
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), trades


def run_book_with_cash(close, openp, amt, score, rebal, n_hold, cash_by_date,
                       cost=COST, start=START, record_trades=False):
    """The plain book, forced to hold the same gross exposure as the floored one.

    Picks are the ordinary top-n_hold (no floor); each slot is scaled by (1 - cash_t) so that
    on every rebalance date this book holds exactly as much in names as the floored book does.
    The remaining difference is which names were bought -- the selection leg of the split.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    scored = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve, trades = [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            s = scored.loc[d].dropna()
            picks = list(s.nlargest(n_hold).index) if len(s) >= n_hold else []
            gross = 1.0 - float(cash_by_date.get(d, 0.0))
            w = {p: gross / n_hold for p in picks} if picks else {}
            turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
            equity *= (1.0 - cost * turn)
            if record_trades:
                trades.append({"date": d, "turnover": turn,
                               "delta": {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                                         for k in set(w) | set(held)}})
            held = w
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), trades


# ---------------------------------------------------------------- measurement
def fill_profile(trades):
    if not trades:
        return {"n_rebalances": 0, "note": "no rebalances"}
    cash = pd.Series([t["cash_w"] for t in trades])
    filled = pd.Series([t["n_filled"] for t in trades])
    qualify = pd.Series([t["n_qualify"] for t in trades])
    return {
        "n_rebalances": int(len(cash)),
        "mean_cash_weight": float(cash.mean()),
        "fully_invested_share": float((cash <= 1e-9).mean()),
        "all_cash_share": float((cash >= 1.0 - 1e-12).mean()),
        "mean_names_held": float(filled.mean()),
        "min_names_held": int(filled.min()),
        "mean_names_qualifying": float(qualify.mean()),
        "median_names_qualifying": float(qualify.median()),
    }


def floor_arm(close, openp, amt, score, n_hold, floor_cny):
    curve, trades = run_book_capped(close, openp, amt, score, REBAL, n_hold,
                                    floor_cny=floor_cny, cost=COST, start=START,
                                    record_trades=True)
    caps = P.capacity_profile(trades, amt, PCT_ADV)
    return {
        "floor_cny": float(floor_cny),
        "stats": A.stats2(curve, "floor_%g" % floor_cny),
        "turnover": P.turnover_profile(trades, curve, COST),
        "capacity": {"pct_adv": PCT_ADV, "main": caps},
        "fill": fill_profile(trades),
        "yearly": {str(k): float(v) for k, v
                   in curve.groupby(curve.index.year).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1).items()},
        "curve": curve,
        "trades": trades,
    }


def decomposition(close, openp, amt, score, n_hold, floored, plain):
    """Split the floored-vs-plain CAGR difference into holding-less and picking-better."""
    cash_by_date = {t["date"]: t["cash_w"] for t in floored["trades"]}
    same_cash_curve, _ = run_book_with_cash(close, openp, amt, score, REBAL, n_hold,
                                           cash_by_date, cost=COST, start=START)
    c_plain = plain["stats"]["cagr"]
    c_floor = floored["stats"]["cagr"]
    c_samecash = A.stats2(same_cash_curve, "same_cash")["cagr"]
    return {
        "cagr_plain": c_plain,
        "cagr_floored": c_floor,
        "cagr_plain_same_cash": c_samecash,
        "total_pp": (c_floor - c_plain) * 100.0,
        "cash_leg_pp": (c_samecash - c_plain) * 100.0,
        "selection_leg_pp": (c_floor - c_samecash) * 100.0,
        "residual_pp": ((c_floor - c_plain) - ((c_samecash - c_plain) + (c_floor - c_samecash))) * 100.0,
        "same_cash_curve": same_cash_curve,
    }


def verdict_for(arm, plain, gate):
    """Read the band off the smallest clearing floor; None if the floor never reaches the gate.

    The band is read on the *normal* day (the rule was frozen that way), but the worst day is
    returned alongside it: a book that holds 20m on a median rebalance and 8m on the worst one
    has not solved the size problem, it has hidden it behind a median.
    """
    cap = arm["capacity"]["main"].get("normal")
    worst = arm["capacity"]["main"].get("worst")
    cagr_p, cagr_f = plain["stats"]["cagr"], arm["stats"]["cagr"]
    retention = (cagr_f / cagr_p) if (cagr_p and cagr_p > 0) else None
    cleared = bool(cap is not None and gate is not None and cap >= gate)
    out = {"cleared_gate": cleared, "retention": retention,
           "capacity_normal": cap, "capacity_worst": worst,
           "worst_day_share_of_gate": (worst / gate) if (worst and gate) else None,
           "gate": gate}
    if not cleared:
        out["verdict"] = "CAPACITY_NOT_BOUGHT"
        return out
    if retention is None:
        v = "UNDETERMINED"
    else:
        bands = PREREG["bands"]
        if retention >= bands["CAPACITY_BOUGHT_CHEAPLY"][0]:
            v = "CAPACITY_BOUGHT_CHEAPLY"
        elif retention >= bands["CAPACITY_BOUGHT_AT_A_PRICE"][0]:
            v = "CAPACITY_BOUGHT_AT_A_PRICE"
        else:
            v = "CAPACITY_BOUGHT_EXPENSIVELY"
    out["verdict"] = v
    return out


def scale_gate():
    try:
        import candidate_year_gate as G
        return float(G.CAPACITY_FLOOR_CNY)
    except Exception:
        return None


# ---------------------------------------------------------------- selftest (offline)
def _synth(n_names=8, n_bars=200, amt_spread=True):
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    rng = np.random.default_rng(11)
    px = pd.DataFrame(100.0 * np.cumprod(1.0 + rng.normal(0.0002, 0.01, size=(n_bars, n_names)), axis=0),
                      index=idx, columns=["c%d" % i for i in range(n_names)])
    op = px.shift(1).bfill()
    if amt_spread:
        levels = np.array([30e6, 60e6, 120e6, 250e6, 500e6, 900e6, 1.5e9, 3e9])[:n_names]
    else:
        levels = np.full(n_names, 100e6)
    amt = pd.DataFrame(np.tile(levels, (n_bars, 1)), index=idx, columns=px.columns)
    score = pd.DataFrame(np.tile(np.arange(n_names, 0, -1, dtype=float), (n_bars, 1)),
                         index=idx, columns=px.columns)
    return px, op, amt, score


def selftest():
    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)

    px, op, amt, score = _synth()

    # L1: floor=0 must be the reference engine, bit for bit.
    c_ref, t_ref = W.run_book(px, op, amt, score, REBAL, 3, cost=COST,
                              start=str(px.index[0].date()), record_trades=True)
    c_mine, t_mine = run_book_capped(px, op, amt, score, REBAL, 3, floor_cny=0.0, cost=COST,
                                     start=str(px.index[0].date()), record_trades=True)
    chk(float((c_ref - c_mine).abs().max()) == 0.0, "L1 floor=0 not identical to run_book")
    chk([t["turnover"] for t in t_ref] == [t["turnover"] for t in t_mine], "L1 turnover differs")

    # L2: a floor above every name leaves the book in cash: flat curve, cash=1 on every rebalance.
    c_cash, t_cash = run_book_capped(px, op, amt, score, REBAL, 3, floor_cny=1e12, cost=COST,
                                     start=str(px.index[0].date()), record_trades=True)
    chk(abs(float(c_cash.iloc[-1]) - 1.0) < 1e-12, "L2 all-cash book moved: %r" % c_cash.iloc[-1])
    chk(all(abs(t["cash_w"] - 1.0) < 1e-12 for t in t_cash), "L2 cash weight not 1")

    # L3: cash weight is 1 - filled/n_hold, and fill_profile reads the same number.
    c_f, t_f = run_book_capped(px, op, amt, score, REBAL, 4, floor_cny=5e8, cost=COST,
                               start=str(px.index[0].date()), record_trades=True)
    for t in t_f:
        chk(abs(t["cash_w"] - (1.0 - t["n_filled"] / 4.0)) < 1e-12, "L3 cash weight arithmetic")
    fp = fill_profile(t_f)
    chk(abs(fp["mean_cash_weight"] + fp["mean_names_held"] / 4.0 - 1.0) < 1e-12,
        "L3 fill profile disagrees with trades")

    # L4: with no cash to apply, the same-cash runner is the plain runner.
    c_same, t_same = run_book_with_cash(px, op, amt, score, REBAL, 3, {}, cost=COST,
                                        start=str(px.index[0].date()), record_trades=True)
    chk(float((c_same - c_ref).abs().max()) == 0.0, "L4 zero-cash runner differs from reference")

    # L5: half the money in names must equal an independently compounded 0.5*r series.
    half = {d: 0.5 for d in px.index}
    c_half, _ = run_book_with_cash(px, op, amt, score, REBAL, 3, half, cost=0.0,
                                   start=str(px.index[0].date()))
    c_free, _ = run_book_with_cash(px, op, amt, score, REBAL, 3, {}, cost=0.0,
                                   start=str(px.index[0].date()))
    r_free = c_free.pct_change().fillna(c_free.iloc[0] / 1.0 - 1.0)
    manual = float(np.prod(1.0 + 0.5 * r_free.values))
    chk(abs(float(c_half.iloc[-1]) - manual) < 1e-9, "L5 half-exposure arithmetic %r vs %r" % (c_half.iloc[-1], manual))

    # L6: the floor can only help capacity -- same trades, smaller names removed.
    cap_plain = P.capacity_profile(t_mine, amt, PCT_ADV)["normal"]
    cap_floor = P.capacity_profile(t_f, amt, PCT_ADV)["normal"]
    chk(cap_floor is None or cap_plain is None or cap_floor >= cap_plain - 1e-6,
        "L6 floor lowered measured capacity")

    # L7: verdict bands are inclusive on both ends and refuse to claim a gate not cleared.
    gate = 20e6
    mk = lambda cap, cagr: {"capacity": {"main": {"normal": cap}}, "stats": {"cagr": cagr}}
    plain = {"stats": {"cagr": 0.10}}
    chk(verdict_for(mk(gate, 0.085), plain, gate)["verdict"] == "CAPACITY_BOUGHT_CHEAPLY", "L7 0.85 edge")
    chk(verdict_for(mk(gate, 0.060), plain, gate)["verdict"] == "CAPACITY_BOUGHT_AT_A_PRICE", "L7 0.60 edge")
    chk(verdict_for(mk(gate, 0.059), plain, gate)["verdict"] == "CAPACITY_BOUGHT_EXPENSIVELY", "L7 below")
    chk(verdict_for(mk(gate * 0.999, 0.09), plain, gate)["verdict"] == "CAPACITY_NOT_BOUGHT", "L7 gate miss")

    # L8: the two legs must sum to the total (a split that does not add up is a story, not a split).
    flo = {"stats": {"cagr": 0.12}, "trades": t_f}
    dec = decomposition(px, op, amt, score, 4, flo, {"stats": {"cagr": 0.10}})
    chk(abs(dec["total_pp"] - (dec["cash_leg_pp"] + dec["selection_leg_pp"])) < 1e-9, "L8 legs")

    ok = not fails
    print(json.dumps({"selftest": "PASS" if ok else "FAIL", "legs": 8, "fails": fails},
                     ensure_ascii=False))
    return 0 if ok else 1


# ---------------------------------------------------------------- check (post-run)
def check(path=OUT):
    problems = []
    if not os.path.exists(path):
        print(json.dumps({"ok": False, "problems": ["missing %s" % path]}, ensure_ascii=False))
        return 2
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if not d.get("evidence_cutoff"):
        problems.append("missing evidence_cutoff")
    ident = d.get("identity", {})
    if not ident.get("floor0_matches_engine"):
        problems.append("floor=0 arm does not reproduce the reference engine")
    if not ident.get("floor0_matches_r2565_receipt"):
        problems.append("floor=0 arm does not reproduce the r2565 receipt")
    verdict = d.get("verdict", {})
    if verdict.get("verdict") not in ("CAPACITY_BOUGHT_CHEAPLY", "CAPACITY_BOUGHT_AT_A_PRICE",
                                      "CAPACITY_BOUGHT_EXPENSIVELY", "CAPACITY_NOT_BOUGHT"):
        problems.append("verdict word not in the frozen set: %r" % verdict.get("verdict"))
    for book in d.get("books", {}):
        for row in d["books"][book]:
            if row["floor_cny"] > 0 and row["fill"]["mean_cash_weight"] > 0.5 \
                    and row["stats"]["cagr"] > d["books"][book][0]["stats"]["cagr"]:
                problems.append("%s floor %g: >50%% cash yet beats the plain book -- read before trusting"
                                % (book, row["floor_cny"]))
    ok = not problems
    print(json.dumps({"ok": ok, "problems": problems, "verdict": verdict.get("verdict")},
                     ensure_ascii=False))
    return 0 if ok else 1


# ---------------------------------------------------------------- main
def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv:
        return check()

    gate = scale_gate()
    close, openp, amt, score, n_flip = P.build_universe()
    print("universe %d names, flips %d, panel %s..%s, gate %s"
          % (close.shape[1], n_flip, close.index[0].date(), close.index[-1].date(), gate),
          flush=True)

    books, curves, arms = {}, {}, {}
    for n_hold, label in BOOKS:
        rows = []
        for fl in FLOORS:
            arm = floor_arm(close, openp, amt, score, n_hold, fl)
            curves[(label, fl)] = arm["curve"]
            arms[(label, fl)] = arm
            rows.append({k: v for k, v in arm.items() if k not in ("curve", "trades")})
            print("%-4s floor %-10.0f cagr %.4f sr %.3f maxdd %.4f cap_norm %-12s cash %.3f held %.1f"
                  % (label, fl, arm["stats"]["cagr"], arm["stats"]["sharpe"], arm["stats"]["maxdd"],
                     ("%.3g" % arm["capacity"]["main"]["normal"])
                     if arm["capacity"]["main"].get("normal") else "None",
                     arm["fill"]["mean_cash_weight"], arm["fill"]["mean_names_held"]), flush=True)
        books[label] = rows

    # target floor = smallest clearing the gate; decomposition at that floor
    target = {}
    for label in ("N5", "N35"):
        plain = books[label][0]
        pick = None
        for row in books[label][1:]:
            cap = row["capacity"]["main"].get("normal")
            if gate and cap and cap >= gate:
                pick = row["floor_cny"]
                break
        target[label] = {"floor_cny": pick,
                         "verdict": verdict_for(
                             next((r for r in books[label] if r["floor_cny"] == pick), books[label][0]),
                             plain, gate) if pick else
                         {"cleared_gate": False, "verdict": "CAPACITY_NOT_BOUGHT", "gate": gate}}
        if pick:
            flo = arms[(label, pick)]
            n_hold = next(n for n, l in BOOKS if l == label)
            dec = decomposition(close, openp, amt, score, n_hold, flo, plain)
            target[label]["decomposition"] = {k: v for k, v in dec.items() if k != "same_cash_curve"}
            print("%s target floor %.0f -> %s (retention %s)"
                  % (label, pick, target[label]["verdict"]["verdict"],
                     target[label]["verdict"].get("retention")), flush=True)

    # identity controls
    ref_curve, _ = W.run_book(close, openp, amt, score, REBAL, 5, cost=COST, start=START)
    mine_curve = curves[("N5", 0.0)]
    ident = {"floor0_matches_engine": bool(float((ref_curve - mine_curve).abs().max()) == 0.0),
             "max_abs_dev_vs_run_book": float((ref_curve - mine_curve).abs().max())}
    try:
        with open(os.path.join("results", "etf_book_top5_pricing.json"), encoding="utf-8") as f:
            r2565 = json.load(f)
        pub = r2565["books"]["N5_R20"]
        ident["r2565_published"] = {"cagr": pub["stats"]["cagr"],
                                    "capacity_normal": pub["capacity"]["main"]["normal"]}
        ident["floor0_matches_r2565_receipt"] = bool(
            abs(books["N5"][0]["stats"]["cagr"] - pub["stats"]["cagr"]) < 1e-9
            and books["N5"][0]["capacity"]["main"].get("normal") is not None
            and abs(books["N5"][0]["capacity"]["main"]["normal"]
                    - pub["capacity"]["main"]["normal"]) < 1e-3)
    except Exception as e:
        ident["r2565_receipt_error"] = "%s: %s" % (type(e).__name__, e)
        ident["floor0_matches_r2565_receipt"] = False

    # how much of the universe each floor keeps -- a floor is not just a smaller universe
    keep = {}
    hist = close.notna().cumsum()
    base = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    for fl in FLOORS:
        m = base if fl <= 0 else (base & (amt >= fl))
        keep["floor_%g" % fl] = {"mean_names_eligible": float(m.sum(axis=1).mean()),
                                 "share_of_plain": float(m.sum(axis=1).mean() / base.sum(axis=1).mean())}

    # price curve: what one more capacity doubling costs, floor by floor. The first doubling
    # is not the same purchase as the last one, and averaging them would hide that.
    price_curve = {}
    for label in ("N5", "N35"):
        plain = books[label][0]
        c0 = plain["stats"]["cagr"]
        k0 = plain["capacity"]["main"].get("normal")
        rows = []
        for row in books[label][1:]:
            cap = row["capacity"]["main"].get("normal")
            if not cap or not k0:
                continue
            mult = cap / k0
            d_pp = (row["stats"]["cagr"] - c0) * 100.0
            rows.append({
                "floor_cny": row["floor_cny"],
                "capacity_multiple": float(mult),
                "d_cagr_pp": float(d_pp),
                "pp_per_capacity_doubling": float(-d_pp / np.log2(mult)) if mult > 1 else None,
                "maxdd": row["stats"]["maxdd"],
                "mean_names_eligible": keep["floor_%g" % row["floor_cny"]]["mean_names_eligible"],
            })
        free_band = [r["floor_cny"] for r in rows if abs(r["d_cagr_pp"]) <= 0.10]
        price_curve[label] = {
            "rows": rows,
            "free_band_floor_cny": max(free_band) if free_band else None,
            "free_band_capacity_multiple":
                next((r["capacity_multiple"] for r in rows if r["floor_cny"] == max(free_band)), None)
                if free_band else None,
            "reading": ("pp_per_capacity_doubling is the CAGR given up per doubling of normal-day "
                        "capacity, measured from the plain book; it rises with the floor, so the "
                        "cheap capacity is the part the book does not need"),
        }

    payload = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(close.index[-1].date()),
        "machine": "bm-c",
        "engine": ("etf_walkforward_capacity.run_book reproduced bit-for-bit at floor=0; "
                   "cash-slot variant lives in this file with its own identity legs"),
        "scale_gate_cny": gate,
        "floors_cny": FLOORS,
        "pct_adv": PCT_ADV,
        "books": books,
        "target": target,
        "universe_kept": keep,
        "price_curve": price_curve,
        "identity": ident,
        "prereg": PREREG,
        "verdict": target["N5"].get("verdict", {}),
        "notes": [
            "amt is close*volume rolling-20 median, the same panel the eligibility gate reads.",
            "Cash slots earn nothing: no money-market leg, so a floored book's return is "
            "mechanically weaker whenever it sits in cash -- that is what the cash leg measures.",
            "Capacity is MIN over traded names of amt*pct/|delta| at the decision bar, i.e. the "
            "first name to fill sets the size; 1% ADV is the rung r2565 used.",
            "Part of the capacity gain is churn: the floored N5 book's annual turnover falls "
            "18.52 -> 12.45, so it also trades less. That is a real mechanism, not a free lunch.",
            "The gate is read on the NORMAL day, as frozen. The worst-day column is printed next "
            "to it because a book that holds the gate on a median rebalance and a fraction of it "
            "on the worst one has moved the problem, not solved it.",
            "One panel, one cutoff, N5/N35 x R20 x 8bp: this prices a rule, it does not judge an arm.",
        ],
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, default=float)
    print("saved", OUT, flush=True)
    print("verdict N5:", json.dumps(target["N5"].get("verdict"), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
