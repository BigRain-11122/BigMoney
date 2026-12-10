# 同一张单的入场摩擦，两块板面之间挪了多少

快照口径：两块 ETF 现货板分别在 **2026-12-07** 与 **2026-12-08** 收盘后各读一次；IOPV 是实时估值，不是公布净值。

**两张面价的不是一样大的单**：2026-12-07 那张 **￥431,161.50**、2026-12-08 那张 **￥172,369.90**（额度在地板之间裁过）。费率是按份额算的，所以下面的挪动是**两种费率套到同一张单（2026-12-08，￥172,369.90）上**重算的——不是把两张单的金额相减（那答的是「我的单变了多少」，不是「市场要的价变了多少」）。

**合计：7,229.63 → 8,128.91，挪了 899.28 元（+0.52 个百分点）**——占这张单 4.19% → 4.72%。

| 代码 | 计划金额 | 溢价率（2026-12-07） | 溢价率（2026-12-08） | 挪动 | 这次多付/少付 ￥ |
|---|---|---|---|---|---|
| 159655 | ￥86,136.90 | +8.58% | +9.45% | +0.86pp | 741.38 |
| 510760 | ￥86,233.00 | -0.19% | -0.01% | +0.18pp | 157.89 |
| — | **合计** | | | | **899.28** |

- 159519、512040、513690 只有一块板面有读数——挪动**不知道**，不是零。

## 这一面答不了什么

- two boards, two readings: IOPV is a realtime estimate and a cross-border leg's premium moves with a timezone the local close does not see
- legs one face could not price are named and excluded, never counted as zero
- if the two faces priced different order sizes, the move is recomputed on the newer sheet only -- a sizing change is not a market move
- a leg whose denominator belongs to another session, or whose board reads a different convention, is named with both dates and stays out of the money (r1606)
- 两块板不是一条序列：这里只印「挪了多少」，不印「现在这个水平算高还是低」——那个问题要等板面自己攒够观测（另一个面在管）。

判词由数字派生：**PREMIUM_WIDENED**（平坦带 ±0.30pp）。

口径自证：本面在 2026-12-08 那张单上重算的合计 **￥-6.81**，与那面自己发布的「相对净值多付」**￥-6.79** 差 **￥-0.02**——差在 1 元内才准发布，否则这一面拒绝出件。
