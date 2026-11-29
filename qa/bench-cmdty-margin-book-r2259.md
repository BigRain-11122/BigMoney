# QA — bench_cmdty_margin_book (r2259, bm-c, contention round)

验收对象：`scripts/bench_cmdty_margin_book.py` + `results/bench_cmdty_margin_book.json` +
`research/BENCH-CMDTY-MARGIN-BOOK.md`

回答的问题：`results/bench_cmdty_open_capital.json` 的 `margin` 段留在 **UNPRICED** 的那一行——
「商品趋势书三腿各 1 手，保证金到底吃多少本金、会不会被打爆」。

## 1. 自检（机制层）

```
python scripts/bench_cmdty_margin_book.py --selftest
=> SELFTEST PASS: 6/6 (5 arithmetic + 1 negative control + zero-sigma guard)   rc=0
```

覆盖：保证金算术（AU 901,750 @12% = 108,210）、缓冲（1,000,000 − 182,215 = 817,785）、
sigma 天数换算（817,785 / 26,290 = 31.1）、日 sigma 年化换算（÷√252）、一条负控（错值必须分离）、
零 sigma 除零守卫。

## 2. 面自洽（check）

```
python scripts/bench_cmdty_margin_book.py run    => checks all pass   rc=0
python scripts/bench_cmdty_margin_book.py check  => CHECK OK: face reproduces from source
                                                    (3 rungs, verdict MARGIN_CHEAP_AT_ONE_LOT_LETHAL_AT_TARGET_SIZE)   rc=0
```

`check` 从源面（`results/bench_cmdty_open_capital.json`）重新 `build()`，比对 verdict /
evidence_cutoff / rate_ladder / headline_rate / 毛名义 / 三个保证金档 / 放大名义，容差 1 元。

## 3. 行为负控（两条，各自复原后 rc0）

| # | 投毒 | 结果 |
|---|---|---|
| 1 | 面 `verdict` → `MARGIN_DOES_NOT_BIND_AT_ANY_FORM` | rc4 `CHECK FAILED ... on verdict` |
| 2 | 面 `form_one_lot_each.margin_rungs[1].total_margin_cny` → 999,999 | rc4 `CHECK FAILED ... on margin_rung_12` |

复原后 `CHECK OK rc=0` 两次验证。

## 4. 数值对照（复现锚）

- 源面每腿名义/年化波动逐位读：AU 901,750 / 23.82%、RB 30,760 / 10.99%、SC 585,950 / 61.04%
  （与 `bench_cmdty_open_capital.json` 一致，本面不复制合约表）。
- 各 1 手毛名义 1,518,460 元 = **1.5185x 本书**（物理价格敞口）；
  与源面「要 7.74x 本书的资本」不是同一把尺子（后者是把仓位放大到 8% 风险等价的资本需求）。
- 各 1 手 @12% 保证金 182,215 元 = **18.2% 本金**，缓冲 817,785 元，31.1 个日 sigma 才被打穿。
- 放大到 8% 目标（7.7437x）@12% 保证金 = 1,411,022 元 = **141.1% 本金**，缓冲 −411,022 元 → 立刻爆仓。

## 5. 未做 / 未验证（如实）

- S6 链腿与冒烟腿**未接**（`Tools/s6_chain_bmc.py` / `smoke_test.py` 是共享面，本轮 contention rc=3 禁改）。
- state 轮号与心跳**未写**（peer 宿主 pid=52748 持有 `state-bm-c.json` / `fleet/machines/bm-c.json`）。
- 全量 smoke / compute_audit / dualrun / watermark / attrition 均**未跑**（写共享面）。
- 保证金率非仓内数据：三档带位（10/12/15%）是政策变量，非交易所实测；维持保证金按 0.8×初始惯例。
- 涨跌停 4-5% 是典型带位，非当日交易所公告；仅用于把一次停板折成现金。
- 只算日终缓冲，不模拟盘中 mark-to-market 追保；日 sigma 假设 i.i.d.（独立行偏乐观、相关行是上界，两行并列印）。

## 6. 结论（可执行）

`MARGIN_CHEAP_AT_ONE_LOT_LETHAL_AT_TARGET_SIZE`：最小形态（三腿各 1 手）保证金只吃 18.2% 本金、
要三十个日 sigma 才打穿，可以忽略；但把这本书按波动尺子放大到 8% 目标，保证金吃 141% 本金，
100 万连押金都凑不齐。所以保证金不是「开不开得动」的约束（最小形态很便宜），
而是「要不要用杠杆把它撑到目标规模」的约束——撑起来那本书的风险已经不是 8%。
