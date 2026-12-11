# QA — regime_cap_binding_days 的 STALE 尺子（r2741）

**轮次**：bm-c r2741 ｜ **类型**：修红（机制缺陷，非读数缺陷） ｜ **日期**：2026-12-11 09:1x

## 1. 症状（上轮链记录点名）

`python scripts/regime_cap_binding_days.py check` → `rc=3 CHECK FAILED: published face disagrees with a fresh derive on verdict`。

上一张面（r1983 代）判词 `THE_ONE_COMPLIANT_DAY_IS_OUTSIDE_THE_BEAR`，重推判词 `FACES_ARE_ONE_GENERATION_APART`——**同一个 `evidence_cutoff`（2026-12-09），两个判词**。

## 2. 根因

这张面有三张输入：

| 输入 | 上轮代际 |
|---|---|
| 纸盘导出（`results/paper_export/export-*.json`） | 2026-12-09 |
| 帽子面（`results/regime_cap_vs_book.json`） | 2026-12-10 |
| RED 标签（`results/regime_state.json`） | 2026-12-10 |

`check()` 的 STALE 尺子只量 `evidence_cutoff`，而 `evidence_cutoff` 是从**导出**派生的。帽子和 RED 标签各前进一根 bar、导出没动，于是：

- 重推判词按设计变成 `FACES_ARE_ONE_GENERATION_APART`（诚实：三面差一代）；
- 但尺子认为「cutoff 没动，那就不该变」，直接落到 `CHECK FAILED`。

这是 r2475 判例族：**一条永远不说 STALE 的红，链永远治不好它**——写手要听到 STALE 才会被付钱重推，`CHECK FAILED` 只会让红挂着。

## 3. 修法（r1934 正法：输入代际入面）

1. `build()` 在 payload 里新增 `input_cutoffs = {paper_exports, cap_face, red_labels}`——把「这张面是按哪一代的输入算的」写成读数的一部分。
2. 新增 `judge_check(published, fresh)` 三态：`OK` / `STALE`（有输入换了代）/ `FAILED`（输入同代而读数不同）。
3. **输入换代理应压过读数一致**：即使所有派生键都没变，只要 `input_cutoffs` 不同就判 STALE——因为「这张面自报的 as-of」本身就是读者会信的那句话，把 12-09 当今天就是错的。
4. 老面（无 `input_cutoffs` 字段）首跑即 STALE = 诚实的「重推我」，不是缺陷。
5. `_sentence` 与 `render_md` 口径节各加一句输入代际声明，读者一眼看到三面各在哪一天。

## 4. 证据

| 项 | 结果 |
|---|---|
| `--selftest` | **15/15 PASS**（新增 5 腿：同输入同读数→OK；帽子面单独换代→STALE 且点名 cap_face；RED 标签单独换代→STALE 且点名 red_labels；同输入不同读数→CHECK FAILED；老面无字段→STALE 三键全点名） |
| `run` | rc=0 ｜ 判词 `FACES_ARE_ONE_GENERATION_APART` ｜ cutoff 2026-12-09 |
| `check` | **rc=0 CHECK OK: 48 sessions, 11 bear, 25 RED -- all derivation keys agree** |
| 冒烟腿 `cap_family_wiring_problems()` | `[]` PASS（verdict/cutoff/generated 三字段齐、链序不倒挂） |
| 链腿登记 | `Tools/s6_chain_bmc.py` 既有 `("regime_cap_binding_days", check, run)` 未改 |

## 5. 读数（本轮面）

- 纸盘历史 48 个会话：**25 个 RED、11 个真熊市**；
- **14 个 RED 会话不满足大熊市双条件**（2026-11-02、11-06、11-09、11-10、11-11、11-12、11-13、11-27、11-30、12-01、12-02、12-03、12-04、12-08）——按 R-配3 原文，那些天 20% 帽子根本不生效；
- 残留：合规读数停在导出能覆盖的最后一天（12-09），**差一代**；纸盘导出补上 12-10 会话后本面自然重推即可（无需人工）。

## 6. 自捕

- 首版 `judge_check` 在「输入换代但读数全同」时返回 OK（先比 diffs 再比 moved），两条新腿当场判负——正是 r2475 的反面：面绿了但收据旧了。改成 moved 优先。
