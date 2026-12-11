# QA r2792 bm-c — etf_book_no_trade_band

Face: `results/etf_book_no_trade_band.json` · tool `scripts/etf_book_no_trade_band.py`
Card: `research/ETF_BOOK_NO_TRADE_BAND.md`

## Charter checklist

| item | result | evidence |
|---|---|---|
| runnable tool with named subcommands | PASS | `run` / `selftest` / `check`; unknown word → rc2 before any write (CMDS whitelist, r2782) |
| offline selftest | **20/20** | hook semantics (slack0 = plain top-5, slack1 keeps rank 6, slack2 keeps rank 7, absent name dropped, keep capped at n_hold, deterministic ties, negative slack refused, short row refused), decision line closed at both ends (0.20 / 0.10pp / 0.25pp and their +ε), cost arithmetic fixture + linearity |
| check re-derives the verdict from the face | PASS | `CHECK OK arms=6 verdict=NO_TRADE_BAND_DOES_NOT_PAY cutoff=2026-12-11`; per-arm `turnover_cut` and `cagr_give_full_pp` re-derived from published fields, verdict re-computed |
| identity leg (hook plumbing moves nothing) | PASS | slack=0 vs `select_hook=None`: `max_abs_diff = 0.0` over the full curve, asserted in `run` (raises if moved) |
| frozen arms / frozen line before the run | PASS | declared in module constants, echoed into `prereg` in the face; no arm added or dropped after reading |
| evidence_cutoff top-level | PASS | `2026-12-11` |
| no engine / shared-code edit | PASS | uses `etf_robust_pf.open_to_open_equity(select_hook=...)`, the hook path the engine documents for hysteresis |
| money in the reading | PASS | turnover → pp/yr cost at the declared 10bp; CAGR forgone → CNY/yr at 1M; MDD printed per arm |
| claims match the numbers | PASS | 6 / 6 arms recomputed independently after the rounding fix (see self-catch below) |

## Two self-catches this round (recorded, not smoothed over)

1. **First selftest fixture was wrong, not the code.** L2 asserted that a hook given three
   incumbents returns those three — but the engine requires exactly `n_hold` names, so the
   hook must fill the remaining slots. Fixture rewritten to the correct shape
   (`[A,C,E,B,D]`) with the reasoning in the comment; a fixture that encoded the wrong
   contract would have hidden a real violation.
2. **`check` failed on my own face twice, both times a precision mismatch.** First the arm
   turnover was published at 4dp while the cut was computed from the unrounded value
   (drift ~1.3e-5 read as "does not derive"); then the baseline turnover was still 4dp while
   the arms were 6dp. Fix: publish baseline and arm turnover and the cut at 6dp and derive
   every printed cut from the published precision (r2708: read drift at the precision you
   publish). The check now passes with a 1e-5 tolerance that is two orders below the
   smallest real move in the face (0.044).

## Not done (honest)

- Chain leg and smoke leg **not registered** — both are shared-face writes and this round's
  contention probe returned rc3 (three hosts, 159 shared faces written before the round).
  Deferred to the first rc0 window; the face's own `check` is the standing proof until then.
- The 935-leg smoke suite was not re-run (r2412: adopt the 00:06 summary, do not start a
  second suite while a peer chain is alive).
- Bank card not flipped (shared face, same reason).
- The band was not tested on the CB dual-low book (different universe; would need the CB
  engine's own hook path, and the peer is actively writing in that family today).
