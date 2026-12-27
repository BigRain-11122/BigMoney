# ETF book -- selection premium across decision phases

Question: the card's headline is +6.85pp/yr of selection premium on one decision calendar -- does that premium survive four phases of that calendar?

**Verdict**: level: the premium is positive on 4/4 phases (median +6.62pp/yr, floor 2.00) -- the card's headline is a level, not one decision sequence

| phase | start | decisions | book CAGR | static CAGR | premium pp | book Sharpe |
|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 85 | 9.54% | 2.69% | +6.85 | 0.99 |
| 1 | 2020-01-09 | 85 | 8.95% | 2.56% | +6.39 | 0.89 |
| 2 | 2020-01-16 | 85 | 8.40% | 3.07% | +5.33 | 0.85 |
| 3 | 2020-01-23 | 84 | 10.50% | 3.36% | +7.14 | 1.10 |

Premium: positive on 4/4 phases, median +6.62 pp/yr, range +5.33..+7.14 (+1.81 pp spread).

Ruler: the book's own CAGR spans 8.40%..10.50% across these phases (2.10 pp) -- compare the premium's spread against that before quoting any single number.

Control: phase 0 is the published window, so it must reproduce the published arm

## Caveats
- the static arm rides class equal-weight indices that rebalance daily at ZERO cost, so the premium is a LOWER bound on what the ranking adds -- unchanged from the face this one re-prices
- all four phases share one panel and one vintage of the data, so this measures calendar dependence, not data dependence
- the book's own phase spread is printed next to the premium: if the premium is smaller than that spread it cannot be told apart from calendar luck
- ETF pool is survival-filtered and both arms share the pool, so the bias cancels in the premium, not in the levels
