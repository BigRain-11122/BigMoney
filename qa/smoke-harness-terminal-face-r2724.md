# QA — r2724 / smoke_test 终态面（harness）

面：`smoke_test.py` 的 `_finish()` 与 `_progress_write()`；新增自检腿
`harness: a terminal progress face cannot be republished as running`。
产物：无新判词面；修的是「冒烟跑完了，下一轮却以为它被杀」这条假红/白跑通道。

## 1. 问的是什么

r2722 的分离冒烟转录里有 `wall clock: 1263.4s over 913 leg(s)`，说明它跑到了终点；
可下一轮（r2723）的 `Tools/smoke_reuse_probe.py` 仍读到 `state="running"` + 死 pid，
判 `SMOKE_STALE_STAMP`，于是又起了一张全套。**那张「running」是谁写的？**

## 2. 根因（读码 + 两轮实锚）

`_finish()` 的顺序是：

1. 打印 `Summary`；
2. `_progress_write(force=True, state="finished")` 写终态面；
3. 再跑 ~20 条 post-summary 探针腿（r2220/r2691..r2713 接线的那批），每条都走 `check()`；
4. `check()` 调 `_progress_write(force=not ok)`，**默认 `state="running"`**。

于是第 3 步把第 2 步的终态覆盖回 `running`；进程随后正常退出，面就永久停在
「running + 死 pid」。两张实锚同形：

- r2722：转录 913 腿跑完，面留在 856/912；
- r2723（本轮采信的那张）：转录 `[run_smoke_detached] rc=1 elapsed=1608.4s`、
  record ts 23:14:55（915 腿/840 过/73 红/2 未证），面留在 841/914，
  23:15 的探针据此判 `SMOKE_STALE_STAMP`。

## 3. 修法（最小外科）

| 改动 | 内容 |
|---|---|
| 终态锁 | 新增 `_TERMINAL = [False]`；`_progress_write(state=None)` 在终态后默认写 `finished`。终态一旦写下，后续 `check()` 再 republish 也翻不回 `running`。 |
| 顺序 | 把 `Summary` 计算 + 终态写从 `_finish()` 开头移到 post-summary 探针腿之后。post 腿从此计入 Summary 的 PASS/FAIL 与退出码（此前它们的红只进 `smoke_legs.json`，不进 rc）。 |
| 自检腿 | `harness: a terminal progress face cannot be republished as running`：临时目录里造面，断言 `before=running`、终态后一次 republish 仍是 `finished`；真面零触碰。 |

## 4. 验证证据

- `python -m py_compile smoke_test.py` → rc 0。
- 隔离对照（临时进度面，不碰 `logs/smoke_progress.json`）：
  `before=running`，设终态后绕过 3s 节流再 republish → `after=finished`。
- 新腿单跑：`LEG True before=running after=finished`；真面 untouched。
- 静态顺序：`_TERMINAL[0]=True` / 终态写出现在 post 探针循环之后、`_verdict_record()` 之前。

## 5. 未验证（如实）

1. **新代码尚未整跑一张冒烟**——下一张才是端到端证明；本轮在飞的那张用的是旧码（进程内已加载）。
2. 冒烟本轮判词仍是 **915 腿 / 840 过 / 73 红 / 2 未证**，73 红未清零；主族是「面停在 2026-12-09
   而面板已 2026-12-10」，S6 全链（136/538 在飞）就是它们的出生地修复器。
3. post-summary 三红点名（下一轮链后复跑处理）：`etf_book_capital_yield` cash_yield
   `INPUT_DRIFT 0.01425 → 0.01305`；12-name ledger sheet `CHECK STALE`（ledger 动了）；
   `etf_book_held_leg_forward_watch` 159758 判词与读数不一致（`PENDING_ONLY_NOT_YET_HELD`）。
