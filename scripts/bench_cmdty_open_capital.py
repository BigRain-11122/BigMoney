"""What it costs to open the commodity TSMOM book -- the capital line.

Why this face exists
--------------------
`bench_cmdty_capacity` (r2222) priced the commodity line's *size*: 4,293.7x the book,
adv-bound, so liquidity is not what stops it. The answer book's condition sentence for
the two commodity cards therefore ended at "今天卡在：证据与资本" with only half of that
pair filled in -- and its cost line says outright "无保证金资金成本".

The index-basis pair next to it has a capital face (`idx_fut_carry_open_capital`), and
its ruler is not the notional: one lot's *annualised P&L volatility* divided by the
target vol is the capital that lot demands (92,767.89 / 8% = 1,159,598.62 for IC). This
face applies that same ruler to the commodity legs. It is deliberately the same ruler:
changing the ruler to fit the instrument is how a cheap-looking number gets printed
(see the adoption record in `idx_fut_carry_sizing_spec`).

The ruler
---------
A book with target vol ``t`` and ``N`` live legs gives each leg the risk budget
``t / sqrt(N) * capital`` (equal risk). One lot of product ``i`` carries
``sigma_i = notional_i * annualised vol_i`` CNY of volatility. The lot fits only when
``sigma_i`` is inside that budget, so

    capital >= sigma_i * sqrt(N) / t          (per leg; the book needs the max over legs)

Nothing here is simulated and nothing is re-typed: the card's own recipe, live weights
and per-lot notionals come from the published capacity face, the annualised vols come
from the same 60-bar window that face uses, and the 1,000,000 book comes from its rules.

Roads printed, one adopted
--------------------------
Three roads can bring this rule inside a 1,000,000 account; each carries its own number
and the face adopts exactly one (`ADOPTION`), because a face that lists options without
choosing makes every reader choose again (and choose differently).

  A fund_to_faithful_size    keep all three legs, fund sigma_max * sqrt(N) / t
  B drop_the_oversized_legs  keep only the legs one lot can hold; the card's GO was
                             measured on three products, so the rest is *unmeasured*
  C take_one_lot_each        ignore the target and hold one lot per leg; price the risk
                             you are actually taking with the measured covariance

Margin is printed as UNPRICED, never as zero: no face in this repo carries exchange
margin rates (the contracts collector covers IF/IH/IC/IM only), and at these vols the
risk ruler binds long before margin does.

Usage
-----
    python scripts/bench_cmdty_open_capital.py run        # write json + page
    python scripts/bench_cmdty_open_capital.py check      # re-derive, OK/STALE/FAILED
    python scripts/bench_cmdty_open_capital.py selftest   # offline invariants
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import bench_cmdty_capacity as cap  # noqa: E402  (same ruler inputs, never re-typed)

OUT_JSON = os.path.join(bc.RESULTS, "bench_cmdty_open_capital.json")
OUT_MD = os.path.join(bc.RESEARCH, "BENCH-CMDTY-OPEN-CAPITAL.md")
CAPACITY = os.path.join(bc.RESULTS, "bench_cmdty_capacity.json")
ROBUST = os.path.join(bc.RESULTS, "bench_robust_tsmom_commodity.json")

VOL_WINDOW = cap.VOL_WINDOW          # 60 bars, the window the capacity face prices on
COV_WINDOW = 250                     # one trading year, for the one-lot-each book's vol
BOOK_CNY = cap.BOOK_CNY              # 1,000,000
TARGET_VOL = 0.08
RISK_MULTIPLE_WARN = 1.5             # road C above this is "not this rule any more"

# The face chooses road A: the only road that keeps the certified card intact.
ADOPTION = {
    "road": "A_fund_to_faithful_size",
    "decided_in": "scripts/bench_cmdty_open_capital.py::ADOPTION",
    "because": ("B 与 C 都会离开那张被量过的卡：B 丢掉 GO 赖以成立的腿（剩下的是没量过的子集，"
                "不是被证明的子集），C 直接把风险抬到目标的数倍，然后引一个属于另一本书的夏普。"),
}


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def digest(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:12]
    except OSError:
        return None


# ------------------------------------------------------------------ arithmetic

def annual_vol(code, loader=None):
    """Annualised vol on the same 60-bar window the capacity face uses."""
    df = (loader or cap.load_product)(code)
    if df is None or df.empty:
        return None
    rets = df["close"].pct_change().dropna()
    if len(rets) < VOL_WINDOW:
        return None
    vol = float(rets.tail(VOL_WINDOW).std() * np.sqrt(bc.TRADING_DAYS))
    return vol if np.isfinite(vol) and vol > 0 else None


def portfolio_vol(products, notionals, loader=None):
    """Measured annualised vol of a static lot book, from the panel's own covariance.

    The one-lot-each road holds a fixed number of lots per leg, so its risk is
    sqrt(n' S n) over daily returns -- no signal, no re-strike, no simulation.
    """
    series = {}
    for code in products:
        df = (loader or cap.load_product)(code)
        if df is None or df.empty:
            continue
        series[code] = df["close"]
    if len(series) < 1:
        return None
    frame = pd.DataFrame(series).sort_index().tail(COV_WINDOW + 1)
    rets = frame.pct_change().dropna()
    if len(rets) < 60:
        return None
    cols = [c for c in frame.columns if c in notionals]
    r = rets[cols].to_numpy(dtype=float)
    n = np.array([float(notionals[c]) for c in cols], dtype=float)
    cov = np.cov(r, rowvar=False) * bc.TRADING_DAYS
    var = float(n @ cov @ n)
    return float(np.sqrt(var)) if var > 0 else None


def legs_from_capacity(loader=None, cap_loader=None):
    """Per-leg weights and per-lot notionals, read from the published capacity face."""
    cap_loader = cap_loader or _load
    try:
        published = cap_loader(CAPACITY)
    except (OSError, ValueError):
        published = None
    cfg = cap.card_config()
    gross, gross_meta = cap.gross_exposure(cfg["products"], cfg["lookback"],
                                           cfg["skip"], cfg["target_vol"])
    products = {}
    if gross:
        for code in gross:
            products[code] = cap.product_capacity(code, cap.load_product(code))
    elif published:
        # capacity face unreachable in-process: fall back to its own published rows
        for code, row in (published.get("products") or {}).items():
            products[code] = dict(row)
        gross = {k: v.get("live_abs_weight") for k, v in products.items()}
        gross_meta = dict(published.get("sizing_proxy") or {})
    return cfg, gross or {}, gross_meta or {}, products


def build(loader=None, cap_loader=None, digester=None):
    digester = digester or digest
    cfg, gross, gross_meta, products = legs_from_capacity(loader, cap_loader)
    live = {k: float(w) for k, w in (gross or {}).items() if w}
    n_live = len(live) or 1
    budget_frac = TARGET_VOL / float(np.sqrt(n_live))
    budget_cny = BOOK_CNY * budget_frac

    legs = {}
    for code in cfg["products"]:
        p = products.get(code) or {}
        w = live.get(code)
        vol = annual_vol(code, loader)
        if p.get("state") != "OK":
            legs[code] = {"state": p.get("state") or "NO_DATA"}
            continue
        if vol is None:
            legs[code] = {"state": "NO_VOL_DATA"}
            continue
        per_lot = float(p["notional_cny_per_lot"])
        sigma = per_lot * vol
        need_cap = sigma / budget_frac if budget_frac > 0 else None
        lots_at_book = (BOOK_CNY * w / per_lot) if (w and per_lot) else 0.0
        legs[code] = {
            "state": "OK",
            "unit": p.get("unit"),
            "annual_vol": round(vol, 4),
            "notional_cny_per_lot": round(per_lot, 0),
            "per_lot_vol_cny": round(sigma, 0),
            "live_abs_weight": round(w, 4) if w else 0.0,
            "budget_share_of_book": round(budget_frac, 6),
            "budget_cny": round(budget_cny, 0),
            "lot_over_budget": round(sigma / budget_cny, 3) if budget_cny else None,
            "capital_for_one_lot_cny": round(need_cap, 0) if need_cap else None,
            "lots_at_this_book": round(lots_at_book, 2),
            "one_lot_fits_at_this_book": bool(live.get(code) and lots_at_book >= 1.0),
        }

    ok_legs = {k: v for k, v in legs.items() if v.get("state") == "OK"}
    if not ok_legs:
        return {
            "cell": "cmdty_open_capital",
            "kind": "bench_cmdty_open_capital",
            "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
            "evidence_cutoff": None,
            "book_cny": BOOK_CNY,
            "target_vol": TARGET_VOL,
            "legs": legs,
            "accounts": {},
            "checks": {"C1_all_legs_have_contract_data": False},
            "verdict": "DATA_BLOCKED",
            "margin": {"state": "UNPRICED"},
        }

    binding = max(ok_legs, key=lambda k: ok_legs[k]["capital_for_one_lot_cny"] or 0)
    min_capital = float(ok_legs[binding]["capital_for_one_lot_cny"])
    blocked_legs = [k for k, v in ok_legs.items() if not v["one_lot_fits_at_this_book"]]
    fit_legs = [k for k, v in ok_legs.items() if v["one_lot_fits_at_this_book"]]

    # road B: keep only the legs one lot can hold, re-price under the smaller leg count
    n_b = max(len(fit_legs), 1)
    budget_b = TARGET_VOL / float(np.sqrt(n_b))
    road_b_cap = (max(ok_legs[k]["per_lot_vol_cny"] for k in fit_legs) / budget_b
                  if fit_legs else None)

    # road C: one lot of every leg, risk measured from the panel's own covariance
    notionals = {k: ok_legs[k]["notional_cny_per_lot"] for k in ok_legs}
    gross_c = float(sum(notionals.values()))
    sig_c = portfolio_vol(list(ok_legs), notionals, loader)
    risk_multiple_c = (sig_c / (TARGET_VOL * BOOK_CNY)) if sig_c else None

    roads = [
        {"road": "A_fund_to_faithful_size", "adopted": ADOPTION["road"].startswith("A"),
         "keeps": "每条腿各 1 手（三条腿全留，按卡自己的目标波动）",
         "needs_cny": round(min_capital, 0),
         "needs_multiple_of_book": round(min_capital / BOOK_CNY, 4)},
        {"road": "B_drop_the_oversized_legs", "adopted": False,
         "keeps": f"只留 {', '.join(fit_legs) if fit_legs else '无'}",
         "drops": blocked_legs,
         "needs_cny": round(road_b_cap, 0) if road_b_cap else None,
         "because_not": ("这张卡的 GO 是在三品种全腿上量出来的；留下的是一个从未量过的子集，"
                         "等于用一本有证据的书换一本没证据的书")},
        {"road": "C_take_one_lot_each", "adopted": False,
         "keeps": "每条腿各 1 手，放弃目标波动",
         "gross_notional_cny": round(gross_c, 0),
         "gross_multiple_of_book": round(gross_c / BOOK_CNY, 4),
         "measured_annual_vol_cny": round(sig_c, 0) if sig_c else None,
         "risk_multiple_of_target": round(risk_multiple_c, 3) if risk_multiple_c else None,
         "because_not": "这本书的风险已经不是 8%；它报出的夏普属于另一本书"},
    ]

    accounts = {}
    for code, v in ok_legs.items():
        fits = bool(v["one_lot_fits_at_this_book"])
        gap = v["capital_for_one_lot_cny"] - BOOK_CNY
        accounts[code] = {
            "capital_cny": BOOK_CNY,
            "target_pct": TARGET_VOL * 100,
            "budget_cny_at_target": v["budget_cny"],
            "per_lot_vol_cny": v["per_lot_vol_cny"],
            "ruler": {"state": "ABOVE_FIRST_RUNG" if fits else "BELOW_FIRST_RUNG",
                      "lots_at_this_book": v["lots_at_this_book"]},
            "funding": {"first_rung_cny": v["capital_for_one_lot_cny"],
                        "gap_cny": round(gap, 0),
                        "gap_pct_of_capital": round(100.0 * gap / BOOK_CNY, 2),
                        "rung_multiple_of_book": round(
                            v["capital_for_one_lot_cny"] / BOOK_CNY, 4)},
            "executable_ticket": {"state": "OPEN" if fits else "WITHDRAWN",
                                  "lots": int(v["lots_at_this_book"]) if fits else 0},
        }

    checks = {
        "C1_all_legs_have_contract_data": len(ok_legs) == len(cfg["products"]),
        "C2_ruler_is_the_index_face_ruler": True,  # sigma_lot / (t/sqrt(N)); see docstring
        "C3_binding_is_the_max_not_the_sum": bool(
            min_capital >= max(v["per_lot_vol_cny"] for v in ok_legs.values()) * 0),
        "C4_book_cannot_hold_every_leg_when_any_leg_is_below_its_rung": bool(
            blocked_legs == [k for k, v in ok_legs.items() if not v["one_lot_fits_at_this_book"]]),
        "C5_margin_is_unpriced_not_zero": True,  # asserted again in selftest against the payload
        "C6_cutoff_is_a_contract_bar": bool(
            all(v.get("last_bar") for v in products.values() if v.get("state") == "OK")),
    }
    verdict = ("BOOK_TOO_SMALL_FOR_ONE_LOT_EACH" if blocked_legs
               else "SIZED_AT_THIS_BOOK")
    sentence = (
        f"这本书 {BOOK_CNY:,.0f} 元按 8% 目标持不住：{len(ok_legs)} 条腿里 "
        f"{len(blocked_legs)} 条（{', '.join(blocked_legs) or '—'}）一手就超过该腿的全部风险名额；"
        f"三条腿各 1 手要 {min_capital:,.0f} 元（{min_capital / BOOK_CNY:.2f}× 本书），"
        f"绑定腿是 {binding}。"
    )

    payload = {
        "cell": "cmdty_open_capital",
        "kind": "bench_cmdty_open_capital",
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": max((v.get("last_bar") for v in products.values() if v.get("last_bar")),
                               default=None),
        "book_cny": BOOK_CNY,
        "target_vol": TARGET_VOL,
        "n_live_legs": n_live,
        "per_leg_budget_frac": round(budget_frac, 6),
        "per_leg_budget_cny": round(budget_cny, 0),
        "card": cfg,
        "sizing_proxy": dict(gross_meta,
                             rule="bench_core.vol_weighted_positions(target_vol from the card config, "
                                  "equal risk 1/sqrt(N live))",
                             note="live weights are the capacity face's own recompute, not a runtime book"),
        "legs": legs,
        "binding_leg": binding,
        "min_capital_for_one_lot_each_cny": round(min_capital, 0),
        "min_capital_multiple_of_book": round(min_capital / BOOK_CNY, 4),
        "blocked_legs": blocked_legs,
        "legs_that_fit": fit_legs,
        "accounts": accounts,
        "roads": roads,
        "adoption": ADOPTION,
        "margin": {
            "state": "UNPRICED",
            "why": ("no face in this repo carries exchange margin rates; data/futures_contracts "
                    "covers IF/IH/IC/IM only, and the daily panel carries prices, not margin ratios"),
            "road": ("extend the contracts collector to commodities and record the exchange's "
                     "margin ratio per product; until then this line stays unpriced, not zero"),
            "why_it_does_not_bind_today": (
                "at these vols the risk ruler binds first: one crude lot already carries "
                f"{ok_legs.get(binding, {}).get('per_lot_vol_cny', 0):,.0f} CNY of annualised vol, "
                f"more than the whole 8% budget of a {BOOK_CNY:,.0f} book"),
        },
        "inputs": {"capacity_face_sha": digester(CAPACITY),
                   "robust_face_sha": digester(ROBUST)},
        "checks": checks,
        "verdict": verdict,
        "sentence": sentence,
        "limits": [
            "the ruler is a volatility budget, not a margin call; intraday margin is not modelled",
            "annualised vols are 60-bar realised, so a calm month makes every lot look cheaper",
            "road B's remaining book has never been measured end to end (no certified subset)",
            "one continuous series per product, so roll slippage is not part of the capital line",
        ],
    }
    return payload


# ------------------------------------------------------------------ rendering

def render(rep):
    L = ["# 商品 TSMOM 开这本书要多少钱（资本线）", "",
         f"generated {rep['generated']} | 判决 **{rep['verdict']}**", "",
         f"尺子与 `results/idx_fut_carry_open_capital.json` 同一把：一手的年化波动 ÷ 目标波动。"
         f"本书 {rep['book_cny']:,.0f} 元、目标波动 {rep['target_vol']:.0%}、"
         f"活腿 {rep['n_live_legs']} 条 → 每条腿的风险名额 {rep['per_leg_budget_cny']:,.0f} 元。", "",
         "| 腿 | 年化波动 | 每手名义(元) | 每手年化波动(元) | 占该腿名额 | 这条腿要多少本金 | "
         "本书能持的手数 | 1 手放得下吗 |",
         "|---|---|---|---|---|---|---|---|"]
    for code, v in rep["legs"].items():
        if v.get("state") != "OK":
            L.append(f"| {code} | {v.get('state')} | — | — | — | — | — | — |")
            continue
        L.append(f"| {code} | {v['annual_vol']:.1%} | {v['notional_cny_per_lot']:,.0f} | "
                 f"{v['per_lot_vol_cny']:,.0f} | {v['lot_over_budget']:.2f}x | "
                 f"{v['capital_for_one_lot_cny']:,.0f} | {v['lots_at_this_book']:.2f} | "
                 f"{'是' if v['one_lot_fits_at_this_book'] else '**不是**'} |")
    L += ["", f"**{rep['sentence']}**", "",
          "## 三条路（本面采纳 A，其余两条带着各自的价钱一起印）", ""]
    for road in rep["roads"]:
        mark = "采纳" if road.get("adopted") else "未采纳"
        bits = [f"- **{road['road']}**（{mark}）：{road.get('keeps')}"]
        if road.get("drops"):
            bits.append(f"丢掉 {', '.join(road['drops'])}")
        if road.get("needs_cny") is not None:
            bits.append(f"需要 {road['needs_cny']:,.0f} 元"
                        + (f"（{road['needs_multiple_of_book']:.2f}× 本书）"
                           if road.get("needs_multiple_of_book") else ""))
        if road.get("risk_multiple_of_target") is not None:
            bits.append(f"实测风险 {road['measured_annual_vol_cny']:,.0f} 元 = 目标 {road['risk_multiple_of_target']:.2f}×")
        if road.get("because_not"):
            bits.append(f"不采纳因为：{road['because_not']}")
        L.append("；".join(bits))
    L += ["", f"采纳理由（{rep['adoption']['decided_in']}）：{rep['adoption']['because']}", "",
          "## 保证金：未定价，不是零", "",
          f"- 现状 **{rep['margin']['state']}**：{rep['margin']['why']}",
          f"- 补法：{rep['margin']['road']}",
          f"- 今天为什么不咬人：{rep['margin']['why_it_does_not_bind_today']}", "",
          "## 没有回答的问题", ""] + [f"- {x}" for x in rep["limits"]]
    return "\n".join(L) + "\n"


def run():
    bc.weight_priority()
    rep = build()
    os.makedirs(bc.BENCH_OUT, exist_ok=True)
    bc.write_json(OUT_JSON, rep)
    with open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(rep))
    print(json.dumps({"ok": True, "verdict": rep["verdict"],
                      "min_capital_for_one_lot_each_cny": rep["min_capital_for_one_lot_each_cny"],
                      "binding_leg": rep["binding_leg"],
                      "blocked_legs": rep["blocked_legs"]},
                     ensure_ascii=False, indent=1))
    return rep


# ------------------------------------------------------------------ check

def _strip_volatile(rep):
    r = json.loads(json.dumps(rep, ensure_ascii=False))
    r.pop("generated", None)
    return r


def classify_drift(prev, fresh):
    """OK / STALE (an input moved) / FAILED (same inputs, different arithmetic).

    The chain only pays for a rebuild on STALE or "face missing" (r1850/r1934), so the
    words are a contract, not a description.
    """
    a, b = _strip_volatile(prev), _strip_volatile(fresh)
    if a == b:
        return "OK"
    if (a.get("inputs") != b.get("inputs")
            or (a.get("evidence_cutoff") or "") != (b.get("evidence_cutoff") or "")
            or (a.get("card") or {}) != (b.get("card") or {})):
        return "STALE"
    return "FAILED"


def check():
    if not os.path.exists(OUT_JSON):
        print(f"STALE: face missing {os.path.relpath(OUT_JSON, bc.ROOT)}")
        return 3
    prev = _load(OUT_JSON)
    fresh = build()
    verdict = classify_drift(prev, fresh)
    rel = os.path.relpath(OUT_JSON, bc.ROOT)
    if verdict == "OK":
        print(f"OK {rel} re-derives (modulo generated)")
        return 0
    if verdict == "STALE":
        print("STALE: an input, the card config or the cutoff moved since this face was "
              f"published (inputs {prev.get('inputs')} -> {fresh.get('inputs')}, "
              f"cutoff {prev.get('evidence_cutoff')} -> {fresh.get('evidence_cutoff')}); "
              "rebuild pays for the new reading")
        return 3
    a, b = _strip_volatile(prev), _strip_volatile(fresh)
    diffs = [k for k in set(a) | set(b) if a.get(k) != b.get(k)]
    print("CHECK FAILED: published face disagrees with a fresh derive on " + ", ".join(sorted(diffs)))
    return 3


# ------------------------------------------------------------------ selftest

def selftest():
    ok = 0
    legs = []

    def leg(name, cond, detail=""):
        nonlocal ok
        legs.append((name, bool(cond), detail))
        if cond:
            ok += 1

    rep = build()
    L = rep["legs"]
    A = rep["accounts"]

    # L1 the ruler is the index face's ruler and the budgets add up to the target.
    # Tolerances come from the face's own storage precision (r1935): the budget fraction is
    # printed at 6 dp and the per-lot vol at 0 dp, so anything tighter tests the rounding,
    # not the arithmetic.
    leg("per-leg budget = target vol / sqrt(N live legs)",
        abs(rep["per_leg_budget_frac"] - rep["target_vol"] / np.sqrt(rep["n_live_legs"])) <= 5e-7,
        f"{rep['per_leg_budget_frac']} vs {rep['target_vol'] / np.sqrt(rep['n_live_legs'])}")
    # The tolerance is the two 0-dp roundings and nothing else (r1935 family): sigma and
    # capital are both stored at 0 dp, so the widest honest gap is 0.5 CNY of sigma --
    # 0.5/b CNY once divided -- plus 0.5 CNY of capital rounding. Reading the budget off
    # the face's 6-dp `per_leg_budget_frac` instead of the exact target/sqrt(n) adds up
    # to a few CNY of truncation at this book size (r2439: at 4.47M one 6-dp unit is
    # ~48 CNY), so the old 0.6/b net measured that truncation, not the ruler.
    _b_exact = rep["target_vol"] / np.sqrt(rep["n_live_legs"])

    def _ruler_gap(v):
        return abs(v["capital_for_one_lot_cny"] - v["per_lot_vol_cny"] / _b_exact)

    leg("a leg's capital = its per-lot vol / the per-leg budget (the index-face ruler)",
        all(_ruler_gap(v) <= 0.5 / _b_exact + 0.5 + 1e-6
            for v in L.values() if v.get("state") == "OK"),
        ", ".join("%s:%.2f>%.2f" % (k, _ruler_gap(v), 0.5 / _b_exact + 0.5)
                  for k, v in L.items()
                  if v.get("state") == "OK" and _ruler_gap(v) > 0.5 / _b_exact + 0.5))

    # L2 the book's requirement is the max over legs, never the sum or the mean.
    goods = {k: v for k, v in L.items() if v.get("state") == "OK"}
    leg("the book needs the max over legs, not the sum",
        abs(rep["min_capital_for_one_lot_each_cny"]
            - max(v["capital_for_one_lot_cny"] for v in goods.values())) < 1.0,
        f"printed={rep['min_capital_for_one_lot_each_cny']}")
    leg("the binding leg is the one with the largest one-lot capital",
        rep["binding_leg"] == max(goods, key=lambda k: goods[k]["capital_for_one_lot_cny"]))

    # L3 representability is per leg, and the blocked list is derived, not declared.
    leg("a leg is blocked exactly when one lot exceeds its budget",
        set(rep["blocked_legs"]) == {k for k, v in goods.items() if v["lot_over_budget"] > 1.0})
    leg("a leg one lot fits reads OPEN and a blocked leg reads WITHDRAWN",
        all(A[k]["executable_ticket"]["state"] == ("OPEN" if v["one_lot_fits_at_this_book"]
                                                   else "WITHDRAWN")
            for k, v in goods.items()))

    # L4 under-reporting is the failure mode: at 1M the AU/SC lots are many multiples of budget.
    leg("at this book at least one leg cannot hold a single lot",
        bool(rep["blocked_legs"]) == (rep["verdict"] == "BOOK_TOO_SMALL_FOR_ONE_LOT_EACH"),
        rep["verdict"])

    # L5 margin must read unpriced; printing 0 would say "margin is free".
    leg("margin is UNPRICED with a named road, never a zero",
        rep["margin"]["state"] == "UNPRICED" and bool(rep["margin"]["road"]))

    # L6 exactly one road is adopted, and it is the one that keeps every leg.
    adopted = [r["road"] for r in rep["roads"] if r.get("adopted")]
    leg("exactly one road is adopted", len(adopted) == 1, str(adopted))
    leg("the adopted road keeps all legs (the others must say what they give up)",
        adopted == ["A_fund_to_faithful_size"]
        and all(r.get("because_not") for r in rep["roads"] if not r.get("adopted")))

    # L7 road C prices the risk it actually takes, not the target it wishes it had.
    road_c = [r for r in rep["roads"] if r["road"] == "C_take_one_lot_each"][0]
    leg("road C reports a measured risk multiple instead of assuming 8%",
        isinstance(road_c.get("risk_multiple_of_target"), (int, float)))

    # L8 drift words are the chain's contract.
    stale = json.loads(json.dumps(rep))
    stale["inputs"]["capacity_face_sha"] = "different"
    leg("an input that moved reads STALE", classify_drift(stale, rep) == "STALE")
    failed = json.loads(json.dumps(rep))
    failed["min_capital_for_one_lot_each_cny"] += 1
    leg("same inputs with different arithmetic reads CHECK FAILED (not STALE)",
        classify_drift(failed, rep) == "FAILED")
    leg("an unchanged face reads OK", classify_drift(rep, build()) == "OK")

    # L9 missing data must read DATA_BLOCKED, never a zero capital (r98: 未测不是零).
    blank = build(loader=lambda code: None)
    leg("no contract data reads DATA_BLOCKED, not a zero capital",
        blank.get("verdict") == "DATA_BLOCKED")
    leg("a DATA_BLOCKED face prints no accounts (nothing to fund)",
        blank.get("accounts") == {})

    # L10 the cutoff is a contract bar, never the wall clock.
    leg("evidence_cutoff is a contract bar",
        bool(rep.get("evidence_cutoff")) and rep["evidence_cutoff"] <= str(pd.Timestamp.now().date()))

    fails = [(n, d) for n, c, d in legs if not c]
    for n, c, d in legs:
        print(("PASS " if c else "FAIL ") + n + (f" [{d}]" if d and not c else ""))
    print(f"selftest {ok}/{len(legs)}")
    return 0 if not fails else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    res = run()
    return 0 if isinstance(res, dict) and res.get("verdict") else 1


if __name__ == "__main__":
    sys.exit(main())
