#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Is the IF-vs-510300 sawtooth *orderable* once you bill the borrow and the toll?

WHY THIS FILE EXISTS
--------------------
r2378 (scripts/fut_overnight_intraday_split.py) measured the sawtooth, r2381
(scripts/idx_fut_sawtooth_basis_attribution.py) explained it, and both stopped
one step short of the only question that decides anything:

    16.10%/yr of overnight spread and -13.94%/yr of intraday spread are GROSS
    numbers on a notional that has to be carried, borrowed and paid for twice
    a day. What is left after the toll, on the capital actually locked up?

The gross figures are not tradable as printed. Each of the two legs is a
*large* daily gross with a *very large* daily standard deviation, and the ways
to harvest it are not symmetric:

  ARM-B  intraday   long 510300 at the open, short IF        gross = -d_intra
         No borrow: an index futures short needs margin, not a securities
         lender. Costs = ETF commission+slip x2, IF fee+slip x2. One round
         trip per day, and you are flat overnight so ETF dividends and the
         ex-dividend price step never touch you.

  ARM-A  overnight   long IF at the close, short 510300       gross = +d_gap
         Needs an ETF securities loan for every night held: 融券费率 is charged
         per day on notional (8.0 / 9.5 / 10.6%/yr are the three rates a
         reader is quoted), plus the same two round-trip tolls.

Both arms lock 112% of notional (ETF cash 100% + IF margin 12%), so a return
on notional is not a return on capital. Every reading below is printed in
both units.

WHY A GATE, AND WHY AN EXPANDING ONE
------------------------------------
r2381 showed the spread scales with the basis (perfect quintile monotonicity,
permutation p=0.001), which is the only reason a conditional trade is worth
anyone's time: trading fewer days at a bigger gross is how a fixed per-trade
toll gets amortised. But a gate fitted on the full sample is a look-ahead: the
threshold a reader would have had on day t is the expanding 80th percentile of
the basis as of t-1, never the whole panel's. The unconditional arm is printed
beside the gated arm so a reader can see what the gate actually bought.

COSTS ARE THE ANSWER, SO THEY ARE PRINTED AS A BREAK-EVEN
---------------------------------------------------------
Instead of arguing about which commission schedule is real, the face reports
the all-in toll per side at which each arm still clears the hurdle. If that
number is below what a real broker charges, no schedule rescues the trade.

Shapes
------
  python scripts/idx_fut_sawtooth_orderable.py run
  python scripts/idx_fut_sawtooth_orderable.py --check
  python scripts/idx_fut_sawtooth_orderable.py selftest
"""

import io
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

from bench_core import TRADING_DAYS  # noqa: E402
from idx_fut_sawtooth_basis_attribution import (  # noqa: E402
    PAIRS,
    legs_with_basis,
    load_pair,
)

OUT = os.path.join(ROOT, "results", "idx_fut_sawtooth_orderable.json")
RESEARCH = os.path.join(ROOT, "research", "SAWTOOTH-ORDERABLE.md")

CAPITAL_MULT = 1.12          # ETF cash 100% + IF margin 12%
BORROW_RATES = (8.0, 9.5, 10.6)   # 融券费率 %/yr, charged on notional per day
HURDLE_PCT = 5.0             # return on capital a reader would demand
GATE_Q = 0.80                # expanding quantile used to pick the gated days
MIN_GATE_OBS = 250           # no gate until this many prior days exist
COST_SCENARIOS = (
    # name, ETF commission bp/side, ETF slippage bp/side, IF fee bp/side, IF slippage bp/side
    ("retail", 2.5, 1.5, 0.23, 1.5),
    ("institutional", 0.5, 0.5, 0.23, 0.5),
)


# --------------------------------------------------------------------------
# trade bookkeeping
# --------------------------------------------------------------------------
def arm_returns(legs, arm):
    """Per-day gross for one arm, on the notional both legs carry."""
    if arm == "intraday":
        # long ETF intraday, short IF intraday -> -(futures intraday - ETF intraday)
        return -legs["d_intra"].to_numpy(dtype=float)
    # long IF overnight, short ETF overnight -> futures overnight - ETF overnight
    return legs["d_gap"].to_numpy(dtype=float)


def gate_series(legs, arm, q=GATE_Q, min_obs=MIN_GATE_OBS, col=None):
    """Expanding-quantile gate using only what was knowable before the leg.

    Intraday leg starts at the open: its basis is b_open of that same bar, which
    is published before the trade. Overnight leg starts at the previous close:
    its basis is b_close_lag, i.e. yesterday's close basis, also prior.
    For each date the threshold is the q-quantile of the STRICTLY EARLIER basis
    values, and NaN until min_obs of them exist.
    """
    col = col or ("b_open" if arm == "intraday" else "b_close_lag")
    x = legs[col].to_numpy(dtype=float)
    th = np.full(len(x), np.nan)
    for i in range(len(x)):
        prior = x[:i]
        prior = prior[np.isfinite(prior)]
        if len(prior) >= min_obs:
            th[i] = float(np.quantile(prior, q))
    return x, th


def _measured_span(idx, fallback):
    """Years actually spanned by the bars being annualised.

    A per-year slice or a gated subset does not span the panel: annualising it
    by the panel's length shrinks a 50-day year to 5 days of exposure (that is
    how a 6.7%/yr slice once printed 0.84%) and annualising a gated subset by
    the calendar rate multiplies it 5.9x. The span is read off the bars that
    remain, so every reading carries its own denominator.
    """
    if len(idx) < 2:
        return fallback
    span = (idx[-1] - idx[0]).days / 365.25
    return span if span > 0.2 else fallback


def stale_open_mask(legs, bp=5.0):
    """Days whose ETF opening print did not move from the prior close.

    The intraday arm buys at the ETF open and sells at the ETF close, and its
    gate reads the basis at that same open. If the opening auction print were
    stale (equal to yesterday's close on a quiet day) the basis at the open
    would be biased in exactly the direction that flatters the arm: a too-low
    print makes the basis look rich AND makes the open-to-close return look
    big. So the print gets its own census, and the arm is re-measured with
    those days removed. `eg` is the ETF's overnight return, already on the frame.
    """
    eg = np.abs(legs["eg"].to_numpy(dtype=float)) * 1e4
    return eg < bp


def stats(x, per_year=None):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 30:
        return None
    m = float(x.mean())
    sd = float(np.std(x, ddof=1))
    t = m / (sd / math.sqrt(n)) if sd > 0 else 0.0
    return {
        "n": int(n),
        "mean_bp": round(m * 1e4, 3),
        "sd_bp": round(sd * 1e4, 3),
        "t": round(t, 3),
        "ann_pct_notional": round(m * (per_year if per_year else TRADING_DAYS) * 100.0, 3),
    }


def toll_bp(scn):
    """All-in round-trip toll in bp of notional, both legs, two sides each."""
    _, e_comm, e_slip, f_fee, f_slip = scn
    return 2.0 * (e_comm + e_slip) + 2.0 * (f_fee + f_slip)


def borrow_bp_per_day(rate_pct):
    return rate_pct / 100.0 / TRADING_DAYS * 1e4


def evaluate(legs, arm, years_span, scn=None, borrow_pct=0.0,
             gated=False, years=None, gate_col=None, exclude_stale=False):
    """Net return on notional / on capital for one arm under one cost setting."""
    gross = arm_returns(legs, arm)
    mask = np.isfinite(gross)
    if gated:
        if arm != "intraday":
            # the overnight arm gates on the OTHER tail and has its own evaluator
            raise ValueError("overnight gating goes through _evaluate_overnight_gated")
        x, th = gate_series(legs, arm, col=gate_col)
        # premium days carry the bigger intraday spread (r2381: q4 -16.91bp)
        mask &= np.isfinite(th) & (x > th)
    if exclude_stale:
        mask &= ~stale_open_mask(legs)
    if years is not None:
        mask &= np.isin(legs.index.year, years)
    g = gross[mask]
    if len(g) < 30:
        return None
    per_day_cost = (toll_bp(scn) if scn else 0.0) / 1e4
    if arm == "overnight":
        per_day_cost += borrow_bp_per_day(borrow_pct) / 1e4
    net = g - per_day_cost
    traded_days = len(g)
    span = _measured_span(legs.index[mask], years_span)
    dpy = len(g) / span
    st_g = stats(g, dpy)
    st_n = stats(net, dpy)
    out = {
        "arm": arm,
        "gated": bool(gated),
        "traded_days": int(traded_days),
        "gross": st_g,
        "net": st_n,
        "toll_bp_roundtrip": round(toll_bp(scn), 3) if scn else 0.0,
        "borrow_pct_per_year": borrow_pct if arm == "overnight" else 0.0,
        "net_ann_pct_notional": st_n["ann_pct_notional"] if st_n else None,
        "net_ann_pct_capital": (round(st_n["ann_pct_notional"] / CAPITAL_MULT, 3)
                                if st_n else None),
    }
    return out


def gate_mask_overnight(legs, q=1.0 - GATE_Q, min_obs=MIN_GATE_OBS):
    """Expanding bottom-level threshold for the overnight arm (prior data only)."""
    x = legs["b_close_lag"].to_numpy(dtype=float)
    th = np.full(len(x), np.nan)
    for i in range(len(x)):
        prior = x[:i]
        prior = prior[np.isfinite(prior)]
        if len(prior) >= min_obs:
            th[i] = float(np.quantile(prior, q))
    return x, th


def arm_clears(block):
    """Would a reader put money on this arm?

    Six conditions, all read off the published block so that `--check` can
    recompute the verdict from the face alone and catch a face whose verdict
    disagrees with its own arithmetic:

      1. gated institutional net beats the hurdle
      2. the net has a t of at least 2 (6.5%/yr printed without a t is a story)
      3. the gate pays on the PRIOR-CLOSE basis too -- a gate that only works
         when it can read the same bar's ETF open print is measuring the print
      4. at least four years have >=10 traded days (a 2-year sample is an anecdote)
      5. no more than a third of those years lose money
      6. excluding 2023, the average still clears the hurdle
    """
    g = block.get("gated", {}).get("institutional")
    if not g or not g.get("net_ann_pct_capital"):
        return False
    if g["net_ann_pct_capital"] < HURDLE_PCT:
        return False
    if not g.get("net") or g["net"]["t"] < 2.0:
        return False
    rb = block.get("robustness") or {}
    if rb:
        alt = rb.get("alt_gate_prior_close_basis") or {}
        if (alt.get("net_ann_pct_capital") or -99) < HURDLE_PCT:
            return False
    py = block.get("per_year") or {}
    vals = [v["net_ann_pct_capital"] for v in py.values() if v and v.get("n", 0) >= 10]
    if len(vals) < 4:
        return False
    if sum(1 for v in vals if v < 0) > len(vals) // 3:
        return False
    ex2023 = [v["net_ann_pct_capital"] for k, v in py.items()
              if k != "2023" and v and v.get("n", 0) >= 10]
    if ex2023 and (sum(ex2023) / len(ex2023)) < HURDLE_PCT:
        return False
    return True


def break_even_toll_bp(gross_bp_per_day, days_per_year, hurdle_pct_capital):
    """All-in toll per round trip (bp of notional) that still clears the hurdle."""
    need_ann_notional = hurdle_pct_capital * CAPITAL_MULT
    need_per_day_bp = need_ann_notional / (days_per_year * 100.0) * 1e4
    return round(gross_bp_per_day - need_per_day_bp, 3)


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------
def run():
    fcode, ecode, epath, ipath = PAIRS[0]
    loaded = load_pair(fcode, epath, ipath)
    if not loaded:
        print("FATAL: pair %s/%s not loadable" % (fcode, ecode))
        return 2
    j, n_roll = loaded
    legs = legs_with_basis(j)
    if len(legs) < 500:
        print("FATAL: only %d aligned bars" % len(legs))
        return 2

    years_span = (legs.index[-1] - legs.index[0]).days / 365.25
    days_per_year = len(legs) / years_span
    recent_years = sorted(set(legs.index.year))[-5:]

    face = {
        "tool": "idx_fut_sawtooth_orderable",
        "evidence_cutoff": str(legs.index[-1].date()),
        "pair": {"futures": fcode, "cash": ecode},
        "n_bars": int(len(legs)),
        "n_rolls_dropped": int(n_roll),
        "span": {"first": str(legs.index[0].date()), "last": str(legs.index[-1].date()),
                 "years": round(years_span, 2)},
        "days_per_year": round(days_per_year, 2),
        "capital_multiple_assumed": CAPITAL_MULT,
        "hurdle_pct_of_capital": HURDLE_PCT,
        "gate": {"quantile": GATE_Q, "min_obs": MIN_GATE_OBS,
                 "rule": "expanding quantile of the leg's own start basis, prior data only"},
        "arms": {},
    }

    for arm in ("intraday", "overnight"):
        block = {"unconditional": {}, "gated": {}, "per_year": {}}
        for scn in COST_SCENARIOS:
            borrow = BORROW_RATES[1] if arm == "overnight" else 0.0
            u = evaluate(legs, arm, years_span, scn=scn, borrow_pct=borrow)
            block["unconditional"][scn[0]] = u
        # gated: intraday uses top-quintile basis, overnight bottom-quintile
        for scn in COST_SCENARIOS:
            borrow = BORROW_RATES[1] if arm == "overnight" else 0.0
            if arm == "intraday":
                g = evaluate(legs, arm, years_span, scn=scn, borrow_pct=borrow, gated=True)
            else:
                g = _evaluate_overnight_gated(legs, years_span, scn, borrow)
            block["gated"][scn[0]] = g
        # per-year on the institutional gated arm (the most favourable honest case)
        scn_inst = {c[0]: c for c in COST_SCENARIOS}["institutional"]
        for y in sorted(set(legs.index.year)):
            borrow = BORROW_RATES[1] if arm == "overnight" else 0.0
            if arm == "intraday":
                r = evaluate(legs, arm, years_span, scn=scn_inst,
                             borrow_pct=borrow, gated=True, years=[y])
            else:
                r = _evaluate_overnight_gated(legs, years_span, scn_inst, borrow, years=[y])
            block["per_year"][str(y)] = (
                {"net_ann_pct_capital": r["net_ann_pct_capital"], "n": r["traded_days"]}
                if r else None)
        # break-even toll at the gated trade rate
        g_days = (block["gated"]["institutional"] or {}).get("traded_days")
        g_mean_bp = ((block["gated"]["institutional"] or {}).get("gross") or {}).get("mean_bp")
        if g_days and g_mean_bp is not None:
            block["break_even_toll_bp"] = break_even_toll_bp(
                g_mean_bp, g_days / years_span, HURDLE_PCT)
        # robustness: does the gate need the same-day ETF open print?
        if arm == "intraday":
            stale = stale_open_mask(legs)
            block["robustness"] = {
                "stale_open_days": int(stale.sum()),
                "stale_open_share_pct": round(100.0 * float(stale.mean()), 2),
                "alt_gate_prior_close_basis": evaluate(
                    legs, arm, years_span, scn=scn_inst, gated=True, gate_col="b_close_lag"),
                "gated_ex_stale_open": evaluate(
                    legs, arm, years_span, scn=scn_inst, gated=True, exclude_stale=True),
            }
        face["arms"][arm] = block

    # verdict
    orderable = [a for a in ("intraday", "overnight") if arm_clears(face["arms"][a])]
    face["verdict"] = "ORDERABLE" if orderable else "NOT_ORDERABLE_AFTER_TOLL"
    face["orderable_arms"] = orderable
    face["recent_years"] = recent_years

    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    write_research(face)
    print("wrote %s" % OUT)
    print("verdict=%s arms=%s cutoff=%s bars=%d"
          % (face["verdict"], ",".join(orderable) or "-", face["evidence_cutoff"], face["n_bars"]))
    for arm in ("intraday", "overnight"):
        b = face["arms"][arm]
        u = (b["unconditional"].get("institutional") or {}).get("net_ann_pct_capital")
        g = (b["gated"].get("institutional") or {}).get("net_ann_pct_capital")
        be = b.get("break_even_toll_bp")
        print("  %-9s net_on_capital uncond=%s gated=%s break_even_toll=%sbp/rt"
              % (arm, u, g, be))
    return 0


def _evaluate_overnight_gated(legs, years_span, scn, borrow_pct, years=None):
    gross = arm_returns(legs, "overnight")
    mask = np.isfinite(gross)
    x, th = gate_mask_overnight(legs)
    mask &= np.isfinite(th) & (x < th)
    if years is not None:
        mask &= np.isin(legs.index.year, years)
    g = gross[mask]
    if len(g) < 30:
        return None
    per_day_cost = toll_bp(scn) / 1e4 + borrow_bp_per_day(borrow_pct) / 1e4
    net = g - per_day_cost
    span = _measured_span(legs.index[mask], years_span)
    dpy = len(g) / span
    st_g = stats(g, dpy)
    st_n = stats(net, dpy)
    return {
        "arm": "overnight", "gated": True, "traded_days": int(len(g)),
        "gross": st_g, "net": st_n,
        "toll_bp_roundtrip": round(toll_bp(scn), 3),
        "borrow_pct_per_year": borrow_pct,
        "net_ann_pct_notional": st_n["ann_pct_notional"],
        "net_ann_pct_capital": round(st_n["ann_pct_notional"] / CAPITAL_MULT, 3),
    }


def write_research(face):
    a = face["arms"]
    def f(v, nd=2):
        return "—" if v is None else ("%.*f" % (nd, v))
    lines = []
    lines.append("# IF / 510300 锯齿：扣掉借券和双边过路费之后还能不能下单\n")
    lines.append("- 数据截止 **%s** · %d bar（丢 %d 个移仓日）· %s→%s（%.2f 年）"
                 % (face["evidence_cutoff"], face["n_bars"], face["n_rolls_dropped"],
                    face["span"]["first"], face["span"]["last"], face["span"]["years"]))
    lines.append("- 资本占用假设 **%.0f%%** 名义（ETF 现金 100%% + IF 保证金 12%%）；门槛=资本 **%.0f%%/年**"
                 % (face["capital_multiple_assumed"] * 100, face["hurdle_pct_of_capital"]))
    lines.append("- 判词 **%s**（可下单臂：%s）\n"
                 % (face["verdict"], ", ".join(face["orderable_arms"]) or "无"))
    lines.append("## 两条臂的净收益（对名义 / 对资本）\n")
    lines.append("| 臂 | 毛（年化,名义） | 机构费后 无条件 | 机构费后 择日 | 零售费后 择日 | 盈亏平衡过路费 |")
    lines.append("|---|---|---|---|---|---|")
    for arm in ("intraday", "overnight"):
        b = a[arm]
        g_ = (b["gated"].get("institutional") or {}).get("gross") or {}
        u = (b["unconditional"].get("institutional") or {}).get("net_ann_pct_capital")
        g = (b["gated"].get("institutional") or {}).get("net_ann_pct_capital")
        r = (b["gated"].get("retail") or {}).get("net_ann_pct_capital")
        lines.append("| %s | %s%% | %s%% | %s%% | %s%% | %s bp/往返 |"
                     % (arm, f(g_.get("ann_pct_notional")), f(u), f(g), f(r),
                        f(b.get("break_even_toll_bp"), 1)))
    lines.append("")
    lines.append("- 隔夜臂的借券按 **9.5%%/年** 逐日计（%.2f bp/夜）；另外两档 8.0/10.6 见 JSON。"
                 % borrow_bp_per_day(9.5))
    lines.append("- 择日=用**前一日之前**的基差扩展分位（80%）定阈值，升水日只做日内、贴水日只做隔夜——"
                 "阈值不含当日数据，所以这不是事后挑日子。\n")
    lines.append("## 逐年（机构费后择日臂，对资本 %%）\n")
    years = sorted({y for arm in ("intraday", "overnight") for y in a[arm]["per_year"]})
    lines.append("| 年 | 日内臂 | 隔夜臂 |")
    lines.append("|---|---|---|")
    for y in years:
        row = []
        for arm in ("intraday", "overnight"):
            v = a[arm]["per_year"].get(y)
            row.append("—" if not v else "%s%%（%d天）" % (f(v["net_ann_pct_capital"]), v["n"]))
        lines.append("| %s | %s | %s |" % (y, row[0], row[1]))
    lines.append("")
    lines.append("## 读法\n")
    lines.append("毛收益很大（隔夜 +16%%/年、日内 +14%%/年）而日波动 25bp 量级，意味着"
                 "**这是一个每天都要付一遍过路费的交易**：一年 244 次往返，每次 5bp 就是 12%/年。"
                 "所以本面的关键读数不是毛收益，而是「盈亏平衡过路费」——真实券商费率低于它才有意义。")
    lines.append("")
    lines.append("隔夜臂还要额外付融券费（8~10.6%/年，逐夜计）。那笔钱不是手续费而是一条腿的租金，"
                 "它把 +16% 的毛直接吃掉一半以上，剩下的部分再被双边费扣一遍。")
    lines.append("")
    with io.open(RESEARCH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------
def check():
    if not os.path.exists(OUT):
        print("STALE: face missing %s" % OUT)
        return 3
    face = json.load(io.open(OUT, encoding="utf-8"))
    legs = None
    loaded = load_pair(PAIRS[0][0], PAIRS[0][2], PAIRS[0][3])
    if not loaded:
        print("STALE: pair no longer loadable")
        return 3
    j, _ = loaded
    legs = legs_with_basis(j)
    cutoff = str(legs.index[-1].date())
    if face.get("evidence_cutoff") != cutoff:
        print("STALE: face cutoff %s, panel cutoff %s" % (face.get("evidence_cutoff"), cutoff))
        return 3
    # the verdict must follow its own arithmetic
    v = face.get("verdict")
    arms = [a for a in ("intraday", "overnight") if arm_clears(face["arms"][a])]
    want = "ORDERABLE" if arms else "NOT_ORDERABLE_AFTER_TOLL"
    if v != want:
        print("CHECK FAILED: verdict=%s but arms clearing every gate=%s" % (v, arms))
        return 1
    if sorted(face.get("orderable_arms") or []) != sorted(arms):
        print("CHECK FAILED: orderable_arms=%s but recomputed=%s"
              % (face.get("orderable_arms"), arms))
        return 1
    print("OK cutoff=%s verdict=%s bars=%d" % (cutoff, v, face["n_bars"]))
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def _synthetic(n=700, gross_bp=17.0, sd_bp=45.0, seed=11, drift=0.0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-01", periods=n)
    g = (gross_bp + drift + rng.normal(0.0, sd_bp, n)) / 1e4
    b = np.linspace(-90, 20, n) + rng.normal(0.0, 20.0, n)
    return pd.DataFrame({
        "d_gap": g, "d_intra": -g,
        "b_close": b, "b_open": b, "b_close_lag": np.concatenate([[np.nan], b[:-1]]),
    }, index=idx)


def selftest():
    checks = []

    # 1. net = gross - toll exactly, and the toll is two sides of two legs
    legs = _synthetic()
    scn = {c[0]: c for c in COST_SCENARIOS}["institutional"]
    u = evaluate(legs, "intraday", 2.70, scn=scn)
    want = u["gross"]["mean_bp"] - toll_bp(scn)
    checks.append(("net = gross - round-trip toll",
                   abs(u["net"]["mean_bp"] - want) < 1e-6))
    checks.append(("toll counts two sides per leg",
                   abs(toll_bp(scn) - (2 * (0.5 + 0.5) + 2 * (0.23 + 0.5))) < 1e-9))

    # 2. capital arithmetic: capital return is notional return / multiple
    checks.append(("capital return divides by 1.12",
                   abs(u["net_ann_pct_capital"] * CAPITAL_MULT - u["net_ann_pct_notional"]) < 1e-3))

    # 3. the gate must never read the current bar
    x, th = gate_series(legs, "intraday")
    same = all((not np.isfinite(th[i])) or
               abs(th[i] - float(np.quantile(x[:i][np.isfinite(x[:i])], GATE_Q)) if i >= MIN_GATE_OBS else 0.0) < 1e-9
               for i in range(MIN_GATE_OBS, min(len(x), 400)))
    checks.append(("gate threshold built from prior bars only", same))
    # poison the future: changing later values must not move an early threshold
    legs2 = legs.copy()
    legs2.iloc[500:, legs2.columns.get_loc("b_open")] = 9999.0
    _, th2 = gate_series(legs2, "intraday")
    checks.append(("future basis cannot move a past threshold",
                   np.allclose(th[:450], th2[:450], equal_nan=True)))

    # 4. borrow is charged per night, not per year
    a = evaluate(legs, "overnight", 2.70, scn=scn, borrow_pct=9.5)
    b = evaluate(legs, "overnight", 2.70, scn=scn, borrow_pct=0.0)
    diff_bp = a["net"]["mean_bp"] - b["net"]["mean_bp"]
    checks.append(("borrow costs 9.5pct/yr = %.2fbp/night" % borrow_bp_per_day(9.5),
                   abs(diff_bp + borrow_bp_per_day(9.5)) < 5e-3))

    # 5. verdict must follow the hurdle: a big enough gross clears it, a small one does not
    big = _synthetic(gross_bp=60.0, sd_bp=20.0)
    small = _synthetic(gross_bp=3.0, sd_bp=20.0)
    gb = evaluate(big, "intraday", 2.70, scn=scn)
    sm = evaluate(small, "intraday", 2.70, scn=scn)
    checks.append(("60bp/day clears the hurdle after institutional toll",
                   gb["net_ann_pct_capital"] > HURDLE_PCT))
    checks.append(("3bp/day does not clear the hurdle",
                   sm["net_ann_pct_capital"] < HURDLE_PCT))

    # 6. gating must trade strictly fewer days than the unconditional arm and
    #    must not invent days it did not have
    gt = evaluate(_synthetic(gross_bp=17.0), "intraday", 2.70, scn=scn, gated=True)
    un = evaluate(_synthetic(gross_bp=17.0), "intraday", 2.70, scn=scn)
    checks.append(("gated arm trades fewer days",
                   gt is not None and gt["traded_days"] < un["traded_days"]))

    # 7. break-even toll arithmetic
    be = break_even_toll_bp(17.0, 244, HURDLE_PCT)
    checks.append(("break-even toll = gross/day - hurdle/day",
                   abs(be - (17.0 - HURDLE_PCT * CAPITAL_MULT / (244 * 100.0) * 1e4)) < 5e-3))

    # 8. a zero-gross arm must never be called orderable by the hurdle test
    zero = _synthetic(gross_bp=0.0, sd_bp=10.0)
    z = evaluate(zero, "intraday", 2.70, scn=scn)
    checks.append(("zero gross stays below hurdle", z["net_ann_pct_capital"] < 0))

    # 9. a gated arm is annualised at ITS OWN traded-day rate, not the panel's:
    #    annualising ~41 traded days a year by 241 calendar days overstates 5.9x.
    #    The implied exposure rate is ann/mean, and it must sit strictly below
    #    the panel's own rate because the gate throws most days away.
    gated9 = evaluate(_synthetic(gross_bp=17.0), "intraday", 2.70, scn=scn, gated=True)
    implied_dpy = gated9["gross"]["ann_pct_notional"] * 100.0 / gated9["gross"]["mean_bp"]
    panel_dpy = 700 / 2.70
    checks.append(("gated arm annualised by its own traded-day rate",
                   0 < implied_dpy < 0.9 * panel_dpy))

    bad = [n for n, ok_ in checks if not ok_]
    for n, ok_ in checks:
        print(("[PASS] " if ok_ else "[FAIL] ") + n)
    print("selftest %d/%d" % (len(checks) - len(bad), len(checks)))
    return 1 if bad else 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "run":
        return run()
    if cmd in ("--check", "check"):
        return check()
    if cmd == "selftest":
        return selftest()
    print("unknown command %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
