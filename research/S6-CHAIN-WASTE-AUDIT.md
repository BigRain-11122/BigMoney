# S6 链残值审计（bm-c）
数据源：`results/_s6chain_progress.bm-c.jsonl`（348 次起跑 / 9429 条腿执行 / 0 条坏行）

## 一句话
链历史累计 55.0 小时；其中 5.5 小时（10.0%）花在返回非零的腿上。按各腿中位耗时重建一次全链约 2.1 小时。

## 成本形态
- 成本集中度：最贵的 20 条腿占可复现成本的 44.9%（判据 30%）→ **CONCENTRATED**
- 每条腿中位耗时 17 秒（435 条腿）

## 烧时间且不回本（red_seconds ≥ 300 s）
| 腿 | 红/总 | 每次红耗时 | 红累计 | 尾部连红 | 最近一次 |
|---|---|---|---|---|---|
| `etf_book_atlas_family` | 13/21 | 1010 s | 3.65 h | 11 | 2026-12-01T00:26:37 rc=2 |
| `reader_text_audit` | 14/22 | 133 s | 0.52 h | 12 | 2026-12-01T01:06:59 rc=1 |
| `etf_premium` | 3/26 | 414 s | 0.35 h | 2 | 2026-11-30T23:28:30 rc=2 |
| `permission_persistence` | 5/28 | 66 s | 0.09 h | 1 | 2026-12-01T00:58:17 rc=1 |
| `etf_book_cost_tape` | 4/22 | 82 s | 0.09 h | 0 | 2026-12-01T00:40:22 rc=0 |

## 面已经停在原地（尾部连红 ≥ 3 次链运行）
| 腿 | 连红次数 | 中位耗时 | 红累计 |
|---|---|---|---|
| `reader_text_audit` | 12 | 124 s | 0.52 h |
| `etf_book_atlas_family` | 11 | 930 s | 3.65 h |
| `group_root_sweep` | 11 | 5 s | 0.05 h |
| `etf_book_phase_atlas_arms` | 11 | 0 s | 0.00 h |
| `live_usage_day_words` | 8 | 0 s | 0.00 h |
| `regime_cap_compliance_cost` | 5 | 1 s | 0.00 h |
| `bench_face_verdict_cost` | 4 | 0 s | 0.00 h |
| `swap_freshness` | 3 | 0 s | 0.01 h |

## 最贵的 20 条腿
| # | 腿 | 中位耗时 | 运行次数 | 红 | 累计占比 |
|---|---|---|---|---|---|
| 1 | `etf_book_atlas_family` | 930 s | 21 | 13 | 12.4% |
| 2 | `etf_book_min_capital` | 394 s | 21 | 0 | 17.7% |
| 3 | `etf_equity_alpha` | 243 s | 20 | 0 | 20.9% |
| 4 | `import_git_coverage` | 153 s | 5 | 1 | 23.0% |
| 5 | `etf_sign_pit_combo` | 143 s | 22 | 0 | 24.9% |
| 6 | `etf_sign_cells` | 139 s | 23 | 0 | 26.8% |
| 7 | `reader_text_audit` | 124 s | 22 | 14 | 28.4% |
| 8 | `etf_book_reader_faces` | 118 s | 17 | 0 | 30.0% |
| 9 | `etf_book_volgate` | 114 s | 20 | 0 | 31.5% |
| 10 | `etf_book_open_slicing` | 107 s | 20 | 0 | 32.9% |
| 11 | `etf_book_overnight_gap` | 101 s | 20 | 0 | 34.3% |
| 12 | `etf_book_causal_rebuild` | 101 s | 21 | 0 | 35.6% |
| 13 | `etf_book_sleeve_gate` | 99 s | 20 | 0 | 36.9% |
| 14 | `etf_book_leverage_budget` | 97 s | 5 | 0 | 38.2% |
| 15 | `etf_book_entry_gate` | 86 s | 20 | 0 | 39.4% |
| 16 | `etf_book_width_positive_control` | 85 s | 20 | 0 | 40.5% |
| 17 | `etf_sign_pit` | 85 s | 24 | 0 | 41.7% |
| 18 | `etf_book_entry_lag` | 84 s | 20 | 0 | 42.8% |
| 19 | `etf_book_width_null_production` | 82 s | 20 | 0 | 43.9% |
| 20 | `floor_memory_write` | 78 s | 15 | 0 | 44.9% |

## 判读
- 最贵 20 条腿占可复现成本 44.9%，均匀分布只该是 4.6%（超出 42.3%）：先修这些
- etf_book_atlas_family：13/21 次返回红（每次 1010 秒≈16.8 分钟），尾部已连红 11 次 —— 写手在腿预算内跑不完，下一次链运行会再付同样代价，而这张面继续停在上一位
- reader_text_audit：14/22 次返回红（每次 133 秒≈2.2 分钟），尾部已连红 12 次 —— 写手在腿预算内跑不完，下一次链运行会再付同样代价，而这张面继续停在上一位
- 红腿占全部链墙钟的 10.0%（5.5 h / 55.0 h）；这是浪费的上界 —— 一次红运行在失败前可能已经做了有用的事

本面只描述，不执行、不杀进程、不改链。需要动手的修法（改共享面）必须自有窗口。
