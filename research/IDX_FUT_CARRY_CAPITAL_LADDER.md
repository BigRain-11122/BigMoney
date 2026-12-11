# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-10** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-11T06:24:39

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 95,032.42 CNY | 80,000.00 CNY | 0.8418 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 380,129.68 CNY of annual vol against a 80,000.00 CNY budget -- **4.7516x the budget**, 38.01% of capital; holding them inside the target would take 4,751,621 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,187,905 | +187,905 | no |
| 2 | 2,375,810 | +1,375,810 | no |
| 3 | 3,563,716 | +2,563,716 | no |
| 4 | 4,751,621 | +3,751,621 | no |
| 5 | 5,939,526 | +4,939,526 | no |
| 6 | 7,127,432 | +6,127,432 | no |
| 7 | 8,315,337 | +7,315,337 | no |
| 8 | 9,503,242 | +8,503,242 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.5032 | +1.5032 | no |
| 2 | 19.0065 | +11.0065 | no |
| 3 | 28.5097 | +20.5097 | no |
| 4 | 38.0130 | +30.0130 | no |
| 5 | 47.5162 | +39.5162 | no |
| 6 | 57.0195 | +49.0195 | no |
| 7 | 66.5227 | +58.5227 | no |
| 8 | 76.0259 | +68.0259 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8418 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0523 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2627 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.6836 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5255 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,187,905 CNY (+187,905); the ticket's 4 lot(s) need 4,751,621 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.5032% (+1.5032pp); the ticket's 4 lot(s) need 38.0130%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,848.56 CNY | 80,000.00 CNY | 0.8524 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 375,394.24 CNY of annual vol against a 80,000.00 CNY budget -- **4.6924x the budget**, 37.54% of capital; holding them inside the target would take 4,692,428 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,173,107 | +173,107 | no |
| 2 | 2,346,214 | +1,346,214 | no |
| 3 | 3,519,321 | +2,519,321 | no |
| 4 | 4,692,428 | +3,692,428 | no |
| 5 | 5,865,535 | +4,865,535 | no |
| 6 | 7,038,642 | +6,038,642 | no |
| 7 | 8,211,749 | +7,211,749 | no |
| 8 | 9,384,856 | +8,384,856 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3849 | +1.3849 | no |
| 2 | 18.7697 | +10.7697 | no |
| 3 | 28.1546 | +20.1546 | no |
| 4 | 37.5394 | +29.5394 | no |
| 5 | 46.9243 | +38.9243 | no |
| 6 | 56.3091 | +48.3091 | no |
| 7 | 65.6940 | +57.6940 | no |
| 8 | 75.0788 | +67.0788 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8524 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0655 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2787 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7049 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5573 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,173,107 CNY (+173,107); the ticket's 4 lot(s) need 4,692,428 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3849% (+1.3849pp); the ticket's 4 lot(s) need 37.5394%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

