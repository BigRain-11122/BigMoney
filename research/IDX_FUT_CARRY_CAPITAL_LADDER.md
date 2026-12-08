# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-07** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-08T09:35:19

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 95,244.96 CNY | 80,000.00 CNY | 0.8399 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 380,979.84 CNY of annual vol against a 80,000.00 CNY budget -- **4.7622x the budget**, 38.10% of capital; holding them inside the target would take 4,762,248 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,190,562 | +190,562 | no |
| 2 | 2,381,124 | +1,381,124 | no |
| 3 | 3,571,686 | +2,571,686 | no |
| 4 | 4,762,248 | +3,762,248 | no |
| 5 | 5,952,810 | +4,952,810 | no |
| 6 | 7,143,372 | +6,143,372 | no |
| 7 | 8,333,934 | +7,333,934 | no |
| 8 | 9,524,496 | +8,524,496 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.5245 | +1.5245 | no |
| 2 | 19.0490 | +11.0490 | no |
| 3 | 28.5735 | +20.5735 | no |
| 4 | 38.0980 | +30.0980 | no |
| 5 | 47.6225 | +39.6225 | no |
| 6 | 57.1470 | +49.1470 | no |
| 7 | 66.6715 | +58.6715 | no |
| 8 | 76.1960 | +68.1960 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8399 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0499 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2599 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.6799 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5198 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,190,562 CNY (+190,562); the ticket's 4 lot(s) need 4,762,248 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.5245% (+1.5245pp); the ticket's 4 lot(s) need 38.0980%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,971.93 CNY | 80,000.00 CNY | 0.8513 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 375,887.72 CNY of annual vol against a 80,000.00 CNY budget -- **4.6986x the budget**, 37.59% of capital; holding them inside the target would take 4,698,596 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,174,649 | +174,649 | no |
| 2 | 2,349,298 | +1,349,298 | no |
| 3 | 3,523,947 | +2,523,947 | no |
| 4 | 4,698,596 | +3,698,596 | no |
| 5 | 5,873,246 | +4,873,246 | no |
| 6 | 7,047,895 | +6,047,895 | no |
| 7 | 8,222,544 | +7,222,544 | no |
| 8 | 9,397,193 | +8,397,193 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3972 | +1.3972 | no |
| 2 | 18.7944 | +10.7944 | no |
| 3 | 28.1916 | +20.1916 | no |
| 4 | 37.5888 | +29.5888 | no |
| 5 | 46.9860 | +38.9860 | no |
| 6 | 56.3832 | +48.3832 | no |
| 7 | 65.7804 | +57.7804 | no |
| 8 | 75.1775 | +67.1775 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8513 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0641 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2770 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7026 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5540 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,174,649 CNY (+174,649); the ticket's 4 lot(s) need 4,698,596 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3972% (+1.3972pp); the ticket's 4 lot(s) need 37.5888%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

