# r2863 — 两张停在 12-04 的相位面重发到 12-18（链外，S6 不覆盖）

- 面：`results/etf_book_phase_k_curve.json` · `results/etf_book_phase_pairing.json`
- 脚本：`scripts/etf_book_phase_k_curve.py` · `scripts/etf_book_phase_pairing.py`
- 卡片：`research/ETF-BOOK-PHASE-K-CURVE.md` · `research/ETF-BOOK-PHASE-PAIRING.md`
- 改前（实测）：两面 `--check` 均 `STALE face cutoff 2026-12-04 != panel last bar 2026-12-18` rc3（r2862 已点名「链外、未动」）

## 怎么重发的

- `pythonw scripts/etf_book_phase_k_curve.py run --workers=8`（pid 19224）与 `pythonw scripts/etf_book_phase_pairing.py run --workers=8`（pid 17648），分离进程并行，各 `[pool] 20/20 cells`，14:00:03 起，14:02:54 / 14:02:57 落盘（≈2m50s）
- 两面各 20 次整段生产引擎调用（N5/R20/10bp/8% 波动目标，收盘决定→次日开盘成交），同一 20 相位集

## 改后读数（evidence_cutoff 2026-12-18）

### phase_k_curve — `DIVERSIFICATION_PAYS`（未翻）

- 五本抬最差起点 **+5.15pp**（门槛 3.00）· 中位 **+0.96pp**（容差 −0.50）
- K=1：中位 8.87% · 最差 4.06% · 最好 12.27% · sd 2.34pp · Sharpe 0.873 · 回撤 −13.13%
- K=4：中位 **9.90%** · 最差 9.30% · Sharpe **1.100** · 回撤 −10.66%
- K=2：中位 9.58% · 最差 8.41%；K=10：9.58 / 9.41；K=20：9.61 平（sd 0）
- 换手平权 ok（最差相对偏差 0.23% < 2%）
- 12-04 首版对照：最差 4.25→4.06、最好 12.78→12.27、中位 8.87→8.87、K=4 中位 9.98→9.90、最差 9.39→9.30

### phase_pairing — `PAIRING_NEUTRAL`（未翻）

- Δ 中位 **+0.715pp**（叠书 9.58 vs 单本 8.87）；sd 比 0.38 ≤ 0.70 过；最差格 +4.35pp ≥ 0.50 过；被 `|Δ| ≤ 0.50` 对称项挡下（判据缺陷已在卡里登记，本轮不改判据）
- 生产日历 offset 0：11.52%（20 个日历里第 5 好）；最好 offset 2 = 12.27%，最差 offset 12 = 4.06%
- 20 相位等权：9.61% / Sharpe 1.101 / 回撤 −10.25%
- 叠书换手 == 单本换手（0.01284/bar，same_toll true）
- 12-04 首版对照：offset0 11.62→11.52（名次 2→5）、单本中位 8.87→8.87、sd 2.38→2.34、叠书 sd 0.85→0.89

## 验证

- `python scripts/etf_book_phase_k_curve.py --check` → `OK cutoff 2026-12-18 == panel last bar, 6 K curves (1/2/4/5/10/20), verdict DIVERSIFICATION_PAYS, turnover parity ok` rc0
- `python scripts/etf_book_phase_pairing.py --check` → `OK cutoff 2026-12-18 == panel last bar, 20 singles / 20 pairs, verdict PAIRING_NEUTRAL` rc0
- `--selftest`：15/15 · 9/9
- 卡片数字按新 JSON 逐项更新（未改判词、未动预注册）

## 限制与下轮

- 这两张腿**不在** `Tools/s6_chain_bmc.py` LEGS 里 → 每换一根 bar 就会再陈旧；本轮链在飞（leg 143 起 checkonly sweep）不动链文件，接线留到下轮链空闲时做（顺序/腿数会被 resume 校验，禁止在跑到一半时改 LEGS）
- 同轮全量 S6 链 leg 143 `chain_contract_checkonly_audit` 以 900s 预算跑到 81/262 → 判词 `INCOMPLETE_SWEEP`（红 2：lane_source_truth SOURCE_BLOCKED / etf_book_forward SILENT_FREEZE；超时 3：event_exec_gate / etf_book_spanning / etf_sign_enum），余 178 条未探
