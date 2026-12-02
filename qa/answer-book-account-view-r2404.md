# r2404 · 答案簿把「carry 口径」与「持有账户口径」并印在卡上

## 要解决的问题

答案簿里 `basis_timing_size` / `basis_timing_perm` 两行判词是 GO / SIGNIFICANT，headline 印 `净年化 10.25%`。
这 10.25% 是**价差对自己名义**的 carry，而同一个冻结规则、同一批日子，按账户权益记只有 3.05%（补上
空仓那半的 GC001 利息 4.36%）。r2403 只在 CEO 页上做了桥接，答案簿 JSON 自身仍是裸 10.25%——
读答案簿的人（包括以后的会话）会把它当成一个 10%/年 的账户。

## 改了什么

`scripts/bench_verdict_book.py`

1. `basis_account_view(cid)`：只对 `BASIS_CARDS = (basis_timing_size, basis_timing_perm)` 生效，
   从两张已存在的面直接取数，**零重打**：
   - `results/basis_timing_frames/FRAMES.json` → `products[sym].carry_on_notional.geo_pp`（carry）、
     `products[sym].account.geo_pp`（账户）、`hedge_breakeven_pp[sym]`（对冲平衡价）
   - `results/basis_timing_cash/CASH.json` → `products[sym].timing.with_cash.ann_pct`（补现金腿）
   - 任一面读不到 / 半读 → 返回 `None`（半个桥是主张不是数字）
2. `build()` 把结果挂到行上 `account_view`（含两面字节摘要 + cutoff）。
3. `_input_stamps()` 把 `(card_id, frames_digest, cash_digest)` 并入漂移判据——上游面一动→`STALE`（付费重建），
   同输入数字不等才是 `CHECK FAILED`（r1850/r1934 词表合同）。
4. `render()` 新增「同一条规则的两种读法」块：按**面摘要去重**只印一次（两张卡读的是同一对读数，
   重复印会把一个测量读成两条证据，r1911 族），并写明截止日与两个来源路径。

## 验收

| 门 | 命令 | 结果 |
|---|---|---|
| 自检 | `python scripts\bench_verdict_book.py --check` | **49/49 PASS**（新增 5 腿：两面读数照抄 / 改 carry 视图跟着动（负控）/ 缺现金腿该列留空不印 0 / 半读 frames 不印 / 非本族卡不要视图 / frames 摘要移动=STALE） |
| 重建 | `python scripts\bench_verdict_book.py` | cards 102 · CANDIDATE=6 · EXHAUSTED=75 · missing evidence 0 · duplicates 0 |
| 复验 | `python scripts\bench_verdict_book.py --verify` | `OK re-derives byte-for-byte (modulo generated)` |
| 链腿 | `python Tools\s6_chain_bmc.py --only=bench_verdict_book 2404` | `chain: 1/1 rc0` |
| 页面未破 | `python scripts\ceo_live_usage.py selftest` | ALL PASS |

## 渲染实样（research/BENCH-VERDICT-BOOK.md）

```
## 同一条规则的两种读法

（basis_timing_perm、basis_timing_size 读的是同一对读数，本块只印一次；截止 2026-12-02）

- **IC**：carry 口径 +10.25%/年 vs 持有账户口径 +3.05%/年（空仓那半按 GC001 计息后 +4.36%）；对冲平衡价 7.20pp/年
- **IM**：carry 口径 +9.57%/年 vs 持有账户口径 +1.01%/年（空仓那半按 GC001 计息后 +1.79%）；对冲平衡价 8.57pp/年
```

## 未做（如实）

- 只覆盖基差族两张卡；其他族的 headline 本来就是账户口径，无需桥。
- 账户口径的 3.05%/1.01% 是**几何年化**（geo_pp），与 carry 同口径可比；不是逐日净值曲线。
- 本块不判断「该不该做」，只把两种读法摆在一行——判词仍是原卡的 GO/SIGNIFICANT。
