"""ETF composite book -- the same book, sold at a stated beta, with a real cash leg.

Five rounds of stress tests (r1251-r1255) ended on three findings worth acting on:

  * the package's value is the removal of the phase choice, never alpha (p=0.62);
  * 66% of its 2024+ lead over its own equal weight was just extra beta (0.295 vs 0.066);
  * the cash remainder is worth reals: observed GC001 repo (2.09%/yr) beats a flat 0%
    by +1.53/+1.00/+0.46pp at beta 0.10/0.20/0.30.

This script turns those into the only artefact that can actually be executed: a daily
target-weight ticket plus a forward ledger that runs on the same accounting from now on.

Accounting (reused, never rewritten):
  * the book's own leg chain = `base.run_next_open` (close decision -> next-open fill,
    8bp/side on |weight change|, overnight to the old book, intraday to the new one);
  * the beta overlay = `BT.apply_overlay` (k = target/beta, clipped to [0,1], a decision
    taken on a close applies from the next bar, |delta k| * 8bp charged on the k leg);
  * the cash leg = `BW.load_repo_rates` + `BW.repo_daily_cash` (GC001 close is an
    annualised yield known at bar t, accrued over the calendar gap to the next bar).

Difference from the stress-test scripts: this one emits a ticket a human or a broker
adapter could follow -- instrument, weight, amount at a stated NAV, whole lots, cash
remainder -- and it accrues that book forward one bar at a time (idempotent by bar).

  python scripts/etf_book_order.py run [--beta=0.20] [--nav=1000000] [--inception=2024-01-01]
  python scripts/etf_book_order.py --selftest

Outputs:
  results/etf_book_order/state.json          book state (target, last bar, nav)
  results/etf_book_order/ledger.jsonl        one row per bar from inception
  results/etf_book_order/TICKET-<asof>.json  executable ticket + evidence
  results/etf_book_order/ORDER-<asof>.md     one-page face (regenerated per run)
  results/etf_book_order/latest.json         pointer to the newest ticket

Exploratory: not a verdict, not investment advice, no ledger booking.
"""
import datetime
import glob
import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import etf_composite_pf as F          # noqa: E402
from scripts import etf_phase_beta_target as BT    # noqa: E402
from scripts import etf_phase_beta_window as BW    # noqa: E402
from scripts import etf_variants_null_rolling as V  # noqa: E402
from scripts import etf_equity_alpha as AE          # noqa: E402
from scripts import exchange_calendar_audit as CA   # noqa: E402
from scripts.etf_asset_class import classify       # noqa: E402
from scripts.etf_book_bets_face import read_published as read_bets_face  # noqa: E402
from scripts.etf_book_concentration import read_published as read_concentration  # noqa: E402
from scripts.etf_book_cut_order_gap import trim_legs        # noqa: E402  (r1455: one trim rule)
from scripts import etf_book_k_gap as KG                     # noqa: E402  (r1515: per-name floor cut)
from scripts import etf_book_exec_delta as EXD                # noqa: E402  (r1516: target minus the book)
from scripts import etf_book_swap_toll as SWT                 # noqa: E402  (r1522: what the way out costs)
from scripts import etf_book_toll_scope as TLS               # noqa: E402  (r1529: which scope a toll is)
from scripts import etf_book_swap_convergence as SWC          # noqa: E402  (r1523: whether the way out pays)
from scripts import etf_book_swap_effect as SWE               # noqa: E402  (r1524: the gain and the path, refused to be added)
from scripts import etf_book_swap_units as SWU                # noqa: E402  (r1525: the discount is a share count, not money)
from scripts import etf_book_swap_track as SWK                # noqa: E402  (r1526: what CARRYING the sibling costs per year)
from scripts import etf_book_swap_freshness as SFI            # noqa: E402  (r1532: which bar each of the ten faces is on)
from scripts import etf_book_next_decision as NDC             # noqa: E402  (r1536: the single decision clock)
from scripts import etf_book_premium_roads as PRD             # noqa: E402  (r1775: the premium leg's three roads)
from config import PATHS                           # noqa: E402
from Tools import face_input_staleness as FIS       # noqa: E402  (r1890: did this sheet read its inputs before they moved)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(PATHS.results_dir, "etf_book_order")
# r1890: the pointer readers open first. Named here so the reader line asks about THIS
# sheet instead of a path spelled twice.
TICKET_POINTER_REL = "results/etf_book_order/latest.json"

REBAL = 20
N_HOLD = F.N_HOLD
COST_BP = 8.0
DEFAULT_BETA = 0.20
DEFAULT_NAV = 1_000_000.0
DEFAULT_INCEPTION = "2024-01-01"
MIN_HIST = 126
LOT = 100
# nav/ret are written at 8 decimals, and the published nav comes from the equity ledger while
# a reinstatement reconstruction compounds prev_nav*(1+ret): the two arithmetic paths can
# differ by one store unit. That band is NAMED (ROUNDED_PATH_DIFF) -- neither widened into
# "identical" (which would swallow a real 1e-8 restatement) nor read as "rewritten" (r1581).
STORE_DECIMALS = 8
STORE_ULP = 10.0 ** -STORE_DECIMALS
# r1177: this sheet repairs quote flips before it measures anything, like the card and the
# forward ledger already did. It was the last live face ranking on raw prices, so a
# share-count flip could enter a pick here and nowhere else, and the two faces of one book
# were quoting a CAGR computed on two different panels. The size of the correction is
# priced, not assumed: results/etf_book_flip_contamination.json (verdict MATERIAL).
REPAIR_PANEL = True
PRICE_BASIS_ARTIFACT = "results/etf_book_flip_contamination.json"


# ------------------------------------------------------------------ decision schedule
def k_schedule(rp, rm, target, step=REBAL, min_hist=MIN_HIST):
    """[(decision_date, k, beta_hat)] under r1254's expanding-beta rule.

    beta is the expanding OLS slope of the book on the market through the decision
    day only; k = target/beta clipped to [0,1] -- de-risking only, never leverage.
    """
    var = rm.expanding(min_periods=2).var()
    cov = rp.expanding(min_periods=2).cov(rm)
    beta = cov / var
    out = []
    i = int(min_hist)
    while i < len(rp):
        b = beta.iloc[i]
        if b is None or not np.isfinite(b) or b <= 1e-6:
            i += step
            continue
        out.append((rp.index[i], float(min(1.0, max(0.0, target / b))), float(b)))
        i += step
    return out


def in_force(sched, dates):
    """k applied to each bar's return: a decision made on a close applies next bar."""
    if not sched:
        return pd.Series(np.nan, index=dates, dtype=float)
    marks = pd.Series(np.nan, index=dates, dtype=float)
    for d, k, _ in sched:
        if d in marks.index:
            marks.loc[d] = k
    return marks.shift(1).ffill()


# ---------------------------------------------------------------------------- ticket
def build_ticket(score_last, close_last, k, nav, n_hold=N_HOLD, lot=LOT, classes=None,
                 k_rule=None):
    """Whole-lot order sheet: k of NAV spread equally over the picks, rest to GC001.

    Weights always sum to 1 (book + cash). Amounts are floor'ed to whole lots, so the
    ticket can only ever spend less than NAV -- the unspent remainder stays in cash and
    is reported, never silently redistributed.

    r1471: `k` is the size this sheet ORDERS (read off the executed account when one is
    published); `k_rule` is what the sizing rule alone would say. Both travel on the
    ticket, because "which book did you size from" is the question that costs 67,852 CNY
    when it goes unasked.
    """
    s = score_last.dropna()
    if len(s) < n_hold:
        return None
    picks = list(s.nlargest(n_hold).index)
    w_each = float(k) / len(picks)
    rows, spent = [], 0.0
    for p in picks:
        px = close_last.get(p, np.nan)
        if not np.isfinite(px) or px <= 0:
            rows.append({"symbol": p, "weight": round(w_each, 6), "price": None,
                         "lots": None, "shares": None, "amount": None,
                         "class": (classes or {}).get(p), "note": "no live price"})
            continue
        want = nav * w_each
        lots = int(want // (px * lot))
        shares = lots * lot
        amt = shares * px
        spent += amt
        rows.append({"symbol": p, "weight": round(w_each, 6), "price": round(float(px), 4),
                     "lots": lots, "shares": shares, "amount": round(amt, 2),
                     "class": (classes or {}).get(p),
                     "note": "" if lots else "budget below one lot"})
    cash_amt = float(nav) - spent
    return {"beta_k": round(float(k), 6),
            "beta_k_rule": None if k_rule is None else round(float(k_rule), 6),
            "book_weight": round(float(k), 6),
            "cash_weight": round(1.0 - float(k), 6),
            "nav": float(nav), "order": rows,
            "book_amount": round(spent, 2), "cash_amount": round(cash_amt, 2),
            "cash_leg": "GC001 (1-day repo, observed close)",
            "basket_drift": [n["symbol"] for n in rows if n["amount"] is None],
            "underspend_pct": round(100.0 * cash_amt / float(nav) - 100.0 * (1.0 - k), 4)}


def reprice_block(legacy, ticket, dec_bar, asof):
    """What this sheet used to say, and what it says now that it prices the bar you pay.

    The weights must come from the DECISION bar -- the book is not re-ranked between grid
    dates, and ranking the panel's last bar hands the operator a book the engine never
    held. The *prices* are a different question: an order placed on `asof` pays the
    `asof` print, so quoting the decision bar's close made every lot count and amount a
    twelve-day-old arithmetic while the header claimed "priced bar = asof / current".
    Measured on the 2026-10-30 sheet: 159501 was quoted 2.229 against a bar that closed
    2.158 (+3.3%), the four other names drifted 1.3%-5.3%, and the "unspent" line was an
    artefact of that stale price rather than of lot granularity.

    One measurement, two arms: `legacy` is the same ticket priced on the decision bar,
    `ticket` the same ticket priced on the priced bar. A name with no price on the priced
    bar is REPORTED (priced_price None) and never back-filled from the decision bar.
    """
    if not legacy or not ticket:
        return {"status": "unavailable",
                "sentence": "one of the two price bases could not be built, so this sheet "
                            "cannot say what changed since the decision bar"}
    a = {r["symbol"]: r for r in legacy["order"]}
    rows, n_rep = [], 0
    worst, amt_delta, lot_delta = 0.0, 0.0, 0
    missing = []
    for r in ticket["order"]:
        sym = r["symbol"]
        old = a.get(sym) or {}
        p_old, p_new = old.get("price"), r.get("price")
        if p_new is None or p_old is None:
            missing.append(sym)
            rows.append({"symbol": sym, "decision_price": p_old, "priced_price": p_new,
                         "drift_pct": None, "lots_at_decision": old.get("lots"),
                         "lots_at_priced": r.get("lots"),
                         "amount_at_decision": old.get("amount"),
                         "amount_at_priced": r.get("amount")})
            continue
        drift = 100.0 * (float(p_new) - float(p_old)) / float(p_old)
        if abs(float(p_new) - float(p_old)) > 1e-9:
            n_rep += 1
        worst = max(worst, abs(drift))
        amt_delta += float(r["amount"]) - float(old.get("amount") or 0.0)
        lot_delta += int(r["lots"]) - int(old.get("lots") or 0)
        rows.append({"symbol": sym, "decision_price": p_old, "priced_price": p_new,
                     "drift_pct": round(drift, 4),
                     "lots_at_decision": old.get("lots"), "lots_at_priced": r["lots"],
                     "amount_at_decision": old.get("amount"),
                     "amount_at_priced": r["amount"]})
    if missing:
        verdict = "PRICE_MISSING_ON_PRICED_BAR"
        sentence = ("%d of %d names have no print on the priced bar (%s); those rows are "
                    "left unfilled rather than priced off the decision bar"
                    % (len(missing), len(ticket["order"]), ", ".join(missing)))
    elif n_rep == 0:
        verdict = "SAME_PRICES_ON_BOTH_BARS"
        sentence = ("the decision bar and the priced bar carry the same close for all %d "
                    "names, so this sheet's amounts are the same under either reading"
                    % len(ticket["order"]))
    else:
        verdict = "REPRICED_TO_THE_BAR_YOU_PAY"
        sentence = ("%d of %d names moved between the decision bar (%s) and the priced bar "
                    "(%s); worst drift %.2f%%, whole book %+.0f CNY and %+d lots versus the "
                    "same weights priced on the decision bar"
                    % (n_rep, len(ticket["order"]), dec_bar, asof, worst, amt_delta, lot_delta))
    return {"status": "ok", "verdict": verdict, "decision_bar": str(dec_bar),
            "priced_bar": str(asof), "n_names": len(ticket["order"]),
            "n_repriced": n_rep, "worst_drift_pct": round(worst, 4),
            "amount_delta_cny": round(amt_delta, 2), "lots_delta": lot_delta,
            "missing": missing, "names": rows, "sentence": sentence}


# ----------------------------------------------------------------------------- ledger
def accrue(state, dates, rp, rm, fees_k, rf, sched_k, cost_bp=COST_BP):
    """Name it forward: one row per bar, the k changes charge |delta k| * cost.

    The book leg (rp) already carries its own next-open fill costs and the overlay's
    k leg is charged here -- two layers by design, each on its own notional.
    """
    state = json.loads(json.dumps(state))
    last = state.get("last_bar")
    rows = []
    equity = float(state.get("nav", 1.0))
    prev_k = None if state.get("last_k") is None else float(state["last_k"])
    prev_date = None
    for d in dates:
        if last is not None and d <= pd.Timestamp(last):
            continue
        cost = 0.0 if prev_k is None else abs(float(fees_k.loc[d]) - prev_k) * cost_bp / 10000.0
        rf_day = float(rf.get(d, 0.0) or 0.0) if isinstance(rf, pd.Series) else float(rf)
        r = float(fees_k.loc[d]) * float(rp.loc[d]) + (1.0 - float(fees_k.loc[d])) * rf_day
        equity *= (1.0 + r - cost)
        prev_k = float(fees_k.loc[d])
        prev_date = d
        rows.append({"date": str(d.date()), "nav": round(equity, 8),
                     "ret": round(r - cost, 8), "k": round(float(fees_k.loc[d]), 6),
                     "k_cost": round(cost, 8), "rf": round(rf_day, 8),
                     "decision": str(sched_k.get(d, "")) if isinstance(sched_k, dict) else ""})
    state["nav"] = equity
    state["last_bar"] = str(prev_date.date()) if prev_date is not None else last
    state["last_k"] = prev_k
    state["rows"] = int(state.get("rows", 0)) + len(rows)
    return state, rows


# ------------------------------------------------------------------------- run helpers
def _load_state(inception, beta):
    p = os.path.join(OUT_DIR, "state.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            st = json.load(f)
        if abs(float(st.get("beta_target", -1)) - float(beta)) < 1e-9:
            return st
        print("note: state carries beta_target=%s, requested %s -> fresh state (old ledger kept)"
              % (st.get("beta_target"), beta))
    return {"inception": str(inception), "beta_target": float(beta), "last_bar": None,
            "last_k": None, "nav": 1.0, "rows": 0}


def _write(name, obj):
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def withdraw_unsupported_bars(state, idx, out_dir=None, now=None):
    """A ledger bar the price panel no longer carries is withdrawn, never carried.

    r1483 live defect: the 2026-11-09 row entered this ledger while a handful of symbols
    had printed that session and the wide panel had not; the panel then settled back on
    2026-11-06, so the state file stayed stuck on a bar no face could price. The ticket
    bar and the account bar diverged (11-06 vs 11-09) and every reconciliation downstream
    (cash leg, ladder, placement, operator page) read two different worlds.

    The repair may not rewrite history quietly: the withdrawn rows are recorded with the
    panel that refused them, and nav/last_k are rebuilt from the last surviving row.
    """
    out_dir = out_dir or OUT_DIR
    ledger_p = os.path.join(out_dir, "ledger.jsonl")
    last_bar = state.get("last_bar")
    if not last_bar or not len(idx):
        return state, [], {"bar": last_bar, "supported": True}
    supported = set(pd.Timestamp(d) for d in idx)
    rows = []
    if os.path.exists(ledger_p):
        with open(ledger_p, encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()]
    bad = [r for r in rows
           if pd.Timestamp(r["date"]) not in supported
           or pd.Timestamp(r["date"]) > pd.Timestamp(idx[-1])]
    if not bad:
        return state, [], {"bar": last_bar, "supported": True}
    bad_dates = {r["date"] for r in bad}
    keep = [r for r in rows if r["date"] not in bad_dates]
    with open(ledger_p, "w", encoding="utf-8") as f:
        for r in keep:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if keep:
        tail = keep[-1]
        state.update({"nav": float(tail["nav"]), "last_k": float(tail["k"]),
                      "last_bar": str(tail["date"]), "rows": len(keep)})
    else:
        state.update({"nav": 1.0, "last_k": None, "last_bar": None, "rows": 0})
    record = {"withdrawn": [{"date": r.get("date"), "nav": r.get("nav"), "ret": r.get("ret"),
                             "k": r.get("k"), "rf": r.get("rf")} for r in bad],
              "reason": "the price panel no longer carries this bar (or carries later ones)",
              "panel_last": str(pd.Timestamp(idx[-1]).date()),
              "state_rewound_to": state.get("last_bar"),
              "at": now or str(pd.Timestamp.now().floor("s"))}
    wpath = os.path.join(out_dir, "withdrawals.json")
    hist = []
    if os.path.exists(wpath):
        try:
            with open(wpath, encoding="utf-8") as f:
                hist = json.load(f)
            if not isinstance(hist, list):
                hist = [hist]
        except Exception:
            hist = []
    hist.append(record)
    os.makedirs(out_dir, exist_ok=True)
    with open(wpath, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, indent=1)
    return state, bad, {"bar": last_bar, "supported": False,
                        "panel_last": record["panel_last"],
                        "rewound_to": state.get("last_bar")}


def ledger_dates(out_dir=None):
    """Every bar the ledger carries now -- the only evidence that a withdrawal still stands."""
    out_dir = out_dir or OUT_DIR
    p = os.path.join(out_dir, "ledger.jsonl")
    out = set()
    if not os.path.exists(p):
        return out
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.add(str(json.loads(line).get("date")))
                except Exception:
                    continue
    except Exception:
        return set()
    return out


def withdrawals_line(out_dir=None):
    """One sentence for the reader, or None when this ledger never had to withdraw.

    r1489: a withdrawal record is history, not a standing state. On 2026-11-09 a bar was
    cut at 23:54 off a panel that ended 11-06; the panel then carried that bar again and
    the ledger row came back, yet the sheet kept printing "state rewound to 2026-11-06 and
    this sheet is priced on the panel's own last bar" while being priced on 2026-11-09.
    The record may not describe the present: read the ledger and say which one it is.
    """
    out_dir = out_dir or OUT_DIR
    p = os.path.join(out_dir, "withdrawals.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            hist = json.load(f)
        if isinstance(hist, dict):
            hist = [hist]
    except Exception:
        return None
    if not hist:
        return None
    last = hist[-1]
    withdrawn = last.get("withdrawn") or []
    dates = ", ".join(str(w.get("date")) for w in withdrawn)
    back = set(str(w.get("date")) for w in withdrawn) & ledger_dates(out_dir)
    if withdrawn and len(back) == len(set(str(w.get("date")) for w in withdrawn)):
        return ("ledger withdrew %d bar(s) at %s because the price panel then ended %s (%s); "
                "the panel has since carried %s again and that ledger row is live -- the "
                "withdrawal stays on record but it is not this sheet's pricing bar"
                % (len(withdrawn), last.get("at"), last.get("panel_last"), dates,
                   ", ".join(sorted(back))))
    return ("ledger withdrew %d bar(s) the price panel no longer carries (%s; panel ends %s); "
            "state rewound to %s and this sheet is priced on the panel's own last bar"
            % (len(withdrawn), dates, last.get("panel_last"),
               last.get("state_rewound_to")))


def _read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
    return out


def reinstatement_check(rp, cash_rf, k_ser, out_dir=None, tol=1e-9, now=None, cost_bp=None):
    """A withdrawn bar that comes back is RE-DERIVED, never carried over.

    r1489: on 2026-11-09 a bar was cut at 23:54 off a panel that ended 11-06; the panel then
    carried 11-09 again and the ledger row reappeared. The row that reappears is only honest
    if it is the panel's own arithmetic: a withdrawn row was priced off a panel that has since
    changed, so re-using its stored nav/ret would publish a number nobody can re-derive.

    For every withdrawn date the ledger now carries, this recomputes that bar from the panel
    (same return rule as the accrual: r = rp*k + (1-k)*rf - |dk|*cost) off the ledgers own
    preceding row, and:
      * equal within tol -> RECOMPUTED_IDENTICAL (the panel reprinted the same closes),
      * different        -> REWRITTEN_FROM_PANEL: the row is replaced with the recomputed
                            values, marked `restated_at` so the restatement trail sees it,
                            and every later nav is scaled so the chain stays self-consistent
                            (the factor and the row count are published, never silent),
      * an input missing -> UNVERIFIABLE, naming what is missing; no rewrite.
    Also quotes what the withdrawal record stored, so "the row came back" and "the row came
    back with different closes" cannot read the same.
    """
    out_dir = out_dir or OUT_DIR
    cost_bp = COST_BP if cost_bp is None else float(cost_bp)
    wpath = os.path.join(out_dir, "withdrawals.json")
    lpath = os.path.join(out_dir, "ledger.jsonl")
    if not os.path.exists(wpath):
        return None
    try:
        with open(wpath, encoding="utf-8") as f:
            hist = json.load(f)
        if isinstance(hist, dict):
            hist = [hist]
    except Exception:
        return None
    if not hist:
        return None
    cut = {}
    for rec in hist:
        for w in (rec.get("withdrawn") or []):
            d = str(w.get("date"))
            cut.setdefault(d, w)          # first record wins: what was actually cut
    rows = _read_jsonl(lpath)
    if not cut or not rows:
        return None
    live = {str(r.get("date")): i for i, r in enumerate(rows)}
    back = sorted(d for d in cut if d in live)
    if not back:
        return None
    out = []
    rewritten = []
    for d in back:
        i = live[d]
        row = rows[i]
        prev = rows[i - 1] if i > 0 else None
        k = float(row.get("k")) if row.get("k") is not None else None
        rec = {"date": d, "withdrawn_nav": (cut[d] or {}).get("nav"),
               "withdrawn_ret": (cut[d] or {}).get("ret"),
               "withdrawn_k": (cut[d] or {}).get("k")}
        missing = []
        try:
            pd_ = pd.Timestamp(d)
            rp_d = float(rp.loc[pd_]) if pd_ in rp.index else None
            rf_d = float(cash_rf.loc[pd_]) if pd_ in cash_rf.index else None
            if k is None and pd_ in k_ser.index:
                k = float(k_ser.loc[pd_])
        except Exception:
            rp_d = rf_d = None
        if rp_d is None or not np.isfinite(rp_d):
            missing.append("book return on %s" % d)
        if rf_d is None or not np.isfinite(rf_d):
            missing.append("repo rate on %s" % d)
        if k is None or not np.isfinite(k):
            missing.append("overlay weight k on %s" % d)
        if prev is None:
            missing.append("a preceding ledger row to carry the nav from")
        if missing:
            rec.update({"status": "UNVERIFIABLE", "missing": missing})
            out.append(rec)
            continue
        prev_k = prev.get("k")
        cost = 0.0 if prev_k is None else abs(k - float(prev_k)) * cost_bp / 10000.0
        r_new = rp_d * k + (1.0 - k) * rf_d - cost
        nav_new = float(prev.get("nav")) * (1.0 + r_new)
        nav_new8, r_new8 = round(nav_new, 8), round(r_new, 8)
        nav_old = row.get("nav")
        ret_old = row.get("ret")
        dnav = None if nav_old is None else nav_new8 - float(nav_old)
        dret = None if ret_old is None else r_new8 - float(ret_old)
        rec.update({"recomputed_nav": nav_new8, "recomputed_ret": r_new8,
                    "ledger_nav": nav_old, "ledger_ret": ret_old, "k": round(k, 6),
                    "rf": round(rf_d, 8), "nav_delta": None if dnav is None else round(dnav, 10),
                    "nav_delta_ulp": (None if dnav is None else round(dnav / STORE_ULP, 3)),
                    "store_ulp": STORE_ULP, "nav_source": "compounded_chain"})
        same = (dnav is not None and abs(dnav) <= tol
                and (dret is None or abs(dret) <= tol))
        # r1581: one store unit of nav, with the RET identical to its last printed digit, is
        # the two-path rounding band -- the same closes, a different order of rounding. The
        # row is NOT touched and the delta stays on the record, so a reader can price the band
        # instead of being told either "identical" or "rewritten". The width is counted in
        # WHOLE store units: 1.46850092 - 1.46850091 evaluates to 1.0000000161e-08 in binary
        # floats, so a raw "<= 1e-8" test would reject the very case the band names.
        n_ulp = None if dnav is None else int(round(dnav / STORE_ULP))
        rec["nav_delta_ulp"] = n_ulp
        rounded = (not same and n_ulp is not None and abs(n_ulp) == 1
                   and dret is not None and round(dret, STORE_DECIMALS) == 0.0)
        if same:
            rec["status"] = "RECOMPUTED_IDENTICAL"
            wd_nav = (cut[d] or {}).get("nav")
            rec["same_as_withdrawn"] = (wd_nav is not None
                                        and abs(float(wd_nav) - nav_new8) <= tol)
            # r1490: a bar PUBLISHED at one number and restated to another is "identical"
            # only against today's panel -- the row itself still carries the history.
            # Plain RECOMPUTED_IDENTICAL on the second run would tell the operator "nothing
            # ever moved here" about a bar whose own later navs were rescaled. Quote the
            # row's own record back instead of trusting it to be absent.
            if row.get("nav_published") is not None or row.get("restated_at"):
                rec["settled_restated"] = {
                    "published_nav": row.get("nav_published"),
                    "published_ret": row.get("ret_published"),
                    "settled_nav": nav_new8,
                    "settled_ret": r_new8,
                    "restated_at": row.get("restated_at"),
                    "nav_factor_applied": row.get("nav_factor_applied"),
                    "later_rows_rescaled": row.get("later_rows_rescaled")}
        elif rounded:
            rec.update({"status": "ROUNDED_PATH_DIFF",
                        "note": ("the panel reprinted the same closes: ret is identical to its "
                                 "last printed digit and nav moved by one store unit "
                                 "(%+.1e) because this reconstruction compounds the chain "
                                 "while the published nav came from the equity ledger. "
                                 "The row is left exactly as published." % dnav)})
        else:
            factor = 1.0 if not nav_old else nav_new8 / float(nav_old)
            ts = str(now or pd.Timestamp.now().floor("s"))
            n_shift = 0
            for j in range(i + 1, len(rows)):
                if rows[j].get("nav") is not None:
                    rows[j]["nav"] = round(float(rows[j]["nav"]) * factor, 8)
                    n_shift += 1
            # r1490: keep BOTH numbers on the row. reinstatements.json is rewritten on every
            # run, so a published value living only there is a record the producer reads and
            # the operator never can (E281). The rescale that moved later navs is stamped the
            # same way, so a reader can see how far the chain moved and by what factor.
            row.update({"nav": nav_new8, "ret": r_new8, "k": round(k, 6),
                        "k_cost": round(cost, 8), "rf": round(rf_d, 8),
                        "nav_published": nav_old, "ret_published": ret_old,
                        "restated_at": ts, "nav_factor_applied": round(factor, 12),
                        "later_rows_rescaled": n_shift,
                        "restate_reason": "reinstated bar re-derived from the panel (r1489)"})
            # r1490: the rescale is only honest if the chain still compounds. Measure it on
            # the rows this write produced instead of asserting it.
            # r1490: nav is stored at 8 decimals, so every rescale carries up to 1e-8 of
            # rounding per bar; a fixed 1e-9 gate would print a false red on a chain that is
            # arithmetically perfect (measured on the real 2026-11-06 row: expected
            # 1.46125781 vs ledger 1.46125782). The gate scales with the distance from the
            # rewritten bar, and the gate it used is published, not implied.
            chain_breaks = []
            for j in range(i + 1, len(rows)):
                a_nav, b_nav, b_ret = (rows[j - 1].get("nav"), rows[j].get("nav"),
                                       rows[j].get("ret"))
                if a_nav is None or b_nav is None or b_ret is None:
                    continue
                exp = round(float(a_nav) * (1.0 + float(b_ret)), 8)
                gate = tol + 1e-8 * (j - i) + 1e-12
                if abs(exp - float(b_nav)) > gate:
                    chain_breaks.append({"date": str(rows[j].get("date")),
                                         "expected": exp, "ledger": float(b_nav),
                                         "gate": gate})
            rec.update({"status": "REWRITTEN_FROM_PANEL", "restated_at": ts,
                        "nav_factor": round(factor, 12), "later_rows_rescaled": n_shift,
                        "nav_published": nav_old, "ret_published": ret_old,
                        "chain_intact": not chain_breaks,
                        "chain_breaks": chain_breaks})
            rewritten.append(d)
        out.append(rec)
    if rewritten:
        with open(lpath, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    payload = {"at": str(now or pd.Timestamp.now().floor("s")), "n_reinstated": len(out),
               "rewritten": rewritten,
               "verbatim_identical": [r["date"] for r in out
                                      if r.get("status") == "RECOMPUTED_IDENTICAL"
                                      and r.get("same_as_withdrawn")],
               # r1490: bars whose own history is on the row (published != settled). These
               # stay in the ledger, so they are listed every run -- not only the run that
               # rewrote them.
               "settled_restated": [r["date"] for r in out if r.get("settled_restated")],
               # r1581: bars inside one store unit of the published nav (ret identical). They
               # are neither "identical" nor rewritten; listed so the band is never silent.
               "rounded_path_diff": [{"date": r["date"],
                                      "nav_delta": r.get("nav_delta"),
                                      "nav_delta_ulp": r.get("nav_delta_ulp")}
                                     for r in out
                                     if r.get("status") == "ROUNDED_PATH_DIFF"],
               "store_ulp": STORE_ULP,
               "chain_broken": [r["date"] for r in out
                                if r.get("chain_intact") is False],
               "records": out}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "reinstatements.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    return payload


def _chain_break_line(breaks):
    """Name the rows where nav != previous nav x (1+ret) -- a broken chain is never a dash."""
    if not breaks:
        return "-"
    return "；".join("%s 应为 %.8f 实为 %.8f" % (b.get("date"), b.get("expected"),
                                                b.get("ledger")) for b in breaks[:5])


def reinstated_history(ledger_path=None):
    """Bars in the ORDER ledger whose own history moved, read from the ledger itself.

    r1490: reinstatement_check writes reinstatements.json fresh on every run, so a bar
    restated three runs ago is only visible to whoever re-reads the ledger rows. The
    operator holds the sheet, so the sheet carries this block -- three states kept apart
    (unreadable / none / N bars), the same way _ledger_restatements does it.
    """
    p = ledger_path or os.path.join(OUT_DIR, "ledger.jsonl")
    out = {"path": p, "readable": False, "bars": [], "records": [],
           "bars_total": None, "chain_broken": []}
    try:
        rows = _read_jsonl(p)
    except Exception:
        return out
    out["readable"] = True
    out["bars_total"] = len(rows)
    for i, r in enumerate(rows):
        if r.get("restated_at") is None and r.get("nav_published") is None:
            continue
        rec = {"date": str(r.get("date")), "restated_at": r.get("restated_at"),
               "nav_published": r.get("nav_published"),
               "ret_published": r.get("ret_published"),
               "nav": r.get("nav"), "ret": r.get("ret"),
               "nav_factor_applied": r.get("nav_factor_applied"),
               "later_rows_rescaled": r.get("later_rows_rescaled"),
               "reason": r.get("restate_reason")}
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        if nxt is not None and nxt.get("nav") is not None and r.get("nav") is not None \
                and nxt.get("ret") is not None:
            exp = round(float(r["nav"]) * (1.0 + float(nxt["ret"])), 8)
            if abs(exp - float(nxt["nav"])) > 1e-8:
                out["chain_broken"].append({"date": str(nxt.get("date")),
                                            "expected": exp, "ledger": float(nxt["nav"])})
        out["records"].append(rec)
    out["bars"] = [x["date"] for x in out["records"]]
    return out


def reinstated_history_md(h):
    """The block an operator reads: did the ledger this sheet quotes ever move, and where."""
    if not h or not h.get("readable"):
        return ["", "## 账本历史变更：本单引用的账本有没有被改过", "",
                "- **无法核验**：读不到订单账本（%s），所以本单不能回答这个问题 —— "
                "这不是「没有被改述」。"
                % _relpath_safe((h or {}).get("path") or "-", BASE)]
    recs = h.get("records") or []
    if not recs:
        return ["", "## 账本历史变更：本单引用的账本有没有被改过", "",
                "- 已核验：订单账本共 %s 根 bar，其中**没有一根在发布后被改述**。"
                % (h.get("bars_total") if h.get("bars_total") is not None else "?")]
    L = ["", "## 账本历史变更：本单引用的账本有没有被改过", "",
         "**有 %d 根 bar 在发布后被改述**（两个值都留在账本行上）：" % len(recs), "",
         "| bar | 发布时 NAV | 定格后 NAV | 改述时刻 | 之后同乘 | 被缩放的后续行 |",
         "|---|---|---|---|---|---|"]
    for r in recs:
        L.append("| %s | %s | %s | %s | %s | %s |"
                 % (r.get("date") or "-",
                    "-" if r.get("nav_published") is None
                    else "%.8f" % float(r["nav_published"]),
                    "-" if r.get("nav") is None else "%.8f" % float(r["nav"]),
                    r.get("restated_at") or "-",
                    r.get("nav_factor_applied") if r.get("nav_factor_applied") is not None else "-",
                    r.get("later_rows_rescaled")
                    if r.get("later_rows_rescaled") is not None else "-"))
    if h.get("chain_broken"):
        L += ["", "- **改述之后链条没接上**（逐根 nav=前根×(1+ret) 校验失败，%d 处）：%s"
              % (len(h["chain_broken"]), _chain_break_line(h["chain_broken"]))]
    else:
        L += ["", "- 链条校验：改述行与其后一根 bar 的 nav=前根×(1+ret) 关系成立"
              "（容差按 8 位存储的舍入计，不是拿 1e-9 去判 8 位小数的乘积）。"]
    L += ["", "- 读法：本单引用的行以「定格后」那一列为准；发布值保留在同一行的 "
          "nav_published 上，不是只留在生成器的临时文件里。"]
    return L


def reinstatement_md(ri):
    """One paragraph for the sheet: what came back, and whether it is the panel's number."""
    if not ri or not ri.get("n_reinstated"):
        return []
    L = ["", "**账本 reinstatement（撤回过的 bar 又回来了）** 共 %d 根：" % ri["n_reinstated"]]
    for r in ri["records"]:
        if r.get("status") == "RECOMPUTED_IDENTICAL":
            L.append("- %s：按当日面板重算 nav=%.8f ret=%+.8f，与账本行差 %.0e（k=%.6f rf=%.8f）；"
                     "撤回记录当时存的是 nav=%s —— %s"
                     % (r["date"], r["recomputed_nav"], r["recomputed_ret"],
                        abs(r.get("nav_delta") or 0.0), r["k"], r["rf"],
                        r.get("withdrawn_nav"),
                        "面板重印的是同一批收盘价，回来的是重算值不是旧副本"
                        if r.get("same_as_withdrawn")
                        else "面板重印后收盘价变了：旧副本会差 %.2e" % abs(
                            float(r["recomputed_nav"]) - float(r["withdrawn_nav"]))))
        elif r.get("status") == "ROUNDED_PATH_DIFF":
            L.append("- %s：按当日面板重算 nav=%.8f ret=%+.8f，与账本行差 **%.0f 个存储单位**"
                     "（%+.1e；账本 nav 与 ret 都是 8 位小数）—— ret 逐位相同、面板重印的是"
                     "同一批收盘价，差额来自两条算术路径（发布值取自持仓市值，本重算走复利链）。"
                     "**账本行未改动**（既不是「逐位相同」，也不是「被面板改写」）。"
                     % (r["date"], r["recomputed_nav"], r["recomputed_ret"],
                        r.get("nav_delta_ulp") or 0.0, r.get("nav_delta") or 0.0))
        elif r.get("status") == "REWRITTEN_FROM_PANEL":
            L.append("- %s：账本行与面板重算不一致（nav %s → %.8f，差 %+.2e，ret %s → %+.8f）"
                     "——已按面板改写并标 restated_at=%s，之后 %d 根 nav 同乘 %.12f %s"
                     % (r["date"], r.get("ledger_nav"), r["recomputed_nav"],
                        r.get("nav_delta") or 0.0, r.get("ledger_ret"), r["recomputed_ret"],
                        r.get("restated_at"), r.get("later_rows_rescaled") or 0,
                        r.get("nav_factor") or 1.0,
                        "链条复利校验通过（逐根 nav=前根×(1+ret)，容差随 8 位存储舍入放大）"
                        if r.get("chain_intact") is not False else
                        "**改后链条断了**：%s" % _chain_break_line(r.get("chain_breaks"))))
        else:
            L.append("- %s：**无法核验**（缺 %s）——这一行没有被证明是面板算出来的"
                     % (r["date"], "、".join(r.get("missing") or [])))
        # r1490: on a later run the row agrees with the panel and would read plain
        # RECOMPUTED_IDENTICAL. Its own record says it was published at a different number,
        # so both values are printed -- history that moved must not read as history that
        # never moved.
        _sr = r.get("settled_restated") or {}
        if _sr:
            L.append("  - 这根 bar **定格后被改述过**（%s）：当时发布 nav=%s ret=%s → 定格后 "
                     "nav=%s ret=%s；之后 %s 根 nav 同乘 %s。"
                     % (_sr.get("restated_at") or "-",
                        "-" if _sr.get("published_nav") is None
                        else "%.8f" % float(_sr["published_nav"]),
                        "-" if _sr.get("published_ret") is None
                        else "%+.8f" % float(_sr["published_ret"]),
                        "%.8f" % float(_sr["settled_nav"]),
                        "%+.8f" % float(_sr["settled_ret"]),
                        _sr.get("later_rows_rescaled")
                        if _sr.get("later_rows_rescaled") is not None else "-",
                        _sr.get("nav_factor_applied")
                        if _sr.get("nav_factor_applied") is not None else "-"))
    return L


def metrics(nav_ser, bench_ser, lb=252):
    def block(s):
        if s is None or len(s.dropna()) < 30:
            return None
        s = s.dropna()
        yrs = (s.index[-1] - s.index[0]).days / 365.25
        ret = s.pct_change().dropna()
        cagr = (float(s.iloc[-1]) / float(s.iloc[0])) ** (1.0 / yrs) - 1.0 if yrs > 0 else float("nan")
        vol = float(ret.std() * np.sqrt(252))
        mdd = float((s / s.cummax() - 1.0).min())
        return {"cagr": round(cagr, 4), "sharpe": round((cagr / vol) if vol else float("nan"), 3),
                "maxdd": round(mdd, 4), "vol": round(vol, 4), "bars": int(len(s))}

    out = {"book": block(nav_ser), "same_beta_benchmark": block(bench_ser)}
    if out["book"] and out["same_beta_benchmark"]:
        out["excess_pp"] = round((out["book"]["cagr"] - out["same_beta_benchmark"]["cagr"]) * 100, 2)
    return out


# ------------------------------------------------------------------ feed freshness
# One implementation lives in exchange_calendar_audit (it owns the official calendar);
# these aliases keep the local call sites readable.
feed_status = CA.ticket_feed_status


def live_feed_status(ticket_bar, now=None):
    return CA.live_ticket_feed_status(ticket_bar, now=now)


def swap_freshness_face(heal=True):
    """Which bar each of the ten swap-section faces sits on (r1532).

    r1530 built this face and nothing read it, so the sheet's freshness section spoke only
    about the bar the *ticket* was priced on -- on 2026-11-11 the entry face was two
    sessions behind while that section still printed `current`. The same round's own note
    had already seen it ("the entry, the gap history and the trigger sat on the 2026-11-06
    close for four sessions") and prescribed a face that nobody paid: those ten producers
    carry `check` legs, and a self-consistent face checks GREEN forever, so the chain never
    had a reason to refresh them.

    So the reader heals its own input: STALE (repairable) pays the producers in dependency
    order before the sheet renders, and the sheet then prints the bar it actually got.
    INCONSISTENT is never refreshed -- re-running a producer cannot make a face true that
    is priced on a bar the calendar does not have yet (r1345). Pure functions, no network,
    ~0.1s when everything is already on the bar. Soft-fails to None: a missing face must
    read as "cannot prove", never as "nothing happened".
    """
    try:
        face = SFI.assess()
        if heal and face.get("verdict") == SFI.STALE:
            SFI.run()
            face = SFI.assess()
        return face
    except Exception:
        return None


def drawdown_band():
    """How bad can the drawdown be, per the bootstrap block arms (r1348).

    The order sheet prints one realised maxDD for a book that has one history. The same
    book, resampled, has a 5th-percentile drawdown several pp deeper -- so an operator
    sizing to the printed number is sizing to a median. Soft-fails to None.
    """
    try:
        files = sorted(glob.glob(os.path.join(BASE, "results", "etf_book_bootstrap",
                                              "BLOCKS-*.json")))
        if not files:
            return None
        with open(files[-1], "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        arms = doc.get("arms") or []
        if len(arms) < 2:
            return None
        return {"artifact": os.path.relpath(files[-1], BASE).replace("\\", "/"),
                "evidence_cutoff": doc.get("evidence_cutoff"),
                "block_set": [a.get("block") for a in arms],
                "maxdd_p5": doc["spread"]["maxdd_p5"],
                "maxdd_p50": doc["spread"]["maxdd_p50"],
                "dd_break": doc["spread"]["dd_break_share"]}
    except Exception:
        return None


def carry_split(beta=None, path=None):
    """How much of the quoted headline is the 1-day repo leg (r1367).

    The sheet quotes one CAGR for a book that parks roughly half its NAV in GC001, so a
    reader cannot tell whether the selection machinery pays or the parking does. The split
    is measured once by ``scripts/etf_book_return_regime.py``; this reads that artifact at
    the beta the ticket is actually running instead of re-running the engine (and instead
    of hand-copying a number that would rot).

    Soft-fails to None -- the caller must say so, because silence reads as "all alpha".
    """
    p = path or os.path.join(BASE, "results", "etf_book_return_regime.json")
    want = float(DEFAULT_BETA if beta is None else beta)
    try:
        with open(p, "rb") as fh:
            raw = fh.read()
        # r1575: the ticket only compared the artifact's *bar* with its own, so a face that
        # was recomputed inside the SAME bar (r1574 dated the "today" rate and re-ran it) left
        # the ticket quoting a cell that no longer existed -- both sides said 2026-11-11 and
        # nothing could tell them apart. Carry the artifact's own byte identity so a reader
        # can see which revision priced the split.
        artifact_sha16 = hashlib.sha256(raw).hexdigest()[:16]
        doc = json.loads(raw.decode("utf-8"))
        gate = doc.get("gate") or {}
        cells = gate.get("betas") or {}
        if not cells:
            return None
        key = min(cells, key=lambda k: abs(float(k) - want))
        cell = cells[key] or {}
        obs, flat, zero = (cell.get("observed_pct"), cell.get("flat_today_pct"),
                           cell.get("zero_pct"))
        if None in (obs, flat, zero):
            return None
        rates = doc.get("cash_rates") or {}
        try:
            artifact = os.path.relpath(p, BASE).replace("\\", "/")
        except Exception:                       # fixture on another drive
            artifact = str(p)
        return {"artifact": artifact,
                "artifact_sha16": artifact_sha16,
                "evidence_cutoff": doc.get("evidence_cutoff"),
                "beta": float(key),
                "beta_requested": want,
                "observed_pct": float(obs),
                "flat_today_pct": float(flat),
                "zero_pct": float(zero),
                "carry_pp": round(float(obs) - float(zero), 4),
                "flat_rate_cost_pp": round(float(obs) - float(flat), 4),
                "carry_share_pct": round(cell.get("carry_share_of_headline_pct")
                                         if cell.get("carry_share_of_headline_pct") is not None
                                         else 100.0 * (float(obs) - float(zero)) / float(obs), 3),
                "pp_per_100bp": cell.get("pp_per_100bp"),
                "cash_share": cell.get("cash_share"),
                "rate_today_pct": rates.get("today_pct"),
                "rate_today_date": rates.get("today_date"),
                "rate_observed_pct": rates.get("observed_mean_pct"),
                "identity_matched": (doc.get("identity") or {}).get("matched")}
    except Exception:
        return None


CASH_MONEY_BP = 25.0        # frozen before the run: spot must clear this far below its own
                            # trailing mean before this face calls it a fall rather than noise
CASH_BOOK_SAME_BP = 1.0     # frozen: below this the ticket's own quote and the headline's net
                            # roll are called one caliber; above it the gap is named in CNY

IDLE_CASH_FACE = "etf_book_idle_cash.json"
CASH_VEHICLE_FACE = "etf_book_cash_vehicle.json"


def idle_cash_book_rate(results_dir=None):
    """The rate the book's own headline pays its idle sleeve (r1718).

    r1717 published 11.55 -> 12.13%/yr by crediting the parked cash at the already-published
    GC001 vehicle (1.77%/yr net of the daily roll).  This ticket priced the same cash at raw
    quotes only, so two faces on the same desk disagreed about the same money.  One
    implementation: read the published face, never rebuild the roll here (second estimator).
    Unreadable stays None -- the caller must say it cannot verify, never borrow the quote.
    """
    doc = _json_face(IDLE_CASH_FACE, results_dir)
    if not doc:
        return None
    rd = doc.get("readings") or {}
    try:
        pct = float(rd.get("cash_vehicle_net_pct_on_window"))
    except (TypeError, ValueError):
        return None
    if not np.isfinite(pct):
        return None
    # r1747: the two book CAGRs above are the engine AS CODED (score at bar d, filled at bar
    # d's open). The card declares decide-at-close(d) -> fill-at-open(d+1), and r1746 priced
    # that arm on the same book, the same rule and the same cash path. A ticket that calls the
    # as-coded pair "the book's headline" without saying so quotes a number the stated
    # execution cannot deliver. The arm is read, never rebuilt here; a face without it leaves
    # this None so the ticket says it cannot verify instead of borrowing the as-coded number.
    _arm = (doc.get("arms") or {}).get("declared")
    dec = None
    if isinstance(_arm, dict) and _arm.get("cagr_with_pct") is not None:
        dec = {"cagr_without_pct": _arm.get("cagr_without_pct"),
               "cagr_with_pct": _arm.get("cagr_with_pct"),
               "sharpe_with": _arm.get("sharpe_with"),
               "maxdd_with_pct": _arm.get("maxdd_with_pct"),
               "lag": _arm.get("lag"), "convention": _arm.get("convention")}
    _gap = (doc.get("arm_gap") or {}).get("cagr_with_pct")
    # r1752: this 1.77% is an average over the whole book window, and the published
    # vehicle face already prints the same roll year by year (2.34% in 2020 -> 1.07% in
    # 2026). "A year pays ¥10,075" read off that average is a budget against a rate the
    # most recent year did not pay, so the table is carried here -- read off that face,
    # never rebuilt -- and the ticket prints the fall beside the average.
    _py, _py_src = None, None
    _cv = _json_face(CASH_VEHICLE_FACE, results_dir) or {}
    for _v in (_cv.get("vehicles") or []):
        if _v.get("name") != "gc001_daily_roll":
            continue
        _t = _v.get("per_year_net_pct")
        if isinstance(_t, dict):
            _tmp = {}
            for _k, _x in _t.items():
                try:
                    _tmp[str(_k)] = float(_x)
                except (TypeError, ValueError):
                    continue
            if len(_tmp) >= 2:
                _py, _py_src = _tmp, CASH_VEHICLE_FACE
        break
    return {"pct": round(pct, 4), "source": IDLE_CASH_FACE,
            "asof": doc.get("asof"), "evidence_cutoff": doc.get("evidence_cutoff"),
            "book_cagr_without_pct": rd.get("cagr_without_pct"),
            "book_cagr_with_pct": rd.get("cagr_with_pct"),
            "idle_share_mean": rd.get("idle_share_mean"),
            "basis": "as_coded", "basis_label": rd.get("convention"),
            "declared": dec,
            "declared_gap_pp": _gap if isinstance(_gap, (int, float)) else None,
            "per_year_net_pct": _py, "per_year_src": _py_src}


CASH_LOCK_GAP_FACE = "etf_book_cash_lock_gap.json"


def cash_ladder_caveat(results_dir=None, face=None):
    """r1749: the honest face told the operator to run a 1/7/14-day ladder and stopped there.

    That sentence reads as free advice, and the desk has since priced it: a ladder whose rungs
    mature before the next scheduled decision bar holds the book (callable), while a ladder
    pinned to 7/14/28 calendar days without asking when the book buys does not -- most buy asks
    arrive while the cash is still locked, so the book cannot fund itself. A caveat that names
    the improvement without its price leaves the reader unable to choose. The arms are read off
    the published face (never rebuilt here); an absent or non-reproducing face refuses to
    recommend anything rather than falling back to the bare sentence.
    """
    out = {"verdict": "CANNOT_PRICE", "line": None, "arms": None, "cutoff": None,
           "blocked_share": None, "carry_given_up_pp": None}
    doc = face if face is not None else _json_face(CASH_LOCK_GAP_FACE, results_dir)
    base = "- GC001 单期限且滚动假设零费；"
    if not doc:
        out["line"] = base + ("现金台的期限政策这一面读不到（`%s` 缺席），所以本单**不推荐任何期限结构**"
                              "——没有价格之前，「该做梯队」只是一句口号。" % CASH_LOCK_GAP_FACE)
        return out
    rd = doc.get("readings") or {}
    arms = rd.get("arms") or {}
    out["arms"] = arms
    out["cutoff"] = doc.get("evidence_cutoff")
    if rd.get("control_reproduces_published_cells") is not True or not arms:
        out["line"] = base + ("这张锁期面自己的控制格没复现发布格（它在给另一本书定价），所以本单"
                              "**不引用它的价格、也不推荐期限结构**。")
        return out
    try:
        cal = float((arms.get("callable") or {})["cagr"]) * 100.0
        lock = float((arms.get("locked") or {})["cagr"]) * 100.0
        roll = float(((((rd.get("controls") or {}).get("gc001_roll") or {})
                       .get("stats") or {})["cagr"])) * 100.0
    except (KeyError, TypeError, ValueError):
        out["line"] = base + ("这张锁期面缺了三种期限政策里的一格（callable/locked/隔夜滚动），"
                              "读不全就不报——本单**不推荐期限结构**。")
        return out
    _lk = arms.get("locked") or {}
    _share = _lk.get("blocked_share_of_asks")
    _worst = _lk.get("worst_short")
    out["blocked_share"] = _share
    out["carry_given_up_pp"] = round(cal - roll, 2)
    _cfg = doc.get("config") or {}
    _ladder = [x for x in (_cfg.get("ladder") or [])]
    _td = _cfg.get("tenor_days") or {}
    _days = [str(int(_td[k])) for k in _ladder if isinstance(_td.get(k), (int, float))]
    if _days:
        _ten = "/".join(_days) + " 天"
    elif _ladder:
        _ten = "、".join(str(x) for x in _ladder)
    else:
        _ten = "期限梯队"
    _tail = ""
    if isinstance(_share, (int, float)):
        _tail += ("，因为 **%.1f%%** 的买单在钱到期之前就到了（%s 次）"
                  % (float(_share) * 100.0, _lk.get("blocked_events")))
    if isinstance(_worst, (int, float)) and float(_worst) > 0:
        _tail += "，最坏时现金短 **%.1f%%**" % (float(_worst) * 100.0)
    out["verdict"] = str(rd.get("verdict") or "PRICED")
    out["line"] = base + ("**「该做梯队」这句话本身有价格**：同一块面板上的三种期限政策都已定价"
                          "（`%s`，cutoff %s，判 **%s**）——按日历把每一档停到下一个决策日之前"
                          "（callable）年化 **%.2f%%**，与隔夜滚动 %.2f%% 差 %+.2fpp；不看日历硬锁 "
                          "%s（locked）只有 **%.2f%%**%s。所以梯队的期限必须跟着调仓日历走。"
                          % (CASH_LOCK_GAP_FACE, out["cutoff"], out["verdict"], cal, roll,
                             cal - roll, _ten, lock, _tail))
    return out



def annual_rolls(asof, cal=None, days=365):
    """How many times a money-market position rolls in one year (r1750).

    A GC001 position is bought again every session the exchange opens, so the count is a
    calendar fact -- 365 is the contract tenor, not the number of commissions a year of
    parking actually pays. Read off the same calendar (and the same `forward_rolls`) the
    window arithmetic uses; the window is [anchor-365d, anchor+1d) so the anchored session
    is counted only when it really is a session. Only when the calendar does not reach back
    a year does it fall back to weekdays, and it says which basis it used.
    """
    try:
        end = pd.Timestamp(str(asof)).normalize()
    except (TypeError, ValueError):
        return None, None
    start = end - pd.Timedelta(days=int(days))
    stop = end + pd.Timedelta(days=1)
    try:
        days_list = cal if cal is not None else CA.load_calendar()
    except Exception:
        days_list = None
    if days_list:
        n = forward_rolls(start, stop, cal=days_list)
        if n:
            return int(n), "exchange_calendar"
    n = forward_rolls(start, stop, cal=None, fallback=True)
    if not n:
        return None, None
    return int(n), "weekday_fallback"


def cash_money(cash_amount, rates, asof, accrual_pct=None, tail=250, fall_bp=CASH_MONEY_BP,
               book=None, cal=None, fees=None):
    """What the idle half of THIS ticket earns, in CNY, at the rates this book actually parks in.

    The sheet printed the cash weight and the cash amount and stopped there: the only yield it
    quoted was a multi-year mean (the accrual window), which is a history that includes the
    quarters when GC001 traded several times today's quote (r1167 caught the three windows
    disagreeing and nobody pricing them). A mean is not a forecast, so the same cash is priced
    here at three rates read off the one repo panel -- the last quote, its own trailing mean and
    the window mean the ledger accrued -- and the difference is printed in CNY instead of being
    left for the reader to pick the flattering one. Unreadable inputs stay None, never 0.
    """
    out = {"cash_amount_cny": None, "spot": None, "mean_tail": None, "window": None,
           "tail": int(tail), "fall_bp": float(fall_bp), "verdict": "CANNOT_PRICE",
           "sentence": None, "spread_vs_tail_cny": None, "spread_vs_window_cny": None,
           "book_rate": None, "rolls_per_year": None, "fee_bp_per_roll": None,
           "fee_cny_per_year": None, "fee_basis": None, "fee_src": None,
           "fee_clause": None}
    try:
        cash = None if cash_amount is None else float(cash_amount)
    except (TypeError, ValueError):
        cash = None
    if cash is None or cash <= 0:
        out["sentence"] = "现金腿金额不可读，这一半今天赚多少钱本单不报。"
        return out
    out["cash_amount_cny"] = round(cash, 2)
    if rates is None or len(rates) == 0:
        out["sentence"] = "repo 面板缺席，现金腿今天赚多少钱本单不报（不是 0）。"
        return out
    seen = rates[rates.index <= pd.Timestamp(asof)] if asof else rates
    if len(seen) == 0:
        out["sentence"] = "repo 面板没有 %s 当日或更早的报价，现金腿今天赚多少钱本单不报。" % asof
        return out
    spot_pct = float(seen.iloc[-1])
    spot_date = str(seen.index[-1].date())
    tail_pct = float(seen.tail(int(tail)).mean())
    out["spot"] = {"pct": round(spot_pct, 4), "date": spot_date,
                   "annual_cny": round(cash * spot_pct / 100.0, 0),
                   "quotes": int(min(len(seen), int(tail)))}
    out["mean_tail"] = {"pct": round(tail_pct, 4),
                        "annual_cny": round(cash * tail_pct / 100.0, 0)}
    if accrual_pct is not None and np.isfinite(float(accrual_pct)):
        out["window"] = {"pct": round(float(accrual_pct), 4),
                         "annual_cny": round(cash * float(accrual_pct) / 100.0, 0)}
    out["spread_vs_tail_cny"] = round(cash * (spot_pct - tail_pct) / 100.0, 0)
    if out["window"] is not None:
        out["spread_vs_window_cny"] = round(
            cash * (spot_pct - out["window"]["pct"]) / 100.0, 0)
    # r1750: every annual figure above divides a QUOTE by 100, while the account is charged
    # commission on every contract it rolls -- so this line's 7,188/7,681/11,828 sat one
    # section above a forward window that already banks net (r1749), the same money at two
    # calibers on one ticket. The fee here is rolls-in-a-year x the ladder's own FEE_BP (no
    # second assumption), each block gets a net twin, and the gross figures stay put so the
    # published readings do not move under the reader.
    try:
        from scripts import etf_book_cash_ladder as _CL
    except ImportError:                                      # direct-script runs
        import etf_book_cash_ladder as _CL
    _rolls_year, _rolls_basis = annual_rolls(asof or spot_date, cal)
    try:
        _fee_one = float(_CL.fee_bp("GC001", fees))
    except Exception:
        _fee_one = None
    if _rolls_year and _fee_one is not None:
        _fee_exact_year = float(cash) * _fee_one / 1e4 * float(_rolls_year)
        _fee_pct_year = _fee_one / 1e4 * float(_rolls_year) * 100.0
        out["rolls_per_year"] = int(_rolls_year)
        out["fee_bp_per_roll"] = _fee_one
        out["fee_cny_per_year"] = round(_fee_exact_year, 0)
        out["fee_basis"] = _rolls_basis
        out["fee_src"] = CASH_FORWARD_FEE_SRC
        for _blk in (out["spot"], out["mean_tail"], out["window"]):
            if not _blk:
                continue
            _blk["net_pct"] = round(float(_blk["pct"]) - _fee_pct_year, 4)
            _blk["net_annual_cny"] = round(
                float(cash) * float(_blk["pct"]) / 100.0 - _fee_exact_year, 0)
        out["fee_clause"] = (
            "。这三个数都是**毛**口径：这笔钱按过去一年这张交易日历要逐交易日滚 %d 次、每次佣金 %gbp，"
            "全年手续费约 **¥%s**，所以按上面那个报价**入账 ¥%s**（年化 %.2f%%）、"
            "按近 %d 个报价的均值 ¥%s、按全窗均值 ¥%s——毛数与入账数之间差的就是这条路的"
            "手续费，不是利率差（费率表同 `etf_book_cash_ladder` 的 FEE_BP）"
            % (int(_rolls_year), _fee_one,
               format(int(out["fee_cny_per_year"]), ","),
               format(int(out["spot"]["net_annual_cny"]), ","),
               float(out["spot"]["net_pct"]), int(out["spot"]["quotes"]),
               format(int(out["mean_tail"]["net_annual_cny"]), ","),
               (format(int(out["window"]["net_annual_cny"]), ",")
                if out["window"] else "—")))
    else:
        out["fee_clause"] = ("。佣金这一步算不出来（滚动次数或费率表读不到），"
                             "所以上面三个数只能按**毛**口径读，不是入账数")
    # r1718: the headline on the CEO page now credits this same sleeve at the published
    # vehicle's net roll. Price the ticket's cash at that rate too -- off the published face,
    # so the two numbers a reader puts side by side are one caliber or the gap is named.
    if book:
        try:
            bp = float(book.get("pct"))
        except (TypeError, ValueError):
            bp = None
        if bp is not None and np.isfinite(bp):
            out["book_rate"] = {"pct": round(bp, 4),
                                "annual_cny": round(cash * bp / 100.0, 0),
                                "source": book.get("source"),
                                "asof": book.get("asof"),
                                "book_cagr_without_pct": book.get("book_cagr_without_pct"),
                                "book_cagr_with_pct": book.get("book_cagr_with_pct"),
                                # r1747: carry the execution basis down to the machine face too,
                                # so a downstream reader does not have to re-open the source.
                                "basis": book.get("basis"),
                                "declared": book.get("declared"),
                                "declared_gap_pp": book.get("declared_gap_pp"),
                                "gap_vs_spot_bp": round((spot_pct - bp) * 100.0, 2),
                                "gap_vs_spot_cny": round(cash * (spot_pct - bp) / 100.0, 0),
                                # r1752: the headline rate is a whole-window average; the
                                # per-year table travels with it so the ticket can print the
                                # fall instead of letting one year look like every year.
                                "per_year_net_pct": book.get("per_year_net_pct"),
                                "per_year_src": book.get("per_year_src"),
                                "evidence_cutoff": book.get("evidence_cutoff")}
    if spot_pct <= tail_pct - float(fall_bp) / 100.0:
        out["verdict"] = "RATES_FELL"
    elif spot_pct >= tail_pct + float(fall_bp) / 100.0:
        out["verdict"] = "RATES_ROSE"
    else:
        out["verdict"] = "RATES_STEADY"
    sent = ("现金 ¥%s 按 %s 报价 %.2f%% 一年赚 ¥%s；按自己近 %d 个报价的均值 %.2f%% 是 ¥%s"
            % (format(int(cash), ","), spot_date, spot_pct,
               format(int(out["spot"]["annual_cny"]), ","),
               out["spot"]["quotes"], tail_pct,
            format(int(out["mean_tail"]["annual_cny"]), ",")))
    if out["window"] is not None:
        sent += "；按账本自己走过的全窗均值 %.2f%% 是 ¥%s" % (
            out["window"]["pct"], format(int(out["window"]["annual_cny"]), ","))
    sent += (out["fee_clause"] or "")
    # r1668: this sentence is consumed verbatim by the CEO page, so "今天" here became the
    # reader's day on the page that quoted it -- a Saturday paper called Friday's rate today's.
    # The ticket knows which session it priced (spot_date, printed in its own first clause), so
    # it names that session and stops making a claim about the reader's calendar.
    if out["verdict"] == "RATES_FELL":
        sent += ("。差出来的 ¥%s 是利率掉了，不是这个月选错了票。"
                 % format(int(abs(out["spread_vs_tail_cny"])), ","))
    elif out["verdict"] == "RATES_ROSE":
        sent += "。%s 的报价高于它自己的均值 ¥%s，别把这个差当成常常有。" % (
            spot_date, format(int(out["spread_vs_tail_cny"]), ","))
    else:
        sent += "。%s 的报价就在它自己的均值上，这一半该怎么算就怎么算。" % spot_date
    out["sentence"] = sent
    return out


def _cash_basis_lines(br):
    """r1747: which execution basis is the headline on this cash line quoting?

    r1746 found the CEO page's two headlines were the engine as coded, while the card claims
    decide-at-close(d) -> fill-at-open(d+1); on the same book and the same cash path that arm
    pays 2.43pp less. The ticket quotes the same headline and had the same silence, so a reader
    deciding off the ticket sized against a number the stated execution cannot deliver. One
    source: the arm is read off the published face. A face without the arm says it cannot
    verify -- the as-coded pair is never passed off as the declared one.
    """
    dec = (br or {}).get("declared")
    if isinstance(dec, dict) and dec.get("cagr_with_pct") is not None:
        c0 = br.get("book_cagr_without_pct")
        c1 = br.get("book_cagr_with_pct")
        g = br.get("declared_gap_pp")
        if isinstance(g, (int, float)):
            tail = ("，比上面的数低 %.2f 个百分点" % abs(g)) if g < 0 \
                else ("，与上面的数相差 %.2f 个百分点" % g)
        else:
            tail = ""
        as_coded = ""
        if isinstance(c0, (int, float)) or isinstance(c1, (int, float)):
            as_coded = "（%s%%/年 → 付息后 %s%%/年）" % (
                "%.2f" % c0 if isinstance(c0, (int, float)) else "?",
                "%.2f" % c1 if isinstance(c1, (int, float)) else "?")
        return ["- **这本书的头条是按引擎现在的写法量的**：取 bar d 自己的分数、在 bar d 的开盘"
                "成交%s。卡上声明的执行是「bar d 收盘决策、bar d+1 开盘成交」——同一本书、同一条"
                "现金路径按那个口径重排：头条 **%.2f%%/年**（付息后 **%.2f%%/年**，夏普 %s，最大"
                "回撤 %s）%s。"
                % (as_coded, dec["cagr_without_pct"], dec["cagr_with_pct"],
                   "%.3f" % dec["sharpe_with"] if dec.get("sharpe_with") is not None else "?",
                   "%.2f%%" % dec["maxdd_with_pct"]
                   if dec.get("maxdd_with_pct") is not None else "?",
                   tail)]
    if dec is None:
        return ["- 这张面没有发布「按卡上执行口径」的那一臂，所以上面那个头条究竟是哪一臂，"
                "本单**无法核验**——不拿 as-coded 的数顶替声明臂。"]
    return []


def cash_read_md(cm, cash_weight):
    """r1751: how to read the three rates above, now that one of them is a fee.

    r1245 called this half "a parking spot that accrues by the day", and that was the last
    line on the sheet still describing the money as free to park: the account buys the repo
    again every session and pays commission on every roll, so a day of accrual always carries
    a fee. r1750 priced that fee into net twins; the reading sentence kept saying "the only
    difference is which rate segment you take", which is true of the three GROSS figures and
    false of gross vs its own net twin. So the two kinds of difference are printed apart, and
    when the fee cannot be priced the line says the figures are gross rather than naming a fee
    it does not have.
    """
    try:
        weight = "%.0f%%" % (float(cash_weight) * 100.0)
    except (TypeError, ValueError):
        weight = "?"
    amount = "?"
    try:
        amount = format(int(cm["cash_amount_cny"]), ",")
    except (KeyError, TypeError, ValueError):
        pass
    rolls = cm.get("rolls_per_year")
    fee_one = cm.get("fee_bp_per_roll")
    fee_year = cm.get("fee_cny_per_year")
    out = ["- 读法：现金占比 %s 不是「没仓位」，它是一笔停车位——**但停车不是免费的**："
           "这笔钱每个交易日都要续滚一次，每滚一次收一次佣金" % weight]
    if rolls and fee_one is not None and fee_year is not None:
        out[0] += ("（过去一年这张交易日历滚 **%d** 次、每次 **%gbp**，全年 **¥%s**），"
                   "所以「按天计息」的每一天都夹着一笔手续费。"
                   % (int(rolls), float(fee_one), format(int(fee_year), ",")))
        out.append("- 上面三个数是**毛**数，用同一块 repo 面板、同一笔 ¥%s 算出来，"
                   "彼此差别只来自取哪一段利率；每个毛数与它自己的**入账**数之间差的那一截，"
                   "只来自手续费、与利率无关——把毛数并进利率差里读，这半仓的收益就高估了。"
                   % amount)
    else:
        out[0] += "；本单读不到费率表或滚动次数，所以上面三个数只能按**毛**口径读。"
        out.append("- 上面三个数用同一块 repo 面板、同一笔 ¥%s 算出来，彼此差别只来自取哪一段利率；"
                   "手续费那一截本单算不出来，别把这三个数当成会落进账的钱。" % amount)
    return out


def _cash_book_decay_line(br, amount):
    """r1752: the headline's cash rate is an average over the whole book window, and the
    published vehicle face already prints that same roll year by year.

    The ticket printed "a year pays ¥10,075" off the average with nothing beside it, so the
    number read like this year's rate -- while the most recent year pays a good deal less
    than the seven-year mean. The table is READ off that face (never rebuilt here); a face
    without it leaves the average labelled as an average rather than passed off as a year.
    """
    src = (br or {}).get("source") or "?"
    t = (br or {}).get("per_year_net_pct")
    items = []
    if isinstance(t, dict):
        for k, v in t.items():
            try:
                items.append((str(k), float(v)))
            except (TypeError, ValueError):
                continue
    items.sort()
    if len(items) < 2 or amount is None:
        return ["- 这一年化净滚没有按年拆分的读数（%s），所以**不把它当今年**的收益率——"
                "它只是整段窗口的平均。" % src]
    y0, v0 = items[0]
    y1, v1 = items[-1]
    try:
        cny_last = int(round(float(amount) * v1 / 100.0))
        cny_avg = int(round(float(amount) * float(br.get("pct") or 0.0) / 100.0))
    except (TypeError, ValueError):
        return ["- 这一年化净滚的按年读数算不出金额（%s），本单不拿它报钱。" % src]
    def _pp(x):
        # the face publishes three decimals; rounding them to two here would print 2.33 for
        # 2.335 and 1.06 for 1.065 (half-to-even) -- neither is the face's own reading
        return ("%.3f" % float(x)).rstrip("0").rstrip(".")

    cut = (br or {}).get("evidence_cutoff")
    last_note = ("%s 年只到 %s，按年化读" % (y1, cut)) if cut else ("%s 是年化读数" % y1)
    out = ("- 上面那个 %.2f%% 是 **%s → %s 整段**的年化净滚，按年拆开它从 **%s%%（%s）** "
           "走到 **%s%%（%s）**（%s）——按最近这一段 %s%% 算，同一笔 ¥%s 一年是 **¥%s**，"
           % (float(br.get("pct") or 0.0), y0, y1, _pp(v0), y0, _pp(v1), y1, last_note,
              _pp(v1), format(int(amount), ","), format(cny_last, ",")))
    if v1 < v0 - 1e-9:
        out += ("比上面的 ¥%s 少 ¥%s：上面那个数是整段的平均，不是这一段的收益率。"
                % (format(cny_avg, ","), format(cny_avg - cny_last, ",")))
    elif v1 > v0 + 1e-9:
        out += ("比上面的 ¥%s 多 ¥%s：上面那个数是整段的平均，这一段跑在它上面。"
                % (format(cny_avg, ","), format(cny_last - cny_avg, ",")))
    else:
        out += "与上面的 ¥%s 相同：这一段正好落在整段平均上。" % format(cny_avg, ",")
    return [out]


def cash_book_rate_md(cm, basis=True):
    """r1718: does this ticket's cash line use the same rate the book's headline uses?

    The ticket and the headline printed two answers about the same money at different
    calibers: one session's quote (1.26%) against a window's net daily roll (1.77%). Both
    are real readings of the same panel; neither is the other's error. So print the
    headline's rate beside the quote, name the gap in CNY, and refuse to add them. When the
    face is unreadable the ticket says it cannot verify -- it must not pass the quote off as
    the headline's caliber.

    r1747: `basis` lets the caller skip the execution-basis sentence. The CEO page prints the
    two arms in its own section, so consuming the ticket's sentence too would say the same
    thing twice on one page; a ticket read on its own must keep it.
    """
    if not cm or cm.get("verdict") == "CANNOT_PRICE":
        return []
    br = cm.get("book_rate")
    if not br:
        return ["- 这本书头条用的那个利率（%s）这一面读不出来，所以「票面的现金读数与头条是不是"
                "同一个口径」本单**无法核验**——不拿上面那节报价冒充它。" % IDLE_CASH_FACE]
    head = ("- 这本书自己的头条按 **%.2f%%/年**（%s，整段窗口的 GC001 日滚、扣佣金）给同一笔 ¥%s "
            "定价：一年 ¥%s。"
            % (br["pct"], br.get("source") or "?",
               format(int(cm["cash_amount_cny"]), ","),
               format(int(br["annual_cny"]), ",")))
    decay_lines = _cash_book_decay_line(br, cm.get("cash_amount_cny"))
    basis_lines = _cash_basis_lines(br) if basis else []
    gap = br.get("gap_vs_spot_bp")
    if gap is None:
        return [head] + decay_lines + basis_lines + ["- 两张面之间的差算不出来，本单不印它。"]
    if abs(gap) <= CASH_BOOK_SAME_BP:
        return [head] + decay_lines + basis_lines + ["- 它与上面那节报价差 %.2fbp，属同一个口径：这张单的现金行就是"
                                 "头条那一行。" % gap]
    return [head] + decay_lines + basis_lines + [
            "- 与上面那节报价差 **%.2fbp**（一年 ¥%s）：一个是一节报价，一个是整段窗口扣佣金的"
            "净滚，**不可相加**；头条用的是后者。"
            % (gap, format(int(abs(br.get("gap_vs_spot_cny") or 0)), ","))]


CASH_FORWARD_RULER = "calendar_days/365 x annualised rate, net of per-roll commission"
CASH_FORWARD_FEE_SRC = "scripts/etf_book_cash_ladder.py FEE_BP (one source for every rung)"


def cash_zero_baseline_md(cs):
    """r1756: 票面这一节与头条印同一个 0 息数（11.55%），而加上现金之后两个数不同
    （本节 12.59% / 头条 12.13%）——读者会把那 0.46pp 当两个答案甚至当算错。

    判定与措辞的唯一实现在 CEO 页（`etf_book_ceo_page.cash_zero_baseline_md`），票面只做
    转发：两面各写一份会让同一句话分叉（r1753/r1755 的教训）。头条那一对与载具利率
    从发布面读（`idle_cash_book_rate`），本节三个数用 carry_split 自己的字段，零重算。
    """
    br = idle_cash_book_rate() or {}
    ic = {"readable": bool(br) and br.get("book_cagr_without_pct") is not None
          and br.get("book_cagr_with_pct") is not None,
          "cagr_without_pct": br.get("book_cagr_without_pct"),
          "cagr_with_pct": br.get("book_cagr_with_pct"),
          "vehicle_net_pct": br.get("pct"), "source": IDLE_CASH_FACE}
    args = (cs.get("zero_pct"), cs.get("observed_pct"), cs.get("cash_share"), ic)
    kw = {"rate_observed_pct": cs.get("rate_observed_pct")}
    try:
        from scripts import etf_book_ceo_page as _PAGE
        return _PAGE.cash_zero_baseline_md(*args, **kw)
    except Exception:                                          # noqa: BLE001
        try:
            import etf_book_ceo_page as _PAGE2
            return _PAGE2.cash_zero_baseline_md(*args, **kw)
        except Exception:                                      # noqa: BLE001
            return []


def forward_rolls(start, end, cal=None, fallback=False):
    """How many times the money is rolled between two sessions (exclusive of the last one).

    The ledger accrues interest between rolls but is charged commission on every contract it
    buys, so a window's fee is `rolls * fee_bp` -- the count has to come from the same calendar
    the window came from, never from a hard-coded "one roll per day" assumption.
    """
    try:
        a = pd.Timestamp(str(start)).normalize()
        b = pd.Timestamp(str(end)).normalize()
    except (TypeError, ValueError):
        return None
    if fallback or cal is None:
        n, d = 0, a
        while d < b:
            if d.weekday() < 5:
                n += 1
            d += pd.Timedelta(days=1)
        return n
    n = 0
    for s in cal:
        try:
            t = pd.Timestamp(str(s)).normalize()
        except (TypeError, ValueError):
            continue
        if a <= t < b:
            n += 1
    return n


def cash_forward_window(cm, next_bar, cal=None, fees=None):
    """r1719: from the NEXT session to the next rebalance, what does the parked cash pay?

    r1718 put this ticket's cash line on the headline's calendar and named the 50.81bp gap to
    one session's quote -- but both numbers describe windows that have already happened. The
    only reader a ticket has is the one deciding now, and it got no date arithmetic at all:
    its choice was between a window mean and a spot quote.

    The arithmetic that IS deterministic: a money-market position rolls once per session and
    interest accrues on calendar days, so rate/100 * days/365 -- the convention every GC quote
    is annualised on. One window, the two rates already printed above, the gap in CNY instead
    of a choice of adjectives. Nothing here is a forecast: the sentence states that the rate is
    assumed to hold, and names the 1.77% for what it is (a realised window's net daily roll),

    r1749: the arithmetic above prices a QUOTE, but a money-market position is charged
    commission every time it rolls -- the ledger that will hold this cash has always done so
    (etf_book_cash_ladder.roll_rung subtracts FEE_BP on every contract). At a 1.26% overnight
    rate that fee is roughly 29% of the interest, so a gross window figure overstates what the
    account banks by about a quarter. The fee here is rolls x FEE_BP from that same table (no
    second assumption), the two arms are compared net-to-net, and the gross-vs-net difference
    is printed as the fee it is rather than left inside a gap labelled "rate".
        never as tomorrow's overnight quote.
    """
    out = {"verdict": "CANNOT_PRICE", "sentence": None, "start_session": None,
           "end_session": None, "calendar_days": None, "ruler": CASH_FORWARD_RULER,
           "start_basis": None, "cash_amount_cny": None, "spot": None, "spot_net": None,
           "rolls": None, "fee_bp_per_roll": None, "fee_cny": None, "fee_src": None,
           "gap_cny": None, "gap_bp": None, "gap_bp_gross": None, "book": None}
    cm = cm or {}
    cash = cm.get("cash_amount_cny")
    spot = (cm.get("spot") or {})
    spot_pct = spot.get("pct")
    asof = spot.get("date")
    out["cash_amount_cny"] = cash
    if cash is None or spot_pct is None or not asof:
        out["sentence"] = ("这段窗口付多少钱算不出来：现金金额或报价日期缺失，本单不报（不是 0）。")
        return out
    try:
        end = pd.Timestamp(str(next_bar)).normalize()
    except (TypeError, ValueError):
        end = None
    if end is None:
        out["sentence"] = "不知道下一张单落在哪一天，所以「下一段窗口付多少」本单不报。"
        return out
    out["end_session"] = str(end.date())
    days = cal if cal is not None else CA.load_calendar()
    start = next((d for d in days if d > str(asof)), None)
    if start is None:
        # The calendar does not reach past the priced bar, so fall back to the next weekday and
        # say which basis was used instead of silently inventing a session.
        d0 = pd.Timestamp(str(asof)).normalize() + pd.Timedelta(days=1)
        while d0.weekday() >= 5:
            d0 += pd.Timedelta(days=1)
        start = str(d0.date())
        out["start_basis"] = "weekday_fallback"
    else:
        out["start_basis"] = "exchange_calendar"
    out["start_session"] = start
    n_days = int((end - pd.Timestamp(start)).days)
    out["calendar_days"] = n_days
    if n_days < 1:
        out["verdict"] = "WINDOW_CLOSED"
        out["sentence"] = ("下一张单的日子 %s 不晚于第一个可停车的交易日 %s，这段窗口没有天数可计息。"
                           % (out["end_session"], start))
        return out

    def _pay(pct):
        return round(float(cash) * float(pct) / 100.0 * n_days / 365.0, 0)

    # r1749: the gross figure is what the QUOTE pays; it is not what the account banks. The
    # ledger charges commission on every contract it buys, so a window's fee is the roll count
    # times the exchange fee for a 1-day contract -- read off the same FEE_BP table the cash
    # vehicle prices its rungs with, so the ticket cannot carry a second fee assumption.
    try:
        from scripts import etf_book_cash_ladder as CL
    except ImportError:                                          # direct-script runs
        import etf_book_cash_ladder as CL
    fee_bp_one = float(CL.fee_bp("GC001", fees))
    rolls = forward_rolls(start, end,
                          cal=days if out["start_basis"] == "exchange_calendar" else None,
                          fallback=out["start_basis"] != "exchange_calendar")
    fee_exact = float(cash) * fee_bp_one / 1e4 * float(rolls or 0)
    fee_cny = round(fee_exact, 0)
    gross_cny = _pay(spot_pct)
    net_cny = round(float(cash) * float(spot_pct) / 100.0 * n_days / 365.0 - fee_exact, 0)
    out["rolls"] = rolls
    out["fee_bp_per_roll"] = fee_bp_one
    out["fee_src"] = CASH_FORWARD_FEE_SRC
    out["fee_cny"] = fee_cny
    out["spot"] = {"pct": round(float(spot_pct), 4), "cny": gross_cny}
    # The annualised net is derived from the exact fee, not from the rounded CNY figure: a
    # zero-fee control must return the quote's own percentage to the last digit (r1749 leg4y).
    net_pct = (float(spot_pct)
               - fee_bp_one / 1e4 * float(rolls or 0) * 365.0 / float(n_days) * 100.0
               if float(cash) else None)
    out["spot_net"] = {"pct": round(net_pct, 4) if net_pct is not None else None,
                       "cny": net_cny}
    book_pct = (cm.get("book_rate") or {}).get("pct")
    head = ("从 %s（%s 之后的第一个交易日）到 %s（下一张单）共 **%d 个日历天**：同一笔 ¥%s 若利率停在 "
            "%s 的报价 %.2f%%，这段窗口**毛收** ¥%s"
            % (start, asof, out["end_session"], n_days, format(int(cash), ","),
               asof, float(spot_pct), format(int(gross_cny), ",")))
    fee_sentence = ("；这笔钱在这段窗口要逐交易日滚 **%d 次**，每次佣金 %gbp（≈ ¥%s），共 **¥%s**，"
                    "所以按这个报价**入账 ¥%s**（这段窗口年化 %.2f%%，比报价低的那截就是这条路的手续费）"
                    % (int(rolls or 0), fee_bp_one,
                       format(int(round(float(cash) * fee_bp_one / 1e4, 0)), ","),
                       format(int(fee_cny), ","), format(int(net_cny), ","),
                       float(net_pct if net_pct is not None else 0.0)))
    if book_pct is None or not np.isfinite(float(book_pct)):
        out["verdict"] = "ONE_RATE_ONLY"
        out["sentence"] = head + fee_sentence + ("；头条那把尺子（%s）这一面读不出来，所以「按整段窗口的净滚付多少」"
                                                 "本单**无法核验**——不拿这个报价冒充它。" % IDLE_CASH_FACE)
        return out
    book_pct = float(book_pct)
    out["book"] = {"pct": round(book_pct, 4), "cny": _pay(book_pct),
                   "source": (cm.get("book_rate") or {}).get("source")}
    out["gap_bp_gross"] = round((book_pct - float(spot_pct)) * 100.0, 2)
    base_pct = net_pct if net_pct is not None else float(spot_pct)
    out["gap_bp"] = round((book_pct - float(base_pct)) * 100.0, 2)
    out["gap_cny"] = round(out["book"]["cny"] - net_cny, 0)
    if abs(book_pct - float(base_pct)) * 100.0 <= CASH_BOOK_SAME_BP:
        out["verdict"] = "RATES_AGREE"
        out["sentence"] = head + fee_sentence + ("；与整段窗口扣佣金的净滚 %.2f%% 是同一个口径"
                                                 "（差 %.2fbp）：这段窗口多少钱只在这一把尺子上有一个答案。"
                                                 % (book_pct, out["gap_bp"]))
        return out
    out["verdict"] = "TWO_RATES"
    out["sentence"] = head + fee_sentence + (
        "；若按整段窗口扣佣金的净滚 %.2f%% 付是 ¥%s，与**入账**数差 **%.2fbp / ¥%s**——佣金两边都已扣过，"
        "这个差是纯利率差（不扣佣金的毛口径是 %.2fbp，那个数里混进了手续费，不能拿来当利率差用）。"
        % (book_pct, format(int(out["book"]["cny"]), ","), out["gap_bp"],
           format(int(abs(out["gap_cny"])), ","),
           out["gap_bp_gross"]))
    out["sentence"] += ("两个数都假设利率不动——%.2f%% 是已经走过的那段窗口的净滚，不是下一段的隔夜报价，"
                        "它只说明过去付过多少，不承诺这一段。" % book_pct)
    return out



def cash_forward_md(cf):
    """The forward line, printed under the two calibers it prices."""
    if not cf:
        # A ticket built before r1719 carries no forward block. Say that instead of dropping
        # the question in silence -- an absent reading is not "nothing to report" (r1159 family).
        return ["- 下一段窗口付多少（r1719）：**这张票面没有前向窗口的读数**——它比 r1719 早，"
                "重发票据后这一行才有；本页不替你推算。"]
    v = cf.get("verdict")
    if v == "CANNOT_PRICE":
        return ["- 下一段窗口付多少（r1719）：**这一问答不了。** %s" % (cf.get("sentence") or "")]
    L = ["- 下一段窗口付多少（r1719）：%s" % (cf.get("sentence") or "")]
    # r1749: a ticket written before the fee existed carries a gross sentence. Printing it
    # as-is would let the page present what the quote pays as what the account banks, so say
    # which caliber this block is on instead of silently inheriting the older one.
    if cf.get("fee_cny") is None and cf.get("spot_net") is None \
            and cf.get("verdict") in ("TWO_RATES", "RATES_AGREE", "ONE_RATE_ONLY"):
        L.append("- 这一行来自 r1749 之前的票面：它印的是**毛收**，没有扣逐次滚动的佣金——这条现金腿的实际入账会低一截（现价附近约四分之一），重出票据后这一行才有净数。")
    if cf.get("start_basis") == "weekday_fallback":
        L.append("- 起点用的是「报价日之后的第一个工作日」（交易日历还没排到那一天），不是交易所日历——"
                 "遇到节假日这一行就会偏，日历补齐后自动改回交易所口径。")
    return L


def entry_gate_support():
    """r1248: 这本书能买哪些票，是一只手的数定的。

    派生不重跑：唯一读器是 scripts/etf_book_ceo_page.entry_gate_face —— 它用申报格校验
    20M 档是否复现本书、并用 etf_book_entry_gate.classify 从载荷自己的行重算判词。
    第二份实现就是同一个缺陷的第二份拷贝（E289），所以这里 import 那条派生。
    """
    try:
        from scripts import etf_book_ceo_page as _PAGE
        return _PAGE.entry_gate_face()
    except Exception as exc:                                    # noqa: BLE001
        try:
            import etf_book_ceo_page as _PAGE2
            return _PAGE2.entry_gate_face()
        except Exception:                                       # noqa: BLE001
            return {"status": "unreadable", "detail": repr(exc)}


def entry_gate_seats_md(eg, seats, reach="auto"):
    """r1753/r1755/r1758: 「这道闸够本书装几只」——判定的唯一实现在 CEO 页，票面从这里取。

    两处各写一份的代价是同一句话在票面和页面上分叉（r1753 分过一次，r1755 又看见
    LIVE-BOOK 仍印旧句）；这里只做转发，措辞由页面模块统一。r1758 的「最薄日是哪一天」
    同样只有一份实现，`reach` 原样透传（默认 auto=页面模块自己读可达面）。
    """
    try:
        from scripts import etf_book_ceo_page as _PAGE
        return _PAGE.entry_gate_seats_md(eg, seats, reach)
    except Exception:                                          # noqa: BLE001
        try:
            import etf_book_ceo_page as _PAGE2
            return _PAGE2.entry_gate_seats_md(eg, seats, reach)
        except Exception:                                      # noqa: BLE001
            return []
    return ["- **换成你能装几只（r1753）**：本书现在开 **%d 个位置**，而 %gM 这一档历史上"
            "中位 **%d 只**可挑（%.1f 倍）。**最薄那天的数这张面没有**，所以只说中位——"
            "按最薄日算只会比这个倍数更低，不会更高。"
            % (n_seats, gate_m, int(med or 0), float(med or 0) / float(n_seats))]


def raise_price_md(face="auto"):
    """r1759: 「真把闸抬到会响的那一档要付多少」——唯一实现在 CEO 页，票面只转发。

    r1753/r1755/r1758 的同一课：判定与措辞写两份，下一轮必分叉。这里不重算任何一档的收益，
    也不自己挑「会响的闸」；页面模块读 results/etf_book_gate_raise_price.json 并出五态之一。
    """
    try:
        from scripts import etf_book_ceo_page as _PAGE
        return _PAGE.raise_price_md(face)
    except Exception:                                          # noqa: BLE001
        try:
            import etf_book_ceo_page as _PAGE2
            return _PAGE2.raise_price_md(face)
        except Exception:                                      # noqa: BLE001
            return []


def arm_noise_md(face="auto"):
    """r1760: 「可 5 座臂上 100M 反而更高」是不是厚票——唯一实现在 CEO 页，票面只转发。

    同 r1759 的课：判定与措辞只写一份。这里不重算任何一档收益、也不自己定噪声带；
    页面模块读 results/etf_book_raise_arm_noise.json 并出五态之一。
    """
    try:
        from scripts import etf_book_ceo_page as _PAGE
        return _PAGE.arm_noise_md(face)
    except Exception:                                          # noqa: BLE001
        try:
            import etf_book_ceo_page as _PAGE2
            return _PAGE2.arm_noise_md(face)
        except Exception:                                      # noqa: BLE001
            return []


def _live5_quantile_reading(path=None):
    """r2755: the ticket's capacity number, read on its own ruler day by day.

    The printed 12,357,242 asks the weakest live slot for 5% of its MEDIAN turnover,
    which is a one-day-in-two reading. `results/etf_book_live5_capacity_quantiles.json`
    walks the same ruler over every decision day and prints the share of days the
    printed number actually holds. Read-only: this page quotes the face, never re-cuts it.
    """
    p = path or os.path.join(BASE, "results", "etf_book_live5_capacity_quantiles.json")
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    if not isinstance(d, dict) or d.get("verdict") in (None, "JOIN_FAILED"):
        return None
    printed = (d.get("printed") or {}).get("capacity_cny")
    if printed is None:
        return None
    return {"verdict": d.get("verdict"),
            "printed_cny": float(printed),
            "share": (d.get("printed") or {}).get("reachable_share_of_days"),
            "every_day_cny": d.get("every_day_cny"),
            "nine_in_ten_cny": d.get("nine_in_ten_cny"),
            "n_days": d.get("n_days"),
            "recent": d.get("recent") or {},
            "cutoff": d.get("evidence_cutoff"),
            "path": "results/etf_book_live5_capacity_quantiles.json"}


def _live5_quantile_md(q, cap=None):
    """One line: which kind of day the printed capacity is, and which number to size on."""
    if not q:
        return []
    if q.get("verdict") == "JOIN_FAILED":
        return []          # a face that cannot reproduce the gate is not a second opinion
    share = q.get("share")
    if share is None:
        return []
    w250 = (q.get("recent") or {}).get("window_250") or {}
    bits = ["- **那个容量是「中位日」的读数，不是「每天都能做」的读数（r2755）**：同一把尺子"
            "逐日量了 **%d** 个决策日，票面 ¥%s 只有 **%.1f%%** 的日子（20 天里约 %.1f 天）"
            "能在 5%% 参与率内做到；九成日子（p10）是 **¥%s**，全决策日最低 **¥%s**。"
            % (int(q.get("n_days") or 0), format(q.get("printed_cny") or 0, ",.0f"),
               100.0 * float(share), 20.0 * float(share),
               format(q.get("nine_in_ten_cny") or 0, ",.0f"),
               format(q.get("every_day_cny") or 0, ",.0f"))]
    if w250.get("nine_in_ten_cny") is not None:
        bits.append("  - 只看最近 250 个决策日（%s 起）：九成日子 ¥%s、全窗最低 ¥%s、票面可达 %.1f%%。"
                    "贴执行的下限取**近窗最低 ¥%s**，九成日子只作说明，不拿中位日当承诺。"
                    % (w250.get("first_day") or "?",
                       format(w250.get("nine_in_ten_cny") or 0, ",.0f"),
                       format(w250.get("every_day_cny") or 0, ",.0f"),
                       100.0 * float(w250.get("printed_reachable_share") or 0.0),
                       format(w250.get("every_day_cny") or 0, ",.0f")))
    bits.append("  - 出处：`%s`（生产者 `scripts/etf_book_live5_capacity_quantiles.py`，"
                "cutoff %s；本页只读，容量仍只有一个来源=上面那个年闸数）"
                % (q.get("path"), q.get("cutoff") or "未注明"))
    return bits


def _thin_day_share_md(per_seat_now, invested, printed_cap, mult, q):
    """r2765: the same money, read on the thin days the printed capacity hides.

    The line above says "you occupy 3% of the capacity, 31x from the wall" -- that
    capacity is a MEDIAN day. On the thinnest days the same order is a much larger
    share of the book, and that is the number an operator actually has to survive.
    Read-only: the calibers come from the published quantile face, never re-cut here.
    """
    if not q:
        return ["  - 薄日子上这笔钱占多少：这张面没有容量分布"
                "（`results/etf_book_live5_capacity_quantiles.json` 缺席或没对上票面），"
                "所以上面那个百分数只是**中位日**口径，不能读成「每天都能做」——"
                "这一问答不了，本页不拿别的数顶。"]
    w250 = (q.get("recent") or {}).get("window_250") or {}
    thin = w250.get("every_day_cny")
    p10 = w250.get("nine_in_ten_cny")
    scope = ("近 250 个决策日（%s 起）" % (w250.get("first_day") or "?")) if thin is not None else "全决策日"
    if thin is None:
        thin = q.get("every_day_cny")
        p10 = p10 if p10 is not None else q.get("nine_in_ten_cny")
    if thin is None:
        return []
    try:
        thin = float(thin)
        inv = float(invested)
    except (TypeError, ValueError):
        return []
    if thin <= 0 or inv <= 0:
        return []
    bits = ["  - **同一笔钱在薄日子上占多少（r2765）**：%s里，九成日子（p10 ¥%s）这笔钱占 **%.2f%%**，"
            "最低那天（¥%s）占 **%.2f%%**——薄日子上离成交拖累只剩约 **%.1f 倍**，"
            "不是上面按中位日算的 **%.0f 倍**。"
            % (scope,
               format(float(p10 or 0.0), ",.0f"), 100.0 * inv / float(p10) if p10 else 0.0,
               format(thin, ",.0f"), 100.0 * inv / thin, thin / inv, float(mult or 0.0))]
    bits.append("贴执行的下限取这一个（薄日子），九成日子只作说明；两个百分数同一公式、同一笔钱，"
                "差的是分母那一天。")
    return bits


SPLIT_FILL_FACE = "etf_book_split_fill.json"


def split_fill_md(ticket, asof, results_dir=None):
    """r2770: r2769 priced the 1% ADV split on a 2,471,448 ticket and wrote the answer down,
    but the sheet an order is placed from still only said WHAT to trade, never over how many
    days. This section carries that reading onto the sheet at the sheet's own size -- the
    split arithmetic is not re-run here (no second implementation), the face is quoted and
    the size ratio converted.

    The instruction it prints is "2 equal fills, each <= 1% of ADV, the thinnest name up to
    5 days". That tail belongs to the face's ticket (2.47M); this sheet's per-seat money is a
    fraction of it, so the section says the tail is an UPPER BOUND here instead of borrowing
    the number as if it were this sheet's own measurement.
    """
    L = ["", "## 这单要拆几天卖（r2770）"]
    face = _json_face(SPLIT_FILL_FACE, results_dir)
    if not face:
        L.append("- 这一问答不了：`results/%s` 不在盘上（面缺失不造数）。" % SPLIT_FILL_FACE)
        return L
    arms = {}
    for a in (face.get("arms") or []):
        if isinstance(a, dict) and a.get("label"):
            arms[a["label"]] = a
    same = arms.get("same_day_uncapped") or {}
    split2 = arms.get("split_2d_at_cap") or {}
    q = face.get("question") or {}
    crit = face.get("crit") or {}
    verdict = face.get("verdict") or "?"
    if not same or not split2:
        L.append("- 面在，但读不出「一次性」与「2 日等权拆」两臂（判词 %s）——这一问答不了。"
                 % verdict)
        return L
    leg2 = split2.get("leg_days") or {}
    cap_share = q.get("max_share_of_adv")
    L.append("- **怎么下**：这单拆 **%d 个交易日等权**，每天不超过该票 **%.1f%%** 的 20 日均额；"
             "最薄的那只**最多 %d 天**才能卖完（面里最差腿的实测值）。"
             % (int(split2.get("split_days") or 2),
                100.0 * float(cap_share or 0.01),
                int(leg2.get("worst") or 0)))
    base_cagr = same.get("cagr")
    split_cagr = split2.get("cagr")
    loss = split2.get("loss_pp")
    if base_cagr is not None and split_cagr is not None:
        # loss_pp is already a percentage-point number (0.29), not a ratio -- the face's
        # own field writes it that way and printing it *100 put 29.00pp on the sheet.
        L.append("- 代价：同一本书按 1%% 线拆开卖，年化从 **%.2f%%** 到 **%.2f%%**，少 **%.2fpp/年**"
                 "（面自己的上界 %.1fpp）；夏普 %.3f。判据和观测分开摆：税不是本页判的。"
                 % (100.0 * float(base_cagr), 100.0 * float(split_cagr),
                    float(loss or 0.0),
                    float(crit.get("H1_loss_at_2d_pp_max") or 0.5),
                    float(split2.get("sharpe") or 0.0)))
    over3 = leg2.get("over_3d")
    if leg2.get("n"):
        # over_3d_pct is already a percentage (0.962 = 0.96%), not a ratio.
        L.append("- 尾巴：**%s 条腿里 %s 条（%.2f%%）超过 3 天**，最差 **%d 天**——"
                 "「3 天」不是上限，「%d 天」才装得下；这就是判词 **%s** 的来历"
                 "（H2 上界 %d 天）。"
                 % (format(int(leg2.get("n") or 0), ","),
                    format(int(over3 or 0), ","),
                    float(leg2.get("over_3d_pct") or 0.0),
                    int(leg2.get("worst") or 0),
                    int(leg2.get("worst") or 0), verdict,
                    int(crit.get("H2_worst_leg_days_max") or 3)))
    inv = None
    seats = 0
    try:
        inv = float((ticket or {}).get("book_amount") or 0.0)
        seats = len([r for r in ((ticket or {}).get("order") or []) if r.get("amount")])
    except (TypeError, ValueError, AttributeError):
        inv, seats = None, 0
    face_cap = q.get("capital_cny")
    face_seats = q.get("n_hold") or 0
    if inv and inv > 0 and seats and face_cap and face_seats:
        face_per = float(face_cap) / float(face_seats)
        this_per = inv / float(seats)
        if face_per > 0:
            L.append("- 换到本单：那张面量的是 **¥%s** 资本 / %d 名（每名 ¥%s），本单风险腿 **¥%s** / "
                     "%d 名（每名 ¥%s）——本单每名是它的 **%.1f%%**。同一把 1%% 尺子下，只要这几只的"
                     "成交额不低于那张面最薄腿，本单每名一天就能装完：**%d 天是上界，不是预期**。"
                     % (format(float(face_cap), ",.0f"), int(face_seats),
                        format(face_per, ",.0f"), format(inv, ",.0f"), seats,
                        format(this_per, ",.0f"), 100.0 * this_per / face_per,
                        int(leg2.get("worst") or 0)))
    face_cut = str(face.get("evidence_cutoff") or "")
    if face_cut and asof and face_cut != str(asof):
        L.append("- 口径：这张面按 **%s** 量，本票按 **%s** 定价（面比本票%s一根 bar）——"
                 "本节读的是面自己的 bar，不与票面读数混算。"
                 % (face_cut, str(asof), "新" if face_cut > str(asof) else "旧"))
    L.append("- 出处：`results/%s`（生产者 `scripts/etf_book_split_fill.py`，判词 **%s**；"
             "本页只读，不重跑拆单算术）。" % (SPLIT_FILL_FACE, verdict))
    return L


def capacity_per_seat_md(nav_cny, seats, book_weight=None, yg=None, q=None):
    """r1754: 「几个位置 × 每笔多大」与「这本书能装多少」并成一行。

    r1753 把宽度那轴换算成了位置数（池子有几只可挑 vs 本书几座）。读者下一步问的是
    「我这一笔有多大、什么时候会大到成交拖累」，而年闸面已经有这个数：所选那 5 个槽
    各按一日 5% 参与率算出的可吸收额。这里只做除法和倍数，不重算任何一只票的成交额。
    """
    if yg is None:
        yg = _year_gate_face()
    try:
        nav = float(nav_cny or 0.0)
        n = int(seats or 0)
    except (TypeError, ValueError):
        return []
    if nav <= 0.0 or n <= 0:
        return []
    try:
        w = float(book_weight) if book_weight is not None else None
    except (TypeError, ValueError):
        w = None
    if w is not None and not (0.0 < w <= 1.0):
        w = None
    cap = None
    cap_asof = None
    if isinstance(yg, dict):
        for b in (yg.get("books") or []):
            if b.get("capacity_cny_1day_5pct") is not None:
                cap = float(b["capacity_cny_1day_5pct"])
                cap_asof = ((yg.get("data") or {}).get("live_picks_asof")
                            or yg.get("asof"))
                break
    if cap is None or cap <= 0.0:
        return ["- **换成你每个位置能有多大（r1754）**：这张面没有这本书的容量数"
                "（年闸面缺席、或它自己没检这一格），所以「我这笔钱每个位置放多大、"
                "什么时候会大到拖累成交」这一问答不了——本单不拿池子成交额现算一个顶上。"]
    per_seat_cap = cap / float(n)
    invested = nav * (w if w is not None else 1.0)
    per_seat_now = invested / float(n)
    mult = cap / invested
    head = ("- **换成你每个位置能有多大（r1754）**：这本书开 %d 个位置，按本单的资金与仓位"
            "（¥%s 里投出去 ¥%s%s），每个位置现在是 **¥%s**；而年闸面按一日 5%% 参与率算出"
            "这本书所选的那 %d 个槽一共能吸收 **¥%s**（平均每槽 ¥%s）"
            % (n, format(nav, ",.0f"), format(invested, ",.0f"),
               "" if w is not None else "，账面权重这张单没有所以按满仓算",
               format(per_seat_now, ",.0f"), n,
               format(cap, ",.0f"), format(per_seat_cap, ",.0f")))
    tail = ("——你现在这笔钱占容量的 **%.2f%%**，离这个仓位开始被成交拖累还有约 **%.0f 倍**；"
            "撞上的形状是账面投入长到约 ¥%s（同样 %d 个位置、每笔约 ¥%s）。"
            % (100.0 * per_seat_now / per_seat_cap, mult,
               format(cap, ",.0f"), n, format(per_seat_cap, ",.0f")))
    if cap_asof:
        tail += "容量用的是 %s 那批选中的槽。" % str(cap_asof)[:10]
    _q = q if q is not None else _live5_quantile_reading()
    return ([head + tail] + _thin_day_share_md(per_seat_now, invested, cap, mult, _q)
            + _live5_quantile_md(_q, cap))


def entry_gate_md(eg, seats=None, nav_cny=None, book_weight=None, capacity=None, reach="auto"):
    """两轴分开印：这道闸买到了多少收益，和它买到了多少容量。"""
    eg = eg or {}
    if eg.get("status") != "ok":
        return ["## 这本书能买哪些票（r1248）",
                "- **这一问答不了。** %s —— 选票的那道闸在本单上没有测过，不是验过了。"
                % (eg.get("detail") or eg.get("status")), ""]
    shipped_m = (float(eg.get("shipped_cny") or 0.0)) / 1e6
    L = ["## 这本书能买哪些票，是谁定的（r1248）",
         "- 全部可选名都过了**同一道闸**：20 日成交额中位数 ≥ **%gM**。这道闸从来没在本书内部"
         "被扫过，所以「这个门槛对不对」过去只能猜。" % shipped_m]
    if eg.get("verdict") == "GATE_SITS_ON_PLATEAU":
        L.append("- **收益这一轴是平的**：门槛砍一半或翻一倍，申报口径年化只动 ≤%.2f pp"
                 "（最好那档 %+.2f pp，容差 %.1f pp）——%gM 不承载收益。"
                 % (float(eg.get("near_max_pp") or 0.0),
                    float(eg.get("best_delta_pp") or 0.0),
                    float(eg.get("tol_pp") or 0.0), shipped_m))
    else:
        L.append("- **收益这一轴不平：%s。** %s"
                 % (eg.get("verdict"), eg.get("sentence") or ""))
    ratio = eg.get("width_ratio")
    if ratio is not None and float(ratio) >= 2.0:
        L.append("- **容量这一轴不平**：同一个旋钮把可选名数中位数从 **%d 只** 压到 **%d 只**"
                 "（%.1f 倍）——这道闸不是你的收益来源，是**你的容量来源**：同样的钱摊到几只票上，"
                 "改变的是单笔能有多大，不是期望收益。"
                 % (int(eg.get("widest_names") or 0), int(eg.get("narrowest_names") or 0),
                    float(ratio)))
    L += entry_gate_seats_md(eg, seats, reach)
    L += raise_price_md()
    L += arm_noise_md()
    L += capacity_per_seat_md(nav_cny, seats, book_weight, capacity)
    L.append("- 判定 **%s**｜出处 `%s`（证据截止 %s，面板末 bar %s；%gM 档复现本书申报格 "
             "%.3f pp，容差 %.2f pp）。"
             % (eg.get("verdict"),
                str(eg.get("artifact") or "results/etf_book_entry_gate.json").replace(os.sep, "/"),
                eg.get("evidence_cutoff"), eg.get("panel_last_bar"), shipped_m,
                float((eg.get("control") or {}).get("delta_pp") or 0.0),
                float((eg.get("control") or {}).get("tol_pp") or 0.0)))
    L.append("")
    return L


PERMISSION_FACE = "results/etf_book_rebalance_permission.json"
RULERS_FACE = "results/etf_book_size_rulers_decision.json"
FLOOR_FACE = "results/etf_book_floor_ledger.json"
SWAP_FACE = "results/etf_book_swap_trigger.json"
SWAP_STACK_FACE = "results/etf_book_swap_stack.json"
SIBLING_GAP_FACE = "results/etf_book_sibling_gap.json"   # r1523: the gap series the way-out pays against
POSITIONS_FACE = "results/etf_book_positions.json"
PREMIUM_FACE = "results/etf_premium/PREMIUM-PERSISTENCE.json"   # r1499: the reading the sheet must print
PREMIUM_PCT_FACE = "results/etf_premium/PREMIUM-PERCENTILE.json"   # r1499b: where today ranks in its own history
PREMIUM_FORWARD_FACE = "results/etf_premium/PREMIUM-FORWARD.json"   # r1501: what the price did after such a reading


YEAR_GATE_FACE = "results/etf_book_year_gate/YEAR-GATE.json"   # r1754: capacity as the year gate measures it


def _year_gate_face(results_dir=None):
    """r1754: 年闸自己算的容量面（`books[0].capacity_cny_1day_5pct`）。

    `_json_face` 只认 results/ 根下的 basename，这张面在子目录里，所以单独取。
    读不到就是 None——调用方必须说「这一问这张面没有数」，不许拿池子成交额现算一个顶上
    （那样两个数来自两把尺子，读者无法对齐）。
    """
    p = os.path.join(results_dir or PATHS.results_dir, "etf_book_year_gate", "YEAR-GATE.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _json_face(rel, results_dir=None):
    p = os.path.join(results_dir or PATHS.results_dir, os.path.basename(rel))
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _permission_receipt(results_dir=None):
    return _json_face(PERMISSION_FACE, results_dir)


def _floor_face(results_dir=None):
    return _json_face(FLOOR_FACE, results_dir)


def sheet_floor(decision_date=None, results_dir=None):
    """r1497: which floor caps this sheet, and where its memory lives.

    r1456 measured the schedule that erases a permission: `k_schedule()` re-derives k from
    an expanding beta and a single up-step exceeds a whole cut. The sheet answers that by
    capping at the floor it reads from PERMISSION_FACE. But that receipt is a
    CURRENT-MOMENT object, regenerated every run: if it is absent, unreadable, or a round
    skips its producer, `_json_face` answers None and the trim disappears without a word.
    The append-only ledger that DOES remember every issued floor
    (results/etf_book_floor_ledger.json, rows of permitted_k with their decision_date) was
    never read by the thing that obeys it -- a memory no reader consults (r1108).

    So the chain is explicit, ordered, and published on the sheet:

        1. permission receipt      -- the live authorisation
        2. floor ledger last row   -- the memory, when the receipt is gone
        3. none                    -- UNKNOWN; never a silent pass

    `note` is None only in case 1, so a fallback can never print as if it were business
    as usual.
    """
    perm = _permission_receipt(results_dir) or {}
    pk = perm.get("permitted_k")
    if pk is not None:
        return {"floor": float(pk), "source": "permission_receipt",
                "source_path": PERMISSION_FACE,
                "decision_date": perm.get("decision_date"),
                "note": None}
    led = _floor_face(results_dir) or {}
    rows = [r for r in (led.get("rows") or []) if r.get("permitted_k") is not None]
    if rows:
        last = rows[-1]
        return {"floor": float(last["permitted_k"]), "source": "floor_ledger",
                "source_path": FLOOR_FACE,
                "decision_date": last.get("decision_date"),
                "note": ("%s 缺失或不可读：floor 取自台账最后一条签发行（决策日 %s，签发于 %s）"
                         % (PERMISSION_FACE, last.get("decision_date") or "?",
                            last.get("issued_at") or "?"))}
    return {"floor": None, "source": "none", "source_path": None,
            "decision_date": decision_date, "note":
            ("没有可用的 floor：%s 与 %s 都读不到，本单**未受额度约束**"
             % (PERMISSION_FACE, FLOOR_FACE))}


def floor_source_md(sf):
    """One line on the sheet an operator executes: which file capped this k."""
    if not sf:
        return []
    src = sf.get("source")
    if src == "permission_receipt":
        return ["- 本单的 floor 来自：权限面 `%s`（决策日 %s）"
                % (sf.get("source_path"), sf.get("decision_date") or "?")]
    if src == "floor_ledger":
        return ["- ⚠ **本单的 floor 来自额度台账，不是权限面**：%s" % sf.get("note")]
    return ["- ⚠ **本单没有 floor**：%s —— 缺件不等于可以放开仓位" % (sf.get("note") or "?")]


def swap_trigger_md(sw):
    """r1466: the ticket says what the swap is worth; it has to say when to look again too.
    Absent or unreadable prints one line -- an empty section would read as "nothing to watch"
    (r1108 有产无读)."""
    if sw is None:
        return ["", "## 换票之后什么时候再看一次（r1466）",
                "- **这一问答不了**：没有已发布的换票触发面（跑 "
                "scripts/etf_book_swap_trigger.py run）。缺面不等于没有要看的数。", ""]
    L = ["", "## 换票之后什么时候再看一次（r1466）",
         "- %s" % sw["recheck_rule"]]
    for r in sw.get("pairs") or []:
        exp = r.get("expiry") or {}
        med = exp.get("median_sessions")
        exp_s = ("未测（%d 例全部未愈合）" % (exp.get("n_censored") or 0) if med is None
                 else "中位 %.0f 个交易日（%d 例回均值，%d 例未愈合）"
                 % (med, exp.get("n_completed") or 0, exp.get("n_censored") or 0))
        # an immaterial pair never had its split computed: print "not counted", not ¥0 --
        # a zero reads as "measured, and it is zero" (E206 名即语义)
        if r.get("source_verdict") == "SWAP_SAVES" and r.get("one_off_gain_cny") is not None:
            split = "一次性 ¥%s / 可重复 ¥%s" % (format(r["one_off_gain_cny"], ",.0f"),
                                                format(r.get("repeatable_gain_cny") or 0, ",.0f"))
        else:
            split = "钱不单列（上游面判为 %s）" % (r.get("source_verdict") or "?")
        L.append("- `%s → %s`：今日 %s pp 对历史均值 %s pp｜%s｜"
                 "超过触发价占比 %s｜%s｜**%s**"
                 % (r["leg_symbol"], r["sibling_symbol"],
                    ("%+.2f" % r["today_gap_pp"]) if r.get("today_gap_pp") is not None else "?",
                    ("%+.2f" % r["mean_gap_pp"]) if r.get("mean_gap_pp") is not None else "?",
                    split,
                    ("%.0f%%" % (100.0 * r["window_share"]))
                    if r.get("window_share") is not None else "?", exp_s, r["verdict"]))
    _sc = sw.get("toll_scope") or {}
    if _sc:
        L += ["- 读法：这条不是日历提醒。书每 %d 个交易日重排，那一天换票本来就会被重新决定；"
              "两次决策之间唯一能改主意的是价差——只有它越过**换这一次**的过路费 %.2f pp"
              "（%d 边 × 成本），再动一次才不亏。整趟一来一回 %.2f pp（%d 边）＝换回来还要"
              "再付一次：那个数只回答「这趟折扣够不够补回全部成本」，不当门槛（r1529/r1531，"
              "两个数不得互相顶替）。"
              % (REBAL, float(_sc.get("pp") or 0.0), int(_sc.get("sides") or 0),
                 float(_sc.get("trip_pp") or 0.0), int(_sc.get("trip_sides") or 0)), ""]
    else:
        # an older face carries the number without its scope: print it and say so, because
        # silently reading 0.16 as the whole manoeuvre is the defect r1529 named (r1531)
        L += ["- 读法：这条不是日历提醒。书每 %d 个交易日重排，那一天换票本来就会被重新决定；"
              "两次决策之间唯一能改主意的是价差——只有它越过换一次的过路费（%.2f pp），"
              "再动一次才不亏。**这一面没带范围标注（旧面）**：%.2f pp 是不是整趟成本没人说过，"
              "重跑 `scripts/etf_book_swap_trigger.py run` 让面带上 r1531 的 toll_scope。"
              % (REBAL, float((sw.get("criteria") or {}).get("toll_pp") or 0.0),
                 float((sw.get("criteria") or {}).get("toll_pp") or 0.0)), ""]
    return L


def swap_stack_md(ss):
    """r1467: the sheet carries two sections that both sell the same leg.

    The trim table sells the part the floor forbids; the swap line sells the whole leg and
    prices its benefit on the *untrimmed* size. Read together the page sells more of that
    ticker than the book holds, and quotes a swap gain the permission already refused. This
    block prints the netted order -- what to type -- and the two numbers the two sections
    disagree about. An absent face prints one line, never a silent pass (r1108).
    """
    if ss is None:
        return ["", "## 这张单真正要下的是一笔还是两笔（r1467）",
                "- **这一问答不了**：没有已发布的净额单面（跑 "
                "scripts/etf_book_swap_stack.py run）。缺面不等于没有要合并的动作。", ""]
    v = ss.get("verdict")
    head = {
        "TWO_SECTIONS_OVERSELL_THE_LEG":
            "**两段话卖同一只票**：额度表卖一部分、换票线卖整只腿，照两段一起下单会卖超；"
            "顺序只有一种——先按额度裁，再拿剩下的整只腿去换。",
        "NETTED_WITH_RESIDUE":
            "**两段合成一笔**：换票在裁剪后手数上重算，整手取整零头 ¥%s 留在现金腿。"
            % format(ss.get("lot_residue_cny") or 0.0, ",.0f"),
        "NETTED_CLEAN": "**两段合成一笔，整手正好对齐**。",
        "NOTHING_TO_NET": "**今天没有要合并的动作**：本单只有额度裁剪这一件事。",
        "CANNOT_VERIFY": "**这一问答不了**：票面或换票面读不出来，不给净额单。",
    }.get(v, v or "?")
    L = ["", "## 这张单真正要下的是一笔还是两笔（r1467）", "- %s" % head]
    acts = ss.get("actions") or []
    if acts:
        L += ["", "| 方向 | 代码 | 价 | 手数 | 金额 |", "|---|---|---|---|---|"]
        for r in acts:
            L.append("| **%s** | %s | %.3f | %d | ¥%s |"
                     % (r["side"], r["symbol"], r["price"], r["lots"],
                        format(r["amount_cny"], ",.0f")))
        L.append("")
    for o in ss.get("oversell") or []:
        if o.get("swapped") and o.get("as_printed_excess"):
            L.append("- `%s`：额度表卖 %d 手 + 换票线卖 %d 手 = %d 手，账面只有 %d 手 → "
                     "照两段念会多卖 **%d 手**（净额单里只卖 %d 手）。"
                     % (o["symbol"], o["trim_sells"], o["swap_sells"],
                        o["sections_add_up_to"], o["held"], o["as_printed_excess"],
                        o["held"] - o["trim_sells"]))
    rp = ss.get("swap_repricing") or []
    if rp:
        L.append("- 换票收益按**下单量**定价，额度裁掉的那部分不会发生：合计高估 **¥%s**"
                 "（%s）。" % (format(ss.get("overstated_total_cny") or 0.0, ",.0f"),
                              "；".join("%s %s→%s" % (r["leg"],
                                                     format(r["gain_published_cny"], ",.0f"),
                                                     format(r["gain_on_trimmed_book_cny"], ",.0f"))
                                       for r in rp)))
    w = ss.get("widest_name") or {}
    b = ss.get("baskets") or {}
    if w:
        L.append("- 执行后最宽的一只是 `%s`（风险腿 %.1f%%），独立篮子数 %s → %s（%s）："
                 "把两只同一篮子的票并成一只，票数变少、篮子没变。"
                 % (w.get("symbol"), 100.0 * (w.get("share_of_risk_book") or 0.0),
                    b.get("n_before"), b.get("n_after"),
                    "未变" if b.get("n_before") == b.get("n_after") else "变了"))
    L += ["- 出处：%s。" % SWAP_STACK_FACE, ""]
    return L


def positions_md(pos):
    """r1468: the netted rows are not the whole order, and the executed book is not the sheet.

    Two things only become visible once the post-execution book is written down: the printed
    rows leave lots the same face declares it sold (the trim table's own five sells never
    became rows), and after the swap executes the account holds a different set of tickers than
    the sheet names. This block puts both on the page the desk types from. An absent face
    prints one line, never a silent pass (r1108).
    """
    if pos is None:
        return ["", "## 打印的动作能不能凑成账上的书（r1468）",
                "- **这一问答不了**：没有已发布的持仓对账面（跑 "
                "scripts/etf_book_positions.py run）。缺面不等于动作齐全。", ""]
    v = pos.get("verdict")
    head = {
        "PRINTED_ROWS_UNDERSELL_THE_BOOK":
            "**照上面这几行打字，账上还剩 ¥%s 的票没卖**——不是估值差，是打印出来的动作行"
            "没覆盖这张单自己声明的账。"
            % format(pos.get("unexplained_total_cny") or 0.0, ",.0f"),
        "PRINTED_ROWS_OVERSELL_THE_BOOK":
            "**打印的动作比声明的账买得更多**（¥%s）：纸面与账面在买入方向分叉。"
            % format(abs(pos.get("unexplained_total_cny") or 0.0), ",.0f"),
        "PRINTED_ROWS_REBUILD_THE_BOOK":
            "**打印的动作能一笔一笔复原声明的账**：没有漏印的腿，也没有多印的手数。",
        "GAPS_NOT_PRICED": "**手数对不上，但没有一条腿有当日价**：只印手数，不编金额。",
        "CANNOT_VERIFY": "**这一问答不了**：票面、净额单面或声明账缺一件，不拿缺口当零。",
    }.get(v, v or "?")
    L = ["", "## 打印的动作能不能凑成账上的书（r1468）", "- %s" % head]
    if pos.get("unexplained"):
        L += ["", "| 代码 | 票面起点 | 打印后 | 声明的账 | 差 | 差多少钱 |",
              "|---|---|---|---|---|---|"]
        for r in pos["unexplained"]:
            L.append("| %s | %d | %d | %d | **%+d 手** | %s |"
                     % (r["symbol"], r.get("sheet_lots") or 0, r["printed_lots"],
                        r["book_lots"], r["delta_lots"],
                        ("**¥%s**" % format(r["delta_cny"], ",.0f"))
                        if r.get("delta_cny") is not None else "无价，不编"))
        L += ["", "- 少的那几笔是额度裁剪表自己五腿的卖出；净额单只把换票的两笔卖和一笔合并买"
              "变成了动作行。**先按顺序做没错，但打字要补上这 %d 笔**。"
              % len(pos["unexplained"])]
    base = pos.get("next_order_base") or {}
    if base:
        L.append("- 执行后的账已写下（bar `%s`：风险腿 ¥%s / 现金 ¥%s / %d 只）："
                 "**下一张单从这本账起算**，不从上一条票面起算。"
                 % (base.get("bar"), format(base.get("risk_book_cny") or 0.0, ",.0f"),
                    format(base.get("cash_cny") or 0.0, ",.0f"), base.get("holdings") or 0))
        if pos.get("base_divergence_total_cny"):
            L.append("- 按票面修回来要再打 ¥%s：换票执行后票面与账本已不是同一批票"
                     "（票面还写着换出的两只），这个数就是错误底座的名义代价。"
                     % format(pos["base_divergence_total_cny"], ",.0f"))
    elif v != "CANNOT_VERIFY":
        L.append("- **没有写下的执行后账**：下一张单只能退回上一张票面起算，那正是两本账分叉的入口。")
    L += SWU.inside_md_lines(pos.get("discount_inside_holdings"))
    L += ["- 出处：%s。" % POSITIONS_FACE, ""]
    return L


def executed_base(asof=None):
    """r1471: size the sheet from the account that exists, not from the engine's book.

    r1468 wrote the post-execution book down and r1469 accrued it bar by bar, but nothing
    that CUTS an order read it: the ticket still sized k off the engine's own ledger
    (k=0.460253) while the desk actually holds k=0.392401. That gap is not bookkeeping --
    it is the exact 6.79pp the permission table was already trimming away, i.e. CNY 67,852
    of notional exposure the account does not carry. Printing the fork (r1470) is not the
    same as closing it here.
    """
    pos = _json_face(POSITIONS_FACE)
    if pos is None:
        return {"status": "absent", "face": POSITIONS_FACE,
                "sentence": "没有执行后的账（%s 缺失）：本单只能退回引擎账起算" % POSITIONS_FACE}
    b = pos.get("next_order_base") or {}
    bar, risk, cash = b.get("bar"), b.get("risk_book_cny"), b.get("cash_cny")
    if risk is None or cash is None or (float(risk) + float(cash)) <= 0:
        return {"status": "unreadable", "face": POSITIONS_FACE,
                "sentence": "执行后的账读不出风险腿/现金（%s）：缺数不等于空仓" % POSITIONS_FACE}
    total = float(risk) + float(cash)
    k_exec = float(risk) / total
    div = ((pos.get("engine_book") or {}).get("divergence") or {})
    k_engine = div.get("engine_k")
    out = {"status": "ok", "face": POSITIONS_FACE, "bar": bar,
           "risk_book_cny": round(float(risk), 2), "cash_cny": round(float(cash), 2),
           "nav_cny": round(total, 2), "k_executed": round(k_exec, 6),
           "k_engine": None if k_engine is None else round(float(k_engine), 6),
           # r1564: the starting book's provenance travels with it. A row that declared the
           # book without printing the trades that build it is not an execution, and this
           # sheet must say so where it sizes itself from it.
           "arrival": b.get("arrival"), "arrival_actions": b.get("arrival_actions"),
           "holdings": b.get("holdings")}
    if k_engine is not None:
        out["k_gap"] = round(float(k_engine) - k_exec, 6)
        out["notional_gap_cny"] = round((float(k_engine) - k_exec) * total, 2)
    if asof is not None and bar != asof:
        out["status"] = "stale"
        out["sentence"] = ("执行后的账停在 %s，本单定价 bar 是 %s：两天的账不能拿来起算"
                           % (bar, asof))
    return out


def executed_base_md(base):
    """Print which book this sheet sized from. An unreadable base prints one line."""
    if base is None:
        return []
    st = base.get("status")
    sz = base.get("sizing") or {}
    L = ["", "## 这张单从哪一本账起算（r1471）"]
    _same_bar = sz.get("source") == "rule_same_bar_outcome"
    if st == "ok":
        L += ["- %sbar `%s` 风险腿 ¥%s / 现金 ¥%s → k=**%.6f**（账上 %d 只）。"
              % ("**这本账是本单自己的结果，不作起算**：" if _same_bar
                 else "**从执行账起算**：",
                 base["bar"], format(base["risk_book_cny"], ",.0f"),
                 format(base["cash_cny"], ",.0f"), base["k_executed"],
                 base.get("holdings") or 0)]
        if base.get("k_engine") is not None and abs(base.get("k_gap") or 0.0) > 1e-9:
            L += ["- 引擎账 k=%.6f 与账本差 **%+.6f**（¥%s 名义额）：引擎账是规则算出来的、"
                  "从没被额度裁过，照它下单等于把账上没有的仓位再买一遍。%s"
                  % (base["k_engine"], base["k_gap"],
                     format(base.get("notional_gap_cny") or 0.0, ",.0f"),
                     "" if _same_bar else "本单的手数按执行账裁。")]
        if base.get("arrival") == "declared":
            L += ["- **起点是声明，不是成交**：这本账是上一张单写下的目标（动作行 %s 笔），"
                  "没有任何一笔交易把它搬过去。本单按它裁手数，等于假设那些换仓已经发生；"
                  "若券商侧实际没成交，本单的口径会与持仓不符——下单前用对账单核一次。"
                  % (base.get("arrival_actions") if base.get("arrival_actions") is not None
                     else 0)]
    elif st == "stale":
        L += ["- **不能用这本账起算**：%s" % base.get("sentence"),
              "- 本单一律退回引擎账，并在票面注明——把旧账当今天的账，正是两本账分叉的入口。"]
    else:
        L += ["- **这一问答不了**：%s" % base.get("sentence"),
              "- 缺面读成「没有持仓」会把整本书从现金重建，所以只印这一行。"]
    if sz.get("source") == "rule_same_bar_outcome":
        L += ["- **本单的 k 不取这本账**：账本 `%s` 那一行是**本张单自己执行后的结果**——"
              "票面按 k 下单、整手只花得比 k 少、账本记下更小的 k，再拿它回来定 k 就是"
              "一条只降不升的循环（r1476 实测 0.389744→0.389298→0.388680）。所以这一轮"
              "沿用规则 k，执行后的 k=%.6f 只作披露、不作输入。"
              % (sz.get("account_bar"), float(sz.get("k_executed") or 0.0))]
    elif sz.get("source") == "executed":
        L += ["- 本单按执行账 `%s` 的 k 定规模（那是**已经存在的一本书**，不是本轮结果）。"
              % sz.get("account_bar")]
    L += ["- 出处：%s。" % (base.get("face") or POSITIONS_FACE), ""]
    return L


def _premium_face(results_dir=None):
    """Read the premium face, which lives in a sub-directory -- `_json_face` keeps only the
    basename, so it would answer None for this one and print 'no premium' on every sheet."""
    return _premium_face_file(PREMIUM_FACE, results_dir)


def _premium_face_file(rel, results_dir=None):
    """One loader for every face under results/etf_premium/ (r1499b: two producers, two files)."""
    p = (os.path.join(results_dir, os.path.basename(rel))
         if results_dir is not None else os.path.join(BASE, rel))
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def premium_read(ticket, asof=None, results_dir=None):
    """r1499: the premium reading r1497/r1498 built, cut to the legs this sheet buys.

    r1498 closed with "2 of 5 legs move more when the NAV stamp shifts than the premium
    they print" and wrote that sentence into results/etf_premium/ and a research note --
    the trader holding ORDER-<asof>.md never saw it. A number that lives only in the
    producer's file is not a disclosure (E281 family), so this cuts the published face to
    this sheet's own legs and hands the renderer one dict.

    Pure given the face: no data reads, no re-derivation. Verdict words are the producer's;
    an absent leg is named rather than read as "no premium".
    """
    out = {"status": "missing", "face_asof": None, "stale": None, "rows": [],
           "face_session": None, "face_session_field": None,
           "face_off_session_legs": [],
           "lag_dominated": [], "unpriced": [], "missing_legs": [], "nav_lag_days": [],
           "pct_status": "missing", "pct_face_asof": None, "pct_stale": None,
           "pct_missing_legs": [], "pct_sentence": None, "pct_revert_cny": None,
           "pct_dropped_total": None, "pct_disagree_legs": [], "pct_max_shift_pp": None,
           "fwd_status": "missing", "fwd_face_asof": None, "fwd_stale": None,
           "fwd_verdict": None, "fwd_horizon": None, "fwd_sentence": None,
           "fwd_caveat": None, "fwd_rows": [], "fwd_missing_legs": [],
           "fwd_cny_total": None,
           "fwd_sample_signature": None, "fwd_sample_legs": [],
           "fwd_sample_changed": None, "fwd_sample_previous_legs": [],
           "fwd_sample_previous_session": None,
           "fwd_defer_verdict": None, "fwd_defer_band": None,
           "fwd_defer_sentence": None, "fwd_defer_rows": []}
    face = _premium_face(results_dir)
    pct = _premium_pct_face(results_dir)
    fwd = _premium_forward_face(results_dir)
    fwd_legs = {}
    if fwd is not None:
        out["fwd_status"] = "produced"
        horizon = fwd.get("verdict_horizon")
        out["fwd_horizon"] = horizon
        out["fwd_face_asof"] = fwd.get("ticket_session")
        out["fwd_stale"] = bool(asof and out["fwd_face_asof"]
                               and str(asof) != str(out["fwd_face_asof"]))
        out["fwd_verdict"] = fwd.get("verdict")
        out["fwd_sentence"] = fwd.get("sentence")
        out["fwd_caveat"] = fwd.get("caveat")
        # r1562: which funds this column measured. A verdict whose member set was replaced
        # is a statement about other funds -- r1561 saw MIXED/-0.133 become
        # HIGH_PREMIUM_PAYS/+0.023 with no new information about the old legs at all.
        _smp = fwd.get("sample") or {}
        out["fwd_sample_signature"] = _smp.get("signature")
        out["fwd_sample_legs"] = list(_smp.get("legs") or [])
        out["fwd_sample_changed"] = _smp.get("changed_from_previous")
        out["fwd_sample_previous_legs"] = list(_smp.get("previous_legs") or [])
        out["fwd_sample_previous_session"] = _smp.get("previous_session")
        hz = (fwd.get("horizons") or {}).get(str(horizon)) or {}
        fwd_legs = {l.get("symbol"): l for l in (hz.get("legs") or []) if isinstance(l, dict)}
        _cny = 0.0
        _cny_seen = False
        for r in ((ticket or {}).get("order") or []):
            sym = r.get("symbol")
            l = fwd_legs.get(sym)
            if l is None:
                out["fwd_missing_legs"].append(sym)
                continue
            bucket = l.get("latest_bucket")
            b = ((l.get("buckets") or {}).get(bucket) or {})
            out["fwd_rows"].append({"symbol": sym, "bucket": bucket,
                                    "latest_pctile": l.get("latest_pctile"),
                                    "mean_pct": b.get("mean_pct"), "n": b.get("n"),
                                    "t": b.get("t"),
                                    "nonoverlap_obs": l.get("nonoverlap_obs"),
                                    "amount_cny": l.get("amount_cny"),
                                    "same_bucket_move_cny": l.get("same_bucket_past_move_cny")})
            if l.get("same_bucket_past_move_cny") is not None:
                _cny += float(l["same_bucket_past_move_cny"])
                _cny_seen = True
        out["fwd_cny_total"] = round(_cny, 2) if _cny_seen else None
        # the horizon this order can actually wait for: one session. Read from the same
        # producer face (never recomputed here) and carried per leg of THIS order.
        one = fwd.get("one_session") or {}
        if one:
            band = one.get("band")
            out["fwd_defer_verdict"] = one.get("verdict")
            out["fwd_defer_band"] = band
            out["fwd_defer_sentence"] = one.get("sentence")
            for r in ((ticket or {}).get("order") or []):
                l = (one.get("legs") or {}).get(r.get("symbol"))
                if not isinstance(l, dict):
                    continue
                b = ((l.get("bands") or {}).get(band) or {})
                out["fwd_defer_rows"].append({
                    "symbol": l.get("symbol"), "band": l.get("latest_band"),
                    "latest_pctile": l.get("latest_pctile"),
                    "n": b.get("n"), "median_pct": b.get("median_pct"),
                    "share_down": b.get("share_down")})
    pct_legs = {}
    if pct is not None:
        out["pct_status"] = "produced"
        out["pct_face_asof"] = _pct_session(pct)
        out["pct_stale"] = bool(asof and out["pct_face_asof"]
                                and str(asof) != out["pct_face_asof"])
        pct_legs = {l.get("symbol"): l for l in (pct.get("legs") or []) if isinstance(l, dict)}
        summ = pct.get("summary") or {}
        out["pct_sentence"] = summ.get("sentence")
        out["pct_revert_cny"] = summ.get("revert_to_own_median_cny")
        out["pct_dropped_total"] = summ.get("n_gap_excluded_total")
        out["pct_disagree_legs"] = list(summ.get("rulers_disagree") or [])
        _shift = None
        for _l in (pct.get("legs") or []):
            _a, _b = _l.get("rank_of_latest"), _l.get("rank_of_latest_clean")
            if _a is None or _b is None:
                continue
            _d = abs(float(_a) - float(_b)) * 100.0
            _shift = _d if _shift is None else max(_shift, _d)
        out["pct_max_shift_pp"] = _shift
    if face is None:
        return out
    out["status"] = "produced"
    out["face_asof"] = _premium_session(face.get("ticket_path"))
    out["stale"] = bool(asof and out["face_asof"] and str(asof) != out["face_asof"])
    # r1607: the producer now says which session its per-leg "today" row was priced on, and
    # which field it read that date from. Before this the sheet had only the ticket's
    # filename; a reading that had drifted to a later bar would have looked identical.
    out["face_session"] = face.get("book_session") or face.get("ticket_session")
    out["face_session_field"] = face.get("ticket_session_field")
    out["face_off_session_legs"] = list(face.get("off_session_legs") or [])
    legs = {l.get("symbol"): l for l in (face.get("legs") or []) if isinstance(l, dict)}
    for r in ((ticket or {}).get("order") or []):
        sym = r.get("symbol")
        l = legs.get(sym)
        p = pct_legs.get(sym)
        if p is None and pct is not None:
            out["pct_missing_legs"].append(sym)
        if l is None:
            out["missing_legs"].append(sym)
            continue
        out["rows"].append({"symbol": sym,
                            "class": l.get("class") or r.get("class") or "?",
                            "latest_pct": l.get("latest_pct"),
                            "median_pct": l.get("median_pct"),
                            "lag_median_pp": l.get("lag_spread_median_pp"),
                            "lag_latest_pp": l.get("lag_spread_latest_pp"),
                            "nav_lag_days": l.get("latest_nav_lag_days"),
                            "nav_source": l.get("nav_source"),
                            "session_state": l.get("session_state"),
                            "price_session": l.get("price_session"),
                            "counted": l.get("counted"),
                            "verdict": l.get("verdict") or "?",
                            "rank": (p or {}).get("rank_of_latest"),
                            "rank_n": (p or {}).get("n"),
                            "rank_verdict": (p or {}).get("verdict"),
                            # r1566: the same rank over the sessions that carry a NEW
                            # valuation. A stamp repeating its predecessor's number is a
                            # row where the denominator could not move, and a tail that
                            # only exists on such rows is not a tail.
                            "rank_clean": (p or {}).get("rank_of_latest_clean"),
                            "rank_clean_n": (p or {}).get("n_clean"),
                            "rank_clean_verdict": (p or {}).get("verdict_clean"),
                            "rank_dropped": (p or {}).get("n_gap_excluded"),
                            "rank_rulers_disagree": (p or {}).get("rulers_disagree")})
        if l.get("verdict") == "LAG_DOMINATED":
            out["lag_dominated"].append(sym)
        if l.get("verdict") == "UNPRICED":
            out["unpriced"].append(sym)
        if l.get("latest_nav_lag_days") is not None:
            out["nav_lag_days"].append(int(l["latest_nav_lag_days"]))
    return out


def _premium_pct_face(results_dir=None):
    """r1499b: where today's premium ranks inside that fund's own disclosed-NAV history."""
    return _premium_face_file(PREMIUM_PCT_FACE, results_dir)


def _premium_forward_face(results_dir=None):
    """r1501: what happened to the price after a reading like today's, per leg."""
    return _premium_face_file(PREMIUM_FORWARD_FACE, results_dir)


def _pct_session(pct):
    """The session the percentile face was cut for -- it publishes a ticket dict, not a path."""
    t = (pct or {}).get("ticket")
    if isinstance(t, dict):
        return t.get("as_of")
    return _premium_session(t)


def _premium_session(path):
    """The session the premium face was cut for, from its own ticket path."""
    if not path:
        return None
    name = os.path.basename(str(path).replace("\\", "/"))
    if name.startswith("TICKET-") and name.endswith(".json"):
        return name[len("TICKET-"):-len(".json")]
    return None


def _pp(v):
    return "-" if v is None else "%+.2f%%" % float(v)


def _rank(v, n=None):
    """A percentile is only readable with its denominator: 99.8% of how many sessions."""
    if v is None:
        return "-"
    try:
        s = "%.1f%%" % (100.0 * float(v))
    except (TypeError, ValueError):
        return "-"
    return s if n is None else "%s (n=%d)" % (s, int(n))


def premium_read_md(tk):
    """Print the premium per leg beside its own standing level and its stamp sensitivity."""
    if tk is None:
        return []
    if tk.get("status") != "produced":
        return ["", "## 溢价读数（本单每只买的是什么价）",
                "- **本单没有溢价读数**：`%s` 未产出或读不出。缺读数**不等于**没有溢价——"
                "它只说明这笔单落在什么价位上是未知的。" % PREMIUM_FACE, ""]
    L = ["", "## 溢价读数（本单这 %d 只各是多少价）" % len(tk.get("rows") or [])]
    if tk.get("stale"):
        L += ["- **这张溢价面切的是 `%s`，不是本单的日子**：读数与今日下单不同源，"
              "只能作参考，不能拿它说今天的贵贱。" % (tk.get("face_asof") or "?")]
    if tk.get("face_session"):
        L += ["- 上面那列「今日溢价」量的是 **`%s` 这一场**（生产者的日期取自 `%s`）；"
              "不是别的一天的数。"
              % (tk.get("face_session"), tk.get("face_session_field") or "未知字段")]
    _off = tk.get("face_off_session_legs") or []
    if _off:
        L += ["- **其中 %d 只的读数不在本单这一场，已从任何合计里拿掉**：%s —— "
              "没落到本单那一天的 bar 上，就不是这张单付的价。"
              % (len(_off), "；".join(
                  "`%s` 量的是 %s（本单 %s）" % (o.get("symbol"), o.get("price_session") or "无 bar",
                                                 o.get("ticket_session") or "?")
                  for o in _off))]
    if tk.get("rows"):
        L += ["", "| 代码 | 类别 | 今日溢价 | 自身中位 | 自身分位(n) | 自身分位·只算新估值(n) | 戳敏(中位) | 戳敏(今日) | NAV 戳落后 | 判词 |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for r in tk["rows"]:
            _same = r.get("session_state") in (None, "SAME_SESSION")
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                     % (r["symbol"], r["class"],
                        _pp(r.get("latest_pct")) if _same
                        else "不同场（%s 的 bar）" % (r.get("price_session") or "?"),
                        _pp(r.get("median_pct")),
                        _rank(r.get("rank"), r.get("rank_n")),
                        _rank(r.get("rank_clean"), r.get("rank_clean_n")),
                        _pp(r.get("lag_median_pp")), _pp(r.get("lag_latest_pp")),
                        ("%d 天" % r["nav_lag_days"]) if r.get("nav_lag_days") is not None else "-",
                        r.get("verdict") or "?"))
    if tk.get("pct_status") != "produced":
        L += ["", "- **本单没有分位读数**：`%s` 未产出或读不出。缺分位**不等于**今天的溢价在常态里——"
              "它只说明这只基金今天排第几是未知的。" % PREMIUM_PCT_FACE]
    else:
        if tk.get("pct_stale"):
            L += ["", "- **分位面切的是 `%s`，不是本单的日子**：那一列只作参考。"
                  % (tk.get("pct_face_asof") or "?")]
        if tk.get("pct_missing_legs"):
            L += ["- **本单买了 %s，但分位面里没有它** —— 那不是「排在中位」，是没测。"
                  % "、".join(tk["pct_missing_legs"])]
        if tk.get("pct_sentence"):
            L += ["- 分位一句话（生产者的原句）：%s。这句话里的 ￥%s 是**假设读数**（各腿回到自己中位），"
                  "不是预测，也不构成「该减仓」的判断。"
                  % (tk["pct_sentence"],
                     "{:,.0f}".format(float(tk["pct_revert_cny"]))
                     if tk.get("pct_revert_cny") is not None else "?")]
        L += ["- 分位与戳敏问的是两件事：一个问「在自己历史里排第几」，一个问「这个读数是不是净值戳造出来的」。"
              "**高分位不是卖单**：限购的基金可以常年溢价（本面不持有申购状态数据，限购假设未经证明）。",
              "- 尺子：收盘价 ÷ 最新已披露单位净值 − 1；盘中 IOPV（篮子估值）是另一把尺子，两个数并列不相加、不换算。"]
        # r1566: a rank counts sessions, and not every session carries a new valuation.
        if tk.get("pct_dropped_total") is not None:
            _shift = tk.get("pct_max_shift_pp")
            _dis = tk.get("pct_disagree_legs") or []
            L += ["- **第二列「只算新估值」**：把每只基金里「净值戳沿用上一日数字、分母当天不可能动」的会话剔掉再排一次"
                  "（本单共剔 %d 个会话），分位最多移动 %s，%s。"
                  % (int(tk["pct_dropped_total"]),
                     "-" if _shift is None else "%.1fpp" % float(_shift),
                     ("判词改变的腿：%s —— 那说明原来那个尾部读数站不住" % "、".join(_dis))
                     if _dis else "没有一只腿的判词改变"),
                  "- 这一列**只**剔完全沿用的净值戳；净值只微动（分红、份额折算）的行不在它的射程内，"
                  "那些行归 `PREMIUM-SUBSCRIPTION.json` 的单行段面量，本页不替它下判断。"]
    if tk.get("fwd_status") != "produced":
        L += ["", "- **本单没有后续读数**：`%s` 未产出或读不出。缺这张面**不等于**「付高溢价之后没什么事」——"
              "它只说明这条路还没被量过。" % PREMIUM_FORWARD_FACE]
    else:
        if tk.get("fwd_stale"):
            L += ["", "- **后续面切的是 `%s`，不是本单的日子**：那一列只作参考。"
                  % (tk.get("fwd_face_asof") or "?")]
        if tk.get("fwd_rows"):
            L += ["", "| 代码 | 今日档位 | 该档过去 %s 日后均涨 | 样本 n | t | 非重叠观测 | 本单金额 | 同档历史均值折成钱 |"
                  % (tk.get("fwd_horizon") or "?"),
                  "|---|---|---|---|---|---|---|---|"]
            for r in tk["fwd_rows"]:
                L.append("| %s | %s | %s | %s | %s | %s | %s | %s |"
                         % (r["symbol"], r.get("bucket") or "?",
                            _pp(r.get("mean_pct")),
                            "-" if r.get("n") is None else "%d" % int(r["n"]),
                            "-" if r.get("t") is None else "%+.1f" % float(r["t"]),
                            "-" if r.get("nonoverlap_obs") is None else "%d" % int(r["nonoverlap_obs"]),
                            "-" if r.get("amount_cny") is None else "{:,.0f}".format(float(r["amount_cny"])),
                            "-" if r.get("same_bucket_move_cny") is None
                            else "{:+,.0f}".format(float(r["same_bucket_move_cny"]))))
        if tk.get("fwd_cny_total") is not None:
            L += ["", "- 本单只要能取到的 leg 同档历史均值折成钱合计 **￥%s**——这是这些 leg 在**同样档位**下过去 %s 日的平均表现，"
                  "乘的是**本单的金额**，不是预测、不是止损线、也不是「该不该买」的答案。"
                  % ("{:+,.0f}".format(float(tk["fwd_cny_total"])), tk.get("fwd_horizon") or "?")]
        if tk.get("fwd_missing_legs"):
            L += ["- **本单买了 %s，但后续面里没有它** —— 那不是「历史无异常」，是没测。"
                  % "、".join(tk["fwd_missing_legs"])]
        if tk.get("fwd_sentence"):
            L += ["- 生产者原句（判词 **%s**，窗口 %s 日）：%s"
                  % (tk.get("fwd_verdict") or "?", tk.get("fwd_horizon") or "?", tk["fwd_sentence"])]
        # one session: the only horizon this order can choose to wait for
        if tk.get("fwd_defer_verdict") is not None:
            band = tk.get("fwd_defer_band") or "?"
            L += ["", "- **等一个会话再买，历史上有没有用**（判词 **%s**，档 `%s`）：下面这张表问的是"
                  "「这只基金自己在同一档位时，下一个会话的价格往哪走」——不是预测今天。"
                  % (tk["fwd_defer_verdict"], band)]
            rows = [r for r in (tk.get("fwd_defer_rows") or [])
                    if r.get("n") not in (None, 0)]
            if rows:
                L += ["", "| 代码 | 今日自身分位 | 该档下一会话涨跌中位 | 下跌占比 | 样本 n |",
                      "|---|---|---|---|---|"]
                for r in rows:
                    L.append("| %s | %s%% | %s | %s | %d |"
                             % (r["symbol"],
                                "-" if r.get("latest_pctile") is None
                                else "%.1f" % float(r["latest_pctile"]),
                                _pp(r.get("median_pct")),
                                "-" if r.get("share_down") is None
                                else "%.0f%%" % (100.0 * float(r["share_down"])),
                                int(r["n"])))
            else:
                L += ["- 本单没有 leg 的历史走到过这一档 —— 那不是「等一天没差别」，是这只基金在这档位上还没被观察到。"]
            if tk.get("fwd_defer_sentence"):
                L += ["- 生产者原句：%s" % tk["fwd_defer_sentence"]]
        # r1562: name what the column measured. A replaced leg set makes yesterday's verdict
        # a statement about other funds, and nothing on this sheet used to say so.
        if tk.get("fwd_sample_changed"):
            L += ["- **这张面的样本被换过**：上一次发布量的是 %s（%s 的票面），这一次是 %s。"
                  "两个判词属于各自的样本 —— **不能跨日比较**，也不是「数据变了」。"
                  % ("、".join(tk.get("fwd_sample_previous_legs") or []) or "?",
                     tk.get("fwd_sample_previous_session") or "?",
                     "、".join(tk.get("fwd_sample_legs") or []) or "?")]
        elif tk.get("fwd_sample_signature"):
            L += ["- 样本与上一次发布相同（%s，签名 `%s`）——这一列的判词可以与上一日并读。"
                  % ("、".join(tk.get("fwd_sample_legs") or []),
                     tk["fwd_sample_signature"])]
        L += ["- **这一列量的是价格，不是建议**：高溢价不是卖单（限购基金可常年溢价），"
              "低分位也不是买点；本面只回答「上一次有人在这个价位买，之后价格怎么走」。",
              "- 出处：`%s`（scripts/etf_book_premium_forward.py 单一生产者）。" % PREMIUM_FORWARD_FACE]
    lagged = tk.get("lag_dominated") or []
    if lagged:
        L += ["", "- **%d 只（%s）今日的读数随 NAV 戳动多于它自己印出来的溢价** —— "
              "这几只今天的溢价不能判贵贱，戳换一天，读数就换一个方向。"
              % (len(lagged), "、".join(lagged))]
    elif tk.get("rows"):
        L += ["", "- 本单没有 leg 的读数被 NAV 戳主导。"]
    if tk.get("unpriced"):
        L += ["- 读不出价的 leg（没有可用价格/净值配对）：%s。" % "、".join(tk["unpriced"])]
    if tk.get("missing_legs"):
        L += ["- **本单买了 %s，但溢价面里没有它** —— 那不是零溢价，是没测。"
              % "、".join(tk["missing_legs"])]
    lag_days = sorted(set(tk.get("nav_lag_days") or []))
    if lag_days:
        L += ["- 本单各 leg 的 NAV 戳落后 %s 天：溢价的分母本身是一个旧数。"
              % "/".join(str(d) for d in lag_days)]
    L += ["- **本单的金额与手数不由溢价决定**：规则只看横截面排序，溢价不参与定仓。"
          "所以这段读数用来回答「不要因为它看起来便宜/贵就改单」，它不是择时信号。",
          "- 出处：`%s`（scripts/etf_book_premium_persistence.py 单一生产者）。" % PREMIUM_FACE,
          "- 出处：`%s`（scripts/etf_book_premium_percentile.py 单一生产者）。" % PREMIUM_PCT_FACE,
          ""]
    return L


def sizing_level(base, asof, k_engine, floor=None):
    """r1476: which k this sheet ORDERS, and why -- and the one case that must not feed back.

    r1471 sized the sheet from the executed account so the ticket stops ordering a book the
    desk does not hold. That is right when the account row comes from an EARLIER bar. It is
    wrong when the row was written by this same bar's own sheet: the sheet asks for k, whole
    lots spend less than k, the ledger writes the smaller executed k, and the next run of the
    same bar orders from that smaller number -- a monotone fixed-point iteration with a floor
    in it. Measured on 2026-11-06 by re-walking the chain three times: 0.389744 -> 0.389298
    -> 0.388680, ~0.0006 per run and never converging. r1474's "ticket k = ledger k" was two
    numbers that happened to meet at one point, not a mechanism.

    So: a ledger row for the bar being priced is the OUTCOME of this ticket and may not be
    its input; the level then comes from the sizing rule alone (the permission face still
    trims it). A row from an earlier bar is still an input, because that book really exists.
    """
    k_rule = float(k_engine)
    fl = None if floor is None else float(floor)
    # The permission is a hard cap, so the authorized level is min(rule, floor): asking for
    # the rule's k and then printing a trim table would tell the desk to sell names it does
    # not hold (the account already sits below the floor).
    cap = (lambda k: k if fl is None else min(float(k), fl))
    st = (base or {}).get("status")
    if st != "ok":
        return {"k": cap(k_rule), "source": "rule", "account_bar": None,
                "k_executed": None, "capped_by_floor": fl is not None and k_rule > fl,
                "reason": "no executed account to size from (base %s)" % st}
    bar = (base or {}).get("bar")
    if asof is not None and bar == asof:
        return {"k": cap(k_rule), "source": "rule_same_bar_outcome",
                "account_bar": bar, "k_executed": base.get("k_executed"),
                "capped_by_floor": fl is not None and k_rule > fl,
                "reason": ("the executed account for %s was written by this bar's own sheet, "
                           "so it is this ticket's outcome and cannot size it" % bar)}
    return {"k": cap(base["k_executed"]), "source": "executed",
            "account_bar": bar, "k_executed": base.get("k_executed"),
            "capped_by_floor": fl is not None and float(base["k_executed"]) > fl,
            "reason": "sized from the executed account for %s, a book that exists" % bar}


SIZING_PREREG_FACE = "results/etf_book_sizing_prereg.json"


def floor_quoting_faces(results_dir=None, floor=None, tol=1e-6):
    """r1478: which published faces carry this floor, derived by reading them.

    A re-issue is not one number moving: every receipt that quotes the floor is written
    against the old one, and the list of those receipts is exactly what has to be rebuilt.
    Writing that list by hand is the r1108 mistake one level up (a list nobody maintains
    reads as "nothing depends on this"), so the list is produced by scanning the published
    results tree for the floor's own value under a key that names it (k / floor / permitted).
    Faces that ISSUE the floor are tagged `source`, everything else `consumer`.
    """
    root = results_dir or PATHS.results_dir
    if floor is None:
        return {"status": "unreadable", "faces": [],
                "sentence": "没有可比的 floor 值，引用面无从清点（缺数不等于没有下游）"}
    want = float(floor)
    faces = {}

    def walk(obj, path, rel):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    walk(v, path + "/" + k, rel)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    name = str(k).lower()
                    if ("k" in name or "floor" in name or "permitted" in name) \
                            and abs(float(v) - want) <= tol:
                        entry = faces.setdefault(rel, [])
                        if len(entry) < 6:
                            entry.append(path + "/" + k)
        elif isinstance(obj, list):
            for i, v in enumerate(obj[:200]):
                if isinstance(v, (dict, list)):
                    walk(v, path + "[%d]" % i, rel)

    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if not fn.lower().endswith(".json"):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            try:
                with open(p, encoding="utf-8") as f:
                    walk(json.load(f), "", rel)
            except (OSError, ValueError):
                continue
    src = {os.path.basename(PERMISSION_FACE), os.path.basename(RULERS_FACE)}
    out = [{"face": "results/" + rel, "role": "source" if rel.split("/")[-1] in src
            else "consumer", "keys": keys}
           for rel, keys in sorted(faces.items())]
    return {"status": "ok", "faces": out, "n": len(out),
            "n_consumers": sum(1 for f in out if f["role"] == "consumer"),
            "floor": round(want, 6),
            "sentence": "%d published faces carry k=%.6f (%d of them consume it)"
                        % (len(out), want, sum(1 for f in out if f["role"] == "consumer"))}


def band_block(ticket_k, asof=None, prereg=None, permission=None, rulers=None,
               results_dir=None):
    """r1478: the sheet says how far its k sits from the ruler that signed it.

    r1477 pinned the band to the ruler's own noise (10.43pp of k, warn at 2 sd) and left
    the wiring for this round: an operator opening ORDER-*.md could not tell whether the
    number on it was inside the resolution of the ruler that authorised it. Two distances
    are printed, because they answer different questions: the FRESH reading re-derived on
    today's panel against the SIGNED floor (does the ruler still say the same thing), and
    the ticket's own k against that same signed floor (does the sheet obey it). The zone is
    the worse of the two -- reporting the flattering one is how a drift hides (E206).
    v1 is advisory: the band never changes k, it only refuses to stay quiet about it.
    """
    pre = prereg if prereg is not None else _json_face(SIZING_PREREG_FACE)
    band = (pre or {}).get("band") or {}
    inside = band.get("inside_pp")
    warn = band.get("warn_pp")
    if pre is None or inside is None or warn is None:
        return {"status": "unreadable", "zone": None,
                "sentence": ("没有可用的带子（%s 缺失或缺 inside_pp/warn_pp）："
                             "本单离签发的尺子有多远，这一问答不了" % SIZING_PREREG_FACE)}
    issued = None if permission is None else permission.get("permitted_k")
    fresh = None if rulers is None else rulers.get("k_now")
    if fresh is None and rulers is not None:
        fresh = ((rulers.get("rulers") or {}).get("window_x_universe") or {}).get("k")
    drift_pp = (None if issued is None or fresh is None
                else (float(fresh) - float(issued)) * 100.0)
    ticket_pp = (None if issued is None or ticket_k is None
                 else (float(ticket_k) - float(issued)) * 100.0)
    known = [abs(x) for x in (drift_pp, ticket_pp) if x is not None]
    if not known:
        return {"status": "unreadable", "zone": None, "band": band,
                "sentence": "签发的 floor 或票面 k 读不出来，距离无从计算（缺件不是合规）"}
    worst = max(known)
    zone = "inside" if worst <= float(inside) else ("warn" if worst <= float(warn)
                                                    else "outside")
    out = {"status": "ok", "zone": zone, "band": {"inside_pp": float(inside),
                                                  "warn_pp": float(warn),
                                                 "noise_pp": band.get("noise_pp")},
           "issued_k": None if issued is None else round(float(issued), 6),
           "fresh_k": None if fresh is None else round(float(fresh), 6),
           "ticket_k": None if ticket_k is None else round(float(ticket_k), 6),
           "drift_pp": None if drift_pp is None else round(drift_pp, 3),
           "ticket_gap_pp": None if ticket_pp is None else round(ticket_pp, 3),
           "worst_pp": round(worst, 3),
           # r1478: a distance of 0.000 on the first live reading is NOT "measured and
           # perfectly aligned" -- when the sheet's k IS the signed floor, both distances
           # are zero because of how the sheet was built, not because the ruler was
           # re-read and agreed. Printing 0.000 with no qualifier is the E206 shape (an
           # empty measurement that reads as a good one), so the zero says which zero it is.
           "zero_is_structural": bool(
               issued is not None and ticket_k is not None
               and abs(float(ticket_k) - float(issued)) <= 1e-9
               and (fresh is None or abs(float(fresh) - float(issued)) <= 1e-9)),
           "production_effect": band.get("production_effect"),
           "receipt": None}
    if zone == "outside":
        out["receipt"] = floor_quoting_faces(results_dir, issued)
        out["verdict"] = "BAND_EXCEEDED"
        out["sentence"] = ("本轮 k 离签发的 floor %.3fpp，超出 %.2fpp 的带子：票面 k 不变（v1 只读），"
                           "但要让换发回执重跑引用这个数的面（%s）。"
                           % (worst, float(warn),
                              out["receipt"].get("sentence") or "清单读不出来"))
    else:
        out["verdict"] = "WITHIN_BAND" if zone == "inside" else "BAND_WARN"
        out["sentence"] = ("距签发的 floor %.3fpp，落在尺子自己 %.2fpp 的分辨率%s。"
                           % (worst, float(inside),
                              "之内" if zone == "inside" else "之外（warn 档，仍不改 k）"))
    return out


def band_md(bb):
    """Print the band next to the size. Silence would read as "measured and fine"."""
    if not bb:
        return []
    L = ["", "## 这张单的 k 离签发的尺子有多远（r1478）"]
    if bb.get("status") != "ok":
        L += ["- **无法核验**：%s" % bb.get("sentence"), ""]
        return L
    if bb["zone"] == "inside":
        L += ["- 判定 **%s**：%s" % (bb["verdict"], bb["sentence"])]
    else:
        L += ["- %s 判定 **%s**：%s" % ("⚠" if bb["zone"] == "warn" else "⛔",
                                        bb["verdict"], bb["sentence"])]
    L += ["- 带子：±%.2fpp 内为「在尺子分辨率之内」，±%.2fpp 之外要换发回执"
          "（带子=尺子自己的 k 噪声%s，来自 `%s`，不许给默认值）。"
          % (bb["band"]["inside_pp"], bb["band"]["warn_pp"],
             " %.2fpp" % bb["band"]["noise_pp"] if bb["band"].get("noise_pp") else "",
             SIZING_PREREG_FACE)]
    L += ["- 三个数分开印：签发 k=%s｜本轮重读 k=%s（差 %s pp）｜本单 k=%s（差 %s pp）"
          % ("-" if bb["issued_k"] is None else "%.6f" % bb["issued_k"],
             "-" if bb["fresh_k"] is None else "%.6f" % bb["fresh_k"],
             "-" if bb["drift_pp"] is None else "%+.3f" % bb["drift_pp"],
             "-" if bb["ticket_k"] is None else "%.6f" % bb["ticket_k"],
             "-" if bb["ticket_gap_pp"] is None else "%+.3f" % bb["ticket_gap_pp"])]
    if bb.get("zero_is_structural"):
        L += ["- **这个 0.000pp 是构造出来的，不是量出来的**：本单的 k 就是签发的 floor 本身"
              "（`min(规则 k, 额度)`），所以两个距离必然为零——它说的是「票面照抄了额度」，"
              "不是「尺子重读后与签发值一致」。带子要真开火，需要额度重算出低于本单 k 的读数。"]
    if bb.get("production_effect"):
        L += ["- 这一节**只读**：%s" % bb["production_effect"]]
    rc = bb.get("receipt")
    if rc:
        if rc.get("status") == "ok":
            L += ["- **换发回执要重跑的面（%d 个，%d 个消费者）**——清单由扫描 `results/` 里"
                  "引用 k=%.6f 的已发布面派生，不是手写：" % (rc["n"], rc["n_consumers"],
                                                              rc["floor"])]
            for f in rc["faces"]:
                L.append("  - `%s`（%s）" % (f["face"], f["role"]))
        else:
            L += ["- **要重跑哪些面：这一问答不了** —— %s" % rc.get("sentence")]
    L.append("")
    return L


def floor_ledger_md(fl):
    """r1457: a trim printed on one sheet is not obedience on the next decision bar.

    r1456 measured the schedule that erases it. This line makes the sheet itself carry
    the answer, so the desk does not have to remember a verdict from another file:
    a floor that is no longer satisfied by the path is printed as REAPPLY_REQUIRED here,
    on the sheet someone actually executes. A missing ledger reads as UNKNOWN (r1108).
    """
    if fl is None:
        return ["- **额度是否仍在生效：无法核验** —— %s 缺失；票面裁剪只对这一张单有效，"
                "下一决策 bar 要重新施加（r1456）。" % FLOOR_FACE]
    a = fl.get("assessed") or {}
    v = a.get("verdict")
    if not v:
        return ["- **额度是否仍在生效：无法核验** —— %s 里没有 assessed 块。" % FLOOR_FACE]
    floor = a.get("floor")
    floor_s = "无法核验" if floor is None else "%.6f" % floor
    L = ["- 地板台账（%s）：**%s** ← 当期 floor k=%s，签发于 %s；排程末决策 bar k=%s"
         % (FLOOR_FACE, v, floor_s, a.get("floor_issued") or "?",
            "无法核验" if a.get("k_schedule_last") is None else "%.6f" % a["k_schedule_last"])]
    if v == "REAPPLY_REQUIRED":
        # r1497: "the next sheet will size over the floor" stopped being true once the sheet
        # learned to cap from a floor source it remembers. Say which world this sheet is in.
        _sfr = a.get("sheet_reads_floor") or {}
        if _sfr.get("read"):
            L += ["- 下一决策 bar：票面自己会读 floor（来源 %s，决策日 %s），**裁剪随之继承**，"
                  "不需要有人再手工施加一次；只有当权限面与台账同时缺失时才会失去约束。"
                  % (_sfr.get("source"), _sfr.get("decision_date") or "?")]
        else:
            L += ["- ⚠ **下一决策 bar 要重新裁剪**：这一张单守住了额度，但排程在那一个 bar 上 still "
                  "sizes at the ordered size —— 不重新施加，下一张单就会重新超额度。"]
    elif v == "NOT_ENFORCED":
        L += ["- ⚠ **无人执行这条额度**：排程与票面都在 floor 之上。"]
    elif v == "REISSUE_REQUIRED":
        L += ["- ⚠ **额度要重签**：它由旧票面定价，最新票面已换代。"]
    elif v == "HOLDING":
        L += ["- 路径本身已在 floor 之下，下张单无需再裁剪。"]
    if a.get("action"):
        L += ["- 该做什么：%s" % a["action"]]
    return L


def k_gap_block(ticket_json, ticket_file=None):
    """r1515: the floor's cut, name by name, on the sheet an operator executes.

    r1513 answered "which name lost how many lots, and what buys one back" in
    results/etf_book_k_gap.json; r1514 put that sentence on the CEO page. The ORDER sheet
    -- the file a desk actually reads -- still printed only the single over-the-floor
    total, so the operator holding the ticket could not see that 159577 needs 0.0110pp of
    permission to restore one lot while the others need 0.0167~0.0442pp.

    The arithmetic is NOT re-derived here: the producer (scripts/etf_book_k_gap.py) owns
    compute()/sentence()/verify(), and this block only feeds it this sheet's own ticket
    object and refuses to print a table that does not add up or that belongs to another
    bar (E289/G4 one number, one implementation). Anything unreadable is named, never
    rendered as "no cut".
    """
    face = None
    try:
        face = KG.compute(ticket_json or {})
    except Exception as exc:                      # a producer crash must not eat the sheet
        return {"status": "unreadable", "detail": "产面时出错：%s" % exc}
    if face is None:
        return {"status": "unreadable",
                "detail": "票面没有可比的规则尺寸（k_rule），逐名差额无从算起"}
    if ticket_file:
        face["ticket_file"] = ticket_file
    bad, mism = KG.verify(face, bar=(ticket_json or {}).get("as_of"),
                          ticket_file=ticket_file)
    if bad:
        return {"status": "inconsistent", "detail": "；".join(bad), "face": face}
    if mism:
        return {"status": "mismatch", "detail": "；".join(mism), "face": face}
    return {"status": "ok", "face": face}


def permission_block(ticket, perm, rulers=None, floor_src=None, k_gap=None):
    """r1455: does this sheet size to what the desk's own permission allows?

    r1450 turned five readings of one sizing rule into a permission (floor k=0.393073,
    ceiling k=0.544424) and its prereg requirement 4 asked for the chosen size to be carried
    into the 2026-11-11 ticket with the unused readings printed beside it. Nothing carried
    it: r1451 measured the ticket in force at k=0.460253 and found no module reading the
    receipt, so the file an operator executes ordered 6.72pp more than the file that
    authorises it (r1108 有产无读 in its most expensive form -- a *smaller* order is not what
    a missing reader costs you).

    So this sheet now reads the permission itself and prints, next to the weights:
    the floor, the ceiling, the size it is about to order, and -- when the order is over --
    the integer-lot trim that lands at or below the floor (shared arithmetic with
    scripts/etf_book_cut_order_gap.py, floor-and-never-round). An absent or unreadable
    receipt reads as UNKNOWN, never as a pass.

    Two published faces quote this number (results/etf_book_rebalance_permission.json and
    results/etf_book_size_rulers_decision.json). They are allowed to disagree in the world;
    they are NOT allowed to disagree silently (E289): a mismatch is printed as CONFLICT and
    the sheet refuses to call itself executable.
    """
    if not ticket:
        return {"status": "unreadable", "reason": "no_ticket", "k_gap": k_gap,
                "sentence": "本单没有可定价的仓位，额度无从对照"}
    k_now = ticket.get("beta_k")
    if k_now is None:
        return {"status": "unreadable", "reason": "ticket_missing_k", "k_gap": k_gap,
                "sentence": "票据里没有 k，额度无从对照"}
    k_now = float(k_now)
    if not perm:
        return {"status": "unreadable", "reason": "missing_permission_receipt", "k_now": k_now, "k_gap": k_gap,
                "floor_source": floor_src,
                "sentence": ("缺 %s：本单是否超出批准额度**未知**（缺件不等于合规）"
                             % PERMISSION_FACE)}
    floor = perm.get("permitted_k")
    if floor is None:
        return {"status": "unreadable", "reason": "permission_missing_floor", "k_now": k_now, "k_gap": k_gap,
                "floor_source": floor_src,
                "sentence": "%s 里没有 permitted_k，额度无从对照" % PERMISSION_FACE}
    floor = float(floor)
    ceiling = ((perm.get("naive_max_over_all_readings") or {}).get("k"))
    if ceiling is None and rulers:
        ceiling = rulers.get("k_ceiling")
    ceiling = None if ceiling is None else float(ceiling)
    nav = ticket.get("nav")
    undeployed = float(ticket.get("underspend_pct") or 0.0)

    # E289: two copies of one number must agree, or the reader is told they do not.
    # r1559 (E458 family): the old test compared `rulers.k_floor` with `permitted_k`. Those
    # are two different quantities -- k_floor is the minimum over EVERY cell on the rulers
    # face, permitted_k is the minimum over PATH cells only, because a static mix does not
    # vote on a size. Until r1557c rebuilt the rulers panel the two minima happened to be
    # the same cell, so the comparison looked like an identity test; on today's numbers they
    # differ by construction (0.343508 static vs 0.432195 path) and the sheet stamped itself
    # PERMISSION_FACES_CONFLICT on every run -- an alarm nobody could clear by complying.
    # Compare like with like: the same cell set, and print the cells the permission excluded.
    conflicts = []
    readings = perm.get("readings") or {}
    path_cells = {n: float((c or {}).get("k")) for n, c in readings.items()
                  if (c or {}).get("kind") == "path" and (c or {}).get("k") is not None}
    floor_excludes = sorted(n for n, c in readings.items()
                            if (c or {}).get("kind") in ("static", "circular"))
    path_floor = min(path_cells.values()) if path_cells else None
    if path_floor is not None and abs(path_floor - floor) > 1e-6:
        conflicts.append("权限面 permitted_k=%.6f 与它自己那批路径读数的最小值 %.6f 不一致"
                         % (floor, path_floor))
    # the same NUMBER test: a cell whose k moved between the two faces means one of them is
    # stale or was written by another recipe -- that IS a conflict, whichever way it moved.
    cell_divergence = []
    for name, c in readings.items():
        k = (c or {}).get("k")
        rc = ((rulers or {}).get("cells") or {}).get(name) or {}
        if k is None or rc.get("k") is None:
            continue
        if abs(float(k) - float(rc["k"])) > 1e-6:
            cell_divergence.append("%s: 权限面=%.6f 尺子面=%.6f"
                                   % (name, float(k), float(rc["k"])))
    if cell_divergence:
        conflicts.append("%s 与 %s 对同一批读数报了不同的数（%s）"
                         % (RULERS_FACE, PERMISSION_FACE, "；".join(cell_divergence)))
    rulers_floor = None if not rulers or rulers.get("k_floor") is None \
        else float(rulers["k_floor"])

    over = k_now > floor + 1e-6
    trim = None
    if over and nav:
        trim = trim_legs(ticket.get("order") or [], floor, float(nav), undeployed)

    unused = []
    for name, cell in (perm.get("readings") or {}).items():
        k = (cell or {}).get("k")
        if k is None:
            continue
        k = float(k)
        if abs(k - floor) <= 1e-6 or abs(k - k_now) <= 1e-6:
            continue
        unused.append({"ruler": name, "k": k,
                       "delta_vs_now_pp": (cell or {}).get("delta_vs_now_pp"),
                       "kind": (cell or {}).get("kind")})

    if conflicts:
        status = "conflict"
    elif over:
        status = "trim_required"
    else:
        status = "within_permission"
    return {"status": status,
            "k_now": k_now, "permitted_k": floor, "ceiling_k": ceiling,
            "decision_date": perm.get("decision_date"),
            "nav_cny": None if nav is None else float(nav),
            "ordered_book_cny": None if nav is None else round(k_now * float(nav), 2),
            "permitted_book_cny": None if nav is None else round(floor * float(nav), 2),
            "over_by_cny": None if nav is None else round((k_now - floor) * float(nav), 2),
            "trim": trim,
            "trim_lands_within": (None if not trim or trim.get("k_after") is None
                                  else bool(trim["k_after"] <= floor + 1e-6)),
            "unused_readings": unused,
            "conflicts": conflicts,
            "path_floor": None if path_floor is None else round(path_floor, 6),
            "path_readings": sorted(path_cells),
            "path_cells": {n: round(k, 6) for n, k in sorted(path_cells.items())},
            "floor_excludes": floor_excludes,
            "rulers_floor": None if rulers_floor is None else round(rulers_floor, 6),
            "cell_divergence": cell_divergence,
            "k_gap": k_gap,
            "artifact": PERMISSION_FACE,
            "floor_source": floor_src,
            "verdict": ("PERMISSION_FACES_CONFLICT" if conflicts else
                        "TRIM_REQUIRED" if over else "WITHIN_PERMISSION")}


def permission_md(pb, deploy="auto", cash=None):
    """Print the permission next to the weights. Silence is not an option (r1108)."""
    if pb is None:
        return []
    L = ["", "## 这张单按谁的额度下单（r1455·批准额度）"]
    if pb.get("status") == "unreadable":
        L += ["- **无法核验**：%s。" % (pb.get("sentence") or "额度读不出来"),
              "- 读法：缺件读成「合规」是最贵的一种误读，所以这一节一旦读不出来就只印这一行。", ""]
        return L
    L += ["- 额度下限 k=%.6f（风险腿 ¥%s），上限 k=%s；本单 k=%.6f（¥%s）"
          % (pb["permitted_k"], format(pb.get("permitted_book_cny") or 0, ",.0f"),
             "-" if pb.get("ceiling_k") is None else "%.6f" % pb["ceiling_k"],
             pb["k_now"], format(pb.get("ordered_book_cny") or 0, ",.0f")),
          "- 判定：**%s**%s" % (pb["verdict"],
                              "" if pb["status"] == "within_permission"
                              else "｜超出 ¥%s" % format(pb.get("over_by_cny") or 0, ",.0f"))]
    if pb.get("conflicts"):
        L += ["- ⚠ **两张已发布的额度面互相矛盾**：%s。在它们一致之前，本单不宣称自己按额度执行。"
              % "；".join(pb["conflicts"])]
    # r1559: the page used to print two k's and leave the reader to work out which one binds.
    # Say it: the limit is the minimum over PATH readings; a static mix is not a vote; and a
    # ceiling never tells the desk how much to buy.
    if pb.get("path_cells"):
        _pc = pb["path_cells"]
        _lo = min(_pc, key=lambda n: _pc[n])
        L += ["- **这个额度由谁给出**：路径读数 %s，其中最低的是 %s k=%.6f。"
              % ("、".join("%s k=%.6f" % (n, _pc[n]) for n in sorted(_pc)), _lo, _pc[_lo])]
        _ex = pb.get("floor_excludes") or []
        if pb.get("rulers_floor") is not None and pb.get("path_floor") is not None \
                and abs(pb["rulers_floor"] - pb["path_floor"]) > 1e-6:
            L += ["- 尺子面另印 k_floor=%.6f——那是**全部读数**的最小值，含 %s；它不是额度，"
                  "两个数不是同一个量，不互相校验。"
                  % (pb["rulers_floor"], "、".join(_ex) if _ex else "非路径读数")]
        _head = (float(pb["permitted_k"]) - float(pb["k_now"])) * 100.0 \
            if pb.get("nav_cny") else None
        if _head is not None and _head > 0:
            L += ["- 本单 k=%.6f 比额度低 %.2fpp（¥%s 的空位）；额度是上限不是目标，"
                  "它不告诉你该买多少，只说买到哪里为止。"
                  % (pb["k_now"], _head,
                     format((float(pb["permitted_k"]) - float(pb["k_now"]))
                            * float(pb["nav_cny"]), ",.0f"))]
    t = pb.get("trim")
    if pb["status"] != "within_permission":
        L += ["", "上面那张表是**未裁剪的下单量（不可执行）**；按额度执行要这样卖：", "",
              "| 代码 | 价 | 现手数 | 目标手数 | 卖出手数 | 卖出 CNY |",
              "|---|---|---|---|---|---|"]
        for r in (t or {}).get("legs") or []:
            if not r.get("priced"):
                L += ["| %s | %s | %s | — | — | 未定价 |"
                      % (r.get("symbol"), r.get("price"), r.get("lots_now"))]
                continue
            L += ["| %s | %s | %d | %d | %d | %s |"
                  % (r.get("symbol"), r.get("price"), r.get("lots_now"), r.get("lots_target"),
                     r.get("lots_sell"), format(r.get("sell_cny") or 0, ",.0f"))]
        L += ["",
              "- 卖出合计 %s 手 / ¥%s，整手取整后 k=%.6f（%s）"
              % ((t or {}).get("lots_sell_total"),
                 format((t or {}).get("sold_cny") or 0, ",.0f"),
                 (t or {}).get("k_after") or 0.0,
                 "不超过额度" if pb.get("trim_lands_within") else "**仍超出额度**")]
        if not pb.get("trim_lands_within"):
            L += ["- ⚠ 取整后仍超额度：这正是「四舍五入会把仓位顶回去」的地方，本单拒绝把这一版当可执行单。"]
        if t and pb["status"] == "trim_required":
            L += ["- 读法：上面那张未裁剪表是「按规则算出来的仓位」，这张裁剪表是「按额度允许的仓位」；"
                  "两者差的就是批准额度这一步，缺了它，票面读起来完全一样。"]
    if pb.get("unused_readings"):
        L += ["", "- 额度没采用的读数（同一规则、同一面板，只换尺子）：%s"
              % "；".join("%s k=%.6f（%+.2fpp，%s）"
                          % (u["ruler"], u["k"], u.get("delta_vs_now_pp") or 0.0,
                             u.get("kind") or "?")
                          for u in pb["unused_readings"])]
    kg = pb.get("k_gap")
    if kg:
        # r1515: the sentence the CEO page has carried since r1514 now also reaches the file
        # an operator executes. Same producer, same arithmetic (KG.sentence), so the two
        # faces cannot drift apart; unreadable is printed, never silently skipped.
        L += ["", "### 额度裁掉的每一手（逐名，r1515）"]
        if kg.get("status") != "ok":
            L += ["- **无法核验**：%s。这一段空白不代表没有被额度裁掉的手。"
                  % (kg.get("detail") or "k 差面读不出来"), ""]
        else:
            f = kg["face"]
            L += ["- " + KG.sentence(f), "",
                  "| 代码 | 价 | 本单手数 | 规则手数 | 少买手数 | 少买金额 | 再买一手要上调 k |",
                  "|---|---|---|---|---|---|---|"]
            for r in f["rows"]:
                L += ["| %s | %.3f | %d | %d | %d | %s | %.4fpp |"
                      % (r.get("symbol"), float(r.get("price") or 0.0),
                         int(r.get("lots_ordered") or 0), int(r.get("lots_at_rule") or 0),
                         int(r.get("short_lots") or 0),
                         format(r.get("short_cny") or 0.0, ",.2f"),
                         r.get("next_lot_dk_pp") or 0.0)]
            L += ["",
                  "- 口径：逐名差额按票面自己的 sizing NAV（%s 元）与票面自己的价算，取整规则与票面一致"
                  "（floor(目标金额 / (价×100))）。账本那侧的基座差（%s 元，accrued NAV %s 元）是另一个基，"
                  "两个数不相加；同一份逐名表另发在 results/etf_book_k_gap.json。"
                  % (format(f.get("nav_sizing_cny") or 0.0, ",.0f"),
                     format(f.get("account_base_gap_cny") or 0.0, ",.2f"),
                     format(f.get("nav_account_cny") or 0.0, ",.0f")), ""]
    L += ["- 出处：%s（决策日 %s）；裁剪算术与 scripts/etf_book_cut_order_gap.py 共用一处实现。"
          % (pb.get("artifact"), pb.get("decision_date") or "?"), ""]
    L += floor_ledger_md(_floor_face())
    L += floor_source_md((pb or {}).get("floor_source"))
    # r1913: the wait fee at THIS sheet's size, in the block that sizes it.
    # r1914: and the other leg -- the cash side's own net interest, from the reading the
    # cash section below already made (one money, one implementation, no second source).
    L += _deploy_scale_md(_deploy_price_reading() if deploy == "auto" else deploy, pb,
                          cash=cash)
    L.append("")
    return L


def bar_scope_note(feed, face):
    """Which bar sizes the book, and which bar only dates the swap window (r1595).

    The 2026-11-12 sheet printed `current` at the top and `STALE` three lines down.
    Both were true: the first says which bar the holdings and k sit on, the second says
    which bar the ten swap-section faces sit on. Nothing on the page said these are two
    different questions, so the only reading a human can get is "is this sheet today's
    or not". A face that only answers "is my bar current" cannot answer that.

    Printed only when the two actually disagree -- when both are on today's bar the
    sentence is noise, and a daily noise line is how a caveat stops being read.
    """
    if not isinstance(feed, dict) or not isinstance(face, dict):
        return []
    if feed.get("status") != "current" or not face.get("legs"):
        return []
    verdict = face.get("verdict")
    if not verdict or verdict == "FRESH":
        return []
    bad = [r for r in (face.get("legs") or []) if r.get("status") != "FRESH"]
    if not bad:
        return []
    worst = max(bad, key=lambda r: (r.get("lag_sessions") or 0))
    return ["## 两个 bar 是两个问题（本节与下一节各管什么）",
            "- **今天买什么、买多少**：由本单定价 bar **%s** 上的收盘价与 k 定"
            "（k 与目标金额见下面「今日目标」一节）。"
            % (feed.get("ticket_bar") or "?"),
            "- **换票之后什么时候再看一次**：下一节的 %d 个节停在 bar **%s**，"
            "它们只回答这个换票窗口的问题。"
            % (len(bad), worst.get("bar") or "?"),
            "- 所以「本单定价 bar = current」与「换票解释面 = %s」可以同时成立；"
            "后者会随源恢复自愈，前者不因此失真。这一节的数字仍然不能当今天的"
            "换票判据读。" % verdict,
            ""]


def _stamp_now():
    """Local-time stamp, spelled the way this repo's faces already emit it."""
    return datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def input_order_md(page_stamp=None, derived=TICKET_POINTER_REL):
    """r1890: the page says whether this sheet was priced before its own inputs moved.

    Tools/face_input_staleness.py already answers the question with a clock, but only the
    machine face could read it -- the two sheets a person holds never printed a word. The
    face's own `generated` is printed beside the verdict, because a page quoting a stale
    copy of that face would read as a statement about right now (r1781). A missing or
    unregistered pair says so: "not checked" may never read as "fine" (r98).
    """
    facts = FIS.reader_line(derived, BASE)
    state = facts.get("state")
    gen = facts.get("generated") or "读不到"
    L = ["## 输入顺序（这一页写于它的输入之后吗）"]
    if state == FIS.MISSING_RUN:
        L += ["- **少跑一趟**：%s" % (facts.get("sentence") or ""),
              "- 检查面生成于 %s，本页写于 %s——照此单下手前先把点名的面重跑一趟。"
              % (gen, page_stamp or "未知")]
    elif state == "FRESH":
        L += ["- %s 写于其输入之后（检查面生成于 %s，本页写于 %s）。"
              % (derived, gen, page_stamp or "未知")]
    elif state == "NOT_COMPARED":
        L += ["- 本票这一面没有登记在输入顺序检查里（检查面生成于 %s）——没查过不等于对得上。"
              % gen]
    elif state == "FACE_UNREADABLE":
        L += ["- 输入顺序检查面读不出来（本页写于 %s）——读不到不等于对得上。" % (page_stamp or "未知")]
    else:  # FACE_MISSING
        L += ["- 输入顺序检查面缺失（Tools/face_input_staleness.py 本轮未跑）——读不到不等于对得上。"]
    L.append("")
    return L


def card(ticket, mk, sched, asof, beta, extra):
    L = ["# ETF 复合书 · 可执行订单单（%s）" % asof, "",
         "当前活：β 目标 %.2f 的单本 R%d N%d + GC001 现金腿，每 %d 个交易日重算一次 k。"
         % (beta, REBAL, N_HOLD, REBAL),
         "最近实物：%s（本文件同日生成）。"
         % os.path.relpath(os.path.join(OUT_DIR, "TICKET-%s.json" % asof), BASE).replace("\\", "/"),
         "下个里程碑：下一决策日落单后前向账本追加一行（窗 ≤48h，随面板推进）。", ""]
    feed = extra.get("feed")
    if feed:
        lag = feed.get("lag_days")
        L += ["## 数据新鲜度（本单定价用的是哪一天的 bar）",
              "- 官方交易日历期望最新 bar：%s" % (feed.get("expected_bar") or "未知（无日历）"),
              "- 本单定价 bar：%s" % (feed.get("ticket_bar") or "未知"),
              "- 判定：**%s**｜落后 %s 个交易日" % (feed.get("status", "unknown"),
                                                  "?" if lag is None else lag),
              "- %s" % feed.get("detail", ""), ""]
        if feed.get("status") in ("stale_feed", "feed_broken"):
            L += ["> ⚠ 提醒：本单的定价 bar 落后市场 %s 个交易日 —— 这是数据面的滞后，"
                  "不是书换了判断。照此单下手前必须知道这一点。" % ("?" if lag is None else lag), ""]
    # r1595: two bars, two questions -- say so before the reader compares them.
    L += bar_scope_note(feed, extra.get("swap_freshness"))
    # r1532: the card quotes the same ten faces as the ticket, so it carries the same
    # sentence about which bar each of them is on.
    L += SFI.ticket_lines(extra.get("swap_freshness"))
    # r1890: the reader's page carries the missed-run verdict, not only the machine face.
    L += input_order_md(extra.get("generated"))
    L += restatement_md(extra.get("restatements"))
    if extra.get("withdrawals"):
        # r1596: this block sits right under the FORWARD ledger's notice but it is the
        # ORDER ledger's record (out_dir/withdrawals.json). Two books, one phrase: name it.
        L += ["", "> 订单账本撤回（不是上面那本前向账本）：%s" % extra["withdrawals"]]
    L += reinstatement_md(extra.get("reinstatements"))
    L += reinstated_history_md(extra.get("reinstated_history"))
    if ticket:
        L += ["## 今日目标（NAV ¥%s）" % format(int(ticket["nav"]), ","),
              "k=%.2f（书内 %.0f%%、现金 %.0f%%）｜ 现金腿=%s ｜ 现金 ¥%s"
              % (ticket["beta_k"], ticket["book_weight"] * 100,
                 ticket["cash_weight"] * 100, ticket["cash_leg"],
                 format(int(ticket["cash_amount"]), ",")),
              "", "| 代码 | 权重 | 类别 | 参考价 | 手数 | 股数 | 金额 |", "|---|---|---|---|---|---|---|"]
        for r in ticket["order"]:
            L.append("| %s | %.1f%% | %s | %s | %s | %s | %s |"
                     % (r["symbol"], r["weight"] * 100, r.get("class") or "?",
                        ("%.3f" % r["price"]) if r["price"] else "-",
                        r["lots"] if r["lots"] is not None else "-",
                        r["shares"] if r["shares"] is not None else "-",
                        format(int(r["amount"]), ",") if r["amount"] else "-"))
        L += ["", "整手取整后欠投 %.2f%% NAV（留在现金腿，不重分配）。" % ticket["underspend_pct"]]
        # r1296: this sheet sizes 43% of the book and never said under which admission the
        # size is legitimate — the operator had to open a different page to learn whether the
        # capital was cleared at all. Same reader as the card sheet, no second implementation.
        _adm_face = admission_read(asof)
        L += admission_md(_adm_face, asof)
        # r1318: and the same capacity question answered on the ranking THIS sheet holds.
        # r1790: the admission block above already prints the cost of widening whenever K1
        # fails, and this block used to print the same sentence again two paragraphs later --
        # one measurement read as two independent pieces of evidence (r1639's class). The
        # second copy is dropped when the first one is on the page and nothing needs widening.
        _adm_priced_widen = bool(
            (((_adm_face or {}).get("decision_checks") or {}).get("K1_capacity_1pct_adv")
             is False)
            or (((_adm_face or {}).get("checks") or {}).get("K1_capacity_1pct_adv") is False))
        L += width_capacity_md(extra.get("width_capacity"),
                               cost_already_shown=_adm_priced_widen)
        L += permission_md(extra.get("permission"), cash=extra.get("cash_money"))
        L += band_md(extra.get("size_band"))
        # r1516: the sheet printed a TARGET and, elsewhere, a CURRENT book. The trades
        # between them were never written down -- this is that subtraction, name by name.
        L += EXD.md_lines(extra.get("exec_delta"))
        # r2770: the section above says WHAT to trade; until now nothing on the sheet said
        # over how many days. r2769 measured it on the 1% ADV line and the answer sat in a
        # card nobody placing this order would open.
        L += split_fill_md(ticket, asof)
        L += swap_trigger_md(extra.get("swap_trigger"))
        L += swap_stack_md(extra.get("swap_stack"))
        # r1522: every face above prices the swap on the way IN. This one prices the way out,
        # on the notional that actually traded -- four sides of cost, not two.
        L += SWT.md_lines(extra.get("swap_toll"))
        # r1529: the two tolls above and below are not the same quantity. This section names
        # the scope of each one, so 0.16 is not read as what the swap cost and 0.32 is not
        # read as the threshold for acting again.
        L += TLS.md_lines(extra.get("toll_scope"))
        # r1523: r1522 priced the way out on the same close as the way in. This one replaces
        # that assumption with the pair's own forward price path -- does the gap ever hand the
        # travelled pp back inside one grid, after four sides are paid.
        L += SWC.md_lines(extra.get("swap_convergence"))
        # r1524: every section above prints a CNY gain (r1467) and a measured path (r1523) as if
        # they were two independent results. They are one gap read twice: the size of the
        # discount, and whether that discount is ever collected. This prints them on one line
        # and refuses to add them.
        L += SWE.md_lines(extra.get("swap_effect"))
        # r1525: r1524 left the discount written in money. It is a size -- so it goes to the
        # ledger's own caliber (lots of 100 shares + the residue a lot cannot hold), with the
        # re-mark deferred to the next bar and the realised booking refused.
        L += SWU.md_lines(extra.get("swap_units"))
        # r1536: the swap section above printed its own answer to "when is the next decision
        # bar", counted from whatever bar the sheet sat on. This is the clock -- and it reads
        # every other answer on the sheet, so a disagreement is printed, not averaged.
        L += NDC.md_lines(extra.get("next_decision"))
        # r1526: every section above prices ONE exchange. None of them prices the holding that
        # follows it, and three faces say so in the same sentence ("tracking difference is not
        # priced here"). This one prices the carry: drift per year with an honest error band,
        # the power floor that says the question is unanswerable at fee scale, and the fund
        # concentration the merge created while the basket count stayed the same.
        L += SWK.md_lines(extra.get("swap_track"))
        L += executed_base_md(extra.get("base"))
        L += premium_read_md(extra.get("premium"))
        # r1775: the roads the premium leg can take, priced against this book's own hold.
        L += PRD.md_lines(extra.get("premium_roads"))
        L += positions_md(extra.get("positions"))
        cm = extra.get("cash_money")
        if cm:
            L += ["", "## 现金那一半今天赚多少钱（r1245）"]
            if cm.get("verdict") == "CANNOT_PRICE":
                L += ["- %s" % (cm.get("sentence") or "现金腿收益不可读。")]
            else:
                # r1718: the sentence already ends in a full stop; appending another one printed
                # "该怎么算就怎么算。。" on the published sheet.
                L += ["- %s" % (cm["sentence"].rstrip("。") + "。")]
                L += cash_read_md(cm, ticket["cash_weight"])
                L += [
                      "- 出处：%s（同一块面板，%d 个报价的尾窗；判定 **%s**）。"
                      % ("data/repo_daily/GC001.csv", cm["spot"]["quotes"], cm["verdict"])]
                L += cash_book_rate_md(cm)
                L += cash_forward_md(extra.get("cash_forward"))
        L += entry_gate_md(extra.get("entry_gate"),
                           seats=(extra.get("seats")
                                  if extra.get("seats") is not None
                                  else ticket.get("n_hold")),
                           nav_cny=ticket.get("nav"),
                           book_weight=ticket.get("book_weight"),
                           capacity=(extra["capacity"] if "capacity" in extra
                                     else _year_gate_face()))
        rp = extra.get("reprice")
        if rp and rp.get("status") == "ok":
            L += ["", "## 参考价用的是哪一天（这会改变手数）",
                  "- 权重来自决策 bar **%s**（网格日之间不重排），价格来自定价 bar **%s**"
                  % (rp["decision_bar"], rp["priced_bar"]),
                  "- 判定：**%s**｜%s" % (rp["verdict"], rp["sentence"]), ""]
            if rp["verdict"] == "REPRICED_TO_THE_BAR_YOU_PAY":
                L += ["| 代码 | 决策 bar 收 | 定价 bar 收 | 漂移 | 手数(旧→新) | 金额(旧→新) |",
                      "|---|---|---|---|---|---|"]
                for r in rp["names"]:
                    if r.get("drift_pct") is None:
                        L.append("| %s | %s | - | 无定价 bar 报价 | %s | %s |"
                                 % (r["symbol"], r.get("decision_price") or "-",
                                    r.get("lots_at_priced") if r.get("lots_at_priced") is not None else "-",
                                    r.get("amount_at_priced") if r.get("amount_at_priced") else "-"))
                        continue
                    L.append("| %s | %.3f | %.3f | %+.2f%% | %s→%s | %s→%s |"
                             % (r["symbol"], r["decision_price"], r["priced_price"],
                                r["drift_pct"],
                                r["lots_at_decision"], r["lots_at_priced"],
                                format(int(r["amount_at_decision"]), ","),
                                format(int(r["amount_at_priced"]), ",")))
                L += ["", "读法：手数是按「今天要付的价」算的；旧口径把 %s 的收盘当成今天的参考价，"
                      "所以那一版的手数/欠投是按十几天前的一张价目表算出来的。" % rp["decision_bar"]]
        elif rp:
            L += ["", "## 参考价用的是哪一天",
                  "- 两套价格基准里有一套没能建起来，本单**不能**说明自决策 bar 以来价格变了多少。"]
    else:
        L += ["## 今日目标", "当日无有效信号（可选池不足），不下单。"]
    if sched:
        ks = [k for _, k, _ in sched]
        L += ["", "## k 历程", "决策 %d 次｜均值 %.2f｜区间 %.2f~%.2f｜触顶(≥0.999)占比 %.0f%%"
              % (len(ks), float(np.mean(ks)), min(ks), max(ks),
                 100.0 * sum(1 for k in ks if k >= 0.999) / len(ks))]
    if mk and mk.get("book"):
        L += ["", "## 同期对照（%s 起）" % extra.get("inception"),
              "| 账簿 | 年化 | 夏普 | 最大回撤 |", "|---|---|---|---|"]
        for name, zh in (("book", "本账（β 目标 + GC001）"), ("same_beta_benchmark", "同 β 指数+现金")):
            b = mk.get(name)
            if b:
                L.append("| %s | %.1f%% | %.2f | %.1f%% |" % (zh, b["cagr"] * 100, b["sharpe"],
                                                             b["maxdd"] * 100))
        if "excess_pp" in mk:
            L += ["", "超额 %+.2fpp/年（同 β 基准对照，成本双层已计）。" % mk["excess_pp"]]
    cs = extra.get("carry")
    if cs:
        L += ["", "## 这条年化里有多少是现金利息",
              "同一本书换三种现金利率重算（β %.2f 档）：按全窗真实 repo 利率年化 **%.2f%%** → "
              "按今天利率持平年化 **%.2f%%** → 现金零收益年化 **%.2f%%**。"
              % (cs["beta"], cs["observed_pct"], cs["flat_today_pct"], cs["zero_pct"]),
              "- 现金利息贡献 **%.2fpp = 年化的 %.1f%%**；现金占比 %.0f%%，利率每降 100bp "
              "年化约少 %.2fpp。"
              % (cs["carry_pp"], cs["carry_share_pct"], (cs["cash_share"] or 0.0) * 100,
                 cs["pp_per_100bp"] or 0.0),
              "- 读法：把现金腿按零利率计这本书仍有 %.2f%% —— 选股机器本身不是靠停车费活着；"
              "但今天报价里的 %.1f%% 确实是 repo 利息，利率掉到今天的 %.2f%%（%s 报价）"
              "就是少赚 %.2fpp，不是这个月选错了票。"
              % (cs["zero_pct"], cs["carry_share_pct"], cs["rate_today_pct"] or 0.0,
                 cs["rate_today_date"] or "未知", cs["flat_rate_cost_pp"])]
        # r1756: the 0-cash number in this section is the same number the ticket's headline
        # quotes (11.55%), while the two "with cash" numbers differ (12.59% / 12.13%). Say so,
        # price the slice of the gap these faces can price, and refuse the rest.
        L += cash_zero_baseline_md(cs)
        if cs["evidence_cutoff"] and asof and cs["evidence_cutoff"] != asof:
            L += ["- ⚠ 拆解定价 bar %s 落后本单 %s：这是拆解面没跟上，不是利率变了，"
                  "按旧 bar 的数字只当量级读。" % (cs["evidence_cutoff"], asof)]
        L += ["- 出处：%s（cutoff %s；版本 %s；探索件，无预注册、无判决、不入账本）。"
              % (cs["artifact"], cs["evidence_cutoff"] or "未知",
                 ("sha256:" + cs["artifact_sha16"]) if cs.get("artifact_sha16")
                 else "未记（旧件）")]
    else:
        L += ["", "## 这条年化里有多少是现金利息",
              "- 拆解面在盘上没有可用读数（results/etf_book_return_regime.json 缺失或"
              "缺本 β 档）：上面那个年化含现金利息，具体多少本单不报 —— "
              "这正是 r1367 要修的那个空白。"]
    db = drawdown_band()
    if db:
        L += ["", "## 最大回撤：本单上面那个数是中位数，不是尾部（r1348）",
              "本账簿只有一个历史。对同一条收益路径做块自助（块长 %s 根 bar，块长本身是自由参数），"
              "%s 百分位最大回撤落在 **%.1f%% ~ %.1f%%**，中位落在 %.1f%% ~ %.1f%%，"
              "跌破 -20%% 的重采样占比 %.1f%% ~ %.1f%%。"
              % ("/".join(str(b) for b in db["block_set"]), "5",
                 db["maxdd_p5"]["min"] * 100, db["maxdd_p5"]["max"] * 100,
                 db["maxdd_p50"]["min"] * 100, db["maxdd_p50"]["max"] * 100,
                 db["dd_break"]["min"] * 100, db["dd_break"]["max"] * 100),
              "- 口径：band 定价于 %s bar（%s）。按 p5 一档定仓位，不按中位一档。"
              % (db["evidence_cutoff"] or "未知", db["artifact"])]
    else:
        L += ["", "## 最大回撤的尾部", "- 无自助带在盘：上面只有单路径回撤，尾部未发布。"]
    ag = extra.get("agreement")
    if ag:
        L += ["", "## 两张生产面是不是同一天",
              "- 决策 bar：卡片 %s ｜ 本单 %s ｜ 一致=%s"
              % (ag["card_decided_at"], ag["ticket_book_decided_at"], ag["same_decision_bar"]),
              "- 定价 bar：卡片 %s（%s）｜ 本单 %s（%s）｜ 一致=%s"
              % (ag["card_priced_bar"] or "未知", ag["card_feed_status"] or "未知",
                 ag["ticket_priced_bar"], (feed or {}).get("status", "未知"),
                 ag["same_priced_bar"])]
        if not ag["same_priced_bar"]:
            L += ["- ⚠ 两张面定价不在同一天：卡片是配置口径的对照面、本单是可执行面，"
                  "若两张之间跨过了一个网格决策日，它们描述的是两本不同的书 —— 照单下手前"
                  "只看本单的仓位，卡片的名数与波动目标行不可当今天的仓位用。"]
        pf = extra.get("priced_faces")
        if pf:
            day = "卡片 %s ｜ 本单 %s ｜ CEO 一页纸 %s" % (
                (pf.get("faces") or {}).get("card") or "未知", ag["ticket_priced_bar"],
                (pf.get("faces") or {}).get("page") or "未知")
            if pf.get("verdict") == "SAME_DAY":
                L += ["- **同一天**：%s —— 三张纸的数是同一本书。" % day]
            elif pf.get("verdict") == "DIFFERENT_DAYS":
                L += ["- **不是同一天**：%s —— %s。落后的那一张只能当历史读，不能与今天的仓位"
                      "并排比。" % (day, pf.get("detail") or "无细节")]
            else:
                L += ["- **无法判断**：%s —— %s。缺一天不是「一致」。" % (
                    day, pf.get("detail") or "无细节")]
    wd = extra.get("width")
    if wd:
        d = wd["delta_ticket_minus_card"]
        L += ["", "## 这张单是 %d 名，卡片是 %d 名" % (wd["ticket_names"], wd["card_names"]),
              "两张面不只名数不同，杠杆规则也不同（本单 %s 覆盖 / 卡片 %s 目标），"
              "所以下表的差值是一条对角线，不是「名数的代价」："
              % (wd["ticket_rule"], wd["card_rule"]),
              "| 账簿 | 名数 | 规则 | 年化 | 夏普 | 实现波动 | 最大回撤 |",
              "|---|---|---|---|---|---|---|",
              "| 本单（可执行） | %d | %s | %.1f%% | %.2f | %.1f%% | %.1f%% |"
              % (wd["ticket_names"], wd["ticket_rule"], wd["ticket"]["cagr"] * 100,
                 wd["ticket"]["sharpe"], (wd["ticket"].get("vol") or 0.0) * 100,
                 wd["ticket"]["maxdd"] * 100),
              "| 卡片（对照面） | %d | %s | %.1f%% | %.2f | %.1f%% | %.1f%% |"
              % (wd["card_names"], wd["card_rule"], wd["card"]["cagr"] * 100,
                 wd["card"]["sharpe"], (wd["card"].get("vol") or 0.0) * 100,
                 wd["card"]["maxdd"] * 100),
              "", "本单 − 卡片：年化 %+.2fpp、夏普 %+.3f、波动 %+.2fpp、回撤 %+.2fpp。"
              % (d["cagr_pp"], d["sharpe"], d.get("vol_pp") or 0.0, d["maxdd_pp"])]
        we = wd.get("width_effect") or {}
        if we:
            L += ["", "同一规则下只换名数（这才是名数的代价）："]
            for rule, v in sorted(we.items()):
                L += ["- %s 规则：%d 名 → %d 名 年化 %+.2fpp"
                      % (rule, wd["ticket_names"], wd["card_names"], v["pp"])]
        L += ["", "读法：名数的代价随规则变号（β 覆盖下宽账少担风险 → 少赚；8%% 波动目标下"
              "两宽度实现波动相当 → 名数几乎不花钱）。两张面的夏普差 %+.3f，即风险调整后"
              "基本等价——两者之间选，是选承担多少波动，不是选谁更会选股。"
              % d["sharpe"],
              "出处：%s（cutoff %s）。" % (wd["source"], wd["evidence_cutoff"])]
    ru = extra.get("ruler") or {}
    if ru.get("state") == "inside_disagreement":
        L += ["", "## 两张面之间的差，落在两台引擎自己打架的范围里",
              "把本单和卡片放到同一条尺子上、逐相位配对：中位差 **%+.2fpp**"
              "（%d 个相位，%s 个往上、%s 个往下，区间 %+.2f ~ %+.2f）；"
              "同一档 5→12 名在另一台引擎上是 **%+.2fpp** —— 两台引擎对这一档的分歧 "
              "**%+.2fpp**（方向还相反）。"
              % (float(ru["gap_pp"]), ru["pairs"], ru.get("positive_phases"),
                 (ru["pairs"] - (ru.get("positive_phases") or 0)) if ru.get("pairs") else "?",
                 float(ru.get("min_pp") if ru.get("min_pp") is not None
                       else -abs(float(ru.get("spread_pp") or 0)) / 2),
                 float(ru.get("max_pp") if ru.get("max_pp") is not None
                       else abs(float(ru.get("spread_pp") or 0)) / 2),
                 float(ru.get("capacity_rung_pp") or 0), float(ru["disagreement_pp"])),
              "- 读法：这个差只有引擎分歧的 **%.1f%%**，所以「本单比卡片差多少」这句话"
              "在本窗读不出来——能读出来的是：两张面之间的大部分差来自杠杆规则（β 覆盖 vs "
              "8%% 波动目标），不是名数。挑哪张面照旧看愿意承担多少波动。"
              % (100.0 * (ru.get("share_of_disagreement") or 0.0)),
              _resolution_md(ru),
              "- 出处：%s（cutoff %s，%s 个相位配对）。"
              % (ru["source"], ru["evidence_cutoff"], ru["pairs"])]
    elif ru.get("state") and ru["state"] != "unavailable":
        L += ["", "## 两张面之间的差（尺子没给出干净的读数）",
              "- 尺子状态：**%s** —— %s" % (ru["state"], ru.get("detail") or ""),
              "- 出处：%s（cutoff %s）。" % (ru.get("source"), ru.get("evidence_cutoff"))]
    L += ["", "## 诚实面", "",
          "- 探索件：无预注册、无判决、不入成绩账本。"]
    if not wd:
        L += ["- **名数差未定价**：本单 %d 名而生产卡片跑不同名数，本窗未取到宽度审计"
              "（scripts/etf_book_width_audit.py），差额未知。" % N_HOLD]
    st = extra.get("stale")
    if st:
        L += ["- **面板新鲜度**：最后 bar 全池 %d/%d 只有价；历史决策中 %.1f%% 的选票落在"
              "决策日之前已停更的标的上（最坏滞后 %d 天）——停更标的被 ffill 冻结成零收益持仓，"
              "读数会因此偏乐观。" % (st["symbols_with_value_on_last_bar"], st["symbols_total"],
                                     100.0 * (st.get("stale_share") or 0.0),
                                     st["worst_stale_gap_days"])]
    if ticket and ticket.get("basket_drift"):
        L += ["- **票面不可执行**：%d/%d 只在收盘日无价（停更），本单只能作为研究面参考。"
              % (len(ticket["basket_drift"]), len(ticket["order"]))]
    if extra.get("bets_line"):
        L += ["- **五只名字不是五个赌注**：%s" % extra["bets_line"]]
    if extra.get("conc_line"):
        L += ["- **这笔钱是从哪赚来的**：%s" % extra["conc_line"]]
    pb = extra.get("price_basis") or {}
    if pb.get("sentence"):
        L += ["- **价格面板**：%s" % pb["sentence"]]
    pdg = pb.get("panel_digest") or {}
    if pdg.get("digest"):
        L += ["- **面板指纹**：`%s`（%d 个交易日 × %d 只票，%s→%s，覆盖 %s）——卡片和账本印同一个"
              "指纹才叫同一本书；指纹不同不是算错，是两张纸在给不同的世界定价。"
              % (pdg["digest"], pdg["dates"], pdg["columns"], pdg["first"], pdg["last"],
                 "/".join(pdg.get("blocks") or []))]
    fcs = extra.get("family_coherence") or {}
    if fcs.get("verdict") == "ONE_WORLD":
        L += ["- **名数的来历**：%d 个宽度臂的判词全部算在同一张面板 `%s`（截至 %s）——本单这个名数是"
              "比出来的宽度，不是拍出来的配置。"
              % (fcs.get("arms") or 0, ((fcs.get("panels") or [""])[0] or "?"),
                 fcs.get("evidence_cutoff"))]
    elif fcs.get("verdict"):
        L += ["- **名数没被证过**：宽度臂家族已收回自己的判词（%s，%s），所以本单这个名数只是配置，"
              "不是测出来的最优。" % (fcs["verdict"], fcs.get("detail") or "无细节")]
    else:
        L += ["- **名数没被证过**：读不到宽度臂家族的面（%s）——这是「没验」，不是「没问题」。"
              % (fcs.get("detail") or "家族面缺席")]
    L += ["- 票池=现存 ETF，存在幸存者偏差；票面仅按收盘价折算，未计冲击成本与涨跌停。",
          cash_ladder_caveat()["line"],
          "- k 每 %d 个交易日才重算，段内实际 β 仍会漂移。" % REBAL]
    return "\n".join(L) + "\n"


def staleness_stats(score, close, rebal=REBAL, n_hold=N_HOLD, start="2020-01-01"):
    """How much of the book is picked on stale prices?

    This panel is refreshed only for a core handful of instruments; the rest were frozen
    at a one-off batch pull (see DIGEST-20261021-e35). The engine ffill's prices, so a
    frozen symbol silently becomes a zero-return holding. Any book number is suspect
    until the share of stale picks is known.
    """
    dates = [d for d in close.index if d >= pd.Timestamp(start)]
    decs = dates[::rebal]
    picked = stale = impossible = 0
    worst_gap = 0
    last_valid = close.apply(lambda s: s.dropna().index[-1] if s.notna().any() else s.index[0])
    for d in decs:
        s = score.loc[d].dropna() if d in score.index else pd.Series(dtype=float)
        if len(s) < n_hold:
            impossible += 1
            continue
        bar = close.loc[d]
        for p in s.nlargest(n_hold).index:
            picked += 1
            px = bar.get(p, np.nan)
            if not np.isfinite(px):
                stale += 1
                lv = last_valid.get(p)
                worst_gap = max(worst_gap, int((d - lv).days) if lv is not None else 9999)
    live_last = int(close.iloc[-1].notna().sum())
    return {"decisions": len(decs), "picks": picked,
            "stale_picks": stale,
            "stale_share": round(stale / picked, 4) if picked else None,
            "worst_stale_gap_days": worst_gap,
            "symbols_with_value_on_last_bar": live_last,
            "symbols_total": int(close.shape[1]),
            "decisions_with_too_few_picks": impossible}


def price_basis(close, cols, repaired=None):
    """Which prices this sheet's numbers are computed on, and how many prints that costs.

    One arithmetic, one sentence: `etf_equity_alpha.flip_census` counts the raw panel and
    `etf_equity_alpha.price_basis_line` writes the line, so this sheet and the production
    card cannot drift into quoting two different definitions of "clean" (E289).

    Since r1177 this sheet repairs (`REPAIR_PANEL`), matching the card and the forward
    ledger. Before that it was the only live face ranking on raw prices: a share-count flip
    that reads as a -90% day could enter a pick here and nowhere else, and the ticket's
    CAGR was then compared against a card priced on the other panel.
    """
    try:
        import etf_equity_alpha as A
    except Exception:
        return {"panel": "unknown", "flip_thr": None, "flip_prints": None,
                "sentence": ("本单的数字算在哪张价格面板上读不到（etf_equity_alpha 不可用），"
                             "所以这里不替它下结论。")}
    cen = A.flip_census(close, cols)
    line = A.price_basis_line(bool(REPAIR_PANEL if repaired is None else repaired),
                              cen["prints"], cen["thr"], cen["symbols"],
                              PRICE_BASIS_ARTIFACT, columns=cen["columns"])
    line["columns"] = cen["columns"]
    return line


def family_coherence():
    """Whether the width family that licenses this sheet's name count was one measurement.

    One implementation: `etf_book_production.family_coherence()` owns the rule and this
    sheet only quotes it (E289). The card has carried the verdict since r1183, but the
    executable sheet -- the face an operator actually holds -- printed a width and its
    CAGR without ever saying whether the arms behind that width priced one panel. A
    missing or unreadable face reads "unproven here", never a pass.
    """
    try:
        import sys as _sys
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _sys.path:
            _sys.path.insert(0, _d)
        import etf_book_production as _P
        return _P.family_coherence()
    except Exception as e:
        return {"artifact": "results/etf_book_phase_atlas_arms.json", "verdict": None,
                "detail": "arm family face unreadable (%r)" % (e,), "panels": [],
                "arms": 0, "evidence_cutoff": None, "priced_same_panel": None}


def priced_face_check(card_bar, ticket_bar):
    """Which day each of the three papers a reader holds was priced on (r1186).

    One implementation: `etf_book_production.priced_faces()` owns the rule; this sheet only
    supplies its own bar and quotes the three-state answer. Until r1186 the sheet published
    the bare boolean `same_priced_bar`, which tells a reader "different" without saying
    WHICH paper is the stale one -- a claim nobody can re-derive. The page's day is read
    from the page's own artifact, so on a chain day where the page has not caught up yet
    this sheet will name it instead of agreeing with itself.
    """
    try:
        import sys as _sys
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _sys.path:
            _sys.path.insert(0, _d)
        import etf_book_production as _P
        return _P.priced_faces(card_bar=card_bar, ticket_bar=ticket_bar)
    except Exception as e:
        return {"faces": {"card": card_bar, "ticket": ticket_bar, "page": None},
                "verdict": "UNKNOWN", "detail": "reader failed (%s)" % str(e)[:120],
                "missing": ["page"], "same_day": None}


def run(beta=DEFAULT_BETA, nav=DEFAULT_NAV, inception=DEFAULT_INCEPTION, fresh_gate=False):
    global OUT_DIR
    if fresh_gate:
        OUT_DIR = os.path.join(PATHS.results_dir, "etf_book_order_fresh")
    close, openp, amt, feats = F.build_panel()
    classes = pd.Series(classify(list(close.columns)))
    cols = [c for c in close.columns if classes[c] in V.KEEP]
    # census on the panel as the source prints it: after the repair the count is zero by
    # construction, and a disclosure that always reads "no flips" discloses nothing.
    basis = price_basis(close, cols)
    if REPAIR_PANEL:
        close, openp, _n_flip = AE.repair_flips(close, openp)
        print("price basis: repaired %d flip prints on %s symbols before any measurement"
              % (basis["flip_prints"], basis["symbols_with_a_flip"]), flush=True)
    # r1178: the world this sheet priced, not just the rule it applied. The card and the
    # ledger print the same digest when -- and only when -- all three priced one panel.
    basis["panel_digest"] = AE.panel_digest(close, openp, amt)
    score = F.build_score(close[cols], amt[cols], feats)
    stale = staleness_stats(score, close[cols])
    print("staleness: %d/%d picks (%.1f%%) priced before the decision bar | panel live on "
          "last bar %d/%d symbols | worst gap %dd"
          % (stale["stale_picks"], stale["picks"], 100.0 * (stale["stale_share"] or 0.0),
             stale["symbols_with_value_on_last_bar"], stale["symbols_total"],
             stale["worst_stale_gap_days"]), flush=True)
    # a second, independent staleness face: the one above is between symbols inside the
    # panel, this one is between the panel and the official calendar (r1287).
    feed = live_feed_status(close.index[-1])
    print("feed: %s | ticket bar %s vs official %s | lag %s day(s)"
          % (feed["status"], feed["ticket_bar"], feed["expected_bar"],
             "-" if feed["lag_days"] is None else feed["lag_days"]), flush=True)
    if fresh_gate:
        # only instruments that actually printed a close on the decision bar are eligible
        score = score.where(close[cols].notna())
        print("fresh gate ON: decisions restricted to symbols with a live bar", flush=True)
    mkt_col = next((c for c in BT.MKT if c in close.columns), None)
    if mkt_col is None:
        print("FATAL: no 510300 column on the panel")
        return 2
    mkt = close[mkt_col]

    ser, turnover, gapfill = F.run_next_open(close[cols], openp[cols], amt[cols], feats,
                                             REBAL, n_hold=N_HOLD, cost=F.COST, score=score)
    idx = ser.index.intersection(mkt.index)
    rp, rm = BT.rets(ser.reindex(idx)), BT.rets(mkt.reindex(idx))

    sched = k_schedule(rp, rm, beta)
    k_ser = in_force(sched, idx)
    rates = BW.load_repo_rates()
    cash_rf, cash_missing = BW.repo_daily_cash(idx, rates)
    cash_rf = cash_rf.reindex(idx).fillna(0.0)

    strat, bench, kk = BT.apply_overlay(rp, rm, sched, 0.0, COST_BP, rf=cash_rf)
    if strat is None:
        print("FATAL: overlay produced no live window (not enough history for beta)")
        return 2

    start = pd.Timestamp(inception)
    slip = strat[strat.index >= start]
    blip = bench[bench.index >= start]
    # the overlay only lives where a beta estimate existed, so the forward ledger must
    # start there too -- accruing the warm-up at k=1 would drift off the engine NAV.
    live_k = k_ser.dropna()
    if len(live_k):
        slip = slip[slip.index >= live_k.index[0]]
        blip = blip[blip.index >= live_k.index[0]]

    state = _load_state(inception, beta)
    state["beta_target"] = float(beta)
    # r1483: the account may not stand on a bar the panel stopped carrying (see
    # withdraw_unsupported_bars) -- a stale state bar silently parks the whole chain.
    state, _withdrawn, _wd_info = withdraw_unsupported_bars(state, idx)
    if _withdrawn:
        print("ledger withdrew %d bar(s) the panel no longer carries (%s); rewound to %s"
              % (len(_withdrawn), ", ".join(r["date"] for r in _withdrawn),
                 _wd_info.get("rewound_to")), flush=True)
    dec_dates = {d for d, _, _ in sched}
    rows_in = [d for d in slip.index if state.get("last_bar") is None or
               d > pd.Timestamp(state["last_bar"])]
    merged = []
    if rows_in:
        prev = 1.0 if state.get("last_bar") is None else float(state.get("nav", 1.0))
        last_k = None if state.get("last_k") is None else float(state["last_k"])
        for d in rows_in:
            k_d = float(k_ser.loc[d]) if np.isfinite(k_ser.loc[d]) else (last_k if last_k is not None else 1.0)
            cost = 0.0 if last_k is None else abs(k_d - last_k) * COST_BP / 10000.0
            r = float(rp.loc[d]) * k_d + (1.0 - k_d) * float(cash_rf.loc[d]) - cost
            prev *= (1.0 + r)
            last_k = k_d
            merged.append({"date": str(d.date()), "nav": round(prev, 8), "ret": round(r, 8),
                           "k": round(k_d, 6), "k_cost": round(cost, 8),
                           "rf": round(float(cash_rf.loc[d]), 8),
                           "decision": str(d.date()) if d in dec_dates else ""})
        state.update({"nav": prev, "last_k": last_k, "last_bar": str(rows_in[-1].date()),
                      "rows": int(state.get("rows", 0)) + len(merged)})
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, "ledger.jsonl"), "a", encoding="utf-8") as f:
            for r in merged:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # r1489: a bar that came back after being withdrawn must be the panel's arithmetic, not
    # the copy that was cut. Recomputed here, after the accrual, so the check sees the very
    # rows this run wrote (and catches a row restored by anything else, too).
    _ri = reinstatement_check(rp, cash_rf, k_ser)
    if _ri:
        print("reinstatement: %d withdrawn bar(s) back in the ledger | rewritten=%s | "
              "identical to a fresh re-derivation=%s"
              % (_ri["n_reinstated"], _ri["rewritten"] or "none",
                 _ri["verbatim_identical"] or "none"), flush=True)
        if _ri["rewritten"]:
            tail = _read_jsonl(os.path.join(OUT_DIR, "ledger.jsonl"))
            if tail:
                state.update({"nav": float(tail[-1]["nav"]),
                              "last_k": float(tail[-1]["k"]),
                              "last_bar": str(tail[-1]["date"]), "rows": len(tail)})

    # cross-check: the incremental ledger must reproduce the engine NAV at the same date.
    # The ledger's base 1.0 sits the bar *before* the first accrued bar, while the engine
    # slice's first point already carries that bar's return -- strip it before comparing.
    drift = None
    if len(rows_in) and len(slip) > 1:
        f0 = slip.index[0]
        r0 = (float(k_ser.loc[f0]) * float(rp.loc[f0])
              + (1.0 - float(k_ser.loc[f0])) * float(cash_rf.loc[f0]))
        my_norm = float(state["nav"]) / (1.0 + r0)
        eng = float(slip.loc[rows_in[-1]]) / float(slip.iloc[0])
        drift = round(my_norm - eng, 10)

    asof = str(slip.index[-1].date())
    # ---- rank on the engine's last DECISION bar, never on the panel's last bar.
    # `run_next_open` re-decides only every REBAL bars, so ranking `slip.index[-1]` hands an
    # operator a ticket for a book the engine does not hold. At cutoff 2026-10-23 this
    # ticket listed the 10-23 top-5 while the book in force (and the production card, and
    # the forward ledger) had been decided 2026-10-14 -- disjoint sets, so following the
    # ticket would have traded five names the book never owned.
    grid_dates = [d for d in close.index if d >= pd.Timestamp("2020-01-01")]
    dec_bar = grid_dates[(len(grid_dates) - 1) // REBAL * REBAL] if grid_dates else None
    k_engine = state.get("last_k")
    if k_engine is None:
        k_engine = 1.0
    # r1471: the size this sheet orders comes from the executed account, not from the
    # engine's own ledger. Falls back to the rule's k only when the account is absent,
    # unreadable or from another bar -- and says so on the page (never a silent fallback).
    # r1476: an account row written BY THIS BAR's own sheet is an outcome, not an input.
    base = executed_base(asof)
    # r1497: the floor is a memory, not a single regenerated file -- permission receipt
    # first, then the append-only ledger, and never a silent uncapped sheet.
    _sf = sheet_floor(decision_date=asof)
    _sz = sizing_level(base, asof, k_engine, floor=_sf.get("floor"))
    base["sizing"] = _sz
    k_now = float(_sz["k"])
    print("base: %s | account k=%s vs rule k=%.6f -> ordering k=%.6f (%s)"
          % (base.get("status"),
             "n/a" if base.get("k_executed") is None else "%.6f" % base["k_executed"],
             float(k_engine), float(k_now), _sz["source"]), flush=True)
    if _sf.get("floor") is None:
        print("WARNING: 盘上没有可用的 floor -- 本单未受额度约束（%s）"
              % (_sf.get("note") or "?"), flush=True)
    elif _sf.get("source") != "permission_receipt":
        print("floor: %s -> %.6f（%s）"
              % (_sf.get("source"), float(_sf["floor"]), _sf.get("note")), flush=True)
    cls_map = dict(zip(close.columns, classes))
    # r1229: the weights come from the decision bar (above), the PRICES come from the bar
    # this sheet says it is priced on. Both arms are kept so the difference is measured
    # instead of asserted -- `legacy` is what this sheet printed before the fix.
    ticket = build_ticket(score.loc[dec_bar], close.loc[asof],
                          k_now, nav, classes=cls_map,
                          k_rule=k_engine) if dec_bar is not None else None
    legacy = build_ticket(score.loc[dec_bar], close.loc[dec_bar],
                          k_now, nav, classes=cls_map,
                          k_rule=k_engine) if dec_bar is not None else None
    if ticket is None:
        print("FATAL: no decision bar on the grid -- panel too short")
        return 2
    # r1241: a bar the panel barely covers is not a bar. On 2026-11-02 the shared panel
    # carried 5 closes out of 1613 (the five-member leg advanced, the wide panel's owner
    # had been silent for ~57h), so this ticket priced --  nothing -- and published
    # "book 0 / cash 1,000,000" with every order row unpriced while its weights still
    # summed to k. Publishing that is worse than publishing nothing: the desk would read
    # a fully-cashed book. Refuse the sheet, say why, and keep the last priced one.
    _unpriced = [r["symbol"] for r in ticket["order"] if r.get("price") is None]
    _cov = int(close.loc[asof].notna().sum())
    if _cov and len(_unpriced) == len(ticket["order"]):
        print("FATAL: bar %s covers only %d of %d names on the panel -- every pick is "
              "unpriced, so this sheet would read 'book 0 / all cash'. Refusing to write."
              % (asof, _cov, len(close.columns)))
        return 2
    rp_block = reprice_block(legacy, ticket, dec_bar, asof)
    print("reprice: %s -- %s" % (rp_block.get("verdict"), rp_block.get("sentence")), flush=True)
    ticket_picks = [r["symbol"] for r in ticket["order"]]
    cb = card_book()
    agreement = None
    if cb:
        agreement = {"card_decided_at": cb["decided_at"],
                     "ticket_book_decided_at": str(dec_bar.date()),
                     "same_decision_bar": cb["decided_at"] == str(dec_bar.date()),
                     "ticket_is_prefix_of_card": cb["symbols"][:len(ticket_picks)] == ticket_picks,
                     "card_names": len(cb["symbols"]),
                     # the priced bar is the second half of the agreement: two faces can
                     # share a decision bar and still be built off different panel endings,
                     # and a card refreshed before a grid decision keeps describing the
                     # PREVIOUS book (r1290: the card sat at 2026-10-23/stale_feed while
                     # this ticket was already 2026-10-26/current, both calling themselves
                     # the production book, neither saying a word about the other).
                     "card_priced_bar": cb.get("priced_bar"),
                     "ticket_priced_bar": asof,
                     "same_priced_bar": bool(cb.get("priced_bar")) and cb.get("priced_bar") == asof,
                     "card_feed_status": cb.get("feed_status")}
        print("card agreement: same decision bar=%s | ticket is %d-name prefix of the card's "
              "%d-name book=%s | same priced bar=%s (card %s vs ticket %s)"
              % (agreement["same_decision_bar"], len(ticket_picks),
                 agreement["card_names"], agreement["ticket_is_prefix_of_card"],
                 agreement["same_priced_bar"], cb.get("priced_bar"), asof), flush=True)
    mk = metrics(slip, blip)
    wd = width_disclosure()
    ruler = live_width_ruler(asof=asof, card_n=(wd or {}).get("card_names"))
    # r1184: a width without its license is a config, not a measurement. Quote the family
    # verdict here too (same reader as the card), so the sheet an operator holds says
    # whether the arm family that picked this name count priced one panel.
    fam = family_coherence()
    _priced_faces = priced_face_check((agreement or {}).get("card_priced_bar"), asof)
    carry = carry_split(beta)
    # r1172: five tickers are not five bets. The face that measures how many independent
    # directions the sleeve spans is quoted HERE, verbatim, so the operator reading this
    # order sees the concentration next to the weights instead of counting tickers (r1108
    # 有产无读). Absent or unreadable -> the ticket says so, never a silent pass.
    bets = read_bets_face()
    if bets.get("status") == "ok" and bets.get("sentence"):
        bets_line = bets["sentence"]
        if bets.get("evidence_cutoff") and bets["evidence_cutoff"] != asof:
            bets_line += " (measured on the %s bar)" % bets["evidence_cutoff"]
    else:
        bets_line = ("how many independent bets the sleeve holds is unpublished (%s); "
                     "run scripts/etf_book_bets_face.py run" % (bets.get("status") or "absent"))
    # r1190 / E298: five names are not five sources of RETURN either. The concentration face
    # splits the book's own P&L by symbol and re-prices it without the top names and without
    # their whole sleeve; quoting it here puts "whose CAGR is this" beside the weights instead
    # of one document away (r1108 有产无读). Unreadable -> the ticket says so, never a pass.
    conc = read_concentration()
    if conc.get("status") == "ok" and conc.get("sentence"):
        conc_line = conc["sentence"]
        if conc.get("evidence_cutoff") and conc["evidence_cutoff"] != asof:
            conc_line += " (measured on the %s bar)" % conc["evidence_cutoff"]
    else:
        conc_line = ("where this book's return actually comes from is unpublished (%s); "
                     "run scripts/etf_book_concentration.py run" % (conc.get("status") or "absent"))
    # r1515: the per-name cut the floor made is computed on THIS sheet's own ticket object
    # (never re-derived here) and printed in the permission section, so the operator can see
    # which name lost how many lots and what one lot back costs in k.
    _kg = k_gap_block({"ticket": ticket, "k_now": ticket.get("beta_k"),
                       "k_rule": ticket.get("beta_k_rule"), "as_of": asof,
                       "base": base, "sizing_floor": _sf},
                      ticket_file="TICKET-%s.json" % asof)
    _perm = permission_block(ticket, _permission_receipt(), _json_face(RULERS_FACE), _sf,
                             k_gap=_kg)
    _perm["floor_source"] = _sf
    # r1478: the band r1477 pinned is now on the sheet an operator opens -- advisory only.
    _band = band_block(k_now, asof, _json_face(SIZING_PREREG_FACE), _perm,
                       _json_face(RULERS_FACE))
    # r1521: read both books once and hand the same objects to the payload and to the
    # delta -- two reads of a face that moves under the run is how two sections of one
    # page end up describing different books.
    _ss = _json_face(SWAP_STACK_FACE)
    _pos = _json_face(POSITIONS_FACE)
    # r1526: one read of the gap face, shared by the convergence face and the carry face --
    # and the carry face is told which session that anchor belongs to, so it can disclose an
    # anchor that is older than this sheet instead of silently inheriting it.
    _gap = _json_face(SIBLING_GAP_FACE)
    # r1524: the measured way out is computed once here and handed to both the payload and the
    # pairing face below -- the pair must read the same number the sheet prints, not a second
    # derivation of the same gap.
    _swc = SWC.compute({"as_of": asof,
                        "sibling_gap": _gap,
                        "swap_stack": _ss,
                        "swap_trigger": _json_face(SWAP_FACE)})
    # r1525: the pairing face is read once too, so the discount the sheet converts into shares
    # is the same figure the sheet printed one section above.
    _swe = SWE.compute({"as_of": asof, "swap_stack": _ss, "swap_convergence": _swc})
    _cal = CA.load_calendar()
    # r1536: computed once here so the clock compares the very face the sheet prints, not a
    # second derivation of it (and not last chain run's copy of it either).
    _swu = SWU.compute({"as_of": asof, "swap_stack": _ss,
                        "swap_effect": _swe, "positions": _pos,
                        "calendar": _cal,
                        "anchor_bar": ((_read_card() or {}).get("decided_at"))})
    # r1597: the sheet quotes a bar and a k that the ledger settled. Every freshness gate in
    # this repo keys on the business bar, and both faces honestly say 2026-11-12 -- the only
    # thing that tells "priced on this world" from "priced on the previous one" is when each
    # writer ran. One stamp, written to both the ticket and its pointer, so a stale sheet is a
    # machine finding (Tools/face_input_staleness.py) instead of a smoke leg that reads the
    # same bar and calls it a count mismatch.
    _stamp = datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")
    payload = {"evidence_cutoff": asof, "beta_target": float(beta),
               "generated": _stamp,
               "permission": _perm,
               # r1515: the ticket an operator's tools read carries the per-name cut too,
               # not only the markdown section (a face only the paper copy knows is r1108).
               "k_gap": (_kg.get("face") if _kg.get("status") == "ok"
                         else {"status": _kg.get("status"), "detail": _kg.get("detail")}),
               "sizing_floor": _sf,
               "size_band": _band,
               "inception": str(slip.index[0].date()) if len(slip) else inception,
               "rebal": REBAL, "n_hold": N_HOLD, "cost_bp_per_side": COST_BP,
               "fresh_gate": bool(fresh_gate), "staleness": stale,
               "feed_status": feed,
               "k_now": round(float(k_now), 6),
               "k_rule": round(float(k_engine), 6),
               # r1478: the receipt a reader actually opens (this file) must name the book
               # its k came from, same as latest.json. Two faces, one writer: a downstream
               # face reading the ticket may not have to guess, and it may not re-derive.
               "k_rule_capped_by_floor": round(float(_sz["k"]), 6),
               "sizing_source": _sz.get("source"),
               "sizing_reason": _sz.get("reason"),
               "base_bar": _sz.get("account_bar"),
               "as_of": asof,
               "base_k_executed": _sz.get("k_executed"),
               "base": base,
               "book_decided_at": str(dec_bar.date()),
               "card_agreement": agreement,
               "next_decision_bars": _next_decision(close.index, slip.index[-1]),
               "ticket": ticket, "metrics": mk, "reprice": rp_block,
               "book_leg": {"turnover_per_rebal": round(float(turnover), 4),
                            "open_gapfill": int(gapfill)},
               "cash_leg": {"source": "data/repo_daily/GC001.csv",
                            "mean_accrual_ann_pct": round(float(cash_rf.mean() * 252.0) * 100, 3),
                            "accrual_window": accrual_window(idx),
                            "missing_bar_steps": int(cash_missing),
                            "money": cash_money(
                                (ticket or {}).get("cash_amount"), rates, asof,
                                accrual_pct=float(cash_rf.mean() * 252.0) * 100.0,
                                book=idle_cash_book_rate())},
               "ledger": {"bars": int(state.get("rows", 0)), "nav": round(float(state["nav"]), 8),
                          "rows_added": len(merged), "engine_naive_vs_ledger": drift,
                          "withdrawn_now": [r["date"] for r in _withdrawn],
                          "withdrawal_note": withdrawals_line(),
                          "reinstatements": _ri,
                          # r1490: read from the ledger rows, not from this run's
                          # reinstatements.json -- a restatement three runs old must still
                          # be on the sheet an operator opens today.
                          "reinstated_history": reinstated_history()},
               "entry_gate": entry_gate_support(),
               "swap_trigger": _json_face(SWAP_FACE),
               "swap_stack": _ss,
               "positions": _pos,
               # r1516: the executable delta (target minus the executed book) also goes on
               # the machine face, so a downstream tool does not have to re-subtract it.
               # r1521: the swap face goes in with it -- the entry sheet is not the book the
               # account can hold (r1467 rewrites it), so subtracting the entry sheet from a
               # book that already traded the swap ordered the swap to be undone.
               # r1585: the statement this subtracts must be on the sheet's own bar. The
               # snapshot below is whatever `etf_book_positions.json` said when this page
               # was built; when the account's row for `asof` has since settled, that row is
               # the book the operator is holding today and the section says which it used.
               "exec_delta": EXD.compute_for_ticket({"as_of": asof, "ticket": ticket,
                                                     "positions": _pos, "swap_stack": _ss}),
               # r1522: the way out, priced on the executed notional. Same inputs as the two
               # faces above so the sheet cannot quietly disagree with itself about the size.
               "swap_toll": SWT.compute({"as_of": asof, "ticket_bar": asof,
                                         "swap_stack": _ss,
                                         "swap_trigger": _json_face(SWAP_FACE)}),
               # r1529: two sections now print a toll half a page apart (0.16 in r1466, 0.32
               # in r1522) and both call it a round trip. Same inputs as the faces above, so
               # the scope cannot be read off a different price than the toll it scopes.
               "toll_scope": TLS.compute({"as_of": asof,
                                          "swap_toll": SWT.compute(
                                              {"as_of": asof, "ticket_bar": asof,
                                               "swap_stack": _ss,
                                               "swap_trigger": _json_face(SWAP_FACE)}),
                                          "swap_convergence": _swc,
                                          "swap_trigger": _json_face(SWAP_FACE)}),
               # r1523: the toll above assumes prices do not move. This measures the pair's own
               # forward path, so "换回来值不值" is a reading rather than a premise.
               "swap_convergence": _swc,
               # r1524: and the gain that path is the condition of. Two numbers on one line,
               # with no combined figure on purpose -- see etf_book_swap_effect.WHY_NOT_ADDED.
               "swap_effect": SWE.compute({"as_of": asof, "swap_stack": _ss,
                                           "swap_convergence": _swc}),
               # r1525: the same discount in the ledger's own caliber. It reads the r1524 face
               # rather than the gap, so the size cannot drift away from the money it came from.
               "swap_units": _swu,
               # r1536: one question the sheet answered three ways -- when is the next decision
               # bar (2026-11-11 twice, 2026-12-08 once, 19 trading days apart and the last one
               # not on the grid at all). The clock reads the anchor the sheet publishes.
               "next_decision": NDC.assess(days=_cal,
                                           faces=dict(NDC.load_faces(), swap_units=_swu)),
               # r1526: the carry. Everything above prices one exchange; this prices HOLDING the
               # sibling, and says out loud when the anchor it inherits is older than this sheet.
               "swap_track": SWK.compute({"as_of": asof, "sibling_gap": _gap,
                                          "swap_stack": _ss}),
               # r1532: the ten faces above are quoted on one sheet, and until now nothing on
               # the sheet said which bar each of them sits on -- r1530's face knew and had
               # no reader (the entry face was two sessions behind while the sheet read
               # `current`).
               "swap_freshness": swap_freshness_face(),
               # r1775: r1773 priced refusing the premium leg with the annual ruler, r1774 read
               # the same numbers over the 1.57-window hold this book actually has and reached
               # the opposite verdict. Both lived in the producer's file and neither reached
               # the sheet the operator places the order from.
               "premium_roads": PRD.read({"as_of": asof, "ticket": ticket}),
               "width_disclosure": wd,
               "live_width_ruler": ruler,
               "price_basis": basis,
               "family_coherence": fam,
               "priced_faces": _priced_faces,
               # r1870: the admission block was only ever written into this sheet's MARKDOWN.
               # The published JSON -- the surface the CEO page actually reads -- carried no
               # admission key at all, so the three readings (five starts / the block / the
               # year axis) could be printed here and stay invisible on the page a reader
               # opens (E1388 "research-readable is not reader-readable"). One compact block.
               "admission": _admission_payload(),
               "carry_split": carry,
               "restatements": _ledger_restatements(),
               "bets": bets,
               "concentration": conc,
               "caveats": ["survivorship: on-disk panel holds ETFs that still exist",
                           "ticket prices are closes; no impact cost, no limit-move guard",
                           "GC001 single tenor, rolling assumed cost-free",
                           "k revised every %d bars so delivered beta still wanders" % REBAL,
                           bets_line,
                           conc_line,
                           "exploratory: no preregistration, no verdict, no ledger booking",
                           ("sizing base: executed account %s (k=%.6f) -- the rule alone "
                            "would order k=%.6f" % (base.get("bar"), k_now, float(k_engine)))
                           if _sz.get("source") == "executed" else
                           ("sizing base: the rule's k=%.6f -- the executed account for %s "
                            "is this sheet's own outcome (k=%.6f), so it cannot size it"
                            % (float(k_engine),
                               _sz.get("account_bar"),
                               float(_sz.get("k_executed") or 0.0)))
                           if _sz.get("source") == "rule_same_bar_outcome" else
                           ("sizing base: the executed account is %s, so this sheet sizes "
                            "off the rule's k=%.6f -- the account it describes is not the "
                            "account the desk holds" % (base.get("status"), float(k_engine)))]
                          + (["this ticket is the %d-name aggressive end of the book; the "
                              "production card runs %d names -- see width_disclosure"
                              % (N_HOLD, wd["card_names"])] if wd else
                             ["width disclosure unavailable: run "
                              "scripts/etf_book_width_audit.py run to price the %d-name ticket "
                              "against the production card" % N_HOLD])
                          + ([] if ruler["state"] == "inside_disagreement" else
                             ["live width ruler %s: %s" % (ruler["state"], ruler["detail"])])}

    _write("state.json", state)
    # r1499: the premium reading belongs to the ticket, not only to the rendered page -- a
    # machine reader that has to scrape a markdown table is reading a rendering, and the leg
    # that checks the page can then compare it with the ticket instead of trusting either one.
    _prem = premium_read(ticket, asof)
    payload["premium"] = _prem
    # r1719: every cash number on this sheet so far prices a window that has already happened.
    # Compute the one window still ahead of the reader (next session -> next decision bar)
    # BEFORE the ticket is written, so the markdown line and the JSON are one object.
    payload["cash_leg"]["forward"] = cash_forward_window(
        payload["cash_leg"]["money"],
        ((payload.get("next_decision") or {}).get("grid") or {}).get("next_bar"))
    # r1318: the capacity veto refuses the TICKET at one width. When it fires, the sheet now
    # carries the width that fits AND a whole-lot ticket at that width -- an artefact the desk
    # can place, instead of a number it has to re-derive by hand. Capacity caliber (k=1.0) by
    # construction: the gate's line is measured on the full capital spread over n names.
    _adm_run = admission_read(asof)
    _esc = width_escape(_adm_run)
    payload["width_escape"] = _esc
    # r1318: the width table ranks the panel's LAST bar; a ticket ranks its DECISION bar.
    # On 2026-11-17 those two books shared one name out of five, so a capacity number copied
    # across them describes a book nobody is holding. Re-price the grid on THIS ranking.
    _wc = None
    if dec_bar is not None:
        # r1325: the ranking was cut at the decision bar but the ADV window was not -- a
        # ticket labelled decision_bar=2026-11-11 read its turnover off the panel's LAST
        # bar, overstating 1% capacity by 321,668 CNY (0.2717pp). The window is causal too:
        # 20 bars ending on the bar that ranked the book, the same way
        # etf_book_width_fit.adv20_at reads the panel tail.
        _amt_dec = amt[cols].loc[:dec_bar]
        _grid = []
        for _n in (N_HOLD, 6, 7, 8, 10, 12):
            if any(g["n"] == _n for g in _grid):
                continue
            _grid.append(width_capacity(score.loc[dec_bar], _amt_dec, _n, nav))
        _live_w = next((r for r in _grid if r["n"] == N_HOLD), None)
        _fit_w = next((r for r in _grid if r.get("fits") is True), None)
        _wc = {"kind": "width_capacity_on_ticket_ranking", "asof": asof,
               "decision_bar": str(dec_bar.date()),
               "amount_window_end": str(dec_bar.date()),
               "amount_window_bars": 20,
               "panel_last_bar": str(amt.index[-1].date()) if len(amt.index) else None,
               "nav_cny": float(nav),
               "line_pct": 1.0, "widths": _grid,
               "live_width": _live_w, "min_width_row": _fit_w,
               "verdict": "MIN_WIDTH_THAT_FITS" if _fit_w else "NO_WIDTH_FITS",
               "gate_face_reading": _esc,
               "note": ("本表的排名与成交额窗口都截到本票决策日（%s）：排名日=成交额窗口末日；"
                        "准入节的宽度表（r1326 起）读同一个决策日，并在 width 5 上与本金"
                        "逐位对账（同名字、同窗口、同冲击）后才并列。面板已跑到 %s —— "
                        "那根 bar 上的读数只作诊断，与本票相加即错。"
                        % (str(dec_bar.date()),
                           str(amt.index[-1].date()) if len(amt.index) else "-"))}
        payload["width_capacity"] = _wc
    if _wc and _wc.get("min_width_row") and dec_bar is not None:
        _fw = _wc["min_width_row"]
        _esc_tk = build_ticket(score.loc[dec_bar], close.loc[asof], 1.0,
                               float(_fw["capital_at_line_cny"]),
                               n_hold=int(_fw["n"]), classes=cls_map, k_rule=1.0)
        _esc_doc = {"kind": "width_escape_ticket", "asof": asof, "generated": _stamp,
                    "admission": {"verdict": _adm_run.get("decision_verdict"),
                                  "failed": _adm_run.get("failed_checks") or [],
                                  "path": _adm_run.get("path")},
                    "capacity_on_ticket_ranking": _wc,
                    "gate_face_reading": _esc, "ticket": _esc_tk,
                    "caliber": ("容量口径：把闸线允许的资本按 %d 名等权分（k=1.0）；"
                                "这不是本轮 beta 票，更宽的书收益代价不在本面"
                                % int(_fw["n"]))}
        _write("WIDTH-ESCAPE-%s.json" % asof, _esc_doc)
        if _esc_tk:
            _lw = _live_w or {}
            _wl = ["# 宽度逃逸票 · %s（K1 容量不过时的可下版本）" % asof, "",
                   "- 准入判决 **%s**，未过项：%s"
                   % (_adm_run.get("decision_verdict") or "未知",
                      "，".join(_adm_run.get("failed_checks") or []) or "无"),
                   ("- 本票名册（决策日 %s）在 %d 名时打 %.4f%% ADV（最弱 %s，%s 元）——"
                    "**它自己的宽度就过线**，这一天能承载 %s 元；准入节那个 DENY 来自"
                    "今日排名的那本书，不是本票。"
                    % (str(dec_bar.date()), int(N_HOLD),
                       float(_lw.get("impact_pct_of_adv") or 0.0),
                       _lw.get("adv_weakest_sym") or "-",
                       format(int(_lw.get("adv_weakest_cny") or 0), ","),
                       format(int(_fw["capital_at_line_cny"] or 0), ","))
                    if int(_fw["n"]) == int(N_HOLD) else
                    "- 本票名册（决策日 %s）在 %d 名时打 %.4f%% ADV（最弱 %s，%s 元）；"
                    "加宽到 **%d 名** 落到 %.4f%%，每名从 %s 元降到 %s 元，该宽度在这一天的"
                    "容量是 **%s 元**。"
                    % (str(dec_bar.date()), int(N_HOLD),
                       float(_lw.get("impact_pct_of_adv") or 0.0),
                       _lw.get("adv_weakest_sym") or "-",
                       format(int(_lw.get("adv_weakest_cny") or 0), ","),
                       int(_fw["n"]), float(_fw["impact_pct_of_adv"] or 0.0),
                       format(int(_lw.get("per_name_cny") or 0), ","),
                       format(int(_fw["per_name_cny"] or 0), ","),
                       format(int(_fw["capital_at_line_cny"] or 0), ","))),
                   "- 口径差披露：准入节引用的宽度表按**面板最后一根 bar** 排名（%d 名：%s），"
                   "与上句的本票名册不是同一本书，两组容量数字不得相加。"
                   % (int(_esc.get("width") or 0),
                      "、".join(_esc.get("picks") or []) or "见该面"),
                   "", "| 代码 | 权重 | 收盘价 | 手 | 股 | 金额(元) |", "|---|---|---|---|---|---|"]
            for r in _esc_tk["order"]:
                _wl.append("| %s | %.4f%% | %s | %s | %s | %s |"
                           % (r["symbol"], 100.0 * float(r["weight"]),
                              "-" if r.get("price") is None else "%.4f" % r["price"],
                              "-" if r.get("lots") is None else r["lots"],
                              "-" if r.get("shares") is None else r["shares"],
                              "待定" if r.get("amount") is None
                              else format(int(r["amount"]), ",")))
            _wl += ["", "- 票面合计 %s 元，余额 %s 元留在现金腿（整手取整后的零头不退不让）"
                    % (format(int(_esc_tk["book_amount"]), ","),
                       format(int(_esc_tk["cash_amount"]), ",")),
                    "- 口径：容量口径满仓票（k=1.0，宽度 %d）；本轮 beta 票见 ORDER-%s.md。"
                    % (int(_fw["n"]), asof),
                    "- 边界：本票只保证单日冲击 ≤%.2f%% ADV（承 DIRECTION-20261114 §一 四门之 (b)）。"
                    % float(_wc.get("line_pct") or 1.0)]
            # r1323: the escape ticket used to stop at capacity ("the wider book's return is
            # a question for a full engine run"). That run now exists, so the price of the
            # sixth name is printed here instead of being left to the reader's memory.
            _wl += width_cost_md(width_return_cost())
            with open(os.path.join(OUT_DIR, "WIDTH-ESCAPE-%s.md" % asof), "w",
                      encoding="utf-8") as f:
                f.write("\n".join(_wl) + "\n")
            print("width escape (own ranking): %s names -> %.4f%% ADV at %d names on the "
                  "ticket's own decision bar %s; %d names fits (%.4f%%), capital %s CNY; "
                  "wrote WIDTH-ESCAPE-%s.md/.json"
                  % (int(_lw.get("n") or N_HOLD), float(_lw.get("impact_pct_of_adv") or 0.0),
                     int(_lw.get("n") or N_HOLD), str(dec_bar.date()),
                     int(_fw["n"]), float(_fw["impact_pct_of_adv"] or 0.0),
                     format(int(_fw["capital_at_line_cny"]), ","), asof), flush=True)
    _write("TICKET-%s.json" % asof, payload)
    _write("latest.json", {"as_of": asof, "file": "TICKET-%s.json" % asof,
                           # r1597: same stamp the ticket carries -- the pointer is what a
                           # staleness reader opens first, and two stamps from two clocks would
                           # reintroduce the very gap this is meant to close.
                           "generated": _stamp,
                           "beta_target": float(beta), "k_now": round(float(k_now), 6),
                           "k_rule": round(float(k_engine), 6),
                           "k_rule_capped_by_floor": round(float(_sz["k"]), 6),
                           "sizing_source": _sz.get("source"),
                           "sizing_reason": _sz.get("reason"),
                           "base_status": base.get("status"),
                           "base_bar": _sz.get("account_bar"),
                           "base_k_executed": _sz.get("k_executed")})
    with open(os.path.join(OUT_DIR, "ORDER-%s.md" % asof), "w", encoding="utf-8") as f:
        f.write(card(ticket, mk, sched, asof, beta,
                     {"inception": payload["inception"], "stale": stale, "width": wd,
                      # r1890: the stamp this sheet was written with, so the input-order
                      # section can be read as "checked at X, page written at Y".
                      "generated": payload["generated"],
                      "feed": feed, "agreement": agreement, "ruler": ruler,
                      "carry": carry, "restatements": payload["restatements"],
                      "withdrawals": payload["ledger"]["withdrawal_note"],
                      "reinstatements": payload["ledger"]["reinstatements"],
                      "reinstated_history": payload["ledger"]["reinstated_history"],
                      "cash_money": payload["cash_leg"]["money"],
                      # r1719: and the same cash over the window that is still ahead of the reader.
                      "cash_forward": payload["cash_leg"].get("forward"),
                      "entry_gate": payload["entry_gate"],
                      # r1753: the seat count the pool has to fill, from the ticket that
                      # carries it (the card() argument is build_ticket's dict, which has no
                      # n_hold -- reading it there is what left the sentence off the sheet).
                      "seats": payload.get("n_hold"),
                      "swap_trigger": payload["swap_trigger"],
                      "swap_stack": payload["swap_stack"],
                      "positions": payload["positions"],
                      "exec_delta": payload["exec_delta"],
                      # r1522: the way out travels with the ticket, not only in results/.
                      "swap_toll": payload["swap_toll"],
                      # r1529: and the scope of each toll, so two halves of one question are
                      # not read as two answers to it.
                      "toll_scope": payload["toll_scope"],
                      # r1523: and so does the measured answer to whether it pays.
                      "swap_convergence": payload["swap_convergence"],
                      # r1524: the gain and the path on one line, with no combined number.
                      "swap_effect": payload["swap_effect"],
                      # r1525: and the same discount in shares, in the ledger's own caliber.
                      "swap_units": payload["swap_units"],
                      # r1536: and the one clock, next to the section that used to keep its own.
                      "next_decision": payload["next_decision"],
                      # r1526: the carry of holding the sibling -- drift, its error band, and
                      # the fund concentration the merge created.
                      "swap_track": payload["swap_track"],
                      # r1532: and which bar each of the ten faces above sits on -- r1530's
                      # face knew it and nothing read it.
                      "swap_freshness": payload["swap_freshness"],
                      "premium": _prem,
                      "premium_roads": payload["premium_roads"],
                      "base": payload["base"],
                      "permission": payload["permission"],
                      "size_band": payload["size_band"],
                      "bets_line": bets_line,
                      "conc_line": conc_line,
                      "family_coherence": fam,
                      "priced_faces": _priced_faces,
                      "price_basis": payload["price_basis"],
                      "width_capacity": payload.get("width_capacity"),
                      "reprice": rp_block}))

    print("as_of=%s beta=%.2f k=%.6f (rule k=%.6f, base %s) nav=%.4f rows+=%d drift=%s"
          % (asof, beta, k_now, float(k_engine), base.get("status"), state["nav"],
             len(merged), drift))
    if ticket:
        print("ticket: book %.0f%% cash %.0f%% | %s"
              % (ticket["book_weight"] * 100, ticket["cash_weight"] * 100,
                 ", ".join("%s %.1f%%" % (r["symbol"], r["weight"] * 100) for r in ticket["order"])))
    if mk.get("book") and mk.get("same_beta_benchmark"):
        print("book CAGR %.2f%% vs same-beta %.2f%% | excess %+.2fpp"
              % (mk["book"]["cagr"] * 100, mk["same_beta_benchmark"]["cagr"] * 100,
                 mk.get("excess_pp", float("nan"))))
    if wd:
        print("width: %d names here vs %d on the card -> %+.2fpp/yr CAGR, %+.3f Sharpe, "
              "%+.2fpp maxDD (audit cutoff %s)"
              % (wd["ticket_names"], wd["card_names"], wd["delta_ticket_minus_card"]["cagr_pp"],
                 wd["delta_ticket_minus_card"]["sharpe"],
                 wd["delta_ticket_minus_card"]["maxdd_pp"], wd["evidence_cutoff"]))
    else:
        print("width: disclosure unavailable (width audit or card width missing)")
    if carry:
        print("carry split: headline %.2f%% = cash %.2fpp (%.1f%% of it) | zero-cash %.2f%% | "
              "flat-today %.2f%%"
              % (carry["observed_pct"], carry["carry_pp"], carry["carry_share_pct"],
                 carry["zero_pct"], carry["flat_today_pct"]))
    else:
        print("carry split: unavailable -- the sheet says the headline is not decomposed")
    _cm = (payload.get("cash_leg") or {}).get("money") or {}
    if _cm.get("verdict") and _cm["verdict"] != "CANNOT_PRICE":
        print("cash money: %s %.2f%% -> %s CNY/yr | mean %.2f%% -> %s CNY/yr | %s"
              % (_cm["spot"]["date"], _cm["spot"]["pct"],
                 format(int(_cm["spot"]["annual_cny"]), ","),
                 _cm["mean_tail"]["pct"], format(int(_cm["mean_tail"]["annual_cny"]), ","),
                 _cm["verdict"]))
    else:
        print("cash money: %s" % (_cm.get("sentence") or "unreadable"))
    if _band.get("status") == "ok":
        print("size band: %s | drift %s pp | ticket gap %s pp (inside %.2f, warn %.2f)%s"
              % (_band["verdict"],
                 "-" if _band["drift_pp"] is None else "%+.3f" % _band["drift_pp"],
                 "-" if _band["ticket_gap_pp"] is None else "%+.3f" % _band["ticket_gap_pp"],
                 _band["band"]["inside_pp"], _band["band"]["warn_pp"],
                 "" if not _band.get("receipt")
                 else " | re-issue touches %s faces" % (_band["receipt"].get("n")
                                                        if _band["receipt"].get("status") == "ok"
                                                        else "?")))
    else:
        print("size band: %s" % _band.get("sentence"))
    print("wrote", os.path.join(OUT_DIR, "TICKET-%s.json" % asof))
    return 0


CARD_DIR = os.path.join(PATHS.results_dir, "etf_book_production")
AUDIT_PATH = os.path.join(PATHS.results_dir, "etf_book_width_audit.json")
RULER_PATH = os.path.join(PATHS.results_dir, "etf_book_live_width_ruler.json")
RULER_STALE_DAYS = 10


def card_width(card_dir=None):
    """Name count the production card is actually running, read off its own artefact.

    Hardcoding 12 here would rot the moment the card's config changes; the pointer
    chain (latest.json -> PRODUCTION-<asof>.json) is the only place that knows.
    """
    d = card_dir or CARD_DIR
    try:
        with open(os.path.join(d, "latest.json"), encoding="utf-8") as f:
            doc = json.load(f)
        # latest.json is either a pointer to the dated card or the card itself
        if doc.get("file"):
            with open(os.path.join(d, doc["file"]), encoding="utf-8") as f:
                doc = json.load(f)
        n = (doc.get("config") or {}).get("n_hold")
        return int(n) if n else None
    except Exception:
        return None


def card_book(card_dir=None):
    """(decided_at, ordered symbols) of the book the production card is holding.

    Read off the card's own artefact -- the same pointer chain as card_width. Used to
    assert the ticket and the card describe one book: after r1277 both rank on the same
    decision bar, so the ticket's N names must be a prefix of the card's list.
    """
    d = card_dir or CARD_DIR
    try:
        with open(os.path.join(d, "latest.json"), encoding="utf-8") as f:
            doc = json.load(f)
        if doc.get("file"):
            with open(os.path.join(d, doc["file"]), encoding="utf-8") as f:
                doc = json.load(f)
        sh = doc.get("sheet") or {}
        return {"decided_at": sh.get("book_decided_at") or sh.get("last_decision_bar"),
                "symbols": [l.get("symbol") for l in (sh.get("legs") or [])],
                "scale": sh.get("risk_scale"),
                # the bar the card was PRICED on, not just the bar its book was decided
                # on: both faces slice the same panel, but only this field says WHICH day
                # the numbers under it belong to. Measured r1290: on a non-grid day the
                # book is identical (vol overlay sizes at the decision bar, not daily) and
                # only the feed line moves -- but a card refreshed before a grid decision
                # and a ticket refreshed after it describe two different books, and
                # nothing in either face would have said so.
                "priced_bar": sh.get("as_of_bar"),
                "feed_status": (doc.get("feed_status") or {}).get("status")}
    except Exception:
        return None


# The ticket sizes through the fixed beta overlay, the card through an 8% vol target.
# That is not a detail: the audit's width table now carries BOTH rules (r1291), and a
# lookup keyed on the name count alone silently returns whichever arm was written last
# (the vol arm) -- i.e. it would print vol-rule numbers under the "this ticket" label.
TICKET_RULE = "beta"


def card_rule(card_dir=None):
    """Leverage rule the card runs, read off its own config (vol target present -> vol)."""
    d = card_dir or CARD_DIR
    try:
        with open(os.path.join(d, "latest.json"), encoding="utf-8") as f:
            doc = json.load(f)
        if doc.get("file"):
            with open(os.path.join(d, doc["file"]), encoding="utf-8") as f:
                doc = json.load(f)
        cfg = doc.get("config") or {}
        return "vol" if cfg.get("vol_target") else "beta"
    except Exception:
        return None


# ------------------------------------------------------------------ card-config ticket
# The card, the forward ledger and this ticket are three faces of one book only if the
# ticket is issued FROM the card instead of re-ranking the panel at its own width. Until
# r1333 the executable ticket was a 5-name beta-overlay book while the card and the
# ledger both ran 12 names at an 8% vol target -- two published books, one operator.
def _read_card(card_dir=None):
    """The card document itself, pointer chain resolved. None when the face is absent."""
    d = card_dir or CARD_DIR
    try:
        with open(os.path.join(d, "latest.json"), encoding="utf-8") as f:
            doc = json.load(f)
        if doc.get("file"):
            with open(os.path.join(d, doc["file"]), encoding="utf-8") as f:
                doc = json.load(f)
        return doc
    except Exception:
        return None


LEDGER_PATH_DEFAULT = os.path.join(PATHS.results_dir, "etf_book_forward", "LEDGER.json")


def _ledger_book(ledger_path=None):
    """Third face: what the forward ledger is actually holding and on what bar."""
    p = ledger_path or LEDGER_PATH_DEFAULT
    try:
        with open(p, encoding="utf-8") as f:
            led = json.load(f)
    except Exception:
        return None
    bif = led.get("book_in_force") or {}
    bars = led.get("bars") or []
    last = bars[-1] if bars else {}
    return {"config": led.get("config") or {}, "names": list(bif.get("names") or []),
            "scale": bif.get("scale"), "book_bar": bif.get("bar"),
            "last_bar": last.get("bar"), "last_nav": last.get("nav"),
            "last_cash": last.get("cash"), "pending": led.get("pending_fill"),
            "fills": led.get("fill_log") or [],
            "pending_check": led.get("pending_fill_check"),
            "status": led.get("status"), "source": p}


def _ledger_restatements(ledger_path=None):
    """Bars the ledger restated AFTER they settled -- a history change nobody was told about.

    The forward ledger is allowed to move a mark once, for a bar that was published while
    its panel was still filling (see etf_book_forward.restate_provisional): it keeps both
    values, the delta and the run that did it. That record only helped whoever opened
    LEDGER.json. The operator holds the ticket, so the ticket has to carry the notice.

    Three states are kept apart on purpose: unreadable, readable-and-empty, readable with
    notices. Collapsing the first into the second would let a missing ledger read as
    "your history is clean".
    """
    p = ledger_path or LEDGER_PATH_DEFAULT
    out = {"path": p, "readable": False, "source": None, "notices": [],
           "withdrawn": [], "bars": [], "bars_withdrawn": [], "bars_published": None}
    try:
        with open(p, encoding="utf-8") as f:
            led = json.load(f)
    except Exception:
        return out
    out["readable"] = True
    bars = led.get("bars") or []
    out["bars_published"] = len(bars)
    lst = led.get("restatements")
    if isinstance(lst, list):
        out["source"] = "restatements"
        for n in lst:
            if not isinstance(n, dict) or not n.get("bar"):
                continue
            # r1596: a WITHDRAWAL is not a restatement. The ledger keeps both kinds in one
            # list (`type: withdrawn`); copying it blind made this sheet announce "3 bars
            # were restated" on 2026-11-12 where the ledger that owns the count says two,
            # and printed the third as a row with "-" in both value columns -- a restatement
            # that restated nothing, sitting under a reading note that says "take the
            # settled column" for a bar that has no settled value at all.
            if str(n.get("type") or "") == "withdrawn":
                out["withdrawn"].append({"bar": n.get("bar"), "ts": n.get("ts"),
                                         "nav_published": n.get("nav_published"),
                                         "reason": n.get("reason")})
                continue
            out["notices"].append({"bar": n.get("bar"), "ts": n.get("ts"),
                                   "nav_published": n.get("nav_published"),
                                   "nav_settled": n.get("nav_settled"),
                                   "delta": n.get("delta"), "reason": n.get("reason")})
    else:
        # ledgers written before the top-level list existed carry the marks on the bars
        out["source"] = "bars"
        for b in bars:
            if not isinstance(b, dict) or not b.get("restated_at"):
                continue
            pub = b.get("nav_published")
            stl = b.get("nav_settled", b.get("nav"))
            out["notices"].append({
                "bar": b.get("bar"), "ts": b.get("restated_at"),
                "nav_published": pub, "nav_settled": stl,
                "delta": (None if pub is None or stl is None else float(stl) - float(pub)),
                "reason": b.get("restate_reason")})
    out["bars"] = [n["bar"] for n in out["notices"]]
    out["bars_withdrawn"] = [n["bar"] for n in out["withdrawn"]]
    return out


def _relpath_safe(p, base=None):
    """Relative path for display; a fixture or ledger on another drive is printed absolute."""
    p = str(p or "")
    try:
        return os.path.relpath(p, base or BASE).replace("\\", "/")
    except Exception:
        return p.replace("\\", "/")


def _withdrawal_md(rst, base=None):
    """Bars the ledger took back entirely -- the opposite notice from a restatement (r1596).

    A restatement keeps both values for the same bar; a withdrawal removes the bar. They
    arrive in the same list on disk, so they are printed in their own blocks: reading a
    withdrawal off a restatement table leaves an empty value cell that says nothing.
    """
    wd = rst.get("withdrawn") or []
    if not wd:
        return []
    L = ["", "**另有 %d 根 bar 被撤回**（不是改述：那根 bar 的面板不再支持它，值被整根作废，"
             "没有「定格后」的值可读）：" % len(wd),
         "", "| bar | 当时发布(NAV) | 何时 | 原因 |", "|---|---|---|---|"]
    for w in wd:
        pub = w.get("nav_published")
        L.append("| %s | %s | %s | %s |"
                 % (w.get("bar") or "-",
                    ("%.8f" % float(pub)) if pub is not None else "-",
                    w.get("ts") or "-",
                    str(w.get("reason") or "未注明").replace("|", "/")))
    L += ["", "- 读法：撤回的 bar **不在本单引用的行里**。改述＝同一个 bar 换一个值，"
          "撤回＝这个 bar 被整根拿掉；把两者印成一张表，会让读者以为撤回那根还有个「定格后」的值。"]
    return L


def restatement_md(rst, base=None):
    """The notice block: which published bars moved after they settled -- or that none did."""
    base = base or BASE
    if not rst or not rst.get("readable"):
        return ["", "## 历史变更通知：本单引用的历史有没有被改过", "",
                "- **无法核验**：读不到前向账本（%s），所以本单不能回答这个问题 —— "
                "这不是「没有被改述」。"
                % _relpath_safe((rst or {}).get("path") or LEDGER_PATH_DEFAULT, base)]
    notices = rst.get("notices") or []
    if not notices:
        L = ["", "## 历史变更通知：本单引用的历史有没有被改过", "",
             "- 已核验：前向账本已发布 %s 根 bar，其中**没有一根在定格之后被改述**（%s）。"
             % (rst.get("bars_published") if rst.get("bars_published") is not None else "?",
                "账本顶层 restatements 清单为空"
                if rst.get("source") == "restatements"
                else "账本无顶层清单，已按每根 bar 的 restated_at 标记逐根核对")]
        if rst.get("withdrawn"):
            L += ["- 但其中 %d 根被整根撤回（撤回不是改述，见下）。" % len(rst["withdrawn"])]
        return L + _withdrawal_md(rst, base)
    _tail = ("（另有 %d 根被撤回，见下）" % len(rst["withdrawn"])) if rst.get("withdrawn") else ""
    L = ["", "## 历史变更通知：本单引用的历史有没有被改过", "",
         "**有 %d 根 bar 在定格之后又被改述**（=历史变了，两个值都留着）%s："
         % (len(notices), _tail),
         "", "| bar | 当时发布(NAV) | 定格后(NAV) | 差 | 何时 |", "|---|---|---|---|---|"]
    for n in notices:
        pub, stl, dl = n.get("nav_published"), n.get("nav_settled"), n.get("delta")
        L.append("| %s | %s | %s | %s | %s |"
                 % (n.get("bar") or "-",
                    ("%.8f" % float(pub)) if pub is not None else "-",
                    ("%.8f" % float(stl)) if stl is not None else "-",
                    ("%+.2e" % float(dl)) if dl is not None else "-",
                    n.get("ts") or "-"))
    relist = "；".join(sorted({str(n.get("reason") or "未注明") for n in notices}))
    L += ["", "- 读法：被改述的是「当天面板还在补数就先定过的价」，不是有人事后改了历史；"
          "本单引用的行以「定格后」那一列为准。原因：%s。" % relist,
          "- 出处：%s。" % _relpath_safe(rst.get("path") or LEDGER_PATH_DEFAULT, base)]
    return L + _withdrawal_md(rst, base)


def card_config_ticket(card_dir=None, nav=None, ledger_path=None):
    """Broker-followable ticket for the book the production card publishes.

    Weights, names and the risk scale come from the card's own sheet (one source of
    truth); ``nav`` only re-prices the lot counts, it never re-ranks anything. Recomputing
    the lots from price x weight is deliberate: on the card's own capital the result must
    equal the card's published lot counts, and any drift between the two faces shows up as
    ``reprice_mismatch`` instead of being copied silently.
    """
    doc = _read_card(card_dir)
    if not doc:
        return None
    cfg = doc.get("config") or {}
    sh = doc.get("sheet") or {}
    legs = sh.get("legs") or []
    cap = float(sh.get("capital_cny") or cfg.get("capital_cny") or 0.0)
    if not legs or cap <= 0:
        return None
    stated = float(nav) if nav else cap
    rows, spent, mismatch = [], 0.0, []
    for l in legs:
        px = l.get("ref_price")
        w = float(l.get("weight") or 0.0)
        want = stated * w
        lots = shares = amt = None
        if px and float(px) > 0:
            lots = int(want // (float(px) * LOT))
            shares = lots * LOT
            amt = shares * float(px)
            spent += amt
            if (abs(stated - cap) < 1e-6 and l.get("lots_100") is not None
                    and int(l["lots_100"]) != shares):
                # the card's ``lots_100`` field carries the SHARE count rounded to 100
                # (live card: 159501 26600 shares x 2.194 = 58360 actual amount), not a
                # lot count -- comparing against ``lots`` here reads as a 100x mismatch
                mismatch.append({"symbol": l.get("symbol"), "card_shares": l.get("lots_100"),
                                 "ticket_shares": shares})
        rows.append({"symbol": l.get("symbol"), "name": l.get("name"),
                     "class": l.get("class"), "weight": round(w, 6),
                     "price": round(float(px), 4) if px else None,
                     "lots": lots, "shares": shares,
                     "amount": round(amt, 2) if amt is not None else None,
                     "note": "" if lots else "budget below one lot"})
    cash = stated - spent
    names = [r["symbol"] for r in rows]
    led = _ledger_book(ledger_path) or {}
    rst = _ledger_restatements(ledger_path)
    led_cfg = led.get("config") or {}
    card_scale = sh.get("risk_scale")
    recon = {"card_priced_bar": sh.get("as_of_bar"),
             "card_decided_at": sh.get("book_decided_at") or sh.get("last_decision_bar"),
             "card_scale": card_scale, "card_names": names,
             "same_names_as_card": names == [l.get("symbol") for l in legs],
             "ledger_names": led.get("names"),
             "same_names_as_ledger": (names == led["names"]) if led.get("names") else None,
             "ledger_scale": led.get("scale"),
             "same_scale_as_ledger": None,
             "ledger_book_bar": led.get("book_bar"), "ledger_last_bar": led.get("last_bar"),
             "ledger_last_nav": led.get("last_nav"), "ledger_status": led.get("status"),
             "ledger_last_cash": led.get("last_cash"),
             "ledger_pending": led.get("pending"),
             "ledger_fills": led.get("fills") or [],
             "ledger_pending_check": led.get("pending_check"),
             "ledger_source": led.get("source"),
             "restatements_readable": rst["readable"],
             "restatements_source": rst["source"],
             "restated_bars": rst["bars"],
             "restatements": rst["notices"],
             "withdrawn_bars": rst["bars_withdrawn"],
             "withdrawn": rst["withdrawn"],
             "ledger_bars_published": rst["bars_published"],
             "card_cash_weight": sh.get("cash_weight"),
             # r1342 / E230: the card now prints the EXECUTABLE cash row, so the ticket
             # reconciles against that one. A card that predates the fix has no
             # cash_executable_cny and still gets the legacy target-row disclosure.
             "card_cash_amount": sh.get("cash_executable_cny", sh.get("cash_amount_cny")),
             "card_cash_is_executable": sh.get("cash_executable_cny") is not None,
             "card_cash_target_amount": sh.get("cash_amount_cny"),
             "card_config": {k: cfg.get(k) for k in ("n_hold", "vol_target", "rebal",
                                                     "cost_bp_per_side")},
             "ledger_config": {k: led_cfg.get(k) for k in ("n_hold", "vol_target", "rebal",
                                                           "cost_per_side")},
             "same_config_as_ledger": None}
    if card_scale is not None and led.get("scale") is not None:
        # the card publishes the scale at 4 dp while the ledger keeps full precision
        # (0.7008 vs 0.700775) -- compare at the published precision, not bitwise, or
        # two faces of the same book would read as different books every round.
        recon["same_scale_as_ledger"] = (round(float(card_scale), 4)
                                         == round(float(led["scale"]), 4))
        recon["scale_precision"] = "4 dp (the card's published precision)"
    try:
        recon["same_config_as_ledger"] = (
            str(cfg.get("n_hold")) == str(led_cfg.get("n_hold"))
            and abs(float(cfg.get("vol_target") or 0.0)
                    - float(led_cfg.get("vol_target") or 0.0)) < 1e-9)
    except Exception:
        recon["same_config_as_ledger"] = None
    recon["admission"] = admission_read(led.get("last_bar"))
    return {"kind": "card_config", "nav": stated, "card_capital": cap,
            "scale": float(card_scale or 0.0), "config": cfg, "order": rows,
            "book_amount": round(spent, 2), "cash_amount": round(cash, 2),
            "book_weight": round(spent / stated, 6), "cash_weight": round(cash / stated, 6),
            "cash_leg": "GC001 (1-day repo, observed close)",
            "underspend_pct": round(100.0 * cash / stated - 100.0 * (1.0 - float(card_scale or 0.0)), 4),
            "reprice_mismatch": mismatch, "priced_bar": sh.get("as_of_bar"),
            # r1890: the card sheet prints the input-order verdict beside its own stamp.
            "generated": _stamp_now(),
            "decision": sh.get("decision"),
            "bars_until_next_decision": sh.get("bars_until_next_decision"),
            "feed": doc.get("feed_status") or {}, "recon": recon}


def _verdict(b):
    return "unknown" if b is None else ("一致" if b else "不一致")


def pending_fill_md(pf, last_bar=None, last_cash=None, fills=None,
                    cal_dates=None, today=None, sheet=None):
    """What fills at the next open, and why the last bar's cash is not that book.

    r1571: `book_in_force` (decided) and the bar row's `cash` (held during that bar) both
    printed on this sheet with no sentence tying them together, so "the book changed" and
    "the ledger is stale" looked the same. Both states are honest; only one is actionable.

    r1572: the pending record is a promise; the ledger's `fill_log` is the receipt. A sheet
    that prints only the promise cannot be checked the next morning -- so the fills already
    recorded are printed here too, money included, and an empty log says so instead of
    leaving the reader to assume the book has never traded.

    r1584: `fills_at_bar` is None both before the session opens and after it opened but
    before its close bar lands. The calendar date is printed either way, so a sheet that
    tells the reader to trade today can never also say the fill has no date (see
    etf_book_forward.fill_day_note -- one implementation, both faces read it).
    """
    # r1665: this heading called the priced bar "today" on whatever day the page was read.
    # `today` is already the page's own day (the caller passes it), so the word is only
    # allowed when page day and decision bar are the same day; otherwise the heading names
    # that bar, the same way do_or_wait/premium_forward were made to (r1664).
    _dec = (pf or {}).get("decided_bar") or (last_bar if not pf else None)
    _same_day = bool(today and _dec and str(today)[:10] == str(_dec)[:10])
    if _same_day or not today or not _dec:
        # r2148: a heading that says 今天 and prints no date at all is the same defect as
        # printing a bare date: the reader cannot tell which bar it read, and the day-word
        # audit counts it as undated. Say the day in the heading; keep 今天 only when that
        # day IS the page's own day.
        lines = ["## %s开盘要成交的是什么（决策 bar 与成交时点不是同一天）"
                 % (("今天（%s）" % _dec) if _same_day and _dec else "")]
    else:
        lines = ["## %s 那根 bar 之后开盘要成交的是什么（决策 bar 与成交时点不是同一天）"
                 % _dec]
    if not pf:
        lines += ["- 账本没有待成交的书：`book_in_force` 就是账面已经持有的那本。"]
    else:
        from scripts.etf_book_forward import fill_day_note
        at = pf.get("fills_at_bar")
        note = fill_day_note(pf, cal_dates, today)
        lines += ["- 决策 bar：%s 收盘（网格日）｜成交：%s"
                  % (pf.get("decided_bar") or "-",
                     ("%s 开盘" % at) if at else
                     ("**%s**" % note if note else
                      "**下一根 bar 还没出现**（尚无可成交日期，不是已成交）")),
                  "- 账面在 %s 这一行持有的是**当根 bar 里那本书**：现金 %s"
                  % (last_bar or "-",
                     ("%.1f%%" % (100.0 * float(last_cash))) if last_cash is not None else "未知"),
                  "- 待成交的新书：k=%.4f（现金 %.1f%%）｜换手 %.4f｜成本 %.2fbp%s"
                  % (float(pf.get("pending_scale") or 0.0),
                     100.0 * (1.0 - float(pf.get("pending_scale") or 0.0)),
                     float(pf.get("turnover") or 0.0), float(pf.get("cost_bp_of_nav") or 0.0),
                     ("，CNY %s" % format(int(round(float(pf["cost_cny"]))), ","))
                     if pf.get("cost_cny") is not None else ""),
                  "- 名册变动：进 %d 名（%s）｜出 %d 名（%s）"
                  % (len(pf.get("names_added") or []),
                     "、".join(pf.get("names_added") or []) or "-",
                     len(pf.get("names_dropped") or []),
                     "、".join(pf.get("names_dropped") or []) or "-"),
                  "- 出处：results/etf_book_forward/LEDGER.json `pending_fill`（生产者 "
                  "etf_book_forward.pending_fill；本页只读不算）"]
    fills = list(fills or [])
    # r1590: this receipt is the ledger's own rule-based fill. Nothing was paid to a broker:
    # the money column is the ledger charging itself a modelled cost. Saying "really paid"
    # over a paper book is the same overclaim as reading a declaration as executed lots.
    lines += ["", "### 已成交回执（账本按规则记的换仓：换手与成本都记在账本里，不是券商回单）"]
    if not fills:
        lines += ["- 本账本窗口内**没有任何已记录的成交**：首次决策在 "
                  "%s，成交落在它的下一根 bar。" % ((pf or {}).get("decided_bar") or "-")]
    else:
        for e in fills[-3:]:
            lines.append("- %s 成交：换手 %.4f｜成本 %.2fbp%s｜出处 LEDGER.json `fill_log`"
                         % (e.get("bar") or "-", float(e.get("turnover") or 0.0),
                            float(e.get("cost_bp_of_nav") or 0.0),
                            ("，CNY %s" % format(int(round(float(e["cost_cny"]))), ","))
                            if e.get("cost_cny") is not None else ""))
        # r1590: the roster inside a fill belongs to the book the LEDGER holds; the sheet
        # printed above may be a quota-trimmed book. On 2026-11-12 the receipt said 12 names
        # turned over while the sheet listed 5 -- both true, one page, no sentence between.
        _last = fills[-1]
        _ro = _last.get("roster") or {}
        _led = [str(x) for x in (list(_ro.get("entered") or []) + list(_ro.get("kept") or []))]
        _sh = [str(o.get("symbol")) for o in ((sheet or {}).get("order") or [])]
        if _led and _sh:
            _only_led = sorted(set(_led) - set(_sh))
            _only_sh = sorted(set(_sh) - set(_led))
            if _only_led or _only_sh:
                lines.append(
                    "- **这条回执不是这张单的成交**：账本在 %s 换的是 **%d 名**那本书，本单清单是 "
                    "**%d 名**（重合 %d 名；只在账本里 %d 名，只在本单 %d 名）。两边都是真面——回执"
                    "证明账本那一侧按规则换过，本单一侧仍要按自己的清单去成交。"
                    % (_last.get("bar") or "-", len(_led), len(_sh),
                       len(set(_led) & set(_sh)), len(_only_led), len(_only_sh)))
    return lines + [""]


YEAR_GATE_PATH = os.path.join(PATHS.results_dir, "etf_book_year_gate", "YEAR-GATE.json")
PHASE_GATE_PATH = os.path.join(PATHS.results_dir, "etf_book_phase_gate.json")
PHASE_ADMISSION_PATH = os.path.join(PATHS.results_dir, "etf_book_phase_admission.json")
ADMITTED_BOOK = "nobond_vt08_adopted"


def _phase_admission_reading(path=None, book=ADMITTED_BOOK):
    """The same five starts judged by the three rulers that actually carry a veto.

    r1868: this sheet printed the phase face's Y4 sentence and then admitted, in the
    same breath, that the phase face was still reading a ruler the gate had already
    demoted -- so the operator was told "these two verdicts disagree" and never told
    what the second one says on the rulers that do have a veto. That face now exists
    (`scripts/etf_book_phase_admission.py`) and this reader copies it verbatim: no
    re-adjudication and no threshold arithmetic on the sheet.

    None means "not readable" -- its own state, never a fallback to the old line's
    sentence (r98 / r1159).
    """
    p = path or PHASE_ADMISSION_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    if d.get("book") != book:
        return None
    agg = d.get("adjudication") or {}
    if not agg.get("state"):
        return None
    spread = d.get("spread_reading") or {}
    s1 = spread.get("S1") or {}
    a1 = spread.get("A1") or {}
    gl = d.get("gate_lines_imported") or {}
    return {
        "state": agg.get("state"), "reason": agg.get("reason"),
        "phases": agg.get("phases"),
        "admit_phases": agg.get("admit_phases"),
        "deny_phases": agg.get("deny_phases"),
        "insufficient_phases": agg.get("insufficient_phases"),
        "weakest_phase": agg.get("weakest_phase"),
        "oos_sharpe_min": agg.get("oos_sharpe_min"),
        "oos_sharpe_max": agg.get("oos_sharpe_max"),
        "oos_sharpe_spread": agg.get("oos_sharpe_spread"),
        "cagr_min_pct": agg.get("cagr_min_pct"),
        "cagr_max_pct": agg.get("cagr_max_pct"),
        "cagr_spread_pp": agg.get("cagr_spread_pp"),
        "spread_S1_state": s1.get("state"), "spread_S1": s1.get("spread"),
        "spread_S1_margin": s1.get("margin"),
        "spread_A1_state": a1.get("state"), "spread_A1": a1.get("spread"),
        "spread_A1_margin": a1.get("margin"),
        "sharpe_line": gl.get("oos_sharpe_min"), "cagr_line": gl.get("cagr_min_pct"),
        "evidence_cutoff": d.get("evidence_cutoff"), "asof": d.get("asof"),
        "path": "results/etf_book_phase_admission.json",
    }


START_GRID_PATH = os.path.join(PATHS.results_dir, "etf_book_start_grid.json")


def _start_grid_reading(path=None, book=ADMITTED_BOOK):
    """The same gate over EVERY start of one rebalance block (r1869).

    The five-point face said its own limit out loud: five weekly starts are one rebalance
    block, and a sixth start is a sixth coin toss. This face closes that by exhausting the
    block. What a reader needs from it is not another verdict word but two distances per
    ruler: how far the closest refusal sits from the line, how far the worst does, and how
    far the same ruler moves when the start moves one bar. Copied verbatim, never
    re-derived here.
    """
    p = path or START_GRID_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    if d.get("book") != book:
        return None
    dist = d.get("distribution") or {}
    if not dist.get("starts"):
        return None

    def ruler(key):
        b = dist.get(key) or {}
        def refusal(r):
            if not r:
                return None
            return {"start": r.get("start"), "distance": r.get("distance_to_line"),
                    "inside": r.get("inside_start_noise")}
        return {"line": b.get("line"), "min": b.get("min"), "median": b.get("median"),
                "max": b.get("max"), "spread": b.get("spread"),
                "neighbour_jump_median": b.get("neighbour_jump_median"),
                "refusals": len(b.get("refusals") or []),
                "closest": refusal(b.get("closest_refusal")),
                "worst": refusal(b.get("worst_refusal")),
                "any_outside_noise": b.get("any_refusal_outside_start_noise"),
                "sentence": b.get("resolution_sentence")}

    return {"state": (d.get("adjudication") or {}).get("state"),
            "starts": dist.get("starts"), "admit": dist.get("admit"),
            "deny": dist.get("deny"), "insufficient": dist.get("insufficient"),
            "grid": d.get("grid") or {},
            "S1": ruler("S1_oos_sharpe"), "A1": ruler("A1_cagr_after_cost"),
            "evidence_cutoff": d.get("evidence_cutoff"), "asof": d.get("asof"),
            "cross_face_disagreements": len(
                (d.get("cross_face_vs_phase_admission") or {}).get("disagreements") or []),
            "path": "results/etf_book_start_grid.json",
            "producer": "scripts/etf_book_start_grid.py"}


def _start_grid_md(g):
    """Print the block-exhaustive reading under the five-point one."""
    if not g:
        return ["  - **整块穷举这一轮没有读数**：`results/etf_book_start_grid.json` 缺或读不出。"
                "缺这一行不等于「每个起点都过」——上面那五个起点仍然只是一次抽样。"]
    n = g.get("starts") or 0
    L = ["  - **整块穷举（%s 个起点，不是五个抽样）**：%s 过 / %s 拒 / %s 读不出"
         "（算到 %s，asof %s）"
         % (n, g.get("admit"), g.get("deny"), g.get("insufficient"),
            g.get("evidence_cutoff") or "未注明", g.get("asof") or "未知")]
    for key, unit, fmt in (("S1", "夏普", "%.4f"), ("A1", "成本后年化", "%.2fpp")):
        r = g.get(key) or {}
        if r.get("min") is None:
            L.append("    - %s：这一轮读不出" % unit)
            continue
        if not r.get("refusals"):
            L.append("    - %s：%s ~ %s（跨度 %s，闸线 %s）——没有起点被拒，无拒绝可放到分辨率上"
                     % (unit, fmt % r["min"], fmt % r["max"], fmt % r["spread"],
                        fmt % r["line"] if key == "S1" else "%.1f%%" % r["line"]))
            continue
        cl, wo = r.get("closest") or {}, r.get("worst") or {}
        L.append("    - %s：%d 个起点被拒；最接近线的 %s 差 %s，最差的 %s 差 %s；"
                 "而同一条尺在相邻起点之间一跳的中位是 %s —— 最接近的那个%s，最差的%s"
                 % (unit, r["refusals"],
                    cl.get("start") or "未注明", fmt % (cl.get("distance") or 0.0),
                    wo.get("start") or "未注明", fmt % (wo.get("distance") or 0.0),
                    fmt % (r.get("neighbour_jump_median") or 0.0),
                    "在起点噪声之内" if cl.get("inside") else "**在起点噪声之外**",
                    "**在起点噪声之外（这一条不是抽签）**" if wo.get("inside") is False
                    else "也在起点噪声之内"))
        if r.get("any_outside_noise"):
            L.append("      - 读法：这块网格上有拒绝**超出了它自己的分辨率**，所以不能把"
                     "「所有拒绝都是抽签」当作这段的结论。")
    if g.get("cross_face_disagreements"):
        L.append("    - **与五相位面对不上（%d 处）**：同一批起点在两面上被定价成不同读数，"
                 "先查引擎面，别用这一段。" % g["cross_face_disagreements"])
    L.append("    - 出处：`%s`（生产者 `%s`，逐起点判定与聚合直接调用相位面的函数；本页只读）"
             % (g.get("path"), g.get("producer")))
    return L


ERA_GRID_PATH = os.path.join(PATHS.results_dir, "etf_book_era_grid.json")


def _era_grid_reading(path=None, book=ADMITTED_BOOK):
    """The same gate over the YEAR axis (r1870).

    The block grid closed with its own limit: 25 rows are 25 views of one price series. This
    face asks the same question at the scale a reader actually chooses -- "do I start this
    book this year or next" -- and prints, per ruler, how far one YEAR of start moves it
    next to the one-BAR step the block grid published. Copied verbatim, never re-derived.
    """
    p = path or ERA_GRID_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    if d.get("book") != book:
        return None
    rows = d.get("start_rows") or []
    if not rows:
        return None
    res = d.get("resolution") or {}
    money = d.get("money") or {}
    return {
        "state": (d.get("adjudication") or {}).get("state"),
        "anchors": len(rows),
        "admit": sum(1 for r in rows if r.get("verdict") == "ADMIT"),
        "deny": sum(1 for r in rows if r.get("verdict") == "DENY"),
        "insufficient": sum(1 for r in rows if r.get("verdict") == "INSUFFICIENT"),
        "first": rows[0].get("start"), "last": rows[-1].get("start"),
        "sharpe_min": min([r["oos_sharpe"] for r in rows if r.get("oos_sharpe") is not None]
                          or [None]) if any(r.get("oos_sharpe") is not None for r in rows)
        else None,
        "sharpe_max": max([r["oos_sharpe"] for r in rows if r.get("oos_sharpe") is not None]
                          or [None]) if any(r.get("oos_sharpe") is not None for r in rows)
        else None,
        "S1": res.get("S1_oos_sharpe") or {}, "A1": res.get("A1_cagr_after_cost") or {},
        "eras": money.get("eras") or [], "money_sum_pct": money.get("sum_pct"),
        "money_base": money.get("base_anchor"),
        # r1870: the page prints "the gate's out-of-sample window is fixed at <day>" -- the
        # day has to come off this face, not off a literal typed into the page.
        "oos_start": (d.get("gate_lines_imported") or {}).get("oos_start"),
        "evidence_cutoff": d.get("evidence_cutoff"), "asof": d.get("asof"),
        "cross_face_disagreements": len(
            (d.get("cross_face_vs_start_grid") or {}).get("disagreements") or []),
        "path": "results/etf_book_era_grid.json",
        "producer": "scripts/etf_book_era_grid.py"}


def _era_grid_md(e):
    """Print the year-axis reading under the bar-axis one."""
    if not e:
        return ["  - **年代轴这一轮没有读数**：`results/etf_book_era_grid.json` 缺或读不出。"
                "缺这一行不等于「换个年代开场也一样」——上面那段只量了一根 bar 的距离。"]
    L = ["  - **年代轴（%s 个年度锚：%s … %s，不是一根 bar 的 25 个视图）**："
         "%s 过 / %s 拒 / %s 读不出（算到 %s，asof %s）"
         % (e.get("anchors"), e.get("first"), e.get("last"), e.get("admit"),
            e.get("deny"), e.get("insufficient"), e.get("evidence_cutoff") or "未注明",
            e.get("asof") or "未知")]
    used = set()
    for key, unit, fmt in (("S1", "夏普", "%.4f"), ("A1", "成本后年化", "%.2fpp")):
        r = e.get(key) or {}
        if r.get("one_year_step_median") is None:
            L.append("    - %s：这一轮读不出年代步长" % unit)
            continue
        if not r.get("readable"):
            L.append("    - %s：一年起点移动 %.4f，但**没有一跳步长可比**（起点网格面缺或读不出）"
                     "——两个尺度在这一轮无法对读。" % (unit, float(r["one_year_step_median"])))
            continue
        used.add(key)
        L.append("    - %s：**一年起点只值 %.2f 根 bar 的步长**（一年移动 %.4f，一跳 %.4f）"
                 % (unit, float(r["years_per_bar_step"]),
                    float(r["one_year_step_median"]), float(r["one_bar_step_median"])))
    L.append("    - 读法：起点挪一年与挪一根 bar 走的是同一个量级，所以「哪年开场」不是这个"
             "判词的来源；它来自这本书本身，不来自日历。")
    if e.get("sharpe_min") is not None and e.get("sharpe_max") is not None:
        L.append("    - 同一条尺在 11 个年度锚上的范围：夏普 %.4f ~ %.4f"
                 % (float(e["sharpe_min"]), float(e["sharpe_max"])))
    eras = [x for x in (e.get("eras") or []) if x.get("share_of_sum") is not None]
    if eras:
        L.append("    - **钱来自哪个年代**（从 %s 这条净值曲线逐年读出，逐年净收益相加、末年"
                 "未完不年化）：%s"
                 % (e.get("money_base") or "最早锚",
                    " / ".join("%s %.1f%%" % (x.get("era"), float(x["share_of_sum"]) * 100.0)
                               for x in eras)))
        losers = [x for x in eras if (x.get("worst_year_pct") or 0) < 0]
        if losers:
            L.append("      - 各年代里最差的一年：%s —— 判词各年代都过，但这些亏损年是真实发生过的"
                     % "、".join("%s %.2fpp" % (x.get("era"), float(x["worst_year_pct"]))
                                for x in losers))
    L.append("    - 边界：闸的样本外窗口固定在 2024-01-01，往前挪锚只加**样本内暖机**、不多"
             "一份样本外证据；成员是今天的名单（幸存者+今日波动分类），2015 锚=今天的名单倒推"
             "回 2015，不是 2015 年的 ETF 菜单。")
    if e.get("cross_face_disagreements"):
        L.append("    - **与起点网格面对不上（%d 处）**：同一个起点被两套定价，先查引擎面，"
                 "别用这一段。" % e["cross_face_disagreements"])
    L.append("    - 出处：`%s`（生产者 `%s`，判词与聚合直接调用相位面/年门的函数；本页只读）"
             % (e.get("path"), e.get("producer")))
    return L


ERA_CAPACITY_PATH = os.path.join(PATHS.results_dir, "etf_book_era_capacity.json")


def _era_capacity_reading(path=None):
    """K1 priced on every year's own bar (r1871) -- copied off its own face, never redone.

    The gate's capacity line is read on TODAY's picks against TODAY's ADV, so neither the
    sheet nor the page could say what 1,000,000 CNY would have meant in 2015. This reader
    passes through the verdict, the two ends and the multiple; a missing face returns None
    so the section prints "no reading" instead of a small panel.
    """
    p = path or ERA_CAPACITY_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    s = d.get("summary") or {}
    latest = d.get("latest") or {}
    if not s.get("n_years_measured"):
        return None
    return {"verdict": s.get("verdict"), "lens": s.get("lens_label"),
            "lens_cny": s.get("lens_cny"), "line_pct": s.get("line_pct"),
            "n_years_measured": s.get("n_years_measured"), "n_admit": s.get("n_admit"),
            "first_admit_year": s.get("first_admit_year"),
            "last_refuse_year": s.get("last_refuse_year"),
            "capacity_multiple": s.get("capacity_multiple"),
            "capacity_multiple_years": s.get("capacity_multiple_years"),
            "reproduces_published": s.get("reproduces_published"),
            "earliest": {"year": s.get("earliest_measured_year"),
                         "reading_pct": s.get("earliest_reading_pct"),
                         "capacity_cny": s.get("earliest_capacity_cny")},
            "latest": {"bar": latest.get("anchor"),
                       "reading_pct": latest.get("reading_pct"),
                       "capacity_cny": latest.get("capital_where_at_line_cny"),
                       "admits": latest.get("admit_at_lens"),
                       "binding": latest.get("binding")},
            "evidence_cutoff": d.get("evidence_cutoff"),
            "asof": (d.get("generated") or "")[:19],
            "path": "results/etf_book_era_capacity.json",
            "producer": "scripts/etf_book_era_capacity.py"}


def _era_capacity_md(c):
    """One line: when the lens started fitting, and what it is worth today."""
    if not c:
        return ["  - **容量按年代这一轮没有读数**：`results/etf_book_era_capacity.json` 缺或"
                "读不出。缺这一行不等于「哪年都装得下 100 万」——K1 只量了今天这一根 bar。"]
    L = []
    n, k = c.get("n_years_measured"), c.get("n_admit")
    lens = c.get("lens") or "?"
    L.append("    - **容量按年代（K1 放到每一年自己的盘口上读）**：%s 这条线在 %s 个年度锚里"
             "%s 年装得下 %s，判词 `%s`" % (("%s%%" % c.get("line_pct")), n, k, lens,
                                          c.get("verdict")))
    e, t = c.get("earliest") or {}, c.get("latest") or {}
    if e.get("capacity_cny") and t.get("capacity_cny"):
        L.append("      - 同样五个席位、同样 1%% 线：**%s 年只装得下 %s 元**（%s%% 已占满），"
                 "**%s 这根 bar 装 %s 元**（%s%%）——%s 倍%s"
                 % (e.get("year"), "{:,}".format(int(e["capacity_cny"])),
                    e.get("reading_pct"), t.get("bar"),
                    "{:,}".format(int(t["capacity_cny"])), t.get("reading_pct"),
                    ("%.2f" % c["capacity_multiple"]) if c.get("capacity_multiple") else "?",
                    ("（%s→%s）" % tuple(c["capacity_multiple_years"])
                     if c.get("capacity_multiple_years") else "")))
    if c.get("verdict") == "LINE_CROSSED_INSIDE_THE_WINDOW":
        L.append("      - 读法：**%s 年起这条线才装得下 %s，%s 年是最后一个装不下的年份**"
                 "——同一本书、同一套规则，翻面的是市场深度不是判词。"
                 % (c.get("first_admit_year"), lens, c.get("last_refuse_year")))
    elif c.get("verdict") == "BELOW_LINE_IN_EVERY_YEAR":
        L.append("      - 读法：**每个年度锚都装不下 %s** —— 这不是今天的运气，是这本书的"
                 "容量事实。" % lens)
    bw = (t.get("binding") or "-")
    if t.get("capacity_cny") and c.get("lens_cny"):
        margin = float(t["capacity_cny"]) / float(c["lens_cny"])
        L.append("      - 今天（%s）距线：装得下 %s 的 %.3f 倍（%s 元对 %s 元，最紧的席位 %s）"
                 % (t.get("bar") or "未注明日期", lens, margin,
                    "{:,}".format(int(t["capacity_cny"])),
                    "{:,}".format(int(c["lens_cny"])), bw))
    if c.get("reproduces_published") is False:
        L.append("      - **复现对不上**：这张面今天这根 bar 的读数与年闸发布值不同——"
                 "先修面，别把上面几条当事。")
    L.append("      - 边界：每一年都用**今天的名单**倒推（幸存者偏差），ADV 是该年自己的"
             "20 根中位；算到 %s，面生成于 %s。出处 `%s`（生产者 `%s`，本页只读）"
             % (c.get("evidence_cutoff") or "未注明", c.get("asof") or "未知",
                c.get("path"), c.get("producer")))
    return L


SIZE_LADDER_PATH = os.path.join(PATHS.results_dir, "etf_book_capacity_shortfall.json")


def _size_ladder_reading(path=None):
    """What the same book costs at 1M/3M/10M/30M (r1878) -- read off its face, never redone.

    The era reader above answers "could this book hold 1,000,000 in 2015". It cannot
    answer "and what about 10,000,000 today", because the scale ladder lives on a
    different face. Missing face returns None so the section says it has no reading
    instead of quietly printing rung 1 twice.
    """
    p = path or SIZE_LADDER_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    lad = d.get("ladder") or {}
    rungs = lad.get("rungs") or []
    if not rungs:
        return None
    reading = lad.get("reading") or {}
    rows = []
    for r in rungs:
        st = r.get("stats") or {}
        dp = r.get("deployed") or {}
        rows.append({"lens_cny": r.get("lens_cny"),
                     "cagr": st.get("cagr"), "sharpe": st.get("sharpe"),
                     "maxdd": st.get("maxdd"), "mean_f": dp.get("mean_f"),
                     "share_below_1": dp.get("share_below_1"),
                     "cagr_cost_pp": r.get("cagr_cost_pp"),
                     "verdict": r.get("verdict")})
    return {"shape": reading.get("shape"),
            "first_pp": reading.get("first_pp"),
            "last_pp": reading.get("last_pp"),
            "span_pp": reading.get("span_pp"),
            "multiples": lad.get("multiples"),
            "rows": rows,
            "frozen": lad.get("frozen"),
            "evidence_cutoff": d.get("evidence_cutoff"),
            "asof": (d.get("generated") or "")[:19],
            "generated": d.get("generated"),
            "path": "results/etf_book_capacity_shortfall.json",
            "producer": "scripts/etf_book_capacity_shortfall.py"}


def _size_ladder_md(c):
    """One block: the price of money, rung by rung, with the trip that wrote it."""
    if not c:
        return ["  - **规模阶梯这一轮没有读数**：`results/etf_book_capacity_shortfall.json`"
                " 缺或读不出。缺这一行不等于「钱多钱少一个价」。"]
    L = []
    shape = c.get("shape") or "?"
    L.append("  - **装得下的价格（同一本书、同一规则，只把镜头换成 %s）**：判词 `%s`"
             "——第一档 %s pp，最后一档 %s pp，跨度 %s pp"
             % (" / ".join("%g万" % (float(r["lens_cny"]) / 10000.0)
                           for r in (c.get("rows") or [])
                           if r.get("lens_cny") is not None),
                shape,
                ("%+.2f" % float(c["first_pp"])) if c.get("first_pp") is not None else "?",
                ("%+.2f" % float(c["last_pp"])) if c.get("last_pp") is not None else "?",
                ("%+.2f" % float(c["span_pp"])) if c.get("span_pp") is not None else "?"))
    for r in (c.get("rows") or []):
        lens = r.get("lens_cny")
        if lens is None:
            continue
        _wan = float(lens) / 10000.0
        L.append("    - **%s 万** → 年化 %s%%、夏普 %s、回撤 %s%%；成本 %s pp/年，"
                 "平均只装进 %s%% 的钱"
                 % (("%g" % _wan),
                    ("%.2f" % (100.0 * float(r["cagr"]))) if r.get("cagr") is not None else "?",
                    ("%.3f" % float(r["sharpe"])) if r.get("sharpe") is not None else "?",
                    ("%.2f" % (100.0 * float(r["maxdd"]))) if r.get("maxdd") is not None else "?",
                    ("%+.2f" % float(r["cagr_cost_pp"])) if r.get("cagr_cost_pp") is not None else "?",
                    ("%.1f" % (100.0 * float(r["mean_f"]))) if r.get("mean_f") is not None else "?"))
    L.append("    - 读法：钱越多回撤越小不是更安全，是**大部分钱根本没进场**（没成交就持"
             "现金、0% 收益）——这一栏量的是容量，不是风险。")
    L.append("    - 边界：档位在读数前冻结（%s）；第一档就是闸自己的镜头，逐位复现 arms.B。"
             "算到 %s，面生成于 %s。出处 `%s`（生产者 `%s`，本页只读）"
             % (c.get("frozen") or "未注明", c.get("evidence_cutoff") or "未注明",
                c.get("asof") or "未知", c.get("path"), c.get("producer")))
    return L


TARGET_PRICE_PATH = os.path.join(PATHS.results_dir, "etf_book_target_price.json")


def _cny_cell(v):
    """CNY without inventing precision: whole yuan, thousands separated, '?' when absent."""
    if v is None:
        return "?"
    return "{:,.0f}".format(float(v))


def _precision_wait_reading(path=None):
    """What a sharper ruler would cost in time (r1891 face, printed from r1892).

    r1891 priced the 5pp target: the book would have to run 13.55 more years to earn that
    precision, and the wait itself costs thousands of times whatever the precision could
    save. This sheet cannot re-derive that without re-running the whole seat-MDE
    machinery, so the section copies the verdict off its face. A missing face returns None
    so the section prints "no reading" instead of implying the judgement is settled.
    """
    p = path or TARGET_PRICE_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    v = d.get("verdict") or {}
    if not v.get("verdict"):
        return None
    rule = d.get("rule") or {}
    return {"verdict": v.get("verdict"),
            "target_pp": v.get("target_pp"),
            "wait_years": v.get("wait_years"),
            "forgo_cny": v.get("forgo_cny"),
            "avoided_cny": v.get("avoided_cny"),
            "ratio": v.get("ratio"),
            "p_star": v.get("p_star"),
            "p_star_above_one": v.get("p_star_above_one"),
            "mde80_now_pp": rule.get("mde80_now_pp"),
            "sentence": d.get("sentence"),
            "evidence_cutoff": d.get("evidence_cutoff"),
            "generated": d.get("generated"),
            "path": "results/etf_book_target_price.json",
            "producer": "scripts/etf_book_target_price.py"}


def _precision_wait_md(c):
    """One block: what waiting for a sharper ruler would buy, and what it costs to wait."""
    if not c:
        return ["- **精度这一轮没有读数**：`results/etf_book_target_price.json` 缺或读不出。"
                "缺这一行不等于「等下去不用付钱」。"]
    v = c.get("verdict")
    L = []
    if v == "WAITING_COSTS_MORE_THAN_IT_INSURES":
        L.append("- **判决不该等更准的尺子**（判词 `%s`，面到 %s）：把尺子从 %s pp 压到 "
                 "%s pp 要再等 %.2f 年，等掉 %s 元（每百万），省下的只有 %s 元——差 %s 倍。"
                 % (v, c.get("evidence_cutoff") or "未注明",
                    ("%.2f" % float(c["mde80_now_pp"])) if c.get("mde80_now_pp") is not None else "?",
                    ("%.1f" % float(c["target_pp"])) if c.get("target_pp") is not None else "?",
                    float(c.get("wait_years") or 0.0),
                    _cny_cell(c.get("forgo_cny")), _cny_cell(c.get("avoided_cny")),
                    ("%.0f" % float(c["ratio"])) if c.get("ratio") is not None else "?"))
        if c.get("p_star") is not None:
            L.append("  - 等要划算，需要「这本书没有 edge」的概率高过 %.2f；概率最多 1.00，"
                     "所以这条路在任何概率下都不划算。" % float(c["p_star"]))
    elif v == "WAITING_IS_CHEAPER":
        L.append("- **等下去比现在判便宜**（判词 `%s`，面到 %s）：等 %.2f 年换 %s pp 精度，"
                 "等掉 %s 元，省下 %s 元。"
                 % (v, c.get("evidence_cutoff") or "未注明", float(c.get("wait_years") or 0.0),
                    ("%.1f" % float(c["target_pp"])) if c.get("target_pp") is not None else "?",
                    _cny_cell(c.get("forgo_cny")), _cny_cell(c.get("avoided_cny"))))
    else:
        L.append("- **精度标价面判词 `%s`**（只报数，不解释；面到 %s）"
                 % (v or "?", c.get("evidence_cutoff") or "未注明"))
    if c.get("sentence"):
        L.append("  - 原句：%s" % c["sentence"])
    L.append("  - 出处：`%s`（生产者 `%s`，%s 产出）"
             % (c.get("path"), c.get("producer"), (c.get("generated") or "?")[:19]))
    return L


DEPLOY_PRICE_PATH = os.path.join(PATHS.results_dir, "etf_book_deploy_price.json")


def _deploy_price_reading(path=None):
    """The other half of the wait question: what deploying now costs if the edge is zero (r1912).

    r1892 printed why waiting is expensive; a reader could still ask "and what am I buying
    instead?" -- the answer is two prices on one lens: the wait's own yearly fee, and the
    book's realised cost leg when the edge is exactly zero. Missing face returns None so
    the section says it has no reading rather than implying the trade is free.
    """
    p = path or DEPLOY_PRICE_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    v = d.get("verdict") or {}
    if not v.get("verdict"):
        return None
    return {"verdict": v.get("verdict"),
            "select_ann_pp": v.get("select_ann_pp"),
            "select_se_pp": v.get("select_se_pp"),
            "lower95_pp": v.get("lower95_pp"),
            "lower95_positive": v.get("lower95_positive"),
            "zero_edge_yearly_loss_cny": v.get("zero_edge_yearly_loss_cny"),
            "tail_yearly_loss_cny": v.get("tail_yearly_loss_cny"),
            "wait_yearly_cny": v.get("wait_yearly_cny"),
            "wait_total_cny": v.get("wait_total_cny"),
            "wait_years": v.get("wait_years"),
            "ratio_wait_over_worst": v.get("ratio_wait_over_worst"),
            "ratio_wait_over_tail": v.get("ratio_wait_over_tail"),
            "sentence": d.get("sentence"),
            # r1913: the lens the two fees are priced on. The sizing block scales them to
            # this sheet's own risk leg, so the divisor has to travel with the numbers --
            # a hard-coded 1,000,000 here would be a second implementation of the ruler.
            "lens_cny": (d.get("rule") or {}).get("lens_cny"),
            "evidence_cutoff": d.get("evidence_cutoff"),
            "generated": d.get("generated"),
            "path": "results/etf_book_deploy_price.json",
            "producer": "scripts/etf_book_deploy_price.py"}


def _deploy_price_md(c):
    """One block: what the alternative to waiting actually costs, at its own worst case."""
    if not c:
        return ["- **现在部署的价格这一轮没有读数**：`results/etf_book_deploy_price.json` 缺或"
                "读不出。缺这一行不等于「不等就不用付钱」。"]
    v = c.get("verdict")
    L = []
    if v == "WAITING_IS_THE_EXPENSIVE_INSURANCE":
        L.append("- **判词不该等更准的尺子，替代方案在这里付账**（判词 `%s`，面到 %s）："
                 "现在就下单，最硬的年损失是 edge 恰好为零时的成本腿 %s 元（每百万）；"
                 "等的年费是 %s 元——**%.1f 倍**。"
                 % (v, c.get("evidence_cutoff") or "未注明",
                    _cny_cell(c.get("zero_edge_yearly_loss_cny")),
                    _cny_cell(c.get("wait_yearly_cny")),
                    float(c.get("ratio_wait_over_worst") or 0.0)))
        if c.get("ratio_wait_over_tail") is not None:
            L.append("  - 也仍贵过这把尺子分不清的量级：edge=0 时 95%% 下界是每年 %s 元，"
                     "等的年费是它的 %.1f 倍。" % (
                         _cny_cell(c.get("tail_yearly_loss_cny")),
                         float(c["ratio_wait_over_tail"])))
        if c.get("lower95_positive"):
            L.append("  - **读数本身的下界是正的**：选股腿 %.2fpp、标准误 %.2fpp，95%% 单边下界 "
                     "%+.2fpp —— 等的保险买的是一个在这把尺子上看不见的尾部。"
                     % (float(c.get("select_ann_pp") or 0.0), float(c.get("select_se_pp") or 0.0),
                        float(c.get("lower95_pp") or 0.0)))
    elif v == "WAITING_IS_THE_CHEAPER_INSURANCE":
        L.append("- **等更准的尺子比现在下单便宜**（判词 `%s`，面到 %s）：等的年费 %s 元，"
                 "edge 为零时的年损失 %s 元。"
                 % (v, c.get("evidence_cutoff") or "未注明",
                    _cny_cell(c.get("wait_yearly_cny")),
                    _cny_cell(c.get("zero_edge_yearly_loss_cny"))))
    else:
        L.append("- **部署价判词 `%s`**（只报数，不解释；面到 %s）"
                 % (v or "?", c.get("evidence_cutoff") or "未注明"))
    if c.get("sentence"):
        L.append("  - 原句：%s" % c["sentence"])
    L.append("  - 出处：`%s`（生产者 `%s`，%s 产出）"
             % (c.get("path"), c.get("producer"), (c.get("generated") or "?")[:19]))
    return L


def _deploy_scale_md(c, pb, cash=None):
    """r1913: the two yearly fees reach the block that decides how much this sheet buys.

    r1912 priced deploying-now against waiting on the ruler's own lens (per 1,000,000).
    The sizing block is where a reader learns how much capital this ticket actually moves,
    and nothing there said what those two fees are at THAT size -- so the only way to read
    them together was to spot the lens and divide by hand, which is how a 43.5% book carries
    a 9.8x ratio and still cannot see its own number. Same reading, one multiplication, and
    the divisor travels with the face instead of being re-typed here.

    r1914: the zero-edge number is a COST, and the book's other leg pays interest. Printed
    alone, "pays 6,055 a year when the edge is zero" reads as a 6,055 annual loss. The cash
    leg's own carry is a separate published face; this block hands the reader both numbers
    and their difference instead of letting the cost line stand for the net.
    """
    L = ["", "### 这笔等待费换算到本单（r1913）"]
    book = (pb or {}).get("ordered_book_cny")
    lens = (c or {}).get("lens_cny")
    if not c:
        return L + ["- **本单规模上的这一栏没有读数**：`results/etf_book_deploy_price.json` 缺或"
                    "读不出。缺这一行不等于「按本单规模算，等待是免费的」。"]
    if book is None:
        return L + ["- **本单风险腿读不出**，所以不换算：面给的是每 %s 元的两个年费，没有本单"
                    "自己的腿就没有它的份额。" % _cny_cell(lens)]
    if not lens:
        return L + ["- **那把尺子的镜头大小读不出**（面上 `rule.lens_cny` 缺），所以不换算："
                    "没有除数就把年费乘上本单的腿，是编一个数。"]
    share = float(book) / float(lens)
    zero = float(c.get("zero_edge_yearly_loss_cny") or 0.0) * share
    wait = float(c.get("wait_yearly_cny") or 0.0) * share
    L.append("- 本单风险腿 ¥%s，是那把尺子镜头（¥%s）的 %.2f%%：edge 恰好为零时，本单每年付 "
             "**%s 元**；同样 %.2f%% 的份额下，等 %.1f 年换更准的尺子每年要付 **%s 元**。"
             % (_cny_cell(book), _cny_cell(lens), share * 100.0, _cny_cell(zero),
                share * 100.0, float(c.get("wait_years") or 0.0), _cny_cell(wait)))
    if c.get("ratio_wait_over_worst") is not None:
        L.append("  - 两个绝对值都随本单规模变小，**倍率不变**：仍是 %.1f 倍（面上那对数的商，"
                 "本单只是把它各乘了 %.4f）。"
                 % (float(c["ratio_wait_over_worst"]), share))
    L.append("  - 口径：这两个数 = 面上「每 %s 元」的年费 × 本单风险腿 / %s；它们与票面自己的"
             "成本腿（每边 13.041bp × 换手）不是同一个量，不相加，也不互相校验。"
             % (_cny_cell(lens), _cny_cell(lens)))
    L.append("  - 出处：`%s`（生产者 `%s`，%s 产出；这一节只读该面，不重算它的判词）"
             % (c.get("path"), c.get("producer"), (c.get("generated") or "?")[:19]))
    L += _zero_edge_net_md(cash, zero)
    return L


def zero_edge_net(cm, cost):
    """The zero-edge figure as a subtraction, not a cost (r1914, one reading since r1915).

    The deploy-vs-wait face prices the cost leg on the ruler's own 1,000,000 lens; the cash
    leg prices interest on THIS book's cash.  Printing either number alone turns a
    subtraction term into a loss ("pays 6,055 a year when the edge is zero"), and the two
    legs also disagree about which number is gross: the repo quote is gross, what the book
    keeps is net of that leg's own rolls (r1245).  This is the one implementation of the
    subtraction; the ORDER sheet and the CEO page both read it and neither prints its own.
    """
    out = {"available": False, "why": "",
           "cost_cny": None if cost is None else float(cost),
           "cash_amount_cny": None, "gross_annual_cny": None, "fee_cny": None,
           "net_annual_cny": None, "net_minus_cost_cny": None,
           "gross_minus_cost_cny": None, "mean_net_cny": None,
           "mean_net_minus_cost_cny": None, "spot_date": None, "spot_pct": None,
           "quotes": None, "fee_bp_per_roll": None, "rolls_per_year": None,
           "verdict_cash": None}
    if not cm or cm.get("verdict") == "CANNOT_PRICE" or not cm.get("spot"):
        out["why"] = "cash face missing or cannot price"
        return out
    spot = cm.get("spot") or {}
    gross = spot.get("annual_cny")
    net = spot.get("net_annual_cny")
    if gross is None:
        out["why"] = "cash quote unreadable"
        return out
    out.update({"cash_amount_cny": cm.get("cash_amount_cny"),
                "gross_annual_cny": gross, "fee_cny": cm.get("fee_cny_per_year"),
                "net_annual_cny": net, "spot_date": spot.get("date"),
                "spot_pct": spot.get("pct"), "quotes": spot.get("quotes"),
                "fee_bp_per_roll": cm.get("fee_bp_per_roll"),
                "rolls_per_year": cm.get("rolls_per_year"),
                "verdict_cash": cm.get("verdict")})
    if net is not None and cost is not None:
        out["available"] = True
        out["net_minus_cost_cny"] = round(float(net) - float(cost), 2)
        out["gross_minus_cost_cny"] = round(float(gross) - float(cost), 2)
    mt = (cm.get("mean_tail") or {}).get("net_annual_cny")
    if mt is not None:
        out["mean_net_cny"] = float(mt)
        if cost is not None:
            out["mean_net_minus_cost_cny"] = round(float(mt) - float(cost), 2)
    return out


def _zero_edge_net_md(cm, cost):
    """What the zero-edge cost leaves after the cash leg pays for its own rolls (r1914).

    The line above is a cost.  56.5% of this ticket sits in GC001 and earns interest every
    session, so "when the edge is zero this book pays 6,052 a year" reads as a 6,052 loss --
    wrong on both sides of the subtraction, and wrong twice over in the flattering direction:
    the repo leg pays a commission of its own (243 rolls x 0.1bp on this book), and the gross
    quote is what a reader multiplies by hand.

    The cash section below (r1245) already prices this exact cash at the gross quote, at its
    own trailing mean, at the ledger window, and NET of those rolls.  This block reads those
    numbers instead of computing a second version of them -- one money, one implementation,
    and the two blocks cannot disagree.
    """
    z = zero_edge_net(cm, cost)
    if z["why"] == "cash quote unreadable":
        return ["", "- **零 edge 的净额这一轮算不出**：现金腿的报价读不出来。"]
    if z["gross_annual_cny"] is None:
        return ["", "- **零 edge 的净额这一轮算不出**：本单自己的现金腿读数（下一节 r1245）"
                    "缺或不可定价。缺这一行不等于「现金腿不挣钱」，也不等于「零 edge 一定亏」"
                    "——上面那个成本数仍然只是成本，不是净损。"]

    def _fmt(v):
        return _cny_cell(v) if v is not None else "读不出"

    gross, net, fee = z["gross_annual_cny"], z["net_annual_cny"], z["fee_cny"]
    rolls = z["rolls_per_year"]
    L = ["", "- **上面那个成本要和现金腿的入账利息相减，才是零 edge 的净额**：这 %s 元的现金"
         "按 %s 报价 %.2f%% 毛算每年 %s 元；这条腿自己也要付佣金——一年滚 %s 次、每次 "
         "%s bp，约 %s 元，所以**入账**是 %s 元。"
         % (_fmt(z["cash_amount_cny"]), z["spot_date"] or "?",
            float(z["spot_pct"] or 0.0),
            _fmt(gross), rolls if rolls is not None else "?",
            ("%g" % float(z["fee_bp_per_roll"])) if z["fee_bp_per_roll"] is not None
            else "?", _fmt(fee), _fmt(net))]
    if z["available"]:
        L.append("  - 一对：入账 %s 元 − 交易成本 %s 元 = **%+.0f 元/年**。用**毛**数（%s 元）去抵"
                 "成本会把它读成 %+.0f —— 差的那 %s 元就是现金腿自己的佣金，不是利率差。"
                 % (_fmt(net), _fmt(z["cost_cny"]), z["net_minus_cost_cny"], _fmt(gross),
                    z["gross_minus_cost_cny"], _fmt(fee)))
        if z["mean_net_minus_cost_cny"] is not None:
            L.append("  - 一天的报价不作数：同样这笔现金按近 %s 个报价的均值、扣同样的佣金是 %s 元，"
                     "净额 %+.0f 元/年（利率判定 %s）。"
                     % (z["quotes"] or "?", _fmt(z["mean_net_cny"]),
                        z["mean_net_minus_cost_cny"], z["verdict_cash"] or "?"))
    L.append("  - 口径：这些利息是**下一节 r1245 那一块钱的同一份读数**，不是第二个来源；"
             "仓位一动（风险腿/现金分割变了）这一行就要跟着重算，与上面成本腿不相加校验。")
    return L


ENTRY_PRICE_PATH = os.path.join(PATHS.results_dir, "etf_book_entry_price.json")


def _entry_price_reading(path=None):
    """How small an account has to be before the per-ticket minimum IS the cost model (r1882).

    The lot floor (r1813) only answers "can each leg buy one lot". The broker charges
    CNY 5 per ticket, and below roughly a quarter million that minimum is the whole
    difference between the book's 13.041bp model and what the account really pays. The
    curve lives on its own face; this reader copies it instead of dividing here.
    """
    p = path or ENTRY_PRICE_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    rungs = d.get("rungs") or []
    if not rungs:
        return None
    rows = []
    for r in rungs:
        rows.append({"capital_cny": r.get("capital_cny"),
                     "side_cost_bp": r.get("side_cost_bp"),
                     "annual_pct": r.get("annual_cost_pct_ceiling"),
                     "legs_paying_floor": r.get("legs_paying_floor"),
                     "legs_total": r.get("legs_total")})
    ce = d.get("clean_entry")
    ce_cny = ce.get("all_legs_above_min_commission_cny") if isinstance(ce, dict) else ce
    ce_sym = ce.get("binding_symbol") if isinstance(ce, dict) else None
    return {"verdict": d.get("verdict"),
            "lot_floor_cny": d.get("lot_floor_cny"),
            "lot_floor_binding_symbol": d.get("lot_floor_binding_symbol"),
            "clean_entry_cny": ce_cny,
            "clean_entry_binding_symbol": ce_sym,
            "tolerable_entry_cny": d.get("tolerable_entry_cny"),
            "model_side_bp": (d.get("calibers") or {}).get("model_side_bp"),
            "rows": rows,
            "evidence_cutoff": d.get("evidence_cutoff"),
            "asof": (d.get("generated") or "")[:19],
            "generated": d.get("generated"),
            "path": "results/etf_book_entry_price.json",
            "producer": "scripts/etf_book_entry_price.py"}


def _entry_price_md(c):
    """One block: the account size at which the CNY 5 ticket minimum stops being the model."""
    if not c:
        return ["  - **入门价这一轮没有读数**：`results/etf_book_entry_price.json` 缺或读不出。"
                "缺这一行不等于「账户多大都一个成本」。"]
    rows = [r for r in (c.get("rows") or []) if r.get("capital_cny") is not None]
    if not rows:
        return ["  - **入门价这一轮没有读数**：面上没有一档资本。"
                "缺这一行不等于「账户多大都一个成本」。"]
    rows.sort(key=lambda r: float(r["capital_cny"]))
    model = c.get("model_side_bp")
    lot = c.get("lot_floor_cny")
    clean = c.get("clean_entry_cny")
    tolr = c.get("tolerable_entry_cny")
    head = "  - **入门价：账户多大才不亏在每张单的固定费上（r1882）**"
    if c.get("verdict"):
        head += "：判词 `%s`" % c["verdict"]
    if lot is not None and clean is not None and float(lot) > 0:
        head += ("——一手门槛 **￥%s**（约束腿 %s）只保证「每条腿买得起一手」，"
                 "干净门槛 **￥%s**（%.1f 倍）才是「没有一条腿在付最低佣金」"
                 % (format(float(lot), ",.0f"), c.get("lot_floor_binding_symbol") or "?",
                    format(float(clean), ",.0f"),
                    float(clean) / float(lot)))
    if tolr is not None:
        head += "；宽裕门槛 ￥%s（超出模型不超过 1bp）" % format(float(tolr), ",.0f")
    L = [head + "。"]
    for r in rows:
        cap = float(r["capital_cny"])
        bp = r.get("side_cost_bp")
        seg = "    - **￥%s** → 单边 %s bp" % (format(cap, ",.0f"),
                                              ("%.2f" % float(bp)) if bp is not None else "?")
        if model is not None and bp is not None:
            seg += "（模型 %.3f bp，%+.2f）" % (float(model), float(bp) - float(model))
        n_floor = r.get("legs_paying_floor") or 0
        if n_floor:
            seg += "，%d/%s 条腿在付 5 元最低佣金" % (n_floor, r.get("legs_total") or "?")
        else:
            seg += "，没有一条腿付最低佣金"
        ann = r.get("annual_pct")
        if ann is not None:
            seg += "；按整本换手折一年 **%.2f%% 本金**" % float(ann)
        L.append(seg)
    L.append("    - 读法：这一栏量的是**固定费占本金的比例**——不是税、不是滑点；账户再小一档，"
             "多付的不是费率而是每张单那 5 元。整手凑数只会多留现金，不加价。")
    L.append("    - 边界：佣金与最低费取自 `knowledge/rules.py`（CN-C3，5.000 元/单）；"
             "算到 %s，面生成于 %s。出处 `%s`（生产者 `%s`，本页只读）"
             % (c.get("evidence_cutoff") or "未注明", c.get("asof") or "未知",
                c.get("path"), c.get("producer")))
    return L


def _phase_reading(path=None, book=ADMITTED_BOOK):
    """The same book judged over five decision phases -- the other half of the admission.

    r1572: the year gate judges ONE start date. Shifted by a week at a time the same book
    reads 71.08/79.46/79.58/79.82/... (median 78.39%, spread 8.09pp). A single-phase ADMIT
    whose distance to the line is 0.05pp is therefore not an admission -- it is one draw
    from a distribution the other face already measured. Both readings are published; the
    sheet must not print one without the other.
    """
    p = path or PHASE_GATE_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    s = (d.get("summary") or {}).get(book)
    if not s:
        return None
    return {"asof": d.get("asof"), "state": s.get("state"),
            "median_top2_share": s.get("median_top2_share"),
            "spread_pp": s.get("spread_pp"), "margin_pp": s.get("margin_pp"),
            "single_phase_verdict": s.get("single_phase_verdict"),
            # r1570: two adjudications printed side by side are only comparable on the same
            # panel. The phase face publishes the bar it was computed on; without it this
            # reader could only compare as-of clock times.
            "data_last": (d.get("data") or {}).get("last_bar"),
            "path": "results/etf_book_phase_gate.json"}


def admission_read(last_bar=None, path=None, phase=None):
    """Whether the book on this sheet may take NEW capital, copied off the gate's own face.

    r1572: the sheet says what fills at the next open and says nothing about whether the
    book is allowed to hold that money. The verdict (ADMIT / CONDITIONAL /
    CAPACITY_LIMITED / REFUSE) lives in its own JSON with its own as-of date, so a sheet
    printed today can quote a decision computed on an older panel and no reader can tell.
    This reader copies the verdict, the failing check and the gate's data date; it never
    re-adjudicates, and it names the gap when the gate's panel trails the ledger.
    """
    p = path or YEAR_GATE_PATH
    try:
        rel = os.path.relpath(p, BASE).replace("\\", "/")
    except ValueError:      # fixture on another drive (E289): never let the face crash here
        rel = p.replace("\\", "/")
    if not os.path.exists(p):
        return {"readable": False, "path": rel, "why": "no gate face on disk"}
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as exc:                                    # noqa: BLE001
        return {"readable": False, "path": rel, "why": "unreadable: %s" % exc}
    books = d.get("books") or []
    b = next((x for x in books if x.get("book") == ADMITTED_BOOK), None)
    # O-20261114-2325 §二: the gate publishes two verdicts from one file. `decision` carries
    # the three rulers that may refuse capital (OOS Sharpe / after-cost CAGR / capacity at
    # 1% ADV); the legacy yearly block's Y4 top-2-share ruler was demoted to a diagnostic by
    # the signed order. This reader used to look only at the legacy block, so the card told
    # the operator "CONDITIONAL because Y4" while the three reads that do have a veto sat
    # unread in the same JSON -- the operator was being held by a ruler with no veto power.
    dec = d.get("decision") or {}
    dec_book = dec.get("book")
    dec_ok = bool(dec.get("verdict")) and dec_book in (None, "", ADMITTED_BOOK)
    _prior = d.get("prior") or {}
    base = {"readable": True, "path": rel, "asof": d.get("asof"),
            "data_last": (d.get("data") or {}).get("last"),
            "prior_asof": _prior.get("asof"),
            "prior_data_last": _prior.get("data_last"),
            "line": (d.get("gate_rules") or {}).get("top2_share_max"),
            "book": ADMITTED_BOOK, "found": b is not None or dec_ok,
            "caliber": "decision_block" if dec_ok else "legacy_yearly",
            "phase": (phase if phase is not None
                      else (_phase_reading() if path is None else None)),
            "phase_admission": (_phase_admission_reading() if path is None else None),
            "last_bar": last_bar}
    # r1801: the quoted "previous reading" is the one number on this card whose own date is
    # somebody else's. It was copied out as {verdict, top2_share} and both stamps were left
    # behind, so when the gate re-ran the card's prior reading moved (0.7039 -> 0.7084) while
    # the section around it did not -- and the daily-diff face could only file that as a number
    # that moved for no stated reason. The generation of that reading is a run, not a guess:
    # carry its asof + panel bar and a digest over exactly those two (never over the values it
    # produced, which would make every move self-explaining).
    if base["prior_asof"] or base["prior_data_last"]:
        base["prior_identity"] = {
            "asof": base["prior_asof"], "data_last": base["prior_data_last"],
            "digest": hashlib.sha256(
                ("%s|%s|%s" % (base["prior_asof"] or "", base["prior_data_last"] or "",
                               ADMITTED_BOOK)).encode("utf-8")).hexdigest()[:16]}
    if dec_ok:
        base.update({"decision_verdict": dec.get("verdict"),
                     "decision_book": dec_book or ADMITTED_BOOK,
                     "veto_rulers": dec.get("veto_rulers") or [],
                     "diagnostics_no_veto": dec.get("diagnostics_have_no_veto") or [],
                     "decision_checks": dec.get("checks") or {},
                     "failed_checks": dec.get("failed_checks") or [],
                     "reads": dec.get("reads") or {}})
    # r1799: the yearly gate now reads its own concentration line on BOTH execution
    # calibers (r1798, `caliber` block). A card that prints only the decision-bar reading
    # hands the operator a Y4 diagnostic that was measured on a bar the book cannot own --
    # the same "wrong day" defect the A1 ruler already names in its own block.
    _cal = d.get("caliber") or {}
    if _cal.get("verdict"):
        base["concentration_caliber"] = {
            "verdict": _cal.get("verdict"),
            "line_pct": _cal.get("line_top2_share_max_pct"),
            "lag0_pct": ((_cal.get("entry_lag0") or {}).get("top2_share_pct")),
            "lag1_pct": ((_cal.get("entry_lag1") or {}).get("top2_share_pct")),
            "lag0_cagr_pct": ((_cal.get("entry_lag0") or {}).get("cagr_pct")),
            "lag1_cagr_pct": ((_cal.get("entry_lag1") or {}).get("cagr_pct")),
            "lag0_passes": ((_cal.get("entry_lag0") or {}).get("passes")),
            "lag1_passes": ((_cal.get("entry_lag1") or {}).get("passes")),
            "gap_pp": _cal.get("top2_gap_pp"),
            "sentence": _cal.get("sentence")}
    if b is None:
        return base
    checks = b.get("checks") or {}
    m = b.get("year_metrics") or {}
    base.update({
        "verdict": b.get("verdict"),
        "failed": [k for k, v in checks.items() if v is False],
        "checks": checks,
        "top2_share": m.get("top2_share"),
        "top2_share_full_only": m.get("top2_share_full_only"),
        "margin_to_line": b.get("margin_to_line"),
        "prior": b.get("prior"),
        "verdict_changed": b.get("verdict_changed_from_prior"),
        "positive_years": m.get("positive_years"), "years": m.get("years"),
        "median": m.get("median"), "worst": m.get("worst"),
        "capacity_cny": b.get("capacity_cny_1day_5pct"),
        "trails_ledger": (None if not (base["data_last"] and last_bar)
                          else str(base["data_last"]) < str(last_bar)),
    })
    return base


WIDTH_FIT_FILE = os.path.join(PATHS.results_dir, "etf_book_width_fit.json")


def width_escape(ad, path=None):
    """Which width makes the capacity ruler stop refusing -- read off the width table.

    r1318: `_decision_md` printed "K1 不过" and stopped. The width table
    (scripts/etf_book_width_fit.py) has already measured the same score row at 5..20 names
    against the same 1% ADV line, so the operator's real question -- shrink the ticket or
    widen it, and how much fits -- has a one-line answer no sheet printed. This reads that
    face; it never recomputes it, and it refuses to price the wider book's RETURN (a full
    engine run owns that question and the face says so in its own caveats).
    """
    checks = ad.get("decision_checks") or {}
    if checks.get("K1_capacity_1pct_adv") is not False:
        return {"status": "not_needed"}
    p = path or WIDTH_FIT_FILE
    try:
        rel = os.path.relpath(p, BASE).replace("\\", "/")
    except ValueError:      # fixture on another drive (E289), same guard as admission_read
        rel = p.replace("\\", "/")
    if not os.path.exists(p):
        return {"status": "unavailable", "path": rel,
                "why": "width table not on disk -- run scripts/etf_book_width_fit.py"}
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unavailable", "path": rel, "why": "unreadable: %s" % exc}
    s = d.get("summary") or {}
    live = s.get("live_width") or {}
    row = s.get("min_width_row") or {}
    # `fits` is the producer's own verdict; when a face predates that field, fall back to the
    # two numbers it does carry rather than reading an absent key as "no width fits" (a
    # missing field is not a negative finding).
    _fits = row.get("fits")
    if _fits is None and row.get("impact_pct_of_adv") is not None \
            and s.get("line_pct") is not None:
        _fits = float(row["impact_pct_of_adv"]) <= float(s["line_pct"])
    if s.get("verdict") != "MIN_WIDTH_THAT_FITS" or _fits is not True:
        return {"status": "no_width_fits", "path": rel, "bar": s.get("bar"),
                "live_width": live.get("n"),
                "live_impact_pct": live.get("impact_pct_of_adv"),
                "line_pct": s.get("line_pct"),
                "why": "measured widths all miss the line on this bar"}
    return {
        "status": "ok", "path": rel, "bar": s.get("bar"),
        "line_pct": s.get("line_pct"),
        "live_width": live.get("n"), "live_impact_pct": live.get("impact_pct_of_adv"),
        "width": row.get("n"), "impact_pct": row.get("impact_pct_of_adv"),
        "picks": row.get("picks") or live.get("picks") or [],
        "per_name_cny": row.get("per_name_cny"),
        "capital_cny": s.get("capital_cny"),
        "capital_at_line_cny": row.get("capital_at_line_cny"),
        "extra_names": s.get("extra_names"),
        "per_name_drop_cny": s.get("per_name_drop_cny"),
        # Same weakest seat at both widths => the whole drop came from buying less per name,
        # not from moving into a thicker ticket. Printed, never inferred by the reader.
        "same_weakest_seat": (row.get("adv_weakest_sym") == live.get("adv_weakest_sym")),
        "weakest_sym": row.get("adv_weakest_sym"),
        "weakest_adv_cny": row.get("adv_weakest_cny"),
        "caveats": d.get("caveats") or [],
        "sentence": (
            "**K1 不过不是终点，是把宽度调一档**：同一笔 %s 元在 %s 这天的 %s 名票打 "
            "%.4f%% ADV（线 %.2f%%）；加宽到 **%s 名** 落到 %.4f%%，每名从 %s 元降到 "
            "%s 元，该宽度在这一天的容量是 **%s 元**。%s更宽那本书的收益代价见下一行"
            "（生产者 etf_book_width_return，同一张面板）。出处：%s（生产者 "
            "etf_book_width_fit，本页只读）"
            % (format(int(s.get("capital_cny") or 0), ","),
               s.get("bar") or "-", live.get("n"), float(live.get("impact_pct_of_adv") or 0.0),
               float(s.get("line_pct") or 1.0), row.get("n"),
               float(row.get("impact_pct_of_adv") or 0.0),
               format(int(live.get("per_name_cny") or 0), ","),
               format(int(row.get("per_name_cny") or 0), ","),
               format(int(row.get("capital_at_line_cny") or 0), ","),
               ("最弱的席位两个宽度下是同一只（%s，%s 元）——省下的冲击全部来自每名少买，"
                "不是换到了更厚的票。"
                % (row.get("adv_weakest_sym"),
                   format(int(row.get("adv_weakest_cny") or 0), ",")))
               if row.get("adv_weakest_sym") == live.get("adv_weakest_sym") else "",
               rel)
            + ("注意：上面这组数字是**宽度表自己那根 bar 的排名**（%s 名：%s）算出来的，"
               "不等于本票名册；票面自带的 WIDTH-ESCAPE 票按本票**决策日**的排名重算，"
               "两张面口径不同不得相加。"
               % (row.get("n"), "、".join(row.get("picks") or live.get("picks") or []))
               if (row.get("picks") or live.get("picks")) else ""))}


def width_capacity(rank_row, amt, n, capital, line=0.01, bars=20):
    """One width priced on THIS ticket's own ranking -- never on another face's picks.

    Same arithmetic as scripts/etf_book_width_fit.py (per-name = capital / n, ADV = that
    slot's own median over its last `bars` amounts), but the ranking is the caller's. Two
    faces can agree on the bar and still rank different books: the width table ranks the
    panel's LAST bar, a ticket ranks its DECISION bar. On 2026-11-17 those two books shared
    one name out of five, so a capacity number copied across them describes a book nobody
    is holding.
    """
    picks = list(rank_row.dropna().nlargest(int(n)).index)
    advs = {}
    for sym in picks:
        if amt is None or sym not in getattr(amt, "columns", []):
            advs[sym] = None
            continue
        x = amt[sym].tail(bars).dropna()
        med = float(x.median()) if len(x) >= bars else None
        advs[sym] = med if (med is not None and med == med and med > 0) else None
    measured = [(s, a) for s, a in advs.items() if a is not None]
    if not measured:
        return {"n": int(n), "picks": picks, "n_measurable": 0, "adv_weakest_cny": None,
                "adv_weakest_sym": None, "per_name_cny": None,
                "impact_pct_of_adv": None, "fits": None, "capital_at_line_cny": None,
                "unmeasurable": picks}
    weakest_sym, weakest_adv = min(measured, key=lambda kv: kv[1])
    per_name = float(capital) / float(n)
    share = per_name / weakest_adv
    return {"n": int(n), "picks": picks, "n_measurable": len(measured),
            "adv_weakest_cny": round(weakest_adv, 0), "adv_weakest_sym": weakest_sym,
            "per_name_cny": round(per_name, 0),
            "impact_pct_of_adv": round(share * 100.0, 4),
            "fits": bool(share <= float(line)),
            "capital_at_line_cny": round(float(line) * weakest_adv * float(n), 0),
            "unmeasurable": [s for s, a in advs.items() if a is None]}


def _width_capacity_base_md(wc):
    """One line on the operator's page: capacity measured on THIS ticket's own ranking.

    r1318: the admission section quotes the width table, whose ranking is the panel's LAST
    bar. That printed "K1 不过" on a ticket whose own book fits with room to spare -- a
    cross-face difference read as a property of the book. This answers the same question on
    the ranking the ticket actually holds.
    """
    if not wc or not wc.get("widths"):
        return []
    lw = wc.get("live_width") or {}
    fw = wc.get("min_width_row") or {}
    if not lw.get("impact_pct_of_adv"):
        return ["- 本票名册的容量算不出来（ADV 缺失）—— 准入那一行不能当成本票的容量读数。"]
    if fw.get("n") == lw.get("n"):
        return ["- **按本票自己的名册重算**（决策日 %s，%d 名）：单日冲击 %.4f%% ADV，线 %.2f%%"
                " —— 本票自己的宽度就过线，这一天能承载 **%s 元**；准入节引用的宽度表按"
                "面板最后一根 bar 排名，那个 DENY 不是这本书的属性。"
                % (wc.get("decision_bar"), int(lw["n"]),
                   float(lw["impact_pct_of_adv"]), float(wc.get("line_pct") or 1.0),
                   format(int(fw.get("capital_at_line_cny") or 0), ","))]
    return ["- **按本票自己的名册加宽**（决策日 %s）：%d 名 %.4f%% ADV 不过线 → %d 名 "
            "%.4f%%，该宽度容量 **%s 元**（票面见 WIDTH-ESCAPE-%s.md）。"
            % (wc.get("decision_bar"), int(lw["n"]), float(lw["impact_pct_of_adv"]),
               int(fw["n"]), float(fw.get("impact_pct_of_adv") or 0.0),
               format(int(fw.get("capital_at_line_cny") or 0), ","), wc.get("asof"))]


WIDTH_RETURN_FILE = os.path.join(PATHS.results_dir, "etf_book_width_return.json")


def width_return_cost(path=None):
    """The other half of the width decision: what the sixth name costs in annual return.

    r1323: `width_escape` answers "does 1,000,000 fit at six names" and, in its own words,
    refuses to price that wider book. `etf_book_width_return` has since priced exactly that
    pair (5 -> 6 on one engine cell), so the ticket's capacity block can print both halves
    instead of handing the reader a number with no price -- two readers of one number
    otherwise choose differently.

    The face is READ, never re-derived: its cell ranks the capacity face's own bar, while a
    ticket prices its decision bar, so the two are not addable and the printed line carries
    the face's own generated/cutoff (r1781: a block that reads another script's product must
    say when that product was written -- the two legs are not adjacent in the chain).
    """
    p = path or WIDTH_RETURN_FILE
    try:
        rel = os.path.relpath(p, BASE).replace("\\", "/")
    except ValueError:      # fixture on another drive (E289), same guard as width_escape
        rel = p.replace("\\", "/")
    if not os.path.exists(p):
        return {"status": "unavailable", "path": rel,
                "why": "cost face not on disk -- run scripts/etf_book_width_return.py"}
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unavailable", "path": rel, "why": "unreadable: %s" % exc}
    w = d.get("widen") or {}
    s = d.get("shrink") or {}
    dec = d.get("decision") or {}
    if w.get("cagr_cost_pp") is None:
        return {"status": "unavailable", "path": rel,
                "why": "face carries no widen.cagr_cost_pp"}
    return {"status": "ok", "path": rel, "generated": d.get("generated"),
            "cutoff": d.get("evidence_cutoff"),
            "from_n": w.get("from_n"), "to_n": w.get("to_n"),
            # the face stores returns as fractions; printed as percent (no 100x ambiguity)
            "cagr_from_pct": (None if w.get("cagr_from") is None
                              else 100.0 * float(w["cagr_from"])),
            "cagr_to_pct": (None if w.get("cagr_to") is None
                            else 100.0 * float(w["cagr_to"])),
            "cost_pp": float(w["cagr_cost_pp"]),
            "shrink_pp": s.get("cagr_cost_pp"),
            "gap_pp": dec.get("gap_pp"), "verdict": dec.get("verdict"),
            "shrink_fits": s.get("must_shrink")}


def width_cost_md(cost):
    """One line: what widening costs, stamped by the face that measured it -- or an honest gap."""
    if not cost or cost.get("status") != "ok":
        why = (cost or {}).get("why") or "成本面状态未知"
        return ["- 加宽那半边的年化代价这次读不到（%s）—— 这不等于「加宽不要钱」。" % why]
    _from = ("%.4f%%" % cost["cagr_from_pct"] if cost.get("cagr_from_pct") is not None
             else "?")
    _to = ("%.4f%%" % cost["cagr_to_pct"] if cost.get("cagr_to_pct") is not None else "?")
    _line = ("- **加宽那半边的价钱**（%s → %s 名，年化 %s → %s）：代价 **%+.4f pp/年**"
             % (cost.get("from_n"), cost.get("to_n"), _from, _to, cost["cost_pp"]))
    if cost.get("shrink_pp") is not None:
        _line += "；缩仓那条路 %+.4f pp/年" % float(cost["shrink_pp"])
    if cost.get("gap_pp") is not None:
        _line += "，面自己的判词 %s（差 %+.4f pp）" % (cost.get("verdict") or "未标",
                                                   float(cost["gap_pp"]))
    _line += ("。出处 %s，generated %s，cutoff %s —— 该面算在宽度表自己那根 bar 的排名上，"
              "与本票决策日名册不是一个口径，两个数不得相加。"
              % (cost.get("path"), cost.get("generated") or "未标",
                 cost.get("cutoff") or "未标"))
    return [_line]


def width_capacity_md(wc, cost=None, cost_already_shown=False):
    """Capacity AND its price, side by side: the pair a reader needs to choose a road.

    r1323: this printed only the capacity half, so "widen to six" arrived with no price and
    the operator had to open a second page to learn what the sixth name earns or costs.
    `cost` is injectable for the selftest only.

    r1790: `cost_already_shown` says the admission block above already printed this same
    cost sentence. When it did AND this ticket needs no widening, the price is not reprinted
    -- two prints of one measurement read as two independent results (r1639's class).
    """
    _base = _width_capacity_base_md(wc)
    if not _base:
        return _base
    fw_n = (wc.get("min_width_row") or {}).get("n")
    lw_n = (wc.get("live_width") or {}).get("n")
    _same_width = (fw_n is not None and lw_n is not None and int(fw_n) == int(lw_n))
    _c = cost if cost is not None else width_return_cost()
    _skip_cost = bool(cost_already_shown)
    _out = list(_base) + ([] if _skip_cost else width_cost_md(_c))
    if _same_width:
        # The ticket's own book already clears the line, so the price above is what the
        # admission section's DENY road would cost -- not something to do today.
        _out.append("- 口径提醒：本票自己的名册这一天**不需要**加宽（见上句）—— " +
                    ("上面那行是准入节那条 DENY 路的价钱，不是本票今天的动作。"
                     if not _skip_cost else
                     "加宽的价钱与出处见上面准入节那句（同一张面、同一口径），此处不重印。"))
    elif _skip_cost:
        _out.append("- 加宽的价钱与出处见上面准入节那句（同一张面、同一口径），此处不重印。")
    _needs_widen = (fw_n is not None and lw_n is not None and int(fw_n) != int(lw_n))
    if (_c.get("status") == "ok" and _needs_widen and _c.get("to_n") is not None
            and int(fw_n) != int(_c["to_n"])):
        _out.append("- 口径差：本票要宽度 **%d**，上面那份代价面量的是 %s→%s 名 —— "
                    "两者不是同一对宽度，读数只能作方向，不能当本票那一步的价。"
                    % (int(fw_n), _c.get("from_n"), _c.get("to_n")))
    return _out


def _decision_md(ad):
    """The three veto rulers printed side by side, and which rulers have no veto any more.

    O-20261114-2325 §二 froze the admission caliber on three measurable reads (OOS Sharpe,
    after-cost CAGR, capacity at 1% ADV at the 1M lens) and demoted the yearly Y4 top-2
    share to a diagnostic. The gate face carries both; a sheet that prints only the legacy
    block hands the operator the demoted ruler as if it still refused capital.
    """
    reads = ad.get("reads") or {}
    checks = ad.get("decision_checks") or {}
    lens = reads.get("capacity_veto_lens") or "1M"
    L = ["- 判决：**%s**（三读数口径；否决尺 %d 把，任一不过即不得扩资本）"
         % (ad.get("decision_verdict") or "未知", len(ad.get("veto_rulers") or [])),
         "- 闸面 asof %s，数据到 %s；本书 `%s`"
         % (ad.get("asof") or "未知", ad.get("data_last") or "未知",
            ad.get("decision_book") or ad.get("book")),
         "| 否决尺 | 阈值 | 本书读数 | 判 |", "|---|---|---|---|"]
    names = {"S1_oos_sharpe": "S1 样本外（2024-01-01 起）夏普",
             "A1_cagr_after_cost": "A1 成本后全期年化",
             "K1_capacity_1pct_adv": "K1 容量：单日冲击 ≤1% ADV"}
    for r in (ad.get("veto_rulers") or []):
        label = names.get(r, r)
        cell, thr = "见产物", "见产物"
        if r == "S1_oos_sharpe":
            v, line = reads.get("oos_sharpe"), reads.get("oos_sharpe_min")
            cell = ("%.4f" % float(v)) if v is not None else "未给"
            thr = ("≥ %.2f" % float(line)) if line is not None else "≥ 未给"
            if v is not None and line is not None:
                cell += "（距线 %+.4f）" % (float(v) - float(line))
        elif r == "A1_cagr_after_cost":
            v, line = reads.get("cagr_after_cost_pct"), reads.get("cagr_min_pct")
            cell = ("%.2f%%/年" % float(v)) if v is not None else "未给"
            thr = ("≥ %.1f%%/年" % float(line)) if line is not None else "≥ 未给"
            if v is not None and line is not None:
                cell += "（距线 %+.2fpp）" % (float(v) - float(line))
            # r1799: the same book priced on the execution the card itself declares.
            # Printed beside the decision-bar reading, never in place of it.
            _c1 = (ad.get("concentration_caliber") or {}).get("lag1_cagr_pct")
            if v is not None and _c1 is not None:
                cell += "；按卡上声明的执行（收盘决策、次日开盘成交）%.2f%%/年" % float(_c1)
        elif r == "K1_capacity_1pct_adv":
            cap = (reads.get("capacity_by_capital") or {}).get(lens) or {}
            v, line = cap.get("impact_pct_of_adv"), reads.get("impact_max_pct_of_adv")
            cell = ("%s 档 %.4f%% ADV" % (lens, float(v))) if v is not None else "未给"
            thr = ("≤ %.1f%% ADV（%s 档判）" % (float(line), lens)) if line is not None else "≤ 未给"
        ok = checks.get(r)
        L.append("| %s | %s | %s | %s |"
                 % (label, thr, cell,
                    "过" if ok else ("**不过**" if ok is False else "未判")))
    # r1318: the capacity ruler is the one veto that refuses a ticket rather than the book,
    # and it refuses it at ONE width. Printing "不过" and stopping left the operator with a
    # number and no instruction; the width table already answers it on the same bar.
    if checks.get("K1_capacity_1pct_adv") is False:
        # `width_fit_path` is a test seam only: production faces carry no such key and the
        # reader falls back to the live width table.
        we = width_escape(ad, ad.get("width_fit_path"))
        if we.get("status") == "ok":
            L.append("- " + we["sentence"])
            # r1323: the width table answers capacity only, by its own design. The price of
            # that wider book now exists as its own face, so it is printed beside the answer
            # instead of being left to the reader's memory (and to two readers' different
            # guesses). A missing cost face prints as a gap, never as "free".
            L += width_cost_md(width_return_cost())
        elif we.get("status") == "no_width_fits":
            L.append("- 宽度表（%s）测到的最宽书在 %s 这天也过不了 %.2f%% ADV 线 —— "
                     "**这不是加宽能救的**，只能缩票或等更厚的成交量。"
                     % (we.get("path"), we.get("bar") or "-",
                        float(we.get("line_pct") or 1.0)))
        else:
            L.append("- 宽度表读不到（%s：%s）—— K1 不过时本页无法回答「加宽几名能过、能下多少」，"
                     "这一行缺口不得读成「怎么都下不了」。"
                     % (we.get("path") or "-", we.get("why") or "-"))
    caps = reads.get("capacity_by_capital") or {}
    for k in sorted(x for x in caps if x != lens):
        c = caps[k] or {}
        if c.get("impact_pct_of_adv") is None:
            continue
        L.append("- 只披露、不否决：**%s 档**同一本书要吃掉单日 %.2f%% ADV（该档%s），"
                 "本判决只按 **%s 档**判 —— 把 %s 档设成否决线等于装一扇永远不开的门。"
                 % (k, float(c["impact_pct_of_adv"]),
                    "过 1% 线" if c.get("within_1pct") else "过不了 1% 线", lens, k))
    diag = ad.get("diagnostics_no_veto") or []
    if diag:
        L.append("- 诊断尺（**无否决权**，只解释）：%s —— 照常打印，不得据此拒资本。"
                 % "，".join(diag))
    # r1799: the demoted Y4 ruler is itself read on two execution calibers. Printing one of
    # them would let a reader call the diagnostic a false alarm (or a real one) without
    # knowing whether the bar it was measured on is one the book could own.
    cc = ad.get("concentration_caliber") or {}
    if cc.get("lag0_pct") is not None and cc.get("lag1_pct") is not None:
        _both_fail = (cc.get("lag0_passes") is False and cc.get("lag1_passes") is False)
        L.append("- 集中度这条线自己也在两种执行口径上读过：决策 bar **%.2f%%** / 可成交口径"
                 " **%.2f%%**（线 %.2f%%，移动 %+.2fpp）——%s"
                 % (float(cc["lag0_pct"]), float(cc["lag1_pct"]),
                    float(cc.get("line_pct") or 0.0), float(cc.get("gap_pp") or 0.0),
                    "两个口径**都**不过线，所以这一行不是口径造的假象，执行延迟让它更集中。"
                    if _both_fail else
                    ("两个口径**都过线**——这一行是口径造的假象。" if cc.get("lag0_passes")
                     is True and cc.get("lag1_passes") is True else
                     "**判决随口径翻面**：它是读错了那根 bar，不是这本书的属性。")))
    elif ad.get("concentration_caliber"):
        L.append("- 集中度这条线的双口径读数不完整（`%s`）：本页不把它当已核验。"
                 % (cc.get("verdict") or "缺两读数"))
    elif ad.get("caliber") == "decision_block":
        L.append("- 集中度这条线**没有双口径读数**（年闸面缺 `caliber` 块）：这一行仍只按决策"
                 "bar 读过一次，本页不把它当已核验。")
    if ad.get("failed_checks"):
        L.append("- 三读数里未过的：%s" % "，".join(ad["failed_checks"]))
    return L


def _admission_payload():
    """The three admission readings as one compact block for the published ticket JSON.

    r1870: this sheet has printed the admission section in markdown since r1868 and the
    section never reached the JSON -- so the CEO page, which reads the JSON, could not show
    any of it. Nothing new is computed here: every number is passed through from the three
    reader functions above, and a missing face is a `None` with a reason, never a zero.
    """
    out = {}
    try:
        phase = _phase_admission_reading()
        out["phase"] = None if not phase else {
            "state": phase.get("state"), "phases": phase.get("phases"),
            "admit": phase.get("admit_phases"), "deny": phase.get("deny_phases"),
            "insufficient": phase.get("insufficient_phases"),
            "spread_S1": phase.get("spread_S1"),
            "spread_S1_margin": phase.get("spread_S1_margin"),
            "spread_state": phase.get("spread_S1_state"),
            "weakest_phase": phase.get("weakest_phase"),
            "evidence_cutoff": phase.get("evidence_cutoff"), "asof": phase.get("asof"),
            "path": phase.get("path")}
    except Exception:                                            # noqa: BLE001
        out["phase"] = None
    try:
        grid = _start_grid_reading()
        out["block"] = None if not grid else {
            "state": grid.get("state"), "starts": grid.get("starts"),
            "admit": grid.get("admit"), "deny": grid.get("deny"),
            "insufficient": grid.get("insufficient"),
            "S1": grid.get("S1"), "A1": grid.get("A1"),
            "evidence_cutoff": grid.get("evidence_cutoff"), "asof": grid.get("asof"),
            "path": grid.get("path")}
    except Exception:                                            # noqa: BLE001
        out["block"] = None
    try:
        era = _era_grid_reading()
        out["years"] = None if not era else {
            "state": era.get("state"), "anchors": era.get("anchors"),
            "admit": era.get("admit"), "deny": era.get("deny"),
            "insufficient": era.get("insufficient"),
            "first": era.get("first"), "last": era.get("last"),
            "S1": era.get("S1"), "A1": era.get("A1"),
            "eras": era.get("eras"), "money_base": era.get("money_base"),
            "oos_start": era.get("oos_start"),
            "evidence_cutoff": era.get("evidence_cutoff"), "asof": era.get("asof"),
            "path": era.get("path")}
    except Exception:                                            # noqa: BLE001
        out["years"] = None
    # r1871: K1 is read on today's picks against today's ADV, so neither the sheet nor the
    # page could say what 1,000,000 CNY would have meant in 2015. The capacity-by-year face
    # prices the same five slots on every year's own bar; passed through, never recomputed.
    try:
        ec = _era_capacity_reading()
        out["capacity_by_year"] = None if not ec else {
            "verdict": ec.get("verdict"), "lens": ec.get("lens"),
            "line_pct": ec.get("line_pct"), "latest": ec.get("latest"),
            "earliest": ec.get("earliest"),
            "first_admit_year": ec.get("first_admit_year"),
            "last_refuse_year": ec.get("last_refuse_year"),
            "capacity_multiple": ec.get("capacity_multiple"),
            "capacity_multiple_years": ec.get("capacity_multiple_years"),
            "n_years_measured": ec.get("n_years_measured"),
            "n_admit": ec.get("n_admit"),
            "reproduces_published": ec.get("reproduces_published"),
            "evidence_cutoff": ec.get("evidence_cutoff"), "asof": ec.get("asof"),
            "path": ec.get("path")}
    except Exception:                                            # noqa: BLE001
        out["capacity_by_year"] = None
    return out


def _phase_admission_md(pa, ad, dec=False, grid="auto", era="auto", cap="auto",
                        size="auto", entry="auto", wait="auto", deploy="auto"):
    """The five starts on the three veto rulers -- copied off its own face.

    r1868: the admission section used to end on a sentence that told the operator the
    phase face was still reading a demoted ruler and that the line would not veto
    capital "until that face is recomputed on the new ruler". That face now exists. This
    block prints what it says, including the uncomfortable half: on the new rulers the
    five starts do not agree either, so the ADMIT above is one draw from a spread wider
    than its own distance to the line (the same test r1419 applied to Y4).
    """
    if not pa:
        if dec:
            return ["- **五相位（S1/A1/K1）这一轮没有读数**："
                    "`results/etf_book_phase_admission.json` 缺或读不出。缺这一行不等于"
                    "「五个起点都过」——本单不据此扩资本。"]
        return []
    n = pa.get("phases") or 0
    a = pa.get("admit_phases") or 0
    d = pa.get("deny_phases") or 0
    u = pa.get("insufficient_phases") or 0
    st = pa.get("state")
    if st == "ADMIT_AT_EVERY_PHASE":
        head = "%s 个起点全过" % n
    elif st == "REFUSED_AT_SOME_PHASE":
        head = "%s 个起点里 %s 个过、%s 个被拒（最弱：%s）" % (
            n, a, d, pa.get("weakest_phase") or "起点未注明")
    elif st == "INSUFFICIENT_AT_SOME_PHASE":
        head = "%s 个起点里 %s 个读数不全" % (n, u)
    else:
        head = "判词读不出"
    L = ["- **同一把三读数尺（S1/A1/K1）放到五个决策起点上：%s**（周起点，每个跨一个 "
         "20 根 bar 的换仓块；算到 %s，asof %s）"
         % (head, pa.get("evidence_cutoff") or "未注明", pa.get("asof") or "未知")]
    if pa.get("oos_sharpe_min") is not None:
        L.append("  - OOS 夏普 %s ~ %s（跨度 %.4f，闸线 %s）；成本后年化 %s%% ~ %s%%"
                 "（跨度 %.2fpp，闸线 %s%%）"
                 % (pa.get("oos_sharpe_min"), pa.get("oos_sharpe_max"),
                    float(pa.get("oos_sharpe_spread") or 0.0), pa.get("sharpe_line"),
                    pa.get("cagr_min_pct"), pa.get("cagr_max_pct"),
                    float(pa.get("cagr_spread_pp") or 0.0), pa.get("cagr_line")))
    if pa.get("spread_S1") is not None and pa.get("spread_S1_margin") is not None:
        if float(pa["spread_S1"]) > float(pa["spread_S1_margin"]):
            L.append("  - **换起点就换答案**：夏普跨度 %.4f 比五相中位到 %s 线的距离 %.4f 还宽"
                     "——按 r1419 判 Y4 用的同一套聚合规则，这把尺在新口径上同样该判"
                     " **UNADJUDICABLE_PHASE**。「ADMIT」是五个起点里抽到的那个，不是这本书"
                     "的稳定性质。" % (float(pa["spread_S1"]), pa.get("sharpe_line"),
                                      float(pa["spread_S1_margin"])))
        else:
            L.append("  - 夏普跨度 %.4f 落在五相中位到 %s 线的距离 %.4f 之内：这个 ADMIT 不随"
                     "起点翻面。" % (float(pa["spread_S1"]), pa.get("sharpe_line"),
                                    float(pa["spread_S1_margin"])))
    if pa.get("spread_A1") is not None and pa.get("spread_A1_margin") is not None:
        L.append("  - 成本后年化：跨度 %.2fpp 对距线 %.2fpp（%s）"
                 % (float(pa["spread_A1"]), float(pa["spread_A1_margin"]),
                    "同样宽于余量" if float(pa["spread_A1"]) > float(pa["spread_A1_margin"])
                    else "窄于余量"))
    if pa.get("evidence_cutoff") and ad.get("data_last") \
            and str(pa["evidence_cutoff"]) < str(ad.get("data_last")):
        L.append("  - **两行不在一块面板上**：五相位算到 %s，年度闸算到 %s —— 这一段不否决"
                 "资本，但也不该被读成同一根 bar 上的两个结论。"
                 % (pa["evidence_cutoff"], ad.get("data_last")))
    L.append("  - 出处：`%s`（生产者 `scripts/etf_book_phase_admission.py`，判据 "
             "`candidate_year_gate` 导入；本页只读）" % pa.get("path"))
    L += _precision_wait_md(_precision_wait_reading() if wait == "auto" else wait)
    L += _deploy_price_md(_deploy_price_reading() if deploy == "auto" else deploy)
    L += _start_grid_md(_start_grid_reading() if grid == "auto" else grid)
    L += _era_grid_md(_era_grid_reading() if era == "auto" else era)
    L += _era_capacity_md(_era_capacity_reading() if cap == "auto" else cap)
    L += _size_ladder_md(_size_ladder_reading() if size == "auto" else size)
    L += _entry_price_md(_entry_price_reading() if entry == "auto" else entry)
    return L


CARD12_CAPACITY_PATH = os.path.join(PATHS.results_dir, "etf_book_card12_capacity_toll.json")


def _capital_ruler_reading(path=None):
    """r2748: how much money this book can take, on the book's own all-decision ruler.

    The card has quoted the 20,000,000 floor since it was written and the published
    9,123,940 since r2746.  The face read here measured both on the card's own 12-name
    book (8% vol target) and found the all-decision minimum -- the number that must
    hold on the tightest day, not on nine days out of ten.
    """
    p = path or CARD12_CAPACITY_PATH
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:                                          # noqa: BLE001
        return None
    cap = ((d.get("capacity") or {}).get("caps") or {}).get("5%") or {}
    unt = (d.get("capacity_untargeted") or {})
    unt5 = (unt.get("caps") or {}).get("5%") or {}
    if cap.get("min") is None or unt5.get("min") is None:
        return None
    return {"verdict": d.get("verdict"),
            "capacity_state": d.get("capacity_state"),
            "floor_cny": (d.get("config") or {}).get("capital_floor_cny"),
            "every_day_cny": cap.get("min"),
            "p90_cny": cap.get("p90"),
            "published_cny": unt.get("published_aum_5pct"),
            "untargeted_every_day_cny": unt5.get("min"),
            "evidence_cutoff": d.get("evidence_cutoff"),
            "generated": d.get("generated"),
            "path": "results/etf_book_card12_capacity_toll.json"}


def _capital_ruler_md(c):
    """Print the three capacity numbers with the ruler each one was cut on."""
    if not c:
        return ["- **资本尺子这一轮没有读数**：`results/etf_book_card12_capacity_toll.json` "
                "缺或读不出。缺这一行不等于「2,000 万装得下」。"]
    f, e, p90 = c.get("floor_cny"), c.get("every_day_cny"), c.get("p90_cny")
    w, u = c.get("published_cny"), c.get("untargeted_every_day_cny")
    L = ["- **这笔钱能有多大（按这张卡自己的书与 5%% ADV 线）**：全决策日最低 **¥%s**%s；"
         "九成日子（p90）**¥%s** —— 判词 `%s`"
         % (format(int(e), ","),
            ("，是 ¥%s 地板的 **%.1f%%**"
             % (format(int(f), ","), 100.0 * float(e) / float(f))) if f else "",
            format(int(p90), ",") if p90 else "?", c.get("verdict"))]
    if w and u:
        L.append("  - 已发布的 **¥%s** 是**无波动目标**那本书上的 **p90** 读数；同一本书按全决策日最低"
                 "只有 **¥%s**（**%+.1f%%**）——「9.12M 能买」从来只是「九成日子能买」。"
                 % (format(int(w), ","), format(int(u), ","),
                    100.0 * (float(u) - float(w)) / float(w)))
    L.append("  - 报价口径：**贴执行的下限用 ¥%s**（全决策日最低），p90 ¥%s 只作「九成日子」的说明，"
             "不得当承诺；`candidate_year_gate.CAPACITY_FLOOR_CNY=¥%s` 是预注册判据常量，本页不改它。"
             % (format(int(e), ","), format(int(p90), ",") if p90 else "?",
                format(int(f), ",") if f else "?"))
    L.append("  - 出处：`%s`（生产者 `scripts/etf_book_card12_capacity_toll.py`，cutoff %s；"
             "本页只读不重算）"
             % (c.get("path"), c.get("evidence_cutoff") or "未注明"))
    return L


def admission_md(ad, last_bar=None):
    """Print the gate's decision next to this sheet's fill, and say what it is not."""
    lines = ["## 准入判决（这本书能不能吃新增资本）"]
    ad = ad or {}
    if not ad.get("readable"):
        lines += ["- **无法核验**：读不到年度闸面（%s：%s）。缺这一行不等于准入通过。"
                  % (ad.get("path") or "-", ad.get("why") or "-"), ""]
        return lines
    if not ad.get("found"):
        lines += ["- 闸面（%s）里没有本书 `%s` 的判决行：**未评估**，不是通过。"
                  % (ad.get("path"), ad.get("book")), ""]
        return lines
    ph = ad.get("phase")
    _dec = ad.get("caliber") == "decision_block"
    _hv = (ad.get("decision_verdict") if _dec else ad.get("verdict"))
    _clash = bool(ph and ph.get("state") and _hv and ph["state"] != _hv)
    if _dec:
        lines += _decision_md(ad)
        lines.append("- 旧年度尺（同一张面 `books[]`，**已降级为诊断**）：**%s**"
                     % (ad.get("verdict") or "未知"))
    else:
        lines.append("- 判决：**%s**%s（闸面 asof %s，数据到 %s）"
                     % (ad.get("verdict") or "未知",
                        ("（单相位）——与五相位面 **%s** 冲突，读下面的相位行"
                         % ph["state"]) if _clash else "",
                        ad.get("asof") or "未知", ad.get("data_last") or "未知"))
        lines.append("- 本面用的是**旧年度尺**（Y4 有否决权）：三读数闸（S1/A1/K1）在这张"
                     "面上缺席 —— 这一行不等于新口径的判决。")
    if ad.get("failed"):
        bits = []
        if "Y4_top2_share" in ad["failed"]:
            bits.append("Y4 最好两年占全年净收益 %.2f%%（只算完整年 %.2f%%），线 %.0f%%"
                        % (100.0 * float(ad.get("top2_share") or 0.0),
                           100.0 * float(ad.get("top2_share_full_only") or 0.0),
                           100.0 * float(ad.get("line") or 0.0)))
        lines.append("%s%s"
                     % ("- 旧尺未过项（诊断，无否决权）：" if _dec else "- 未过项：",
                        "；".join(bits + [f for f in ad["failed"]
                                          if f != "Y4_top2_share"])))
    else:
        lines.append("%s无（%d 项全过）"
                     % ("- 旧尺未过项（诊断）：" if _dec else "- 未过项：",
                        len(ad.get("checks") or {})))
    if ad.get("margin_to_line") is not None:
        lines.append("%s%+.4f（%.4f 对线 %.4f，越大越安全）"
                     % ("- 旧年度尺距线（诊断）：" if _dec else "- 距线：",
                        float(ad["margin_to_line"]), float(ad.get("top2_share") or 0.0),
                        float(ad.get("line") or 0.0)))
    if ad.get("prior"):
        pv0 = ad["prior"]
        _pid = ad.get("prior_identity") or {}
        _gen = ("%s 那次跑" % _pid["asof"]) if _pid.get("asof") else "没记下是哪次跑"
        lines.append("- 上一次读数（%s / top2 %.2f%%）的出处：**%s**，面板到 %s —— 这一行是"
                     "转抄闸面上一次的判决，不是本页算的；面板一变它就会动，所以它动不等于这本书"
                     "变了。"
                     % (pv0.get("verdict"), 100.0 * float(pv0.get("top2_share") or 0.0),
                        _gen, _pid.get("data_last") or ad.get("prior_data_last") or "未注明"))
    if ad.get("verdict_changed") and ad.get("prior"):
        pv = ad["prior"]
        moved = (None if pv.get("top2_share") is None or ad.get("top2_share") is None
                 else 100.0 * (float(ad["top2_share"]) - float(pv["top2_share"])))
        lines.append("- **本判决翻面**：上一版闸面（数据到 %s）说 %s，top2 %.2f%%%s"
                     " ——判决不是新证据，是同一把尺子在新的一根 bar 上读出来的数。"
                     % (ad.get("prior_data_last") or "-", pv.get("verdict"),
                        100.0 * float(pv.get("top2_share") or 0.0),
                        ("；本次移动 %+.2fpp" % moved) if moved is not None else ""))
    if ad.get("top2_share_full_only") is not None:
        lines.append("- 口径并列：冻结线按净和算（partial 年进分母）= %.2f%%；只算完整年 = %.2f%%"
                     " —— 两个口径方向相反，本判决只认前者。"
                     % (100.0 * float(ad.get("top2_share") or 0.0),
                        100.0 * float(ad["top2_share_full_only"])))
    if ph and ph.get("median_top2_share") is not None:
        _ph_last = ph.get("data_last")
        # r1570: the two adjudications above are only a "clash" if they read the same panel.
        # A phase face one bar behind is not a difference of opinion about the book -- it is
        # a comparison of two books, and the operator must not be handed that as a verdict.
        _ph_behind = bool(_ph_last and ad.get("data_last")
                          and str(_ph_last) < str(ad.get("data_last")))
        lines.append("- 相位面（同一本书，五个决策起点）：中位 %.2f%%｜spread %.2fpp｜距线 %.2fpp"
                     "｜五相判决 **%s**（算到 %s，asof %s）"
                     % (100.0 * float(ph["median_top2_share"]), float(ph.get("spread_pp") or 0.0),
                        float(ph.get("margin_pp") or 0.0), ph.get("state") or "未知",
                        _ph_last or "未注明", ph.get("asof") or "未知"))
        if _ph_behind:
            lines.append("- **两行不在一块面板上**：相位面算到 %s，年度闸算到 %s —— 上面那个「冲突」"
                         "里有一部分只是面板差，不是书差；在相位面重算到 %s 之前，这一节不得用来"
                         "决定资本。"
                         % (_ph_last, ad.get("data_last"), ad.get("data_last")))
        if _clash:
            if _dec:
                if not ad.get("phase_admission"):
                    lines.append("- **五相位面还在读旧年度尺**（%s，按 Y4 判）：它的 **%s** 与上面"
                                 "三读数的 **%s** 不是对同一把尺子下的判词 —— 相位面按新三读数重算"
                                 "之前，这一行不否决资本；但它说明这台闸在别的决策起点上曾读到过"
                                 "旧线之外，本单据此把「扩资本」限定在 1M 档。"
                                 % (ph.get("state"), ph["state"], ad.get("decision_verdict")))
            else:
                lines.append("- **两面对不上**：单相位年度闸说 %s，五相位面说 %s —— 差别不在书，"
                             "在决策网格从哪天开始。相位 spread %.2fpp 与单相位距线 %.4f 不是同一把尺子；"
                             "本单**不得**因单相位这一行扩资本。"
                             % (ad.get("verdict"), ph["state"], float(ph.get("spread_pp") or 0.0),
                                float(ad.get("margin_to_line") or 0.0)))
    lines += _phase_admission_md(ad.get("phase_admission"), ad, _dec)
    # r2750: 容量不在这行印。年闸面 `books[]` 的 5% 容量是 p90 口径的另一个数
    # (¥12,357,242)，与下面三口径块 (¥6,944,444 / p90 ¥12,019,231) 并排时，读者会
    # 把两个数读成两条证据 (r2475/r2531 族)。整页容量只有一个来源：下一块。
    lines.append("- 其它读数：%s/%s 正年｜中位 %+.2fpp｜最差年 %+.2fpp（容量读数见下一条，"
                 "整页只有一个来源）"
                 % (ad.get("positive_years"), ad.get("years"), float(ad.get("median") or 0.0),
                    float(ad.get("worst") or 0.0)))
    lines += _capital_ruler_md(_capital_ruler_reading())
    if ad.get("trails_ledger"):
        lines.append("- **闸面数据停在 %s，账本已到 %s：上面这个判决不是按今天的面板算的。**"
                     % (ad.get("data_last"), ad.get("last_bar") or last_bar))
    lines += ["- 本单与准入是两件事：准入裁决这本书能不能吃**新增资本**；本单只描述已经决定的"
              "这本书在开盘时怎么成交。",
              "- 出处：%s（生产者 etf_book_year_gate，判据 candidate_year_gate 导入；本页只读不算）"
              % ad.get("path"), ""]
    return lines


def card_config_card(tk, width=None, ruler=None):
    """Markdown for the card-config order, with the three-face reconciliation on it."""
    rc = tk["recon"]
    cfg = tk["config"]
    _adm = rc.get("admission") or {}
    _ph = _adm.get("phase") or {}
    # r1296: the header must speak in the caliber that has a veto. Reading the legacy block
    # here printed "准入：CONDITIONAL" three lines above a section that said ADMIT — the same
    # page contradicting itself, with the demoted ruler winning the first line the operator sees.
    _hv = (_adm.get("decision_verdict") if _adm.get("caliber") == "decision_block"
           else _adm.get("verdict"))
    if _hv and _ph.get("state") and _ph["state"] != _hv:
        _admit_line = ("准入：**%s**（三读数口径；五相位面 **%s** —— 两面对不上，本单不得"
                       "因此扩资本，见 §准入判决）。" % (_hv, _ph["state"])
                       if _adm.get("caliber") == "decision_block" else
                       "准入：单相位 **%s** ／ 五相位 **%s** —— 两面对不上，本单不得因此扩资本"
                       "（见 §准入判决）。" % (_hv, _ph["state"]))
    elif _hv:
        _admit_line = "准入：**%s**%s（见 §准入判决）。" % (
            _hv, "（三读数口径；旧年度尺已降级为诊断）"
            if _adm.get("caliber") == "decision_block" else "")
    else:
        _admit_line = "准入：**无法核验**（见 §准入判决）。"
    L = ["# ETF 复合书 · 可执行订单单（%s，卡片配置口径）" % tk["priced_bar"], "",
         "当前活：生产卡片的原样配置——%d 名、每 %d 个交易日网格、%.0f%% 波动目标（只降不升杠杆）、"
         "空仓进 GC001。" % (int(cfg.get("n_hold") or 0), int(cfg.get("rebal") or REBAL),
                           100.0 * float(cfg.get("vol_target") or 0.0)),
         _admit_line,
         "最近实物：%s（与本文件同刻生成）。"
         % os.path.relpath(os.path.join(OUT_DIR, "TICKET-%s-card.json" % tk["priced_bar"]),
                           BASE).replace("\\", "/"),
         "下个里程碑：该单一是一张可下手的单，卡片/账本/单据三面同书（本文件末节逐项对账）。", ""]
    feed = tk.get("feed") or {}
    L += ["## 数据新鲜度（本单定价用的是哪一天的 bar）",
          "- 官方交易日历期望最新 bar：%s" % (feed.get("expected_bar") or "未知（无日历）"),
          "- 本单定价 bar：%s ｜ 判定：**%s**｜落后 %s 个交易日"
          % (tk["priced_bar"], feed.get("status", "unknown"),
             "?" if feed.get("lag_days") is None else feed.get("lag_days")),
          "- 前向账本最后一行 bar：%s（NAV %.6f，status=%s）"
          % (rc.get("ledger_last_bar") or "未知",
             float(rc.get("ledger_last_nav") or 0.0), rc.get("ledger_status") or "未知"), ""]
    L += pending_fill_md(rc.get("ledger_pending"), rc.get("ledger_last_bar"),
                         rc.get("ledger_last_cash"), rc.get("ledger_fills"),
                         CA.load_calendar(), pd.Timestamp.now().strftime("%Y-%m-%d"),
                         sheet={"order": tk.get("order") or []})
    L += admission_md(rc.get("admission"), rc.get("ledger_last_bar"))
    # r1890: the card a person holds carries the missed-run verdict too.
    L += input_order_md(tk.get("generated"))
    L += restatement_md({"readable": rc.get("restatements_readable"),
                         "path": rc.get("ledger_source"),
                         "source": rc.get("restatements_source"),
                         "notices": rc.get("restatements") or [],
                         "withdrawn": rc.get("withdrawn") or [],
                         "bars_published": rc.get("ledger_bars_published")})
    L += ["## 今日目标（NAV ¥%s）" % format(int(round(tk["nav"])), ","),
          "风险缩放 k=%.3f（书内 %.1f%%、现金 %.1f%%）｜现金腿=%s｜现金 ¥%s"
          % (tk["scale"], tk["book_weight"] * 100, tk["cash_weight"] * 100,
             tk["cash_leg"], format(int(round(tk["cash_amount"])), ",")),
          "",
          "| 代码 | 名称 | 类别 | 权重 | 参考价 | 手数(100股) | 金额 |",
          "|---|---|---|---|---|---|---|"]
    for r in tk["order"]:
        L.append("| %s | %s | %s | %.1f%% | %s | %s | %s |"
                 % (r["symbol"], r.get("name") or "-", r.get("class") or "?",
                    r["weight"] * 100, ("%.3f" % r["price"]) if r["price"] else "-",
                    r["lots"] if r["lots"] is not None else "-",
                    format(int(r["amount"]), ",") if r["amount"] else "-"))
    L += ["", "整手取整后欠投 %+.2f%% NAV（留在现金腿，不重分配）。" % tk["underspend_pct"]]
    if tk.get("bars_until_next_decision") is not None:
        L += ["", "下一个网格决策点：%s 个交易日后（当前决策 bar %s）。"
              % (tk["bars_until_next_decision"], rc.get("card_decided_at") or "-")]
    L += ["", "## 三面是不是同一本书", "",
          "| 面 | 名数 | 杠杆规则 | 风险缩放 | 定价/决策 bar |",
          "|---|---|---|---|---|",
          "| 生产卡片 | %d | %s | %.4f | %s |"
          % (len(rc["card_names"]), "vol %.0f%%" % (100.0 * float(cfg.get("vol_target") or 0.0)),
             float(rc["card_scale"] or 0.0), rc.get("card_priced_bar") or "-"),
          "| 前向账本 | %d | %s | %s | %s（最后行 %s） |"
          % (len(rc.get("ledger_names") or []),
             "vol %.0f%%" % (100.0 * float((rc.get("ledger_config") or {}).get("vol_target") or 0.0)),
             ("%.4f" % float(rc["ledger_scale"])) if rc.get("ledger_scale") is not None else "-",
             rc.get("ledger_book_bar") or "-", rc.get("ledger_last_bar") or "-"),
          "| 本单（可执行） | %d | vol %.0f%% | %.4f | %s |"
          % (len(tk["order"]), 100.0 * float(cfg.get("vol_target") or 0.0), tk["scale"],
             tk["priced_bar"]),
          "",
          "- 名称：本单 vs 卡片 %s｜本单 vs 账本 %s"
          % (_verdict(rc["same_names_as_card"]), _verdict(rc["same_names_as_ledger"])),
          "- 风险缩放：本单 vs 账本 %s（%.4f / %s，按卡片 4 位小数口径比对）"
          % (_verdict(rc["same_scale_as_ledger"]), tk["scale"],
             ("%.4f" % float(rc["ledger_scale"])) if rc.get("ledger_scale") is not None else "-"),
          "- 配置：本单 vs 账本 %s（card %s / ledger %s）"
          % (_verdict(rc["same_config_as_ledger"]),
             rc.get("card_config"), rc.get("ledger_config")),
          "- 卡片重算手数 vs 卡片已发布手数：%d 处不一致%s"
          % (len(tk["reprice_mismatch"]),
             ("（%s）" % tk["reprice_mismatch"][:3]) if tk["reprice_mismatch"] else "")]
    if width:
        d = width["delta_ticket_minus_card"]
        L += ["", "## 与「%d 名 β 覆盖」那张单的关系" % width["ticket_names"],
              "那张单是**另一本书**（%d 名 / %s 覆盖 / 固定 β 目标 %.2f），不是本卡片的宽度变体："
              "两者的差值 (%+.2fpp 年化, %+.3f 夏普) 是同时换了宽度和杠杆规则的对角线。"
              % (width["ticket_names"], width["ticket_rule"], DEFAULT_BETA,
                 -d["cagr_pp"], -d["sharpe"]),
              "同一规则下只换名数的代价：%s。"
              % ("；".join("%s 规则 %+.2fpp" % (r, v["pp"])
                          for r, v in sorted((width.get("width_effect") or {}).items()))
                 or "本窗未取到同规则两宽度格"),
              "出处：%s（cutoff %s）。" % (width["source"], width["evidence_cutoff"])]
    ru = (ruler or {})
    if ru.get("state") == "inside_disagreement" and ru.get("sheet_role") == "measured_card":
        L += ["", "## 另一张单和本单的差（两张面逐相位配对）",
              "本单**就是卡片那一本书**（%d 名 / vol %.0f%%），所以下面这个差不是「本单 vs 卡片」，"
              "而是「%d 名 %s 覆盖那张单 vs 本单」：中位 **%+.2fpp**"
              "（%d 个相位，%s 个往上、%s 个往下，区间 %+.2f ~ %+.2f）；同一档 5→12 名在另一台引擎上"
              "是 **%+.2fpp** —— 两台引擎对这一档的分歧 **%+.2fpp**（方向还相反）。"
              % (len(tk["order"]), 100.0 * float(cfg.get("vol_target") or 0.0),
                 ru["widths"]["ticket"]["live_n_hold"], ru["widths"]["ticket"]["live_rule"],
                 float(ru["gap_pp"]), ru["pairs"], ru.get("positive_phases"),
                 (ru["pairs"] - (ru.get("positive_phases") or 0)) if ru.get("pairs") else "?",
                 float(ru.get("min_pp") or 0.0), float(ru.get("max_pp") or 0.0),
                 float(ru.get("capacity_rung_pp") or 0), float(ru["disagreement_pp"])),
              "- 读法：这个差只有引擎分歧的 **%.1f%%**，所以两张单之间选哪张读不出收益差——"
              "读得出来的是要在哪一档波动预算上：β 覆盖固定杠杆，本单按 8%% 目标只降不升。"
              % (100.0 * (ru.get("share_of_disagreement") or 0.0)),
              _resolution_md(ru),
              "- 出处：%s（cutoff %s，%s 个相位配对）。"
              % (ru["source"], ru["evidence_cutoff"], ru["pairs"])]
    elif ru.get("state") and ru["state"] != "unavailable":
        L += ["", "## 另一张单和本单的差（尺子没给出干净读数）",
              "- 尺子状态：**%s** —— %s" % (ru["state"], ru.get("detail") or ""),
              "- 本单在这把尺子上的身份：%s。"
              % {"measured_card": "卡片面（可读）",
                 "unverified": "**未核实**——尺子量的是旧宽度，本单不能引用它的读数",
                 None: "未声明"}.get(ru.get("sheet_role"), ru.get("sheet_role")),
              "- 出处：%s（cutoff %s）。" % (ru.get("source"), ru.get("evidence_cutoff"))]
    L += ["", "## 诚实面", "",
          "- 探索件：无预注册、无判决、不入成绩账本；本单只是把卡片已经公布的那本书变成可下手的单。"]
    _fcc = (tk.get("family_coherence") if isinstance(tk, dict) else None) or family_coherence()
    if _fcc.get("verdict") == "ONE_WORLD":
        L += ["- **名数的来历**：%d 个宽度臂的判词全部算在同一张面板 `%s`（截至 %s）——本单这个名数是"
              "比出来的宽度，不是拍出来的配置。"
              % (_fcc.get("arms") or 0, ((_fcc.get("panels") or [""])[0] or "?"),
                 _fcc.get("evidence_cutoff"))]
    elif _fcc.get("verdict"):
        L += ["- **名数没被证过**：宽度臂家族已收回自己的判词（%s，%s），所以本单这个名数只是配置，"
              "不是测出来的最优。" % (_fcc["verdict"], _fcc.get("detail") or "无细节")]
    else:
        L += ["- **名数没被证过**：读不到宽度臂家族的面（%s）——这是「没验」，不是「没问题」。"
              % (_fcc.get("detail") or "家族面缺席")]
    gap = None
    if rc.get("card_cash_amount") is not None:
        gap = tk["cash_amount"] - float(rc["card_cash_amount"])
        if abs(gap) >= 1.0:
            L += ["- **卡片现金行是目标口径**：卡片按 权重×资本 印目标金额、现金=(1-缩放)×资本"
                  "（¥%s）；整手取整后真实能花出去的钱比目标少 ¥%s（%.2f%% NAV），"
                  "所以本单的现金腿是 ¥%s。照卡片那行下手，账上实际会多出这 %.2f%% 现金"
                  "——卡片把投入算高了，不是把现金算少了。"
                  % (format(int(round(float(rc["card_cash_amount"]))), ","),
                     format(int(round(gap)), ","), 100.0 * gap / tk["nav"],
                     format(int(round(tk["cash_amount"])), ","), 100.0 * gap / tk["nav"])]
    L += [
          "- 票池=现存 ETF，存在幸存者偏差；票面按卡片定盘 bar 的参考价折算，未计冲击成本与涨跌停。",
          cash_ladder_caveat()["line"],
          "- 波动目标是历史估计，只降不升杠杆：标注 8% 的书实测跑到 10%+（见卡片风险列）。"]
    return "\n".join(L) + "\n"


# --------------------------------------------------------- lot granularity (r1334)
LOT_CURVE_GRID = (50_000, 100_000, 200_000, 300_000, 500_000, 750_000,
                  1_000_000, 2_000_000, 3_000_000, 5_000_000, 10_000_000,
                  20_000_000)


def lot_point(legs, capital, scale=None, lot=LOT):
    """What the card's own weights actually buy at one stated capital.

    Whole lots only, buys floor'ed, so the book can only spend LESS than target: a
    card's cash row is ``(1 - k) * capital`` while the cash that lands on the desk is
    ``capital - spent``. The difference is the price of lot granularity, and
    ``max_abs_weight_drift_pp`` is the same thing seen from the book's side -- a leg
    that misses its weight by half a lot is mis-sized, not merely cheap.

    r1342: the production card PRINTS the executable cash (``capital - spent``) now, so
    ``cash_vs_target_cny`` no longer measures a card defect -- it measures the money the
    desk holds beyond the risk scale's own cash slot, most of it the lot residue. Read it
    as "cash above the slot", not "the card is wrong".
    """
    cap = float(capital)
    rows, spent, zero, max_drift, tot_w = [], 0.0, 0, 0.0, 0.0
    for l in legs:
        w = float(l.get("weight") or 0.0)
        px = l.get("ref_price") or l.get("price")
        tot_w += w
        if not px or float(px) <= 0:
            rows.append({"symbol": l.get("symbol"), "weight": round(w, 6), "price": None,
                         "lots": None, "amount": None, "drift_pp": None})
            continue
        lots = int((cap * w) // (float(px) * lot))
        amt = lots * lot * float(px)
        spent += amt
        if lots == 0:
            zero += 1
        drift_pp = 100.0 * (amt / cap - w)
        max_drift = max(max_drift, abs(drift_pp))
        rows.append({"symbol": l.get("symbol"), "weight": round(w, 6),
                     "price": round(float(px), 4), "lots": lots,
                     "amount": round(amt, 2), "drift_pp": round(drift_pp, 4)})
    s = float(scale) if scale is not None else tot_w
    cash = cap - spent
    gap = cash - cap * (1.0 - s)
    return {"capital_cny": round(cap, 2), "scale": round(s, 6),
            "target_book_cny": round(cap * s, 2), "book_amount_cny": round(spent, 2),
            "cash_amount_cny": round(cash, 2), "cash_vs_target_cny": round(gap, 2),
            "underspend_pp_nav": round(100.0 * gap / cap, 4) if cap else None,
            "max_abs_weight_drift_pp": round(max_drift, 4),
            "legs_with_zero_lots": zero, "legs": rows}


def lot_curve(legs, scale=None, grid=LOT_CURVE_GRID, thresholds=(1.0, 0.5)):
    """Sweep the stated capital: the granularity cost is a curve, not one number.

    A single-capital disclosure answers "is today's ticket executable"; the operator's
    real question is "how small may this book be before the ticket stops being the
    book". Both readings are published (cash vs target, and weight drift), because a
    book can be cheap and mis-sized at the same time.
    """
    pts = [lot_point(legs, c, scale) for c in grid]
    drift = [p["max_abs_weight_drift_pp"] for p in pts]

    def _mincap(th):
        for c, d in zip(grid, drift):
            if d <= th:
                return float(c)
        return None

    px_lot, min_w = 0.0, None
    for l in legs:
        px = l.get("ref_price") or l.get("price")
        w = float(l.get("weight") or 0.0)
        if px and float(px) > 0 and w > 0:
            px_lot = max(px_lot, float(px) * LOT)
            min_w = w if min_w is None else min(min_w, w)
    floor = (px_lot / min_w) if min_w else None
    # Each leg can leave at most one lot unspent, so the shortfall is BOUNDED in yuan
    # and does not shrink as the book grows -- only its percentage does. That is why the
    # cash column of this curve is jagged while the weight-drift column is monotone.
    bound = 0.0
    for l in legs:
        px = l.get("ref_price") or l.get("price")
        if px and float(px) > 0:
            bound += float(px) * LOT
    return {"grid": list(grid), "points": pts,
            "monotone_non_increasing": all(b <= a + 1e-9 for a, b in zip(drift, drift[1:])),
            "thresholds": {("%.2fpp" % th): {"min_capital_cny": _mincap(th)}
                           for th in thresholds},
            "shortfall_bound_cny": round(bound, 2),
            "max_observed_shortfall_cny": max(p["cash_vs_target_cny"] for p in pts),
            "one_lot_floor_cny": round(floor, 2) if floor else None}


def lot_curve_md(curve, card_cap=None):
    """The operator's half of the curve: the row about to be traded, plus the edge."""
    L = ["## 资金规模下限（整手取整的实际代价）", ""]
    cur = None
    if card_cap:
        for p in curve["points"]:
            if abs(p["capital_cny"] - float(card_cap)) < 1.0:
                cur = p
                break
    if cur:
        L += ["本单资金 %s 元：目标持仓 %s / 实际买入 %s，现金比卡片行多 %s（%.2f%% NAV），"
              "单腿最大偏离 %.2f%%，买不到一手 %d 腿。"
              % (format(int(round(cur["capital_cny"])), ","),
                 format(int(round(cur["target_book_cny"])), ","),
                 format(int(round(cur["book_amount_cny"])), ","),
                 format(int(round(cur["cash_vs_target_cny"])), ","),
                 cur["underspend_pp_nav"], cur["max_abs_weight_drift_pp"],
                 cur["legs_with_zero_lots"]), ""]
    L += ["| 资金 | 单腿最大偏离 | 买不到一手 | 现金比目标多 |",
          "|---|---|---|---|"]
    for p in curve["points"]:
        L.append("| %s | %.2f%% | %d | %s |"
                 % (format(int(round(p["capital_cny"])), ","),
                    p["max_abs_weight_drift_pp"], p["legs_with_zero_lots"],
                    format(int(round(p["cash_vs_target_cny"])), ",")))
    th = curve["thresholds"]
    a1 = th["1.00pp"]["min_capital_cny"]
    a5 = th["0.50pp"]["min_capital_cny"]
    L += ["",
          "- 单腿偏离 ≤1.00pp 需要资金 ≥ %s；≤0.50pp 需要 ≥ %s。"
          % (format(int(a1), ",") if a1 else "本表内不可达",
             format(int(a5), ",") if a5 else "本表内不可达"),
          "- 至少一腿连一手都买不起的下限 = %s 元（最贵一手 ÷ 最小权重）；这条线以下"
          "「按卡片权重执行」不成立，只能降标的数或换更便宜的腿。"
          % (format(int(curve["one_lot_floor_cny"]), ",")
             if curve.get("one_lot_floor_cny") else "未知"),
          "- 偏离随资金单调不增：%s（取整代价是小资金的税，不是策略的缺陷）。"
          % ("是" if curve["monotone_non_increasing"] else "**否，见上表**"),
          "- 缺口的绝对额不随资金变小：每腿最多剩一手，合计上限 %s 元，本表实测最大 %s 元——"
          "所以这条曲线在现金列是锯齿的（谁离整手更远谁更亏），只有占 NAV 的百分比随资金下降；"
          "换句话说「多留几百块现金」是固定小额开销，与资金规模无关。"
          % (format(int(round(curve["shortfall_bound_cny"])), ",")
             if curve.get("shortfall_bound_cny") else "未知",
             format(int(round(curve.get("max_observed_shortfall_cny") or 0.0)), ","))]
    return L


def run_card(nav=None):
    tk = card_config_ticket(nav=nav)
    if not tk:
        print("card: no production card to issue from (%s)" % CARD_DIR)
        return 2
    asof = tk["priced_bar"] or "unknown"
    doc = {"kind": tk["kind"], "asof_bar": asof, "capital_cny": tk["nav"],
           "generated": tk.get("generated"),
           "card_capital_cny": tk["card_capital"], "scale": tk["scale"],
           "config": tk["config"], "order": tk["order"],
           "book_amount": tk["book_amount"], "cash_amount": tk["cash_amount"],
           "book_weight": tk["book_weight"], "cash_weight": tk["cash_weight"],
           "cash_leg": tk["cash_leg"], "underspend_pct": tk["underspend_pct"],
           "reprice_mismatch": tk["reprice_mismatch"], "recon": tk["recon"],
           "decision": tk.get("decision"),
           "bars_until_next_decision": tk.get("bars_until_next_decision"),
           "feed": tk.get("feed"),
           "caveats": ["exploratory: no prereg, no verdict, not in the scorecard",
                       "survivorship in the ETF pool; reference prices only, no impact cost",
                       "cash leg is GC001 single tenor, rolls at zero fee"]}
    wd = width_disclosure()
    curve = lot_curve(tk["order"], scale=tk["scale"])
    curve["asof_bar"] = asof
    curve["scale_of_capital_cny"] = tk["nav"]
    _write("LOTCURVE-%s-card.json" % asof, curve)
    # r1357: the ruler reaches the card sheet too -- both documents a reader can hold must
    # answer "what did the other sheet measure", and the paired gap is between the faces,
    # so this sheet says which face it is on that ruler rather than borrowing the gap.
    ruler = live_width_ruler(asof=tk["priced_bar"], card_n=len(tk["order"]), sheet="card")
    doc["live_width_ruler"] = ruler
    # r1184: this sheet IS the card's width, so it is the face that most needs to say
    # whether the arm family licensing that width priced one panel.
    doc["family_coherence"] = family_coherence()
    _write("TICKET-%s-card.json" % asof, doc)
    md = "\n".join([card_config_card(tk, wd, ruler).rstrip(),
                    "\n".join(lot_curve_md(curve, tk["nav"])).rstrip(),
                    ""])
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "ORDER-%s-card.md" % asof), "w", encoding="utf-8") as f:
        f.write(md)
    rc = tk["recon"]
    print("card-config ticket: %s | NAV %s | %d names | k=%.3f | cash %.1f%%"
          % (asof, format(int(round(tk["nav"])), ","), len(tk["order"]), tk["scale"],
             tk["cash_weight"] * 100))
    print("three faces: names card=%s ledger=%s | scale vs ledger=%s | config vs ledger=%s"
          % (_verdict(rc["same_names_as_card"]), _verdict(rc["same_names_as_ledger"]),
             _verdict(rc["same_scale_as_ledger"]), _verdict(rc["same_config_as_ledger"])))
    print("card lot recount mismatches: %d" % len(tk["reprice_mismatch"]))
    own = [p for p in curve["points"] if abs(p["capital_cny"] - tk["nav"]) < 1.0]
    if own:
        print("lot curve at this capital: drift %.2f%% max | %d legs below one lot | "
              "cash vs risk-scale slot +%s" % (own[0]["max_abs_weight_drift_pp"],
                                        own[0]["legs_with_zero_lots"],
                                        format(int(round(own[0]["cash_vs_target_cny"])), ",")))
    print("wrote", os.path.join(OUT_DIR, "ORDER-%s-card.md" % asof))
    return 0


def width_disclosure(card_n=None, audit_path=None, card_dir=None):
    """What this ticket's width costs against the card's, from the audit face.

    Both faces are published as "the production book", so an operator following this
    ticket buys N names under the beta overlay while the card's row describes its own
    width under an 8% vol target. ``scripts/etf_book_width_audit.py`` measures the full
    width x rule grid; this reads it back rather than re-running it.

    Two numbers matter and they are not interchangeable (r1291):
      * ``width_effect`` -- same rule, two widths: how much the name count alone costs.
        Under the beta overlay it is -1.5pp, under the vol target +0.2pp.
      * ``delta_ticket_minus_card`` -- the two *published* faces: they differ in BOTH
        width and rule, so this is a diagonal of that grid, not a width effect.

    Missing audit (or a width/rule missing from it) returns None and the caller says so
    out loud -- silence would read as "no difference".
    """
    p = audit_path or AUDIT_PATH
    n_card = card_n if card_n is not None else card_width()
    c_rule = card_rule(card_dir)
    try:
        with open(p, encoding="utf-8") as f:
            audit = json.load(f)
    except Exception:
        return None
    # keyed by (names, rule): rows written before the rule column existed are the beta arm.
    cells = {}
    for r in (audit.get("rows") or []):
        cells[(int(r["n_hold"]), r.get("rule") or "beta")] = r
    if c_rule is None:
        # A card artefact we cannot read is not a licence to assume its rule: use the
        # only arm present at its width, and say which one we ended up comparing.
        cand = [rule for (_n, rule) in cells if n_card and _n == int(n_card)]
        if len(cand) != 1:
            return None
        c_rule = cand[0]
    a = cells.get((int(N_HOLD), TICKET_RULE))
    b = cells.get((int(n_card), c_rule)) if n_card else None
    if not a or not b:
        return None

    def face(r):
        bk = r.get("book") or {}
        return {"cagr": bk.get("cagr"), "sharpe": bk.get("sharpe"), "maxdd": bk.get("maxdd"),
                "vol": bk.get("vol")}

    ta, tb = face(a), face(b)
    sq = audit.get("square") or {}
    # same-rule width effect, per rule, straight off the audit's own grid.
    # sign = the WIDER book minus this ticket's width (audit's own width_effect_pp
    # convention), so beta reads -1.5pp and vol +0.2pp at 12 vs 5 names.
    width_effect = {}
    for rule in {TICKET_RULE, c_rule}:
        lo = cells.get((int(N_HOLD), rule))
        hi = cells.get((int(n_card), rule)) if n_card else None
        if lo and hi:
            width_effect[rule] = {
                "ticket_width_cagr": (lo.get("book") or {}).get("cagr"),
                "card_width_cagr": (hi.get("book") or {}).get("cagr"),
                "pp": round((((hi.get("book") or {}).get("cagr") or 0.0)
                             - ((lo.get("book") or {}).get("cagr") or 0.0)) * 100, 2)}
    try:
        src = os.path.relpath(p, BASE).replace("\\", "/")
    except ValueError:            # audit path off the repo volume (selftest fixtures)
        src = p.replace("\\", "/")
    return {"ticket_names": int(N_HOLD), "card_names": int(n_card),
            "ticket_rule": TICKET_RULE, "card_rule": c_rule,
            "ticket": ta, "card": tb,
            "width_effect": width_effect,
            "rules_differ": TICKET_RULE != c_rule,
            "delta_ticket_minus_card": {
                "cagr_pp": round((ta["cagr"] - tb["cagr"]) * 100, 2),
                "sharpe": round(ta["sharpe"] - tb["sharpe"], 3),
                "maxdd_pp": round((ta["maxdd"] - tb["maxdd"]) * 100, 2),
                "vol_pp": round(((ta.get("vol") or 0.0) - (tb.get("vol") or 0.0)) * 100, 2)},
            "square": sq or None,
            "same_accounting": "one ledger (GC001 cash leg, next-open fills, 8bp/side); "
                               "width and leverage rule each varied in turn",
            "source": src,
            "evidence_cutoff": audit.get("evidence_cutoff")}


def _resolution_md(ru):
    """One line: how big a difference this pairing could have seen (r1358).

    Kept as a helper because both sheets print it and a second copy would drift from the first
    (the E271 cross-document lesson). A face that publishes no per-phase dispersion cannot have
    its resolution computed, and that absence is printed rather than filled with a zero.
    """
    mde = ru.get("resolution_pp")
    if mde is None:
        return ("- 这一面没有公布逐相位离散度（sd），分辨下限算不出来——"
                "「两张单差不多」这句话在这张单上没有尺子支撑，按未核实读。")
    return ("- 这把尺子自己的分辨下限：%d 个相位、逐相位差 sd %.2fpp，在 %.0f%% 功效"
            "（双侧 5%%）下能分辨的最小差值 **%.2fpp**；本次差是它下限的 %.0f%% —— %s"
            % (ru.get("pairs") or 0, float(ru.get("paired_sd_pp") or 0.0),
               100.0 * float(ru.get("power_target") or 0.8), float(mde),
               100.0 * float(ru.get("gap_over_resolution") or 0.0),
               "在射程内，差值可读" if ru.get("below_own_resolution") is False
               else "低于下限：所以「两者没差别」也不是本窗的结论，结论是这把尺子分不开"))


def live_width_ruler(asof=None, card_n=None, card_dir=None, path=None,
                     sheet=None, stale_days=RULER_STALE_DAYS):
    """Is the gap between the two live faces bigger than the engines' own disagreement?

    ``scripts/etf_book_phase_atlas_arms.py --live-widths`` puts both live cells on one
    ruler, paired phase by phase. This reads that face back so the number reaches the
    person placing the order (r1275: a difference that only lives in research/ is a
    difference nobody was told about).

    The verdict is re-derived here from the face's own published numbers rather than
    copied off its label: a verdict that can drift away from the numbers that produced
    it is a receipt, not a gate (r1266).

    States, in precedence order:
      unavailable        -- no face on disk
      inconsistent       -- the face's own verdict contradicts the numbers it published
      widths_moved       -- the face priced widths the live faces no longer run
      stale              -- cutoff older than ``stale_days`` calendar days before asof
      inside_disagreement-- |paired median| < |5->12 rung disagreement| and signs split
      separated          -- the paired gap is at least the size of the disagreement
    """
    p = path or RULER_PATH
    try:
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
    except Exception:
        return {"state": "unavailable",
                "detail": "no live-width ruler on disk; run scripts/etf_book_phase_atlas_arms.py "
                          "--live-widths", "source": p.replace("\\", "/")}
    pr = doc.get("paired") or {}
    ed = doc.get("engine_disagreement") or {}
    lf = doc.get("live_faces") or {}
    rule = doc.get("rule") or {}
    gap = pr.get("median_pp")
    dis = ed.get("rung_disagreement_pp")
    sign = pr.get("sign_agreement")
    pairs = pr.get("pairs") or 0
    pairs_min = rule.get("pairs_min") or 20
    split_max = rule.get("sign_split_max") or 0.6
    cutoff = doc.get("evidence_cutoff")

    # re-derive rather than trust the label
    inside = (gap is not None and dis is not None and abs(float(gap)) < abs(float(dis)))
    split = (sign is not None and float(sign) <= float(split_max))
    if pairs < pairs_min:
        derived = "NOT_ENOUGH_PAIRS"
    elif inside and split:
        derived = "COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT"
    elif inside:
        derived = "INSIDE_DISAGREEMENT_NO_SIGN_SPLIT"
    else:
        derived = "SEPARATED"
    published = doc.get("verdict")
    published_inside = bool(published) and str(published).startswith("COIN_FLIP")
    relabel = bool(published) and published_inside != (derived ==
                                                       "COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT")

    # are the priced widths still the ones the faces run?
    n_card = card_n if card_n is not None else card_width(card_dir)
    c_rule = card_rule(card_dir)
    widths = {}
    moved = []
    # rule labels are not written identically by the two faces ("vol" off the card
    # artefact, "vol_target" off the atlas), so compare them on a normalised spelling --
    # otherwise every read of a healthy face would report widths_moved.
    def _rule_key(x):
        return (str(x or "").lower().replace("_target", "").strip()) or None
    for name, live_n, live_rule in (("ticket", int(N_HOLD), TICKET_RULE),
                                    ("card", n_card, c_rule)):
        cell = lf.get(name) or {}
        widths[name] = {"live_n_hold": live_n, "priced_n_hold": cell.get("n_hold"),
                        "live_rule": live_rule, "priced_rule": cell.get("rule")}
        if cell.get("n_hold") is not None and live_n is not None \
                and int(cell["n_hold"]) != int(live_n):
            moved.append(name)
        if _rule_key(cell.get("rule")) and _rule_key(live_rule) \
                and _rule_key(cell["rule"]) != _rule_key(live_rule):
            moved.append(name)

    age = None
    try:
        if cutoff and asof:
            age = (pd.Timestamp(asof) - pd.Timestamp(cutoff)).days
    except Exception:
        age = None
    stale = age is not None and age > stale_days

    if relabel:
        state, detail = "inconsistent", (
            "face says %s but its own numbers give %s" % (published, derived))
    elif moved:
        state, detail = "widths_moved", (
            "face priced %s width(s) the live faces no longer run (%s)"
            % ("/".join(sorted(set(moved))), ", ".join(
                "%s priced %s vs live %s" % (k, widths[k]["priced_n_hold"],
                                             widths[k]["live_n_hold"]) for k in widths)))
    elif stale:
        state, detail = "stale", ("cutoff %s is %d days behind asof %s (limit %d)"
                                  % (cutoff, age, asof, stale_days))
    elif derived == "COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT":
        state, detail = "inside_disagreement", (
            "paired median %+.3fpp inside a %0.3fpp engine disagreement"
            % (float(gap), float(dis)))
    elif derived == "NOT_ENOUGH_PAIRS":
        state, detail = "separated", ("only %d paired phases (need %d)" % (pairs, pairs_min))
    else:
        state, detail = "separated", (
            "paired median %+.3fpp vs %0.3fpp disagreement" % (float(gap), float(dis)))

    try:
        src = os.path.relpath(p, BASE).replace("\\", "/")
    except ValueError:
        src = p.replace("\\", "/")
    share = (abs(float(gap)) / abs(float(dis))) if (gap is not None and dis) else None
    # r1358: the pairing's own resolution, re-derived here from the sd and the phase count the
    # face publishes -- never copied off a stored field. "The gap is small" and "this pairing
    # could not have seen a gap this small" are different sentences, and a sheet that prints
    # only the first one invites a reader to conclude the widths are equivalent.
    res = doc.get("resolution") or {}
    sd_p = pr.get("sd_pp")
    z = res.get("power_z") or 2.802
    mde = None
    if sd_p and pairs:
        mde = (float(z) * float(sd_p)) / (float(pairs) ** 0.5)
    gap_over_mde = (abs(float(gap)) / mde) if (mde and gap is not None) else None
    # which of the two measured faces is the sheet asking for this reading? The paired gap
    # is between the faces, so a sheet that IS one of them is told what the OTHER one
    # measured -- printing the gap as if it were "this sheet vs the card" would be a
    # sentence about two different books. If the face no longer prices this sheet's width
    # the role goes unverified, so the page cannot keep printing a clean reading for a
    # book the face never measured (r1280 family: a label that outlives its numbers).
    sheet_role = None
    if sheet in ("card", "ticket"):
        sheet_role = ("unverified" if sheet in moved else
                      {"card": "measured_card", "ticket": "measured_ticket"}[sheet])
    return {"state": state, "detail": detail, "sheet": sheet, "sheet_role": sheet_role,
            "verdict": derived, "published_verdict": published,
            "gap_pp": gap, "disagreement_pp": dis,
            "share_of_disagreement": round(share, 4) if share is not None else None,
            "resolution_pp": round(mde, 3) if mde is not None else None,
            "gap_over_resolution": (round(gap_over_mde, 3)
                                    if gap_over_mde is not None else None),
            "below_own_resolution": (None if gap_over_mde is None
                                     else bool(gap_over_mde < 1.0)),
            "power_target": res.get("power_target"),
            "paired_sd_pp": sd_p,
            "atlas_rung_pp": ed.get("atlas_rung_pp"),
            "capacity_rung_pp": ed.get("capacity_rung_pp"),
            "sign_flips": ed.get("sign_flips"),
            "sign_agreement": sign, "pairs": pairs,
            "positive_phases": pr.get("positive"),
            "min_pp": pr.get("min_pp"), "max_pp": pr.get("max_pp"),
            "spread_pp": pr.get("spread_pp"),
            "widths": widths, "age_days": age,
            "evidence_cutoff": cutoff, "asof": asof, "source": src}


def _next_decision(score_dates, last_bar, rebal=REBAL, start="2020-01-01"):
    """Trading bars until the next decision on the engine's own grid (no future dates exist)."""
    dates = [d for d in score_dates if d >= pd.Timestamp(start)]
    if last_bar not in dates:
        return None
    pos = dates.index(last_bar)
    return int(((pos // rebal) + 1) * rebal - pos)


# --------------------------------------------------------------------------- selftest
def accrual_window(idx):
    """Which bars the cash carry was averaged over.

    Three faces quote a cash yield and none of them say over what: this ticket's backtest mean,
    the book page's last-12-months roll, and the last quote. All three are correct and they differ
    by a factor of two, so the window travels with the number (r1167).
    """
    idx = pd.DatetimeIndex(idx)
    if len(idx) == 0:
        return None
    return {"first": str(idx[0].date()), "last": str(idx[-1].date()),
            "years": round((idx[-1] - idx[0]).days / 365.25, 2)}


def selftest():
    ok = total = 0

    def chk(name, cond, extra=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
            print("[ok] %s %s" % (name, extra))
        else:
            print("[FAIL] %s %s" % (name, extra))

    rng = np.random.default_rng(20261025)
    idx = pd.bdate_range("2020-01-01", periods=400)
    rm = pd.Series(rng.normal(0.0002, 0.01, len(idx)), index=idx)
    rp = 0.5 * rm
    beta = (rp.expanding(min_periods=2).cov(rm)
            / rm.expanding(min_periods=2).var()).dropna()
    chk("leg1 expanding beta recovers 0.5", float(np.max(np.abs(beta - 0.5))) < 1e-9,
        "maxerr=%.2e" % float(np.max(np.abs(beta - 0.5))))

    sched = k_schedule(rp, rm, 0.20, step=20)
    chk("leg2 k = target/beta clipped to 1", bool(sched) and
        all(abs(k - 0.4) < 1e-12 for _, k, _ in sched),
        "k=%.3f n=%d" % (sched[0][1], len(sched)))
    sched_hi = k_schedule(rp, rm, 5.0, step=20)     # target >> beta -> must clip at 1
    chk("leg3 k never exceeds 1 (no leverage)", all(k <= 1.0 for _, k, _ in sched_hi),
        "max=%.3f" % max(k for _, k, _ in sched_hi))

    f_idx = pd.DatetimeIndex(["2021-01-08", "2021-01-11", "2021-01-12"])
    rates = pd.Series([3.65, 3.65, 3.65], index=f_idx)
    cash, miss = BW.repo_daily_cash(f_idx, rates)
    chk("leg4 Fri->Mon cash earns 3 calendar days",
        abs(float(cash.iloc[1]) - 3.65 / 100.0 * 3 / 365.0) < 1e-15 and miss == 0,
        "mon=%.8f" % float(cash.iloc[1]))

    # leg4b: the cash carry must say which bars it averaged. Three live faces quote a cash yield
    # (this ticket's backtest mean 2.087%, the book page's 1y roll 1.313%, the last quote 1.09%)
    # and without the window they read as a contradiction (r1167).
    chk("leg4b the cash carry states the window it averaged",
        accrual_window(d2 := pd.DatetimeIndex(["2021-01-04", "2021-01-07"]))
        == {"first": "2021-01-04", "last": "2021-01-07", "years": 0.01}
        and accrual_window(pd.DatetimeIndex([])) is None,
        str(accrual_window(d2)))

    # leg4c-e: the cash half is priced in CNY at the rates the book really parks in. Three
    # windows of the SAME panel, one amount -- a multi-year mean quoted alone is a history,
    # not a forecast, and at 1.09% today vs a 1.4%+ trailing mean the difference is real money
    # on the ticket. Unreadable inputs must stay None instead of printing 0 (the r1261 class).
    _cm_idx = pd.bdate_range("2024-01-01", periods=40)
    _cm_fell = pd.Series([2.10] * 30 + [1.05] * 10, index=_cm_idx)
    _cm_a = cash_money(500000.0, _cm_fell, "2024-02-23", accrual_pct=2.10)
    chk("leg4c the cash half is priced in CNY at three rates off one panel",
        _cm_a["verdict"] == "RATES_FELL"
        and abs(_cm_a["spot"]["annual_cny"] - 500000.0 * 1.05 / 100.0) < 0.5
        and abs(_cm_a["mean_tail"]["annual_cny"] - 500000.0
                * float(_cm_fell.mean()) / 100.0) <= 1.0
        and abs(_cm_a["window"]["annual_cny"] - 500000.0 * 2.10 / 100.0) < 0.5,
        "%s spot=%.2f%% -> %s CNY" % (_cm_a["verdict"], _cm_a["spot"]["pct"],
                                      format(int(_cm_a["spot"]["annual_cny"]), ",")))
    _cm_flat = cash_money(500000.0, pd.Series([1.50] * 40, index=_cm_idx), "2024-02-23",
                          accrual_pct=1.50)
    chk("leg4d a steady quote is called steady and prices no spread",
        _cm_flat["verdict"] == "RATES_STEADY"
        and _cm_flat["spread_vs_tail_cny"] == 0
        and "别把这个差当成常常有" not in (_cm_flat["sentence"] or ""),
        "%s spread=%s" % (_cm_flat["verdict"], _cm_flat["spread_vs_tail_cny"]))
    _cm_none = cash_money(None, _cm_fell, "2024-02-23")
    _cm_absent = cash_money(500000.0, pd.Series(dtype=float), "2024-02-23")
    _cm_late = cash_money(500000.0, _cm_fell, "2019-01-01")
    chk("leg4e unreadable cash is None, never 0",
        _cm_none["verdict"] == "CANNOT_PRICE" and _cm_none["cash_amount_cny"] is None
        and _cm_none["spot"] is None
        and _cm_absent["verdict"] == "CANNOT_PRICE" and _cm_absent["spot"] is None
        and _cm_absent["cash_amount_cny"] == 500000.0
        and _cm_late["verdict"] == "CANNOT_PRICE" and _cm_late["spot"] is None
        and all(_x["sentence"] for _x in (_cm_none, _cm_absent, _cm_late)),
        "none/absent/late all CANNOT_PRICE with a sentence")

    # leg4zf-zk (r1750): the annual figures on this line were quotes, while the account pays
    # commission on every contract it rolls -- so the ticket said 一年赚 ¥7,188 one section
    # above a window that banks ¥356 net. Paired legs: the fee is rolls x the ladder table, a
    # zero-fee control returns the quote arithmetic, the roll count comes from the calendar
    # (never a 365 constant), the gross numbers do not move, and the sentence must say 入账.
    _cal_fake = ["2023-06-01", "2023-06-02", "2023-06-05"]   # 3 sessions in the trailing year
    _cm_fee = cash_money(500000.0, _cm_fell, "2024-02-23", accrual_pct=2.10,
                         cal=_cal_fake)
    _fee_pt = 0.1 / 1e4 * 3 * 100.0                        # GC001 in FEE_BP, 3 rolls
    chk("leg4zf the annual line nets the commission it charges (rolls x the ladder's table)",
        _cm_fee["rolls_per_year"] == 3
        and abs(_cm_fee["spot"]["net_pct"] - (1.05 - _fee_pt)) < 1e-6
        and abs(_cm_fee["spot"]["net_annual_cny"] - (5250.0 - 15.0)) < 0.6
        and _cm_fee["fee_cny_per_year"] == 15.0,
        "rolls=%s net_pct=%s net=%.0f fee=%.0f" % (
            _cm_fee["rolls_per_year"], _cm_fee["spot"]["net_pct"],
            _cm_fee["spot"]["net_annual_cny"], _cm_fee["fee_cny_per_year"]))
    _cm_zero = cash_money(500000.0, _cm_fell, "2024-02-23", accrual_pct=2.10,
                          cal=_cal_fake, fees={1: 0.0})
    chk("leg4zg a zero-fee control returns the quote arithmetic to the last digit",
        abs(_cm_zero["spot"]["net_pct"] - float(_cm_zero["spot"]["pct"])) < 1e-9
        and _cm_zero["spot"]["net_annual_cny"] == _cm_zero["spot"]["annual_cny"],
        "net=%s gross=%s" % (_cm_zero["spot"]["net_pct"], _cm_zero["spot"]["pct"]))
    _cm_year = cash_money(500000.0, _cm_fell, "2024-02-23")
    chk("leg4zi the roll count is read off the calendar, never a 365 constant",
        _cm_year["rolls_per_year"] is not None
        and 200 <= _cm_year["rolls_per_year"] <= 260
        and _cm_year["rolls_per_year"] != 365
        and _cm_year["fee_basis"] == "exchange_calendar",
        "rolls=%s basis=%s" % (_cm_year["rolls_per_year"], _cm_year["fee_basis"]))
    _sent_fee = _cm_fee.get("sentence") or ""
    chk("leg4zj the sentence says what lands, not only what the quote pays",
        "入账" in _sent_fee and "佣金" in _sent_fee and "毛" in _sent_fee
        and format(int(_cm_fee["spot"]["net_annual_cny"]), ",") in _sent_fee,
        _sent_fee[:170])
    chk("leg4zk the gross figures are untouched (a net twin is added, not substituted)",
        abs(_cm_fee["spot"]["annual_cny"] - 500000.0 * 1.05 / 100.0) < 0.5
        and abs(_cm_fee["window"]["annual_cny"] - 500000.0 * 2.10 / 100.0) < 0.5
        and abs(_cm_fee["mean_tail"]["annual_cny"]
                - 500000.0 * float(_cm_fell.mean()) / 100.0) <= 1.0,
        "gross spot=%s window=%s" % (_cm_fee["spot"]["annual_cny"],
                                      _cm_fee["window"]["annual_cny"]))

    # leg4zl-zn (r1751): the reading line still called this half "a parking spot that accrues
    # by the day", i.e. free to park, and said the ONLY difference among the numbers is which
    # rate segment you take -- true of the three gross figures, false of gross vs its net twin.
    # Paired legs: the reading names the commission per roll with this year's own counts; it
    # keeps the two kinds of difference apart; and with no fee it claims gross-only, naming no
    # fee figure at all.
    _read_fee = cash_read_md(_cm_fee, 0.57)
    _read_txt = "".join(_read_fee)
    chk("leg4zl the reading names the commission each roll, with the calendar's own count",
        len(_read_fee) == 2 and "不是免费" in _read_txt and "每滚一次" in _read_txt
        and "佣金" in _read_txt and "按天计息" in _read_txt
        and "**3** 次" in _read_txt and "¥15" in _read_txt,
        _read_txt[:170])
    chk("leg4zm rates and fees are two different differences, printed apart",
        "差别只来自取哪一段利率" in _read_txt and "与利率无关" in _read_txt
        and "入账" in _read_txt and _read_txt.index("毛**数") < _read_txt.index("与利率无关"),
        _read_fee[-1][:170])
    _cm_nf = dict(_cm_fee)
    for _k in ("rolls_per_year", "fee_bp_per_roll", "fee_cny_per_year"):
        _cm_nf[_k] = None
    _read_nf = cash_read_md(_cm_nf, 0.57)
    _nf_txt = "".join(_read_nf)
    chk("leg4zn without a fee the reading claims gross-only and names no fee figure",
        len(_read_nf) == 2 and "不是免费" in _nf_txt and "毛" in _nf_txt
        and "全年" not in _nf_txt and "¥15" not in _nf_txt
        and "入账" not in _nf_txt and "算不出来" in _nf_txt,
        _nf_txt[:170])

    # leg4f-h (r1718): the ticket's cash line and the book's headline were two calibers on the
    # same money -- one session's quote (1.26%) beside a window's net roll (1.77%). Paired legs:
    # the number must come off the published face, an agreeing rate must NOT be called a gap,
    # and an unreadable face must say so instead of borrowing the quote.
    _bk = {"pct": 1.7731, "source": IDLE_CASH_FACE, "asof": "2026-11-15T12:09:55",
           "book_cagr_without_pct": 11.55, "book_cagr_with_pct": 12.13}
    _cm_book = cash_money(568230.0, pd.Series([1.7732] * 40, index=_cm_idx),
                          "2024-02-23", accrual_pct=1.7732, book=_bk)
    chk("leg4f the ticket prices the same cash at the headline's rate",
        _cm_book["book_rate"] is not None
        and abs(_cm_book["book_rate"]["annual_cny"] - 568230.0 * 1.7731 / 100.0) < 0.5
        and abs(_cm_book["book_rate"]["gap_vs_spot_bp"] - 0.01) <= 0.02,
        "%s at %.4f%% -> %s CNY, gap %.2fbp"
        % (_cm_book["book_rate"]["source"], _cm_book["book_rate"]["pct"],
           _cm_book["book_rate"]["annual_cny"], _cm_book["book_rate"]["gap_vs_spot_bp"]))
    _same = [l for l in cash_book_rate_md(_cm_book) if "同一个口径" in l]
    _split = [l for l in cash_book_rate_md(_cm_book) if "不可相加" in l]
    chk("leg4g a rate within 1bp is one caliber, not a gap", len(_same) == 1 and not _split,
        "; ".join(_same)[:120])
    _cm_gap = cash_money(568230.0, pd.Series([1.26] * 40, index=_cm_idx), "2024-02-23",
                         accrual_pct=2.08, book=_bk)
    _split2 = [l for l in cash_book_rate_md(_cm_gap) if "不可相加" in l]
    chk("leg4h a quote 51bp off the headline names the gap and refuses to add them",
        len(_split2) == 1 and "同一个口径" not in "".join(cash_book_rate_md(_cm_gap)),
        "; ".join(_split2)[:140])
    _nobook = cash_money(568230.0, pd.Series([1.26] * 40, index=_cm_idx), "2024-02-23", book=None)
    _unv = cash_book_rate_md(_nobook)
    chk("leg4i an unreadable headline rate says cannot-verify, never borrows the quote",
        _nobook["book_rate"] is None and len(_unv) == 1 and "无法核验" in _unv[0]
        and "1.26" not in _unv[0] and "¥" not in _unv[0], "; ".join(_unv)[:120])
    _live = idle_cash_book_rate()
    _face_pct = None
    try:
        with open(os.path.join(PATHS.results_dir, IDLE_CASH_FACE), encoding="utf-8") as _f:
            _face_pct = (json.load(_f).get("readings") or {}).get("cash_vehicle_net_pct_on_window")
    except (OSError, ValueError):
        _face_pct = None
    chk("leg4j the live face is the single implementation (no second roll estimator)",
        _live is not None and _face_pct is not None
        and abs(float(_live["pct"]) - float(_face_pct)) < 1e-4,
        "live=%s face=%s" % (_live and _live["pct"], _face_pct))
    # leg4zo-zt (r1752): the 1.77% beside this cash is a whole-window average of a rate
    # that fell from 2.34% (2020) to 1.07% (2026), and the published vehicle face already
    # prints that fall year by year. "A year pays ¥10,075" read off the average is a budget
    # against a rate the most recent year did not pay. Paired legs: the table is read off
    # the face, the money is that year's own rate (not the average), a rising table is not
    # called a drop, and an absent table labels the average as an average.
    _bk_py = dict(_bk, per_year_net_pct={"2020": 2.335, "2024": 1.733, "2026": 1.065},
                  per_year_src=CASH_VEHICLE_FACE, evidence_cutoff="2026-11-13")
    _dec = _cash_book_decay_line(_bk_py, 568230.0)
    _dec_txt = "".join(_dec)
    _last_cny = int(round(568230.0 * 1.065 / 100.0))
    _avg_cny = int(round(568230.0 * 1.7731 / 100.0))
    chk("leg4zo the cash headline's rate is shown falling per year, with this year's money",
        len(_dec) == 1 and "2.335" in _dec_txt and "1.065" in _dec_txt
        and "2020" in _dec_txt and "2026" in _dec_txt
        and ("¥%s" % format(_last_cny, ",")) in _dec_txt
        and ("¥%s" % format(_avg_cny, ",")) in _dec_txt,
        _dec_txt[:200])
    chk("leg4zp the year's money is that year's own rate, not the average",
        _last_cny != _avg_cny
        and ("少 ¥%s" % format(_avg_cny - _last_cny, ",")) in _dec_txt,
        _dec_txt[:200])
    _up_txt = "".join(_cash_book_decay_line(
        dict(_bk, per_year_net_pct={"2024": 1.0, "2026": 2.0},
             per_year_src=CASH_VEHICLE_FACE), 568230.0))
    chk("leg4zq a rising table is not called a drop",
        "多 ¥" in _up_txt and "少 Y" not in _up_txt, _up_txt[:160])
    _no_txt = "".join(_cash_book_decay_line(dict(_bk), 568230.0))
    chk("leg4zr a face without the per-year table labels the average as an average",
        "不把它当今年" in _no_txt and format(_avg_cny, ",") not in _no_txt
        and format(_last_cny, ",") not in _no_txt, _no_txt[:160])
    _lp = idle_cash_book_rate()
    chk("leg4zs the per-year table is read off the published vehicle, not typed here",
        isinstance((_lp or {}).get("per_year_net_pct"), dict)
        and len(_lp["per_year_net_pct"]) >= 5
        and (_lp.get("per_year_src") == CASH_VEHICLE_FACE),
        "years=%s src=%s" % (len((_lp or {}).get("per_year_net_pct") or {}),
                             (_lp or {}).get("per_year_src")))
    _cm_py = cash_money(568230.0, pd.Series([1.7732] * 40, index=_cm_idx),
                        "2024-02-23", accrual_pct=1.7732, book=_bk_py)
    _md_py = "".join(cash_book_rate_md(_cm_py))
    chk("leg4zt the ticket prints the decay line beside the headline, from the face",
        "按年拆开" in _md_py and "2.335" in _md_py and "1.065" in _md_py, _md_py[:220])


    # leg4p-r (r1747): the two book CAGRs on the cash line are the engine as coded, while the
    # card claims decide-at-close(d) -> fill-at-open(d+1). The ticket now prints the declared
    # arm beside them. Paired legs: the sentence must carry both arms and the gap; a face
    # without the arm must say cannot-verify instead of letting the as-coded pair pass.
    _bk_dec = {"pct": 1.7731, "source": IDLE_CASH_FACE, "asof": "2026-11-16T01:48:21",
               "book_cagr_without_pct": 11.55, "book_cagr_with_pct": 12.13,
               "basis": "as_coded", "declared_gap_pp": -2.43,
               "declared": {"cagr_without_pct": 9.12, "cagr_with_pct": 9.70,
                            "sharpe_with": 0.926, "maxdd_with_pct": -11.98, "lag": 1}}
    _cm_dec = cash_money(568230.0, pd.Series([1.7732] * 40, index=_cm_idx),
                         "2024-02-23", accrual_pct=1.7732, book=_bk_dec)
    _basis = [l for l in cash_book_rate_md(_cm_dec) if "按引擎现在的写法" in l]
    chk("leg4p the declared arm is printed beside the as-coded headline, with its gap",
        len(_basis) == 1 and "9.12" in _basis[0] and "9.70" in _basis[0]
        and "0.926" in _basis[0] and "2.43" in _basis[0] and "11.55" in _basis[0],
        "; ".join(_basis)[:160])
    _bk_nodec = {k: v for k, v in _bk_dec.items() if k not in ("declared", "declared_gap_pp")}
    _cm_nodec = cash_money(568230.0, pd.Series([1.7732] * 40, index=_cm_idx),
                           "2024-02-23", accrual_pct=1.7732, book=_bk_nodec)
    _unv2 = [l for l in cash_book_rate_md(_cm_nodec) if "无法核验" in l]
    _all2 = "".join(cash_book_rate_md(_cm_nodec))
    chk("leg4q a face without the declared arm says cannot-verify, never borrows as-coded",
        len(_unv2) == 1 and "11.55" not in _all2 and "9.12" not in _all2,
        "; ".join(_unv2)[:160])
    _face_dec = None
    try:
        with open(os.path.join(PATHS.results_dir, IDLE_CASH_FACE), encoding="utf-8") as _f:
            _face_dec = ((json.load(_f).get("arms") or {}).get("declared") or {}).get("cagr_with_pct")
    except (OSError, ValueError):
        _face_dec = None
    _live_dec = ((_live or {}).get("declared") or {}).get("cagr_with_pct")
    chk("leg4r the declared arm is read off the face, not a second computation",
        _face_dec is not None and _live_dec is not None
        and abs(float(_live_dec) - float(_face_dec)) < 1e-6,
        "live=%s face=%s" % (_live_dec, _face_dec))

    _off = cash_book_rate_md(_cm_dec, basis=False)
    _on = cash_book_rate_md(_cm_dec)
    chk("leg4s a caller that prints the arms itself can skip the sentence (no double talk)",
        not any("按引擎现在的写法" in l for l in _off)
        and any("按引擎现在的写法" in l for l in _on)
        and len(_on) == len(_off) + 1,
        "off=%d on=%d" % (len(_off), len(_on)))

    # leg4s2 (r1756): the carry section and the headline print the same 0-cash number, while
    # the two "with cash" numbers beside it differ. The ticket must forward the shared sentence
    # (one implementation, in the page module) and quote the headline's own number -- read off
    # the face, never hand-copied, so this leg cannot pass on a stale constant.
    _zl_cs = {"zero_pct": 11.55, "observed_pct": 12.59, "cash_share": 0.5638,
              "rate_observed_pct": 2.08}
    _zl = cash_zero_baseline_md(_zl_cs)
    _zl_txt = "\n".join(_zl)
    _br_live = idle_cash_book_rate() or {}
    # r1774: the shared implementation has TWO branches and its own selftest pins both: when
    # the section's zero number equals the headline's, the sentence says it IS the same number;
    # when the published face has since moved, it says the two baselines are not the same and
    # must not be substituted. This leg pinned one phrase, so it went red the moment the idle
    # cash face was re-derived at a new bar (11.55 section vs 11.45 headline) while the
    # sentence was working exactly as designed. Read the branch the numbers decide instead.
    _base = _br_live.get("book_cagr_without_pct")
    _with = _br_live.get("book_cagr_with_pct")
    _same_branch = (_base is not None
                    and abs(float(_zl_cs["zero_pct"]) - float(_base)) < 0.005)
    chk("leg4s2 zero baseline: the ticket forwards the shared sentence and names the same "
        "0-cash arm as its own headline",
        bool(_zl) and ("同一个数" if _same_branch else "不能互相替代") in _zl_txt
        and _base is not None and _with is not None
        and ("%.2f%%" % float(_base)) in _zl_txt
        and ("%.2f%%" % float(_with)) in _zl_txt,
        "branch=%s | %s" % ("same" if _same_branch else "differ", _zl_txt[:240]))

    # leg4t-w (r1749): the honest face used to tell the operator to run a 1/7/14-day ladder and
    # stopped there, as if the advice were free. The desk has priced it since: a ladder whose
    # rungs mature before the next decision bar holds, a ladder pinned to 7/14/28 calendar days
    # does not. Paired legs: the caveat carries both arms and the blocked share; a missing face
    # and a face that fails its own control both refuse to recommend anything.
    _clg_face = {"evidence_cutoff": "2026-11-13",
                 "config": {"ladder": ["GC007", "GC014", "GC028"],
                            "tenor_days": {"GC007": 7, "GC014": 14, "GC028": 28}},
                 "readings": {"verdict": "CALLABLE_LADDER_HOLDS",
                              "control_reproduces_published_cells": True,
                              "controls": {"gc001_roll": {"stats": {"cagr": 0.1213}}},
                              "arms": {"locked": {"cagr": 0.0898,
                                                  "blocked_share_of_asks": 0.880385,
                                                  "blocked_events": 55,
                                                  "worst_short": 0.55101},
                                       "callable": {"cagr": 0.1215}}}}
    _clg = cash_ladder_caveat(face=_clg_face)
    chk("leg4t the ladder caveat carries the price of the ladder it recommends",
        _clg["verdict"] == "CALLABLE_LADDER_HOLDS"
        and "12.15" in _clg["line"] and "8.98" in _clg["line"]
        and "12.13" in _clg["line"] and "88.0%" in _clg["line"]
        and "55" in _clg["line"] and "调仓日历" in _clg["line"]
        and "7/14/28 天" in _clg["line"] and "GC007" not in _clg["line"],
        str(_clg["line"])[:170])
    _clg_none = cash_ladder_caveat(face={})
    chk("leg4u a missing lock-gap face refuses to recommend any tenor structure",
        "不推荐任何期限结构" in (_clg_none["line"] or "")
        and "8.98" not in (_clg_none["line"] or ""), str(_clg_none["line"])[:170])
    _clg_bad = json.loads(json.dumps(_clg_face))
    _clg_bad["readings"]["control_reproduces_published_cells"] = False
    _clg_ctl = cash_ladder_caveat(face=_clg_bad)
    chk("leg4v a face that fails its own control is not quoted",
        "不引用" in (_clg_ctl["line"] or "") and "12.15" not in (_clg_ctl["line"] or ""),
        str(_clg_ctl["line"])[:170])
    _live_clg = cash_ladder_caveat()
    try:
        _live_cal = float((((_live_clg.get("arms") or {}).get("callable") or {})
                           .get("cagr"))) * 100.0
    except (TypeError, ValueError):
        _live_cal = None
    chk("leg4w the caveat on the live desk quotes the published arm, not a fixture",
        _live_cal is not None and ("%.2f" % _live_cal) in (_live_clg["line"] or ""),
        "live=%.2f line=%s" % (_live_cal or -1, str(_live_clg["line"])[:120]))

    # leg4k-o (r1719): the two calibers above both price windows that already happened. Paired
    # legs on the forward one: the money must be the rate arithmetic on real calendar days, moving
    # the next decision bar must move it, an unreadable headline must say cannot-verify, a closed
    # window must refuse to price, and the sentence must name both dates (never "today").
    _cal_fx = ["2024-02-23", "2024-02-26", "2024-02-27"]
    _cf = cash_forward_window(_cm_gap, "2024-03-08", cal=_cal_fx)
    _want_days = (pd.Timestamp("2024-03-08") - pd.Timestamp("2024-02-26")).days
    _want_spot = 568230.0 * 1.26 / 100.0 * _want_days / 365.0
    chk("leg4k the forward window pays rate*calendar_days/365 on the next session",
        _cf["verdict"] == "TWO_RATES" and _cf["start_session"] == "2024-02-26"
        and _cf["calendar_days"] == _want_days
        and abs(_cf["spot"]["cny"] - _want_spot) <= 0.51,
        "start=%s days=%s spot=%s want %.1f" % (_cf["start_session"], _cf["calendar_days"],
                                                _cf["spot"] and _cf["spot"]["cny"], _want_spot))
    _cf_far = cash_forward_window(_cm_gap, "2024-03-19", cal=_cal_fx)
    chk("leg4l a longer window scales the money (not a frozen constant)",
        _cf_far["calendar_days"] == 2 * _want_days
        and abs(_cf_far["spot"]["cny"] / max(_cf["spot"]["cny"], 1.0) - 2.0) <= 0.02
        and abs(_cf_far["book"]["cny"] / max(_cf["book"]["cny"], 1.0) - 2.0) <= 0.02,
        "days %s->%s cny %s->%s" % (_cf["calendar_days"], _cf_far["calendar_days"],
                                    _cf["spot"]["cny"], _cf_far["spot"]["cny"]))
    _cf_nb = cash_forward_window(_nobook, "2024-03-08", cal=_cal_fx)
    chk("leg4m an unreadable headline leaves only one rate and says cannot-verify",
        _cf_nb["verdict"] == "ONE_RATE_ONLY" and _cf_nb["book"] is None
        and "无法核验" in _cf_nb["sentence"] and "1.7731" not in _cf_nb["sentence"],
        _cf_nb["sentence"][:140])
    _cf_closed = cash_forward_window(_cm_gap, "2024-02-26", cal=_cal_fx)
    chk("leg4n a decision bar on the start session has no days to price",
        _cf_closed["verdict"] == "WINDOW_CLOSED" and _cf_closed["spot"] is None
        and _cf_closed["sentence"], _cf_closed["sentence"][:120])
    _cf_md = " ".join(cash_forward_md(_cf))
    chk("leg4o the forward line names both dates and never says today",
        "2024-02-26" in _cf_md and "2024-03-08" in _cf_md and "今天" not in _cf_md
        and "假设利率不动" in _cf_md, _cf_md[:160])

    # leg4x-za (r1749): the forward window priced a QUOTE, while the ledger that will actually
    # hold the money is charged commission on every contract it buys -- so the printed figure was
    # gross, and at today's 1.26% roughly a quarter of it never reaches the account. Paired legs:
    # the fee is the roll count times the ladder's own fee table (no second assumption), a
    # zero-fee control returns the quote arithmetic, the pure-rate gap is measured on the net arm,
    # and the sentence must say what the account banks rather than what the quote pays.
    _cal_fx2 = [str(d.date()) for d in pd.bdate_range("2024-02-23", "2024-03-20")]
    _cf_fee = cash_forward_window(_cm_gap, "2024-03-08", cal=_cal_fx2)
    _want_rolls = sum(1 for _d in _cal_fx2 if "2024-02-26" <= _d < "2024-03-08")
    _want_fee = round(568230.0 * 0.1 / 1e4 * _want_rolls, 0)
    chk("leg4x the window's fee is the roll count times the ladder's own fee table",
        _cf_fee["rolls"] == _want_rolls and _cf_fee["fee_bp_per_roll"] == 0.1
        and abs(_cf_fee["fee_cny"] - _want_fee) <= 0.51
        and abs(_cf_fee["spot_net"]["cny"] - (_cf_fee["spot"]["cny"] - _want_fee)) <= 0.51,
        "rolls=%s fee=%s gross=%s net=%s" % (_cf_fee["rolls"], _cf_fee["fee_cny"],
                                             _cf_fee["spot"]["cny"], _cf_fee["spot_net"]["cny"]))
    _cf_free = cash_forward_window(_cm_gap, "2024-03-08", cal=_cal_fx2, fees={1: 0.0})
    chk("leg4y a zero-fee control returns the quote arithmetic (the fee is the only difference)",
        abs(_cf_free["spot_net"]["cny"] - _cf_free["spot"]["cny"]) <= 0.51
        and abs(_cf_free["gap_bp"] - _cf_free["gap_bp_gross"]) <= 0.01,
        "net=%s gross=%s gap=%s/%s" % (_cf_free["spot_net"]["cny"], _cf_free["spot"]["cny"],
                                       _cf_free["gap_bp"], _cf_free["gap_bp_gross"]))
    chk("leg4z the pure-rate gap is measured on the net arm, not on the quote",
        abs(_cf_fee["gap_bp"]
            - (_cf_fee["book"]["pct"] - _cf_fee["spot_net"]["pct"]) * 100.0) <= 0.02
        and _cf_fee["gap_bp"] > _cf_fee["gap_bp_gross"],
        "net-gap=%.2f gross-gap=%.2f" % (_cf_fee["gap_bp"], _cf_fee["gap_bp_gross"]))
    # A zero-fee control cannot see a unit error, and the first version of this leg proved it:
    # the annualised net printed the quote's own 1.26% because the fee was subtracted as a
    # fraction from a percentage. Pin the SIZE of the deduction, not just its sign.
    _want_net_pct = 1.26 - 0.1 / 1e4 * _want_rolls * 365.0 * 100.0 / 11.0
    chk("leg4zb a positive fee lowers the annualised net by its own size (a unit check)",
        abs(_cf_fee["spot_net"]["pct"] - _want_net_pct) <= 0.02
        and _cf_fee["spot_net"]["pct"] < _cf_fee["spot"]["pct"] - 0.2,
        "net_pct=%s want=%.4f quote=%s" % (_cf_fee["spot_net"]["pct"], _want_net_pct,
                                           _cf_fee["spot"]["pct"]))
    _cf_pre = dict(_cf_fee)
    for _k in ("fee_cny", "spot_net", "rolls", "fee_bp_per_roll"):
        _cf_pre.pop(_k, None)
    _pre_md = " ".join(cash_forward_md(_cf_pre))
    chk("leg4zc a pre-fee block says its figure is gross instead of inheriting the new caliber",
        "毛收" in _pre_md and "重出票据" in _pre_md, _pre_md[-220:])
    chk("leg4za the sentence says what the account banks, not what the quote pays",
        "毛收" in _cf_fee["sentence"] and "入账" in _cf_fee["sentence"]
        and ("滚 **%d 次**" % _want_rolls) in _cf_fee["sentence"]
        and "佣金" in _cf_fee["sentence"], _cf_fee["sentence"][:170])

    # leg5: the incremental ledger reproduces the engine on a hand-built path
    d2 = pd.DatetimeIndex(["2021-01-04", "2021-01-05", "2021-01-06", "2021-01-07"])
    rp2 = pd.Series([0.0, 0.01, -0.02, 0.0], index=d2)
    rf2 = pd.Series(0.0, index=d2)
    k2 = pd.Series([0.5, 0.5, 0.2, 0.2], index=d2)
    st, rows = accrue({"inception": "2021-01-04", "nav": 1.0, "last_k": None},
                      list(d2), rp2, rp2 * 2, k2, rf2, {})
    want = 1.0 * (1.0 + 0.5 * 0.01) * (1.0 + 0.2 * -0.02 - 0.3 * COST_BP / 10000.0)
    chk("leg5 ledger matches hand path (incl |dk| cost)",
        abs(st["nav"] - want) < 1e-12, "got %.10f want %.10f" % (st["nav"], want))

    # leg6: k idempotent -- re-running the same bars adds nothing
    st2, rows2 = accrue(st, list(d2), rp2, rp2 * 2, k2, rf2, {})
    chk("leg6 accrual is idempotent by bar", len(rows2) == 0, "added=%d" % len(rows2))

    # leg7: idle capital earns the repo rate
    kz = pd.Series(0.5, index=d2)
    rfz = pd.Series(0.01 / 252.0, index=d2)
    st3, _ = accrue({"inception": "2021-01-04", "nav": 1.0, "last_k": None},
                    list(d2), pd.Series(0.0, index=d2), pd.Series(0.0, index=d2),
                    kz, rfz, {})
    # four bars (not three): the fixture has four dates, and the un-invested half is 1-k
    want3 = (1.0 + (1.0 - 0.5) * 0.01 / 252.0) ** len(d2)
    chk("leg7 cash leg accrues on the un-invested half",
        abs(st3["nav"] - want3) < 1e-12, "got %.10f want %.10f" % (st3["nav"], want3))

    # leg8: ticket weights sum to 1 and never overspend NAV
    sc = pd.Series({"AAA": 3.0, "BBB": 2.0, "CCC": 1.0})
    px = pd.Series({"AAA": 3.31, "BBB": 12.7, "CCC": 0.777})
    tk = build_ticket(sc, px, 0.20, 1_000_000.0, n_hold=3)
    tot_w = sum(r["weight"] for r in tk["order"]) + tk["cash_weight"]
    spent = sum(r["amount"] for r in tk["order"])
    chk("leg8 ticket weights sum to 1, spend <= NAV",
        abs(tot_w - 1.0) < 1e-4 and spent <= 1_000_000.0 + 1e-6 and
        abs(tk["book_amount"] + tk["cash_amount"] - 1_000_000.0) < 1e-6,
        "w=%.6f spent=%.2f cash=%.2f" % (tot_w, spent, tk["cash_amount"]))

    # leg9: whole lots only
    chk("leg9 ticket quantities are whole lots",
        all(r["shares"] is None or r["shares"] % LOT == 0 for r in tk["order"]))

    # leg12/13: the width disclosure prices this ticket against the card's own width,
    # and stays silent-and-honest (None) rather than inventing a zero when the audit or
    # the card artefact is missing. Fixtures, not the live files.
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        audit_p = os.path.join(td, "audit.json")
        with open(audit_p, "w", encoding="utf-8") as f:
            json.dump({"evidence_cutoff": "2026-10-23", "rows": [
                {"n_hold": 5, "book": {"cagr": 0.1105, "sharpe": 1.353, "maxdd": -0.0601}},
                {"n_hold": 12, "book": {"cagr": 0.0953, "sharpe": 1.560, "maxdd": -0.0417}}]}, f)
        # card_dir pointed at nothing: the live card's rule must not leak into a fixture
        # (the audit below carries one arm, which is then used and named).
        wd = width_disclosure(card_n=12, audit_path=audit_p,
                              card_dir=os.path.join(td, "no_card"))
        chk("leg12 width disclosure reads the two rows and their difference",
            bool(wd) and wd["ticket_names"] == 5 and wd["card_names"] == 12
            and abs(wd["delta_ticket_minus_card"]["cagr_pp"] - 1.52) < 1e-9
            and abs(wd["delta_ticket_minus_card"]["sharpe"] + 0.207) < 1e-9,
            "delta=%s" % (wd["delta_ticket_minus_card"] if wd else None))
        chk("leg13 missing width row -> None (no silent zero)",
            width_disclosure(card_n=99, audit_path=audit_p) is None
            and width_disclosure(card_n=12, audit_path=os.path.join(td, "nope.json")) is None)

        # leg14: the card width comes off the card's pointer chain, not a constant
        cd = os.path.join(td, "prod")
        os.makedirs(cd)
        with open(os.path.join(cd, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"file": "PRODUCTION-2026-10-23.json"}, f)
        with open(os.path.join(cd, "PRODUCTION-2026-10-23.json"), "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 12}}, f)
        chk("leg14 card width read from the card pointer chain",
            card_width(cd) == 12 and card_width(os.path.join(td, "absent")) is None,
            "read=%s" % card_width(cd))

        # leg15: latest.json may BE the card (live shape) or point at it -- the fixture
        # above only proved the pointer shape, and the live run then said "unavailable".
        cd2 = os.path.join(td, "prod2")
        os.makedirs(cd2)
        with open(os.path.join(cd2, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 12}, "sheet": {}}, f)
        chk("leg15 latest.json holding the card itself is read too",
            card_width(cd2) == 12, "read=%s" % card_width(cd2))
        chk("leg16 live wiring: real card x real audit produce a disclosure",
            (width_disclosure() is not None) if os.path.exists(AUDIT_PATH) else True,
            "card=%s audit=%s" % (card_width(), os.path.exists(AUDIT_PATH)))

        # leg17/18 -> numbered 27/28 (17/18 were taken by the decision-bar and card_book
        # legs below): the audit now carries BOTH leverage rules, so a lookup keyed on the
        # name count alone returns whichever arm was written last (r1280's "last arm
        # silently wins" class, one file over). The ticket's cell must be the BETA row
        # even though a vol row with the same n_hold exists further down the file, and
        # the two width effects must be reported as separate arms.
        audit2 = os.path.join(td, "audit2.json")
        with open(audit2, "w", encoding="utf-8") as f:
            json.dump({"evidence_cutoff": "2026-10-26", "rows": [
                {"n_hold": 5, "rule": "beta", "book": {"cagr": 0.1104, "sharpe": 1.352,
                                                       "maxdd": -0.0601, "vol": 0.0816}},
                {"n_hold": 12, "rule": "beta", "book": {"cagr": 0.0952, "sharpe": 1.561,
                                                        "maxdd": -0.0417, "vol": 0.061}},
                {"n_hold": 5, "rule": "vol", "book": {"cagr": 0.1169, "sharpe": 1.352,
                                                      "maxdd": -0.0756, "vol": 0.0865}},
                {"n_hold": 12, "rule": "vol", "book": {"cagr": 0.119, "sharpe": 1.357,
                                                       "maxdd": -0.0795, "vol": 0.0876}}]}, f)
        cd_arm = os.path.join(td, "prod_arm")
        os.makedirs(cd_arm, exist_ok=True)
        with open(os.path.join(cd_arm, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 12, "vol_target": 0.08}}, f)
        wd2 = width_disclosure(card_n=12, audit_path=audit2, card_dir=cd_arm)
        chk("leg27 width lookup keyed by (names, rule): ticket cell is the beta arm, "
            "not whichever arm was written last",
            bool(wd2) and abs(wd2["ticket"]["cagr"] - 0.1104) < 1e-12
            and abs(wd2["card"]["cagr"] - 0.119) < 1e-12
            and wd2["ticket_rule"] == "beta" and wd2["card_rule"] == "vol",
            "ticket=%s card=%s" % (wd2["ticket"]["cagr"] if wd2 else None,
                                   wd2["card"]["cagr"] if wd2 else None))
        chk("leg28 same-rule width effect reported per arm, and the published faces "
            "compared as a diagonal",
            bool(wd2) and abs(wd2["width_effect"]["beta"]["pp"] + 1.52) < 1e-9
            and abs(wd2["width_effect"]["vol"]["pp"] - 0.21) < 1e-9
            and abs(wd2["delta_ticket_minus_card"]["cagr_pp"] + 0.86) < 1e-9,
            "arms=%s diag=%.2f" % (wd2["width_effect"] if wd2 else None,
                                   (wd2["delta_ticket_minus_card"]["cagr_pp"] if wd2 else 0)))

        # leg17: the ticket ranks on the engine's last DECISION bar, not the panel's last
        # bar. Until r1277 it ranked slip.index[-1], so the ticket traded five names the
        # book never held (2026-10-23 ticket vs the 2026-10-14 book in force: disjoint).
        gd = list(pd.bdate_range("2021-01-04", periods=45))
        rebal_t = 20
        dec_bar = gd[(len(gd) - 1) // rebal_t * rebal_t]
        chk("leg17 ticket ranks on the last grid decision bar",
            dec_bar == gd[40] and dec_bar != gd[-1],
            "dec=%s last=%s" % (dec_bar.date(), gd[-1].date()))
        # leg18: card_book reads the sheet off the pointer chain and the ticket's N names
        # are a prefix of it when both rank on the same bar (cross-artefact agreement).
        cd3 = os.path.join(td, "prod3")
        os.makedirs(cd3)
        syms = ["A%03d" % i for i in range(6)]
        with open(os.path.join(cd3, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 6},
                       "feed_status": {"status": "stale_feed", "ticket_bar": "2026-10-23"},
                       "sheet": {"as_of_bar": "2026-10-23",
                                 "book_decided_at": "2026-10-14", "risk_scale": 0.7008,
                                 "legs": [{"symbol": s} for s in syms]}}, f)
        cb = card_book(cd3)
        chk("leg18 card_book reads the held book off the card",
            bool(cb) and cb["decided_at"] == "2026-10-14" and cb["symbols"] == syms
            and card_book(os.path.join(td, "absent")) is None,
            "decided_at=%s n=%s" % (cb and cb["decided_at"], cb and len(cb["symbols"])))
        chk("leg19 ticket names are a prefix of the card's book",
            cb["symbols"][:3] == syms[:3] and cb["symbols"][:3] != syms[3:6])

    # leg10: a short universe yields no ticket rather than a partial one
    chk("leg10 insufficient picks -> no ticket",
        build_ticket(pd.Series({"AAA": 1.0}), px, 0.2, 1e6, n_hold=3) is None)

    # leg11: k in force lags the decision by exactly one bar
    sched2 = [(idx[5], 0.7, 0.3)]
    kv = in_force(sched2, idx)
    chk("leg11 decision applies from the next bar", bool(np.isnan(kv.iloc[5]))
        and abs(float(kv.iloc[6]) - 0.7) < 1e-12, "k5=%s k6=%.3f" % (kv.iloc[5], kv.iloc[6]))

    # legs 20-24: the ticket must answer "is this priced off a current bar?" by itself,
    # because every other leg grades the panel by the panel (r1286/r1287).
    cal = ["2026-10-21", "2026-10-22", "2026-10-23", "2026-10-26"]
    cur = feed_status(cal, "2026-10-26", "2026-10-26", "in_sync")
    chk("leg20 ticket on the newest official bar reads current",
        cur["status"] == "current" and cur["lag_days"] == 0,
        "status=%s lag=%s" % (cur["status"], cur["lag_days"]))
    lag1 = feed_status(cal, "2026-10-23", "2026-10-26", "source_lag")
    chk("leg21 one unpublished day reads as a 1-day lag (Fri->Mon costs 1, not 3)",
        lag1["status"] == "stale_feed" and lag1["lag_days"] == 1,
        "status=%s lag=%s" % (lag1["status"], lag1["lag_days"]))
    gap = feed_status(cal, "2026-10-22", "2026-10-26", "panel_gap")
    chk("leg22 a stopped feed outranks the plain lag",
        gap["status"] == "feed_broken" and gap["lag_days"] == 2,
        "status=%s lag=%s" % (gap["status"], gap["lag_days"]))
    unk = feed_status(cal, "2026-10-23", None, "in_sync")
    chk("leg23 no calendar reads unknown, never current", unk["status"] == "unknown",
        "status=%s" % unk["status"])
    md = card(None, None, None, "2026-10-23", 0.2,
              {"inception": "2024-01-01", "feed": lag1})
    chk("leg24 the stale warning reaches the one-page face a human reads",
        "\u26a0" in md and "stale_feed" in md, "chars=%d" % len(md))

    # leg24b/c (r1348): the sheet prints one realised drawdown, but the bootstrap arms put
    # the p5 several pp deeper. A tail quoted without its block is a sentence without its
    # parameter, so the sheet must carry both -- and must say 'unpublished' when absent.
    _db_keep = glob.glob
    try:
        doc = {"evidence_cutoff": "2026-10-29", "arms": [{"block": 5}, {"block": 250}],
               "spread": {"maxdd_p5": {"min": -0.2502, "max": -0.1708},
                          "maxdd_p50": {"min": -0.1459, "max": -0.1214},
                          "dd_break_share": {"min": 0.011, "max": 0.161}}}
        glob.glob = lambda *a, **k: [os.path.join("X", "BLOCKS-2026-10-29.json")]
        _open = open

        class _F:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a):
                return json.dumps(doc)

        import builtins
        builtins.open = lambda *a, **k: _F()
        try:
            band = drawdown_band()
            md_band = card(None, None, None, "2026-10-29", 0.2, {"inception": "2024-01-01"})
        finally:
            builtins.open = _open
        chk("leg24b sheet carries the drawdown band with its block set",
            band is not None and "-25.0%" in md_band and "5/250" in md_band,
            "band=%s" % (band or {}).get("block_set"))
        glob.glob = lambda *a, **k: []
        chk("leg24c no band on disk is disclosed, never invented",
            drawdown_band() is None
            and "无自助带在盘" in card(None, None, None, "2026-10-29", 0.2,
                                       {"inception": "2024-01-01"}))
    finally:
        glob.glob = _db_keep

    # legs 25-26: two faces can share a decision bar and still price a day apart -- on a
    # HOLD bar the vol overlay re-sizes weights and the cash slot every single day, so the
    # priced bar has to travel with the book (r1290: card at 10-23/stale_feed, ticket at
    # 10-26/current, and nothing in either face said so).
    import shutil
    import tempfile
    cdt = tempfile.mkdtemp()
    try:
        with open(os.path.join(cdt, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"feed_status": {"status": "stale_feed", "ticket_bar": "2026-10-23"},
                       "sheet": {"as_of_bar": "2026-10-23", "book_decided_at": "2026-10-14",
                                 "legs": [{"symbol": "AAA"}]}}, f)
        cbo = card_book(cdt)
        chk("leg25 card_book carries the priced bar and its feed status",
            cbo["priced_bar"] == "2026-10-23" and cbo["feed_status"] == "stale_feed",
            "bar=%s feed=%s" % (cbo.get("priced_bar"), cbo.get("feed_status")))
        md_split = card(None, None, None, "2026-10-26", 0.2,
                        {"inception": "2024-01-01", "feed": cur,
                         "agreement": {"card_decided_at": cbo["decided_at"],
                                       "ticket_book_decided_at": "2026-10-14",
                                       "same_decision_bar": True,
                                       "card_priced_bar": cbo["priced_bar"],
                                       "card_feed_status": cbo["feed_status"],
                                       "ticket_priced_bar": "2026-10-26",
                                       "same_priced_bar": False}})
        chk("leg26 a one-day-stale card is flagged despite a matching decision bar",
            "\u26a0" in md_split and "两张面定价不在同一天" in md_split
            and "一致=True" in md_split, "chars=%d" % len(md_split))
        _pf_split = {"faces": {"card": "2026-10-23", "ticket": "2026-10-26",
                               "page": "2026-10-26"},
                     "verdict": "DIFFERENT_DAYS",
                     "detail": "priced on different bars: card 2026-10-23 / ticket 2026-10-26 "
                               "/ page 2026-10-26",
                     "missing": [], "same_day": False}
        md_pf = card(None, None, None, "2026-10-26", 0.2,
                     {"inception": "2024-01-01", "feed": cur,
                      "agreement": {"card_decided_at": cbo["decided_at"],
                                    "ticket_book_decided_at": "2026-10-14",
                                    "same_decision_bar": True,
                                    "card_priced_bar": cbo["priced_bar"],
                                    "card_feed_status": cbo["feed_status"],
                                    "ticket_priced_bar": "2026-10-26",
                                    "same_priced_bar": False},
                      "priced_faces": _pf_split})
        chk("leg26b the sheet names WHICH of the three papers is the stale one",
            "不是同一天" in md_pf and "卡片 2026-10-23" in md_pf
            and "CEO 一页纸 2026-10-26" in md_pf, "chars=%d" % len(md_pf))
        _pf_missing = {"faces": {"card": "2026-10-26", "ticket": "2026-10-26", "page": None},
                       "verdict": "UNKNOWN", "detail": "no pricing day on: page",
                       "missing": ["page"], "same_day": None}
        md_pf_unk = card(None, None, None, "2026-10-26", 0.2,
                         {"inception": "2024-01-01", "feed": cur,
                          "agreement": {"card_decided_at": cbo["decided_at"],
                                        "ticket_book_decided_at": "2026-10-14",
                                        "same_decision_bar": True,
                                        "card_priced_bar": cbo["priced_bar"],
                                        "card_feed_status": cbo["feed_status"],
                                        "ticket_priced_bar": "2026-10-26",
                                        "same_priced_bar": True},
                          "priced_faces": _pf_missing})
        chk("leg26c a missing paper reads unknown, never same-day",
            "无法判断" in md_pf_unk and "同一天**：" not in md_pf_unk,
            "chars=%d" % len(md_pf_unk))
    finally:
        shutil.rmtree(cdt, ignore_errors=True)

    # ---- card-config ticket (r1333): the executable face must be the card's own book
    cdt = tempfile.mkdtemp()
    try:
        legs = [{"symbol": "AAA", "name": "a", "class": "equity", "weight": 0.2,
                 "ref_price": 2.0, "lots_100": 100000, "amount_cny": 200000.0,
                 "actual_amount_cny": 200000.0},
                {"symbol": "BBB", "name": "b", "class": "equity", "weight": 0.25,
                 "ref_price": 5.0, "lots_100": 50000, "amount_cny": 250000.0,
                 "actual_amount_cny": 250000.0},
                {"symbol": "CCC", "name": "c", "class": "equity", "weight": 0.25,
                 "ref_price": 1.0, "lots_100": 250000, "amount_cny": 250000.0,
                 "actual_amount_cny": 250000.0}]
        card_doc = {"config": {"n_hold": 3, "rebal": 20, "vol_target": 0.08,
                              "capital_cny": 1000000.0, "cost_bp_per_side": 10.0},
                    "feed_status": {"status": "current", "ticket_bar": "2026-10-28",
                                    "expected_bar": "2026-10-28", "lag_days": 0},
                    "sheet": {"as_of_bar": "2026-10-28", "book_decided_at": "2026-10-14",
                              "capital_cny": 1000000.0, "risk_scale": 0.7,
                              "target_vol": 0.08, "cash_weight": 0.3,
                              "cash_amount_cny": 300000.0, "legs": legs,
                              "bars_until_next_decision": 10}}
        with open(os.path.join(cdt, "latest.json"), "w", encoding="utf-8") as f:
            json.dump(card_doc, f, ensure_ascii=False)
        led_same = {"config": {"n_hold": 3, "vol_target": 0.08, "rebal": 20,
                               "cost_per_side": 0.001},
                    "book_in_force": {"bar": "2026-10-14", "scale": 0.7,
                                      "names": ["AAA", "BBB", "CCC"]},
                    "bars": [{"bar": "2026-10-28", "nav": 1.00053}], "status": "live"}
        lp = os.path.join(cdt, "LEDGER.json")
        with open(lp, "w", encoding="utf-8") as f:
            json.dump(led_same, f, ensure_ascii=False)

        tk = card_config_ticket(card_dir=cdt, ledger_path=lp)
        rc = tk["recon"] if tk else {}
        chk("leg27 card-config ticket reproduces the card's names, scale and config",
            bool(tk) and rc.get("same_names_as_card") is True
            and rc.get("same_names_as_ledger") is True
            and rc.get("same_scale_as_ledger") is True
            and rc.get("same_config_as_ledger") is True,
            "names=%s scale=%s cfg=%s" % (rc.get("same_names_as_card"),
                                          rc.get("same_scale_as_ledger"),
                                          rc.get("same_config_as_ledger")))
        chk("leg28 lots recomputed from price x weight match the card's published lot counts",
            bool(tk) and tk["reprice_mismatch"] == []
            and [r["lots"] for r in tk["order"]] == [1000, 500, 2500],
            "mismatch=%s" % (tk["reprice_mismatch"] if tk else None))

        tk2 = card_config_ticket(card_dir=cdt, ledger_path=lp, nav=2000000.0)
        chk("leg29 a doubled stated capital doubles the book and keeps the cash share",
            bool(tk2) and abs(tk2["cash_weight"] - 0.3) < 0.001
            and 0.98 * 1_400_000.0 <= tk2["book_amount"] <= 1_400_000.0,
            "book=%.0f cash_w=%.4f" % (tk2["book_amount"] if tk2 else -1,
                                       tk2["cash_weight"] if tk2 else -1))

        led_other = json.loads(json.dumps(led_same))
        led_other["book_in_force"]["names"] = ["AAA", "BBB", "ZZZ"]
        lp2 = os.path.join(cdt, "LEDGER-other.json")
        with open(lp2, "w", encoding="utf-8") as f:
            json.dump(led_other, f, ensure_ascii=False)
        tk3 = card_config_ticket(card_dir=cdt, ledger_path=lp2)
        chk("leg30 a ledger holding other names is reported as a different book",
            bool(tk3) and tk3["recon"]["same_names_as_ledger"] is False,
            "verdict=%s" % (tk3["recon"]["same_names_as_ledger"] if tk3 else None))

        md_card = card_config_card(tk, None) if tk else ""
        chk("leg31 the order sheet prints the three-face table and both verdicts",
            "三面是不是同一本书" in md_card and "本单 vs 卡片 一致" in md_card
            and "本单 vs 账本 一致" in md_card and "2.000" in md_card,
            "chars=%d" % len(md_card))

        # ---- restated-bar notice (r1371): a mark that moves after the bar settled is a
        # history change, and the operator holding the sheet was the last to hear about it.
        led_rst = json.loads(json.dumps(led_same))
        led_rst["restatements"] = [{"ts": "2026-10-30T19:18:29+0800", "bar": "2026-10-28",
                                    "reason": "published while the panel was still filling",
                                    "nav_published": 1.00053, "nav_settled": 1.00052,
                                    "delta": -1e-05}]
        lp3 = os.path.join(cdt, "LEDGER-rst.json")
        with open(lp3, "w", encoding="utf-8") as f:
            json.dump(led_rst, f, ensure_ascii=False)
        tk4 = card_config_ticket(card_dir=cdt, ledger_path=lp3)
        md4 = card_config_card(tk4, None) if tk4 else ""
        chk("leg31b a bar restated after settling reaches the ticket instead of being silent history",
            bool(tk4) and tk4["recon"]["restated_bars"] == ["2026-10-28"]
            and "定格之后又被改述" in md4 and "1.00053000" in md4 and "1.00052000" in md4,
            "bars=%s in_md=%s" % (tk4["recon"]["restated_bars"] if tk4 else None,
                                  "定格之后又被改述" in md4))

        # the record existed on the bars before it existed at the ledger's top level
        led_rst2 = json.loads(json.dumps(led_same))
        led_rst2["bars"] = [{"bar": "2026-10-28", "nav": 1.00052,
                             "restated_at": "2026-10-30T19:18:29+0800",
                             "nav_published": 1.00053, "nav_settled": 1.00052}]
        led_rst2.pop("restatements", None)
        lp4 = os.path.join(cdt, "LEDGER-rst-on-bars.json")
        with open(lp4, "w", encoding="utf-8") as f:
            json.dump(led_rst2, f, ensure_ascii=False)
        tk5 = card_config_ticket(card_dir=cdt, ledger_path=lp4)
        _r5 = (tk5 or {}).get("recon") or {}
        chk("leg31c an older ledger that records restatements only on its bars still reaches the sheet",
            bool(tk5) and _r5.get("restatements_source") == "bars"
            and _r5.get("restated_bars") == ["2026-10-28"]
            and abs((_r5.get("restatements") or [{}])[0].get("delta") + 1e-05) < 1e-9,
            "source=%s bars=%s" % (_r5.get("restatements_source"), _r5.get("restated_bars")))

        # "no restatement" must be something the sheet checked, never the default when the
        # ledger is missing -- otherwise a deleted artifact reads as a clean history.
        tk6 = card_config_ticket(card_dir=cdt, ledger_path=os.path.join(cdt, "NO-LEDGER.json"))
        md6 = card_config_card(tk6, None) if tk6 else ""
        chk("leg31d an unreadable ledger prints 'cannot verify', not 'no restatements'",
            bool(tk6) and tk6["recon"]["restatements_readable"] is False
            and "无法核验" in md6 and "没有一根在定格之后被改述" not in md6,
            "readable=%s" % (tk6["recon"]["restatements_readable"] if tk6 else None))

        led_clean = json.loads(json.dumps(led_same))
        led_clean["restatements"] = []
        lp5 = os.path.join(cdt, "LEDGER-clean.json")
        with open(lp5, "w", encoding="utf-8") as f:
            json.dump(led_clean, f, ensure_ascii=False)
        tk7 = card_config_ticket(card_dir=cdt, ledger_path=lp5)
        md7 = card_config_card(tk7, None) if tk7 else ""
        chk("leg31e a readable ledger with an empty restatement list says so as a checked fact",
            bool(tk7) and tk7["recon"]["restatements_readable"] is True
            and tk7["recon"]["restated_bars"] == []
            and "没有一根在定格之后被改述" in md7 and "1 根 bar" in md7,
            "readable=%s bars=%s" % (tk7["recon"].get("restatements_readable") if tk7 else None,
                                     tk7["recon"]["restated_bars"] if tk7 else None))
    finally:
        shutil.rmtree(cdt, ignore_errors=True)

    # ---- lot granularity (r1334): the card's cash row is a target, the desk gets
    # floor'ed lots, so the shortfall has to be published as a curve over capital.
    fx = [{"symbol": "AAA", "weight": 0.0584, "ref_price": 2.194},
          {"symbol": "BBB", "weight": 0.0584, "ref_price": 11.8419},
          {"symbol": "CCC", "weight": 0.0584, "ref_price": 1.095},
          {"symbol": "DDD", "weight": 0.0584, "ref_price": 3.407}]
    lp1 = lot_point(fx, 1_000_000.0, scale=0.2336)
    chk("leg32 the lot point reports cash vs the card's target and the worst mis-sized leg",
        lp1["cash_vs_target_cny"] > 0.0 and lp1["max_abs_weight_drift_pp"] > 0.0
        and lp1["target_book_cny"] == 233600.0,
        "cash_vs_target=%s drift=%.3f" % (lp1["cash_vs_target_cny"],
                                          lp1["max_abs_weight_drift_pp"]))
    lc = lot_curve(fx, scale=0.2336)
    chk("leg33 granularity cost falls monotonically as the book grows",
        lc["monotone_non_increasing"] is True
        and lc["points"][-1]["max_abs_weight_drift_pp"]
        < lc["points"][0]["max_abs_weight_drift_pp"],
        "first=%.3f last=%.3f" % (lc["points"][0]["max_abs_weight_drift_pp"],
                                  lc["points"][-1]["max_abs_weight_drift_pp"]))
    px_lot = max(l["ref_price"] * LOT for l in fx)
    chk("leg34 every leg is off by less than one lot (drift bound = px*lot / capital)",
        all(p["max_abs_weight_drift_pp"] <= 100.0 * px_lot / p["capital_cny"] + 1e-6
            for p in lc["points"]),
        "bound at 50k=%.2f" % (100.0 * px_lot / 50_000.0))
    cheap = [{"symbol": "E%02d" % i, "weight": 0.05, "ref_price": 1.0}
             for i in range(19)] + [{"symbol": "PRICEY", "weight": 0.05,
                                     "ref_price": 1000.0}]
    lc2 = lot_curve(cheap, scale=1.0)
    chk("leg35 below the one-lot floor the book cannot even be bought (legs_with_zero_lots)",
        lc2["one_lot_floor_cny"] == 100_000.0 / 0.05
        and lc2["points"][0]["legs_with_zero_lots"] >= 1
        and lc2["points"][-1]["legs_with_zero_lots"] == 0,
        "floor=%s zero@50k=%d zero@20M=%d" % (lc2["one_lot_floor_cny"],
                                              lc2["points"][0]["legs_with_zero_lots"],
                                              lc2["points"][-1]["legs_with_zero_lots"]))
    md_lc = "\n".join(lot_curve_md(lc, 1_000_000.0))
    chk("leg36 the operator's page carries the capital table and both thresholds",
        "| 资金 |" in md_lc and "≤1.00pp" in md_lc and "单调不增" in md_lc,
        "chars=%d" % len(md_lc))
    chk("leg37 the yuan shortfall is bounded by one lot per leg and does NOT shrink",
        lc["max_observed_shortfall_cny"] <= lc["shortfall_bound_cny"] + 1e-6
        and abs(lc["points"][0]["cash_vs_target_cny"]
                - lc["points"][-1]["cash_vs_target_cny"])
            < lc["shortfall_bound_cny"],
        "bound=%s max=%s" % (lc["shortfall_bound_cny"], lc["max_observed_shortfall_cny"]))

    # ---- r1342: the card's cash row is now the EXECUTABLE cash, so the ticket must agree
    # with it to the yuan and stop printing the "card row is only a target" disclosure.
    # Both directions are asserted on the same fixture: a card that prints
    # capital - spent closes the gap, a legacy card that prints (1 - k) * capital still
    # gets called out. One-sided, this leg would pass on the old renderer too.
    cdt3 = tempfile.mkdtemp()
    try:
        leg_fx = [{"symbol": s, "name": s, "class": "equity", "weight": 0.35,
                   "ref_price": 2.194, "lots_100": 159500, "amount_cny": 350000.0,
                   "actual_amount_cny": 349943.0} for s in ("AAA", "BBB")]
        sheet_fx = {"as_of_bar": "2026-10-29", "book_decided_at": "2026-10-14",
                    "capital_cny": 1000000.0, "risk_scale": 0.7, "target_vol": 0.08,
                    "cash_weight": 0.3, "legs": leg_fx,
                    "bars_until_next_decision": 9}
        cfg_fx = {"n_hold": 2, "rebal": 20, "vol_target": 0.08,
                  "capital_cny": 1000000.0, "cost_bp_per_side": 10.0}
        lp4 = os.path.join(cdt3, "LEDGER.json")
        with open(lp4, "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 2, "vol_target": 0.08, "rebal": 20,
                                  "cost_per_side": 0.001},
                       "book_in_force": {"bar": "2026-10-14", "scale": 0.7,
                                         "names": ["AAA", "BBB"]},
                       "bars": [{"bar": "2026-10-29", "nav": 1.0}], "status": "live"},
                      f, ensure_ascii=False)
        printed = {}
        for label, cash_row in (("executable", {"cash_executable_cny": 1000000.0 - 2 * 349943.0,
                                                "cash_amount_cny": 300000.0}),
                                ("target", {"cash_amount_cny": 300000.0})):
            doc = {"config": cfg_fx,
                   "feed_status": {"status": "current", "ticket_bar": "2026-10-29",
                                   "expected_bar": "2026-10-29", "lag_days": 0},
                   "sheet": dict(sheet_fx, **cash_row)}
            with open(os.path.join(cdt3, "latest.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)
            tk_fx = card_config_ticket(card_dir=cdt3, ledger_path=lp4)
            md_fx = card_config_card(tk_fx, None) if tk_fx else ""
            printed[label] = (tk_fx, md_fx)
        tk_e, md_e = printed["executable"]
        tk_t, md_t = printed["target"]
        chk("leg38 an executable cash row closes the ticket gap to the yuan",
            bool(tk_e) and abs(tk_e["cash_amount"]
                               - (1000000.0 - 2 * 349943.0)) <= 1e-6
            and "卡片现金行是目标口径" not in md_e,
            "cash=%.2f gap_paragraph=%s" % (tk_e["cash_amount"] if tk_e else -1,
                                            "卡片现金行是目标口径" in md_e))
        chk("leg39 a legacy target cash row is still called out as a target",
            bool(tk_t) and "卡片现金行是目标口径" in md_t,
            "legacy_paragraph=%s" % ("卡片现金行是目标口径" in md_t))
    finally:
        shutil.rmtree(cdt3, ignore_errors=True)

    # ---- r1356b: the live-width ruler has to reach the ticket, and its verdict has to be
    # re-derived from the numbers it publishes (r1266: a label copied blind is a receipt).
    # Every state gets its own fixture, and the widths/staleness ones are the two ways a
    # stale face would otherwise keep printing a clean "coin flip" forever.
    cdt5 = tempfile.mkdtemp()
    try:
        def _ruler_doc(**over):
            d = {"script": "scripts/etf_book_phase_atlas_arms.py --live-widths",
                 "rule": {"pairs_min": 20, "sign_split_max": 0.6},
                 "evidence_cutoff": "2026-10-29",
                 "live_faces": {"card": {"n_hold": 12, "rule": "vol_target"},
                                "ticket": {"n_hold": 5, "rule": "beta"}},
                 "paired": {"pairs": 20, "median_pp": 0.09, "positive": 10,
                            "sign_agreement": 0.5, "spread_pp": 4.94},
                 "engine_disagreement": {"atlas_rung_pp": 0.515, "capacity_rung_pp": -1.53,
                                         "rung_disagreement_pp": 2.045, "sign_flips": True},
                 "verdict": "COIN_FLIP_INSIDE_ENGINE_DISAGREEMENT"}
            d.update(over)
            return d

        def _put(name, doc):
            fp = os.path.join(cdt5, name)
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(doc, f)
            return fp

        cd5 = os.path.join(cdt5, "card")
        os.makedirs(cd5, exist_ok=True)
        with open(os.path.join(cd5, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 12, "vol_target": 0.08, "rebal": 20}}, f)

        r_in = live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                                path=_put("in.json", _ruler_doc()))
        chk("leg40 a paired gap inside the engines' own disagreement reads as a coin flip",
            r_in["state"] == "inside_disagreement"
            and abs(r_in["share_of_disagreement"] - 0.044) < 5e-3,
            "state=%s share=%.4f" % (r_in["state"], r_in["share_of_disagreement"] or -1))
        chk("leg40b a gap larger than the disagreement stops being a coin flip",
            live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                             path=_put("wide.json", _ruler_doc(
                                 paired={"pairs": 20, "median_pp": 3.0, "positive": 18,
                                         "sign_agreement": 0.9, "spread_pp": 4.94},
                                 verdict="SEPARATED")))["state"] == "separated",
            "")
        chk("leg40c a face whose label contradicts its own numbers is flagged, not trusted",
            live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                             path=_put("lab.json", _ruler_doc(
                                 paired={"pairs": 20, "median_pp": 3.0, "positive": 18,
                                         "sign_agreement": 0.9, "spread_pp": 4.94})
                             ))["state"] == "inconsistent", "")
        chk("leg40d a face pricing widths the live faces no longer run says so",
            live_width_ruler(asof="2026-10-29", card_n=8, card_dir=cd5,
                             path=_put("mov.json", _ruler_doc()))["state"] == "widths_moved",
            "")
        chk("leg40e an old cutoff is stale rather than a standing verdict",
            live_width_ruler(asof="2026-11-20", card_n=12, card_dir=cd5,
                             path=_put("old.json", _ruler_doc(evidence_cutoff="2026-10-20"))
                             )["state"] == "stale", "")
        chk("leg40f no face on disk is unavailable, never silently clean",
            live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                             path=os.path.join(cdt5, "nope.json"))["state"] == "unavailable",
            "")

        md_r = card(None, None, None, "2026-10-29", 0.2,
                    {"ruler": r_in, "width": None, "feed": None, "agreement": None})
        chk("leg41 the order page prints the ruler (a number in research/ reaches nobody)",
            "## 两张面之间的差" in md_r and "+0.09pp" in md_r and "2.0" in md_r
            and "%" in md_r,
            "chars=%d gap=%s" % (len(md_r), "+0.09pp" in md_r))
        bad_r = dict(r_in, state="stale", detail="cutoff 2026-10-01 is 28 days behind")
        md_st = card(None, None, None, "2026-10-29", 0.2,
                     {"ruler": bad_r, "width": None, "feed": None, "agreement": None})
        chk("leg41b a non-clean ruler changes what the page says",
            md_st != md_r and "尺子状态" in md_st, "")

        # ---- r1357: the SAME ruler has to reach the card sheet, and it has to say which
        # face on that ruler this sheet is. The paired gap is between the two live faces,
        # so a card sheet that printed "gap vs the card" would be quoting a difference
        # between two other books. Three legs: the reading is there and names the other
        # face, a moved-widths face leaves the sheet unverified instead of clean, and the
        # caller's sheet label alone cannot invent a role.
        chk("leg42 the ruler knows which face the asking sheet is (and never for free)",
            live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5, sheet="card",
                             path=_put("s_card.json", _ruler_doc()))["sheet_role"]
            == "measured_card"
            and live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5, sheet="ticket",
                                 path=_put("s_tk.json", _ruler_doc()))["sheet_role"]
            == "measured_ticket"
            and live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5, sheet="x",
                                 path=_put("s_x.json", _ruler_doc()))["sheet_role"] is None,
            "")
        r_moved = live_width_ruler(asof="2026-10-29", card_n=8, card_dir=cd5, sheet="card",
                                   path=_put("s_mv.json", _ruler_doc()))
        chk("leg42b a face pricing a width we no longer run leaves this sheet unverified",
            r_moved["state"] == "widths_moved" and r_moved["sheet_role"] == "unverified",
            "state=%s role=%s" % (r_moved["state"], r_moved["sheet_role"]))

        # a 12-leg card sheet, so the rendered page is the one a reader would hold
        cd6 = os.path.join(cdt5, "card12")
        os.makedirs(cd6, exist_ok=True)
        legs12 = [{"symbol": "S%02d" % i, "name": "S%02d" % i, "class": "equity",
                   "weight": 0.058, "ref_price": 2.0, "lots_100": 29000,
                   "amount_cny": 58000.0, "actual_amount_cny": 58000.0} for i in range(12)]
        with open(os.path.join(cd6, "latest.json"), "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 12, "rebal": 20, "vol_target": 0.08,
                                  "capital_cny": 1000000.0, "cost_bp_per_side": 10.0},
                       "feed_status": {"status": "current", "ticket_bar": "2026-10-29",
                                       "expected_bar": "2026-10-29", "lag_days": 0},
                       "sheet": {"as_of_bar": "2026-10-29", "book_decided_at": "2026-10-14",
                                 "capital_cny": 1000000.0, "risk_scale": 0.7,
                                 "target_vol": 0.08, "cash_weight": 0.3, "legs": legs12,
                                 "bars_until_next_decision": 9}}, f, ensure_ascii=False)
        lp6 = os.path.join(cdt5, "LEDGER6.json")
        with open(lp6, "w", encoding="utf-8") as f:
            json.dump({"config": {"n_hold": 12, "vol_target": 0.08, "rebal": 20,
                                  "cost_per_side": 0.001},
                       "book_in_force": {"bar": "2026-10-14", "scale": 0.7,
                                         "names": [r["symbol"] for r in legs12]},
                       "bars": [{"bar": "2026-10-29", "nav": 1.0}], "status": "live"},
                      f, ensure_ascii=False)
        tk12 = card_config_ticket(card_dir=cd6, ledger_path=lp6)
        r_card = live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5, sheet="card",
                                  path=_put("s_card2.json", _ruler_doc()))
        md_c = card_config_card(tk12, None, r_card) if tk12 else ""
        chk("leg42c the card sheet prints the other sheet's measured gap, not its own",
            bool(tk12) and "+0.09pp" in md_c and "5 名 beta 覆盖那张单 vs 本单" in md_c
            and "另一张单和本单的差" in md_c and "4.4%" in md_c,
            "chars=%d has_gap=%s" % (len(md_c), "+0.09pp" in md_c))
        md_cu = card_config_card(tk12, None, r_moved) if tk12 else ""
        chk("leg42d an unverified sheet cannot print the clean reading",
            bool(md_cu) and "未核实" in md_cu and "+0.09pp" not in md_cu
            and md_cu != md_c, "")
        # r1358: the resolution is re-derived from the face's own sd and phase count. A face that
        # publishes a stored mde has no say here -- a number that can be edited independently of
        # the numbers that produce it is a receipt (r1266), so feed a poisoned one and demand the
        # derived value.
        r_res = live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                                 path=_put("res.json", _ruler_doc(
                                     paired={"pairs": 20, "median_pp": 0.09, "positive": 10,
                                             "sign_agreement": 0.5, "spread_pp": 4.94,
                                             "sd_pp": 1.255},
                                     resolution={"mde_pp": 9.99, "power_z": 2.802,
                                                 "power_target": 0.8})))
        chk("leg42e the resolution is re-derived from sd and pairs, never read off the face",
            r_res.get("resolution_pp") is not None
            and abs(r_res["resolution_pp"] - 0.786) < 2e-3
            and r_res["resolution_pp"] != 9.99,
            "mde=%r" % (r_res.get("resolution_pp"),))
        r_wide = live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                                  path=_put("wide2.json", _ruler_doc(
                                      paired={"pairs": 20, "median_pp": 0.09, "positive": 10,
                                              "sign_agreement": 0.5, "spread_pp": 4.94,
                                              "sd_pp": 4.0})))
        r_big = live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                                 path=_put("big.json", _ruler_doc(
                                     paired={"pairs": 20, "median_pp": 3.0, "positive": 18,
                                             "sign_agreement": 0.9, "spread_pp": 4.94,
                                             "sd_pp": 1.0},
                                     verdict="SEPARATED")))
        chk("leg42f a gap under the pairing's own resolution is flagged, a big one is not",
            r_wide.get("below_own_resolution") is True
            and r_big.get("below_own_resolution") is False,
            "wide=%r big=%r" % (r_wide.get("below_own_resolution"),
                                r_big.get("below_own_resolution")))
        chk("leg42g a face with no published dispersion says so instead of printing a zero",
            "没有公布逐相位离散度" in _resolution_md(
                live_width_ruler(asof="2026-10-29", card_n=12, card_dir=cd5,
                                 path=_put("nosd.json", _ruler_doc()))), "")
    finally:
        shutil.rmtree(cdt5, ignore_errors=True)

    # ---- r1367: the sheet quotes one CAGR for a book that parks half its NAV in repo.
    # The split lives in one artifact; the ticket must carry it at ITS OWN beta, must do
    # the arithmetic rather than trust a field name, and must say so when the artifact is
    # missing or priced on another bar -- silence reads as "the whole number is alpha".
    cdt7 = tempfile.mkdtemp()
    try:
        rg = {"evidence_cutoff": "2026-10-30",
              "cash_rates": {"today_pct": 1.09, "today_date": "2026-10-27",
                             "observed_mean_pct": 1.9819},
              "gate": {"base_beta": 0.2,
                       "betas": {"0.1": {"observed_pct": 6.4, "flat_today_pct": 5.95,
                                         "zero_pct": 5.05, "carry_share_of_headline_pct": 21.1,
                                         "pp_per_100bp": 0.505, "cash_share": 0.775},
                                 "0.2": {"observed_pct": 11.19, "flat_today_pct": 10.85,
                                         "zero_pct": 10.19, "carry_share_of_headline_pct": 8.9,
                                         "pp_per_100bp": 0.381, "cash_share": 0.5501}}},
              "identity": {"matched": True}}
        rp7 = os.path.join(cdt7, "regime.json")
        with open(rp7, "w", encoding="utf-8") as f:
            json.dump(rg, f)
        cs = carry_split(0.2, path=rp7)
        chk("leg43 the ticket reads the carry split at its own beta and re-derives the pp",
            bool(cs) and cs["beta"] == 0.2
            and abs(cs["carry_pp"] - 1.00) < 1e-6
            and abs(cs["flat_rate_cost_pp"] - 0.34) < 1e-6
            and abs(cs["carry_share_pct"] - 8.9) < 1e-6
            and cs["identity_matched"] is True,
            "carry=%s flat=%s" % (cs and cs["carry_pp"], cs and cs["flat_rate_cost_pp"]))
        chk("leg43b an off-grid beta snaps to the nearest published cell, never to the base",
            (carry_split(0.45, path=rp7) or {}).get("beta") == 0.2
            and (carry_split(0.12, path=rp7) or {}).get("beta") == 0.1, "")
        # r1575: r1574 recomputed this artifact inside the same bar (it dated the "today"
        # rate). The ticket kept quoting a cell that no longer existed, and the bar-only
        # gate above could not see it -- both sides said 2026-11-11. The split now carries
        # the artifact's own byte identity, and this leg proves it follows the bytes.
        _sha43a = (carry_split(0.2, path=rp7) or {}).get("artifact_sha16")
        rp7b = os.path.join(cdt7, "regime2.json")
        with open(rp7b, "w", encoding="utf-8") as f:
            json.dump(dict(rg, evidence_cutoff="2026-10-31"), f)
        _sha43b = (carry_split(0.2, path=rp7b) or {}).get("artifact_sha16")
        chk("leg43c the split carries the artifact's byte identity and it moves with the bytes",
            bool(_sha43a) and len(str(_sha43a)) == 16 and _sha43a != _sha43b,
            "a=%r b=%r" % (_sha43a, _sha43b))
        md7 = card(None, None, None, "2026-10-30", 0.2, {"inception": "2024-01-01", "carry": cs})
        chk("leg44 the sheet prints the split: headline / zero-cash / the pp it costs",
            "这条年化里有多少是现金利息" in md7 and "8.9%" in md7
            and "10.19%" in md7 and "1.00pp" in md7, "chars=%d" % len(md7))
        chk("leg44b a split priced on another bar is flagged, not quietly quoted",
            "\u26a0" in card(None, None, None, "2026-11-05", 0.2,
                             {"inception": "2024-01-01", "carry": cs})
            and "\u26a0" not in md7, "")
        chk("leg45 no artifact is disclosed on the sheet instead of leaving a bare headline",
            carry_split(0.2, path=os.path.join(cdt7, "absent.json")) is None
            and "拆解面在盘上没有可用读数" in card(None, None, None, "2026-10-30", 0.2,
                                          {"inception": "2024-01-01", "carry": None}), "")
        broken = dict(rg)
        broken["gate"] = {"base_beta": 0.2, "betas": {"0.2": {"observed_pct": 11.19}}}
        bp7 = os.path.join(cdt7, "broken.json")
        with open(bp7, "w", encoding="utf-8") as f:
            json.dump(broken, f)
        chk("leg45b a half-written cell returns None rather than an invented zero",
            carry_split(0.2, path=bp7) is None, "")
    finally:
        shutil.rmtree(cdt7, ignore_errors=True)

    # 46a-c. the sheet has to say which price panel its own numbers were computed on
    _pb_idx = pd.bdate_range("2026-01-01", periods=4)
    _pb_flip = pd.DataFrame({"A": [10.0, 10.0, 1.0, 1.05]}, index=_pb_idx)
    _pb_ok = price_basis(_pb_flip, ["A"])
    chk("leg46a price basis: a -90% print on the panel is counted and called out",
        _pb_ok["flip_prints"] == 1 and "1 处" in _pb_ok["sentence"]
        and _pb_ok["panel"].startswith("repaired"), _pb_ok["sentence"][:60])
    _pb_clean = pd.DataFrame({"B": [10.0, 10.1, 10.2, 10.3]}, index=_pb_idx)
    _pb_none = price_basis(_pb_clean, ["B"])
    chk("leg46b price basis: a panel with no flip says the repair would change nothing",
        _pb_none["flip_prints"] == 0 and "同一批数字" in _pb_none["sentence"], "")
    _pb_md = card(None, None, None, "2026-10-30", 0.2,
                  {"inception": "2024-01-01", "price_basis": _pb_ok})
    chk("leg46c price basis: the sheet prints the line (and nothing when it is absent)",
        "价格面板" in _pb_md and "1 处" in _pb_md
        and "价格面板" not in card(None, None, None, "2026-10-30", 0.2,
                                   {"inception": "2024-01-01"}), "")
    _pb_raw = price_basis(_pb_flip, ["A"], repaired=False)
    chk("leg46d price basis: the raw arm still exists and reads differently "
        "(the counterfactual the audit needs, not a second definition)",
        _pb_raw["panel"].startswith("raw") and _pb_raw["flip_prints"] == _pb_ok["flip_prints"]
        and _pb_raw["sentence"] != _pb_ok["sentence"], _pb_raw["sentence"][:60])
    chk("leg46e price basis: both faces quote ONE implementation "
        "(the sentence this sheet prints is the one etf_equity_alpha writes)",
        _pb_ok["sentence"] == AE.price_basis_line(
            True, _pb_ok["flip_prints"], _pb_ok["flip_thr"],
            _pb_ok["symbols_with_a_flip"], PRICE_BASIS_ARTIFACT,
            columns=_pb_ok.get("columns"))["sentence"], "")
    chk("leg46f this sheet repairs its panel (r1177): the module constant is on",
        REPAIR_PANEL is True, "")

    # 46g-h. a width without its license is a config, not a measurement (r1184). The sheet
    # quotes the family verdict; the three render states must be distinct on the page, or
    # "unproven" and "proven" look the same to the operator holding the sheet.
    _fc_one = {"verdict": "ONE_WORLD", "arms": 10, "panels": ["abc123"], "evidence_cutoff": "2026-10-30"}
    _fc_mixed = {"verdict": "MIXED_WORLDS", "arms": 10, "panels": ["a", "b"], "detail": "2 panels"}
    _md_one = card(None, None, None, "2026-10-30", 0.2,
                   {"inception": "2024-01-01", "family_coherence": _fc_one})
    _md_mixed = card(None, None, None, "2026-10-30", 0.2,
                     {"inception": "2024-01-01", "family_coherence": _fc_mixed})
    _md_absent = card(None, None, None, "2026-10-30", 0.2,
                      {"inception": "2024-01-01", "family_coherence": None})
    chk("leg46g family coherence: one world names the arm count and the panel",
        "名数的来历" in _md_one and "10 个宽度臂" in _md_one and "abc123" in _md_one
        and "2026-10-30" in _md_one, "")
    chk("leg46h family coherence: withheld and absent never read as a pass",
        "名数没被证过" in _md_mixed and "ONE_WORLD" not in _md_mixed
        and "名数没被证过" in _md_absent and "ONE_WORLD" not in _md_absent, "")

    # 46i. five names are not five sources of return either (r1190 / E298). The sheet must
    # quote the concentration face verbatim, and an absent/unreadable face must read as a
    # gap on the page -- "no line" would look identical to "not concentrated".
    _cq = {"status": "ok", "sentence": "前三名只占毛收益 22.1%（第一 a 7.5%）（判 BROAD）",
           "evidence_cutoff": "2026-10-30", "verdict": "BROAD|SURVIVES_WITHOUT_TOP3"}
    _md_cq = card(None, None, None, "2026-10-30", 0.2,
                  {"inception": "2024-01-01", "conc_line": _cq["sentence"]})
    _md_cq_miss = card(None, None, None, "2026-10-30", 0.2,
                       {"inception": "2024-01-01",
                        "conc_line": "where this book's return actually comes from is "
                                     "unpublished (absent); run scripts/etf_book_concentration.py run"})
    chk("leg46i concentration: the sheet quotes the face verbatim, and a missing face reads "
        "as a gap rather than silence",
        "这笔钱是从哪赚来的" in _md_cq and _cq["sentence"] in _md_cq
        and "这笔钱是从哪赚来的" in _md_cq_miss and "unpublished" in _md_cq_miss
        and "22.1%" not in _md_cq_miss, "")

    # 47a-e. the reference price must be the bar the operator pays (r1229). Same weights on
    # both arms, only the price row changes -- and a name with no print on the priced bar is
    # reported, never back-filled from the decision bar.
    _rp_score = pd.Series({"A": 2.0, "B": 1.0})
    _rp_dec = pd.Series({"A": 10.0, "B": 20.0})
    _rp_pay = pd.Series({"A": 11.0, "B": 20.0})
    _rp_tk = build_ticket(_rp_score, _rp_pay, 0.5, 100000.0, n_hold=2)
    _rp_lg = build_ticket(_rp_score, _rp_dec, 0.5, 100000.0, n_hold=2)
    _rp = reprice_block(_rp_lg, _rp_tk, pd.Timestamp("2026-10-14"), "2026-10-30")
    chk("leg47a reprice: the sheet prices the bar it is priced on (A at 11.0, not 10.0)",
        [r for r in _rp_tk["order"] if r["symbol"] == "A"][0]["price"] == 11.0
        and _rp["n_repriced"] == 1 and _rp["verdict"] == "REPRICED_TO_THE_BAR_YOU_PAY",
        _rp["sentence"][:70])
    chk("leg47b reprice: an unmoved name is not counted as a repricing, and the delta is "
        "the money difference under the same weights",
        abs(_rp["amount_delta_cny"]) > 0
        and [r for r in _rp["names"] if r["symbol"] == "B"][0]["drift_pct"] == 0.0, "")
    _rp_same = reprice_block(_rp_lg, _rp_lg, pd.Timestamp("2026-10-14"), "2026-10-14")
    chk("leg47c reprice: identical bars say so instead of inventing a drift",
        _rp_same["verdict"] == "SAME_PRICES_ON_BOTH_BARS" and _rp_same["n_repriced"] == 0
        and _rp_same["amount_delta_cny"] == 0.0, "")
    _rp_pay_missing = pd.Series({"A": 11.0})
    _rp_tk_miss = build_ticket(_rp_score, _rp_pay_missing, 0.5, 100000.0, n_hold=2)
    _rp_miss = reprice_block(_rp_lg, _rp_tk_miss, pd.Timestamp("2026-10-14"), "2026-10-30")
    chk("leg47d reprice: a missing print on the priced bar is reported and NOT filled from "
        "the decision bar (B stays unfilled)",
        _rp_miss["verdict"] == "PRICE_MISSING_ON_PRICED_BAR" and _rp_miss["missing"] == ["B"]
        and [r for r in _rp_tk_miss["order"] if r["symbol"] == "B"][0]["price"] is None, "")
    _rp_md = card(_rp_tk, None, None, "2026-10-30", 0.2,
                  {"inception": "2024-01-01", "reprice": _rp})
    chk("leg47e reprice: the sheet prints the two price bars, the verdict and the per-name "
        "drift (and says nothing when the block is absent)",
        "参考价用的是哪一天" in _rp_md and "2026-10-14" in _rp_md
        and "REPRICED_TO_THE_BAR_YOU_PAY" in _rp_md and "+10.00%" in _rp_md
        and "参考价用的是哪一天" not in card(_rp_tk, None, None, "2026-10-30", 0.2,
                                            {"inception": "2024-01-01"}), "")

    # r1248: 选票的那道闸必须在票面上说话。三条腿分开打：①渲染器两轴都印（夹具值来自载荷，
    # 不是写死的常数）；②容量那句在宽度不动时消失；③票面真的带上这一节，缺席时不印假话。
    _eg_ok = {"status": "ok", "shipped_cny": 20e6, "verdict": "GATE_SITS_ON_PLATEAU",
              "near_max_pp": 1.53, "best_delta_pp": 0.21, "tol_pp": 1.0,
              "width_ratio": 8.25, "widest_names": 462, "narrowest_names": 56,
              "shipped_median_names": 262, "shipped_min_names": 51,
              "artifact": "results/etf_book_entry_gate.json",
              "evidence_cutoff": "2026-10-30", "panel_last_bar": "2026-10-30",
              "control": {"delta_pp": 0.0, "tol_pp": 0.25}}
    _eg_md = "\n".join(entry_gate_md(_eg_ok))
    chk("leg48a entry gate: the sheet prints BOTH axes from the payload it was given",
        "<=1.53 pp" in _eg_md.replace("≤", "<=") and "462" in _eg_md
        and "56" in _eg_md and "容量来源" in _eg_md and "GATE_SITS_ON_PLATEAU" in _eg_md,
        _eg_md[:80])
    chk("leg48b entry gate: no capacity sentence when the knob does not move width",
        "容量来源" not in "\n".join(entry_gate_md(
            dict(_eg_ok, width_ratio=1.2, widest_names=70, narrowest_names=60))))
    chk("leg48c entry gate: a refused face refuses in words, never a plateau claim",
        "这一问答不了" in "\n".join(entry_gate_md({"status": "drifted",
                                                   "detail": "no control arm"}))
        and "平台" not in "\n".join(entry_gate_md({"status": "drifted",
                                                   "detail": "no control arm"})))
    _tk_min = {"nav": 1_000_000.0, "beta_k": 0.2, "book_weight": 0.2, "cash_weight": 0.8,
               "cash_leg": "GC001 (1-day repo, observed close)", "cash_amount": 800_000.0,
               "order": [], "underspend_pct": 0.0}
    _tk_md = card(_tk_min, None, None, "2026-10-30", 0.2,
                  {"inception": "2024-01-01", "entry_gate": _eg_ok})
    _tk_absent = card(_tk_min, None, None, "2026-10-30", 0.2, {"inception": "2024-01-01"})
    chk("leg48d entry gate: the sheet carries the section, and an absent face says it "
        "cannot be answered instead of vanishing",
        "这本书能买哪些票" in _tk_md and "容量来源" in _tk_md
        and "这一问答不了" in _tk_absent and "容量来源" not in _tk_absent)

    # r1753: 宽度那轴说的是池子里有几只，读者问的是「我这几个位置够不够装」。换算只用面里的
    # 两个数（shipped 档的中位 + 它自己最薄的一天），禁拿中位冒充最薄日。
    _eg_seat_md = "\n".join(entry_gate_md(_eg_ok, seats=5))
    chk("leg48e entry gate: a seat count turns width into 'can my 5 seats be filled', using "
        "the thin day (51/5 = 10.2x) and not the median (262/5)",
        "5 个位置" in _eg_seat_md and "10.2 倍" in _eg_seat_md
        and "52.4" not in _eg_seat_md,
        _eg_seat_md[:160])
    _eg_no_thin_md = "\n".join(entry_gate_md(
        dict(_eg_ok, shipped_min_names=None), seats=5))
    chk("leg48f entry gate: no thin day means the median is named as a median only -- "
        "the sheet says the thin day is missing instead of borrowing it",
        "最薄那天的数这张面没有" in _eg_no_thin_md and "52.4 倍" in _eg_no_thin_md
        and "10.2" not in _eg_no_thin_md, _eg_no_thin_md[:160])
    chk("leg48g entry gate: no seat count on the ticket prints no seat sentence",
        "换成你能装几只" in _eg_seat_md
        and "换成你能装几只" not in "\n".join(entry_gate_md(_eg_ok)))
    chk("leg48h entry gate: a face with no distribution says the seat question cannot be "
        "answered -- it does not print an invented multiple",
        "这一问答不了" in "\n".join(entry_gate_md(
            dict(_eg_ok, shipped_median_names=None, shipped_min_names=None), seats=5))
        and "倍" not in "\n".join(entry_gate_md(
            dict(_eg_ok, shipped_median_names=None, shipped_min_names=None),
            seats=5)).split("这一问答不了")[1])
    _tk_seat_md = card(_tk_min, None, None, "2026-10-30", 0.2,
                       {"inception": "2024-01-01", "entry_gate": _eg_ok, "seats": 5})
    chk("leg48i entry gate: the ticket builder hands the book's own n_hold to the section "
        "(the card() ticket is build_ticket's dict, which carries no n_hold -- the count "
        "travels in extra)",
        "5 个位置" in _tk_seat_md and "最薄的一天也还有 51 只" in _tk_seat_md,
        [l for l in _tk_seat_md.splitlines() if "换成你能装几只" in l][:1])

    # r1754: 位置数那一轴换完了，下一个问题是「每个位置多大、什么时候会大到拖累成交」。
    # 那张数在年闸面里（今天这 5 个槽各按一日 5% 参与率），这里只换算，不重算成交额。
    _cap_face = {"books": [{"capacity_cny_1day_5pct": 1200000.0}],
                 "data": {"live_picks_asof": "2026-11-13"}}
    _cap_md = "\n".join(capacity_per_seat_md(1_000_000.0, 5, 0.2, _cap_face))
    chk("leg48j capacity: the size axis is converted into 'how big is one seat now, how many "
        "times is the wall' from the year gate's own number (200k/5 = 40k vs 1.2M/5 = 240k = 6x)",
        "每个位置现在是 **¥40,000**" in _cap_md and "**6 倍**" in _cap_md
        and "16.67%" in _cap_md and "2026-11-13" in _cap_md
        and "长到约 ¥1,200,000" in _cap_md,
        _cap_md[:200])
    _cap_absent = "\n".join(capacity_per_seat_md(1_000_000.0, 5, 0.2, {}))
    chk("leg48k capacity: with no capacity face the line says the question cannot be answered "
        "and prints no multiple -- it never derives one from the pool's turnover",
        "这一问答不了" in _cap_absent and "倍" not in _cap_absent
        and "能吸收" not in _cap_absent, _cap_absent[:200])
    _cap_noweight = "\n".join(capacity_per_seat_md(1_000_000.0, 5, None, _cap_face, q={}))
    chk("leg48l capacity: without the sheet's book weight the line says it assumed a full "
        "book instead of silently dividing the whole capital into seats",
        "按满仓算" in _cap_noweight and "每个位置现在是 **¥200,000**" in _cap_noweight,
        _cap_noweight[:200])

    # r2765: 「占容量 3.25%、离拖累 31 倍」是按中位日那个容量算的。薄日子上同一笔钱是几倍
    # 的占用——读者要拿这个数去过日子，不是拿中位日。三个口径必须同屏，缺分布面就说答不了。
    _cap_q = {"verdict": "PRINTED_IS_A_MEDIAN_DAY",
              "printed_cny": 1200000.0, "share": 0.227, "n_days": 4166,
              "every_day_cny": 500000.0, "nine_in_ten_cny": 900000.0,
              "recent": {"window_250": {"every_day_cny": 400000.0,
                                        "nine_in_ten_cny": 800000.0,
                                        "printed_reachable_share": 0.296,
                                        "first_day": "2025-12-01"}},
              "cutoff": "2026-12-10"}
    _cap_thin_md = "\n".join(capacity_per_seat_md(1_000_000.0, 5, 0.2, _cap_face, q=_cap_q))
    chk("legBGc capacity: the same 200k is 16.67% of the median-day capacity but 50.00% of "
        "the thinnest day in the recent 250 and 25.00% at p10 -- three calibers, one money",
        "16.67%" in _cap_thin_md and "50.00%" in _cap_thin_md and "25.00%" in _cap_thin_md
        and "**2.0 倍**" in _cap_thin_md and "2025-12-01" in _cap_thin_md,
        [l for l in _cap_thin_md.splitlines() if "薄日子" in l][:1])
    _cap_noq_md = "\n".join(capacity_per_seat_md(1_000_000.0, 5, 0.2, _cap_face, q={}))
    chk("legBGd capacity: with no quantile face the thin-day question is named as unanswerable "
        "and no second percentage is invented (the median-day 16.67% still prints as a median)",
        "这一问答不了" in _cap_noq_md and "中位日" in _cap_noq_md and "16.67%" in _cap_noq_md
        and "50.00%" not in _cap_noq_md, _cap_noq_md[:200])

    # r2770: 票面一直只说「下什么」，没说「拆几天卖」。那张面（r2769）已经在盘上，
    # 但没人读——缺面/口径差/尺寸换算三件事都要在自检里钉死，否则下一轮又会印一句无源的话。
    import tempfile as _sf_tf
    _sf_dir = _sf_tf.mkdtemp(prefix="sf2770_")
    _sf_fixture = {"evidence_cutoff": "2026-12-11",
                   "verdict": "WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS",
                   "question": {"capital_cny": 2471448, "n_hold": 5, "max_share_of_adv": 0.01},
                   "crit": {"H1_loss_at_2d_pp_max": 0.5, "H2_worst_leg_days_max": 3},
                   "arms": [{"label": "same_day_uncapped", "cagr": 0.1035, "sharpe": 1.019},
                            {"label": "split_2d_at_cap", "cagr": 0.1006, "sharpe": 0.995,
                             "split_days": 2, "loss_pp": 0.29,
                             "leg_days": {"n": 728, "worst": 5, "over_3d": 7,
                                          "over_3d_pct": 0.962}}]}
    with open(os.path.join(_sf_dir, "etf_book_split_fill.json"), "w", encoding="utf-8") as _fh:
        json.dump(_sf_fixture, _fh)
    _sf_ticket = {"book_amount": 401693.60,
                  "order": [{"symbol": s, "amount": 80000.0} for s in "ABCDE"]}
    _sf_md = "\n".join(split_fill_md(_sf_ticket, "2026-12-10", results_dir=_sf_dir))
    chk("legBHe split-fill: the sheet now prints over how many days to spread the trade -- "
        "2 equal fills at 1.0% ADV, worst leg 5 days, 0.29pp/yr and the verdict verbatim",
        "拆 **2 个交易日等权**" in _sf_md and "**1.0%**" in _sf_md and "最多 5 天" in _sf_md
        and "0.29pp/年" in _sf_md and "WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS" in _sf_md
        and "0.96%" in _sf_md, _sf_md[:200])
    chk("legBHf split-fill: the size conversion uses this sheet's own money against the face's "
        "(80,339 vs 494,290 = 16.3%) and calls the face's tail an upper bound, not this "
        "sheet's measurement",
        "16.3%" in _sf_md and "上界，不是预期" in _sf_md, "")
    chk("legBHg split-fill: a face measured on a different bar prints which bar each side sits "
        "on instead of quietly mixing them",
        "面比本票新一根 bar" in _sf_md and "2026-12-11" in _sf_md and "2026-12-10" in _sf_md, "")
    _sf_absent = "\n".join(split_fill_md(_sf_ticket, "2026-12-10",
                                         results_dir=os.path.join(_sf_dir, "nope")))
    chk("legBHh split-fill: with no face the question is named unanswerable and no day count "
        "is invented", "这一问答不了" in _sf_absent and "最多" not in _sf_absent, "")

    # r1755: 「最薄那天是 10.2 倍」是余量不是判定。最薄日压到座位线以下时，读者必须看到
    # 缺几只、那天最多能装几只，而不是一个听着还有余量的倍数。
    def _seat_line(md):
        return next((l for l in md.splitlines() if "换成你能装几只" in l), "")

    _thin_alarm_line = _seat_line("\n".join(entry_gate_md(
        dict(_eg_ok, shipped_min_names=3), seats=5)))
    chk("leg48m entry gate: a thin day below the seat count raises the pool alarm with the "
        "size of the hole (3 names vs 5 seats = 2 short, at most 3 seats fillable) and "
        "prints no multiple",
        "池子告警" in _thin_alarm_line and "还少 **2 只**" in _thin_alarm_line
        and "最多装 3 只" in _thin_alarm_line and "倍" not in _thin_alarm_line,
        _thin_alarm_line[:200])
    _thin_equal_line = _seat_line("\n".join(entry_gate_md(
        dict(_eg_ok, shipped_min_names=5), seats=5)))
    chk("leg48n entry gate: a thin day exactly equal to the seat count is the zero-buffer "
        "reading -- neither an alarm nor a multiple",
        "刚好装满" in _thin_equal_line and "余量为零" in _thin_equal_line
        and "池子告警" not in _thin_equal_line and "倍" not in _thin_equal_line,
        _thin_equal_line[:200])
    _thin_gap_line = _seat_line("\n".join(entry_gate_md(_eg_ok, seats=5)))
    chk("leg48o entry gate: above the seat line the buffered reading prints the gap to the "
        "alarm as a count, so '10.2x' is never the only thing a reader gets",
        "离座位线还有 **46 只**缓冲" in _thin_gap_line and "10.2 倍" in _thin_gap_line
        and "池子告警" not in _thin_gap_line, _thin_gap_line[:200])

    # r1758: 「最薄的一天也还有 51 只」没说哪天。日期与暖机注解只有一个实现（CEO 页），
    # 票面只转发；两个面不同代时宁可说不同代，也不借一个日期。
    _reach_edge = {"shipped_row": {"thin": 51, "thin_date": "2020-01-02"},
                   "edge_reading": {"thin_is_warmup_edge": True, "warmup_edge_bars": 20,
                                    "core_thin": 56, "core_thin_date": "2020-02-13"}}
    _reach_line = _seat_line("\n".join(entry_gate_md(_eg_ok, seats=5, reach=_reach_edge)))
    chk("leg48p entry gate: the thin day carries its own date and the warm-up note on the "
        "ticket too (51 is the window's first bar, run-time thin 56), read from the reach face",
        "2020-01-02" in _reach_line and "暖机边界" in _reach_line
        and "56 只（2020-02-13）" in _reach_line and "不是风险" in _reach_line,
        _reach_line[-170:])
    _reach_none_line = _seat_line("\n".join(entry_gate_md(_eg_ok, seats=5, reach=False)))
    chk("leg48q entry gate: without the reach face the ticket says the date is not on this "
        "face -- it borrows no date and drops none of the readings it does have",
        "这张面没有给" in _reach_none_line and "10.2 倍" in _reach_none_line
        and "2020" not in _reach_none_line, _reach_none_line[-140:])

    # leg48r-s (r1759): 「那就抬闸啊」的下一问。票面必须与 CEO 页同一句话，且缺面/判不了价时
    # 明写「这张面没有给 / 不等于零」——「抬闸会很贵」在 r1757 之前只是一句推断，没定过价。
    _rp_face = {"config": {"card_seats": 12},
                "reach": {"gate_m": 1000.0},
                "verdict": {"verdict": "RAISE_COSTS_MONEY", "cost_pp": -7.16,
                            "shipped_cagr": 0.0841, "reachable_cagr": 0.0125,
                            "reachable_gate_cny": 1000000000.0,
                            "reachable_bars_below_seats": 700},
                "rows": [{"min_amt_cny": 1000000000.0, "card": {"bars": 1663}}]}
    _rp_line = "\n".join(raise_price_md(face=_rp_face))
    chk("leg48r raise price: the ticket prints the reachable rung's own year against the "
        "shipped one (-7.16pp) and the decision days it cannot fill (700/1663)",
        "1000M" in _rp_line and "1.25%" in _rp_line and "8.41%" in _rp_line
        and "-7.16pp" in _rp_line and "700/1663" in _rp_line, _rp_line[-190:])
    _rp_missing = "\n".join(raise_price_md(face=None))
    chk("leg48s raise price: with no face the ticket says the face did not give it and prints "
        "no cost at all", "这张面没有给" in _rp_missing and "7.16" not in _rp_missing,
        _rp_missing[-140:])

    # 49a-e. r1455: the sheet sizes to the permission the desk itself published. r1450
    # printed a floor (k=0.393073) and its prereg requirement 4 asked for it to be carried
    # into the 11-11 ticket with the unused readings beside it; nobody read it, so the file
    # a desk executes ordered 6.72pp more than the file that authorises it. Legs: the trim
    # exists and lands under the floor / the unused readings are the ones NOT chosen /
    # inside the floor prints nothing to sell / a missing receipt is UNKNOWN not a pass /
    # the section actually reaches the page.
    _pb_tk = {"nav": 100000.0, "beta_k": 0.50, "book_weight": 0.50, "cash_weight": 0.50,
              "cash_leg": "GC001 (1-day repo, observed close)", "cash_amount": 50000.0,
              "underspend_pct": 0.0,
              "order": [{"symbol": "A", "price": 3.33, "lots": 75, "shares": 7500,
                         "amount": 24975.0, "weight": 0.25, "class": "equity"},
                        {"symbol": "B", "price": 3.33, "lots": 75, "shares": 7500,
                         "amount": 24975.0, "weight": 0.25, "class": "equity"}]}
    _pb_perm = {"decision_date": "2026-11-11", "permitted_k": 0.40, "k_now": 0.50,
                "naive_max_over_all_readings": {"k": 0.55},
                "readings": {"baseline_published": {"k": 0.50, "kind": "circular",
                                                    "delta_vs_now_pp": 0.0},
                             "window": {"k": 0.412, "kind": "path", "delta_vs_now_pp": -4.76},
                             "universe": {"k": 0.432, "kind": "path", "delta_vs_now_pp": -2.81},
                             "window_x_universe": {"k": 0.40, "kind": "path",
                                                   "delta_vs_now_pp": -6.72},
                             "denominator": {"k": 0.544, "kind": "static",
                                             "delta_vs_now_pp": 8.42}}}
    _pb = permission_block(_pb_tk, _pb_perm)
    chk("leg49a permission: an order over the floor carries the integer-lot trim, and the "
        "trim lands at or below the floor (never rounded back over it)",
        _pb["status"] == "trim_required" and _pb["verdict"] == "TRIM_REQUIRED"
        and _pb["trim"]["lots_sell_total"] == 30 and _pb["trim"]["k_after"] <= 0.40 + 1e-9
        and [r["lots_target"] for r in _pb["trim"]["legs"]] == [60, 60],
        "k_after=%.6f" % _pb["trim"]["k_after"])
    chk("leg49b permission: the unused readings are the ones the order did NOT choose "
        "(three of them here, and never the floor or the size in force)",
        len(_pb["unused_readings"]) == 3
        and {u["ruler"] for u in _pb["unused_readings"]} == {"window", "universe", "denominator"}, "")
    _pb_in = permission_block(dict(_pb_tk, beta_k=0.35), _pb_perm)
    _pb_in_md = "\n".join(permission_md(_pb_in))
    chk("leg49c permission: inside the floor there is nothing to sell and the page says so",
        _pb_in["verdict"] == "WITHIN_PERMISSION" and _pb_in["trim"] is None
        and "卖出合计" not in _pb_in_md and "WITHIN_PERMISSION" in _pb_in_md, "")
    _pb_unk = permission_block(_pb_tk, None)
    _pb_unk_md = "\n".join(permission_md(_pb_unk))
    chk("leg49d permission: a missing receipt reads as UNKNOWN, never as a pass",
        _pb_unk["status"] == "unreadable" and "无法核验" in _pb_unk_md
        and "WITHIN_PERMISSION" not in _pb_unk_md and "卖出合计" not in _pb_unk_md, "")
    _pb_md = "\n".join(permission_md(_pb))
    chk("leg49e permission: the sheet carries the section, and an absent block prints "
        "nothing rather than a blank claim",
        "按谁的额度下单" in _pb_md and "TRIM_REQUIRED" in _pb_md and "不可执行" in _pb_md
        and "按谁的额度下单" not in card(_pb_tk, None, None, "2026-11-30", 0.2,
                                         {"inception": "2024-01-01"})
        and "按谁的额度下单" in card(_pb_tk, None, None, "2026-11-30", 0.2,
                                    {"inception": "2024-01-01", "permission": _pb}), "")
    _pb_cf = permission_block(_pb_tk, _pb_perm,
                              {"k_floor": 0.40, "cells": {"window": {"k": 0.999}}})
    _pb_cf_md = "\n".join(permission_md(_pb_cf))
    chk("leg49f permission: two published faces quoting different k for the SAME reading "
        "are printed as a CONFLICT, and the sheet stops claiming it obeys the permission",
        _pb_cf["status"] == "conflict" and _pb_cf["verdict"] == "PERMISSION_FACES_CONFLICT"
        and "矛盾" in _pb_cf_md and "PERMISSION_FACES_CONFLICT" in _pb_cf_md
        and any("window" in c for c in _pb_cf["conflicts"]), _pb_cf["conflicts"][:1])
    # r1559: `rulers.k_floor` is the minimum over ALL cells (a static mix can sit there);
    # `permitted_k` is the minimum over PATH cells. Comparing them was the old conflict test
    # and it fired forever once the two minima stopped being the same cell (live 11-11:
    # 0.343508 static vs 0.432195 path) -- the executable sheet called itself CONFLICT on a
    # book that obeys. A static mix must not vote, and a definition difference is not an alarm.
    _pb_rows = {n: {"k": c["k"]} for n, c in _pb_perm["readings"].items()}
    _pb_st = permission_block(_pb_tk, _pb_perm, {"k_floor": 0.30, "cells": _pb_rows})
    _pb_st_md = "\n".join(permission_md(_pb_st))
    chk("leg49j permission: a static mix sitting below the path floor is NOT a conflict, and "
        "the sheet says which reading binds and which one does not vote",
        _pb_st["status"] != "conflict" and _pb_st["conflicts"] == []
        and _pb_st["rulers_floor"] == 0.30 and _pb_st["path_floor"] == 0.40
        and _pb_st["floor_excludes"] == ["baseline_published", "denominator"]
        and "这个额度由谁给出" in _pb_st_md and "不互相校验" in _pb_st_md, "")
    _pb_bad = dict(_pb_perm, permitted_k=0.41)
    chk("leg49k permission: a permitted_k that is not its own path minimum is a real "
        "conflict (the face contradicts itself, whoever else agrees with it)",
        permission_block(_pb_tk, _pb_bad, {"cells": _pb_rows})["status"] == "conflict", "")

    # 49g-i. r1515: the per-name cut the floor made now reaches the sheet an operator
    # executes, with the producer's own arithmetic and sentence (the CEO page has read it
    # since r1514; the ticket printed only the single total). An unusable table is named --
    # a blank line here would read as "the floor cut nothing".
    _kg_face = KG.compute(KG._fixture())
    _pb_kg_md = "\n".join(permission_md(
        permission_block(_pb_tk, _pb_perm, k_gap={"status": "ok", "face": _kg_face})))
    chk("leg49g permission: the sheet prints the per-name cut, name by name, in the "
        "producer's own sentence",
        KG.sentence(_kg_face) in _pb_kg_md
        and all(str(r["symbol"]) in _pb_kg_md for r in _kg_face["rows"])
        and "再买一手要上调 k" in _pb_kg_md,
        "rows=%d total=%.2f" % (len(_kg_face["rows"]), _kg_face["short_total_cny"]))
    _pb_kgx_md = "\n".join(permission_md(
        permission_block(_pb_tk, _pb_perm,
                         k_gap={"status": "mismatch",
                                "detail": "面是 2026-01-02 的、这一张是 2026-01-01 的"})))
    chk("leg49h permission: another bar's table is printed as unusable, never as 'no cut', "
        "and its per-name rows stay off the sheet",
        "无法核验" in _pb_kgx_md and "2026-01-02" in _pb_kgx_md
        and "再买一手要上调 k" not in _pb_kgx_md, "")
    _kgblk = k_gap_block({"ticket": KG._fixture()["ticket"], "k_now": 0.40, "k_rule": 0.50,
                          "as_of": "2026-01-01", "base": {}, "sizing_floor": {}})
    chk("leg49i k-gap block: this sheet's own ticket decomposes, and a ticket with no rule "
        "size is named unreadable instead of printed as a zero cut",
        _kgblk["status"] == "ok" and _kgblk["face"]["short_total_cny"] > 0
        and k_gap_block({"ticket": {"nav": 1.0, "order": [{"symbol": "A", "price": 1.0}]}}
                        )["status"] == "unreadable",
        "status=%s total=%.2f" % (_kgblk["status"], _kgblk["face"]["short_total_cny"]))

    # 50a-c. r1457: the sheet carries whether the floor is still in force on the PATH,
    # not only whether this one sheet was trimmed. A trim printed here is not obedience
    # on the next decision bar (r1456: the schedule carries no memory of it).
    _fl_re = {"assessed": {"verdict": "REAPPLY_REQUIRED", "floor": 0.393073,
                           "floor_issued": "2026-11-11", "k_schedule_last": 0.460253,
                           "action": "apply the trim again on the next decision bar"}}
    _fl_re_md = "\n".join(floor_ledger_md(_fl_re))
    chk("leg50a floor ledger: a floor the path no longer satisfies is printed on the sheet "
        "as REAPPLY_REQUIRED, with the action",
        "REAPPLY_REQUIRED" in _fl_re_md and "重新裁剪" in _fl_re_md
        and "apply the trim again" in _fl_re_md, "")
    _fl_none_md = "\n".join(floor_ledger_md(None))
    chk("leg50b floor ledger: a missing ledger reads as UNVERIFIABLE, never as compliance",
        "无法核验" in _fl_none_md and "REAPPLY_REQUIRED" not in _fl_none_md, "")
    _fl_h = {"assessed": {"verdict": "HOLDING", "floor": 0.393073,
                          "floor_issued": "2026-11-11", "k_schedule_last": 0.38}}
    _fl_h_md = "\n".join(floor_ledger_md(_fl_h))
    chk("leg50c floor ledger: HOLDING says the path itself is under the floor and no re-trim "
        "is needed",
        "HOLDING" in _fl_h_md and "无需再裁剪" in _fl_h_md, "")

    # 51a-b. r1466: the sheet that carries the swap has to carry the trigger too, and an
    # absent trigger face prints one line instead of an empty section that reads as
    # "there is nothing to watch".
    _sw = {"criteria": {"toll_pp": 0.16}, "recheck_rule": "act on this bar: ...",
           "pairs": [{"leg_symbol": "159501", "sibling_symbol": "159513",
                      "today_gap_pp": 8.6708, "mean_gap_pp": 0.8316,
                      "one_off_gain_cny": 5038.7, "repeatable_gain_cny": 573.8,
                      "window_share": 0.6343, "source_verdict": "SWAP_SAVES",
                      "expiry": {"n_completed": 0, "n_censored": 1, "median_sessions": None},
                      "verdict": "ACT_ON_THIS_BAR"},
                     {"leg_symbol": "159577", "sibling_symbol": "513850",
                      "today_gap_pp": 0.19, "mean_gap_pp": -0.0758,
                      "one_off_gain_cny": None, "repeatable_gain_cny": None,
                      "window_share": 0.3948, "source_verdict": "GAP_IMMATERIAL",
                      "expiry": {"n_completed": 27, "n_censored": 1, "median_sessions": 3.0},
                      "verdict": "NOT_ACTIONABLE"}]}
    _sw_md = "\n".join(swap_trigger_md(_sw))
    chk("leg51a swap trigger: the sheet states when to look again, a censored episode is "
        "printed as unmeasured (not 0 sessions), and an immaterial pair is not priced at 0",
        "换票之后什么时候再看一次" in _sw_md and "未测" in _sw_md
        and "ACT_ON_THIS_BAR" in _sw_md and "钱不单列" in _sw_md
        and " volte" not in _sw_md, "")
    chk("leg51b swap trigger: an absent face prints one line, never a silent pass",
        "这一问答不了" in "\n".join(swap_trigger_md(None))
        and "换票之后什么时候再看一次" in "\n".join(swap_trigger_md(None)), "")

    # r1531: this section used to say "越过来回成本 0.16 pp" -- the manoeuvre is 0.32 pp, so a
    # reader who opened only this section waited for twice the gap it actually pays. The
    # section now takes the scope from the face and prints the manoeuvre beside the threshold.
    _sw_scoped = {"criteria": {"toll_pp": 0.16}, "recheck_rule": "act on this bar: ...",
                  "toll_scope": {"name": "one_exchange", "sides": 2, "pp": 0.16,
                                 "trip_sides": 4, "trip_pp": 0.32,
                                 "trip_is_not_the_threshold": True},
                  "pairs": []}
    _sc_md = "\n".join(swap_trigger_md(_sw_scoped))
    chk("leg51c swap trigger: the section names the scope of its threshold and prints the "
        "manoeuvre beside it, never in its place",
        "换这一次" in _sc_md and "整趟" in _sc_md and "0.32" in _sc_md
        and "来回成本" not in _sc_md, _sc_md[-200:])
    chk("leg51d swap trigger: a face without the scope is named as unscoped, never read as "
        "the whole manoeuvre",
        "没带范围标注" in "\n".join(swap_trigger_md(_sw))
        and "来回成本" not in "\n".join(swap_trigger_md(_sw)), "")

    # 51u-v. r1532: the freshness section above the swap block spoke only about the bar the
    # TICKET was priced on, so ten faces could each sit on an older day while the sheet read
    # `current`. r1530's face knew it and had no reader; the sheet now prints it.
    _sfi_rows = [{"leg": "sibling_entry", "bar": "2026-11-10", "lag_sessions": 0,
                  "status": "FRESH", "reason": "on the 2026-11-10 close"}]
    _sfi_ok = "\n".join(SFI.ticket_lines(
        {"verdict": "FRESH", "evidence_cutoff": "2026-11-10", "close_accept_time": "15:30",
         "n_legs": 10, "legs": _sfi_rows, "stale_legs": [], "inconsistent_legs": []}))
    chk("leg51u swap freshness: the sheet prints the bar each of the ten faces sits on",
        "10 个面都停在 2026-11-10" in _sfi_ok and "| 面 |" not in _sfi_ok, _sfi_ok[-200:])
    _sfi_bad = "\n".join(SFI.ticket_lines(
        {"verdict": "STALE", "evidence_cutoff": "2026-11-10", "close_accept_time": "15:30",
         "n_legs": 10,
         "legs": [{"leg": "sibling_entry", "bar": "2026-11-06", "lag_sessions": 2,
                   "status": "STALE", "reason": "2 session(s) behind the 2026-11-10 close"}],
         "stale_legs": ["sibling_entry"], "inconsistent_legs": []}))
    chk("leg51v swap freshness: a face on an older bar is named, never printed as same-day",
        "sibling_entry" in _sfi_bad and "2026-11-06" in _sfi_bad
        and "落后 2 个交易日" in _sfi_bad and "都停在" not in _sfi_bad, _sfi_bad[-200:])

    # 51w-x. r1536: the sheet answered "when is the next decision bar" twice, 19 trading days
    # apart, and the swap section's answer was not on the grid at all. The clock is now one
    # face and the sheet prints where the others disagree with it.
    _nd_agree = {"verdict": "AGREE",
                 "grid": {"rebal": 20, "as_of": "2026-11-10", "anchor_bar": "2026-10-14",
                          "phase": 0, "next_bar": "2026-11-11", "bars_away": 1,
                          "crosscheck": {"rule": "official calendar origin mod rebal == 0",
                                         "next_bar": "2026-11-11", "agrees": True}},
                 "claims": [{"name": "production_sheet", "printed": "2026-11-11",
                             "bars_from_sheet": 1, "on_grid": True, "agrees": True},
                            {"name": "swap_section", "printed": "2026-11-11",
                             "bars_from_sheet": 1, "on_grid": True, "agrees": True}],
                 "wrong_claims": [], "off_grid_claims": [], "worst_gap_bars": None,
                 "ledger_trace": {"bars": ["2026-10-26"], "n_moves": 35, "off_grid": []},
                 "sentence": "下一根决策 bar = 2026-11-11。"}
    _nd_md = "\n".join(NDC.md_lines(_nd_agree))
    chk("leg66 decision clock: the sheet prints one bar and the faces it checked",
        "**2026-11-11**" in _nd_md and "| production_sheet |" in _nd_md
        and "| swap_section |" in _nd_md and "AGREE" in _nd_md, _nd_md[-200:])
    _nd_bad = dict(_nd_agree, verdict="DISAGREE", wrong_claims=["swap_section"],
                   off_grid_claims=["swap_section"], worst_gap_bars=20)
    _nd_bad["claims"] = [_nd_agree["claims"][0],
                         {"name": "swap_section", "printed": "2026-12-08",
                          "bars_from_sheet": 20, "on_grid": False, "agrees": False}]
    _nd_bad_md = "\n".join(NDC.md_lines(_nd_bad))
    chk("leg67 decision clock: a face printing an off-grid date is named, not averaged away",
        "2026-12-08" in _nd_bad_md and "DISAGREE" in _nd_bad_md
        and "最大差 20 根" in _nd_bad_md, _nd_bad_md[-200:])
    chk("leg68 decision clock: an absent face says it cannot answer, never 'agrees'",
        "这一问答不了" in "\n".join(NDC.md_lines(None)), "")

    _st = {"verdict": "TWO_SECTIONS_OVERSELL_THE_LEG", "lot_residue_cny": 106.3,
           "actions": [{"side": "SELL", "symbol": "159501", "price": 2.069, "lots": 379,
                        "amount_cny": 78415.1},
                       {"side": "BUY", "symbol": "159513", "price": 1.705, "lots": 920,
                        "amount_cny": 156860.0}],
           "oversell": [{"symbol": "159501", "held": 444, "trim_sells": 65, "swapped": True,
                         "swap_sells": 444, "sections_add_up_to": 509,
                         "as_printed_excess": 65}],
           "swap_repricing": [{"leg": "159501", "sibling": "159513", "gain_published_cny": 5612.5,
                               "gain_on_trimmed_book_cny": 4791.3}],
           "overstated_total_cny": 1425.9,
           "widest_name": {"symbol": "159513", "share_of_risk_book": 0.3998},
           "baskets": {"n_before": 4, "n_after": 4}}
    _st_md = "\n".join(swap_stack_md(_st))
    chk("leg51c swap stack: the sheet prints the netted order and the lot count both sections "
        "would sell, instead of leaving two sections that disagree",
        "这张单真正要下的是一笔还是两笔" in _st_md and "159513" in _st_md
        and "多卖 **65 手**" in _st_md and "高估" in _st_md, "")
    chk("leg51d swap stack: an absent face prints one line, never a silent pass",
        "这一问答不了" in "\n".join(swap_stack_md(None)), "")

    _pos = {"verdict": "PRINTED_ROWS_UNDERSELL_THE_BOOK", "unexplained_total_cny": 67289.1,
            "unexplained": [{"symbol": "159501", "sheet_lots": 444, "printed_lots": 65,
                             "book_lots": 0, "delta_lots": 65, "delta_cny": 13448.5}],
            "next_order_base": {"bar": "2026-11-06", "risk_book_cny": 392400.9,
                                "cash_cny": 607599.1, "holdings": 4},
            "base_divergence_total_cny": 381115.4}
    _pos_md = "\n".join(positions_md(_pos))
    chk("leg51e positions: the sheet says how many printed lots are missing and in what money, "
        "and that the next order starts from the written book",
        "打印的动作能不能凑成账上的书" in _pos_md and "¥67,289" in _pos_md
        and "**+65 手**" in _pos_md and "下一张单从这本账起算" in _pos_md, "")
    chk("leg51f positions: an absent face prints one line, never a silent pass",
        "这一问答不了" in "\n".join(positions_md(None)), "")

    _base = {"status": "ok", "face": POSITIONS_FACE, "bar": "2026-11-06",
             "risk_book_cny": 392400.9, "cash_cny": 607599.1, "nav_cny": 1000000.0,
             "k_executed": 0.392401, "k_engine": 0.460253, "holdings": 4,
             "k_gap": 0.067852, "notional_gap_cny": 67852.0}
    _base_md = "\n".join(executed_base_md(_base))
    chk("leg51g base: the sheet says which book it sized from and prices the rule-vs-account "
        "gap in CNY instead of leaving it one document away",
        "这张单从哪一本账起算" in _base_md and "0.392401" in _base_md
        and "¥67,852" in _base_md and "本单的手数按执行账裁" in _base_md, "")
    chk("leg51h base: a stale or missing account never silently becomes the base",
        "这一问答不了" in "\n".join(executed_base_md(
            {"status": "absent", "sentence": "x", "face": POSITIONS_FACE}))
        and "不能用这本账起算" in "\n".join(executed_base_md(
            {"status": "stale", "sentence": "x", "face": POSITIONS_FACE})), "")
    # r1564: the book a sheet starts from may be something somebody typed, not something a
    # trade built (2026-11-11: 4 out, 5 in, 667,376 CNY, zero action rows). The sheet that
    # sizes off it must say which of the two it is.
    chk("leg51n base: a declared starting book is printed as a declaration, not a fill",
        "起点是声明，不是成交" in "\n".join(
            executed_base_md(dict(_base, arrival="declared", arrival_actions=0)))
        and "起点是声明" not in "\n".join(
            executed_base_md(dict(_base, arrival="traded"))), "")
    _bt = build_ticket(pd.Series({"A": 2.0, "B": 1.0}), pd.Series({"A": 10.0, "B": 20.0}),
                       0.5, 100000.0, n_hold=2, k_rule=0.6)
    chk("leg51i base: the ticket carries both the size it orders and the size the rule alone "
        "would pick, so a reader can tell them apart",
        _bt and abs(_bt["beta_k"] - 0.5) < 1e-9 and abs(_bt["beta_k_rule"] - 0.6) < 1e-9, "")

    # r1476: the fixed point. A ledger row written by the bar being priced is this ticket's
    # own outcome; feeding it back is a monotone descent (0.389744 -> 0.389298 -> 0.388680).
    _same = sizing_level({"status": "ok", "bar": "2026-11-06", "k_executed": 0.388680},
                         "2026-11-06", 0.393073)
    _prev = sizing_level({"status": "ok", "bar": "2026-10-14", "k_executed": 0.388680},
                         "2026-11-06", 0.393073)
    chk("leg51j sizing: a ledger row for the bar being priced cannot size that bar (it is "
        "the ticket's own outcome), while a row from an earlier bar still can",
        abs(_same["k"] - 0.393073) < 1e-9 and _same["source"] == "rule_same_bar_outcome"
        and abs(_prev["k"] - 0.388680) < 1e-9 and _prev["source"] == "executed", "")
    # two reruns of one bar must land on the SAME k -- the descent r1475 measured, pinned.
    _k = 0.393073
    _drift = []
    for _ in range(3):
        _sz = sizing_level({"status": "ok", "bar": "2026-11-06", "k_executed": _k},
                           "2026-11-06", 0.393073)
        _drift.append(round(_sz["k"], 6))
        _k = round(_sz["k"] - 0.0006, 6)      # what the floor does to the executed k
    chk("leg51k sizing: three reruns of one bar cannot ratchet the ordered size downwards",
        len(set(_drift)) == 1, str(_drift))
    chk("leg51l sizing: the sheet PRINTS which of the two rules it used, so an operator can "
        "see a same-bar refusal instead of a silently smaller order",
        "本单的 k 不取这本账" in "\n".join(executed_base_md(
            dict(_base, sizing=_same)))
        and "本单按执行账" in "\n".join(executed_base_md(
            dict(_base, sizing=sizing_level({"status": "ok", "bar": "2026-10-14",
                                             "k_executed": 0.392401},
                                            "2026-11-06", 0.460253)))), "")

    _cap = sizing_level({"status": "ok", "bar": "2026-11-06", "k_executed": 0.388680},
                        "2026-11-06", 0.460253, floor=0.393073)
    chk("leg51m sizing: the ordered level is the authorized one -- the rule's k capped by "
        "the permission floor, so the sheet does not print a sell table for names the "
        "account never held",
        abs(_cap["k"] - 0.393073) < 1e-9 and _cap.get("capped_by_floor") is True
        and abs(sizing_level({"status": "ok", "bar": "2026-10-14", "k_executed": 0.30},
                             "2026-11-06", 0.460253, floor=0.393073)["k"] - 0.30) < 1e-9, "")

    # r1478: the band on the sheet. A pinned band that nothing prints is a config file.
    _pre = {"band": {"inside_pp": 10.43, "warn_pp": 20.86, "noise_pp": 10.43,
                     "production_effect": "advisory in v1"}
            if True else {}}
    _bb_ok = band_block(0.393073, "2026-11-06", _pre,
                        {"permitted_k": 0.393073}, {"k_now": 0.393073})
    chk("leg51n band: a k that sits on the signed floor reads inside, and the sheet prints "
        "the three numbers it was decided from",
        _bb_ok["zone"] == "inside" and _bb_ok["verdict"] == "WITHIN_BAND"
        and abs(_bb_ok["drift_pp"]) < 1e-9, str(_bb_ok.get("zone")))
    _pre2 = dict(_pre)
    _bb_miss = band_block(0.393073, "2026-11-06", {"band": {}}, {"permitted_k": 0.393073},
                          {"k_now": 0.393073})
    chk("leg51o band: a prereg without a published noise value reads as 'cannot answer', "
        "never as a pass -- the band has no default",
        _bb_miss["status"] == "unreadable"
        and "这一问答不了" in _bb_miss["sentence"], str(_bb_miss.get("sentence")))
    _bb_warn = band_block(0.393073, "2026-11-06", _pre2, {"permitted_k": 0.393073},
                          {"k_now": 0.513073})          # +12.00pp
    _bb_out = band_block(0.393073, "2026-11-06", _pre2, {"permitted_k": 0.393073},
                         {"k_now": 0.623073})            # +23.00pp
    chk("leg51p band: warn and outside are separated by the ruler's own 2 sd, and only "
        "outside asks for a receipt",
        _bb_warn["zone"] == "warn" and _bb_warn["verdict"] == "BAND_WARN"
        and _bb_warn.get("receipt") is None
        and _bb_out["zone"] == "outside" and _bb_out["verdict"] == "BAND_EXCEEDED"
        and (_bb_out.get("receipt") or {}).get("status") in ("ok", "unreadable"), "")
    # the flattering number is not the one that decides: ticket k can be on the floor while
    # the ruler itself has moved away from it.
    _bb_two = band_block(0.393073, "2026-11-06", _pre2, {"permitted_k": 0.393073},
                         {"k_now": 0.619073})            # fresh +22.6pp, ticket 0.0pp
    chk("leg51q band: the zone comes from the WORSE of the two distances -- a ticket that "
        "obeys the old floor while the ruler has moved is not reported as inside",
        _bb_two["zone"] == "outside" and abs(_bb_two["ticket_gap_pp"]) < 1e-9
        and abs(_bb_two["drift_pp"] - 22.6) < 1e-6, str(_bb_two.get("worst_pp")))
    # the re-issue list is scanned off the published tree, so a face that carries the floor
    # appears and a face that does not stays out.
    import tempfile
    _tmp = tempfile.mkdtemp()
    os.makedirs(os.path.join(_tmp, "sub"))
    with open(os.path.join(_tmp, "carries.json"), "w", encoding="utf-8") as f:
        json.dump({"permitted_k": 0.393073, "note": "x"}, f)
    with open(os.path.join(_tmp, "sub", "does_not.json"), "w", encoding="utf-8") as f:
        json.dump({"cagr": 0.393073, "k_label": "not a k value here"},
                  f)
    _qf = floor_quoting_faces(_tmp, 0.393073)
    chk("leg51r band: the re-issue list is derived by reading the published faces -- a face "
        "carrying the floor is named, a face holding the same digits under a non-k key is "
        "not",
        _qf["n"] == 1 and _qf["faces"][0]["face"].endswith("carries.json")
        and all("does_not" not in f["face"] for f in _qf["faces"]), str(_qf.get("faces")))
    chk("leg51s band: the printed section carries the band, the distances and the read-only "
        "promise, so the sheet cannot look silent about a drift",
        "这张单的 k 离签发的尺子有多远" in "\n".join(band_md(_bb_out))
        and "只读" in "\n".join(band_md(_bb_out))
        and "无法核验" in "\n".join(band_md(_bb_miss)), "")
    chk("leg51t band: a 0.000pp distance is labelled as constructed (the sheet's k IS the "
        "signed floor) instead of being read as a ruler that was re-read and agreed",
        _bb_ok.get("zero_is_structural") is True
        and "构造出来的，不是量出来的" in "\n".join(band_md(_bb_ok))
        and _bb_two.get("zero_is_structural") is False
        and "构造出来的，不是量出来的" not in "\n".join(band_md(_bb_two)), "")

    # ---- r1483: a ledger bar the price panel no longer carries must be withdrawn ----
    import tempfile as _tf
    _wd_dir = _tf.mkdtemp()
    _wd_idx = pd.DatetimeIndex(["2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"])
    with open(os.path.join(_wd_dir, "ledger.jsonl"), "w", encoding="utf-8") as f:
        for _d, _nav, _k in (("2026-11-04", 1.10, 0.5), ("2026-11-05", 1.11, 0.46),
                             ("2026-11-06", 1.12, 0.46), ("2026-11-09", 1.13, 0.46)):
            f.write(json.dumps({"date": _d, "nav": _nav, "ret": 0.001, "k": _k,
                                "k_cost": 0.0, "rf": 0.0, "decision": ""}) + "\n")
    _wd_state = {"inception": "2024-01-01", "beta_target": 0.2, "last_bar": "2026-11-09",
                 "last_k": 0.46, "nav": 1.13, "rows": 4}
    _st2, _bad2, _info2 = withdraw_unsupported_bars(_wd_state, _wd_idx, out_dir=_wd_dir,
                                                    now="2026-11-09T23:00:00")
    _rows2 = [json.loads(l) for l in open(os.path.join(_wd_dir, "ledger.jsonl"),
                                          encoding="utf-8") if l.strip()]
    _wrec = json.load(open(os.path.join(_wd_dir, "withdrawals.json"), encoding="utf-8"))
    chk("leg52a withdraw: a bar the panel stopped carrying is cut, not carried",
        [r["date"] for r in _bad2] == ["2026-11-09"]
        and [r["date"] for r in _rows2] == ["2026-11-04", "2026-11-05", "2026-11-06"]
        and _st2["last_bar"] == "2026-11-06" and abs(_st2["nav"] - 1.12) < 1e-12
        and _st2["rows"] == 3 and _info2["supported"] is False,
        "bars=%s state=%s nav=%.4f" % ([r["date"] for r in _rows2], _st2["last_bar"], _st2["nav"]))
    chk("leg52b withdraw: the cut is recorded with the values it removed, and a sentence "
        "carries it to the sheet",
        len(_wrec) == 1 and _wrec[0]["withdrawn"][0]["date"] == "2026-11-09"
        and _wrec[0]["panel_last"] == "2026-11-06"
        and "2026-11-09" in (withdrawals_line(out_dir=_wd_dir) or ""),
        str((_wrec[0].get("withdrawn") or [{}])[0].get("date")))
    _st3, _bad3, _info3 = withdraw_unsupported_bars(
        {"last_bar": "2026-11-06", "nav": 1.12, "last_k": 0.46, "rows": 3}, _wd_idx,
        out_dir=_wd_dir)
    chk("leg52c withdraw: a supported state is untouched (no rows cut, no second record)",
        not _bad3 and _info3["supported"] is True and len(_rows2) == 3
        and _st3["last_bar"] == "2026-11-06"
        and len(json.load(open(os.path.join(_wd_dir, "withdrawals.json"),
                               encoding="utf-8"))) == 1, str(_bad3))

    # 52d/52e: the record may not describe the present -- read the ledger, not the log
    _rec2 = _tf.mkdtemp()
    with open(os.path.join(_rec2, "withdrawals.json"), "w", encoding="utf-8") as f:
        json.dump([{"withdrawn": [{"date": "2026-11-09", "nav": 1.13}],
                    "reason": "panel ended", "panel_last": "2026-11-06",
                    "state_rewound_to": "2026-11-06", "at": "2026-11-09 23:54:02"}], f)
    with open(os.path.join(_rec2, "ledger.jsonl"), "w", encoding="utf-8") as f:
        for _d in ("2026-11-06", "2026-11-09"):
            f.write(json.dumps({"date": _d, "nav": 1.12, "ret": 0.0, "k": 0.46}) + "\n")
    _line_back = withdrawals_line(out_dir=_rec2) or ""
    with open(os.path.join(_rec2, "ledger.jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"date": "2026-11-06", "nav": 1.12, "ret": 0.0, "k": 0.46}) + "\n")
    _line_gone = withdrawals_line(out_dir=_rec2) or ""
    chk("leg52d withdraw: a bar that came back is reported as live, not as a state that is "
        "still rewound (the 11-09 sheet printed the rewind while priced on 11-09)",
        "is live" in _line_back and "priced on the panel's own last bar" not in _line_back
        and "2026-11-09" in _line_back, _line_back)
    chk("leg52e withdraw: a bar that is still gone keeps the rewind sentence, so the two "
        "cases cannot read the same",
        "priced on the panel's own last bar" in _line_gone and "is live" not in _line_gone,
        _line_gone)

    # ---- r1489: a bar that came back must be RE-DERIVED from the panel, not carried ----
    _nav_ok = round(1.12 * (1.0 + 0.46 * 0.001 + 0.54 * 0.0001), 8)

    def _ri_fixture(row_nav, row_ret, drop_rp=False):
        d = _tf.mkdtemp()
        with open(os.path.join(d, "withdrawals.json"), "w", encoding="utf-8") as f:
            json.dump([{"withdrawn": [{"date": "2026-11-09", "nav": _nav_ok,
                                       "ret": 0.000514, "k": 0.46}],
                        "reason": "panel ended", "panel_last": "2026-11-06",
                        "state_rewound_to": "2026-11-06", "at": "2026-11-09 23:54:02"}], f)
        with open(os.path.join(d, "ledger.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"date": "2026-11-06", "nav": 1.12, "ret": 0.0, "k": 0.46}) + "\n")
            f.write(json.dumps({"date": "2026-11-09", "nav": row_nav, "ret": row_ret,
                                "k": 0.46}) + "\n")
            f.write(json.dumps({"date": "2026-11-10", "nav": 1.13, "ret": 0.0, "k": 0.46}) + "\n")
        ix = pd.DatetimeIndex(["2026-11-06", "2026-11-09", "2026-11-10"])
        _rp = pd.Series([0.0, 0.001, 0.0], index=ix)
        if drop_rp:
            _rp = _rp.drop(pd.Timestamp("2026-11-09"))
        return d, _rp, pd.Series([0.0, 0.0001, 0.0], index=ix), \
            pd.Series([0.46, 0.46, 0.46], index=ix)

    _dA, _rpA, _rfA, _kA = _ri_fixture(_nav_ok, 0.000514)
    _riA = reinstatement_check(_rpA, _rfA, _kA, out_dir=_dA, now="2026-11-10T03:30:00")
    _rowsA = _read_jsonl(os.path.join(_dA, "ledger.jsonl"))
    chk("leg52f reinstated: a bar that came back re-derives to the same number and is "
        "recorded as identical to both the ledger row and the row that was cut",
        _riA and _riA["records"][0]["status"] == "RECOMPUTED_IDENTICAL"
        and abs(_riA["records"][0]["nav_delta"]) <= 1e-9
        and _riA["records"][0]["same_as_withdrawn"] is True
        and not _riA["rewritten"]
        and len(_rowsA) == 3 and abs(_rowsA[1]["nav"] - _nav_ok) < 1e-12
        and "重算值不是旧副本" in "\n".join(reinstatement_md(_riA)), str(_riA))

    _dB, _rpB, _rfB, _kB = _ri_fixture(1.13, 0.0)
    _riB = reinstatement_check(_rpB, _rfB, _kB, out_dir=_dB, now="2026-11-10T03:30:00")
    _rowsB = _read_jsonl(os.path.join(_dB, "ledger.jsonl"))
    _fac = _nav_ok / 1.13
    chk("leg52g reinstated: a carried row that disagrees with the panel is rewritten, "
        "marked restated_at, and the later nav is rescaled so the chain stays consistent",
        _riB and _riB["records"][0]["status"] == "REWRITTEN_FROM_PANEL"
        and _riB["rewritten"] == ["2026-11-09"]
        and abs(_rowsB[1]["nav"] - _nav_ok) < 1e-8
        and _rowsB[1].get("restate_reason", "").startswith("reinstated bar")
        and abs(_rowsB[2]["nav"] - round(1.13 * _fac, 8)) < 1e-8
        and _rowsB[2].get("restated_at") is None
        and "账本行与面板重算不一致" in "\n".join(reinstatement_md(_riB)), str(_rowsB))

    _dC, _rpC, _rfC, _kC = _ri_fixture(_nav_ok, 0.000514, drop_rp=True)
    _riC = reinstatement_check(_rpC, _rfC, _kC, out_dir=_dC, now="2026-11-10T03:30:00")
    chk("leg52h reinstated: a bar whose panel inputs are missing is named UNVERIFIABLE and "
        "left untouched (an unproven row is never silently blessed)",
        _riC and _riC["records"][0]["status"] == "UNVERIFIABLE"
        and _riC["records"][0]["missing"]
        and not _riC["rewritten"]
        and abs(_read_jsonl(os.path.join(_dC, "ledger.jsonl"))[1]["nav"] - _nav_ok) < 1e-12
        and "无法核验" in "\n".join(reinstatement_md(_riC)), str(_riC))

    # ---- r1490: the rewrite must keep BOTH numbers on the row, and a later run must say so ----
    _dD, _rpD, _rfD, _kD = _ri_fixture(1.13, 0.0)
    _riD = reinstatement_check(_rpD, _rfD, _kD, out_dir=_dD, now="2026-11-10T03:30:00")
    _rowsD = _read_jsonl(os.path.join(_dD, "ledger.jsonl"))
    chk("leg52i reinstated: a rewritten row keeps what was published (nav_published/"
        "ret_published) on the row itself, so the old number survives the next run",
        _riD and _riD["records"][0]["status"] == "REWRITTEN_FROM_PANEL"
        and abs(float(_rowsD[1]["nav_published"]) - 1.13) < 1e-12
        and _rowsD[1]["ret_published"] == 0.0
        and abs(float(_rowsD[1]["nav"]) - _nav_ok) < 1e-8
        and _rowsD[1].get("restated_at") == "2026-11-10T03:30:00"
        and _rowsD[1].get("later_rows_rescaled") == 1
        and _riD["records"][0].get("chain_intact") is True, str(_rowsD))

    # second run: the row now agrees with the panel, and the sheet must still print its history
    _riD2 = reinstatement_check(_rpD, _rfD, _kD, out_dir=_dD, now="2026-11-11T03:30:00")
    _mdD2 = "\n".join(reinstatement_md(_riD2))
    chk("leg52j reinstated: on a later run an already-restated bar reports its published and "
        "settled values instead of reading as 'never moved'",
        _riD2 and _riD2["records"][0]["status"] == "RECOMPUTED_IDENTICAL"
        and _riD2["settled_restated"] == ["2026-11-09"]
        and (_riD2["records"][0].get("settled_restated") or {}).get("published_nav") == 1.13
        and "定格后被改述过" in _mdD2 and "1.13000000" in _mdD2, str(_riD2))

    _hist = reinstated_history(os.path.join(_dD, "ledger.jsonl"))
    _mdH = "\n".join(reinstated_history_md(_hist))
    chk("leg52k reinstated: the sheet's ledger-history block reads the LEDGER ROWS (not the "
        "per-run reinstatements.json) and prints published vs settled plus the chain verdict",
        _hist.get("readable") is True and _hist["bars"] == ["2026-11-09"]
        and _hist["records"][0]["nav_published"] == 1.13
        and not _hist["chain_broken"]
        and "发布时 NAV" in _mdH and "1.13000000" in _mdH
        and "链条校验" in _mdH, str(_hist))

    # a chain that no longer compounds must be named, never printed as a dash
    _dE, _rpE, _rfE, _kE = _ri_fixture(1.13, 0.0)
    reinstatement_check(_rpE, _rfE, _kE, out_dir=_dE, now="2026-11-10T03:30:00")
    _rowsE = _read_jsonl(os.path.join(_dE, "ledger.jsonl"))
    _rowsE[2]["nav"] = round(float(_rowsE[2]["nav"]) * 1.01, 8)      # break the chain on purpose
    with open(os.path.join(_dE, "ledger.jsonl"), "w", encoding="utf-8") as f:
        for _r in _rowsE:
            f.write(json.dumps(_r, ensure_ascii=False) + "\n")
    _histE = reinstated_history(os.path.join(_dE, "ledger.jsonl"))
    _mdE = "\n".join(reinstated_history_md(_histE))
    chk("leg52l reinstated: a ledger whose restated bar no longer compounds says so "
        "(expected vs ledger printed), it does not print a clean chain",
        _histE and len(_histE["chain_broken"]) == 1
        and "链条没接上" in _mdE, (_mdE[-300:] if _mdE else str(_histE)))

    # the gate must not read 8-decimal rounding as a broken chain (measured on the real
    # 2026-11-06 row: expected 1.46125781 vs rescaled ledger 1.46125782 = 1e-8, after a
    # genuinely correct rescale)
    _dF = _tf.mkdtemp()
    with open(os.path.join(_dF, "withdrawals.json"), "w", encoding="utf-8") as f:
        json.dump([{"withdrawn": [{"date": "2026-11-06", "nav": 1.45936114, "ret": -0.00874174,
                                   "k": 0.460253}],
                    "reason": "panel ended", "panel_last": "2026-11-05",
                    "state_rewound_to": "2026-11-05", "at": "2026-11-06T23:54:02"}], f)
    with open(os.path.join(_dF, "ledger.jsonl"), "w", encoding="utf-8") as f:
        for _d, _n, _r, _k in (("2026-11-03", 1.472231, 0.0, 0.460253),
                               ("2026-11-04", 1.472231, 0.0, 0.460253),
                               ("2026-11-05", 1.472231, 0.0, 0.460253),
                               ("2026-11-06", 1.45936114, -0.00874174, 0.460253),
                               ("2026-11-09", 1.45787328, -0.00101953, 0.460253)):
            f.write(json.dumps({"date": _d, "nav": _n, "ret": _r, "k": _k}) + "\n")
    _rpF = pd.Series([0.0, 0.0, 0.0, (-0.00874174 / 0.460253) + 0.005, 0.0],
                     index=pd.DatetimeIndex(["2026-11-03", "2026-11-04", "2026-11-05",
                                             "2026-11-06", "2026-11-09"]))
    _rfF = pd.Series([0.0] * 5, index=_rpF.index)
    _kF = pd.Series([0.460253] * 5, index=_rpF.index)
    _riF = reinstatement_check(_rpF, _rfF, _kF, out_dir=_dF, now="2026-11-10T04:10:00")
    _rowsF = _read_jsonl(os.path.join(_dF, "ledger.jsonl"))
    _gapF = abs(round(float(_rowsF[3]["nav"]) * (1.0 + float(_rowsF[4]["ret"])), 8)
                - float(_rowsF[4]["nav"]))
    chk("leg52m reinstated: a correct rescale whose 8-decimal rounding leaves a 1e-8 gap is "
        "read as an intact chain (the gate scales with rounding, it does not print a false red)",
        _riF and _riF["records"][0]["status"] == "REWRITTEN_FROM_PANEL"
        and _riF["records"][0].get("chain_intact") is True
        and _gapF > 1e-9 and _gapF < 1e-7
        and not _riF["chain_broken"], "gap=%.3e rec=%s" % (_gapF, _riF["records"][0]))

    # ---- r1581: one store unit of nav is a NAMED band, not "identical" and not "rewritten" ----
    _dG, _rpG, _rfG, _kG = _ri_fixture(round(_nav_ok - 1e-8, 8), 0.000514)
    _riG = reinstatement_check(_rpG, _rfG, _kG, out_dir=_dG, now="2026-11-10T03:30:00")
    _rowsG = _read_jsonl(os.path.join(_dG, "ledger.jsonl"))
    chk("leg52n reinstated: a bar whose nav moved by ONE store unit (ret identical) is named "
        "ROUNDED_PATH_DIFF, left untouched, and its delta is priced in ulps",
        _riG and _riG["records"][0]["status"] == "ROUNDED_PATH_DIFF"
        and abs(_riG["records"][0]["nav_delta_ulp"]) == 1.0
        and _riG["rounded_path_diff"] and _riG["rounded_path_diff"][0]["date"] == "2026-11-09"
        and not _riG["rewritten"]
        and _rowsG[1].get("restated_at") is None
        and abs(float(_rowsG[1]["nav"]) - round(_nav_ok - 1e-8, 8)) < 1e-12
        and "存储单位" in "\n".join(reinstatement_md(_riG)), str(_riG["records"][0]))

    _dH, _rpH, _rfH, _kH = _ri_fixture(round(_nav_ok - 2e-8, 8), 0.000514)
    _riH = reinstatement_check(_rpH, _rfH, _kH, out_dir=_dH, now="2026-11-10T03:30:00")
    chk("leg52o reinstated: two store units is a REAL restatement again -- the band is one "
        "unit wide and the rewrite path still fires beyond it",
        _riH and _riH["records"][0]["status"] == "REWRITTEN_FROM_PANEL"
        and abs(_riH["records"][0]["nav_delta_ulp"]) == 2.0
        and _riH["rewritten"] == ["2026-11-09"], str(_riH["records"][0]))

    # leg53: the floor is a MEMORY, not a single regenerated file (r1497). The sheet capped k
    # from PERMISSION_FACE, a current-moment object rewritten every run; if it is missing the
    # trim disappears silently while the append-only ledger still remembers every issued floor.
    import shutil
    import tempfile
    _dS = tempfile.mkdtemp(prefix="etf_floor_src_")
    try:
        def _w(name, obj):
            with open(os.path.join(_dS, name), "w", encoding="utf-8") as f:
                json.dump(obj, f)

        _w("etf_book_rebalance_permission.json",
           {"permitted_k": 0.393073, "decision_date": "2026-11-11"})
        _a = sheet_floor(results_dir=_dS)
        os.remove(os.path.join(_dS, "etf_book_rebalance_permission.json"))
        _w("etf_book_floor_ledger.json",
           {"rows": [{"decision_date": "2026-11-11", "permitted_k": 0.393073,
                      "issued_at": "2026-11-09T21:27:27+0800"},
                     {"decision_date": "2026-12-09", "permitted_k": 0.350000,
                      "issued_at": "2026-12-09T02:00:00+0800"}]})
        _b = sheet_floor(results_dir=_dS)
        os.remove(os.path.join(_dS, "etf_book_floor_ledger.json"))
        _c = sheet_floor(results_dir=_dS)
    finally:
        shutil.rmtree(_dS, ignore_errors=True)
    chk("leg53 a missing permission receipt does not uncap the sheet: receipt -> ledger last "
        "issued row -> UNKNOWN (never a pass)",
        abs(_a["floor"] - 0.393073) < 1e-9 and _a["source"] == "permission_receipt"
        and _a.get("note") is None
        and abs(_b["floor"] - 0.350000) < 1e-9 and _b["source"] == "floor_ledger"
        and _b.get("note") and "2026-12-09" in _b["note"]
        and _c["floor"] is None and _c["source"] == "none",
        "a=%s/%.6f b=%s/%.6f c=%s" % (_a["source"], _a["floor"], _b["source"],
                                      _b["floor"], _c["source"]))
    chk("leg53b the sheet names where its floor came from -- a fallback never prints as "
        "business as usual",
        "权限面" in " ".join(floor_source_md(_a))
        and "额度台账" in " ".join(floor_source_md(_b))
        and "没有 floor" in " ".join(floor_source_md(_c)),
        "")

    # leg54-57 (r1499): the premium reading has to reach the sheet, per leg, and an absent
    # leg must be named rather than read as "no premium". Fixtures only -- no IO on results/.
    import tempfile
    _face = {"ticket_path": "results\\etf_book_order\\TICKET-2026-11-09.json",
             "legs": [{"symbol": "AAA", "class": "crossborder", "latest_pct": 8.9,
                       "median_pct": 1.76, "lag_spread_median_pp": 0.51,
                       "lag_spread_latest_pp": 5.46, "latest_nav_lag_days": 3,
                       "nav_source": "cache-stale", "verdict": "LAG_DOMINATED"},
                      {"symbol": "BBB", "class": "equity", "latest_pct": -0.65,
                       "median_pct": 0.11, "lag_spread_median_pp": 0.33,
                       "lag_spread_latest_pp": 1.40, "latest_nav_lag_days": 3,
                       "nav_source": "cache-stale", "verdict": "MIXED"}]}
    with tempfile.TemporaryDirectory() as _td:
        with open(os.path.join(_td, "PREMIUM-PERSISTENCE.json"), "w",
                  encoding="utf-8") as _f:
            json.dump(_face, _f, ensure_ascii=False)
        # r1499b: the percentile face is a SECOND producer -- its ticket is a dict, so a
        # loader that parses a path answers None for the whole face and prints "no ranking".
        _pct_face = {"ticket": {"path": "results\\etf_book_order\\TICKET-2026-11-09.json",
                                "as_of": "2026-11-09"},
                     "legs": [{"symbol": "AAA", "n": 657, "rank_of_latest": 0.9976,
                               "verdict": "UPPER_TAIL"},
                              {"symbol": "BBB", "n": 325, "rank_of_latest": 0.17,
                               "verdict": "LOWER"}],
                     "summary": {"sentence": "AAA 第 100 分位", "revert_to_own_median_cny": 28958.7}}
        with open(os.path.join(_td, "PREMIUM-PERCENTILE.json"), "w",
                  encoding="utf-8") as _f:
            json.dump(_pct_face, _f, ensure_ascii=False)
        _tk2 = {"order": [{"symbol": "AAA"}, {"symbol": "BBB"}]}
        _pr2 = premium_read(_tk2, "2026-11-09", results_dir=_td)
        _md2 = "\n".join(premium_read_md(_pr2))
        chk("leg54 the sheet prints the premium of the legs it orders",
            _pr2["status"] == "produced" and len(_pr2["rows"]) == 2
            and _pr2["lag_dominated"] == ["AAA"] and not _pr2["missing_legs"],
            "rows=%d lag=%s" % (len(_pr2["rows"]), _pr2["lag_dominated"]))
        chk("leg55 the leg whose reading is the stamp's is named on the sheet",
            "AAA" in _md2 and "NAV 戳" in _md2 and "不由溢价决定" in _md2
            and _pr2.get("stale") is False,
            "lag=%s" % _pr2["lag_dominated"])
        chk("leg58 the ranking carries its own denominator and the producer's sentence",
            _pr2["pct_status"] == "produced"
            and abs(_pr2["rows"][0]["rank"] - 0.9976) < 1e-9
            and _pr2["rows"][0]["rank_n"] == 657
            and "99.8% (n=657)" in _md2 and "第 100 分位" in _md2
            and "28,959" in _md2 and _pr2["pct_missing_legs"] == []
            and _pr2["pct_stale"] is False,
            "rank=%s n=%s" % (_pr2["rows"][0]["rank"], _pr2["rows"][0]["rank_n"]))
        chk("leg59 a leg with no ranking is named, and a missing ranking face is not 'median'",
            (premium_read({"order": [{"symbol": "AAA"}, {"symbol": "ZZZ"}]},
                          "2026-11-09", results_dir=_td)["pct_missing_legs"] == ["ZZZ"]),
            "pct_missing")
        _pr3 = premium_read({"order": [{"symbol": "AAA"}, {"symbol": "ZZZ"}]},
                            "2026-11-10", results_dir=_td)
        _md3 = "\n".join(premium_read_md(_pr3))
        chk("leg56 a leg the face never measured is named, not read as zero premium",
            _pr3["missing_legs"] == ["ZZZ"] and "ZZZ" in _md3 and "没测" in _md3
            and _pr3.get("stale") is True and "不是本单的日子" in _md3,
            "missing=%s stale=%s" % (_pr3["missing_legs"], _pr3.get("stale")))
        chk("leg60 a ranking cut for another session says so on the sheet",
            _pr3["pct_stale"] is True and "分位面切的是" in _md3,
            "pct_stale=%s" % _pr3.get("pct_stale"))
        with tempfile.TemporaryDirectory() as _empty:
            _pr4 = premium_read(_tk2, "2026-11-09", results_dir=_empty)
            _md4 = "\n".join(premium_read_md(_pr4))
        chk("leg57 a missing premium face says so, and says that is not 'no premium'",
            _pr4["status"] == "missing" and "不等于" in _md4,
            "status=%s" % _pr4["status"])
        with tempfile.TemporaryDirectory() as _only:
            with open(os.path.join(_only, "PREMIUM-PERSISTENCE.json"), "w",
                      encoding="utf-8") as _f:
                json.dump(_face, _f, ensure_ascii=False)
            _pr5 = premium_read(_tk2, "2026-11-09", results_dir=_only)
            _md5 = "\n".join(premium_read_md(_pr5))
        chk("leg61 a missing ranking face prints 'unknown', never a default position",
            _pr5["status"] == "produced" and _pr5["pct_status"] == "missing"
            and "没有分位读数" in _md5 and "未知" in _md5
            and _pr5["rows"][0]["rank"] is None,
            "pct_status=%s" % _pr5["pct_status"])
        # leg62-65 (r1501): the forward reading r1500 built -- what the price did AFTER a
        # reading like today's -- reached results/ only; the sheet now prints it per leg.
        _fwd_face = {"ticket_session": "2026-11-09", "verdict": "MIXED", "verdict_horizon": 20,
                     "sentence": "rank-IC -0.133 (5 legs)",
                     "caveat": "description, not a forecast",
                     "horizons": {"20": {"legs": [
                         {"symbol": "AAA", "latest_bucket": "TOP", "latest_pctile": 99.8,
                          "nonoverlap_obs": 13, "amount_cny": 235616.0,
                          "same_bucket_past_move_cny": -542.0,
                          "buckets": {"TOP": {"n": 124, "mean_pct": -0.95, "t": -2.6}}},
                         {"symbol": "BBB", "latest_bucket": "LOW", "latest_pctile": 17.0,
                          "nonoverlap_obs": 30, "amount_cny": 78522.0,
                          "same_bucket_past_move_cny": 382.2,
                          "buckets": {"LOW": {"n": 60, "mean_pct": 0.49, "t": 1.6}}}]}}}
        with open(os.path.join(_td, "PREMIUM-FORWARD.json"), "w",
                  encoding="utf-8") as _f:
            json.dump(_fwd_face, _f, ensure_ascii=False)
        _pr6 = premium_read(_tk2, "2026-11-09", results_dir=_td)
        _md6 = "\n".join(premium_read_md(_pr6))
        chk("leg62 the sheet prints what the price did after a reading like today's",
            _pr6["fwd_status"] == "produced" and len(_pr6["fwd_rows"]) == 2
            and _pr6["fwd_rows"][0]["bucket"] == "TOP"
            and abs(_pr6["fwd_rows"][0]["t"] + 2.6) < 1e-9
            and _pr6["fwd_rows"][0]["n"] == 124 and _pr6["fwd_stale"] is False
            and "-0.95%" in _md6,
            "rows=%d" % len(_pr6["fwd_rows"]))
        chk("leg63 the verdict and the sentence are the producer's, and the money column is CNY",
            _pr6["fwd_verdict"] == "MIXED" and "rank-IC -0.133" in _md6
            and _pr6["fwd_cny_total"] is not None
            and abs(_pr6["fwd_cny_total"] - (-542.0 + 382.2)) < 0.01
            and "-542" in _md6 and "235,616" in _md6,
            "cny=%s" % _pr6["fwd_cny_total"])
        _pr7 = premium_read({"order": [{"symbol": "AAA"}, {"symbol": "ZZZ"}]},
                            "2026-11-10", results_dir=_td)
        _md7 = "\n".join(premium_read_md(_pr7))
        chk("leg64 a leg with no forward row is named, and a stale forward face says so",
            _pr7["fwd_missing_legs"] == ["ZZZ"] and "没测" in _md7
            and _pr7["fwd_stale"] is True and "后续面切的是" in _md7,
            "missing=%s stale=%s" % (_pr7["fwd_missing_legs"], _pr7.get("fwd_stale")))
        with tempfile.TemporaryDirectory() as _nofwd:
            with open(os.path.join(_nofwd, "PREMIUM-PERSISTENCE.json"), "w",
                      encoding="utf-8") as _f:
                json.dump(_face, _f, ensure_ascii=False)
            _pr8 = premium_read(_tk2, "2026-11-09", results_dir=_nofwd)
            _md8 = "\n".join(premium_read_md(_pr8))
        chk("leg65 a missing forward face says 'not measured yet', never 'nothing happened'",
            _pr8["fwd_status"] == "missing" and "还没被量过" in _md8
            and _pr8["fwd_cny_total"] is None,
            "fwd_status=%s" % _pr8["fwd_status"])

        # ---- r1607: the reading has to name the session it was priced on, and a leg whose
        # "today" row sits on another day's bar may not be printed as this sheet's premium
        # (third copy of the r1605/r1606 disease, this time at the sheet).
        _face_s = {"ticket_path": "results\\etf_book_order\\TICKET-2026-11-09.json",
                   "ticket_session": "2026-11-09", "ticket_session_field": "base_bar",
                   "book_session": "2026-11-09",
                   "off_session_legs": [{"symbol": "BBB", "price_session": "2026-11-10",
                                         "ticket_session": "2026-11-09",
                                         "session_state": "PANEL_AHEAD"}],
                   "legs": [{"symbol": "AAA", "class": "equity", "latest_pct": 1.2,
                             "median_pct": 0.4, "session_state": "SAME_SESSION",
                             "price_session": "2026-11-09", "counted": True,
                             "verdict": "MIXED"},
                            {"symbol": "BBB", "class": "equity", "latest_pct": 9.9,
                             "median_pct": 0.4, "session_state": "PANEL_AHEAD",
                             "price_session": "2026-11-10", "counted": False,
                             "verdict": "MIXED"}]}
        with tempfile.TemporaryDirectory() as _ts:
            with open(os.path.join(_ts, "PREMIUM-PERSISTENCE.json"), "w",
                      encoding="utf-8") as _f:
                json.dump(_face_s, _f, ensure_ascii=False)
            _prs = premium_read(_tk2, "2026-11-09", results_dir=_ts)
            _mds = "\n".join(premium_read_md(_prs))
            # the same face with the session marker removed: if that prints the number,
            # the marker (not the price) is what changed the page
            _bare = json.loads(json.dumps(_face_s))
            for _l in _bare["legs"]:
                _l.pop("session_state", None)
            _bare.pop("off_session_legs", None)
            with open(os.path.join(_ts, "PREMIUM-PERSISTENCE.json"), "w",
                      encoding="utf-8") as _f:
                json.dump(_bare, _f, ensure_ascii=False)
            _mdb = "\n".join(premium_read_md(premium_read(_tk2, "2026-11-09",
                                                          results_dir=_ts)))
        chk("leg65b the premium column names the session it was priced on",
            _prs["face_session"] == "2026-11-09" and "2026-11-09" in _mds
            and "base_bar" in _mds, "sess=%s" % _prs.get("face_session"))
        chk("leg65c a leg priced off another session is marked, not quoted",
            "不同场（2026-11-10 的 bar）" in _mds and "+9.90%" not in _mds
            and "不在本单这一场" in _mds and "+9.90%" in _mdb,
            "marked=%d bare_prints=%s" % (_mds.count("不同场"), "+9.90%" in _mdb))

        # ---- r1571: the sheet has to say what fills at the open, and that a bar's cash
        # belongs to the book held DURING that bar (measured 2026-11-11: book_in_force
        # k=0.9094 next to a row whose cash is 29.9%).
        _pf_date = {"decided_bar": "2026-11-11", "fills_at_bar": "2026-11-12",
                    "pending_scale": 0.9094, "names_added": ["AAA"], "names_dropped": ["BBB"],
                    "turnover": 1.2598, "cost_bp_of_nav": 12.6, "cost_cny": 1280.0}
        _md_pf = "\n".join(pending_fill_md(_pf_date, "2026-11-11", 0.2992))
        chk("leg66 the sheet names the fill date, the bar's held cash and the cost",
            "2026-11-12 开盘" in _md_pf and "现金 29.9%" in _md_pf
            and "12.60bp" in _md_pf and "CNY 1,280" in _md_pf
            and "进 1 名" in _md_pf,
            _md_pf.splitlines()[1] if len(_md_pf.splitlines()) > 1 else _md_pf)
        _pf_null = dict(_pf_date, fills_at_bar=None)
        _md_null = "\n".join(pending_fill_md(_pf_null, "2026-11-11", 0.2992))
        chk("leg67 no next bar on the panel reads as 'no date yet', never as filled",
            "还没出现" in _md_null and "成交" in _md_null
            and "2026-11-11 开盘" not in _md_null,
            _md_null.splitlines()[1] if len(_md_null.splitlines()) > 1 else _md_null)
        _md_none = "\n".join(pending_fill_md(None, "2026-11-11", 0.2992))
        chk("leg68 an absent record says nothing is pending instead of printing a blank",
            "没有待成交" in _md_none, _md_none.splitlines()[1] if len(_md_none.splitlines()) > 1 else "")
        # r1572: the promise is only half the page -- the receipt has to be printed too, and
        # an empty receipt has to say so instead of leaving the reader to assume.
        _md_receipt = "\n".join(pending_fill_md(_pf_date, "2026-11-11", 0.2992,
                                                fills=[{"bar": "2026-11-12", "turnover": 1.2598,
                                                        "cost_bp_of_nav": 12.6,
                                                        "cost_cny": 1285.0}]))
        chk("leg69 a recorded fill is printed with its date, turnover and money",
            "2026-11-12 成交" in _md_receipt and "1.2598" in _md_receipt
            and "12.60bp" in _md_receipt and "CNY 1,285" in _md_receipt,
            _md_receipt.splitlines()[-2] if len(_md_receipt.splitlines()) > 1 else _md_receipt)
        chk("leg70 an empty receipt says there has been no recorded fill, not a blank",
            "没有任何已记录的成交" in _md_none and "没有任何已记录的成交" in _md_pf)
        # r1590: the receipt's roster is the LEDGER's book. A sheet that lists a different,
        # quota-trimmed book must not read the receipt as its own fill (2026-11-12: 12 vs 5).
        _fill_roster = {"bar": "2026-11-12", "turnover": 1.2598, "cost_bp_of_nav": 12.6,
                        "cost_cny": 1273.67,
                        "roster": {"entered": ["AAA", "BBB", "CCC"], "kept": ["DDD"],
                                   "exited": ["EEE"], "n_before": 2, "n_after": 4}}
        _sheet_other = {"order": [{"symbol": "AAA"}, {"symbol": "DDD"}, {"symbol": "ZZZ"}]}
        _md_split = "\n".join(pending_fill_md(_pf_date, "2026-11-11", 0.2992,
                                              fills=[_fill_roster], sheet=_sheet_other))
        chk("leg71 a receipt for another book is named as such, with both name counts",
            "这条回执不是这张单的成交" in _md_split and "**4 名**" in _md_split
            and "**3 名**" in _md_split and "重合 2 名" in _md_split,
            [ln for ln in _md_split.splitlines() if "回执" in ln][-1:])
        _sheet_same = {"order": [{"symbol": s} for s in ("AAA", "BBB", "CCC", "DDD")]}
        _md_same = "\n".join(pending_fill_md(_pf_date, "2026-11-11", 0.2992,
                                             fills=[_fill_roster], sheet=_sheet_same))
        chk("leg72 the same book prints no divergence sentence",
            "这条回执不是这张单的成交" not in _md_same and "4 名**" not in _md_same)
        chk("leg73 the receipt never claims real money was paid (it is the ledger's own charge)",
            "钱也真的付了" not in _md_receipt and "不是券商回单" in _md_receipt)
        # r1595: two bars, two questions. The 2026-11-12 sheet printed `current` at the top
        # and `STALE` three lines down with nothing saying they were different questions.
        _feed_cur = {"status": "current", "ticket_bar": "2026-11-12",
                     "expected_bar": "2026-11-12"}
        _face_stale = {"verdict": "STALE", "n_legs": 2, "evidence_cutoff": "2026-11-12",
                       "legs": [{"leg": "sibling_entry", "bar": "2026-11-11", "lag_sessions": 1,
                                 "status": "STALE", "reason": "1 session(s) behind"},
                                {"leg": "sibling_gap", "bar": "2026-11-12", "lag_sessions": 0,
                                 "status": "FRESH", "reason": "-"}]}
        _note = "\n".join(bar_scope_note(_feed_cur, _face_stale))
        chk("leg74 a current ticket beside a stale swap section says they are two questions",
            "两个 bar 是两个问题" in _note
            and "2026-11-12" in _note and "2026-11-11" in _note, _note[:140])
        chk("leg75 both bars on today prints no note (a daily caveat stops being read)",
            bar_scope_note(_feed_cur, {"verdict": "FRESH", "legs": _face_stale["legs"]}) == [])
        chk("leg76 a ticket behind on its own bar does not dilute it with this note",
            bar_scope_note({"status": "stale_feed", "ticket_bar": "2026-11-11"},
                           _face_stale) == [])
        # r1596: the ledger keeps restatements and withdrawals in ONE list. On 2026-11-12
        # this sheet announced "3 bars were restated" where the ledger's own count is two,
        # and printed the withdrawal as a row with "-" in both value columns.
        import tempfile as _tf
        _d77 = _tf.mkdtemp(prefix="rst_")
        _p77 = os.path.join(_d77, "LEDGER.json")
        _led77 = {"bars": [{"bar": "2026-11-01"}, {"bar": "2026-11-02"}],
                  "restatements": [
                      {"ts": "2026-10-30T19:18:29+0800", "bar": "2026-10-29",
                       "nav_published": 1.014536476, "nav_settled": 1.0145314121,
                       "delta": 5.0639e-06, "reason": "panel still filling"},
                      {"ts": "2026-11-02T23:11:55+0800", "bar": "2026-11-02",
                       "type": "withdrawn", "nav_published": 1.0086329582,
                       "reason": "the panel no longer carries this bar"},
                      {"ts": "2026-11-05T20:29:33+0800", "bar": "2026-11-03",
                       "nav_published": 1.0037553579, "nav_settled": 1.0037561821,
                       "delta": 8.242e-07, "reason": "panel still filling"}]}
        with open(_p77, "w", encoding="utf-8") as _f:
            json.dump(_led77, _f)
        _r77 = _ledger_restatements(_p77)
        chk("leg77 a withdrawal is not counted as a restatement",
            _r77["bars"] == ["2026-10-29", "2026-11-03"]
            and _r77["bars_withdrawn"] == ["2026-11-02"],
            "restated=%s withdrawn=%s" % (_r77["bars"], _r77["bars_withdrawn"]))
        _md77 = "\n".join(restatement_md(_r77))
        chk("leg78 the printed count is the ledger's own restated count (one denominator)",
            "**有 2 根 bar" in _md77 and "另有 1 根被撤回" in _md77
            and len([n for n in _led77["restatements"]
                     if n.get("type") != "withdrawn"]) == len(_r77["notices"]),
            "%d restated / %d withdrawn" % (len(_r77["notices"]), len(_r77["withdrawn"])))
        _row77 = [ln for ln in _md77.splitlines() if ln.startswith("| 2026-11-02")]
        chk("leg79 a withdrawn bar never sits in the restatement table with an empty value",
            len(_row77) == 1 and "- | -" not in _row77[0] and "撤回" in _md77
            and "| 1.00863296 |" in _row77[0],
            _row77[0] if _row77 else "row absent")
        _led80 = {"bars": [{"bar": "2026-11-02"}],
                  "restatements": [{"ts": "2026-11-02T23:11:55+0800", "bar": "2026-11-02",
                                    "type": "withdrawn", "nav_published": 1.0086329582,
                                    "reason": "the panel no longer carries this bar"}]}
        with open(_p77, "w", encoding="utf-8") as _f:
            json.dump(_led80, _f)
        _md80 = "\n".join(restatement_md(_ledger_restatements(_p77)))
        chk("leg80 a ledger with only a withdrawal still says nothing was restated, and names it",
            "没有一根在定格之后被改述" in _md80 and "但其中 1 根被整根撤回" in _md80
            and "2026-11-02" in _md80, _md80.splitlines()[-1][:80])
        shutil.rmtree(_d77, ignore_errors=True)


    # legA-D (r1572): the sheet must state the gate's decision, and must never read
    # "no gate face" / "book not in the gate" as a pass. Fixtures write their own gate
    # JSON so the leg measures this reader, not today's disk.
    import tempfile
    import shutil
    _tmp = tempfile.mkdtemp(prefix="adm_")

    def _gate(path, book=None, verdict="CONDITIONAL", last="2026-11-09", decision=None,
              caliber=None, prior=None):
        doc = {"face": "etf_book_year_gate", "asof": "2026-11-10T00:50:41+0800",
               "gate_rules": {"top2_share_max": 0.70},
               "data": {"last": last},
               "prior": (prior if prior is not None else {"data_last": "2026-11-07"}),
               "books": []}
        if decision is not None:
            doc["decision"] = decision
        if caliber is not None:
            doc["caliber"] = caliber
        if book:
            doc["books"].append({
                "book": book, "verdict": verdict, "capacity_cny_1day_5pct": 25_910_932.0,
                "margin_to_line": 0.0033,
                "prior": {"verdict": "CONDITIONAL", "top2_share": 0.72},
                "verdict_changed_from_prior": True,
                "checks": {"Y1_positive_years_share": True, "Y2_median_positive": True,
                           "Y3_worst_year": True, "Y4_top2_share": False,
                           "C1_capacity": True},
                "year_metrics": {"years": 7, "positive_years": 7, "median": 5.6072,
                                 "worst": 2.3688, "top2_share": 0.7067,
                                 "top2_share_full_only": 0.7278}})
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    try:
        _p = _gate(os.path.join(_tmp, "g.json"), ADMITTED_BOOK)
        _a = admission_read("2026-11-11", path=_p)
        _md = "\n".join(admission_md(_a, "2026-11-11"))
        chk("legA the gate's verdict and failing check are copied, not re-judged",
            _a["verdict"] == "CONDITIONAL" and _a["failed"] == ["Y4_top2_share"]
            and abs(_a["top2_share"] - 0.7067) < 1e-9 and "70.67%" in _md and "72.78%" in _md,
            "verdict=%s failed=%s" % (_a["verdict"], _a["failed"]))
        chk("legB a gate panel behind the ledger says so on the sheet",
            _a["trails_ledger"] is True and "不是按今天的面板算的" in _md,
            "gate=%s ledger=%s" % (_a["data_last"], _a["last_bar"]))
        _miss = admission_read("2026-11-11", path=os.path.join(_tmp, "nope.json"))
        chk("legC a missing gate face reads 无法核验, never as a pass",
            _miss["readable"] is False
            and "不等于准入通过" in "\n".join(admission_md(_miss)),
            str(_miss.get("why")))
        _other = _gate(os.path.join(_tmp, "other.json"), "some_other_book")
        _oa = admission_read("2026-11-11", path=_other)
        chk("legD a gate that never judged this book reads 未评估, never as a pass",
            _oa["found"] is False and "未评估" in "\n".join(admission_md(_oa)),
            "found=%s" % _oa["found"])
        chk("legE a flipped verdict prints the prior reading and how far it moved",
            "本判决翻面" in _md and "-1.33pp" in _md and "距线" in _md,
            [l for l in _md.splitlines() if "翻面" in l][:1])
        _ph = {"state": "CONDITIONAL", "median_top2_share": 0.7839, "spread_pp": 8.09,
               "margin_pp": 8.39, "asof": "2026-11-10T00:53:08+08:00"}
        _ap = admission_read("2026-11-11", path=_gate(os.path.join(_tmp, "g2.json"),
                                                      ADMITTED_BOOK, verdict="ADMIT"),
                             phase=_ph)
        _pmd = "\n".join(admission_md(_ap, "2026-11-11"))
        chk("legF a single-phase ADMIT is printed beside the five-phase noise, not alone",
            "两面对不上" in _pmd and "8.09pp" in _pmd and "不得" in _pmd,
            "verdict=%s phase=%s" % (_ap["verdict"], _ph["state"]))
        # legG/H (r1570): the two adjudications are only comparable on one panel. A phase
        # face a bar behind must be NAMED as a panel gap -- otherwise the operator reads a
        # book-difference where there is only a rebuild difference.
        _ph_old = dict(_ph, data_last="2026-11-09")
        _ag = admission_read("2026-11-11",
                             path=_gate(os.path.join(_tmp, "g3.json"), ADMITTED_BOOK,
                                        verdict="CONDITIONAL", last="2026-11-11"),
                             phase=_ph_old)
        _gmd = "\n".join(admission_md(_ag, "2026-11-11"))
        chk("legG a phase face one bar behind the gate reads as a panel gap, not a clash",
            "两行不在一块面板上" in _gmd and "2026-11-09" in _gmd and "2026-11-11" in _gmd,
            "phase=%r gate=%r" % (_ph_old.get("data_last"), _ag.get("data_last")))
        _ph_same = dict(_ph, data_last="2026-11-11")
        _asame = admission_read("2026-11-11",
                                path=_gate(os.path.join(_tmp, "g4.json"), ADMITTED_BOOK,
                                           verdict="ADMIT", last="2026-11-11"),
                                phase=_ph_same)
        _smd = "\n".join(admission_md(_asame, "2026-11-11"))
        chk("legH the same panel prints each face's own bar and no panel-gap warning",
            "两行不在一块面板上" not in _smd and "算到 2026-11-11" in _smd,
            [l for l in _smd.splitlines() if "算到" in l][:1])
        # legI-L (r1296 bm-a): O-20261114-2325 §二 froze the admission caliber on three
        # rulers and demoted Y4 to a diagnostic. Both verdicts live in ONE file, so a reader
        # that keeps opening the legacy block holds the book at the demoted ruler's mercy --
        # the card said "CONDITIONAL because Y4" while `decision` already said ADMIT.
        _dec = {"verdict": "ADMIT", "book": ADMITTED_BOOK,
                "veto_rulers": ["S1_oos_sharpe", "A1_cagr_after_cost",
                                "K1_capacity_1pct_adv"],
                "diagnostics_have_no_veto": ["Y1_positive_years_share",
                                             "Y2_median_positive", "Y3_worst_year",
                                             "Y4_top2_share"],
                "checks": {"S1_oos_sharpe": True, "A1_cagr_after_cost": True,
                           "K1_capacity_1pct_adv": True},
                "failed_checks": [],
                "reads": {"oos_sharpe": 1.8105, "oos_sharpe_min": 0.7,
                          "oos_start": "2024-01-01",
                          "cagr_after_cost_pct": 11.45, "cagr_min_pct": 6.0,
                          "capacity_veto_lens": "1M", "impact_max_pct_of_adv": 1.0,
                          "capacity_by_capital": {
                              "1M": {"impact_pct_of_adv": 0.319, "within_1pct": True},
                              "10M": {"impact_pct_of_adv": 3.1895,
                                      "within_1pct": False}}}}
        _pd = _gate(os.path.join(_tmp, "g5.json"), ADMITTED_BOOK, decision=_dec)
        _adrc = admission_read("2026-11-11", path=_pd)
        _dmd = "\n".join(admission_md(_adrc, "2026-11-11"))
        chk("legI the three veto rulers are printed side by side and carry the verdict",
            _adrc["caliber"] == "decision_block"
            and "ADMIT" in _dmd and "S1 样本外" in _dmd and "1.8105" in _dmd
            and "11.45%" in _dmd and "0.3190% ADV" in _dmd,
            "caliber=%s verdict=%s" % (_adrc["caliber"], _adrc.get("decision_verdict")))
        chk("legJ the demoted Y4 ruler is printed as a diagnostic, not as a veto",
            "诊断" in _dmd and "旧年度尺" in _dmd and "无否决权" in _dmd
            and "未过项：Y4" not in _dmd,
            [l for l in _dmd.splitlines() if "旧年度尺" in l][:1])
        chk("legK the 10M lens is disclosed and does not flip the verdict",
            "3.19% ADV" in _dmd and "只披露" in _dmd
            and _adrc["decision_verdict"] == "ADMIT",
            [l for l in _dmd.splitlines() if "只披露" in l][:1])
        _other_dec = dict(_dec, book="some_other_book")
        _po = _gate(os.path.join(_tmp, "g6.json"), ADMITTED_BOOK, decision=_other_dec)
        _aod = admission_read("2026-11-11", path=_po)
        chk("legL another book's decision block is never borrowed as this book's admission",
            _aod["caliber"] == "legacy_yearly"
            and "旧年度尺" in "\n".join(admission_md(_aod, "2026-11-11")),
            "caliber=%s" % _aod["caliber"])
        _pg = _gate(os.path.join(_tmp, "g7.json"), ADMITTED_BOOK)      # no decision block
        _ag7 = admission_read("2026-11-11", path=_pg)
        chk("legM a face without the three reads says which ruler is speaking",
            _ag7["caliber"] == "legacy_yearly"
            and "三读数闸（S1/A1/K1）在这张面上缺席" in "\n".join(admission_md(_ag7, "2026-11-11")),
            "caliber=%s" % _ag7["caliber"])
        # legN-O (r1799): the demoted Y4 ruler is itself read on two execution calibers
        # (r1798's `caliber` block). One reading alone cannot say whether the diagnostic
        # was a false alarm, so both are printed -- and a face without the block must say
        # "not verified" instead of printing the one number as if it were both.
        _cal = {"verdict": "CALIBER_KEEPS_Y4", "line_top2_share_max_pct": 70.0,
                "entry_lag0": {"top2_share_pct": 70.84, "passes": False, "cagr_pct": 11.45},
                "entry_lag1": {"top2_share_pct": 73.94, "passes": False, "cagr_pct": 10.42},
                "top2_gap_pp": 3.1}
        _pc = _gate(os.path.join(_tmp, "g8.json"), ADMITTED_BOOK, decision=_dec,
                    caliber=_cal)
        _ac = admission_read("2026-11-11", path=_pc)
        _cmd = "\n".join(admission_md(_ac, "2026-11-11"))
        chk("legN both execution calibers of the concentration line reach the card",
            _ac.get("concentration_caliber") is not None
            and "70.84%" in _cmd and "73.94%" in _cmd and "3.10pp" in _cmd
            and "都**不过线" in _cmd
            and "10.42%/年" in _cmd,
            "cc=%r" % (_ac.get("concentration_caliber"),))
        _pnc = _gate(os.path.join(_tmp, "g9.json"), ADMITTED_BOOK, decision=_dec)
        _anc = admission_read("2026-11-11", path=_pnc)
        _nm = "\n".join(admission_md(_anc, "2026-11-11"))
        chk("legO a face without the caliber block says so instead of reading one bar twice",
            _anc.get("concentration_caliber") is None
            and "没有双口径读数" in _nm
            and "73.94%" not in _nm,
            [l for l in _nm.splitlines() if "双口径" in l][:1])
        # legP-R (r1801): the "previous reading" is the one number on the card whose date
        # belongs to somebody else's run. Two legs hold the two halves that went wrong:
        # the identity must be carried and printed, and the digest must be computed over the
        # RUN (asof + panel bar), never over the value it produced -- a digest over the value
        # would make every move explain itself and the daily-diff face would go quiet forever.
        _pp = _gate(os.path.join(_tmp, "g10.json"), ADMITTED_BOOK, decision=_dec,
                    prior={"asof": "2026-11-06T16:50:53+0800", "data_last": "2026-11-06"})
        _ap2 = admission_read("2026-11-11", path=_pp)
        _p2md = "\n".join(admission_md(_ap2, "2026-11-11"))
        chk("legP the prior reading carries the run that produced it, and the card says so",
            (_ap2.get("prior_identity") or {}).get("asof") == "2026-11-06T16:50:53+0800"
            and (_ap2.get("prior_identity") or {}).get("data_last") == "2026-11-06"
            and "2026-11-06T16:50:53+0800 那次跑" in _p2md and "转抄" in _p2md,
            [l for l in _p2md.splitlines() if "上一次读数" in l][:1])
        _same_run = _gate(os.path.join(_tmp, "g11.json"), ADMITTED_BOOK, decision=_dec,
                          verdict="ADMIT",
                          prior={"asof": "2026-11-06T16:50:53+0800",
                                 "data_last": "2026-11-06"})
        _asr = admission_read("2026-11-11", path=_same_run)
        _other_run = _gate(os.path.join(_tmp, "g12.json"), ADMITTED_BOOK, decision=_dec,
                           prior={"asof": "2026-11-09T09:00:00+0800",
                                  "data_last": "2026-11-06"})
        _aor = admission_read("2026-11-11", path=_other_run)
        chk("legQ the identity digest follows the run, not the value it produced",
            (_ap2["prior_identity"]["digest"] == _asr["prior_identity"]["digest"])
            and (_aor["prior_identity"]["digest"] != _ap2["prior_identity"]["digest"]),
            "same-run=%s other-run=%s" % (_ap2["prior_identity"]["digest"],
                                          _aor["prior_identity"]["digest"]))
        _noasof = _gate(os.path.join(_tmp, "g13.json"), ADMITTED_BOOK, decision=_dec,
                        prior={"data_last": "2026-11-07"})
        _ana = admission_read("2026-11-11", path=_noasof)
        _namd = "\n".join(admission_md(_ana, "2026-11-11"))
        _nline = [l for l in _namd.splitlines() if "上一次读数" in l]
        chk("legR a prior reading with no run stamp says it has none instead of inventing one",
            (_ana.get("prior_identity") or {}).get("asof") is None
            and bool(_nline) and "没记下是哪次跑" in _nline[0]
            and "2026-11-10T00:50" not in _nline[0],
            _nline[:1])
        # legS-U (r1318): the capacity ruler refuses a TICKET, not the book, and it refuses
        # it at one width. Three states must not collapse into one sentence: a width that
        # fits (the operator gets a number to place), every measured width failing (no
        # amount of widening saves this bar), and no table at all (a gap, not a refusal).
        _k1dec = {"verdict": "DENY", "book": ADMITTED_BOOK,
                  "veto_rulers": ["S1_oos_sharpe", "A1_cagr_after_cost",
                                  "K1_capacity_1pct_adv"],
                  "diagnostics_have_no_veto": ["Y1_positive_years_share"],
                  "checks": {"S1_oos_sharpe": True, "A1_cagr_after_cost": True,
                             "K1_capacity_1pct_adv": False},
                  "failed_checks": ["K1_capacity_1pct_adv"],
                  "reads": {"capacity_veto_lens": "1M", "impact_max_pct_of_adv": 0.01,
                            "capacity_by_capital": {
                                "1M": {"capital_cny": 1000000, "per_name_cny": 200000,
                                       "impact_pct_of_adv": 1.0087}}}}
        _live_row = {"n": 5, "per_name_cny": 200000.0, "impact_pct_of_adv": 1.0087,
                     "adv_weakest_sym": "159549", "adv_weakest_cny": 19828417.0}
        _wf_ok = {"summary": {"verdict": "MIN_WIDTH_THAT_FITS", "capital_cny": 1000000.0,
                              "line_pct": 1.0, "bar": "2026-11-17", "live_width": _live_row,
                              "min_width_row": {"n": 6, "per_name_cny": 166667.0,
                                                "impact_pct_of_adv": 0.8405,
                                                "capital_at_line_cny": 1189705.0,
                                                "adv_weakest_sym": "159549",
                                                "adv_weakest_cny": 19828417.0},
                              "extra_names": 1, "per_name_drop_cny": 33333.0},
                 "caveats": []}
        _wf_p = os.path.join(_tmp, "wf_ok.json")
        with open(_wf_p, "w", encoding="utf-8") as fh:
            json.dump(_wf_ok, fh)
        _kp = _gate(os.path.join(_tmp, "g_k1.json"), ADMITTED_BOOK, verdict="DENY",
                    decision=_k1dec)
        _ak = admission_read("2026-11-11", path=_kp)
        _ak["width_fit_path"] = _wf_p
        _kmd = "\n".join(admission_md(_ak, "2026-11-11"))
        chk("legS K1 不过时页面说加宽几名能过、能下多少，而不是只印不过",
            "加宽到 **6 名**" in _kmd and "1,189,705" in _kmd and "0.8405%" in _kmd
            and width_escape(_ak, _wf_p).get("status") == "ok",
            [l for l in _kmd.splitlines() if "加宽到" in l][:1])
        _wf_bad = {"summary": {"verdict": "NO_WIDTH_FITS", "capital_cny": 1000000.0,
                               "line_pct": 1.0, "bar": "2026-11-17",
                               "live_width": _live_row,
                               "min_width_row": {"n": 20, "per_name_cny": 50000.0,
                                                 "impact_pct_of_adv": 1.42,
                                                 "capital_at_line_cny": 700000.0}},
                   "caveats": []}
        _wf_bad_p = os.path.join(_tmp, "wf_bad.json")
        with open(_wf_bad_p, "w", encoding="utf-8") as fh:
            json.dump(_wf_bad, fh)
        _akb = dict(_ak, width_fit_path=_wf_bad_p)
        _kbmd = "\n".join(admission_md(_akb, "2026-11-11"))
        chk("legT a bar where even the widest book misses the line says widening cannot save it",
            "不是加宽能救的" in _kbmd and width_escape(_akb, _wf_bad_p).get("status")
            == "no_width_fits",
            [l for l in _kbmd.splitlines() if "加宽能救" in l][:1])
        _akn = dict(_ak, width_fit_path=os.path.join(_tmp, "wf_absent.json"))
        _knmd = "\n".join(admission_md(_akn, "2026-11-11"))
        chk("legU a missing width table reads as a gap, never as 'nothing fits'",
            "宽度表读不到" in _knmd and "不得读成" in _knmd
            and width_escape(_akn, os.path.join(_tmp, "wf_absent.json")).get("status")
            == "unavailable",
            [l for l in _knmd.splitlines() if "宽度表读不到" in l][:1])
        chk("legV no K1 failure means no width instruction is printed at all",
            width_escape(_a).get("status") == "not_needed"
            and "加宽到" not in _md,
            width_escape(_a).get("status"))
        # legW-X (r1318): the ticket's own ranking and the width table's ranking are two
        # books on the same bar. The page must say which one it is quoting and must not
        # print "widen it" when nothing needs widening.
        _wc_own = {"asof": "2026-11-17", "decision_bar": "2026-11-11", "line_pct": 1.0,
                   "widths": [{"n": 5}, {"n": 6}],
                   "live_width": {"n": 5, "impact_pct_of_adv": 0.7932,
                                  "per_name_cny": 200000.0},
                   "min_width_row": {"n": 5, "impact_pct_of_adv": 0.7932,
                                     "capital_at_line_cny": 1260724.0}}
        _wcm = "\n".join(width_capacity_md(_wc_own))
        chk("legW a ticket whose own book already fits says so instead of asking for more names",
            "本票自己的宽度就过线" in _wcm and "1,260,724" in _wcm
            and "不是这本书的属性" in _wcm,
            _wcm.splitlines()[:1])
        _wc_wide = {"asof": "2026-11-17", "decision_bar": "2026-11-11", "line_pct": 1.0,
                    "widths": [{"n": 5}, {"n": 6}],
                    "live_width": {"n": 5, "impact_pct_of_adv": 1.0087},
                    "min_width_row": {"n": 6, "impact_pct_of_adv": 0.8405,
                                      "capital_at_line_cny": 1189705.0}}
        _wcm2 = "\n".join(width_capacity_md(_wc_wide))
        chk("legX a ticket that genuinely needs one more name says how much that width carries",
            "加宽" in _wcm2 and "6 名" in _wcm2 and "1,189,705" in _wcm2
            and "WIDTH-ESCAPE-2026-11-17.md" in _wcm2,
            _wcm2.splitlines()[:1])
        # legY-Z (r1323): the capacity half used to stand alone. A sheet that asks the desk to
        # buy a sixth name must price that name, and a missing cost face must never read as
        # "widening is free".
        _cf = os.path.join(_tmp, "wr_ok.json")
        with open(_cf, "w", encoding="utf-8") as _fhc:
            json.dump({"generated": "2026-11-18T10:21:29", "evidence_cutoff": "2026-11-17",
                       "widen": {"from_n": 5, "to_n": 6, "cagr_from": 0.155, "cagr_to": 0.17,
                                 "cagr_cost_pp": -1.5},
                       "shrink": {"cagr_cost_pp": 0.133, "must_shrink": True},
                       "decision": {"gap_pp": 1.633, "verdict": "WIDEN_IS_CHEAPER"}}, _fhc)
        _wcm3 = "\n".join(width_capacity_md(_wc_wide, cost=width_return_cost(_cf)))
        chk("legY the ticket prices the sixth name beside the capacity that name buys",
            "-1.5000" in _wcm3 and "0.1330" in _wcm3 and "2026-11-18T10:21:29" in _wcm3
            and "15.5000%" in _wcm3 and "17.0000%" in _wcm3 and "不得相加" in _wcm3,
            _wcm3.splitlines()[-1:])
        _wcm4 = "\n".join(width_capacity_md(
            _wc_wide, cost=width_return_cost(os.path.join(_tmp, "wr_absent.json"))))
        chk("legZ a missing cost face reads as a gap, never as 'widening is free'",
            "读不到" in _wcm4 and "不要钱" in _wcm4 and "-1.5000" not in _wcm4,
            _wcm4.splitlines()[-1:])
        _wc10 = dict(_wc_wide, min_width_row={"n": 10, "impact_pct_of_adv": 0.50,
                                              "capital_at_line_cny": 2000000.0})
        _wcm5 = "\n".join(width_capacity_md(_wc10, cost=width_return_cost(_cf)))
        chk("legAA a cost measured on another pair of widths is a direction, not this ticket's price",
            "口径差" in _wcm5 and "10" in _wcm5, _wcm5.splitlines()[-1:])
        _wc_fit = dict(_wc_own, min_width_row={"n": 5, "impact_pct_of_adv": 0.7932,
                                               "capital_at_line_cny": 1260724.0})
        _wcm6 = "\n".join(width_capacity_md(_wc_fit, cost=width_return_cost(_cf)))
        chk("legAB a ticket that needs no widening says the price above is not its move",
            "不需要" in _wcm6 and "不是本票今天的动作" in _wcm6 and "-1.5000" in _wcm6,
            _wcm6.splitlines()[-1:])
        # legAD (r1790): when the admission block above already printed the widening cost,
        # the ticket's own block must not print it a second time -- one measurement on one
        # page twice reads as two independent pieces of evidence (r1639's class).
        _wcm7 = "\n".join(width_capacity_md(_wc_fit, cost=width_return_cost(_cf),
                                           cost_already_shown=True))
        chk("legAD a cost already printed above is not printed twice on the same page",
            "-1.5000" not in _wcm7 and "不重印" in _wcm7 and "不需要" in _wcm7,
            _wcm7.splitlines()[-1:])
        _wcm8 = "\n".join(width_capacity_md(_wc_wide, cost=width_return_cost(_cf),
                                           cost_already_shown=True))
        chk("legAE a ticket that DOES need widening still names the width, and the cost is not reprinted",
            "-1.5000" not in _wcm8 and "不重印" in _wcm8 and "6 名" in _wcm8,
            _wcm8.splitlines()[:1])
        # legAC (r1325): a capacity number labelled decision_bar has to read turnover up to
        # that bar. The fixture keeps 20 unchanged bars, then multiplies every later bar by
        # 10 -- a reader that uses the panel tail reports a capacity ten times larger.
        _days = pd.date_range("2026-10-01", periods=40, freq="D")
        _amt_fx = pd.DataFrame({"A": 1.0e7, "B": 2.0e7, "C": 5.0e6}, index=_days)
        _dec = _days[19]
        _amt_fx.loc[_days[_days > _dec], :] = _amt_fx.loc[_days[_days > _dec], :] * 10.0
        _rank_fx = pd.Series({"A": 3.0, "B": 2.0, "C": 1.0})
        _causal = width_capacity(_rank_fx, _amt_fx.loc[:_dec], 2, 1.0e6)
        _whole = width_capacity(_rank_fx, _amt_fx, 2, 1.0e6)
        chk("legAC a capacity labelled decision_bar reads turnover up to that bar, not the panel tail",
            _causal["adv_weakest_cny"] == 1.0e7 and _whole["adv_weakest_cny"] == 1.0e8
            and _causal["capital_at_line_cny"] != _whole["capital_at_line_cny"],
            [_causal["adv_weakest_cny"], _whole["adv_weakest_cny"]])
        # legAF-AH (r1868): the admission section now prints the five phases on the three
        # veto rulers. Three shapes matter and each one has a wrong answer that looks
        # readable: reporting a refusal as a pass, reporting a missing face as a pass, and
        # comparing a phase panel with a gate panel that are on different bars.
        _pa = {"state": "REFUSED_AT_SOME_PHASE", "phases": 5, "admit_phases": 4,
               "deny_phases": 1, "insufficient_phases": 0, "weakest_phase": "2020-01-22",
               "oos_sharpe_min": 0.693, "oos_sharpe_max": 1.7928, "oos_sharpe_spread": 1.0998,
               "cagr_min_pct": 7.01, "cagr_max_pct": 11.38, "cagr_spread_pp": 4.37,
               "spread_S1_state": "UNADJUDICABLE_PHASE", "spread_S1": 1.0998,
               "spread_S1_margin": 0.5339, "spread_A1_state": "UNADJUDICABLE_PHASE",
               "spread_A1": 4.37, "spread_A1_margin": 2.39, "sharpe_line": 0.7,
               "cagr_line": 6.0, "evidence_cutoff": "2026-11-19",
               "asof": "2026-11-20T06:00:00+08:00",
               "path": "results/etf_book_phase_admission.json"}
        _adm = {"data_last": "2026-11-19"}
        _md = "\n".join(_phase_admission_md(_pa, _adm, True))
        chk("legAF a refusal on one start is printed as a refusal and the spread test is named",
            "1 个被拒" in _md and "2020-01-22" in _md and "换起点就换答案" in _md,
            _md[:200])
        _md_missing = "\n".join(_phase_admission_md(None, _adm, True))
        chk("legAG a missing phase face is not printed as 'all starts passed'",
            "这一轮没有读数" in _md_missing and "个起点全过" not in _md_missing,
            _md_missing[:160])
        _pa_old = dict(_pa)
        _pa_old["evidence_cutoff"] = "2026-11-13"
        _md_old = "\n".join(_phase_admission_md(_pa_old, _adm, True))
        chk("legAH a phase face on an older bar says so instead of comparing verdicts",
            "两行不在一块面板上" in _md_old, _md_old[:200])
        # legAI-AK (r1869): the block-exhaustive face prints TWO refusals per ruler, and a
        # refusal that sits outside the grid's own one-bar step may not be flattened into
        # "every refusal is a coin toss". Each of those has a wrong answer that reads fine.
        _g = {"state": "REFUSED_AT_SOME_PHASE", "starts": 25, "admit": 22, "deny": 3,
              "insufficient": 0, "evidence_cutoff": "2026-11-19",
              "asof": "2026-11-20T07:20:00+08:00",
              "S1": {"line": 0.7, "min": 0.6002, "median": 1.612, "max": 1.9903,
                     "spread": 1.3901, "neighbour_jump_median": 0.2006, "refusals": 2,
                     "closest": {"start": "2020-01-22", "distance": 0.007, "inside": True},
                     "worst": {"start": "2020-01-17", "distance": 0.0998, "inside": True},
                     "any_outside_noise": False},
              "A1": {"line": 6.0, "min": 4.22, "median": 11.09, "max": 13.37,
                     "spread": 9.15, "neighbour_jump_median": 1.035, "refusals": 2,
                     "closest": {"start": "2020-01-17", "distance": 0.07, "inside": True},
                     "worst": {"start": "2020-01-20", "distance": 1.78, "inside": False},
                     "any_outside_noise": True},
              "cross_face_disagreements": 0,
              "path": "results/etf_book_start_grid.json",
              "producer": "scripts/etf_book_start_grid.py"}
        _md_grid = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, cap=None))
        chk("legAI the block-exhaustive reading names both the closest and the worst refusal",
            "整块穷举" in _md_grid and "2020-01-22" in _md_grid and "2020-01-17" in _md_grid
            and "2020-01-20" in _md_grid, _md_grid[-400:])
        chk("legAJ a refusal outside the grid's own step is not printed as a coin flip",
            "不是抽签" in _md_grid, _md_grid[-400:])
        _md_grid_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=None, cap=None))
        chk("legAK a missing grid face is not printed as 'every start passed'",
            "整块穷举这一轮没有读数" in _md_grid_missing, _md_grid_missing[-200:])
        # legAL-AN (r1870): the year axis prints the two steps that are being compared, the
        # money by era, and its own two limits. Each has a wrong answer that reads fine: a
        # missing bar step must not be printed as "a year is worth 1 bar", and a book whose
        # money is concentrated must not be printed as if every era paid equally.
        _e = {"state": "ADMIT_AT_EVERY_PHASE", "anchors": 11, "admit": 11, "deny": 0,
              "insufficient": 0, "first": "2015-01-01", "last": "2025-01-01",
              "sharpe_min": 0.795, "sharpe_max": 1.7928,
              "S1": {"one_year_step_median": 0.1965, "one_bar_step_median": 0.2006,
                     "years_per_bar_step": 0.98, "readable": True},
              "A1": {"one_year_step_median": 1.39, "one_bar_step_median": 1.035,
                     "years_per_bar_step": 1.34, "readable": True},
              "eras": [{"era": "2015-2017", "share_of_sum": 0.135, "worst_year_pct": -1.73},
                       {"era": "2018-2020", "share_of_sum": 0.209, "worst_year_pct": -8.96},
                       {"era": "2021-2023", "share_of_sum": 0.2323, "worst_year_pct": 2.4},
                       {"era": "2024-2026", "share_of_sum": 0.4237, "worst_year_pct": 1.81}],
              "money_base": "2015-01-01", "money_sum_pct": 118.4,
              "evidence_cutoff": "2026-11-19", "asof": "2026-11-20T08:00:00+08:00",
              "cross_face_disagreements": 0,
              "path": "results/etf_book_era_grid.json",
              "producer": "scripts/etf_book_era_grid.py"}
        _md_era = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e, cap=None))
        chk("legAL the year axis prints both steps it compares and the money by era",
            "年代轴" in _md_era and "0.98 根 bar" in _md_era and "2024-2026 42.4%" in _md_era,
            _md_era[-500:])
        chk("legAM the losing years are named instead of 'every era passed'",
            "-8.96pp" in _md_era and "亏损年" in _md_era, _md_era[-500:])
        _e_nobar = dict(_e)
        _e_nobar["S1"] = {"one_year_step_median": 0.1965, "one_bar_step_median": None,
                          "years_per_bar_step": None, "readable": False}
        _md_era_nobar = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e_nobar,
                                                      cap=None))
        chk("legAN a missing bar step is printed as 'cannot compare', never as ratio 1",
            "没有一跳步长可比" in _md_era_nobar
            and "1.00 根 bar" not in _md_era_nobar.split("年代轴")[-1],
            _md_era_nobar[-500:])
        _md_era_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=None,
                                                        cap=None))
        chk("legAO a missing era face is not printed as 'any year would do'",
            "年代轴这一轮没有读数" in _md_era_missing and "换个年代开场也一样" not in
            _md_era_missing.split("年代轴")[0], _md_era_missing[-300:])

        # legAP-AR (r1871): the capacity line is priced per year. Three states have to be
        # distinguishable on the page -- a real reading, a missing face, and a face that no
        # longer reproduces the gate (which must not be read as a verdict about the book).
        _c = {"verdict": "LINE_CROSSED_INSIDE_THE_WINDOW", "lens": "1M", "lens_cny": 1000000.0,
              "line_pct": 1.0, "n_years_measured": 11, "n_admit": 10,
              "first_admit_year": 2016, "last_refuse_year": 2015,
              "capacity_multiple": 1.66, "capacity_multiple_years": [2015, 2026],
              "reproduces_published": True,
              "earliest": {"year": 2015, "reading_pct": 1.6599, "capacity_cny": 602440.0},
              "latest": {"bar": "2026-11-19", "reading_pct": 0.997, "capacity_cny": 1003004.0,
                         "admits": True, "binding": "159549"},
              "evidence_cutoff": "2026-11-19", "asof": "2026-11-20T08:28:03",
              "path": "results/etf_book_era_capacity.json",
              "producer": "scripts/etf_book_era_capacity.py"}
        _md_cap = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e, cap=_c,
                                               entry=None))
        chk("legAP the capacity line names the year it started fitting and today's margin",
            "容量按年代" in _md_cap and "2016 年" in _md_cap and "1.003 倍" in _md_cap
            and "602,440" in _md_cap, _md_cap[-700:])
        _md_cap_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                        cap=None, size=None, entry=None))
        chk("legAQ a missing capacity face is not printed as a verdict",
            "容量按年代这一轮没有读数" in _md_cap_missing
            and "判词 `" not in _md_cap_missing.split("容量按年代")[-1]
            and "2016 年" not in _md_cap_missing.split("容量按年代")[-1],
            _md_cap_missing[-300:])
        _c_bad = dict(_c, reproduces_published=False)
        _md_cap_bad = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                    cap=_c_bad, entry=None))
        chk("legAR a face that no longer reproduces the gate says so instead of a verdict",
            "复现对不上" in _md_cap_bad, _md_cap_bad[-400:])

        # legAS-AU (r1878/r1879): the size ladder -- what the same book costs at 1M/3M/10M/30M.
        # Three states must stay apart: a reading (rungs printed, in CNY), a missing face (one
        # sentence, no verdict word), and the source stamp (a section fed by another script has
        # to say which trip wrote it, r1781).
        _sz = {"shape": "MONOTONE_STEEPER", "first_pp": -0.04, "last_pp": -10.53,
               "span_pp": -10.49, "multiples": [1, 3, 10, 30],
               "rows": [{"lens_cny": 1000000.0, "cagr": 0.1134, "sharpe": 1.137,
                         "maxdd": -0.1056, "mean_f": 0.9695, "share_below_1": 0.1667,
                         "cagr_cost_pp": -0.04,
                         "verdict": "CAPACITY_BINDS_AT_NEGLIGIBLE_COST"},
                        {"lens_cny": 3000000.0, "cagr": 0.0721, "sharpe": 1.282,
                         "maxdd": -0.0505, "mean_f": 0.5269, "share_below_1": 0.8571,
                         "cagr_cost_pp": -4.17, "verdict": "CAPACITY_BINDS_AND_COSTS"}],
               "frozen": "rungs fixed before the read", "evidence_cutoff": "2026-11-19",
               "asof": "2026-11-20T12:43:32",
               "generated": "2026-11-20T12:43:32+08:00",
               "path": "results/etf_book_capacity_shortfall.json",
               "producer": "scripts/etf_book_capacity_shortfall.py"}
        _md_sz = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e, cap=_c,
                                              size=_sz, entry=None))
        chk("legAS the ladder prints every rung with its own cost and the shape verdict",
            "装得下的价格" in _md_sz and "100万" in _md_sz and "300万" in _md_sz
            and "-0.04" in _md_sz and "-4.17" in _md_sz
            and "MONOTONE_STEEPER" in _md_sz, _md_sz[-700:])
        chk("legASb the ladder says why a bigger lens shows a smaller drawdown",
            "大部分钱根本没进场" in _md_sz, _md_sz[-500:])
        chk("legAT the section stamps the trip that wrote the ladder, not just its numbers",
            "2026-11-20T12:43:32" in _md_sz
            and "results/etf_book_capacity_shortfall.json" in _md_sz, _md_sz[-400:])
        _md_sz_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                       cap=_c, size=None, entry=None))
        chk("legAU a missing ladder is one sentence, never a verdict about money",
            "规模阶梯这一轮没有读数" in _md_sz_missing
            and "判词 `" not in _md_sz_missing.split("规模阶梯")[-1]
            and "100万" not in _md_sz_missing.split("规模阶梯")[-1], _md_sz_missing[-300:])

        # legAV-AW (r1892): the price of waiting for a sharper ruler. r1891 priced the 5pp
        # target; until now that verdict lived only in a JSON on the research side, so the
        # reader could still believe a better ruler was worth waiting for.
        _wt = {"verdict": "WAITING_COSTS_MORE_THAN_IT_INSURES", "target_pp": 5.0,
               "wait_years": 13.551, "forgo_cny": 1754579.8, "avoided_cny": 954.2,
               "ratio": 1838.8451, "p_star": 10.1136, "p_star_above_one": True,
               "mde80_now_pp": 8.7389,
               "sentence": "把选股腿的尺子从 8.74pp 压到 5.0pp，要再攒 3,415 根 bar。",
               "evidence_cutoff": "2026-11-13",
               "generated": "2026-11-21T02:02:36+0800",
               "path": "results/etf_book_target_price.json",
               "producer": "scripts/etf_book_target_price.py"}
        _md_wt = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e, cap=_c,
                                               size=None, entry=None, wait=_wt))
        chk("legAV the sheet says the judgement should not wait for a sharper ruler",
            "判决不该等更准的尺子" in _md_wt and "13.55" in _md_wt
            and "1,754,580" in _md_wt and "954" in _md_wt and "1839" in _md_wt,
            _md_wt[-800:])
        chk("legAVb the wait is rejected by the probability it would need, not by taste",
            "10.11" in _md_wt and "任何概率下都不划算" in _md_wt, _md_wt[-500:])
        chk("legAVc the section stamps the trip that priced the wait",
            "2026-11-21T02:02:36" in _md_wt
            and "results/etf_book_target_price.json" in _md_wt, _md_wt[-400:])
        _md_wt_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                       cap=_c, size=None, entry=None,
                                                       wait=None))
        chk("legAW a missing price-of-waiting face is one sentence, never a verdict",
            "精度这一轮没有读数" in _md_wt_missing
            and "1,754,580" not in _md_wt_missing
            and "任何概率下都不划算" not in _md_wt_missing, _md_wt_missing[-300:])
        _wt_cheap = dict(_wt, verdict="WAITING_IS_CHEAPER", p_star=0.3, ratio=0.4)
        _md_wt_cheap = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                     cap=_c, size=None, entry=None,
                                                     wait=_wt_cheap))
        chk("legAWb the opposite verdict prints the opposite sentence",
            "等下去比现在判便宜" in _md_wt_cheap
            and "判决不该等更准的尺子" not in _md_wt_cheap, _md_wt_cheap[-400:])

        # legAXc-AXe (r1912): the other half of the same question -- what the alternative
        # to waiting costs. Without this the reader gets a rejected wait and no price for
        # the decision it recommends.
        _dp = {"verdict": "WAITING_IS_THE_EXPENSIVE_INSURANCE",
               "select_ann_pp": 7.6858, "select_se_pp": 3.1199,
               "lower95_pp": 2.5539, "lower95_positive": True,
               "zero_edge_yearly_loss_cny": 13920.0, "tail_yearly_loss_cny": 65239.2,
               "wait_yearly_cny": 136711.7, "wait_total_cny": 1860099.6,
               "wait_years": 13.606, "ratio_wait_over_worst": 9.8212,
               "ratio_wait_over_tail": 2.0955,
               "sentence": "现在就下单，最硬的年损失是 13,920 元；等的年费是 136,712 元。",
               "evidence_cutoff": "2026-11-20",
               "generated": "2026-11-21T13:05:00+08:00",
               "path": "results/etf_book_deploy_price.json",
               "producer": "scripts/etf_book_deploy_price.py"}
        _md_dp = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e, cap=_c,
                                               size=None, entry=None, wait=None, deploy=_dp))
        chk("legAXc the sheet prices the alternative to waiting, at its own worst case",
            "13,920" in _md_dp and "136,712" in _md_dp and "9.8" in _md_dp,
            _md_dp[-700:])
        chk("legAXd the block prints the ruler's own width, not just the realised loss",
            "65,239" in _md_dp and "2.1" in _md_dp and "+2.55pp" in _md_dp, _md_dp[-600:])
        _md_dp_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                       cap=_c, size=None, entry=None,
                                                       wait=None, deploy=None))
        chk("legAXe a missing deploy price is one sentence, never a number",
            "现在部署的价格这一轮没有读数" in _md_dp_missing
            and "13,920" not in _md_dp_missing, _md_dp_missing[-300:])

        # legBC-BE (r1913): the same two fees at THIS sheet's size. r1912 put them on the
        # admission block, where they are priced per 1,000,000; the sizing block is where a
        # reader learns the capital this ticket moves, and nothing there said what 9.8x is
        # at 43.5%. The divisor must come from the face (rule.lens_cny), not be re-typed.
        _dp_lens = dict(_dp, lens_cny=1000000.0)
        _pb_scale = dict(_pb_in, ordered_book_cny=435003.0)
        _md_scale = "\n".join(permission_md(_pb_scale, deploy=_dp_lens, cash=None))
        chk("legBC the sizing block converts the lens fee to this sheet's own risk leg",
            "这笔等待费换算到本单" in _md_scale and "435,003" in _md_scale
            and "43.50%" in _md_scale and "6,055" in _md_scale and "59,470" in _md_scale,
            _md_scale[-700:])
        chk("legBCb the ratio does not shrink with the book, only the absolute numbers",
            "倍率不变" in _md_scale and "9.8" in _md_scale
            and "不相加" in _md_scale, _md_scale[-500:])
        _md_scale_nolens = "\n".join(permission_md(_pb_scale,
                                                   deploy=dict(_dp, lens_cny=None), cash=None))
        _md_scale_nobook = "\n".join(permission_md(dict(_pb_in, ordered_book_cny=None),
                                                   deploy=_dp_lens, cash=None))
        _md_scale_missing = "\n".join(permission_md(_pb_scale, deploy=None, cash=None))
        chk("legBD a missing divisor, a missing book or a missing face is a sentence, "
            "never a scaled number",
            "镜头大小读不出" in _md_scale_nolens and "6,055" not in _md_scale_nolens
            and "风险腿读不出" in _md_scale_nobook and "59,470" not in _md_scale_nobook
            and "没有读数" in _md_scale_missing and "6,055" not in _md_scale_missing,
            _md_scale_nolens[-300:] + " || " + _md_scale_nobook[-300:])
        chk("legBE the converted block stamps the trip that priced the ruler",
            "2026-11-21T13:05:00" in _md_scale
            and "results/etf_book_deploy_price.json" in _md_scale, _md_scale[-400:])

        # legBF-BH (r1914): the zero-edge line is a COST, and the cash leg pays interest --
        # net of its own rolls. Printed alone, "pays 6,055 a year" reads as a 6,055 loss on a
        # book that is 56.5% cash; pairing it with the GROSS quote reads as +420 when the
        # honest net is -953. The numbers come from the cash section's own reading.
        _cm_net = {"verdict": "RATES_STEADY", "cash_amount_cny": 565245.9,
                   "spot": {"pct": 1.145, "date": "2026-11-19", "annual_cny": 6472.0,
                            "quotes": 250, "net_pct": 0.902, "net_annual_cny": 5099.0},
                   "mean_tail": {"pct": 1.3489, "annual_cny": 7624.0, "net_pct": 1.1059,
                                 "net_annual_cny": 6251.0},
                   "rolls_per_year": 243, "fee_bp_per_roll": 0.1,
                   "fee_cny_per_year": 1374.0,
                   "sentence": "现金 ¥565,246 按 2026-11-19 报价 1.15% 一年赚 ¥6,472"}
        _md_net = "\n".join(permission_md(_pb_scale, deploy=_dp_lens, cash=_cm_net))
        chk("legBF the sizing block pairs the cost with the cash leg's NET interest",
            "5,099" in _md_net and "6,055" in _md_net and "1,374" in _md_net,
            _md_net[-800:])
        chk("legBG the net carries its sign, and the gross number is shown to be the wrong "
            "subtraction", "-956" in _md_net and "+417" in _md_net
            and "佣金" in _md_net, _md_net[-800:])
        chk("legBGb the block says the interest is the cash section's own reading, not a "
            "second source", "下一节 r1245" in _md_net, _md_net[-500:])
        _md_net_missing = "\n".join(permission_md(_pb_scale, deploy=_dp_lens, cash=None))
        chk("legBH an unreadable cash leg is one sentence, never a net of 0",
            "零 edge 的净额这一轮算不出" in _md_net_missing
            and "−" not in _md_net_missing and "-956" not in _md_net_missing,
            _md_net_missing[-400:])
        _md_net_cannot = "\n".join(permission_md(
            _pb_scale, deploy=_dp_lens, cash={"verdict": "CANNOT_PRICE", "sentence": "x"}))
        chk("legBHb CANNOT_PRICE is the same sentence, not a zero carry",
            "零 edge 的净额这一轮算不出" in _md_net_cannot
            and "6,472" not in _md_net_cannot, _md_net_cannot[-300:])
        # legBI-BJ (r1915): the subtraction became a READING, because the CEO page now calls
        # it too. Two faces printing one measurement must not own two implementations.
        _zn = zero_edge_net(_cm_net, 6055.0)
        chk("legBI zero_edge_net carries net, the gross trap and the fee as numbers",
            _zn["available"] is True
            and abs(_zn["net_minus_cost_cny"] - (-956.0)) <= 0.01
            and abs(_zn["gross_minus_cost_cny"] - 417.0) <= 0.01
            and abs(_zn["fee_cny"] - 1374.0) <= 0.01, str(_zn)[:400])
        _zn_none = zero_edge_net(None, 6055.0)
        _zn_cannot = zero_edge_net({"verdict": "CANNOT_PRICE"}, 6055.0)
        chk("legBJ the reading refuses to answer when the cash half is missing or unpriced "
            "(no 0, no net)",
            _zn_none["available"] is False and _zn_cannot["available"] is False
            and _zn_none["net_minus_cost_cny"] is None
            and _zn_none["gross_annual_cny"] is None, str(_zn_none)[:300])

        # legAV-AX (r1884): the entry price -- what an account of 20k/100k/200k pays a side
        # once the CNY 5 per-ticket minimum is included. Same three states as the ladder.
        _ep = {"verdict": "ENTRY_PRICE_IS_THE_COMMISSION_FLOOR",
               "lot_floor_cny": 14875.99, "lot_floor_binding_symbol": "511180",
               "clean_entry_cny": 263852.0, "tolerable_entry_cny": 200000.0,
               "model_side_bp": 13.041,
               "rows": [{"capital_cny": 20000.0, "side_cost_bp": 45.72,
                         "annual_pct": 9.83, "legs_paying_floor": 12, "legs_total": 12},
                        {"capital_cny": 200000.0, "side_cost_bp": 13.87,
                         "annual_pct": 3.15, "legs_paying_floor": 12, "legs_total": 12},
                        {"capital_cny": 300000.0, "side_cost_bp": 13.04,
                         "annual_pct": 2.97, "legs_paying_floor": 0, "legs_total": 12}],
               "evidence_cutoff": "2026-11-19",
               "asof": "2026-11-20T15:19:33",
               "generated": "2026-11-20T15:19:33+08:00",
               "path": "results/etf_book_entry_price.json",
               "producer": "scripts/etf_book_entry_price.py"}
        _md_ep = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e, cap=_c,
                                               size=None, entry=_ep))
        chk("legAV the entry block prints the verdict, both thresholds and the per-rung cost",
            "入门价" in _md_ep and "ENTRY_PRICE_IS_THE_COMMISSION_FLOOR" in _md_ep
            and "14,876" in _md_ep and "263,852" in _md_ep
            and "45.72" in _md_ep and "13.04" in _md_ep, _md_ep[-800:])
        chk("legAW a rung with no leg paying the minimum says so instead of naming a floor",
            "没有一条腿付最低佣金" in _md_ep
            and "12/12 条腿在付 5 元最低佣金" in _md_ep, _md_ep[-800:])
        chk("legAX the entry block stamps the trip that wrote it", 
            "2026-11-20T15:19:33" in _md_ep
            and "results/etf_book_entry_price.json" in _md_ep, _md_ep[-400:])
        _md_ep_missing = "\n".join(_phase_admission_md(_pa, _adm, True, grid=_g, era=_e,
                                                       cap=_c, size=None, entry=None))
        chk("legAY a missing entry face is one sentence, never a price",
            "入门价这一轮没有读数" in _md_ep_missing
            and "判词 `" not in _md_ep_missing.split("入门价")[-1]
            and "14,876" not in _md_ep_missing.split("入门价")[-1], _md_ep_missing[-300:])
    finally:
        shutil.rmtree(_tmp, ignore_errors=True)

    # r1890: the reader's page must carry the missed-run verdict. The legs below feed the
    # helper the three states that matter and assert a must-fail shape: the guard is shown
    # reporting on an input it was built to catch, not only staying quiet on a fresh one.
    _saved_reader = FIS.reader_line
    try:
        FIS.reader_line = lambda *a, **k: {"state": FIS.MISSING_RUN, "generated":
                                           "2026-11-21T00:30:00+08:00", "lag_sec": 7533.0,
                                           "derived": TICKET_POINTER_REL,
                                           "sentence": "少跑一趟：票早于账面 7533 秒"}
        _md_miss = "\n".join(input_order_md("2026-11-20T22:39:30+08:00"))
        chk("legAZ a missed run reaches the reader's page in words",
            "少跑一趟" in _md_miss and "7533" in _md_miss
            and "2026-11-20T22:39:30+08:00" in _md_miss, _md_miss[-300:])
        FIS.reader_line = lambda *a, **k: {"state": "FRESH", "generated":
                                           "2026-11-21T00:30:00+08:00", "lag_sec": -60.0,
                                           "derived": TICKET_POINTER_REL, "sentence": ""}
        _md_fresh = "\n".join(input_order_md("2026-11-20T22:39:30+08:00"))
        chk("legBA a fresh pair earns no warning but still names its clock",
            "少跑一趟" not in _md_fresh and "2026-11-21T00:30:00+08:00" in _md_fresh,
            _md_fresh[-300:])
        FIS.reader_line = lambda *a, **k: {"state": "FACE_MISSING", "generated": None,
                                           "lag_sec": None, "derived": TICKET_POINTER_REL,
                                           "sentence": ""}
        _md_gone = "\n".join(input_order_md("2026-11-20T22:39:30+08:00"))
        chk("legBB an unread face is never printed as fine",
            "读不到不等于对得上" in _md_gone and "写于其输入之后" not in _md_gone,
            _md_gone[-300:])
    finally:
        FIS.reader_line = _saved_reader

    _cr_face = {"verdict": "FLOOR_BEYOND_THE_CARDS_OWN_RULER",
                "config": {"capital_floor_cny": 20_000_000.0},
                "capacity": {"caps": {"5%": {"min": 6_944_444.44, "p90": 12_019_230.77}}},
                "capacity_untargeted": {"caps": {"5%": {"min": 6_024_096.39}},
                                        "published_aum_5pct": 9_123_940.0},
                "evidence_cutoff": "2026-12-10"}
    import tempfile
    _cr_fd, _cr_path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(_cr_fd, "w", encoding="utf-8") as _fh:
        json.dump(_cr_face, _fh)
    try:
        _cr_norm = _capital_ruler_reading(_cr_path)
    finally:
        try:
            os.remove(_cr_path)
        except OSError:
            pass
    _cr_txt = "\n".join(_capital_ruler_md(_cr_norm))
    chk("legBC the card quotes the all-decision minimum, not the p90",
        _cr_norm is not None and "6,944,444" in _cr_txt and "34.7%" in _cr_txt
        and "12,019,230" in _cr_txt and "FLOOR_BEYOND_THE_CARDS_OWN_RULER" in _cr_txt,
        _cr_txt[-220:])
    chk("legBD the p90 is named as a nine-in-ten-days reading, never a promise",
        "九成日子" in _cr_txt and "不得当承诺" in _cr_txt
        and "-34.0%" in _cr_txt, _cr_txt[-220:])
    _cr_gone = "\n".join(_capital_ruler_md(None))
    chk("legBE a missing face is not printed as capacity",
        "没有读数" in _cr_gone and "2,000 万装得下" in _cr_gone, _cr_gone[-160:])
    # r2750: 整页容量只有一个来源——年闸面 books[] 的 5% 容量 (fixture: ¥25,910,932)
    # 不再出现在准入块的交读数行里；否则读者会把 p90 旧行与三口径块读成两条证据。
    _bf_md = "\n".join(admission_md(_a, "2026-11-11"))
    chk("legBF the admission block prints capacity from one source only",
        "（一日 5%）" not in _bf_md and "25,910,932" not in _bf_md
        and "容量读数见下一条" in _bf_md,
        [l for l in _bf_md.splitlines() if "其它读数" in l][:1])

    # r2755: the printed capacity is a MEDIAN-day reading; the ticket must say so on its
    # own page, and must never invent the share when the day-by-day face is missing.
    _q = {"verdict": "PRINTED_CAPACITY_IS_A_MEDIAN_DAY_READING", "printed_cny": 12357242.0,
          "share": 0.2273, "every_day_cny": 147221.0, "nine_in_ten_cny": 4372787.0,
          "n_days": 4166, "cutoff": "2026-12-10",
          "recent": {"window_250": {"nine_in_ten_cny": 5022925.0,
                                    "every_day_cny": 3705784.0,
                                    "printed_reachable_share": 0.296,
                                    "first_day": "2025-12-01"}},
          "path": "results/etf_book_live5_capacity_quantiles.json"}
    _q_md = "\n".join(_live5_quantile_md(_q, 12357242.0))
    chk("legBG the ticket labels the printed capacity as a median-day reading",
        "中位日" in _q_md and "22.7%" in _q_md and "4,372,787" in _q_md
        and "147,221" in _q_md and "5,022,925" in _q_md and "四个" not in _q_md,
        _q_md[-260:])
    chk("legBGb a missing or unjoined day face prints no share at all",
        _live5_quantile_md(None, 1.0) == []
        and _live5_quantile_md({"verdict": "JOIN_FAILED", "share": 0.9}, 1.0) == []
        and _live5_quantile_reading(os.path.join(BASE, "results", "_no_such_face.json"))
        is None,
        "empty list / None")

    print("selftest:", "PASS %d/%d" % (ok, total) if ok == total else "FAIL %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main():
    if "--selftest" in sys.argv:
        return selftest()

    def arg(name, default, cast):
        for a in sys.argv:
            if a.startswith("--%s=" % name):
                return cast(a.split("=", 1)[1])
        return default

    beta = arg("beta", DEFAULT_BETA, float)
    nav = arg("nav", DEFAULT_NAV, float)
    inception = arg("inception", DEFAULT_INCEPTION, str)
    fresh = "--fresh-gate" in sys.argv
    if "--reset" in sys.argv:
        base_dir = (os.path.join(PATHS.results_dir, "etf_book_order_fresh") if fresh else OUT_DIR)
        for name in ("state.json", "ledger.jsonl"):
            p = os.path.join(base_dir, name)
            if os.path.exists(p):
                os.remove(p)
        print("reset: cleared state.json + ledger.jsonl in", base_dir)
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        return run(beta, nav, inception, fresh_gate=fresh)
    if len(sys.argv) > 1 and sys.argv[1] == "card":
        # default = the card's own stated capital; --nav= only re-prices the lots
        stated = nav if any(a.startswith("--nav=") for a in sys.argv) else None
        return run_card(stated)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())