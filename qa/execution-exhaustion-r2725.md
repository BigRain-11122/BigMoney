# QA：ETF 复合书执行细节穷尽判决面（r2725）

**面**：`scripts/etf_book_execution_exhaustion.py` → `results/etf_book_execution_exhaustion.json`
**研究面**：`research/ETF_BOOK_EXECUTION_EXHAUSTION.md`
**轮次**：r2725 · bm-c · 2026-12-10

## 闸表

| 闸 | 判据 | 结果 |
|---|---|---|
| 离线自检 | `selftest` 全腿 PASS | ✅ 11/11 |
| 面生成 | `run` rc0 | ✅ 写出 results/etf_book_execution_exhaustion.json |
| 面校验 | `check` rc0 且 verdict 与行一致 | ✅ CHECK_OK EXECUTION_LAYER_EXHAUSTED |
| 数据完整 | 6 个执行面全部可读（无 PARSE_FAIL/MISSING） | ✅ known 6/6 |
| 判决合理 | 6 面全 NO_*/IMMATERIAL/MIXED/IRRECOVERABLE，无 admissible_arms | ✅ exhausted 6 |
| 反复制 | 不重算任何执行维度，只读已发布面 | ✅ 源面未改 |

## 自检腿覆盖（11 腿）

- 提取 3 腿：verdict dict / verdict str / summary.verdict 兜底（forced_hold 形态）
- 分类 4 腿：NO_GAP_EDGE→True / MIXED+admissible→False / 未知判决→None / None state→None
- 判决 3 腿：全无杠杆→EXHAUSTED / 有杠杆→AVAILABLE / 全未知→NO_DATA
- 负控 1 腿：MISSING（None）面不能盖掉有杠杆面

## 未接线（如实）

- S6 链腿、冒烟腿本轮未接（CONTENTION rc3 禁改共享面），下一干净窗接。
- 面 cutoff 取最新 12-10；`skip_the_exit`（11-24）/`exit_tax`（11-06）等旧面未在本轮重算，判决方向预期不变（执行层无钱）。

## 结论

执行细节六维度（何时买/持多久/怎么卖/怎么重建）全部穷尽，0 个可采纳杠杆，最好一维 +0.49pp/年且相位不稳。判决 `EXECUTION_LAYER_EXHAUSTED`。这本书的钱不在执行层。
