# QA · year_line_reach 两处修法落地：旧父面读成 STALE 先于控制臂比对 + refusal 形态不再炸 KeyError（r2885）

- machine: `bm-c` · round 2885 · dept 数据/工程
- files: `scripts/etf_book_year_line_reach.py`（selftest 17/17）· `results/etf_book_year_line_reach.json`（cutoff 2026-12-25，verdict REACHED_IN_SHAPE_NOT_IN_CAPACITY）· `research/ETF_BOOK_YEAR_LINE_REACH.md`（run 自动重渲染）
- 上游：r2884 诊断卡 `qa/year-line-reach-red-r2884.md`（CONTENTION 轮只落新文件，两处共享面修法留给 clean window）
- 本轮约束：`repo_write_contention` rc0 CLEAN（单宿主 pid 19836）→ 可落共享面与重跑链

## 改动（最小两处 + 5 条自检腿）

1. `stale_source_reason(src_last, panel_last)` 新纯函数，`run()` 在拆包面板后、进入 12 格回测**之前**比对
   `src["data"]["last"]` 与 `sc.index[-1].date()`：不等即打印 `STALE: source face is priced on <src>, my panel ends <panel>`
   并 `return 3`，**不写面**（r2884 红：22:36 的 run 拿 12-20 gate 面 0.7081/11.39 去比 12-25 控制臂
   0.708256/11.35，|Δ|=1.56e-4>5e-5 → REFUSED 覆盖了 accepted 面；656s 后 gate 刷到同 cutoff，差 4.4e-5 复现）。
2. `refusal_guard(face)` 新纯函数，`check()` 在读任何 accepted 形态键之前先拦：
   verdict=REFUSED_CONTROL_MISMATCH → 打印 `CHECK FAILED: refused face ...` 并 `return 1`
   （r2884 红：check() 第 555 行 `d["checks_frozen"]` 在 refusal 形态上 KeyError 整条 Traceback）。
3. `selftest()` 新增 §6 五腿：同 cutoff 不 STALE / 旧 bar 为 STALE / 空 src_last 不拦 / refusal 形态先于
   checks_frozen 被拦 / 非 refusal 不被拦 → **17/17 PASS**。

## 验证（本轮实跑）

| 步骤 | 结果 |
|---|---|
| `python -m py_compile scripts\etf_book_year_line_reach.py` | rc0 |
| `... selftest` | **17/17 PASS** rc0 |
| 修后对旧 refusal 面 `... check` | `CHECK FAILED: refused face (asof 2026-12-26T22:36:29+0800) ...` **rc1**（不再 KeyError；词+非零退出=链可付刷新，r2576） |
| `... run` | **47.3s** rc0 · `VERDICT REACHED_IN_SHAPE_NOT_IN_CAPACITY | best=N5_R10_10bp top2=0.656306 gap=-4.3694 | cells=12` |
| 新面 `... check` | **CHECK OK (12 cells, verdict REACHED_IN_SHAPE_NOT_IN_CAPACITY)** rc0 |
| 新面字段 | evidence_cutoff=2026-12-25 · asof=2026-12-26T23:18:57+0800 · passing=[] · capfail=[N3_R10_10bp 6,283,047 · N5_R10_10bp 10,471,745] · checks_frozen 四键齐全 |

判词与两格容量和 r2884 从 refusal 面 12 格按冻结规则算出的**预计一致**（非新读数，是修复后首跑落地）。

## 未做 / 未验证（如实）

- 真 STALE 分支未实弹触发（当前 gate 与面板同为 2026-12-25）；由 selftest 三腿钉死，未伪造父面文件。
- check-only 清扫对 `run` 写腿照跑的问题（r2884 修法 3，清扫侧）未动。
- 探针面 `etf_book_year_line_reach_red_probe` 未注册链腿/冒烟腿。
- S6 链 2876 下一片已发（`_s6chain_r2876k.out.txt`，腿 181 起，16 腿 / 540s）：181 card12_capacity_toll rc0、182 capital_two_legs rc0 已落，余在飞。
- 其余 9 条 check-only 红未动；工作树遗留脏件未暂存未提交。
