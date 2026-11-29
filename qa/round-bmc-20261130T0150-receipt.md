# bm-c 轮回执 2026-11-30T01:50（CONTENTION 让路轮）

## 轮首三行（CEO 过程可见面）

- 当前活：CONTENTION 让路（同树另一宿主在写共享面）→ 只做只读核验 + 新增文件面落地
- 最近实物：`results/block_red_ownership.json` + `research/BLOCK-RED-OWNERSHIP.md`（重算，01:57:38；把 5 块红逐一判归属与「本机能否清」）与本回执（01:58）
- 下个里程碑：清掉 C1「生产书持仓与 k 值」红（`python scripts/etf_book_positions.py`，共享面写→须在无 CONTENTION 的轮执行），窗 ≤24h

## S0-1 身份锚定

`fleet/machine.json` → `machine_id=bm-c`（compute-node，root=`K:\Fluxgroup`）。本轮全部文件面按 bm-c 归属：`state-bm-c.json` / `round_reports-bm-c.md` / `results/*.bm-c.json`。

## 同宿主竞争探针（r1927）

```
python Tools\repo_write_contention.py --lookback-min 45 --json results\_repo_write_contention.bm-c.json
→ CONTENTION rc=3  machine=bm-c
  why: 2 hosts alive; 20 shared face(s) written before this round started (strictly another host), 0 unattributable
  me:  pid=55600 started=2026-11-30T01:50:02
  peer: pid=52748 interactive started=2026-11-28T22:58:25 age=1612.8m cap_exempt=True
  peer-only writes: fleet/machines/bm-c.json, research/{ARBITER-BOARD,ETF-BOOK-VOL-CAUSAL-STRESS,ETF-BOOK-VOL-CAUSAL-WARMUP,QUANT-BLOCK-BOARD,WORK-BANK-PAGE-AUDIT,WORK_BANK_APPLY}.md, research/WORK-BANK-PROPOSAL-bm-c-r2300.json
```

对端身份核查（`Get-CimInstance`）：`codely.exe --experimental-acp ...`（交互 CLI）＋子进程 `pwsh` 跑 `comfy_remote_fix.py`（CPU 8.31s / 26h＝挂住）。其对端自身也在让路（其 r2298–r2301 提交信息均带 "contention retreat"），且在本轮开始后 1.5 分钟仍写共享面（`research/ARBITER-BOARD.md` mtime 01:51:41）＝活跃执行体。

**判据（r1907 同树多宿主律）**：本轮只做**新增文件面**落地；禁改共享面、禁重跑 S6 链。故本轮不改 `state-bm-c.json`（对端已置 2301）、不追写 `round_reports-bm-c.md`、不写心跳 `fleet/machines/bm-c.json`（对端 01:51 刚写）；轮账以本回执替代，序号不占（对端下一轮继续 2301+）。

孤儿面探针（round-zero）：`{"py_faces": 4, "orphans": 0, "resident_servers": 1, "killed": []}` → 孤儿面=0。

## 只读必做四面（全部零写入）

| 检查 | 结果 | 证据 |
|---|---|---|
| S0 远端同步 | 本地未达 origin commit 数=**0** | `git rev-list --count HEAD..origin/main` |
| 决策水位（D-20260930-19） | sha=`79e3083b…` size=250,586 **与 state 一致＝零新决策行**（集团树 `git -C K:\Fluxgroup\FluxGroup cat-file blob origin/main:docs/decisions.md` 原字节落盘后 Get-FileHash，未带 `2>&1`＝r2048 律） | 本回执 |
| CEO 令回执差集（S0.5） | orders=119 / ack=337 / **unacked=0**（face_divergence 空）；124 条 stale_acks 属 09-23..09-30 他机旧注记 | `python Tools\orders_ack_scan.py` → `orders_ack scan CLEAN` |
| 账本完整性 | 未跑（写 `results/_attrition_guard_scan.json`，共享面让路） | — |

## 本轮实物：把 5 块红从「一句话」变成「谁的红 + 本机能不能清」

`scripts/block_red_ownership.py` 早存在，但它的面**上次生成是 2026-11-29T02:34**（落后一整天的板面），本轮按当日板面重算（`generated 2026-11-30T01:57:38`）：

```
block_red_ownership: PARTLY_CLEARABLE_HERE
2 of 5 red row(s) clearable from bm-c; 1 because an upstream reader printed before the ledger moved;
the rest: HUMAN_GAP=2, PRODUCER_DEFECT=1; designated writers silent >= 20 min (bm-a 16204 min),
so the stale-takeover window is open on all 12 registered face(s)
```

| 块面 | 判 | 本机动作 |
|---|---|---|
| C1_book_positions | **FIXABLE_HERE** | `python scripts/etf_book_positions.py` → `results/etf_book_positions.json`（无指定单写手，fail-open）。**下一轮 P0** |
| — | 复算 | 上两行的机械证据可原地重跑：`lane_io.C_SINGLE_WRITER_HOSTS["results/strategy_scorecard.json"]=="bm-a"`、`.get("results/etf_book_positions.json") is None`；`strategy_scorecard.py:1880-1881` 导入并以 `shared_derive_write_allowed("results/strategy_scorecard.json")` 守卫；`paper_equity_recheck.py:338` 读该面（本轮断言 True，rc=0） |
| C5_paper_recon | STALE_UPSTREAM_COPY | 读者面 `results/strategy_scorecard.json` 属 `C_SINGLE_WRITER_HOSTS=bm-a`（`scripts/strategy_scorecard.py:1880` → `config.lane_io.shared_derive_write_allowed`）；账面差 34,238.82 CNY 全额由 11-28 22:20 台账重述解释。清法＝bm-a 重 derive，或接管窗内 bm-c 接管 |
| W1_supply | HUMAN_GAP | 补预注册问题进 WORK-BANK（对端 r2300 已查：171 行 answered 仍读 queued，翻转不清红） |
| G6_ingest | PRODUCER_DEFECT | 探针自比自（`FLUXGROUP vs FLUXGROUP`），重 derive 不能清，须改探针输入 |
| P1_cpu_fill | HUMAN_GAP | duty 0.0%＜60% floor，units=0 waiting=0＝无有效活可排 |

线态 `STARVING`（26 块 / 绿 21 / 红 5）的真实成因因此在面上可读：5 红里只有 1 块本机可清，2 块必须人清（供给/算力）、1 块探针自比、1 块锁在他机单写手——**不是「没活干」，是活都卡在别人手里**。

## 未做（如实）

- S6 链：未跑（CONTENTION 禁重跑共享面派生链）。
- 全量冒烟：未跑（写 `logs/smoke_legs.json`＝共享面）。
- C1 清红：未做（写 `results/etf_book_positions.json`＝共享面），已列为下一轮 P0 并把命令钉在上表。
- 心跳/state/轮报告：未写（共享面，对端 01:51 刚写过前列文件）。

## 下轮指针

1. P0：`python scripts/etf_book_positions.py` 清 C1 红（需无 CONTENTION 的窗口，先跑本探针 rc0）。
2. 若对端持续占仓：把 C5 的 bm-a 交接（`strategy_scorecard` 重 derive）写进 `fleet/inbox/`，勿再每轮重算同一份归属面。
3. C1 清后复跑 `python scripts/block_red_ownership.py run` 复判（应出现第 3 类 `CLEARED`），并核 `check` 是否 STALE。

**本地未达 origin commit 数=0**（收口前实测）。
