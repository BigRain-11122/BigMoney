# QA · S6 链 2876 切片 y：腿 366–368（3 腿，3 rc0）（r2895）

- machine: `bm-c` · round 2895 · dept 数据/工程
- transcript：`results/_s6chain_r2894y.out.txt`（分离切片，pythonw `Tools/run_chain_detached.py`，wrapper pid 5272 → child 15084，14:20:41 起，14:28:27 收，预算 420s / 付 465s）
- 下一片（分离）：`results/_s6chain_r2895a.out.txt`（wrapper pid 13260 → child 27304，14:30:26 起，40 腿 / 420s，轮末在飞）
- 链状态：轮前 `done=365 腿`（余 216）→ 本片后 `done=368 腿`（余 213）；轮末切片 a 已推进到腿 375（余 206）
- 本片：3 腿 / 465s / 3 rc0 / 0 非零

## 腿 366–368

| 腿 | 耗时 | rc | 读数 |
|---|---:|---:|---|
| 366 `premium_phases` | 361.4s | 0 | 4 相位全部为正：median **+6.62pp/yr**（min 5.33 / max 7.14 / floor 2.00）；verdict=`level: the premium is positive on 4/4 phases`，写 `results/etf_book_premium_phases.json` + `research/ETF_BOOK_PREMIUM_PHASES.md` |
| 367 `year_caliber` | 55.5s | 0 | check PASS：`primary=effective_years`；`net_top2_share` 在四条臂上 `MIXED_ACROSS_ARMS`（plain / cap_comm_1 / cap_comm_1_conv_1 = UNADJUDICABLE_CALIBER，cap_comm_2 = FAIL）→ 口径未标定，不改任何准入线 |
| 368 `half_year_provenance_write` | 47.9s | 0 | 写 `results/etf_book_half_year_provenance.json`：3 本书 × 3 方向（interleaved/late/one_year），每本书 `years_for_half_median`=2 |

## 红腿说明

本片无红腿。链上 10 条 resident red 不在本片（`lane_source_truth` / `astock_veto_coverage_noise` / `chain_contract_checkonly_audit` / `capital_two_legs_risk` / `etf_book_atlas_family` / `etf_book_phase_atlas_arms` / `etf_book_premium_leak_write` / `harvest_census` / `cut_gate_pass` / `t35_open_fill_verify`），下一片继续按序推进。

## 守护面（本轮实跑）

- `attrition_ledger_guard scan` CLEAN（4 账本，3 处历史缩行 healed；`results/_attrition_guard_scan.json`）
- `pool_dualrun_reconcile run` ZERO-DRIFT（751 条 · streak 51 · cutoff 2026-12-11T10:45）
- `compute_audit` rc0 FLAG:pool_starvation,supply_floor（cause=calendar，4 候选 refused / 3 UNADJUDICABLE_PHASE）
- `py_watermark probe` rc0 insufficient_history n=2（py 0.0%）
- `orphan_face_probe` orphans=0（py_faces 7 · resident 1）
- `repo_write_contention --lookback-min 45` rc0 CLEAN（单宿主）
- `orders_ack_scan` CLEAN（119 令 / 380 回执 / unacked=[]）
- `idle_trigger --worked` → idle_rounds 0 · agenda_starved false
- 集团 decisions / orders sha16 == 自持水位 → 零新决策行
