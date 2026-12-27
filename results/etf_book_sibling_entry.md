# 同指数换票面 · 2026-12-18

问题只有一个：**同一篮子在不同代码下卖，今天最便宜的那个要多少溢价？**

口径：溢价 = 价格 / IOPV − 1（同一时点快照，跨境腿继承 IOPV 误差）；节省以**篮子价值**计——同样的现金买 amount/(1+p) 的篮子。

> **这块板来自备用源 `sina_nav_not_iopv`：分母是当日官方公布单位净值，不是 eastmoney 的盘中 IOPV。**本面内部可比（同一把尺子量全体），与在此之前的 IOPV 序列只可粗比。

## 本单逐腿

| 代码 | 名称 | 指数标签 | 溢价% | 家族最便宜 | 差(pp) | 同现金多买篮子(CNY) | 判 |
|---|---|---|---|---|---|---|---|
| 512040 | 价值ETF | — | +0.106 | — | — | — | CANNOT_VERIFY |
| 159209 | 红利质量 | — | +0.249 | — | — | — | CANNOT_VERIFY |
| 510100 | 上证50ETF | — | +0.129 | — | — | — | CANNOT_VERIFY |
| 159207 | 高股息 | — | +0.185 | — | — | — | CANNOT_VERIFY |
| 159758 | 红利50 | — | +0.127 | — | — | — | CANNOT_VERIFY |

**合计：同现金可多买篮子 0 元，占本单 401,616 元 的 0.0%。**

## 同一指数在市场上卖几个价

| 指数 | 成员 | 可交易 | 最便宜 | 最贵 | 价差(pp) | 贴水成员 |
|---|---|---|---|---|---|---|
| NDX100 | 6 | 6 | 513110 +11.60% | 513100 +16.42% | 4.82 | 0 |
| US50 | 1 | 1 | 513850 +7.26% | 513850 +7.26% | 0.00 | 0 |

这些家族里**没有一只贴水**：最便宜的那一档就是**通道价**。书的错误只在「挑了家族里最贵的那只」，不在「买这个指数」——换票能省，但省不掉通道本身的溢价。

## 未验证

- 512040 无法核验：label 价值ETF names no other live ticker on this board (no sibling group)
- 159209 无法核验：label 红利质量 names no other live ticker on this board (no sibling group)
- 510100 无法核验：label 上证50ETF names no other live ticker on this board (no sibling group)
- 159207 无法核验：label 高股息 names no other live ticker on this board (no sibling group)
- 159758 无法核验：label 红利50 names no other live ticker on this board (no sibling group)
- 无法解析标签的名称 1662 个（不合并，只会低估节省）

## 诚实边界

- the label is read from the NAME, not from a fund document: two tickers that carry different words for the same basket are not merged, and under-merging can only understate the saving
- premium = price / 公布单位净值 - 1：这块板由备用源（sina）供给，净值是当日官方公布值，不是 eastmoney 的盘中 IOPV（sina_nav_not_iopv）。这一面内部可比，与 IOPV 序列只可粗比。
- a swap is a different ISIN holding the same index -- tracking difference, fee, size and quotation width are NOT priced here
- the basket gain assumes the cash stays the same; buying the cheaper sibling therefore buys more units, not the same units
- liquidity floor is a session turnover number, not a depth test: a 20M-turning ETF can still be thin at the moment of a 92k order
- this face says nothing about whether the index itself should be bought today
