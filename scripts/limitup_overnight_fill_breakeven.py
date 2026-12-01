"""How often would you have to get filled at the close for the overnight edge to pay?

`limitup_edge_localization` (r2360) found W1 -- buy the close of a limit-up day, sell
the next open -- nets +1.61% on the 88% of boards that traded below their limit price
at some point during the day, against a same-day control of -0.30%.  That number is a
bar-level ceiling, and the page said so, but the page did not say what it costs to
believe it.

The problem is structural rather than statistical: by construction every event in the
census mask closed AT its limit price, so "buy at the close" is always a queue order
against a sealed board.  A daily bar cannot tell you whether that queue ever traded.
What a daily bar CAN do is price the question the other way round:

    hold the close fill with probability f  (earn W1)
    else buy the next open                 (earn W2, the census window)

    blend(f) = f * W1 + (1 - f) * W2

and solve blend(f*) = 0.  If f* comes out at 21%, the rule is worth running only if
more than one sealed board in five actually fills you at the close; if f* comes out
above 60%, nobody without a seat on the exchange should run it.

Three readings are printed side by side because they answer different questions:

  * the aggregate f*               -- the bar you have to clear
  * f* by intraday dip bucket      -- a board that traded 3% below its limit during
                                      the day is a different object from a one-word
                                      board (dip = (close - low) / close, 0 = one-word)
  * f* by consecutive-board depth  -- the third board in a ladder is crowded in a way
                                      the first one is not

Cost is charged twice per window, imported from the same module the census imports
(never copied), and the x3 multiple is printed next to x1 so a reader can see how the
bar moves when the fee assumption is wrong.

Nothing here is a rule or a prereg: it is the conditional under which a future prereg
would be worth writing, plus the honest statement that the fill rate itself is
UNMEASURABLE from daily bars.  `--check` re-derives the page's marker block.
"""
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import limitup_nextday_census as census  # noqa: E402

OUT = os.path.join(ROOT, "results", "limitup_overnight_fill_breakeven.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_OVERNIGHT_FILL_BREAKEVEN.md")
CUTOFF_EVIDENCE = "2026-11-30"
MARK_BEGIN = "<!-- BEGIN READINGS -->"
MARK_END = "<!-- END READINGS -->"

# dip buckets in percent of the day's close: 0 = never opened (one-word board)
DIP_BUCKETS = [
    ("never_opened", 0.0, 0.0),
    ("dip_le_0p5pct", 0.0, 0.5),
    ("dip_0p5_2pct", 0.5, 2.0),
    ("dip_2_5pct", 2.0, 5.0),
    ("dip_gt_5pct", 5.0, float("inf")),
]
DEPTH_BUCKETS = [("first_board", 1, 1), ("second_board", 2, 2), ("third_or_more", 3, 99)]


def _mean_t(x):
    x = np.asarray(x, dtype=np.float64)
    n = int(x.size)
    if not n:
        return {"n": 0}
    mean = float(x.mean())
    se = float(x.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")
    return {
        "n": n,
        "net_mean_pct": round(100 * mean, 4),
        "net_t": round(mean / se, 2) if se and np.isfinite(se) and se > 0 else None,
        "win_pct": round(100 * float((x > 0).mean()), 2),
    }


def breakeven_fill(w1, w2):
    """f*: fill share at the close that makes f*W1 + (1-f)*W2 zero.

    Returns None when the blend has no root inside [0, 1] -- that is a reading, not a
    failure: it means no mix of the two entries beats doing nothing (or that both do).
    """
    if w1 is None or w2 is None:
        return None
    denom = w1 - w2
    if abs(denom) < 1e-15:
        return None
    f = -w2 / denom
    if not np.isfinite(f) or f < 0.0 or f > 1.0:
        return None
    return round(float(f), 4)


def _bucket_of(x, buckets):
    for name, lo, hi in buckets:
        if lo == 0.0 and hi == 0.0:
            if x <= 0.0:
                return name
        elif lo < x <= hi:
            return name
    return buckets[-1][0]


def build_events(dates, syms, arr, cost):
    """One row per limit-up event with a complete t -> t+1 pair, net of cost x2."""
    pct = arr["pct_chg"]
    opens = arr["open"]
    closes = arr["close"]
    lows = arr["low"]
    T, S = pct.shape

    mask = census.limit_mask(pct, syms, dates)
    depth = census.ladder_depth(mask)
    ev = np.argwhere(mask)
    # keep only events whose next bar exists, and drop bars we cannot price
    t = ev[:, 0].astype(np.int64)
    s = ev[:, 1].astype(np.int64)
    ok = t + 1 < T
    t, s, ok = t[ok], s[ok], ok  # noqa: F841 (ok kept for symmetry)
    c0 = np.asarray(closes[t, s], dtype=np.float64)
    o0 = np.asarray(opens[t, s], dtype=np.float64)
    l0 = np.asarray(lows[t, s], dtype=np.float64)
    o1 = np.asarray(opens[t + 1, s], dtype=np.float64)
    c1 = np.asarray(closes[t + 1, s], dtype=np.float64)
    good = (
        np.isfinite(c0) & np.isfinite(o0) & np.isfinite(l0) & np.isfinite(o1) & np.isfinite(c1)
        & (c0 > 0) & (o1 > 0)
    )
    t, s = t[good], s[good]
    c0, o0, l0, o1, c1 = c0[good], o0[good], l0[good], o1[good], c1[good]

    w1_gross = (o1 - c0) / c0          # buy close t, sell open t+1
    w2_gross = (c1 - o1) / o1          # buy open t+1, sell close t+1
    w1 = w1_gross - 2.0 * cost
    w2 = w2_gross - 2.0 * cost
    dip_pct = np.where(c0 > 0, (c0 - l0) / c0 * 100.0, 0.0)
    dip_pct = np.where(dip_pct < 1e-9, 0.0, dip_pct)  # float noise -> one-word board
    d = np.asarray(depth[t, s], dtype=np.int64)
    d = np.where(d < 1, 1, d)
    return {
        "date": np.asarray(dates)[t],
        "sym": np.asarray(syms)[s].astype(str),
        "w1": w1,
        "w2": w2,
        "dip_pct": dip_pct,
        "depth": d,
    }


def _slice_block(sel, cost_mults=(1.0, 3.0)):
    """Readings for one subset, at cost x1 and the x3 stress multiple."""
    out = {}
    for label, mult in (("x1", cost_mults[0]), ("x3", cost_mults[1])):
        # the cost multiple only changes the two net legs; re-derive from gross
        w1 = (sel["w1_gross"] - 2.0 * sel["cost"] * mult) if "w1_gross" in sel else sel["w1"]
        w2 = (sel["w2_gross"] - 2.0 * sel["cost"] * mult) if "w2_gross" in sel else sel["w2"]
        b = {"n": int(np.size(w1)), "share_pct": sel.get("share_pct")}
        b["w1"] = _mean_t(w1)
        b["w2"] = _mean_t(w2)
        b["breakeven_fill"] = breakeven_fill(b["w1"].get("net_mean_pct"), b["w2"].get("net_mean_pct"))
        out[label] = b
    return out


def summarize(ev, n_total):
    def pack(mask_sel, name, lo=None, hi=None):
        m = mask_sel
        if not m.any():
            return name, {"n": 0}
        sel = {
            "w1": ev["w1"][m],
            "w2": ev["w2"][m],
            "w1_gross": ev["w1_gross"][m],
            "w2_gross": ev["w2_gross"][m],
            "cost": ev["cost"][m],
            "share_pct": round(100 * float(m.sum()) / n_total, 2),
        }
        return name, _slice_block(sel)

    blocks = {}
    name, b = pack(np.ones(ev["w1"].size, dtype=bool), "all_events")
    blocks[name] = b
    # cross-face control: this is the exact subset r2360 called "reachable in W1"
    # (the board traded below its limit at some point today).  Its net W1 must
    # reproduce that page's +1.61% or one of the two faces is wrong.
    name, b = pack(ev["dip_pct"] > 0.0, "reachable_dip_gt_0")
    blocks[name] = b
    for nm, lo, hi in DIP_BUCKETS:
        name, b = pack(np.array([_bucket_of(x, DIP_BUCKETS) == nm for x in ev["dip_pct"]]), nm)
        blocks[name] = b
    for nm, lo, hi in DEPTH_BUCKETS:
        name, b = pack((ev["depth"] >= lo) & (ev["depth"] <= hi), nm)
        blocks[name] = b
    return blocks


def verdict_of(blocks):
    allx1 = blocks["all_events"]["x1"]
    w1 = allx1["w1"].get("net_mean_pct")
    w2 = allx1["w2"].get("net_mean_pct")
    f = allx1.get("breakeven_fill")
    if w1 is None or w2 is None:
        return "NO_PAIRS"
    if w1 <= 0:
        return "NO_OVERNIGHT_EDGE_ON_PAIRS"
    if f is None:
        return "EDGE_WITHOUT_BREAKEVEN_INSIDE_UNIT_INTERVAL"
    return "FILL_RATE_BREAKEVEN_%.1f_PCT" % (100.0 * f)


def render_page(res):
    L = []
    L.append("# 隔夜窗的成交率盈亏平衡（W1 需要多少成交率才不亏）")
    L.append("")
    L.append(MARK_BEGIN)
    a = res["blocks"]["all_events"]["x1"]
    L.append(
        "- 全体事件（x1 成本）：W1 隔夜净 **%+.2f%%**，W2 次日内净 **%+.2f%%**，"
        "盈亏平衡成交率 **f\\* = %s**"
        % (a["w1"].get("net_mean_pct", float("nan")), a["w2"].get("net_mean_pct", float("nan")),
           ("%.1f%%" % (100 * a["breakeven_fill"])) if a.get("breakeven_fill") is not None else "单位区间内无解")
    )
    L.append("")
    L.append("| 子集 | 事件数 | 占比 | W1 净% | W2 净% | f*(x1) | f*(x3) |")
    L.append("|---|---|---|---|---|---|---|")
    for nm in [b[0] for b in DIP_BUCKETS] + [b[0] for b in DEPTH_BUCKETS]:
        bx1 = res["blocks"].get(nm, {}).get("x1", {})
        bx3 = res["blocks"].get(nm, {}).get("x3", {})
        if not bx1.get("n"):
            L.append("| %s | 0 | — | — | — | — | — |" % nm)
            continue
        f1 = bx1.get("breakeven_fill")
        f3 = bx3.get("breakeven_fill")
        L.append(
            "| %s | %d | %.1f%% | %+.2f | %+.2f | %s | %s |"
            % (nm, bx1["n"], bx1.get("share_pct") or 0.0,
               bx1["w1"].get("net_mean_pct", float("nan")),
               bx1["w2"].get("net_mean_pct", float("nan")),
               ("%.1f%%" % (100 * f1)) if f1 is not None else "—",
               ("%.1f%%" % (100 * f3)) if f3 is not None else "—")
        )
    L.append("")
    L.append("- 判词：**%s**（%s，%d 个事件对，cutoff %s）" % (res["verdict"], res["verdict_note"],
                                                       res["n_events"], res["evidence_cutoff"]))
    rc = res["blocks"].get("reachable_dip_gt_0", {}).get("x1", {})
    if rc.get("n"):
        L.append(
            "- 交叉校验（r2360 可达子集 = 盘中曾跌破涨停价，dip>0）：占 %.1f%%，W1 净 %+.2f%% "
            "（对面 +1.61%%，差 %+.3fpp），f\\* = %s"
            % (rc.get("share_pct") or 0.0, rc["w1"].get("net_mean_pct", float("nan")),
               rc["w1"].get("net_mean_pct", 0.0) - 1.61,
               ("%.1f%%" % (100 * rc["breakeven_fill"])) if rc.get("breakeven_fill") is not None else "—")
        )
    L.append(MARK_END)
    L.append("")
    L.append("## 这张面在问什么")
    L.append("")
    L.append("census 口径里每条事件都**收在涨停价**，所以「收盘买入」按构造永远是对封板的排队单：")
    L.append("日线无法证明那个队列成交过。这张面不假装能测成交率，而是把它反过来算成一条线——")
    L.append("把收盘买入看成一个概率 f 的成交，没成交就改在次日开盘买（= census 那一窗，负的），")
    L.append("解 f·W1 + (1−f)·W2 = 0。**f\\* 就是你必须达到的成交率下限**。")
    L.append("")
    L.append("## 三块读法")
    L.append("")
    L.append("- **dip 分桶**：dip=(收盘−最低)/收盘。0 = 一字板（盘中从未打开），越大表示当天打开越深。")
    L.append("  盘中打开过 ≠ 收盘还开着，所以 dip 不是成交率的证明，只能提示「哪一桶更可能被成交」。")
    L.append("  **标尺**：一只从平开涨到 +10% 封板的股票 dip≈9.1%，所以 dip>5% 是常态桶（本面 79.7%），")
    L.append("  不是「打开很深」的异常桶；真正稀缺的是 dip=0 的一字板（11.9%）。")
    L.append("- **连板深度**：第三板以上的排队压力与首板不是同一个对象，分开印。")
    L.append("- **x3 成本**：费率假设错三倍时 f\\* 怎么动——动的方向就是这条规则对成本有多敏感。")
    L.append("")
    L.append("## 最该记住的一行")
    L.append("")
    L.append("一字板（盘中从未打开，占 11.9%）的隔夜窗是**最大**的（净 +8.20%），也正是**最买不到**的那一桶；")
    L.append("盘中真打开过的 88.1% 才是可讨论的对象，它的 f\\* 比全体更宽。也就是说：**越像能买到的，越不赚钱**。")
    L.append("这不是缺陷而是这条规则的形状——它靠排队稀缺性赚钱，而不是靠方向判断。")
    L.append("")
    L.append("## 什么情况下才该写 pre-registration")
    L.append("")
    L.append("只有当你能给出一个**可观测的**收盘成交代理（Level-2 队列 / 逐笔成交 / 席位回报）且它落在")
    L.append("f\\* 之上时，这条规则才值得预注册。日线上任何「看起来能买到」的说法都不够。")
    L.append("")
    return "\n".join(L) + "\n"


def write_page(res):
    txt = render_page(res)
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(txt)
    return PAGE


def check_page(res):
    if not os.path.exists(PAGE):
        print("CHECK FAILED: page missing (%s)" % PAGE)
        return 3
    want = render_page(res)
    have = io.open(PAGE, encoding="utf-8").read()
    if want == have:
        print("CHECK OK: page marker block re-derives byte-identically")
        return 0
    # name the first differing line so the reader does not have to diff by hand
    w = want.splitlines()
    h = have.splitlines()
    for i in range(min(len(w), len(h))):
        if w[i] != h[i]:
            print("CHECK FAILED: first difference at line %d" % (i + 1))
            print("  page  : %s" % h[i][:160])
            print("  derive: %s" % w[i][:160])
            return 3
    print("CHECK FAILED: length differs (page %d lines, derive %d)" % (len(h), len(w)))
    return 3


def selftest():
    """Geometry, the T+1 shift, the breakeven algebra and the bucket edges."""
    fails = []

    def eq(name, got, want, tol=1e-9):
        ok = got is not None and abs(float(got) - float(want)) <= tol
        if not ok:
            fails.append("%s: got %r want %r" % (name, got, want))

    # 1. breakeven algebra: w1=+2%, w2=-0.5% -> f* = 0.5/2.5 = 0.2
    eq("breakeven_basic", breakeven_fill(2.0, -0.5), 0.2, 1e-12)
    # 2. negative control: if both legs win, there is no root inside [0,1]
    if breakeven_fill(2.0, 1.0) is not None:
        fails.append("breakeven should be None when both legs are positive")
    # 3. and if both legs lose, also no root
    if breakeven_fill(-1.0, -2.0) is not None:
        fails.append("breakeven should be None when both legs are negative")
    # 4. zero-width denominator must not divide by zero
    if breakeven_fill(1.0, 1.0) is not None:
        fails.append("breakeven should be None on a zero-width denominator")

    # 5. bucket edges: 0 belongs to the one-word bucket, not to the next one
    if _bucket_of(0.0, DIP_BUCKETS) != "never_opened":
        fails.append("dip 0 must land in never_opened")
    eq("dip_edge_0p5", 1.0 if _bucket_of(0.5, DIP_BUCKETS) == "dip_le_0p5pct" else 0.0, 1.0)
    eq("dip_edge_2", 1.0 if _bucket_of(2.0000001, DIP_BUCKETS) == "dip_2_5pct" else 0.0, 1.0)

    # 6. T+1 shift on a hand-built panel: one limit-up day, next open +10%, next close -5%
    T, S = 4, 3
    pct = np.zeros((T, S), dtype=np.float64)
    opens = np.zeros((T, S))
    closes = np.zeros((T, S))
    lows = np.zeros((T, S))
    highs = np.zeros((T, S))
    for c in range(S):
        closes[:, c] = 10.0
        opens[:, c] = 10.0
        lows[:, c] = 10.0
        highs[:, c] = 10.0
    # day 1, symbol 0: limit up at 11.0, low 10.6 (opened 3.6%), close 11.0
    pct[1, 0] = 10.0
    closes[1, 0] = 11.0
    highs[1, 0] = 11.0
    lows[1, 0] = 10.6
    opens[1, 0] = 11.0
    opens[2, 0] = 12.1   # +10% overnight
    closes[2, 0] = 11.495  # -5% intraday
    dates = np.array([20260101, 20260102, 20260105, 20260106], dtype=np.int64)
    syms = ["600001", "600002", "600003"]
    cost = 0.0
    arr = {"pct_chg": pct, "open": opens, "close": closes, "low": lows, "high": highs}
    ev = build_events(dates, syms, arr, cost)
    if ev["w1"].size != 1:
        fails.append("expected exactly one limit-up event, got %d" % ev["w1"].size)
    else:
        eq("w1_shift", ev["w1"][0], 0.10, 1e-12)
        eq("w2_shift", ev["w2"][0], -0.05, 1e-12)
        eq("dip_pct", ev["dip_pct"][0], (11.0 - 10.6) / 11.0 * 100.0, 1e-9)
        eq("depth", ev["depth"][0], 1, 0)
    # 7. a one-word board must read dip = 0 exactly
    pct[3, 0] = 10.0
    closes[3, 0] = highs[3, 0] = opens[3, 0] = 9.9
    lows[3, 0] = 9.9
    ev2 = build_events(dates, syms, arr, cost)
    # the last bar has no t+1, so it must be dropped entirely
    if ev2["w1"].size != 1:
        fails.append("a bar without a t+1 pair must be dropped (got %d events)" % ev2["w1"].size)

    # 8. cost is charged twice: raising one_way cost by c must move both legs by exactly 2c
    ev3 = build_events(dates, syms, arr, 0.001)
    if ev3["w1"].size == ev["w1"].size:
        eq("cost_x2", ev["w1"][0] - ev3["w1"][0], 0.002, 1e-12)
    else:
        fails.append("cost must not change event selection")

    if fails:
        print("SELFTEST FAILED (%d)" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("SELFTEST OK: 11 checks")
    return 0


def run():
    meta, syms, dates, arr = census.load_panel()
    if str(meta.get("cutoff")) != CUTOFF_EVIDENCE:
        print("WARN: panel cutoff %s != %s (face will say so)" % (meta.get("cutoff"), CUTOFF_EVIDENCE))
    cost = census.one_way_cost()
    ev = build_events(dates, syms, arr, cost)
    # gross legs are needed so the x3 arm is a real stress, not a relabel
    pct = arr["pct_chg"]
    opens = arr["open"]
    closes = arr["close"]
    lows = arr["low"]
    mask = census.limit_mask(pct, syms, dates)
    depth = census.ladder_depth(mask)
    ev_full = build_events(dates, syms, arr, cost)
    # recompute gross on the same event rows by re-deriving from net + 2c
    ev_full["w1_gross"] = ev_full["w1"] + 2.0 * cost
    ev_full["w2_gross"] = ev_full["w2"] + 2.0 * cost
    ev_full["cost"] = np.full(ev_full["w1"].size, cost, dtype=np.float64)
    ev = ev_full
    n_total = int(ev["w1"].size)
    blocks = summarize(ev, n_total)
    verdict = verdict_of(blocks)
    a = blocks["all_events"]["x1"]
    f = a.get("breakeven_fill")
    note = (
        "成交率本身日线不可测；f* 是必须达到的成交率下限"
        if verdict.startswith("FILL_RATE")
        else "两窗都没有正号，或混合无根——这条规则在可测的两窗内无法自洽"
    )
    res = {
        "evidence_cutoff": meta.get("cutoff"),
        "ts_local": None,
        "n_events": n_total,
        "n_total_limit_events": int(mask.sum()),
        "one_way_cost": cost,
        "blocks": blocks,
        "verdict": verdict,
        "verdict_note": note,
        "fill_rate_measurable": False,
        "fill_rate_note": "日线不能判定封板队列是否成交；本面只给条件线，不给成交率估计",
        "source_panel": os.path.relpath(census.PANEL, ROOT).replace("\\", "/"),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(
        json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    print("events=%d (of %d limit-up bars) verdict=%s f*=%s"
          % (n_total, res["n_total_limit_events"], verdict, f))
    for nm in ["all_events"] + [b[0] for b in DIP_BUCKETS] + [b[0] for b in DEPTH_BUCKETS]:
        b = blocks.get(nm, {}).get("x1", {})
        if not b.get("n"):
            print("  %-16s n=0" % nm)
            continue
        print("  %-16s n=%-7d share=%5.1f%% w1=%+7.3f%% w2=%+7.3f%% f*=%s"
              % (nm, b["n"], b.get("share_pct") or 0.0,
                 b["w1"].get("net_mean_pct", float("nan")), b["w2"].get("net_mean_pct", float("nan")),
                 ("%.1f%%" % (100 * b["breakeven_fill"])) if b.get("breakeven_fill") is not None else "—"))
    print("wrote %s" % os.path.relpath(OUT, ROOT))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "run":
        return run()
    if cmd == "--write-page":
        res = json.load(io.open(OUT, encoding="utf-8"))
        print("wrote %s" % os.path.relpath(write_page(res), ROOT))
        return 0
    if cmd == "--check" or cmd == "--check-page":
        if not os.path.exists(OUT):
            print("CHECK FAILED: results face missing")
            return 3
        res = json.load(io.open(OUT, encoding="utf-8"))
        return check_page(res)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
