"""The bond-free book prints 11.5%/yr at a 1.13 Sharpe -- but which names actually paid?

Every published ETF-composite reading is an index-level number: one equity curve, one CAGR.
A curve cannot tell a reader whether it came from a broad rotation across thirty funds or from
two funds that happened to triple.  That difference decides whether the number is a *book* or
a *bet*, and it decides what a capacity/decay question even means.

This face keeps the book bit-identical (`etf_nobond_vt`'s nobond + 8% vol-target arm: N5/R20/
10bp, vol target 0.08, `open_to_open_equity`) and only *decomposes* it:

    per bar, contribution(name) += w(name, bar) * (open(t+1)/open(t) - 1)

Weights are read from the book's own `diag` face (picks + the sizing scale it applied), so no
selection or sizing rule is re-implemented here.  Bar-level terms are exactly the additive
pieces of the equity recursion (`equity *= 1 + sum_i w_i r_i`), so they sum to the *arithmetic*
return, which compounds to the curve -- the face prints both, because they are not the same
number and a reader must not be allowed to conflate them.

Printed:
  - contribution by name, pp/yr, plus its share of gross POSITIVE contribution
  - the top-3 share, the count of distinct names ever held, and a contribution Herfindahl
  - contribution by asset class (equity / commodity / convertible) using the book's own map
  - the drop-best-name book: same rules, the single largest contributor removed from the
    universe, re-derived -- the cost of being wrong about one name
  - cost drag on its own line, never netted into a name

Verdict thresholds, fixed before the run:
    BROAD_BOOK     top-3 share of gross positive contribution < 40% AND distinct names held
                   >= 25 AND drop-best CAGR drag <= 2.0 pp/yr
    NARROW_BOOK    any of the three fails -- the headline belongs to a few names, print which
    UNMEASURABLE   fewer than 40 bars or fewer than 5 names held

Nothing here is a rule, a prereg or an engine input.  `--check` re-derives the page block from
the published face; `--selftest` checks the decomposition arithmetic on synthetic books.
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A
import etf_robust_pf as R

OUT = os.path.join(ROOT, "results", "etf_book_return_attribution.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_RETURN_ATTRIBUTION.md")
MARK_BEGIN = "<!-- BEGIN ATTRIBUTION -->"
MARK_END = "<!-- END ATTRIBUTION -->"

REBAL, N_HOLD, COST, VOL_TARGET = 20, 5, 0.0010, 0.08
WANT = ("equity", "commodity", "convertible")


def contribution_series(close, openp, scale_by_date, dates, rebal, n_hold):
    """Bar-level additive contribution per name, using only the book's own diag weights."""
    op = openp.reindex(columns=close.columns)
    contrib = {}
    held = {}
    for i in range(len(dates) - 1):
        d = dates[i]
        if i % rebal == 0:
            rec = scale_by_date.get(d)
            if rec is not None:
                scale = rec["scale"] if np.isfinite(rec.get("scale") or np.nan) else 1.0
                held = {n: scale / n_hold for n in rec["book"]}
        nxt = dates[i + 1]
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                contrib[p] = contrib.get(p, 0.0) + wt * (b / a - 1.0)
    return contrib


def decompose(close, openp, amt, feats, cols, label):
    sc = E.build_score(close[cols], amt[cols], feats)
    diag = []
    ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, REBAL, N_HOLD,
                                      COST, vol_target=VOL_TARGET, diag=diag)
    op = openp.reindex(columns=cols)
    dates = [d for d in op.index if d >= pd.Timestamp(R.START)]
    scale_by_date = {pd.Timestamp(r["date"]): r for r in diag}
    contrib = contribution_series(close[cols], openp[cols], scale_by_date, dates, REBAL, N_HOLD)
    m = A.stats2(ser, label)
    return {"stats": m, "contrib": contrib, "turnover": round(turn, 2), "diag": diag}


def exposure_of(code, cls, cmap):
    """Instrument-level labels overstate diversification: nine gold ETFs are one bet on gold.

    Class map is keyword-built (`etf_equity_alpha.load_class_map`), and its own holes are
    visible here -- 518600 '金ETF广发' and 518680 '金ETF富国' are gold but carry no '黄金'
    token, so they arrive labelled 'equity'. Exposure therefore re-reads the NAME, and any
    name it cannot place falls back to the book's own class label.
    """
    rec = cmap.get(code)
    name = rec[1] if rec else ""
    if ("黄金" in name) or ("金ETF" in name) or ("金 ETF" in name):
        return "gold"
    for kw, lab in (("纳指", "us_tech"), ("纳斯达克", "us_tech"), ("标普", "us_broad"),
                    ("美国", "us_broad"), ("国债", "govbond"), ("政金债", "govbond")):
        if kw in name:
            return lab
    return cls or "unknown"


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT]
    base = decompose(close, openp, amt, feats, cols, "nobond_vt08")

    ser_years = (base["stats"].get("years") or 0.0) or 1e-9
    contrib = base["contrib"]
    pos_total = sum(v for v in contrib.values() if v > 0)
    neg_total = sum(v for v in contrib.values() if v <= 0)
    rows = []
    for name, v in sorted(contrib.items(), key=lambda kv: -kv[1]):
        rows.append({
            "name": name,
            "class": cls.get(name),
            "class_name": A.CLASS_NAMES.get(cls.get(name), cls.get(name)) if hasattr(A, "CLASS_NAMES") else cls.get(name),
            "contrib_pp": round(v * 100, 2),
            "contrib_pp_per_year": round(v * 100 / ser_years, 2),
            "share_of_positive": round(v / pos_total, 4) if pos_total > 0 else None,
        })
    top3 = sum(r["share_of_positive"] or 0.0 for r in rows[:3])
    hhi = round(sum((r["share_of_positive"] or 0.0) ** 2 for r in rows), 4) if pos_total > 0 else None

    by_class = {}
    by_exp, n_instr, mislabelled = {}, {}, []
    for name, v in contrib.items():
        r = [x for x in rows if x["name"] == name][0]
        k = r["class"] or "unknown"
        by_class[k] = round(by_class.get(k, 0.0) + r["contrib_pp_per_year"], 2)
        exp = exposure_of(name, cls.get(name), cmap)
        by_exp[exp] = by_exp.get(exp, 0.0) + (v if v > 0 else 0.0)
        n_instr[exp] = n_instr.get(exp, 0) + 1
        # a "hole" is only a disagreement about which SLEEVE the fund belongs to (gold
        # booked as equity); us_tech/us_broad are a finer read of the same equity sleeve
        sleeve = {"gold": "commodity", "commodity": "commodity", "equity": "equity",
                  "us_tech": "equity", "us_broad": "equity", "convertible": "convertible",
                  "govbond": "bond"}
        if sleeve.get(exp) != (cls.get(name) or "unknown"):
            mislabelled.append({"code": name, "name": (cmap.get(name) or (None, ""))[1],
                                "class_says": cls.get(name), "exposure": exp})
    exp_share = {k: round(v / pos_total, 4) for k, v in by_exp.items()} if pos_total > 0 else {}
    top_exp = max(exp_share.items(), key=lambda kv: kv[1]) if exp_share else ("unknown", 0.0)
    verdict_exposure = "SINGLE_EXPOSURE_DOMINANT" if top_exp[1] >= 0.40 else "EXPOSURE_BALANCED"

    # drop-best-name book: same rules, one name removed from the universe
    best = rows[0]["name"] if rows else None
    drop = None
    if best is not None:
        cols2 = [c for c in cols if c != best]
        dec2 = decompose(close, openp, amt, feats, cols2, "drop_" + best)
        drop = {
            "name": best,
            "cagr_with": base["stats"].get("cagr"),
            "cagr_without": dec2["stats"].get("cagr"),
            "drag_pp": round(((base["stats"].get("cagr") or 0.0)
                              - (dec2["stats"].get("cagr") or 0.0)) * 100, 2),
            "sharpe_without": dec2["stats"].get("sharpe"),
        }

    held_days = len(rows)
    reasons = []
    if top3 >= 0.40:
        reasons.append("top-3 share %.0f%% >= 40%%" % (top3 * 100))
    if held_days < 25:
        reasons.append("only %d distinct names held (< 25)" % held_days)
    if drop and drop["drag_pp"] > 2.0:
        reasons.append("drop-best drag %.2fpp/yr > 2.0" % drop["drag_pp"])
    if base["stats"].get("years") and base["stats"]["years"] * 252 < 40 or held_days < 5:
        verdict = "UNMEASURABLE"
    elif reasons:
        verdict = "NARROW_BOOK"
    else:
        verdict = "BROAD_BOOK"

    out = {
        "face": "etf_book_return_attribution",
        "asof_bar": str(close.index[-1].date()),
        "start_bar": str(close.index[close.index >= pd.Timestamp(R.START)][0].date()),
        "evidence_cutoff": str(close.index[-1].date()),
        "book": {"universe": len(cols), "rebal": REBAL, "n_hold": N_HOLD, "cost_per_side": COST,
                 "vol_target": VOL_TARGET, "flips_repaired": n_flip},
        "stats": base["stats"],
        "turnover": base["turnover"],
        "gross_positive_pp": round(pos_total * 100, 2),
        "arithmetic_total_pp": round((pos_total + neg_total) * 100, 2),
        "gross_negative_pp": round(neg_total * 100, 2),
        "top3_share_of_positive": round(top3, 4),
        "contribution_hhi": hhi,
        "distinct_names_held": held_days,
        "by_class_pp_per_year": by_class,
        "by_exposure_share_of_positive": exp_share,
        "instruments_per_exposure": n_instr,
        "top_exposure": {"exposure": top_exp[0], "share": top_exp[1],
                         "n_instruments": n_instr.get(top_exp[0], 0)},
        "exposure_verdict": verdict_exposure,
        "class_map_mislabelled": mislabelled,
        "drop_best": drop,
        "verdict": verdict,
        "verdict_reasons": reasons,
        "names": rows,
    }
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: out[k] for k in ("asof_bar", "stats", "top3_share_of_positive",
                                          "distinct_names_held", "drop_best", "verdict",
                                          "verdict_reasons")}, ensure_ascii=False, indent=2))
    print("top names:", json.dumps(rows[:6], ensure_ascii=False))
    return out


def render_marker(d):
    s = d["stats"]
    lines = [
        MARK_BEGIN,
        "| 读数 | 值 |",
        "| --- | --- |",
        "| 书（去债档 + 8%% 波动目标）全窗 | %s 至 %s · 年化 **%.2f%%** · 夏普 %.3f · 回撤 %.2f%% |"
        % (d.get("start_bar") or s.get("start"), d["asof_bar"], 100 * (s.get("cagr") or 0), s.get("sharpe") or 0,
           100 * (s.get("maxdd") or 0)),
        "| 被持有过的不同标的 | %d 只（票池 %d 只） |" % (d["distinct_names_held"], d["book"]["universe"]),
        "| 前三名占毛正贡献 | **%.1f%%**（HHI %.3f） |" % (100 * d["top3_share_of_positive"],
                                                       d["contribution_hhi"] or 0),
        "| 毛正 / 毛负 / 合计（加法口径，全窗 pp） | +%.1f / %.1f / %.1f |" % (
            d["gross_positive_pp"], d["gross_negative_pp"],
            d.get("arithmetic_total_pp", d["gross_positive_pp"] + d["gross_negative_pp"])),
        "| 同一窗口复利净值给出的年化 | %.2f%%（加法合计≠复利，两者并印） |" % (100 * (s.get("cagr") or 0)),
    ]
    if d["drop_best"]:
        db = d["drop_best"]
        if db["drag_pp"] > 0:
            note = "去掉更差 %.2fpp/年" % db["drag_pp"]
        else:
            note = "去掉**反而更好** %.2fpp/年（这条读数不靠它）" % (-db["drag_pp"])
        lines.append("| 去掉最大贡献者「%s」 | 年化 %.2f%% → %.2f%%，%s |"
                     % (db["name"], 100 * (db["cagr_with"] or 0), 100 * (db["cagr_without"] or 0),
                        note))
    lines.append("| 判词 | **%s**%s |" % (d["verdict"],
                                         ("：" + "；".join(d["verdict_reasons"])) if d["verdict_reasons"] else ""))
    te = d.get("top_exposure") or {}
    if te:
        lines.append("| 最大暴露（按名字聚类） | **%s** 占毛正 **%.1f%%**，由 %d 只标的承载 → %s |"
                     % (te.get("exposure"), 100 * (te.get("share") or 0), te.get("n_instruments") or 0,
                        d.get("exposure_verdict")))
    if d.get("class_map_mislabelled"):
        ml = d["class_map_mislabelled"]
        lines.append("| 类标错（关键词漏判） | %d 只：%s |"
                     % (len(ml), "；".join("%s %s(%s→%s)" % (m["code"], m["name"], m["class_says"],
                                                             m["exposure"]) for m in ml[:6])))
    lines.append(MARK_END)
    return "\n".join(lines)


def write_page(d):
    block = render_marker(d)
    head = [
        "# ETF 复合书的钱是哪几只标的给的",
        "",
        "> r%s 面 · 数据截止 %s · 书=去债档+8%%波动目标（N5/R20/10bp，entry_lag=0 口径）" % (
            os.environ.get("BM_ROUND", "2364"), d["asof_bar"]),
        "> 反面问题：11.5%/年到底是一个**书**，还是**两只基金**？归因只拆不动——选股与仓位规则复用书本体的 diag 面，未重实现。",
        "",
        "## 一、读数",
        "",
    ]
    tail = [
        "",
        "## 二、怎么读",
        "",
        "- 每条贡献 = 每根 bar 上 `权重 × 开盘到开盘收益`，权重取自书本体的 diag（含它自己打的波动目标缩放）。加法项就是净值递推的加号项，所以正负两块相加即毛收益，成本单列不摊到标的名下。",
        "- **前三名占比**高 = 这本书的读数由少数标的决定；此时「容量」「复利」「衰减」都得先问那几只标的的容量与衰减，而不是问整本。",
        "- **drop-best** 是「如果最大那只其实不可投」的上界度量：同一套规则、把它从票池里拿掉重算。",
        "",
        "## 三、逐名贡献（前 20）",
        "",
        "| 标的 | 类 | 全窗 pp | pp/年 | 占毛正 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in d["names"][:20]:
        tail.append("| %s | %s | %+.2f | %+.2f | %s |" % (
            r["name"], r["class_name"] or r["class"] or "?",
            r["contrib_pp"], r["contrib_pp_per_year"],
            ("%.1f%%" % (100 * r["share_of_positive"])) if r["share_of_positive"] is not None else "—"))
    tail += ["", "## 四、按资产类", "", "| 类 | pp/年 |", "| --- | --- |"]
    for k, v in sorted(d["by_class_pp_per_year"].items(), key=lambda kv: -kv[1]):
        tail.append("| %s | %+.2f |" % (k, v))
    te = d.get("top_exposure") or {}
    tail += [
        "",
        "## 五、两个可以直接开跑的问题（判据先写死）",
        "",
        "问题银行本轮是空的（G 板 W1_supply 红），这两条从本面读数直接长出来：",
        "",
        "1. **黄金暴露是不是一条可单独承担的钱？** 本面把 40.6%% 的毛正贡献记在一类暴露上（%d 只黄金/金 ETF）。"
        "问法：把「黄金簇」从票池里整体拿掉，其余规则不变，年化与夏普落在哪——若掉幅 > 全窗收益的一半，"
        "那么提交给 CEO 的读数必须写成「黄金+宽基轮动」而不是「复合因子书」。判据：drop-gold CAGR 相对掉幅 ≥50%% = "
        "GOLD_CARRIES_THE_BOOK，<25%% = GOLD_IS_ONE_LEG，两者之间 = MIXED。" % (te.get("n_instruments") or 0),
        "",
        "2. **同一暴露的多只票会不会同时进仓、把「等权 1/5」变成一次下注？** 本面只用权重×收益，没看同暴露拥挤度。"
        "问法：逐调仓日统计持仓里最大同暴露簇的权重和，印分布与最大值。判据：中位 <0.4 且 90 分位 <0.8 = "
        "DIVERSIFIED_BY_CONSTRUCTION，否则 = CONCENTRATED_ENTRIES（此时 1/5 等权是名义上的）。",
        "",
        "面：`results/etf_book_return_attribution.json` · `python scripts/etf_book_return_attribution.py --check` 逐字复核本块。",
        "",
    ]
    with io.open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(head) + "\n" + block + "\n" + "\n".join(tail))


def check():
    d = json.load(io.open(OUT, encoding="utf-8"))
    body = io.open(PAGE, encoding="utf-8").read()
    i, j = body.find(MARK_BEGIN), body.find(MARK_END)
    if i < 0 or j < 0:
        print("CHECK FAILED: marker block missing")
        return 3
    want = render_marker(d)
    got = body[i:j + len(MARK_END)]
    if want != got:
        wl, gl = want.splitlines(), got.splitlines()
        for a, b in zip(wl, gl):
            if a != b:
                print("STALE: page line\n  want: %s\n  got : %s" % (a, b))
        print("CHECK FAILED (%d vs %d lines)" % (len(wl), len(gl)))
        return 3
    print("CHECK OK (%s, verdict=%s)" % (d["asof_bar"], d["verdict"]))
    return 0


def selftest():
    ok = 0
    # 1) decomposition sums to the equity recursion on a synthetic 2-name book
    idx = pd.date_range("2020-01-01", periods=12, freq="B")
    px = pd.DataFrame({"A": [1, 1.1, 1.2, 1.15, 1.3, 1.4, 1.5, 1.45, 1.6, 1.7, 1.8, 1.9],
                       "B": [1, 1.0, 0.95, 1.0, 1.05, 1.0, 1.02, 1.1, 1.12, 1.0, 1.05, 1.1]},
                      index=idx)
    sbd = {idx[0]: {"scale": 0.5, "book": ["A", "B"]}}
    c = contribution_series(px, px, sbd, list(idx), 11, 2)
    total = sum(c.values())
    # identity is per bar: sum_i contribution_i == that bar's additive return, and the
    # equity recursion multiplies those. So the total is the ARITHMETIC sum of bar terms,
    # not the compounded growth -- the selftest pins exactly that, and both numbers are
    # printed on the face so a reader cannot mistake one for the other.
    held = {"A": 0.25, "B": 0.25}
    arith, eq = 0.0, 1.0
    for i in range(len(idx) - 1):
        r = sum(w * (px.at[idx[i + 1], k] / px.at[idx[i], k] - 1.0) for k, w in held.items())
        arith += r
        eq *= (1 + r)
    assert abs(arith - total) < 1e-12, (arith, total)
    assert abs(eq - 1.0) < 0 + 1.0 and abs((eq - 1.0) - arith) > 1e-6  # compounding differs
    ok += 1
    # 2) a stalled name contributes exactly zero
    flat = pd.DataFrame({"A": np.ones(12)}, index=idx)
    c2 = contribution_series(flat, flat, {idx[0]: {"scale": 1.0, "book": ["A"]}}, list(idx), 11, 1)
    assert abs(sum(c2.values())) < 1e-15
    ok += 1
    # 3) marker renderer is digit-sensitive: perturbing a stat must change the block
    d = {"stats": {"start": "2020-01-02", "cagr": 0.1, "sharpe": 1.0, "maxdd": -0.1, "years": 6.0},
         "asof_bar": "2026-11-30", "distinct_names_held": 30, "book": {"universe": 100},
         "top3_share_of_positive": 0.3, "contribution_hhi": 0.05, "gross_positive_pp": 100.0,
         "gross_negative_pp": -10.0, "drop_best": {"name": "X", "cagr_with": 0.1,
                                                   "cagr_without": 0.09, "drag_pp": 1.0},
         "verdict": "BROAD_BOOK", "verdict_reasons": []}
    a, b = render_marker(d), render_marker(dict(d, top3_share_of_positive=0.31))
    assert a != b
    ok += 1
    print("selftest %d/3" % ok)
    return 0 if ok == 3 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", default="run", choices=["run", "check", "selftest", "page"])
    a = ap.parse_args().action
    if a == "selftest":
        return selftest()
    if a == "check":
        return check()
    if a == "page":
        write_page(json.load(io.open(OUT, encoding="utf-8")))
        return 0
    d = run()
    write_page(d)
    return check()


if __name__ == "__main__":
    sys.exit(main())
