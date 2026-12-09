# r2668 — 冒烟 28 红分类与处置（bm-c）

采信件：`results/_smoke_r2668.out.txt`（2026-12-09T21:50:41，889 legs / 861 pass / 28 fail）。
上一张可采信转录 r2665b 是 80 红；本轮的 28 红是那份的收敛尾巴。

## 一、真缺陷三条（已修，各自自检转绿）

### 1. `etf_book_premium_line_class.py --selftest` IndexError（真崩溃）

- 出生站：自检 L2 直接 `pub_stretched[0]`，而 L2 的前提是"今天至少有一条腿越过 3pp"。
  2026-12-09 收盘后全票溢价都低于线（`totals.stretched_legs=0`），列表为空 → IndexError，
  自检整条崩掉，冒烟只能看到 `exit=1`。
- 修法（`scripts/etf_book_premium_line_class.py` L1/L2）：
  - L2 改用**合成腿**证明单位（`premium_pct=3.4` 必须读成 3.4pp、超线 0.4pp、超类线 1.4pp），
    不再依赖活动面当天有没有旗标；
  - 加一条活面恒等：每个被旗标的腿必须真在 3pp 之上（空集为真，安静日不假红）。
- 证据：`python scripts/etf_book_premium_line_class.py --selftest` → **selftest 31/31 PASS**。

### 2. `etf_book_forward.py --selftest` 成本扫描假红（判据空带）

- 出生站：`basket turnover: a cost sweep moves only on the fill that follows a rebalance`
  只接受两种绿：①完全没有决策日 ②第一个变动 bar 紧跟决策日。
  当决策日正好是窗口**最后一根** bar 时，成交发生在窗口外 → `moved=0` 且 `first_reb=5(=n-1)`，
  两种绿都不匹配，红在一条正确的序列上（r1642 同族的第二个面孔）。
- 修法：`(not moved and (first_reb is None or first_reb >= len(bars_pub) - 1)) or starts_at_fill`，
  并把 `last_index` 打进消息。
- 证据：`python scripts/etf_book_forward.py --selftest` → **SELFTEST OK**（rc=0）。

### 3. CEO 一页纸溢价块：判据没跟上生产者的"拒绝"分支（判据升级）

- 出生站：`results/etf_book_premium_leak.json` 定价的是 `TICKET-2026-12-08.json`，
  而页面执行单是 `TICKET-2026-12-09.json`。`render_md` 自 r1781 起在**不同票面**时
  故意不印数，只写"不是同一张"。但自检（`ceo_live_usage.py`）和冒烟腿（`smoke_test.py`
  r1820 段）仍强制要求页面印 `7,427` 与逐名溢价 → 四条红同时亮。
- 修法（两处都改两态）：
  - `scripts/ceo_live_usage.py`：`etf_premium.ticket != etf_order.file` 时走"拒绝"分支，
    断言页面必须（a）说出面自己的票面名（b）出现"不是同一张"（c）不出现那笔金额；
  - `smoke_test.py` 同段：读 `premium_leak.ticket` 与页面上的 `TICKET-*.json` 比对，
    同票才验数、异票验拒绝。
- 证据：`python scripts/ceo_live_usage.py selftest` → **selftest: ALL PASS**；
  页面重写 `docs/live_usage/LIVE-2026-12-09.md`。

## 二、面板指纹漂移（4 面重 derive，全绿）

失败形态统一为 `CHECK FAIL: the panel moved under this face -- stale: it priced panel
432dfe8c4783e23d, the live panel is 5faf51a35964bfd8`（12-09 收盘后 panel 内容变了，
面还按旧指纹定价）。四个写手重跑后各自 `--check` rc=0：

| 面 | 写手 | 结果 |
|---|---|---|
| exposure timing | `etf_book_exposure_timing.py run` | TIMING_SUBTRACTS，1681 bars，cutoff 2026-12-09 |
| exposure ladder | `etf_book_exposure_ladder.py run` | CONSTANT_LADDER_DOMINATES，3/4 phases（233.5s） |
| vol-window phases | `etf_book_vol_window_phase.py` | ADOPT_WINDOW，best 30d 4/4（67.3s） |
| vol-window edge | `etf_book_vol_window_edge.py` | EDGE_AT_FLOOR，best 20d（78.2s） |

## 三、12-08/12-09 混合收敛（按依赖序重 derive）

| 面 | 动作 | 结果 |
|---|---|---|
| `etf_book_swap_stack` | run | NOTHING_TO_NET，k_after=0.401811，floor=0.402137 |
| `etf_book_supply_gate_decision` | run | CALIBER_IRRELEVANT_TO_MONEY |
| `etf_book_permission_vs_size` | run | SIZE_IS_THE_ONLY_KNOB / ADMIT |
| `etf_book_positions` | run | PRINTED_ROWS_REBUILD_THE_BOOK，unexplained=0 |
| `etf_book_size_rulers_decision` | run | k_issued 0.431646 → **0.402137** |
| `etf_book_return_regime` | run | identity rebuilt 11.95% == published（carry 1.04pp） |
| `etf_book_day_delta` | run + check | DATA_ADVANCED 到 12-09，check rc=0 |
| `etf_book_cut_order_gap` / `cut_gate_pass` | run | 决策线两 receipt 对齐 |
| `etf_book_decision_line` | run | 前发 CONFLICT `K_NOW_DISAGREES 0.402137 vs 0.431646` → **NO_CUT_OWED**，k=permission=0.402137 |
| `etf_book_order` | run | TICKET-2026-12-09 重写，size band WITHIN_BAND |
| `etf_book_ceo_page` | run | LIVE-BOOK 重画（5 名 · book 401,811 · cash 598,189 · next 2027-01-06） |
| `ceo_live_usage` / `daily_report` | run | LIVE-2026-12-09 / REPORT-2026-12-09 重写，战报已印 k=0.402137 |

## 四、诚实边界（未完成）

1. 全量 889 腿冒烟**本轮未复跑**；28 红里已被本轮处置的条目，其"转绿"由各面自己的
   `--check` 与 selftest 证明，不等于整张转录已绿。下一轮须起一张新冒烟采信。
2. 仍未动的红（本轮只诊断）：`the book envelope says whose book it describes`（series 12-08
   vs book 12-09）、`the wallet's ladder and knob`、`the expectation table's rows name the
   ruler`、`a gate that flips on the decision phase is not a gate`（floor=0 top-2 drifted）、
   `the page answers whether the commodity sleeve needs its own gate`（缺 -0.49pp）、
   `the page's per-name floor cut reproduces the k_gap face row by row`、
   `fleet: a lane that appended nothing still says whether it reaches the last session`、
   `a bar restated after settling reaches the ticket's own ledger line`。
3. `etf_book_floor_memory` 自身判词是 `CONTROL_FAILED`（控制臂没复现出版书）——三面 floor
   数值已一致（0.402137），但这条判词是它自己的科学结论，本轮未改。
4. moneyflow 源关闭是外部事实（上轮已记），本轮未重探。
