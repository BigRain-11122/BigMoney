"""One book, three yardsticks: the live ledger against cash, the basket, and itself.

Why this exists
---------------
``results/etf_book_forward/LEDGER.json`` compares the forward book with a
4-ETF equal-weight basket and nothing else.  That basket is the *flattering*
rival in a RED tape: on the day this module was written the book read
-0.994% since seeding while the basket read -3.954%, so the page could print
"+296bp of excess" without ever saying that the same money left overnight on
GC001 would have read **+0.145%**.

``scripts/bench_cash_yardstick.py`` already asked this of the *published
bench arms* (r2xxx) and priced the repo tape correctly.  It was never asked of
the **forward ledger** -- the one face that is a track record rather than a
backtest.  This module asks it, and prints all three yardsticks side by side so
that no reader can pick the one that flatters the book.

What this module is not
-----------------------
No verdict, no threshold, no strategy change.  It reads two published faces
(``LEDGER.json`` and ``data/repo_daily/GC001.csv``) and adds one arithmetic
table plus the noise band the ledger itself already published.  The book's
engine, its cash-at-zero convention and its config are untouched.

The arithmetic
--------------
Cash is paid for the **natural** days a stretch spans, at the rate printed on
the previous bar (causal) -- reused verbatim from ``bench_cash_yardstick``
(``load_tape`` / ``cash_returns`` / ``ann_pct``) rather than re-derived here,
so there is exactly one place in the repo that knows the /365 convention.

A bar string is not a date: ``_as_date`` in that module passes strings through
unchanged, so this module parses ISO strings itself before handing them over.

Usage
-----
  python scripts/etf_book_forward_vs_cash.py             # write json
  python scripts/etf_book_forward_vs_cash.py --check     # STALE / CHECK OK
  python scripts/etf_book_forward_vs_cash.py --selftest  # offline behaviour legs
"""

import argparse
import datetime
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import bench_cash_yardstick as cy  # noqa: E402  (shared /365 natural-day tape)

LEDGER = os.path.join(ROOT, "results", "etf_book_forward", "LEDGER.json")
OUT = os.path.join(ROOT, "results", "etf_book_forward_vs_cash.json")
TOL_BP = 0.05


def _date(x):
    """ISO string or date-like -> plain date (strings do not survive as dates)."""
    if isinstance(x, str):
        return datetime.date.fromisoformat(x[:10])
    return cy._as_date(x)


def _compound(returns):
    cum = 1.0
    for r in returns:
        cum *= (1.0 + r)
    return cum


def arms_from(bars, navs, tape):
    """Kinds of money this book could have been, over exactly its own bars.

    ``bars`` must be ascending plain dates and ``navs`` the published NAV path
    (navs[0] == 1.0 by the ledger's own seed convention).
    """
    if len(bars) < 2:
        raise ValueError("need at least two bars, got %d" % len(bars))
    for i in range(1, len(bars)):
        if bars[i] <= bars[i - 1]:
            raise ValueError("bars are not strictly ascending at index %d" % i)
    if len(navs) != len(bars):
        raise ValueError("nav path (%d) does not match bars (%d)" % (len(navs), len(bars)))

    cash = cy.cash_returns(bars, tape)
    cash_nav = _compound(cash[1:])
    return {
        "book_nav": float(navs[-1]),
        "cash_nav": float(cash_nav),
        "cash_ann_pct": float(cy.ann_pct(cash, bars)),
        "excess_bp": float((navs[-1] - cash_nav) * 10000.0),
    }


def build(ledger_path=None, tape=None):
    ledger_path = ledger_path or LEDGER
    with io.open(ledger_path, encoding="utf-8") as fh:
        led = json.load(fh)
    tape = tape if tape is not None else cy.load_tape()

    bars = [_date(b["bar"]) for b in led["bars"]]
    navs = [float(b["nav"]) for b in led["bars"]]
    a = arms_from(bars, navs, tape)

    bench = led.get("benchmark") or {}
    latest = bench.get("latest") or {}
    sig = bench.get("significance") or {}
    basket_nav = latest.get("basket_nav")
    band = (sig.get("noise_band_pp") or {}).get("at_published")
    if band is None:
        band = sig.get("noise_band_pp_at_published")

    excess_vs_cash = a["excess_bp"] / 100.0
    if basket_nav is not None and navs[-1] > 0:
        excess_vs_basket = (navs[-1] / float(basket_nav) - 1.0) * 100.0
    else:
        excess_vs_basket = None

    inside_noise = None
    if band is not None:
        inside_noise = abs(excess_vs_cash) <= float(band)

    return {
        "face": "etf_book_forward_vs_cash",
        "generated": datetime.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": bars[-1].isoformat(),
        "question": ("the forward book is published against an equal-weight basket and nothing else -- "
                     "how does the same money compare with leaving it overnight on GC001?"),
        "window": {
            "first_bar": bars[0].isoformat(),
            "last_bar": bars[-1].isoformat(),
            "bars": len(bars),
            "seed_note": (led.get("seed") or {}).get("note"),
        },
        "arms": {
            "book": {"nav": a["book_nav"], "total_pct": (a["book_nav"] - 1.0) * 100.0},
            "cash_roll_gc001": {"nav": a["cash_nav"], "total_pct": (a["cash_nav"] - 1.0) * 100.0,
                                "ann_pct": a["cash_ann_pct"]},
            "basket_equal_weight": ({"nav": float(basket_nav),
                                     "total_pct": (float(basket_nav) - 1.0) * 100.0}
                                    if basket_nav is not None else None),
        },
        "yardsticks": {
            "book_minus_cash_pp": excess_vs_cash,
            "book_minus_basket_pp": excess_vs_basket,
            "read": ("one book, two rivals, opposite signs -- the basket line says the book is ahead, "
                     "the cash line says the money would have been better off idle. Both are the same book."),
        },
        "noise": {
            "band_pp_at_published_bars": band,
            "inside_band": inside_noise,
            "read": (None if band is None else
                     ("this spread is inside the book's own noise band at %s published bars -- a readout, "
                      "not a verdict" % len(bars)) if inside_noise else
                     ("this spread is outside the book's own noise band at %s published bars -- still a "
                      "readout, since one window is one window" % len(bars))),
        },
        "sources": {
            "ledger": "results/etf_book_forward/LEDGER.json",
            "cash_tape": "data/repo_daily/GC001.csv",
            "convention": "annualised percent close, /365 per natural day, previous-bar rate (causal) via bench_cash_yardstick",
        },
        "honest": [
            "the book's cash sleeve still earns 0 inside the ledger; this face does not change that, it prices the alternative",
            "the basket arm is copied from the ledger's own published latest bar, not recomputed here",
            "31 bars of one window cannot separate these arms: read the noise block before the spread",
        ],
    }


def render_text(doc):
    a = doc["arms"]
    lines = [
        "book     nav %.6f  (%+.3f%%)" % (a["book"]["nav"], a["book"]["total_pct"]),
        "cash     nav %.6f  (%+.3f%%  ann %.3f%%)" % (
            a["cash_roll_gc001"]["nav"], a["cash_roll_gc001"]["total_pct"], a["cash_roll_gc001"]["ann_pct"]),
    ]
    if a["basket_equal_weight"]:
        lines.append("basket   nav %.6f  (%+.3f%%)" % (
            a["basket_equal_weight"]["nav"], a["basket_equal_weight"]["total_pct"]))
    y = doc["yardsticks"]
    lines.append("book - cash   %+.1f bp" % (y["book_minus_cash_pp"] * 100.0))
    if y["book_minus_basket_pp"] is not None:
        lines.append("book - basket %+.1f bp" % (y["book_minus_basket_pp"] * 100.0))
    n = doc["noise"]
    lines.append("noise band at %d bars: %s pp -> %s" % (
        doc["window"]["bars"], n["band_pp_at_published_bars"],
        "INSIDE" if n["inside_band"] else ("OUTSIDE" if n["inside_band"] is not None else "UNMEASURABLE")))
    return "\n".join(lines)


def write(doc=None):
    doc = doc or build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return doc


def check():
    """STALE when an input moved; CHECK FAILED when the numbers moved on their own."""
    if not os.path.exists(OUT):
        print("STALE: face missing (%s)" % os.path.relpath(OUT, ROOT))
        return 3
    with io.open(OUT, encoding="utf-8") as fh:
        on_disk = json.load(fh)
    fresh = build()
    if on_disk.get("evidence_cutoff") != fresh["evidence_cutoff"]:
        print("STALE: ledger bar moved %s -> %s" % (
            on_disk.get("evidence_cutoff"), fresh["evidence_cutoff"]))
        return 3
    d = on_disk["arms"]["cash_roll_gc001"]["nav"]
    f = fresh["arms"]["cash_roll_gc001"]["nav"]
    if abs(d - f) * 10000.0 > TOL_BP:
        print("CHECK FAILED: same ledger bar, cash path differs %.4f vs %.4f (%.2f bp > %.2f)"
              % (d, f, abs(d - f) * 10000.0, TOL_BP))
        return 4
    print("CHECK OK %s book=%.6f cash=%.6f spread=%+.1fbp" % (
        fresh["evidence_cutoff"], fresh["arms"]["book"]["nav"], f,
        fresh["yardsticks"]["book_minus_cash_pp"] * 100.0))
    return 0


# --------------------------------------------------------------------------
# offline behaviour legs -- a guard must be shown to speak (r1282)
# --------------------------------------------------------------------------
def selftest():
    ok, fail = [], []

    def chk(name, cond, why=""):
        (ok if cond else fail).append(name if not why else "%s (%s)" % (name, why))

    tape = cy.load_tape()
    D = datetime.date
    bars = [D(2026, 10, 23), D(2026, 10, 26), D(2026, 10, 27)]
    navs = [1.0, 1.0, 1.0]

    a = arms_from(bars, navs, tape)
    chk("a book that never moves trails paid cash", a["excess_bp"] < 0,
        "flat book must lose to a positive tape, got %.3f" % a["excess_bp"])
    chk("flat-book loss equals the cash it did not earn",
        abs(a["excess_bp"] + (a["cash_nav"] - 1.0) * 10000.0) < 1e-6)

    up = arms_from(bars, [1.0, 1.01, 1.02], tape)
    chk("a book that rises beats cash on the same bars", up["excess_bp"] > 0)

    # natural days: Friday -> Monday pays three days at Friday's printed rate
    fri, mon = D(2026, 11, 20), D(2026, 11, 23)
    r = cy.cash_returns([fri, mon], tape)
    rate = cy.rate_asof(tape, fri)
    chk("weekend span accrues three natural days",
        abs(r[1] - rate / 100.0 / 365.0 * 3) < 1e-12, "got %.12f" % r[1])
    chk("first bar accrues nothing", r[0] == 0.0)

    # a tape that starts after the window must read as 0 for those bars, not crash
    late = [(D(2026, 12, 1), 9.99)]
    a_late = arms_from(bars, navs, late)
    chk("tape starting later leaves those bars unpaid", a_late["cash_nav"] == 1.0)

    # a bar list out of order must be refused, not silently sorted
    try:
        arms_from([bars[1], bars[0], bars[2]], navs, tape)
        chk("out-of-order bars are refused", False)
    except ValueError:
        chk("out-of-order bars are refused", True)

    # a nav path shorter than the bar list must be refused
    try:
        arms_from(bars, navs[:2], tape)
        chk("short nav path is refused", False)
    except ValueError:
        chk("short nav path is refused", True)

    # ISO strings are dates here (the shared helper passes strings through)
    chk("ISO bar strings are parsed, not compared as text",
        _date("2026-11-20") == D(2026, 11, 20))

    doc = build()
    chk("published face names both yardsticks",
        doc["yardsticks"]["book_minus_basket_pp"] is not None
        and doc["yardsticks"]["book_minus_cash_pp"] is not None)
    chk("noise block answers inside/outside/unmeasurable",
        doc["noise"]["inside_band"] in (True, False, None))
    chk("evidence_cutoff is the ledger's own last bar",
        doc["evidence_cutoff"] == doc["window"]["last_bar"])
    chk("no verdict vocabulary in the face",
        all(k not in json.dumps(doc, ensure_ascii=False)
            for k in ('"verdict"', 'ADMIT', 'REFUSE')))

    for name in ok:
        print("  PASS %s" % name)
    for name in fail:
        print("  FAIL %s" % name)
    print("selftest %d/%d" % (len(ok), len(ok) + len(fail)))
    return 0 if not fail else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.check:
        return check()
    doc = write()
    print(render_text(doc))
    print("written -> %s" % os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
