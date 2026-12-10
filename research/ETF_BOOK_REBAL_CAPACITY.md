# ETF book — rebal=10 capacity at capital (r2727)

`etf_book_rebal_capacity/v1` · cutoff **2026-12-10** · 1681 bars · 1549 names · n_hold=5 · vol_target=0.08

## Question

rebal=10 (bond-free, n_hold=5, vol_target=0.08, 5.29 bp/side) at 20M / 50M CNY under a 5% of ADV20 single-order share and a 3-day fill, does it still beat rebal=20 and clear 5%?

## Verdict

**CAPACITY_KILLS_THE_LEVER**

CAPACITY_KILLS_THE_LEVER -- 20M: 9.03% vs control 12.21% (eq cost 24.46bp, p95 12.791%, 5 days); 50M: 6.29% vs control 12.21% (eq cost 35.60bp, p95 31.978%, 11 days). The lever's cost is settled (r2726); what this face adds is that at 5% of ADV and 3 fill days, the cadence does not survive the tape at any rung

## Control & lever (flat cost, no participation)

| arm | rebal | cost bp/side | CAGR | Sharpe | MaxDD |
|---|---|---|---|---|---|
| control | 20 | 4.59 | 12.21% | 1.191 | -10.12% |
| lever | 10 | 5.29 | 13.90% | 1.321 | -9.97% |

## Capacity rungs (per-name impact, 5% of ADV20, 3-day fill)

| capital | CAGR | clipped CAGR | eq cost bp | p50 %ADV | p95 %ADV | max %ADV | days p95 | days max | ceiling | H1 H2 H3 H4 |
|---|---|---|---|---|---|---|---|---|---|---|
| 20M | 9.03% | 9.12% | 24.46 | 2.092% | 12.791% | 21.267% | 3.0 | 5 | 14.1M | N Y N N |
| 50M | 6.29% | 7.15% | 35.60 | 5.231% | 31.978% | 53.167% | 7.0 | 11 | 14.1M | N Y N N |

## Yearly (flat cost)

| year | control % | lever % |
|---|---|---|
| 2020 | 7.80 | 13.05 |
| 2021 | 8.00 | 8.71 |
| 2022 | 3.44 | 0.02 |
| 2023 | 6.51 | 15.66 |
| 2024 | 15.82 | 17.88 |
| 2025 | 44.09 | 45.62 |
| 2026 | 1.81 | -0.62 |

## Honest limits

- K=10.0 bp at 1% ADV is a convention from etf_book_capacity, not recalibrated on this book
- ADV20 is the panel's own amount column, one bar behind the fill
- the clipped curve assumes the finished part fills at the 5%% cap for exactly max_days days; the price drifting away while the order is worked is not modelled
- both arms share one engine, one window and one cost model; the only difference is the cadence
- exploratory: no preregistration row, no ledger booking

_generated 2026-12-11T00:20:45 · 57.4s_
