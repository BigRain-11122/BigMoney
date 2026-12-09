# QA — r2675 · 现金架三面 + 两张被链重推的旧红面

轮号 2675 · 机器 bm-c · 生成 2026-12-10T03:1x+08:00

## 本轮交付面（全部是重算出来的活读数，不是新文档）

| 面 | 产物 | 判词 / 读数 | 证据 |
|---|---|---|---|
| 准入缺口 | `results/etf_book_admission_gap.json`（+ `research/ETF_BOOK_ADMISSION_GAP.md`） | `NONE_PASSES_THE_FIRST_DOOR` —— 4 个候选：3 个「相位差大于离线的距离」判不出（nobond_vt08_adopted / nobond_base / nobond_vt08_floor_050），1 个判了但没读到 ADMIT（all_classes_published: CONDITIONAL via Y4_top2_share）。容量句：已定价上限 13,794,151 只有地板的 69.0%，而 N35_R20 反推宽度承载 20,808,745（104.0%）→ 缺口是宽度问题，不是年限问题 | 本面 `check` 修前 STALE（inputs moved since written），修后 rc0 |
| 现金口径带 | `results/etf_book_cash_caliber_band.json` | 窗口 **2020-01-03..2026-12-09（1680 bar）**，`evidence_cutoff` 12-08→**12-09**（r2673/r2674 留的开口就此关掉）：净 **1.7652%**（已发布 1.7657%，误差 0.051bp）· 毛 2.0118% · 费用拖累 24.659bp · 判词 `CALIBER_BAND_IS_DECORATIVE` / `PRINTED_GAP_IS_PARTLY_A_FEE`（费用占差额 72.48%）；带内份额 1.369% | 本面 `check` rc0 |
| 现金架拆单计划 | `results/cash_shelf_build_out_plan.json` | `SCHEDULING_IS_ENOUGH_FOR:511360` · `SCHEDULING_IS_NOT_ENOUGH_FOR:511380` · `A_TWO_SIDED_BATCH_IS_NOT_BUDGETABLE_FOR:511380,511180,511360`；headline 票面现金 ¥565,246 | 窗口 2020-07-16..2026-12-09 |
| 在途现金回补 | `results/cash_shelf_inflight_carry.json` | 回购腿净回补占已测价差的**中位 58.97%**（区间 39.36%..166.98%）；同一票面下需多于一个 session 的架子逐条列出 | 与上行同窗 |
| 补位轮动 | `results/cash_shelf_catchup_rotation.json` | 6 个配置 / 119 次调仓；caveat 逐字保留：架内补位是「同样速度计息的名字之间的时间转移」，净线才是判据 | 内容 sha256 入面 |
| 分红信用 | `results/etf_book_dividend_credit.json` | `DIVIDENDS_ARE_NOISE`：lag1 信用 **+0.33 pp/年**，覆盖率 **27.4%** | 面板末 bar 2026-12-09 |
| 前瞻账本 | `results/etf_book_forward/LEDGER.json` | 5% 双边下 **80% 功效**，年化 sd 8.36%；这套账能分辨的最小边际 = 6 个月 33.1pp/年、1 年 23.4pp/年 | seed bar 2026-10-23，指数化到 1.0 |
| 闲置现金面 | `results/etf_book_idle_cash.json` | 1680 bar · 换手 1.069 · 账 CAGR 11.4640%；带现金 11.46%→**12.05%**（+0.59pp）· 夏普 1.129→**1.181** · 回撤 -10.21→-10.12% · 闲置均值 30.33% · 现金车辆净 1.7652% · **每百万每年 5,900 元** · 六门全绿 ADMIT | 本面 `check` rc0 |
| 持仓账 | `results/etf_book_positions.json` | `CHECK_OK: PRINTED_ROWS_REBUILD_THE_BOOK`（0 个空档行，账本 24 bar） | — |

## 守护腿（全部实跑）

- `pool_dualrun_reconcile run` → **ZERO-DRIFT**（750 项，连绿 **51**，cutoff 2026-12-09 05:03:19）
- `attrition_ledger_guard scan` → **CLEAN**（4 个账本；3 处历史缩行 healed 照录）
- `compute_audit` → `FLAG:pool_starvation,supply_floor`（供应地板 breach 的 cause=**calendar**：候选都被自己的日历拒了，不是缺题目）
- `py_watermark probe` → `py_low_board_clear`（2 样本 / 15.6 min）
- `live_book_day_words check` → rc0（无 PRINTED 未锚定行）

## 如实边界

1. 链切片本轮 **19 腿**（86-104），1 腿 rc3 `astock_veto_coverage_noise`（源噪声，非脚本错），**余 410 腿**未跑。
2. 回购面板仍 **6/11** 合约停在 12-08（GC003/GC007/GC182/R-001/R-003/R-007）；`update_repo` 30 分钟节流，下一次可重试时点 **03:18** 之后，本轮未越权重拉。
3. 整张 889 腿冒烟沿用 **01:56 转录**（SMOKE_FINISHED 采信），本轮未复跑。
4. 本轮**未**新增任何判据、未改任何阈值、未写 POOL.json。
