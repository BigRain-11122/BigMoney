# r2861 · capacity_ladder 的 check 装上 bar + pin 双尺（r2860 留的「只在自己冻结的 bar 上复算」缺陷）

日期：2026-12-20 · 机 bm-c · 部门：工程 / 研究
上游线索：r2860 轮报「`capacity_ladder` 的 check 只在自己冻结的 bar 上复算、没有新鲜度尺（盘面已到 12-18 仍报 CHECK OK），记待下轮」

## 缺陷

`scripts/etf_book_capacity_ladder.py` 的 `check()` 只把自己的 `evidence_cutoff` 当 bar
传给 `S.ceilings_for` 逐级复算；面板走到下一根 bar 后，face 仍读旧 cuttoff 一样报
`CHECK OK`。它也没有 `inputs_digest`，所以上游脚本/输入面被动过它也看不见
（r1311/r1850 族；r2857–r2860 已给 22 张面装的共享 `face_input_gate` 它没接）。

## 本轮改动

`scripts/etf_book_capacity_ladder.py`：
1. `import face_input_gate as FIG`，声明 `INPUTS` = 它实际 import 的代码栈：
   `etf_book_binding_leg_swap.py`、`etf_book_thin_day_census.py`、
   `etf_book_order_capacity_gate.py`、`etf_book_production.py`、
   `etf_composite_pf.py`、`etf_robust_pf.py`、`etf_equity_alpha.py`、
   `exchange_calendar_audit.py`（`FIG.pins` 自动再加自己脚本）。
2. `run()` 写面时记 `inputs_digest = FIG.pins(INPUTS, script=__file__)`。
3. `check()` 首行 `FIG.stale_reasons(p, INPUTS, script=__file__)`，非空即
   `CHECK STALE: ...` 并 `return 3`；面不存在先报 `CHECK FAILED` rc1。原有算术复算保留。
4. selftest +4 条腿（L11 / L11b / L11c / L11d）：同 bar+同 pin 当前、旧 bar STALE、
   无 pin `NO_INPUT_FINGERPRINT`、pin 被改 STALE。合计 **15/15 PASS**。

下游链：`etf_book_ladder_year_axis.py` 的 `INPUTS` 含 `results/etf_book_capacity_ladder.json`
与 `scripts/etf_book_capacity_ladder.py`，所以重导 ladder 后它判 STALE（实测 rc3 两处
pin moved），本轮一并重跑它（52.1s）。

## 验证

* 改后、重导前旧面负控：`python scripts/etf_book_capacity_ladder.py check` →
  `CHECK STALE: NO_INPUT_FINGERPRINT ...` **rc3**（未重导前旧面没有 pin）。
* `run` 重导：`rungs=8 verdict=HELD_LEGS_ARE_NOT_WHERE_CAPACITY_STOPS stop=max_rungs
  elapsed=65.2s`；`evidence_cutoff=2026-12-18`（面板当前 bar）；读数与 r2860 逐项一致
  （diff 仅 `generated`/`elapsed_sec` + 新增 `inputs_digest`，39 行新增含注释）。
* `check` → `CHECK OK rungs=8 ceiling 1,792,252 -> 8,374,704 verdict=HELD_LEGS_ARE_NOT_WHERE_CAPACITY_STOPS` rc0。
* 下游 `etf_book_ladder_year_axis.py check` 在重导前实测 `CHECK STALE: ... moved` rc3；
  `run` 重导后再 `check` → `CHECK OK rungs=9 target_rung=None verdict=LADDER_NEVER_REACHES_THE_FLOOR` rc0。
* S6 链定向两腿：`--round 2861 --only=etf_book_capacity_ladder` rc0（1.6s）；
  `--round 2861 --only=etf_book_ladder_year_axis` rc0（1.1s）。
* `attrition_ledger_guard scan` CLEAN（4 账本）。

## 未做（如实）

* 全量 S6 链（580+ 腿）未跑，只跑了触及的两条定向腿；冒烟未重跑（沿用 12-13 14:09:13
  的 965/965）。
* 其余各自有陈旧检测但未接 `face_input_gate` 的面不在本轮范围。
