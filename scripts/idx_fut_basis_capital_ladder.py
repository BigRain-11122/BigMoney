#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""How much capital does one basis-timing lot actually need -- and which ruler says so?

Two published faces answer this differently and neither says why:

  * ``results/idx_fut_carry_open_capital.json`` inherits the carry book's ladder and
    prints a **1,159,599 CNY** first rung for IC (gap 159,599 at a 1,000,000 book).
  * ``results/idx_fut_basis_funding_gap.json`` measures this strategy's own net series
    (``net_ann_pct`` 10.76 / ``net_vol_ann_pct`` 3.277 for IC) on the same 1,000,000
    notional basis.

The carry ladder divides *its* per-lot hedged vol (92,767.89) by an 8% target, which
assumes the lot is on all year.  This strategy is flat half the time (``avg_weight``
0.497), so its measured risk per unit of notional is much smaller -- and so is the
capital that keeps one lot inside the same vol target.  Both answers are correct
arithmetic on different objects; the reader is left to guess which one stops them.

This face prints both, names what each one assumes, and adds the thing neither face
has: a capital -> whole-lots -> money table.  Per lot, in CNY:

    annual return  = net_ann_pct  * notional_per_contract
    annual risk    = net_vol_pct  * notional_per_contract

and a whole lot is ``notional / 1,000,000`` = 1.265 units of the strategy's own
notional basis (IC), so one lot is *more* than the strategy's target size -- the
integer-lot step, printed rather than smoothed away.

Three things this face refuses:
  * to repeal the carry ladder -- its first rung is printed next to this one, with the
    ratio and the reason, and neither is called the winner;
  * to print leverage without the margin call that comes with it -- the margin per lot
    and the day a 1-sigma move would use are printed in every grid row;
  * to quote a single vol target -- 8/10/12/16/20% are all printed, because the target
    is a choice of how much drawdown the account tolerates, not a fact.

usage: python scripts/idx_fut_basis_capital_ladder.py [run|check|show|selftest]
"""
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

FACE = "idx_fut_basis_capital_ladder"
JSON_PATH = os.path.join(ROOT, "results", FACE + ".json")
DOC_PATH = os.path.join(ROOT, "research", "IDX-FUT-BASIS-CAPITAL-LADDER.md")
GAP_PATH = os.path.join(ROOT, "results", "idx_fut_basis_funding_gap.json")
CAPITAL_PATH = os.path.join(ROOT, "results", "idx_fut_carry_open_capital.json")
IMPACT_PATH = os.path.join(ROOT, "results", "bench_impact_curve.json")

MARGIN_RATE = 0.12                    # frozen on the card (WORK-BANK-PROPOSAL-bm-c-r2238)
K_MID = 0.3
BASE_TARGET = 0.08                    # the carry ladder's own 8% -- the one being compared
TARGET_GRID = (0.08, 0.10, 0.12, 0.16, 0.20)
CAPITAL_GRID = (500_000.0, 1_000_000.0, 1_500_000.0, 2_000_000.0,
                3_000_000.0, 5_000_000.0, 10_000_000.0)
BOOK_NOTIONAL = 1_000_000.0           # the basis face's own unit basis (weights are 0..1 here)
EPS = 1e-9

BEGIN = "<!-- IDX-FUT-BASIS-CAPITAL-LADDER:BEGIN -->"
END = "<!-- IDX-FUT-BASIS-CAPITAL-LADDER:END -->"


# ---------------------------------------------------------------- pure arithmetic
def lots_for(capital, per_lot_vol_cny, margin_per_lot_cny, target):
    """Whole lots a capital can carry under both rulers; the binding one is named.

    The vol ruler is "annual risk of the position <= target * capital".  The margin
    ruler is "posted margin <= capital" -- the hard stop, not a risk statement.
    """
    if not capital or not per_lot_vol_cny or not margin_per_lot_cny or not target:
        return {"lots": 0, "by_vol": 0, "by_margin": 0, "binding": "UNMEASURED"}
    by_vol = int(math.floor((target * capital) / per_lot_vol_cny + EPS))
    by_margin = int(math.floor(capital / margin_per_lot_cny + EPS))
    n = max(0, min(by_vol, by_margin))
    binding = "vol_target" if by_vol <= by_margin else "margin"
    return {"lots": n, "by_vol": max(0, by_vol), "by_margin": max(0, by_margin),
            "binding": binding}


def capital_for_lots(n, per_lot_vol_cny, target):
    """Capital that keeps n lots exactly at the vol target (the inverse of lots_for)."""
    if not n or not per_lot_vol_cny or not target:
        return None
    return round(n * per_lot_vol_cny / target, 2)


def per_lot_cny(ann_pct, notional):
    """A percentage of notional as money, the unit the ladder is built from."""
    if ann_pct is None or not notional:
        return None
    return round(ann_pct / 100.0 * notional, 2)


def product_ladder(p):
    """Turn one product's measured stats into per-lot money, rungs and a capital grid."""
    if not p or p.get("status") != "ok":
        return {"status": (p or {}).get("status", "MISSING"),
                "ann_ret_pct": (p or {}).get("ann_ret_pct"),
                "ann_vol_pct": (p or {}).get("ann_vol_pct")}
    notional = p["notional_cny"]
    ret_cny = per_lot_cny(p["ann_ret_pct"], notional)
    vol_cny = per_lot_cny(p["ann_vol_pct"], notional)
    margin = round(MARGIN_RATE * notional, 2)
    units_per_lot = round(notional / BOOK_NOTIONAL, 6)

    rungs = {}
    for t in TARGET_GRID:
        rungs["%g%%" % (t * 100.0)] = capital_for_lots(1, vol_cny, t)

    grid = []
    for cap in CAPITAL_GRID:
        base = lots_for(cap, vol_cny, margin, BASE_TARGET)
        n = base["lots"]
        row = {
            "capital_cny": cap,
            "lots_by_margin": base["by_margin"],
            "lots_by_vol_at_base": base["by_vol"],
            "lots": n,
            "binding": base["binding"],
            "leverage_vs_book": (round(n * notional / cap, 4) if cap and n else 0.0),
            "ann_ret_cny": (round(n * ret_cny, 2) if ret_cny is not None else None),
            "ann_ret_pct_of_capital": (round(100.0 * n * ret_cny / cap, 4)
                                       if cap and ret_cny is not None else None),
            "ann_vol_cny": (round(n * vol_cny, 2) if vol_cny is not None else None),
            "ann_vol_pct_of_capital": (round(100.0 * n * vol_cny / cap, 4)
                                       if cap and vol_cny is not None else None),
            "margin_used_cny": (round(n * margin, 2) if n else 0.0),
            "lots_at_each_target": {"%g%%" % (t * 100.0):
                                    lots_for(cap, vol_cny, margin, t)["lots"]
                                    for t in TARGET_GRID},
        }
        grid.append(row)

    return {
        "status": "ok",
        "ann_ret_pct": p["ann_ret_pct"],
        "ann_vol_pct": p["ann_vol_pct"],
        "avg_weight": p.get("avg_weight"),
        "bars": p.get("bars"),
        "full_years": p.get("full_years"),
        "per_lot": {
            "notional_cny": notional,
            "units_of_book_notional": units_per_lot,
            "ann_ret_cny": ret_cny,
            "ann_vol_cny": vol_cny,
            "ann_ret_pct_of_notional": round(100.0 * ret_cny / notional, 4) if ret_cny else None,
            "ann_vol_pct_of_notional": round(100.0 * vol_cny / notional, 4) if vol_cny else None,
            "sharpe_like": (round(ret_cny / vol_cny, 4)
                            if ret_cny is not None and vol_cny else None),
        },
        "margin_per_lot_cny": margin,
        "first_lot_capital_by_target": rungs,
        "grid": grid,
    }


def two_rulers(own_first_lot, carry_rung):
    """Print both rungs; say which assumes what; refuse to call a winner."""
    if own_first_lot is None or carry_rung is None:
        return {"state": "UNMEASURED"}
    ratio = round(carry_rung / own_first_lot, 4) if own_first_lot else None
    cheaper = "own_measured_risk" if own_first_lot < carry_rung else "carry_ladder"
    return {
        "own_measured_risk_first_lot_cny": own_first_lot,
        "carry_ladder_first_rung_cny": carry_rung,
        "carry_over_own": ratio,
        "cheaper_ruler": cheaper,
        "own_ruler_assumes": "按本策略自己的时变仓位算风险：空仓那半天风险真是零，"
                             "所以实测 sigma 里已经把空仓剔掉了",
        "carry_ruler_assumes": "按 carry 账本自己的每手对冲波动算：一手全年都在场",
        "why_they_differ": "差的那一截就是空仓时间——自测尺的 sigma 量在平均在场约 0.5 的序列上，"
                           "carry 尺不是",
        "verdict": ("TWO_RULERS_DISAGREE_AT_ONE_LOT"
                    if abs(ratio - 1.0) > 0.02 else "TWO_RULERS_AGREE"),
    }


# ---------------------------------------------------------------- disk inputs
def _load(path):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return None


def _sha(path):
    """Byte identity of an input file: the only provenance key every upstream has.

    ``idx_fut_basis_funding_gap.json`` carries no ``generated`` field, so a timestamp
    comparison there is always None == None -- a STALE leg that can never fire.  Bytes
    are what the upstream face actually is (r1311).
    """
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except (IOError, OSError):
        return None


def read_inputs():
    """Everything the face needs, read-only: two published faces and nothing else."""
    gap = _load(GAP_PATH)
    cap = _load(CAPITAL_PATH)
    impact = _load(IMPACT_PATH)
    products, carry = {}, {}
    for code in ("IC", "IM"):
        g = ((gap or {}).get("products") or {}).get(code) or {}
        r = (g.get("readings") or {}).get("k" + str(K_MID).replace(".", "")) or {}
        ip = ((impact or {}).get("products") or {}).get(code) or {}
        notional = ip.get("notional_cny_per_contract")
        if not notional:
            notional = (((gap or {}).get("capital") or {}).get(code) or {}).get(
                "notional_cny_per_contract")
        ann_ret = r.get("net_ann_pct")
        ann_vol = g.get("net_vol_ann_pct")
        if ann_ret is None or ann_vol is None or not notional:
            products[code] = {"status": "UPSTREAM_INCOMPLETE",
                              "ann_ret_pct": ann_ret, "ann_vol_pct": ann_vol}
        else:
            products[code] = {"status": "ok", "ann_ret_pct": ann_ret, "ann_vol_pct": ann_vol,
                              "notional_cny": notional, "avg_weight": g.get("avg_weight"),
                              "bars": g.get("bars"), "full_years": g.get("full_years")}
        fr = ((((cap or {}).get("accounts") or {}).get(code) or {}).get("funding") or {})
        carry[code] = fr.get("first_rung_cny")
    meta = {
        "gap_generated": (gap or {}).get("generated"),
        "gap_cutoff": (gap or {}).get("evidence_cutoff"),
        "carry_generated": (cap or {}).get("generated"),
        "impact_generated": (impact or {}).get("generated"),
        "gap_sha256": _sha(GAP_PATH),
        "carry_sha256": _sha(CAPITAL_PATH),
        "impact_sha256": _sha(IMPACT_PATH),
    }
    return products, carry, meta


# ---------------------------------------------------------------- build
def build(products, carry_rungs):
    payload = {
        "face": FACE,
        "why": "two published faces give two first-rung numbers for the same lot and "
               "neither says what the other assumes",
        "inputs": {"funding_gap": "results/idx_fut_basis_funding_gap.json (read-only)",
                   "carry_capital": "results/idx_fut_carry_open_capital.json (read-only)",
                   "impact": "results/bench_impact_curve.json (read-only, notional only)"},
        "config": {"margin_rate": MARGIN_RATE, "k_mid": K_MID, "base_target_pct": BASE_TARGET * 100.0,
                   "target_grid": list(TARGET_GRID), "capital_grid": list(CAPITAL_GRID)},
        "products": {},
    }
    for code in ("IC", "IM"):
        lad = product_ladder(products.get(code))
        if lad.get("status") == "ok":
            own = (lad["first_lot_capital_by_target"].get("%g%%" % (BASE_TARGET * 100.0)))
            lad["rulers"] = two_rulers(own, carry_rungs.get(code))
            lad["carry_rung_capital_for_n_lots"] = [
                {"lots": n, "capital_cny": (round(n * carry_rungs[code], 2)
                                            if carry_rungs.get(code) else None)}
                for n in (1, 2, 3, 5)]
        payload["products"][code] = lad

    ok = {c: v for c, v in payload["products"].items() if v.get("status") == "ok"}
    if not ok:
        payload["verdict"] = "NO_UPSTREAM_FACE"
        payload["headline"] = "上游面缺，本面不印数（缺面不是零手）"
        return payload
    cheapest = min((v["rulers"]["own_measured_risk_first_lot_cny"], c)
                   for c, v in ok.items())
    payload["book"] = {
        "cheapest_own_ruler_lot_cny": cheapest[0],
        "cheapest_product": cheapest[1],
        "cheapest_carry_rung_cny": min((v["rulers"]["carry_ladder_first_rung_cny"], c)
                                       for c, v in ok.items())[0],
    }
    payload["verdict"] = ("OWN_RULER_CHEAPER_THAN_CARRY_LADDER"
                          if payload["book"]["cheapest_own_ruler_lot_cny"]
                          < payload["book"]["cheapest_carry_rung_cny"]
                          else "CARRY_LADDER_CHEAPER_THAN_OWN_RULER")
    payload["headline"] = headline(payload)
    payload["limits"] = [
        "净收益与净波动都取自已发布面（read-only），本面不重算引擎，也不改上游任何一个数。",
        "波动目标是账户参数的选项（8/10/12/16/20% 全印），不是本面发现的常数；8% 只是 carry 阶梯拿来对比的那一档。",
        "整手不可分：一手 = 1.265 个策略名义基座，比策略自身 0.79 手的目标多一点，"
        "这一步取整的放大已印在 per_lot.units_of_book_notional，不做平滑。",
        "杠杆行按「资本只作保证金」算，收益与回撤同时放大；实际要留追缴缓冲，1σ 日变动金额见 per_lot.ann_vol_cny/sqrt(244)。",
        "保证金率 12% 是卡上冻结值，不是交易所当期公告；它只决定保证金那条线，不改变波动目标那条线。",
        "平均在场 0.497 是权重路径的时间平均，不是「一半时间满仓」的字面事实（权重连续 0..1）。",
        "上游 idx_fut_basis_funding_gap.json 不带 generated 字段，本面用它的文件字节 sha256 当身份"
        "（时间戳恒 None 的 STALE 腿等于没有腿）。",
        "每次资本档上都是波动目标先绑（保证金从未成为约束：策略风险约 3.3% 名义 < 保证金 12%），"
        "所以能加仓的旋钮是波动目标，不是保证金档；后者只是物理下限。",
    ]
    return payload


def headline(p):
    bits = []
    for code in ("IC", "IM"):
        v = (p["products"].get(code) or {})
        if v.get("status") != "ok":
            continue
        r = v["rulers"]
        bits.append("%s：自测尺 %s 元/手（%g%%目标）vs carry 阶梯 %s 元/手，差 %.2f×"
                    % (code, _cny(r["own_measured_risk_first_lot_cny"]),
                       p["config"]["base_target_pct"],
                       _cny(r["carry_ladder_first_rung_cny"]),
                       r["carry_over_own"] or 0.0))
    if not bits:
        return ""
    return "一手到底要多少钱，取决于用哪把尺子 —— " + "；".join(bits) + \
           "。差的那一截是空仓时间：本策略平均在场 %s，carry 阶梯假设手常年满仓。" % (
               ", ".join("%s %.3f" % (c, (p["products"][c].get("avg_weight") or 0))
                         for c in ("IC", "IM") if (p["products"].get(c) or {}).get("status") == "ok"))


def with_meta(p, meta):
    """Attach the input provenance the same way for run() and check().

    Both paths decorate the face; doing it in two places is how ``evidence_cutoff``
    came to exist only on the written face and made every check report STALE.
    """
    p["upstream"] = meta
    p["evidence_cutoff"] = meta.get("gap_cutoff") or "n/a"
    return p


def _cny(x):
    return "—" if x is None else "{:,.0f}".format(x)


# ---------------------------------------------------------------- doc
def render_doc(p):
    lines = [BEGIN,
             "# 基差择时：一手要多少资本——两把尺子，各自说清假设",
             "",
             "generated %s ｜ 数据截止 %s" % (p.get("generated", ""), p.get("evidence_cutoff", "")),
             "",
             "## 一句话", "", p["headline"], ""]
    for code in ("IC", "IM"):
        v = p["products"].get(code) or {}
        if v.get("status") != "ok":
            lines.append("## %s —— %s（不印数）" % (code, v.get("status")))
            continue
        pl, r = v["per_lot"], v["rulers"]
        lines += ["## %s" % code, "",
                  "| 量 | 值 |", "|---|---|",
                  "| 每手名义 | %s 元（= %.3f 个策略基座） |"
                  % (_cny(pl["notional_cny"]), pl["units_of_book_notional"]),
                  "| 每手年化净收益 | %s 元（%.2f%% 名义） |"
                  % (_cny(pl["ann_ret_cny"]), pl["ann_ret_pct_of_notional"]),
                  "| 每手年化风险 | %s 元（%.2f%% 名义） |"
                  % (_cny(pl["ann_vol_cny"]), pl["ann_vol_pct_of_notional"]),
                  "| 收益/风险 | %.2f |" % (pl["sharpe_like"] or 0),
                  "| 每手保证金（12%%） | %s 元 |" % _cny(v["margin_per_lot_cny"]),
                  "| 策略平均在场 | %.3f |" % (v.get("avg_weight") or 0),
                  "",
                  "**两把尺子（%g%% 波动目标，一手）：** 自测尺 **%s 元**；carry 阶梯 **%s 元**；"
                  "carry/自测 = **%.2f×** → %s。"
                  % (p["config"]["base_target_pct"],
                     _cny(r["own_measured_risk_first_lot_cny"]),
                     _cny(r["carry_ladder_first_rung_cny"]), r["carry_over_own"] or 0,
                     r["verdict"]),
                  "",
                  "- 自测尺假设：%s" % r["own_ruler_assumes"],
                  "- carry 尺假设：%s" % r["carry_ruler_assumes"],
                  "- 为什么不同：%s" % r["why_they_differ"],
                  "",
                  "### 一手需要多少资本（按目标）", "",
                  "| 波动目标 | 1 手资本 | 2 手资本 | 3 手资本 |", "|---|---|---|---|"]
        rungs = v["first_lot_capital_by_target"]
        for t in TARGET_GRID:
            key = "%g%%" % (t * 100.0)
            one = rungs.get(key)
            lines.append("| %s | %s | %s | %s |"
                         % (key, _cny(one),
                            _cny(round(2 * one, 2) if one else None),
                            _cny(round(3 * one, 2) if one else None)))
        lines += ["", "### 资本 → 整手 → 钱（%g%% 目标）" % p["config"]["base_target_pct"], "",
                  "| 资本 | 整手 | 绑定 | 年净收益 | 年风险 | 风险占资本 | 杠杆 | 保证金占用 |",
                  "|---|---|---|---|---|---|---|---|"]
        for g in v["grid"]:
            lines.append("| %s | %d | %s | %s | %s | %.2f%% | %.2f× | %s |"
                         % (_cny(g["capital_cny"]), g["lots"], g["binding"],
                            _cny(g["ann_ret_cny"]), _cny(g["ann_vol_cny"]),
                            g["ann_vol_pct_of_capital"] or 0.0,
                            g["leverage_vs_book"] or 0.0, _cny(g["margin_used_cny"])))
        lines += ["", "### 同样手数若按 carry 阶梯要多少资本", "",
                  "| 手数 | carry 阶梯资本 |", "|---|---|"]
        for row in v["carry_rung_capital_for_n_lots"]:
            lines.append("| %d | %s |" % (row["lots"], _cny(row["capital_cny"])))
        lines.append("")
    lines += ["## 本面不做什么", ""]
    lines += ["- %s" % x for x in (p.get("limits") or [])]
    lines += ["", END]
    return "\n".join(lines) + "\n"


def write_doc(p):
    os.makedirs(os.path.dirname(DOC_PATH), exist_ok=True)
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_doc(p))
    return DOC_PATH


def _now():
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------- run
def run(write=True):
    products, carry, meta = read_inputs()
    p = build(products, carry)
    p = with_meta(p, meta)
    if write:
        p["generated"] = _now()
        os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
        with io.open(JSON_PATH, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(p, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        write_doc(p)
    for code in ("IC", "IM"):
        v = p["products"].get(code) or {}
        if v.get("status") != "ok":
            print("%s: %s" % (code, v.get("status")))
            continue
        pl, r = v["per_lot"], v["rulers"]
        print("%s: per lot ret %s / risk %s CNY | own rung %s vs carry %s (%.2fx) | %s"
              % (code, _cny(pl["ann_ret_cny"]), _cny(pl["ann_vol_cny"]),
                 _cny(r["own_measured_risk_first_lot_cny"]),
                 _cny(r["carry_ladder_first_rung_cny"]),
                 r["carry_over_own"] or 0.0, p["verdict"]))
    return 0 if p.get("verdict") not in ("NO_UPSTREAM_FACE",) else 2


# ---------------------------------------------------------------- check
def check():
    """Re-derive from disk and compare cell by cell; drift in *inputs* is STALE."""
    face = _load(JSON_PATH)
    if not face:
        print(json.dumps({"ok": False, "problems": ["face missing: " + JSON_PATH]}))
        return 2
    products, carry, meta = read_inputs()
    fresh = with_meta(build(products, carry), meta)
    problems, stale = [], []

    # the inputs this face was built from must still be the ones on disk
    up = face.get("upstream") or {}
    for key in ("gap_generated", "gap_cutoff", "carry_generated", "impact_generated",
                "gap_sha256", "carry_sha256", "impact_sha256"):
        if up.get(key) != meta.get(key):
            stale.append("upstream %s: %r -> %r" % (key, up.get(key), meta.get(key)))
    if (face.get("evidence_cutoff") or None) != (fresh.get("evidence_cutoff") or None):
        stale.append("evidence_cutoff %r -> %r"
                     % (face.get("evidence_cutoff"), fresh.get("evidence_cutoff")))

    for code in ("IC", "IM"):
        f = (face.get("products") or {}).get(code) or {}
        n = (fresh.get("products") or {}).get(code) or {}
        if f.get("status") != n.get("status"):
            problems.append("%s: status %r vs %r" % (code, f.get("status"), n.get("status")))
            continue
        if n.get("status") != "ok":
            continue
        for key in ("ann_ret_pct", "ann_vol_pct", "margin_per_lot_cny",
                    "first_lot_capital_by_target", "per_lot", "grid", "rulers",
                    "carry_rung_capital_for_n_lots"):
            if f.get(key) != n.get(key):
                problems.append("%s: %s differs" % (code, key))
        # internal identities that must hold on the published face, not just on fresh
        pl = f.get("per_lot") or {}
        nn = pl.get("notional_cny")
        if nn and pl.get("ann_ret_cny") is not None:
            want = round(pl["ann_ret_cny"] / nn * 100.0, 4)
            if abs(want - (pl.get("ann_ret_pct_of_notional") or 0.0)) > 1e-3:
                problems.append("%s: ret %% of notional does not invert" % code)
        if pl.get("ann_ret_cny") and pl.get("ann_vol_cny"):
            want = round(pl["ann_ret_cny"] / pl["ann_vol_cny"], 4)
            if abs(want - (pl.get("sharpe_like") or 0.0)) > 1e-4:
                problems.append("%s: sharpe_like does not invert" % code)
        # grid must agree with the closed-form ruler on the published per-lot numbers
        margin = f.get("margin_per_lot_cny")
        vol_cny = pl.get("ann_vol_cny")
        for row in (f.get("grid") or []):
            want = lots_for(row["capital_cny"], vol_cny, margin, BASE_TARGET)
            if row["lots"] != want["lots"] or row["binding"] != want["binding"]:
                problems.append("%s: grid row %s lots/binding %r vs %r"
                                % (code, _cny(row["capital_cny"]),
                                   (row["lots"], row["binding"]),
                                   (want["lots"], want["binding"])))

    if stale or problems:
        print(json.dumps({"ok": False, "stale": stale, "problems": problems}, ensure_ascii=False))
        print("STALE upstream changed -- re-run to refresh" if stale else "CHECK FAILED")
        return 3 if stale and not problems else 4
    print(json.dumps({"ok": True, "products": sorted((face.get("products") or {})),
                      "verdict": face.get("verdict")}, ensure_ascii=False))
    return 0


def show():
    face = _load(JSON_PATH)
    if not face:
        print("no face on disk: %s" % JSON_PATH)
        return 2
    print(face.get("headline", ""))
    for code in ("IC", "IM"):
        v = face["products"].get(code) or {}
        if v.get("status") != "ok":
            print("%s: %s" % (code, v.get("status")))
            continue
        r, pl = v["rulers"], v["per_lot"]
        print("%s own=%s carry=%s (%.2fx) ret=%s vol=%s"
              % (code, _cny(r["own_measured_risk_first_lot_cny"]),
                 _cny(r["carry_ladder_first_rung_cny"]), r["carry_over_own"] or 0,
                 _cny(pl["ann_ret_cny"]), _cny(pl["ann_vol_cny"])))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    fails, checks = [], []

    def chk(name, cond, extra=""):
        checks.append(name)
        if not cond:
            fails.append("%s%s" % (name, (" -- " + extra) if extra else ""))

    # L1 money from a percentage of notional
    chk("L1 per_lot_cny is pct*notional", per_lot_cny(10.0, 1_000_000.0) == 100_000.0)
    # L2 exactly-at-target capital buys one lot, not zero
    chk("L2 exact budget buys one lot",
        lots_for(500_000.0, 40_000.0, 150_000.0, 0.08)["lots"] == 1)
    # L3 just below the target buys none (hard vol cap)
    chk("L3 just below buys none",
        lots_for(499_000.0, 40_000.0, 150_000.0, 0.08)["lots"] == 0)
    # L4 the margin ruler can bind even when the vol ruler allows more
    r = lots_for(1_000_000.0, 10_000.0, 300_000.0, 0.08)
    chk("L4 margin binds when vol allows more",
        r["binding"] == "margin" and r["lots"] == r["by_margin"] == 3)
    # L5 and the vol ruler can bind even when margin allows more
    r = lots_for(1_000_000.0, 90_000.0, 100_000.0, 0.08)
    chk("L5 vol binds when margin allows more",
        r["binding"] == "vol_target" and r["lots"] == r["by_vol"] == 0)
    # L6 the two ladders invert each other
    sig, tgt = 41_455.4, 0.08
    chk("L6 capital ladder inverts lots_for",
        lots_for(capital_for_lots(3, sig, tgt), sig, 151_804.8, tgt)["lots"] == 3)
    # L7 grid lots never decrease as capital grows
    p = {"status": "ok", "ann_ret_pct": 10.76, "ann_vol_pct": 3.277,
         "notional_cny": 1_265_040.0, "avg_weight": 0.497, "bars": 2392, "full_years": 9.8}
    lad = product_ladder(p)
    lots = [row["lots"] for row in lad["grid"]]
    chk("L7 grid monotone in capital", all(b >= a for a, b in zip(lots, lots[1:])), str(lots))
    # L8 grid cell agrees with the closed form on its own published numbers
    chk("L8 grid agrees with lots_for",
        all(row["lots"] == lots_for(row["capital_cny"], lad["per_lot"]["ann_vol_cny"],
                                    lad["margin_per_lot_cny"], BASE_TARGET)["lots"]
            for row in lad["grid"]))
    # L9 risk pct of capital equals n*vol/capital on every row
    chk("L9 risk pct inverts",
        all(abs((row["ann_vol_pct_of_capital"] or 0.0)
                - 100.0 * row["lots"] * lad["per_lot"]["ann_vol_cny"] / row["capital_cny"])
            < 1e-3 for row in lad["grid"]))
    # L10 leverage is n*notional/capital
    chk("L10 leverage inverts",
        all(abs((row["leverage_vs_book"] or 0.0)
                - row["lots"] * lad["per_lot"]["notional_cny"] / row["capital_cny"]) < 1e-3
            for row in lad["grid"]))
    # L11 two rulers keep both numbers and never collapse to one
    tr = two_rulers(518_192.0, 1_159_598.62)
    ck11 = (tr["own_measured_risk_first_lot_cny"] == 518_192.0
            and tr["carry_ladder_first_rung_cny"] == 1_159_598.62
            and abs(tr["carry_over_own"] - 1_159_598.62 / 518_192.0) < 1e-4
            and tr["verdict"] == "TWO_RULERS_DISAGREE_AT_ONE_LOT")
    chk("L11 two rulers both printed, disagree named", ck11)
    # L12 agreeing rulers are named as agreeing, not as a single number
    tr2 = two_rulers(1_000_000.0, 1_000_000.0)
    chk("L12 agreement is named",
        tr2["verdict"] == "TWO_RULERS_AGREE" and tr2["cheaper_ruler"] == "carry_ladder")
    # L13 an incomplete product is labelled, never published as ok
    chk("L13 incomplete labelled",
        product_ladder({"status": "UPSTREAM_INCOMPLETE"})["status"] == "UPSTREAM_INCOMPLETE")
    # L14 a missing upstream face makes the whole build refuse, not default to zero
    pz = build({"IC": {"status": "UPSTREAM_INCOMPLETE"}, "IM": {"status": "UPSTREAM_INCOMPLETE"}},
               {"IC": None, "IM": None})
    chk("L14 empty upstream refuses", pz["verdict"] == "NO_UPSTREAM_FACE")
    # L15 the target is read, not hard-coded: a 10% target needs 0.8x the capital of 8%
    r8 = lad["first_lot_capital_by_target"]["8%"]
    r10 = lad["first_lot_capital_by_target"]["10%"]
    chk("L15 target read not hard-coded", abs(r8 / r10 - 1.25) < 1e-6, "%.6f" % (r8 / r10))
    # L16 zero margin or zero vol never silently becomes "unlimited lots"
    chk("L16 degenerate inputs give zero", lots_for(1e9, 0.0, 1.0, 0.08)["lots"] == 0)
    # L17 one lot is more than the strategy's own target size (the integer step is printed)
    chk("L17 units per lot > 1 for IC",
        abs(lad["per_lot"]["units_of_book_notional"] - 1.26504) < 1e-5)

    print("idx_fut_basis_capital_ladder selftest %d/%d PASS%s"
          % (len(checks) - len(fails), len(checks),
             "" if not fails else " -- FAIL: " + "; ".join(fails)))
    return 0 if not fails else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lower().lstrip("-")
    if cmd in ("run", ""):
        return run()
    if cmd == "check":
        return check()
    if cmd == "show":
        return show()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
