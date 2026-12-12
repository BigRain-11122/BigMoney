# QA — r2797 bm-c: the young sleeve gets four chain legs and eight smoke legs

Face under audit: `Tools/s6_chain_bmc.py` LEGS, `smoke_test.py` script-leg tuple.
Driver question: **after four rounds that shipped it, is anything re-deriving the young
sleeve tomorrow?**

## 1. What was missing

r2793 (capacity) → r2794 (mix value) → r2795 (risk terms) → r2796 (ready-to-order sheet)
produced four faces, four results JSONs, four research cards and four QA cards. Scanning
`Tools/s6_chain_bmc.py` for `young_sleeve` before this round: **0 hits**. Scanning
`smoke_test.py`: **0 hits**. That is the r1282/r2480 shape exactly — a green face nobody
re-derives is a face that drifts while its card keeps printing.

## 2. What this round registered

Chain (`Tools/s6_chain_bmc.py`), inserted directly after the book the sleeve slices
(`update_cb_dual_low`, `cb_dual_low_credit_proxy_floor`), in dependency order:

| leg | check | refresh |
|---|---|---|
| `cb_dual_low_young_sleeve_ladder` | `check` 5.4s | `run` |
| `cb_dual_low_young_sleeve_mix` | `check` 2.2s | `run` |
| `cb_dual_low_young_sleeve_risk` | `check` 2.3s | `run` |
| `cb_dual_low_young_sleeve_sheet` | `check` 4.6s | `run` |

Order is not cosmetic: the ladder prices the sleeve, `mix` reads the book against it,
`risk` reads the ladder's arms, and `sheet` reads the ladder's published ceiling and
verdict (its own check refuses when `LADDER_JSON` is absent or stale).

Smoke (`smoke_test.py`), one `selftest` leg and one `check` leg per face, 8 legs total.

## 3. Evidence (live, this round)

Chain, `--only` over the four new legs, round 2797:

```
0 cb_dual_low_young_sleeve_ladder     5.4s [check] CHECK OK DIVERSIFICATION_IS_CHEAP cstar=60
0 cb_dual_low_young_sleeve_mix        2.2s [check] CHECK OK verdict=MIX_GAIN_IS_ARITHMETIC best_w=0.3 corr=0.5238
0 cb_dual_low_young_sleeve_risk       2.3s [check] CHECK OK
0 cb_dual_low_young_sleeve_sheet      4.6s [check] CHECK OK EXECUTABLE_IN_WALLET_BAND k=16 lo=11305 hi=143746086 ceiling=60 rot=+3/-3
```

Selftests (the smoke legs' first half), run standalone:

```
ladder  rc=0  selftest 19/19
mix     rc=0  selftest 17/17
risk    rc=0  selftest 0 fail / 27 legs
sheet   rc=0  selftest 27/27
```

Total marginal cost of the seven-leg batch above: 14.5s of chain wall time on a settled
bar day, zero network.

## 4. Why these are safe to sit on the chain

Every one of the four `check`s already speaks the two words the chain pays for:

* `STALE` when the face's `evidence_cutoff` is behind the panel's last bar, and
* a non-zero rc (`3`) on that same branch.

That was verified by reading the branch, not by assuming it: all four implement the
bar-day comparison first (ladder L~check: `face.get("evidence_cutoff") != cutoff` →
`STALE … return 3`; `sheet` additionally refuses a stale `LADDER_JSON`; `mix` compares
its own `evidence_cutoff` to `engine._load_panel()["date"].max()`; `risk` prints
`face cutoff=… panel cutoff=… -> fresh`).

## 5. Same-round red repair (six faces, all rc0)

`--only=capacity_ticket,ticket_band,etf_book_premium_leak_write,premium_leak,premium_choice_write,premium_choice,chain_contract_word_audit`

```
0 chain_contract_word_audit    28.4s … PERMANENT_REDS_PRESENT +refresh(rc=0,25.2s)
0 etf_book_premium_leak_write   1.4s … vs its own median: CNY 0; vs zero: CNY -191
0 capacity_ticket               1.1s TRADABLE_IN_EVERY_READ_SESSION
0 ticket_band                   1.3s BOTH_LINES_HOLD_AT_SIGNED
0 premium_leak                  0.1s CHECK_OK verdict=PARTIAL premium=CNY 190.88
0 premium_choice_write          1.2s SAME_INPUTS -- face left untouched (UNPRICED)
0 premium_choice                1.2s UNPRICED
```

Two faces were physically rewritten (`etf_book_premium_leak.json`,
`chain_contract_word_audit.json`); three were already on the right bar and the writers
said so instead of touching them (`SAME_INPUTS`). The remaining 81 smoke reds were **not**
chased this round — they belong to the full chain's refresh legs, which need a 20-30 min
window.

## 6. Self-caught

* The insertion script refuses on `ANCHOR_COUNT != 1`, copies a backup into `%TEMP%`, and
  rolls back on a compile failure. Both anchors were unique (1 each); both files compile.
* The first `--only` attempt used `premium_leak_write` and died with `unknown leg(s)` —
  the real names are `etf_book_premium_leak_write` / `premium_choice_write`. Recorded here
  because the leg-name list is 560 entries long and guessing is what makes a window burn.

## Verdict

`REGISTERED_AND_GREEN`. Four chain legs and eight smoke legs added; seven-leg live run all
rc0; two shared faces refreshed. Not done: the full chain, the full 935-leg smoke, and the
81 pre-existing reds.
