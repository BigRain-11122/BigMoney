# Is the de-levering timing, or just a smaller book?

Face: `results/etf_book_exposure_timing.json` (evidence cutoff 2026-12-07, 1679 bars, 84 decisions, 237.6 s).

All three arms hold the same names on the same 20-bar grid and pay the same 10 bp/side; only the exposure path differs.

| arm | CAGR | Sharpe | maxDD | vol | mean exposure | de-levered share | turnover/fill |
|---|---|---|---|---|---|---|---|
| production (8% vol target) | 9.11% | 0.955 | -12.59% | 10.03% | 0.711 | 86.9% | 0.929 |
| full (exposure 1.0) | 13.38% | 0.936 | -15.62% | 15.21% | 0.999 | 0.1% | 1.262 |
| constant (mean exposure 0.712) | 10.19% | 0.987 | -11.11% | 10.83% | 0.712 | 100.0% | 0.898 |

## Placebo: same exposure distribution, no timing

| | value |
|---|---|
| identity gap vs the untouched engine | 0.00e+00 (tol 1e-12) |
| arms | 20 (seed 20261031) |
| mean CAGR | 10.19% |
| mean Sharpe | 0.959 |
| mean exposure | 0.712 |
| exposure multiset preserved | True |
| production − constant | -1.08 pp |
| placebo band (p05..p95) | -1.76 .. +1.24 pp |
| constant − full (de-risking, not timing) | -3.19 pp |

## Verdict

**AVERAGE_EXPOSURE_ONLY** — TIMING_ADDS iff production beats the p95 of same-exposure placebo paths; TIMING_SUBTRACTS iff it loses to the p05; otherwise the overlay is average exposure, not timing

Read as: at matched average exposure the production exposure path earns -1.08 pp/yr against a placebo band of -1.76..+1.24 pp/yr, so what the operator is buying with the vol target is a smaller book, not a better-timed one.

## Caveats

- one panel, one grid; the placebo band is 20 permutations, not a null distribution over all orderings
- the constant arm is the book's own mean scale, so the comparison is matched on average exposure and not on realised volatility
- survivorship in the ETF pool travels with every arm here; the comparison is between arms on one panel, so it does not depend on the pool being complete
