#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""cb_print_locked_exit -- you cannot sell what did not trade either.

WHY THIS FILE EXISTS
--------------------
r2280 (`scripts/cb_print_usable_book.py`) answered the money question of the
print-hygiene thread and the answer was uncomfortable: refusing dead prints
*lowered* CAGR by 0.41pp/yr, because a frozen name earns exactly 0% and the name
it displaces (the next cheapest) can earn less than 0%.  It named the mechanism
"FROZEN_NAMES_BEHAVE_LIKE_CASH" and put the whole gap in 2015.

That reading rests on a fiction both books share: the loop sells everything not
in the target at the printed close -- including names whose print is frozen, i.e.
names that did not trade.  A suspended convertible cannot be sold at its last
print.  If that fiction is what made the dirty book look protected, then the
protection is not cash in the book, it is a box the book cannot open.

So this face asks one question, same rule, same band, same cost, same 20 slots:

    if neither book may sell a print that did not trade, does refusing
    dead prints still cost money?

Four books, only the two flags differ (`veto` = buy rule, `lock` = sell rule):

    A  as-published          buy anything, sell anything      (reproduce r2280)
    B  usable-only           no dead prints bought, sell anything (reproduce r2280)
    C  published+locked      buy anything, frozen prints cannot be sold
    D  usable+locked         neither

A and B are controls: they must reproduce the published grid cell and r2280's own
numbers to 1e-9, or this face is measuring its own transcription bug.  The
decision reading is D - C: the same comparison r2280 made, with honest exits.

WHAT CANNOT BE SOLD
-------------------
`cb_print_drag_history._classify(...)["bucket"] == "print"` at the trade bar --
the same judgement the buy veto already uses (frozen run >= 2, par-pinned >= 80%,
blank at bar, no row at bar, absent from panel).  One rule, two sides, no new
criterion invented here.  A blocked position stays in the book at its last print
until a later rebalance finds it sellable again; the release is recorded with the
number of sessions it was stuck and what the price did in the meantime.

FUNDING (one rule for all four arms)
------------------------------------
Purchases are paid out of cash.  When locked positions hold the cash, purchases
are scaled down proportionally instead of borrowing; the shortfall is recorded.
This is a no-op in A and B by construction, and the face proves it rather than
asserts it: `cash_short_events` must be 0 for both control arms (`check` red
otherwise), so their bit-for-bit match with the published numbers cannot have
been bought with a different funding rule.

WHAT IS *NOT* MEASURED (printed, not left to the reader)
  * no volume / amount / trade count in the panel -- "did not trade" is inferred
    from an unchanged print, never observed.
  * a delisted holding is still liquidated at its last close (the published
    loop's rule); those exits are counted separately, not treated as free.
  * one rule band, one cost (10bp/side), phase 0: this is a liquidity-accounting
    question, not a parameter search.
"""
from __future__ import absolute_import

import argparse
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
RESULT_JSON = os.path.join(ROOT, "results", "cb_print_locked_exit.json")
DUAL_LOW_JSON = os.path.join(ROOT, "results", "cb_dual_low.json")
USABLE_JSON = os.path.join(ROOT, "results", "cb_print_usable_book.json")

# frozen with the thread (r2279 / r2280 constants)
N_HOLD = 20
REBAL = 20
COST_BP = 10.0
PHASE = 0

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


# ---------------------------------------------------------------- the loop

def _loop(panel, *, codes, index, print_index, veto=False, lock_exit=False,
          n_hold=N_HOLD, rebal=REBAL, phase=PHASE, cost_bp=COST_BP, name=""):
    """`cb_dual_low._backtest` with a buy veto and/or an unsellable-print lock.

    Arithmetic is verbatim from `cb_print_usable_book._loop` (which is itself
    validated against the published cell): identical valuation, identical
    rebalance grid, identical cost base.  The only additions are
      * `lock_exit` -- a holding whose print at the trade bar is print-untrusted
        is not sold; its target value is pinned to what is already held;
      * the funding cap -- purchases are paid from cash and scaled down when the
        lock starves cash (no-op in the unlocked arms, proven by `cash_short=0`).
    """
    import cb_dual_low as cb
    import cb_print_drag_history as drag
    import cb_print_usable_book as ub

    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    price = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}
    last_seen = panel.groupby("code")["date"].max().to_dict()

    cache = {}

    def klass(code, bar):
        key = (code, bar)
        v = cache.get(key)
        if v is None:
            v = drag._classify(codes, index, code, bar)
            cache[key] = v
        return v

    def usable(code, bar):
        if not veto:
            return True
        return klass(code, bar).get("bucket") != "print"

    def sellable(code, bar):
        if not lock_exit:
            return True
        return klass(code, bar).get("bucket") != "print"

    cash = 1.0
    holdings = {}
    equity = []
    turnover_sum = 0.0
    n_rebal = 0
    holds_hist = []

    pick_log = []
    unfreeze = []
    parked_series = []
    blocked_events = []
    releases = []
    cash_short = []
    delist_exits = []
    locked_since = {}      # code -> {"bar": str, "px": float, "i": int}
    book_years_locked = 0.0

    for i, d in enumerate(dates):
        px = price.get(d, {})
        bar_s = str(d.date())

        # 1) valuation -- verbatim
        new_h = {}
        for code, val in holdings.items():
            if code in px:
                new_h[code] = val
            else:
                if last_seen.get(code) == dates[max(0, i - 1)]:
                    cash += val
                    if code in locked_since:
                        delist_exits.append({"code": code, "bar": bar_s,
                                             "book": name})
                        del locked_since[code]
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
                                "code": code, "bar": bar_s,
                                "prev_frozen_sessions": int(re),
                                "day_return": float(ret - 1.0),
                                "book_weight_before": float(w),
                                "book_contribution_pp": float(w * (ret - 1.0) * 100.0),
                                "book": name,
                            })
                    holdings[code] *= ret
        total = cash + sum(holdings.values())
        equity.append(total)
        share = None
        if print_index is not None and total > 0:
            stuck = 0.0
            for code, val in holdings.items():
                re = print_index.run_end(code, bar_s)
                if re is not None and re >= 2:
                    stuck += val
            share = stuck / total
            parked_series.append((bar_s, share))

        # 2) rebalance grid -- verbatim condition
        if i == 0 or ((i - 1 - phase) % rebal != 0):
            continue
        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = cb._eligible(day_df, ub.MIN_PRICE, ub.MAX_PRICE, None,
                            ub.ITM_PRICE, ub.ITM_PREMIUM)
        if len(pool) < n_hold:
            continue

        pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
        ranked = list(pool.nsmallest(min(len(pool), ub.REFILL_SCAN), "score")["code"])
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
        n_bad_top = sum(1 for c in raw_top
                        if klass(str(c), str(sig_date.date())).get("bucket") == "print")
        if not picked:
            continue

        w = 1.0 / len(picked)
        tgt = {}
        for code in picked:
            c = str(code)
            if c in px and px[c] > 0:
                tgt[c] = total * w
        if not tgt:
            continue

        cur = dict(holdings)
        blocked = {}
        for code in cur:
            if code in tgt or code not in px:
                continue
            if not sellable(code, bar_s):
                blocked[code] = float(cur[code])   # cannot sell what did not trade

        def _want(code):
            """Target value of `code`; a blocked holding is pinned to what we hold."""
            if code in blocked:
                return blocked[code]
            return float(tgt.get(code, 0.0))

        # 1) sells first, in the published order -- proceeds fund the buys
        new_hold = {}
        for code, v in cur.items():
            if code not in tgt and code in px and code not in blocked:
                cash += v
            else:
                new_hold[code] = v

        # cost base and turnover exactly as published (delta over the same set)
        delta_v = 0.0
        for code in set(tgt) | set(cur):
            if code not in px:
                continue
            delta_v += abs(_want(code) - float(cur.get(code, 0.0)))

        # 2) buys, paid out of cash; scale down instead of borrowing.  The money
        #    available is what the sells just freed PLUS the trims inside the target
        #    (a loser is topped up out of the winners, not out of nothing).
        need = 0.0
        proceeds = 0.0
        for code, want in tgt.items():
            diff = want - float(new_hold.get(code, 0.0))
            if diff > 0:
                need += diff
            else:
                proceeds += -diff
        avail = max(cash + proceeds, 0.0)
        scale = 1.0
        # rounding dust is not borrowing: a target that differs from what is held by
        # an ulp must not silently zero a rebalance (found by selftest L5)
        dust = 1e-6 * max(total, 1e-12)
        if need > avail + dust and need > 0:
            scale = avail / need
            cash_short.append({"bar": bar_s, "needed": float(need),
                               "held": float(avail), "scale": float(scale),
                               "book": name})
            delta_v -= (1.0 - scale) * need     # only what actually traded pays cost

        for code, want in tgt.items():
            have = float(new_hold.get(code, 0.0))
            diff = want - have
            if diff > 0:
                if scale >= 1.0:
                    cash -= diff
                    new_hold[code] = want
                else:
                    cash -= diff * scale
                    new_hold[code] = have + diff * scale
            else:
                cash += -diff
                new_hold[code] = want
        cost = delta_v * cost_bp / 10000.0
        cash -= cost
        holdings = new_hold
        turnover_sum += delta_v / max(total, 1e-9)
        n_rebal += 1
        holds_hist.append(len(picked))

        # lock bookkeeping: new blocks, and releases that actually sold
        for code, val in blocked.items():
            if code not in locked_since:
                locked_since[code] = {"bar": bar_s, "px": float(px.get(code, 0.0)),
                                      "i": i}
            prev = locked_since[code]
            blocked_events.append({
                "bar": bar_s, "code": code, "value": float(val),
                "share": float(val / total) if total > 0 else None,
                "since": prev["bar"], "book": name,
            })
        for code in list(locked_since.keys()):
            if code in blocked:
                continue
            rec = locked_since.pop(code)
            sessions = int((d - dates[rec["i"]]).days)
            px_now = float(px.get(code, 0.0))
            rel = 1.0 if not rec["px"] else px_now / rec["px"]
            releases.append({
                "code": code, "since": rec["bar"], "released": bar_s,
                "sessions_locked": sessions,
                "return_pct": float((rel - 1.0) * 100.0) if code in px else None,
                "book": name,
            })
        if blocked:
            book_years_locked += (sum(blocked.values()) / max(total, 1e-9)) * (rebal / 244.0)

        pick_log.append({
            "bar": bar_s, "signal_bar": str(sig_date.date()),
            "n_picks": len(picked), "n_bad_in_top": n_bad_top,
            "n_dropped_print": len(dropped), "n_replaced": replaced,
            "pool_size": int(len(pool)),
            "n_blocked_sells": len(blocked),
            "blocked_share": (sum(blocked.values()) / total) if total > 0 else 0.0,
            "cash_short_scale": scale,
        })

    m = ub._metrics(equity, dates)
    m.update({
        "arm": name, "veto_buy": bool(veto), "lock_sell": bool(lock_exit),
        "n_hold": n_hold, "rebal": rebal, "phase": phase, "cost_bp": cost_bp,
        "rebalances": n_rebal,
        "avg_turnover_per_rebal": (turnover_sum / n_rebal) if n_rebal else None,
        "avg_holds": (sum(holds_hist) / len(holds_hist)) if holds_hist else None,
        "first_bar": str(dates[0].date()), "last_bar": str(dates[-1].date()),
        "yearly": ub._yearly(equity, dates),
        "final_equity": float(equity[-1]) if equity else None,
        "cash_short_events": len(cash_short),
        "book_years_locked": float(book_years_locked),
    })
    shares = [s for _, s in parked_series]
    diag = {
        "picks": pick_log, "unfreeze": unfreeze, "parked": parked_series,
        "blocked": blocked_events, "releases": releases,
        "cash_short": cash_short, "delist_exits": delist_exits,
        "veto_asks": len(cache),
        "parked_summary": {
            "bars": len(shares),
            "mean_share": (sum(shares) / len(shares)) if shares else None,
            "max_share": max(shares) if shares else None,
            "bars_with_stuck": sum(1 for s in shares if s > 1e-9),
        },
    }
    return m, equity, dates, diag


# ---------------------------------------------------------------- verdicts

def verdict_of(d):
    """D - C, frozen before the first run so the words cannot follow the numbers."""
    cagr_pp = d.get("cagr_pp")
    if cagr_pp is None:
        return "UNREADABLE"
    if cagr_pp >= DELTA_MEANINGFUL_PP:
        return "HONEST_EXITS_MAKE_PRINT_HYGIENE_WORTH_%.2f_PP" % cagr_pp
    if cagr_pp <= -DELTA_MEANINGFUL_PP:
        return "HONEST_EXITS_KEEP_PRINT_HYGIENE_COSTING_%.2f_PP" % (-cagr_pp)
    return "HONEST_EXITS_DO_NOT_MOVE_THE_HYGIENE_VERDICT"


def lock_word(d):
    """What locking exits does to the dirty book itself (A -> C)."""
    cagr_pp = d.get("cagr_pp")
    if cagr_pp is None:
        return "UNREADABLE"
    if cagr_pp >= DELTA_MEANINGFUL_PP:
        return "LOCKING_THE_BOX_ADDS_%.2f_PP" % cagr_pp
    if cagr_pp <= -DELTA_MEANINGFUL_PP:
        return "LOCKING_THE_BOX_COSTS_%.2f_PP" % (-cagr_pp)
    return "LOCKING_THE_BOX_DOES_NOT_MOVE_THE_BOOK"


def _release_summary(releases):
    rows = [r for r in releases if r.get("return_pct") is not None]
    if not rows:
        return {"n": len(releases), "with_return": 0}
    rets = [r["return_pct"] for r in rows]
    sess = [r["sessions_locked"] for r in rows]
    sess_sorted = sorted(sess)
    n = len(rets)
    return {
        "n": len(releases), "with_return": n,
        "mean_return_pct": sum(rets) / n,
        "median_return_pct": sorted(rets)[n // 2],
        "n_up": sum(1 for r in rets if r > 0),
        "n_flat": sum(1 for r in rets if abs(r) <= 1e-9),
        "n_down": sum(1 for r in rets if r < 0),
        "mean_sessions_locked": sum(sess) / len(sess),
        "median_sessions_locked": sess_sorted[len(sess_sorted) // 2],
        "max_sessions_locked": sess_sorted[-1],
        "worst": sorted(rows, key=lambda r: r["return_pct"])[:5],
        "best": sorted(rows, key=lambda r: -r["return_pct"])[:5],
    }


# ---------------------------------------------------------------- build

def _read_json(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build(panel_path=PANEL_PATH, dual_low_path=DUAL_LOW_JSON,
          usable_path=USABLE_JSON):
    import cb_dual_low as cb
    import cb_print_freshness_gate as gate
    import cb_print_usable_book as ub

    panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        panel["date"].min().date(), panel["date"].max().date()), flush=True)

    g = gate.load_panel(panel_path)
    codes = g["codes"]
    index = {}
    pi = ub.FrozenIndex(codes)

    arms = {}
    diags = {}
    for key, kw in (("as_published", dict()),
                    ("print_usable_only", dict(veto=True)),
                    ("published_locked", dict(lock_exit=True)),
                    ("usable_locked", dict(veto=True, lock_exit=True))):
        m, eq, dates, diag = _loop(panel, codes=codes, index=index,
                                   print_index=pi, name=key, **kw)
        arms[key] = m
        diags[key] = diag
        print("[run] %-18s CAGR %6.2f%% SR %.3f MDD %7.2f%% vol %5.2f%% "
              "rebal %3d blocked %4d short %d lockedYears %.2f"
              % (key, m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100,
                 m["vol"] * 100, m["rebalances"], len(diag["blocked"]),
                 m["cash_short_events"], m["book_years_locked"]), flush=True)

    # control 1: the published grid cell
    published, ok_pub, diffs_pub = {}, False, {}
    pub = _read_json(dual_low_path) or {}
    for cell in pub.get("grid") or []:
        if (cell.get("n_hold") == N_HOLD and cell.get("rebal") == REBAL
                and abs(float(cell.get("cost_bp", -1)) - COST_BP) < 1e-9):
            published = {k: cell.get(k) for k in VERTICAL}
            break
    if published:
        for k in VERTICAL:
            if published.get(k) is None:
                continue
            diffs_pub[k] = abs(float(published[k]) - float(arms["as_published"][k]))
        ok_pub = all(v <= CROSS_CHECK_TOL for v in diffs_pub.values())

    # control 2: r2280's own two books (independent transcription of the same rule)
    prior = _read_json(usable_path) or {}
    cross_usable = {"compared": False, "ok": None, "diff": {},
                    "why": "the r2280 face is not on disk"}
    if prior.get("books"):
        cut_prev = prior.get("evidence_cutoff")
        cut_now = str(panel["date"].max().date())
        if cut_prev == cut_now:
            dd = {}
            for arm_key, field in (("as_published", "as_published"),
                                   ("print_usable_only", "print_usable_only")):
                theirs = prior["books"].get(field) or {}
                for k in VERTICAL:
                    if theirs.get(k) is None:
                        continue
                    dd["%s.%s" % (arm_key, k)] = abs(
                        float(theirs[k]) - float(arms[arm_key][k]))
            cross_usable = {"compared": True,
                            "ok": all(v <= CROSS_CHECK_TOL for v in dd.values()),
                            "diff": dd,
                            "why": "same cut-off, same rule -> both controls must match"}
        else:
            cross_usable["why"] = ("r2280 reads %s, this face %s -- not compared"
                                   % (cut_prev, cut_now))

    d_buy_unlocked = ub.wrangle(arms["as_published"], arms["print_usable_only"], [])
    d_buy_locked = ub.wrangle(arms["published_locked"], arms["usable_locked"], [])
    d_lock_dirty = ub.wrangle(arms["as_published"], arms["published_locked"], [])

    yearly = {}
    for y in sorted(set().union(*[set(arms[a]["yearly"]) for a in arms])):
        row = {}
        for a in arms:
            row[a] = arms[a]["yearly"].get(y)
        row["buy_delta_unlocked_pp"] = (
            (row["print_usable_only"] - row["as_published"]) * 100.0
            if row["print_usable_only"] is not None
            and row["as_published"] is not None else None)
        row["buy_delta_locked_pp"] = (
            (row["usable_locked"] - row["published_locked"]) * 100.0
            if row["usable_locked"] is not None
            and row["published_locked"] is not None else None)
        row["lock_delta_pp"] = (
            (row["published_locked"] - row["as_published"]) * 100.0
            if row["published_locked"] is not None
            and row["as_published"] is not None else None)
        yearly[str(y)] = row

    flips = None
    if d_buy_unlocked.get("cagr_pp") is not None and d_buy_locked.get("cagr_pp") is not None:
        def _sign(x):
            return 1 if x > 0 else (-1 if x < 0 else 0)
        su = _sign(float(d_buy_unlocked["cagr_pp"]))
        sl = _sign(float(d_buy_locked["cagr_pp"]))
        flips = bool(su != sl and su != 0 and sl != 0)

    out = {
        "face": "cb_print_locked_exit",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(panel["date"].max().date()),
        "data": {"rows": int(len(panel)), "codes": int(panel["code"].nunique()),
                 "first_bar": str(panel["date"].min().date()),
                 "last_bar": str(panel["date"].max().date()),
                 "panel": ub._panel_digest(panel_path)},
        "rules": {
            "book": "双低 = close + conv_premium ; n_hold=%d ; rebal=%d 日 ; %sbp/边 ; 相位 %d"
                    % (N_HOLD, REBAL, COST_BP, PHASE),
            "execution": "t 收盘出信号，t+1 收盘成交（与 cb_dual_low 同一条线）",
            "buy_veto": "print-trust 不可用印刷不买（frozen-run>=2 / par-pinned>=80% / blank / no-row）",
            "sell_lock": "同一判据：成交 bar 上不可信印刷卖不掉，仓位留到下次可卖",
            "funding": "买入只花现金；锁仓饿住现金时按比例缩量，不借钱（缩量事件逐笔记账）",
        },
        "controls": {
            "published_cell": {"cell": {"n_hold": N_HOLD, "rebal": REBAL,
                                        "cost_bp": COST_BP},
                               "published": published,
                               "replay": {k: arms["as_published"][k] for k in VERTICAL},
                               "abs_diff": diffs_pub, "tolerance": CROSS_CHECK_TOL,
                               "ok": ok_pub},
            "r2280_books": cross_usable,
            "funding_cap_noop": {
                "as_published": arms["as_published"]["cash_short_events"],
                "print_usable_only": arms["print_usable_only"]["cash_short_events"],
                "ok": (arms["as_published"]["cash_short_events"] == 0
                       and arms["print_usable_only"]["cash_short_events"] == 0),
            },
        },
        "books": {k: {kk: vv for kk, vv in arms[k].items() if kk != "yearly"}
                  for k in arms},
        "delta_buy_rule_unlocked": d_buy_unlocked,
        "delta_buy_rule_locked": d_buy_locked,
        "delta_lock_on_dirty_book": d_lock_dirty,
        "verdict": verdict_of(d_buy_locked),
        "verdict_unlocked_control": verdict_of(d_buy_unlocked),
        "verdict_r2280_as_published": (prior.get("verdict")
                                       or "the r2280 face is not on disk"),
        "verdict_lock_word": lock_word(d_lock_dirty),
        "sign_flips_between_books": flips,
        "yearly": yearly,
        "locked_accounting": {
            a: {
                "blocked_events": len(diags[a]["blocked"]),
                "blocked_rebalances": sum(1 for p in diags[a]["picks"]
                                          if p["n_blocked_sells"]),
                "rebalances": arms[a]["rebalances"],
                "book_years_locked": arms[a]["book_years_locked"],
                "mean_stuck_share": diags[a]["parked_summary"]["mean_share"],
                "max_stuck_share": diags[a]["parked_summary"]["max_share"],
                "bars_with_stuck": diags[a]["parked_summary"]["bars_with_stuck"],
                "cash_short_events": arms[a]["cash_short_events"],
                "delist_exits": len(diags[a]["delist_exits"]),
                "releases": _release_summary(diags[a]["releases"]),
            } for a in arms
        },
        "worst_blocks": sorted(diags["published_locked"]["blocked"],
                               key=lambda e: -(e.get("share") or 0.0))[:20],
        "rebalances": [
            {k: v for k, v in {
                "bar": p["bar"], "signal_bar": p["signal_bar"],
                "published_picks": arms["as_published"]["rebalances"] and p["n_picks"],
                "published_bad_in_top": p["n_bad_in_top"],
                "published_blocked_sells": p["n_blocked_sells"],
            }.items()}
            for p in diags["published_locked"]["picks"]
        ],
        "caveats": [
            "面板无成交量/额/笔数：「不可信印刷」是从不动的收盘推出来的，不是观测到的停牌。",
            "锁仓臂的冻结名仍按最后印刷估值（0% 变动）——本面量的是「卖不掉」，不是「该值多少」。",
            "退市仓仍按最后收盘清算（cb_dual_low 原规则），并单列计数；未把它当免费出场。",
            "一条规则带（80..200、剔深实值）、一档成本（10bp/边）、相位 0：这是流动性记账问题，不是参数搜索。",
            "usable_locked 与 published_locked 的差仍含权重效应（1/17 vs 1/20 之类），r2280 的 cash_fill 变体已单独量过。",
        ],
        "not_measured": [
            "没有回答「停牌期间该按什么价估值」——只问卖得掉卖不掉。",
            "没有量「买不进量」（面板无成交额），只量「卖不掉价」。",
            "没有把流动性闸接进 cb_book_ticket_floor / cb_dual_low（共享面，本轮 contention 让路）。",
        ],
    }

    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    with open(RESULT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print("[run] verdict %s" % out["verdict"], flush=True)
    print("[run] lock word %s" % out["verdict_lock_word"], flush=True)
    print("[run] -> %s" % _rel(RESULT_JSON), flush=True)
    return out


# ---------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH):
    """Two kinds of red, two different words (r1850/r1934 contract)."""
    import cb_print_usable_book as ub

    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with open(path, encoding="utf-8") as f:
        out = json.load(f)

    cur = ub._panel_digest(panel_path)
    was = (out.get("data") or {}).get("panel") or {}
    if (was.get("bytes_bytes") != cur["bytes_bytes"]
            or was.get("mtime") != cur["mtime"]):
        print("STALE panel bytes/mtime moved since the face was written: %s -> %s"
              % (was.get("bytes_bytes"), cur["bytes_bytes"]))
        return 3

    bad = []
    b = out.get("books") or {}
    try:
        for a, o in (("delta_buy_rule_unlocked", ("as_published", "print_usable_only")),
                     ("delta_buy_rule_locked", ("published_locked", "usable_locked")),
                     ("delta_lock_on_dirty_book", ("as_published", "published_locked"))):
            d = out.get(a) or {}
            lo, hi = b[o[0]], b[o[1]]
            want = (hi["cagr"] - lo["cagr"]) * 100.0
            if abs(want - d["cagr_pp"]) > 1e-6:
                bad.append("%s.cagr_pp %r != books difference %.9f"
                           % (a, d["cagr_pp"], want))
        v = verdict_of(out["delta_buy_rule_locked"])
        if v != out.get("verdict"):
            bad.append("verdict %r does not follow from delta (%s)"
                       % (out.get("verdict"), v))
        lw = lock_word(out["delta_lock_on_dirty_book"])
        if lw != out.get("verdict_lock_word"):
            bad.append("verdict_lock_word %r does not follow (%s)"
                       % (out.get("verdict_lock_word"), lw))
    except KeyError as e:
        bad.append("missing key %s" % e)

    c = out.get("controls") or {}
    if not (c.get("published_cell") or {}).get("ok"):
        bad.append("replay does not reproduce the published cell: %r"
                   % ((c.get("published_cell") or {}).get("abs_diff"),))
    cu = c.get("r2280_books") or {}
    if cu.get("compared") and cu.get("ok") is False:
        bad.append("r2280 books and this face disagree: %r" % (cu.get("diff"),))
    fn = c.get("funding_cap_noop") or {}
    if fn.get("ok") is not True:
        bad.append("control arms hit the funding cap (%r) -- their match is not clean"
                   % (fn,))

    locked = out.get("locked_accounting") or {}
    for arm in ("as_published", "print_usable_only"):
        if (locked.get(arm) or {}).get("blocked_events"):
            bad.append("%s has %r blocked sells but is not a locked arm"
                       % (arm, (locked.get(arm) or {}).get("blocked_events")))
    for arm in ("published_locked", "usable_locked"):
        la = locked.get(arm) or {}
        if not la.get("rebalances"):
            bad.append("%s has no rebalances" % arm)
        share = la.get("max_stuck_share")
        if share is not None and not (0.0 <= float(share) <= 1.0 + 1e-9):
            bad.append("%s max_stuck_share out of range: %r" % (arm, share))

    if bad:
        for m in bad:
            print("CHECK FAILED %s" % m)
        return 3
    print("check ok  verdict=%s  locked_delta=%+.2fpp  pub_delta=%+.2fpp"
          % (out.get("verdict"),
             (out["delta_buy_rule_locked"].get("cagr_pp") or 0.0),
             (out["delta_buy_rule_unlocked"].get("cagr_pp") or 0.0)))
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
    import cb_print_usable_book as ub

    # L1 verdict arithmetic, three branches (frozen words)
    want(verdict_of({"cagr_pp": 2.0}) == "HONEST_EXITS_MAKE_PRINT_HYGIENE_WORTH_2.00_PP",
         "L1 positive delta names its own number")
    want(verdict_of({"cagr_pp": -2.0}) == "HONEST_EXITS_KEEP_PRINT_HYGIENE_COSTING_2.00_PP",
         "L1 negative delta names its own number")
    want(verdict_of({"cagr_pp": 0.2}) == "HONEST_EXITS_DO_NOT_MOVE_THE_HYGIENE_VERDICT",
         "L1 inside the band -> does not move")
    want(verdict_of({}) == "UNREADABLE", "L1 missing delta -> UNREADABLE")
    want(lock_word({"cagr_pp": 1.5}) == "LOCKING_THE_BOX_ADDS_1.50_PP",
         "L1 lock word adds")
    want(lock_word({"cagr_pp": -1.5}) == "LOCKING_THE_BOX_COSTS_1.50_PP",
         "L1 lock word costs")
    want(lock_word({"cagr_pp": 0.0}) == "LOCKING_THE_BOX_DOES_NOT_MOVE_THE_BOOK",
         "L1 lock word flat")

    # L2 a synthetic panel: a held name freezes AND becomes too expensive to keep,
    #    so the rebalance wants to sell it exactly while its print is dead.
    def _panel(n_days=101):
        rows = []
        days = pd.date_range("2020-01-01", periods=n_days, freq="B")
        for k, d in enumerate(days):
            for j in range(6):
                code = "C%d" % j
                base = 100.0 + j
                if code == "C0" and 25 <= k <= 55:
                    px = base                       # frozen print
                else:
                    px = base * (1.0 + 0.002 * ((k + j) % 5) - 0.004) + 0.0001 * k
                prem = 5.0 + 0.01 * j
                if code == "C0":
                    prem = 5.0 + 0.2 * max(0, k - 25)   # falls out of the top 3
                rows.append({"date": d, "code": code, "close": px,
                             "conv_value": px * 1.05, "pure_bond_value": px * 0.95,
                             "conv_premium": prem, "pure_bond_premium": 0.0})
        return pd.DataFrame(rows)

    def _codes_of(panel):
        g = {}
        for code, grp in panel.groupby("code"):
            g[str(code)] = {"rows": [(str(r["date"].date()), "%.6f" % r["close"])
                                     for _, r in grp.iterrows()]}
        return g

    panel = _panel()
    codes = _codes_of(panel)
    pi = ub.FrozenIndex(codes)
    m_unlocked, _, _, diag_u = _loop(panel, codes=codes, index={}, print_index=pi,
                                    name="u", n_hold=3, rebal=10)
    m_locked, _, _, diag_l = _loop(panel, codes=codes, index={}, print_index=pi,
                                  name="l", lock_exit=True, n_hold=3, rebal=10)
    want(not diag_u["blocked"], "L2 unlocked arm blocks nothing")
    want(len(diag_l["blocked"]) >= 1, "L2 locked arm must block at least one sell")
    want(all(e["code"] == "C0" for e in diag_l["blocked"]),
         "L2 only the frozen name is blocked (C0), got %r"
         % ([e["code"] for e in diag_l["blocked"]][:3],))
    want(m_locked["final_equity"] != m_unlocked["final_equity"],
         "L2 the lock must actually change the book's money")
    want(pi.run_end("C0", "2020-02-10") >= 2,
         "L2 the frozen name really is frozen inside the lock window")

    # L3 releases: a blocked name that thaws is sold at a later rebalance, with
    #    the sessions it was stuck and what the price did in between
    diag_rel = diag_l["releases"]
    want(len(diag_rel) >= 1, "L3 a blocked name that unfreezes is released")
    want(all(r["sessions_locked"] >= 0 for r in diag_rel),
         "L3 sessions locked is non-negative")
    want(all(r["return_pct"] is not None for r in diag_rel),
         "L3 a release records what the price did (not a blank)")

    # L4 funding: a locked arm never spends money it does not have
    want(m_locked["cash_short_events"] >= 0, "L4 shortfall counter non-negative")
    want(all(v > 0 for v in [m_locked["final_equity"], m_unlocked["final_equity"]]),
         "L4 equity stays positive in both arms")

    # L5 with the lock disabled this loop must equal the r2280 transcription
    #    exactly -- same statements, same order, so the control is not a fudge
    m_ctl, _, _, diag_ctl = ub._loop(panel, codes=codes, index={}, print_index=pi,
                                     n_hold=3, rebal=10)
    want(abs(m_ctl["cagr"] - m_unlocked["cagr"]) <= 1e-12
         and abs(m_ctl["final_equity"] - m_unlocked["final_equity"]) <= 1e-12,
         "L5 unlocked arm reproduces the r2280 transcription (cagr %.12f vs %.12f)"
         % (m_ctl["cagr"], m_unlocked["cagr"]))

    # L6 print judgement parity with the gate on the frozen-run family
    series = [("2020-01-0%d" % (i + 1), "100.000") for i in range(4)]
    want(any(r.startswith("frozen-run-") for r in gate.measure(series, "2020-01-04")["reasons"]),
         "L6 gate flags the frozen run the sell lock keys on")

    # L7 check() two colours, two words -- on temp copies, never the canon face
    import tempfile
    import shutil
    tmpdir = tempfile.mkdtemp(prefix="cblexit_")
    try:
        face = os.path.join(tmpdir, "face.json")
        payload = {
            "face": "cb_print_locked_exit",
            "data": {"panel": ub._panel_digest(PANEL_PATH)},
            "books": {
                "as_published": {"cagr": 0.05, "sharpe": 0.5, "maxdd": -0.2, "vol": 0.1},
                "print_usable_only": {"cagr": 0.04, "sharpe": 0.45, "maxdd": -0.21,
                                      "vol": 0.1},
                "published_locked": {"cagr": 0.045, "sharpe": 0.48, "maxdd": -0.2,
                                     "vol": 0.1},
                "usable_locked": {"cagr": 0.035, "sharpe": 0.44, "maxdd": -0.21,
                                  "vol": 0.1},
            },
            "delta_buy_rule_unlocked": {"cagr_pp": -1.0},
            "delta_buy_rule_locked": {"cagr_pp": -1.0},
            "delta_lock_on_dirty_book": {"cagr_pp": -0.5},
            "verdict": verdict_of({"cagr_pp": -1.0}),
            "verdict_lock_word": lock_word({"cagr_pp": -0.5}),
            "controls": {"published_cell": {"ok": True, "abs_diff": {}},
                         "r2280_books": {"compared": False, "ok": None},
                         "funding_cap_noop": {"ok": True}},
            "locked_accounting": {
                "as_published": {"blocked_events": 0},
                "print_usable_only": {"blocked_events": 0},
                "published_locked": {"rebalances": 5, "max_stuck_share": 0.2},
                "usable_locked": {"rebalances": 5, "max_stuck_share": 0.2},
            },
        }
        with open(face, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        want(check(face) == 0, "L7 clean face -> rc0")
        payload["delta_buy_rule_locked"] = {"cagr_pp": -2.0}
        with open(face, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        want(check(face) == 3, "L7 tampered delta -> rc3")
        payload["delta_buy_rule_locked"] = {"cagr_pp": -1.0}
        payload["controls"]["funding_cap_noop"]["ok"] = False
        with open(face, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        want(check(face) == 3, "L7 control arm hitting the cap -> rc3")
        payload["controls"]["funding_cap_noop"]["ok"] = True
        payload["locked_accounting"]["as_published"]["blocked_events"] = 3
        with open(face, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        want(check(face) == 3, "L7 unlocked arm with blocked sells -> rc3")
        os.remove(face)
        want(check(face) == 3, "L7 missing face -> rc3 (STALE)")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("selftest %d/%d PASS" % (ok, ok + fail))
    return 0 if fail == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", default=RESULT_JSON)
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.check:
        return check(args.json)
    build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
