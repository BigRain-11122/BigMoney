# Premium persistence -- is today's cross-border premium a condition or a convention?

Ticket: `results\etf_book_order\TICKET-2026-12-09.json` (session 2026-12-09, read from `base_bar`)

## Answer

**TODAYS_PREMIUM_IS_A_CONVENTION** -- 1 leg(s) (512040) move more when the NAV stamp shifts than the premium they print

| leg | class | n | median % | today % | share>0 | half-life (sess) | crossings/100 | lag spread (today) | verdict |
|---|---|---|---|---|---|---|---|---|---|
| 512040 | equity | 1924 | 0.02 | 1.78 | 0.506 | 0.2 | 47.5 | 2.55 | **LAG_DOMINATED** |
| 159209 | equity | 0 | - | - | - | - | - | - | **UNPRICED** |
| 510100 | equity | 0 | - | - | - | - | - | - | **UNPRICED** |
| 159207 | equity | 0 | - | - | - | - | - | - | **UNPRICED** |
| 159758 | equity | 0 | - | - | - | - | - | - | **UNPRICED** |

## What this face will not say

- the NAV panel carries no subscription-status column, so the 限购 hypothesis is tested through its observable implication (a standing positive level) and against the NAV-stamp alternative; standing level is consistent with, not proof of, a limited fund

- Stamp freshness: a leg with `stamp_skipped` printed a NAV the panel had already superseded, so its 'today' premium is that many stamps old. Refresh the premium face (fetch) before quoting it.

A high premium is not a sell signal: a limited fund can stay expensive for years. The stamp ladder only bounds how much of the reading is accounting.
