# 提腿器（smoke_leg_hoist）— r2626 bm-c

## 起因

2026-12-08 20:42 那张全量冒烟是 **881 腿 / 852 过 / 29 红 / 2 未验证**。29 红里
17 条在 `Tools/smoke_red_triage.py` 里回 `UNKNOWN`（没有登记命令），于是每轮开头
只能把同一张 20:42 的转录再读一遍，说不出「这三周里哪几条其实已经好了」。
r2625 的 `Tools/smoke_red_hoist_plan.py` 已经算出：17 条 UNKNOWN 里 14 条在
`scripts/smoke_inline_leg_map.py` 的判定下是 `ready`（不引用 `main()` 局部量），
即**块本身就是一段完整程序**。

本轮补上另一半：把一条腿的源码片段从 `smoke_test.py` 里提出来，只给它
`check` / `PATHS` / 标准库，跑完报它自己的判词。整张 883 腿的套件不再需要重跑。

## 做法

新文件 `Tools/smoke_leg_hoist.py`（纯新增，未改 `smoke_test.py` 一行）：

| 面 | 做法 |
|---|---|
| 取源 | 读最新 `results/_inline_leg_map*.json` 的 `spans`（1-based 闭区间），按顺序拼接**全部** span（一条腿可以有多段） |
| 去缩进 | `textwrap.dedent`（块在 `main()` 里是缩进的） |
| 收口 | 编译失败就往后长一行，最多 40 行；长不出来 = `EXTRACT_FAILED` rc3，**不跑半截语句** |
| 垫片 | `check` / `check_unsettled` / `check_contract` / `check_child_killed` / `_face_moved` / `PATHS`（`from config import PATHS`）+ `os/sys/json/re/io/time/glob/importlib/datetime`；`ROOT` 与 `scripts/` 入 `sys.path` |
| 三态 | `PASS`（腿自己说绿）/ `FAIL`（腿自己说红，detail 原样带出）/ `CHAINED`（detail 里的 `NameError` 点到的名字**在套件里有定义** → 它拖着 `main()` 的帮手，隔离跑不了，**这不是缺陷**） |

`CHAINED` 是这条腿的关键诚实面：r2625 的图把三条腿判成 `ready`，实测它们分别
拖 `_page_elsewhere_note` / `_ceo_page_view` / `_tk99`。把这种腿印成 FAIL，
下一轮就会去追一个不存在的缺陷（r1850 族）。

## 实测（2026-12-08 22:5x）

`python Tools\smoke_leg_hoist.py survey --json results\smoke_leg_survey.bm-c.json`
→ **14 腿：6 PASS / 5 FAIL / 3 CHAINED**，判词 `SOME_NOT_RE_ASKABLE`。

| 状态 | 腿 |
|---|---|
| PASS（20:42 之后已自愈） | the order sheet prints the floor's per-name cut · the two adjudications on the sheet read the same panel · the executable ticket decomposes its own headline · three faces of one book price one panel · the row the operator reads has a full-window number · the CEO page prices the whole book in one line |
| FAIL（真红，待修） | the book envelope says whose book it describes（series 12-07 vs book 12-08）· fleet: a lane that appended nothing still says whether it reaches the last session（日历允许的场次不是最后完成的场次）· the window grid's floor is the engine's（判词/仓位不能从已发布的行重算）· the expectation table's rows name the ruler（身份臂 3 条全部不复现）· the battle report carries the book it is about（书节缺 priced bar） |
| CHAINED（隔离不可复问） | the sleeve-gate answer survives a moved decision grid · the CEO page's sections each name the bar they were priced on · the sheet prints what the price did after a reading like today's |

**收益**：29 红里「说不清」的从 **17 条降到 3 条**；复问一条腿约 **0.3–3 秒**，
不再需要 25 分钟整张套件。

## 自检

`python Tools\smoke_leg_hoist.py selftest` → **9/9 PASS**：

1. 腿图非空；
2. r2625 那条 ready 腿在图上；
3. 提取出的块真的调 `check(`；
4. 提取从腿自己的第一行开始（注释或 `try`）；
5. 不存在的腿名必须抛 `KeyError`（**点名不等于通过**）；
6. `check` 垫片逐字段记录；
7. `check_unsettled` 以 `UNVERIFIED_SNAPSHOT_MOVED` 收口；
8. `_defined_in_suite('_tk99')` 为真（套件局部量认得出来）；
9. `_defined_in_suite('zzz_no_such_name_anywhere_1234')` 为假（编出来的名字不能同样豁免）。

## 未做（如实）

1. **没有接线**：`Tools/smoke_red_triage.py` 仍只认元组腿，本面是独立入口，
   下一轮的红项归因仍需人手跑 `survey`（接线是下一步，需改共享面）。
2. 5 条真红**一条没修**，只给出了判词和 detail。
3. 3 条 CHAINED 要提，得把 `_page_elsewhere_note` / `_ceo_page_view` / `_tk99`
   依赖的块一起提（或改成模块级函数），本轮没做。
4. 3 条 `NOT_IN_SUITE`（套件腿表里根本没有）本轮未碰。
5. 未重跑全量冒烟（采信 20:42:42 那张 881 腿 / 852 过 / 29 红 / 2 未验证）。
