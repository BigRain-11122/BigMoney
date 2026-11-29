# QA 卡 · cb_book_return_ladder（r2285）

面：`scripts/cb_book_return_ladder.py` → `results/cb_book_return_ladder.json`
研究页：`research/CB-BOOK-RETURN-LADDER.md`
cutoff：2026-11-27（面板 `data/cb_panel.csv.gz` 25,443,561 B / sha256_12 记录在面内）

## 这条面回答什么

r2278–r2284 数的是印刷、出场、名录、规模——都在**成分**上。本轮搬钱：**这本书 19.4 年赚到的 148.5pp（算术口径），
多少是债底下的股票涨的，多少是同一份转股价值被市场标得更贵？**

靠的是面板自己的一条恒等式：`close == conv_value × (1 + conv_premium/100)`。
带了这两个字段的 **788,085** 行里最大偏离 **6.07e-12**（容差 1e-06），越界 0 行；缺字段 3,441 行（0.43%）。
于是每个名字-日的收益可以**精确**拆成三段：`r = r_cv + r_q + r_cv·r_q`，权重=前一日该持仓占书的市值比。

三条结论，必须一起读：

1. **没有一条腿能单独认领这本书的年化。** 股腿 **+119.9pp**、转股溢价腿 **+151.9pp**、交叉项 **−114.4pp**、
   成本 −8.9pp，净值 148.5pp（股 80.7% / 溢价 102.3% / 交叉 −77.0%，两条腿都过 60% 门槛→判词只能是「两条腿都付钱」）。
2. **真正把它和「什么都不选」分开的是腿的构成。** 全池等权把 **+263.3pp** 赚在股票腿、只 **+27.2pp** 赚在溢价腿；
   这本书把股票腿砍掉 **−143.4pp**、把溢价腿抬高 **+124.7pp**。双低筛出来的是**便宜的估值**，不是**会涨的股票**。
3. **两条腿互相顶牛**：2018（股 −23.5 / 溢价 +34.3）与 2026（股 −31.6 / 溢价 +22.8 / 交叉 −11.6）是同一个形状——
   股票跌的时候溢价扩张，把账面接住一部分，但接不满（2026 仍 −21.1pp）。

## 验收（逐条，全部本轮实跑）

| # | 项 | 结果 |
|---|---|---|
| 1 | `python scripts\cb_book_return_ladder.py selftest` | **30/30 PASS**（恒等式普查正/反/缺失三腿；纯股腿/纯溢价腿合成书；缺 cv 不落 0、且不把缺失收益塞进股腿（首版在 NaN 上算 nan，被这条腿当场抓出→`_pos()` 判 NaN 为缺失）；成本独立成负项；退市按最后印刷转现金；判词三分支+阈值两端+**两条腿同时过线不许点名单一付钱者**；shares 带符号合 1；check 六种红） |
| 2 | `python scripts\cb_book_return_ladder.py check` | **rc0** `OK verdict=BOTH_LEGS_PAY_ROUGH_PARTS equity_share=0.807 premium_share=1.023 cagr=0.074202176` |
| 3 | 控制腿①：A 复现已发布格 `phases[0]`（n_hold=20/rebal=20/phase=0/10bp） | cagr `0.07420217603337487` **差 0.0e+00**；sharpe `0.76398467649404` 差 8e-16（<1e-12 硬腿） |
| 4 | 控制腿②：三本书的回放净值 vs `cb_dual_low._backtest` 逐 bar | **0.0e+00**（A/B/C 三本全中·硬腿 1e-12） |
| 5 | 控制腿③：分解各部分之和 vs 书自身日收益之和 | 残差 **−6.5e-13**（A/B）、**+8.3e-14**（C），硬腿 1e-09 |
| 6 | 负控①（真实面副本改 `books.as_published.parts.equity`） | **rc3 `CHECK FAILED parts do not sum to parts_sum` + `verdict … does not follow`**，不含 STALE |
| 7 | 负控②（真实面副本改 `data.panel.bytes_bytes` +1） | **rc3 `STALE panel bytes/mtime moved …`**，不含 CHECK FAILED |
| 8 | 负控③（改 `parts_residual`→1e-3） | **rc3 `CHECK FAILED parts residual 1.000e-03 beyond 1e-09`** |
| 9 | 负控④（改 `verdict`） | **rc3 `CHECK FAILED verdict … does not follow from its ladder`** |
| 10 | 负控⑤（改 `books.as_published.engine_match_max_dev`→1e-6） | **rc3 `CHECK FAILED replay does not match the engine`** |
| 11 | 负控⑥（改 `controls.engine_match` 镜像→1e-6） | **rc3 `CHECK FAILED controls.engine_match[as_published]=1e-06 is not the book's own …`**（r2217 同判据：镜像块必须就是书自己的数） |
| 12 | 负控⑦（改 `identity.ok`→False） | **rc3 `CHECK FAILED panel identity … does not hold`** |
| 13 | 负控⓪（原样副本） | **rc0** |
| 14 | 无后视 | 选券只用信号 bar 截面、`t` 收盘出信号 `t+1` 收盘成交（引擎原样）；分解只用**当日与前一日**的 cv/溢价，不引用未来行；缺字段不填 0 |

## 记账面（A 照发布 10bp / B 同书 0bp / C 全池等权 0bp）

| 书 | 年化 | 夏普 | 最大回撤 | 算术合计 | 复利合计 | 波动拖累 | 股腿 | 溢价腿 | 交叉 | 不可分解 | 成本 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 7.42% | 0.764 | −22.59% | 148.5pp | 300.3pp | 151.8pp | +119.9 | +151.9 | −114.4 | +0.0 | −8.9 |
| B | 7.91% | 0.810 | −21.84% | 157.3pp | 337.3pp | 180.0pp | +119.9 | +151.8 | −114.3 | +0.0 | +0.0 |
| C | 6.78% | 0.731 | −23.39% | 136.0pp | 256.3pp | 120.2pp | +263.3 | +27.2 | −154.5 | +0.0 | +0.0 |

- 不可分解名字-日：A **672**、C **1,124**（单列，不并进股腿）
- 关键年份（A，pp）：2014 **+38.4**（股 +39.5 / 溢价 +6.8）、2019 **+38.2**（+27.8 / +21.2）、
  2018 **−0.4**（股 −23.5 / 溢价 **+34.3**）、2022 −2.4（−8.1 / +13.0）、2025 +4.1（+1.8 / **+18.3** / 交叉 −15.1）、
  2026 **−21.1**（股 **−31.6** / 溢价 +22.8 / 交叉 −11.6）
- 2007–2011 全 0：那几年调仓格不足（持有窗口未成），不是印成 +0.00% 的「零收益」

## 本轮**没有**做（如实）

- 未接 S6 链腿（`Tools/s6_chain_bmc.py` 是共享面且带对端未提交改动，`repo_write_contention` rc=3 让路）。
- 未改 `state-bm-c.json` 轮号、未写心跳（同因：对端持有共享面）。
- 溢价腿是**价格效应**不是 carry：票息不在任何一腿里（只在除息日的价格跳里出现一次）。
- 不重新推导正股价格 → 这张面不说溢价「合理」或「贵」。
- 一个价格带、一档成本、相位 0、一种选券法；网格没扫。换格可能改大小，**改不了「这本书赚的是估值腿」这个机制**。
- 方法论卡未并入 `knowledge/METHODOLOGY_ASSETS.md`（共享面让路），正文留在研究页与这张卡。
