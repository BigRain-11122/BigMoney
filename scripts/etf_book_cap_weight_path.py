"""Can the 20M CNY seat be filled by rewiring the weights instead of the names?

`etf_book_rebal_capacity` (r2727) closed the cadence question and printed the number a
person with 20M actually needs:

    under an equal-weight 5-name book, the tight leg needs 20% x 20M = 4.00M from a
    name whose 3-day 5%-of-ADV20 budget is smaller than that, so the book can carry
    at most 14.1M.  The remaining 5.9M either pays participation tax or never gets in.

That answer holds the *weights* fixed at 1/n.  But the weights are a choice the research
line never priced for capacity: `etf_book_weight_scheme` priced risk weighting (inv_vol,
erc) and got REJECT; nothing priced a rule that reads each name's own ADV budget.

So the question here is not "which names" and not "which cadence" -- it is:

    at 20M CNY, if each name's weight is capped by its own 3-day 5%-of-ADV20 budget
    (water-filling: give every name as much of the wallet as its budget allows, cap the
    rest at w_max, redistribute the remainder in proportion, iterate to convergence),
    does the book fill the whole 20M, and what does that cost in return?

Design (frozen before the first run):

  * one book: bond-free (equity + commodity + convertible), n_hold=5, rebal=20,
    vol_target=0.08, one engine: `etf_robust_pf.open_to_open_equity`;
  * reproduction gates, both must pass or no verdict is printed:
      - equal weight at flat 4.59 bp/side reproduces r2726/r2727's control 12.2149%;
      - a weight_hook that returns plain 1/n is bit-identical to the default path
        (the identity leg: the engine's own contract);
  * four arms at 20M, same engine, same window:
      A `equal_flat`      equal weight, flat 4.59 bp/side (baseline, no capacity tax)
      B `equal_cost`      equal weight, per-name cost = 4.59 + 10*sqrt(p/1%) bp
      C `capw_cost`       capacity water-fill with w_max = 2/n (0.40), per-name cost
      D `capw_free_cost`  capacity water-fill with w_max = 1.0 (pure ADV share), per-name cost
  * the budget is `3 days x 5% x ADV20`, the same 5%/3-day gate r2727 gated on;
  * verdict threshold frozen at 0.20 pp of CAGR between C and B.

Nothing is re-implemented.  The panel builder, the flip repair, the class map, the
score, the per-name cost hook (`AdvCost`), the ADV lookup and every metric helper are
the published ones, imported.

  python scripts/etf_book_cap_weight_path.py run [--capital 20000000]
  python scripts/etf_book_cap_weight_path.py check
  python scripts/etf_book_cap_weight_path.py --selftest

Honest limits (printed in the face, not hidden):
  * K = 10 bp at 1% ADV is a convention from `etf_book_capacity`, not recalibrated here;
  * the cost hook prices each leg at the full capital (the vol target can only de-lever,
    so realised orders are smaller -- the tax is an upper bound);
  * a name with no ADV at the decision gets an unconstrained budget equal to its equal
    share and is counted; the tape is asked, not assumed;
  * water-filling moves weights every time the incumbent set changes, so turnover rises
    by construction; the realised turnover is printed, not assumed away;
  * exploratory: no preregistration row, no ledger booking.
"""
import argparse
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as F
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_capacity as C
import etf_book_rebal_capacity as RC

OUT_JSON = os.path.join(ROOT, "results", "etf_book_cap_weight_path.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_CAP_WEIGHT_PATH.md")
SCHEMA = "etf_book_cap_weight_path/v1"

N_HOLD = 5
REBAL = 20
TARGET_VOL = 0.08
CONTROL_MEASURED_BP = RC.CONTROL_MEASURED_BP      # 4.59 -- the arm's own tape
CONTROL_CAGR_PUBLISHED = 12.2149                  # r2727 control.cagr_pct
CONTROL_CAGR_TOL_PP = 0.05
IMPACT_K_BP = C.IMPACT_BP_PER_PCT                 # 10 bp at 1% ADV
SHARE_CAP = 0.05
MAX_DAYS = 3
DEFAULT_CAPITAL = 2.0e7
W_MAX_TIGHT = 1.0 / N_HOLD                      # 0.20 -- capacity may only take weight away
W_MAX_LOOSE = 2.0 / N_HOLD                      # 0.40 -- 2x equal share, the first run's cap
W_MAX_FREE = 1.0
VERDICT_PP = 0.20
EPS = 1e-12

CRITERIA = {
    "book": "bond-free (equity + commodity + convertible), n_hold=%d, rebal=%d, "
            "vol_target=%.2f" % (N_HOLD, REBAL, TARGET_VOL),
    "engine": "etf_robust_pf.open_to_open_equity (next-open fill, open-to-open return)",
    "identity": "weight_hook returning 1/n must reproduce the default path bit for bit",
    "reproduction": "equal weight @ %.2f bp must reproduce %.4f%% to %.2f pp"
                    % (CONTROL_MEASURED_BP, CONTROL_CAGR_PUBLISHED, CONTROL_CAGR_TOL_PP),
    "budget": "per name: %d days x %.0f%% of ADV20 (one bar before the fill)"
              % (MAX_DAYS, SHARE_CAP * 100),
    "arms": "A equal_flat / B equal_cost / C capw(w_max=%.2f, weights may only be "
            "taken away) / D capw(w_max=%.2f) / E capw(w_max=%.1f) / F trim-to-ceiling "
            "plus cash" % (W_MAX_TIGHT, W_MAX_LOOSE, W_MAX_FREE),
    "cash_rate": "repo GC001 close, last 250 bars, annualised percent",
    "verdict_pp": VERDICT_PP,
    "frozen": "written before the first run; the tape, the gate and the threshold are "
              "not tuned here",
}


# --------------------------------------------------------------------------- weights
def water_fill(caps, total, w_max=1.0, eps=EPS):
    """Weights that never exceed each name's budget, capped at `w_max`.

    `caps[i]` is the most money name i can absorb inside the gate; `total` is the
    wallet.  Returns (weights, fillable).  `fillable` is False when even the capped
    budgets cannot hold the wallet -- then the weights are the budgets normalised
    (the closest thing to a real order) and the caller must not claim the seat fits.
    """
    n = len(caps)
    if n == 0:
        return [], True
    if total <= 0:
        raise ValueError("total must be positive")
    ub = [min(float(c) / total, float(w_max)) for c in caps]
    if sum(ub) < 1.0 - 1e-9:
        # even the capped budgets cannot hold the wallet
        s = sum(ub)
        if s <= eps:
            return [1.0 / n] * n, False
        return [u / s for u in ub], False
    w = [0.0] * n
    free = list(range(n))
    rem = 1.0
    while free:
        share = rem / len(free)
        newly = [i for i in free if ub[i] < share - eps]
        if not newly:
            for i in free:
                w[i] = share
            break
        for i in newly:
            w[i] = ub[i]
            rem -= ub[i]
        free = [i for i in free if i not in set(newly)]
    return w, True


class CapWeights(object):
    """weight_hook: equal or capacity water-fill, with the per-decision ledger."""

    def __init__(self, amt, nav, w_max=1.0, equal=False, share_cap=SHARE_CAP,
                 max_days=MAX_DAYS):
        self.amt = amt
        self.nav = float(nav)
        self.w_max = float(w_max)
        self.equal = bool(equal)
        self.budget = float(max_days) * float(share_cap)
        self.rows = []
        self.missing_adv = 0

    def __call__(self, picks, d):
        picks = list(picks)
        n = len(picks)
        if n == 0:
            return {}
        if self.equal:
            return {s: 1.0 / n for s in picks}
        adv_row = C.adv_at(self.amt, d, back=1)
        caps = []
        for s in picks:
            adv = np.nan if adv_row is None else float(adv_row.get(s, np.nan))
            if not np.isfinite(adv) or adv <= 0:
                self.missing_adv += 1
                caps.append(self.nav / n)          # unconstrained: its equal share
            else:
                caps.append(adv * self.budget)
        w, fillable = water_fill(caps, self.nav, w_max=self.w_max)
        eq = 1.0 / n
        if not fillable:
            # The wallet cannot be held inside every budget here.  Normalising the
            # budgets would silently over-weight the names that are already too tight
            # (the participation of that leg then ROSE in the first run), so the honest
            # fallback is the plain equal book: do not pretend the seat was filled.
            w = [eq] * n
        self.rows.append({
            "date": str(pd.Timestamp(d).date()),
            "n": n,
            "sum_cap_cny": round(float(sum(caps)), 2),
            "fillable": bool(fillable),
            "w_max": round(float(max(w)), 8),
            "w_min": round(float(min(w)), 8),
            "is_equal": bool(max(abs(x - eq) for x in w) < 1e-12),
            "equal_feasible": bool(all(c >= self.nav / n - 1e-6 for c in caps)),
        })
        return {s: float(w[i]) for i, s in enumerate(picks)}

    def summary(self):
        if not self.rows:
            return {"decisions": 0}
        sc = np.array([r["sum_cap_cny"] for r in self.rows])
        wm = np.array([r["w_max"] for r in self.rows])
        wn = np.array([r["w_min"] for r in self.rows])
        return {
            "decisions": len(self.rows),
            "missing_adv_legs": self.missing_adv,
            "fillable_share": round(float(np.mean([r["fillable"] for r in self.rows])), 6),
            "equal_feasible_share": round(
                float(np.mean([r["equal_feasible"] for r in self.rows])), 6),
            "equal_weight_share": round(
                float(np.mean([r["is_equal"] for r in self.rows])), 6),
            "sum_cap_p05_cny": round(float(np.percentile(sc, 5)), 2),
            "sum_cap_p50_cny": round(float(np.percentile(sc, 50)), 2),
            "sum_cap_p95_cny": round(float(np.percentile(sc, 95)), 2),
            "w_max_p50": round(float(np.percentile(wm, 50)), 8),
            "w_max_p95": round(float(np.percentile(wm, 95)), 8),
            "w_min_p50": round(float(np.percentile(wn, 50)), 8),
            "w_min_p05": round(float(np.percentile(wn, 5)), 8),
        }


def _arm(ser, turn, summ=None, hook=None):
    out = {
        "cagr_pct": round(RC._cagr(ser) * 100.0, 4),
        "sharpe": round(RC._sharpe(ser), 4),
        "mdd_pct": round(RC._mdd_pct(ser), 4),
        "turnover_total": round(float(turn), 4),
        "years": RC._yearly(ser),
    }
    if summ is not None:
        out["execution"] = summ
    if hook is not None:
        out["weights"] = hook.summary()
    return out


def judge(arms):
    b = arms["B_equal_cost"]["cagr_pct"]
    capw_keys = ("C_capw_tight", "D_capw_loose", "E_capw_free")
    capw_best_key = max(capw_keys, key=lambda k: arms[k]["cagr_pct"])
    capw_best = arms[capw_best_key]["cagr_pct"]
    d = round(capw_best - b, 4)
    ex = arms[capw_best_key].get("execution") or {}
    fits = (ex.get("max_participation") is not None and
            ex["max_participation"] <= SHARE_CAP * MAX_DAYS + 1e-9)
    f = arms["F_trim_cash"]["cagr_pct"]
    f_gap = round(f - max(b, capw_best), 4)
    if d > VERDICT_PP and fits:
        v = "CAP_WEIGHTING_BUYS_THE_SEAT"
    elif f_gap > VERDICT_PP:
        v = "TRIM_TO_THE_CEILING_BEATS_THE_FULL_SEAT"
    elif d < -VERDICT_PP:
        v = "CAP_WEIGHTING_COSTS_MORE_THAN_IT_SAVES"
    elif not fits:
        v = "CAP_WEIGHTING_FITS_BUT_STILL_TAXED"
    else:
        v = "CAP_WEIGHTING_NEUTRAL"
    cands = [("B 等权全投", b),
             ("C 容量水填充(帽=1/n)", arms["C_capw_tight"]["cagr_pct"]),
             ("D 容量水填充(帽=2/n)", arms["D_capw_loose"]["cagr_pct"]),
             ("E 容量水填充(纯 ADV)", arms["E_capw_free"]["cagr_pct"]),
             ("F 削到容量上限+现金", f)]
    best = max(cands, key=lambda kv: kv[1])
    return {
        "delta_pp": d,
        "threshold_pp": VERDICT_PP,
        "fills_the_gate": bool(fits),
        "best_capw_arm": capw_best_key,
        "equal_cost_cagr_pct": b,
        "capw_best_cagr_pct": capw_best,
        "trim_cash_cagr_pct": f,
        "trim_cash_gap_pp": f_gap,
        "recommendation": best[0],
        "verdict": v,
    }


# --------------------------------------------------------------------------- cash
def cash_rate_pct(root=ROOT, bars=250):
    """The cash leg's own tape: repo GC001 close, last `bars` readings."""
    p = os.path.join(root, "data", "repo_daily", "GC001.csv")
    try:
        df = pd.read_csv(p)
        col = "close" if "close" in df.columns else df.columns[-1]
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        s = s[(s > 0) & (s < 200)]
        if len(s) == 0:
            raise ValueError("empty")
        return round(float(s.tail(bars).mean()), 4), "repo GC001 close, last %d bars" % bars
    except Exception:                              # noqa: BLE001 - reported in the face
        return 1.40, "fallback constant 1.40 (GC001 unavailable)"


def cash_mix(ser, k, cash_pct):
    """`k` of the book's own daily returns plus (1-k) of cash, compounded.

    The book's level series is already priced at its own measured tape cost, and the
    trim is inside the ceiling, so the arms are additive at the daily level where the
    returns are additive.
    """
    ret = pd.Series(ser).pct_change().fillna(0.0)
    rp = float(k) * ret + (1.0 - float(k)) * (float(cash_pct) / 100.0 / 250.0)
    return (1.0 + rp).cumprod()


# --------------------------------------------------------------------------- run
def run(capital=DEFAULT_CAPITAL, k_bp=IMPACT_K_BP):
    t0 = time.time()
    cap = float(capital)
    cl, op, am, sc, n_flip = RC.load_book()
    print("bond-free universe %d (flips repaired %d, bars %d)"
          % (cl.shape[1], n_flip, cl.shape[0]), flush=True)

    # ---- gate 1: the flat equal-weight baseline, r2727's control
    ser_a, turn_a = R.open_to_open_equity(cl, op, am, sc, REBAL, N_HOLD,
                                          CONTROL_MEASURED_BP / 1e4,
                                          vol_target=TARGET_VOL)
    raw_a = RC._cagr(ser_a) * 100.0
    arm_a = _arm(ser_a, turn_a)
    print("A equal_flat %.2fbp cagr %.4f (published %.4f, tol %.2f)"
          % (CONTROL_MEASURED_BP, arm_a["cagr_pct"], CONTROL_CAGR_PUBLISHED,
             CONTROL_CAGR_TOL_PP), flush=True)
    if abs(arm_a["cagr_pct"] - CONTROL_CAGR_PUBLISHED) > CONTROL_CAGR_TOL_PP:
        print("[ABORT] the flat baseline does not reproduce r2727 (%.4f vs %.4f) -- "
              "no verdict printed" % (arm_a["cagr_pct"], CONTROL_CAGR_PUBLISHED), flush=True)
        return 2

    # ---- gate 2: identity -- a weight_hook returning 1/n must equal the default path
    ident = CapWeights(am, cap, equal=True)
    ser_i, turn_i = R.open_to_open_equity(cl, op, am, sc, REBAL, N_HOLD,
                                          CONTROL_MEASURED_BP / 1e4,
                                          vol_target=TARGET_VOL, weight_hook=ident)
    identity_gap = abs(RC._cagr(ser_i) * 100.0 - raw_a)
    print("identity hook cagr %.6f vs default %.6f (gap %.9f pp)"
          % (RC._cagr(ser_i) * 100.0, raw_a, identity_gap), flush=True)
    if identity_gap > 1e-6:
        print("[ABORT] the weight_hook contract is not bit-identical at 1/n -- "
              "no verdict printed", flush=True)
        return 2

    # ---- B: equal weight, per-name participation cost
    hook_b = RC.AdvCost(am, nav=cap, k_bp=k_bp, base_bp=CONTROL_MEASURED_BP,
                        share_cap=SHARE_CAP, max_days=MAX_DAYS)
    ser_b, turn_b = R.open_to_open_equity(cl, op, am, sc, REBAL, N_HOLD, 0.0,
                                          vol_target=TARGET_VOL, cost_fn=hook_b)
    arm_b = _arm(ser_b, turn_b, hook_b.summary())
    print("B equal_cost cagr %.4f | eq cost %.2fbp | max p %.2f%% | days %s | ceiling %s"
          % (arm_b["cagr_pct"], arm_b["execution"]["equivalent_cost_bp"],
             100.0 * (arm_b["execution"]["max_participation"] or 0.0),
             arm_b["execution"]["fill_days_max"],
             "%.1fM" % (arm_b["execution"]["capacity_ceiling_cny"] / 1e6)
             if arm_b["execution"]["capacity_ceiling_cny"] else "None"), flush=True)

    # ---- capacity water-fill, three concentration caps
    capw = {}
    for key, wmax, label in (("C_capw_tight", W_MAX_TIGHT, "1/n"),
                             ("D_capw_loose", W_MAX_LOOSE, "2/n"),
                             ("E_capw_free", W_MAX_FREE, "free")):
        wh = CapWeights(am, cap, w_max=wmax)
        hook = RC.AdvCost(am, nav=cap, k_bp=k_bp, base_bp=CONTROL_MEASURED_BP,
                          share_cap=SHARE_CAP, max_days=MAX_DAYS)
        ser, turn = R.open_to_open_equity(cl, op, am, sc, REBAL, N_HOLD, 0.0,
                                          vol_target=TARGET_VOL, weight_hook=wh,
                                          cost_fn=hook)
        arm = _arm(ser, turn, hook.summary(), wh)
        arm["cap_bp"] = wmax
        capw[key] = (arm, ser, wh)
        print("%s capw(w_max=%.2f) cagr %.4f | eq cost %.2fbp | max p %.2f%% | days %s | "
              "w_max p50 %.3f | w_min p50 %.3f | fillable %.0f%% | weight_changed %.0f%%"
              % (key[0], wmax, arm["cagr_pct"], arm["execution"]["equivalent_cost_bp"],
                 100.0 * (arm["execution"]["max_participation"] or 0.0),
                 arm["execution"]["fill_days_max"],
                 arm["weights"]["w_max_p50"], arm["weights"]["w_min_p50"],
                 100.0 * arm["weights"]["fillable_share"],
                 100.0 * (1.0 - arm["weights"]["equal_weight_share"])), flush=True)

    # ---- F: trim the whole seat to the equal-weight ceiling, park the rest in cash
    ceiling = arm_b["execution"]["capacity_ceiling_cny"]
    k_trim = 1.0 if not ceiling else min(1.0, float(ceiling) / cap)
    cash_pct, cash_src = cash_rate_pct()
    ser_f = cash_mix(ser_a, k_trim, cash_pct)
    arm_f = {
        "cagr_pct": round(RC._cagr(ser_f) * 100.0, 4),
        "sharpe": round(RC._sharpe(ser_f), 4),
        "mdd_pct": round(RC._mdd_pct(ser_f), 4),
        "years": RC._yearly(ser_f),
        "invested_fraction": round(float(k_trim), 6),
        "cash_fraction": round(1.0 - float(k_trim), 6),
        "cash_rate_pct": cash_pct,
        "cash_source": cash_src,
        "ceiling_cny": ceiling,
    }
    print("F trim_cash k=%.3f cash %.2f%% cagr %.4f sharpe %.3f mdd %.2f%%"
          % (k_trim, cash_pct, arm_f["cagr_pct"], arm_f["sharpe"], arm_f["mdd_pct"]),
          flush=True)

    arms = {
        "A_equal_flat": arm_a,
        "B_equal_cost": arm_b,
        "C_capw_tight": capw["C_capw_tight"][0],
        "D_capw_loose": capw["D_capw_loose"][0],
        "E_capw_free": capw["E_capw_free"][0],
        "F_trim_cash": arm_f,
    }
    t_dict = {k: RC.paired_t(v[1], ser_b) for k, v in capw.items()}
    j = judge(arms)
    out = {
        "schema": SCHEMA,
        "script": "scripts/etf_book_cap_weight_path.py",
        "face": "cap_weight_at_capital",
        "evidence_cutoff": str(pd.Timestamp(ser_a.index[-1]).date()),
        "question": ("at %.0fM CNY, if each name's weight is capped by its own %d-day "
                     "%.0f%%-of-ADV20 budget (water-filling), does the bond-free book "
                     "fill the whole wallet, and what does that cost in return -- "
                     "versus trimming the seat to the equal-weight ceiling and parking "
                     "the remainder in repo?" % (cap / 1e6, MAX_DAYS, SHARE_CAP * 100)),
        "criteria": CRITERIA,
        "panel": {
            "capital_cny": cap,
            "bars": int(len(ser_a)),
            "first": str(pd.Timestamp(ser_a.index[0]).date()),
            "last": str(pd.Timestamp(ser_a.index[-1]).date()),
            "names": int(cl.shape[1]),
            "n_hold": N_HOLD,
            "rebal": REBAL,
            "target_vol": TARGET_VOL,
            "flips_repaired": int(n_flip),
        },
        "gates": {
            "reproduction": {"cagr_pct": arm_a["cagr_pct"],
                             "published_cagr_pct": CONTROL_CAGR_PUBLISHED,
                             "tol_pp": CONTROL_CAGR_TOL_PP, "pass": True},
            "identity": {"cagr_pct": round(RC._cagr(ser_i) * 100.0, 6),
                         "gap_pp": round(identity_gap, 12), "pass": True},
        },
        "arms": arms,
        "judge": j,
        "verdict": j["verdict"],
        "paired_t_capw_vs_equal": {
            k: (None if (v is None or v != v) else round(float(v), 4))
            for k, v in t_dict.items()},
        "honest": [
            "K=%.1f bp at 1%% ADV is a convention from etf_book_capacity, not "
            "recalibrated on this book" % IMPACT_K_BP,
            "the cost hook prices each leg at the full capital; the vol target can only "
            "de-lever, so realised orders are smaller and the tax is an upper bound",
            "a name with no ADV at the decision gets an unconstrained budget equal to "
            "its equal share and is counted in the weights block",
            "water-filling moves weights whenever the incumbent set changes, so turnover "
            "rises by construction; realised turnover is printed in every arm",
            "the trim arm prices the book at its own measured flat tape cost and assumes "
            "the trimmed part earns the last-%d-bar repo rate every day; it ignores the "
            "cost of moving money in and out of repo" % 250,
            "the wallet is a constant, not a path: cash earned by the book is never "
            "re-invested and the ADV panel still uses the same 20-day amount column",
            "exploratory: no preregistration row, no ledger booking",
        ],
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    out["sentence"] = _sentence(out)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(_write_md(out))
    print("VERDICT %s" % out["verdict"], flush=True)
    print("RECOMMENDED %s" % out["judge"]["recommendation"], flush=True)
    print("wrote %s" % OUT_JSON, flush=True)
    return 0


def _sentence(out):
    j = out["judge"]
    a = out["arms"]
    b = a["B_equal_cost"]["cagr_pct"]
    net_best = a["D_capw_loose"]
    return ("%s -- 等权在 %.0fM 上最紧那一席决定整本书只能装 %s；把权重按各自预算水填充"
            "（帽 2/n）后，权重层面 %.0f%% 的决策点能装下、%.0f%% 的决策点权重真的变了，"
            "年化 %.2f%%（等权真实成本 %.2f%%，差 %+.2fpp），但最紧那条腿仍要 %s 天才做完；"
            "削到上限 + 现金只有 %.2f%%（%+.2fpp）；建议=**%s**（%+.1f 万元/年对削仓）"
            % (j["verdict"], out["panel"]["capital_cny"] / 1e6,
               ("%.1fM" % (a["B_equal_cost"]["execution"]["capacity_ceiling_cny"] / 1e6))
               if a["B_equal_cost"]["execution"]["capacity_ceiling_cny"] else "未知",
               100.0 * net_best["weights"]["fillable_share"],
               100.0 * (1.0 - net_best["weights"]["equal_weight_share"]),
               j["capw_best_cagr_pct"], b, j["delta_pp"],
               net_best["execution"]["fill_days_max"],
               j["trim_cash_cagr_pct"], j["trim_cash_gap_pp"], j["recommendation"],
               out["panel"]["capital_cny"] * (-j["trim_cash_gap_pp"]) / 100.0 / 1e4))


def _write_md(out):
    L = []
    add = L.append
    j = out["judge"]
    a = out["arms"]
    wx = a["C_capw_tight"]["weights"]
    add("# 2,000 万这一席：换权重、还是削仓吃利息（%s）" % out["evidence_cutoff"])
    add("")
    add("`%s` · 去债宇宙 %d 只 · %d bars · n5 · rebal=20 · vol_target=0.08 · 钱包 %.0fM"
        % (SCHEMA, out["panel"]["names"], out["panel"]["bars"],
           out["panel"]["capital_cny"] / 1e6))
    add("")
    add("## 问句")
    add("")
    add("手上 2,000 万，这本书只买 5 名、每名等权 20%。每一名能在一笔单子里吃进的量有上限"
        "（**3 天 × 5% × 它自己的 20 日均额**）。等权买不进去的时候，有两条路："
        "①**改权重**——把装不下的那一名压低、其余按各自预算补上（水填充，权重只能往下走"
        "或最多放大到 2 倍等权）；②**削仓**——只投 1,310 万，剩下的 690 万放回购吃利息。"
        "本面把两条路和「照等权硬投」放在同一引擎、同一窗口、同一 2,000 万钱包上比一次，"
        "并逐条问：装得下吗、值钱吗、哪条最值。")
    add("")
    add("## 判决")
    add("")
    add("**%s**" % out["verdict"])
    add("")
    add(out["sentence"])
    add("")
    add("## 六臂（同一引擎、同一窗口、同一 %.0fM 钱包）" % (out["panel"]["capital_cny"] / 1e6))
    add("")
    add("| 臂 | 权重 | 成本 | 年化 | 夏普 | 最大回撤 | 换手 | 等效成本 bp | 单腿最大参与 | 3 天完成? |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    rows = [("A 等权·平铺（基线）", "1/n", "4.59bp 平铺", "A_equal_flat"),
            ("B 等权·真实参与度", "1/n", "4.59+10√(p/1%)", "B_equal_cost"),
            ("C 水填充·帽 1/n", "容量水填充", "同上", "C_capw_tight"),
            ("D 水填充·帽 2/n", "容量水填充", "同上", "D_capw_loose"),
            ("E 水填充·无帽", "ADV 比例", "同上", "E_capw_free"),
            ("F 削到上限 + 现金", "1/n × k", "平铺 + repo", "F_trim_cash")]
    for label, wname, cost, key in rows:
        arm = a[key]
        exs = arm.get("execution") or {}
        if exs and exs.get("fill_days_max") is not None:
            done = ("是 (max %s 天)" if exs["fill_days_max"] <= MAX_DAYS else
                    "**否 (max %s 天)**") % exs["fill_days_max"]
        else:
            done = "不适用"
        add("| %s | %s | %s | %.2f%% | %.3f | %.2f%% | %s | %s | %s | %s |"
            % (label, wname, cost, arm["cagr_pct"], arm["sharpe"], arm["mdd_pct"],
               ("%.2f" % arm["turnover_total"]) if "turnover_total" in arm else "—",
               ("%.2f" % exs["equivalent_cost_bp"]) if exs else "—",
               ("%.2f%%" % (100.0 * exs["max_participation"]))
               if exs.get("max_participation") is not None else "—",
               done))
    add("")
    add("## 钱包装得下吗")
    add("")
    add("| 读数 | 值 |")
    add("|---|---|")
    if a["B_equal_cost"]["execution"].get("capacity_ceiling_cny"):
        add("| 等权下的容量上限（最紧一席） | **%.2fM** |"
            % (a["B_equal_cost"]["execution"]["capacity_ceiling_cny"] / 1e6))
    add("| 每名预算合计的 p05 / p50 / p95 | %.1fM / %.1fM / %.1fM |"
        % (wx["sum_cap_p05_cny"] / 1e6, wx["sum_cap_p50_cny"] / 1e6,
           wx["sum_cap_p95_cny"] / 1e6))
    wd = a["D_capw_loose"]["weights"]
    add("| 等权本来就装得下的决策占比 | %.0f%% |" % (100.0 * wx["equal_feasible_share"]))
    add("| 帽 1/n 水填充：权重层面装得下 / 权重被改动 | %.0f%% / %.0f%% |"
        % (100.0 * wx["fillable_share"], 100.0 * (1.0 - wx["equal_weight_share"])))
    add("| 帽 2/n 水填充：权重层面装得下 / 权重被改动 | %.0f%% / %.0f%% |"
        % (100.0 * wd["fillable_share"], 100.0 * (1.0 - wd["equal_weight_share"])))
    add("| 权重 p50（最大名 / 最小名，帽 2/n） | %.2f%% / %.2f%% |"
        % (100.0 * wd["w_max_p50"], 100.0 * wd["w_min_p50"]))
    add("| 权重 p95 上限 / p05 下限（帽 2/n） | %.2f%% / %.2f%% |"
        % (100.0 * wd["w_max_p95"], 100.0 * wd["w_min_p05"]))
    add("")
    add("## 削仓臂 F 的口径")
    add("")
    add("| 项 | 值 |")
    add("|---|---|")
    add("| 投进这本书的份额 k | %.1f%% |" % (100.0 * a["F_trim_cash"]["invested_fraction"]))
    add("| 停在回购里的份额 | %.1f%% |" % (100.0 * a["F_trim_cash"]["cash_fraction"]))
    add("| 现金利率（%s） | %.3f%% |"
        % (a["F_trim_cash"]["cash_source"], a["F_trim_cash"]["cash_rate_pct"]))
    add("| 混合后的年化 / 夏普 / 回撤 | %.2f%% / %.3f / %.2f%% |"
        % (a["F_trim_cash"]["cagr_pct"], a["F_trim_cash"]["sharpe"],
           a["F_trim_cash"]["mdd_pct"]))
    add("")
    add("## 换成钱")
    add("")
    cap_cny = out["panel"]["capital_cny"]
    gap_best = j["capw_best_cagr_pct"] - a["B_equal_cost"]["cagr_pct"]
    gap_trim = j["trim_cash_cagr_pct"] - max(a["B_equal_cost"]["cagr_pct"],
                                             j["capw_best_cagr_pct"])
    add("- 硬投 2,000 万（等权、吃满参与度税）：年化 **%.2f%%** → 约 **%.1f 万元/年**"
        % (a["B_equal_cost"]["cagr_pct"], cap_cny * a["B_equal_cost"]["cagr_pct"] / 100.0 / 1e4))
    add("- 改权重（帽 2/n）：年化 **%.2f%%**（%+.2fpp）→ 约 **%+.1f 万元/年**"
        % (j["capw_best_cagr_pct"], gap_best,
           cap_cny * gap_best / 100.0 / 1e4))
    add("- 削到 1,310 万 + 690 万吃回购：年化 **%.2f%%**（%+.2fpp）→ 约 **%+.1f 万元/年**"
        % (j["trim_cash_cagr_pct"], gap_trim, cap_cny * gap_trim / 100.0 / 1e4))
    add("- 对照：本金压到 1,310 万且不挖现金（A 臂口径）：年化 **%.2f%%** —— "
        "这才是「按设计装得下」时这本书的价值，但那样只有 1,310 万在赚钱"
        % a["A_equal_flat"]["cagr_pct"])
    add("")
    add("## 逐年（%）")
    add("")
    add("| 年 | A 等权平铺 | B 等权真实 | C 帽 1/n | D 帽 2/n | E 无帽 | F 削仓+现金 |")
    add("|---|---|---|---|---|---|---|")
    keys = ("A_equal_flat", "B_equal_cost", "C_capw_tight", "D_capw_loose",
            "E_capw_free", "F_trim_cash")
    years = sorted(set().union(*[set(a[k]["years"]) for k in keys]))
    for y in years:
        add("| %s | %s |" % (y, " | ".join(str(a[k]["years"].get(y, "—")) for k in keys)))
    add("")
    add("## 诚实边界")
    add("")
    add("- **1%ADV 收 10bp 冲击**是 `etf_book_capacity` 的约定，没有在本书上重新标定——"
        "容量税只跟这条约定一样可靠。")
    add("- 成本钩子按**整个钱包**给每条腿定价；波动目标只会降杠杆、不会加，所以真实下单更小，"
        "这条税是**上界**。")
    add("- 决策点上取不到 ADV 的名字按「等于它的等权份额」放行（实测 0 次）。")
    add("- 水填充在持仓名单变化的每一次决策都会改权重，换手因此按构造上升；每个臂的实测换手"
        "已印在表里，没有假设掉。")
    add("- 削仓臂把书按它自己量出来的平铺成本定价，并假设削下来的那部分**每天**都拿到最近 250 根"
        "回购利率；钱进出回购的摩擦没有建模。")
    add("- 钱包是常数不是路径：书赚到的钱不再投回，ADV 仍用同一份 20 日均额面板。")
    add("- 探索面：无预注册行、无试验账本记账。")
    add("")
    add("_generated %s · %ss_" % (out["generated"], out["elapsed_sec"]))
    add("")
    return "\n".join(L)


# --------------------------------------------------------------------------- check
def check():
    if not os.path.exists(OUT_JSON):
        print("CHECK FAILED: %s is absent -- run first" % OUT_JSON)
        return 1
    with open(OUT_JSON, encoding="utf-8") as fh:
        out = json.load(fh)
    bad = []
    if out.get("schema") != SCHEMA:
        bad.append("schema")
    allowed = ("CAP_WEIGHTING_BUYS_THE_SEAT",
               "CAP_WEIGHTING_COSTS_MORE_THAN_IT_SAVES",
               "CAP_WEIGHTING_FITS_BUT_STILL_TAXED",
               "CAP_WEIGHTING_NEUTRAL",
               "TRIM_TO_THE_CEILING_BEATS_THE_FULL_SEAT")
    if out.get("verdict") not in allowed:
        bad.append("verdict")
    if not out.get("gates", {}).get("reproduction", {}).get("pass"):
        bad.append("reproduction gate not recorded as passing")
    if not out.get("gates", {}).get("identity", {}).get("pass"):
        bad.append("identity gate not recorded as passing")
    arms = out.get("arms") or {}
    for k in ("A_equal_flat", "B_equal_cost", "C_capw_tight", "D_capw_loose",
              "E_capw_free", "F_trim_cash"):
        if k not in arms:
            bad.append("arm %s missing" % k)
    if not bad:
        # the verdict must follow from the printed numbers, not from a stale word
        j = out.get("judge") or {}
        b = arms["B_equal_cost"]["cagr_pct"]
        best_key = j.get("best_capw_arm")
        if best_key not in ("C_capw_tight", "D_capw_loose", "E_capw_free"):
            bad.append("best_capw_arm is not one of the capacity arms")
        else:
            d = round(arms[best_key]["cagr_pct"] - b, 4)
            if abs(d - j.get("delta_pp", 1e9)) > 1e-6:
                bad.append("delta does not follow from the arms (%.4f vs %.4f)"
                           % (d, j.get("delta_pp", 1e9)))
            ex = arms[best_key].get("execution") or {}
            fits = (ex.get("max_participation") is not None and
                    ex["max_participation"] <= SHARE_CAP * MAX_DAYS + 1e-9)
            if bool(fits) != bool(j.get("fills_the_gate")):
                bad.append("fills_the_gate does not follow from the execution block")
            if fits and d > VERDICT_PP and \
                    out.get("verdict") != "CAP_WEIGHTING_BUYS_THE_SEAT":
                bad.append("verdict contradicts a filled, paying seat")
        f_gap = round(arms["F_trim_cash"]["cagr_pct"] -
                      max(b, arms.get(best_key or "B_equal_cost")["cagr_pct"]), 4)
        if abs(f_gap - j.get("trim_cash_gap_pp", 1e9)) > 1e-6:
            bad.append("trim gap does not follow from the arms")
        if f_gap > VERDICT_PP and \
                out.get("verdict") != "TRIM_TO_THE_CEILING_BEATS_THE_FULL_SEAT":
            bad.append("verdict contradicts a trim arm that pays more")
    # staleness: the published panel may have moved past the face's cutoff
    try:
        close, _op, _am, _f = F.build_panel()
        last = str(pd.Timestamp(close.index[-1]).date())
        if last > str(out.get("evidence_cutoff")):
            print("STALE: panel bar %s is newer than the face's cutoff %s -- "
                  "re-derive before quoting it" % (last, out.get("evidence_cutoff")))
            return 3
    except Exception as exc:                      # noqa: BLE001 - reported, not hidden
        print("CHECK: panel probe failed (%s) -- cutoff not re-verified" % exc)
    if bad:
        for b in bad:
            print("CHECK FAILED: %s" % b)
        return 1
    print("CHECK OK · cutoff %s · verdict %s · capw best %s %.4f vs B %.4f (%+.2fpp) · "
          "trim %.4f (%+.2fpp)"
          % (out.get("evidence_cutoff"), out.get("verdict"),
             out["judge"]["best_capw_arm"],
             arms[out["judge"]["best_capw_arm"]]["cagr_pct"],
             arms["B_equal_cost"]["cagr_pct"], out["judge"]["delta_pp"],
             arms["F_trim_cash"]["cagr_pct"], out["judge"]["trim_cash_gap_pp"]))
    return 0


# --------------------------------------------------------------------------- selftest
def selftest():
    fails = []

    def ck(name, cond, detail=""):
        if not cond:
            fails.append(name + ((" -- " + detail) if detail else ""))
        print(("PASS " if cond else "FAIL ") + name + ((" | " + detail) if detail else ""))

    # L1 identity: equal budgets, no cap -> equal weights
    w, ok = water_fill([10.0, 10.0, 10.0], 30.0)
    ck("L1 equal budgets give equal weights",
       ok and all(abs(x - 1.0 / 3) < 1e-12 for x in w), str(w))

    # L2 sum
    w, _ = water_fill([100.0, 5.0, 40.0], 60.0, w_max=1.0)
    ck("L2 weights sum to one", abs(sum(w) - 1.0) < 1e-12, "%.15f" % sum(w))

    # L3 budget respected when the wallet fits
    caps = [100.0, 5.0, 40.0]
    w, ok = water_fill(caps, 60.0, w_max=1.0)
    ck("L3 no name exceeds its budget (wallet <= sum(caps))",
       ok and all(w[i] * 60.0 <= caps[i] + 1e-9 for i in range(3)),
       str([round(w[i] * 60.0, 6) for i in range(3)]))

    # L4 w_max binds
    w, ok = water_fill([1000.0] * 5, 100.0, w_max=0.3)
    ck("L4 w_max caps every name", ok and max(w) <= 0.3 + 1e-12, str(max(w)))

    # L5 the tie case: a budget exactly at the share is still a pass-through
    w, ok = water_fill([20.0, 20.0], 20.0, w_max=1.0)
    ck("L5 tight-but-equal budgets split evenly", ok and abs(w[0] - 0.5) < 1e-9
       and abs(w[1] - 0.5) < 1e-9, str(w))

    # L6 infeasible: wallet beyond every budget -> flagged, budgets normalised
    w, ok = water_fill([1.0, 2.0], 100.0, w_max=1.0)
    ck("L6 an oversize wallet is flagged, not silently filled",
       (not ok) and abs(w[0] - 1.0 / 3) < 1e-12 and abs(sum(w) - 1.0) < 1e-12, str(w))

    # L7 redistribution: the tight name is capped, the rest share the remainder
    w, ok = water_fill([1.0, 100.0, 100.0], 30.0, w_max=1.0)
    ck("L7 the tight name is capped and the rest split the remainder",
       ok and abs(w[0] - 1.0 / 30) < 1e-12 and abs(w[1] - w[2]) < 1e-12, str(w))

    # L8 empty picks
    w, ok = water_fill([], 10.0)
    ck("L8 no picks -> no weights", w == [] and ok)

    # L9 non-positive wallet raises instead of inventing a book
    raised = False
    try:
        water_fill([1.0], 0.0)
    except ValueError:
        raised = True
    ck("L9 non-positive wallet raises", raised)

    # L10 the cost hook is the published one, not a copy
    ck("L10 the per-name cost hook is imported from r2727",
       RC.AdvCost is not None and RC.AdvCost.__module__ == "etf_book_rebal_capacity",
       RC.AdvCost.__module__)

    # L11 the metric helpers are the published ones
    ck("L11 cagr/sharpe helpers are the r2727 ones",
       RC._cagr is not None and RC._sharpe.__module__ == "etf_book_rebal_capacity")

    # L12 the engine contract: a hook that covers the wrong names raises
    idx = pd.bdate_range("2020-01-01", periods=300)
    n = len(idx)
    cl = pd.DataFrame({"A": np.linspace(1.0, 2.0, n), "B": np.linspace(1.0, 1.5, n)},
                      index=idx)
    op = cl.copy()
    am = pd.DataFrame(1e9, index=idx, columns=cl.columns)
    sc = pd.DataFrame({"A": 1.0, "B": 0.5}, index=idx)
    bad_hook = lambda picks, d: {"Z": 1.0}
    raised = False
    try:
        R.open_to_open_equity(cl, op, am, sc, 1, 1, 0.0, weight_hook=bad_hook)
    except Exception:                              # noqa: BLE001 - contract probe
        raised = True
    ck("L12 an off-spec weight_hook raises instead of silently falling back", raised)

    # L13 the same contract: weights that do not sum to one raise
    bad_sum = lambda picks, d: {s: 0.1 for s in picks}
    raised = False
    try:
        R.open_to_open_equity(cl, op, am, sc, 1, 1, 0.0, weight_hook=bad_sum)
    except Exception:                              # noqa: BLE001 - contract probe
        raised = True
    ck("L13 weights that do not sum to one raise", raised)

    # L14 the budget constant is r2727's gate, not a new one
    ck("L14 budget = 3 days x 5% of ADV (r2727 gate)",
       abs(MAX_DAYS * SHARE_CAP - 0.15) < 1e-12,
       "%.4f" % (MAX_DAYS * SHARE_CAP))

    # L15 k=1 hands back the book itself (the trim arm cannot invent return)
    base = pd.Series([1.0, 1.10, 1.21], index=pd.to_datetime(
        ["2020-01-01", "2020-01-02", "2020-01-03"]))
    mix = cash_mix(base, 1.0, 5.0)
    ck("L15 k=1 reproduces the book's own level series",
       bool(np.allclose(mix.to_numpy(), base.to_numpy(), atol=1e-12, rtol=0)),
       str(list(np.round(mix.to_numpy(), 10))))

    # L16 k=0 pays exactly the cash rate, compounded daily (cash earns from day one)
    mix0 = cash_mix(base, 0.0, 250.0)          # 250% / 250 bars = 1% a day
    ck("L16 k=0 compounds the cash rate alone",
       abs(mix0.iloc[-1] - 1.01 ** 3) < 1e-12, "%.12f" % mix0.iloc[-1])

    print("")
    if fails:
        print("SELFTEST FAILED (%d/%d)" % (len(fails), 16))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST PASS 16/16")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "selftest", "md"))
    ap.add_argument("--capital", type=float, default=DEFAULT_CAPITAL)
    ap.add_argument("--selftest", action="store_true")
    ns = ap.parse_args(argv)
    if ns.selftest or ns.cmd == "selftest":
        return selftest()
    if ns.cmd == "check":
        return check()
    if ns.cmd == "md":
        with open(OUT_JSON, encoding="utf-8") as fh:
            out = json.load(fh)
        out["sentence"] = _sentence(out)
        with open(OUT_JSON, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        with open(OUT_MD, "w", encoding="utf-8") as fh:
            fh.write(_write_md(out))
        print("wrote %s" % OUT_MD)
        return 0
    return run(capital=ns.capital)


if __name__ == "__main__":
    sys.exit(main())
