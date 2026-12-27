# ETF book -- production candidate, order sheet (holdings decided 2026-12-09, priced 2026-12-25)

Config: 12 names of a 1565-instrument bond-free pool, rebalance every 20 bars, 10 bp/side, 8% vol target (de-lever only).

| window | CAGR | Sharpe | max drawdown | realised vol | target |
|---|---|---|---|---|---|
| 2020-01 onwards -- as coded | 9.5% | 0.99 | -11.3% | 10.1% | 8% (1.27x) |
| 2020-01 onwards -- declared fill (close t -> open t+1) | 8.2% | 0.86 | -16.6% | 10.2% | 8% (1.27x) |
| 2020-2023 -- as coded | 4.2% | 0.48 | -11.3% | 9.9% | 8% (1.24x) |
| 2024 onwards -- as coded | 17.2% | 1.64 | -10.3% | 10.4% | 8% (1.30x) |

**This card is the research basket, not today's ticket.** It ranks 12 names under the vol rule; the ticket priced on the 2026-12-25 bar buys **5 of the same names** under the beta rule at k=0.4021 (-1.39pp/yr apart on the same panel). Size from the ticket and read this card as the rule behind it -- results/etf_book_order/latest.json.

Row 1 is the engine as coded (score off bar d's close, paid bar d's *open*); row 2 is the same rule with the score held one bar back -- the fill this card declares. Size off row 2.

**Execution basis: the as-coded row is the arm this book cannot actually trade.** It ranks on bar d's close and is paid bar d's *open* -- a price set before the information it ranks on. The fill the card itself declares (*decide at close t, fill at open t+1*) earns **8.24%/yr, Sharpe 0.86, max drawdown -16.6%**, i.e. 1.30pp/yr below the printed cell; size positions off the declared arm and read the printed one as an upper bound the desk cannot reach.

**Vol label vs delivered risk: target 8% -> delivered 10.1% over the full window (1.27x).** The overlay only de-levers, so a sleeve sized on its own backward vol can run hotter than 8%; read the risk column, not the label.


**Feed: current** -- priced on the 2026-12-25 bar; the official calendar expects 2026-12-25 (lag 0 official day(s)).

**Price basis:** 本面的数字算在**已修复**的面板上：**169 处**单日超过 35% 的报价翻转（份额变动被读成暴跌，涉及 159 只票）在任何测量之前都已抹平为 0% 日（`etf_equity_alpha.repair_flips`）。本面板 1676 列。修与不修的差额已单独立面：results/etf_book_flip_contamination.json。

**Panel digest:** `5b1f09d324cdaa32` (5310 bars x 1676 symbols, 2005-02-23->2026-12-25, covers close/open/amount) -- the executable sheet and the forward ledger print the same fingerprint only when all three priced one panel, on the same blocks.

**Priced day: DIFFERENT_DAYS** -- card 2026-12-25 / ticket 2026-12-25 / page 2026-12-18 (compared at 2026-12-27 12:39:00); priced on different bars: card 2026-12-25 / ticket 2026-12-25 / page 2026-12-18. A reader comparing numbers across these papers is comparing two different books, so read the lagging one only as history.

**Family coherence: MIXED_WORLDS** -- 11 faces priced 2 different panels (5b1f09d3, 6ff63f26): per-cell deltas across worlds are world differences, not rule effects.
7 of 10 arms priced the card's own panel and keep their labels (buffer_k02, buffer_k05, buffer_k10, buffer_k20, buffer_k40, cost0, cost05); the 3 withheld one(s) still price another panel (buffer_k05_cost20, cost20, cost40), so their verdicts are not part of this reading.

**Label null: 96.3% REJECT** -- the same rule called an effect-free panel REJECT in that share of 20000 trials, so a published REJECT carries almost no information; the rare branch (NOT-SEPARABLE 3.7%, ADOPT 0.0%) is the one that reads.

The null was simulated on 2026-12-11; these arm faces price 2026-12-25 -- do not read the frequency as today's.

**Width floor: an extrapolation, and its own test point refutes it.** The name count comes from continuing a fitted line past its last measured arm; priced at the unseen k=0.30 the line predicted +0.470pp and the arm's own cells said +0.787pp -- gap 0.317pp against a 0.174pp tolerance, so the read-back face publishes REFUTED. Read the width as an extrapolation with no support at that distance, not as a measurement.

**Today (2026-12-25 bar): HOLD: 8 bars until the next decision point** (last grid decision 2026-12-09).

Realised 60d book vol 9.5% -> risk scale 0.84, cash slot 15.7%.

| code | name | sleeve | weight | target (CNY) | executable (CNY) | 100-share lots |
|---|---|---|---|---|---|---|
| 512040 | 价值ETF富国 | equity | 7.0% | 70,232 | 70,148 | 56800 |
| 159209 | 红利质量ETF招商 | equity | 7.0% | 70,232 | 70,214 | 63600 |
| 510100 | 上证50ETF易方达 | equity | 7.0% | 70,232 | 70,197 | 24700 |
| 159207 | 高股息ETF广发 | equity | 7.0% | 70,232 | 70,162 | 56400 |
| 159758 | 红利质量ETF华夏 | equity | 7.0% | 70,232 | 70,159 | 70300 |
| 562060 | 标普A股红利ETF华宝 | equity | 7.0% | 70,232 | 70,184 | 110700 |
| 159569 | 港股红利低波ETF景顺 | equity | 7.0% | 70,232 | 70,137 | 51800 |
| 515300 | 300红利低波ETF嘉实 | equity | 7.0% | 70,232 | 70,195 | 51200 |
| 561580 | 央企红利ETF华泰柏瑞 | equity | 7.0% | 70,232 | 70,209 | 53800 |
| 159549 | 红利低波ETF天弘 | equity | 7.0% | 70,232 | 70,192 | 55400 |
| 513500 | 标普500ETF博时 | equity | 7.0% | 70,232 | 70,028 | 26800 |
| 159697 | 石油ETF鹏华 | equity | 7.0% | 70,232 | 70,110 | 57000 |
| cash | - | money | 15.7% | 157,216 | 158,065 | - |

**Which column is money.** A weight times capital is the sizing INTENT; only whole 100-share lots can be placed. So the executable column can only spend 841,935 of the 842,784 target book, and the desk keeps 849 (0.08% NAV) in cash that the risk scale never asked for -- that residue is the price of lot granularity, not a position. Place the executable column. Until r1342 this card printed the target column as if it were the order, which is why the ticket disagreed with it by 0.13% NAV (E201); the two faces now reconcile to the yuan.

## Whose CAGR is this?

The top three contributors are 159937 黄金ETF博时 7.5%, 159934 黄金ETF易方达 7.4%, 518800 黄金ETF国泰 7.3% of a 9.5%/yr book (their share of the gross return sum is 22.3%, HHI 0.02 across 195 names held). Delete those 3 names from the universe and the book's CAGR drops 2.22pp against this card, so the ranking is not only those names. Delete the whole commodity sleeve (42 ETFs) and the book's CAGR drops 3.87pp while the drawdown goes 10.9pp deeper -- the paying leg is also the cushion.

Read the headline above as the return of a book built like this, not as the return of the ranking rule alone. See results/etf_book_concentration.json.

## Does the commodity sleeve need a gate of its own?

No sleeve-level gate earns adoption: switching the sleeve off on trend 26%, vol 29%, drawdown 18% of the decision grid is no better than switching it off on the same number of untimed decisions, so a gate here would buy a shorter holding period, not a signal. The closest arm is the vol gate: +0.79pp of drawdown against the frozen 1.0pp bar, and it does beat its own placebo by +2.03pp -- which is why it is named as the re-test candidate on new data, not re-thresholded here. Verdict NO_GATE.

| gate | sleeve switched off | CAGR vs card | max drawdown vs card | verdict |
|---|---|---|---|---|
| trend | 22/85 decisions (25.9%) | -0.49pp | -3.27pp | NO_GATE |
| vol | 25/85 decisions (29.4%) | -0.05pp | +0.79pp | NO_GATE |
| drawdown | 15/85 decisions (17.6%) | -0.26pp | -1.44pp | NO_GATE |

A positive drawdown delta is a *shallower* drawdown than this card's; the dose column is how much of the decision grid the gate kept the sleeve out of, and each arm is compared against its own placebo of the same dose.

Closest arm: the vol gate improves the drawdown by +0.79pp (frozen bar 1.0pp) and beats its dose-matched placebo by +2.03pp on the same measure, so it is the only arm not explained by holding less sleeve -- it missed the bar and is therefore NOT adopted; re-test it on new data, do not move the bar.

The placebo arm matters: switching a sleeve off a fixed share of decisions changes the exposure and the timing at once, so only the arm that beats its own untimed placebo is evidence of a signal rather than of a shorter holding period. See K:\Fluxgroup\FluxGroup\quant\bigmoney\results\etf_book_sleeve_gate.json.

## What the rotation is worth

Against a static mix of this book's own class exposure -- no scoring, no rotation, same grid, same cost rule, same 8% overlay -- the book returns 9.5%/yr vs 3.1%/yr (+6.4pp), worst drawdown -11.8% vs -22.9%, carrying 10.5x the static arm's turnover. That is the number the machinery has to beat to justify trading at all. See results/etf_book_passive_mix.json.

The same test outside the regime this card was published on -- the 193 ETFs that already existed before 2020, priced 2015-2019, same engine, same grid, same cost rule, same overlay on both arms: the book returns 5.1%/yr vs 2.9%/yr for the static mix (+2.2pp), against +4.4pp on those SAME 193 names over 2020+. Read the two together: the premium survives the period change, so the machinery is not what the pre-2020 window was missing.

## The 2015-2019 reconciliation

This card states two things about 2015-2019 that look like a contradiction: the caveat below reports -8.9pp of excess (-5.0%/yr absolute) before 2020, while the rotation section above reports a premium on that same window. They are different cells, and the ladder between them is measured, not argued: from the caveat's cell (all classes, 5 names, no sizing rule) to this book's cell, holding the window and the fill rule fixed, the CAGR moves +10.1pp in total (+5.8pp from dropping the bond/money sleeve, -0.1pp from widening the book to 12 names, +4.4pp from adding the 8% sizing rule). Both ends reproduce their published number within 0.5pp. See results/etf_book_window_decomp.json.

So the pre-2020 failure belongs to the bond-inclusive, unsized cell (-5.0%/yr) and not to the ranking: with the same sizing rule on both arms the ranking still pays before 2020, just less than it pays after. What the ladder does NOT say is that the ranking works without the sizing rule -- on this window it does not.

## What is left after the four betas

Regressed on the four exposures an account could hold instead of this book (gold / Nasdaq-100 QDII / CSI300 / treasury bond, same execution basis, same cost), the book's daily returns leave an intercept of **+6.2%/yr with t=2.09** and R2=0.44, as of 2026-12-25. The equal-weight four-ETF basket itself returns 9.3%/yr at Sharpe 0.90 and worst drawdown -15.2%, against the book's 9.5%/yr, Sharpe 0.99 and -11.3%.

The single arm that out-earns the book is gold (11.5%/yr) at a -39.5% drawdown -- the comparison has to be printed next to the return or it reads as a verdict. See results/etf_book_spanning.json.

The staggered 6+6 book (same universe, score, execution and cost; second sleeve offset half a rebalance period) leaves **+6.9%/yr at t=2.44** (IS t=1.24 / OOS t=2.44) with residual vol 7.3%, against the single sleeve's +6.2%/yr at t=2.09 and 7.6%.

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

The book holds 12 names and re-decides every 20 bars, so its score only has to separate the 12th name from the 13th. Over 85 decisions that gap is a median of 0.022 standard deviations of the bar's own cross-section, and 87.1% of decisions sit inside 0.10 sd -- **the cut line is, literally, a coin flip at the margin**.

The trades are not. Of the 597 executed pairs (a name leaving, a name entering) the median score gap is 0.96 sd and only 2.9% sit inside 0.10 sd. Read the two lines together: the ranking is noisy exactly where it costs nothing, and decisive where it costs 10.0 bp a side.

Priced the other way: a buffer that only displaces an incumbent when the challenger beats it by k*sd, run through the same engine on the same grid (k=0/k=0.05/k=0.1/k=0.2/k=0.35/k=0.5, 10.0 bp/side, control arm 9.54% vs 9.54% published = +0.00pp):

| buffer | turnover/decision | CAGR | Sharpe | maxDD |
|---|---|---|---|---|
| k=0 | 0.932 | 9.54% | 0.99 | -11.3% |
| k=0.05 | 0.893 | 9.47% | 0.99 | -11.6% |
| k=0.1 | 0.880 | 9.58% | 1.00 | -12.7% |
| k=0.2 | 0.837 | 9.57% | 1.00 | -12.5% |
| k=0.35 | 0.762 | 9.66% | 1.00 | -12.3% |
| k=0.5 | 0.704 | 9.87% | 1.02 | -13.4% |

No arm improves all four numbers together: turnover falls 0.932 -> 0.704 only by giving up return or depth, so there is nothing here to adopt.

- exploratory: no preregistration, no verdict, no ledger booking
- MEASURED (results/etf_book_buffer_adoption.json): that path-dependence test was run on 60 cells -- verdict COST_KNOB_ONLY. Read the arms above as one decision sequence, not an edge.

## Is the universe a result, or an inheritance?

Every name this card may buy cleared a single cut -- median 20-day turnover >= **20M** -- and that cut was never swept inside this book, so nothing on this page said whether it is measured or inherited. Priced with the same panel, the same ranking and the same grid, moving only that number:

| gate | CAGR | Sharpe | max drawdown | median names admitted | turnover / decision | vs shipped |
|---|---|---|---|---|---|---|
| 5M | 8.48% | 0.88 | -16.44% | 463 | 0.95 | +0.24 pp |
| 10M | 8.48% | 0.88 | -16.44% | 368 | 0.95 | +0.24 pp |
| 20M | 8.24% | 0.86 | -16.64% | 262 | 0.95 | +0.00 pp |
| 50M | 7.91% | 0.83 | -21.07% | 154 | 0.87 | -0.33 pp |
| 100M | 8.13% | 0.85 | -21.71% | 94 | 0.78 | -0.11 pp |
| 200M | 4.67% | 0.50 | -26.07% | 55 | 0.68 | -3.57 pp |

**On return this cut is flat**: half or double the threshold moves the declared CAGR by at most **0.33 pp** (best arm +0.24 pp, tolerance 1.0 pp), so the shipped 20M is not carrying the return.

**On capacity it is load-bearing**: the same knob moves the median number of names the book is allowed to hold from **463** to **55** (8.4 times). Read the gate as the source of this book's capacity, not of its return -- a thicker book spreads the same money over more names, which changes what one position can be, not the expected edge.

> Evidence: `results/etf_book_entry_gate.json` -- evidence cutoff 2026-12-25, panel last bar 2026-12-25. The 20M arm must reproduce this card's published declared cell (0.000 pp off, tolerance 0.25 pp) or this section refuses to answer.

## What has already been asked about these numbers

| case | question we already asked | state | best arm | best pp/yr | admissible arms |
|---|---|---|---|---|---|
| E25 | can the one-bar price be earned back by a causal rule | IRRECOVERABLE | `smooth_k2` | +0.28 | 0 |
| E26 | is anything visible between the close and the fill worth that price | NO_GAP_EDGE | `excl_upgap_q80` | +0.50 | 0 |
| E27 | does slicing the rebalance over k opens buy anything | NO_SLICING_EDGE | `k5` | +0.01 | 0 |

**Research arc: all three asks were priced and none paid.** E25 IRRECOVERABLE (+0.28pp best arm `smooth_k2`), E26 NO_GAP_EDGE (+0.50pp best arm `excl_upgap_q80`), E27 NO_SLICING_EDGE (+0.01pp best arm `k5`). So the gap between the printed number and the tradable one is not recoverable by smoothing the score, not visible in the overnight gap, and not saved by slicing the fill over k opens. This is not a claim that no lever exists -- it is the narrower, earned claim that these three do not pay, and that a fourth question has to come from somewhere other than this rule's own mechanics.

All three were priced on evidence cutoff 2026-12-25; the preregs are the files named in the table above, frozen before each run.

## How bad can the drawdown be?

The drawdown column above is one ordering of the trading days. Bootstrapping the book's own return path (blocks 1/5/10/20/40/60/120/250 bars, 2000 resamples) puts the 5th-percentile drawdown between **-24.7% and -18.0%** and the median between -14.6% and -12.4% -- a spread of 6.8pp produced by the block length alone, i.e. by how long the ruler remembers dependence.

| block (bars) | maxDD p5 | maxDD p50 | share worse than -20% | point maxDD pctile |
|---|---|---|---|---|
| 1 | -24.71% | -14.60% | 14.9% | 81.3 |
| 5 | -24.28% | -14.51% | 15.9% | 81.3 |
| 10 | -23.77% | -13.91% | 11.5% | 77.9 |
| 20 | -20.49% | -12.93% | 6.0% | 70.0 |
| 40 | -20.06% | -12.53% | 5.1% | 65.1 |
| 60 | -20.07% | -12.68% | 5.2% | 66.8 |
| 120 | -20.78% | -13.02% | 6.4% | 71.2 |
| 250 | -17.96% | -12.45% | 2.1% | 73.0 |

Read the card's own -11.3% as the median of that ruler, not its tail: size the position against the p5 column, which is 13.4pp worse than the headline at the widest block.

> Band priced on the **2026-12-25** bar from results/etf_book_bootstrap/BLOCKS-2026-12-25.json. A tail quoted without its block is a sentence without its parameter (E248).

## Caveats

- THE DRAWDOWN LINE ABOVE IS A MEDIAN, NOT A TAIL: it is priced on one ordering of the trading days. Bootstrapping this book's own return path at blocks 1/5/10/20/40/60/120/250 (the block is a free parameter) puts the 5th-percentile drawdown between -24.7% and -18.0% and the share of resamples worse than -20% between 2.1% and 15.9%. Size against the p5 column. See results/etf_book_bootstrap/BLOCKS-2026-12-25.json.
- THE SIX FACTOR DIRECTIONS WERE CHOSEN WITH HINDSIGHT: every published number here uses a fixed sign block, and those signs are exactly this panel's full-sample IC signs (6 of 6 factors match). Re-priced with signs estimated only from already-realised windows, the same engine returns -10.70%/yr (Sharpe -0.41) against +5.95%/yr (+0.64) for the fixed signs -- and reversing the trailing sign does not recover it (-3.34%/yr). Read the headline as the size of a period, not the size of a rule. See results/etf_sign_pit.json.
- ONE REGIME, NOT A VERIFIED EDGE: on the 223 ETFs that existed before 2020, priced 2015-2019 (a window this card never covered) the same engine returned -4.97%/yr against +4.05%/yr equal weight = -9.02pp excess, worse in 6 of 6 grid cells, random-score p=0.99. The published CAGR is the 2020+ regime, not a property of the factors. That cell is bond-inclusive, 5 names wide and has no sizing rule; 'The 2015-2019 reconciliation' below prices what each of those differences is worth. See results/etf_book_pre2020.json.
- THE COMMODITY SLEEVE IS MOSTLY METAL BETA WITH A MODEST RANKING OVERLAY: it produced 30.1% of gross return; the same engine restricted to the 41 commodity ETFs returned +16.31%/yr against +11.45%/yr for holding those names equally (+4.86pp), and the deepest-turnover commodity name (518880) returned +13.91%/yr passively, i.e. the book beat holding the metal by +2.40pp. Read the sleeve as commodity/gold exposure plus a small selection add-on, not a commodity ranking that pays. See results/etf_book_commodity_split.json.
- ETF pool is today's listed set: survivorship inflates the equity sleeve.
- 2020-2023 contributes ~5.8%/yr; most of the return sits in 2024+.
- The vol target only de-levers; it is a drawdown tool, not an edge. Priced on the draw tail (paired bootstrap, 2000 resamples, blocks 5/20/60/120/250): the median drawdown gain is +6.04pp but only 21% of it survives at the worst 1% of histories (+1.26pp), bought with -4.61pp of median CAGR -- mostly a middle-path tool.
- Delivered vol is not the label: target 8% -> delivered 10.1% over the full window (1.27x). The label is a per-hold risk target, so an 8% label annualises near 10% once hold-level vol dispersion is priced in -- a definition gap, not a sizing bug (research/ETF_VOL_CALIBRATION.md).
- The window table is the as-coded arm (rank on bar d, paid open bar d); the declared next-open fill is priced beside it in execution_basis -- read that one when sizing a position.
- Order sheet is research output, not an investment recommendation.
- The sheet is the book decided at book_decided_at, not a re-ranking of the latest bar: the engine only re-decides every 20 bars, so an off-grid ranking would trade names the book never held.
