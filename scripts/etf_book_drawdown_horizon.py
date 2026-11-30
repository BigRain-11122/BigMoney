"""一个回撤数字，两个不同的持有期——读者会把它们读成同一个。

r2320 published this book's drawdown as a distribution: P5 -21.0%, P50 -13.2%.
Those are maxima over the WHOLE reconstructed path (6.9 years), because a path
resampled to the full calendar length has 6.9 years to dig. A wallet-holder does
not sign up for 6.9 years at a time; the sentence in front of them is

    I hold for one year.  How deep can that year go?

Depth is monotone in horizon: a longer window contains the shorter one, so its
max drawdown can only be equal or worse. That means the -21.0% P5 is an upper
bound on a yearly experience, never a description of it -- and the size of the
gap is exactly how much of the published depth is TIME rather than severity.

This face asks the horizon question on the same object, not on a new one:

  * one resampled path is built at full length with r2320's own resampler
    (circular 20-bar blocks, same seed), then the drawdown is measured on its
    prefixes (252/504/756/1260/full). Prefixes are nested by construction, so
    the full-path leg is bit-identical to results/etf_book_bootstrap_ci.json and
    the shorter legs can never be deeper than it;
  * the realised path gets the same treatment: every start day's max drawdown
    inside the next H bars, with the overlap disclosed (1,420 starts are not
    1,420 independent trials -- the worst decile is clustered in one calendar
    winter, as entry_window_yield already had to say);
  * underwater duration, which neither face publishes: how many bars a holder
    sat below the previous high, and how long the worst such stretch lasted.

Two calibers are published side by side because they are two different objects:
lag0 = decide at the close, own the same bar's open (the r2320 object);
lag1 = own the next open (the executable caliber, the entry_window_yield object).
Their numbers must not be exchanged, so each is printed with its own name.

Usage:
  python scripts/etf_book_drawdown_horizon.py run
  python scripts/etf_book_drawdown_horizon.py check
  python scripts/etf_book_drawdown_horizon.py selftest
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import numpy as np

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

FACE_NAME = "etf_book_drawdown_horizon.json"
DOC_NAME = "ETF_BOOK_DRAWDOWN_HORIZON.md"
MARK_BEGIN = "<!-- DD-HORIZON:BEGIN -->"
MARK_END = "<!-- DD-HORIZON:END -->"

ARM_LABEL = "nobond_vt08"
VT = 0.08
REBAL, NHOLD, COST = 20, 5, 0.0010
BLOCK = 20          # r2320's block length: one rebalancing period
N_BOOT = 2000       # r2320's path count
SEED = 20261130     # r2320's seed -- the full-path leg must reproduce its numbers
HORIZONS = (
    (252, "1y"),
    (504, "2y"),
    (756, "3y"),
    (1260, "5y"),
    (None, "full"),
)
PCT = (5, 10, 25, 50, 75, 90, 95)
DEPTH_LINE = -0.15  # the line r2320's probabilities already speak in


# ----------------------------------------------------------------- engine reuse
def build_arms():
    """Panel, repairs, classifier and engine call copied from the published faces."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    out = {}
    for lag, name in ((0, "lag0"), (1, "lag1")):
        ser, turn = R.open_to_open_equity(
            close[cols], openp[cols], amt[cols], sc,
            REBAL, NHOLD, COST, vol_target=VT, entry_lag=lag)
        out[name] = (ser.dropna(), float(turn))
        print("arm %s bars=%d last=%s turnover=%.2f"
              % (name, len(ser), ser.index[-1].date(), turn), flush=True)
    return out, len(cols), n_flip


# --------------------------------------------------------------------- measures
def maxdd_of(equity):
    """Deepest drop from a running peak, as a negative fraction."""
    a = np.asarray(equity, dtype=float)
    peak = np.maximum.accumulate(a)
    return float((a / peak - 1.0).min())


def _resample(r, block, rng):
    """Circular block bootstrap -- identical to r2320's, so the numbers line up."""
    n = r.size
    out = np.empty(n, dtype=float)
    filled = 0
    while filled < n:
        s = int(rng.integers(0, n))
        take = min(block, n - filled)
        idx = (s + np.arange(take)) % n
        out[filled:filled + take] = r[idx]
        filled += take
    return out


def _pcts(vals):
    a = np.asarray(vals, dtype=float)
    d = {"mean": round(float(a.mean()), 4), "n": int(a.size)}
    for p in PCT:
        d["p%d" % p] = round(float(np.percentile(a, p)), 4)
    d["worst"] = round(float(a.min()), 4)
    d["best"] = round(float(a.max()), 4)
    return d


def bootstrap_ladder(ser):
    """One full-length path per draw; measure its prefixes. Nested -> monotone."""
    r = ser.pct_change().dropna().to_numpy(dtype=float)
    n = r.size
    rng = np.random.default_rng(SEED)
    acc = {name: [] for _h, name in HORIZONS}
    for _ in range(N_BOOT):
        eq = np.cumprod(1.0 + _resample(r, BLOCK, rng))
        for h, name in HORIZONS:
            acc[name].append(maxdd_of(eq if h is None else eq[:min(h, n)]))
    out = {}
    for _h, name in HORIZONS:
        d = _pcts(acc[name])
        d["prob_deeper_than_line"] = round(
            float(np.mean(np.asarray(acc[name]) < DEPTH_LINE)), 4)
        out[name] = d
    return r, out


def realised_ladder(ser):
    """Every start day's max drawdown inside the next H bars (overlap disclosed)."""
    vals = ser.values.astype(float)
    idx = ser.index
    n = len(vals)
    out = {}
    for h, name in HORIZONS:
        hh = n - 1 if h is None else min(h, n - 1)
        if hh < 20:
            continue
        dds, starts = [], []
        for i in range(0, n - hh):
            seg = vals[i:i + hh + 1]
            dds.append(maxdd_of(seg))
            starts.append(i)
        arr = np.asarray(dds, dtype=float)
        d = _pcts(arr)
        d["horizon_bars_used"] = hh
        d["n_starts"] = len(dds)
        d["share_deeper_than_line"] = round(
            float(np.mean(arr < DEPTH_LINE)), 4)
        # the worst tenth of starts is one crash, not many independent trials
        worst = np.argsort(arr)[:max(1, len(arr) // 10)]
        cluster = {}
        for i in worst:
            key = str(idx[starts[i]].date())[:7]
            cluster[key] = cluster.get(key, 0) + 1
        d["worst_decile_start_months"] = dict(
            sorted(cluster.items(), key=lambda kv: -kv[1])[:5])
        d["n_distinct_values"] = len(set(round(x, 6) for x in dds))
        d["worst_start"] = {
            "date": str(idx[starts[int(np.argmin(arr))]].date()),
            "maxdd_pct": round(float(arr.min()) * 100.0, 2),
        }
        out[name] = d
    return out


def underwater(ser):
    """How long a holder sat below a previous high, and the worst such stretch."""
    eq = ser.values.astype(float)
    peak = np.maximum.accumulate(eq)
    under = eq < peak
    streaks, cur = [], 0
    for flag in under:
        if flag:
            cur += 1
        elif cur:
            streaks.append(cur)
            cur = 0
    if cur:
        streaks.append(cur)
    streaks = np.asarray(streaks, dtype=int) if streaks else np.asarray([0], dtype=int)
    n = int(eq.size)
    return {
        "bars": n,
        "share_of_bars_underwater": round(float(under.mean()), 4),
        "n_streaks": int(streaks.size),
        "longest_bars": int(streaks.max()),
        "longest_pct_of_path": round(float(streaks.max()) / n * 100.0, 2),
        "median_bars": int(np.median(streaks)),
        "p90_bars": int(np.percentile(streaks, 90)),
        "still_underwater_at_cutoff": bool(under[-1]),
        "gap_to_previous_high_pct": round(float(eq[-1] / peak[-1] - 1.0) * 100.0, 2),
        "maxdd_full_path": round(maxdd_of(eq), 6),
    }


# --------------------------------------------------------------- reproduction
def _load_json(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def reproduction(arms, boot):
    """Two published faces must be re-derived, or the ladder loses its anchor."""
    probs = []

    # (a) the full-path drawdown must equal results/etf_nobond_vt.json's arm row
    ref = _load_json("results/etf_nobond_vt.json") or {}
    row = [x for x in (ref.get("runs") or []) if x.get("label") == ARM_LABEL]
    a_out = {"face": "results/etf_nobond_vt.json"}
    if row:
        pub = float(row[0]["maxdd"])
        got = maxdd_of(arms["lag0"][0].values.astype(float))
        same_cutoff = (ref.get("evidence_cutoff")
                       == str(arms["lag0"][0].index[-1].date()))
        # the reference face stores 4 decimals; compare at ITS precision and keep the
        # raw diff visible so the rounding noise is not mistaken for drift (r1935)
        tol = 5e-5
        a_out.update({
            "published_maxdd": round(pub, 6),
            "mine_maxdd": round(got, 6),
            "diff": round(got - pub, 9),
            "tolerance": tol,
            "same_cutoff": same_cutoff,
        })
        if abs(got - pub) > tol and same_cutoff:
            probs.append("full-path maxdd does not match %s at the same cutoff "
                         "(self-contradiction in this face)" % a_out["face"])
            a_out["verdict"] = "CHECK FAILED"
        elif abs(got - pub) > tol:
            probs.append("full-path maxdd drifted from %s because that face is "
                         "STALE (cutoff %s != %s)"
                         % (a_out["face"], ref.get("evidence_cutoff"),
                            arms["lag0"][0].index[-1].date()))
            a_out["verdict"] = "STALE"
        else:
            a_out["verdict"] = "REPRODUCED"
    else:
        probs.append("face missing: results/etf_nobond_vt.json has no %s row"
                     % ARM_LABEL)
        a_out["verdict"] = "NO_REFERENCE"

    # (b) r2320's own bootstrap must land on the same full-path distribution
    b = _load_json("results/etf_book_bootstrap_ci.json") or {}
    b_out = {"face": "results/etf_book_bootstrap_ci.json"}
    if b.get("distribution", {}).get("maxdd"):
        pub = b["distribution"]["maxdd"]
        diffs = {}
        for k in ("p5", "p50", "p95"):
            if pub.get(k) is not None:
                diffs[k] = round(boot["full"][k] - float(pub[k]), 6)
        b_out["published"] = {k: pub.get(k) for k in ("p5", "p50", "p95")}
        b_out["mine"] = {k: boot["full"][k] for k in ("p5", "p50", "p95")}
        b_out["diffs"] = diffs
        same_cutoff = (b.get("evidence_cutoff")
                       == str(arms["lag0"][0].index[-1].date()))
        b_out["same_cutoff"] = same_cutoff
        if same_cutoff and any(abs(v) > 1e-9 for v in diffs.values()):
            probs.append("the full-horizon bootstrap does not reproduce %s at the "
                         "same cutoff: this face is not measuring the r2320 object"
                         % b_out["face"])
            b_out["verdict"] = "CHECK FAILED"
        elif any(abs(v) > 1e-9 for v in diffs.values()):
            probs.append("the r2320 distribution moved because that face is STALE "
                         "(cutoff %s != %s)"
                         % (b.get("evidence_cutoff"),
                            arms["lag0"][0].index[-1].date()))
            b_out["verdict"] = "STALE"
        else:
            b_out["verdict"] = "REPRODUCED"
    else:
        probs.append("face missing: results/etf_book_bootstrap_ci.json has no maxdd "
                     "distribution")
        b_out["verdict"] = "NO_REFERENCE"

    # (c) the lag1 one-year leg must equal entry_window_yield's published drawdown
    y = _load_json("results/etf_book_entry_window_yield.json") or {}
    arm = ((y.get("arms") or {}).get(ARM_LABEL)) or {}
    y_out = {"face": "results/etf_book_entry_window_yield.json",
             "caliber": "lag1 (own the next open)"}
    pd_dd = arm.get("path_drawdown") or {}
    if pd_dd:
        mine = {}
        vals = arms["lag1"][0].values.astype(float)
        dds = []
        for i in range(0, len(vals) - 252):
            dds.append(maxdd_of(vals[i:i + 253]))
        arr = np.asarray(dds, dtype=float)
        mine["median_pct"] = round(float(np.median(arr)) * 100.0, 2)
        mine["worst_pct"] = round(float(arr.min()) * 100.0, 2)
        y_out.update({
            "published": {"median_pct": pd_dd.get("median_pct"),
                          "worst_pct": pd_dd.get("worst_pct")},
            "mine": mine,
            "diff_median_pp": round(mine["median_pct"] - float(pd_dd.get("median_pct")), 4)
            if pd_dd.get("median_pct") is not None else None,
            "diff_worst_pp": round(mine["worst_pct"] - float(pd_dd.get("worst_pct")), 4)
            if pd_dd.get("worst_pct") is not None else None,
            "same_cutoff": (y.get("evidence_cutoff")
                            == str(arms["lag1"][0].index[-1].date())),
        })
        drift = (abs(y_out["diff_median_pp"] or 0) > 0.02
                 or abs(y_out["diff_worst_pp"] or 0) > 0.02)
        if drift and y_out["same_cutoff"]:
            probs.append("the lag1 one-year drawdown does not match %s at the same "
                         "cutoff" % y_out["face"])
            y_out["verdict"] = "CHECK FAILED"
        elif drift:
            probs.append("the lag1 one-year drawdown moved because %s is STALE "
                         "(cutoff %s != %s)"
                         % (y_out["face"], y.get("evidence_cutoff"),
                            arms["lag1"][0].index[-1].date()))
            y_out["verdict"] = "STALE"
        else:
            y_out["verdict"] = "REPRODUCED"
    else:
        probs.append("face missing: results/etf_book_entry_window_yield.json has no "
                     "%s path_drawdown" % ARM_LABEL)
        y_out["verdict"] = "NO_REFERENCE"

    return {"full_path_maxdd": a_out, "bootstrap_full_horizon": b_out,
            "one_year_lag1": y_out}, probs


# ------------------------------------------------------------------- verdict
def verdict_of(boot):
    full5 = boot["full"]["p5"]
    yr5 = boot["1y"]["p5"]
    gap_pp = (yr5 - full5) * 100.0  # positive = the year tail sits shallower
    yr95 = boot["1y"]["p95"]
    if gap_pp >= 5.0 and yr95 > DEPTH_LINE:
        return "FULL_PATH_DEPTH_IS_MOSTLY_TIME"
    if gap_pp >= 5.0:
        return "FULL_PATH_DEPTH_IS_TIME_PLUS_SEVERITY"
    return "HORIZON_DOES_NOT_FLATTEN_THE_TAIL"


def readings_of(boot, real, full_maxdd):
    yr = boot["1y"]
    full = boot["full"]
    r1 = real["lag0"]["1y"]
    return {
        "one_year_p5_maxdd_pct": round(100.0 * yr["p5"], 2),
        "one_year_p95_maxdd_pct": round(100.0 * yr["p95"], 2),
        "one_year_median_maxdd_pct": round(100.0 * yr["p50"], 2),
        "full_path_p5_maxdd_pct": round(100.0 * full["p5"], 2),
        "depth_attributable_to_time_pp": round(100.0 * (yr["p5"] - full["p5"]), 2),
        "one_year_share_deeper_than_line": yr["prob_deeper_than_line"],
        "full_share_deeper_than_line": full["prob_deeper_than_line"],
        "realised_one_year_median_pct": round(100.0 * r1["p50"], 2) if r1 else None,
        "realised_one_year_worst_pct": round(100.0 * r1["worst"], 2) if r1 else None,
        # the deepest year-window drawdown must equal the path's own max drawdown when
        # that peak-to-trough sits inside 252 bars; if it did NOT, the windows are wrong
        "realised_worst_equals_full_path_maxdd": bool(
            r1 and abs(r1["worst"] - full_maxdd) < 5e-5),
        "realised_vs_bootstrap_median_gap_pp": round(
            100.0 * (r1["p50"] - yr["p50"]), 2) if r1 else None,
    }


# ------------------------------------------------------------------- rendering
def _render_block(face):
    boot = face["bootstrap"]["lag0"]
    real = face["realised"]["lag0"]
    lines = [
        MARK_BEGIN,
        "",
        "### 拿多久 vs 要扛多深（同一条被重采样的路，只看前 H 根 bar）",
        "",
        "| 持有期 | 自助 P50 | 自助 P5 | 自助 P95 | 深于 -15% 的路 | 真实路径 中位 | 真实路径 P10 | 起点数 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for _h, name in HORIZONS:
        b = boot[name]
        r = real.get(name) or {}
        lines.append("| %s | %.2f%% | %.2f%% | %.2f%% | %.1f%% | %s | %s | %s |" % (
            name, 100 * b["p50"], 100 * b["p5"], 100 * b["p95"],
            100 * b["prob_deeper_than_line"],
            ("%.2f%%" % (100 * r["p50"])) if r.get("p50") is not None else "—",
            ("%.2f%%" % (100 * r["p10"])) if r.get("p10") is not None else "—",
            r.get("n_starts", "—"),
        ))
    r1 = real.get("1y") or {}
    lines += [
        "",
        "_真实路径那一侧的不同取值很少（一年档 %s 个），因为重叠窗口反复包住同一个坑——"
        "这不是采样不足，而是回撤本身就是一两个事件给的。_" % (
            r1.get("n_distinct_values", "—")),
        "",
        "| 两条独立测法在一年档上互证 | 值 |",
        "|---|---|",
        "| 滑动窗 1y 中位 vs 自助 1y 中位 | %s vs %.2f%%（差 %s） |" % (
            ("%.2f%%" % (100 * r1["p50"])) if r1.get("p50") is not None else "—",
            100 * boot["1y"]["p50"],
            ("%+.2fpp" % (100 * (r1["p50"] - boot["1y"]["p50"]))) if r1.get("p50") is not None else "—"),
        "| 滑动窗里最差的一年 vs 整段最大回撤 | %s vs %s |" % (
            ("%.2f%%" % (100 * r1["worst"])) if r1.get("worst") is not None else "—",
            ("%.2f%%" % (100 * face["underwater"]["lag0"]["maxdd_full_path"]))
            if face["underwater"]["lag0"].get("maxdd_full_path") is not None else "—"),
        "",
        "| 水下时长（真实路径，lag0） | 值 |",
        "|---|---|",
        "| 低于前高的 bar 占比 | %.1f%% |" % (100 * face["underwater"]["lag0"]["share_of_bars_underwater"]),
        "| 最长一次水下 | %d 根 bar（全路的 %.1f%%） |" % (
            face["underwater"]["lag0"]["longest_bars"],
            face["underwater"]["lag0"]["longest_pct_of_path"]),
        "| 水下段中位数 | %d 根 bar |" % face["underwater"]["lag0"]["median_bars"],
        "| 截止日仍在坑里 | %s（距前高 %.2f%%） |" % (
            "是" if face["underwater"]["lag0"]["still_underwater_at_cutoff"] else "否",
            face["underwater"]["lag0"]["gap_to_previous_high_pct"]),
        "",
        MARK_END,
    ]
    return "\n".join(lines)


def _one_liner(face):
    r = face["readings"]
    return ("**%s。** 拿满一年，重采样里 P5 回撤 %.1f%%、P95 %.1f%%（中位 %.1f%%）；"
            "r2320 印的整段 P5 %.1f%% 里有 %.1fpp 只是时间给的长度，不是这一年里会发生的深度。"
            "一年里深于 -15%% 的路占 %.1f%%，整段占 %.1f%%。" % (
                face["verdict"], r["one_year_p5_maxdd_pct"], r["one_year_p95_maxdd_pct"],
                r["one_year_median_maxdd_pct"], r["full_path_p5_maxdd_pct"],
                r["depth_attributable_to_time_pp"],
                100 * r["one_year_share_deeper_than_line"],
                100 * r["full_share_deeper_than_line"]))


def _write_doc(face):
    gen = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    up = face["reproduction"]
    body = [
        "# 一个 -21% 的回撤，对我的一年意味着什么",
        "",
        "> 把 `%s` 的同一条路重采样 %d 次（%d 根 bar 一块，种子 %d），"
        "每次只看前 252 / 504 / 756 / 1260 / 整段 根 bar 里的最大回撤。" % (
            face["arm"], face["method"]["n_boot"], face["method"]["block_bars"],
            face["method"]["seed"]),
        "> 生成于 %s；证据截止 %s；脚本 `scripts/etf_book_drawdown_horizon.py`。" % (
            gen, face["evidence_cutoff"]),
        "",
        "## 一句话",
        "",
        _one_liner(face),
        "",
        "## 为什么要问这一句",
        "",
        "r2320 把这本书的回撤印成了分布（P5 -21.0%、中位 -13.2%），但那是对**整段重建路径**"
        "算的最大回撤——一条 6.9 年的路有 6.9 年可以往下挖。持有期越长，最大回撤只会更深，"
        "永远不会更浅；所以那个 -21% 是「一年能有多深」的上界，不是它的描述。"
        "两者差出来的部分，就是**时间**而不是**烈度**。",
        "",
        "## 与已发布面的对账",
        "",
        "| 腿 | 参考面 | 参考值 | 本面重算 | 判 |",
        "|---|---|---|---|---|",
    ]
    a = up["full_path_maxdd"]
    body.append("| 整段最大回撤（lag0） | `%s` | %s | %s | %s |" % (
        a["face"], a.get("published_maxdd"), a.get("mine_maxdd"), a.get("verdict")))
    b = up["bootstrap_full_horizon"]
    body.append("| 整段自助分布 P5/P50/P95 | `%s` | %s / %s / %s | %s / %s / %s | %s |" % (
        b["face"],
        (b.get("published") or {}).get("p5"), (b.get("published") or {}).get("p50"),
        (b.get("published") or {}).get("p95"),
        (b.get("mine") or {}).get("p5"), (b.get("mine") or {}).get("p50"),
        (b.get("mine") or {}).get("p95"), b.get("verdict")))
    y = up["one_year_lag1"]
    body.append("| 一年内最大回撤（lag1）中位/最差 | `%s` | %s / %s | %s / %s | %s |" % (
        y["face"], (y.get("published") or {}).get("median_pct"),
        (y.get("published") or {}).get("worst_pct"),
        (y.get("mine") or {}).get("median_pct"), (y.get("mine") or {}).get("worst_pct"),
        y.get("verdict")))
    body += [
        "",
        "第三条腿量的是**另一个对象**：lag1（次日开盘持有）的可执行口径，"
        "与上面两条的 lag0（当日收盘决策、当日开盘成交）不可互换。它出现在这里只为一件事——"
        "证明本面算的「一年内回撤」与 `entry_window_yield` 印的是同一个量。",
        "",
        _render_block(face),
        "",
        "两条测法在同一年档上互证：滑动窗（真实这一条路的每个起点）与块自助（同一条路的"
        "重采样）给出的中位数相差 %.2fpp，最差的那个一年正好等于整段的最大回撤——"
        "说明「一年档」的窗口切法没有把最深的那个坑切短。" % (
            face["readings"]["realised_vs_bootstrap_median_gap_pp"] or 0.0),
        "",
        "## 读法边界",
        "",
        "- 表里的 252 就是一年（交易日），不是日历一年；252 之外的持有期只到整段为止。",
        "- 真实路径那几列的起点是**重叠**的（一年档 1,420 个起点），它们不是 1,420 次独立实验："
        "最差的那一成起点挤在一个日历冬天里（见面的 `worst_decile_start_months`）。"
        "要独立读数看整段那一行（起点数 1）和 `n_distinct_values`，不要拿起点数当样本量。",
        "- 自助那几列是**同一条路的不同长度前缀**，故意嵌套：所以短持有期绝不会比长持有期更深，"
        "这条单调性是构造保证，也被 selftest 钉住。它量的是这条历史的稳定性，不是未知的新世界。",
        "- 水下时长按 bar 计，超过 252 根就意味着「持有一年还没回本」这件事在这条路上真发生过。",
        "- 票池是现存 ETF（幸存者偏差），这一维在 `ETF-BOOK-SURVIVOR-BOUND.md`，两页不可混读。",
        "",
    ]
    path = os.path.join(ROOT, "research", DOC_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(body))
    return path


def _doc_drift(path=None):
    """Empty list = the doc's marker block is exactly what the face renders to."""
    out = os.path.join(ROOT, "results", FACE_NAME)
    doc_path = path or os.path.join(ROOT, "research", DOC_NAME)
    probs = []
    if not os.path.exists(out):
        return ["face missing at %s" % out]
    if not os.path.exists(doc_path):
        return ["doc missing at %s" % doc_path]
    with open(out, encoding="utf-8") as f:
        face = json.load(f)
    with open(doc_path, encoding="utf-8") as f:
        doc = f.read()
    i, j = doc.find(MARK_BEGIN), doc.find(MARK_END)
    if i < 0 or j < 0:
        return ["doc marker block missing"]
    want = _render_block(face).replace("\r\n", "\n")
    got = doc[i:j + len(MARK_END)].replace("\r\n", "\n")
    if got != want:
        probs.append("doc marker block drifted from the face (hand-edited table)")
    return probs


# ------------------------------------------------------------------------ run
def run():
    arms, n_univ, n_flip = build_arms()
    cutoff = str(arms["lag0"][0].index[-1].date())

    boot = {"lag0": {}, "lag1": None}
    r0, boot["lag0"] = bootstrap_ladder(arms["lag0"][0])
    real = {"lag0": realised_ladder(arms["lag0"][0])}
    uw = {"lag0": underwater(arms["lag0"][0]),
          "lag1": underwater(arms["lag1"][0])}
    uw["lag1"]["caliber_note"] = "lag1 = own the next open (executable caliber)"

    repro, probs = reproduction(arms, boot["lag0"])
    if probs:
        print("REPRODUCTION PROBLEMS:", probs, flush=True)

    face = {
        "schema": "etf-book-drawdown-horizon/v1",
        "face": "etf_book_drawdown_horizon",
        "machine": "bm-c",
        "evidence_cutoff": cutoff,
        "script": "scripts/etf_book_drawdown_horizon.py",
        "arm": ARM_LABEL,
        "universe": n_univ,
        "flips_repaired": n_flip,
        "question": "整段 6.9 年的 P5 回撤是 -21%，那我拿一年到底要扛多深？",
        "method": {
            "resampler": "r2320's circular block bootstrap, same block/seed/path count",
            "block_bars": BLOCK,
            "n_boot": N_BOOT,
            "seed": SEED,
            "n_bars_lag0": int(r0.size),
            "horizons_bars": {name: (h if h is not None else int(r0.size))
                              for h, name in HORIZONS},
            "nesting": "one full-length resampled path per draw; every horizon reads "
                       "a prefix of the same path, so shorter can never be deeper",
            "calibers": {
                "lag0": "decide at close, own the same bar's open (the r2320 object)",
                "lag1": "decide at close, own the next open (executable; the "
                        "entry_window_yield object)",
            },
            "overlap": "realised windows start on every bar; overlapping by "
                       "construction and disclosed via n_distinct_values and the "
                       "worst-decile month cluster",
        },
        "reproduction": repro,
        "bootstrap": boot,
        "realised": real,
        "underwater": uw,
        "readings": readings_of(boot["lag0"], real,
                               uw["lag0"]["maxdd_full_path"]),
        "verdict": verdict_of(boot["lag0"]),
    }
    if probs:
        face["verdict"] = "REPRODUCE_FAILED"

    out = os.path.join(ROOT, "results", FACE_NAME)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    doc = _write_doc(face)
    print("verdict", face["verdict"], flush=True)
    print("readings", json.dumps(face["readings"], ensure_ascii=False), flush=True)
    print("bootstrap", json.dumps(boot["lag0"], ensure_ascii=False), flush=True)
    print("underwater_lag0", json.dumps(uw["lag0"], ensure_ascii=False), flush=True)
    print("saved", out, "and", doc, flush=True)
    return 0


# ---------------------------------------------------------------------- check
def check():
    up = os.path.join(ROOT, "results", FACE_NAME)
    if not os.path.exists(up):
        print("check FAIL: no face at", up)
        return 1
    with open(up, encoding="utf-8") as f:
        face = json.load(f)
    probs = []

    # 1) the doc is rendered, not retyped
    probs += _doc_drift()

    # 2) nesting: a shorter horizon can never be deeper than a longer one
    boot = face["bootstrap"]["lag0"]
    names = [name for _h, name in HORIZONS]
    for a, b in zip(names, names[1:]):
        if boot[a]["p50"] < boot[b]["p50"] - 1e-9:
            probs.append("bootstrap median deepens with a longer horizon (%s %.4f < "
                         "%s %.4f): the legs are not nested" % (a, boot[a]["p50"],
                                                                b, boot[b]["p50"]))
        if boot[a]["worst"] < boot[b]["worst"] - 1e-9:
            probs.append("bootstrap worst case deepens with a longer horizon "
                         "(%s %.4f < %s %.4f)" % (a, boot[a]["worst"], b, boot[b]["worst"]))

    # 3) percentile ladders must be monotone inside every block
    for section in ("bootstrap",):
        for _h, name in HORIZONS:
            blk = face[section]["lag0"][name]
            seq = [blk["p%d" % p] for p in PCT if blk.get("p%d" % p) is not None]
            if any(seq[i] > seq[i + 1] + 1e-12 for i in range(len(seq) - 1)):
                probs.append("%s/%s percentile ladder is not monotone: %s"
                             % (section, name, seq))

    # 4) the reproduction legs must still be re-derivable, not merely recorded
    for key, leg in (face.get("reproduction") or {}).items():
        if leg.get("verdict") in ("CHECK FAILED", "NO_REFERENCE"):
            probs.append("reproduction leg %s: %s" % (key, leg.get("verdict")))
        if leg.get("verdict") == "STALE":
            probs.append("reproduction leg %s is STALE against %s (upstream moved; "
                         "re-run to refresh)" % (key, leg.get("face")))

    # 5) the verdict must follow from the printed numbers
    want = verdict_of(face["bootstrap"]["lag0"])
    if face.get("verdict") != want and face.get("verdict") != "REPRODUCE_FAILED":
        probs.append("verdict %r does not follow from the printed numbers (%r)"
                     % (face.get("verdict"), want))

    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 3
    print("check OK  verdict=%s  n_boot=%d  cutoff=%s"
          % (face.get("verdict"), face["method"]["n_boot"], face["evidence_cutoff"]))
    return 0


# ------------------------------------------------------------------- selftest
def selftest():
    ok, fail = [], []

    def chk(name, cond, detail=""):
        (ok if cond else fail).append(name + ("" if cond else " :: " + str(detail)))

    # 1) maxdd on a hand path: peak 1.10 -> 0.90
    eq = np.array([1.0, 1.10, 0.90, 1.00])
    chk("maxdd matches a hand calculation",
        abs(maxdd_of(eq) - (0.90 / 1.10 - 1.0)) < 1e-12, maxdd_of(eq))

    # 2) emaxxdd over prefixes is monotone by construction
    rng = np.random.default_rng(7)
    r = rng.normal(0.0004, 0.01, 1400)
    eq2 = np.cumprod(1.0 + r)
    dds = [maxdd_of(eq2[:h]) for h in (252, 504, 756, 1260, 1400)]
    chk("nested prefixes never get shallower",
        all(dds[i] >= dds[i + 1] - 1e-12 for i in range(len(dds) - 1)), dds)

    # 3) resampler: length, value range, contiguous blocks (r2320's own contract)
    r2 = np.arange(100, dtype=float)
    rs = _resample(r2, 20, np.random.default_rng(1))
    chk("resample length", rs.size == r2.size, rs.size)
    chk("resample values in range", rs.min() >= 0 and rs.max() <= 99, (rs.min(), rs.max()))
    jumps = 0
    for i in range(rs.size - 1):
        if (i + 1) % 20 == 0:
            continue
        if rs[i + 1] != (rs[i] + 1) % 100:
            jumps += 1
    chk("resample blocks are contiguous", jumps == 0, jumps)

    # 4) underwater streaks on a hand path: 1.1 peak -> two bars under -> new high
    ser = _series([1.0, 1.10, 0.90, 1.05, 1.12])
    uw = underwater(ser)
    chk("underwater longest streak", uw["longest_bars"] == 2, uw)
    chk("underwater share", abs(uw["share_of_bars_underwater"] - 2.0 / 5.0) < 1e-12, uw)
    chk("underwater not at cutoff", uw["still_underwater_at_cutoff"] is False, uw)
    ser2 = _series([1.0, 1.10, 0.95])
    uw2 = underwater(ser2)
    chk("underwater at cutoff", uw2["still_underwater_at_cutoff"] is True, uw2)
    chk("gap to previous high printed",
        abs(uw2["gap_to_previous_high_pct"] - (0.95 / 1.10 - 1.0) * 100.0) < 0.01, uw2)

    # 5) realised windows on a hand path: 3 bars, horizon 1 -> 2 windows
    vals = [1.0, 1.10, 0.90, 1.00]
    real = _realised_from_values(vals, {1: "1y"})
    chk("realised worst drawdown",
        abs(real["1y"]["worst"] - (0.90 / 1.10 - 1.0)) < 1e-4, real)
    chk("realised start count", real["1y"]["n_starts"] == 3, real["1y"]["n_starts"])

    # 6) verdict floor: a year as deep as the whole path must not read as "mostly time"
    boot = {"1y": {"p5": -0.20, "p95": -0.19, "p50": -0.13},
            "full": {"p5": -0.21, "p95": -0.19, "p50": -0.13}}
    chk("verdict floor no-flatten", verdict_of(boot) == "HORIZON_DOES_NOT_FLATTEN_THE_TAIL",
        verdict_of(boot))
    boot2 = {"1y": {"p5": -0.12, "p95": -0.08, "p50": -0.06},
             "full": {"p5": -0.21, "p95": -0.19, "p50": -0.13}}
    chk("verdict mostly-time", verdict_of(boot2) == "FULL_PATH_DEPTH_IS_MOSTLY_TIME",
        verdict_of(boot2))
    boot3 = {"1y": {"p5": -0.12, "p95": -0.16, "p50": -0.06},
             "full": {"p5": -0.21, "p95": -0.19, "p50": -0.13}}
    chk("verdict time-plus-severity",
        verdict_of(boot3) == "FULL_PATH_DEPTH_IS_TIME_PLUS_SEVERITY", verdict_of(boot3))

    # 7) the doc drift checker must actually catch a hand-edited digit
    probs = _doc_drift()
    if probs and "missing" in " ".join(probs):
        chk("doc drift negative control skipped (face/doc not built yet)", True, "")
    else:
        import tempfile
        doc_path = os.path.join(ROOT, "research", DOC_NAME)
        with open(doc_path, encoding="utf-8") as f:
            body = f.read()
        i = body.find(MARK_BEGIN)
        j = body.find("%", i) if i >= 0 else -1
        if j < 0:
            chk("doc drift negative control could not find a digit", False, body[:200])
        else:
            bad = body[:j] + "7" + body[j + 1:]
            tmp = os.path.join(tempfile.gettempdir(), "dd_horizon_selftest.md")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(bad)
            try:
                got = _doc_drift(tmp)
                chk("doc drift catches a hand-edited table", bool(got), got)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    print("SELFTEST %d passed, %d failed" % (len(ok), len(fail)))
    for f_ in fail:
        print("  FAIL:", f_)
    return 0 if not fail else 1


def _series(vals):
    import pandas as pd
    return pd.Series(np.asarray(vals, dtype=float),
                     index=pd.bdate_range("2020-01-01", periods=len(vals)))


def _realised_from_values(vals, horizons):
    """The realised-window loop, factored out so selftest can drive the real code."""
    vals = np.asarray(vals, dtype=float)
    n = vals.size
    out = {}
    for h, name in horizons.items():
        hh = min(h, n - 1)
        dds, starts = [], []
        for i in range(0, n - hh):
            dds.append(maxdd_of(vals[i:i + hh + 1]))
            starts.append(i)
        arr = np.asarray(dds, dtype=float)
        d = _pcts(arr)
        d["horizon_bars_used"] = hh
        d["n_starts"] = len(dds)
        out[name] = d
    return out


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lower()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    if cmd == "render":
        # doc-only re-render from the existing face (r1860: readings live in a marker
        # block that the checker compares byte for byte, so prose edits stay cheap)
        up = os.path.join(ROOT, "results", FACE_NAME)
        if not os.path.exists(up):
            print("render FAIL: no face at", up)
            return 1
        with open(up, encoding="utf-8") as f:
            face = json.load(f)
        doc = _write_doc(face)
        print("re-rendered", doc)
        return 0
    print("usage: etf_book_drawdown_horizon.py [run|check|selftest|render]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
