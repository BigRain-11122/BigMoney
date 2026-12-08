# 商品 TSMOM 能吃多少钱（容量与冲击面）

generated 2026-12-08T11:56:02+08:00 | 判决 **CAPACITY_OK_FOR_THIS_BOOK**

规则：单日不超过该品种 120 日中位成交量的 1%；持仓不超过中位持仓量的 5%；名义=价格 x 合约乘数。需求侧按卡自己的配方（tsmom 250d、跳过 21d、目标波动 8%）重算毛名义，不是按书的本金 1M 硬比。

| 品种 | 中位日成交(手) | 中位持仓(手) | 每手名义(元) | 1%ADV | 5%OI | 容量(取小) | 今天该书要的名额 | 容量/名额 |
|---|---|---|---|---|---|---|---|---|
| AU | 236,919 | 167,740 | 897,270 | 2,125,803,111 | 7,525,425,922 | 2,125,803,111 | 196,994 | 10791.2x |
| RB | 704,573 | 1,742,068 | 30,705 | 216,339,293 | 2,674,510,665 | 216,339,293 | 505,703 | 427.8x |
| SC | 132,176 | 35,721 | 590,200 | 780,105,703 | 1,054,141,465 | 780,105,703 | 80,737 | 9662.3x |

今天 8% 目标下的毛名义 = **0.7834x 本书**（2026-12-07），合计需要 783,400 元名义；三品种合计容量 3,122,248,107 元 = **3985.5x 这本书**。

## 没有回答的问题

- impact is a fixed share of median volume, not a market-impact curve
- margin funding cost is not charged; the 8% vol target ignores the lot-size floor
- the commodity sleeve trades one continuous series per product, so roll slippage beyond the 1% ADV rule is not separately modelled
- median volume/OI over 120 bars hides crowded days; a squeezed session is smaller
