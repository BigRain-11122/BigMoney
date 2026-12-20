"""Bench cell (candidate 2, research/BENCH-NEXT.md): paired trend on ten futures.

Question (four-gate test (a), same as every cell): can a long/short *pair*
construction -- long the strongest momentum products, short the weakest -- cut
the vol of the trend book enough to buy statistical power?  The plain
long/short trend arm (bench_fut_trend) had MDE ~8.6pp on 9.7y; a market-neutral
pair book is expected around 5-6% vol -> MDE ~3.5pp.

Protocol: same frozen bench_core protocol (roll jumps excluded, weekly
re-strike, 3bp/side on notional turnover, split 2024-01-01, buy-and-hold next
to it).  Criteria frozen before the run (BENCH-NEXT.md #2 + bench addendum):

  P1  full-sample net annualised >= 4.0%
  P2  out-of-sample (2024-01-01+) net annualised >= 3.0%
  P3  both halves of the sample positive
  P4  drop the best calendar year -> still >= 1.0%/yr
  P5  random-pairing control p < 0.05 (pairing by rank must beat arbitrary
      long/short pairs of the same universe and gross exposure)
  P6  bench addendum: beats vol-matched equal-risk buy-and-hold of the same
      basket by >= 2.0pp/yr at the same 8% vol

GO only if all six pass.  Arms (one construction each, no tuning grid):
  pair2      long top-2 by 12m-1m score, short bottom-2, equal risk with the
             shared target vol (10%), weekly re-strike
  demean     sign(score) risk weights, cross-sectionally demeaned (dollar
             neutral), weekly re-strike

This cell doesn't trade anything and doesn't touch production.
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402

OUT_JSON = os.path.join(bc.RESULTS, "bench_fut_pair_trend.json")
OUT_MD = os.path.join(bc.RESEARCH, "BENCH-FUT-PAIR-TREND.md")

SPLIT = "2024-01-01"
TARGET_VOL = 0.10
MAX_W = 2.0
GRID = bc.REBALANCE_BARS
K = 2
CONTROL_DRAWS = 200
CONTROL_SEED = 20261220
MDE_Z = 2.8  # two-sided 5% / 80% power, approx

# ---- frozen thresholds ----------------------------------------------------
P1_FULL_PCT = 4.0
P2_OOS_PCT = 3.0
P4_DROP_BEST_PCT = 1.0
P5_P = 0.05

ARMS = ["pair2", "demean"]


def tsmom_score(closes, lookback=252, skip=21):
    out = {}
    for c, s in closes.items():
        out[c] = (s.shift(skip) / s.shift(lookback + skip) - 1.0).where(
            s.shift(lookback + skip).notna())
    return pd.DataFrame(out)


def _weights_at(score_row, vol_row, mode, k=K, rng=None):
    """One bar's weights {code: w}. rng not None -> random pairing control."""
    names = [c for c in score_row.index
             if np.isfinite(score_row[c]) and np.isfinite(vol_row[c]) and vol_row[c] > 0]
    w = {}
    if mode == "pair2":
        if len(names) < 4:
            return w
        if rng is None:
            order = sorted(names, key=lambda c: -score_row[c])
            longs, shorts = order[:k], order[-k:]
        else:
            pick = rng.permutation(len(names))
            longs = [names[i] for i in pick[:k]]
            shorts = [names[i] for i in pick[k:2 * k]]
        n_leg = len(longs) + len(shorts)
        for c in longs:
            w[c] = (TARGET_VOL / math.sqrt(n_leg)) / vol_row[c]
        for c in shorts:
            w[c] = -(TARGET_VOL / math.sqrt(n_leg)) / vol_row[c]
    elif mode == "demean":
        if len(names) < 2:
            return w
        signs = [1.0 if score_row[c] > 0 else (-1.0 if score_row[c] < 0 else 0.0) for c in names]
        if rng is not None:
            signs = list(rng.permutation(signs))
        raw = {}
        for c, s in zip(names, signs):
            raw[c] = s * (TARGET_VOL / math.sqrt(len(names))) / vol_row[c]
        mean = sum(raw.values()) / len(names)
        for c in names:
            w[c] = raw[c] - mean
    return w


def build_positions(score, vols, mode, rng=None, grid=GRID, max_w=MAX_W):
    cols = list(score.columns)
    rows = []
    for i in range(len(score.index)):
        if i % grid == 0:
            r = _weights_at(score.iloc[i], vols.iloc[i], mode, rng=rng)
            rows.append([r.get(c, np.nan) for c in cols])
        else:
            rows.append([np.nan] * len(cols))
    pos = pd.DataFrame(rows, index=score.index, columns=cols)
    pos = pos.ffill().fillna(0.0)
    return pos.clip(-max_w, max_w)


def ann_of(net):
    return float(np.mean(net.values) * bc.TRADING_DAYS)


def mde_pp(vol_pct, years):
    """Minimum detectable edge (pp/yr) at 80% power, two-sided 5%."""
    if not years or years <= 0:
        return None
    return round(MDE_Z * (vol_pct / 100.0) / math.sqrt(years) * 100.0, 2)


def run_arm(mode, score, vols, dates, rets, common_start):
    rframe = pd.DataFrame(rets).reindex(score.index)
    pos = build_positions(score, vols, mode)
    gross, net, turn = bc.apply_costs(pos, rframe)
    net = net.reindex(dates).fillna(0.0)
    common = net.index >= common_start
    reading = bc.split_perf(net.values[common], dates[common], split=SPLIT)

    # random-pairing control: same universe, same gross per leg, pairing random
    rng = np.random.default_rng(CONTROL_SEED)
    sample = []
    for _ in range(CONTROL_DRAWS):
        p = build_positions(score, vols, mode, rng=rng)
        _, n2, _ = bc.apply_costs(p, rframe)
        n2 = n2.reindex(dates).fillna(0.0)
        sample.append(ann_of(n2[common]))
    sample = np.array(sample)
    real = ann_of(net[common])
    ctrl = {
        "draws": CONTROL_DRAWS,
        "real_ann_pct": round(real * 100.0, 2),
        "null_mean_ann_pct": round(float(sample.mean()) * 100.0, 2),
        "null_p95_ann_pct": round(float(np.percentile(sample, 95)) * 100.0, 2),
        "p_value": round(float((sample >= real).mean()), 4),
    }

    per_product = {}
    pnl = (pos.shift(1) * rframe).reindex(dates)[common]
    tot = float(pnl.sum().sum())
    for c in pos.columns:
        v = float(pnl[c].sum())
        per_product[c] = round(v / tot * 100.0, 1) if abs(tot) > 1e-12 else 0.0

    checks = {
        "P1_full_ge_4pct": bool(reading["full"]["ann_pct"] is not None
                                and reading["full"]["ann_pct"] >= P1_FULL_PCT),
        "P2_oos_ge_3pct": bool(reading["oos"]["ann_pct"] is not None
                               and reading["oos"]["ann_pct"] >= P2_OOS_PCT),
        "P3_both_halves_positive": bool(
            reading.get("first_half_ann_pct") is not None
            and reading.get("second_half_ann_pct") is not None
            and reading["first_half_ann_pct"] > 0
            and reading["second_half_ann_pct"] > 0),
        "P4_drop_best_ge_1pct": bool(
            reading["full"]["drop_best_year_ann_pct"] is not None
            and reading["full"]["drop_best_year_ann_pct"] >= P4_DROP_BEST_PCT),
        "P5_control_p_lt_0.05": bool(ctrl["p_value"] < P5_P),
    }
    return {
        "arm": mode,
        "verdict": bc.verdict_of(checks),
        "checks": checks,
        "common_window": reading["full"],
        "oos_2024_after": reading["oos"],
        "first_half_ann_pct": reading.get("first_half_ann_pct"),
        "second_half_ann_pct": reading.get("second_half_ann_pct"),
        "mde_pp": mde_pp(reading["full"]["vol_pct"], reading["full"]["n"] / bc.TRADING_DAYS),
        "gross_ann_pct": round(float(np.mean(gross.reindex(dates)[common])) * bc.TRADING_DAYS * 100, 2),
        "turnover_per_year": round(float(turn.reindex(dates)[common].sum()) * bc.TRADING_DAYS
                                   / max(int(common.sum()), 1), 2),
        "cost_drag_ann_pct": round((float(np.mean(gross.reindex(dates)[common]))
                                    - float(np.mean(net[common]))) * bc.TRADING_DAYS * 100, 2),
        "control": ctrl,
        "per_product_pnl_share_pct": per_product,
        "net_series": net[common],
    }


def buy_and_hold(dates, closes, rets, vols, common_start):
    sig = {c: pd.Series(1.0, index=s.index).where(s.notna()) for c, s in closes.items()}
    pos, _ = bc.vol_weighted_positions(sig, vols, target_vol=TARGET_VOL)
    if pos is None:
        return None
    _, net, turn = bc.apply_costs(pos, rets)
    net = net.reindex(dates).fillna(0.0)
    common = net.index >= common_start
    rd = bc.split_perf(net.values[common], dates[common], split=SPLIT)
    return {
        "common_window": rd["full"],
        "oos_2024_after": rd["oos"],
        "turnover_per_year": round(float(turn.reindex(dates)[common].sum()) * bc.TRADING_DAYS
                                   / max(int(common.sum()), 1), 2),
        "mde_pp": mde_pp(rd["full"]["vol_pct"], rd["full"]["n"] / bc.TRADING_DAYS),
    }


def render_md(payload):
    lines = [
        "# Futures paired trend (bench candidate 2: does pairing buy statistical power?)",
        "",
        f"evidence cutoff {payload['evidence_cutoff']} | generated {payload['generated']} | "
        f"bars {payload['coverage']['bars']} ({payload['coverage']['start']} -> "
        f"{payload['coverage']['end']}) | products {payload['coverage']['n_products']}",
        "",
        "Criteria frozen before the run: P1 full net annual >= 4%; P2 out-of-sample (2024+) "
        ">= 3%; P3 both halves positive; P4 drop best year >= 1%; P5 random-pairing "
        "control p<0.05; P6 (bench addendum) beats vol-matched equal-risk buy-and-hold "
        "by >= 2pp/yr at the same 8% vol. GO only if all six pass.",
        "",
        "## Reading",
        "",
        "| arm | verdict | full ann | vol | sharpe | mdd | MDE | OOS ann | drop best | control p | @8% vol | hold @8% | beats hold | turnover/yr |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for a in payload["arms"]:
        f, o = a["common_window"], a["oos_2024_after"]
        lines.append(
            f"| {a['arm']} | **{a['verdict']}** | {bc.fmt_pct(f['ann_pct'])} | "
            f"{bc.fmt_pct(f['vol_pct'])} | {bc.fmt_num(f['sharpe'])} | {bc.fmt_pct(f['mdd_pct'])} | "
            f"{a['mde_pp']}pp | {bc.fmt_pct(o['ann_pct'])} | "
            f"{bc.fmt_pct(f['drop_best_year_ann_pct'])} | {a['control']['p_value']} | "
            f"{a.get('vol_matched_8pct_ann_pct')}% | {a.get('hold_vol_matched_8pct_ann_pct')}% | "
            f"{a.get('beats_hold_by_pp')}pp | {a['turnover_per_year']} |")
    bh = payload.get("benchmark_buy_and_hold")
    if bh:
        f, o = bh["common_window"], bh["oos_2024_after"]
        bh8 = round(f["ann_pct"] * 8.0 / f["vol_pct"], 2) if f["vol_pct"] else None
        lines.append(f"| buy_and_hold_equal_risk | — | {bc.fmt_pct(f['ann_pct'])} | "
                     f"{bc.fmt_pct(f['vol_pct'])} | {bc.fmt_num(f['sharpe'])} | "
                     f"{bc.fmt_pct(f['mdd_pct'])} | {bh['mde_pp']}pp | "
                     f"{bc.fmt_pct(o['ann_pct'])} | — | — | {bh8}% | {bh8}% | 0.0pp | "
                     f"{bh['turnover_per_year']} |")
    lines += ["", "## Yearly net (%)", ""]
    years = sorted({int(y) for a in payload["arms"] for y in a["common_window"]["years"]})
    lines.append("| arm | " + " | ".join(str(y) for y in years) + " |")
    lines.append("|" + "---|" * (len(years) + 1))
    for a in payload["arms"]:
        cells = [str(a["common_window"]["years"].get(str(y), a["common_window"]["years"].get(y, "—")))
                 for y in years]
        lines.append(f"| {a['arm']} | " + " | ".join(cells) + " |")
    lines += ["", "## What the control says", ""]
    for a in payload["arms"]:
        c = a["control"]
        lines.append(f"- **{a['arm']}**: real {c['real_ann_pct']}%/yr vs random-pairing null "
                     f"mean {c['null_mean_ann_pct']}% / p95 {c['null_p95_ann_pct']}% "
                     f"-> p={c['p_value']} ({c['draws']} draws).")
    lines.append("")
    lines.append("Control numbers are arithmetic-mean annualised returns over the common "
                 "window (bench_core's convention, same as `random_sign_control`); the "
                 "table's `full ann` is geometric CAGR. On a series with a -97% drawdown "
                 "(demean) the two readings diverge sharply and the arithmetic real number "
                 "is the one printed here.")
    lines += ["", "## The power premise (BENCH-NEXT.md #2)", ""]
    pp = payload.get("power_premise") or {}
    if pp:
        lines.append(f"- predicted: vol 5-6% -> MDE ~3.5pp. realized vol "
                     + ", ".join(f"{k} {v}%" for k, v in pp["realized_vol_pct"].items())
                     + "; realized MDE "
                     + ", ".join(f"{k} {v}pp" for k, v in pp["realized_mde_pp"].items())
                     + f" -> premise met: **{pp['met']}**.")
        lines.append("- why the vol did not fall to 5-6%: the shared bench sizing puts "
                     "target/sqrt(N)/vol on each leg and caps a leg at 2.0x; the low-vol "
                     "bond legs (T/TF/TS) hit the cap, and a long leg plus a short leg often "
                     "are the same asset class (equity index long vs bond short), whose "
                     "risk does not cancel. The pair book is long/short in *name*, not "
                     "beta-neutral by construction.")
    lines += ["", "## Notes (what this cell does not claim)", "",
              "- No parameter grid: k=2 and the 12m-1m score were fixed in the docstring before the run.",
              "- No basis/carry overlay: the index-futures carry question lives in `idx_fut_basis`.",
              "- Same frozen bench protocol: roll jumps excluded, weekly re-strike, 3bp/side on turnover.",
              "- This is a measurement face: nothing is adopted, nothing is traded."]
    return "\n".join(lines) + "\n"


def run():
    bc.weight_priority()
    panel = bc.load_futures_products()
    if len(panel) < 5:
        return {"ok": False, "error": f"only {len(panel)} futures files usable"}
    dates, closes, rets, vols = bc.align_futures(panel)
    score = tsmom_score(closes)
    vols_frame = pd.DataFrame(vols).reindex(dates)

    vol_live = vols_frame.notna().sum(axis=1)
    eligible = vol_live[vol_live >= 5].index
    common_start = eligible.min() if len(eligible) else dates[0]

    arms = []
    for mode in ARMS:
        arms.append(run_arm(mode, score, vols_frame, dates, rets, common_start))

    series = pd.DataFrame({a["arm"]: a.pop("net_series") for a in arms})
    corr = {x: {y: round(float(series[x].corr(series[y])), 2) for y in series.columns}
            for x in series.columns}

    bh = buy_and_hold(dates, closes, rets, vols, common_start)

    # Bench addendum (criteria_addendum in bench_fut_trend): a GO must also beat
    # vol-matched equal-risk buy-and-hold of the same basket by >= 2.0pp/yr.
    # Both series are scaled to a common 8% vol (linear in vol by construction).
    if bh and bh["common_window"]["vol_pct"]:
        hold8 = round(bh["common_window"]["ann_pct"] * 8.0 / bh["common_window"]["vol_pct"], 2)
        for a in arms:
            v = a["common_window"]["vol_pct"]
            a["vol_matched_8pct_ann_pct"] = round(a["common_window"]["ann_pct"] * 8.0 / v, 2)
            a["hold_vol_matched_8pct_ann_pct"] = hold8
            a["beats_hold_by_pp"] = round(a["vol_matched_8pct_ann_pct"] - hold8, 2)
            a["checks"]["P6_beats_hold_2pp"] = bool(a["beats_hold_by_pp"] >= 2.0)
            a["verdict"] = bc.verdict_of(a["checks"])

    payload = {
        "cell": "fut_pair_trend",
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": str(dates[-1].date()),
        "criteria": {"P1_full_pct": P1_FULL_PCT, "P2_oos_pct": P2_OOS_PCT,
                     "P4_drop_best_pct": P4_DROP_BEST_PCT, "P5_p": P5_P,
                     "k": K, "target_vol": TARGET_VOL, "grid": GRID,
                     "control_draws": CONTROL_DRAWS, "control_seed": CONTROL_SEED},
        "coverage": {"bars": int(len(dates)), "start": str(dates[0].date()),
                     "end": str(dates[-1].date()), "n_products": int(len(panel)),
                     "products": sorted(panel)},
        "arms": arms,
        "arm_correlation": corr,
        "benchmark_buy_and_hold": bh,
        "verdict": {a["arm"]: a["verdict"] for a in arms},
        "go_count": sum(1 for a in arms if a["verdict"] == "GO"),
        "power_premise": {
            "assumed_vol_pct": "5-6%",
            "assumed_mde_pp": 3.5,
            "realized_vol_pct": {a["arm"]: a["common_window"]["vol_pct"] for a in arms},
            "realized_mde_pp": {a["arm"]: a["mde_pp"] for a in arms},
            "met": bool(any(a["common_window"]["vol_pct"] <= 6.5 for a in arms)),
        },
    }
    bc.write_json(OUT_JSON, payload)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(payload))
    return payload


def selftest():
    """Offline legs: pairing topology, neutral construction, cost identity, MDE."""
    idx = pd.date_range("2020-01-01", periods=40, freq="B")
    names = ["A", "B", "C", "D", "E", "F"]
    score = pd.DataFrame({n: np.linspace(1.0, 6.0, 40) + i for i, n in enumerate(names)},
                         index=idx)
    vols = pd.DataFrame({n: 0.2 for n in names}, index=idx)
    # 1. pair2: exactly k long and k short, dollar-neutral direction on ranks
    w = _weights_at(score.iloc[-1], vols.iloc[-1], "pair2")
    longs = [c for c, v in w.items() if v > 0]
    shorts = [c for c, v in w.items() if v < 0]
    assert len(longs) == K and len(shorts) == K, (longs, shorts)
    assert set(longs) == {"F", "E"} and set(shorts) == {"A", "B"}, (longs, shorts)
    # 2. demean: cross-sectional weights sum to zero (dollar neutral)
    wd = _weights_at(score.iloc[-1], vols.iloc[-1], "demean")
    assert abs(sum(wd.values())) < 1e-12, sum(wd.values())
    # 3. cost identity: with zero cost net == gross
    pos = build_positions(score, vols, "pair2")
    rets = pd.DataFrame({n: 0.0 for n in names}, index=idx)
    g, n0, t = bc.apply_costs(pos, rets, cost_bp_side=0.0)
    assert float((g - n0).abs().max()) == 0.0
    # 4. cost > 0 drains exactly turnover * bp
    g2, n2, t2 = bc.apply_costs(pos, rets, cost_bp_side=3.0)
    # row 0 has no prior position, so gross is NaN there and fillna(0) drops the
    # stub cost; the identity holds on every bar that actually held a position
    diff = float((g2.iloc[1:] - n2.iloc[1:] - t2.iloc[1:] * 3.0 / 10000.0).abs().max())
    assert diff < 1e-12, diff
    # 5. MDE shrinks with time and grows with vol
    assert mde_pp(10.0, 4.0) == round(2.8 * 0.10 / 2.0 * 100.0, 2)
    assert mde_pp(5.0, 4.0) < mde_pp(10.0, 4.0)
    # 6. control picks k long and k short from live names, not the ranks
    rng = np.random.default_rng(1)
    wr = _weights_at(score.iloc[-1], vols.iloc[-1], "pair2", rng=rng)
    assert sum(1 for v in wr.values() if v > 0) == K
    assert sum(1 for v in wr.values() if v < 0) == K
    return True


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        ok = selftest()
        print("selftest 6/6 PASS" if ok else "selftest FAIL")
        sys.exit(0 if ok else 1)
    out = run()
    if not out.get("ok", True):
        print(json.dumps(out))
        sys.exit(2)
    print(json.dumps({"verdict": out["verdict"], "go_count": out["go_count"],
                      "evidence_cutoff": out["evidence_cutoff"]}))
