# Which day is this NAV from?

board session: 2026-12-02 · rows with a price: 1264 · minimum move that can date a row: 1.0%

## Verdict

- ALL: BOTH_CURRENT_BUT_SINA_LAGS_ON_38 -- board 378/398 on today's path, dated sina 316/398 on it and 38/398 on yesterday's close even though it prints today; 12 board rows sit beyond the day's move (12 with the price at the band and both sources agreeing, 0 with the sources disagreeing)
- R2212_GAP_SET: MIXED -- board same/prev=5/1, sina same/prev=3/3 over 9 movers; 3 board rows sit beyond the day's move (3 with the price at the band and both sources agreeing, 0 with the sources disagreeing)
- TICKET: EVERY_LEG_DATED -- 0/5 dated; 5 undecidable (price barely moved: 510760, 512040, 159655, 513690, 159519)

## The legs on the ticket (TICKET-2026-12-02.json)

| leg | class | amount CNY | board | sina | source date | board t | sina t | move% | status |
|---|---|---|---|---|---|---|---|---|---|
| 510760 | equity | 86211.3 | UNDECIDABLE | UNDECIDABLE | 2026-12-02 | n/a | n/a | 0.71 | UNDECIDABLE |
| 512040 | equity | 86248.8 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-02 | n/a | n/a | -0.42 | UNDECIDABLE |
| 159655 | crossborder | 86271.0 | NO_DATA (board has no row) | UNDECIDABLE | 2026-12-02 | n/a | n/a | 0.63 | UNDECIDABLE |
| 513690 | crossborder | 86291.2 | UNDECIDABLE | UNDECIDABLE | 2026-12-02 | n/a | n/a | -0.45 | UNDECIDABLE |
| 159519 | crossborder | 86291.4 | UNDECIDABLE | UNDECIDABLE | 2026-12-02 | n/a | n/a | -0.18 | UNDECIDABLE |

A leg marked `UNDECIDABLE` is one whose price barely moved: its NAV cannot be
placed on either day from price alone, which is a refusal, not a clean bill.
A leg marked `NO_PRICE` has no quote row at all. Either one means the ticket's
denominator for that leg is unproven on this face.


## Counts by group (price-decidable rows only)

| group | rows | decidable | board SAME | board PREV | board beyond: capped | beyond: agreed | beyond: sources disagree | sina SAME | sina PREV | sina missing |
|---|---|---|---|---|---|---|---|---|---|---|
| all tickers | 1264 | 398 | 378 | 6 | 0 | 12 | 0 | 316 | 38 | 123 |
| r2212 gap set | 32 | 9 | 5 | 1 | 0 | 3 | 0 | 3 | 3 | 0 |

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

board 6 and sina 3 of 398 decidable rows sit this close to a line.

| code | board | sina | board t | sina t | board label | sina label | move% |
|---|---|---|---|---|---|---|---|
| 159537 | 0.7328 | 0.7244 | 0.991 | 0.626 | SAME_SESSION | BETWEEN | 3.24 |
| 159538 | 0.7453 | 0.7375 | 0.929 | 0.604 | SAME_SESSION | BETWEEN | 3.32 |
| 159539 | 1.4663 | 1.4519 | 0.982 | 0.603 | SAME_SESSION | BETWEEN | 2.66 |
| 159562 | 1.7055 | 1.7278 | 0.690 | -0.371 | SAME_SESSION | PREV_SESSION | -1.22 |
| 159729 | 0.5972 | 0.598 | 1.367 | 1.500 | OVERSHOOT | OVERSHOOT | 1.02 |
| 159793 | 0.6728 | 0.6734 | 1.380 | 1.440 | OVERSHOOT | OVERSHOOT | 1.52 |
| 517050 | 0.5741 | 0.5747 | 1.350 | 1.450 | OVERSHOOT | OVERSHOOT | 1.06 |
| 561380 | 0.6008 | 0.6022 | 0.686 | 0.886 | SAME_SESSION | SAME_SESSION | 1.17 |
| 561950 | 1.1782 | 1.1708 | 1.325 | 0.863 | SAME_SESSION | SAME_SESSION | 1.38 |

## Dated rows that sit on yesterday's close (the ones to re-date)

| code | board | sina | sina date | prev | last | move% | board t |
|---|---|---|---|---|---|---|---|
| 159143 | 0.967 | 0.9691 | 2026-12-02 | 0.9600 | 0.9500 | -1.04 | -0.910 |
| 159295 | 0.7233 | 0.7128 | 2026-12-02 | 0.7100 | 0.7240 | 1.97 | 0.200 |
| 159322 | 1.2632 | 1.2798 | 2026-12-02 | 1.2730 | 1.2600 | -1.02 | -0.523 |
| 159562 | 1.7055 | 1.7278 | 2026-12-02 | 1.7200 | 1.6990 | -1.22 | -0.371 |
| 159639 | 0.7939 | 0.8038 | 2026-12-02 | 0.8020 | 0.7930 | -1.12 | -0.200 |
| 159665 | 1.9844 | 1.9464 | 2026-12-02 | 1.9450 | 1.9830 | 1.95 | 0.037 |
| 159677 | 1.2295 | 1.2099 | 2026-12-02 | 1.2090 | 1.2250 | 1.32 | 0.056 |
| 159679 | 1.1049 | 1.0869 | 2026-12-02 | 1.0850 | 1.1040 | 1.75 | 0.100 |
| 159781 | 0.7944 | 0.7871 | 2026-12-02 | 0.7860 | 0.7950 | 1.15 | 0.122 |
| 159819 | 1.4442 | 1.4109 | 2026-12-02 | 1.4120 | 1.4440 | 2.27 | -0.034 |
| 159863 | 0.4508 | 0.4472 | 2026-12-02 | 0.4460 | 0.4510 | 1.12 | 0.240 |
| 159907 | 0.9022 | 0.8873 | 2026-12-02 | 0.8850 | 0.8990 | 1.58 | 0.164 |
| 159980 | 1.9001 | 1.866 | 2026-12-02 | 1.8870 | 1.9120 | 1.32 | -0.840 |
| 513090 | 1.531 | 1.5321 | 2026-12-02 | 1.5350 | 1.5150 | -1.30 | 0.145 |
| 513130 | 0.4386 | 0.4415 | 2026-12-02 | 0.4400 | 0.4350 | -1.14 | -0.300 |
| 513310 | 3.6212 | 3.6233 | 2026-12-02 | 3.7400 | 3.8350 | 2.54 | -1.228 |
| 513750 | 1.3827 | 1.3828 | 2026-12-02 | 1.3840 | 1.3650 | -1.37 | 0.063 |
| 516350 | 1.3653 | 1.3379 | 2026-12-02 | 1.3390 | 1.3660 | 2.02 | -0.041 |
| 520600 | 0.7462 | 0.7737 | 2026-12-02 | 0.7660 | 0.7390 | -3.52 | -0.285 |
| 520720 | 0.5473 | 0.5683 | 2026-12-02 | 0.5600 | 0.5420 | -3.21 | -0.461 |
| 520780 | 0.6008 | 0.624 | 2026-12-02 | 0.6180 | 0.5960 | -3.56 | -0.273 |
| 560010 | 2.6199 | 2.5841 | 2026-12-02 | 2.5820 | 2.6150 | 1.28 | 0.064 |
| 560110 | 0.9518 | 0.9386 | 2026-12-02 | 0.9380 | 0.9510 | 1.39 | 0.046 |
| 560220 | 1.2159 | 1.1961 | 2026-12-02 | 1.1960 | 1.2140 | 1.50 | 0.006 |
| 560590 | 1.22 | 1.2034 | 2026-12-02 | 1.1970 | 1.2190 | 1.84 | 0.291 |
| ... | | | | | | 13 more |

## Board numbers beyond the day's move, with both sources agreeing

12 of 12 rows: 0 at the price band, 12 beyond it without a band. Both
sources say the same number here, so the date question does not arise -- the
NAV simply moved further than the traded price could.

| code | board | sina | board/sina-1 % | prev | last | move% |
|---|---|---|---|---|---|---|
| 159130 | 0.8869 | 0.8864 | 0.056 | 0.8660 | 0.8780 | 1.39 |
| 159132 | 0.9132 | 0.9128 | 0.044 | 0.8920 | 0.9010 | 1.01 |
| 159169 | 0.9384 | 0.9379 | 0.053 | 0.9170 | 0.9280 | 1.20 |
| 159217 | 1.1016 | 1.1016 | 0.000 | 1.0770 | 1.0890 | 1.11 |
| 159297 | 0.6874 | 0.6873 | 0.015 | 0.6730 | 0.6800 | 1.04 |
| 159729 | 0.5972 | 0.598 | 0.134 | 0.5890 | 0.5950 | 1.02 |
| 159776 | 1.1398 | 1.1395 | 0.026 | 1.1140 | 1.1260 | 1.08 |
| 159793 | 0.6728 | 0.6734 | 0.089 | 0.6590 | 0.6690 | 1.52 |
| 517050 | 0.5741 | 0.5747 | 0.104 | 0.5660 | 0.5720 | 1.06 |
| 520500 | 1.275 | 1.2783 | 0.258 | 1.2500 | 1.2650 | 1.20 |
| 520690 | 0.6777 | 0.6815 | 0.558 | 0.6650 | 0.6720 | 1.05 |
| 526010 | 0.9663 | 0.9642 | 0.218 | 0.9400 | 0.9500 | 1.06 |

- A row absent from this table was not compared, not "agreed".
- The judgement rests on the instrument's own traded price, not on either source's label.

