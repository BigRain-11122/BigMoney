# QA — 容量地板书（r2566）

- 面：`scripts/etf_book_capacity_floor_book.py`
- 结果：`results/etf_book_capacity_floor_book.json`（顶层 `evidence_cutoff = 2026-12-04`）
- 研究卡：`research/ETF_BOOK_CAPACITY_FLOOR_BOOK.md`
- 机器：bm-c ｜ 轮：r2566 ｜ 时间：2026-12-07 11:0x

## 一、验证（重跑门，非自述）

| 命令 | 结果 |
|---|---|
| `python scripts\etf_book_capacity_floor_book.py --selftest` | `{"selftest":"PASS","legs":8,"fails":[]}` rc0 |
| `python scripts\etf_book_capacity_floor_book.py` | rc0（12 臂 + 2 拆解 + 1 恒等臂全跑通） |
| `python scripts\etf_book_capacity_floor_book.py --check` | `{"ok": true, "problems": [], "verdict": "CAPACITY_BOUGHT_AT_A_PRICE"}` rc0 |
| 引擎恒等 | floor=0 臂 vs `etf_walkforward_capacity.run_book`：1,677 bar `max_abs_dev = 0.0` |
| 回执恒等 | floor=0 臂 vs r2565 已公布：年化 0.1583 一致、平常日容量 1,262,545.39（容差 1e-3）→ `floor0_matches_r2565_receipt = true` |

## 二、自捕三枚（均已修，逐条留证）

**①「还没读数」被当成「拒绝持有」——身份腿当场抓住**

首版 `run_book_capped` 在「当期没有任何合格名字」时把仓位置空（`w = {}`）。这在合成面板的热身段（`hist < MIN_HIST`，全市场尚无读数）会**清空整本书**，而参考引擎在同样情况下是**保持原仓位不动**。第一次跑 `--selftest` 就报 `L1 turnover differs`——两条引擎的调仓流不一致。

- 病根：把「**没读数**」和「**有读数但没有一个清过地板**」当成同一件事。前者是数据缺口，后者才是规则拒绝。
- 正法：先看**不加地板**的合格集，`len(base) == 0` → 保持原仓位、不记交易（与参考引擎同语义）；`len(base) > 0` 且地板后不足 `n_hold` → 按实际选中的名字建仓、其余留现金、记交易。
- 留根：L1 现在同时断言曲线逐点**与调仓流水逐笔**相等，`floor=0` 的不动点被钉死。

**② 判据读「平常日」而账单最痛在「最差日」**

规则冻结时写的是「平常日容量清过规模门」，第一次跑完才看到 4 亿档**最差日只装 806 万（门的 40%）**。此时改判据口径就是事后挪线，所以：**判词仍按冻结的平常日读**，另把 `capacity_worst` / `worst_day_share_of_gate` 两列印进 `verdict` 块，并在 JSON `notes` 与研究卡里写明「这条规则把问题挪到了调仓最重的几天，没有解决它」。

**③「白送段」是看完第一格才起的名——已在 PREREG 里自认**

`free_band`（|Δ年化| ≤ 0.10pp）这条标注是第一轮网格跑完之后才写的。它只给一行起名、不参与任何判词，已在 `PREREG.post_hoc_label` 里显式写明「事后命名，引用前先读完整价格曲线，别当阈值用」。

## 三、8 条自检腿在钉什么

| 腿 | 钉的东西 |
|---|---|
| L1 | floor=0 与参考引擎**逐点 + 逐笔调仓**恒等（不动点） |
| L2 | 地板高到无人可选 → 全现金、净值恒 1.0、`cash_w = 1` |
| L3 | `cash_w == 1 − filled/n_hold`；`fill_profile` 与流水同源 |
| L4 | 同现金臂在「现金=0」时就是参考引擎 |
| L5 | 半仓必须等于独立复利 `prod(1 + 0.5·r)`（暴露口径自洽） |
| L6 | 加地板只能抬高测得容量，不能压低（方向腿） |
| L7 | 判词带边界双闭（0.85 / 0.60）+ 未清门时不得判「买到了」 |
| L8 | 拆解两腿相加 = 总差（残差 0） |

另有一条**运行后闸**（`--check`）：任一地板臂「现金 > 50% 却年化跑赢基准」即报 problem——那是「靠不持仓冒充选得准」的典型形状。本轮 **未触发**。

## 四、未验证（与研究卡同源，不重复展开）

一个面板/一个 cutoff/N5·N35×R20/8bp；地板 6 档未做连续曲线；容量为「20 日均额×1%」单点口径、未模拟冲击成本；「名字更大」与「换手更低」两半未拆；全部为点估计无区间；未测「按容量分档减仓」对照与「最差日清门」所需地板；票池幸存者偏差同族。
