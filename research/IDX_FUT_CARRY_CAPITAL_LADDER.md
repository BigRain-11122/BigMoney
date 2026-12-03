# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-02** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-03T07:48:38

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 94,376.18 CNY | 80,000.00 CNY | 0.8477 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 377,504.72 CNY of annual vol against a 80,000.00 CNY budget -- **4.7188x the budget**, 37.75% of capital; holding them inside the target would take 4,718,809 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,179,702 | +179,702 | no |
| 2 | 2,359,404 | +1,359,404 | no |
| 3 | 3,539,107 | +2,539,107 | no |
| 4 | 4,718,809 | +3,718,809 | no |
| 5 | 5,898,511 | +4,898,511 | no |
| 6 | 7,078,214 | +6,078,214 | no |
| 7 | 8,257,916 | +7,257,916 | no |
| 8 | 9,437,618 | +8,437,618 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.4376 | +1.4376 | no |
| 2 | 18.8752 | +10.8752 | no |
| 3 | 28.3129 | +20.3129 | no |
| 4 | 37.7505 | +29.7505 | no |
| 5 | 47.1881 | +39.1881 | no |
| 6 | 56.6257 | +48.6257 | no |
| 7 | 66.0633 | +58.0633 | no |
| 8 | 75.5009 | +67.5009 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8477 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0596 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2715 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.6953 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5430 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,179,702 CNY (+179,702); the ticket's 4 lot(s) need 4,718,809 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.4376% (+1.4376pp); the ticket's 4 lot(s) need 37.7505%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,622.45 CNY | 80,000.00 CNY | 0.8545 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 374,489.80 CNY of annual vol against a 80,000.00 CNY budget -- **4.6811x the budget**, 37.45% of capital; holding them inside the target would take 4,681,122 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,170,281 | +170,281 | no |
| 2 | 2,340,561 | +1,340,561 | no |
| 3 | 3,510,842 | +2,510,842 | no |
| 4 | 4,681,122 | +3,681,122 | no |
| 5 | 5,851,403 | +4,851,403 | no |
| 6 | 7,021,684 | +6,021,684 | no |
| 7 | 8,191,964 | +7,191,964 | no |
| 8 | 9,362,245 | +8,362,245 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3622 | +1.3622 | no |
| 2 | 18.7245 | +10.7245 | no |
| 3 | 28.0867 | +20.0867 | no |
| 4 | 37.4490 | +29.4490 | no |
| 5 | 46.8112 | +38.8112 | no |
| 6 | 56.1735 | +48.1735 | no |
| 7 | 65.5357 | +57.5357 | no |
| 8 | 74.8980 | +66.8980 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8545 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0681 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2817 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7090 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5635 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,170,281 CNY (+170,281); the ticket's 4 lot(s) need 4,681,122 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3622% (+1.3622pp); the ticket's 4 lot(s) need 37.4490%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

