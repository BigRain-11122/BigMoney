# 交付普查：机器上算出来的，GitHub 上到底看不见几件

**面** `results/delivery_census.json` · **工具** `Tools/delivery_census.py`（`run` / `check` / `selftest`）
· 机器 bm-c · HEAD `f4e38f0a87` · 判词 **`UNSHIPPED_FACES_PRESENT`**

## 问题（用钱说）

每一轮报告都写「实物落盘」，落盘和「CEO 打开 GitHub 能看到」是两件事。r2480 和 r2531
各留过一件完整、自检全绿的面，只活在磁盘上，`origin` 从来没见过它——而没有任何一件工具
能回答这个问题，只能靠人去看 `git status`。这一轮把这个问句做成了仪器。

## 读数（本轮实测）

| 面 | 值 |
|---|---|
| 工作树里和 origin 不一致的件 | **793 件 / 86.5 MB** |
| 已经和 origin 逐字节相同的「孪生件」 | **0 件**（本轮没有 r2793 那种已在别处上链的副本） |
| 被排除的草稿件 | 12 件（根级 `_*`、`results/_*`、`__pycache__`、`.codely-cli`） |
| 最老的一件 | `research/BENCH-ASTOCK-LOWVOL.md`，**20.4 小时** |

分桶（前八）：

| 桶 | 未交付件数 | 字节 |
|---|---|---|
| `results/`（根） | 415 | 45.2 MB |
| `research/` | 168 | 0.81 MB |
| `firm/traders/` | 28 | 60 KB |
| `results/prospect_paper/` | 22 | 60 KB |
| `results/aggr_paper/` | 20 | 129 KB |
| `results/etf_book_bootstrap/` | 10 | 2.06 MB |
| `results/etf_premium/` | 10 | 0.47 MB |
| `data/repo_daily/` | 9 | 1.24 MB |

## CEO 面上的后果（这才是这条面的意义）

GitHub 上最新的日报是 **12-11**。今天 06:02 生成的 `REPORT-2026-12-12`（md + json）只在本机；
`LIVE-BOOK-20261211`（809 KB 的持仓票）、`TICKET-MENU-2026-12-11`、`DECLARATION-2026-12-12`、
divlowvol / futures 两条车道的当班记录、`data/etf_premium/snap/2026-12-11.csv`——八件全是 untracked。
**算出来的和看得见的之间有一整天。** 本轮把这八件按 `ADD-ONLY`（新增文件面）落了链。

## 三件可复用

1. **「在盘上」和「在 origin 上」是两个布尔位，不是一件事。** 仪器对每件分别回答
   `same_as_head` 与 `same_as_origin`：前者只说明你没改坏，后者才说明别人拿得到。
2. **尺子只有一把**：文本按 CRLF→LF 归一后比字节（本机 `core.autocrlf=true`，磁盘与 blob
   的换行合法不同），二进制（含 NUL）按原字节比。HEAD 与 origin 的 blob 走同一个
   `git cat-file --batch`，不经 PowerShell 字符串往返。
3. **`check` 的陈旧判据用「可达」而不是「相等」**：面是在某个 HEAD 上算出来、下一分钟被
   提交的，用相等判就成了一条谁也治不好的红（r2476 族）；用 `merge-base --is-ancestor`
   才能在「面被 rebase 掉」时真的喊 STALE。

## 自捕三枚

1. 第一版 `git cat-file --batch` 是先写 1,600 条 spec 再读输出——管道缓冲 64 KB，两端互等，
   **实测空转 332 秒**。改成 `subprocess.run(input=...)` 一次喂完再解析（7.6 秒）。
2. 第一版把根级 `_dec_now.txt` 当成「最老未交付面」——它是手写草稿。判据改成
   **basename 以 `_` 开头即草稿**，草稿不进交付清单。
3. 第一版 `check` 比 `head_sha` 相等，于是提交这一面的瞬间它自己就红了。

## 边界

- 它数**件**不数**重要性**：`results/` 那 415 件里大头是机器维护的数据面板，不是决策面。
- 它不判断一件面是否**该**上链（大件、可分档案都该走别的通道），只回答「上了没有」。
- 本轮未登记链腿与冒烟腿（`Tools/s6_chain_bmc.py` / `smoke_test.py` 是共享面，本窗
  `repo_write_contention` 判 rc3 CONTENTION，`ADD-ONLY` 只许新增文件面）。
