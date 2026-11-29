"""Is a book that is under water a worse place to start, or a better one?

r2233 published this book's odds (93 of 1428 twelve-month starts end under water, worst
-6.47%); r2234 put the idle cash on GC001 and cut that to 76. Both are *unconditional*
draws over all start days. But the reader who is deciding today is not a random start
day: the book is currently **below its own high** (r2233 printed "today still in the
hole, -5.69% since 2026-08-04"). The sentence in front of them is therefore not "how
often does this book lose a year" but:

    I am buying into a book that is already down.  Is that a bad start, a good start,
    or a number my sample cannot tell apart?

No published face answers that. `entry_window_yield` gives the unconditional start
distribution, `do_or_wait` prices being one open late on a sheet, `excess_predictability`
asks whether the *excess* on individual bars is forecastable from shifted state. This one
conditions the 12-month outcome on **the book's own distance below its own high** at the
start bar -- the one state variable a reader can see with no model at all.

Method (zero reimplementation: the series is `etf_book_losing_odds.build_series(1)`, the
same deliverable caliber, and the outcome statistic is that face's own `hold_outcomes` /
`describe`):

  * dd(s) = level(s) / max_{t<=s} level(t) - 1  -- the book's own water depth at start s;
  * forward 12-month total return for every start with 244 bars ahead;
  * starts bucketed by dd: NEAR_HIGH (>= -2%), SHALLOW (-5%,-2%], MID (-8%,-5%], DEEP (<= -8%);
  * is depth a timing signal?  Spearman(dd, fwd) against two nulls -- i.i.d. shuffle and
    244-bar block shuffle -- because r2232 already showed that a smooth state variable
    paired with overlapping labels produces false significance under an i.i.d. null.

Honesty rails:
  * the rebuilt series must reproduce r2233's published 93 of 1428 before anything below
    is quoted; mismatch -> `MISMATCH` and the page says not to quote;
  * overlapping 12-month windows are still one history: the non-overlapping count is
    printed beside every share (r2233 discipline);
  * an empty bucket prints None, never 0 (r98 family: "no measurement" is not "zero");
  * verdict cannot say "deep entries are better" off a null it cannot clear.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import etf_book_losing_odds as LO

FACE = "etf_book_dip_entry_odds"
JSON_PATH = os.path.join("results", FACE + ".json")
DOC_PATH = os.path.join("research", "ETF_BOOK_DIP_ENTRY_ODDS.md")
HORIZON = 244                      # the 1y horizon r2233 publishes
ENTRY_LAG = 1                      # the deliverable caliber r2233 chose
BUCKETS = (("NEAR_HIGH", -0.02), ("SHALLOW", -0.05), ("MID", -0.08), ("DEEP", None))
N_PERM = 1000
BLOCK = HORIZON
SEED = 20261129
PRIOR = {"count_losing": 93, "n": 1428, "face": "results/etf_book_losing_odds.json"}
ALPHA_P95 = 0.95                   # permutation two-sided gate


# ---------------------------------------------------------------- pure helpers
def drawdown_path(levels):
    """Distance below the running high, at every bar (0 at a new high)."""
    lv = np.asarray(levels, dtype=float)
    peak = np.maximum.accumulate(lv)
    return lv / peak - 1.0


def bucket_of(dd):
    """Deterministic bucket token for one water depth (edges are exclusive on the left)."""
    if dd >= -0.02:
        return "NEAR_HIGH"
    if dd > -0.05:
        return "SHALLOW"
    if dd > -0.08:
        return "MID"
    return "DEEP"


def _runs(mask):
    """Number of contiguous True runs -- the honest count of separate episodes."""
    m = np.asarray(mask, dtype=bool)
    if len(m) == 0:
        return 0
    return int((m[1:] & ~m[:-1]).sum() + (1 if m[0] else 0))


def _avg_rank(a):
    """Average ranks with ties handled -- dd has many exact 0.0 (new highs)."""
    a = np.asarray(a, dtype=float)
    order = np.argsort(a, kind="mergesort")
    ranks = np.empty(len(a), dtype=float)
    i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[order[j + 1]] == a[order[i]]:
            j += 1
        ranks[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    return ranks


def spearman(x, y):
    """Rank correlation without scipy; 0.0 on a constant vector."""
    rx = _avg_rank(x) - (_avg_rank(x).mean())
    ry = _avg_rank(y) - (_avg_rank(y).mean())
    sx, sy = float(np.sqrt((rx * rx).sum())), float(np.sqrt((ry * ry).sum()))
    if sx == 0.0 or sy == 0.0:
        return 0.0
    return float((rx * ry).sum() / (sx * sy))


def _block_permute(y, block, rng):
    """Shuffle contiguous blocks of indices, keeping each block's internal order."""
    n = len(y)
    nb = n // block
    if nb < 2:
        return y.copy()
    blocks = [y[i * block:(i + 1) * block] for i in range(nb)]
    order = rng.permutation(nb)
    out = np.concatenate([blocks[i] for i in order])
    tail = y[nb * block:]
    return np.concatenate([out, tail]) if len(tail) else out


def permutation_null(x, y, n_perm=N_PERM, block=BLOCK, seed=SEED):
    """Two nulls: i.i.d. shuffle of labels, and 244-bar block shuffle (r2232 lesson)."""
    rng = np.random.default_rng(seed)
    iid, blk = [], []
    y = np.asarray(y, dtype=float)
    for _ in range(n_perm):
        iid.append(abs(spearman(x, rng.permutation(y))))
        blk.append(abs(spearman(x, _block_permute(y, block, rng))))
    iid = np.asarray(iid)
    blk = np.asarray(blk)
    return {
        "draws": int(n_perm),
        "block_bars": int(block),
        "iid_p95": float(np.percentile(iid, 95)),
        "block_p95": float(np.percentile(blk, 95)),
        "block_wider_than_iid": bool(np.percentile(blk, 95) > np.percentile(iid, 95)),
    }


def condition(levels):
    """Bucket the forward 12-month outcome by the start bar's own water depth."""
    lv = np.asarray(levels, dtype=float)
    dd = drawdown_path(lv)
    n = len(lv)
    if n <= HORIZON:
        return {"horizon_bars": HORIZON, "n_starts": 0, "buckets": {}, "depth": {}}
    start_lv, fwd = LO.hold_outcomes(lv, HORIZON)
    start_dd = dd[:n - HORIZON]
    labels = np.array([bucket_of(float(d)) for d in start_dd])
    out, depth = {}, {}
    for name, edge in BUCKETS:
        mask = labels == name
        sel = fwd[mask]
        if len(sel) == 0:
            out[name] = {"n": 0, "measured": False,
                         "note": "no start ever sat in this bucket -- unmeasured, not zero"}
        else:
            d = LO.describe(sel)
            indep = LO.independent_slice(sel, HORIZON)
            d["independent"] = {"n": int(len(indep)),
                                "count_losing": int((indep < 0).sum())}
            d["spells"] = int(_runs(mask))
            d["edge_le"] = edge
            d["measured"] = True
            out[name] = d
        depth[name] = {"starts": int(mask.sum()),
                       "share_of_starts": float(mask.mean()),
                       "spells": int(_runs(mask))}
        depth[name] = {"starts": int(mask.sum()),
                       "share_of_starts": float(mask.mean())}
    rho = spearman(start_dd, fwd)
    nulls = permutation_null(start_dd, fwd)
    gate = max(nulls["block_p95"], nulls["iid_p95"])
    significant = bool(abs(rho) >= gate)
    n_blocks = int(len(fwd) // BLOCK)
    if significant:
        verdict = "DEEPER_ENTRIES_DO_BETTER" if rho > 0 else "DEEPER_ENTRIES_DO_WORSE"
    elif n_blocks < 30:
        verdict = "UNPOWERED_TO_TELL_AT_THIS_SAMPLE"
    else:
        verdict = "DEPTH_IS_NOT_A_TIMING_SIGNAL_ON_THIS_SAMPLE"
    return {
        "horizon_bars": HORIZON,
        "n_starts": int(len(fwd)),
        "buckets": out,
        "depth": depth,
        "timing_test": {
            "spearman_depth_vs_forward": rho,
            "gate_abs_rho": float(gate),
            "significant": significant,
            "effective_blocks": n_blocks,
            "nulls": nulls,
            "verdict": verdict,
        },
    }


def today_state(levels):
    """Where the book sits now -- read off the last bar, never off the wall clock."""
    lv = np.asarray(levels, dtype=float)
    dd = drawdown_path(lv)
    cur = float(dd[-1])
    peak_i = int(np.argmax(lv))
    return {
        "bar": None,                     # filled by run() from the series index
        "depth": cur,
        "bucket": bucket_of(cur),
        "since_bar": None,
        "bars_underwater": int((dd < 0).sum()),
        "bars": int(len(lv)),
        "peak_level": float(lv[peak_i]),
        "level": float(lv[-1]),
        "new_high_bars": int((dd >= 0).sum()),
        "median_depth": float(np.median(dd)),
        "p10_depth": float(np.percentile(dd, 10)),
        "worst_depth": float(dd.min()),
    }


# ---------------------------------------------------------------- engine (via r2233)
def build_series(entry_lag=ENTRY_LAG):
    """Zero reimplementation: the losing-odds face's own builder."""
    return LO.build_series(entry_lag)


def measure(ser):
    levels = [float(v) for v in ser.values]
    dates = [d.date().isoformat() if hasattr(d, "date") else str(d) for d in ser.index]
    cond = condition(levels)
    now = today_state(levels)
    now["bar"] = dates[-1]
    # first bar of the current underwater spell
    lv = np.asarray(levels, dtype=float)
    dd = drawdown_path(lv)
    i = len(lv) - 1
    while i > 0 and dd[i] < 0:
        i -= 1
    now["since_bar"] = dates[i] if dd[-1] < 0 else dates[-1]
    out = {
        "face": FACE,
        "evidence_cutoff": dates[-1],
        "caliber": {"entry_lag": ENTRY_LAG, "horizon_bars": HORIZON,
                    "rebalance": LO.REBAL, "n_hold": LO.NHOLD,
                    "cost_per_side": LO.COST, "vol_target": LO.VT,
                    "series_builder": "etf_book_losing_odds.build_series"},
        "bars": len(levels),
        "first_bar": dates[0],
        "today": now,
        "conditional": cond,
    }
    # REPRO gate against the published unconditional odds
    y1 = cond_bucket_total(cond)
    out["repro"] = {
        "prior_face": PRIOR["face"],
        "prior": {"count_losing": PRIOR["count_losing"], "n": PRIOR["n"]},
        "rebuilt": y1,
        "match": bool(y1["count_losing"] == PRIOR["count_losing"] and y1["n"] == PRIOR["n"]),
    }
    return out


def cond_bucket_total(cond):
    """The unconditional total implied by the buckets (they partition the starts)."""
    n = 0
    losing = 0
    for name, _edge in BUCKETS:
        b = cond["buckets"].get(name, {})
        if b.get("measured"):
            n += b["n"]
            losing += b["count_losing"]
    return {"n": int(n), "count_losing": int(losing),
            "share_losing": float(losing / n) if n else None}


# ---------------------------------------------------------------- selftest (hermetic)
def selftest():
    ok, fails = 0, []

    def chk(name, cond_):
        nonlocal ok
        if cond_:
            ok += 1
        else:
            fails.append(name)

    # 1. bucket edges are exclusive on the left and cover everything
    chk("bucket-near-high-zero", bucket_of(0.0) == "NEAR_HIGH")
    chk("bucket-near-high-edge", bucket_of(-0.02) == "NEAR_HIGH")
    chk("bucket-shallow-just-below", bucket_of(-0.0201) == "SHALLOW")
    chk("bucket-mid-just-below", bucket_of(-0.0501) == "MID")
    chk("bucket-deep", bucket_of(-0.0801) == "DEEP")
    chk("bucket-deep-edge", bucket_of(-0.08) == "DEEP")     # 边界归深档：DEEP = 距峰 ≤ -8%

    # 2. drawdown path: monotone rise -> all zeros; one dip -> depth exactly that dip
    chk("dd-monotone", float(np.max(np.abs(drawdown_path([1, 2, 3, 4])))) == 0.0)
    d = drawdown_path([1.0, 2.0, 1.0, 1.5])
    chk("dd-dip-depth", abs(float(d[2]) - (-0.5)) < 1e-12)
    chk("dd-recovers", abs(float(d[3]) - (-0.25)) < 1e-12)

    # 3. spearman: perfect monotone -> 1, reversed -> -1, constant -> 0
    x = np.arange(50.0)
    chk("spearman-monotone", abs(spearman(x, x * 3 + 1) - 1.0) < 1e-12)
    chk("spearman-reversed", abs(spearman(x, -x) + 1.0) < 1e-12)
    chk("spearman-constant", spearman(x, np.zeros_like(x)) == 0.0)
    # ties must not fabricate correlation
    chk("spearman-ties", abs(spearman(np.zeros(20), np.arange(20.0))) < 1e-12)

    # 4. positive control: depth genuinely predicts -> must be flagged significant
    rng = np.random.default_rng(7)
    n = 1400
    dd_det = -np.abs(rng.normal(0, 0.03, n))
    fwd_det = 5.0 * dd_det + rng.normal(0, 0.005, n)
    nt = permutation_null(dd_det, fwd_det, n_perm=200, block=244, seed=7)
    rho_det = spearman(dd_det, fwd_det)
    chk("positive-control-detected", abs(rho_det) >= max(nt["iid_p95"], nt["block_p95"]))

    # 5. negative control: independent labels -> must NOT be flagged
    rng2 = np.random.default_rng(11)
    dd_ind = -np.abs(rng2.normal(0, 0.03, n))
    fwd_ind = rng2.normal(0, 0.05, n)
    nt2 = permutation_null(dd_ind, fwd_ind, n_perm=200, block=244, seed=11)
    rho_ind = spearman(dd_ind, fwd_ind)
    chk("negative-control-not-flagged",
        abs(rho_ind) < max(nt2["iid_p95"], nt2["block_p95"]))

    # 6. block null is wider than iid null when the LABEL is smooth/overlapping (r2232 lesson)
    feat_smooth = np.cumsum(rng2.normal(0, 1, n)) / 100.0
    lab_smooth = np.cumsum(rng2.normal(0, 1, n)) / 100.0
    nt3 = permutation_null(feat_smooth, lab_smooth, n_perm=300, block=244, seed=3)
    chk("block-null-wider-than-iid", nt3["block_wider_than_iid"])
    # ... and a white label gives no such widening (the guard is not always-on)
    nt4 = permutation_null(feat_smooth, rng2.normal(0, 1, n), n_perm=300, block=244, seed=3)
    chk("block-null-not-always-wide", not nt4["block_wider_than_iid"])

    # 7. empty bucket is None/unmeasured, never zero
    cond = condition(list(np.linspace(1.0, 3.0, HORIZON + 10)))     # monotone: no DEEP starts
    chk("empty-bucket-unmeasured", cond["buckets"]["DEEP"]["measured"] is False)
    chk("empty-bucket-not-zero", "count_losing" not in cond["buckets"]["DEEP"])

    # 8. buckets partition the starts exactly (no start lost or double counted)
    lv = 1.0 + np.cumsum(rng2.normal(0.0003, 0.01, 900))
    lv = np.maximum(lv, 0.05)
    c2 = condition(list(lv))
    chk("buckets-partition", sum(b["n"] for b in c2["buckets"].values()) == c2["n_starts"])

    # 9. today_state reads the last bar, and a new high means NEAR_HIGH
    st = today_state([1.0, 1.2, 1.1])
    chk("today-depth", abs(st["depth"] - (1.1 / 1.2 - 1.0)) < 1e-12)
    chk("today-bucket", st["bucket"] == bucket_of(st["depth"]))
    chk("today-new-high", today_state([1.0, 1.1, 1.2])["bucket"] == "NEAR_HIGH")

    # 10. too-short series is unmeasured, not an exception and not a zero
    chk("short-series-unmeasured", condition([1.0, 1.1])["n_starts"] == 0)

    print(f"selftest {ok}/{ok + len(fails)} PASS")
    if fails:
        print("FAILED: " + ", ".join(fails))
        return 1
    return 0


# ---------------------------------------------------------------- render + io
def pct(x, nd=2):
    return "n/a" if x is None else f"{x * 100:.{nd}f}%"


def cny(x):
    return "n/a" if x is None else f"{x:,.0f} 元"


def headline(p):
    t = p["today"]
    c = p["conditional"]["timing_test"]
    b = p["conditional"]["buckets"].get(t["bucket"], {})
    if not b.get("measured"):
        tail = f"这个深度在本样本里没有任何起点，无法给出历史读数。"
    else:
        tail = (f"历史上落在同一档的 {b['n']} 个起点里 {b['count_losing']} 个一年后仍亏"
                f"（{pct(b['share_losing'])}，中位 {pct(b['median'])}）。")
    return (f"这本书今天距自己的最高点 **{pct(t['depth'])}**（{t['bucket']} 档）。{tail}"
            f"深度与一年后收益的秩相关 {c['spearman_depth_vs_forward']:+.3f}，"
            f"分块置换门 {c['gate_abs_rho']:.3f} → **{c['verdict']}**。")


def render(p):
    t = p["today"]
    c = p["conditional"]
    tt = c["timing_test"]
    lines = []
    lines.append(f"# 在水下入场，是不是坏起点（{p['evidence_cutoff']}）\n")
    lines.append(f"面：`{JSON_PATH}` · 脚本：`scripts/{FACE}.py` · 页面数字由数据渲染，`--check` 逐字比对\n")
    lines.append("## 一句话\n")
    lines.append(headline(p) + "\n")
    lines.append("## 今天的位置\n")
    lines.append(f"- 最新 bar：{t['bar']} · 净值 {t['level']:.4f} vs 峰值 {t['peak_level']:.4f}")
    lines.append(f"- 距峰值 {pct(t['depth'])} · 档位 **{t['bucket']}** · 本轮水下自 {t['since_bar']} 起")
    lines.append(f"- 全史 {t['bars']} 根 bar 中有 {t['bars_underwater']} 根在水下\n")
    lines.append("## 「在水下」在这本书里不是特例\n")
    lines.append(f"- 中位水位 **{pct(t['median_depth'])}**、最深 10% 的日子 {pct(t['p10_depth'])}、"
                 f"全史最深 {pct(t['worst_depth'])}")
    lines.append(f"- {t['bars']} 根 bar 里只有 {t['new_high_bars']} 根站上历史新高"
                 f"——平均约每 {t['bars'] / max(t['new_high_bars'], 1):.1f} 根 bar 才创一次新高，"
                 f"所以绝大多数日子都略低于最近一个高点。")
    lines.append(f"- 因此「今天 -{abs(t['depth']) * 100:.2f}%」不该读成「跌了很多」："
                 f"中位状态就是 {pct(t['median_depth'])}。\n")
    lines.append("## 按入场时的水位分档：一年后\n")
    lines.append("| 档位（入场时距峰值） | 起点数 | 独立段 | 占全部起点 | 一年后仍亏 | 非重叠起点 | 中位 | 最差 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for name, edge in BUCKETS:
        b = c["buckets"].get(name, {})
        rng_txt = "≥ -2%" if edge == -0.02 else ("(-5%, -2%]" if edge == -0.05 else
                                                 ("(-8%, -5%]" if edge == -0.08 else "≤ -8%"))
        if not b.get("measured"):
            lines.append(f"| {name} {rng_txt} | 0 | 0 | {pct(c['depth'][name]['share_of_starts'])} "
                         f"| 未测（本样本无起点） | — | — | — |")
            continue
        lines.append(
            f"| {name} {rng_txt} | {b['n']} | {b['spells']} | {pct(c['depth'][name]['share_of_starts'])} "
            f"| {b['count_losing']}（{pct(b['share_losing'])}） | {b['independent']['n']} "
            f"| {pct(b['median'])} | {pct(b['worst'])} |")
    lines.append("")
    deep = c["buckets"].get("DEEP", {})
    if deep.get("measured"):
        lines.append(f"读表须知：**「独立段」是这些起点来自几段连续的行情，不是几个机会**。"
                     f"DEEP 档 {deep['n']} 个起点只来自 {deep['spells']} 段——"
                     f"它看起来最好（{deep['count_losing']} 个亏钱、中位 {pct(deep['median'])}），"
                     f"但那是 {deep['spells']} 段深跌之后各自的反弹，不是一个可以反复用的档位。\n")
    lines.append("## 深度是不是一个择时信号\n")
    lines.append(f"- 秩相关（深度 vs 一年后收益）：**{tt['spearman_depth_vs_forward']:+.3f}**")
    lines.append(f"- {c['n_starts']} 个起点里有 {tt['effective_blocks']} 个非重叠一年窗"
                 f"——起点数不是样本量（r2233 纪律）")
    lines.append(f"- i.i.d. 置换 p95：{tt['nulls']['iid_p95']:.3f} · "
                 f"{tt['nulls']['block_bars']} 根成块置换 p95：{tt['nulls']['block_p95']:.3f} "
                 f"（抽 {tt['nulls']['draws']} 次）")
    lines.append(f"- 判词：**{tt['verdict']}**\n")
    lines.append("成块置换的 null 比 i.i.d. 宽，是因为水位本身是平滑的状态量而一年窗口互相重叠"
                 "——i.i.d. 打标签会给出过窄的 null（r2232 同族）。门取两者中更宽的那个。\n")
    lines.append("## 与已发布面的对账\n")
    r = p["repro"]
    lines.append(f"- 重建序列的 12 个月亏钱起点：**{r['rebuilt']['count_losing']} / {r['rebuilt']['n']}**")
    lines.append(f"- 已发布面 `{r['prior_face']}`：{r['prior']['count_losing']} / {r['prior']['n']}")
    lines.append(f"- 对账：**{'REPRODUCED' if r['match'] else 'MISMATCH'}**"
                 + ("" if r["match"] else " —— 对不上，本节以下不应被引用"))
    lines.append("")
    lines.append("## 口径\n")
    c_cal = p["caliber"]
    lines.append(f"- 引擎：`{c_cal['series_builder']}`（entry_lag={c_cal['entry_lag']}，"
                 f"调仓 {c_cal['rebalance']} bar，持 {c_cal['n_hold']} 只，"
                 f"单边 {c_cal['cost_per_side'] * 1e4:.0f}bp，波动目标 {c_cal['vol_target'] * 100:.0f}%）")
    lines.append(f"- 现金腿按 0% 计息（引擎口径）。r2234 已证现金生息把一年亏钱起点从 93 降到 76，"
                 f"那是整体上移，不改变本面对「深度 vs 结果」的相对比较。")
    lines.append(f"- 起点 {p['first_bar']} → {p['evidence_cutoff']}，共 {p['bars']} 根 bar；"
                 f"一年=244 根 bar。")
    lines.append("")
    return "\n".join(lines) + "\n"


def run():
    ser, turn, n_flip, ncols = build_series()
    p = measure(ser)
    p["policy"] = {"turnover": float(turn), "flips_repaired": int(n_flip),
                   "n_names_in_universe": int(ncols)}
    os.makedirs("results", exist_ok=True)
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    with io.open(DOC_PATH, "w", encoding="utf-8") as f:
        f.write(render(p))
    t = p["today"]
    print(f"[{FACE}] ok cutoff={p['evidence_cutoff']} bars={p['bars']} "
          f"today_depth={t['depth']:.4f} bucket={t['bucket']} "
          f"verdict={p['conditional']['timing_test']['verdict']} "
          f"repro={'REPRODUCED' if p['repro']['match'] else 'MISMATCH'}")
    return 0


def check():
    with io.open(JSON_PATH, encoding="utf-8") as f:
        published = json.load(f)
    ser, turn, n_flip, ncols = build_series()
    fresh = measure(ser)
    fresh["policy"] = {"turnover": float(turn), "flips_repaired": int(n_flip),
                       "n_names_in_universe": int(ncols)}
    if json.dumps(fresh, sort_keys=True) != json.dumps(
            {k: v for k, v in published.items() if k != "generated"},
            sort_keys=True):
        # name the first drifting field instead of only failing
        for k in sorted(fresh):
            if json.dumps(fresh[k], sort_keys=True) != json.dumps(
                    published.get(k), sort_keys=True):
                print(f"CHECK FAILED @{k}")
                return 3
        print("CHECK FAILED @shape")
        return 3
    want = render(published)
    with io.open(DOC_PATH, encoding="utf-8") as f:
        got = f.read()
    if want != got:
        for i, (a, b) in enumerate(zip(want, got)):
            if a != b:
                print(f"CHECK FAILED @char{i}")
                break
        print("CHECK FAILED @doc-length" if len(want) != len(got) else "CHECK FAILED @doc")
        return 4
    print(f"CHECK OK {JSON_PATH} + {DOC_PATH}")
    return 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
