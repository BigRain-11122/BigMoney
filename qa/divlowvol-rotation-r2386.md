# QA · DIVLOWVOL 2026-12-01 换仓（r2386, bm-c）

轮类型：PRODUCT。工作树竞争面：`Tools/repo_write_contention.py` rc=0 CLEAN（单宿主），但
`Bigmoney-IterationLoop` 同窗在跑 round 2386（`logs/iteration-loop/round.lock` pid=87984，
共享面写在 16:50–16:57 可见），因此本轮只动 divlowvol 车道的自有件，不跑 S6 链、不跑全量冒烟。

## 本轮发现的三个真缺陷

### 1. 12-01 换仓日没有新一代名单，而页面把原因写成「本机没有面板」

- CEO 面记的是「欠 1 次调仓」，但真实状态可测：`scripts/divlowvol_panel_freshness.py check`
  → `OK rc=0 · panel=2026-12-01 source=2026-12-01`。面板在盘、且覆盖到 12-01，
  缺的只是那一次 `divlowvol_live_picks.py run`。
- 旧句子 `why_no_new_list` 是写死的历史描述（bm-b 车道、本机没有面板），面板回到本机后
  它仍在每一页上照印 —— r2385 家族的「原因必须从会变的输入上重新推导」。

### 2. 名单轮换会抹掉上一代的收尾读数

- `track_latest.json` 只服务「当前那一代」，`latest.json` 一翻到新名单，上一代那天的
  收益读数就没了（本轮实锚：11-27 那一代 12-01 收尾 = -0.18% vs 全市场 -0.96%、超额
  +0.78pp，当时只存在于一个未提交的 md 页里）。
- 前向车道最不能丢的恰恰是「这一代到底赚了多少」。

### 3. 一根 bar 的窗口被当成「延误免费」

- `divlowvol_rebalance_gap.py` 在窗口 [signal, cutoff] = 2026-12-01..2026-12-01（1 根 bar）上
  给两张名单各算一次 → 两边都是 0.00% → 判词 `DELAY_FLAT_PP`
  「两张名单在这段赚得一样（差 0.00pp，落在 0.05pp 的尺子噪声内）」。
  读者会读成「延后换仓没代价」，而事实是什么都还没持有。
- 同一形状也出现在 track 面：entry bar == mark bar 时印「这段赚 +0.00%（1 个交易日）」。

## 修法（都在 `check` / `selftest` 上钉死）

| 面 | 改动 | 行为腿 |
|---|---|---|
| `scripts/divlowvol_live_track.py` | ①`list_gap_note()` 从盘上事实推原因（新一代是否已发布 / 缺的是哪一份 `PICKS-<due>.json` / 还没到换仓日），②每张已测量面另存 `results/divlowvol_live/tracks/TRACK-<cutoff>.json`，③`degenerate_interval` 标记 entry==exit，页面不再把 0.00% 当持有收益、也不再排「最好/最差」 | selftest 15→**18/18**（新增：归档件在盘 / 原因指向缺件且不含「本机没有」/ 单 bar 读作「还没有持有间隔」且无排名） |
| `scripts/divlowvol_rebalance_gap.py` | `verdict_token(gap, sessions)`：窗口 <2 根 → `WINDOW_NOT_OPEN`，页面换成「窗口还没开」短页（不印对照行），`_tamper_report` 按同一判据复核 | selftest 16→**18/18**（新增：单 bar 窗口判 WINDOW_NOT_OPEN / 页面无对照行无 +0.00） |

## 本轮产品（实物）

1. **12-01 新一代名单已生成**：`results/divlowvol_live/PICKS-2026-12-01.json`
   ＋ `docs/divlowvol_live/PICKS-2026-12-01.md`（as_of 2026-12-01，20 只等权 5%，
   换入 6 / 换出 6，单边换手 30.0%，sha16 `6e5f0f6a38fc37e3`；重跑幂等同 sha）。
2. **上一代收尾读数入盘**：`results/divlowvol_live/tracks/TRACK-2026-12-01.json`
   （11-27 那一代：进场 11-30 → 标记 12-01，2 个交易日，组合 **-0.18%**，
   全市场等权 **-0.96%**（5,213 只），超额 **+0.78pp**）＋ `docs/divlowvol_live/TRACK-2026-12-01.md`。
3. **新一代前向时钟面**：`docs/divlowvol_live/AWAITING-2026-12-01.md`（20 只持仓已公布，
   第一根可成交 bar 未到；不印假收益）。
4. **缺口面重判**：`results/divlowvol_rebalance_gap.json` verdict `WINDOW_NOT_OPEN`
   （原为 `DELAY_FLAT_PP`）＋ `research/DIVLOWVOL-REBALANCE-GAP.md` 短页。

## 验证

- `python scripts/divlowvol_live_track.py selftest` → **18/18 PASS**
- `python scripts/divlowvol_live_track.py check` → `CHECK_OK … awaiting first bar after as_of 2026-12-01` rc0
- `python scripts/divlowvol_rebalance_gap.py selftest` → **18/18 PASS**
- `python scripts/divlowvol_rebalance_gap.py check` → `CHECK_OK gap +0.00pp WINDOW_NOT_OPEN` rc0
- `python scripts/divlowvol_live_picks.py selftest` → PASS 21；`run` 幂等 sha16 不变
- `python scripts/divlowvol_panel_freshness.py check` → OK rc0（panel=source=2026-12-01）

## 未做 / 已知边界（如实）

- 全量冒烟与 S6 链本轮未跑（同树 loop round 2386 在飞，按 r1907 不双跑链）。
- 换手成本仍未在这两页上扣（口头边界已写在页面口径段；成本模型在 judged 面）。
- 「低波半区等权」这一更贴近的尺子（现用全市场等权）未加：它需要跟 picks 面同一份
  冻结掩码，属下一轮接线项，不在此轮凑数。
