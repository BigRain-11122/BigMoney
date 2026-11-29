# Did the paper ledger change the *size* of its holdings when it reprinted a bar?

GENERATED-PROBE `2026-11-29T13:07:46+08:00` | evidence cutoff `2026-11-27`

**verdict: `HALF_SLOTS_WERE_FILLED_IN`**

3 of 6 measured books carry a size change; 6 holding(s) were topped up to the book's own slot (+318699.95 CNY of cost), 0 book(s) unmeasured.

A `POSITIONS_STABLE` row means the *holdings* kept their size on that reprint; it does not mean the equity line was untouched. The cash-only restatements are in `research/PAPER_LEDGER_RESTATEMENT.md` -- read the two faces together.

## The book's own slot moved

| trader | first cutoff | slot then (CNY) | last cutoff | slot now (CNY) | multiple |
|---|---|---|---|---|---|
| COMPOSITE-CE-01 | 2026-10-29 | 95000.00 | 2026-11-27 | 189999.99 | x2.0000 |
| COMPOSITE-CE-02 | 2026-10-29 | 59349.99 | 2026-11-27 | 118700.00 | x2.0000 |
| VOLATILITY-CE-01 | 2026-10-29 | 49999.99 | 2026-11-27 | 99999.99 | x2.0000 |

Every holding in such a book is quoted in the *new* slot after the reprint; a paper return measured before it was measured on half the position size.

## Bars that were printed twice (holdings side)

| trader | cutoff | old stamp | new stamp | slot (CNY) | names on slot | equity d | positions d | verdict |
|---|---|---|---|---|---|---|---|---|
| COMPOSITE-CE-01 | 2026-11-27 | 2026-11-27 15:35:24 | 2026-11-28 22:20:04 | 189999.99 | 2 | -3196.39 | 0.0 | `POSITIONS_STABLE` |
| COMPOSITE-CE-02 | 2026-11-27 | 2026-11-27 15:35:25 | 2026-11-28 22:20:06 | 118700.00 | 2 | -11486.91 | 122051.62 | `HALF_SLOTS_WERE_FILLED_IN` |
| DROUGHT-CE-01 | 2026-11-27 | 2026-11-27 15:35:28 | 2026-11-28 22:20:08 | none | 0 | -5549.56 | 0.0 | `POSITIONS_STABLE` |
| ENGULF-CE-01 | 2026-11-27 | 2026-11-27 15:35:30 | 2026-11-28 22:20:10 | 100000.00 | 2 | -11165.7 | 102110.54 | `HALF_SLOTS_WERE_FILLED_IN` |
| VOLATILITY-CE-01 | 2026-11-27 | 2026-11-27 15:35:33 | 2026-11-28 22:20:14 | 99999.99 | 2 | -2840.26 | 103108.79 | `HALF_SLOTS_WERE_FILLED_IN` |

_13 further reprint(s) left both holdings and equity untouched and are not listed._

## Every holding that changed size

| trader | cutoff | symbol | shares old | shares new | multiple | avg cost | cost old | cost new | lands on slot | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| COMPOSITE-CE-02 | 2026-11-27 | 159920 | 45583.72 | 91167.43 | 2.0000 | 1.3020 | 59350.00 | 118699.99 | True | `TOPPED_UP_TO_FULL_SLOT` |
| COMPOSITE-CE-02 | 2026-11-27 | 513500 | 24244.28 | 48488.56 | 2.0000 | 2.4480 | 59350.00 | 118699.99 | True | `TOPPED_UP_TO_FULL_SLOT` |
| ENGULF-CE-01 | 2026-11-27 | 512980 | 66577.90 | 133155.79 | 2.0000 | 0.7510 | 50000.00 | 100000.00 | True | `TOPPED_UP_TO_FULL_SLOT` |
| ENGULF-CE-01 | 2026-11-27 | 515000 | 56497.18 | 112994.35 | 2.0000 | 0.8850 | 50000.00 | 100000.00 | True | `TOPPED_UP_TO_FULL_SLOT` |
| VOLATILITY-CE-01 | 2026-11-27 | 510050 | 17325.02 | 34650.03 | 2.0000 | 2.8860 | 50000.01 | 99999.99 | True | `TOPPED_UP_TO_FULL_SLOT` |
| VOLATILITY-CE-01 | 2026-11-27 | 510330 | 11947.43 | 23894.86 | 2.0000 | 4.1850 | 49999.99 | 99999.99 | True | `TOPPED_UP_TO_FULL_SLOT` |

## Holdings still below the slot in the printing that stands today

| trader | symbol | cost value | share of slot |
|---|---|---|---|
| COMPOSITE-CE-02 | 512800 | 59350.00 | 0.5000 |

## Boundary

- A doubled quantity at unchanged average cost is one entry printed at a different size; two separate buys at different prices would move the average cost and read REPRICED.
- This face cannot say why the size changed (PARTIAL_FILL topped up vs a lost fill vs a scale factor): the paper books carry no trade tape. What it can say is which size each printing was on.
- A book whose names all sit on different sizes has no slot; those rows read lands_on_slot=null rather than being called off-slot.
- Read-only: no ledger, marks, engine, registration or reader face is written.
