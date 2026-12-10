# Does the cash benchmark answer depend on how far back you look?

Window of the arms: 2005-02-23 -> 2026-12-09 (5298 bars). Cash vehicle: results/bench_repo_ladder.json, 3785 points, 2011-05-13 -> 2026-12-09.

## The cash vehicle's own ladder (nothing to do with any book)

| lookback | GC001 roll, net | on 1,000,000 CNY |
|---|---|---|
| 21 bars | 0.9827% | 9,827 CNY |
| 63 bars | 0.9883% | 9,883 CNY |
| 126 bars | 0.9871% | 9,871 CNY |
| 252 bars | 1.0618% | 10,618 CNY |
| 504 bars | 1.2503% | 12,503 CNY |
| 1008 bars | 1.5989% | 15,989 CNY |
| full | 2.4888% | 24,888 CNY |

Full-sample roll 2.4888% against the published vehicle 2.4947% (gap -0.006pp); the constant the older faces used is 1.7770% from `results/capital_placement.json`.

## Excess over cash, per arm and per lookback

| arm | 21 | 63 | 126 | 252 | 504 | 1008 | full | verdict | flip between |
|---|---|---|---|---|---|---|---|---|
| tuned_composite_6 | -21.34pp | -14.47pp | -6.09pp | 1.47pp | 19.32pp | 14.57pp | 8.97pp | FLIPS_WITH_LOOKBACK | 126 -> 252 |
| single_mom_12_1 | -2.11pp | -18.53pp | -15.54pp | -4.18pp | 0.24pp | 0.56pp | 1.40pp | FLIPS_WITH_LOOKBACK | 252 -> 504 |
| single_vol_60_low | 1.43pp | -14.51pp | -11.83pp | -8.07pp | 3.16pp | 7.53pp | 5.52pp | FLIPS_WITH_LOOKBACK | 21 -> 63 |
| random_pick_5 | -16.82pp | -17.64pp | -9.43pp | -3.67pp | 2.40pp | -0.15pp | -2.34pp | FLIPS_WITH_LOOKBACK | 252 -> 504 |

Full-sample daily excess t (no overlap correction): tuned_composite_6 2.47, single_mom_12_1 0.76, single_vol_60_low 1.58, random_pick_5 -0.36

## What each rung actually reads

| lookback | cash window | cash | tuned_composite_6 | single_mom_12_1 | single_vol_60_low | random_pick_5 |
|---|---|---|---|---|---|---|
| 21 | 2026-11-10 -> 2026-12-09 | 0.9827% | -21.34pp | -2.11pp | 1.43pp | -16.82pp |
| 63 | 2026-09-03 -> 2026-12-09 | 0.9883% | -14.47pp | -18.53pp | -14.51pp | -17.64pp |
| 126 | 2026-06-05 -> 2026-12-09 | 0.9871% | -6.09pp | -15.54pp | -11.83pp | -9.43pp |
| 252 | 2025-11-25 -> 2026-12-09 | 1.0618% | 1.47pp | -4.18pp | -8.07pp | -3.67pp |
| 504 | 2024-11-12 -> 2026-12-09 | 1.2503% | 19.32pp | 0.24pp | 3.16pp | 2.40pp |
| 1008 | 2022-10-14 -> 2026-12-09 | 1.5989% | 14.57pp | 0.56pp | 7.53pp | -0.15pp |
| full | 2011-05-13 -> 2026-12-09 | 2.4888% | 8.97pp | 1.40pp | 5.52pp | -2.34pp |

## If the decision is taken today (1-year and 2-year rungs only)

**one-year (lookback 252 bars)** -- arms above cash: tuned_composite_6

| arm | excess | on 1,000,000 CNY |
|---|---|---|
| tuned_composite_6 | 1.47pp | 14,674 CNY |
| random_pick_5 | -3.67pp | -36,672 CNY |
| single_mom_12_1 | -4.18pp | -41,790 CNY |
| single_vol_60_low | -8.07pp | -80,674 CNY |

**two-year (lookback 504 bars)** -- arms above cash: tuned_composite_6, single_vol_60_low, random_pick_5, single_mom_12_1

| arm | excess | on 1,000,000 CNY |
|---|---|---|
| tuned_composite_6 | 19.32pp | 193,154 CNY |
| single_vol_60_low | 3.16pp | 31,606 CNY |
| random_pick_5 | 2.40pp | 23,959 CNY |
| single_mom_12_1 | 0.24pp | 2,445 CNY |

**Today's reading: SOME_ARMS_CLEAR_CASH_ON_A_HORIZON_READER_CAN_DEFEND.** judged on the 1-year and 2-year rungs only: these are the horizons whose cash rate is still the rate you can get today; the longer rungs answer a different question, namely what this book did when cash paid 2.5%

**Headline: LOOKBACK_DECIDES_THE_ANSWER.**

Why: the sign of excess-over-cash flips inside the frozen ladder

Arms whose sign flips inside the ladder: tuned_composite_6, single_mom_12_1, single_vol_60_low, random_pick_5

What this face does not claim: the daily excess t does not correct for overlapping 20-bar holding periods; it is a scale reference, not a significance claim; a short lookback's CAGR is that many days' return annualised, so the 21- and 63-bar rungs are noisier by construction than the 1008-bar and full rungs; they are printed so the flip is visible, not as comparable long-run returns; arms are priced on a surviving-ETF universe; the lookback ladder cannot remove that bias; cash is one vehicle (SSE GC001 net of commission); other liquid legs may carry a different window profile; no lookback was added after seeing a result; the ladder is the frozen question

Generated 2026-12-10T04:02:46+0800 by `scripts/bench_cash_window_sensitivity.py`.
