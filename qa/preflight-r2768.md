# QA — ETF 书预飞检查器（r2768 bm-c）

正身：`scripts/etf_book_preflight.py` · 产物 `results/etf_book_preflight.json`
性质：只读聚合面（零网络、零引擎、零判据新增），把「今天能不能/该不该动这本书」压成一屏。

## 它回答的七个问题（每条给 PASS/WARN/FAIL/UNMEASURED + 用它判的那个数）

| id | 问题 | 面 | 今天读数 |
|---|---|---|---|
| order_base | 票面的 k 是不是从一个活着的 base 推出来的 | `results/etf_book_order/latest.json` | UNMEASURED（尚无已执行账户：k 就是规则值） |
| admission_decision | 生产书过不过三把否决尺 | `results/etf_book_year_gate/YEAR-GATE.json` | PASS — ADMIT · oos_sharpe 1.736（线 0.70）· CAGR 11.42%（线 6.0%）· 1M 档 0.8766% ADV（线 1%） |
| candidate_funnel | 有没有新候选能进这个家族 | `results/etf_book_admission_gap.json` | WARN — 0/4 过第一门（扩张池空，不影响生产书） |
| capital_fit | 要的钱装不装得下 | `results/etf_book_capital_confirmation.json` | PASS — strict ceiling ¥13,881,650 · 每 1 元可投 0.4021 元 |
| brake | 回撤刹车有没有真的用过 | `results/etf_book_brake_sensitivity.json` | WARN — 铁月刹从未触发，不得当保护展示 |
| do_or_wait | 今天有没有欠着的事 | `results/etf_book_do_or_wait.json` | PASS — NOTHING_OWED_TODAY |
| cutoff_spread | 这页引的各面相差几天 | 上述各面 | PASS — 极差 2 天（最旧 2026-12-09） |

总判词 **WARN_PASS rc=0**：无 FAIL；两条 WARN 与一条 UNMEASURED 都是「必须被点名、不得折进零账单」的状态。

## 判据与坑（写进来是为了下一个人不再踩）

1. **三态不够，要四态**：面缺失或决定字段缺失 = UNMEASURED，永不当 PASS（r1850 族）。
2. **休眠的闸是 WARN 不是 PASS**：刹车从不触发，意味着这本书没有可用的回撤保护，不是「零回撤事件」（r2570 族：未标定的腿必须单列）。
3. **同名两面问的是两件事**（本卡首跑实弹）：`etf_book_admission_gap.json` 自己写着 "neither admits nor refuses anything"，它答的是「每个被日历拒绝的候选，三道门哪道关了」。首版把它当资本门，直接报出一条**假 FAIL**。正法：资本门读 `YEAR-GATE.json::decision`（三把否决尺），funnel 单独成条。已用自检腿 L7/L7b 钉死。
4. **同一个 `stale` 词覆盖两种事实**（本卡第二实弹）：`base_status=stale` 既可能是「活账户的 base 落后了」（缺陷），也可能是「这本书从未执行过一次」（未开闸，k 就是规则值）。判据取后者三键同证（`base_bar=None` + `base_k_executed=None` + sizing_reason 含 no executed account）→ UNMEASURED；其它 stale → FAIL。自检 L1/L1b 钉死。

## 验证

- `python scripts/etf_book_preflight.py --selftest` → **19/19 ALL PASS**（合成面，不读真实树）
- `python scripts/etf_book_preflight.py` → rc=0，WARN_PASS，产物落 `results/etf_book_preflight.json`
- 退出码契约：0 = PASS / WARN_PASS / PASS_WITH_GAPS；1 = 有 FAIL；2 = 全部未量到（机制故障）

## 怎么用

开盘前或任何一次要「按这本书动手」之前跑一次；看到 FAIL 就停下来读 `why` 与 `reading`，
看到 UNMEASURED 就去查那一面在不在盘上。它不是准入判决、不重定价、不动任何生产件。
