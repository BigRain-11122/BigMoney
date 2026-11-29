# The 8% promise: what the book delivers, and what keeping it would cost

A machine-generated page. Every number below is derived by `scripts/etf_book_vol_promise.py` and re-checked by `--check`; edit the script, never this file.

evidence_cutoff 2026-11-27 | universe 1539 ETFs | flips repaired 169 | arms 7

## 1. The promise and what arrived

| arm | cagr | vol | vol / 8% | sharpe | maxdd | mean size |
|---|---|---|---|---|---|---|
| standing_60 | 10.94% | 10.51% | 1.31x | 1.080 | -10.56% | 0.70 |
| hook_60 | 10.94% | 10.51% | 1.31x | 1.080 | -10.56% | 0.70 |
| cov20 | 12.99% | 11.00% | 1.38x | 1.211 | -11.82% | 0.73 |
| cov120 | 8.76% | 9.70% | 1.21x | 0.950 | -10.00% | 0.67 |
| ewma20 | 10.84% | 11.10% | 1.39x | 1.021 | -12.95% | 0.74 |
| worst_of | 11.01% | 9.83% | 1.23x | 1.155 | -10.33% | 0.65 |
| standing_calibrated | 8.67% | 8.21% | 1.03x | 1.096 | -8.12% | 0.55 |

`THE_BOOK_DELIVERS_MORE_VOL_THAN_IT_PROMISES` -- the production candidate promises 8% and delivers **10.51%** (1.31x).

## 2. Where the miss lives

| bucket | periods | share of days | share of squared moves | mean realised vol |
|---|---|---|---|---|
| STARTUP_AT_FULL_SIZE | 0 | 0.0% | 0.0% | n/a |
| FULL_SIZE_BECAUSE_CALM | 13 | 15.6% | 15.2% | 9.21% |
| SIZED_DOWN | 71 | 84.4% | 84.8% | 9.39% |

Of 84 rebalance periods, **36.9%** realised above 1.25x the target and **53.6%** above 1.00x; median 1.02x, p95 2.31x, worst 3.75x (2020-01-02).

The estimator's own error -- the RAW book's realised vol over what the estimate said, scored after the fact, so both sit on the same ruler: median **1.03x**, mean 1.20x, and in **57.1%** of periods the estimate was below what then arrived -- `THE_ESTIMATE_IS_CALIBRATED`.

## 2b. Why a calibrated estimator still misses

Volatility is a quadratic average, so the middle of the distribution and the average of it are two different numbers. In the typical period the estimate is right (median 1.02x) and 39 of 84 periods sit at or below the target; but **9.5%** of periods realised more than twice the target and the worst (start 2020-01-02) realised **3.75x**. Weighted by time the realised vol comes to **1.31x** the target while the typical period is on it -- the distance between those two numbers is the whole story. The headline is not built from the typical period; it is built from the tail, and the tail is exactly when size matters.

## 3. What closing the gap costs

Every alternative runs on the identical picks, weights, cost and calendar; the only number that changes is the one that sets size. `as run` is what the arm actually held; `at the same size` is the same arm rescaled to the standing book's delivered vol, because a rule that simply runs bigger is a leverage change, not a better estimate.

| arm | as run: cagr vs standing (pp) | 95% interval | at the same size: cagr (pp) | 95% interval | sharpe | maxdd (pp) | overshoot share | delivered / 8% |
|---|---|---|---|---|---|---|---|---|
| hook_60 | +0.00 | [+0.00, +0.00] | +0.00 | [-0.00, +0.00] | +0.000 | +0.00 | +0.0% | 1.31x |
| cov20 | +2.05 | [+0.12, +3.62] | +1.47 | [-0.35, +2.91] | +0.131 | -1.26 | -1.2% | 1.38x |
| cov120 | -2.18 | [-4.70, -0.20] | -1.46 | [-3.73, +0.46] | -0.130 | +0.56 | -8.3% | 1.21x |
| ewma20 | -0.10 | [-1.95, +1.50] | -0.67 | [-2.58, +0.90] | -0.059 | -2.39 | +1.2% | 1.39x |
| worst_of | +0.07 | [-0.81, +0.64] | +0.84 | [-0.01, +1.35] | +0.075 | +0.23 | -4.8% | 1.23x |
| standing_calibrated | -2.27 | [-4.13, -0.44] | +0.17 | [-0.42, +0.96] | +0.016 | +2.44 | -19.0% | 1.03x |

`KEEPING_THE_PROMISE_COSTS_MONEY` (keeper: `standing_calibrated`, -2.27 pp against the interval [-4.13, -0.44])

In money: the book as run is a **10.51%-vol book** that made 10.94% a year and drew down -10.56%. Sized to actually deliver 8%, the same signals and the same costs would have made **8.67%** and drawn **-8.12%**. The 2.27 pp of annual return is what the smaller size costs, and the same-size column shows it is a size effect, not lost skill (+0.17 pp, interval straddles zero).

## 4. How to read this

- A block-bootstrap interval that straddles zero means the change is a point estimate, not a fact; the standing rule stays until an interval separates.

- The start-up bucket reads zero here because the panel's history begins before the book's first decision, so an estimate always exists when the first size is chosen; the bucket stays in the table so the face shows what it looked for.

- Every arm is priced twice: as it ran, and rescaled to the standing book's delivered vol. A rule that gains only `as run` is buying risk, not accuracy.

- `standing_calibrated` is fitted in sample (target = 8% / this face's own delivered ratio). It answers 'what size would the promise have needed', not 'what should we run tomorrow'.

- Realised vol is scored on 20-bar decision periods of the finished curve and is never fed back into sizing.
