# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-09`（盘口 session 2026-12-09）。今日窗 2025-11-28..2026-12-09（250 个交易日）。

## 一句话

这张盘口有 615 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 60.9%、T-2y 57.7%、T-3y 55.1%、T-4y 61.9%），能数到的 399 对里 145 对每窗都过（36.3%），254 对被某一窗拒过（日级 12 对 / 年级 252 对），216 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 59.0% 的通过率下这些对应该活下来 122.2 对，实测 145 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 2 组一共 1,048 元的选择成本，其中每一对都过所有窗的只有 0 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-28..2026-12-09 | 491 | — | — | — | — | — | — |
| T-1y | 2024-11-19..2025-11-27 | 374 | — | — | — | — | — | — |
| T-2y | 2023-11-07..2024-11-18 | 315 | — | — | — | — | — | — |
| T-3y | 2022-10-27..2023-11-06 | 256 | — | — | — | — | — | — |
| T-4y | 2021-10-18..2022-10-26 | 195 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 399 | 243 | 1 | 155 | 216 | 60.9% |
| T-2y | 272 | 157 | 4 | 111 | 343 | 57.7% |
| T-3y | 225 | 124 | 5 | 96 | 390 | 55.1% |
| T-4y | 168 | 104 | 7 | 57 | 447 | 61.9% |

**判词：WINDOW_LUCK**（今日接受 615 对；能数到 399 对，其中每窗都过 145 对＝36.3%，被拒 254 对，历史不够 216 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 121 | 52 | 43.0% |
| 2 | 49 | 17 | 34.7% |
| 3 | 71 | 25 | 35.2% |
| 4 | 158 | 51 | 32.3% |

每个历史窗单独看，通过率 59.0%；把每窗当独立抽样，这些对里应该活下来 122.2 对，实测 145 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 生物药/生物药30 | 2 | 535 | 1 | 0（有翻转） |
| 日经225ETF/日经ETF | 2 | 513 | 1 | 0（有翻转） |

物质线以上合计 **1,048 元**；其中每一对都过所有窗的只有 **0 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
