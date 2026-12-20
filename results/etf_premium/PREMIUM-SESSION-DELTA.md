# 同一张单的入场摩擦，两块板面之间挪了多少

快照口径：两块 ETF 现货板分别在 **2026-12-11** 与 **2026-12-18** 收盘后各读一次；IOPV 是实时估值，不是公布净值。

**两张面价的不是一样大的单**：2026-12-11 那张 **￥321,542.20**、2026-12-18 那张 **￥401,749.00**（额度在地板之间裁过）。费率是按份额算的，所以下面的挪动是**两种费率套到同一张单（2026-12-18，￥321,422.60）上**重算的——不是把两张单的金额相减（那答的是「我的单变了多少」，不是「市场要的价变了多少」）。

**合计：191.00 → 554.40，挪了 363.40 元（+0.11 个百分点）**——占这张单 0.06% → 0.17%。

| 代码 | 计划金额 | 溢价率（2026-12-11） | 溢价率（2026-12-18） | 挪动 | 这次多付/少付 ￥ |
|---|---|---|---|---|---|
| 159207 | ￥80,362.40 | +0.14% | +0.19% | +0.05pp | 38.41 |
| 159209 | ￥80,368.20 | +0.07% | +0.25% | +0.17pp | 140.24 |
| 159758 | ￥80,360.00 | -0.03% | +0.13% | +0.16pp | 125.68 |
| 510100 | ￥80,332.00 | +0.06% | +0.13% | +0.07pp | 59.04 |
| — | **合计** | | | | **363.40** |

- 512040 只有一块板面有读数——挪动**不知道**，不是零。

## 这一面答不了什么

- two boards, two readings: IOPV is a realtime estimate and a cross-border leg's premium moves with a timezone the local close does not see
- legs one face could not price are named and excluded, never counted as zero
- if the two faces priced different order sizes, the move is recomputed on the newer sheet only -- a sizing change is not a market move
- a leg whose denominator belongs to another session, or whose board reads a different convention, is named with both dates and stays out of the money (r1606)
- 两块板不是一条序列：这里只印「挪了多少」，不印「现在这个水平算高还是低」——那个问题要等板面自己攒够观测（另一个面在管）。

判词由数字派生：**PREMIUM_FLAT**（平坦带 ±0.30pp）。

口径自证：本面在 2026-12-18 那张单上重算的合计 **￥639.22**，与那面自己发布的「相对净值多付」**￥639.25** 差 **￥-0.03**——差在 1 元内才准发布，否则这一面拒绝出件。
