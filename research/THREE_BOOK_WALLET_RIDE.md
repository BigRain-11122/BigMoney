# 三书钱包：持有它到底是什么感觉

面：`results/three_book_wallet_ride.json` · 脚本：`scripts/three_book_wallet_ride.py` · 证据截止：2026-12-03

> On the last bar (2026-12-03) the book stands -5.19% below its own high of 1.6677 set on 2026-01-29 (308 days ago). Held for a year from every one of 1426 start dates on the parent's own window, the recommended wallet returns a median 6.70% and a middle 80% between 1.42% and 17.91% on a 1000000 seed (+67036 / +14199 / +179146 CNY); 4.4% of starts end below their own start, the worst ends at -4.40%. The path matters more than the average: the book sits below its previous high on 91% of days, its longest such spell runs 207 bars (307 calendar days, 2022-03-10 to 2023-01-11), and the deepest hole is -6.53% on 2026-11-26, never fully recovered inside this window. Over two years the median is 14.41% with 0.0% of starts losing.

## 1. 父面给了数，没给路

`three_book_wallet` 印的是 6.51%/年、夏普 1.060、最差年 -4.03%——三个都是「全窗平均」的函数。读者真正要问的是另一句：**我从今天开始拿，一年后最可能看到多少，最差呢，中间熬不熬得住。**本面不重算任何一本书，只把父面那三条已发布的序列按 65/35/0 拼起来，把路径量一遍。

窗口 2020-01-06 → 2026-12-03（1675 根 bar）。四条臂、同一批行、同一把尺。

## 2. 今天这只钱包站在哪里

| 量 | 值 |
|---|---|
| 最新 bar | 2026-12-03 |
| 净值（起点=1） | 1.5812 |
| 自身的最高点 | 1.6677（2026-01-29） |
| 现在离开前高 | **-5.19%**（308 个日历天、203 根 bar） |

今天不是最深的一格（整窗最深 -6.53% 在 2026-11-26）。

## 3. 持有一年，结果是区间不是数字

| 臂 | 权重 ETF/转债/carry | 年化 | 夏普 | 波动 | 1 年起数 | 中位 | p10 | p90 | 亏钱起点 | 最差 |
|---|---|---|---|---|---|---|---|---|---|---|
| wallet | 65% / 35% / 0% | 6.90% | 1.122 | 6.12% | 1426 | 6.70% | 1.42% | 17.91% | 4.4% | -4.40% |
| carry_alone | 0% / 0% / 100% | 11.94% | 1.450 | 8.00% | 1426 | 11.66% | 3.89% | 20.86% | 0.1% | -1.11% |
| etf_cb_equal | 50% / 50% / 0% | 6.35% | 1.074 | 5.90% | 1426 | 6.74% | 0.97% | 15.81% | 6.7% | -6.18% |
| ungated | 35% / 15% / 50% | 9.63% | 1.889 | 4.93% | 1426 | 9.58% | 4.00% | 17.02% | 0.3% | -0.64% |

**四条臂的波动不一样，所以上表的区间不能横向相减。** 唯一能横着读的是「区间宽度按各自年化波动折算成几个 sigma」——同一条风险单位下，谁的带子更窄：

| 臂 | 1 年区间宽度（自身 sigma） |
|---|---|
| wallet | 2.70 |
| carry_alone | 2.12 |
| etf_cb_equal | 2.52 |
| ungated | 2.64 |

## 4. 换一个持有期，带子怎么变

| 持有期 | 中位 | p10 | p90 | 亏钱起点 | 最差 | 最好 |
|---|---|---|---|---|---|---|
| 3m | 1.50% | -1.77% | 5.68% | 27.0% | -4.51% | 13.32% |
| 6m | 3.65% | -1.26% | 9.33% | 22.4% | -4.88% | 16.15% |
| 1y | 6.70% | 1.42% | 17.91% | 4.4% | -4.40% | 29.34% |
| 2y | 14.41% | 5.08% | 32.93% | 0.0% | 0.07% | 41.59% |

## 5. 一百万放进这只钱包，一年后大概看到什么

| 读数 | 金额（元，对 1,000,000 本金） |
|---|---|
| p10（十次里最差那次附近） | +14,199 |
| 中位 | +67,036 |
| p90（十次里最好那次附近） | +179,146 |

## 6. 路有多长：水下时间与爬坑

| 量 | 值 |
|---|---|
| 处于前高之下的日子占比 | 90.5% |
| 最长一段水下 | 207 根 bar（307 个日历天） |
| 那一段 | 2022-03-10 → 2023-01-11 |
| 最深的坑 | -6.53%（2026-11-26） |
| 从坑底爬回前高 | 本窗内没有再回前高 |

## 7. 判词

`A_YEAR_IS_A_RANGE_NOT_A_NUMBER`

依据：1 年期 4.4% 的起点是亏的，p90/p10 = 12.62。这与父面「夏普 1.060」并不矛盾——夏普是对数收益的比值，区间是路径的形状；同一本书可以既有不错的夏普，又有很宽的带子。

## 8. 本面不证明什么

- the distribution of a past window is not a forecast: this is the shape a person would have sat through, 2020-2026
- no strategy is recomputed here -- all three books come from three_book_wallet.load_books(), same primitives the parent uses
- the arms carry different realised vol, so their absolute ranges are not comparable; range_in_own_sigmas is the only cross-arm reading printed
- carry is the hedged excess, gross of the hedge leg's cost; a real hedge needs a second account (parent caliber, not re-estimated)
- no rebalancing cost beyond what each book already books; the wallet's weights are held, not traded

## 9. 复跑与守卫

```
python scripts\three_book_wallet_ride.py run       # 重算并写面
python scripts\three_book_wallet_ride.py check     # 上游动了=STALE(rc3)；自相矛盾=CHECK FAILED(rc2)
python scripts\three_book_wallet_ride.py selftest  # 离线自检
```

`check` 的三件事：①任何上游面（父面 / 三本书 / 面板）字节或 mtime 变了 → `STALE`；②钱包臂必须逐位复现父面 `best_inside_gate`（cagr/sharpe/vol/maxdd 容差 5e-6）——不等说明引用了另一把尺子，=`CHECK FAILED`（不带 STALE 字样）；③bar 数必须等于父面窗口 bar 数。

