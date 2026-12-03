# 股指基差能吃多少钱（bench cell 6）

generated 2026-12-03T05:22:02+08:00 | 判决 **CAPACITY_OK_AND_SIZED**

规则：单日不超过该合约中位成交量的 1%；持仓不超过中位持仓量的 5%；书规模按 1M 计。

| 品种 | 活跃合约 | 中位日成交(手) | 中位持仓(手) | 每手名义(元) | 1%ADV 容量 | 5%OI 容量 | 容量(取小) | 是书的几倍 | 净carry | 10M 下年收 |
|---|---|---|---|---|---|---|---|---|---|---|
| IC | IC2612 | 115534 | 171340 | 1,523,940 | 1,760,676,459 | 13,055,593,980 | 1,760,676,459 | 1760.7x | 4.15% | 415,000 |
| IM | IM2612 | 173101 | 250152 | 1,485,960 | 2,572,219,049 | 18,585,830,445 | 2,572,219,049 | 2572.2x | 5.982% | 598,200 |

合计容量 4,332,895,508 元 = 4332.9x 书规模。若每腿各买 10M（合计名义 20M、按 12% 保证金约占用 2.4M），两腿年收合计约 1,013,200 元（毛，未扣资金成本）。

## 没有回答的问题

- impact is modelled as a fixed share of median volume, not from a market-impact curve
- margin funding cost is not charged (futures margin earns nothing here)
- OI is taken as a 120-bar median; a crowded quarter would be smaller
