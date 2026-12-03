# 同一张单的入场摩擦，两块板面之间挪了多少

快照口径：两块 ETF 现货板分别在 **2026-12-02** 与 **2026-12-03** 收盘后各读一次；IOPV 是实时估值，不是公布净值。

**合计：5,457.85 → 6,838.15，挪了 1,380.30 元（+0.32 个百分点）**——占这张单 1.27% → 1.59%。

| 代码 | 计划金额 | 溢价率（2026-12-02） | 溢价率（2026-12-03） | 挪动 | 这次多付/少付 ￥ |
|---|---|---|---|---|---|
| 159519 | ￥86,291.40 | -0.84% | -0.38% | +0.46pp | 393.40 |
| 159655 | ￥86,271.00 | +8.71% | +9.82% | +1.11pp | 958.13 |
| 510760 | ￥86,211.30 | +0.20% | -0.03% | -0.23pp | -195.53 |
| 512040 | ￥86,248.80 | -0.10% | -0.14% | -0.04pp | -36.22 |
| 513690 | ￥86,291.20 | -1.64% | -1.33% | +0.30pp | 260.51 |
| — | **合计** | | | | **1,380.30** |

## 这一面答不了什么

- two boards, two readings: IOPV is a realtime estimate and a cross-border leg's premium moves with a timezone the local close does not see
- legs one face could not price are named and excluded, never counted as zero
- if the two faces priced different order sizes, the move is recomputed on the newer sheet only -- a sizing change is not a market move
- a leg whose denominator belongs to another session, or whose board reads a different convention, is named with both dates and stays out of the money (r1606)
- 两块板不是一条序列：这里只印「挪了多少」，不印「现在这个水平算高还是低」——那个问题要等板面自己攒够观测（另一个面在管）。

判词由数字派生：**PREMIUM_WIDENED**（平坦带 ±0.30pp）。

口径自证：本面在 2026-12-03 那张单上重算的合计 **￥-1,632.37**，与那面自己发布的「相对净值多付」**￥-1,632.40** 差 **￥0.03**——差在 1 元内才准发布，否则这一面拒绝出件。
