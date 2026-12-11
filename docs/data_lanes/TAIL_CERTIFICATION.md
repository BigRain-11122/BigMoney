# Panel tail certification

As of 2026-12-11T06:12:47. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-10 | 2026-12-10 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-10 | 2026-12-10 | yes | 11/11 | 9 (81.82%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-10 | 2026-12-10 | yes | 5221/5221 | 15 (0.29%) |
| ah_panel | 2026-12-10 | 2026-12-10 | yes | 188/188 | 163 (86.70%) |

## 1 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)

## The newest bar is held by a handful of symbols

A tail that only a few files reach is not a statement about the panel; it is one symbol's last bar quoted as the panel's.

- **astock_daily**: `2026-12-10` is held by 15 of 5221 symbols (0.29%); 5206 sit behind it.

## Symbols whose last bar is behind the panel's newest bar

- **repo** (2 of 11): GC007.csv, R-007.csv
- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (5206 of 5221): 000012.csv, 000027.csv, 000028.csv, 000029.csv, 000030.csv, 000031.csv, 000032.csv, 000034.csv, 000035.csv, 000036.csv, 000037.csv, 000039.csv, 000042.csv, 000045.csv, 000048.csv, 000049.csv, 000050.csv, 000055.csv, 000056.csv, 000058.csv, 000059.csv, 000060.csv, 000061.csv, 000062.csv, 000063.csv …
- **ah_panel** (25 of 188): 00317.csv, 00668.csv, 00728.csv, 00763.csv, 00874.csv, 00916.csv, 01033.csv, 01088.csv, 01812.csv, 02249.csv, 02338.csv, 02465.csv, 02475.csv, 02493.csv, 02676.csv, 02715.csv, 03618.csv, 03661.csv, 03969.csv, 03986.csv, 06655.csv, 06680.csv, 06809.csv, 06881.csv, 09630.csv
