# r2307 证据包 · 「对端还活着」不等于「对端在写」（bm-c）

**日期**：2026-11-30 03:40–04:0x
**轮次**：r2307
**产物（均在本批提交）**

| 件 | 类型 |
|---|---|
| `Tools/repo_write_contention.py` | 改：新增 `classify_activity()` / `peer_activity()`，`verdict()` 增 `activity`+`idle_exempt` 两参，新增判态 `PEER_IDLE_ALIVE`(rc0)，selftest 6→**14 腿**，CLI 增 `--no-idle-exempt` / `--sample-s` |
| `results/_repo_write_contention.bm-c.json` | 实弹证据面（本批运行输出，含逐 host 活跃度记录） |
| `qa/contention-peer-idle-r2307.md` | 本件 |

## 要解决的问题

law（本轮提示 S0 + r1907）说的是「若本机另有交互会话**正在仓内操作**，本轮只读退避」。
探针实现只数 `codely.exe` 进程：只要两个活 pid + 窗口内有共享面写过 → `CONTENTION rc3`。

2026-11-30 03:40 实锚：对端 pid 52748 是 11-28 22:58 起的交互窗，**28.7 小时里进程树累计只烧 299.5 s
（10.4 s/h），当前 3 s 采样增量 0.000 s**，11 个子进程全是 MCP 宿主（playwright / sites server /
codely-binary / agent-desktop）加一条媒体线 `comfy_remote_fix.py`（路径在 `K:\Fluxgroup\.codely-cli\tmp\`，
不在本仓），**没有一个指向本仓的写者子进程**。
被算成「对端写的 23 张面」里，`research/BENCH-VERDICT-BOOK.md` 等正是本机上一轮 r2306 自己的产物
（03:35 落盘）——mtime 无法指认作者，于是一台已经退出的上一轮宿主的面被记到了这台 28 小时没动的窗口头上。
代价是实打实的：r2305 / r2306 两轮被迫只落新增文件面、停跑 S6 链与全量冒烟。

## 改法（三条信号，任一命中即「在动」）

1. **CPU**：对端进程树在真实采样窗（默认 3 s）内的 user+system 增量 > `IDLE_CPU_DELTA_S=0.5`
   （≈ 单核 17%）——真的在算就不是在睡。
2. **子进程指向本仓**：存活子进程命令行里出现本仓绝对路径 + 写者标记（python/pwsh/node/git），
   哪怕它此刻 0% CPU——两次写之间的写者仍然是写者。
3. **共享面刚刚动过**：`RECENT_PEER_WRITE_S=180 s` 且**严格早于本轮开始**（本轮开始后的写入可能是自己，
   也可能是计划任务 tick，不能记在对端头上）。

三条全静 = `PEER_IDLE_ALIVE`（rc0，但仍逐条打印凭什么这么判）；对端在动 → 恢复旧的
`CONTENTION rc3` / `MULTI_HOST_QUIET rc4` 判读。**读不到活跃度（psutil 缺失 / 进程访问被拒）= 判 active**，
失败一律关向严格侧，不向放行侧。

同时把机械面从「共享面」里摘出来并全部打印：`fleet/machines/`（心跳）、`fleet/machine-health.json`、
`results/arbiter/`、`results/cpu_fill/`、`results/_smoke_` —— 每分钟级的 tick 面若算进窗口，
第二个宿主永远「在动」。

## 验证

| 项 | 结果 |
|---|---|
| `--selftest` | **14/14 PASS**（原 7 腿 + 新 7 腿：分类器 idle/CPU/子进程/近期写/None 五态；负控 idle 对端 + 上一轮写入 → **rc0**；同一批写入 + 在动对端 → **rc3**；`--no-idle-exempt` 严格读 → **rc3**；`activity=None` → **rc3**；在动但无写 → **rc4**；idle 判词必须点名「history, not a race」） |
| 实弹（默认） | `PEER_IDLE_ALIVE rc=0` · peer activity `pid 52748 idle cpu_delta=0.0s/3.0s repo kids 0 recent writes 0` · 17 张面判为「本轮之前的历史」 |
| 实弹（`--no-idle-exempt` 负控） | `CONTENTION rc=3` —— 逃生口仍在，判据没被放宽到无法触发 |
| 淘汰面自检 | `results/_repo_write_contention.bm-c.json` 带 `peer_activity` / `activity_sample_s` / `idle_cpu_delta_limit_s` / `recent_peer_write_window_s` 全字段，读者可复核阈值 |

## 诚实边界

- mtime 指认不了作者。三条信号里第 3 条只覆盖「刚写完就静下来」的窄窗；一个**正在想**（等模型 token）
  的交互宿主会同时表现为 0 CPU + 0 子进程 + 无写 → 会被判 idle。`PEER_IDLE_ALIVE` 因此只在
  「对端连续 28 小时 CPU 10 s/h、无本仓子进程」这种量级上才该被采信，本面把这三项数字一起印出来，
  让判读的人（或下一轮）自己看得见边界在哪。
- 本轮改动只加了判态与测量，没有任何 `kill` / 阻塞动作；探针依旧是只读物。
- 本轮仍未跑全量冒烟与 S6 全链（见轮报告「未做」）；本面不自称那两项通过。
