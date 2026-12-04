# QA — top-200 周四夜：把「价格桶」换成「一格宽度规则」，看方向还在不在（r2461）

产物：`scripts/etf_top200_grid_rule.py`（run/check/selftest）·
`results/etf_top200_grid_rule.json` · `research/PREREG-20261204-ETF-TOP200-GRID-RULE.md`（先写好再跑，
sha256 落面，含 §8 事后披露）· `research/ETF-TOP200-GRID-RULE.md` · `Tools/s6_chain_bmc.py` 一条新腿。

## 要回答的问题

r2460 用报价栅格把 top-200 周四夜的成本从估计器换成交易规则，但它的 `OPEN_IN_BUCKET` 落在一个**价格带**
（`[2.0,3.0)` 元 +2.22 pp），而桶边界是照探索读数选的（它自己预注册 §6 承认）。
这一格把桶换成**一格宽度规则**（一格 ≤ X bp），回答唯一能下单的问题：
**有没有哪一段价格带，其报价栅格窄到「一个 tick 的往返成本」仍能留下 +2.0 pp 边际？**

## 做了什么

| file | change |
|---|---|
| `research/PREREG-…-GRID-RULE.md` | 冻结 α 机制=④ 测量/标定（唯一变化维度=桶定义，从绝对价格换成 tick_bp 阈值）；§4 可测性门（≥30 名 / ≥4 档，每档 ≥5 名）+ 逐档经济门 +2.0 pp + 总判三态；§5 七个冻结 bp 格档；§6 五条偏差；§7 与父面关系（证伪面） |
| `scripts/etf_top200_grid_rule.py` | 复用 `etf_top200_tick_floor` 的 per_name/rows_of/tick_of/net_pp（单源 import）；`grid_of`（bp 格档闭开）、`grid_table`（逐档 net@1/2/3 档）、`verdict_of`（三态）、`check`（漂移分类 STALE vs 真缺陷）、`selftest` 17 腿 |
| `Tools/s6_chain_bmc.py` | `etf_top200_grid_rule`（check/run 对），实测 ~13s |
| `research/ETF-TOP200-GRID-RULE.md` | 方法、七档表、证伪父面、控制腿、一般化教训 |

## 判决

`CLOSE_LINE_NO_REACHABLE_GRID` —— 七个格档一档下**全部**在 +2.0 pp 门下：

- 最好的格档 `[3,4)` bp（价格 ≥ 2.5 元，19 名）：gross −8.70 bp、一档地板 5.60 bp → **+1.61 pp**，差 0.39 pp 不过门；两档 −0.26 pp。
- 与切法无关的结论：全书 221 名，一格均 8.76 bp（中位 7.88），一档往返 10.76 bp > gross 7.66 bp → 净 −1.61 pp。

## 它证伪了父面什么

父面 `[2.0,3.0)` 元带 = 一格 3.33–5.0 bp。拆成 `[2,3)`/`[3,4)`/`[4,6)` 三档后分别 +0.77 / +1.61 / +0.38 pp，
**全不过门**。父面 +2.22 pp 是价格分桶把不同栅格宽度混在一起的人为产物——不是可交易边际。

## 验收证据

- `selftest` **17/17 PASS**（十进制量化 / 平线退化 / 格档边界闭开 / 格档单调 / 价格↔bp 反函数 / 地板 1-2-3 档算术 / net 单位含负值 / 判决谓词三向 / 一档过两档败透明腿 / 两条驱动真 `check()` 的腿）。
- `check` rc0 `one step 8.76 bp floor 10.76 vs gross -7.66 net -1.61 verdict=CLOSE_LINE_NO_REACHABLE_GRID`。
- 链 `--only=etf_top200_grid_rule --round=2461` 待跑（见轮报告）。

## 未做（如实）

全量链未跑（本轮只跑新腿）；冲击成本仍按 1.0 bp/边常数；格档阈值是整数倍档位、非最优搜索。
