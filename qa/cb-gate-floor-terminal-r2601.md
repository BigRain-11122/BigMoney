# QA -- cb_gate_floor_terminal (round 2601 orphan, claimed at r2604, bm-c)

Face: `scripts/cb_gate_floor_terminal.py`
Result: `results/cb_gate_floor_terminal.json`
Card: `research/CB-GATE-FLOOR-TERMINAL.md`
Cutoff: 2026-12-07 | generated 2026-12-08T07:16:50 | claimed 2026-12-08T11:5x

## Why this card exists at all

r2601 built this face and then died before it reached HEAD. At the start of r2604:

- `fleet/round_reports-bm-c.md` has **no r2601 row** (the two lines mentioning
  "2601" are r1978 and r2602 referring back to it);
- all three artifacts are untracked in the working tree (`git ls-tree -r
  origin/main` returns nothing for the script, the result and the card);
- `qa/cb-gate-floor-terminal-r2601.md` did not exist.

That is the r2480 shape exactly: **a complete, self-verifying face living only in
the working tree**. Anyone cloning origin would not know it exists, and the next
round would rebuild it. So this card is an **independent re-run and claim**, not a
transcript of the author's claims: nothing below is copied from the card without
being re-read out of the JSON.

## What was re-run (not taken on trust)

- `selftest`: **18/18 PASS** (offline; drawdown path, first breach, untouched
  floor, cash compounding only after the kill bar, same-book placebo, two
  survivors is not an event, block length load-bearing, bootstrap stays in sample,
  deterministic seed, deeper hole dies first, `_summ` exact, cash loader divides
  percent, all-negative legs never pay, a broken control cannot print a win,
  positive median with minority win share is not a win, paying band reads 'pays',
  materiality gate, floor read as percent).
- `check`: **CHECK_OK** -- 3 bands x 26 floors (78 legs) re-derived, panel tail
  2026-12-07, verdict `NO_BAND_PAYS_FOR_ITSELF`.
- Panel object as stored: 814,125 rows / 1,066 codes / 2007-07-12 -> 2026-12-07 /
  4,717 bars on the equity axis / 18.72 years.
- Cash leg stored as **present**, mean **1.988%/yr** (`data/repo_daily/GC003.csv`).
- Negative controls re-read: N1 same-book placebo max deviation **0.0**; N2 iid
  kill-rate 0.289 vs block 0.697 (iid understates clustered drawdowns); N3 ok;
  N4 decomposition residual **6.98e-10 CNY**.

Everything matches the card. No discrepancy found between card text and JSON.

## The independent reading this card adds

The card prints the verdict and the best cell. Re-deriving the **whole 78-leg net
distribution** from `bands[*].bootstrap[*].net_cny_cash.median` says two things the
card does not spell out:

1. **The verdict is not a knife-edge on the ¥5,000 line.** 72 of 78 legs (92.3%)
   have a *negative* net median; only **4** are non-negative, and all four are in
   the same band (`refill_q = 0.70`). The largest is **¥2,249.8** -- the
   materiality line is **2.22x** the best cell. Lowering the line to ¥2,250 would
   flip exactly **one** cell, and that cell's win share is **52.2%** (a coin
   flip). So `NO_BAND_PAYS_FOR_ITSELF` does not depend on a generous threshold:
   there is no threshold above ¥2,250 under which more than one cell pays.

2. **The one paying cell is a negative-skew lottery, and the verdict is
   median-made.** For `refill_q 0.70 x 17pp`:

   | stat | value |
   |---|---|
   | net median | **+2,249.8** (0.22% of capital) |
   | net mean | **+326,261.7** (32.6% of capital) |
   | p05 | **-1,162,508.9** |
   | p25 | -181,664.3 |
   | p75 / p95 | +327,569.6 / +3,381,874.9 |
   | win / lose share | 52.2% / 47.7% |
   | kill rate empty -> band | **88.5% -> 69.3%** |
   | median years alive empty -> band | 4.58 -> 4.21 |

   Mean is **145x** median. The insurance clearly changes who survives (kill rate
   -19pp) but most of the value lands in the upper tail; the median path pays a
   small premium for nothing. A reader who takes "net median ¥2,250, not worth it"
   as "the band does not work" is answering *"what usually happens"* when the
   account's real question is *"how bad is the 5% tail"* -- and the answer there is
   **-116% of the premium**.

Both statements are consistent with the stored verdict: the face explicitly says
it prices accounts whose floor is a **hard mandate** (exit means stop), and it
refuses to become a parameter recommendation. The gap is presentation, not
arithmetic.

## What this does NOT claim

1. **Not a floor recommendation.** No cell becomes a rule, no ledger row, no SEED.
   A floor belongs to the account, not the strategy (r2289 family).
2. **Not a distribution of the future.** The block bootstrap reorders the realised
   return sequence (costs travel with it); it answers "does this survive a
   different ordering", not "what will happen".
3. **Not a claim that the band beats the empty band.** arm A (sizing allowed)
   already showed the band never wins (`SIZING_NEVER_PREFERS_THE_BAND`); this face
   prices only the hard-mandate account.
4. **The ¥5,000 materiality line is a self-set 0.5%-of-capital convention**, not
   calibrated to any external standard. Stated here so the verdict is read as
   "at 0.5% of capital" -- the ratio work above shows the conclusion does not
   hinge on it.
5. **Cash leg is one local file** (`GC003`, 1.988%/yr mean). Swap the repo rate and
   the IDLE/CASH gap moves; the verdict is CASH-only by design.

## Next step this card leaves open (not done here)

`reading.best_cell` prints `net_median_cny` and `win_share` only. Since the whole
point of the cell is that mean and median disagree by 145x, the face should print
`net_mean_cny` and `p05_cny` beside the median -- otherwise the one cell the card
names is the one place a reader is most likely to mistake a median for an
expectation. Left for the next round rather than editing the face at claim time.

## Verification commands

```
python scripts/cb_gate_floor_terminal.py selftest   # 18/18 PASS, rc0
python scripts/cb_gate_floor_terminal.py check      # CHECK_OK, rc0
```
