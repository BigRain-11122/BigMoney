# 上限的第二把尺子：不读第一个声音的读数

> 生成：2026-12-12T19:53:47+08:00 ｜ 证据截至：2026-12-11 ｜ 判词：`INDEPENDENT_RULER_ARITHMETIC_HOLDS`

## 一句话

这本书在 5% 参与率下、尾 120 个会话里，最多装得下 **13,881,650 元**（绑定 159758，2026-08-17）。

签进去 1,000,000 元时，能买进股票的钱最多 **5,582,325 元**（上限 × k_now = 13,881,650 × 0.402137）。

## 为什么这一面要单独存在

见证面（`etf_book_money_face_witness`）会问：印同一个钱字段的几张面里，有**几个独立声音**？r2826 的答案是：上限只有**一个根**（thin_day_census），另外三张面要么 import 它，要么整块抄它的产物。一面四张嘴不算四次作证。

这一面不 import 那个根、也不读任何 `results/etf_book_*.json`：它从 ticket 的权重和日线的 `amount` 列独立重算，并且用**两种遍历路径**互证——

| 路径 | 读数 | 绑定 | 日期 |
|---|---|---|---|
| 按名遍历（每只名自己的最薄一天） | 13,881,650 | 159758 | 2026-08-17 |
| 按日遍历（每天最薄的那只名） | 13,881,650 | 159758 | 2026-08-17 |

两条路径差 0.0000 元（容差 0.5 元）。一致才发布；不一致这一面拒绝给数（rc3）。

## 口径（写明，不藏）

- one-shot build, not a rebalance: this is a capital cap, not a rebalance size
- traded value (amount column), 5% participation, trailing sessions per name
- no future bars: rows after priced_bar are dropped before anything else
- the cash leg does not trade and is excluded by weight > 0
- a name that did not trade does not constrain that session (suspensions make this reading optimistic; printed, not hidden)

## 未验证

- ADV is daily traded value, not an intraday depth model; the opening auction is assumed to carry the day's pace
- one-shot build: no prior position to sell, so this is not a rebalance cap
- sessions are the union of names' sessions

