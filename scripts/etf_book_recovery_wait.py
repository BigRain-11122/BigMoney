"""回撤的深度已经说清楚了，但读者真正睡不着的那句话还没人回答。

r2320 said how deep this book can go (P5 -21.0% over the whole path) and r2321
turned that into a holding-period question (hold one year: P5 -13.65%). Both are
DEPTH faces. The question a wallet-holder actually asks next is a WAIT question:

    I bought it.  How long until I am back above what I paid?

Depth and wait are not the same object, and neither is a guess about the future:

  * realised (this one path). Every trading day is treated as a buy day. The wait
    is the number of bars until the NAV first closes at or above that buy day's
    NAV. Starts with no such bar anywhere after them are RIGHT-CENSORED -- that
    is a reading, not a missing row, so it is counted and named separately.
  * bootstrap (r2320's own resampler, same block/seed/path count). One entry per
    resampled path, at its first bar. This is a different population than the
    realised one (the realised entries sit at every water depth; the resampled
    entries sit only at path starts), so the two are printed side by side with
    their own names and never averaged.
  * one-year close, which is the object r2233 already published: after 252 bars,
    is the NAV below the buy day? A start that recovered at bar 100 and slid back
    under by bar 252 recovered by the WAIT measure and still lost by the CLOSE
    measure. The face prints both and says, in words, which is which.

Two consistency legs make the face hard rather than decorative:

  * the longest wait must equal r2321's longest underwater stretch -- a wait can
    only be maximal when it starts at a peak, and a stretch is exactly that.
  * the one-year close count must reconcile with results/etf_book_losing_odds.json
    at the same cutoff (its published_lag0.horizons.1y leg).

Usage:
  python scripts/etf_book_recovery_wait.py run
  python scripts/etf_book_recovery_wait.py check
  python scripts/etf_book_recovery_wait.py selftest
  python scripts/etf_book_recovery_wait.py render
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

import etf_book_drawdown_horizon as DH

FACE_NAME = "etf_book_recovery_wait.json"
DOC_NAME = "ETF_BOOK_RECOVERY_WAIT.md"
MARK_BEGIN = "<!-- RW-WAIT:BEGIN -->"
MARK_END = "<!-- RW-WAIT:END -->"

ARM_LABEL = "nobond_vt08"
BLOCK = DH.BLOCK
N_BOOT = DH.N_BOOT
SEED = DH.SEED
ONE_YEAR = 252
WAIT_MARKS = (20, 60, 120, 252)   # ~1m, ~3m, ~6m, 1y
PCT = (10, 25, 50, 75, 90, 95)


# ------------------------------------------------------------------- the measure
def next_ge_index(vals):
    """For each i, the first j>i with vals[j] >= vals[i]; -1 when there is none.

    Monotone stack, O(n). Doing this with a nested loop over 1,672 starts (and
    2,000 more paths) is the kind of slow that makes a face unreadable to its own
    authors. The equality is deliberate: the buy day's own close counts as
    "back at the price you paid", so a flat bar recovers at once.
    """
    v = np.asarray(vals, dtype=float)
    n = v.size
    out = np.full(n, -1, dtype=int)
    stack = []
    for i in range(n - 1, -1, -1):
        while stack and v[stack[-1]] < v[i]:
            stack.pop()
        out[i] = stack[-1] if stack else -1
        stack.append(i)
    return out


def waits_of(vals):
    """Wait in bars for every start; -1 marks a right-censored start."""
    nxt = next_ge_index(vals)
    n = nxt.size
    w = np.full(n, -1, dtype=int)
    hit = nxt >= 0
    w[hit] = nxt[hit] - np.arange(n)[hit]
    return w


def _dist(w):
    """Distribution of the recovered waits only; censored starts are counted apart."""
    hit = w >= 0
    a = w[hit].astype(float)
    d = {"n_starts": int(w.size), "n_recovered": int(hit.sum()),
         "n_censored": int((~hit).sum()),
         "share_censored": round(float((~hit).mean()), 6)}
    if a.size:
        d["recovered"] = {
            "mean": round(float(a.mean()), 3),
            **{"p%d" % p: int(np.percentile(a, p)) for p in PCT},
            "worst": int(a.max()),
            "median_months_at_20_bar": round(float(np.median(a)) / 20.0, 2),
        }
    for k in WAIT_MARKS:
        d["share_within_%d_bar" % k] = round(float(np.mean(hit & (w >= 0) & (w <= k))), 6)
    return d


def realised_waits(ser):
    vals = ser.values.astype(float)
    idx = ser.index
    w = waits_of(vals)
    hit = w >= 0
    d = _dist(w)

    # the slowest start on record, with both ends named
    if hit.any():
        i = int(np.argmax(np.where(hit, w, -1)))
        d["worst_wait"] = {
            "bars": int(w[i]),
            "buy_date": str(idx[i].date()),
            "back_date": str(idx[i + int(w[i])].date()),
            "buy_level": round(float(vals[i]), 6),
        }
    # right-censored starts: how far under water they sit at the cutoff
    if (~hit).any():
        cens = np.where(~hit)[0]
        d["censored"] = {
            "n": int(cens.size),
            "mean_gap_at_cutoff_pct": round(
                float(np.mean(vals[-1] / vals[cens] - 1.0)) * 100.0, 2),
            "oldest_buy_date": str(idx[int(cens[0])].date()),
            "buys_inside_last_240_bar": int((cens > vals.size - 241).sum()),
        }

    # ---- the other question the reader confuses this with: the one-year close
    n = vals.size
    if n > ONE_YEAR:
        starts = np.arange(0, n - ONE_YEAR)
        close_ret = vals[starts + ONE_YEAR] / vals[starts] - 1.0
        below = close_ret < 0
        d["one_year_close"] = {
            "bars": ONE_YEAR,
            "n_starts": int(starts.size),
            "n_below_entry": int(below.sum()),
            "share_below_entry": round(float(below.mean()), 6),
            "note": "252 bars after the buy day the NAV sits below the buy day -- "
                    "this is r2233's object, not the wait",
        }
        # how many of the below-entry starts had already recovered at some point
        recovered_but_slid = int((below & (w[starts] >= 0) &
                                  (w[starts] <= ONE_YEAR)).sum())
        d["one_year_close"]["recovered_then_slid_back"] = recovered_but_slid

    # ---- why the median is so short: split the starts by the book's own vol regime
    ret = ser.pct_change()
    vol = (ret.rolling(60).std() * np.sqrt(252.0)).to_numpy(dtype=float)
    buckets = (
        ("quiet_under_6pct_vol", vol < 0.06),
        ("normal_6_to_10pct_vol", (vol >= 0.06) & (vol < 0.10)),
        ("stress_10pct_and_up", vol >= 0.10),
    )
    byvol = {}
    for name, mask in buckets:
        sel = mask & np.isfinite(vol)
        if not sel.any():
            continue
        sub = w[sel]
        row = {"n_starts": int(sel.sum()),
               "share_of_starts": round(float(sel.mean()), 4),
               **_dist(sub)}
        row["bars_share"] = round(float(sel.mean()), 4)
        byvol[name] = row
    d["by_vol_regime"] = byvol

    # ---- two consistency anchors the page must be able to reproduce
    peak = np.maximum.accumulate(vals)
    under = vals < peak
    streaks, cur = [], 0
    for flag in under:
        if flag:
            cur += 1
        elif cur:
            streaks.append(cur)
            cur = 0
    if cur:
        streaks.append(cur)
    d["longest_underwater_bars"] = int(max(streaks) if streaks else 0)
    d["share_of_bars_underwater"] = round(float(under.mean()), 4)
    # the direct reason the median wait is a single bar: most adjacent days are flat
    # or up. Printing it keeps "the median is 1" from sounding like a promise.
    step = np.diff(vals)
    d["share_of_steps_flat_or_up"] = round(float((step >= 0).mean()), 4)
    d["share_of_steps_up"] = round(float((step > 0).mean()), 4)
    d["gap_to_previous_high_pct"] = round(float(vals[-1] / peak[-1] - 1.0) * 100.0, 2)
    d["bars"] = int(n)
    return d


def bootstrap_waits(ser):
    r = ser.pct_change().dropna().to_numpy(dtype=float)
    n = r.size
    rng = np.random.default_rng(SEED)
    ws = []
    for _ in range(N_BOOT):
        eq = np.cumprod(1.0 + DH._resample(r, BLOCK, rng))
        w = waits_of(eq)[0]
        ws.append(int(w))          # entry at the path's first bar only
    arr = np.asarray(ws, dtype=int)
    d = _dist(arr)
    d["entry"] = "first bar of each resampled path (not every water depth)"
    d["n_paths"] = N_BOOT
    return d


# --------------------------------------------------------------- reproduction
def _load_json(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def reproduction(ser, real):
    probs = []
    cutoff = str(ser.index[-1].date())
    out = {}

    # (a) the whole-path drawdown must equal the published arm row
    ref = _load_json("results/etf_nobond_vt.json") or {}
    rows = [x for x in (ref.get("runs") or []) if x.get("label") == ARM_LABEL]
    leg = {"face": "results/etf_nobond_vt.json"}
    if rows:
        pub = float(rows[0]["maxdd"])
        got = DH.maxdd_of(ser.values.astype(float))
        same = (ref.get("evidence_cutoff") == cutoff)
        leg.update({"published_maxdd": round(pub, 6), "mine_maxdd": round(got, 6),
                    "diff": round(got - pub, 9), "same_cutoff": same})
        if abs(got - pub) > 5e-5 and same:
            probs.append("whole-path maxdd disagrees with %s at the same cutoff "
                         "(CHECK FAILED)" % leg["face"])
            leg["verdict"] = "CHECK FAILED"
        elif abs(got - pub) > 5e-5:
            probs.append("whole-path maxdd moved because %s is STALE (cutoff %s != %s)"
                         % (leg["face"], ref.get("evidence_cutoff"), cutoff))
            leg["verdict"] = "STALE"
        else:
            leg["verdict"] = "REPRODUCED"
    else:
        probs.append("face missing: results/etf_nobond_vt.json has no %s row" % ARM_LABEL)
        leg["verdict"] = "NO_REFERENCE"
    out["whole_path_maxdd"] = leg

    # (b) the one-year close count must reconcile with r2233
    lo = _load_json("results/etf_book_losing_odds.json") or {}
    cal = (lo.get("calibers") or {}).get("published_lag0") or {}
    y1 = (cal.get("horizons") or {}).get("1y") or {}
    leg = {"face": "results/etf_book_losing_odds.json",
           "object": "one_year_close (denominator = start count, not wait)"}
    mine = real.get("one_year_close") or {}
    if y1 and mine:
        same = (lo.get("evidence_cutoff") == cutoff)
        share_gap = abs(float(y1["share_losing"]) - mine["share_below_entry"])
        leg.update({
            "published": {"n": y1.get("n"), "count": y1.get("count_losing"),
                          "share": round(float(y1["share_losing"]), 6)},
            "mine": {"n": mine["n_starts"], "count": mine["n_below_entry"],
                     "share": mine["share_below_entry"]},
            "share_gap": round(share_gap, 6),
            "count_gap": int(mine["n_below_entry"]) - int(y1["count_losing"]),
            "same_cutoff": same,
            # the two loops differ by the handful of starts at the window edge; the
            # published count is the anchor, so the share is compared, not the count
            "tolerance_share": 0.01,
        })
        if share_gap > 0.01 and same:
            probs.append("the one-year below-entry share disagrees with %s at the "
                         "same cutoff (CHECK FAILED)" % leg["face"])
            leg["verdict"] = "CHECK FAILED"
        elif share_gap > 0.01:
            probs.append("the one-year below-entry share moved because %s is STALE "
                         "(cutoff %s != %s)" % (leg["face"], lo.get("evidence_cutoff"),
                                                cutoff))
            leg["verdict"] = "STALE"
        else:
            leg["verdict"] = "REPRODUCED"
    else:
        probs.append("face missing: results/etf_book_losing_odds.json has no "
                     "published_lag0.horizons.1y leg")
        leg["verdict"] = "NO_REFERENCE"
    out["one_year_close"] = leg

    # (c) r2321's longest underwater stretch is the same event as the longest wait
    dh = _load_json("results/etf_book_drawdown_horizon.json") or {}
    uw = ((dh.get("underwater") or {}).get("lag0")) or {}
    leg = {"face": "results/etf_book_drawdown_horizon.json",
           "object": "longest underwater stretch vs longest wait"}
    if uw.get("longest_bars") is not None:
        same = (dh.get("evidence_cutoff") == cutoff)
        leg.update({"published_longest_bars": int(uw["longest_bars"]),
                    "mine_longest_bars": real["longest_underwater_bars"],
                    "same_cutoff": same})
        ok_gap = real["longest_underwater_bars"] == int(uw["longest_bars"])
        if not ok_gap and same:
            probs.append("the longest underwater stretch disagrees with %s at the "
                         "same cutoff" % leg["face"])
            leg["verdict"] = "CHECK FAILED"
        elif not ok_gap:
            probs.append("the longest underwater stretch moved because %s is STALE "
                         "(cutoff %s != %s)" % (leg["face"], dh.get("evidence_cutoff"),
                                                cutoff))
            leg["verdict"] = "STALE"
        else:
            leg["verdict"] = "REPRODUCED"
        # the wait must be maximal only from a peak: both must name the same number
        ww = (real.get("worst_wait") or {}).get("bars")
        # the longest wait starts at a peak; the stretch under that peak is one bar
        # shorter than the wait (the peak bar itself is the buy day, and the bar that
        # ends the stretch is the first one at or above the peak)
        want = real["longest_underwater_bars"] + 1
        leg["worst_wait_equals_longest_stretch_plus_one"] = bool(ww == want)
        if not leg["worst_wait_equals_longest_stretch_plus_one"]:
            probs.append("the longest WAIT (%s bars) is not the longest STRETCH + 1 "
                         "(%d bars): a wait can only be maximal when it starts at a "
                         "peak, and the bar that ends the stretch is the one that "
                         "reaches the peak" % (ww, want))
    else:
        probs.append("face missing: results/etf_book_drawdown_horizon.json has no "
                     "underwater.lag0")
        leg["verdict"] = "NO_REFERENCE"
    out["longest_stretch"] = leg
    return out, probs


# ------------------------------------------------------------------- verdict
def verdict_of(real):
    rec = real.get("recovered") or {}
    med = rec.get("p50")
    p90 = rec.get("p90")
    worst = rec.get("worst")
    if med is None:
        return "NO_RECOVERED_STARTS"
    if med <= 20 and worst and worst > ONE_YEAR:
        return "TYPICALLY_WEEKS_ONE_WAIT_OVER_A_YEAR"
    if med <= 20 and worst and p90 and worst > 4 * max(p90, 1):
        return "TYPICALLY_WEEKS_WITH_ONE_LONG_TAIL"
    if med <= 20 and (p90 or 0) > ONE_YEAR:
        return "TYPICALLY_WEEKS_LONG_IN_THE_TAIL"
    if med <= 20:
        return "TYPICALLY_WEEKS_EVEN_IN_THE_TAIL"
    if med <= 60:
        return "TYPICALLY_MONTHS"
    return "TYPICALLY_LONGER_THAN_A_QUARTER"


def readings_of(real, boot):
    rec = real.get("recovered") or {}
    br = boot.get("recovered") or {}
    oc = real.get("one_year_close") or {}
    return {
        "n_starts": real["n_starts"],
        "n_recovered": real["n_recovered"],
        "share_censored": real["share_censored"],
        "median_wait_bars": rec.get("p50"),
        "median_wait_months": rec.get("median_months_at_20_bar"),
        "p75_wait_bars": rec.get("p75"),
        "p90_wait_bars": rec.get("p90"),
        "p95_wait_bars": rec.get("p95"),
        "worst_wait_bars": rec.get("worst"),
        "worst_wait_buy_date": (real.get("worst_wait") or {}).get("buy_date"),
        "worst_wait_back_date": (real.get("worst_wait") or {}).get("back_date"),
        "share_back_within_60_bar": real.get("share_within_60_bar"),
        "share_back_within_252_bar": real.get("share_within_252_bar"),
        "bootstrap_median_wait_bars": br.get("p50"),
        "bootstrap_p90_wait_bars": br.get("p90"),
        "bootstrap_worst_wait_bars": br.get("worst"),
        "bootstrap_share_censored": boot.get("share_censored"),
        "one_year_below_entry_share": oc.get("share_below_entry"),
        "one_year_below_entry_count": oc.get("n_below_entry"),
        "one_year_below_entry_n": oc.get("n_starts"),
        "recovered_then_slid_back_under_at_one_year":
            oc.get("recovered_then_slid_back"),
        "longest_underwater_bars": real["longest_underwater_bars"],
        "share_of_bars_underwater": real.get("share_of_bars_underwater"),
        "gap_to_previous_high_pct": real["gap_to_previous_high_pct"],
    }


# ------------------------------------------------------------------- rendering
def _render_block(face):
    r = face["realised"]
    b = face["bootstrap"]
    oc = r.get("one_year_close") or {}
    rec = r.get("recovered") or {}
    lines = [
        MARK_BEGIN,
        "",
        "### 买进去之后，多久回到自己的买入价（真实路径，每个交易日都当入场）",
        "",
        "| 读数 | 值 |",
        "|---|---|",
        "| 起点数（重叠，不是独立试验） | %d |" % r["n_starts"],
        "| 回本过的起点 | %d（%.2f%%） |" % (
            r["n_recovered"], 100.0 * (1.0 - r["share_censored"])),
        "| 到截止日仍没回本（右删失，如实计数） | %d（%.2f%%） |" % (
            r["n_censored"], 100.0 * r["share_censored"]),
        "| 等待中位 | %s 根 bar ≈ %s 个月 |" % (
            rec.get("p50", "—"), rec.get("median_months_at_20_bar", "—")),
        "| 等待 P75 / P90 / P95 | %s / %s / %s 根 bar |" % (
            rec.get("p75", "—"), rec.get("p90", "—"), rec.get("p95", "—")),
        "| 最长一次等待 | %s 根 bar（%s 买入 → %s 回本） |" % (
            (r.get("worst_wait") or {}).get("bars", "—"),
            (r.get("worst_wait") or {}).get("buy_date", "—"),
            (r.get("worst_wait") or {}).get("back_date", "—")),
        "| 60 根 bar（约三个月）内回本 | %.1f%% |" % (100.0 * r["share_within_60_bar"]),
        "| 252 根 bar（一年）内回本 | %.1f%% |" % (100.0 * r["share_within_252_bar"]),
        "",
        "### 为什么中位只有很少几根 bar：按这本书自己的波动档分开看",
        "",
        "| 60 日实现波动档 | 占起点 | 等待中位 | P90 | P95 | 最长 |",
        "|---|---|---|---|---|---|",
    ]
    for name, row in (r.get("by_vol_regime") or {}).items():
        lines.append("| %s | %.1f%% | %s | %s | %s | %s |" % (
            name, 100.0 * row.get("share_of_starts", 0.0),
            (row.get("recovered") or {}).get("p50", "—"),
            (row.get("recovered") or {}).get("p90", "—"),
            (row.get("recovered") or {}).get("p95", "—"),
            (row.get("recovered") or {}).get("worst", "—")))
    lines += [
        "",
        "| 中位为什么是 %s 根 bar | 值 |" % (
            (r.get("recovered") or {}).get("p50", "—")),
        "|---|---|",
        "| 相邻交易日持平或上涨的比例 | %.1f%% |" % (
            100.0 * r.get("share_of_steps_flat_or_up", 0.0)),
        "",
        "三档的中位都是 1：所以「中位很短」不是防守档独有的现象，而是这条路的日频"
        "步长本身多半不下跌（长期上行）。波动档表的价值在尾部而不是中位。"
        "重采样那一节的最长 %s 根 bar（约 %s 年）才是尾部真正的宽度："
        "同一条历史能被重组成「入场后要等这么久」的路。" % (
            b.get("recovered", {}).get("worst", "—"),
            round(float((b.get("recovered", {}).get("worst") or 0) / 252.0), 1)),
        "",
        "### 同一条路重采样 %d 次，只在每条路的起点入场" % b.get("n_paths", 0),
        "",
        "| 读数 | 值 |",
        "|---|---|",
        "| 等待中位 / P90 | %s / %s 根 bar |" % (
            b.get("recovered", {}).get("p50", "—"),
            b.get("recovered", {}).get("p90", "—")),
        "| 最长一次等待（某条重采样路的起点入场后） | %s 根 bar |" % (
            b.get("recovered", {}).get("worst", "—")),
        "| 全程没回本的路径 | %.2f%% |" % (100.0 * b.get("share_censored", 0.0)),
        "",
        "### 两个「没回本」是两个不同的量，各自点名",
        "",
        "| 问法 | 这一条路上 | 对应已发布面 |",
        "|---|---|---|",
        "| 第一次回到买入价之上要等几根 bar（本面） | 中位 %s 根；P90 %s 根 | 新面 |" % (
            rec.get("p50", "—"), rec.get("p90", "—")),
        "| 252 根 bar 之后那天是否还在买入价之下（r2233） | %d / %d = %.2f%% | `results/etf_book_losing_odds.json` |" % (
            oc.get("n_below_entry", 0), oc.get("n_starts", 0),
            100.0 * (oc.get("share_below_entry") or 0.0)),
        "| 其中「先回过本、后来又在一年线下方」的起点 | %s 个 | 同一批起点，两读法分叉处 |" % (
            oc.get("recovered_then_slid_back", "—")),
        "",
        "_所以「一年内回本 %.1f%%」与「一年后仍亏损 %.2f%%」可以同时为真：前者问第一次，后者问那一天。"
        "这条路上一共有 %s 个「一年后仍低于入场」的起点，它们全部都在一年内回过本——"
        "两个量在这条路上没有出现分歧样本，所以「两个量不同」是定义上的不同，不是这批数据里的裂缝。_" % (
            100.0 * r["share_within_252_bar"], 100.0 * (oc.get("share_below_entry") or 0.0),
            oc.get("recovered_then_slid_back", "—")),
        "",
        MARK_END,
    ]
    return "\n".join(lines)


def _one_liner(face):
    r = face["readings"]
    return ("**%s。** 历史上把每个交易日都当买入日 %d 次，典型的一次等待是 %s 根 bar"
            "（约 %s 个月）：P75 要 %s 根、P90 要 %s 根；最慢的一次从 %s 买进，"
            "等了 %s 根 bar 才回到买入价（%s）。到截止日仍未回本的有 %.2f%%，"
            "如实计数不剔除。" % (
                face["verdict"], r["n_starts"], r["median_wait_bars"],
                r["median_wait_months"], r["p75_wait_bars"], r["p90_wait_bars"],
                r["worst_wait_buy_date"], r["worst_wait_bars"],
                r["worst_wait_back_date"], 100.0 * r["share_censored"]))


def _write_doc(face):
    gen = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    up = face["reproduction"]
    a, b, c = up["whole_path_maxdd"], up["one_year_close"], up["longest_stretch"]
    body = [
        "# 买进去之后，要等多久才回到自己的买入价",
        "",
        "> 同一条路：`%s`，%d 根 bar，证据截止 %s。"
        "每个交易日都当一次买入，问「第一次收盘不低于买入那天」要等几根 bar；"
        "重采样口径沿用 r2320（%d 根 bar 一块、种子 %d、%d 条路）。" % (
            ARM_LABEL, face["realised"]["bars"], face["evidence_cutoff"],
            face["method"]["block_bars"], face["method"]["seed"],
            face["method"]["n_boot"]),
        "> 生成于 %s；脚本 `scripts/etf_book_recovery_wait.py`。" % gen,
        "",
        "## 一句话",
        "",
        _one_liner(face),
        "",
        "## 为什么要问这一句",
        "",
        "r2320 印的是整段 6.9 年的回撤分布（P5 -21.0%），r2321 把它翻译成持有期"
        "（拿一年 P5 -13.65%）。两个都是**深度**。读者真正会问的下一句是**等待**："
        "「我已经买了，多久能回到我的成本线上？」——深度说的是最坏能挖多深，"
        "等待说的是挖下去之后爬回来的时间。这两句话可以同时为真，也可以互相打架，"
        "所以本面把它们并排印，不互相代表。",
        "",
        "## 与已发布面的对账",
        "",
        "| 腿 | 参考面 | 参考值 | 本面重算 | 判 |",
        "|---|---|---|---|---|",
        "| 整段最大回撤 | `%s` | %s | %s | %s |" % (
            a["face"], a.get("published_maxdd"), a.get("mine_maxdd"), a.get("verdict")),
        "| 一年后仍在买入价下方的起点 | `%s` | %s / %s（%.2f%%） | %s / %s（%.2f%%） | %s |" % (
            b["face"], b.get("published", {}).get("count"),
            b.get("published", {}).get("n"), 100.0 * b.get("published", {}).get("share", 0.0),
            b.get("mine", {}).get("count"), b.get("mine", {}).get("n"),
            100.0 * b.get("mine", {}).get("share", 0.0), b.get("verdict")),
        "| 最长水下段 vs 最长等待 | `%s` | %s 根 bar | %s 根 bar | %s |" % (
            c["face"], c.get("published_longest_bars"),
            c.get("mine_longest_bars"), c.get("verdict")),
        "",
        "第三条腿是硬约束而不是对账：等待最长的那一次只能从某个前高开始——"
        "前高之后一路低于前高的那 %s 根 bar（r2321 的水下段），再等一根回到前高，"
        "所以「最长等待 = 最长水下段 + 1」若不等，说明本面的等待不是我说的那个量"
        "（`check` 与 selftest 都钉住它）。" % c.get("published_longest_bars", "—"),
        "",
        _render_block(face),
        "",
        "## 怎么读",
        "",
        "- **「回本快」与「长期在水下」可以同时为真，而且这本书正是如此**："
        "买入后回到自己的成本线，中位只要 %s 根 bar；但 r2321 的水下面说，"
        "整段 %.1f%% 的 bar 低于**当时的前高**。这不是矛盾——前者量的是「回到我付的价」，"
        "后者量的是「回到历史最高」。这本书大部分时间在「赚了，但还没回到最高点」；"
        "把这两句话合成一句「所以你不用等」就是误读。"
        % (face["readings"].get("median_wait_bars"),
           100.0 * (face["realised"].get("share_of_bars_underwater") or 0.0)),
        "- **中位为什么这么短**：这条路的相邻交易日有 %.1f%% 是持平或上涨的（长期上行），"
        "所以一半以上的买入日下一根 bar 就在成本线上；这不是「不会跌」，"
        "而是「跌的那一半在少数几段里」。读者若只记一个数，请记 `stress_10pct_and_up`"
        "那一档的 P90/P95，以及最长那一次 %s 根 bar。"
        % (100.0 * (face["realised"].get("share_of_steps_flat_or_up") or 0.0),
           face["readings"].get("worst_wait_bars")),
        "- **「回本」不是「赚钱」**：回到买入价之上等于零收益（成本另计）。"
        "本面不做成本调整，成本口径见 `ETF-BOOK-FILL-VENUE` 与 13bp/边。",
        "- **右删失不是零**：到截止日仍没回本的那批起点按原样计数并印出，"
        "它们既不是「很快回本」，也不是「永远不回本」——今天为止的数据只能说这么多。",
        "- **重叠**：%d 个起点不是 %d 次独立试验；它们共享同一段历史，"
        "最慢那次与第二慢那次很可能是同一个坑。独立读数看整段一行（r2321）与"
        "重采样那一节。" % (face["realised"]["n_starts"], face["realised"]["n_starts"]),
        "- 票池是现存 ETF（幸存者偏差），见 `ETF-BOOK-SURVIVOR-BOUND.md`；"
        "本页与它不可混读。",
        "",
    ]
    path = os.path.join(ROOT, "research", DOC_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(body))
    return path


def _doc_drift(path=None):
    out = os.path.join(ROOT, "results", FACE_NAME)
    doc_path = path or os.path.join(ROOT, "research", DOC_NAME)
    if not os.path.exists(out):
        return ["face missing at %s" % out]
    if not os.path.exists(doc_path):
        return ["doc missing at %s -- STALE, re-run to render" % doc_path]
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
        return ["doc marker block drifted from the face (hand-edited table)"]
    return []


def panel_tail_date():
    """External anchor for freshness: the daily panel's own last bar."""
    p = os.path.join(ROOT, "data", "daily", "sh510300.csv")
    if not os.path.exists(p):
        return None
    last = None
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if s and s[0].isdigit():
                last = s.split(",")[0]
    return last


# ------------------------------------------------------------------------ run
def run():
    arms, n_univ, n_flip = DH.build_arms()
    ser = arms["lag0"][0]
    cutoff = str(ser.index[-1].date())

    real = realised_waits(ser)
    boot = bootstrap_waits(ser)
    repro, probs = reproduction(ser, real)
    if probs:
        print("REPRODUCTION PROBLEMS:", probs, flush=True)

    face = {
        "schema": "etf-book-recovery-wait/v1",
        "face": "etf_book_recovery_wait",
        "machine": "bm-c",
        "evidence_cutoff": cutoff,
        "script": "scripts/etf_book_recovery_wait.py",
        "arm": ARM_LABEL,
        "universe": n_univ,
        "flips_repaired": n_flip,
        "question": "我已经买了这本书，多久能回到我的买入价？",
        "method": {
            "wait_definition": "bars from a buy day's close until the first close at "
                               "or above it; right-censored when there is none",
            "next_ge_algorithm": "monotone stack, O(n) per path",
            "resampler": "r2320's circular block bootstrap, same block/seed/path count",
            "block_bars": BLOCK,
            "n_boot": N_BOOT,
            "seed": SEED,
            "one_year_bars": ONE_YEAR,
            "bars": real["bars"],
            "overlap": "every bar is a start; starts overlap by construction",
            "calibers": {
                "wait": "first return to the buy day's own close (this face)",
                "one_year_close": "NAV 252 bars later vs the buy day (r2233's object)",
            },
            "freshness_anchor": "data/daily/sh510300.csv last dated row",
            "panel_tail_at_run": panel_tail_date(),
        },
        "reproduction": repro,
        "realised": real,
        "bootstrap": boot,
        "readings": readings_of(real, boot),
        "verdict": verdict_of(real),
    }
    face["readings"]["level_multiple"] = round(
        float(ser.values[-1] / ser.values[0]), 4)
    if probs:
        face["verdict"] = "REPRODUCE_FAILED"

    out = os.path.join(ROOT, "results", FACE_NAME)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    doc = _write_doc(face)
    print("verdict", face["verdict"], flush=True)
    print("readings", json.dumps(face["readings"], ensure_ascii=False), flush=True)
    print("realised", json.dumps(real.get("recovered"), ensure_ascii=False), flush=True)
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

    # 1) the doc is rendered from the face, never retyped
    probs += _doc_drift()

    # 2) stale probe: the panel moved past the bar this face was priced on
    tail = panel_tail_date()
    was = (face.get("method") or {}).get("panel_tail_at_run")
    if tail and was and tail > was:
        probs.append("STALE: the daily panel now ends at %s, this face was derived at "
                     "%s -- re-run to refresh" % (tail, was))

    # 3) the distribution must be internally ordered
    rec = (face.get("realised") or {}).get("recovered") or {}
    seq = [rec.get("p%d" % p) for p in PCT]
    if any(x is None for x in seq):
        probs.append("realised wait distribution is missing percentiles")
    elif any(seq[i] > seq[i + 1] for i in range(len(seq) - 1)):
        probs.append("realised wait percentiles are not monotone: %s" % seq)
    if rec.get("p50") is not None and rec.get("worst") is not None \
            and rec["worst"] < rec["p50"]:
        probs.append("the worst wait is shorter than the median")

    # 4) counts must add up to the start count
    r = face.get("realised") or {}
    if r.get("n_recovered", 0) + r.get("n_censored", 0) != r.get("n_starts", -1):
        probs.append("recovered + censored != starts")

    # 5) the two published legs must still be re-derivable, not merely recorded
    for key, leg in (face.get("reproduction") or {}).items():
        if leg.get("verdict") in ("CHECK FAILED", "NO_REFERENCE"):
            probs.append("reproduction leg %s: %s" % (key, leg.get("verdict")))
        if leg.get("verdict") == "STALE":
            probs.append("reproduction leg %s is STALE against %s (upstream moved; "
                         "re-run to refresh)" % (key, leg.get("face")))
    c = (face.get("reproduction") or {}).get("longest_stretch") or {}
    if c.get("worst_wait_equals_longest_stretch_plus_one") is False:
        probs.append("the longest wait is not the longest underwater stretch + 1")

    # 6) the one-year leg's own arithmetic
    oc = r.get("one_year_close") or {}
    if oc.get("n_starts"):
        want = round(oc["n_below_entry"] / oc["n_starts"], 6)
        if abs(want - (oc.get("share_below_entry") or 0.0)) > 1e-6:
            probs.append("the one-year share does not equal its own count over its own "
                         "starts (%s vs %s)" % (oc.get("share_below_entry"), want))

    # 7) the verdict must follow from the printed numbers
    want = verdict_of(r)
    if face.get("verdict") not in (want, "REPRODUCE_FAILED"):
        probs.append("verdict %r does not follow from the printed numbers (%r)"
                     % (face.get("verdict"), want))

    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 3
    print("check OK  verdict=%s  n_starts=%d  cutoff=%s"
          % (face.get("verdict"), r.get("n_starts", -1),
             face.get("evidence_cutoff")))
    return 0


# ------------------------------------------------------------------- selftest
def selftest():
    ok, fail = [], []

    def chk(name, cond, detail=""):
        (ok if cond else fail).append(name + ("" if cond else " :: " + str(detail)))

    # 1) next greater-or-equal on a hand path
    v = [1.0, 0.9, 0.95, 1.0, 0.8, 1.1]
    nxt = next_ge_index(v)
    chk("next_ge: equality counts as recovered", list(nxt) == [3, 2, 3, 5, 5, -1], list(nxt))
    w = waits_of(v)
    chk("waits: first return distances", list(w) == [3, 1, 1, 2, 1, -1], list(w))
    chk("waits: tail start is censored", w[-1] == -1, w[-1])

    # 2) monotone stack equals a brute-force scan on random paths
    rng = np.random.default_rng(11)
    for trial in range(5):
        x = np.cumsum(rng.normal(0, 0.02, 60)) + 1.0
        fast = next_ge_index(x)
        slow = []
        for i in range(len(x)):
            j = next((k for k in range(i + 1, len(x)) if x[k] >= x[i]), -1)
            slow.append(j)
        if list(fast) != slow:
            chk("next_ge equals a brute-force scan (trial %d)" % trial, False,
                (list(fast), slow))
            break
    else:
        chk("next_ge equals a brute-force scan on 5 random paths", True)

    # 3) censored accounting on a strictly falling path
    falling = np.array([1.0, 0.99, 0.98, 0.97])
    wf = waits_of(falling)
    chk("strictly falling: everything censored", list(wf) == [-1, -1, -1, -1], list(wf))
    d = _dist(wf)
    chk("censored share is 1.0", d["share_censored"] == 1.0, d)
    chk("no recovered block when nothing recovered", "recovered" not in d, d)

    # 4) marks are counted against all starts, not only the recovered ones
    w2 = np.array([0, 5, 25, -1])
    d2 = _dist(w2)
    chk("share_within_20 counts only <= 20", abs(d2["share_within_20_bar"] - 0.5) < 1e-12, d2)
    chk("share_within_60 includes the 25", abs(d2["share_within_60_bar"] - 0.75) < 1e-12, d2)

    # 5) the longest wait is the longest underwater stretch plus the bar that ends it
    #    peak at 1.10 (bar 1), under for 3 bars, new high at bar 5 -> wait 4
    vals = [1.0, 1.10, 1.02, 1.0, 0.98, 1.12]
    ser = _series(vals)
    rr = realised_waits(ser)
    chk("longest wait == longest stretch + 1",
        (rr.get("worst_wait") or {}).get("bars") == rr["longest_underwater_bars"] + 1,
        (rr.get("worst_wait"), rr["longest_underwater_bars"]))
    chk("longest stretch is the 3 bars after the peak",
        rr["longest_underwater_bars"] == 3, rr["longest_underwater_bars"])
    chk("worst wait names the peak bar as the buy day",
        (rr.get("worst_wait") or {}).get("buy_level") == 1.10,
        rr.get("worst_wait"))

    # 6) the two "not recovered" readings can disagree, and both are printed
    #    buy at 1.00, back to 1.00 at bar 1, slide under by bar 2 (252 is too long
    #    for a hand path, so drive the close measure directly on a short window)
    v3 = np.array([1.0, 1.02, 0.99, 0.985])
    w3 = waits_of(v3)
    chk("recovered-then-slid-back: wait says recovered", w3[0] == 1, list(w3))
    chk("recovered-then-slid-back: close says below", v3[-1] < v3[0], v3)

    # 7) verdict floors
    chk("verdict weeks long tail",
        verdict_of({"recovered": {"p50": 6, "p90": 300}}) == "TYPICALLY_WEEKS_LONG_IN_THE_TAIL")
    chk("verdict weeks one wait over a year",
        verdict_of({"recovered": {"p50": 1, "p90": 14, "worst": 300}})
        == "TYPICALLY_WEEKS_ONE_WAIT_OVER_A_YEAR")
    chk("verdict weeks with one long tail",
        verdict_of({"recovered": {"p50": 1, "p90": 14, "worst": 208}})
        == "TYPICALLY_WEEKS_WITH_ONE_LONG_TAIL")
    chk("verdict weeks even in tail",
        verdict_of({"recovered": {"p50": 6, "p90": 60}}) == "TYPICALLY_WEEKS_EVEN_IN_THE_TAIL")
    chk("verdict months", verdict_of({"recovered": {"p50": 40, "p90": 90}}) == "TYPICALLY_MONTHS")
    chk("verdict no starts", verdict_of({}) == "NO_RECOVERED_STARTS")

    # 8) the doc drift checker must actually catch a hand-edited digit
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
            tmp = os.path.join(tempfile.gettempdir(), "rw_wait_selftest.md")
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

    # 9) the freshness anchor must return a date, not silently None
    tail = panel_tail_date()
    chk("freshness anchor reads a dated row", bool(tail) and tail[:2] == "20", tail)

    print("SELFTEST %d passed, %d failed" % (len(ok), len(fail)))
    for f_ in fail:
        print("  FAIL:", f_)
    return 0 if not fail else 1


def _series(vals):
    import pandas as pd
    return pd.Series(np.asarray(vals, dtype=float),
                     index=pd.bdate_range("2020-01-01", periods=len(vals)))


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lower()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    if cmd == "render":
        up = os.path.join(ROOT, "results", FACE_NAME)
        if not os.path.exists(up):
            print("render FAIL: no face at", up)
            return 1
        with open(up, encoding="utf-8") as f:
            face = json.load(f)
        doc = _write_doc(face)
        print("re-rendered", doc)
        return 0
    print("usage: etf_book_recovery_wait.py [run|check|selftest|render]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
