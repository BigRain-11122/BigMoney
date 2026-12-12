# QA — 交付分诊（r2804）

**面** `delivery_census_triage` · **底册** `delivery_census`（head `c032d3e973`，面在 10:39）· **判词** `ACTIONABLE_FACES_PRESENT`（95 件 / 0.6 MB）

| # | 检查 | 证据 | 状态 |
|---|---|---|---|
| 1 | 自检 32 腿全过 | `selftest` → 32/32 | PASS |
| 2 | 面可重 derive | `run` rc0，纯本地零网络 | PASS |
| 3 | `check` 从 rows 重算每个桶 | `check` rc0，13 项逐桶比对全等 | PASS |
| 4 | 桶守恒 | 各桶 files/bytes 之和 == counts.total_bytes / faces_out | PASS（L17） |
| 5 | 铁律优先于一切 | `Money02/whatever.py` 判 NEVER_SHIP 而非 SHARED_CODE | PASS（L2/L14/L16f） |
| 6 | 七态全可达 | 夹具覆盖 7 个桶，集合相等 | PASS（L16） |
| 7 | 大件标记随阈值 | >5 MB 恰 2 件（29.55 MB parquet / 23.06 MB jsonl） | PASS（L18） |
| 8 | 判词只随 actionable 翻转 | 零 actionable → `NOTHING_NEEDS_A_HUMAN` | PASS（L19/L19b） |
| 9 | 篡改可被抓 | rows 改 1 字节 → rederive 报桶不等 | PASS（L20/L21） |
| 10 | 谎报判词可被抓 | 手改 verdict → `verdict mismatch` | PASS（L22） |
| 11 | 走私 NEVER_SHIP 可被抓 | 把 Money02 件改址 → `outside Money02` | PASS（L23） |
| 12 | 未知子命令在任何写盘前拒绝 | `bogus_word` → rc2，面文件未变 | PASS |
| 13 | 日期模板前缀只救结构性词干 | `ENVELOPE-` 救回；`NAV-`（4 字）拒绝 | PASS（L16b–L16e） |
| 14 | 不写任何共享面 | 只写 `results/delivery_census_triage.json`（新文件） | PASS |
| 15 | 不删除/不移动/push 任何件 | 全轮零 `rm`/`mv`/`git add -A` | PASS |
| 16 | 底册陈旧如实披露 | `basis.census_head_sha` 比 HEAD 早 1 commit，原样入面 | PASS |

**读数**

| 桶 | 件数 | 字节 |
|---|---:|---:|
| NEVER_SHIP | 2 | 30.05 MB |
| SHARED_CODE | 3 | 1.64 MB |
| REGENERABLE_PANEL | 15 | 2.52 MB |
| LEDGER | 51 | 36.57 MB |
| REGENERABLE_DERIVED | 634 | 15.47 MB |
| CANON_CANDIDATE | 38 | 0.27 MB |
| UNCLASSIFIED | 57 | 0.34 MB |

**未做**：链腿/冒烟腿登记（共享面，本窗 `repo_write_contention` rc3 CONTENTION）；38 件 CANON 的实际交付；57 件 UNCLASSIFIED 的逐条核查（留下轮干净窗）。
