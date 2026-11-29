# bm-c 轮回执 r2302 · 2026-11-30T02:1x（CONTENTION 让路轮）

## 轮首三行（CEO 过程可见面）

- **当前活**：争用让路（同树另一交互宿主 pid 52748 在写共享面）→ 只落新增文件面
- **最近实物**：`Tools/heartbeat_ts_audit.py` + `results/_heartbeat_ts_audit.bm-c.json`（02:07，selftest 9/9，实弹 rc=3 点名 `bm-c.json::ts`）
- **下个里程碑**：无竞争窗内把 `_iso_t` 换成 STRICT_ISO 并复验 `ALL_CLEAN`；顺延 C1 生产书面刷新（`python scripts/etf_book_positions.py`，窗 ≤24h）

## S0-1 身份锚定

`fleet/machine.json` → `machine_id=bm-c`（compute-node，root=`K:\Fluxgroup`）。本轮文件面按 bm-c 归属。

## 同宿主竞争探针（r1927）

```
python Tools\repo_write_contention.py --lookback-min 45 --json results\_repo_write_contention.bm-c.json
→ CONTENTION rc=3  machine=bm-c
  2 hosts alive; 17 shared face(s) written before this round started (strictly another host),
  2 written inside the overlap (unattributable)
  me:  pid=38592 started=2026-11-30T02:00:02
  peer pid=52748 interactive started=2026-11-28T22:58:25 age=1623.2m cap_exempt=True
  peer-only writes: fleet/machines/bm-c.json, research/{BLOCK-RED-OWNERSHIP,ETF-BOOK-VOL-CAUSAL-WARMUP,
    QUANT-BLOCK-BOARD,WORK-BANK-PAGE-AUDIT,WORK_BANK_APPLY}.md, research/WORK-BANK-PROPOSAL-bm-c-r2300.json,
    results/_work_bank_preview.bm-c.json
```

对端身份复核（`Get-CimInstance`）：`codely.exe`，2026-11-28T22:58 起，02:01 仍在写 `results/arbiter/STATE.json` ＝ 活跃执行体。

**判据（r1907 同树多宿主律）**：本轮只做新增文件面；禁改共享面、禁重跑 S6 链、不写心跳/state/轮报告主件（对端 01:43–02:01 连写）。

孤儿面探针（round-zero）：`{"py_faces": 5, "orphans": 0, "resident_servers": 1, "killed": []}` → 孤儿面=0。

## 只读必做面

| 检查 | 结果 |
|---|---|
| S0 远端同步 | 本地未达 origin commit=**0**（`git rev-list --count HEAD..origin/main` → 0） |
| 账本完整性 | 未跑（写 `results/_attrition_guard_scan.json`＝共享面，让路） |
| 全量冒烟 | 未跑（写 `logs/smoke_legs.json`＝共享面） |

## 本轮实物：一个能点名机队每一处坏钟的测量面

`Tools/heartbeat_ts_audit.py`（新文件，只读、零网络、确定性）：

- **发现**：`Tools/heartbeat_write.py::_iso_t` 的不变量只查「有 T 且长度≥19」，于是
  `2026-11-30T01:43:5708:00`（偏移符号丢失）与 `2026-11-30T01:43:57`（无偏移）都能落盘。
  前者 `fromisoformat` 抛 `ValueError`、后者 parse 成 naive 后相减抛 `TypeError`——两者都在**消费方**炸，不在写手。
- **活证据**：`fleet/machines/bm-c.json::ts` 现在就是坏值（已随 `eab67a2351` 提交）。同一文件 `last_seen`/`clock_read` 都正常 → 不是时钟问题，是拼接路径丢了 `+`。该字段最近三轮震荡了三种形态（`+08:00` → `+0800` → 丢 `+`），说明没有唯一写手。
- **如实降级**：本仓 `block_red_ownership.heartbeat_age_min()` 优先读 `heartbeat_epoch_utc`（int，正常），故**机队龄计算未受影响**；这是「守卫洞 + 外部消费字段脏」，不是自家龄全错。
- **验证**：`--selftest` 9/9 PASS（L2/L4b 直接吃上面两个活证据形态）；`--write` 实弹 `machines=3 clean=2 broken=1 drifted=0`，rc=3。

## 跨机交接（他收据下轮指针 ②）

`fleet/inbox/MSG-20261130T0210-bm-a-C5-stale-takeover-and-book-refresh.md`：把 bm-a 静默 11.3 天、
12 个单写手面停在 11-28 22:17–22:24、账面差 34,238.82 CNY 全额由 11-28 22:20 台账重述解释这三件事写成一份
带执行顺序（6 步，含依赖理由）的交接单，并写明 bm-c 接管的前置条件是 contention rc0。

## 未做（如实）

- S6 链 / 全量冒烟 / compute_audit / py_watermark：共享面，让路窗内不跑。
- C1 清红（`python scripts/etf_book_positions.py`）：写共享面 `results/etf_book_positions.json`（仍停 11-28 10:13），列下轮 P0。
- 未修 `_iso_t`、未改 `fleet/machines/bm-c.json`、未接冒烟腿/S6 腿。

## 下轮指针

1. 无竞争窗：`_iso_t` → `STRICT_ISO`，顺手把 `bm-c.json::ts` 写正，跑 `--write` 应得 `ALL_CLEAN`。
2. `python scripts/etf_book_positions.py` 清 C1，再 `block_red_ownership.py run` 复判。
3. 找丢 `+` 的拼接路径（不是 `heartbeat_write.py`）：grep `strftime`/`"T" +` 的拼接点。

**本地未达 origin commit 数=0**（收口前实测）。
