# CB dual-low credit face -- what credit is the book buying?

Face: `scripts/cb_dual_low_credit_face.py` · result `results/cb_dual_low_credit_face.json`
Cutoff: 2026-12-08 · generated 2026-12-09 · machine bm-c · round 2649

## The question

`cb_dual_low` ranks bonds by `close + conversion premium (%)`, keeps the
cheapest ten inside an 80-200 yuan pool (deep-ITM names removed), and reports
CAGR / Sharpe / maxdd. Its docstring is careful about survivorship and about
execution, but it never says **what credit quality the book is buying**. Ten
bonds at 80-200 yuan can be ten AAA policy banks or half A- corporates; the
signal is the same and the strategies are not.

`data/cb_bond_list.json` has carried a rating field since the panel driver was
written (r2171) and no face has ever consumed it. `cb_issue_size_capacity`
draws the boundary explicitly: issue size is fixed at issuance and therefore
not look-ahead, *unlike a rating snapshot*. This face takes that boundary
seriously instead of stepping over it.

## Two readings, two epistemic statuses

| reading | what it is | look-ahead? |
|---|---|---|
| **today's cross-section** | today's rating on today's holdings -- what a buyer sees at the order screen | **no** |
| per-bucket 20-bar forward returns | the 2026 snapshot stamped onto every historical bar | **yes** -- reference only |

The second block carries `look_ahead: true` in the JSON and is never a verdict:
a 2008 bond stamped with its 2026 rating includes upgrades and downgrades that
had not happened yet.

## Today's book (2026-12-08, n_hold = 10)

| code | name | rating | close | conv prem % | dual-low | size (亿) |
|---|---|---|---|---|---|---|
| 110095 | 双良转债 | AA- | 100.336 | 26.047 | 126.383 | 26.0 |
| 118034 | 晶能转债 | AA+ | 105.312 | 24.538 | 129.850 | 100.0 |
| 113691 | 和邦转债 | AA | 116.739 | 24.190 | 140.929 | 46.0 |
| 113695 | 华辰转债 | A+ | 142.271 | 2.526 | 144.797 | 4.6 |
| 127084 | 柳工转2 | AAA | 130.523 | 18.704 | 149.227 | 30.0 |
| 110098 | 南药转债 | AA+ | 127.418 | 24.099 | 151.517 | 10.8 |
| 127089 | 晶澳转债 | AA+ | 92.723 | 59.620 | 152.343 | 89.6 |
| 111017 | 蓝天转债 | AA | 118.096 | 34.509 | 152.605 | 8.7 |
| 110097 | 天润转债 | AA | 139.281 | 14.185 | 153.466 | 9.9 |
| 113066 | 平煤转债 | AAA | 126.310 | 27.334 | 153.644 | 29.0 |

Composition: **AAA 2 · AA+ 3 · AA 3 · AA- 1 · A+ 1 · A/A- 0 · low/spec 0**
→ `INVESTMENT_GRADE_ONLY` (low-grade weight **0.000**).

The pool that produced it: 176 names traded on the bar, **163 eligible** after
the 80-200 band and the deep-ITM cut. The book is choosing the cheapest ten out
of 163 -- roughly a 16x breadth, not a scraped-together ten.

## The part that is not visible in today's snapshot

Across the **last 12 grid rebalances** (10-bar grid, the parent's own cell), the
count of `low/spec` names in the same top-10 was:

```
3, 5, 3, 2, 3, 3, 3, 3, 3, 2, 2, 1   (mean 2.75 of 10 = 27.5%)
```

**11 of 12 rebalances held at least one low/spec name; three held half the
book.** Today's zero is a market state, not a property of the signal: the
80-yuan floor is an implicit credit screen -- names whose credit has already
broken trade below it and never enter the pool, so what the book holds is
"still trading, still rated low", not "already busted". When those names are
priced 80-200 and cheap on the dual-low metric, the signal buys them.

## Per-bucket forward returns (LOOK-AHEAD reference, magnitude only)

Clean eligible pool, 20-bar forward, n = 702,775 bond-bars, extremes (< -90% or
> +150%) counted and dropped before aggregation -- 0 dropped here, because the
80-200 price band already keeps the stale-quote distressed prints out.

| bucket | n | median 20b | mean 20b | win | p10 | p90 |
|---|---|---|---|---|---|---|
| AAA | 74,998 | +0.076% | +0.227% | 51.4% | -3.83% | +4.35% |
| AA+ | 80,517 | +0.072% | +0.280% | 50.9% | -5.24% | +5.83% |
| AA | 184,493 | +0.044% | +0.477% | 50.5% | -5.55% | +6.64% |
| AA- | 181,948 | **+0.118%** | +0.530% | 51.1% | -6.21% | +7.22% |
| A+ | 98,443 | +0.019% | +0.512% | 50.2% | -6.79% | +7.72% |
| A/A- | 52,762 | -0.039% | +0.377% | 49.1% | -6.36% | +7.01% |
| low/spec | 29,614 | **-0.155%** | +0.162% | **46.6%** | -6.99% | +6.75% |

Two facts, both worth keeping:

1. **There is no monotone credit premium in this pool.** The median line is not
   AAA < AA- < A+; AA- is the best bucket (+0.118%) and A+ is near zero. A
   "lower rating, higher return" story does not survive the median.
2. **The low/spec bucket is the only one with a negative median and a sub-50%
   win rate** (-0.155%, 46.6%). At 20 bars, the cheap-and-low-rated corner is a
   negative carry, not a risk premium. The *mean* is positive (+0.162%) only
   because a few survivors re-rate violently -- exactly the tail that the
   monotone story would like to sell.

The honest summary: **the signal does not avoid low-grade names, and when it
buys them the 20-bar expectation is worse, not better.** Today's book happens
to be clean; the historical book is not.

## What this face does not decide

- No rating floor is proposed. Adding "only AA- and above" to the dual-low
  signal is a **strategy decision** (it changes the signal), and belongs in a
  prereg + backtest, not in a measurement face. This face only makes the
  exposure visible so that decision can be made with numbers.
- No cost, no execution, no capacity: those live in the parent and in
  `cb_issue_size_capacity`.
- The rating snapshot is one vendor string as of 2026-11-14; ratings that
  changed after that date are not represented, and a single name's rating is
  not a default probability.

## Caveats

1. The rating is a **point-in-time snapshot**, not a history. Every historical
   row carries today's rating -- the reference block says so and must be read
   that way.
2. The vendor's `sti` suffix is an outlook mark and is stripped; `AA+sti` is
   `AA+`.
3. `issue_size` is fixed at issuance and printed for context only; it is not
   the current outstanstanding balance.
4. The 10-bar grid is the parent's phase-0 grid; the last grid date before the
   cutoff is 2026-11-27, so "today's book" is a same-day cross-section, not a
   scheduled rebalance.
