# ETF book: pinning the sizing ruler and pricing the cap

Face: `results/etf_book_sizing_prereg.json`  ·  evidence cutoff 2026-12-04  ·  1677 paired bars

## Ruling

**PREREG_PINNED**

the floor is signed by a 306-bar window and the reading carries 12.18pp of its own k-noise, so the band is fixed at +/-12.18pp (warn at 24.36pp, refuse beyond) and the window may change only by amendment; under the production estimator the de-lever-only clip binds on 0.0% of decision bars (None..None) and never in 2020_2022, 2023, 2026, while under the floor's own window estimator it binds 17 times -- its removal is CAP_NEVER_BINDS on the estimator that actually sizes the book

## Pre-registration (frozen)

| item | value |
| --- | --- |
| issuing window | 306 trailing bars, anchored on the last graded decision bar |
| may change | by pre-registered amendment only, never per round |
| band inside | +/-12.18 pp of k |
| band warn | +/-24.36 pp of k |
| band outside | print BAND_EXCEEDED, require a re-issue receipt |
| production effect | advisory in v1 -- the ticket's k is unchanged until the band reproduces twice |

## Does the de-lever-only cap bind?

**CAP_NEVER_BINDS**

under the estimator production actually uses (expanding beta, its minimum over the whole path is 0.4222) the clip never meets its edge in 1551 decision bars -- there is no leverage to withhold; under the fixed-window estimator the clip fires on 17 of 69 readings (2024-08-22..2025-12-18, k_raw up to 3.0106, withholding up to 93.357pp of risk) and removing it would have bought 9.809pp of CAGR with -0.0076 of Sharpe over MDD -11.501pp -> CAP_COSTS_NOTHING_RISK_ADJUSTED.

| arm | CAGR | vol | Sharpe | max DD |
| --- | --- | --- | --- | --- |
| capped | 7.86% | 5.87% | 1.3189 | -5.69% |
| uncapped | 7.86% | 5.87% | 1.3189 | -5.69% |

| binding (production estimator) | value |
| --- | --- |
| decision_bars | 1551 |
| bars_capped | 0 |
| share_capped | 0.0 |
| first_capped | None |
| last_capped | None |
| k_raw_max | None |
| beta_at_max | None |
| risk_withheld_pp_max | None |
| expanding_beta_min | 0.4222 |

### The same question under the floor's own estimator (trailing 306-bar beta (the floor's own reading))

**CAP_COSTS_NOTHING_RISK_ADJUSTED**

| arm | CAGR | vol | Sharpe | max DD |
| --- | --- | --- | --- | --- |
| capped | 14.04% | 11.32% | 1.2174 | -13.84% |
| uncapped | 23.85% | 19.24% | 1.2099 | -25.34% |

| window arm binding | value |
| --- | --- |
| decision_bars | 69 |
| bars_capped | 17 |
| first_capped | 2024-08-22 |
| last_capped | 2025-12-18 |
| k_raw_max | 3.0106 |
| delta_cagr_pp | 9.809 |
| delta_sharpe | -0.0076 |
| delta_mdd_pp | -11.501 |

this estimator does not size the book; it is reported because the desk has been arguing about the window, not about the engine rule

## Which era does the cap bind in?

The reading is a window-by-window beta from `results/etf_book_beta_paths.json`; k_raw = target / beta, capped when k_raw > 1.

| era | windows | beta range | k_raw range | capped windows |
| --- | --- | --- | --- | --- |
| 2020_2022 | 22 | 0.2565..0.876 | 0.2283..0.7797 | 0 (0%) |
| 2023 | 12 | 0.2405..0.3569 | 0.5605..0.8315 | 0 (0%) |
| 2024_2025 | 24 | 0.1321..0.3112 | 0.6426..1.514 | 12 (50%) |
| 2026 | 11 | 0.4602..0.622 | 0.3215..0.4345 | 0 (0%) |

## How to read this

Two different rulers size this book and they are not interchangeable: the engine's expanding-beta rule decides k every rebalance bar, while the floor is a reciprocal signed by a fixed-length window. Pinning the window is what turns the second one from a choice into a rule -- otherwise every round can pick the window that prints the number it likes, inside a 10pp noise band it cannot resolve.

The cap question has a mechanical answer, not a taste one: capping only lowers exposure, so it is a real constraint exactly when the unlevered version would have raised Sharpe. If return falls and Sharpe does not rise, the cap bought nothing but a smaller number.

data: `results/etf_book_sizing_prereg.json`
