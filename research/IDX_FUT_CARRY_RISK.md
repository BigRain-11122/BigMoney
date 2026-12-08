# index-futures carry: what it is worth in risk units

Generated 2026-12-08T18:08:37 · evidence cutoff 2026-12-08 · `scripts/idx_fut_carry_risk.py`

The roll book (hold the deepest-open-interest contract, switch at the same close) is the one `idx_fut_real_nav` publishes in rupees of carry per year. This page asks the only question that allocates money: at the desk's own 8% volatility target, does that carry buy anything the adopted book does not already buy, and does it move with it?

## the book it is compared against

- nobond_vt08_adopted: 11.46% a year compounded, vol 10.32%, Sharpe 1.103, max drawdown -10.21%, worst year 1.12%, underwater run up to 207 bars
- the last drawdown **has not healed**: still under water for 84 bars at the last bar (a censored duration is not a fast recovery)

## each product, in its own risk units

| product | years | carry %/yr | vol % | Sharpe | max DD % | underwater bars (still open) | worst year % |
|---|---|---|---|---|---|---|---|
| IC | 8.08 | 8.84 | 5.92 | 1.461 | -5.64 | 174 (6) | -0.82 |
| IF | 8.08 | 3.67 | 4.46 | 0.831 | -6.55 | 300 (6) | -3.15 |
| IM | 4.34 | 10.31 | 6.83 | 1.471 | -5.05 | 122 (0) | 4.44 |
| IH | 8.08 | 2.48 | 4.47 | 0.571 | -7.42 | 479 (6) | -3.63 |
## the caliber the carry column rides on

Which days count as roll days moves the annualised carry by more than this sleeve's whole margin over the book, so the column above travels with both rulers the roll-mask face publishes for the same products (`results/idx_fut_roll_gap.json`, read, not recomputed). This face's own series performs every max-open-interest switch and drops no days, so neither ruler below is this face's own treatment.

| product | this face carry %/yr | threshold ruler %/yr | calendar ruler %/yr | rulers disagree by pp | roll days the threshold ruler misses |
|---|---|---|---|---|---|
| IC | 8.84 | 2.98 | 9.91 | 6.93 | 106 |
| IF | 3.67 | 1.80 | 5.95 | 4.15 | 110 |
| IM | 10.31 | 6.03 | 12.22 | 6.19 | 42 |
| IH | 2.48 | 1.35 | 5.47 | 4.12 | 106 |

- **IC**: the two published rulers disagree by 6.93 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IF**: the two published rulers disagree by 4.15 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IM**: the two published rulers disagree by 6.19 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IH**: the two published rulers disagree by 4.12 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.

## at the desk's 8% volatility target

| product | leverage to 8% vol | carry %/yr | max DD % | corr with the book | best blend lam | blend Sharpe gain | verdict |
|---|---|---|---|---|---|---|---|
| IC | x1.35 | 12.04 | -7.61 | -0.042 | 0.30 | +0.329 | SLEEVE_CANDIDATE |
| IF | x1.79 | 6.53 | -11.62 | 0.047 | 0.30 | +0.136 | REFUSE |
| IM | x1.17 | 12.13 | -5.89 | -0.065 | 0.30 | +0.392 | SLEEVE_CANDIDATE |
| IH | x1.79 | 4.33 | -13.14 | 0.052 | 0.30 | +0.088 | REFUSE |

- **IC**: carry 12.04% at target risk, corr -0.042, blend Sharpe +0.329
- **IF**: at 8.0% vol the sleeve earns 6.53% against the book's 11.46%
- **IM**: carry 12.13% at target risk, corr -0.065, blend Sharpe +0.392
- **IH**: at 8.0% vol the sleeve earns 4.33% against the book's 11.46%

## the form this desk can actually hold

The daily spread above is futures minus index: it is the *excess* return, and isolating it needs a short leg on the index, which this desk cannot borrow. The implementable version of the same idea is owning the future **instead of** the matching ETF -- that is long the index too -- so the column that matters is the gap against the ETF itself over the same window.

| product | long the future %/yr | the matching ETF %/yr | gap pp | dividend drift pp | gap net of dividend pp |
|---|---|---|---|---|---|
| IC | 13.92 | 4.02 | +9.90 | 0.88 | +9.02 |
| IF | 6.10 | 2.40 | +3.70 | 1.79 | +1.90 |
| IM | 6.03 | -3.53 | +9.56 | 2.96 | +6.59 |
| IH | 3.66 | - | - | 0.00 | - |

The gap column is GROSS of a structural drift that is not a futures market reading: the ETF is paid the basket's cash dividend and the price index the future tracks is not. The drift column is the basis face's own C3 control arm (results/idx_fut_basis.json), measured on this repo's panel -- it is not a dividend announcement. Where that control could not be read the net column is blank, not equal to the gross one.
- **IC leg priced, level change disclosed**: 1 share conversion(s) removed (2015-04-15 x3.486); level change is not a return
- **IM leg priced, level change disclosed**: 1 share conversion(s) removed (2022-09-05 x2.763); level change is not a return
- **IH leg not priced**: no ETF mapped to this index in the panel, so there is nothing to price against -- an unread leg is printed as a refusal, not as a zero gap

## the same book filled at the next open

Every number above buys at the close it decides at. A desk decides after the close and fills the next session, so the book is re-run with the fill one session later at that session's open (both legs, rolls included), and the roll cost the cost face measured is subtracted. If the gap against the ETF only exists at closes, it is not a gap anyone can collect.

| product | futures open→open %/yr | ETF open→open %/yr | gap pp | gap at closes pp | gap after cost (file floor) pp | gap after cost (measured median) pp |
|---|---|---|---|---|---|---|
| IC | 13.58 | 4.42 | +9.16 | +9.90 | +9.04 | +6.76 |
| IF | 5.36 | 2.86 | +2.50 | +3.70 | +2.36 | +0.68 |
| IM | 6.21 | -3.14 | +9.36 | +9.56 | +9.28 | +7.86 |
| IH | 3.30 | - | - | - | - | - |
- **IC**: holds at both ends of the cost band: +9.04 pp/yr at the exchange file, +6.76 pp/yr at the measured median (63 rolls, drag 0.12 / 2.40 pp/yr)
- **IF**: holds at both ends of the cost band: +2.36 pp/yr at the exchange file, +0.68 pp/yr at the measured median (74 rolls, drag 0.14 / 1.82 pp/yr)
- **IM**: holds at both ends of the cost band: +9.28 pp/yr at the exchange file, +7.86 pp/yr at the measured median (23 rolls, drag 0.08 / 1.50 pp/yr)
- **IH**: no open-to-open gap is printed because the other leg could not be priced (no ETF is mapped to this index, so there is no other leg to price); that is a missing price, not a zero gap
- **IC leg priced, with the level change disclosed**: 1 share conversion(s) removed at the open (2015-04-15 x3.486); the level change is not a return
- **IM leg priced, with the level change disclosed**: 1 share conversion(s) removed at the open (2022-09-05 x2.763); the level change is not a return
- **IH leg not priced at the open**: no ETF is mapped to this index, so there is no other leg to price

## what one contract actually ties up (margin is an assumption)

Margin is not the capital: a book that cannot fund its own drawdown is not holding the position. Capital = margin + |max drawdown|, so the return on it is carry/(margin+DD) and the drawdown is DD/(margin+DD) of everything you put in.

| product | margin 10% | margin 12% | margin 15% |
|---|---|---|---|
| IC | 56.52% on capital, DD 36.06% | 50.11% on capital, DD 31.97% | 42.83% on capital, DD 27.32% |
| IF | 22.20% on capital, DD 39.57% | 19.80% on capital, DD 35.31% | 17.05% on capital, DD 30.39% |
| IM | 68.54% on capital, DD 33.54% | 60.50% on capital, DD 29.61% | 51.44% on capital, DD 25.18% |
| IH | 14.24% on capital, DD 42.61% | 12.78% on capital, DD 38.22% | 11.07% on capital, DD 33.11% |

### the same carry sized against the index's worst drawdown

The table above buffers the margin with the drawdown this window produced. That buffer is a property of the sample, not of the contract: the position is long the index, so the hole it can be asked to fund is the index's own worst drawdown over its full quoted history. Same carry, same margin, only the buffer changes -- and the buffer is the whole difference between a capital number you can finance and one you cannot.

| product | index worst DD % | margin 10% | margin 12% | margin 15% |
|---|---|---|---|---|
| IC | 72.42 | 10.72% on capital, DD 87.87% | 10.47% on capital, DD 85.78% | 10.11% on capital, DD 82.84% |
| IF | 72.30 | 4.46% on capital, DD 87.85% | 4.36% on capital, DD 85.77% | 4.21% on capital, DD 82.82% |
| IM | 72.35 | 12.52% on capital, DD 87.86% | 12.23% on capital, DD 85.77% | 11.81% on capital, DD 82.83% |
| IH | 72.41 | 3.01% on capital, DD 87.86% | 2.94% on capital, DD 85.78% | 2.84% on capital, DD 82.84% |

The four holes sit within 0.11 pp of each other (72.30 to 72.42): these indices fell in the same crisis, so the buffer is one market-wide number, not four independent ones -- holding several products does not shrink it.

## blend grid

(1-lam) x adopted book + lam x carry, rescaled to one 10% risk level so the columns are comparable: leverage is doing the risk normalisation, not the book.

**IC**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 10.99 | 10.00 | 1.099 | -9.90 |
| 0.10 | x1.08 | 11.92 | 10.00 | 1.192 | -9.79 |
| 0.20 | x1.21 | 13.01 | 10.00 | 1.301 | -9.59 |
| 0.30 | x1.36 | 14.28 | 10.00 | 1.428 | -9.27 |

**IF**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 10.99 | 10.00 | 1.099 | -9.90 |
| 0.10 | x1.07 | 11.39 | 10.00 | 1.139 | -9.79 |
| 0.20 | x1.20 | 11.84 | 10.00 | 1.184 | -9.62 |
| 0.30 | x1.35 | 12.35 | 10.00 | 1.235 | -9.36 |

**IM**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x1.02 | 14.89 | 10.00 | 1.489 | -10.41 |
| 0.10 | x1.14 | 16.06 | 10.00 | 1.606 | -10.23 |
| 0.20 | x1.27 | 17.38 | 10.00 | 1.738 | -9.92 |
| 0.30 | x1.42 | 18.81 | 10.00 | 1.881 | -9.41 |

**IH**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 10.99 | 10.00 | 1.099 | -9.90 |
| 0.10 | x1.07 | 11.26 | 10.00 | 1.126 | -9.81 |
| 0.20 | x1.20 | 11.56 | 10.00 | 1.156 | -9.67 |
| 0.30 | x1.35 | 11.87 | 10.00 | 1.187 | -9.44 |

## honest limits

- every reading is in-sample; this page says whether the sleeve is worth pricing forward, not whether it will earn.
- the carry series is futures-minus-index on the quote source's closes, with the roll performed at one close; a broker's fill and the margin surcharge are not in it.
- correlation is measured on shared calendar days only; a product whose contract history is short is judged on fewer days, printed per row.
- a sleeve candidate here is a candidate for the **hedged** sleeve. Without the short leg the same carry is only available bundled with index risk, which is what the two-column gap above prices.
- the sleeve candidate test uses the book's own realised vol, so a change in the book's risk engine moves this verdict without touching the carry.

