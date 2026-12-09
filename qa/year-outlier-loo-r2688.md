# QA · 单年剔除（LOO）与口径拆解面（r2688）

对象：`scripts/etf_book_year_outlier_loo.py` · `results/etf_book_year_outlier_loo.json` · `research/ETF_BOOK_YEAR_OUTLIER_LOO.md`

## 判据与证据

| 项 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 自检 | 全腿过 | `python scripts/etf_book_year_outlier_loo.py selftest` → `selftest 14/14 PASS` | PASS |
| 主运行 | 产物落盘 + 判词 | `run` → `saved ... \| verdict THE_LINE_REACTS_TO_A_LOSS_YEAR_NOT_TO_THE_BEST_YEAR` | PASS |
| 自一致性 | 每格 full/ex-2025/LOO 三面都能由自己的年行重算；词面能由 cells 重读 | `check` → `CHECK OK cells=16 full_y4_fail=16 ex2025_pass=0`（rc0） | PASS |
| 复现门 | 重跑 16 本的年行与 r2687 已发布行逐行一致、容量一致 | `repro.ok=true`；行漂移 ≤1e-6pp、容量漂移 ≤1e-4（16/16 格） | PASS |
| 零新阈值 | 年门 `candidate_year_gate.year_checks/verdict` import；6% 线用现行 `GATE_CAGR_MIN_PCT`；70% 线用 `TOP2_SHARE_MAX` | 代码 import 三处，未复写常量 | PASS |
| 冻结先于读数 | 词面与顺序写在模块头注；三种 caliber 词、三种 money 词在运行前定义 | 头注 THE WORDS 节；`year_words` 只做计数 | PASS |
| 口径披露 | n 7→6 与 2/n 地板移动落面；份额 >100% 有解释 | `rule.n_change`；research 文档「读法边界」 | PASS |
| 证据切点 | 顶层 `evidence_cutoff` 且输入冻结在同一 cutoff | `2026-12-09`；`inputs.frontier_cutoff` 相同 | PASS |

## 自捕（本轮修掉的自身缺陷）

- **「剔年」在净值和在年行上是两件事**：初版把 2025 的行直接从净值曲线里滤掉算 CAGR，结果 16 格 ex-2025 CAGR 与全窗**一模一样**——因为后面年份的净值已经带着 2025 的涨幅，滤行不改首尾比。自检新增 L13 把这个陷阱钉死；正法=总增长除以 (1+该年收益)、窗口不变（L14 钉住）。若未抓住，卡片会印出「2025 对收益没影响」这种反事实读数。
- **`out.update(w)` 覆盖产物字段**：词面字典里带了 `cells`（计数），`update` 把它盖到 `cells`（明细列表）上，产物里明细变整数、`check` 直接 TypeError。已改名 `cells_count`，`check` 端同步。
- **自检笔误**：L1 手算 44+22 写成 60，自检当场判负（不是代码错，是算术错），改正为 66。

## 未做（诚实）

- 未重跑「真正没有 2025 的书」（重设调仓路径）；本轮只做既定年行少一行 + 净值那一年记 0 的反事实算术。
- 未测现行否决尺子 S1/A1/K1 在这 16 格上的判词（本面只测年轴；已列入下一个可测问题）。
- 未把新腿接进 S6 链 / 未接冒烟腿（本轮为产品轮，链切片另行分离点火）。
- 不改生产配置、不改注册件、不给资本主张。
