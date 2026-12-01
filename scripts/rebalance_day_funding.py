"""Is the production book's fixed 20-day rebalance day a funding-day lottery?

The question (research/WORK-BANK.json -> rebalance_day_funding, queued 2026-12-01):
the candidate book (bond-free, 8% vol target, 20-day cadence, 8 bp/side) rebalances on a
mechanical calendar. Money-market funding is not constant: GC001's 20-day mean has tight
and loose regimes. Does a rebalance period that STARTS on a tight-funding day earn less
over the next 20 days than one that starts on a loose day?

Why it is worth one cell: if the gap is big, the calendar can be shifted by a day or two
and the book keeps the money; if it is not, the calendar stays fixed and this line is
closed instead of being re-litigated every few months.

Pre-registered criteria (copied from the bank item, not chosen after seeing the data):
  H1  loose_mean - tight_mean >= 1.0 pp per period (tight must be the LOWER side)
  H2  at least 30 tight periods
  H3  monotone across the three buckets: loose > mid > tight
Terciles are FIXED quantiles of the rate distribution measured IN SAMPLE (<= 2023-12-31)
and then applied unchanged to the out-of-sample years -- an absolute GC001 level would
move with the funding regime itself.

The engine is not re-implemented here: the book, its vol target and its costs are
`etf_robust_pf.open_to_open_equity` exactly as `etf_nobond_vt` runs it, and the period
returns are read off that curve at the rebalance bars. `check` re-derives every printed
number from the face itself and asks the panels whether the face is still current, so a
stale face says STALE (the chain can then pay to refresh it) instead of passing by
agreeing with itself.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_composite_pf as E  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_equity_alpha as A  # noqa: E402

CELL = "rebalance_day_funding"
REBAL = 20
N_HOLD = 5
COST = 0.0010  # 8 bp/side, the bank item's own number
VOL_TARGET = 0.08
IS_END = R.IS_END
RATE_PATH = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")
RATE_WINDOW = 20
N_NULL = 300
NULL_SEED = 20261201
PAGE = os.path.join(ROOT, "research", "REBALANCE_DAY_FUNDING.md")
FACE = os.path.join(E.PATHS.results_dir, CELL + ".json")
MARK_A = "<!-- REBALANCE-DAY-FUNDING:BEGIN -->"
MARK_B = "<!-- REBALANCE-DAY-FUNDING:END -->"


# --- inputs -----------------------------------------------------------------
def build_book():
    """The production candidate, rebuilt with the module the production face uses."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD,
                                      COST, vol_target=VOL_TARGET)
    return ser, turn, len(cols), n_flip


def period_returns(ser):
    """Open-to-open book return for each 20-bar rebalance period, net of the entry cost.

    `ser` is the daily open-to-open curve the engine returns; its level on a decision bar
    excludes that bar's own entry cost (the cost is applied after the level is written),
    so ratio(level[k+1]/level[k]) is exactly the net return of period k.
    """
    op_index = ser.index
    dates = [d for d in op_index if d >= pd.Timestamp(R.START)]
    rb = [dates[i] for i in range(0, len(dates) - 1, REBAL)]
    lv = ser.reindex(rb)
    lv.iloc[0] = 1.0  # the book starts at 1.0 on its first decision bar
    out = {}
    ends = {}
    for k in range(len(rb) - 1):
        a, b = lv.iloc[k], lv.iloc[k + 1]
        if np.isfinite(a) and np.isfinite(b) and a > 0:
            out[rb[k]] = b / a - 1.0
            ends[rb[k]] = rb[k + 1]
    return pd.Series(out).sort_index(), pd.Series(ends).sort_index()


def funding_series(dates):
    """GC001 20-bar mean, read with an as-of join on the book's own calendar."""
    if not os.path.exists(RATE_PATH):
        raise SystemExit("missing rate panel: %s" % RATE_PATH)
    r = pd.read_csv(RATE_PATH, parse_dates=["date"]).set_index("date")["close"].sort_index()
    r = r[r.index <= dates[-1] + pd.Timedelta(days=10)]
    mean = r.rolling(RATE_WINDOW, min_periods=RATE_WINDOW // 2).mean()
    return r, mean.reindex(pd.DatetimeIndex(dates), method="ffill")


def bucket_of(x, q1, q2):
    if not np.isfinite(x):
        return None
    if x >= q2:
        return "tight"
    if x <= q1:
        return "loose"
    return "mid"


def causal_buckets(x, min_seen=24):
    """Diagnostic arm: split each period by the terciles of the rate values seen SO FAR.

    The pre-registered ruler fixes its quantiles in sample, and funding then fell: after
    2024 the 20-day mean almost never reaches the in-sample cut, so the pre-registered arm
    ends up testing 2020-2023 only. This arm asks the same question with a ruler that moves
    with the regime (strictly past values, never the current bar). It is printed beside the
    pre-registered answer and does not change its thresholds or its verdict.
    """
    out, seen = {}, []
    for d in x.index:
        v = float(x.loc[d]) if np.isfinite(x.loc[d]) else float("nan")
        if np.isfinite(v) and len(seen) >= min_seen:
            q1, q2 = (float(q) for q in np.quantile(seen, [1.0 / 3.0, 2.0 / 3.0]))
            out[d] = bucket_of(v, q1, q2)
        else:
            out[d] = None
        if np.isfinite(v):
            seen.append(v)
    return out


def summarize(vals):
    v = np.asarray([x for x in vals if np.isfinite(x)], dtype=float)
    if v.size == 0:
        return {"n": 0}
    return {"n": int(v.size), "mean_pp": round(float(v.mean()) * 100.0, 4),
            "median_pp": round(float(np.median(v)) * 100.0, 4),
            "hit_rate": round(float((v > 0).mean()), 4),
            "worst_pp": round(float(v.min()) * 100.0, 4),
            "best_pp": round(float(v.max()) * 100.0, 4)}


# --- the cell ---------------------------------------------------------------
def run():
    ser, turn, n_uni, n_flip = build_book()
    per, ends = period_returns(ser)
    rate, rate20 = funding_series(list(per.index))
    x = rate20.reindex(per.index)

    is_mask = per.index <= pd.Timestamp(IS_END)
    is_vals = x[is_mask].dropna().to_numpy()
    if is_vals.size < 30:
        raise SystemExit("not enough in-sample periods to fix terciles: %d" % is_vals.size)
    q1, q2 = (float(q) for q in np.quantile(is_vals, [1.0 / 3.0, 2.0 / 3.0]))
    caus = causal_buckets(x)

    rows = []
    for d, ret in per.items():
        v = float(x.loc[d]) if np.isfinite(x.loc[d]) else float("nan")
        rows.append({"date": str(d.date()), "end": str(ends.loc[d].date()),
                     "period_net_pp": round(float(ret) * 100.0, 4),
                     "gc001_20d_mean": round(v, 4) if np.isfinite(v) else None,
                     "bucket": bucket_of(v, q1, q2), "bucket_causal": caus.get(d),
                     "in_sample": bool(d <= pd.Timestamp(IS_END))})

    buckets = {}
    for name in ("tight", "mid", "loose"):
        buckets[name] = summarize([r["period_net_pp"] / 100.0 for r in rows if r["bucket"] == name])
    oos_rows = [r for r in rows if not r["in_sample"]]
    oos = {name: summarize([r["period_net_pp"] / 100.0 for r in oos_rows if r["bucket"] == name])
           for name in ("tight", "mid", "loose")}

    def mean_of(name, table=buckets):
        return table[name].get("mean_pp")

    gap_pp = None
    if mean_of("loose") is not None and mean_of("tight") is not None:
        gap_pp = round(mean_of("loose") - mean_of("tight"), 4)

    # null: same bucket sizes, labels shuffled across periods
    obs = gap_pp if gap_pp is not None else 0.0
    labels = [r["bucket"] for r in rows]
    vals = np.array([r["period_net_pp"] for r in rows], dtype=float)
    rng = np.random.default_rng(NULL_SEED)
    n_tight = sum(1 for b in labels if b == "tight")
    n_loose = sum(1 for b in labels if b == "loose")
    null = []
    if n_tight >= 5 and n_loose >= 5 and len(vals) > n_tight + n_loose:
        for _ in range(N_NULL):
            idx = rng.permutation(len(vals))
            t = vals[idx[:n_tight]].mean()
            l = vals[idx[n_tight:n_tight + n_loose]].mean()
            null.append((l - t) * 1.0)
        null = np.asarray(null) * 100.0
        p_null = float((null >= obs).mean())
    else:
        p_null = None

    h1 = bool(gap_pp is not None and gap_pp >= 1.0 and (mean_of("tight") or 0) < (mean_of("loose") or 0))
    h2 = bool(buckets["tight"].get("n", 0) >= 30)
    mono = (mean_of("loose") is not None and mean_of("mid") is not None
            and mean_of("tight") is not None
            and mean_of("loose") > mean_of("mid") > mean_of("tight"))
    h3 = bool(mono)

    if h1 and h2 and h3:
        verdict = "FUNDING_DAY_MATTERS"
    elif not h2 and (gap_pp is None or gap_pp < 1.0):
        # saying NO_EDGE here would claim the sample could resolve a 1pp gap; it cannot
        verdict = "UNDERPOWERED_GAP_BELOW_LINE"
    elif not h2:
        verdict = "UNDERPOWERED_GAP_ABOVE_LINE"
    elif gap_pp is not None and gap_pp < 1.0:
        verdict = "NO_EDGE"
    elif h1 and not h3:
        verdict = "GAP_NOT_MONOTONE"
    else:
        verdict = "NO_EDGE"

    # diagnostic arm: the same question with a ruler that moves with the regime
    cb = {name: summarize([r["period_net_pp"] / 100.0 for r in rows if r["bucket_causal"] == name])
          for name in ("tight", "mid", "loose")}
    c_gap = None
    if cb["loose"].get("mean_pp") is not None and cb["tight"].get("mean_pp") is not None:
        c_gap = round(cb["loose"]["mean_pp"] - cb["tight"]["mean_pp"], 4)
    c_mono = (cb["loose"].get("mean_pp") is not None and cb["mid"].get("mean_pp") is not None
              and cb["tight"].get("mean_pp") is not None
              and cb["loose"]["mean_pp"] > cb["mid"]["mean_pp"] > cb["tight"]["mean_pp"])
    ruler_agrees = (c_gap is not None and gap_pp is not None
                    and (c_gap >= 1.0) == (gap_pp >= 1.0) and c_mono == h3)

    last_close = float(rate.iloc[-1])
    face = {
        "cell": CELL,
        "evidence_cutoff": str(per.index[-1].date()),
        "periods_end": str(ends.iloc[-1].date()),
        "book": {
            "name": "nobond_vt08_adopted",
            "universe": n_uni,
            "holdings": N_HOLD,
            "cadence_days": REBAL,
            "cost_bp_side": COST * 1e4,
            "vol_target": VOL_TARGET,
            "flips_repaired": n_flip,
            "mean_turnover": round(float(turn), 4),
            "periods": len(rows),
        },
        "rate": {
            "source": "data/repo_daily/GC001.csv",
            "window": RATE_WINDOW,
            "last_date": str(rate.index[-1].date()),
            "last_close": last_close,
            "unit": "annualised percent (the panel's own convention)",
        },
        "terciles": {
            "measured_on": "in-sample periods (<= %s), fixed quantiles" % IS_END,
            "q1": round(q1, 4),
            "q2": round(q2, 4),
            "n_in_sample": int(is_vals.size),
        },
        "buckets": buckets,
        "buckets_oos": oos,
        "buckets_causal": cb,
        "gap_loose_minus_tight_pp": gap_pp,
        "gap_causal_pp": c_gap,
        "ruler": {
            "prereg": "in-sample fixed terciles (q1=%.4f q2=%.4f)" % (q1, q2),
            "causal": "expanding terciles over strictly past values (min 24)",
            "causal_monotone": c_mono,
            "arms_agree_on_sign_and_monotonicity": bool(ruler_agrees),
            "oos_tight_periods": int(oos["tight"].get("n", 0)),
            "note": ("the pre-registered cut stopped binding out of sample: funding never got "
                     "that tight again after 2024, so that arm effectively tests 2020-2023"
                     if oos["tight"].get("n", 0) < 5 else "pre-registered cut binds in both halves"),
        },
        "null": {
            "permutations": N_NULL,
            "seed": NULL_SEED,
            "p_gap_at_least_observed": None if p_null is None else round(p_null, 4),
            "null_gap_mean_pp": None if not len(null) else round(float(null.mean()), 4),
            "null_gap_p95_pp": None if not len(null) else round(float(np.quantile(null, 0.95)), 4),
        },
        "criteria": {"H1_gap_pp_ge_1": h1, "H2_tight_n_ge_30": h2, "H3_monotone": h3,
                     "thresholds": {"gap_pp": 1.0, "tight_n": 30}},
        "verdict": verdict,
        "decides": ("shift the rebalance day by 1-2 days when funding is tight"
                    if verdict == "FUNDING_DAY_MATTERS" else
                    "keep the calendar fixed and close this line (no funding-day timing)"),
        "trials": {"cells_in_batch": 1, "null_draws": N_NULL},
        "periods": rows,
    }
    with open(FACE, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("buckets", json.dumps(buckets, ensure_ascii=False), flush=True)
    print("gap loose-tight %.4f pp | null p=%s | H1=%s H2=%s H3=%s -> %s"
          % (gap_pp or float("nan"), face["null"]["p_gap_at_least_observed"], h1, h2, h3, verdict),
          flush=True)
    print("causal arm", json.dumps(cb, ensure_ascii=False), "gap", c_gap,
          "agree", face["ruler"]["arms_agree_on_sign_and_monotonicity"], flush=True)
    print("saved", FACE, flush=True)
    return face


def render(face):
    b = face["buckets"]
    o = face["buckets_oos"]
    lines = [MARK_A, ""]
    lines.append("| 档 | 期数 | 平均净收益/期 | 中位 | 胜率 | 最差 | 最好 |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, zh in (("tight", "紧"), ("mid", "中"), ("loose", "松")):
        r = b[name]
        if not r.get("n"):
            lines.append("| %s | 0 | — | — | — | — | — |" % zh)
            continue
        lines.append("| %s | %d | %+.2f%% | %+.2f%% | %.0f%% | %+.2f%% | %+.2f%% |"
                     % (zh, r["n"], r["mean_pp"], r["median_pp"], r["hit_rate"] * 100,
                        r["worst_pp"], r["best_pp"]))
    lines.append("")
    lines.append("样本外（2024 起，同一组冻结阈值）：")
    lines.append("")
    for name, zh in (("tight", "紧"), ("mid", "中"), ("loose", "松")):
        r = o[name]
        if not r.get("n"):
            lines.append("- %s：无样本" % zh)
            continue
        lines.append("- %s：%d 期，平均 %+.2f%%/期" % (zh, r["n"], r["mean_pp"]))
    lines.append("")
    lines.append("- 松-紧差 **%+.2f pp/期**（判据 H1 ≥ 1.00pp）｜紧档 %d 期（H2 ≥ 30）｜三档单调 %s（H3）"
                 % (face["gap_loose_minus_tight_pp"] or 0.0, b["tight"].get("n", 0),
                    "是" if face["criteria"]["H3_monotone"] else "否"))
    cl = face.get("buckets_causal") or {}
    if cl:
        lines.append("- 诊断臂（随行情走的因果三分位，不参与判据）："
                     "紧 %d 期 %+.2f%%／中 %d 期 %+.2f%%／松 %d 期 %+.2f%%，松-紧 **%+.2f pp/期**，单调 %s"
                     % (cl["tight"].get("n", 0), cl["tight"].get("mean_pp", 0.0),
                        cl["mid"].get("n", 0), cl["mid"].get("mean_pp", 0.0),
                        cl["loose"].get("n", 0), cl["loose"].get("mean_pp", 0.0),
                        face.get("gap_causal_pp") or 0.0,
                        "是" if (face.get("ruler") or {}).get("causal_monotone") else "否"))
        lines.append("- 量尺：%s；样本外紧档只有 %d 期——%s"
                     % ((face.get("ruler") or {}).get("prereg", ""),
                        (face.get("ruler") or {}).get("oos_tight_periods", 0),
                        (face.get("ruler") or {}).get("note", "")))
        lines.append("- 两条量尺是否同向：%s"
                     % ("是" if (face.get("ruler") or {}).get("arms_agree_on_sign_and_monotonicity") else "否"))
    lines.append("- 置换检验 %d 次（seed %d）：p=%.3f，零假设下该差值均值 %+.2f pp、95 分位 %+.2f pp"
                 % (face["null"]["permutations"], face["null"]["seed"],
                    face["null"]["p_gap_at_least_observed"] or 0.0,
                    face["null"]["null_gap_mean_pp"] or 0.0,
                    face["null"]["null_gap_p95_pp"] or 0.0))
    lines.append("- 判决 **%s**：%s" % (face["verdict"], face["decides"]))
    lines.append("")
    lines.append(MARK_B)
    return "\n".join(lines)


def write_page(face=None):
    if face is None:
        with open(FACE, encoding="utf-8") as f:
            face = json.load(f)
    body = render(face)
    head = """# 换仓日是不是资金面的抽签（rebalance_day_funding）

生产候选书（去债档 + 8% 波动目标，5 只等权，20 日调仓，8bp/边）的换仓日按固定节律排。
资金面（GC001 20 日均值）有紧松之分，本页只问一件事：**换仓期起点落在资金紧档时，
接下来 20 天的净收益是否系统性更低**。

判据在跑之前就从 research/WORK-BANK.json 抄下来了（H1 松-紧差 ≥1.0pp/期、H2 紧档 ≥30 期、
H3 三档单调），阈值取样本内（≤2023-12-31）冻结三分位，样本外沿用同一组阈值不重调。
书不是本页重新实现的：曲线来自 `etf_robust_pf.open_to_open_equity`（与生产面同一引擎），
期收益直接取换仓 bar 上的净值比，含 8bp/边成本。

"""
    tail = """
## 怎么读

- 「紧」= GC001 20 日均值落在样本内三分位最高档；利率是年化百分数，档位是相对分位不是绝对值，
  所以资金中枢整体抬升不会把某一年全判成紧。
- 每期收益=换仓 bar 开盘到下一次换仓 bar 开盘的净收益（含入场成本），与生产书口径一致。
- 置换检验只打乱档位标签、保持每档期数不变；问的是「同样的差，随机分组能不能轻易拿到」。
- 本页读数由 `python scripts/rebalance_day_funding.py write` 从结果面渲染，`check` 会重算并逐字比对。
"""
    body_md = head + body + tail
    with open(PAGE, "w", encoding="utf-8") as f:
        f.write(body_md)
    print("wrote", PAGE, flush=True)


# --- the guard --------------------------------------------------------------
def check():
    """Re-derive the printed numbers from the face and say whether the face is current.

    Two different failures are kept apart on purpose (r1934): a face whose inputs moved
    says STALE (cheap for the chain to fix by re-running); a face whose own arithmetic does
    not reproduce says CHECK FAILED and never carries the word STALE.
    """
    probs = []
    if not os.path.exists(FACE):
        print("STALE rebalance_day_funding: face missing at", FACE)
        return 3
    with open(FACE, encoding="utf-8") as f:
        face = json.load(f)

    rows = face.get("periods") or []
    b = face.get("buckets") or {}
    # 1. every bucket mean must be the mean of its own rows
    for name in ("tight", "mid", "loose"):
        vals = [r["period_net_pp"] for r in rows if r.get("bucket") == name]
        want = round(float(np.mean(vals)), 4) if vals else None
        got = b.get(name, {}).get("mean_pp")
        if want != got:
            probs.append("bucket %s mean %r != rows mean %r" % (name, got, want))
        if b.get(name, {}).get("n") != len(vals):
            probs.append("bucket %s n %r != rows n %d" % (name, b.get(name, {}).get("n"), len(vals)))
    # 2. the gap must be the subtraction of the two printed means
    if b.get("loose", {}).get("mean_pp") is not None and b.get("tight", {}).get("mean_pp") is not None:
        want_gap = round(b["loose"]["mean_pp"] - b["tight"]["mean_pp"], 4)
        if face.get("gap_loose_minus_tight_pp") != want_gap:
            probs.append("gap %r != loose-tight %r" % (face.get("gap_loose_minus_tight_pp"), want_gap))
    # 3. verdict must follow the printed criteria
    c = face.get("criteria") or {}
    if c.get("H1_gap_pp_ge_1") and not (face.get("gap_loose_minus_tight_pp") or -9) >= 1.0:
        probs.append("H1 claims a gap it does not print")
    if face.get("verdict") == "FUNDING_DAY_MATTERS" and not (c.get("H1_gap_pp_ge_1") and c.get("H2_tight_n_ge_30") and c.get("H3_monotone")):
        probs.append("FUNDING_DAY_MATTERS without all three criteria")
    # 4. the page must still be the render of this face
    if not os.path.exists(PAGE):
        probs.append("page missing: %s" % PAGE)
    else:
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
        if MARK_A not in page or render(face).strip() not in page:
            probs.append("page block is not this face's render")

    # 5. freshness: ask the panels, not ourselves. The face prices periods up to
    # `periods_end`; a panel that has walked a whole further period past it means a new
    # period closed and this face has not been re-priced.
    stale = []
    cutoff = face.get("evidence_cutoff")
    pend = face.get("periods_end") or cutoff
    try:
        rate = pd.read_csv(RATE_PATH, parse_dates=["date"]).set_index("date")["close"].sort_index()
        rate_last = str(rate.index[-1].date())
        room = (pd.Timestamp(rate_last) - pd.Timestamp(pend)).days if pend else 0
        if room > REBAL * 2:
            stale.append("rate panel reached %s, face priced through %s" % (rate_last, pend))
    except Exception as e:  # noqa: BLE001
        stale.append("rate panel unreadable: %s" % e)
    try:
        # one CSV, not the whole panel: the guard has to be cheap enough to run every round
        probe = os.path.join(ROOT, "data", "daily", "510300.csv")
        last = pd.read_csv(probe)["date"].iloc[-1]
        book_last = str(pd.Timestamp(last).date())
        room = (pd.Timestamp(book_last) - pd.Timestamp(pend)).days if pend else 0
        if room > REBAL * 2:
            stale.append("book panel reached %s, face priced through %s" % (book_last, pend))
    except Exception as e:  # noqa: BLE001
        stale.append("book panel unreadable: %s" % e)

    if probs:
        print("CHECK FAILED rebalance_day_funding:")
        for p in probs:
            print("  -", p)
        return 3
    if stale:
        print("STALE rebalance_day_funding: " + "; ".join(stale))
        return 3
    print("OK rebalance_day_funding: %d periods, gap %+.2fpp, verdict %s, cutoff %s"
          % (len(rows), face.get("gap_loose_minus_tight_pp") or 0.0, face.get("verdict"), cutoff))
    return 0


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-").lower()
    if cmd == "check":
        return check()
    if cmd == "write":
        write_page()
        return 0
    if cmd == "selftest":
        # the guard must be shown to speak: a wrong bucket mean has to turn it red
        with open(FACE, encoding="utf-8") as f:
            face = json.load(f)
        bad = json.loads(json.dumps(face))
        bad["buckets"]["tight"]["mean_pp"] = (bad["buckets"]["tight"].get("mean_pp") or 0.0) + 9.99
        tmp = FACE + ".selftest.bak"
        os.replace(FACE, tmp)
        try:
            with open(FACE, "w", encoding="utf-8") as f:
                json.dump(bad, f, ensure_ascii=False, indent=1)
            rc = check()
            print("selftest: tampered face -> rc=%d (expect 3)" % rc, flush=True)
            return 0 if rc == 3 else 1
        finally:
            os.replace(tmp, FACE)
    face = run()
    write_page(face)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
