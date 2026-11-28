# QA — minute_lane_decision（r2252-contention，bm-c）

面：`scripts/minute_lane_decision.py` → `results/minute_lane_decision.json` + `research/MINUTE-LANE-DECISION.md`
数据：`data/minute_feed/{510050,510300,510500,512100,588000}.csv`（滚动五员，47 个可用会话，2026-09-15..2026-11-27）
对照：`data/daily/<code>.csv` 收盘价（逐位相等判据）
成本尺子：`COST_SIDE_BP` 从 `scripts/zt_seal_entry_reality.py` import（13.041 bp/边，不另造一套）

## 本轮为什么是这个面

`research/WORK-BANK.json` 的两张 blocked 卡之一写着
`minute_intraday_reversal … blocked_reason: 本机无分钟线车道（停在 2026-11-20 且仅部分标的）`。
盘上实测：滚动五员已到 2026-11-27（各 47 个可用会话），另五员停在 2026-09-28 且是
`update_minute_feed.FROZEN_CODES` 的**设计内冻结**。所以「被数据卡住」这条理由只剩一半成立，
本轮把它变成一次判定：这么点数据能定什么、不能定什么，以及要多少会话才问得起。

## 验证（全部实跑）

| 项 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/minute_lane_decision.py --selftest` | **29/29 PASS** |
| 生成 | `... --write` | rc=0，写 JSON + MD |
| 复核 | `... --check` | **rc=0 CHECK OK**（页面逐行重算 + 12 个 JSON 字段对撞） |
| 负控 1（页面改一位） | 8.38→8.39 | **rc=3 `CHECK FAILED line 8`**，还原后 rc=0 |
| 负控 2（JSON 改字段） | `rest_of_day.mean_bp=999` | **rc=3 `json field rest_of_day differs`**，还原后 rc=0 |
| 负控 3（伪造 inputs） | `inputs='deadbeef…'` | **rc=3 `STALE FACE_BEHIND_INPUT`**，还原后 rc=0 |

自检覆盖（挑要的）：会话聚类（同日五只＝一个赌注）、flat 序列无 t、MDE∝1/√n（逐位断言）、
needed_sessions 公式钉死（(2.80×180/20)²=636）、去均值后 ±1 反转保号、corr 的 se 用会话数、
分档六格互斥且全覆盖、两个判词分支各自正反、盘口算术（首分钟=1 根、30 分钟=30 根、全日=240 根、
1% 参与率×5 名=5）、缺日线面板必须报 unmeasured 而非 PASS、渲染幂等 + 一位改动必破。

## 结论（面里印的）

- 判词：**NO_MEASURABLE_INTRADAY_REVERSAL**。r_rest 均值 8.38 bp（会话聚类 t=0.32），
  会话 MDE 74 bp；corr(r_first, r_rest)=+0.0721（t=0.49）；六格分档无一过 Bonferroni |t|≈2.64。
- 反推要多少会话：50 bp→104、20 bp→644（2.6 年）、10 bp→2,576（10.6 年）；往返成本 26.082 bp。
- 执行面（它真正能定的）：**OPEN_PRINT_IS_FREE_AT_THIS_SIZE**。20 万/名＝首分钟成交额中位数的 0.302%；
  1% 参与率下最紧的 510050 支撑 3.3 百万一本。等 30 分钟再买的池化价差 −4.91 bp（t=−0.82），
  波动归一并=−1.25，都不显著 → 「没有可测的价格漂移」。
- 数据自证：滚动五员 **235 天逐位比对 0 失配**（MATCHES_DAILY_CLOSE_WHERE_OVERLAPPING）；
  511880/511990 的 16 天日线面板无行、513100 会话全部 <200 根，判词不写成「全部相等」。

## 未做／未接线（如实）

- 未接 `Tools/s6_chain_bmc.py` 与 `smoke_test.py`：两者都是共享面，本轮 `repo_write_contention` **rc=3 CONTENTION**
  （peer 宿主 pid=52748 存活），按 r1907/r1927 只落新增文件面。
- 未写 `research/WORK-BANK.json` 与 `research/BENCH-VERDICT-BOOK.md`（共享面）：本面对该卡的答复原文写在
  MINUTE-LANE-DECISION.md 第六节，下一非竞争轮照抄入库。
- 分钟线看不到排队与冲击成本；本面量的是价格漂移，不是成交成本。
- 首日 2026-09-15 各标的盘中起抓（66-67 根），已剔除。
