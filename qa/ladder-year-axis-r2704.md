# QA — 换腿梯子的年份轴（r2704）

面：`scripts/etf_book_ladder_year_axis.py` ｜ 结果：`results/etf_book_ladder_year_axis.json` ｜ 中文页：`research/ETF_BOOK_LADDER_YEAR_AXIS.md`

## 它回答的问题

宽度那条路（r2686）只有 N35/N40 够到 2,000 万地板，而这两格在同一把冻结年门上都被拒（Y4 前两年占比约 80%，且唯一亏损年随宽度加深）。换腿梯子（r2702）从另一条路够到 22,944,115——但从来没人把**同一把年门**放到梯子的各级书上。这一面做的就是这个：每一级都用自己的容量上限进 `candidate_year_gate.year_checks / verdict`。

## 读数（证据截面 2026-12-09）

| 级 | 卡腿 | 容量（元） | 倍数 | 最差年 | 前两年占比 | 年词 |
|---|---|---|---|---|---|---|
| 0 | — | 1,792,252 | 1.00 | -1.75pp | 75.76% | CAPACITY_LIMITED |
| 1 | 159549 | 6,470,890 | 3.61 | -1.75pp | 75.76% | CAPACITY_LIMITED |
| 2 | 159697 | 8,614,448 | 4.81 | -1.75pp | 75.76% | CAPACITY_LIMITED |
| 3 | 159569 | 9,422,421 | 5.26 | -1.75pp | 75.86% | CAPACITY_LIMITED |
| 4 | 562060 | 13,961,002 | 7.79 | -1.75pp | 76.11% | CAPACITY_LIMITED |
| 5 | 159731 | 16,616,879 | 9.27 | -1.75pp | 76.11% | CAPACITY_LIMITED |
| 6 | 159758 | 22,944,115 | 12.80 | -1.75pp | 76.11% | **CONDITIONAL** |

- 判词 **THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING**。
- 唯一失败项 **Y4_top2_share**（76.11% > 70%）；它在基线书（75.76%）上就已经失败——换腿只挪了 **+0.35pp**，不是换腿造成的。
- 最差年在七级上**一动没动**（-1.75pp）。对照宽度那条路：同一只亏损年随宽度从 -11.48pp 恶化到 -16.22pp（r2686）。
- 对照宽度面：够到地板的 N35_R20 / N40_R20 年词都是 **REFUSE**；梯子这条路把它变成 **CONDITIONAL**，但没有把 Y4 治好。

## 验证链

- `selftest` **15/15 PASS**（判词映射 5 腿、join 容差 3 腿、失败项名单 1 腿、冻结年门直连 4 腿、容量列 1 腿、-20% 年必拒 1 腿）。
- `run` rc0：7 级、join=True、51.9s。
- `check` rc0：`CHECK OK rungs=7 target_rung=6 year_verdict=CONDITIONAL`——逐级从自己存的 year_rows 重算 checks 与 word，并重新与磁盘上的已发布梯子做 join。
- `Tools/s6_chain_bmc.py --selftest` **20/20 PASS**，腿 **528/528 unique**。
- 冒烟腿新增一条（`the ladder's rung books carry a recomputable year word`），实跑 rc0。

## 自捉

1. **自检腿第一版把 -20% 年造错了**：先用整条曲线缩放再整体归一化，年词没有动，腿当场判负——这正是腿该做的事（若写成 `in ("CONDITIONAL","REFUSE")` 就会静默通过一条什么也没测到的断言）。改成按年给定收益（+10/-20/+6/+6/+6）后 Y3 必然触发，判词 REFUSE 由冻结门给出。
2. **join 是这一面的前提，不是装饰**：重跑出来的书若不是已发布的那一本，年度读数量的就是另一本书。join 用尺子自己的一元容差（`DRIFT_ABS`）+ 逐级 picks 集合比对，任一级不符判 `LADDER_NOT_REPRODUCED`，不出版本读数。

## 局限（读前写定）

- **年词不是准入裁决**（r2688）：`decision_block` 的否决尺是 S1/A1/K1，Y1–Y4 在 `diagnostics_have_no_veto`。这里引它，只是因为宽度那条路也是在同一把尺子上被拒的，两条路必须同尺比较。
- 梯子的代价仍是「把腿从池子里整列清空」，不含真实换仓的换手/冲击；Y4 的 76.11% 也仍是同一段历史的性质，前向能不能降下来要等新 bar。
- 每级的容量上限是 **下界**（5% × 120 日最薄成交额），不是当日可成交额。
