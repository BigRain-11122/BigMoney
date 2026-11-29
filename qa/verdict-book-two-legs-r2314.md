# r2314 · 判决书的成本行改读实测（两腿各自点名）

面：`research/BENCH-VERDICT-BOOK.md` 的 `**basis_timing_perm**` / `**basis_timing_size**` 成本行
脚本：`scripts/bench_face_verdict_cost.py`（`basis_cost_index`）· `scripts/bench_verdict_book.py`（成本行）
数字由数据渲染，`--check` 逐字比对面

## 一句话

成本行从「按 1.5 bp/边计；无冲击曲线、无保证金资金成本」改成
「按 1.5 bp/边计；另两项已实测（IC/IM 两腿）：资金 -0.0897/-0.0776 pp（GC001 年化·12% 保证金率）
+ 冲击 -0.1447/-0.1058 pp（按本策略自测年换手 46.69/35.74 次）→ 毛 11.02/10.19 → 净 10.76/9.99；
两项合计吃掉毛收成 2.13/1.8%，面判 GO_SURVIVES_THE_TWO_COSTS——成本不是缺口，卡住的是资本」。

## 为什么这是缺陷不是措辞

`results/idx_fut_basis_funding_gap.json` 在 **2026-11-29** 就把这两项成本在 IC/IM 两腿上实测并回答了首档门槛，
而判决书 06:22 生成的那一版仍写着「无冲击曲线、无保证金资金成本」——**有产无读**：面在盘上，
读者那一页不知道。商品卡（`robust_tsmom_commodity`）早在 r2306 就接上了同一机制，基差两卡没接。

## 实现口径（三条）

1. **两本书不混成一个总**：`idx_fut_basis_funding_gap` 每条腿各有自己的资金与冲击，
   面提供 `sentence`，判决书优先印它；单书模板（价差+冲击+资金=总）只用于单书面。
   把 IC 与 IM 平均成一个数是凭空造第三本书（r2217 同族）。
2. **活票的词不进 faces，但它的成本注记要进**：`bench_face_verdict_cost` 的 `_candidates()` 按设计
   过滤 GO/SIGNIFICANT（活票不是障碍），于是 `basis_timing_*` 从来不在 `faces` 里，
   cost_index 永远取不到它。正法=同一张面另发 `card_cost_notes`（按卡 id），
   判决书读它但**不改任何 face 行**。
3. **缺面照旧印「没有」**：读不到 `idx_fut_basis_funding_gap` 时返回空，成本行保持原句，
   不编零（三条自检腿钉死）。

## 自检

- `bench_face_verdict_cost` 自检 **28/28 PASS**（新增 6 腿：两卡都被定价 / 两腿各自数字在场 /
  不印平均值 / 缺面=未测 / sentence 逐字采用且单书措辞不出现 / k_mid=0.3 → readings 键 `k03`）。
- `bench_verdict_book` 自检 **43/43 PASS**。
- S6：`--only=bench_face_verdict_cost,bench_verdict_book` **2/2 rc0**，两面具逐字节可再生（modulo generated）。

## 同轮另两件

- `scripts/work_bank_apply.py` 的竞争守卫只认字面 `CLEAN`，而探针 rc0 有两态
  （`CLEAN` / `PEER_IDLE_ALIVE`）——本机常驻第二个 idle 宿主时永远判「不干净」，
  第 21 张卡因此从 r2238 起一直合不进去（永久红族）。改为按探针自己定义的 rc0 白名单，
  自检 30/30（新增 5 腿，含 rc3/rc4 仍红、陈旧探针仍红）。
- 合入后的卡 `basis_timing_funding_impact` 查明**已被 11-29 的 funding_gap 面答掉**：
  银行项标 `answered`（带 `answered_by`/`answered_quote`/`answered_at`），队列里被 07:34 tick
  误取的 failed 格标 `done` + `ANSWERED_ELSEWHERE_BY_IDX_FUT_BASIS_FUNDING_GAP` 并注明
  「本格从未跑过，verdict 指向证据面」。`work_bank_supply_truth` 新增证据校验：
  命名了不存在的面或引词已不在面上=回落 UNTAKEN（自检 15/15）。
