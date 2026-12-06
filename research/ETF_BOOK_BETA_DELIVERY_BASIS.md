# 票面「实际交付 β」量在哪张面板上 —— 一把尺子，两个读数（r2543）

## 结论

票面菜单（TICKET-MENU）上有两组数：**四档 k**（要多少风险）和**「历史实际到手多少 β」**
（真正到手多少）。r2542 已经把 k 那一侧钉在可执行票的**修复面板**（`repair_flips`，2026-12-04
面板上 169 处单日报价翻转被摊平）。而「到手多少 β」这一列读的
`results/etf_book_beta_estimator_hitrate.json` **一直量在未修面板上**——于是同一张纸上两组数
用的是两把尺子，正是 r2386 点名的那类错。

同一批网格点、同一批前瞻窗、同一个（规则自己的 expanding）估计器，两次测量之差：

| 目标 β | H=60 原始 | H=60 修复 | 差 | H=250 原始 | H=250 修复 | 差 |
|---|---|---|---|---|---|---|
| 0.10 | 0.0793 | 0.0734 | **−0.60pp** | 0.0679 | 0.0640 | **−0.39pp** |
| 0.20 | 0.1586 | 0.1467 | **−1.19pp** | 0.1357 | 0.1280 | **−0.78pp** |
| 0.30 | 0.2380 | 0.2201 | **−1.79pp** | 0.2036 | 0.1919 | **−1.17pp** |
| 0.50 | 0.3480 | 0.3298 | **−1.82pp** | 0.2956 | 0.2856 | **−1.00pp** |

**每一档、每一个窗都偏高一档，且偏高的幅度随档位单调变大。** 方向也不偶然：一次报价翻转
是「没有价格支撑的隔夜跳变」，留在面板里会抬高书自身的实测 β、压低 k——即票面长期在卖比
它写的更少的风险。所以修复后的读数更难看，也更诚实。

## 这不是「又找一个数字」

三条已经确立的结论现在合起来才闭合：

1. r2537：换估计器救不了欠交（规则自己的估计器本来就最准，只是独立窗只有 2.72 个）。
2. r2538：换权限政策救不了（min 政策发的就是台面不持有的那本书的 k）。
3. r2542：菜单和票面差的 1.10pp 不是两本书，是两块面板。

r2543 补上是第 4 条：**「到手多少 β」这一列本身也是面板依赖的**。前三条都假设这一列是
基准——它其实和 k 一样需要同一个基。

## 修法（三层，都在面内）

1. **量在修复基上**：`etf_book_beta_estimator_hitrate.run()` 在 `etf_book_order.REPAIR_PANEL`
   为真时先 `repair_flips` 再量，并把 `panel_basis`（基名、修平数、为什么）随 JSON 落盘。
2. **check 认基**：`check` 除「面价 bar vs 面板 bar」外，再比面声明的基与
   `etf_book_order.REPAIR_PANEL` 推出的基——不一致就印 STALE（rc3），让链自己付刷新。
   没记录基的老面同样 STALE（不能因为「读不出来」就当它对）。
3. **页面印基**：`delivery_face` 把 `panel_basis` 带到页上，页面明写「面板基 repair_flips
   （修平 169 处）」；没有基的面印「口径存疑」，不默认同尺。

## 顺带修掉的两条结构性漏洞

- **这一列过去没有链腿**（`Tools/s6_chain_bmc.py` 里查无 `hitrate`）——一个给 CEO 页供数的
  生产者没人刷新，是 r2475「一条永远不说 STALE 的红」的形状。现挂三元组腿（check+run），
  `--only` 实测 **rc0 1.5s**。
- **这一列过去没有冒烟腿**——脚本自检腐烂无人知。现挂 exit-code contract 腿（两处列表同批）。

另：菜单面 `selftest` 的腿数原先是**手写常量 52**，本轮新增 3 腿后仍印「52/52」——已改为
按实际跑的 `chk` 计数（r1935 同族：自检的分母也是自检的一部分）。现 **58/58 PASS**。

## 面

| 件 | 路径 | 状态 |
|---|---|---|
| 修复基 + 基门 | `scripts/etf_book_beta_estimator_hitrate.py` | selftest **18/18** · check **CHECK_OK** |
| 页面印基 | `scripts/etf_book_beta_menu.py` | selftest **58/58** · check **CHECK OK** |
| 链腿 | `Tools/s6_chain_bmc.py` | `--only` rc0 1.5s · 框架 `--selftest` **20/20** |
| 冒烟腿 | `smoke_test.py` | exit-code contract ×2 |
| 结果 | `results/etf_book_beta_estimator_hitrate.json` | +`panel_basis` |
| 页面 | `docs/live_book/TICKET-MENU-2026-12-04.md` | 第 41 行「面板基」 |

## 仍未解决的

- 交付面独立窗只有 **2.72** 个（H=250），点估计可以报，定论不可以。等历史加长。
- 欠交的根因仍在书本身（β 0.44→0.27）。真要交付 β0.20，只剩放开 floor 或换非债重的书——
  CEO 决策面。
- `etf_book_beta_estimator_spread.py` 与 `etf_book_beta_reachability.py` 两块面同样读原始
  面板，数值可能有同向偏差，**未复核前不宣称与修复基一致**。→ **已复核（r2545）**：两块面
  均已搬到 `repair_flips` 基并自带 `panel_basis` + 基门（无基/异基一律 STALE rc3），见
  `research/ETF_BOOK_BETA_ESTIMATOR_SPREAD.md` §三/§六 与 `research/ETF_BOOK_BETA_REACHABILITY.md` §面板基。

探索性研究，非投资建议，不入台账，+0 marks。
