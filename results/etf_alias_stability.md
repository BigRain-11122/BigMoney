# 异名同篮：把判词放到前几个年度窗上重问一遍

证据 cutoff `2026-12-04`（盘口 session 2026-12-04）。今日窗 2025-11-25..2026-12-04（250 个交易日）。

## 一句话

这张盘口有 882 对异名同篮；把同样两道门放到前 4 个年度窗上重问一遍，每窗只留下（T-1y 57.4%、T-2y 56.3%、T-3y 57.9%、T-4y 52.1%），能数到的 560 对里 161 对每窗都过（28.7%），399 对被某一窗拒过（日级 36 对 / 年级 385 对），322 对历史不够没法问——判词 WINDOW_LUCK。把每个历史窗当独立抽样，每窗 56.4% 的通过率下这些对应该活下来 150.0 对，实测 161 对——所以这不是「某些对不稳」而是这道年级线落在刀口上。过 0.50pp 物质线的 5 组一共 7,446 元的选择成本，其中每一对都过所有窗的只有 0 元。

## 逐窗读数

| 窗 | 区间 | 屏幕内票数 | 可数对数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T | 2025-11-25..2026-12-04 | 603 | — | — | — | — | — | — |
| T-1y | 2024-11-14..2025-11-24 | 445 | — | — | — | — | — | — |
| T-2y | 2023-11-02..2024-11-13 | 371 | — | — | — | — | — | — |
| T-3y | 2022-10-24..2023-11-01 | 296 | — | — | — | — | — | — |
| T-4y | 2021-10-13..2022-10-21 | 230 | — | — | — | — | — | — |

（今日窗一行只报屏幕规模；重问结果即下表。）

| 历史窗 | 可数 | 判同篮 | 日级拒 | 年级拒 | 无史 | 通过率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T-1y | 559 | 321 | 5 | 233 | 323 | 57.4% |
| T-2y | 410 | 231 | 18 | 161 | 472 | 56.3% |
| T-3y | 325 | 188 | 11 | 126 | 557 | 57.9% |
| T-4y | 236 | 123 | 12 | 101 | 646 | 52.1% |

**判词：WINDOW_LUCK**（今日接受 882 对；能数到 560 对，其中每窗都过 161 对＝28.7%，被拒 399 对，历史不够 322 对）。

## 同一个通过率，不同的考试次数

只有一年历史可问的对只需过一次门，有四年历史的对要过四次。把两者算进同一个百分比，读起来就像「四分之三的对不稳」。

| 有几个历史窗可数 | 对数 | 每窗都过 | 通过率 |
| ---: | ---: | ---: | ---: |
| 1 | 142 | 47 | 33.1% |
| 2 | 89 | 23 | 25.8% |
| 3 | 106 | 26 | 24.5% |
| 4 | 223 | 65 | 29.1% |

每个历史窗单独看，通过率 56.4%；把每窗当独立抽样，这些对里应该活下来 150.0 对，实测 161 对。

## 过物质线的族，按「每一对是否每窗都过」分

| 族 | 成员数 | 一手最贵比最便宜 | 对数 | 每窗都过 |
| --- | ---: | ---: | ---: | ---: |
| 稀有金属/稀有金属ETF | 2 | 4,818 | 1 | 0（有翻转） |
| 国泰标普/标普ETF | 2 | 781 | 1 | 0（有翻转） |
| 中概互联/互联中概 | 2 | 759 | 1 | 0（有翻转） |
| 日经225ETF/日经ETF | 2 | 548 | 1 | 0（有翻转） |
| 恒生红利ETF/港股红利 | 2 | 540 | 1 | 0（有翻转） |

物质线以上合计 **7,446 元**；其中每一对都过所有窗的只有 **0 元**。

## 限制（照面内 caveats，一条不改写）

- the earlier windows re-ask the SAME two gates of the SAME two tickers; a pair that holds in all of them is stable in price behaviour, not certified as the same asset
- earlier windows carry membership only: premiums exist for one session on this board, so no earlier money number is published (a prior-year cost would be invented)
- the screen is today's: a ticker that only began trading two years ago drops out of the earlier windows by name and is counted as not measurable, never as a hold
- the drift line is still the census's chosen 1.0 pp; this face measures whether the verdicts move, not whether the line is the right one
- windows are disjoint and exactly 250 sessions; the panel's own holiday calendar decides what a session is
