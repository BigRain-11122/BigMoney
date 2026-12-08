# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-08`（盘口 session 2026-12-08）。今日窗 2025-11-27..2026-12-08（250 个交易日）。

## 一句话

这张盘口有 736 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 61.9%、T-2y 53.9%、T-3y 54.9%、T-4y 55.1%），能数到的 472 对里 140 对每窗都过（29.7%），332 对被某一窗拒过（日级 30 对 / 年级 323 对），264 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 57.2% 的通过率下这些对应该活下来 128.3 对，实测 140 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 3 组一共 2,439 元的选择成本，其中每一对都过所有窗的只有 501 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-27..2026-12-08 | 551 | — | — | — | — | — | — |
| T-1y | 2024-11-18..2025-11-26 | 418 | — | — | — | — | — | — |
| T-2y | 2023-11-06..2024-11-15 | 352 | — | — | — | — | — | — |
| T-3y | 2022-10-26..2023-11-03 | 286 | — | — | — | — | — | — |
| T-4y | 2021-10-15..2022-10-25 | 216 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 470 | 291 | 4 | 175 | 266 | 61.9% |
| T-2y | 354 | 191 | 15 | 148 | 382 | 53.9% |
| T-3y | 275 | 151 | 9 | 115 | 461 | 54.9% |
| T-4y | 196 | 108 | 9 | 79 | 540 | 55.1% |

**判词：WINDOW_LUCK**（今日接受 736 对；能数到 472 对，其中每窗都过 140 对＝29.7%，被拒 332 对，历史不够 264 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 113 | 52 | 46.0% |
| 2 | 81 | 20 | 24.7% |
| 3 | 92 | 26 | 28.3% |
| 4 | 186 | 42 | 22.6% |

每个历史窗单独看，通过率 57.2%；把每窗当独立抽样，这些对里应该活下来 128.3 对，实测 140 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 日经225ETF/日经ETF | 2 | 993 | 1 | 0（有翻转） |
| 中概互联/互联中概 | 2 | 945 | 1 | 0（有翻转） |
| 港科ETF/港科技30/港科技TH | 3 | 501 | 3 | 3 |

物质线以上合计 **2,439 元**；其中每一对都过所有窗的只有 **501 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
