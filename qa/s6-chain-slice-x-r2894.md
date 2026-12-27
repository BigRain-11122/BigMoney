# QA · S6 链 2876 切片 x：腿 333–365（33 腿，32 rc0 + 1 红恒洞 `t35_open_fill_verify`）（r2894）

- machine: `bm-c` · round 2894 · dept 数据/工程
- transcript：`results/_s6chain_r2894x.out.txt`（内联切片，14:13:28–14:16:33 被 5 分钟看门狗终止）· journal `results/_s6chain_progress.bm-c.jsonl`
- 下一片（分离）：`results/_s6chain_r2894y.out.txt`（pythonw `Tools/run_chain_detached.py`，wrapper pid 5272 → child 15084，轮末在飞）
- 链状态：轮前 `done=332 腿（323 rc0 + 9 red）`（余 249）→ 轮后 `done=365 腿（355 rc0 + 10 red）`（余 **216 腿**）
- 本片：33 腿 / 约 185s 付费 / 32 rc0 / 1 非零（`t35_open_fill_verify` rc=1 → 真实数据恒洞，不愈）

## 腿 333–365

| 腿 | 耗时 | rc | 读数 |
|---|---:|---:|---|
| 333 `alloc_paper` | 0.8s | 0 | bm-b lane guard → no-op |
| 334 `grid_paper` | 0.8s | 0 | marks 已在 panel cutoff 2026-12-25 → no-op |
| 335 `system_v1` | 0.7s | 0 | bm-a lane guard → stdout-only no-op |
| 336 `marks_capture` | 0.1s | 0 | 窗外 14:13 no-op |
| 337 `marks_coverage` | 0.2s | 0 | permanent holes 列表含 2026-10-22/23/26… |
| 338 `t35_export` | 0.2s | 0 | 写 `results/paper_export/export-2026-12-25.json` + `latest.json` |
| 339 `scorecard_daily` | 0.4s | 0 | scorecard 写出：traders 6 / o1600 rows 6 |
| 340 `paper_equity_recheck` | 0.2s | 0 | **PASS** traders=6 total_equity=5,949,817.41 problems=0 lag=0 |
| 341 `data_lane_freshness_close` | 3.4s | 0 | verdict=attention：in_sync 11 / behind_1d 1 / stalled 3 / retired 1；worst=moneyflow |
| 342 `regime_cap_vs_book` | 0.8s | 0 | cap=CAP_SOURCES_AGREE · book=ABOVE_CAP |
| 343 `regime_cap_compliance_cost` | 0.6s | 0 | 3 账户按 2026-12-25 重定价，印刷数字全对 |
| 344 `regime_cap_measure_sizes` | 3.1s | 0 | PAGE_SAYS_EQUITY_EXPOSURE_RULE_SAYS_TOTAL total=569,515 equity=68,337 gap=501,178 |
| 345 `regime_cap_breach_pnl` | 1.1s | 0 | `{"rc": 0, "problems": []}` |
| 346 `regime_cap_breach_timeline` | 0.5s | 0 | CAP_MET_ONCE_THEN_RELEVERAGED binding=28 episodes=5 total_excess=569,515 |
| 347 `regime_cap_binding_days` | 2.4s | 0 | CHECK OK：51 sessions / 13 bear / 28 RED |
| 348 `regime_cap_breach_cash_vs_repo` | 0.8s | 0 | `{"rc": 0, "problems": []}` |
| 349 `regime_cap_enforced_counterfactual` | 4.0s | 0 | CHECK OK · ENFORCING_THE_CAP_WOULD_HAVE_COST_2690_64_CNY · digest 1be6881c15067976 |
| 350 `paper_cash_value` | 0.1s | 0 | accounts=6 cash=4,787,303.93 cny_per_year=84,261.34 |
| 351 `repo_quote_arrival` | 8.5s | 0 | CHECK_OK 3797 sessions · median lag 1d · pages 25 behind 0 |
| 352 `machine_health_write` | 0.1s | 0 | rebuilt 3 entries |
| 353 `machine_health_face` | 0.1s | 0 | OK machines=3 fields 8/8（bm-a,bm-b,bm-c） |
| 354 `t35_open_fill_verify` | 0.2s | **1** | **NO_EVIDENCE day=2026-12-25 · permanent hole cause=host_down**（marks 文件缺，盘中 marks 只前向 → 不愈） |
| 355 `face_input_staleness` | 0.1s | 0 | 写 `results/face_input_staleness.json` |
| 356 `build_status` | 21.2s | 0 | 写 `results/dashboard_status.json/.js` 等 |
| 357 `token_meter` | 0.1s | 0 | 写 `results/token_usage.json/.bm-c.json` |
| 358 `gpu_face` | 0.7s | 0 | GPU 面写 |
| 359 `tree_shrink` | 5.9s | 0 | 写 `results/tree_shrink.json` |
| 360 `tree_shrink_group` | 2.5s | 0 | — |
| 361 `tree_shrink_gates` | 0.2s | 0 | gates wired：bigmoney pre-push installed+matches source |
| 362 `group_root_sweep` | 5.6s | 0 | resolver users 列出 |
| 363 `group_root_dialect_census` | 5.8s | 0 | d11：research/IM_IC_PAIR.md FROZEN_PREREG_SHA 仍冻 |
| 364 `etf_pool_survival` | 1.6s | 0 | 写 `results/etf_pool_survival.json` |
| 365 `reader_text_audit` | 111.8s | 0 | self-census 150 |

## 红腿说明（不愈）

`t35_open_fill_verify` rc=1：`open_fill_verify day=2026-12-25: NO_EVIDENCE (tier none, matched 0, dropped 0, breach 0, zero-pending traders 0)` —— 12-25 的盘中 marks 文件缺失（cause=`host_down`，见 `results/marks_coverage.json` 永久洞清单）。盘中 marks 采集只前向，历史不可补，故如实登记为恒洞，不造假数据、不改判据。

## 守护面

- attrition_ledger_guard CLEAN（4 账本，3 处历史缩行 healed）
- pool_dualrun_reconcile ZERO-DRIFT（751 条 · streak 51 · cutoff 2026-12-11T10:45）
- compute_audit rc0 FLAG:pool_starvation,supply_floor（calendar）
- py_watermark rc0 insufficient_history n=1
- orphan_face_probe orphans=0
- idle_trigger --worked → idle_rounds 0 agenda_starved false
