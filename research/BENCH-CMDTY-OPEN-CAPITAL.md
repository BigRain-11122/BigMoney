# 商品 TSMOM 开这本书要多少钱（资本线）

generated 2026-11-28T22:25:45+08:00 | 判决 **BOOK_TOO_SMALL_FOR_ONE_LOT_EACH**

尺子与 `results/idx_fut_carry_open_capital.json` 同一把：一手的年化波动 ÷ 目标波动。本书 1,000,000 元、目标波动 8%、活腿 3 条 → 每条腿的风险名额 46,188 元。

| 腿 | 年化波动 | 每手名义(元) | 每手年化波动(元) | 占该腿名额 | 这条腿要多少本金 | 本书能持的手数 | 1 手放得下吗 |
|---|---|---|---|---|---|---|---|
| AU | 23.8% | 901,750 | 214,825 | 4.65x | 4,651,094 | 0.22 | **不是** |
| RB | 11.0% | 30,760 | 3,382 | 0.07x | 73,213 | 13.91 | 是 |
| SC | 61.0% | 585,950 | 357,667 | 7.74x | 7,743,710 | 0.13 | **不是** |

**这本书 1,000,000 元按 8% 目标持不住：3 条腿里 2 条（AU, SC）一手就超过该腿的全部风险名额；三条腿各 1 手要 7,743,710 元（7.74× 本书），绑定腿是 SC。**

## 三条路（本面采纳 A，其余两条带着各自的价钱一起印）

- **A_fund_to_faithful_size**（采纳）：每条腿各 1 手（三条腿全留，按卡自己的目标波动）；需要 7,743,710 元（7.74× 本书）
- **B_drop_the_oversized_legs**（未采纳）：只留 RB；丢掉 AU, SC；需要 42,275 元；不采纳因为：这张卡的 GO 是在三品种全腿上量出来的；留下的是一个从未量过的子集，等于用一本有证据的书换一本没证据的书
- **C_take_one_lot_each**（未采纳）：每条腿各 1 手，放弃目标波动；实测风险 396,290 元 = 目标 4.95×；不采纳因为：这本书的风险已经不是 8%；它报出的夏普属于另一本书

采纳理由（scripts/bench_cmdty_open_capital.py::ADOPTION）：B 与 C 都会离开那张被量过的卡：B 丢掉 GO 赖以成立的腿（剩下的是没量过的子集，不是被证明的子集），C 直接把风险抬到目标的数倍，然后引一个属于另一本书的夏普。

## 保证金：未定价，不是零

- 现状 **UNPRICED**：no face in this repo carries exchange margin rates; data/futures_contracts covers IF/IH/IC/IM only, and the daily panel carries prices, not margin ratios
- 补法：extend the contracts collector to commodities and record the exchange's margin ratio per product; until then this line stays unpriced, not zero
- 今天为什么不咬人：at these vols the risk ruler binds first: one crude lot already carries 357,667 CNY of annualised vol, more than the whole 8% budget of a 1,000,000 book

## 没有回答的问题

- the ruler is a volatility budget, not a margin call; intraday margin is not modelled
- annualised vols are 60-bar realised, so a calm month makes every lot look cheaper
- road B's remaining book has never been measured end to end (no certified subset)
- one continuous series per product, so roll slippage is not part of the capital line
