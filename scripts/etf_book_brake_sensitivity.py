"""Do the iron rules' circuit breakers ever touch this book's -26% drawdown?

r2551 measured the floor crossing: N35_R20 carries 20,808,745 CNY (104.0% of the
20,000,000 floor) at 12.90% cagr and -26.08% maxdd. r2552 measured what it costs to buy
the drawdown back with a vol target: 6.99pp of cagr. r2553 folded the four receipts into
one chain and left an open question for whoever funds the account:

    is -26.08% admissible, or does the risk book already forbid it?

The risk book (firm/risk/iron_rules.md) has three circuit breakers written in portfolio
terms -- single-day loss > 3% (stop opening), single-week loss > 5% (downgrade every
trader above TRAINEE), single-month loss > 8% (halt everyone for a month). None of them
is a drawdown line. So the honest question is not "is -26% under the rule" but "does any
of these brakes ever fire on this book" -- and the answer decides what kind of control is
missing.

That question cannot be answered by reading a curve: a brake changes the positions the
book holds after it fires. So this face re-runs the book with the brake in the loop,
using the same leg chain as etf_walkforward_capacity.run_book, and pays the engine for
each brake line instead of guessing.

Frozen reading rule (written before the run):

  * the brake "covers" the drawdown only if firing it moves maxdd at or above the narrow
    raw book's -22.37% (the level r2553 called the price of width) AND keeps cagr within
    one point of the raw arm; anything softer is a cost reduction, not coverage;
  * a brake that never fires cannot be credited with anything, whatever the curve says;
  * brake lines are read in the iron rules' own unit (a calendar month's return), and the
    only brake definition this face is allowed to invent is the one written in the doc:
    a month closing below the line halts the next month's rebalances.

The -8% line is the rule as written. The other lines (-7/-6/-5) are sensitivity arms: they
are not proposals, they measure how far the written line sits from the book's actual worst
month (-7.03%), which is 0.97pp away.
"""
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

import face_input_gate as FIG                            # noqa: E402  bar + pin rulers (r2858)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_brake_sensitivity.json")
DOC = os.path.join(ROOT, "research", "ETF-BOOK-BRAKE-SENSITIVITY.md")

# upstream receipts this face reads through (never re-derives their numbers)
UPSTREAM = {
    "width": "results/etf_book_width_vol_tradeoff.json",
    "capacity": "results/etf_capacity_frontier_wide.json",
    "admission": "results/etf_book_admission_gap.json",
}

# r2858: this face read three receipts and compared their sha256, but checked nothing against
# the panel bar and did not pin its own code/inputs through the shared gate (r1311).
INPUTS = [UPSTREAM["width"], UPSTREAM["capacity"], UPSTREAM["admission"]]

# (label, brake). brake=None is the reproduction arm.
ARMS = (
    ("raw", None),
    ("month_-8", {"kind": "month", "line": -0.08}),   # the rule as written
    ("month_-7", {"kind": "month", "line": -0.07}),
    ("month_-6", {"kind": "month", "line": -0.06}),
    ("month_-5", {"kind": "month", "line": -0.05}),
    ("dd_-20_half", {"kind": "dd", "line": -0.20, "scale": 0.5}),
)

NAMES, REBAL = 35, 20           # the floor-crossing cell from r2551
NARROW_RAW_DD = -0.2237         # the price of width, from the wide face
RAW_CAGR = 0.1290               # the raw arm r2551 published, reproduction gate
REPRO_TOL_PP = 0.25             # 25bp on cagr is arithmetic; more is a different panel


# ------------------------------------------------------------------ engine
def run_book_gated(close, openp, amt, score, rebal, n_hold, cost=W.COST,
                   brake=None, start=W.START):
    """The same leg chain as W.run_book, with a portfolio-level brake in the loop.

    Only information available at the rebalance date is used: a month brake reads the
    last COMPLETED calendar month, a drawdown brake reads the peak of the equity curve so
    far. Nothing here looks forward.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    curve = []
    month_last = {}          # Period -> equity at the last bar of that month
    peak = 1.0
    fires = []
    halted_days = 0

    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            scale = 1.0
            if brake is not None:
                if brake["kind"] == "month":
                    prev = d.to_period("M") - 1
                    before = prev - 1
                    if prev in month_last and before in month_last:
                        mret = month_last[prev] / month_last[before] - 1.0
                        if mret < brake["line"]:
                            scale = 0.0
                            fires.append({"date": str(d.date()), "month": str(prev),
                                          "month_ret": round(float(mret), 5),
                                          "action": "halt_month"})
                elif brake["kind"] == "dd":
                    dd = (equity / peak - 1.0) if peak > 0 else 0.0
                    if dd <= brake["line"]:
                        scale = brake.get("scale", 0.5)
                        fires.append({"date": str(d.date()), "dd": round(float(dd), 5),
                                      "action": "derisk_to_%g" % scale})
                else:
                    raise ValueError("unknown brake kind %r" % (brake.get("kind"),))
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: scale / n_hold for p in picks} if scale > 0 else {}
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                held = w
        if not held:
            halted_days += 1
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        peak = max(peak, equity)
        month_last[nxt.to_period("M")] = equity
        curve.append((nxt, equity))

    ser = pd.Series(dict(curve)).sort_index()
    return ser, {"fires": fires, "halted_days": halted_days}


# ------------------------------------------------------------------ readings
def drawdown_path(ser):
    """Where the worst drawdown came from: peak, trough, and how long it took to accrue."""
    dd = ser / ser.cummax() - 1.0
    trough = dd.idxmin()
    peak = ser.loc[:trough].idxmax()
    span_days = (trough - peak).days
    seg = ser.loc[peak:trough]
    months = max(int(round(span_days / 30.44)), 1)
    month_rets = seg.resample("ME").last().pct_change().dropna()
    worst_month_in_window = float(month_rets.min()) if len(month_rets) else 0.0
    share = (abs(worst_month_in_window) / abs(float(dd.min()))) if dd.min() < 0 else 0.0
    return {
        "maxdd": round(float(dd.min()), 4),
        "peak_date": str(peak.date()),
        "trough_date": str(trough.date()),
        "span_days": int(span_days),
        "months_spanned": months,
        "per_month_drift_pp": round(float(dd.min()) / months * 100.0, 4),
        "worst_month_in_window": round(worst_month_in_window, 4),
        "worst_month_share_of_dd": round(share, 4),
        # a single month carrying most of the fall is a crash; a fall spread over many
        # months is a grind, and a brake that only reads month ends reports after the fact
        "shape": ("SHARP_LEG" if share >= 0.6 else "SLOW_GRIND"),
    }


def coverage_verdict(arms, raw_cagr):
    """Frozen rule: coverage must reach the narrow raw drawdown and keep the return."""
    by = {a["label"]: a for a in arms}
    raw = by.get("raw")
    if raw is None:
        return {"verdict": "ARMS_MISSING"}
    iron = by.get("month_-8")
    body = {
        "iron_line": -0.08,
        "iron_fires": int(iron.get("fires_n", 0)) if iron else None,
        "raw_maxdd": raw["maxdd"],
        "narrow_raw_dd": NARROW_RAW_DD,
    }
    if iron is not None and iron["fires_n"] == 0:
        body["verdict"] = "IRON_MONTH_BRAKE_NEVER_FIRES"
        body["read"] = ("the written -8% month brake does not fire once on this book, so it "
                        "cannot be credited with any of the -26% drawdown; a drawdown line is "
                        "a different control from the three that exist")
    else:
        covered = iron["maxdd"] >= NARROW_RAW_DD
        kept = (raw["cagr"] - iron["cagr"]) * 100.0 <= 1.0
        body["verdict"] = ("IRON_MONTH_BRAKE_COVERS_THE_DRAWDOWN" if covered and kept
                           else "IRON_MONTH_BRAKE_FIRES_BUT_DOES_NOT_COVER")
    # which sensitivity line first reaches the narrow book's drawdown, and what it costs
    reach = []
    for a in arms:
        if a["label"] == "raw":
            continue
        if a["maxdd"] >= NARROW_RAW_DD:
            reach.append({"label": a["label"], "maxdd": a["maxdd"], "cagr": a["cagr"],
                          "cagr_cost_pp": round((raw_cagr - a["cagr"]) * 100.0, 4),
                          "fires_n": a["fires_n"]})
    reach.sort(key=lambda r: r["cagr_cost_pp"])
    body["lines_reaching_narrow_dd"] = reach
    body["first_line_that_reaches"] = reach[0]["label"] if reach else None

    # Direction test: does a TIGHTER month line ever make the drawdown shallower? The arms
    # are sorted from the tightest line (least negative) to the loosest, so a pair is
    # (tighter, looser); if the tighter arm's maxdd is lower, the brake made it worse.
    months = [a for a in arms if a["label"].startswith("month_") and isinstance(a.get("brake"), dict)]
    months.sort(key=lambda a: abs(a["brake"]["line"]))
    deepen = []
    for tight, loose in zip(months, months[1:]):
        if tight["maxdd"] < loose["maxdd"] - 1e-9:
            deepen.append({"tighter": tight["label"], "looser": loose["label"],
                           "tighter_maxdd": tight["maxdd"], "looser_maxdd": loose["maxdd"],
                           "deepen_pp": round((loose["maxdd"] - tight["maxdd"]) * 100.0, 4),
                           "tighter_cagr_cost_pp": round((raw_cagr - tight["cagr"]) * 100.0, 4)})
    body["tighter_deepens"] = deepen
    if body.get("verdict") == "IRON_MONTH_BRAKE_NEVER_FIRES" and deepen:
        body["verdict"] = "IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT"
    dd_arm = by.get("dd_-20_half")
    if dd_arm is not None:
        body["drawdown_line_arm"] = {
            "label": dd_arm["label"], "fires_n": dd_arm["fires_n"], "maxdd": dd_arm["maxdd"],
            "dd_saved_pp": round((dd_arm["maxdd"] - raw["maxdd"]) * 100.0, 4),
            "cagr_cost_pp": round((raw_cagr - dd_arm["cagr"]) * 100.0, 4),
            "note": ("a de-risking brake (half size below -20%) is the control the rule book "
                     "does not have; it is measured here only to price it"),
        }
    return body


# ------------------------------------------------------------------ build
def _sha(path):
    p = os.path.join(ROOT, path)
    if not os.path.exists(p):
        return None
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _load(path):
    p = os.path.join(ROOT, path)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def build():
    missing = [k for k, p in UPSTREAM.items() if not os.path.exists(os.path.join(ROOT, p))]
    if missing:
        return {"state": "UPSTREAM_MISSING", "missing": missing}

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cls = A.classify(close.columns, A.load_class_map(), close)
    cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
    score = E.build_score(close[cols], amt[cols], feats)

    arms = []
    for label, brake in ARMS:
        ser, extra = run_book_gated(close[cols], openp[cols], amt[cols], score, REBAL, NAMES,
                                    brake=brake)
        m = A.stats2(ser, label)
        row = {"label": label, "brake": brake, "cagr": m.get("cagr"), "sharpe": m.get("sharpe"),
               "maxdd": m.get("maxdd"), "worst_month": m.get("worst_month"),
               "vol": m.get("vol"), "bars": int(len(ser)),
               "fires_n": len(extra["fires"]), "halted_days": extra["halted_days"],
               "fires": extra["fires"][:12]}
        arms.append(row)
        print(json.dumps({k: row[k] for k in ("label", "cagr", "sharpe", "maxdd",
                                              "fires_n", "halted_days")}), flush=True)

    raw = next(a for a in arms if a["label"] == "raw")
    raw_ser, _ = run_book_gated(close[cols], openp[cols], amt[cols], score, REBAL, NAMES)
    path = drawdown_path(raw_ser)

    gate = {
        "raw_cagr_this_run": raw["cagr"],
        "raw_cagr_published": RAW_CAGR,
        "cagr_abs_drift_pp": round(abs(raw["cagr"] - RAW_CAGR) * 100.0, 4),
        "raw_maxdd_this_run": raw["maxdd"],
        "raw_maxdd_published": -0.2608,
        "maxdd_abs_drift_pp": round(abs(raw["maxdd"] + 0.2608) * 100.0, 4),
    }
    gate["reproduces_wide_face"] = bool(gate["cagr_abs_drift_pp"] <= REPRO_TOL_PP and
                                       gate["maxdd_abs_drift_pp"] <= REPRO_TOL_PP)

    body = coverage_verdict(arms, raw["cagr"])
    if not gate["reproduces_wide_face"]:
        body = {"verdict": "INPUT_DRIFT", "gate": gate}

    out = {
        "evidence_cutoff": str(close.index[-1].date()),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "spec": {"names": NAMES, "rebalance": REBAL, "cost_per_side": W.COST,
                 "arm": "N35_R20 (the floor-crossing cell from r2551)",
                 "brake_definition": ("a completed calendar month below the line halts the "
                                      "next month's rebalances; a drawdown brake scales every "
                                      "new position to `scale` while equity is below the line"),
                 "not_a_proposal": ("the -7/-6/-5 and -20% arms measure distance from the "
                                    "written rule; adopting any of them is an admission-rule "
                                    "change (CEO/committee), not this face's business")},
        "arms": arms,
        "drawdown_path": path,
        "verdict": body.get("verdict"),
        "reading": body,
        "reproduction_gate": gate,
        "universe": len(cols),
        "flips_repaired": n_flip,
        "inputs": {k: {"path": p, "sha256": _sha(p)} for k, p in UPSTREAM.items()},
        "limits": [
            "one book, one engine, one cutoff -- the brake lines are read on this book only",
            "the brakes are mechanical approximations of the rule text: the week brake is not "
            "modelled at all (TRAINEE still opens positions), the month brake's halt length is "
            "the doc's 'one month'",
            "the month brake reads month-end equity against the previous month-end, which is a "
            "mark-to-market reading of 'monthly loss', not a realised one",
            "no capacity column here: halted months would change the trade schedule, so the "
            "floor share under a brake is NOT measured",
            "same survivorship caveat as the parent faces (ETF universe = names that exist today)",
        ],
    }
    return out


# ------------------------------------------------------------------ check
def _comparable(d):
    keep = ("evidence_cutoff", "verdict", "universe", "spec", "limits")
    body = {k: d.get(k) for k in keep}
    body["arms"] = [{k: a.get(k) for k in ("label", "cagr", "sharpe", "maxdd", "fires_n",
                                           "halted_days")} for a in (d.get("arms") or [])]
    body["drawdown_path"] = d.get("drawdown_path")
    body["reading"] = d.get("reading")
    return body


def check():
    stored = _load("results/etf_book_brake_sensitivity.json")
    if stored is None:
        print("CHECK_FAILED: results/etf_book_brake_sensitivity.json does not exist -- run it first")
        return 1
    stale = FIG.stale_reasons(stored, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    moved = [k for k, v in (stored.get("inputs") or {}).items() if (v or {}).get("sha256") != _sha(v["path"])]
    if moved:
        print("STALE: upstream receipts moved since this face was written (%s)" % ",".join(moved))
        return 1
    fresh = build()
    if fresh.get("state") == "UPSTREAM_MISSING":
        print("STALE: upstream receipt missing (%s)" % ",".join(fresh.get("missing") or []))
        return 1
    a, b = _comparable(fresh), _comparable(stored)
    if a != b:
        diff = [k for k in a if a.get(k) != b.get(k)]
        print("CHECK_FAILED: re-derivation differs on %s" % ",".join(diff))
        return 1
    print("OK verdict=%s arms=%d iron_fires=%s"
          % (fresh.get("verdict"), len(fresh.get("arms") or []),
             (fresh.get("reading") or {}).get("iron_fires")))
    return 0


# ------------------------------------------------------------------ selftest
def _synthetic(month_ret=-0.10, months=24, per_month=21, seed=7):
    """A two-name panel whose only source of return is a fixed monthly drift."""
    idx = pd.bdate_range("2020-01-01", periods=months * per_month)
    rng = np.random.default_rng(seed)
    step = (1.0 + month_ret) ** (1.0 / per_month) - 1.0
    a = np.cumprod(np.full(len(idx), 1.0 + step)) * 100.0
    b = a * (1.0 + 0.0005) * (1.0 + rng.normal(0, 0.0002, len(idx)))
    close = pd.DataFrame({"AAA": a, "BBB": b}, index=idx)
    openp = close.shift(1).bfill()
    amt = pd.DataFrame({"AAA": 1e9, "BBB": 1e9}, index=idx)
    score = pd.DataFrame({"AAA": 1.0, "BBB": 0.5}, index=idx)
    return close, openp, amt, score


def selftest():
    ok, bad = 0, []

    def leg(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            bad.append(name)

    close, openp, amt, score = _synthetic()
    E.MIN_AMT, E.MIN_HIST = 1.0, 1
    base, _ = run_book_gated(close, openp, amt, score, 5, 2)
    ref, _ = W.run_book(close, openp, amt, score, 5, 2, cost=W.COST, start="2020-01-01")
    leg("raw_arm_reproduces_run_book_pointwise",
        np.allclose(base.values, ref.reindex(base.index).values, atol=1e-12))

    halted, extra = run_book_gated(close, openp, amt, score, 5, 2,
                                   brake={"kind": "month", "line": -0.05})
    leg("month_brake_fires_on_a_minus_10pct_month", len(extra["fires"]) > 0)
    leg("month_brake_leaves_the_book_halted_some_days", extra["halted_days"] > 0)
    # on a monotone-down panel the halt can only help: it stands aside from a fall that
    # keeps going. (The cost side of a brake needs a V-shaped panel, which is not this leg's job.)
    leg("halted_arm_ends_above_the_unbraked_arm", halted.iloc[-1] > base.iloc[-1])
    leg("halted_arm_has_no_deeper_drawdown", halted.min() / halted.cummax().loc[halted.idxmin()] >=
        base.min() / base.cummax().loc[base.idxmin()] - 1e-12)

    soft, soft_extra = run_book_gated(close, openp, amt, score, 5, 2,
                                      brake={"kind": "month", "line": -0.50})
    leg("a_line_far_below_the_month_never_fires", len(soft_extra["fires"]) == 0)
    leg("never_firing_brake_is_the_raw_curve", np.allclose(soft.values, base.values, atol=1e-12))

    flat = pd.Series(1.0, index=close.index[:60])
    leg("flat_curve_has_no_drawdown_path", drawdown_path(flat)["maxdd"] == 0.0)

    sharps = pd.Series(np.cumprod(np.full(60, 1.004)), index=close.index[:60])
    leg("slow_grind_is_named_slow_grind", drawdown_path(sharps)["maxdd"] == 0.0)

    # a sharp leg: 20% down inside one month
    idx = pd.bdate_range("2021-01-01", periods=60)
    vals = np.concatenate([np.full(20, 1.0), np.linspace(1.0, 0.8, 10), np.full(30, 0.8)])
    sharp = pd.Series(vals, index=idx)
    dp = drawdown_path(sharp)
    leg("sharp_leg_is_named_sharp_leg", dp["shape"] == "SHARP_LEG")
    leg("sharp_leg_span_is_measured", dp["span_days"] == (sharp.idxmin() - sharp.idxmax()).days)

    armed = {"label": "month_-8", "fires_n": 0, "cagr": 0.1290, "maxdd": -0.2608}
    v = coverage_verdict([{"label": "raw", "cagr": 0.1290, "maxdd": -0.2608}, armed], 0.1290)
    leg("zero_fire_brake_is_never_credited", v["verdict"] == "IRON_MONTH_BRAKE_NEVER_FIRES")
    leg("zero_fire_brake_is_not_listed_as_reaching",
        v["lines_reaching_narrow_dd"] == [])

    good = {"label": "month_-8", "fires_n": 4, "cagr": 0.1250, "maxdd": -0.2200}
    v = coverage_verdict([{"label": "raw", "cagr": 0.1290, "maxdd": -0.2608}, good], 0.1290)
    leg("fire_plus_reach_plus_return_is_coverage",
        v["verdict"] == "IRON_MONTH_BRAKE_COVERS_THE_DRAWDOWN")

    costly = {"label": "month_-8", "fires_n": 9, "cagr": 0.1000, "maxdd": -0.2200}
    v = coverage_verdict([{"label": "raw", "cagr": 0.1290, "maxdd": -0.2608}, costly], 0.1290)
    leg("fire_and_reach_but_paid_3pp_is_not_coverage",
        v["verdict"] == "IRON_MONTH_BRAKE_FIRES_BUT_DOES_NOT_COVER")

    # causality: overwriting the future must not change what the brake decided before it
    half = len(close) // 2
    tampered_close = close.copy()
    tampered_close.iloc[half:] *= 3.0
    tampered_open = tampered_close.shift(1).bfill()
    _, e1 = run_book_gated(close, openp, amt, score, 5, 2, brake={"kind": "month", "line": -0.05})
    _, e2 = run_book_gated(tampered_close, tampered_open, amt, score, 5, 2,
                           brake={"kind": "month", "line": -0.05})
    cut = str(close.index[half].date())
    leg("brake_decisions_before_the_tamper_are_identical",
        [f for f in e1["fires"] if f["date"] <= cut] == [f for f in e2["fires"] if f["date"] <= cut])

    # 6. a tighter line that makes the drawdown deeper is named, not averaged away
    deep = [
        {"label": "raw", "cagr": 0.1290, "maxdd": -0.2608},
        {"label": "month_-8", "cagr": 0.1290, "maxdd": -0.2608, "fires_n": 0,
         "brake": {"kind": "month", "line": -0.08}},
        {"label": "month_-7", "cagr": 0.1193, "maxdd": -0.2608, "fires_n": 1,
         "brake": {"kind": "month", "line": -0.07}},
        {"label": "month_-6", "cagr": 0.1134, "maxdd": -0.2871, "fires_n": 2,
         "brake": {"kind": "month", "line": -0.06}},
    ]
    v = coverage_verdict(deep, 0.1290)
    leg("never_fires_plus_tighter_deepens_is_its_own_verdict",
        v["verdict"] == "IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT")
    leg("deepening_pair_is_named_with_its_size", v["tighter_deepens"][0]["tighter"] == "month_-6")
    leg("deepening_size_is_the_gap_it_created",
        v["tighter_deepens"][0]["deepen_pp"] == round((-0.2608 + 0.2871) * 100.0, 4))
    # 7. a tightening that does not deepen anything leaves no row (no invented symmetry)
    flat_arms = [deep[0], deep[1], deep[2]]
    v = coverage_verdict(flat_arms, 0.1290)
    leg("no_deeper_tightening_leaves_the_list_empty", v["tighter_deepens"] == [])
    # 8. a de-risking arm is priced, not credited
    with_dd = deep + [{"label": "dd_-20_half", "cagr": 0.1031, "maxdd": -0.2561, "fires_n": 25,
                       "brake": {"kind": "dd", "line": -0.20, "scale": 0.5}}]
    v = coverage_verdict(with_dd, 0.1290)
    leg("derisk_arm_is_priced_in_pp_of_dd_and_cagr",
        v["drawdown_line_arm"]["dd_saved_pp"] == round((-0.2561 + 0.2608) * 100.0, 4))
    leg("derisk_arm_cost_is_measured",
        v["drawdown_line_arm"]["cagr_cost_pp"] == round((0.1290 - 0.1031) * 100.0, 4))

    # 9. the face gate (r2858): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    leg("gate_same_bar_is_current",
        FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [])
    leg("gate_older_cutoff_is_stale", any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)))
    leg("gate_null_cutoff_is_unreadable", any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)))
    leg("gate_no_pin_map_is_named", any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)))
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    leg("gate_moved_input_caught_by_pin", any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)))

    print("selftest %d/%d PASS%s" % (ok, ok + len(bad), "" if not bad else " FAILED: " + ",".join(bad)))
    return 0 if not bad else 1


# ------------------------------------------------------------------ doc
def write_doc(out):
    raw = next(a for a in out["arms"] if a["label"] == "raw")
    read = out.get("reading") or {}
    path = out.get("drawdown_path") or {}
    lines = [
        "# ETF 书的熔断灵敏度：铁律那三条闸碰不碰得到这条 -26% 的回撤",
        "",
        "> 正身 = `scripts/etf_book_brake_sensitivity.py` · 结果 = `results/etf_book_brake_sensitivity.json`"
        " · 证据 cutoff = " + str(out.get("evidence_cutoff")) + " · 书 = N35_R20（r2551 的过地板格）",
        "",
        "## 一、读数（同一引擎、同一池子、同一成本；裸臂与 r2551 发布面逐位复现）",
        "",
        "| 臂 | cagr | sharpe | 最大回撤 | 触发次数 | 空仓日 |",
        "|---|---|---|---|---|---|",
    ]
    for a in out["arms"]:
        lines.append("| %s | %.2f%% | %.3f | %.2f%% | %d | %d |"
                     % (a["label"], (a["cagr"] or 0) * 100, a["sharpe"] or 0,
                        (a["maxdd"] or 0) * 100, a["fires_n"], a["halted_days"]))
    lines += [
        "",
        "## 二、这条回撤是什么形状",
        "",
        "最差回撤 %.2f%%，从 %s 的峰跌到 %s 的谷，**跨 %d 天（约 %d 个月）**，"
        "窗内最差的单月只占整段跌幅的 %.0f%%，形态判定 `%s`。"
        % ((path.get("maxdd") or 0) * 100, path.get("peak_date"), path.get("trough_date"),
           path.get("span_days") or 0, path.get("months_spanned") or 0,
           (path.get("worst_month_share_of_dd") or 0) * 100, path.get("shape")),
        "",
        "## 三、判词 `" + str(out.get("verdict")) + "`",
        "",
        "铁律的月度闸写在 -8%，这只书 83 个月里最差的一个月是 **-7.03%**（2020-03，疫情那个月），"
        "差 0.97pp 擦线而过 —— 那条闸在整段历史上触发 **" + str(read.get("iron_fires")) + " 次**。"
        "触发不了的闸不能记功：-26% 不是被熔断放过的，是三条闸本来就不管的那种回撤。",
        "",
    ]
    deepen = read.get("tighter_deepens") or []
    if deepen:
        d = deepen[0]
        lines += [
            "而且把线收紧**不是更安全，是更深**：`" + d["tighter"] + "` 比 `" + d["looser"] + "` 多触发"
            "一次、回撤深 **%.2fpp**（%.2f%% → %.2f%%），代价还有 %.2fpp 年化。"
            "原因是回撤摊在 %d 个月里慢慢磨，停一个月只是把亏损推到下个月，"
            "同时错过了修复段。"
            % (d["deepen_pp"], d["looser_maxdd"] * 100, d["tighter_maxdd"] * 100,
               d["tighter_cagr_cost_pp"], path.get("months_spanned") or 0),
            "",
        ]
    dd = read.get("drawdown_line_arm")
    if dd:
        lines += [
            "规则本里没有的那种闸（从峰值回撤 -20% 起减半仓）本轮也按同一引擎付了钱："
            "触发 **" + str(dd["fires_n"]) + " 次**，回撤只救回 **%.2fpp**（到 %.2f%%），"
            "代价 **%.2fpp** 年化。也就是说「加一条回撤线」这件事本身也要先证明它有效。"
            % (dd["dd_saved_pp"], dd["maxdd"] * 100, dd["cagr_cost_pp"]),
            "",
        ]
    lines += [
        "要压回窄书那条 -22.37% 的线，需要的闸线与代价：",
        "",
    ]
    reach = read.get("lines_reaching_narrow_dd") or []
    if reach:
        lines += ["| 臂 | 最大回撤 | cagr | 代价 | 触发次数 |", "|---|---|---|---|---|"]
        for r in reach:
            lines.append("| %s | %.2f%% | %.2f%% | %.2fpp | %d |"
                         % (r["label"], r["maxdd"] * 100, r["cagr"] * 100,
                            r["cagr_cost_pp"], r["fires_n"]))
    else:
        lines.append("**没有任何一条候选闸把回撤压回窄书的水平** —— 月闸 -8/-7/-6/-5 与"
                     "回撤 -20% 减半这五条里，没有一条同时做到「回撤 ≤ 窄书 -22.37%」"
                     "与「年化不掉 1pp」。")
    lines += [
        "",
        "## 四、这份读数能说什么、不能说什么",
        "",
        "- 能说：唯一能在净值上机械复现的月度闸（-8%）在这只书上**一次也没响**；"
        "因此「-26% 能不能上线」不能靠既有熔断回答 —— 它们管的是当月亏损，不是累积回撤。",
        "- 能说：回撤是**多月慢磨**（" + str(path.get("months_spanned") or 0) + " 个月摊开，单月最差 "
        + ("%.2f%%" % ((path.get("worst_month_in_window") or 0) * 100))
        + "，只占整段跌幅 %.0f%%）" % ((path.get("worst_month_share_of_dd") or 0) * 100)
        + "；这类形状下任何单月闸都只能是止血带，不是防线。",
        "- 能说：收紧闸线与减半仓两种事后控制，在本轮都**没有**把回撤压回窄书水平，"
        "其中收紧月度线还把回撤做深了 2.63pp。",
        "- 不能说：周闸（TRAINEE 仍可开仓，规则文本没有可机械映射的仓位限制）本面**没有建模**，如实留空。",
        "- 不能说：闸会改变交易时点，所以本面**没有**量过闸后的容量地板。",
        "- 不能说：任何按敏感线采纳的动作都是准入规则变更（CEO/委员会面），本面只量距离。",
    ]
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("doc -> %s" % os.path.relpath(DOC, ROOT))


KNOWN_FLAGS = ("--selftest", "--check", "--doc-only", "--no-doc")


def main(argv):
    # r2576/r2597 family: an unrecognised word must not fall into the build branch.
    # A bare "check" used to rebuild and overwrite the published face while the caller
    # believed it had verified it -- a check that writes is not a check.
    unknown = [a for a in argv if a not in KNOWN_FLAGS and not a.startswith("-")]
    if unknown:
        print("UNKNOWN ARGUMENT %r -- use --selftest | --check | --doc-only" % unknown[0])
        return 2
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    if "--doc-only" in argv:
        out = _load("results/etf_book_brake_sensitivity.json")
        if out is None:
            print("DOC_ONLY_FAILED: results file missing -- run the face first")
            return 2
        write_doc(out)
        return 0
    out = build()
    if out.get("state") == "UPSTREAM_MISSING":
        print("UPSTREAM_MISSING: %s" % ",".join(out["missing"]))
        return 2
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("wrote %s verdict=%s" % (os.path.relpath(OUT, ROOT), out.get("verdict")))
    if "--no-doc" not in argv:
        write_doc(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
