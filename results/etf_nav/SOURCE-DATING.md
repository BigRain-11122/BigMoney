# Which day is this NAV from?

board session: 2026-12-07 · rows with a price: 205 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_1 -- board 118/124 on today's path, dated sina 68/124 on it and 1/124 on yesterday's close even though it prints today; 4 board rows sit beyond the day's move (0 with the price at the band and both sources agreeing, 4 with the sources disagreeing)
- R2212_GAP_SET: BOTH_CURRENT -- 18/19 on today's path in both sources
- TICKET: EVERY_LEG_DATED -- 1/5 dated; 1 on today's path; 4 undecidable (price barely moved: 510760, 159655, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-07.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86275.2 | UNDECIDABLE | UNDECIDABLE | 2026-12-07 | n/a | n/a | -0.71 | UNDECIDABLE |
| 512040 | equity | 86300.5 | SAME_SESSION | SAME_SESSION | 2026-12-07 | 1.075 | 1.079 | 2.03 | DATED |
| 159655 | crossborder | 86141.0 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-07 | n/a | n/a | -0.68 | UNDECIDABLE |
| 513690 | crossborder | 86247.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-07 | n/a | n/a | 0.54 | UNDECIDABLE |
| 159519 | crossborder | 86197.8 | UNDECIDABLE | UNDECIDABLE | 2026-12-07 | n/a | n/a | 0.00 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 205 | 124 | 118 | 2 | 0 | 0 | 4 | 68 | 1 | 76 |
| r2212 gap set | 36 | 19 | 18 | 1 | 0 | 0 | 0 | 14 | 0 | 0 |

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

## Rows within 0.05 of a decision line (the cut decided these, not the data)

board 1 and sina 3 of 124 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 159018 | 0.8292 | 0.8293 | 1.291 | 1.300 | SAME_SESSION | SAME_SESSION | 1.35 |
| 159047 | 0.8392 | None | 1.356 | n/a | OVERSHOOT | NO_DATA | 1.09 |
| 159078 | 0.793 | 0.7937 | 0.750 | 0.663 | SAME_SESSION | SAME_SESSION | -1.00 |
| 159128 | 0.575 | 0.5773 | 1.182 | 1.391 | SAME_SESSION | OVERSHOOT | 1.96 |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159077 | 0.671 | 0.6792 | 2026-12-07 | 0.6800 | 0.6700 | -1.47 | 0.080 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 158037 | 0.9785 | None | nan | 1.0000 | 0.9850 | -1.50 |
| 158088 | 0.9624 | None | nan | 0.9950 | 0.9730 | -2.21 |
| 158905 | 0.9884 | None | nan | 0.9740 | 0.9840 | 1.03 |
| 159047 | 0.8392 | None | nan | 0.8270 | 0.8360 | 1.09 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

