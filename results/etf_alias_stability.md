# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-01`（盘口 session 2026-12-01）。今日窗 2025-11-20..2026-12-01（250 个交易日）。

## 一句话

这张盘口有 818 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 60.0%、T-2y 58.1%、T-3y 57.3%、T-4y 55.9%），能数到的 514 对里 148 对每窗都过（28.8%），366 对被某一窗拒过（日级 33 对 / 年级 354 对），304 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 58.3% 的通过率下这些对应该活下来 144.3 对，实测 148 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 5 组一共 3,479 元的选择成本，其中每一对都过所有窗的只有 0 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-20..2026-12-01 | 596 | — | — | — | — | — | — |
| T-1y | 2024-11-11..2025-11-19 | 445 | — | — | — | — | — | — |
| T-2y | 2023-10-30..2024-11-08 | 369 | — | — | — | — | — | — |
| T-3y | 2022-10-19..2023-10-27 | 295 | — | — | — | — | — | — |
| T-4y | 2021-10-08..2022-10-18 | 226 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 513 | 308 | 6 | 199 | 305 | 60.0% |
| T-2y | 382 | 222 | 19 | 141 | 436 | 58.1% |
| T-3y | 307 | 176 | 12 | 119 | 511 | 57.3% |
| T-4y | 213 | 119 | 8 | 86 | 605 | 55.9% |

**判词：WINDOW_LUCK**（今日接受 818 对；能数到 514 对，其中每窗都过 148 对＝28.8%，被拒 366 对，历史不够 304 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 124 | 46 | 37.1% |
| 2 | 80 | 27 | 33.8% |
| 3 | 109 | 25 | 22.9% |
| 4 | 201 | 50 | 24.9% |

每个历史窗单独看，通过率 58.3%；把每窗当独立抽样，这些对里应该活下来 144.3 对，实测 148 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 中概互联/互联中概 | 2 | 916 | 1 | 0（有翻转） |
| 港股央企红利ETF景顺/港股通红利ETF | 2 | 762 | 1 | 0（有翻转） |
| 国泰标普/标普ETF | 2 | 708 | 1 | 0（有翻转） |
| 新能源/新能源ETF | 2 | 569 | 1 | 0（有翻转） |
| 稀有金属/稀有金属ETF | 2 | 525 | 1 | 0（有翻转） |

物质线以上合计 **3,479 元**；其中每一对都过所有窗的只有 **0 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
