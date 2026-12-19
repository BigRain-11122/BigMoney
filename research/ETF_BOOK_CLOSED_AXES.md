# 选股腿的地板：每一条轴都推到头了（2026-12-11）

**把 座数、成对去相关选股、对冲排名自身倾斜 各推到头，选股腿的地板从 8.84pp 最窄只到 **6.99pp**（30 座）（座数 6.99pp；成对去相关选股 7.03pp；对冲排名自身倾斜 7.92pp）——**没有一条路把 5.0pp 以下拿到手**。最快那条要付 3.21pp 年化。按这格自己的尺子，把 8.84pp 压到 5.0pp 要 5,262 根 bar（现 1,682 根）——这条路要再攒 3,580 根。**

| 轴 | 基线 | 最窄 | 挪动 | 代价 | 判词 | 出处（cutoff） |
|---|---|---|---|---|---|---|
| 座数（2~30 座全扫） | 8.84pp | 6.99pp | +1.85pp | 年化让掉 +3.21pp | SEAT_TARGET_NOT_REACHED | results/etf_book_seat_mde.json（2026-12-11） |
| 成对去相关选股 | 8.82pp | 7.03pp | +1.79pp | 年化让掉 +4.20pp | CORR_MOVES_FLOOR | results/etf_book_corr_select.json（2026-12-01） |
| 对冲排名自身倾斜 | 8.82pp | 7.92pp | +0.90pp | 让掉的 alpha +1.65pp | TILT_NOT_THE_AXIS | results/etf_book_tilt_neutral.json（2026-12-01） |
| 历史宽度（名册 vs 深度） | — | — | — | — | NAMES_AND_DEPTH_OPPOSE | results/etf_book_era_roster.json（2026-12-01） |

## 这张面的边界

- 每个数来自测它的那张面，本面只搬不重算；cutoff 印在旁边。
- 名册那一条没有单一地板读数：「名字涨、深度跌」是它自己的判词，硬塞一个 pp 数就是本面替它发明量尺。
- bar 数来自尺子面 5 座那行自带的 `bars_needed_for_target`，不是本面用 SE 反推的。
