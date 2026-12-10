# QA — 滚动 24 个月超额形状（r2714）

面：`scripts/etf_book_rolling_excess_shape.py`
证据面：`results/etf_book_rolling_excess_shape.json`
中文页：`research/ETF_BOOK_ROLLING_EXCESS_SHAPE.md`
判词：**WIDTH_IS_EDGE_LADDER_IS_NOT**

## 通过项

| 项 | 判据 | 实测 |
|---|---|---|
| 自检 | `selftest` 全绿 | **14/14 PASS** |
| 重建 | `run` rc0 | rc0（51.5s，面板+两本书重建） |
| 复现门·宽度 | N35_R20 发布精度一致（tol 0.005） | cagr 0.129→0.1289（漂移 0.0001）、夏普 0.903→0.903（0.0） |
| 复现门·梯子 | 逐档 ceiling（1 元）+ picks 一致 | 7 档全过，ceiling 差 **0.0 元** |
| 自证 | `check` 重算判词与窗口指标一致 | `CHECK OK verdict=WIDTH_IS_EDGE_LADDER_IS_NOT` rc0 |
| 中文页 | `render` rc0 | 5,389 bytes |
| 证据截止 | 面内 `evidence_cutoff` | 2026-12-09（面板最后 bar） |

## 规则钉死（预声明，禁看结果改线）

- 窗口 504 bar（≈24 个月），步长 21 bar；`MIN_WINDOWS=8`。
- `ARM_EDGE_THROUGHOUT` = 正窗口 ≥70%、中位 >0，**且每个不重叠两年段都为正**（r2605）。
- `ARM_IS_A_GIFT` = 正窗口 <50% 且最好 5% 窗口占合计 ≥50%（仅当合计 >1.0pp 才读）。
- 横向词含两个降级词 `WIDTH_IS_EDGE_LADDER_IS_NOT` / `LADDER_IS_EDGE_WIDTH_IS_NOT`
  ——只在一臂滚动为正但不重叠段不全正时使用。
- 自检 L14 钉死降级：`3/3 → EDGE`、`2/3 → MIXED`、不给不重叠段时保留滚动语义。

## 已知限制（如实记）

1. 57 个滚动窗口高度重叠，不是 57 份独立证据；不重叠两年段只有 3 段，
   页内第五节单独印出（宽度 3/3、梯子 2/3）。
2. 窗口超额之和与年度超额之和不是同一把尺（重叠窗口重复计同一段 bar），
   本面只用窗口内的相对占比，不做跨口径相加。
3. 基准（同池等权 / 510300）是读数尺，不是可执行替代品（无容量约束）。
4. 2026 为部分年（面板止于 2026-12-09）。
5. 滚动读数只描述已发生的历史，不构成对未来的预测。

## 竞争态声明

开轮竞争探针 rc=3 CONTENTION（另有 2 个交互宿主活跃）：本轮按 r1907 只落地
**新增文件面**，未改 S6 链腿表/冒烟腿表/共享页，未重跑 S6 链。
