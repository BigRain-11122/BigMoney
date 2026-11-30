# QA — per-class cap policy arms (r2328, bm-c)

Round context: contention probe rc3 (`CONTENTION`, 3 hosts alive on this tree), so this round
landed **new files only** — no shared face was re-derived and the S6 chain / smoke / dualrun /
compute_audit legs were **not** run (r1907 same-tree-multi-host law).

## Deliverables

| file | kind |
|---|---|
| `scripts/etf_book_cap_policy_arms.py` | runnable script (run / check / write / selftest) |
| `results/etf_book_cap_policy_arms.json` | face |
| `results/_etf_book_cap_policy_decisions.json` | per-decision audit trail (3 arms × 84 bars) |
| `research/ETF_BOOK_CAP_POLICY_ARMS.md` | page (generated block) |
| `results/methodology_candidate_cap_policy.json` | two methodology cards (append owed) |

## Checks run

| check | result |
|---|---|
| `selftest` | **21/21** |
| `run` | rc0, 52.9 s, cutoff 2026-11-27, 1672 bars, 84 rebalances |
| `check` | rc0 — `3 arms, 84 decisions, 37 forced-defence bars, cutoff 2026-11-27 (anchor 2026-11-27), verdict CAP_ONLY_ON_RISK_ON_BETTER` |
| negative control (tamper `n_bars_cap_changed_list_on_defence` 37→36) | rc3 `CHECK FAILED: policy-difference count does not equal the forced-defence bar count` |
| restore from byte copy | rc0 again |
| parity vs r2258 (`etf_book_effective_bets`) | **CLAIMED** — 14/14 cells zero deviation at 6dp (plain↔A_published, cap-always↔B_cap2) |
| freshness anchor | daily lane `data/daily/510300.csv` tail = 2026-11-27 = face cutoff; unreadable anchor prints `UNMEASURABLE`, never OK |

## Readings (frozen tolerances 0.2 pp same-vol CAGR, 1.0 pp drawdown)

| arm | cagr | vol | sharpe | maxdd | worst year | turnover | same-vol cagr (k) |
|---|---|---|---|---|---|---|---|
| A_plain | 9.28% | 10.37% | 0.943 | -12.54% | -0.94% | 1.260 | 9.28% (1.00x) |
| B_cap_always | 7.75% | 7.76% | 1.039 | -9.74% | -3.83% | 1.264 | 10.34% (1.34x) |
| C_cap_risk_on | 7.80% | 7.56% | 1.071 | -9.74% | -4.09% | 1.245 | 10.69% (1.37x) |

Census: 37/84 rebalances (44.0%) had a fully defensive uncapped book; the always-cap changed
the list on **all 37**, forcing mean turnover 0.61 of the book (22.40 book turns over 6.9 y).
The two policies differ on exactly those 37 bars (70/84 decisions differ from plain under
always-cap, 33/84 under risk-on-only). Unclassified slots: 0.

Sub-period same-vol: B−A +5.32 pp IS / +0.82 pp OOS; C−B +0.36 pp IS / +1.34 pp OOS.

## Not done this round (and why)

- S6 chain / smoke / dualrun / compute_audit — blocked by contention rc3 (shared faces).
- Chain leg + smoke leg for this face — same blocker; the face is an r1282 orphan until a
  non-contended window wires it.
- Append of the two methodology cards into `knowledge/METHODOLOGY_ASSETS.md` — shared face.
- Loop/watchdog LogonType P0 (InteractiveToken) — carried, needs admin elevation.
