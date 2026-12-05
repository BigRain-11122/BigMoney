# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-04** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-06T02:52:13

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 94,726.26 CNY | 80,000.00 CNY | 0.8445 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 378,905.04 CNY of annual vol against a 80,000.00 CNY budget -- **4.7363x the budget**, 37.89% of capital; holding them inside the target would take 4,736,313 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,184,078 | +184,078 | no |
| 2 | 2,368,156 | +1,368,156 | no |
| 3 | 3,552,235 | +2,552,235 | no |
| 4 | 4,736,313 | +3,736,313 | no |
| 5 | 5,920,391 | +4,920,391 | no |
| 6 | 7,104,470 | +6,104,470 | no |
| 7 | 8,288,548 | +7,288,548 | no |
| 8 | 9,472,626 | +8,472,626 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.4726 | +1.4726 | no |
| 2 | 18.9453 | +10.9453 | no |
| 3 | 28.4179 | +20.4179 | no |
| 4 | 37.8905 | +29.8905 | no |
| 5 | 47.3631 | +39.3631 | no |
| 6 | 56.8358 | +48.8358 | no |
| 7 | 66.3084 | +58.3084 | no |
| 8 | 75.7810 | +67.7810 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8445 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0557 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2668 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.6891 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5336 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,184,078 CNY (+184,078); the ticket's 4 lot(s) need 4,736,313 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.4726% (+1.4726pp); the ticket's 4 lot(s) need 37.8905%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,831.63 CNY | 80,000.00 CNY | 0.8526 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 375,326.52 CNY of annual vol against a 80,000.00 CNY budget -- **4.6916x the budget**, 37.53% of capital; holding them inside the target would take 4,691,582 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,172,895 | +172,895 | no |
| 2 | 2,345,791 | +1,345,791 | no |
| 3 | 3,518,686 | +2,518,686 | no |
| 4 | 4,691,582 | +3,691,582 | no |
| 5 | 5,864,477 | +4,864,477 | no |
| 6 | 7,037,372 | +6,037,372 | no |
| 7 | 8,210,268 | +7,210,268 | no |
| 8 | 9,383,163 | +8,383,163 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3832 | +1.3832 | no |
| 2 | 18.7663 | +10.7663 | no |
| 3 | 28.1495 | +20.1495 | no |
| 4 | 37.5327 | +29.5327 | no |
| 5 | 46.9158 | +38.9158 | no |
| 6 | 56.2990 | +48.2990 | no |
| 7 | 65.6821 | +57.6821 | no |
| 8 | 75.0653 | +67.0653 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8526 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0657 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2789 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7052 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5578 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,172,895 CNY (+172,895); the ticket's 4 lot(s) need 4,691,582 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3832% (+1.3832pp); the ticket's 4 lot(s) need 37.5327%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

