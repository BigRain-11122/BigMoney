# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-25`（盘口 session 2026-12-18）。今日窗 2025-12-16..2026-12-25（250 个交易日）。

## 一句话

这张盘口有 764 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 58.6%、T-2y 59.4%、T-3y 62.7%、T-4y 57.9%），能数到的 572 对里 198 对每窗都过（34.6%），374 对被某一窗拒过（日级 16 对 / 年级 372 对），192 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 59.5% 的通过率下这些对应该活下来 209.0 对，实测 198 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 3 组一共 3,831 元的选择成本，其中每一对都过所有窗的只有 588 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-12-16..2026-12-25 | 535 | — | — | — | — | — | — |
| T-1y | 2024-12-05..2025-12-15 | 408 | — | — | — | — | — | — |
| T-2y | 2023-11-23..2024-12-04 | 340 | — | — | — | — | — | — |
| T-3y | 2022-11-14..2023-11-22 | 274 | — | — | — | — | — | — |
| T-4y | 2021-11-03..2022-11-11 | 209 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 572 | 335 | 1 | 236 | 192 | 58.6% |
| T-2y | 320 | 190 | 3 | 127 | 444 | 59.4% |
| T-3y | 255 | 160 | 4 | 91 | 509 | 62.7% |
| T-4y | 190 | 110 | 8 | 72 | 574 | 57.9% |

**判词：WINDOW_LUCK**（今日接受 764 对；能数到 572 对，其中每窗都过 198 对＝34.6%，被拒 374 对，历史不够 192 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 246 | 108 | 43.9% |
| 2 | 66 | 20 | 30.3% |
| 3 | 81 | 22 | 27.2% |
| 4 | 179 | 48 | 26.8% |

每个历史窗单独看，通过率 59.5%；把每窗当独立抽样，这些对里应该活下来 209.0 对，实测 198 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 日经225ETF/日经ETF | 2 | 1,934 | 1 | 0（有翻转） |
| 中概互联/互联中概 | 2 | 1,309 | 1 | 0（有翻转） |
| HK消费/港股通消费ETF | 2 | 588 | 1 | 1 |

物质线以上合计 **3,831 元**；其中每一对都过所有窗的只有 **588 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
