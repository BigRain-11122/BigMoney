# Which day is this NAV from?

board session: 2026-12-03 · rows with a price: 205 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_1 -- board 20/29 on today's path, dated sina 15/29 on it and 1/29 on yesterday's close even though it prints today; 6 board rows sit beyond the day's move (5 with the price at the band and both sources agreeing, 1 with the sources disagreeing)
- R2212_GAP_SET: MIXED -- board same/prev=2/1, sina same/prev=2/0 over 8 movers; 5 board rows sit beyond the day's move (5 with the price at the band and both sources agreeing, 0 with the sources disagreeing)
- TICKET: ONE_OR_MORE_LEGS_UNPROVEN -- 1/5 dated; 1 on yesterday's close (159655); 4 undecidable (price barely moved: 510760, 512040, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-03.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86265.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-03 | n/a | n/a | -0.23 | UNDECIDABLE |
| 512040 | equity | 86248.8 | UNDECIDABLE | UNDECIDABLE | 2026-12-03 | n/a | n/a | 0.00 | UNDECIDABLE |
| 159655 | crossborder | 86171.4 | NO_DATA (board has no row) | PREV_SESSION | 2026-12-03 | n/a | -6.029 | 1.24 | DATED |
| 513690 | crossborder | 86280.2 | UNDECIDABLE | UNDECIDABLE | 2026-12-03 | n/a | n/a | -0.27 | UNDECIDABLE |
| 159519 | crossborder | 86190.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-03 | n/a | n/a | -0.71 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 205 | 29 | 20 | 3 | 0 | 5 | 1 | 15 | 1 | 71 |
| r2212 gap set | 35 | 8 | 2 | 1 | 0 | 5 | 0 | 2 | 0 | 0 |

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

board 4 and sina 3 of 29 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158006 | 0.8352 | 0.8353 | 0.683 | 0.692 | SAME_SESSION | SAME_SESSION | 1.45 |
| 158017 | 0.8208 | None | 0.312 | n/a | PREV_SESSION | NO_DATA | 3.08 |
| 159129 | 0.8735 | 0.8738 | 0.654 | 0.677 | SAME_SESSION | SAME_SESSION | 1.50 |
| 159156 | 0.6597 | 0.6596 | 0.337 | 0.325 | PREV_SESSION | PREV_SESSION | 1.22 |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159156 | 0.6597 | 0.6596 | 2026-12-03 | 0.6570 | 0.6650 | 1.22 | 0.325 |
| 159655 | None | 1.7853 | 2026-12-03 | 1.9300 | 1.9540 | 1.24 | -6.029 |

## Board numbers beyond the day's move, with both sources agreeing

5 of 6 rows: 0 at the price band, 5 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159102 | 0.7921 | 0.7905 | 0.202 | 0.7730 | 0.7830 | 1.29 |
| 159105 | 0.8986 | 0.8968 | 0.201 | 0.8720 | 0.8880 | 1.83 |
| 159130 | 0.9023 | 0.9005 | 0.200 | 0.8780 | 0.8890 | 1.25 |
| 159132 | 0.9291 | 0.9273 | 0.194 | 0.9010 | 0.9160 | 1.66 |
| 159137 | 0.9122 | 0.9119 | 0.033 | 0.8940 | 0.9030 | 1.01 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 158003 | 0.9457 | None | nan | 0.9170 | 0.9270 | 1.09 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

