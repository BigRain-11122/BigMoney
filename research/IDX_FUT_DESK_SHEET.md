# the carry sleeve as a morning sheet

evidence cutoff: **2026-12-08** | source judgement: `results/idx_fut_carry_risk.json`

The judgement face says whether the sleeve is worth holding. It does not say
which contract, how many lots, or when it rolls. This sheet answers only that.

## what tomorrow's fill would be

| product | judgement | contract | close | OI share | notional/lot | margin/lot |
|---|---|---|---|---|---|---|
| IC | SLEEVE_CANDIDATE | IC2612 | 6328.6 | 100.00% | 1265720 | 151886 |
| IF | REFUSE | IF2612 | 3974.0 | 100.00% | 1192200 | 143064 |
| IM | SLEEVE_CANDIDATE | IM2612 | 5960.6 | 100.00% | 1192120 | 143054 |
| IH | REFUSE | IH2612 | 2803.4 | 100.00% | 841020 | 100922 |

Margin is the exchange minimum at 12%; a broker adds its own, which this host cannot measure. Notional and margin are per lot = price x multiplier (IF/IH 300, IC/IM 200).

## what a stated capital buys

Capital **1000000 CNY**. Five counts, because "how many lots" has five different answers depending on what the capital is supposed to survive: paid for in full, margin only, the product's own published max drawdown, the index's worst on record paid in cash, and the largest book that is never called at that worst.

| product | cash, no borrowing | margin only | after own max drawdown | after index worst drawdown | survives worst drawdown without a call |
|---|---|---|---|---|---|
| IC | 0 lots | 6 lots | 4 lots | 0 lots | 1 lots |
| IF | 0 lots | 6 lots | 4 lots | 0 lots | 1 lots |
| IM | 0 lots | 6 lots | 4 lots | 0 lots | 1 lots |
| IH | 1 lots | 9 lots | 6 lots | 1 lots | 1 lots |

The **own max drawdown** column funds the hole this window
produced (a few percent, on a four-year futures series); the **index worst**
column funds the index's own worst historical drawdown (the per-product number
is printed in the call table below). They are not two estimates of one thing:
the first is a fact about the sample, the second is the size of the hole this
position can be asked to fund. The last column is never larger than the third
because a call arrives at the maintenance level, not at the initial one -- and
that difference is the only room this trade is actually given.

**IC, IF, IM** cannot be paid for in full even once at this account size (one lot's notional is larger than the stated capital), so every count in the last three columns is a margin position: the account borrows, and the borrowed part is exactly what a fall calls first.

## what the sleeve earns on the capital it needs behind it

Carry is measured on notional. Nobody holds a future on notional alone -- the
money that has to sit there is the maintenance level plus the fall it must
fund -- so the same carry buys a different return on the capital actually
committed, and the answer depends on which fall you prepare for.

| product | carry on notional | capital/lot for sample DD | return on it | capital/lot for index worst | return on it |
|---|---|---|---|---|---|
| IC | 8.84% | 166922 | 67.02% | 944526 | 11.84% |
| IF | 3.67% | 167207 | 26.19% | 888424 | 4.93% |
| IM | 10.31% | 150723 | 81.57% | 888858 | 13.83% |
| IH | 2.48% | 124732 | 16.74% | 627515 | 3.33% |

The sample column prepares for the hole this window produced (5.64% for IC); the index column prepares for the index's own worst (72.42%).
 A return computed on the smaller capital is not a better trade, it is the same
 trade with less money held against the day the larger number happens.

Read against the adopted book on the same source face (n=1678 bars, 10.32% vol, Sharpe 1.103, max drawdown -10.21%):

- the book compounds **11.46%/yr** and its worst drawdown is **-10.21%**;
- **IC** pays **11.84%/yr** on the capital that funds its index worst (944526), and that capital is the size of a 72.42% fall.
- **IF** pays **4.93%/yr** on the capital that funds its index worst (888424), and that capital is the size of a 72.30% fall.
- **IM** pays **13.83%/yr** on the capital that funds its index worst (888858), and that capital is the size of a 72.35% fall.
- **IH** pays **3.33%/yr** on the capital that funds its index worst (627515), and that capital is the size of a 72.41% fall.

A sleeve that pays the book's rate while requiring its holder to fund a
72.42% fall is not the same instrument at the same price; that comparison is the one this sheet refuses to make for the reader.

So the money question has one answer on this face: the best sleeve is
**IM** at 13.83%/yr against the book's 11.46%/yr (+2.37pp), and the 2.37pp is paid for by holding capital sized for a 72.35% fall rather than the book's 10.21% worst. A reader who wants the book's risk shape should not substitute this; a reader who will fund a 72.42% hole for +2.37pp is being quoted the whole price here, not a partial one.

## how far the index must fall before someone calls

| product | index worst DD on record | fall that calls the own-DD count | with +2pp maintenance | fall that calls the surviving count |
|---|---|---|---|---|
| IC | 72.42% | 4 lots → 12.8% | 10.8% | 1 lots → 77.2% |
| IF | 72.30% | 4 lots → 14.1% | 12.2% | 1 lots → 82.5% |
| IM | 72.35% | 4 lots → 14.1% | 12.2% | 1 lots → 82.5% |
| IH | 72.41% | 6 lots → 12.8% | 10.9% | 1 lots → >100% |

The fall column is not a scenario, it is arithmetic:

```
equity(f)   = capital - V*f          (a future is unfunded, so no interest)
required(f) = m * (1 - f) * V         (maintenance is a share of the marked value)
called when equity(f) < required(f) => f > (capital - m*V) / ((1-m)*V)
```

with m = 8% maintenance (an assumption, printed with the rest) and V = lots x notional. Every extra lot adds V, which costs more equity than it adds maintenance, so the distance shrinks as the book grows -- that is the whole reason a count can look affordable and still be called inside a recorded year.

Counts this table would call **inside the record**, i.e. the own-drawdown
count is not a position a broker lets you keep:

- **IC** — 4 lots are called after a 12.8% fall; the index has fallen 72.4% before.
- **IF** — 4 lots are called after a 14.1% fall; the index has fallen 72.3% before.
- **IM** — 4 lots are called after a 14.1% fall; the index has fallen 72.3% before.
- **IH** — 6 lots are called after a 12.8% fall; the index has fallen 72.4% before.

Two things this table does not model, both of which can only make the distance
shorter: the broker's surcharge (printed as the +2pp column, not as a guess at one number) and the fact that CFFEX may raise the maintenance level mid-crisis, which is exactly when the distance is being used.

## a ladder: what each account size holds, and what it earns

Two counts per account because they answer two different questions: the
cash column is a position that cannot be called, the margin column is the
one the exchange minimum buys and the rest of the capital absorbs the fall.
Returns are carry on notional at the published rate; idle cash earns nothing
here, and the repo rate on that cash is another host's panel.

| product | capital | cash lots | cash earns /yr | cash occupancy | margin lots | margin earns /yr |
|---|---|---|---|---|---|---|
| IC | 300000 | 0 | 0 | 0.0% | 1 | 111877 |
| IC | 1000000 | 0 | 0 | 0.0% | 6 | 671262 |
| IC | 3000000 | 2 | 223754 | 84.4% | 19 | 2125663 |
| IC | 10000000 | 7 | 783139 | 88.6% | 65 | 7272004 |
| IC | 50000000 | 39 | 4363203 | 98.7% | 329 | 36807530 |
| IF | 300000 | 0 | 0 | 0.0% | 2 | 87579 |
| IF | 1000000 | 0 | 0 | 0.0% | 6 | 262737 |
| IF | 3000000 | 2 | 87579 | 79.5% | 20 | 875790 |
| IF | 10000000 | 8 | 350316 | 95.4% | 69 | 3021476 |
| IF | 50000000 | 41 | 1795370 | 97.8% | 349 | 15282538 |
| IM | 300000 | 0 | 0 | 0.0% | 2 | 245887 |
| IM | 1000000 | 0 | 0 | 0.0% | 6 | 737660 |
| IM | 3000000 | 2 | 245887 | 79.5% | 20 | 2458867 |
| IM | 10000000 | 8 | 983547 | 95.4% | 69 | 8483090 |
| IM | 50000000 | 41 | 5040677 | 97.8% | 349 | 42907224 |
| IH | 300000 | 0 | 0 | 0.0% | 2 | 41748 |
| IH | 1000000 | 1 | 20874 | 84.1% | 9 | 187867 |
| IH | 3000000 | 3 | 62622 | 84.1% | 29 | 605349 |
| IH | 10000000 | 11 | 229615 | 92.5% | 99 | 2066538 |
| IH | 50000000 | 59 | 1231573 | 99.2% | 495 | 10332688 |

A zero in the cash column is not a small position: it means one lot costs
more than the whole account, and the margin column is what a leveraged
holder would be looking at -- the row that has a call distance attached.

## when it rolls, and what the published gap is

| product | last roll | td since | median interval | next roll ~td | gap after roll cost (floor / median) |
|---|---|---|---|---|---|
| IC | 2026-09-14 (IC2609→IC2612) | 54 | 20.5 td (n=62) | -34 | +9.04 / +6.76 pp |
| IF | 2026-09-11 (IF2609→IF2612) | 55 | 19.0 td (n=73) | -36 | +2.36 / +0.68 pp |
| IM | 2026-09-14 (IM2609→IM2612) | 54 | 59.0 td (n=22) | +5 | +9.28 / +7.86 pp |
| IH | 2026-09-14 (IH2609→IH2612) | 54 | 17.0 td (n=88) | -37 | ? / ? pp |

The next-roll column is an estimate off this book's own switch history, not a
calendar rule: the calendar rule was measured to catch half of the rolls while
also eating market days near expiry. A negative number means the central
interval has already elapsed -- read it against who is actually holding the book:

- **IC** is 34 td past its median interval, and the incumbent still holds 100.00% of the product's open interest (median over 62 switches, IQR [11.0, 58.0] td): the series is irregular, so this is not a deadline.
- **IF** is 36 td past its median interval, and the incumbent still holds 100.00% of the product's open interest (median over 73 switches, IQR [9.0, 42.0] td): the series is irregular, so this is not a deadline.
- **IH** is 37 td past its median interval, and the incumbent still holds 100.00% of the product's open interest (median over 88 switches, IQR [5.0, 26.0] td): the series is irregular, so this is not a deadline.

A missing gap is refused, not zero:

- **IH** — no ETF is mapped to this index, so there is no other leg to price

Known defects in the ETF leg behind each gap -- the gap still prints, but
this is what the source face had to repair to get there:

- **IC** — 1 share conversion(s) removed at the open (2015-04-15 x3.486); the level change is not a return
- **IM** — 1 share conversion(s) removed at the open (2022-09-05 x2.763); the level change is not a return

## the sentence this sheet is not allowed to say

Nothing here is adopted. Candidates: **IC, IM**. The readings behind them are in-sample, the margin is an assumption, and the roll cost is a band whose two ends are printed side by side because the estimator has no resolution below a few dozen ticks.

The call distance is arithmetic on those assumptions, not a record: this host has no broker statement, no CFFEX margin file and no margin-call history to fit, so it says what the stated rules imply, not what a broker did to anybody.

What the source face says, copied verbatim so it cannot drift here:

- **IC** — carry 12.04% at target risk, corr -0.042, blend Sharpe +0.329
- **IM** — carry 12.13% at target risk, corr -0.065, blend Sharpe +0.392

