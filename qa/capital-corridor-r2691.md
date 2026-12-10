# QA — 资金走廊表（r2691 bm-c）

对象
- `scripts/etf_book_capital_corridor.py`（新面：10M / 20M / 30M 三档钱包）
- `results/etf_book_capital_corridor.json`
- `research/ETF_BOOK_CAPITAL_CORRIDOR.md`
- 接线：`smoke_test.py`（product 腿）＋ `Tools/s6_chain_bmc.py`（check/refresh 腿）

## 一、判据与证据

| 判据 | 结果 | 证据 |
|---|---|---|
| 自检 11 腿全过 | PASS | `selftest` → `SELFTEST 11/11 ALL PASS` |
| 面与自身复算一致 | PASS | `check` → `CHECK OK levels=3 carriers=[16, 11, 1] ceiling=N40_R20_VT08`（rc0） |
| 20M 档复述阶梯面自己的 money cell | PASS | L3 腿：`quoted_money_cell` == `etf_book_floor_funding_ladder.build(20M)` 最大值格（N35_R20） |
| 可实现利润 ≤ 账面利润 | PASS | L1 腿（同一钱包、同一网格） |
| 可实现格子必须真的装得下 | PASS | L2 腿读 `carries_floor` |
| 装不下时读 `None` 而非 0 | PASS | L4 腿（合成 8M/12M 两格 vs 20M 钱包）→ 三字段全 None、`n_carriers=0` |
| 承载格数随钱包单调不增 | PASS | L5 腿（6M ≥ 0） |
| 判词跟读数走（跌了必须说跌） | PASS | L6 腿：100→40 必须 `MONEY_FALLS_AS_CAPITAL_RISES` |
| 判词不是默认值 | PASS | L7 腿：全程买得进时必须 `QUOTED_MONEY_CELL_IS_BUYABLE_AT_EVERY_LEVEL` |
| 容量楼梯严格降序 | PASS | L8 腿 |
| 中文页带本金数字与中文散文 | PASS | L9 腿 |
| 天花板格与差额按最大钱包计价 | PASS | L10 腿 |
| 两次运行除耗时外字节恒等 | PASS | L11 腿 |
| 链腿单跑 | PASS | `s6_chain_bmc.py --only etf_book_capital_corridor` → `CHECK OK …` rc0（0.1s） |
| 两文件语法 | PASS | `python -m py_compile smoke_test.py Tools/s6_chain_bmc.py` rc0 |
| 链机制自检 | PASS | `s6_chain_bmc.py --selftest` → `20/20 PASS` |

## 二、读数（2026-12-09 收盘面）

| 本金 | 承载格 | 能买的钱格子 | 年毛利 | 年回撤 | 用掉容量 |
|---|---|---|---|---|---|
| 1000 万 | 16/16 | N35_R20 | 1,289,000 | −2,610,000 | 48.1% |
| 2000 万 | 11/16 | N35_R20 | 2,578,000 | −5,216,000 | 96.1% |
| 3000 万 | 1/16 | N40_R20_VT08 | 1,683,000 | −6,147,000 | 95.0% |

天花板：N40_R20_VT08，单格 5%ADV 容量 31,575,414 元。

## 三、自捕

1. 首版自检 L4–L5 段有一行对函数对象做元组解包（`L.load_inputs`）→ `TypeError`，当场自检判负后删除。
2. 合成输入首版缺 `cagr_pct` 且 `throughput_cny` 不等于 `aum×cagr`，被阶梯面自己的 `verify_join` 拦成 `INPUT_DRIFT`——说明 join 门是活的，补字段后通过。
3. 中文页第 2 句首版把「5%」写成 `$5\%$`（Markdown 反斜杠会露出）→ 改为正文字面，重跑后核对。

## 四、未验证（如实）

- 只做单格口径；「一笔钱拆多格」是另一个问题，本面不报价，页内明写。
- 承载用 5%ADV 单一口径，1%ADV 未测（r2687 起的同一未验证项）。
- 利润/回撤是按本金线性放大的纸面读数，不是资金承诺。
- 三档之外的资本未跑（天花板由格子容量直接给出，不是加档实测）。
