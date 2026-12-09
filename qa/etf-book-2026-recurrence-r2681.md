# QA · r2681 · ETF 书 2026 年度重演检验面（新增文件面）

日期 2026-12-10 06:0x · 机器 bm-c · 轮号 2681

## 本轮动了什么

| 项 | 动作 | 产物 |
|---|---|---|
| 新脚本 | `scripts/etf_book_2026_recurrence.py`（新文件，复用 `etf_book_year_attribution.walk/summarise`、`etf_book_year_caliber.calibers`，零重实现） | 脚本 selftest 5/5 · check PASS |
| 新证据面 | `run` rc=0 · 46.5s · cutoff **2026-12-09** · 复算曲线与引擎 **identity gap = 0.0** | `results/etf_book_2026_recurrence.json`（新文件，不覆盖旧年归因面） |
| 说明卡 | 问题（r1435）→ 答案 → 分年表 → 2026 拆解 → 年门口径对照 → 诚实边界 | `research/ETF-BOOK-2026-RECURRENCE.md` |

## 读数（evidence_cutoff 2026-12-09 · 1680 bars）

| 年 | 书 % | 等权 % | 超额 pp |
|---|---|---|---|
| 2020 | 8.16 | 4.51 | +3.65 |
| 2021 | 8.31 | 1.60 | +6.72 |
| 2022 | 3.11 | -7.22 | +10.33 |
| 2023 | 5.88 | -3.60 | +9.48 |
| 2024 | 15.02 | 8.66 | +6.36 |
| 2025 | 43.01 | 21.34 | +21.68 |
| 2026（部分年） | **1.67** | **-12.49** | **+14.16** |

- 判词 `DEFENSE_YEAR_HELD_HALF_UNMOVED`：2026 在等权跌 12.49% 的市道守住 +1.67%（历史第二大超额年）；三类 sleeve 全正（商品 +1.32 / 权益 +0.88 / 转债 +0.81 log pp）；平均仓位 0.681 vs 历史中位 0.722（不是靠降杠杆）；11 次决策；HHI 0.0413。
- 年集中度：含 2026 后 effective_years 4.12 → **4.42**，top2 份额 69.50% → **68.14%**（改善）；`years_for_half` 单窗仍 1（2025 的 43.01 vs 半和 42.58，边距 0.43pp；供给面「中位 2」是 5 相位集口径，一个窗不是相位集）。
- 口径对照（只印不改）：70% 线上，本面年表（上年末→本年末）**68.14% 线下**；年门年表（年内首→末 bar，asof 2026-12-10T03:53:44）**70.64% 线上**。同一本书、同一 cutoff、两把合法年表落在线的两侧——Y4 的越线边距 0.64pp **小于**口径敏感度 2.5pp。年门收据自带两套判词：cell 级 decision（仅 S1/A1/K1 否决）读 **ADMIT**，book 级 verdict（Y4 参与）读 **CAPACITY_LIMITED**，两面并印，本面不对账。

## 验证

| 验证项 | 结果 |
|---|---|
| `selftest` | **5/5**（`years_for_half` 已知答案 1/2/None、verdict 四分支、`calendar_years` 归一、中文判句、`ruler_faces` 两侧标志） |
| `run` | rc=0 · 46.5s · `identity_gap_vs_engine = 0.0` · turnover/side 1.0691 |
| `check` | **PASS**（身份 0 / 每年 sleeves+toll 可加回 log / caliber 重读逐字相等 / 两侧标志必带句子） |
| 等权列交叉核对 | 与 `results/etf_book_tearsheet.json` 的 `calendar_years_ew` 逐点 **max_abs_diff = 0.0** |
| 覆盖面检查 | 只写新文件 `results/etf_book_2026_recurrence.json`；`results/etf_book_year_attribution.json`（cutoff 11-06）与 `YEAR-GATE.json` 均只读未动 |

## 诚实边界

1. 2026 是**部分年**（至 cutoff bar），第一个前向检验，不是完成的检验；
2. 测量不是判决——不动闸线、不入账本、不重跑准入日历；
3. 书 open-to-open vs 等权收盘日再平衡，两列不同执行；
4. 年表口径差异是**合法差异**而非错误：两把都印出来，读者自己看边距；
5. 本面未答「2027 是否会再出 2025」——需要更多前向年；
6. 本轮 CONTENTION（3 宿主存活、32 面轮前被他宿主写过）→ 只落新增文件面，未改任何共享面、未重跑 S6 链（链由 05:26:57 起的分离切片继续驱动）。
