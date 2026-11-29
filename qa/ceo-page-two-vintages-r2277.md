# QA 卡 — ceo_page_two_vintages（r2277 bm-c）

- 面：`scripts/ceo_page_two_vintages.py` → `results/ceo_page_two_vintages.json` + `research/CEO-PAGE-TWO-VINTAGES.md`
- 触发：CEO 一页纸 §③ 同四行内印了两个「六员现金」
  - 上行（`results/paper_export/latest.json`，2026-11-28 22:20:14）**¥3,345,806**
  - 下行（`results/paper_cash_value.json`，2026-11-28T11:33:45）**¥3,707,316**
- 本轮答案：**判词 `ONE_PAGE_TWO_VINTAGES`** —— 同一节、同一种名字的钱，两个数；下行的输入指纹已不是今天的导出（`inputs.export.sha256 = 0aceacd2…` vs 今日 `fd4b590b…`），它量的是 **11-27 那次升级（半仓补满）之前**的现金。

## 实测（2026-11-29 17:0x，evidence_cutoff=2026-11-27）

| 量 | 值 |
|---|---|
| 现金 上行−下行 | **-361,509.77 元** |
| 持仓 上行−下行 | **+327,270.95 元** |
| 权益 上行−下行 | **-34,238.82 元**（= 现金 + 持仓变动，逐分闭合） |
| 下行印的「占权益」 | **62.468%**，而它上面那两个数的比是 **56.70%**（差 5.77pp） |
| 同一利率压在今天的现金上 | **¥59,187/年**；页面印 **¥65,582/年** → 多算 **¥6,395/年** |

谁动了（两次打印之间，现金 → 持仓）：COMPOSITE-CE-02 −133,539 / ENGULF-CE-01 −113,276 / VOLATILITY-CE-01 −105,949 / COMPOSITE-CE-01 −3,196 / DROUGHT-CE-01 −5,550 / NEEDLE-DE-01 0。六户合计 −361,510。

## 硬事实（都可机械复核）

1. `results/paper_cash_value.json` 的 `inputs.export.sha256` 与今天 `results/paper_export/latest.json` 的 sha256 **不等** → 它读的不是今天这份导出。这是 r1311「记录输入指纹的面，输入一变就当陈旧」的直接适用面。
2. 逐户数值与 `results/paper_slot_restatement_audit.json` 对同一个 cutoff 的 **6 对打印** 逐分相合（Δ持仓 327,270.95 / Δ权益 -34,238.82）→ 两次打印的身份不是本面猜的，是被已经判过那次重述的面三方对上。
3. 上行的 `generated_from_state_updated = 2026-11-28 22:20:14`；下行的 `asof = 2026-11-28T11:33:45+08:00` → 中间隔着那次重述。
4. 页面上的两行都在 §③ 的同一段里（本面按节切片读文本，不整页匹配，r2208 形）。

## 验证

- `--selftest` **12/12 PASS**
  - L1 两次打印 → `ONE_PAGE_TWO_VINTAGES` + 现金差 361,509.77
  - L2 现金相等且指纹相合 → `ONE_PAGE_ONE_VINTAGE`
  - L3 **指纹相合但钱不同 → `PARTIAL_MISMATCH`（不许按陈旧放过）**
  - L4 缺现金面 → `UNREADABLE` + check rc3，且页面不出现 `¥0`
  - L5 `--check` 新面 rc0 / 手改一位 Δ 即 rc4
  - L6 页面可从面渲染并自带判词与两个出处
  - L7 页面只印一行 → `PAGE_PRINTS_ONE_SOURCE_FACE_STILL_STALE`（读者安全分支）
  - L8 逐户表闭合到头条三个差额
  - L9 修正后的闲钱年值 = 利率 × 今日现金；多算额 = 印出 − 修正
  - L10 对照面若对不上 → `crosscheck.agrees=False` 被点名，不默认放行
  - L11 节切片不借别的节的同一个金额自证
  - L12 页面 JSON 缺失 → `UNREADABLE` + check rc3
- `--check` **rc0**（重算与已发布面逐字段一致；页面逐字等于面渲染）

## 本轮自捕（已修）

1. **判词优先级放错了**：首版把「页面印了两个数」写在「指纹相不相合」之前，于是「指纹相合、钱却不同」也会被叫成 `TWO_VINTAGES`——那是用「读者更旧」这个理由去原谅一次算术分歧（r1789 族：宽宥词会训练读者忽略真缺陷）。L3 腿当场抓出，改为 **指纹相合一律 `PARTIAL_MISMATCH`**，只有指纹不同才允许「两次打印」的解释。

## 未做 / 未验证（如实）

- 本面**不改页面**（`scripts/ceo_live_usage.py` 与 `docs/live_usage/*` 是共享面，本轮同宿主竞争探针 rc=3）。下行可怎么修只在「读者该怎么办」里给建议，落地归共享面窗口。
- `results/paper_cash_value.json` 本身未重算（同样是共享产出面，且它是 bm-c 车道面，但本轮只做新增文件面）。
- 「哪一次打印才是对的」不归本面：那是 `paper_slot_restatement_audit`（`HALF_SLOTS_WERE_FILLED_IN`，6 行，成本 318,699.95）已经判过的事。
- 券商最小申报金额/回购门槛未核验，折算沿用同一条已发布的车（GC001 daily roll 1.769%/年）。
- 只查了 §③ 这一族「六员现金」；§⑥ 里另一本书的现金（¥565,344 等）是另一个对象，未纳入。
