# QA — universe leg impact: what the extra seat cost (r2330, bm-c)

**Job:** turn r2329's upper bound ("this file could be ranked on N days") into a priced
answer: did the book actually hold the duplicate seat, and what did that do to the money?

**Artifact (new-file face, built under a write-contention window):**
`scripts/etf_book_universe_leg_impact.py` → `results/etf_book_universe_leg_impact.json`
+ `research/ETF_BOOK_UNIVERSE_LEG_IMPACT.md`.

## Method (no shared face touched)
Two panels built from the same price files, differing in one thing: A keeps every key
`_stem_key` produces (`1648` keys), B drops the keys that are not live six-digit codes
(`1647` keys, dropped list `["510880_t73"]`). Same engine
(`etf_robust_pf.open_to_open_equity`), same score (`etf_composite_pf.build_score`), same
cell (r20 / n5 / 8 bp per side / start 2020-01-01), same `repair_flips`. Selection is
recorded per decision so the census counts what the book held, not what it could hold.

The second arm reuses the first arm's factor frames (computed once on the superset,
reindexed). That saving is only legal if the factors are column-independent, so
`column_independence_proof()` recomputed all six ranked factors on a random 40-column
sub-panel: **max absolute difference 0.0 → bit-identical**. A non-identical proof is a
CHECK FAILED and invalidates arm B.

## Readings (cutoff 2026-11-27, 1672 bars, 84 decisions)
| arm | cagr | vol | sharpe | maxdd | worst year | turnover |
|---|---|---|---|---|---|---|
| A as shipped | 9.28% | 10.37% | 0.943 | -12.54% | -0.94% | 1.260 |
| B live only | 8.93% | 10.27% | 0.918 | -12.54% | -0.94% | 1.255 |

- Gap **+0.35 pp** CAGR, **+0.00 pp** drawdown, turnover +0.005. All of it in the IS half
  (+0.59 pp); the OOS half is identical to 6 dp.
- The slice cleared both gates on **2850 bars** (r2329) but the book spent a slot on it on
  **1** decision: **2021-08-25**, where it sat next to its live twin — 2 of 5 slots (0.4 of
  the book) on one ETF. Composition differs on that one bar only: as-shipped
  `{511880, 515450, 513500, 510880_t73, 510880}` vs live-only
  `{511880, 515450, 513500, 510880, 511010}` — the duplicate crowded out a money fund.
- 3 further dates differ only in name ORDER (same five names) and are counted separately,
  not as decision differences.
- The slice is priced **identically** to the live ETF: 4784 shared dates
  (2007-01-18..2026-09-22), max relative close difference **0** → the defect is a double
  WEIGHT, not a differently adjusted series.
- Verdict **DOUBLE_SEAT_MOVED_MONEY** (materiality line fixed pre-run at 0.2 pp).

## The stale limb (separate sentence, separate cause)
The last rebalance (2026-11-11) holds `159650` on a bar two sessions behind the panel tail
(its own last bar 2026-11-25 vs tail 2026-11-27). It is held in **both** arms — dropping
the fake does not fix it. Named by its own tail, printed separately from "is it picked"
(r1850 family).

## Verification
- `selftest` **21/21 PASS** (clean_dedupe vs `_dedupe` parity; live-key regex; census
  double/fake-only/weight; verdict tri-state; stale naming; order-only diff; twin price
  check; behaviour legs: tampered cagr and a live-only arm holding a fake key both go rc3,
  a moved daily lane produces the **STALE** word).
- `run` rc0; `check` rc0 (`1648 keys -> 1647 live, 84 decisions, 1 double-held, gap +0.35
  pp, cutoff 2026-11-27 (anchor 2026-11-27)`).
- Negative control: tampered `n_keys_live_only 1647→1646` → rc3
  `key-count difference does not equal the dropped list`; byte-restore → rc0.
- Freshness asked of `data/daily/510300.csv`'s own tail, never of the face's arithmetic.

## Not done (honest)
- The loader fix itself (`_stem_key` refusing a non-live key, or `build_panel` filtering)
  is a **shared face** and stays for a non-contended window; `sz159650`'s stale-but-
  selectable state is untouched for the same reason.
- No chain leg / smoke leg for this face yet (r1282 orphan family), same reason.
