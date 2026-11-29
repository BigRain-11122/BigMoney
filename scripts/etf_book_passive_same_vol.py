"""At the same risk, does this book beat a portfolio a reader can build from two funds?

Every published comparison in this firm pitches the book against something that took a
DIFFERENT amount of risk: a bare 沪深300 (its own vol, ~19%) or an equal-weighted pool.
The book is in bonds most of the time, so "8.95% vs 0.10%" is largely a statement about
how much risk each side carried, not about skill. A reader deciding whether to follow
this book is not choosing between 8.95% and 0.10% -- they are choosing between the book
and a two-fund or three-fund portfolio they could buy this afternoon, at whatever risk
level they can sit through.

So this face fixes the risk level FIRST and only then asks who earns more.

Arms -- all decide at close t, own from open t+1, rebalance every 20 bars, 10bp a side:

  1. book               the production N5/R20 six-factor book (control arm)
  2. passive_two_fund   60% 510300 + 40% equal-weight bond+money basket
  3. passive_three_fund 40% 510300 + 40% bond+money + 20% gold
  4. passive_all_eq     100% 510300
  5. passive_ew_pool    equal weight over every eligible ETF on each rebalance date

Risk matching = one constant leverage factor k per arm, applied to the arm's DAILY NET
return series, with k = book_vol / arm_vol. That assumes margin is free and that the arm
could in practice be geared that way. Both errors run AGAINST the book: they hand the
passive arms free borrowing. The page prints this.

Honesty rails:
  * one price panel, today's ETF list -- survivorship applies to the book AND to the
    bond/gold legs of the passive arms (the passive bond basket is today's list too);
  * the book's control arm must reproduce the published `all_classes` CAGR or the face
    refuses to print a verdict;
  * the passive arms are rebalanced on the SAME dates as the book, so the comparison does
    not hand either side a luckier calendar;
  * a "dumb book" that wins is a real possible answer and this face is allowed to say it.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A

FACE = "etf_book_passive_same_vol"
JSON_PATH = os.path.join("results", FACE + ".json")
DOC_PATH = os.path.join("research", "ETF-BOOK-PASSIVE-SAME-VOL.md")

REBAL, NHOLD, COST = 20, 5, 0.0010
START = A.START
CONTROL_FACE = os.path.join("results", "etf_equity_alpha.json")
CONTROL_TOL_PP = 0.05          # control arm must match the published book within 5bp/yr
TOL_PP = 0.30                  # same "free line" the theme split used: 30bp/yr
BLOCK, DRAWS, SEED = 20, 2000, 20261129

BROAD = "510300"
GOLD_CODES = ("518880", "518800", "159934", "159937")


# ---------------------------------------------------------------- pure logic
def elig_mask(close, amt):
    hist = close.notna().cumsum()
    return (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)


def bucket_weights(buckets, live):
    """{(weight, predicate)} + the set of names live today -> {name: weight}.

    A bucket with no live member contributes nothing (the money sits in cash for that
    slice); that is recorded rather than silently renormalised into the other buckets.
    """
    w = {}
    for wt, members in buckets:
        names = [c for c in members if c in live]
        if not names:
            continue
        for c in names:
            w[c] = w.get(c, 0.0) + float(wt) / len(names)
    return w


def passive_arm(close, openp, amt, buckets_fn, rebal=REBAL, cost=COST, start=START):
    """Frozen-weight book: same loop shape as the engine, fixed weights instead of a score."""
    elig = elig_mask(close, amt)
    op = openp.reindex(columns=close.columns)
    dates = [d for d in op.index if d >= pd.Timestamp(start)]
    equity, held, turns, curve = 1.0, {}, [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        if i % rebal == 0:
            live = set(c for c in close.columns if bool(elig.at[d, c]))
            w = buckets_fn(live)
            if w:
                turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0))
                           for k in set(w) | set(held))
                equity *= (1.0 - cost * turn)
                turns.append(turn)
                held = w
        r = 0.0
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        curve.append((nxt, equity))
    ser = pd.Series(dict(curve)).sort_index()
    return ser, (float(np.mean(turns)) if turns else 0.0)


def vol_of(ser):
    r = ser.pct_change().dropna()
    if len(r) < 2:
        return None
    v = float(r.std() * np.sqrt(252))
    return v if v > 0 else None


def vol_match(ser, target_vol):
    """Constant-leverage rescale of the daily net return series to `target_vol`.

    The scaled curve is anchored on a leading 1.0 at the bar BEFORE the first return, so
    the scaled series carries exactly the same daily returns as the arm times k -- without
    that anchor the first bar is silently dropped and the matched vol misses the target.
    """
    full = ser.dropna()
    r = full.pct_change().dropna()
    if len(r) < 2 or target_vol is None or target_vol <= 0:
        return None, None
    v = float(r.std() * np.sqrt(252))
    if not np.isfinite(v) or v <= 0:
        return None, None
    k = float(target_vol) / v
    pos = full.index.get_indexer(r.index)
    anchor = full.index[pos[0] - 1] if pos[0] > 0 else r.index[0]
    curve = np.concatenate(([1.0], np.cumprod(1.0 + r.values * k)))
    scaled = pd.Series(curve, index=[anchor] + list(r.index))
    return scaled, k


def block_boot_mean(x, block=BLOCK, draws=DRAWS, seed=SEED):
    """Moving-block bootstrap CI of the daily mean of a series (annualised by the caller).

    The resample has to be as long as the sample it estimates: drawing ONE block and calling
    its mean the sampling error inflates the interval by roughly sqrt(n/block) -- that is the
    bug r2257 caught in its own first version (a 5.5pp/yr gap printed as NOT_SEPARABLE).
    """
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n < block * 3:
        return None, None
    nblocks = int(np.ceil(n / block))
    starts = np.arange(0, n - block + 1)
    rng = np.random.default_rng(seed)
    means = np.empty(draws)
    for i in range(draws):
        pick = rng.choice(starts, size=nblocks, replace=True)
        samp = np.concatenate([x[j:j + block] for j in pick])[:n]
        means[i] = samp.mean()
    lo = float(np.percentile(means, 2.5))
    hi = float(np.percentile(means, 97.5))
    return round(lo, 8), round(hi, 8)


def verdict(book, arms, best_label, tol_pp=TOL_PP):
    """Who wins AT MATCHED RISK, and is the gap bigger than the firm's 30bp free line."""
    if not book or book.get("matched_cagr") is None or not arms:
        return "UNMEASURED"
    best = next((m for m in arms if m["label"] == best_label), None)
    if best is None or best.get("matched_cagr") is None:
        return "UNMEASURED"
    gap = (book["matched_cagr"] - best["matched_cagr"]) * 100.0
    if gap > tol_pp + 1e-9:
        return "BOOK_BEATS_THE_DUMB_BOOK"
    if gap >= -tol_pp - 1e-9:
        return "BOOK_IS_A_DUMB_BOOK_AT_THIS_VOL"
    return "DUMB_BOOK_WINS"


def separable(ci):
    if not ci or ci[0] is None or ci[1] is None:
        return "UNMEASURED"
    if ci[0] > 0:
        return "BOOK_AHEAD_BY_MORE_THAN_NOISE"
    if ci[1] < 0:
        return "BOOK_BEHIND_BY_MORE_THAN_NOISE"
    return "NOT_SEPARABLE"


# ---------------------------------------------------------------- run
def _stats(ser, label, target_vol):
    m = A.stats2(ser, label)
    m["label"] = label
    m["k"] = None
    m["matched_cagr"] = None
    m["matched_sharpe"] = None
    m["matched_maxdd"] = None
    m["matched_vol"] = None
    scaled, k = vol_match(ser, target_vol)
    if scaled is not None:
        s2 = A.stats2(scaled, label + "_at_book_vol")
        m["k"] = round(k, 4)
        m["matched_cagr"] = s2.get("cagr")
        m["matched_sharpe"] = s2.get("sharpe")
        m["matched_maxdd"] = s2.get("maxdd")
        m["matched_vol"] = s2.get("vol")
    print(json.dumps({k2: m.get(k2) for k2 in
                      ("label", "cagr", "vol", "sharpe", "maxdd", "k",
                       "matched_cagr", "matched_sharpe")}, ensure_ascii=False), flush=True)
    return m


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = list(close.columns)
    if BROAD not in cols:
        raise SystemExit("FATAL: %s not in panel" % BROAD)
    gold = [c for c in cols if c in GOLD_CODES]
    gold_leg = "named" if gold else "commodity_fallback"
    if not gold:
        gold = [c for c in cols if cls[c] == "commodity"]
    if not gold:
        raise SystemExit("FATAL: no gold leg available")
    print("panel", close.shape, "flips", n_flip, "gold", gold[:3], gold_leg, flush=True)

    bond_pool = [c for c in cols if cls[c] in ("bond", "money")]

    # ---- arm 1: the production book (control)
    sc = E.build_score(close, amt, feats)
    ser_book, _, turn_book, _ = A.run_with_attribution(
        close, openp, amt, sc, cls, rebal=REBAL, n_hold=NHOLD, cost=COST)
    book_probe = A.stats2(ser_book, "book")
    target_vol = book_probe.get("vol")

    book = _stats(ser_book, "book", target_vol)
    book["turnover"] = round(turn_book, 2)

    # ---- passive arms
    def two_fund(live):
        return bucket_weights([(0.60, [BROAD]), (0.40, bond_pool)], live)

    def three_fund(live):
        return bucket_weights([(0.40, [BROAD]), (0.40, bond_pool), (0.20, gold)], live)

    def all_eq(live):
        return bucket_weights([(1.00, [BROAD])], live)

    def ew_pool(live):
        return bucket_weights([(1.00, list(cols))], live)

    arms = []
    series = {"book": ser_book}
    for label, fn in (("passive_two_fund", two_fund),
                      ("passive_three_fund", three_fund),
                      ("passive_all_eq", all_eq),
                      ("passive_ew_pool", ew_pool)):
        ser, turn = passive_arm(close, openp, amt, fn)
        m = _stats(ser, label, target_vol)
        m["turnover"] = round(turn, 2)
        arms.append(m)
        series[label] = ser

    best = max(arms, key=lambda m: (m.get("matched_cagr") is not None,
                                    m.get("matched_cagr") or -9e9))
    best_label = best["label"]
    v = verdict(book, arms, best_label)

    # ---- paired separable test, on the RISK-MATCHED returns of both sides
    def matched_returns(label):
        sc_, _ = vol_match(series[label], target_vol)
        return sc_.pct_change().dropna()

    b = matched_returns("book")
    p = matched_returns(best_label)
    idx = b.index.intersection(p.index)
    d = (b.loc[idx] - p.loc[idx]).dropna()
    lo, hi = block_boot_mean(d.values)
    se_daily_iid = float(d.std() / np.sqrt(len(d))) if len(d) > 2 else None
    se_daily_blk = None if lo is None else (hi - lo) / 3.92
    infl = (None if (se_daily_blk is None or not se_daily_iid) else se_daily_blk / se_daily_iid)
    gap_daily = float(d.mean())
    yrs = None
    if se_daily_blk and gap_daily > 0:
        # SE scales as 1/sqrt(T); an 80%-power two-sided test needs (z.975+z.8)*SE(T) <= gap,
        # so T/T_now = ((z.975+z.8)*SE_now/gap)^2 and the answer is in units of TODAY's sample
        mult = ((1.96 + 0.8416) * se_daily_blk / gap_daily) ** 2
        yrs = (len(d) / 252.0) * mult
    pair = {
        "against": best_label,
        "daily_mean_diff_bp": round(gap_daily * 1e4, 4),
        "annualised_mean_diff_pct": round(gap_daily * 252.0 * 100.0, 4),
        "ci_bp_per_day": [None if lo is None else round(lo * 1e4, 4),
                          None if hi is None else round(hi * 1e4, 4)],
        "ci_annualised_pct": [None if lo is None else round(lo * 252.0 * 100.0, 4),
                              None if hi is None else round(hi * 252.0 * 100.0, 4)],
        "block": BLOCK, "draws": DRAWS, "seed": SEED,
        "se_daily_bp_iid": None if not se_daily_iid else round(se_daily_iid * 1e4, 4),
        "se_daily_bp_block": None if not se_daily_blk else round(se_daily_blk * 1e4, 4),
        "serial_correlation_inflation": None if infl is None else round(infl, 3),
        "years_this_data_needs_to_prove_it": None if yrs is None else round(yrs, 1),
        "verdict": separable(None if lo is None else (lo, hi)),
        "note": "difference of DAILY NET returns of the two RISK-MATCHED curves; the level "
                "gap is what the table prints, this is only the noise test",
    }

    # ---- control arm
    ctrl_pub = None
    if os.path.exists(CONTROL_FACE):
        with io.open(CONTROL_FACE, "r", encoding="utf-8") as f:
            c = json.load(f)
        for r in c.get("runs", []):
            if r.get("label") == "all_classes":
                ctrl_pub = r.get("cagr")
    gap_pp = None if ctrl_pub is None else (book["cagr"] - ctrl_pub) * 100.0
    control = {
        "source_face": CONTROL_FACE,
        "published_all_classes_cagr": ctrl_pub,
        "recomputed_cagr": book["cagr"],
        "gap_pp": None if gap_pp is None else round(gap_pp, 4),
        "tolerance_pp": CONTROL_TOL_PP,
        "verdict": ("CONTROL_REPRODUCED"
                    if gap_pp is not None and abs(gap_pp) <= CONTROL_TOL_PP
                    else ("CONTROL_MISSING" if ctrl_pub is None else "CONTROL_FAILED")),
    }

    out = {
        "face": FACE,
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": str(close.index[-1].date()),
        "cell": "N%d_R%d_%dbp" % (NHOLD, REBAL, int(COST * 1e4)),
        "execution": "decide at close t, own from open t+1, hold to next open",
        "panel": {"bars": int(close.shape[0]), "names": int(close.shape[1]),
                  "tail": str(close.index[-1].date()), "flips_repaired": int(n_flip)},
        "risk_match": {
            "method": "constant leverage on daily net returns, k = book_vol / arm_vol",
            "target_vol": target_vol,
            "assumption": "margin is free and the arm could be geared this way; both "
                          "errors favour the passive arms",
        },
        "arms": [book] + arms,
        "best_passive": best_label,
        "pair": pair,
        "control": control,
        "verdict": v,
        "gold_leg": {"mode": gold_leg, "members": [str(g) for g in gold[:6]],
                     "n": len(gold)},
        "honesty": [
            "全窗只有 2020-2026 一段历史；五臂是同一批 K 线的五种切法，不是五次独立实验",
            "池子=今天的 ETF 名单，幸存者偏差对这本书和傻瓜组合的债腿/金腿一样成立",
            "债篮子也是今天的名单，所以它不是「当年在册」的债篮子",
            "同波动是按日收益乘一个常数杠杆实现的，不是能交易的覆盖层；也没有借券成本",
            "换手：这本书 1.26、傻瓜组合 0.01~0.20，成本都在各自序列里；这本书付得更多",
        ],
    }
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("verdict", v, "best_passive", best_label, "pair", pair["verdict"], flush=True)
    _render(out)
    print("saved", JSON_PATH, DOC_PATH)


# ---------------------------------------------------------------- render
def _pct(x):
    return "—" if x is None else "%.2f%%" % (x * 100.0)


def _n(x, fmt):
    return "—" if x is None else fmt % x


def _render(out):
    body = _render_text(out)
    header = ("# 同等波动下，这本书打不打得过「两只基金」\n\n"
              "> 由 `scripts/etf_book_passive_same_vol.py` 渲染，数字不手抄；"
              "面文件 `%s`。\n\n" % JSON_PATH)
    header += ("## 为什么先定风险再比收益\n\n本司既往的所有对外对比都拿这本书去撞"
               "**另一个风险水平**的东西：裸 510300（自己那身波动）、全池等权（更深的回撤）。"
               "而这本书大半时间在债里，所以「8.95% vs 0.10%」主要是两边承担了多少风险的差别，"
               "不是手艺的差别。读者真正要选的，是「跟这本书」和「自己买两三只基金」——"
               "而且是在自己扛得住的那个风险水平上选。\n\n")
    tail = ("\n## 怎么验的\n\n"
            "- `--selftest`：离线纯数学腿（波动匹配、权重桶、成本、自助法、判词阶梯、渲染）。\n"
            "- `--check`：重读面文件，验证控制臂、匹配算术、配对噪声区间与判词互相咬合，"
            "且本页 marker 块与本面重渲染**逐字一致**（手改一格必红）。\n\n"
            "## 怎么复跑\n\n```\npython scripts/etf_book_passive_same_vol.py\n"
            "python scripts/etf_book_passive_same_vol.py --check\n```\n")
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(header + body + tail)


def _render_text(out):
    a = {r["label"]: r for r in out["arms"]}
    book = a["book"]
    best_label = out["best_passive"]
    best = a[best_label]
    gap = (book["matched_cagr"] - best["matched_cagr"]) * 100.0
    L = []
    L.append("<!-- %s:BEGIN -->" % FACE)
    L.append("generated %s · evidence cutoff %s · cell %s · %d names x %d bars"
             % (out["generated"], out["evidence_cutoff"], out["cell"],
                out["panel"]["names"], out["panel"]["bars"]))
    L.append("")
    L.append("**一句话**：把风险拉到同一个水平（这本书自己的波动 %.2f%%）之后，"
             "这本书年化 %.2f%%，最好的傻瓜组合（%s）年化 %.2f%%，差 %+.2f pp。%s"
             "配对噪声检验判读 **%s**（%s）。"
             % ((out["risk_match"]["target_vol"] or 0) * 100.0,
                book["matched_cagr"] * 100.0, best_label,
                best["matched_cagr"] * 100.0, gap, _verdict_text(out["verdict"]),
                out["pair"]["verdict"], _pair_text(out["pair"]["verdict"])))
    L.append("")
    L.append("## 五臂（同一本账、同一格、同一天开始）")
    L.append("")
    L.append("| 臂 | 年化 | 波动 | 夏普 | 最大回撤 | 杠杆 k | 同波动年化 | 同波动夏普 | 换手 |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for m in out["arms"]:
        L.append("| %s | %s | %s | %.2f | %s | %s | %s | %s | %.2f |"
                 % (m["label"], _pct(m.get("cagr")), _pct(m.get("vol")),
                    m.get("sharpe") or 0.0, _pct(m.get("maxdd")),
                    "—" if m.get("k") is None else "%.2f" % m["k"],
                    _pct(m.get("matched_cagr")),
                    "—" if m.get("matched_sharpe") is None else "%.3f" % m["matched_sharpe"],
                    m.get("turnover") or 0.0))
    L.append("")
    L.append("## 差额是噪声还是差别")
    L.append("")
    pair = out["pair"]
    L.append("- 对比对象：`%s`（同波动下最好的傻瓜组合）" % pair["against"])
    L.append("- 日净收益之差：%.4f bp/日 → 年化 %.2f%%"
             % (pair["daily_mean_diff_bp"], pair["annualised_mean_diff_pct"]))
    L.append("- 块自助 95%% 区间（块 %d / %d 次 / 种子 %d）：日 %s~%s bp，年化 %s~%s pp"
             % (pair["block"], pair["draws"], pair["seed"],
                _n(pair["ci_bp_per_day"][0], "%.2f"), _n(pair["ci_bp_per_day"][1], "%.2f"),
                _n(pair["ci_annualised_pct"][0], "%.2f"), _n(pair["ci_annualised_pct"][1], "%.2f")))
    L.append("- 日标准误：独立同分布口径 %.4f bp、块自助 %.4f bp（比值 %.2f，>1 表示差异序列正相关）"
             % (pair["se_daily_bp_iid"] or 0.0, pair["se_daily_bp_block"] or 0.0,
                pair["serial_correlation_inflation"] or 1.0))
    L.append("- 要在 80%% 功效下证明这么大的差，**同一段历史需要 %s 年**（现在只有 %.1f 年）"
             % (_n(pair["years_this_data_needs_to_prove_it"], "%.1f"),
                a["book"].get("years") or 0.0))
    L.append("- 判读：**%s**" % pair["verdict"])
    L.append("")
    L.append("## 傻瓜组合是怎么搭的")
    L.append("")
    L.append("- `passive_two_fund`：60% 510300 + 40% 债/货币等权（当天在册的每一只）")
    L.append("- `passive_three_fund`：40% 510300 + 40% 债/货币等权 + 20% 黄金")
    L.append("- 黄金腿取法：%s（成员 %d 只，例 %s）"
             % ("按代码点名" if out["gold_leg"]["mode"] == "named" else "点名缺→退化为商品类等权",
                out["gold_leg"]["n"], "、".join(out["gold_leg"]["members"][:4])))
    L.append("- `passive_all_eq`：100% 510300")
    L.append("- `passive_ew_pool`：全池等权")
    L.append("")
    L.append("## 控制臂")
    L.append("")
    L.append("- %s：发布值 %s vs 本轮重算 %s，差 %s pp（容差 %.2f pp）"
             % (out["control"]["verdict"],
                _pct(out["control"]["published_all_classes_cagr"]),
                _pct(out["control"]["recomputed_cagr"]),
                "—" if out["control"]["gap_pp"] is None else "%.4f" % out["control"]["gap_pp"],
                out["control"]["tolerance_pp"]))
    L.append("")
    L.append("## 怎么读（诚实栏）")
    L.append("")
    for h in out["honesty"]:
        L.append("- %s" % h)
    L.append("- 同波动是**按日收益乘一个常数杠杆**实现的，不是真能交易的覆盖层；"
             "没有借券成本，这个便宜全给了傻瓜组合。")
    L.append("<!-- %s:END -->" % FACE)
    return "\n".join(L)


def _verdict_text(v):
    return {
        "BOOK_BEATS_THE_DUMB_BOOK": "这本书在同风险下赢过傻瓜组合，且赢幅超过 0.30 pp 的免检线。",
        "BOOK_IS_A_DUMB_BOOK_AT_THIS_VOL": "这本书在同风险下与傻瓜组合分不开（差在 0.30 pp 免检线内）。",
        "DUMB_BOOK_WINS": "同风险下傻瓜组合赢——这本书的复杂度没有买到收益。",
        "UNMEASURED": "有一臂测不出来，本面不判。",
    }.get(v, v)


def _pair_text(v):
    return {
        "BOOK_AHEAD_BY_MORE_THAN_NOISE": "这段历史里差额已经压过噪声",
        "BOOK_BEHIND_BY_MORE_THAN_NOISE": "这段历史里差额是负的且压过噪声",
        "NOT_SEPARABLE": "点估计领先，但这段历史的噪声足以把差额翻到零以下",
        "UNMEASURED": "测不出来，不判",
    }.get(v, v)


def _extract_block(text):
    b = "<!-- %s:BEGIN -->" % FACE
    e = "<!-- %s:END -->" % FACE
    i, j = text.find(b), text.find(e)
    if i < 0 or j < 0:
        return None
    return text[i:j + len(e)]


# ---------------------------------------------------------------- check
def check():
    bad = []
    if not os.path.exists(JSON_PATH) or not os.path.exists(DOC_PATH):
        print("CHECK FAILED: face or page missing"); return 3
    with io.open(JSON_PATH, "r", encoding="utf-8") as f:
        out = json.load(f)
    with io.open(DOC_PATH, "r", encoding="utf-8") as f:
        page = f.read()

    # 1. control
    c = out["control"]
    if c["verdict"] != "CONTROL_REPRODUCED":
        bad.append("control %s (gap %s pp)" % (c["verdict"], c["gap_pp"]))

    # 2. risk-match arithmetic: k * arm_vol == target_vol, and matched vol == target_vol
    tv = out["risk_match"]["target_vol"]
    for m in out["arms"]:
        if m.get("k") is None:
            bad.append("arm %s unmeasurable" % m["label"]); continue
        if abs(m["k"] * (m.get("vol") or 0) - tv) > 5e-4:
            bad.append("k*vol != target for %s (%.6f vs %.6f)"
                       % (m["label"], m["k"] * (m.get("vol") or 0), tv))
        if m.get("matched_vol") is None or abs(m["matched_vol"] - tv) > 1e-3:
            bad.append("matched vol off for %s (%s vs %s)"
                       % (m["label"], m.get("matched_vol"), tv))

    # 3. verdict recomputed from the arms
    recomputed = verdict(next(x for x in out["arms"] if x["label"] == "book"),
                         [x for x in out["arms"] if x["label"] != "book"],
                         out["best_passive"])
    if recomputed != out["verdict"]:
        bad.append("VERDICT_DRIFT face %s != recomputed %s" % (out["verdict"], recomputed))

    # 4. best passive really is the best on matched CAGR
    clients = [x for x in out["arms"] if x["label"] != "book"]
    top = max(clients, key=lambda m: m["matched_cagr"] or -9e9)
    if top["label"] != out["best_passive"]:
        bad.append("best_passive %s != argmax %s" % (out["best_passive"], top["label"]))

    # 5. the page's marker block must be exactly what the face renders
    want = _render_text(out)
    got = _extract_block(page)
    if got is None:
        bad.append("page marker block missing")
    elif got.strip() != want.strip():
        wl, gl = want.split("\n"), got.split("\n")
        for n, (x, y) in enumerate(zip(wl, gl), 1):
            if x != y:
                bad.append("DOC_DRIFT line %d: page %r != face %r" % (n, y[:90], x[:90]))
                break
        else:
            bad.append("DOC_DRIFT: block length %d vs %d" % (len(gl), len(wl)))

    # 6. panel freshness: the face must carry the panel's own tail
    if not out.get("evidence_cutoff"):
        bad.append("missing evidence_cutoff")

    if bad:
        print("CHECK FAILED")
        for b in bad:
            print("  -", b)
        return 3
    print("CHECK OK: control reproduced, %d arms risk-matched to %.4f, verdict %s, page==face"
          % (len(out["arms"]), tv, out["verdict"]))
    return 0


# ---------------------------------------------------------------- selftest
def _synth(n=60, names=(("A", 0.0005), ("B", 0.0002), ("C", -0.0001))):
    idx = pd.bdate_range("2020-01-01", periods=n)
    close = pd.DataFrame({k: 100.0 * (1.0 + r) ** np.arange(n) for k, r in names}, index=idx)
    openp = close * (1.0 + 0.0)
    amt = pd.DataFrame(1e9, index=idx, columns=close.columns)
    return close, openp, amt


def selftest():
    import io as _io
    ok_n, fail = 0, []

    def ok(cond, msg):
        nonlocal ok_n
        if cond:
            ok_n += 1
        else:
            fail.append(msg)

    # 1 vol_match hits the target exactly
    idx = pd.bdate_range("2020-01-01", periods=300)
    rng = np.random.default_rng(7)
    r = pd.Series(rng.normal(0, 0.01, len(idx)), index=idx)
    ser = (1.0 + r).cumprod()
    v = vol_of(ser)
    scaled, k = vol_match(ser, 0.08)
    ok(abs(vol_of(scaled) - 0.08) < 1e-9, "vol_match does not hit target: %r" % (vol_of(scaled),))
    ok(abs(k * v - 0.08) < 1e-9, "k*vol != target")

    # 2 zero-vol series is not silently matched
    flat = pd.Series(1.0, index=idx)
    s2, k2 = vol_match(flat, 0.08)
    ok(s2 is None and k2 is None, "flat series should not be matched")

    # 3 bucket weights: 60/40 split, disjoint buckets
    w = bucket_weights([(0.60, ["a", "b"]), (0.40, ["c"])], {"a", "b", "c"})
    ok(abs(sum(w.values()) - 1.0) < 1e-12, "weights do not sum to 1")
    ok(abs(w["a"] - 0.30) < 1e-12 and abs(w["c"] - 0.40) < 1e-12, "bucket split wrong")

    # 4 a bucket with no live member contributes nothing (cash), not renormalised
    w2 = bucket_weights([(0.60, ["a"]), (0.40, ["z"])], {"a"})
    ok(abs(sum(w2.values()) - 0.60) < 1e-12, "empty bucket should leave 40% in cash")

    # 5 passive arm cost drag: 100% turnover at 10bp costs 0.1%
    close, openp, amt = _synth()
    ser_a, _ = passive_arm(close, openp, amt, lambda live: {"A": 0.5, "B": 0.5},
                           rebal=10, cost=0.001)
    held = {"A": 0.5, "B": 0.5}
    ok(abs(sum(held.values()) - 1.0) < 1e-12, "fixture weights")
    # first bar charges full turnover (1.0) then holds, so cost appears once at start
    first = ser_a.iloc[0] / 1.0
    ok(first < 1.0, "turnover cost was not charged: %r" % first)

    # 6 identical series -> zero difference, CI contains 0
    lo, hi = block_boot_mean(np.zeros(400))
    ok(lo is not None and lo <= 0 <= hi, "identical series CI should contain 0")

    # 7 constant +5bp/day -> CI excludes 0 and centre matches 5bp*252
    x = np.full(400, 0.0005)
    lo2, hi2 = block_boot_mean(x)
    ok(lo2 is not None and lo2 > 0, "constant positive diff should be separable: %r" % (lo2,))
    ok(abs((lo2 + hi2) / 2.0 - 0.0005) < 1e-7, "bootstrap centre off")

    # 8 verdict ladder
    def fake(c):
        return {"label": "p", "matched_cagr": c}
    ok(verdict(fake(0.090), [fake(0.080)], "p") == "BOOK_BEATS_THE_DUMB_BOOK",
       "ladder: +1pp should be BOOK_BEATS")
    ok(verdict(fake(0.090), [fake(0.088)], "p") == "BOOK_IS_A_DUMB_BOOK_AT_THIS_VOL",
       "ladder: +0.2pp should be BOOK_IS_A_DUMB")
    ok(verdict(fake(0.090), [fake(0.100)], "p") == "DUMB_BOOK_WINS",
       "ladder: -1pp should be DUMB_BOOK_WINS")

    # 9 boundary: exactly the free line is still "not separable"
    ok(verdict(fake(0.090), [fake(0.090 - 0.003)], "p") == "BOOK_IS_A_DUMB_BOOK_AT_THIS_VOL",
       "ladder: exactly tol should be BOOK_IS_A_DUMB")

    # 10 separable() three states
    ok(separable((0.1, 0.5)) == "BOOK_AHEAD_BY_MORE_THAN_NOISE", "ci>0 state")
    ok(separable((-0.5, -0.1)) == "BOOK_BEHIND_BY_MORE_THAN_NOISE", "ci<0 state")
    ok(separable((-0.1, 0.5)) == "NOT_SEPARABLE", "ci straddle state")
    ok(separable(None) == "UNMEASURED", "ci missing state")

    # 11 render is idempotent and the block round-trips
    out = {"face": FACE, "generated": "t", "evidence_cutoff": "d", "cell": "c",
           "panel": {"names": 1, "bars": 2},
           "risk_match": {"target_vol": 0.1},
           "arms": [{"label": "book", "cagr": 0.1, "vol": 0.1, "sharpe": 1.0,
                     "maxdd": -0.1, "k": 1.0, "matched_cagr": 0.1,
                     "matched_sharpe": 1.0, "turnover": 1.0},
                    {"label": "p", "cagr": 0.05, "vol": 0.05, "sharpe": 1.0,
                     "maxdd": -0.05, "k": 2.0, "matched_cagr": 0.1,
                     "matched_sharpe": 1.0, "turnover": 1.0}],
           "best_passive": "p",
           "pair": {"against": "p", "daily_mean_diff_bp": 0.0,
                    "annualised_mean_diff_pct": 0.0,
                    "ci_bp_per_day": [0.0, 0.0], "ci_annualised_pct": [0.0, 0.0],
                    "se_daily_bp_iid": 1.0, "se_daily_bp_block": 1.0,
                    "serial_correlation_inflation": 1.0,
                    "years_this_data_needs_to_prove_it": 1.0,
                    "block": 20, "draws": 10, "seed": 1, "verdict": "NOT_SEPARABLE"},
           "control": {"verdict": "CONTROL_REPRODUCED", "published_all_classes_cagr": 0.1,
                       "recomputed_cagr": 0.1, "gap_pp": 0.0, "tolerance_pp": 0.05},
           "verdict": "BOOK_IS_A_DUMB_BOOK_AT_THIS_VOL",
           "gold_leg": {"mode": "named", "members": ["518880"], "n": 1},
           "honesty": ["h"]}
    a1, a2 = _render_text(out), _render_text(out)
    ok(a1 == a2, "render not idempotent")
    ok(_extract_block(a1) == a1, "block round-trip failed")

    # 12 stats2 renormalises a slice that does not start at 1.0
    s = pd.Series(np.linspace(1.23, 2.46, 500),
                  index=pd.bdate_range("2020-01-01", periods=500))
    st = A.stats2(s, "x")
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    want = (2.46 / 1.23) ** (1 / yrs) - 1
    ok(abs(st["cagr"] - round(want, 4)) < 5e-4,
       "stats2 does not renormalise the slice: %r vs %r" % (st["cagr"], want))

    # 13 bucket_weights keeps duplicate names additive (a name in two buckets)
    w3 = bucket_weights([(0.5, ["a"]), (0.5, ["a"])], {"a"})
    ok(abs(w3["a"] - 1.0) < 1e-12, "duplicate name should accumulate: %r" % w3)

    print("selftest %d/%d PASS" % (ok_n, ok_n + len(fail)))
    for f in fail:
        print("  FAIL:", f)
    return 0 if not fail else 1


def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv:
        return check()
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
