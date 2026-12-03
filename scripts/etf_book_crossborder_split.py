"""ETF composite -- how much of this book's money comes from cross-border (QDII) legs?

Why this question was not answerable from the faces we already print
--------------------------------------------------------------------
`etf_equity_alpha` splits the universe into equity / bond / money / commodity by name
keywords. Every QDII leg (纳指 / 标普 / 日经 / 恒生 / 中概 ...) has no bond/money keyword
and lands in "equity", so that face reports "equity 59% of gross" without ever saying how
much of that equity was overseas. For the money question that is the difference between
"our selection picked good domestic names" and "our selection happened to hold the dollar
leg" -- two very different books to size and to explain.

Method (same engine, one extra class -- not a reimplementation)
---------------------------------------------------------------
Imports the per-bar leg chain from `etf_equity_alpha.run_with_attribution` (which in turn
is the production `etf_robust_pf.open_to_open_equity` chain). The only change is the class
map: names matching CROSSBORDER_KW become their own class `crossborder`, unless they carry
a cash/bond keyword first (全球债券 / 短融 / 货币 -- those stay where they were).

Three arms, identical panel, identical cell (N5 / R20 / 10bp / bond-free):
  A  full universe          -- the production cell as published
  B  cross-border removed   -- domestic-only sleeve, score re-ranked inside it
  C  cross-border only      -- a 5-leg overseas basket on the same score
Attribution on arm A splits each bar's P&L into crossborder / equity / bond / money /
commodity, and reports the class mix of the book over rebalance dates.

Frozen criteria (declared here before the first run; a later reader can check we did not
move the line after seeing the numbers)
---------------------------------------
  H1  cagr(A) - cagr(B) >= +1.0pp/yr    the cross-border legs are a source of money
  H2  crossborder share of gross P&L >= 10%   they carry real weight
  H3  sharpe(A) > sharpe(B)             they improve risk-adjusted return
  GO        = H1 and H2 and H3
  PARTIAL   = exactly two of three
  NO_EDGE   = fewer than two
An honest NO_EDGE is a useful answer: it says the book's money is domestic selection and
the QDII legs are decoration, which is what a reader sizing it should assume.

Evidence is written with its own cutoff and panel digest so a stale face can be spotted by
comparing the tail bar, not by trusting the timestamp.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import etf_equity_alpha as EA  # noqa: E402
import etf_composite_pf as E  # noqa: E402

OUT_JSON = os.path.join(ROOT, "results", "etf_book_crossborder_split.json")
OUT_MD = os.path.join(ROOT, "research", "BENCH-ETF-BOOK-CROSSBORDER.md")

# A cash/bond keyword wins over a cross-border one: "全球债券(QDII)" is carry, not equity.
CASH_BOND_KW = ("债", "短融", "货币", "日利", "快线", "存单", "政金", "国开", "信用", "城投")
CROSSBORDER_KW = (
    "纳指", "纳斯达克", "标普", "道琼斯", "日经", "恒生", "港股", "中概", "德国", "法国",
    "亚太", "东南亚", "美国", "全球", "海外", "越南", "沙特", "印度", "日本", "韩国",
    "欧洲", "台湾", "H股",
)

# H1/H2/H3 thresholds -- frozen above, repeated here so the check can read them as data.
H1_MIN_PP = 1.0
H2_MIN_SHARE = 0.10

CLASSES = ("crossborder", "equity", "bond", "money", "commodity", "convertible", "unclassified")


def classify_crossborder(close, cls_base, cmap):
    """Promote name-matched QDII legs to their own class; cash/bond keywords win."""
    out = cls_base.copy()
    hits = []
    for c in close.columns:
        nm = cmap.get(str(c)[:6], ("", ""))[1]
        if any(k in nm for k in CASH_BOND_KW):
            continue
        if any(k in nm for k in CROSSBORDER_KW):
            out[c] = "crossborder"
            hits.append((str(c), nm))
    return out, hits


def verdict(h1_pp, h2_share, h3_bool):
    ok = int(h1_pp >= H1_MIN_PP) + int(h2_share >= H2_MIN_SHARE) + int(bool(h3_bool))
    if ok == 3:
        return "CROSSBORDER_IS_A_SOURCE_OF_MONEY", ok
    if ok == 2:
        return "HELPS_ONLY_PARTIALLY", ok
    return "NO_CROSSBORDER_EDGE", ok


def pnl_share(contrib, cls_name):
    """Share of gross P&L (sum of per-bar portfolio returns) bookkept to one class."""
    tot = sum(c[1] for c in contrib)
    part = sum(c[2].get(cls_name, 0.0) for c in contrib)
    if tot == 0:
        return float("nan")
    return part / tot


def run_arms(close, openp, amt, feats, cmap):
    cls_base = EA.classify(close.columns, cmap, close)
    cls, hits = classify_crossborder(close, cls_base, cmap)
    EA.CLASSES = CLASSES  # attribution buckets must include the new class

    score = EA.E.build_score(close, amt, feats)

    cb_cols = [c for c in close.columns if cls.get(c) == "crossborder"]
    dom_cols = [c for c in close.columns if cls.get(c) != "crossborder"]

    arms = {}
    ser_a, contrib, turn_a, mixes = EA.run_with_attribution(close, openp, amt, score, cls)
    arms["A_full"] = dict(ser=ser_a, stats=EA.stats2(ser_a, "A_full"), turnover=turn_a)

    sc_b = score.loc[:, [c for c in dom_cols if c in score.columns]]
    ser_b, _, turn_b, _ = EA.run_with_attribution(close, openp, amt, sc_b, cls)
    arms["B_domestic_only"] = dict(ser=ser_b, stats=EA.stats2(ser_b, "B_domestic"), turnover=turn_b)

    sc_c = score.loc[:, [c for c in cb_cols if c in score.columns]] if cb_cols else None
    if sc_c is not None and sc_c.shape[1] >= EA.N_HOLD:
        ser_c, _, turn_c, _ = EA.run_with_attribution(close, openp, amt, sc_c, cls)
        arms["C_crossborder_only"] = dict(ser=ser_c, stats=EA.stats2(ser_c, "C_cb_only"), turnover=turn_c)
    else:
        arms["C_crossborder_only"] = dict(ser=None, stats={"label": "C_cb_only", "note": "too few cross-border legs"},
                                          turnover=None)

    return cls, hits, score, arms, contrib, mixes, len(cb_cols), len(dom_cols)


def extract_number(x):
    """float or None -- a face that prints NaN must not be read as 0."""
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def summarize(cls, hits, arms, contrib, mixes, n_cb, n_dom, cutoff, digest):
    a = arms["A_full"]["stats"]
    b = arms["B_domestic_only"]["stats"]
    c = arms["C_crossborder_only"]["stats"]

    cagr_a, cagr_b = extract_number(a.get("cagr")), extract_number(b.get("cagr"))
    sharpe_a, sharpe_b = extract_number(a.get("sharpe")), extract_number(b.get("sharpe"))
    h1_pp = None if (cagr_a is None or cagr_b is None) else (cagr_a - cagr_b) * 100.0
    h2_share = pnl_share(contrib, "crossborder")
    h3 = None if (sharpe_a is None or sharpe_b is None) else (sharpe_a > sharpe_b)

    if h1_pp is None or not np.isfinite(h2_share) or h3 is None:
        word, ok = "UNMEASURABLE", None
    else:
        word, ok = verdict(h1_pp, h2_share, h3)

    mix_cb = [m.get("crossborder", 0.0) for m in mixes]
    out = {
        "face": "etf_book_crossborder_split",
        "question": "这本书的钱里有多少来自跨境（QDII）腿？把跨境腿单列成档后，它的贡献、份量和风险调整价值各是多少？",
        "evidence_cutoff": cutoff,
        "panel_digest": digest,
        "class_map": {"n_crossborder": n_cb, "n_domestic": n_dom, "classes": CLASSES,
                      "cash_bond_kw": list(CASH_BOND_KW), "crossborder_kw": list(CROSSBORDER_KW)},
        "crossborder_names_sample": [{"symbol": s, "name": n} for s, n in hits[:25]],
        "cell": {"n_hold": EA.N_HOLD, "rebal": EA.REBAL, "cost_bp_side": EA.COST * 1e4,
                 "execution": "decision at close t, execute at open t+1, hold to next open",
                 "universe": "bond-free (same as production cell)"},
        "arms": {k: {"stats": v["stats"], "turnover": v["turnover"]} for k, v in arms.items()},
        "attribution_share_of_gross": {
            c_name: pnl_share(contrib, c_name) for c_name in CLASSES
        },
        "crossborder_weight_in_book": {
            "mean": float(np.mean(mix_cb)) if mix_cb else 0.0,
            "max": float(np.max(mix_cb)) if mix_cb else 0.0,
            "share_of_rebalances_holding_any": float(np.mean([1.0 if x > 0 else 0.0 for x in mix_cb])) if mix_cb else 0.0,
            "n_rebalances": len(mix_cb),
        },
        "criteria": {
            "H1_min_pp": H1_MIN_PP, "H1_observed_pp": h1_pp,
            "H2_min_share": H2_MIN_SHARE, "H2_observed_share": h2_share,
            "H3_sharpe_gain": (None if (sharpe_a is None or sharpe_b is None) else sharpe_a - sharpe_b),
            "H3_passed": h3,
            "passed_count": ok,
        },
        "verdict": word,
        "reading": _reading(word, h1_pp, h2_share, h3, cagr_a, cagr_b, sharpe_a, sharpe_b, n_cb),
    }
    return out


def _reading(word, h1_pp, h2_share, h3, cagr_a, cagr_b, sharpe_a, sharpe_b, n_cb):
    if word == "UNMEASURABLE":
        return "面读不全（cagr/sharpe/份额有一项读不出），不判读——缺面不等于零。"
    pct = lambda v: "n/a" if v is None else "%.2f%%" % (v * 100.0)
    num = lambda v: "n/a" if v is None else "%.3f" % v
    base = ("全池年化 %s、去跨境 %s（差 %+.2fpp）；跨境腿占毛利 %s；夏普 %s vs %s。"
            % (pct(cagr_a), pct(cagr_b), h1_pp, pct(h2_share), num(sharpe_a), num(sharpe_b)))
    if word == "CROSSBORDER_IS_A_SOURCE_OF_MONEY":
        return base + "三条全过：跨境腿是这本书的钱源之一（%d 只可选），读者按此规模理解分散来源。" % n_cb
    if word == "HELPS_ONLY_PARTIALLY":
        return base + "三条中两条过：跨境腿有功但不足以单独当作钱源——不可对读者宣称「海外配置带来超额」。"
    return base + "未过两条：这本书的钱是境内选股，跨境腿是装饰；把它当分散来源会高估海外贡献。"


def build_digest(close):
    tail = close.index[-1]
    sig = hashlib.sha256()
    for c in close.columns:
        last = close[c].dropna()
        if len(last):
            sig.update(("%s:%0.4f:%s" % (c, float(last.iloc[-1]), str(last.index[-1].date()))).encode())
    return {"tail_bar": str(tail.date()), "n_symbols": int(close.shape[1]), "sha16": sig.hexdigest()[:16]}


def check(face_path=OUT_JSON):
    """Chain contract: face exists, criteria arithmetic is self-consistent, verdict is one of four."""
    if not os.path.exists(face_path):
        print("STALE: face missing (%s) -- run without --check" % face_path)
        return 3
    d = json.load(open(face_path, encoding="utf-8"))
    c = d["criteria"]
    passed = c["passed_count"]
    if d["verdict"] == "UNMEASURABLE":
        print("OK (unmeasurable is an honest state, not a pass)")
        return 0
    recomputed = int(c["H1_observed_pp"] >= c["H1_min_pp"]) + int(c["H2_observed_share"] >= c["H2_min_share"]) + int(bool(c["H3_passed"]))
    if recomputed != passed:
        print("CHECK FAILED: passed_count=%s but criteria recompute to %s" % (passed, recomputed))
        return 3
    expect = verdict(c["H1_observed_pp"], c["H2_observed_share"], c["H3_passed"])[0]
    if expect != d["verdict"]:
        print("CHECK FAILED: verdict=%s but criteria say %s" % (d["verdict"], expect))
        return 3
    tail = d.get("panel_digest", {}).get("tail_bar")
    print("OK %s (H1 %+.2fpp, H2 %.1f%%, H3 %s, tail %s)"
          % (d["verdict"], c["H1_observed_pp"], c["H2_observed_share"] * 100.0, c["H3_passed"], tail))
    return 0


def write_md(d):
    def pct(v, nd=2):
        return "n/a" if v is None else ("%." + str(nd) + "f%%") % (v * 100.0)

    a = d["arms"]["A_full"]["stats"]
    b = d["arms"]["B_domestic_only"]["stats"]
    c = d["arms"]["C_crossborder_only"]["stats"]
    cbw = d["crossborder_weight_in_book"]
    lines = [
        "# 跨境（QDII）腿在这本书里值多少钱",
        "",
        "generated %s | cutoff %s | panel tail %s | sha16 %s"
        % (pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z"), d["evidence_cutoff"],
           d["panel_digest"]["tail_bar"], d["panel_digest"]["sha16"]),
        "",
        "## 判词",
        "",
        "**%s**（过 %s/3 条判据）" % (d["verdict"], d["criteria"]["passed_count"]),
        "",
        d["reading"],
        "",
        "## 三臂（同一面板、同一格：N%d / R%d / %dbp / 去债宇宙）"
        % (EA.N_HOLD, EA.REBAL, EA.COST * 1e4),
        "",
        "| 臂 | 年化 | 夏普 | 最大回撤 | 均换手 |",
        "|---|---|---|---|---|",
    ]
    for label, key in (("A 全池（生产格）", "A_full"), ("B 去跨境", "B_domestic_only"),
                       ("C 只跨境", "C_crossborder_only")):
        s = d["arms"][key]["stats"]
        t = d["arms"][key].get("turnover")
        lines.append("| %s | %s | %s | %s | %s |" % (
            label, pct(s.get("cagr")),
            "n/a" if s.get("sharpe") is None else "%.3f" % s["sharpe"],
            pct(s.get("maxdd")),
            "n/a" if t is None else "%.2f" % t))
    lines += [
        "",
        "## 判据（先冻结后跑）",
        "",
        "| 判据 | 线 | 实测 | 过 |",
        "|---|---|---|---|",
        "| H1 跨境腿是钱源 | 全池−去跨境 ≥ +%.1fpp/年 | %+.2fpp | %s |"
        % (d["criteria"]["H1_min_pp"], d["criteria"]["H1_observed_pp"],
           d["criteria"]["H1_observed_pp"] >= d["criteria"]["H1_min_pp"]),
        "| H2 份量够 | 占毛利 ≥ %.0f%% | %.1f%% | %s |"
        % (d["criteria"]["H2_min_share"] * 100, d["criteria"]["H2_observed_share"] * 100,
           d["criteria"]["H2_observed_share"] >= d["criteria"]["H2_min_share"]),
        "| H3 改善风险调整 | 全池夏普 > 去跨境 | %s | %s |"
        % ("n/a" if d["criteria"]["H3_sharpe_gain"] is None else "%+.4f" % d["criteria"]["H3_sharpe_gain"],
           d["criteria"]["H3_passed"]),
        "",
        "## 这本书什么时候真的持有跨境腿",
        "",
        "- 可选的跨境标的 %d 只（占宇宙 %d 只中的 %.1f%%）"
        % (d["class_map"]["n_crossborder"],
           d["class_map"]["n_crossborder"] + d["class_map"]["n_domestic"],
           100.0 * d["class_map"]["n_crossborder"] / max(1, d["class_map"]["n_crossborder"] + d["class_map"]["n_domestic"])),
        "- 调仓日里持有跨境腿的比例 **%.1f%%**，平均权重 %.2f%%，最高 %.2f%%"
        % (cbw["share_of_rebalances_holding_any"] * 100, cbw["mean"] * 100, cbw["max"] * 100),
        "- 按类别记的毛利份额：" + "、".join(
            "%s %.1f%%" % (k, v * 100) for k, v in d["attribution_share_of_gross"].items()
            if np.isfinite(v) and abs(v) > 1e-9),
        "",
        "## 口径与诚实面",
        "",
        "- 收益按人民币计价（跨境 ETF 的汇率暴露已含在价格里），本面不另做汇率分解。",
        "- **三臂都是 base 格（不带 8% 波动目标）**：生产面发布的 11.48%（n5_vt08）是同一本书套上波动目标后的臂，两者的数字不能对照着读「差多少」。本面要答的是「跨境腿与非跨境腿的相对贡献」，所以三条腿统一在 base 格上比。",
        "- 分类靠名前缀：带「债/短融/货币/…」的标的先归资金档，再判跨境；名称既无债也无跨境词的照旧按波动率分档。",
        "- B 臂把跨境列整列摘掉后重新排序（不是在原排序上裁剪），所以「去跨境」是一个能自己选票的完整袖面。",
        "- C 臂若可选标的少于一手下限则不跑，面里如实写 note，不拿空袖当零收益。",
        "",
        "## 复跑",
        "",
        "```",
        "python scripts/etf_book_crossborder_split.py            # 生成面",
        "python scripts/etf_book_crossborder_split.py --check     # 链腿用：判据自洽",
        "python scripts/etf_book_crossborder_split.py --selftest  # 离线自检",
        "```",
    ]
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.check:
        return check()
    if args.selftest:
        return selftest()

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = EA.repair_flips(close, openp)
    print("repaired flip cells:", n_flip, flush=True)
    cmap = EA.load_class_map()

    cls, hits, score, arms, contrib, mixes, n_cb, n_dom = run_arms(close, openp, amt, feats, cmap)
    digest = build_digest(close)
    face = summarize(cls, hits, arms, contrib, mixes, n_cb, n_dom, digest["tail_bar"], digest)
    face["panel_digest"] = digest
    face["flips_repaired"] = int(n_flip)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1, default=float)
    write_md(face)

    print(json.dumps({"verdict": face["verdict"], "criteria": face["criteria"],
                      "arms": {k: {kk: v["stats"].get(kk) for kk in ("cagr", "sharpe", "maxdd")}
                               for k, v in face["arms"].items()}}, ensure_ascii=False, indent=1))
    return 0


def selftest():
    """Offline: the class promotion, the verdict arithmetic and the share maths must each fail loudly."""
    import types
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))

    # 1) name promotion: cross-border keyword promotes, cash/bond keyword wins, plain stays put
    cmap = {"513100": ("equity", "国泰纳斯达克100ETF"), "511880": ("money", "银华日利"),
            "511030": ("bond", "公司债ETF"), "510300": ("equity", "沪深300ETF"),
            "511360": ("money", "短融ETF"), "159941": ("equity", "广发纳斯达克100ETF")}
    close = pd.DataFrame({c: np.linspace(1, 1.1, 40) for c in cmap})
    base = pd.Series({c: cmap[c][0] for c in cmap})
    cls, hits = classify_crossborder(close, base, cmap)
    ok("cb promoted", cls["513100"] == "crossborder" and cls["159941"] == "crossborder")
    ok("money not promoted", cls["511880"] == "money")
    ok("bond not promoted", cls["511030"] == "bond")
    ok("domestic unchanged", cls["510300"] == "equity")
    ok("hits counted", len(hits) == 2)

    # 2) verdict arithmetic: exactly the three declared conditions, and the count gates the word
    ok("GO needs three", verdict(2.0, 0.20, True)[0] == "CROSSBORDER_IS_A_SOURCE_OF_MONEY")
    ok("two is partial", verdict(2.0, 0.20, False)[0] == "HELPS_ONLY_PARTIALLY")
    ok("one is no edge", verdict(2.0, 0.01, False)[0] == "NO_CROSSBORDER_EDGE")
    ok("boundary H1 inclusive", verdict(1.0, 0.10, True)[1] == 3)

    # 3) share maths: a class that owns nothing must be 0, and shares must sum to 1 when one class owns all
    contrib = [(pd.Timestamp("2026-01-01"), 0.02, {"crossborder": 0.01, "equity": 0.01}, 0.0),
               (pd.Timestamp("2026-01-02"), 0.03, {"crossborder": 0.03, "equity": 0.0}, 0.0)]
    ok("share 4/5", abs(pnl_share(contrib, "crossborder") - 0.8) < 1e-12)
    ok("unused class is zero", pnl_share(contrib, "bond") == 0.0)
    ok("zero denominator is NaN not 0", np.isnan(pnl_share([(pd.Timestamp("2026-01-01"), 0.0, {"bond": 0.0}, 0.0)], "bond")))

    # 4) extract_number: a NaN printed by the stats must read as None, never as 0
    ok("nan -> None", extract_number(float("nan")) is None)
    ok("None -> None", extract_number(None) is None)
    ok("0.0 stays", extract_number(0.0) == 0.0)

    # 5) the reading never claims an edge on an unmeasurable face
    r = _reading("UNMEASURABLE", 0, 0, None, None, None, None, None, 0)
    ok("unmeasurable says so", "不判读" in r)

    bad = [n for n, c in checks if not c]
    print("%d/%d PASS" % (len(checks) - len(bad), len(checks)))
    if bad:
        print("FAILED:", bad)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
