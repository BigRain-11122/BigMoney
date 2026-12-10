# QA · 2000 万地板上的资金阶梯（r2690）

对象：`scripts/etf_book_floor_funding_ladder.py` · `results/etf_book_floor_funding_ladder.json` · `research/ETF_BOOK_FLOOR_FUNDING_LADDER.md`

## 判据与证据

| 项 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 自检 | 全腿过 | `python scripts/etf_book_floor_funding_ladder.py selftest` → `SELFTEST 15/15 PASS` | PASS |
| 主运行 | 产物落盘 + 判词 | `run` rc0 → `verdict THE_MONEY_CELL_ALSO_CARRIES_THE_FLOOR\|THE_PROFIT_RANK_AND_THE_THROUGHPUT_RANK_DISAGREE\|THE_MONEY_CELL_SITS_AT_THE_LIQUIDITY_EDGE\|THE_WORST_YEAR_MOVES_NON_MONOTONICALLY_WITH_LEVERAGE` | PASS |
| 自一致性 | 每格利润/回撤/利用率/余量/支配/前沿能由两件输入重算；四组词面能由 cells 重读 | `check` → `CHECK OK cells=16 funded=9 pareto=4 money=N35_R20 profit=2578000.00`（rc0） | PASS |
| join 复现门 | 同 cutoff、同 16 格名；cagr ≤0.005pp、aum ≤0.5 元、吞吐 = aum×cagr ≤1 元；任一不过 = `INPUT_DRIFT` 拒发 | `repro.status=OK problems=[]`；cutoff/tape 两侧同为 `2026-12-09` | PASS |
| 确定性 | 同一输入两次 run，除 `elapsed_sec` 外逐字节恒等 | 两次 run 归一化 sha16 均 `89bb9d7f8e578769` | PASS |
| STALE 路径 | 上游 cutoff 前进时，`check` 喊 `STALE`（rc1）而不是 `CHECK FAILED` | 实测把 admission cutoff 改 12-08 → `STALE: producer faces disagree (cutoffs differ: ...)`，rc1 | PASS |
| 零新阈值 | 地板常量 import 同一对象；三条准入尺子与年轴只读已发布面 | selftest L1 `G.CAPACITY_FLOOR_CNY is G2.CAPACITY_FLOOR_CNY`；代码 `from scripts import candidate_year_gate as G` | PASS |
| 可行性先于支配 | 装不下本资本的格不得支配能装下的格；非承载格 `on_pareto=null` | 实跑：N40_R20 的 `dominated_by=['N35_R20']`（修正前是 N20_R20/N30_R20，两格 util 145%/111%） | PASS |
| 口径披露 | 年轴无否决权、两目标支配、纸面读数三条 `honest` 逐条印在面上 | JSON `honest` 五条 + 研究卡「不宣称」节 | PASS |
| 证据切点 | 顶层 `evidence_cutoff` 且与两件输入同刻 | `2026-12-09`；`tape_bar=2026-12-09` | PASS |
| 零写共享面 | 只新增文件面；未改任何既有脚本/账本/生产配置；未重跑 S6 链 | `git status` 面 = 新 4 件 + 账本报告/state/心跳 + 守护证据 | PASS |
| 记账预算 | 轮报告 1 + state 1 + 心跳 1 = 3 处（≤5） | 见轮报告 | PASS |

## 自捕（本轮修掉的自身缺陷 · 四件）

1. **支配关系放在全池算**：N40_R20 被两格装不下 2000 万的格子判「被支配」——那不是资金的可选项。改为只在承载集内算；N40_R20 仍被支配，但支配者换成 N35_R20。
2. **自检 L9 期望写错**：把 DENY 格放在 `best_funded` 位置却断言准入代价 = 0.005×资本；自检当场判负，改测试不改算术。
3. **梯子排序键反了**：`(vol_target is None, vol_target)` 把「无波动目标」排到末级，交换率符号整体反；L10 合成两格抓出，改 `is not None`。
4. **默认参数 import 时绑定路径**：`load_inputs(...=FRONTIER)` 让模块级覆盖传不进去，STALE 分支无法实测；改调用时解析后，实测 STALE rc1（一条不可能触发的红与一条永远说不对的红同罪，r1850/r2423）。

## 未做（诚实）

- 只量了 **一个资本点**（20,000,000）。1000 万 / 3000 万 的走廊未测（研究卡已列为下一窗）。
- 支配只用两个目标（利润、回撤）；最差年 / 容量余量 / Sharpe 逐行印出，不折成单一分数。
- 年利润与回撤是**纸面读数**：把已发布净值曲线换到同一资本，不是容量承诺、不是收益承诺。
- 未把本面接进 S6 链 / 冒烟腿（产品轮，指针留 state）。
- 整张 889 腿冒烟沿用 `2026-12-10T01:56:00` 转录（889/889/0），未重跑。
- 同树旁车窗已发 `qa/sidecar-face-readers-r2690.md`（面消费者普查）：本面正好为其中「四个 16 格产品面无生产读者」补了一个消费者，但普查面本身未重跑，计数未更新。
