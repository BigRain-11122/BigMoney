"""Which holdings grew, and by how much, when the paper ledger rewrote a bar it had printed.

Why this face exists. `results/paper_ledger_restatement.json` established that five of
six paper traders had a bar reprinted in place on 2026-11-28 (same cutoff 2026-11-27, no
bar advance) and that every reader gap closes against that restatement to the cent.  It
also reported the *pocket* -- which side of the balance sheet moved -- and stopped there,
because the paper books carry no trade tape.  `POSITIONS_AND_CASH` leaves the reader with
the only question that matters: did the book buy something new, or did an existing holding
change size?

Reading the two printings side by side answers that mechanically, and the answer is not a
new fill:

    COMPOSITE-CE-02   159920  45,583.72 -> 91,167.43 shares  (x2.0000, cost unchanged)
    ENGULF-CE-01      512980  66,577.90 -> 133,155.79        (x2.0000, cost unchanged)
    VOLATILITY-CE-01  510050  17,325.02 -> 34,650.03         (x2.0000, cost unchanged)

A quantity that doubles while the average cost stays identical is not two purchases -- two
purchases at different prices move the average.  It is the same entry printed at twice the
size, and the size it lands on is the size the rest of the book already carries: every
untouched holding in COMPOSITE-CE-02 costs 118,700 CNY and every untouched holding in
VOLATILITY-CE-01 costs 100,000 CNY.  The reprinted holdings are exactly those numbers.  So
the first printing carried half slots, the second printing carries full slots, and nothing
on the ledger says which one a reader is looking at.

What this face answers, per (trader, cutoff) pair with more than one printing:
  1. which symbols changed size, by what multiple, and whether average cost moved;
  2. whether the new size lands on the book's own slot (the modal holding cost of that
     same printing) -- the difference between "topped up to a full slot" and "resized to
     something nobody can name";
  3. which holdings are *still* below the slot in the printing that stands today;
  4. what the restatement did to equity and to positions value.

Rows it cannot attribute are reported as unmeasured, never as zero or as stable.

Usage:
    python scripts/paper_slot_restatement_audit.py run
    python scripts/paper_slot_restatement_audit.py check
    python scripts/paper_slot_restatement_audit.py selftest

Read-only with respect to the books: reads the ledger through `git show` and the working
tree, writes only this face's own JSON and markdown.  No ledger, marks, registration or
engine file is touched.
"""
import argparse
import datetime
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAPER_GLOB = os.path.join(ROOT, "results", "paper", "*_paper.json")
OUT_JSON = os.path.join(ROOT, "results", "paper_slot_restatement_audit.json")
OUT_MD = os.path.join(ROOT, "research", "PAPER_SLOT_RESTATEMENT.md")

SCAN_COMMITS = 20         # per file; covers the paper window's churn
RATIO_TOL = 0.01          # a "clean multiple" must land inside 1%
COST_TOL = 1e-6           # average cost is printed to 3dp; anything above this moved
SLOT_TOL = 0.005          # a holding is "on the slot" within 0.5% of the modal cost
CENT = 0.01


# ------------------------------------------------------------------ io / git
def _git(args):
    try:
        r = subprocess.run(["git"] + args, cwd=ROOT, capture_output=True)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def _relpath(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _load_json_text(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def load_printings(path):
    """Every printing of this book we can still read, oldest first.

    A printing is keyed by (cutoff, updated): the ledger's own two stamps.  The same
    cutoff written twice is exactly the event this face is about; a new cutoff is just a
    new bar and is grouped separately.  Returns (printings, reason_unmeasured).
    """
    rel = _relpath(path)
    seen = {}

    shas = _git(["log", "-n", str(SCAN_COMMITS), "--format=%H", "--", rel])
    if shas is None:
        return [], "git history unreadable"
    for sha in [s for s in shas.decode("ascii", "replace").split() if s]:
        obj = _load_json_text(_git(["show", "%s:%s" % (sha, rel)]) or b"")
        if not obj:
            continue
        key = (obj.get("cutoff"), obj.get("updated"))
        seen.setdefault(key, obj)

    if os.path.exists(path):
        with open(path, "rb") as fh:
            obj = _load_json_text(fh.read())
        if obj:
            key = (obj.get("cutoff"), obj.get("updated"))
            # the worktree printing replaces any committed copy of the same stamps
            seen[key] = obj

    if not seen:
        return [], "no readable printing"
    return sorted(seen.values(), key=lambda d: (str(d.get("cutoff")),
                                                str(d.get("updated")))), None


# ------------------------------------------------------------------ arithmetic
def holdings(book):
    """symbol -> (quantity, cost_price, cost_value).  Skips rows we cannot price."""
    out = {}
    for p in book.get("open_positions") or []:
        sym, q, px = p.get("symbol"), p.get("quantity"), p.get("cost_price")
        if not sym or q is None or px is None:
            continue
        out[sym] = (float(q), float(px), float(q) * float(px))
    return out


def modal_cost_value(hold):
    """The book's own slot: the holding cost that most of its names land on.

    A book where every name sits on a different size has no slot, and we say so rather
    than picking one (a made-up anchor would make every row look measured).
    """
    buckets = {}
    for _sym, (_q, _px, cv) in hold.items():
        if cv <= 0:
            continue
        buckets.setdefault(round(cv, 2), 0)
        buckets[round(cv, 2)] += 1
    if not buckets:
        return None, 0
    best = sorted(buckets.items(), key=lambda kv: (-kv[1], -kv[0]))[0]
    if best[1] < 2:            # no two names agree -> no slot to talk about
        return None, best[1]
    return best[0], best[1]


def on_slot(cv, slot):
    if not slot or cv <= 0:
        return None
    return abs(cv / slot - 1.0) <= SLOT_TOL


def classify_change(old, new, slot_new):
    """One (symbol, printing pair) verdict.  Order matters: cost first, then multiple."""
    if old is None:
        return "ADDED"
    if new is None:
        return "REMOVED"
    q_old, px_old, cv_old = old
    q_new, px_new, cv_new = new
    if abs(px_new - px_old) > COST_TOL:
        return "REPRICED"
    if q_old <= 0 or q_new <= 0:
        return "RESIZED_OTHER"
    ratio = q_new / q_old
    if abs(ratio - 1.0) <= RATIO_TOL:
        return "UNCHANGED"
    for k in (2.0, 3.0, 4.0):
        if abs(ratio - k) <= RATIO_TOL:
            return ("TOPPED_UP_TO_FULL_SLOT" if on_slot(cv_new, slot_new)
                    else "TOPPED_UP_TO_ODD_SIZE")
    for k in (0.5, 1.0 / 3.0, 0.25):
        if abs(ratio - k) <= RATIO_TOL:
            return "CUT_DOWN"
    return "RESIZED_OTHER"


def compare_printings(old_book, new_book):
    old_h, new_h = holdings(old_book), holdings(new_book)
    slot_new, n_slot = modal_cost_value(new_h)
    rows, changed = [], []
    for sym in sorted(set(old_h) | set(new_h)):
        verdict = classify_change(old_h.get(sym), new_h.get(sym), slot_new)
        if verdict == "UNCHANGED":
            continue
        rows.append({
            "symbol": sym, "verdict": verdict,
            "qty_old": (old_h.get(sym) or (None,))[0],
            "qty_new": (new_h.get(sym) or (None,))[0],
            "cost_old": (old_h.get(sym) or (None, None))[1],
            "cost_new": (new_h.get(sym) or (None, None))[1],
            "cost_value_old": (old_h.get(sym) or (None, None, None))[2],
            "cost_value_new": (new_h.get(sym) or (None, None, None))[2],
            "multiple": (round((new_h[sym][0] / old_h[sym][0]), 6)
                         if sym in new_h and sym in old_h and old_h[sym][0] else None),
            "lands_on_slot": on_slot((new_h.get(sym) or (0, 0, 0))[2], slot_new),
        })
        changed.append(verdict)

    below = []
    for sym, (_q, _px, cv) in sorted(new_h.items()):
        if slot_new and cv > 0 and cv < slot_new * (1 - SLOT_TOL):
            below.append({"symbol": sym, "cost_value": round(cv, 2),
                          "share_of_slot": round(cv / slot_new, 4)})

    cap_old, cap_new = old_book.get("capital") or {}, new_book.get("capital") or {}
    return {
        "cutoff": new_book.get("cutoff"),
        "old_stamp": old_book.get("updated"),
        "new_stamp": new_book.get("updated"),
        "slot_cost_value": slot_new,
        "n_names_on_slot": n_slot,
        "rows": rows,
        "below_slot_today": below,
        "equity_change": _delta(cap_old.get("equity_cny"), cap_new.get("equity_cny")),
        "positions_value_change": _delta(cap_old.get("positions_value_cny"),
                                         cap_new.get("positions_value_cny")),
        "verdict": _pair_verdict(changed),
    }


def _delta(a, b):
    if a is None or b is None:
        return None
    return round(float(b) - float(a), 2)


def _pair_verdict(changed):
    if any(v == "TOPPED_UP_TO_FULL_SLOT" for v in changed):
        return "HALF_SLOTS_WERE_FILLED_IN"
    if any(v == "TOPPED_UP_TO_ODD_SIZE" for v in changed):
        return "SIZE_CHANGED_TO_UNNAMED_SLOT"
    if any(v in ("REPRICED", "CUT_DOWN", "RESIZED_OTHER", "ADDED", "REMOVED")
           for v in changed):
        return "POSITIONS_RESHAPED"
    return "POSITIONS_STABLE"


# ------------------------------------------------------------------ face
def latest_printing(path):
    """The printing a reader sees today: the newest cutoff, its newest stamp."""
    printings, _why = load_printings(path)
    if not printings:
        return None
    last_cutoff = max(str(b.get("cutoff")) for b in printings)
    group = [b for b in printings if str(b.get("cutoff")) == last_cutoff]
    return group[-1]


def run():
    traders, unmeasured = [], []
    for path in sorted(glob.glob(PAPER_GLOB)):
        tid = os.path.basename(path)[:-len("_paper.json")]
        printings, why = load_printings(path)
        if not printings:
            unmeasured.append({"trader": tid, "why": why})
            continue

        by_cutoff = {}
        for b in printings:
            by_cutoff.setdefault(b.get("cutoff"), []).append(b)

        pairs = []
        for cutoff in sorted(by_cutoff):
            group = by_cutoff[cutoff]
            for old, new in zip(group, group[1:]):
                pairs.append(compare_printings(old, new))

        if not pairs:
            unmeasured.append({"trader": tid,
                               "why": "single printing per cutoff (no rewrite to read)"})
            continue

        # the slot each cutoff's *final* printing was on -- the size the book moves in
        slot_history = []
        for cutoff in sorted(by_cutoff):
            last = by_cutoff[cutoff][-1]
            slot, n_names = modal_cost_value(holdings(last))
            slot_history.append({"cutoff": cutoff, "stamp": last.get("updated"),
                                 "slot_cost_value": slot, "n_names_on_slot": n_names})

        # what still sits below the slot in the printing that stands today
        today = latest_printing(path)
        below_today = []
        if today:
            hold_today = holdings(today)
            slot_today, _n = modal_cost_value(hold_today)
            if slot_today:
                for sym, (_q, _px, cv) in sorted(hold_today.items()):
                    if 0 < cv < slot_today * (1 - SLOT_TOL):
                        below_today.append({
                            "symbol": sym, "cost_value": round(cv, 2),
                            "share_of_slot": round(cv / slot_today, 4),
                            "cutoff": today.get("cutoff")})

        traders.append({
            "trader": tid,
            "n_printings": len(printings),
            "cutoffs_with_rewrite": sorted({p["cutoff"] for p in pairs}),
            "pairs": pairs,
            "slot_history": slot_history,
            "below_slot_today": below_today,
            "verdict": _trader_verdict(pairs),
        })

    rows_all = [r for t in traders for p in t["pairs"] for r in p["rows"]]
    toppup = [r for r in rows_all if r["verdict"] == "TOPPED_UP_TO_FULL_SLOT"]
    below = [dict(r, trader=t["trader"])
             for t in traders for r in t["below_slot_today"]]

    slot_moves = []
    for t in traders:
        hist = t["slot_history"]
        vals = [(h["cutoff"], h["slot_cost_value"]) for h in hist
                if h["slot_cost_value"] is not None]
        if len(vals) >= 2 and abs(vals[-1][1] / (vals[0][1] or 1) - 1) > SLOT_TOL:
            slot_moves.append({"trader": t["trader"], "first": vals[0], "last": vals[-1],
                               "multiple": round(vals[-1][1] / vals[0][1], 4)})

    verdict = ("HALF_SLOTS_WERE_FILLED_IN" if toppup else
               "POSITIONS_RESHAPED" if any(r["verdict"] != "UNCHANGED" for r in rows_all)
               else "POSITIONS_STABLE")

    cutoffs = sorted({p["cutoff"] for t in traders for p in t["pairs"] if p["cutoff"]})
    return {
        "face": "paper_slot_restatement_audit",
        "why": ("the restatement audit names the pocket; this face names the size change "
                "-- which holdings doubled at constant average cost, and whether the new "
                "size is the slot the rest of the book already carries"),
        "evidence_cutoff": cutoffs[-1] if cutoffs else None,
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "verdict": verdict,
        "n_traders_measured": len(traders),
        "n_traders_unmeasured": len(unmeasured),
        "n_rows_changed": len(rows_all),
        "n_topped_up_to_full_slot": len(toppup),
        "topped_up_total_cost_cny": round(sum(
            (r["cost_value_new"] or 0) - (r["cost_value_old"] or 0) for r in toppup), 2),
        "slot_moves": slot_moves,
        "still_below_slot_today": below,
        "traders": traders,
        "unmeasured": unmeasured,
        "boundary": [
            "A doubled quantity at unchanged average cost is one entry printed at a "
            "different size; two separate buys at different prices would move the average "
            "cost and read REPRICED.",
            "This face cannot say why the size changed (PARTIAL_FILL topped up vs a lost "
            "fill vs a scale factor): the paper books carry no trade tape. What it can say "
            "is which size each printing was on.",
            "A book whose names all sit on different sizes has no slot; those rows read "
            "lands_on_slot=null rather than being called off-slot.",
            "Read-only: no ledger, marks, engine, registration or reader face is written.",
        ],
    }


def _trader_verdict(pairs):
    vs = [p["verdict"] for p in pairs]
    for want in ("HALF_SLOTS_WERE_FILLED_IN", "SIZE_CHANGED_TO_UNNAMED_SLOT",
                 "POSITIONS_RESHAPED"):
        if want in vs:
            return want
    return "POSITIONS_STABLE"


# ------------------------------------------------------------------ markdown
def render_md(face):
    L = []
    L.append("# Did the paper ledger change the *size* of its holdings when it reprinted a bar?")
    L.append("")
    L.append("GENERATED-PROBE `%s` | evidence cutoff `%s`"
             % (face["generated"], face["evidence_cutoff"]))
    L.append("")
    L.append("**verdict: `%s`**" % face["verdict"])
    L.append("")
    L.append("%d of %d measured books carry a size change; %d holding(s) were topped up to "
             "the book's own slot (+%.2f CNY of cost), %d book(s) unmeasured."
             % (sum(1 for t in face["traders"] if t["verdict"] != "POSITIONS_STABLE"),
                face["n_traders_measured"], face["n_topped_up_to_full_slot"],
                face["topped_up_total_cost_cny"], face["n_traders_unmeasured"]))
    L.append("")
    L.append("A `POSITIONS_STABLE` row means the *holdings* kept their size on that reprint; "
             "it does not mean the equity line was untouched. The cash-only restatements "
             "are in `research/PAPER_LEDGER_RESTATEMENT.md` -- read the two faces together.")
    L.append("")
    if face["slot_moves"]:
        L.append("## The book's own slot moved")
        L.append("")
        L.append("| trader | first cutoff | slot then (CNY) | last cutoff | slot now (CNY) |"
                 " multiple |")
        L.append("|---|---|---|---|---|---|")
        for m in face["slot_moves"]:
            L.append("| %s | %s | %.2f | %s | %.2f | x%.4f |" % (
                m["trader"], m["first"][0], m["first"][1], m["last"][0], m["last"][1],
                m["multiple"]))
        L.append("")
        L.append("Every holding in such a book is quoted in the *new* slot after the "
                 "reprint; a paper return measured before it was measured on half the "
                 "position size.")
        L.append("")
    L.append("## Bars that were printed twice (holdings side)")
    L.append("")
    L.append("| trader | cutoff | old stamp | new stamp | slot (CNY) | names on slot |"
             " equity d | positions d | verdict |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for t in face["traders"]:
        for p in t["pairs"]:
            if p["verdict"] == "POSITIONS_STABLE" and not p["equity_change"]:
                continue
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | `%s` |" % (
                t["trader"], p["cutoff"], p["old_stamp"], p["new_stamp"],
                ("%.2f" % p["slot_cost_value"]) if p["slot_cost_value"] else "none",
                p["n_names_on_slot"], p["equity_change"], p["positions_value_change"],
                p["verdict"]))
    n_hidden = sum(1 for t in face["traders"] for p in t["pairs"]
                   if p["verdict"] == "POSITIONS_STABLE" and not p["equity_change"])
    if n_hidden:
        L.append("")
        L.append("_%d further reprint(s) left both holdings and equity untouched and are "
                 "not listed._" % n_hidden)
    L.append("")
    L.append("## Every holding that changed size")
    L.append("")
    L.append("| trader | cutoff | symbol | shares old | shares new | multiple |"
             " avg cost | cost old | cost new | lands on slot | verdict |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for t in face["traders"]:
        for p in t["pairs"]:
            for r in p["rows"]:
                L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | `%s` |" % (
                    t["trader"], p["cutoff"], r["symbol"],
                    _f(r["qty_old"]), _f(r["qty_new"]), _f(r["multiple"], 4),
                    _f(r["cost_new"] if r["cost_new"] is not None else r["cost_old"], 4),
                    _f(r["cost_value_old"], 2), _f(r["cost_value_new"], 2),
                    r["lands_on_slot"], r["verdict"]))
    L.append("")
    L.append("## Holdings still below the slot in the printing that stands today")
    L.append("")
    if face["still_below_slot_today"]:
        L.append("| trader | symbol | cost value | share of slot |")
        L.append("|---|---|---|---|")
        for r in face["still_below_slot_today"]:
            L.append("| %s | %s | %.2f | %.4f |" % (r["trader"], r["symbol"],
                                                    r["cost_value"], r["share_of_slot"]))
    else:
        L.append("_none -- every holding that survives is on the slot_")
    L.append("")
    if face["unmeasured"]:
        L.append("## Unmeasured (never read as stable)")
        L.append("")
        L.append("| trader | why |")
        L.append("|---|---|")
        for u in face["unmeasured"]:
            L.append("| %s | %s |" % (u["trader"], u["why"]))
        L.append("")
    L.append("## Boundary")
    L.append("")
    for b in face["boundary"]:
        L.append("- %s" % b)
    L.append("")
    return "\n".join(L)


def _f(v, nd=2):
    if v is None:
        return "-"
    return ("%%.%df" % nd) % v


# ------------------------------------------------------------------ check / selftest
def check():
    if not os.path.exists(OUT_JSON):
        print("STALE face missing: %s" % _relpath(OUT_JSON))
        return 3
    with open(OUT_JSON, encoding="utf-8") as fh:
        got = json.load(fh)
    fresh = run()
    problems = []
    for key in ("verdict", "n_traders_measured", "n_rows_changed",
                "n_topped_up_to_full_slot", "topped_up_total_cost_cny"):
        if got.get(key) != fresh.get(key):
            problems.append("%s: %r != fresh %r" % (key, got.get(key), fresh.get(key)))
    if len(got.get("traders") or []) != len(fresh.get("traders") or []):
        problems.append("traders: %d != fresh %d"
                        % (len(got.get("traders") or []), len(fresh.get("traders") or [])))
    if problems:
        print("CHECK FAILED (same inputs gave a different face -- this is a defect, "
              "not drift):")
        for p in problems:
            print("  " + p)
        return 3
    print("CHECK OK: %s matches a fresh derive from the same ledger" % _relpath(OUT_JSON))
    return 0


def _book(eq, positions):
    return {
        "cutoff": "2026-01-02", "updated": "2026-01-02 15:30:00",
        "capital": {"equity_cny": eq,
                    "positions_value_cny": sum(p[1] * p[2] for p in positions)},
        "open_positions": [{"symbol": s, "quantity": q, "cost_price": px}
                           for s, q, px in positions],
    }


def selftest():
    fails = []

    def leg(name, ok, detail=""):
        print("%s %s%s" % ("PASS" if ok else "FAIL", name,
                           ("  <- " + detail) if (detail and not ok) else ""))
        if not ok:
            fails.append(name)

    # 1 half slot topped up to the book's own slot (50,000 = what A and B carry)
    old = json.loads(json.dumps(_book(1000000.0,
                                      [("A", 50000.0, 1.0), ("B", 50000.0, 1.0),
                                       ("C", 25000.0, 1.0)])))
    new = json.loads(json.dumps(_book(1000000.0,
                                      [("A", 50000.0, 1.0), ("B", 50000.0, 1.0),
                                       ("C", 50000.0, 1.0)])))
    old["updated"] = "2026-01-02 15:35:00"
    p = compare_printings(old, new)
    leg("a half slot doubled onto the book's 50,000 slot reads TOPPED_UP_TO_FULL_SLOT",
        p["verdict"] == "HALF_SLOTS_WERE_FILLED_IN"
        and [r["verdict"] for r in p["rows"]] == ["TOPPED_UP_TO_FULL_SLOT"], str(p["rows"]))

    # 2 same doubling but the average cost moved -> must NOT be called a top-up
    new2 = json.loads(json.dumps(new))
    new2["open_positions"][2]["cost_price"] = 1.5
    p2 = compare_printings(old, new2)
    leg("a doubled holding whose average cost moved reads REPRICED, not a top-up",
        [r["verdict"] for r in p2["rows"]] == ["REPRICED"], str(p2["rows"]))

    # 3 doubling to a size no other name carries -> unnamed slot, never a full slot
    old3 = json.loads(json.dumps(_book(1000000.0,
                                       [("A", 50000.0, 1.0), ("B", 50000.0, 1.0),
                                        ("C", 20000.0, 1.0)])))
    new3 = json.loads(json.dumps(_book(1000000.0,
                                       [("A", 50000.0, 1.0), ("B", 50000.0, 1.0),
                                        ("C", 40000.0, 1.0)])))
    p3 = compare_printings(old3, new3)
    leg("a doubled holding that lands off the slot reads TOPPED_UP_TO_ODD_SIZE",
        [r["verdict"] for r in p3["rows"]] == ["TOPPED_UP_TO_ODD_SIZE"], str(p3["rows"]))

    # 4 no change -> stable
    p4 = compare_printings(old, json.loads(json.dumps(old)))
    leg("an identical reprint reads POSITIONS_STABLE", p4["verdict"] == "POSITIONS_STABLE",
        p4["verdict"])

    # 5 a book with no slot has no slot anchor (unmeasured, not off-slot)
    slot, n = modal_cost_value({"A": (1.0, 1.0, 111.0), "B": (1.0, 1.0, 222.0)})
    leg("a book whose names all differ has no slot", slot is None and n == 1, "%r %r" % (slot, n))

    # 6 still-below-slot is reported from today's printing
    old6 = json.loads(json.dumps(_book(1000000.0,
                                       [("A", 50000.0, 1.0), ("B", 50000.0, 1.0),
                                        ("C", 20000.0, 1.0)])))
    new6 = json.loads(json.dumps(_book(1000000.0,
                                       [("A", 50000.0, 1.0), ("B", 50000.0, 1.0),
                                        ("C", 20000.0, 1.0), ("D", 50000.0, 1.0)])))
    p6 = compare_printings(old6, new6)
    leg("a half slot that was never topped up is named on the today printing",
        [r["symbol"] for r in p6["below_slot_today"]] == ["C"], str(p6["below_slot_today"]))

    print("\n%d/%d legs" % (6 - len(fails), 6))
    return 0 if not fails else 1


# ------------------------------------------------------------------ cli
def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    ap.add_argument("--write", action="store_true",
                    help="write the face (run writes by default)")
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()

    face = run()
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(render_md(face))
    print("verdict %s | %d books measured, %d unmeasured | %d changed rows | "
          "%d topped up to full slot (+%.2f CNY)"
          % (face["verdict"], face["n_traders_measured"], face["n_traders_unmeasured"],
             face["n_rows_changed"], face["n_topped_up_to_full_slot"],
             face["topped_up_total_cost_cny"]))
    for t in face["traders"]:
        for p in t["pairs"]:
            if p["verdict"] == "POSITIONS_STABLE":
                continue
            print("  %s cutoff %s: %s (equity %+.2f, positions %s)"
                  % (t["trader"], p["cutoff"], p["verdict"], p["equity_change"] or 0.0,
                     p["positions_value_change"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
