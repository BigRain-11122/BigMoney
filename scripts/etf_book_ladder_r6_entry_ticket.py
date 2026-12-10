"""The ladder's last rung carries 22.9M -- what does it cost to step in? (r2706)

r2702 built the ladder and quoted each rung at a flat 10bp; r2704 put the year
gate on the rung books; r2705 priced the first held rung (3, the 9.42M one) with
the book's own square-root impact. The ladder's LAST rung (6) carries 22,944,115
-- 12.80x the baseline book -- and nobody has asked what its ticket costs.

This face answers only the ENTRY ticket, on the same ruler as r2705:

* picks and scale come from the published ladder's rung 6 (not rebuilt);
* the ceiling is re-derived with the ruler's own `ceilings_for` and compared to
  the published one. The published scale is stored to six decimals, so a coin
  or two of rounding is expected; the tolerance is that statement, not a free
  pass (published vs derived is printed either way);
* the one-off rows, per-name participation and the k=5/10/20 totals are the
  same functions r2705 used (`one_off_rows` / `one_off_totals`), imported, so
  the two tickets are the same arithmetic;
* payback is computed on FLAT annual rates (the ladder's own cagr_full), because
  this face does not replay the engine. The annual impact toll at 22.9M is the
  next gate, and it is NOT measured here -- the page says so.

Verdict (frozen):
* the re-derived ceiling does not match the published one -> LADDER_RUNG_NOT_REPRODUCED;
* a target name has no ADV on the pricing bar -> R6_TICKET_NOT_PRICED;
* one-off payback <= 5 td -> R6_ENTRY_IS_A_WEEK / <= 21 td -> R6_ENTRY_IS_A_MONTH
  / else R6_ENTRY_IS_A_MATERIAL (the bands are r2705's own `payback_flag`);
* separately, `scaling` says whether the entry cost grew slower than the capital
  (SUBLINEAR) or not (LINEAR_OR_WORSE) -- a ratio of two printed numbers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_binding_leg_swap as S                  # noqa: E402  the ruler (ceilings_for)
import etf_book_production as P                        # noqa: E402  the panel
import etf_book_ladder_ticket_impact as T              # noqa: E402  the ticket arithmetic and bands

SCHEMA = "etf-book-ladder-r6-entry-ticket/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_ladder_r6_entry_ticket.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_LADDER_R6_ENTRY_TICKET.md")
LADDER = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")
TICKET3 = os.path.join(ROOT, "results", "etf_book_ladder_ticket_impact.json")

TARGET_RUNG = 6
BASE_RUNG = 0
K_VALUES = T.K_VALUES                  # (5, 10, 20) -- the same k family, not a new one
CEIL_TOL_CNY = 5.0                     # six-decimal scale rounding: rung 6 differs by 2 yuan
PUNITIVE = None                        # resolved from T's own import at runtime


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


def _r6(v):
    return None if v is None else round(float(v), 6)


def _fmt(v):
    return "n/a" if v is None else f"{v:,.0f}"


# ---------------------------------------------------------------- verdict
def scaling_word(cost_multiple, capital_multiple):
    """The entry rate grew slower than the capital, or it did not."""
    if cost_multiple is None or capital_multiple is None:
        return None
    return "SUBLINEAR" if cost_multiple < capital_multiple else "LINEAR_OR_WORSE"


def entry_verdict(join_ok, unmeasured, days):
    if not join_ok:
        return "LADDER_RUNG_NOT_REPRODUCED"
    if unmeasured:
        return "R6_TICKET_NOT_PRICED"
    flag = T.payback_flag(days)
    return {"ONE_OFF_IS_A_WEEK": "R6_ENTRY_IS_A_WEEK",
            "ONE_OFF_IS_A_MONTH": "R6_ENTRY_IS_A_MONTH",
            "ONE_OFF_IS_MATERIAL": "R6_ENTRY_IS_A_MATERIAL",
            "NO_PAYBACK_FROM_RETURN": "R6_ENTRY_NOT_PAYABLE"}[flag]


# ---------------------------------------------------------------- build
def build(panel=None):
    t0 = datetime.now()
    ladder = _read_json(LADDER) or {}
    by_rung = {int(x["rung"]): x for x in ladder.get("rungs") or []}
    target = by_rung.get(TARGET_RUNG)
    base = by_rung.get(BASE_RUNG)
    if target is None or base is None:
        raise SystemExit("ladder face does not carry rung %d and rung %d" % (TARGET_RUNG, BASE_RUNG))

    if panel is None:
        close, openp, amt, score, cls, n_flip = P.prep_panel()
    else:
        close, openp, amt = panel[0], panel[1], panel[2]
        n_flip = None

    picks = list(target["picks"])
    scale = float(target["scale"])
    nav = float(target["strict_ceiling_cny"])
    bar = str(target["strict_ceiling_day"])

    join = {"ok": False, "published_ceiling_cny": round(nav, 2), "derived_ceiling_cny": None,
            "diff_cny": None, "tol_cny": CEIL_TOL_CNY, "missing_names": None,
            "why": "the pricing bar is not in the panel"}
    rows, totals = [], {}
    if bar in amt.index:
        w = scale / max(1, len(picks))
        ceil_rows, miss = S.ceilings_for([(s, w) for s in picks], bar)
        derived = (min(float(x["strict_ceiling_cny"]) for x in ceil_rows)
                   if ceil_rows else None)
        diff = (round(derived - nav, 2) if derived is not None else None)
        ok = (derived is not None and not miss and abs(diff) <= CEIL_TOL_CNY)
        join = {"ok": ok, "published_ceiling_cny": round(nav, 2),
                "derived_ceiling_cny": round(derived, 2) if derived is not None else None,
                "diff_cny": diff, "tol_cny": CEIL_TOL_CNY,
                "missing_names": list(miss or []),
                "why": ("derived with the published six-decimal scale; the gap is scale rounding"
                        if ok and diff else ("missing ADV for " + ",".join(miss or [])
                                             if miss else "ceiling gap beyond the rounding band"))}
        rows = T.one_off_rows(picks, scale, amt.loc[bar], nav)
        totals = {("k_%g" % k): T.one_off_totals(rows, k) for k in K_VALUES}

    invested = round(sum(r["notional_cny"] for r in rows), 2)
    unmeasured = any(r.get("missing_adv") for r in rows) or not rows
    annual_t = nav * float(target["cagr_full"]) if target.get("cagr_full") is not None else None
    annual_b = (float(base["strict_ceiling_cny"]) * float(base["cagr_full"])
                if base.get("cagr_full") is not None else None)
    annual_extra = (annual_t - annual_b) if (annual_t is not None and annual_b is not None) else None
    pay = T.payback_days((totals.get("k_10") or {}).get("cost_cny"), annual_extra)

    cmp = _read_json(TICKET3) or {}
    cmp_target = cmp.get("target") or {}
    cmp_ceiling = cmp_target.get("ceiling_cny")
    cmp_bp = ((cmp.get("one_off") or {}).get("totals") or {}).get("k_10", {}).get("cost_bp")
    cmp_cny = ((cmp.get("one_off") or {}).get("totals") or {}).get("k_10", {}).get("cost_cny")
    cmp_pay = (cmp.get("one_off") or {}).get("payback_days_k10")
    cost_bp = (totals.get("k_10") or {}).get("cost_bp")
    capital_multiple = _r6(nav / cmp_ceiling) if cmp_ceiling else None
    cost_bp_multiple = _r6(cost_bp / cmp_bp) if (cost_bp is not None and cmp_bp) else None

    verdict = entry_verdict(join["ok"], unmeasured, pay)
    payload = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": ladder.get("evidence_cutoff"),
        "source": {"ladder": "results/etf_book_capacity_ladder.json",
                   "ladder_sha16": _sha16(LADDER),
                   "ticket_rung3": "results/etf_book_ladder_ticket_impact.json",
                   "ticket_rung3_sha16": _sha16(TICKET3),
                   "ruler": "etf_book_binding_leg_swap.ceilings_for",
                   "ticket_arithmetic": "etf_book_ladder_ticket_impact.one_off_rows / one_off_totals",
                   "panel_flips_repaired": n_flip},
        "criteria": {"target_rung": TARGET_RUNG, "base_rung": BASE_RUNG,
                     "k_values": list(K_VALUES), "ceil_tol_cny": CEIL_TOL_CNY,
                     "payback_week_td": T.PAYBACK_WEEK, "payback_month_td": T.PAYBACK_MONTH},
        "target": {"rung": TARGET_RUNG, "ceiling_cny": round(nav, 2), "picks": picks,
                   "scale": round(scale, 6), "n": len(picks),
                   "decided_bar": target.get("decided_bar"),
                   "is_decision_bar": target.get("is_decision_bar"),
                   "priced_on_bar": bar,
                   "cagr_full": target.get("cagr_full"), "cagr_oos": target.get("cagr_oos"),
                   "maxdd_full": target.get("maxdd_full"),
                   "multiple_vs_base": target.get("multiple_vs_base")},
        "baseline": {"rung": BASE_RUNG, "ceiling_cny": base.get("strict_ceiling_cny"),
                     "cagr_full": base.get("cagr_full")},
        "join": join,
        "one_off": {"rows": rows, "totals": totals,
                    "invested_cny": invested, "cash_cny": round(nav - invested, 2),
                    "nav_cny": round(nav, 2),
                    "max_participation": (max(r["participation"] for r in rows)
                                          if rows and all(r["participation"] is not None for r in rows)
                                          else None)},
        "money": {"annual_net_target_flat_cny": round(annual_t, 2) if annual_t is not None else None,
                  "annual_net_baseline_flat_cny": round(annual_b, 2) if annual_b is not None else None,
                  "annual_extra_flat_cny": round(annual_extra, 2) if annual_extra is not None else None},
        "payback_days_k10": pay,
        "payback_flag": T.payback_flag(pay),
        "compare_rung3": ({"ceiling_cny": cmp_ceiling, "cost_bp_k10": cmp_bp,
                           "cost_cny_k10": cmp_cny, "payback_days_k10": cmp_pay,
                           "capital_multiple": capital_multiple,
                           "cost_bp_multiple": cost_bp_multiple,
                           "note": "rung 3 is r2705's face; both tickets are the same arithmetic"}
                          if cmp_target else None),
        "scaling": scaling_word(cost_bp_multiple, capital_multiple),
        "verdict": verdict,
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1),
    }
    payload["sentences"] = sentences(payload)
    payload["sentence"] = payload["sentences"][0]
    return payload


# ---------------------------------------------------------------- sentences
def sentences(p):
    if p.get("verdict") == "LADDER_RUNG_NOT_REPRODUCED":
        return ["用同一条尺子重推第 %d 级上限，和已发布的值对不上（%s；发布 %s / 重推 %s）——"
                "这说明量到的不是同一本书，不给票面读数。"
                % (TARGET_RUNG, (p.get("join") or {}).get("why"),
                   _fmt((p.get("join") or {}).get("published_ceiling_cny")),
                   _fmt((p.get("join") or {}).get("derived_ceiling_cny")))]
    if p.get("verdict") == "R6_TICKET_NOT_PRICED":
        return ["第 %d 级今天的票面里有名字没有成交额读数，按惩罚率也拼不出一张完整的票——不给参数级价格。"
                % TARGET_RUNG]
    t, o = p.get("target") or {}, p.get("one_off") or {}
    k10 = (o.get("totals") or {}).get("k_10") or {}
    c = p.get("compare_rung3") or {}
    out = ["梯子最后一级 %s 元（基线书的 %.2f 倍）：今天一次性建仓 %.2fbp、%s 元"
           "（k=10，最挤名字 %.2f%% 参与率），按这一级自己的平成本年化 %.2f%%，"
           "比基线书低 %.2fpp；一次性门票按平成本回本 %s 个交易日。"
           % (_fmt(t.get("ceiling_cny")), float(t.get("multiple_vs_base") or 0.0),
              float(k10.get("cost_bp") or 0.0), _fmt(k10.get("cost_cny")),
              100.0 * float(o.get("max_participation") or 0.0),
              100.0 * float(t.get("cagr_full") or 0.0),
              100.0 * (float((p.get("baseline") or {}).get("cagr_full") or 0.0)
                       - float(t.get("cagr_full") or 0.0)),
              p.get("payback_days_k10"))]
    if c:
        out.append("和 r2705 的 9.42M 那一级放在同一把尺子上：%s 元那一级 %.2fbp / %s 元 / %s 个交易日；"
                   "这一级资本是它的 %.2f 倍、门票率只是 %.2f 倍（%s）——贵的是「持有」不是「进场」，"
                   "年度冲击这一级还没量，是下一张面。"
                   % (_fmt(c.get("ceiling_cny")), float(c.get("cost_bp_k10") or 0.0),
                      _fmt(c.get("cost_cny_k10")), c.get("payback_days_k10"),
                      float(c.get("capital_multiple") or 0.0),
                      float(c.get("cost_bp_multiple") or 0.0),
                      "平方根在成本这一侧也成立" if p.get("scaling") == "SUBLINEAR"
                      else "门票率涨得比资本快"))
    out.append("口径：picks/scale 取自已发布梯子第 %d 级，上限用尺子自己重推（差 %s 元＝scale 六位小数舍入）；"
               "年化与回本都是平 10bp 读数，不含这一级自己的年度冲击、税与日内路径。"
               % (TARGET_RUNG, _fmt((p.get("join") or {}).get("diff_cny"))))
    return out


# ---------------------------------------------------------------- render
def render_md(p):
    t, o, m = p.get("target") or {}, p.get("one_off") or {}, p.get("money") or {}
    L = ["# 梯子最后一级的入场票面（r2706）", ""]
    L.append("> 机器件：`results/etf_book_ladder_r6_entry_ticket.json` · schema `%s` · 证据截止 **%s** · 生成 %s"
             % (p.get("schema"), p.get("evidence_cutoff"), p.get("generated")))
    L.append("")
    L.append("## 问题")
    L.append("")
    L.append("r2702 的梯子把书从 %s 抬到 %s（第 %d 级，基线书的 %.2f 倍），r2705 只给第一只"
             "真持腿那一级（9.42M）定了价。这一页只回答：**最后一级今天建仓，门票多少钱。**"
             % (_fmt((p.get("baseline") or {}).get("ceiling_cny")), _fmt(t.get("ceiling_cny")),
                TARGET_RUNG, float(t.get("multiple_vs_base") or 0.0)))
    L.append("")
    L.append("## 读数")
    L.append("")
    L.append("| k（1% 参与率的冲击 bp） | 一次性成本 bp | 一次性成本 元 |\n|---|---|---|")
    for k in K_VALUES:
        row = (o.get("totals") or {}).get("k_%g" % k) or {}
        L.append("| %g | %.2f | %s |" % (k, float(row.get("cost_bp") or 0.0), _fmt(row.get("cost_cny"))))
    L.append("")
    L.append("* 票面：买入 %s 元（%d 只等权，scale %.6f），现金 %s 元；最挤名字参与率 %.2f%%。"
             % (_fmt(o.get("invested_cny")), len(o.get("rows") or []),
                float(t.get("scale") or 0.0), _fmt(o.get("cash_cny")),
                100.0 * float(o.get("max_participation") or 0.0)))
    L.append("* 平成本年化：这一级 %.2f%%，基线 %.2f%%（差 %+.2fpp）；年度净额 %s 元 vs %s 元。"
             % (100.0 * float(t.get("cagr_full") or 0.0),
                100.0 * float((p.get("baseline") or {}).get("cagr_full") or 0.0),
                100.0 * (float(t.get("cagr_full") or 0.0)
                         - float((p.get("baseline") or {}).get("cagr_full") or 0.0)),
                _fmt(m.get("annual_net_target_flat_cny")), _fmt(m.get("annual_net_baseline_flat_cny"))))
    L.append("* 一次性门票按平成本回本 **%s 个交易日**（%.2f 个交易日＝一周档）。"
             % (p.get("payback_days_k10"), T.PAYBACK_WEEK))
    c = p.get("compare_rung3") or {}
    if c:
        L.append("")
        L.append("## 和 9.42M 那一级同一把尺子")
        L.append("")
        L.append("| 路线 | 资本 元 | k=10 门票 bp | 门票 元 | 回本 td |\n|---|---|---|---|---|")
        L.append("| 第 3 级（r2705） | %s | %.2f | %s | %s |"
                 % (_fmt(c.get("ceiling_cny")), float(c.get("cost_bp_k10") or 0.0),
                    _fmt(c.get("cost_cny_k10")), c.get("payback_days_k10")))
        k10 = (o.get("totals") or {}).get("k_10") or {}
        L.append("| 第 6 级（本页） | %s | %.2f | %s | %s |"
                 % (_fmt(t.get("ceiling_cny")), float(k10.get("cost_bp") or 0.0),
                    _fmt(k10.get("cost_cny")), p.get("payback_days_k10")))
        L.append("")
        L.append("资本 %.2f 倍、门票率 %.2f 倍 → **%s**。"
                 % (float(c.get("capital_multiple") or 0.0), float(c.get("cost_bp_multiple") or 0.0),
                    "进场的价格涨得比资本慢" if p.get("scaling") == "SUBLINEAR"
                    else "进场的价格涨得不比资本慢"))
    L.append("")
    L.append("## 诚实边界")
    L.append("")
    L.append("1. **只算进场，不算持有**：这一级的年度冲击（把同一本书在自己的 22.9M 上重放 k 档）"
             "还没量——r2705 在 9.42M 上量到 k=10 时 -1.03pp，22.9M 只会更重，不在这里猜。")
    L.append("2. 回本用平成本年化，分母是「这一级净额 − 基线净额」；真实回本要等年度冲击落地后重算。")
    L.append("3. picks/scale 取自已发布梯子；上限重推与发布值差 %s 元（scale 六位小数舍入，容差 %.0f 元），"
             "不是另一本书。" % (_fmt((p.get("join") or {}).get("diff_cny")), CEIL_TOL_CNY))
    L.append("4. 一次性票面按「全仓买入这一级」定价，不含从基线书过渡的换手；冲击模型用决策日已知 120 日成交额，不含税。")
    L.append("")
    L.append("## 判词规则（冻结）")
    L.append("")
    for line in ["重推上限对不上已发布值 -> LADDER_RUNG_NOT_REPRODUCED",
                 "有名字没有 ADV -> R6_TICKET_NOT_PRICED",
                 "回本 <= %g td -> R6_ENTRY_IS_A_WEEK / <= %g td -> R6_ENTRY_IS_A_MONTH / 其余 -> R6_ENTRY_IS_A_MATERIAL"
                 % (T.PAYBACK_WEEK, T.PAYBACK_MONTH),
                 "门票率倍数 < 资本倍数 -> SUBLINEAR，否则 LINEAR_OR_WORSE"]:
        L.append("* " + line)
    L.append("")
    L.append("**判词：`%s` · 规模词：`%s`**" % (p.get("verdict"), p.get("scaling")))
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


# ---------------------------------------------------------------- check
def check_payload(p, ladder=None):
    errs = []
    if p.get("schema") != SCHEMA:
        errs.append("schema")
    j = p.get("join") or {}
    if j.get("ok") and j.get("diff_cny") is not None and abs(j["diff_cny"]) > CEIL_TOL_CNY:
        errs.append("join tolerance")
    if j.get("ok") and j.get("missing_names"):
        errs.append("join ok with missing names")
    t = p.get("target") or {}
    if not t:
        errs.append("target missing")
    o = p.get("one_off") or {}
    rows = o.get("rows") or []
    if rows:
        invested = round(sum(r["notional_cny"] for r in rows), 2)
        if o.get("invested_cny") != invested:
            errs.append("invested sum")
        if abs(invested + (o.get("cash_cny") or 0.0) - (o.get("nav_cny") or 0.0)) > 0.5:
            errs.append("nav split")
        if abs(sum(r["weight"] for r in rows) - float(t.get("scale") or 0.0)) > 1e-6:
            errs.append("weights do not sum to scale")
        for k in K_VALUES:
            got = T.one_off_totals(rows, k)
            pub = (o.get("totals") or {}).get("k_%g" % k) or {}
            for f in ("impact_bp_side_weighted", "cost_bp", "cost_cny"):
                a, b = got.get(f), pub.get(f)
                if (a is None) != (b is None):
                    errs.append("one-off k=%g %s missing" % (k, f))
                elif a is not None and abs(a - b) > (1.0 if f == "cost_cny" else 1e-3):
                    errs.append("one-off k=%g %s" % (k, f))
    # verdict recomputes from its own printed numbers
    want = entry_verdict(bool(j.get("ok")),
                         any(r.get("missing_adv") for r in rows) or not rows,
                         p.get("payback_days_k10"))
    if want != p.get("verdict"):
        errs.append("verdict does not recompute (%s vs %s)" % (want, p.get("verdict")))
    if T.payback_flag(p.get("payback_days_k10")) != p.get("payback_flag"):
        errs.append("payback flag")
    pay = T.payback_days(((o.get("totals") or {}).get("k_10") or {}).get("cost_cny"),
                         (p.get("money") or {}).get("annual_extra_flat_cny"))
    if (pay is None) != (p.get("payback_days_k10") is None):
        errs.append("payback missing")
    elif pay is not None and abs(pay - p.get("payback_days_k10")) > 0.05:
        errs.append("payback arithmetic")
    c = p.get("compare_rung3") or {}
    if c:
        if (c.get("capital_multiple") is not None and t.get("ceiling_cny")):
            mult = round(float(t["ceiling_cny"]) / float(c["ceiling_cny"]), 6)
            if mult != c.get("capital_multiple"):
                errs.append("capital multiple")
        k10 = (o.get("totals") or {}).get("k_10") or {}
        if (k10.get("cost_bp") is not None and c.get("cost_bp_k10")):
            m = round(float(k10["cost_bp"]) / float(c["cost_bp_k10"]), 6)
            if m != c.get("cost_bp_multiple"):
                errs.append("cost multiple")
    if scaling_word(c.get("cost_bp_multiple") if c else None,
                    c.get("capital_multiple") if c else None) != p.get("scaling"):
        errs.append("scaling word")
    # the ladder must be the same face the ticket was priced on
    disk = _sha16(LADDER)
    if (p.get("source") or {}).get("ladder_sha16") != disk:
        errs.append("ladder moved (STALE)")
    pub = ladder if ladder is not None else _read_json(LADDER)
    if pub and p.get("evidence_cutoff") != pub.get("evidence_cutoff"):
        errs.append("cutoff vs ladder")
    # the rung-3 comparison must still quote the rung-3 face's own numbers
    if c and os.path.exists(TICKET3):
        t3 = _read_json(TICKET3) or {}
        k3 = (((t3.get("one_off") or {}).get("totals") or {}).get("k_10") or {})
        if c.get("cost_bp_k10") != k3.get("cost_bp"):
            errs.append("rung3 ticket moved (STALE)")
    return errs


def run():
    p = build()
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    print("verdict", p["verdict"], "| scaling", p.get("scaling"),
          "| ceiling", _fmt((p.get("target") or {}).get("ceiling_cny")),
          "| %.1fs" % p["elapsed_sec"])
    return 0


def render_from_file():
    p = _read_json(RESULT)
    if not p:
        print("no result face to render")
        return 1
    p["sentences"] = sentences(p)
    p["sentence"] = p["sentences"][0]
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    return 0


def check():
    p = _read_json(RESULT)
    if not p:
        print("CHECK FAILED: no result face")
        return 1
    errs = check_payload(p)
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    t = p.get("target") or {}
    k10 = ((p.get("one_off") or {}).get("totals") or {}).get("k_10") or {}
    print("CHECK OK rung=%s ceiling=%s k10_bp=%s verdict=%s scaling=%s"
          % (t.get("rung"), _fmt(t.get("ceiling_cny")), k10.get("cost_bp"),
             p.get("verdict"), p.get("scaling")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    def leg(ok, msg):
        nonlocal legs
        legs += 1
        if not ok:
            raise AssertionError("L%d %s" % (legs, msg))

    import pandas as pd

    # L1 payback arithmetic is T's own: 252,000 a year buys 1,000 a day
    leg(abs(T.payback_days(10_000.0, 252_000.0) - 10.0) < 0.01, "payback 10 td")
    leg(T.payback_days(10_000.0, 0.0) is None, "no payback from nothing")
    # L2 the bands are not re-invented here
    leg(entry_verdict(True, False, 3.0) == "R6_ENTRY_IS_A_WEEK", "week band")
    leg(entry_verdict(True, False, 10.0) == "R6_ENTRY_IS_A_MONTH", "month band")
    leg(entry_verdict(True, False, 40.0) == "R6_ENTRY_IS_A_MATERIAL", "material band")
    leg(entry_verdict(False, False, 3.0) == "LADDER_RUNG_NOT_REPRODUCED", "join first")
    leg(entry_verdict(True, True, 3.0) == "R6_TICKET_NOT_PRICED", "unmeasured")
    leg(entry_verdict(True, False, None) == "R6_ENTRY_NOT_PAYABLE", "no payback word")
    # L3 the rows are the r2705 arithmetic: weights sum to scale, p = notional/ADV
    amt_row = pd.Series({"a": 1_000_000.0, "b": 500_000.0})
    rows = T.one_off_rows(["a", "b"], 1.0, amt_row, 2_000_000.0)
    leg(abs(sum(r["weight"] for r in rows) - 1.0) < 1e-12, "weights sum to scale")
    leg(abs(rows[0]["participation"] - 1.0) < 1e-12, "p = 1M/1M")
    # L4 cost identity: cny = invested * bp / 1e4 and the two bp fields differ by the base
    tot = T.one_off_totals(rows, 10.0)
    leg(abs(tot["cost_cny"] - 2_000_000.0 * tot["cost_bp"] / 1e4) < 0.01, "cost identity")
    leg(abs(tot["cost_bp"] - tot["impact_bp_side_weighted"] - T.BASE_BP) < 1e-6, "base only once")
    # L5 a missing ADV is flagged, never silently free
    rows_m = T.one_off_rows(["a", "zz"], 1.0, amt_row, 2_000_000.0)
    leg(rows_m[1]["missing_adv"] is True and rows_m[1]["participation"] is None, "missing adv")
    # L6 the join band: two yuan passes, six does not
    leg(abs(22_944_113.0 - 22_944_115.0) <= CEIL_TOL_CNY, "2 yuan inside the rounding band")
    leg(not (abs(22_944_113.0 - 22_944_119.0) <= CEIL_TOL_CNY), "6 yuan outside")
    # L7 the scaling word compares the two printed ratios, not a model
    leg(scaling_word(1.23, 2.44) == "SUBLINEAR", "1.23x cost on 2.44x capital")
    leg(scaling_word(2.44, 2.44) == "LINEAR_OR_WORSE", "equal is not sublinear")
    leg(scaling_word(3.0, 2.44) == "LINEAR_OR_WORSE", "faster is worse")
    leg(scaling_word(None, 2.44) is None, "no ratio no word")
    # L8 the k family is the r2705 family, not a new one
    leg(tuple(K_VALUES) == (5.0, 10.0, 20.0), "same k family")

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "selftest", "render"))
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "render":
        return render_from_file()
    return run()


if __name__ == "__main__":
    sys.exit(main())
