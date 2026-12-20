# Futures paired trend (bench candidate 2: does pairing buy statistical power?)

evidence cutoff 2026-12-18 | generated 2026-12-20T20:26:19 | bars 4616 (2008-01-09 -> 2026-12-18) | products 10

Criteria frozen before the run: P1 full net annual >= 4%; P2 out-of-sample (2024+) >= 3%; P3 both halves positive; P4 drop best year >= 1%; P5 random-pairing control p<0.05; P6 (bench addendum) beats vol-matched equal-risk buy-and-hold by >= 2pp/yr at the same 8% vol. GO only if all six pass.

## Reading

| arm | verdict | full ann | vol | sharpe | mdd | MDE | OOS ann | drop best | control p | @8% vol | hold @8% | beats hold | turnover/yr |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pair2 | **NO_EDGE** | +6.76% | +16.13% | 0.487 | -28.58% | 14.46pp | +6.62% | +3.55% | 0.01 | 3.35% | 7.11% | -3.76pp | 7.21 |
| demean | **NO_EDGE** | -14.85% | +66.19% | 0.087 | -97.56% | 59.34pp | -6.58% | -10.59% | 0.035 | -1.79% | 7.11% | -8.9pp | 74.36 |
| buy_and_hold_equal_risk | — | +12.89% | +14.51% | 0.908 | -17.60% | 13.01pp | +16.35% | — | — | 7.11% | 7.11% | 0.0pp | 6.38 |

## Yearly net (%)

| arm | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| pair2 | 0.0 | -9.72 | -5.0 | 44.44 | -3.11 | 3.48 | 26.27 | 17.91 | 24.08 | -17.47 |
| demean | 3.93 | -18.42 | -51.82 | -5.1 | -15.88 | -11.77 | -11.44 | -5.93 | -71.47 | 205.0 |

## What the control says

- **pair2**: real 7.85%/yr vs random-pairing null mean -4.04% / p95 3.38% -> p=0.01 (200 draws).
- **demean**: real 5.73%/yr vs random-pairing null mean -12.3% / p95 3.99% -> p=0.035 (200 draws).

Control numbers are arithmetic-mean annualised returns over the common window (bench_core's convention, same as `random_sign_control`); the table's `full ann` is geometric CAGR. On a series with a -97% drawdown (demean) the two readings diverge sharply and the arithmetic real number is the one printed here.

## The power premise (BENCH-NEXT.md #2)

- predicted: vol 5-6% -> MDE ~3.5pp. realized vol pair2 16.13%, demean 66.19%; realized MDE pair2 14.46pp, demean 59.34pp -> premise met: **False**.
- why the vol did not fall to 5-6%: the shared bench sizing puts target/sqrt(N)/vol on each leg and caps a leg at 2.0x; the low-vol bond legs (T/TF/TS) hit the cap, and a long leg plus a short leg often are the same asset class (equity index long vs bond short), whose risk does not cancel. The pair book is long/short in *name*, not beta-neutral by construction.

## Notes (what this cell does not claim)

- No parameter grid: k=2 and the 12m-1m score were fixed in the docstring before the run.
- No basis/carry overlay: the index-futures carry question lives in `idx_fut_basis`.
- Same frozen bench protocol: roll jumps excluded, weekly re-strike, 3bp/side on turnover.
- This is a measurement face: nothing is adopted, nothing is traded.
