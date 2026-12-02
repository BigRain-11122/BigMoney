# Is the published ETF book a gold bet?

<!-- MARKER:HEAD -->
Evidence cutoff **2026-12-02** · cell: 20-bar rebalance / 5 slots / 10 bp per side / 8% vol target · bond-free universe 1541 names · flips repaired 169.

| arm | CAGR | Sharpe | max DD | CAGR 2020-23 | CAGR 2024+ |
|---|---|---|---|---|---|
| A as published | 11.48% | 1.131 | -10.21% | 6.15% | 19.24% |
| B gold pays cash (same ranking) | 11.00% | 1.112 | -10.21% | 6.05% | 18.19% |
| C gold not a candidate | 11.87% | 1.169 | -10.21% | 6.71% | 19.37% |

**Verdict lines (re-derived from the JSON, not hand-copied):**

- **GOLD_IS_NOT_THE_ENGINE** -- removing gold from the candidate list does not hurt the book.
- gold's own price move explains **10.3%** of the book's gross return (per-period weights x open-to-open returns).
- gold pays cash instead of the trend (B vs A): CAGR **-0.48 pp/yr**, Sharpe -0.019 -- the trend's own contribution to the printed headline.
- gold not even a candidate (C vs A): CAGR **+0.39 pp/yr**, Sharpe +0.038 -- the ranking effect, with the seat gone as well.
- gold was held in **24 of 84** rebalances (28.6%), at a mean book weight of **20.0%** when held.
- **noise first**: A-B = +0.48 pp/yr (HAC t=1.312), C-A = +0.36 pp/yr (HAC t=0.658) on 1674 paired days. A gap of this size is not a law; read the sign, not the third digit.
- deepest drawdown: A -10.21% on 2024-09-12 / B -10.21% on 2024-09-12 / C -10.21% on 2024-09-12 -- the three arms bottom on the same bar, so the identical max DD is a fact about that bar, not a copied number.
- cash path anchor: 2013-07-29 at 2.6260, GC001 mean 2.40%/yr, total growth 1.6553x over 21.77 years.

Reconstruction check: the recorded holdings rebuild the engine's own equity path to a max relative gap of 2.2e-16.

Arm A is the published book: `nobond_vt08` on cutoff **2026-12-01** reads 11.45% / 1.127 / -10.21%; this run (cutoff 2026-12-02) reads 11.48% / 1.131 / -10.21% -- gap +0.030 pp CAGR, +0.0040 Sharpe, +0.000 pp DD. The published face is priced to its own cutoff; arm A runs one bar further, and flips repaired / universe drift move a few bp.
<!-- MARKER:END -->

## How to read this

A and B differ in exactly one thing: what 518880 *earns*. The score is built once from the raw price files (`compute_all`), so in B the seat is still selected on its real trend -- the counterfactual is "I own the same book, gold simply went sideways from here". B therefore isolates the return that the gold price move itself contributed. C answers the other question a holder asks: "if I refuse to buy gold, what does the book hold instead?" -- there the ranking changes too.

What is **not** measured here: an arm where the score is also rebuilt from the cash path (that needs a full feature rebuild for one name), trading cost of gold's own seat beyond the shared 10 bp/side, and any judgement about whether gold keeps its trend. The numbers say how much of the published result is that trend, which is the decision input; they do not say the trend continues or stops.
