# ETF book -- does a vol target clear the calendar today?

As-of 2026-12-25. Verdict: **STILL_REFUSED** -- no arm clears it; the wait in r1428 is not a scaling artifact

| arm | vol target | verdict | median CAGR | median Sharpe | median maxDD | turnover |
|---|---|---|---|---|---|---|
| unscaled | None | REFUSED | 13.63% | 0.916 | -18.4% | 1.54 |
| vt08 | 0.08 | REFUSED | 8.36% | 0.861 | -13.6% | 1.07 |
| vt06 | 0.06 | REFUSED | 6.4% | 0.827 | -10.34% | 0.84 |
| vt04 | 0.04 | REFUSED | 4.28% | 0.797 | -6.95% | 0.56 |
| vt03 | 0.03 | REFUSED | 3.23% | 0.797 | -5.23% | 0.42 |
| vt02 | 0.02 | REFUSED | 2.16% | 0.797 | -3.5% | 0.28 |

## Does scaling move the ruler?

* **effective_years** -- max |d| across 25 phase pairs = 0.908297, arm median range 0.354451. scaling does move this ruler (max |d| 0.908297) but the arm median moves 0.354451 and no arm admits: de-risking is not an admission lever here
* **years_for_half** -- max |d| across 25 phase pairs = 1.0, arm median range 0.0. scaling does move this ruler (max |d| 1.0) but the arm median moves 0.0 and no arm admits: de-risking is not an admission lever here

## Why each arm was refused

* **unscaled** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.729543 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt08** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 5.028249 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt06** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.926145 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt04** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.673798 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt03** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.71346 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED
* **vt02** -- gate CAPACITY_LIMITED; ruler FAIL years_for_half
  - rulers: effective_years median 4.752728 vs line 3.0 (PASS); years_for_half median 2.0 vs line 3 (FAIL)
  - gate verdicts per phase: CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED, CAPACITY_LIMITED

Money face is published beside every verdict on purpose: a scaling that clears the calendar by earning nothing is not supply, and one that earns by concentrating the year is exactly what the elected ruler refuses.
