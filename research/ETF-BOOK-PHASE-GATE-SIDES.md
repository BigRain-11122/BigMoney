# 阶段门的第三个词，有一半是花在不该花的地方

**轮次** r2576 · bm-c · 2026-12-07
**问题**：`candidate_year_gate_phases.py` 的三词门（ADMIT / REFUSE / UNADJUDICABLE_PHASE）把「说不清」这个词，
花在了五个月度相位**全部给出同一个答案**的书上。如果五个月度相位一致，那这本书是可判的——
不是「数据不够」，是「门读错了」。

**结论一句话**：12 条口径行里有 **3 条**把「全体一致」印成了「说不清」；其中 `nobond_vt08_adopted` 的
净 top-2 五个相位 **5/5 全部越线**（0.7066 / 0.7751 / 0.7914 / 0.7962 / 0.8203，线 0.70），
这本书的真判词是 **REFUSE**，不是 UNADJUDICABLE。

---

## 一、门的规则（冻结于读之前，本卡不改）

```
v = 逐相位判词集合
m = 逐相位 top-2 share 的中位数
spread = max - min（逐相位读数）
margin = |m - line|
if len(set(v)) > 1        -> UNADJUDICABLE_PHASE     # 相位之间判词打架
elif spread > margin      -> UNADJUDICABLE_PHASE     # 抽样噪声有信号那么大
else                      -> v[0]                    # 一致，就按它说
```

第二条是**代理判据**：`spread > margin` 想抓的是「相位读数离这条线太近，换一个起跑日就会翻面」。
代理在「读数离这一侧很远」时会**误报**——因为 `margin` 随「离线的距离」一起变大，
`spread` 随「相位振幅」一起变大，两个都很大时谁赢是任意的。

直接判据是：**线在不在观测到的相位区间里**。线不在 `[min, max]` 里，就没有任何相位读到线的另一侧，
五个相位给出的是同一个答案。

这个 `side`（`pass` / `fail` / `mixed`）其实**已经在页面上印着了**（`caliber_adjudication.*.side`），
只是 `state` 没有跟着它走。本卡不发明新测量，只问「印出来的 state，跟同一行印出来的 side 对得上吗」。

---

## 二、三条误读（全部实测，来自 `results/etf_book_phase_gate_sides.json`）

| 书 | 口径 | 相位区间 | 线 | spread | margin | 印出来的 | 应该是 | 为什么 |
|---|---|---|---|---|---|---|---|---|
| `nobond_vt08_adopted` | `net_top2_share` | 0.7066 → 0.8203 | 0.70 | 11.37pp | 9.14pp | UNADJUDICABLE | **REFUSE** | 5/5 越线，线在区间**下方** |
| `nobond_base` | `effective_years` | 4.03 → 5.78 | 3.0 | 175.35pp | 174.75pp | UNADJUDICABLE | **ADMIT** | 5/5 过线，线在区间**下方** |
| `nobond_vt08_floor_050` | `gross_top2_share` | 0.4920 → 0.6624 | 0.70 | 17.04pp | 5.52pp | UNADJUDICABLE | **ADMIT** | 5/5 过线，线在区间**上方**，最宽也差 3.76pp |

第三条最刺眼：`gross_top2_share` 五个相位最差的一个也**低于线 3.76 个百分点**，
一个都不可能被「换个起跑日」推到线的另一边——可门把它印成了「说不清」。

第一条是**书级**的：`nobond_vt08_adopted` 的三词判词从 UNADJUDICABLE 纠正为 **REFUSE**。

---

## 三、剩下两本「说不清」是真说不清，且**只差一个相位**

| 书 | 过 / 挂 | 少数派相位 | 说明 |
|---|---|---|---|
| `nobond_base` | 1 / 4 | `2020-01-08`（0.6678，ADMIT） | 其余四个相位全部越线 |
| `nobond_vt08_floor_050` | 1 / 4 | `2020-01-01`（0.6624，ADMIT） | 其余四个相位全部越线 |

原文的 `distinct_verdicts` 也确实打架（`[ADMIT, CONDITIONAL, REFUSE]` / `[ADMIT, CONDITIONAL]`），
所以这里的第三个词是挣来的——**但分歧只来自面板最开头那一个相位窗口**。
两本书的 ADMIT 都落在 2020-01 的头两周，这正是「书的持仓还没长齐」的窗口。
下一个该问的问题不是「多跑几个相位」，而是**「2020-01 这个起跑窗是不是边界伪影」**。

---

## 四、为什么这是产品问题，不是文字问题

供给管线读的是三词判词。`UNADJUDICABLE` 的语义是「证据不够，等更多数据」——
于是 `results/supply_candidates.json` 把 `nobond_vt08_adopted` 记成 `UNADJUDICABLE_PHASE`、
`n_fail: 4 / n_refused: 4`、`verdict: NO_CANDIDATE_PASSES_CALENDAR`，日历面因此一直挂着
`AGENDA_DEBT`（`ready=0 startable=0 shortfall=3`）。

**一个从不说「不」的门，等于一个永远不放你走的门。** `nobond_vt08_adopted` 已经在 5/5 相位上
被拒了，但它还挂在「待定」里占着供给管线的一个名额。把它标成 REFUSE，日历面就少一个待定项，
下一个候选才有位置。

---

## 五、门禁体检六问（gate-rigor·提出改 rule 前必须答）

1. **标定依据**：`side` 是逐相位布尔的一阶统计，不需要标定；`spread` / `margin` 是二阶量，
   其相对大小随读数远离线的距离任意变化（本卡第二条实测 175.35 vs 174.75）。直接判据不需要标定。
2. **负控**：`side == mixed` 时第三个词必须保住——L2 腿钉死（1 过 4 挂 → UNADJUDICABLE）。
   放宽不是通票。
3. **能力边界**：五个相位只跨一个 20-bar 调仓块（0/5/10/15/20 bar），相位间高度相关，
   所以「一致」的信息量比「五个独立样本一致」低——但**低不等于零**，而 `spread > margin` 把它当成了零。
4. **唯一判据**：`line in [min, max]` 是「有没有相位读到线的另一边」的**定义**，不是它的代理。
5. **失效条件**：如果将来相位集扩到跨多个调仓块（不再高度相关），`side` 仍然成立，
   但它回答的问题变成「这几块之间有没有分歧」，那时 `spread` 才重新有意义。**本卡不预设那一天。**
6. **验证记录**：`--selftest` **15/15**、`run` rc0、`--check` rc0（3 书 / 12 口径行 / 3 条误读）；L14/L15 两条腿钉死「check 只读、build_payload 不写面」。

---

## 六、本卡**没有**做的事（如实）

1. **没有改** `candidate_year_gate_phases.py` 的 RULE——它是 `frozen_before_read: true` 的冻结规则，
   改它需要单独的决定，不是本轮的活。本卡只出**咨询面**（`advisory` 字段逐字声明 ADVISORY ONLY）。
2. **没有改** `results/supply_candidates.json` / 日历面 / 任何供给管线的判词。日历面下一轮若要消费本卡，
   需要自己重 derive（本卡 `--check` 可作证据腿）。
3. **没有接** 冒烟腿 / 链腿——`Tools/s6_chain_bmc.py` 是 peer 正在写的共享面，按竞争窗律不动，
   接线留到无竞争轮。
4. 相位集固定为 5 个周度起跑（`2020-01-01..2020-01-29`），**没有**扫更多相位网格——
   「多跑几个相位」正是本卡论证的错方向（r2520：加密网格不加样本）。
5. 只吃 `results/etf_book_phase_gate.json` 一张收据；收据的 `asof` 是 2026-12-04T17:40:22+08:00。

## 七、下一个里程碑

**2020-01 起跑窗是不是边界伪影**：把 `nobond_base` 与 `nobond_vt08_floor_050` 的 ADMIT 相位
（分别是 2020-01-08 与 2020-01-01）与「面板首日之前一年」的同一策略对齐，
看这个 ADMIT 是「书的早期性质」还是「窗口边界效应」（≤48h）。
