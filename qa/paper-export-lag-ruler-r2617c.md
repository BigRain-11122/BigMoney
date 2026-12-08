# QA — paper_export_lag_ruler（r2617c bm-c，contended 窗）

## 结论

- `python scripts/paper_export_lag_ruler.py selftest` → **SELFTEST ALL PASS 11/11**
- `python scripts/paper_export_lag_ruler.py run` → **EXPORT_IS_A_COPY_OF_ITS_OWN_BAR**，rows=6，unexplained=0，residue=**0.00 CNY**
- `python scripts/paper_export_lag_ruler.py check` → **CHECK_OK**（面与导出 bar 2026-12-07 一致）
- 证据：`results/paper_export_lag_ruler.json`

## 这一面回答了什么

块面 `C5_paper_recon` 长期红、理由一句话「账面不可信」。本面回答的是**钱到底有没有错**：

导出面 `results/paper_export/latest.json`（bar 2026-12-07）的 6 行，逐员与**同一根 bar 上已提交的台账**（`git show fa37b024ab:results/paper/<T>_paper.json`）
逐分相等——equity 与 positions_value 两个残差全部 **0.00 CNY**。导出不是错的数字，是**昨天的正确数字**。

| 交易员 | 导出 equity | 12-07 台账 equity | 残差 | 导出 positions | 12-07 台账 positions | 残差 |
|---|---:|---:|---:|---:|---:|---:|
| COMPOSITE-CE-01 | 994,961.98 | 994,961.98 | 0.00 | 865,236.83 | 865,236.83 | 0.00 |
| COMPOSITE-CE-02 | 980,042.27 | 980,042.27 | 0.00 | 751,323.40 | 751,323.40 | 0.00 |
| DROUGHT-CE-01 | 994,450.43 | 994,450.43 | 0.00 | 0.00 | 0.00 | 0.00 |
| ENGULF-CE-01 | 988,582.44 | 988,582.44 | 0.00 | 0.00 | 0.00 | 0.00 |
| NEEDLE-DE-01 | 1,000,000.00 | 1,000,000.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| VOLATILITY-CE-01 | 992,450.02 | 992,450.02 | 0.00 | 401,605.21 | 401,605.21 | 0.00 |

## 红从哪来（根因，可复现）

`scripts/paper_equity_recheck.py` 的 R1「差一根 bar」豁免分支用
`prior_bar_equity / prior_bar_positions_value` 重建「昨天」——而它重建时用的是**今天的持仓量**配昨天的收盘价。
两本书在 12-08 都动过仓，于是「昨天」被算成了另一个组合：

- **COMPOSITE-CE-02**：12-08 卖掉 510050（`gone_since_export=["510050"]`）。按今天的 7 只重算 12-07 只值
  632,951.76，导出（真实的 12-07，含 510050）是 751,323.40 → 差 **118,371.64**，全额等于 510050 的市值。
- **ENGULF-CE-01**：12-08 重新买入 512980（`added_since_export=["512980"]`，67,934.78 份）。按今天的持仓重算
  12-07 有 49,864.13 的持仓，而真实的 12-07 是空仓 → 差 **49,864.13**。

也就是说：**这条豁免腿在「这根 bar 上有交易」时按构造永远不成立**。它只在两本书都不动仓的 bar 上才会放行，
所以每个调仓日都会印一次「钱对不上」的红。本面 `old_ruler` 字段把旧尺子的读数原样保留，读者能看见差在哪。

## 修复规格（留给下一轮，本窗未动共享面）

`prior_bar_equity / prior_bar_positions_value` 改为读**那一根 bar 自己的台账版本**：

1. 取导出面的 bar `D`，在 `results/paper/<T>_paper.json` 的 git 历史里找**最新的 `cutoff == D`** 的版本；
2. 用该版本的 `capital` 直接比对（本面已实现，`historical_ledger()`）；
3. 找不到历史 → 印 `NO_HISTORICAL_LEDGER`，**不许当放行**（既不豁免也不定罪）；
4. selftest 至少三条：同 bar 相等 / 差一根 bar 且当日动过仓仍豁免 / 历史对不上必须仍是红。

## 未完成

- 本窗竞争探针 **rc=3 CONTENTION**（peer pid 8656/4568 在写共享面，68 面本轮前由他宿主写过），
  按 r1907 同树多宿主律：只落新增文件面，**未改** `scripts/paper_equity_recheck.py`、未改 `research/QUANT-BLOCKS.json`、
  未碰 `state-bm-c.json` / `round_reports-bm-c.md` / 心跳，因此 C5 这一行在盘上**仍是红的**。
- 方法论资产卡未 append（`knowledge/METHODOLOGY_ASSETS.md` 属共享面，同因留待非竞争窗）。

## QA charter 自检

| 项 | 状态 |
|---|---|
| 离线自检腿全绿 | ✅ 11/11 |
| 实弹运行 rc0 且判词与数据一致 | ✅ EXPORT_IS_A_COPY_OF_ITS_OWN_BAR |
| check 子命令能对自己的陈旧说话 | ✅ rc0 OK / rc3 STALE 双态实现 |
| 证据面带 `evidence_cutoff` | ✅ 2026-12-07 |
| 零网络、零引擎、零判据宣称 | ✅ 只读已提交面与本地面板 |
| 阴性对照被钉死 | ✅ L2（容差边界）/L4（历史不符必红）/L5（无历史不算通过）/L6（缺台账点名） |
| 是否宣称已修复生产门 | ❌ 未修复，只交证据与规格 |
