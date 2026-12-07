# 面代际普查 · Panel-generation census

> 一个问题：**还有多少张产品面停在旧面板上，是哪几张？**
> 这是普查不是门 —— 停在旧代的面可能正在诚实描述旧代的决定（月度书、冻结裁定）。
> 判它「对不对」是那张面自己的 check（r1852）。

## 活面板

| 字段 | 值 |
| --- | --- |
| 代际 | `c706a3f31a238b60` |
| digest | `c706a3f31a238b60` |
| 尾 bar | 2026-12-07 |
| 来源 | canonical_reader |

## 判词

**GENERATIONS_DIVERGE** — 29 张带戳面 / 3 个代际 / 10 张落后。

## 代际分布

| 代际 | 面数 | evidence_cutoff | 活代 |
| --- | --- | --- | --- |
| `c706a3f31a238b60` | 19 | 2026-12-07 | **是** |
| `88a32646bfc409ac` | 9 | 2026-12-04 |  |
| `c109748a1bda3748` | 1 | 2026-12-07 |  |

## 落后清单（前 10 / 共 10）

| 面 | 代际 | 定价日 | 落盘 |
| --- | --- | --- | --- |
| `results/ths_panel_landing.json` | `c109748a1bda3748` | 2026-12-07 | 2026-12-07T21:09:34+08:00 |
| `results/etf_book_phase_atlas_cost40.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T09:03:54+08:00 |
| `results/etf_book_phase_atlas_cost20.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T08:58:36+08:00 |
| `results/etf_book_phase_atlas_cost05.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T08:53:53+08:00 |
| `results/etf_book_phase_atlas_cost0.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T08:49:15+08:00 |
| `results/etf_book_phase_atlas_buffer_k40.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T05:33:22+08:00 |
| `results/etf_book_phase_atlas_buffer_k20.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T05:28:47+08:00 |
| `results/etf_book_phase_atlas_buffer_k10.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T05:24:13+08:00 |
| `results/etf_book_phase_atlas_buffer_k05_cost20.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-06T09:08:19+08:00 |
| `results/etf_book_phase_atlas_buffer_k05.json` | `88a32646bfc409ac` | 2026-12-04 | 2026-12-04T18:51:51+08:00 |

## 怎么读这张面

* 落后 ≠ 坏面。先看那张面自己的 `--check`：它若说 STALE，写手就在链上，重跑它；
  它若说 CHECK OK，那它描述的世界就是那个代际，**别为了变绿去改它的口径**。
* 一张面**没有** `panel.digest` 时本普查不猜它的代际（UNSTAMPED 计数在 json 里）。
* 活代际只认 `etf_book_forward.panel_stamp` 这一个读者（r1249），本工具不实现第二份摘要。

