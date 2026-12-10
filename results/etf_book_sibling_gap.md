# ETF book -- the sibling premium gap: a price today, or a rule?

session `2026-12-10` | ticket `TICKET-2026-12-09.json` | source `results\etf_book_sibling_entry.json`

**no pair carries a gap that can be read: 1 pair(s) unverifiable or immaterial**

| leg | sibling | index | today gap | history mean | sd | days | percentile | verdict |
|---|---|---|---|---|---|---|---|---|
| 510100 | 510050 上证50ETF华夏 | LBL:上证50ETF | 0.1275 pp | -65.5675 pp | 37.6835 | 1740 | 99.89 | NO_GAP |

## 510100 -> 510050 (NO_GAP)

today's gap is under the 0.5 pp materiality line: nothing to swap

- window 2019-10-09..2026-12-09 (1740 common sessions), reconstructed gap mean -65.5675 pp, median -72.2744 pp, sd 37.6835 pp
- today z = 1.743, percentile = 99.89, positive on 0% of sessions
- half-split means -93.6224 pp / -37.5126 pp; last 250 sessions mean -2.3274 pp
- NAV-base offset pinned today = 0.2178 pp (the raw close ratio level, 0.35 pp, is not a premium)
- 2 step(s) > 3.0 sd: 2023-02-13 +17.48pp, 2025-03-10 +69.75pp

## legs the sibling face could not price

- 512040: this ticker is not on the board the label test reads
- 159209: no other live ticker writes this label on the board
- 159207: no other live ticker writes this label on the board
- 159758: no other live ticker writes this label on the board

## the board's own labels, adjudicated by the prices (2026-12-10)

A leg the hand map could not name is retried here: if two live tickers carry the identical index label, the median day-over-day change of their gap decides whether they are one basket. The line is 0.30 pp (median, not sd: a 5:1 split is one step and must not be read as a tracking gap).

| leg | label | same-label | live alts | gap median day change | state |
|---|---|---|---|---|---|
| 512040 | - | 0 | 0 | - | NOT_ON_BOARD |
| 159209 | 红利质量 | 1 | 0 | - | NO_ALTERNATIVE |
| 510100 | 上证50ETF | 7 | 1 | 0.068 pp | LABEL_IS_A_BASKET |
| 159207 | 高股息 | 1 | 0 | - | NO_ALTERNATIVE |
| 159758 | 红利50 | 0 | 0 | - | NO_ALTERNATIVE |

- 512040: this ticker is not on the board the label test reads
- 159209: no other live ticker writes this label on the board
- 510100: the board writes the same label and the gap's median day change is 0.068 pp (<= 0.30): the price history agrees these hold the same basket
- 159207: no other live ticker writes this label on the board
- 159758: no other live ticker writes this label on the board

## caveats

- the reconstructed gap is anchored on ONE session's IOPV pair; every earlier value inherits the assumption that the two funds' NAV-per-unit ratio has not moved, and steps are published as the evidence against that assumption
- closes are as-traded, not total-return: a distribution to one fund only lands as a step and is flagged, not corrected
- same index, not same basket: tracking difference, fee, size, quotation width and FX-hedge policy are NOT priced here
- premium history from our own board starts at one session; this face uses the price ratio for history precisely because it is the only long series we have
- a step is a flag, not an error: the level after a step is still the level a buyer would pay today
- a leg the hand map could not name is retried on the board's own label, and the price history has to agree before a swap is priced (label_family block); a label match alone is never treated as the same basket
