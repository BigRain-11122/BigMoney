# QA · r2683 · 期货 TSMOM 袖套混合安慰剂（新增文件面）

日期 2026-12-10 06:1x · 机器 bm-c · 轮号 2683

## 本轮动了什么

| 项 | 动作 | 产物 |
|---|---|---|
| 新脚本 | `scripts/futures_tsmom_mix_placebo.py`（新文件；复用 `futures_tsmom_probe` 的 load_panel/tsmom_weights/run_weights/stats/blend/vol_normalize/etf_book_series + `futures_overlay_fliprate.strength_hold`，零重实现） | selftest **7/7** |
| 新证据面 | `run` rc=0 · cutoff **2026-12-09** · 共同窗 2020-01-06..2026-12-09（1,679 日）· 8 臂 × 1,678 个循环平移 | `results/futures_tsmom_mix_placebo.json`（新文件，不覆盖 probe / overlay 任何旧面） |
| 说明卡 | 问题 → 方法 → 8 臂读数 → 判词 → 边界 → 自捉 bug | `research/FUTURES-TSMOM-MIX-PLACEBO.md` |

## 读数

ETF 书单独（共同窗）：CAGR 9.62% · SR 0.9921 · vol 10.15% · maxDD -11.32%。

| 臂 | 实测混合 SR | 平移中位 | p（单侧） | 判词 |
|---|---|---|---|---|
| base 1/3 raw | 1.0747 | 1.0986 | 0.9982 | MIX_GAIN_IS_ARITHMETIC |
| base 1/3 equal-vol | 1.0766 | 1.1074 | 0.9982 | 同上 |
| base 1/2 raw | 1.0601 | 1.0955 | 0.9982 | 同上 |
| base 1/2 equal-vol | 1.0132 | 1.0493 | 0.9982 | 同上 |
| hold 1/3 raw | 1.0816 | 1.1180 | 1.0000 | 同上 |
| hold 1/3 equal-vol | 1.0911 | 1.1414 | 1.0000 | 同上 |
| hold 1/2 raw | 1.0852 | 1.1418 | 1.0000 | 同上 |
| hold 1/2 equal-vol | 1.0433 | 1.1030 | 1.0000 | 同上 |

- **8/8 臂全部落在算术侧**，且实测低于平移中位数（头条臂 lift = -0.0239）。
- 三次同类实弹（残差书 r2533 / 转债书 r2658 / 期货腿本轮）全部判负 → `MIX_GAIN_IS_ARITHMETIC` 作为「二本书」方向默认先验。

## 验证

- `python scripts/futures_tsmom_mix_placebo.py --selftest` → **7/7**
  - L1 平移保持袖套自身夏普（1e-9）｜L2 平移是重排｜L3 恒等平移==实测｜L4 平移最大值不超两资产闭式最优界｜L5 确定性｜L6 自量自（袖套==书）中位贴近书本夏普｜**L7 等风险臂不得等于原始臂**（本窗抓到的 bug）
- `run` rc=0；输出只写新文件 `results/futures_tsmom_mix_placebo.json`。
- 上游面未被改写：`results/futures_tsmom_probe.json` / `results/futures_overlay_fliprate*.json` 只读。

## 本轮自捉（出生地拦截）

`arm_face()` 首版漏传 `scale_a`，`equal-vol` 四行与 `raw` 四行逐位相同——标签承诺另一种比较、实际做同一次。首跑输出即发现（两列数字一字不差），当场修 + L7 腿钉死。此类「标签与计算不对位」的缺陷若漏到呈报面，就是 r2571「一条线只拥有超过它的那一截」同族的假精度来源。

## 诚实边界

1. 成本固定 1bp/边（overlay 面已扫 1/3/5/10bp；成本只会让增益更小）。
2. 主连续拼接合约，roll gap 在序列内；未建模 margin/融资/乘数。
3. 平移只破坏对齐，不替「更低成本/更少翻面」作证。
4. 测量不是判决：不动任何面板、不入准入链、不给资本主张；袖套仍是影子面。
5. 共同窗受 ETF 书面板起点限制（袖套全史 2008 起）。
6. 本轮 CONTENTION（rc3）：只落新增文件面，未改共享面、未重跑 S6 链（链由分离切片继续驱动）。
