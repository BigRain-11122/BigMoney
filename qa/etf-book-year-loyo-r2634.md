# QA — etf_book_year_leave_one_out (r2634 bm-c)

Face: `results/etf_book_year_leave_one_out.json`
Writer: `scripts/etf_book_year_leave_one_out.py`

## Commands run in this round (2026-12-09 03:4x +08:00)

| command | rc | evidence |
|---|---|---|
| `python scripts/etf_book_year_leave_one_out.py --selftest` | 0 | `selftest: 20/20 PASS` |
| `python scripts/etf_book_year_leave_one_out.py` | 0 | `cagr_from_years=11.3623% headline=11.3700% tie=True`; `best=2025 cagr_without_best=6.7633% cost=4.60pp`; `beat_ew=7/7 verdict=RECORD_SPREAD_ACROSS_YEARS` |
| `python scripts/etf_book_year_leave_one_out.py check` | 0 | `CHECK OK verdict=RECORD_SPREAD_ACROSS_YEARS cagr=11.3623% cagr_wo_best=6.7633%` |

## What the selftest proves (each leg names its counter-example)

* `compound_identity` — `(1+cagr)^years` equals the product of yearly links.
* `loyo_identity_<year>` ×7 — deleting a year and re-annualising over the remaining span
  reproduces the full product exactly (convention: one year = one link, span weights the
  denominator). This is the leg that caught the first draft: it had re-exponentiated the
  deleted year's return by its span, which is a different arithmetic and failed for every year.
* `best_year_costs_cagr` / `worst_year_pays_cagr` — sign of the leave-one-out effect.
* `spans_sum_to_years` — day-count spans add up to the headline 6.93 years (0.02 tol).
* `verdict_flags_one_year` / `verdict_flat_is_spread` / `verdict_boundary_is_half` —
  the verdict rule fires on a one-year-carried synthetic record, stays quiet on a flat one,
  and crosses at the pinned 50% line.
* `digest_moves_on_tiny_change` / `digest_is_stable` — the input digest moves on a 1e-6 change
  in one year and does not move when the same payload is rebuilt (no clock in the digest).
* `tie_gate_rejects_1pp` — a headline CAGR off by 1pp breaks the cross-face tie.
* `beat_ew_count` — the year-by-year beat count is arithmetic, not a claim.
* `all_numbers_finite` — no NaN/inf in the published numbers.

## Negative controls (live, this round)

* Mutating the tear sheet's 2025 return by 1e-6 inside the selftest payload moves the digest
  (`digest_moves_on_tiny_change` PASS) — i.e. a real upstream move cannot pass as unchanged.
* A synthetic headline CAGR 1pp away from the compounded years is rejected by the tie gate
  (`tie_gate_rejects_1pp` PASS) — the face cannot silently disagree with the tearsheet.

## Honest limits

* No re-simulation: the face re-reads the published year table only.
* `check` reads STALE (rc3) when the tearsheet's year table, cutoff or headline moves; it does
  not rebuild. Exit 4 means the years no longer compound to the headline CAGR.
* Annual-observation Sharpe 0.897 is a different ruler from the daily 1.121; not compared.
