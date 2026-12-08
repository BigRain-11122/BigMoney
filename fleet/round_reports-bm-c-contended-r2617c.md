# 轮报告 r2617c（bm-c · 同宿主竞争窗 · 只落新增文件面）

**水位：绿**（`results/watermark_red.json` red=false / lane=healthy，2026-12-08 17:53；可跑批 local_batch=1，board/pool 皆 0）

- **当前活**：C5「账面不可信」这条红的是非定案——新尺子证明钱一分不差（6/6 残差 0.00 CNY）
- **最近实物**：`scripts/paper_export_lag_ruler.py` + `results/paper_export_lag_ruler.json` + `qa/paper-export-lag-ruler-r2617c.md`（2026-12-08 17:5x，commit 1062b58eb0 已推 origin/main）
- **下个里程碑**：把 `paper_equity_recheck.py` 的豁免腿换成历史台账尺（修复规格已写进 QA 卡），让 C5 在调仓日不再假红 —— 需非竞争窗（≤48h）

## 本轮碰到的第一个事实：这不是单宿主窗

`python Tools\repo_write_contention.py --lookback-min 45` → **rc=3 CONTENTION**（证据 `results/_repo_write_contention.bm-c.json`）：
3 个宿主存活，本机另有两个 interactive 会话（pid 8656 起于 12-07 09:57、pid 4568 起于 12-08 09:52），
本轮开始前 **68 个共享面**由他宿主写过（含 `fleet/round_reports-bm-c.md`、`docs/live_book/*`、`research/ARBITER-BOARD.md`）。

按 r1907 同树多宿主律，本轮**只落新增文件面**：未改 `state-bm-c.json`、未写共享 `fleet/round_reports-bm-c.md`、
未写心跳、未跑 S6 链、未改任何既有脚本与既有 results 面。本文件就是这份轮报告。

## 主产出（2 分实物：能跑 + 能看 + 有证据）

**问题**：块面 `C5_paper_recon` 长期红，理由只有一句「账面不可信」——CEO 面读到的意思就是「钱算错了」。

**实测**：`results/paper_export/latest.json`（bar 2026-12-07）的 6 行，逐员与**同一根 bar 上已提交的台账**
（`git show fa37b024ab:results/paper/<T>_paper.json`）逐分相等：equity 与 positions_value 两个残差全部 **0.00 元**。
判词 `EXPORT_IS_A_COPY_OF_ITS_OWN_BAR`。

| 交易员 | 导出 equity | 12-07 台账 | 残差 | 导出持仓值 | 12-07 台账 | 残差 |
|---|---:|---:|---:|---:|---:|---:|
| COMPOSITE-CE-01 | 994,961.98 | 994,961.98 | 0.00 | 865,236.83 | 865,236.83 | 0.00 |
| COMPOSITE-CE-02 | 980,042.27 | 980,042.27 | 0.00 | 751,323.40 | 751,323.40 | 0.00 |
| DROUGHT-CE-01 | 994,450.43 | 994,450.43 | 0.00 | 0.00 | 0.00 | 0.00 |
| ENGULF-CE-01 | 988,582.44 | 988,582.44 | 0.00 | 0.00 | 0.00 | 0.00 |
| NEEDLE-DE-01 | 1,000,000.00 | 1,000,000.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| VOLATILITY-CE-01 | 992,450.02 | 992,450.02 | 0.00 | 401,605.21 | 401,605.21 | 0.00 |

**根因（可复现）**：`paper_equity_recheck.py` 的「差一根 bar」豁免腿用
`prior_bar_equity / prior_bar_positions_value` 重建昨天，而重建用的是**今天的持仓量**配昨天的收盘价。
两本书 12-08 都动过仓，于是「昨天」被算成了另一个组合：

- **COMPOSITE-CE-02**：12-08 卖掉 510050 → 旧尺子把 12-07 算成 632,951.76，真值 751,323.40，差 **118,371.64**
  （正好等于 510050 的市值）。
- **ENGULF-CE-01**：12-08 买回 512980（67,934.78 份）→ 旧尺子把 12-07 算出 49,864.13 的持仓，真值是空仓，差 **49,864.13**。

**所以这条豁免腿在「这根 bar 有交易」时按构造永远不成立**：它只在两本书都不动仓的日子放行，
每个调仓日印一次「钱对不上」。这正是「一条永远说不对的红」（r1850 族），C5 因此常年挂红。

**自证**：`selftest` **11/11 全绿**（含容差边界、历史不符必红、无历史不算通过、缺台账点名）；
`run` rc0 判词如上；`check` rc0 CHECK_OK（面与导出 bar 一致，陈旧会印 STALE rc3）。

## 竞争窗纪律与未完成

| 项 | 本轮状态 |
|---|---|
| 改 `scripts/paper_equity_recheck.py`（真修复） | **未做**——共享面，留非竞争窗；规格已写死在 QA 卡 |
| 改 `research/QUANT-BLOCKS.json` / `research/QUANT-BLOCK-BOARD.md` | **未做**（共享面）；C5 行盘上**仍是红的** |
| `state-bm-c.json` 轮号 +1 / 心跳 / 共享轮报告 | **未做**（peer 会话在写），故本轮以 `r2617c`(c=contended) 自成一件 |
| 方法论资产卡 append（`knowledge/METHODOLOGY_ASSETS.md`） | **未做**（共享面），教训先落在 QA 卡 |
| S6 数据链（`Tools\s6_chain_bmc.py`） | **未跑**（r1907：竞争窗禁重跑链） |
| 冒烟 | 冒烟是 peer 会话那一次，`SMOKE_RUNNING` pid 27932 在跑（17:54 时 647/702 腿、17:56 时 712/771 腿，持续生长）；按复用律**不起第二张**、结果归 peer 采信 |
| 孤儿面 | **1**：pid 14972 = ComfyUI（127.0.0.1:8188）父进程已死且空闲——**自媒体媒体域**，非本司收编范围，未击杀（`results/_orphan_face_probe.bm-c.json`） |

## 收口

- 提交：`1062b58eb0`（3 文件 +739 行：脚本 / 结果面 / QA 卡），已推 origin/main。
- **本地未达 origin commit 数 = 0**（推送后 `HEAD..origin/main`=0，`origin/main..HEAD`=0）。
- 令回执差集：`fleet\orders\O-*.md` 共 **119** 件，心跳 `orders_ack` **380** 条，**未回执 0**。
- 下轮指针：①非竞争窗把 `prior_bar_*` 换成历史台账尺并补三条 selftest 腿（规格见
  `qa/paper-export-lag-ruler-r2617c.md` §修复规格）→ 重跑 `paper_equity_recheck.py` 看 C5 翻绿；
  ②同尺检查 `strategy_scorecard` 读者（R3）是否同一病根；③教训入 `knowledge/METHODOLOGY_ASSETS.md`。
