# 同一张单的入场摩擦，两块板面之间挪了多少

快照口径：两块 ETF 现货板分别在 **2026-11-30** 与 **2026-12-01** 收盘后各读一次；IOPV 是实时估值，不是公布净值。

**合计：-907.02 → -975.78，挪了 -68.76 元（-0.02 个百分点）**——占这张单 -0.26% → -0.28%。

| 代码 | 计划金额 | 溢价率（2026-11-30） | 溢价率（2026-12-01） | 挪动 | 这次多付/少付 ￥ |
|---|---|---|---|---|---|
| 159519 | ￥86,254.00 | -0.47% | -0.10% | +0.37pp | 321.30 |
| 510760 | ￥86,278.60 | +0.35% | +0.07% | -0.28pp | -243.05 |
| 512040 | ￥86,300.80 | +0.05% | +0.13% | +0.08pp | 65.16 |
| 513690 | ￥86,280.20 | -0.98% | -1.23% | -0.25pp | -212.16 |
| — | **合计** | | | | **-68.76** |

**1 只的分母不属于本场，不进任何钱数**（价格是对的，比的不是同一场）：

| 代码 | 溢价率（2026-11-30） | 溢价率（2026-12-01） | 为什么比不了 |
|---|---|---|---|
| 159655 | +8.45% | +8.10% | 2026-11-30 那侧是 2026-12-01 的净值 |

## 这一面答不了什么

- two boards, two readings: IOPV is a realtime estimate and a cross-border leg's premium moves with a timezone the local close does not see
- legs one face could not price are named and excluded, never counted as zero
- if the two faces priced different order sizes, the move is recomputed on the newer sheet only -- a sizing change is not a market move
- a leg whose denominator belongs to another session, or whose board reads a different convention, is named with both dates and stays out of the money (r1606)
- 两块板不是一条序列：这里只印「挪了多少」，不印「现在这个水平算高还是低」——那个问题要等板面自己攒够观测（另一个面在管）。

判词由数字派生：**PREMIUM_FLAT**（平坦带 ±0.30pp）。

口径自证：本面在 2026-12-01 那张单上重算的合计 **￥6,010.28**，与那面自己发布的「相对净值多付」**￥6,010.37** 差 **￥-0.09**——差在 1 元内才准发布，否则这一面拒绝出件。
