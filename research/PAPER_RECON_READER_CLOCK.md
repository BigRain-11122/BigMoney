<!-- PAPER-RECON-CLOCK:BEGIN -->
| 交易员 | 判词 | 读者日 | 权益差 (¥) | 其中换手 (¥) | 其中价格 (¥) | 换手后新开/清仓/改量 |
|---|---|---|---|---|---|---|
| COMPOSITE-CE-01 | IN_SYNC_AGREES | 2026-11-30 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 |
| COMPOSITE-CE-02 | IN_SYNC_AGREES | 2026-11-30 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 |
| DROUGHT-CE-01 | IN_SYNC_AGREES | 2026-11-30 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 |
| ENGULF-CE-01 | IN_SYNC_AGREES | 2026-11-30 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 |
| NEEDLE-DE-01 | IN_SYNC_AGREES | 2026-11-30 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 |
| VOLATILITY-CE-01 | IN_SYNC_AGREES | 2026-11-30 | 0.00 | 0.00 | 0.00 | 0 / 0 / 0 |

整面判词 **LEDGER_CLEAN_READER_IN_SYNC** ｜ 读者 2026-11-30 → 账本 2026-11-30（落后 0 个交易日）｜ 合计权益差 ¥0.00

合计拆开：换手 ¥0.00 ＋ 价格漂移 ¥0.00 ＝ 持仓差 ¥0.00（残差 ¥0.00）；权益差里 **¥0.00 是重算价格就能闭合的**，剩下 ¥0.00 是读者写完之后才发生的交易

| 读者日 | 判词 | 落后 | 权益差 (¥) | 换手 (¥) | 价格 (¥) |
|---|---|---|---|---|---|
| 2026-11-27 | LEDGER_CLEAN_READER_BEHIND | 1 | 50,715.01 | -431,040.47 | 15,177.07 |
| 2026-11-30 | LEDGER_CLEAN_READER_IN_SYNC | 0 | 0.00 | 0.00 | 0.00 |

红块那一侧：`results/paper_equity_recheck.json` 判词 `BREACH`、9 行；红行只抄了读者的数字、没写它哪天——这正是「一根 bar 前的读者」被读成违约的原因。

剩余缺口（点名）：results/paper_export/latest.json still points at 2026-11-27 while the newest dated export is 2026-11-30 -- a contended round writes the dated file only。
<!-- PAPER-RECON-CLOCK:END -->



