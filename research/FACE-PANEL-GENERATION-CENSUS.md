# 面代际普查 · Panel-generation census

> 一个问题：**还有多少张产品面停在旧面板上，是哪几张？**
> 这是普查不是门 —— 停在旧代的面可能正在诚实描述旧代的决定（月度书、冻结裁定）。
> 判它「对不对」是那张面自己的 check（r1852）。

## 活面板

| 字段 | 值 |
| --- | --- |
| 代际 | `432dfe8c4783e23d` |
| digest | `432dfe8c4783e23d` |
| 尾 bar | 2026-12-08 |
| 来源 | canonical_reader |

## 判词

**GENERATIONS_DIVERGE** — 29 张带戳面 / 5 个代际 / 27 张落后。

## 代际分布

| 代际 | 面数 | evidence_cutoff | 活代 |
| --- | --- | --- | --- |
| `432dfe8c4783e23d` | 2 | 2026-12-08 | **是** |
| `d271aab67d1e8200` | 18 | 2026-12-07 |  |
| `88a32646bfc409ac` | 4 | 2026-12-04 |  |
| `c706a3f31a238b60` | 4 | 2026-12-07 |  |
| `c109748a1bda3748` | 1 | 2026-12-07 |  |

## 落后清单（前 20 / 共 27）

| 面 | 代际 | 定价日 | 落盘 |
| --- | --- | --- | --- |
| `results/ths_panel_landing.json` | `c109748a1bda3748` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_class_label_audit.json` | `c706a3f31a238b60` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_window_label.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T02:43:42+08:00 |
| `results/etf_book_vol_window_phase.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_vol_window_edge.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_vol_target_gate.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T11:23:26+08:00 |
| `results/etf_book_tail_dependence.json` | `c706a3f31a238b60` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_sleeve_paths.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_sleeve_gate.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_seasoning.json` | `c706a3f31a238b60` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_phase_atlas_cost0.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T10:46:34+08:00 |
| `results/etf_book_phase_atlas_buffer_k40.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T10:41:26+08:00 |
| `results/etf_book_phase_atlas_buffer_k20.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T06:43:31+08:00 |
| `results/etf_book_phase_atlas_buffer_k10.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T06:38:53+08:00 |
| `results/etf_book_phase_atlas_buffer_k05.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T06:34:07+08:00 |
| `results/etf_book_phase_atlas_buffer_k02.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T10:36:25+08:00 |
| `results/etf_book_phase_atlas.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T08:35:37+08:00 |
| `results/etf_book_month_concentration.json` | `c706a3f31a238b60` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |
| `results/etf_book_forward/LEDGER.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T09:43:53+08:00 |
| `results/etf_book_exposure_ladder.json` | `d271aab67d1e8200` | 2026-12-07 | 2026-12-08T05:06:20+08:00 |

## 怎么读这张面

* 落后 ≠ 坏面。先看那张面自己的 `--check`：它若说 STALE，写手就在链上，重跑它；
  它若说 CHECK OK，那它描述的世界就是那个代际，**别为了变绿去改它的口径**。
* 一张面**没有** `panel.digest` 时本普查不猜它的代际（UNSTAMPED 计数在 json 里）。
* 活代际只认 `etf_book_forward.panel_stamp` 这一个读者（r1249），本工具不实现第二份摘要。

