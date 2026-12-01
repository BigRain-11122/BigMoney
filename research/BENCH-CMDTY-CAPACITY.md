# 商品 TSMOM 能吃多少钱（容量与冲击面）

generated 2026-12-01T02:09:00+08:00 | 判决 **CAPACITY_OK_FOR_THIS_BOOK**

规则：单日不超过该品种 120 日中位成交量的 1%；持仓不超过中位持仓量的 5%；名义=价格 x 合约乘数。需求侧按卡自己的配方（tsmom 250d、跳过 21d、目标波动 8%）重算毛名义，不是按书的本金 1M 硬比。

| 品种 | 中位日成交(手) | 中位持仓(手) | 每手名义(元) | 1%ADV | 5%OI | 容量(取小) | 今天该书要的名额 | 容量/名额 |
|---|---|---|---|---|---|---|---|---|
| AU | 230,885 | 170,736 | 900,300 | 2,078,657,655 | 7,685,703,548 | 2,078,657,655 | 194,220 | 10702.6x |
| RB | 704,573 | 1,742,068 | 30,750 | 216,656,351 | 2,678,430,319 | 216,656,351 | 417,685 | 518.7x |
| SC | 132,176 | 35,721 | 585,950 | 774,488,202 | 1,046,550,646 | 774,488,202 | 76,116 | 10175.1x |

今天 8% 目标下的毛名义 = **0.688x 本书**（2026-11-30），合计需要 688,000 元名义；三品种合计容量 3,069,802,208 元 = **4461.9x 这本书**。

## 没有回答的问题

- impact is a fixed share of median volume, not a market-impact curve
- margin funding cost is not charged; the 8% vol target ignores the lot-size floor
- the commodity sleeve trades one continuous series per product, so roll slippage beyond the 1% ADV rule is not separately modelled
- median volume/OI over 120 bars hides crowded days; a squeezed session is smaller
