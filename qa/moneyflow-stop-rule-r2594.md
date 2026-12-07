# QA r2594 — moneyflow stop rule (bm-c)

**面**：`scripts/update_moneyflow.py::fuse_verdict()`（r2594 新增）+ 采集循环调用点
**问题**：旧闸 `CONN_STOP=3连续连接失败 → 判源关闭收手`。r2575 实测 `push2his` 五发一中（p≈0.20，拒绝 0.1–0.3s 返回、成功满载）。
工作中源出现三连拒的概率 = 1−0.8³ ≈ 51%，于是采集器约第 4 个请求就收手，面板 tail 停在 2026-11-20 至今。

**新规则**（`fuse_verdict(consec_fail, consec_conn, run_attempts, run_ok)`）：
- `run_ok == 0` 且 `run_attempts < 30` → 继续（证据不足，不准叫源关）
- `run_ok == 0` 且 `run_attempts ≥ 30` → 停（`conn`=全连接失败 / `fuse`=混合失败）
- `run_ok > 0`（本轮已读到行=源是开的）→ 只有连拒 ≥60（≈150s 纯拒绝）才停

**验证**（本窗实跑）：
- `python scripts/update_moneyflow.py selftest` → **29/29 PASS**（新增 S8b 8 条断言：旧规则的确切形态 `fuse_verdict(3,3,4,1) is None`、旧 FUSE_LIMIT 形态仍继续、59/60 边界、成功后再拒 60 停 `conn`、混合停 `fuse`、零成功 29 继续 / 30 停）
- 终止态派生改为 `fuse_stopped = (not conn_stopped) and stop_verdict=="fuse"`（旧式 `consec_fail>=FUSE_LIMIT` 会把继续中的运行印成 fuse-stopped）

**源现状（同窗三探针，全部 RemoteDisconnected）**：
1. `_fetch_rank_page_impl(1)` ×6 = **0/6 成功**
2. 三种参数形态（裸 / `ut=bd1d…` / `ut=b288…`+`_`，全 Chrome UA + Referer）= **全拒**
3. `fetch_one('000001'/'600519')`（daykline）= **全拒**；默认 opener（无 `ProxyHandler({})`、无 env 代理）= 同样拒

→ 结论：**今天这个源是硬拒（IP 级），不是抖动**；本条修的是「抖动时不要自己把自己关掉」的判据，源恢复后（30min 自愈闸）
采集器才会真正往前跑，而不是在第 4 个请求收手。禁把本条读成「面板已被补上」。
