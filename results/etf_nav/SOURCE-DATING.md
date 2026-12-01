# Which day is this NAV from?

board session: 2026-11-30 · rows with a price: 205 · minimum move that can date a row: 1.0%

## Verdict

- ALL: MIXED -- board same/prev=120/0, sina same/prev=67/5 over 141 movers; 20 board rows sit beyond the day's move (10 with the price at the band and both sources agreeing, 10 with the sources disagreeing)
- R2212_GAP_SET: BOTH_CURRENT_BUT_SINA_LAGS_ON_1 -- board 14/25 on today's path, dated sina 14/25 on it and 1/25 on yesterday's close even though it prints today; 11 board rows sit beyond the day's move (10 with the price at the band and both sources agreeing, 1 with the sources disagreeing)
- TICKET: EVERY_LEG_DATED -- 2/5 dated; 2 on today's path; 3 undecidable (price barely moved: 512040, 159655, 513690)

## The legs on the ticket (TICKET-2026-11-30.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86278.6 | SAME_SESSION | SAME_SESSION | 2026-11-30 | 0.900 | 0.804 | 1.83 | DATED |
| 512040 | equity | 86300.8 | UNDECIDABLE | UNDECIDABLE | 2026-11-30 | n/a | n/a | 0.51 | UNDECIDABLE |
| 159655 | crossborder | 86226.3 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-01 | n/a | n/a | 0.16 | UNDECIDABLE |
| 513690 | crossborder | 86280.2 | UNDECIDABLE | UNDECIDABLE | 2026-11-30 | n/a | n/a | 0.54 | UNDECIDABLE |
| 159519 | crossborder | 86254.0 | SAME_SESSION | OVERSHOOT | 2026-11-30 | 1.326 | 1.352 | 1.36 | DATED |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.

**The `source date` column is not a session.** 1 row(s) print a date LATER than
the board session (2026-11-30) -- e.g. a Saturday -- on a number the feed did not
recompute: 159655.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 205 | 141 | 120 | 0 | 0 | 10 | 10 | 67 | 5 | 79 |
| r2212 gap set | 36 | 25 | 14 | 0 | 0 | 10 | 1 | 14 | 1 | 0 |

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

board 2 and sina 5 of 141 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158907 | 1.0601 | None | 1.368 | n/a | OVERSHOOT | NO_DATA | 2.14 |
| 159010 | 0.7045 | 0.7012 | 1.607 | 1.371 | OVERSHOOT | OVERSHOOT | 2.05 |
| 159032 | 0.6562 | 0.6564 | 1.275 | 1.300 | SAME_SESSION | SAME_SESSION | 1.24 |
| 159125 | 0.5938 | 0.5926 | 1.543 | 1.371 | OVERSHOOT | OVERSHOOT | 1.20 |
| 159131 | 0.7483 | 0.7493 | 1.253 | 1.312 | SAME_SESSION | SAME_SESSION | 2.34 |
| 159519 | 1.7155 | 1.7161 | 1.326 | 1.352 | SAME_SESSION | OVERSHOOT | 1.36 |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159022 | 0.8242 | 0.7826 | 2026-11-30 | 0.7940 | 0.8220 | 3.53 | -0.407 |
| 159030 | 0.7542 | 0.7393 | 2026-11-30 | 0.7380 | 0.7550 | 2.30 | 0.076 |
| 159122 | 0.6782 | 0.658 | 2026-11-30 | 0.6570 | 0.6780 | 3.20 | 0.048 |
| 159132 | 0.9011 | 0.8759 | 2026-11-30 | 0.8750 | 0.8870 | 1.37 | 0.075 |
| 159142 | 0.9845 | 0.9351 | 2026-11-30 | 0.9480 | 0.9820 | 3.59 | -0.379 |

## Board numbers beyond the day's move, with both sources agreeing

10 of 20 rows: 0 at the price band, 10 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159010 | 0.7045 | 0.7012 | 0.471 | 0.6820 | 0.6960 | 2.05 |
| 159015 | 0.6983 | 0.6948 | 0.504 | 0.6830 | 0.6910 | 1.17 |
| 159091 | 1.0848 | 1.0808 | 0.370 | 1.0600 | 1.0720 | 1.13 |
| 159102 | 0.7688 | 0.7707 | 0.247 | 0.7500 | 0.7610 | 1.47 |
| 159105 | 0.8717 | 0.8739 | 0.252 | 0.8470 | 0.8620 | 1.77 |
| 159120 | 0.5786 | 0.5761 | 0.434 | 0.5660 | 0.5730 | 1.24 |
| 159125 | 0.5938 | 0.5926 | 0.202 | 0.5830 | 0.5900 | 1.20 |
| 159130 | 0.8753 | 0.8775 | 0.251 | 0.8470 | 0.8630 | 1.89 |
| 159135 | 0.6119 | 0.609 | 0.476 | 0.5960 | 0.6050 | 1.51 |
| 159152 | 0.6049 | 0.6033 | 0.265 | 0.5920 | 0.5990 | 1.18 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 158000 | 1.0239 | None | nan | 0.9980 | 1.0150 | 1.70 |
| 158003 | 0.9388 | None | nan | 0.9140 | 0.9250 | 1.20 |
| 158042 | 0.8352 | None | nan | 0.8210 | 0.8310 | 1.22 |
| 158906 | 1.0386 | None | nan | 1.0060 | 1.0270 | 2.09 |
| 158907 | 1.0601 | None | nan | 1.0300 | 1.0520 | 2.14 |
| 158908 | 1.0223 | None | nan | 0.9990 | 1.0130 | 1.40 |
| 158909 | 1.0194 | None | nan | 0.9920 | 1.0090 | 1.71 |
| 159047 | 0.9011 | None | nan | 0.8780 | 0.8910 | 1.48 |
| 159089 | 0.8969 | None | nan | 0.8790 | 0.8890 | 1.14 |
| 159132 | 0.9011 | 0.8759 | 2.877 | 0.8750 | 0.8870 | 1.37 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

