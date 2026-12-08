# ETF book -- is the incumbent buffer an edge, or one decision sequence?

Window ends 2026-12-07 | 5 books x 4 decision phases = 20 comparison cells | 10bp/side

## Verdict (rule frozen before the run)

**COST_KNOB_ONLY** -- turnover is cut but the return effect is not settled: return no worse in 85% (need 80%), risk-adjusted no worse in 55% (need 75%), median -0.025pp

## Control

k=0 at the production cell reproduces the published n12_vt08: 9.46% vs 9.46% (delta +0.000pp, within tolerance)

## Does the phase move the book at all?

Decision calendar per phase (production book): 2020-01-02: 84 decisions, 2020-01-02..2026-11-11; 2020-01-09: 84 decisions, 2020-01-09..2026-11-18; 2020-01-16: 84 decisions, 2020-01-16..2026-11-25; 2020-01-23: 84 decisions, 2020-01-23..2026-12-02 -- distinct calendars.

Note: 1 of 4 phases carry a distinct decision count -- the count is not the signature, the dates are.

## Phase noise vs the buffer effect

| book | phases | CAGR min | CAGR max | CAGR IQR (pp) | Sharpe IQR |
|---|---|---|---|---|---|
| n8_r20 | 4 | 7.63% | 10.51% | 1.043 | 0.154 |
| n12_r10 | 4 | 12.01% | 13.40% | 0.355 | 0.062 |
| n12_r20 | 4 | 8.35% | 10.43% | 0.842 | 0.123 |
| n12_r40 | 4 | 3.45% | 9.73% | 3.168 | 0.238 |
| n20_r20 | 4 | 6.43% | 8.84% | 0.678 | 0.095 |

Median phase IQR of CAGR: **0.842 pp**; the k=0.05 effect is -0.025pp median -- smaller than the phase noise.

## The buffer across every cell

| k | cells | turnover down | return not worse | return up | Sharpe not worse | median dCAGR | median dSharpe | dTurnover |
|---|---|---|---|---|---|---|---|---|
| 0.05 | 20 | 100% | 85% | 40% | 55% | -0.025pp | +0.003 | -0.032 |
| 0.20 | 20 | 100% | 70% | 60% | 55% | +0.050pp | +0.009 | -0.110 |

## Per-cell detail (k=0.05 vs its own k=0)

| book | phase | dCAGR | dSharpe | dTurnover | turnover base -> arm |
|---|---|---|---|---|---|
| n8_r20 | 2020-01-02 | -0.05pp | +0.001 | -0.022 | 1.010 -> 0.988 |
| n8_r20 | 2020-01-09 | -0.01pp | +0.007 | -0.040 | 1.039 -> 0.999 |
| n8_r20 | 2020-01-16 | -0.06pp | -0.005 | -0.029 | 1.061 -> 1.032 |
| n8_r20 | 2020-01-23 | -0.44pp | -0.041 | -0.039 | 1.064 -> 1.025 |
| n12_r10 | 2020-01-02 | -0.59pp | -0.049 | -0.039 | 0.823 -> 0.784 |
| n12_r10 | 2020-01-09 | +0.09pp | +0.006 | -0.035 | 0.833 -> 0.797 |
| n12_r10 | 2020-01-16 | -0.59pp | -0.051 | -0.039 | 0.823 -> 0.784 |
| n12_r10 | 2020-01-23 | +0.09pp | +0.006 | -0.036 | 0.832 -> 0.797 |
| n12_r20 | 2020-01-02 | -0.04pp | +0.004 | -0.038 | 0.929 -> 0.891 |
| n12_r20 | 2020-01-09 | -0.02pp | +0.004 | -0.035 | 0.959 -> 0.924 |
| n12_r20 | 2020-01-16 | +0.01pp | -0.006 | -0.048 | 0.999 -> 0.951 |
| n12_r20 | 2020-01-23 | +0.11pp | +0.009 | -0.028 | 0.965 -> 0.937 |
| n12_r40 | 2020-01-02 | -0.15pp | -0.008 | -0.045 | 1.046 -> 1.002 |
| n12_r40 | 2020-01-09 | -0.07pp | -0.007 | -0.011 | 1.046 -> 1.036 |
| n12_r40 | 2020-01-16 | +0.07pp | +0.007 | -0.015 | 0.959 -> 0.945 |
| n12_r40 | 2020-01-23 | -0.08pp | -0.005 | -0.029 | 1.023 -> 0.994 |
| n20_r20 | 2020-01-02 | +0.26pp | +0.018 | -0.017 | 0.826 -> 0.809 |
| n20_r20 | 2020-01-09 | +0.08pp | +0.009 | -0.024 | 0.846 -> 0.822 |
| n20_r20 | 2020-01-16 | +0.28pp | +0.022 | -0.016 | 0.863 -> 0.847 |
| n20_r20 | 2020-01-23 | -0.03pp | -0.002 | -0.021 | 0.846 -> 0.825 |

## Frozen criteria

```
{
  "k_test": 0.05,
  "turnover_down_share_min": 0.9,
  "cagr_share_min": 0.8,
  "cagr_share_floor_pp": -0.15,
  "sharpe_share_min": 0.75,
  "median_cagr_floor_pp": -0.05,
  "frozen": "constants above were written before the first run; the gate refuses a face that echoes others"
}
```

## Caveats

* exploratory: no preregistration, no ledger booking; this changes a config only if ADOPT
* cells share one panel and overlap in time -- the sign test counts cells, not independent bets
* one panel / one cost model; survivor-pool, young-fund and 2024+ regime caveats unchanged
* the reference arm k=0.20 exists to bound the direction, not as a candidate
