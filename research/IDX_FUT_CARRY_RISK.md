# index-futures carry: what it is worth in risk units

Generated 2026-12-03T07:45:39 · evidence cutoff 2026-12-02 · `scripts/idx_fut_carry_risk.py`

The roll book (hold the deepest-open-interest contract, switch at the same close) is the one `idx_fut_real_nav` publishes in rupees of carry per year. This page asks the only question that allocates money: at the desk's own 8% volatility target, does that carry buy anything the adopted book does not already buy, and does it move with it?

## the book it is compared against

- nobond_vt08_adopted: 11.58% a year compounded, vol 10.33%, Sharpe 1.113, max drawdown -10.21%, worst year 1.75%, underwater run up to 207 bars
- the last drawdown **has not healed**: still under water for 80 bars at the last bar (a censored duration is not a fast recovery)

## each product, in its own risk units

| product | years | carry %/yr | vol % | Sharpe | max DD % | underwater bars (still open) | worst year % |
|---|---|---|---|---|---|---|---|
| IC | 8.07 | 8.77 | 5.91 | 1.451 | -5.64 | 174 (3) | -0.82 |
| IF | 8.07 | 3.67 | 4.46 | 0.830 | -6.55 | 300 (3) | -3.15 |
| IM | 4.33 | 10.22 | 6.83 | 1.459 | -5.05 | 122 (1) | 4.44 |
| IH | 8.07 | 2.49 | 4.48 | 0.573 | -7.42 | 479 (3) | -3.63 |
## the caliber the carry column rides on

Which days count as roll days moves the annualised carry by more than this sleeve's whole margin over the book, so the column above travels with both rulers the roll-mask face publishes for the same products (`results/idx_fut_roll_gap.json`, read, not recomputed). This face's own series performs every max-open-interest switch and drops no days, so neither ruler below is this face's own treatment.

| product | this face carry %/yr | threshold ruler %/yr | calendar ruler %/yr | rulers disagree by pp | roll days the threshold ruler misses |
|---|---|---|---|---|---|
| IC | 8.77 | 2.92 | 9.86 | 6.94 | 106 |
| IF | 3.67 | 1.80 | 5.95 | 4.15 | 110 |
| IM | 10.22 | 5.94 | 12.14 | 6.21 | 42 |
| IH | 2.49 | 1.35 | 5.49 | 4.13 | 106 |

- **IC**: the two published rulers disagree by 6.94 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IF**: the two published rulers disagree by 4.15 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IM**: the two published rulers disagree by 6.21 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IH**: the two published rulers disagree by 4.13 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.

## at the desk's 8% volatility target

| product | leverage to 8% vol | carry %/yr | max DD % | corr with the book | best blend lam | blend Sharpe gain | verdict |
|---|---|---|---|---|---|---|---|
| IC | x1.35 | 11.95 | -7.61 | -0.041 | 0.30 | +0.325 | SLEEVE_CANDIDATE |
| IF | x1.79 | 6.52 | -11.62 | 0.049 | 0.30 | +0.135 | REFUSE |
| IM | x1.17 | 12.02 | -5.89 | -0.063 | 0.30 | +0.388 | SLEEVE_CANDIDATE |
| IH | x1.79 | 4.35 | -13.13 | 0.053 | 0.30 | +0.088 | REFUSE |

- **IC**: carry 11.95% at target risk, corr -0.041, blend Sharpe +0.325
- **IF**: at 8.0% vol the sleeve earns 6.52% against the book's 11.58%
- **IM**: carry 12.02% at target risk, corr -0.063, blend Sharpe +0.388
- **IH**: at 8.0% vol the sleeve earns 4.35% against the book's 11.58%

## the form this desk can actually hold

The daily spread above is futures minus index: it is the *excess* return, and isolating it needs a short leg on the index, which this desk cannot borrow. The implementable version of the same idea is owning the future **instead of** the matching ETF -- that is long the index too -- so the column that matters is the gap against the ETF itself over the same window.

| product | long the future %/yr | the matching ETF %/yr | gap pp | dividend drift pp | gap net of dividend pp |
|---|---|---|---|---|---|
| IC | 14.33 | 4.47 | +9.86 | 0.88 | +8.98 |
| IF | 6.37 | 2.68 | +3.69 | 1.80 | +1.89 |
| IM | 7.14 | -2.44 | +9.58 | 2.92 | +6.66 |
| IH | 3.75 | - | - | 0.00 | - |

The gap column is GROSS of a structural drift that is not a futures market reading: the ETF is paid the basket's cash dividend and the price index the future tracks is not. The drift column is the basis face's own C3 control arm (results/idx_fut_basis.json), measured on this repo's panel -- it is not a dividend announcement. Where that control could not be read the net column is blank, not equal to the gross one.
- **IC leg priced, level change disclosed**: 1 share conversion(s) removed (2015-04-15 x3.486); level change is not a return
- **IM leg priced, level change disclosed**: 1 share conversion(s) removed (2022-09-05 x2.763); level change is not a return
- **IH leg not priced**: no ETF mapped to this index in the panel, so there is nothing to price against -- an unread leg is printed as a refusal, not as a zero gap

## the same book filled at the next open

Every number above buys at the close it decides at. A desk decides after the close and fills the next session, so the book is re-run with the fill one session later at that session's open (both legs, rolls included), and the roll cost the cost face measured is subtracted. If the gap against the ETF only exists at closes, it is not a gap anyone can collect.

| product | futures open→open %/yr | ETF open→open %/yr | gap pp | gap at closes pp | gap after cost (file floor) pp | gap after cost (measured median) pp |
|---|---|---|---|---|---|---|
| IC | 13.96 | 4.76 | +9.20 | +9.86 | +9.08 | +6.79 |
| IF | 5.70 | 3.16 | +2.54 | +3.69 | +2.41 | +0.72 |
| IM | 7.12 | -2.34 | +9.45 | +9.58 | +9.37 | +7.95 |
| IH | 3.39 | - | - | - | - | - |
- **IC**: holds at both ends of the cost band: +9.08 pp/yr at the exchange file, +6.79 pp/yr at the measured median (63 rolls, drag 0.12 / 2.41 pp/yr)
- **IF**: holds at both ends of the cost band: +2.41 pp/yr at the exchange file, +0.72 pp/yr at the measured median (74 rolls, drag 0.14 / 1.82 pp/yr)
- **IM**: holds at both ends of the cost band: +9.37 pp/yr at the exchange file, +7.95 pp/yr at the measured median (23 rolls, drag 0.08 / 1.50 pp/yr)
- **IH**: no open-to-open gap is printed because the other leg could not be priced (no ETF is mapped to this index, so there is no other leg to price); that is a missing price, not a zero gap
- **IC leg priced, with the level change disclosed**: 1 share conversion(s) removed at the open (2015-04-15 x3.486); the level change is not a return
- **IM leg priced, with the level change disclosed**: 1 share conversion(s) removed at the open (2022-09-05 x2.763); the level change is not a return
- **IH leg not priced at the open**: no ETF is mapped to this index, so there is no other leg to price

## what one contract actually ties up (margin is an assumption)

Margin is not the capital: a book that cannot fund its own drawdown is not holding the position. Capital = margin + |max drawdown|, so the return on it is carry/(margin+DD) and the drawdown is DD/(margin+DD) of everything you put in.

| product | margin 10% | margin 12% | margin 15% |
|---|---|---|---|
| IC | 56.06% on capital, DD 36.06% | 49.70% on capital, DD 31.97% | 42.48% on capital, DD 27.32% |
| IF | 22.18% on capital, DD 39.57% | 19.79% on capital, DD 35.31% | 17.03% on capital, DD 30.39% |
| IM | 67.93% on capital, DD 33.54% | 59.96% on capital, DD 29.61% | 50.99% on capital, DD 25.18% |
| IH | 14.31% on capital, DD 42.61% | 12.84% on capital, DD 38.22% | 11.12% on capital, DD 33.11% |

### the same carry sized against the index's worst drawdown

The table above buffers the margin with the drawdown this window produced. That buffer is a property of the sample, not of the contract: the position is long the index, so the hole it can be asked to fund is the index's own worst drawdown over its full quoted history. Same carry, same margin, only the buffer changes -- and the buffer is the whole difference between a capital number you can finance and one you cannot.

| product | index worst DD % | margin 10% | margin 12% | margin 15% |
|---|---|---|---|---|
| IC | 72.42 | 10.64% on capital, DD 87.87% | 10.38% on capital, DD 85.78% | 10.03% on capital, DD 82.84% |
| IF | 72.30 | 4.46% on capital, DD 87.85% | 4.35% on capital, DD 85.77% | 4.20% on capital, DD 82.82% |
| IM | 72.35 | 12.41% on capital, DD 87.86% | 12.12% on capital, DD 85.77% | 11.70% on capital, DD 82.83% |
| IH | 72.41 | 3.03% on capital, DD 87.86% | 2.96% on capital, DD 85.78% | 2.85% on capital, DD 82.84% |

The four holes sit within 0.11 pp of each other (72.30 to 72.42): these indices fell in the same crisis, so the buffer is one market-wide number, not four independent ones -- holding several products does not shrink it.

## blend grid

(1-lam) x adopted book + lam x carry, rescaled to one 10% risk level so the columns are comparable: leverage is doing the risk normalisation, not the book.

**IC**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 11.12 | 10.00 | 1.113 | -9.90 |
| 0.10 | x1.08 | 12.05 | 10.00 | 1.205 | -9.79 |
| 0.20 | x1.21 | 13.13 | 10.00 | 1.313 | -9.59 |
| 0.30 | x1.36 | 14.38 | 10.00 | 1.438 | -9.26 |

**IF**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 11.12 | 10.00 | 1.113 | -9.90 |
| 0.10 | x1.07 | 11.52 | 10.00 | 1.152 | -9.79 |
| 0.20 | x1.20 | 11.97 | 10.00 | 1.197 | -9.62 |
| 0.30 | x1.35 | 12.48 | 10.00 | 1.248 | -9.36 |

**IM**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x1.02 | 15.12 | 10.00 | 1.512 | -10.41 |
| 0.10 | x1.14 | 16.28 | 10.00 | 1.628 | -10.23 |
| 0.20 | x1.27 | 17.59 | 10.00 | 1.759 | -9.92 |
| 0.30 | x1.42 | 19.00 | 10.00 | 1.900 | -9.40 |

**IH**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 11.12 | 10.00 | 1.113 | -9.90 |
| 0.10 | x1.07 | 11.40 | 10.00 | 1.140 | -9.81 |
| 0.20 | x1.20 | 11.69 | 10.00 | 1.169 | -9.66 |
| 0.30 | x1.35 | 12.01 | 10.00 | 1.201 | -9.43 |

## honest limits

- every reading is in-sample; this page says whether the sleeve is worth pricing forward, not whether it will earn.
- the carry series is futures-minus-index on the quote source's closes, with the roll performed at one close; a broker's fill and the margin surcharge are not in it.
- correlation is measured on shared calendar days only; a product whose contract history is short is judged on fewer days, printed per row.
- a sleeve candidate here is a candidate for the **hedged** sleeve. Without the short leg the same carry is only available bundled with index risk, which is what the two-column gap above prices.
- the sleeve candidate test uses the book's own realised vol, so a change in the book's risk engine moves this verdict without touching the carry.

