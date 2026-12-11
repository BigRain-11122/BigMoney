"""Is the ticket's printed capacity a number you can do on a normal day, or on the best day? (r2755)

WHY THIS FACE EXISTS
--------------------
The 5-name ticket prints, in the "how big is one seat" block, a single capacity:

    year gate: 5 x 5% x min(20-bar median ADV of the live five slots) = 12,357,242 CNY

That is a **median-day** reading: it asks the weakest live slot to absorb 5% of its
*median* turnover. Median means half the days sit below it, so on half the days the
same order is *above* 5%. The 12-name card already carries this tag ("all-decisions
minimum ... nine days out of ten", r2747); the 5-name ticket does not, because nobody
had measured the same ruler day by day on this book.

WHAT IT MEASURES
----------------
Every bar the book could decide on (the panel's own history, the gate's own rule):
  picks_d  = top 5 of the composite score at d (exactly the gate's own selection)
  adv_i,d  = 20-bar median turnover of name i up to d (exactly the gate's ruler)
  cap_d    = 5 x 5% x min_i adv_i,d
Then the quantiles of cap_d, plus the direct question: on what share of decision days
is the printed 12,357,242 executable at 5% participation?

The printed number is not re-derived from another source: at the last decision bar
this face must reproduce `results/etf_book_year_gate/YEAR-GATE.json`'s
`capacity_cny_1day_5pct` **bit for bit** and the same live picks. If that join fails
the verdict is JOIN_FAILED and no quantile is published -- a distribution that cannot
reproduce its own parent reading is a different ruler, not a refinement.

WHAT IT DOES NOT DO
* it does not re-implement the score, the panel or the ADV reader: imports
  etf_composite_pf.build_panel / build_score, etf_equity_alpha.repair_flips /
  load_class_map / classify;
* it does not price another book: no 12-name card, no width route, no frontier cell;
  the frontier's N5_R20 aum_5pct is a different universe and is only named as
  neighbouring evidence, never joined;
* it does not change any gate, ticket or threshold: read-only face, the ticket's
  quote rule is the r2747 one (贴执行的下限) applied to this book's own numbers.

Usage:
    python scripts/etf_book_live5_capacity_quantiles.py run
    python scripts/etf_book_live5_capacity_quantiles.py check
    python scripts/etf_book_live5_capacity_quantiles.py render
    python scripts/etf_book_live5_capacity_quantiles.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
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

import etf_composite_pf as E                    # noqa: E402  build_panel / build_score
import etf_equity_alpha as A                    # noqa: E402  repair_flips / class map

SCHEMA = "etf-book-live5-capacity-quantiles/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_live5_capacity_quantiles.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_LIVE5_CAPACITY_QUANTILES.md")
YEAR_GATE = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
FRONTIER = os.path.join(ROOT, "results", "etf_capacity_frontier.json")

N_HOLD = 5
PARTICIPATION = 0.05
ADV_WINDOW = 20
REBAL = 20
JOIN_TOL = 1e-6          # relative: the join must be bit-for-bit at published precision
QS = (0.0, 10.0, 25.0, 50.0, 75.0, 90.0)


def panel_bar():
    """The panel's own last bar, read off one csv tail (0.01s).

    r2766: the check used to spend a 45s build before it could say the face was stale, and
    the word it printed ("cutoff moved") is not the chain's repair word -- so every chain
    run paid 45s and no run ever refreshed the face.  r1850: the probe has to SAY STALE in
    the chain's own vocabulary, and saying it has to be cheap.
    """
    try:
        with open(os.path.join(ROOT, "data", "daily", "510300.csv"), encoding="utf-8") as f:
            rows = f.read().strip().splitlines()
        return rows[-1].split(",")[0]
    except Exception:
        return None


# ------------------------------------------------------------------ small io
def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _sha16(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except Exception:
        return None


# ------------------------------------------------------------------ the ruler
def cap_for_advs(advs, n_names=None, pct=PARTICIPATION):
    """Equal-weight book: one day's intake = n * pct * min(ADV). Same as the gate's."""
    if not advs:
        return None
    vals = []
    for v in advs:
        if v is None or not math.isfinite(float(v)):
            return None          # a slot whose ADV is unknown is not a zero: it is unknown
        vals.append(float(v))
    n = len(vals) if n_names is None else int(n_names)
    return n * pct * min(vals)


def quantiles_of(values, qs=QS):
    arr = np.asarray([float(v) for v in values if v is not None and math.isfinite(float(v))],
                     dtype=float)
    if arr.size == 0:
        return None
    return {("p%g" % q): float(np.percentile(arr, q)) for q in qs}


def share_at_least(values, x):
    arr = np.asarray([float(v) for v in values if v is not None and math.isfinite(float(v))],
                     dtype=float)
    if arr.size == 0 or x is None:
        return None
    return float((arr >= float(x)).mean())


def grid_days(index, rebal=REBAL):
    """Decision grid anchored at the last bar, walking back every `rebal` bars.

    Anchoring at the last bar is the only choice that makes the grid line up with the
    day the ticket is priced on; the alternative (anchor at the first bar) is a
    different set of days and would be a different sample, so it is not mixed in.
    """
    return list(index[::-1][::int(rebal)])[::-1]


def verdict_of(share):
    """The word is a function of the measured share of days, never hand-written."""
    if share is None:
        return "UNREADABLE_NO_PIPED_CAPACITY"
    if share >= 0.999:
        return "PRINTED_CAPACITY_HOLDS_EVERY_DAY"
    if share >= 0.90:
        return "PRINTED_CAPACITY_HOLDS_NINE_DAYS_IN_TEN"
    return "PRINTED_CAPACITY_IS_A_MEDIAN_DAY_READING"


# ------------------------------------------------------------------ build
def build(publish=True):
    t0 = datetime.now()
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    adv = amt[cols].rolling(ADV_WINDOW, min_periods=ADV_WINDOW).median()

    days = [d for d in sc.index if d in adv.index]
    caps = []
    used_days = []
    for d in days:
        row = sc.loc[d].dropna()
        if len(row) < N_HOLD:
            continue
        picks = list(row.nlargest(N_HOLD).index)
        advs = [adv.at[d, s] if s in adv.columns else None for s in picks]
        c = cap_for_advs(advs, N_HOLD)
        if c is None:
            continue
        caps.append(c)
        used_days.append(d)
    if not caps:
        raise SystemExit("no decision day produced a capacity reading")

    last = used_days[-1]
    last_row = sc.loc[last].dropna()
    last_picks = list(last_row.nlargest(N_HOLD).index)
    last_cap = cap_for_advs([adv.at[last, s] for s in last_picks], N_HOLD)

    gate = _read_json(YEAR_GATE) or {}
    g_cap = None
    for b in (gate.get("books") or []):
        if b.get("capacity_cny_1day_5pct") is not None:
            g_cap = float(b["capacity_cny_1day_5pct"])
            break
    g_picks = (gate.get("data") or {}).get("live_picks") or []
    g_asof = (gate.get("data") or {}).get("live_picks_asof")

    join = {"gate_capacity_cny": g_cap,
            "gate_live_picks": g_picks,
            "gate_picks_asof": g_asof,
            "here_capacity_cny": round(last_cap, 0) if last_cap is not None else None,
            "here_picks": last_picks,
            "here_picks_asof": str(pd.Timestamp(last).date()),
            "picks_match": list(g_picks) == list(last_picks),
            "rel_gap": (None if not (g_cap and last_cap) else
                        abs(float(last_cap) - float(g_cap)) / float(g_cap)),
            "tolerance": JOIN_TOL}
    join["ok"] = bool(join["picks_match"] and join["rel_gap"] is not None
                      and join["rel_gap"] <= JOIN_TOL)

    qs = quantiles_of(caps)
    printed = g_cap
    reachable_share = share_at_least(caps, printed)
    every_day = qs["p0"] if qs else None
    n_in_ten = qs["p10"] if qs else None

    verdict = verdict_of(reachable_share) if join["ok"] else "JOIN_FAILED"

    gdays = grid_days(pd.DatetimeIndex(used_days))
    grid_idx = [used_days.index(d) for d in gdays if d in used_days]
    grid_caps = [caps[i] for i in grid_idx]

    # The full-history minimum is honest but not actionable: the earliest bars are a
    # panel where these wrappers barely traded. The trader's question is about the
    # regime that is live now, so the same quantiles are printed on the trailing
    # 250 / 500 decision days next to the full history.
    recent = {}
    for w in (250, 500):
        tail = caps[-w:]
        qq = quantiles_of(tail)
        recent["window_%d" % w] = {
            "n_days": len(tail),
            "quantiles_cny": ({k: round(v, 0) for k, v in qq.items()} if qq else None),
            "every_day_cny": None if not qq else round(qq["p0"], 0),
            "nine_in_ten_cny": None if not qq else round(qq["p10"], 0),
            "printed_reachable_share": (None if not tail else
                                        round(share_at_least(tail, printed), 4)),
            "first_day": str(pd.Timestamp(used_days[-len(tail)]).date()) if tail else None,
        }

    payload = {
        "face": "etf_book_live5_capacity_quantiles",
        "schema": SCHEMA,
        "generated": t0.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "evidence_cutoff": str(pd.Timestamp(last).date()),
        "ruler": {
            "book": "nobond_vt08_adopted live 5 slots",
            "capacity_cny": "n x participation x min_i 20-bar median turnover_i",
            "participation": PARTICIPATION,
            "n_hold": N_HOLD,
            "adv_window_bars": ADV_WINDOW,
            "decision_days": "every bar with 5 scoreable names and a full ADV window",
            "grid_days": "same bars, every %d-th counting back from the last bar" % REBAL,
            "note": ("the printed capacity asks the weakest slot for 5% of its MEDIAN "
                     "turnover; a distribution over days is what that median hides"),
        },
        "join": join,
        "printed": {
            "capacity_cny": printed,
            "source": "results/etf_book_year_gate/YEAR-GATE.json",
            "reachable_share_of_days": (None if reachable_share is None
                                        else round(reachable_share, 4)),
            "days_in_twenty": (None if reachable_share is None
                               else round(20.0 * reachable_share, 1)),
            "percentile_rank_of_history": (None if reachable_share is None
                                           else round(100.0 * (1.0 - reachable_share), 1)),
        },
        "quantiles_cny": ({k: round(v, 0) for k, v in qs.items()} if qs else None),
        "every_day_cny": None if every_day is None else round(every_day, 0),
        "nine_in_ten_cny": None if n_in_ten is None else round(n_in_ten, 0),
        "median_day_cny": None if not qs else round(qs["p50"], 0),
        "recent": recent,
        "n_days": len(caps),
        "first_day": str(pd.Timestamp(used_days[0]).date()),
        "last_day": str(pd.Timestamp(last).date()),
        "grid": {
            "n_days": len(grid_caps),
            "quantiles_cny": ({k: round(v, 0) for k, v in (quantiles_of(grid_caps) or {}).items()}
                              if grid_caps else None),
            "printed_reachable_share": (None if not grid_caps else
                                        round(share_at_least(grid_caps, printed), 4)),
        },
        "panel": {"names": len(cols), "bars": int(len(close)),
                  "first": str(close.index[0].date()), "last": str(close.index[-1].date()),
                  "flips_repaired": int(n_flip),
                  "amt_digest": _sha16(os.path.join(ROOT, "results",
                                                    "etf_composite_pf.json"))},
        "neighbour": {
            "frontier_cell": "N5_R20",
            "frontier_aum_5pct": next((c.get("aum_5pct") for c in
                                       ((_read_json(FRONTIER) or {}).get("cells") or [])
                                       if c.get("cell") == "N5_R20"), None),
            "why_not_joined": ("the frontier cell is cut on its own universe and its own "
                               "decision history; it is neighbouring evidence about the "
                               "same width, not this book's ruler"),
        },
        "verdict": verdict,
        "sentence": _sentence(verdict, printed, every_day, n_in_ten, reachable_share),
        "elapsed_sec": None,
    }
    payload["elapsed_sec"] = round((datetime.now() - t0).total_seconds(), 1)
    if publish:
        write_payload(payload)
    return payload


def _sentence_zh(d):
    """Reader-facing Chinese twin of the machine sentence (r2532: no English prose on a CN page)."""
    if d.get("verdict") == "JOIN_FAILED":
        return "这一轮复现不出年闸自己的容量读数，所以不发布分布"
    share = (d.get("printed") or {}).get("reachable_share_of_days")
    if share is None:
        return "没有可读的份额"
    w250 = (d.get("recent") or {}).get("window_250") or {}
    return ("票面数只有 %.1f%% 的决策日做得到；九成日子是 ¥%s，近 250 个决策日的全窗最低是 ¥%s"
            % (100.0 * float(share), _money(d.get("nine_in_ten_cny")),
               _money(w250.get("every_day_cny") if w250 else d.get("every_day_cny"))))


def _money(x):
    return "?" if x is None else "{:,}".format(int(round(float(x))))


def _sentence(verdict, printed, every_day, n_in_ten, share):
    if verdict == "JOIN_FAILED":
        return ("this face could not reproduce the year gate's own capacity reading, so "
                "no distribution is published")
    if verdict == "UNREADABLE_NO_PIPED_CAPACITY":
        return "the year gate carries no capacity reading, so there is nothing to tag"
    if share is None:
        return "no readable share"
    if verdict == "PRINTED_CAPACITY_HOLDS_EVERY_DAY":
        return ("the printed %s CNY is executable at 5%% participation on essentially "
                "every decision day in the sample" % _money(printed))
    return ("the printed %s CNY is executable on %.1f%% of decision days (%s of 20); "
            "nine days out of ten it is %s and on the worst day %s"
            % (_money(printed), 100.0 * share, "%.1f" % (20.0 * share),
               _money(n_in_ten), _money(every_day)))


# ------------------------------------------------------------------ write / render
def write_payload(payload):
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    tmp = RESULT + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, RESULT)


def render(payload=None):
    d = payload or _read_json(RESULT)
    if not d:
        raise SystemExit("no result face to render -- run first")
    q = d.get("quantiles_cny") or {}
    L = ["# 5 名书的容量是按哪一天量的（r2755）", "",
         "当前活：把票面那个容量数放回它自己的尺子上逐日量一遍——印出来的是中位日读数，"
         "不是「每个交易日都能做」的读数。",
         "最近实物：`results/etf_book_live5_capacity_quantiles.json`"
         "（cutoff %s，%d 个决策日）。" % (d.get("evidence_cutoff") or "?",
                                          int(d.get("n_days") or 0)),
         "下个里程碑：把这一行接进 5 名票面与 CEO 页，让容量只以一个来源、两种日子的口径出现。",
         "",
         "## 结论", "",
         "- 判词 **%s**。" % d.get("verdict"),
         "- %s。" % _sentence_zh(d),
         "- 票面印的 **¥%s** = 年闸「%d × %.0f%% × 最弱槽 20 日成交额中位」套在**今天这根 bar** 上；"
         "在本面 %d 个决策日里它排在第 **~p%s** 位，只有 **%.1f%%** 的日子（20 天里约 %.1f 天）"
         "能在 5%% 参与率内做到这个数。"
         % (_money(d.get("printed", {}).get("capacity_cny")),
            int((d.get("ruler") or {}).get("n_hold") or 0),
            100.0 * float((d.get("ruler") or {}).get("participation") or 0.0),
            int(d.get("n_days") or 0),
            "%.0f" % float((d.get("printed") or {}).get("percentile_rank_of_history") or 0.0),
            100.0 * float((d.get("printed") or {}).get("reachable_share_of_days") or 0.0),
            float((d.get("printed") or {}).get("days_in_twenty") or 0.0)),
         "",
         "## 同一条尺子，四种日子", "",
         "| 口径 | 金额 | 读法 |", "| --- | ---: | --- |",
         "| 全史最低 | ¥%s | 历史最紧那根 bar 也做得到（早年薄盘，不是今天的下限） |"
         % _money(d.get("every_day_cny")),
         "| 九成日子 (p10) | ¥%s | 100 天里 90 天做得到 |" % _money(d.get("nine_in_ten_cny")),
         "| 中位日 (p50) | ¥%s | 一半日子做不到 |" % _money(d.get("median_day_cny")),
         "| 票面（今天这根 bar 的中位公式） | ¥%s | 不是承诺，排在第 ~p%s 位 |"
         % (_money(d.get("printed", {}).get("capacity_cny")),
            "%.0f" % float((d.get("printed") or {}).get("percentile_rank_of_history") or 0.0)),
         "",
         "- 全分布（决策日）：" + "｜".join("%s ¥%s" % (k, _money(v)) for k, v in q.items()),
         "",
         "## 近窗（同样的尺子，只看最近 250 / 500 个决策日）", "",
         "| 窗口 | 全决策日最低 | 九成日子 (p10) | 中位日 (p50) | 票面可达份额 | 起算日 |",
         "| --- | ---: | ---: | ---: | ---: | --- |"]
    for k in ("window_250", "window_500"):
        r = (d.get("recent") or {}).get(k) or {}
        qq = r.get("quantiles_cny") or {}
        L.append("| 近 %s 日 | ¥%s | ¥%s | ¥%s | %.1f%% | %s |"
                 % (k.split("_")[1], _money(r.get("every_day_cny")),
                    _money(r.get("nine_in_ten_cny")),
                    _money((qq or {}).get("p50")),
                    100.0 * float(r.get("printed_reachable_share") or 0.0),
                    r.get("first_day") or "?"))
    L += [""]
    L += ["## 为什么票面是 p50 而卡面写 p90", "",
         "- 年闸的 `capacity_cny` 用的是**最弱槽 20 日成交额的中位数**——中位意味着半数日子"
         "在它下面，所以「印在中位上的容量」天然只在半数日子可执行。",
         "- 12 名交付卡用的是另一把尺（全决策日最低 + p90 并列，r2747），所以它早就带"
         "「九成日子」的注。本面把同一件事给 5 名票面补上：**同一个数，换日子口径就是另一个数**，"
         "而读者只有一个数时会把中位读成承诺（r2475/r2531 族）。",
         "",
         "## 交易怎么用这一行", "",
         "- 贴执行的下限取**近窗全决策日最低 ¥%s**（近 %d 个决策日）；「九成日子」¥%s 只作说明，"
         "不得当承诺。全史最低 ¥%s 是早年薄盘的日子，不是今天能用的下限。"
         % (_money(((d.get("recent") or {}).get("window_250") or {}).get("every_day_cny")),
            int(((d.get("recent") or {}).get("window_250") or {}).get("n_days") or 0),
            _money(d.get("nine_in_ten_cny")), _money(d.get("every_day_cny"))),
         "- 与相邻证据不可相加：前沿 `N5_R20` 的 aum_5pct ¥%s 是**另一个宇宙、另一段决策史**"
         "上的 p90 读数，只是同宽度的旁证。"
         % _money((d.get("neighbour") or {}).get("frontier_aum_5pct")),
         "",
         "## 自证", "",
         "- 接入闸：最后决策日的容量与 live picks **逐位复现**年闸面"
         "（相对差 %.2e，容差 %.0e；picks 相同=%s）。"
         % (float(d.get("join", {}).get("rel_gap") or 0.0),
            float(d.get("join", {}).get("tolerance") or 0.0),
            "是" if (d.get("join") or {}).get("picks_match") else "否"),
         "- 网格口径（自最后一根 bar 倒推每 %d 根）：%d 天，票面可达 %.1f%%。"
         % (REBAL,
            int((d.get("grid") or {}).get("n_days") or 0),
            100.0 * float((d.get("grid") or {}).get("printed_reachable_share") or 0.0)),
         "- 出处：生产者 `scripts/etf_book_live5_capacity_quantiles.py`，面板 %d 名 × %d bar"
         "（%s..%s），flips 修复 %d。"
         % (int((d.get("panel") or {}).get("names") or 0),
            int((d.get("panel") or {}).get("bars") or 0),
            (d.get("panel") or {}).get("first"), (d.get("panel") or {}).get("last"),
            int((d.get("panel") or {}).get("flips_repaired") or 0)),
         ""]
    os.makedirs(os.path.dirname(MD), exist_ok=True)
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L))
    return MD


# ------------------------------------------------------------------ check
def check():
    d = _read_json(RESULT)
    if not d:
        print("CHECK FAILED: no result face")
        return 1
    # r2766: two cheap clocks before the 45s build.  The face joins to the year gate's live
    # picks, so it must stand on the gate's own session; and the gate itself must stand on
    # the panel bar (the gate legs run earlier in the chain).  Either one behind = STALE in
    # the chain's own word, which is what earns the paid refresh (r1850).
    bar = panel_bar()
    gate = _read_json(YEAR_GATE) or {}
    gate_bar = str((gate.get("data") or {}).get("live_picks_asof") or "")[:10]
    if bar and str(d.get("evidence_cutoff") or "")[:10] != str(bar)[:10]:
        print("STALE: panel bar %s, face saw %s "
              "(the chain pays the refresh on this word)" % (bar, d.get("evidence_cutoff")))
        return 2
    if gate_bar and str(d.get("evidence_cutoff") or "")[:10] != gate_bar:
        print("STALE: year gate live picks %s, face saw %s "
              "(the chain pays the refresh on this word)" % (gate_bar, d.get("evidence_cutoff")))
        return 2
    fresh = build(publish=False)
    errs = []
    if fresh["verdict"] == "JOIN_FAILED":
        errs.append("join to the year gate broke: picks_match=%s rel_gap=%s"
                    % (fresh["join"]["picks_match"], fresh["join"]["rel_gap"]))
    if d.get("evidence_cutoff") != fresh["evidence_cutoff"]:
        errs.append("cutoff moved: face %s vs fresh %s"
                    % (d.get("evidence_cutoff"), fresh["evidence_cutoff"]))
    for key in ("every_day_cny", "nine_in_ten_cny", "median_day_cny"):
        a, b = d.get(key), fresh.get(key)
        if a is None or b is None:
            if a != b:
                errs.append("%s: %r vs %r" % (key, a, b))
            continue
        if abs(float(a) - float(b)) > max(1.0, 0.001 * abs(float(b))):
            errs.append("%s: %.0f vs %.0f" % (key, float(a), float(b)))
    if d.get("printed", {}).get("capacity_cny") != fresh["printed"]["capacity_cny"]:
        errs.append("printed capacity: %r vs %r"
                    % (d.get("printed", {}).get("capacity_cny"),
                       fresh["printed"]["capacity_cny"]))
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    print("check OK: verdict=%s printed=%s every_day=%s nine_in_ten=%s share=%.4f"
          % (d.get("verdict"), _money(d.get("printed", {}).get("capacity_cny")),
             _money(d.get("every_day_cny")), _money(d.get("nine_in_ten_cny")),
             float((d.get("printed") or {}).get("reachable_share_of_days") or 0.0)))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    errs = []

    def _chk(cond, msg):
        if not cond:
            errs.append(msg)

    # L1: equal-weight book fills its weakest name, not the sum
    _chk(abs(cap_for_advs([1e8, 2e8]) - (2 * 0.05 * 1e8)) < 1.0,
         "L1: 5 names must ride on the weakest slot")
    _chk(cap_for_advs([1e8, 2e8]) < (0.05 * 1e8 + 0.05 * 2e8) - 1.0,
         "L1: the sum ruler is not the equal-weight ruler")
    # L2: a slot with no ADV -> None, not a number
    _chk(cap_for_advs([1e8, None]) is None, "L2: missing ADV -> None")
    _chk(cap_for_advs([]) is None, "L2: empty -> None")
    # L3: quantiles order and the two published words mean what they say
    vals = [float(x) for x in range(1, 101)]
    q = quantiles_of(vals)
    _chk(q["p0"] == 1.0 and abs(q["p90"] - 90.1) < 1e-9 and q["p50"] == 50.5,
         "L3: percentile(p) takes p%% of the sample below it (p0=min, p90=90.1 on 1..100)")
    _chk(share_at_least(vals, 91.0) == 0.10, "L3: share>=91 on 1..100 is 10%")
    _chk(share_at_least(vals, 100.0) == 0.01, "L3: ties counted, share>=100 is 1%")
    _chk(share_at_least([], 1.0) is None, "L3: empty share -> None")
    # L4: the verdict is a function of the measured share, never hand-written
    _chk(verdict_of(1.0) == "PRINTED_CAPACITY_HOLDS_EVERY_DAY", "L4: share 1.0 -> every day")
    _chk(verdict_of(0.95) == "PRINTED_CAPACITY_HOLDS_NINE_DAYS_IN_TEN",
         "L4: share 0.95 -> nine in ten")
    _chk(verdict_of(0.52) == "PRINTED_CAPACITY_IS_A_MEDIAN_DAY_READING",
         "L4: share 0.52 must not read as nine-in-ten")
    # L5: the grid is anchored at the last bar, so it always contains it
    idx = pd.DatetimeIndex(pd.date_range("2024-01-01", periods=45, freq="D"))
    g = grid_days(idx, rebal=20)
    _chk(g[-1] == idx[-1], "L5: grid must contain the last bar (the ticket's day)")
    _chk(len(g) == 3, "L5: 45 bars at stride 20 anchored at the end -> 3 days")
    # L6: the join tolerance is the one the check uses
    _chk(abs(1.0 - 1.0000001) <= JOIN_TOL and abs(1.0 - 1.01) > JOIN_TOL,
         "L6: 1e-7 joins, 1% does not")
    if errs:
        print("selftest %d FAIL" % len(errs))
        for e in errs:
            print("  FAIL", e)
        return 1
    print("selftest ALL PASS")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "render", "selftest"])
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "render":
        render()
        return 0
    p = build(publish=True)
    render(p)
    print("%s printed=%s every_day=%s nine_in_ten=%s share=%s days=%d elapsed=%ss"
          % (p["verdict"], _money(p["printed"]["capacity_cny"]),
             _money(p["every_day_cny"]), _money(p["nine_in_ten_cny"]),
             p["printed"]["reachable_share_of_days"], p["n_days"], p["elapsed_sec"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
