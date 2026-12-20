# 两千万该往哪放：ETF 书 + 股指基差腿

updated 2026-12-20T12:53:49+08:00 | evidence_cutoff 2026-12-18 | 机器生成，勿手改（`scripts/capital_two_legs.py`）

## 一句话

二十亿以下，钱不是瓶颈——**瓶颈是 ETF 书自己最紧那天的成交额**。2,000 万里只有 **6,944,444 元**能进 ETF 书（全决策日最低、5% ADV），其余 **13,055,556 元**进基差腿；两腿合计预期 **1,379,628 元/年（6.90%）**。

## 两腿的读数（各自的面，各自的尺子）

| 腿 | 年化读数 | 容量 | 尺子 |
|---|---|---|---|
| ETF 书 nobond_vt08 | **10.32%** | **6,944,444 元**（全决策日最低）/ 12,019,231 元（九成日子 p90） | 10bp/边、次日开盘成交、5% ADV |
| 股指基差（IC/IM/IF/IH） | **5.08%** | 4,323,878,490 元 | 1% ADV + 5% OI |

## 资金阶梯（先填利率高的那条，各自封顶）

| 资金 | 进 ETF 书 | 进基差腿 | 合并不下 | 合计年收 | 混合年化 | 谁在卡 |
|---|---|---|---|---|---|---|
| 5,000,000 | 5,000,000 | 0 | 0 | 516,000 | 10.32% | none |
| 10,000,000 | 6,944,444 | 3,055,556 | 0 | 871,828 | 8.72% | etf |
| 20,000,000 | 6,944,444 | 13,055,556 | 0 | 1,379,628 | 6.90% | etf |
| 50,000,000 | 6,944,444 | 43,055,556 | 0 | 2,903,028 | 5.81% | etf |
| 200,000,000 | 6,944,444 | 193,055,556 | 0 | 10,520,028 | 5.26% | etf |
| 1,000,000,000 | 6,944,444 | 993,055,556 | 0 | 51,144,028 | 5.11% | etf |
| 5,000,000,000 | 6,944,444 | 4,323,878,490 | 669,177,066 | 220,283,216 | 4.41% | both |

## 如果按「九成日子」报价，而不是按最紧那天

同一笔 2,000 万：ETF 书可进 **12,019,231 元**（p90），基差腿 7,980,769 元，合计 **1,645,648 元/年（8.23%）**——比最紧口径多 **266,020 元/年**。这多出来的钱买的是「十个决策日里可以有一天装不下」，不是更好的策略。

## 这张面没做的事（照实写）

- leg returns are published backtest readings, not a promise; the ETF leg is 10.35%/yr under entry_lag=1, the carry leg is its published net carry rate
- correlation between the two legs is not modelled: blending two rates into one number assumes both legs earn their own rate regardless of the other
- futures margin funding cost is not charged (same caveat as the capacity face)
- the ETF leg's binding capacity is the WORST decision day at 5% ADV; promising the p90 number instead is printed as its own row and is the weaker claim
- no execution slippage beyond the published 10bp/side is added on either leg

## 复核

```
python scripts/capital_two_legs.py --selftest
python scripts/capital_two_legs.py --check
```
