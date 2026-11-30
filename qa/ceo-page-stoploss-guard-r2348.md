# r2348 · 「止损不是免费保险」这句话必须上得了 CEO 页，也不许悄悄消失

本卡是本轮（r2348，bm-c）的验收证据。承 r2344/r2345 已发布的两张面：

| 面 | 读数 | 判词 |
| --- | --- | --- |
| `results/etf_book_holder_patience.json`（2020 后） | 拿住 11.37%/年、最深 -10.21%；20 条里触发 8 条，全部扣钱 | `EVERY_RULE_IN_THE_GRID_COSTS` |
| `results/etf_book_holder_patience_pre2020.json`（2015-2019） | 拿住 5.98%/年、最深 -16.06%；20 条里触发 16 条，只有 `stop10_cool63` 赚回 +0.48pp | `SOME_STOP_HELPS` |

## 这一轮补的是什么

两张面早就有了，缺的是**读者那一页**和**它不会退回去的保证**：

1. `scripts/ceo_live_usage.py` ⑩d 节把两段并排印出来（2020 后：全扣钱；2020 前：只有一条赚回 +0.48pp），
   并明确写「判词不是这本书的属性，是这段行情的属性」。
2. **新增三条自检腿**（r2348），把这句话钉死在页面上：
   * `the page prints the 2020 replay that turns a verdict into a period` —— 面在，句子必须在
     （`买止损本来是为了 2018 那种年份` + 起止日期 + 最好规则名）。
   * `a missing pre-2020 replay prints a reason, never the lived verdict` —— 面缺，必须写
     「2020 年前那条路径的面没产出，这一问本节不印数（缺面不读 0）」，且不许把 2020 后的句子留下顶替。
   * `a missing patience face drops the 2020 replay too` —— 父面缺，整节连 2020 前那句一起撤。
3. `research/BEHAVIOR_GUARDRAILS.md` 附注：护栏四条不动，只关掉一个读法——「本书 8/10/15% 标准止损一次没触发」
   量的是**书的高水位**，跟单者量的是**他的入场价**，晚入场的人会在书没触发的位置被打出去。

## 判据（可复跑）

```
python scripts/ceo_live_usage.py selftest      -> selftest: ALL PASS（含上述三条 r2348 腿）
python scripts/etf_book_holder_patience.py check        -> CHECK OK, page==face
python scripts/etf_book_holder_patience_pre2020.py check-> OK: two windows, controls reproduced, page block matches
python Tools/s6_chain_bmc.py --round 2347 --only=holder_patience,holder_patience_pre2020,ceo_live_usage
                                                       -> chain: 3/3 rc0
```

页面实物：`docs/live_usage/LIVE-2026-12-01.md` ⑩d 节（含 `买止损本来是为了 2018 那种年份`、`SOME_STOP_HELPS`）。

## 为什么这三条腿是负控而不是复述

两条负控腿各喂一个**被改坏的 payload**（`pre2020=None` / `present=False`）给同一个 `render_md`，
断言坏的那一版里句子消失且留下理由。也就是说：同一个判据在两个不同输入上给出两种答案——
它会被证明会说话，不是一句永远为真的装饰（r1282 族）。

## 诚实面

* 只测了同一张 20 条规则网的两个原生起跑窗口；2020 前那段是幸存者面板（今天还在上市的 ETF）。
* 赎回按当日收盘成交、冷却期满满仓回来、赎回期现金记 0%——对止损规则偏乐观，已在页面印出。
* +0 次试验、不入试验账本、不动成员文件、不给任何资金决定下判词。
