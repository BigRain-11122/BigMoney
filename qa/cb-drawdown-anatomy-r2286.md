# QA 卡 · cb_drawdown_anatomy（bm-c r2286）

- 面：`scripts/cb_drawdown_anatomy.py` → `results/cb_drawdown_anatomy.json` + `research/CB-DRAWDOWN-ANATOMY.md`
- 时间：2026-11-29T20:0x+08:00 ｜ 数据截止 2026-11-27 ｜ 本机 bm-c
- 上游：`scripts/cb_dual_low.py`（书本体）、`scripts/cb_book_return_ladder.py`（四腿分解，复用 `decompose`/`_pieces`）

## 它回答什么

1. 这本书 -22.59% 的最大回撤是什么时候、多深、多久、是否已恢复；
2. 每个回撤事件里，股腿 / 溢价腿 / 交叉 / 成本各吐出多少钱；
3. 回撤主体是「股票跌」还是「转债变便宜」（r2285 留下的可检验推论）；
4. 把判词变成动作：溢价贵到滚动 250 日分位的某档就转现金，量三档的收益/风险代价。

## 冻结口径（跑之前写死）

- 书 = close + conv_premium(%), n_hold=20, rebal=20, phase=0, 10bp/边, 价格带 80~200, 深度实值过滤 130/1.0；
- 事件门槛：深度 ≤ -2%；更浅的抖动只计数不打印；
- 判词门槛：最负一腿须占总负贡献 ≥ 60%，否则记「两条腿一起拖」；
- 闸门：合格池 conv_premium 中位数的滚动 250 观测分位，只在调仓日读，信号取调仓前一日（禁前视）；
- 控制臂：`results/cb_dual_low.json` 已发布主格（cagr 0.07420217603337487 / sharpe 0.7639846764940392）。

## 验证证据

| 项 | 结果 |
|---|---|
| `--selftest` | **38/38 PASS** |
| `--check` | **rc0**（verdict=THE_DRAWDOWNS_ARE_THE_STOCKS_UNDER_THE_BONDS, events=33, maxdd=-0.2259, arms=3） |
| replay vs engine 逐 bar | **max_dev = 0.0e+00**（无闸时与 `cb_dual_low._backtest` 完全一致） |
| 控制臂复现已发布格 | cagr 差 0.0e+00 / sharpe 差 0.0e+00（ok=true） |
| 最深事件 == max_drawdown | -22.59%（2024-12-12 起，2026-11-26 谷底，未恢复） |

## 负控（真实面副本，八连）

| # | 篡改 | 期望 | 实测 |
|---|---|---|---|
| 0 | 不动 | rc0 | rc0 `OK …` |
| 1 | `events[0].depth` -= 0.01 | CHECK FAILED，无 STALE | ✅ 且连带 `depth_weighted_parts` 镜像告警 |
| 2 | `events[0].parts.cost` += 0.5 | CHECK FAILED，无 STALE | ✅ `parts do not sum to parts_sum` |
| 3 | `max_drawdown` += 0.001 | CHECK FAILED，无 STALE | ✅ `is not the deepest printed event` |
| 4 | `verdict` 翻成溢价腿 | CHECK FAILED，无 STALE | ✅ |
| 5 | `depth_weighted_parts.premium` = 0.5 | CHECK FAILED，无 STALE | ✅ 镜像漂移（r2217 律） |
| 6 | `drawdowns.count` += 1 | CHECK FAILED，无 STALE | ✅ |
| 7 | `data.panel.bytes_bytes` += 1（真面板路径） | STALE | ✅ `STALE panel bytes/mtime moved …` |
| 8 | 面文件不存在 | STALE | ✅ `STALE face missing …` |

两种红两种词（r1850/r1934）：漂移=STALE，真缺陷=CHECK FAILED 且不带 STALE 字样。

## selftest 覆盖（38 腿摘要）

- 事件切分：V 形=1 事件、深度=trough/peak-1、恢复日=回到前高那根、水下根数、未恢复尾段、两个深坑=两事件、浅坑只计数不打印；
- 腿分解：溢价独占窗口 → 判 premium；股权独占 → 判 equity；两腿各半 → BOTH；空事件 → BOTH；深度加权使深事件压过浅事件；
- 闸门：预热期一律放行且计数、最高读数被挡、随后低读数放行、平盘并列算「≥」故被挡（明示非偶然）、严格递减永不被挡；
- replay：无闸 == 引擎（0.0e+00）、全挡 == 纯现金（恒 1.0 且确实触发过调仓）、全放 == 基线逐位相同；
- 便宜度：只读价格带内行、取池中位；
- check：新面 rc0、手改深度 rc3 且不含 STALE、判词不跟随 rc3；
- md：判词与闸门表确实落在页面里。

## 诚实边界

- 面板无成交量：印刷价空间，无一句说真成交；分位闸是假设不是观测。
- 一个价格带（80~200）、一档成本（10bp）、一个相位（0），未扫网格。
- 峰值/谷底按收盘价算，日内更深的坑不在表里。
- 闸门只在调仓日动作，月度粒度；更细的日频闸未测（会引入更多换手成本）。
- 「未恢复」= 截至 2026-11-27 仍在前高（2024-12-12）之下运行，不代表它将来不会恢复。
