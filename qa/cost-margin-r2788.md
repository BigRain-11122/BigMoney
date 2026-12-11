# QA — 成本余量面（r2788）

> 面：`results/etf_book_cost_margin.json` ｜ 卡：`research/ETF_BOOK_COST_MARGIN.md` ｜ 脚本：`scripts/etf_book_cost_margin.py`
> 轮：bm-c r2788（2026-12-12 05:1x-06:0x）｜ 证据截止 2026-12-10

## 判词

**COST_MARGIN_IS_WIDE** — 生产书（N12/R20/vt08，lag1）把零成本的同宇宙等权替代一直赢到 **53.8bp/边**；票面 10bp，余量 **43.8bp = 5.01pp/年**（20M 口径 1,001,140 元/年）。按纸带（5.88bp）折算是 **9.06 倍**。

## 验过什么

| 项 | 结果 |
|---|---|
| `--selftest` | **15/15 PASS**（覆盖公式只乘在成交 bar / 首笔收费是水平不是收益 / 二分求根与不可夹逼 / 纸带覆盖按成交权重不按笔数 / 零换手推不出 bp / 金额=pp÷100×资本 / 未知子命令 rc2） |
| `check` | **CHECK OK**（从面内 `fills[].turn` 与 `tape_charge` 重推：10bp 年化差 ≤5e-5、53.8bp 处等于尺子 ≤5e-6、9.06× 处等于尺子 ≤1e-5；decreasing arms；fallback 计数自洽） |
| 覆盖公式 vs 引擎 | 10bp **2.66e-15**、30bp **1.78e-15**（整条曲线，不是抽点） |
| 换手重建 | 面内均值 0.932135 == 引擎自报（差 0，否则拒绝出册） |
| 生产卡复现 | 对 **declared** 格（lag1，8.23%）偏差 **+0.38pp**，容差 0.5pp（面板在卡之后走了一场 + 窗口裁到 12-10）；卡印的 as-coded 格（9.54%）在面内单列，不混用 |
| 纸带口径 | 85/85 决策有纸带覆盖（0 回落），等价 **5.882bp**，与 `ETF_BOOK_COST_TAPE` 的 5.88bp 逐位一致 |
| 年门地板 | 从 `results/etf_book_year_gate_nfree_ruler.json` 的 `gate_lines_imported.WORST_YEAR_FLOOR_PP` 读入（−15.0），不是本面发明 |

## 本轮自捉（全部在出册前修掉）

1. **金额单位**：第一版把「pp」直接乘资本，20M 口径印出 24,733,458 元/年（正确 247,335）。已改 `pp/100×资本`，并用 selftest L9/L9b 钉死「资本翻倍钱翻倍、pp 不动」。
2. **纸带倍数的括号**：第一版拿 bp 的搜索带（0..0.05）当倍数用，14,000 倍的量纲差 → 明明赢 9 倍却被印成 `MARGIN_UNMEASURED`。已改独立求解区间 0..20×，并把 0× / 1× / 3× / 8× 四臂印在面里。
3. **复现对错了格子**：拿生产卡的 `n12_vt08`（as-coded lag0，9.54%，卡自己说「桌面买不到」）当目标，得到虚假的 −0.93pp 失败；改对 `n12_vt08_declared`（8.23%）后 +0.38pp 过线。卡的两个格子现在都印在面内。
4. **首笔收费在分母**：`check` 从面内换手重推年化时漏掉「第一笔收费发生在第一根 bar，是水平不是收益」，出现 0.086127 vs 0.086009 的假漂移。修在 `_net_cagr_from_face`（除以 `1−c·turn_first`），selftest L13/L14 钉死「首笔收费不改变年化、后面任何一笔都改变」。
5. **运行方式**：首次调用把 >5 分钟的跑批管进 `Select-Object`，无流式输出被工具 5 分钟取消；改 `Start-Process pythonw` + 重定向分离跑（r2658/r2445 族），探针复核无孤儿残留。

## 未做（如实）

- **链腿与冒烟腿未登记**：`Tools/s6_chain_bmc.py` / `smoke_test.py` 是共享面，本轮 `repo_write_contention` = **rc3 CONTENTION**（3 个宿主，其中 2 个交互宿主在写 82 个共享面），按 r1907 只做新增文件面落地。
- **工作银行卡未落**：`research/WORK-BANK.json` 是共享面，同上；下一干净窗补一张卡（cost_margin，答案已在本面）。
- **同节奏等权尺子（20 日、付同样 bp）未算**：本面用的是每日再平衡零成本等权（硬版本），已在卡里写死这条边界。
- **2020 年 −29.02pp 未拆**：那一年「无脑等权」+34.66% 的来源（小盘/主题 ETF 普涨？新上市 ETF？）没有归因，成本轴不解释它。
- **规模冲击**不在本面射程：容量族的面已有（capacity ladder / width impact toll / 1% ADV 0.877%）。
- 全链 S6 未跑（同 contention；本轮只跑本面自己的三腿）。

## 复跑

```
python scripts/etf_book_cost_margin.py selftest   # 15/15
python scripts/etf_book_cost_margin.py check      # CHECK OK
python scripts/etf_book_cost_margin.py run        # ~7 分钟（建面板 1550 名 × 5300 bar）
```
