# Panel tail certification

As of 2026-12-01T22:35:32. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-11-30 | 2026-11-30 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-11-30 | 2026-11-30 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-01 | 2026-12-01 | yes | 5221/5221 | 362 (6.93%) |
| ah_panel | 2026-11-25 | 2026-11-25 | yes | 188/188 | 185 (98.40%) |

## 4 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-01T00:41:07` (10/10 files unchanged)
- **repo**: carried from `2026-12-01T00:41:07` (11/11 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **ah_panel**: carried from `2026-11-26T10:25:02` (188/188 files unchanged)

## The newest bar is held by a handful of symbols

A tail that only a few files reach is not a statement about the panel; it is one symbol's last bar quoted as the panel's.

- **astock_daily**: `2026-12-01` is held by 362 of 5221 symbols (6.93%); 4859 sit behind it.

## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (4859 of 5221): 000926.csv, 000927.csv, 000928.csv, 000929.csv, 000930.csv, 000931.csv, 000932.csv, 000933.csv, 000935.csv, 000936.csv, 000937.csv, 000938.csv, 000948.csv, 000949.csv, 000950.csv, 000951.csv, 000952.csv, 000953.csv, 000955.csv, 000957.csv, 000958.csv, 000959.csv, 000960.csv, 000962.csv, 000963.csv …
- **ah_panel** (3 of 188): 01812.csv, 02249.csv, 02493.csv
