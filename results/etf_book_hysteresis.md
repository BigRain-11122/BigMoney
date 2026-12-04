# ETF book -- decision margins and a hysteresis buffer

Window ends 2026-12-04 | 12-name book, 20-bar cadence, 10bp/side, vol target 8%

## Control arm (must hold before any other arm is read)

k=0 reproduces the published n12_vt08 cell: 9.63% vs 9.63% (delta +0.000pp, within tolerance)

## How close are the decisions?

84 decisions; the 12th-vs-13th score gap as a fraction of that bar's own score sd:
* q0.1 = 0.002 sd
* q0.25 = 0.006 sd
* q0.5 = 0.022 sd
* q0.75 = 0.051 sd
* q0.9 = 0.110 sd

Decisions whose cut margin is under 0.10 sd: **87%**; under 0.25 sd: 0%.

Trades actually made: 590 pairs, median gap 0.971 sd; 3% of them were decided by less than 0.10 sd.

## Buffer arms

| k (sd) | turnover/decision | CAGR full | Sharpe | maxDD | IS CAGR | OOS CAGR | OOS Sharpe |
|---|---|---|---|---|---|---|---|
| 0.00 | 0.929 | 9.63% | 0.994 | -11.32% | 4.17% | 17.63% | 1.662 |
| 0.05 | 0.891 | 9.59% | 0.998 | -11.59% | 4.09% | 17.64% | 1.690 |
| 0.10 | 0.878 | 9.71% | 1.006 | -12.70% | 3.96% | 18.14% | 1.716 |
| 0.20 | 0.837 | 9.76% | 1.015 | -12.48% | 4.19% | 17.87% | 1.689 |
| 0.35 | 0.765 | 9.66% | 0.996 | -12.34% | 4.22% | 17.60% | 1.624 |
| 0.50 | 0.706 | 9.88% | 1.019 | -13.36% | 4.63% | 17.53% | 1.603 |

## Caveats

* exploratory: no preregistration, no verdict, no ledger booking
* MEASURED (results/etf_book_buffer_adoption.json): that path-dependence test was run on 60 cells -- verdict COST_KNOB_ONLY. Read the arms above as one decision sequence, not an edge.
* the buffer is path-dependent; a single better arm can be one decision sequence
* one panel / one window / one cost model; survivor-pool and 2024+ regime caveats unchanged
* an arm that lowers turnover and lowers return by less is a cost effect, not skill
