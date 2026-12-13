# QA — 死面退役就绪判定（r2850 bm-c）

**问题**：r2848 把 29 条「永不说 STALE」的候选腿分成 16 条 `SILENT_STALE_RISK` 与
13 条 `FACE_NO_READER`，并暗示后者可以退役。它的读者判定只扫 `scripts/Tools/monitor/qa`，
自己在「未做」里写明：①读者判定=文本提及不是数据流证明；②13 条死面未判可否退役。

**本轮换尺子**：不问「有没有代码提到这个面」，问「有没有人碰过这个面里**独特的数字或键**」。

## 判据（四档，各带一个可证伪的负控）

| verdict | 判据 | retire |
|---|---|---|
| `CONSUMED` | 存在一个**全仓 ≤3 个文件**含有的词（长尾浮点 / 非元键 / 长字符串），且出现在非外观核对件里 | KEEP |
| `RING_ONLY` | 有上述命中，但消费者全是**本批其它死面**的产物（面/脚本/研究卡） | BREAK_RING_THEN_RETIRE |
| `MENTIONED` | 只有面路径/文件名被提及 | EDIT_REFS_THEN_RETIRE |
| `UNJUDGEABLE` | 所有词都命中但都在 >3 个文件里（共享词汇），或面里没有可辨识词 | NEEDS_MANUAL_READER_CHECK |
| `ORPHAN` | 零命中 | RETIRE_READY |

四道闸，每道都由一个自检腿钉死：

1. **L1/L2 词的选择**：元键（`face`/`script`/`evidence_cutoff`…）不进指纹；浮点只认
   `repr` 长度 ≥10 的长尾（`0.43714285714285715`），`6.9` 这种百分比不算。
2. **L8 稀有度门 `DF_MAX=3`**：一个词若在 5 个文件里出现，它是词汇不是读数——
   必须判 `UNJUDGEABLE`，不许判 `CONSUMED`，也不许判 `ORPHAN`（r2818：不能判要有自己的词）。
3. **L3/L5 路径提及 ≠ 消费**：`docs/INDEX.md` 写一行文件名不算读；`smoke_test.py` 这类
   外观核对件即使读面也不算消费者。
4. **L9 互读环**：两条死面互相引用对方的键，是环不是读者。

## 实测（2026-12-13，13 条输入）

```
CONSUMED 5   MENTIONED 6   RING_ONLY 2   ORPHAN 0   UNJUDGEABLE 0
retire_ready = 0
```

**结论：r2848 的 13 条死面里，一条都不能直接退役。**

- 5 条有真消费者：`etf_book_capacity_worst_day`（6 个消费者，含 `scripts/etf_book_capacity_floor_book.py`
  真读 `floors_cny` / `scale_gate_cny`）、`etf_book_ladder_year_axis`、`etf_book_voltarget_dial`、
  `etf_book_width_gate_headroom`（`scripts/cb_gate_transfer_audit.py`、`scripts/innovation_quota_w8.py`）、
  `trial_labor_direction_audit`（两个 `trial_labor_w20` 面）。
- 6 条只被路径提及（含 `etf_book_bond_bear_stress`，被 `results/chain_silent_stale_witness.json`
  等面登记但没人读它的数字）。
- 2 条互为环：`etf_book_class_cap_year_axis` ⇄ `etf_book_industry_neutral_year_axis`。

**这条纠偏改变了下一步**：既然「死面」里一半有人读，那么对它们正确的动作不是退役，
而是回到 r2848 的 `SILENT_STALE_RISK` 方向——给它们的 check 装上输入指纹门，否则读者
拿到的是上一次手工跑留下的数字。

## 自捕（本窗两次）

1. **首版全判 CONSUMED，消费者几十个脚本**：键名 `n_days` 一类是共享词汇。加 `DF_MAX=3`
   稀有度门后才有分辨力（5/6/2 而不是 13/0/0）。
2. **`6.9000` 假阳性**：首版把 4 位小数一律当指纹，于是 `etf_book_bond_bear_stress` 因为
   CEO 页 JSON 里有一个 `6.9000` 被判「有人读」。收紧到只认长尾浮点后它降为 `MENTIONED`。
3. **分级面自己引用所有死面路径**，若不排除，每条都会恒为 `MENTIONED`——`SKIP_FACES` 修。
4. **PS `Set-Content` 把整档改成 CRLF**（r2531 同族，474 行全档改写），当场归一回 LF。

## 复现

```
python scripts/dead_face_retire_readiness.py selftest   # 9/9
python scripts/dead_face_retire_readiness.py run        # ~35s, 13 rows
python scripts/dead_face_retire_readiness.py check      # CHECK_OK rc0
```

面：`results/dead_face_retire_readiness.json`（带 `inputs.triage_sha256`，triage 一变即 STALE）。

## 未做（如实）

1. **未接链**（本轮 `repo_write_contention` rc3 CONTENTION，禁改共享面 `Tools/s6_chain_bmc.py`）。
2. 消费者判定仍是**文本命中**，不是数据流证明；`CONSUMED` 行给出了具体词与文件，可逐条人工核。
3. 只覆盖 r2848 的 13 条死面；16 条 `SILENT_STALE_RISK` 未在本轮重判。
4. `secs` 取自 r2848 的 19:57 快照，未重测。
5. 退役动作本身未执行（需 `treasure_guard prescan` + 断环 + 改引用，且属共享面）。
