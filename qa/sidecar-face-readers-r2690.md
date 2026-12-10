# QA — ETF-book 研究族的「有没有生产消费者」普查（r2690 旁车窗）

## 一句话

337 个 `results/etf_book_*.json` 面里 **273 个（81%）除了本族自己的生产者与兄弟探针之外，没有任何脚本读它们**；只有 64 个接进了生产/CEO 面。最新四个 16 格产品面（admission_rulers / width_year_gate / year_outlier_loo / capacity_year_frontier）全部落在「无生产读者」一侧。

## 复跑

```
python scripts/etf_book_face_readers.py --selftest   # 14/14
python scripts/etf_book_face_readers.py run          # -> results/etf_book_face_readers.json
python scripts/etf_book_face_readers.py check        # CHECK OK faces=337
```

只读：普查在内存里现算（`scripts.face_consumer_census.build`），**不写**共享面
`results/face_consumer_census.json` / `research/FACE_CONSUMER_CENSUS.md`，所以能在同树另一宿主
在写共享面时跑（r1907）。

## 分类口径

对每个面，把它的 `code_refs` 拆成四桶：

| 桶 | 判据 | 含义 |
|---|---|---|
| SELF | 文件名与面同名（`etf_book_x.json` ← `etf_book_x.py`） | 生产者，面本来就存在 |
| SIBLING | 名字以 `etf_book` 开头且不是自己 | 研究链：探针 B 读探针 A 的结果做 repro 门 |
| GATE | `smoke_test.py` / `Tools/*` / `s6_chain_*` | 被闸门「跑过」，不等于被「用过」 |
| PRODUCTION | 其余 `scripts/*` | CEO 页、纸盘、注册件、决策面 = 真消费者 |

`NO_PRODUCTION_READER` = 只有 SELF/SIBLING。

## 读数（cutoff 2026-12-10，来自族内最新面 mtime）

| 面 | 判词 | 证据 |
|---|---|---|
| `etf_book_admission_rulers.json` | NO_PRODUCTION_READER | code_refs 只有自己（CODE_SINGLE） |
| `etf_book_width_year_gate.json` | NO_PRODUCTION_READER | 同上 |
| `etf_book_year_outlier_loo.json` | NO_PRODUCTION_READER | 同上 |
| `etf_book_capacity_year_frontier.json` | NO_PRODUCTION_READER | 3 refs = 自己 + 两个后继探针（r2688/r2689 拿它做输入） |
| `etf_book_idle_cash.json` | HAS_PRODUCTION_READER | `ceo_live_usage.py` / `bench_bond_defensive.py` |
| `etf_book_premium_leak.json` | HAS_PRODUCTION_READER | `ceo_live_usage.py` / `daily_report.py` |

**射程声明（本表只覆盖 `etf_book*` 前缀）**：这条线的三本母本面**不带前缀、不在本表内**，而它们恰恰是
重接线面——`etf_nobond_vt` 69 个代码文件引用（含 3 条冒烟腿）、`etf_equity_alpha` 246 个、
`etf_robust_pf` 171 个。所以上面的「无读者」只说明**探针的答案没人用**，不说明这条线没有生产书。

族内最常见的外部读者：`ceo_live_usage.py`、`daily_report.py`、`candidate_year_gate_phases.py`、
`supply_calendar_face.py`、`capital_placement*.py`。

## 这个数字说了什么

1. **研究链自循环是这个族的主形态**，不是例外：`capacity_year_frontier → year_outlier_loo →
   admission_rulers` 三面互相引用，每一面对上一面具 repro 义务，但三面都没有一个生产消费者。
   一条链读自己读得很紧，仍然可以是「有产无读」。
2. **CODE_MULTI 这个层级别单独用会把结论读反**：正因兄弟探针互相读，10 个最新面里 4 个会显示
   CODE_MULTI/CODE_SINGLE，但一眼看过去像「已接线」。本工具的 PRODUCTION 桶就是为这个歧义准备的。

## 接线落点（只提一条，留给有产权的轮）

`etf_book_admission_rulers.json` 里的 `floor_and_admission`（9 格同时拿到 20M 地板与准入、
最高 CAGR = N35_R20 12.89% @ 20,808,745）是这一族最接近「可下单」的结论，它现在是孤儿面；
把它作为一节接进 `scripts/ceo_live_usage.py` 的页面即可从 ORPHAN 变 WIRED——按 r1907，本轮不改该共享面。

## 不证明（如实）

- 静态字面扫描是**下界**：运行时拼接的路径（f-string / join 变量 / glob）看不见。
- GATE 读者只证明面被冒烟/S6 打开过，不证明有人使用它的结论。
- 「无生产读者」不是缺陷判决，是**接线缺口**的定位；研究卡本身仍是有价值的证据面。
- `evidence_cutoff` 取族内最新面的 mtime 日期（面自身无 cutoff 字段时），已在 JSON 的
  `evidence_cutoff_src` 披露。

## 自捕（当窗）

第一次 `run` 时普查器按其文档同时重写了共享面 `research/FACE_CONSUMER_CENSUS.md` 与
`results/face_consumer_census.json`——本轮处于 CONTENTION（rc3，禁改共享面），已立即
`git checkout --` 复原两文件，`git status` 复核零残留。此后所有普查只走内存 + `--out` 新文件。

**第二处自捕（本文件初版写错的名字）**：初版把母本面写成 `etf_book_nobond_vt.json`（不存在的名字，
真名 `etf_nobond_vt.json`），并误称它在本族射程内——它不以 `etf_book` 开头，压根不进本表；
初版「60 refs」也是普查口径，实测按 `scripts`+`Tools` 全量计为 **69 个代码文件 + 3 条冒烟腿**。
已改为实测值并补射程声明；脚本 `scope_note` 字段同步写入，`selftest 14/14` / `check` 复跑通过。
