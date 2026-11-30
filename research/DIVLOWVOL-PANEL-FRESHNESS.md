# The DIVLOWVOL panel nobody was rebuilding

**Face** `scripts/divlowvol_panel_freshness.py` → `results/divlowvol_panel_freshness.json`
**Chain leg** `divlowvol_panel_freshness` (check 0.8s, run = the 186s rebuild)
**Built** 2026-11-30 (r2324), prompted by r2323's own next-pointer.

## What was actually wrong

`divlowvol_live_picks.py` ranks a panel at `data/cache/p1c_local` — 8,774 bars × 5,221
symbols, rebuilt by `stagestyle_combo_p1_backtest.py materialize` in ~186 seconds.
Nothing rebuilt it on a schedule, and the materializer's rerun guard reads the wrong
thing:

```python
if os.path.exists(meta_path) and not args.force:
    if meta.get("n_symbols") == len(files):        # symbol count, not the date axis
        print(f"panel cache present: ... cutoff={meta['cutoff']}")
        return 0                                   # <-- "present" is not "current"
```

So the 2026-12-01 shape was: the daily collector lands new bars, `materialize` says
"present", the picks re-rank prices that stopped in November, and the published list
still looks fresh because its `as_of` is simply the panel's own tail. r2323 had four
weeks of exactly this, discovered only because the CEO page kept printing
"owed 1 rebalance".

This is the silent-stale family (r1311 / r1850 / r1935): a face whose check re-derives
from itself can never say it is behind.

## What this face does instead

It asks from **outside** the cache: what is the newest bar in the source the cache was
built from?

| side | where it comes from | cost |
|---|---|---|
| panel | `data/cache/p1c_local/meta.json` → `cutoff` | one JSON read |
| source | `data/astock_daily/_progress.json` → `settled_no_new[*].exp`, max | one JSON read |
| fallback | newest tail bar among 5 always-liquid witness CSVs | 5 small file scans |

Four verdicts, each with its own exit code so the chain contract (r1850: a writer is
paid only when the text says STALE) holds without special-casing:

| verdict | rc | means |
|---|---|---|
| `OK` | 0 | panel cutoff ≥ source's newest bar |
| `STALE` | 3 | panel behind, column axis drifted, or no cache at all |
| `MISSING` | 3 | no panel — nothing can rank yet |
| `UNMEASURABLE` | 2 | cannot read the source's newest bar; **refuses to call it fresh** |

`run` pays the 186s only when `check` returns 3, then re-checks so a failed rebuild is
reported as failed rather than assumed.

## Reads today (2026-11-30 13:1x)

```
DIVLOWVOL-PANEL OK rc=0
  panel covers 2026-11-27 (source reaches 2026-11-27, astock_daily/_progress.json settled exp(max))
```

Panel is current today. The face is not about today — it is about the Monday the
collector gets ahead of the cache.

## Evidence

- `selftest` **7/7 PASS**: stale-by-date (names the month gap), ok-at-source, missing,
  column-axis drift (an added CSV silently re-labels every column), unmeasurable (rc2,
  never OK), and the witness fallback when the progress face is absent.
- Poisoned `meta.json cutoff` → `2026-11-01`: `check` returns **rc3 STALE** with the
  sentence naming both dates; restoring the file returns **rc0**. The face speaks on a
  real input, not only in fixtures.
- Chain leg settles in **0.8s** on a fresh panel (`OK`, no writer paid) — the 186s
  rebuild is paid exactly on the trips where a bar landed.
- **Not yet exercised live**: the 186s rebuild branch itself (no bar has landed since
  the panel was built). The command it wraps is the same `materialize --force` that
  succeeded by hand in r2323; the verdict/gate logic around it is covered by selftest.

## What is still open

1. `stagestyle_combo_p1_backtest.py materialize` still answers "present" when the date
   axis is behind. This face is a workaround that runs *before* the materializer; the
   root fix is to make that guard read `cutoff` too (deferred to keep this round's diff
   to one surface).
2. The picks face itself does not consult this verdict — if a future round ranks while
   the panel is stale (a manual `picks` call, not via the chain), nothing stops it. The
   honest fix is for `divlowvol_live_picks.run` to refuse on rc3.
