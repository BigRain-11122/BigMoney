# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-03`（盘口 session 2026-12-03）。今日窗 2025-11-24..2026-12-03（250 个交易日）。

## 一句话

这张盘口有 766 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 58.6%、T-2y 58.2%、T-3y 55.7%、T-4y 52.2%），能数到的 482 对里 147 对每窗都过（30.5%），335 对被某一窗拒过（日级 29 对 / 年级 326 对），284 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 56.9% 的通过率下这些对应该活下来 130.4 对，实测 147 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 3 组一共 1,832 元的选择成本，其中每一对都过所有窗的只有 0 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-24..2026-12-03 | 548 | — | — | — | — | — | — |
| T-1y | 2024-11-13..2025-11-21 | 412 | — | — | — | — | — | — |
| T-2y | 2023-11-01..2024-11-12 | 349 | — | — | — | — | — | — |
| T-3y | 2022-10-21..2023-10-31 | 278 | — | — | — | — | — | — |
| T-4y | 2021-10-12..2022-10-20 | 217 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 481 | 282 | 5 | 194 | 285 | 58.6% |
| T-2y | 354 | 206 | 14 | 134 | 412 | 58.2% |
| T-3y | 282 | 157 | 11 | 114 | 484 | 55.7% |
| T-4y | 205 | 107 | 9 | 89 | 561 | 52.2% |

**判词：WINDOW_LUCK**（今日接受 766 对；能数到 482 对，其中每窗都过 147 对＝30.5%，被拒 335 对，历史不够 284 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 121 | 48 | 39.7% |
| 2 | 75 | 23 | 30.7% |
| 3 | 93 | 24 | 25.8% |
| 4 | 193 | 52 | 26.9% |

每个历史窗单独看，通过率 56.9%；把每窗当独立抽样，这些对里应该活下来 130.4 对，实测 147 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 日经225ETF/日经ETF | 2 | 782 | 1 | 0（有翻转） |
| 国泰标普/标普ETF | 2 | 544 | 1 | 0（有翻转） |
| 恒生红利ETF/港股红利 | 2 | 506 | 1 | 0（有翻转） |

物质线以上合计 **1,832 元**；其中每一对都过所有窗的只有 **0 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
