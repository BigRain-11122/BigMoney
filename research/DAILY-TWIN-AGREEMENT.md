# 48 twin pairs: the winner rule is numerically harmless, the sample start is not

r2496 bm-c · face `scripts/daily_twin_agreement_census.py` · artifact `results/daily_twin_agreement_census.json`
· evidence cutoff = the panel's own last bar (read from the files, not from the wall clock)

## The question this answers

`data/daily/` serves 48 instruments from two files each: the bare 6-digit face
(`510300.csv`, core48, 2020-01-02 →) and the exchange-prefixed wide face
(`sh510300.csv`, 2012-05-28 →). r2490 counted the twins; r2491 measured which
universe each reader's guard lands on and how many years the bare face lacks.
Neither measured the thing that decides whether it matters: **on the dates both
files carry, do they say the same numbers?**

The repo holds three dedupe rules that do not agree on which file wins:

| rule | code | winner |
|---|---|---|
| `knowledge/panel_gate.py` `PanelInventory.serving_file` | `return self.bare.get(code) or self.prefixed[code]` | bare |
| `scripts/etf_composite_pf.py` `_dedupe` | `sorted(prices, key=lambda s: (len(s), s))` | prefixed (longer overwrites) |
| `live/paper.py` `load_core` | `f[:-4].isdigit()` filter | bare only — prefixed never enters |

If the overlap is identical, the disagreement is a naming argument, not a data
argument. If it is not, then which rule a reader uses silently changes its
backtest. This face measures it per pair instead of asserting it inside one
consumer (`theme_judge_p1` asserts its own panel and only fails after the fact).

## Measured

```
panel        1,725 csv / 1,724 live stems / 1,676 instruments / 48 twins / 1 frozen slice (510880_t73)
comparison   close + volume + amount on every overlapping date, relative tolerance 1e-9
verdict      AGREE_OVERLAP 48 / DISAGREE_OVERLAP 0 / NO_OVERLAP 0 / UNMEASURABLE 0
superset     prefixed ⊇ bare for 48 of 48 pairs (no bare-only date exists)
tail         0 of 48 pairs disagree on the LAST bar (both faces are maintained in lockstep)
start        37 of 48 bare faces start later than their prefixed twin
             (11 twins share a start: young instruments created after 2020)
bars         prefixed adds 38,139 bars in total; median 1,678 (bare) vs 2,248 (prefixed)
```

## Verdict

**The winner choice is numerically harmless; only the sample start moves.**

Every one of the 48 instruments carries identical prices, volumes and amounts on
the 1,678-ish overlapping bars. So `panel_gate` preferring the bare face and the
production book preferring the prefixed face produce the *same numbers* wherever
both exist — the difference is that a bare-first reader starts ~2.3 years later
(median 570 bars) and can never see 2012-2019 for those 37 instruments.

Two consequences worth keeping in the record, both measured rather than assumed:

1. **The staleness worry does not exist here.** The production book's comment
   says the prefixed face "now carries the live tail". If that were true while
   `serving_file` prefers bare, the in-service gate's anchor would be computed
   off a stale face for 48 of its 48 members. Measured: 0 of 48 twins differ on
   their last bar. The two writers are in lockstep at the tail.
2. **`serving_file` has no consumer outside `panel_gate` itself** (grep over
   scripts/Tools/firm/live/monitor: only `panel_gate.py:107` and its own
   `:142` use). The bare-first rule currently feeds `last_bars` only, never a
   series, so the truncation is latent. A future pre-2020 study that loads a
   series through that helper would lose 2012-2019 silently — that is the
   structural hazard, and it is a *read-path* hazard, not a data defect.

## Honest limits

- The comparison is on the columns the two faces actually share
  (date/open/high/low/close/volume/amount). Open/high/low are ignored by this
  face — `close` is the axis the production book prices on; a reader that needs
  the intrabar columns should compare them separately.
- 1e-9 relative is an equality test for a 4-decimal feed, not a rounding study:
  both files print the same strings or they do not.
- The panel is the *current* shape. A twin pair appearing or disappearing is
  reported as `STALE` by `check` (r1934 law: newcomers are drift), while a
  changed verdict on a code both sides know is `CHECK FAILED`.

## Reproduce

```
python scripts\daily_twin_agreement_census.py selftest    # 18/18
python scripts\daily_twin_agreement_census.py run         # writes results\daily_twin_agreement_census.json
python scripts\daily_twin_agreement_census.py check       # OK / STALE(3) / CHECK FAILED(4)
```
