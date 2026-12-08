# QA — 「29 条红里，14 条下一轮就能单独复问」

- 轮次：r2625（bm-c）·2026-12-08 22:5x
- 产物：`Tools/smoke_red_hoist_plan.py`（selftest **13/13 PASS**）、`results/smoke_red_hoist_plan.bm-c.json`
- 上游证据：`results/_smoke_red_triage.bm-c.json`（本轮实跑）、`results/_inline_leg_map_r2625.json`（本轮实跑）

## 这一面回答什么

前几轮每轮开头都在读同一张 20:42 的冒烟转录（881 腿 / 852 过 / 29 红），因为逐条归因没有可复问的命令。
本轮先用既有归因器实跑一遍，再把它和既有的 inline 腿结构面 join 起来，回答一个可决策的问题：

> 如果只把这张图里「便宜」的红腿提成表腿，下一轮能单独复问的红会从几条变成几条？

## 实测（2026-12-08 20:42 那张冒烟）

| 桶 | 条数 | 含义 |
|---|---|---|
| ALREADY_ASKABLE | 5 | 本轮已单独复问过（3 HEALED_SINCE + 2 STILL_RED） |
| HOIST_NOW | **14** | 结构上 `ready`/`one_hop`，提成表腿即可单独复问 |
| SKIPPED_BY_POLICY | 7 | kind 不在复跑策略内（`OTHER`），不是结构问题而是策略口径 |
| NOT_IN_SUITE | 3 | 连 suite 的腿表里都找不到（须先命名） |
| 合计 | **29** | 与冒烟红数一致 |

复问覆盖率：**5/29（17%）→ 19/29（66%）**，判词 `HOIST_PLAN_PARTIAL`。
再加一条独立杠杆：把 `SKIPPED_BY_POLICY` 那 7 条的 kind 规则放宽，覆盖率到 **26/29（90%）**——但那是改策略不是改结构，本面不替它承诺。

## 为什么这 14 条值得先提

它们的名字全部是读者面（CEO 一页纸 / 执行单 / 票面 / 战报）。也就是说：**每轮被反复重读的红，正好是 CEO 看的那几张面上最容易过期的那几条**。

## 自检腿（13/13）

1. `ready`/`one_hop` → HOIST_NOW（2 腿）
2. `chained` → HOIST_LATER，不许承诺
3. 已复问过的红不算 hoist 候选（state 优先于 shape）
4. 策略跳过（SKIPPED_KIND）不算 hoist 承诺
5. suite 表里找不到的腿必须报 NOT_IN_SUITE，不能算便宜
6. 覆盖算术 (1,3,5)
7. **after ≤ total 断言**——计划不能承诺比红更多的条数（首版真跑就撞了：29 红算出 askable 31，靠这条腿抓出）
8. 空冒烟不是 100%
9. 9/10 读 90pct、8/10 不读、满覆盖单独判词

## 未验证（如实）

1. 只证明「结构上能提」，**未提任何一条**——14 条仍是 inline，下一轮仍要整张冒烟才能复问。
2. 两个 STILL_RED 都是诚实的 STALE（`LIVE-BOOK-20261208.json moved`、`STALE nav evidence is other session`），上游是 S6 链在飞，**不是缺陷**；本轮未修。
3. 3 条 NOT_IN_SUITE 未去 suite 里重新命名。
4. 未重跑全量冒烟（采信 20:42:42 那张）。
