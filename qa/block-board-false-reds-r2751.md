# QA · 块面两条红：一条假红、一条被算在错文件上（r2751·bm-c）

2026-12-11 12:30-12:50 · 机 bm-c · 范围=`scripts/block_board.py` + `scripts/block_red_triage.py`

## 做了什么

| # | 缺陷（读者看到的样子） | 真实成因 | 修法 |
|---|---|---|---|
| 1 | `P1_cpu_fill` 红：`duty 0.0% < floor 60.0% (units=0, waiting=0)` — 一台没有活干的机器被画成红旗 | 占空比是「忙核心秒 / 可用核心秒」；`units_done=0 且 units_waiting=0 且 STATE.verdict=STARVED` 时分母不存在，这条闸的通过条件**不可达** | `probe_duty` 三态化：这种窗口返回 `None` → 状态 `N/A`，并把 headroom 印在脸上（"the floor has no work to measure, so supply is the open question, not duty"）。有 `units_waiting` 或 duty 正常时行为不变 |
| 2 | `G6_ingest` 被 `block_red_triage` 一律判成 `FALSE_GREEN_PRODUCER`，理由是「machine 'FLUXGROUP' 两侧同名 = 拿树和自己比」 | 分类器读的是 `research/INGEST/DIFF-latest.json`（11-24 的旧自比件），而看板这一轮判的是 `DIFF-DASHENG-20261124.json`（两侧不同机、0/15 车道相同、对端 397.2h 未更新）——**两个文件、两条结论**（r2715 族） | 分类器改读**看板同一张最新 DIFF 面**（排除 `latest.*`、按 mtime 取最新），并按规格自己的 `max_peer_age_h` 分出两类：`EXTERNAL_WAIT`（对端沉默、`patch=None`）、`NO_WORK`（门没有分母）。`FALSE_GREEN_PRODUCER` 只在两侧确为同一台机时保留 |

## 证据（可复跑）

```
python scripts/block_board.py --selftest        -> SELFTEST 29/29 PASS
   (新增 duty N/A 四腿：无活=N/A / 有等待=红 / 忙时=绿 / 陈旧状态仍是红)
python scripts/block_red_triage.py --selftest   -> 33/33 legs pass
   (新增五腿：stamp 小时数 / 沉默对端=EXTERNAL_WAIT / 新鲜对端+COMPLETE=DRIFT / 无活=N/A / 有等待=REAL)
python scripts/block_board.py --fix-safe        -> 26 块 = 23 绿 / 2 红 / 1 不适用
   fixes: R2_bench_executor <- python scripts/bench_hub.py --next (rc0, 40.7s)
python scripts/block_red_triage.py              -> classes {"REAL":1,"EXTERNAL_WAIT":1}
   W1_supply  REAL           bank 30 题 = 29 已答 + 1 阻塞 → 0 可开工
   G6_ingest  EXTERNAL_WAIT  DASHENG -> FLUXGROUP, 对端 397.2h > 48h, face DIFF-DASHENG-20261124.json
   假红 0 / 不信任面 0 / diff_face = research/INGEST/DIFF-DASHENG-20261124.json
```

## 没有做的事（诚实记）

- `W1_supply` 只做到「让它诚实地说出来」；起草新预注册题（带判据与目标边际）留下轮——一张跑不起来的题比一条红更坏。
- `G6_ingest` 本机无法清，唯一路径是对端重出清单（禁把旧快照重算当复核，规格 `on_red` 亦如此写）。
- S6 链本轮只跑三腿（dualrun / compute_audit / py_watermark，全 rc0），余下按族分批。
