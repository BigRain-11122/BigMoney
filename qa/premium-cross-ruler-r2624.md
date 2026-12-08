# QA 卡 · 溢价闸的三条空白腿在你自己的页上被标价（r2624）

- 轮号：2624（bm-c）
- 日期：2026-12-08
- 面：`scripts/ceo_live_usage.py`（新增 `_etf_premium_cross_ruler`）
- 上游：`results/etf_premium/UNPRICED-2026-12-08.json`（r2623 面，本轮未改）
- 下游：`docs/live_usage/LIVE-2026-12-08.md`（+ `.json` 孪生 + `LIVE-latest` 指针）

## 一、要回答的问题

执行闸（`PREMIUM-2026-12-08.json` 的 `over_hurdle`）只能给「同日同源有价」的腿定价。
2026-12-08 它只覆盖 **5 腿里的 2 腿**（+8,252.24 元），另三腿印「没有金额」。
这句话诚实但不可交易——桌子仍然要决定买不买。

r2623 的面回答了「那三条值多少」，但它用的**是另一把尺子**（同日公布净值 × 当日官方收盘，
不是 IOPV）。所以本轮的活是**接线而不是合并**：

- 第二读数必须带着它的**证人计数**一起上页；
- 闸自己的合计**不被覆盖**，两个读数并排印；
- 缺面 / 换日 → 印理由，不印数（r98）。

## 二、口径（为什么两把尺子可以并排）

| 项 | 闸自己的尺子 | 本节的尺子 |
|---|---|---|
| 分母 | 本场公布单位净值（IOPV 板未应答，回落 sina 公布净值） | 同日 sina 公布净值 |
| 分子 | 当日官方收盘 | 当日官方收盘 |
| 覆盖 | 2/5 腿 | 5/5 腿 |
| 证人 | — | **2/2 复现**（510760 1.2700/1.2701、159655 1.9270/1.7584） |

两把尺子在**闸自己那两条有价腿上逐位相同**，这是本面敢用它给另外三条标价的前提；
一旦哪天不再相同，`ruler_witness.proven` 变 False，页面印「不成立」而不是数字。

## 三、实测读数（2026-12-08）

- 五腿合计（本尺子）：**¥7,249.77**
- 相对闸的 2 腿合计 ¥8,252.24：**−1,002.47 元**（三条空白腿是净折价，不是净溢价）
- 破线所需：三腿平均各偏 **−2.9948%**（把有价腿自身的日期不确定度按低端算要 **−2.2735%**）
- 同尺子历史 **783 个**三腿都有数的交易日：最差一天 **−1.9954%**（2024-10-11），
  那天合计仍有 **¥3,086.93**、高出 ¥500 阈值 6 倍
- 判词：**BREACH_HOLDS_UNDER_WORST_JOINT_DAY**（重定价子判词 BREACH_HOLDS）
- `days_at_or_below = {point: 0, ambiguity: 0}` —— 历史里没有任何一天碰到破线

## 四、自检（`scripts/ceo_live_usage.py --selftest`）

本轮新增 4 腿，全 PASS：

1. `the page prices the legs the gate left blank, on a proven ruler (r2624)`
2. `the second reading travels with its witness count (r2624)`
3. `the gate's own sum still prints beside the second reading (r2624)`
4. `a missing cross-ruler face prints a reason, never a number (r2624)`

全套：`selftest: ALL PASS`（rc0）。

## 五、中文页散文普查

`python -m scripts.zh_page_prose_census` → `day=2026-12-08 hits=6 inherited=6 new=0`（rc0）。
生产者的英文 basis 原句**没有**照抄上页（r2532 判例），改印中文口径句。

## 六、未验证（如实）

1. 本节只证明了「换尺子后闸不消失」，**没有**证明三条腿的净值明天也这么定；
2. 783 天是陈述不是保证——第一次更深的联合贴水不被算术排除；
3. 闸自己的面（`PREMIUM-*.json`）本轮未改，仍只覆盖 2 腿；两处钱数差是设计，不是缺陷；
4. 全量冒烟未重跑（采信 20:42:42 那张 881 腿 / 852 过 / 29 红）。
