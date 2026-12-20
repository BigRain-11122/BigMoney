# 下一根决策 bar 是哪一天

```json
{
 "artifact": "etf_book_next_decision",
 "calendar_last": "2026-12-31",
 "calendar_source": "data/exchange_calendar.csv",
 "caveats": [
  "网格只回答「下一次重排是哪一天」，它对此外的事（触发面、过路费、折扣兑现）一无所知，也不替它们作证。",
  "相位取自已发布的 last_decision_bar（别人已经落账的事实），不是本面自选；官方日历原点的同相位只是交叉核对，两者不一致时以锚点为准并披露。",
  "账本里 k 的变动只作行为样本列出：它动在哪一天，不等于那一天该决策（也可能是规则内的风控改档），本面不据此判对错。",
  "日历里没有的日期一律不印；读不出的面列 unreadable，不按 0 或最近日期顶替。"
 ],
 "claims": [
  {
   "agrees": null,
   "bars_from_sheet": null,
   "face": "results/etf_book_production/latest.json",
   "key": "sheet.bars_until_next_decision",
   "name": "production_sheet",
   "note": "官方日历没有越过 2026-12-18 的第 13 个交易日",
   "on_grid": null,
   "printed": null,
   "unreadable": "calendar ends at 2026-12-31"
  },
  {
   "agrees": null,
   "bars_from_sheet": -7,
   "face": "results/etf_book_rebalance_permission.json",
   "key": "decision_date",
   "name": "cut_permission",
   "note": "权限面自己签的决策日",
   "on_grid": true,
   "printed": "2026-12-09"
  },
  {
   "agrees": null,
   "bars_from_sheet": null,
   "face": "results/etf_book_swap_units.json",
   "grid": 20,
   "key": "next_decision_bar.bar",
   "name": "swap_section",
   "note": "面里的 next_decision_bar.bar 是空的",
   "on_grid": null,
   "printed": null,
   "unreadable": "next_decision_bar.bar=None"
  }
 ],
 "evidence_cutoff": "2026-12-18",
 "grid": {
  "anchor_bar": "2026-12-09",
  "anchor_on_calendar": true,
  "anchor_source": "results/etf_book_production/latest.json#sheet.last_decision_bar",
  "as_of": "2026-12-18",
  "bars_away": null,
  "crosscheck": {
   "agrees": null,
   "next_bar": null,
   "note": "两条规则都排不出下一根（日历尾部不足一个网格周期），这不是一致",
   "rule": "official calendar origin mod rebal == 0"
  },
  "grid_source": "import",
  "next_bar": null,
  "phase": 0,
  "projection": {
   "assumed_closures": {
    "2027-01-01": "元旦"
   },
   "covered_sessions": 9,
   "date": "2027-01-07",
   "later_if_one_more_closure": "2027-01-08",
   "missing_sessions": 4,
   "needed_sessions": 13,
   "note": "推算只会后移不会提前：官方日历公布下一年的休市安排前，实际日期 ≥ 推算日，每多一个未公布的工作日休市再后移一个交易日。",
   "projected": true,
   "rule": "官方日历尾之后的交易日 = 周一至周五，减去已公布的固定休市日"
  },
  "rebal": 20,
  "why": "官方日历止于 2026-12-31：从 2026-12-18（第 8788 根）起只剩 9 个交易日，排不到下一个相位日（每 20 根一次）——日历推进越过下一个相位日后再问"
 },
 "inputs_digest": {
  "data/exchange_calendar.csv": "e393f45ff7137bdd",
  "results/etf_book_order/ledger.jsonl": "23177cf16e5421e0",
  "results/etf_book_production/latest.json": "336a1e933b2ffeae",
  "results/etf_book_rebalance_permission.json": "81a98a75655a2f7e",
  "results/etf_book_swap_units.json": "6a8bfca886de8e34",
  "scripts/etf_book_next_decision.py": "bb48ef67f4fea8a4",
  "scripts/etf_book_order.py": "0ba1f6e7a4fc2946",
  "scripts/exchange_calendar_audit.py": "b705a451c2709dd0"
 },
 "ledger_trace": {
  "bars": [
   "2026-08-21",
   "2026-09-18",
   "2026-10-26",
   "2026-11-02",
   "2026-11-23",
   "2026-11-30"
  ],
  "first": "2024-01-02",
  "last": "2026-12-11",
  "n_moves": 37,
  "off_grid": [
   "2026-08-21",
   "2026-09-18",
   "2026-10-26",
   "2026-11-02",
   "2026-11-23",
   "2026-11-30"
  ]
 },
 "off_grid_claims": [],
 "projection": {
  "assumed_closures": {
   "2027-01-01": "元旦"
  },
  "covered_sessions": 9,
  "date": "2027-01-07",
  "later_if_one_more_closure": "2027-01-08",
  "missing_sessions": 4,
  "needed_sessions": 13,
  "note": "推算只会后移不会提前：官方日历公布下一年的休市安排前，实际日期 ≥ 推算日，每多一个未公布的工作日休市再后移一个交易日。",
  "projected": true,
  "rule": "官方日历尾之后的交易日 = 周一至周五，减去已公布的固定休市日"
 },
 "sentence": "下一根决策 bar 读不出来：官方日历止于 2026-12-31：从 2026-12-18（第 8788 根）起只剩 9 个交易日，排不到下一个相位日（每 20 根一次）——日历推进越过下一个相位日后再问。按相位还差 13 个交易日，日历尾之后再走 4 个交易日；按「周一至周五，减去已公布的固定休市日」推算**最早**是 2027-01-07（已扣 2027-01-01 元旦）。这是推算不是官方日期：官方日历公布下一年后以此为准，且推算只会后移——每多一个未公布的工作日休市就再后移一个交易日（下一位 2027-01-08）。",
 "verdict": "UNKNOWN",
 "worst_gap_bars": null,
 "wrong_claims": []
}
```


## 下一根决策 bar 是哪一天（r1536）
- **这一问答不了**：官方日历止于 2026-12-31：从 2026-12-18（第 8788 根）起只剩 9 个交易日，排不到下一个相位日（每 20 根一次）——日历推进越过下一个相位日后再问。不拿最近一根 bar 顶替。
- **官方日历之外的推算**（不是官方日期）：还差 **13** 个交易日，日历尾之后再走 **4** 个；按「周一至周五、减去已公布休市」推算最早 **2027-01-07**（已扣 2027-01-01 元旦），下一位 2027-01-08。推算只会后移——每多一个未公布的工作日休市再后移一个交易日。

