# 迁移是错的，重试才是对的：moneyflow 十个交易日缺口的两种解释

**轮次** r2575（bm-c）｜**日期** 2026-12-07 14:5x｜**上游** r2574《链上最后一条红不是面坏了而是面在报告源坏了》的下一里程碑
**工具** `scripts/moneyflow_datacenter_probe.py`（新面·`probe` / `hosts` / `--check` / `--check-matrix` / `--selftest` 19 腿）
**证据** `results/moneyflow_datacenter_probe.json` · `results/moneyflow_endpoint_matrix.json`

---

## 1 问题

moneyflow 面板停在 **2026-11-20**，期望最后 bar 是 **2026-12-04**，缺 **10 个交易日**。
r2574 的读数把原因归到端点层：`push2 / 82.push2 / push2delay` 三域 0.1s `RemoteDisconnected`，
而 `datacenter-web` 0.1s 可达 → 下一步处方写成「把采集从 push2 迁到 datacenter-web 报表，补上十个交易日」。

这一轮先把处方本身证伪或证实，再决定动哪段代码。

---

## 2 结论一：datacenter 那个报表是**当日快照**，补不了历史（处方被证伪）

`RPT_DMSK_TS_STOCKNEW`（columns 全字段）实测：

| 请求 | 结果 |
|---|---|
| 不带 filter（每页 1 行） | `success=true`，`count=5210`，最新 `TRADE_DATE=2026-12-04` |
| `filter=(TRADE_DATE='2026-12-04')` | `success=true`，`count=5210` |
| `filter=(TRADE_DATE='2026-12-03')` | `success=false`，`返回数据为空` |
| `filter=(TRADE_DATE='2026-11-23')` | `success=false`，`返回数据为空` |

同一张表里**只有最新一天有行**，往前一天就是空。再把四个候选报表名各打一次
（`RPT_MFCFLOW_HISTORY` / `RPT_MFCFLOW_STOCK_HISTORY` / `RPT_MULTI_FUNDFLOW_ALL` /
`RPT_DMSK_TS_STOCKHISTORY`）全部 `报表配置不存在`。

判词 **`DATACENTER_GAPS_THE_MISSING_DAYS`**（**r2830 已退役，见下**）：它能把**今天**这一根 bar 供上去（5210 行、
字段含 `PRIME_INFLOW` / 超大单与大单的流入流出 / `RATIO` / 收盘价 / 涨跌幅），
但 r2574 要的「补上十个交易日」它做不到——**它不是历史表**。

> **r2830 勘正（退役该词）**：这个词把**否定事实**（它*不*覆盖全部缺口日）写成了**能力口吻**
> （它「gaps the missing days」），而且判词梯把它排在「尺子对不对得上」之前——于是 2026-12-12
> 那张面（4 个探针日里只有 1 天有全截面、重叠日两天空转、`field_verdicts` 全 `UNMEASURED`）
> 读起来像「这条车道可恢复」。现判词按读者提问顺序重排：
> `SERVES_NONE_OF_THE_PROBED_GAP` → `UNVERIFIED_AGAINST_PANEL`（尺子没被量过，禁付任何 fill 词）
> → `IS_A_DIFFERENT_RULER` → `COVERS_PART_OF_THE_PROBED_GAP` → `CAN_FILL_PART/PART_OF_THE_ROW`；
> 面里新增 `ruler_scored` / `overlap_rows_total` / `servable_days_now` / `probed_days` 与
> 三句 `verdict_facts`（数字全部来自被量的 dict）。自检 19→23 腿，含「未评分的尺子永不出 fill 词」
> 与「退役词不许回潮」两条。当日实测读数见 `results/moneyflow_datacenter_probe.json` 与
> `results/moneyflow_endpoint_matrix.json`（20:50 · 6 主机全 `REFUSED` · flake 0/12）。

顺带把「同尺子」这件事也量了，而不是假设：这张表 12 个值列里能对上 6 个
（收盘价、涨跌幅、主力净额、主力净占比、超大单净额净值 `INFLOW-OUTFLOW`、大单净额净值），
**中单/小单四列、超大单/大单两个净占比共 6 列它根本没有**（`BUY_*_RATIO` 是买入占比不是净占比）。
所以即便退一步用它做「今日兜底」，写进面板也只是一行里 6 格，另 6 格必须是「没量」而不是 0
（r1850：零与没量不是一件事）。这条已写成工具常量 `COVERED` / `ABSENT` 并被 L12 自检钉死。

---

## 3 结论二：`push2his` 没死，它**时好时坏**——而且坏的是请求形状，不只是主机

同一分钟内先后两次测同一批主机，读数完全相反：

| 主机 | 14:47 那次 | 14:56 那次 |
|---|---|---|
| `push2his.eastmoney.com` | REFUSED | **SERVES_ROWS**（120 bar，末 bar 2026-12-04） |
| `1.push2his.eastmoney.com` | REFUSED | **SERVES_ROWS** |
| `7.push2his.eastmoney.com` | REFUSED | **SERVES_ROWS** |
| `83.push2his.eastmoney.com` | REFUSED | REFUSED |
| `push2.eastmoney.com` | REFUSED | NO_KLINES（200 但无 data） |
| `82.push2.eastmoney.com` | REFUSED | NO_KLINES |

更关键的一条：**采集器自己的请求形状，命中率高于裸探针**。第一轮矩阵里 6 个主机全
REFUSED（裸探针 0/12），可同一时刻用 `update_moneyflow.fetch_one()` 的**原代码路径**取
6 只股票，有 2 只拿到了完整 10 个缺口日（120 行，末 bar 2026-12-04）。

两条请求的差别只有 UA 与 `ut=/_=` 参数。所以「push2 封了本机」这句话不成立：
**是连接级抖动 + 请求形状敏感**，不是机器级封禁。

判词 **`PUSH2HIS_FLAKY_BUT_REACHABLE`**。

### 抖动到底多大（同一只票连打 10 次）

`600000`，`fetch_one()` 原路径，每次间隔 1.2s：

```
第 1 次  RemoteDisconnected
第 2 次  OK  120 行 · 缺口 10/10 · 末 bar 2026-12-04
第 3 次  OK  120 行 · 缺口 10/10 · 末 bar 2026-12-04
第 4~10 次  RemoteDisconnected
```

**p ≈ 0.20（2/10）**，而每一次成功都**完整带着 10 个缺口日**——注意这一点：抖动只在
「连不连得上」，不在「连上之后少不少数」。抽样 6 只票同时段 2/6 = 0.33。合并看单次成功率
0.20~0.33 区间。

---

## 4 这对下一步意味着什么（算术，不是意见）

- 缺口**不是数据不存在**，是**每次请求有 ~70~80% 概率连不上**。
- 单次成功即满载 → 重试是充分手段，不需要换源、不需要新解析器。
- 成本是**请求数**：5226 只 × 期望尝试次数 `1/p`。
  p=0.25 时每只 ~4 次 → ~2.1 万次请求；按车道既有 2.5s 限速 ≈ **14~15 小时**；
  p=0.33 时 ≈ **11 小时**。这是**池作业**（>5min 长活入 `results/runnable_pool.json`），
  不是轮内活。
- 现役 `fetch_one` 的 `timeout=45s` 是错的量级：拒绝在 0.1~0.3s 就返回，
  等 45s 只会把抖动放大成挂死。诊断面用的是 8s。
- **迁移到 datacenter 不解决这件事**（结论一），但可以作为「今日兜底」的第二读法挂在
  面板之外，且必须如实标注 6/12 列缺失。

## 5 处方（下一轮，改的是共享面，本轮因竞争窗只写规格不动手）

`scripts/update_moneyflow.py::fetch_one`：

1. 每次尝试 `timeout=8s`；失败按 `0.6s → 1.2s → 2.4s` 退避，最多 4 次；
2. 4 次全败才计入 `attempts`（现有 conn-fuse 语义不变，仍然 3 连败停发）；
3. 主机面加一条降级序：`push2his` → `1.push2his` → `7.push2his`（实测这三个都会在
   某个时刻 SERVES_ROWS；`83.` 与 `push2.` 不作为同族备选——前者持续 REFUSED、
   后者 200 但无 data）；
4. 抓取成功后**不改** `merge_incremental` / overlap 校验 / 原子写任何一步——缺口日一次
   全带回来，既有 10 日 overlap 逐行校验正好是它的验收面。

## 6 未验证（如实）

- p=0.20 与 p=0.33 是**一个时段两次抽样**，不是全天画像；抖动是否与墙钟/源侧负载相关未测。
- 主机降级序里 `1.` / `7.` 只在一次矩阵里各成功 1 次，未做重复确认。
- 缺口 10 天是**日历口径**（`data/daily/sh510300.csv` 主源），未与交易所公告二次核对。
- 本轮**没有**写面板、没有补任何一天：竞争窗（`repo_write_contention` rc=3，另一宿主在写
  共享面）下只落新增文件面。
- datacenter 表的 `RATIO` 单位（百分数 vs 小数）本轮**未测**：因为采样日全空
  （只有 12-04 有行，而面板到 11-20），没有同日可比样本 → 工具里 `ratio_hypothesis()`
  两种假设都算、都不采信，等有重叠日再让数据裁决。
