# QA · 双低下限砍掉的那一篮子（r2651）

- 面：`scripts/cb_dual_low_discard_basket.py`
- 结果：`results/cb_dual_low_discard_basket.json`（cutoff 2026-12-08）
- 判词：**FLOOR_COST_IS_A_SELECTION_EFFECT**
- trials：11（含 3 个随机种子 + 全池基准 + 2 个 ×3 成本档）

## 本司清单

| 项 | 结论 | 证据 |
|---|---|---|
| 回测引擎与共享实现同构 | ✅ | selftest L1：本地回测对 `pool_all` 与 `cb._backtest` 逐位一致 |
| 分区完备（无重无漏） | ✅ | selftest L2：keep ∪ discard == pool |
| 不做前视 | ✅ | selftest L8：调仓网格 phase-0 每 20 bar，信号日 d-1 |
| 随机信号基线 N 登记 | ✅ | 3 种子 + 全池基准 + 2 个 ×3 成本档，trials=11 |
| 成本恒开 | ✅ | 10bp 主档 + 30bp 对照（selftest L6 单调） |
| 确定性 | ✅ | selftest L7：同种子两跑逐位相同 |
| 判词可从数字推出 | ✅ | selftest L9a–d 真值表 + L10 空臂 |

## 未验证（如实）

1. 纯债价值本身来自面板，面板的纯债价值口径未在本面重算（与 r2650 同源）。
2. 价格三分位控制是横截面均值，不是组合回测——它答「价差在不在」，不答「可交易多少」。
3. 不同年份的信用价差可能随信用周期漂移，本面只给全样本与三分位，未做逐年分解。

