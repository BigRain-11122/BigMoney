# The size the permission refuses vs the size the desk orders

- 判定：**ORDER_EXCEEDS_PERMISSION_BUT_WIRED**
- 决策日：2026-12-09 ｜ 票据：TICKET-2026-12-09.json ｜ 证据截止：2026-12-09

## 一句话

the ticket orders k=0.431646 (CNY 431,180) against a permission of 0.402137 (CNY 401,671) -- CNY 29,509 over -- and 18 module(s) read the permission, 2 of which apply the trim: scripts/etf_book_ceo_page.py, scripts/etf_book_order.py

## 两侧的数

| 读数 | k | 风险腿金额 CNY |
|---|---|---|
| 票据将下单 | 0.431646 | 431,180 |
| 权限允许 | 0.402137 | 401,671 |
| 差额 | 0.029509（2.95pp） | 29,509 |

## 逐腿削减（the 11-06 pick set; the 11-11 decision bar re-derives the names, so these rows are illustrative while the sleeve total is exact）

| 代码 | 价 | 现手数 | 目标手数 | 卖出手数 | 卖出 CNY |
|---|---|---|---|---|---|
| 512040 | 1.216 | 709 | 660 | 49 | 5,958 |
| 159209 | 1.083 | 797 | 741 | 56 | 6,065 |
| 510100 | 2.901 | 297 | 276 | 21 | 6,092 |
| 159207 | 1.218 | 708 | 659 | 49 | 5,968 |
| 159758 | 1.022 | 844 | 786 | 58 | 5,928 |

- 卖出手数合计 233 手，金额 CNY 30,011；整手取整后 k=0.401635（不超过权限）

## 削减的代价

- 交易成本（8bp 单边 × 卖出额）：CNY 24.01
- 释放现金的回购收益：年化 CNY 280.34（GC001 0.95%，2026-12-08 收盘）
- 若风险腿维持 book_realized 的已实现年化：少赚 CNY 3,246/年
- 若风险腿维持 same_beta_benchmark 的已实现年化：少赚 CNY 525/年
- give-up is the sleeve's own realized CAGR minus the observed repo rate on the trimmed amount: an ex-post reading, not a forecast, and it is the price of obeying a gate that failed on concentration, not a return estimate

## 未测

- the year gate on the trimmed book: a smaller k is not automatically a passing book (r1438/r1450: the wrapper's yearly shape has never been through it)
- whether the 11-11 pick set changes names: the trim ratio holds at the sleeve level, the per-leg rows do not survive a re-pick
- the carry accrual path: one observed GC001 close is used for the annualised figure; a holiday gap accrues more days than the rate implies

