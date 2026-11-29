# QA 卡 — etf_book_vol_causal（r2298 bm-c）

**面**：`results/etf_book_vol_causal.json`、`research/ETF-BOOK-VOL-CAUSAL.md`、`scripts/etf_book_vol_causal.py`
**父面**：`results/etf_book_vol_promise.json`（判决 THE_BOOK_DELIVERS_MORE_VOL_THAN_IT_PROMISES / KEEPING_THE_PROMISE_COSTS_MONEY，keeper=standing_calibrated 为样本内反事实）
**evidence_cutoff**：2026-11-27
**判决**：THE_RULE_CAN_KEEP_ITS_OWN_PROMISE_CAUSALLY（采纳臂 causal_rms）

## 本面回答什么

承诺 8% 波动、交付 10.51%。父面把「保住承诺」的唯一候选标成样本内反事实，并明确拒绝写进卡。本面问一个可执行的问题：**只用「已经走完的持仓」学到倍率 m，再按 `scale = min(1, 8% / (est × m))` 定仓，交出来的波动是多少、代价多少。**

## 读数（实跑，open-to-open，5 名 / 20 日 / 10bp 边）

| 臂 | 年化 | 波动 | 夏普 | 最大回撤 | 交付/承诺 |
|---|---|---|---|---|---|
| reference_no_target | 14.90% | 16.36% | 0.966 | -16.04% | 2.04x |
| standing_8（已发布） | 10.94% | 10.51% | 1.080 | -10.56% | 1.31x |
| causal_median | 10.98% | 10.10% | 1.124 | -10.44% | 1.26x |
| **causal_rms** | **8.34%** | **8.08%** | **1.072** | **-8.80%** | **1.01x** |
| in_sample_const（钉） | 8.67% | 8.21% | 1.096 | -8.12% | 1.03x |

- 倍率路径（84 个决策）：median 臂中位 m=1.014（几乎不动，隐含目标 7.89%）；rms 臂中位 m=1.374（隐含目标 5.82%），后半 1.361 vs 前半 1.469，漂移 7.4%。
- 对 standing_8 的配对块 bootstrap（20 日块 × 1000 抽）：causal_rms 年化 **-2.60pp [-4.92, -0.50]**、波动 -2.43pp、夏普 -0.008、回撤改善 +1.76pp。
- 结论一句话：**保住 8% 的承诺要付 2.6pp/年的收益（区间显著为负），夏普几乎不变、回撤浅 1.8pp——这是风险偏好选择，不是效率损失。**

## 采纳规则（跑前冻结，见脚本头注）

四条腿：全窗 ±1.0pp / 样本外 ±1.5pp / 夏普不差于 standing_8 超 0.02 / 活跃占比 ≥50% / 漂移 ≤50%；偏好顺序 rms → median（rms 是混合方差目标的代数，median 是「典型一期」的读法）。
逐腿：causal_rms 五腿全 PASS → 采纳；causal_median 全窗与样本外两条 FAIL → 不采纳。

## 同族发现（重要，与 sleeve 面相反）

`scripts/etf_vol_calibration.py`（r1273，12 名袖面）判 median 倍率不够、不采纳。在本面（5 名复合书）median 只把 10.51% 压到 10.10%，而 **rms 压到 8.08%**——超额是**凸性**（波动聚集），中位数吃不到尾巴，rms 才是代数。同一方法在不同书上给出不同结论，正是「倍率口径必须由目标的方差结构决定」的实证。

## 验证

- `--selftest` **8/8**：L1 倍率因果（污染未来 200 bar 后，过去 10 个决策的 m 路径逐位不变）；L2 无已完成持仓时 m 恒等于 1.0；L3 持续 2 倍低估可被学到（m=1.825）；L4a/b/c 决策规则机械可判（全过→采纳 / 波动出带→拦 / 夏普不足→拦）；L5 漂移超限→拦；L6 倍率路径统计算术。
- `--check` **rc0**：页面与面逐字节可重渲染；父面 cutoff 一致（否则 STALE rc3）；六条断言重算全真。
- 钉腿：C1 standing_8 与父面已发布 `standing_60` 四项统计**逐位相等**（1e-9）；C2 常数倍率臂与父面 `standing_calibrated`（样本内反事实）四项统计在 1e-6 内复现——证明本面的 `ratio_hook` 与父面的 `target` 刻度是同一把尺。
- 无提前数据：倍率只由**已完成持仓**结算（复用 r1273 的 `WalkForwardCalibration._settle`），当前决策看不到自己那一期的结果。

## 诚实的边界

- 倍率滞后一个结算间隔，regime 突变时会慢一拍。
- 只测 open-to-open 波动，盘中波动不在本面。
- 因果臂只准减仓（cap 1.0），「允许加杠杆」是另一本未被定价的书。
- **本面的采纳只关于标签**：生产卡定仓仍是 standing_8，换规则需要它自己的面与批准面。
- 未接 S6 链腿（本轮同宿主 CONTENTION rc=3，只落新增文件面）。

## 复现

```
python scripts/etf_book_vol_causal.py run
python scripts/etf_book_vol_causal.py check
python scripts/etf_book_vol_causal.py selftest
```
