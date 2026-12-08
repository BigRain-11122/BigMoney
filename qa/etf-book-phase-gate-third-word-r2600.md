# QA 卡 · etf_book_phase_gate_third_word · r2600 bm-c

面：`scripts/etf_book_phase_gate_third_word.py`
产物：`results/etf_book_phase_gate_third_word.json` + `research/ETF-BOOK-PHASE-GATE-THIRD-WORD.md`
证据截止：2026-12-07

## 这面回答什么

相位门的第三个词自带一句理由：「the sampling noise it induces is wider than the distance
to its own line」。这是一句**关于重抽样的话**，所以可以量。

本面把「第三个词」量成一次真实的重抽样：从五个观测读数里**有放回地抽五个**（5⁵ = 3125 全枚举），
数中位数落到线另一侧的次数，记作 `P_flip`；`P_flip > 0.05` 才算被噪声许可。

r2576 已经用「线在不在观测区间里」判过一轮。本面**不重复那个判据**：本面问的是理由句字面上的量，
并且**如实报出两条判据在本样本上 6/6 一致**（线在区间外 ⟺ `P_flip = 0`）。

## 判词

`THIRD_WORD_IS_NOT_A_NOISE_STATEMENT`

| 计数（机器从 12 行现读） | 值 |
|---|---|
| 口径行 | 12 |
| 花了第三个词的行 | 6 |
| **不许可（P_flip = 0/3125）** | **2** |
| THIN（0 < P_flip ≤ 0.05） | 0 |
| 许可（P_flip > 0.05） | 4 |
| 理由行印错的书 | **1 / 3**（`nobond_vt08_adopted`） |

两条不许可的行：`nobond_vt08_adopted / net_top2_share`（5/5 越线，真判词 REFUSE）、
`nobond_vt08_floor_050 / gross_top2_share`（5/5 通过，真判词 PASS）。

## 三条可复用

1. **一致不因为样本铺得开就不一致。** 五比零的读数被印成「看不出来」；重抽样下中位数的最小可能值
   仍在线外，翻转 0 次。
2. **代理在「坏」的方向上单调**（反证）。把五个读数朝更坏的方向平移 `δ* = spread − margin`
   （2.54pp / 11.94pp），第三个词就消失、判词落地——**越坏越敢说**。噪声不会让判词更大胆。
3. **理由行印错一本**：`nobond_vt08_adopted` 五个相位判词全一致（CONDITIONAL），卡它的是
   口径打架（`effective_years` PASS vs `years_for_half` FAIL），不是相位 spread。
   正确理由应为 `calibers_disagree_on_verdict`。

## 决策面（本面不代决）

- 三本书**一本都关不掉**：每本同时有 PASS 口径与 FAIL 口径，「说不清」在书这一级是对的。
- 变的是**它在等什么**：`nobond_vt08_adopted` 等的是「哪一条口径是生产口径」这个设计决定，
  不是数据量。这是**命名修复，不是数据缺口**（r2547 族）。

## 验证

| 项 | 结果 |
|---|---|
| `selftest` | **25/25 PASS** |
| `run` | rc0，`verdict=THIRD_WORD_IS_NOT_A_NOISE_STATEMENT`，`evidence_cutoff=2026-12-07` |
| `check` | **CHECK_OK**（12 行重算 + 判词重推 + cutoff 门） |
| 未识别动词 | rc2（`run` 之外一律不落盘，r2576 族：会写面的 check 不是 check） |
| 重算恒等 | 12 行 median / spread / margin / side 逐位对上（容差 1e-6，r1934 同尺） |
| 确定性 | 两次构建字节相同（L14） |
| 负控 | 改 `flip_count` → `check` 报 `flip_count does not re-derive`（L15）；改 `source_asof` → `STALE`（L16） |
| 平局约定 | 中位数落线上算通过 → 对称跨越样本 `P_flip = 992/3125` 而非 0.5（L10/L10b 钉死） |
| 精确性 | 181/3125 = 一条读数在线的另一侧；992/3125 = 两条；0/3125 = 全体同侧（L1/L2/L3/L10 四条腿各钉一个） |

## 自捕两处

1. **L10 首版写「对称跨越 → P_flip = 0.5」，跑出来 0.31744。** 不是算错，是中位数**恰好落在线上**
   时按 `passes()` 算通过，于是 `P(median < 3) = P(median > 3) = 992/3125`、
   剩下 1141/3125 是平局。把断言改成钉住平局约定（并加 L10b 断言 3125 − 2×992 = 1141），
   否则「平局算哪边」这条会被下一个改门的人静默改掉。
2. **`book_block` 首版把 `phase_spread_wider_than_margin` 的支持性写成「只要 driving 口径 proxy 触发就算支持」**，
   于是 `nobond_vt08_adopted` 会被判「理由成立」——那正是本面要揭的东西。改成：
   driving 口径里只要有 `NOT_LICENSED` 的行，该理由一律不支持（理由句是噪声断言，噪声测不过就无效）。

## 不做什么

- 不改上游门、不写上游回执：`etf_book_phase_gate.json` 只读。
- 不 import 生产者模块（避免陈旧回执让本面**构造性**地同意它，r2576 同律）。
- 不重跑回测：所有数字从已发布面逐字读。
- 不宣称推翻 r2576：两条判据在本样本 6/6 一致，本面只是把代理换成理由句字面上的量。
