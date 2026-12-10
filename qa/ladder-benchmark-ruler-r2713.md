# QA — 容量梯子的年门 Y4：同一个市场年份表吗（r2713）

- 产品面：`scripts/etf_book_ladder_benchmark_ruler.py`
- 证据面：`results/etf_book_ladder_benchmark_ruler.json`
- 中文页：`research/ETF_BOOK_LADDER_BENCHMARK_RULER.md`
- 复用面：`scripts/etf_book_ladder_year_axis.py`（新增 `return_series` 参数，默认行为不变）
- 证据截止：2026-12-09（面板最后一根 bar）

## 判词

**THE_LADDER_Y4_SURVIVES_IN_EXCESS** — 目标档 rung 6（22,944,115 元、12 名）自己的年门读
CONDITIONAL（唯一未过项 `Y4_top2_share`，书绝对前两年份额 **76.11%**，top-2 年 = 2025+2024）；
把同一个冻结门套在同池等权上 168.37%、510300 上 597.21%（两者自己都判 REFUSE）；
扣掉基准后的超额份额：对等权 **95.21%**（top-2 = **2022+2023**）、对 300 **71.90%**（top-2 = 2025+2022）。
七个档位全部读 `Y4_SURVIVES_IN_EXCESS`。

**与 r2712 的对照是本轮的核心**：宽度书 N35_R20 的 Y4 是市场年份表（书 79.52%、超额 65.04%，
top-2 年与两条基准完全重合）；梯子书的 Y4 不是——它的超额集中在 2022+2023 两个基准大亏年
（等权 2022 -19.22 / 2023 -9.99；300 -21.65 / -11.40），量到的是**这本书的防守贡献**，
不是市场赚钱的那两年。同一个门、两种路，答案相反。

## 六关清单

| 关 | 判据 | 证据 | 结果 |
|---|---|---|---|
| 复现门 | 重推梯子必须逐档与发布面一致（ceiling 1 元内 + picks 相同） | `join.ok=true`、`compared=7`、`max_abs_ceiling_gap_cny=0.0` | PASS |
| 同一把尺子 | 三条年度面都走年门自己的行形状 `YG.year_rows` + `G.year_checks`，不另造判据；每档年门用 `LY.year_word` 在该档自身 ceiling 下读 | 档 0–5 = CAPACITY_LIMITED、档 6 = CONDITIONAL（与 r2704 同） | PASS |
| 执行口径同一 | 基准与书同一个资格筛、同 20 日调仓、同 COST=0.0010；单名基准同开盘价口径 | 基准读数与 r2712 逐位一致（1.6837 / 5.9721） | PASS |
| 非平凡 | 基准真的与书不同，不是同一条曲线换名字 | 2025 书 +44.18 vs 等权 +29.81；2022 书 -1.75 vs 等权 -19.22 | PASS |
| 判词可重算 | 落盘判词必须能从读数按预声明规则重算（含每档与总判词两级） | `check` 重算 7 档 + 总判词，`CHECK OK ... verdict=THE_LADDER_Y4_SURVIVES_IN_EXCESS` | PASS |
| 负分母诚实 | 份额 >100% 不当算错、也不当结论；合计 ≤0 记 None | 页面「读法三条」第 1 条；selftest L13 钉死 32.39/21.83=148% | PASS |

## 关键读数（目标档 rung 6 + 两条基准）

| 年 | 书 rung 6 | 同池等权 | 510300 | 超额（等权） | 超额（300） |
|---|---|---|---|---|---|
| 2020 | +6.10 | +31.16 | +24.83 | -25.06 | -18.73 |
| 2021 | +6.08 | +4.16 | -5.11 | +1.92 | +11.19 |
| 2022 | -1.75 | -19.22 | -21.65 | **+17.46** | **+19.90** |
| 2023 | +4.94 | -9.99 | -11.40 | **+14.93** | +16.35 |
| 2024 | +9.28 | +13.38 | +16.70 | -4.09 | -7.42 |
| 2025 | +44.18 | +29.81 | +18.83 | +14.37 | +25.35 |
| 2026* | +1.41 | -13.09 | -14.89 | +14.50 | +16.30 |
| **Y4 份额** | **76.11%** | 168.37% | 597.21% | **95.21%** | **71.90%** |
| 年门 | CONDITIONAL（Y4 红） | REFUSE | REFUSE | — | — |

\* 2026 只到 2026-12-09（部分年；年门按既有机制计入并标 `partial`）。

七档读数：ceiling 1.79M / 6.47M / 8.61M / 9.42M / 13.96M / 16.62M / 22.94M，书绝对 Y4
0.7576 → 0.7611，等权超额 0.9429 → 0.9521，**每一档都是 SURVIVES_IN_EXCESS**。
档 0–2 读数相同不是复制错误：被丢掉的腿在上一级书里本来就没被持有（r2702 的 held 计数），
那一档与上一档是同一本书。

## 判词与门的关系（不越权）

- 本面只回答「这个门在梯子上量到了什么」，**不改门、不提出替代口径**；改门要单独预注册；
- 超额口径同样不是“正确”的 Y4 —— 它只把「这本书选出来的钱落在哪两年」与「市场赚钱的两年」分开；
- 目标档的绝对 Y4 仍红，因此 r2704 的「梯子只有一项年检未过」判读不变；本面新增的是：
  那一项不是市场形状的假阳性，而是这本书自己把 alpha 记在 2022–2023 两个防守年上。

## 自捉与自证

1. **首跑判词错成 LADDER_NEVER_REACHES_THE_FLOOR**：`target_rung()` 读 `strict_ceiling_cny`，
   而 build() 的记录只写了 `ceiling_cny` → 22.9M 的梯子被读成「没有一档够到地板」。
   修法=两个键都读/都写，并加 selftest L4b 用 build 的记录形状钉死这个口径。
2. **读表自捉**：我肉眼把超额 top-2 当成 2025+2026（14.37/14.50），实际是 2022+2023
   （17.46/14.93）。`top2_face` 按带符号数值取最大两年；selftest L13 把「亏得最多的年份不会进
   top-2、分母含负年时份额可 >100%」钉死。
3. **L2 夹具算错**：超额面 15/19=78.9% > 70%，与断言矛盾；改成四年 15/23=65.2% 后腿转绿。
4. `etf_book_ladder_year_axis.py` 只新增 `return_series` 参数（默认 False，返回键 `series`），
   其 `selftest` 15/15 PASS、`check` CHECK OK 复跑通过 = 未破上轮面。

## 验证命令与结果

```
python scripts/etf_book_ladder_benchmark_ruler.py selftest   -> selftest 13/13 PASS
python scripts/etf_book_ladder_benchmark_ruler.py run        -> RUN OK ... elapsed=48.2s（join PASS，7 档）
python scripts/etf_book_ladder_benchmark_ruler.py check      -> CHECK OK ... verdict=THE_LADDER_Y4_SURVIVES_IN_EXCESS
python scripts/etf_book_ladder_benchmark_ruler.py render     -> wrote research/ETF_BOOK_LADDER_BENCHMARK_RULER.md (3,364 B)
python scripts/etf_book_ladder_year_axis.py selftest         -> 15/15 PASS
python scripts/etf_book_ladder_year_axis.py check            -> CHECK OK ... CONDITIONAL
python Tools/s6_chain_bmc.py --selftest                      -> 20/20 PASS（腿 536/536 unique）
python -m py_compile smoke_test.py Tools/s6_chain_bmc.py ... -> rc0
```

## 未做（如实记）

1. 基准曲线是读数尺，不是可执行替代品（等权换手只按 COST 扣摩擦，无容量约束）；
2. 2026 是部分年，门自己按既有机制处理（页面已标 *）；
3. 超额「集中」是否应被门视为缺陷，本轮不做判断（改门需预注册）；
4. 决策期数不在本面重复计数（沿用 r2704 面记录）；本面是同一段历史的重放，不是未来承诺。
