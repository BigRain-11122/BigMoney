# QA — basis timing frames (r2400, bm-c)

Task: put the three published numbers for one frozen rule on a single page and name the
difference, so a reader cannot quote the attribution frame as if it were a return.

## What was produced

- `scripts/basis_timing_frames.py` — run / check / selftest
- `results/basis_timing_frames/FRAMES.json` — the face (evidence_cutoff 2026-12-02)
- `research/BASIS-TIMING-FRAMES.md` — the page (rendered block, byte-checked)

## Delivery checklist (charter §)

| item | evidence | state |
|---|---|---|
| question stated and one number asked for | docstring "Why this face exists"; one verdict per product | PASS |
| reading rules frozen before the numbers | docstring "Frozen reading rules"; constants AGREE_PP / P_LINE | PASS |
| every printed figure is generated, none retyped | page block is rendered by `block_text()`; `check()` compares byte-for-byte | PASS |
| identity the decomposition rests on is asserted | arithmetic bridge residual printed (`1e-06` pp) and re-asserted in `check()` | PASS |
| mechanism claim carries a null | weight-shift null 1..250 sessions, printed beside the covariance bucket | PASS |
| negative controls actually run | L16 hand-edited face -> rc1; L17 hand-edited page -> rc1; both restore | PASS |
| no shared face touched | writes only `results/basis_timing_frames/` and `research/BASIS-TIMING-FRAMES.md` | PASS |
| no network, no heavy compute | reads two in-repo panels; runtime < 2 s | PASS |

## Numbers this round added

| | IC | IM |
|---|---:|---:|
| carry on notional (the frame the GO was judged on) | 10.25% | 9.57% |
| account (what the holder compounds) | 3.05% | 1.01% |
| constant same-weight control | 1.04% | -0.29% |
| carry − account | 7.20 pp | 8.57 pp |
| of which `cov(w, index)` | −7.34 pp/yr | −7.73 pp/yr |
| shift-null (2..251 sessions) | none of 250 as adverse (p<0.004) | 3 of 250 (p=0.012) |

## Self-corrections made during the round (all caught by the checks, not after)

1. First `_synthetic()` drove the weight from `ri[:-1]`, i.e. from *yesterday's* index
   return, while the replay's weight is the previous row's — the estimator was being
   asked to find a covariance that the fixture had deliberately lagged away. L04/L05
   failed; the fixture now drives row `k-1` from `ri[k]`.
2. `check()` compared the page block against `block_text()` including its trailing
   newline while the parsed block never has one — every run reported a hand-edit that
   had not happened. Both sides now come from the same parser.
3. `render()` appended a fresh `END` marker on each run (`old.split(END,1)[1]` kept the
   earlier marker in the tail), so the page grew a stack of `<!-- FRAMES-BLOCK:END -->`
   lines. Caught by eye on the rendered page; `rsplit` now replaces the last marker only.
4. The mechanism sentence originally read `p=0.00`, which reads like a certainty. With
   0/250 shifts the honest phrase is `p<0.004`; the renderer now says that.

## What this does not claim

- It does not reprice a single bar: `check()` re-runs `paper_basis_timing_net.replay`
  and requires every frame to reproduce (tol 5e-3 pp).
- It does not claim the covariance bucket will persist. The null says this *realized
  weight path* was unusually badly timed against this *realized index path*; a rule
  whose basis widens after declines will keep that shape as long as sellers of the
  discount are the ones who need hedges.
- The hedge breakeven (7.20 / 8.57 pp per year) is a ceiling, not a quote: borrow,
  tracking error and a second leg's costs all live inside it and none is measured here.
- It does not retire the GO. The GO was a statement about the carry frame; this page
  adds what that frame is worth to an account that holds the beta, and leaves the
  published verdict untouched (only GM/council may change a published verdict).

## Method card text (append deferred: repo under CONTENTION, shared face held back)

> **A published number can be right and still be the wrong number to quote.**
> `bench_basis_timing_size` says IC's frozen size rule earns 10.25%/yr and
> `paper_basis_timing_net` says the account earns 3.05%/yr. Both reproduce. The bridge
> is linear and exact: carry 9.81 + beta −5.73 (of which `cov(w, index)` −7.34) + roll
> gap 0.22 = 4.30 arithmetic, compounded 3.05. The carry frame strips the index leg for
> free; the account pays for it, and this rule pays more than its average weight
> because the discount widens exactly when the index is falling. Whenever two faces
> quote two numbers for one rule, print the bridge and the denominator before asking
> which one is wrong — and if the difference is the beta, quote the account and publish
> the hedge breakeven as the price of collecting the attribution.
