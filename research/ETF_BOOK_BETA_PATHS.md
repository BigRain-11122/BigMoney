# ETF book: is the sizing window's beta a phase or a level?

Face: `results/etf_book_beta_paths.json`  ·  evidence cutoff 2026-12-10  ·  1681 paired bars, 1309 graded symbols

## Ruling

**UNDECIDABLE**

the two windows differ by 0.0164 beta=1.64pp of size, and the same book over another stretch of this world moves the reading by 0.1411 (sd, 500 bootstrap draws) -- the difference is 0.1 sd, below the 2.0 sd the rule needs, so this panel cannot tell a phase from a level -- and the ruler itself carries 12.2pp of k-noise, against the 1.5pp the window choice is worth: arguing about the window is arithmetic below the ruler's own resolution; sliding the SAME rule's 306-bar window through this history moves k from 0.285 to 1.000 (71.5pp between p10 and p90), so the window pair the desk has been arguing about is the small term; the path does drift (t=-3.42) -- that says the reading moves, not that this particular pair of windows can be told apart

## Readings

| reading | value |
| --- | --- |
| beta_now | 0.481394 |
| beta_full | 0.464971 |
| difference_abs | 0.016423 |
| noise_sd | 0.141105 |
| noise_ratio | 0.116392 |
| resolvable | False |
| beta_now_pctile | 69.565217 |
| path_median | 0.298804 |
| path_sd | 0.208252 |
| path_p10 | 0.169809 |
| path_p90 | 0.702436 |
| in_tail | False |
| path_drifts | True |
| k_from_now | 0.41546 |
| k_from_full | 0.430135 |
| k_gap_pp | -1.4675 |
| k_noise_pp | 12.18 |
| k_gap_pp_agrees | True |
| k_by_window_p10 | 0.285382 |
| k_by_window_p50 | 0.669335 |
| k_by_window_p90 | 1.0 |
| k_by_window_range_pp | 71.46 |
| window_choice_is_the_small_term | True |
| cny_gap_at_1m | -14675.0 |

Path slope -0.0039979 (t=-3.4160836849912055, n=69)

## How to read this

The floor is a reciprocal (r1473): k = target / beta, so every 0.01 of beta is about 0.8pp of size on a 1,000,000 book at a 0.20 target. The two windows that matter are the 306-bar graded window that signs the floor in force and the all-history reading that would sign the wider one.

A difference that is smaller than the bootstrap spread is not a finding. `UNDECIDABLE` means: this panel cannot tell phase from level, so switching the signing window is a policy choice, not a correction -- pre-register it before changing production sizing.


data: `results/etf_book_beta_paths.json`
