"""Production ETF book: how many bp per side can it pay before the edge dies?

The card charges every leg a flat 10 bp/side. Two faces already price the pieces:
`etf_book_cost_tape` measured what the traded names actually quote (5.88 bp weighted
half-spread) and `etf_book_cost_ruler_gap` priced the lag0 free bar. Neither answers the
production question this face asks:

    at what per-side cost does the production book (N12/R20/vt08, entry_lag=1) stop
    beating the zero-cost equal-weight alternative of its own universe -- and where does
    the card's 10 bp sit relative to that line?

Method: one gross run + an exact cost overlay.

  * run the production engine once at cost=0 and read its own decision calendar (`diag`):
    every fill's book, scale and turnover;
  * the engine charges `cost * turn` multiplicatively AT the fill bar, and the book's gross
    returns never depend on the cost (the vol-target scale is estimated from raw open
    returns, not from the equity curve), so the net curve at ANY per-fill charge is
    `gross x prod(1 - charge_j)`. This overlay is validated against the engine itself on
    the WHOLE curve at 10 bp and 30 bp (max rel diff asserted < 1e-10);
  * solve the break-even per-side cost by bisection on that exact curve against two rulers:
    the zero-cost EW of the same universe (the hard one) and 0% CAGR (the slack one);
  * price the tape's per-name spreads the same way and solve the break-even in MULTIPLES of
    the tape (the margin-of-safety reading: how many times the measured spread can blow up
    before the edge dies);
  * report the cost bill in CNY/year at two capitals and the per-decision concentration.

Rulers are cut at the EW curve's last bar so the book and its rulers end on the same bar.

Freeze (written before the first run, CRITERIA below): the arm grid, the tape multiples,
the coverage floor, the fallback charge, the capitals, and the wide/narrow line.

CLI: run | check | selftest. Unknown word = rc2 before any write (r2782).
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_production as P
import etf_book_cost_tape as T

SCHEMA = "etf_book_cost_margin/v1"
OUT_JSON = os.path.join(ROOT, "results", "etf_book_cost_margin.json")
GATE_FACE = os.path.join(ROOT, "results", "etf_book_year_gate_nfree_ruler.json")

START = "2020-01-01"
N_HOLD = 12
REBAL = 20
COST_BP = 10.0
TARGET_VOL = 0.08
CALIBER = "entry_lag=1 (decide at close t, own from open t+1)"

CRITERIA = {
    "rulers": {
        "ew_zero_cost": "same-universe equal weight, daily rebalanced, pays nothing "
                        "(the hard ruler: a real EW would also trade)",
        "zero_cagr": "net CAGR = 0 (the slack ruler)",
        "worst_year_floor": "worst calendar year = WORST_YEAR_FLOOR_PP imported from the "
                            "year-gate face (not invented here)",
    },
    "arms_bp": [0.0, 5.0, 10.0, 20.0, 30.0, 40.0, 60.0, 80.0, 100.0, 150.0, 200.0],
    "tape_multiples": [0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0],
    "coverage_floor": 0.60,
    "fallback_charge_bp": 10.0,
    "capitals_cny": {"dial_card": 20000000.0, "capacity": 5700000.0},
    "wide_multiple_of_tape": 3.0,
    "thin_multiple_of_tape": 1.0,
    "repro_tolerance_pp": 0.50,
    "search_band_bp": [0.0, 500.0],
    "control_bp": [10.0, 30.0],
    "control_tolerance_rel": 1e-10,
}
FALLBACK_FLOOR_PP = -15.0


# --------------------------------------------------------------------------- mechanics
def _dates(openp):
    return list(openp.index[openp.index >= pd.Timestamp(START)])


def fill_calendar(diag, dates):
    """decision rows -> one row per actual fill (the engine fills at dates[i+1])."""
    pos = {d: i for i, d in enumerate(dates)}
    out = []
    for row in diag:
        d = pd.Timestamp(row["date"])
        i = pos.get(d)
        if i is None or i + 1 >= len(dates):
            continue
        out.append({"decision": d, "fill": dates[i + 1],
                    "book": list(row["book"]), "scale": float(row["scale"])})
    return out


def turnover_path(fills):
    """Recompute the engine's own turnover from the book sequence (independent pass)."""
    held = {}
    for f in fills:
        n = len(f["book"])
        if n <= 0:
            raise ValueError("empty book at %s" % f["decision"])
        w = {k: f["scale"] / n for k in f["book"]}
        f["w"] = w
        f["dws"] = {k: abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held)}
        f["turn"] = float(sum(f["dws"].values()))
        held = w
    return fills


def charges_from(fills, key, mult):
    return {f["fill"]: float(mult) * float(f[key]) for f in fills}


def overlay(gross, charges):
    """gross x prod(1 - charge) applied at the fill bar (the engine's own placement)."""
    fac = 1.0
    out = []
    for ts, v in gross.items():
        c = charges.get(ts)
        if c is not None:
            if c >= 1.0:
                raise ValueError("charge %r >= 1 at %s" % (c, ts))
            fac *= (1.0 - c)
        out.append((ts, float(v) * fac))
    return pd.Series(dict(out)).sort_index()


def cagr_of(ser):
    ser = ser.dropna()
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    return float(ser.iloc[-1] / ser.iloc[0]) ** (1.0 / yrs) - 1.0, yrs


def year_returns(ser):
    return ser.groupby(ser.index.year).apply(lambda x: x.iloc[-1] / x.iloc[0] - 1.0)


def solve_root(f, lo, hi, iterations=200):
    """f strictly decreasing; returns (root, f(lo), f(hi), bracketed)."""
    flo, fhi = f(lo), f(hi)
    if not np.isfinite(flo) or not np.isfinite(fhi):
        return None, flo, fhi, False
    if flo <= 0.0:
        return lo, flo, fhi, True
    if fhi > 0.0:
        return None, flo, fhi, False
    a, b = lo, hi
    for _ in range(iterations):
        m = 0.5 * (a + b)
        if f(m) > 0.0:
            a = m
        else:
            b = m
    return 0.5 * (a + b), flo, fhi, True


def tape_money(fills, spreads, coverage_floor=None, fallback_bp=None):
    """Per-fill money at the tape's own half-spread; unpriced fills fall back to the card."""
    coverage_floor = CRITERIA["coverage_floor"] if coverage_floor is None else coverage_floor
    fallback_bp = CRITERIA["fallback_charge_bp"] if fallback_bp is None else fallback_bp
    n_fallback = 0
    for f in fills:
        d = f["decision"]
        row = spreads.loc[d] if d in spreads.index else None
        money = covered = 0.0
        missing = []
        for k, dw in f["dws"].items():
            if dw <= 0.0:
                continue
            v = None if row is None else row.get(k)
            if v is None or not np.isfinite(v):
                missing.append(k)
                continue
            money += dw * (float(v) / 2.0)
            covered += dw
        cov = (covered / f["turn"]) if f["turn"] > 0 else 0.0
        f["tape_coverage"] = cov
        f["tape_missing"] = sorted(missing)[:6]
        f["tape_fallback"] = bool(f["turn"] > 0 and cov < coverage_floor)
        if f["turn"] <= 0:
            f["tape_charge"] = 0.0
        elif f["tape_fallback"]:
            n_fallback += 1
            f["tape_charge"] = (fallback_bp / 1e4) * f["turn"]
        else:
            f["tape_charge"] = money
    return n_fallback


def tape_equivalent_bp(fills, billed=False):
    turn = sum(f["turn"] for f in fills)
    if turn <= 1e-12:
        return None
    rows = fills if billed else [f for f in fills if not f.get("tape_fallback")]
    t = sum(f["turn"] for f in rows)
    m = sum(f["tape_charge"] for f in rows)
    return (m / t * 1e4) if t > 1e-12 else None


def money_block(pp_per_year, capitals):
    """pp per year -> CNY per year at each capital (pp is percent, so /100)."""
    return {k: round(pp_per_year / 100.0 * v, 2) for k, v in capitals.items()}


def gate_floor_pp():
    try:
        with open(GATE_FACE, encoding="utf-8") as f:
            doc = json.load(f)
        v = (doc.get("gate_lines_imported") or {}).get("WORST_YEAR_FLOOR_PP")
        if isinstance(v, (int, float)):
            return float(v), GATE_FACE
    except Exception:
        pass
    return FALLBACK_FLOOR_PP, None


# --------------------------------------------------------------------------- run
def run():
    close, openp, amt, score, cls, n_flip = P.prep_panel()
    dates = _dates(openp)
    floor_pp, floor_src = gate_floor_pp()

    diag = []
    gross, turn_mean = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, 0.0,
                                             vol_target=TARGET_VOL, entry_lag=1, diag=diag)
    fills = turnover_path(fill_calendar(diag, dates))
    turn_mine = float(np.mean([f["turn"] for f in fills])) if fills else 0.0
    if abs(turn_mine - float(turn_mean)) > 1e-12:
        raise SystemExit("turnover reconstruction %.12f != engine %.12f"
                         % (turn_mine, float(turn_mean)))

    # the tape's per-name spreads (same estimator as etf_book_cost_tape)
    prices = E._dedupe(E._load_prices())
    spreads = T.tape_spreads(prices, list(close.columns))
    if spreads.empty:
        raise SystemExit("no tape: every production column is missing high/low")
    n_fallback = tape_money(fills, spreads)

    # rulers, cut at the EW curve's last bar so book and rulers end together
    ew = A.ew_universe(close, amt, cls, P.USE_CLASSES, start=START)
    win_end = ew.index[-1]
    gross = gross.loc[:win_end]
    fills = [f for f in fills if f["fill"] in gross.index]
    ew_al = ew.reindex(gross.index).ffill()
    ew_cagr, _ = cagr_of(ew_al)
    bench = {"ew_zero_cost": ew_cagr}

    hs = None
    if "510300" in close.columns:
        px = close["510300"].reindex(gross.index).ffill()
        if px.notna().sum() > 10:
            hs = px / px.iloc[0]
            bench["hs300_zero_cost"], _ = cagr_of(hs)

    # ---- controls: the overlay must reproduce the engine on the whole curve
    controls = []
    for bp in CRITERIA["control_bp"]:
        eq, _t = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, bp / 1e4,
                                       vol_target=TARGET_VOL, entry_lag=1)
        eq = eq.reindex(gross.index)
        net = overlay(gross, charges_from(fills, "turn", bp / 1e4))
        rel = float(np.max(np.abs(net.to_numpy() / eq.to_numpy() - 1.0)))
        controls.append({"bp": bp, "max_rel_diff": rel,
                         "passes": bool(rel <= CRITERIA["control_tolerance_rel"])})
    if not all(c["passes"] for c in controls):
        raise SystemExit("overlay does not reproduce the engine: %r" % controls)

    # ---- paper reproduction of the published production cell
    # The card prints TWO cells for the production cell: `n12_vt08` is the as-coded arm
    # (ranks bar d's close, paid bar d's open -- a price set before the information it
    # ranks on) and `n12_vt08_declared` is the arm the card DECLARES (decide at close t,
    # fill at open t+1). This face prices the declared caliber, so the declared cell is
    # the one to reproduce; the printed cell travels beside it as the upper bound the
    # desk cannot trade (the card's own execution_basis block says so).
    repro = None
    try:
        with open(os.path.join(ROOT, "results", "etf_book_production", "latest.json"),
                  encoding="utf-8") as f:
            pub = json.load(f)
        cells = pub.get("backtest") or {}
        declared = (cells.get("n12_vt08_declared") or {}).get("full") or {}
        printed = (cells.get("n12_vt08") or {}).get("full") or {}
        pub_cagr = declared.get("cagr")
        net10 = overlay(gross, charges_from(fills, "turn", COST_BP / 1e4))
        mine, _y = cagr_of(net10)
        if pub_cagr is not None:
            dev = 100.0 * (mine - float(pub_cagr))
            repro = {"cell": "n12_vt08_declared", "published_cagr": float(pub_cagr),
                     "recomputed_cagr": round(mine, 6),
                     "as_coded_cell_cagr": printed.get("cagr"),
                     "deviation_pp": round(dev, 4),
                     "tolerance_pp": CRITERIA["repro_tolerance_pp"],
                     "passes": bool(abs(dev) <= CRITERIA["repro_tolerance_pp"]),
                     "published_cutoff": pub.get("evidence_cutoff"),
                     "note": "same engine and declared caliber; a non-zero deviation is the "
                             "panel moving under the face (the card was priced on an earlier "
                             "bar), not a second book"}
    except Exception as exc:  # a missing card must not stop the face
        repro = {"passes": None, "why": "unreadable: %s" % exc}

    # ---- flat-bp arms
    arms = []
    for bp in CRITERIA["arms_bp"]:
        net = overlay(gross, charges_from(fills, "turn", bp / 1e4))
        c, yrs = cagr_of(net)
        st = A.stats2(net, "flat_%gbp" % bp)
        yr = year_returns(net)
        arms.append({"bp": bp, "cagr": round(c, 6), "sharpe": st.get("sharpe"),
                     "maxdd": st.get("maxdd"), "vol": st.get("vol"),
                     "worst_year": round(float(yr.min()), 6),
                     "neg_years": int((yr < 0).sum()),
                     "cost_pp_per_year": round(100.0 * (cagr_of(overlay(gross, {}))[0] - c), 4)})
    cagrs = [a["cagr"] for a in arms]
    if any(cagrs[i] <= cagrs[i + 1] for i in range(len(cagrs) - 1)):
        raise SystemExit("arms are not strictly decreasing in cost: %r" % cagrs)

    # ---- tape arms
    tape_arms = []
    for k in CRITERIA["tape_multiples"]:
        net = overlay(gross, charges_from(fills, "tape_charge", k))
        c, _y = cagr_of(net)
        yr = year_returns(net)
        tape_arms.append({"multiple": k, "cagr": round(c, 6),
                          "worst_year": round(float(yr.min()), 6),
                          "neg_years": int((yr < 0).sum())})

    eq_bp = tape_equivalent_bp(fills, billed=False)
    billed_bp = tape_equivalent_bp(fills, billed=True)

    # ---- break-evens
    lo_bp, hi_bp = CRITERIA["search_band_bp"]

    def ruler_cagr(rule, window=None):
        if window is None:
            return float(bench[rule])
        return float(cagr_of(ew_al.loc[window[0]:window[1]])[0])

    def be_bp(rule, window=None):
        """per-side cost (fraction) at which the net CAGR equals the ruler's."""
        g = gross if window is None else gross.loc[window[0]:window[1]]
        fl = [f for f in fills if f["fill"] in g.index]
        target = ruler_cagr(rule, window)

        def f(c):
            return cagr_of(overlay(g, charges_from(fl, "turn", c)))[0] - target
        root, flo, fhi, ok = solve_root(f, lo_bp / 1e4, hi_bp / 1e4)
        return (None if root is None else round(root * 1e4, 3)), flo, fhi, ok

    be = {}
    for rule in bench:
        bp, flo, fhi, ok = be_bp(rule)
        be[rule] = {"breakeven_bp": bp, "excess_at_zero_pp": round(100.0 * flo, 4),
                    "excess_at_ceiling_pp": round(100.0 * fhi, 4), "bracketed": bool(ok)}

    # the same question in MULTIPLES of the measured tape (the margin of safety)
    tape_target = float(bench["ew_zero_cost"])

    def f_tape(k):
        return cagr_of(overlay(gross, charges_from(fills, "tape_charge", k)))[0] - tape_target
    k_star, k_flo, k_fhi, k_ok = solve_root(f_tape, 0.0, 20.0)
    be["ew_zero_cost_tape_multiple"] = {
        "breakeven_multiple": (None if k_star is None else round(float(k_star), 4)),
        "excess_at_zero_pp": round(100.0 * k_flo, 4),
        "excess_at_ceiling_pp": round(100.0 * k_fhi, 4),
        "bracketed": bool(k_ok)}

    # window split (IS/OOS) on the hard ruler
    is_end = pd.Timestamp("2023-12-31")
    windows = {"is_2020_2023": (gross.index[0], is_end),
               "oos_2024_plus": (is_end + pd.Timedelta(days=1), gross.index[-1])}
    for name, w in windows.items():
        bp, flo, fhi, ok = be_bp("ew_zero_cost", window=w)
        be[name] = {"breakeven_bp": bp, "excess_at_zero_pp": round(100.0 * flo, 4),
                    "bracketed": bool(ok)}

    # year floor ruler: the cost at which the worst calendar year hits the gate's floor
    def f_year(c):
        net = overlay(gross, charges_from(fills, "turn", c))
        return float(year_returns(net).min()) - floor_pp / 100.0
    root, yflo, yfhi, yok = solve_root(f_year, 0.0, 0.30)
    be["worst_year_floor"] = {"breakeven_bp": (None if root is None else round(root * 1e4, 3)),
                              "worst_year_at_zero_pp": round(100.0 * (yflo + floor_pp / 100.0), 4),
                              "floor_pp": floor_pp, "floor_source": floor_src,
                              "bracketed": bool(yok)}

    # ---- money
    gross_cagr, years = cagr_of(overlay(gross, {}))
    net_c, _ = cagr_of(overlay(gross, charges_from(fills, "turn", COST_BP / 1e4)))
    drag_pp = 100.0 * (gross_cagr - net_c)
    caps = CRITERIA["capitals_cny"]
    turn_total = sum(f["turn"] for f in fills)
    money = {
        "gross_cagr": round(gross_cagr, 6),
        "net_cagr_at_card": round(net_c, 6),
        "cost_drag_pp_per_year": round(drag_pp, 4),
        "cost_bill_cny_per_year": money_block(drag_pp, caps),
        "turnover_total": round(turn_total, 4),
        "turnover_per_year": round(turn_total / years, 4),
        "excess_vs_ew_cny_per_year_at_card": money_block(100.0 * (net_c - ew_cagr), caps),
        "headroom_bp": (None if be["ew_zero_cost"]["breakeven_bp"] is None
                        else round(be["ew_zero_cost"]["breakeven_bp"] - COST_BP, 3)),
        "years": round(years, 4),
    }
    if money["headroom_bp"] is not None:
        money["headroom_pp_per_year"] = round(money["headroom_bp"] / 1e4
                                              * money["turnover_per_year"] * 100.0, 4)
        money["headroom_cny_per_year"] = money_block(money["headroom_pp_per_year"], caps)

    # concentration: the top 10% of fills carry what share of the bill
    bills = sorted((f["turn"] for f in fills), reverse=True)
    n_top = max(1, int(round(0.10 * len(bills))))
    top_share = (sum(bills[:n_top]) / turn_total) if turn_total > 0 else None

    # ---- yearly table at the card's cost
    net10 = overlay(gross, charges_from(fills, "turn", COST_BP / 1e4))
    y_gross = year_returns(overlay(gross, {}))
    y_net = year_returns(net10)
    y_ew = year_returns(ew_al)
    yearly = []
    for y in sorted(set(y_net.index)):
        yearly.append({"year": int(y),
                       "book_gross_pct": round(100.0 * float(y_gross.get(y, np.nan)), 4),
                       "book_net_pct": round(100.0 * float(y_net.get(y, np.nan)), 4),
                       "cost_drag_pp": round(100.0 * float(y_gross.get(y, np.nan)
                                                           - y_net.get(y, np.nan)), 4),
                       "ew_pct": round(100.0 * float(y_ew.get(y, np.nan)), 4),
                       "excess_pp": round(100.0 * float(y_net.get(y, np.nan)
                                                        - y_ew.get(y, np.nan)), 4)})

    # ---- verdict
    if k_star is None:
        verdict = "MARGIN_UNMEASURED"
    elif k_star >= CRITERIA["wide_multiple_of_tape"]:
        verdict = "COST_MARGIN_IS_WIDE"
    elif k_star >= CRITERIA["thin_multiple_of_tape"]:
        verdict = "COST_MARGIN_IS_NARROW"
    else:
        verdict = "COST_MARGIN_IS_INVERTED"

    face = {
        "schema": SCHEMA,
        "script": "scripts/etf_book_cost_margin.py",
        "face": "results/etf_book_cost_margin.json",
        "evidence_cutoff": str(gross.index[-1].date()),
        "question": ("the card charges 10 bp/side -- at what per-side cost does the "
                     "production book (N12/R20/vt08, lag1) stop beating its own "
                     "zero-cost equal-weight alternative, and how many times the measured "
                     "tape is that?"),
        "caliber": CALIBER,
        "criteria": CRITERIA,
        "panel": {"symbols": int(close.shape[1]), "bars": int(close.shape[0]),
                  "flip_prints_repaired": int(n_flip or 0),
                  "tape_symbols": int(spreads.shape[1]),
                  "digest": (P.PANEL_DIGEST or {}).get("digest"),
                  "first_bar": str(gross.index[0].date()),
                  "last_bar": str(gross.index[-1].date()),
                  "window_end_note": "cut at the EW ruler's last bar"},
        "engines": {"production": "etf_book_production.prep_panel",
                    "book": "etf_robust_pf.open_to_open_equity (N%d/R%d/vt%.2f/%s)"
                            % (N_HOLD, REBAL, TARGET_VOL, CALIBER),
                    "tape": "etf_book_cost_tape.tape_spreads (Corwin-Schultz 20d median)"},
        "decisions": {"fills": len(fills), "turnover_mean": round(turn_mine, 6),
                      "tape_priced": len(fills) - n_fallback,
                      "tape_fallback": int(n_fallback),
                      "concentration_top10pct_share": (None if top_share is None
                                                       else round(float(top_share), 4))},
        "controls": {"overlay_vs_engine": controls,
                     "turnover_reconstruction": True,
                     "repro_vs_published_card": repro},
        "tape": {"equivalent_bp_priced": (None if eq_bp is None else round(eq_bp, 4)),
                 "equivalent_bp_billed": (None if billed_bp is None else round(billed_bp, 4)),
                 "fallback_charge_bp": CRITERIA["fallback_charge_bp"],
                 "coverage_floor": CRITERIA["coverage_floor"]},
        "bench": {k: round(v, 6) for k, v in bench.items()},
        "ruler_caveats": [
            "the EW ruler rebalances daily at zero cost: a real equal-weight alternative "
            "would pay its own turnover, so this ruler is the HARD version of 'no skill' "
            "(a matched-cadence EW that pays the same bp is the next reading)",
            "the card prints two production cells: n12_vt08 (as-coded lag0, 9.54%) and "
            "n12_vt08_declared (lag1, 8.23%). This face prices the declared caliber; the "
            "printed cell is the upper bound the desk cannot trade (the card says so too)",
            "the break-even is a full-window reading; the IS/OOS lines are printed beside it "
            "because the headline is one grid's draw (r2787)",
            "cost is linear in turnover by construction (validated against the engine on the "
            "whole curve at two levels), so the line is not a simulation artifact -- what "
            "this face cannot price is market impact at size (the capacity faces own that)",
        ],
        "money": money,
        "arms": arms,
        "tape_arms": tape_arms,
        "breakevens": be,
        "yearly": yearly,
        "verdict": verdict,
        "sentence": _sentence(verdict, be, money, k_star, eq_bp),
        "fills": [{"date": str(f["fill"].date()), "turn": round(f["turn"], 10),
                   "tape_charge": round(f["tape_charge"], 10),
                   "coverage": round(f["tape_coverage"], 6),
                   "fallback": bool(f["tape_fallback"])} for f in fills],
        "gross_total_growth": round(float(gross.iloc[-1] / gross.iloc[0]), 12),
        "gross_years": round(years, 8),
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("saved", OUT_JSON)
    print("verdict", verdict)
    print("breakeven_bp_vs_ew", be["ew_zero_cost"]["breakeven_bp"],
          "tape_multiple", k_star, "tape_eq_bp", round(eq_bp, 2) if eq_bp else None)
    print("headroom_bp", money["headroom_bp"], "drag_pp", money["cost_drag_pp_per_year"])
    return face


def _sentence(verdict, be, money, k_star, eq_bp):
    b = be.get("ew_zero_cost", {}).get("breakeven_bp")
    if b is None:
        return "the book does not clear its ruler even at zero cost, so no cost line exists"
    ktxt = ("%.2fx the measured tape (%.2f bp)" % (k_star, eq_bp)) if (k_star and eq_bp) else \
        "outside the measured tape band"
    return ("the production book clears its zero-cost equal-weight ruler up to %.1f bp/side "
            "(%s); the card charges %.0f bp, so the cost headroom is %.1f bp = %.2f pp/year"
            % (b, ktxt, COST_BP, money.get("headroom_bp") or 0.0,
               money.get("headroom_pp_per_year") or 0.0))


# --------------------------------------------------------------------------- check
def _net_cagr_from_face(face, c):
    """net(c) from the published face: GROSS x prod(1 - c*turn) / (1 - c*turn_first).

    The first fill happens on the first bar, so its charge sits in the net curve's own
    denominator (the ratio starts below 1.0) -- dividing it out is what makes this
    re-derivation equal to `cagr_of(overlay(...))` instead of one charge too low (r2737)."""
    fac = float(face["gross_total_growth"])
    for row in face["fills"]:
        fac *= (1.0 - c * float(row["turn"]))
    fac /= (1.0 - c * float(face["fills"][0]["turn"]))
    return fac ** (1.0 / float(face["gross_years"])) - 1.0


def _net_cagr_tape(face, k):
    fac = float(face["gross_total_growth"])
    for row in face["fills"]:
        fac *= (1.0 - k * float(row["tape_charge"]))
    fac /= (1.0 - k * float(face["fills"][0]["tape_charge"]))
    return fac ** (1.0 / float(face["gross_years"])) - 1.0


def check(path=OUT_JSON):
    probs = []
    if not os.path.exists(path):
        print("check FAIL: no face at", path)
        return 1
    with open(path, encoding="utf-8") as f:
        face = json.load(f)
    if face.get("schema") != SCHEMA:
        probs.append("schema %r" % face.get("schema"))
    if not face.get("evidence_cutoff"):
        probs.append("no evidence_cutoff (science audit C2)")
    for c in (face.get("controls", {}).get("overlay_vs_engine") or []):
        if not c.get("passes"):
            probs.append("overlay control at %sbp failed" % c.get("bp"))
    if face["decisions"]["tape_fallback"] != sum(1 for r in face["fills"] if r["fallback"]):
        probs.append("fallback count disagrees with its own rows")
    bench = face["bench"]["ew_zero_cost"]
    c10 = _net_cagr_from_face(face, COST_BP / 1e4)
    arm10 = [a for a in face["arms"] if abs(a["bp"] - COST_BP) < 1e-9]
    if not arm10:
        probs.append("no 10bp arm")
    elif abs(arm10[0]["cagr"] - c10) > 5e-5:
        probs.append("10bp arm %.6f != re-derived %.6f" % (arm10[0]["cagr"], c10))
    be = face["breakevens"]["ew_zero_cost"]["breakeven_bp"]
    if be is not None:
        got = _net_cagr_from_face(face, be / 1e4)
        # the published line is rounded to 0.001 bp; at this turnover that is ~4e-6 CAGR
        if abs(got - bench) > 5e-6:
            probs.append("breakeven %.3fbp gives %.6f, ruler is %.6f" % (be, got, bench))
        if be < COST_BP and c10 > bench + 1e-9:
            probs.append("breakeven sits below the card while the card still clears")
    ks = face["breakevens"]["ew_zero_cost_tape_multiple"]["breakeven_multiple"]
    if ks is not None:
        got = _net_cagr_tape(face, ks)
        if abs(got - bench) > 1e-5:
            probs.append("tape multiple %.4f gives %.6f, ruler is %.6f" % (ks, got, bench))
    tb = face["tape"]["equivalent_bp_billed"]
    if tb is None or tb <= 0:
        probs.append("tape equivalent bp not positive")
    cagrs = [a["cagr"] for a in face["arms"]]
    if any(cagrs[i] <= cagrs[i + 1] for i in range(len(cagrs) - 1)):
        probs.append("arms not strictly decreasing")
    v = face.get("verdict")
    if v not in ("COST_MARGIN_IS_WIDE", "COST_MARGIN_IS_NARROW",
                 "COST_MARGIN_IS_INVERTED", "MARGIN_UNMEASURED"):
        probs.append("unknown verdict %r" % v)
    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 1
    print("CHECK OK | %s | breakeven %.1f bp vs EW | tape %.2f bp | card %.0f bp"
          % (v, be if be is not None else float("nan"),
             face["tape"]["equivalent_bp_billed"], COST_BP))
    return 0


# --------------------------------------------------------------------------- selftest
def selftest():
    ok = 0
    total = 0

    def leg(name, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("  FAIL", name)
            return False
        return True

    idx = pd.date_range("2021-01-01", periods=4, freq="D")
    gross = pd.Series([1.0, 1.1, 1.2, 1.3], index=idx)
    ch = {idx[1]: 0.01, idx[3]: 0.02}
    net = overlay(gross, ch)
    leg("L1 overlay multiplies at the fill bar only",
        bool(np.allclose(net.to_numpy(), [1.0, 1.1 * 0.99, 1.2 * 0.99, 1.3 * 0.99 * 0.98])))
    leg("L2 overlay with no charges is the gross curve", bool(np.allclose(overlay(gross, {}), gross)))

    c, yrs = cagr_of(gross)
    leg("L3 cagr uses the slice's own first level",
        abs(c - ((1.3 / 1.0) ** (1 / yrs) - 1)) < 1e-12)

    root, flo, fhi, br = solve_root(lambda x: 0.05 - x, 0.0, 0.1)
    leg("L4 bisection finds the root of a decreasing line", abs(root - 0.05) < 1e-9 and br)
    root2, _, _, br2 = solve_root(lambda x: 0.5 - x, 0.1, 0.2)
    leg("L5 a root below the bracket is reported as not bracketed", root2 is None and not br2)

    # tape money: unpriced weight falls back to the card, and coverage is weight not count
    fills = [{"decision": pd.Timestamp("2021-01-02"), "fill": pd.Timestamp("2021-01-03"),
              "book": ["a", "b"], "scale": 1.0,
              "dws": {"a": 0.5, "b": 0.5}, "turn": 1.0}]
    sp = pd.DataFrame({"a": [0.0010]}, index=[pd.Timestamp("2021-01-02")])
    nf = tape_money(fills, sp, coverage_floor=0.6, fallback_bp=10.0)
    leg("L6 coverage is traded weight (half covered -> fallback)", nf == 1 and fills[0]["tape_fallback"])
    fills2 = [{"decision": pd.Timestamp("2021-01-02"), "fill": pd.Timestamp("2021-01-03"),
               "book": ["a", "b"], "scale": 1.0,
               "dws": {"a": 0.8, "b": 0.2}, "turn": 1.0}]
    sp2 = pd.DataFrame({"a": [0.0010]}, index=[pd.Timestamp("2021-01-02")])
    nf2 = tape_money(fills2, sp2, coverage_floor=0.6, fallback_bp=10.0)
    leg("L7 80% of the weight priced -> money = 0.8 x half-spread, no fallback",
        nf2 == 0 and abs(fills2[0]["tape_charge"] - 0.8 * 0.0005) < 1e-12)
    leg("L8 equivalent bp on a zero-turnover book is None",
        tape_equivalent_bp([{"turn": 0.0, "tape_charge": 0.0}]) is None)

    m = money_block(1.5, {"a": 1000.0, "b": 500.0})
    leg("L9 money = pp/100 x capital (1.5pp on 1000 = 15.0)",
        m == {"a": 15.0, "b": 7.5})
    leg("L9b doubling the capital doubles CNY and leaves pp untouched",
        money_block(1.5, {"a": 2000.0})["a"] == 2.0 * m["a"])

    # a face-level identity: net(c) from the stored turn series equals the overlay
    face = {"gross_total_growth": 1.3 / 1.0, "gross_years": yrs,
            "fills": [{"turn": 0.0}]}
    leg("L10 zero-turnover fills cannot lower the curve",
        abs(_net_cagr_from_face(face, 0.001) - c) < 1e-12)

    # the first bar's charge is a level shift, not a return: it must cancel in the ratio
    f1 = {"gross_total_growth": 1.3, "gross_years": yrs,
          "fills": [{"turn": 0.5}, {"turn": 0.0}]}
    leg("L13 a single first-bar fill cannot move CAGR",
        abs(_net_cagr_from_face(f1, 0.01) - c) < 1e-12)
    f2 = {"gross_total_growth": 1.3, "gross_years": yrs,
          "fills": [{"turn": 0.0}, {"turn": 0.5}, {"turn": 0.0}]}
    leg("L14 a later fill lowers CAGR and matches the overlay",
        _net_cagr_from_face(f2, 0.01) < c - 1e-9
        and abs(_net_cagr_from_face(f2, 0.01) - ((1.3 * 0.995) ** (1 / yrs) - 1)) < 1e-12)

    # the year floor is imported, not invented
    floor, src = gate_floor_pp()
    leg("L11 year floor is a finite number", np.isfinite(floor) and floor < 0)

    # CLI dispatch: unknown word is rc2 before any write
    rc = main(["definitely-not-a-command"])
    leg("L12 unknown word -> rc2", rc == 2)

    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


# --------------------------------------------------------------------------- cli
CMDS = ("run", "check", "selftest")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    word = argv[0] if argv else "run"
    if word not in CMDS:
        print("usage: scripts/etf_book_cost_margin.py [run|check|selftest]", file=sys.stderr)
        return 2
    if word == "selftest":
        return selftest()
    if word == "check":
        return check()
    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
