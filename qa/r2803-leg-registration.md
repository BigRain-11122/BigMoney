# r2803 · 两条链腿 + 四条冒烟腿：把 r2802 / r2799 的新面接进自检环

日期 2026-12-12 10:4x　机器 bm-c　部门：工程/舰队

## 为什么

`etf_book_factor_survival`（r2802）与 `Tools/delivery_census.py`（r2799）都是「跑绿一次、
从此没人再管」的面——r1282 的形状：产物在盘上，但没有驱动者，下一轮的人分不清它是
「今天的读数」还是「上周的遗物」。本周三张研究面（r2787/r2790/r2792）刚用 r2798 的
三条链腿补过同一笔债，这一轮把剩下两张补上。

## 登记了什么

链（`Tools/s6_chain_bmc.py`，567 → 569 腿）：

- `etf_book_factor_survival` — check 0.2~2.1s（重读盘上面），run ≈55s（20 次引擎调用）。
  无消费者：CEO 页不引用它，所以没有排序约束，放在因子族扫描之后。
- `delivery_census` — **放在 LEGS 最末**。它的读数就是「origin 没见过什么」，必须在
  所有写手都写完自己的面之后观察；它不读页面内容，所以不违反 r2766「页面是最后一个
  消费者」。

冒烟（`smoke_test.py`，935 → 939 腿）：两面各一 selftest + 一 check。

## 验证

| 命令 | 结果 |
|---|---|
| `python Tools\s6_chain_bmc.py --selftest` | 20/20 PASS |
| `python Tools\s6_chain_bmc.py --only=etf_book_factor_survival,delivery_census --round 2803` | 两腿 rc0（2.1s / 0.2s） |
| `scripts\etf_book_factor_survival.py selftest` | 14/14 |
| `scripts\etf_book_factor_survival.py check` | OK verdict=SURVIVORS_EARN_LESS cutoff=2026-12-11 |
| `Tools\delivery_census.py selftest` | 15/15 |
| `Tools\delivery_census.py check` | OK verdict=UNSHIPPED_FACES_PRESENT |
| `Tools\delivery_census.py run`（刷新读数） | 800 件 / 91.1 MB 未交付、孪生 0、草稿 12、最老 22.0h |

## 自捕

1. **`Select-Object -First` 截停生产者（r1005 家族）**：为了看 `smoke_test.py` 的用法，
   跑了 `python smoke_test.py --help | Select-Object -First 15`——这个套件没有 --help，
   它把参数当空气直接开跑；管道在 15 行后关闭，整场 939 腿冒烟在 **20/21 腿**被带走，
   留下 running 戳。随后 `smoke_reuse_probe` 判 `SMOKE_STALE_STAMP(rc2)`：pid 已死、
   可重启、被打断的腿不算证据。教训：探参数读源码或 `--help` 前先确认入口有没有 help
   分支；对生产者一律不接截停管道。
2. **全链在飞**：`s6_chain_bmc.py --round 2798 --all`（pid 35808）自 08:0x 起仍在跑，
   它启动时已加载旧 LEGS——本轮登记不影响它，本轮也**不声称**新腿在 567 腿全链里走过；
   只走了 `--only` 实弹。
3. `delivery_census` 自己会把本轮刚写的面计入「未交付」——这是它的语义（观察者），
   不是错误；它把 12 个草稿件排除在外。
