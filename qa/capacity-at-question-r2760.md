# QA — 容量问句面 `etf_book_capacity_at_question`（r2760）

面：`scripts/etf_book_capacity_at_question.py`
结果：`results/etf_book_capacity_at_question.json`
卡：`research/ETF_BOOK_CAPACITY_AT_QUESTION.md`
链腿：`Tools/s6_chain_bmc.py::etf_book_capacity_at_question`

## 验收清单

| 项 | 判据 | 结果 |
|---|---|---|
| 自检 | `--selftest` 13 腿全过 | **13/13 ALL PASS** |
| 自洽校验 | `check` 从面内读数重推判词/倍数/上游 cutoff | **CHECK OK** verdict=PARTICIPATION_CAP_BINDS_FIRST required_cap=1.6112% headroom=40.5x |
| 链腿 | `s6_chain_bmc.py --only=etf_book_capacity_at_question` | rc0，0.8s，CHECK OK |
| 编译 | `py_compile` 两个文件 | COMPILE OK |
| 金额来源 | 问句 NAV 取自票面 `width_capacity.live_width.capital_at_line_cny`，非写死 | 2,471,448（票面 2026-12-10） |
| 未来数据 | 面板只到 evidence_cutoff 2026-12-10，无 cutoff 后行 | 通过（`evidence_cutoff` 与上游一致） |
| 口径一致 | rule/flat/等权同一 `CR.curve` 引擎、同一窗口、同一成本模型 | 通过（等权 bars 1681 vs 臂 1682，起始 bar 差一行，已在面内如实记录） |
| 缺读数不冒充零 | NAV/平衡点缺失 → `None` 与 `UNADJUDICABLE` | L4/L5/L7/L11 四腿钉死 |
| 引擎未改 | 未触碰 `engine/exit_rules.py`、T+1/成本模型 | 通过（只 import 复用） |

## 自捕

1. 首版把问句金额写死为常数 2,470,000，而票面的线是 2,471,448 —— 差 1,448 元看着无害，但换个交易日宽度一动就差得更多。改成**从票面读**，读不到才退回常数并在面里标 `fallback=true`。
2. 首版 `run()` 默认把常数直接传给 `build()`，于是票面来源分支永远不走（`ticket.source` 首跑打印 `argument`）。改成默认 `None` 才由票面驱动——这属于 r2445 族的"默认分支吞掉真正入口"，靠读产物字段当场发现。
3. `_arm` 首版把美元列写在 `cagr is not None` 分支里，自检想证明"缺读数不出美元"却拿不到无数据样本；抽出纯函数 `_dollars()` 后 L12/L13 两腿才能不依赖面板。

## 未做（如实）

- 未跑全量 S6 链（同宿主另有会话在改共享面，按 r1907 只做新增文件面 + 单腿点名）。
- 未动页面 `docs/live_usage/*`（同上）。
- smoke 腿未登记（新面已在链上，smoke 登记留下一轮），故本轮冒烟摘要仍是 918 腿的 06:10 那一张。
