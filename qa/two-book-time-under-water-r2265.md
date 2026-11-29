# QA 卡 · two_book_time_under_water（r2265 面）

- **面**：`scripts/two_book_time_under_water.py` → `results/two_book_time_under_water.json` + `research/TWO-BOOK-TIME-UNDER-WATER.md`
- **轮**：2026-11-29 11:3x（bm-c，CONTENTION rc=3：peer 会话 pid=52748 持有共享面 → 只落新增文件面）
- **问题**：这本两本书钱包（ETF 无债书 + 转债双低，父面 `two_book_width_sweep`/`two_book_drift_band`）在水下待多久？今天 -8.77% 这个坑历史上要等多久？

## 判词与证据

| 判词 | 内容 | 数字来源 |
|---|---|---|
| `THE_TYPICAL_DIP_IS_BACK_WITHIN_A_MONTH` | 70/30 钱包 61 次下水，走完的 60 次中位 6 个交易日、最慢 207 | `rows.wallet_0.7.median_bars_resolved` / `max_bars_resolved` |
| `DEEPER_DIPS_DO_DRAIN_LONGER` | 深一半中位 18.5 vs 浅一半 1.0（门槛 1.5x，声明于文件头） | `median_bars_deep_half` / `median_bars_shallow_half` |
| `TODAY_IS_DEEPER_THAN_NINETY_PERCENT_OF_PAST_DAYS` | 11-27 离高点 -8.77%，比 1671 个交易日中 99.9% 更深 | `today_drawdown` / `today_depth_pct` |

关键读数：深度 ≥5% 的坑 8 次（走完 7 次，中位 **114 个交易日≈5.4 个月**，最长 207）；一年内回本占比 77.0%/90.2%/93.4%/98.4%（21/63/126/252）；转债单开最长一坑 918 个交易日。

## 验证

- `--selftest` **24/24 PASS**（手造曲线已知坑长/深度、单调上行零坑、未回本计入删失、两坑不重叠、阶梯按坑不按天、判词由自身数字重推、负控）
- `--check` **rc0**（输入摘要 + 页面逐字重渲染 + 父面钱包 gap=0.000e+00 + 三判词重算 + 计数守恒 + 阶梯单调）
- 负控 `qa/two_book_time_under_water_negctl.py` **8/8**（全部在已发布面上做、finally 逐字节复原）：不动 rc0 / 页面改一字 rc4 / 页面改一数 rc4 / 判词手写 rc4 / 深层档塞 99 次 rc4 / 计数不自洽 rc4 / 父面摘要伪造 rc3 STALE / 页面缺失 rc3

## 本轮自捕（两条）

1. **按「天」数的深度阶梯会把结论读反**：首版拿「当天至少这么深」的交易日做样本，重叠窗 + 站在坑中间的等待天然短，导致 -7% 档（15 天）中位 16 个交易日 < -3% 档（600 天）的 73 —— 与判词二相反。改为**按坑计一个样本**（`episode_ladder`），并把这句错误写进页面作为读者提示。
2. **`today_depth_rank` 方向写反**：原式取「至少这么深的日占比」（0.0012），却当百分位用，于是最深的一天被判成 `TODAY_IS_NEAR_A_HIGH`。改为百分位（1−占比），并同时打印 `bars_at_least_as_deep` 供读者核对。

另记：`0.0 or 9e9` 把「gap 恰为 0」读成失败（r2264 同族），自检腿当场抓出并改为 `is not None` 判空。

## 边界（不宣称）

- 「下水」按收盘净值计，盘中更深的水未计；成本口径沿用父面（10bp/边，日重置）。
- 今天这一档只有 1 个历史样本且仍未走完 → 「从今天算起还要等多久」本窗口**给不出证据**，页面明确印这句，不拿别的一天当对照。
- ETF 票池生存者偏差由父面携带，本面不新增也不消除。
