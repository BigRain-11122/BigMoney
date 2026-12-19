# QA 卡 · r2860 · 12-18 面板下全部 pin 下游面重发 + ladder_year_axis 红修

- 轮次：r2860（bm-c）
- 日期：2026-12-19
- dept：工程/研究

## 为什么

r2859 把 `seat_mde → target_price → deploy_price` 重发到 12-18 面板后，其余带
`face_input_gate` 输入指纹（bar 尺 + pin 尺）的面仍停在 12-11/12-09/12-04 的数上。
本轮 `check` 全扫 22 张 pin 面：**19 张 rc3 CHECK STALE，1 张真红 rc1
（`ladder_year_axis` CHECK FAILED: cutoff vs ladder），1 张缺指纹
（`capacity_worst_day` NO_INPUT_FINGERPRINT）**。

## 做了什么

按依赖顺序重发（每张自身 check 判 stale；重发后再 check rc0）：

1. **根因链**：`etf_book_capacity_ladder`（12-11 → 12-18，9 rungs，peak 16.62M，住不下 20M 地板）
   → `etf_book_ladder_year_axis`（join True，9 rungs）→ 红消。
2. **上游指纹面**：`etf_capacity_frontier_wide`（12-13 → 12-18，repro drift 0.05%）→
   `width_gate_headroom` 的 INPUT_DRIFT（N35 cell 12.76 vs 12.84，0.62% > 0.5% tol）消 →
   `CASH_LEG_IS_TOO_EXPENSIVE`。
3. `etf_book_capacity_rule`、`etf_nobond_vt`、`etf_book_admission_ruler_election`、
   `etf_book_width_return`（CHECK_FAIL FACE_BEHIND_ANCHOR 修）→ 各下游。
4. 下游 eleven 张：admission_gap / brake_sensitivity / capacity_production_fills /
   capacity_ruler_matrix / capacity_slot_vs_sum / capacity_worst_day /
   class_weight_by_width / closed_axes / commodity_floor_attribution /
   rank_ladder_width / resid_repair / top5_pricing / veto_decomposition /
   veto_window_sweep / voltarget_dial / width_neighbors / width_vol_tradeoff。

## 读数（判词 1 张翻转，其余判词不变、数字随 12-18 面板动）

- **`ladder_year_axis` 翻转**：HEAD `THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_F`
  → `LADDER_NEVER_REACHES_THE_FLOOR`（rungs 9，join True）。ladder 从 7 rungs target_reached
  (22.94M @ 12-10) 变为 9 rungs max_rungs、target_rung=None（peak 16.62M @ rung 5）；
  `check` 从盘面重推每级 ceiling 全等，rc0。
- `capacity_ladder`：first_held_rung cagr_delta 0.01→0.00pp；stop_reason target_reached→max_rungs。
- `frontier_wide`：N35_R20 cagr 0.1284→0.1276，sharpe 0.900→0.896，winning aum_5pct 20,808,745→20,812,233。
- `top5_pricing` / `rank_ladder_width`：N35_R20 cagr 0.1284→0.1276；bars 1682→1687；universe 1550→1563。
- `width_vol_tradeoff`：cagr_given_up 6.97→6.94pp；`width_neighbors` max_delta 1.85→1.84pp；
  `width_return` widen cost −1.41→−1.43pp。
- `class_weight_by_width`：engine cagr 0.1288→0.1282；N5 drift 0.56pp、N20 0.18pp。
- `commodity_floor_attribution`：cagr_loss_pp 0.43→0.38pp；base 0.1310→0.1302、pinned 0.1267→0.1264。
- `resid_repair`：baseline cagr 0.1310→0.1302、sharpe 0.916→0.912；best_arm 0.0615→0.0609。
- `veto_decomposition`：total cagr_cost −6.95→−6.93pp；`veto_window_sweep` pickable share 0.2093→0.2084。
- `voltarget_dial`：no_vt cagr 0.1544→0.1528；universe 1548→1563。
- `brake_sensitivity`：raw cagr 0.1284→0.1276；drawdown_line_arm cost 2.58→2.57pp。
- `closed_axes`：地板 8.84→8.74pp，最窄 6.99→6.94pp（sentence 重写）。
- `capacity_worst_day`：12-04→12-18；N5 rebalances 83→84、N35 84→85；N5 median capacity 1,262,545→1,259,849。
- `capacity_rule`：bars 1682→1688、cagr 0.0747→0.0744；`capacity_ruler_matrix` cagr 0.0659→0.0656；
  `capacity_production_fills` cagr 0.1142→0.1139；`nobond_vt` production_cagr_lag1 10.35→10.32%。
- `admission_gap`：verdict 仍 `NONE_PASSES_THE_FIRST_DOOR`；`capacity_slot_vs_sum` 仍 `C1_FAILS_ON_BOTH_RULERS`。

## 验证

- 重发后 22 张 pin 面 `check` 全 rc0（0.8s/张）；`capacity_ladder`、`width_return` check rc0。
- 装门后旧面负控（改前）逐张 rc3 / rc1 / NO_INPUT_FINGERPRINT 全文已录（见上）。
- 未跑：全量 581 腿 S6 链、全量冒烟（沿用 12-13 965/965）、各脚本 selftest 未逐张重跑。
- 守门：`attrition_ledger_guard scan` CLEAN；未动任何计划任务；零 GPU 零云端。
