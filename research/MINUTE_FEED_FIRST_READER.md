# The minute feed's first reader

generated 2026-11-30T16:40:20+08:00 | cutoff 2026-11-30 | feed `data/minute_feed`

`data/minute_feed/` has had a writer since 2026-09-15 and never a reader. This is its first one. It audits the delivery, prices the fill the book assumes, and sizes the question the board still calls data-blocked.

## What was delivered

| symbol | sessions | full | median bars | 09:30 missing | duplicate minutes | first | last |
|---|---|---|---|---|---|---|---|
| 510050 | 49 | 48 | 238 | 48 | 0 | 2026-09-15 | 2026-11-30 |
| 510300 | 49 | 48 | 238 | 48 | 0 | 2026-09-15 | 2026-11-30 |
| 510500 | 49 | 48 | 238 | 48 | 0 | 2026-09-15 | 2026-11-30 |
| 511010 | 9 | 8 | 223 | 8 | 0 | 2026-09-15 | 2026-09-28 |
| 511880 | 9 | 8 | 238 | 8 | 0 | 2026-09-15 | 2026-09-28 |
| 511990 | 9 | 8 | 238 | 8 | 0 | 2026-09-15 | 2026-09-28 |
| 512100 | 49 | 48 | 238 | 48 | 0 | 2026-09-15 | 2026-11-30 |
| 513100 | 12 | 0 | 0 | 0 | 0 | 2026-09-10 | 2026-09-28 |
| 518880 | 9 | 8 | 238 | 8 | 0 | 2026-09-15 | 2026-09-28 |
| 588000 | 49 | 48 | 238 | 48 | 0 | 2026-09-15 | 2026-11-30 |

A *full* session is one with at least 200 one-minute bars; earlier sessions are fragments of the collector's rolling window and are counted here rather than quietly dropped.

## What the feed cannot price at all

- no **09:30** print in any session of 510050, 510300, 510500, 511010, 511880, 511990, 512100, 518880, 588000 — the auction print the book actually fills against is not in this panel, so every ladder number below is measured from the first *continuous* print instead
- 09:30 missing in 9 symbol(s)
- 14:58 missing in 9 symbol(s)
- 14:59 missing in 9 symbol(s)
- 10:45 missing in 1 symbol(s)

## What buying later than the open costs

Measured against each session's first continuous print, in bp. Positive = you paid more by waiting; negative = waiting was cheaper. The 5 deep symbols (510050, 510300, 510500, 512100, 588000) are averaged inside each session first, so `n` is sessions, not rows.

| minute | n | mean bp | median bp | sd bp | t | share above zero |
|---|---|---|---|---|---|---|
| 09:45 | 48 | -8.24 | -6.35 | 56.78 | -1.01 | 46% |
| 10:00 | 48 | -11.23 | -11.23 | 62.97 | -1.24 | 44% |
| 10:30 | 48 | -14.04 | -5.69 | 86.04 | -1.13 | 38% |
| 11:30 | 48 | +0.27 | -13.41 | 103.87 | +0.02 | 42% |
| 14:00 | 48 | +2.10 | -31.21 | 167.43 | +0.09 | 35% |
| 14:57 | 48 | +2.25 | -50.39 | 194.80 | +0.08 | 44% |

Read it as a dispersion problem, not a forecast: the mean is the size of the toll and the sd is why a person cannot pick the good minute in advance. A t under 2 on 48 sessions says the average toll is not distinguishable from zero, not that waiting is free.

## The question the board still calls data-blocked

Does the first half hour predict the rest of the day? Census over the same full sessions, pooled per symbol:

| symbol | n | slope | t | sd first30 | sd rest | MDE mean bp | sessions for 5bp |
|---|---|---|---|---|---|---|---|
| 510050 | 48 | -0.6161 | -2.39 | 45.74 | 84.94 | 34.35 | 2265 |
| 510300 | 48 | -0.6521 | -1.62 | 40.55 | 113.75 | 46.00 | 4063 |
| 510500 | 48 | +0.3847 | 1.01 | 76.01 | 198.23 | 80.16 | 12337 |
| 512100 | 48 | +0.3591 | 1.05 | 94.40 | 221.17 | 89.44 | 15358 |
| 588000 | 48 | +0.2836 | 0.73 | 128.59 | 338.60 | 136.92 | 35996 |


Five slopes are tested at once here. A single |t| near 2.5 among five tests sits on the line a Bonferroni-style correction draws, and 44 sessions from one autumn regime is not a robustness check -- quote the slope as a measurement of this sample only.
`MDE mean bp` is the smallest rest-of-day move a 5 bp/session claim could clear at 80% power with this many sessions; `sessions for 5bp` is how many full sessions one symbol needs before that claim is even askable. Neither number is a result -- they are the price of asking.

## What this face does not say

- the feed carries no 09:30 (auction) print in any session, so the ladder's baseline is each session's first continuous print -- the book's real fill is the auction print this panel cannot see
- ladder bp is measured against each session's own first print, so a roll in price level between session and session cancels out
- the session-level table averages the deep symbols within one session before averaging sessions; the per-symbol rows in this JSON share that session noise
- the reversal block is a census with n, slope and the sessions still missing -- it is not a verdict and must not be quoted as one
- five reversal slopes are tested at once; |t| has to clear the per-test line that controls for that, and 44 sessions of one regime is not a robustness check
