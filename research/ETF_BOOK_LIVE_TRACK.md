# The live ledger has no P&L column — here is the P&L

`scripts/etf_book_live_track.py` → `results/etf_book_live_track.json` (new file, reads two published faces and the panel; writes nothing shared)

## The finding

Every published row of `results/etf_book_positions/LEDGER.json` sums to exactly **1,000,000.00 CNY** — 16 of 17 rows to the cent, the 17th (2026-11-23) is the only one that was never plugged. Cash is a plug: `cash = capital − risk_book`. So the two columns a reader would use to check whether the book is making money — `cash_cny` and the implied NAV — are **constant by construction**:

```
2026-11-06  cash 607,599.1  risk 392,400.9  total 1,000,000.00
2026-11-30  cash 565,302.9  risk 434,697.1  total 1,000,000.00
```

Read literally, that says the book neither earned nor lost in three weeks. It is not a stale face (the positions reader's freshness legs are right to pass), it is a face that cannot carry the answer. The money survives only in the gap between the **previous row's holdings priced at this bar's close** and the capital the row was re-levelled to.

## What the gap says

Marking the held basket across 16 bar transitions, 2026-11-06 → 2026-11-30:

| | book | 510300 |
|---|---|---|
| cum return | **+0.08%** | **+1.43%** |
| max drawdown | **−2.31%** | — |
| mean risk exposure | 42.6% | 100% |
| excess | **−1.35pp** | |

* Best day 2026-11-10 **+0.74%**, worst 2026-11-20 **−0.81%**.
* The distance is one day: **2026-11-27 the index ran +5.13% and the book earned +0.69%** — at 43% exposure in a sleeve mix that does not hold 510300, it captured ~13% of the benchmark's move. The rest of the window the book was flatter than the index (11-25: bench −1.56%, book −0.59%), so the shortfall is a beta story, not a stock-picking story.
* Three weeks is not a track record: nothing is annualised here, and the ticket's own costs are absorbed by the re-levelling, so this chain is **gross of costs and gross of cash carry** (the 56.5% cash leg earns 0% in this arithmetic, while the ticket prices it at the net repo rate).

## The integrity work that makes it readable

* **Board lots.** The ledger's `lots` are 100-share lots (`amount_cny = lots × price × 100`). Reading them as shares understates risk by 100× — the first version of this face printed a −6.85% "track record" that never happened, and a selftest leg now pins the convention by construction.
* **Stamps.** All 82 holding stamps sit on that bar's close (0 mismatches), so `amount / price` is an exact share count and the chain cannot be blamed on a pricing convention.
* **Cross-check against the ledger's own log.** `restatements` records the pre-levelling risk book per bar; where it exists (only 2026-11-10, 1 bar) it agrees with our mark to within 1 CNY. Where it would disagree, the disagreement is printed rather than smoothed.
* **The one row that was not plugged** (2026-11-23, −1,400.5 CNY short of capital) is named by the re-levelling check instead of being averaged into a constant.

## What would make this report monthly instead of three-weekly

Nothing in the code: the face is idempotent and reads whatever rows exist. The blocker is that the ledger *writes* a re-levelled row every bar, so the only place the drift is ever recorded is the one valuation row someone left unplugged. If the writer kept `cash_cny` fixed between executions (the honest thing), the ledger would accumulate NAV itself and this face would become a cross-check instead of the only reader.

Selftest: 11/11 legs (board-lot convention, mark gap, compounding, same-window benchmark, re-levelling detection, off-capital row naming, drift-log agreement and disagreement, suspended-holding carry, stamp mismatch, no-invented-benchmark).
