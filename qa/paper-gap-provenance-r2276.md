# QA 卡 — paper_gap_provenance（r2276 bm-c）

- 面：`scripts/paper_gap_provenance.py` → `results/paper_gap_provenance.json` + `research/PAPER-GAP-PROVENANCE.md`
- 触发：`research/QUANT-BLOCK-BOARD.md`（16:21 生成）把 **C5_paper_recon** 判红（`verdict=BREACH != PASS`，红块说明「账面不可信」）。读者会把它读成「钱算错了」。
- 本轮答案：**不是钱错了，是读者面比它的输入更旧**——`verdict = COPY_NOT_MONEY`，5/6 交易员合计 **+34,238.82 元**，逐条归因 `COPY_OLDER_THAN_ITS_INPUTS`。

## 实测（2026-11-29 17:2x，evidence_cutoff=2026-11-27）

| 交易员 | gap (元) | 持仓同值 | 差额全在现金 | 读者早于输入 | 账本 cutoff < 记账日 | 记账日 | 判词 |
|---|---|---|---|---|---|---|---|
| COMPOSITE-CE-01 | +3,196.39 | yes | yes | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| COMPOSITE-CE-02 | +11,486.91 | no | no | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| DROUGHT-CE-01 | +5,549.56 | yes | yes | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| ENGULF-CE-01 | +11,165.70 | no | no | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |
| NEEDLE-DE-01 | 0.00 | yes | yes | yes | yes | 2026-11-28 | AGREES（空仓，无 gap） |
| VOLATILITY-CE-01 | +2,840.26 | no | no | yes | yes | 2026-11-28 | COPY_OLDER_THAN_ITS_INPUTS |

## 硬事实（都可机械复核）

1. `results/strategy_scorecard.json` 的 `generated = 2026-11-28T22:18:07`；`firm/traders/*.json` 中 6 个 LEAGUE 面的 mtime = `22:20:04..22:20:14`。**读者面比它的输入早 2 分钟**，结构上不可能看见 22:20 的改动。
2. `git diff HEAD -- firm/traders/COMPOSITE-CE-01.json` 显示 22:20 那次写入把 `paper.monthly_returns[-1]` 由 `-0.0134` 改成 `-0.0167`、`current_dd` 由 `-0.0306` 改成 `-0.0338`、`as_of` 由 `2026-11-27` 推到 `2026-11-28`。
3. 第一栏 `gap = reader.equity - ledger.equity`；`positions_value` 两侧都是 `943,225.96`（完全同值），差额 3,196.39 全部落在现金行（`cash_gap == gap`）→ **估值同源，不存在价格锚分歧**。
4. `firm/traders/*.json` 的 `paper.as_of = 2026-11-28`，而 `data/daily/sh510300.csv` 的最后一根 bar 是 `2026-11-27`，`2026-11-28` 是周六、不在日历里 → 记账被推到一个非交易日（本面只记录 `BOOK_DAY_NOT_A_TRADING_DAY`，不改账）。

## 验证

- `--selftest` **11/11 PASS**：
  - L1 读者更旧 → `COPY_OLDER_THAN_ITS_INPUTS`
  - L2 持仓同值 + 差额全在现金 → 两条判据同时为真
  - L3 账本面更旧时 → 不被叫 stale（判词降到 `REAL_BREACH`）
  - L4 记账日不在日历 → `LEDGER_MISLABELS_THE_DAY`，且「cutoff 早于记账日」只记录不判错
  - L5 非日历记账日被点名
  - L6 持仓不同值 → **绝不**被宽宥成陈旧副本
  - L7 两侧相等 → `AGREES`、总差 0
  - L8 缺一侧 → 0 行而不是假绿
  - L9 `--check` 在新面上 rc0、手改一位即 rc4
  - L10 缺已发布面 → rc3 STALE
  - L11 页面可从面渲染且自带判词
- `--check` **rc0**（重算与已发布面逐字段一致：6 traders / COPY_NOT_MONEY / +34,238.82）。

## 本轮自捕（都已修）

1. **`%+,.2f` 不是合法格式串**——`render()` 首跑直接 `ValueError`，而当时自检全绿：selftest 只测 `measure()`/`check()`，从不渲染页面。补 **L11「页面必须可从面渲染」** 腿后立刻抓出第二个更严重的：`out = [face]` 把 dict 塞进了行列表，`"\n".join` 必 `TypeError`。**教训：凡有页面的面，自检必须有一条腿真的把页面渲染出来**，否则格式与拼接缺陷会直接进读者手里（r2247 同族：`%` 参数量不匹配）。
2. **两个日期可能指不同的对象**——首版把 `ledger.cutoff`（价格锚定日）与 `trader.paper.as_of`（记账推进日）当同一个日期比，判 `LEDGER_DATES_TOO_EARLY` 并升格为错标判词。按 r2226「同一句里两个词必须各自点名所属对象」，改为：字段改名为 `ledger_cutoff_earlier_than_book_day`、只在 `clauses` 里作为**观察**记录并写明两种语义可能合法地不同；判词分支只保留 `book_day_not_a_trading_day`（那才是硬缺陷）。
3. **临时树缺目录**——`write_face` 接上页面写出后，L9 在临时树上 `FileNotFoundError`（没有 `research/` 目录）。补 `os.makedirs(exist_ok=True)`；这是「自检必须能在临时树上跑通」的老账（n 例同族）。

## 未做 / 未验证（如实）

- 没有重 derive `strategy_scorecard`：`scripts/strategy_scorecard.py` 自 r378 起是 **bm-a 单机执笔守卫**（host=bm-a），bm-c 跑会诚实跳过。所以「把 C5 变绿」的修法落在 **bm-a 窗**（重 derive scorecard）或 **block_red_ownership 的 writer_allowed 归属门**，不在本机。
- 没有碰 `results/paper_equity_recheck.json` 的 `evidence_cutoff` 标签：它印的 11-27 是**价格锚**，与记账日 11-28 不是同一件事；本面把这层语义边界记录下来，但不改别人的面。
- 22:20 那次写入到底是谁写的（哪个进程/是否周六误记）未查进程台账；本面只证明「记账日被推到周六」这个事实，不追溯写者。
- 「记账日推到非交易日」是否影响后续所有 paper 记账（月度回报是否多算一天）未量化，留作下一步。

## 下一站（窗 ≤48h）

把 `COPY_NOT_MONEY` 这句话接进 CEO 页/执行单（共享面，需让路窗或 bm-a 席代接），并查清 22:20 写入者与「周六记账」是否给月度回报多算一天。
