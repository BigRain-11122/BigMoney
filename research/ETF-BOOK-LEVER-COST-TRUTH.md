# 那条杠杆死在 20bp，可这个本子真的付得起 20bp 吗

> 面：`results/etf_book_lever_cost_truth.json`（`evidence_cutoff=2026-12-10`）· 工具：`scripts/etf_book_lever_cost_truth.py`（run / check / selftest）
> 上游：`etf_book_concentration_levers`（判决留了一句「过门取决于成本假设」）× `etf_book_cost_tape` / `etf_spread_calibration`（价差是量出来的，不是假设的）

## 一句话

rebal=10 这条臂在它自己成交的那些名字上，按各名高低价量出来的成本是 5.29 bp/边（每名取自己 p75 的上界口径 7.68 bp），它的门在 16.33 与 16.41 bp/边 之间翻转，所以当时那个 20 bp 压力测试相当于实测成本的 3.8 倍——实测离破门点还有 3.09 倍余量，「过门取决于成本假设」这句话加上价格刻度后不成立。

## 为什么这一格之前没人答

杠杆面做成本压力测试时把收费翻倍到 20 bp/边，臂就掉回 CONDITIONAL，于是它在判决里写下「过门取决于成本假设」。可**「20bp」本身从来没被量过**——那是把假设值乘二，不是这本子真会付的钱。价差面已经给出了答案的另一半（n12 卡实测 5.81 bp/边、各名 p75 口径 9.05 bp），但那是另一本书。这一格把两件事接上：**这条臂自己成交的那些名字，按它们自己的高低价算，付多少；它的门又在多少 bp 处才真的翻。**

## 读数

| 口径 | rebal=20（对照） | rebal=10（杠杆臂） |
|---|---|---|
| 等效成本（量出来的，bp/边） | 4.59 | 5.29 |
| 定价到的决策数 / 总决策 | 85 / 85 | 168 / 169 |
| 累计换手 | 91.05 | 158.90 |
| 成交过的名字数 | 124 | 161 |

杠杆臂在**实测成本 5.29 bp** 上的判决：CAGR +13.90% / 夏普 1.327 / 最大回撤 -9.97% / top-2 0.6330 / **ADMIT**。

成本阶梯（同一条臂，只换收费）：

| bp/边 | CAGR | 夏普 | top-2 | 判词 |
|---|---|---|---|---|
| 5.0 | +13.98% | 1.333 | 0.6316 | ADMIT |
| 8.0 | +13.20% | 1.267 | 0.6470 | ADMIT |
| 10.0 | +12.68% | 1.222 | 0.6582 | ADMIT |
| 12.0 | +12.17% | 1.177 | 0.6703 | ADMIT |
| 15.0 | +11.40% | 1.110 | 0.6904 | ADMIT |
| 20.0 | +10.14% | 0.998 | 0.7298 | CONDITIONAL |
| 25.0 | +8.89% | 0.885 | 0.7792 | CONDITIONAL |
| 30.0 | +7.65% | 0.772 | 0.8432 | CONDITIONAL |
| 40.0 | +5.21% | 0.547 | 1.0583 | CONDITIONAL |

**破门点**：最后一次 ADMIT 在 **16.33 bp**，第一次非 ADMIT 在 **16.41 bp**（二分分辨率 0.08 bp；阶梯全程单调=True）。

## 怎么读这张表

- **「取决于成本假设」这句话本身要有一个价格刻度。** 20 bp 是实测成本的 **3.78 倍**；如果这个倍数不在真实价格里出现，那么「成本一翻就掉门」不是风险，是压力测试的写法。
- **实测成本是上界，不是下界。** 高低价估计把当日波动也算进价差，`etf_spread_calibration` 量过日线读数是工具自己刻度的 ~2.4 倍。所以「实测 < 破门点」是一个**偏保守**的结论，而「实测 > 破门点」才是硬证据。
- **换手翻倍不等于成本翻倍。** 10 日调仓换手总量比 20 日高多少，看表里两列的换手，不要用「调仓次数 ×2」推。

## 未验证（如实）

- the tape is a high/low estimator, not a quote tape: it is an upper reading of the effective spread (etf_spread_calibration measured ~2.4x for the daily reading), so a measured cost above the breakpoint would be strong evidence, and a measured cost below it is the weaker claim this face makes
- the gate is one frozen rule (candidate_year_gate) on one book; a different safer gate would move the breakpoint and this face does not re-tune it
- the breakpoint is located by bisection, which assumes the gate is monotone in cost between the bracket endpoints; the coarse ladder is printed so a reader can see whether that assumption held across the whole range

## 判负/重开条件

这条杠杆若要在生产上被采纳，还须过：①集中度门之外的年门（本面直接用的是同一冻结门）；②容量面（12 只 / 2,000 万本金口径）；③实盘前的人工终审。任一不成立，保持 CONDITIONAL。
