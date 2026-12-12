# QA — 交付普查（r2799）

**面** `delivery_census` · **HEAD** `f4e38f0a87` · **判词** `UNSHIPPED_FACES_PRESENT`（793 件 / 86.5 MB）

| # | 检查 | 证据 | 状态 |
|---|---|---|---|
| 1 | 自检 15 腿全过 | `selftest` → 15/15 | PASS |
| 2 | 面可重 derive | `run` rc0，7.6 s，纯本地零网络 | PASS |
| 3 | `check` 从印出来的数重算判词 | `check` rc0：`verdict` 与未交付行数一致 | PASS |
| 4 | 陈旧判据用可达而非相等 | `merge-base --is-ancestor`；提交本面后 `check` 仍 rc0 | PASS |
| 5 | 换行尺子只有一把 | L1/L3/L4：CRLF 与 LF 同 digest；二进制 L2 原字节 | PASS |
| 6 | 二进制不被归一化 | L2（NUL 存在即原字节） | PASS |
| 7 | rename 不重复计数 | L7：`R  new\0old\0` 只产出一条 | PASS |
| 8 | 三种状态都识别 | L6：` M` / `??` / `D ` | PASS |
| 9 | 草稿不进交付清单 | L8/L9/L12/L12b：根级 `_*`、`results/_*`、`__pycache__` 全部判草稿 | PASS |
| 10 | 分桶不把文件当目录 | L10/L11：`docs/live_usage/X` → `docs/live_usage`，`results/X` → `results` | PASS |
| 11 | 判词规则可独立重算 | L13/L14：零未交付 → `NOTHING_UNSHIPPED`，一件 → `UNSHIPPED_FACES_PRESENT` | PASS |
| 12 | 不自吞 sigpipe / 不死锁 | 首版 332 s 空转已修（`subprocess.run(input=…)`），本轮 7.6 s | PASS |
| 13 | 不写任何共享面 | 只写 `results/delivery_census.json` | PASS |
| 14 | 读数与 CEO 面一致 | 八件今日面（日报/持仓票/车道记录）在本面里逐条列出且 `same_as_origin=false` | PASS |

**读数**

| 桶 | 未交付 | 字节 |
|---|---|---|
| results（根） | 415 | 45.2 MB |
| research | 168 | 0.81 MB |
| firm/traders | 28 | 60 KB |
| 孪生件（已在 origin） | 0 | — |
| 草稿（排除） | 12 | — |

**未做**：链腿/冒烟腿登记（共享面，本窗 rc3 CONTENTION）；`results/` 45 MB 的清理与分档案（需另窗裁决）。
