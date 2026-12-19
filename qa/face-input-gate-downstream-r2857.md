# r2857 · 下游面补齐：四张「上游动了仍返 0」的 check 装上输入指纹门、十张下游面按 12-11 面板重导、补交失落的共享模块

日期：2026-12-19 · 机 bm-c · 部门：工程 / 研究
上游线索：r2855/r2856（七张上游 DRIFT 面装 `face_input_gate` 门并按 12-11 面板重发）→ 本轮下游。

## 本轮做了什么

上一轮的七张面（resid_repair / class_weight_by_width / commodity_floor_attribution / seat_mde /
width_vol_tradeoff / capacity_ruler_matrix / capacity_production_fills）已经在 12-11 面板上重生，但
**读它们做输入的下游面还停在 12-02 / 12-04 的旧数上**。逐张对下游做了两件事：

1. **四张「静默绿」的 check 装门**（同一把共享尺 `scripts/face_input_gate.py`：cutoff 对面板末 bar 的
   bar 尺 + 写面时记下所有输入 sha16 的 pin 尺；`check()` 第一行 `stale_reasons` 非空即打印
   `CHECK STALE: ...` 并返回 rc3）：
   * `scripts/etf_book_top5_pricing.py` —— **此前根本没有 check**：`python ... check` 的 `check` 一词
     不被分发、直接掉进写手把面重写了一遍（r2782 家族第 4 次实弹，本轮实测踩到）。现在补
     `check`/`--check`/`run` 白名单分发（未知词 rc2）、写面记 `inputs_digest`、selftest +5 腿（17/17）。
     同时它此前**不在 S6 链（也不在冒烟）里**，本轮给它注册链腿 `etf_book_top5_pricing`。
   * `scripts/etf_book_veto_decomposition.py`、`scripts/etf_book_veto_window_sweep.py`、
     `scripts/etf_book_rank_ladder_width.py` —— 三张的 `check()` 只从自己已发布的 rows 重推判词，
     上游面动了它照样 `ok: true` rc0。装门后旧面实测全部 `CHECK STALE ... rc3`，selftest 各 +5 腿
     （27/27、35/35、28/28）。
2. **十张下游面按 12-11 面板重导**（依赖序：先无上游依赖者，再读它们者）：
   `etf_book_top5_pricing` → `etf_book_veto_decomposition` → `etf_book_veto_window_sweep` →
   `etf_book_rank_ladder_width` → `etf_book_target_price` → `etf_book_deploy_price` →
   `etf_book_closed_axes` → `etf_book_admission_gap` → `etf_book_brake_sensitivity` →
   `etf_book_capacity_slot_vs_sum`。判词**一张没翻**，每张的数都动了或已对齐 12-11。
3. **补交失落的共享模块**：`scripts/face_input_gate.py` 被 r2855/r2856 的八个脚本 import，但
   **从未进过 git**（`git ls-tree origin/main` 查无、untracked）。干净 checkout 上这八张面会直接
   `ModuleNotFoundError`——本轮随包提交（`selftest 8/8`）。

## 十张下游面：旧（已发布）→ 新（12-11 面板）

| 面 | 旧 cutoff | 主读数变化（旧 → 新） | 判词 |
|---|---|---|---|
| `etf_book_top5_pricing` | 12-04 | cap_ratio_normal 0.2202→0.2185；d_cagr +2.93→+2.90pp；d_turnover 7.08→7.10；d_window_dd 15.86pp 不变 | BETTER_THAN_NAME_COUNT（不变） |
| `etf_book_veto_decomposition` | 12-04 | universe 1545→1550；base cagr 13.16%→13.10%、sharpe 0.918→0.916；veto_hold 6.18%→6.15%；total_pp 4.4349 不变 | THE_GAIN_IS_MOSTLY_SELECTION（不变） |
| `etf_book_veto_window_sweep` | 12-04 | 24 窗两项判词与 share 0.4286 / 中位 +0.19pp 不变 | MIXED（不变） |
| `etf_book_rank_ladder_width` | 12-04 | bars 1677→1682；universe 1545→1550；深度梯 cagr 每档动 ≤0.13pp | TAIL_RANKS_CARRY_THE_WIDTH_DAMAGE（不变） |
| `etf_book_target_price` | 12-02 | select_ann 7.396%→7.764%；mde80 8.87→8.84pp；forgo 1,894,831→2,031,986 元；p_star 10.58→11.26 | WAITING_COSTS_MORE_THAN_IT_INSURES（不变） |
| `etf_book_deploy_price` | 12-02 | select 7.396→7.764pp；lower95 +2.19→+2.57pp；ratio_wait_over_worst 9.66→10.29；over_tail 2.02→2.17 | WAITING_IS_THE_EXPENSIVE_INSURANCE（不变） |
| `etf_book_closed_axes` | 12-02 | 基线地板 8.87→8.84pp；「再攒 bar」5,267→5,262；三轴地板 6.99/7.03/7.92pp 不变 | NO_AXIS_REACHES_THE_FLOOR（不变） |
| `etf_book_admission_gap` | 12-04 | width_vol 臂：N20 raw 12.68→12.57%、N35 raw 12.90→12.84%；repair_cagr_cost 6.99→6.97pp；width_crossing aum 20,808,745→20,812,233 | NONE_PASSES_THE_FIRST_DOOR（不变） |
| `etf_book_brake_sensitivity` | 12-11 | 重导后逐叶数字 0 变化（旧面只差在 inputs sha） | IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT |
| `etf_book_capacity_slot_vs_sum` | 12-11 | 重导后读数不变（sum 5,704,149 vs slot 5,704,018，C1 双尺皆 False） | C1_FAILS_ON_BOTH_RULERS（不变） |

## 验证

* 四张改过的面 selftest：`etf_book_top5_pricing` 17/17、`etf_book_veto_decomposition` 27/27、
  `etf_book_veto_window_sweep` 35/35、`etf_book_rank_ladder_width` 28/28；`face_input_gate` 8/8；
  `Tools/s6_chain_bmc.py --selftest` 20/20。
* 装门后旧面负控实测：四张 `check` 全打印 `CHECK STALE ...` rc3（其中三张同时点名
  `NO_INPUT_FINGERPRINT` 与 cutoff 落后）。
* 重导后十张 `check` 全 rc0。
* S6 链定向跑：`--round 2857 --only=<十张>` 十条全 rc0（含新注册的 `etf_book_top5_pricing` 1.1s
  `CHECK OK verdict=BETTER_THAN_NAME_COUNT cutoff=2026-12-11`；`etf_book_brake_sensitivity` 68.5s 为最慢）。
* 其余六张下游面（target_price / deploy_price / closed_axes / admission_gap / brake_sensitivity /
  capacity_slot_vs_sum）此前已有各家的陈旧检测（cutoff 比上游 / sha256 比输入），本轮实测均能喊 STALE，
  未再改动其源码。
* `attrition_ledger_guard scan` CLEAN；孤儿面=0；`repo_write_contention` rc0 CLEAN（单宿主）。

## 自捕

1. **`top5_pricing check` 把面写了一遍**：我一开始用 `python scripts/etf_book_top5_pricing.py check`
   调它的 check，结果它的 `main()` 不认位置参数 `check`，直接把 12-11 重算写进
   `results/etf_book_top5_pricing.json`（r2782 判例族第 4 次：位置词只是装饰）。发现后当场把它改成
   白名单分发（`run | check | --check | --selftest`，未知词 rc2 先于任何写盘），再正式重跑带
   `inputs_digest` 的版本。效果恰好是它本来的重导，但那一下是「读命令写盘」，已如实记录。
2. **`scripts/face_input_gate.py` 不在 git 里**：上一轮报告写的「共享 `scripts/face_input_gate.py`」
   其实只在盘上、从未被提交——所有 import 它的面在 origin 上 clone 下来都会跑挂。本轮补交。
3. **`brake_sensitivity` 的位置参数**：给它传 `run` 被拒（它的 `main` 只认旗标，默认即 build）；改无参
   重跑成功。

## 未做（如实）

* 其余六张面（有自家陈旧检测者）未换成统一的 `face_input_gate` 双尺，也未加 `inputs_digest` pin——
  它们各自用 cutoff 比较 / 输入 sha256，本次重导后 check rc0。
* 全量 S6 链（580+ 腿）未跑，只跑了触及的十条定向腿；冒烟未重跑（沿用 12-13 14:09:13 的 965/965）。
* `etf_book_top5_pricing` 没有冒烟腿。
* `etf_book_target_price` / `deploy_price` 的等待价 sentence 里「等 13.6 年」是模板写死的年数（本轮
  wait_years 14.206），未改模板措辞。
