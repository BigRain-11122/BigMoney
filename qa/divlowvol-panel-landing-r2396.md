# QA — r2396 · divlowvol 面板：「声称要追的 bar」不是「已经落地的 bar」

轮次：2026-12-02 r2396 · machine=bm-c · 车道：数据/研究（dept：数据）
竞争态：contention rc=0 CLEAN（单 codely 宿主）**但同树另有一条 S6 链在飞**
（pid 59588 `Tools/s6_chain_bmc.py --round 2388 --all`，18:15 起，本轮 265/446 腿）
→ 按 r1907 同树多执行体律只落自有脚本与新增文件面，未跑 S6 链、未跑全量冒烟。

## 问题

`scripts/divlowvol_panel_freshness.py` 的 `check` 判定「面板是否落后」时，源码一侧取的是
采集器**声称**要追的 bar（`data/astock_daily/_progress.json` 的 `settled exp`）。今天
21:40 那张面声称源码已到 2026-12-02，而 5,221 只票里只有 1,644 只真的带了那一行（31.5%，
`_refresh.lock` 在位、刷新在跑）。照旧逻辑 `check` 会报 STALE → 链腿付 186 秒重建 →
面板带着一根 31% 落地的 bar，且此后面板自己的 cutoff 就是 12-02，选股名单与前向实绩页的
`as_of` 全部读起来新鲜。**这正是 r2324 那个坑的下一层：上一轮是「不更新却自称新鲜」，
这一层是「半落地被当成落地」。**

## 交付物

| 件 | 路径 |
|---|---|
| 改面脚本 | `scripts/divlowvol_panel_freshness.py`（`source_bar_coverage` + `PENDING_SOURCE` 状态 + selftest 13/13） |
| 证据面（磁盘） | `results/divlowvol_panel_freshness.json`（含 `source_landing` 计数） |
| 人读页 | `research/DIVLOWVOL-PANEL-LANDING.md` |

## 方法

- 落地率 = 带目标 bar 的票文件数 ÷（带目标 bar 的 + 仍停在上一根 bar 的）。长期停牌票不进
  分母（它们本来就不该带新 bar）。
- 落地率 < 0.95 → `PENDING_SOURCE`（rc 2），句子印 `1673 of 5221`，**整句不含
  `stale` / `face missing`**（r1850：链腿只在这两个词上付重建费，所以这个状态不会被
  任何人「修」成毒面板）。
- 落地率 ≥ 0.95 → 照旧 `STALE`（rc 3）+ 重建照付；`run` 在 `PENDING_SOURCE` 时明说
  `rebuild declined`。
- 源码一条行都没有 → 不进新分支，仍旧 `STALE` 且 `share=None`（「看不见」不许读成
  「还没落地」）。

## 验证记录（本轮实跑）

| 项 | 命令 | 结果 |
|---|---|---|
| 行为自检 | `python scripts/divlowvol_panel_freshness.py selftest` | **13/13 PASS**（T1 STALE 照旧 / T7 部分落地=PENDING_SOURCE 且不带付费词 / T8 恰好 0.95 仍 STALE / T9 空源码仍 STALE 且 share=None） |
| 实弹 check | `python scripts/divlowvol_panel_freshness.py check` | **PENDING_SOURCE rc=2**，`1670 of 5221`（21:5x） |
| 实弹 run | `python scripts/divlowvol_panel_freshness.py run` | **rc=2 rebuild declined**，未付 186 秒 |
| 链腿付费词 | 目视 + T7 断言 | check 输出不含 `stale` / `face missing` → 链不会重建 |
| 读者面 | `Select-String divlowvol_panel_freshness scripts\*.py Tools\*.py` | 唯一读者 = `Tools/s6_chain_bmc.py` 的 (check, run) 对，无其它词面消费者 |

## 未完成 / 未验证（如实）

- **没重建面板**：12-02 落地率 32%，重建即毒。等采集器推过 0.95，链腿会自动付那 186 秒。
- **没跑全量冒烟**：同树 S6 链在飞（r1907 同树多执行体律，r2392/r2395 同处置）。
  本轮以点检替代：CEO 页 selftest 481/481、`etf_book_do_or_wait.py check` 13/13、
  本脚本 selftest 13/13。
- **采集速率**（18:39 起持锁、3 小时只落地 1,673 只）属 bm-b 车道（T-87），本轮只登记观测，
  不动别人的采集器。
