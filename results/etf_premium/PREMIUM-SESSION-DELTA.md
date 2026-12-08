# 同一张单的入场摩擦，两块板面之间挪了多少

快照口径：两块 ETF 现货板分别在 **2026-12-04** 与 **2026-12-07** 收盘后各读一次；IOPV 是实时估值，不是公布净值。

**两张面价的不是一样大的单**：2026-12-04 那张 **￥431,074.20**、2026-12-07 那张 **￥431,161.50**（额度在地板之间裁过）。费率是按份额算的，所以下面的挪动是**两种费率套到同一张单（2026-12-07，￥431,161.50）上**重算的——不是把两张单的金额相减（那答的是「我的单变了多少」，不是「市场要的价变了多少」）。

**合计：5,017.90 → 5,659.91，挪了 642.01 元（+0.15 个百分点）**——占这张单 1.16% → 1.31%。

| 代码 | 计划金额 | 溢价率（2026-12-04） | 溢价率（2026-12-07） | 挪动 | 这次多付/少付 ￥ |
|---|---|---|---|---|---|
| 159519 | ￥86,197.80 | -0.65% | -1.13% | -0.48pp | -414.01 |
| 159655 | ￥86,141.00 | +7.21% | +8.58% | +1.38pp | 1,185.13 |
| 510760 | ￥86,275.20 | -0.13% | -0.19% | -0.06pp | -48.83 |
| 512040 | ￥86,300.50 | -0.17% | -0.16% | +0.01pp | 10.01 |
| 513690 | ￥86,247.00 | -0.43% | -0.54% | -0.10pp | -90.30 |
| — | **合计** | | | | **642.01** |

## 这一面答不了什么

- two boards, two readings: IOPV is a realtime estimate and a cross-border leg's premium moves with a timezone the local close does not see
- legs one face could not price are named and excluded, never counted as zero
- if the two faces priced different order sizes, the move is recomputed on the newer sheet only -- a sizing change is not a market move
- a leg whose denominator belongs to another session, or whose board reads a different convention, is named with both dates and stays out of the money (r1606)
- 两块板不是一条序列：这里只印「挪了多少」，不印「现在这个水平算高还是低」——那个问题要等板面自己攒够观测（另一个面在管）。

判词由数字派生：**PREMIUM_FLAT**（平坦带 ±0.30pp）。

口径自证：本面在 2026-12-07 那张单上重算的合计 **￥-1,734.79**，与那面自己发布的「相对净值多付」**￥-1,734.81** 差 **￥0.02**——差在 1 元内才准发布，否则这一面拒绝出件。
