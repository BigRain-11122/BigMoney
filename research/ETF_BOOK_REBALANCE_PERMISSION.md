# May the 2026-11-11 rebalance keep this size?

ticket `TICKET-2026-12-09.json` | evidence cutoff 2026-12-09 | decision date 2026-12-09 | beta target 0.2

**KEEP_SUPPORTED_BY_INDEPENDENT_PATH** — keeping k=0.431646 is supported by 1 independent path reading(s) (universe); the permitting floor over all path readings is k=0.402137

| reading | k | vs money (pp) | kind | why |
|---|---|---|---|---|
| baseline_published | 0.456630 | +2.50 | circular | the construction the ticket was priced from (k == k_now by identity) |
| window | 0.411747 | -1.99 | path | measured on 406 bars |
| universe | 0.431646 | -0.00 | path | measured on 1681 bars |
| window_x_universe | 0.402137 | -2.95 | path | measured on 406 bars |
| denominator | 0.291915 | -13.97 | static | static composition, not a path: only comparable with the path rows because it is divided by covered weight |

- money in force: k=0.431646 = CNY 431,180 of a CNY 1,000,000 NAV
- permitted floor over 3 path reading(s): k=0.402137 = CNY 401,671
- cut if reprice is required: k -0.029509 (2.95pp) = CNY 29,509
- supporters at the money: universe (path: universe / non-path: none)
- the trap: reading 'some ruler permits a larger size' as permission reads k=0.456630 -> keep=True

## supply side (carried, not re-judged)

- book `nobond_vt08_adopted`: **CAPACITY_LIMITED** (failed: C1_capacity, Y4_top2_share)
- top-2 year share 0.7064 vs line 0.7

## not measured by this face

- the wrapper's yearly shape: beta overlay + GC001 cash leg have never been through the year gate (r1438), so a smaller k is not automatically a passing book
- which reading is the RIGHT measurement: the four-cell spread is a ruler choice and no caliber prereg has landed (r1446 four requirements)
- the cost of the cut: the ticket's own reprice delta (CNY 91.7 at the 11-06 bar) is not carried into the gate, and a 6.72pp cut pays one more round of 8bp

