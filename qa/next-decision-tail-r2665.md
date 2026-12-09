# r2665 · 下一决策 bar 在日历尾部日不再炸掉整张下单票

日期：2026-12-09 · 机器：bm-c · 轮号：2665

## 1. 缺陷出生站

`scripts/etf_book_next_decision.py`

| 站 | 缺陷 | 后果 |
|---|---|---|
| `sentence()` L354 | 只用 `%d` 格式化 `grid["bars_away"]`，进入该分支的条件是 `next_bar is None and why` 两个都要真 | `next_bar is None` 但 `why` 为空时直接 `TypeError: %d format: a real number is required, not NoneType`，`etf_book_order.py run` rc=1，**整张下单票拿不到** |
| `assess()` crosscheck 块 | `agrees = origin["bar"] == nxt["bar"]`，两条规则都返回 `None` 时 `None == None` → `True` | 把「两条规则都排不出」印成「同相位一致」（r2475 族：一条永远说不对的绿） |

## 2. 触发条件（为什么是今天）

- 12-09 是网格决策日，`sheet.last_decision_bar` 推进到 `2026-12-09`，phase=0。
- `next_grid()` 从 as_of 的下一根起扫 `j % 20 == 0`；官方日历 `data/exchange_calendar.csv` 止于 **2026-12-31**，从 12-09 起只剩 16 个交易日 < 20 → 扫不到，返回 `bar=None, bars_away=None`。
- 昨天 as_of=12-08 时日历还剩 17 根，同样不足 —— 但昨天 `last_decision_bar` 是 11-11（phase 落在别的相位），不同相位下才凑得出下一根。边界只在「as_of 进入日历最后不足一个网格周期 + phase 恰在尾部无解」时出现。

## 3. 修法（三处，最小改动）

1. `next_grid()`：扫到日历末尾未命中时返回 `exhausted=True` + `as_of_index` / `scanned` / `calendar_last`；命中分支显式 `exhausted=False`。
2. `assess()`：`nxt["bar"] is None` 时把原因写进 `grid["why"]`（「官方日历止于 X：从 Y 起只剩 N 个交易日，排不到下一个相位日（每 20 根一次）——日历推进越过下一个相位日后再问」）；crosscheck 在两条规则都为 None 时 `agrees=None`，note 写明「两条规则都排不出下一根，这不是一致」。
3. `sentence()`：只要 `next_bar is None` 就走「读不出来」分支，`why` 为空时用默认句，不再落到 `%d`。

## 4. 实跑证据

| 证据 | 结果 |
|---|---|
| `python -m py_compile scripts\etf_book_next_decision.py` | rc=0 |
| `python scripts\etf_book_next_decision.py --selftest` | **23/23 PASS**（原 20 腿 + L21 日历尾部耗尽读 UNKNOWN 且有原因 / L22 空答案不崩 / L23 两条排不出不印一致） |
| `python scripts\etf_book_order.py run` | **rc=0**，写出 `results/etf_book_order/TICKET-2026-12-09.json` |
| 票面读数 | as_of=2026-12-09 · beta=0.20 · k=0.431646 · nav=1.4552 · book 43% / cash 57%（512040/159209/510100/159207/159758 各 8.6%）· CAGR 11.95% vs same-beta 2.73%（+9.22pp）· size band WITHIN_BAND |

## 5. 同轮数据链推进（修复的上下文，不是判据）

- `update_daily.py`：48/48 core ETF 补上 **2026-12-09** bar（failures 0 / overlap 0），paper hook rc=0。
- `update_etf_wide.py run`：宽面覆盖 99.94%（1719），尾 bar 12-09；`sz159336` 因前收漂移被同晚报收拒绝（1 laggard，如实披露）。
- `update_etf_wide.py --quote-only`、`etf_premium`：溢价快照写出 `data/etf_premium/snap/2026-12-09.csv`（164KB）。
- 下游随之推进：`PRODUCTION-2026-12-09.json`（feed_status=current）→ `TICKET-2026-12-09` → `LIVE-BOOK-20261209.md` → `LIVE-2026-12-09.md` → `REPORT-2026-12-09.md`。
- `regime_cap_breach_timeline`：先判 `FACES_ARE_ONE_GENERATION_APART`（rc=3，因 paper export 停在 12-08），跑 `t35_export` 补出 `export-2026-12-09.json` 后恢复 `CAP_MET_ONCE_THEN_RELEVERAGED`（binding 24→25，total_excess 1,311,053→1,204,625 元）。

## 6. 冒烟 11 红处置（r2665 首跑 889 腿 / 878 过 / 11 红）

| 类 | 红项 | 处置 |
|---|---|---|
| A（数据推进） | `etf_book_year_gate` stale 12-08 / `astock_resid_veto_layer` cutoff 12-08 vs panel 12-09 / `book_mix_resid_placebo` resid moved / `etf_book_promotion_provenance` year_gate_vote bytes moved | 逐一重跑写手：year_gate 27/27 PASS、残差层 cutoff=2026-12-09 == frontier、安慰剂 CHECK_OK（p=0.847）、溯源 CHECK_OK |
| B（swap 面） | `swap section freshness` ×2 / `stale swap leg` 等 4 条 | 真因=等 `data/etf_premium/snap/2026-12-09.csv`；跑 `etf_premium` 补出快照后 `swap_freshness` 报「10 面全部在 2026-12-09 收盘」，其余 7 条 CHECK_OK |
| C（面派生） | `expectation table rows name the ruler` / `full-window number` / `cap reconciled on both faces` | 重跑 `etf_book_band_ruler`（check OK）→ `etf_book_window_label`（ROW_LABELED_BY_WINDOW）→ `daily_report` + `ceo_live_usage`；实测 cap 句 475 字符逐字同时出现在 `docs/live_usage/LIVE-latest.md` 与最新战报 |

复跑冒烟（`results/_smoke_r2665b.out.txt`，pid 35744）在跑，结果由下一轮采信。

## 7. 诚实边界

1. 本修只处理「下一根决策 bar 排不出」的**表达**与**不崩**，不改变网格定义、锚点来源、rebal=20 常量。
2. `next_grid` 语义未变：仍只回答「as_of 之后第一根同相位官方交易日」，不拿最近一根顶替。
3. 日历 `2026-12-31` 之后的相位日在 2027 年日历到位前同样读不出——这是数据边界，不是缺陷。
4. 本书 swap 节 7 面全在 12-09，但 `2026-12-09.csv` 的快照本身带 `unverified` 标记的成员（如 159758 红利50），采集面的验证档位未在本轮提升。
5. S6 全链 514 腿本轮未整链重驱，只按红项与数据推进逐条跑了约 30 腿（明细见轮报告）。
