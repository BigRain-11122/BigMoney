# Which day is this NAV from?

board session: 2026-12-10 · rows with a price: 41 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT -- 12/12 on today's path in both sources
- TICKET: EVERY_LEG_DATED -- 0/5 dated; 5 undecidable (price barely moved: 512040, 159209, 510100, 159207, 159758)

## The legs on the ticket (TICKET-2026-12-10.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 512040 | equity | 80341.8 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-10 | n/a | n/a | 0.41 | UNDECIDABLE |
| 159209 | equity | 80368.2 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-10 | n/a | n/a | 0.55 | UNDECIDABLE |
| 510100 | equity | 80205.6 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-10 | n/a | n/a | 0.17 | UNDECIDABLE |
| 159207 | equity | 80360.0 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-10 | n/a | n/a | 0.57 | UNDECIDABLE |
| 159758 | equity | 80418.0 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-10 | n/a | n/a | 0.88 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 41 | 12 | 12 | 0 | 0 | 0 | 0 | 12 | 0 | 1 |
| r2212 gap set | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Legend: SAME_SESSION = the number sits on today's close path; PREV_SESSION = it
sits on yesterday's close; UNDECIDABLE = the price barely moved, so price alone
cannot tell the two days apart (not agreement). A row BEYOND the day's move is
split three ways because the three cases mean different things:

- `capped` -- the move is >= 9.5% (the band) and both sources agree within 1%: the
  price could not travel to the NAV, so this row is a statement about the band, not
  about a stale number.
- `agreed beyond` -- both sources agree within 1% but the price did not hit a band:
  the NAV moved more than the traded price that day. Not datable from price alone.
- `sources disagree` -- the two sources differ by more than 1% (or one is missing):
  the only case that leaves a real dating question open.

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

