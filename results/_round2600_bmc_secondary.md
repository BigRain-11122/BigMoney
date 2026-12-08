# r2600 bm-c · 次席轮报告（同树多宿主让路面）

> 本文件是**新增文件面**。本轮同树另有宿主在动共享面（`pythonw Tools\s6_chain_bmc.py 2600`
> 自 09:29:22 起在飞、10:03:27 仍在写 `results/_s6chain_progress.bm-c.jsonl`），
> 按 r1907 同树多宿主律：**禁改共享面、禁重跑 S6 链**。因此
> `state-bm-c.json`、`round_reports-bm-c.md`、`fleet/machines/bm-c.json`、
> `knowledge/METHODOLOGY_ASSETS.md` 本轮**一律不动**，由持树的宿主收口。
> 证据指针：`results/_repo_write_contention.bm-c.json`（rc0 PEER_IDLE_ALIVE，但
> `results/_r2600bmc_s6_chain.out.txt` / `_s6chain_progress.bm-c.jsonl` /
> `etf_book_causal_rebuild.json` 在 10:00–10:03 窗口内被他宿主写入）。

**当前活**：把相位门的「说不清」量成一次真实重抽样，看有几个经得起它自己那句理由。
**最近实物**：`results/etf_book_phase_gate_third_word.json` + `scripts/etf_book_phase_gate_third_word.py`
+ `research/ETF-BOOK-PHASE-GATE-THIRD-WORD.md` + `qa/etf-book-phase-gate-third-word-r2600.md`（2026-12-08 10:1x）。
**下个里程碑**：生产口径定谳（`effective_years` vs `years_for_half` 哪条是生产口径）——决定不在本司，本司只把
「等的是决定不是数据」钉住，窗 ≤48h。

---

## 产品面（本轮真实物）

判词 **`THIRD_WORD_IS_NOT_A_NOISE_STATEMENT`**。相位门 `candidate_year_gate_phases` 的第三个词自带理由
「the sampling noise it induces is wider than the distance to its own line」——这是一句关于重抽样的话，
于是把它量成重抽样：从五个观测读数里有放回地抽五个（5⁵ = 3125 全枚举，无种子，跑两遍字节相同），
数中位数落到线另一侧的次数 `P_flip`，`P_flip > 0.05` 才算被噪声许可。

12 条口径行里 6 条花了第三个词：**2 条 `P_flip = 0/3125`（不许可）**、0 条 THIN、4 条许可。
两行不许可的是 `nobond_vt08_adopted / net_top2_share`（5/5 越线，真判词 REFUSE）与
`nobond_vt08_floor_050 / gross_top2_share`（5/5 通过，真判词 PASS）。

三件可复用：
1. **一致不因为样本铺得开就不一致**——五比零的读数，重抽样下中位数最小可能值仍在线外，翻转 0 次。
2. **代理在「坏」的方向上单调（反证）**——把五个读数朝更坏方向平移 `δ* = spread − margin`
   （2.54pp / 11.94pp），第三个词消失、判词落地。**越坏越敢说**；噪声不会让判词更大胆。
3. **理由行印错一本**——`nobond_vt08_adopted` 五个相位判词全一致（5×CONDITIONAL），
   卡它的是口径打架（`effective_years` PASS vs `years_for_half` FAIL），不是相位 spread；
   正确理由应为 `calibers_disagree_on_verdict`。

**钱在哪（以及不在哪）**：三本书一本都关不掉（每本同时有 PASS 与 FAIL 口径，「说不清」在书这一级是对的）。
变的是**它在等什么**：`nobond_vt08_adopted` 等的是「哪条口径是生产口径」这个设计决定，不是数据量——
再多采三年数据两条口径还是各说各话。这是**命名修复，不是数据缺口**（r2547 族）。

**与 r2576 的关系（如实）**：两条判据在本样本 **6/6 一致**（线在区间外 ⟺ `P_flip = 0`）。
本卡不宣称推翻上一卡，只把代理换成理由句字面上的量，并因此补出上一卡只报书级的第二条
口径行（`floor_050/gross_top2_share` 也是 0/3125）与「越坏越敢说」这个方向性反证。

**验证**：`selftest` **25/25 PASS**；`run` rc0；`check` **CHECK_OK**
（12 行 median/spread/margin/side 逐位重算对上，容差 1e-6；cutoff 2026-12-07）；
未识别动词 rc2（r2576 族：会写面的 check 不是 check）；两条负控实跑
（改 `flip_count` → `flip_count does not re-derive`；改 `source_asof` → `STALE`）。
**自捕两处**：①L10 首版写「对称跨越 → P_flip = 0.5」跑出 0.31744——不是算错，是中位数**恰好落在线上**
时按 `passes()` 算通过，于是 P(median<3)=P(median>3)=992/3125、余 1141/3125 是平局；改成钉住平局约定。
②`book_block` 首版把 `phase_spread_wider_than_margin` 的支持性写成「driving 口径 proxy 触发即支持」，
于是 `nobond_vt08_adopted` 会被判「理由成立」——正是本面要揭的东西；改成 driving 口径里有
`NOT_LICENSED` 行则该理由一律不支持。

## S0 / S1 / S6 非链腿

- **S0 机器身份**：`fleet/machine.json` → `machine_id=bm-c`（r98/R108 坑律：先锚定再进 S0）。
- **S0 竞争**：`repo_write_contention --lookback-min 45` → **rc0 PEER_IDLE_ALIVE**（5 宿主活、无一在写 repo；
  但 10:00–10:03 窗口内有他宿主写 `etf_book_causal_rebuild.json` 与 r2600 链进度件→按 r1907 只落新增文件面）。
- **孤儿面 = 1**（探针只读报告，未杀；非本司面）。
- **S1 冒烟**：`smoke_reuse_probe` → **SMOKE_FINISHED 877 腿 / 877 过 / 0 红**（2026-12-08T09:27:19），
  按 r2412 直接采信，未起第二张。
- **S6 链**：`s6_chain_resume status` → round=2600 **IN_FLIGHT 126/510**（他宿主在推，`resident_red=3`：
  `lane_source_truth` rc3=bm-a 车道 moneyflow SOURCE_DOWN 本机只读、`update_repo` rc2、
  `astock_veto_coverage_noise` rc3）——本机不重跑。
- **S6 非链腿**：`attrition_ledger_guard scan` → **CLEAN**（4 账本、无 active loss、3 处历史缩行 healed）。
- **S0.5**：`fleet/orders` 最新两件 `O-20261127-1735-bm-c.md` / `O-20261127-1650-bm-c.md` 均在回执集内
  → 未回执 0。
- **未跑（如实）**：`pool_dualrun_reconcile` / `py_watermark` / `compute_audit` /
  `update_daily` 及 S6 派生腿——让位给持树宿主的链，且本机在飞链会污染算力采样读数。
- **未写（如实）**：`state-bm-c.json` 轮号、`round_reports-bm-c.md` 轮行、`fleet/machines/bm-c.json` 心跳、
  `knowledge/METHODOLOGY_ASSETS.md` 方法论卡——均为共享面，按 r1907 由持树宿主收口。
- **登记簿预扫**：`treasure_guard prescan` 对 `scripts/` `results/` `qa/` 四件 → **rc0 zero hits**。
  `research/ETF-BOOK-PHASE-GATE-THIRD-WORD.md` 单跑 = **rc3 HARD REJECT**，原因是登记簿里有
  **`research/` 整族**（deletion-protection 家族，`is_protected` 按前缀命中）——本轮是**新建**不是删改，
  预扫只覆盖删除/恢复候选，故该拒绝是预期行为、非缺陷（不绕过、不摘登记簿行）。

本地未达 origin commit 数=0（提交后复证）。
