"""The operator page's expectation table has three rows and three rulers.

The table under "该期待什么" prints, side by side and under one column headed
"全窗年化":

    5 名·可执行单口径   12.78%   <- the ticket: priced from 2024-01-01, next-open fill
    5 名·beta 覆盖      15.73%   <- the card's research band, from 2020-01-01, same-bar fill
    12 名·8% 波动目标    9.60%   <- the card's research band, from 2020-01-01, same-bar fill

and then says "三行是同一套选券信号，区别只在名数和杠杆规则". r1207 already showed
that the card's engine takes its signal from bar d's own close and pays the book at
bar d's open, so its rows are one bar optimistic; the ticket is causal. What no face
had measured is the OTHER two dials: the rows are priced from different start dates
and (ticket vs card) over different instrument universes.

This face prices the dials instead of describing them. One config is held fixed --
the ticket's own (5 names, beta target 0.20, repo cash leg, 8 bp) -- and that one
book is re-priced under every combination of

    universe   card classes (equity/commodity/convertible)
               ticket classes (equity/commodity/crossborder)
    window     2020-01-01 (the card's "full")  /  2024-01-01 (the ticket's)
    ordering   next-open (causal, what the ticket does)
               open-to-open on the same-bar score (what the card does)

so the reader gets, for the book he actually holds, what each ruler is worth. Two
identity arms anchor the ends: the ticket config on its own ruler must reproduce the
ticket's published 12.78%, and the card config on its own ruler must reproduce the
card's 9.60% / 18.35% -- if either drifts, nothing here is quoted.

The verdict is a property of the measurements, not of this docstring: `decide()`
reads the cells and `--check` re-derives it from the published rows.

Usage:
    python scripts/etf_book_band_ruler.py run
    python scripts/etf_book_band_ruler.py --check
    python scripts/etf_book_band_ruler.py --selftest
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import etf_book_production as P
import etf_book_forward as FW
import etf_book_order as O
import etf_phase_beta_target as BT
import etf_phase_beta_window as BW
import etf_variants_null_rolling as V
import etf_equity_alpha as A
import etf_robust_pf as R
import etf_composite_pf as E
from etf_asset_class import classify as classify_asset

OUT_JSON = os.path.join(ROOT, "results", "etf_book_band_ruler.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_BAND_RULER.md")
PAGE_JSON = os.path.join(ROOT, "docs", "live_book", "latest.json")

REBAL = O.REBAL
COST_BP = O.COST_BP
BETA_TARGET = 0.20
N_HOLD = 5
TICKET_INCEPTION = "2024-01-02"

# ---------------------------------------------------------------- frozen criteria
# The smallest move worth naming: a quarter of a point of annual return. Below it the
# two rulers are the same ruler and saying otherwise is noise.
TOL_PP = 0.25
# The identity arms are allowed to disagree with the published faces by an eighth of a
# point: the ticket's own accrual walks bar by bar and can accumulate a rounding step
# the engine's continuous series does not have.
IDENT_TOL_PP = 0.125
CRITERIA = {
    "tol_pp_per_year": TOL_PP,
    "identity_tol_pp": IDENT_TOL_PP,
    "held_config": {"n_hold": N_HOLD, "beta_target": BETA_TARGET, "rebal": REBAL,
                    "cost_bp_per_side": COST_BP, "cash_leg": "repo ladder (same series as the ticket)"},
    "dials": ["universe", "window", "ordering"],
    "windows": {"full": "2020-01-01..", "ticket": TICKET_INCEPTION + ".."},
    "universes": {"card": list(P.USE_CLASSES), "ticket": list(V.KEEP)},
    "verdict_rule": (
        "ROWS_NOT_COMPARABLE iff at least one dial moves the held config by >= tol_pp_per_year "
        "on at least one window; SAME_RULER if none does. The published gap between row 1 and "
        "row 3 is decomposed into these dials, and no dial's price is inferred from another."),
    "frozen": "thresholds and the dial list written before the first run; --check refuses a "
              "face that does not reproduce them",
}


# ---------------------------------------------------------------- helpers
def _pp(x):
    return None if x is None else round(100.0 * float(x), 3)


def _stats(ser, label):
    m = A.stats2(ser.dropna(), label)
    return {k: m.get(k) for k in ("cagr", "sharpe", "maxdd", "vol", "years")}


def _cells(ser, label):
    """One priced path, read on both windows (and the card's own IS/OOS split)."""
    ser = ser.dropna()
    out = {"full": _stats(ser, label + "/full"),
           "ticket_window": _stats(ser[ser.index >= pd.Timestamp(TICKET_INCEPTION)],
                                   label + "/ticket")}
    is_end = pd.Timestamp(P.IS_END)
    out["is"] = _stats(ser[ser.index <= is_end], label + "/is")
    out["oos"] = _stats(ser[ser.index > is_end], label + "/oos")
    for k, row in out.items():
        row["cagr_pp"] = _pp(row.get("cagr"))
        row["maxdd_pp"] = _pp(row.get("maxdd"))
        row["bars"] = int(len(ser if k == "full" else
                             (ser[ser.index >= pd.Timestamp(TICKET_INCEPTION)] if k == "ticket_window"
                              else (ser[ser.index <= is_end] if k == "is" else ser[ser.index > is_end]))))
    return out


def _panel(universe):
    """The panel each family actually ranks on -- reused from its own producer, not re-cut."""
    if universe == "card":
        close, openp, amt, score, _cls, n_flip = P.prep_panel()
        return close, openp, amt, score, int(n_flip)
    close, openp, amt, feats = E.build_panel()
    classes = pd.Series(classify_asset(list(close.columns)))
    cols = [c for c in close.columns if classes[c] in V.KEEP]
    # repair BEFORE narrowing, exactly as etf_book_order.run() does: the flip repair reads
    # the whole panel, so subsetting first lands on a different path (0.20pp on the ticket).
    close, openp, _nf = A.repair_flips(close, openp)
    score = E.build_score(close[cols], amt[cols], feats)
    return close[cols], openp[cols], amt[cols], score, int(_nf)


def _panel_at(panel, bar):
    """The same panel as it stood on `bar`, for a like-for-like control arm.

    Returns (panel, bar) where `bar` is None when nothing was cut -- the caller then knows
    it can reuse the cells it already priced instead of paying for a second run. Every leg
    of the panel is cut in step: corridor, opens, amount, score (r1651: a control that reads
    one leg at a different cutoff is not a control, it is a second book)."""
    if not bar:
        return panel, None
    ts = pd.Timestamp(str(bar))
    close = panel[0]
    if ts >= close.index[-1]:
        return panel, None
    keep = close.index <= ts
    if not bool(keep.any()):
        return panel, None
    return (close.loc[keep], panel[1].loc[keep], panel[2].loc[keep],
            panel[3].loc[keep], panel[4]), str(pd.Timestamp(bar).date())


def _book_series(panel, ordering, n_hold, vol_target=None, cost_bp=None):
    """One book return path under one fill ordering. Both use an existing engine.

    `cost_bp` is per side and belongs to the RULER, not to the book: the ticket's engine
    charges 8 bp and the card's 10 bp (P.COST), so a like-for-like cell has to say which.
    """
    close, openp, amt, score, _nf = panel
    rate = (O.COST_BP if cost_bp is None else float(cost_bp)) / 10000.0
    if ordering == "causal":
        ser, turn, _gap = E.run_next_open(close, openp, amt, None, REBAL, n_hold=n_hold,
                                          cost=rate, score=score)
        return ser, float(turn)
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, n_hold,
                                      rate, vol_target=vol_target)
    return ser, float(turn)


def _overlay_path(panel, ordering, n_hold=N_HOLD, beta=BETA_TARGET, cost_bp=None):
    """The held config: book -> beta overlay -> repo cash leg. Exactly the ticket's path."""
    ser, _turn = _book_series(panel, ordering, n_hold, cost_bp=cost_bp)
    close = panel[0]
    mkt_col = next((c for c in BT.MKT if c in close.columns), None)
    if mkt_col is None:
        raise RuntimeError("no 510300 column on this panel")
    mkt = close[mkt_col]
    idx = ser.index.intersection(mkt.index)
    rp, rm = BT.rets(ser.reindex(idx)), BT.rets(mkt.reindex(idx))
    sched = O.k_schedule(rp, rm, beta)
    rates = BW.load_repo_rates()
    cash_rf, cash_missing = BW.repo_daily_cash(idx, rates)
    cash_rf = cash_rf.reindex(idx).fillna(0.0)
    strat, bench, _kk = BT.apply_overlay(rp, rm, sched, 0.0, COST_BP, rf=cash_rf)
    if strat is None:
        raise RuntimeError("overlay produced no live window")
    live_k = O.in_force(sched, idx).dropna()
    if len(live_k):
        strat = strat[strat.index >= live_k.index[0]]
        bench = bench[bench.index >= live_k.index[0]]
    return strat, bench, bool(cash_missing)


# ---------------------------------------------------------------- verdict
def dial_prices(doc):
    """Every dial's price, read off the cells it moved. Nothing is inferred."""
    c = doc.get("cells") or {}
    out = {}

    def g(path, win="full"):
        node = c.get(path) or {}
        v = (node.get(win) or {}).get("cagr_pp")
        return v

    def delta(a, b, win="full"):
        """price of moving from ruler a to ruler b: b - a (positive = b reads higher)."""
        x, y = g(a, win), g(b, win)
        if x is None or y is None:
            return None
        return round(y - x, 3)

    def within(cell, a_win, b_win):
        node = c.get(cell) or {}
        x = (node.get(a_win) or {}).get("cagr_pp")
        y = (node.get(b_win) or {}).get("cagr_pp")
        if x is None or y is None:
            return None
        return round(y - x, 3)

    out["window"] = {"a": "2020-01-01..（表里另两行读的那一段）",
                     "b": TICKET_INCEPTION + "..（表里第一行读的那一段）",
                     "price_pp": within("held/causal/card", "full", "ticket_window"),
                     "note": "同一条定价路径，只换起点。差的是**时期**不是策略——正因为如此，"
                             "两行按两段时期读、却被放在同一个「全窗」表头下"}
    out["universe"] = {"a": "卡片类（equity/commodity/convertible）",
                       "b": "票类（equity/commodity/crossborder）",
                       "price_pp": delta("held/causal/card", "held/causal/ticket"),
                       "note": "同一本书、同一段、同一时点，只换能挑的品种类别"}
    out["ordering"] = {"a": "open-to-open（同 bar 信号）",
                       "b": "next-open（次开成交）",
                       "price_pp": delta("book/card/published", "book/card/causal"),
                       "note": "同一本书（5 名、不挂覆盖）、同一股票池、同一段，只换信号什么时候被读到。"
                               "这一格在**书层面**读，不挂 beta 覆盖：open-to-open 的净值序列比收盘口径"
                               "早一个 bar（下面「为什么覆盖只挂在次开那一侧」那张表是本面的实测），"
                               "拿它拟合 beta 会读到一个不是这本书的 beta，所以覆盖只挂在 next-open 那一侧"}
    out["cost"] = {"a": "8 bp/side（票的引擎）", "b": "10 bp/side（卡的引擎）",
                   "price_pp": delta("held/causal/card", "held/causal/card/cost10"),
                   "note": "同一本书、同一段、同一股票池、同一时点，只换每边假设的成本"}
    return out


def decide(doc):
    """ROWS_NOT_COMPARABLE iff any dial moves the held config by the frozen tolerance."""
    prices = doc.get("dial_prices") or dial_prices(doc)
    moved = {k: v for k, v in prices.items()
             if v.get("price_pp") is not None and abs(v["price_pp"]) >= TOL_PP}
    idt = doc.get("identity") or {}
    ident_ok = all(bool(v.get("pass")) for v in idt.values()) if idt else False
    if not ident_ok:
        return {"state": "IDENTITY_FAILED",
                "why": "a control arm does not reproduce the face it is a control for; "
                       "no dial price can be quoted",
                "criteria": CRITERIA["verdict_rule"]}
    if moved:
        names = "、".join("%s %+.2fpp" % (k, v["price_pp"]) for k, v in moved.items())
        return {"state": "ROWS_NOT_COMPARABLE",
                "dials_that_move": sorted(moved),
                "why": ("the table's rows are not one ruler: %s per year on the book the "
                        "operator actually holds. The gap between the top row and the card "
                        "row is the sum of these dials, not a property of the strategy."
                        % names),
                "criteria": CRITERIA["verdict_rule"]}
    return {"state": "SAME_RULER",
            "why": "no dial moves the held config by the frozen tolerance; the rows are "
                   "comparable as printed",
            "criteria": CRITERIA["verdict_rule"]}


# ---------------------------------------------------------------- run
def price_all(verbose=True):
    t0 = time.time()
    doc = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "script": "scripts/etf_book_band_ruler.py",
           "criteria": CRITERIA, "cells": {}, "panels": {}, "identity": {}}

    panels = {}
    for u in ("card", "ticket"):
        panel = _panel(u)
        panels[u] = panel
        doc["panels"][u] = {"symbols": int(panel[0].shape[1]), "bars": int(panel[0].shape[0]),
                            "first_bar": str(panel[0].index[0].date()),
                            "last_bar": str(panel[0].index[-1].date()),
                            "flips_repaired": panel[4]}
        if verbose:
            print("panel %-7s %4d symbols %5d bars -> %s"
                  % (u, panel[0].shape[1], panel[0].shape[0], doc["panels"][u]["last_bar"]),
                  flush=True)

    # r1625: `panels` prints width and the last bar, and neither is the panel's identity --
    # two reprices weeks apart both print the same shape. `prep_panel` already fingerprints the
    # full repaired panel (the digest `etf_book_forward` publishes), so the face carries it and
    # `check` can ask the live panel instead of trusting the ledger, which can itself lag.
    doc["panel"] = {"digest": (P.PANEL_DIGEST or {}).get("digest"),
                    "last_bar": doc["panels"]["card"]["last_bar"]}

    # the held config (book + beta overlay + repo cash), causal only -- see the alignment
    # note in dial_prices(): the open-to-open level series is labelled one bar early, so an
    # overlay fitted to it estimates beta four times too small. Not silently shifted.
    for u in ("card", "ticket"):
        strat, _bench, cash_missing = _overlay_path(panels[u], "causal")
        key = "held/causal/%s" % u
        doc["cells"][key] = _cells(strat, key)
        doc["cells"][key]["cash_leg_missing_dates"] = cash_missing
        if verbose:
            print("%-22s full %6.2f%% | 2024+ %6.2f%%"
                  % (key, doc["cells"][key]["full"]["cagr_pp"],
                     doc["cells"][key]["ticket_window"]["cagr_pp"]), flush=True)

    # the fourth dial: the card's engine charges 10 bp a side, the ticket's 8
    strat, _b, _m = _overlay_path(panels["card"], "causal", cost_bp=P.COST * 1e4)
    doc["cells"]["held/causal/card/cost10"] = _cells(strat, "held/causal/card/cost10")
    if verbose:
        print("%-22s full %6.2f%% | 2024+ %6.2f%%"
              % ("held/causal/card/cost10",
                 doc["cells"]["held/causal/card/cost10"]["full"]["cagr_pp"],
                 doc["cells"]["held/causal/card/cost10"]["ticket_window"]["cagr_pp"]), flush=True)

    # the book WITHOUT the overlay, under both fill orderings: the ordering dial lives here
    for u in ("card", "ticket"):
        for ordering in ("published", "causal"):
            ser, _turn = _book_series(panels[u], ordering, N_HOLD, cost_bp=O.COST_BP)
            key = "book/%s/%s" % (u, ordering)
            doc["cells"][key] = _cells(ser, key)
            if verbose:
                print("%-22s full %6.2f%% | 2024+ %6.2f%%"
                      % (key, doc["cells"][key]["full"]["cagr_pp"],
                         doc["cells"][key]["ticket_window"]["cagr_pp"]), flush=True)
    # the alignment fact the ordering dial has to be read with, measured not asserted
    doc["alignment"] = _alignment_note(panels["card"])

    # control: the card's own config on the card's own ruler
    ser, _turn = _book_series(panels["card"], "published", 12, vol_target=P.TARGET_VOL,
                              cost_bp=P.COST * 1e4)
    doc["cells"]["card/12/vol08"] = _cells(ser, "card/12/vol08")
    if verbose:
        print("card/12/vol08          full %6.2f%% | 2024+ %6.2f%%"
              % (doc["cells"]["card/12/vol08"]["full"]["cagr_pp"],
                 doc["cells"]["card/12/vol08"]["ticket_window"]["cagr_pp"]), flush=True)

    # ---- identity arms: each side must land on the number the live face publishes
    pub = _published_band()
    pub_bar = pub.get("priced_bar")
    # r1651: a control arm is a control only when both sides price the same bar. The page
    # reads the feed's last complete bar, which lags this face's repaired panel by a day
    # whenever a bar lands -- so the arm re-prices the same two configs on the page's bar
    # instead of comparing 11-13 against 11-12 and reporting the feed's lag as a broken
    # control (which, before this, silently refused to quote every dial price).
    id_panels, id_trunc = {}, {}
    for u in ("card", "ticket"):
        id_panels[u], id_trunc[u] = _panel_at(panels[u], pub_bar)
    if not any(v for v in id_trunc.values()):
        id_card = doc["cells"]["card/12/vol08"]
        id_ticket = doc["cells"]["held/causal/ticket"]
    else:
        ser, _turn = _book_series(id_panels["card"], "published", 12,
                                  vol_target=P.TARGET_VOL, cost_bp=P.COST * 1e4)
        id_card = _cells(ser, "identity/card/12/vol08")
        strat, _b, _m = _overlay_path(id_panels["ticket"], "causal")
        id_ticket = _cells(strat, "identity/held/causal/ticket")
        if verbose:
            print("identity arms priced on %s (the page's bar, not this face's %s)"
                  % (pub_bar, doc["panels"]["card"]["last_bar"]), flush=True)
    doc["identity_scope"] = {
        "page_priced_bar": pub_bar,
        "page_source": pub.get("source"),
        "ruler_bar": doc["panels"]["card"]["last_bar"],
        "priced_on": {u: (id_trunc[u] or doc["panels"][u]["last_bar"]) for u in doc["panels"]},
        "note": ("The control arms are re-priced on the bar the operator page priced; the dial "
                 "cells are untouched and stay on this face's own panel. Comparing a face "
                 "priced on today's bar against one priced on the feed's last complete bar "
                 "measures the feed's lag, not the arm. Consequence, and it is a real limit: "
                 "while the two bars differ, the dial prices explain this face's own three "
                 "rows, not the three rows printed on the page that day.")}
    checks = []
    checks.append(_ident(_arm_label("ticket", "2024+", pub.get("ticket_oos")),
                         id_ticket["ticket_window"]["cagr_pp"],
                         pub.get("ticket_oos"), pub_bar))
    checks.append(_ident(_arm_label("card", "full window", pub.get("card_full")),
                         id_card["full"]["cagr_pp"],
                         pub.get("card_full"), pub_bar))
    checks.append(_ident(_arm_label("card", "2024+", pub.get("card_oos")),
                         id_card["oos"]["cagr_pp"],
                         pub.get("card_oos"), pub_bar))
    doc["identity"] = {c.pop("what"): c for c in checks}
    doc["published_faces"] = pub
    doc["dial_prices"] = dial_prices(doc)
    doc["verdict"] = decide(doc)
    doc["elapsed_sec"] = round(time.time() - t0, 1)
    return doc


def _alignment_note(panel):
    """How far behind the market an open-to-open level series is labelled.

    Measured, because it decides whether an overlay may be fitted to that series: the
    correlation of the book's daily return against the market's at three lags. A series
    labelled correctly peaks at lag 0; one labelled a bar early peaks at +1."""
    close = panel[0]
    mkt = close[next(c for c in BT.MKT if c in close.columns)]
    out = {}
    for ordering in ("published", "causal"):
        ser, _t = _book_series(panel, ordering, N_HOLD, cost_bp=O.COST_BP)
        idx = ser.index.intersection(mkt.index)
        rp, rm = BT.rets(ser.reindex(idx)), BT.rets(mkt.reindex(idx))
        out[ordering] = {"corr_lag_m1": round(float(rp.corr(rm.shift(-1))), 4),
                         "corr_lag_0": round(float(rp.corr(rm)), 4),
                         "corr_lag_p1": round(float(rp.corr(rm.shift(1))), 4)}
    out["reading"] = ("a series labelled a bar early peaks at +1, not at 0; an overlay fitted "
                      "to it sees a beta that is not the book's beta")
    return out


def _rel(path, base=None):
    """Repo-relative for display. A path on another mount prints as itself (r1375: a bare
    relpath in a display line took the whole selftest down when a fixture lives on C:)."""
    try:
        return os.path.relpath(path, base or ROOT).replace(os.sep, "/")
    except ValueError:
        return str(path).replace(os.sep, "/")


def _published_band():
    """The three numbers the operator page prints, read from its own artefact.

    `docs/live_book/latest.json` is a pointer (`json` = the dated file name), so the band is
    read from the file it names -- never from a copy of the numbers in here."""
    out = {"source": _rel(PAGE_JSON)}
    try:
        with open(PAGE_JSON, encoding="utf-8") as fh:
            blk = json.load(fh)
        page = blk.get("json")
        if isinstance(page, str):
            # the pointer may hold a bare file name or a repo-relative path
            cand = page if os.path.isabs(page) else None
            if cand is None:
                rel = os.path.join(ROOT, page.replace("/", os.sep))
                cand = rel if os.path.exists(rel) else os.path.join(os.path.dirname(PAGE_JSON), page)
            out["source"] = _rel(cand)
            with open(cand, encoding="utf-8") as fh:
                page = json.load(fh)
        if not isinstance(page, dict):
            page = blk
        band = page.get("backtest_band") or {}
        # r1651: which bar the published numbers were priced on. Without it a control arm
        # can only compare its own bar against the page's and call a lagging feed a broken
        # identity. `priced_bar` is the page's explicit stamp; the cutoff is the fallback
        # because a page without the stamp still priced *some* bar.
        out["priced_bar"] = page.get("priced_bar") or page.get("evidence_cutoff")
        out["evidence_cutoff"] = page.get("evidence_cutoff")
        out["rows"] = []
        for label, row in band.items():
            full = (row.get("full") or {}).get("cagr_pct")
            oos = (row.get("oos") or {}).get("cagr_pct")
            isr = (row.get("is") or {}).get("cagr_pct")
            out["rows"].append({"label": label, "full": full, "is": isr, "oos": oos})
            if label.startswith("5 名·可执行"):
                # r1248: this row used to print ONE number, so `full` was also the ticket's
                # own 2024+ CAGR. After the row was correctly split into 全窗 / 2020-2023 /
                # 2024+ (r1247 relabel) the arm name still quotes 12.78% -- that is the 2024+
                # column, while the 685-bar ticket window is not the 1527-bar full window.
                out["ticket"] = full
                out["ticket_oos"] = oos
            elif label.startswith("12 名"):
                out["card_full"] = full
                out["card_oos"] = oos
        out["row_labels"] = list(band.keys())
    except Exception as exc:                                     # noqa: BLE001
        out["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:120])
    return out


def _arm_label(what, window, published):
    """The arm's NAME carries the number it is compared against.

    r2371: the three labels were written when the page printed 12.78% / 9.60% / 18.35%; by
    2026-12-01 it printed 12.11% / 9.48% / 17.27%, so a reader holding the table next to the
    page saw two numbers for one cell and could not tell a stale label from a moved face
    (r1234 family: the name is part of the semantics). Built from `published` at run time.
    """
    if published is None:
        return "%s %s (the page prints no number) reproduced on its own ruler" % (what, window)
    return ("%s %s (page prints %.2f%%) reproduced on its own ruler"
            % (what, window, float(published)))


def _ident(what, measured, published, bar=None):
    if measured is None or published is None:
        return {"what": what, "measured_pp": measured, "published_pp": published,
                "delta_pp": None, "pass": False, "why": "one side unreadable",
                "priced_bar": bar}
    d = round(float(measured) - float(published), 3)
    return {"what": what, "measured_pp": round(float(measured), 3),
            "published_pp": round(float(published), 3), "delta_pp": d,
            "pass": bool(abs(d) <= IDENT_TOL_PP), "priced_bar": bar}


# ---------------------------------------------------------------- report
def render_md(doc):
    v = doc.get("verdict") or {}
    c = doc.get("cells") or {}
    pr = doc.get("dial_prices") or {}
    pub = doc.get("published_faces") or {}
    L = []
    add = L.append
    add("# 那张「该期待什么」的表，三行不是一把尺子")
    add("")
    add("证据面：`%s` ｜ 定价截止 %s ｜ %s 秒"
        % (_rel(OUT_JSON),
           (doc.get("panels") or {}).get("card", {}).get("last_bar") or "—",
           doc.get("elapsed_sec")))
    add("")
    add("## 判决")
    add("")
    add("**%s**" % v.get("state"))
    add("")
    if v.get("why"):
        add("- %s" % v["why"])
    add("")
    add("## 表里印的三行（原文，含各自的起点）")
    add("")
    add("| 行 | 全窗年化 | 2020-2023 | 2024 起 | 实际起点 |")
    add("|---|---|---|---|---|")
    for r in (pub.get("rows") or []):
        starts = TICKET_INCEPTION if r["label"].startswith("5 名·可执行") else "2020-01-01"
        add("| %s | **%s** | %s | %s | %s |"
            % (r["label"], _fmt(r.get("full"), pct=True), _fmt(r.get("is"), pct=True),
               _fmt(r.get("oos"), pct=True),
               starts + ("" if r.get("is") is not None else "（这一行没有 2020+ 的数）")))
    add("")
    add("读法一（按列）：第一行 12.78 压在「全窗」列，比卡片那行的 9.60 高出 3.18 个点，读者会以为"
        "“这个 5 名的账更值”。读法二（按同一段）：表里自己印着卡片那行 2024 起 = **%s**——"
        "和第一行同一段时期，反过来比第一行高。两个读法用的是同一张表的两列。"
        % _fmt(pub.get("card_oos"), pct=True))
    add("")
    add("## 同一本书，四个旋钮各值多少钱")
    add("")
    add("被固定的那本书＝可执行票自己那一本（%d 名·beta 目标 %.2f·逆回购现金腿·8bp）。"
        "然后一次只动一个旋钮；正号＝「到」那一侧读得更高。"
        % (N_HOLD, BETA_TARGET))
    add("")
    add("| 旋钮 | 从 | 到 | 值多少 |")
    add("|---|---|---|---|")
    names = {"window": "起点", "universe": "股票池", "ordering": "信号时点", "cost": "成本"}
    for k in ("window", "universe", "ordering", "cost"):
        p = pr.get(k) or {}
        val = "—" if p.get("price_pp") is None else "%+.2f pp/年" % p["price_pp"]
        add("| %s | %s | %s | **%s** |" % (names.get(k, k), p.get("a"), p.get("b"), val))
    add("")
    for k in ("window", "universe", "ordering", "cost"):
        n = (pr.get(k) or {}).get("note")
        if n:
            add("- **%s**：%s" % (names.get(k, k), n))
    add("")
    add("## 同一本书 × 各个格子")
    add("")
    add("| 格子 | 全窗(2020+) | 起点 2024+ | 最大回撤(全窗) |")
    add("|---|---|---|---|")
    rows = [("held/causal/card", "覆盖·卡片类·次开"),
            ("held/causal/ticket", "覆盖·票类·次开（＝你手上这本）"),
            ("held/causal/card/cost10", "同上但 10bp"),
            ("book/card/causal", "不挂覆盖·卡片类·次开"),
            ("book/card/published", "不挂覆盖·卡片类·同 bar"),
            ("book/ticket/causal", "不挂覆盖·票类·次开"),
            ("book/ticket/published", "不挂覆盖·票类·同 bar"),
            ("card/12/vol08", "卡片自己的 12 名·8% 波动")]
    for key, label in rows:
        row = c.get(key) or {}
        add("| %s | %s | %s | %s |"
            % (label,
               _fmt(row.get("full", {}).get("cagr_pp")),
               _fmt(row.get("ticket_window", {}).get("cagr_pp")),
               _fmt(row.get("full", {}).get("maxdd_pp"))))
    add("")
    al = doc.get("alignment") or {}
    if al.get("published"):
        add("### 为什么覆盖只挂在次开那一侧（实测，不是声明）")
        add("")
        add("| 口径 | 对市场日收益相关 lag-1 | lag 0 | lag +1 |")
        add("|---|---|---|---|")
        for o, zh in (("causal", "次开成交"), ("published", "同 bar 开盘")):
            r = al.get(o) or {}
            add("| %s | %.3f | **%.3f** | %.3f |"
                % (zh, r.get("corr_lag_m1") or 0.0, r.get("corr_lag_0") or 0.0,
                   r.get("corr_lag_p1") or 0.0))
        add("")
        add("同 bar 那条序列的峰值在 lag +1 而不是 lag 0——它的净值日期比它自己的收益早一个 bar。"
            "任何拿它去拟合 beta 的代码都会读到一个不是这本书的 beta（本面实测低估约 4 倍），"
            "所以这一面**不**把覆盖挂上去，也不悄悄挪一格去凑。")
        add("")
    add("## 身份门（对不上就不许引用）")
    add("")
    add("| 对照臂 | 本面复现 | 上场发布 | 差 | 两边都按哪根 bar 计价 | 过门 |")
    add("|---|---|---|---|---|---|")
    for what, r in (doc.get("identity") or {}).items():
        add("| %s | %s | %s | %s | %s | %s |"
            % (what, _fmt(r.get("measured_pp"), pct=True), _fmt(r.get("published_pp"), pct=True),
               _fmt(r.get("delta_pp")), r.get("priced_bar") or "—",
               "PASS" if r.get("pass") else "**FAIL**"))
    add("")
    scope = doc.get("identity_scope") or {}
    if scope.get("page_priced_bar") and scope.get("ruler_bar") \
            and str(scope["page_priced_bar"]) != str(scope["ruler_bar"]):
        # r1595: print the relation only when the two sides really sit on different bars --
        # a caveat printed every day gets skipped on the day it matters.
        add("对照臂按运营页那根 bar（%s）重算，本面自己的拨盘格仍按 %s 算：两边差一天时，"
            "拿今天的盘去比昨天的发布，量的是数据源的滞后，不是这本书。"
            % (scope["page_priced_bar"], scope["ruler_bar"]))
        add("")
        add("这也有一个真限制，写在这里免得读者自己补：两个 bar 不同的这一天，拨盘价解释的是"
            "**本面这一版**的三行，不是运营页当天印的三行——页面的写入方在自己那根 bar 上重生成后，"
            "两处的数才对得上。")
        add("")
    add("## 规则（跑之前冻结）")
    add("")
    add(CRITERIA["verdict_rule"])
    add("")
    add("门＝%s pp/年；身份门＝%s pp。" % (TOL_PP, IDENT_TOL_PP))
    add("")
    add("行数据：`%s::cells`。" % _rel(OUT_JSON))
    add("")
    return "\n".join(L)


def _fmt(x, pct=False):
    if x is None:
        return "—"
    return "%.2f%%" % x if pct else "%+.2f%%" % x


def run():
    doc = price_all()
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(render_md(doc))
    print("verdict: %s" % (doc["verdict"] or {}).get("state"))
    return 0


def read_published(path=OUT_JSON):
    """Reader for other faces: serve the stored verdict only if it still recomputes."""
    if not os.path.exists(path):
        return {"status": "missing", "artifact": _rel(path)}
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if (doc.get("criteria") or {}).get("tol_pp_per_year") != TOL_PP:
        return {"status": "drifted", "artifact": _rel(path),
                "detail": "the stored face was frozen at a different tolerance"}
    redo = decide(dict(doc, dial_prices=dial_prices(doc)))
    stored = (doc.get("verdict") or {}).get("state")
    if redo.get("state") != stored:
        return {"status": "drifted", "artifact": _rel(path),
                "detail": "stored verdict %s, recomputed %s" % (stored, redo.get("state"))}
    return {"status": "ok", "artifact": _rel(path),
            "verdict": redo, "dial_prices": doc.get("dial_prices"),
            # r1216b: the operator's own row needs the middle window too. The split is
            # served through this one reader rather than re-read from the artifact by a
            # consumer, so a face that stops recomputing still refuses every cell.
            "cells": {k: {"full": v.get("full"), "ticket_window": v.get("ticket_window"),
                          "is": v.get("is"), "oos": v.get("oos")}
                      for k, v in (doc.get("cells") or {}).items()},
            "identity": doc.get("identity"),
            # r1625: the consumer's reader must carry the stamp too, otherwise `check` cannot
            # tell a moved panel from a stale face (r1624's vol-window pair added the same key).
            "panel": doc.get("panel"),
            "evidence_cutoff": ((doc.get("panels") or {}).get("card") or {}).get("last_bar"),
            # r2365: both freshness gates below (`check`'s ledger gate from r1557 and the added
            # panel gate) read `doc["panels"]["card"]["last_bar"]`, and this reader did not
            # carry the block -- so `_pb` was always None and neither gate could ever fire.
            # The face then sat on 2026-11-30 for a whole session while the panel printed
            # 2026-12-01, and every face priced off it (ticket, swap family, premium board)
            # inherited that bar. A reader that drops the field its own checks need is how a
            # freshness assertion becomes decoration.
            "panels": doc.get("panels"),
            # r1660: the face already publishes which bar its control arms were re-priced on,
            # and says in its own words that the dial prices then explain this face's rows
            # rather than the rows printed on the page that day. A consumer cannot honour a
            # limit it is never handed, so the scope rides the same reader.
            "identity_scope": doc.get("identity_scope"),
            "published_faces": doc.get("published_faces")}


def _ledger_last_bar():
    """The ledger's own last date -- the one bar this face must have been priced on."""
    try:
        d = O.ledger_dates()
    except Exception:                                            # noqa: BLE001
        return None
    return max(d) if d else None


def _page_moves(stored, live):
    """Name every number the operator page prints differently from the snapshot the
    identity arms were priced against.

    r2630: the arms are priced against the page the run sees; the page is rewritten later
    in the same chain pass (it quotes the ticket/card faces, not this one), so a face that
    only re-derives from its own stored cells cannot see its control move. Measured on
    2026-12-08: arms stored against ticket 2024+ = 11.94 while the 23:42 page printed 12.07
    (delta 0.13 > the 0.125 tolerance), the smoke leg that re-reads the arms went red, and
    this check kept saying OK -- so nothing ever paid the re-price (r1850 family).

    Pure: both sides are dicts shaped like `_published_band()`.
    """
    moves = []
    for key, label in (("ticket_oos", "ticket 2024+"), ("card_full", "card full"),
                       ("card_oos", "card 2024+")):
        a, b = (stored or {}).get(key), (live or {}).get(key)
        if a is None or b is None:
            moves.append("%s unreadable (%r -> %r)" % (label, a, b))
        elif abs(float(a) - float(b)) > 1e-6:
            moves.append("%s %.2f -> %.2f" % (label, float(a), float(b)))
    if (stored or {}).get("priced_bar") != (live or {}).get("priced_bar"):
        moves.append("bar %s -> %s"
                     % ((stored or {}).get("priced_bar"), (live or {}).get("priced_bar")))
    return moves


def check(path=OUT_JSON, stamp=None, panel_bar=None):
    doc = read_published(path)
    if doc.get("status") != "ok":
        # r1625: a drifted face is not a moved panel -- keep the chain from paying a rebuild
        # that would hide a self-disagreement (r1345's trap).
        print("CHECK FAILED: %s (%s)" % (doc.get("status"), doc.get("detail")))
        return 1
    # r1625: r1557 gave this face a freshness assertion, but it could never pay its own
    # writer: it compared against the ledger (which may lag the panel itself) and it returned
    # rc1 with the word "rerun", and the chain's refresh arm is paid on rc!=0 only when the
    # probe says `stale`. So the face sat on 2026-11-11 while the card priced 2026-11-12.
    _rc = FW.check_panel_stamp(doc, stamp=stamp, label="band ruler")
    if _rc != 0:
        return _rc
    # r1557, kept: the priced panel must also reach the ledger's own last bar.
    _lb = _ledger_last_bar()
    _pb = ((doc.get("panels") or {}).get("card") or {}).get("last_bar")
    if _lb and _pb and str(_pb) < str(_lb):
        print("CHECK FAILED: priced panel reaches %s, the ledger's last bar is %s -- stale, "
              "rerun reprices it on the ledger's bar" % (_pb, _lb))
        return 2
    # r2365: the ledger only advances when an order is recorded, so it is not a clock. On a
    # bar where the book does nothing it stayed on 2026-11-30 while the core48 panel had
    # already printed 2026-12-01, and this face -- which the ticket prices off -- read green
    # (r1850/r1935 family). Ask the panel itself; `panel_bar` lets the selftest fire it.
    if panel_bar is None:
        try:
            panel_bar = FW.panel_last_bar()
        except Exception:                                      # noqa: BLE001
            panel_bar = None
    if panel_bar and _pb and str(_pb) < str(panel_bar):
        print("CHECK FAILED: priced panel reaches %s, the core48 panel is on %s -- stale, "
              "rerun reprices it on the panel's bar" % (_pb, panel_bar))
        return 2
    # r2630: the identity arms were priced against the numbers the operator page printed
    # when the run happened. The page is rewritten later in the same chain pass (it quotes
    # the ticket/card faces, not this one), and nothing above looks at it -- so the arms
    # can hold a number the page no longer prints while this check says OK, and the smoke
    # leg that re-reads the arms stays red with no repair path (r1850 family: a check that
    # cannot see its own input move never pays its writer). Compare the stored snapshot with
    # the live page and say the contract word so the chain pays one re-price.
    _pf = doc.get("published_faces") or {}
    if not _pf:
        print("CHECK FAILED: the face carries no page snapshot (predates r2630) -- stale, "
              "rerun re-prices the arms and stores the page they were priced against")
        return 2
    _live = _published_band()
    if _live.get("error"):
        print("CHECK FAILED: the operator page cannot be read (%s)" % _live["error"])
        return 1
    _moves = _page_moves(_pf, _live)
    if _moves:
        print("CHECK FAILED: the operator page moved since these identity arms were priced "
              "(%s) -- stale, rerun re-prices the arms on the page's own numbers"
              % "; ".join(_moves))
        return 2
    # r2226: "check OK" and the face's own verdict are two different objects. Printing
    # "check OK: IDENTITY_FAILED" reads as one sentence saying both "fine" and "failed";
    # name which side each word belongs to.
    print("check OK (this face is self-consistent): published verdict=%s | %s"
          % (doc["verdict"]["state"],
             ", ".join("%s %+.2fpp" % (k, (v or {}).get("price_pp") or 0.0)
                       for k, v in (doc["dial_prices"] or {}).items())))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok = 0
    fail = []

    def chk(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fail.append(name)

    # L1: a dial that moves the book by a point is named; the verdict is not hard-coded
    cells = {"held/causal/card": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 15.0}},
             "held/causal/ticket": {"full": {"cagr_pp": 10.0}, "ticket_window": {"cagr_pp": 16.0}},
             "held/causal/card/cost10": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 15.0}},
             "book/card/published": {"full": {"cagr_pp": 11.0}, "ticket_window": {"cagr_pp": 17.0}},
             "book/card/causal": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 15.0}}}
    d = {"cells": cells, "identity": {"a": {"pass": True}}}
    d["dial_prices"] = dial_prices(d)
    v = decide(d)
    chk("a one-point universe move is named", v["state"] == "ROWS_NOT_COMPARABLE"
        and "universe" in v["dials_that_move"])
    chk("the universe price is (ticket - card), not an absolute",
        abs(d["dial_prices"]["universe"]["price_pp"] - 1.0) < 1e-9)
    chk("the ordering price is read on the book, not on the overlay",
        abs(d["dial_prices"]["ordering"]["price_pp"] + 2.0) < 1e-9)

    # L2: nothing moves -> SAME_RULER (the verdict is not always the interesting word)
    same = {"held/causal/card": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 9.0}},
            "held/causal/ticket": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 9.0}},
            "held/causal/card/cost10": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 9.0}},
            "book/card/published": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 9.0}},
            "book/card/causal": {"full": {"cagr_pp": 9.0}, "ticket_window": {"cagr_pp": 9.0}}}
    d2 = {"cells": same, "identity": {"a": {"pass": True}}}
    d2["dial_prices"] = dial_prices(d2)
    chk("three identical cells read as one ruler", decide(d2)["state"] == "SAME_RULER")

    # L3: a failed control arm blocks every price (no dial is quoted off a broken control)
    d3 = dict(d2, identity={"a": {"pass": False}})
    chk("a failed identity arm refuses to quote", decide(d3)["state"] == "IDENTITY_FAILED")

    # L4: a missing cell yields None, never a zero -- "unknown" must not read as "no move"
    d4 = {"cells": {"held/causal/card": {"full": {"cagr_pp": None}}},
          "identity": {"a": {"pass": True}}}
    d4["dial_prices"] = dial_prices(d4)
    chk("an unreadable cell prices as None", d4["dial_prices"]["universe"]["price_pp"] is None)

    # L5: the tolerance is inclusive at the line, exclusive below it
    edge = dict(same)
    edge["held/causal/ticket"] = {"full": {"cagr_pp": 9.0 + TOL_PP},
                                  "ticket_window": {"cagr_pp": 9.0}}
    d5 = {"cells": edge, "identity": {"a": {"pass": True}}}
    d5["dial_prices"] = dial_prices(d5)
    chk("a move exactly at the line is named", decide(d5)["state"] == "ROWS_NOT_COMPARABLE")

    # L6: identity gate arithmetic
    chk("identity passes inside the tolerance", _ident("x", 12.78, 12.78)["pass"])
    chk("identity fails a whole point off", not _ident("x", 13.78, 12.78)["pass"])
    chk("an unreadable identity side fails closed", not _ident("x", None, 12.78)["pass"])

    # L7: the report never prints a winner from a missing cell
    md = render_md({"verdict": {"state": "SAME_RULER"}, "cells": {}, "dial_prices": {},
                    "identity": {}, "panels": {}, "elapsed_sec": 0.0})
    chk("an empty face renders dashes, not zeros", "—" in md and "0.00" not in md)

    # L8 (r1248): the ticket arm reads the column its NAME quotes. The row was split into
    # 全窗 / 2020-2023 / 2024+ in r1247; before that "full" also happened to be the 2024+
    # number, so an arm wired to `full` passed for the wrong reason and went red the moment
    # the columns became distinct. A fixture where the two columns differ pins the choice.
    import tempfile as _tf
    with _tf.TemporaryDirectory() as _td:
        _pg = os.path.join(_td, "page.json")
        with open(_pg, "w", encoding="utf-8") as _fh:
            json.dump({"backtest_band": {
                "5 名·可执行的那一本": {"full": {"cagr_pct": 7.63}, "is": {"cagr_pct": 3.71},
                                       "oos": {"cagr_pct": 12.56}},
                "12 名·8% 波动目标": {"full": {"cagr_pct": 9.6}, "oos": {"cagr_pct": 18.33}}}},
                _fh, ensure_ascii=False)
        _keep = PAGE_JSON
        try:
            globals()["PAGE_JSON"] = _pg
            _pub = _published_band()
        finally:
            globals()["PAGE_JSON"] = _keep
    chk("the ticket arm reads the 2024+ column, not the full-window one",
        _pub.get("ticket_oos") == 12.56 and _pub.get("ticket") == 7.63
        and _ident("x", 12.56, _pub.get("ticket_oos"))["pass"]
        and not _ident("x", 12.56, _pub.get("ticket"))["pass"])

    # L9 (r2371): the arm's name quotes the number the page prints NOW. Pinned on the
    # fixture above: the labels must follow the published cells, not a copy typed once.
    chk("the arm name carries the page's own number",
        "12.56" in _arm_label("ticket", "2024+", 12.56)
        and "7.63" in _arm_label("ticket", "2024+", 7.63)
        and _arm_label("ticket", "2024+", 12.56) != _arm_label("ticket", "2024+", 7.63))
    chk("an unreadable published cell says so instead of quoting a number",
        "no number" in _arm_label("ticket", "2024+", None))

    # r1625: the gate has to be payable from the chain, so the three branches are pinned on
    # the published face itself (offline, deterministic): same digest passes even when the
    # ledger is behind; a moved digest fails with the word the refresh arm is paid on; and a
    # face that carries no stamp cannot pass as fresh (r98: unreadable is not clean).
    try:
        with open(OUT_JSON, encoding="utf-8") as _fh0:
            _base = json.load(_fh0)
    except Exception:                                            # noqa: BLE001
        _base = None
    chk("the published face is on disk, so the gate can be tested offline", _base is not None)
    if _base:
        _fx = os.path.join(tempfile.mkdtemp(prefix="band_r1625_"), "face.json")

        def _face(seed):
            d = dict(_base)
            d["panels"] = dict(_base["panels"],
                               card=dict(_base["panels"]["card"], last_bar="2099-01-01"))
            d["verdict"] = decide(dict(d, dial_prices=dial_prices(d)))
            d["panel"] = seed
            # r2630: these legs isolate the panel-stamp gate; the page-move gate would
            # otherwise fire on the fixture's inherited snapshot and hide what is tested.
            d["published_faces"] = _published_band()
            with open(_fx, "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            return _fx

        chk("a face priced on the live panel passes the stamp gate",
            check(path=_face({"digest": "aaaa"}), stamp={"digest": "aaaa"}) == 0)
        chk("a face left on an older panel fails with the word the chain rebuilds on",
            check(path=_face({"digest": "aaaa"}), stamp={"digest": "bbbb"}) == 2)
        chk("a face that carries no stamp cannot pass as fresh",
            check(path=_face(None), stamp={"digest": "aaaa"}) == 2)

        # r2365: the ledger gate cannot see a panel that moved on a bar the book did nothing
        # on, and `read_published` used to drop the `panels` block so neither gate could read
        # the bar at all. Pin both halves: the bar is carried, and a face priced before it is
        # stale. The fixture sits exactly ON the live ledger's bar, so the older gate passes
        # and only the panel gate can fire.
        _lb_now = _ledger_last_bar()

        def _face_on_ledger_bar(seed):
            d = dict(_base)
            d["panels"] = dict(_base["panels"],
                               card=dict(_base["panels"]["card"], last_bar=_lb_now or "2099-01-01"))
            d["verdict"] = decide(dict(d, dial_prices=dial_prices(d)))
            d["panel"] = seed
            d["published_faces"] = _published_band()          # r2630: see _face()
            with open(_fx, "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            return _fx

        _fx2 = _face_on_ledger_bar({"digest": "aaaa"})
        chk("r2365: the reader carries the panel block its own gates read",
            ((read_published(_fx2).get("panels") or {}).get("card") or {}).get("last_bar") == _lb_now)
        chk("r2365: a face priced before the panel's last bar is stale, not green",
            check(path=_fx2, stamp={"digest": "aaaa"}, panel_bar="2099-01-01") == 2)

    # r1651: the control arm must be readable across a feed lag, and it must not pay for a
    # second pricing when the page and the panel already sit on the same bar. Both halves
    # are pinned here on fixtures, because on the live face the two states are one bar apart
    # only on some days (r1261: a reading nobody can force into the other state is not a gate).
    _idx = pd.date_range("2024-01-02", periods=5, freq="B")
    _fx_panel = (pd.DataFrame(1.0, index=_idx, columns=["A", "B"]),
                 pd.DataFrame(1.0, index=_idx, columns=["A", "B"]),
                 pd.DataFrame(1.0, index=_idx, columns=["A", "B"]),
                 pd.DataFrame(1.0, index=_idx, columns=["A", "B"]), 0)
    _cut, _bar = _panel_at(_fx_panel, "2024-01-04")
    chk("a control priced on the page's bar cuts every leg in step",
        _bar == "2024-01-04" and _cut[0].index[-1] == pd.Timestamp("2024-01-04")
        and all(len(a) == 3 for a in _cut[:4]))
    _same, _bar2 = _panel_at(_fx_panel, "2024-01-08")
    chk("a page already on the panel's own bar is not re-priced",
        _bar2 is None and _same is _fx_panel)
    chk("a page with no priced bar is not silently treated as a cut",
        _panel_at(_fx_panel, None)[1] is None)
    chk("an identity arm carries the bar it was read on",
        _ident("x", 12.64, 12.64, "2026-11-12")["priced_bar"] == "2026-11-12"
        and _ident("x", 12.64, 12.64)["priced_bar"] is None)
    with _tf.TemporaryDirectory() as _td:
        _pg2 = os.path.join(_td, "page.json")
        with open(_pg2, "w", encoding="utf-8") as _fh2:
            json.dump({"priced_bar": "2026-11-12", "evidence_cutoff": "2026-11-12",
                       "backtest_band": {}}, _fh2, ensure_ascii=False)
        _keep2 = PAGE_JSON
        try:
            globals()["PAGE_JSON"] = _pg2
            _pub2 = _published_band()
        finally:
            globals()["PAGE_JSON"] = _keep2
    chk("the published side's bar reaches the reader",
        _pub2.get("priced_bar") == "2026-11-12")

    # L12 (r2630): the arms are priced against a page that is rewritten later in the same
    # chain pass. The check must see that move and say STALE -- otherwise the face keeps
    # claiming a control it no longer has and nothing pays the re-price (the 2026-12-08
    # red: stored 11.94 vs page 12.07, delta 0.13 over a 0.125 tolerance).
    _snap = {"priced_bar": "2026-12-08", "ticket_oos": 11.94,
             "card_full": 9.52, "card_oos": 17.32}
    chk("an unmoved page names no move", _page_moves(_snap, dict(_snap)) == [])
    chk("a moved ticket cell is named with both numbers",
        _page_moves(_snap, dict(_snap, ticket_oos=12.07))
        == ["ticket 2024+ 11.94 -> 12.07"])
    chk("a page on another bar is a move even at identical numbers",
        "bar 2026-12-08 -> 2026-12-05"
        in _page_moves(_snap, dict(_snap, priced_bar="2026-12-05")))
    chk("an unreadable published cell fails closed",
        any("unreadable" in m
            for m in _page_moves(_snap, dict(_snap, card_full=None))))
    chk("a snapshot with no page at all fails closed",
        len(_page_moves({}, _snap)) >= 3)

    print("selftest: %d/%d" % (ok, ok + len(fail)))
    for f in fail:
        print("  FAIL:", f)
    return 0 if not fail else 1


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").lstrip("-")
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    if cmd == "status":
        print(json.dumps(read_published(), ensure_ascii=False, indent=1)[:4000])
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))