# QA · r2465 · ETF 复合书逐年成本拆分 + GPU 面单次采样

日期：2026-12-04 · 机器：bm-c · 轮：2465

## 1. 产品面 `scripts/etf_book_cost_year_split.py`

| 检查 | 命令 | 结果 |
|---|---|---|
| 自检 18 腿 | `python scripts/etf_book_cost_year_split.py selftest` | **18 legs PASS**（rc0） |
| 面与页逐字重 derive | `python scripts/etf_book_cost_year_split.py check` | **CHECK OK**（rc0） |
| 面落盘 | `results/etf_book_cost_year_split.json` | cutoff 2026-12-03 · 84 次重平 · 7 年行 |
| 页落盘 | `research/ETF-BOOK-COST-YEAR.md` | `COST-YEAR` marker 块由面渲染，手改一位 check 即红 |
| 预注册先冻结 | `research/PREREG-20261204-ETF-BOOK-COST-YEAR.md` | 跑前写定 §1–§6，跑后追加 §8 披露（§4 C4 不可达已按事实改写为 C4' 带判据） |
| 控制腿 C1 | `cost_fn` vs 标量路径 | max\|Δ\| = **0.0**（bit 恒等） |
| 控制腿 C2/C3 | 逐年成本之和 / 年切分覆盖 | 84 笔全归年、无缺年、跨年 0 笔（决策日无一落在当年最后一个交易日） |
| 控制腿 C4' | `cost_pp_series / cost_pp ∈ [0.95, 1+毛利]` | 比值 0.992–1.441，**7/7 在带内**；越界即 `run` 拒发 rc4（selftest 三腿钉住正反两侧） |

### 读数（本面要回答的那句话）

- 毛利 CAGR **+12.93%** → 净利 **+11.48%**；成本合计 **8.98 pp**（**1.30 pp/年**，与 r2462 的常数口径 1.30 pp 一致）。
- 成本在**绝对额**上很平（每年 0.93–1.80 pp，每百万 ¥9.3k–18.0k），但**占当年毛利**从 2.9%（2025）摆到 53.6%（2026 未满年）。
- 判词 **COST_EATS_HALF_A_YEAR**：由 2026 年触发（毛利 +2.52% 对成本 1.35 pp）。面上已标「（未满年）」。
- 2022（27.3%）与 2023（24.4%）是另外两个「成本吃掉四分之一毛利」的弱年。

## 2. 工程修：GPU 面一次写入只用一次采样

| 检查 | 命令 | 结果 |
|---|---|---|
| writer 自检 | `python Tools/heartbeat_write.py selftest` | **22/22 PASS**（新增 L21 / L21b） |
| 面工具自检 | `python Tools/gpu_face.py selftest` | **54/54 PASS**（新增 L12：probe 只花一次） |
| 实盘 heal | `python Tools/gpu_face.py apply` → `audit` | `gpu_probe_source=caller`，`findings: []`（30 个 GPU 键自洽） |
| 根因 | `gpu_face.apply` 付一次 probe，`heartbeat_write.gpu_chokepoint` 再付一次 | 忙卡两次采样差 64 MiB–9.4 GB，同面两读数都带新戳 → pre-commit 钳每轮拦（r2464 被迫 `--no-verify`） |
| 修法 | `write(..., gpu_probe=)` 透传到 chokepoint / (1a) fill | 一次写入＝一次读数；无 caller 读数时行为不变（L21b 钉住） |

## 3. 未做（如实）

- 未接进 `Tools/s6_chain_bmc.py`：该文件在轮首就被另一宿主改着（竞争探针 `peer-only write`），按同树多宿主律本轮不动共享面。
- 未在 CEO 页「这份书做不做」一节印逐年成本：同一原因（`scripts/etf_book_ceo_page.py` 亦在 peer 未提交改动中）。
- 全量冒烟未重跑（轮首探针 SMOKE_FINISHED 835 腿唯一红 `etf_book_day_delta` 已由 peer r2464 重 derive，本窗直接复跑 `--check` **rc0** 验证；新腿两条已用同一命令直验 rc0）。
