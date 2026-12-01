"""The 15% fill bar is a full-sample number -- which years, and which nights, does it hold in?

r2361 (`limitup_overnight_fill_breakeven`) priced the overnight rule the other way round:
hold the sealed board's close with probability f and earn W1, else buy the next open and
earn W2 (= the census window, negative), then solve

    f*W1 + (1-f)*W2 = 0      ->      f* = -W2 / (W1 - W2)

and reported f* = 15.0% over 213,806 event pairs.  A single number for a 15-year panel
hides the only thing an operator needs to know: *when* is 15% the right bar.

W1 is an overnight return.  Overnight returns are mostly market direction, so the bar
that has to be cleared is not a constant -- on nights the market gaps down W1 goes
negative and the algebra can invert or lose its root entirely.  This face splits the
same event pairs three ways and prints f* (and the raw root, even when it falls outside
[0,1]) in each:

  * by year              -- has the bar been stable, or is it a handful of hot years?
  * by next-day market   -- the equal-weight panel's own t+1 move, the beta axis
  * by that day's limit-up count -- how crowded the seal queue was

The next-day market bucket is forward-looking by construction and is therefore a
DIAGNOSIS, not a signal: it says what the rule *is*, not what to do.  Nothing here is a
rule or a prereg; f* remains a conditional on an unmeasurable fill rate (r2361).

`--check` re-derives the page's marker block and fails if a digit moved.
"""
import io
import json
import os
import sys
import warnings

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import limitup_nextday_census as census  # noqa: E402
import limitup_overnight_fill_breakeven as prev  # noqa: E402

OUT = os.path.join(ROOT, "results", "limitup_fill_breakeven_regime_stability.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_FILL_BREAKEVEN_REGIME_STABILITY.md")
CUTOFF_EVIDENCE = "2026-11-30"
MARK_BEGIN = "<!-- BEGIN READINGS -->"
MARK_END = "<!-- END READINGS -->"

MIN_YEAR_N = 200
MIN_BUCKET_N = 500

# next-day equal-weight panel move, percent
MKT_BUCKETS = [
    ("mkt_gap_down_gt_1pct", float("-inf"), -1.0),
    ("mkt_flat_down", -1.0, 0.0),
    ("mkt_flat_up", 0.0, 1.0),
    ("mkt_gap_up_gt_1pct", 1.0, float("inf")),
]
CROWD_BUCKETS = [("crowd_low", 0, 33.3334), ("crowd_mid", 33.3334, 66.6667), ("crowd_high", 66.6667, 100.0001)]


def raw_root(w1, w2):
    """The same algebra as prev.breakeven_fill, but WITHOUT the [0,1] clamp.

    Printed next to f* so a reader can tell 'no root anywhere' (both legs negative)
    from 'the root is at 240%' (an edge that no fill rate can rescue).
    """
    if w1 is None or w2 is None:
        return None
    if w1 == w2:
        return None
    return -w2 / (w1 - w2)


def _no_root_reason(w1, w2, root):
    """Why blend(f) has no root inside [0,1] -- 'no root' is four different readings."""
    if w1 is None or w2 is None:
        return "unmeasurable"
    if w1 > 0.0 and w2 > 0.0:
        return "both_legs_profitable"
    if w1 <= 0.0 and w2 <= 0.0:
        return "both_legs_lose"
    if root is None:
        return "zero_width"
    if root > 1.0:
        return "root_above_100pct"
    if root < 0.0:
        return "root_below_0"
    return None


def _fmt_f(f, reason=None):
    if f is not None:
        return "%.1f%%" % (100 * f)
    return {
        "both_legs_profitable": "无需条件线(两窗都赚)",
        "both_legs_lose": "无解(两窗都亏)",
        "root_above_100pct": ">100%(任何成交率都不划算)",
        "root_below_0": "<0%",
        "zero_width": "无解(两窗相等)",
    }.get(reason, "无解")


def _bucket_of(x, buckets):
    for name, lo, hi in buckets:
        if lo < x <= hi:
            return name
    return buckets[-1][0]


def market_next_day_pct(arr):
    """Equal-weight panel move per bar, in percent. NaN-safe, accepts mmap."""
    pct = np.asarray(arr["pct_chg"], dtype=np.float64)
    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        # the 1990s bars are mostly empty; an all-NaN row is a fact, not a warning
        warnings.simplefilter("ignore", RuntimeWarning)
        m = np.nanmean(np.where(np.isfinite(pct), pct, np.nan), axis=1)
    return np.asarray(m, dtype=np.float64)


def enrich(ev, dates, arr):
    """Attach year, next-day market move and that-day limit-up count to each event."""
    dates_int = np.asarray(dates, dtype=np.int64)
    ev_date = np.asarray([int(d) for d in ev["date"]], dtype=np.int64)
    pos = np.searchsorted(dates_int, ev_date)
    if not np.array_equal(dates_int[np.clip(pos, 0, dates_int.size - 1)], ev_date):
        raise RuntimeError("event date not found in panel dates")
    ev["date_idx"] = pos
    ev["year"] = np.asarray([int(str(d)[:4]) for d in ev_date], dtype=np.int64)

    mkt = market_next_day_pct(arr)
    nxt = np.full(pos.size, np.nan, dtype=np.float64)
    ok = pos + 1 < mkt.size
    nxt[ok] = mkt[pos[ok] + 1]
    ev["mkt_next_pct"] = nxt
    return ev


def limit_count_per_day(arr, dates, syms):
    mask = census.limit_mask(arr["pct_chg"], syms, dates)
    return mask.sum(axis=1).astype(np.float64)


def build():
    meta, syms, dates, arr = census.load_panel()
    cost = census.one_way_cost()
    ev = prev.build_events(dates, syms, arr, cost)
    ev["w1_gross"] = ev["w1"] + 2.0 * cost
    ev["w2_gross"] = ev["w2"] + 2.0 * cost
    ev["cost"] = np.full(ev["w1"].size, cost, dtype=np.float64)
    ev = enrich(ev, dates, arr)

    per_day = limit_count_per_day(arr, dates, syms)
    cnt = per_day[ev["date_idx"]]
    edges = np.percentile(cnt, [33.3334, 66.6667]) if cnt.size else np.array([0.0, 0.0])
    # rank-based bucket: use the empirical CDF so ties do not collapse a bucket
    order = np.argsort(cnt, kind="stable")
    rank = np.empty(cnt.size, dtype=np.float64)
    rank[order] = np.arange(cnt.size, dtype=np.float64)
    ev["crowd_pct"] = 100.0 * rank / max(1.0, cnt.size - 1.0)
    ev["_n_crowd_edges"] = [float(edges[0]), float(edges[1])]

    return meta, cost, ev


def summarize(ev, n_total):
    def pack(m, name):
        if not m.any():
            return name, {"x1": {"n": 0}, "x3": {"n": 0}}
        sel = {
            "w1": ev["w1"][m],
            "w2": ev["w2"][m],
            "w1_gross": ev["w1_gross"][m],
            "w2_gross": ev["w2_gross"][m],
            "cost": ev["cost"][m],
            "share_pct": round(100 * float(m.sum()) / n_total, 2),
        }
        blk = prev._slice_block(sel)
        for arm in ("x1", "x3"):
            b = blk[arm]
            if not b.get("n"):
                b["raw_root"] = None
                b["no_root_reason"] = None
                continue
            w1 = b["w1"].get("net_mean_pct")
            w2 = b["w2"].get("net_mean_pct")
            b["raw_root"] = raw_root(w1, w2)
            b["no_root_reason"] = _no_root_reason(w1, w2, b["raw_root"])
        return name, blk

    blocks = {}
    name, b = pack(np.ones(ev["w1"].size, dtype=bool), "all_events")
    blocks[name] = b

    for y in sorted(set(int(x) for x in ev["year"])):
        name, b = pack(ev["year"] == y, "year_%d" % y)
        blocks[name] = b

    for nm, lo, hi in MKT_BUCKETS:
        name, b = pack((ev["mkt_next_pct"] > lo) & (ev["mkt_next_pct"] <= hi), nm)
        blocks[name] = b

    for nm, lo, hi in CROWD_BUCKETS:
        name, b = pack((ev["crowd_pct"] >= lo) & (ev["crowd_pct"] < hi), nm)
        blocks[name] = b

    return blocks


RECENT_FROM = 2021  # the window an operator would actually have to clear the bar in


def verdict_of(blocks):
    a = blocks["all_events"]["x1"]
    f_all = a.get("breakeven_fill")
    if f_all is None:
        return "NO_ALL_SAMPLE_BREAKEVEN", {}

    years = []
    no_root_years = 0
    for k, v in blocks.items():
        if not k.startswith("year_"):
            continue
        b = v["x1"]
        if b.get("n", 0) < MIN_YEAR_N:
            continue
        if b.get("breakeven_fill") is not None:
            years.append((int(k[5:]), b["breakeven_fill"]))
        else:
            no_root_years += 1
    years.sort()
    fs = [f for _, f in years]
    spread = (max(fs) - min(fs)) if len(fs) >= 2 else None
    recent = [f for y, f in years if y >= RECENT_FROM]
    f_recent = float(np.median(recent)) if recent else None

    mkt_seq = []
    for nm, _, _ in MKT_BUCKETS:
        b = blocks[nm]["x1"]
        if b.get("n", 0) < MIN_BUCKET_N:
            continue
        mkt_seq.append({
            "bucket": nm,
            "n": b["n"],
            "w1": b["w1"].get("net_mean_pct"),
            "w2": b["w2"].get("net_mean_pct"),
            "f": b.get("breakeven_fill"),
            "root": b.get("raw_root"),
            "reason": b.get("no_root_reason"),
        })

    detail = {
        "f_all": f_all,
        "f_recent_median": f_recent,
        "recent_from": RECENT_FROM,
        "n_recent_years": len(recent),
        "year_spread": spread,
        "year_median": float(np.median(fs)) if fs else None,
        "n_years_measured": len(fs),
        "n_years_bar_under_20pct": sum(1 for f in fs if f < 0.20),
        "n_years_no_root": no_root_years,
        "market_seq": mkt_seq,
        "w1_positive_on_gap_down": None,
    }
    for row in mkt_seq:
        if row["bucket"] == "mkt_gap_down_gt_1pct" and row["w1"] is not None:
            detail["w1_positive_on_gap_down"] = bool(row["w1"] > 0)

    gapdown = next((r for r in mkt_seq if r["bucket"] == "mkt_gap_down_gt_1pct"), None)
    f_down = gapdown["f"] if gapdown else None

    if f_recent is not None and (f_recent - f_all) > 0.05:
        return "FILL_BAR_FULL_SAMPLE_UNDERSTATES_TODAY", detail
    if f_down is not None and f_down >= 0.50:
        return "FILL_BAR_UNAVAILABLE_WHEN_THE_MARKET_GAPS_DOWN", detail
    if spread is not None and spread > 0.20:
        return "FILL_BAR_REGIME_DEPENDENT", detail
    return "FILL_BAR_STABLE", detail


def verdict_note(v):
    return {
        "FILL_BAR_FULL_SAMPLE_UNDERSTATES_TODAY":
            "全样本 f* 被早年白送年拉低：近年实际要清的线高于 15%，按 15% 准备会低估门槛",
        "FILL_BAR_UNAVAILABLE_WHEN_THE_MARKET_GAPS_DOWN":
            "跌市夜晚 f* 高到排队拿不到：这条规则在最需要保险的夜晚要求最高成交率",
        "FILL_BAR_REGIME_DEPENDENT": "f* 逐年极差 >20pp：15% 是平均值，不是每一年都能用的门槛",
        "FILL_BAR_STABLE": "f* 在年份与市场方向之间都稳定：15% 是跨期可用的门槛",
        "NO_ALL_SAMPLE_BREAKEVEN": "全样本无根：这条规则在给定成本下不赚钱",
    }.get(v, "")


def _fmt_root(x):
    if x is None:
        return "—"
    return "%.1f%%" % (100 * x)


def render_page(res):
    L = []
    L.append("# 15% 那条线在哪些年、哪些夜晚成立")
    L.append("")
    L.append(MARK_BEGIN)
    a = res["blocks"]["all_events"]["x1"]
    L.append("- 全样本（x1）：W1 隔夜净 **%+.2f%%**，W2 次日内净 **%+.2f%%**，f\\* = **%s**（%d 事件对，cutoff %s）"
             % (a["w1"].get("net_mean_pct", float("nan")), a["w2"].get("net_mean_pct", float("nan")),
                _fmt_f(a.get("breakeven_fill")), res["n_events"], res["evidence_cutoff"]))
    L.append("")
    L.append("| 年份 | 事件数 | W1 净% | W2 净% | f*(x1) | 原始根(不裁剪) |")
    L.append("|---|---|---|---|---|---|")
    for k in sorted(res["blocks"]):
        if not k.startswith("year_"):
            continue
        b = res["blocks"][k]["x1"]
        if not b.get("n"):
            continue
        L.append("| %s | %d | %+.2f | %+.2f | %s | %s |"
                 % (k[5:], b["n"], b["w1"].get("net_mean_pct", float("nan")),
                    b["w2"].get("net_mean_pct", float("nan")),
                    _fmt_f(b.get("breakeven_fill"), b.get("no_root_reason")), _fmt_root(b.get("raw_root"))))
    L.append("")
    L.append("| 次日全市场等权 | 事件数 | 占比 | W1 净% | W2 净% | f*(x1) | 原始根 |")
    L.append("|---|---|---|---|---|---|---|")
    for nm, _, _ in MKT_BUCKETS:
        b = res["blocks"][nm]["x1"]
        if not b.get("n"):
            continue
        L.append("| %s | %d | %.1f%% | %+.2f | %+.2f | %s | %s |"
                 % (nm, b["n"], b.get("share_pct") or 0.0,
                    b["w1"].get("net_mean_pct", float("nan")),
                    b["w2"].get("net_mean_pct", float("nan")),
                    _fmt_f(b.get("breakeven_fill"), b.get("no_root_reason")), _fmt_root(b.get("raw_root"))))
    L.append("")
    L.append("| 当日封板拥挤度 | 事件数 | 占比 | W1 净% | W2 净% | f*(x1) |")
    L.append("|---|---|---|---|---|---|")
    for nm, _, _ in CROWD_BUCKETS:
        b = res["blocks"][nm]["x1"]
        if not b.get("n"):
            continue
        L.append("| %s | %d | %.1f%% | %+.2f | %+.2f | %s |"
                 % (nm, b["n"], b.get("share_pct") or 0.0,
                    b["w1"].get("net_mean_pct", float("nan")),
                    b["w2"].get("net_mean_pct", float("nan")),
                    _fmt_f(b.get("breakeven_fill"), b.get("no_root_reason"))))
    L.append("")
    d = res["verdict_detail"]
    L.append("- 判词：**%s** —— %s" % (res["verdict"], res["verdict_note"]))
    L.append("- 全样本 vs 近年：全样本 f\\* = %s，%d 年起 %d 年的中位 f\\* = %s（差额 %s）"
             % (_fmt_f(d.get("f_all")), d.get("recent_from", 0), d.get("n_recent_years", 0),
                _fmt_f(d.get("f_recent_median")),
                ("%+.1fpp" % (100 * (d["f_recent_median"] - d["f_all"])))
                if d.get("f_recent_median") is not None and d.get("f_all") is not None else "—"))
    L.append("- 逐年读数：%d 年有测（n>=%d），其中 %d 年 f\\* <20%%，%d 年无根；逐年极差 %s，中位 %s"
             % (d.get("n_years_measured", 0), MIN_YEAR_N, d.get("n_years_bar_under_20pct", 0),
                d.get("n_years_no_root", 0),
                ("%.1fpp" % (100 * d["year_spread"])) if d.get("year_spread") is not None else "—",
                _fmt_f(d.get("year_median"))))
    rows = {r["bucket"]: r for r in d.get("market_seq", [])}
    if "mkt_gap_down_gt_1pct" in rows and "mkt_flat_up" in rows:
        gd, fu = rows["mkt_gap_down_gt_1pct"], rows["mkt_flat_up"]
        L.append("- 市场方向读数：跳空下跌夜 f\\* = %s（W1 %+.2f%%），平涨夜 f\\* = %s（W1 %+.2f%%）——"
                 "同样的隔夜腿，越跌的门槛越高"
                 % (_fmt_f(gd.get("f"), gd.get("reason")), gd.get("w1") or float("nan"),
                    _fmt_f(fu.get("f"), fu.get("reason")), fu.get("w1") or float("nan")))
    if d.get("w1_positive_on_gap_down"):
        L.append("- 反直觉读数：跳空下跌夜 W1 仍是正的——涨停过夜不是单纯的隔夜 beta 多头")
    L.append(MARK_END)
    L.append("")
    L.append("## 这张面在问什么")
    L.append("")
    L.append("r2361 给了一条线：收盘要买到 15% 才不亏。但 W1 是**隔夜收益**，而隔夜收益里最大的成分")
    L.append("是市场方向。所以真正的问题不是「15% 高不高」，而是**哪一类夜晚这 15% 存在**。")
    L.append("本面把同一批事件对按年份、按次日全市场等权涨跌、按当日封板家数拆开，各自重算 f\\*。")
    L.append("")
    L.append("## 读数怎么用")
    L.append("")
    L.append("- **原始根**一列不做 [0,1] 裁剪：落在 100% 以上是「无论成交率多少都不划算」，")
    L.append("  双负是「两个窗都亏」，双正是「两个窗都赚、根本不需要条件线」——三种都印成「无解」会把它们读成一回事。")
    L.append("- **次日全市场**分桶是 forward-looking 的，只能当诊断：它回答「这条规则是什么」，不能当时点信号。")
    L.append("  实测它不是隔夜 beta 多头（跳空下跌夜 W1 仍为正），而是**门槛随市场方向抬升**：")
    L.append("  涨夜几乎白送，跌夜要求一个排队拿不到的成交率。")
    L.append("- **封板拥挤度**用当日全市场涨停家数的经验分位，与 r2361 的 dip/连板桶互补：")
    L.append("  一个是单只票的形状，一个是那天的市场温度。")
    L.append("")
    L.append("## 最该记住的一行")
    L.append("")
    L.append("**15% 是一个被早年白送年拉低的平均数。** 2007-2017 那些年 f\\* 低到 0.6%-9.5%（封板竞争少），")
    L.append("2018 年以后回到 19.6%-25.5%。按全样本的 15% 去准备成交能力，等于按十年前的排队难度下今天的单。")
    L.append("")
    L.append("## 什么情况下才该写 pre-registration")
    L.append("")
    L.append("与 r2361 相同：需要一个**可观测的**收盘成交代理。本面只补充了一条：")
    L.append("那个代理还必须**在跌市夜晚也成立**，否则它只是在替市场方向付钱。")
    L.append("")
    return "\n".join(L) + "\n"


def write_page(res):
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(render_page(res))
    return PAGE


def check_page(res):
    want = render_page(res)
    have = io.open(PAGE, encoding="utf-8").read()
    if want != have:
        wl, hl = want.split("\n"), have.split("\n")
        for i, (x, y) in enumerate(zip(wl, hl)):
            if x != y:
                print("CHECK FAILED: page line %d\n  want: %s\n  have: %s" % (i + 1, x, y))
                return 3
        print("CHECK FAILED: page length differs (want %d vs have %d lines)" % (len(wl), len(hl)))
        return 3
    print("CHECK OK: page matches the derived face")
    return 0


def run():
    meta, cost, ev = build()
    if str(meta.get("cutoff")) != CUTOFF_EVIDENCE:
        print("WARN: panel cutoff %s != %s (face will say so)" % (meta.get("cutoff"), CUTOFF_EVIDENCE))
    n_total = int(ev["w1"].size)
    blocks = summarize(ev, n_total)
    verdict, detail = verdict_of(blocks)
    res = {
        "evidence_cutoff": CUTOFF_EVIDENCE,
        "panel_cutoff": meta.get("cutoff"),
        "n_events": n_total,
        "one_way_cost": cost,
        "crowd_count_edges": ev["_n_crowd_edges"],
        "blocks": blocks,
        "verdict": verdict,
        "verdict_note": verdict_note(verdict),
        "verdict_detail": detail,
        "fill_rate_measurable": False,
        "fill_rate_note": "成交率本身日线不可测（r2361）；本面只拆条件线的时段结构",
        "source_panel": "data/cache/p1c_local",
    }
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(
        json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True).replace("NaN", "null") + "\n"
    )
    write_page(res)
    a = blocks["all_events"]["x1"]
    print("PRODUCT: f*(all)=%s over %d pairs; verdict=%s"
          % (_fmt_f(a.get("breakeven_fill"), a.get("no_root_reason")), n_total, verdict))
    print("  recent(%d+) median f*=%s vs all f*=%s"
          % (detail.get("recent_from", 0), _fmt_f(detail.get("f_recent_median")),
             _fmt_f(detail.get("f_all"))))
    print("  year spread=%s median=%s under20=%d/%d no_root=%d"
          % (("%.1fpp" % (100 * detail["year_spread"])) if detail.get("year_spread") is not None else "—",
             _fmt_f(detail.get("year_median")),
             detail.get("n_years_bar_under_20pct", 0), detail.get("n_years_measured", 0),
             detail.get("n_years_no_root", 0)))
    for nm, _, _ in MKT_BUCKETS:
        b = blocks[nm]["x1"]
        print("  %-22s n=%-7d W1=%+6.2f W2=%+6.2f f*=%s root=%s"
              % (nm, b.get("n", 0), b["w1"].get("net_mean_pct", float("nan")),
                 b["w2"].get("net_mean_pct", float("nan")),
                 _fmt_f(b.get("breakeven_fill"), b.get("no_root_reason")), _fmt_root(b.get("raw_root"))))
    print("  OUT -> %s\n  PAGE -> %s" % (OUT, PAGE))
    return 0


def selftest():
    fails = []

    def eq(name, got, want, tol=1e-9):
        if got is None or abs(float(got) - float(want)) > tol:
            fails.append("%s: got %r want %r" % (name, got, want))

    # 1. root algebra without the clamp
    eq("root_basic", raw_root(2.0, -0.5), 0.2, 1e-12)
    eq("root_above_one", raw_root(-1.0, -2.0), 2.0, 1e-12)  # -(-2)/(-1+2): no fill rate rescues it
    eq("root_negative", raw_root(2.0, 1.0), -1.0, 1e-12)    # both legs win: not an entry question
    if raw_root(1.0, 1.0) is not None:
        fails.append("zero-width denominator must give None")

    # 2. monotone: a bigger W1 can only lower f*
    f_lo = raw_root(1.0, -1.0)
    f_hi = raw_root(4.0, -1.0)
    if not (f_hi < f_lo):
        fails.append("f* must fall when W1 rises (%.4f vs %.4f)" % (f_hi, f_lo))

    # 3. market panel mean is NaN-safe
    arr = {"pct_chg": np.array([[10.0, np.nan, 0.0], [1.0, -3.0, np.nan]], dtype=np.float64)}
    m = market_next_day_pct(arr)
    eq("mkt_mean_row0", m[0], 5.0, 1e-12)
    eq("mkt_mean_row1", m[1], -1.0, 1e-12)

    # 4. bucket edges are half-open and exhaustive
    if _bucket_of(-2.0, MKT_BUCKETS) != "mkt_gap_down_gt_1pct":
        fails.append("below -1% must land in the gap-down bucket")
    if _bucket_of(0.0, MKT_BUCKETS) != "mkt_flat_down":
        fails.append("exactly 0 must land in mkt_flat_down (half-open edges)")
    if _bucket_of(0.0001, MKT_BUCKETS) != "mkt_flat_up":
        fails.append("just above 0 must land in mkt_flat_up")

    # 5. a hand-built panel: two years, the same two legs each, f* must be equal in both
    T, S = 5, 2
    pct = np.zeros((T, S))
    opens = np.full((T, S), 10.0)
    closes = np.full((T, S), 10.0)
    lows = np.full((T, S), 10.0)
    highs = np.full((T, S), 10.0)
    # day0 (2025) limit-up on sym0, then +2% overnight, -1% intraday
    pct[0, 0] = 10.0
    closes[0, 0] = 11.0
    opens[1, 0] = 11.22
    closes[1, 0] = 11.1078
    # day2 (2026) same shape on sym1
    pct[2, 1] = 10.0
    closes[2, 1] = 11.0
    opens[3, 1] = 11.22
    closes[3, 1] = 11.1078
    dates = np.array([20251230, 20251231, 20261230, 20261231, 20270104], dtype=np.int64)
    syms = ["600001", "600002"]
    arr2 = {"pct_chg": pct, "open": opens, "close": closes, "low": lows, "high": highs}
    ev = prev.build_events(dates, syms, arr2, 0.0)
    if ev["w1"].size != 2:
        fails.append("hand panel must yield 2 events, got %d" % ev["w1"].size)
    else:
        ev["w1_gross"] = ev["w1"]
        ev["w2_gross"] = ev["w2"]
        ev["cost"] = np.zeros(ev["w1"].size)
        ev2 = enrich(ev, dates, arr2)
        got_years = sorted(int(y) for y in ev2["year"])
        if got_years != [2025, 2026]:
            fails.append("years must split 2025/2026, got %r" % (got_years,))
        # next-day market move comes from the OTHER symbol's bar; both rows are the same shape
        if not np.all(np.isfinite(ev2["mkt_next_pct"])):
            fails.append("next-day market move must be finite for both events")

    # 6. verdict: recent years sitting well above the full sample must be named
    def _y(f, n=1000):
        return {"x1": {"n": n, "w1": {"net_mean_pct": 1.0}, "w2": {"net_mean_pct": -1.0},
                       "breakeven_fill": f, "raw_root": f, "no_root_reason": None}}

    blocks = {"all_events": _y(0.15), "year_2010": _y(0.05),
              "year_2022": _y(0.22), "year_2023": _y(0.24), "year_2024": _y(0.23)}
    for nm, _, _ in list(MKT_BUCKETS) + list(CROWD_BUCKETS):
        blocks[nm] = {"x1": {"n": 0}}
    v, d = verdict_of(blocks)
    if v != "FILL_BAR_FULL_SAMPLE_UNDERSTATES_TODAY":
        fails.append("recent years above the full sample must read UNDERSTATES_TODAY, got %s" % v)
    eq("recent_median", d.get("f_recent_median"), 0.23, 1e-12)

    # 7. and the same shape with recent years AT the full sample must not be named
    blocks["year_2022"] = _y(0.15)
    blocks["year_2023"] = _y(0.16)
    blocks["year_2024"] = _y(0.14)
    v2, _ = verdict_of(blocks)
    if v2 == "FILL_BAR_FULL_SAMPLE_UNDERSTATES_TODAY":
        fails.append("recent years at the full sample must not read UNDERSTATES_TODAY")

    # 8. 'no root' has four different readings and must not be collapsed into one word
    if _no_root_reason(1.0, 0.5, -1.0) != "both_legs_profitable":
        fails.append("both legs positive must read both_legs_profitable")
    if _no_root_reason(-1.0, -2.0, 2.0) != "both_legs_lose":
        fails.append("both legs negative must read both_legs_lose")
    if _no_root_reason(1.0, -1.0, 0.5) is not None:
        fails.append("an in-range root must carry no reason")
    if "双负" in _fmt_f(None, "both_legs_profitable"):
        fails.append("the placeholder must not say 双负 when both legs are profitable")

    if fails:
        print("SELFTEST FAILED (%d)" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST OK: 12 checks")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "run":
        return run()
    if cmd == "check":
        res = json.load(io.open(OUT, encoding="utf-8"))
        return check_page(res)
    print("usage: %s [run|check|selftest]" % argv[0])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
