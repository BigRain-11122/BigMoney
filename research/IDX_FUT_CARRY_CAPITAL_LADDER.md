# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-01** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-02T01:59:18

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 94,013.57 CNY | 80,000.00 CNY | 0.8509 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 376,054.28 CNY of annual vol against a 80,000.00 CNY budget -- **4.7007x the budget**, 37.61% of capital; holding them inside the target would take 4,700,678 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,175,170 | +175,170 | no |
| 2 | 2,350,339 | +1,350,339 | no |
| 3 | 3,525,509 | +2,525,509 | no |
| 4 | 4,700,678 | +3,700,678 | no |
| 5 | 5,875,848 | +4,875,848 | no |
| 6 | 7,051,018 | +6,051,018 | no |
| 7 | 8,226,187 | +7,226,187 | no |
| 8 | 9,401,357 | +8,401,357 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.4014 | +1.4014 | no |
| 2 | 18.8027 | +10.8027 | no |
| 3 | 28.2041 | +20.2041 | no |
| 4 | 37.6054 | +29.6054 | no |
| 5 | 47.0068 | +39.0068 | no |
| 6 | 56.4081 | +48.4081 | no |
| 7 | 65.8095 | +57.8095 | no |
| 8 | 75.2109 | +67.2109 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8509 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0637 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2764 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7019 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5528 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,175,170 CNY (+175,170); the ticket's 4 lot(s) need 4,700,678 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.4014% (+1.4014pp); the ticket's 4 lot(s) need 37.6054%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,639.63 CNY | 80,000.00 CNY | 0.8543 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 374,558.52 CNY of annual vol against a 80,000.00 CNY budget -- **4.682x the budget**, 37.46% of capital; holding them inside the target would take 4,681,982 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,170,495 | +170,495 | no |
| 2 | 2,340,991 | +1,340,991 | no |
| 3 | 3,511,486 | +2,511,486 | no |
| 4 | 4,681,982 | +3,681,982 | no |
| 5 | 5,852,477 | +4,852,477 | no |
| 6 | 7,022,972 | +6,022,972 | no |
| 7 | 8,193,468 | +7,193,468 | no |
| 8 | 9,363,963 | +8,363,963 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3640 | +1.3640 | no |
| 2 | 18.7279 | +10.7279 | no |
| 3 | 28.0919 | +20.0919 | no |
| 4 | 37.4559 | +29.4559 | no |
| 5 | 46.8198 | +38.8198 | no |
| 6 | 56.1838 | +48.1838 | no |
| 7 | 65.5477 | +57.5477 | no |
| 8 | 74.9117 | +66.9117 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8543 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0679 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2815 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7087 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5630 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,170,495 CNY (+170,495); the ticket's 4 lot(s) need 4,681,982 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3640% (+1.3640pp); the ticket's 4 lot(s) need 37.4559%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

