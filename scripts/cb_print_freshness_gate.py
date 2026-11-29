#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""cb_print_freshness_gate -- are the twenty names the CB ticket buys actually
printing a price you could trade against?

WHY THIS FILE EXISTS
--------------------
`cb_book_ticket_floor` freezes a rule (80 <= close <= 200, rank by
close+conv_premium, n_hold=20) and prices the one-lot floor off it.  The panel it
reads carries a *close* per (bar, bond) and nothing else -- no volume, no amount,
no trade count.  So every "cheapness" number in this line is a number read off a
print, and nothing in the repo has ever asked whether that print was a trade.

It matters for two mechanisms that need no statistics to state:

  1. **A frozen print is permanently cheap.**  A bond whose close has not moved
     for N sessions will satisfy any "close <= X" screen forever, and will rank
     the same way on every rebalance.  The screen cannot tell "nobody wants it"
     from "nobody traded it".
  2. **A par-pinned new issue is cheap by construction.**  A bond carried at
     100.000 for its first sessions -- before it trades, or while it is suspended
     -- enters the pool at exactly par with conv_premium >= 0 and passes the 80..
     200 band trivially.

MEASURE (this face invents no data)
-----------------------------------
For every name the ticket holds, over the last WINDOW sessions ending at the
ticket's own bar:
  * `blank`   -- sessions present with an empty close;
  * `frozen`  -- session t closes equal to t-1 (the pool's own precision);
  * `run_end` -- the length of the identical-close run that ends AT the bar
                 (this is what decides whether today's print is a price);
  * `par`     -- share of the window at exactly 100.000.

UNUSABLE (frozen before the run, printed on the face)
  any of: blank at the bar; run_end >= 2; window history < 60 sessions;
  par share >= 0.80.  Each name carries the reason it was flagged.

WHAT IS *NOT* MEASURED (printed, not left to the reader)
  * no turnover, no spread, no volume -- the panel has none.  "Fresh print" is
    not "liquid": a bond can move 0.001 every day and still be unbuyable at size.
  * one bar, one screen.  Whether the pool *usually* picks stale prints is not
    answered here; the base rate at the same bar is printed beside the count so
    the reader can see how much of the finding is the pool and how much is the
    market, and the binomial tail says how little 20 names can prove.
  * no fee, no impact, no lot-grid re-solve: the sleeve arithmetic only moves
    the *count* of names, not the price of anything.
"""
import argparse
import gzip
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.path.join(ROOT, "data", "cb_panel.csv.gz")
TICKET = os.path.join(ROOT, "results", "paired_book_ticket.json")
FLOOR = os.path.join(ROOT, "results", "cb_book_ticket_floor.json")
RESULT_JSON = os.path.join(ROOT, "results", "cb_print_freshness_gate.json")

# ---- frozen before the run -------------------------------------------------
WINDOW = 250            # sessions ending at the ticket bar
MIN_HISTORY = 60        # fewer sessions than this in the window = no usable history
RUN_UNUSABLE = 2        # a run of >=2 identical closes ending at the bar is not a price
PAR_SHARE = 0.80        # share of the window at exactly 100.000 = par-pinned
EPS = 1e-6


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.basename(p)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load_panel(path=PANEL):
    """code -> {"name": str, "rows": [(date, close_str)], "bytes", "mtime"}"""
    out = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        import csv
        for r in csv.DictReader(f):
            c = r.get("code")
            if not c:
                continue
            e = out.get(c)
            if e is None:
                e = out[c] = {"name": r.get("name") or "", "rows": []}
            e["rows"].append((r.get("date") or "", r.get("close") or ""))
    for e in out.values():
        e["rows"].sort()
    st = os.stat(path)
    return {"codes": out, "bytes": st.st_size, "mtime": int(st.st_mtime)}


def measure(series, cutoff, window=WINDOW):
    """series = [(date, close_str)] sorted.  Returns the per-name measurement."""
    rows = [(d, c) for d, c in series if d <= cutoff]
    tail = rows[-window:]
    closes = [c for _, c in tail]
    vals = [_f(c) for c in closes]

    blank = sum(1 for v in vals if v is None)
    pairs = [(vals[i], vals[i - 1]) for i in range(1, len(vals))]
    cmp_pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
    frozen = sum(1 for a, b in cmp_pairs if abs(a - b) <= EPS)
    frozen_share = (frozen / len(cmp_pairs)) if cmp_pairs else None

    run_end = 0
    for i in range(len(vals) - 1, 0, -1):
        a, b = vals[i], vals[i - 1]
        if a is None or b is None:
            break
        if abs(a - b) <= EPS:
            run_end += 1
        else:
            break

    par_n = sum(1 for v in vals if v is not None and abs(v - 100.0) <= EPS)
    par_share = (par_n / len(vals)) if vals else None

    last_close = vals[-1] if vals else None
    reasons = []
    if not tail:
        reasons.append("no-row-at-bar")
    elif last_close is None:
        reasons.append("blank-at-bar")
    if run_end >= RUN_UNUSABLE:
        reasons.append("frozen-run-%d-ends-at-bar" % run_end)
    if len(tail) < MIN_HISTORY:
        reasons.append("history-%d-of-%d" % (len(tail), MIN_HISTORY))
    if par_share is not None and par_share >= PAR_SHARE and len(tail) >= 5:
        reasons.append("par-pinned-%.0f%%" % (100 * par_share))

    return {
        "bar_present": bool(tail) and tail[-1][0] == cutoff,
        "last_bar": tail[-1][0] if tail else None,
        "close": last_close,
        "one_lot_cny": None if last_close is None else round(10.0 * last_close, 2),
        "window_sessions": len(tail),
        "blanks_in_window": blank,
        "frozen_in_window": frozen,
        "comparable_pairs": len(cmp_pairs),
        "frozen_share": None if frozen_share is None else round(frozen_share, 4),
        "frozen_run_ending_at_bar": run_end,
        "par_share": None if par_share is None else round(par_share, 4),
        "usable": not reasons,
        "reasons": reasons,
    }


def _binom_tail_ge(k, n, p):
    """P(X >= k) for X ~ Binom(n, p).  Small n only; used for one printed line."""
    if p <= 0.0:
        return 1.0 if k <= 0 else 0.0
    if p >= 1.0:
        return 1.0
    return min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def build(panel_path=PANEL, ticket_path=TICKET):
    with open(ticket_path, encoding="utf-8") as f:
        ticket = json.load(f)
    cutoff = ticket.get("evidence_cutoff")
    picks = list((ticket.get("inputs") or {}).get("cb", {}).get("picks") or [])
    if not cutoff or not picks:
        return {"status": "face missing", "why": "ticket has no evidence_cutoff or no cb picks"}

    panel = load_panel(panel_path)
    codes = panel["codes"]
    per = []
    for c in picks:
        e = codes.get(c)
        if e is None:
            per.append({"code": c, "name": "", "usable": False, "reasons": ["absent-from-panel"],
                        **{k: None for k in ("last_bar", "close", "one_lot_cny", "window_sessions",
                                             "blanks_in_window", "frozen_in_window",
                                             "comparable_pairs", "frozen_share",
                                             "frozen_run_ending_at_bar", "par_share")},
                        "bar_present": False})
            continue
        m = measure(e["rows"], cutoff)
        m["code"] = c
        m["name"] = e["name"]
        per.append(m)

    unusable = [p for p in per if not p["usable"]]
    usable = [p for p in per if p["usable"]]
    n, n_bad = len(per), len(unusable)

    # universe base rate, same bar, same rules
    uni_rows = [(c, e) for c, e in codes.items() if e["rows"] and e["rows"][-1][0] == cutoff]
    uni = []
    for c, e in uni_rows:
        uni.append(measure(e["rows"], cutoff))
    base_pool = [u for u in uni if u["window_sessions"] >= MIN_HISTORY]
    base_bad = [u for u in base_pool if not u["usable"]]
    base_rate = (len(base_bad) / len(base_pool)) if base_pool else None

    observed = n_bad
    expected = None if base_rate is None else base_rate * n
    p_tail = None if base_rate is None else _binom_tail_ge(observed, n, base_rate)

    # cross-check: the one-lot rung the ticket publishes must be the dearest lot x n_hold
    rung_pub = (ticket.get("inputs") or {}).get("cb", {}).get("one_lot_floor_cny")
    lots = [p["one_lot_cny"] for p in per if p["one_lot_cny"] is not None]
    rung_here = round(max(lots) * n, 2) if lots else None
    dearest = max((p for p in per if p["one_lot_cny"] is not None),
                  key=lambda p: p["one_lot_cny"], default=None)
    rung_identity = {
        "published_cny": rung_pub,
        "recomputed_cny": rung_here,
        "dearest_code": dearest["code"] if dearest else None,
        "dearest_name": dearest["name"] if dearest else None,
        "dearest_one_lot_cny": dearest["one_lot_cny"] if dearest else None,
        "n_hold": n,
        "ok": (rung_pub is not None and rung_here is not None
               and abs(float(rung_pub) - rung_here) <= 0.01),
    }

    # sleeve arithmetic off the ticket's own ladder (no repricing)
    w_cb = float((ticket.get("split") or {}).get("w_cb") or 0.0) or None
    rungs = []
    for row in (ticket.get("ladder") or []):
        sleeve = row.get("cb_sleeve_cny")
        held = row.get("cb_names_held")
        if sleeve is None:
            continue
        per_name = (sleeve / n) if n else None
        rungs.append({
            "wallet_cny": row.get("wallet_cny"),
            "cb_sleeve_cny": sleeve,
            "cb_names_held_published": held,
            "per_name_cny": None if per_name is None else round(per_name, 2),
            "unusable_names": n_bad,
            "usable_names": len(usable),
            "yuan_in_unusable_prints_cny": None if per_name is None else round(per_name * n_bad, 2),
            "unusable_share_of_sleeve": round(n_bad / n, 4) if n else None,
            "weight_per_held_name_after_drop": round(1.0 / len(usable), 4) if usable else None,
            "weight_per_name_as_designed": round(1.0 / n, 4) if n else None,
        })

    verdict = "PICKS_CONTAIN_UNTRADEABLE_PRINTS" if n_bad else "PICKS_PRINTS_FRESH"

    out = {
        "artifact": "cb_print_freshness_gate",
        "generated": None,
        "evidence_cutoff": cutoff,
        "question": "of the twenty names the CB ticket buys, how many are trading a price at all?",
        "rules_frozen": {
            "window_sessions": WINDOW,
            "min_history": MIN_HISTORY,
            "run_ending_at_bar_unusable": RUN_UNUSABLE,
            "par_share_unusable": PAR_SHARE,
            "epsilon": EPS,
            "note": "frozen before the run; a frozen print is permanently cheap and a par-pinned "
                    "new issue is cheap by construction, so both are screened out by mechanism, "
                    "not by a fitted threshold",
        },
        "panel": {
            "path": _rel(panel_path),
            "stamp": {"bytes": panel["bytes"], "mtime": panel["mtime"]},
            "names_on_bar": len(uni),
        },
        "inputs": {
            "ticket_face": _rel(ticket_path),
            "n_picks": n,
            "w_cb": w_cb,
        },
        "picks": per,
        "unusable": [{"code": p["code"], "name": p["name"], "close": p["close"],
                      "reasons": p["reasons"]} for p in unusable],
        "counts": {
            "names": n,
            "usable": len(usable),
            "unusable": n_bad,
            "unusable_share": round(n_bad / n, 4) if n else None,
        },
        "base_rate": {
            "universe_on_bar": len(uni),
            "universe_with_history": len(base_pool),
            "universe_unusable": len(base_bad),
            "rate": None if base_rate is None else round(base_rate, 4),
            "expected_in_20": None if expected is None else round(expected, 2),
            "observed": observed,
            "binom_tail_p": None if p_tail is None else round(p_tail, 4),
            "reading": "the tail is printed so nobody has to believe a story about it; with "
                       "twenty names it can suggest but not establish that the screen "
                       "over-selects stale prints",
        },
        "rung_identity": rung_identity,
        "sleeve": rungs,
        "verdict": verdict,
        "honest_limits": [
            "the panel carries no volume, amount or trade count: 'fresh print' is not 'liquid'",
            "one bar, one screen -- the base rate at the same bar is the only control here",
            "no fee, no impact, no lot-grid re-solve; the sleeve rows move only the count of names",
            "dropping names does not change the published one-lot rung unless the dearest name is dropped",
        ],
    }
    if not usable:
        out["status"] = "NO_USABLE_NAMES"
    return out


def _headline(out):
    c = out["counts"]
    return ("bar %s | %d picks | usable %d | unusable %d (%s) | base rate %s | %s"
            % (out["evidence_cutoff"], c["names"], c["usable"], c["unusable"],
               ", ".join("%s:%s" % (u["code"], "/".join(u["reasons"])) for u in out["unusable"]) or "-",
               out["base_rate"]["rate"], out["verdict"]))


def check():
    """cheap drift check: recompute the measurable part and compare to the published face."""
    if not os.path.exists(RESULT_JSON):
        print("STALE face missing -> %s" % os.path.relpath(RESULT_JSON, ROOT))
        return 3
    with open(RESULT_JSON, encoding="utf-8") as f:
        pub = json.load(f)
    if not os.path.exists(TICKET) or not os.path.exists(PANEL):
        print("STALE input face missing -> ticket or panel absent")
        return 3
    fresh = build()
    problems = []
    st = os.stat(PANEL)
    if (pub.get("panel") or {}).get("stamp") != {"bytes": st.st_size, "mtime": int(st.st_mtime)}:
        problems.append("STALE panel bytes/mtime moved since the face was written")
    if pub.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        problems.append("STALE ticket bar moved: %s -> %s"
                        % (pub.get("evidence_cutoff"), fresh.get("evidence_cutoff")))
    if [p["code"] for p in pub.get("picks") or []] != [p["code"] for p in fresh.get("picks") or []]:
        problems.append("STALE ticket picks moved")
    pub_bad = sorted(u["code"] for u in pub.get("unusable") or [])
    new_bad = sorted(u["code"] for u in fresh.get("unusable") or [])
    if pub_bad != new_bad:
        problems.append("STALE unusable set moved: %s -> %s" % (pub_bad, new_bad))
    if pub.get("counts") != fresh.get("counts"):
        problems.append("STALE counts disagree with a recomputation on disk")
    if problems:
        for p in problems:
            print(p)
        return 3
    print("cb_print_freshness_gate check rc0: face matches the panel and the ticket on disk "
          "(%d picks, %d unusable)" % (len(fresh["picks"]), fresh["counts"]["unusable"]))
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

    # 1 fresh series is usable
    fresh = [100.0 + 0.1 * i for i in range(70)]
    m = measure(series(fresh), bar)
    want(m["usable"] and m["frozen_run_ending_at_bar"] == 0, "a clean series must be usable")

    # 2 a frozen run ending at the bar is unusable and says so
    froz = [100.0 + 0.1 * i for i in range(65)] + [106.4] * 5
    m = measure(series(froz), bar)
    want((not m["usable"]) and any(r.startswith("frozen-run") for r in m["reasons"]),
         "a frozen run ending at the bar must be flagged")

    # 3 one repeated close that does NOT end at the bar is not flagged by the run rule
    mid = [100.0] * 2 + [100.0 + 0.1 * i for i in range(1, 69)]
    m = measure(series(mid), bar)
    want(m["usable"], "an old frozen pair must not be flagged as a run ending at the bar")

    # 4 blank at the bar
    bl = [100.0 + 0.1 * i for i in range(69)] + [None]
    m = measure(series(bl), bar)
    want((not m["usable"]) and "blank-at-bar" in m["reasons"], "a blank at the bar must be flagged")

    # 5 par-pinned new issue
    par = [100.0] * 12
    m = measure(series(par), bar)
    want((not m["usable"]) and any(r.startswith("par-pinned") for r in m["reasons"]),
         "a par-pinned series must be flagged")

    # 6 short history
    sh = [110.0 + 0.01 * i for i in range(20)]
    m = measure(series(sh), bar)
    want((not m["usable"]) and any(r.startswith("history-") for r in m["reasons"]),
         "short history must be flagged")

    # 7 one lot is ten bonds at the close
    m = measure(series([111.111] * 1 + [111.111 + 0.001 * i for i in range(1, 70)]), bar)
    want(abs(m["one_lot_cny"] - 1111.8) <= 0.02, "one lot must be ten bonds at the close")

    # 8 binomial tail is a tail, not a number
    want(_binom_tail_ge(0, 20, 0.1) == 1.0, "P(X>=0) must be 1")
    want(abs(_binom_tail_ge(2, 20, 0.019) - 0.062) < 0.02, "P(X>=2|20,1.9%) ~ 0.06")
    want(_binom_tail_ge(15, 20, 0.5) < 0.05, "tail must shrink with k")

    # 9 the build reads a ticket and reports counts that add up
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "panel.csv.gz")
        with gzip.open(pp, "wt", encoding="utf-8") as f:
            f.write("date,code,close,conv_value,pure_bond_value,conv_premium,pure_bond_premium,swap_price,name\n")
            for i in range(1, 71):
                d = _day(i)
                f.write("%s,AAA,%.3f,0,0,1,0,,a\n" % (d, 105.0 + 0.1 * i))
                f.write("%s,BBB,%.3f,0,0,1,0,,b\n" % (d, 100.0))
        tp = os.path.join(td, "ticket.json")
        with open(tp, "w", encoding="utf-8") as f:
            json.dump({"evidence_cutoff": _day(70),
                       "inputs": {"cb": {"picks": ["AAA", "BBB"], "one_lot_floor_cny": None}},
                       "split": {"w_cb": 0.3},
                       "ladder": [{"wallet_cny": 100000.0, "cb_sleeve_cny": 30000.0, "cb_names_held": 2}]},
                      f)
        out = build(panel_path=pp, ticket_path=tp)
        want(out["counts"]["names"] == 2, "two picks must be read")
        want(out["counts"]["usable"] == 1 and out["counts"]["unusable"] == 1,
             "AAA fresh / BBB par-pinned -> one usable one not")
        want(out["sleeve"][0]["yuan_in_unusable_prints_cny"] == 15000.0,
             "half the sleeve must be priced into the unusable print")
        want(out["verdict"] == "PICKS_CONTAIN_UNTRADEABLE_PRINTS", "verdict must follow the count")

        # 10 rung identity: dearest lot x n_hold
        want(out["rung_identity"]["recomputed_cny"] is not None, "rung must be recomputed")

        # 11 a missing name is unusable, never silently dropped
        with open(tp, "w", encoding="utf-8") as f:
            json.dump({"evidence_cutoff": _day(70),
                       "inputs": {"cb": {"picks": ["AAA", "ZZZ"]}},
                       "split": {"w_cb": 0.3}, "ladder": []}, f)
        out2 = build(panel_path=pp, ticket_path=tp)
        want(any(u["code"] == "ZZZ" for u in out2["unusable"]), "a name absent from the panel must be flagged")

    print("cb_print_freshness_gate selftest %d/%d" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="cheap drift check against the published face")
    ap.add_argument("--selftest", action="store_true", help="offline assertions, no repo data read")
    ap.add_argument("--quiet", action="store_true", help="write the face, print one line")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.check:
        return check()

    import datetime as dt
    out = build()
    if out.get("status") == "face missing":
        print("%s: %s" % (out.get("status"), out.get("why")))
        return 3
    out["generated"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(RESULT_JSON), exist_ok=True)
    tmp = RESULT_JSON + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, RESULT_JSON)

    c = out["counts"]
    print("bar %s | %d picks | usable %d | unusable %d | %s"
          % (out["evidence_cutoff"], c["names"], c["usable"], c["unusable"], out["verdict"]))
    for u in out["unusable"]:
        print("  unusable %s %s close=%s <- %s"
              % (u["code"], u["name"], u["close"], "; ".join(u["reasons"])))
    b = out["base_rate"]
    print("base rate on the same bar: %s of %d names with history (%s expected in %d, observed %d, p=%.3f)"
          % (b["universe_unusable"], b["universe_with_history"], b["expected_in_20"],
             c["names"], b["observed"], b["binom_tail_p"]))
    r = out["rung_identity"]
    print("one-lot rung: published %s vs recomputed %s (dearest %s %s x %d) -> %s"
          % (r["published_cny"], r["recomputed_cny"], r["dearest_code"], r["dearest_name"],
             r["n_hold"], "OK" if r["ok"] else "MISMATCH"))
    for row in out["sleeve"]:
        print("  at %s CNY: sleeve %s -> %s per name, %s sits in unusable prints"
              % (row["wallet_cny"], row["cb_sleeve_cny"], row["per_name_cny"],
                 row["yuan_in_unusable_prints_cny"]))
    print("wrote %s" % os.path.relpath(RESULT_JSON, ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
