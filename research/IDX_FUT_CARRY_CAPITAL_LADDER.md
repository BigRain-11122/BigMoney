# the carry sleeve: an 8% vol target on a 1,000,000 book is not an integer

evidence cutoff: **2026-12-25** | source: `results/idx_fut_carry_paper/SIZING.json` | generated 2026-12-26T21:00:09

One lot's annualised vol, hedged to the discount, is the whole input here; the face does not re-derive it. 
A fraction of a lot is printed as arithmetic and never as a position: a futures contract is not divisible.

## IC

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 94,866.96 CNY | 80,000.00 CNY | 0.8433 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 379,467.84 CNY of annual vol against a 80,000.00 CNY budget -- **4.7433x the budget**, 37.95% of capital; holding them inside the target would take 4,743,348 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,185,837 | +185,837 | no |
| 2 | 2,371,674 | +1,371,674 | no |
| 3 | 3,557,511 | +2,557,511 | no |
| 4 | 4,743,348 | +3,743,348 | no |
| 5 | 5,929,185 | +4,929,185 | no |
| 6 | 7,115,022 | +6,115,022 | no |
| 7 | 8,300,859 | +7,300,859 | no |
| 8 | 9,486,696 | +8,486,696 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.4867 | +1.4867 | no |
| 2 | 18.9734 | +10.9734 | no |
| 3 | 28.4601 | +20.4601 | no |
| 4 | 37.9468 | +29.9468 | no |
| 5 | 47.4335 | +39.4335 | no |
| 6 | 56.9202 | +48.9202 | no |
| 7 | 66.4069 | +58.4069 | no |
| 8 | 75.8936 | +67.8936 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8433 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0541 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2649 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.6866 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5299 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,185,837 CNY (+185,837); the ticket's 4 lot(s) need 4,743,348 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.4867% (+1.4867pp); the ticket's 4 lot(s) need 37.9468%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

## IM

| capital | target | vol of 1 lot (hedged) | budget at target | lots (fraction) |
|---|---|---|---|---|
| 1,000,000 CNY | 8% | 93,710.85 CNY | 80,000.00 CNY | 0.8537 |

**The same sentence, read three ways at this capital and target: `0` / `1` / `4` lots** (vol <= target / nearest integer / the ticket's own size). Verdict: **THE_RULER_DECIDES_THE_LOTS**.

The ticket's 4 lot(s) carry 374,843.40 CNY of annual vol against a 80,000.00 CNY budget -- **4.6855x the budget**, 37.48% of capital; holding them inside the target would take 4,685,542 CNY of capital.

### capital ladder (k lots at the stated target)

| lots | capital needed (CNY) | vs the book's capital | affordable |
|---|---|---|---|
| 1 | 1,171,386 | +171,386 | no |
| 2 | 2,342,771 | +1,342,771 | no |
| 3 | 3,514,157 | +2,514,157 | no |
| 4 | 4,685,542 | +3,685,542 | no |
| 5 | 5,856,928 | +4,856,928 | no |
| 6 | 7,028,314 | +6,028,314 | no |
| 7 | 8,199,699 | +7,199,699 | no |
| 8 | 9,371,085 | +8,371,085 | no |

### target ladder (k lots at the stated capital)

| lots | target that would be (%) | vs the stated target (pp) | achievable |
|---|---|---|---|
| 1 | 9.3711 | +1.3711 | no |
| 2 | 18.7422 | +10.7422 | no |
| 3 | 28.1133 | +20.1133 | no |
| 4 | 37.4843 | +29.4843 | no |
| 5 | 46.8554 | +38.8554 | no |
| 6 | 56.2265 | +48.2265 | no |
| 7 | 65.5976 | +57.5976 | no |
| 8 | 74.9687 | +66.9687 | no |

### capital x target -> whole lots (vol <= target)

| capital (CNY) | 4% | 6% | 8% | 9% | 10% | 12% | lots at the book's 8% (fraction) |
|---|---|---|---|---|---|---|---|
| 1,000,000 | 0 | 0 | 0 | 0 | 1 | 1 | 0.8537 |
| 1,250,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.0671 |
| 1,500,000 | 0 | 0 | 1 | 1 | 1 | 1 | 1.2805 |
| 2,000,000 | 0 | 1 | 1 | 1 | 2 | 2 | 1.7074 |
| 3,000,000 | 1 | 1 | 2 | 2 | 3 | 3 | 2.5611 |

### the three roads, each with its price

- **A keep 8%, raise the capital**: 1 lot needs 1,171,386 CNY (+171,386); the ticket's 4 lot(s) need 4,685,542 CNY.
- **B keep 1,000,000 CNY, lower the target**: 1 lot needs 9.3711% (+1.3711pp); the ticket's 4 lot(s) need 37.4843%.
- **C keep both**: 0 lot(s) -- the sleeve is not expressible at this rung and simply does not trade.

The three roads are not a preference ordering: A spends capital, B spends risk, C spends the sleeve. Picking one changes the specification (either the capital rung or the vol target), so this face prints their prices and stops there.

