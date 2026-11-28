# QA 证据包 — r2244（竞争轮）· idx_fut_basis_funding_gap

**问题**：基差择时的 GO（IC +10.25%/年、IM +9.60%/年）是**毛**口径——已发布面自己在「没有回答的问题」里写着
「没有建模保证金占用与资金成本」，而冲击面只给换月定了价，没给策略自己的年换手（46.69 / 35.74）定价。
工作银行第 21 张卡（`research/WORK-BANK-PROPOSAL-bm-c-r2238.json`）问的就是这一句：扣掉这两项之后，这张 GO 票还能不能直接下单。

**面**：`scripts/idx_fut_basis_funding_gap.py` → `results/idx_fut_basis_funding_gap.json` + `research/IDX-FUT-BASIS-FUNDING.md`

## 结论（读者面）

| 品种 | 毛 carry | 1.5bp/边（已发布） | 资金(GC001×12%) | 冲击(1M 书 k=0.3) | **净** | 成本占毛 |
|---|---|---|---|---|---|---|
| IC | +11.02% | +10.25% | −0.090% | −0.145% | **+10.76%** | 2.1% |
| IM | +10.19% | +9.60% | −0.078% | −0.106% | **+9.99%** | 1.8% |

判词 **GO_SURVIVES_THE_TWO_COSTS**：卡上三条（净 ≥5.0pp / 净值 >0 / 成本 ≤50% 毛）两条腿全过。
真正卡住下单的是资本（100 万离 IC 首档 1,159,599 元差 159,599 元），不是成本。

## 门（全部实跑）

| 门 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/idx_fut_basis_funding_gap.py selftest` | **15/15 PASS**（rc0） |
| 实跑 | `python scripts/idx_fut_basis_funding_gap.py run` | rc0 · cutoff 2026-11-27 · verdict GO_SURVIVES_THE_TWO_COSTS |
| 逐字对账 | `python scripts/idx_fut_basis_funding_gap.py check` | **OK**（页面 = 数据渲染，rc0） |
| 负控（篡改） | 手改页面 `+10.75%` → `+10.95%` 后 check | **rc4 CHECK FAILED @char732**，重生成 → rc0 |
| 与已发布面对账 | 复算「1.5bp/边」臂 vs `results/bench_basis_timing_size.json` | **IC 10.25 vs 10.25、IM 9.60 vs 9.60，差 +0.00pp**（序列就是那一本） |
| 方向断言 | `check` 内建：净 carry 不得高于毛 carry | 通过（成本只减不增） |

## 自检覆盖（15 腿，含反向）

- 零 carry 序列年化必须**恰好** 0（尺子无偏）
- 资金项 = `保证金率 × 回购年化`（w=1、12%、3.65% → 一年正好 0.438%）
- 空仓日**不得**被计资金（不会凭空造成本）；资金项对保证金率线性
- 回购缺日 = **未测**（`None`），不是 0%（r98 族）；面板起点之前的日期不得取到利率
- 加成本只能压低净值（方向腿）
- **H3 能被判负**：40% 回购下资金项吃掉大半毛收成时必须不过线；零成本时必须过线
- **H1 两侧都测**：5.2pp 的 carry 必须过 5.0 线、4.0pp 的必须不过（不是只测顺方向）
- 没有可测腿时汇总判词必须是 **DATA_BLOCKED**，不能是「survives」；被杀的腿汇总必须还能说 KILLED
- 两种资金口径的比值恒等于 `1/保证金率`（读者不会被悄悄递上便宜的那个）

## 本机上下文（诚实记录）

- 竞争探针 **rc3 CONTENTION**（同机 interactive 宿主 pid=52748 在跑，轮前 16 个共享面被写，重叠窗 0 写）
  → 按 r1907/r1927：**本轮只做新增文件面**。未改 `Tools/s6_chain_bmc.py`、`smoke_test.py`、`state-bm-c.json`、
  `fleet/machines/bm-c.json`、`round_reports-bm-c.md` 以外的任何共享面；未重跑 S6 链、未跑全量冒烟、
  未跑 watermark / compute_audit / dualrun / strategy_scorecard（均写共享面）。
- 孤儿面 **0**（`Tools/orphan_face_probe.py`：py_faces 4 / orphans 0 / resident 2）。
- 集团 `decisions.md` origin blob **250,586B sha 79e3083b85c1** == 本机水位（零新决策）；
  `docs/orders.md` **115,550B sha 9ff2f31c4d38** == 水位（零新待办）。
- 令单：`fleet/orders` 119 件 vs 心跳 orders_ack 337 → **未回执 0**；`fleet/inbox` 空。
- 台账未变（本轮无清扫/归档动作，故无「登记簿零命中」断言行需出）。

## 未做的（不要读成做过）

- **未接 S6 链腿、未加冒烟腿**（`Tools/s6_chain_bmc.py` / `smoke_test.py` 是共享面，要 CONTENTION 解除）。
- **未合入工作银行**：第 21 张卡本身仍走 `scripts/work_bank_apply.py --apply`（自带竞争门），本轮只答了它的题。
  合入与「答案已发布」是两件事：卡进了银行，调度器才知道这题已答，不会再去跑第二遍。
- **保证金率 12% 是卡上冻结值**，不是交易所当期公告值；它对「谁起决定作用」的结论不敏感（两条腿成本占比 2% 量级）。
- **IF/IH 未跑**（贴水更薄，规则适用性是另一格）。
- 资金项按年化/365 摊到交易日；节假日实际占用久期会让资金项**略高**，即本面偏乐观的方向已披露。
