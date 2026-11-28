# 竞争归属：那 6 条「无主」的写是谁写的

- 证据面：`results/contention_provenance.bm-c.json`（2026-11-29T03:4x）
- 输入面：`results/_repo_write_contention.bm-c.json`（2026-11-29T03:39:21，CONTENTION）
- 工具：`Tools/contention_provenance.py`（selftest 12/12）
- 机：bm-c

## 0. 一句话

本机连续七轮被判 CONTENTION、共享面停摆 4.5 小时，根因不是「两个循环轮体相撞」
（`Bigmoney-IterationLoop` 的 `MultipleInstancesPolicy=IgnoreNew`，循环自身不可能并行），
而是**一个自 22:58 起一直开着的 Cowork 交互会话与循环轮体并存，双方互把对方当并发威胁，
于是谁都不写共享面**。

## 1. 宿主是谁（父链实测）

| 宿主 | 父链 | 车道 |
|---|---|---|
| pid 54016（本轮） | `codely.exe <- powershell.exe(9328) <- wscript.exe(37132) <- svchost <- services` | **IterationLoop 轮体**（InvisibleRunner → iteration_loop.ps1 → codely） |
| pid 52748（对端，age 4.7h） | `codely.exe <- codely-binary.exe(6112) <- cowork.exe(23384)` | **Tuanjie Cowork GUI 会话**（用户界面里开着的那个） |

`schtasks /query /tn Bigmoney-IterationLoop /xml` → `MultipleInstancesPolicy=IgnoreNew`。
所以「循环跑了两份」不成立；并行的两条车道是**计划任务**与**GUI 会话**。

## 2. 那 6 条写归谁（任务表实测）

`schtasks /query /fo CSV /v` 共 371 个任务；窗口 20s 内只有 2 条能对上：

| 写 | mtime | 归属 |
|---|---|---|
| `results/quant_block_board.json` | 03:21:08 | Bigmoney-BlockBoard（lag 1.1s） |
| `research/QUANT-BLOCK-BOARD.md` | 03:21:08 | Bigmoney-BlockBoard（lag 1.1s） |
| `research/ARBITER-BOARD.md` | 03:31:38 | **无任务** — ArbitAudit 上次运行是 2026-11-28 23:40 |
| `results/arbiter/STATE.json` | 03:31:38 | **无任务** |
| `results/cpu_fill/STATE.json` | 03:37:44 | **无任务** — CpuFill 上次运行 03:42:43（晚于写入） |
| `fleet/machines/bm-c.json` | 03:26:00 | **无任务** |
| `results/minute_feed_status(.bm-c).json` | 03:21:32 | **无任务** |

判词 `HOST_WRITES_PRESENT`（6/8 无任务主）——即 CONTENTION 是**真的**，
对端确实在写共享面，本轮只做新增文件面是对的。

## 3. 谁是「应该让路」的那一个

集团 2026-09-26 律（CODELY 记录）：「已有在册项目的常规自动化开发由其 OS 循环独占
（避免双头开发），**交互会话不接其常规开发工单、动手前按「同仓单执行体退避」让路**。」

按此律，让路的应是 GUI 交互会话，而不是循环轮体。现实反了：
r2234–r2239 六轮由 GUI 会话侧推进（探针在那些轮里把 52748 记成 peer，说明跑轮的不是它），
循环轮体每次看到它 alive 就退让，于是共享面（S6 链、12 个指定执笔面、冒烟）
从约 23:00 起一直没有被刷新。

## 4. 解法（本窗不执行，按律交非 CONTENTION 窗或 GM）

1. **首选**：关闭或暂停 Cowork 那个会话（pid 52748），只留计划任务跑轮 →
   下一轮探针即 CLEAN，`python scripts/work_bank_apply.py --apply` 与
   `strategy_scorecard` + `paper_equity_recheck` 两组命令（r2237/r2238 已备好）可一次跑完。
2. **机制面**：给探针加「车道归属」判据（`Tools/contention_provenance.py` 已给出父链口径），
   让读到 `peer = GUI 会话、me = 轮体` 的轮次不退让、而让 GUI 侧退让。
   该改动动共享面与集团律，须 GM/委员会署名，本窗只出证据。

## 5. 这个工具能做什么 / 不能做什么

能：每轮回答「窗口内每条写是计划任务还是宿主」，把「谁在动」从猜测变成可核的表。
不能：自行放宽 r1907——`ALL_WRITES_SCHEDULER` 只是把证据交给规则修改者，不是许可。

读法：`python Tools/contention_provenance.py --json results/contention_provenance.<机>.json`
