# QA — r2736 / etf_book_phase_first_year

面：`scripts/etf_book_phase_first_year.py`
产物：`results/etf_book_phase_first_year.json`、`research/ETF_BOOK_PHASE_FIRST_YEAR.md`
证据截止：2026-12-10（组合面板最后一根 bar）

## 1. 问的是什么

r2576（`ETF-BOOK-PHASE-GATE-SIDES`）把「相位门把全体一致印成说不清」这件事量了，
但在第七节留了一个没答的问题：

> 2020-01 这个起跑窗，是不是边界伪影？

三本书的第一年都从 2020 年 1 月开始，而五个相位的起点不同（0/5/10/15/20 bar），
于是每个相位的「首年」都是被不同长度截断的一段窗口，却按整年计进 Y4 的 top-2 份额。
r2576 注意到两本书唯一过线的相位都落在 2020 年头两周，怀疑书还没成形。
本面把这份怀疑变成两次测量，而不是一场争论。

## 2. 预注册规则（先写规则，后看数）

| 读法 | 定义 |
|---|---|
| published | 相位门今天的年度表（日历年，首年被各自起点截断） |
| anniversary | 从各相位起点算 12 个月为一年——没有任何日历截断 |
| drop_first | 首年整年拿掉（敏感性，不是建议；它也会拿掉 2020-01-01 相位的完整一年） |

判词只看两个整年口径（published vs anniversary）：

| 词 | 判据 |
|---|---|
| FAILS_ON_BOTH_YEAR_CONVENTIONS | 两个整年口径下五个相位全部越线 |
| MIXED_ON_BOTH_YEAR_CONVENTIONS | 两个整年口径都是混合 |
| PASSES_ON_BOTH_YEAR_CONVENTIONS | 两个整年口径下五个相位全部过线 |
| YEAR_CONVENTION_DECIDES | 两个整年口径不一致（首年窗口确实在左右判词） |
| INCOMPLETE_READINGS | 有相位年度和不为正，top-2 无定义 |

面级词：`FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT`（所有书都不换结论）/
`FIRST_YEAR_WINDOW_IS_THE_ARTIFACT`（至少一本换结论）。

`drop_first` 只作骑手（rider）报告，不参与判词——它会丢掉一个真年份。

## 3. 复现门（r1850 家法：先证明自己是那张已发布的表）

每个相位的 published top-2 必须落在相位门收据 `results/etf_book_phase_gate.json`
的同相位读数上（收据印 4 位小数，容差 5e-05）。实测最大偏差：

| 书 | 最大偏差 | 门 |
|---|---|---|
| nobond_vt08_adopted | 3.90e-05 | PASS |
| nobond_base | 5.00e-05 | PASS |
| nobond_vt08_floor_050 | 4.60e-05 | PASS |

口径一律 import：`candidate_year_gate_phases.arm`（引擎）、`etf_book_year_gate.yearly_returns`
（年度表）、`candidate_year_gate.TOP2_SHARE_MAX`（70% 线）、`etf_book_scale_floor.nobond_universe`
（面板）。零重实现、零自造阈值。

## 4. 读数

| 书 | published | anniversary | drop_first | 判词 |
|---|---|---|---|---|
| nobond_vt08_adopted | ALL_FAIL（0/5 过） | ALL_FAIL（0/5 过） | ALL_FAIL | FAILS_ON_BOTH_YEAR_CONVENTIONS |
| nobond_base | MIXED（1/5 过） | MIXED（2/5 过） | ALL_FAIL | MIXED_ON_BOTH_YEAR_CONVENTIONS |
| nobond_vt08_floor_050 | MIXED（1/5 过） | MIXED（1/5 过） | ALL_FAIL | MIXED_ON_BOTH_YEAR_CONVENTIONS |

面级判词：**FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT**——去掉日历截断，三本书的结论都不换。

## 5. 为什么不是首年的错：每一年都在动

同一段磁带、同一本书，调仓网格平移一周，**每个日历年的收益都会移动**（pp）：

| 书 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | >10pp |
|---|---|---|---|---|---|---|---|---|
| adopted | 11.3 | 7.2 | 14.9 | 11.5 | 19.4 | 20.8 | 7.3 | 5/7 |
| base | 16.1 | 4.7 | 20.6 | 17.7 | 32.0 | 28.1 | 15.6 | 6/7 |
| floor_050 | 9.4 | 6.5 | 15.4 | 11.5 | 21.2 | 20.2 | 7.5 | 4/7 |

首年的相位差（11.3 / 16.1 / 9.4pp）**不是最宽的一年**（三本书都读
`FIRST_YEAR_IS_TYPICAL`）。所以「首年是伪影」这个假设不成立：不是首年特别坏，
是每一年都跟着调仓日历走。这也是为什么把 `drop_first` 当建议是错的——它只是把
一个真年份拿掉，让 top-2 份额的分母变小，读数反而更糟（多本 >100%）。

## 6. 这条读数怎么用（与 r2576 的接口）

- 对 adopted 这本书：两种整年口径都是 5/5 越线，按 r2576 的直接判据
  （线在不在相位区间里）读 **REFUSE**，而不是「等更多数据」。
- 对 base/floor：两种整年口径都是混合（线落在相位区间内），这是「尺子分不出」，
  不是「数据不够」——换整年口径不换结论，换相位才换。
- 本面**不改**任何门、线、收据；年门与相位门的冻结规则原样在役；
  供给日历仍按冻结规则读相位门。要动判词是另一个决定。

## 7. 自证

- `--selftest`：**33/33 PASS**（top-2 数学、drop_first、周年块、缺口守卫、判词分层、
  复现容差、合成翻面负控）。
- `run` rc0（15 次引擎跑，~65s），写 JSON + 中文页。
- `--check` rc0：`CHECK OK verdict=FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT
  worst_drift=0.000000000 cutoff=2026-12-10`（重跑引擎、与发布面逐相位比对）。
- 链腿：`Tools/s6_chain_bmc.py` 新增 `phase_first_year`（check+run，紧跟
  `phase_gate_write` 之后）；链自检 20/20 PASS。
- 冒烟腿：`the year gate's verdict survives removing the calendar truncation`
  （`--check`，跑在 rebal=10 腿之后）。

## 8. 诚实限制

1. 五个相位只跨一个 20-bar 调仓块（0/5/10/15/20 bar），高度相关；
   「一致」的信息量比五个独立样本低。
2. 周年块像日历年一样在年界处断开，链条不是严格可乘的——这是门自己的口径。
3. 最后一个周年块是部分年（2026 只到面板截点），按门的口径计入。
4. `drop_first` 是敏感性，不是建议。
5. 五个相位不是五个未来；这里量的是同一段磁带的路径依赖，不是预测。
6. 年度和不为正时 top-2 份额没有定义，读作 INCOMPLETE 而不是硬凑一个数。
