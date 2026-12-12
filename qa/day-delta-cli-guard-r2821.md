# QA r2821 — 「问一句『面是不是新的』」把面重写了一遍：两枚工具面的裸词分派

日期：2026-12-12 17:2x–17:5x（bm-c 窗）
状态：**通过**（两处红已治，两个入口已焊，复跑全绿）

## 1. 起因（不是猜的，是当场踩的）

本轮开工时冒烟 `results/_smoke_r2820.out.txt`（17:18:04 收）报 1 FAIL + 1 UNVERIFIED：

| 腿 | 原判词 |
| --- | --- |
| `product: etf_book_day_delta (published verdict still re-derives)` | `exit=1 \| check STALE: LIVE-BOOK-20261211.json moved since this face priced it` |
| `product: index-futures proxy noise re-derived [idx_fut_proxy_noise.py]` | `exit=2 \| STALE the panels moved since this face priced them (00175cb80f64.. -> 1de1456c6855..)` |

治第一处时，我按习惯敲了 `python scripts\etf_book_day_delta.py check`——**面被重写了**。
这就是 r2782 判例（`etf_book_underwater` 的 `check` 掉进默认分支）在**同一个仓里的第三次实弹**：
脚本的 `main()` 只看 `--check` / `--selftest` 两个旗标，任何别的词（包括看着最像的裸词 `check`）
都掉进「默认 = 写手」，于是「检查」这个动作本身把面刷新了，然后 rc=0 看起来像通过。

治第二处时敲 `python Tools\s6_chain_bma.py --help`——**567 腿的链起了**。
`main()` 里没有 `--help` 分支，`--help` 掉到「第一个位置参数 = 轮号」的默认路径上，
一口气跑到工具壳的 5 分钟静默看门狗把它砍掉，留下一个 `logs/s6_chain_bma.lock`（pid 已死，
按 r1687「死 pid 立即接管」由下一发回收）。这是 r2445「两枚工具面坑律」的第三发。

## 2. 改了什么

### 2.1 `scripts/etf_book_day_delta.py`（r2782 家族第三发）

* 新增 `CMDS = ("run", "check", "selftest")` 白名单；
* `main()` 改 `argparse` 分派：`cmd` 不在白名单 → **先于任何写盘** `rc 2` 并说明「nothing was written」；
* 新增 `--out` / `--pages`（自检腿用临时面，不碰真面）/ `--md`（文档里写了但以前没人接）；
* 三条自检腿（L23/L23b/L23c）钉死：**`check` 前后哈希相等**、未知词 rc2 且哈希相等、
  空参数解析出来仍是写手。

### 2.2 `Tools/s6_chain_bma.py`（r2445 家族第三发）

* `--help` / `-h` → 打印模块 docstring，`rc 0`，**不进锁、不跑腿**；
* 其它以 `-` 开头的未知旗标 → `rc 2`，同样在取锁之前；
* 两条自检腿 + 一条「谁都没动锁」的腿（判据是**锁文件字节不变**，不是「锁文件不存在」——
  死会话留下的锁是接管场景，不是这条腿的事）。

## 3. 验证（全部实跑，原样抄回）

```
python scripts\etf_book_day_delta.py --selftest
  -> selftest 51/51 PASS        (原 48 腿 + L23/L23b/L23c)

python scripts\etf_book_day_delta.py check        # 裸词，实弹
  -> check OK: verdict=DATA_ADVANCED moved=11117 unexplained=0 (re-derived from the published pages)
  -> bare_rc=0   json_same=True  md_same=True     # 面与 md 的 sha256 前后完全一致

python scripts\etf_book_day_delta.py --check
  -> check OK: ... check_rc=0

python scripts\idx_fut_proxy_noise.py            # 重发布（面板已推进）
  -> wrote results\idx_fut_proxy_noise.json  rc=0
python scripts\idx_fut_proxy_noise.py --check
  -> CHECK_OK PROXY_NOT_A_SUBSTITUTE re-derived byte-for-byte   check_rc=0
python scripts\idx_fut_proxy_noise.py --selftest
  -> selftest 25/25 PASS

python Tools\s6_chain_bma.py --selftest
  -> selftest 15/15 PASS (progress evidence: ...; CLI: --help runs nothing, unknown flag rc2)

python Tools\s6_chain_bma.py 2821 --only=etf_book_day_delta_write,etf_book_day_delta
  -> 0 etf_book_day_delta_write  0.6s   DATA_ADVANCED /window_label/verdict/gap_pp  4.46 -> 4.44
  -> 0 etf_book_day_delta        0.5s   check OK: verdict=DATA_ADVANCED moved=11117 unexplained=0
  -> chain: 2/2 rc0 -> results\_r2821bma_s6_chain.only-etf_book_day_delta-etf_book_day_delta_write.json
```

冒烟复跑：`results/_smoke_r2821.out.txt` 分离起跑 17:39:49（pid 30316，单飞锁在），
本轮收尾时仍在跑——**它的结果归下一轮采信**（r2412：SMOKE_RUNNING 等它收，禁起第二张）。

## 4. 这一轮学到的（为什么不是修两次同一个 bug，而是两条判据）

1. **「问」和「做」必须是两个词，且问的那个词不许有副作用**。判据不是「我写了 check 分支」，
   而是**前后哈希相等**——只看代码会说谎（r2782 第一版就是「看起来分派了」）。
2. **`main(argv)` 的两种约定会互相冒充**：`argparse` 收的是「不含程序名」，而
   `main(argv)` 里 `argv[1:]` 收的是「含程序名」。自检腿里少写一个程序名，
   就从一个「返回 0 的读腿」变成「起 567 腿链的写腿」——本轮自检第一版正是这么挂的（挂满 5 分钟）。
   凡在自检里调 `main()`，先看它切不切 `[0]`。
3. **死会话的锁不是故障，是接管场景**：腿的判据要写「锁字节没变」，
   写「锁文件不存在」会在任何一次被杀之后永久红（r1850 族：一条永远治不好的红）。

## 5. 未做（如实）

* 本轮没有跑全量 S6 链：冒烟 17:39 起跑并持有共享面，r1687「一面一写手」下链让路；
  仅跑了本轮涉及的两条链腿（rc0）。下轮干净窗跑全量。
* `--md` 现在从已发布面渲染，但没有任何腿调用它（文档面由写手顺带产出）。
