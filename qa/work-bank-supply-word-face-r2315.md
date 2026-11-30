# 作业供给那条红：读错的词、答过没翻的行、写过没被找到的页（r2315 bm-c）

## 起点：一条红了很久的供给红

`research/QUANT-BLOCK-BOARD.md` 的 `W1_supply`（作业供给）长期 RED，理由是
「no open question left; blocked on data: options_vol_premium, minute_intraday_reversal」，
它的 `on_red` 写着「补预注册问题（写进 WORK-BANK）——这是唯一必须人清的缺口」。

本轮按这句去补问题之前，先量了一下银行到底有什么。结果三层都不对：

| 层 | 实测 |
|---|---|
| 银行内容 | `research/WORK-BANK.json` 21 条：queued 18 / blocked 2 / answered 1 |
| 板子的读法 | `block_board.probe_supply` 只数 `status == "open"` |
| 计数工具 | `work_bank_page_audit`：17 行「已答但还挂着 queued」，1 行「有判据但找不到页」 |

所以那句「no open question left」不是量出来的，是读者用了一个银行从不写的词
（`open`）产生的零。r1788 的老话：一句话的判据要对到产出那个数的那张面。

## 三层各改了什么

### 1. 板子读银行的词表（`scripts/block_board.py`）

`probe_supply` 现在读 `("open", "queued")`，并且**跳过 `recurring` 行**——
那种行把状态放在自己的 results 目录里（audit 把它叫 `live`），不是等人来跑的问题。
红时的文案也换了：不再笼统说「no open question left」，而是点名被排除的活行与挂着的
blocked 项：

```
no question left to run; 1 live row(s) keep their state in their own results dir: paper_basis_timing
· blocked on data: options_vol_premium, minute_intraday_reversal
```

自检从 21 腿加到 25 腿（新增 `_selftest_supply_probe` 四条：queued 算供给 /
recurring 不算供给 / 两者皆空才是真空 / 队列 pending 独立算供给）。

**负控**：用旧逻辑（只认 `open`）跑同一输入，`old_would_call_queued_bank_supply = False`，
新逻辑 `= True`，`NEGCONTROL_OK = True`——这条腿真的能区分新旧。

### 2. 三分诊跟着同步（`scripts/block_red_triage.py`）

`claimable_under_reader` 的默认词表也改成 `("open", "queued")` 并排除 recurring，
否则三分诊会一直描述一个已经不发货的读者。连带四条自检腿要跟着改，
它们原本钉的正是「读者不认 queued」这个缺陷：

- `shipped reader counts zero on a queued bank` → `shipped reader sees queued as supply`（18 == 18）
- 新增 `the old open-only word face is still catchable`：旧词表仍计 0，缺陷仍可被识别
- `same facts, two spellings, two colours` → 两种拼写同色，且 recurring 行不计
- 两条 `FALSE_RED_READER` 断言改 `DRIFT`（读者已修，红只剩「面没重建」这一种解释）

自检 27 → **28/28 PASS**。

### 3. 答过的 17 行翻面（`research/WORK-BANK.json`）

`work_bank_page_audit` 判「17 行 stale」的依据是：那些题的 `research/BENCH-*.md`
页已经在盘上，且页里印着自己的 cutoff 与判决词。翻面时把每行的证据抄进行内
（`answered_by` / `answered_quote` / `answered_at` / `answered_note`），不做无据翻面。

翻面后 `stale_rows=0`。

### 4. 一个答过却找不到页的行（`basis_timing_funding_impact`）

它的结果面 `results/idx_fut_basis_funding_gap.json` 与页 `research/IDX-FUT-BASIS-FUNDING.md`
都在盘上，结论 `GO_SURVIVES_THE_TWO_COSTS`，可 audit 一直报 `unrun`——因为
`work_bank_page_audit.page_of()` 硬编码 `research/BENCH-<ID>.md`，而这一族的面用
自己的名字出页。

改法（两处，都是新增面）：
- `page_of(item)` / `result_of(item)` 支持行内声明 `page` / `result`，未声明才回落到
  家族默认名——一个面的三处读者（审计、链、人）不该靠猜；
- 该行的页在 marker 块首加一行契约句（由脚本渲染，不是手抄）：
  `cell \`basis_timing_funding_impact\` · type \`futures\` · rule \`basis_timing_net_costs\` · cutoff 2026-11-27 · **GO_SURVIVES_THE_TWO_COSTS**`
- `work_bank_page_audit` 自检 7 → 10 腿（声明页被采用 / 未声明用默认 / 两者不同名）。

## 证据

| 命令 | 结果 |
|---|---|
| `python scripts/idx_fut_basis_funding_gap.py run` | `verdict GO_SURVIVES_THE_TWO_COSTS \| recon {'IC': 0.0, 'IM': 0.0}` |
| `python scripts/idx_fut_basis_funding_gap.py check` | `OK ... cutoff 2026-11-27 \| recon {'IC': 0.0, 'IM': 0.0}`，rc0 |
| `python scripts/work_bank_page_audit.py --selftest` | 7 → **10/10 legs PASS**（新增三条：声明页被采用 / 未声明用默认 / 两者不同名） |
| `python scripts/work_bank_page_audit.py` | 改前 `answered=17 unrun=1 stale=17 runnable=1` → 改后 `answered=18 blocked=2 live=1 **stale_rows=0 runnable=0**`，判词 `SUPPLY_RED_IS_REAL_NO_BACKLOG` |
| `python scripts/block_board.py --selftest` | 25/25 PASS（含新增四腿） |
| `python scripts/block_red_triage.py --selftest` | 28/28 PASS |
| `python scripts/block_board.py` | W1 仍 RED，但 detail 换成点名式（live 一行 + blocked 两项） |
| `python scripts/block_red_triage.py` | `W1_supply REAL`（真红，不再是读者假红） |
| 全量冒烟 | **820/820 PASS, 0 FAIL**（`logs/smoke_r2315_final.out.txt`，wall clock 1074.5s over 820 legs）；上一轮唯一的红 `chain contract-word audit (live column still matches its scripts)` 复跑 `STRUCTURAL_RISK_ONLY / ok:true`，已消失 |

## 没做的事（如实记）

- **W1 仍然是 RED**。翻面不产生新问题，读者修好也不产生新问题：银行的 21 条里
  18 条已答、2 条因数据堵着（期权面板停 2026-09-30、本机无分钟线车道）、1 条是活面。
  它是真红：要人写第 22 张卡。本轮没有为凑绿而造低功效的卡。
- `work_bank_apply.py` 的 `mergeable_now` 仍是 False（卡在它自己的 validate，
  与本轮改的 page/result 字段无关），没有推进。
- 板子其余三条红（C2_cost_model / G6_ingest / P1_cpu_fill）本轮未动。
