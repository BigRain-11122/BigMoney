#!/usr/bin/env python
"""ETF composite -- which class was holding the free day?

The production face ``etf_equity_alpha`` prints gross P&L by asset class on the
``entry_lag=0`` caliber: a newly picked book starts accruing on the DECISION bar's own
open, a price that printed *before* the close the picks were read from.
``etf_book_entry_lag`` priced that free day at 1.54pp/yr on the all-class book and 0.47pp
on equity-only. This face asks the next question down: when the book hands that day back,
WHICH class loses it? A reader who is told "the gain is 1.54pp too high" will assume it
is spread evenly; if it is not, every per-class share that face prints is also wrong.

Method: the same leg chain as ``etf_equity_alpha.run_with_attribution`` (no second
implementation of the fill maths), run twice -- ``entry_lag=0`` (must reproduce every
published number, L1) and ``entry_lag=1`` -- then diff the per-class gross log
contribution bar by bar.

Self-checks (a face that cannot reproduce the published arm is not a second opinion):
  L1  lag0 gross by class == results/etf_equity_alpha.json attribution.gross_cum_log_by_class
  L2  lag1 total gross <= lag0 total gross  (handing back a free day can only remove money)
  L3  sum of per-class (lag1 - lag0) == total (lag1 - lag0)   (the split adds back up)

Usage:
    python scripts/etf_equity_alpha_lag_attribution.py run
    python scripts/etf_equity_alpha_lag_attribution.py check
    python scripts/etf_equity_alpha_lag_attribution.py selftest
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
from config import PATHS

PUBLISHED = os.path.join(PATHS.results_dir, "etf_equity_alpha.json")
OUT_JSON = os.path.join(PATHS.results_dir, "etf_equity_alpha_lag_attribution.json")
OUT_MD = os.path.join(PATHS.root, "research", "ETF_EQUITY_ALPHA_LAG_ATTRIBUTION.md")

TOL_L1 = 1e-4          # lag0 must reproduce the published gross by class
TOL_L3 = 5e-4          # the split must add back up (per-class rounding, 4dp x 6 x 2 arms)
FREE_DAY_NOTE = (
    "decide at close t, own from open t+1 (entry_lag=1) vs the decision bar's own open "
    "(entry_lag=0, every number etf_equity_alpha prints)"
)


def aggregate(contrib):
    """Sum per-class gross log contribution over the bars of a leg chain.

    Mirrors ``etf_equity_alpha.main`` step 3 exactly so the lag0 arm can be compared to
    the published face at all.
    """
    df = pd.DataFrame([{"date": d, "total": t, "cost": c,
                        **{("r_" + k): v for k, v in rc.items()}}
                       for d, t, rc, c in contrib]).set_index("date")
    tot_gross = df[[c for c in df.columns if c.startswith("r_")]].sum(axis=0)
    by_class = {k.replace("r_", ""): float(v) for k, v in tot_gross.items()}
    return by_class, float(df["cost"].sum()), int(len(df))


def build():
    """Load the panel once and run both calibers on it (the leg maths is shared)."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    score_all = E.build_score(close, amt, feats)

    ser0, contrib0, turn0, _ = A.run_with_attribution(
        close, openp, amt, score_all, cls, entry_lag=0)
    ser1, contrib1, turn1, _ = A.run_with_attribution(
        close, openp, amt, score_all, cls, entry_lag=1)
    return {
        "n_flip": n_flip, "cls": cls, "close": close,
        "ser0": ser0, "ser1": ser1,
        "contrib0": contrib0, "contrib1": contrib1,
        "turn0": turn0, "turn1": turn1,
    }


def compose(pack, published=None):
    """Turn the two leg chains into the published payload plus its self-checks."""
    b0, c0, n0 = aggregate(pack["contrib0"])
    b1, c1, n1 = aggregate(pack["contrib1"])
    classes = sorted(set(b0) | set(b1))
    delta = {k: round(b1.get(k, 0.0) - b0.get(k, 0.0), 4) for k in classes}

    g0, g1 = sum(b0.values()), sum(b1.values())
    total_delta = g1 - g0

    # L1: the lag0 arm must be the published face, not a look-alike
    l1_detail = {}
    l1_ok = True
    if published:
        for k in classes:
            want = float(published.get(k, 0.0))
            got = float(b0.get(k, 0.0))
            l1_detail[k] = {"published": round(want, 4), "reproduced": round(got, 4),
                            "diff": round(got - want, 4)}
            if abs(got - want) > TOL_L1:
                l1_ok = False
    else:
        l1_ok = None
        l1_detail = {"note": "published face missing; lag0 could not be cross-checked"}

    l2_ok = total_delta <= 1e-9                       # handing back a day cannot add money
    # L3 has two teeth: the two arms must cover the same classes (a missing class would
    # silently be read as 0), and the rounded per-class deltas must still add back up.
    l3_ok = (set(b0) == set(b1)) and abs(sum(delta.values()) - total_delta) <= TOL_L3

    # which class carries the free day: biggest |delta| wins
    free_day_share = {}
    if abs(total_delta) > 1e-9:
        free_day_share = {k: round(delta[k] / total_delta * 100.0, 1) for k in classes}
    losers = sorted(((k, delta[k]) for k in classes if delta[k] < 0),
                    key=lambda kv: kv[1])

    if not losers:
        verdict = "NO_CLASS_LOSES_THE_DAY"           # unexpected: the day was free
    else:
        worst = losers[0]
        if abs(total_delta) > 1e-9 and abs(worst[1]) / abs(total_delta) >= 0.6:
            verdict = "FREE_DAY_WAS_%s" % worst[0].upper()
        else:
            verdict = "FREE_DAY_WAS_SPREAD"

    cutoff = None
    try:
        cutoff = str(pd.Timestamp(pack["ser1"].index.max()).date())
    except Exception:
        pass

    return {
        "face": "etf_equity_alpha_lag_attribution",
        "evidence_cutoff": cutoff,
        "execution": FREE_DAY_NOTE,
        "bars": n0,
        "flip_cells_repaired": int(pack["n_flip"]),
        "gross_cum_log_by_class": {
            "lag0": {k: round(v, 4) for k, v in b0.items()},
            "lag1": {k: round(v, 4) for k, v in b1.items()},
            "delta": delta,
        },
        "gross_share_pct_lag1": (
            {k: round(v / g1 * 100.0, 1) for k, v in b1.items()} if abs(g1) > 1e-12 else {}),
        "free_day_share_pct": free_day_share,
        "total_gross_log": {"lag0": round(g0, 4), "lag1": round(g1, 4),
                            "delta": round(total_delta, 4)},
        "cost_drag_cum": {"lag0": round(c0, 4), "lag1": round(c1, 4)},
        "turnover": {"lag0": round(float(pack["turn0"]), 2),
                     "lag1": round(float(pack["turn1"]), 2)},
        "verdict": verdict,
        "self_checks": {
            "L1_reproduces_published": l1_ok,
            "L1_detail": l1_detail,
            "L2_correction_removes_money": bool(l2_ok),
            "L3_split_adds_back_up": bool(l3_ok),
            "tolerances": {"L1": TOL_L1, "L3": TOL_L3},
        },
    }


def run():
    published = None
    if os.path.exists(PUBLISHED):
        with open(PUBLISHED, encoding="utf-8") as f:
            published = (json.load(f).get("attribution") or {}).get("gross_cum_log_by_class")

    pack = build()
    payload = compose(pack, published=published)

    print("gross by class (lag0 / lag1 / delta):", flush=True)
    for k in sorted(payload["gross_cum_log_by_class"]["lag0"]):
        print("  %-12s %8.4f %8.4f %+8.4f  (free-day share %s%%)"
              % (k,
                 payload["gross_cum_log_by_class"]["lag0"].get(k, 0.0),
                 payload["gross_cum_log_by_class"]["lag1"].get(k, 0.0),
                 payload["gross_cum_log_by_class"]["delta"].get(k, 0.0),
                 payload["free_day_share_pct"].get(k, "-")), flush=True)
    print("total %.4f -> %.4f (%+.4f)" % (
        payload["total_gross_log"]["lag0"],
        payload["total_gross_log"]["lag1"],
        payload["total_gross_log"]["delta"]), flush=True)
    print("verdict:", payload["verdict"], flush=True)
    print("self-checks:", json.dumps(payload["self_checks"], ensure_ascii=False), flush=True)

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("saved", OUT_JSON)

    write_md(payload)
    rc = 0
    if payload["self_checks"]["L1_reproduces_published"] is False:
        print("FAIL L1: lag0 does not reproduce the published attribution", file=sys.stderr)
        rc = 3
    if not payload["self_checks"]["L2_correction_removes_money"]:
        print("FAIL L2: the correction added money -- hand back the day and re-derive",
              file=sys.stderr)
        rc = 3
    if not payload["self_checks"]["L3_split_adds_back_up"]:
        print("FAIL L3: per-class deltas do not sum to the total delta", file=sys.stderr)
        rc = 3
    return rc


def write_md(p):
    g = p["gross_cum_log_by_class"]
    rows = []
    for k in sorted(g["lag0"], key=lambda kk: -abs(g["delta"].get(kk, 0.0))):
        rows.append("| %s | %+.4f | %+.4f | %+.4f | %s |"
                    % (k, g["lag0"].get(k, 0.0), g["lag1"].get(k, 0.0),
                       g["delta"].get(k, 0.0),
                       ("%.1f%%" % p["free_day_share_pct"][k])
                       if k in p["free_day_share_pct"] else "-"))
    md = """# ETF 书：引擎多记的那一天，谁的账上？

> evidence_cutoff={cutoff}；格=N5_R20_10bp；lag0=已发布口径（决策 bar 自己的开盘起算），
> lag1=修正口径（决策后下一根开盘起算）。两臂跑同一条腿链（`etf_equity_alpha.run_with_attribution`）。

## 问题

`etf_equity_alpha` 的归因面把毛收益按资产类别拆开印出，但那个拆分是 **lag0 口径**的——
每一类分到的是「由决策 bar 自己的开盘买到」的那份收益，而那个开盘发生在读分之前。
`etf_book_entry_lag` 已经把这一天的价格量出来了（全类书 1.54pp/年、纯权益 0.47pp），
但没有回答**这一天是从哪一类身上记出来的**。

本面用同一条腿链跑两种口径，把每类的毛收益逐 bar 相减：如果读者被告知「整体高估 1.54pp」
而实际是某一类独扛，那么这张面印出的每一个「某类贡献占比」也都是错的。

## 逐类毛收益（log 累计，{bars} 个 bar）

| 类别 | lag0 毛收益 | lag1 毛收益 | 差值 | 在多记总额中的份额 |
|---|---:|---:|---:|---:|
{rows}

**合计**：lag0 {g0:+.4f} → lag1 {g1:+.4f}（**{dtotal:+.4f}**）。
成本拖累：lag0 {c0:+.4f} / lag1 {c1:+.4f}。换手：lag0 {t0:.2f} / lag1 {t1:.2f}。

## 判决

**{verdict}**

## 自检（不过门不出数）

- **L1 复现已发布臂**：lag0 逐类与 `results/etf_equity_alpha.json` 的
  `attribution.gross_cum_log_by_class` 相符 = **{l1}**（容差 {tol_l1}）。
- **L2 修正只能扣钱**：lag1 总额 ≤ lag0 总额 = **{l2}**。
  交还一天不可能凭空多出收益；若这条红，说明腿链本身有问题，不是口径问题。
- **L3 拆分对得上账**：逐类差值之和 == 总额差值 = **{l3}**（容差 {tol_l3}）。

## 这一面没有做的

- **没有改任何已发布面**：`etf_equity_alpha.json` 一字未动，lag0 臂保持可逐位复现；
  把默认翻成 lag1 要级联重算全部下游消费面（含 CEO 页与订单卡），属下一轮的出生站修复。
- 只做了全类书（all_classes）一个 universe 的归因；三个子 universe 的归因拆分未做。
  理由：子 universe 的分数是在 sleeve 内部重排的，归因口径需要单独冻结，不在本面射程。
- 指数基准仍是 510300 单一标的；票池幸存者偏差照旧；未计融券/做空腿成本。

---
生成器：`scripts/etf_equity_alpha_lag_attribution.py`
""".format(
        cutoff=p.get("evidence_cutoff"),
        bars=p["bars"],
        rows="\n".join(rows),
        g0=p["total_gross_log"]["lag0"],
        g1=p["total_gross_log"]["lag1"],
        dtotal=p["total_gross_log"]["delta"],
        c0=p["cost_drag_cum"]["lag0"],
        c1=p["cost_drag_cum"]["lag1"],
        t0=p["turnover"]["lag0"],
        t1=p["turnover"]["lag1"],
        verdict=p["verdict"],
        l1=p["self_checks"]["L1_reproduces_published"],
        l2=p["self_checks"]["L2_correction_removes_money"],
        l3=p["self_checks"]["L3_split_adds_back_up"],
        tol_l1=p["self_checks"]["tolerances"]["L1"],
        tol_l3=p["self_checks"]["tolerances"]["L3"],
    )
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print("saved", OUT_MD)


def check():
    """Re-derive the payload's arithmetic from its own numbers; never recompute a book."""
    if not os.path.exists(OUT_JSON):
        print("face missing:", OUT_JSON, file=sys.stderr)
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        p = json.load(f)
    g = p["gross_cum_log_by_class"]
    bad = []

    # L3 from the payload alone
    tot = sum(g["delta"].values())
    if abs(tot - p["total_gross_log"]["delta"]) > TOL_L3:
        bad.append("L3: deltas sum to %.6f, total says %.6f"
                   % (tot, p["total_gross_log"]["delta"]))
    # L2 from the payload alone
    if p["total_gross_log"]["delta"] > 1e-9:
        bad.append("L2: delta is positive (%.6f) -- the correction added money"
                   % p["total_gross_log"]["delta"])
    # share percentages must add to 100 (+-1) when the total is non-zero
    if p["free_day_share_pct"] and abs(p["total_gross_log"]["delta"]) > 1e-9:
        s = sum(p["free_day_share_pct"].values())
        if abs(s - 100.0) > 1.0:
            bad.append("share: free-day shares sum to %.2f%%" % s)
    # every class in lag0 must appear in lag1 and delta
    for arm in ("lag1", "delta"):
        missing = set(g["lag0"]) - set(g[arm])
        if missing:
            bad.append("%s: missing classes %s" % (arm, sorted(missing)))

    for b in bad:
        print("CHECK FAILED:", b, file=sys.stderr)
    if bad:
        return 3
    print("CHECK_OK verdict=%s total_delta=%.4f bars=%d"
          % (p["verdict"], p["total_gross_log"]["delta"], p["bars"]))
    return 0


def _synth_panel(n_bars=260, n_names=8):
    """A deterministic panel with a knowable free day (one name jumps on rebalance bars)."""
    rng = np.random.default_rng(20261206)
    dates = pd.bdate_range("2022-01-03", periods=n_bars)
    cols = ["S%02d" % i for i in range(n_names)]
    base = 100.0 + np.arange(n_names) * 5.0
    close = pd.DataFrame(
        base[None, :] * np.exp(np.cumsum(rng.normal(0, 0.01, (n_bars, n_names)), axis=0)),
        index=dates, columns=cols)
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(5e7, index=dates, columns=cols)
    score = pd.DataFrame(rng.normal(0, 1, (n_bars, n_names)), index=dates, columns=cols)
    cls = pd.Series({c: ("equity" if i % 2 == 0 else "bond") for i, c in enumerate(cols)})
    return close, openp, amt, score, cls


def selftest():
    """Prove the two calibers are distinct and the split arithmetic is sound."""
    ok = 0
    close, openp, amt, score, cls = _synth_panel()

    ser0, c0, t0, _ = A.run_with_attribution(close, openp, amt, score, cls, entry_lag=0)
    ser1, c1, t1, _ = A.run_with_attribution(close, openp, amt, score, cls, entry_lag=1)
    assert len(ser0) == len(ser1) and len(ser0) > 0, "both arms must produce a curve"
    ok += 1

    b0, _, n0 = aggregate(c0)
    b1, _, n1 = aggregate(c1)
    assert n0 == n1 == len(ser0), "bar counts must agree"
    ok += 1

    # the two arms must differ on a panel where names move (else the switch is a no-op)
    assert any(abs(b1[k] - b0[k]) > 1e-12 for k in b0), \
        "entry_lag=1 produced an identical book -- the switch is a no-op on a moving panel"
    ok += 1

    # the split arithmetic the payload promises
    delta = {k: b1[k] - b0[k] for k in b0}
    assert abs(sum(delta.values()) - (sum(b1.values()) - sum(b0.values()))) < 1e-9
    ok += 1

    # an aggregate() must be a plain sum over bars (spot-check with a 1-bar contrib)
    one = [c0[0]]
    bb, _, nn = aggregate(one)
    assert nn == 1
    for k, v in bb.items():
        assert abs(v - c0[0][2][k]) < 1e-12, (k, v, c0[0][2][k])
    ok += 1

    # compose() must name a verdict and keep the three checks booleans
    pack = {"n_flip": 0, "ser0": ser0, "ser1": ser1, "contrib0": c0, "contrib1": c1,
            "turn0": t0, "turn1": t1}
    p = compose(pack, published=None)
    assert isinstance(p["verdict"], str) and p["verdict"], "verdict must be named"
    assert p["self_checks"]["L1_reproduces_published"] is None  # no published arm given
    assert p["self_checks"]["L2_correction_removes_money"] in (True, False)
    assert p["self_checks"]["L3_split_adds_back_up"] is True
    ok += 1

    print("SELFTEST %d/%d PASS" % (ok, ok))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
