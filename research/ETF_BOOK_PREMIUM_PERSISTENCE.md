# Premium persistence -- is today's cross-border premium a condition or a convention?

Ticket: `results\etf_book_order\TICKET-2026-12-08.json` (session 2026-12-08, read from `evidence_cutoff`)

## Answer

**TODAYS_PREMIUM_IS_A_CONVENTION** -- 4 leg(s) (510760,512040,513690,159519) move more when the NAV stamp shifts than the premium they print

| leg | class | n | median % | today % | share>0 | half-life (sess) | crossings/100 | lag spread (today) | verdict |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 1513 | 0.04 | -0.29 | 0.525 | 0.3 | 52.1 | 5.60 | **LAG_DOMINATED** |
| 512040 | equity | 1923 | 0.02 | 2.29 | 0.506 | 0.2 | 47.6 | 2.56 | **LAG_DOMINATED** |
| 159655 | crossborder | 1001 | 1.33 | 8.27 | 0.782 | 7.9 | 21.0 | 2.34 | **MIXED** |
| 513690 | crossborder | 1348 | -0.03 | -1.70 | 0.487 | 1.3 | 35.3 | 2.41 | **LAG_DOMINATED** |
| 159519 | crossborder | 791 | 0.22 | -2.55 | 0.559 | 0.8 | 34.1 | 3.42 | **LAG_DOMINATED** |

## What this face will not say

- the NAV panel carries no subscription-status column, so the 限购 hypothesis is tested through its observable implication (a standing positive level) and against the NAV-stamp alternative; standing level is consistent with, not proof of, a limited fund

- Stamp freshness: a leg with `stamp_skipped` printed a NAV the panel had already superseded, so its 'today' premium is that many stamps old. Refresh the premium face (fetch) before quoting it.

A high premium is not a sell signal: a limited fund can stay expensive for years. The stamp ladder only bounds how much of the reading is accounting.
