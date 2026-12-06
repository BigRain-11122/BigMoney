# QA — 商品权重下限面（r2563 bm-c）

- **产物**：`scripts/etf_book_commodity_floor.py` / `results/etf_book_commodity_floor.json` /
  `research/ETF_BOOK_COMMODITY_FLOOR.md`
- **证据 cutoff**：2026-12-04（面板最后 bar）
- **判词**：`FLOOR_PARTIALLY_RESTORES`（回撤改善 2.06pp，容量 -33.1%）

## 验收清单

| 项 | 要求 | 实测 | 结论 |
|---|---|---|---|
| 自检 | selftest 全过 | **15/15 PASS** | ✅ |
| 面校验 | `run --check` rc0 | `ok=true, problems=[]` | ✅ |
| 引擎恒等 | floor=0 逐点等于 `run_book` | max_abs_curve_dev **0.0** | ✅ |
| 下限算术 | 每次重配后权重和 = 1 | 脚本内 assert + selftest L1/L7 | ✅ |
| 无商品期 | 不伪造、显式计入 starve_rate | N5 53.6% / N35 16.7% 如实印 | ✅ |
| 打印配比 = 实跑配比 | `check` 拒绝低于 floor×(1−starve) 的行 | 15 行全过 | ✅ |
| 顶层 evidence_cutoff | 新批结果必带 | `"evidence_cutoff": "2026-12-04"` | ✅ |
| 方向坑留档 | 负数回撤比大小 | 修 + selftest L5b 钉死 | ✅ |

## 本轮修掉的两个实现缺陷（留档）

1. **回撤方向错**：`verdict_for` 用 `min()` 挑「最浅」回撤臂，而回撤存为负数，
   实际选中最深臂，把 +2.06pp 印成 +0.17pp、判词误为 `FLOOR_IS_NOT_THE_LEVER`。
   改为 `max(...)`，并新增 selftest L5b（三臂真实数据，断言选中 0.25 臂且收益 2.06pp）。
2. **混合类名与符号键**：`mean_commodity_weight` 初版对「按类聚合的 mix 字典」再调
   `class_weight(mix, cls, c)`，按符号索引 → KeyError。改为直接读 `mix.get("commodity")`。

## 与上轮的关系

- 输入来自 r2555 的明示下一步；本面**否证**了它「回撤应回到 -15~18% 档」的猜想，
  **证实**了「容量按比例下降」这一半。
- 未改任何既有面、未改引擎、未改判线；只新增一件只读扫描面。

## 未验证

回撤真机制未找到（本轮只否证一个候选）；下限只做类内重配，未测「扩持仓补商品」；
只扫 R20/8bp/一个 cutoff。
