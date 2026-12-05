# r2479 · A panel that reaches the day is not a panel that carries it

Round: 2479 (bm-c) · 2026-12-05T21:4x+08:00
Trigger: the r2478 smoke summary still carried three reds, one of them

```
product: astock_resid_veto_layer (published cutoff still matches the panel frontier)
STALE panel moved within the same day: face recorded 0.451 of names at
2026-12-04, sample now says 0.725 (sample 40 files)
```

## What the gate was doing

`scripts/update_astock_daily.py::stale_gate` decided freshness on one number:

```python
if panel_cutoff >= exp:
    return False, "panel fresh (cutoff %s >= expected %s)"
```

`panel_cutoff` is `cutoff_max` — the **maximum** tail across all 5,221
`per/*.csv`. So a single name that reached 2026-12-04 made the whole panel
"fresh" while 1,359 names still ended 2026-12-03.

That is not cosmetic. The gate is the **only** thing that resumes an
interrupted refresh:

| fact | value |
|---|---|
| 2026-12-04 16:37 gate run | `todo=5221/5228`, mode `continuation` |
| that run was killed | 23:07, having written ~3,854 names |
| coverage at the moment of death | 73.8% |
| next gate run (had it been cutoff-only) | `no-op: panel fresh` |
| therefore | the 1,367 missing names were never re-asked |

The published `astock_resid_veto_layer` face was priced at 45.1% coverage and
froze there; the panel stopped at 74.5% and froze there; each side called the
other stale. `Tools/panel_write_state.py` (shipped this round from the previous
session's orphan work, selftest 18/18) is what makes the state nameable:
`QUIET_THIN` — nothing written in the window, and the day covers 74.5%.

## The fix

Freshness now asks the coverage question the panel already publishes
(`floor_pct` = 90, the same floor the coverage face reports):

```python
if observed_coverage is None:
    return False, "... coverage UNMEASURED -- not a freshness claim"
if observed_coverage < COVERAGE_FLOOR_PCT:
    return True, ("panel reaches %s but only %s%% of names carry it "
                  "(floor %s%%) -> continuation refresh, not fresh")
```

Selftest legs added (all in `_selftest`):

* 74.5% beside a reached cutoff → `needs=True`, reason names the share;
* `COVERAGE_FLOOR_PCT - 0.1` → still a continuation refresh (the boundary is
  inclusive on the good side, or the guard eats healthy panels);
* 99.5% and exactly 90.0% → fresh, reason prints the share it read;
* a caller that passes no coverage keeps the old cutoff-only verdict but the
  reason says `UNMEASURED` — silence would read as "measured and fine".

`python scripts/update_astock_daily.py selftest` → `all guard cases PASS`.

## Live evidence

```
TAKEOVER: declared stale takeover of bm-b lane by bm-c -- owner bm-b silent 872.9h >= 120min
spawned detached refresh: panel incomplete at cutoff 2026-12-04 (coverage 74.5%,
  expected 2026-12-04) -> continuation refresh, not a first pull
```

45 s later, `Tools/panel_write_state.py --window-min 3`:
`WRITING names=5221 modal=2026-12-04 share=0.746 written_10min=4 eta_min=19890`
(newest write 16 s before the scan). The refresh is alive and moving the same
number that produced the red.

## Also this round

* `scripts/etf_book_day_delta.py --check` → **rc0** (`DATA_ADVANCED`,
  moved=12,078, unexplained=0) — that red was already healed in the tree.
* `Tools/card_text_hygiene.py scan` → 556 files, **0** control characters —
  that red was already healed in the tree.
* `Tools/panel_write_state.py` (18/18 selftest, four verdicts, `eta_min`) and
  `results/panel_write_state.bm-c.json` are committed here: the previous
  session produced them and died before the commit, so they were unused files.

## Still open (honest)

1. No full smoke run this round (~15 min); two of the three reds were re-run
   individually and are green, the third is a real STALE that clears when the
   panel completes.
2. The panel completion itself is a long job (1,367 names at the observed
   rate). ETA printed by the tool is unreliable at 3-minute windows.
3. `astock_resid_veto_layer.py check` still says `STALE`, not `PENDING_SOURCE`.
   Wiring that (smoke_test.py + Tools/s6_chain_bmc.py, both shared) is the next
   clean-window job; the root fix above is what makes it possible to clear
   rather than re-red.
