# Panel tail certification

As of 2026-12-06T06:49:15. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-04 | 2026-12-04 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-04 | 2026-12-04 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-04 | 2026-12-04 | yes | 5221/5221 | 4264 (81.67%) |
| ah_panel | 2026-12-04 | 2026-12-04 | yes | 188/188 | 180 (95.74%) |

## 3 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-06T01:24:19` (10/10 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-12-06T01:25:13` (188/188 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (957 of 5221): 002717.csv, 603071.csv, 603086.csv, 603089.csv, 603103.csv, 603116.csv, 603127.csv, 603129.csv, 603131.csv, 603139.csv, 603165.csv, 603170.csv, 603185.csv, 603188.csv, 603193.csv, 603199.csv, 603201.csv, 603213.csv, 603268.csv, 603277.csv, 603281.csv, 603290.csv, 603299.csv, 603300.csv, 603311.csv …
- **ah_panel** (8 of 188): 00668.csv, 01812.csv, 02208.csv, 02249.csv, 02493.csv, 03661.csv, 03986.csv, 06809.csv
