# r2902c · 冒烟 964/967 的 3 条红：空闲机 0.0% CPU 是读数 + grid_floor 的 check 会重写面

日期：2026-12-27 19:50–20:10（bm-c）

## 起点：r2902c 冒烟（967 腿 / 964 过 / 3 红，@19:57:07）
本轮开场 `smoke_reuse_probe` 报 SMOKE_RUNNING（pid 6240，19:33:16 起的 r2902c），等待并采信：
- `product: mem_cpu_face canonical CPU/RAM face (exit-code contract)` × 2 条：`exit=1 | selftest 7/8`
- `product: the witness counts the independent voices behind one money field`：`STALE: 1 input face(s) written after this one (newest=etf_book_grid_floor.json)`

（17:40/18:10/18:50/19:20 四个循环窗都被 25 分钟静默击杀，本轮接手同一轮号 2902；它们留下的 QA 卡
`qa/r2902-smoke-reds-healed-witness-after-writers.md`、3 处脚本修与链 `--only` 切片本轮逐件复核后认领。）

## 病根与修法
1. **空闲机的 0.0% CPU 被当成缺读数**（`Tools/mem_cpu_face.py`）——自检腿 `probe returns three finite numbers`
   要求三个量都 `> 0`，而 `psutil.cpu_percent(interval=0.4)` 在空转机器上真实返回 `0.0`（r1850 族：零是读数不是缺）。
   正法：有限性检查 + `0 <= cpu_load_pct <= 100` 与 RAM `> 0`；新增腿 `an idle host's 0.0% CPU is a reading, not missing`
   钉住 `fields_from({"cpu_load_pct": 0.0, ...})` 写出 12 别名且 audit 零分歧。→ **selftest 9/9 PASS**。
2. **`etf_book_grid_floor.py` 的 `build()` 每次调用都重写面与页**——冒烟的 `check` 腿（smoke_test.py 第 3887 行）
   因此把 `results/etf_book_grid_floor.json` 重写一遍（实测 mtime 19:38:11 即冒烟跑到那腿的时点），
   排在后面的 witness 腿按 mtime 排序就此必判 STALE（19:27→19:38 实锚；与 r2902 已修的 preflight
   「check 会写盘」同族第二例）。正法：拆 `build()` 纯计算 / `publish(face)` 只在 `run` 调，`check` 只读；
   新增自检腿 `check(no write)` 比对 mtime+sha256。→ **selftest 22/22 PASS**；`check` 前后 mtime 不变；
   witness 重跑 `CHECK OK verdict=SAME_BAR_MONEY_FIELDS_AGREE rows=12 divergences=0 witnessed=6 sole=6`，
   再跑一次 grid_floor check 后 witness 仍绿。

## 复核认领（死窗 r2902 留下的绿面）
- `scripts/etf_book_preflight.py`：`check` 走 `check_published()` 只读（mtime 比对不变），selftest **19/19**，`check OK: WARN_PASS rc=0 as published`。
- `scripts/book_pair_years.py`：`year_ends` 按交易所日历判 partial，selftest **25/25**，`check` rc0 `DIVERSIFICATION_CUSHIONS_CB_DOWN_YEARS`（7 年 · cutoff 2026-12-25）。
- `smoke_test.py`：witness 腿已移到腿表末尾，`py_compile` rc0。
- 死窗链切片合计 37+6+8+2+3+2 腿全部 rc0（admit_cost_ladder… / cut_order_gap… / ceo_live_usage… / day_delta… / kallow+witness）。

## 复验与在飞
- 新全量冒烟 **r2902d**：`pythonw Tools/run_smoke_detached.py results/_smoke_r2902d.out.txt` 20:02:41 分离启动（pid 18220），下轮 S1 采信。
- 守卫：pool_dualrun ZERO-DRIFT（751 · streak 51）｜compute_audit rc0 FLAG:pool_starvation,supply_floor（calendar）｜py_watermark rc0 insufficient_history n=1｜attrition CLEAN（4 账本）。

## 留账
- 链序病未修：三条独立尺（腿 19–21）仍在票据写手（腿 204/287）之前，换票即落后一根 bar。
- `研究/ETF-BOOK-GRID-FLOOR.md` 的页内 `generated` 不随 run 变化时 check 仍只读；本轮未动其 selftest 的页面写回段（临时写后原样恢复）。
