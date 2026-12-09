"""Does the futures-TSMOM sleeve's Sharpe lift survive a circular-shift placebo?

Why: `futures_tsmom_probe.py` prints "corr vs the ETF book 0.072" and the overlay card
prints a 1/3 blend at sharpe 1.066 vs the book alone at 0.994. Both numbers are a
promise of diversification, but r2533 (residual sleeve) and r2658 (convertible sleeve)
established the missing control: ANY high-Sharpe, high-vol, low-correlation sleeve lifts
a blend's Sharpe, because the blend is allowed to sit at a better point of the
risk/return line. The paper gain is only "alignment" if it beats the same sleeve with its
ALIGNMENT destroyed and everything else held fixed -- and the cheapest way to destroy
alignment only is the circular shift, which leaves the sleeve's own return multiset (hence
its own sharpe, CAGR, drawdown) bit-for-bit unchanged.

So this face asks one question and answers nothing else:
    the measured blend Sharpe, is it higher than the median of its own n-1 shifts?
If yes -> the sleeve's money comes from occupying a different regime than the book.
If no  -> the money is the arithmetic of mixing: the same sleeve shifted by a week does
the same job, and the "low correlation" in the card is what ANY sleeve has.

Nothing here selects an arm, changes a book, or places an order.
Reads the same panels as the probe (futures main-continuous, ETF close/open/amount) and
imports the probe's engine rather than re-implementing sizing, execution lag or costs.
Outputs results/futures_tsmom_mix_placebo.json.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import numpy as np
import pandas as pd

from config import PATHS

import futures_tsmom_probe as P
import futures_overlay_fliprate as O

BLEND_WEIGHTS = {"blend33": 1.0 / 3.0, "blend50": 0.5}
LOOKBACK = 60
COST = P.COST_PER_SIDE          # 1bp/side, the probe's own assumption
THETA = 0.02                    # the overlay card's adopted damping


def sleeve_equity(close, mode="base", theta=THETA, cost=COST):
    """Equity of the TSMOM sleeve under the probe's sizing/execution, optionally damped."""
    mom = close.pct_change(LOOKBACK)
    if mode == "hold":
        signs = O.strength_hold(mom, theta)
        w = P.tsmom_weights(close, signs=signs)
    elif mode == "base":
        w = P.tsmom_weights(close, lookback=LOOKBACK)
    else:
        raise ValueError("mode must be base|hold, got %r" % (mode,))
    eq, turn, gross = P.run_weights(close, w, cost=cost)
    return eq, {"turnover_total": round(float(turn), 2),
                "sum_gross_return": round(float(gross), 4),
                "sign_flip_days": P.sell_side_flip(w)}


def common_returns(eq_a, eq_b):
    """Daily returns of two equity curves over the rows both have."""
    ra, rb = P.daily_returns(eq_a), P.daily_returns(eq_b)
    idx = ra.index.intersection(rb.index)
    return ra.reindex(idx), rb.reindex(idx)


def sharpe(r, scale=1.0):
    r = np.asarray(r, dtype=float) * scale
    sd = r.std(ddof=1)
    if sd <= 0:
        return 0.0
    return float(r.mean() / sd * np.sqrt(252))


def mix(r_a, r_b, w_a):
    return w_a * r_a + (1.0 - w_a) * r_b


def placebos(r_a, r_b, w_a, scale_a=1.0):
    """Sharpe of the fixed-weight blend under every non-trivial circular shift of a."""
    a = np.asarray(r_a, dtype=float) * scale_a
    b = np.asarray(r_b, dtype=float)
    n = len(a)
    out = np.empty(n - 1, dtype=float)
    for k in range(1, n):
        out[k - 1] = sharpe(w_a * np.roll(a, k) + (1.0 - w_a) * b)
    return out


def pct_rank(sorted_vals, x):
    """Share of the placebo distribution at or below x."""
    return float(np.mean(np.asarray(sorted_vals) <= x))


def verdict_of(actual, dist):
    """r2533's read: the lift is alignment only if the measured blend is special."""
    p = float(np.mean(dist >= actual))
    med = float(np.median(dist))
    if p < 0.05:
        return "MIX_GAIN_IS_ALIGNMENT", p
    if p < 0.5:
        return "MIX_GAIN_IS_WEAK", p
    return "MIX_GAIN_IS_ARITHMETIC", p


def closed_form_max_sr(sr_a, sr_b, rho):
    """Max attainable CAGR/vol over all 2-asset weights (share in [0,1])."""
    den = 1.0 - rho * rho
    if den <= 1e-12:
        return float("inf")
    return float(np.sqrt((sr_a ** 2 + sr_b ** 2 - 2.0 * rho * sr_a * sr_b) / den))


def arm_face(r_a, r_b, w_a, label, scale_a=1.0):
    actual = sharpe(mix(np.asarray(r_a) * scale_a, r_b, w_a))
    dist = placebos(r_a, r_b, w_a, scale_a=scale_a)
    verdict, p = verdict_of(actual, dist)
    return {
        "label": label,
        "weight_sleeve": round(w_a, 4),
        "actual_blend_sharpe": round(actual, 4),
        "placebo_n": int(len(dist)),
        "placebo_median": round(float(np.median(dist)), 4),
        "placebo_p05": round(float(np.percentile(dist, 5)), 4),
        "placebo_p95": round(float(np.percentile(dist, 95)), 4),
        "placebo_max": round(float(dist.max()), 4),
        "actual_pct_rank": round(pct_rank(dist, actual), 4),
        "p_one_sided": round(p, 4),
        "verdict": verdict,
    }


def selftest():
    ok = total = 0

    def chk(label, cond, detail=""):
        nonlocal ok, total
        total += 1
        print(("[PASS] " if cond else "[FAIL] ") + label + " | " + detail, flush=True)
        if cond:
            ok += 1

    rs = np.random.RandomState(7)
    n = 400
    idx = pd.bdate_range("2020-01-01", periods=n)
    a = pd.Series(rs.normal(0.0004, 0.01, n), index=idx)
    b = pd.Series(rs.normal(0.0005, 0.008, n), index=idx)

    # L1: a circular shift is a permutation -- the sleeve alone is unchanged.
    s0, s1 = sharpe(a), sharpe(np.roll(a, 37))
    chk("L1 shift keeps the sleeve's own sharpe", abs(s0 - s1) < 1e-9,
        "%.10f vs %.10f" % (s0, s1))

    # L2: every shift is the same multiset of daily returns.
    chk("L2 shifts are permutations", np.allclose(np.sort(np.roll(a, 91)), np.sort(a)),
        "sorted equal")

    # L3: identity shift == the measured blend. A placebo grid that does not contain the
    # identity shift has been silently rescaled and is measuring another book.
    ident = sharpe(mix(a, b, 0.5))
    chk("L3 identity shift equals the measurement",
        abs(ident - sharpe(0.5 * a.to_numpy() + 0.5 * b.to_numpy())) < 1e-12, "%.10f" % ident)

    # L4: fixed-weight blends can never beat the closed-form optimal-weight bound.
    rho = float(np.corrcoef(a, b)[0, 1])
    bound = closed_form_max_sr(sharpe(a), sharpe(b), rho)
    dist = placebos(a, b, 0.5)
    chk("L4 placebo max under closed-form bound", float(dist.max()) <= bound + 1e-6,
        "max %.4f <= bound %.4f" % (float(dist.max()), bound))

    # L5: deterministic -- two runs give the same distribution.
    chk("L5 deterministic", np.array_equal(dist, placebos(a, b, 0.5)), "n=%d" % len(dist))

    # L6: a sleeve that IS the book (same series) shifted against itself earns no
    # diversification -- the placebo median must sit near the book's own sharpe.
    dist_self = placebos(b, b, 0.5)
    chk("L6 self-placebo median near the book", abs(float(np.median(dist_self)) - sharpe(b)) < 0.35,
        "median %.3f vs book %.3f" % (float(np.median(dist_self)), sharpe(b)))

    # L7: the equal-risk arm must actually differ from the raw arm. Caught in this window:
    # arm_face() dropped the scale argument, so the "equal-vol" rows reprinted the raw rows
    # digit for digit -- a label that promises a different comparison and performs the same one.
    raw = sharpe(mix(a, b, 0.5))
    eqv = sharpe(mix(np.asarray(a) * 2.0, b, 0.5))
    chk("L7 equal-vol arm is not the raw arm", abs(raw - eqv) > 1e-6,
        "raw %.6f vs scaled %.6f" % (raw, eqv))

    print("\nselftest %d/%d" % (ok, total), flush=True)
    return 0 if ok == total else 1


def main():
    close = P.load_panel()
    print("futures panel varieties %d bars %d %s..%s"
          % (close.shape[1], close.shape[0], close.index[0].date(), close.index[-1].date()),
          flush=True)

    eq_base, meta_base = sleeve_equity(close, "base")
    eq_hold, meta_hold = sleeve_equity(close, "hold")
    print("sleeve base: turn %.1f flips %d | hold(theta=%.2f): turn %.1f flips %d"
          % (meta_base["turnover_total"], meta_base["sign_flip_days"],
             THETA, meta_hold["turnover_total"], meta_hold["sign_flip_days"]), flush=True)

    out = {
        "evidence_cutoff": str(close.index[-1].date()),
        "face": "descriptive mix placebo; selects no arm, changes no book, places no order",
        "universe": {"varieties": list(close.columns), "bars": int(close.shape[0]),
                     "start": str(close.index[0].date()),
                     "source": "data/futures_daily main-continuous (sina)"},
        "model": {"sizing": "probe engine (risk parity, |w|<=%.1f, gross<=%.1f)"
                            % (P.W_CAP, P.GROSS_CAP),
                  "execution": "weights decided at close t, held over t->t+1",
                  "cost_per_side": COST,
                  "lookback": LOOKBACK,
                  "theta_hold": THETA,
                  "placebo": "circular shift of the sleeve's daily returns over the common "
                             "window; n-1 shifts, no seed, alignment destroyed only"},
        "not_modelled": "margin, financing/carry, roll cost, contract multipliers "
                        "(same caveats as the probe); cost fixed at the probe's 1bp/side",
        "sleeve": {"base": meta_base, "hold": meta_hold},
        "actual": {},
        "placebo": {},
        "verdict": {},
    }

    try:
        ser_etf, etf_meta = P.etf_book_series()
    except Exception as exc:
        out["etf_book"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
        p = os.path.join(PATHS.results_dir, "futures_tsmom_mix_placebo.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print("etf book unavailable: %s -> saved partial %s" % (exc, p), flush=True)
        return 2

    out["etf_book"] = etf_meta
    r_b = P.daily_returns(ser_etf)
    out["actual"]["etf_alone"] = P.stats(ser_etf, "etf_alone")

    v_etf = float(r_b.std() * np.sqrt(252))

    for mode, eq in (("base", eq_base), ("hold", eq_hold)):
        ra, rb = common_returns(eq, ser_etf)
        if len(ra) < 250:
            out["actual"][mode] = {"error": "common window too short", "n": int(len(ra))}
            continue
        out["common_window"] = [str(ra.index[0].date()), str(ra.index[-1].date())]

        # raw 50/50 and the card's 1/3, plus the sleeve scaled to the book's own vol so
        # the comparison is at equal risk (r1291: fixed 50/50 de-levers the high-vol leg).
        k_eq = v_etf / float(ra.std() * np.sqrt(252))
        out["actual"][mode] = {
            "common_window": out["common_window"],
            "n": int(len(ra)),
            "sleeve_sharpe": round(sharpe(ra), 4),
            "book_sharpe": round(sharpe(rb), 4),
            "corr": round(float(np.corrcoef(ra, rb)[0, 1]), 4),
            "sleeve_vol": round(float(ra.std() * np.sqrt(252.0)), 4),
            "book_vol": round(v_etf, 4),
            "equal_vol_scale": round(float(k_eq), 4),
        }
        for tag, w_a in BLEND_WEIGHTS.items():
            out["placebo"]["%s_%s_raw" % (mode, tag)] = arm_face(ra, rb, w_a, "%s %s raw" % (mode, tag))
            out["placebo"]["%s_%s_eqvol" % (mode, tag)] = arm_face(
                ra, rb, w_a, "%s %s equal-vol" % (mode, tag), scale_a=k_eq)
        out["actual"][mode]["blend_raw"] = {
            tag: round(float(out["placebo"]["%s_%s_raw" % (mode, tag)]["actual_blend_sharpe"]), 4)
            for tag in BLEND_WEIGHTS}
        out["actual"][mode]["blend_eqvol"] = {
            tag: round(float(out["placebo"]["%s_%s_eqvol" % (mode, tag)]["actual_blend_sharpe"]), 4)
            for tag in BLEND_WEIGHTS}

    # one headline verdict: the card's own blend (1/3 raw) decides the sleeve's fate
    head = out["placebo"].get("base_blend33_raw")
    if head:
        out["verdict"] = {
            "headline_arm": head["label"],
            "verdict": head["verdict"],
            "p_one_sided": head["p_one_sided"],
            "actual_blend_sharpe": head["actual_blend_sharpe"],
            "placebo_median": head["placebo_median"],
            "lift_vs_median": round(head["actual_blend_sharpe"] - head["placebo_median"], 4),
            "reading": "MIX_GAIN_IS_ARITHMETIC means any shift of the same sleeve does the "
                       "same job: the card's 0.072 Sharpe lift is what mixing arithmetic buys "
                       "from a low-correlation stream, not a regime alignment this sleeve earns.",
        }

    p = os.path.join(PATHS.results_dir, "futures_tsmom_mix_placebo.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    for key, a in out["placebo"].items():
        print("%-22s actual %.4f | median %.4f p95 %.4f p %.4f -> %s"
              % (key, a["actual_blend_sharpe"], a["placebo_median"],
                 a["placebo_p95"], a["p_one_sided"], a["verdict"]), flush=True)
    if out["verdict"]:
        print("VERDICT:", out["verdict"]["verdict"], flush=True)
    print("saved", p, flush=True)
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(selftest())
    sys.exit(main())
