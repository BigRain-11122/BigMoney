# r2829 QA — 给 `k_allow` 造第二条独立路径（按名直算 vs 先 ceiling 再缩放）

**判据（跑前写死，看结果不改线）**

1. 新面必须在**书级路径**印 `k_allow`（与 `capital_confirmation` 的
   `signed_proposal.k_allow` 同组：同 bar、同 `n_hold`、同 `caliber`（`tail_sessions=120`、
   `pct=0.05`）、同钱包 `wallet1000000`），且比率差 **≤ 1e-6**（见证面 `EPS_RATIO`）。
2. 两条路径必须是**不同形状的算术**，不是同一个式子写两遍：
   - A（先造上限）：`ceiling = min_i(pct·min_amt_i / w_i)`，再 `k_allow = k_now·ceiling / X`；
   - B（逐名直算）：`k_allow = min_i(pct·min_amt_i·k_now / (w_i·X))`，**从不构造 ceiling**。
   两路相对差 ≤ 1e-9；越线 = 拒发（rc3），不许二选一。
3. 新面在生产图里必须是**根**：不 `import` capital_confirmation / order_capacity_gate /
   thin_day_census，不读任何 `results/etf_book_*.json`。证据 = 见证面 `voice` 块里
   `k_allow` 的 `n_independent` 由 **1 → 2**、`n_printers` 由 **1 → 2**。
4. 见证面读数：`n_fields_witnessed` 由 **5 → 6**、`n_fields_sole` 由 **6 → 5**、
   `k_allow` 行状态由 `SOLE` → `AGREE`，判词保持 `SAME_BAR_MONEY_FIELDS_AGREE`（rc0）。
5. `check` 必须能从原始输入重推同一句话（r1850）；输入比面新 → 喊 `STALE`（rc2，含
   "stale" 字样，链才付重建）；面重导不一致 → rc3。
6. 链腿必须排在它的消费者（`etf_book_money_face_witness`）之前，`--only` 单腿点火 rc0。

## 为什么做这一件

r2828 收口时自认的下一句是「`k_allow` 仍 sole（一个声音）」。这不是文献缺口，是 CEO
签字面上的实际数字：`k_allow` 回答「这个钱包最多能开到多大仓位」，签字时眼睛就落在这。
r2827 给了 `strict_ceiling_cny` 第二把尺子，但 `k_allow = k_now × ceiling / capital` 里的
乘除仍然只有 `capital_confirmation` 一张面在算——上限有了第二意见，**结论没有**。

## 实测（2026-12-11 bar）

| 项 | 值 |
|---|---|
| `k_now`（票面设计权重） | 0.402137 |
| 票面权重和（独立重加） | 0.402135（差 2e-6 = 舍入，只披露不判） |
| `strict_ceiling_cny`（两路同解） | 13,881,650（绑定 159758 @ 2026-08-17） |
| A 先造上限 | `k_allow = 5.582325013` |
| B 逐名直算 | `k_allow = 5.582325013`（`rel_diff = 0.000e+00`） |
| `capital_confirmation` 票面 | `5.582325`（差 1.3e-08，远低于 1e-6） |
| `k_used`（只降不升，r2697） | 0.402137（≥ `k_now`，钱包装得下） |
| 见证面 `k_allow` voice | `n_printers=2` / `n_independent=2`，`roots = [capital_confirmation, kallow_independent_ruler]` |

## 自检腿（13/13 PASS）

L1 两条路同解 · L2 绑定名字与日子 · L3 与钱包反比 · L4 现金腿不约束 · L5 零钱包拒发 ·
L6 缺 `k_now` 拒发 · L7 空书拒发 · L8 分歧红灯可达 · L9 面形状（钱包/持仓/口径三键） ·
L10 `k_used` 不高于 `k_now` · L11 小钱包 `k_used` 非负（r2697 自捕病） · L12 权重和独立重加 ·
L13 页含判词与两条路。

## 自捕一枚（本轮实弹，值得记）

**独立性声明自己会被引用图读成引用。** 首版脚本 docstring 写了
`etf_book_capital_confirmation.json:signed_proposal.k_allow` 指出它要复读谁，而见证面的
声音图用 `re.findall(r"etf_book_[a-z0-9_]+\.json", text)` 扫生产者源码——于是这个
`does_not_read` 的**声明**把它判成 `feeds → capital_confirmation`，`n_independent` 停在 1。
改法不是放宽声音图（它是判据），是把声明写成不带 `.json` 后缀的说法。教训：任何
「我不读 X」的自我保护文字，如果 X 是用字面量识别的，那句话本身就是一条假边。

## 未验证（如实）

- 全量冒烟本轮未跑完（pi 25788 仍在飞，收轮时 625+/627 腿）；本轮只证新腿各自 rc0 +
  套件可编译（`py_compile`）+ 链 20/20 自检。
- `k_now` 仍消费票面设计权重；「权重和 vs `k_now`」的 2e-6 差只披露不判——两者是
  舍入级同源，不构成第二个声音。
- 独立尺子与 B 路共用「日成交额」口径；互证的是**算术形状**，不是口径。
- 集团 decisions 水位仍读本地 HEAD blob（origin/main 与该路径 100/830 分歧，未修）。
