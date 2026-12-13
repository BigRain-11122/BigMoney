# r2837 — 一条「从不说 STALE」的腿被链审计点名（`etf_book_capacity_at_question`）

dept: 工程 / 研究 ｜ 机: bm-c ｜ 面: `results/etf_book_capacity_at_question.json`

## 判例

`chain_contract_word_audit`（r2835 建，审「活列是否还和自己的脚本一致」）在 12:20 的冒烟里报了一条
**PERMANENT_RED**：`etf_book_capacity_at_question` 的 `drift_words` 是空列表——它的 `check()`
**一个漂移词都没有**，所以它红的时候读者分不清「输入移动了」还是「数错了」。

实跑复现：

```
$ python scripts/etf_book_capacity_at_question.py check
CHECK FAILED upstream face cutoff 2026-12-11 != this face 2026-12-10
rc=1
```

上游面（`results/etf_book_idx.json` 的 `evidence_cutoff`）已经推进到 12-11，本面停在 12-10。
把它叫成 `CHECK FAILED`（缺陷）是错的：**输入换了日子，下面的行当然都不同**（r1934/r2475/r2766
同族第三实例）。链的 `run_leg` 只认「STALE 词 + 非零退出」当刷新信号，两者只给一个它也会刷新，
但人读的时候，这一行等于在喊「这本书算错了」。

## 修法

把判定拆成两把尺子（`_upstream_state()` 纯函数）：

| 情况 | 判词 | rc |
| --- | --- | --- |
| 上游 cutoff 移动 | `STALE upstream face cutoff A != this face B -- re-run` | 3 |
| 同一 cutoff、数字重算不上 | `CHECK FAILED ...` | 1 |
| 上游面缺席 | 不判（本面自己的读数仍可自洽） | — |

判据零放宽：同一 cutoff 下仍然要求 verdict / headroom 逐位复现，只有「上游换日子」这一条从
缺陷降级成陈旧。

## 自检

`--selftest` **16/16 PASS**，新增三腿：

- L14 上游移动 → 有话说（STALE，不是 CHECK FAILED）
- L15 同一根 bar → 无话说
- L16 上游缺席 → 不叫陈旧

## 实证

- `--selftest` 16/16 rc0
- `check` → `CHECK OK verdict=PARTICIPATION_CAP_BINDS_FIRST required_cap=1.6112% headroom=80.9x`
- `chain_contract_word_audit run` → `n_permanent_red 1 -> 0`，`n_candidates 32 -> 31`，
  判词从 `PERMANENT_REDS_PRESENT` 变 `STRUCTURAL_RISK_ONLY`
- 链 `--only` 四腿 4/4 rc0（`etf_book_capacity_at_question` / `etf_book_brake_sensitivity` /
  `etf_book_money_face_witness` / `chain_contract_word_audit`）
