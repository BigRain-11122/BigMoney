# S6 链成本画像：505 条腿里是谁吃掉了这两小时

> 面：`scripts/s6_chain_cost_profile.py` · 结果：`results/s6_chain_cost_profile.json`
> 数据源：`results/_s6chain_progress.bm-c.jsonl`（链自己逐腿写的 `elapsed_sec`，读了 16,919 行、269 轮、坏行 0）
> 证据截止：2026-12-07T10:1x（链 2562 仍在飞，304/505）
> 判词：**CHAIN_TAIL_IS_THE_BOTTLENECK**

## 一句话

链从来不是「跑得慢」，是**结构上装不进一轮**：一份完整 505 腿的链实测成本 **≈115 分钟（6,881 秒）**，是 10 分钟轮周期的 **11 倍**；而其中单条 `etf_book_atlas_family` 一腿中位 **921 秒（15.4 分钟）**，等于整条链的 13%。所以轮报告里那句「chain still in flight at 304/505」不是意外，是这个设计的必然输出。

## 读数

| 项 | 实测 |
|---|---|
| 链腿表 | 506 腿（`Tools/s6_chain_bmc.py` 的 LEGS） |
| 台账里有耗时的腿 | 507（含 2 条已从表里改名/删除的旧腿） |
| 记录在案的全链轮 | 47 轮（`--only` 单腿轮不计） |
| 累计已记账腿耗时 | **86.9 小时**（11-20 起 17 天，≈5.1 小时/天） |
| 本轮 2562 | 09:12:19 起跑，304/505，已花 3,593 秒 |
| 剩余 201 腿按各自中位估 | 3,288 秒 |
| **整链预计** | **6,881 秒 ≈ 114.7 分钟 ≈ 11.5 轮** |

### 单腿成本前六（累计 / 中位 / p90）

| 腿 | 脚本 | 累计 | 中位 | p90 | 占整链中位 |
|---|---|---|---|---|---|
| `etf_book_atlas_family` | `scripts/etf_book_atlas_arms_rebuild.py` | 20,337s | **921s** | 1,098s | **13.4%** |
| `etf_book_pre2020_write` | `scripts/etf_book_pre2020.py` | 12,692s | 1.1s | **1,155s** | 双峰：平时空转，重算一次 19 分钟 |
| `etf_book_min_capital` | `scripts/etf_book_min_capital.py` | 11,971s | 390s | 421s | 5.7% |
| `etf_equity_alpha` | `scripts/etf_equity_alpha.py` | 6,216s | 243s | 290s | 3.5% |
| `etf_sign_pit_combo` | `scripts/etf_sign_pit_combo.py` | 5,601s | 137s | 169s | 2.0% |
| `etf_sign_cells` | `scripts/etf_sign_cells.py` | 5,474s | 135s | 160s | 2.0% |

三条最贵的腿（atlas_family 921 + pre2020_write p90 1,155 + min_capital 390）合计 **2,466 秒 = 36 分钟**，等于整链的 **36%**。前 10 腿合计占全部链时间 **26%**（按累计口径）。

### 附带查出的两个卫生问题

- **台账里有、腿表里没有**（改名或退役留下的孤儿名）：`etf_book_commodity_floor_width`、`promotion_provenance`。
- **腿表里有、台账里从没跑过**：`etf_book_admission_gap`（一条从未被计时过的腿——它要么一直被 skip，要么永远失败在计时之前，值得下轮看一眼 rc）。

## 可执行结论

1. **不要再把「链跑完」当成一轮的验收条件。** 11.5 轮的成本决定了它只可能跨轮完成；round 报告应报「已跑到第几腿 + 预计还要几分钟」而不是「仍在飞」。
2. **把 3 条长腿移出 round 轨道**（atlas_family / pre2020_write / min_capital），改成「面板推进才重算」或入池后台跑。这一步把整链从 115 分钟压到约 **75 分钟**；再把 equity_alpha 与 sign_pit_combo 一起移出，可压到 **60 分钟以内**。
3. `etf_book_pre2020_write` 的 1.1s 中位 / 1,155s p90 说明它绝大多数轮是空转门，代价集中在「面板推进那一次」——这正是适合放后台的信号，而不是每轮都排在链里赌。

## 未做（如实）

- 预计值用的是**各腿自己的中位**，不是真跑一遍；腿之间有依赖（前腿写面板 → 后腿变贵）时会有偏差，本轮未量化这个耦合。
- 没按年代切分（链腿表从 501 涨到 505/506，历史轮次腿数不同，中位数混了新旧两个表）。
- 没改任何腿表、没改链脚本——竞争窗内（另有两个交互宿主在写共享面）只落新增文件面。
- 台账 `results/_s6chain_progress.bm-c.jsonl` 由链自己写，本面只读不写。
