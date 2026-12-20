# 判决簿的「缺证据的行」：8 行全是假的，答案早就在盘上

> generated 2026-12-20T21:22:23+08:00 · 证据到 **2026-12-20** · 判决 **PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE**
> 面：`scripts/bench_verdict_book_evidence_reconcile.py` → `results/bench_verdict_book_reconcile.json`
> 性质：只读对账。不改判决簿、不改队列、不改银行、不落任何共享面。

## 一句话

`research/BENCH-VERDICT-BOOK.md`（盘上那本是 **2026-12-13 16:09** 建的）在「缺证据的行」里点名 8 格
说 `results/bench_<id>.json MISSING`。把这本簿拿去和它自己的输入重算一遍：**缺证据 8 → 0**，
8 个答案面全部在盘上、字节摘要都取得到。**簿子过期了，不是证据缺了。**

## 8 行「缺证据」现在指到哪

| 格 | 旧簿印的路径（不存在） | 现在的答案面（存在） | 摘要 | 判词 | 臂数 |
|---|---|---|---|---|---|
| dca_calendar_day_sensitivity | results/bench_dca_calendar_day_sensitivity.json | `results/etf_book_dca_day_offset.json` | 49ec1eeb44a9 | DAY_OF_MONTH_DOES_NOT_MOVE_THE_ANSWER | - |
| execution_line_1pct_vs_5pct | results/bench_execution_line_1pct_vs_5pct.json | `results/etf_book_split_fill.json` | 4b564ec4db1c | WORST_LEG_NEEDS_MORE_THAN_THREE_DAYS | 4 |
| factor_family_saturation | results/bench_factor_family_saturation.json | `results/etf_factor_family_scan.json` | 5bd955e6adbe | NO_GAIN | 4 |
| floor_refresh_cadence | results/bench_floor_refresh_cadence.json | `results/etf_book_floor_refresh_cadence.json` | 65bb635a963d | GAP_IS_A_FORWARD_LABEL | - |
| k_rule_vs_ticket_gap_money | results/bench_k_rule_vs_ticket_gap_money.json | `results/etf_book_k_rule_gap_series.json` | 7457602b882e | GAP_IS_CALIBER | - |
| universe_liquidity_gate_width | results/bench_universe_liquidity_gate_width.json | `results/etf_book_liquidity_gate_width.json` | f6810562c72a | GATE_WIDTH_IS_NOT_THE_SOURCE | - |
| permit_value_clock_identifiability | （同名，面在 12-20 才写出） | `results/bench_permit_value_clock_identifiability.json` | 81faecf02493 | （格仍 blocked，判词列空） | - |
| premium_universe_restore_check | （同名，面在 12-20 才写出） | `results/bench_premium_universe_restore_check.json` | aff3aff09a2c | （格仍 blocked，判词列空） | - |

两格 witness 面的**证据字节现在读得到**（`result_present=True`），但**队列格仍是 blocked**，
所以簿子上的判词列还是空的、处置仍是 UNKNOWN — 这一步要等无竞争窗跑 `bench_cell_settle_apply` 才落。

## 账

| 项 | 旧簿（12-13 16:09） | 重算（12-20） |
|---|---|---|
| 卡（id 数） | 54 | 54 |
| 行（按臂展开） | 118 | 124 |
| 缺证据 | **8** | **0** |
| 处置 OTHER | 29 | 35 |
| 处置 EXHAUSTED / CANDIDATE / DATA_GAP / REVALIDATED / UNKNOWN | 77 / 7 / 1 / 1 / 3 | 77 / 7 / 1 / 1 / 3 |
| source_digest | 1b586e223256 | 386414115926 |

另有 4 张卡的数字面字节在 12-13 之后被动过（摘要变、判词不变、处置不变）：
astock_lowvol（d934de40→e8904202）、cb_dual_low_reuse（c881dd03→9f182b1f）、
idx_fut_basis_reuse（1912581e→e49f3063）、revalidate（7b818b91→0a1121a9）。
簿子过期还有这一层原因——不只是 8 个路径。

## 为什么簿子没自己更新

- `bench_verdict_book` 是链上一条腿：check=`--verify`（此刻实测 **rc3 STALE**），refresh=`python scripts/bench_verdict_book.py`。
- 这条腿在 581 腿链的 **i≈496**；链从 r2859 续到 **167/581** 停着（等无竞争窗），所以还没轮到它。
- 它上一次跑是 **12-13 16:09**（r2842 的 12 腿定向批），在那之后：
  - 6 格由专用脚本（etf_book_* / etf_*）答完，`work_bank_supply_truth` 现在会读银行 `answer.result`（r2873 起）；
  - 2 格由 r2874 写出见证面；
  - 4 张旧卡的证据字节又动过。

## 干净窗要做的（一行）

```
python scripts/bench_verdict_book.py
```
（或等链跑到 `bench_verdict_book` 腿，它自己 `--verify` 拿到 STALE 就会 refresh）。
刷完以后这本对账面应当重算为 `BOOK_CURRENT`。

## 本面不说什么

- 不改已发布判决簿/页一字：那两面是共享面，本轮 repo_write_contention rc3，只做新增文件。
- 不结算任何格：permit / premium 两格的判词仍空，等 `bench_cell_settle_apply`。
- 不重判任何判词：每条 verdict / digest / arm 都从 `bench_verdict_book.build` 原样取，未复抄。
- 「8 个答案面存在」查的是 `os.path.exists` + 重算出的摘要，不是对答案内容正确性的再审查。
