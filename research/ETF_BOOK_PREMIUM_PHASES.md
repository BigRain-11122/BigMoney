# ETF book -- selection premium across decision phases

Question: the card's headline is +6.71pp/yr of selection premium on one decision calendar -- does that premium survive four phases of that calendar?

**Verdict**: level: the premium is positive on 4/4 phases (median +6.53pp/yr, floor 2.00) -- the card's headline is a level, not one decision sequence

| phase | start | decisions | book CAGR | static CAGR | premium pp | book Sharpe |
|---|---|---|---|---|---|---|
| 0 | 2020-01-02 | 85 | 9.57% | 2.86% | +6.71 | 0.99 |
| 1 | 2020-01-09 | 84 | 9.12% | 2.77% | +6.35 | 0.91 |
| 2 | 2020-01-16 | 84 | 8.38% | 3.29% | +5.09 | 0.84 |
| 3 | 2020-01-23 | 84 | 10.54% | 3.54% | +7.00 | 1.10 |

Premium: positive on 4/4 phases, median +6.53 pp/yr, range +5.09..+7.00 (+1.91 pp spread).

Ruler: the book's own CAGR spans 8.38%..10.54% across these phases (2.16 pp) -- compare the premium's spread against that before quoting any single number.

Control: phase 0 is the published window, so it must reproduce the published arm

## Caveats
- the static arm rides class equal-weight indices that rebalance daily at ZERO cost, so the premium is a LOWER bound on what the ranking adds -- unchanged from the face this one re-prices
- all four phases share one panel and one vintage of the data, so this measures calendar dependence, not data dependence
- the book's own phase spread is printed next to the premium: if the premium is smaller than that spread it cannot be told apart from calendar luck
- ETF pool is survival-filtered and both arms share the pool, so the bias cancels in the premium, not in the levels
