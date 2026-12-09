# r2672 · 池卡结算证据（ATLAS-ARMS-ONEWORLD-20261209-R2638）

## 结论一句话

一张从 2026-12-09 05:02 起挂在 `running` 的池卡，其成品面其实在 **05:18 就已写完**
（`status=REBUILT` / `verdict=ONE_WORLD` / `left=[]` / `audit_publish_rc=0` /
`audit_check_rc=0`），进程早已不在。本轮只把「卡」按「面」结算，**没有重跑**任何一格。

## 面本身（结算依据，只读）

```json
{
  "mode": "refresh", "group": "all",
  "status": "REBUILT", "verdict": "ONE_WORLD", "left": [],
  "rebuilt": ["buffer_k40","cost0","cost05","cost20","cost40","buffer_k05_cost20"],
  "audit_publish_rc": 0, "audit_check_rc": 0,
  "generated": "2026-12-09T05:18:24+0800",
  "panel.stamped": "11/11 arms -> 432dfe8c4783e23d"
}
```
来源：`results/etf_book_atlas_arms_rebuild.json`

## 活体判据（为什么不是「还在跑」）

- `owner_since=2026-12-09T05:02:00+08:00`，产物 mtime `2026-12-09 05:18`；
- `Get-CimInstance Win32_Process` 里没有 `etf_book_atlas_arms_rebuild` 进程；
- 结算时 `idle_trigger` 的 `inflight_reasons` 只剩本轮自己的链（`s6_chain_running=1`），
  池内 `running` 归零。

## 双面结算（共享面是派生视图）

- `results/runnable_pool.json`：entry+shard `running -> done`，diff **11+/4-**；
- `results/runnable_pool.bm-c.json`：本机车道镜像原本缺这一条，补入即 done，diff 47+/2-；
- 收敛复核：`python scripts/merge_lane_views.py reconcile --face runnable_pool`
  → **ZERO-DRIFT（merged view == shared file, 4 sources）**。

## 三条消费者腿复验（手跑只读 check）

| 腿 | 命令 | rc | 判词 |
|---|---|---:|---|
| etf_book_atlas_family | `etf_book_atlas_arms_rebuild.py --check-world` | 0 | 11 arm faces priced one world `432dfe8c4783e23d` (bar 2026-12-08, spanning) |
| etf_book_phase_atlas_arms | `etf_book_phase_atlas_arms.py --check` | 0 | cost20/cost40/buffer_k05_cost20 = REJECT；其余 7 具 = NOT-SEPARABLE |
| etf_book_buffer_floor | `etf_book_phase_atlas_arms.py --floor-check` | 0 | UNREACHABLE_BY_CONSTRUCTION（k required 5.278） |

## 诚实边界

1. 三条腿是在链外手跑的 `check`，链本身（60 腿切片）还没走到它们；下一轮以链记录为准。
2. 结算写的是「这张卡已经完成」，不是「这个研究方向有结论」——臂的判词（REJECT /
   NOT-SEPARABLE）是面自己的读数，本轮不改判。
3. 共享面是派生视图；本轮同时翻了车道镜像，并按 done-absorption 规则复核收敛
   （任一侧 done 即 done）。若他机日后整文件重放旧快照，仍可能回退——回退会被
   reconcile 漂移检查抓到。

## 证据文件

- `results/etf_book_atlas_arms_rebuild.json`（成品面）
- `results/runnable_pool.json` / `results/runnable_pool.bm-c.json`（结算）
- `results/idle_trigger.bm-c.json`（闸门读数：`inflight_reasons=["s6_chain_running=1"]`）
- `results/_repo_write_contention.bm-c.json`（rc0 CLEAN）
