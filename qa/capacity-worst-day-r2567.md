# QA · etf_book_capacity_worst_day（r2567）

面：`scripts/etf_book_capacity_worst_day.py` · 结果：`results/etf_book_capacity_worst_day.json` · 卡片：`research/ETF_BOOK_CAPACITY_WORST_DAY.md`
证据截止：2026-12-04 · 面板：1,545 只（去债/货币/短融，报价翻转修 169 处）· 口径：N5/N35 × R20 × 8bp/边 × 1% 的 20 日均额 · 门 2,000 万

## 一、验证门（重跑，不靠自述）

| 门 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_capacity_worst_day.py --selftest` | **12/12 PASS** rc0 |
| 实跑 | `python scripts/etf_book_capacity_worst_day.py` | rc0，产物落盘 |
| 发布闸 | `python scripts/etf_book_capacity_worst_day.py --check` | rc0 `{"ok": true, "problems": [], "verdict": "NO_REBALANCE_CLEARS_THE_GATE"}` |
| 负控（手改 JSON） | 改 `books.N5.floors[0].capacity.miss_count=0` + `verdict.worst_day_misses=false` | rc**1** 点名 `no worst-day miss evidence recorded`；复原后 rc0 |
| 链腿 | `python Tools/s6_chain_bmc.py --only etf_book_capacity_worst_day` | rc0 **0.9s** |
| 链自检 | `python Tools/s6_chain_bmc.py --selftest` | **20/20 PASS** |
| 契约词审计 | `python scripts/chain_contract_word_audit.py run` / `check` | `STRUCTURAL_RISK_ONLY` n_legs **507** / n_writer 248 / n_candidates 20 / **n_permanent_red 0**；`check` rc0 `problems=[]` |

## 二、自捕（本轮自己抓到的错，均已修）

1. **defer 臂首版退化成「从不买入」，而判词把它写成了更便宜**。第一版跑出 `deferred 84/84、年化 0.00%`，判词按「年化更高者胜」把它写成 `DEFER_CLEARS_AND_COSTS_LESS`——因为地板臂在 20 亿那档是 **-3.47%**，0.00% 确实更高。**这是把「退出」读成「便宜」**。正法：判词集改三词（`NO_REBALANCE_CLEARS_THE_GATE` / `FLOOR_NEVER_CLEARS_THE_WORST_DAY` / `SOME_DAYS_CLEAR_THE_GATE`），defer 改**门阶梯**定价（100 万→2,000 万五档），并在 `PREREG.post_hoc_note` 里逐字自认改动范围（档位/阈值/读数**一个没动**，臂与数字全部不变）。selftest L11 钉死三词集与三条判读分支。
2. **`hit = 1.000` 会被读成「全都装得下」**，实际地板 20 亿只测到 73 次调仓、80 亿只测到 19 次（其余调仓零换手，按定义不测容量）。修法：`n_measured` 与 `miss_count` 并排印在每一行读数旁，`gate_hit_rate` 的口径写进 `PREREG`；`check` 只对「有执行」的门阶梯做 100% 重算断言。
3. **`anatomy()` 的对照日不是因果对照**：它取「离中位数最近的调仓日」，绑定名与最差日可能不同。修法：这一栏标成 **between-day**（`between_day_note`），恒等残差照印（N5 **1.1e-16**、N35 **-5.6e-17**）证明这是算术不是拟合。

## 三、恒等与回执（不是第二次回测，是同一条算术）

- **floor=0 臂 = 引擎**：N5 与 N35 两条曲线对 `W.run_book` `max_abs_dev = 0.0`。
- **defer 门=0 臂 = 引擎**：`max_abs_dev = 0.0`，且 `deferrals = []`（门为 0 时不许跳任何一次）。
- **对 r2566 的 12 格逐点复现**：六档地板 × 两本书的年化与中位容量 **dev 全部 0.0**（例：N5 floor 0 `0.1583` / `1,262,545.39`；N35 floor 0 `0.1290` / `5,732,544.56`）。上一面与这一面不是两次回测。
- **与 r2565 的口径衔接**：N5 平常日容量 `1,262,545.39` 与 r2565 公布值逐字相符（1,262,545.39），门命率 0.0% 与其「6.3% of the 20m gate」同源。

## 四、未验证（如实，不宣称完成）

① 一只书/一台引擎/一个 cutoff（2026-12-04）/ R20 / 8bp/边；未扫其他 R、名数与 2%/5% ADV 档。
② 容量为「20 日均额 × 1%、单点、无冲击成本」；真实冲击成本只会更低。
③ 「每天装下」的地板是 9 档格点搜索，`2e9`/`2e8` 是格点值不是精确门限。
④ defer 臂只测「跳过整个调仓」，未测「按容量比例部分成交」。
⑤ 票池现存 ETF 幸存者偏差，与既有各面同族。
⑥ 本轮改了 `smoke_test.py`（+2 腿），故**不宣称冒烟全绿**：轮首采信的 871 腿摘要是改代码之前那张，3 条红里 2 条（契约词审计腿、fleet 未入库脚本腿）在本轮内被支付/修复，`etf_book_day_delta` 红已按 STALE→重算治愈（快照移动 978149c5→0b11e031）；**新增的 2 腿未被任何一张完整冒烟覆盖**，摘要归下一轮采信。
