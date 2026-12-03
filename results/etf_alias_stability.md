# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-02`（盘口 session 2026-12-02）。今日窗 2025-11-21..2026-12-02（250 个交易日）。

## 一句话

这张盘口有 777 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 59.4%、T-2y 59.1%、T-3y 58.3%、T-4y 52.7%），能数到的 478 对里 142 对每窗都过（29.7%），336 对被某一窗拒过（日级 25 对 / 年级 329 对），299 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 58.1% 的通过率下这些对应该活下来 131.4 对，实测 142 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 2 组一共 1,722 元的选择成本，其中每一对都过所有窗的只有 556 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-21..2026-12-02 | 576 | — | — | — | — | — | — |
| T-1y | 2024-11-12..2025-11-20 | 428 | — | — | — | — | — | — |
| T-2y | 2023-10-31..2024-11-11 | 359 | — | — | — | — | — | — |
| T-3y | 2022-10-20..2023-10-30 | 287 | — | — | — | — | — | — |
| T-4y | 2021-10-11..2022-10-19 | 223 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 478 | 284 | 7 | 187 | 299 | 59.4% |
| T-2y | 362 | 214 | 11 | 137 | 415 | 59.1% |
| T-3y | 283 | 165 | 9 | 109 | 494 | 58.3% |
| T-4y | 201 | 106 | 6 | 89 | 576 | 52.7% |

**判词：WINDOW_LUCK**（今日接受 777 对；能数到 478 对，其中每窗都过 142 对＝29.7%，被拒 336 对，历史不够 299 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 108 | 42 | 38.9% |
| 2 | 83 | 23 | 27.7% |
| 3 | 98 | 24 | 24.5% |
| 4 | 189 | 53 | 28.0% |

每个历史窗单独看，通过率 58.1%；把每窗当独立抽样，这些对里应该活下来 131.4 对，实测 142 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 2000E/中证2000ETF | 2 | 1,166 | 1 | 0（有翻转） |
| 创业软件/创软件 | 2 | 556 | 1 | 1 |

物质线以上合计 **1,722 元**；其中每一对都过所有窗的只有 **556 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
