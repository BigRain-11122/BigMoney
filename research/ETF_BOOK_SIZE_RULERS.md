# One size, three rulers

ticket `TICKET-2026-12-07.json` | evidence cutoff 2026-12-07 | decision date 2026-12-09 | beta target 0.2

**SIZE_IS_A_RULER_CHOICE** — the same rule priced on the same panel lands between k=0.343508 and k=0.749008 (40.55pp of range, widest mover=window +31.74pp); the money sits inside that range at k=0.431646 -- 1 readings below it, 3 above it, floor CNY 343,508 against CNY 431,646 deployed

| cell | universe | window | beta | k | vs money (pp) |
|---|---|---|---|---|---|
| baseline_published | all classes on the panel | full | 0.437991 | 0.456630 | +2.50 |
| window | all classes on the panel | common (2023-09-01..2026-11-11) | 0.267020 | 0.749008 | +31.74 |
| universe | graded (equity,commodity,convertible) | full | 0.463343 | 0.431646 | -0.00 |
| window_x_universe | graded (equity,commodity,convertible) | common (2023-09-01..2026-11-11) | 0.299770 | 0.667178 | +23.55 |
| denominator | today's 5 names, 100% invested | common | 0.582228 | 0.343508 | -8.81 |

- range: k 0.343508 .. 0.749008 (40.55pp) = CNY 343,508 .. 749,008
- money in force: CNY 431,646 at k=0.431646
- widest mover: window +31.74pp

- denominator: the sized mix is 43.2% invested; dividing by covered weight puts it on the path's denominator (r1448 unit note)

identity legs: 5 pass / 0 fail

- graded k not judged here: the split receipt priced TICKET-2026-12-04.json, this table TICKET-2026-12-07.json (its own chain leg rebuilds it)

prereg requirements for 2026-12-09:
- 1. fix the ruler before looking: which window (common vs full) and which universe (all vs graded) is the declared measurement universe
- 2. fix the denominator rule (path beta, or static mix divided by covered weight) and forbid mixing the two inside one table
- 3. if the declared size is the floor rather than the ceiling, sign the risk budget it implies (target 0.20 is a budget, not an optimum -- r1447)
- 4. carry the chosen size into the 2026-12-09 ticket and print the three unused readings next to it so the choice stays visible
