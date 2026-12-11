#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Today's build capacity: what the book's CURRENT five names can carry.

WHY THIS FACE EXISTS
--------------------
The capacity faces so far (r2690/r2691/r2692/r2693, `etf_capacity_frontier`)
answer the question on the *history*: the p90 rebalance of N35_R20 needs
20,808,745 CNY to stay under 5% of each name's 20-day traded value.  But a
funder does not buy the history -- they buy today's five names at today's
40.2% risk weight.  The thin name sets the ceiling, and it is not the same
name as in the rebalance measure.

This face reads TWO published surfaces and nothing else:

  * `docs/live_book/LIVE-BOOK-<bar>.json` -> today's `order` rows (symbol,
    weight) and the priced_bar;
  * `data/daily/<sh|sz><symbol>.csv` -> each name's traded value.

It answers one question per percentage: **at what total capital does building
today's book once stay under pct of every held name's traded value?**

    w_i * AUM <= pct * ADV_i   for all i
    => AUM <= min_i ( pct * ADV_i / w_i )

TWO ADV CALIBERS, PRINTED SIDE BY SIDE
--------------------------------------
The mean day (20d ADV) is the happy path; the thin day (120d p10) is the one
that decides whether the order fills.  Both are printed for every held name
and both produce their own capacity ladder.  The verdict is read off the
**thin-day** ladder, because a build that only fits on an average day is not
a build that fits.

No threshold is added.  The historical rebalance cap is imported as a
constant *for comparison only* (it is a published number, not a ruler here).

CALIBER (stated, not hidden)
----------------------------
1. **One-shot build is not a rebalance.**  The rebalance cap divides the
   p90 *trade* by ADV; a build has no prior position to sell, so this number
   is structurally larger and must never be read as "the book can rebalance
   at this size".
2. **Cash does not trade.**  The 59.8% cash leg is not constrained by ADV and
   is excluded by construction (only w_i > 0 rows enter the min).
3. **No future bars.**  Every ADV window ends at `priced_bar`; rows after it
   are dropped before averaging.

Usage:
  python scripts/etf_book_today_capacity.py run        # derive + publish json & md
  python scripts/etf_book_today_capacity.py check      # cheap drift check
  python scripts/etf_book_today_capacity.py selftest   # offline arithmetic legs
"""

import argparse
import glob
import json
import os
import sys
import tempfile

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_DIR = os.path.join(ROOT, "docs", "live_book")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RESULT = os.path.join(ROOT, "results", "etf_book_today_capacity.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_TODAY_CAPACITY.md")

# published comparison only: r2691 corridor N35_R20 aum_5pct (p90 rebalance)
HIST_REBAL_CAP_5PCT = 20808745.0
HIST_REBAL_SOURCE = "results/etf_book_capital_corridor.json (N35_R20 aum_5pct)"

# verdict rungs on the thin-day ladder (5% participation)
CAP_THIN_FLOOR = 5000000.0
CAP_DEEP_FLOOR = 20000000.0

PCTS = (0.01, 0.02, 0.05, 0.10)
ADV_KEYS = ("adv20", "adv_p10")


# ---------------------------------------------------------------- inputs
def latest_live_book():
    """Newest LIVE-BOOK-*.json by evidence_cutoff (not by mtime)."""
    best = None
    for p in glob.glob(os.path.join(LIVE_DIR, "LIVE-BOOK-*.json")):
        if os.path.basename(p) == "latest.json":
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        cut = d.get("evidence_cutoff") or ""
        if best is None or cut > best[0]:
            best = (cut, p, d)
    return best  # None or (cut, path, dict)


def daily_path(symbol):
    for pre in ("sh", "sz"):
        p = os.path.join(DAILY_DIR, "%s%s.csv" % (pre, symbol))
        if os.path.exists(p):
            return p
    return None


def adv_stats(symbol, bar, short=20, long=60, tail=120):
    """Traded-value mean/p10 ending at `bar`; rows after bar are dropped."""
    p = daily_path(symbol)
    if p is None:
        return None
    df = pd.read_csv(p)
    if "date" not in df.columns or "amount" not in df.columns:
        return None
    df = df[df["date"] <= bar]
    if len(df) < short:
        return None
    amt = df["amount"].astype(float)
    try:
        rel = os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:  # temp dir on another drive inside selftest
        rel = p.replace("\\", "/")
    return {
        "path": rel,
        "last_bar": str(df["date"].iloc[-1]),
        "bars": int(len(df)),
        "adv20": float(amt.tail(short).mean()),
        "adv60": float(amt.tail(long).mean()) if len(amt) >= long else None,
        "adv_p10": float(amt.tail(tail).quantile(0.10)) if len(amt) >= tail else None,
    }


# ---------------------------------------------------------------- core
def capacity_for(rows, pct, adv_key="adv20"):
    """rows: [{'symbol','weight',adv20,adv_p10}] with weight>0, adv>0.

    Returns (aum_cap, binding_symbol) or (None, None) when no constrained row.
    """
    best_aum, best_sym = None, None
    for r in rows:
        w, adv = r.get("weight"), r.get(adv_key)
        if not w or w <= 0 or not adv or adv <= 0:
            continue
        aum = pct * adv / w
        if best_aum is None or aum < best_aum:
            best_aum, best_sym = aum, r["symbol"]
    return best_aum, best_sym


def verdict_for(cap_thin_5pct):
    if cap_thin_5pct is None:
        return "NO_HELD_NAME"
    if cap_thin_5pct < CAP_THIN_FLOOR:
        return "TODAY_BUILD_IS_THIN"
    if cap_thin_5pct >= CAP_DEEP_FLOOR:
        return "TODAY_BUILD_IS_DEEP"
    return "TODAY_BUILD_IS_MODERATE"


def build(live_path, live):
    priced_bar = live.get("priced_bar") or live.get("evidence_cutoff")
    order = live.get("order") or []
    holdings, missing = [], []
    for r in order:
        sym = str(r.get("symbol"))
        w = float(r.get("weight") or 0.0)
        st = adv_stats(sym, priced_bar)
        if st is None:
            missing.append(sym)
            holdings.append({"symbol": sym, "weight": w, "adv20": None})
            continue
        holdings.append({
            "symbol": sym,
            "class": r.get("class"),
            "weight": w,
            "price": r.get("price"),
            "adv20": st["adv20"],
            "adv60": st["adv60"],
            "adv_p10": st["adv_p10"],
            "last_bar": st["last_bar"],
            "path": st["path"],
        })

    rows = [{"symbol": h["symbol"], "weight": h["weight"],
             "adv20": h.get("adv20"), "adv_p10": h.get("adv_p10")}
            for h in holdings]
    caps = {}
    for key in ADV_KEYS:
        caps[key] = {}
        for pct in PCTS:
            aum, sym = capacity_for(rows, pct, adv_key=key)
            caps[key]["pct_%g" % (pct * 100)] = {
                "aum_cny": None if aum is None else round(aum, 0),
                "binding": sym,
            }
    thin5 = caps["adv_p10"]["pct_5"]["aum_cny"]
    mean5 = caps["adv20"]["pct_5"]["aum_cny"]
    v = verdict_for(thin5)

    for h in holdings:
        if h.get("adv20"):
            h["adv_share_at_1m_pct"] = round(h["weight"] * 1e6 / h["adv20"] * 100.0, 4)

    out = {
        "schema": "etf-book-today-capacity/v1",
        "evidence_cutoff": priced_bar,
        "source_face": {
            "path": os.path.relpath(live_path, ROOT).replace("\\", "/"),
            "priced_bar": priced_bar,
            "generated_for_date": live.get("generated_for_date"),
        },
        "book": {
            "capital_cny": live.get("capital_cny"),
            "book_amount_cny": live.get("book_amount_cny"),
            "cash_weight": live.get("cash_weight"),
            "n_hold": len(order),
        },
        "holdings": holdings,
        "capacity": caps,
        "history": {"rebalance_cap_5pct": HIST_REBAL_CAP_5PCT,
                    "source": HIST_REBAL_SOURCE,
                    "note": "rebalance caliber (p90 trade / ADV); build caliber is larger by construction and the two are not interchangeable"},
        "mean_vs_thin_5pct": None if (mean5 is None or thin5 is None) else round(thick_ratio(mean5, thin5), 3),
        "missing": missing,
        "verdict": v,
        "verdict_basis": "thin-day (120d p10) ladder at 5% participation",
        "unverified": [
            "one-shot build, not a rebalance: this number cannot be quoted as a rebalance cap",
            "ADV is a mean/p10 of daily traded value over the trailing window, not an intraday depth model",
            "the cash leg is excluded by construction (it does not trade ETF volume)",
        ],
    }
    return out


def thick_ratio(mean5, thin5):
    return mean5 / thin5 if thin5 else 0.0


# ---------------------------------------------------------------- faces
def zh_page(o):
    L = []
    L.append("# 今天这五只票能装多少钱")
    L.append("")
    L.append("> 生成：%s ｜ 证据截至：%s ｜ 判词：`%s`（薄日口径）" %
             (o.get("generated") or "—", o["evidence_cutoff"], o["verdict"]))
    L.append("")
    thin5 = (o["capacity"].get("adv_p10") or {}).get("pct_5") or {}
    mean5 = (o["capacity"].get("adv20") or {}).get("pct_5") or {}
    L.append("## 一句话")
    L.append("")
    if thin5.get("aum_cny") is None:
        L.append("今天没有可估的持仓，容量不可算。")
    else:
        w0 = 100 * (o["holdings"][0]["weight"] if o["holdings"] else 0)
        L.append("按今天的五名持仓（每名 %.2f%% 权重）：**薄日**（120 日成交额 p10）在 5%% 参与率下"
                 "最多装 **%s 元**，约束名 **%s**；**均值日**（20 日均额）同口径是 **%s 元**"
                 "（均值/薄日 = %.2f 倍，说明这个约束名自己的日成交额波动就有这么大）。"
                 "1%% 参与率的薄日容量是 **%s 元**。历史调仓口径（r2691 N35_R20，p90 换手）是 %s 元——"
                 "那是另一个口径（含卖出腿），只作对照、不能互相引用。" %
                 (w0, f"{thin5['aum_cny']:,.0f}", thin5.get("binding") or "—",
                  f"{(mean5.get('aum_cny') or 0):,.0f}", o.get("mean_vs_thin_5pct") or 0,
                  f"{((o['capacity'].get('adv_p10') or {}).get('pct_1') or {}).get('aum_cny') or 0:,.0f}",
                  f"{HIST_REBAL_CAP_5PCT:,.0f}"))
    L.append("")
    L.append("## 今天的持仓与流动性")
    L.append("")
    L.append("| 代码 | 权重 | 20日均额(元) | 60日均额(元) | 120日 p10(元) | 100万时占该名20日均额 |")
    L.append("|---|---|---|---|---|---|")
    for h in o["holdings"]:
        L.append("| %s | %.4f%% | %s | %s | %s | %s |" % (
            h["symbol"], 100 * h["weight"],
            "—" if h.get("adv20") is None else f"{h['adv20']:,.0f}",
            "—" if h.get("adv60") is None else f"{h['adv60']:,.0f}",
            "—" if h.get("adv_p10") is None else f"{h['adv_p10']:,.0f}",
            "—" if h.get("adv_share_at_1m_pct") is None else f"{h['adv_share_at_1m_pct']:.3f}%",
        ))
    L.append("")
    L.append("## 容量阶梯（一次性建仓，两把尺子）")
    L.append("")
    L.append("| 参与率 | 均值日容量(元) | 均值日约束名 | 薄日容量(元) | 薄日约束名 |")
    L.append("|---|---|---|---|---|")
    for k in ("pct_1", "pct_2", "pct_5", "pct_10"):
        m = o["capacity"]["adv20"][k]
        t = o["capacity"]["adv_p10"][k]
        L.append("| %s%% | %s | %s | %s | %s |" % (
            k.split("_")[1],
            "—" if m["aum_cny"] is None else f"{m['aum_cny']:,.0f}", m["binding"] or "—",
            "—" if t["aum_cny"] is None else f"{t['aum_cny']:,.0f}", t["binding"] or "—"))
    L.append("")
    L.append("## 判词刻度（薄日、5% 参与率）")
    L.append("")
    L.append("- < %s 元：`TODAY_BUILD_IS_THIN`" % f"{CAP_THIN_FLOOR:,.0f}")
    L.append("- %s 元 ～ %s 元：`TODAY_BUILD_IS_MODERATE`" %
             (f"{CAP_THIN_FLOOR:,.0f}", f"{CAP_DEEP_FLOOR:,.0f}"))
    L.append("- ≥ %s 元：`TODAY_BUILD_IS_DEEP`" % f"{CAP_DEEP_FLOOR:,.0f}")
    L.append("")
    L.append("## 与历史调仓容量的关系（只对照，不混用）")
    L.append("")
    L.append("- 历史调仓容量（5%% 参与率，p90 换手）：**%s 元**（%s）" %
             (f"{HIST_REBAL_CAP_5PCT:,.0f}", HIST_REBAL_SOURCE))
    L.append("- 两个口径的差别是「有没有旧仓要卖」：调仓含卖出腿，建仓不含。")
    L.append("")
    L.append("## 本面不做什么")
    L.append("")
    for u in o["unverified"]:
        L.append("- %s" % u)
    L.append("")
    return "\n".join(L) + "\n"


def run():
    best = latest_live_book()
    if best is None:
        print("no LIVE-BOOK-*.json under docs/live_book", flush=True)
        return 2
    cut, path, live = best
    o = build(path, live)
    o["generated"] = pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S+08:00")
    with open(RESULT, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    with open(RESEARCH, "w", encoding="utf-8") as f:
        f.write(zh_page(o))
    print("verdict", o["verdict"], "cut", cut,
          "thin5", o["capacity"]["adv_p10"]["pct_5"]["aum_cny"],
          "mean5", o["capacity"]["adv20"]["pct_5"]["aum_cny"], flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(RESEARCH, ROOT), flush=True)
    return 0


def check():
    """Compare this face's stamp with its inputs; STALE is self-healing, not a defect.

    r2766: the stale arm used to return 0 while printing STALE.  The chain only pays a
    declared refresh when the probe exits non-zero (`s6_chain_bmc.run_leg`), so the face
    sat two bars behind the live ticket and no chain run ever healed it -- the r1850
    contract needs the word AND the exit code.
    """
    if not os.path.exists(RESULT):
        print("MISSING_FACE")
        return 1
    o = json.load(open(RESULT, encoding="utf-8"))
    best = latest_live_book()
    if best is None:
        print("CHECK FAILED: no live book")
        return 1
    cut, path, live = best
    want = live.get("priced_bar") or live.get("evidence_cutoff")
    if o.get("evidence_cutoff") != want:
        print("STALE: live book priced_bar %s, face saw %s "
              "(the chain pays the refresh on this word)" % (want, o.get("evidence_cutoff")))
        return 2
    if len(o.get("holdings") or []) != len(live.get("order") or []):
        print("CHECK FAILED: holdings count drifted")
        return 1
    if o.get("missing"):
        print("CHECK OK (missing names: %s)" % ",".join(o["missing"]))
        return 0
    print("CHECK OK")
    return 0


# ---------------------------------------------------------------- selftest
def _synth_daily(tmp, sym, pre, rows):
    p = os.path.join(tmp, "%s%s.csv" % (pre, sym))
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume", "amount"])
    df.to_csv(p, index=False)
    return p


def selftest():
    ok, fail = 0, 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL", name, flush=True)

    global DAILY_DIR
    real_daily = DAILY_DIR

    # L1 the min picks the thinnest name
    rows = [{"symbol": "A", "weight": 0.1, "adv20": 1e8},
            {"symbol": "B", "weight": 0.1, "adv20": 2e7}]
    aum, sym = capacity_for(rows, 0.05)
    leg("L1 min picks thinnest", sym == "B" and abs(aum - 0.05 * 2e7 / 0.1) < 1e-6)

    # L2 linear in pct
    a1, _ = capacity_for(rows, 0.01)
    a2, _ = capacity_for(rows, 0.05)
    leg("L2 linear in pct", abs(a2 / a1 - 5.0) < 1e-9)

    # L3 zero-weight rows do not constrain
    rows2 = rows + [{"symbol": "C", "weight": 0.0, "adv20": 1.0}]
    a3, s3 = capacity_for(rows2, 0.05)
    leg("L3 cash does not constrain", abs(a3 - aum) < 1e-6 and s3 == "B")

    # L4 missing adv rows skipped, not zeroed
    rows3 = rows + [{"symbol": "D", "weight": 0.2, "adv20": None}]
    a4, s4 = capacity_for(rows3, 0.05)
    leg("L4 missing adv skipped", abs(a4 - aum) < 1e-6)

    # L5 heavier weight scales capacity down
    rows4 = [{"symbol": "A", "weight": 0.2, "adv20": 1e8},
             {"symbol": "B", "weight": 0.40, "adv20": 2e7}]
    a5, s5 = capacity_for(rows4, 0.05)
    leg("L5 heavier weight tightens", s5 == "B" and abs(a5 - 0.05 * 2e7 / 0.4) < 1e-6)

    # L6 no constrained rows -> None
    a6, s6 = capacity_for([{"symbol": "A", "weight": 0.0, "adv20": 1e8}], 0.05)
    leg("L6 no held name", a6 is None and s6 is None)

    # L7 the thin key is read from its own column, not from adv20
    rows7 = [{"symbol": "A", "weight": 0.1, "adv20": 1e8, "adv_p10": 3e7},
             {"symbol": "B", "weight": 0.1, "adv20": 2e7, "adv_p10": 1e7}]
    athin, sthin = capacity_for(rows7, 0.05, adv_key="adv_p10")
    amean, smean = capacity_for(rows7, 0.05, adv_key="adv20")
    leg("L7 thin column used", sthin == "B" and abs(athin - 0.05 * 1e7 / 0.1) < 1e-6
        and smean == "B" and abs(amean - 0.05 * 2e7 / 0.1) < 1e-6)

    # L8 verdict rungs (thin 5%)
    leg("L8 verdict thin", verdict_for(0.4 * CAP_THIN_FLOOR) == "TODAY_BUILD_IS_THIN")
    leg("L8 verdict moderate", verdict_for(CAP_THIN_FLOOR) == "TODAY_BUILD_IS_MODERATE")
    leg("L8 verdict deep", verdict_for(CAP_DEEP_FLOOR) == "TODAY_BUILD_IS_DEEP")
    leg("L8 verdict none", verdict_for(None) == "NO_HELD_NAME")

    # L9 future bars dropped (adv reads <= bar only)
    with tempfile.TemporaryDirectory() as tmp:
        rows5 = [["2026-01-0%d" % i, 1, 1, 1, 1, 10, 100.0 * i] for i in range(1, 10)]
        rows5.append(["2026-02-01", 1, 1, 1, 1, 10, 9.99e9])  # future fat bar
        _synth_daily(tmp, "999001", "sh", rows5)
        DAILY_DIR = tmp
        st = adv_stats("999001", "2026-01-31", short=5, long=8, tail=8)
        leg("L9 future bars dropped", st is not None and abs(st["adv20"] - 700.0) < 1e-9)

        # L10 p10 of a ramping 200..900 series is 270
        leg("L10 p10 arithmetic", abs(st["adv_p10"] - 270.0) < 1e-9)

        # L11 prefix detection
        leg("L11 sh path found", st["path"].endswith("sh999001.csv"))

        # L12 too few bars -> None (honest missing, not zero)
        st2 = adv_stats("999001", "2026-01-02", short=5, long=8, tail=8)
        leg("L12 too few bars", st2 is None)

    DAILY_DIR = real_daily

    # L13 md page renders and carries the verdict word
    o = {
        "generated": "x", "evidence_cutoff": "2026-12-09", "verdict": "TODAY_BUILD_IS_MODERATE",
        "holdings": [{"symbol": "A", "weight": 0.08, "adv20": 1e8, "adv60": 1e8,
                      "adv_p10": 9e7, "adv_share_at_1m_pct": 0.08}],
        "capacity": {
            "adv20": {"pct_1": {"aum_cny": 1.2e7, "binding": "A"},
                      "pct_2": {"aum_cny": 2.4e7, "binding": "A"},
                      "pct_5": {"aum_cny": 6.0e7, "binding": "A"},
                      "pct_10": {"aum_cny": 1.2e8, "binding": "A"}},
            "adv_p10": {"pct_1": {"aum_cny": 1.0e7, "binding": "A"},
                        "pct_2": {"aum_cny": 2.0e7, "binding": "A"},
                        "pct_5": {"aum_cny": 5.0e7, "binding": "A"},
                        "pct_10": {"aum_cny": 1.0e8, "binding": "A"}},
        },
        "mean_vs_thin_5pct": 1.2,
        "unverified": ["x"],
    }
    page = zh_page(o)
    leg("L13 page renders", "TODAY_BUILD_IS_MODERATE" in page and "容量阶梯" in page)

    print("selftest %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
