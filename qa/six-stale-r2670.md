# r2670 — six smoke reds, one cause: consumers left at the 12-08 bar

Round: 2670 (bm-c) · 2026-12-10 00:3x+08:00
Input transcript (adopted, not re-run — r2412): `results/_smoke_r2670.out.txt`,
started by the previous round, finished 00:37, `rc=1`, elapsed 1250.2 s,
**882/889 PASS, 6 FAIL, 1 UNVERIFIED**.

## What the six reds had in common

Every one of them said **STALE**, not "wrong". The 2026-12-09 bar was already on
disk and the ticket / book page had already been re-priced against it (r2669), so
each consumer face was still holding a reading it had priced on the 12-08
ticket — and each face's own `check` correctly refused to call that current.
A STALE red is not fixed by editing the face; it is fixed by letting the
producer run again. That is what this round did, in producer order.

## Re-derivation, face by face

| face | check before | action | after |
|---|---|---|---|
| `etf_book_entry_price` | exit 3 `STALE -- ticket moved: face prices TICKET-2026-12-08-card.json` | `run` | rc0 `ok:true` `ENTRY_PRICE_IS_THE_COMMISSION_FLOOR`, 8 rungs, one-lot floor 14,894 / clean entry 284,900, 12 legs |
| `etf_book_ticket_floor` | exit 1 `STALE` (published legs + floor no longer re-derive) | `run` | rc0 `TRADABLE_AT_1000000`, residual 0.0927 % NAV, `unfilled_names: []` |
| `etf_book_ticket_band` | exit 1 `STALE the newest ticket is ...TICKET-2026-12-09` | `run` | rc0 `BOTH_LINES_HOLD_AT_SIGNED`, impact 0.4046 %, largest capital where both hold 2,527,000 |
| `etf_book_capacity_ticket` | exit 1 `STALE face: one-lot floor re-derives to 4132.48` | `run` | rc0 `TRADABLE_IN_EVERY_READ_SESSION`, floor 4,132.48, 3 of 3 rungs tradable |
| `etf_book_day_delta` | exit 1 `check STALE: LIVE-BOOK-20261209.json moved since this face priced it` | `run` | rc0 `DATA_ADVANCED` — five readings moved *with* the bar (bars 1552→1553, oos cagr 12.07→11.95, oos sharpe 1.646→1.63, short bars 710→711, gap 4.48→4.42 pp) |
| `etf_book_promotion_provenance` | exit 2 `STALE results/etf_book_year_gate_vote.json bytes moved (e0a060b8fd76 -> bcdeeaff…)` | `run` | rc0 `CHECK_OK 7 promoted rows, 6 distinct things, 2 mechanisms` |

Plus the one line the summary counted separately:

| leg | state in transcript | action | after |
|---|---|---|---|
| `idx_fut_proxy_noise` | `UNVERIFIED_SNAPSHOT_MOVED` — panels moved (`afc5ccbe4b57..` → `00175cb80f64..`) | `run` | rc0 `PROXY_NOT_A_SUBSTITUTE`: daily noise 34.2 / 20.8 / 23.1 bp/day on IC / IF / IM; level readings drift with the proxy, entry-day readings agree 100 % after removing measured drift |

## Why "re-run it" is the right answer and not a cover-up

`DATA_ADVANCED` on `etf_book_day_delta` is the face's own statement that every
number that moved had the right to move (the panel advanced one bar). Had a
number moved while the bar did not, the same face would have printed
`RULER_MOVED` — which is the failure it exists to catch. So the re-run does not
erase a red, it distinguishes the legal red from the illegal one.

## Honest limits

1. The full 889-leg suite was **not** re-run this round (≈21 min); the six legs
   above are each face's own `check`, not the suite's own line.
2. The other 882 legs were already green in the adopted transcript and were not
   re-verified individually.
3. `etf_book_capacity_ticket` reads the gate face's own capitals; if that gate
   face moves again, this face reads STALE again by design — it is a consumer,
   not an independent ruler.
4. Nothing here touches the science: every verdict above is the face's own,
   unchanged by this round.
