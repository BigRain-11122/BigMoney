# 银行补卡：可以补，但不是补这三张（2026-11-30）

面：`results/work_bank_apply.json` · 脚本：`scripts/work_bank_apply.py` · 数字由数据渲染，`--check` 逐字比对

## 一句话

银行今天是 **21 张**（已答 19 / 数据阻塞 2），合入这张提议后 **21 张**、可取的题 **0 → 0**。合入动作现在**不能跑**：card(s) not mergeable: basis_timing_funding_impact。

## 提议的这张卡

| 卡 | 判词 | 样本 | MDE | 目标边际 | 问题 |
|---|---|---|---|---|---|
| `basis_timing_funding_impact` | POWERED | 9.4 年（sample_years） | 3.84 pp | 5.0 pp | 缺：duplicate-id-in-bank:basis_timing_funding_impact |

判据读法：一张卡的 `target_edge_pp` 低于它自己在那个样本上的 MDE，就是一张**永远开不了火**的卡——`work_bank_power_precheck` 的规矩。本面用 `bench_power.mde` 同一个公式，不另造尺子。

## 为什么不补 r2233 那三张

| 卡 | 之后被谁答掉 | 证据在盘 | 闭题的那个词（在哪找到） |
|---|---|---|---|
| `etf_loss_odds_cash_rate` | `results/etf_book_cash_odds.json` | 在 | `CASH_CLOSES_SOME_LOSING_YEARS`（face） |
| `etf_loss_odds_prehistory` | `results/etf_book_pre2020.json` | 在 | `OVERLAY_PAYS_PRE_2020`（page） |
| `etf_loss_start_onset_visible` | `results/etf_book_dip_entry_odds.json` | 在 | `UNPOWERED_TO_TELL_AT_THIS_SAMPLE`（face） |

r2233 在 01:14 写下三张卡后没有合入（当时本树有另一宿主在动共享面）；十三分钟后 r2234 就用 GC001 腿答掉了第一张，pre-2020 前史面与 r2235 又答掉另外两张。**四轮之后这三张已经不是供给，是存档**：把它们灌回队列，调度器会去跑一道已经有答案的题，然后拿第二个 NO_EDGE 回来。

## 真正还缺的那张

看板不缺口号，缺的是一句**看板自己写成待办的缺口**：`research/BENCH-VERDICT-BOOK.md` 在「离下单还差什么」里对 `basis_timing_perm/size` 这两个活结论写着「按 1.5 bp/边计；**无冲击曲线、无保证金资金成本**」。GO 是净成本之前的 GO，而 100 万本金离首档 1 手还差 15.96%（IC）/17.00%（IM）。所以第 21 张卡就是这一句：

> 把保证金资金成本（GC001 年化）与冲击成本（按 ADV 比例）计进去之后，基差择时的加权 carry 还守得住首档门槛吗？

它需要的每一样东西都在盘上：期货日线带 volume（`data/futures_daily/IC.csv` 2,393 bar，2017-01-17 → 2026-11-27）、GC001 日线在 `data/repo_daily/`、两个 GO 的已发布面在 `results/`。它改变的决定也很具体：**这张 GO 票能不能直接下单，还是订单面必须先把融资与冲击写进去**。

## 合入怎么跑

- 现在：竞争探针判 **PEER_IDLE_ALIVE**（probe clean and fresh；探针龄与 45 分钟线见 JSON）→ 本面**只出计划、不写银行**。
- 可以在任何一轮直接跑的一条命令：`python scripts/work_bank_apply.py --apply`。它会自己再读一次竞争探针与银行字节，探针非 CLEAN 或银行字节已变（`STALE_FACE_BANK_MOVED`）就拒绝并说明原因，**不需要重新推导任何数字**。
- 银行是共享面：本面在竞争窗里一个字节都不写，只写自己的 `results/` 计划面与这一页。

## 口径

- 银行 `research/WORK-BANK.json`（sha256 `d9c1f013f343…`）· 队列 `research/BENCH-QUEUE.json`（32 格）
- 供给判词不是本面算的：直接调 `work_bank_supply_truth.build()`（该面自己的算术）。
- MDE = 1.96 × 目标波动 / √样本年数（`scripts/bench_power.mde`，与本行其余闸同一块尺子）。
- 卡的样本年数取卡自己声明的 `sample_years`；没声明就先从窗文里解，解不出判 `UNMEASURED_SAMPLE`——**不替它猜一个样本量**。

