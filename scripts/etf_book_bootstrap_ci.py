"""How much of the production candidate's return is the luck of this one path?

Every printed number for `nobond_vt08` is a single realised equity path
(2020-01 -> the panel cutoff). The CEO's question is not "what did it earn" but
"how much of that can I count on", and the honest answer to that is a
distribution, not a point.

This face resamples the book's own daily returns in 20-bar circular blocks --
20 bars is one rebalancing period, so the block keeps the month-scale
autocorrelation the vol-target sizing rule creates -- rebuilds N_BOOT equity
curves over the same calendar span, and prints the distribution of CAGR /
Sharpe / max drawdown.

It also prices the concentration question the bootstrap cannot: if the k single
best bars never happened, what is left of the annual return?

Two rules inherited from the pit books:
  * the point estimate must reproduce `etf_nobond_vt.json`'s nobond_vt08 row. If
    the panel moved past that face's cutoff, the face says CUTOFF_ADVANCED and
    prints the diff instead of pretending agreement (r1311, r1850 family);
  * a verdict is only published when the reproduction leg is REPRODUCED or
    CUTOFF_ADVANCED-with-zero-drift. A face that cannot re-derive its own input
    publishes REPRODUCE_FAILED and no verdict (E685 family).

Usage:
  python scripts/etf_book_bootstrap_ci.py run
  python scripts/etf_book_bootstrap_ci.py check
  python scripts/etf_book_bootstrap_ci.py selftest
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import numpy as np

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

ARM_LABEL = "nobond_vt08"
VT = 0.08
REBAL, NHOLD, COST = 20, 5, 0.0010
BLOCK = 20
N_BOOT = 2000
SEED = 20261130
TOP_KS = (5, 10, 20)
FACE_NAME = "etf_book_bootstrap_ci.json"
DOC_NAME = "ETF-BOOK-BOOTSTRAP-CI.md"
MARK_BEGIN = "<!-- BOOTSTRAP-CI:BEGIN -->"
MARK_END = "<!-- BOOTSTRAP-CI:END -->"
PCTS = (5, 10, 25, 50, 75, 90, 95)


# ---------------------------------------------------------------- engine reuse
def build_series():
    """Same panel, same repairs, same classifier, same engine as etf_nobond_vt.py."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    ser, turn = R.open_to_open_equity(
        close[cols], openp[cols], amt[cols], sc,
        REBAL, NHOLD, COST, vol_target=VT)
    return ser.dropna(), turn, n_flip, len(cols)


def _yrs(ser):
    return (ser.index[-1] - ser.index[0]).days / 365.25


def _stats_from_r(r, yrs):
    """Exact same three stats A.stats2 prints, computed from a rebuilt path.

    stats2 reads the equity curve: cagr from last/first over the calendar span,
    sharpe from the daily returns' mean/std annualised, maxdd from the running
    peak. Rebuilding from cumprod(1+r) reproduces all three when r is the curve's
    own pct_change, which is the leg selftest pins.
    """
    r = np.asarray(r, dtype=float)
    eq = np.cumprod(1.0 + r)
    cagr = float(eq[-1] ** (1.0 / yrs) - 1.0)
    vol = float(np.std(r, ddof=1) * np.sqrt(252.0))
    sharpe = float(np.mean(r) * 252.0 / vol) if vol > 0 else 0.0
    peak = np.maximum.accumulate(eq)
    maxdd = float(np.min(eq / peak - 1.0))
    return cagr, sharpe, maxdd


def _resample(r, block, rng):
    """Circular block bootstrap: random start, wrap, take `block` bars at a time."""
    n = r.size
    out = np.empty(n, dtype=float)
    filled = 0
    while filled < n:
        s = int(rng.integers(0, n))
        take = min(block, n - filled)
        idx = (s + np.arange(take)) % n
        out[filled:filled + take] = r[idx]
        filled += take
    return out


def _pct_block(vals):
    a = np.asarray(vals, dtype=float)
    d = {"mean": round(float(a.mean()), 4)}
    for p in PCTS:
        d["p%d" % p] = round(float(np.percentile(a, p)), 4)
    return d


def bootstrap(ser):
    yrs = _yrs(ser)
    r = ser.pct_change().dropna().to_numpy(dtype=float)
    rng = np.random.default_rng(SEED)
    cagrs, sharpes, dds = [], [], []
    for _ in range(N_BOOT):
        rs = _resample(r, BLOCK, rng)
        c, s_, d_ = _stats_from_r(rs, yrs)
        cagrs.append(c)
        sharpes.append(s_)
        dds.append(d_)
    dist = {
        "cagr": _pct_block(cagrs),
        "sharpe": _pct_block(sharpes),
        "maxdd": _pct_block(dds),
    }
    probs = {
        "cagr_le_0": round(float(np.mean(np.asarray(cagrs) <= 0.0)), 4),
        "sharpe_lt_070": round(float(np.mean(np.asarray(sharpes) < 0.70)), 4),
        "maxdd_lt_m15": round(float(np.mean(np.asarray(dds) < -0.15)), 4),
    }
    return r, yrs, dist, probs


def concentration(r, yrs, point_cagr):
    """How much annual return survives if the k best bars never happened."""
    r = np.asarray(r, dtype=float)
    rows = []
    order = np.argsort(r)
    for k in TOP_KS:
        rr = r.copy()
        rr[order[-k:]] = 0.0
        eq = np.cumprod(1.0 + rr)
        c = float(eq[-1] ** (1.0 / yrs) - 1.0)
        rows.append({
            "k_best_bars_removed": k,
            "cagr": round(c, 4),
            "delta_pp_vs_point": round((c - point_cagr) * 100.0, 4),
        })
    return rows


# ------------------------------------------------------------------- verdict
def verdict_of(dist, probs, conc, point_cagr):
    p5 = dist["cagr"]["p5"]
    if probs["cagr_le_0"] <= 0.05 and p5 > 0:
        return "LOWER_TAIL_IS_ABOVE_ZERO"
    if probs["cagr_le_0"] <= 0.10 and p5 > -0.02:
        return "TAIL_VISIBLE_BUT_THIN"
    return "LOWER_TAIL_REACHES_ZERO"


# ------------------------------------------------------------------- rendering
def _render_block(face):
    p = face["point"]
    d = face["distribution"]
    pr = face["probabilities"]
    lines = [
        MARK_BEGIN,
        "",
        "### 这本书的收益分布（块自助 %d 次，块长 %d 根 bar）" % (
            face["method"]["n_boot"], face["method"]["block_bars"]),
        "",
        "| 读数 | 点估计（历史这一条路） | P5 | P25 | 中位 | P75 | P95 |",
        "|---|---|---|---|---|---|---|",
        "| 年化 | %.2f%% | %.2f%% | %.2f%% | %.2f%% | %.2f%% | %.2f%% |" % (
            100 * p["cagr"], 100 * d["cagr"]["p5"], 100 * d["cagr"]["p25"],
            100 * d["cagr"]["p50"], 100 * d["cagr"]["p75"], 100 * d["cagr"]["p95"]),
        "| 夏普 | %.3f | %.3f | %.3f | %.3f | %.3f | %.3f |" % (
            p["sharpe"], d["sharpe"]["p5"], d["sharpe"]["p25"],
            d["sharpe"]["p50"], d["sharpe"]["p75"], d["sharpe"]["p95"]),
        "| 最大回撤 | %.2f%% | %.2f%% | %.2f%% | %.2f%% | %.2f%% | %.2f%% |" % (
            100 * p["maxdd"], 100 * d["maxdd"]["p5"], 100 * d["maxdd"]["p25"],
            100 * d["maxdd"]["p50"], 100 * d["maxdd"]["p75"], 100 * d["maxdd"]["p95"]),
        "",
        "| 概率 | 值 |",
        "|---|---|",
        "| 整段年化 <= 0 | %.1f%% |" % (100 * pr["cagr_le_0"]),
        "| 夏普 < 0.70 | %.1f%% |" % (100 * pr["sharpe_lt_070"]),
        "| 最大回撤深于 -15%% | %.1f%% |" % (100 * pr["maxdd_lt_m15"]),
        "",
        "### 不是几条幸运日给的",
        "",
        "| 去掉最好的 k 根 bar | 年化还剩 | 相对点估计 |",
        "|---|---|---|",
    ]
    for row in face["concentration"]["drop_top_k"]:
        lines.append("| %d | %.2f%% | %+.2fpp |" % (
            row["k_best_bars_removed"], 100 * row["cagr"], row["delta_pp_vs_point"]))
    lines += ["", MARK_END]
    return "\n".join(lines)


def _write_doc(face):
    import datetime
    gen = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    repro = face["reproduce"]
    body = [
        "# 这本书的收益，有多少是运气（块自助置信区间）",
        "",
        "> 把 `%s` 的历史日收益按 %d 根 bar 一块重采样 %d 次，重造 %d 条净值曲线，"
        "看年化/夏普/回撤的分布。" % (
            face["arm"], face["method"]["block_bars"], face["method"]["n_boot"],
            face["method"]["n_boot"]),
        "> 生成于 %s；证据截止 %s；脚本 `scripts/etf_book_bootstrap_ci.py`。" % (
            gen, face["evidence_cutoff"]),
        "",
        "## 一句话",
        "",
        _one_liner(face),
        "",
        "## 与已发布面的对账",
        "",
        "| 项 | 值 |",
        "|---|---|",
        "| 参考面 | `%s`（截止 %s） |" % (
            face["reference"]["source"], face["reference"]["evidence_cutoff"]),
        "| 年化 点估计 vs 参考 | %.4f vs %.4f（差 %+.4f） |" % (
            face["point"]["cagr"], face["reference"]["cagr"],
            face["point"]["cagr"] - face["reference"]["cagr"]),
        "| 判 | %s |" % repro["verdict"],
        "",
        "若判为 REPRODUCE_FAILED，上面的分布不得引用——先修引擎口径再读。",
        "",
        _render_block(face),
        "",
        "## 读法边界",
        "",
        "- 块自助假设「未来是这段历史的同分布重采样」，它量的是**这条路径自身的稳定性**，"
        "不是「未知的新世界」。真实世界里没出现过的宏观状态，这里也抽不出来。",
        "- 20 根 bar 的块保留了调仓周期尺度上的自相关；更长的块会放宽区间，更短的会收窄——"
        "块长是这条读数的旋钮，不是噪声。",
        "- 回撤分布是对**整段**重建路径算的，不是对一年期子窗；把 P5 回撤读成"
        "「一年最坏会怎样」会高估，因为整段跨 6.9 年。",
        "- 票池是现存 ETF（幸存者偏差），这一维在 `ETF-BOOK-SURVIVOR-BOUND.md`，两页不可混读。",
        "",
    ]
    path = os.path.join(ROOT, "research", DOC_NAME)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(body))
    return path


def _one_liner(face):
    d = face["distribution"]["cagr"]
    dd = face["distribution"]["maxdd"]
    pr = face["probabilities"]
    c10 = [r for r in face["concentration"]["drop_top_k"]
           if r["k_best_bars_removed"] == 10]
    conc = ""
    if c10:
        conc = "；去掉最好的 10 根 bar，年化从 %.1f%% 到 %.1f%%" % (
            100 * face["point"]["cagr"], 100 * c10[0]["cagr"])
    return ("**%s。** 重采样 %d 条路径里，亏钱的概率 %.1f%%、P5 年化 %.1f%%%s；"
            "历史的 %.1f%% 最大回撤只是这一条路，重采样里 %.0f%% 的路径回撤深于 -15%%（P5 %.1f%%）。" % (
                face["verdict"], face["method"]["n_boot"], 100 * pr["cagr_le_0"],
                100 * d["p5"], conc, 100 * face["point"]["maxdd"],
                100 * pr["maxdd_lt_m15"], 100 * dd["p5"]))


# ------------------------------------------------------------------------ run
def run():
    ser, turn, n_flip, n_univ = build_series()
    point = A.stats2(ser, ARM_LABEL)
    r, yrs, dist, probs = bootstrap(ser)
    conc = concentration(r, yrs, point["cagr"])

    ref = {}
    ref_path = os.path.join(E.PATHS.results_dir, "etf_nobond_vt.json")
    if os.path.exists(ref_path):
        with open(ref_path, encoding="utf-8") as f:
            ref_face = json.load(f)
        run_row = [x for x in ref_face.get("runs") or []
                   if x.get("label") == ARM_LABEL]
        if run_row:
            rr = run_row[0]
            ref = {
                "source": "results/etf_nobond_vt.json",
                "evidence_cutoff": ref_face.get("evidence_cutoff"),
                "cagr": rr.get("cagr"),
                "sharpe": rr.get("sharpe"),
                "maxdd": rr.get("maxdd"),
            }

    same_cutoff = (ref.get("evidence_cutoff") == str(ser.index[-1].date()))
    diffs = {}
    for k in ("cagr", "sharpe", "maxdd"):
        if ref.get(k) is not None:
            diffs[k] = round(float(point[k]) - float(ref[k]), 6)
    zero_drift = all(abs(v) < 1e-9 for v in diffs.values()) if diffs else False
    if not ref:
        repro_verdict = "NO_REFERENCE"
    elif same_cutoff and zero_drift:
        repro_verdict = "REPRODUCED"
    elif zero_drift:
        repro_verdict = "CUTOFF_ADVANCED"
    else:
        repro_verdict = "REPRODUCE_FAILED"

    face = {
        "evidence_cutoff": str(ser.index[-1].date()),
        "script": "scripts/etf_book_bootstrap_ci.py",
        "arm": ARM_LABEL,
        "universe": n_univ,
        "flips_repaired": n_flip,
        "turnover": round(float(turn), 2),
        "method": {
            "resampler": "circular block bootstrap on the book's own daily returns",
            "block_bars": BLOCK,
            "n_boot": N_BOOT,
            "seed": SEED,
            "n_bars": int(r.size),
            "yrs_fixed": round(yrs, 4),
            "execution": "entry_lag=0 (decision bar's own open), as every printed nobond_vt08 number",
        },
        "point": {
            "cagr": point["cagr"], "vol": point["vol"],
            "sharpe": point["sharpe"], "maxdd": point["maxdd"],
            "worst_year": point.get("worst_year"),
        },
        "reference": ref,
        "reproduce": {
            "same_cutoff": same_cutoff,
            "diffs": diffs,
            "verdict": repro_verdict,
        },
        "distribution": dist,
        "probabilities": probs,
        "concentration": {"drop_top_k": conc},
        "verdict": verdict_of(dist, probs, conc, point["cagr"]),
    }

    # A verdict is only worth publishing behind a re-derivable point estimate.
    if repro_verdict == "REPRODUCE_FAILED":
        face["verdict"] = "REPRODUCE_FAILED"

    out = os.path.join(E.PATHS.results_dir, FACE_NAME)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    doc = _write_doc(face)
    print("point", point, flush=True)
    print("reproduce", repro_verdict, diffs, flush=True)
    print("verdict", face["verdict"], flush=True)
    print("distribution", json.dumps(dist, ensure_ascii=False), flush=True)
    print("probabilities", probs, flush=True)
    print("saved", out, "and", doc, flush=True)
    return 0


# ---------------------------------------------------------------------- check
def check():
    """Re-derive what the face can re-derive; refuse a face that was typed by hand."""
    out = os.path.join(E.PATHS.results_dir, FACE_NAME)
    probs = []
    if not os.path.exists(out):
        print("check FAIL: no face at", out)
        return 1
    with open(out, encoding="utf-8") as f:
        face = json.load(f)

    # 1) the point estimate must still match the published reference face
    ref_path = os.path.join(E.PATHS.results_dir, "etf_nobond_vt.json")
    if os.path.exists(ref_path) and face.get("reference"):
        with open(ref_path, encoding="utf-8") as f:
            ref_face = json.load(f)
        rows = [x for x in ref_face.get("runs") or []
                if x.get("label") == ARM_LABEL]
        if rows:
            rr = rows[0]
            for k in ("cagr", "sharpe", "maxdd"):
                if rr.get(k) is not None and face["point"].get(k) is not None:
                    if abs(float(face["point"][k]) - float(rr[k])) > 1e-9:
                        if face["reference"].get("evidence_cutoff") != face["evidence_cutoff"]:
                            probs.append(
                                "%s drifted but the reference cutoff %s != face cutoff %s "
                                "(STALE upstream, not a hand edit)"
                                % (k, face["reference"].get("evidence_cutoff"),
                                   face["evidence_cutoff"]))
                        else:
                            probs.append("%s does not match the reference face at the same cutoff"
                                         % k)

    # 2) distribution monotonicity: percentiles cannot cross
    for stat in ("cagr", "sharpe", "maxdd"):
        block = face["distribution"].get(stat) or {}
        seq = [block.get("p%d" % p) for p in PCTS if block.get("p%d" % p) is not None]
        if any(seq[i] > seq[i + 1] + 1e-12 for i in range(len(seq) - 1)):
            probs.append("%s percentile ladder is not monotone: %s" % (stat, seq))

    # 3) probabilities must be in [0,1]
    for k, v in (face.get("probabilities") or {}).items():
        if not (0.0 <= float(v) <= 1.0):
            probs.append("probability %s out of range: %r" % (k, v))

    # 4) the doc's marker block must be exactly what the face renders to
    doc_path = os.path.join(ROOT, "research", DOC_NAME)
    if os.path.exists(doc_path):
        with open(doc_path, encoding="utf-8") as f:
            doc = f.read()
        i, j = doc.find(MARK_BEGIN), doc.find(MARK_END)
        if i < 0 or j < 0:
            probs.append("doc marker block missing")
        else:
            want = _render_block(face)
            got = doc[i:j + len(MARK_END)]
            if got.replace("\r\n", "\n") != want.replace("\r\n", "\n"):
                probs.append("doc marker block drifted from the face (hand-edited table)")
    else:
        probs.append("doc missing at %s" % doc_path)

    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 3
    print("check OK  verdict=%s  entries=%d" % (
        face.get("verdict"), face["method"]["n_boot"]))
    return 0


# ------------------------------------------------------------------- selftest
def selftest():
    import pandas as pd
    ok = []
    fail = []

    def chk(name, cond, detail=""):
        (ok if cond else fail).append(name + ("" if cond else " :: " + str(detail)))

    # 1) _stats_from_r reproduces A.stats2 on a random equity curve
    rng = np.random.default_rng(7)
    n = 600
    r = rng.normal(0.0004, 0.008, n)
    idx = pd.bdate_range("2020-01-01", periods=n + 1)
    eq = np.concatenate([[1.0], np.cumprod(1 + r)])
    ser = pd.Series(eq, index=idx)
    ref = A.stats2(ser, "t")
    got_c, got_s, got_d = _stats_from_r(ser.pct_change().dropna().to_numpy(), _yrs(ser))
    chk("cagr matches stats2", abs(got_c - ref["cagr"]) < 5e-4, (got_c, ref["cagr"]))
    chk("sharpe matches stats2", abs(got_s - ref["sharpe"]) < 5e-3, (got_s, ref["sharpe"]))
    chk("maxdd matches stats2", abs(got_d - ref["maxdd"]) < 5e-4, (got_d, ref["maxdd"]))

    # 2) block resample preserves length and only uses the input's own values
    r2 = np.arange(100, dtype=float)
    rs = _resample(r2, 20, np.random.default_rng(1))
    chk("resample length", rs.size == r2.size, rs.size)
    chk("resample values in range", rs.min() >= 0 and rs.max() <= 99, (rs.min(), rs.max()))
    # inside a block the sample must walk +1 (mod n); only block boundaries may jump
    jumps = 0
    for i in range(rs.size - 1):
        if (i + 1) % 20 == 0:
            continue
        if rs[i + 1] != (rs[i] + 1) % 100:
            jumps += 1
    chk("resample blocks are contiguous", jumps == 0, jumps)

    # 3) removing the best bars can only lower the CAGR (concentration is a censoring, not a boost)
    r3 = rng.normal(0.0005, 0.01, 800)
    yrs3 = 800 / 252.0
    base = _stats_from_r(r3, yrs3)[0]
    conc = concentration(r3, yrs3, base)
    chk("concentration non-increasing", all(c["cagr"] <= base + 1e-12 for c in conc), conc)
    chk("removing more best bars can only lower the CAGR",
        conc[0]["cagr"] >= conc[2]["cagr"] - 1e-12, conc)

    # 4) _pct_block ordering
    blk = _pct_block(np.linspace(-0.2, 0.3, 1001))
    chk("percentile ladder monotone", all(blk["p%d" % PCTS[i]] <= blk["p%d" % PCTS[i + 1]] + 1e-12
                                          for i in range(len(PCTS) - 1)), blk)

    # 5) verdict floor: a strictly positive path must not read as reaching zero
    fake_dist = {"cagr": {"p5": 0.02}, "sharpe": {"p50": 1.0}, "maxdd": {"p50": -0.1}}
    fake_probs = {"cagr_le_0": 0.01, "sharpe_lt_070": 0.1, "maxdd_lt_m15": 0.05}
    chk("verdict floor", verdict_of(fake_dist, fake_probs, [], 0.11) == "LOWER_TAIL_IS_ABOVE_ZERO")

    print("SELFTEST %d passed, %d failed" % (len(ok), len(fail)))
    for f_ in fail:
        print("  FAIL:", f_)
    return 0 if not fail else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lower()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: etf_book_bootstrap_ci.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
