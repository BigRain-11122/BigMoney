# QA — r2392 · 年度集中度这条线量的是集中度，还是量的是「这段起步弱」？

轮次：2026-12-02 r2392 · machine=bm-c · 车道：研究/产品（dept: 研究）
竞争态：contention 探针 rc=0 CLEAN（只有一个 codely 宿主），**但仓内另有一条 S6 链在跑**
（pid 59588 `Tools/s6_chain_bmc.py --round 2388 --all`，18:15 起，本轮实测推进到 151/446 腿，
19:57 仍在写 `results/` 与 `research/`）→ 按 r1907 同树多执行体律：本轮**只落新增文件面**，
未改共享面、未跑 S6 链、未跑全量冒烟、未接 CEO 页。

## 问题

供给地板长期红在一句话上：所有候选都以 `UNADJUDICABLE_PHASE` 被拒（「相位极差宽于到线的距离」）。
`etf_book_phase_depth` 已证极差随相位深度**变宽**而不是变窄（adopted 臂 5 起点 11.61pp → 40 起点
116.20pp），但那只说明极差不是采样噪声，没说**Y4 这条线本身在量什么**。

Y4 的定义是

```
top2_share = (最好的两个年度收益之和) / (全部年度收益之和)
```

分母是这本书在那段相位里的**总收益**。总收益小 → 分母小 → 同一个分子读出来更「集中」。
于是要问：这条线是在给相位按集中度排序，还是在给「这段赚得少」排序？

## 交付物

| 件 | 路径 |
|---|---|
| 计算脚本 | `scripts/etf_book_phase_statistic_shape.py`（run / check / refresh / selftest） |
| 证据面 | `results/etf_book_phase_statistic_shape.json` |
| 人读页 | `research/ETF_BOOK_PHASE_STATISTIC_SHAPE.md` |

## 方法（零重跑：只读已冻结相位行）

- **输入** = `results/etf_book_phase_depth.json` 的逐相位行（3 臂 × 40 周期起点，每行带
  `top2_share` 与 `cagr_pct`），线 = `candidate_year_gate.TOP2_SHARE_MAX`（import，不重抄）。
- **控制腿**：用 `candidate_year_gate_phases.adjudicate` 在每个前缀上重算 3 臂 × 4 深度 = 12 个
  已发布读数；任一个 state/spread/margin/median 不一致即 `run` rc3 中止（读者看到的数不是我自算的）。
- **S1**：40 个起点上 `top2_share` 与该相位自身 `cagr_pct` 的 Spearman 秩相关，置换 p
  （20,000 次洗牌，固定种子 20261202）。
- **S2**：比率 > 1.0 的相位（只在年度之和很小时可能出现：最好两年之和超过全部）连同它们自己的年化。
- **S3**：深度 5/10/20/40 的极差 vs 四分位距（IQR）。前缀嵌套 → 极差按构造成单调不减，IQR 不是。

## 读数（证据面直接给出，非手抄）

| 臂 | 相位 | Y4 通过 | 比率中位 | 比率区间 | rho(比率,年化) | 置换 p | 极差 5→40 | 放大 | IQR 比 |
|---|---|---|---|---|---|---|---|---|---|
| nobond_vt08_adopted | 40 | 5/40 | 0.7857 | 0.6091..1.7711 | −0.755 | 0.00005 | 0.1161→1.1620 | **10.0x** | 1.29x |
| nobond_base | 40 | 8/40 | 0.8378 | 0.5615..1.9814 | −0.870 | 0.00005 | 0.2126→1.4199 | 6.7x | 0.95x |
| nobond_vt08_floor_050 | 40 | 7/40 | 0.7909 | 0.5973..1.8409 | −0.786 | 0.00005 | 0.1703→1.2436 | 7.3x | 0.97x |

比率 > 1.0 的相位（采用臂 4 个）自己的年化中位 **2.96%**，其余 36 个相位 **10.07%**。

判词（由冻结规则派生）：
- **Y4_TRACKS_WEAKNESS** —— 三臂同号、adopted 臂 rho=−0.755 / p=5e−05。
- **RANGE_GROWS_IQR_HOLDS** —— 极差放大 6.7–10.0 倍而 IQR 只动 0.95–1.29 倍。

## 复现性与负控

1. **控制腿**：12 个已发布深度读数逐个复现（state/spread/margin/median 全等）——`run` 与 `check`
   都跑这条腿，不一致即拒。
2. **selftest 15/15**：Spearman 端点（+1/−1/常数列返回 None）、置换检验正负控（确定性逆关系
   p<0.05；噪声 p=0.51 不显著）、前缀极差单调、比率>1 计数与其年化、判词双向可达（强关系→
   Y4_TRACKS_WEAKNESS；弱关系→Y4_SHAPE_NOT_ESTABLISHED；平极差→DISPERSION_INCONCLUSIVE）、
   live 腿（已发布深度读数仍可被 import 的 adjudicate 复现）、面记录来源 digest。
3. **页面负控实跑**：把页内 adopted 比率中位 0.7857 手改 0.7858 → `check` **rc=1** 并点名
   「page does not carry the rendered reading block verbatim」；复原 → rc0。
   **首版页面腿是子串断言，实跑负控时 rc=0（同一个数在页上出现两次，改一处仍能命中）——
   当场改成受检块逐字比对**（r2208/E685 同族：整页子串不是判据）。这条已写进 selftest 第 4b 腿。

## 未做（如实）

- 未改任何闸线、未把任何臂送进或送出「可采纳」——`candidate_year_gate` 与
  `candidate_year_gate_phases` 一行未动。
- 未跑「换分母」的对照臂（正收益年度之和 / 只算已完成年度）：需要为 40 起点各重跑一遍引擎，
  与舱内在跑的 S6 链抢 CPU，留作新的预注册问题。
- 未把本面接进 `Tools/s6_chain_bmc.py` 与 `smoke_test.py`（共享面，链在飞）＝r1282 族「孤儿面」，
  接线留干净窗。
- 未触及 CEO 页（`scripts/ceo_live_usage.py` 属共享面）。
- 全量冒烟（~950s）与全量 S6 链（446 腿）未跑——舱内已有链在跑，重跑即双写。

## 结论（可执行）

`UNADJUDICABLE_PHASE` 不是在说「这本书不稳定」：它说「40 个起点的极差比到线的距离还宽」，
而 40 个起点的极差本来就是 5 个起点极差的 7–10 倍（IQR 只动 1.3 倍以内）。同时这条线**与收益同向**：
赚得最少的 4 个相位（年化 2.44–4.42%）被读成「最集中」（比率 1.36–1.77），赚得多的相位反而不被拒。
所以在换掉分母（预注册后再跑）之前，Y4 不能单独承载采纳或拒绝的决定——这一条比「书的夏普是多少」
更能解释为什么供给地板一直红。

## 补记（供给面）

- 板上 `P1_cpu_fill` 红=STARVED（`research/CPU-WORK.json` 全部 done）：本轮没有为填时间造活，改为把下一个真问题写进 `research/WORK-BANK.json`（`y4_denominator_shape`，含 H1 控制/H2 一侧性/H3 深度稳定性三条判据与成本注记），并过 `scripts/queue_seed_gate.py`（无闭环族命中）。
- `sawtooth_basis_attribution` 仍标 queued 而已有判决页（r2381）：按 r2315 同族当场翻面为 answered（只改状态与指针，不重述数字）。
- 未把换分母的对照臂放上 CPU 目录：它要对 40 个起点重跑引擎（~120 次），与舱内在跑的 S6 链抢 CPU，留待链收官或干净窗。
