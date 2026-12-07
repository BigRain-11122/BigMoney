# Which day is this NAV from?

board session: 2026-12-04 · rows with a price: 205 · minimum move that can date a row: 1.0%

## Verdict

- ALL: SINA_IS_TODAY_BOARD_IS_YESTERDAY -- dated sina 90/131 on today's path, board 113/131 on yesterday's close; 1 board rows sit beyond the day's move (0 with the price at the band and both sources agreeing, 1 with the sources disagreeing)
- R2212_GAP_SET: MIXED -- board same/prev=4/7, sina same/prev=12/0 over 15 movers
- TICKET: EVERY_LEG_DATED -- 1/5 dated; 1 on today's path; 4 undecidable (price barely moved: 510760, 159655, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-04.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86262.9 | UNDECIDABLE | UNDECIDABLE | 2026-12-07 | n/a | n/a | -0.71 | UNDECIDABLE |
| 512040 | equity | 86240.7 | PREV_SESSION | SAME_SESSION | 2026-12-07 | 0.087 | 1.079 | 2.03 | DATED |
| 159655 | crossborder | 86150.4 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-07 | n/a | n/a | -0.68 | UNDECIDABLE |
| 513690 | crossborder | 86222.4 | UNDECIDABLE | UNDECIDABLE | 2026-12-07 | n/a | n/a | 0.54 | UNDECIDABLE |
| 159519 | crossborder | 86197.8 | UNDECIDABLE | UNDECIDABLE | 2026-12-07 | n/a | n/a | 0.00 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.

**The `source date` column is not a session.** 156 row(s) print a date LATER than
the board session (2026-12-04) -- e.g. a Saturday -- on a number the feed did not
recompute: 158006, 158009, 159007, 159010, 159011, 159012, 159013, 159016, 159017, 159018, 159019, 159021.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 205 | 131 | 8 | 113 | 0 | 0 | 1 | 90 | 2 | 49 |
| r2212 gap set | 27 | 15 | 4 | 7 | 0 | 0 | 0 | 12 | 0 | 0 |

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

board 9 and sina 2 of 131 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158082 | 0.9047 | None | 0.307 | n/a | PREV_SESSION | NO_DATA | -2.96 |
| 159018 | 0.8169 | 0.8293 | 0.173 | 1.300 | PREV_SESSION | SAME_SESSION | 1.35 |
| 159040 | 0.844 | 0.8602 | 0.611 | 1.511 | BETWEEN | OVERSHOOT | 2.16 |
| 159072 | 0.9475 | 0.9561 | 0.350 | 1.210 | PREV_SESSION | SAME_SESSION | 1.06 |
| 159078 | 0.8001 | 0.7937 | -0.137 | 0.663 | PREV_SESSION | SAME_SESSION | -1.00 |
| 159099 | 0.8198 | 0.8094 | 0.306 | 0.918 | PREV_SESSION | SAME_SESSION | -2.06 |
| 159101 | 0.5823 | 0.5901 | 0.630 | 1.410 | BETWEEN | OVERSHOOT | 1.74 |
| 159131 | 0.6993 | 0.7029 | 1.329 | 1.843 | SAME_SESSION | OVERSHOOT | 1.01 |
| 159155 | 0.6129 | 0.6054 | 0.310 | 1.060 | PREV_SESSION | SAME_SESSION | -1.62 |
| 159239 | 0.5488 | 0.5507 | 0.618 | 0.791 | BETWEEN | SAME_SESSION | 2.03 |
| 159251 | 0.6055 | 0.6137 | 0.654 | 1.285 | SAME_SESSION | SAME_SESSION | 2.18 |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159077 | 0.6793 | 0.6792 | 2026-12-07 | 0.6800 | 0.6700 | -1.47 | 0.080 |
| 159257 | 0.709 | 0.709 | 2026-12-07 | 0.7100 | 0.6780 | -4.51 | 0.031 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159047 | 0.8417 | None | nan | 0.8270 | 0.8360 | 1.09 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

