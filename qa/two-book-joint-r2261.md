# QA — two_book_joint_drawdown (r2261, bm-c, contention round)

验收对象：`scripts/two_book_joint_drawdown.py` + `results/two_book_joint_drawdown.json`
+ `research/TWO-BOOK-JOINT-DRAWDOWN.md`

回答的问题：`research/WALLET_SCALE_LADDER.md` 自己写下的欠账——
「joint drawdown / correlation between the two books」——从来没量过。
钱包阶梯把两本的收益相加得出「174 万开两本 = 8.88%」，而这个 8.88% 是两段从没在同一天
发生过的收益相加。本卡验收的就是这个加法错在哪、错多少。

## 1. 自检（机制层）

```
python scripts/two_book_joint_drawdown.py --selftest
=> 11/11 PASS   rc=0
```

覆盖：同一条收益序列喂两本 → 相关 1.000000；独立序列 → |corr| 0.0037 < 0.25；
**同一本书的 50/50 组合必须还原成那一本**（combo 0.628871 == single 0.628871，容差 5e-3）——
即合成器本身不发免费午餐；同一本书的组合回撤不得优于单开；反相关两本在**日再平衡**下
最深回撤 0.000000（这条腿第一版用月再平衡写、实测 -2.42%，证明月内权重漂移本身会制造回撤，
是自检设计错不是代码错，已改为日再平衡才真正测到对冲逻辑）；判词把低/高相关映射到不同词；
相关系数读不出时判词给 `CORRELATION_UNREADABLE` 而不是猜；重置成本确实记账（50bp 档
实测 0.003375）；过短序列不给 cagr 而是诚实返回 `{bars: 3}`；输入摘要两次调用恒等。

**自捕 1（本窗）**：`abs(x or 1.0)` 在 x=0.0 时把「无回撤」读成「回撤 1.0」，腿假红。
0.0 是 falsy——凡「零是正确答案」的判据都不能用 `or` 兜底。

## 2. 面自洽（check）

```
python scripts/two_book_joint_drawdown.py --write => wrote json + md   rc=0
python scripts/two_book_joint_drawdown.py --check => OK digest matches, arithmetic re-derived  rc=0
python scripts/two_book_joint_drawdown.py         => 一行状态（判词 + cutoff + 相关 + 组合读数）
```

`--check` 是真判据不是自说自话：先比输入摘要（`data/daily/` 文件名+字节+mtime 的 SHA、
`data/cb_panel.csv.gz` 字节数+mtime），动了 = `STALE FACE_BEHIND_INPUT` 且 rc3 要求重跑；
摘要恒等才从**已发布面**重派生算术（加权平均、差异 pp、判词）并逐项比对。

## 3. 负控（四条实跑，全部在副本上做，已发布面未被写坏）

| 改什么 | 期望 | 实测 |
|---|---|---|
| 不动（对照） | rc0 | rc0 |
| 把 `verdict` 改成 `WRONG_WORD` | rc3 | rc3 `CHECK FAILED verdict printed ... recomputed ...` |
| 把 `wavg_50_50_cagr` 从 0.0821 改成 0.5 | rc3 | rc3 `CHECK FAILED ... recomputed 0.0820805` |
| 把页面上的判词删掉 | rc3 | rc3 `CHECK FAILED verdict not printed on the page` |
| 把 `cb_panel_bytes` 改成 1 | rc3 | rc3 `STALE FACE_BEHIND_INPUT cb_panel_bytes -- rerun --write` |
| 恢复原件 | rc0 | rc0 |

## 4. 判据（预声明，跑之前写死，跑完没改）

- `DIVERSIFIES_BELOW = 0.30`：日相关低于此 = 独立赌注。
- `SAME_BET_ABOVE = 0.70`：高于此 = 同一本书换两个名字。
- 钱包权重固定 50/50、70/30、30/70；月度再平衡；重置成本 10bp/边。
- 判词由数字生成（三档相关 × 组合是否跑赢加权平均），不是手写。

## 5. 结果（本面读到的）

共窗 `2020-01-06` → `2026-11-27`（1671 个收益日）。

- 日收益相关 **0.0902**（Spearman 0.072），月相关 0.136 → `SEPARATE_BET`。
- 两本同时在水下 **89.17%** 的天（1490/1671），但最深点不同日（2024-09-12 vs 2026-11-26）。
- 50/50：年化 8.44% vs 加权平均 8.21%（+0.23pp 再平衡红利），回撤 -13.19% 比更浅那本深 3.08pp。
- 70/30：年化 9.14%、夏普 1.081、回撤 **-9.34%**——回撤比单开 ETF 那本（-10.11%）**浅 0.77pp**，
  夏普高于其 0.989，代价是年化少 0.90pp。**本面唯一让最坏水位比单开 ETF 更浅的权重。**

## 6. 没做的（如实）

- 没做标的级重叠检查（ETF 书的 convertible 腿是转债 ETF，转债书是个券）。
- 没做等风险权重（两本波动 10.63% vs 13.14%，50/50 是等钱不是等风险）。
- 没重评共窗之外的 19.4 年转债史；转债全窗 7.42% 原样引用自其自己的票面。
- 没定价两本同月撞车时的资金约束。

## 7. 口径对账（为什么同一本书有两组数）

本面用**日历天**年化：ETF 书在共窗读到 10.04%；`results/etf_nobond_vt.json` 的
`production_cagr_lag1_pct` 是 9.91%（`stats2` 口径 + 面板起点早一个收益日）。
0.13pp 的差是光标位置不是钱，已写进页面的「诚实的一半」。
转债书同理：本面共窗 6.37%，其自身全窗（19.4 年）7.42%。
