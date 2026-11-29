# Block red ownership

Whose red is it, and can this machine clear it?  Generated block below is re-derived by `scripts/block_red_ownership.py`; edit the script, not the numbers.

<!-- BEGIN BLOCK-RED-OWNERSHIP (generated) -->
### Block red ownership -- 2026-11-30T04:54:00+08:00

machine **bm-c** | board 2026-11-30T04:53:49+08:00 (STARVING) | verdict **NO_RED_ROW_IS_THIS_MACHINES_TO_CLEAR**

0 of 3 red row(s) clearable from bm-c; the rest: HUMAN_GAP=3; designated writers silent >= 20 min (bm-a 16381 min, bm-a 16381 min), so the stale-takeover window is open on all 12 registered face(s); 6 of the registry's files on disk have not been refreshed in over an hour

| row | group | seat | class | what decides it | clear |
|---|---|---|---|---|---|
| W1_supply | 治理 | 研究席 | **HUMAN_GAP** | write new pre-registered questions into WORK-BANK (bank=cards that already carry verdicts; 0 unconsumed) | -- |
| G6_ingest | 治理 | 数据管道席 | **HUMAN_GAP** | the peer must re-inventory -- this machine cannot manufacture a handover (the probe now names how long the peer has been silent) | -- |
| P1_cpu_fill | 治理 | 算力调度席 | **HUMAN_GAP** | enqueue CPU work -- a re-derive cannot raise duty | -- |


**Single-writer registry** (12 faces name another machine; a re-derive from anywhere else exits 0 without writing):

| face | owner | owner heartbeat (local / origin, min) | on disk | verdict from this machine |
|---|---|---|---|---|
| `results/daily_scorecard.html` | bm-a | 16381 / 16381 | yes (2026-11-28T22:23:09) | WINDOW_OPEN |
| `results/daily_scorecard.json` | bm-a | 16381 / 16381 | yes (2026-11-28T22:23:09) | WINDOW_OPEN |
| `results/dashboard_status.js` | bm-a | 16381 / 16381 | yes (2026-11-28T22:24:37) | WINDOW_OPEN |
| `results/dashboard_status.json` | bm-a | 16381 / 16381 | yes (2026-11-28T22:24:37) | WINDOW_OPEN |
| `results/market_clock/l3_activation_table.json` | bm-a | 16381 / 16381 | yes (2026-11-28T22:18:30) | WINDOW_OPEN |
| `results/paper/*` | bm-a | 16381 / 16381 | 6 file(s) | -- |
| `results/paper_export/*` | bm-a | 16381 / 16381 | 42 file(s) | -- |
| `results/prospect_paper/*` | bm-a | 16381 / 16381 | 23 file(s) | -- |
| `results/prospect_promotion/*` | bm-a | 16381 / 16381 | 23 file(s) | -- |
| `results/scorecard_v1.json` | bm-a | 16381 / 16381 | yes (2026-11-30T04:44:56) | WINDOW_OPEN |
| `results/strategy_scorecard.json` | bm-a | 16381 / 16381 | yes (2026-11-30T04:45:08) | WINDOW_OPEN |
| `results/t35_open_fill_verify.json` | bm-a | 16381 / 16381 | yes (2026-11-28T22:20:15) | WINDOW_OPEN |

Classes: FIXABLE_HERE | STALE_UPSTREAM_COPY | FOREIGN_WRITER_FRESH | HUMAN_GAP | PRODUCER_DEFECT | UNMEASURED. Read-only over every other face.
<!-- END BLOCK-RED-OWNERSHIP (generated) -->
