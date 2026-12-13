# QA · r2842 · 192 条回测的腿现在会自己说「我是不是已经算过」

> 轮 r2842 · bm-c · dept:工程/研究 · 两道修（同一族：r2766「读者面必须排在它的生产者之后」+ r1850「自检只重算自己」）

## 一句话

链上有四个腿每次经过都要重算 192 条样本内回测（`etf_sign_cells` / `etf_sign_pit_combo` / `etf_equity_alpha` / `etf_book_causal_rebuild`），
于是 checkonly 审计给它们 75 秒预算时全部 `UNPROBED_TIMEOUT`——**面明明是当前的，探针却永远等不到**。本轮先修 `etf_sign_cells` 一个：
`run` 变成幂等（1.41s 而不是 75s+ 超时），`check` 第一次会喊 **STALE 并给 rc3**。顺带修掉审计面的第四种红：
「源关了」原来没有名字，被算成 `UNEXPLAINED_RED`（一条没人能命名的红）。

## 修 ① · `scripts/etf_sign_cells.py` 的幂等与陈旧腿

**病灶**：`run()` 无任何短路——面板停在 2026-12-11、面也停在 2026-12-11，每次仍重算 3 格 × 64 臂。
`check()` 只从已存 payload 重推 gate，**从不比较面板当前尾 bar**，所以这条腿永远不可能自己说 STALE（r1850 家族）。

**正法**（三道独立事实全一致才准跳）：

| 事实 | 判据 | 不一致时 |
|---|---|---|
| 面可读 | `OUT_JSON` 存在且可解析 | 重算 |
| 面在面板当前 bar 上 | `staleness_note(evidence_cutoff, panel_bar())` 为 None | 重算 |
| 面由本脚本算的 | `script_digest` 相等（脚本改了要重算） | 重算 |

`panel_bar()` 读一个日线 csv 的尾行（`data/daily/sh510300.csv`），**不构 1,659 条面板**；读不到返回 `None`（未知），
永不返回日期——「读不到尺子的检查不算通过」（r1850/r2762）。

**实测**（活面，面板 2026-12-11，面 2026-12-11）：

```
python scripts/etf_sign_cells.py --check   -> rc 0  1.57s  verdict=sign_order_cell_dependent stable=3/6
python scripts/etf_sign_cells.py run       -> rc 0  1.41s  no-op: face already priced on panel bar 2026-12-11
```

改前：`run` 75s 超时（rc124，UNPROBED）。改后：1.41s no-op。**约 50×**。

## 修 ② · `scripts/chain_contract_checkonly_audit.py` 的第四种红

**病灶**：`CONTRACT = ("stale", "face missing")`、`DRIFT_WORDS = ("behind","moved","advanced","drift","changed")`。
`lane_source_truth --check` 印的是 `SOURCE_DOWN ... 33 of 40 logged lines are source-failure verbs`——
两个词表都不命中，于是落进 `UNEXPLAINED_RED`（「一条没人能命名的红」）。可它**有名字**：源关了。
把它读成「没有原因」会派人去重写一张面，而那张面唯一的毛病是上游 502。

**正法**：新增 `SOURCE_WORDS` + 状态 `SOURCE_BLOCKED` + 判词 `CHECKONLY_SOURCE_BLOCKED`。
优先级：`DEFECT_RED > STALE_UNPAYABLE > SOURCE_BLOCKED > SILENT_FREEZE > UNEXPLAINED_RED`——
**同时**印出 stale 与 source 的腿仍判 `STALE_UNPAYABLE`（欠的重建先还），不会被「源关了」藏起来。

**实弹**（本机此刻真跑 `lane_source_truth --check`，rc3）：

```
rc= 3
classify_now= SOURCE_BLOCKED            # 改前 = UNEXPLAINED_RED
verdict_now= CHECKONLY_SOURCE_BLOCKED
moneyflow  SOURCE_DOWN  panel_tail=2026-11-20 expected=2026-12-11 files=40/5228 log_fail=33/40
```

**这不是我们的 bug**（r2594 取证）：`results/moneyflow_egress_truth.json` = `EGRESS_LEVEL_BLOCK`，
6/6 端点全拒（3× 502 Bad Gateway + 3× RemoteDisconnected），`alive_families: []`。
所以正解是「诚实命名」而不是「重写面板」。

## 自检腿

- `etf_sign_cells --selftest` **17/17**（新增 L6/L7/L7b/L7c/L8/L8b：尺子语义、缺失面不算 no-op、--force 覆盖、落后必须重算、改脚本必须重算）
- `chain_contract_checkonly_audit --selftest` **23/23**（新增 4 腿：源码面真实行→SOURCE_BLOCKED、stale 优先、verdict 优先级两腿）

## 未做（如实）

- 另外三个 192 臂腿（`etf_sign_pit_combo` / `etf_equity_alpha` / `etf_book_causal_rebuild`）**尚未加同一道幂等门**，本轮只修一个作范式。
- 在飞的全量 checkonly 扫（pid 87672，16:11 起）加载的是改前模块，它的行仍用旧分类；新分类的活面证据**归下一轮**采信。
- 全链 579 腿本轮只跑 2 条定向腿。
