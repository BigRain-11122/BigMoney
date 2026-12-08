# ETF book: one year, or seven? (leave-one-year-out)

Question: the book prints **11.37% CAGR** over 6.93 years, and 2025 alone printed **+43.0%**.
If 2025 had not happened, would the book still be worth running?

Method (exact arithmetic, no re-simulation):
* Calendar-year returns come from `results/etf_book_tearsheet.json` (the same table the
  year-concentration and year-gate faces read). Year spans are the actual day counts between
  `first_bar`, each year boundary and `evidence_cutoff`, denominated in 365.25-day years.
* Drop one year, re-compound, re-annualise over the remaining span. The identity
  `(1+cagr)^Σyears == Π(1+r_y)` is asserted in the selftest; a single year is one link.
* Verdict rule pinned before reading the numbers: **RECORD_RESTS_ON_ONE_YEAR** when dropping
  the best year leaves CAGR below 50% of the full CAGR, else **RECORD_SPREAD_ACROSS_YEARS**.
* One stress arm keeps the sample length: the best year is replaced by the *median* of the
  other years ("what if the best year had been an ordinary one").

Result (`results/etf_book_year_leave_one_out.json`):

| reading | value |
|---|---|
| years compound to | **11.3623%** vs headline 11.3700% (tie, −0.0077pp) |
| best year | 2025 = +43.01% |
| CAGR without 2025 | **6.76%** |
| what 2025 carries | **4.60pp** of CAGR |
| 2025 replaced by the median year (+6.59%) | **6.74%** CAGR |
| book vs equal-weight ETF, year by year | **7 of 7** book wins |
| verdict | **RECORD_SPREAD_ACROSS_YEARS** |

Read together:
1. The 50% line is 5.68pp; even with 2025 deleted the book keeps 6.76pp — the record does not
   rest on one year. But **40% of the headline CAGR is the 2025 vintage**, so any plan that
   assumes 2025 repeats is assuming the tail, not the mean.
2. The stress arm barely differs from the delete arm (6.74% vs 6.76%): the median year of this
   book (+6.59%) is close to what it earns once the tail is removed — i.e. the ordinary year is
   worth ~6.6-6.8%, and the tail is the extra.
3. The edge is present in **both directions**: the book beat the equal-weight ETF in the three
   years the basket fell (2022 −7.22%, 2023 −3.60%, 2026 −11.95%) as well as in the up years —
   that is the property a "buy and hold the basket" plan does not have.

Ruler warning (deliberate, see r2517): the annual-observation Sharpe printed in the face
(0.897 on 7 yearly points) is **not** the daily Sharpe 1.121 and the two are never compared.
The face prints it only so nobody derives one from the other by eye.

## What this face does not say
* It does not re-simulate: every number is a re-reading of the published year table. If the
  engine's year table is wrong, this face is wrong in the same direction — the `check` ties it
  to the headline CAGR (0.05pp) so the two cannot drift apart silently.
* It does not price 2025's tail in yuan at a given account size; that is the year-concentration
  money face's job.
* Partial years (2020 starts 01-03, 2026 ends 12-08) are weighted by their true span; they are
  not annualised to a full year anywhere in the tables above.
