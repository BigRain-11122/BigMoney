# QA · 年限面接链腿与新鲜度契约（r2444 · bm-c）

日期 2026-12-04 05:2x｜改动件 `scripts/etf_book_cohort_age.py`、`Tools/s6_chain_bmc.py`｜面 `results/etf_book_cohort_age.json`

## 要验的三件事

1. 新面能被链**判出过期**（r1850：只会重算自己的 check 永远不会说过期）
2. 新面在读不到面板时**不冒充新鲜**（r2324 的第三态）
3. 接链**不改任何数字**（同一份面板，六个臂逐位相同）

## 证据

| 检查 | 命令 | 读数 |
|---|---|---|
| 自检 | `python scripts/etf_book_cohort_age.py selftest` | **9/9 PASS**（原 6 腿 + 探针三腿：多数 bar 而非单文件多一天、稀疏尾不算 session、unmeasurable≠fresh） |
| 现面 check | `python scripts/etf_book_cohort_age.py check` | rc0 `CHECK OK arms=6 universe=1542 verdict=SURVIVES_HISTORY_CUT mature3_gap=-0.96pp` |
| 落后一格（行为腿） | in-process 拷盘把 `panel.last_bar` 改 2026-12-01 跑真 `check()` | rc3 `STALE: the face was priced on 2026-12-01, the panel now prices 2026-12-03` |
| 无 stamp（行为腿） | 同法清空 `panel.last_bar` | rc0 `PANEL TAIL UNMEASURABLE: face= probe=2026-12-03 -- freshness not asserted` |
| 数值不变 | `python scripts/etf_book_cohort_age.py run`（全量六臂） | all_vt08 11.48%/1.131/−10.21%、mature3_gap_pp −0.96、选坑 65.5%/34.1%/0.5% —— 与 r2443 面逐位相同 |
| 链腿在位 | `Tools/s6_chain_bmc.py` LEGS 实测 | 455 → **456** 腿，`etf_book_cohort_age` 在索引 226（在页腿 228 之前、capital_union 220 之后） |
| 合约词审计 | `python scripts/chain_contract_word_audit.py check` → `run` | 先 rc1 `STALE … n_legs re-derives to 456, face says 455` → 重发后 `n_legs=456 / n_writer_legs=197 / n_permanent_red=0` |

## 为什么 check 是「问面板目录」而不是「重算自己」

`check` 原本只把面里的 arms 拿出来做单调性与算术复核。这在 r1850 的判例下是**结构性假绿**：面板推进一格、面不动，它照样 CHECK OK，而 `run_leg` 的 `_repairable` 只认 `STALE` / `face missing`，于是这根腿要么永远绿（面悄悄落后二十个 session），要么被人为改成永久红。

现法：面自印 `panel.last_bar`，`check` 从 `data/daily/` 取固定 24 只大票的尾部日期，按「过半名字都印了」取 session（对齐 `etf_composite_pf.drop_hollow_tail` 的形状），只比**日期**、不比重算的数字——所以它便宜（~0.1s，不装 1,725 个 CSV）且不会与自己的算术互相包庇。

## 诚实边界

- 探针是 24 只大票的**代理**，不是 1,725 只的全截面：若某天只有小票印了而大票全停（历史上未出现过），探针会晚一天判过期 —— 方向保守（只会少报落后，不会把新鲜误判成落后而白烧一次全量重算）。
- 本轮的链在飞片（round 2442，pid 79320）在改动前就已注册 455 腿表，新腿要到下一片才会真正被调度；本轮没有跑第二条链（r1907 同树多宿主律）。
