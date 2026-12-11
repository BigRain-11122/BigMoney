# One trade, three numbers: which of 10.25% and 3.05% is the money?

> Rendered from `results/basis_timing_frames/FRAMES.json` by
> `scripts/basis_timing_frames.py`. Every figure below is generated; retyping one in
> this prose is a bug.

The frozen size rule on the index-futures basis is published in three places and each
place quotes a different return for the same rule and the same window. The GO decision
was judged on the **carry** frame, which counts only `w*(futures - index)` and is a
per-notional attribution. The account a holder actually owns earns
`w*futures_return - cost`, which carries the index's own return -- and, because the
percentile rule leans hardest into the position exactly when the discount is widest
(usually after a fall), that beta leg is not neutral. This page names the difference
instead of letting a reader pick whichever number they opened first.

## What each frame is allowed to mean

- **carry on notional** -- the size of the discount harvest. Not a return you can
  spend: it strips the index leg for free.
- **account** -- what the holder compounds. This is the money number.
- **constant same-weight** -- the same average exposure with no day picking. The gap
  between this and the account is what the percentile's *timing* bought; the gap
  between this and carry is what the exposure level bought.
- **bridge** -- arithmetic only, because linear means add and compounding does not.
  `carry + beta + roll gap = net`, residual printed. The beta bucket is split into
  "same average exposure" and `cov(w, r_i)`, the adverse-alignment term.

## What the hedge breakeven means

`carry geo - account geo` is the ceiling on what a beta hedge may cost per year before
the hedged container stops beating the account as it stands. It is **not** a quote for
any real hedge: borrow, tracking error and the second leg's costs all live inside that
ceiling, and none of them is measured here.


<!-- FRAMES-BLOCK:BEGIN -->

**verdict** `THE_BETA_ALIGNMENT_EATS_THE_CARRY`

window ends 2026-12-10 · evidence_cutoff 2026-12-10 · cost 1.5bp/side · rule imported from `paper_basis_timing.weight_for`

| product | carry on notional | account | constant same-weight | carry - account (= hedge breakeven) |
|---|---:|---:|---:|---:|
| IC | 10.27% | 3.07% | 1.07% | 7.20 pp |
| IM | 9.55% | 1.01% | -0.39% | 8.54 pp |

| product | carry arith | beta arith | of which cov(w, r_i) | roll gap | = net arith | net geo | drag |
|---|---:|---:|---:|---:|---:|---:|---:|
| IC | 9.83 | -5.73 | -7.33 | 0.22 | 4.31 | 3.07 | 1.25 |
| IM | 9.18 | -7.36 | -7.54 | 0.82 | 2.65 | 1.01 | 1.63 |

identity residual max 0.000001 pp (arithmetic rows add exactly; the geometric column never does)

covariance bucket under the rule's own shifted weights (multiset and jumps preserved, only the alignment broken):

- **IC** actual -7.33 pp · shifted median 2.34 pp · 5% tail -2.57 pp · none of 250 copies as adverse (p<0.004)
- **IM** actual -7.54 pp · shifted median 2.70 pp · 5% tail -4.37 pp · 2 of 250 copies as adverse (p=0.008)

- **IC** `THE_BETA_ALIGNMENT_EATS_THE_CARRY` — carry 10.27% vs account 3.07% (7.20pp): the rule holds 0.4956 average weight but its exposure covaries -7.33pp/yr with the index, corr(w, r_i)=-0.054, and only 0.0% of 250 shifted copies of its own weight series are as adverse (p<0.004)
- **IM** `THE_BETA_ALIGNMENT_EATS_THE_CARRY` — carry 9.55% vs account 1.01% (8.54pp): the rule holds 0.5261 average weight but its exposure covaries -7.54pp/yr with the index, corr(w, r_i)=-0.047, and only 0.8% of 250 shifted copies of its own weight series are as adverse (p=0.008)

<!-- FRAMES-BLOCK:END -->








