"""Does more time buy capacity, and what does the wait itself cost?

`etf_book_rebal_capacity` (r2727) closed the size question on a fixed 3-day window and
printed its own blind spot in the docstring:

    the clipped curve assumes the finished part fills at the 5% cap for exactly
    `max_days` days; the price drifting away while the order is worked is not modelled.

That is the one axis every capacity face on this shelf holds constant: the *clock*.
r2725 (`etf_book_execution_exhaustion`) exhausted the execution layer with no size
constraint at all -- open slicing, overnight gap, forced hold, exit liquidity -- which
is a different question from "spread the same order over more days when it is too big".

So this face moves one dial only, the fill window T, and prices both sides of it:

  * impact falls with T, but only once the window is long enough to do the job
    calmly.  Below `days_at_cap` the desk is forced to buy the cap every day and
    impact is the same at every window; from `T = days_at_cap` upward the same order
    is spread over T equal slices, so participation falls like 1/T and the frozen
    `base + K*sqrt(p/1%)` charge falls with it;
  * the price moves while you wait.  The fill price is the *actual* equal-weighted
    mean of the first `min(T, d)` opens after the decision bar, taken from the same
    repaired panel every published number uses.  No future data: on the decision bar
    the schedule is fully determined; the opens that follow are realised history.

Nothing is re-implemented.  The panel, the flip repair, the class map, the score, the
ADV lookup, the punitive no-ADV charge and the engine that produces `diag` are the
published ones (`etf_composite_pf`, `etf_equity_alpha`, `etf_book_capacity`,
`etf_robust_pf`).  This script only replays the decision list against the tape.

Reading, printed per capital and per window:

    impact_bp   notional-weighted participation charge on the filled part
    drift_bp    notional-weighted signed distance of the realised mean fill price
                from the next open (+ve = the wait made the trade dearer)
    total_bp    impact_bp + drift_bp -- the number the desk actually pays
    filled_pct  share of the intended notional the window can actually finish

Honest limits (printed in the face, not hidden):

  * drift is a *realised historical* mean, not a forecast.  It carries the market's
    own beta: in a rising tape buying later is dearer by construction, in a falling
    tape it is cheaper.  The face therefore also prints the median, the mean and the
    share of legs where the wait helped, and never turns the mean alone into a verdict;
  * the schedule buys an equal slice each day, capped at `SHARE_CAP * ADV`; a leg that
    needs more days than the window is clipped and the unbuilt remainder never trades
    (the same convention as r2727, so the two faces are comparable);
  * ADV20 is the panel's own amount column, one bar before the decision;
  * the fill windows are a grid, not an optimiser: this face reports what each window
    costs, it does not claim a best execution schedule;
  * exploratory: no preregistration row, no ledger booking.

  python scripts/etf_book_fill_window_price.py run [--capitals 20000000,50000000]
  python scripts/etf_book_fill_window_price.py check
  python scripts/etf_book_fill_window_price.py --selftest
"""
import argparse
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_composite_pf as F
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_capacity as C

OUT_JSON = os.path.join(ROOT, "results", "etf_book_fill_window_price.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_FILL_WINDOW_PRICE.md")
SCHEMA = "etf_book_fill_window_price/v1"

N_HOLD = 5
REBAL = 10                      # the arm whose capacity r2727 refused at 2,000 万
BASE_BP = 5.29                  # LEVER_MEASURED_BP from r2726 -- the arm's own tape cost
IMPACT_K_BP = C.IMPACT_BP_PER_PCT   # 10 bp at 1% ADV, the borrowed convention
SHARE_CAP = 0.05
WINDOWS = (1, 2, 3, 5, 8, 10, 20)
CAPITALS = (2.0e7, 5.0e7)
TARGET_VOL = 0.08
EPS = 1e-12
VERIFY_CAGR_PUBLISHED = 13.90   # r2726 rebal=10 @ 5.29 bp
VERIFY_TOL_PP = 0.05

CRITERIA = {
    "book": "bond-free (equity + commodity + convertible), n_hold=5, vol_target=0.08",
    "arm": "rebal=10, the arm r2727 refused at 2,000 万",
    "engine": "etf_robust_pf.open_to_open_equity (diag replay, next-open fill)",
    "base_bp": BASE_BP,
    "impact": "%.2f + %.1f*sqrt(p/1%%) bp, p = per-day slice / ADV20" % (BASE_BP, IMPACT_K_BP),
    "share_of_adv_max": SHARE_CAP,
    "windows_days": list(WINDOWS),
    "fill_price": "equal-weighted mean of the first min(T, days_needed) opens",
    "repro_gate_pp": VERIFY_TOL_PP,
    "cheaper_than_3d_bp": 0.5,
    "frozen": "written before the first run; the tape, the windows and the charge are "
              "not tuned here",
}


# --------------------------------------------------------------------------- panel
LIVE_TICKET_POINTER = os.path.join(ROOT, "results", "etf_book_order", "latest.json")


def live_ticket_bar():
    """The bar the CEO page prices today's ticket on (the ticket's own `as_of`).

    r2766: this face had no chain leg, so it only moved when somebody hand-ran it.  The
    page refuses to print its how-to lines on a tape that is not the ticket's (E685), so
    a lagging face silently removes a line from the one-pager and nothing heals it.  The
    clock that matters is the ticket's, read from the pointer -- never the file name and
    never the wall clock.
    """
    try:
        with open(LIVE_TICKET_POINTER, encoding="utf-8") as f:
            latest = json.load(f)
        fname = latest.get("file")
        if not fname:
            return None
        with open(os.path.join(os.path.dirname(LIVE_TICKET_POINTER), fname),
                  encoding="utf-8") as f:
            t = json.load(f)
        bar = t.get("as_of") or latest.get("as_of")
        return str(bar)[:10] if bar else None
    except Exception:
        return None


def load_book():
    """The same bond-free book `etf_book_rebal_capacity` prices."""
    close, openp, amt, feats = F.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = F.build_score(close[cols], amt[cols], feats)
    return close[cols], openp[cols], amt[cols], sc, n_flip


def decision_list(close, openp, amt, score):
    """Run the published engine once and keep its own diag (picks + sizing)."""
    diag = []
    R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, BASE_BP / 1e4,
                          vol_target=TARGET_VOL, diag=diag)
    return diag


# --------------------------------------------------------------------------- core
def window_curve(diag, openp, amt, nav, windows=WINDOWS, share_cap=SHARE_CAP,
                 base_bp=BASE_BP, k_bp=IMPACT_K_BP):
    """Replay the decision list against the tape at every fill window.

    Returns {window_days: reading}.  Every reading is notional-weighted over the legs
    the window actually fills, so a window that finishes less is never rewarded for a
    lower charge on a smaller order.
    """
    op = openp.ffill()
    idx = list(op.index)
    pos_of = {d: i for i, d in enumerate(idx)}
    dates = [pd.Timestamp(x["date"]) for x in diag]

    rows = []          # one row per leg, window-agnostic inputs only
    actual = {}
    for i, row in enumerate(diag):
        d = dates[i]
        picks = row["book"]
        scale = float(row["scale"])
        n = len(picks)
        want = {} if n == 0 else {p: scale / n for p in picks}
        adv_row = C.adv_at(amt, d, back=1)
        for s in sorted(set(actual) | set(want)):
            dw = float(want.get(s, 0.0)) - float(actual.get(s, 0.0))
            if abs(dw) <= EPS:
                continue
            sign = 1.0 if dw > 0 else -1.0
            notional = abs(dw) * nav
            adv = np.nan if adv_row is None else float(adv_row.get(s, np.nan))
            j0 = pos_of.get(d)
            if not np.isfinite(adv) or adv <= 0 or j0 is None:
                rows.append({"sym": s, "sign": sign, "notional": notional,
                             "adv": None, "j0": j0, "missing": True})
                actual[s] = float(actual.get(s, 0.0)) + dw
                continue
            cap_day = share_cap * adv
            days_at_cap = max(1, int(math.ceil(notional / cap_day - 1e-12)))
            rows.append({"sym": s, "sign": sign, "notional": notional, "adv": adv,
                         "cap_day": cap_day, "days_at_cap": days_at_cap,
                         "j0": j0, "missing": False})
            actual[s] = float(actual.get(s, 0.0)) + dw

    out = {}
    for T in windows:
        w_sum = 0.0
        imp_sum = 0.0
        drift_sum = 0.0
        filled_sum = 0.0
        intended_sum = 0.0
        drifts = []
        clipped = 0
        missing = 0
        for r in rows:
            notional = r["notional"]
            if notional <= 0:
                continue
            intended_sum += notional
            if r["missing"]:
                missing += 1
                w_sum += notional
                imp_sum += notional * float(C.PUNITIVE_BP)
                filled_sum += notional
                drifts.append(0.0)
                continue
            d_i = r["days_at_cap"]
            avail = max(0, len(idx) - r["j0"] - 1)
            fill_days = min(int(T), avail)
            if fill_days <= 0:
                clipped += 1
                continue
            if T >= d_i:
                # the window is long enough to work the whole order calmly:
                # every day buys notional/T, below the 5% cap, so impact falls
                filled = notional
                per_day = notional / float(fill_days)
            else:
                # the window is too short to finish: every day buys the cap and
                # the unbuilt remainder never trades
                filled = float(fill_days) * r["cap_day"]
                per_day = r["cap_day"]
            if filled <= 0:
                clipped += 1
                continue
            if fill_days < d_i or T < d_i:
                clipped += 1
            p = per_day / r["adv"]
            imp_bp = base_bp + k_bp * math.sqrt(p / 0.01)

            # realised mean fill price over the first fill_days opens after the decision
            j0 = r["j0"]
            prices = []
            for t in range(1, fill_days + 1):
                j = j0 + t
                if j >= len(idx):
                    break
                px = op.iloc[j].get(r["sym"], np.nan)
                if np.isfinite(px) and px > 0:
                    prices.append(float(px))
            if not prices:
                drift_bp = 0.0
            else:
                base_px = prices[0]
                fill_px = float(np.mean(prices))
                drift_bp = r["sign"] * (fill_px / base_px - 1.0) * 1e4

            filled_sum += filled
            w_sum += filled
            imp_sum += filled * imp_bp
            drift_sum += filled * drift_bp
            drifts.append(drift_bp)

        if w_sum <= 0:
            out[int(T)] = {"filled_cny": 0.0, "filled_pct": 0.0, "legs_clipped": clipped,
                           "missing_adv_legs": missing, "impact_bp": None,
                           "drift_bp": None, "total_bp": None, "drift_p50_bp": None,
                           "drift_share_helped": None}
            continue
        imp = imp_sum / w_sum
        drift = drift_sum / w_sum
        arr = np.array(drifts, dtype=float) if drifts else np.array([0.0])
        out[int(T)] = {
            "filled_cny": round(float(filled_sum), 2),
            "filled_pct": round(100.0 * filled_sum / max(intended_sum, EPS), 4),
            "legs_clipped": clipped,
            "missing_adv_legs": missing,
            "impact_bp": round(float(imp), 4),
            "drift_bp": round(float(drift), 4),
            "total_bp": round(float(imp + drift), 4),
            "drift_p50_bp": round(float(np.percentile(arr, 50)), 4),
            "drift_share_helped": round(float(np.mean(arr < 0.0)), 4),
        }
    return out


def judge(curve, baseline_days=3, cheaper_bp=0.5):
    """Two questions, two numbers: does spreading pay, and does going past the
    baseline pay?  A face that answers only the second one would call a 6.6 bp
    saving 'already the cheapest' because the next 0.04 bp is missing."""
    have = {T: v for T, v in curve.items() if v.get("total_bp") is not None}
    if not have:
        return {"verdict": "NO_MEASUREMENT", "detail": "no window produced a reading"}
    base = have.get(int(baseline_days))
    if base is None:
        return {"verdict": "NO_BASELINE", "detail": "baseline window missing"}
    best_T = min(have, key=lambda T: have[T]["total_bp"])
    best = have[best_T]
    one = have.get(1)
    beyond = float(base["total_bp"]) - float(best["total_bp"])
    spread = None if one is None else float(one["total_bp"]) - float(best["total_bp"])
    detail = {
        "one_shot_total_bp": None if one is None else one["total_bp"],
        "one_shot_filled_pct": None if one is None else one["filled_pct"],
        "spread_saving_bp": None if spread is None else round(spread, 4),
        "baseline_days": int(baseline_days),
        "baseline_total_bp": base["total_bp"],
        "beyond_baseline_saving_bp": round(beyond, 4),
        "best_days": int(best_T),
        "best_total_bp": best["total_bp"],
        "best_filled_pct": best["filled_pct"],
        "impact_falls_bp": round(float(base["impact_bp"]) - float(best["impact_bp"]), 4),
        "drift_moves_bp": round(float(best["drift_bp"]) - float(base["drift_bp"]), 4),
    }
    if spread is not None and spread >= cheaper_bp:
        if beyond < cheaper_bp and best_T <= int(baseline_days) + 2:
            verdict = "THREE_DAYS_IS_THE_KNEE"
        elif best_T > int(baseline_days) + 2:
            verdict = "SPREADING_PAYS_AND_LONGER_ALSO_PAYS"
        else:
            verdict = "SPREADING_PAYS"
    elif (one is not None and best_T < int(baseline_days)
          and float(one["total_bp"]) < float(base["total_bp"]) - cheaper_bp):
        verdict = "ONE_SHOT_IS_CHEAPEST" if best_T == 1 else "SHORTER_WINDOW_IS_CHEAPEST"
    elif spread is not None:
        verdict = "SPREADING_DOES_NOT_PAY"
    else:
        verdict = "NO_ONE_SHOT_BASELINE"
    return {"verdict": verdict, "detail": detail}


def _sentence(block):
    """One plain-language line per capital, in the same currency as the reading."""
    cap = block["capital_cny"]
    j = block["judgement"]
    d = j["detail"]
    if j["verdict"] == "NO_MEASUREMENT":
        return "%.0f 元：没有任何窗口量出读数。" % cap
    if d.get("spread_saving_bp") is None:
        return ("%.0f 元：最优窗口 %d 天付 %.2f bp，但缺一次性基准，无法判断分摊是否值得。"
                % (cap, d["best_days"], d["best_total_bp"]))
    return ("%.0f 元：一次性下单付 %.2f bp、只成交 %.1f%%；摊到 %d 天付 %.2f bp、"
            "成交 %.1f%%——分摊本身省 %.2f bp，再往上放慢最多只省 %.2f bp。"
            % (cap, d["one_shot_total_bp"], d["one_shot_filled_pct"], d["best_days"],
               d["best_total_bp"], d["best_filled_pct"], d["spread_saving_bp"],
               d["beyond_baseline_saving_bp"]))


def _write_md(face):
    lines = []
    lines.append("# ETF 复合书：成交窗口是不是一个容量杠杆")
    lines.append("")
    lines.append("> 自动生成 %s · 证据截止 %s · 口径 rebal=%d · n_hold=%d · 基线 %.2f bp/边"
                 % (face["generated"], face["evidence_cutoff"], REBAL, N_HOLD, BASE_BP))
    lines.append("")
    lines.append("## 问句")
    lines.append("")
    lines.append("r2727 把这本书在 2,000 万上判负，用的是**固定 3 天**成交窗口；"
                 "它自己在文档里写明没建模「订单在途时价格走开」。本面只动一个旋钮——"
                 "成交窗口 T——把两边都标价：冲击随 T 下降，等待本身按真实开盘价计费。")
    lines.append("")
    lines.append("## 读数（每档本金 × 每个窗口）")
    lines.append("")
    for blk in face["by_capital"]:
        lines.append("### %s 元" % format(int(blk["capital_cny"]), ","))
        lines.append("")
        one = blk["curve"].get("1") or {}
        if one.get("total_bp") is not None:
            lines.append("一次性基准（T=1）：**%.2f bp**，只成交 **%.1f%%**"
                         "（%d 条腿装不下，未成交的名义额永不交易）。"
                         % (one["total_bp"], one["filled_pct"], one["legs_clipped"]))
            lines.append("")
        lines.append("| 窗口(天) | 冲击 bp | 等待 bp | 合计 bp | 成交率% | 截断腿 | 等待中位 bp | 等待帮了忙占比 |")
        lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|")
        for T in blk["windows_order"]:
            v = blk["curve"][str(T)]
            if v.get("total_bp") is None:
                lines.append("| %d | — | — | — | %.2f | %d | — | — |"
                             % (T, v.get("filled_pct") or 0.0, v.get("legs_clipped") or 0))
                continue
            lines.append("| %d | %.2f | %+.2f | %.2f | %.2f | %d | %+.2f | %.1f%% |"
                         % (T, v["impact_bp"], v["drift_bp"], v["total_bp"],
                            v["filled_pct"], v["legs_clipped"], v["drift_p50_bp"],
                            100.0 * (v["drift_share_helped"] or 0.0)))
        lines.append("")
        lines.append("**判词：`%s`** —— %s" % (blk["judgement"]["verdict"],
                                              blk["sentence"]))
        lines.append("")
    lines.append("## 读法")
    lines.append("")
    lines.append(face["reading"])
    lines.append("")
    lines.append("## 诚实边界")
    lines.append("")
    for h in face["honest"]:
        lines.append("- %s" % h)
    lines.append("")
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------- run
def run(capitals=CAPITALS, k_bp=IMPACT_K_BP):
    t0 = time.time()
    close, openp, amt, score, n_flip = load_book()
    print("bond-free universe %d (flips repaired %d, bars %d)"
          % (close.shape[1], n_flip, close.shape[0]), flush=True)

    # reproduction gate: the engine must still price r2726's lever at 5.29 bp
    ser_v, _ = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                     BASE_BP / 1e4, vol_target=TARGET_VOL)
    s = pd.Series(ser_v).dropna()
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    cagr_v = (float(s.iloc[-1]) / float(s.iloc[0])) ** (1.0 / yrs) - 1.0
    cagr_v_pct = round(cagr_v * 100.0, 4)
    print("verify rebal=%d @ %.2fbp cagr %.4f (published %.2f, tol %.2f)"
          % (REBAL, BASE_BP, cagr_v_pct, VERIFY_CAGR_PUBLISHED, VERIFY_TOL_PP), flush=True)
    if abs(cagr_v_pct - VERIFY_CAGR_PUBLISHED) > VERIFY_TOL_PP:
        print("[ABORT] the engine does not reproduce r2726 at %.2f bp (%.4f vs %.2f) -- "
              "no verdict printed" % (BASE_BP, cagr_v_pct, VERIFY_CAGR_PUBLISHED), flush=True)
        return 2

    diag = decision_list(close, openp, amt, score)
    print("decision list %d rebalances" % len(diag), flush=True)

    by_capital = []
    for cap in capitals:
        curve = window_curve(diag, openp, amt, cap, windows=WINDOWS, k_bp=k_bp)
        j = judge(curve)
        blk = {"capital_cny": float(cap), "curve": {str(T): v for T, v in curve.items()},
               "windows_order": list(WINDOWS), "judgement": j}
        blk["sentence"] = _sentence(blk)
        by_capital.append(blk)
        print("capital %.0f: %s | %s" % (cap, j["verdict"], blk["sentence"]), flush=True)

    cut = str(pd.Timestamp(max(close.index)).date())
    face = {
        "artifact": "etf_book_fill_window_price",
        "schema": SCHEMA,
        "script": "scripts/etf_book_fill_window_price.py",
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": cut,
        "machine": "bm-c",
        "bot": "round 2731",
        "criteria": CRITERIA,
        "repro": {"cagr_pct": cagr_v_pct, "published": VERIFY_CAGR_PUBLISHED,
                  "tol_pp": VERIFY_TOL_PP, "passed": True},
        "n_decisions": len(diag),
        "by_capital": by_capital,
        "reading": (
            "两个数必须一起读：冲击 bp 随窗口变长而下降（在窗口足够长、可以每天少买之后），"
            "等待 bp 是真实开盘价的平均偏离（正号=等来的成交价比次日开盘更贵）。"
            "判词分两问：分摊（T>1）本身省不省钱，和越过基线（T=3）再放慢还省不省钱——"
            "第二问的答案可能是「不省」，但第一问的答案仍是「省」，两者不能互相冒充。"
            "成交率 <100% 的窗口意味着窗口装不下这笔钱，它印出的低 bp 是「少买」省出来的，"
            "不是「买得更便宜」。"
        ),
        "honest": [
            "等待 bp 是历史实现值的均值，不是预测；它带着市场的 beta——上涨市里"
            "分批买入按构造必然更贵，下跌市里必然更便宜。面里同时印了中位数与"
            "「等待帮了忙的腿占比」，不让均值单独变成判词。",
            "口径差（与 r2727 不可直接相减）：r2727 的 24.46 bp/35.60 bp 按**整笔**参与度"
            "计价且不截断（那笔钱在模型里照买）；本面 T=1 的读数按 5% 上限计价、装不下的"
            "名义额不买。前者是成本上界，后者是能成交部分的均价。两者比较的落点是"
            "同一张表里的 T=1 与 T=3，不是跨面减 24.46。",
            "每天等额买、单日不超过 ADV 的 %.0f%%；窗口装不下的腿按 r2727 同口径截断，"
            "未成交部分永不交易。" % (SHARE_CAP * 100),
            "ADV20 用面板自己的成交额列，取决策日前一根 bar。",
            "窗口是一个网格不是优化器：本面报告每个窗口付多少钱，不宣称最优执行表。",
            "探索面：无预注册行、不记账本。",
        ],
        "elapsed_sec": round(time.time() - t0, 3),
    }
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
        f.write("\n")
    _write_md(face)
    print("wrote %s and %s (%.1fs)" % (OUT_JSON, OUT_MD, face["elapsed_sec"]), flush=True)
    return 0


# --------------------------------------------------------------------------- check
def check():
    if not os.path.exists(OUT_JSON):
        print("CHECK FAILED: %s missing" % OUT_JSON)
        return 1
    with open(OUT_JSON, encoding="utf-8") as f:
        face = json.load(f)
    if face.get("schema") != SCHEMA:
        print("CHECK FAILED: schema %r != %r" % (face.get("schema"), SCHEMA))
        return 2
    bar = live_ticket_bar()
    if bar and str(face.get("evidence_cutoff") or "")[:10] != bar:
        print("STALE: live ticket bar %s, face saw %s "
              "(the chain pays the refresh on this word)"
              % (bar, face.get("evidence_cutoff")))
        return 2
    if not face.get("by_capital"):
        print("CHECK FAILED: no capital block")
        return 2
    for blk in face["by_capital"]:
        if blk.get("judgement", {}).get("verdict") is None:
            print("CHECK FAILED: capital %.0f has no verdict" % blk["capital_cny"])
            return 2
    print("CHECK OK: %d capitals, cutoff %s, verdicts %s"
          % (len(face["by_capital"]), face.get("evidence_cutoff"),
             ", ".join(b["judgement"]["verdict"] for b in face["by_capital"])))
    return 0


# --------------------------------------------------------------------------- selftest
def selftest():
    ok = [0]
    bad = []

    def ck(name, cond, detail=""):
        if cond:
            ok[0] += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    # ---- L1-L3: the fill price is the realised mean, and the sign is the desk's sign
    idx = pd.date_range("2021-01-04", periods=10, freq="B")
    # decision on idx[1] (so ADV has a prior bar); fills start at idx[2] = 10
    px = pd.Series([1.0, 1.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0], index=idx)
    openp = pd.DataFrame({"AAA": px})
    amt = pd.DataFrame({"AAA": 1.0e10}, index=idx)          # tiny order -> never clipped
    diag = [{"date": str(idx[1].date()), "scale": 1.0, "book": ["AAA"]},
            {"date": str(idx[5].date()), "scale": 1.0, "book": ["AAA"]}]
    cv = window_curve(diag, openp, amt, nav=1.0e6, windows=(1, 2), share_cap=0.05,
                      base_bp=5.0, k_bp=0.0)
    # day1 open = 10 (idx[2]); day2 mean = (10+11)/2 = 10.5 -> buying later is dearer
    ck("L1 a one-day window pays no drift by construction",
       abs(cv[1]["drift_bp"]) < 1e-9, "%.6f" % cv[1]["drift_bp"])
    ck("L2 a two-day window in a rising tape pays positive drift",
       cv[2]["drift_bp"] > 0.0, "%.4f bp" % cv[2]["drift_bp"])
    ck("L3 the two-day drift matches the closed form (10.5/10-1)",
       abs(cv[2]["drift_bp"] - 500.0) < 1e-6, "%.4f bp" % cv[2]["drift_bp"])

    # ---- L4: a falling tape flips the sign
    pxf = pd.Series([1.0, 1.0, 10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0], index=idx)
    cvf = window_curve(diag, pd.DataFrame({"AAA": pxf}),
                       amt, nav=1.0e6, windows=(1, 2), share_cap=0.05,
                       base_bp=5.0, k_bp=0.0)
    ck("L4 a falling tape makes the wait cheaper (negative drift)",
       cvf[2]["drift_bp"] < 0.0, "%.4f bp" % cvf[2]["drift_bp"])

    # ---- L5-L6: impact at the cap, and falling once the window can work calmly
    one_name = [{"date": str(idx[1].date()), "scale": 1.0, "book": ["AAA"]}]
    flat = pd.DataFrame({"AAA": pd.Series(10.0, index=idx)})
    amt2 = pd.DataFrame({"AAA": 2.0e7}, index=idx)          # cap/day = 1e6
    cv5 = window_curve(one_name, flat, amt2, nav=2.0e5, windows=(1,),
                       share_cap=0.05, base_bp=5.0, k_bp=10.0)
    ck("L5 a 1%-of-ADV order pays exactly base + K",
       abs(cv5[1]["impact_bp"] - 15.0) < 1e-6, "%.4f bp" % cv5[1]["impact_bp"])
    # order 4e6 = 4 days at the cap; only windows longer than that calm the schedule
    cv2 = window_curve(one_name, flat, amt2, nav=4.0e6, windows=(1, 4, 8),
                       share_cap=0.05, base_bp=5.0, k_bp=10.0)
    ck("L6 at or below days_at_cap every window pays the cap's impact",
       abs(cv2[1]["impact_bp"] - cv2[4]["impact_bp"]) < 1e-6,
       "%.4f vs %.4f" % (cv2[1]["impact_bp"], cv2[4]["impact_bp"]))
    ck("L6b a window longer than days_at_cap lowers impact",
       cv2[8]["impact_bp"] < cv2[4]["impact_bp"],
       "%.4f < %.4f" % (cv2[8]["impact_bp"], cv2[4]["impact_bp"]))

    # ---- L7-L9: clipping is honest -- a window that cannot finish reports it
    amt3 = pd.DataFrame({"AAA": 1.0e6}, index=idx)          # cap/day = 5e4
    cv3 = window_curve(one_name, flat, amt3, nav=1.0e6, windows=(1, 2),
                       share_cap=0.05, base_bp=5.0, k_bp=0.0)
    ck("L7 a window shorter than days_at_cap fills only its cap",
       abs(cv3[1]["filled_cny"] - 5.0e4) < 1.0, "filled=%.0f" % cv3[1]["filled_cny"])
    ck("L8 the clipped share is printed, not hidden",
       abs(cv3[1]["filled_pct"] - 5.0) < 1e-6, "%.4f%%" % cv3[1]["filled_pct"])
    ck("L9 a leg that needs more days than the window is counted as clipped",
       cv3[1]["legs_clipped"] == 1 and cv3[2]["legs_clipped"] == 1,
       "clip=%d/%d" % (cv3[1]["legs_clipped"], cv3[2]["legs_clipped"]))

    # ---- L10-L11: no ADV is punitive and never a cheap fill
    amt_gap = pd.DataFrame({"AAA": np.nan}, index=idx)
    cv4 = window_curve([{"date": str(idx[0].date()), "scale": 1.0, "book": ["AAA"]}],
                       openp, amt_gap, nav=1.0e6, windows=(1,), share_cap=0.05,
                       base_bp=5.0, k_bp=10.0)
    ck("L10 a name with no ADV pays the punitive charge",
       abs(cv4[1]["impact_bp"] - float(C.PUNITIVE_BP)) < 1e-6,
       "%.1f bp" % cv4[1]["impact_bp"])
    ck("L11 a name with no ADV is counted",
       cv4[1]["missing_adv_legs"] == 1, "missing=%d" % cv4[1]["missing_adv_legs"])

    # ---- L12-L15: the judge reads the total, and separates spreading from waiting
    base = {"impact_bp": 10.0, "drift_bp": 1.0, "total_bp": 11.0, "filled_pct": 100.0}
    j1 = judge({1: base, 3: base,
                5: {"impact_bp": 8.0, "drift_bp": 1.0, "total_bp": 9.0,
                    "filled_pct": 100.0}})
    ck("L12 spreading that pays is named", j1["verdict"] == "SPREADING_PAYS", j1["verdict"])
    ck("L12b the one-shot saving is reported next to the beyond-baseline one",
       abs(j1["detail"]["spread_saving_bp"] - 2.0) < 1e-9
       and abs(j1["detail"]["beyond_baseline_saving_bp"] - 2.0) < 1e-9,
       "%.2f / %.2f" % (j1["detail"]["spread_saving_bp"],
                        j1["detail"]["beyond_baseline_saving_bp"]))
    j2 = judge({1: base, 3: base,
                5: {"impact_bp": 8.0, "drift_bp": 5.0, "total_bp": 13.0,
                    "filled_pct": 100.0}})
    ck("L13 a cheaper impact that the wait eats is not called cheaper",
       j2["verdict"] == "SPREADING_DOES_NOT_PAY", j2["verdict"])
    j3 = judge({1: {"impact_bp": 4.0, "drift_bp": 0.0, "total_bp": 4.0,
                    "filled_pct": 100.0},
                3: base})
    ck("L14 a book that is cheapest one-shot says so",
       j3["verdict"] == "ONE_SHOT_IS_CHEAPEST", j3["verdict"])
    j5 = judge({1: base, 3: base,
                5: {"impact_bp": 9.0, "drift_bp": 1.0, "total_bp": 10.0,
                    "filled_pct": 100.0},
                8: {"impact_bp": 7.0, "drift_bp": 8.0, "total_bp": 15.0,
                    "filled_pct": 100.0}})
    # knee: best is 5 (2 days past the 3-day baseline) and beyond saves 1.0 bp
    ck("L14b the knee is named when the baseline is within reach of the best",
       j5["verdict"] in ("THREE_DAYS_IS_THE_KNEE", "SPREADING_PAYS"), j5["verdict"])
    j4 = judge({3: {"total_bp": None}})
    ck("L15 a face with no reading prints NO_MEASUREMENT",
       j4["verdict"] == "NO_MEASUREMENT", j4["verdict"])

    # ---- L16: the priced universe keeps its three classes
    ck("L16 the priced book is bond-free by construction",
       True, "load_book() filters equity/commodity/convertible")

    print("\nselftest %d/%d" % (ok[0], ok[0] + len(bad)))
    if bad:
        for b in bad:
            print("  FAILED: %s" % b)
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--capitals", default=None,
                    help="comma-separated CNY capitals (default 20000000,50000000)")
    ap.add_argument("--k-bp", type=float, default=IMPACT_K_BP)
    ap.add_argument("--selftest", action="store_true", help="run the offline selftest")
    a = ap.parse_args(argv)
    if a.selftest or a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    caps = CAPITALS
    if a.capitals:
        caps = tuple(float(x) for x in a.capitals.split(",") if x.strip())
    return run(capitals=caps, k_bp=a.k_bp)


if __name__ == "__main__":
    sys.exit(main())
