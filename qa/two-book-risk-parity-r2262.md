# QA — two_book_risk_parity (r2262, bm-c, contention round)

验收对象：`scripts/two_book_risk_parity.py` + `results/two_book_risk_parity.json`
+ `research/TWO-BOOK-RISK-PARITY.md`

回答的问题：`research/TWO-BOOK-JOINT-DRAWDOWN.md` 自己写下的两条欠账——
①「70/30 是唯一让最坏水位比单开 ETF 更浅的权重」（**但这个比较没对齐风险**）；
②「50/50 是等钱不是等风险，等风险权重本面没解」。

## 1. 自检（机制层）

```
python scripts/two_book_risk_parity.py --selftest
=> 13/13 PASS   rc=0
```

覆盖：等波动 → 反波动权重恰 0.5；波动比 2:1 → 两倍钱给稳的那本（0.666667）；
**权重 1.0 必须还原成那本书**（0.850912401 == 0.850912401）；月重置的换手成本确实记账；
`vol_match` 落在目标波动上（want 0.1582 / got 0.1577）；`vol_match` 永不放大（k=1 封顶）；
**无前视**（把 2022-06-01 之后的收益整体 +5% 毒化，之前的 29 个月权重逐位不变）；
滚动权重确实在变（40 个不同值）；判词把三个阈值档映成各自的词；读不出的权重印
`UNREADABLE`/`WEIGHT_UNREADABLE` 而不是 0；零波动不给无穷权重；
**同一权重走「调度表」与走「固定格」必须同解**；
**跨实现腿：本面的组合器必须逐位复现父面 `two_book_joint_drawdown._combo`
（gap=0.000e+00）**——账不是两套。

## 2. 面自洽（check）

```
python scripts/two_book_risk_parity.py --check
=> check ok: inputs match, advantage arithmetic recomputes, verdicts follow thresholds   rc=0
```

三条腿：①输入摘要（ETF 目录 + 转债面板字节/mtime）与本面记的相符，否则 `STALE FACE_BEHIND_INPUT`；
②`advantage_pp` 必须逐项等于 `combo_maxdd - etf_alone_maxdd`；③判词必须由声明阈值+面内数字重算得出；
另加一条硬门：**任何 `k > 1` 都判红**（本面不许借风险）。

## 3. 负控（六态实跑，均在副本上做，真面未被写坏）

```
python qa/two_book_risk_parity_negctl.py
=> NEGCTL ALL PASS
untouched              rc=0  OK
verdict flipped        rc=3  OK   verdicts drifted
advantage arithmetic   rc=3  OK   verdicts drifted
leverage smuggled in   rc=3  OK   k=1.250000 > 1 (leverage is not allowed)
stale inputs           rc=3  OK   now: {...cb_panel_bytes 25443561...}
restored               rc=0  OK
```

## 4. 关键读数（共窗 2020-01-06 → 2026-11-27，1671 个收益日）

- **这一比无法向上对齐**：把 70/30 抬到 ETF 的 10.63% 波动需要 k=**1.212** 的杠杆。本面拒绝杠杆，
  所以只能把所有曲线一起往下压到「可达刻度」。
- **可达刻度 8.53%**（七条曲线里最低的实测波动，谁都不会被 k 封顶卡住）：
  70/30 年化 **8.86%** vs ETF 单开 **8.07%**（+0.79pp）；夏普 **1.078** vs **0.989**（+0.089）；
  最深回撤 **-9.09%** vs **-8.18%** → 组合**深 0.91pp**。判词 `THE_SHALLOWNESS_WAS_MOSTLY_LESS_RISK`。
- **生产 8% 刻度**：年化 8.31% vs 7.57%（+0.74pp）；夏普 1.078 vs 0.989（+0.089）；
  回撤 -8.54% vs -7.68% → 组合**深 0.86pp**。
- 结论：上一面的 `-9.34% vs -10.11%`（浅 0.77pp）几乎没有超出「少承担 1.86pp 波动」应有的回报；
  **70/30 买到的是更高的夏普（0.989 → 1.078），不是更浅的水**。
- **等钱 vs 等风险**：全窗反波动（神谕）权重 = ETF **55.28%** / 转债 **44.72%**，
  与 50/50 只差 5.28pp → 判 `MONEY_EQUAL_IS_ALREADY_ROUGH_RISK_EQUAL`（两本波动 10.63% vs 13.14% 差别不大）。
- **估计误差的价钱**：可实现版（滚动 60 根、每月首 bar 定权、无前视）权重均值 52.92%、
  区间 29.66%~78.17%；年化 7.98% vs 神谕 8.63%（**-0.65pp**），回撤 -13.85% vs -12.18%（-1.67pp），
  夏普 0.978 vs 1.030。其换手成本 82 次重置共 0.73%（固定权重只 0.10%~0.12%）。
  判 `ESTIMATING_THE_WEIGHT_COSTS_RETURN`。

## 5. 已披露的设计修正（不是调阈值）

首版把「ETF 单开的实测波动」当作统一刻度，结果 70/30 的 `k` 被 1.0 封顶 → 那一行实际没有做任何
对齐，只是把父面的 0.77pp 原样印了一遍（**假对齐**）。修法是把统一刻度改成**所有曲线都能达到的
最低波动**（8.53%），并额外保留 8% 生产刻度；阈值（1pp / 0.10）**未改**。

姊妹自捕：`unreachable_ruler` 首版把 `etf_alone` 自己判成「需要杠杆」（用舍入到 6dp 的 vol 当分子、
未舍入的当分母，比值 1.0000094 > 1+1e-9）——改成两侧同源（都走 `realized_vol`）后归零。

## 6. 未做／未验证（如实）

- 未接链：本面不进 S6 链（contention round，共享面禁改）；未加冒烟腿（`smoke_test.py` 是共享面）。
- 未做：等风险权重之外的 RP 口径（风险贡献相等、协方差收缩、带约束最优化）；标的级重叠检查；
  杠杆 >1 的情形（明确不做）；两本执行时钟不同源（ETF 次日开盘建仓 / 转债次日收盘成交）未校正。
- 现金按 0% 记（保守口径，对两侧同向不利）。
- 未对已发布的上一面判词做任何改写；`70/30` 是上一面点名的候选，本面没有重新挑选权重。

## 7. 记账

脚本 1 / JSON 面 1 / 页面 1 / QA 卡 1 / 负控脚本 1 / 轮报告 1 = 6 处（含负控证据脚本；
纯记账行 0 处）。
