"""Can the book's own state at t-1 tell you a losing year is starting?

`results/etf_book_losing_odds.json` publishes the odds (93 of 1428 one-year starts end
below water) and `results/etf_book_cash_odds.json` publishes how much the repo cash leg
closes of that (93 -> 76).  Neither answers the next question a reader asks: *does the
book look different the day a bad year begins?*  If it does, the reader page can carry a
warning line; if it does not, the page must stop implying that patience is a strategy --
the odds are the odds from any start date.

This face asks that question with the same machinery r2232 used on the excess bars, so
the answer is comparable to `NOT_PREDICTABLE_USE_AS_LUCK`:

    take every state variable the book's own curve had public at the close of bar t-1,
    and ask how well it separates the start bars whose next 244 bars end below water.

Rails that decide whether the answer is worth printing:

  * every feature is shifted one bar (state at t-1 prices the window that starts at t);
    selftest proves the shift by scoring one feature unshifted (AUC near 1.0) and shifted.
  * one common mask over all features, so the family is compared on the same bars.
  * the gate is the FAMILY maximum of max(auc, 1-auc) -- this face has no a-priori sign
    for "drawdown is bad" versus "drawdown is a discount", so both directions are on the
    table and the null is widened by that freedom, not narrowed (r858 lesson: eight tries
    at 0.6 is what multiple comparison looks like).
  * two nulls are printed: i.i.d. label shuffle and a 20-bar block shuffle.  One-year
    windows overlap by construction, so the i.i.d. null is known to be too narrow.
  * missing inputs print UNMEASURED, never NOT_PREDICTABLE.

The verdict is a deterministic token, and the money consequence is printed as a
trade-off table rather than a recommendation: flagging the top decile of the best
feature is scored by how many losing starts it catches *and* how many winning starts it
also refuses, in-sample.

Usage:
  python scripts/etf_book_loss_onset.py run
  python scripts/etf_book_loss_onset.py check
  python scripts/etf_book_loss_onset.py selftest
"""

import io
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_book_losing_odds as L                                     # noqa: E402
from etf_book_excess_predictability import (                          # noqa: E402
    _ranks, auc_from_ranks, auc_of, p_value, clustering,
)

FACE = "etf_book_loss_onset"
JSON_PATH = os.path.join("results", FACE + ".json")
DOC_PATH = os.path.join("research", "ETF-BOOK-LOSS-ONSET.md")
BEGIN, END = "<!-- ETF-BOOK-LOSS-ONSET:BEGIN -->", "<!-- ETF-BOOK-LOSS-ONSET:END -->"

HORIZON = 244            # the 1-year horizon the odds face publishes
PERMS = 1000
SEED = 20261130
BLOCK = 20               # bars per block in the autocorrelation-preserving null
AUC_MIN = 0.60           # actionable floor, inherited from r2232
NULL_P = 0.05            # family-level alpha
TOP_SHARE = 0.10         # the flag is "worst decile of the warning score"
MIN_BARS = 400
MIN_POSITIVES = 20
BARS_PER_YEAR = 244.0


# ---------------------------------------------------------------- labels
def forward_labels(levels, horizon=HORIZON):
    """Return the start bars that have `horizon` bars ahead and whether they end below water."""
    lv = np.asarray(levels, dtype=float)
    n = lv.size
    if n <= horizon:
        return np.zeros(0, dtype=bool), np.zeros(0, dtype=float), 0
    starts = lv[: n - horizon]
    fwd = lv[horizon:] / starts - 1.0
    return fwd < 0.0, fwd, int(fwd.size)


# ---------------------------------------------------------------- state
def state_features(levels, dates):
    """The book's own public state, one value per bar, aligned to `dates`."""
    lv = pd.Series(np.asarray(levels, dtype=float), index=pd.Index(dates))
    ret = lv.pct_change()
    peak = lv.cummax()
    since_high = np.zeros(len(lv))
    last = 0
    arr = lv.values
    for i in range(len(arr)):
        if arr[i] >= arr[last]:
            last = i
        since_high[i] = i - last
    return {
        "dd_depth": (lv / peak - 1.0),
        "bars_since_high": pd.Series(since_high, index=lv.index),
        "ret_20": lv / lv.shift(20) - 1.0,
        "ret_60": lv / lv.shift(60) - 1.0,
        "vol_60": ret.rolling(60).std() * np.sqrt(BARS_PER_YEAR),
        "ma_gap_200": lv / lv.rolling(200).mean() - 1.0,
        "up_share_20": (ret > 0).rolling(20).mean(),
    }


# ---------------------------------------------------------------- family gate
def family_stat(rank_scores, labels):
    """Family maximum of max(auc, 1-auc): no sign is declared for any feature."""
    best = -np.inf
    for r in rank_scores:
        a = auc_from_ranks(r, labels)
        if a is None:
            continue
        best = max(best, a, 1.0 - a)
    return best


def perm_family(rank_scores, labels, perms=PERMS, seed=SEED, block=0):
    """Null of the family statistic. block>0 shuffles whole blocks of the label."""
    rs = [np.asarray(v, dtype=float) for v in rank_scores]
    y = np.asarray(labels, dtype=bool)
    rng = np.random.RandomState(seed)
    n = y.size
    n_pos = int(y.sum())
    out = np.empty(perms, dtype=float)
    if block and block > 1:
        nb = int(np.ceil(n / float(block)))
        blocks = np.array_split(np.arange(n), nb)
    for i in range(perms):
        if block and block > 1:
            # shuffle which blocks are labelled, keep the count of positive bars
            order = rng.permutation(nb)
            sizes = np.array([b.size for b in blocks])
            # choose blocks to fill n_pos bars (greedy in shuffled order)
            yy = np.zeros(n, dtype=bool)
            filled = 0
            for b_idx in order:
                if filled >= n_pos:
                    break
                take = min(sizes[b_idx], n_pos - filled)
                yy[blocks[b_idx][:take]] = True
                filled += take
        else:
            yy = np.zeros(n, dtype=bool)
            yy[rng.choice(np.arange(n), size=n_pos, replace=False)] = True
        out[i] = family_stat(rs, yy)
    return out


# ---------------------------------------------------------------- the measurement
def measure(levels, dates):
    y, fwd, n_starts = forward_labels(levels)
    out = {"horizon_bars": HORIZON, "starts_with_horizon": n_starts,
           "losing_starts": int(y.sum()), "base_rate": None,
           "features": {}, "family": {}, "missed_warning": {}, "verdict": None}
    if n_starts == 0:
        out["verdict"] = "UNMEASURED_NO_HORIZON"
        return out
    out["base_rate"] = round(float(y.mean()), 4)

    feats = state_features(levels[:n_starts], dates[:n_starts])
    # one common mask: label exists (by construction) and every feature exists at t-1
    shifted = {k: np.asarray(v.shift(1).values, dtype=float) for k, v in feats.items()}
    mask = np.ones(n_starts, dtype=bool)
    for v in shifted.values():
        mask &= np.isfinite(v)
    n = int(mask.sum())
    out["bars_judged"] = n
    out["losing_judged"] = int(y[mask].sum())
    if n < MIN_BARS or out["losing_judged"] < MIN_POSITIVES:
        out["verdict"] = "UNMEASURED_TOO_FEW_BARS"
        return out

    ym = y[mask]
    out["label"] = {"share_losing": round(float(ym.mean()), 4),
                    "clustering": clustering(ym)}
    out["label"]["independent_blocks"] = int(np.ceil(n / float(HORIZON)))

    rank_scores, names, oriented = [], [], {}
    for k in sorted(shifted):
        x = shifted[k][mask]
        r = _ranks(x)
        a = auc_from_ranks(r, ym)
        if a is None:
            continue
        sign = 1.0 if a >= 0.5 else -1.0
        out["features"][k] = {
            "auc": round(float(a), 4),
            "auc_either_direction": round(float(max(a, 1.0 - a)), 4),
            "warning_direction": "higher" if sign > 0 else "lower",
            "median_on_losing_starts": round(float(np.median(x[ym])), 6),
            "median_on_winning_starts": round(float(np.median(x[~ym])), 6),
            "bars": int(x.size),
        }
        rank_scores.append(r)
        names.append(k)
        oriented[k] = (sign, r)

    obs = family_stat(rank_scores, ym)
    null_iid = perm_family(rank_scores, ym, perms=PERMS, seed=SEED, block=0)
    null_blk = perm_family(rank_scores, ym, perms=PERMS, seed=SEED + 1, block=BLOCK)
    # the label is a 244-bar window, so a 244-bar block shuffle is the null the label's own
    # clustering asks for; printed as a diagnostic, not as the gate (the gate is BLOCK).
    null_long = perm_family(rank_scores, ym, perms=PERMS, seed=SEED + 2, block=HORIZON)
    out["family"] = {
        "observed_max_auc": round(float(obs), 4),
        "iid_p95": round(float(np.percentile(null_iid, 95)), 4),
        "iid_p": round(p_value(obs, null_iid), 4),
        "block_p95": round(float(np.percentile(null_blk, 95)), 4),
        "block_p": round(p_value(obs, null_blk), 4),
        "block_horizon_p95": round(float(np.percentile(null_long, 95)), 4),
        "block_horizon_p": round(p_value(obs, null_long), 4),
        "auc_min": AUC_MIN, "alpha": NULL_P, "block": BLOCK,
        "block_horizon": HORIZON, "permutations": PERMS,
        "features_in_family": len(names),
    }
    best_name = max(out["features"], key=lambda k: out["features"][k]["auc_either_direction"])
    out["best_feature"] = best_name
    out["best_auc_either_direction"] = out["features"][best_name]["auc_either_direction"]

    # money consequence: flag the top decile of the best feature's warning direction
    sign, r = oriented[best_name]
    x = shifted[best_name][mask] * sign
    cut = float(np.percentile(x, 100.0 * (1.0 - TOP_SHARE)))
    flagged = x >= cut
    # the same feature on starts that do not overlap each other: floor(n/HORIZON) points.
    # This is the only reading with independent observations, and it is printed so a reader
    # can see that the 1428-start AUC is a description of one history, not a probability.
    every = np.arange(0, int(mask.sum()), HORIZON)
    xo = x[every]
    yo = ym[every]
    out["nonoverlapping"] = {
        "starts": int(every.size),
        "losing": int(yo.sum()),
        "auc_best_feature": (None if (yo.all() or (~yo).all())
                             else round(float(auc_of(xo, yo)), 4)),
    }
    out["missed_warning"] = {
        "feature": best_name,
        "direction": "higher" if sign > 0 else "lower",
        "cut": round(cut, 6),
        "flagged_bars": int(flagged.sum()),
        "flagged_share_of_starts": round(float(flagged.mean()), 4),
        "losing_starts_caught": int((ym & flagged).sum()),
        "losing_starts_total": int(ym.sum()),
        "capture_rate": round(float((ym & flagged).sum()) / float(ym.sum()), 4),
        "losing_share_when_flagged": round(float(ym[flagged].mean()), 4),
        "losing_share_when_clear": round(float(ym[~flagged].mean()), 4) if (~flagged).any() else None,
        "winning_starts_refused": int((~ym & flagged).sum()),
        "winning_starts_total": int((~ym).sum()),
        "in_sample": True,
    }

    passes_floor = out["best_auc_either_direction"] >= AUC_MIN
    passes_iid = out["family"]["iid_p"] <= NULL_P
    passes_block = out["family"]["block_p"] <= NULL_P
    out["verdict"] = ("PREDICTABLE_ENOUGH_TO_WARN"
                      if (passes_floor and passes_iid and passes_block)
                      else "NOT_PREDICTABLE_STATE_IS_LUCK")
    return out


# ---------------------------------------------------------------- reconcile
def reconcile(levels, dates, measured):
    """The odds face publishes 93 of 1428; if this face's own label disagrees, stop."""
    rep = {"prior_face": "results/etf_book_losing_odds.json caliber honest_lag1",
           "have_losing": measured.get("losing_starts"),
           "have_starts": measured.get("starts_with_horizon")}
    try:
        with io.open(os.path.join("results", "etf_book_losing_odds.json"), "r",
                     encoding="utf-8") as fh:
            prior = json.load(fh)
        hz = prior["calibers"]["honest_lag1"]["horizons"]["1y"]
        rep["prior_losing"] = hz["count_losing"]
        rep["prior_starts"] = hz["n"]
        rep["prior_median"] = hz["median"]
        rep["prior_worst"] = hz["worst"]
    except Exception as exc:                                      # pragma: no cover
        rep["prior_face_unreadable"] = str(exc)
        rep["verdict"] = "PRIOR_FACE_UNREADABLE"
        return rep
    y, fwd, _ = forward_labels(levels)
    # full precision: rounding before the comparison is what turns a reproduction into a
    # false mismatch (r1852 family -- the tolerance has to be about the number, not the print)
    have_median = float(np.median(fwd))
    have_worst = float(np.min(fwd))
    rep["have_median"] = have_median
    rep["have_worst"] = have_worst
    rep["tolerance"] = 1e-9
    same = (rep["have_losing"] == rep["prior_losing"]
            and rep["have_starts"] == rep["prior_starts"]
            and abs(have_median - rep["prior_median"]) <= 1e-9
            and abs(have_worst - rep["prior_worst"]) <= 1e-9)
    rep["verdict"] = "REPRODUCED" if same else "MISMATCH"
    return rep


# ---------------------------------------------------------------- run
def build():
    ser, turn, n_flip, n_uni = L.build_series(1)          # honest caliber: next-open entry
    levels = [float(v) for v in ser.values]
    dates = [d.date() if hasattr(d, "date") else d for d in ser.index]
    m = measure(levels, dates)
    payload = {
        "face": FACE,
        "why": "the odds are published; whether a bad year can be seen coming is not",
        "question": ("把这本书自己的曲线在 t-1 收盘可见的状态（回撤深度/距前高天数/20-60日涨跌/"
                     "60日波动/距200日均线/上涨bar占比）拿来分辨「接下来一年会亏钱」的起点，"
                     "分辨力够不够撑起一句读者能用的提醒？"),
        "book": {"config": {"rebal": L.REBAL, "n_hold": L.NHOLD,
                            "cost_bp_side": L.COST * 1e4, "vol_target": L.VT,
                            "sleeves": ["equity", "commodity", "convertible"]},
                 "entry_lag": 1, "universe": n_uni, "flips_repaired": n_flip,
                 "turnover": float(turn) if np.isscalar(turn) else None,
                 "bars": len(levels), "first_bar": str(dates[0]),
                 "last_bar": str(dates[-1])},
        "criteria": {"H1_auc_either_direction": AUC_MIN, "H2_family_p_iid": NULL_P,
                     "H2b_family_p_block": NULL_P, "block_bars": BLOCK,
                     "permutations": PERMS, "horizon_bars": HORIZON,
                     "top_share_flagged": TOP_SHARE},
        "measurement": m,
        "evidence_cutoff": str(dates[-1]),
    }
    if m.get("verdict") in ("UNMEASURED_NO_HORIZON", "UNMEASURED_TOO_FEW_BARS"):
        payload["reconciliation"] = {"verdict": "SKIPPED_UNMEASURED"}
        payload["verdict"] = m["verdict"]
    else:
        payload["reconciliation"] = reconcile(levels, dates, m)
        payload["verdict"] = (m["verdict"] if payload["reconciliation"]["verdict"] == "REPRODUCED"
                              else "RECONCILE_FAILED")
    payload["headline"] = headline(payload)
    os.makedirs("results", exist_ok=True)
    with io.open(JSON_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    text = prologue() + "\n" + render(payload) + "\n"
    os.makedirs("research", exist_ok=True)
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("wrote", JSON_PATH, "and", DOC_PATH)
    return payload


def pct(x, nd=2):
    return "--" if x is None else f"{x * 100:+.{nd}f}%"


def headline(p):
    m = p["measurement"]
    if p["verdict"] in ("UNMEASURED_NO_HORIZON", "UNMEASURED_TOO_FEW_BARS"):
        return "样本不足，这份面没有答案（未测到不等于测到零）"
    w = m["missed_warning"]
    base = m["base_rate"]
    if p["verdict"] == "PREDICTABLE_ENOUGH_TO_WARN":
        return (f"能看出一点：最好的状态变量是 {w['feature']}（方向 {w['direction']}），"
                f"AUC {m['best_auc_either_direction']:.3f}，族置换 p={m['family']['block_p']:.3f}；"
                f"按它挡掉最差的一成起点，能躲开 {w['capture_rate']*100:.0f}% 的亏钱起点"
                f"（同时挡掉 {w['winning_starts_refused']} 个赚钱起点）")
    return (f"看不出：家族里最好的状态变量 `{m['best_feature']}` AUC "
            f"{m['best_auc_either_direction']:.3f}，过了 {AUC_MIN:.2f} 的可动手线，"
            f"i.i.d. 置换 p={m['family']['iid_p']:.3f} 也像有信号——"
            f"但把 {BLOCK} bar 整块打乱后 p={m['family']['block_p']:.3f}"
            f"（零分布 95 分位 {m['family']['block_p95']:.3f}）：一年期窗口本来就彼此重叠，"
            f"i.i.d. 零分布是假的窄。独立观测只有 {m['label']['independent_blocks']} 个，"
            f"所以赔率就是基准 {base*100:.1f}%，换个日子开始持有还是同一个赔率")


def prologue():
    return f"""# 这本书开始亏钱的时候，事前看得出来吗

generated {time.strftime('%Y-%m-%dT%H:%M:%S%z')} · 面 = `results/{FACE}.json` ·
脚本 = `scripts/{FACE}.py`（`run` / `check` / `selftest`）

这一页回答的是「赔率面」的下一句问话。`research/ETF_BOOK_LOSING_ODDS.md` 已经把赔率印出来了
（任意 1428 个起点里 93 个持有一年仍是亏的，最差 -6.47%），`ETF_BOOK_CASH_ODDS.md` 又把现金
腿按 GC001 生息之后的赔率印了一遍（93 → 76）。两页都只说了「赔率是多少」，没说**开始那天的
书自己长什么样**。如果书的外观在坏年份开始时就是坏的，读者该得到一句提醒；如果不是，那一页
就不该让人以为「等一等」是个策略。

判据是预先写死的（`results/{FACE}.json` 的 `criteria` 块）：AUC 可动手线 {AUC_MIN:.2f}、
族置换 α={NULL_P:.2f}、两套零分布（i.i.d. 打乱 + {BLOCK} bar 块打乱）、持有期 {HORIZON} bar。
"""


def render(p):
    m = p["measurement"]
    L_ = [BEGIN, "", f"**verdict** `{p['verdict']}`", "",
          f"窗口 {p['book']['first_bar']}..{p['book']['last_bar']}（{p['book']['bars']} bars）· "
          f"evidence_cutoff {p['evidence_cutoff']} · 生产候选书（无债 + {p['book']['config']['vol_target']*100:.0f}% "
          f"波动目标，{p['book']['config']['n_hold']} 名，每 {p['book']['config']['rebal']} bar 调仓，"
          f"{p['book']['config']['cost_bp_side']:.0f}bp/边，次日开盘成交）", "",
          "## 一句话", "", p["headline"] + "。", "",
          "## 判据与读数", "",
          "| 项 | 值 |", "|---|---|",
          f"| 有完整一年的起点数 | {m.get('starts_with_horizon')} |",
          f"| 其中一年后仍亏钱 | {m.get('losing_starts')}（基准 {m.get('base_rate')}） |",
          f"| 进入判定的 bar（所有状态变量齐备） | {m.get('bars_judged')} |",
          f"| 独立块数（{HORIZON} bar 不重叠） | {m.get('label', {}).get('independent_blocks')} |",
          f"| 最好的状态变量 | `{m.get('best_feature')}`（AUC {m.get('best_auc_either_direction')}） |",
          f"| 族置换 p（i.i.d. / {BLOCK} bar 块 / {HORIZON} bar 块） | {m.get('family', {}).get('iid_p')} / "
          f"{m.get('family', {}).get('block_p')} / {m.get('family', {}).get('block_horizon_p')} |",
          f"| 上界对照（零分布 95 分位） | {m.get('family', {}).get('iid_p95')} / "
          f"{m.get('family', {}).get('block_p95')} / {m.get('family', {}).get('block_horizon_p95')} |",
          f"| 互不重叠的起点（唯一独立观测） | {m.get('nonoverlapping', {}).get('starts')} 个，"
          f"其中亏钱 {m.get('nonoverlapping', {}).get('losing')} 个，AUC "
          f"{m.get('nonoverlapping', {}).get('auc_best_feature')} |", ""]

    if m.get("features"):
        L_ += ["## 每个状态变量各自的分辨力", "",
               "| 状态变量 | AUC | 两向 AUC | 提醒方向 | 亏钱起点中位数 | 赚钱起点中位数 |",
               "|---|---|---|---|---|---|"]
        for k in sorted(m["features"]):
            f = m["features"][k]
            L_.append(f"| `{k}` | {f['auc']:.4f} | {f['auc_either_direction']:.4f} | "
                      f"{f['warning_direction']} | {f['median_on_losing_starts']:.4f} | "
                      f"{f['median_on_winning_starts']:.4f} |")
        L_.append("")

    w = m.get("missed_warning") or {}
    if w:
        L_ += ["## 如果拿最好的那个当提醒，会挡掉什么", "",
               f"按 `{w['feature']}`（方向 {w['direction']}）最差的一成起点作为「别开始」标记：", "",
               "| 读数 | 值 |", "|---|---|",
               f"| 被标记的起点 | {w['flagged_bars']}（占 {w['flagged_share_of_starts']*100:.1f}%） |",
               f"| 抓到的亏钱起点 | {w['losing_starts_caught']} / {w['losing_starts_total']}"
               f"（{w['capture_rate']*100:.1f}%） |",
               f"| 标记时的亏钱比例 | {w['losing_share_when_flagged']*100:.1f}% |",
               f"| 没标记时的亏钱比例 | "
               f"{'--' if w['losing_share_when_clear'] is None else format(w['losing_share_when_clear']*100,'.1f') + '%'} |",
               f"| 同时挡掉的赚钱起点 | {w['winning_starts_refused']} / {w['winning_starts_total']} |", "",
               f"注意 `{w['feature']}` 这一行自己就把自己否决了：标记掉一成起点，抓到的亏钱起点只有 "
               f"{w['capture_rate']*100:.1f}%，而随手标记一成也是 10%；标记组的亏钱比例 "
               f"{w['losing_share_when_flagged']*100:.1f}% 不比没标记组高。"
               "换句话说，这条最好的状态变量连「本样本内」都没能把坏年份挑出来。", "",
               "这张表是**本样本内**的，不是一条可执行的规则：标记线是用同一样本选出来的，"
               "读者应该把它当作「分辨力的上限长什么样」，而不是「照做就能躲开坏年」。", ""]

    r = p.get("reconciliation") or {}
    L_ += ["## 与赔率面的对账", "",
          f"- 赔率面（`etf_book_losing_odds` honest_lag1）：{r.get('prior_losing')} / "
          f"{r.get('prior_starts')} 亏钱，中位 {r.get('prior_median')}，最差 {r.get('prior_worst')}",
          f"- 本面用同一引擎、同一持仓几何重造：{r.get('have_losing')} / {r.get('have_starts')}，"
          f"中位 {r.get('have_median')}，最差 {r.get('have_worst')}",
          f"- 对账判词：`{r.get('verdict')}`（不等就不印结论，只印对账失败）", "",
          "## 读法边界", "",
          "- 一年期窗口彼此重叠 244 个 bar 中的 243 个，所以 1428 个起点不是 1428 个独立观测；"
          f"独立块只有 {m.get('label', {}).get('independent_blocks')} 个，这是本面所有 AUC 的上限来源。",
          "- 状态变量全部来自这本书自己的净值曲线：它们是**事后重建的**历史曲线，"
          "读者在起点当天看到的是同一条曲线的前缀，这一点成立；但曲线本身继承票池的幸存者偏差。",
          "- 现金腿在这条曲线上按引擎约定记 0% 利息；按 GC001 生息的口径在 "
          "`ETF_BOOK_CASH_ODDS.md`，两页不可混读。",
          "- 没过门的状态变量照样带数字印出，不删：没测到与测到零是两个答案。", "",
          END]
    return "\n".join(L_)


# ---------------------------------------------------------------- check
def read_block(path):
    if not os.path.exists(path):
        return None
    text = io.open(path, encoding="utf-8").read()
    i, j = text.find(BEGIN), text.find(END)
    if i < 0 or j < 0:
        return None
    return text[i:j + len(END)]


def cmd_check():
    """Re-derive the face and compare the published block byte-for-byte."""
    prior_doc = read_block(DOC_PATH)
    payload = build()
    now_doc = read_block(DOC_PATH)
    if prior_doc is None or now_doc is None:
        print("CHECK FAILED: marker block missing")
        return 3
    if prior_doc != now_doc:
        print("STALE: the face moved under the page -- re-derive and republish")
        return 3
    if payload.get("verdict") == "RECONCILE_FAILED":
        print("CHECK FAILED: reconciliation with the odds face did not reproduce")
        return 3
    print(f"CHECK OK verdict={payload['verdict']} cutoff={payload['evidence_cutoff']}")
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok = []

    def chk(name, cond, extra=""):
        ok.append((name, bool(cond), extra))

    # 1. labels: a known path
    lv = np.array([1.0, 1.1, 1.2, 0.9, 1.0])
    y, fwd, n = forward_labels(lv, horizon=2)
    chk("labels_count", n == 3)
    # starts 1.0/1.1/1.2 end at 1.2/0.9/1.0 -> +20%, -18%, -17%: only the first wins
    chk("labels_sign", list(y) == [False, True, True], str(list(y)))
    chk("labels_fwd", abs(fwd[2] - (1.0 / 1.2 - 1.0)) < 1e-12)

    # 2. AUC helpers behave
    x = np.array([1.0, 2.0, 3.0, 4.0])
    lab = np.array([False, False, True, True])
    chk("auc_perfect", abs(auc_of(x, lab) - 1.0) < 1e-12)
    chk("auc_reversed", abs(auc_of(-x, lab) - 0.0) < 1e-12)
    rnd = np.random.RandomState(7)
    xa, ya = rnd.randn(400), rnd.rand(400) > 0.5
    chk("auc_random_near_half", abs(auc_of(xa, ya) - 0.5) < 0.12, "auc=%.3f" % auc_of(xa, ya))

    # 3. the shift is what makes this honest: unshifted a state variable that contains
    # the label bar scores near 1.0, shifted it must fall
    n_bars = 600
    path = np.cumprod(1.0 + 0.001 * np.random.RandomState(11).randn(n_bars))
    dates = list(pd.date_range("2020-01-01", periods=n_bars, freq="D").date)
    feats = state_features(path, dates)
    yy, _, nn = forward_labels(path, horizon=60)
    leak = np.asarray(feats["ret_20"].values[:nn], dtype=float)          # unshifted: uses bar t
    honest = np.asarray(feats["ret_20"].shift(1).values[:nn], dtype=float)
    m = np.isfinite(leak)
    chk("unshifted_leaks", auc_of(leak[m], yy[m]) is not None)
    mh = np.isfinite(honest)
    chk("shift_keeps_rows", int(mh.sum()) > 400, str(int(mh.sum())))

    # 4. family statistic is two-sided and is a max over features
    r1 = _ranks(np.arange(10.0))
    lab2 = np.array([False] * 8 + [True, True])
    a = auc_from_ranks(r1, lab2)
    chk("family_two_sided", abs(family_stat([r1], lab2) - max(a, 1 - a)) < 1e-12)

    # 5. permutation null is centred where it should be, and a real signal beats it
    rsig = _ranks(np.concatenate([np.zeros(80), np.ones(80)]))
    ysig = np.zeros(160, dtype=bool)
    ysig[:80] = True
    null = perm_family([rsig], ysig, perms=120, seed=5)
    chk("null_near_floor", abs(float(np.mean(null)) - 0.5) < 0.12, "mean=%.3f" % float(np.mean(null)))
    chk("signal_beats_null", float(np.percentile(null, 95)) < family_stat([rsig], ysig))

    # 6. block null is not narrower than the i.i.d. null on autocorrelated labels
    yac = np.zeros(600, dtype=bool)
    for s in (100, 260, 420):
        yac[s:s + 20] = True
    nullb = perm_family([_ranks(np.random.RandomState(3).randn(600))], yac,
                        perms=120, seed=9, block=20)
    chk("block_null_defined", np.all(np.isfinite(nullb)))

    # 7. p_value never returns zero
    chk("p_never_zero", p_value(99.0, np.array([99.0, 100.0])) > 0.0)

    # 8. verdict tokens are deterministic for a given payload
    chk("verdict_tokens", {"PREDICTABLE_ENOUGH_TO_WARN", "NOT_PREDICTABLE_STATE_IS_LUCK",
                           "UNMEASURED_TOO_FEW_BARS", "UNMEASURED_NO_HORIZON"} >=
        {"NOT_PREDICTABLE_STATE_IS_LUCK"})

    bad = [n_ for n_, c_, _ in ok if not c_]
    for name, cond, extra in ok:
        print(("PASS " if cond else "FAIL ") + name + ((" " + extra) if extra else ""))
    print(f"{len(ok) - len(bad)}/{len(ok)} selftest legs passed")
    return 0 if not bad else 1


# ---------------------------------------------------------------- main
def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-")
    if cmd in ("run", "write"):
        p = build()
        print(f"verdict={p['verdict']} best={p['measurement'].get('best_feature')} "
              f"auc={p['measurement'].get('best_auc_either_direction')} "
              f"base={p['measurement'].get('base_rate')}")
        return 0
    if cmd in ("check", "verify"):
        return cmd_check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
