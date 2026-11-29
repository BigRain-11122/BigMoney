# QA — results face dating census (bm-c r2297)

面：`scripts/results_face_dating_census.py` → `results/results_face_dating_census.json` + `research/RESULTS_FACE_DATING_CENSUS.md`

## 问句（跑前冻结）

块看板的新鲜度判据里有十条 `file_fresh`，r2296 证了其中五条其实在问文件钟。本面问的不是那十条，而是这个洞的**规模**：
`results/` 下每一个已发布面（顶层 `*.json`，排除 `_` 开头的轮内草稿），在文件顶上有没有印「这数是哪一天」和「这文件是哪天写的」。

## 口径（三条，都是为了不把「没印」读成「错了」）

1. 只认**顶层**键：读者读文件头必须能看到；嵌套在 `meta` 里的日期不计（自检第 5 腿）。
2. 日期**必须能解析**：`generated: "yes"`、`cutoff: "latest"` 不算日期（自检第 4、10 腿）。
3. 两个戳**分格不合并**：数据日和写作时间戳各占一格，四格并排印（r2296：年龄能 touch 修，数据日不能）。

## 实弹读数（2026-11-30T00:37+08:00）

| 格 | 张数 |
|---|---|
| BOTH（数据日 + 写作戳） | 406 |
| DATA_DAY_ONLY（只有数据日） | 291 |
| STAMP_ONLY（只有写作戳） | 165 |
| NEITHER（两个都没有） | 570 |
| 合计已发布面 | 1432 |

说得出数据日的 = 406 + 291 = **697 张（48.7%）**；两个都没有的 = **570 张（39.9%）**。
数据日键的词汇表：`evidence_cutoff` 643、`asof` 18、`data_cutoff` 11、`cutoff` 9、`as_of` 8、`session` 5、`panel_cutoff` 2、`last_bar` 1。

## 验证

- `--selftest` **13/13 PASS**：四格各一腿、嵌套不计、顶层非对象、坏 JSON、`_` 前缀排除、8 位整数日期、越界年份拒收、百分比界、**负控**（给一张面补数据日必须翻格）、`--check` 在面集移动时报 **STALE rc3** 而不是把脚本判错。
- 实跑 `run` rc0；`check` rc0（同数复算一致：`OK faces=1432`）。
- 自捕一处（交付前修掉）：首版页面把「406 + 165 = 571」写成「只有写作时间戳」——「只有」与「含 BOTH」是两句话，已改成「571 张印了写作戳（其中 406 同时印了数据日，165 只有时间戳）」。

## 本面不回答什么

- 不判印得对不对：`DATA_DAY_ONLY` 也可能印错日（r1788/E685 族）。
- 不判哪些面「应当」有数据日：常量面、判决面可以合法地只有时间戳。
- 不改任何共享面（`Tools/s6_chain_bmc.py`、`smoke_test.py`、块看板判据、CEO 页）：本轮同仓另有宿主在写共享面（`results/_repo_write_contention.bm-c.json` rc=3），按 r1907/r1927 只落新增文件面。
