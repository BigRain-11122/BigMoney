# 同一张单的入场摩擦，两块板面之间挪了多少

快照口径：两块 ETF 现货板分别在 **2026-12-09** 与 **2026-12-10** 收盘后各读一次；IOPV 是实时估值，不是公布净值。

**两张面价的不是一样大的单**：2026-12-09 那张 **￥258,731.60**、2026-12-10 那张 **￥240,933.80**（额度在地板之间裁过）。费率是按份额算的，所以下面的挪动是**两种费率套到同一张单（2026-12-10，￥160,573.80）上**重算的——不是把两张单的金额相减（那答的是「我的单变了多少」，不是「市场要的价变了多少」）。

**合计：-53.95 → 169.59，挪了 223.54 元（+0.14 个百分点）**——占这张单 -0.03% → 0.11%。

| 代码 | 计划金额 | 溢价率（2026-12-09） | 溢价率（2026-12-10） | 挪动 | 这次多付/少付 ￥ |
|---|---|---|---|---|---|
| 159209 | ￥80,368.20 | -0.13% | +0.07% | +0.20pp | 162.83 |
| 510100 | ￥80,205.60 | +0.06% | +0.14% | +0.08pp | 60.72 |
| — | **合计** | | | | **223.54** |

- 159207、159758 只有一块板面有读数——挪动**不知道**，不是零。

## 这一面答不了什么

- two boards, two readings: IOPV is a realtime estimate and a cross-border leg's premium moves with a timezone the local close does not see
- legs one face could not price are named and excluded, never counted as zero
- if the two faces priced different order sizes, the move is recomputed on the newer sheet only -- a sizing change is not a market move
- a leg whose denominator belongs to another session, or whose board reads a different convention, is named with both dates and stays out of the money (r1606)
- 两块板不是一条序列：这里只印「挪了多少」，不印「现在这个水平算高还是低」——那个问题要等板面自己攒够观测（另一个面在管）。

判词由数字派生：**PREMIUM_FLAT**（平坦带 ±0.30pp）。

口径自证：本面在 2026-12-10 那张单上重算的合计 **￥0.00**，与那面自己发布的「相对净值多付」**￥0.00** 差 **￥0.00**——差在 1 元内才准发布，否则这一面拒绝出件。
