# Are the block board's red rows real?

The board is the one page that tells the line what to fix next, and its line state is
`STARVING` whenever a red row sits next to an empty queue. So a red row is an
instruction. Two of the three reds this round turn out to be defects in the board's own
readers or producer, and the third is red for a reason that cannot be trusted in either
direction -- which is why the line has been told to refill a bank that already holds
eighteen pre-registered questions.

## What it says

<!-- TRIAGE-BEGIN -->
_generated 2026-12-11T12:41:53+08:00 · evidence cutoff 2026-12-10_

| red row | class | what the reader prints | what is true |
|---|---|---|---|
| W1_supply | **REAL** | no open question left; blocked on data: options_vol_premium | — |
| G6_ingest | **EXTERNAL_WAIT** | diff is 271.8h old (max 168h) -- DASHENG -> FLUXGROUP: COMPLETE, 0 unexplained row(s), peer statement 397.2h old, diff 271.8h old | peer statement is **397.2h** old (window 48.0h) -- nothing here clears it |

- board: **26 rows / 2 red** · class counts {"REAL": 1, "EXTERNAL_WAIT": 1}
- real gap(s): **W1_supply** · false red(s): **none** · untrusted verdict(s): **none**
- waiting on someone else: **G6_ingest** · rows with no work to measure: **none** · diff face read: `research/INGEST/DIFF-DASHENG-20261124.json`
- line state printed **STARVING** -> honest **STARVING** (bench pending 0, bank claimable 0)
- the cash panel's last bar is **2026-12-10**; the board's reference is today's weekday while a bar dated today only exists after 15:30, so the printed lag overstates the honest one by **1 day(s)** and the 4-day allowance would pass a **0-session** gap

- vocabulary evidence (WORK-BANK.json revisions, newest first): 6d066261 {"answered": 29, "blocked": 1} · f899eda2 {"answered": 28, "blocked": 1, "queued": 1} · 0832b8b0 {"answered": 28, "blocked": 1}

Patches are **proven, not applied** (contention window: the shared faces `scripts/block_board.py` / `research/QUANT-BLOCKS.json` are not edited here).
<!-- TRIAGE-END -->
## What this is not

- not a re-run of the board: every red is re-derived by a second implementation, and the
  two readings are printed side by side so a disagreement is visible
- not a fix: the patches are proven against the real files but the shared faces are left
  untouched until the contention window closes
- not a claim that the cash panel is fine: it is two sessions behind, and the honest
  number is the one this face prints, not the board's

Reproduce: `python scripts/block_red_triage.py` (writes this block), `--check`
(re-derive and compare), `--selftest` (offline legs).
