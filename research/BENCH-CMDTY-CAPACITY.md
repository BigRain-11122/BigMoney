# 商品 TSMOM 能吃多少钱（容量与冲击面）

generated 2026-12-27T15:58:54+08:00 | 判决 **CAPACITY_OK_FOR_THIS_BOOK**

规则：单日不超过该品种 120 日中位成交量的 1%；持仓不超过中位持仓量的 5%；名义=价格 x 合约乘数。需求侧按卡自己的配方（tsmom 250d、跳过 21d、目标波动 8%）重算毛名义，不是按书的本金 1M 硬比。

| 品种 | 中位日成交(手) | 中位持仓(手) | 每手名义(元) | 1%ADV | 5%OI | 容量(取小) | 今天该书要的名额 | 容量/名额 |
|---|---|---|---|---|---|---|---|---|
| AU | 246,392 | 168,718 | 887,920 | 2,187,768,286 | 7,490,426,526 | 2,187,768,286 | 194,770 | 11232.6x |
| RB | 708,009 | 1,743,961 | 30,550 | 216,296,750 | 2,663,900,428 | 216,296,750 | 512,411 | 422.1x |
| SC | 132,176 | 32,666 | 590,200 | 780,105,703 | 963,988,415 | 780,105,703 | 97,187 | 8026.9x |

今天 8% 目标下的毛名义 = **0.8044x 本书**（2026-12-25），合计需要 804,400 元名义；三品种合计容量 3,184,170,739 元 = **3958.4x 这本书**。

## 没有回答的问题

- impact is a fixed share of median volume, not a market-impact curve
- margin funding cost is not charged; the 8% vol target ignores the lot-size floor
- the commodity sleeve trades one continuous series per product, so roll slippage beyond the 1% ADV rule is not separately modelled
- median volume/OI over 120 bars hides crowded days; a squeezed session is smaller
