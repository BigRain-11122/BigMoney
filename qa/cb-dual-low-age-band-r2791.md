# QA — 券龄四档各自当一本书（r2791 bm-c）

面：`scripts/cb_dual_low_age_band.py`｜证据：`results/cb_dual_low_age_band.json`｜
研究件：`research/CB-DUAL-LOW-AGE-BAND.md`｜上游：`results/cb_dual_low_seasoning.json`（r2790）

## 判据与结果（QA charter 本司清单）

| 项 | 要求 | 实测 | 结论 |
|---|---|---|---|
| 自检 | 全绿 | `selftest 15/15`（L1-L1d 切档左闭右开含 60/120 边界、L2 四档并集不重不漏、L3-L7 五个判词分支、L8 相位不足不判 alpha、L9 闭区间压线、L10 缺相位 0=UNMEASURED、L11 pp→元、L12 未知词白名单） | PASS |
| 判词可重推 | check 从面内读数独立重算判词 | `CHECK OK verdict=BAND_IS_NEGATIVE_BETA_RANK_IS_THE_ALPHA alpha=+4.91pp cutoff=2026-12-11` | PASS |
| 身份腿（同一把尺子） | 面内 declared/phase0 == 已发布 `results/cb_dual_low.json` `phases[0]` | cagr/sharpe/maxdd 三列 1e-9 内；`check` 每次重跑该腿（面内 `identity_check` 与 live 上游双比） | PASS |
| **跨面恒等腿（新）** | `ge120.top20` ≡ r2790 `excl_lt_120`、`lt20.top20` ≡ `only_lt_20`，逐位 | 四相位 cagr **差 0.00e+00**，相位 0/3 的 Sharpe/MDD 亦逐位相等；`check` 在两面 cutoff 相同时每次断言（不同则只喊 STALE 不判失败，r1934 族） | PASS |
| 行数守恒 | 四档并集 = 全池 | 档合计 == `data.rows`（814,829），`check` 断言 | PASS |
| 前瞻偏差 | 无未来数据 | 只切池与改持有只数，信号/成交/清仓规则沿用引擎；券龄只由该券过去的 bar 计数 | PASS |
| 成本 | 全程计费 | 每边 10bp、20 日调仓（引擎默认，未改） | PASS |
| 冻结判据 | 跑前写死、看结果不改线 | 常量 `LINE_PP=0.57 / MIN_PHASES=3 / CASH_LINE=0.03 / TARGET_BAND=60_119`，面内 `criterion.frozen_before_run=true` | PASS |
| 试验数记账 | 记录 N | 64 次引擎调用（4 档 × 4 臂 × 4 相位）+ 1 次身份腿全池回测；单一格子（rebal=20/10bp） | 记 65 |
| 退出码纪律 | CMDS 白名单，未知词 rc2 先于写盘；身份腿不符 rc3 禁采用 | `main()` 白名单分派；`run` 身份腿失败返 3 且不写面 | PASS |
| 边界披露 | 如实写清代理变量与未做项 | eq 臂单券满仓形态、薄档装不满、券龄下界、跨档比较不可加性全写进面 `caveats` 与卡 | PASS |
| 登记簿/清扫 | 本轮无清扫、无删除、无恢复类动作 | 新增 3 文件（脚本/结果/研究件）+ 本 QA 卡 + 轮报/心跳/state | 不适用 |

## 一句话判读

60~119 日那一段**自己等权是亏的**（−0.90%/年、回撤 −58.7%），钱全在双低排名挑出来的少数几只里
（top1 +4.00%/年，alpha **+4.91pp**，相位 3/3 为正）——**段是负 beta，排名才是 alpha**。
同面把 r2790 的一条表述更正了：次新段（0–19）自己等权 **+7.54%/年**（回撤 −21.2%，比主书还浅），
`only_lt_20` 的 +0.58% 是 top20 在薄档装不满（仅 3.3% 天数有 ≥20 只）的空转读数，不是「近现金账」。
排名的效力按券龄呈 U 形：20–59 段排名是负贡献（−2.7pp）、120+ 段挑单只是灾难（−6.5%、回撤 −83%）。

## 未做（如实记）

1. 未接 S6 链腿 / 冒烟腿（共享面，争用轮禁改；新腿待首个 rc0 轮接线）；
2. 未把结论写上发布页 / 银行卡（共享面）；
3. 未做「次新袖套（0–19 段等权）」的容量压力面（换手/冲击/名额随资金规模如何衰减）——下一轮候选；
4. 未跑随机信号基线（本面是「同档内排名 vs 等权」的成对比较，不涉及新信号族；采用判据不建立在新信号上）。
