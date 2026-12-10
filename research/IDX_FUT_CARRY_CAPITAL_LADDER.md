# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-09** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-10T04:16:59

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 95,049.67 CNY | 80,000.00 CNY | 0.8417 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 380,198.68 CNY of annual vol against a 80,000.00 CNY budget -- **4.7525x the budget**, 38.02% of capital; holding them inside the target would take 4,752,484 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,188,121 | +188,121 | no |
| 2 | 2,376,242 | +1,376,242 | no |
| 3 | 3,564,363 | +2,564,363 | no |
| 4 | 4,752,484 | +3,752,484 | no |
| 5 | 5,940,604 | +4,940,604 | no |
| 6 | 7,128,725 | +6,128,725 | no |
| 7 | 8,316,846 | +7,316,846 | no |
| 8 | 9,504,967 | +8,504,967 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.5050 | +1.5050 | no |
| 2 | 19.0099 | +11.0099 | no |
| 3 | 28.5149 | +20.5149 | no |
| 4 | 38.0199 | +30.0199 | no |
| 5 | 47.5248 | +39.5248 | no |
| 6 | 57.0298 | +49.0298 | no |
| 7 | 66.5348 | +58.5348 | no |
| 8 | 76.0397 | +68.0397 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8417 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0521 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2625 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.6833 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5250 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,188,121 CNY (+188,121); the ticket's 4 lot(s) need 4,752,484 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.5050% (+1.5050pp); the ticket's 4 lot(s) need 38.0199%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,842.04 CNY | 80,000.00 CNY | 0.8525 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 375,368.16 CNY of annual vol against a 80,000.00 CNY budget -- **4.6921x the budget**, 37.54% of capital; holding them inside the target would take 4,692,102 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,173,026 | +173,026 | no |
| 2 | 2,346,051 | +1,346,051 | no |
| 3 | 3,519,076 | +2,519,076 | no |
| 4 | 4,692,102 | +3,692,102 | no |
| 5 | 5,865,128 | +4,865,128 | no |
| 6 | 7,038,153 | +6,038,153 | no |
| 7 | 8,211,178 | +7,211,178 | no |
| 8 | 9,384,204 | +8,384,204 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3842 | +1.3842 | no |
| 2 | 18.7684 | +10.7684 | no |
| 3 | 28.1526 | +20.1526 | no |
| 4 | 37.5368 | +29.5368 | no |
| 5 | 46.9210 | +38.9210 | no |
| 6 | 56.3052 | +48.3052 | no |
| 7 | 65.6894 | +57.6894 | no |
| 8 | 75.0736 | +67.0736 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8525 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0656 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2787 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7050 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5575 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,173,026 CNY (+173,026); the ticket's 4 lot(s) need 4,692,102 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3842% (+1.3842pp); the ticket's 4 lot(s) need 37.5368%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

