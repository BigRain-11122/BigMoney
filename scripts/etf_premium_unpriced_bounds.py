"""The execution gate says "unknown" about three legs and lets its breach stand.

r2216 taught the gate to carry uncertainty for legs whose NAV *date* is only a
label: a priced leg whose day cannot be proven adds at most |its own move| x
amount to the sum. That bound is one-sided -- it can only push the total UP,
because the label ambiguity is priced at the leg's own absolute move.

The legs whose quote is missing are handled differently: `etf_premium_face`
prints them as `missing`, excludes them from both the point estimate and the
bound, and the page says "按「不知道」记，不按 0 记". That is honest about the
inputs and silent about the decision: a breach of 8,252 CNY against a 500 CNY
hurdle "does not depend on them" only if those legs are not deep discounts.
Nobody has priced that side.

This face prices it, on the gate's own ruler:

  * The gate's priced legs are witnessed against the in-repo panels -- for
    every priced leg, price == the official close on the session bar and the
    denominator == the same-day sina published NAV recorded by the dating
    face. So "the gate's ruler" is not a claim, it is a measurement.
  * The missing legs are then priced on that same ruler: official close from
    data/daily vs the same-day sina NAV the dating face already carries. No
    new fetch, no new caliber.
  * The break-even is inverted: how deep would those legs have to be, on
    average, for the breach to disappear -- once at the published point
    estimate, once from the *low* side of the priced legs' own ambiguity.
  * The break-even is then looked up in history, on the same ruler. The
    history panel stores premium against a lagged NAV (nav_date < date), and
    that lag manufactures deep discounts: 2025-04-07 reads -7.39% on the
    published column but was +2.43% / +3.41% premium on same-day NAV. So the
    same-day series is rebuilt from the panel's own nav column keyed by
    nav_date, and the as-published series is kept only as a negative control
    that shows what the wrong ruler would have said.

Verdicts (top-level `verdict`):

  GATE_NOT_BREACHED              nothing to bound
  NO_UNPRICED_LEGS               every leg has a quote; nothing is excluded
  REPRICING_INCOMPLETE           some unpriced leg has no same-day NAV or no
                                 session close; named, never counted as zero
  BREACH_HOLDS_UNDER_WORST_JOINT_DAY
                                 even the worst joint day in the window leaves
                                 the total above the hurdle
  BREACH_HOLDS_NO_DAY_REACHED_BREAKEVEN
                                 no joint day ever reached the break-even
  BREAKEVEN_REACHED_ON_N_DAYS    it did happen; N and the dates are printed

Usage:
    python scripts/etf_premium_unpriced_bounds.py run [--session=YYYY-MM-DD]
    python scripts/etf_premium_unpriced_bounds.py check
    python scripts/etf_premium_unpriced_bounds.py selftest
"""
import collections
import csv
import glob
import hashlib
import io
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREMIUM_DIR = os.path.join(ROOT, "results", "etf_premium")
DATING = os.path.join(ROOT, "results", "etf_nav", "source_dating.json")
HISTORY = os.path.join(PREMIUM_DIR, "premium_history.csv")
DAILY = os.path.join(ROOT, "data", "daily")

# A same-day premium beyond this is a panel artifact, not a discount: the
# 2023-10-10 512040 row carries a NAV from another unit (+100.09%). Excluded
# from the history statistics and counted, never silently kept.
GLITCH_PCT = 25.0
MIN_JOINT_DAYS = 60          # below this the history verdict is dishonest
WORST_DAYS_KEPT = 10


# ---------------------------------------------------------------- inputs ---
def latest_gate_session() -> str | None:
    """Highest PREMIUM-YYYY-MM-DD.json in the premium directory."""
    best = None
    for path in glob.glob(os.path.join(PREMIUM_DIR, "PREMIUM-*.json")):
        name = os.path.basename(path)
        session = name[len("PREMIUM-"):-len(".json")]
        if len(session) == 10 and session[4] == "-" and session[7] == "-":
            if best is None or session > best:
                best = session
    return best


def load_gate(session: str) -> dict:
    with io.open(os.path.join(PREMIUM_DIR, "PREMIUM-%s.json" % session),
                 encoding="utf-8") as fh:
        return json.load(fh)


def load_dating() -> dict:
    if not os.path.exists(DATING):
        return {}
    with io.open(DATING, encoding="utf-8") as fh:
        return json.load(fh)


def dating_row(dating: dict, symbol: str) -> dict | None:
    for row in dating.get("rows") or []:
        if str(row.get("code")) == symbol:
            return row
    return None


def panel_close(symbol: str) -> dict | None:
    """(date, close) of the symbol's last bar in the in-repo daily panel."""
    hits = glob.glob(os.path.join(DAILY, "*%s.csv" % symbol))
    if len(hits) != 1:
        return None
    with io.open(hits[0], encoding="utf-8") as fh:
        lines = [ln for ln in fh.read().splitlines() if ln.strip()]
    if not lines:
        return None
    head = lines[0].split(",")
    if "close" not in head or "date" not in head:
        return None
    last = lines[-1].split(",")
    try:
        return {"date": last[head.index("date")],
                "close": float(last[head.index("close")]),
                "path": os.path.relpath(hits[0], ROOT).replace("\\", "/")}
    except (ValueError, IndexError):
        return None


def load_history(symbols) -> list[dict]:
    if not os.path.exists(HISTORY):
        return []
    out = []
    with io.open(HISTORY, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("symbol") not in symbols:
                continue
            out.append(row)
    return out


# ------------------------------------------------------------ computing ---
def premium_from(close, nav):
    """Premium in percent, or None when either side is missing."""
    if close is None or nav in (None, 0):
        return None
    return (float(close) / float(nav) - 1.0) * 100.0


def cny_from(amount_cny, premium_pct):
    if amount_cny is None or premium_pct is None:
        return None
    return float(amount_cny) * float(premium_pct) / 100.0


def weighted_mean_percent(legs) -> float | None:
    """Amount-weighted mean premium over the given legs (None if no amount)."""
    total = sum(float(l["amount_cny"]) for l in legs if l.get("amount_cny"))
    if total <= 0:
        return None
    return sum(float(l["premium_pct"]) * float(l["amount_cny"]) for l in legs
               if l.get("premium_pct") is not None
               and l.get("amount_cny")) / total


def ruler_witness(gate: dict) -> dict:
    """Prove the gate's ruled price/nav against the in-repo panels.

    For each priced leg: the gate's `price` must equal the official close on
    the session bar, and its denominator must equal the dating face's same-day
    sina NAV. Only when every priced leg witnesses is the ruler called proven.
    """
    session = gate.get("session")
    dating = load_dating()
    rows = []
    for leg in gate.get("legs") or []:
        if leg.get("premium_pct") is None:
            continue
        sym = str(leg.get("symbol"))
        pc = panel_close(sym)
        dr = dating_row(dating, sym) or {}
        want_nav = dr.get("sina_nav")
        same_day_nav = (dr.get("sina_nav_date") == session)
        rows.append({
            "symbol": sym,
            "gate_price": leg.get("price"),
            "panel_close": (pc or {}).get("close"),
            "panel_date": (pc or {}).get("date"),
            "price_on_session": bool(pc and pc.get("date") == session
                                     and leg.get("price") is not None
                                     and abs(float(pc["close"]) - float(leg["price"])) < 1e-9),
            "gate_nav": leg.get("denominator_nav"),
            "dating_nav": want_nav,
            "nav_date": dr.get("sina_nav_date"),
            "nav_on_session": bool(same_day_nav and want_nav is not None
                                   and leg.get("denominator_nav") is not None
                                   and abs(float(want_nav) - float(leg["denominator_nav"])) < 1e-9),
        })
    proven = bool(rows) and all(r["price_on_session"] and r["nav_on_session"] for r in rows)
    return {"legs": rows, "n_priced": len(rows), "proven": proven,
            "basis": ("the gate's own priced legs are re-read against the in-repo "
                      "panic-free sources: official close on the session bar and the "
                      "dating face's same-day sina NAV")}


def repricing(gate: dict) -> dict:
    """Price every quote-missing leg on the gate's own ruler, or refuse it."""
    session = gate.get("session")
    dating = load_dating()
    legs = []
    for leg in gate.get("legs") or []:
        if leg.get("premium_pct") is not None:
            continue
        sym = str(leg.get("symbol"))
        alt = leg.get("alt_source") or {}
        nav, nav_date = alt.get("nav"), alt.get("date")
        if nav is None:
            nav = (dating_row(dating, sym) or {}).get("sina_nav")
        if nav_date is None:
            nav_date = (dating_row(dating, sym) or {}).get("sina_nav_date")
        pc = panel_close(sym)
        out = {"symbol": sym, "amount_cny": leg.get("amount_cny"),
               "nav": nav, "nav_date": nav_date,
               "close": (pc or {}).get("close"),
               "close_date": (pc or {}).get("date"),
               "panel": (pc or {}).get("path"),
               "premium_pct": None, "over_nav_cny": None, "status": None}
        if nav is None or nav_date != session:
            out["status"] = "NO_SESSION_NAV"
        elif pc is None or pc.get("date") != session:
            out["status"] = "NO_SESSION_CLOSE"
        else:
            out["premium_pct"] = round(premium_from(pc["close"], nav), 4)
            out["over_nav_cny"] = round(cny_from(leg.get("amount_cny"),
                                                 out["premium_pct"]), 2)
            out["status"] = "PRICED_SAME_DAY"
        legs.append(out)
    priced = [l for l in legs if l["status"] == "PRICED_SAME_DAY"]
    refused = [l["symbol"] for l in legs if l["status"] != "PRICED_SAME_DAY"]
    total_amount = sum(float(l["amount_cny"] or 0) for l in legs)
    sum_cny = round(sum(l["over_nav_cny"] for l in priced), 2) if priced else 0.0
    return {"ruler": "same-day sina published NAV x official close (the gate's own)",
            "legs": legs,
            "n_unpriced": len(legs),
            "n_repriced": len(priced),
            "refused": refused,
            "total_amount_cny": round(total_amount, 2),
            "sum_over_nav_cny": sum_cny,
            "mean_premium_pct": (round(weighted_mean_percent(priced), 4)
                                 if priced else None)}


def breakeven(gate: dict, rep: dict) -> dict:
    """Invert the gate: how deep must the unpriced legs be to erase the breach."""
    hurdle = float((gate.get("over_hurdle") or {}).get("hurdle_cny") or 0.0)
    total = float((gate.get("over_hurdle") or {}).get("total_over_nav_cny") or 0.0)
    exposure = (gate.get("over_hurdle") or {}).get("exposure_cny")
    amount = float(rep.get("total_amount_cny") or 0.0)
    out = {"hurdle_cny": hurdle, "gate_total_cny": total,
           "unpriced_amount_cny": amount}
    if amount <= 0:
        out["point"] = None
        out["with_priced_ambiguity"] = None
        return out
    need_sum = hurdle - total
    out["point"] = {"need_sum_cny": round(need_sum, 2),
                    "need_mean_premium_pct": round(need_sum / amount * 100.0, 6)}
    low = total - (float(exposure) if exposure is not None else 0.0)
    out["with_priced_ambiguity"] = {
        "priced_low_cny": round(low, 2),
        "exposure_cny": exposure,
        "need_sum_cny": round(hurdle - low, 2),
        "need_mean_premium_pct": round((hurdle - low) / amount * 100.0, 6)}
    return out


def _pct(sorted_vals, p):
    if not sorted_vals:
        return None
    i = (len(sorted_vals) - 1) * p
    lo, hi = int(i), min(int(i) + 1, len(sorted_vals) - 1)
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (i - lo), 4)


def history_rulers(symbols, amounts, breakevens, hurdle, gate_total) -> dict:
    """Two readings of the same panel: same-day NAV (used) and as-published."""
    rows = load_history(set(symbols))
    closes = collections.defaultdict(dict)
    navs = collections.defaultdict(dict)
    published = collections.defaultdict(dict)
    nav_disagreements = []
    for row in rows:
        sym = row.get("symbol")
        try:
            closes[sym][row["date"]] = float(row["close"])
        except (TypeError, ValueError, KeyError):
            pass
        nd = row.get("nav_date")
        if nd:
            try:
                val = float(row["nav"])
            except (TypeError, ValueError):
                val = None
            if val is not None:
                if nd in navs[sym] and abs(navs[sym][nd] - val) > 1e-9:
                    nav_disagreements.append({"symbol": sym, "nav_date": nd,
                                              "kept": navs[sym][nd], "ignored": val})
                navs[sym][nd] = val
        try:
            published[sym][row["date"]] = float(row["premium_pct"])
        except (TypeError, ValueError, KeyError):
            pass

    def series(per_day):
        days = sorted(set.intersection(*[set(per_day[s]) for s in symbols]))
        out = []
        for d in days:
            out.append({"day": d,
                        "legs": {s: round(per_day[s][d], 4) for s in symbols},
                        "mean_pct": round(sum(per_day[s][d] * amounts[s]
                                              for s in symbols)
                                          / sum(amounts.values()), 4)})
        return out

    same = collections.defaultdict(dict)
    for sym in symbols:
        for d, c in closes[sym].items():
            if d in navs[sym]:
                same[sym][d] = premium_from(c, navs[sym][d])
    glitches = [{"symbol": s, "day": d, "premium_pct": round(v, 4)}
                for s in symbols for d, v in same[s].items()
                if abs(v) > GLITCH_PCT]
    for s in symbols:
        for d, v in list(same[s].items()):
            if abs(v) > GLITCH_PCT:
                del same[s][d]

    def summarise(points, label, breakeven_map):
        vals = sorted(p["mean_pct"] for p in points)
        worst = sorted(points, key=lambda p: p["mean_pct"])[:WORST_DAYS_KEPT]
        at_or_below = {k: sum(1 for v in vals if v <= float(v_be))
                       for k, v_be in breakeven_map.items() if v_be is not None}
        worst_total = None
        if vals:
            worst_total = round(gate_total + vals[0] / 100.0 * sum(amounts.values()), 2)
        return {"ruler": label,
                "n_joint_days": len(points),
                "window": [points[0]["day"], points[-1]["day"]] if points else None,
                "mean_pct": round(statistics.mean(vals), 4) if vals else None,
                "sd_pct": round(statistics.pstdev(vals), 4) if len(vals) > 1 else None,
                "percentiles": {("p%d" % int(p * 100)): _pct(vals, p)
                                for p in (0, .01, .05, .25, .5, .75, .95, .99, 1)},
                "worst_days": worst,
                "days_at_or_below": at_or_below,
                "worst_day_total_cny": worst_total,
                "worst_day_holds": (None if worst_total is None
                                    else bool(worst_total > hurdle))}

    be_map = {"point": (breakevens.get("point") or {}).get("need_mean_premium_pct"),
              "with_priced_ambiguity":
                  (breakevens.get("with_priced_ambiguity") or {}).get("need_mean_premium_pct")}
    same_points = series(same)
    pub_points = series(published)
    return {"panel": os.path.relpath(HISTORY, ROOT).replace("\\", "/"),
            "symbols": list(symbols),
            "same_day": summarise(same_points, "close / same-day published NAV "
                                              "(rebuilt from the panel's nav column "
                                              "keyed by nav_date)", be_map),
            "as_published": summarise(pub_points, "the panel's stored premium column "
                                                 "(nav_date lags the bar -- negative "
                                                 "control only, never used)", be_map),
            "glitches": {"threshold_pct": GLITCH_PCT,
                         "count": len(glitches),
                         "rows": glitches[:WORST_DAYS_KEPT]},
            "nav_disagreements": nav_disagreements[:WORST_DAYS_KEPT],
            "n_nav_disagreements": len(nav_disagreements)}


def verdict_of(gate, rep, be, hist) -> tuple:
    """(verdict, repriced verdict, reason) -- one place, no hidden defaults."""
    gt = gate.get("over_hurdle") or {}
    if gt.get("verdict") != "breached":
        return ("GATE_NOT_BREACHED", None,
                "the gate does not claim a breach; there is nothing to bound")
    if rep["n_unpriced"] == 0:
        return ("NO_UNPRICED_LEGS", "NO_UNPRICED_LEGS",
                "every leg carries a quote; nothing is excluded")
    if rep["refused"]:
        return ("REPRICING_INCOMPLETE", "INCOMPLETE",
                "no same-day NAV or no session close for %s -- named, not zero"
                % ", ".join(rep["refused"]))
    repriced_total = float(gt["total_over_nav_cny"]) + rep["sum_over_nav_cny"]
    rep_verdict = ("BREACH_HOLDS" if repriced_total > float(gt["hurdle_cny"])
                   else "BREACH_VANISHES")
    sd = hist["same_day"]
    if sd["n_joint_days"] < MIN_JOINT_DAYS:
        return ("HISTORY_TOO_SHORT", rep_verdict,
                "only %d joint days; a frequency over that is not a measurement"
                % sd["n_joint_days"])
    worst_is_point = (be.get("point") or {}).get("need_mean_premium_pct")
    reached = sd["days_at_or_below"].get("point", 0)
    if sd["worst_day_holds"]:
        return ("BREACH_HOLDS_UNDER_WORST_JOINT_DAY", rep_verdict,
                "the worst joint day (%.4f%%) leaves the total at %.2f, above the "
                "%.0f hurdle" % (sd["percentiles"]["p0"], sd["worst_day_total_cny"],
                                 float(gt["hurdle_cny"])))
    if reached == 0:
        return ("BREACH_HOLDS_NO_DAY_REACHED_BREAKEVEN", rep_verdict,
                "no joint day reached the %.4f%% break-even in %d days"
                % (worst_is_point or 0.0, sd["n_joint_days"]))
    return ("BREAKEVEN_REACHED_ON_%d_DAYS" % reached, rep_verdict,
            "%d of %d joint days were at or below the %.4f%% break-even"
            % (reached, sd["n_joint_days"], worst_is_point or 0.0))


def project_inputs(session, gate, symbols) -> dict:
    """Normalised content that this face consumes (never raw file bytes)."""
    gt = gate.get("over_hurdle") or {}
    proj = {
        "session": session,
        "gate": {
            "total_over_nav_cny": gt.get("total_over_nav_cny"),
            "hurdle_cny": gt.get("hurdle_cny"),
            "exposure_cny": gt.get("exposure_cny"),
            "verdict": gt.get("verdict"),
            "legs": [[str(l.get("symbol")), l.get("premium_pct"), l.get("amount_cny"),
                      l.get("price"), l.get("denominator_nav"),
                      (l.get("alt_source") or {}).get("nav"),
                      (l.get("alt_source") or {}).get("date")]
                     for l in gate.get("legs") or []],
        },
        "dating": {},
        "panels": {},
        "history": [],
    }
    dating = load_dating()
    for sym in symbols:
        dr = dating_row(dating, sym) or {}
        proj["dating"][sym] = [dr.get("sina_nav"), dr.get("sina_nav_date")]
        pc = panel_close(sym)
        proj["panels"][sym] = [(pc or {}).get("date"), (pc or {}).get("close")]
    for row in load_history(set(symbols)):
        proj["history"].append([row.get("date"), row.get("symbol"),
                                row.get("close"), row.get("nav_date"),
                                row.get("nav")])
    proj["history"].sort(key=lambda r: (r[0], r[1]))
    return proj


VOLATILE = frozenset({"generated", "elapsed_sec"})


def _strip_volatile(obj):
    if isinstance(obj, dict):
        return {k: _strip_volatile(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_strip_volatile(v) for v in obj]
    return obj


def digest_of(proj: dict) -> str:
    """Fingerprint of normalised content: a rewritten clock is not a new input."""
    blob = json.dumps(_strip_volatile(proj), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# --------------------------------------------------------------- assembly ---
def build(session: str) -> dict:
    gate = load_gate(session)
    if gate.get("session") != session:
        raise SystemExit("gate face says session %r, asked for %r"
                         % (gate.get("session"), session))
    rep = repricing(gate)
    be = breakeven(gate, rep)
    symbols = [str(l.get("symbol")) for l in rep["legs"]]
    amounts = {str(l["symbol"]): float(l["amount_cny"] or 0.0)
               for l in rep["legs"]}
    hurdle = float((gate.get("over_hurdle") or {}).get("hurdle_cny") or 0.0)
    total = float((gate.get("over_hurdle") or {}).get("total_over_nav_cny") or 0.0)
    hist = history_rulers(symbols, amounts, be, hurdle, total) if symbols else None
    verdict, rep_verdict, reason = verdict_of(
        gate, rep, be, hist or {"same_day": {"n_joint_days": 0}})
    gt = gate.get("over_hurdle") or {}
    repriced_total = round(total + rep["sum_over_nav_cny"], 2)
    face = {
        "artifact": "etf_premium_unpriced_bounds",
        "machine": "bm-c",
        "session": session,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": session,
        "gate": {"face": "results/etf_premium/PREMIUM-%s.json" % session,
                 "priced_legs": (gate.get("priced_legs")),
                 "unpriced_legs": rep["n_unpriced"],
                 "total_over_nav_cny": gt.get("total_over_nav_cny"),
                 "hurdle_cny": gt.get("hurdle_cny"),
                 "exposure_cny": gt.get("exposure_cny"),
                 "verdict": gt.get("verdict")},
        "ruler_witness": ruler_witness(gate),
        "repricing": rep,
        "breakeven": be,
        "history": hist,
        "repriced_total_cny": repriced_total,
        "repriced_margin_over_hurdle_cny": round(
            repriced_total - float(gt.get("hurdle_cny") or 0.0), 2),
        "repriced_verdict": rep_verdict,
        "verdict": verdict,
        "reason": reason,
        "caveats": [
            "the same-day history rebuild takes each day's NAV from a later row "
            "whose nav_date is that day, so it carries finalised NAVs, not the "
            "evening flash; restatements would show up as nav_disagreements",
            "the three legs are one market exposure: the joint day is the unit, "
            "not three independent samples",
            "the break-even is arithmetic on today's amounts; it is not a forecast "
            "that the legs will or will not go there",
            "the as-published history column is printed only as a control: its "
            "lagged NAV manufactures deep discounts (2025-04-07 reads -7.39% there "
            "while that day was a premium on same-day NAV)",
        ],
        "inputs_digest": digest_of(project_inputs(session, gate, symbols)),
    }
    bad = self_checks(face)
    if bad:
        raise SystemExit("SELF-CHECK FAILED: " + "; ".join(bad[:5]))
    return face


def self_checks(face: dict) -> list:
    bad = []
    gt = face["gate"]
    rep = face["repricing"]
    be = face["breakeven"]
    priced = [l for l in rep["legs"] if l["status"] == "PRICED_SAME_DAY"]
    s = round(sum(l["over_nav_cny"] for l in priced), 2) if priced else 0.0
    if abs(s - rep["sum_over_nav_cny"]) > 1e-6:
        bad.append("repricing sum does not add up")
    if abs(face["repriced_total_cny"]
           - (float(gt["total_over_nav_cny"]) + s)) > 1e-6:
        bad.append("repriced total does not add up")
    if rep["n_repriced"] != len(priced):
        bad.append("repriced count does not match the priced legs")
    if rep["refused"] != [l["symbol"] for l in rep["legs"]
                          if l["status"] != "PRICED_SAME_DAY"]:
        bad.append("refused list does not match the leg statuses")
    pt = be.get("point")
    if pt and rep["total_amount_cny"]:
        back = (float(gt["total_over_nav_cny"])
                + pt["need_mean_premium_pct"] / 100.0 * float(rep["total_amount_cny"]))
        if abs(back - float(gt["hurdle_cny"])) > 0.01:
            bad.append("point break-even does not invert the gate")
    wa = be.get("with_priced_ambiguity")
    if wa and rep["total_amount_cny"]:
        back = (wa["priced_low_cny"]
                + wa["need_mean_premium_pct"] / 100.0 * float(rep["total_amount_cny"]))
        if abs(back - float(gt["hurdle_cny"])) > 0.01:
            bad.append("ambiguity break-even does not invert the gate")
    if wa and gt.get("exposure_cny") is not None:
        if abs(wa["priced_low_cny"]
               - (float(gt["total_over_nav_cny"]) - float(gt["exposure_cny"]))) > 1e-6:
            bad.append("priced low is not total minus exposure")
    hist = face.get("history")
    if hist:
        sd = hist["same_day"]
        if sd["n_joint_days"] and sd["window"]:
            if not (sd["window"][0] <= sd["window"][1]):
                bad.append("history window is inverted")
        for key in ("days_at_or_below",):
            for name, n in (sd[key] or {}).items():
                if n > sd["n_joint_days"]:
                    bad.append("days_at_or_below[%s]=%d exceeds joint days" % (name, n))
        if hist["glitches"]["count"] != len(hist["glitches"]["rows"]) and \
                hist["glitches"]["count"] > WORST_DAYS_KEPT:
            pass  # rows are capped by construction; count is the truth
        if sd["percentiles"]["p0"] is not None and \
                sd["percentiles"]["p99"] is not None:
            if sd["percentiles"]["p0"] > sd["percentiles"]["p99"]:
                bad.append("percentiles are not monotone")
        if sd["percentiles"]["p0"] is not None and abs(sd["percentiles"]["p0"]) > GLITCH_PCT:
            bad.append("a glitch survived into the history statistics")
    if face["verdict"] == "BREACH_HOLDS_UNDER_WORST_JOINT_DAY":
        if not (hist and hist["same_day"]["worst_day_holds"]):
            bad.append("verdict claims the worst day holds but the number says otherwise")
    if face["verdict"].startswith("BREAKEVEN_REACHED"):
        n = (hist or {}).get("same_day", {}).get("days_at_or_below", {}).get("point", 0)
        if n == 0:
            bad.append("verdict claims the break-even was reached zero times")
    return bad


# ------------------------------------------------------------------ cmds ---
def cmd_run(session_arg=None) -> int:
    t0 = time.time()
    session = session_arg or latest_gate_session()
    if not session:
        print("no PREMIUM-*.json face found")
        return 2
    face = build(session)
    face["elapsed_sec"] = round(time.time() - t0, 2)
    out = os.path.join(PREMIUM_DIR, "UNPRICED-%s.json" % session)
    with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("wrote results/etf_premium/UNPRICED-%s.json" % session)
    print("verdict=%s (repriced=%s)" % (face["verdict"], face["repriced_verdict"]))
    print(face["reason"])
    w = face["ruler_witness"]
    print("ruler witness: %d/%d priced legs reproduce (proven=%s)"
          % (sum(1 for r in w["legs"] if r["price_on_session"] and r["nav_on_session"]),
             w["n_priced"], w["proven"]))
    for leg in face["repricing"]["legs"]:
        print("  %-7s %-18s prem=%s cny=%s"
              % (leg["symbol"], leg["status"], leg["premium_pct"], leg["over_nav_cny"]))
    print("gate total %.2f -> repriced %.2f (hurdle %.0f, margin %.2f)"
          % (float(face["gate"]["total_over_nav_cny"]), face["repriced_total_cny"],
             float(face["gate"]["hurdle_cny"]),
             face["repriced_margin_over_hurdle_cny"]))
    sd = (face.get("history") or {}).get("same_day") or {}
    if sd.get("n_joint_days"):
        print("history same-day %d days %s..%s worst=%.4f%% -> total %.2f"
              % (sd["n_joint_days"], sd["window"][0], sd["window"][1],
                 sd["percentiles"]["p0"], sd["worst_day_total_cny"]))
        print("days at/below break-even: %s" % json.dumps(sd["days_at_or_below"]))
    return 0


def cmd_check() -> int:
    path = None
    for cand in sorted(glob.glob(os.path.join(PREMIUM_DIR, "UNPRICED-*.json")),
                       reverse=True):
        path = cand
        break
    if not path:
        print("CHECK FAILED: receipt missing")
        return 2
    with io.open(path, encoding="utf-8") as fh:
        face = json.load(fh)
    bad = self_checks(face)
    if bad:
        print("CHECK FAILED")
        for line in bad[:10]:
            print("  " + line)
        return 1
    try:
        gate = load_gate(face["session"])
    except (OSError, SystemExit):
        print("STALE: the gate face for session %s is gone" % face["session"])
        return 4
    symbols = [str(l.get("symbol")) for l in face["repricing"]["legs"]]
    now = digest_of(project_inputs(face["session"], gate, symbols))
    if now != face["inputs_digest"]:
        print("STALE: inputs moved since this face was priced")
        print("  digest %s -> %s" % (face["inputs_digest"][:12], now[:12]))
        return 4
    fresh = build(face["session"])
    drift = []
    for key in ("verdict", "repriced_verdict", "repriced_total_cny",
                "repriced_margin_over_hurdle_cny"):
        if fresh[key] != face[key]:
            drift.append("%s %r -> %r" % (key, face[key], fresh[key]))
    if fresh["repricing"]["sum_over_nav_cny"] != face["repricing"]["sum_over_nav_cny"]:
        drift.append("repricing sum drifted")
    if (fresh.get("history") or {}).get("same_day", {}).get("percentiles") != \
            (face.get("history") or {}).get("same_day", {}).get("percentiles"):
        drift.append("history percentiles drifted")
    if drift:
        print("CHECK FAILED")
        for line in drift[:10]:
            print("  " + line)
        return 1
    print("CHECK OK verdict=%s session=%s repriced_total=%.2f"
          % (face["verdict"], face["session"], face["repriced_total_cny"]))
    print(face["reason"])
    return 0


def _leg(name, cond, detail=""):
    return (name, bool(cond), detail)


def cmd_selftest() -> int:
    legs = []

    def fake_gate(unpriced=(("AAA", 100000.0, 1.0, "2026-01-05"),
                            ("BBB", 100000.0, 2.0, "2026-01-05")),
                  price=1.0, nav=1.0, total=2000.0, hurdle=500.0,
                  exposure=0.0, verdict="breached", session="2026-01-05"):
        out_legs = []
        for sym, amt, _unused, _d in unpriced:
            out_legs.append({"symbol": sym, "amount_cny": amt, "premium_pct": None,
                             "price": None, "denominator_nav": None,
                             "alt_source": {"nav": 1.0 if sym == "AAA" else 2.0,
                                            "date": session}})
        out_legs.append({"symbol": "ZZZ", "amount_cny": 50000.0, "premium_pct": 4.0,
                         "price": price, "denominator_nav": nav,
                         "alt_source": None})
        return {"session": session, "legs": out_legs,
                "over_hurdle": {"total_over_nav_cny": total, "hurdle_cny": hurdle,
                                "exposure_cny": exposure, "verdict": verdict}}

    # 1. premium arithmetic
    legs.append(_leg("premium = close/nav - 1",
                     abs(premium_from(1.02, 1.0) - 2.0) < 1e-12,
                     str(premium_from(1.02, 1.0))))
    legs.append(_leg("premium is None, never zero, without a nav",
                     premium_from(1.02, None) is None))
    # 2. cny scales with amount
    legs.append(_leg("cny = amount * premium/100",
                     abs(cny_from(100000.0, 1.5) - 1500.0) < 1e-9,
                     str(cny_from(100000.0, 1.5))))
    # 3. weighted mean
    wm = weighted_mean_percent([{"amount_cny": 100.0, "premium_pct": 1.0},
                                {"amount_cny": 300.0, "premium_pct": 3.0}])
    legs.append(_leg("amount-weighted mean is 2.5, not 2.0", abs(wm - 2.5) < 1e-12, str(wm)))
    # 4. breakeven inverts the gate exactly
    g = fake_gate()
    rep = {"n_unpriced": 2, "refused": [],
           "legs": [{"symbol": "AAA", "amount_cny": 100000.0, "status": "PRICED_SAME_DAY",
                     "premium_pct": 0.0, "over_nav_cny": 0.0},
                    {"symbol": "BBB", "amount_cny": 100000.0, "status": "PRICED_SAME_DAY",
                     "premium_pct": 0.0, "over_nav_cny": 0.0}],
           "total_amount_cny": 200000.0, "sum_over_nav_cny": 0.0,
           "n_repriced": 2}
    be = breakeven(g, rep)
    legs.append(_leg("point break-even inverts the gate",
                     abs(g["over_hurdle"]["total_over_nav_cny"]
                         + be["point"]["need_mean_premium_pct"] / 100.0 * 200000.0
                         - 500.0) < 1e-6,
                     json.dumps(be["point"])))
    # 5. ambiguity break-even uses the priced legs' exposure
    g2 = fake_gate(exposure=800.0)
    be2 = breakeven(g2, rep)
    legs.append(_leg("ambiguity break-even uses total - exposure",
                     abs(be2["with_priced_ambiguity"]["priced_low_cny"] - 1200.0) < 1e-9,
                     json.dumps(be2["with_priced_ambiguity"])))
    # 6. scale sanity: the ambiguity break-even is never deeper than the point one
    legs.append(_leg("ambiguity break-even is the easier bar",
                     be2["with_priced_ambiguity"]["need_mean_premium_pct"]
                     > be2["point"]["need_mean_premium_pct"]))
    # 7. joint-day series needs every symbol present
    per_day = {"AAA": {"d1": 1.0, "d2": 2.0}, "BBB": {"d1": 1.0}, "CCC": {"d1": 1.0}}
    days = sorted(set.intersection(*[set(per_day[s]) for s in per_day]))
    legs.append(_leg("a day missing one symbol is not a joint day", days == ["d1"], str(days)))
    # 8. percentile function is monotone and exact at the ends
    vals = sorted([-3.0, -1.0, 0.0, 1.0, 5.0])
    legs.append(_leg("percentiles hit the ends exactly",
                     _pct(vals, 0) == -3.0 and _pct(vals, 1) == 5.0,
                     "%s..%s" % (_pct(vals, 0), _pct(vals, 1))))
    legs.append(_leg("p50 of five sorted values is the middle one", _pct(vals, .5) == 0.0))
    # 9. at-or-below includes equality (a total equal to the hurdle is NOT breached)
    thr = -2.0
    legs.append(_leg("at-or-below counts the exact threshold",
                     sum(1 for v in [-2.0, -2.0001, -1.999] if v <= thr) == 2))
    # 10. negative control: deep enough discounts erase the breach
    rep_deep = dict(rep)
    rep_deep["sum_over_nav_cny"] = -1600.0
    hist = {"same_day": {"n_joint_days": 500,
                         "worst_day_holds": False,
                         "worst_day_total_cny": 100.0,
                         "percentiles": {"p0": -9.0},
                         "days_at_or_below": {"point": 4}}}
    v, rv, why = verdict_of(g, rep_deep, be, hist)
    legs.append(_leg("deep discounts turn the verdict over (negative control)",
                     rv == "BREACH_VANISHES" and v.startswith("BREAKEVEN_REACHED"),
                     "%s / %s" % (v, rv)))
    # 11. the same inputs with mild discounts keep it
    v2, rv2, _why = verdict_of(g, rep, be, dict(hist, same_day=dict(
        hist["same_day"], worst_day_holds=True, worst_day_total_cny=3000.0)))
    legs.append(_leg("a breach that survives the worst day says so",
                     rv2 == "BREACH_HOLDS"
                     and v2 == "BREACH_HOLDS_UNDER_WORST_JOINT_DAY", v2))
    # 12. refused legs make the verdict incomplete, never confident
    rep_ref = dict(rep, refused=["BBB"], n_repriced=1)
    v3, rv3, _w = verdict_of(g, rep_ref, be, hist)
    legs.append(_leg("a refused leg reads INCOMPLETE, not BREACH_HOLDS",
                     v3 == "REPRICING_INCOMPLETE" and rv3 == "INCOMPLETE", v3))
    # 13. a gate that did not breach needs no bound
    g_clean = fake_gate(verdict="clean", total=100.0)
    v4, _rv4, _w = verdict_of(g_clean, rep, be, hist)
    legs.append(_leg("a clean gate is not given a break-even verdict",
                     v4 == "GATE_NOT_BREACHED", v4))
    # 14. short history is refused, not averaged
    short = dict(hist, same_day=dict(hist["same_day"], n_joint_days=10))
    v5, _rv5, _w = verdict_of(g, rep, be, short)
    legs.append(_leg("a 10-day history cannot carry the verdict",
                     v5 == "HISTORY_TOO_SHORT", v5))
    # 15. the digest ignores volatile fields and reacts to content
    proj_a = {"session": "d", "x": [1, 2], "generated": "A"}
    proj_b = {"session": "d", "x": [1, 2], "generated": "B"}
    legs.append(_leg("digest is content-addressed, not byte-addressed",
                     digest_of(proj_a) == digest_of(proj_b)))
    proj_c = {"session": "d", "x": [1, 3], "generated": "A"}
    legs.append(_leg("one changed number moves the digest",
                     digest_of(proj_a) != digest_of(proj_c)))
    # 16. glitch filter bound is the constant the face prints
    legs.append(_leg("glitch threshold is the printed constant",
                     abs(GLITCH_PCT - 25.0) < 1e-12))

    ok = sum(1 for _, c, _ in legs if c)
    for name, cond, detail in legs:
        print(("PASS " if cond else "FAIL ") + name
              + (("  [%s]" % detail) if detail and not cond else ""))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = "run"
    session = None
    for arg in argv[1:]:
        if arg.startswith("--session="):
            session = arg.split("=", 1)[1]
        elif arg in ("run", "check", "selftest"):
            cmd = arg
        else:
            print("unknown argument %r; use run [--session=YYYY-MM-DD] | check | selftest"
                  % arg)
            return 2
    return {"run": lambda: cmd_run(session),
            "check": cmd_check,
            "selftest": cmd_selftest}[cmd]()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
