<!-- ETF-BOOK-POOL-ORIGIN:BEGIN -->

generated 2026-11-29T15:24:24+08:00 | evidence_cutoff 2026-11-27

# 这本书的钱，有多少来自「当年还不存在」的品种

**判词**：`POOL_WIDENED_5.7x` / `LOCK2020_CAGR_MINUS_0.73pp` / `WIDTH262_CAGR_MINUS_0.04pp`

这本书所有公开数字都从 2020-01-01 起算，而今天支撑它们的是 **1648** 条日线。读者完全有理由读成「我们一直在 1648 只里选」。面板不是这样：2020-01-01 当天只有 **225** 只有 tape，2020 年中在交易 277 只，2026 年中 1576 只。**池宽 5.7 倍**，其中 355 条日线是 2025 年才开始记录的。

## 一、票池是怎么长出来的

| 月末 | 当天在交易 | 已停止（退市痕迹） |
|---|---|---|
| 2020-06-30 | 277 | 0 |
| 2021-06-30 | 433 | 0 |
| 2022-06-30 | 635 | 0 |
| 2023-06-30 | 765 | 0 |
| 2024-06-30 | 947 | 0 |
| 2025-06-30 | 1190 | 0 |
| 2026-06-30 | 1576 | 0 |

第三列在这七年里**恒为 0**：面板只留活到今天的标的，清盘的那些 ETF 从来没被写下来。这不是本文的疏忽，是数据面的结构性缺口（见第四节）。

## 二、三个臂，同一个引擎、同一个格子（N5/R20/10bp）

| 臂 | 年化 | 夏普 | 最大回撤 | 回撤谷底 | 每期换手 | 读法 |
|---|---|---|---|---|---|---|
| A 全池（现状） | +7.12% | 0.748 | -13.14% | 2020-03-17 | 1.26 | 每天在当日可得集里选 top5 |
| B 锁池 225（2020-01-02 已上市） | +6.39% | 0.647 | -13.14% | 2020-03-17 | 1.22 | 此后新上市一律不许进 |
| C 宽度 262（每期随机抽，10 次中位） | +7.08% | 0.729 | -13.14% | -- | -- | 测「宽池本身是不是 alpha」 |

**A 比 B 多**：年化 +0.73pp、夏普 +0.101、最大回撤 +0.00pp。

三臂回撤一字不差、谷底同在 2020-03-17，原因写在池曲线里：那是 2020 年 3 月，全池在交易的只有 277 只，而 B 的 225 只占了其中 81%——两臂在那一段持仓几乎必然相同。**这本书最疼的时刻，恰好是它最窄的时刻**；池子长到 1576 只之后回撤再没刷新过。

这三行放在一起读，结论和预期相反地**对这本书有利**：

1. **不靠新品**。禁止此后上市的 1423 只进入持仓、只留 2020 年初就存在的 225 只，年化只少 0.73pp，夏普只少 0.101，回撤不变。这本书的选品能力不建立在「后来才有得买」上。
2. **宽池不是 alpha**。把池子每期随机砍到 262 只（2020 年的宽度），年化 7.08% 对全池 7.12%，差 0.04pp——池宽从 277 长到 1576 只这件事本身几乎不发钱，发钱的是排名规则。
3. **引擎不偷看未来**。253 个决策日、1169 次选中里，选中当日还没有 tape 的标的 **0** 次。

所以池宽 5.7 倍这件事，正确的读法是：**读者不必怀疑历史收益是「拿后来才有的品种」编出来的**；要怀疑的是另一半——面板里看不到当年清盘死掉的那些 ETF（见第四节）。

## 三、未来泄漏检查（引擎必须过）

| 项 | 值 |
|---|---|
| 检查的决策日 | 253 |
| 选中的标的次数 | 1169 |
| **选中当日尚无 tape 的标的** | **0** |

## 四、这张面拒绝宣称什么

- survivorship cannot be corrected from inside the panel: only 6/1648 tapes stop before the newest bar, which is itself the evidence that delisted funds were never written down
- the frozen-pool arm keeps each name's rank from the wider board; it answers 'what if only these 225 were ever eligible', not 'how did these 225 rank among themselves in 2020'
- all three arms ride run_next_open (the leg engine). The published book rides etf_robust_pf.open_to_open_equity, whose N5/R20/10bp bare cell prints a different absolute level (9.13% vs this face's 7.12%); only the A-B-C *relative* differences are same-ruler here. Do not quote this face's A as the book's published return.

<!-- ETF-BOOK-POOL-ORIGIN:END -->
