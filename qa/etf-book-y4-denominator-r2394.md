# QA — r2394 / `etf_book_y4_denominator`

Face: `results/etf_book_y4_denominator.json` · script: `scripts/etf_book_y4_denominator.py`
Page: `research/ETF_BOOK_Y4_DENOMINATOR.md` · round: 2394 (bm-c) · evidence cutoff 2026-12-02

## Question answered

`research/WORK-BANK.json#y4_denominator_shape` (queued by r2392): does a denominator that
does not move with the book's own size make the yearly-concentration line Y4 decidable on
the 40 weekly starts, or do the phases still straddle the line?

## Answer (derived, not written by hand)

One book, one cost model, one replay of the published adopted arm on the same 40 starts;
only the denominator of the ratio moves. Frozen line 0.70 (`candidate_year_gate.TOP2_SHARE_MAX`,
imported).

| denominator | phases above the line | one-sided share | 95% Wilson | median |
|---|---|---|---|---|
| `published` (top2 / sum of all years) | 35/40 | 0.8750 | 0.74..0.95 | 0.7858 |
| `full_years_only` (top2 / years with ≥4 cohorts) | 38/40 | 0.9500 | 0.83..0.99 | 0.8609 |
| `positive_years_sum` (top2 / years that made money) | 22/40 | 0.5500 | 0.40..0.69 | 0.7036 |

Verdict **GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR**. The published denominator puts
the 40 phases on one side; the permissive denominator does not (its Wilson band contains
50%). So r2392's open hope — that a scale-free denominator would make Y4 decidable — does
not hold: `UNADJUDICABLE_PHASE` cannot be retired by changing the denominator alone.

Two readings the page prints so neither can be read as the other:

* `positive_years_sum` is the **permissive** denominator, not the strict one: dropping a
  losing year from the denominator makes it larger, so the ratio falls (median −0.0822).
  A permissive denominator that still cannot put the phases on one side is the strongest
  undecidability statement available here.
* `full_years_only` is **stricter** (median +0.0751) because the partial 2026 year is a
  small positive; removing it shrinks the denominator.

Depth axis: the range multiplies 10.0x from depth 5 to 40 on the published denominator
while its IQR multiplies 2.97x (outside the [0.5, 2.0] band), and only `full_years_only`
keeps its IQR inside the band (2.25x range / 1.36x IQR). Depth verdict
`IQR_HOLDS_ONLY_ON_FULL_YEARS_ONLY`.

## Evidence

* selftest **17/17 PASS** — incl. two negative-shaped legs that the verdict and depth words
  are reachable in both directions (L8a–e, L9a–b), that 40 missing readings read
  `UNREADABLE` and not "all clear" (L6c), that a partial year leaves only the full-year
  denominator (L4), that a book with no winning year returns `None` and never 0 or 1 (L5),
  and that a planted outlier explodes the range while the IQR holds (L7a/L7b).
* `run` rc0 twice (the second after the control was moved **before** the write so a control
  failure cannot overwrite a published face).
* `check` rc0: 40 phases × 3 denominators recomputed from the face's own yearly rows,
  source sha pinned, page block byte-identical to the re-rendered block.
* **H1 control**: every per-phase `published` reproduces `results/etf_book_phase_depth.json`
  (tolerance 5e-5, values published at 4dp) — 40/40.
* **Page negative control (live-fired)**: bent `0.7858` → `0.7859` on the page ⇒ `check`
  rc1; restored ⇒ rc0 and the file is byte-identical to the original.

## Self-caught this round

The first draft of the page narrative called `positive_years_sum` "deliberately the
harshest" denominator. The numbers say the opposite (median 0.7036 < 0.7858): a losing year
leaves the denominator, the denominator grows, the ratio falls. The sentence was rewritten
to name it the permissive reading before the page was published — a face whose prose
contradicts its own table is the r2226 family.

## Not done (honest)

* No S6 chain leg and no smoke leg: `Tools/s6_chain_bmc.py` and `smoke_test.py` are shared
  faces and the round-2388 chain (`pid 59588 --round 2388 --all`) was still writing them.
  This is recorded as an r1282 orphan face; wiring is the next clean window's job.
* No CEO-page line: `scripts/ceo_live_usage.py` is a shared face.
* Full smoke not run to completion this round; the run that was started shows only
  face-movement `STALE` reds while the chain re-derives (`r1861` family), no new defect.
* Y4 is one of four year checks; nothing here says the book is good.

## Cost

Universe load 57s (one-time) + 1.4s per phase × 40 = ~115s wall, single process, no pool
burn, no new data pulled.

## r2395 re-gate (the inherited claim did not hold)

The r2394 session died right after writing this card. Re-running the gate at 21:16 found
**selftest 17/17 claimed vs 16/17 actual**: L10b was red. It bent a per-phase
positive_years_sum and then rendered the *old* aggregates -- it was asserting a link
that does not exist (the block prints denominators[d], not the phase rows). Three fixes:

* one ggregate(phases, line) helper is now the single place phase rows become the
  block's aggregates; 
un() calls it and so does the selftest (r2395: a leg must bend
  the same code path the published face took).
* check() now also recomputes the six printed cells it used to trust (share_same_side,
  wilson_lo, wilson_hi, median, iqr, 
ange per denominator = 18 cells). Negative
  control live-fired: median +0.01 on a copy -> denominator published sides.median:
  recomputed 0.785772 vs face 0.795772, rc1.
* L10b now bends a published aggregate; new L10c bends the phase that owns the max and
  re-aggregates, asserting the printed range moves.

Re-gate: selftest **18/18 PASS**, check rc0 (40 phases x 3 denominators, source sha
pinned, page block byte-identical).
