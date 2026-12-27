# QA · S6 链 2876 切片 z：腿 409–425（17 腿，17 rc0）+ 常驻红腿治愈 8/11（r2896）

- machine: `bm-c` · round 2896 · dept 数据/工程
- transcript：`results/_s6chain_r2896a.out.txt`（分离切片，pythonw `Tools/run_chain_detached.py`，wrapper pid 15544 → child 17628，14:47:54 起，14:55:11 收，40 腿预算 / 420s / 付 437s）
- 链状态：轮前 `done=408 腿`（余 173，journal 红 11）→ 本片后 `done=425 腿`（rc0 414 + journal 红 11），**余 156 腿**
- 本片：17 腿 / 437s / 17 rc0 / 0 非零

## 腿 409–425

| 腿 | 耗时 | rc | 读数 |
|---|---:|---:|---|
| 409 `floor_provenance` | 0.1s | 0 | `CHECK_OK floor=0.402137 verdict=FLOOR_IS_A_BETA_RECIPROCAL window_pp=2.8 universe_pp=0.96` |
| 410 `execution_admission_gap` | 0.1s | 0 | `EXECUTES_REFUSED_BOOK`（cutoff 2026-12-25；ticket 执行 `nobond_vt08_adopted` @ book_weight 0.402 与准入句冲突） |
| 411 `partial_year_caliber` | 0.1s | 0 | 写 `results/etf_book_partial_year_caliber/CALIBER.json` |
| 412 `supply_gate_decision` | 0.1s | 0 | 写 `results/etf_book_supply_gate_decision/DECISION.json` + `DECISION-20261225.md`：执行书的判词不依赖 caliber 选择（A 与 P 一致） |
| 413–414 `permission_vs_size` | 1.1s+1.1s | 0 | `verdict=SIZE_IS_THE_ONLY_KNOB` · permission=ADMIT · lot=TRADABLE_AT_1000000 · CHECK OK rows=5（写 `results/etf_book_permission_vs_size.json` + `research/ETF_BOOK_PERMISSION_VS_SIZE.md`） |
| 415–416 `year_line_reach` | 57.7s+1.1s | 0 | `REACHED_IN_SHAPE_NOT_IN_CAPACITY` · best=N5_R10_10bp top2=0.656306 gap=-4.3694 · 12 cells · CHECK OK |
| 417–418 `live_size_provenance` | 48.4s+0.2s | 0 | `SAME_NAMES_DIFFERENT_SIZE`（写 `results/etf_book_live_size_provenance/SIZE-PROVENANCE.json`）· check 12/12 |
| 419 `etf_book_class_beta_split` | 45.2s | 0 | `verdict=SIZE_MOVES` · beta_hat 0.437329 · priced on TICKET-2026-12-25.json（check+refresh） |
| 420–421 `punctuality` | 112.5s+1.1s | 0 | `REFRESH_RAN 2026-12-11 -> 2026-12-25` · check 6/6 |
| 422–423 `derisk_rule` | 41.6s+1.4s | 0 | `CHECK_OK rules=5 answer=NO_RULE_CLEARS_BOTH`（写 `results/etf_book_derisk_rule/DERISK-RULE.json`） |
| 424 `late_sheet_price` | 57.4s | 0 | check 10/10 + refresh（55.4s） |
| 425 `do_or_wait` | 67.5s | 0 | check 13/13 + refresh（65.4s） |

## 常驻红腿治愈（本轮直接复验，8/11）

| 红腿 | 原 rc | 本轮动作 | 复验证据 |
|---|---:|---|---|
| `etf_premium_universe_audit` | 3 | `run --probe` → `check` | `run` rc0：26 sessions，1670→1668（max 1670@2026-11-20，decay 2=0.12%，12-08/12-09 各 80 停牌不计交易、12-25 丢 1），ticket 0/5 unpriced=CNY 0.00，`UNIVERSE_SHRANK_WITHOUT_TRADING`；`check` CHECK OK rc0（sessions 26 / n=1668 / max=1670 / decay=2） |
| `etf_book_cut_gate_pass` | 1 | `--check` | 15/15 PASS rc0（r2892 `implementable_arm_reads()` 修复生效） |
| `etf_swap_harvest_census` | 1 | `check` | `CHECK OK problems=[] rows=856 measured=689` rc0 |
| `etf_book_atlas_family` | 2 | `--check-world` | `CHECK OK: 11 arm faces priced one world 5b1f09d324cdaa32 (bar 2026-12-25, spanning)` rc0 |
| `etf_book_phase_atlas_arms` | 1 | `--check` | `arms face matches its own sources on cutoff 2026-12-25` rc0 |
| `etf_book_premium_leak_write` | 3 | `run` | rc0：`verdict=ENTRY_PREMIUM_SMALL`（ticket 高于发布单位 NAV 0.01%，sina fallback） |
| `capital_two_legs_risk` | 1 | `--check` | `CHECK OK: corr -0.0413, blend 8.92%/SR 2.053 vs arithmetic 8.88%/SR 1.360, placebo p=0.0880, verdict BLEND_GAIN_IS_INCONCLUSIVE` rc0 |
| `chain_contract_checkonly_audit` | 1 | 分离续跑 sweep（14:56:46 起，883.8s，262/262 probed）→ `--check` | `{"ok": true, "problems": [], "verdict": "CHECKONLY_STALE_UNPAYABLE", "n_red": 10, "n_probed": 262, "n_checkonly": 262}` rc0（原 INCOMPLETE_SWEEP 4 条脚本改后读数过期已重探） |

其余 3 条非本轮可愈（如实登记）：
- `lane_source_truth` rc3：moneyflow `SOURCE_DOWN`（panel_tail 2026-11-20 < expected 2026-12-25；5228 files，log_fail 27/40）——跨机采集源阻塞
- `astock_veto_coverage_noise` rc3：`STALE ... upstream says unsettled_panel`（A 股面板 12-25 未落定）——bm-b 车道
- `t35_open_fill_verify` rc1：`day=2026-12-25 NO_EVIDENCE`（marks 文件缺失 host_down 永久洞，前向采集不能补历史）

## 附带产品面（本轮内落地并自证）

- `etf_book_grid_floor`：`check` rc0 `CHECK OK`（cutoff 2026-12-25）——constant 10.00bp/side = 1.31pp/yr vs measured grid 3.55bp/side = 0.46pp/yr → CAGR +11.35% vs +12.29%，`ASSUMED_SIDE_COST_COVERS_GRID`
- `results/etf_book_premium_leak.json`：`ENTRY_PREMIUM_SMALL`（入口溢价 0.01%，远低于 1.0% 警戒线）
- sweep 完成顺带刷新 20 面（每条 `CURRENT`）：vt_ladder / vt_phases / weight_provenance / beta_paths / sizing_prereg / reviewwindow_cross / reviewwindow_floor / premium_persistence / premium_forward / premium_subscription / face_consumer_census / lot_ladder / entry_lag / nobond_vt / rebal_adoption / preflight / `docs/live_usage/LIVE-2026-12-27.md`（CEO 页）等

## 守护面（本轮实跑）

- `attrition_ledger_guard scan` CLEAN（4 账本，3 处历史缩行 healed；`results/_attrition_guard_scan.json`）
- `pool_dualrun_reconcile run` ZERO-DRIFT（751 条 · streak 51 · cutoff 2026-12-11T10:45）
- `compute_audit` rc0 `FLAG:pool_starvation,supply_floor`（cause=calendar，4 候选 refused / 3 UNADJUDICABLE_PHASE）
- `py_watermark probe` rc0 `py_low_with_work_cands`（n=3，avg py 1.2%，local_batch=链切片/sweep）
- `orphan_face_probe` orphans=0（py_faces 4 · orphans_cleared 1 · resident 1）
- `repo_write_contention --lookback-min 45` rc0 CLEAN（单宿主 pid 26640）
- `orders_ack_scan` CLEAN（119 令 / 380 回执 / unacked=[]）
- 集团 decisions / orders sha16 == 自持水位（1915b1bb5e78460c / c6db87dd324b78d9）→ 零新决策行
- `idle_trigger --worked` → idle_rounds 0 · agenda_starved false
- watermark：GREEN（results/watermark_red.json red=false lane=healthy，15:01:02 调度探针）

## 在飞（轮末）

- **全量冒烟**：`pythonw Tools/run_smoke_detached.py results/_smoke_r2896.out.txt`（wrapper pid 16088 → child 12004）15:01:56 起，轮末仍 running（约 347/900+ 腿，333 pass / 14 fail，失败多为页面族/跨面 STALE，页面已由 sweep 15:11 刷新，下一轮先看终态）
- checkonly sweep 已于 15:11:30 收（883.8s，262/262，EXIT 0）
