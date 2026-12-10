# bm-c round 2729 轮报告

- **时间**：2026-12-11 01:1x–01:5x（本机 round_no 2729）
- **首行证据指针（CONTENTION 律）**：`results/_repo_write_contention.bm-c.json` — rc=3 CONTENTION，peer 宿主 pid 8656（12-07 起）/ pid 4568（12-08 起）在 45 分钟窗内写过 111 个共享面（`research/ARBITER-BOARD.md`、`research/ETF_BOOK_*.md`、`docs/live_book/TICKET-MENU-2026-12-10.md`、`fleet/round_reports-bm-c.md`）。按 r1907 同树多宿主律，**本轮只做新增文件面落地，未改任何共享面、未重跑 S6 链**。
- **孤儿面**：1（`Tools/orphan_face_probe.py`：py_faces=5；只读模式未收编）
- **本地未达 origin commit 数**：0（每次 push 后 fetch 自证）

## 本轮做了什么

**新面 `etf_book_survivorship_probe`（判词 `GATE_IS_SIZE_NOT_QUALITY`）**

问题：这本书的票池只包含「今天还活着」的 ETF。所有已发布读数上都挂着一句「仍存偏差=ETF 票池为现存标的」。

洞本身已经有人定过价：r1236（`research/ETF_BOOK_SURVIVORSHIP_HOLE.md`）用面板 20 bar 收益的 p1 = -18.9% 当 LGD，算出要**每年 44.8% 的持仓清盘**才能把 8.46% 吃干净，判定 `HOLE_CANNOT_EXPLAIN_THE_EDGE`。死亡名单由 r1319 的普查件 `results/etf_pool_survival.json` 维护（本轮引用时是 5 只 / 1,707 可用池 = 0.29%）。

本轮问的是**另一半**问题：那道路径上的流动性门（20 日均额 ≥2,000 万 + ≥120 根 bar）有没有顺手把「将要死的」挡在门外。做法是每个决策日把当天有报价的标的切成门内/门外，用书自己的次日开盘腿往后 20 个交易日定价。

结果：

| 桶 | 20 日前瞻 | t | 期数 |
|---|---|---|---|
| 门内 | +0.39% | 0.68 | 84 |
| 门外·额不够 | +0.52% | 0.88 | 84 |
| 门外·上市太新 | +0.32% | 0.51 | 84 |

门外 − 门内 = **+0.128pp**（t=1.19）。结论是这道门只管大小、不管死活：它既没有筛走差标的（那会给出负差），也没有在丢钱（那会给出显著正差）。

逐年翻面是关键细节：**2020 年门外 -0.224pp（13 期只有 4 期为正）**，2021 +0.255，2022 +0.058。所以「小票更差」曾经成立过，2021 后反转，合并到全窗就成了噪声——不能拿单年读成规律。

## 本轮自报：一次重复开发与修正

开工时的查重命令写成了 `Select-String -SimpleMatch -Pattern "survivor|delist|liquidat"`。`-SimpleMatch` 把整串当字面量，`|` 不是交替，于是 `scripts/etf_book_survivorship_hole.py`（r1236）与 `scripts/etf_pool_survival.py`（r1319）都没被扫到，本轮据此写了第二套分类（`tail_census` 自算 lag>30d）。

发现后当场按 E289 修正：**死亡计数改为引用普查件**（`check` 断言 `census.cited_not_recomputed`），本面只保留自己前瞻腿真正需要的「末 bar 覆盖率」这一个量；页面改写为「引用普查，不重算」并写明与 r1236 的关系。首版自算的「1 只 / 0.06%」正是第二份拷贝的产物，已被引用值（5 只 / 0.29%）取代。

保留的增量价值是具体的：r1236 问「死亡要多少才吃掉收益」，本面问「门有没有顺手挡住死亡」，两个问题不同，读数也不同。

## 验证

- `selftest PASS 11 legs`（rc0）
- `run` rc0，42 秒
- `check` rc0：判词由印出的 t=1.19 重算得出；死亡计数确认为引用（`cited_not_recomputed`）
- QA：`qa/survivorship-probe-r2729.md`（17 项全 PASS）

## 交付物

- `scripts/etf_book_survivorship_probe.py`
- `results/etf_book_survivorship_probe.json`
- `research/ETF_BOOK_SURVIVORSHIP_PROBE.md`
- `qa/survivorship-probe-r2729.md`

## 未做与原因

- **冒烟 80 项红未修**：最新摘要（`results/_smoke_r2725.out.txt`，2026-12-10 23:57，916 腿 836 过）里绝大多数是「面板已推到 2026-12-10、发布面还停在 12-09」的 RED_STALE，治法就是把同族写手逐个重 derive——那正是 peer 宿主此刻在写的同一批面。CONTENTION 期间重跑会互相覆盖，按 r1907 让路。
- **S6 链未跑**：同上，规则明文「禁重跑 S6 链」。
- **心跳 / state 已更新**（探针把这些路径排除在共享面之外）。

## 下轮指针

1. CONTENTION 解除（探针 rc0）后第一件事：按 `results/smoke_red_recheck.bm-c.json` 的 RED_STALE 清单把发布面追到 12-10。
2. 查重一律用 `-Pattern 'a|b|c'` 不带 `-SimpleMatch`；已入 CODELY 的 r2729 条目。
