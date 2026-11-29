# C5 paper_recon 红线根因：R3 拿「早两分钟的副本」比「重写后的账本」

轮 r2295 · 机 bm-c · 2026-11-29 23:5x
证据件：`results/_r2295_paper_recon_r3_generation_gap.json`（探针 `scripts/paper_recon_generation_gap.py`，selftest 6/6）

## 一句话

块面 `C5_paper_recon` 报 `verdict=BREACH` 不是因为账面算错，而是因为 `results/strategy_scorecard.json`
在 `2026-11-28T22:18:07` 生成，六本纸账本在 `2026-11-28 22:20:08~14` 才被重写——**先写左手，再改右手**，
R3 腿把两者对着比，结构上必然不等。

## 证据

| 腿 | 结论 |
|---|---|
| L1 positions_value / L2 market_value / L3 unrealized / L4 cash+positions / L5 mark vs panel / L6 mark within cutoff | 六户全 `problems: []` |
| R1 export vs ledger / R2 export total | 全过（`rows_sum == summary == 5,900,505.17`） |
| **R3 scorecard vs ledger** | 五户不等，是唯一的问题来源 |

R3 五条（`results/paper_equity_recheck.json`）：

```
R3 COMPOSITE-CE-01  982830.47 vs 979634.08  (d +3196.39)
R3 COMPOSITE-CE-02  977953.38 vs 966466.47  (d +11486.91)
R3 DROUGHT-CE-01    994450.43 vs 988900.87  (d +5549.56)
R3 ENGULF-CE-01     988834.31 vs 977668.61  (d +11165.70)
R3 VOLATILITY-CE-01 990675.40 vs 987835.14  (d +2840.26)
```

时钟对照（探针实测）：

```
ledger last rewrite  2026-11-28 22:20:14   (results/paper_export/latest.json generated_from_state_updated)
ledger updated       2026-11-28 22:20:08   (results/paper/*_paper.json)
scorecard generated  2026-11-28T22:18:07   ← 比账本早 2 分 7 秒
paper_export         SAME_GENERATION_OR_LATER   ← 同代副本，R1/R2 全过
strategy_scorecard   BEHIND_LEDGER              ← 旧代副本，R3 全红
```

同一份账本、同一根 bar（cutoff 2026-11-27），只有写出了时点更早的那张脸对不上；写出时点更晚的
`paper_export` 逐户一致。这不是两本账，是两张不同代的复印件。

## 根因：判据问错了对象

`scripts/paper_equity_recheck.py::bar_copyable(generated, cutoff)` 只回答一个问题：
**「这张脸写的时候，这个 bar 收盘了吗（15:30）」**。

本轮：`generated = 2026-11-28 22:18` 晚于 `cutoff 2026-11-27 15:30` → 判 `True`（"能携带该 bar"）
→ 进 strict 分支 → 要求等于账本当下的数 → 不等 → BREACH。

但它真正该问的是第三句：**「这张脸写的时候，账本自己到这一代了吗」**。账本 `updated = 22:20:08`
晚于 `generated = 22:18:07`，答案是否——那一刻账本里还没有这一代数字。

这正是 r1788/E685 族「判据要对到产出那个数的那张面」的第四例，也是 r1861「面在动 ≠ 面算错」的同族：
红的是时刻，不是账。

## 一行修法（留给能改共享面的窗口）

`bar_copyable` 的第二参从「bar 收盘时刻」改为「账本可被复制的时刻」：

```python
copyable_at = max(bar_close(cutoff), parse(book["updated"]))
if gen < copyable_at:      # 改为走 STALE_BY_GENERATION 分支，不用再判 prev bar
```

配套两条：
1. `bar_copyable` 返回 False 时，先试上一 bar 精确复现（现有逻辑），**再**试「本代但不等于」的情形——
   后者不该算 BREACH，应记 `STALE_COPY_SAME_BAR_BUT_EARLIER_GENERATION` 并印两个时刻与差值。
2. 纸账本是**覆盖式重写**、不留代际，所以旧代数值不可复算：R3 无法自证「是副本旧」还是「账本改过」。
   建议账本 `updated` 与 `equity_cny` 同写 `generation_id`（哈希），读者面带上它，比较即变成一次等价性断言。

## 本轮没做什么，为什么

`Tools/repo_write_contention.py` 报 `CONTENTION rc=3`（本仓另有 2 个活跃 codely 宿主在写共享面：
ARBITER-BOARD / QUANT-BLOCK-BOARD / arbiter/* / cpu_fill/*）。按 r1907 同树多宿主律，
本轮**只落新增文件面**，不改 `scripts/paper_equity_recheck.py`、不重跑 S6 链、不改块面看板。
修法留档在此，等独占窗口一次落。

## 负控

`python scripts/paper_recon_generation_gap.py selftest` → 6/6 PASS，其中三条是对本判据的证伪腿：

- 读者戳早于账本重写 → `BEHIND_LEDGER`（正面）
- 读者戳晚于账本重写 → `SAME_GENERATION_OR_LATER`（反面：不许把所有不等都叫旧代）
- 两者相等 → 同代（边界：`>=` 不是 `>`）
- 无戳 → `UNREADABLE_STAMP`（不许把读不到当成绿）
