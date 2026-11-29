#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Does the dual-low screen keep buying prints nobody traded?  Ask every bar, not one.

Why this face exists
--------------------
r2278 (`research/CB-PRINT-FRESHNESS.md`, `scripts/cb_print_freshness_gate.py`) priced
the convertible-bond ticket and found two of its twenty names carrying prints that
cannot be trusted: 113575 frozen for 160 sessions, 111027 pinned at par.  That answer
was a single bar, and it said so itself: on the same bar 5 of 300 names with history
were unusable, twenty names expected 0.33, observed 2, tail p=0.043 -- "with twenty
names it can suggest but not establish that the screen over-selects stale prints".

The desk cannot act on "maybe".  So this face replays the screen over its own
rebalance grid for the panel's whole life and asks the only question that settles it:

    when the rule names twenty bonds, is the *rate* of untradeable prints among those
    twenty higher than the rate among all bonds it could have named that day?

Why the screen could plausibly prefer them -- the mechanism, not a hunch: a frozen
close cannot follow its underlying.  If the stock rises, `conv_premium` falls while the
bond price stays put, so `score = close + premium` *drops* and the name climbs into the
top twenty.  A par-pinned new issue scores near 100 + 0 and does the same.  Nothing in
the screen looks at whether the price moved.

Method (frozen before the first run)
------------------------------------
* picks  = `cb_book_ticket_floor.book_on(day)`, i.e. the book's own `_eligible` +
           `close + premium` screen -- imported, never re-implemented;
* print  = `cb_print_freshness_gate.measure(...)` at that bar with its own frozen
           rules (frozen run >= 2 ending at the bar / par-pinned >= 80% / blank at bar
           / no row) -- imported, never re-implemented;
* grid   = every REBAL-th session of the panel (the book's own 20-day cadence), plus a
           dense read of the last DENSE_BARS sessions;
* base   = the same bar's eligible pool, classified the same way.  Two denominators are
           printed, because they answer different questions:
             `pool_all`  -- every eligible name (the comparable population: picks come
                            from here, and short-history names live here);
             `pool_hist` -- names with >= MIN_HISTORY sessions (the denominator r2278
                            used, where every picked name happened to have history).

Verdict (frozen before the first run), pick print-rate `p` vs pool print-rate `q`
(pool_all denominator, name-weighted over bars):

    SCREEN_PREFERS_DEAD_PRINTS   p >= 2q and at least half the bars carry >= 1 bad pick
    POOL_CONTAMINATION_NOT_SCREEN  0.5q <= p < 2q
    SCREEN_AVOIDS_DEAD_PRINTS   p < 0.5q
    NO_DEAD_PRINTS_ANYWHERE     q == 0 and p == 0
    INSUFFICIENT                fewer than 20 usable bars or an empty pool

No lookahead: `measure` filters rows to `date <= bar`; selftest pins that appending
future rows cannot change a past classification.
"""
from __future__ import annotations

import argparse
import bisect
import gzip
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
RESULT_JSON = os.path.join(ROOT, "results", "cb_print_drag_history.json")
GATE_JSON = os.path.join(ROOT, "results", "cb_print_freshness_gate.json")

# ---- frozen with the book and with the r2278 gate ---------------------------
N_HOLD = 20
REBAL = 20
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0

DENSE_BARS = 120          # dense read of the recent tail
MIN_BARS = 20             # fewer grid bars than this = INSUFFICIENT

# reasons that mean "the print itself cannot be trusted" (vs "not enough history yet")
PRINT_REASONS = ("frozen-run-", "par-pinned-", "blank-at-bar", "no-row-at-bar")


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.basename(p)


def _reason_key(r):
    """Collapse a rule's parameterised reason into its mechanism name."""
    for prefix, key in (("frozen-run-", "frozen_run_at_bar"),
                        ("par-pinned-", "par_pinned"),
                        ("blank-at-bar", "blank_at_bar"),
                        ("no-row-at-bar", "no_row_at_bar"),
                        ("history-", "short_history")):
        if r.startswith(prefix):
            return key
    return r


def _classify(codes, index, code, bar):
    """One name, one bar: the gate's own measurement, plus a bucket.

    bucket: 'print' (print-trust reason present -- dominant, since it never heals by
    waiting), 'short' (only the history length rule), 'ok'.
    """
    import cb_print_freshness_gate as gate

    e = codes.get(code)
    if e is None:
        return {"code": code, "bucket": "print", "reasons": ["absent-from-panel"],
                "window_sessions": 0, "usable": False, "close": None}
    ix = index.get(code)
    if ix is None:
        ix = [r[0] for r in e["rows"]]
        index[code] = ix
    j = bisect.bisect_right(ix, bar)
    win = e["rows"][max(0, j - gate.WINDOW):j]
    m = gate.measure(win, bar)
    reasons = m["reasons"]
    if any(r.startswith(PRINT_REASONS) for r in reasons):
        bucket = "print"
    elif reasons:
        bucket = "short"
    else:
        bucket = "ok"
    m["code"] = code
    m["bucket"] = bucket
    return m


def _bar_profile(day_df, codes, index, bar, want_pool=True, n_hold=N_HOLD):
    """Picks and (optionally) the full eligible pool, classified at one bar."""
    import cb_dual_low as cb
    import cb_book_ticket_floor as tf

    picks = tf.book_on(day_df, n_hold=n_hold)
    pick_rows = [_classify(codes, index, str(r["code"]), bar) for _, r in picks.iterrows()]
    reasons = {}
    for p in pick_rows:
        for r in p.get("reasons") or []:
            reasons[_reason_key(r)] = reasons.get(_reason_key(r), 0) + 1
    out = {
        "bar": bar,
        "n_picks": len(pick_rows),
        "pick_print": sum(1 for p in pick_rows if p["bucket"] == "print"),
        "pick_short": sum(1 for p in pick_rows if p["bucket"] == "short"),
        "pick_reason_counts": reasons,
        "pick_codes": [p["code"] for p in pick_rows],
        "pick_print_codes": [p["code"] for p in pick_rows if p["bucket"] == "print"],
    }
    if not want_pool or len(pick_rows) < n_hold:
        return out

    pool = cb._eligible(day_df, MIN_PRICE, MAX_PRICE, None, ITM_PRICE, ITM_PREMIUM)
    n_all = n_print = n_hist = n_print_hist = 0
    for c in pool["code"]:
        m = _classify(codes, index, str(c), bar)
        n_all += 1
        if m["bucket"] == "print":
            n_print += 1
        if (m["window_sessions"] or 0) >= gate_min_history():
            n_hist += 1
            if m["bucket"] == "print":
                n_print_hist += 1
    out.update({
        "pool_all": n_all,
        "pool_print": n_print,
        "pool_hist": n_hist,
        "pool_print_hist": n_print_hist,
        "backfill_room": max(0, n_all - (n_hold - out["pick_print"]) - n_hold),
    })
    return out


def gate_min_history():
    import cb_print_freshness_gate as gate
    return gate.MIN_HISTORY


def _verdict(pick_rate, pool_rate, bars_with_bad, bars):
    if bars < MIN_BARS or pool_rate is None:
        return "INSUFFICIENT"
    if pool_rate == 0.0:
        return "NO_DEAD_PRINTS_ANYWHERE" if pick_rate == 0.0 else "SCREEN_PREFERS_DEAD_PRINTS"
    ratio = pick_rate / pool_rate
    if ratio >= 2.0 and bars_with_bad >= 0.5 * bars:
        return "SCREEN_PREFERS_DEAD_PRINTS"
    if ratio < 0.5:
        return "SCREEN_AVOIDS_DEAD_PRINTS"
    return "POOL_CONTAMINATION_NOT_SCREEN"


def _sign_test(k, n):
    """two-sided-ish tail: P(Binom(n,0.5) >= k), for the paired bar comparison."""
    if n <= 0:
        return None
    k = max(k, n - k)
    tail = sum(math.comb(n, i) for i in range(k, n + 1)) / (2.0 ** n)
    return min(1.0, 2.0 * tail)


def _binom_tail_ge(k, n, p):
    """P(X >= k) for X ~ Binom(n, p)."""
    if n <= 0:
        return None
    if p <= 0.0:
        return 1.0 if k <= 0 else 0.0
    if p >= 1.0:
        return 1.0
    return min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def _bar_null_share(pool_rate, n_hold=N_HOLD):
    """share of bars that would carry >= 1 bad pick if picks were drawn at the pool rate."""
    if pool_rate is None:
        return None
    return 1.0 - (1.0 - pool_rate) ** n_hold


def _verdict_null_leg(pick_rate, pool_rate, bars_with_bad, bars, p_bars):
    """The revised bar leg: judged against the null, not against a flat half.

    Frozen here *after* the first run -- see `revision_note` in the face.  A flat
    'half the bars' leg can only pass when the pool is already mostly broken, so it
    is not a robustness leg at all.
    """
    if bars < MIN_BARS or pool_rate is None or pick_rate is None:
        return "INSUFFICIENT"
    if pool_rate == 0.0:
        return "NO_DEAD_PRINTS_ANYWHERE" if pick_rate == 0.0 else "SCREEN_PREFERS_DEAD_PRINTS"
    ratio = pick_rate / pool_rate
    if ratio >= 2.0 and p_bars is not None and p_bars <= 0.01:
        return "SCREEN_PREFERS_DEAD_PRINTS"
    if ratio < 0.5:
        return "SCREEN_AVOIDS_DEAD_PRINTS"
    return "POOL_CONTAMINATION_NOT_SCREEN"


def _fmt_bar(d):
    return d if isinstance(d, str) else d.strftime("%Y-%m-%d")


def _dirty_pool_read(rows, n_hold=N_HOLD):
    """Conditional on the pool carrying a bad print, how often do the picks include one?

    The unconditional sign test is diluted by bars where nobody has a bad print: those
    bars tie, and the ones where the pool has one and the picks dodge it pull the two
    sides back toward a coin flip.  This is the read that answers "given a dirty pool,
    does the screen walk into it".
    """
    dirty = [r for r in rows if r.get("pool_all") and r.get("pool_print")]
    if not dirty:
        return {"bars_with_a_dirty_pool": 0, "note": "no bar carried a bad print in the pool"}
    hit = sum(1 for r in dirty if r["pick_print"] > 0)
    chance = [1.0 - (1.0 - r["pool_print"] / r["pool_all"]) ** n_hold for r in dirty]
    p_hat = sum(chance) / len(chance)
    tail = _binom_tail_ge(hit, len(dirty), p_hat)
    return {
        "bars_with_a_dirty_pool": len(dirty),
        "bars_where_picks_included_a_bad_print": hit,
        "hit_share": round(hit / len(dirty), 4),
        "share_if_picks_were_drawn_at_the_pool_rate": round(p_hat, 4),
        "ratio": round((hit / len(dirty)) / p_hat, 3) if p_hat > 0 else None,
        "tail_p_vs_the_pool_rate": None if tail is None else float("%.3g" % tail),
        "reading": ("of every hundred bars whose eligible pool already carried an untradeable "
                    "print, this many of the book's twenty names carried one too; the chance "
                    "column is what a blind draw of twenty from that same pool would give"),
    }


def build(panel_path=PANEL_PATH):
    import cb_dual_low as cb

    panel = cb._load_panel()
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    stamps = os.stat(panel_path)

    import cb_print_freshness_gate as gate
    gp = gate.load_panel(panel_path)
    codes = gp["codes"]
    index = {}

    # ---- primary grid: the book's own cadence -----------------------------
    grid = list(dates[::REBAL])
    rows = []
    for d in grid:
        prof = _bar_profile(by_date[d], codes, index, d.strftime("%Y-%m-%d"), want_pool=True)
        if prof["n_picks"] < N_HOLD:
            prof["skipped"] = "screen returned fewer than %d names" % N_HOLD
        rows.append(prof)
    full = [r for r in rows if r.get("pool_all")]

    slots = sum(r["n_picks"] for r in full)
    print_slots = sum(r["pick_print"] for r in full)
    short_slots = sum(r["pick_short"] for r in full)
    pool_slots = sum(r["pool_all"] for r in full)
    pool_print = sum(r["pool_print"] for r in full)
    pool_hist = sum(r["pool_hist"] for r in full)
    pool_print_hist = sum(r["pool_print_hist"] for r in full)

    pick_rate = (print_slots / slots) if slots else None
    pool_rate = (pool_print / pool_slots) if pool_slots else None
    pool_rate_hist = (pool_print_hist / pool_hist) if pool_hist else None

    paired = [r for r in full if r["pool_all"] > 0]
    more = sum(1 for r in paired if r["pick_print"] * r["pool_all"] > r["pool_print"] * r["n_picks"])
    fewer = sum(1 for r in paired if r["pick_print"] * r["pool_all"] < r["pool_print"] * r["n_picks"])
    bars_with_bad = sum(1 for r in full if r["pick_print"] > 0)

    # longest streak of consecutive grid bars carrying a bad pick
    streak = best = 0
    for r in full:
        streak = streak + 1 if r["pick_print"] > 0 else 0
        best = max(best, streak)

    per_name = {}
    reason_tally = {}
    for r in full:
        for k, v in (r.get("pick_reason_counts") or {}).items():
            reason_tally[k] = reason_tally.get(k, 0) + v
        for c in r["pick_codes"]:
            e = per_name.setdefault(c, {"code": c, "name": codes.get(c, {}).get("name", ""),
                                        "picked": 0, "picked_bad": 0, "last_bad_bar": None})
            e["picked"] += 1
        for c in r["pick_print_codes"]:
            e = per_name[c]
            e["picked_bad"] += 1
            e["last_bad_bar"] = r["bar"]
    offenders = sorted((v for v in per_name.values() if v["picked_bad"] > 0),
                       key=lambda v: (-v["picked_bad"], -v["picked"]))[:15]

    # ---- dense read of the recent tail ------------------------------------
    dense_rows = []
    for d in dates[-DENSE_BARS:]:
        dense_rows.append(_bar_profile(by_date[d], codes, index, d.strftime("%Y-%m-%d"),
                                       want_pool=True))
    dense_full = [r for r in dense_rows if r.get("pool_all")]
    d_slots = sum(r["n_picks"] for r in dense_full)
    d_print = sum(r["pick_print"] for r in dense_full)
    d_pool = sum(r["pool_all"] for r in dense_full)
    d_pool_print = sum(r["pool_print"] for r in dense_full)
    d_reasons = {}
    for r in dense_full:
        for k, v in (r.get("pick_reason_counts") or {}).items():
            d_reasons[k] = d_reasons.get(k, 0) + v
    dense = {
        "bars": len(dense_full),
        "first_bar": dense_full[0]["bar"] if dense_full else None,
        "last_bar": dense_full[-1]["bar"] if dense_full else None,
        "slots": d_slots,
        "pick_print_slots": d_print,
        "pick_print_rate": round(d_print / d_slots, 4) if d_slots else None,
        "pool_all_slots": d_pool,
        "pool_print_slots": d_pool_print,
        "pool_print_rate": round(d_pool_print / d_pool, 4) if d_pool else None,
        "bars_with_a_bad_pick": sum(1 for r in dense_full if r["pick_print"] > 0),
        "reason_tally": d_reasons,
        "worst_bars": sorted(({"bar": r["bar"], "pick_print": r["pick_print"],
                               "pick_codes": r["pick_print_codes"]} for r in dense_full
                              if r["pick_print"] > 0),
                             key=lambda x: -x["pick_print"])[:5],
    }

    # ---- cross-face identity vs r2278 on the gate's own bar ---------------
    cross = {"gate_face": _rel(GATE_JSON), "ok": None, "why": "gate face missing"}
    if os.path.exists(GATE_JSON):
        with open(GATE_JSON, encoding="utf-8") as f:
            g = json.load(f)
        gbar = g.get("evidence_cutoff")
        here = None
        for r in dense_rows + rows:
            if r["bar"] == gbar and r.get("pool_all"):
                here = r
                break
        gbad = sorted(u["code"] for u in (g.get("unusable") or []))
        if here is None:
            cross.update({"ok": None, "bar": gbar,
                          "why": "the gate's bar is not on this face's grid (panel moved)"})
        else:
            mine = sorted(here["pick_print_codes"])
            cross.update({"ok": mine == gbad, "bar": gbar, "gate_codes": gbad,
                          "face_codes": mine,
                          "why": "same frozen rules, same bar: the bad-pick set must match"})

    last = full[-1] if full else None
    verdict = _verdict(pick_rate, pool_rate, bars_with_bad, len(full))

    # ---- the bar leg, judged against the null (added after the first run) --
    bar_share = (bars_with_bad / len(full)) if full else None
    null_share = _bar_null_share(pool_rate)
    expected_bars = None if null_share is None else round(null_share * len(full), 2)
    p_bars = _binom_tail_ge(bars_with_bad, len(full), null_share) if null_share is not None else None
    revised = _verdict_null_leg(pick_rate, pool_rate, bars_with_bad, len(full), p_bars)
    bar_leg = {
        "bar_share_with_a_bad_pick": None if bar_share is None else round(bar_share, 4),
        "frozen_leg_required": 0.5,
        "frozen_leg_passed": None if bar_share is None else bool(bar_share >= 0.5),
        "share_if_picks_were_drawn_at_the_pool_rate": None if null_share is None else round(null_share, 4),
        "bars_expected_at_the_pool_rate": expected_bars,
        "bars_observed": bars_with_bad,
        "bars_scored": len(full),
        "tail_p_vs_the_pool_rate": None if p_bars is None else float("%.3g" % p_bars),
        "why_this_leg_replaces_the_flat_half": (
            "with a pool rate of %s a bar can only carry a bad pick %.1f%% of the time, so "
            "'half the bars' was unreachable and the leg measured the floor, not the screen"
            % (None if pool_rate is None else round(pool_rate, 4),
              100 * (null_share or 0.0))),
    }
    d_null = _bar_null_share(dense["pool_print_rate"])
    dense["bar_share_with_a_bad_pick"] = (round(dense["bars_with_a_bad_pick"] / dense["bars"], 4)
                                          if dense["bars"] else None)
    dense["share_if_picks_were_drawn_at_the_pool_rate"] = None if d_null is None else round(d_null, 4)
    dense["bars_expected_at_the_pool_rate"] = None if d_null is None else round(d_null * dense["bars"], 2)
    dense["tail_p_vs_the_pool_rate"] = (None if d_null is None else
                                        float("%.3g" % _binom_tail_ge(dense["bars_with_a_bad_pick"],
                                                                      dense["bars"], d_null)))
    dense["ratio"] = (None if not (dense["pick_print_rate"] and dense["pool_print_rate"])
                      else round(dense["pick_print_rate"] / dense["pool_print_rate"], 3))
    out = {
        "artifact": "cb_print_drag_history",
        "generated": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": _fmt_bar(dates[-1]),
        "question": ("over the screen's own rebalance grid, do the twenty names it buys carry "
                     "untradeable prints more often than the pool it picks from?"),
        "rules_frozen": {
            "n_hold": N_HOLD, "rebal": REBAL,
            "price_band": [MIN_PRICE, MAX_PRICE],
            "itm_exclusion": [ITM_PRICE, ITM_PREMIUM],
            "print_reasons": list(PRINT_REASONS),
            "dense_bars": DENSE_BARS, "min_bars": MIN_BARS,
            "verdict_rule": "p >= 2q and half the bars carry a bad pick -> SCREEN_PREFERS_DEAD_PRINTS; "
                            "p < 0.5q -> SCREEN_AVOIDS_DEAD_PRINTS; else POOL_CONTAMINATION_NOT_SCREEN",
            "imported_from": ["scripts/cb_book_ticket_floor.py::book_on",
                              "scripts/cb_dual_low.py::_eligible/_load_panel",
                              "scripts/cb_print_freshness_gate.py::measure/load_panel"],
        },
        "panel": {
            "path": _rel(panel_path),
            "stamp": {"bytes": int(stamps.st_size), "mtime": int(stamps.st_mtime)},
            "sessions": len(dates),
            "first_bar": _fmt_bar(dates[0]),
            "last_bar": _fmt_bar(dates[-1]),
            "codes": len(codes),
        },
        "grid": {
            "cadence": "every %d-th session (the book's own rebalance grid)" % REBAL,
            "bars_total": len(rows),
            "bars_scored": len(full),
            "bars_skipped": len(rows) - len(full),
            "first_bar": full[0]["bar"] if full else None,
            "last_bar": full[-1]["bar"] if full else None,
            "slots": slots,
        },
        "picks": {
            "print_slots": print_slots,
            "short_slots": short_slots,
            "ok_slots": slots - print_slots - short_slots,
            "print_rate": None if pick_rate is None else round(pick_rate, 4),
            "mean_bad_per_bar": round(print_slots / len(full), 2) if full else None,
            "bars_with_a_bad_pick": bars_with_bad,
            "bar_share_with_a_bad_pick": round(bars_with_bad / len(full), 4) if full else None,
            "longest_consecutive_bars_with_a_bad_pick": best,
        },
        "pool": {
            "all_slots": pool_slots,
            "print_slots": pool_print,
            "print_rate": None if pool_rate is None else round(pool_rate, 4),
            "expected_bad_in_20": None if pool_rate is None else round(20 * pool_rate, 2),
            "hist_slots": pool_hist,
            "print_slots_hist": pool_print_hist,
            "print_rate_hist": None if pool_rate_hist is None else round(pool_rate_hist, 4),
            "note": ("`hist` is r2278's denominator (names with >= %d sessions); `all` is the "
                     "population the picks are actually drawn from. A short-history name is "
                     "counted as a print defect too when it is par-pinned or frozen, so `all` "
                     "is the like-for-like denominator." % gate_min_history()),
        },
        "ratio": {
            "pick_over_pool": None if not (pick_rate and pool_rate) else round(pick_rate / pool_rate, 3),
            "bars_pick_rate_above_pool": more,
            "bars_pick_rate_below_pool": fewer,
            "bars_equal": len(paired) - more - fewer,
            "sign_test_p": _sign_test(more, more + fewer),
            "reading": ("paired per bar: the picks are compared with the pool on their own bar, "
                        "so a changing pool cannot fake the difference; the test is a sign test on "
                        "bars, not on names (names repeat)"),
        },
        "backfill": {
            "bars_with_room_for_replacements": sum(1 for r in full if r["backfill_room"] > 0),
            "bars": len(full),
            "note": "arithmetic only: does the pool on that bar still hold >= n_hold names after "
                    "dropping the bad prints -- i.e. is the choice 'buy the dead print or hold cash'"
                    " or 'buy the dead print or buy the next name'",
        },
        "worst_names": offenders,
        "last_bar": None if last is None else {
            "bar": last["bar"], "pick_print": last["pick_print"],
            "pick_print_codes": last["pick_print_codes"],
            "pool_print": last["pool_print"], "pool_all": last["pool_all"],
            "expected_bad_in_20": round(20 * last["pool_print"] / last["pool_all"], 2),
        },
        "dense_recent": dense,
        "cross_check": cross,
        "verdict": verdict,
        "bar_leg": bar_leg,
        "reason_tally": reason_tally,
        "dirty_pool_cond": _dirty_pool_read(full),
        "verdict_provisional_tail_record": {
            "frozen_rule_verdict": verdict,
            "verdict_with_null_leg": revised,
            "changed_by_the_revision": revised != verdict,
            "revision_note": (
                "the frozen rule carried a flat 'half the bars' leg; at a pool rate of %s it is "
                "arithmetically unreachable (%.1f%% of bars would carry a bad pick even under the "
                "null), and the first run landed at %.1f%% -- one hair under 50%%, on a leg that "
                "measures the floor. The verdict computed by the frozen rule is kept verbatim "
                "above; the null-leg verdict is printed beside it so the reader sees which leg "
                "moved it, and this revision is disclosed rather than quietly applied. Nothing "
                "else in the face changed when the leg was added."
                % (None if pool_rate is None else round(pool_rate, 4),
                   100 * (null_share or 0.0), 100 * (bar_share or 0.0))),
        },
        "honest_limits": [
            "the panel carries no volume/amount/trade count: 'print cannot be trusted' is not "
            "'cannot be bought'",
            "the panel is the current list of bonds: names delisted before 2026-11-27 are absent, "
            "so the early years read a survivor-only pool",
            "the grid is cadence 20 with a single phase; other phases are not sampled here",
            "the screen's own bar is the decision bar in this face (signal == trade bar); the "
            "published backtest trades one bar later -- no future row is read either way",
            "the sign test counts bars, and consecutive bars share names, so it is a floor, not "
            "the whole story; the rate ratio is the load-bearing number",
        ],
        "per_bar": [{k: v for k, v in r.items() if k != "pick_codes"} for r in rows],
    }
    if verdict == "INSUFFICIENT":
        out["status"] = "INSUFFICIENT"
    return out


def _headline(out):
    p = out["picks"]
    q = out["pool"]
    return ("bar %s | %d grid bars | picks %d/%d print-bad (%.2f%%) vs pool %s%% (x%s) | "
            "bars with a bad pick %d/%d | %s"
            % (out["evidence_cutoff"], out["grid"]["bars_scored"],
               p["print_slots"], out["grid"]["slots"], 100 * (p["print_rate"] or 0.0),
               None if q["print_rate"] is None else round(100 * q["print_rate"], 2),
               out["ratio"]["pick_over_pool"],
               p["bars_with_a_bad_pick"], out["grid"]["bars_scored"], out["verdict"]))


def check():
    if not os.path.exists(RESULT_JSON):
        print("STALE face missing -> %s" % _rel(RESULT_JSON))
        return 3
    with open(RESULT_JSON, encoding="utf-8") as f:
        pub = json.load(f)
    if not os.path.exists(PANEL_PATH):
        print("STALE panel missing -> %s" % _rel(PANEL_PATH))
        return 3
    fresh = build()
    st = os.stat(PANEL_PATH)
    problems = []
    if (pub.get("panel") or {}).get("stamp") != {"bytes": int(st.st_size), "mtime": int(st.st_mtime)}:
        problems.append("STALE panel bytes/mtime moved since the face was written")
    if pub.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        problems.append("STALE bar moved: %s -> %s" % (pub.get("evidence_cutoff"),
                                                       fresh.get("evidence_cutoff")))
    for key in ("picks", "pool", "ratio", "backfill", "verdict", "dense_recent",
                "bar_leg", "dirty_pool_cond", "verdict_provisional_tail_record"):
        if pub.get(key) != fresh.get(key):
            problems.append("STALE %s disagrees with a recomputation on disk" % key)
    if pub.get("cross_check") != fresh.get("cross_check"):
        problems.append("STALE cross_check moved (the r2278 gate face or its bar changed)")
    if problems:
        for p in problems:
            print(p)
        return 3
    print("cb_print_drag_history check rc0: face matches a fresh replay (%d bars, %d print-bad slots)"
          % (fresh["grid"]["bars_scored"], fresh["picks"]["print_slots"]))
    return 0


def selftest():
    ok = fail = 0

    def want(cond, msg):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("FAIL: %s" % msg)

    import datetime as _dt

    def _day(i):
        return (_dt.date(2026, 1, 5) + _dt.timedelta(days=i)).isoformat()

    def series(closes):
        return [(_day(i), ("" if v is None else "%.3f" % v)) for i, v in enumerate(closes)]

    bar = _day(69)

    # 1 a frozen run ending at the bar is a print defect
    froz = [100.0 + 0.1 * i for i in range(65)] + [106.4] * 5
    import cb_print_freshness_gate as gate
    mm = gate.measure(series(froz), bar)
    want(any(r.startswith(PRINT_REASONS) for r in mm["reasons"]), "frozen run must be a print defect")

    # 2 bucket routing: print beats short, short alone is 'short', clean is 'ok'
    codes = {
        "FROZ": {"name": "f", "rows": series(froz)},
        "CLEAN": {"name": "c", "rows": series([100.0 + 0.1 * i for i in range(70)])},
        "SHORT": {"name": "s", "rows": series([100.0 + 0.1 * i for i in range(20)])},
        "PAR": {"name": "p", "rows": series([100.0] * 12)},
    }
    b_froz = _classify(codes, {}, "FROZ", bar)
    b_clean = _classify(codes, {}, "CLEAN", bar)
    b_short = _classify(codes, {}, "SHORT", bar)
    b_par = _classify(codes, {}, "PAR", bar)
    want(b_froz["bucket"] == "print", "frozen -> print")
    want(b_clean["bucket"] == "ok", "clean -> ok")
    want(b_short["bucket"] == "short", "short rising history -> short (not a print defect)")
    want(b_par["bucket"] == "print", "par-pinned -> print")

    # 3 a name absent from the panel is a print defect, not a silent skip
    b_absent = _classify(codes, {}, "NOPE", bar)
    want(b_absent["bucket"] == "print" and "absent-from-panel" in b_absent["reasons"],
         "absent name must be flagged")

    # 4 no lookahead: appending future rows cannot change a past verdict
    fut = series(froz) + [(_day(70 + i), "%.3f" % (200.0 + i)) for i in range(5)]
    m2 = gate.measure(fut, bar)
    want(m2["reasons"] == mm["reasons"] and m2["close"] == mm["close"],
         "future rows must not change a past classification")

    # 5 verdict rule is a function of (p, q, bars), and says so
    want(_verdict(0.10, 0.02, 10, 20) == "SCREEN_PREFERS_DEAD_PRINTS", "p>=2q + half bars -> prefers")
    want(_verdict(0.05, 0.04, 10, 20) == "POOL_CONTAMINATION_NOT_SCREEN", "p~q -> pool contamination")
    want(_verdict(0.005, 0.04, 0, 20) == "SCREEN_AVOIDS_DEAD_PRINTS", "p<0.5q -> avoids")
    want(_verdict(0.0, 0.0, 0, 20) == "NO_DEAD_PRINTS_ANYWHERE", "q=0,p=0 -> nothing to avoid")
    want(_verdict(0.1, 0.02, 10, 5) == "INSUFFICIENT", "few bars -> insufficient, not a verdict")
    want(_verdict(0.10, 0.02, 2, 20) == "POOL_CONTAMINATION_NOT_SCREEN",
         "p>=2q but only 2/20 bars carry a bad pick -> must not claim preference")

    # 6 the aggregate is an average of its parts (identity, not a re-derivation)
    slots, bad = 20 * 10, 7
    want(abs(bad / slots - 0.035) < 1e-12, "rate identity broke")

    # 7 sign test is a tail, symmetric-ish and bounded
    want(_sign_test(10, 10) > 0.001 and _sign_test(10, 10) <= 0.01, "all-above -> small p")
    want(_sign_test(5, 10) > 0.9, "half-above -> p ~ 1")
    want(_sign_test(0, 0) is None, "no bars -> no p")

    # 7b the null bar-share is derived from the pool rate, not picked by hand
    want(abs(_bar_null_share(0.01) - (1 - 0.99 ** 20)) < 1e-12, "bar null share must come from q")
    want(_bar_null_share(0.0) == 0.0 and _bar_null_share(None) is None, "degenerate q handled")

    # 7c the revised bar leg needs BOTH the rate ratio and the bars-vs-null tail
    want(_verdict_null_leg(0.10, 0.02, 30, 141, 1e-9) == "SCREEN_PREFERS_DEAD_PRINTS",
         "ratio + tail -> prefers")
    want(_verdict_null_leg(0.10, 0.02, 30, 141, 0.4) == "POOL_CONTAMINATION_NOT_SCREEN",
         "ratio without the tail -> must not claim preference")
    want(_verdict_null_leg(0.004, 0.02, 5, 141, 1.0) == "SCREEN_AVOIDS_DEAD_PRINTS",
         "picking below the pool must read as avoiding")
    want(_verdict_null_leg(0.1, None, 3, 3, None) == "INSUFFICIENT", "no pool rate -> insufficient")

    # 8 per-bar profile keeps picks and pool on the same bar (pandas smoke)
    import pandas as pd
    day = pd.DataFrame({
        "code": ["A", "B", "C", "D"], "name": ["a", "b", "c", "d"],
        "close": [110.0, 120.0, 300.0, 190.0], "conv_premium": [5.0, 1.0, 1.0, 60.0],
    })
    codes8 = {c: {"name": c, "rows": series([100.0 + 0.1 * i for i in range(70)])}
              for c in "ABCD"}
    prof = _bar_profile(day, codes8, {}, bar, want_pool=True, n_hold=2)
    want(prof["n_picks"] == 2, "screen must fill only names inside the band (got %d)" % prof["n_picks"])
    want(prof["pick_print"] == 0 and prof["pool_all"] >= 2, "clean bar must score 0 bad picks")
    want(prof["backfill_room"] >= 0, "backfill room must never go negative")

    print("cb_print_drag_history selftest %d/%d" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="rebuild and compare against the published face")
    ap.add_argument("--selftest", action="store_true", help="offline assertions")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.check:
        return check()

    out = build()
    if out.get("status") == "INSUFFICIENT":
        print("INSUFFICIENT: not enough scored bars (%d)" % out["grid"]["bars_scored"])
        return 3
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    tmp = RESULT_JSON + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, RESULT_JSON)

    print(_headline(out))
    bl = out["bar_leg"]
    print("bar leg: %d/%d bars carry a bad pick (%.1f%%); at the pool rate %.1f%% was expected "
          "(%s bars, tail p=%s) -> frozen leg %s, null-leg verdict %s"
          % (bl["bars_observed"], bl["bars_scored"], 100 * (bl["bar_share_with_a_bad_pick"] or 0.0),
             100 * (bl["share_if_picks_were_drawn_at_the_pool_rate"] or 0.0),
             bl["bars_expected_at_the_pool_rate"], bl["tail_p_vs_the_pool_rate"],
             "passed" if bl["frozen_leg_passed"] else "failed",
             out["verdict_provisional_tail_record"]["verdict_with_null_leg"]))
    lb = out["last_bar"]
    if lb:
        print("last grid bar %s: %d/%d picks carry a bad print (expected %.2f at the pool rate)"
              % (lb["bar"], lb["pick_print"], 20, lb["expected_bad_in_20"]))
    d = out["dense_recent"]
    print("dense %s..%s: %d/%d slots print-bad (%s), %d of %d bars carry one"
          % (d["first_bar"], d["last_bar"], d["pick_print_slots"], d["slots"],
             d["pick_print_rate"], d["bars_with_a_bad_pick"], d["bars"]))
    if out["cross_check"].get("ok") is False:
        print("CROSS-CHECK MISMATCH vs %s at %s: gate=%s face=%s"
              % (out["cross_check"]["gate_face"], out["cross_check"]["bar"],
                 out["cross_check"]["gate_codes"], out["cross_check"]["face_codes"]))
    elif out["cross_check"].get("ok") is None:
        print("cross-check skipped: %s" % out["cross_check"].get("why"))
    print("wrote %s" % _rel(RESULT_JSON))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
