# QA 卡 — cb_print_usable_book（r2280 bm-c）

- 面：`scripts/cb_print_usable_book.py` → `results/cb_print_usable_book.json` + `research/CB-PRINT-USABLE-BOOK.md`
- 触发：r2278 只答一个 bar（20 只里 2 只印刷不可用）、r2279 答了 141 格的比例（4.93×），**两面都没搬过一个元**。
  本轮问最后一问：**不许买这些名，这本书的钱变多还是变少？**
- 判词（第一跑前冻结）：**`PRINT_HYGIENE_DOES_NOT_MOVE_THE_BOOK`**（Δ年化 −0.41pp，在 1pp 档内）。
  隔离版（空位留现金）−0.53pp，同一档。

## 实测（2026-11-29 17:5x，evidence_cutoff=2026-11-27，面板 4,711 bar / 1,051 只 / 791,526 行）

| 书 | 年化 | 夏普 | 回撤 | 波动 | 终值 | 年换手 |
|---|---|---|---|---|---|---|
| as_published（照原样） | **7.4202%** | **0.7640** | −22.5885% | 10.0700% | 4.0031 | 4.597 |
| print-usable-only（下一名补位） | 7.0084% | 0.7161 | −23.2612% | 10.2266% | 3.7160 | 4.669 |
| print-usable-cash-fill（空位留现金） | 6.8928% | 0.7123 | −23.2612% | 10.1120% | 3.6390 | 4.637 |

| 量 | 值 |
|---|---|
| Δ年化（补位 / 现金） | **−0.4118pp / −0.5274pp** |
| Δ夏普 / Δ回撤 / Δ波动 | −0.0479 / −0.6727pp / +0.1566pp（补位） |
| 终值差 | 19.4 年少 **7.17%**（补位）/ 9.10%（现金） |
| 账面平均停在冻结印刷里的比例 | **2.71%**；最高 **29.5%**；1,496/4,711 bar（31.8%） |
| 调仓格换过人 | **68 / 141**（与 r2279 的 68 格同数） |
| 剔掉名额 | 102（其中 101 在原名单内） |
| 池子自己凑不出 20 只可用名 | **9 格**（最少 17 只） |
| 解冻跳（≥10% 且前冻 ≥5 根） | **11 次**，当日合计 **+12.05pp**（最大 2019-04-25 128043 +50.6%，+2.56pp） |
| 差集中在哪一年 | **2015：−8.27pp（补位）/ −10.22pp（现金）** —— 崩盘年，冻结名是唯一没跌的东西 |

## 硬事实（可机械复核）

1. **转录被验证，不是被声称**：重放 `cb_dual_low` 已发布格 abs_diff = cagr 0.0 / sharpe 8.9e-16 / maxdd 3.3e-16 / vol 1.4e-17（tol 1e-9）。
2. **跨面逐格相符**：本面重放数出名单坏名额 101（2,820），r2279 独立实现 `picks.print_slots=101`，同一 cutoff，`cross_face.compared=true, ok=true`。
3. 规则与判据全 import：过滤带取自 `cb_dual_low` 口径常量、印刷判据取 `cb_print_freshness_gate.measure`（经 `cb_print_drag_history._classify`），本面零重写判据。
4. `post_run_read`（`FROZEN_NAMES_BEHAVE_LIKE_CASH`）标注「跑完之后写」，**没有覆盖冻判词**；冻判词与年度表同时印。
5. 偏向声明：`print-usable` 书仍可按冻结价卖出冻结名（真实世界可能卖不掉），这条虚构**对 usable 书有利**，
   所以 −0.41pp 是偏向 usable 书的读数；留着它，差异才只归买入规则。

## 验证

- `--selftest` **33/33 PASS**：FrozenIndex 冻跑计数（4/0/1/None 四态）；索引与 gate 同族判定一致；合成面板上
  **veto 剔掉冻结榜首 / 重放不剔 / 冻结名平走仍胜过被它挤掉的下行名 / 重放照样数自己的坏名额 /
  首根 bar 只有短史不被否决**；parked 序列落在 [0,1]；wrangle 三条算术（cagr_pp / 终值比 / 停放均值与 bar 数）；
  判词四分支（增 / 减 / 死区 / 无可读）；**check 两色两词**（输入动 → rc3+STALE；自相矛盾 → rc3+CHECK FAILED 且不含 STALE；缺面 → rc3+STALE）；
  面可读性与规则披露（face 名 / cutoff / veto_does_not_touch / caveats / 至少一格真换过人）；cross_face 同 cutoff 必相符。
- `--check` **rc0**（`check ok  verdict=PRINT_HYGIENE_DOES_NOT_MOVE_THE_BOOK  rebalances=141  cagr_pp=-0.412`）。
- 负控：selftest L9 在临时副本上实弹三种红（改 panel mtime → STALE；改 `delta.cagr_pp` → CHECK FAILED 且无 STALE；删面 → STALE），
  不动正典文件。

## 未做 / 未验证（诚实）

- 「印刷可用」**没有**做成选券前置闸（`cb_book_ticket_floor` / `cb_dual_low` 是共享面，本轮 `repo_write_contention` rc=3 让路）。
- 没有接 S6 链腿（`Tools/s6_chain_bmc.py` 是共享面）。
- 面板无成交量/额/笔数：测印刷，不测成交。
- 只一条规则带、一档成本、相位 0；结论只对这本书成立。
- 方法论卡未并入 `knowledge/METHODOLOGY_ASSETS.md`（共享面让路）；正文留在研究页与本节。
