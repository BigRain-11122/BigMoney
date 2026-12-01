# Which day is this NAV from?

board session: 2026-12-01 · rows with a price: 1675 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_66 -- board 745/854 on today's path, dated sina 656/854 on it and 66/854 on yesterday's close even though it prints today; 20 board rows sit beyond the day's move (11 with the price at the band and both sources agreeing, 9 with the sources disagreeing)
- R2212_GAP_SET: MIXED -- board same/prev=18/2, sina same/prev=17/10 over 38 movers; 3 board rows sit beyond the day's move (3 with the price at the band and both sources agreeing, 0 with the sources disagreeing)
- TICKET: EVERY_LEG_DATED -- 0/5 dated; 5 undecidable (price barely moved: 510760, 512040, 159655, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-01.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86241.6 | UNDECIDABLE | UNDECIDABLE | 2026-12-01 | n/a | n/a | -0.78 | UNDECIDABLE |
| 512040 | equity | 86253.9 | UNDECIDABLE | UNDECIDABLE | 2026-12-01 | n/a | n/a | 0.08 | UNDECIDABLE |
| 159655 | crossborder | 86310.0 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-02 | n/a | n/a | -0.57 | UNDECIDABLE |
| 513690 | crossborder | 86232.4 | UNDECIDABLE | UNDECIDABLE | 2026-12-01 | n/a | n/a | 0.72 | UNDECIDABLE |
| 159519 | crossborder | 86273.0 | UNDECIDABLE | UNDECIDABLE | 2026-12-01 | n/a | n/a | -0.18 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.

**The `source date` column is not a session.** 1 row(s) print a date LATER than
the board session (2026-12-01) -- e.g. a Saturday -- on a number the feed did not
recompute: 159655.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 1675 | 854 | 745 | 16 | 0 | 11 | 9 | 656 | 66 | 173 |
| r2212 gap set | 53 | 38 | 18 | 2 | 0 | 3 | 0 | 17 | 10 | 0 |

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

board 40 and sina 43 of 854 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 158005 | 0.8742 | None | 0.680 | n/a | SAME_SESSION | NO_DATA | -1.14 |
| 158042 | 0.8155 | None | 0.646 | n/a | BETWEEN | NO_DATA | -2.89 |
| 159028 | 0.5779 | 0.5788 | 0.387 | 0.275 | BETWEEN | PREV_SESSION | -1.38 |
| 159089 | 0.8711 | None | 0.617 | n/a | BETWEEN | NO_DATA | -3.26 |
| 159120 | 0.5637 | 0.5607 | 0.620 | 0.820 | BETWEEN | SAME_SESSION | -2.62 |
| 159121 | 0.559 | 0.5675 | 0.625 | -0.438 | BETWEEN | PREV_SESSION | -1.42 |
| 159125 | 0.5828 | 0.5808 | 0.514 | 0.657 | BETWEEN | SAME_SESSION | -2.37 |
| 159128 | 0.5884 | 0.5863 | 0.383 | 0.558 | BETWEEN | BETWEEN | -2.02 |
| 159131 | 0.7288 | 0.7256 | 0.633 | 0.767 | BETWEEN | SAME_SESSION | -3.23 |
| 159152 | 0.5896 | 0.588 | 0.553 | 0.647 | BETWEEN | BETWEEN | -2.84 |
| 159170 | 0.6698 | 0.6703 | 0.610 | 0.585 | BETWEEN | BETWEEN | -2.93 |
| 159186 | 0.562 | 0.5629 | 0.500 | 0.388 | BETWEEN | BETWEEN | -1.41 |
| 159196 | 0.9261 | 0.9222 | 0.630 | 0.760 | BETWEEN | SAME_SESSION | -3.17 |
| 159220 | 0.5798 | 0.5784 | 1.533 | 1.378 | OVERSHOOT | OVERSHOOT | 1.59 |
| 159239 | 0.586 | 0.5869 | 0.444 | 0.344 | BETWEEN | PREV_SESSION | -1.53 |
| 159251 | 0.6254 | 0.6232 | 0.467 | 0.650 | BETWEEN | BETWEEN | -1.90 |
| 159262 | 0.6388 | 0.637 | 0.511 | 0.611 | BETWEEN | BETWEEN | -2.78 |
| 159269 | 0.668 | 0.6654 | 0.500 | 0.686 | BETWEEN | SAME_SESSION | -2.07 |
| 159280 | 0.5506 | 0.55 | 0.588 | 0.625 | BETWEEN | BETWEEN | -2.86 |
| 159292 | 0.91 | 0.905 | 1.000 | 1.385 | SAME_SESSION | OVERSHOOT | -1.41 |
| 159550 | 0.6806 | 0.6789 | 0.671 | 0.771 | SAME_SESSION | SAME_SESSION | -2.46 |
| 159568 | 0.91 | 0.9068 | 0.522 | 0.661 | BETWEEN | SAME_SESSION | -2.49 |
| 159601 | 0.9705 | 0.9735 | 0.955 | 0.682 | SAME_SESSION | SAME_SESSION | -1.12 |
| 159636 | 0.4233 | 0.4213 | 0.337 | 0.587 | PREV_SESSION | BETWEEN | -1.88 |
| 159688 | 0.5851 | 0.5845 | 0.636 | 0.679 | BETWEEN | SAME_SESSION | -2.36 |
| ... | | | | | | | 47 more |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159012 | 0.6516 | 0.675 | 2026-12-01 | 0.6750 | 0.6530 | -3.26 | -0.000 |
| 159028 | 0.5779 | 0.5788 | 2026-12-01 | 0.5810 | 0.5730 | -1.38 | 0.275 |
| 159032 | 0.6689 | 0.6563 | 2026-12-01 | 0.6540 | 0.6740 | 3.06 | 0.115 |
| 159121 | 0.559 | 0.5675 | 2026-12-01 | 0.5640 | 0.5560 | -1.42 | -0.438 |
| 159123 | 0.713 | 0.7268 | 2026-12-01 | 0.7270 | 0.7120 | -2.06 | 0.013 |
| 159137 | 0.8999 | 0.8976 | 2026-12-01 | 0.8980 | 0.8880 | -1.11 | 0.040 |
| 159147 | 0.6453 | 0.6515 | 2026-12-01 | 0.6530 | 0.6440 | -1.38 | 0.167 |
| 159167 | 0.8887 | 0.8865 | 2026-12-01 | 0.8800 | 0.8690 | -1.25 | -0.591 |
| 159210 | 0.6309 | 0.6307 | 2026-12-01 | 0.6330 | 0.6250 | -1.26 | 0.287 |
| 159237 | 0.657 | 0.6567 | 2026-12-01 | 0.6580 | 0.6510 | -1.06 | 0.186 |
| 159239 | 0.586 | 0.5869 | 2026-12-01 | 0.5900 | 0.5810 | -1.53 | 0.344 |
| 159369 | 0.9538 | 0.9837 | 2026-12-01 | 0.9810 | 0.9540 | -2.75 | -0.100 |
| 159370 | 1.2405 | 1.2793 | 2026-12-01 | 1.2780 | 1.2420 | -2.82 | -0.036 |
| 159500 | 0.9844 | 0.9959 | 2026-12-01 | 0.9950 | 0.9840 | -1.11 | -0.082 |
| 159546 | 0.6259 | 0.6441 | 2026-12-01 | 0.6420 | 0.6250 | -2.65 | -0.124 |
| 159572 | 1.2031 | 1.2283 | 2026-12-01 | 1.2260 | 1.2000 | -2.12 | -0.088 |
| 159628 | 1.1265 | 1.1408 | 2026-12-01 | 1.1480 | 1.1220 | -2.26 | 0.277 |
| 159675 | 1.0313 | 1.0612 | 2026-12-01 | 1.0570 | 1.0300 | -2.55 | -0.156 |
| 159679 | 1.0865 | 1.0958 | 2026-12-01 | 1.0960 | 1.0850 | -1.00 | 0.018 |
| 159680 | 1.3796 | 1.3924 | 2026-12-01 | 1.3940 | 1.3800 | -1.00 | 0.114 |
| 159782 | 0.7928 | 0.8216 | 2026-12-01 | 0.8180 | 0.7930 | -3.06 | -0.144 |
| 159836 | 0.9438 | 0.9698 | 2026-12-01 | 0.9700 | 0.9440 | -2.68 | 0.008 |
| 159863 | 0.4472 | 0.4558 | 2026-12-01 | 0.4550 | 0.4460 | -1.98 | -0.089 |
| 159915 | 2.486 | 2.5597 | 2026-12-01 | 2.5570 | 2.4860 | -2.78 | -0.038 |
| 159949 | 1.1098 | 1.1446 | 2026-12-01 | 1.1440 | 1.1110 | -2.88 | -0.018 |
| ... | | | | | | 41 more |

## Board numbers beyond the day's move, with both sources agreeing

11 of 20 rows: 0 at the price band, 11 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159035 | 0.7505 | 0.7505 | 0.000 | 0.7700 | 0.7570 | -1.69 |
| 159117 | 1.014 | 1.0115 | 0.247 | 0.9920 | 1.0020 | 1.01 |
| 159118 | 0.9669 | 0.9636 | 0.342 | 0.9450 | 0.9560 | 1.16 |
| 159143 | 0.9707 | 0.9687 | 0.206 | 0.9480 | 0.9600 | 1.27 |
| 159220 | 0.5798 | 0.5784 | 0.242 | 0.5660 | 0.5750 | 1.59 |
| 159302 | 1.27 | 1.2693 | 0.055 | 1.2500 | 1.2630 | 1.04 |
| 513310 | 3.5633 | 3.551 | 0.346 | 3.8720 | 3.7400 | -3.41 |
| 517900 | 1.6547 | 1.6556 | 0.054 | 1.6310 | 1.6480 | 1.04 |
| 520610 | 0.9465 | 0.9442 | 0.244 | 0.9230 | 0.9350 | 1.30 |
| 520810 | 0.9737 | 0.9731 | 0.062 | 0.9570 | 0.9690 | 1.25 |
| 589580 | 1.2573 | 1.2592 | 0.151 | 1.2920 | 1.2670 | -1.94 |

## Board numbers beyond the day's move, sources disagreeing

These are the rows where no date can be assigned from price: the two sources
differ by more than 1.0% of each other.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159217 | 1.0948 | 1.1251 | 2.693 | 1.0630 | 1.0770 | 1.32 |
| 159286 | 0.6988 | 0.7131 | 2.005 | 0.6800 | 0.6900 | 1.47 |
| 159297 | 0.6831 | 0.7021 | 2.706 | 0.6630 | 0.6730 | 1.51 |
| 159316 | 1.0563 | 1.0815 | 2.330 | 1.0290 | 1.0410 | 1.17 |
| 159567 | 0.6527 | 0.6707 | 2.684 | 0.6340 | 0.6460 | 1.89 |
| 159570 | 1.3508 | 1.3952 | 3.182 | 1.3130 | 1.3320 | 1.45 |
| 520500 | 1.2677 | 1.3041 | 2.791 | 1.2280 | 1.2500 | 1.79 |
| 520690 | 0.6745 | 0.6952 | 2.978 | 0.6570 | 0.6650 | 1.22 |
| 520880 | 0.416 | 0.4238 | 1.840 | 0.4040 | 0.4100 | 1.49 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

