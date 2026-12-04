# 同一笔钱，两种做多：一手期货换掉多少 ETF 底仓

- 判词：`BETTER_PER_YUAN_BUT_NOT_BUYABLE_AT_THIS_CAPITAL`
- 证据时点：2026-12-03（逐面时点见 JSON `face_cutoffs`）
- 问的人：1,000,000 元账户

One hedged IM lot risks 93,707 CNY a year = 117.1% of the 8% budget on 1,000,000, the same risk as 89.3% of the ETF book. Per yuan it needs (1,171,337), the lot returns 10.79% against 8.00% risk (Sharpe 1.35) while the ETF book returns 11.48% against 10.49% (Sharpe 1.13). That rung is 1.17x this capital, so the swap is not buyable today.

## 三把尺（同一手，三种算法）

| 产品 | 对冲后年波动(元) | 占 8% 预算 | 等价 ETF 仓位 | 首档资金(元) | 每元收益 | 每元波动 | 每元夏普 | 每元判 |
|---|---|---|---|---|---|---|---|---|
| IC | 94,726 | 118.4% | 90.3% | 1,184,078 | 9.32% | 8.00% | 1.17 | TIED |
| IM | 93,707 | 117.1% | 89.3% | 1,171,337 | 10.79% | 8.00% | 1.35 | CARRY_BETTER |

对照：ETF 复合书 None —— 年化 11.48% / 波动 10.49% / 夏普 1.13 / 最大回撤 -10.21%（时点 2026-12-03）。

## 怎么读这张表

- **风险预算才是那把有否决权的尺**：8% 是预算，不是目标。一手 IM 占掉 117.1%，即一手就超过整个预算——这就是 sizing 面印 0 手的算术原因，不是保守。
- **名义口径不回答问题**：一手名义 1,255,360 元，是 ETF 底仓权益腿的数倍，所以「替多少」只能按风险或按资金算，不能按名义。
- **每元口径给的是另一件事**：一旦资金到 1,171,337 元，这一手的每元夏普 1.35 对 ETF 的 1.13；资金不够时它是「更好但买不起」，不是「不该买」。

## 诚实边

- Ruler A reads the sizing face's own hedged-vol figure; ruler C multiplies the risk face's ann_vol by the same notional. They differ by -8.5% on IM (different windows) and are printed side by side, never averaged.
- The ETF book's vol is its measured 8%-target implementation (it de-levers only), not the 8% target itself.
- Replacing the ETF core also removes its bond/cash defensive leg; this face prices risk and return, not the drawdown path in a crash.
- One lot is a discrete jump: there is no partial lot below the first rung.
