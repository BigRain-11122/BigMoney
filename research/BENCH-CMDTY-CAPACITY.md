# 商品 TSMOM 能吃多少钱（容量与冲击面）

generated 2026-12-11T02:21:14+08:00 | 判决 **CAPACITY_OK_FOR_THIS_BOOK**

规则：单日不超过该品种 120 日中位成交量的 1%；持仓不超过中位持仓量的 5%；名义=价格 x 合约乘数。需求侧按卡自己的配方（tsmom 250d、跳过 21d、目标波动 8%）重算毛名义，不是按书的本金 1M 硬比。

| 品种 | 中位日成交(手) | 中位持仓(手) | 每手名义(元) | 1%ADV | 5%OI | 容量(取小) | 今天该书要的名额 | 容量/名额 |
|---|---|---|---|---|---|---|---|---|
| AU | 237,380 | 167,344 | 894,690 | 2,123,819,595 | 7,486,050,168 | 2,123,819,595 | 196,994 | 10781.1x |
| RB | 702,490 | 1,742,068 | 30,680 | 215,524,085 | 2,672,333,079 | 215,524,085 | 505,703 | 426.2x |
| SC | 132,176 | 35,092 | 590,200 | 780,105,703 | 1,035,579,675 | 780,105,703 | 80,737 | 9662.3x |

今天 8% 目标下的毛名义 = **0.7834x 本书**（2026-12-10），合计需要 783,400 元名义；三品种合计容量 3,119,449,383 元 = **3981.9x 这本书**。

## 没有回答的问题

- impact is a fixed share of median volume, not a market-impact curve
- margin funding cost is not charged; the 8% vol target ignores the lot-size floor
- the commodity sleeve trades one continuous series per product, so roll slippage beyond the 1% ADV rule is not separately modelled
- median volume/OI over 120 bars hides crowded days; a squeezed session is smaller
