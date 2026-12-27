# ETF book: is the sizing window's beta a phase or a level?

Face: `results/etf_book_beta_paths.json`  ·  evidence cutoff 2026-12-25  ·  1692 paired bars, 1325 graded symbols

## Ruling

**UNDECIDABLE**

the two windows differ by -0.0504 beta=-5.04pp of size, and the same book over another stretch of this world moves the reading by 0.1385 (sd, 500 bootstrap draws) -- the difference is 0.4 sd, below the 2.0 sd the rule needs, so this panel cannot tell a phase from a level -- and the ruler itself carries 16.1pp of k-noise, against the 5.2pp the window choice is worth: arguing about the window is arithmetic below the ruler's own resolution; sliding the SAME rule's 306-bar window through this history moves k from 0.289 to 1.000 (71.1pp between p10 and p90), so the window pair the desk has been arguing about is the small term; the path does drift (t=-3.32) -- that says the reading moves, not that this particular pair of windows can be told apart

## Readings

| reading | value |
| --- | --- |
| beta_now | 0.414205 |
| beta_full | 0.464587 |
| difference_abs | 0.050382 |
| noise_sd | 0.138533 |
| noise_ratio | 0.363686 |
| resolvable | False |
| beta_now_pctile | 65.714286 |
| path_median | 0.299348 |
| path_sd | 0.206769 |
| path_p10 | 0.169924 |
| path_p90 | 0.693687 |
| in_tail | False |
| path_drifts | True |
| k_from_now | 0.482853 |
| k_from_full | 0.43049 |
| k_gap_pp | 5.2363 |
| k_noise_pp | 16.15 |
| k_gap_pp_agrees | True |
| k_by_window_p10 | 0.28869 |
| k_by_window_p50 | 0.668122 |
| k_by_window_p90 | 1.0 |
| k_by_window_range_pp | 71.13 |
| window_choice_is_the_small_term | True |
| cny_gap_at_1m | 52363.0 |

Path slope -0.00379274 (t=-3.318150407679647, n=70)

## How to read this

The floor is a reciprocal (r1473): k = target / beta, so every 0.01 of beta is about 0.8pp of size on a 1,000,000 book at a 0.20 target. The two windows that matter are the 306-bar graded window that signs the floor in force and the all-history reading that would sign the wider one.

A difference that is smaller than the bootstrap spread is not a finding. `UNDECIDABLE` means: this panel cannot tell phase from level, so switching the signing window is a policy choice, not a correction -- pre-register it before changing production sizing.


data: `results/etf_book_beta_paths.json`
