# Adopting the per-class cap: the trade, not the setting

r2258 measured that capping the book at **two slots per asset class** is free at the book's
own volatility: on 6.9 years of the same engine, same costs, same execution, arm B
(cap 2) earned **+1.06 pp** CAGR at matched volatility, bought back **2.80 pp** of drawdown
and **+0.096** of Sharpe, while arm C (cap 1) was *worse* — so diversification has an
optimum, it is not "more is always better".

A reader who believes that reading then faces a question the page never answered: **what do
I actually have to trade, and what does it cost?** That is this page. It prints the two
tickets at the latest decision bar — the uncapped five slots the book holds, and the five
slots a cap of two per class would hold — the names that leave and enter, and the one-off
turnover priced at both rates that exist in this repo (the 8bp shelf rate and the 10bp rate
the production card configures).

## Why this is not a recommendation

Switching the production rule is a pre-registration plus a monthly-窗口 decision, not an
edit to a face. What this page does is make the *price of the first step* visible, and it
refuses to quote the historical average at the trade:

- the historical reading is an average over 6.9 years and 84 rebalances;
- the trade in front of a holder today is **one bar**;
- when those two disagree — for example when the uncapped book is 100% defensive and the
  cap can only be reached by buying back into risk — the page says so in words instead of
  printing "+1.06 pp" next to the order list.

## The selector is asserted, not assumed

Every name here comes from `etf_book_effective_bets.make_select` — the r2258 face's own
selector, imported rather than re-implemented. If that selector had drifted from the one
that produced the published reading, the names would be meaningless, so the page carries a
parity leg: at the r2258 face's own `current_book.date`, this face's uncapped selector must
reproduce that face's published class counts. The verdict is printed either way —
`CLAIMED` when they match, `NOT CLAIMED` plus the reason when they do not.

`run` also records the schedule it used, so a reader can check that the "latest decision
bar" is the book's real one and not an artefact of a different rebalance calendar.

## Reproduction

```
python scripts/etf_book_cap_switch_ticket.py selftest   # 8 offline legs
python scripts/etf_book_cap_switch_ticket.py run        # derive (imports r2258's selector)
python scripts/etf_book_cap_switch_ticket.py check      # re-verify the published face
```

`check` re-derives the turnover from the diff, asserts both tickets are the configured size,
asserts the cap actually holds on the capped list, and fails on a hand-edited digit rather
than passing.

<!-- BEGIN GENERATED (scripts/etf_book_cap_switch_ticket.py run) -->
Decision bar **2026-11-11** (book cutoff 2026-11-27), n5 / r20, cap = 2 per class. Both lists come from the same score row through r2258's own selector.

| | uncapped (what the book holds) | capped at 2 per class |
|---|---|---|
| names | 511160 511580 159650 159651 511360 | 511160 511580 511360 511880 510760 |
| classes | bond bond bond bond money | bond bond money money equity |
| leaves | -- | 159650 159651 |
| enters | -- | 511880 510760 |

**One-off switch**: 2 slot(s) change, turnover **0.80** of the book, cost **¥64.00 per ¥100k** at the shelf rate (8bp) and **¥80.00 per ¥100k** at the delivered rate (10bp) the production card configures.

The switch buys the r2258 reading (free diversification: +1.06pp CAGR, -2.80pp drawdown at equal volatility) and pays the line above once. Every later rebalance pays only the extra turnover the cap creates, which r2258 measured as ~0.005 of annual turnover.

**Read this before calling it free**: at this bar the uncapped book is 100% defensive (bond bond bond bond money). The cap cannot be applied without leaving that defence -- it deletes defensive slots and buys one money fund and one equity fund. r2258's free-diversification reading is an average over 6.9 years; this trade is the single bar in front of a holder. They are not the same object, and the page says so rather than quoting the average at the trade.

**Parity with the published selector**: CLAIMED (r2258 `current_book` 2026-11-11: {'bond': 4, 'money': 1}; this face at that bar: {'bond': 4, 'money': 1}).
<!-- END GENERATED -->
