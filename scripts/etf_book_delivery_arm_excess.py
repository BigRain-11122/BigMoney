"""Does the book we would actually run have the excess r2714 found in the width book?

r2714 read two books with a rolling 24-month ruler and called the width book
N35_R20 "edge throughout" (3/3 disjoint segments positive) while the capacity
ladder's target rung was not.  Neither of those two is the book the desk would
put money on: the production candidate is `nobond_vt08` (bond-free ETF
composite, 5 equal names, 20-bar cadence, 10bp a side, 8% vol target) published
in results/etf_nobond_vt.json.  This face asks the same question of that book,
on the same ruler, and answers it in the caliber the money is actually
executed in (entry_lag=1: decide at the close, own from the next open).

Why the caliber is not optional here: the published headline of nobond_vt08 is
lag0 (own from the decision bar's own open), and the same face prices the
correction at 1.02pp of CAGR.  A rolling-excess shape read on the lag0 curve
would describe a book nobody can trade.  Every arm in this file is lag1.

Arms (all on the bond-free universe, all lag1, all the same engine):

  delivery      nobond + 8% vol target          <- the production candidate
  no_vt         nobond, vol target off          <- what the vol target buys

Pre-declared rules (read them before the numbers, not after):

  ARM_UNADJUDICABLE    fewer than MIN_WINDOWS windows, or a benchmark missing
  ARM_NO_EXCESS        window excess sums to <= 0
  ARM_EDGE_THROUGHOUT  positive_share >= 0.70 and median > 0 and every
                       disjoint 24-month segment positive (r2605: overlapping
                       windows are not independent evidence)
  ARM_IS_A_GIFT        positive_share < 0.50 and gift_concentration >= 0.50
  ARM_MIXED            otherwise

  The rolling machinery (window_ends / annualise / rolling_rows /
  disjoint_rows / shape_metrics / arm_word / by_year) is imported from
  scripts/etf_book_rolling_excess_shape.py, not copied: one ruler, one
  definition of "throughout".

Cross-arm word (the question this face exists to answer):

  DELIVERY_HOLDS_LIKE_THE_WIDTH_BOOK   delivery ARM_EDGE_THROUGHOUT on pool
                                       equal weight and the width-book verdict
                                       (results/etf_book_rolling_excess_shape.json)
                                       also says the width arm is an edge
  DELIVERY_SHAPE_DIFFERS_FROM_WIDTH    delivery is a gift, mixed or has no
                                       excess while the width book holds
  DELIVERY_UNADJUDICABLE               reproduction gate failed, or the window
                                       count is short -- no claim either way

  The point of the cross word: r2714's "throughout" was measured on a book with
  35 names and no vol target.  If the delivered book is not throughout, then the
  property belongs to the research arm, not to the desk, and the desk should not
  quote it.

Reproduction gate (r1850 family: a face proves it is the published book first):
the rebuilt lag1 delivery curve has to land on the published caliber numbers
results/etf_nobond_vt.json -> runs[label=nobond_vt08].caliber.entry_lag1_*
read at the precision they were published (cagr 4 dp, sharpe 3 dp).  A build
that misses them publishes the miss and withholds the verdict.

Money reading (r2697/r2698: a pp is not a number until it is yuan): every pp
is also printed at CAPITAL_TARGET (20,000,000 CNY) as yuan per year, because
"median +X pp" is the only sentence a reader can spend.
"""

import argparse
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_composite_pf as E                       # noqa: E402  build_panel / build_score
import etf_equity_alpha as A                       # noqa: E402  repair_flips / classify / stats2
import etf_robust_pf as R                          # noqa: E402  open_to_open_equity
import etf_walkforward_capacity as W               # noqa: E402  COST / START / BOND_FREE
import etf_book_year_gate_benchmark_ruler as BM    # noqa: E402  benchmarks
import etf_book_rolling_excess_shape as S          # noqa: E402  the r2714 ruler

SCHEMA = "etf-book-delivery-arm-excess/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_delivery_arm_excess.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_DELIVERY_ARM_EXCESS.md")

NOBOND_FACE = os.path.join(ROOT, "results", "etf_nobond_vt.json")
SHAPE_FACE = os.path.join(ROOT, "results", "etf_book_rolling_excess_shape.json")

N_HOLD = 5
REBAL = 20
COST = W.COST
START = W.START
VOL_TARGET = 0.08
ENTRY_LAG = 1

CAPITAL_TARGET = 20_000_000.0       # the capital r2697/r2698 were asked about
# r2840: the panel's own last bar, read off the daily csv the chain's first leg
# keeps current (0.01s, no panel build).  Without this ruler the check could
# never say STALE, so the chain never paid the refresh and the face sat two
# bars behind its own panel while reading perfectly (r1850/r2762 kinship).
PANEL_PROBE = os.path.join(ROOT, "data", "daily", "sh510300.csv")

# reproduction tolerance, read at published precision (r2533/r2708 rule)
TOL_CAGR = 5e-5        # published to 4 decimals
TOL_SHARPE = 5e-4      # published to 3 decimals

ARMS = (("delivery", VOL_TARGET), ("no_vt", None))

VERDICTS = (
    "DELIVERY_HOLDS_LIKE_THE_WIDTH_BOOK",
    "DELIVERY_SHAPE_DIFFERS_FROM_WIDTH",
    "DELIVERY_UNADJUDICABLE",
)


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _r(x, n=6):
    return None if x is None else round(float(x), n)


def panel_bar(path=None):
    """The panel's own last bar, read off a daily csv (no panel build).

    Missing or unreadable file = None (never a date): a check that cannot read
    its ruler does not read clean (r1850/r2762 kinship).
    """
    try:
        with open(path or PANEL_PROBE, "r", encoding="utf-8") as fh:
            last = fh.read().strip().splitlines()[-1]
        return last.split(",")[0][:10]
    except (OSError, IndexError):
        return None


def staleness_note(face_cutoff, panel_cutoff):
    """A face priced before the panel's own last bar is STALE, not wrong (r1850).

    The word matters: the chain pays a declared refresh only when the probe says
    STALE.  Equal bars, or an unknown on either side, are not stale.
    """
    if not face_cutoff or not panel_cutoff:
        return None
    if str(panel_cutoff) > str(face_cutoff):
        return ("STALE face cutoff %s is older than the panel's last bar %s"
                % (face_cutoff, panel_cutoff))
    return None


def published_caliber(face):
    """The lag1 numbers the delivery arm has to reproduce."""
    for run in (face or {}).get("runs") or []:
        if run.get("label") == "nobond_vt08":
            cal = run.get("caliber") or {}
            return {
                "cagr": cal.get("entry_lag1_cagr"),
                "sharpe": cal.get("entry_lag1_sharpe"),
                "maxdd": cal.get("entry_lag1_maxdd"),
                "lag0_cagr": cal.get("entry_lag0_cagr"),
                "penalty_pp": cal.get("cagr_penalty_pp"),
            }
    return None


def join_face(rebuild, published):
    """Reproduction read at published precision, not raw float equality."""
    if not rebuild or not published or published.get("cagr") is None:
        return {"ok": False, "why": "rebuild or published caliber missing"}
    d_cagr = abs(float(rebuild["cagr"]) - float(published["cagr"]))
    d_sharpe = abs(float(rebuild["sharpe"]) - float(published["sharpe"]))
    return {
        "ok": bool(d_cagr <= TOL_CAGR and d_sharpe <= TOL_SHARPE),
        "tol": {"cagr": TOL_CAGR, "sharpe": TOL_SHARPE},
        "cagr_published": published["cagr"], "cagr_rerun": _r(rebuild["cagr"], 6),
        "cagr_drift": _r(d_cagr, 8),
        "sharpe_published": published["sharpe"], "sharpe_rerun": _r(rebuild["sharpe"], 6),
        "sharpe_drift": _r(d_sharpe, 8),
        "caliber": "entry_lag=1 (next open) -- the published lag1 block",
    }


def money(pp, capital=CAPITAL_TARGET):
    """pp of annual return -> CNY per year at the capital the desk was asked about."""
    if pp is None:
        return None
    return _r(float(pp) / 100.0 * float(capital), 2)


def mean_scale(diag, lo=None, hi=None):
    """Average invested fraction (the vol-target scale) inside a date range.

    The scale is what the sizing rule multiplies the book by, so 0.45 means the
    book held 45 cents of the pool -- that, not a story about regime, is what
    turns a positive excess into a negative one in a rising market.
    """
    xs = []
    for row in diag or []:
        d = row.get("date")
        s = row.get("scale")
        if d is None or s is None:
            continue
        if lo is not None and d < lo:
            continue
        if hi is not None and d > hi:
            continue
        xs.append(float(s))
    if not xs:
        return {"n": 0, "mean_scale": None, "min_scale": None, "max_scale": None}
    return {"n": len(xs), "mean_scale": _r(float(np.mean(xs)), 4),
            "min_scale": _r(min(xs), 4), "max_scale": _r(max(xs), 4)}


def cross_word(delivery_word, width_verdict):
    """The one question: does the delivered book have the width book's property?"""
    if delivery_word in (None, "ARM_UNADJUDICABLE") or not width_verdict:
        return "DELIVERY_UNADJUDICABLE"
    width_holds = width_verdict in ("WIDTH_IS_EDGE_LADDER_IS_NOT",
                                    "BOTH_HOLD_THROUGHOUT",
                                    "WIDTH_HOLDS_WHERE_LADDER_DOES_NOT")
    if delivery_word == "ARM_EDGE_THROUGHOUT" and width_holds:
        return "DELIVERY_HOLDS_LIKE_THE_WIDTH_BOOK"
    return "DELIVERY_SHAPE_DIFFERS_FROM_WIDTH"


def build(panel=None):
    t0 = datetime.now()
    flips = None
    if panel is None:
        close, openp, amt, feats = E.build_panel()
        close, openp, flips = A.repair_flips(close, openp)
        cls = A.classify(close.columns, A.load_class_map(), close)
        cols = [c for c in close.columns if cls[c] in W.BOND_FREE]
        score = E.build_score(close[cols], amt[cols], feats)
        close, openp, amt = close[cols], openp[cols], amt[cols]
    else:
        close, openp, amt, score = panel

    bar = str(close.index[-1].date())

    arms, series, diags = {}, {}, {}
    for label, vt in ARMS:
        diag = [] if label == "delivery" else None
        ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                          vol_target=vt, entry_lag=ENTRY_LAG, diag=diag)
        series[label] = ser
        diags[label] = diag
        m = A.stats2(ser, label)
        arms[label] = {
            "label": label, "vol_target": vt, "entry_lag": ENTRY_LAG,
            "cagr": _r(m.get("cagr")), "sharpe": _r(m.get("sharpe")),
            "maxdd": _r(m.get("maxdd")), "vol": _r(m.get("vol")),
            "turnover": _r(turn, 3), "n_bars": int(len(ser)),
        }

    published = published_caliber(_read_json(NOBOND_FACE))
    join = join_face(arms["delivery"], published)

    ser_eq, turns = BM.run_equal_weight(close, openp, amt)
    ser_hs = BM.run_single(openp, BM.MARKET_SYM)

    rolling, words, raws = {}, {}, {}
    for label, _vt in ARMS:
        arm = {}
        for bench_name, bs in (("pool_eq", ser_eq), ("hs300", ser_hs)):
            if bs is None or len(bs) == 0:
                arm[bench_name] = {"metrics": None, "word": "ARM_UNADJUDICABLE",
                                   "word_raw": "ARM_UNADJUDICABLE",
                                   "windows": [], "years": {}, "disjoint": {}, "money": {}}
                continue
            rows = S.rolling_rows(series[label], bs)
            m = S.shape_metrics(rows)
            drows = S.disjoint_rows(series[label], bs)
            dj = {"rows": drows, "n": len(drows),
                  "positive": sum(1 for r in drows if (r.get("excess_pp") or 0.0) > 0.0)}
            arm[bench_name] = {
                "metrics": m, "word": S.arm_word(m, dj), "word_raw": S.arm_word(m),
                "windows": rows, "years": S.by_year(rows), "disjoint": dj,
                "money": {
                    "median_pp_per_year_cny": money(m.get("median_pp")),
                    "worst_window_cny": money(m.get("worst_pp")),
                    "last_window_cny": money(m.get("last_pp")),
                    "capital_cny": CAPITAL_TARGET,
                },
            }
        rolling[label] = arm
        words[label] = {k: v.get("word") for k, v in arm.items()}
        raws[label] = {k: v.get("word_raw") for k, v in arm.items()}

    # where the 8% vol target took money off the table: overall and per disjoint segment
    d_diag = diags.get("delivery") or []
    segs = ((rolling.get("delivery") or {}).get("pool_eq") or {}).get("disjoint") or {}
    scale_profile = {
        "overall": mean_scale(d_diag),
        "segments": [],
        "rule": "scale is the vol-target multiplier applied to the 5-name book; "
                "0.45 = 45 cents of the book on",
    }
    for r in segs.get("rows") or []:
        row = dict(mean_scale(d_diag, r.get("start"), r.get("end")))
        row["start"] = r.get("start")
        row["end"] = r.get("end")
        row["excess_pp"] = r.get("excess_pp")
        scale_profile["segments"].append(row)

    width = _read_json(SHAPE_FACE) or {}
    width_verdict = width.get("verdict")
    delivery_word = words["delivery"].get("pool_eq")
    verdict = cross_word(delivery_word, width_verdict)
    if not join.get("ok"):
        verdict = "DELIVERY_UNADJUDICABLE"

    out = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "params": {"n_hold": N_HOLD, "rebal": REBAL, "cost": COST, "start": START,
                   "vol_target": VOL_TARGET, "entry_lag": ENTRY_LAG,
                   "window_bars": S.WINDOW, "step_bars": S.STEP,
                   "window_years": round(S.WINDOW / 252.0, 3),
                   "late_cut": S.LATE_CUT, "min_windows": S.MIN_WINDOWS,
                   "pos_edge": S.POS_EDGE, "gift_line": S.GIFT_LINE,
                   "market_sym": BM.MARKET_SYM, "capital_target_cny": CAPITAL_TARGET},
        "panel": {"flips_repaired": flips, "last_bar": bar,
                  "n_names": int(close.shape[1])},
        "join": join,
        "arms": arms,
        "bench": {
            "pool_eq": {"n_bars": int(len(ser_eq)) if ser_eq is not None else 0,
                        "n_turn_rows": len(turns)},
            "hs300": {"n_bars": int(len(ser_hs)) if ser_hs is not None else 0},
        },
        "rolling": rolling,
        "words": words,
        "words_raw": raws,
        "scale_profile": scale_profile,
        "width_book": {"source": "results/etf_book_rolling_excess_shape.json",
                       "verdict": width_verdict,
                       "pool_eq_word": (((width.get("rolling") or {}).get("width") or {})
                                        .get("pool_eq") or {}).get("word")},
        "verdict": verdict,
        "verdict_hs300": cross_word(words["delivery"].get("hs300"), width_verdict),
        "elapsed_sec": _r((datetime.now() - t0).total_seconds(), 2),
    }
    out["sentences"] = sentences(out)
    out["sentence"] = out["sentences"][0]

    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render(out)
    return out


def _arm_line(name, word, m, mny=None):
    if not m:
        return "%s：窗口不足，读不出。" % name
    head = "%s：%d 个窗口里 %.0f%% 为正、中位 %+.2fpp（约 %s 元/年）、合计 %+.1fpp" % (
        name, m.get("n_windows") or 0, 100.0 * (m.get("positive_share") or 0.0),
        m.get("median_pp") or 0.0,
        "{:,.0f}".format((mny or {}).get("median_pp_per_year_cny") or 0.0),
        m.get("total_pp") or 0.0)
    return head + " -> %s。" % word


def sentences(p):
    v = p.get("verdict")
    d = ((p.get("rolling") or {}).get("delivery") or {}).get("pool_eq") or {}
    w = ((p.get("rolling") or {}).get("no_vt") or {}).get("pool_eq") or {}
    dm = d.get("metrics") or {}
    wm = w.get("metrics") or {}
    join = p.get("join") or {}
    out = []
    if v == "DELIVERY_HOLDS_LIKE_THE_WIDTH_BOOK":
        out.append("要下单的那本书也有 r2714 在宽度书上量到的那种「全程」超额："
                   + _arm_line("去债+8%波动目标（次日开盘口径）", d.get("word"), dm, d.get("money"))
                   + "宽度书的「全程」可以往下传。")
    elif v == "DELIVERY_SHAPE_DIFFERS_FROM_WIDTH":
        dj = d.get("disjoint") or {}
        out.append("宽度书那种「全程超额」没有传到要下单的那本书上："
                   + _arm_line("去债+8%波动目标（次日开盘口径）", d.get("word"), dm, d.get("money"))
                   + "「每个两年段都为正」这半句话属于不控波动的研究臂，不属于要下单的那本书"
                   "——超额本身在，形状不是全程。")
        if dj.get("n"):
            out.append("不重叠两年段里 %d/%d 段为正（这是有效独立样本，滚动窗口的 %d 个高度重叠）。"
                       % (dj.get("positive") or 0, dj.get("n") or 0, dm.get("n_windows") or 0))
    else:
        out.append("复现门没过或窗口不足，本面不判定要下单的那本书有没有全程超额。"
                   "（复现：published cagr %s vs rerun %s）"
                   % (join.get("cagr_published"), join.get("cagr_rerun")))
    if wm.get("n_windows"):
        out.append("对照臂（同宇宙、同口径、只是关掉 8% 波动目标）："
                   + _arm_line("不控波动", w.get("word"), wm, w.get("money")))
    prof = p.get("scale_profile") or {}
    bad = [s for s in prof.get("segments") or [] if (s.get("excess_pp") or 0.0) < 0]
    if bad:
        s = bad[0]
        out.append("那 %+.2fpp 是从哪来的：8%% 波动目标在最差那一段（%s → %s）把仓位平均压到 %.0f%%"
                   "（最低 %.0f%%），同段不控波动的臂是 %s。差额是仓位，不是选股。"
                   % (s.get("excess_pp") or 0.0, s.get("start"), s.get("end"),
                      100.0 * (s.get("mean_scale") or 0.0), 100.0 * (s.get("min_scale") or 0.0),
                      next((("%+.2fpp" % (r.get("excess_pp") or 0.0))
                            for r in (((p.get("rolling") or {}).get("no_vt") or {})
                                      .get("pool_eq") or {}).get("disjoint", {}).get("rows", [])
                            if r.get("start") == s.get("start")), "同段不可得")))
    if join.get("ok"):
        out.append("复现：重建的次日开盘曲线 %.2f%% CAGR / 夏普 %.3f，与发布面 %.2f%% / %.3f 对齐"
                   "（同口径 1.02pp 的代价已含在里面）。"
                   % ((join.get("cagr_rerun") or 0) * 100.0, join.get("sharpe_rerun") or 0,
                      (join.get("cagr_published") or 0) * 100.0,
                      join.get("sharpe_published") or 0))
    return out


def render(p):
    v = p.get("verdict")
    lines = ["# 要下单的那本书有没有「全程超额」（r2715）", "",
             "> 判词：**%s** ｜ 证据截止：%s ｜ 口径：收盘决策 → 次日开盘成交（entry_lag=1）"
             % (v, p.get("evidence_cutoff")), ""]
    for s in p.get("sentences") or []:
        lines.append(s)
        lines.append("")
    lines += ["## 一、两条臂的全窗读数", "",
              "| 臂 | 年化 | 夏普 | 最大回撤 | 波动 | 换手 |", "|---|---|---|---|---|---|"]
    for label, a in (p.get("arms") or {}).items():
        lines.append("| %s | %.2f%% | %.3f | %.2f%% | %.2f%% | %.2f |" % (
            a.get("label"), 100.0 * (a.get("cagr") or 0.0), a.get("sharpe") or 0.0,
            100.0 * (a.get("maxdd") or 0.0), 100.0 * (a.get("vol") or 0.0),
            a.get("turnover") or 0.0))
    lines += ["", "## 二、滚动 24 个月超额（对同池等权为主读，510300 为辅读）", "",
              "| 臂 | 基准 | 窗口 | 正窗占比 | 中位(pp) | 中位(元/年) | 最差(pp) | 最好(pp) | 判词 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for label in ("delivery", "no_vt"):
        for bench in ("pool_eq", "hs300"):
            row = ((p.get("rolling") or {}).get(label) or {}).get(bench) or {}
            m = row.get("metrics") or {}
            mny = row.get("money") or {}
            if not m.get("n_windows"):
                continue
            lines.append("| %s | %s | %d | %.0f%% | %+.2f | %s | %+.2f | %+.2f | %s |" % (
                label, bench, m["n_windows"], 100.0 * (m.get("positive_share") or 0.0),
                m.get("median_pp") or 0.0,
                "{:,.0f}".format(mny.get("median_pp_per_year_cny") or 0.0),
                m.get("worst_pp") or 0.0, m.get("best_pp") or 0.0, row.get("word")))
    lines += ["", "## 三、不重叠两年段（有效独立样本）", "",
              "| 臂 | 基准 | 段 | 区间 | 超额(pp) |", "|---|---|---|---|---|"]
    for label in ("delivery", "no_vt"):
        for bench in ("pool_eq", "hs300"):
            dj = (((p.get("rolling") or {}).get(label) or {}).get(bench) or {}).get("disjoint") or {}
            for i, r in enumerate(dj.get("rows") or [], 1):
                lines.append("| %s | %s | %d | %s → %s | %+.2f |" % (
                    label, bench, i, r.get("start"), r.get("end"), r.get("excess_pp") or 0.0))
    lines += ["", "## 四、按窗口末年份的中位超额（对同池等权）", "",
              "| 年 | delivery | no_vt |", "|---|---|---|"]
    dy = (((p.get("rolling") or {}).get("delivery") or {}).get("pool_eq") or {}).get("years") or {}
    wy = (((p.get("rolling") or {}).get("no_vt") or {}).get("pool_eq") or {}).get("years") or {}
    for y in sorted(set(dy) | set(wy)):
        lines.append("| %s | %s | %s |" % (
            y,
            ("%+.2f" % dy[y]["median_pp"]) if y in dy else "—",
            ("%+.2f" % wy[y]["median_pp"]) if y in wy else "—"))
    lines += ["", "## 五、波动目标在哪一段把钱拿走了", "",
              "| 段 | 区间 | 平均仓位 | 最低仓位 | 该段超额(pp) |", "|---|---|---|---|---|"]
    prof = p.get("scale_profile") or {}
    ov = prof.get("overall") or {}
    lines.append("| 全窗 | — | %.0f%% | %.0f%% | — |" % (
        100.0 * (ov.get("mean_scale") or 0.0), 100.0 * (ov.get("min_scale") or 0.0)))
    for s in prof.get("segments") or []:
        lines.append("| %s → %s | | %.0f%% | %.0f%% | %+.2f |" % (
            s.get("start"), s.get("end"), 100.0 * (s.get("mean_scale") or 0.0),
            100.0 * (s.get("min_scale") or 0.0), s.get("excess_pp") or 0.0))
    lines += ["", "## 六、与 r2714 的对照", "",
              "- 宽度书 N35_R20（r2714 原文判词）：%s，同池等权臂词 %s"
              % (((p.get("width_book") or {}).get("verdict")),
                 ((p.get("width_book") or {}).get("pool_eq_word"))),
              "- 本面（要下单的那本书）：%s" % v,
              "", "读法：r2714 的「全程」是在 35 名、无波动目标的组合上量到的；本面把它搬到"
              "去债 + 8% 波动目标 + 次日开盘的实际交付口径上重新量。两者不同时说哪一个，"
              "不要把研究臂的形状当成桌面的承诺。", ""]
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    return MD


def check():
    """Re-read the published face and assert the arithmetic it claims holds.

    The stale arm comes first: a face behind the panel must say STALE (rc2),
    because that is the only word the chain pays a refresh on (r1850/r2762).
    """
    face = _read_json(RESULT)
    if not face:
        print("check FAIL: %s missing" % RESULT)
        return 2
    panel = panel_bar()
    if panel is None:
        print("CHECK UNVERIFIED: panel probe %s unreadable "
              "(a check that cannot read its ruler does not read clean)" % PANEL_PROBE)
        return 1
    note = staleness_note(face.get("evidence_cutoff"), panel)
    if note:
        print(note)
        return 2
    probs = []
    if face.get("schema") != SCHEMA:
        probs.append("schema %r" % face.get("schema"))
    if not face.get("evidence_cutoff"):
        probs.append("no evidence_cutoff")
    join = face.get("join") or {}
    if not join.get("ok"):
        probs.append("reproduction gate not ok: %s" % json.dumps(join, ensure_ascii=False)[:200])
    arms = face.get("arms") or {}
    for label in ("delivery", "no_vt"):
        a = arms.get(label)
        if not a:
            probs.append("arm %s missing" % label)
            continue
        if a.get("entry_lag") != ENTRY_LAG:
            probs.append("arm %s is not on entry_lag=%d" % (label, ENTRY_LAG))
        if not a.get("n_bars"):
            probs.append("arm %s has no bars" % label)
    if arms.get("delivery", {}).get("vol_target") != VOL_TARGET:
        probs.append("delivery arm is not the 8%% vol target")
    if arms.get("no_vt", {}).get("vol_target") is not None:
        probs.append("no_vt arm carries a vol target")
    verdict = face.get("verdict")
    if verdict not in VERDICTS:
        probs.append("verdict %r not in %s" % (verdict, VERDICTS))
    # the verdict must be what the rule says for the stored word
    word = ((face.get("words") or {}).get("delivery") or {}).get("pool_eq")
    want = cross_word(word, ((face.get("width_book") or {}).get("verdict")))
    if not join.get("ok"):
        want = "DELIVERY_UNADJUDICABLE"
    if verdict != want:
        probs.append("verdict %r but the stored word %r implies %r" % (verdict, word, want))
    # money column must be the pp at the stored capital (r2697: a rate must be spendable)
    mny = (((face.get("rolling") or {}).get("delivery") or {}).get("pool_eq") or {}).get("money") or {}
    m = (((face.get("rolling") or {}).get("delivery") or {}).get("pool_eq") or {}).get("metrics") or {}
    if m.get("median_pp") is not None:
        exp = m["median_pp"] / 100.0 * (mny.get("capital_cny") or 0.0)
        if abs((mny.get("median_pp_per_year_cny") or 0.0) - exp) > 0.02:
            probs.append("money column does not equal the pp at the stored capital")
    # the scale profile must cover every disjoint segment (r2702:量在同一级)
    prof = face.get("scale_profile") or {}
    segs = ((((face.get("rolling") or {}).get("delivery") or {}).get("pool_eq") or {})
            .get("disjoint") or {})
    if (prof.get("overall") or {}).get("mean_scale") is None:
        probs.append("scale profile has no overall reading")
    prof_rows = prof.get("segments") or []
    if len(prof_rows) != len(segs.get("rows") or []):
        probs.append("scale profile covers %d of %d disjoint segments"
                     % (len(prof_rows), len(segs.get("rows") or [])))
    for s in prof_rows:
        if (s.get("mean_scale") is None and s.get("n")):
            probs.append("segment %s..%s has rows but no mean scale" % (s.get("start"), s.get("end")))
        if s.get("mean_scale") is not None and not (0.0 <= s["mean_scale"] <= 1.0):
            probs.append("segment %s mean scale outside [0,1]" % s.get("start"))
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 1
    print("check ok: %s, delivery %s, %d windows, reproduction drift cagr %.1e"
          % (verdict, word, ((face["rolling"]["delivery"]["pool_eq"]["metrics"]) or {}).get("n_windows")
             or 0, join.get("cagr_drift") or 0.0))
    return 0


def selftest():
    errs = []
    ran = [0]

    def _chk(cond, label):
        ran[0] += 1
        if not cond:
            errs.append(label)

    # 1) cross word is mechanical
    _chk(cross_word("ARM_EDGE_THROUGHOUT", "WIDTH_IS_EDGE_LADDER_IS_NOT")
         == "DELIVERY_HOLDS_LIKE_THE_WIDTH_BOOK", "edge + width-edge must be HOLDS")
    _chk(cross_word("ARM_MIXED", "WIDTH_IS_EDGE_LADDER_IS_NOT")
         == "DELIVERY_SHAPE_DIFFERS_FROM_WIDTH", "mixed + width-edge must be DIFFERS")
    _chk(cross_word("ARM_IS_A_GIFT", "BOTH_HOLD_THROUGHOUT")
         == "DELIVERY_SHAPE_DIFFERS_FROM_WIDTH", "gift must never be HOLDS")
    _chk(cross_word("ARM_EDGE_THROUGHOUT", None) == "DELIVERY_UNADJUDICABLE",
         "no width verdict -> unadjudicable")
    _chk(cross_word(None, "BOTH_HOLD_THROUGHOUT") == "DELIVERY_UNADJUDICABLE",
         "no delivery word -> unadjudicable")
    _chk(cross_word("ARM_EDGE_THROUGHOUT", "MIXED_SHAPE")
         == "DELIVERY_SHAPE_DIFFERS_FROM_WIDTH",
         "width that does not hold cannot carry HOLDS")

    # 2) money column is a rate x capital, and reads in yuan not in pp
    _chk(money(1.0) == 200_000.0, "1pp of 20M must be 200,000 CNY")
    _chk(money(None) is None, "no pp -> no money")
    _chk(money(-2.0) == -400_000.0, "negative pp must print negative money")

    # 3) reproduction gate reads at published precision, not raw float
    ok = {"cagr": 0.1044, "sharpe": 1.027, "maxdd": -0.0986}
    _chk(join_face(ok, {"cagr": 0.1044, "sharpe": 1.027})["ok"],
         "an exact rebuild must join")
    _chk(not join_face({"cagr": 0.1054, "sharpe": 1.027},
                       {"cagr": 0.1044, "sharpe": 1.027})["ok"],
         "a 1e-3 absolute cagr drift must be refused (published precision is 4 dp)")
    _chk(not join_face({"cagr": 0.1044, "sharpe": 1.0283},
                       {"cagr": 0.1044, "sharpe": 1.027})["ok"],
         "a 0.0013 sharpe drift must be refused")
    _chk(join_face({"cagr": 0.1044, "sharpe": 1.0274},
                   {"cagr": 0.1044, "sharpe": 1.027})["ok"],
         "a 0.0004 sharpe difference is inside the published rounding and must join")

    # 4) the published caliber reader reads lag1, not the lag0 headline
    fake = {"runs": [{"label": "nobond_vt08",
                      "cagr": 0.1146, "sharpe": 1.129,
                      "caliber": {"entry_lag0_cagr": 0.1146, "entry_lag1_cagr": 0.1044,
                                  "entry_lag0_sharpe": 1.129, "entry_lag1_sharpe": 1.027,
                                  "entry_lag1_maxdd": -0.0986, "cagr_penalty_pp": 1.02}}]}
    got = published_caliber(fake)
    _chk(got and abs(got["cagr"] - 0.1044) < 1e-12, "reader must take entry_lag1_cagr")
    _chk(got and abs(got["sharpe"] - 1.027) < 1e-12, "reader must take entry_lag1_sharpe")
    _chk(published_caliber({}) is None, "no runs -> None")
    _chk(published_caliber({"runs": [{"label": "other"}]}) is None, "other arms -> None")

    # 5) the verdict must be gated by reproduction: a failed join cannot claim a shape
    join_bad = {"ok": False}
    word = "ARM_EDGE_THROUGHOUT"
    v = "DELIVERY_UNADJUDICABLE" if not join_bad["ok"] else cross_word(word, "BOTH_HOLD_THROUGHOUT")
    _chk(v == "DELIVERY_UNADJUDICABLE", "failed reproduction must withhold the verdict")

    # 6) the two arms differ in exactly one knob
    labels = [a for a, _ in ARMS]
    _chk(labels == ["delivery", "no_vt"], "arm order is part of the face")
    _chk(dict(ARMS)["delivery"] == VOL_TARGET and dict(ARMS)["no_vt"] is None,
         "the only difference between the arms is the vol target")

    # 7) the scale profile is clipped to its segment, and never reads an empty range as 1.0
    dg = [{"date": "2020-06-01", "scale": 0.4}, {"date": "2021-06-01", "scale": 0.6},
          {"date": "2023-06-01", "scale": 1.0}]
    a = mean_scale(dg, "2020-01-01", "2022-01-01")
    _chk(a["n"] == 2 and abs(a["mean_scale"] - 0.5) < 1e-12,
         "a segment must average only its own rows")
    _chk(a["min_scale"] == 0.4 and a["max_scale"] == 0.6, "min/max must follow the same clip")
    empty = mean_scale(dg, "2019-01-01", "2019-12-31")
    _chk(empty["n"] == 0 and empty["mean_scale"] is None,
         "an empty range must read None, not 0.0 and not 1.0")
    whole = mean_scale(dg)
    _chk(whole["n"] == 3 and abs(whole["mean_scale"] - 2.0 / 3.0) < 1e-4,
         "no range = the whole diag")

    # 7) the check can say STALE -- otherwise the chain never pays the refresh
    _chk("STALE" in (staleness_note("2026-12-09", "2026-12-11") or ""),
         "a face behind the panel's last bar must say STALE")
    _chk(staleness_note("2026-12-11", "2026-12-11") is None,
         "a face at the panel's last bar is not stale")
    _chk(staleness_note(None, "2026-12-11") is None
         and staleness_note("2026-12-11", None) is None,
         "an unknown on either side is not stale (it is unverified, a different word)")
    _chk(panel_bar(os.path.join(ROOT, "data", "daily", "_no_such_probe_.csv")) is None,
         "a missing ruler reads None, never a date")
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False,
                                     encoding="utf-8") as fh:
        fh.write("date,open,high,low,close,volume,amount\n"
                 "2026-12-10,1,1,1,1,1,1\n2026-12-11,1,1,1,1,1,1\n")
        tmp = fh.name
    try:
        _chk(panel_bar(tmp) == "2026-12-11", "the ruler is the last row's date")
    finally:
        os.unlink(tmp)

    if errs:
        print("selftest FAIL (%d):" % len(errs))
        for e in errs:
            print("  -", e)
        return 1
    print("selftest PASS (7 groups, %d checks)" % ran[0])
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run", choices=("run", "check", "selftest"))
    args = ap.parse_args()
    if args.cmd == "check":
        return check()
    if args.cmd == "selftest":
        return selftest()
    out = build()
    print(json.dumps({"verdict": out["verdict"],
                      "delivery_word": out["words"]["delivery"],
                      "join_ok": out["join"].get("ok"),
                      "cagr": out["arms"]["delivery"]["cagr"],
                      "sharpe": out["arms"]["delivery"]["sharpe"],
                      "elapsed_sec": out["elapsed_sec"]}, ensure_ascii=False))
    print(out["sentence"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
