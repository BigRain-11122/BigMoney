#!/usr/bin/env python
"""ETF book grid floor: is the production book's constant per-side cost above or below
each name's own quotation grid?

Why: `etf_nobond_vt` (production candidate `nobond_vt08`, 8% vol target) prices every trade
at one constant 10 bp/side. An ETF quotes in 0.001 CNY steps -- 20 bp of a 0.5 CNY fund, 3.3
bp of a 3 CNY fund -- so the constant charges a cheap fund and a dear one as if they traded
in the same market. r2460/r2461 closed the top-200 Thursday cell with the rule "one step <=
X bp"; this face puts the same ruler on the book we intend to trade.

Method: the production engine `etf_robust_pf.open_to_open_equity` is run three times on one
identical path (bond-free universe, R20, top-5, vol target 8%): zero cost, the constant, and
a per-name charge `|dw_p| * (tick_bp_p / 2 + 1 bp)`. The engine's new `cost_fn` hook is what
lets one book-wide rate become a sum over names; the scalar path is pinned bit-identical by
a selftest leg that drives the real engine on a synthetic panel.

Causality: a name's grid is read from its own last 250 closes up to (and including) the
decision bar. A name whose grid cannot be read is charged the constant and COUNTED, never
dropped and never zeroed.

Usage:
  python scripts/etf_book_grid_floor.py run        # rebuild results/etf_book_grid_floor.json
  python scripts/etf_book_grid_floor.py check      # exit 0 ok / 3 drift (STALE) / 4 real mismatch
  python scripts/etf_book_grid_floor.py selftest
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_composite_pf as E                     # noqa: E402  (panel + score, the parent)
import etf_robust_pf as R                        # noqa: E402  (production engine, open-to-open)
import etf_top200_tick_floor as _floor            # noqa: E402  (tick_of / tick_bp_of, one impl)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_grid_floor.json")
PAGE = os.path.join(ROOT, "research", "ETF-BOOK-GRID-FLOOR.md")
PREREG = os.path.join(ROOT, "research", "PREREG-20261204-ETF-BOOK-GRID-FLOOR.md")
DAILY = os.path.join(ROOT, "data", "daily")

IMPACT_BP_SIDE = 1.0
ASSUMED_SIDE_BP = 10.0            # the production arm's own constant (etf_nobond_vt: 0.0010/side)
WANT_CLASSES = ("equity", "commodity", "convertible")
N_HOLD = 5
REBAL = 20
VOL_TARGET = 0.08
START = "2020-01-01"
TICK_WINDOW = 250
MIN_NAMES = 30
MIN_REBAL = 8
MIN_PRICED_SHARE = 0.50
MIN_CAGR_KEEP = 0.02

PAGE_BEGIN = "<!-- GRID-FLOOR:begin -->"
PAGE_END = "<!-- GRID-FLOOR:end -->"


# ------------------------------------------------------------------ per-name grid
def side_bp_of(close_col, asof_i, price):
    """One side of one trade in bp: half a quotation step plus one impact charge.

    `close_col` is the name's own close series and `asof_i` its index at the decision bar,
    so the window is [asof_i-249 .. asof_i] and nothing after it is touched.
    """
    lo = max(0, asof_i - TICK_WINDOW + 1)
    window = [c for c in close_col[lo:asof_i + 1] if c is not None and c > 0]
    tick = _floor.tick_of(window)
    tb = _floor.tick_bp_of(tick, price)
    if tb is None:
        return None, None
    return tb / 2.0 + IMPACT_BP_SIDE, tick


def charge(prev, new, lookup, record=None, unpriced=None):
    """Total cost fraction of one fill: sum over traded names of |dw| x its own side bp.

    Not expressible as a rate x turnover -- that is the whole point of the face. A name whose
    grid reads None is charged the constant and appended to `unpriced`, never skipped.
    """
    total = 0.0
    for k in sorted(set(prev) | set(new)):
        dw = abs(new.get(k, 0.0) - prev.get(k, 0.0))
        if dw <= 0.0:
            continue
        sb, tick, price = lookup(k)
        if sb is None:
            sb = ASSUMED_SIDE_BP
            if unpriced is not None:
                unpriced.append({"symbol": k, "dw": round(dw, 6)})
        total += dw * sb / 1e4
        if record is not None:
            record.append({"symbol": k, "dw": round(dw, 6), "side_bp": round(sb, 4),
                           "tick": tick, "price": round(price, 4) if price else None})
    return total


# ------------------------------------------------------------------ verdict
def verdict_of(agg):
    """Frozen in prereg §4; no threshold moves after the read."""
    if (agg["n_priced_names"] < MIN_NAMES or agg["n_rebal"] < MIN_REBAL
            or agg["priced_notional_share"] < MIN_PRICED_SHARE):
        return "INDETERMINATE_GRID_FLOOR"
    if agg["cost_floor_pp"] <= agg["cost_assumed_pp"]:
        return "ASSUMED_SIDE_COST_COVERS_GRID"
    if agg["cagr_floor_pct"] is not None and agg["cagr_floor_pct"] >= MIN_CAGR_KEEP * 100.0:
        return "EDGE_SURVIVES_BUT_OVERSTATED"
    return "CLOSE_LINE_GRID_EATS_EDGE"


def _note(verdict, agg):
    head = ("traded notional costs %.2f bp/side at the constant (the production assumption) and "
            "%.2f bp/side at the measured grid -> %.2f vs %.2f pp/yr of cost, a %+.2f pp/yr gap"
            % (agg["cost_assumed_bp"], agg["cost_floor_bp"], agg["cost_assumed_pp"],
               agg["cost_floor_pp"], agg["cost_gap_pp"]))
    if verdict == "INDETERMINATE_GRID_FLOOR":
        return ("INDETERMINATE_GRID_FLOOR: %d priced names, %d rebalances, %.1f%% of traded "
                "notional priced -- below the prereg floors, so no cost verdict is taken"
                % (agg["n_priced_names"], agg["n_rebal"], 100.0 * agg["priced_notional_share"]))
    if verdict == "ASSUMED_SIDE_COST_COVERS_GRID":
        return (head + "; the measured floor sits AT OR BELOW the constant, so the published net "
                "edge is not overstated by the spread assumption (the constant is conservative)")
    if verdict == "EDGE_SURVIVES_BUT_OVERSTATED":
        return (head + "; at the measured floor the book still compounds %+.2f%%/yr, but the "
                "published %+.2f%%/yr reading is overstated by %.2f pp/yr"
                % (agg["cagr_floor_pct"], agg["cagr_const_pct"], agg["cagr_gap_pp"]))
    return (head + "; at the measured floor the book compounds %+.2f%%/yr, under the +%.1f%% keep "
            "line -> CLOSE_LINE_GRID_EATS_EDGE: the constant cost is what made this book look "
            "tradable" % (agg["cagr_floor_pct"] or 0.0, MIN_CAGR_KEEP * 100.0))


# ------------------------------------------------------------------ page
def render_block(face):
    a = face["aggregate"]
    rows = ["| 口径 | 每边 bp | 年成本 pp | CAGR % |", "|---|---|---|---|"]
    rows.append("| 零成本（上界） | 0.00 | 0.00 | %+.2f |" % a["cagr_free_pct"])
    rows.append("| 常数假设（生产口径 10 bp） | %.2f | %.2f | %+.2f |"
                % (a["cost_assumed_bp"], a["cost_assumed_pp"], a["cagr_const_pct"]))
    rows.append("| 实测栅格地板（半格 + 1 bp） | %.2f | %.2f | %+.2f |"
                % (a["cost_floor_bp"], a["cost_floor_pp"], a["cagr_floor_pct"]))
    top = sorted(face["per_name"], key=lambda r: -r["traded_notional"])[:10]
    nrows = ["", "| 名字 | 成交名义占比 | 单边地板 bp | 一格 bp | 价格 |", "|---|---|---|---|---|"]
    for r in top:
        nrows.append("| %s | %.1f%% | %.2f | %.2f | %.3f |"
                     % (r["symbol"], 100.0 * r["notional_share"], r["side_bp_mean"],
                        r["tick_bp_mean"] or 0.0, r["price_last"] or 0.0))
    return "\n".join([PAGE_BEGIN,
                      "**判词 `%s`** ｜ cutoff %s ｜ 重平 %d 次 ｜ 已定价名字 %d ｜ 成交名义可定价 %.1f%% ｜ 读不出一格 %d 笔"
                      % (face["verdict"], face["evidence_cutoff"], a["n_rebal"],
                         a["n_priced_names"], 100.0 * a["priced_notional_share"], a["unpriced_trades"]),
                      "", face["verdict_note"], "", *rows, *nrows,
                      "", PAGE_END])


def page_problems(face):
    """Compare the page's frozen block with the face, verbatim (r2428: hand edits go red)."""
    if not os.path.exists(PAGE):
        return ["page missing: %s" % PAGE]
    with open(PAGE, encoding="utf-8") as fh:
        text = fh.read()
    a, b = text.find(PAGE_BEGIN), text.find(PAGE_END)
    if a < 0 or b < 0 or b < a:
        return ["page markers missing"]
    have = text[a:b + len(PAGE_END)]
    want = render_block(face)
    if have.strip() != want.strip():
        got, exp = have.strip().splitlines(), want.strip().splitlines()
        for i, (x, y) in enumerate(zip(got, exp), start=1):
            if x != y:
                return ["page line %d: printed=%r rendered=%r" % (i, x, y)]
        return ["page block length: printed=%d rendered=%d" % (len(got), len(exp))]
    return []


def write_page(face):
    block = render_block(face)
    head = """# ETF 复合书的报价栅格地板（r2462）

生产候选 `nobond_vt08`（去债券宇宙、R20、前 5 等权、8% 波动目标）的全部历史读数都算在**一个常数**
10 bp/边（`etf_nobond_vt` 的 `0.0010`）上。ETF 报价 0.001 元一格：对 0.5 元的票一格 20 bp，
对 3 元的票一格 3.3 bp —— 常数把两者当成同一种东西。

本面在**同一条选股路径**上跑三遍生产引擎（零成本 / 常数 / 逐名实测栅格），
差额就是常数假设的误差。逐名单价 = 半格 + 1 bp 冲击，与父面 `floor_rt_bp = tick + 2×1 bp` 同一约定。
一格宽度只用决策日**之前**的 250 根收盘（严格因果）；读不出一格的名字按常数记账并计数，不剔除。

"""
    tail = """

## 怎么读这张表

- **每边 bp** = 「我这笔成交的单价」：半个报价格 + 1 bp 冲击；常数列是生产口径的假设值。
- **年成本 pp** = 全书成交名义的年化和；CAGR 列才是复利后的结果，两者之差就是复利效应。
- 名字表按成交名义排前 10：**卖得最多的那只票的一格宽度，就是这本书的真实成本**。
- 局限（读前写定）：一格是价差下界，真实成交常吃多格；不测盘口深度与规模冲击；
  栅格用 250 日窗口估计，除权改价未逐名核查；成本只进净值、不回改选股。
"""
    with open(PAGE, "w", encoding="utf-8") as fh:
        fh.write(head + block + tail)


# ------------------------------------------------------------------ build
def build():
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)   # the production arm repairs first
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls.get(c) in WANT_CLASSES]
    close, openp, amt = close[cols], openp[cols], amt[cols]
    score = E.build_score(close, amt, feats)

    idx_of = {d: i for i, d in enumerate(close.index)}
    closes = {c: [float(x) if x == x else None for x in close[c].tolist()] for c in close.columns}
    px = close.ffill()
    cache = {}

    def lookup_for(d):
        def lookup(sym):
            j = idx_of.get(d)
            if j is None or sym not in closes:
                return None, None, None
            price = px.at[d, sym]
            price = float(price) if price == price else None
            if price is None:
                return None, None, None
            key = (sym, j)
            if key not in cache:
                cache[key] = side_bp_of(closes[sym], j, price)
            sb, tick = cache[key]
            return sb, tick, price
        return lookup

    trades, unpriced, fills = [], [], {"n": 0}

    def floor_cost(prev, new, d):
        fills["n"] += 1
        return charge(prev, new, lookup_for(d), record=trades, unpriced=unpriced)

    def const_via_fn(prev, new, d):
        return ASSUMED_SIDE_BP * sum(abs(new.get(k, 0.0) - prev.get(k, 0.0))
                                     for k in set(new) | set(prev)) / 1e4

    kw = dict(vol_target=VOL_TARGET, start=START)
    ser_free, turn_free = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, 0.0, **kw)
    ser_const, turn_const = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                                  ASSUMED_SIDE_BP / 1e4, **kw)
    ser_floor, turn_floor = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                                  ASSUMED_SIDE_BP / 1e4, cost_fn=floor_cost, **kw)
    # control: the hook reproducing the constant must reproduce the scalar run bit for bit
    ser_ctrl, _t = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                         ASSUMED_SIDE_BP / 1e4, cost_fn=const_via_fn, **kw)
    ctrl_gap = float((ser_ctrl - ser_const).abs().max()) if len(ser_ctrl) == len(ser_const) else None

    m_free = R.stats(ser_free, "free")
    m_const = R.stats(ser_const, "const")
    m_floor = R.stats(ser_floor, "floor")
    years = (ser_const.index[-1] - ser_const.index[0]).days / 365.25

    # the published arm: my constant-cost stream must BE it, else this is a different book
    pub_cagr = None
    try:
        with open(os.path.join(E.PATHS.results_dir, "etf_nobond_vt.json"), encoding="utf-8") as fh:
            for r in json.load(fh).get("runs") or []:
                if r.get("label") == "nobond_vt08":
                    pub_cagr = round(float(r["cagr"]) * 100.0, 3)
    except (OSError, ValueError, KeyError):
        pub_cagr = None

    traded = sum(t["dw"] for t in trades) or 1.0
    priced_dw = sum(t["dw"] for t in trades) - sum(u["dw"] for u in unpriced)
    agg_t = {}
    for t in trades:
        r = agg_t.setdefault(t["symbol"], {"dw": 0.0, "cost_bp": 0.0, "ticks": [], "prices": []})
        r["dw"] += t["dw"]
        r["cost_bp"] += t["dw"] * t["side_bp"]
        r["ticks"].append(t["tick"])
        r["prices"].append(t["price"])
    cost_floor_frac = sum(t["dw"] * t["side_bp"] / 1e4 for t in trades)
    cost_assumed_frac = traded * ASSUMED_SIDE_BP / 1e4

    per_name = []
    for sym, r in sorted(agg_t.items(), key=lambda kv: -kv[1]["dw"]):
        pairs = [(t, p) for t, p in zip(r["ticks"], r["prices"]) if t and p]
        per_name.append({
            "symbol": sym,
            "traded_notional": round(r["dw"], 6),
            "notional_share": round(r["dw"] / traded, 6),
            "side_bp_mean": round(r["cost_bp"] / r["dw"], 3) if r["dw"] else None,
            "tick_bp_mean": round(st.mean([t / p * 1e4 for t, p in pairs]), 3) if pairs else None,
            "price_last": round(r["prices"][-1], 4) if r["prices"] else None,
        })

    agg = {
        "n_rebal": fills["n"],
        "n_trades": len(trades),
        "n_priced_names": sum(1 for r in per_name if r["tick_bp_mean"]),
        "priced_notional_share": round(priced_dw / traded, 6),
        "unpriced_trades": len(unpriced),
        "turnover_per_year": round(turn_floor * 252.0 / REBAL, 4),
        "cost_assumed_bp": ASSUMED_SIDE_BP,
        "cost_floor_bp": round(sum(t["dw"] * t["side_bp"] for t in trades) / traded, 4),
        "cost_assumed_pp": round(cost_assumed_frac / years * 100.0, 4),
        "cost_floor_pp": round(cost_floor_frac / years * 100.0, 4),
        "cost_gap_pp": round((cost_assumed_frac - cost_floor_frac) / years * 100.0, 4),
        "share_notional_dearer_than_const": round(
            sum(t["dw"] for t in trades if t["side_bp"] > ASSUMED_SIDE_BP) / traded, 6),
        "max_side_bp": round(max([t["side_bp"] for t in trades] or [0.0]), 4),
        "min_side_bp": round(min([t["side_bp"] for t in trades] or [0.0]), 4),
        "cagr_free_pct": round(m_free["cagr"] * 100.0, 3),
        "cagr_const_pct": round(m_const["cagr"] * 100.0, 3),
        "cagr_floor_pct": round(m_floor["cagr"] * 100.0, 3),
        "cagr_gap_pp": round((m_const["cagr"] - m_floor["cagr"]) * 100.0, 3),
        "sharpe_const": m_const["sharpe"], "sharpe_floor": m_floor["sharpe"],
        "maxdd_const": m_const["maxdd"], "maxdd_floor": m_floor["maxdd"],
        "years": round(years, 2),
        "sessions": int(len(ser_const)),
    }
    verdict = verdict_of(agg)

    prereg_sha = prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_book_grid_floor",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(close.index[-1])[:10],
        "prereg": {"path": PREREG.replace(os.sep, "/"), "sha256": prereg_sha, "mtime": prereg_mtime},
        "parents": [
            {"path": "results/etf_nobond_vt.json", "note": "production arm nobond_vt08, cost 10 bp/side"},
            {"path": "results/etf_top200_grid_rule.json", "verdict": "CLOSE_LINE_NO_REACHABLE_GRID"},
        ],
        "universe": {"classes": list(WANT_CLASSES), "symbols": len(cols), "flips_repaired": n_flip,
                     "sessions": int(close.shape[0]), "n_hold": N_HOLD, "rebal": REBAL,
                     "vol_target": VOL_TARGET, "start": START, "tick_window": TICK_WINDOW},
        "aggregate": agg,
        "control": {"hook_vs_scalar_max_abs_gap": ctrl_gap,
                    "published_nobond_vt08_cagr_pct": pub_cagr,
                    "my_const_minus_published_pp": (round(agg["cagr_const_pct"] - pub_cagr, 3)
                                                    if pub_cagr is not None else None),
                    "note": ("two pins on 'this is the same book': the cost_fn hook must reproduce "
                             "the scalar run bit for bit, and my constant-cost stream must reproduce "
                             "the published nobond_vt08 CAGR (same panel repair, same universe)")},
        "per_name": per_name,
        "criteria": {"impact_bp_side": IMPACT_BP_SIDE, "assumed_side_bp": ASSUMED_SIDE_BP,
                     "min_names": MIN_NAMES, "min_rebal": MIN_REBAL,
                     "min_priced_share": MIN_PRICED_SHARE, "min_cagr_keep_pct": MIN_CAGR_KEEP * 100.0},
        "verdict": verdict,
        "verdict_note": _note(verdict, agg),
        "claim": ("the production book's constant 10 bp/side is replaced by each name's own "
                  "quotation grid (half a 0.001 step + 1 bp impact) on the production engine's "
                  "exact path, with the hook pinned to the scalar run"),
        "caveats": [
            "one quotation step is a LOWER bound on the spread; a real fill often crosses several.",
            "impact stays the repo's 1.0 bp/side constant; order-book depth and size are not measured.",
            "a name's grid is read from 250 closes up to the decision bar; split/merge repricing is not audited per name.",
            "cost is charged to the equity curve but never fed back into which names get picked.",
            "names whose grid is unreadable are charged the constant and counted, so the floor is not flattered by them.",
        ],
    }
    return face


def publish(face):
    """Write the face and its page. `check` never calls this (r2902: a check that
    rewrites the face makes every reader that sorts by mtime -- the witness -- stale
    the instant the check passes)."""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    write_page(face)


# ------------------------------------------------------------------ check
def _upstream_newer(generated):
    try:
        gen = dt.datetime.fromisoformat(generated)
    except (TypeError, ValueError):
        return False
    for p in os.listdir(DAILY) if os.path.isdir(DAILY) else []:
        if p.endswith(".csv"):
            q = os.path.join(DAILY, p)
            if dt.datetime.fromtimestamp(os.path.getmtime(q)) > gen:
                return True
    return False


KEYS = ("cost_floor_bp", "cost_assumed_pp", "cost_floor_pp", "cagr_const_pct", "cagr_floor_pct",
        "n_rebal", "n_priced_names", "priced_notional_share")


def diff_face(face, fresh):
    a, b = face.get("aggregate") or {}, fresh.get("aggregate") or {}
    out = []
    for k in KEYS:
        x, y = a.get(k), b.get(k)
        if (x is None) != (y is None):
            out.append("%s: face=%r recomputed=%r" % (k, x, y))
        elif x is not None and abs(float(x) - float(y)) > 1e-6:
            out.append("%s: face=%r recomputed=%r" % (k, x, y))
    if face.get("verdict") != fresh.get("verdict"):
        out.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    return out


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_book_grid_floor.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = diff_face(face, fresh) + page_problems(fresh)
    if not diffs:
        a = fresh["aggregate"]
        print("CHECK OK: constant %.2f bp/side = %.2f pp/yr vs measured grid %.2f bp/side = %.2f pp/yr "
              "-> CAGR %+.2f%% vs %+.2f%% verdict=%s (cutoff %s)"
              % (a["cost_assumed_bp"], a["cost_assumed_pp"], a["cost_floor_bp"], a["cost_floor_pp"],
                 a["cagr_const_pct"], a["cagr_floor_pct"], fresh["verdict"], fresh["evidence_cutoff"]))
        return 0
    if _upstream_newer(face.get("generated", "")):
        print("STALE: daily bars moved after this face was built (re-run `run` to re-derive)")
        for d in diffs:
            print("  " + d)
        return 3
    print("CHECK FAILED: recomputation disagrees with the face on unchanged inputs")
    for d in diffs:
        print("  " + d)
    return 4


# ------------------------------------------------------------------ selftest
def selftest():
    ok = 0
    bad = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    # 1. side arithmetic: half a step plus one impact
    leg("side(10bp=6)", abs((10.0 / 2.0 + IMPACT_BP_SIDE) - 6.0) < 1e-12, "")
    leg("side(3.333bp)", abs((3.333 / 2.0 + 1.0) - 2.6665) < 1e-4, "")

    # 2. the constant under test is the production arm's own
    leg("assumed==10bp", abs(ASSUMED_SIDE_BP - 10.0) < 1e-12, repr(ASSUMED_SIDE_BP))

    # 3. one step is read back as a decimal, not as float dust (r2459 family)
    leg("tick(dec)", _floor.tick_of([1.0, 1.001, 1.002]) == 0.001,
        repr(_floor.tick_of([1.0, 1.001, 1.002])))
    leg("tick(one price->None)", _floor.tick_of([1.0, 1.0]) is None, "")
    leg("tick_bp(0.001@2)", abs(_floor.tick_bp_of(0.001, 2.0) - 5.0) < 1e-9, "")

    # 4. the side read is causal: bars AFTER the decision index cannot move it
    col = [1.0, 1.001, 1.002, 1.5, 1.499]
    a, _ = side_bp_of(col, 2, 1.002)
    c, _ = side_bp_of(col[:3] + [9.9, 0.1], 2, 1.002)
    leg("side(causal)", a is not None and a == c, "%r/%r" % (a, c))

    # 5. the charge is a sum over names, not a rate x turnover
    prev = {"A": 0.2}
    new = {"A": 0.2, "B": 0.2}
    rec, unp = [], []
    grab = {"A": (2.0, 0.001, 1.0), "B": (20.0, 0.001, 0.5)}
    tot = charge(prev, new, lambda k: grab[k], record=rec, unpriced=unp)
    leg("charge(sum)", abs(tot - (0.2 * 20.0 / 1e4)) < 1e-12, repr(tot))
    leg("charge(names)", [r["symbol"] for r in rec] == ["B"], repr([r["symbol"] for r in rec]))
    # a rate x turnover reading of the same fill would charge 11 bp on both names
    leg("charge(not rate x turn)", abs(tot - (0.2 * 11.0 / 1e4)) > 1e-12, "")

    # 6. an unreadable grid is charged the constant AND counted (never zero, never dropped)
    rec2, unp2 = [], []
    tot2 = charge(prev, new, lambda k: (None, None, 1.0), record=rec2, unpriced=unp2)
    leg("charge(unpriced counted)", len(unp2) == 1, repr(unp2))
    leg("charge(unpriced==const)", abs(tot2 - (0.2 * ASSUMED_SIDE_BP / 1e4)) < 1e-12, repr(tot2))

    # 7. engine bit-identity: the hook reproducing the constant == the scalar run (real engine)
    import numpy as np
    import pandas as pd
    idx = pd.bdate_range("2020-01-02", periods=200)
    names = ["A", "B", "C"]
    lv = pd.DataFrame({n: np.linspace(1.0, 1.0 + i * 0.3, len(idx)) for i, n in enumerate(names)},
                      index=idx)
    jitter = pd.DataFrame({n: 1.0 + 0.001 * np.sin(np.arange(len(idx)) / (i + 1.0))
                           for i, n in enumerate(names)}, index=idx)
    tclose = lv * jitter
    topen = tclose.shift(1).fillna(tclose.iloc[0])
    tamt = pd.DataFrame(1e9, index=idx, columns=names)
    tscore = pd.DataFrame({n: (1.0 - 0.1 * i) for i, n in enumerate(names)}, index=idx)
    s1, _ = R.open_to_open_equity(tclose, topen, tamt, tscore, 3, 2, 0.0010)
    s2, _ = R.open_to_open_equity(tclose, topen, tamt, tscore, 3, 2, 0.0010,
                                  cost_fn=lambda p, n, d: 0.0010 * sum(
                                      abs(n.get(k, 0.0) - p.get(k, 0.0)) for k in set(n) | set(p)))
    leg("engine(hook==scalar)", len(s1) == len(s2) and float((s1 - s2).abs().max()) < 1e-12,
        repr(float((s1 - s2).abs().max()) if len(s1) == len(s2) else "len"))
    s3, _ = R.open_to_open_equity(tclose, topen, tamt, tscore, 3, 2, 0.0010,
                                  cost_fn=lambda p, n, d: 0.0050 * sum(
                                      abs(n.get(k, 0.0) - p.get(k, 0.0)) for k in set(n) | set(p)))
    leg("engine(dearer->lower)", float(s3.iloc[-1]) < float(s1.iloc[-1]),
        "%r < %r" % (float(s3.iloc[-1]), float(s1.iloc[-1])))

    # 8. verdict three-way, frozen table
    base = {"n_priced_names": 100, "n_rebal": 100, "priced_notional_share": 1.0,
            "cost_assumed_pp": 3.0, "cost_floor_pp": 3.0, "cagr_floor_pct": 10.0}
    leg("verdict(covers)", verdict_of(dict(base)) == "ASSUMED_SIDE_COST_COVERS_GRID", "")
    leg("verdict(indeterminate)", verdict_of(dict(base, n_priced_names=3)) == "INDETERMINATE_GRID_FLOOR", "")
    leg("verdict(overstated)", verdict_of(dict(base, cost_floor_pp=6.0, cagr_floor_pct=5.0))
        == "EDGE_SURVIVES_BUT_OVERSTATED", "")
    leg("verdict(close)", verdict_of(dict(base, cost_floor_pp=6.0, cagr_floor_pct=1.0))
        == "CLOSE_LINE_GRID_EATS_EDGE", "")

    # 9. the page block is rendered from the face: a hand-edited digit must be caught
    face = {"verdict": "X", "verdict_note": "n", "evidence_cutoff": "2026-12-03",
            "aggregate": {"cagr_free_pct": 1.0, "cost_assumed_bp": 10.0, "cost_assumed_pp": 1.0,
                          "cagr_const_pct": 2.0, "cost_floor_bp": 9.0, "cost_floor_pp": 2.0,
                          "cagr_floor_pct": 3.0, "n_rebal": 1, "n_priced_names": 1,
                          "priced_notional_share": 1.0, "unpriced_trades": 0},
            "per_name": []}
    want = render_block(face)
    leg("page(render stable)", want == render_block(face) and PAGE_BEGIN in want and PAGE_END in want, "")
    old = None
    if os.path.exists(PAGE):
        with open(PAGE, encoding="utf-8") as fh:
            old = fh.read()
    try:
        with open(PAGE, "w", encoding="utf-8") as fh:
            fh.write("x\n" + want + "\n")
        leg("page(ok on render)", page_problems(face) == [], "")
        with open(PAGE, "w", encoding="utf-8") as fh:
            fh.write("x\n" + want.replace("3.00", "3.01", 1) + "\n")
        p = page_problems(face)
        leg("page(hand edit red)", bool(p) and "page line" in p[0], (p[0][:60] if p else "no problem"))
    finally:
        if old is not None:
            with open(PAGE, "w", encoding="utf-8") as fh:
                fh.write(old)

    # 10. check() is read-only: the published face's bytes/mtime must not move (r2902)
    if os.path.exists(OUT):
        import contextlib
        import io
        before = (os.path.getmtime(OUT), hashlib.sha256(open(OUT, "rb").read()).hexdigest())
        with contextlib.redirect_stdout(io.StringIO()):
            check()
        after = (os.path.getmtime(OUT), hashlib.sha256(open(OUT, "rb").read()).hexdigest())
        leg("check(no write)", before == after, "mtime %s -> %s" % (before[0], after[0]))

    print("selftest %d/%d PASS%s" % (ok, ok + len(bad), "" if not bad else "  FAILED: " + ", ".join(bad)))
    return 0 if not bad else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "status").lower()
    if cmd in ("run", "--write"):
        face = build()
        publish(face)
        a = face["aggregate"]
        print(json.dumps({"verdict": face["verdict"], "cost_assumed_bp": a["cost_assumed_bp"],
                          "cost_floor_bp": a["cost_floor_bp"], "cost_gap_pp": a["cost_gap_pp"],
                          "cagr_const_pct": a["cagr_const_pct"], "cagr_floor_pct": a["cagr_floor_pct"],
                          "n_rebal": a["n_rebal"], "priced_share": a["priced_notional_share"],
                          "control_gap": face["control"]["hook_vs_scalar_max_abs_gap"]},
                         ensure_ascii=False))
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    if cmd == "status":
        if not os.path.exists(OUT):
            print("face missing")
            return 3
        with open(OUT, encoding="utf-8") as fh:
            f = json.load(fh)
        print(json.dumps({"verdict": f["verdict"], "aggregate": f["aggregate"]}, ensure_ascii=False))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
