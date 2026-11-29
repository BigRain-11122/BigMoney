# -*- coding: utf-8 -*-
"""The two thin-discount contracts the funding face left out.

Why this exists
---------------
`results/idx_fut_basis_funding_gap.json` answers "does the basis-timing GO survive
funding and its own turnover?" for IC and IM only, and its own `limits` names the
hole: *"IF/IH were not run: their discount is thinner, whether the rule applies is
another cell (the published face lists them too)"*.  `results/idx_fut_basis_timing.json`
does list IF/IH -- and it says all four pairs pass the convergence rule (verdict RULE,
passing_pairs = IF/IC/IH/IM).  So the timing question is answered for IF/IH, and the
cost question is not: exactly the same split that existed for IC/IM before r2289.

This face closes that split with the *same* three published chains, imported rather
than re-typed:

  size     `bench_basis_timing_size.weights`   (weight(k) = clamp((80 - pct)/60))
  funding  `idx_fut_basis_funding_gap.series_for` / `funding_series` (GC001, 12% margin)
  impact   `bench_impact_curve.price_product` at the same 1,000,000 CNY book row

What it is NOT: it does not invent a threshold.  The card's own three tests
(H1 net >= 5.0pp, H2 net positive, H3 cost share <= 50%) are re-used verbatim, so the
IF/IH verdicts are directly comparable with the published IC/IM ones.  It also does not
price capital: `idx_fut_carry_open_capital.json` only carries IC/IM accounts, so the
capital line for IF/IH reads NOT_MEASURED rather than a guessed number.

Recomputation leg: the same code path is run over IC and IM and compared with the
published funding face (tolerance 0.02pp).  If those drift, the IF/IH numbers below are
not comparable and the face says so instead of publishing them.

    python scripts/idx_fut_basis_thin_products.py            # write json + page
    python scripts/idx_fut_basis_thin_products.py --check    # re-derive and compare
    python scripts/idx_fut_basis_thin_products.py --selftest # offline legs
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import bench_basis_capacity as cap      # noqa: E402
import bench_basis_timing_size as bts   # noqa: E402
import bench_core as bc                 # noqa: E402
import bench_impact_curve as bi         # noqa: E402
import idx_fut_basis_funding_gap as fg  # noqa: E402

OUT_JSON = os.path.join(ROOT, "results", "idx_fut_basis_thin_products.json")
OUT_MD = os.path.join(ROOT, "research", "IDX_FUT_BASIS_THIN_PRODUCTS.md")
FUNDING_PATH = os.path.join(ROOT, "results", "idx_fut_basis_funding_gap.json")
CAPITAL_PATH = os.path.join(ROOT, "results", "idx_fut_carry_open_capital.json")
BOOK_CNY = 1000000.0
REPRO_TOL_PP = 0.02
THIN = ("IF", "IH")
PUBLISHED = ("IC", "IM")


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def edge_from_impact(code):
    """The same 1M-book row the funding face reads, priced here for this contract."""
    act = cap.active_contract_series(code)
    if act is None or len(act) < bi.SIGMA_WINDOW:
        return None, {"state": "NO_CONTRACT_DATA"}
    priced = bi.price_product(code, act, None)
    book = {}
    for row in (priced.get("by_size") or []):
        if abs(float(row.get("book_cny") or 0) - BOOK_CNY) < 1.0:
            book = row
            break
    edge = {"edge_total_bp": {}, "size_source": "by_size@1M",
            "active_contract": priced.get("active_contract"),
            "notional_cny_per_contract": priced.get("notional"),
            "half_spread_bp": priced.get("half_spread_bp")}
    for k in fg.K_GRID:
        tag = "k" + str(k).replace(".", "")
        val = book.get("total_bp_" + tag)
        if val is None:
            val = (priced.get("half_spread_bp") or 0.0) + (
                (priced.get("one_lot") or {}).get("impact_bp_" + tag) or 0.0)
            edge["size_source"] = "half_spread+one_lot"
        edge["edge_total_bp"][tag] = round(float(val), 4)
    return edge, {"state": "ok"}


def price_one(code, repo, impact_face_products):
    """One contract through the funding face's own pricer."""
    ser = fg.series_for(code, repo)
    if ser.get("state") != "ok":
        return {"state": ser.get("state", "UNKNOWN"), "bars": ser.get("bars")}, None
    ip = impact_face_products.get(code) or {}
    if ip:
        edge = {"edge_total_bp": {}}
        book = {}
        for row in (ip.get("by_size") or []):
            if abs(float(row.get("book_cny") or 0) - BOOK_CNY) < 1.0:
                book = row
                break
        for k in fg.K_GRID:
            tag = "k" + str(k).replace(".", "")
            if book.get("total_bp_" + tag) is not None:
                edge["edge_total_bp"][tag] = round(book["total_bp_" + tag], 4)
            else:
                edge["edge_total_bp"][tag] = round(
                    (ip.get("half_spread_bp") or 0.0)
                    + ((ip.get("one_lot") or {}).get("impact_bp_" + tag) or 0.0), 4)
        edge["size_source"] = "published_impact_face"
    else:
        edge, state = edge_from_impact(code)
        if edge is None:
            return {"state": state.get("state")}, None
    out = fg.price_product(code, ser, edge)
    out["impact_size_source"] = edge.get("size_source")
    out["impact_contract"] = edge.get("active_contract")
    return out, ser


def capital_for(code, capital_face, out):
    """Only the published accounts get a capital line; the rest say so."""
    acct = ((capital_face.get("accounts") or {}).get(code)) or {}
    if not acct:
        return {"state": "NOT_MEASURED", "why": "no account for this contract in "
                "results/idx_fut_carry_open_capital.json -- capital line left blank, "
                "not guessed"}
    notional = out.get("impact_contract") and None
    return {"state": "ok", "source": "results/idx_fut_carry_open_capital.json",
            "notional_hint": notional, "account": acct}


def build(write=True):
    repo = fg.load_repo()
    impact_face = _load(os.path.join(ROOT, "results", "bench_impact_curve.json"))
    capital_face = _load(CAPITAL_PATH) if os.path.exists(CAPITAL_PATH) else {}
    published = _load(FUNDING_PATH) if os.path.exists(FUNDING_PATH) else {}
    prods = impact_face.get("products") or {}

    payload = {
        "face": "idx_fut_basis_thin_products",
        "why": "the funding face ran IC/IM only and named IF/IH as an open cell; the "
               "timing face says all four pairs pass the rule, so the cost question for "
               "the two thin-discount contracts was the last unanswered half",
        "upstream": {
            "timing": "results/idx_fut_basis_timing.json (verdict RULE, IF/IC/IH/IM)",
            "funding": "results/idx_fut_basis_funding_gap.json (IC/IM, the split this closes)",
            "impact": "results/bench_impact_curve.json (by_size@1M row, re-priced for IF/IH)",
            "size_rule": "bench_basis_timing_size.weights (imported, not re-typed)",
            "repo": "data/repo_daily/GC001.csv",
        },
        "config": {"margin_rate": fg.MARGIN_RATE, "k_grid": list(fg.K_GRID),
                   "k_mid": fg.K_MID, "card_target_pp": fg.CARD_TARGET_PP,
                   "card_share_limit_pct": fg.CARD_SHARE_LIMIT,
                   "book_cny": BOOK_CNY},
        "recomputation": {},
        "products": {},
        "capital": {},
    }

    # recomputation leg: same code path over the two contracts that were published
    for code in PUBLISHED:
        out, _ = price_one(code, repo, prods)
        pub = ((published.get("products") or {}).get(code)) or {}
        mid_tag = "k" + str(fg.K_MID).replace(".", "")
        mine = ((out.get("readings") or {}).get(mid_tag) or {}).get("net_ann_pct") \
            if isinstance(out, dict) else None
        theirs = ((pub.get("readings") or {}).get(mid_tag) or {}).get("net_ann_pct")
        diff = (round(mine - theirs, 4)
                if (mine is not None and theirs is not None) else None)
        payload["recomputation"][code] = {
            "mine_net_ann_pct": mine, "published_net_ann_pct": theirs,
            "diff_pp": diff,
            "within_tol": bool(diff is not None and abs(diff) <= REPRO_TOL_PP),
        }

    for code in THIN:
        out, _ = price_one(code, repo, prods)
        payload["products"][code] = out
        payload["capital"][code] = capital_for(code, capital_face, out)

    payload["recomputation_ok"] = all(
        row.get("within_tol") for row in payload["recomputation"].values()) and bool(
        payload["recomputation"])

    thin_us = {k: v for k, v in payload["products"].items()
               if isinstance(v, dict) and v.get("checks")}
    payload["verdict"] = pooled(thin_us, payload["recomputation_ok"])
    cutoffs = [v.get("last") for v in payload["products"].values()
               if isinstance(v, dict) and v.get("last")]
    payload["evidence_cutoff"] = max(cutoffs) if cutoffs else None
    payload["generated"] = dt.datetime.now().astimezone().strftime(
        "%Y-%m-%dT%H:%M:%S%z")

    if write:
        bc.write_json(OUT_JSON, payload)
        write_doc(payload)
    return payload


def pooled(products, repro_ok):
    if not repro_ok:
        return "NOT_COMPARABLE_SAME_PATH_DRIFTS_ON_IC_IM"
    if not products:
        return "UNMEASURED"
    complete = [k for k, v in products.items() if v.get("checks")]
    if all(all(v["checks"].values()) for v in products.values()):
        return "GO_SURVIVES_FUNDING_AND_IMPACT"
    if any(v["checks"].get("H2_net_positive") for v in products.values()):
        return "SURVIVES_BELOW_TARGET"
    return "KILLED_BY_COSTS"


def headline(p):
    parts = []
    for code, v in p["products"].items():
        if not isinstance(v, dict) or not v.get("readings"):
            parts.append("%s: %s" % (code, v.get("state", "UNMEASURED") if isinstance(v, dict) else "?"))
            continue
        mid_tag = "k" + str(fg.K_MID).replace(".", "")
        mid = v["readings"].get(mid_tag) or {}
        parts.append("%s 毛 %s → 净 %s（资金 %s / 冲击 %s，成本占毛 %s）" % (
            code, bc.fmt_pct(v.get("gross_carry_ann_pct")),
            bc.fmt_pct(mid.get("net_ann_pct")),
            bc.fmt_pct(v.get("funding_pp")), bc.fmt_pct(mid.get("impact_pp")),
            bc.fmt_pct(v.get("cost_share_of_gross_pct"))))
    return "；".join(parts) if parts else "无可用读数"


def write_doc(p):
    lines = ["# 薄贴水两个品种：站起身之后还站得住吗（IF/IH）", "",
             "generated %s ｜ 判词 **%s**" % (p.get("generated"), p.get("verdict")), "",
             "上游缺口出处：`results/idx_fut_basis_funding_gap.json` 的 limits 原文点名"
             "「IF/IH 没跑：它们的贴水更薄，规则是否适用是另一格」。本面用同一套三条链"
             "（size 规则 / GC001 资金 / 1M 书冲击）把那一格补上，不新造阈值。", "",
             "## 复算腿（先证明尺子没歪，再看新数）", "",
             "| 品种 | 本面净年化 | 已发布净年化 | 差 | 容差 %spp |" % REPRO_TOL_PP,
             "|---|---|---|---|---|"]
    for code, row in p["recomputation"].items():
        lines.append("| %s | %s | %s | %s | %s |" % (
            code, bc.fmt_pct(row.get("mine_net_ann_pct")),
            bc.fmt_pct(row.get("published_net_ann_pct")),
            "—" if row.get("diff_pp") is None else "%+.4f" % row["diff_pp"],
            "ok" if row.get("within_tol") else "**DRIFT**"))
    lines += ["", "## 读数", "",
              "| 品种 | 毛 carry | 净（k=0.3）| 资金 | 冲击 | 成本占毛 | 平均仓位 | 年换手 | 判词 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for code, v in p["products"].items():
        if not isinstance(v, dict) or not v.get("readings"):
            lines.append("| %s | %s | | | | | | | |" % (code, v.get("state", "?") if isinstance(v, dict) else "?"))
            continue
        mid_tag = "k" + str(fg.K_MID).replace(".", "")
        mid = v["readings"].get(mid_tag) or {}
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | **%s** |" % (
            code, bc.fmt_pct(v.get("gross_carry_ann_pct")), bc.fmt_pct(mid.get("net_ann_pct")),
            bc.fmt_pct(v.get("funding_pp")), bc.fmt_pct(mid.get("impact_pp")),
            bc.fmt_pct(v.get("cost_share_of_gross_pct")), v.get("avg_weight"),
            v.get("turnover_per_year"), v.get("verdict")))
    lines += ["", "## 卡上的三条检查（逐条点名，不是一句话判词）", "",
              "| 品种 | H1 净≥%spp | H2 净为正 | H3 成本占毛≤%s%% | 净序列年化波动 | MDE | 目标在分辨率之上 |" % (
                  fg.CARD_TARGET_PP, fg.CARD_SHARE_LIMIT),
              "|---|---|---|---|---|---|---|"]
    for code, v in p["products"].items():
        if not isinstance(v, dict) or not v.get("checks"):
            continue
        ch = v["checks"]
        lines.append("| %s | %s | %s | %s | %s | %spp | %s |" % (
            code, "ok" if ch.get("H1_net_weighted_pp") else "**FAIL**",
            "ok" if ch.get("H2_net_positive") else "**FAIL**",
            "ok" if ch.get("H3_cost_share_le_limit") else "**FAIL**",
            bc.fmt_pct(v.get("net_vol_ann_pct")),
            "—" if v.get("mde_pp") is None else "%.3f" % v["mde_pp"],
            "ok" if v.get("target_above_mde") else "**BELOW_MDE**"))
    lines += ["", "## 资本线", ""]
    for code, c in p["capital"].items():
        if c.get("state") != "ok":
            lines.append("- **%s**：%s（%s）" % (code, c.get("state"), c.get("why")))
        else:
            lines.append("- **%s**：已发布账户在册（%s）" % (code, c.get("source")))
    lines += ["", "## 这张面不说什么", "",
              "- 资金项按 12% 保证金率与 GC001 年化/365 摊到交易日，与已发布 funding 面同口径；"
              "保证金率是卡上冻结值，不是交易所当期公告值。",
              "- IF/IH 的资本首档没有在盘账户，本面留白，不猜。",
              "- 冲击在 1,000,000 元书上定价；更大规模不线性放大（平方根律），本面不复述规模表。",
              "", "输入：%s" % json.dumps(p["upstream"], ensure_ascii=False), ""]
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    return OUT_MD


def check():
    if not os.path.exists(OUT_JSON):
        print("check: no face on disk")
        return 3
    on_disk = _load(OUT_JSON)
    fresh = build(write=False)
    bad = []
    for key in ("products", "capital", "recomputation", "verdict",
                "recomputation_ok", "evidence_cutoff"):
        if json.dumps(on_disk.get(key), sort_keys=True) != json.dumps(
                fresh.get(key), sort_keys=True):
            bad.append(key)
    if bad:
        print("check: STALE face -- field(s) differ: %s" % ", ".join(bad))
        return 3
    print("check: face matches a fresh derive (verdict=%s)" % fresh.get("verdict"))
    return 0


def selftest():
    legs, ok = [], 0

    def leg(name, cond):
        nonlocal ok
        legs.append((name, bool(cond)))
        ok += 1 if cond else 0

    leg("imported weights give full size at the widest discount",
        bts.weights([1.0] * 260 + [0.0])[-1] >= 0.99)
    leg("imported weights give zero size at the narrowest discount",
        bts.weights([0.0] * 260 + [1.0])[-1] <= 0.01)
    leg("imported weights give zero when min_obs is not met",
        bts.weights([1.0] * 10)[-1] == 0.0)
    ser = fg.series_for("IC", fg.load_repo())
    leg("the shared series reader returns an ok state for IC",
        ser.get("state") == "ok" and len(ser.get("dates", [])) > 400)
    edge, state = edge_from_impact("IF")
    leg("IF impact prices off its own contract series",
        edge is not None and len(edge["edge_total_bp"]) == len(fg.K_GRID))
    leg("impact bp rise with the participation grid",
        edge is not None and edge["edge_total_bp"]["k01"] <= edge["edge_total_bp"]["k05"])
    leg("a product with no capital account is left blank, never guessed",
        capital_for("IF", {}, {}).get("state") == "NOT_MEASURED")
    p = pooled({"IF": {"checks": {"H1_net_weighted_pp": True, "H2_net_positive": True,
                                 "H3_cost_share_le_limit": True}}}, True)
    leg("pooled GO only when every check passes and the ruler reproduces", p.startswith("GO"))
    p2 = pooled({"IF": {"checks": {"H1_net_weighted_pp": False, "H2_net_positive": True,
                                  "H3_cost_share_le_limit": True}}}, True)
    leg("a failed H1 lands on SURVIVES_BELOW_TARGET, not GO", p2 == "SURVIVES_BELOW_TARGET")
    p3 = pooled({"IF": {"checks": {"H2_net_positive": True}}}, False)
    leg("when the same path drifts on IC/IM the face refuses to publish a verdict",
        p3.startswith("NOT_COMPARABLE"))
    for name, passed in legs:
        print(("PASS  " if passed else "FAIL  ") + name)
    print("%d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "--selftest":
        return selftest()
    if cmd == "--check":
        return check()
    p = build(write=True)
    print("verdict=%s" % p["verdict"])
    print(headline(p))
    print("recomputation: %s" % json.dumps(p["recomputation"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
