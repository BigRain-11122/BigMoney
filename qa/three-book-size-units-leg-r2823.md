# r2823 — three_book_size_units：STALE 退出码出生站修复 + 接上链腿

dept: 工程/研究 · machine: bm-c · 2026-12-12T18:4x+08:00

## 症状（本窗实测，不是推断）

```
python scripts/three_book_size_units.py check
STALE_PANEL: face cutoff 2026-12-08, live cutoff 2026-12-11 (chain will refresh)
RC=0   elapsed=59.9s
```

三件事同时成立：

1. 面停在 **2026-12-08**，而三本书的面板已经走到 **12-11**（落后 3 个交易 bar）。
2. `check` 打印了 `STALE_PANEL`，却 **`return 0`** —— `run_leg` 的付款条件是「stale 字样 **且** rc≠0」
   （r2766），所以哪怕表里声明了刷新也永远付不起。
3. 链上 **根本没有这条腿**（只被 `smoke_test.py` 的两条腿覆盖），于是没有任何执行体会去刷新它。

三点合起来的效果：冒烟的 `check` 腿在 12-08 → 12-11 这段一直是 **PASS**，读者看到的是一张有效的旧面。
这与 r2822 在它父亲 `three_book_size_tape` 上抓到的是**同一个病、晚一天的第二发**。

## 修复

1. `scripts/three_book_size_units.py::check()`：`STALE_PANEL` 分支 `return 0` → **`return 2`**
   （出生站修复，r2766/r2822 同法）。
2. 自检加第 13 腿：把 `globals()["derive"]` 换成只返回 `{"evidence_cutoff": "1999-01-01"}` 的假函数，
   断言 `check(quiet=True) == 2`。**不动盘上真面**（与 tape 的 L11 同构）。
3. `Tools/s6_chain_bmc.py`：`three_book_size_tape` 之后补
   `("three_book_size_units", [check], [run])` ——消费者必须排在它 import 的那把尺子之后。

## 证据

| 面 | 读数 |
| --- | --- |
| `units --selftest` | **16/16 PASS**（含新腿「面板推进时 check 以非零退出」`face=True rc=2`），55.9s |
| `units run` | rc0，写出 json/md/doc 三件；`THE_UNIT_SLIP_IS_A_LEVERAGE_SLIP` |
| `units check` | **rc0** `CHECK OK`（重推 60s 后逐项相同） |
| `s6_chain_bmc --selftest` | **20/20 PASS**，腿表唯一性/结构/`n_refresh=312` 全绿 |
| `run_leg` 咬合 | `_repairable = "stale" in text.lower() or "face missing"`；文字含 `STALE_PANEL` + rc2 → 付 refresh |
| 腿预算 | `DEFAULT_LEG_TIMEOUT = 900s`，本腿 check ~60s / run ~60s，不触顶 |

## 刷新后的读数（evidence_cutoff=2026-12-11）

- carry 票据：**¥131 → ¥789,969**（**6047×**），整数手两侧都是 **0**
- 业绩代价：CAGR **−0.05pp**、Sharpe **−0.0052**
- 仓位代价：平均杠杆 **+0.79 倍**（0.8047 → 1.5918）

一句话：这个单位错在业绩上只有一个零头，在仓位上接近翻倍——票据上的 ¥131 是尺子错，不是这本书不值钱。

## 未宣称 / 风险

- 新链腿**还没在真实链跑里点过火**：r2822 的全链（573 腿）在 18:17 起跑时表里没有这条腿，本轮为它补上，
  判决归下一次链跑（`--only=three_book_size_units` 亦可在空闲窗单跑验证）。
- 冒烟的 `units check` 腿从此在**面落后时会红**，直到链把刷新付掉。这是 r2822 给 tape 做过的同一个取舍：
  宁可让冒烟红，也不要让一张旧面冒充绿的。
- 两腿（tape ~54s + units ~60s）每轮固定花掉约 2 分钟链时；廉价戳守卫仍未做（见下轮指针）。
