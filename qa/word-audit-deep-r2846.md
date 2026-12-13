# QA · r2846 · 318 条写者腿的第一次全量深扫

> 轮 r2846 · bm-c · dept:工程/研究 · 承接 r2845 里程碑「分离跑一次词审计深审（318 条写手腿）并采信」

## 一句话

上一轮把「75 秒墙切在合法检查中间」修好之后，本轮真的把 **318 条带写者的腿**逐条跑了一遍：
**318/318 探完，0 条永久红**，判词 `STRUCTURAL_RISK_ONLY`；有 **30 条腿**今天绿、但它们的 check 源码里
永远不出现 `STALE`——这才是一个可核的「结构风险清单」，不再是猜的。

## 面

| 项 | 读数 |
|---|---|
| 产物 | `results/chain_contract_word_audit.json`（deep=true，生成 2026-12-13T19:57:09+0800） |
| 链 | `Tools/s6_chain_bmc.py` · 580 腿 / 318 条带写者 |
| 覆盖 | **n_probed=318/318** · resumed=210 · elapsed **742.9s**（预算 3600s） |
| 判词 | `STRUCTURAL_RISK_ONLY` · **n_permanent_red=0** · n_unprobed_timeout=2 |
| 分类 | CURRENT **297** · WORD_APPEARS_AT_RUNTIME **18** · UNPROBED_TIMEOUT **2** · SELF_NOT_PROBED **1** |
| 候选（源码无 STALE） | **30 条，今天全部 CURRENT** |
| 自检 | `check` → `{"ok": true, "problems": [], "verdict": "STRUCTURAL_RISK_ONLY", "n_current": 297}` rc0 |

## 30 条「不会说 STALE」的候选腿（今天都绿）

`etf_book_ladder_year_axis` / `etf_book_width_gate_headroom` / `etf_book_class_cap_year_axis` /
`etf_book_industry_neutral_year_axis` / `etf_book_seat_mde` / `etf_book_fill_venue` /
`etf_book_voltarget_phase` / `etf_book_width_neighbors` / `etf_book_k_gap` / `sibling_entry` /
`toll_scope` / `swap_convergence` / `swap_effect` / `swap_units` / `trial_labor_direction_audit` /
`etf_book_bond_bear_stress` / `cb_dual_low_seasoning` / `etf_book_no_trade_band` /
`etf_book_width_vol_tradeoff` / `etf_book_class_weight_by_width` / `etf_book_resid_repair` /
`etf_book_commodity_floor_attribution` / `etf_book_rank_ladder_width` / `etf_book_veto_window_sweep` /
`etf_book_capacity_worst_day` / `etf_book_capacity_partial_fill` / `etf_book_capacity_ruler_matrix` /
`etf_book_capacity_production_fills` / `etf_book_voltarget_dial` / `etf_book_factor_survival`

这些腿一旦自己的输入动了，链不会付钱重生它（`run_leg` 只认 STALE/face missing 两个词，r1934/r1850）——
它们今天不红不代表以后不会冻住，这就是「结构风险」四个字的含义。

## 18 条静态扫描误报（词在运行时才出现）

`etf_book_kallow_independent_ruler` / `etf_book_capital_yield` / `etf_book_forward_ticket` /
`smoke_red_recheck` / `idx_fut_carry_capacity_lots` / `idx_fut_carry_decision_face` /
`capital_marginal_road` / `face_orphan_census` / `card12_capacity_toll` / `harvest_census` /
`repo_quote_arrival` / `bench_census_arm_contradiction` / `import_git_coverage` /
`panel_consumer_staleness` / `bench_verdict_book` / `work_bank_supply_truth` / `book_page_inputs` /
`etf_book_money_face_witness`

它们被静态判成候选（源码里没有那两个字），实测 check 输出里会出现——**深扫存在的理由**：
只读源码会把「词在分支里 / 在格式化串里」读成「这个词不存在」。

## 2 条仍是墙（不是缺陷）

`industry_neutral_reversal_panel`（120.2s）与 `face_input_pin_census`（120.0s）在首级墙 120s 上超时，
面里记 `TIMEOUT after 120s (attempt 1 of 4)`。按 r2845 的梯子，下一轮会爬 240s 复探；
在爬满 4 级之前，"超时"描述的是墙，不是脚本。`chain_contract_word_audit` 自己记 `SELF_NOT_PROBED`（不自探）。

## 新工具：`Tools/run_word_audit_detached.py`

照 `run_checkonly_sweep_detached.py`（r2842）的同一形状：单飞锁（`results/_word_audit_sweep.lock`）、
`CREATE_NO_WINDOW`、pythonw 启动、双流一日志；活判据=子进程 pid + 进度检查点 `results/_word_audit_progress.json`，
不看转录（r2445）。用法：`pythonw Tools/run_word_audit_detached.py [log] [budget_sec]`。

## 同轮 S6 链切片（40 腿）

`python Tools/s6_chain_bmc.py 2846 --max-legs=40` 分离跑完：**38/40 rc0**，记录
`results/_r2846bmc_s6_chain.only-max-legs40.json`（partial: 40/580）。两非零原样上报：

- `update_daily` **rc=2**（抓取失败类，按规矩不掩盖）
- `lane_source_truth` **rc=3**（astock 日线覆盖诚实披露，非故障）

## 这张卡不声称什么

- 不声称 318 条腿全绿：深扫是**快照**，check 通过只说明「这一秒它不红」；面在扫描后仍可被上游推动。
- 不声称 30 条候选腿都有问题：它们今天全部 CURRENT；结构风险=「将来输入一动，链不会自己修」。
- 不声称 2 条超时腿有病：120s 是首级墙，下一轮爬 240s；4 级爬满仍超时才叫"探不到"。
- 不声称全链已刷新：本轮只跑 40/580 腿；其余腿的既有面与读数未动。
- **自捉一条**：上一轮遗留的进度检查点里，214 条旧读数**没有自带 budget 字段**（梯子改造前的格式），
  按现行复用门不可复用——所以这次真扫付了 108 条腿的钱（resumed=210）。这正是 r2611「同一把尺子」：
  缓存条目必须证明自己是在现行尺子下量的，否则只能重付。
