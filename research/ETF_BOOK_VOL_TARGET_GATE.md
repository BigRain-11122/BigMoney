# ETF book -- does a vol target clear the calendar today?

As-of 2026-12-09. Verdict: **STILL_REFUSED** -- no arm clears it; the wait in r1428 is not a scaling artifact

| arm | vol target | verdict | median CAGR | median Sharpe | median maxDD | turnover |
|---|---|---|---|---|---|---|
| unscaled | None | REFUSED | 13.76% | 0.921 | -18.4% | 1.54 |
| vt08 | 0.08 | REFUSED | 8.42% | 0.866 | -13.6% | 1.07 |
| vt06 | 0.06 | REFUSED | 6.44% | 0.831 | -10.34% | 0.84 |
| vt04 | 0.04 | REFUSED | 4.31% | 0.802 | -6.95% | 0.56 |
| vt03 | 0.03 | REFUSED | 3.25% | 0.802 | -5.23% | 0.42 |
| vt02 | 0.02 | REFUSED | 2.18% | 0.802 | -3.5% | 0.28 |

## Does scaling move the ruler?

* **effective_years** -- max |d| across 25 phase pairs = 0.918354, arm median range 0.299457. scaling does move this ruler (max |d| 0.918354) but the arm median moves 0.299457 and no arm admits: de-risking is not an admission lever here
* **years_for_half** -- max |d| across 25 phase pairs = 1.0, arm median range 0.0. scaling does move this ruler (max |d| 1.0) but the arm median moves 0.0 and no arm admits: de-risking is not an admission lever here

## Why each arm was refused

* **unscaled** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.696112 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt08** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.94901 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt06** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.84451 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt04** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.649553 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt03** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.688927 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt02** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.727906 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED

Money face is published beside every verdict on purpose: a scaling that clears the calendar by earning nothing is not supply, and one that earns by concentrating the year is exactly what the elected ruler refuses.
