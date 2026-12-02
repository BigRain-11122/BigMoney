# r2403 · 答案簿的 10.25% 与账户的 3.05% 并排印上 CEO 页＋日词审计修绿

日期 2026-12-03 00:55–01:1x ｜ 机 bm-c ｜ 归属 dept: 工程/研究（页面读出面）

## 1. 本轮回答的问题

CEO 页 ⑪ 答案簿把两张 basis 卡印成 `GO · 年化 +10.25%`，读者会以为照这条规则能拿到
10.25%。而 r2400 已经量出：同一条冻结规则、同一批日子，**持有账户只读 3.05%**
（r2401 补上闲置半仓的 GC001 利息后 4.36%），差的这一截是 beta 的价。两个数各自都对，
但页面上从来只有前者。

第二个问题：`live_usage_day_words` 这条链腿长期红（本窗开工时实测 10 处日期没有规则、
3 处即将错配），页面日期审计是「核不了就不给绿」的，于是这条腿每次跑都红，没人付钱去修。

## 2. 做了什么（两件实物）

### 2.1 ⑪ 口径桥（`scripts/ceo_live_usage.py`）

`_basis_frame_bridge(cid)` 把两个面读成一行：

- `results/basis_timing_frames/FRAMES.json`：每品种 `carry_on_notional.geo_pp`（归因口径）
  与 `account.geo_pp`（持有账户）、`hedge_breakeven_pp`（对冲平衡价）；
- `results/basis_timing_cash/CASH.json`：`timing.with_cash.ann_pct`（补上现金腿后的账户）。

页面印出（实样，第 409 行）：

> IC 归因 +10.25%/年 vs 持有账户 +3.05%/年（补上现金腿 +4.36%）；IM 归因 +9.57%/年 vs
> 持有账户 +1.01%/年（补上现金腿 +1.79%）——那是归因口径，不是账户；差的这一截是 beta 的价，
> 对冲平衡价 IC 7.20pp/年、IM 8.57pp/年，超过就不如直接持有现在的账户。

三条工艺律：组级只印一次（两张卡共用同一规则与同一对面 → 印两遍＝同一测量卖两次，r1911，
`page_repeat_guard scan` 4 faces 0 repeated 实证）；数字全部从面读，不手抄；`answer_book_check`
探针把两个新面纳入 STALE 判定（任一更新即要求重画）。

### 2.2 日词审计修绿（`scripts/live_usage_day_words.py`）

补 5 条 `CLAIM_RULES`，覆盖四类长期债务：

| 句子 | 规则映射字段 | 性质 |
|---|---|---|
| ⑪ 口径桥出处（FRAMES 戳） | `answer_book.frame_bridge_generated/_cutoff` | 本轮新增（先加面字段再映射） |
| ⑦ 现金腿出处（CASH 戳） | `carry_cash_leg.source_generated/evidence_cutoff` | r2402 遗留 |
| ⑩ 「本面截止 X 落后本书 Y」 | `cb_sleeve_today.cutoff` + `etf_book.last_bar` | 遗留 |
| ⑥ 「本场 X」净值无法定日 | `freshness.expected_bar`（**不是** `day`——页面在收盘后画，本场=bar 场） | 遗留 |
| ③ 上一代名单三个日期 | `recommendation.track_previous.*`（**不是** `track`——track 是新一代） | 遗留 |

两次自捕：① 首版把 `cushion_style` 当键名，实际 payload 键是 `cb_sleeve_today` → `unverifiable` 1；
② 首版把「本场 2026-12-02」映射到 `day`（页面日 12-03）→ `mismatch` 1，正解是 bar 场。

## 3. 验证（全部实跑）

```
python scripts\ceo_live_usage.py selftest        → ALL PASS（含新增 3 腿：
  桥接两数来自面 · 负控：把 FRAMES 的 carry 改 1pp 后桥接跟着动 · 组级只印一次）
python scripts\ceo_live_usage.py                 → 页面重生成（LIVE-2026-12-03 + latest 孪生）
python Tools\page_repeat_guard.py scan           → 4 faces, 0 repeated
python scripts\live_usage_day_words.py check     → PRINTED_DATES_AGREE
                                                   170/170 ok · 0 mismatch · 0 unmapped
python scripts\live_usage_day_words.py selftest  → 35/35
python Tools\s6_chain_bmc.py --only=/ceo_live_usage,ceo_page_answer_book,live_usage_day_words 2403
                                                  → chain 3/3 rc0
```

负控实跑：把 `FRAMES.json` 复制一份把 IC carry +1.0 → `_basis_frame_bridge` 返回值跟着 +1.0
（硬编码数字会过第一条腿、死在第二条）。

## 4. 诚实未完成

- 桥接行只覆盖 IC/IM（在带内的两个品种）；IF/IH 的面里也有同结构读数，但它们在答案簿里
  本来就没被推到下单这一步，本窗没扩。
- 日词审计仍有 12 处 `identifier`、7 处 `quoted_producer_sentence`、1 处 `receipt_ledger`
  分桶（有理由不核，按 r1674 契约计数照印，不算绿）。
- 全量冒烟本窗在跑（`results/_r2403_smoke.out`），收官数字见轮报告。

## 5. 复跑

```powershell
python scripts\ceo_live_usage.py selftest
python scripts\ceo_live_usage.py
python scripts\live_usage_day_words.py check
python Tools\page_repeat_guard.py scan
```
