# QA 记录 —— 名字级归因 + 留一名字（r2639）

**面**：`scripts/etf_book_name_leave_one_out.py` → `results/etf_book_name_leave_one_out.json`
**点**：2026-12-09 05:2x（bm-c）· cutoff 2026-12-08

## 完成判据

| 项 | 证据 | 结果 |
|---|---|---|
| 自检 | `python scripts/etf_book_name_leave_one_out.py selftest` | **15/15 PASS** rc0 |
| 真跑 | `python scripts/etf_book_name_leave_one_out.py` | rc0，面落盘 |
| 复检 | `... check` | **rc0 CHECK OK**（closure 3.11e-15 · verdict BROAD_BASED · 121 名） |
| 引擎恒等 | 归因曲线 vs `open_to_open_equity` | **max\|dev\| = 0.00e+00** |
| 算术闭合 | names 1.255845 + costs -0.130286 = total 1.125559 | 残差 **3.11e-15** |
| 成本口径 | 逐名成本行合计 vs 实际扣费 | 一致（自检 L3 + check 成本腿） |
| 判词可复算 | verdict 由其自身阈值与打印数字重推 | check 腿 |
| 陈旧可喊 | tail_probe 读 `data/daily/sh518800.csv` 尾 bar 比 cutoff | STALE 臂在位（今日相等，未触发） |

## 负控（全部实弹，非声明）

- 自检 L6：合成世界里拿掉最强名字 **不能**让书更好（0.0433 vs 0.0880）——防止留一方向写反。
- 自检 L13：手改 verdict 为 ONE_NAME_CARRIES → check rc1 拒。
- 自检 L14：手改 closure.names_cny → check rc1 拒。
- 自检 L15：手改 cost_paid_total → check rc1 拒。
- 自检期间对真实面做备份/恢复（try/finally），面未被污染。

## 未验证（如实）

1. 主题轴未单列（只从名单可读）；2. 幸存者偏差与书同罪；3. entry_lag=0 口径；
4. 归因为单路径算术；5. 留一名字重排分数=诚实反事实，但不是「现实中那只 ETF 清盘」的完整模拟（清盘会有清算价差）。
