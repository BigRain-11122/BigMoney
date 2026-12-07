# The yearly gate's top-2 line sits in the 10-17% tail of the decision-start distribution

Face: `scripts/etf_book_phase_gate_start_sweep.py`
Receipt: `results/etf_book_phase_gate_start_sweep.json`
Cutoff: 2026-12-04 · universe 1545 · bars 5295 · capacity 36.72M CNY (1-day, 5% ADV)

## The question this answers

`candidate_year_gate_phases.py` adjudicates a book over five weekly starts (2020-01-01 ..
2020-01-29). r2576 showed the third word ("cannot tell") was being spent on books whose
five phases all say the same thing, and that re-read left two books carrying exactly one
ADMIT in five phases:

| book | producer phase that admits | top-2 |
|---|---|---|
| `nobond_base` | 2020-01-08 | 0.6678 |
| `nobond_vt08_floor_050` | 2020-01-01 | 0.6624 |

One ADMIT out of five is not a reading — it is a coin. r2576's own next milestone asked the
narrow version ("is it only the panel's first phase?"). This face answers the wide one:
move the decision start across 41 starts and count how often the gate says ADMIT.

## Rule (frozen before the read, in the receipt)

- grid = every 20th trading bar from 2020-01-01 while ≥4 calendar years of sample remain,
  plus the producer's five phase starts so the two faces are comparable → 41 starts,
  2020-01-01 .. 2022-11-23
- `admit_share = n_admit / n_starts`
- 0 admits → `ADMIT_NOT_REPRODUCIBLE` · <0.25 → `ADMIT_IS_START_LUCK` ·
  0.25-0.50 → `ADMIT_IS_A_MINORITY_START` · ≥0.50 → `ADMIT_SURVIVES_THE_START_GRID`
- `boundary_only` = every ADMIT start within 90 calendar days of the first grid start

Nothing here is retyped: the engine (`P.arm`), the yearly aggregation
(`Y.yearly_returns`), the gate (`G.admission_block`) and the 70% line
(`G.TOP2_SHARE_MAX`) are imported from the producers.

## Reading

| book | state | admits | top-2 min / med / max | admit span | admits after first year |
|---|---|---|---|---|---|
| `nobond_vt08_adopted` (the adopted book) | ADMIT_IS_START_LUCK | 5/41 = 12.2% | 0.6844 / 0.7927 / 0.8679 | 118 d | 0 |
| `nobond_base` | ADMIT_IS_START_LUCK | 4/41 = 9.8% | 0.6678 / 0.7917 / 0.8758 | 148 d | 0 |
| `nobond_vt08_floor_050` | ADMIT_IS_START_LUCK | 7/41 = 17.1% | 0.6460 / 0.7927 / 0.8655 | 155 d | 0 |

Three things follow, in order of how much they should change anyone's mind.

1. **The gate is not reading a book, it is reading where the sample starts.** All three
   arms have the same median top-2 share to the third decimal (0.7927 / 0.7917 / 0.7927) —
   the vol target and the vol floor do not move this metric. The 70% line sits below every
   median and is crossed by 4-7 of 41 starts. So "ADMIT" is not a property the book either
   has or lacks; it is a 10-17% event in the start dimension.
2. **Every admit start lies in the first 118-155 days of the grid, and none after
   2020-06-04.** `admits_after_first_year = 0` for all three books: of the 23 starts from
   2020-07 onward, not one clears the line in any book. The producer's five-phase set is
   entirely inside that early window (Jan 2020), which is why it produced the ADMITs that
   set this question off. Read that way, the single-phase ADMITs are an **early-sample
   effect**, not a draw from a stationary lottery.
3. **The 90-day boundary flag was too narrow and said False.** The observed clustering
   spans 118-155 days, so the frozen flag could not see it. The rule was frozen before the
   read and is not retrofitted here; instead `admit_start_span_days` and
   `admits_after_first_year` are printed beside the state as **descriptive counters that
   never feed it** (labelled as added-after-the-read in the receipt's `rule`). The honest
   headline is the clustering, not the four-word state: `ADMIT_IS_START_LUCK` and
   `ADMIT_IS_AN_EARLY_SAMPLE_EFFECT` would print the same numbers today, and only the
   second one is the useful sentence.

## What this does and does not establish

- Does: the producer's five-phase set can land on the ADMIT side of the yearly gate for
  books whose other 36 starts all fail, and vice versa — so a single-phase reading of this
  gate (r1418's original CONDITIONAL came from one phase) cannot decide adoption.
- Does: the arms' differences are not visible in this metric at all (medians identical),
  so any adoption argument built on top-2 share is an argument about the window.
- Does **not**: prove the effect is "the first year". Moving the start later also shortens
  the sample (the 2020-01 start carries 6.9 years, the 2022-11 start carries 4.0), and
  this face does not separate "which years are in the sample" from "how many years are in
  the sample". That separation needs length-matched sliding windows and is the next
  milestone.
- Does **not** carry a p-value: the 41 starts share almost all of their bars with their
  neighbours, so `admit_share` is a share of the decision-date dimension, not a
  probability.

## Provenance / controls

- Producer overlap: the five producer starts are inside the grid, and the saved producer
  receipt's verdicts match this face's to the letter on 5/5 starts, 0 disagreements
  (`producer_overlap` in the receipt). Same engine, same numbers, only read wider.
- `selftest 19/19` (negative controls: a consistent receipt passes check; a tampered state
  fails; a producer disagreement fails; a panel shorter than the runway yields no grid).
- `check` re-derives every state and both descriptive counters from the rows, and fails on
  ADMIT rows that carry failing checks.
- Contention note: this round ran `CONTENTION` (three hosts alive), so the face was landed
  as new files only — no S6 chain leg, no smoke leg, no CEO page section (all shared
  faces).

## Next milestone (pre-registered here, not retrofitted into this face)

1. Length-matched windows: fixed 5-year windows sliding one block at a time, so "which
   years" moves while "how many years" does not. If the admits still cluster at one end of
   the window, the effect is the year; if they spread, it was the sample length.
2. A second boundary definition, frozen before that read: "all admits inside the first 25%
   of the grid" — on today's numbers it would read True for all three books, which is
   exactly why it must be frozen before the next read rather than adopted from this one.
3. Same sweep on the gate's other two rows (worst year, positive-years share) to see
   whether start-dependence is specific to top-2 or is a property of the whole yearly gate.
