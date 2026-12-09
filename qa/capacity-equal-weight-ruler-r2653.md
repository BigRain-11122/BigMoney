# QA — 容量尺改成等权（r2653 bm-c）

**判词 `CAPACITY_LIMITED`（adopted 书）· 地板参与率 6.156% · 证据 cutoff 2026-12-08**

## 一、本件交付什么

`scripts/etf_book_year_gate.py` 的一行算术 + 一条新字段：

1. `capacity_cny()` 从 `Σ 5% × ADV_i` 改成 `n × 5% × min(ADV)`；
2. `data.capacity_floor_participation_pct` = `floor / n / min(ADV)`，把 2000 万翻译成参与率。

r2645 已经量出这个文件里**两把尺子并存**：`decision` 块自 r1684 起就用 `adv_weakest`（最弱名字），
而诊断用的 `checks.C1_capacity` 还在把五个名字加总。同一份回执对同一个问题说了两种话，差值
2.003×（2026-12-08：和尺 32.5M / 等权尺 16.2M）。这不是测量误差，是**前提写反了**——头注自己写的是
「这本书等权持有五个名字」，等权下每名拿到 AUM/n，卡住的是最小的那一个。

## 二、验证（全部在本轮实跑）

| 腿 | 命令 | 结果 |
|---|---|---|
| 离线自检 | `python scripts/etf_book_year_gate.py selftest` | **18/18 PASS**（原 16 腿 + 2 条新负控） |
| 生成 | `... run` | rc0（51.7s），写 `results/etf_book_year_gate/YEAR-GATE.json` |
| 复检 | `... check` | **27/27 PASS**（rc0） |

新加的腿（都把两种尺子并排钉住）：

- `equal-weight capacity = n * 5% * min(ADV), not the sum` — A=1e8, B=2e8 → 必须等于 `2×0.05×1e8`；
- `the sum ruler would overstate an equal-weight book` — 断言 `capacity < Σ 5%·ADV − 1`，即和尺**必然**
  高估（负控：把实现改回 sum 这条就红）；
- `two equal names: min == both, so the ruler reduces to the sum` — 退化情形自洽（两名 ADV 相等时两把
  尺子同解），证明改动不是硬编码一个常数。

## 三、读数（同一批 live picks，2026-12-08）

| 量 | 值 |
|---|---:|
| 等权容量（新尺） | **16,244,555** |
| 地板 | 20,000,000 |
| `C1_capacity` | **False**（原 True） |
| 地板占最弱名字 ADV | **6.156%** |
| adopted 书判词 | `CAPACITY_LIMITED`（原 ADMIT，但仍过 decision 三读数为 ADMIT） |

6.156% 与 r2645 独立算出的 6.156% 逐位相同——两条路径（研究面读回执 / 本面重算面板）落到同一个数，
说明改动是口径修正不是数值漂移。容量差 241 元（16,244,555 vs 16,244,314）来自面板当日前进。

## 四、为什么不改 decision 块

`decision`（三可测读数：OOS Sharpe 1.7277 / CAGR 11.37% / 1M 镜影响 1.0% ADV）本来就用的最弱名字，
不需要动。本件只把**诊断面**拉回与它一致。adopted 书从 ADMIT 翻成 CAPACITY_LIMITED 是**容量门**的
结论，不是策略失效——两句话在回执里分开印着，读者不会把它们混成一句。

## 五、未验证（如实）

1. 只改诊断口径，未重跑下游 `etf_book_admission_gap` 之外依赖 C1 的面——下一轮由链自愈；
2. `capacity_floor_participation_pct` 只印地板占**今日最弱那一格**的比，不是每次调仓的最弱名（与
   r2645 的 honest bounds 同罪）；
3. 未跑 S6 全链（本轮 CONTENTION，peer 在跑），也未加 S6 腿——腿表由主执行体在链空闲时接。
