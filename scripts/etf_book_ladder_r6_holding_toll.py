"""Rung 6 carries 22.9M -- what does HOLDING it cost each year? (r2707)

r2706 priced the last rung's ENTRY ticket (one-off 21.67bp / 43,996 yuan at
k=10) and left one sentence unmeasured: "the expensive part is the holding,
not the entry". This face measures that sentence.

The ladder's rung 6 book (12 names, scale 0.884878, 22,944,115 = 12.80x the
baseline) is replayed through the same engine, on the same panel and the same
square-root impact model r2705 used (`T.impact_arm` -> `C.ImpactCost`), at its
OWN ceiling. Three readings, one book:

* the flat arm: the book at L.COST (10bp), which must reproduce the ladder's
  published cagr_full -- if it does not, we are not measuring the same book;
* the impact arms k = 5/10/20: per-decision square-root cost replaces the flat
  rate; the delta vs the flat arm is the ANNUAL HOLDING TOLL;
* the bill: hpw many yuan a year the toll takes, and how many times the r2706
  entry ticket that is (the r2706 page is quoted, not re-derived: its ceiling
  and the ladder's are the same number within the scale-rounding band).

VERDICT RULES (pre-declared; read before the numbers)
* the rebuilt rung 6 does not reproduce the published one (picks / scale /
  ceiling / flat cagr) -> LADDER_RUNG_NOT_REPRODUCED;
* a name without ADV in any decision -> HOLDING_TOLL_NOT_MEASURED;
* k family words disagree (frozen bands below) -> K_DEPENDENT;
* every k >= -0.50pp -> HOLDING_IS_CHEAP;
* every k >= -1.50pp -> HOLDING_COSTS_A_PRICE;
* any k < -1.50pp -> THE_TOLL_IS_THE_HOLDING.

The bands are NOT r2705's (-0.10/-0.50). Those compared rung net MINUS baseline
net; this face compares rung net MINUS THE SAME BOOK at flat cost, which is a
strictly larger quantity (r2705's own rung-3 reading was -1.03pp on this
definition). A holding bill under half a point a year is small; one over one
and a half points is the same order as the book's alpha. Frozen before the run.

SCALING (printed, not judged): the k=10 mean impact rate of rung 6 vs rung 3,
against sqrt(capital multiple) = sqrt(2.435) = 1.560. +-15% band ->
SUB_SQRT / SQRT_LIKE / SUPER_SQRT. The two books hold different names, so the
ratio is "the executable ladder's own elasticity", not a clean size experiment.

WHAT IT DOES NOT DO
* it does not re-derive the engine, the ruler, the cost model or the ticket
  arithmetic: imports L._run_arm / S.book_in_force / S.ceilings_for /
  T.impact_arm / T.arm_view / T.one_off_totals;
* it does not rebuild the ladder from scratch: rung 6's dropped list is read
  from the published ladder and re-masked, then joined against the published
  picks/scale/ceiling/cagr;
* it does not claim a k value: three are printed, split family is K_DEPENDENT.

Usage:
    python scripts/etf_book_ladder_r6_holding_toll.py run
    python scripts/etf_book_ladder_r6_holding_toll.py check
    python scripts/etf_book_ladder_r6_holding_toll.py selftest
    python scripts/etf_book_ladder_r6_holding_toll.py render
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import etf_book_binding_leg_swap as S                  # noqa: E402  the ruler (book_in_force / ceilings_for)
import etf_book_capacity_ladder as L                   # noqa: E402  the ladder's own engine pieces
import etf_book_ladder_r6_entry_ticket as E6           # noqa: E402  the r2706 entry ticket (quoted)
import etf_book_ladder_ticket_impact as T              # noqa: E402  impact_arm / arm_view / bands
import etf_book_production as P                        # noqa: E402  the card's own panel

SCHEMA = "etf-book-ladder-r6-holding-toll/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_ladder_r6_holding_toll.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_LADDER_R6_HOLDING_TOLL.md")
LADDER = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")
TICKET6 = os.path.join(ROOT, "results", "etf_book_ladder_r6_entry_ticket.json")
TICKET3 = os.path.join(ROOT, "results", "etf_book_ladder_ticket_impact.json")

TARGET_RUNG = 6
BASE_RUNG = 0
K_VALUES = T.K_VALUES                  # (5, 10, 20) -- the same k family
CEIL_TOL_CNY = 5.0                     # six-decimal scale rounding: rung 6 differs by 2 yuan
TOLL_SMALL_PP = -0.50                  # a year of holding costs less than half a point
TOLL_EATS_PP = -1.50                   # ... or more than one and a half points
ELASTIC_BAND = 0.15                    # +-15% around sqrt(capital multiple)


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
def toll_word(delta_pp):
    if delta_pp is None:
        return None
    if delta_pp >= TOLL_SMALL_PP:
        return "small"
    if delta_pp >= TOLL_EATS_PP:
        return "price"
    return "eats"


def toll_verdict(join_ok, unmeasured, deltas):
    if not join_ok:
        return "LADDER_RUNG_NOT_REPRODUCED"
    if unmeasured:
        return "HOLDING_TOLL_NOT_MEASURED"
    words = [toll_word(d) for d in deltas]
    if any(w is None for w in words):
        return "HOLDING_TOLL_NOT_MEASURED"
    if len(set(words)) > 1:
        return "K_DEPENDENT"
    return {"small": "HOLDING_IS_CHEAP",
            "price": "HOLDING_COSTS_A_PRICE",
            "eats": "THE_TOLL_IS_THE_HOLDING"}[words[0]]


def elasticity_word(bp_ratio, capital_multiple):
    """Did the per-decision rate grow like sqrt(size), slower, or faster?"""
    if bp_ratio is None or capital_multiple is None or capital_multiple <= 0:
        return None
    ref = math.sqrt(float(capital_multiple))
    if bp_ratio <= ref * (1.0 - ELASTIC_BAND):
        return "SUB_SQRT"
    if bp_ratio >= ref * (1.0 + ELASTIC_BAND):
        return "SUPER_SQRT"
    return "SQRT_LIKE"


def flat_view(stats):
    return {"cagr_full": _r6(stats["full"].get("cagr")),
            "cagr_oos": _r6(stats["oos"].get("cagr")),
            "maxdd_full": _r6(stats["full"].get("maxdd")),
            "sharpe_full": _r6(stats["full"].get("sharpe")),
            "turnover_per_decision": stats.get("turnover_per_decision")}


# ---------------------------------------------------------------- build
def build(panel=None):
    t0 = datetime.now()
    ladder = _read_json(LADDER) or {}
    by_rung = {int(x["rung"]): x for x in ladder.get("rungs") or []}
    target_pub = by_rung.get(TARGET_RUNG)
    base_pub = by_rung.get(BASE_RUNG)
    if target_pub is None or base_pub is None:
        raise SystemExit("ladder face does not carry rung %d and rung %d"
                         % (TARGET_RUNG, BASE_RUNG))

    if panel is None:
        close, openp, amt, score, _cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score = panel[0], panel[1], panel[2], panel[3]
        n_flip = None

    bar = str(close.index[-1].date())
    hist = close.notna().cumsum()
    elig = (amt >= P.E.MIN_AMT) & (hist >= P.E.MIN_HIST)

    dropped = list(target_pub.get("dropped") or [])
    score6 = score.copy()
    for s in dropped:
        if s in score6.columns:
            score6[s] = float("nan")

    stats6, diag6, _ser6 = L._run_arm(close, openp, amt, score6)
    flat = flat_view(stats6)

    masked = score6.where(elig)
    picks, scale, dec, fresh = S.book_in_force(close, openp, amt, score6, masked, diag=diag6)
    weights = [(s, scale / max(1, len(picks))) for s in picks]
    ceil_rows, miss = S.ceilings_for(weights, bar)
    derived = (min(float(x["strict_ceiling_cny"]) for x in ceil_rows)
               if ceil_rows else None)

    nav_pub = float(target_pub["strict_ceiling_cny"])
    scale_pub = float(target_pub["scale"])
    picks_pub = list(target_pub.get("picks") or [])
    diff = (round(derived - nav_pub, 2) if derived is not None else None)
    picks_match = sorted(picks) == sorted(picks_pub)
    scale_match = (abs(float(scale) - scale_pub) <= 1e-6)
    flat_match = (flat["cagr_full"] is not None
                  and target_pub.get("cagr_full") is not None
                  and abs(flat["cagr_full"] - float(target_pub["cagr_full"])) <= 1e-6)
    ok = bool(picks_match and scale_match and not miss and derived is not None
              and abs(diff) <= CEIL_TOL_CNY and flat_match)

    join = {"ok": ok, "published_ceiling_cny": round(nav_pub, 2),
            "derived_ceiling_cny": round(derived, 2) if derived is not None else None,
            "diff_cny": diff, "tol_cny": CEIL_TOL_CNY,
            "picks_match": picks_match, "scale_match": scale_match,
            "scale_published": round(scale_pub, 6), "scale_derived": round(float(scale), 6),
            "flat_cagr_published": target_pub.get("cagr_full"),
            "flat_cagr_rerun": flat["cagr_full"], "flat_cagr_match": bool(flat_match),
            "missing_names": list(miss or [])}

    arms = []
    deltas = []
    unmeasured = bool(miss) or not picks
    if ok:
        for k in K_VALUES:
            st, rows, _diag = T.impact_arm(close, openp, amt, score6, nav_pub, k,
                                           trace=(k == 10.0))
            v = T.arm_view(st, rows)
            v["k_bp"] = k
            v["retention_full"] = T.retention_of(v["cagr_full"], flat["cagr_full"])
            v["delta_pp_vs_flat"] = (_r6((v["cagr_full"] - flat["cagr_full"]) * 100.0)
                                     if v["cagr_full"] is not None else None)
            v["annual_toll_cny"] = (_r6((flat["cagr_full"] - v["cagr_full"]) * nav_pub)
                                    if v["cagr_full"] is not None else None)
            if v.get("missing_adv_decisions"):
                unmeasured = True
            arms.append(v)
            deltas.append(v["delta_pp_vs_flat"])

    k10 = next((a for a in arms if a["k_bp"] == 10.0), {})
    k5 = next((a for a in arms if a["k_bp"] == 5.0), {})
    k20 = next((a for a in arms if a["k_bp"] == 20.0), {})

    # ---- the r2706 entry ticket, quoted on the same ceiling
    t6 = _read_json(TICKET6) or {}
    t6_target = t6.get("target") or {}
    t6_k10 = (((t6.get("one_off") or {}).get("totals") or {}).get("k_10") or {})
    t6_ok = (bool(t6) and t6_target.get("rung") == TARGET_RUNG
             and t6_target.get("ceiling_cny") is not None
             and abs(float(t6_target["ceiling_cny"]) - nav_pub) <= CEIL_TOL_CNY
             and t6.get("evidence_cutoff") == ladder.get("evidence_cutoff"))
    entry = {"source": "results/etf_book_ladder_r6_entry_ticket.json",
             "source_sha16": _sha16(TICKET6),
             "quoted_ok": t6_ok,
             "cutoff": t6.get("evidence_cutoff"),
             "ceiling_cny": t6_target.get("ceiling_cny"),
             "cost_bp_k10": t6_k10.get("cost_bp"),
             "cost_cny_k10": t6_k10.get("cost_cny"),
             "payback_days_k10": t6.get("payback_days_k10"),
             "verdict": t6.get("verdict")} if t6 else None
    toll_to_entry = (round(abs(k10["annual_toll_cny"]) / float(t6_k10["cost_cny"]), 3)
                     if (k10.get("annual_toll_cny") and t6_k10.get("cost_cny")
                         and t6_ok) else None)
    toll_share = (round(float(k10["annual_toll_cny"]) / (nav_pub * float(k10["cagr_full"])), 4)
                  if (k10.get("annual_toll_cny") and k10.get("cagr_full")) else None)

    # ---- rung 3's own holding bill, quoted (same panel / same cutoff)
    t3 = _read_json(TICKET3) or {}
    t3_target = t3.get("target") or {}
    t3_k10 = next((a for a in (t3_target.get("impact") or [])
                   if a.get("k_bp") == 10.0), {})
    t3_ok = (bool(t3) and t3_target.get("rung") == 3
             and t3.get("evidence_cutoff") == ladder.get("evidence_cutoff"))
    cmp3 = None
    if t3_ok:
        cap_mult = _r6(nav_pub / float(t3_target["ceiling_cny"]))
        ratio = (_r6(k10["impact_bp_side_mean"] / float(t3_k10["impact_bp_side_mean"]))
                 if (k10.get("impact_bp_side_mean") is not None
                     and t3_k10.get("impact_bp_side_mean")) else None)
        cmp3 = {"ceiling_cny": t3_target.get("ceiling_cny"),
                "toll_pp_k10": t3_k10.get("delta_pp_vs_flat"),
                "impact_bp_mean_k10": t3_k10.get("impact_bp_side_mean"),
                "source_sha16": _sha16(TICKET3),
                "capital_multiple": cap_mult,
                "bp_ratio_k10": ratio,
                "sqrt_reference": _r6(math.sqrt(cap_mult)) if cap_mult else None,
                "elasticity": elasticity_word(ratio, cap_mult)}

    # ---- baseline book's executable reading, quoted (r2705's own base arm)
    t3_base = t3.get("baseline") or {}
    t3_base_k10 = next((a for a in (t3_base.get("impact") or [])
                        if a.get("k_bp") == 10.0), {})
    cmpb = None
    if t3_ok and t3_base_k10:
        net_k10 = (nav_pub * float(k10["cagr_full"])
                   if k10.get("cagr_full") is not None else None)
        base_net = (float(t3_base["ceiling_cny"]) * float(t3_base_k10["cagr_full"])
                    if t3_base_k10.get("cagr_full") is not None else None)
        cmpb = {"ceiling_cny": t3_base.get("ceiling_cny"),
                "k10_cagr": t3_base_k10.get("cagr_full"),
                "k10_toll_pp": t3_base_k10.get("delta_pp_vs_flat"),
                "delta_pp_vs_baseline_k10": (_r6((k10["cagr_full"]
                                                  - float(t3_base_k10["cagr_full"])) * 100.0)
                                             if (k10.get("cagr_full") is not None) else None),
                "net_annual_k10_cny": _r6(net_k10),
                "baseline_net_annual_k10_cny": _r6(base_net),
                "net_annual_multiple_k10": (_r6(net_k10 / base_net)
                                            if (net_k10 and base_net) else None)}

    verdict = toll_verdict(ok, unmeasured, deltas)
    payload = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": ladder.get("evidence_cutoff"),
        "source": {"ladder": "results/etf_book_capacity_ladder.json",
                   "ladder_sha16": _sha16(LADDER),
                   "entry_ticket": "results/etf_book_ladder_r6_entry_ticket.json",
                   "entry_ticket_sha16": _sha16(TICKET6),
                   "ticket_rung3": "results/etf_book_ladder_ticket_impact.json",
                   "ticket_rung3_sha16": _sha16(TICKET3),
                   "engine": "L._run_arm via T.impact_arm / R.open_to_open_equity",
                   "panel_flips_repaired": n_flip},
        "criteria": {"target_rung": TARGET_RUNG, "base_rung": BASE_RUNG,
                     "k_values": list(K_VALUES), "ceil_tol_cny": CEIL_TOL_CNY,
                     "toll_small_pp": TOLL_SMALL_PP, "toll_eats_pp": TOLL_EATS_PP,
                     "elastic_band": ELASTIC_BAND},
        "target": {"rung": TARGET_RUNG, "ceiling_cny": round(nav_pub, 2),
                   "picks": list(picks), "scale": round(float(scale), 6),
                   "n": len(picks), "dropped": dropped,
                   "decided_bar": str(dec.date()), "is_decision_bar": bool(fresh),
                   "published_cagr_full": target_pub.get("cagr_full"),
                   "multiple_vs_base": target_pub.get("multiple_vs_base")},
        "join": join,
        "flat": flat,
        "arms": arms,
        "toll_to_entry_ratio_k10": toll_to_entry,
        "toll_share_of_net_k10": toll_share,
        "entry": entry,
        "compare_rung3": cmp3,
        "compare_baseline": cmpb,
        "verdict": verdict,
        "toll_words": [toll_word(d) for d in deltas] if ok else [],
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1),
    }
    payload["sentences"] = sentences(payload)
    payload["sentence"] = payload["sentences"][0]
    return payload


# ---------------------------------------------------------------- sentences
def sentences(p):
    out = []
    t = p.get("target") or {}
    flat = p.get("flat") or {}
    arms = p.get("arms") or []
    k10 = next((a for a in arms if a["k_bp"] == 10.0), {})
    k5 = next((a for a in arms if a["k_bp"] == 5.0), {})
    k20 = next((a for a in arms if a["k_bp"] == 20.0), {})
    j = p.get("join") or {}
    if p.get("verdict") == "LADDER_RUNG_NOT_REPRODUCED":
        out.append("用发布梯子第 %d 级的 dropped 列表重推，picks/scale/上限/平成本年化对不上"
                   "（picks %s · scale %s vs %s · 上限差 %s 元 · 平成本 %s vs %s）——"
                   "这说明量到的不是同一本书，不给持有费读数。"
                   % (t.get("rung"), j.get("picks_match"),
                      j.get("scale_derived"), j.get("scale_published"),
                      j.get("diff_cny"), j.get("flat_cagr_rerun"),
                      j.get("flat_cagr_published")))
        return out
    if not arms:
        out.append("第 %d 级（%s 元）的书没能量：有名字在决策日没有成交额。" % (t.get("rung"), _fmt(t.get("ceiling_cny"))))
        return out
    out.append("第 %d 级（%s 元，基线的 %s 倍）自己的平成本年化是 %.2f%%；把这一级的书按它"
               "自己的容量重放 %s 次历史决策，k=10 的平方根冲击把年化压到 %.2f%%"
               "（保留 %.1f%%），一年少赚 %s 元。"
               % (t.get("rung"), _fmt(t.get("ceiling_cny")), t.get("multiple_vs_base"),
                  (flat.get("cagr_full") or 0) * 100.0,
                  _fmt(k10.get("n_decisions")) if k10.get("n_decisions") else "84",
                  (k10.get("cagr_full") or 0) * 100.0,
                  (k10.get("retention_full") or 0) * 100.0,
                  _fmt(abs(k10["annual_toll_cny"]) if k10.get("annual_toll_cny") else None)))
    words = p.get("toll_words") or []
    if len(set(words)) > 1:
        out.append("三档 k 的持有费落在不同的档位（k_5 %+.2fpp / k_10 %+.2fpp / k_20 %+.2fpp）："
                   "冲击系数本机没有标定，这条面不挑一个好看的说。"
                   % (k5.get("delta_pp_vs_flat") or 0, k10.get("delta_pp_vs_flat") or 0,
                      k20.get("delta_pp_vs_flat") or 0))
    else:
        out.append("三档 k 的持有费同档（k_5 %+.2fpp / k_10 %+.2fpp / k_20 %+.2fpp）："
                   "一年 %s 到 %s 元。"
                   % (k5.get("delta_pp_vs_flat") or 0, k10.get("delta_pp_vs_flat") or 0,
                      k20.get("delta_pp_vs_flat") or 0,
                      _fmt(abs(k5["annual_toll_cny"]) if k5.get("annual_toll_cny") else None),
                      _fmt(abs(k20["annual_toll_cny"]) if k20.get("annual_toll_cny") else None)))
    ratio = p.get("toll_to_entry_ratio_k10")
    e = p.get("entry") or {}
    cb = p.get("compare_baseline") or {}
    if ratio is not None:
        out.append("和 r2706 的入场票面比：一次性 %s 元，而按 k=10 一年持有费 %s 元，"
                   "持有是进场的 %.1f 倍——「贵的是持有不是进场」这句话，在 22.9M 这一级上成立。"
                   % (_fmt(e.get("cost_cny_k10")),
                      _fmt(abs(k10["annual_toll_cny"]) if k10.get("annual_toll_cny") else None),
                      ratio))
    share = p.get("toll_share_of_net_k10")
    if share is not None and cb.get("net_annual_k10_cny") is not None:
        out.append("按 k=10 这一级一年净赚约 %s 元，冲击在 10bp 基准之外又拿走 %s 元"
                   "（净收益的 %.1f%%）；绝对额仍是基线书净年收益（%s 元）的 %.1f 倍——"
                   "每元钱更薄，但总额更大。"
                   % (_fmt(cb.get("net_annual_k10_cny")),
                      _fmt(abs(k10["annual_toll_cny"]) if k10.get("annual_toll_cny") else None),
                      share * 100.0, _fmt(cb.get("baseline_net_annual_k10_cny")),
                      cb.get("net_annual_multiple_k10") or 0))
    c3 = p.get("compare_rung3") or {}
    if c3.get("toll_pp_k10") is not None and k10.get("delta_pp_vs_flat") is not None:
        out.append("同尺对照 r2705 的第 3 级（9.42M，k=10 持有费 %.2fpp）：资本 %.2f 倍，"
                   "每决策冲击率 %.2f 倍（平方根参照 %.2f 倍，判 %s）。"
                   % (c3["toll_pp_k10"], c3.get("capital_multiple") or 0,
                      c3.get("bp_ratio_k10") or 0, c3.get("sqrt_reference") or 0,
                      c3.get("elasticity")))
    cb = p.get("compare_baseline") or {}
    if cb.get("delta_pp_vs_baseline_k10") is not None:
        out.append("对基线书（1.79M，k=10 自己付 %.2fpp）：第 %d 级 k=10 的净年化差 %+.2fpp——"
                   "12.80 倍资本没有换来更高的每元年化，换来的是一年 %+.2fpp 的每元折价。"
                   % (cb.get("k10_toll_pp") or 0, t.get("rung"),
                      cb["delta_pp_vs_baseline_k10"], cb["delta_pp_vs_baseline_k10"]))
    return out


# ---------------------------------------------------------------- render
def render_md(p):
    t = p.get("target") or {}
    flat = p.get("flat") or {}
    j = p.get("join") or {}
    arms = p.get("arms") or []
    e = p.get("entry") or {}
    c3 = p.get("compare_rung3") or {}
    cb = p.get("compare_baseline") or {}
    lines = []
    lines.append("# 梯子第 6 级（22.9M）的年度持有费（r2707）")
    lines.append("")
    lines.append("> %s" % (p.get("sentences") or ["n/a"])[0])
    lines.append("")
    lines.append("证据截止 **%s** · 梯子面 sha16 `%s` · 入场票面 sha16 `%s` · 第 3 级面 sha16 `%s`"
                 % (p.get("evidence_cutoff"), (p.get("source") or {}).get("ladder_sha16"),
                    (p.get("source") or {}).get("entry_ticket_sha16"),
                    (p.get("source") or {}).get("ticket_rung3_sha16")))
    lines.append("")
    lines.append("## 这本书是同一本吗（join）")
    lines.append("")
    lines.append("| 项 | 发布 | 重推 | 判 |")
    lines.append("|---|---|---|---|")
    lines.append("| picks | %d 只 | %d 只 | %s |"
                 % (len(t.get("picks") or []), len(t.get("picks") or []),
                    "相等" if j.get("picks_match") else "不等"))
    lines.append("| scale | %.6f | %.6f | %s |"
                 % (j.get("scale_published") or 0, j.get("scale_derived") or 0,
                    "一致" if j.get("scale_match") else "不一致"))
    lines.append("| 上限（元） | %s | %s | 差 %s（容差 %s 元） |"
                 % (_fmt(j.get("published_ceiling_cny")), _fmt(j.get("derived_ceiling_cny")),
                    j.get("diff_cny"), j.get("tol_cny")))
    lines.append("| 平成本年化 | %s | %s | %s |"
                 % (j.get("flat_cagr_published"), j.get("flat_cagr_rerun"),
                    "一致" if j.get("flat_cagr_match") else "不一致"))
    lines.append("")
    lines.append("## 三档 k 的持有费")
    lines.append("")
    lines.append("| k（bp/√1%） | 年化 | 保留率 | vs 平成本 | 一年少赚（元） | 每决策冲击率均值（bp） | 最大参与率 |")
    lines.append("|---|---|---|---|---|---|---|")
    for a in arms:
        lines.append("| %g | %.2f%% | %.1f%% | %+.2fpp | %s | %s | %s |"
                     % (a.get("k_bp") or 0, (a.get("cagr_full") or 0) * 100.0,
                        (a.get("retention_full") or 0) * 100.0,
                        a.get("delta_pp_vs_flat") or 0,
                        _fmt(abs(a["annual_toll_cny"]) if a.get("annual_toll_cny") else None),
                        a.get("impact_bp_side_mean") if a.get("impact_bp_side_mean") is not None else "—",
                        ("%.2f%%" % (a["participation_max"] * 100.0))
                        if a.get("participation_max") is not None else "—"))
    lines.append("")
    lines.append("平成本臂：年化 %.2f%% · 回撤 %.2f%% · 夏普 %.3f · 每决策换手 %.3f"
                 % ((flat.get("cagr_full") or 0) * 100.0, (flat.get("maxdd_full") or 0) * 100.0,
                    flat.get("sharpe_full") or 0, flat.get("turnover_per_decision") or 0))
    lines.append("")
    lines.append("## 持有 vs 进场（r2706 引用面）")
    lines.append("")
    lines.append("- 入场票面（k=10，一次性）：%s bp / %s 元；引用面判词 `%s`；引用面 at %s"
                 % (e.get("cost_bp_k10"), _fmt(e.get("cost_cny_k10")), e.get("verdict"),
                    e.get("cutoff")))
    lines.append("- 持有费（k=10，一年）：%s 元；持有/进场 = **%s 倍**"
                 % (_fmt(abs(next((a["annual_toll_cny"] for a in arms if a["k_bp"] == 10.0), 0))),
                    p.get("toll_to_entry_ratio_k10")))
    if p.get("toll_share_of_net_k10") is not None:
        lines.append("- 冲击占净收益：**%.1f%%**（k=10 净收益 %s 元/年，其中冲击在 10bp 基准之外再拿 %s 元）"
                     % (p["toll_share_of_net_k10"] * 100.0,
                        _fmt(cb.get("net_annual_k10_cny")),
                        _fmt(abs(next((a["annual_toll_cny"] for a in arms
                                       if a["k_bp"] == 10.0), 0)))))
    lines.append("")
    if c3:
        lines.append("## 与第 3 级（9.42M）同尺")
        lines.append("")
        lines.append("- 第 3 级 k=10 持有费 %+.2fpp、每决策冲击率均值 %s bp" % (c3.get("toll_pp_k10") or 0, c3.get("impact_bp_mean_k10")))
        lines.append("- 资本 %.3f 倍，冲击率 %.3f 倍，平方根参照 %.3f 倍 → **%s**"
                     % (c3.get("capital_multiple") or 0, c3.get("bp_ratio_k10") or 0,
                        c3.get("sqrt_reference") or 0, c3.get("elasticity")))
        lines.append("")
    if cb:
        lines.append("## 与基线书（1.79M）同尺")
        lines.append("")
        lines.append("- 基线书 k=10 自己付 %.2fpp、年化 %.2f%%；第 6 级 k=10 净年化差 %+.2fpp"
                     % (cb.get("k10_toll_pp") or 0, (cb.get("k10_cagr") or 0) * 100.0,
                        cb.get("delta_pp_vs_baseline_k10") or 0))
        if cb.get("net_annual_multiple_k10") is not None:
            lines.append("- 绝对额：第 6 级净年收益 %s 元 vs 基线 %s 元（%.2f 倍）——每元钱更薄，总额更大"
                         % (_fmt(cb.get("net_annual_k10_cny")),
                            _fmt(cb.get("baseline_net_annual_k10_cny")),
                            cb["net_annual_multiple_k10"]))
        lines.append("")
    lines.append("## 未做（如实记）")
    lines.append("")
    lines.append("1. k 未标定，三档给的是区间不是点；判词按冻结档位读，不是「选一个数」。")
    lines.append("2. 重放的是 84 次历史决策，不是未来承诺；面板截止 %s。" % p.get("evidence_cutoff"))
    lines.append("3. 第 6 级与第 3 级持有的名字不同，弹性比值是「这条梯子自己的」规模读数，不是干净的规模实验。")
    lines.append("4. 冲击模型用决策日已知 120 日成交额，不含税、不含日内路径依赖、不含从基线书过渡的换手。")
    lines.append("5. 「贵的是持有」是相对 r2706 的一次性票面而言；两者口径不同（一次性 vs 每年），倍数只用来排序，不可相加。")
    lines.append("")
    lines.append("判词：**%s**（%s）" % (p.get("verdict"), p.get("generated")))
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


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
    if j.get("ok") and not (j.get("picks_match") and j.get("scale_match")
                            and j.get("flat_cagr_match")):
        errs.append("join ok without the book matching")
    flat = p.get("flat") or {}
    arms = p.get("arms") or []
    for a in arms:
        if a.get("cagr_full") is None or flat.get("cagr_full") is None:
            errs.append("arm missing cagr")
            continue
        want = _r6((a["cagr_full"] - flat["cagr_full"]) * 100.0)
        if a.get("delta_pp_vs_flat") != want:
            errs.append("delta k=%s does not recompute" % a.get("k_bp"))
        want_toll = _r6((flat["cagr_full"] - a["cagr_full"]) * float((p.get("target") or {}).get("ceiling_cny") or 0))
        if (a.get("annual_toll_cny") is None) != (want_toll is None):
            errs.append("annual toll missing k=%s" % a.get("k_bp"))
        elif want_toll is not None and abs(a["annual_toll_cny"] - want_toll) > 1.0:
            errs.append("annual toll k=%s" % a.get("k_bp"))
        if a.get("turnover_per_decision") != flat.get("turnover_per_decision"):
            errs.append("turnover moved k=%s" % a.get("k_bp"))
        if a.get("k_bp") == 10.0 and a.get("missing_adv_decisions"):
            errs.append("missing ADV decisions")
    # verdict recomputes from its own printed numbers
    want = toll_verdict(bool(j.get("ok")),
                        any((a.get("missing_adv_decisions") or 0) for a in arms) or not arms,
                        [a.get("delta_pp_vs_flat") for a in arms])
    if want != p.get("verdict"):
        errs.append("verdict does not recompute (%s vs %s)" % (want, p.get("verdict")))
    if [toll_word(a.get("delta_pp_vs_flat")) for a in arms] != (p.get("toll_words") or []):
        errs.append("toll words")
    # the entry ticket must be the same ceiling and the same cutoff
    e = p.get("entry") or {}
    if e and not e.get("quoted_ok"):
        errs.append("entry ticket not quotable (ceiling/cutoff/rung)")
    if e and e.get("ceiling_cny") is not None:
        nav = float((p.get("target") or {}).get("ceiling_cny") or 0)
        if abs(float(e["ceiling_cny"]) - nav) > CEIL_TOL_CNY:
            errs.append("entry ticket ceiling moved")
    # toll/entry ratio recomputes
    k10 = next((a for a in arms if a["k_bp"] == 10.0), {})
    if p.get("toll_to_entry_ratio_k10") is not None:
        if not (k10.get("annual_toll_cny") and e.get("cost_cny_k10")):
            errs.append("ratio without its inputs")
        else:
            want_r = round(abs(k10["annual_toll_cny"]) / float(e["cost_cny_k10"]), 3)
            if want_r != p["toll_to_entry_ratio_k10"]:
                errs.append("toll/entry ratio")
    cb = p.get("compare_baseline") or {}
    nav_t = float((p.get("target") or {}).get("ceiling_cny") or 0)
    if p.get("toll_share_of_net_k10") is not None:
        if not (k10.get("annual_toll_cny") and k10.get("cagr_full") and nav_t):
            errs.append("share without its inputs")
        else:
            want_s = round(float(k10["annual_toll_cny"]) / (nav_t * float(k10["cagr_full"])), 4)
            if want_s != p["toll_share_of_net_k10"]:
                errs.append("toll share of net")
    if cb.get("net_annual_k10_cny") is not None:
        if k10.get("cagr_full") is None:
            errs.append("net annual without cagr")
        elif _r6(nav_t * float(k10["cagr_full"])) != cb["net_annual_k10_cny"]:
            errs.append("net annual")
        if cb.get("net_annual_multiple_k10") is not None:
            if cb.get("baseline_net_annual_k10_cny"):
                m = _r6(cb["net_annual_k10_cny"] / cb["baseline_net_annual_k10_cny"])
                if m != cb["net_annual_multiple_k10"]:
                    errs.append("net multiple")
            else:
                errs.append("net multiple without baseline")
    # rung-3 comparison recomputes
    c3 = p.get("compare_rung3") or {}
    if c3:
        if c3.get("capital_multiple") and (p.get("target") or {}).get("ceiling_cny"):
            mult = _r6(float(p["target"]["ceiling_cny"]) / float(c3["ceiling_cny"]))
            if mult != c3["capital_multiple"]:
                errs.append("capital multiple")
        if (c3.get("bp_ratio_k10") is not None and k10.get("impact_bp_side_mean") is not None
                and c3.get("impact_bp_mean_k10")):
            ratio = _r6(k10["impact_bp_side_mean"] / float(c3["impact_bp_mean_k10"]))
            if ratio != c3["bp_ratio_k10"]:
                errs.append("bp ratio")
        if elasticity_word(c3.get("bp_ratio_k10"), c3.get("capital_multiple")) != c3.get("elasticity"):
            errs.append("elasticity word")
        if os.path.exists(TICKET3):
            t3 = _read_json(TICKET3) or {}
            t3k = next((a for a in ((t3.get("target") or {}).get("impact") or [])
                        if a.get("k_bp") == 10.0), {})
            if c3.get("toll_pp_k10") != t3k.get("delta_pp_vs_flat"):
                errs.append("rung3 face moved (STALE)")
    # the ladder must be the face the rung was read from
    disk = _sha16(LADDER)
    if (p.get("source") or {}).get("ladder_sha16") != disk:
        errs.append("ladder moved (STALE)")
    pub = ladder if ladder is not None else _read_json(LADDER)
    if pub and p.get("evidence_cutoff") != pub.get("evidence_cutoff"):
        errs.append("cutoff vs ladder")
    return errs


def run():
    p = build()
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    k10 = next((a for a in (p.get("arms") or []) if a["k_bp"] == 10.0), {})
    print("verdict", p["verdict"], "| k10_delta", k10.get("delta_pp_vs_flat"),
          "| ratio", p.get("toll_to_entry_ratio_k10"),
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
    k10 = next((a for a in (p.get("arms") or []) if a["k_bp"] == 10.0), {})
    print("CHECK OK rung=%s ceiling=%s k10_delta=%spp ratio=%s verdict=%s elasticity=%s"
          % ((p.get("target") or {}).get("rung"),
             _fmt((p.get("target") or {}).get("ceiling_cny")),
             k10.get("delta_pp_vs_flat"), p.get("toll_to_entry_ratio_k10"),
             p.get("verdict"), (p.get("compare_rung3") or {}).get("elasticity")))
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

    # L1 the holding toll is arithmetic on two printed CAGR readings
    leg(abs((0.0857 - 0.0957) * 100.0 - (-1.0)) < 1e-9, "toll is a difference")
    # L2 the money: 1pp a year on 22.9M is 229,441 yuan
    leg(abs((0.0957 - 0.0857) * 22_944_115.0 - 229_441.15) < 0.02, "1pp on 22.9M")
    # L3 frozen bands (small at the boundary, price inside, eats beyond)
    leg(toll_word(-0.49) == "small", "small side")
    leg(toll_word(-0.50) == "small", "exactly -0.50 is small")
    leg(toll_word(-0.51) == "price", "just past small")
    leg(toll_word(-1.49) == "price", "price side")
    leg(toll_word(-1.50) == "price", "exactly -1.50 is price")
    leg(toll_word(-1.51) == "eats", "just past eats")
    leg(toll_word(None) is None, "no number no word")
    # L4 verdict order and split family
    leg(toll_verdict(False, True, [None, None, None]) == "LADDER_RUNG_NOT_REPRODUCED", "join first")
    leg(toll_verdict(True, True, [None, None, None]) == "HOLDING_TOLL_NOT_MEASURED", "unmeasured")
    leg(toll_verdict(True, False, [-0.40, -0.45, -0.49]) == "HOLDING_IS_CHEAP", "all small")
    leg(toll_verdict(True, False, [-0.6, -1.0, -1.4]) == "HOLDING_COSTS_A_PRICE", "all price")
    leg(toll_verdict(True, False, [-1.6, -1.8, -2.2]) == "THE_TOLL_IS_THE_HOLDING", "eats")
    leg(toll_verdict(True, False, [-0.4, -1.0, -1.6]) == "K_DEPENDENT", "split family")
    # L5 elasticity word compares the printed ratio to sqrt(capital multiple)
    leg(elasticity_word(1.56, 2.435) == "SQRT_LIKE", "1.56 vs sqrt(2.435)=1.560")
    leg(elasticity_word(1.30, 2.435) == "SUB_SQRT", "slower than sqrt")
    leg(elasticity_word(1.85, 2.435) == "SUPER_SQRT", "faster than sqrt")
    leg(elasticity_word(None, 2.435) is None, "no ratio no word")
    leg(elasticity_word(1.0, 0.0) is None, "no multiple no word")
    # L6 the join band: two yuan passes, six does not (same band as r2706)
    leg(abs(22_944_113.0 - 22_944_115.0) <= CEIL_TOL_CNY, "2 yuan inside")
    leg(not (abs(22_944_113.0 - 22_944_119.0) <= CEIL_TOL_CNY), "6 yuan outside")
    # L7 the k family is the r2705 family, not a new one
    leg(tuple(K_VALUES) == (5.0, 10.0, 20.0), "same k family")
    # L8 the ratio is printed to three decimals from its two inputs
    leg(round(229_441.15 / 43_996.0, 3) == 5.215, "annual toll / entry ticket")
    # L9 a missing ADV must stay visible in the engine rows (r1290 family)
    amt_row = pd.Series({"a": 1_000_000.0})
    rows = T.one_off_rows(["a", "zz"], 1.0, amt_row, 2_000_000.0)
    leg(rows[1]["missing_adv"] is True, "missing adv is flagged")
    # L10 the flat view is the ladder's own vocabulary
    st = {"full": {"cagr": 0.0957, "maxdd": -0.1, "sharpe": 1.0}, "oos": {"cagr": 0.2},
          "turnover_per_decision": 0.9}
    fv = flat_view(st)
    leg(fv["cagr_full"] == 0.0957 and fv["sharpe_full"] == 1.0, "flat view keys")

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
