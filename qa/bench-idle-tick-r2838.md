# r2838 — 试验场执行器「在跑却永远红」：空转 tick 从不写状态面

dept: 工程 / 研究 ｜ 机: bm-c ｜ 面: `results/quant_block_board.json`（R2_bench_executor）＋ `results/minute_intraday_reversal_judgment.json`

## 判例一：R2_bench_executor 的假红

看板 13:44 报两块红，其中 `R2_bench_executor` 是新的（上一轮只有 G6_ingest）。红因不是执行器死了：

```
Bigmoney-StrategyBench   下次 13:54  上次运行 13:34  上次结果 0
results/bench/HUB-STATE.json   mtime 2026-12-12T13:21:55   (24.4h)
queue: 43 格 / 35 done / 8 blocked / 0 pending
```

任务每 20 分钟起一次、rc0 退出，但 `results/bench/HUB-STATE.json` 停在 24.4 小时前——因为
`bench_hub.py` 的 `run_parallel()` / `run_one()` 在「没有 pending 格」时**直接 return 0，不写状态面**。
于是队列一空，看板的 24h 新鲜度探针就必然变红，并且**红到有人手动跑一次写手为止**。

这与 r2475（「一条永远不说 STALE 的红，链永远治不好它」）同族，只是这次坏在**写手的空转门**上
（r2734 的第二实弹）：探针问的是「执行器有没有在 tick」，写手答的是「有没有格子跑」，两句话不是
一件事。

## 修法

```python
def idle_tick(reason, refill=None, path=None, log_ledger=True):
    """空转也是一次 tick：没活可干是合法结果，不是缺失的 tick。"""
```

- 两个 `NO_PENDING` 分支改为调 `idle_tick("NO_PENDING", got)`：写
  `{tick, cell: null, rc: 0, verdict: "IDLE", reason, idle: true, idle_ticks: n, last_cell}`。
- 台账（`results/bench/LEDGER.jsonl`）同时追加一行带 `"idle": true` 的记录——G1 的 48h 探针
  问的也是「tick 有没有发生」，空转行可被读者按 `idle` 过滤。
- `--selftest` 新增 4 腿（写在临时目录、`log_ledger=False`，不碰活面与台账）：
  idle 写面 / 不是格子跑 / 计数累加 / rc 契约。

## 判例二：镜像对账跑在两个样本上

`minute_intraday_reversal_judgment.py` 的 anti-fork 腿把「本次全量重算的反转臂」和
「已发布动量面的格子」相加取绝对值，容差 0.02bp。实测 gap = **0.070 bp**，自检 8/9 红。

不是算术分叉：已发布面冻结在 `evidence_cutoff 2026-12-02`，而分钟 feed 前向积累到了 12-09。
同一套加载器、同一套去均值，只是**多了三天的 bar**（r2758「复现门要跑在它要复现的那个样本集上」）。

修法：镜像腿按兄弟面自己的 `evidence_cutoff` 截断样本再重算（`mirror_check_by_block(by_block,
days_of, round_trip)`），面里印 `sample_cutoff`；判决本身仍用全量样本，**只把「对账」这条腿放回
它要复现的样本上**。

| 样本 | n | 反转毛利 | 镜像 gap |
| --- | --- | --- | --- |
| 全量 feed | 300 | +0.64 bp | 0.070 bp（红） |
| 发布样本 ≤2026-12-02 | 270 | +0.71 bp | 0.000 bp（绿） |

## 判例三：判决格没有写者

`bench_hub --selftest` 的「every cell declares a script」原本就是红的：`minute_intraday_reversal`
这一格有判决（`NO_EDGE_AFTER_COST`）、有结果件，却没有 `script` 字段——读者无法复现这条判决。
补上 `scripts/minute_intraday_reversal_judgment.py`（判据零放宽，只是把出处写回来）。

## 实证

- `bench_hub.py --selftest` **9/9 PASS** rc0（原 5 腿 + 新 4 腿）
- `minute_intraday_reversal_judgment.py --selftest` **9/9 PASS** rc0
- 面重 derive：`verdict=NO_EDGE_AFTER_COST cutoff=2026-12-10 mirror=True`，
  `mirror_check={pairs:42, missing:78, sample_cutoff:"2026-12-02", max_abs_gap_bp:0.0}`
- 实弹空转路径：`bench_hub.py --next` 跑掉一格 recurring（revalidate / ALL_HOLD / 82.6s），
  状态面推进到 `2026-12-13T13:51:22`
- `block_board --json` → **green 24 / red 1**（red 只剩 `G6_ingest` = 对端沉默、`auto_fix=null` 的合法红）

## 未做（如实）

- 未跑 `chain_contract_word_audit --deep`（317 条写手腿逐条实探，分钟级且会与在飞冒烟抢 I/O）；
  `n_permanent_red` 仍是当前读数，不是全量证明。
- 全量 964 腿冒烟在飞（`results/_smoke_r2838.out.txt`），本轮改动在其起跑之后。
