# r2673 — 现金腿两面：一张推到 12-09，一张停在 12-08 的原因在输入端

日期 2026-12-10 02:3x（bm-c）。两条面都属 ETF 书「现金腿」家族，本轮同时看。

## 一、etf_book_idle_cash — 面已推到 12-09（真的动了）

`python scripts/etf_book_idle_cash.py` → 窗口 **2020-01-03..2026-12-09（1680 bars）**。

| 读数 | 值 | 门 |
|---|---|---|
| 无现金腿 CAGR | 11.46% | — |
| 带现金腿 CAGR | 12.05% | C2 增益 +0.59pp > 0 ✓ |
| 夏普 | 1.129 → 1.181 | C3 不下降 ✓ |
| 最大回撤 | -10.21% → -10.12% | C4 不加深 ✓ |
| 闲置占比（均值） | 30.33% | — |
| 现金车辆净收益 | 1.7657%/年 | C1 已发布 ✓ |
| 每百万每年 | **5,900 元** | — |

判词 **ADMIT**，六门全绿；`check` 独立复算 rc0（不是只有 run 绿）。

诚实边界：现金腿把 30% 的闲置时间放进了 GC001 型车辆，收益增益 0.59pp/年，
夏普只抬 0.05——这条腿的作用是「不让钱躺着」，不是「多赚一笔」。

## 二、etf_book_cash_caliber_band — 停在 12-08，原因不在本机

重跑后仍打 `repo bars 2020-01-03..2026-12-08 n=1679`。

追输入：这张面读的是**回购利率面板** `data/repo_daily/GC001.csv`，其尾日 =
**2026-12-08**；而 ETF 日线面板（`data/daily/sh510300.csv` 等）已有 **2026-12-09**。

本机跑该车道的采集器：
```
python scripts/update_repo.py
no-op: repo rates lane owned by bm-a, not this machine (bm-c); takeover refused: no --takeover flag
```
rc0 —— 车道归 bm-a，本机不越权拉。

**结论**：`cash_caliber_band` 的 12-08 是上游缺一根 bar，不是本机脚本错，
也不该由本机补。要它前进，需 bm-a 车道把 `data/repo_daily/*.csv` 推到 12-09。
本窗只记录事实，未改任何闸/容差。

## 三、本轮没做的

- 链腿零推进：`s6_chain_resume run` 按 r1345 安全规则拒绝（IN_FLIGHT，另一 runner
  4.2 min 前写过腿），pending 仍 454。窗口过（15 min）后下一轮续跑。
- 整张 889 腿冒烟沿用 01:56 转录（889/889 PASS），未复跑。
- `compute_audit` / `py_watermark` 本轮未跑。
