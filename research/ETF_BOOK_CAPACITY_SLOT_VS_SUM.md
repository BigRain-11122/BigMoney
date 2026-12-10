# The gate's capacity line adds five slices; an equal-weight book can only fill the smallest

r2645 · face `scripts/etf_book_capacity_slot_vs_sum.py` · result `results/etf_book_capacity_slot_vs_sum.json`
cutoff 2026-12-08 · receipts only, no engine call, no price touched.

## The question

`etf_book_year_gate.capacity_cny` derives the gate's capacity as

```
0.05 * sum(20-bar median amount of each live slot)          # the published C1 ruler
```

while its own docstring says the book "holds five names equally". Those two sentences cannot
both hold: with equal weights each name receives AUM/5, so the name that binds is the
**smallest**, and the capital that keeps every slot under 5% of its own ADV is

```
n * 0.05 * min(20-bar median amount)                        # the equal-weight ruler
```

The same published face already knows this. Its decision block derives K1 from "the weakest of
the live five slots, **not their sum**: an equal-weight book must fill its worst name". So one
file scores capacity twice — once by the sum (feeds `C1_capacity >= 20,000,000`) and once by the
weakest slot (feeds the K1 veto) — and only the first one is compared against the floor.

## What the two rulers say about the same five names

Live picks 2026-12-08: `512040 / 159207 / 159209 / 562060 / 515300`.

| ruler | capacity (CNY) | C1 at 20,000,000 |
|---|---:|---|
| sum (published) | **32,543,371** | pass |
| equal weight, worst live slot | **16,244,314** | **fail (81% of the floor)** |

Ratio **2.00337**, and it is confirmed two independent ways: the two capacities divide to
2.00337, and the implied ΣADV ÷ (5 × minADV) divides to the same number (the selftest pins
that the two readings must agree). The weakest slot's ADV is recovered from the gate's own
decision block (`per_name_cny / impact_pct`), which reads the same 20-bar median turnover the
year block reads — no new data enters.

So the gate's C1 pass is the sum, not the book: five names whose ADVs differ by ~2× cannot all
be filled to 5% at equal weight. At the equal-weight ruler the 20,000,000 floor asks **6.156%**
of the weakest name's ADV, not 5%.

## Closing the ledger down to the production fills (r2644)

r2644 measured the same book's capacity on its own 84 rebalances: **9,382,584** at 1-day ADV p50
with the vol target's mean scale 0.696658. That is a third number for the same book. The three
multiply out exactly (gap **0.00**):

| step | factor | capacity after the step |
|---|---:|---:|
| gate, sum ruler | — | 32,543,371 |
| ÷ sum → slot (this face's question) | 2.003 | 16,244,314 |
| ÷ live picks → average rebalance (both at full size) | 2.485 | 6,536,452 |
| × observed scale (lower scale → smaller orders) | 1.435 | **9,382,584** |

Two of the three factors are not errors, they are choices of object: the gate prices **today's
five names** at **full size**, while r2644 prices **the average of 84 rebalances** at **the size
the vol target actually ran**. The first factor is arithmetic, and it is the only one of the
three that contradicts its own stated premise.

## Readings

1. `C1_capacity` on the published sum ruler: 32.5M — passes the 20M floor by 63%.
2. Same five names, equal weight: 16.2M — 81% of the floor; the pass does not survive.
3. The production book's own fills: 9.38M at p50 — 47% of the floor.
4. Floor participation at the weakest live name: 6.156% of its ADV (r2644's average-rebalance
   reading is 10.66%; the difference is the vol-target scale and today's names being larger
   than average, not a contradiction).
5. The gate's two capacity checks are scored on two different rulers in the same file.

## Honest bounds

- This face reads receipts; it does not reprice. If `YEAR-GATE.json` is regenerated, the live
  picks and the sum move together, and `check` says STALE (receipts newer than the face).
- The weakest ADV here is **today's weakest live slot**, not the weakest name of each rebalance.
  It answers "can the book hold this money on the day the gate priced it", which is the same
  question C1 asks; it does not answer "how often does the binding name change".
- No gate verdict is changed by this file. Adopting the equal-weight ruler is a one-line change
  in `etf_book_year_gate.capacity_cny` (`sum` → `n * min`) and would flip C1 to fail for the
  adopted book — that is a specification decision, not a measurement, and it is left explicit.
- Survivor bias of the ETF pool is inherited from every parent face.

## Next

1. ~~Decide the ruler~~ — **landed r2653**: `etf_book_year_gate.capacity_cny` now reads
   `n × 0.05 × min(ADV)`. The adopted book flips to `CAPACITY_LIMITED` (capacity 16,244,555 vs
   floor 20,000,000) exactly as predicted here; the `decision` block (three measurable readings)
   is untouched and still ADMIT, so the receipt says both sentences without merging them.
2. ~~Print the floor's participation~~ — **landed r2653**: the gate now publishes
   `data.capacity_floor_participation_pct` = **6.156%**, the same 6.156% this face derived
   independently. Two paths, one number.

