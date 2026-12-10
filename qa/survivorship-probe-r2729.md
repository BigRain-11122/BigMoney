# QA — 会死的标的，这本书一个都买不到（r2729）

**面** `etf_book_survivorship_probe` · **cutoff** 2026-12-10 · **判词** `GATE_IS_SIZE_NOT_QUALITY`

| # | 检查 | 证据 | 状态 |
|---|---|---|---|
| 1 | 自检全绿 | `selftest PASS 11 legs`（rc0） | PASS |
| 2 | 前瞻腿是「次日开盘买、h 日后开盘卖」 | 自检 L1：与 `open(t+6)/open(t+1)-1` 差 <1e-12 | PASS |
| 3 | 尾部 bar 不给假收益 | 自检 L2：最后 h+1 行全 NaN | PASS |
| 4 | 厚桶真的进了门内 | 自检 L3：合成面板里 1e9 成交额的两只 n_in ≥ 1 | PASS |
| 5 | 薄桶真的被放在门外 | 自检 L4：1e3 成交额的六只 n_out_small ≥ 1 | PASS |
| 6 | 薄桶不被平均成读数 | 自检 L5：`mean_out_small` 非空则 n ≥ MIN_NAMES(5) | PASS |
| 7 | 上市晚的归到「新」桶而不是「小」桶 | 自检 L11：人为挖掉 180 根 bar 后 n_out_new ≥ 1 | PASS |
| 8 | 判词能说出三种话，包括「不是」 | 自检 L6-L8：-2.5/+2.5/0.4 各归各位 | PASS |
| 9 | 无读数时不许给判词 | 自检 L9：None → `TOO_FEW_PERIODS_TO_SAY` | PASS |
| 10 | 报价翻转不被读成死亡 | 自检 L10：人造 -90% 面被 `repair_flips` 抹平 | PASS |
| 11 | 面价比面板旧时必须喊 STALE | 自检 L12-L14：同 bar rc0 / 滚 bar rc3 / 错判词 rc1 | PASS |
| 12 | 判词可从印出来的数重算 | `check` rc0：t=1.19 → `GATE_IS_SIZE_NOT_QUALITY` | PASS |
| 13 | **死亡计数引用普查，不重算**（E289） | `check` 断言 `census.cited_not_recomputed`；实值引用 `results/etf_pool_survival.json` 的 5 dead / 1707 池（r1319 普查，cutoff 2026-12-10） | PASS |
| 14 | 本面自己的定价底座被印出来 | 面板末 bar 覆盖率 1653/1658（这是桶的取样面，不是生存判据） | PASS |
| 15 | 页面无新增英文散文 | 人工复核 `research/ETF_BOOK_SURVIVORSHIP_PROBE.md`：全中文，判词与读数同源 | PASS |
| 16 | 口径不被读者读成「书」 | 页面明写三行是整张票池等权、不掺选股 | PASS |
| 17 | 与 r1236 的关系被写明 | 页面引用 `HOLE_CANNOT_EXPLAIN_THE_EDGE` 与 44.8% 打平死亡率，说明本面问的是另一半问题 | PASS |

**读数**

- 门外小票 − 门内：**+0.128pp / 20 日**（t=1.19，84 期，不重叠网格）
- 逐年：2020 **-0.224pp**（13 期，4 正）｜2021 +0.255（12 期）｜2022 +0.058（12 期）
- 定价底座：1,653/1,658 在面板末 bar；普查（引用）5 只停止打印 / 1,707 可用池 = 0.29%
- 上市分布：窗口前 223 只，窗口内 1,435 只（86.55%）

**这一面不能回答什么**

已清盘标的的收益不在任何数据里。门内门外之差只说明流动性门在活标的上顺手筛掉了什么，
不构成对清盘标的的估计。洞的定价见 r1236（44.8%/年才吃干净 8.46%）。

**本窗自报的一次重复开发**

本轮开工时的查重命令写成了 `Select-String -SimpleMatch -Pattern "survivor|delist|liquidat"`——
`-SimpleMatch` 会把整串当字面量，`|` 不再是交替，于是 `scripts/etf_book_survivorship_hole.py`
（r1236）与 `scripts/etf_pool_survival.py`（r1319）都没被扫到。修正：普查部分改为引用，
本面只保留自己前瞻腿需要的「末 bar 覆盖率」这一个量。
