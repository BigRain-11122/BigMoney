# 股指基差能吃多少钱（bench cell 6）

generated 2026-12-08T10:22:07+08:00 | 判决 **CAPACITY_OK_AND_SIZED**

规则：单日不超过该合约中位成交量的 1%；持仓不超过中位持仓量的 5%；书规模按 1M 计。

| 品种 | 活跃合约 | 中位日成交(手) | 中位持仓(手) | 每手名义(元) | 1%ADV 容量 | 5%OI 容量 | 容量(取小) | 是书的几倍 | 净carry | 10M 下年收 |
|---|---|---|---|---|---|---|---|---|---|---|
| IC | IC2612 | 116138 | 171340 | 1,517,620 | 1,762,533,516 | 13,001,450,540 | 1,762,533,516 | 1762.5x | 4.161% | 416,100 |
| IM | IM2612 | 174648 | 253337 | 1,474,300 | 2,574,842,836 | 18,674,736,955 | 2,574,842,836 | 2574.8x | 6.005% | 600,500 |

合计容量 4,337,376,352 元 = 4337.4x 书规模。若每腿各买 10M（合计名义 20M、按 12% 保证金约占用 2.4M），两腿年收合计约 1,016,600 元（毛，未扣资金成本）。

## 没有回答的问题

- impact is modelled as a fixed share of median volume, not from a market-impact curve
- margin funding cost is not charged (futures margin earns nothing here)
- OI is taken as a 120-bar median; a crowded quarter would be smaller
