# 我们发布的面，有几个说得出自己数的是哪一天

面：`results/results_face_dating_census.json` · 脚本：`scripts/results_face_dating_census.py`

r2296 只审了块看板上十条 `file_fresh` 探针，发现五条判的是文件钟不是数据日。本条问的是这个洞有多大：
`results/` 下每一个**已发布**的面（顶层 `*.json`，去掉 `_` 开头的轮内草稿），在文件顶上有没有印「这数是哪天」和「这文件是哪天写的」。
两个戳不是同一个测量——年龄能靠 `touch` 修，数据日不能（r2296）——所以这里不合并、不折算，四格并排印。

<!-- RESULTS-FACE-DATING-CENSUS:BEGIN -->

## 一句话

1432 张面里，**697 张（48.7%）说得出自己数的是哪一天**；571 张（39.9%）在顶上印了写作时间戳（其中 406 张同时印了数据日，165 张只有时间戳）；**570 张两个都没有**。

## 四格

| 格 | 含义 | 张数 |
|---|---|---|
| BOTH | 数据日 + 写作时间戳都有 | 406 |
| DATA_DAY_ONLY | 只有数据日 | 291 |
| STAMP_ONLY | 只有写作时间戳（年龄不等于数据日） | 165 |
| NEITHER | 两个都没有 | 570 |
| UNREADABLE / NOT_OBJECT | 读不开 / 顶层不是对象 | 0 |

## 数据日到底写在哪个键上

| 键 | 用它印数据日的面 |
|---|---|
| `evidence_cutoff` | 643 |
| `asof` | 18 |
| `data_cutoff` | 11 |
| `cutoff` | 9 |
| `as_of` | 8 |
| `session` | 5 |
| `panel_cutoff` | 2 |
| `last_bar` | 1 |

## 读法

- 一张 `STAMP_ONLY` 的面**不是错的**：常量面、判决面可以没有数据日。但凡是「数字会随行情推进而变」的面，`STAMP_ONLY` 就意味着读者只能猜它读的是哪一天的盘——而这个猜法在周末必然说谎（r2296：C1 滞后 0 session 却红）。
- `NEITHER` 是最贵的一格：连写作时间都没有，任何新鲜度检查都只能靠文件 mtime，也就是靠「有没有人碰过这个文件」。
- 本面只量「有没有印」，**不判**印得对不对；`DATA_DAY_ONLY` 也照样可能是印错的日子（见 r1788/E685 族）。

<!-- RESULTS-FACE-DATING-CENSUS:END -->

`generated 2026-11-30T00:37:58+08:00` · 范围：`results/*.json, top-level only, excluding _* scratch and this face`
