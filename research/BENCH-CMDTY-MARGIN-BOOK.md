# 商品 TSMOM 这本书，用保证金尺子读

cell `cmdty_margin_book` | evidence_cutoff 2026-11-27 | 判决 **MARGIN_CHEAP_AT_ONE_LOT_LETHAL_AT_TARGET_SIZE**

各 1 手的最小形态只要 182,215 元保证金（本金的 18.2%），要 31.1 个日 sigma 才被打穿——所以「7.74 倍本书」是波动线不是现金线；但把这本书放大到 8% 目标的忠实规模，保证金就占本金 141.1%，缓冲 -411,022 元，保证金在目标规模下才咬人。

尺子与 `results/bench_cmdty_open_capital.json` 同源：每手名义与年化波动直接读那张面，本面不复制任何合约表。保证金率是**政策变量不是市场变量**（节假日/单边市/限仓都会动它），所以按三档带位印出，不宣称单一真值；维持保证金按交易所惯例取初始的 0.8 倍。

## 形态一：各 1 手（路 A 的最小可执行形态）

| 腿 | 每手名义(元) | 年化波动 | 日 sigma(元) | 涨跌停幅度 | 一次停板(元) | 保证金@10% | @12% | @15% |
|---|---|---|---|---|---|---|---|---|
| AU | 901,750 | 23.8% | 13,533 | 5% | 45,088 | 90,175 | 108,210 | 135,262 |
| RB | 30,760 | 11.0% | 213 | 4% | 1,230 | 3,076 | 3,691 | 4,614 |
| SC | 585,950 | 61.0% | 22,531 | 5% | 29,298 | 58,595 | 70,314 | 87,892 |

毛名义 **1,518,460 元**（1.5185x 本书）——这是三腿各 1 手在物理上要承担的**价格变动敞口**，不是要掏的现金。别和另一把尺子混淆：波动尺子说这本书要 7.74x 本书的资本，那是把仓位放大到风险等价后的**资本需求**，两件事差着 5 倍。

组合日 sigma：独立假设 26,284 元 / 完全相关上界 36,277 元。三腿同时吃一次停板 = 75,616 元。

| 保证金率 | 占用(元) | 占本金 | 维持保证金 | 缓冲(元) | 停板后缓冲 | 打穿需日 sigma(独立/相关) |
|---|---|---|---|---|---|---|
| 10% | 151,846 | 15.2% | 121,477 | 848,154 | 772,538 | 32.3 / 23.4 |
| 12% | 182,215 | 18.2% | 145,772 | 817,785 | 742,169 | 31.1 / 22.5 |
| 15% | 227,769 | 22.8% | 182,215 | 772,231 | 696,615 | 29.4 / 21.3 |

## 形态二：按 8% 目标波动放大到忠实规模

路 A 的忠实规模需要 7.7437x 本书（名义 11,758,514 元）。同一个本金按下表吃保证金：

| 保证金率 | 占用(元) | 占本金 | 缓冲(元) | 立刻爆仓 |
|---|---|---|---|---|
| 10% | 1,175,851 | 117.6% | -175,851 | 是 |
| 12% | 1,411,022 | 141.1% | -411,022 | 是 |
| 15% | 1,763,777 | 176.4% | -763,777 | 是 |

**这就是「保证金咬不咬人」的两个答案，必须一起印**：在最小形态（各 1 手）里它只吃两成本金、要几十个日 sigma 才打穿，可以忽略；在波动尺子要求的规模里它吃掉超过全部本金（141%），100 万本金连保证金都凑不齐。所以「7.74 倍」不是价格贵，是**要不要用保证金把它撑起来**——而撑起来的那本书，风险已经不是 8%。

## 校验

- C1_source_has_live_legs: PASS
- C2_book_positive: PASS
- C3_notional_reconciles_with_source: PASS
- C4_margin_occupancy_monotone_in_rate: PASS
- C5_cushion_positive_at_min_form: PASS

## 没有回答的问题

- margin ratios are a policy dial (holidays / one-sided markets / position limits move them); three rungs printed, no single truth asserted
- maintenance margin taken at 0.8x initial by exchange convention, not from a per-product exchange file (none in repo)
- daily sigma assumes i.i.d. returns; the independence row flatters, the perfect-correlation row is the worst case, both printed
- limit-move cash is a sizing device, not a forecast; tonight's bands may differ from the 4-5% written in LIMIT_MOVE
- mark-to-market intraday calls are not modelled: only end-of-day cushion
- the scaled form reuses road-A's multiple arithmetically; it is the same book the volatility ruler asks for, not a recommendation to fund it

