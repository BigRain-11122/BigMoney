# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-03** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-04T16:31:38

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
| 1,000,000 CNY | 8% | 93,706.98 CNY | 80,000.00 CNY | 0.8537 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 374,827.92 CNY of annual vol against a 80,000.00 CNY budget -- **4.6853x the budget**, 37.48% of capital; holding them inside the target would take 4,685,349 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,171,337 | +171,337 | no |
| 2 | 2,342,674 | +1,342,674 | no |
| 3 | 3,514,012 | +2,514,012 | no |
| 4 | 4,685,349 | +3,685,349 | no |
| 5 | 5,856,686 | +4,856,686 | no |
| 6 | 7,028,024 | +6,028,024 | no |
| 7 | 8,199,361 | +7,199,361 | no |
| 8 | 9,370,698 | +8,370,698 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3707 | +1.3707 | no |
| 2 | 18.7414 | +10.7414 | no |
| 3 | 28.1121 | +20.1121 | no |
| 4 | 37.4828 | +29.4828 | no |
| 5 | 46.8535 | +38.8535 | no |
| 6 | 56.2242 | +48.2242 | no |
| 7 | 65.5949 | +57.5949 | no |
| 8 | 74.9656 | +66.9656 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8537 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0672 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2806 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7075 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5612 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,171,337 CNY (+171,337); the ticket's 4 lot(s) need 4,685,349 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3707% (+1.3707pp); the ticket's 4 lot(s) need 37.4828%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

