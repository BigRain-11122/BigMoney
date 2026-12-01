# 同一笔钱，两种做多：一手期货换掉多少 ETF 底仓

- 判词：`BETTER_PER_YUAN_BUT_NOT_BUYABLE_AT_THIS_CAPITAL`
- 证据时点：2026-11-30（逐面时点见 JSON `face_cutoffs`）
- 问的人：1,000,000 元账户

One hedged IM lot risks 93,640 CNY a year = 117.0% of the 8% budget on 1,000,000, the same risk as 89.2% of the ETF book. Per yuan it needs (1,170,495), the lot returns 10.82% against 8.00% risk (Sharpe 1.35) while the ETF book returns 11.37% against 10.50% (Sharpe 1.12). That rung is 1.17x this capital, so the swap is not buyable today.

## 三把尺（同一手，三种算法）

| 产品 | 对冲后年波动(元) | 占 8% 预算 | 等价 ETF 仓位 | 首档资金(元) | 每元收益 | 每元波动 | 每元夏普 | 每元判 |
|---|---|---|---|---|---|---|---|---|
| IC | 94,014 | 117.5% | 89.5% | 1,175,170 | 9.40% | 8.00% | 1.17 | CARRY_BETTER |
| IM | 93,640 | 117.0% | 89.2% | 1,170,495 | 10.82% | 8.00% | 1.35 | CARRY_BETTER |

对照：ETF 复合书 None —— 年化 11.37% / 波动 10.50% / 夏普 1.12 / 最大回撤 -10.21%（时点 2026-11-30）。

## 怎么读这张表

- **风险预算才是那把有否决权的尺**：8% 是预算，不是目标。一手 IM 占掉 117.0%，即一手就超过整个预算——这就是 sizing 面印 0 手的算术原因，不是保守。
- **名义口径不回答问题**：一手名义 1,255,360 元，是 ETF 底仓权益腿的数倍，所以「替多少」只能按风险或按资金算，不能按名义。
- **每元口径给的是另一件事**：一旦资金到 1,170,495 元，这一手的每元夏普 1.35 对 ETF 的 1.12；资金不够时它是「更好但买不起」，不是「不该买」。

## 诚实边

- Ruler A reads the sizing face's own hedged-vol figure; ruler C multiplies the risk face's ann_vol by the same notional. They differ by -8.4% on IM (different windows) and are printed side by side, never averaged.
- The ETF book's vol is its measured 8%-target implementation (it de-levers only), not the 8% target itself.
- Replacing the ETF core also removes its bond/cash defensive leg; this face prices risk and return, not the drawdown path in a crash.
- One lot is a discrete jump: there is no partial lot below the first rung.
