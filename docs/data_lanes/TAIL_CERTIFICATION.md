# Panel tail certification

As of 2026-12-08T14:02:46. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-07 | 2026-12-07 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-07 | 2026-12-07 | yes | 11/11 | 10 (90.91%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-07 | 2026-12-07 | yes | 5221/5221 | 1905 (36.49%) |
| ah_panel | 2026-12-04 | 2026-12-04 | yes | 188/188 | 180 (95.74%) |

## 3 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-07T23:32:01` (10/10 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-12-06T01:25:13` (188/188 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **repo** (1 of 11): GC007.csv
- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (3316 of 5221): 000060.csv, 000078.csv, 000737.csv, 000890.csv, 000933.csv, 000970.csv, 001220.csv, 001230.csv, 001288.csv, 001313.csv, 001326.csv, 002375.csv, 002443.csv, 002553.csv, 002717.csv, 002722.csv, 002723.csv, 002726.csv, 002738.csv, 002748.csv, 002772.csv, 002803.csv, 002806.csv, 002807.csv, 002815.csv …
- **ah_panel** (8 of 188): 00668.csv, 01812.csv, 02208.csv, 02249.csv, 02493.csv, 03661.csv, 03986.csv, 06809.csv
