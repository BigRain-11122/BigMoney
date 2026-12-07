# QA 卡 · cb_gate_transfer_audit · r2597 bm-c

面：`scripts/cb_gate_transfer_audit.py`
产物：`results/cb_gate_transfer_audit.json` + `research/CB-GATE-TRANSFER-AUDIT.md`
证据截止：2026-12-07

## 这面回答什么

cb_gate 家族（dial → band_census → hysteresis → band_geometry → floor_funding →
floor_terminal）连续数轮在同一本书上把一把闸越做越深。本面问一个此前没被问过的问题：
**那本书是我们的钱吗？**

## 判词

`GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK`

闸的门读的是可转债池的便宜度 250 日分位（`cheapness_series -> pct_series`）；
生产书 `nobond_vt08` 的输入是 ETF 六因子横截面秩 + 8% 波动目标，没有这一列。

## 对照（全部从冻结面读，不手抄）

| 维度 | 闸的书 | 生产书 |
|---|---|---|
| 资产域 | 转债池 1066 codes / 4717 bars | ETF 全池（含跨境） |
| 门的输入 | 转债便宜度分位 | 无此序列 |
| 最深坑 | −25.16%（census baseline；hysteresis 父臂 −22.32%） | −10.21% |
| 年化 | 8.45%（census）/ 8.29%（hysteresis 父臂） | 11.48% |
| 夏普 | 0.831 / 0.930 | 1.131 |
| 减仓机制 | 估值闸 keep=0.25 | 8% 波动目标 |

两书回撤深度比 = **2.464×**（L5 断言 ≥1.5×）。

## 闸自己的结论（verbatim 引用，不重述）

- `floor_terminal` = `NO_BAND_PAYS_FOR_ITSELF`（78 格带×地板，0 格保险划算）
- `floor_funding` = `SIZING_NEVER_PREFERS_THE_BAND` + `KILL_WINDOW_IS_1.32PP_WIDE`

## 两条出路

- **A 关线归档**：闸在自己书上已判负、且无生产输入。代价=0（面留可读）。
- **B 立项可转债策略线**：闸是转债估值闸，只有在转债书上才有输入。代价=P1 署名票
  + 数据 + 引擎 + 预注册（CEO 令 O-1620 下放非重大自决权）。

## 验证

| 项 | 结果 |
|---|---|
| `selftest` | **12/12 PASS** |
| `run` | rc0，`verdict=GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK` |
| `check` | **CHECK_OK**（判词/行数/行序/same_domain/gate_input 块/cutoff 全重推） |
| 负控 3 条 | L7 把 input 行标 same_domain → 判词翻 `GATE_MAY_TRANSFER`；L8 生产书不可读 → `PRODUCTION_BOOK_UNREADABLE`；L9 spec 缺 gate_q → `GATE_SPEC_UNREADABLE` |
| 未识别参数 | `selftestx` 类裸词 → `UNKNOWN ARGUMENT` rc2（r2576 族：不许掉进默认 build 分支） |

## 自捕两处

1. 首版 `main()` 只认 `--selftest` 双横线，裸 `selftest` 被自己的「未识别词抛错」逻辑
   拦下 → 自检第一次运行 rc2。修成两种形态都收。
2. L3 期望「更深的那本」时先按 `hysteresis.parent_arm`（−22.32%）写死，实跑选中
   `census.baseline`（−25.16%）——已改成 `min(all, key=maxdd)` 从两个源现取，
   不写死来源。

## 不做什么

- 不选参数、不给推荐（r2289）。
- 不重跑引擎：所有读数来自已冻结的面。
- 不关闸、不删面：关线是 route A 的票面动作，本面只把事实钉住。
