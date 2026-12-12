# Panel tail certification

As of 2026-12-12T15:10:29. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10659 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-11 | 2026-12-11 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-11 | 2026-12-11 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-11 | 2026-12-11 | yes | 5221/5221 | 5215 (99.89%) |
| ah_panel | 2026-12-11 | 2026-12-11 | yes | 189/189 | 181 (95.77%) |

## 4 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-12T02:53:12` (10/10 files unchanged)
- **repo**: carried from `2026-12-12T08:08:30` (11/11 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-12-12T08:08:57` (189/189 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (6 of 5221): 000972.csv, 002717.csv, 301611.csv, 603213.csv, 688121.csv, 688496.csv
- **ah_panel** (8 of 189): 00668.csv, 01812.csv, 02249.csv, 02475.csv, 02493.csv, 03661.csv, 03986.csv, 06809.csv
