# 「说不清」这个词，量的是相位，还是噪声？

**轮次** r2600 · bm-c · 2026-12-08
**问题**：`candidate_year_gate_phases` 的第三个词（`UNADJUDICABLE_CALIBER` / `UNADJUDICABLE_PHASE`）
在回执里自带的理由是——「a gate that adjudicates adoption must also be allowed to report that
the sampling noise it induces is wider than the distance to its own line」（`rule.reason_for_the_third_word`）。

这是一个**关于重抽样**的断言（"noise it induces"）。既然是断言，就可以量。本卡把它量成一次真实
的重抽样，然后问：这些第三个词，有几个经得起自己那句理由？

r2576 已经用「线在不在观测区间里」判过一轮（谁在线的另一侧）。本卡不问同一个问题：
本卡问的是**「从这五个读数里再抽五个，中位数会不会翻到线另一侧」**——这是理由句字面上的意思，
而且它是精确算术（5⁵ = 3125 全枚举，无随机种子，每次跑同一个答案）。

**结论一句话**：判词 `THIRD_WORD_IS_NOT_A_NOISE_STATEMENT`——12 条口径行里 6 条花了第三个词，
其中 **2 条的翻转概率是 0/3125**（一个重抽样都翻不过去），而**三本书里有一本（`nobond_vt08_adopted`）
印出来的理由是错的**：它的五个相位判词完全一致（全是 CONDITIONAL），不是相位打架，是**口径打架**。

---

## 一、被检验的那句理由（冻结于读之前，本卡不改门）

```
v       = 逐相位判词集合
m       = 逐相位读数的中位数
spread  = max - min（逐相位读数）
margin  = |m - line|
if len(set(v)) > 1   -> UNADJUDICABLE_PHASE
elif spread > margin -> UNADJUDICABLE_PHASE    # 理由句在这一行
else                 -> v[0]
```

本卡的检验（同样冻结于读之前）：

```
P_flip = |{ r ∈ [n]ⁿ : side(median(r)) ≠ side(median(v)) }| / nⁿ
第三个词被噪声许可  <=>  P_flip > α，α = 0.05
P_flip == 0  ->  NOT_LICENSED（一个重抽样都翻不过去）
0 < P_flip <= α  ->  THIN
```

`P_flip` 的分子分母都是整数，`n = 5` 时是 3125 份里的若干份。**没有随机数，没有种子，跑两遍字节相同**
（L14 自检腿钉住）。

---

## 二、十二条口径行，全部实测（`results/etf_book_phase_gate_third_word.json`）

| 书 | 口径 | 相位侧 | 印出来的 | P_flip | 许可 | 变坏多少才换来这个词 |
|---|---|---|---|---|---|---|
| `nobond_vt08_adopted` | net_top2_share | **fail** | UNADJUDICABLE_CALIBER | **0/3125** | **NOT_LICENSED** | +2.54pp |
| `nobond_vt08_adopted` | gross_top2_share | mixed | UNADJUDICABLE_CALIBER | 181/3125 | LICENSED | +14.01pp |
| `nobond_vt08_adopted` | effective_years | pass | PASS | 0/3125 | — | — |
| `nobond_vt08_adopted` | years_for_half | fail | FAIL | 0/3125 | — | — |
| `nobond_base` | net_top2_share | mixed | UNADJUDICABLE_CALIBER | 181/3125 | LICENSED | +7.02pp |
| `nobond_base` | gross_top2_share | mixed | UNADJUDICABLE_CALIBER | 992/3125 | LICENSED | +23.37pp |
| `nobond_base` | effective_years | pass | PASS | 0/3125 | — | — |
| `nobond_base` | years_for_half | fail | FAIL | 0/3125 | — | — |
| `nobond_vt08_floor_050` | net_top2_share | mixed | UNADJUDICABLE_CALIBER | 181/3125 | LICENSED | +8.94pp |
| `nobond_vt08_floor_050` | gross_top2_share | **pass** | UNADJUDICABLE_CALIBER | **0/3125** | **NOT_LICENSED** | +11.94pp |
| `nobond_vt08_floor_050` | effective_years | pass | PASS | 0/3125 | — | — |
| `nobond_vt08_floor_050` | years_for_half | fail | FAIL | 0/3125 | — | — |

六条花第三个词的行：**2 条不许可、0 条 THIN、4 条许可**。

---

## 三、三件可以复用的东西

### ① 「一致」不因为样本铺得开就不一致

`nobond_vt08_adopted` 的净 top-2 五个读数是 0.7145 / 0.7796 / 0.7916 / 0.8095 / 0.8316，线 0.70。
**五个全部越线**，最差的一个还离 1.45pp。spread 11.70pp > margin 9.16pp，于是门说「说不清」。

但重抽样：任何五个读数都取自这五个值，中位数的最小可能值就是 0.7145——**仍然越线**。
所以翻转次数是 0，不是「小」。一个**五比零**的读数，被印成了「看不出来」。

### ② 代理判据在「坏」的方向上单调——这是它的反证

把五个读数**同时朝更坏的方向**平移 δ* = spread − margin，margin 就追平 spread，第三个词消失、
判词落地。两行的 δ* 分别是 **2.54pp** 与 **11.94pp**（表最后一列）。

也就是说：**这本书的读数越坏，门越敢说话；越好，门越说不清。**
这不是噪声该有的形状——噪声变大只会让判词更不确定，不会更大胆。所以 `spread > margin`
量不了「噪声有没有信号那么大」，它量的是「中位数离这条线有多近」，而那个距离是靠**线的位置**决定的，
不是靠读数的稳定性决定的。

### ③ 三本书里有一本，理由行是错的

`results/supply_candidates.json` 里三条候选挂着 `undecidable_because`：

| 书 | 印出来的理由 | 相位判词 | 成立吗 |
|---|---|---|---|
| `nobond_vt08_adopted` | `phase_spread_wider_than_margin` | 5×CONDITIONAL（**一致**） | **不成立**（P_flip = 0/3125） |
| `nobond_base` | `phases_disagree_on_verdict` | ADMIT / CONDITIONAL / REFUSE | 成立 |
| `nobond_vt08_floor_050` | `phases_disagree_on_verdict` | ADMIT / CONDITIONAL | 成立 |

`nobond_vt08_adopted` 真正卡住的是**口径**：`effective_years` 五相位全过（PASS），
`years_for_half` 五相位全不过（FAIL）。要印的正确理由是 `calibers_disagree_on_verdict`。

---

## 四、这笔钱在哪（以及不在哪）

**不在**：三本书**一本都关不掉**。每本都同时有 PASS 口径和 FAIL 口径，所以「说不清」在书这一级
是对的。本卡不改变任何配资、不改变任何候选的存废。

**在**：它改了这条开放问题**在等什么**。`supply_candidates.json` 的 `agenda_cause: calendar` 已经挂了
很久，读起来像「等日历面数据补齐」。但 `nobond_vt08_adopted` 卡的不是数据量，是
**「哪一条口径是生产口径」这个设计决定**——`effective_years`（有效年数）说这本书能用，
`years_for_half`（一半年份能用）说不能用。再多采三年数据，这两条口径还是各说各话。

所以：**这是命名修复，不是数据缺口**（r2547 族「换口径是修复还是命名」）。
要关掉它，得有人定「生产口径是哪一条」；那是一个决定，不是一个批。

---

## 五、验证

| 项 | 结果 |
|---|---|
| `selftest` | **25/25 PASS** |
| `run` | rc0，写 `results/etf_book_phase_gate_third_word.json` |
| `check` | **CHECK_OK** verdict=`THIRD_WORD_IS_NOT_A_NOISE_STATEMENT` cutoff=2026-12-07 |
| 未识别动词 | rc2（`run` 之外一律不落盘，r2576 族：会写面的 check 不是 check） |
| 重算与回执恒等 | 12 行 median / spread / margin / side 逐位对上（容差 1e-6） |
| 确定性 | 两次构建字节相同（L14） |
| 负控 | 改一行 flip_count → `check` 报 `flip_count does not re-derive`（L15）；改 source_asof → `STALE`（L16） |
| 平局约定 | 中位数恰好落在线上算通过，所以对称跨越的样本 P_flip = 992/3125 而不是 0.5（L10 钉死） |

**与 r2576 的关系（如实）**：两条判据在本样本上 **6/6 完全一致**——线在区间外 ⟺ P_flip = 0。
本卡不宣称推翻上一卡，它做的是把上一卡的**代理**换成**理由句字面上的那个量**，并因此发现
上一卡只报了书级、没报口径级的第二条（`floor_050/gross_top2_share` 也是 0/3125），
以及「越坏越敢说」这个方向性反证。

---

## 六、证据指针

- 面：`results/etf_book_phase_gate_third_word.json`
- 工具：`scripts/etf_book_phase_gate_third_word.py`（`run` / `check` / `selftest`）
- 上游：`results/etf_book_phase_gate.json`（asof 2026-12-07T23:34:37+08:00，cutoff 2026-12-07）
- 消费面：`results/supply_candidates.json`（`agenda_cause: calendar`）
- 前作：`research/ETF-BOOK-PHASE-GATE-SIDES.md`（r2576）
- QA：`qa/etf-book-phase-gate-third-word-r2600.md`
