# QA · S6 链 2876 切片 r2896b（腿 426–454，29 腿全 rc0）（r2897）

- machine: `bm-c` · round 2897 · dept 数据/工程
- transcript：`results/_s6chain_r2896b.out.txt`（分离切片，15:14:50 起，15:22:37 收，467s，rc0=29，remaining=127）
- 下一片（分离）：`results/_s6chain_r2897a.out.txt`（pythonw `Tools/run_chain_detached.py`，wrapper pid 22516，15:23 起；轮末腿 459 etf_book_entry_lag）
- 链状态：轮前 `done=425 腿（414 rc0 + 11 red）`（余 156）→ 轮后 `done=454 腿（443 rc0 + 11 red）`（余 **127 腿**）
- 本片：29 腿 / 467s / 29 rc0 / 0 非零

## 腿 426–454

| 腿 | 耗时 | rc | 读数 |
|---|---:|---:|---|
| 426 `cash_vehicle_write` | 1.4s | 0 | 写 `results/etf_book_cash_vehicle.json` |
| 427 `cash_vehicle` | 0.8s | 0 | 18/18 PASS |
| 428 `vt_ladder` | 9.3s | 0 | REFRESH_NOOP @2026-12-25 |
| 429 `vt_ladder_check` | 0.9s | 0 | CHECK_OK · rungs=7 · LADDER_HAS_RUNG |
| 430 `vt_phases` | 8.8s | 0 | NO-OP（panel 未动） |
| 431 `vt_phases_check` | 0.9s | 0 | CHECK_OK · books=7 · NO_RUNG_SURVIVES |
| 432 `weight_provenance_write` | 8.6s | 0 | REFRESH_NOOP @2026-12-25 |
| 433 `weight_provenance` | 1.0s | 0 | 11/11 |
| 434 `admission_eta_write` | 54.2s | 0 | 写 `results/etf_book_admission_eta.json` |
| 435 `admission_eta` | 0.9s | 0 | identity_ok=True · max|d|=0.0 · books=3 |
| 436 `ruler_election_write` | 0.8s | 0 | 写 `results/etf_book_admission_ruler_election.json` |
| 437 `ruler_election` | 0.9s | 0 | elected years_for_half · witness REFUSE |
| 438 `refusal_caliber_adoption_write` | 0.8s | 0 | ADOPT · books=6 · cells=22 · identity_max=0.0 |
| 439 `refusal_caliber_adoption` | 0.8s | 0 | check OK：verdict=ADOPT derived from 5 conditions |
| 440 `vol_target_gate` | 223.9s | 0 | check OK + refresh（rc=0，126.4s） |
| 441 `beta_paths_write` | 10.1s | 0 | REFRESH_NOOP @2026-12-25 |
| 442 `beta_paths` | 0.1s | 0 | CHECK UNDECIDABLE · 窗差 -5.04pp |
| 443 `sizing_prereg_write` | 10.3s | 0 | REFRESH_NOOP @2026-12-25 |
| 444 `sizing_prereg` | 0.1s | 0 | CHECK PREREG_PINNED @2026-12-25 |
| 445 `ladderdropcarrier` | 1.0s | 0 | 读数入 `results/e43_tilt_4member/` |
| 446 `reviewwindowcross` | 4.0s | 0 | 写 `results/reviewwindow_cross/REVIEWWINDOWCROSS-20261225.json` |
| 447 `card_ledger_guard` | 0.2s | 0 | CLEAN · head=656 tree=656 · lost=[] |
| 448 `reviewwindowfloor` | 5.6s | 0 | 写 `results/reviewwindow_floor/REVIEWWINDOWFLOOR-20261225.json` |
| 449 `premium_percentile` | 0.2s | 0 | OK · 5 legs · 6589 observations |
| 450 `premium_persistence_write` | 1.6s | 0 | 写 `results/etf_premium/PREMIUM-PERSISTENCE.json` |
| 451 `premium_persistence` | 0.1s | 0 | CHECK_OK · TODAYS_PREMIUM_IS_A_CONVENTION |
| 452 `premium_forward_write` | 3.2s | 0 | 写 `results/etf_premium/PREMIUM-FORWARD.json` |
| 453 `premium_forward` | 3.0s | 0 | sample 3600c87ce854 (5 legs) 在账 · changed_from_previous=True |
| 454 `premium_subscription_write` | 113.2s | 0 | 写 `results/etf_premium/PREMIUM-SUBSCRIPTION.md` |

## 在飞（轮末）

- 分离切片 `pythonw Tools/run_chain_detached.py results/_s6chain_r2897a.out.txt 2876 40 420`（wrapper pid 22516）轮末跑到腿 459 etf_book_entry_lag（455–459 已 3 腿 rc0）
- 全量冒烟 `pythonw Tools/run_smoke_detached.py results/_smoke_r2896.out.txt`（wrapper 16088 → child 12004，15:01:56 起）轮末 SMOKE_RUNNING 760/805 → 下轮先收终态
