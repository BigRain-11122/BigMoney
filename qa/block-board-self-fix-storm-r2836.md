# r2836 · 看板自噬：`auto_fix` 指向自己的板子，一小时长出 4,478 个进程

- 轮：2836（bm-c，2026-12-13 12:5x–13:2x +08:00）
- 正身：`scripts/block_board.py`（`fix_safe` + `_selftest_fix_guard`）·`research/QUANT-BLOCKS.json`（`G5_idle_sentinel.auto_fix`）
- 判据：新增自检 33/33（含 fix guard 4 腿）；实弹一轮 0s、跑后 `block_board` 进程数 = 0

## 1. 现场

计划任务 `Bigmoney-BlockBoard`（每小时 :21，`pythonw.exe scripts\block_board.py --fix-safe`）12:21:07 起跑后，机器上开始堆积
`python scripts/block_board.py --fix-safe` 进程：12:21:07 到 13:00:49 共 **4,949 个**，父进程全部已退出，
CPU 每个 ~0.3s（都在等下一层）。`smoke_reuse_probe` 在这种负载下 5 分钟无输出，被工具强杀。

## 2. 根因（两层）

1. **数据层**：`QUANT-BLOCKS.json` 的 `G5_idle_sentinel` 行 =「看板自身 6h 内刷新」的哨兵，
   它的 `auto_fix` 被写成 `python scripts/block_board.py --fix-safe`——一个在*自己变旧*时
   重跑自己的修复。看板每跑一次就发现同一行红，于是再起一层，层层嵌套。
2. **代码层**：`fix_safe()` 对注册表给的命令没有任何自引用检查，任何一行写错都能变成 fork 炸弹。

## 3. 修复

- `research/QUANT-BLOCKS.json`：该行 `auto_fix` → `null`（看板刷新由调用方自己完成，不需要修复命令）。
  逐字节替换断言 `occurrences: 1`，`json.load` 复核 26 行、自引用行 0。
- `scripts/block_board.py`：
  - 新增 `_is_self_fix(cmd)`（大小写与正/反斜杠归一后匹配 `block_board.py`）；
  - `fix_safe()` 命中自引用 → 记 `{"skipped": "self_referential"}`，**不 spawn**；
  - 新增 `_selftest_fix_guard()` 4 腿：自引用跳过（正/反斜杠两种拼法）、正常修复照跑、
    GREEN 行不动、每个红行都必须出现在报告里；自检总数 29→**33**。

## 4. 证据

| 项 | 读数 |
|---|---|
| 清剿 | WQL `Name='python.exe' AND CommandLine LIKE '%block_board%'` 一次取到 4,478 个 PID，53s 内清完，复查 left=0 |
| 注册表 | `occurrences: 1` → 替换 → `self-referential rows left: []`、`json-ok, rows: 26` |
| 自检 | `SELFTEST 33/33 PASS (… fix guard 4)`，rc0 |
| 实弹 | `python scripts\block_board.py`：0s，`green=24 / red=1`（唯一红 = `G6_ingest`，对端沉默，`auto_fix=null` 合法红灯），跑后 `block_board procs alive=0` |
| 任务面 | `Bigmoney-BlockBoard` 上次 12:21:07 result=1（正是风暴起点），下次 13:21:06；动作未改，注册表修好后不会再递归 |
| 冒烟账 | 采信 `SMOKE_FINISHED 964 腿 / 961 过 / 3 红`（12:20:15）：chain 审计 `--check` rc0；`brake_sensitivity --check` rc0 `IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT`；见证面 `run` 后 `CHECK OK rows=9 divergences=0` |

## 5. 未做 / 未证

- 没有给 `Bigmoney-BlockBoard` 任务本身加并发上限（`MultipleInstances` 仍为默认）；
  真正的护栏在本轮加在「自引用修复」这唯一已知入口上。若以后出现别的自我重入（例如某行 fix
  调用了会再触发看板的脚本），仍要靠人读 `fixes` 里的 `skipped` 发现。
- ~~13:21 那次计划任务尚未到点~~ → 见 §6，已实弹观测。

## 6. 13:21 任务自主点火回归（收轮前补测）

| 项 | 读数 |
|---|---|
| 任务 | `Bigmoney-BlockBoard` 13:21:07 自主起跑，`LastTaskResult=1`（唯一红 `G6_ingest`，合法红灯） |
| 看板面 | `results/quant_block_board.json` `generated=2026-12-13T13:21:07+08:00`，`green=24 / red=1`，`fixes_applied=[]` |
| 进程 | 13:22:02 复查 `block_board` 进程 **0**；全机 python 进程 **1**（saturation tick） |
| 判据 | 与 12:21 那轮（4,949 进程）同一任务、同一参数，现在跑完即退——递归入口已关 |

