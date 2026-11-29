# r2313 — 一个不认识的词不许等于「发布 CEO 页」

2026-11-30 07:0x · bm-c · 证据件

## 怎么发现的

接手 r2312 留下的脏树（`bench_cmdty_impact_funding.py` + `smoke_test.py` 新腿 + `Tools/s6_chain_bmc.py`
新腿，06:14 写、06:22 出过面、从未提交）。先跑新面的门，第一条就是红的：

```
[FAIL] product: commodity impact+funding charges (exit-code contract) | exit=2 |
       usage: python scripts/bench_cmdty_impact_funding.py [run|check|selftest]
```

腿传的是 `--selftest`，脚本只认 `selftest`——**面在、腿在、链腿在，但三者对不上**。

查同类时又撞到更坏的一枚：`scripts/ceo_live_usage.py` 的 `main()` 只判两种字符串，
其余一律落到 `run()`，而 `run()` 会**重写 CEO 页**。所以：

```
$ python scripts/ceo_live_usage.py --selftest
ceo_live_usage: .../docs/live_usage/LIVE-2026-11-30.md ... written (state=RED, ...)
```

我本来只是想跑它的自检，结果它把页重刷了。这不是我手滑，是这条命令形状在仓库里到处都是
（十来个脚本用 `--selftest`），任何链腿/冒烟腿写错一个词，都会**静默改共享面**而不是当场红。

## 改了什么

1. `scripts/bench_cmdty_impact_funding.py`：`cmd` 归一（`.lstrip("-")`），`--selftest`/`selftest` 都认。
2. `scripts/ceo_live_usage.py::main()`：归一 + **白名单**（`run|write|publish|check|selftest`），
   其余打 usage 返 rc2；不再有任何「不认识的词 = 发布」的路径。
3. `scripts/ceo_live_usage.py::selftest()` 加三条出生站腿（真跑 `main()`，把 `run` 与 `selftest`
   都换成哨兵，`finally` 复原）：
   - `--nonsense` → rc2 + 打印 usage + 哨兵未被调用；
   - `--selftest` → 走到测试，**不走写手**；
   - 裸调用 → 仍然是发布路径（不许把默认重定向掉）。

## 验证（都是实跑，不是自述）

| 命令 | 结果 |
|---|---|
| `python scripts/bench_cmdty_impact_funding.py --selftest` | `SELFTEST OK: 16 legs` rc0 |
| `python scripts/bench_cmdty_impact_funding.py check` | `CHECK OK: 2 arm(s), verdict=COSTS_WERE_NEVER_THE_GAP` rc0 |
| `python scripts/ceo_live_usage.py --bogus` | usage 一行，**rc2，零写盘** |
| `python scripts/ceo_live_usage.py --selftest` | `selftest: ALL PASS`（含三条新腿）rc0 |
| `python scripts/ceo_live_usage.py check` | `OK -- the page is at least as new as the answer book` rc0 |
| `python Tools/s6_chain_bmc.py --only=smoke_negcontrol_vacuity` | `1/1 rc0` 0.2s |

## 顺带落下的两件事（同一批脏树与同一个空位）

- `Tools/s6_chain_bmc.py`：`bench_cmdty_impact_funding` 与 `smoke_negcontrol_vacuity` 各一腿
  （前者=r1282 孤儿面接线：面被答案簿引用却无人再 derive；后者排在 `ceo_page_answer_book`
  之后，因为它同时读页和簿）。两条 check 都会说 `STALE`，所以 run 只在真漂移的趟被付费。
- 页在 07:01 被重画后，`smoke_negcontrol_vacuity` 的判词从 `VACUOUS_AND_FIX_SPEAKS` 翻成
  `PUBLISHED_CONTROLS_SPEAK`（两条负控真的走到谓词了）——r2312 那两条「negative control: []」
  红项的病根就是**页比簿老一趟**，不是谓词坏。面已按 STALE 契约重出。

## 没做（如实记）

- 全量冒烟在这一批改动**之前**就已启动（06:58），所以它的结果不覆盖本轮的 CLI 改动；
  本轮的覆盖证据是上表的单点实跑 + `--selftest` 腿。全量复跑留到下一窗（票面：r2313 尾）。
- `Bigmoney-LoopWatchdog` 的 S4U 仍未转（InteractiveToken），r2311 起 carried，需一次提权窗。
