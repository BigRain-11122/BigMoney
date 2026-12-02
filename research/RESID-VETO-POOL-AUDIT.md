# 残差否决层的「今日名单」不可用：池子被半写面板砍到 9.7%

Auto-rendered by `scripts/resid_veto_pool_audit.py` — do not hand-edit the block.

<!-- AUDIT:BEGIN -->
cutoff: 2026-12-01
panel columns (per-symbol files with a 2026-12-01 bar): 5,184

| gate | alive after gate | note |
|---|---|---|
| r20 finite | 5,171 | 13 columns have no 20-bar history |
| beta finite | 5,171 | 120-bar beta window |
| logsize finite | 5,171 | 8 columns carry a null outstanding_share today |
| nbars >= 100 | 5,171 | median usable bars in window = 120 |
| 20d amount >= 20m CNY | **5,018** | median 20d amount = 113.3m CNY |

final buyable pool today: **5,018**

face `results/astock_resid_veto_layer.json` prints `current.eligible = 488`
(as_of 2026-12-01, generated 2026-12-01T22:51:54+08:00) — **9.72%** of the pool
the same gates admit today.

## The name list is the proof, not the count

The face's own two name lists sit entirely in one board prefix:

| list | n | prefixes |
|---|---|---|
| veto_top (highest residual) | 60 | 000 ×46, 001 ×14 |
| lowest_resid (hold candidates) | 40 | 000 ×32, 001 ×8 |

Sixty names with the highest 20-day residual across 5,000 A-shares cannot all be
Shenzhen main-board 000/001 tickers. They are: the names whose 2026-12-01 bar had
already been written into `data/astock_daily/per/` when the face ran at 22:51. The
per-symbol collector writes in shards, so at that moment only 488 files carried
the bar — and they happened to be the 000/001 shard.

So this is not "the gates bind today". It is: **the face was generated against a
panel that was still being written, and its `current` block is a snapshot of the
writer's progress, not of the market.**

## Why the freshness probe did not catch it

`check()` in `scripts/astock_resid_veto_layer.py` (L7 of its selftest) compares
`evidence_cutoff` against `panel_frontier()`, and `panel_frontier()` takes a
40-file stride sample. At 22:51 the sampled files all had the bar, so the probe
returned ok. The probe asks *"does the panel reach this date"*; it never asks
*"how many symbols reach it"*. A count that is 9.7% of its own answer passes that
probe silently.

This is the same family as r2324's `present != current`: a guard that re-derives
only its own face can never notice that the face was measured on a fragment.

## What is actionable

1. **Do not trade the `current` block of the committed face.** The 60 veto names
   and the 40 hold names are a shard artifact.
2. Re-running `python scripts/astock_resid_veto_layer.py run` now reads a complete
   panel and will print a real pool (~5,000 names). Until then the face's
   `current` block should be treated as absent.
3. The durable fix is in the probe, not in this audit: `check()` should refuse to
   call a face fresh when the number of columns carrying the cutoff bar is far
   below the panel's symbol count — a denominator, not a date.
<!-- AUDIT:END -->

## What this face does and does not claim

- It **does** re-derive the gate stack on the final calendar row using the same
  constants and helpers imported from `astock_resid_reversal_probe`, so the counts
  cannot drift from the face being audited.
- It **does not** re-run any backtest and **does not** judge the residual signal.
  The published verdict `VETO_ADDS_VALUE` (B−A +0.2417%/rebalance, t=3.44) stands
  on its own window; nothing here touches it.
- The 5,018 figure is the pool today, not the pool the backtest averaged over
  (`arms.A.mean_size = 3,605`). Those differ because the backtest averages 77
  rebalance dates and a 20-day amount mean moves; that difference is not a defect
  and is not what this audit is about.

## Reproduction

    python scripts/resid_veto_pool_audit.py selftest   # 10/10, toy panel per gate
    python scripts/resid_veto_pool_audit.py run        # -> results/resid_veto_pool_audit.json

The selftest builds a six-column panel where each gate kills a named column and
asserts the survivor set `{0,4}`, so a gate that silently stops binding is caught.
