# Which day is this NAV from?

board session: 2026-12-04 · rows with a price: 1191 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_78 -- board 744/852 on today's path, dated sina 690/852 on it and 78/852 on yesterday's close even though it prints today; 10 board rows sit beyond the day's move (4 with the price at the band and both sources agreeing, 6 with the sources disagreeing)
- R2212_GAP_SET: MIXED -- board same/prev=14/4, sina same/prev=19/9 over 29 movers
- TICKET: EVERY_LEG_DATED -- 1/5 dated; 1 on today's path; 4 undecidable (price barely moved: 512040, 159655, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-04.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86262.9 | SAME_SESSION | SAME_SESSION | 2026-12-04 | 1.040 | 0.887 | -1.17 | DATED |
| 512040 | equity | 86240.7 | UNDECIDABLE | UNDECIDABLE | 2026-12-04 | n/a | n/a | -0.42 | UNDECIDABLE |
| 159655 | crossborder | 86150.4 | NO_DATA (board has no row) | OVERSHOOT | 2026-12-04 | n/a | 5.171 | -1.59 | UNDECIDABLE |
| 513690 | crossborder | 86222.4 | UNDECIDABLE | UNDECIDABLE | 2026-12-04 | n/a | n/a | -0.45 | UNDECIDABLE |
| 159519 | crossborder | 86197.8 | UNDECIDABLE | UNDECIDABLE | 2026-12-04 | n/a | n/a | -0.77 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 1191 | 852 | 744 | 25 | 0 | 4 | 6 | 690 | 78 | 119 |
| r2212 gap set | 34 | 29 | 14 | 4 | 0 | 0 | 0 | 19 | 9 | 0 |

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

board 51 and sina 25 of 852 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158906 | 0.9902 | None | 0.643 | n/a | BETWEEN | NO_DATA | -2.29 |
| 158907 | 1.0211 | None | 0.677 | n/a | SAME_SESSION | NO_DATA | -2.12 |
| 159047 | 0.8417 | None | 0.623 | n/a | BETWEEN | NO_DATA | -4.50 |
| 159131 | 0.6993 | 0.6962 | 0.679 | 0.786 | SAME_SESSION | SAME_SESSION | -4.03 |
| 159137 | 0.8965 | 0.8994 | 0.542 | 0.300 | BETWEEN | PREV_SESSION | -1.33 |
| 159179 | 0.6403 | 0.6382 | 0.571 | 0.694 | BETWEEN | SAME_SESSION | -2.62 |
| 159185 | 0.7948 | 0.7915 | 0.612 | 0.712 | BETWEEN | SAME_SESSION | -4.05 |
| 159186 | 0.5267 | 0.5217 | 0.638 | 1.023 | BETWEEN | SAME_SESSION | -2.43 |
| 159198 | 0.8914 | 0.8876 | 0.611 | 0.714 | BETWEEN | SAME_SESSION | -4.05 |
| 159210 | 0.5886 | 0.5855 | 0.633 | 0.806 | BETWEEN | SAME_SESSION | -3.00 |
| 159237 | 0.613 | 0.6097 | 0.524 | 0.681 | BETWEEN | SAME_SESSION | -3.37 |
| 159251 | 0.6055 | 0.6024 | 0.500 | 0.682 | BETWEEN | SAME_SESSION | -2.77 |
| 159269 | 0.643 | 0.6593 | 0.650 | -0.165 | BETWEEN | PREV_SESSION | -3.05 |
| 159271 | 0.8433 | 0.8441 | 0.744 | 0.656 | SAME_SESSION | SAME_SESSION | -1.06 |
| 159312 | 1.0502 | 1.0509 | 0.414 | 0.364 | BETWEEN | BETWEEN | -1.33 |
| 159318 | 1.1627 | 1.1636 | 0.394 | 0.338 | BETWEEN | PREV_SESSION | -1.37 |
| 159365 | 0.8813 | 0.8892 | 0.336 | -0.382 | PREV_SESSION | PREV_SESSION | -1.24 |
| 159543 | 1.2405 | 1.2497 | 1.337 | 1.137 | SAME_SESSION | SAME_SESSION | -3.53 |
| 159550 | 0.6699 | 0.6689 | 0.631 | 0.694 | BETWEEN | SAME_SESSION | -2.35 |
| 159553 | 1.5264 | 1.5433 | 1.593 | 1.312 | OVERSHOOT | SAME_SESSION | -3.70 |
| 159568 | 0.8772 | 0.8747 | 0.632 | 0.732 | BETWEEN | SAME_SESSION | -2.80 |
| 159570 | 1.3717 | 1.3803 | 0.307 | -0.307 | PREV_SESSION | PREV_SESSION | -1.02 |
| 159571 | 1.1672 | 1.167 | 1.373 | 1.378 | OVERSHOOT | OVERSHOOT | -3.04 |
| 159602 | 0.9224 | 0.9187 | 1.055 | 1.391 | SAME_SESSION | OVERSHOOT | -1.18 |
| 159636 | 0.4099 | 0.408 | 0.410 | 0.600 | BETWEEN | BETWEEN | -2.42 |
| ... | | | | | | | 41 more |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159012 | 0.6249 | 0.6479 | 2026-12-04 | 0.6450 | 0.6250 | -3.10 | -0.145 |
| 159040 | 0.844 | 0.8614 | 2026-12-04 | 0.8540 | 0.8330 | -2.46 | -0.352 |
| 159127 | 0.9065 | 0.9086 | 2026-12-04 | 0.9110 | 0.9010 | -1.10 | 0.240 |
| 159130 | 0.8886 | 0.8919 | 2026-12-04 | 0.8890 | 0.8790 | -1.12 | -0.290 |
| 159132 | 0.9149 | 0.9184 | 2026-12-04 | 0.9160 | 0.9050 | -1.20 | -0.218 |
| 159137 | 0.8965 | 0.8994 | 2026-12-04 | 0.9030 | 0.8910 | -1.33 | 0.300 |
| 159167 | 0.8853 | 0.8882 | 2026-12-04 | 0.8810 | 0.8710 | -1.14 | -0.720 |
| 159169 | 0.9402 | 0.9437 | 2026-12-04 | 0.9410 | 0.9300 | -1.17 | -0.245 |
| 159269 | 0.643 | 0.6593 | 2026-12-04 | 0.6560 | 0.6360 | -3.05 | -0.165 |
| 159318 | 1.1627 | 1.1636 | 2026-12-04 | 1.1690 | 1.1530 | -1.37 | 0.338 |
| 159322 | 1.242 | 1.2866 | 2026-12-04 | 1.2830 | 1.2410 | -3.27 | -0.086 |
| 159327 | 0.9216 | 0.94 | 2026-12-04 | 0.9400 | 0.9230 | -1.81 | -0.000 |
| 159331 | 1.2085 | 1.2112 | 2026-12-04 | 1.2150 | 1.2010 | -1.15 | 0.271 |
| 159365 | 0.8813 | 0.8892 | 2026-12-04 | 0.8850 | 0.8740 | -1.24 | -0.382 |
| 159367 | 1.1135 | 1.1708 | 2026-12-04 | 1.1710 | 1.1160 | -4.70 | 0.004 |
| 159370 | 1.1731 | 1.2336 | 2026-12-04 | 1.2330 | 1.1780 | -4.46 | -0.011 |
| 159500 | 0.9724 | 0.9996 | 2026-12-04 | 0.9980 | 0.9710 | -2.71 | -0.059 |
| 159507 | 0.616 | 0.6491 | 2026-12-04 | 0.6480 | 0.6140 | -5.25 | -0.032 |
| 159542 | 1.1292 | 1.1544 | 2026-12-04 | 1.1540 | 1.1260 | -2.43 | -0.014 |
| 159562 | 1.6767 | 1.737 | 2026-12-04 | 1.7340 | 1.6750 | -3.40 | -0.051 |
| 159567 | 0.6628 | 0.6685 | 2026-12-04 | 0.6660 | 0.6590 | -1.05 | -0.357 |
| 159570 | 1.3717 | 1.3803 | 2026-12-04 | 1.3760 | 1.3620 | -1.02 | -0.307 |
| 159582 | 0.6348 | 0.6439 | 2026-12-04 | 0.6430 | 0.6360 | -1.09 | -0.129 |
| 159608 | 0.7652 | 0.8036 | 2026-12-04 | 0.8010 | 0.7650 | -4.49 | -0.072 |
| 159642 | 0.7617 | 0.7815 | 2026-12-04 | 0.7800 | 0.7610 | -2.44 | -0.079 |
| ... | | | | | | 53 more |

## Board numbers beyond the day's move, with both sources agreeing

4 of 10 rows: 0 at the price band, 4 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159571 | 1.1672 | 1.167 | 0.017 | 1.2180 | 1.1810 | -3.04 |
| 159985 | 2.1166 | 2.1332 | 0.778 | 2.2580 | 2.2030 | -2.44 |
| 513310 | 3.504 | 3.497 | 0.200 | 3.8760 | 3.7220 | -3.97 |
| 562380 | 1.0577 | 1.0575 | 0.019 | 1.0830 | 1.0650 | -1.66 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 158088 | 0.9784 | None | nan | 1.0330 | 0.9950 | -3.68 |
| 159553 | 1.5264 | 1.5433 | 1.095 | 1.6220 | 1.5620 | -3.70 |
| 159866 | 1.4652 | 1.5013 | 2.405 | 1.5420 | 1.4980 | -2.85 |
| 513520 | 1.9538 | 1.9949 | 2.060 | 2.0680 | 2.0030 | -3.14 |
| 513880 | 1.8259 | 1.8657 | 2.133 | 1.9350 | 1.8750 | -3.10 |
| 589580 | 1.2383 | 1.2778 | 3.091 | 1.2680 | 1.2500 | -1.42 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

