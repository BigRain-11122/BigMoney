"""What does a yuan actually earn at each wallet size, once the capacity ceiling is priced?

The capacity chain (r2694..r2697) answers "does this order fit?" -- today's ticket, the
thinnest session of the last 120, and a ladder that says how far the book weight k has to
come down as the wallet grows.  The last face (r2697) printed the *fraction* and left one
line unverified on purpose: "cutting k is adding cash; this face does not price the
opportunity cost of that cash."  Nobody has yet answered the question the person writing the
cheque actually asks:

  > if I sign X yuan, what does the book earn per year -- stocks plus the cash I am forced
  > to hold?

This face answers it with one weighted identity, not a new backtest:

    k_used(X) = min(k_now, ceiling * k_now / X)          # r2697 ladder, closed form
    yield(X)  = k_used * equity_yield + (1 - k_used) * cash_yield

Inputs, all published faces, nothing re-estimated:

  ceiling, k_now   results/etf_book_capital_confirmation.json   (r2697)
  equity_yield     results/etf_equity_alpha.json  runs[label=equity_only]
                   -> caliber.entry_lag1_cagr (decide at close t, own from open t+1)
  cash_yield       data/repo_daily/GC001.csv, last close (annualised percent, /100)

Rules that are not negotiable (each has a selftest leg):

  * the cash rate on the panel is a percent (1.425 means 1.425%/yr).  Dividing by 100
    happens exactly once, in `cash_yield_pct_to_frac`, and is asserted there;
  * below the ceiling the yield is flat -- a bigger wallet is the same book at the same
    weight, so the only thing that moves is the absolute yuan earned;
  * above the ceiling an extra yuan buys zero stock, so it earns the cash rate and the
    blended yield decays toward cash as capital grows; the face prints the decay per
    extra 1,000,000 CNY, not an adjective;
  * the inverse question ("what is the largest wallet that still earns T%?") is solved
    closed-form and back-substituted -- if the answer does not reproduce T, the face is
    wrong and says so;
  * if the cash rate out-earns the equity arm the curve rises with capital; the face
    names that state (CASH_OUTYIELDS_EQUITY) instead of printing a decay that is not there;
  * missing input = no face, reason named.  Never a zero.

This is the yield of *today's frozen weights* held forever -- not the book's own long-run
CAGR (that is all_classes 8.56% in etf_equity_alpha, which rebalances between asset
classes).  The page says so in as many words.

Usage:
  python scripts/etf_book_capital_yield.py selftest
  python scripts/etf_book_capital_yield.py run
  python scripts/etf_book_capital_yield.py check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

RESULT = os.path.join(ROOT, "results", "etf_book_capital_yield.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_CAPITAL_YIELD.md")
CAP_FACE = os.path.join(ROOT, "results", "etf_book_capital_confirmation.json")
EQ_FACE = os.path.join(ROOT, "results", "etf_equity_alpha.json")
CASH_PANEL = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")

# wallets a reader actually weighs; the ceiling rung is inserted at runtime
LADDER = (1_000_000.0, 3_000_000.0, 5_000_000.0, 10_000_000.0,
          15_000_000.0, 20_000_000.0, 30_000_000.0, 50_000_000.0, 100_000_000.0)
# targets the reader might anchor on when asking "how much can I sign?"
TARGETS = (0.06, 0.05, 0.04, 0.03)
# the ceiling is published in whole yuan; half a yuan is the same wallet
CEILING_EPS = 0.5
# cross-check tolerances
DRIFT_ABS_CNY = 1.0
DRIFT_ABS_RATE = 1e-12


# ---------------------------------------------------------------- arithmetic
def cash_yield_pct_to_frac(close_pct):
    """Panel close is an annualised percent; the arithmetic below is in fractions."""
    return float(close_pct) / 100.0


def k_used_at(capital, ceiling, k_now):
    """Book weight actually executable at this wallet.  Closed form of the r2697 ladder."""
    if capital is None or capital <= 0 or not ceiling or k_now is None or k_now <= 0:
        return None
    if capital <= float(ceiling) + CEILING_EPS:
        return float(k_now)
    return float(ceiling) * float(k_now) / float(capital)


def mix_yield(k, equity_yield, cash_yield):
    """Blended annual yield of a book held at weight k with the rest in cash."""
    if k is None or equity_yield is None or cash_yield is None:
        return None
    k = float(k)
    return k * float(equity_yield) + (1.0 - k) * float(cash_yield)


def yield_at(capital, ceiling, k_now, equity_yield, cash_yield):
    k = k_used_at(capital, ceiling, k_now)
    if k is None:
        return None
    return mix_yield(k, equity_yield, cash_yield)


def capital_for_target(target, ceiling, k_now, equity_yield, cash_yield):
    """Largest wallet that still earns `target`.

    Returns (status, capital_cny).  status in:
      ANY_CAPITAL          target <= cash rate: every wallet earns at least the cash rate
      NO_FINITE_CAPITAL    target > the yield at weight k_now (even 1 yuan cannot reach it)
      TARGET_ABOVE_EQUITY  target > equity yield -- unreachable for any k <= k_now
      FINITE               capital_cny is the answer (may exceed the ceiling)
    """
    if target is None or k_now is None or equity_yield is None or cash_yield is None:
        return "NO_INPUT", None
    eq = float(equity_yield)
    cy = float(cash_yield)
    if abs(eq - cy) < 1e-15:
        return ("ANY_CAPITAL" if target <= cy else "NO_FINITE_CAPITAL"), None
    if target > eq and eq >= cy:
        return "TARGET_ABOVE_EQUITY", None
    if target <= cy and eq >= cy:
        return "ANY_CAPITAL", None
    k_req = (float(target) - cy) / (eq - cy)
    if k_req > float(k_now) + 1e-15:
        return "NO_FINITE_CAPITAL", None
    if k_req <= 1e-15:
        return "ANY_CAPITAL", None
    return "FINITE", float(ceiling) * float(k_now) / k_req


def marginal_yield(capital, ceiling, k_now, equity_yield, cash_yield):
    """What the NEXT yuan earns (not the average).  Zero-stock zone = cash rate."""
    if capital is None or not ceiling or k_now is None:
        return None
    if float(capital) > float(ceiling) + CEILING_EPS:
        return float(cash_yield)
    return mix_yield(k_now, equity_yield, cash_yield)


# ---------------------------------------------------------------- inputs
def _sha16(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def load_cap(path=CAP_FACE):
    if not os.path.exists(path):
        return None, "MISSING_CAPITAL_FACE"
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return None, "UNREADABLE_CAPITAL_FACE"
    sc = d.get("strict_ceiling_cny")
    book = d.get("book") or {}
    k = book.get("k_now")
    if not sc or k is None or float(k) <= 0:
        return None, "CAPITAL_FACE_HAS_NO_CEILING_OR_WEIGHT"
    return d, None


def load_equity(path=EQ_FACE):
    if not os.path.exists(path):
        return None, "MISSING_EQUITY_FACE"
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return None, "UNREADABLE_EQUITY_FACE"
    run = None
    for r in (d.get("runs") or []):
        if r.get("label") == "equity_only":
            run = r
            break
    if run is None:
        return None, "EQUITY_ARM_NOT_PUBLISHED"
    cal = run.get("caliber") or {}
    lag1 = cal.get("entry_lag1_cagr")
    lag0 = run.get("cagr")
    if lag1 is None and lag0 is None:
        return None, "EQUITY_ARM_HAS_NO_CAGR"
    return {"cagr_lag1": lag1, "cagr_lag0": lag0,
            "turnover": run.get("turnover"), "maxdd": run.get("maxdd"),
            "evidence_cutoff": d.get("evidence_cutoff"),
            "label": run.get("label")}, None


def load_cash(path=CASH_PANEL):
    if not os.path.exists(path):
        return None, "MISSING_CASH_PANEL"
    last = None
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.lower().startswith("date"):
                    continue
                last = line
    except Exception:
        return None, "UNREADABLE_CASH_PANEL"
    if not last:
        return None, "CASH_PANEL_EMPTY"
    parts = last.split(",")
    if len(parts) < 5:
        return None, "CASH_PANEL_SHAPE"
    try:
        close_pct = float(parts[4])
    except Exception:
        return None, "CASH_PANEL_SHAPE"
    # the exchange quotes the repo rate as an annualised percent; sanity-band it so a
    # panel that suddenly carries a fraction (0.01425) or a decimal price (100.0) is loud
    if not (0.0 < close_pct < 30.0):
        return None, "CASH_RATE_OUT_OF_BAND"
    return {"date": parts[0], "close_pct": close_pct,
            "close_frac": cash_yield_pct_to_frac(close_pct),
            "source": os.path.relpath(CASH_PANEL, ROOT).replace("\\", "/")}, None


# ---------------------------------------------------------------- build
def build(cap=None, eq=None, cash=None):
    """Assemble the face from the three inputs.  Returns (out, reason)."""
    if cap is None or eq is None or cash is None:
        return None, "NO_INPUT"

    ceiling = float(cap["strict_ceiling_cny"])
    k_now = float((cap.get("book") or {})["k_now"])
    eq_y = eq.get("cagr_lag1")
    eq_y = float(eq_y if eq_y is not None else eq.get("cagr_lag0"))
    cash_y = float(cash["close_frac"])

    ladder = []
    rungs = sorted(set([round(x, 2) for x in LADDER] + [round(ceiling, 2)]))
    for x in rungs:
        k = k_used_at(x, ceiling, k_now)
        y = mix_yield(k, eq_y, cash_y)
        ladder.append({
            "capital_cny": float(x),
            "k_used": round(k, 9),
            "cash_share": round(1.0 - k, 9),
            "equity_contribution": round(k * eq_y, 9),
            "cash_contribution": round((1.0 - k) * cash_y, 9),
            "total_yield": round(y, 9),
            "marginal_yield_on_next_yuan": round(marginal_yield(x, ceiling, k_now, eq_y, cash_y), 9),
            "stock_bought_cny": round(x * k, 2),
            "stance": ("FLAT_AT_BOOK_WEIGHT" if x <= ceiling + CEILING_EPS
                       else "EVERY_EXTRA_YUAN_IS_CASH"),
        })

    targets = []
    for t in TARGETS:
        status, x = capital_for_target(t, ceiling, k_now, eq_y, cash_y)
        row = {"target_yield": t, "status": status, "max_capital_cny": None,
               "back_substituted_yield": None}
        if status == "FINITE" and x is not None:
            y = yield_at(x, ceiling, k_now, eq_y, cash_y)
            row["max_capital_cny"] = round(x, 2)
            row["back_substituted_yield"] = round(y, 12)
            row["above_ceiling"] = bool(x > ceiling + CEILING_EPS)
        targets.append(row)

    signed = (cap.get("book") or {}).get("signed_nav_cny")
    # r2832: this face does not own a book -- it re-prices the book its capital face
    # declares, so it must carry that book's *identity* (n_hold and the ceiling's own two
    # caliber numbers).  Without them the witness groups this face by its metadata key set
    # and every capacity number it repeats reads as a SOLE print: a phantom row claiming
    # "only one face says 13,881,650" while six faces say it on the same bar.
    cap_book = cap.get("book") or {}
    book_out = {"signed_nav_cny": signed, "k_now": k_now,
                "equity_yield": round(eq_y, 9), "equity_yield_lag0": eq.get("cagr_lag0"),
                "equity_turnover": eq.get("turnover"), "equity_maxdd": eq.get("maxdd"),
                "cash_yield": round(cash_y, 9), "cash_panel_date": cash["date"],
                "cash_panel_close_pct": cash["close_pct"]}
    if cap_book.get("n_hold") is not None:
        book_out["n_hold"] = cap_book["n_hold"]
    cal_out = {
        "identity": "yield(X) = k_used(X)*equity_yield + (1-k_used(X))*cash_yield",
        "k_used": "min(k_now, ceiling*k_now/X) -- r2697 ladder in closed form",
        "equity_yield": "equity_only arm, entry_lag1_cagr (decide at close t, own from open t+1)",
        "cash_yield": "GC001 last close on the panel, annualised percent / 100",
        "frozen_weights": ("today's book weights held forever; NOT the book's own long-run "
                           "CAGR, which rebalances between asset classes"),
        "not_modelled": ["cash drag on rebalancing", "repo lot floor (100k SH / 1k SZ)",
                         "slippage", "tax"],
    }
    cap_cal = cap.get("caliber") or {}
    for _ck in ("tail_sessions", "pct"):
        if cap_cal.get(_ck) is not None:
            cal_out[_ck] = cap_cal[_ck]
    out = {
        "schema": "etf_book_capital_yield/1",
        "artifact": "etf_book_capital_yield",
        "script": "scripts/etf_book_capital_yield.py",
        "face": "results/etf_book_capital_yield.json",
        "page": "research/ETF_BOOK_CAPITAL_YIELD.md",
        "evidence_cutoff": cap.get("evidence_cutoff"),
        "book": book_out,
        "capacity": {"strict_ceiling_cny": ceiling,
                     "binding_symbol": cap.get("strict_ceiling_binding"),
                     "binding_day": cap.get("strict_ceiling_day"),
                     "invested_notional_cap_cny": cap.get("invested_notional_cap_cny")},
        "book_yield_at_k_now": round(mix_yield(k_now, eq_y, cash_y), 9),
        "signed_capital_yield": (round(yield_at(float(signed), ceiling, k_now, eq_y, cash_y), 9)
                                 if signed else None),
        "ladder": ladder,
        "targets": targets,
        "verdict": None,
        "sentence": None,
        "caliber": cal_out,
        "inputs": {
            "capital_face": {"path": os.path.relpath(CAP_FACE, ROOT).replace("\\", "/"),
                             "sha16": _sha16(CAP_FACE) if os.path.exists(CAP_FACE) else None},
            "equity_face": {"path": os.path.relpath(EQ_FACE, ROOT).replace("\\", "/"),
                            "sha16": _sha16(EQ_FACE) if os.path.exists(EQ_FACE) else None},
            "cash_panel": {"path": os.path.relpath(CASH_PANEL, ROOT).replace("\\", "/"),
                           "sha16": _sha16(CASH_PANEL) if os.path.exists(CASH_PANEL) else None},
        },
        "unverified": [
            "the 120-session window is not the full history; a thinner session outside it is unpriced",
            "ADV is daily turnover, not book depth; opening-auction availability is not modelled",
            "the equity yield is the arm's own full-window CAGR, not a forecast",
            "cash is priced at one GC001 close, not at its forward curve",
            "the frozen-weight identity assumes the ticket's five names stay the book",
        ],
    }

    # verdict: the shape of the curve is the deliverable
    if eq_y > cash_y:
        out["verdict"] = "YIELD_FLAT_TO_CEILING_THEN_DECAYS_TO_CASH"
    elif eq_y < cash_y:
        out["verdict"] = "CASH_OUTYIELDS_EQUITY_YIELD_RISES_WITH_CAPITAL"
    else:
        out["verdict"] = "EQUITY_EQUALS_CASH_YIELD_IS_FLAT"
    out["sentence"] = (
        "上限 %s 元以内，这本书按 %s 的仓位每年赚 %s；过了上限，每一元只赚 %s 的现金利率——"
        "签 1 亿时年化被稀释到 %s"
        % (f"{ceiling:,.0f}", _fmt_pct(k_now, 3), _fmt_pct(out["book_yield_at_k_now"], 3),
           _fmt_pct(cash_y, 3), _fmt_pct(ladder[-1]["total_yield"], 3)))
    return out, None


# ---------------------------------------------------------------- cross-check
def cross_check(out, cap=None, eq=None, cash=None):
    """The face must reproduce its inputs, not approximate them."""
    if out is None:
        return "NO_FACE", {}
    if cap is None:
        cap, _ = load_cap()
    if eq is None:
        eq, _ = load_equity()
    if cash is None:
        cash, _ = load_cash()
    if cap is None or eq is None or cash is None:
        return "INPUT_MISSING", {}

    # r2813 (r1934/r2605): judge the bar before the numbers. When the ceiling's panel
    # advances one bar the ladder is expected to move with it; printing INPUT_DRIFT
    # (CHECK FAILED) here hid the staleness from the chain's repair rule, which only
    # pays a rebuild when the probe says STALE -- so this leg stayed red across rounds
    # while its own 0.1s rebuild would have healed it.
    if cap.get("evidence_cutoff") != out.get("evidence_cutoff"):
        return "CUTOFF_DIFFERS", {"face": out.get("evidence_cutoff"),
                                  "input": cap.get("evidence_cutoff")}

    ceiling = float(cap["strict_ceiling_cny"])
    k_now = float((cap.get("book") or {})["k_now"])
    if abs(ceiling - float(out["capacity"]["strict_ceiling_cny"])) > DRIFT_ABS_CNY:
        return "INPUT_DRIFT", {"field": "strict_ceiling_cny",
                               "published": out["capacity"]["strict_ceiling_cny"],
                               "recomputed": ceiling}
    if abs(k_now - float(out["book"]["k_now"])) > DRIFT_ABS_RATE:
        return "INPUT_DRIFT", {"field": "k_now",
                               "published": out["book"]["k_now"], "recomputed": k_now}
    eq_y = eq.get("cagr_lag1")
    eq_y = float(eq_y if eq_y is not None else eq.get("cagr_lag0"))
    if abs(eq_y - float(out["book"]["equity_yield"])) > DRIFT_ABS_RATE:
        return "INPUT_DRIFT", {"field": "equity_yield",
                               "published": out["book"]["equity_yield"],
                               "recomputed": eq_y}
    if abs(float(cash["close_frac"]) - float(out["book"]["cash_yield"])) > DRIFT_ABS_RATE:
        return "INPUT_DRIFT", {"field": "cash_yield",
                               "published": out["book"]["cash_yield"],
                               "recomputed": float(cash["close_frac"])}

    # every rung must re-derive from the identity, not from the published table
    cash_y = float(cash["close_frac"])
    for r in out["ladder"]:
        k = k_used_at(r["capital_cny"], ceiling, k_now)
        y = mix_yield(k, eq_y, cash_y)
        if abs(y - r["total_yield"]) > 1e-8:
            return "LADDER_DRIFT", {"capital": r["capital_cny"],
                                    "published": r["total_yield"], "recomputed": y}
    # every finite target must back-substitute to itself
    for t in out["targets"]:
        if t["status"] == "FINITE" and t["max_capital_cny"]:
            y = yield_at(t["max_capital_cny"], ceiling, k_now, eq_y, cash_y)
            if abs(y - t["target_yield"]) > 1e-6:
                return "TARGET_DRIFT", {"target": t["target_yield"],
                                        "back_substituted": y}
    return "MATCH", {"ceiling": ceiling, "k_now": k_now,
                     "equity_yield": eq_y, "cash_yield": cash_y}


# ---------------------------------------------------------------- page
def _fmt_cny(x):
    return f"{x:,.0f}"


def _fmt_pct(x, nd=2):
    return f"{x * 100:.{nd}f}%"


def _fmt_pct_num(x, nd=2):
    """For values already carried as a percent (the repo panel quotes 1.425, not 0.01425)."""
    return f"{float(x):.{nd}f}%"


def zh_page(out):
    L = []
    L.append("# 同样一本书，签多少钱对应多少年化？（资本年化表）")
    L.append("")
    L.append("**一句话**：%s" % out["sentence"])
    L.append("")
    L.append("生成器：`scripts/etf_book_capital_yield.py` · 结果面：`results/etf_book_capital_yield.json`")
    L.append("证据切点：`%s` · 判词：`%s`" % (out["evidence_cutoff"], out["verdict"]))
    L.append("")
    L.append("## 为什么有这个面")
    L.append("")
    L.append("容量链（r2694–r2697）一路回答的都是「这张单装不装得下」：今天的票面、120 个交易日里最薄的一天、"
             "以及资本放大时仓位 k 要降到多少。上一轮把「降 k」的**比例**印出来了，却明确留了一句没算："
             "「降 k 等于加现金，本面不算这笔现金的机会成本」。")
    L.append("")
    L.append("出钱的人真正要问的是另一句：**我签 X 元，这本书一年赚多少？** 本面只做一次加权恒等式：")
    L.append("")
    L.append("```")
    L.append("k_used(X) = min(k_now, 上限 × k_now / X)")
    L.append("年化(X)   = k_used × 股票年化 + (1 − k_used) × 现金年化")
    L.append("```")
    L.append("")
    L.append("三个输入全部读自已发布面，不重算任何收益：上限与 k_now 来自 `results/etf_book_capital_confirmation.json`；"
             "股票年化取 `results/etf_equity_alpha.json` 权益臂的 `entry_lag1_cagr`（收盘决策、次日开盘成交）；"
             "现金年化取 `data/repo_daily/GC001.csv` 最后一根收盘（交易所报年化百分数，除以 100 只做一次）。")
    L.append("")
    L.append("## 一张表：签多少钱，一年赚多少")
    L.append("")
    L.append("| 资本 | 仓位 k | 买进股票 | 现金占比 | 股票贡献 | 现金贡献 | **合计年化** | 下一元的年化 |")
    L.append("|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in out["ladder"]:
        L.append("| %s | %.3f%% | %s | %.2f%% | %s | %s | **%s** | %s |" % (
            _fmt_cny(r["capital_cny"]), r["k_used"] * 100,
            _fmt_cny(r["stock_bought_cny"]), r["cash_share"] * 100,
            _fmt_pct(r["equity_contribution"]), _fmt_pct(r["cash_contribution"]),
            _fmt_pct(r["total_yield"], 3), _fmt_pct(r["marginal_yield_on_next_yuan"], 3)))
    L.append("")
    L.append("## 三句话")
    L.append("")
    L.append("1. **上限以下，签多签少年化一样。** 资本 %s 元以内，仓位都是 %s，年化都是 %s——"
             "多签的钱只是多买股票，不改变收益率。" % (
                 _fmt_cny(out["capacity"]["strict_ceiling_cny"]), _fmt_pct(out["book"]["k_now"], 3),
                 _fmt_pct(out["book_yield_at_k_now"])))
    L.append("2. **上限以上，每一元只赚现金利率 %s。** 年化被稀释：%s 元 → %s，%s 元 → %s。" % (
        _fmt_pct(out["book"]["cash_yield"], 3),
        _fmt_cny(20_000_000), _fmt_pct(next(r["total_yield"] for r in out["ladder"] if r["capital_cny"] == 20_000_000)),
        _fmt_cny(100_000_000), _fmt_pct(out["ladder"][-1]["total_yield"])))
    L.append("3. **约束名是 %s（最薄日 %s）。** 决定这条上限的不是收益率，是那一天它的成交额。" % (
        out["capacity"]["binding_symbol"], out["capacity"]["binding_day"]))
    L.append("")
    L.append("## 反过来问：要保住 T% 年化，最多签多少？")
    L.append("")
    L.append("| 目标年化 | 最大资本 | 是否超过容量上限 | 回代年化 |")
    L.append("|---:|---:|:---:|---:|")
    for t in out["targets"]:
        if t["status"] == "FINITE":
            L.append("| %s | %s | %s | %s |" % (
                _fmt_pct(t["target_yield"]), _fmt_cny(t["max_capital_cny"]),
                "是" if t.get("above_ceiling") else "否", _fmt_pct(t["back_substituted_yield"], 6)))
        else:
            L.append("| %s | %s | — | — |" % (_fmt_pct(t["target_yield"]), t["status"]))
    L.append("")
    L.append("## 口径与不做的部分")
    L.append("")
    L.append("- 这是**今天的权重被冻结**后的年化，不是这本书自己的长期年化（长期年化见 `etf_equity_alpha` 的 all_classes 臂 8.56%，它会在资产类别之间调仓）。")
    L.append("- 股票年化取 `entry_lag1_cagr`=%s（比同一臂的 lag0 %s 低，因为钱要晚一天到）。" % (
        _fmt_pct(out["book"]["equity_yield"], 4), _fmt_pct(out["book"]["equity_yield_lag0"], 2)))
    L.append("- 现金按 %s 的 GC001 收盘 %s（年化）；没算逆回购手续费与沪 10 万/深 1000 元的整手门槛。" % (
        out["book"]["cash_panel_date"], _fmt_pct_num(out["book"]["cash_panel_close_pct"], 3)))
    L.append("- 没算：调仓时的现金拖累、滑点、税。")
    L.append("- 如实未验证：120 个交易日是窗口不是全史；ADV 是日成交额不是盘口深度；股票年化是历史不是预测。")
    L.append("")
    L.append("## 怎么用")
    L.append("")
    L.append("```")
    L.append("python scripts/etf_book_capital_yield.py selftest")
    L.append("python scripts/etf_book_capital_yield.py run")
    L.append("python scripts/etf_book_capital_yield.py check")
    L.append("```")
    L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------- run / check
def run():
    cap, r1 = load_cap()
    eq, r2 = load_equity()
    cash, r3 = load_cash()
    if cap is None or eq is None or cash is None:
        print("NO_FACE: %s" % (r1 or r2 or r3), flush=True)
        return 2
    out, reason = build(cap, eq, cash)
    if out is None:
        print("NO_FACE: %s" % reason, flush=True)
        return 2
    st, detail = cross_check(out, cap, eq, cash)
    out["cross_check"] = {"status": st, "detail": detail}
    if st != "MATCH":
        print("CROSS_CHECK FAILED: %s %s" % (st, json.dumps(detail, ensure_ascii=False)), flush=True)
        return 2
    out["generated"] = _now_iso()
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    page = zh_page(out)
    os.makedirs(os.path.dirname(PAGE), exist_ok=True)
    with open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    print("OK yield ladder written: %s rungs, verdict=%s" % (len(out["ladder"]), out["verdict"]), flush=True)
    print("   book yield at k_now: %.4f%%  |  ceiling %.0f  |  100M -> %.4f%%"
          % (out["book_yield_at_k_now"] * 100, out["capacity"]["strict_ceiling_cny"],
             out["ladder"][-1]["total_yield"] * 100), flush=True)
    return 0


def _now_iso():
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def check():
    if not os.path.exists(RESULT):
        print("CHECK FAILED: face missing", flush=True)
        return 1
    try:
        out = json.load(open(RESULT, encoding="utf-8"))
    except Exception:
        print("CHECK FAILED: face unreadable", flush=True)
        return 1
    cap, _ = load_cap()
    eq, _ = load_equity()
    cash, _ = load_cash()
    # r2813 (r2766 family): fingerprints BEFORE the arithmetic. A face whose inputs were
    # rebuilt by another round is stale, not wrong -- and the chain pays the rebuild only
    # when the probe says STALE (run_leg greps for the word), so judging the numbers first
    # kept this leg red across rounds while its own 0.1s rebuild would have healed it.
    stale = []
    for key, path in (("capital_face", CAP_FACE), ("equity_face", EQ_FACE), ("cash_panel", CASH_PANEL)):
        rec = (out.get("inputs") or {}).get(key) or {}
        if os.path.exists(path) and rec.get("sha16") != _sha16(path):
            stale.append(key)
    if stale:
        print("CHECK STALE: inputs moved -> %s" % ",".join(stale), flush=True)
        return 1
    st, detail = cross_check(out, cap, eq, cash)
    if st != "MATCH":
        print("CHECK FAILED: %s %s" % (st, json.dumps(detail, ensure_ascii=False)), flush=True)
        return 1
    print("CHECK OK (MATCH)  verdict=%s  rungs=%d" % (out.get("verdict"), len(out.get("ladder") or [])), flush=True)
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok = fail = 0

    def leg(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL %s" % name, flush=True)

    # L1 the percent/frac boundary is crossed exactly once
    leg("L1 pct->frac", abs(cash_yield_pct_to_frac(1.425) - 0.01425) < 1e-15)
    leg("L1 pct->frac 3.5", abs(cash_yield_pct_to_frac(3.5) - 0.035) < 1e-15)

    sc, k = 10_000_000.0, 0.40
    eq_y, cash_y = 0.1233, 0.01425

    # L2 below and at the ceiling the weight is k_now, untouched
    leg("L2 below", abs(k_used_at(1_000_000.0, sc, k) - k) < 1e-15)
    leg("L2 at ceiling", abs(k_used_at(sc, sc, k) - k) < 1e-15)
    leg("L2 just above", k_used_at(sc + 1.0, sc, k) < k)

    # L3 above the ceiling k scales as ceiling*k/X
    x = 20_000_000.0
    leg("L3 above", abs(k_used_at(x, sc, k) - sc * k / x) < 1e-15)
    leg("L3 stock fixed", abs(x * k_used_at(x, sc, k) - sc * k) < 1e-6)

    # L4 the identity is the identity
    leg("L4 mix", abs(mix_yield(k, eq_y, cash_y) - (k * eq_y + (1 - k) * cash_y)) < 1e-15)
    leg("L4 k=1", abs(mix_yield(1.0, eq_y, cash_y) - eq_y) < 1e-15)
    leg("L4 k=0", abs(mix_yield(0.0, eq_y, cash_y) - cash_y) < 1e-15)

    # L5 flat below the ceiling
    y1 = yield_at(1_000_000.0, sc, k, eq_y, cash_y)
    y2 = yield_at(sc, sc, k, eq_y, cash_y)
    leg("L5 flat below", abs(y1 - y2) < 1e-15)

    # L6 decays above the ceiling, monotonically, toward cash
    ys = [yield_at(xx, sc, k, eq_y, cash_y) for xx in (sc, 20e6, 50e6, 100e6, 1e10)]
    leg("L6 monotone", all(ys[i] >= ys[i + 1] - 1e-15 for i in range(len(ys) - 1)))
    # at 1e10 the weight left is 4e-4, so the gap to cash is 4e-4*(eq-cash) ~ 4.4e-5
    leg("L6 tends to cash", abs(ys[-1] - cash_y) < 1e-4)
    leg("L6 marginal=cash above", abs(marginal_yield(50e6, sc, k, eq_y, cash_y) - cash_y) < 1e-15)

    # L7 inverse solves back to itself
    for t in (0.10, 0.06, 0.03):
        st, x = capital_for_target(t, sc, k, eq_y, cash_y)
        if st == "FINITE":
            leg("L7 target %.2f" % t, abs(yield_at(x, sc, k, eq_y, cash_y) - t) < 1e-9)
        else:
            leg("L7 target %.2f status" % t, st in ("ANY_CAPITAL", "NO_FINITE_CAPITAL"))

    # L8 target at/below cash = any wallet; above book yield = no wallet
    leg("L8 at cash", capital_for_target(cash_y, sc, k, eq_y, cash_y)[0] == "ANY_CAPITAL")
    leg("L8 above book", capital_for_target(eq_y + 0.01, sc, k, eq_y, cash_y)[0] in
        ("TARGET_ABOVE_EQUITY", "NO_FINITE_CAPITAL"))

    # L9 when cash out-earns equity the curve rises and the verdict says so
    out2, _ = build({"strict_ceiling_cny": sc, "book": {"k_now": k, "signed_nav_cny": 1e6},
                     "evidence_cutoff": "d1", "strict_ceiling_binding": "A",
                     "strict_ceiling_day": "d0", "invested_notional_cap_cny": sc * k},
                    {"cagr_lag1": 0.005, "cagr_lag0": 0.005, "turnover": 1.0, "maxdd": -0.1},
                    {"date": "d1", "close_pct": 1.425, "close_frac": 0.01425})
    leg("L9 cash>eq verdict", out2["verdict"] == "CASH_OUTYIELDS_EQUITY_YIELD_RISES_WITH_CAPITAL")
    ys2 = [r["total_yield"] for r in out2["ladder"]]
    leg("L9 cash>eq rising", ys2[-1] > ys2[0])

    # L10 an identity table is not a promise: k is capped at k_now even for tiny wallets
    leg("L10 tiny wallet", abs(k_used_at(1.0, sc, k) - k) < 1e-15)

    # L11 build refuses without inputs
    leg("L11 no input", build(None, None, None)[0] is None)

    # L12 page carries the verdict and the two anchor numbers
    out3, _ = build({"strict_ceiling_cny": sc, "book": {"k_now": k, "signed_nav_cny": 1e6},
                     "evidence_cutoff": "d1", "strict_ceiling_binding": "A",
                     "strict_ceiling_day": "d0", "invested_notional_cap_cny": sc * k},
                    {"cagr_lag1": eq_y, "cagr_lag0": eq_y, "turnover": 1.4, "maxdd": -0.27},
                    {"date": "d1", "close_pct": 1.425, "close_frac": 0.01425})
    page = zh_page(out3)
    leg("L12 page verdict", out3["verdict"] in page)
    leg("L12 page ceiling", _fmt_cny(sc) in page)
    leg("L12 page cash rate", "1.425%" in page)
    # the page must cross the percent boundary once, like the arithmetic does: k=0.40
    # prints 40.000%, never the double-multiplied 4000.000%; the same for the repo quote
    leg("L12 k printed once", "40.000%" in page and "4000.000%" not in page)
    leg("L12 cash printed once", "142.500%" not in page)
    leg("L12 page is Chinese", "below CNY" not in page and out3["sentence"] in page)

    # L13 drift in any input is loud, not silently absorbed
    cap = {"strict_ceiling_cny": sc, "book": {"k_now": k, "signed_nav_cny": 1e6},
           "evidence_cutoff": "d1", "strict_ceiling_binding": "A",
           "strict_ceiling_day": "d0", "invested_notional_cap_cny": sc * k}
    eq = {"cagr_lag1": eq_y, "cagr_lag0": eq_y, "turnover": 1.4, "maxdd": -0.27}
    csh = {"date": "d1", "close_pct": 1.425, "close_frac": 0.01425}
    o, _ = build(cap, eq, csh)
    st, _ = cross_check(o, cap, eq, csh)
    leg("L13 MATCH", st == "MATCH")
    cap2 = json.loads(json.dumps(cap))
    cap2["strict_ceiling_cny"] = sc + 5.0
    leg("L13 ceiling drift", cross_check(o, cap2, eq, csh)[0] == "INPUT_DRIFT")
    eq2 = json.loads(json.dumps(eq))
    eq2["cagr_lag1"] = eq_y + 0.001
    leg("L13 equity drift", cross_check(o, cap, eq2, csh)[0] == "INPUT_DRIFT")
    csh2 = json.loads(json.dumps(csh))
    csh2["close_frac"] = 0.02
    leg("L13 cash drift", cross_check(o, cap, eq, csh2)[0] == "INPUT_DRIFT")
    cap3 = json.loads(json.dumps(cap))
    cap3["evidence_cutoff"] = "d2"
    leg("L13 stale bar", cross_check(o, cap3, eq, csh)[0] == "CUTOFF_DIFFERS")
    # r2813: a face that is BOTH on another bar and numerically different must read
    # CUTOFF_DIFFERS. Judging the numbers first is what printed INPUT_DRIFT (CHECK FAILED)
    # and kept the chain's repair rule from ever paying the rebuild.
    cap4 = json.loads(json.dumps(cap))
    cap4["evidence_cutoff"] = "d2"
    cap4["strict_ceiling_cny"] = sc + 5.0
    leg("L13 stale bar wins over drift", cross_check(o, cap4, eq, csh)[0] == "CUTOFF_DIFFERS")
    # and the equity reader must carry the session the face was cut at, or the consumer
    # cannot tell a moved bar from a moved number (r2605).  Pinned on a synth face so the
    # leg does not depend on whether the live producer has stamped yet.
    import tempfile
    _td = tempfile.mkdtemp()
    try:
        _p = os.path.join(_td, "eq.json")
        with open(_p, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"evidence_cutoff": "2026-12-11",
                       "runs": [{"label": "equity_only", "cagr": 0.12,
                                 "caliber": {"entry_lag1_cagr": 0.11}}]}, fh)
        _got, _ = load_equity(_p)
        leg("L13 equity reader carries its bar", (_got or {}).get("evidence_cutoff") == "2026-12-11")
    finally:
        try:
            os.remove(os.path.join(_td, "eq.json"))
            os.rmdir(_td)
        except Exception:
            pass

    # L14 a ladder rung that does not re-derive is caught
    o2 = json.loads(json.dumps(o))
    o2["ladder"][2]["total_yield"] = 0.99
    leg("L14 ladder drift", cross_check(o2, cap, eq, csh)[0] == "LADDER_DRIFT")

    # L15 out-of-band cash quote is refused, not divided
    import tempfile
    tmpd = tempfile.mkdtemp()
    try:
        p = os.path.join(tmpd, "gc.csv")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume\n2026-12-09,1.5,1.5,1.24,140.0,1\n")
        leg("L15 band", load_cash(p)[0] is None)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume\n2026-12-09,1.5,1.5,1.24,1.425,1\n")
        got, why = load_cash(p)
        leg("L15 read", got and abs(got["close_frac"] - 0.01425) < 1e-15)
    finally:
        try:
            os.remove(os.path.join(tmpd, "gc.csv"))
            os.rmdir(tmpd)
        except Exception:
            pass

    # L16 (r2832) the face carries the identity of the book it prices -- and never a
    # placeholder.  "n_hold": None would be worse than silence: the witness would group
    # this face with every other face that also wrote None.
    cap_i = json.loads(json.dumps(cap))
    cap_i["book"]["n_hold"] = 5
    cap_i["caliber"] = {"tail_sessions": 120, "pct": 0.05, "lot_shares": 100}
    o_i, _ = build(cap_i, eq, csh)
    leg("L16 inherits n_hold", o_i["book"].get("n_hold") == 5)
    leg("L16 inherits tail", o_i["caliber"].get("tail_sessions") == 120)
    leg("L16 inherits pct", abs(o_i["caliber"].get("pct") - 0.05) < 1e-15)
    leg("L16 no book placeholder", "n_hold" not in o["book"])
    leg("L16 no caliber placeholder", "tail_sessions" not in o["caliber"])
    leg("L16 identity moves no number", o_i["capacity"] == o["capacity"])

    print("selftest %d/%d PASS" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check", "selftest"])
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
