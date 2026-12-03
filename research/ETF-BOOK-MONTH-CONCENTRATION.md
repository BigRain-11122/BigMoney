# ETF book — does the year's money come from the calendar or from three months?

**Face:** `results/etf_book_month_concentration.json` · **Script:** `scripts/etf_book_month_concentration.py`
**Window:** 2020-01-02 → 2026-12-03 (1,650 bars, 82 whole months + 2 truncated edge months)
**Arm:** n12 / R20 / 10bp per side / 8% vol target, decide at close *t* → fill at open *t+1*

## Why this question

Every published number on this book is a property of a six-year path. A reader who starts
following it today buys whatever months come next, not the path. If most of the printed
return arrived in three months, the honest description is "a bet on those months repeating",
not "a 9%/yr rule". This face measures that directly, as arithmetic on the engine's own
equity curve — no re-ranking, no name dropped, no second strategy.

## Readings

| item | value |
|---|---|
| whole months in window | 82 (first/last month truncated, excluded) |
| months that earned | 49 / 82 = **59.8%** |
| median month | **+0.58%** |
| worst month | **−3.12%** |
| best month | **+10.75%** |
| three best months | 2025-08, 2022-11, 2020-07 |
| their share of all positive months | **21.2%** |
| full-window CAGR / Sharpe / maxDD | **9.73% / 1.00 / −11.3%** |
| after setting those three months to zero | **6.19% / 0.69 / −11.8%** |
| share of CAGR kept | **64%** |
| rolling 12-month windows negative | 7 / 82 = **8.5%** (worst −6.6%, median +7.9%, best +47.3%) |

Identity leg: re-compounding all 82 months reproduces the engine's own total return,
gap = **7.5e-15**.

## Verdict

**`THE_MONEY_IS_SPREAD_OVER_THE_CALENDAR`** — the book earns in 60% of its months, no single
month carries more than a fifth of the positive total (top three together: 21.2%), and
removing the three best still leaves 6.2%/yr. A reader starting today is not depending on a
particular month repeating.

This is the complementary half of the pre-2020 face. `etf_book_pre2020.json` shows the same
engine lost −9.02pp/yr against equal weight in 2015-2019. Together the two say: **inside the
2020+ regime the return is calendar-broad, but the regime itself is the bet.** Calendar
spread does not repair a regime that stops working.

## Limits (stated, not repaired)

1. **One regime, one calendar.** 82 months are all 2020+. Month spread is a property of this
   window; it is not evidence that the next 82 months look like these.
2. **This face does not price execution basis.** The arm here is the vol-target arm as coded
   (9.73%/yr); the card's declared tradable arm is 8.27%/yr (`execution_basis` face owns that
   gap, 1.33pp). Nothing here changes that.
3. **Month boundaries are a free parameter.** The frozen criterion (top-3 leave-out, 50% line,
   55% positive-month line) was fixed before the first run; shifting month boundaries by a few
   days moves the top-3 identities, not the conclusion (see the `identical months` and
   `one giant month dominates` selftest legs, which the detector must pass in both directions).

## Reproduce

```
python scripts/etf_book_month_concentration.py run      # ~60s, writes the JSON face
python scripts/etf_book_month_concentration.py --check  # gate: criteria echoed, identity, verdict re-derived
python scripts/etf_book_month_concentration.py --selftest   # 9/9
```
