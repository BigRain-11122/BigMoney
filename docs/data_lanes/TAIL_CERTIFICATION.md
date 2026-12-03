# Panel tail certification

As of 2026-12-04T04:26:35. The board reads the big per-symbol panels through a 40-file sample; this reads every file and says whether the sample got the same answer — and how many symbols actually hold the newest bar.

Read on **bm-c**'s disk — another machine's board reads this as a foreign scan and will not quote these counts against its own copy.

Verdict: **certified** — 5 panel(s), 10658 file(s) scanned.

| lane | full tail | sample tail | agree | files read | symbols holding the newest bar |
|---|---|---|---|---|---|
| futures | 2026-12-03 | 2026-12-03 | yes | 10/10 | 10 (100.00%) |
| repo | 2026-12-02 | 2026-12-02 | yes | 11/11 | 11 (100.00%) |
| moneyflow | 2026-11-20 | 2026-11-20 | yes | 5227/5228 | 5226 (99.98%) |
| astock_daily | 2026-12-02 | 2026-12-02 | yes | 5221/5221 | 5214 (99.87%) |
| ah_panel | 2026-12-03 | 2026-12-03 | yes | 188/188 | 132 (70.21%) |

## 4 row(s) carried forward

A lane whose panel bytes are unchanged since it was last scanned is not re-read; its numbers stand as of that scan (the `as_of` above is the newest full read, not this run).

- **futures**: carried from `2026-12-04T02:22:32` (10/10 files unchanged)
- **repo**: carried from `2026-12-03T00:39:43` (11/11 files unchanged)
- **moneyflow**: carried from `2026-11-21T02:32:03` (5227/5228 files unchanged)
- **astock_daily**: carried from `2026-12-03T10:18:16` (5221/5221 files unchanged)


## Symbols whose last bar is behind the panel's newest bar

- **moneyflow** (1 of 5228): 002731.csv
- **astock_daily** (7 of 5221): 000698.csv, 002717.csv, 600180.csv, 603030.csv, 688059.csv, 688121.csv, 688496.csv
- **ah_panel** (56 of 188): 00177.csv, 00300.csv, 00386.csv, 00470.csv, 00501.csv, 00525.csv, 00548.csv, 00668.csv, 00811.csv, 00857.csv, 00883.csv, 00902.csv, 00916.csv, 00921.csv, 00991.csv, 00995.csv, 01033.csv, 01071.csv, 01138.csv, 01171.csv, 01211.csv, 01276.csv, 01375.csv, 01528.csv, 01787.csv …
