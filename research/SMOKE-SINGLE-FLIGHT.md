# 冒烟单飞：一份转录、五份冒烟、三条假红

日期 2026-12-05（r2485）｜正身 `Tools/smoke_singleflight.py`（新）＋ `Tools/run_smoke_detached.py` / `Tools/smoke_reuse_probe.py`（接线）

## 发生了什么

r2485 的会话在 23:24:40–23:27:26 之间起了 **五份** 分离冒烟，全部写同一个转录
`results/_smoke_r2485.out.txt`，全部走同一批共享面：

| pid | 起跑 | 子进程 |
|---|---|---|
| 27080 | 23:24:40 | `pythonw -m smoke_test` |
| 21996 | 23:25:18 | 同上 |
| 25736 | 23:25:50 | 同上 |
| 26092 | 23:26:46 | 同上 |
| 11656 | 23:27:26 | 同上 |

三处伤害，没有一处是「机器坏了」：

1. **转录互相覆盖**：五个进程都用 `"wb"` 打开同一路径，落盘变成逐行交错的行
   （`[PASS] product: capital_union[FAIL] product: year_concentration_money ...`），
   一份摘要都读不出来。
2. **假红**：并发下三条腿变红，安静树上三条全绿——
   * `capital_union_decision` → `PermissionError: [WinError 32] 另一个程序正在使用此文件`；
   * `carry roll-step reversal` → 面被另一份冒烟半写，复跑 `CHECK_OK verdict=MIXED_BY_PRODUCT cutoff=2026-12-04` rc0；
   * `GPU face self-consistent on heartbeat` → **真缺陷但与本轮无干**：心跳里 19 个 free-vram 拼写
     有一个停在旧读数（`gpu_free_vram_mb=12887` 旁边 `free_vram_mb=13416`，差 529 MiB）。
     `python Tools/gpu_face.py apply` 用一次探针重写全部别名 → `audit findings=[]`（31 键）。
3. **复用探针只能看见一份**：`logs/smoke_progress.json` 是**单写者面**，最后一个启动者覆盖它，
   于是探针报「pid 21996 is a live smoke」，另外四份在旁边一起走树。

## 闸门（两道，都很便宜）

1. **活表扫描**：`filter_table()` 只看**进程名以 python 开头**且命令行含 `smoke_test` 的进程。
   先看名字再看词——本守卫自己的提示词里就有 `python -m smoke_test` 字样，只比词会把
   `codely.exe` 读成一份冒烟（探测器认不出自己，自匹配族）。
2. **锁文件**：`<out>.lock`，`O_CREAT|O_EXCL`，写持有者 pid。活持有者 → 拒（rc4）；
   死持有者 → 回收；`release()` 只肯删名字是自己的锁，绝不动对端的。

`run_smoke_detached.py` 在**碰输出文件之前**问这道门：被拒就写 `<out>.refused`
（不动原转录）并退 rc3/4。实弹：五份冒烟在场时启动 → `REFUSED rc=3 5 live smoke
process(es): ...`，输出文件**没有**被创建。

`smoke_reuse_probe.py` 增加 `augment()`：活表里只要有一份冒烟，判词就是 RUNNING，
不管进度面最后写了什么；多于一份时直接点名「N smokes are running AT ONCE」并声明
本轮转录是交错的、不能当证据。

## 自检

* `python Tools\smoke_singleflight.py --selftest` → **11/11 PASS**
  （放行 / 活持有者拒 / 死锁回收 / 只删自己的锁 / 无锁活冒烟 / 五份计五份 / 每路径独立锁 /
  自匹配 / exclude-pids / 五路并发 / 名字滤网必须真的会拦）
* `python Tools\smoke_reuse_probe.py --selftest` → **9/9 PASS**
  （原四条状态 + pid 身份控制 + 干净不吐失败子句 + 面说完成而表有活冒烟 → RUNNING + 五路点名 + 无活不篡改）
* 实况：`smoke_singleflight.py status` 在 23:57 报 **5 份**，杀掉四份后报 **1 份**。

## 复发口

launcher 是唯一入口这件事只在「大家走 launcher」时成立。仍可直接 `pythonw -m smoke_test`
绕过锁——但那时活表扫描仍然看得见它，下一份 launcher 照样会拒。
