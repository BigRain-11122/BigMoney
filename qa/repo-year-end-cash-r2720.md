# QA — 年末现金面 r2720

面：`scripts/repo_year_end_cash.py` → `results/repo_year_end_cash.json` + `research/REPO-YEAR-END-CASH.md`

## 闸

| 闸 | 结果 | 证据 |
|---|---|---|
| selftest | **15/15 PASS** rc0 | 年化→每日恒等（3.65% ⇒ 每日 0.01%）；窗口取十二月最后 N 个交易日；占款天数跨入一月；富十二月正溢价且钱为正；穷十二月负溢价（尺子不是单边）；覆盖不足年份被跳过并点名；无样本判 `NO_SAMPLE`；带外报价丢弃计数；重复日期拒收；1M×10pp×10 天 = 2,739.73 元恒等；check 三种状态（旧面 STALE rc0 / 超前 rc1 / 同 cutoff 字节变 rc1） |
| run | rc0 | 判词 `YEAR_END_PREMIUM_FADED_OR_UNRELIABLE`；cutoff **2026-12-09**；现金 598,306 元（源 `results/etf_book_rebalance_permission.json:cash_amount_cny`）；14 个完整年（2012-2026）＋2011 覆盖不足如实跳过；带外拒收 0 |
| check | rc0 | cutoff 与面板末同（2026-12-09）、GC001 sha 一致 → 输出待验 |
| 链腿 | **未接** | 本轮同宿主竞争探针 rc3（3 宿主存活、36 个共享面已被他宿主写过），按 r1907 只落新增文件面；接线归下一轮 |
| 冒烟腿 | **未接** | 同上 |

## 复跑

```
python scripts/repo_year_end_cash.py selftest   # 15/15
python scripts/repo_year_end_cash.py run        # rc0
python scripts/repo_year_end_cash.py check      # rc0
```

## 核心读数

- 近 6 个十二月最后 3 日平均溢价 **+1.25 pp**（5/6 为正），2016-2020 为 +2.81 pp、2011-2015 为 +2.08 pp → **衰减到历史一半以下**。
- 换成本书 598,306 元现金：2017 一次 +714 元；2024 +18 元、2025 +41 元、2026 在季 -17 元。
- 第二把尺子 GC007 同方向（2023 +1.04 → 2024 +0.22 → 2025 +0.43 → 2026 -0.15 pp）。

## 未完成项（如实）

- 未接 S6 链腿 / 冒烟腿（竞争律）。
- 面板末 12-09，而股票面板已到 12-10（两条独立采集腿），面本身 cutoff 与输入一致，无虚标。
