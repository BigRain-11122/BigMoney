# ETF 复合书 · 一张单两段话，一本书

会话 `2026-11-30`｜票 `TICKET-2026-11-30.json`｜上游 `results/etf_book_swap_trigger.json`

**两段合成一笔**：换票在裁剪后手数上重算，整手取整剩下的零头留在现金腿。

## 你到底要下单的是什么（净额单）

| 方向 | 代码 | 价 | 手数 | 金额 | 为什么 |
|---|---|---|---|---|---|
| **SELL** | 510760 | 1.282 | 673 | ¥86,279 | swap 510760 → 530060 (r1466 verdict ACT_ON_THIS_BAR), sized on the trimmed 673 lots |
| **BUY** | 530060 | 0.931 | 926 | ¥86,211 | merged buy for 510760 |

## 换票的钱是照着哪一版账算的（重算）

| 换出腿 | 换到 | 下单手数 | 裁剪后手数 | 占比 | 票面收益 | 裁剪后账面收益 | 高估 |
|---|---|---|---|---|---|---|---|
| 510760 | 530060 | 673 | 673 | 100.0% | ¥683 | ¥683 | **¥0** |

- 读法：换票面的收益按**下单量**定价，额度裁掉的那一部分不会再交易，所以它的收益也不会发生。合计高估 ¥0——这才是你这张单真能拿到的数。

## 执行完之后这本书长什么样

| 代码 | 手数 | 价 | 金额 | 占风险腿 |
|---|---|---|---|---|
| 159519 | 505 | 1.708 | ¥86,254 | 20.0% |
| 159655 | 447 | 1.929 | ¥86,226 | 20.0% |
| 512040 | 724 | 1.192 | ¥86,301 | 20.0% |
| 513690 | 778 | 1.109 | ¥86,280 | 20.0% |
| 530060 | 926 | 0.931 | ¥86,211 | 20.0% |

- 风险腿 ¥431,272（k=0.431272）；额度下限 k=0.431646 → **在额度内**；现金 ¥568,728
- 整手取整零头 ¥68 留在现金腿，不重分配。
- 最宽的一只是 **512040**，占风险腿 **20.0%**：这个数字看着刺眼，但它是把两只同一篮子的票合并的结果——独立篮子数 5 → 5（未变），集中度要用篮子数读，不是票数。

## 不能从这张面读出来的

- the merged name's share is a share of the risk book, not of NAV: it carries the same basket as the two legs it replaced, so the number of independent baskets is printed beside it and is what the concentration reading should use
- swap benefits are re-scaled linearly with notional (the gap face prices them as a percentage of the traded amount); fees, tracking difference and FX-hedge policy between the two tickers are still not priced
- the netted order is lot-rounded at the sibling's close on the priced bar; intraday execution will move both the proceeds and the bought lots

- 出处：`scripts/etf_book_swap_stack.py`；上游 `results/etf_book_swap_trigger.json`（换票面）与票面 permission 块（同一份裁剪算术，不另算一遍）。
