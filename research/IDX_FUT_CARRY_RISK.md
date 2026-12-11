# index-futures carry: what it is worth in risk units

Generated 2026-12-11T06:20:21 · evidence cutoff 2026-12-10 · `scripts/idx_fut_carry_risk.py`

The roll book (hold the deepest-open-interest contract, switch at the same close) is the one `idx_fut_real_nav` publishes in rupees of carry per year. This page asks the only question that allocates money: at the desk's own 8% volatility target, does that carry buy anything the adopted book does not already buy, and does it move with it?

## the book it is compared against

- nobond_vt08_adopted: 11.51% a year compounded, vol 10.32%, Sharpe 1.108, max drawdown -10.21%, worst year 1.57%, underwater run up to 207 bars
- the last drawdown **has not healed**: still under water for 86 bars at the last bar (a censored duration is not a fast recovery)

## each product, in its own risk units

| product | years | carry %/yr | vol % | Sharpe | max DD % | underwater bars (still open) | worst year % |
|---|---|---|---|---|---|---|---|
| IC | 8.09 | 8.84 | 5.91 | 1.462 | -5.64 | 174 (9) | -0.82 |
| IF | 8.09 | 3.70 | 4.46 | 0.837 | -6.55 | 300 (9) | -3.15 |
| IM | 4.36 | 10.30 | 6.82 | 1.471 | -5.05 | 122 (2) | 4.44 |
| IH | 8.09 | 2.52 | 4.47 | 0.580 | -7.42 | 479 (9) | -3.63 |
## the caliber the carry column rides on

Which days count as roll days moves the annualised carry by more than this sleeve's whole margin over the book, so the column above travels with both rulers the roll-mask face publishes for the same products (`results/idx_fut_roll_gap.json`, read, not recomputed). This face's own series performs every max-open-interest switch and drops no days, so neither ruler below is this face's own treatment.

| product | this face carry %/yr | threshold ruler %/yr | calendar ruler %/yr | rulers disagree by pp | roll days the threshold ruler misses |
|---|---|---|---|---|---|
| IC | 8.84 | 2.99 | 9.91 | 6.92 | 106 |
| IF | 3.70 | 1.82 | 5.97 | 4.14 | 110 |
| IM | 10.30 | 6.03 | 12.20 | 6.17 | 42 |
| IH | 2.52 | 1.38 | 5.50 | 4.12 | 106 |

- **IC**: the two published rulers disagree by 6.92 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IF**: the two published rulers disagree by 4.14 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IM**: the two published rulers disagree by 6.17 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.
- **IH**: the two published rulers disagree by 4.12 pp on the same window; a single carry figure inside that band is a caliber choice, not a measurement.

## at the desk's 8% volatility target

| product | leverage to 8% vol | carry %/yr | max DD % | corr with the book | best blend lam | blend Sharpe gain | verdict |
|---|---|---|---|---|---|---|---|
| IC | x1.35 | 12.05 | -7.61 | -0.042 | 0.30 | +0.329 | SLEEVE_CANDIDATE |
| IF | x1.79 | 6.58 | -11.63 | 0.047 | 0.30 | +0.137 | REFUSE |
| IM | x1.17 | 12.13 | -5.90 | -0.064 | 0.30 | +0.392 | SLEEVE_CANDIDATE |
| IH | x1.79 | 4.41 | -13.14 | 0.052 | 0.30 | +0.090 | REFUSE |

- **IC**: carry 12.05% at target risk, corr -0.042, blend Sharpe +0.329
- **IF**: at 8.0% vol the sleeve earns 6.58% against the book's 11.51%
- **IM**: carry 12.13% at target risk, corr -0.064, blend Sharpe +0.392
- **IH**: at 8.0% vol the sleeve earns 4.41% against the book's 11.51%

## the form this desk can actually hold

The daily spread above is futures minus index: it is the *excess* return, and isolating it needs a short leg on the index, which this desk cannot borrow. The implementable version of the same idea is owning the future **instead of** the matching ETF -- that is long the index too -- so the column that matters is the gap against the ETF itself over the same window.

| product | long the future %/yr | the matching ETF %/yr | gap pp | dividend drift pp | gap net of dividend pp |
|---|---|---|---|---|---|
| IC | 14.36 | 4.44 | +9.92 | 0.89 | +9.03 |
| IF | 6.20 | 2.49 | +3.71 | 1.80 | +1.91 |
| IM | 6.86 | -2.73 | +9.59 | 2.92 | +6.66 |
| IH | 3.71 | - | - | 0.00 | - |

The gap column is GROSS of a structural drift that is not a futures market reading: the ETF is paid the basket's cash dividend and the price index the future tracks is not. The drift column is the basis face's own C3 control arm (results/idx_fut_basis.json), measured on this repo's panel -- it is not a dividend announcement. Where that control could not be read the net column is blank, not equal to the gross one.
- **IC leg priced, level change disclosed**: 1 share conversion(s) removed (2015-04-15 x3.486); level change is not a return
- **IM leg priced, level change disclosed**: 1 share conversion(s) removed (2022-09-05 x2.763); level change is not a return
- **IH leg not priced**: no ETF mapped to this index in the panel, so there is nothing to price against -- an unread leg is printed as a refusal, not as a zero gap

## the same book filled at the next open

Every number above buys at the close it decides at. A desk decides after the close and fills the next session, so the book is re-run with the fill one session later at that session's open (both legs, rolls included), and the roll cost the cost face measured is subtracted. If the gap against the ETF only exists at closes, it is not a gap anyone can collect.

| product | futures open→open %/yr | ETF open→open %/yr | gap pp | gap at closes pp | gap after cost (file floor) pp | gap after cost (measured median) pp |
|---|---|---|---|---|---|---|
| IC | 13.91 | 4.74 | +9.17 | +9.92 | +9.05 | +6.77 |
| IF | 5.45 | 2.90 | +2.55 | +3.71 | +2.42 | +0.73 |
| IM | 6.72 | -2.59 | +9.31 | +9.59 | +9.23 | +7.82 |
| IH | 3.34 | - | - | - | - | - |
- **IC**: holds at both ends of the cost band: +9.05 pp/yr at the exchange file, +6.77 pp/yr at the measured median (63 rolls, drag 0.12 / 2.40 pp/yr)
- **IF**: holds at both ends of the cost band: +2.42 pp/yr at the exchange file, +0.73 pp/yr at the measured median (74 rolls, drag 0.14 / 1.82 pp/yr)
- **IM**: holds at both ends of the cost band: +9.23 pp/yr at the exchange file, +7.82 pp/yr at the measured median (23 rolls, drag 0.08 / 1.49 pp/yr)
- **IH**: no open-to-open gap is printed because the other leg could not be priced (no ETF is mapped to this index, so there is no other leg to price); that is a missing price, not a zero gap
- **IC leg priced, with the level change disclosed**: 1 share conversion(s) removed at the open (2015-04-15 x3.486); the level change is not a return
- **IM leg priced, with the level change disclosed**: 1 share conversion(s) removed at the open (2022-09-05 x2.763); the level change is not a return
- **IH leg not priced at the open**: no ETF is mapped to this index, so there is no other leg to price

## what one contract actually ties up (margin is an assumption)

Margin is not the capital: a book that cannot fund its own drawdown is not holding the position. Capital = margin + |max drawdown|, so the return on it is carry/(margin+DD) and the drawdown is DD/(margin+DD) of everything you put in.

| product | margin 10% | margin 12% | margin 15% |
|---|---|---|---|
| IC | 56.52% on capital, DD 36.06% | 50.11% on capital, DD 31.97% | 42.83% on capital, DD 27.32% |
| IF | 22.36% on capital, DD 39.57% | 19.95% on capital, DD 35.31% | 17.17% on capital, DD 30.39% |
| IM | 68.44% on capital, DD 33.54% | 60.41% on capital, DD 29.61% | 51.37% on capital, DD 25.18% |
| IH | 14.49% on capital, DD 42.61% | 13.00% on capital, DD 38.22% | 11.26% on capital, DD 33.11% |

### the same carry sized against the index's worst drawdown

The table above buffers the margin with the drawdown this window produced. That buffer is a property of the sample, not of the contract: the position is long the index, so the hole it can be asked to fund is the index's own worst drawdown over its full quoted history. Same carry, same margin, only the buffer changes -- and the buffer is the whole difference between a capital number you can finance and one you cannot.

| product | index worst DD % | margin 10% | margin 12% | margin 15% |
|---|---|---|---|---|
| IC | 72.42 | 10.72% on capital, DD 87.87% | 10.47% on capital, DD 85.78% | 10.11% on capital, DD 82.84% |
| IF | 72.30 | 4.50% on capital, DD 87.85% | 4.39% on capital, DD 85.77% | 4.24% on capital, DD 82.82% |
| IM | 72.35 | 12.51% on capital, DD 87.86% | 12.21% on capital, DD 85.77% | 11.79% on capital, DD 82.83% |
| IH | 72.41 | 3.06% on capital, DD 87.86% | 2.99% on capital, DD 85.78% | 2.89% on capital, DD 82.84% |

The four holes sit within 0.11 pp of each other (72.30 to 72.42): these indices fell in the same crisis, so the buffer is one market-wide number, not four independent ones -- holding several products does not shrink it.

## blend grid

(1-lam) x adopted book + lam x carry, rescaled to one 10% risk level so the columns are comparable: leverage is doing the risk normalisation, not the book.

**IC**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 11.08 | 10.00 | 1.108 | -9.91 |
| 0.10 | x1.08 | 12.01 | 10.00 | 1.201 | -9.79 |
| 0.20 | x1.21 | 13.11 | 10.00 | 1.310 | -9.60 |
| 0.30 | x1.36 | 14.37 | 10.00 | 1.437 | -9.27 |

**IF**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 11.08 | 10.00 | 1.108 | -9.91 |
| 0.10 | x1.07 | 11.48 | 10.00 | 1.148 | -9.80 |
| 0.20 | x1.20 | 11.94 | 10.00 | 1.194 | -9.63 |
| 0.30 | x1.35 | 12.45 | 10.00 | 1.245 | -9.37 |

**IM**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x1.02 | 15.03 | 10.00 | 1.503 | -10.42 |
| 0.10 | x1.14 | 16.20 | 10.00 | 1.620 | -10.24 |
| 0.20 | x1.27 | 17.52 | 10.00 | 1.752 | -9.93 |
| 0.30 | x1.42 | 18.95 | 10.00 | 1.895 | -9.42 |

**IH**

| lam | leverage | ann % | vol % | Sharpe | max DD % |
|---|---|---|---|---|---|
| 0.00 | x0.97 | 11.08 | 10.00 | 1.108 | -9.91 |
| 0.10 | x1.07 | 11.36 | 10.00 | 1.136 | -9.82 |
| 0.20 | x1.20 | 11.66 | 10.00 | 1.166 | -9.67 |
| 0.30 | x1.35 | 11.98 | 10.00 | 1.198 | -9.44 |

## honest limits

- every reading is in-sample; this page says whether the sleeve is worth pricing forward, not whether it will earn.
- the carry series is futures-minus-index on the quote source's closes, with the roll performed at one close; a broker's fill and the margin surcharge are not in it.
- correlation is measured on shared calendar days only; a product whose contract history is short is judged on fewer days, printed per row.
- a sleeve candidate here is a candidate for the **hedged** sleeve. Without the short leg the same carry is only available bundled with index risk, which is what the two-column gap above prices.
- the sleeve candidate test uses the book's own realised vol, so a change in the book's risk engine moves this verdict without touching the carry.

