# The panel changed under 199 scripts -- this is who noticed

r2331 edited one shared module: `etf_composite_pf.build_panel()` now refuses any file stem
that is not a live six-digit code, so the dated slice `510880_t73.csv` stopped entering the
cross-section. The round could only say that the chain's five legs had been re-derived and
that *"faces with their own parity legs will name themselves on the next check"*. That is a
promise about the future, not a measurement, and no one had ever asked the family at once.

`scripts/panel_consumer_staleness.py` asks. It does not guess from mtimes — a face can be
rewritten and still be right, and it can sit untouched and be wrong (r1311's neighbour).
It runs each consumer's **own** `check` subcommand, which is the one piece of code that
knows what that face was derived from, and reads the answer in the vocabulary the chain
itself pays on (r1850/r1934: only `STALE` or `face missing` earns a re-derive).

## What it found on 2026-11-30 (panel tail 2026-11-30)

| | |
|---|---|
| committed scripts importing the panel builder | **199** |
| ... that expose a `check` | **81** |
| ... that answered inside 45 s | **73** |
| ok (face still reproduces) | **50** |
| stale, saying `STALE`/`face missing` | **20** |
| failed without saying why | **3** |
| too slow to answer at all | **8** |

Wall time 101 s, no network, no panel build. Raw face: `results/panel_consumer_staleness.json`.

The important number is not 20. It is that **20 is not the whole story**: the remaining 118
importers have no `check` branch, so nothing in this tree can tell whether they still agree
with the panel. That is printed as `consumers_without_check` instead of being left for a
reader to assume the silence means clean.

## Three faces are stale and cannot be healed

`etf_book_bootstrap_ci`, `etf_book_capacity_at_size`, `etf_book_universe_leg_audit` all fail
because an input moved, and all three say so — in words the chain does not recognise
("maxdd does not match the reference face at the same cutoff", "面回答的是 2026-11-27 的票面…
先跑 run", "evidence_tail '2026-11-27' -> '2026-11-30'"). `Tools/s6_chain_bmc.py::run_leg`
pays a writer only when the probe text carries `STALE` or `face missing`, so these three are
permanently stale until their wording is fixed: the fix is in the sentence, not in the data.

`capacity_at_size` adds a second defect: its own message comes out as mojibake
(`闈㈠洖绛旂殑鏄?...`) because the Chinese string is encoded by the child's console code page and
never round-trips. A drift sentence a person cannot read is the same as no sentence.

## Eight checks cost a run

`bench_cash_window_sensitivity`, `bench_defensive_sleeve_vehicle`, `etf_book_band_ruler`,
`etf_book_cadence_start_dates`, `etf_book_calendar_book`, `etf_book_cost_tape`,
`etf_book_permission_persistence`, `etf_book_skip_the_exit` did not answer in 45 s. For a
`check` that is the r1935 lesson again: if asking "are you stale" costs as much as the
re-derive, the chain has no cheap question to ask and will pay the full writer or nothing.

## What was repaired this round

- `etf_book_year_gate` re-derived on the 2026-11-30 panel: **ADMIT**, OOS Sharpe 1.7317
  (line 0.7), CAGR after cost 11.37% (line 6.0%), caliber `CALIBER_KEEPS_Y4` (lag-0 top-2
  71.35 / lag-1 74.56, gap 3.21 pp). 56 s.
- The census is wired into the chain as leg `panel_consumer_staleness` (probe = the face's
  own `check`, ~0.6 s; writer = the 101 s family walk, paid only when the census no longer
  describes the tree), so this question is asked every chain pass from now on.

## What this round did not repair (named, not hidden)

- `etf_book_width_return` needs more than 150 s to re-derive; it was left for a round that
  can give it a full window. The census keeps it in the `stale` list.
- `etf_book_size_rulers_decision` re-derived and **then disagreed with itself**: its receipt
  says `IDENTITY_BROKEN` while its own check re-derives `SIZE_IS_A_RULER_CHOICE`. That is the
  band_ruler/k_grid identity family that r2207/r2208 closed and the 11-30 panel change has
  reopened; it is a defect, not drift, and is not fixed by re-running.
- The 3 unlabeled faces' wording, the 8 slow checks, and the 20 stale re-derives (other than
  year_gate) are the work list, not the round's output.
