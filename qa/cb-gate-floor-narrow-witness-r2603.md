# QA -- cb_gate_floor_narrow_witness (round 2603, bm-c)

Face: `scripts/cb_gate_floor_narrow_witness.py`
Result: `results/cb_gate_floor_narrow_witness.json`
Card: `research/CB-GATE-FLOOR-NARROW-WITNESS.md`
Cutoff: 2026-12-07 | generated 2026-12-08T11:29

## What was asked

r2602 audited the **empty band's** witnesses (the bar that steps over the whole
window, and the bar that sets the upper edge). It left the window's *lower* edge
unexamined -- and `arm_b_verdict` sets that edge not from the empty band but from
`lo = min(-maxdd over the seven non-empty bands)`.

The seven bands (refill_q 0.75..0.45) all print **WINDOW_IS_A_KNIFE_EDGE**, and
all seven print the **same maxdd to 1e-13pp**. Seven independent cells agreeing to
thirteen decimals is not seven pieces of evidence. This face asks the question the
parent could not: **are the seven bands seven witnesses, or one bar printed seven
times?**

## What the numbers say

- **the seven bands name 1 distinct trough bar and 1 distinct peak bar**
  (maxdd spread **8.88e-14pp**): every non-empty band bottoms out on the same
  close, falling from the same prior high. Not seven holes -- one hole, seven
  times.
- **the shared bar in both roles = 2021-02-08**, falling from a **2020-10-26**
  peak: **74 trading bars**, the book down **-20.99%** peak-to-trough.
- **audit of that bar = WITNESS_IS_NOT_A_MARKET_DAY**: 343 convertible names vs a
  2021 median of 370 (share 0.927, above the 0.90 full-bar line), the
  cross-section's median name returned **0.0000%** (percentile **48.3**), and
  **0** names printed |r| > 35% (r2146 price-flip line). A full, quiet,
  unremarkable day -- not a crash.
- **across the whole 74-bar episode all eight cells print the same close-to-close
  return on every bar** (max spread **4.44e-14%**): they hold **one book**, not
  eight books that happen to bottom out together. The cells diverge nowhere in the
  episode.
- **what the market did over the same bars**: the panel's own median name
  compounded **-14.58%** over 75 bars, against the book's **-20.99%** -- the book
  gave up **6.41pp more** than the market. The lower edge is not where a market
  crashed; it is where **this book bled while the market was merely soft**.
- **counterfactual** (delete 2021-02-08, carry the prior equity point, re-derive
  with the parent's `arm_b_verdict` over all eight cells):
  | | window | width | bands still one bar |
  |---|---|---|---|
  | as published | 20.9939..22.3173pp | 1.3234pp | 1 trough / 1 peak |
  | delete 2021-02-08 | 20.5477..22.3173pp | 1.7697pp | **1 trough / 1 peak (2021-02-05)** |
  The window **widens**, not collapses: the lower edge is the *shallowest* hole
  among the seven bands, and carrying the bar over shallows exactly that hole. The
  seven bands **still** share one trough bar after the deletion -- the structure
  is one book's continuous bleed, not one day.

## Judgement

**SEVEN_BANDS_ARE_ONE_BAR.** The window's two edges are different animals, and
that is the useful part:

| edge | bar | cross-section | meaning |
|---|---|---|---|
| upper | **2018-10-18** | real crash day (r2602) | what the **market** can do to a book |
| lower | **2021-02-08** | WITNESS_IS_NOT_A_MARKET_DAY (p48.3) | what **this book** can do to itself |

A 1.32pp window whose ceiling is a market crash and whose floor is a book-specific
bleed is not a place the market carved out. It is the distance between "what the
market can do" and "what this book can do", and that distance is a property of the
**book**, not of the market. The seven bands are not seven confirmations of a
floor line -- they are one confirmation, printed seven times.

## What this does NOT claim

1. **Not a defect.** 2021-02-08 is a full bar (share 0.927) with 0 flips and a 0%
   median return. It is not a bad print; it is a real, quiet day the book fell on
   its own. So the "knife edge" verdict is **not** withdrawn -- it is re-based:
   the edge is real, but it belongs to the book, not to the market.
2. **Not a floor selection.** No cell becomes a rule, no ledger row, no SEED. This
   face audits a witness; it does not pick a floor.
3. **Not a full-grid sweep.** Only the eight cells the parent published; the
   window is the parent's own object re-derived here to 1e-6pp, not a new grid.
4. **The "market" is the panel's own median name**, not a foreign index. A
   convertible book's market is convertibles; using 510300 or a stock index would
   answer a different question.
5. **The 74-bar episode is one continuous hold.** The "same book" claim is that
   all eight cells print the same daily return on every episode bar to 1e-9%; it
   does not claim the book was static across the whole 19-year panel (the cells
   first diverge 2010-07-26, long before this episode).

## Two self-caught defects (fixed, recorded here per r1850)

1. **The counterfactual guard was inverted.** First `check` version asserted
   "deleting a bar deepened the lower edge" when `cf.lo_pp < w.lo_pp` -- i.e. it
   fired on the *correct* direction (a hole can only get shallower when you carry
   a point over). It printed a red that could never be right. Fixed: both edges
   are maxdds and can only move *down*; the guard now fires when a deletion
   **deepens** either edge. Caught on the real run, not in selftest.
2. **The table's "market only gave up Xpp" read the excess, not the market's own
   fall.** The market fell 14.58pp; 6.41pp is the book's *excess*. Fixed to print
   both the book's and the market's own returns, and the excess separately.

## Verification

- `selftest`: **20/20 PASS** (offline; synthetic paths for shared-bar, together,
  verdict branches, peak-before-trough, flat-market, drop-eq).
- `check`: **CHECK OK** (window matches parent to 1e-6pp; every band's maxdd
  equals its own episode return; distinct-trough/peak and spread re-derive from
  the band facts; together re-derives from the spread; verdict re-derives from
  the stored audits; counterfactual cannot deepen either edge).
- `run`: rc0, 8 cells replayed over 814,125 panel rows / 1,066 codes,
  2007-07-12 -> 2026-12-07.
