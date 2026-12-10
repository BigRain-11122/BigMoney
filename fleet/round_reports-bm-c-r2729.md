# bm-c round 2729 轮报告

- **时间**：2026-12-11 01:1x（本机 round_no 2729）
- **首行证据指针（CONTENTION 律）**：`results/_repo_write_contention.bm-c.json` — rc=3 CONTENTION，peer 宿主 pid 8656（12-07 起）/ pid 4568（12-08 起）在 45 分钟窗内写过 111 个共享面（`research/ARBITER-BOARD.md`、`research/ETF_BOOK_*.md`、`docs/live_book/TICKET-MENU-2026-12-10.md`、`fleet/round_reports-bm-c.md`）。按 r1907 同树多宿主律，**本轮只做新增文件面落地，未改任何共享面、未重跑 S6 链**。
- **孤儿面**：1（`Tools/orphan_face_probe.py` 报告 py_faces=5；只读模式未收编）
- **本地未达 origin commit 数**：0（push 后 fetch 自证，0 ahead 0 behind）

## 本轮做了什么

**新面 `etf_book_survivorship_probe`（判词 `GATE_IS_SIZE_NOT_QUALITY`）**

问题：这本书的票池只包含「今天还活着」的 ETF——`data/daily` 里 1,658 只标的中 1,653 只的末 bar 就是面板末 bar，唯一一只停更超 30 天的是 512390（最后报价 2026-09-04）。A 股 ETF 清盘就直接从行情里消失，所以这本书在历史上永远不可能持有一只死掉的基金。这是所有已发布读数上一直挂着的「仍存偏差」。

本轮不去修那个修不了的洞（缺退市母表），而是量**流动性门已经顺手盖住了多少**：每个决策日把有报价的标的切成门内（20 日均额 ≥2,000 万且 ≥120 根 bar）与门外，用书自己的次日开盘腿往后 20 个交易日定价。

结果：

| 桶 | 20 日前瞻 | t | 期数 |
|---|---|---|---|
| 门内 | +0.39% | 0.68 | 84 |
| 门外·额不够 | +0.52% | 0.88 | 84 |
| 门外·上市太新 | +0.32% | 0.51 | 84 |

门外 − 门内 = **+0.128pp**（t=1.19）。结论是「这道门只管大小、不管死活」：它既没有筛走差标的（那会给出负差），也没有在丢钱（那会给出显著正差）。

逐年翻面值得记一笔：**2020 年门外小票 -0.224pp（13 期只有 4 期为正是小票跑赢）**，2021 年 +0.255，2022 年 +0.058。所以「小票更差」曾经成立过，2021 后反转，合并到全窗就成了噪声——这与「门的效力随年代翻转」一致，不能拿单年读成规律。

页面对读者说清楚了三件事：洞有多大（死亡覆盖率 0.06%）、前视已被两道锁挡住（120 根 bar + 2,000 万额）、以及这一面**不能**回答什么（清盘标的的收益不在数据里）。

## 验证

- `selftest PASS 11 legs`（rc0）：前瞻腿取向 / 尾部不给假收益 / 厚薄分桶 / 薄桶不平均 / 上市晚归新桶 / 判词三态 / 无读数不给判词 / 报价翻转被修复 / STALE 三态
- `run` rc0，42 秒
- `check` rc0：判词由印出的 t=1.19 重算得出，洞被印出（不印成零）
- QA：`qa/survivorship-probe-r2729.md`（15 项全 PASS）

## 交付物

- `scripts/etf_book_survivorship_probe.py`
- `results/etf_book_survivorship_probe.json`
- `research/ETF_BOOK_SURVIVORSHIP_PROBE.md`
- `qa/survivorship-probe-r2729.md`
- commit `57dc012e84`，已推 origin/main（ls-tree 自证）

## 未做与原因

- **冒烟 80 项红未修**：最新摘要（`results/_smoke_r2725.out.txt`，2026-12-10 23:57，916 腿 836 过）里绝大多数是「面板已推到 2026-12-10、发布面还停在 12-09」的 RED_STALE，治法就是把同族写手逐个重 derive——那正是 peer 宿主此刻在写的同一批面。CONTENTION 期间重跑会互相覆盖，按 r1907 让路。
- **S6 链未跑**：同上，规则明文「禁重跑 S6 链」。
- **心跳/state 已更新**（探针把这些路径排除在共享面之外）。

## 下轮指针

1. CONTENTION 解除（探针 rc0）后第一件事：按 `results/smoke_red_recheck.bm-c.json` 的 RED_STALE 清单把发布面追到 12-10。
2. 幸存者偏差真要修，需要一份 ETF 退市/清盘母表——登记为数据债，别拿本轮的 0.06% 当「已修好」。
