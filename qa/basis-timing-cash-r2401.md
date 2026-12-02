# QA — basis timing cash leg (r2401, bm-c)

Task: price the half of the basis-timing book that was earning nothing, and ask whether
paying it changes any word already published.

## What was produced

- `scripts/paper_basis_timing_cash.py` — run / check / selftest
- `results/basis_timing_cash/CASH.json` — the face (evidence_cutoff 2026-12-02)
- `research/BASIS-TIMING-CASH.md` — the page (rendered block, byte-checked)

## Delivery checklist

| item | evidence | state |
|---|---|---|
| question stated and one number asked for | docstring "Why this exists"; one verdict on the face, one word per product | PASS |
| reading rules frozen before the numbers | P_LINE/FEE_BP_PARK/DAYS_PER_YEAR constants; accrual formula printed in `cash_leg.accrual` | PASS |
| every printed figure is generated, none retyped | page block rendered by `_block(face)`; `check()` compares it byte for byte | PASS |
| the identity the face rests on is asserted | no-cash engine must still reproduce `paper_basis_timing_net.replay` (`identity_max_resid`), same `curve_stats`/`words` imported from `basis_timing_control` | PASS |
| mechanism claim carries a null | weight-shift null 1..250 sessions **re-run on the cash engine** (interest depends on the weight path, so the old p-value would answer a different question) | PASS |
| negative controls actually run | selftest T9a-T9d (all four word branches reachable), T10 (repo cannot rescue a losing book), T11 (rate lookup never forward-reads), T12/T12b (hand-edited face and page -> non-zero rc), T12c (missing face says STALE, not a silent pass); **live** run: `cash_worth_pp 1.34 -> 1.35` gives `CHECK FAILED rc1`, restored gives `OK rc0` | PASS |
| zero-total controls | T1 (zero rate + zero fee == published engine exactly), T1b (zero rate still pays the park fee — parking is never free), T4 (always-on earns nothing), T5 (first row has no prior position) | PASS |
| weekend arithmetic | T3: a Friday park is paid for three calendar days, not one | PASS |
| no shared face touched | writes only `results/basis_timing_cash/` and `research/BASIS-TIMING-CASH.md` (CONTENTION round: new files only) | PASS |
| no network, no heavy compute | reads repo panel + two in-repo price panels; run ≈ 2 s | PASS |
| honest boundary printed | page: upper bound (no transfer friction, no margin buffer, no tax, no slippage); forward-filled repo days counted on the face | PASS |

## Numbers this round added (idle ~50%, GC001 mean 2.38% for IF/IC/IH, 1.81% for IM)

| | IF | IC | IH | IM |
|---|---:|---:|---:|---:|
| timing, no cash | 6.20% | 3.05% | 5.07% | 1.01% |
| timing, with repo on idle | 7.54% | 4.36% | 6.39% | 1.79% |
| cash worth (timing) | +1.34pp | +1.31pp | +1.32pp | +0.78pp |
| same-average-exposure, no cash | 1.48% | 1.04% | 1.42% | -0.29% |
| same-average-exposure, with repo | 2.62% | 2.18% | 2.55% | 0.46% |
| cash worth (control) | +1.14pp | +1.14pp | +1.13pp | +0.75pp |
| asymmetry (timing − control) | +0.20pp | +0.17pp | +0.19pp | +0.03pp |
| shift p, no cash -> with cash | 0.072 -> 0.008 | 0.556 -> 0.412 | 0.160 -> 0.056 | 0.624 -> 0.564 |
| word | ALIGNED (same) | NOT_DIST (same) | NOT_DIST -> **ALIGNED** | NOT_DIST (same) |

## What the reader is supposed to take away

1. The idle half is real money at this book's cadence: ~1.3pp/yr on three legs, 0.78pp on IM.
   Half-a-position held for nine years is not a rounding error.
2. It does **not** change which arm is better: the control holds the same average weight, so
   it collects nearly the same interest (asymmetry ≤ 0.20pp/yr on every leg).
3. What it does change is how far each word sits from its line. IH crosses
   `NOT_DISTINGUISHABLE -> TIMING_ALIGNED` at p=0.056, which is **0.044 from the 0.10 line**
   and is flagged `crossing_is_borderline` on the face and on the page. With four highly
   correlated legs and one crossing this close, this is a line movement, not a finding —
   it must not be reported as "cash makes IH work".
4. IC and IM stay indistinguishable even after the cash leg (p 0.41 / 0.56), so r2399's
   reading of the published GO stands unchanged for those two.

## Not done (as is)

- Not wired into the S6 chain and not into the CEO page: this round had
  `repo_write_contention` rc=3 CONTENTION (peer host writing shared faces), so per r1907
  only new files were landed.
- Full smoke suite not run (same reason; the chain is re-deriving faces).
- No tax, no transfer friction, no margin buffer modelled — the number is an upper bound.
- No decision: whether IH's word may be promoted, and whether the published IC/IM GO is
  downgraded, remain GM/council calls with r2399 + r2400 + this face as evidence.

## Method card (for `knowledge/METHODOLOGY_ASSETS.md`, deferred: shared face under CONTENTION)

A book that leaves half its capital idle is priced by two different questions, and they move
in opposite directions: *how much money does the idle half make* (large, ~1.3pp/yr here) and
*does that change the ranking of the arms* (tiny, ≤0.2pp, because the control holds the same
average weight). Print both. The second one can still flip a word — but only because the
p-value is a tail count against a ~2pp-wide null, so read a crossing within 0.05 of the line
as a line movement and say so on the face rather than in a footnote.
