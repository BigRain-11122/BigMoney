# Which day is this NAV from?

board session: 2026-12-18 · rows with a price: 1682 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_22 -- board 456/488 on today's path, dated sina 387/488 on it and 22/488 on yesterday's close even though it prints today; 3 board rows sit beyond the day's move (2 with the price at the band and both sources agreeing, 1 with the sources disagreeing)
- R2212_GAP_SET: MIXED -- board same/prev=9/3, sina same/prev=6/4 over 14 movers
- TICKET: EVERY_LEG_DATED -- 2/5 dated; 2 on today's path; 3 undecidable (price barely moved: 512040, 510100, 159758)

## The legs on the ticket (TICKET-2026-12-18.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 512040 | equity | 80326.4 | UNDECIDABLE | UNDECIDABLE | 2026-12-18 | n/a | n/a | 0.41 | UNDECIDABLE |
| 159209 | equity | 80368.2 | SAME_SESSION | SAME_SESSION | 2026-12-18 | 0.967 | 0.775 | 1.11 | DATED |
| 510100 | equity | 80332.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-18 | n/a | n/a | 0.60 | UNDECIDABLE |
| 159207 | equity | 80362.4 | SAME_SESSION | SAME_SESSION | 2026-12-18 | 0.843 | 0.836 | 1.14 | DATED |
| 159758 | equity | 80360.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-18 | n/a | n/a | 0.00 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 1682 | 488 | 456 | 8 | 0 | 2 | 1 | 387 | 22 | 166 |
| r2212 gap set | 53 | 14 | 9 | 3 | 0 | 0 | 0 | 6 | 4 | 0 |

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

board 29 and sina 30 of 488 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158091 | 0.9988 | None | 0.680 | n/a | SAME_SESSION | NO_DATA | -1.49 |
| 159022 | 0.7737 | 0.7736 | 0.662 | 0.675 | SAME_SESSION | SAME_SESSION | -1.03 |
| 159086 | 0.9487 | 0.9487 | 0.630 | 0.630 | BETWEEN | BETWEEN | -1.05 |
| 159125 | 0.5706 | 0.5691 | 0.343 | 0.557 | PREV_SESSION | BETWEEN | -1.22 |
| 159170 | 0.6595 | 0.6556 | 0.188 | 0.675 | PREV_SESSION | SAME_SESSION | -1.21 |
| 159183 | 0.6487 | 0.6487 | 1.329 | 1.329 | SAME_SESSION | SAME_SESSION | -1.06 |
| 159191 | 0.732 | 0.7302 | 0.125 | 0.350 | PREV_SESSION | BETWEEN | -1.09 |
| 159280 | 0.5431 | 0.5397 | 0.317 | 0.883 | PREV_SESSION | SAME_SESSION | -1.10 |
| 159287 | 0.8291 | 0.8296 | 1.325 | 1.283 | SAME_SESSION | SAME_SESSION | -1.42 |
| 159316 | 1.0753 | 1.0693 | 1.192 | 0.692 | SAME_SESSION | SAME_SESSION | 1.13 |
| 159521 | 1.0923 | 1.0962 | 0.856 | 0.613 | SAME_SESSION | BETWEEN | -1.45 |
| 159553 | 1.5524 | 1.5585 | 0.891 | 0.614 | SAME_SESSION | BETWEEN | -1.40 |
| 159568 | 0.8879 | 0.8819 | 0.675 | 1.175 | SAME_SESSION | SAME_SESSION | -1.34 |
| 159670 | 0.9687 | 0.9662 | 0.882 | 0.655 | SAME_SESSION | SAME_SESSION | 1.15 |
| 159718 | 0.8686 | 0.8616 | 1.400 | 0.622 | OVERSHOOT | BETWEEN | 1.05 |
| 159742 | 0.4492 | 0.4461 | 0.360 | 0.980 | BETWEEN | SAME_SESSION | -1.11 |
| 159792 | 0.4515 | 0.4503 | 0.417 | 0.617 | BETWEEN | BETWEEN | -1.32 |
| 159793 | 0.6519 | 0.6493 | 0.645 | 0.882 | BETWEEN | SAME_SESSION | -1.67 |
| 159896 | 1.0455 | 1.0454 | 0.700 | 0.707 | SAME_SESSION | SAME_SESSION | -1.42 |
| 159907 | 0.8868 | 0.8876 | 0.689 | 0.600 | SAME_SESSION | BETWEEN | -1.01 |
| 513120 | 1.2505 | 1.239 | 1.269 | 0.385 | SAME_SESSION | BETWEEN | 1.05 |
| 513200 | 1.0369 | 1.0283 | 1.173 | 0.391 | SAME_SESSION | BETWEEN | 1.07 |
| 513720 | 0.5119 | 0.5085 | 0.683 | 1.250 | SAME_SESSION | SAME_SESSION | -1.16 |
| 513770 | 0.2769 | 0.2749 | 0.367 | 1.033 | BETWEEN | SAME_SESSION | -1.08 |
| 513860 | 0.4653 | 0.4642 | 0.340 | 0.560 | PREV_SESSION | BETWEEN | -1.07 |
| ... | | | | | | | 23 more |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159123 | 0.6871 | 0.6955 | 2026-12-18 | 0.6950 | 0.6850 | -1.44 | -0.050 |
| 159147 | 0.6147 | 0.6252 | 2026-12-18 | 0.6260 | 0.6150 | -1.76 | 0.073 |
| 159369 | 0.8911 | 0.9033 | 2026-12-18 | 0.9020 | 0.8900 | -1.33 | -0.108 |
| 159370 | 1.1597 | 1.1755 | 2026-12-18 | 1.1760 | 1.1600 | -1.36 | 0.031 |
| 159609 | 0.3731 | 0.3777 | 2026-12-18 | 0.3770 | 0.3720 | -1.33 | -0.140 |
| 159677 | 1.1991 | 1.2178 | 2026-12-18 | 1.2170 | 1.1990 | -1.48 | -0.044 |
| 159679 | 1.0757 | 1.089 | 2026-12-18 | 1.0880 | 1.0730 | -1.38 | -0.067 |
| 159682 | 1.0133 | 1.027 | 2026-12-18 | 1.0270 | 1.0120 | -1.46 | -0.000 |
| 159743 | 1.1146 | 1.1146 | 2026-12-18 | 1.1290 | 1.1410 | 1.06 | -1.200 |
| 159819 | 1.3842 | 1.4023 | 2026-12-18 | 1.4010 | 1.3800 | -1.50 | -0.062 |
| 159863 | 0.4308 | 0.436 | 2026-12-18 | 0.4360 | 0.4310 | -1.15 | -0.000 |
| 159949 | 1.0369 | 1.0511 | 2026-12-18 | 1.0500 | 1.0370 | -1.24 | -0.085 |
| 159985 | 2.0879 | 2.042 | 2026-12-18 | 2.1480 | 2.1780 | 1.40 | -3.533 |
| 516180 | 0.5301 | 0.5364 | 2026-12-18 | 0.5370 | 0.5290 | -1.49 | 0.075 |
| 516880 | 0.5476 | 0.5542 | 2026-12-18 | 0.5540 | 0.5470 | -1.26 | -0.029 |
| 520700 | 1.5561 | 1.5418 | 2026-12-18 | 1.5360 | 1.5540 | 1.17 | 0.322 |
| 560300 | 1.9779 | 2.0017 | 2026-12-18 | 1.9960 | 1.9740 | -1.10 | -0.259 |
| 563210 | 1.4615 | 1.478 | 2026-12-18 | 1.4860 | 1.4630 | -1.55 | 0.348 |
| 588780 | 0.7239 | 0.7308 | 2026-12-18 | 0.7320 | 0.7220 | -1.37 | 0.120 |
| 589260 | 0.912 | 0.9209 | 2026-12-18 | 0.9210 | 0.9090 | -1.30 | 0.008 |
| 589400 | 0.5574 | 0.5628 | 2026-12-18 | 0.5640 | 0.5560 | -1.42 | 0.150 |
| 589420 | 0.5579 | 0.5634 | 2026-12-18 | 0.5650 | 0.5570 | -1.42 | 0.200 |

## Board numbers beyond the day's move, with both sources agreeing

2 of 3 rows: 0 at the price band, 2 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159718 | 0.8686 | 0.8616 | 0.812 | 0.8560 | 0.8650 | 1.05 |
| 561950 | 1.1395 | 1.1424 | 0.254 | 1.1560 | 1.1440 | -1.04 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 158025 | 0.6661 | None | nan | 0.6760 | 0.6690 | -1.04 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

