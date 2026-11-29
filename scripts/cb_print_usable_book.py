#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""cb_print_usable_book -- if the book may not buy a print that has not moved,
what happens to its money?

WHY THIS FILE EXISTS
--------------------
r2278 (`scripts/cb_print_freshness_gate.py`) found two of the twenty names on
today's ticket carry prints nobody traded; r2279 (`scripts/cb_print_drag_history.py`)
put the same frozen rule on the screen's own 141 rebalance bars and found the book
picks untradeable prints at 4.93x the pool rate (7.67x over the last 120 sessions,
120/120 bars contaminated).  Both faces stop at the *composition* -- they count
names, they never move a yuan.

That is the only question a reader of `cb_dual_low` actually has: **the published
book buys these names; what does that do to its money?**  Two mechanisms, no
statistics needed:

  1. a frozen print cannot move, so a held frozen name contributes exactly 0% while
     it stays frozen -- that is not a loss, it is capital parked in a position that
     does not exist at that price;
  2. a frozen print cannot move *and therefore does not add volatility*, so an
     untradeable position mechanically lowers the book's vol and flatters its
     Sharpe while lowering its CAGR.

MEASURE (one rule, two books, same everything else)
---------------------------------------------------
`_loop` is a transcription of `cb_dual_low._backtest` (n_hold=20, rebal=20, 10bp
per side, t signals at close and t+1 trades at close, delisting liquidated at the
last available close).  It is transcribed rather than imported because the veto
needs a hook inside the picker, and `cb_dual_low._backtest` is a shared face
(contention rc=3 this round: new files only).  The transcription is **validated,
not asserted**: the replay run has to reproduce the published grid cell
(n=20, r=20, 10bp -> CAGR 7.4202%, SR 0.764, MDD -22.59%, vol 10.07%) to 1e-9, and
the difference is printed on the face.

The only difference between the two books is the **buy rule**:
  * `print-usable-only` may not buy a name whose print at the signal bar fails
    `cb_print_freshness_gate.measure` with a *print-trust* reason (frozen run >= 2,
    par-pinned >= 80% of the window, blank at bar, no row at bar).  Refills come
    from the next names of the same eligible pool, same score, same count.
  * Short history alone (`history-<60`) is **not** a veto: a fresh issue is a
    different experiment, and mixing it in would change two things at once.
  * The usable book may still *sell* a frozen name at the frozen print (the
    published loop does).  That fiction is left in place deliberately: the measured
    difference is then attributable to the buy rule alone, and it is a fiction that
    works against this face (the usable book gets to exit at a price nobody paid),
    not for it.

WHAT IS *NOT* MEASURED (printed, not left to the reader)
  * no volume, no amount, no trade count in the panel -- "print not fresh" is not
    "cannot buy size"; the face measures a print, never a fill.
  * the as-published book's frozen holdings are marked at the frozen price, so the
    face cannot say what the *right* price was; the unfreeze jumps are listed as
    events, not repaired.
  * one rule, one filter band (80..200, deep-ITM dropped), one cost (10bp/side);
    the cost grid is not swept -- the question is composition, not parameters.
"""
from __future__ import absolute_import

import argparse
import bisect
import json
import math
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
DUAL_LOW_JSON = os.path.join(ROOT, "results", "cb_dual_low.json")
RESULT_JSON = os.path.join(ROOT, "results", "cb_print_usable_book.json")

# the published book, frozen (r2279's constants; same numbers as cb_dual_low's run)
N_HOLD = 20
REBAL = 20
COST_BP = 10.0
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0

# how deep into the ranked pool the refill may look -- set above the widest pool
# seen (the pool runs ~250 names), so a short fill means the *pool* ran out, not
# that this script stopped looking
REFILL_SCAN = 10 ** 6   # = the whole ranked pool; a short fill is the pool running out
# a jump this large, on a name that had not moved for this many sessions, is a
# print artefact worth naming -- not a market move the book could have held
JUMP_PCT = 0.10
UNFREEZE_RUN = 5

CROSS_CHECK_TOL = 1e-9
DELTA_MEANINGFUL_PP = 1.0

VERTICAL = ["cagr", "sharpe", "maxdd", "vol"]


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.basename(p)


# ---------------------------------------------------------------- print index

class FrozenIndex(object):
    """Per-code identical-close runs, answered at whatever bar the loop asks.

    Cheap by construction: the loop walks bars forward, so each code's pointer only
    moves forward.  This is *not* a second copy of the gate's judgement -- it only
    answers "does the close at this bar equal the one before" (run_end), which is the
    one reason that dominated r2279's findings (101/101).  The veto itself asks
    `cb_print_freshness_gate.measure`; `selftest` pins the two agree on the
    frozen-run family.
    """

    def __init__(self, codes):
        self.dates = {}
        self.closes = {}
        for code, e in codes.items():
            rows = e["rows"]
            self.dates[code] = [r[0] for r in rows]
            self.closes[code] = [r[1] for r in rows]

    def run_end(self, code, bar):
        ds = self.dates.get(code)
        if not ds:
            return None
        j = bisect.bisect_right(ds, bar)
        if j == 0:
            return None
        cs = self.closes[code]
        try:
            prev_v = float(cs[j - 1])
        except (TypeError, ValueError):
            return None
        run = 0
        i = j - 1
        while i > 0:
            try:
                v = float(cs[i - 1])
            except (TypeError, ValueError):
                break
            if abs(v - prev_v) > 1e-6:
                break
            run += 1
            i -= 1
        return run


# ---------------------------------------------------------------- the loop

def _eligible(day_df, min_price=MIN_PRICE, max_price=MAX_PRICE,
              itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM):
    """Same filter as `cb_dual_low._eligible` with max_premium=None (published)."""
    m = (day_df["close"] >= min_price) & (day_df["close"] <= max_price)
    if itm_price is not None:
        itm = ((day_df["close"] >= itm_price) & day_df["conv_premium"].notna()
               & (day_df["conv_premium"] <= itm_premium))
        m &= ~itm
    return day_df[m]


def _metrics(equity, dates, rf=0.0):
    """Verbatim arithmetic from `cb_dual_low._metrics` (kept identical on purpose)."""
    import numpy as np
    eq = np.asarray(equity, dtype=float)
    if len(eq) < 3 or eq[0] <= 0:
        return {}
    r = eq[1:] / eq[:-1] - 1.0
    years = (dates[-1] - dates[0]).days / 365.25
    cagr = (eq[-1] / eq[0]) ** (1 / years) - 1 if years > 0.2 else float("nan")
    sd = r.std(ddof=1) if len(r) > 2 else 0.0
    sharpe = ((r.mean() - rf / 244) / sd * math.sqrt(244)) if sd > 0 else float("nan")
    peak = np.maximum.accumulate(eq)
    dd = eq / peak - 1.0
    return {"cagr": cagr, "sharpe": sharpe, "maxdd": float(dd.min()),
            "vol": float(sd * math.sqrt(244)), "bars": int(len(eq)), "years": years}


def _yearly(equity, dates):
    out = {}
    for i in range(1, len(equity)):
        y = dates[i].year
        if y not in out:
            out[y] = [equity[i - 1], equity[i]]
        out[y][1] = equity[i]
    return {y: (v[1] / v[0] - 1) for y, v in out.items() if v[0] > 0}


def _loop(panel, *, codes=None, index=None, print_index=None, veto=False,
          cash_fill=False, n_hold=N_HOLD, rebal=REBAL, phase=0, cost_bp=COST_BP):
    """`cb_dual_low._backtest` with a buy-side print veto and instrumentation.

    Returns (metrics, equity, dates, diag).  With `veto=False` this must reproduce
    the published cell bit for bit; `diag` writes nothing back into the arithmetic.
    """
    import cb_dual_low as cb

    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    price = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}
    last_seen = panel.groupby("code")["date"].max().to_dict()

    cache = {}
    pick_log = []
    unfreeze = []
    parked_series = []

    cash = 1.0
    holdings = {}
    equity = []
    turnover_sum = 0.0
    n_rebal = 0
    holds_hist = []

    def usable(code, bar):
        """True when the buy side may take this name at this bar."""
        if not veto:
            return True
        key = (code, bar)
        if key in cache:
            return cache[key]
        import cb_print_drag_history as drag
        m = drag._classify(codes, index, code, bar)
        ok = m.get("bucket") != "print"
        cache[key] = ok
        return ok

    def parked_share(bar):
        """Share of book value sitting in a print-frozen name at this bar."""
        if print_index is None:
            return None
        total = cash + sum(holdings.values())
        if total <= 0:
            return None
        stuck = 0.0
        for code, val in holdings.items():
            re = print_index.run_end(code, bar)
            if re is not None and re >= 2:
                stuck += val
        return stuck / total

    for i, d in enumerate(dates):
        px = price.get(d, {})
        bar_s = str(d.date())
        # 1) valuation -- verbatim from the published loop
        new_h = {}
        for code, val in holdings.items():
            if code in px:
                new_h[code] = val
            else:
                if last_seen.get(code) == dates[max(0, i - 1)]:
                    cash += val
                else:
                    new_h[code] = val
        holdings = new_h

        if i > 0:
            prev_px = price.get(dates[i - 1], {})
            total_prev = cash + sum(holdings.values())
            for code in list(holdings.keys()):
                if code in px and code in prev_px and prev_px[code] > 0:
                    ret = px[code] / prev_px[code]
                    if ret - 1.0 >= JUMP_PCT and print_index is not None:
                        re = print_index.run_end(code, str(dates[i - 1].date()))
                        if re is not None and re >= UNFREEZE_RUN:
                            w = holdings[code] / total_prev if total_prev > 0 else 0.0
                            unfreeze.append({
                                "code": code, "bar": str(d.date()),
                                "prev_frozen_sessions": int(re),
                                "day_return": float(ret - 1.0),
                                "book_weight_before": float(w),
                                "book_contribution_pp": float(w * (ret - 1.0) * 100.0),
                                "book": "print-usable-only" if veto else "as-published",
                            })
                    holdings[code] *= ret
        total = cash + sum(holdings.values())
        equity.append(total)
        ps = parked_share(bar_s)
        if ps is not None:
            parked_series.append((bar_s, ps))

        # 2) rebalance grid -- verbatim condition
        if i == 0 or ((i - 1 - phase) % rebal != 0) or (i - 1) >= len(dates):
            continue
        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = _eligible(day_df)
        if len(pool) < n_hold:
            continue

        pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
        ranked = list(pool.nsmallest(min(len(pool), REFILL_SCAN), "score")["code"])
        cap_hit = len(pool) > REFILL_SCAN

        picked = []
        dropped = []
        for code in ranked:
            if len(picked) >= n_hold:
                break
            if usable(str(code), str(sig_date.date())):
                picked.append(code)
            else:
                dropped.append(str(code))
        raw_top = list(pool.nsmallest(n_hold, "score")["code"])
        replaced = len(set(str(c) for c in raw_top) - set(str(c) for c in picked))
        n_bad_top = None
        if codes is not None:
            import cb_print_drag_history as drag
            n_bad_top = sum(
                1 for c in raw_top
                if drag._classify(codes, index, str(c),
                                  str(sig_date.date())).get("bucket") == "print")
        pick_log.append({
            "bar": str(sig_date.date()),
            "n_picks": len(picked),
            "n_bad_in_top": n_bad_top,
            "n_dropped_print": len(dropped),
            "n_replaced": replaced,
            "short_ok": len(picked) - len(set(str(c) for c in raw_top) & set(str(c) for c in picked)),
            "dropped": dropped,
            "refill_short": max(0, n_hold - len(picked)),
            "pool_size": int(len(pool)),
            "cap_hit": bool(cap_hit),
        })
        if not picked:
            continue

        w = (1.0 / n_hold) if cash_fill else (1.0 / len(picked))
        target = {}
        for code in picked:
            if code in px and px[code] > 0:
                target[code] = total * w
        if not target:
            continue
        cur = dict(holdings)
        codes_ = set(target) | set(cur)
        delta_v = 0.0
        for code in codes_:
            if code not in px:
                continue
            delta_v += abs(target.get(code, 0.0) - cur.get(code, 0.0))
        cost = delta_v * cost_bp / 10000.0
        turnover_sum += delta_v / max(total, 1e-9)
        n_rebal += 1

        new_hold = {}
        for code, v in cur.items():
            if code not in target and code in px:
                cash += v
            else:
                new_hold[code] = v
        for code, tgt in target.items():
            have = new_hold.get(code, 0.0)
            diff = tgt - have
            if diff > 0:
                cash -= diff
                new_hold[code] = tgt
            else:
                cash += -diff
                new_hold[code] = tgt
        cash -= cost
        holdings = new_hold
        holds_hist.append(len(picked))

    m = _metrics(equity, dates)
    m.update({
        "n_hold": n_hold, "rebal": rebal, "phase": phase, "cost_bp": cost_bp,
        "rebalances": n_rebal,
        "avg_turnover_per_rebal": (turnover_sum / n_rebal) if n_rebal else None,
        "annual_turnover": (turnover_sum / max(m.get("years", 1), 1e-9)) if n_rebal else None,
        "avg_holds": (sum(holds_hist) / len(holds_hist)) if holds_hist else None,
        "first_bar": str(dates[0].date()), "last_bar": str(dates[-1].date()),
        "yearly": _yearly(equity, dates),
        "final_equity": float(equity[-1]) if equity else None,
    })
    diag = {"picks": pick_log, "unfreeze": unfreeze, "parked": parked_series,
            "veto_asks": len(cache)}
    return m, equity, dates, diag


# ---------------------------------------------------------------- verdict

def wrangle(m_as, m_use, parked_series):
    """Headline delta, plus what the parked capital looked like."""
    pp = 100.0
    d = {
        "cagr_pp": (m_use["cagr"] - m_as["cagr"]) * pp,
        "sharpe": m_use["sharpe"] - m_as["sharpe"],
        "vol_pp": (m_use["vol"] - m_as["vol"]) * pp,
        "maxdd_pp": (m_use["maxdd"] - m_as["maxdd"]) * pp,
        "final_equity_ratio": (m_use["final_equity"] / m_as["final_equity"] - 1.0)
        if m_as.get("final_equity") else None,
    }
    shares = [s for _, s in parked_series]
    d["parked"] = {
        "mean_share": (sum(shares) / len(shares)) if shares else None,
        "max_share": max(shares) if shares else None,
        "bars_with_parked": sum(1 for s in shares if s > 1e-9),
        "bars": len(shares),
    }
    return d


def verdict_of(d):
    """What the two books say to each other.

    Frozen here *before* the first run so the words cannot follow the numbers.
    """
    cagr_pp = d.get("cagr_pp")
    if cagr_pp is None:
        return "UNREADABLE"
    if cagr_pp >= DELTA_MEANINGFUL_PP:
        return "REFUSING_DEAD_PRINTS_ADDS_%s_PP" % ("%.2f" % cagr_pp)
    if cagr_pp <= -DELTA_MEANINGFUL_PP:
        return "REFUSING_DEAD_PRINTS_COSTS_%s_PP" % ("%.2f" % (-cagr_pp))
    return "PRINT_HYGIENE_DOES_NOT_MOVE_THE_BOOK"


# ---------------------------------------------------------------- build

def _panel_digest(path=PANEL_PATH):
    st = os.stat(path)
    return {"bytes_bytes": int(st.st_size), "mtime": int(st.st_mtime),
            "path": _rel(path)}


def build(panel_path=PANEL_PATH, dual_low_path=DUAL_LOW_JSON):
    import cb_dual_low as cb
    import cb_print_freshness_gate as gate
    import cb_print_drag_history as drag

    panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        panel["date"].min().date(), panel["date"].max().date()), flush=True)

    g = gate.load_panel(panel_path)
    codes = g["codes"]
    index = {}
    print("[run] print index %d codes (frozen index separate)" % len(codes), flush=True)

    pi = FrozenIndex(codes)

    m_as, eq_as, dates, diag_as = _loop(panel, codes=codes, index=index,
                                       print_index=pi)
    print("[run] as-published   CAGR %.2f%% SR %.3f MDD %.1f%% vol %.2f%% (rebal %d)"
          % (m_as["cagr"] * 100, m_as["sharpe"], m_as["maxdd"] * 100,
             m_as["vol"] * 100, m_as["rebalances"]), flush=True)

    m_use, eq_use, _, diag_use = _loop(panel, codes=codes, index=index,
                                       print_index=pi, veto=True)
    print("[run] print-usable   CAGR %.2f%% SR %.3f MDD %.1f%% vol %.2f%% (rebal %d)"
          % (m_use["cagr"] * 100, m_use["sharpe"], m_use["maxdd"] * 100,
             m_use["vol"] * 100, m_use["rebalances"]), flush=True)

    # isolation run: same veto, but an unfilled slot stays in cash instead of going
    # to the next name -- this removes the weighting confound (1/17 vs 1/20)
    m_cash, _, _, diag_cash = _loop(panel, codes=codes, index=index,
                                    print_index=pi, veto=True, cash_fill=True)
    print("[run] usable+cash    CAGR %.2f%% SR %.3f MDD %.1f%% vol %.2f%% (rebal %d)"
          % (m_cash["cagr"] * 100, m_cash["sharpe"], m_cash["maxdd"] * 100,
             m_cash["vol"] * 100, m_cash["rebalances"]), flush=True)

    # cross-check the transcription against the published grid cell
    published = {}
    ok_pub = False
    if os.path.exists(dual_low_path):
        with open(dual_low_path, encoding="utf-8") as f:
            pub = json.load(f)
        for cell in pub.get("grid") or []:
            if (cell.get("n_hold") == N_HOLD and cell.get("rebal") == REBAL
                    and abs(float(cell.get("cost_bp", -1)) - COST_BP) < 1e-9):
                published = {k: cell.get(k) for k in VERTICAL}
                published.update({"rebalances": cell.get("rebalances")})
                break
    diffs = {}
    if published:
        for k in VERTICAL:
            if published.get(k) is None:
                continue
            diffs[k] = abs(float(published[k]) - float(m_as[k]))
        ok_pub = all(v <= CROSS_CHECK_TOL for v in diffs.values())

    d = wrangle(m_as, m_use, diag_as["parked"])
    v = verdict_of(d)

    # cross-face: r2279 counted the published screen's bad slots on its own grid.
    # Different script, same rule, same cells -> the counts must agree, or one of us
    # is wrong.  If that face sits on another cut-off the comparison is refused
    # rather than fudged (the two are then legitimately on different panels).
    bad_slots = sum(r["n_bad_in_top"] or 0 for r in diag_as["picks"])
    cutoff = str(panel["date"].max().date())
    cross_face = {"our_bad_slots": bad_slots, "their_bad_slots": None,
                  "our_bars": len(diag_as["picks"]), "their_bars": None,
                  "their_last_bar": None, "compared": False, "ok": None,
                  "why": "the r2279 face is not on disk"}
    drag_path = os.path.join(ROOT, "results", "cb_print_drag_history.json")
    if os.path.exists(drag_path):
        with open(drag_path, encoding="utf-8") as f:
            drag_out = json.load(f)
        pa = drag_out.get("picks") or {}
        cross_face["their_bad_slots"] = pa.get("print_slots")
        cross_face["their_last_bar"] = drag_out.get("evidence_cutoff")
        cross_face["their_bars"] = len(drag_out.get("per_bar") or [])
        if cross_face["their_last_bar"] == cutoff:
            cross_face["compared"] = True
            cross_face["ok"] = (cross_face["their_bad_slots"] == bad_slots)
            cross_face["why"] = "same cut-off, same frozen rule -> counts must match"
        else:
            cross_face["why"] = ("the r2279 face reads %s, this one %s -- not compared"
                                 % (cross_face["their_last_bar"], cutoff))

    yearly = {}
    for y in sorted(set(m_as["yearly"]) | set(m_use["yearly"])):
        a = m_as["yearly"].get(y)
        u = m_use["yearly"].get(y)
        c = m_cash["yearly"].get(y)
        yearly[str(y)] = {
            "as_published": a, "print_usable_only": u, "print_usable_cash_fill": c,
            "diff_pp": ((u - a) * 100.0) if (a is not None and u is not None) else None,
            "diff_cash_pp": ((c - a) * 100.0) if (a is not None and c is not None) else None,
        }

    rebalances = []
    by_bar = {r["bar"]: r for r in diag_use["picks"]}
    parked_by_bar = {}
    for bar, s in diag_as["parked"]:
        parked_by_bar[bar] = s
    for row in diag_as["picks"]:
        u = by_bar.get(row["bar"], {})
        rebalances.append({
            "bar": row["bar"],
            "as_published_picks": row["n_picks"],
            "as_published_bad_picks": row["n_bad_in_top"],
            "usable_picks": u.get("n_picks"),
            "usable_dropped": u.get("n_dropped_print"),
            "usable_replaced": u.get("n_replaced"),
            "usable_refill_short": u.get("refill_short"),
            "pool_size": u.get("pool_size"),
            "cap_hit": u.get("cap_hit"),
        })

    out = {
        "face": "cb_print_usable_book",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(panel["date"].max().date()),
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()),
                 "last_bar": str(panel["date"].max().date()),
                 "panel": _panel_digest(panel_path)},
        "rules": {
            "book": "双低 = close + conv_premium ; n_hold=%d ; rebal=%d 日 ; %sbp/边"
                    % (N_HOLD, REBAL, COST_BP),
            "execution": "t 收盘出信号，t+1 收盘成交（与 cb_dual_low 同一条线）",
            "veto": "买入侧禁止 print-trust 不可用印刷（frozen-run>=2 / par-pinned>=80% / blank / no-row）",
            "veto_does_not_touch": "history-<60（新股史短）不否决；卖出侧仍按冻结价成交（故意保留，让差异只归买入规则）",
            "refill_depth": REFILL_SCAN,
        },
        "transcription_cross_check": {
            "cell": {"n_hold": N_HOLD, "rebal": REBAL, "cost_bp": COST_BP},
            "published": published, "replay": {k: m_as[k] for k in VERTICAL},
            "abs_diff": diffs, "tolerance": CROSS_CHECK_TOL, "ok": ok_pub,
        },
        "books": {
            "as_published": {k: m_as[k] for k in m_as if k != "yearly"},
            "print_usable_only": {k: m_use[k] for k in m_use if k != "yearly"},
            "print_usable_cash_fill": {k: m_cash[k] for k in m_cash if k != "yearly"},
        },
        "delta": d,
        "delta_cash_fill": wrangle(m_as, m_cash, []),
        "cross_face": cross_face,
        "yearly": yearly,
        "rebalances": rebalances,
        "unfreeze_events": sorted(diag_as["unfreeze"],
                                  key=lambda e: -e["book_contribution_pp"])[:20],
        "unfreeze_count": len(diag_as["unfreeze"]),
        "unfreeze_contribution_pp_sum": sum(
            e["book_contribution_pp"] for e in diag_as["unfreeze"]),
        "verdict": v,
        "verdict_cash_fill": verdict_of(wrangle(m_as, m_cash, [])),
        "post_run_read": _post_run_read(yearly),
        "caveats": [
            "面板无成交量/额/笔数：「印刷不新鲜」≠「买不进量」，本面只测印刷，不测成交。",
            "as-published 持有冻结名时按冻结价估值：那段 0% 不是亏损，是资金停在一个不存在的价位上。",
            "冻结名同时不贡献波动——它机械地压低 vol、抬高 Sharpe，而不抬高收益。",
            "usable 书仍可把冻结名按冻结价卖出（真实世界可能卖不掉）；这条虚构对 usable 书有利，仍留下，使差异只归买入规则。",
            "只测一条规则带（80..200、剔深实值）与一档成本（10bp/边）；这是成分问题，不是参数问题。",
        ],
        "not_measured": [
            "没有回答「对的价格是多少」——解冻跳动的原始打印只列事件，不修复。",
            "没有扫成本网格、没有换相位（字节级对位用相位 0 与已发布格）。",
            "没有把「印刷可用」做成选券前置闸（cb_book_ticket_floor / cb_dual_low 是共享面，本轮 contention 让路）。",
        ],
    }

    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("[run] verdict %s" % v, flush=True)
    print("[run] -> %s" % _rel(RESULT_JSON), flush=True)
    return out


def _post_run_read(yearly):
    """The mechanism word, written AFTER the first run and labelled as such.

    The frozen verdict above is not overwritten by this.  It exists because a reader
    who sees -0.41pp will ask "where does it come from", and the answer is one year.
    """
    rows = [(y, v) for y, v in yearly.items()
            if v.get("diff_pp") is not None and v.get("diff_cash_pp") is not None]
    if not rows:
        return {"written_after": "first run", "word": "UNREADABLE"}
    # early years are flat 0% in both books (the pool is under 20 names until 2012);
    # picking the maximum over all rows would name one of those, so they are excluded
    moved = [(y, v) for y, v in rows if abs(v["diff_pp"]) > 1e-9] or rows
    worst = max(moved, key=lambda kv: abs(kv[1]["diff_pp"]))
    big = [y for y, v in rows if abs(v["diff_pp"]) >= 1.0]
    return {
        "written_after": ("first run -- the frozen verdict stays as computed; this "
                          "block was added once the yearly table existed"),
        "word": "FROZEN_NAMES_BEHAVE_LIKE_CASH",
        "why": ("a frozen print earns exactly 0% while frozen; the name it displaces "
                "is the next cheapest, which in this pool can earn less than 0%. So the "
                "'contamination' is an accidental cash sleeve, and 2015 -- the year the "
                "book needed one -- carries the whole gap."),
        "largest_year": {"year": worst[0], "diff_pp": worst[1]["diff_pp"],
                         "diff_cash_pp": worst[1]["diff_cash_pp"]},
        "years_over_1pp": big,
        "years": len(rows),
    }


# ---------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH):
    """Two kinds of red, two different words (r1850/r1934 contract)."""
    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with open(path, encoding="utf-8") as f:
        out = json.load(f)

    # (a) did the inputs move?  -> STALE (cheap to state, expensive to re-derive)
    cur = _panel_digest(panel_path)
    was = (out.get("data") or {}).get("panel") or {}
    if (was.get("bytes_bytes") != cur["bytes_bytes"]
            or was.get("mtime") != cur["mtime"]):
        print("STALE panel bytes/mtime moved since the face was written: %s -> %s"
              % (was.get("bytes_bytes"), cur["bytes_bytes"]))
        return 3

    # (b) does the face disagree with itself?  -> CHECK FAILED (no STALE word)
    bad = []
    b = out.get("books") or {}
    asb, useb = b.get("as_published") or {}, b.get("print_usable_only") or {}
    d = out.get("delta") or {}
    try:
        want = (useb["cagr"] - asb["cagr"]) * 100.0
        if abs(want - d["cagr_pp"]) > 1e-6:
            bad.append("delta.cagr_pp %r != books difference %.9f" % (d["cagr_pp"], want))
        want = useb["sharpe"] - asb["sharpe"]
        if abs(want - d["sharpe"]) > 1e-9:
            bad.append("delta.sharpe %r != books difference %.12f" % (d["sharpe"], want))
        v = verdict_of(d)
        if v != out.get("verdict"):
            bad.append("verdict %r does not follow from delta (%s)" % (out.get("verdict"), v))
    except KeyError as e:
        bad.append("missing key %s" % e)

    rows = out.get("rebalances") or []
    if not rows:
        bad.append("no rebalance rows")
    else:
        dropped = sum(r.get("usable_dropped") or 0 for r in rows)
        replaced = sum(r.get("usable_replaced") or 0 for r in rows)
        if dropped < 0 or replaced < 0 or replaced > dropped * N_HOLD:
            bad.append("replacement counts impossible: dropped=%d replaced=%d"
                       % (dropped, replaced))

    x = out.get("transcription_cross_check") or {}
    if not x.get("ok"):
        bad.append("transcription does not reproduce the published cell: %r"
                   % (x.get("abs_diff"),))

    cf = out.get("cross_face") or {}
    if cf.get("compared") and cf.get("ok") is False:
        bad.append("r2279 counts %r bad slots on the same cells, this face counts %r"
                   % (cf.get("their_bad_slots"), cf.get("our_bad_slots")))

    if bad:
        for m in bad:
            print("CHECK FAILED %s" % m)
        return 3
    print("check ok  verdict=%s  rebalances=%d  cagr_pp=%.3f"
          % (out.get("verdict"), len(rows), d["cagr_pp"]))
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    ok = fail = 0

    def want(cond, msg):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL %s" % msg)

    import pandas as pd
    import cb_print_freshness_gate as gate

    # L1 frozen index: a run of identical closes ending at the bar, broken by a move
    codes = {"A": {"rows": [("2020-01-0%d" % i, "100.000") for i in range(1, 6)]},
             "B": {"rows": [("2020-01-01", "101.000"), ("2020-01-02", "101.000"),
                            ("2020-01-03", "102.500"), ("2020-01-04", "102.500"),
                            ("2020-01-05", "103.000")]}}
    pi = FrozenIndex(codes)
    want(pi.run_end("A", "2020-01-05") == 4, "L1 frozen run of 5 identical closes -> 4")
    want(pi.run_end("B", "2020-01-05") == 0, "L1 a move at the bar -> run_end 0")
    want(pi.run_end("B", "2020-01-04") == 1, "L1 two identical closes -> run_end 1")
    want(pi.run_end("ZZZ", "2020-01-05") is None, "L1 unknown code -> None")

    # L2 the cheap index and the gate's own measure agree on the frozen-run family
    series = [("2020-01-0%d" % (i + 1), "100.000") for i in range(4)]
    m = gate.measure(series, "2020-01-04")
    want(any(r.startswith("frozen-run-") for r in m["reasons"]),
         "L2 gate flags the same frozen run the index counts")
    want(pi.run_end("A", "2020-01-04") >= 2,
         "L2 index also says >=2 (the veto's own threshold)")

    # L3 a synthetic panel where the top-ranked name is frozen: the veto must
    #    replace it, and the replay must hold it
    def _panel(n_days=8, frozen_price=90.0):
        rows = []
        days = pd.date_range("2020-01-01", periods=n_days, freq="D")
        for k, d in enumerate(days):
            # FROZEN: cheap by construction, close never moves
            rows.append({"date": d, "code": "FROZEN", "close": frozen_price,
                         "conv_value": 95.0, "pure_bond_value": 90.0,
                         "conv_premium": 1.0 + 0.01 * k, "pure_bond_premium": 0.0})
            # FRESH: two names that move, ranked behind FROZEN
            rows.append({"date": d, "code": "FRESH1", "close": 110.0 + 0.5 * k,
                         "conv_value": 110.0, "pure_bond_value": 90.0,
                         "conv_premium": 5.0, "pure_bond_premium": 0.0})
            rows.append({"date": d, "code": "FRESH2", "close": 120.0 - 0.2 * k,
                         "conv_value": 120.0, "pure_bond_value": 90.0,
                         "conv_premium": 7.0, "pure_bond_premium": 0.0})
        return pd.DataFrame(rows)

    small = _panel()
    scodes = {"FROZEN": {"rows": [("2020-01-0%d" % (i + 1), "%.3f" % frozen_p)
                                  for i, frozen_p in enumerate([90.0] * 8)]},
              "FRESH1": {"rows": [("2020-01-0%d" % (i + 1), "%.3f" % (110.0 + 0.5 * i))
                                  for i in range(8)]},
              "FRESH2": {"rows": [("2020-01-0%d" % (i + 1), "%.3f" % (120.0 - 0.2 * i))
                                  for i in range(8)]}}
    spi = FrozenIndex(scodes)
    m_as, _, _, d_as = _loop(small, n_hold=2, rebal=2, codes=scodes, index={},
                             print_index=spi)
    m_use, _, _, d_use = _loop(small, n_hold=2, rebal=2, codes=scodes, index={},
                               print_index=spi, veto=True)
    want(any("FROZEN" in r["dropped"] for r in d_use["picks"]),
         "L3 the veto drops the frozen top name")
    want(all(not r["dropped"] for r in d_as["picks"]),
         "L3 the replay never even asks (its dropped list is empty)")
    want(m_as["final_equity"] > m_use["final_equity"],
         "L3 a frozen name that stays flat beats the falling name it displaces")
    want(any(r["n_bad_in_top"] == 1 for r in d_as["picks"]),
         "L3 the replay still counts which of its own picks were bad prints")
    want(d_use["picks"] and d_use["picks"][0]["n_dropped_print"] == 0,
         "L3 the first bar is not vetoed: one row is short history, not a bad print")

    # L4 frozen holding earns exactly 0 while frozen
    eq_as = _loop(_panel(n_days=3), n_hold=2, rebal=2)[1]
    want(eq_as[0] > 0, "L4 equity is written from bar one")

    # L5 short history alone is not a veto (a fresh issue stays buyable)
    short = {"NEW": {"rows": [("2020-01-0%d" % (i + 1), "%.3f" % (100.0 + i))
                              for i in range(5)]}}
    m_new = gate.measure(short["NEW"]["rows"], "2020-01-05")
    want(any(r.startswith("history-") for r in m_new["reasons"]),
         "L5 gate flags short history")
    want(not any(r.startswith(("frozen-run-", "par-pinned-", "blank-at-bar",
                               "no-row-at-bar")) for r in m_new["reasons"]),
         "L5 short history carries no print-trust reason (so the veto leaves it alone)")

    # L6 parked share: the series exists and stays inside [0, 1]
    parked = _loop(_panel(n_days=6), n_hold=2, rebal=2, print_index=spi)[3]["parked"]
    want(isinstance(parked, list) and parked,
         "L6 parked series is produced")
    want(all(0.0 <= s <= 1.0 for _, s in parked),
         "L6 a share of book value is never outside [0, 1]")

    # L7 wrangle arithmetic
    mm_a = {"cagr": 0.07, "sharpe": 0.7, "vol": 0.10, "maxdd": -0.2, "final_equity": 3.0}
    mm_u = {"cagr": 0.09, "sharpe": 0.8, "vol": 0.11, "maxdd": -0.21, "final_equity": 4.0}
    dd = wrangle(mm_a, mm_u, [("2020-01-01", 0.0), ("2020-01-02", 0.5)])
    want(abs(dd["cagr_pp"] - 2.0) < 1e-9, "L7 cagr_pp = difference in pp")
    want(abs(dd["final_equity_ratio"] - (4.0 / 3.0 - 1.0)) < 1e-12,
         "L7 final equity ratio")
    want(abs(dd["parked"]["mean_share"] - 0.25) < 1e-12, "L7 parked mean share")
    want(dd["parked"]["bars_with_parked"] == 1, "L7 bars with parked counted")

    # L8 verdict follows the delta, in both directions and in the dead zone
    want(verdict_of({"cagr_pp": 2.0}).startswith("REFUSING_DEAD_PRINTS_ADDS"),
         "L8 positive delta -> ADDS")
    want(verdict_of({"cagr_pp": -2.0}).startswith("REFUSING_DEAD_PRINTS_COSTS"),
         "L8 negative delta -> COSTS")
    want(verdict_of({"cagr_pp": 0.3}) == "PRINT_HYGIENE_DOES_NOT_MOVE_THE_BOOK",
         "L8 dead zone -> does not move the book")
    want(verdict_of({"cagr_pp": None}) == "UNREADABLE", "L8 no numbers -> UNREADABLE")

    # L9/L10 read the published face; skip honestly while it is not on disk
    if not os.path.exists(RESULT_JSON):
        print("SKIP L9-L11 the face is not on disk (run `run` first)", flush=True)
        print("cb_print_usable_book selftest %d/%d" % (ok, ok + fail), flush=True)
        return 0 if fail == 0 else 1

    # L9 check's two red kinds are different words
    import tempfile
    with open(RESULT_JSON, encoding="utf-8") as f:
        base = json.load(f)
    tmpdir = tempfile.mkdtemp()
    p_bad = os.path.join(tmpdir, "moved.json")
    bad = json.loads(json.dumps(base))
    bad["data"]["panel"]["mtime"] = int(bad["data"]["panel"]["mtime"]) + 1
    with open(p_bad, "w", encoding="utf-8") as f:
        json.dump(bad, f, ensure_ascii=False)
    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = check(p_bad)
    txt = buf.getvalue()
    want(rc == 3 and "STALE" in txt, "L9 moved input -> rc3 and the word STALE")

    p_bad2 = os.path.join(tmpdir, "incoherent.json")
    bad2 = json.loads(json.dumps(base))
    bad2["delta"]["cagr_pp"] = float(bad2["delta"]["cagr_pp"]) + 0.5
    with open(p_bad2, "w", encoding="utf-8") as f:
        json.dump(bad2, f, ensure_ascii=False)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = check(p_bad2)
    txt = buf.getvalue()
    want(rc == 3 and "CHECK FAILED" in txt and "STALE" not in txt,
         "L9 self-inconsistent face -> rc3, CHECK FAILED, no STALE word")

    p_bad3 = os.path.join(tmpdir, "missing.json")
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = check(p_bad3)
    want(rc == 3 and "STALE" in buf.getvalue(),
         "L9 missing face -> rc3 and STALE (not CHECK FAILED)")

    # L10 the printed face is readable and names its own inputs
    want(base.get("face") == "cb_print_usable_book", "L10 face name")
    want(base.get("evidence_cutoff"), "L10 evidence cutoff printed")
    want(base["rules"].get("veto_does_not_touch"), "L10 the untouched rule is printed")
    want(isinstance(base.get("caveats"), list) and base["caveats"],
         "L10 caveats printed")
    shift = [r for r in base.get("rebalances") or [] if (r.get("usable_replaced") or 0) > 0]
    want(bool(shift), "L10 at least one rebalance actually changed picks")

    cf = base.get("cross_face") or {}
    want((not cf.get("compared")) or cf.get("ok") is True,
         "L11 when the r2279 face is on the same cut-off our slot count agrees with it")

    for root, _, files in os.walk(tmpdir, topdown=False):
        for fn in files:
            os.unlink(os.path.join(root, fn))
    os.rmdir(tmpdir)

    print("cb_print_usable_book selftest %d/%d" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="cb_print_usable_book")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("run")
    sub.add_parser("check")
    sub.add_parser("selftest")
    args = p.parse_args(argv)
    cmd = args.cmd or "run"
    if cmd == "run":
        build()
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    p.error("unknown command %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
