"""Rolling 24-month excess shape -- is a book's concentrated excess an edge or a gift?

r2712/r2713 left two books with their excess concentrated in different years:
the width book N35_R20 in 2025+2026 (65.04% of its excess over pool equal
weight) and the ladder's target rung in 2022+2023 (95.21%).  A year gate can
only say "concentrated"; it cannot say whether that concentration survives
another window.  This face rolls a 24-month window over each book's excess
against two benchmarks and reads what a single whole-window number hides.

Pre-declared rules (read them before the numbers, not after):

  ARM_UNADJUDICABLE    fewer than MIN_WINDOWS windows, or a benchmark missing
  ARM_NO_EXCESS        the windows' excess sums to <= 0 -- there is no excess
                       to describe the shape of
  ARM_EDGE_THROUGHOUT  positive_share >= 0.70 and median > 0, and every
                       disjoint (non-overlapping) segment is positive
  ARM_IS_A_GIFT        positive_share <  0.50 and gift_concentration >= 0.50
  ARM_MIXED            otherwise

  The disjoint clause is r2605: overlapping windows are not independent
  evidence, so with three disjoint 24-month segments a rolling 100% positive
  share is still not "throughout" when one segment is negative.  Without it
  this face would call a book with one negative two-year stretch an edge.

  gift_concentration = sum of the best ceil(5% of windows) window excesses
                       divided by the sum of all window excesses; only read
                       when that sum is above GIFT_MIN_TOTAL_PP, because a
                       concentration of a rounding error is not a shape.

Cross-arm word (pool equal weight is the primary benchmark -- same cadence,
same cost; the index is the secondary reading):

  BOTH_HOLD_THROUGHOUT / BOTH_ARE_GIFTS /
  LADDER_HOLDS_WHERE_WIDTH_DOES_NOT / WIDTH_HOLDS_WHERE_LADDER_DOES_NOT /
  WIDTH_IS_EDGE_LADDER_IS_NOT / LADDER_IS_EDGE_WIDTH_IS_NOT /
  ONE_ARM_HAS_NO_EXCESS / MIXED_SHAPE / UNADJUDICABLE

  The two "IS_NOT" words are the case where one arm is positive in every
  rolling and disjoint window while the other arm's rolling share was high
  but one disjoint segment was negative (the r2605 downgrade).

The window is a rereading of the same curve at a different ruler, not a new
book: the two arms are rebuilt from the same panel, the same engine and the
same cost, and both have to reproduce their published faces before anything
is read (r1850 rule: the face proves it is the published book first).
"""

import argparse
import json
import math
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
import etf_walkforward_capacity as W               # noqa: E402  run_book / BOND_FREE / COST
import etf_book_year_gate_benchmark_ruler as BM    # noqa: E402  benchmark curves / published wide face
import etf_book_ladder_year_axis as LY             # noqa: E402  rebuild_ladder / join_published

SCHEMA = "etf-book-rolling-excess-shape/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_rolling_excess_shape.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_ROLLING_EXCESS_SHAPE.md")

CELL = "N35_R20"
N_HOLD = 35
REBAL = 20
COST = W.COST
START = W.START

WINDOW = 504               # 24 months x 21 bars -- the gate's "two years", rolled
STEP = 21                  # one month between window ends
LATE_CUT = "2025-01-01"    # early/late split; the date the two books disagree on
MIN_WINDOWS = 8
POS_EDGE = 0.70            # edge-throughout needs this many positive windows
POS_GIFT = 0.50            # a gift has fewer positive windows than this
GIFT_TOP = 0.05            # best 5% of windows
GIFT_LINE = 0.50           # and they carry at least half of the total excess
GIFT_MIN_TOTAL_PP = 1.0    # below this the shape is a rounding error
REPRO_TOL = 0.005          # relative drift read at published precision (r2533/r2708)
CAPITAL_TARGET = LY.CAPITAL_TARGET

VERDICTS = (
    "BOTH_HOLD_THROUGHOUT",
    "BOTH_ARE_GIFTS",
    "LADDER_HOLDS_WHERE_WIDTH_DOES_NOT",
    "WIDTH_HOLDS_WHERE_LADDER_DOES_NOT",
    "WIDTH_IS_EDGE_LADDER_IS_NOT",
    "LADDER_IS_EDGE_WIDTH_IS_NOT",
    "ONE_ARM_HAS_NO_EXCESS",
    "MIXED_SHAPE",
    "UNADJUDICABLE",
)

ARM_WORDS = ("ARM_EDGE_THROUGHOUT", "ARM_IS_A_GIFT", "ARM_MIXED",
             "ARM_NO_EXCESS", "ARM_UNADJUDICABLE")


# ---------------------------------------------------------------- small pieces

def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _r(x, n=6):
    return None if x is None else round(float(x), n)


def window_ends(n_bars, window=WINDOW, step=STEP):
    """Index of the last bar of each rolling window (window starts at 0)."""
    if n_bars < window or step <= 0:
        return []
    return list(range(window - 1, n_bars, step))


def annualise(growth, window=WINDOW):
    """Window total growth -> yearly rate; None when the series went non-positive."""
    if growth is None or growth <= -1.0:
        return None
    return (1.0 + float(growth)) ** (252.0 / window) - 1.0


def rolling_rows(book, bench, window=WINDOW, step=STEP):
    """One row per window end: both annualised returns and their difference (pp)."""
    df = pd.DataFrame({"book": book, "bench": bench}).dropna()
    if len(df) < window:
        return []
    idx = df.index
    bv = df["book"].to_numpy(dtype=float)
    mv = df["bench"].to_numpy(dtype=float)
    rows = []
    for e in window_ends(len(df), window, step):
        i0 = e - window + 1
        gb = bv[e] / bv[i0] - 1.0 if bv[i0] > 0 else None
        gm = mv[e] / mv[i0] - 1.0 if mv[i0] > 0 else None
        ab = annualise(gb, window)
        am = annualise(gm, window)
        rows.append({
            "start": str(idx[i0].date()),
            "end": str(idx[e].date()),
            "book_ann_pp": _r(ab * 100.0, 4) if ab is not None else None,
            "bench_ann_pp": _r(am * 100.0, 4) if am is not None else None,
            "excess_pp": _r((ab - am) * 100.0, 4)
                         if (ab is not None and am is not None) else None,
        })
    return rows


def disjoint_rows(book, bench, window=WINDOW):
    """Non-overlapping windows -- the independent evidence, not the rolling count.

    r2605's rule: n windows that overlap are not n pieces of evidence.  A
    1680-bar panel holds about three disjoint 24-month segments, so the
    positive share over 57 rolling windows has to be read next to this.
    """
    df = pd.DataFrame({"book": book, "bench": bench}).dropna()
    if len(df) < window:
        return []
    idx = df.index
    bv = df["book"].to_numpy(dtype=float)
    mv = df["bench"].to_numpy(dtype=float)
    rows = []
    for e in range(window - 1, len(df), window):
        i0 = e - window + 1
        gb = bv[e] / bv[i0] - 1.0 if bv[i0] > 0 else None
        gm = mv[e] / mv[i0] - 1.0 if mv[i0] > 0 else None
        ab = annualise(gb, window)
        am = annualise(gm, window)
        rows.append({
            "start": str(idx[i0].date()),
            "end": str(idx[e].date()),
            "excess_pp": _r((ab - am) * 100.0, 4)
                         if (ab is not None and am is not None) else None,
        })
    return rows


def shape_metrics(rows, late_cut=LATE_CUT):
    """The readings a whole-window spread cannot show."""
    vals = [(r["end"], r["excess_pp"]) for r in rows if r.get("excess_pp") is not None]
    empty = {"n_windows": 0, "positive_share": None, "median_pp": None,
             "worst_pp": None, "best_pp": None, "last_pp": None, "total_pp": None,
             "gift_top_k": None, "gift_concentration": None,
             "longest_positive_run": None,
             "early_n": 0, "late_n": 0,
             "early_median_pp": None, "late_median_pp": None}
    if not vals:
        return empty
    xs = [v for _, v in vals]
    n = len(xs)
    total = float(sum(xs))
    k = max(1, int(math.ceil(n * GIFT_TOP)))
    best = float(sum(sorted(xs, reverse=True)[:k]))
    gift = (best / total) if (total > GIFT_MIN_TOTAL_PP and k < n) else None
    run = best_run = 0
    for v in xs:
        run = run + 1 if v > 0 else 0
        best_run = max(best_run, run)
    early = [v for d, v in vals if d < late_cut]
    late = [v for d, v in vals if d >= late_cut]
    return {
        "n_windows": n,
        "positive_share": _r(sum(1 for v in xs if v > 0) / n, 4),
        "median_pp": _r(float(np.median(xs)), 4),
        "worst_pp": _r(min(xs), 4),
        "best_pp": _r(max(xs), 4),
        "last_pp": _r(xs[-1], 4),
        "total_pp": _r(total, 4),
        "gift_top_k": k,
        "gift_concentration": _r(gift, 4) if gift is not None else None,
        "longest_positive_run": best_run,
        "early_n": len(early),
        "late_n": len(late),
        "early_median_pp": _r(float(np.median(early)), 4) if early else None,
        "late_median_pp": _r(float(np.median(late)), 4) if late else None,
    }


def arm_word(m, disjoint=None):
    """The pre-declared per-arm rule, mechanical.

    `disjoint` is the non-overlapping segment read (r2605).  When supplied,
    ARM_EDGE_THROUGHOUT additionally requires every segment to be positive;
    the rolling positive share alone cannot carry the word "throughout".
    """
    if not m or (m.get("n_windows") or 0) < MIN_WINDOWS:
        return "ARM_UNADJUDICABLE"
    if (m.get("total_pp") or 0.0) <= 0.0:
        return "ARM_NO_EXCESS"
    if (m.get("positive_share") or 0.0) >= POS_EDGE and (m.get("median_pp") or 0.0) > 0.0:
        if disjoint and disjoint.get("n"):
            if (disjoint.get("positive") or 0) < disjoint["n"]:
                return "ARM_MIXED"
        return "ARM_EDGE_THROUGHOUT"
    if ((m.get("positive_share") or 0.0) < POS_GIFT
            and (m.get("gift_concentration") or 0.0) >= GIFT_LINE):
        return "ARM_IS_A_GIFT"
    return "ARM_MIXED"


def cross_word(width_word, ladder_word, width_raw=None, ladder_raw=None):
    """The cross-arm rule, mechanical. Arguments are (width, ladder).

    width_raw / ladder_raw are the rolling-only words before the r2605
    disjoint downgrade; they are only consulted to name the downgrade case.
    """
    if width_word is None or ladder_word is None:
        return "UNADJUDICABLE"
    if "ARM_UNADJUDICABLE" in (width_word, ladder_word):
        return "UNADJUDICABLE"
    if "ARM_NO_EXCESS" in (width_word, ladder_word):
        return "ONE_ARM_HAS_NO_EXCESS"
    if width_word == ladder_word == "ARM_EDGE_THROUGHOUT":
        return "BOTH_HOLD_THROUGHOUT"
    if width_word == ladder_word == "ARM_IS_A_GIFT":
        return "BOTH_ARE_GIFTS"
    if width_word == "ARM_IS_A_GIFT" and ladder_word == "ARM_EDGE_THROUGHOUT":
        return "LADDER_HOLDS_WHERE_WIDTH_DOES_NOT"
    if ladder_word == "ARM_IS_A_GIFT" and width_word == "ARM_EDGE_THROUGHOUT":
        return "WIDTH_HOLDS_WHERE_LADDER_DOES_NOT"
    if (width_word == "ARM_EDGE_THROUGHOUT" and ladder_word == "ARM_MIXED"
            and ladder_raw == "ARM_EDGE_THROUGHOUT"):
        return "WIDTH_IS_EDGE_LADDER_IS_NOT"
    if (ladder_word == "ARM_EDGE_THROUGHOUT" and width_word == "ARM_MIXED"
            and width_raw == "ARM_EDGE_THROUGHOUT"):
        return "LADDER_IS_EDGE_WIDTH_IS_NOT"
    return "MIXED_SHAPE"


def target_rung(rungs, target=CAPITAL_TARGET):
    """First rung whose own ceiling reaches the floor (r2713's two-key read)."""
    for r in rungs or []:
        c = r.get("strict_ceiling_cny")
        if c is None:
            c = r.get("ceiling_cny")
        if (c or 0) >= target:
            out = dict(r)
            out["ceiling_cny"] = c
            return out
    return None


def by_year(rows):
    """Per calendar year (of the window end): count, positive count, median excess."""
    buckets = {}
    for r in rows:
        if r.get("excess_pp") is None:
            continue
        y = r["end"][:4]
        buckets.setdefault(y, []).append(r["excess_pp"])
    out = {}
    for y in sorted(buckets):
        xs = buckets[y]
        out[y] = {"n": len(xs),
                  "positive": sum(1 for v in xs if v > 0),
                  "median_pp": _r(float(np.median(xs)), 4),
                  "worst_pp": _r(min(xs), 4),
                  "best_pp": _r(max(xs), 4)}
    return out


# ---------------------------------------------------------------- build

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
        cls_cols = {c: cls[c] for c in cols}
    else:
        close, openp, amt, score, cls_cols = panel

    bar = str(close.index[-1].date())

    # 1) the width book, on the production engine
    ser_w, _ = W.run_book(close, openp, amt, score, REBAL, N_HOLD)
    m_w = A.stats2(ser_w, "full")

    # 2) the ladder, keeping each rung's own curve
    lad = LY.rebuild_ladder(panel=(close, openp, amt, score, cls_cols),
                            return_series=True)
    join_l = LY.join_published(lad["rungs"], LY._read_json(LY.LADDER) or {})
    tgt = target_rung(lad["rungs"])
    ser_l = lad["series"][tgt["rung"]] if tgt else None

    # 3) reproduction of the width book against its published face
    wide = _read_json(BM.WIDE) or {}
    cell = next((c for c in (wide.get("cells") or []) if c.get("cell") == CELL), None)
    if cell is None or m_w.get("cagr") is None:
        join_w = {"ok": False, "why": "published wide face or rerun missing"}
    else:
        d_cagr = abs(float(m_w["cagr"]) - float(cell["cagr"]))
        d_sharpe = abs(float(m_w["sharpe"]) - float(cell["sharpe"]))
        join_w = {"ok": bool(d_cagr <= REPRO_TOL and d_sharpe <= REPRO_TOL),
                  "cell": CELL, "tol": REPRO_TOL,
                  "cagr_published": cell.get("cagr"), "cagr_rerun": _r(m_w["cagr"]),
                  "cagr_pub_drift": _r(d_cagr),
                  "sharpe_published": cell.get("sharpe"), "sharpe_rerun": _r(m_w["sharpe"]),
                  "sharpe_pub_drift": _r(d_sharpe)}

    # 4) the two benchmark curves (same cadence, same cost, same start)
    ser_eq, turns = BM.run_equal_weight(close, openp, amt)
    ser_hs = BM.run_single(openp, BM.MARKET_SYM)

    # 5) rolling readings: two arms x two benchmarks
    rolling, words, raws = {}, {}, {}
    for arm_name, ser in (("width", ser_w), ("ladder", ser_l)):
        if ser is None or len(ser) == 0:
            rolling[arm_name] = None
            words[arm_name] = {"pool_eq": None, "hs300": None}
            raws[arm_name] = {"pool_eq": None, "hs300": None}
            continue
        arm = {}
        for bench_name, bs in (("pool_eq", ser_eq), ("hs300", ser_hs)):
            if bs is None or len(bs) == 0:
                arm[bench_name] = {"metrics": None, "word": "ARM_UNADJUDICABLE",
                                   "word_raw": "ARM_UNADJUDICABLE",
                                   "windows": [], "years": {}, "disjoint": {}}
                continue
            rows = rolling_rows(ser, bs)
            m = shape_metrics(rows)
            drows = disjoint_rows(ser, bs)
            dj = {"rows": drows, "n": len(drows),
                  "positive": sum(1 for r in drows
                                  if (r.get("excess_pp") or 0.0) > 0.0)}
            arm[bench_name] = {
                "metrics": m, "word": arm_word(m, dj), "word_raw": arm_word(m),
                "windows": rows, "years": by_year(rows), "disjoint": dj,
            }
        rolling[arm_name] = arm
        words[arm_name] = {k: v.get("word") for k, v in arm.items()}
        raws[arm_name] = {k: v.get("word_raw") for k, v in arm.items()}

    verdict = cross_word(words["width"].get("pool_eq"), words["ladder"].get("pool_eq"),
                         raws["width"].get("pool_eq"), raws["ladder"].get("pool_eq"))
    verdict_hs = cross_word(words["width"].get("hs300"), words["ladder"].get("hs300"),
                            raws["width"].get("hs300"), raws["ladder"].get("hs300"))

    out = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "params": {"cell": CELL, "n_hold": N_HOLD, "rebal": REBAL, "cost": COST,
                   "start": START, "window_bars": WINDOW, "step_bars": STEP,
                   "window_years": round(WINDOW / 252.0, 3),
                   "late_cut": LATE_CUT, "min_windows": MIN_WINDOWS,
                   "pos_edge": POS_EDGE, "pos_gift": POS_GIFT,
                   "gift_top": GIFT_TOP, "gift_line": GIFT_LINE,
                   "gift_min_total_pp": GIFT_MIN_TOTAL_PP,
                   "repro_tol": REPRO_TOL, "market_sym": BM.MARKET_SYM},
        "panel": {"flips_repaired": flips, "last_bar": bar,
                  "n_names": int(close.shape[1])},
        "join": {"width": join_w, "ladder": join_l},
        "arms": {
            "width": {"name": CELL, "cagr": _r(m_w.get("cagr")),
                      "sharpe": _r(m_w.get("sharpe")),
                      "maxdd": _r(m_w.get("maxdd")),
                      "n_bars": int(len(ser_w))},
            "ladder": ({"name": "rung %s" % tgt.get("rung"),
                        "rung": tgt.get("rung"),
                        "ceiling_cny": tgt.get("ceiling_cny"),
                        "n_names": tgt.get("n_names"),
                        "leg_dropped": tgt.get("leg_dropped"),
                        "n_bars": int(len(ser_l))} if tgt else None),
        },
        "bench": {
            "pool_eq": {"n_bars": int(len(ser_eq)) if ser_eq is not None else 0,
                        "n_turn_rows": len(turns)},
            "hs300": {"n_bars": int(len(ser_hs)) if ser_hs is not None else 0},
        },
        "rolling": rolling,
        "words": words,
        "words_raw": raws,
        "verdict": verdict,
        "verdict_hs300": verdict_hs,
        "bench_agreement": bool(verdict == verdict_hs),
        "elapsed_sec": _r((datetime.now() - t0).total_seconds(), 2),
    }
    out["sentences"] = sentences(out)
    out["sentence"] = out["sentences"][0]

    with open(RESULT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return out


# ---------------------------------------------------------------- sentences

def _arm_line(name, word, m):
    if not m:
        return "%s：窗口不足或基准缺失，读不出。" % name
    share = m.get("positive_share")
    med = m.get("median_pp")
    gift = m.get("gift_concentration")
    k = m.get("gift_top_k")
    total = m.get("total_pp")
    head = "%s：%d 个窗口里 %.0f%% 为正、中位 %+.2fpp、合计 %+.1fpp" % (
        name, m.get("n_windows") or 0, 100.0 * (share or 0.0),
        med or 0.0, total or 0.0)
    if gift is not None:
        head += "，最好的 %d 个窗口占合计 %.0f%%" % (k or 0, 100.0 * gift)
    return head + " -> %s。" % word


def sentences(p):
    v = p.get("verdict")
    w = (p.get("rolling") or {}).get("width") or {}
    l = (p.get("rolling") or {}).get("ladder") or {}
    we = (w.get("pool_eq") or {}).get("metrics")
    le = (l.get("pool_eq") or {}).get("metrics")
    out = []
    if v == "BOTH_ARE_GIFTS":
        out.append("两条路的超额都只在少数窗口里出现：" +
                   _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we) +
                   _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le) +
                   "这份超额当年度预算花不出去。")
    elif v == "LADDER_HOLDS_WHERE_WIDTH_DOES_NOT":
        out.append("梯子的超额在多数窗口为正，宽度的超额只在少数窗口为正：" +
                   _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we) +
                   _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le) +
                   "两条路的「集中」不是同一件事。")
    elif v == "WIDTH_HOLDS_WHERE_LADDER_DOES_NOT":
        out.append("宽度的超额在多数窗口为正，梯子的超额只在少数窗口为正：" +
                   _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we) +
                   _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le) +
                   "两条路的「集中」不是同一件事。")
    elif v == "WIDTH_IS_EDGE_LADDER_IS_NOT":
        wd = ((w.get("pool_eq") or {}).get("disjoint") or {})
        ld = ((l.get("pool_eq") or {}).get("disjoint") or {})
        out.append("宽度书的超额在每个不重叠两年段里都为正（%d/%d），梯子只有 %d/%d 段为正："
                   % (wd.get("positive") or 0, wd.get("n") or 0,
                      ld.get("positive") or 0, ld.get("n") or 0)
                   + _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we)
                   + _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le)
                   + "梯子的超额不是从头就有的，它集中在 2022 年之后的那几个窗口。")
    elif v == "LADDER_IS_EDGE_WIDTH_IS_NOT":
        wd = ((w.get("pool_eq") or {}).get("disjoint") or {})
        ld = ((l.get("pool_eq") or {}).get("disjoint") or {})
        out.append("梯子的超额在每个不重叠两年段里都为正（%d/%d），宽度只有 %d/%d 段为正："
                   % (ld.get("positive") or 0, ld.get("n") or 0,
                      wd.get("positive") or 0, wd.get("n") or 0)
                   + _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we)
                   + _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le)
                   + "宽度的超额不是从头就有的，它集中在某几个窗口。")
    elif v == "BOTH_HOLD_THROUGHOUT":
        out.append("两条路的超额在七成以上窗口都为正：" +
                   _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we) +
                   _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le) +
                   "单窗口的集中度只是节奏，不是礼物。")
    elif v == "ONE_ARM_HAS_NO_EXCESS":
        out.append("至少一条路在滚动窗口上没有正值超额：" +
                   _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we) +
                   _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le) +
                   "先解决「有没有超额」，再谈集中。")
    elif v == "MIXED_SHAPE":
        out.append("两条路的超额形状都不极端：" +
                   _arm_line("宽度书", (w.get("pool_eq") or {}).get("word"), we) +
                   _arm_line("梯子目标档", (l.get("pool_eq") or {}).get("word"), le) +
                   "既不是全程常态、也不是只靠少数窗口。")
    else:
        out.append("复现门或窗口数不足，本面不出形状判词。")

    if not p.get("bench_agreement"):
        out.append("换成 510300 作基准时结论词不同（%s vs %s）——"
                   "两条基准对「超额从哪来」的回答不一致，读的时候带上这一句。"
                   % (p.get("verdict"), p.get("verdict_hs300")))

    # r2605: the rolling count is not the evidence count
    d_parts = []
    for arm, label in (("width", "宽度书"), ("ladder", "梯子目标档")):
        dj = ((((p.get("rolling") or {}).get(arm) or {}).get("pool_eq")) or {}).get("disjoint")
        if dj and dj.get("n"):
            d_parts.append("%s %d 个不重叠两年段里 %d 个为正"
                           % (label, dj["n"], dj.get("positive") or 0))
    n_win = (((((p.get("rolling") or {}).get("width") or {}).get("pool_eq")) or {})
             .get("metrics") or {}).get("n_windows")
    if d_parts and n_win:
        out.append("窗口高度重叠：%d 个滚动两年窗口并不是 %d 份独立证据——"
                   "同一段 bar 被二十多个窗口重复读；把不重叠的两年段单独切开，%s。"
                   % (n_win, n_win, "；".join(d_parts)))

    if we and we.get("early_median_pp") is not None and we.get("late_median_pp") is not None:
        out.append("宽度的早晚段拆开：2025 年以前的窗口里超额中位 %+.2fpp（%d 窗），"
                   "2025 年起的窗口 %+.2fpp（%d 窗）。"
                   % (we["early_median_pp"], we["early_n"],
                      we["late_median_pp"], we["late_n"]))
    if le and le.get("early_median_pp") is not None and le.get("late_median_pp") is not None:
        out.append("梯子的早晚段拆开：2025 年以前 %+.2fpp（%d 窗），2025 年起 %+.2fpp（%d 窗）。"
                   % (le["early_median_pp"], le["early_n"],
                      le["late_median_pp"], le["late_n"]))
    return out


# ---------------------------------------------------------------- check

def check():
    if not os.path.exists(RESULT):
        print("CHECK FAILED: result face missing")
        return 2
    d = _read_json(RESULT) or {}
    errs = []
    if d.get("schema") != SCHEMA:
        errs.append("schema")
    for key in ("width", "ladder"):
        j = ((d.get("join") or {}).get(key)) or {}
        if not j.get("ok"):
            errs.append("%s join not ok: %r" % (key, j.get("why")))
    if d.get("verdict") not in VERDICTS:
        errs.append("verdict not declared: %s" % d.get("verdict"))
    rolling = d.get("rolling") or {}
    for arm in ("width", "ladder"):
        face = rolling.get(arm)
        if not face:
            errs.append("%s rolling missing" % arm)
            continue
        for bench in ("pool_eq", "hs300"):
            cell = face.get(bench) or {}
            rows = cell.get("windows") or []
            m_saved = cell.get("metrics") or {}
            m_now = shape_metrics(rows, (d.get("params") or {}).get("late_cut", LATE_CUT))
            for k in ("n_windows", "positive_share", "median_pp", "total_pp",
                      "gift_concentration"):
                if m_now.get(k) != m_saved.get(k):
                    errs.append("%s/%s %s drift: %r vs %r"
                                % (arm, bench, k, m_saved.get(k), m_now.get(k)))
            if arm_word(m_now, cell.get("disjoint")) != cell.get("word"):
                errs.append("%s/%s word drift: %s vs %s"
                            % (arm, bench, cell.get("word"),
                               arm_word(m_now, cell.get("disjoint"))))
            # the year table must be derived from the same windows
            if by_year(rows) != (cell.get("years") or {}):
                errs.append("%s/%s year buckets drift" % (arm, bench))
            # the disjoint segment (the independent evidence) must agree with itself
            dj = cell.get("disjoint") or {}
            drows = dj.get("rows") or []
            if dj.get("n") != len(drows):
                errs.append("%s/%s disjoint n drift" % (arm, bench))
            if (dj.get("positive") or 0) != sum(1 for r in drows
                                                if (r.get("excess_pp") or 0.0) > 0.0):
                errs.append("%s/%s disjoint positive drift" % (arm, bench))
    # the cross word must be recomputable from the stored per-arm words
    words = d.get("words") or {}
    raws = d.get("words_raw") or {}
    expect = cross_word((words.get("width") or {}).get("pool_eq"),
                        (words.get("ladder") or {}).get("pool_eq"),
                        (raws.get("width") or {}).get("pool_eq"),
                        (raws.get("ladder") or {}).get("pool_eq"))
    if expect != d.get("verdict"):
        errs.append("verdict drift: %s vs %s" % (d.get("verdict"), expect))
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    we = (((rolling.get("width") or {}).get("pool_eq") or {}).get("metrics") or {})
    le = (((rolling.get("ladder") or {}).get("pool_eq") or {}).get("metrics") or {})
    print("CHECK OK verdict=%s width_pos=%s/%s ladder_pos=%s/%s windows=%s"
          % (d.get("verdict"),
             we.get("positive_share"), we.get("n_windows"),
             le.get("positive_share"), le.get("n_windows"),
             we.get("n_windows")))
    return 0


# ---------------------------------------------------------------- render

def _fmt(v, nd=2, plus=True):
    if v is None:
        return "n/a"
    return ("%+.*f" if plus else "%.*f") % (nd, v)


def render():
    if not os.path.exists(RESULT):
        print("no result face; run first")
        return 2
    d = _read_json(RESULT) or {}
    rolling = d.get("rolling") or {}
    L = []
    A_ = L.append
    A_("# 两条路的超额：是常态还是一顿饭（r2714）")
    A_("")
    A_("> 判词：**%s** ｜ 证据截止：%s ｜ 窗口：%s 根 bar（约 %.1f 年），步长 %s 根 bar"
      % (d.get("verdict"), d.get("evidence_cutoff"),
         (d.get("params") or {}).get("window_bars"),
         float((d.get("params") or {}).get("window_years") or 0.0),
         (d.get("params") or {}).get("step_bars")))
    A_("")
    for s in d.get("sentences") or []:
        A_(s)
        A_("")
    A_("## 一、总表（每个窗口里：书年化 − 基准年化）")
    A_("")
    A_("| 路 | 基准 | 窗口数 | 正超额窗口 | 中位 | 最差 | 最好 | 最后窗口 | 最好的 k 个窗口占合计 | 最长连续正窗 | 判词 |")
    A_("|---|---|---|---|---|---|---|---|---|---|---|")
    for arm, label in (("width", "宽度书 " + CELL), ("ladder", "梯子目标档")):
        for bench, blabel in (("pool_eq", "同池等权"), ("hs300", "510300")):
            cell = ((rolling.get(arm) or {}).get(bench)) or {}
            m = cell.get("metrics") or {}
            gift = m.get("gift_concentration")
            A_("| %s | %s | %s | %s%% | %s | %s | %s | %s | %s | %s | %s |" % (
                label, blabel, m.get("n_windows"),
                _fmt(100.0 * m["positive_share"], 0, plus=False)
                if m.get("positive_share") is not None else "n/a",
                _fmt(m.get("median_pp")), _fmt(m.get("worst_pp")),
                _fmt(m.get("best_pp")), _fmt(m.get("last_pp")),
                ("%.0f%%（k=%s）" % (100.0 * gift, m.get("gift_top_k")))
                if gift is not None else "n/a",
                m.get("longest_positive_run"),
                cell.get("word") if cell.get("word") == cell.get("word_raw")
                else "%s（只看滚动窗口是 %s）" % (cell.get("word"), cell.get("word_raw"))))
    A_("")
    A_("读法：中位是「随便挑一个两年窗口，超额大概多少」；最后窗口是「今天回头看两年」。"
      "两个数差得远，说明这份超额靠的是窗子挑在哪，不是一直都在。")
    A_("")
    A_("## 二、早段 vs 晚段（以 %s 为界）" % (d.get("params") or {}).get("late_cut"))
    A_("")
    A_("| 路 | 基准 | 早段窗口 | 早段中位 | 晚段窗口 | 晚段中位 |")
    A_("|---|---|---|---|---|---|")
    for arm, label in (("width", "宽度书"), ("ladder", "梯子目标档")):
        for bench, blabel in (("pool_eq", "同池等权"), ("hs300", "510300")):
            m = ((((rolling.get(arm) or {}).get(bench)) or {}).get("metrics")) or {}
            A_("| %s | %s | %s | %s | %s | %s |" % (
                label, blabel, m.get("early_n"), _fmt(m.get("early_median_pp")),
                m.get("late_n"), _fmt(m.get("late_median_pp"))))
    A_("")
    A_("## 三、按窗口末年份（每年窗口的超额中位数，pp）")
    A_("")
    years = sorted({y for arm in ("width", "ladder")
                    for bench in ("pool_eq", "hs300")
                    for y in ((((rolling.get(arm) or {}).get(bench)) or {}).get("years") or {})})
    A_("| 年 | 宽度·等权 | 宽度·300 | 梯子·等权 | 梯子·300 |")
    A_("|---|---|---|---|---|")
    for y in years:
        cells = []
        for arm in ("width", "ladder"):
            for bench in ("pool_eq", "hs300"):
                row = ((((rolling.get(arm) or {}).get(bench)) or {}).get("years") or {}).get(y)
                cells.append(_fmt(row.get("median_pp")) if row else "n/a")
        A_("| %s | %s | %s | %s | %s |" % (y, cells[0], cells[1], cells[2], cells[3]))
    A_("")
    A_("## 四、最近六个窗口（宽度书·同池等权）")
    A_("")
    rows = ((((rolling.get("width") or {}).get("pool_eq")) or {}).get("windows")) or []
    A_("| 起点 | 终点 | 书年化 | 基准年化 | 超额 |")
    A_("|---|---|---|---|---|")
    for r in rows[-6:]:
        A_("| %s | %s | %s | %s | %s |" % (
            r.get("start"), r.get("end"), _fmt(r.get("book_ann_pp")),
            _fmt(r.get("bench_ann_pp")), _fmt(r.get("excess_pp"))))
    A_("")
    A_("## 五、不重叠的两年段（有效独立样本，r2605）")
    A_("")
    n_win = (((((rolling.get("width") or {}).get("pool_eq")) or {})
              .get("metrics") or {})).get("n_windows")
    A_("滚动窗口高度重叠，%s 个窗口不是 %s 份独立证据；这一节把时间轴按整段切开，"
      "每段只读一次。" % (n_win, n_win))
    A_("")
    A_("| 路 | 基准 | 段 | 区间 | 超额(pp) | 符号 |")
    A_("|---|---|---|---|---|---|")
    for arm, label in (("width", "宽度书"), ("ladder", "梯子目标档")):
        for bench, blabel in (("pool_eq", "同池等权"), ("hs300", "510300")):
            dj = ((((rolling.get(arm) or {}).get(bench)) or {}).get("disjoint")) or {}
            for r in dj.get("rows") or []:
                ex = r.get("excess_pp")
                A_("| %s | %s | %s | %s → %s | %s | %s |" % (
                    label, blabel, (r.get("start") or "")[:4],
                    r.get("start"), r.get("end"), _fmt(ex),
                    "n/a" if ex is None else ("正" if ex > 0 else "负")))
    A_("")
    A_("## 读法三条（先看再引用）")
    A_("")
    A_("1. 滚动窗口是同一段历史的另一种尺子：窗口只读盘上已有的 bar，不预测、不择时。")
    A_("2. 判词只回答「超额在时间上怎么分布」，不回答「未来还有没有」——"
      "前者可测，后者要新的样本外。")
    A_("3. 两条路的判词不一致时，先看它的超额来自哪里（选股还是防守），"
      "再看窗口：防守型超额天然在下跌窗口出现，选股型超额天然在上涨窗口出现。")
    A_("")
    A_("## 这一面不做什么")
    A_("")
    A_("- 不改冻结年门、不改引擎、不改成本口径，不把滚动读数当成新判据；")
    A_("- 不重排数据选窗口：同一个起点、同一个窗口、同一个步长；")
    A_("- 不把「最近窗口好看」当成持续性的证据。")
    A_("")
    md = "\n".join(L) + "\n"
    with open(MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    print("wrote %s (%d bytes)" % (MD, len(md.encode("utf-8"))))
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    legs = 0
    # L1 window ends: first window ends at window-1, then every step
    assert window_ends(10, 4, 3) == [3, 6, 9], window_ends(10, 4, 3)
    assert window_ends(3, 4, 3) == [] and window_ends(10, 4, 0) == []
    legs += 1

    # L2 annualisation: 21% over 504 bars is 10%/yr, not 21%/yr
    assert abs(annualise(0.21, 504) - 0.10) < 1e-12
    assert abs(annualise(0.0, 504)) < 1e-12
    assert annualise(-1.0, 504) is None and annualise(-1.5, 504) is None
    legs += 1

    # L3 identical curves: every window's excess is exactly zero
    idx = pd.date_range("2020-01-01", periods=80, freq="B")
    flat = pd.Series(np.linspace(1.0, 1.8, len(idx)), index=idx)
    rows = rolling_rows(flat, flat, window=20, step=10)
    assert len(rows) == len(window_ends(len(idx), 20, 10)) == 7
    assert all(r["excess_pp"] == 0.0 for r in rows), rows[:2]
    legs += 1

    # L4 a book that compounds at a constant premium over the benchmark has a
    # constant positive excess. Both legs have to be geometric: a linear ramp
    # does not keep a constant ratio across windows.
    base = pd.Series(np.exp(np.arange(len(idx)) / 100.0), index=idx)
    book = pd.Series(np.exp(np.arange(len(idx)) / 50.0), index=idx)
    rows = rolling_rows(book, base, window=20, step=10)
    first = {round(r["excess_pp"], 9) for r in rows}
    assert len(first) == 1 and next(iter(first)) > 0, first
    legs += 1

    # L5 the three arm words
    def m(pos, med, total, gift):
        return {"n_windows": 30, "positive_share": pos, "median_pp": med,
                "total_pp": total, "gift_concentration": gift}
    assert arm_word(m(0.80, 1.0, 30.0, 0.30)) == "ARM_EDGE_THROUGHOUT"
    assert arm_word(m(0.30, -0.5, 10.0, 0.70)) == "ARM_IS_A_GIFT"
    assert arm_word(m(0.60, 0.5, 10.0, 0.60)) == "ARM_MIXED"
    assert arm_word(m(0.80, 1.0, -2.0, None)) == "ARM_NO_EXCESS"
    # an unread gift share cannot become a gift on its own
    assert arm_word(m(0.55, 1.0, 10.0, None)) == "ARM_MIXED"
    legs += 1

    # L6 fewer than MIN_WINDOWS windows is unadjuticable even if all positive
    assert arm_word({"n_windows": MIN_WINDOWS - 1, "positive_share": 1.0,
                     "median_pp": 5.0, "total_pp": 20.0, "gift_concentration": 0.1}) \
        == "ARM_UNADJUDICABLE"
    assert arm_word(None) == "ARM_UNADJUDICABLE"
    legs += 1

    # L7 gift share is not read on a rounding error, nor over all windows
    idx2 = pd.date_range("2021-01-01", periods=60, freq="B")
    tiny = pd.Series(np.linspace(1.0, 1.00001, len(idx2)), index=idx2)
    rows = rolling_rows(tiny, pd.Series(1.0, index=idx2), window=20, step=1)
    mm = shape_metrics(rows)
    assert mm["total_pp"] < GIFT_MIN_TOTAL_PP and mm["gift_concentration"] is None, mm
    assert shape_metrics([])["n_windows"] == 0
    legs += 1

    # L8 cross words, all branches
    assert cross_word("ARM_IS_A_GIFT", "ARM_IS_A_GIFT") == "BOTH_ARE_GIFTS"
    assert cross_word("ARM_IS_A_GIFT", "ARM_EDGE_THROUGHOUT") \
        == "LADDER_HOLDS_WHERE_WIDTH_DOES_NOT"
    assert cross_word("ARM_EDGE_THROUGHOUT", "ARM_IS_A_GIFT") \
        == "WIDTH_HOLDS_WHERE_LADDER_DOES_NOT"
    assert cross_word("ARM_EDGE_THROUGHOUT", "ARM_EDGE_THROUGHOUT") \
        == "BOTH_HOLD_THROUGHOUT"
    assert cross_word("ARM_NO_EXCESS", "ARM_EDGE_THROUGHOUT") == "ONE_ARM_HAS_NO_EXCESS"
    assert cross_word("ARM_MIXED", "ARM_MIXED") == "MIXED_SHAPE"
    assert cross_word(None, "ARM_MIXED") == "UNADJUDICABLE"
    # the downgrade words need a raw EDGE behind the MIXED
    assert cross_word("ARM_EDGE_THROUGHOUT", "ARM_MIXED",
                      "ARM_EDGE_THROUGHOUT", "ARM_EDGE_THROUGHOUT") \
        == "WIDTH_IS_EDGE_LADDER_IS_NOT"
    assert cross_word("ARM_MIXED", "ARM_EDGE_THROUGHOUT",
                      "ARM_EDGE_THROUGHOUT", "ARM_EDGE_THROUGHOUT") \
        == "LADDER_IS_EDGE_WIDTH_IS_NOT"
    assert cross_word("ARM_EDGE_THROUGHOUT", "ARM_MIXED") == "MIXED_SHAPE"
    legs += 1

    # L9 early/late split reads the window end, not the window start
    rows = [{"end": "2024-12-31", "excess_pp": -1.0},
            {"end": "2025-01-01", "excess_pp": 2.0},
            {"end": "2025-02-01", "excess_pp": 4.0}]
    mm = shape_metrics(rows, late_cut="2025-01-01")
    assert mm["early_n"] == 1 and mm["late_n"] == 2, mm
    assert mm["early_median_pp"] == -1.0 and mm["late_median_pp"] == 3.0
    legs += 1

    # L10 longest positive run counts consecutive positive windows
    rows = [{"end": "2025-01-0%d" % i, "excess_pp": v}
            for i, v in enumerate([1.0, 2.0, -1.0, 3.0, 4.0, 5.0], start=1)]
    assert shape_metrics(rows)["longest_positive_run"] == 3
    legs += 1

    # L11 target rung reads both key names (r2713's L4b, kept)
    rungs = [{"rung": 0, "ceiling_cny": 5e6}, {"rung": 1, "ceiling_cny": 30e6}]
    assert target_rung(rungs)["rung"] == 1
    assert target_rung([{"rung": 0, "strict_ceiling_cny": 30e6}])["rung"] == 0
    assert target_rung([]) is None
    legs += 1

    # L12 year buckets come from the same rows, and skip unmeasured windows
    rows = [{"end": "2024-06-30", "excess_pp": 1.0},
            {"end": "2024-12-31", "excess_pp": -1.0},
            {"end": "2025-01-31", "excess_pp": None}]
    yb = by_year(rows)
    assert yb["2024"]["n"] == 2 and yb["2024"]["positive"] == 1, yb
    assert "2025" not in yb, yb
    legs += 1

    # L13 disjoint windows do not overlap and do not outnumber floor(n/window)
    idx3 = pd.date_range("2020-01-01", periods=110, freq="B")
    s3 = pd.Series(np.exp(np.arange(len(idx3)) / 80.0), index=idx3)
    dj = disjoint_rows(s3, pd.Series(1.0, index=idx3), window=30)
    assert len(dj) == 110 // 30 == 3, dj
    assert all(r["excess_pp"] is not None and r["excess_pp"] > 0 for r in dj)
    starts = [r["start"] for r in dj]
    ends = [r["end"] for r in dj]
    assert all(ends[i] < starts[i + 1] for i in range(len(dj) - 1)), (starts, ends)
    legs += 1

    # L14 "throughout" needs every disjoint segment, not a rolling count (r2605)
    base_m = m(0.95, 5.0, 100.0, 0.10)
    assert arm_word(base_m, {"n": 3, "positive": 3}) == "ARM_EDGE_THROUGHOUT"
    assert arm_word(base_m, {"n": 3, "positive": 2}) == "ARM_MIXED"
    # without a disjoint read the word keeps the rolling-only meaning (L5/L6)
    assert arm_word(base_m, None) == "ARM_EDGE_THROUGHOUT"
    legs += 1

    print("selftest %d/%d PASS" % (legs, 14))
    return 0


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "render"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "render":
        return render()
    if args.cmd == "check":
        return check()
    out = build()
    we = (((out.get("rolling") or {}).get("width") or {}).get("pool_eq") or {}).get("metrics") or {}
    le = (((out.get("rolling") or {}).get("ladder") or {}).get("pool_eq") or {}).get("metrics") or {}
    print("RUN OK verdict=%s width_pos=%s/%s ladder_pos=%s/%s elapsed=%.1fs"
          % (out.get("verdict"), we.get("positive_share"), we.get("n_windows"),
             le.get("positive_share"), le.get("n_windows"),
             out.get("elapsed_sec") or 0.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
