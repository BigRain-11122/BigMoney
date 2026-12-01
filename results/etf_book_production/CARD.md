# ETF book -- production candidate, order sheet (holdings decided 2026-11-11, priced 2026-12-01)

Config: 12 names of a 1539-instrument bond-free pool, rebalance every 20 bars, 10 bp/side, 8% vol target (de-lever only).

| window | CAGR | Sharpe | max drawdown | realised vol | target |
|---|---|---|---|---|---|
| 2020-01 onwards -- as coded | 9.6% | 0.99 | -11.3% | 10.2% | 8% (1.27x) |
| 2020-01 onwards -- declared fill (close t -> open t+1) | 8.2% | 0.85 | -16.6% | 10.2% | 8% (1.28x) |
| 2020-2023 -- as coded | 4.2% | 0.48 | -11.3% | 9.9% | 8% (1.24x) |
| 2024 onwards -- as coded | 17.5% | 1.65 | -10.3% | 10.5% | 8% (1.32x) |

**This card is the research basket, not today's ticket.** It ranks 12 names under the vol rule; the ticket priced on the 2026-12-01 bar buys **5 of the same names** under the beta rule at k=0.4316 (-1.33pp/yr apart on the same panel, and the two are NOT on the same priced bar). Size from the ticket and read this card as the rule behind it -- results/etf_book_order/latest.json.

Row 1 is the engine as coded (score off bar d's close, paid bar d's *open*); row 2 is the same rule with the score held one bar back -- the fill this card declares. Size off row 2.

**Execution basis: the as-coded row is the arm this book cannot actually trade.** It ranks on bar d's close and is paid bar d's *open* -- a price set before the information it ranks on. The fill the card itself declares (*decide at close t, fill at open t+1*) earns **8.21%/yr, Sharpe 0.85, max drawdown -16.6%**, i.e. 1.35pp/yr below the printed cell; size positions off the declared arm and read the printed one as an upper bound the desk cannot reach.

**Vol label vs delivered risk: target 8% -> delivered 10.2% over the full window (1.27x).** The overlay only de-levers, so a sleeve sized on its own backward vol can run hotter than 8%; read the risk column, not the label.


**Feed: current** -- priced on the 2026-12-01 bar; the official calendar expects 2026-12-01 (lag 0 official day(s)).

**Price basis:** 本面的数字算在**已修复**的面板上：**169 处**单日超过 35% 的报价翻转（份额变动被读成暴跌，涉及 159 只票）在任何测量之前都已抹平为 0% 日（`etf_equity_alpha.repair_flips`）。本面板 1648 列。修与不修的差额已单独立面：results/etf_book_flip_contamination.json。

**Panel digest:** `10ae2fc535c3d7c2` (5292 bars x 1648 symbols, 2005-02-23->2026-12-01, covers close/open/amount) -- the executable sheet and the forward ledger print the same fingerprint only when all three priced one panel, on the same blocks.

**Priced day: SAME_DAY** -- card 2026-12-01 / ticket 2026-12-01 / page 2026-12-01 (compared at 2026-12-01 21:51:57); this card, the executable sheet and the CEO page all priced the same closing bar.

**Family coherence: MIXED_WORLDS** -- 11 faces priced 3 different panels (612e4257, 706c06e0, 9845cbf8): per-cell deltas across worlds are world differences, not rule effects.
4 of 10 arms priced the card's own panel and keep their labels (buffer_k02, buffer_k05, buffer_k10, buffer_k20); the 6 withheld one(s) still price another panel (buffer_k05_cost20, buffer_k40, cost0, cost05, cost20, cost40), so their verdicts are not part of this reading.

**Label null: 96.3% REJECT** -- the same rule called an effect-free panel REJECT in that share of 20000 trials, so a published REJECT carries almost no information; the rare branch (NOT-SEPARABLE 3.7%, ADOPT 0.0%) is the one that reads.

**Width floor: an extrapolation, and its own test point refutes it.** The name count comes from continuing a fitted line past its last measured arm; priced at the unseen k=0.30 the line predicted +1.037pp and the arm's own cells said +0.780pp -- gap 0.257pp against a 0.216pp tolerance, so the read-back face publishes REFUTED. Read the width as an extrapolation with no support at that distance, not as a measurement.

**Today (2026-12-01 bar): HOLD: 6 bars until the next decision point** (last grid decision 2026-11-11).

Realised 60d book vol 8.8% -> risk scale 0.91, cash slot 9.1%.

| code | name | sleeve | weight | target (CNY) | executable (CNY) | 100-share lots |
|---|---|---|---|---|---|---|
| 510760 | 上证指数ETF国泰 | equity | 7.6% | 75,782 | 75,684 | 59500 |
| 512040 | 价值ETF富国 | equity | 7.6% | 75,782 | 75,756 | 63500 |
| 159655 | 标普500ETF华夏 | equity | 7.6% | 75,782 | 75,761 | 39500 |
| 513690 | 港股红利ETF博时 | equity | 7.6% | 75,782 | 75,733 | 67800 |
| 159519 | 港股国企ETF国泰 | equity | 7.6% | 75,782 | 75,702 | 44400 |
| 513650 | 标普500ETF南方 | equity | 7.6% | 75,782 | 75,596 | 39600 |
| 510210 | 上证指数ETF富国 | equity | 7.6% | 75,782 | 75,715 | 79700 |
| 562060 | 标普A股红利ETF华宝 | equity | 7.6% | 75,782 | 75,766 | 123800 |
| 513630 | 港股低波红利ETF摩根 | equity | 7.6% | 75,782 | 75,626 | 48200 |
| 159207 | 高股息ETF广发 | equity | 7.6% | 75,782 | 75,763 | 63400 |
| 511180 | 可转债ETF海富通 | convertible | 7.6% | 75,782 | 75,663 | 6700 |
| 513500 | 标普500ETF博时 | equity | 7.6% | 75,782 | 75,557 | 29700 |
| cash | - | money | 9.1% | 90,616 | 91,678 | - |

**Which column is money.** A weight times capital is the sizing INTENT; only whole 100-share lots can be placed. So the executable column can only spend 908,322 of the 909,384 target book, and the desk keeps 1,062 (0.11% NAV) in cash that the risk scale never asked for -- that residue is the price of lot granularity, not a position. Place the executable column. Until r1342 this card printed the target column as if it were the order, which is why the ticket disagreed with it by 0.13% NAV (E201); the two faces now reconcile to the yuan.

## Whose CAGR is this?

The top three contributors are 159937 黄金ETF博时 7.6%, 159934 黄金ETF易方达 7.5%, 518800 黄金ETF国泰 7.4% of a 9.5%/yr book (their share of the gross return sum is 22.6%, HHI 0.02 across 191 names held). Delete those 3 names from the universe and the book's CAGR drops 2.23pp against this card, so the ranking is not only those names. Delete the whole commodity sleeve (41 ETFs) and the book's CAGR drops 3.90pp while the drawdown goes 10.9pp deeper -- the paying leg is also the cushion.

Read the headline above as the return of a book built like this, not as the return of the ranking rule alone. See results/etf_book_concentration.json.

## Does the commodity sleeve need a gate of its own?

No sleeve-level gate earns adoption: switching the sleeve off on trend 25%, vol 30%, drawdown 17% of the decision grid is no better than switching it off on the same number of untimed decisions, so a gate here would buy a shorter holding period, not a signal. The closest arm is the vol gate: +0.79pp of drawdown against the frozen 1.0pp bar, and it does beat its own placebo by +6.35pp -- which is why it is named as the re-test candidate on new data, not re-thresholded here. Verdict NO_GATE.

| gate | sleeve switched off | CAGR vs card | max drawdown vs card | verdict |
|---|---|---|---|---|
| trend | 21/84 decisions (25.0%) | -0.49pp | -3.27pp | NO_GATE |
| vol | 25/84 decisions (29.8%) | -0.05pp | +0.79pp | NO_GATE |
| drawdown | 14/84 decisions (16.7%) | -0.26pp | -1.44pp | NO_GATE |

A positive drawdown delta is a *shallower* drawdown than this card's; the dose column is how much of the decision grid the gate kept the sleeve out of, and each arm is compared against its own placebo of the same dose.

Closest arm: the vol gate improves the drawdown by +0.79pp (frozen bar 1.0pp) and beats its dose-matched placebo by +6.35pp on the same measure, so it is the only arm not explained by holding less sleeve -- it missed the bar and is therefore NOT adopted; re-test it on new data, do not move the bar.

The placebo arm matters: switching a sleeve off a fixed share of decisions changes the exposure and the timing at once, so only the arm that beats its own untimed placebo is evidence of a signal rather than of a shorter holding period. See K:\Fluxgroup\FluxGroup\quant\bigmoney\results\etf_book_sleeve_gate.json.

## What the rotation is worth

Against a static mix of this book's own class exposure -- no scoring, no rotation, same grid, same cost rule, same 8% overlay -- the book returns 9.5%/yr vs 3.1%/yr (+6.4pp), worst drawdown -11.8% vs -22.9%, carrying 10.5x the static arm's turnover. That is the number the machinery has to beat to justify trading at all. See results/etf_book_passive_mix.json.

The same test outside the regime this card was published on -- the 193 ETFs that already existed before 2020, priced 2015-2019, same engine, same grid, same cost rule, same overlay on both arms: the book returns 5.1%/yr vs 2.9%/yr for the static mix (+2.2pp), against +4.4pp on those SAME 193 names over 2020+. Read the two together: the premium survives the period change, so the machinery is not what the pre-2020 window was missing.

## The 2015-2019 reconciliation

This card states two things about 2015-2019 that look like a contradiction: the caveat below reports -8.9pp of excess (-5.0%/yr absolute) before 2020, while the rotation section above reports a premium on that same window. They are different cells, and the ladder between them is measured, not argued: from the caveat's cell (all classes, 5 names, no sizing rule) to this book's cell, holding the window and the fill rule fixed, the CAGR moves +10.1pp in total (+5.8pp from dropping the bond/money sleeve, -0.1pp from widening the book to 12 names, +4.4pp from adding the 8% sizing rule). Both ends reproduce their published number within 0.5pp. See results/etf_book_window_decomp.json.

So the pre-2020 failure belongs to the bond-inclusive, unsized cell (-5.0%/yr) and not to the ranking: with the same sizing rule on both arms the ranking still pays before 2020, just less than it pays after. What the ladder does NOT say is that the ranking works without the sizing rule -- on this window it does not.

## What is left after the four betas

Regressed on the four exposures an account could hold instead of this book (gold / Nasdaq-100 QDII / CSI300 / treasury bond, same execution basis, same cost), the book's daily returns leave an intercept of **+5.9%/yr with t=2.01** and R2=0.44, as of 2026-11-30. The equal-weight four-ETF basket itself returns 9.3%/yr at Sharpe 0.91 and worst drawdown -15.2%, against the book's 9.5%/yr, Sharpe 0.98 and -11.3%.

The single arm that out-earns the book is gold (11.7%/yr) at a -39.5% drawdown -- the comparison has to be printed next to the return or it reads as a verdict. See results/etf_book_spanning.json.

The staggered 6+6 book (same universe, score, execution and cost; second sleeve offset half a rebalance period) leaves **+6.7%/yr at t=2.36** (IS t=1.24 / OOS t=2.35) with residual vol 7.3%, against the single sleeve's +5.9%/yr at t=2.01 and 7.6%.

## Does any of it survive outside 2020-2026?

The same regression, run on the 193 ETFs that already existed before the boom, over 2015-01-01..2019-12-31 (a window this card's configuration was never fitted in, control delta 0.13pp against the published pre-2020 cell):

| arm | CAGR | Sharpe | maxDD | intercept | t | R2 |
|---|---|---|---|---|---|---|
| single sleeve | 5.1% | 0.70 | -16.7% | +2.0%/yr | 1.04 | 0.70 |
| staggered 6+6 | 4.3% | 0.57 | -17.6% | +1.0%/yr | 0.48 | 0.68 |
| equal-weight four ETFs | 8.6% | 0.97 | -13.0% | - | - | - |

**Neither arm clears a t of 2 outside 2020-2026** (single t=1.04, staggered t=0.48; the out-of-sample half prints t=-0.39 and t=-0.77, i.e. no intercept there at all). Read it as: the published intercept is a property of the boom window and the panel that grew in it, not yet a property of the rule -- the pre-2020 cross-section is small and survival-filtered, so this is one honest negative, not a demolition. It is, however, the reason not to scale size on the 9-10% headline.

In that window a static equal-weight basket of the same four ETFs returned 8.6%/yr at Sharpe 0.97 against the book's 5.1%/yr at 0.70 (-3.5pp), so the negative is not merely a failed t-test -- the rotation cost money there. See results/etf_book_spanning_pre2020.json.

## Does the book trade on noise?

The book holds 12 names and re-decides every 20 bars, so its score only has to separate the 12th name from the 13th. Over 84 decisions that gap is a median of 0.022 standard deviations of the bar's own cross-section, and 86.9% of decisions sit inside 0.10 sd -- **the cut line is, literally, a coin flip at the margin**.

The trades are not. Of the 590 executed pairs (a name leaving, a name entering) the median score gap is 0.97 sd and only 2.7% sit inside 0.10 sd. Read the two lines together: the ranking is noisy exactly where it costs nothing, and decisive where it costs 10.0 bp a side.

Priced the other way: a buffer that only displaces an incumbent when the challenger beats it by k*sd, run through the same engine on the same grid (k=0/k=0.05/k=0.1/k=0.2/k=0.35/k=0.5, 10.0 bp/side, control arm 9.48% vs 9.48% published = +0.00pp):

| buffer | turnover/decision | CAGR | Sharpe | maxDD |
|---|---|---|---|---|
| k=0 | 0.929 | 9.48% | 0.98 | -11.3% |
| k=0.05 | 0.891 | 9.44% | 0.98 | -11.6% |
| k=0.1 | 0.878 | 9.56% | 0.99 | -12.7% |
| k=0.2 | 0.837 | 9.60% | 1.00 | -12.5% |
| k=0.35 | 0.766 | 9.48% | 0.98 | -12.3% |
| k=0.5 | 0.706 | 9.75% | 1.01 | -13.4% |

No arm improves all four numbers together: turnover falls 0.929 -> 0.706 only by giving up return or depth, so there is nothing here to adopt.

- exploratory: no preregistration, no verdict, no ledger booking
- MEASURED (results/etf_book_buffer_adoption.json): that path-dependence test was run on 60 cells -- verdict REJECT. Read the arms above as one decision sequence, not an edge.

## Is the universe a result, or an inheritance?

Every name this card may buy cleared a single cut -- median 20-day turnover >= **20M** -- and that cut was never swept inside this book, so nothing on this page said whether it is measured or inherited. Priced with the same panel, the same ranking and the same grid, moving only that number:

| gate | CAGR | Sharpe | max drawdown | median names admitted | turnover / decision | vs shipped |
|---|---|---|---|---|---|---|
| 5M | 8.39% | 0.87 | -16.44% | 462 | 0.95 | +0.24 pp |
| 10M | 8.39% | 0.87 | -16.44% | 366 | 0.95 | +0.24 pp |
| 20M | 8.15% | 0.85 | -16.64% | 261 | 0.95 | +0.00 pp |
| 50M | 7.88% | 0.83 | -21.07% | 153 | 0.86 | -0.27 pp |
| 100M | 8.13% | 0.84 | -21.71% | 93 | 0.77 | -0.02 pp |
| 200M | 4.53% | 0.49 | -26.07% | 55 | 0.68 | -3.62 pp |

**On return this cut is flat**: half or double the threshold moves the declared CAGR by at most **0.27 pp** (best arm +0.24 pp, tolerance 1.0 pp), so the shipped 20M is not carrying the return.

**On capacity it is load-bearing**: the same knob moves the median number of names the book is allowed to hold from **462** to **55** (8.4 times). Read the gate as the source of this book's capacity, not of its return -- a thicker book spreads the same money over more names, which changes what one position can be, not the expected edge.

> Evidence: `results/etf_book_entry_gate.json` -- evidence cutoff 2026-11-30, panel last bar 2026-11-30. The 20M arm must reproduce this card's published declared cell (0.000 pp off, tolerance 0.25 pp) or this section refuses to answer.

## What has already been asked about these numbers

| case | question we already asked | state | best arm | best pp/yr | admissible arms |
|---|---|---|---|---|---|
| E25 | can the one-bar price be earned back by a causal rule | IRRECOVERABLE | `smooth_k2` | +0.31 | 0 |
| E26 | is anything visible between the close and the fill worth that price | NO_GAP_EDGE | `excl_upgap_q80` | +0.44 | 0 |
| E27 | does slicing the rebalance over k opens buy anything | NO_SLICING_EDGE | `k5` | +0.06 | 0 |

**Research arc: all three asks were priced and none paid.** E25 IRRECOVERABLE (+0.31pp best arm `smooth_k2`), E26 NO_GAP_EDGE (+0.44pp best arm `excl_upgap_q80`), E27 NO_SLICING_EDGE (+0.06pp best arm `k5`). So the gap between the printed number and the tradable one is not recoverable by smoothing the score, not visible in the overnight gap, and not saved by slicing the fill over k opens. This is not a claim that no lever exists -- it is the narrower, earned claim that these three do not pay, and that a fourth question has to come from somewhere other than this rule's own mechanics.

All three were priced on evidence cutoff 2026-11-30; the preregs are the files named in the table above, frozen before each run.

## How bad can the drawdown be?

The drawdown column above is one ordering of the trading days. Bootstrapping the book's own return path (blocks 1/5/10/20/40/60/120/250 bars, 2000 resamples) puts the 5th-percentile drawdown between **-24.8% and -18.9%** and the median between -14.8% and -12.9% -- a spread of 5.9pp produced by the block length alone, i.e. by how long the ruler remembers dependence.

| block (bars) | maxDD p5 | maxDD p50 | share worse than -20% | point maxDD pctile |
|---|---|---|---|---|
| 1 | -24.82% | -14.76% | 16.1% | 82.0 |
| 5 | -24.46% | -14.71% | 17.1% | 82.5 |
| 10 | -22.87% | -14.06% | 11.5% | 78.0 |
| 20 | -20.48% | -12.88% | 6.4% | 69.0 |
| 40 | -21.19% | -13.06% | 7.1% | 70.8 |
| 60 | -21.73% | -13.46% | 8.8% | 72.0 |
| 120 | -22.23% | -13.67% | 8.9% | 74.0 |
| 250 | -18.90% | -12.99% | 2.9% | 75.3 |

Read the card's own -11.3% as the median of that ruler, not its tail: size the position against the p5 column, which is 13.5pp worse than the headline at the widest block.

> Band priced on the **2026-11-30** bar from results/etf_book_bootstrap/BLOCKS-2026-11-30.json. A tail quoted without its block is a sentence without its parameter (E248).

**⚠ 这根回撤带比表格旧（stale）：带站在 2026-11-30，表格站在 2026-12-01。** 带宽没有吃到最近这段行情，所以 p5 那一列只会比真实更窄——不要把窄当成安全。

## Caveats

- THE DRAWDOWN LINE ABOVE IS A MEDIAN, NOT A TAIL: it is priced on one ordering of the trading days. Bootstrapping this book's own return path at blocks 1/5/10/20/40/60/120/250 (the block is a free parameter) puts the 5th-percentile drawdown between -24.8% and -18.9% and the share of resamples worse than -20% between 2.9% and 17.1%. Size against the p5 column. See results/etf_book_bootstrap/BLOCKS-2026-11-30.json (band priced on the 2026-11-30 bar, older than this card's 2026-12-01 -- stale, its tail can only be too narrow).
- THE SIX FACTOR DIRECTIONS WERE CHOSEN WITH HINDSIGHT: every published number here uses a fixed sign block, and those signs are exactly this panel's full-sample IC signs (6 of 6 factors match). Re-priced with signs estimated only from already-realised windows, the same engine returns -10.71%/yr (Sharpe -0.40) against +6.08%/yr (+0.65) for the fixed signs -- and reversing the trailing sign does not recover it (-0.85%/yr). Read the headline as the size of a period, not the size of a rule. See results/etf_sign_pit.json.
- ONE REGIME, NOT A VERIFIED EDGE: on the 223 ETFs that existed before 2020, priced 2015-2019 (a window this card never covered) the same engine returned -4.97%/yr against +4.05%/yr equal weight = -9.02pp excess, worse in 6 of 6 grid cells, random-score p=0.99. The published CAGR is the 2020+ regime, not a property of the factors. That cell is bond-inclusive, 5 names wide and has no sizing rule; 'The 2015-2019 reconciliation' below prices what each of those differences is worth. See results/etf_book_pre2020.json.
- THE COMMODITY SLEEVE IS MOSTLY METAL BETA WITH A MODEST RANKING OVERLAY: it produced 30.1% of gross return; the same engine restricted to the 41 commodity ETFs returned +16.31%/yr against +11.45%/yr for holding those names equally (+4.86pp), and the deepest-turnover commodity name (518880) returned +13.91%/yr passively, i.e. the book beat holding the metal by +2.40pp. Read the sleeve as commodity/gold exposure plus a small selection add-on, not a commodity ranking that pays. See results/etf_book_commodity_split.json.
- ETF pool is today's listed set: survivorship inflates the equity sleeve.
- 2020-2023 contributes ~5.8%/yr; most of the return sits in 2024+.
- The vol target only de-levers; it is a drawdown tool, not an edge. Priced on the draw tail (paired bootstrap, 2000 resamples, blocks 5/20/60/120/250): the median drawdown gain is +6.04pp but only 21% of it survives at the worst 1% of histories (+1.26pp), bought with -4.61pp of median CAGR -- mostly a middle-path tool.
- Delivered vol is not the label: target 8% -> delivered 10.2% over the full window (1.27x). The label is a per-hold risk target, so an 8% label annualises near 10% once hold-level vol dispersion is priced in -- a definition gap, not a sizing bug (research/ETF_VOL_CALIBRATION.md).
- The window table is the as-coded arm (rank on bar d, paid open bar d); the declared next-open fill is priced beside it in execution_basis -- read that one when sizing a position.
- Order sheet is research output, not an investment recommendation.
- The sheet is the book decided at book_decided_at, not a re-ranking of the latest bar: the engine only re-decides every 20 bars, so an off-grid ranking would trade names the book never held.
