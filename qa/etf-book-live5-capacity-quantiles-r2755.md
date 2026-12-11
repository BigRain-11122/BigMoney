# QA — 5 名书容量分位面（r2755）

## 这一轮交付了什么

- 新面：`scripts/etf_book_live5_capacity_quantiles.py` →
  `results/etf_book_live5_capacity_quantiles.json` + `research/ETF_BOOK_LIVE5_CAPACITY_QUANTILES.md`
- 消费面：5 名订单票面 `results/etf_book_order/ORDER-2026-12-10.md` 的容量块多一行日口径读数
  （`_live5_quantile_md`，r2755）
- 链腿：`Tools/s6_chain_bmc.py` 新增 `live5_capacity_quantiles`（check 先问、stale 才 run）

## 判词与读数（cutoff 2026-12-10）

- 判词 `PRINTED_CAPACITY_IS_A_MEDIAN_DAY_READING`
- 票面 **¥12,357,242**（年闸 `5 × 5% × 最弱槽 20 日成交额中位`）在 4166 个决策日里只有
  **22.7%** 的日子能在 5% 参与率内做到（20 天里约 4.5 天），历史排位 ~p77
- 九成日子 (p10) **¥4,372,787**；近 250 个决策日：九成 ¥5,022,925、全窗最低 ¥3,705,784；
  近 500 日：九成 ¥4,488,186、最低 ¥1,392,258
- 网格口径（自最后一根 bar 倒推每 20 根，209 天）：票面可达 19.1%

## 自证

| 项 | 证据 |
| --- | --- |
| 接入闸（逐位复现年闸） | `join.rel_gap=3.93e-08`，容差 1e-06，`picks_match=true`（5 名与 live_picks 全同） |
| selftest（新面） | `selftest ALL PASS`（6 组腿：最弱槽≠求和 / 缺 ADV=未知不是 0 / 分位定义 / 判词由份额推出 / 网格必含最后一根 bar / join 容差） |
| check（复算） | `check OK: verdict=... printed=12,357,242 nine_in_ten=4,372,787 share=0.2273` |
| selftest（订单脚本） | `selftest: PASS 315/315`（+2 腿 legBG/legBGb） |
| 中文页无新增英文散文 | 研究卡与票面正文全中文；机器字段 sentence 保留英文、正文用 `_sentence_zh` |

## 两道自捕（写下来防止下一轮再犯）

1. **缺一个 ADV 的槽不能当 0 也不能当「只剩 n 个」**：首版把 `None` 过滤掉再用
   `len(vals)` 当名数，缺一只票时容量会缩成 4 名却照样印数。改成「任一槽未知→None」，
   selftest L2 钉死。
2. **全史最低不是今天的执行下限**：全史最低 ¥147,221 落在 2005 年薄盘的日子里。正文若写
   「贴执行取全史最低」等于给读者一个荒谬的数。改为「执行下限取近窗最低（¥3,705,784）」，
   全史最低只作历史说明；票面副行同步。

## 与相邻面不可相加（写死）

- 12 名交付卡的 ¥6,944,444 / ¥12,019,230 是**另一本书**（12 名、同一把 5% ADV 尺）上的
  全决策日最低 / p90；
- 前沿 `N5_R20` 的 aum_5pct ¥4,280,374 是**另一个宇宙、另一段决策史**上的 p90 读数。
  它的量级与本面 p10（¥4.37M）几乎重合，是同宽度的旁证，不是同一个数、不得相加。

## 未完成 / 遗留

- CEO 页（`docs/live_usage/LIVE-*.md`）尚未引这一行；票面已引。下一轮接。
- 订单票面容量块与 12 名卡资本尺块（第 151-153 行）同页并存，两块各属不同的书；
  若读者仍会误读，下一步做的是「同一本书的两个数必须挨着印」，不是删掉任何一个。
