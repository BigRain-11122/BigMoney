#!/usr/bin/env python
"""ETF book grid ladder: how deep may this book walk before the edge is gone?

Why: r2462 (`etf_book_grid_floor`) charged the production book `nobond_vt08` at each name's own
ONE quotation step and showed the 10 bp/side constant is conservative (3.53 vs 10 bp). But one
step is a LOWER bound on what a fill costs: a real order often crosses several price levels. This
face keeps the same ruler and stacks it: `side_bp(k) = tick_bp * (k - 0.5) + 1 bp`, k in {1,2,3},
where 0.5 step is the quoted spread to one side and every further level is one full step.

k=1 is verbatim r2462's rule, so this face must reproduce that face's cost (control, not a second
opinion). Output: per-k cost/CAGR/Sharpe/maxDD, the break-even depth `k_breakeven` interpolated to
the frozen +2.0%/yr keep line, and the share of traded notional whose ONE-step cost already exceeds
the 10 bp constant (where the constant starts lying).

Usage:
  python scripts/etf_book_grid_ladder.py run        # rebuild results/etf_book_grid_ladder.json
  python scripts/etf_book_grid_ladder.py check      # exit 0 ok / 3 STALE / 4 real mismatch
  python scripts/etf_book_grid_ladder.py selftest
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_composite_pf as E                      # noqa: E402  (panel + score, the parent)
import etf_robust_pf as R                         # noqa: E402  (production engine, open-to-open)
import etf_book_grid_floor as F                   # noqa: E402  (panel prep + side_bp_of, one impl)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_book_grid_ladder.json")
PAGE = os.path.join(ROOT, "research", "ETF-BOOK-GRID-LADDER.md")
PREREG = os.path.join(ROOT, "research", "PREREG-20261204-ETF-BOOK-GRID-LADDER.md")
DAILY = os.path.join(ROOT, "data", "daily")

IMPACT_BP_SIDE = 1.0
ASSUMED_SIDE_BP = 10.0
LADDER_K = (1, 2, 3)
N_HOLD = 5
REBAL = 20
VOL_TARGET = 0.08
START = "2020-01-01"
MIN_NAMES = 30
MIN_REBAL = 8
MIN_PRICED_SHARE = 0.50
MIN_CAGR_KEEP = 0.02

PAGE_BEGIN = "<!-- GRID-LADDER:begin -->"
PAGE_END = "<!-- GRID-LADDER:end -->"


# ------------------------------------------------------------------ depth rule
def side_bp_at(tick_bp, k):
    """One side of one fill when the order walks k quotation levels.

    k=0.5 would be the mid; k=1 is the quoted spread to one side (r2462's rule); each further
    level adds one full step, and the impact constant is charged once regardless of k.
    """
    return tick_bp * (k - 0.5) + IMPACT_BP_SIDE


def tick_bp_from_side(sb1):
    """Recover the one-step width from a k=1 side reading (inverse of side_bp_at(_, 1))."""
    return None if sb1 is None else (sb1 - IMPACT_BP_SIDE) * 2.0


def charge_k(prev, new, lookup, k, record=None, unpriced=None):
    """Total cost fraction of one rebalance at walk depth k (sum over names, never a rate)."""
    total = 0.0
    for sym in sorted(set(prev) | set(new)):
        dw = abs(new.get(sym, 0.0) - prev.get(sym, 0.0))
        if dw <= 0.0:
            continue
        sb1, tick, price = lookup(sym)
        if sb1 is None:
            sb = ASSUMED_SIDE_BP
            tb = None
            if unpriced is not None:
                unpriced.append({"symbol": sym, "dw": round(dw, 6)})
        else:
            tb = tick_bp_from_side(sb1)
            sb = side_bp_at(tb, k)
        total += dw * sb / 1e4
        if record is not None:
            record.append({"symbol": sym, "dw": round(dw, 6), "side_bp": round(sb, 4),
                           "side_bp_k1": round(sb1, 4) if sb1 is not None else None,
                           "tick": tick, "k": k,
                           "price": round(price, 4) if price else None})
    return total


def breakeven_k(points, keep=MIN_CAGR_KEEP * 100.0):
    """Depth at which CAGR crosses the keep line, linearly between grid points.

    Returns ("<min", k0) when even the shallowest rung is under the line, (">max", kn) when the
    deepest still clears it, else ("=", k). Never extrapolates outside the measured rungs.
    """
    ks = sorted(points)
    if points[ks[0]] < keep:
        return "<%g" % ks[0], ks[0]
    if points[ks[-1]] >= keep:
        return ">%g" % ks[-1], ks[-1]
    for a, b in zip(ks, ks[1:]):
        ya, yb = points[a], points[b]
        if ya >= keep > yb:
            return "=", round(a + (ya - keep) / (ya - yb) * (b - a), 3)
    return "?", ks[-1]


def verdict_of(agg):
    """Frozen in prereg §4; no threshold moves after the read."""
    if (agg["n_priced_names"] < MIN_NAMES or agg["n_rebal"] < MIN_REBAL
            or agg["priced_notional_share"] < MIN_PRICED_SHARE):
        return "INDETERMINATE_GRID_LADDER"
    keep = {int(r["k"]): (r["cagr_pct"] >= MIN_CAGR_KEEP * 100.0) for r in agg["rungs"]}
    if keep.get(3):
        return "LADDER_ROBUST_TO_THREE_GRIDS"
    if keep.get(2):
        return "LADDER_SURVIVES_TWO_GRIDS"
    if keep.get(1):
        return "LADDER_FRAGILE_AT_TWO_GRIDS"
    return "LADDER_EATS_EDGE_AT_ONE_GRID"


def _note(verdict, agg):
    r = {int(x["k"]): x for x in agg["rungs"]}
    head = ("one grid costs %.2f bp/side (%.2f pp/yr), two %.2f (%.2f), three %.2f (%.2f) -- "
            "CAGR %+.2f%% / %+.2f%% / %+.2f%% vs the %+.2f%% keep line"
            % (r[1]["cost_side_bp"], r[1]["cost_pp"], r[2]["cost_side_bp"], r[2]["cost_pp"],
               r[3]["cost_side_bp"], r[3]["cost_pp"],
               r[1]["cagr_pct"], r[2]["cagr_pct"], r[3]["cagr_pct"], MIN_CAGR_KEEP * 100.0))
    tail = {
        "INDETERMINATE_GRID_LADDER": " -- below the prereg data floors, so no ladder verdict is taken",
        "LADDER_ROBUST_TO_THREE_GRIDS": "; even a three-level walk keeps the book above the keep line",
        "LADDER_SURVIVES_TWO_GRIDS": "; the book survives a two-level walk and dies at three",
        "LADDER_FRAGILE_AT_TWO_GRIDS": "; the book survives one grid only -- a two-level walk already "
                                       "takes it under the keep line",
        "LADDER_EATS_EDGE_AT_ONE_GRID": "; even at one grid the book is under the keep line",
    }[verdict]
    return (head + tail + "; break-even depth %s %s"
            % (agg["k_breakeven"]["rel"], agg["k_breakeven"]["k"]))


# ------------------------------------------------------------------ page
def render_block(face):
    a = face["aggregate"]
    rows = ["| 深度 k | 每边 bp | 年成本 pp | CAGR % | 夏普 | 回撤 % |", "|---|---|---|---|---|---|"]
    for r in a["rungs"]:
        rows.append("| %d 格 | %.2f | %.2f | %+.2f | %.3f | %.2f |"
                    % (r["k"], r["cost_side_bp"], r["cost_pp"], r["cagr_pct"], r["sharpe"], r["maxdd_pct"]))
    rows.append("| 常数假设（生产 10 bp） | %.2f | %.2f | %+.2f | %.3f | %.2f |"
                % (a["cost_assumed_bp"], a["cost_assumed_pp"], a["cagr_const_pct"],
                   a["sharpe_const"], a["maxdd_const_pct"]))
    rows.append("| 零成本（上界） | 0.00 | 0.00 | %+.2f | %.3f | %.2f |"
                % (a["cagr_free_pct"], a["sharpe_free"], a["maxdd_free_pct"]))
    return "\n".join([PAGE_BEGIN,
                      "**判词 `%s`** ｜ cutoff %s ｜ 重平 %d 次 ｜ 已定价名字 %d ｜ 成交名义可定价 %.1f%% ｜ "
                      "保本格数 %s %s"
                      % (face["verdict"], face["evidence_cutoff"], a["n_rebal"], a["n_priced_names"],
                         100.0 * a["priced_notional_share"], a["k_breakeven"]["rel"],
                         a["k_breakeven"]["k"]),
                      "", face["verdict_note"], "", *rows,
                      "",
                      ("常数 10 bp/边 ≈ 走 **%s 格**（落在测到的 1..3 格之间内插）；实测每多走一格 = **+%.2f bp/边**。"
                       % (a["constant_equals_depth_k"] if a["constant_equals_depth_k"] is not None
                          else "不在测程内", a["cost_bp_per_grid"])),
                      "", PAGE_END])


def page_problems(face):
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
    head = """# ETF 复合书的深度成本梯（r2463）

r2462 用**一格**（半格价差 + 1 bp）替换了这本书的 10 bp/边常数，得到 3.53 bp/边 —— 常数是保守的。
但一格是**下界**：真实单子常吃多格。本面把同一把尺子按深度叠起来：

`每边 bp(k) = 一格 bp × (k − 0.5) + 1.0`，k = 1 / 2 / 3

k=1 与 r2462 逐字相同（**控制腿**：必须复现那一面的成本读数，否则是另一本书）。k=2 表示单子吃掉报价的
第二档，k=3 吃第三档。选股路径、面板、引擎全部沿用父面，只改单价函数。

保本格数 = CAGR 跌到 +2.0%/年（冻结 keep 线）时的 k，在两档之间线性内插。

"""
    tail = """

## 怎么读

- **年成本 pp** = 全书成交名义的年化和；**CAGR** 才是复利后的结果。
- **保本格数** > 3 表示三档全过线（读数封顶在测到的档位，不外推）；< 1 表示一格就已破线。
- 「一格就贵过 10 bp 常数」的成交名义占比 = 常数在哪一侧开始骗人的量化（r2462 实测为 0%）。
- 局限（读前写定）：成本梯按档给，不是按每笔真实量估深度；冲击常数不随 k 增长；
  栅格用 250 日窗口、除权未逐名核查；成本只进净值、不回改选股。
"""
    with open(PAGE, "w", encoding="utf-8") as fh:
        fh.write(head + render_block(face) + tail)


# ------------------------------------------------------------------ build
def _panel():
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls.get(c) in F.WANT_CLASSES]
    close, openp, amt = close[cols], openp[cols], amt[cols]
    score = E.build_score(close, amt, feats)
    return close, openp, amt, score, n_flip, len(cols)


def build():
    close, openp, amt, score, n_flip, n_cols = _panel()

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
                cache[key] = F.side_bp_of(closes[sym], j, price)
            sb, tick = cache[key]
            return sb, tick, price
        return lookup

    kw = dict(vol_target=VOL_TARGET, start=START)
    ser_free, _ = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, 0.0, **kw)
    ser_const, turn_const = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                                  ASSUMED_SIDE_BP / 1e4, **kw)

    rung_runs = {}
    for k in LADDER_K:
        trades, unpriced, fills = [], [], {"n": 0}

        def make_fn(kk):
            def floor_cost(prev, new, d):
                fills["n"] += 1
                return charge_k(prev, new, lookup_for(d), kk, record=trades, unpriced=unpriced)
            return floor_cost

        ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                          ASSUMED_SIDE_BP / 1e4, cost_fn=make_fn(k), **kw)
        rung_runs[k] = {"ser": ser, "turn": turn, "trades": trades, "unpriced": unpriced,
                        "n_rebal": fills["n"]}

    # control: the hook reproducing the constant must reproduce the scalar run bit for bit
    def const_via_fn(prev, new, d):
        return ASSUMED_SIDE_BP * sum(abs(new.get(x, 0.0) - prev.get(x, 0.0))
                                     for x in set(new) | set(prev)) / 1e4

    ser_ctrl, _t = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD,
                                         ASSUMED_SIDE_BP / 1e4, cost_fn=const_via_fn, **kw)
    ctrl_gap = float((ser_ctrl - ser_const).abs().max()) if len(ser_ctrl) == len(ser_const) else None

    m_free = R.stats(ser_free, "free")
    m_const = R.stats(ser_const, "const")
    years = (ser_const.index[-1] - ser_const.index[0]).days / 365.25

    rungs = []
    for k in LADDER_K:
        rr = rung_runs[k]
        m = R.stats(rr["ser"], "k%d" % k)
        tr = rr["trades"]
        traded = sum(t["dw"] for t in tr) or 1.0
        cost_frac = sum(t["dw"] * t["side_bp"] / 1e4 for t in tr)
        rungs.append({
            "k": k,
            "cost_side_bp": round(sum(t["dw"] * t["side_bp"] for t in tr) / traded, 4),
            "cost_pp": round(cost_frac / years * 100.0, 4),
            "cagr_pct": round(m["cagr"] * 100.0, 3),
            "sharpe": m["sharpe"], "maxdd_pct": round(m["maxdd"] * 100.0, 3),
            "n_trades": len(tr), "n_rebal": rr["n_rebal"],
            "unpriced_trades": len(rr["unpriced"]),
        })

    k1 = rung_runs[1]
    traded1 = sum(t["dw"] for t in k1["trades"]) or 1.0
    priced1 = traded1 - sum(u["dw"] for u in k1["unpriced"])
    agg_t = {}
    for t in k1["trades"]:
        r = agg_t.setdefault(t["symbol"], {"dw": 0.0})
        r["dw"] += t["dw"]
    per_name = [{"symbol": s, "traded_notional": round(r["dw"], 6),
                 "notional_share": round(r["dw"] / traded1, 6)}
                for s, r in sorted(agg_t.items(), key=lambda kv: -kv[1]["dw"])]

    # the published arm: this book must BE it
    pub_cagr = pub_floor_bp = None
    try:
        with open(os.path.join(E.PATHS.results_dir, "etf_nobond_vt.json"), encoding="utf-8") as fh:
            for r in json.load(fh).get("runs") or []:
                if r.get("label") == "nobond_vt08":
                    pub_cagr = round(float(r["cagr"]) * 100.0, 3)
    except (OSError, ValueError, KeyError):
        pub_cagr = None
    try:
        with open(F.OUT, encoding="utf-8") as fh:
            agg_floor_face = (json.load(fh).get("aggregate") or {})
        pub_floor_bp = agg_floor_face.get("cost_floor_bp")
        pub_floor_cagr = agg_floor_face.get("cagr_floor_pct")
    except (OSError, ValueError):
        pub_floor_bp = pub_floor_cagr = None

    agg = {
        "n_rebal": rungs[0]["n_rebal"],
        "n_priced_names": sum(1 for r in per_name if r["traded_notional"] > 0),
        "priced_notional_share": round(priced1 / traded1, 6),
        "unpriced_trades": len(k1["unpriced"]),
        "turnover_per_year": round(rung_runs[1]["turn"] * 252.0 / REBAL, 4),
        "cost_assumed_bp": ASSUMED_SIDE_BP,
        "cost_assumed_pp": round(traded1 * ASSUMED_SIDE_BP / 1e4 / years * 100.0, 4),
        "cagr_free_pct": round(m_free["cagr"] * 100.0, 3),
        "sharpe_free": m_free["sharpe"], "maxdd_free_pct": round(m_free["maxdd"] * 100.0, 3),
        "cagr_const_pct": round(m_const["cagr"] * 100.0, 3),
        "sharpe_const": m_const["sharpe"], "maxdd_const_pct": round(m_const["maxdd"] * 100.0, 3),
        "rungs": rungs,
        "years": round(years, 2),
        "sessions": int(len(ser_const)),
    }
    rel, kbe = breakeven_k({r["k"]: r["cagr_pct"] for r in rungs})
    agg["k_breakeven"] = {"rel": rel, "k": kbe}
    # where the production constant sits on the measured depth axis (in-range interpolation only)
    kk = [r["k"] for r in rungs]
    bb = [r["cost_side_bp"] for r in rungs]
    k_equiv = None
    for a, b, ya, yb in zip(kk, kk[1:], bb, bb[1:]):
        if ya <= ASSUMED_SIDE_BP <= yb:
            k_equiv = round(a + (ASSUMED_SIDE_BP - ya) / (yb - ya) * (b - a), 3)
            break
    agg["constant_equals_depth_k"] = k_equiv
    agg["cost_bp_per_grid"] = round((bb[-1] - bb[0]) / (kk[-1] - kk[0]), 4)
    agg["share_notional_k1_dearer_than_const"] = round(
        sum(t["dw"] for t in k1["trades"] if t["side_bp"] > ASSUMED_SIDE_BP) / traded1, 6)
    verdict = verdict_of(agg)

    prereg_sha = prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_book_grid_ladder",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(close.index[-1])[:10],
        "prereg": {"path": PREREG.replace(os.sep, "/"), "sha256": prereg_sha, "mtime": prereg_mtime},
        "parents": [
            {"path": "results/etf_book_grid_floor.json", "note": "one-grid floor, k=1 rule inherited"},
            {"path": "results/etf_nobond_vt.json", "note": "production arm nobond_vt08, cost 10 bp/side"},
        ],
        "universe": {"classes": list(F.WANT_CLASSES), "symbols": n_cols, "flips_repaired": n_flip,
                     "sessions": int(close.shape[0]), "n_hold": N_HOLD, "rebal": REBAL,
                     "vol_target": VOL_TARGET, "start": START, "tick_window": F.TICK_WINDOW},
        "aggregate": agg,
        "control": {
            "hook_vs_scalar_max_abs_gap": ctrl_gap,
            "published_nobond_vt08_cagr_pct": pub_cagr,
            "my_const_minus_published_pp": (round(agg["cagr_const_pct"] - pub_cagr, 3)
                                            if pub_cagr is not None else None),
            "floor_face_cost_floor_bp": pub_floor_bp,
            "k1_minus_floor_face_bp": (round(rungs[0]["cost_side_bp"] - pub_floor_bp, 4)
                                       if pub_floor_bp is not None else None),
            "floor_face_cagr_pct": pub_floor_cagr,
            "k1_minus_floor_face_cagr_pp": (round(rungs[0]["cagr_pct"] - pub_floor_cagr, 3)
                                            if pub_floor_cagr is not None else None),
            "note": ("three pins on 'this is the same book': the cost_fn hook reproduces the scalar "
                     "run bit for bit, my constant stream reproduces the published nobond_vt08 CAGR, "
                     "and my k=1 rung reproduces the floor face's one-grid cost"),
        },
        "per_name": per_name,
        "criteria": {"impact_bp_side": IMPACT_BP_SIDE, "assumed_side_bp": ASSUMED_SIDE_BP,
                     "ladder_k": list(LADDER_K), "min_names": MIN_NAMES, "min_rebal": MIN_REBAL,
                     "min_priced_share": MIN_PRICED_SHARE, "min_cagr_keep_pct": MIN_CAGR_KEEP * 100.0},
        "verdict": verdict,
        "verdict_note": _note(verdict, agg),
        "claim": ("the same per-name quotation grid used for the one-step floor is stacked to 1/2/3 "
                  "levels of walk on the production engine's exact path, yielding the break-even "
                  "depth at the frozen +2.0%/yr keep line"),
        "caveats": [
            "depth is charged in whole levels per fill, not from each order's measured size.",
            "impact stays the repo's 1.0 bp/side constant and does not grow with k.",
            "a name's grid is read from 250 closes up to the decision bar; split/merge repricing is not audited per name.",
            "cost is charged to the equity curve but never fed back into which names get picked.",
            "k=1 reproducing the floor face is a consistency pin on one path, not a second opinion.",
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    write_page(face)
    return face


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


def diff_face(face, fresh):
    a, b = face.get("aggregate") or {}, fresh.get("aggregate") or {}
    out = []
    for k in ("cost_assumed_pp", "cagr_const_pct", "n_rebal", "priced_notional_share"):
        x, y = a.get(k), b.get(k)
        if (x is None) != (y is None):
            out.append("%s: face=%r recomputed=%r" % (k, x, y))
        elif x is not None and abs(float(x) - float(y)) > 1e-6:
            out.append("%s: face=%r recomputed=%r" % (k, x, y))
    fa = {int(r["k"]): r for r in a.get("rungs") or []}
    fb = {int(r["k"]): r for r in b.get("rungs") or []}
    if sorted(fa) != sorted(fb):
        out.append("rungs: face=%r recomputed=%r" % (sorted(fa), sorted(fb)))
    for k in sorted(set(fa) & set(fb)):
        for key in ("cost_side_bp", "cost_pp", "cagr_pct"):
            x, y = fa[k].get(key), fb[k].get(key)
            if (x is None) != (y is None):
                out.append("k%d.%s: face=%r recomputed=%r" % (k, key, x, y))
            elif x is not None and abs(float(x) - float(y)) > 1e-6:
                out.append("k%d.%s: face=%r recomputed=%r" % (k, key, x, y))
    if face.get("verdict") != fresh.get("verdict"):
        out.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    return out


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_book_grid_ladder.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = diff_face(face, fresh) + page_problems(fresh)
    if not diffs:
        a = fresh["aggregate"]
        print("CHECK OK: k1 %.2f bp/side -> CAGR %+.2f%%; k2 %.2f -> %+.2f%%; k3 %.2f -> %+.2f%%; "
              "break-even %s %s; verdict=%s (cutoff %s)"
              % (a["rungs"][0]["cost_side_bp"], a["rungs"][0]["cagr_pct"],
                 a["rungs"][1]["cost_side_bp"], a["rungs"][1]["cagr_pct"],
                 a["rungs"][2]["cost_side_bp"], a["rungs"][2]["cagr_pct"],
                 a["k_breakeven"]["rel"], a["k_breakeven"]["k"], fresh["verdict"],
                 fresh["evidence_cutoff"]))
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

    # 1. rule arithmetic: k=1 is the floor rule verbatim; each level adds one full step
    leg("side(k=1)==floor", abs(side_bp_at(6.0, 1) - (6.0 / 2.0 + IMPACT_BP_SIDE)) < 1e-12,
        repr(side_bp_at(6.0, 1)))
    leg("side(k=2)-side(k=1)==tick", abs((side_bp_at(6.0, 2) - side_bp_at(6.0, 1)) - 6.0) < 1e-12, "")
    leg("side(monotone k)", side_bp_at(6.0, 1) < side_bp_at(6.0, 2) < side_bp_at(6.0, 3), "")
    leg("side(impact once)", abs(side_bp_at(0.0, 3) - IMPACT_BP_SIDE) < 1e-12, "")
    leg("tick inverse", abs(tick_bp_from_side(side_bp_at(6.0, 1)) - 6.0) < 1e-12, "")

    # 2. charge_k sums over names at depth k, and an unreadable grid is charged the constant
    prev, new = {"A": 0.2}, {"A": 0.2, "B": 0.2}
    grab = {"A": 2.0, "B": 2.0}          # k=1 side bp per name
    tot1 = charge_k(prev, new, lambda s: (grab[s], 0.001, 1.0), 1)
    tot3 = charge_k(prev, new, lambda s: (grab[s], 0.001, 1.0), 3)
    leg("charge(k1)==floor", abs(tot1 - 0.2 * 2.0 / 1e4) < 1e-12, repr(tot1))
    leg("charge(k3)>charge(k1)", tot3 > tot1, "%r>%r" % (tot3, tot1))
    unp = []
    tot_u = charge_k(prev, new, lambda s: (None, None, 1.0), 3, unpriced=unp)
    leg("unpriced(const counted)", len(unp) == 1 and abs(tot_u - 0.2 * ASSUMED_SIDE_BP / 1e4) < 1e-12, "")

    # 3. break-even interpolation, incl. both ends and the exact interior case
    leg("be(under min)", breakeven_k({1: 1.0, 2: 0.5, 3: 0.1})[0] == "<1", "")
    leg("be(above max)", breakeven_k({1: 9.0, 2: 8.0, 3: 7.0})[0] == ">3", "")
    rel, k = breakeven_k({1: 6.0, 2: 0.0, 3: -4.0})
    leg("be(interior)", rel == "=" and abs(k - (1 + (6.0 - 2.0) / 6.0)) < 1e-3, "%s %r" % (rel, k))
    leg("be(no extrapolation)", breakeven_k({1: 3.0, 2: 2.5, 3: 2.1})[0] == ">3", "")

    # 4. verdict table, frozen
    def agg_of(c1, c2, c3, names=100, rebal=100, share=1.0):
        return {"n_priced_names": names, "n_rebal": rebal, "priced_notional_share": share,
                "rungs": [{"k": 1, "cagr_pct": c1}, {"k": 2, "cagr_pct": c2},
                          {"k": 3, "cagr_pct": c3}]}
    leg("verdict(robust)", verdict_of(agg_of(9, 6, 3)) == "LADDER_ROBUST_TO_THREE_GRIDS", "")
    leg("verdict(two)", verdict_of(agg_of(9, 4, 1)) == "LADDER_SURVIVES_TWO_GRIDS", "")
    leg("verdict(one)", verdict_of(agg_of(5, 1, 0.5)) == "LADDER_FRAGILE_AT_TWO_GRIDS", "")
    leg("verdict(none)", verdict_of(agg_of(1, 0.5, 0.1)) == "LADDER_EATS_EDGE_AT_ONE_GRID", "")
    leg("verdict(indet)", verdict_of(agg_of(9, 6, 3, names=3)) == "INDETERMINATE_GRID_LADDER", "")

    # 5. engine: hook==scalar bit identity, and deeper walk => lower equity (real engine)
    import numpy as np
    import pandas as pd
    idx = pd.bdate_range("2020-01-02", periods=220)
    names = ["A", "B", "C"]
    base = pd.DataFrame({n: np.linspace(1.0, 1.0 + i * 0.35, len(idx)) for i, n in enumerate(names)},
                        index=idx)
    jit = pd.DataFrame({n: 1.0 + 0.002 * np.sin(np.arange(len(idx)) / (i + 1.0))
                        for i, n in enumerate(names)}, index=idx)
    tclose = base * jit
    topen = tclose.shift(1).fillna(tclose.iloc[0])
    tamt = pd.DataFrame(1e9, index=idx, columns=names)
    tscore = pd.DataFrame({n: (1.0 - 0.1 * i) for i, n in enumerate(names)}, index=idx)
    s1, _ = R.open_to_open_equity(tclose, topen, tamt, tscore, 3, 2, 10.0 / 1e4)
    s2, _ = R.open_to_open_equity(tclose, topen, tamt, tscore, 3, 2, 10.0 / 1e4,
                                  cost_fn=lambda p, n, d: 10.0 / 1e4 * sum(
                                      abs(n.get(x, 0.0) - p.get(x, 0.0)) for x in set(n) | set(p)))
    gap = float((s1 - s2).abs().max()) if len(s1) == len(s2) else None
    leg("engine(hook==scalar)", gap is not None and gap < 1e-12, repr(gap))
    look = lambda s: (6.0, 0.001, 1.0)     # noqa: E731  one fixed one-grid reading
    sk = {}
    for k in LADDER_K:
        sk[k], _ = R.open_to_open_equity(
            tclose, topen, tamt, tscore, 3, 2, ASSUMED_SIDE_BP / 1e4,
            cost_fn=lambda p, n, d, kk=k: charge_k(p, n, look, kk))
    leg("engine(deeper walk lower)",
        float(sk[1].iloc[-1]) > float(sk[2].iloc[-1]) > float(sk[3].iloc[-1]),
        "%r>%r>%r" % (float(sk[1].iloc[-1]), float(sk[2].iloc[-1]), float(sk[3].iloc[-1])))

    # 6. page block is rendered from the face: a hand-edited digit must go red
    face = {"verdict": "X", "verdict_note": "n", "evidence_cutoff": "2026-12-03",
            "aggregate": {"rungs": [{"k": 1, "cost_side_bp": 1.0, "cost_pp": 1.0, "cagr_pct": 3.0,
                                     "sharpe": 1.0, "maxdd_pct": -5.0},
                                    {"k": 2, "cost_side_bp": 2.0, "cost_pp": 2.0, "cagr_pct": 2.0,
                                     "sharpe": 0.9, "maxdd_pct": -6.0},
                                    {"k": 3, "cost_side_bp": 3.0, "cost_pp": 3.0, "cagr_pct": 1.0,
                                     "sharpe": 0.8, "maxdd_pct": -7.0}],
                           "cost_assumed_bp": 10.0, "cost_assumed_pp": 1.0, "cagr_const_pct": 4.0,
                           "sharpe_const": 1.1, "maxdd_const_pct": -4.0,
                           "cagr_free_pct": 5.0, "sharpe_free": 1.2, "maxdd_free_pct": -3.0,
                           "n_rebal": 1, "n_priced_names": 1, "priced_notional_share": 1.0,
                           "k_breakeven": {"rel": "=", "k": 2.5},
                           "constant_equals_depth_k": 2.28, "cost_bp_per_grid": 5.07}}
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
            fh.write("x\n" + want.replace("| 2 格 | 2.00", "| 2 格 | 2.01", 1) + "\n")
        p = page_problems(face)
        leg("page(hand edit red)", bool(p) and "page line" in p[0], (p[0][:60] if p else "no problem"))
    finally:
        if old is not None:
            with open(PAGE, "w", encoding="utf-8") as fh:
                fh.write(old)

    print("selftest %d/%d PASS%s" % (ok, ok + len(bad), "" if not bad else "  FAILED: " + ", ".join(bad)))
    return 0 if not bad else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "status").lower()
    if cmd in ("run", "--write"):
        face = build()
        a = face["aggregate"]
        print(json.dumps({"verdict": face["verdict"],
                          "rungs": [{k: r[k] for k in ("k", "cost_side_bp", "cost_pp", "cagr_pct")}
                                    for r in a["rungs"]],
                          "cagr_const_pct": a["cagr_const_pct"],
                          "k_breakeven": a["k_breakeven"],
                          "share_k1_dearer": a["share_notional_k1_dearer_than_const"],
                          "control_gap": face["control"]["hook_vs_scalar_max_abs_gap"],
                          "k1_minus_floor_bp": face["control"]["k1_minus_floor_face_bp"]},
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
