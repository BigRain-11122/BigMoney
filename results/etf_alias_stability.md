# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-07`（盘口 session 2026-12-07）。今日窗 2025-11-26..2026-12-07（250 个交易日）。

## 一句话

这张盘口有 789 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 57.3%、T-2y 58.3%、T-3y 54.6%、T-4y 51.0%），能数到的 499 对里 143 对每窗都过（28.7%），356 对被某一窗拒过（日级 27 对 / 年级 346 对），290 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 56.0% 的通过率下这些对应该活下来 133.7 对，实测 143 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 2 组一共 1,645 元的选择成本，其中每一对都过所有窗的只有 0 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-26..2026-12-07 | 585 | — | — | — | — | — | — |
| T-1y | 2024-11-15..2025-11-25 | 440 | — | — | — | — | — | — |
| T-2y | 2023-11-03..2024-11-14 | 370 | — | — | — | — | — | — |
| T-3y | 2022-10-25..2023-11-02 | 296 | — | — | — | — | — | — |
| T-4y | 2021-10-14..2022-10-24 | 227 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 499 | 286 | 4 | 209 | 290 | 57.3% |
| T-2y | 362 | 211 | 13 | 138 | 427 | 58.3% |
| T-3y | 284 | 155 | 10 | 119 | 505 | 54.6% |
| T-4y | 206 | 105 | 9 | 92 | 583 | 51.0% |

**判词：WINDOW_LUCK**（今日接受 789 对；能数到 499 对，其中每窗都过 143 对＝28.7%，被拒 356 对，历史不够 290 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 129 | 46 | 35.7% |
| 2 | 83 | 27 | 32.5% |
| 3 | 92 | 21 | 22.8% |
| 4 | 195 | 49 | 25.1% |

每个历史窗单独看，通过率 56.0%；把每窗当独立抽样，这些对里应该活下来 133.7 对，实测 143 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 恒生ETF/港股通50ETF | 3 | 1,041 | 3 | 0（有翻转） |
| 信息安全ETF/嘉实信安 | 2 | 605 | 1 | 0（有翻转） |

物质线以上合计 **1,645 元**；其中每一对都过所有窗的只有 **0 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
