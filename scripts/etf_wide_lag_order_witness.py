# -*- coding: utf-8 -*-
"""etf_wide_lag_order_witness.py -- can the panel-lag red outlive its own healer?

WHY (r2906, 2027-01-01): the S6 chain's `cal_audit` leg (LEGS index 8) returned
rc1 panel_gap -- "the maintained panel is behind the market by 4 official day(s):
2026-12-28..2026-12-31", coverage 0.028 -- and `lane_source_truth` (index 11)
returned rc3. The two legs that actually fill that panel (`update_etf_wide_quote`
index 128, `update_etf_wide` index 129) stand ~120 legs LATER in the same pass.
A reader that runs before its writer can only report the pre-heal state, and
because no leg re-checks the audit after the writer, that red stands for the rest
of the pass even when the writer fills every missing bar (the r2766 family:
a reader must be ranked after its producer).

This witness answers that question with numbers, read-only, zero network, and
reuses the audit's own ruler (`scripts.exchange_calendar_audit.audit`) instead of
re-implementing the verdict. It does NOT re-litigate panel_gap; it adds the one
fact the audit cannot see: where the reader and the writer sit in the chain.

Verdicts:
  CALENDAR_CANNOT_JUDGE   the official calendar cannot name the due bar (r2818) --
                          the lag red is not about the panel
  NO_GAP                  the panel is in sync / only source-lag: nothing to explain
  READER_BEFORE_WRITER    panel_gap AND at least one reader runs before every
                          writer of the audited panel -> the red describes the
                          state before the writer had its turn; the chain owes a
                          post-writer recheck (r2903/r2904 after-writer leg pattern)
  WRITER_BEFORE_READER    panel_gap AND all readers run after the writers -> the
                          writer itself failed or has not run; the red is real

Usage:
  python scripts/etf_wide_lag_order_witness.py run
  python scripts/etf_wide_lag_order_witness.py selftest
"""
import argparse
import ast
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import scripts.exchange_calendar_audit as E

CHAIN_SRC = os.path.join(ROOT, "Tools", "s6_chain_bmc.py")
OUT_PATH = os.path.join(ROOT, "results", "etf_wide_lag_order_witness.json")
RECEIPT = os.path.join(ROOT, "results", "etf_wide_update_status.json")

READER_LEGS = ("cal_audit", "lane_source_truth")
# r2906: the CORE-48 writer (update_daily, index 7) runs BEFORE the readers by
# design and its own 48 files are at the expected bar. It must not excuse the
# WIDE writer, which fills the other ~1,670 files of the same folder and stands
# ~120 legs later. Only the writers that own the audited cohort count.
WIDE_WRITER_LEGS = ("update_etf_wide_quote", "update_etf_wide")
CORE_WRITER_LEGS = ("update_daily",)
WRITER_LEGS = WIDE_WRITER_LEGS


def parse_leg_names(path=CHAIN_SRC):
    """Ordered leg names from Tools/s6_chain_bmc.py, read by ast (no import, no run).

    r1737: importing or running the chain module must never be a side door to a
    582-leg burn, so the order is read as data, not by executing the module.
    """
    with io.open(path, "r", encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "LEGS":
                    legs = ast.literal_eval(node.value)
                    # entries are (name, argv) or (name, argv, timeout) -- r2906
                    return [e[0] for e in legs if isinstance(e, (list, tuple)) and e]
    raise ValueError("LEGS not found in %s" % path)


def leg_positions(leg_names, wanted):
    out = {}
    for w in wanted:
        out[w] = leg_names.index(w) if w in leg_names else None
    return out


def read_receipt(path=RECEIPT):
    try:
        with io.open(path, "r", encoding="utf-8-sig") as f:
            d = json.load(f)
        return {k: d.get(k) for k in ("ts", "status", "panel_cutoff", "expected",
                                      "detail")}
    except Exception as e:                                   # noqa: BLE0
        return {"error": str(e)}


def witness(days, tails, now, leg_names, stale_scope=None, receipt=None):
    """Pure: inputs in, verdict out. No disk writes, no clock read."""
    audit = E.audit(days, tails, now, stale_scope=stale_scope or {})
    verdict = audit.get("verdict")
    exp = audit.get("expected_last_official_day")
    missing = audit.get("missing_official_days") or []
    pos = leg_positions(leg_names, READER_LEGS + WIDE_WRITER_LEGS + CORE_WRITER_LEGS)
    readers = [pos[r] for r in READER_LEGS if pos.get(r) is not None]
    panel = audit.get("panel") or {}
    n_active = panel.get("n_active") or len(tails)
    # the audited cohort decides WHICH writer owns it (r2906: the core-48 writer
    # running earlier must not excuse the wide writer that owns the rest)
    owner_legs = WIDE_WRITER_LEGS if n_active >= 100 else CORE_WRITER_LEGS
    writers = [pos[w] for w in owner_legs if pos.get(w) is not None]
    fresh = sum(1 for t in tails.values() if exp and t >= exp)
    doc = {
        "as_of": now.isoformat(),
        "expected_last_official_day": exp,
        "audit_verdict": verdict,
        "missing_official_days": missing,
        "missing_n": len(missing),
        "panel": {
            "n_symbols": panel.get("n_symbols", len(tails)),
            "n_active": panel.get("n_active"),
            "cutoff_max": panel.get("cutoff_max"),
            "at_expected": fresh,
            "behind_n": len(tails) - fresh,
        },
        "order": pos,
        "writer_receipt": receipt or {},
    }
    if verdict == "calendar_too_short":
        doc["verdict"] = "CALENDAR_CANNOT_JUDGE"
        doc["detail"] = ("the official calendar cannot name the due bar -- "
                         "the lag red is not about the panel")
        return doc
    if verdict != "panel_gap":
        doc["verdict"] = "NO_GAP"
        doc["detail"] = "audit verdict is %r -- nothing for the chain order to explain" % verdict
        return doc
    if not readers or not writers:
        doc["verdict"] = "ORDER_UNKNOWN"
        doc["detail"] = "reader or writer leg missing from the chain LEGS list"
        return doc
    if max(readers) < min(writers):
        doc["verdict"] = "READER_BEFORE_WRITER"
        doc["detail"] = (
            "panel_gap with %d official day(s) missing; the lag reader(s) run at "
            "LEGS index %s, the wide-panel writer(s) at %s -- the red is the "
            "pre-heal state of the same pass and nothing re-checks it after the "
            "writer" % (len(missing), readers, writers))
        return doc
    doc["verdict"] = "WRITER_BEFORE_READER"
    doc["detail"] = ("panel_gap with the writer(s) at %s already ahead of the "
                     "reader(s) at %s -- the writer itself failed or has not run"
                     % (writers, readers))
    return doc


def run(now=None):
    now = now or dt.datetime.now()
    days = E.load_calendar()
    tails = E.panel_tails()
    scope, _info = E.declared_stale_scope()
    leg_names = parse_leg_names()
    doc = witness(days, tails, now, leg_names, stale_scope=scope,
                  receipt=read_receipt())
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    tmp = OUT_PATH + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT_PATH)
    print("LAG_ORDER_WITNESS %s | verdict=%s | missing=%d | order=%s"
          % (doc["as_of"], doc["verdict"], doc["missing_n"], doc["order"]))
    print("  " + doc["detail"])
    return doc


def selftest():
    """Hermetic legs: no network, no repo panel read."""
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and bool(cond)

    now = dt.datetime(2027, 1, 1, 22, 0)
    days = ["2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29",
            "2026-12-30", "2026-12-31", "2027-01-04"]

    legs = ["pre", "cal_audit", "mid", "lane_source_truth", "pre2", "update_daily",
            "mid2", "update_etf_wide_quote", "update_etf_wide", "tail"]
    # a wide cohort needs >=100 symbols to be read as the wide panel (the folder
    # holds ~1,725 files; the core-48 writer owns 48 of them)
    tails_gap = {}
    for i in range(117):
        tails_gap["s%03d" % i] = "2026-12-25"
    for i in range(3):
        tails_gap["c%03d" % i] = "2026-12-31"
    d1 = witness(days, tails_gap, now, legs)
    check("wide cohort, reader before writer -> READER_BEFORE_WRITER",
          d1["verdict"] == "READER_BEFORE_WRITER" and d1["missing_n"] == 4)
    check("update_daily at index 5 does not excuse the wide writer at 8",
          d1["order"]["update_daily"] == 5 and d1["order"]["update_etf_wide"] == 8
          and d1["verdict"] != "WRITER_BEFORE_READER")
    check("order recorded with exact indices",
          d1["order"]["cal_audit"] == 1 and d1["order"]["update_etf_wide"] == 8)

    legs_swapped = ["update_daily", "update_etf_wide_quote", "update_etf_wide",
                    "cal_audit", "lane_source_truth"]
    d2 = witness(days, tails_gap, now, legs_swapped)
    check("writer before reader -> WRITER_BEFORE_READER",
          d2["verdict"] == "WRITER_BEFORE_READER")

    tails_ok = {k: "2026-12-31" for k in tails_gap}
    d3 = witness(days, tails_ok, now, legs)
    check("panel at expected -> NO_GAP",
          d3["verdict"] == "NO_GAP" and d3["missing_n"] == 0
          and d3["panel"]["at_expected"] == len(tails_ok))

    short_cal = ["2026-12-24", "2026-12-25"]
    d4 = witness(short_cal, tails_gap, now, legs)
    check("calendar cannot judge -> CALENDAR_CANNOT_JUDGE",
          d4["verdict"] == "CALENDAR_CANNOT_JUDGE")

    d5 = witness(days, tails_gap, now, ["cal_audit", "lane_source_truth"])
    check("no writer leg in the chain -> ORDER_UNKNOWN",
          d5["verdict"] == "ORDER_UNKNOWN")

    # parse_leg_names must read the real chain source without executing it
    try:
        names = parse_leg_names()
        good = (isinstance(names, list) and len(names) > 100
                and "cal_audit" in names and "update_etf_wide" in names
                and names.index("cal_audit") < names.index("update_etf_wide"))
    except Exception:
        good = False
    check("chain LEGS parsed by ast (no import) and reader precedes writer", good)

    print("SELFTEST %s" % ("ALL PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "selftest"])
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
