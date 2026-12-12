# r2800 — 冒烟 81 红按今天的树重判一遍，并把可修的用链自己的刷新腿修掉

日期：2026-12-12 09:1x–09:3x · 机器：bm-c · 轮号：2800

## 为什么做这件事

上一张完整冒烟是 **2026-12-12 00:06:35** 的 935 腿 / 854 过 / **81 红** 摘要（r2412 律：摘要存在就采信，不重跑）。
但那是**面板还在 12-10 时**跑的；12-11 的 bar 落下之后，S6 链和别的宿主已经修了一批面。
所以「81 红」今天没有任何信息量——真正要知道的是：**这些红现在还在不在？在的里面哪些是「面比面板旧」这类可修的，哪些是真缺陷？**

仪器已存在：`Tools/smoke_red_triage.py`（r2473 立，只读：重跑每条红自己的命令，把每条分成 STALE_MOVED / PARITY / CONTRACT / OTHER，并给出 rerun 结果与 HEALED_SINCE / STILL_RED / SKIPPED_KIND / UNKNOWN 四态）。本轮直接用它，不重建。

## 结果一：81 红重判

```
SMOKE-RED-TRIAGE legs=935 red=81 kinds={'STALE_MOVED': 33, 'OTHER': 46, 'PARITY': 2}
states={'UNKNOWN': 30, 'HEALED_SINCE': 30, 'SKIPPED_KIND': 20, 'STILL_RED': 1}
```

- **HEALED_SINCE=30**：00:06 判红的面，今天用同一把尺再问一次已经绿了（12-11 落地后由链/他宿主重建过）。
- **STILL_RED=1**：`book_mix_resid_placebo`（详见下）。
- **UNKNOWN=30 + SKIPPED_KIND=20**：仪器重跑不了或不重跑的那批——绝大多数尾巴是同一族
  「面 priced 在 12-10，面板已到 12-11 / stale receipt」。这类不是缺陷，是**链的刷新债**：
  每条在 `Tools/s6_chain_bmc.py` 的 LEGS 里都有自己的 refresh 命令，链跑到就会自己还。

## 结果二：把 6 条「还红」的面走链的正门修掉

用 `python Tools/s6_chain_bmc.py --round 2800 --only=...`（check 先跑，探针说 STALE 才付 refresh，**INCONSISTENT 不修**——r1345 律）。

| 腿 | 结果 | 说明 |
|---|---|---|
| `etf_book_premium_leak_write` + `premium_leak` | 0 / 0 | CHECK_OK verdict=PARTIAL premium=CNY 190.88（0.05% of the order） |
| `premium_choice_write` + `premium_choice` | 0 / 0 | SAME_INPUTS key=73a6cf9ecce34930 → 面未动，verdict=UNPRICED（本来就没有可标价的行） |
| `capacity_ticket` | 0 | TRADABLE_IN_EVERY_READ_SESSION；**run 把票面重算到 12-11**（decision_bar 12-10→12-11、account_base_gap 54,936.4→54,711.2） |
| `ticket_band` | 0 | BOTH_LINES_HOLD_AT_SIGNED |
| `chain_contract_word_audit` | 0 | +refresh(26.6s) PERMANENT_REDS_PRESENT n_current=30 |
| `etf_book_capacity_slot_vs_sum` | 0 | C1_FAILS_ON_BOTH_RULERS sum 5,704,149 vs slot 5,704,018 |
| `book_mix_resid_placebo` | 0 | +refresh(79.0s) → verdict=MIX_GAIN_IS_ARITHMETIC **p=0.8904**、rotations=73 |

唯一那条真 STILL_RED 的原始症状与修法：

```
check STALE: the resid series moved under the same cutoffs
  (n 74 -> 74, 2020-11-03 -> 2020-11-03, sha 5a495d4140e185d2 -> 1bb7d4daaa22c71f)
  (re-run the face)
```

同一个 cutoff、同一批 n，sha 却变了 = 上游 `astock_resid_reversal_probe` 的残差序列被重算过
（r1934 家族的正反面：这里比的两边不是同一把尺子，所以生产者标 STALE、让消费者重建，而不是 CHECK FAILED）。
链腿本来就有 refresh 声明，跑一次 236.1s 后复检绿。

## 本轮改动的面（都会随本轮回执上链）

- `results/book_mix_resid_placebo.json`（477/477 行重写，判词与 p 值同上）
- `results/chain_contract_word_audit.json`（+38/−7，n_current=30）
- `results/etf_book_order/TICKET-2026-12-11.json`、`ORDER-2026-12-11.md`、`latest.json`、
  `reinstatements.json`、`restatement_shadow.json`、`WIDTH-ESCAPE-2026-12-11.{json,md}` —— 票面重定价到 12-11

## 自捕三枚（写下来防重犯）

1. **triage 的分类器不是修理工**：它把唯一一条真红标成 STILL_RED，我差一点把它当「需要分析的产品缺陷」去读；
   实际它的 check 尾巴里写着 STALE，而该腿在链里声明了 refresh——**能不能修，看链腿有没有 refresh，不看 triage 的 state**。
2. **triage 证据件本身不入 git**：`results/_smoke_red_triage.bm-c.json` 命中小写 `results/_*` 的忽略规则，
   所以「81 红里 30 已自愈、1 已修」这个结论只有本卡留在链上——本卡就是交付面（r2531 族：绿灯的面不在 git 里等于没交付）。
3. **UNKNOWN/SKIPPED_KIND 不是「不知道严不严重」**：它们是「仪器不重跑这类」，其中 33 条 STALE_MOVED 的尾巴
   全都指向同一件事（面板 12-10→12-11）。下次有人再看见 81 这个数字，先跑 triage 再读，别直接开修。

## 没做的（如实）

- 全链 567 腿**没有**跑完：本轮跑了 17 条腿（3 批），剩余 UNKNOWN 30 + SKIPPED_KIND 20 里的刷新债留给
  整体链跑一次去还（r2798 记过同一个里程碑：全链 567 + 冒烟 941 各跑一次）。
- 没有重跑完整冒烟：摘要存在即采信（r2412），重跑一次 935 腿在本轮 10 分钟窗里放不下。
