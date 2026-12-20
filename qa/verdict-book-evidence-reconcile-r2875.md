# QA — 判决簿「缺证据的行」对账（r2875 · bm-c · CONTENTION add-only 轮）

- 日期：2026-12-20（r2875）
- 面：`scripts/bench_verdict_book_evidence_reconcile.py` → `results/bench_verdict_book_reconcile.json` + `research/BENCH-VERDICT-BOOK-EVIDENCE-RECONCILE.md`
- 性质：只读对账面。不改判决簿 / 队列 / 银行 / 共享面；只新增文件。
- 证据 cutoff：2026-12-20（旧簿 cutoff 2026-12-13）

## 问的是什么

盘上 `research/BENCH-VERDICT-BOOK.md`（generated 2026-12-13T16:09）的「缺证据的行」列了 8 个格，
说它们的 `results/bench_<id>.json` 不在盘上。r2873（银行答案指针）与 r2874（两格见证面）之后，
这 8 行到底还有几条是真的缺证据？

## 方法

- 复用 `bench_verdict_book.build` + `work_bank_supply_truth.build` 在内存中重算一份最新簿（不重抄 join）。
- 与盘上已发布薄逐卡、逐行对比；对每个被点名 missing 的卡：取重算后的答案路径、`os.path.exists`、摘要、判词、臂数。
- 判词规则开跑前写死在脚本顶部（五分支：`EVIDENCE_STILL_MISSING` / `PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE` / `BOOK_STALE_ONLY` / `BOOK_CURRENT` / `UNCLASSIFIED`）。
- 命令行只认 `run` / `check` / `selftest`，未知词 rc2 且先于任何写盘。

## 结果

判决 **PUBLISHED_BOOK_IS_STALE_EVIDENCE_IS_COMPLETE**

| 项 | 旧簿 | 重算 |
|---|---|---|
| 卡 | 54 | 54 |
| 行（按臂） | 118 | 124 |
| 缺证据 | **8** | **0** |
| 归还的答案面存在 | — | **8/8** |
| 变动卡 | — | 12（8 路径修复 + 2 缺臂补齐 + 4 摘要刷新） |

- 6 格由专用 `etf_book_*` / `etf_*` 面答完（路径已由 supply truth 指向，此前簿子把它们印成 `bench_<id>.json MISSING`）。
- 2 格（permit / premium）由 r2874 见证面落盘：证据字节读得到（digest 81faecf0 / aff3aff0），但队列格仍 blocked、判词列仍空 → 处置仍 UNKNOWN，等干净窗 settle。
- 4 张卡（astock_lowvol / cb_dual_low_reuse / idx_fut_basis_reuse / revalidate）证据字节在 12-13 后变过，摘要变、判词不变。
- `bench_verdict_book.py --verify` 此刻实测 **rc3 STALE**（source_digest 1b586e223256 → 386414115926）；链上 `bench_verdict_book` 腿在 i≈496，链停 167/581，尚未轮到。

## 验证

- `selftest` **12/12 PASS**（含：归还路径存在→STALE_EVIDENCE_IS_COMPLETE；fresh 仍缺→EVIDENCE_STILL_MISSING；无缺无变→BOOK_CURRENT；缺臂补齐→BOOK_STALE_ONLY/arms_split；归还路径不在盘→UNCLASSIFIED；drift STALE rc3；未知子命令 rc2 且面不被写；check 在缺面路径→rc3）。
- `run` rc0（写入 `results/bench_verdict_book_reconcile.json`）
- `check` rc0 `CHECK OK: reconcile re-derives from inputs (missing 8->0, reclaimed 8)`
- `python -m py_compile` rc0

## 自捕 / 读的时候注意

- 臂数：`execution_line_1pct_vs_5pct` 与 `factor_family_saturation` 旧簿各只印一行无臂行，重算后各 4 臂——这是旧的「结果路径错 → 整张面打不开 → 臂信息全丢」的次生损失，刷新后一并回来。
- 旧簿 `OTHER` 29 → 35（+6 来自两格各 +3 行臂）。
- 对账面自己不是判决：它只说「簿子过期了、证据都在」，不改任何一格的状态。

## 未做

- 刷新已发布判决簿（`research/BENCH-VERDICT-BOOK.md` + `results/bench_verdict_book.json`）——共享面，等无竞争窗一行命令。
- settle permit / premium 两格（共享面 `research/BENCH-QUEUE.json`）。
- 登记链腿 / 冒烟腿（共享面，等干净窗）。
