# Y4 denominator shape — is the yearly-concentration line scale-free?

* face: `results/etf_book_y4_denominator.json` · script: `scripts/etf_book_y4_denominator.py`
* evidence cutoff: **2026-12-10** · arm: `nobond_vt08_adopted` · starts: 40 · line: 0.70
* generated: 2026-12-10T23:44:18

<!-- y4-denominator:begin -->
| denominator | phases above the line | share on one side | 95% band | median | IQR | range |
|---|---|---|---|---|---|---|
| `published` | 35/40 | 0.8750 | 0.74..0.95 | 0.7832 | 0.0813 | 1.1766 |
| `full_years_only` | 38/40 | 0.9500 | 0.83..0.99 | 0.8609 | 0.1232 | 0.5395 |
| `positive_years_sum` | 21/40 | 0.5250 | 0.38..0.67 | 0.7032 | 0.0669 | 0.2093 |

| denominator | range ratio 40/5 | IQR ratio 40/5 | IQR holds |
|---|---|---|---|
| `published` | 10.170 | 3.155 | no |
| `full_years_only` | 2.247 | 1.357 | yes |
| `positive_years_sum` | 2.300 | 5.817 | no |
<!-- y4-denominator:end -->

## What the denominators are

* `published` — the frozen line's own reading: (two best years) / (sum of all years). Imported from `candidate_year_gate.year_metrics`; this face never re-implements it.
* `full_years_only` — the same two best years over the years that carry at least 4 cohorts; the partial year is named and excluded, not annualised.
* `positive_years_sum` — the two best years over the years that made money. A losing year is dropped from the denominator, so whenever the book has any losing year this denominator is the LARGEST of the three and the ratio is the LOWEST: it is the most permissive reading here, not the strictest. It is printed because a permissive denominator that still cannot put the phases on one side is the strongest statement the data can make about undecidability.

None of the three re-selects a book, re-tunes a rule or re-prices a cost. The picks, the 20-bar cadence, the 10bp per side and the 8% volatility target are the published adopted arm.

## GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR

the published denominator puts the 40 phases on one side while positive_years_sum do not; the agreement is therefore a property of the denominator, and r2392 already showed that denominator contains the phase's own return.

Direction of the alternatives against the published reading: **ALTERNATIVES_DISAGREE_ON_DIRECTION** (median shift full_years_only +0.0777, positive_years_sum -0.0799).

## Depth

r2392 showed the range grows with depth by construction. Here the same test is run on every denominator: **IQR_HOLDS_ONLY_ON_FULL_YEARS_ONLY**. A statistic that moves 10x from depth 5 to 40 is reading its own sample size, not the book.

## What this does and does not settle

* It settles which denominators the 40 phases agree on, and whether that agreement survives swapping the denominator. Nothing else.
* r2392's open hope was that a scale-free denominator would make Y4 decidable. It does not: the one permissive denominator here still straddles the line, so the `UNADJUDICABLE_PHASE` sentence cannot be retired by changing the denominator alone.
* It does **not** say the book is good. Y4 is one of four year checks; the adoption argument rests on the others too (`research/ETF_BOOK_YEAR_GATE*`).
* It does **not** re-open the phase-depth question: `results/etf_book_phase_depth.json` and `research/ETF_BOOK_PHASE_STATISTIC_SHAPE.md` remain the published readings of the same 40 starts, and every phase here reproduces their `top2_share`.


## Sentence

40 weekly starts of nobond_vt08_adopted, one book and one cost model, three denominators: published crosses above the line 35/40 (95% band 0.74..0.95, median 0.7832); full_years_only crosses above the line 38/40 (95% band 0.83..0.99, median 0.8609); positive_years_sum crosses above the line 21/40 (95% band 0.38..0.67, median 0.7032). The published denominator does not straddle (35 of 40 phases above the frozen line 0.70); every phase reproduces results/etf_book_phase_depth.json. Median shift vs published: full_years_only +0.0777, positive_years_sum -0.0799. Verdict GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR -- the published denominator puts the 40 phases on one side while positive_years_sum do not; the agreement is therefore a property of the denominator, and r2392 already showed that denominator contains the phase's own return. Depth is the other axis: IQR_HOLDS_ONLY_ON_FULL_YEARS_ONLY.
