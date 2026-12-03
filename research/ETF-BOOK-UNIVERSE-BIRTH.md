# ETF 书的 11.5% 需不需要「当时还不存在的基金」？

**判决面**：`results/etf_book_universe_birth.json`（生成 2026-12-04 05:47，面板尾 bar 2026-12-03）
**工具**：`scripts/etf_book_universe_birth.py`（`run` / `check` / `selftest`，selftest 9/9）
**接线**：`Tools/s6_chain_bmc.py` 腿 `etf_book_universe_birth`（check 1.2s，run ~75s）

## 问题从哪来

生产候选（去债池 + 8% 波动目标，全窗 11.48%）是在一个**只含今天还在市**的 ETF 面板上选出来的。
`etf_book_cohort_age`（r2443）已答了其中一半：钱不是来自「买进来时还很年轻的基金」（3 年门槛只少 0.96pp）。
剩下的一半是另一句话——**这本 11.5% 是不是靠在 2020 年根本不存在的产品上赚的**（面板 1542 只里 1350 只
的第一根 bar 在 2020-01-01 之后），以及**是不是几只票轮着买单**。

## 方法（复用既有引擎，零重实现）

四个臂全部走 `etf_robust_pf.open_to_open_equity`（收盘决策 → 次日开盘成交 → 持有到下次开盘，N5/R20/10bp，
8% 波动目标，去债池 1542 只，翻转修复 169 格）：

| 臂 | 宇宙 |
|---|---|
| `all_vt08` | 全部（生产候选，用来自证与已发布 11.48% 一致） |
| `existed_at_start` | 只在窗口首根 bar 就有价的 192 只 → 155 只有效 |
| `born_after_start` | 互补集：首根 bar 在 2020-01-01 之后的 1350 只 → 698 只有效 |
| `all_minus_top3` | 生产规则，但**禁掉最常被选中的三只**（名单来自生产规则的选票普查，不含量仓） |

出生切分只用每只票自己的首根 bar，决策时点可得，因果干净。

## 读数

| 臂 | 年化 | 夏普 | 最大回撤 | 最差年 | 负年 | IS(≤2023) | OOS(2024+) |
|---|---|---|---|---|---|---|---|
| all_vt08 | **11.48%** | 1.131 | -10.2% | +1.1% | 0 | 6.15% | 19.23% |
| existed_at_start | **12.09%** | 1.169 | -10.5% | +3.4% | 0 | 6.26% | 20.61% |
| born_after_start | 7.64% | 0.859 | -17.8% | -11.2% | 1 | 1.70% | 16.37% |
| all_minus_top3 | 10.83% | 1.095 | -10.2% | +0.2% | 0 | 5.95% | 17.92% |

- `existed_gap_pp = +0.61`：只买 2020 年就已经在市的基金，年化**更高**（12.09%），最差年也更好（+3.4% vs +1.1%）。
- `born_share_of_cagr = 0.67`：新上市那一半单跑只有 7.64%，回撤 -17.8%——新菜单不是钱源。
- `top3_gap_pp = -0.65`，`top3_slot_share = 16.7%`：禁掉最常被选中的三只，只少 0.65pp；它们合计只占五格选票的 1/6。
- 判决：`NO_NEW_PRODUCT_EFFECT | SPREAD_ACROSS_NAMES`。

## 这张面**测不了**什么（如实写）

2020 年在市、后来清盘/合并的基金**根本不在这个面板里**，所以没有任何一臂能减掉它们的亏损——
这是幸存者偏差里真正无法从本数据估计的那一块，本面不冒充已经处理。

## 复跑

```
python scripts/etf_book_universe_birth.py selftest   # 9/9
python scripts/etf_book_universe_birth.py check      # OK / STALE / CHECK FAILED
python scripts/etf_book_universe_birth.py            # ~75s 重算四臂
```
