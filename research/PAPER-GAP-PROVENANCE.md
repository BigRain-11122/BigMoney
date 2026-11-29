
# paper gap provenance -- 2026-11-27

**verdict: COPY_NOT_MONEY**  (5 of 6 traders carry a gap, total +34238.82 CNY)

Reader face built 2026-11-28T22:18:07; ledger face built for 2026-11-27.

| trader | gap CNY | positions shared | gap is cash | reader older | ledger cutoff < book day | book day | verdict |
|---|---|---|---|---|---|---|---|
| COMPOSITE-CE-01 | 3196.39 | yes | yes | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| COMPOSITE-CE-02 | 11486.91 | no | no | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| DROUGHT-CE-01 | 5549.56 | yes | yes | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| ENGULF-CE-01 | 11165.70 | no | no | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| NEEDLE-DE-01 | 0.00 | yes | yes | yes | yes | 2026-11-28 | AGREES |
| VOLATILITY-CE-01 | 2840.26 | no | no | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |

Read it plainly: `COPY_OLDER_THAN_ITS_INPUTS` means the reader face was built before the book moved and nobody rebuilt it -- the fix is a re-derive, not an accounting review. `LEDGER_MISLABELS_THE_DAY` means the ledger summed a book dated after the cutoff it prints -- the fix is in the ledger's own label. `REAL_BREACH` means neither escape applies and the money itself disagrees.
