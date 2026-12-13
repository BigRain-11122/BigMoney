# QA · r2847 · 那条「不会说话」的腿，其实根本没有嘴

> 轮 r2847 · bm-c · dept:工程/研究 · 一道修（同族：r2766「读者面必须排在它的生产者之后」，r1934「自己的 cutoff 动了就喊 STALE」，r1581「face missing 也是可修复」，r2846 深扫的 30 条候选清单）

## 一句话

r2846 的深扫列出 **30 条「源码永不说 STALE」的写手腿**。对其中 `etf_book_k_gap` 逐行核，
它的缺陷**不是措辞**——链上这条腿的检查命令就是它自己的写者命令：

```python
("etf_book_k_gap",
 ["python", "scripts/etf_book_k_gap.py"],          # check == run
 ["python", "scripts/etf_book_k_gap.py"]),
```

一条只能靠**重写**来回答的腿，永远不可能说「我落后了」。静态词扫把它归进候选是对的，
但根因在链表，不在脚本的用词。全链 318 条写手腿里这种形态**只有 1 条**（同一解析器实测），
所以它既是唯一的真结构缺陷，也是最小可验证的修复面。

第二个缺陷在脚本里：`check()` 把两种完全不同的差异印成**同一个词** `CHECK_FAIL`——
票换了日子（输入动了，应该喊 STALE 让链付刷新）和面自相矛盾（同一 bar 数字不符，必须保持红，r1345 的陷阱）；
而无面分支打印 `CHECK_FAIL no face on disk`，链只认 `stale` / `face missing` 两个词（`s6_chain_bmc.run_leg`），
所以三种状态（换了日子 / 无面 / 真矛盾）全部落进「永不刷新」——这就是 r2522 那条「修补路径被写手自己的空转门挡住」的同族面。

## 修

`scripts/etf_book_k_gap.py`：

- 抽出 `_compare(fresh, old)`：`bar` 不同 → `STALE`（输入动了）；同 bar 数字/行不同 → `CHECK_FAIL`（面自相矛盾）。
- 无面分支改为 `NO_FACE_WORD = "STALE face missing: no face on disk for this ticket"`，同时带链要的两个词，rc 3。
- `check()` 只做分派；`run()` 不动（1s 确定性重算）。

`Tools/s6_chain_bmc.py`：该腿 check 命令改为 `["python","scripts/etf_book_k_gap.py","check"]`，
并把「has no separate check mode, so check and run are the same command」这条已过代的注释就地改写
（r2767：字段换过代，读注释的人还在按老语义读）。

## 证据（全部实弹）

| 项 | 读数 |
|---|---|
| 自检 | `selftest 20/20`（新增 L18 同 bar 数字不符=CHECK_FAIL / L19 票换日子=STALE / L20 无面词两词齐备） |
| 稳态 check | `CHECK_OK rows=5 total=54520.00` rc 0 |
| 链上单腿 | `s6_chain_bmc 2847 --only=etf_book_k_gap` → `0.1s CHECK_OK` rc 0 |
| STALE 负控 | 面 bar 改 12-10 → `STALE face is priced on bar '2026-12-10' but the ticket is on '2026-12-11'` rc 3 |
| 端到端刷新 | 同上旧面 → 链腿输出 `CHECK_OK ... +refresh(rc=0,0.1s)`，面 bar 回到 2026-12-11，**字节与负控前恒等** |
| 无面负控 | 面移走 → `STALE face missing: no face on disk for this ticket` rc 3；移回 → CHECK_OK rc 0 |

## 界面读数（为什么现在才看见）

- 盘面已经是 **bar 2026-12-11**，HEAD 里的发布面停在 **2026-12-10**：
  「check == run」意味着每次链过都在写盘，但 git 里看不到它落后——检查阶段从来不产出证据。
- 装 check 之后，这条腿第一次有了「落后」这个可读状态，并且链会为它付 1s 重建。

## 未做（如实）

- 另外 29 条候选腿本轮**未改**：它们各自有真 check（只是校验方式不说 stale 这词），
  是否需要同一道输入指纹门要逐条看它的 check 在读什么，归下一轮按消费面优先级排。
- 分离深扫 pid 113884（20:10:45 起，budget 3600s）在跑；本轮改了链表，它的结果才是修复后第一次全量重扫，
  采信归下一轮（r2845 同律：在飞扫加载的是改前模块）。
- 全链 580 腿本轮只跑 1 条定向腿。
