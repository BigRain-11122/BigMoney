# The year gate answers a question about the window, so the window has to be in the answer

r2578 showed the frozen year gate's top-2-share check carries an `n` term (floor `2/n`):
the same book over the same years reads `CONDITIONAL` at four years and `ADMIT` at five.
That is enough to disqualify a single-cell quote, but it does not answer the decision
question that the supply calendar actually needs:

> would **any** defensible sample-length policy admit these books?

This round makes the window explicit and answers that question on the same 270 cells
r2578 already priced (no engine, no new data).

- face: `scripts/etf_book_year_gate_length_policy.py`
- receipt: `results/etf_book_year_gate_length_policy.json`
- input: `results/etf_book_phase_gate_horizon_grid.json` (42 entries x h∈{4,5,6} x 3 books,
  asof 2026-12-07T15:58:02+08:00, evidence cutoff 2026-12-04)

## Three policies, one line, fixed before the read

| policy | cells it reads | admits when |
|---|---|---|
| `S1_SINGLE_LONGEST` | 1 (earliest entry, longest horizon) | the gate says ADMIT on that one cell |
| `S2_GRID_H4_MAJORITY` | 42 (uniform length, h=4) | **more than half** admit |
| `S3_GRID_ALL_MAJORITY` | 270 (composition × length) | **more than half** admit |

Only `ADMIT` counts toward a majority. `CONDITIONAL` — the gate's own word for "one of
four checks failed" — is printed beside the share and never folded into it, because the
producer has already quoted exactly that word for this book
(`"CONDITIONAL via Y4_top2_share"`, `results/etf_book_admission_gap.json`).

## What the cells say

Every cell verdict is re-derived inside this face from the cell's own stored yearly
returns through `candidate_year_gate.year_checks` / `verdict` (imported, never retuned);
`check` re-runs all 270 and finds zero disagreements with the stored words.

| book | S1 (one cell) | S2 (h=4 majority) | S3 (all cells) | admit share h=4 | h=5 | h=6 | all |
|---|---|---|---|---|---|---|---|
| `nobond_vt08_adopted` | CONDITIONAL | REFUSE | REFUSE | 8/42 = 19.05% | 10/30 = 33.3% | 2/18 = 11.1% | 20/90 = 22.22% |
| `nobond_base` | CONDITIONAL | REFUSE | REFUSE | 2/42 = 4.76% | 9/30 = 30.0% | 1/18 = 5.6% | 12/90 = 13.33% |
| `nobond_vt08_floor_050` | **ADMIT** | REFUSE | REFUSE | 5/42 = 11.90% | 10/30 = 33.3% | 8/18 = 44.4% | 23/90 = 25.56% |

States: `SINGLE_ONLY_NOT_REFUSED`, `SINGLE_ONLY_NOT_REFUSED`, `SINGLE_ONLY_ADMITS`.

Four things fall out, and only the first is comfortable:

1. **No book admits under either majority policy.** The strongest book admits in 25.56% of
   cells, so the 50% line would have to drop below 26% before any verdict moved —
   the refusal is not an artefact of where the line was drawn. `line_headroom` prints
   both maxima so the reader can see that.
2. **The only single-cell ADMIT belongs to the wrong book.** It is `floor_050`, whose
   gross top-2 sits below the 0.70 line in every one of the five phases measured in r2576
   (worst phase 3.76pp below). A single-cell quote therefore does not just pick a lucky
   window; it picks the book the phase ruler already failed.
3. **"Cannot tell" is not the honest word here.** `nobond_vt08_adopted` and `nobond_base`
   read `CONDITIONAL` on the single cell and `REFUSE` on every majority — i.e. under every
   policy they fail to pass, which is a decision, not a shortage of evidence. The
   producer's calendar state `UNADJUDICABLE_PHASE` is the word for "wait for more data";
   more data cannot change a share that is 20% of the cells.
4. **The admit rate is not monotone in length** (19.0% → 33.3% → 11.1% for `adopted`).
   Adding a year does not simply relax or tighten the gate; it depends on *which* year is
   added. This is the same window-as-question defect r2578 named, seen from the other axis.

## What this changes, and what it deliberately does not

What it changes: the year gate's answer for this book family is now **"does not pass"**
under three independently chosen window policies, not "pending". That is a decision-grade
sentence and it can be quoted.

What it does **not** do: admit or refuse anything, rewrite `supply_candidates.json`,
`etf_book_admission_gap.json`, or any published verdict. This face measures.

The uncomfortable reading, stated plainly: the same family clears every other door it has
been put through — out-of-sample 15.2%/Sharpe 1.52, leave-one-factor-out all positive,
circular-shift null p=0.0 — and is refused here by a ruler whose floor is `2/n`. A gate
that refuses the entire family is a statement about the gate. Replacing that ruler (a
per-year excess over the book's own median, a rolling fixed-window top-2, or "worst rolling
12-month excess") needs its own prereg and is the natural next product; this round only
establishes that the family cannot be rescued by choosing a window.

## Verify

```
python scripts/etf_book_year_gate_length_policy.py selftest   # 9/9
python scripts/etf_book_year_gate_length_policy.py run        # 3 books, 270 cells
python scripts/etf_book_year_gate_length_policy.py check      # CHECK OK books=3 cells=270
```

`selftest` pins the two negative controls that matter: an evenly positive book must ADMIT
(the gate can say yes) and a one-dominant-year book must read CONDITIONAL (which is why
CONDITIONAL may never be counted as an admit). `check` re-derives every cell verdict and
rejects any receipt whose policy or state does not follow from the cells.

## Not done (honest)

- No new gate, no adoption, no change to any published verdict or calendar word.
- The three policies are a small, declared set; "majority" is a robustness count over
  overlapping cells on one panel, **not** a probability, and carries no p-value.
- Only one receipt is consumed (`asof 2026-12-07T15:58:02+08:00`); the grid starts at
  2020-01-01, so 2005-2019 is outside every cell.
- Not wired to the S6 chain or the smoke suite this round.
