#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Publish the production book's daily curve, and re-derive its headline from it.

Why this file exists
--------------------
The bond-free book (`nobond_vt08`) is the only structure in this repo that is
priced as money. Its headline -- 11.48% CAGR, 10.5% vol, Sharpe 1.131, MDD
-10.21% -- has been quoted on the CEO page and on the capital-marginal decision
face for months, and it has never been re-derived by a second implementation.
The `R5_independent_audit` block cannot do it, and here is the mechanical
reason: **no face publishes the curve those numbers summarise**. Two hundred
`etf_book_*.py` files publish statistics; not one publishes the series they
were computed from. When the only record of a claim is the claim itself, "was
it recomputed?" has no answer that a file can carry.

So this face does the smallest thing that opens that door:

  1. it runs the engine once per caliber (lag 0 as published, lag 1 as the
     book's own spec docstring promises) and **publishes both curves**;
  2. it re-derives every published headline number from the curve with its own
     arithmetic -- no `stats2` import, no engine stats -- and prints the gap;
  3. where its own definition deliberately differs (calendar-year return with
     the carry-in from the prior year-end, which `stats2` drops), it prints
     both numbers and says so instead of quietly overwriting one.

What it cannot see
------------------
The curve is the engine's. If the engine's selection or sizing is wrong, this
face reproduces the same wrong curve and the stats will agree. That limit is
stated on the page and in the json; the point of the artifact is that the next
auditor no longer starts from zero.

Shapes
------
  python scripts/etf_book_curve_publish.py run        (default: rebuild + publish)
  python scripts/etf_book_curve_publish.py --check    (re-derive stats from the
                                                       published curve only, no
                                                       engine, no panel)
  python scripts/etf_book_curve_publish.py selftest   (offline behaviour legs)

`--check` asks the published curve, not the engine: curve identical to disk but
arithmetic differs -> CHECK FAILED (a defect); curve on disk differs from what
this run produced -> STALE, the word the chain's run_leg pays to rewrite.

Exit codes (a reader should not have to guess which of these was a crash)
-------------------------------------------------------------------------
  run       0 = every published field reproduced; 3 = at least one published
            field disagrees with the curve's own recompute. 3 is a FLAGGED
            CONDITION, not a crash: as of r2426 it is `worst_year` (+1.13% on
            the face vs +1.59% carry-in, a declared denominator difference), and
            the proof is in this file's `comparison` block.
  --check   0 = curve on disk re-derives to the published stats; 3 = it does not
            (or the comparison verdicts moved because an input moved).
  selftest  0 = all behaviour legs pass; 1 = one failed.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

FACE = os.path.join(ROOT, "results", "etf_book_nobond_vt08_curve.json")
PAGE = os.path.join(ROOT, "research", "ETF-BOOK-CURVE-PUBLISHED.md")
PUBLISHED = os.path.join(ROOT, "results", "etf_nobond_vt.json")
ARM = "nobond_vt08"
VOL_TARGET = 0.08
REBAL, NHOLD, COST = 20, 5, 0.0010
TRADING_DAYS = 252


# ---------------------------------------------------------------- statistics
def _levels_returns(levels):
    out = []
    for a, b in zip(levels, levels[1:]):
        if a:
            out.append(b / a - 1.0)
    return out


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


def _maxdd(levels):
    peak, worst = levels[0], 0.0
    for v in levels:
        peak = max(peak, v)
        if peak:
            worst = min(worst, v / peak - 1.0)
    return worst


def year_table(dates, levels, carry_in=True):
    """Calendar-year returns.

    `carry_in=True` uses the last level of the previous year as the base, so the
    year's return includes the first bar's move from the prior close. `stats2`
    uses the year's own first bar as base and drops that move; on a curve whose
    first bar of January is already up, the two differ by exactly that move.
    """
    by_year = {}
    for d, v in zip(dates, levels):
        by_year.setdefault(d[:4], []).append(v)
    out, prev_close = {}, None
    for y in sorted(by_year):
        vals = by_year[y]
        base = prev_close if (carry_in and prev_close) else vals[0]
        out[y] = vals[-1] / base - 1.0
        prev_close = vals[-1]
    return out


def my_stats(dates, levels):
    """Everything the published block claims, computed here and not imported."""
    n = len(levels)
    days = None
    if n >= 2:
        import datetime as _dt
        a = _dt.date.fromisoformat(dates[0])
        b = _dt.date.fromisoformat(dates[-1])
        days = (b - a).days
    years = (days / 365.25) if days else 0.0
    growth = levels[-1] / levels[0] if levels and levels[0] else 0.0
    cagr = (growth ** (1.0 / years) - 1.0) if years > 0 and growth > 0 else 0.0
    r = _levels_returns(levels)
    vol = _stdev(r) * (TRADING_DAYS ** 0.5)
    sharpe = (_mean(r) * TRADING_DAYS / vol) if vol > 0 else 0.0
    years_tbl = year_table(dates, levels, carry_in=True)
    # month-end table
    by_month = {}
    for d, v in zip(dates, levels):
        by_month[d[:7]] = v
    keys = sorted(by_month)
    mret = [by_month[k2] / by_month[k1] - 1.0 for k1, k2 in zip(keys, keys[1:])]
    return {
        "n_bars": n,
        "years": round(years, 2),
        "start_level": round(levels[0], 4),
        "end_level": round(levels[-1], 4),
        "cagr": round(cagr, 4),
        "vol": round(vol, 4),
        "sharpe": round(sharpe, 3),
        "maxdd": round(_maxdd(levels), 4),
        "worst_year": round(min(years_tbl.values()), 4) if years_tbl else 0.0,
        "neg_years": sum(1 for v in years_tbl.values() if v < 0),
        "worst_month": round(min(mret), 4) if mret else 0.0,
        "pos_months_pct": round(sum(1 for v in mret if v > 0) / len(mret), 3) if mret else 0.0,
        "years_table": {k: round(v, 4) for k, v in years_tbl.items()},
    }


def compare(mine, theirs, keys=("cagr", "vol", "sharpe", "maxdd", "worst_year")):
    """Every difference this face is willing to call a disagreement."""
    out = {}
    for k in keys:
        if k not in theirs or theirs.get(k) is None:
            out[k] = {"published": None, "recomputed": mine.get(k), "verdict": "NOT_PUBLISHED"}
            continue
        a, b = float(theirs[k]), float(mine.get(k, 0.0))
        # tolerance: the published blocks round to 4dp (stats) and 3dp (sharpe)
        tol = 0.0001 if k != "sharpe" else 0.001
        out[k] = {
            "published": a,
            "recomputed": b,
            "diff": round(b - a, 6),
            "verdict": "MATCH" if abs(b - a) <= tol else "DISAGREE",
        }
    return out


# -------------------------------------------------------------------- engine
def build_curves():
    """Curves from the engine, exactly the call the published face makes."""
    import numpy as np  # noqa: F401  (engine imports it; keep the failure early)
    import etf_composite_pf as E
    import etf_robust_pf as R
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)

    curves = {}
    for lag in (0, 1):
        ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                          REBAL, NHOLD, COST, vol_target=VOL_TARGET,
                                          entry_lag=lag)
        ser = ser.dropna()
        dates = [d.strftime("%Y-%m-%d") for d in ser.index]
        levels = [round(float(v), 8) for v in ser.values]
        curves["lag%d" % lag] = {"dates": dates, "levels": levels,
                                 "turnover": round(float(turn), 3),
                                 "stats": my_stats(dates, levels)}
    meta = {"universe": len(cols), "flips_repaired": int(n_flip)}
    return curves, meta


def published_block():
    try:
        with io.open(PUBLISHED, encoding="utf-8") as f:
            face = json.load(f)
    except (OSError, ValueError):
        return None, None
    for row in face.get("runs", []):
        if row.get("label") == ARM:
            return face, row
    return face, None


# ---------------------------------------------------------------------- page
def render(face):
    lines = []
    lines.append("# 生产候选书的日净值曲线（第一次发布）")
    lines.append("")
    lines.append("- generated %s · evidence_cutoff %s" % (face["generated"], face["evidence_cutoff"]))
    lines.append("- 曲线文件：`results/etf_book_nobond_vt08_curve.json`（两条口径各 1 列日净值）")
    lines.append("- 本页只做两件事：把曲线存下来；用**另一套算术**从曲线重算已发布的头条，并逐项比对。")
    lines.append("")
    lines.append("## 为什么要存这条曲线")
    lines.append("")
    lines.append("这个仓里有 200 多个 `etf_book_*.py`，它们发布统计量，没有一条发布自己被算出来的那条序列。"
                 "「独立复算」块（R5）因此对唯一的赚钱结构永远无从下手——唯一的记录就是主张本身。"
                 "把曲线落盘，下一次复算才有起点。")
    lines.append("")
    lines.append("## 两条口径的读数")
    lines.append("")
    lines.append("| 口径 | 年化 | 波动 | 夏普 | 最大回撤 | 最差年 | 负年 | 换手/年 | 期末净值 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for tag, label in (("lag0", "lag0（已发布：决策当根开盘起算）"), ("lag1", "lag1（书自己文档承诺：次日开盘）")):
        s = face["curves"][tag]["stats"]
        lines.append("| %s | %.2f%% | %.2f%% | %.3f | %.2f%% | %.2f%% | %d | %.2f | %.4f |" % (
            label, s["cagr"] * 100, s["vol"] * 100, s["sharpe"], s["maxdd"] * 100,
            s["worst_year"] * 100, s["neg_years"], face["curves"][tag]["turnover"], s["end_level"]))
    lines.append("")
    lines.append("## 与已发布头条的逐项比对（lag0 口径）")
    lines.append("")
    cmp = face["comparison"]
    lines.append("| 字段 | 已发布 | 本页重算 | 差 | 判读 |")
    lines.append("|---|---|---|---|---|")
    for k, v in cmp.items():
        pub = "-" if v.get("published") is None else ("%.4f" % v["published"])
        rec = "%.4f" % v["recomputed"] if v.get("recomputed") is not None else "-"
        dif = "-" if "diff" not in v else "%+.6f" % v["diff"]
        lines.append("| %s | %s | %s | %s | %s |" % (k, pub, rec, dif, v["verdict"]))
    lines.append("")
    if face.get("definition_notes"):
        lines.append("## 口径差异（说清楚，不悄悄改）")
        lines.append("")
        for n in face["definition_notes"]:
            lines.append("- " + n)
        lines.append("")
    lines.append("## 这面看不见什么")
    lines.append("")
    lines.append("曲线是引擎算的。若引擎的选股或仓位规则本身错，这面会复现同一条错曲线、统计量照样对齐。"
                 "本面证明的是「头条与它自己的曲线自洽」，不是「曲线对」。前者此前从未被任何一件检查过。")
    lines.append("")
    lines.append("## 逐年收益（含跨年进位）")
    lines.append("")
    tbl = face["curves"]["lag0"]["stats"]["years_table"]
    lines.append("| 年 | lag0 | lag1 |")
    lines.append("|---|---|---|")
    t1 = face["curves"]["lag1"]["stats"]["years_table"]
    for y in sorted(tbl):
        lines.append("| %s | %.2f%% | %.2f%% |" % (y, tbl[y] * 100, t1.get(y, 0.0) * 100))
    lines.append("")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------- shapes
def run():
    curves, meta = build_curves()
    pub_face, pub_row = published_block()
    cmp_block = {}
    notes = []
    if pub_row:
        cmp_block = compare(curves["lag0"]["stats"], pub_row)
        notes.append(
            "年度收益：`stats2` 用当年第一根 bar 作分母，丢掉了从上年末到本年首根的那个涨跌；本面用上年末作分母（carry-in）。"
            "两者在最差年上会差这一根的幅度。")
        notes.append(
            "夏普：两边都是「日均收益×252/年化波动」，无风险利率按 0 计；差 0.001 以上才算不同意。")
        notes.append(
            "lag0 是已发布头条的口径（决策当根的开盘就开始记收益，而那根收盘才读出选股），"
            "lag1 才是 `etf_robust_pf` 文档串承诺的「收盘决策、次日开盘执行」。两个数都印，不互相覆盖。")
    else:
        notes.append("已发布面里找不到 %s 这一臂：本次只发布曲线，不做比对。" % ARM)

    last = curves["lag0"]["dates"][-1]
    face = {
        "face": "etf_book_nobond_vt08_curve",
        "generated": _now(),
        "evidence_cutoff": last,
        "arm": ARM,
        "book": {"vol_target": VOL_TARGET, "rebal": REBAL, "n_hold": NHOLD, "cost_bp_side": COST * 1e4},
        "universe": meta["universe"],
        "flips_repaired": meta["flips_repaired"],
        "curves": curves,
        "comparison": cmp_block,
        "definition_notes": notes,
        "published_source": os.path.relpath(PUBLISHED, ROOT).replace("\\", "/"),
        "cannot_see": "the curve is engine-produced; an engine-level error is invisible to this face",
        "zeros": {"engine_runs": 2, "ledger_trials_added": 0, "network": "zero"},
    }
    _write_json(FACE, face)
    with io.open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(face))
    bad = [k for k, v in cmp_block.items() if v["verdict"] == "DISAGREE"]
    print("published curve -> %s" % os.path.relpath(FACE, ROOT))
    print("lag0 cagr=%.4f vol=%.4f sharpe=%.3f maxdd=%.4f" % (
        curves["lag0"]["stats"]["cagr"], curves["lag0"]["stats"]["vol"],
        curves["lag0"]["stats"]["sharpe"], curves["lag0"]["stats"]["maxdd"]))
    print("lag1 cagr=%.4f vol=%.4f sharpe=%.3f maxdd=%.4f" % (
        curves["lag1"]["stats"]["cagr"], curves["lag1"]["stats"]["vol"],
        curves["lag1"]["stats"]["sharpe"], curves["lag1"]["stats"]["maxdd"]))
    print("comparison: %d fields, disagree=%s" % (len(cmp_block), bad or "none"))
    return 0 if not bad else 3


def check():
    """Re-derive the published face from the published curve. No engine, no panel."""
    try:
        with io.open(FACE, encoding="utf-8") as f:
            face = json.load(f)
    except (OSError, ValueError) as exc:
        print("STALE: curve face missing or unreadable (%s)" % exc)
        return 3
    defects, stale = [], []
    for tag, curve in face.get("curves", {}).items():
        fresh = my_stats(curve["dates"], curve["levels"])
        for k in ("cagr", "vol", "sharpe", "maxdd", "worst_year", "neg_years"):
            if abs(float(fresh[k]) - float(curve["stats"][k])) > 1e-9:
                defects.append("%s/%s: curve says %s, recomputed %s" % (
                    tag, k, curve["stats"][k], fresh[k]))
    # and the comparison block must still be what the numbers imply. A verdict
    # that moved is NOT a defect in this file: the row it compares against lives
    # in results/etf_nobond_vt.json and is re-derived by its own leg, so the only
    # lawful repair is to re-publish from that row. It therefore says the word the
    # chain pays for (r1850/r1934) -- a drift that does not name itself STALE is
    # never self-healed, it just sits red until somebody loosens the assertion.
    pub_face, pub_row = published_block()
    if pub_row:
        cmp_now = compare(face["curves"]["lag0"]["stats"], pub_row)
        for k, v in cmp_now.items():
            old = face.get("comparison", {}).get(k, {})
            if old.get("verdict") != v["verdict"]:
                stale.append("comparison/%s: was %s, now %s (results/etf_nobond_vt.json moved)"
                             % (k, old.get("verdict"), v["verdict"]))
    if defects:
        print("CHECK FAILED (INCONSISTENT: the curve on disk no longer re-derives its own "
              "published stats; a rebuild would only hide it)")
        for p in defects:
            print("  " + p)
        for p in stale:
            print("  " + p)
        return 3
    if stale:
        print("STALE: published face results/etf_nobond_vt.json moved under this curve")
        for p in stale:
            print("  " + p)
        return 3
    print("CHECK OK: %d curves re-derived from the published curve alone" % len(face.get("curves", {})))
    return 0


# ----------------------------------------------------------------- selftest
def selftest():
    legs = []

    # L1: a flat curve has zero CAGR, zero vol, zero drawdown
    d = ["2020-01-0%d" % i for i in range(1, 6)]
    s = my_stats(d, [1.0] * 5)
    legs.append(("flat curve -> cagr 0, vol 0, mdd 0",
                 s["cagr"] == 0.0 and s["vol"] == 0.0 and s["maxdd"] == 0.0))

    # L2: a 50% fall then flat -> maxdd exactly -0.5
    s = my_stats(["2020-01-01", "2020-01-02", "2020-01-03"], [1.0, 0.5, 0.5])
    legs.append(("half the book gone -> maxdd -0.5", abs(s["maxdd"] + 0.5) < 1e-12))

    # L3: the carry-in definition really differs from the year-internal one when a
    # year starts with a jump. Year 2020 ends at 1.10, 2021 opens at 1.21 (a +10%
    # overnight), ends at 1.21. year-internal = 0.0, carry-in = 0.10.
    dates = ["2020-06-01", "2020-12-31", "2021-01-04", "2021-12-31"]
    levels = [1.0, 1.10, 1.21, 1.21]
    carry = year_table(dates, levels, carry_in=True)
    inner = year_table(dates, levels, carry_in=False)
    legs.append(("year carry-in keeps the first bar's move",
                 abs(carry["2021"] - 0.10) < 1e-12 and abs(inner["2021"] - 0.0) < 1e-12))

    # L4: compare() must speak on a real disagreement and stay quiet on rounding
    quiet = compare({"cagr": 0.1148}, {"cagr": 0.1148})
    loud = compare({"cagr": 0.1045}, {"cagr": 0.1148})
    legs.append(("compare stays quiet on equal, speaks on different",
                 quiet["cagr"]["verdict"] == "MATCH" and loud["cagr"]["verdict"] == "DISAGREE"))

    # L5/L6: the two verdicts check() can return are not interchangeable, and the
    # chain only pays a rebuild for one of them (r1850/r1934). A gate that cannot be
    # told to say the right word is a gate that will sit red until somebody loosens it.
    import contextlib
    import shutil
    import tempfile
    saved_face = globals()["FACE"]
    tmpdir = tempfile.mkdtemp(prefix="curvechk-")
    try:
        globals()["FACE"] = os.path.join(tmpdir, "absent.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_missing = check()
        out_missing = buf.getvalue()
        legs.append(("a missing curve face says STALE (the repairable word), not CHECK FAILED",
                     rc_missing == 3 and "STALE" in out_missing
                     and "CHECK FAILED" not in out_missing))

        d6 = ["2020-01-0%d" % i for i in range(1, 6)]
        bad = {"curves": {"lag0": {"dates": d6,
                                   "levels": [1.0, 1.01, 0.99, 1.02, 1.03],
                                   "stats": {"cagr": 0.99, "vol": 0.99, "sharpe": 9.9,
                                             "maxdd": -0.99, "worst_year": 0.99,
                                             "neg_years": 7}}},
               "comparison": {}}
        p6 = os.path.join(tmpdir, "bad.json")
        with io.open(p6, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        globals()["FACE"] = p6
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_bad = check()
        out_bad = buf.getvalue()
        legs.append(("a curve that disagrees with its own stats says CHECK FAILED, never STALE",
                     rc_bad == 3 and "CHECK FAILED" in out_bad and "STALE" not in out_bad))
    finally:
        globals()["FACE"] = saved_face
        shutil.rmtree(tmpdir, ignore_errors=True)

    ok = True
    for name, passed in legs:
        print(("PASS  " if passed else "FAIL  ") + name)
        ok = ok and passed
    print("selftest %d/%d" % (sum(1 for _n, p in legs if p), len(legs)))
    return 0 if ok else 1


def _now():
    import datetime as _dt
    return _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    # r2427: the shapes block above names `--check`, and argparse reads a leading
    # `--` as an option, so the documented form died with "unrecognized arguments"
    # while the chain (which names the same flag) had not been wired yet. Both
    # spellings now work: the bare subcommand and the flag the doc promises.
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "selftest"))
    ap.add_argument("--check", dest="check_flag", action="store_true",
                    help="same as the `check` subcommand")
    ap.add_argument("--selftest", dest="selftest_flag", action="store_true",
                    help="same as the `selftest` subcommand")
    args = ap.parse_args(argv)
    if args.cmd == "selftest" or args.selftest_flag:
        return selftest()
    if args.cmd == "check" or args.check_flag:
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
