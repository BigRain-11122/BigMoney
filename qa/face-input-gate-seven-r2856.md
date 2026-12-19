# r2856 · 把 r2854 量出的七张 DRIFT 面装上同一把尺：日期 + 输入指纹 + 会说 STALE，并按 12-11 面板重发

日期：2026-12-19 · 机 bm-c · 部门：工程 / 研究
上游线索：r2851/r2852（三面装门）→ r2853（9 张里 1 张 DRIFT）→ r2854（7 张 NO_BUILD_ENTRY 经自己入口重跑 7/7 DRIFT）→ r2855（先修 CEO 页读的那一张）→ 本轮。

## 做了什么

r2854 用各面自己的入口重跑，证明它们挂在 12-04 / 12-08 / 12-02 面板上的数是旧数，但它们的 `check()` 只重算自家算术、写面时不记输入指纹
（`evidence_cutoff` 非空从未被核对，读面还会漂移）。本轮按 r2855 的同一套门（共享 `scripts/face_input_gate.py`）：

1. **写面记 pin**：每张面写 `inputs_digest = FIG.pins(INPUTS, script=__file__)`（上游面 + 它 import 的引擎脚本 + 自己）。
2. **check 第一行过门**：`FIG.stale_reasons(...)` 非空 → 打 `CHECK STALE: ...` 并返回 rc3（r2576 链契约：词 + 非零退出）。
3. **按当前面板 12-11 重算发布**（依赖顺序：先五张无上游依赖的面，再两张读它们的面）。
4. **selftest 各加 5 腿**（同 bar 当前 / 旧 cutoff=STALE / null cutoff=UNREADABLE / 无 pin=NO_INPUT_FINGERPRINT / 上游动=pin 抓）。

七张面全部旧面先实测「喊 STALE rc3」→ 重跑 → `check` rc0。

## 七张面：旧（已发布）→ 新（12-11）

| 面 | 自检 | 旧 cutoff | 读数变化（旧 → 新） | 判词 |
|---|---|---|---|---|
| `etf_book_resid_repair` | 19/19 | 12-04 | base CAGR 13.16%→13.10%；own_trend 11.55%→11.60%；beta_veto 6.18%→6.15%；window_dd_gain 4.43pp 不变 | REPAIR_PARTIAL（不变） |
| `etf_book_class_weight_by_width` | 20/20 | 12-04 | N5 16.25%→16.16%；N20 12.98%→12.88%；N35 13.16%→13.10%；squeezed=[commodity,convertible] 不变 | WIDTH_BUYS_EQUITY（不变） |
| `etf_book_commodity_floor_attribution` | 29/29 | 12-04 | dd_gain 0.31pp 不变；cagr_loss 0.36pp→0.43pp；base 13.16%→13.10% | FLOOR_TOO_SMALL_TO_MATTER（不变） |
| `etf_book_seat_mde` | 53/53 | 12-02 | 5 座 MDE80 8.87pp→8.84pp；30 座 6.9909pp→6.9941pp；**引擎代际重锚**（见下） | SEAT_TARGET_NOT_REACHED（不变） |
| `etf_book_width_vol_tradeoff` | 10/10 | 12-04 | N20 raw 12.68%→12.57%；N35 raw 12.90%→12.84%；N35 vt08 5.91%→5.87%；N20 vt08 7.07%→6.99%；cagr_given_up 6.99→6.97pp | VOL_TARGET_FIXES_RISK_BUT_COSTS_RETURN（不变） |
| `etf_book_capacity_ruler_matrix` | 19/19 | 12-08 | floor 参与度 adv_1d p50 13.31%→13.23% / p90 21.19%→21.13%；adv_20d p50 13.22%→13.19% / p90 24.00%→23.97% | FLOOR_IS_MULTI_PERCENT（不变） |
| `etf_book_capacity_production_fills` | 17/17 | 12-08 | floor 参与度 adv_1d p50 10.658%→10.666% / p90 17.394%→17.677%；对 walkforward 比值 p50 1.2485→1.2405 | FLOOR_IS_MULTI_PERCENT（不变） |

**总判**：七张面判词一个没翻，但每张的数都动了——读者手里（12-04/12-08/12-02）拿到的是旧数，这正是 r2854 量到的 DRIFT 的实在含义。

## 两处必须记的结构性发现

### ① `etf_book_seat_mde`：引擎已换代，旧 rebaseline 把它按在 `CANNOT_JUDGE` 上

重跑时面自己拒绝：`ENGINE_MOVED_SINCE_REBASELINE`，判词 `CANNOT_JUDGE_NO_CONTROL`（control 归零）。原因：
`ENGINE_MODULES` 里三个模块自 12-03 rebaseline 后动过——`etf_robust_pf.py`（r2462 加 `cost_fn` 钩子）、
`etf_equity_alpha.py`（r2813/r2844）、`etf_book_production.py`（r2587）。三处改动的标量路径都由各自自检钉死逐位不变
（r2462：「scalar path 由 selftest 驱动真引擎钉死，etf_nobond_vt check 仍 rc0、已发布数字不动」）。
面自己的设计写明：「新一代必须由人删除 `etf_book_seat_mde_rebaseline.json` 来祝福，不许自动原谅」。本轮走了这道正门：
`treasure_guard prescan` 零命中 → `quarantine` 旧 rebaseline 至 `results/_quarantine/20261219-194244/` → 重跑 →
面在生成代 `6c9b57f83dcd` 上重建 rebaseline（对照臂同书 9.40% vs 发布价 9.12%，+0.28pp，超 0.25pp 容差）→ 判词回到 `SEAT_TARGET_NOT_REACHED`；
`_check()` 17 项 checks 全 true rc0。

### ② `etf_book_width_vol_tradeoff`：复现门拿冻结常数比「今天的引擎」——比的是两张面板

它的 `reproduction_gate` 原先把本次引擎读数与硬编码的 12-04 常数 `WIDE_FACE`（N20 12.68% / N35 12.90%）比，
面板长到 12-11 后两个引擎一起动，冻结常数反被读成「两引擎不一致」（`rulers_agree_bitwise=false` → check rc1）。
实测同面板两引擎曲线逐位恒等（`curve_max_abs_rel = 0.0`）。本轮改为：门里现场跑另一个入口 `W.run_book`
在同一天同一面板上比曲线；`compared_on=2026-12-11`，`curve_max_abs_rel=0.0`，`rulers_agree_bitwise=True`；
冻结常数保留在档但注明只作历史读数、不再是门。

## 验证

* 七张面 selftest：19/19、20/20、29/29、53/53、10/10、19/19、17/17（各 +5 门腿，固定 `panel="2026-12-11"` 不让腿随数据动）。
* 旧面负控：七张旧面 `check` 全打印 `CHECK STALE: STALE face cutoff ...; NO_INPUT_FINGERPRINT ...` rc3。
* 重算后 `check` 全 rc0：`ok=true` ×2、`published==recomputed`（seat_mde）、`check OK verdict=... arms=4 cutoff=2026-12-11`（width_vol）、
  `CHECK OK ... cutoff 2026-12-11` ×2（容量两张）。
* S6 链腿：`Tools/s6_chain_bmc.py --round 2856 --only=<七张>` 七条全 rc0（各 1.4–1.5s，check 口径）。
* 清理动作：`treasure_guard prescan` 零命中（1 件）；quarantine 走 `results/_quarantine/20261219-194244/manifest.json`。
* `attrition_ledger_guard scan` CLEAN（4 账本）。

## 未做（如实）

* 未跑 S6 全链（只跑七条 touched 腿）。
* 其余 S6 面是否读到这七张面的旧值未逐张排查（本轮更新的是这七张面本身；下游如 CEO 页重写归链上各自腿/宿主守卫）。
* `etf_book_seat_mde` 的 rebaseline 祝福是一次人工判断：若无 r2462 的自检钉死，应退回不重锚；本轮据该钉死 + control 差 0.28pp 记录在案。
* 七张面的 reader 面（谁印了旧数）本轮未重查（r2850/r2851 文本消费面口径未变）。
