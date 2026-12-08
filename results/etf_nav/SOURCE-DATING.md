# Which day is this NAV from?

board session: 2026-12-08 · rows with a price: 205 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_7 -- board 131/144 on today's path, dated sina 74/144 on it and 7/144 on yesterday's close even though it prints today; 13 board rows sit beyond the day's move (7 with the price at the band and both sources agreeing, 6 with the sources disagreeing)
- R2212_GAP_SET: BOTH_CURRENT_BUT_SINA_LAGS_ON_1 -- board 21/29 on today's path, dated sina 16/29 on it and 1/29 on yesterday's close even though it prints today; 8 board rows sit beyond the day's move (7 with the price at the band and both sources agreeing, 1 with the sources disagreeing)
- TICKET: EVERY_LEG_DATED -- 2/5 dated; 2 on today's path; 3 undecidable (price barely moved: 159655, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-08.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86233.0 | SAME_SESSION | SAME_SESSION | 2026-12-08 | 0.994 | 1.006 | 1.28 | DATED |
| 512040 | equity | 86273.2 | SAME_SESSION | SAME_SESSION | 2026-12-08 | 0.820 | 0.813 | 1.24 | DATED |
| 159655 | crossborder | 86136.9 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-09 | n/a | n/a | 0.89 | UNDECIDABLE |
| 513690 | crossborder | 86301.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-08 | n/a | n/a | 0.45 | UNDECIDABLE |
| 159519 | crossborder | 86286.6 | UNDECIDABLE | UNDECIDABLE | 2026-12-08 | n/a | n/a | 0.30 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.

**The `source date` column is not a session.** 1 row(s) print a date LATER than
the board session (2026-12-08) -- e.g. a Saturday -- on a number the feed did not
recompute: 159655.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 205 | 144 | 131 | 0 | 0 | 7 | 6 | 74 | 7 | 76 |
| r2212 gap set | 36 | 29 | 21 | 0 | 0 | 7 | 1 | 16 | 1 | 0 |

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

board 7 and sina 4 of 144 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158907 | 1.0261 | None | 1.392 | n/a | OVERSHOOT | NO_DATA | 1.29 |
| 159010 | 0.6835 | 0.6848 | 1.250 | 1.343 | SAME_SESSION | SAME_SESSION | 2.10 |
| 159089 | 0.8654 | None | 1.386 | n/a | OVERSHOOT | NO_DATA | 1.65 |
| 159106 | 0.8051 | 0.8045 | 0.675 | 0.625 | SAME_SESSION | BETWEEN | 1.51 |
| 159109 | 0.7161 | 0.7189 | 1.310 | 1.590 | SAME_SESSION | OVERSHOOT | 1.42 |
| 159120 | 0.5613 | 0.5632 | 1.300 | 1.473 | SAME_SESSION | OVERSHOOT | 2.01 |
| 159125 | 0.5808 | 0.5835 | 1.311 | 1.611 | SAME_SESSION | OVERSHOOT | 1.58 |
| 159132 | 0.94 | 0.919 | 1.625 | 0.312 | OVERSHOOT | PREV_SESSION | 1.75 |
| 159135 | 0.5936 | 0.5954 | 1.236 | 1.400 | SAME_SESSION | OVERSHOOT | 1.90 |
| 159152 | 0.5871 | 0.5894 | 1.373 | 1.582 | OVERSHOOT | OVERSHOOT | 1.92 |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159017 | 0.8507 | 0.8438 | 2026-12-08 | 0.8420 | 0.8510 | 1.07 | 0.200 |
| 159057 | 0.9809 | 0.9669 | 2026-12-08 | 0.9680 | 0.9800 | 1.24 | -0.092 |
| 159123 | 0.6989 | 0.6873 | 2026-12-08 | 0.6870 | 0.6980 | 1.60 | 0.027 |
| 159132 | 0.94 | 0.919 | 2026-12-08 | 0.9140 | 0.9300 | 1.75 | 0.312 |
| 159141 | 0.8974 | 0.8696 | 2026-12-08 | 0.8670 | 0.8960 | 3.34 | 0.090 |
| 159148 | 0.9069 | 0.8995 | 2026-12-08 | 0.8980 | 0.9070 | 1.00 | 0.167 |
| 159161 | 0.8153 | 0.8004 | 2026-12-08 | 0.7990 | 0.8150 | 2.00 | 0.088 |

## Board numbers beyond the day's move, with both sources agreeing

7 of 13 rows: 0 at the price band, 7 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159015 | 0.6777 | 0.6798 | 0.309 | 0.6620 | 0.6730 | 1.66 |
| 159040 | 0.8692 | 0.8682 | 0.115 | 0.8510 | 0.8620 | 1.29 |
| 159102 | 0.8012 | 0.8043 | 0.385 | 0.7810 | 0.7940 | 1.66 |
| 159105 | 0.9091 | 0.9127 | 0.394 | 0.8840 | 0.9010 | 1.92 |
| 159128 | 0.5863 | 0.589 | 0.458 | 0.5730 | 0.5820 | 1.57 |
| 159130 | 0.9129 | 0.9166 | 0.404 | 0.8860 | 0.9040 | 2.03 |
| 159152 | 0.5871 | 0.5894 | 0.390 | 0.5720 | 0.5830 | 1.92 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 158003 | 0.9621 | None | nan | 0.9250 | 0.9480 | 2.49 |
| 158906 | 1.0014 | None | nan | 0.9750 | 0.9900 | 1.54 |
| 158907 | 1.0261 | None | nan | 1.0080 | 1.0210 | 1.29 |
| 159047 | 0.8581 | None | nan | 0.8360 | 0.8490 | 1.55 |
| 159089 | 0.8654 | None | nan | 0.8460 | 0.8600 | 1.65 |
| 159132 | 0.94 | 0.919 | 2.285 | 0.9140 | 0.9300 | 1.75 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

