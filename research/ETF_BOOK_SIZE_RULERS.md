# One size, three rulers

ticket `TICKET-2026-12-18.json` | evidence cutoff 2026-12-18 | decision date 2026-12-09 | beta target 0.2

**SIZE_IS_A_RULER_CHOICE** — the same rule priced on the same panel lands between k=0.291915 and k=0.456630 (16.47pp of range, widest mover=denominator -11.02pp); the money sits inside that range at k=0.402137 -- 1 readings below it, 3 above it, floor CNY 291,915 against CNY 402,137 deployed

| cell | universe | window | beta | k | vs money (pp) |
|---|---|---|---|---|---|
| baseline_published | all classes on the panel | full | 0.437991 | 0.456630 | +5.45 |
| window | all classes on the panel | common (2025-04-10..2026-12-09) | 0.485735 | 0.411747 | +0.96 |
| universe | graded (equity,commodity,convertible) | full | 0.464972 | 0.430134 | +2.80 |
| window_x_universe | graded (equity,commodity,convertible) | common (2025-04-10..2026-12-09) | 0.497343 | 0.402137 | +0.00 |
| denominator | today's 5 names, 100% invested | common | 0.685131 | 0.291915 | -11.02 |

- range: k 0.291915 .. 0.456630 (16.47pp) = CNY 291,915 .. 456,630
- money in force: CNY 402,137 at k=0.402137
- widest mover: denominator -11.02pp

- denominator: the sized mix is 40.2% invested; dividing by covered weight puts it on the path's denominator (r1448 unit note)

identity legs: 5 pass / 0 fail

- graded k not judged here: the split receipt priced TICKET-2026-12-11.json, this table TICKET-2026-12-18.json (its own chain leg rebuilds it)

prereg requirements for 2026-12-09:
- 1. fix the ruler before looking: which window (common vs full) and which universe (all vs graded) is the declared measurement universe
- 2. fix the denominator rule (path beta, or static mix divided by covered weight) and forbid mixing the two inside one table
- 3. if the declared size is the floor rather than the ceiling, sign the risk budget it implies (target 0.20 is a budget, not an optimum -- r1447)
- 4. carry the chosen size into the 2026-12-09 ticket and print the three unused readings next to it so the choice stays visible
