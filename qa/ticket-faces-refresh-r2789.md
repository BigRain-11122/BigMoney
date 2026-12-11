# QA — 六个 STILL_RED 面的重 derive（r2789，2026-12-12）

## 这件事要回答什么

00:06 的冒烟摘要是 **935 腿 / 854 过 / 81 红**。81 红里分诊器给出 `STILL_RED` **6 条**，
全部同一个病：**票面在 2026-12-11 重算过，下游面还停在 2026-12-10**。
r1850 契约说这种红由链付钱重 derive —— 本轮手工走一遍写手，验证「重 derive 之后它们真的转绿」。

## 六个面与它们的写手

| 面 | 写手命令 | 重 derive 后 `check` |
|---|---|---|
| `etf_book_ticket_band` | `run` | `ok:true` · `BOTH_LINES_HOLD_AT_SIGNED` · moved_inputs `[]` |
| `etf_book_capacity_ticket` | `run` | `ok:true` · `TRADABLE_IN_EVERY_READ_SESSION` |
| `etf_book_capacity_slot_vs_sum` | `run` | `CHECK OK` · `C1_FAILS_ON_BOTH_RULERS` |
| `etf_book_premium_choice` | `--if-stale` | `ok:true` · `UNPRICED` · moved_inputs `[]` |
| `etf_book_premium_swap` | `sheet` | `ok:true` · `UNPRICED` · moved_inputs `[]` |
| `chain_contract_word_audit` | 无参 | `ok:true` · `PERMANENT_REDS_PRESENT` · n_current 28 |

另加一条同族：`idx_fut_carry_roll_step_reversal`（STALE: panel moved 12-10→12-11）→ 无参重跑，
三窗重 derive 完成（IC/calendar → `COST_BOOKED_BY_LATER_CARRY`；IM/published → `DATA_BLOCKED`；
IM/strictest → `REAL_COST`）。

## 重 derive 后数字变了什么（不是「重跑等于没跑」）

- `capacity_ticket.shortfall_to_typical_cny`：旧面 −846,697.61 → 新面 **−846,734.65**（差 **−37.04 元**）。
  这就是票面从 12-10 走到 12-11 带来的量，量级很小但方向可查。
- `capacity_slot_vs_sum`：`sum_over_slot` **1.000023**，`capacity_sum` 5,704,149 vs `capacity_slot`
  5,704,018.49 —— 两把尺子都不通过 C1（`C1_FAILS_ON_BOTH_RULERS`）。
- 两个 premium 面重 derive 后都是 **`UNPRICED`**（5 腿、0 腿被定价、net_premium 191.1 元）：
  **「未定价」是诚实状态，不是缺字段** —— `check` 的 `re_derived_from_inputs` 列出了它能重算的
  13 项（premium_pct / premium_cny / billing 三个词 / 分母日证据 …），只有排名分与席位 tenure
  需要 ~60s 的面板构建，被显式标在 `not_re_derived`。

## 一条红不在本轮修（因为它已自愈）

冒烟说 `every index panel reaches the futures panel's last bar`：sh000016 尾 2026-12-10，其余 12-11。
实测四个文件（05:5x）**尾部全部是 2026-12-11**（`update_index_daily` 报 no-op：`all 4 codes cover
2026-12-11`）。**00:06 的快照红，在 05:5x 已经不成立** —— 这条属于 `HEALED_SINCE` 族，
修它等于修一件已经好了的事。

## 为什么这不是「重跑了链」

同树里另一个执行体正在跑 `pythonw Tools/s6_chain_bma.py 2782`（pid 22904，05:52 仍在推进
`etf_book_cohort_age`），它才是这 560 腿链的合法驱动者。本轮只单独调用**这七件面自己的写手**，
没有重跑整链、没有登记新的链腿、没有改任何判据或容差。择时上还刻意避开：本轮不提交这些面，
让链 2782 的收口按它自己的顺序写；本轮提交的是「重 derive 后 check 转绿」的证据面与卡。

## 边界（自报）

- 分诊器把 **30 条红记成 `UNKNOWN`（rerun=None）** —— 它没有重跑，所以「不知道」。这不是「绿的」，
  也不是「红的」。链 2782 跑完会各自给它们一次真判词；本轮只处理了它明确标 `STILL_RED` 的那 6 条。
- 竞争探针 **rc3 CONTENTION**（证据 `results/_repo_write_contention.bm-c.json`），实测 05:5x 窗口内
  确有第三方写共享面（ARBITER-BOARD.md 12s / etf_book_k_gap 53s / etf_book_width_return 61s 前），
  所以本轮定位是 **修红 + 新增卡**，不碰发布页、不跑 S6 链、不动任何判据。
