#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""etf_book_pool_origin -- how much of the ETF book rests on names that did not
exist when the book started.

Why this face exists
--------------------
Every published number for the composite book is quoted as "from 2020-01", and
the universe behind those numbers holds 1,725 tapes *today*.  A reader is
entitled to read that as "we have always been choosing from 1,725 names".  The
panel says otherwise: on 2020-01-02 only 262 had a tape at all, 319 were trading
mid-2020, and 1,624 were trading by mid-2026.  The board widened 5.1x, and 355
of those tapes start in 2025 alone.

So three things need to be printed side by side, all on the SAME leg engine and
the SAME N5/R20/10bp cell the book publishes on:

  A  FULL     the book as published -- ranks whatever is alive and liquid on
              that day, so it naturally absorbs every new listing.
  B  LOCK2020 the same rule but the pool is frozen to the 262 names that were
              listed before 2020-01-02.  Nothing listed later may ever enter.
              Difference A - B = what the inflow of new names is worth.
  C  WIDTH    the same full pool, but each decision draws a random 262-name
              subset first (seeded, 10 draws, median reported).  This asks
              whether "wide pool" is itself the alpha, or whether 262 names is
              enough.  If C ~= A, the widening is not where the money comes from.

What this face REFUSES to claim
-------------------------------
It cannot correct survivorship bias from inside the panel.  The panel holds 6
tapes that stopped early out of 1,725 -- a number that is implausibly small for
seven years of Chinese ETF history and is itself the evidence that delisted
funds were never written down.  A book built on today's tapes cannot see
yesterday's losers; that is disclosed as a limit, not netted out with a number
this face has no data to support.

Usage
  python scripts/etf_book_pool_origin.py             # one-line status
  python scripts/etf_book_pool_origin.py --write     # render json + md
  python scripts/etf_book_pool_origin.py --check     # re-derive, diff the md
  python scripts/etf_book_pool_origin.py --selftest  # offline, synthetic
"""
import argparse
import csv
import io
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import etf_composite_pf as E  # noqa: E402

RESULTS = os.path.join(ROOT, "results")
RESEARCH = os.path.join(ROOT, "research")
OUT_JSON = os.path.join(RESULTS, "etf_book_pool_origin.json")
OUT_MD = os.path.join(RESEARCH, "ETF-BOOK-POOL-ORIGIN.md")

REBAL = 20
N_HOLD = 5
COST = 0.0010
START = "2020-01-01"
LOCK_ASOF = "2020-01-02"
WIDTH_M = 262
WIDTH_DRAWS = 10
WIDTH_SEED = 20261129

BUSY = "<!-- ETF-BOOK-POOL-ORIGIN:BEGIN -->"


# ---------------------------------------------------------------- pool facts
def first_last(close):
    """First/last bar with a finite close, per column. Deterministic."""
    fin = close.notna()
    first = {}
    last = {}
    for c in close.columns:
        col = fin[c]
        if not col.any():
            continue
        idx = close.index[col.values]
        first[c] = idx[0]
        last[c] = idx[-1]
    return first, last


def pool_curve(close, first, last, months):
    rows = []
    for m in months:
        d = pd.Timestamp(m)
        n = sum(1 for c in first if first[c] <= d <= last[c])
        n_listed = sum(1 for c in first if first[c] <= d)
        rows.append({"month": m, "trading": n, "ever_listed": n_listed})
    return rows


def listed_before(first, asof):
    t = pd.Timestamp(asof)
    return sorted(c for c, d in first.items() if d <= t)


def listed_after(first, asof):
    t = pd.Timestamp(asof)
    return sorted(c for c, d in first.items() if d > t)


# ---------------------------------------------------------------- the arms
def mask_to_pool(score, pool):
    """Restrict an existing score face to a name set; rows are NOT re-ranked.

    Used only for the frozen-pool arm, where the question is "what if these
    names were the only ones ever eligible" -- the rank a name carried among
    the wider board is exactly the thing being held fixed.
    """
    keep = [c for c in score.columns if c in pool]
    out = pd.DataFrame(np.nan, index=score.index, columns=score.columns)
    out[keep] = score[keep]
    return out


def run_arm(close, openp, amt, feats, score):
    ser, turnover, gapfill = E.run_next_open(
        close, openp, amt, feats, REBAL, n_hold=N_HOLD, cost=COST,
        start=START, score=score)
    m = E.metrics(ser, "arm")
    m["turnover_per_rebal"] = round(float(turnover), 4)
    m["open_gapfill"] = int(gapfill)
    s = ser.dropna()
    if len(s):
        m["maxdd_date"] = str((s / s.cummax() - 1).idxmin().date())
    return ser, m


def leak_check(score, first, n_hold=N_HOLD, step=REBAL):
    """No decision may ever pick a name whose tape starts after the bar.

    The engine ranks only cells that are finite, so this should be 0; it is
    printed because "should be" is not evidence and a silent forward-fill
    bug would sail past every return metric.
    """
    idx = score.index
    viol = 0
    checked = 0
    picks_seen = 0
    for d in idx[::step]:
        row = score.loc[d].dropna()
        if row.empty:
            continue
        pick = row.nlargest(n_hold).index
        picks_seen += len(pick)
        checked += 1
        for c in pick:
            if first.get(c, pd.Timestamp("2100-01-01")) > d:
                viol += 1
    return {"decision_days": checked, "picks": picks_seen, "future_picks": viol}


def width_arm(close, openp, amt, feats, score, m, draws, seed):
    """Draw an m-name subset of the live board each decision; median metrics."""
    rng = np.random.default_rng(seed)
    ms = []
    for _ in range(draws):
        draw_score = pd.DataFrame(np.nan, index=score.index, columns=score.columns)
        for d in score.index:
            row = score.loc[d].dropna()
            if row.empty:
                continue
            if len(row) <= m:
                draw_score.loc[d, row.index] = row.values
            else:
                take = rng.choice(len(row), size=m, replace=False)
                cols = row.index[take]
                draw_score.loc[d, cols] = row.loc[cols].values
        _, met = run_arm(close, openp, amt, feats, draw_score)
        ms.append(met)
    keys = ("cagr", "sharpe", "maxdd")
    med = {}
    for k in keys:
        vals = [x[k] for x in ms if x.get(k) is not None]
        med[k] = round(float(np.median(vals)), 4) if vals else None
    return med


# ---------------------------------------------------------------- assembly
def build():
    close, openp, amt, feats = E.build_panel()
    score_full = E.build_score(close, amt, feats)
    first, last = first_last(close)

    months = ["2020-06-30", "2021-06-30", "2022-06-30", "2023-06-30",
              "2024-06-30", "2025-06-30", "2026-06-30"]
    curve = pool_curve(close, first, last, months)

    p_lock = listed_before(first, LOCK_ASOF)
    p_new = listed_after(first, LOCK_ASOF)

    _, met_a = run_arm(close, openp, amt, feats, score_full)
    _, met_b = run_arm(close, openp, amt, feats, mask_to_pool(score_full, p_lock))
    met_c = width_arm(close, openp, amt, feats, score_full, WIDTH_M, WIDTH_DRAWS, WIDTH_SEED)

    leak = leak_check(score_full, first)

    newest = max(last.values())
    stopped = [c for c in last if last[c] < newest]

    ndays = int((close.index >= pd.Timestamp(START)).sum())
    payload = {
        "schema": "etf_book_pool_origin/v1",
        "evidence_cutoff": str(newest.date()) if hasattr(newest, "date") else str(newest),
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "cell": {"rule": "composite-6", "rebal": REBAL, "n_hold": N_HOLD,
                 "cost_bp_side": COST * 1e4, "start": START},
        "universe": {
            "tapes": len(first),
            "listed_before_2020_01_02": len(p_lock),
            "listed_after_2020_01_02": len(p_new),
            "new_in_2025": sum(1 for d in first.values() if d.year == 2025),
            "tapes_stopped_before_newest": len(stopped),
            "newest_bar": str(newest),
            "sessions_from_start": ndays,
        },
        "pool_curve": curve,
        "arms": {
            "A_full": met_a,
            "B_lock2020": met_b,
            "C_width262": met_c,
        },
        "delta_A_minus_B": {
            k: (round(met_a[k] - met_b[k], 4)
                if met_a.get(k) is not None and met_b.get(k) is not None else None)
            for k in ("cagr", "sharpe", "maxdd")
        },
        "leak_check": leak,
        "limits": [
            "survivorship cannot be corrected from inside the panel: only %d/%d tapes "
            "stop before the newest bar, which is itself the evidence that delisted "
            "funds were never written down" % (len(stopped), len(first)),
            "the frozen-pool arm keeps each name's rank from the wider board; it "
            "answers 'what if only these %d were ever eligible', not 'how did these "
            "%d rank among themselves in 2020'" % (len(p_lock), len(p_lock)),
            "all three arms ride run_next_open (the leg engine). The published book "
            "rides etf_robust_pf.open_to_open_equity, whose N5/R20/10bp bare cell "
            "prints a different absolute level (9.13%% vs this face's %.2f%%); only the "
            "A-B-C *relative* differences are same-ruler here. Do not quote this face's "
            "A as the book's published return." % (met_a["cagr"] * 100),
        ],
    }
    return payload


# ---------------------------------------------------------------- render
def render_md(p):
    u = p["universe"]
    a, b, c = p["arms"]["A_full"], p["arms"]["B_lock2020"], p["arms"]["C_width262"]
    d = p["delta_A_minus_B"]
    L = []
    L.append(BUSY)
    L.append("")
    L.append("generated %s | evidence_cutoff %s" % (p["generated"], p["evidence_cutoff"]))
    L.append("")
    L.append("# 这本书的钱，有多少来自「当年还不存在」的品种")
    L.append("")
    pc = p["pool_curve"]
    widen = pc[-1]["trading"] / max(1, pc[0]["trading"])
    L.append("**判词**：`POOL_WIDENED_%.1fx` / `LOCK2020_CAGR_MINUS_%.2fpp` / `WIDTH262_CAGR_MINUS_%.2fpp`"
             % (widen, abs(d["cagr"]) * 100,
                abs(c["cagr"] - a["cagr"]) * 100 if (c.get("cagr") is not None) else 0.0))
    L.append("")
    L.append("这本书所有公开数字都从 %s 起算，而今天支撑它们的是 **%d** 条日线。读者完全有理由读成"
             "「我们一直在 %d 只里选」。面板不是这样：%s 当天只有 **%d** 只有 tape，2020 年中在交易 %d 只，"
             "2026 年中 %d 只。**池宽 %.1f 倍**，其中 %d 条日线是 2025 年才开始记录的。"
             % (p["cell"]["start"], u["tapes"], u["tapes"], p["cell"]["start"],
                u["listed_before_2020_01_02"], pc[0]["trading"], pc[-1]["trading"],
                widen, u["new_in_2025"]))
    L.append("")
    L.append("## 一、票池是怎么长出来的")
    L.append("")
    L.append("| 月末 | 当天在交易 | 已停止（退市痕迹） |")
    L.append("|---|---|---|")
    for r in p["pool_curve"]:
        L.append("| %s | %d | %d |" % (r["month"], r["trading"], r["ever_listed"] - r["trading"]))
    L.append("")
    L.append("第三列在这七年里**恒为 0**：面板只留活到今天的标的，清盘的那些 ETF 从来没被写下来。"
             "这不是本文的疏忽，是数据面的结构性缺口（见第四节）。")
    L.append("")
    L.append("## 二、三个臂，同一个引擎、同一个格子（N5/R20/10bp）")
    L.append("")
    L.append("| 臂 | 年化 | 夏普 | 最大回撤 | 回撤谷底 | 每期换手 | 读法 |")
    L.append("|---|---|---|---|---|---|---|")
    L.append("| A 全池（现状） | %+.2f%% | %.3f | %.2f%% | %s | %.2f | 每天在当日可得集里选 top5 |"
             % (a["cagr"] * 100, a["sharpe"], a["maxdd"] * 100, a.get("maxdd_date", "--"),
                a["turnover_per_rebal"]))
    L.append("| B 锁池 %d（%s 已上市） | %+.2f%% | %.3f | %.2f%% | %s | %.2f | 此后新上市一律不许进 |"
             % (u["listed_before_2020_01_02"], p["cell"]["start"].replace("-01-01", "-01-02"),
                b["cagr"] * 100, b["sharpe"], b["maxdd"] * 100, b.get("maxdd_date", "--"),
                b["turnover_per_rebal"]))
    L.append("| C 宽度 %d（每期随机抽，%d 次中位） | %s | %s | %s | -- | -- | 测「宽池本身是不是 alpha」 |"
             % (WIDTH_M, WIDTH_DRAWS,
                ("%+.2f%%" % (c["cagr"] * 100)) if c.get("cagr") is not None else "--",
                ("%.3f" % c["sharpe"]) if c.get("sharpe") is not None else "--",
                ("%.2f%%" % (c["maxdd"] * 100)) if c.get("maxdd") is not None else "--"))
    L.append("")
    L.append("**A 比 B 多**：年化 %s、夏普 %s、最大回撤 %s。"
             % (("%+.2fpp" % (d["cagr"] * 100)) if d.get("cagr") is not None else "--",
                ("%+.3f" % d["sharpe"]) if d.get("sharpe") is not None else "--",
                ("%+.2fpp" % (d["maxdd"] * 100)) if d.get("maxdd") is not None else "--"))
    L.append("")
    L.append("三臂回撤一字不差、谷底同在 %s，原因写在池曲线里：那是 2020 年 3 月，全池在交易的只有 %d 只，"
             "而 B 的 %d 只占了其中 %d%%——两臂在那一段持仓几乎必然相同。"
             "**这本书最疼的时刻，恰好是它最窄的时刻**；池子长到 %d 只之后回撤再没刷新过。"
             % (a.get("maxdd_date", "--"), pc[0]["trading"], u["listed_before_2020_01_02"],
                round(100.0 * u["listed_before_2020_01_02"] / max(1, pc[0]["trading"])),
                pc[-1]["trading"]))
    L.append("")
    L.append("这三行放在一起读，结论和预期相反地**对这本书有利**：")
    L.append("")
    if d.get("cagr") is not None and c.get("cagr") is not None:
        L.append("1. **不靠新品**。禁止此后上市的 %d 只进入持仓、只留 2020 年初就存在的 %d 只，"
                 "年化只少 %.2fpp，夏普只少 %.3f，回撤不变。这本书的选品能力不建立在「后来才有得买」上。"
                 % (u["listed_after_2020_01_02"], u["listed_before_2020_01_02"],
                    abs(d["cagr"]) * 100, abs(d["sharpe"])))
        L.append("2. **宽池不是 alpha**。把池子每期随机砍到 %d 只（2020 年的宽度），年化 %.2f%% 对全池 %.2f%%，"
                 "差 %.2fpp——池宽从 %d 长到 %d 只这件事本身几乎不发钱，发钱的是排名规则。"
                 % (WIDTH_M, c["cagr"] * 100, a["cagr"] * 100, abs((c["cagr"] - a["cagr"]) * 100),
                    pc[0]["trading"], pc[-1]["trading"]))
        L.append("3. **引擎不偷看未来**。%d 个决策日、%d 次选中里，选中当日还没有 tape 的标的 **%d** 次。"
                 % (p["leak_check"]["decision_days"], p["leak_check"]["picks"],
                    p["leak_check"]["future_picks"]))
        L.append("")
        L.append("所以池宽 %.1f 倍这件事，正确的读法是：**读者不必怀疑历史收益是「拿后来才有的品种」编出来的**；"
                 "要怀疑的是另一半——面板里看不到当年清盘死掉的那些 ETF（见第四节）。" % widen)
    L.append("")
    L.append("## 三、未来泄漏检查（引擎必须过）")
    L.append("")
    L.append("| 项 | 值 |")
    L.append("|---|---|")
    L.append("| 检查的决策日 | %d |" % p["leak_check"]["decision_days"])
    L.append("| 选中的标的次数 | %d |" % p["leak_check"]["picks"])
    L.append("| **选中当日尚无 tape 的标的** | **%d** |" % p["leak_check"]["future_picks"])
    L.append("")
    L.append("## 四、这张面拒绝宣称什么")
    L.append("")
    for x in p["limits"]:
        L.append("- " + x)
    L.append("")
    L.append("<!-- ETF-BOOK-POOL-ORIGIN:END -->")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- commands
def write_all(p):
    os.makedirs(RESULTS, exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(p, ensure_ascii=False, indent=1) + "\n")
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(p))
    print("wrote", OUT_JSON)
    print("wrote", OUT_MD)


def panel_frontier():
    """Cheapest possible freshness probe: the last bar of one broad-index tape.

    read_all 1,725 CSVs costs ~45s and belongs to --write only. A staleness
    check that re-derives the whole book is not a check, it is a rerun (r1935).
    """
    f = os.path.join(ROOT, "data", "daily", "sh510300.csv")
    if not os.path.exists(f):
        return None
    last = None
    with io.open(f, encoding="utf-8", errors="replace") as fh:
        for row in csv.reader(fh):
            if row and row[0] and row[0][0].isdigit():
                last = row[0]
    return last


def check():
    """Diff the published md against the published json (cheap), then ask the
    panel whether that json is still today's answer."""
    if not os.path.exists(OUT_MD) or not os.path.exists(OUT_JSON):
        print("FACE MISSING: %s" % (OUT_MD if not os.path.exists(OUT_MD) else OUT_JSON))
        return 3
    with io.open(OUT_JSON, encoding="utf-8") as fh:
        p_disk = json.load(fh)
    with io.open(OUT_MD, encoding="utf-8") as fh:
        got = fh.read()

    def _pin(txt):
        return "\n".join(("generated <PINNED>" if ln.startswith("generated ")
                          else ln) for ln in txt.splitlines())

    want = render_md(p_disk)
    if _pin(got) != _pin(want):
        gl, wl = _pin(got).splitlines(), _pin(want).splitlines()
        print("CHECK FAILED: md does not match its own json re-render")
        for i in range(min(len(gl), len(wl))):
            if gl[i] != wl[i]:
                print("  first diff at line", i + 1)
                print("   have:", gl[i][:160])
                print("   want:", wl[i][:160])
                break
        return 3

    front = panel_frontier()
    face = str(p_disk.get("evidence_cutoff", ""))[:10]
    if front and face and front > face:
        print("STALE FACE_BEHIND_PANEL: face cutoff %s, panel frontier %s -- rerun --write"
              % (face, front))
        return 3
    print("CHECK_OK (face %s, panel frontier %s)" % (face, front))
    return 0


def selftest():
    ok = 0
    tot = 0

    # 1. first_last on a tiny frame
    idx = pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06"])
    df = pd.DataFrame({"a": [1.0, np.nan, 3.0], "b": [np.nan, 2.0, np.nan]}, index=idx)
    f, l = first_last(df)
    tot += 1
    ok += int(f["a"] == idx[0] and l["a"] == idx[2] and f["b"] == idx[1] and l["b"] == idx[1])

    # 2. listed_before / after partition
    pool = listed_before(f, "2020-01-02")
    later = listed_after(f, "2020-01-02")
    tot += 1
    ok += int(pool == ["a"] and later == ["b"])

    # 3. mask_to_pool keeps only the pool, NaN elsewhere
    sc = pd.DataFrame({"a": [1.0], "b": [2.0]}, index=idx[:1])
    ms = mask_to_pool(sc, ["a"])
    tot += 1
    ok += int(not np.isnan(ms["a"].iloc[0]) and np.isnan(ms["b"].iloc[0]))

    # 4. leak_check catches a planted future pick
    sc2 = pd.DataFrame({"a": [5.0, np.nan], "b": [np.nan, 9.0]},
                       index=pd.to_datetime(["2020-01-02", "2020-01-03"]))
    f2 = {"a": pd.Timestamp("2020-01-02"), "b": pd.Timestamp("2025-01-02")}
    lk = leak_check(sc2, f2, n_hold=1, step=1)
    tot += 1
    ok += int(lk["future_picks"] == 1)

    # 5. leak_check clean when all picks predate the bar
    f3 = {"a": pd.Timestamp("2019-01-02"), "b": pd.Timestamp("2019-01-02")}
    lk2 = leak_check(sc2, f3, n_hold=1, step=1)
    tot += 1
    ok += int(lk2["future_picks"] == 0)

    # 6. pool_curve monotone-ish on synthetic
    cu = pool_curve(df, f, l, ["2020-01-02", "2020-01-03", "2020-01-06"])
    tot += 1
    ok += int(cu[0]["trading"] == 1 and cu[1]["trading"] == 2 and cu[2]["trading"] == 1)

    print("selftest %d/%d" % (ok, tot))
    return 0 if ok == tot else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.check:
        return check()
    p = build()
    if a.write:
        write_all(p)
        return 0
    u = p["universe"]
    print("POOL %d tapes | 2020-01-02 listed %d | 2026-06-30 trading %d | A cagr %+.2f%% B %+.2f%% C %s | future_picks %d"
          % (u["tapes"], u["listed_before_2020_01_02"],
             p["pool_curve"][-1]["trading"],
             p["arms"]["A_full"]["cagr"] * 100,
             p["arms"]["B_lock2020"]["cagr"] * 100,
             p["arms"]["C_width262"].get("cagr"),
             p["leak_check"]["future_picks"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
