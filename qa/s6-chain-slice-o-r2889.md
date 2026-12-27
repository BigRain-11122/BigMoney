# QA · S6 链 2876 切片 o：腿 235–236 两腿全绿（r2889）

- machine: `bm-c` · round 2889 · dept 数据/工程
- 切片产物：`results/_s6chain_r2889o.out.txt`（pythonw 分离，`results/_s6chain_progress.bm-c.jsonl` 追加 2 条 leg_done）
- 链状态：切片前 `done=234/581`（230 rc0 + 4 resident red）→ 切片后 `done=236/581`（232 rc0 + 4 resident red）；余 **345 腿**

## 切片实跑（2/2 rc0 · 607s）

| 腿 | 脚本 | 耗时 | 读数 |
|---|---|---|---|
| 235 | `etf_book_exposure_timing` | 272.1s | `CHECK OK`：`TIMING_SUBTRACTS`（timing −1.08pp，placebo 带 p05 −1.00 / p95 +1.40；去杠杆 −3.18pp）+ refresh 193.8s |
| 236 | `etf_book_exposure_ladder` | 334.8s | `CHECK OK`：`CONSTANT_LADDER_DOMINATES`（best fixed `const_0.70`，3/4 phases；production 0/28 cells 胜）+ refresh 258.0s |

## 本轮落地面（链自动重写 · cutoff 2026-12-25）

- `results/etf_book_exposure_timing.json`（1693 bars，85 decisions；production 9.13% / 0.959 / −12.59% vs full 13.39% / 0.938 / −15.62% vs constant 10.21% / 0.988 / −11.13%；placebo 20 臂 mean CAGR 10.25%）
- `research/ETF_BOOK_EXPOSURE_TIMING.md`
- `results/etf_book_exposure_ladder.json`（4 phases × 7 fixed fractions，28 cells；production_cell_wins=0）
- `research/ETF_BOOK_EXPOSURE_LADDER.md`

## 守卫与证据（本轮实跑）

- S0：`fleet/machine.json` → `bm-c`；HEAD `ba3d48497b`（r2888 delivery）vs origin `0/0`；`Tools/orphan_face_probe.py` → orphans=0（py_faces=5, resident_servers=2）；`Tools/repo_write_contention.py --lookback-min 45` → rc0 CLEAN（单宿主 pid 3168）。
- S0.5：orders 119 件 / ack 380 / unacked=0；集团 `subsidiaries/cph4/docs/decisions.md` 256527B sha16 `1915b1bb5e78460c`、`orders.md` 132944B sha16 `c6db87dd324b78d9` 与自持水位一致 → 零新决策/令。
- S1：`Tools/smoke_reuse_probe.py` → `SMOKE_FINISHED` 965/965（2026-12-13T14:09:13），未重跑。
- S3/S6：`Tools/saturation_engine.py status` → idle；`scripts/attrition_ledger_guard.py scan` → CLEAN（4 ledgers，历史 shrink healed）；`scripts/pool_dualrun_reconcile.py run` → ZERO-DRIFT（751 entries, streak 51）；`scripts/compute_audit.py` → FLAG:pool_starvation,supply_floor（calendar·已有缺口）；`scripts/py_watermark.py probe` → insufficient_history（n=2，local_batch_running=true=S6 切片在飞）；`Tools/idle_trigger.py --worked` → idle_rounds=0。
- 未动计划任务；零 GPU、零云端。

## 未做 / 未验证（如实）

- 4 条 resident red 原样保留（不重跑已非零腿，r1345）：`lane_source_truth` rc3、`astock_veto_coverage_noise` rc3、`chain_contract_checkonly_audit` rc1、`capital_two_legs_risk` rc1（盘上已愈，journal 不改）。
- 切片刻意只跑到腿 236（预算 540s 被腿 236 跨过，paid 607s 自动收手）：链 2876 余 **345 腿**（237..581）未跑。
- 工作树遗留脏件（12-08..12-26 数百件）未提交，本轮只定向 add 本轮产物。
