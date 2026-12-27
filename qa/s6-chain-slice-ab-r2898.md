# QA · S6 链 2876 切片 r2898a（腿 471–481，11 腿全 rc0）+ 冒烟红项治愈（r2898）

- machine: `bm-c` · round 2898 · dept 数据/工程
- transcript：`results/_s6chain_r2898a.out.txt`（分离切片，15:37 起，464s，rc0=11，remaining=100）
- 下一片（分离）：`results/_s6chain_r2898b.out.txt`（pythonw `Tools/run_chain_detached.py`，wrapper pid 9820，15:46 起）
- 链状态：轮前 `done=470`（余 111）→ 轮后 `done=481 腿（470 rc0 + 11 red）`（余 **100 腿**，482..581）

## 腿 471–481

| 腿 | 耗时 | rc | 读数 |
|---|---:|---:|---|
| 471 `idx_fut_carry_rent_by_component` | 39.0s | 0 | CHECK_OK rungs=2 MIXED_RENT / REBUDGETING_WOULD_HELP |
| 472 `idx_fut_carry_rebudget_floor` | 0.4s | 0 | CHECK_OK FLOOR_ABOVE_CAPACITY |
| 473 `carry_risk_dial_vs_book` | 0.4s | 0 | CHECK_OK DIAL_FITS_EVERY_SESSION |
| 474 `cadence_regime_split` | 120.3s | 0 | REGIME_SPLIT_CONSISTENT cells=142 holes=50 |
| 475 `cadence_cell_independence` | 0.3s | 0 | CELL_INDEPENDENCE_CONSISTENT copies=14 |
| 476 `bench_cash_yardstick` | 10.1s | 0 | 18 faces / 10 arms re-derived |
| 477 `bench_census_arm_contradiction` | 0.6s | 0 | HEADLINE_OVERSTATES_MERIT |
| 478 `cadence_comparable` | 0.5s | 0 | MATCHED_SIGN_HOLDS / MATCHED_SEPARATION_FAILS |
| 479 `cadence_start_dates` | 153.3s | 0 | 44 cells, 22 starts |
| 480 `three_book_wallet` | 92.2s | 0 | 1691 bars to 2026-12-25, Sharpe 1.085 |
| 481 `three_book_wallet_holdout` | 46.7s | 0 | 1191 bars, 5 refits, REFITTING_HURTS |

## 冒烟 r2896 终态分流（SMOKE_FINISHED 896/967 · 70 FAIL · 1 UNVERIFIED）

冒烟跑在链刷新途中（15:01:56–15:30:21），70 红中 41 为 STALE（链尾 482–568 写手 + 577–581 页面腿未到）。本轮治愈（复验 rc0）：

| 面 | 修法 | 复验 |
|---|---|---|
| `results/etf_book_held_leg_forward_watch.json` | `run`（12-18 → 12-25） | CHECK OK legs=8 · FORWARD_HOLDS_DROPPED_LEGS_OFTEN_BUT_TOO_FEW_DECISIONS |
| `results/etf_book_k_rule_gap_series.json` | `run` | CHECK_OK GAP_IS_CALIBER levels=7 |
| `results/etf_book_split_fill.json` | `run`（12-11 → 12-25，91.4s） | CHECK OK repro 0.000pp · loss_2d=0.28pp |
| `results/etf_book_decision_line.json` | `run` | CHECK_OK 4 fields re-derived |
| `scripts/ceo_live_usage.py selftest` | 上游 split_fill 同日后自愈 | ALL PASS（原 4 FAIL） |

## 代码修复

1. `scripts/idx_fut_carry_capacity_lots.py` — selftest「50x the desk rung cuts headroom 50x」：
   两个读数均按 2 位小数发布，跨比容差 0.05 在 after≈3 时会被舍入噪声打穿
   （IC 148.72/2.97=50.074 → FAIL，实为 148.72÷50=2.9744 舍入成 2.97）。
   改为 `abs(before - 50*after) <= 50*0.005 + 0.005`。SELFTEST 14/15 → **15/15**。
2. `knowledge/METHODOLOGY_ASSETS.md` 第 19145 字节处 0x1b 控制字符（r2892 行
   `\x1btf_book_cut_gate_pass` 漏了字母 e）→ 替成 `e`，config 控制字符腿清零。

## 守护

- attrition_ledger_guard CLEAN（4 账本）· pool_dualrun ZERO-DRIFT（751 · streak 51）
- compute_audit rc0 FLAG:pool_starvation,supply_floor（calendar）· py_watermark rc0 py_low_with_work_cands n=2
- orphan_face_probe orphans=0 · idle_trigger --worked → idle_rounds 0
